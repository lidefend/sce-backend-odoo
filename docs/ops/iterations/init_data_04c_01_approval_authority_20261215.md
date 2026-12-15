# INIT-DATA-04C-01 企业标准审批事实只读审计

## 批次边界

- 基线：`c3fbba9648d3effe4a7597f9bb49b0b4cf17ef50`
- 分支：`audit/init-data-04c-01-approval-authority`
- 目标：完整盘点审批业务、初始化来源、安装后事实、18 角色与 17 审批岗位关系、配置面、运行行为和待办到执行闭环。
- 允许写入：只读审计脚本、非零定向测试、生成报告、批次与 run 记录。
- 明确不做：不改产品源码/初始化数据，不改 18 角色、审批引擎、审批岗位、前端、Practice，不迁移历史数据库，不裁定默认审批策略，不运行完整 ORM 或浏览器矩阵，不部署，不自动合并。

## 验证责任

| 层 | 状态 | 入口 | 说明 |
|---|---|---|---|
| 本地精准验证 | required | `make verify.init_data.approval_audit.unit verify.init_data.approval_audit.static` | 非零审计解析测试和生成证据一致性；不验证 Odoo 通用机制本身。 |
| 远端 PR CI | required | exact-head required PR CI | 验证审计工具、报告和仓库元数据对当前 main 的集成。 |
| 定时发布 | excluded | scheduled mainline CI / release entry | 本批不构成发布或部署资格。 |

产品 P0/P1 源码、契约、权限、审批运行时和前端均不变化，因此全模块 ORM、产品事实闭环、前端构建、浏览器矩阵、Quick、发布冻结和部署均排除。带隔离数据库的只读事实采集只用于回答“安装后实际存在什么”，不得表述为产品审批能力验收。

## 执行状态

已完成事实生成器、隔离安装只读采集和九份审计交付物，正在提交单一审计 PR，等待设计评审。未修改任何产品源码、初始化数据、18 角色、审批岗位、权限、前端或 Practice，也未部署。

## 源码与运行态结论

### 源码事实

- 扫描 16 个自研模块、1,391 个生产文件（1,019 Python、364 XML、8 CSV）；模型 AST 覆盖全部自研模块。
- 识别 68 个带审批、确认或授权办理信号的业务记录模型：50 个显式接入 `tier.validation`，18 个存在业务侧状态/审核办理但未通过统一审批策略。
- 未接入统一审批的直接业务审批为：
  - `sc.contract.change`：`action_submit` / `action_effective` / `action_reject`
  - `sc.site.variation`：`action_submit` / `action_confirm` / `action_reject`
- 其余 16 个非 Tier 模型明确归为专业审核、整改闭环、状态确认、平台运维/发布或默认关闭的历史流程引擎，不混同为业务审批。
- 15 条 XML 审批策略、17 个审批岗位、7 套 Python 用户可见模板。
- 49 个 Tier 模型映射到 98 个源码声明的 Server Action，映射 XMLID 缺失 0、未归属 Tier 回调 0；第 50 个模型 `sc.business.role.change` 通过覆写 `validate_tier/_validate_tier` 执行模型回调。
- CSV 初始化生产者 0；manifest hook 共扫描 15 个，直接审批初始化 hook 0。

### 初始化与 XMLID 根因

- XML 种子先创建 15 条策略和 15 条源步骤。
- 首次安装时 7 套 Python 模板删除对应 7 条 XML 步骤，再创建 27 条无 XMLID 步骤；其余 8 条 XML 步骤保留。
- 7 条源 XMLID 因此安装后缺失：
  - `approval_step_project_contract_10`
  - `approval_step_general_contract_10`
  - `approval_step_purchase_order_10`
  - `approval_step_settlement_order_10`
  - `approval_step_payment_request_10`
  - `approval_step_receipt_income_10`
  - `approval_step_settlement_adjustment_10`
- `ScApprovalStep.unlink()` 只停用关联 Tier Definition，不删除；最终留下 7 条停用孤儿定义。
- `approval_policy_seed.xml` 的 `noupdate=1` 数据块阻止记录种子重播，但块外嵌套的 `search/write` 不受该属性影响，每次升级都会重新写入一般合同规则名称。
- `approval_policy_tier_sync.xml` 和 `action_groups_patch.xml` 都在升级时调用 `sync_all_tier_definitions()`；配置保存也调用 `sync_tier_definitions()`，会原地改写已有 Tier Definition。

### 隔离安装回读

- 使用既有受管 `local.clean` profile 和标准模块集合，创建单个随机一次性数据库：`sc_appr_audit_5b8bb68bad`。
- 安装来源摘要：`826d77ea0c68f80217a93e7b34ddbbdcabc1b93d8c6ad394be8794731df8ac69`。
- 实际数据库结果：
  - 审批策略 15，全部有 XMLID；
  - 审批步骤 35，其中 27 无 XMLID；
  - 缺失源步骤 XMLID 7；
  - 审批岗位 17，全部有 XMLID；
  - Tier Definition 42，其中当前步骤匹配 35、停用孤儿 7；启用 23，与 7 条默认启用策略的 23 个步骤一致；
  - 新安装数据库的 17 个审批岗位有效用户数均为 0，说明模块安装不提供审批人员，必须由企业人员与角色初始化补齐。
- 首次采集后，审计脚本生成的库名未命中既有清理入口的固定安全模式，清理被 fail-closed 拒绝；随后按精确数据库名通过同一注册 Compose profile 删除，并用 `pg_database` 查询确认记录数为 0。采集器已改为使用既有 `sc_init_std_<12位摘要>` 安全命名，并增加删除后回读。没有修改清理守卫或任何非本次创建的数据库。

## 关键缺口

1. `purchase_manager` 无标准企业角色承接。
2. 合同默认模板的 `contract_user` 与 `operation_user` 映射到同一执行组。
3. `project_manager` 只是能力组候选人，未绑定当前项目的项目负责人。
4. 有效审批组为空不会在配置或提交前阻断，可能生成无人可办的审批任务。
5. 配置同步会原地修改进行中审批正在引用的 Tier Definition。
6. XML/Python 双初始化造成 7 个 XMLID 丢失、27 个无 XMLID 步骤和 7 条停用孤儿定义。
7. `sc.contract.change` 和 `sc.site.variation` 仍在业务模型中自行决定审批结果。
8. 连续步骤未排除同一审批人。
9. 未禁止申请人审批本人单据。
10. 审批人组本身不按公司过滤，依赖后续记录规则和工作台守卫。
11. `business_admin` 真实岗位名称“配置审批执行人”与配置页“业务配置管理员”不一致。
12. 升级时嵌套 XML function 会再次覆盖一般合同审批规则名称。

## 验证结果

| 层/入口 | 结果 | 证据 |
|---|---|---|
| 源码身份/范围 | PASS | 基线 `c3fbba9648d3effe4a7597f9bb49b0b4cf17ef50`；change scope 仅审计、测试、报告和 run 记录。 |
| 审计单元 | PASS，10 tests | `make verify.init_data.approval_audit.unit` |
| 生成证据一致性 | PASS，10 tests + 全量产物对账 | `make verify.init_data.approval_audit.static` |
| 治理台账 | PASS，18 tests | `make verify.agent.ledger.unit` |
| 仓库生成证据 | PASS，18 tests | `make ci.generated_evidence.preflight`；新增审计脚本已刷新复杂度、测试清单和拆分队列报告。 |
| 验证车道账本 | PASS，77 tests | `make verify.verification.lane_coverage`；两个新增目标登记为按需数据治理审计入口，未接入 Quick、定时 CI 或产品门禁。 |
| 隔离安装与删除回读 | PASS | 策略 15 / 步骤 35 / 无 XMLID 27 / 岗位 17 / Tier Definition 42；一次性库已确认不存在。 |
| 统一本地迭代入口 | not_run + scope_excluded | 首次运行因 worktree 缺少前端依赖中止；已通过受管离线入口 `make fe.install.cached` 恢复。影响计划只要求 `governance_static`，但通用执行清单仍包含与本批无关的产品前端/ORM 目标，按审计边界未执行；改由上述精准检查与生成证据门禁覆盖。 |
| 业务审批运行行为 A01-A16 | STATIC_ONLY / NOT_VERIFIED | 本批没有创建 ORM 行为矩阵或浏览器矩阵；唯一不确定的终态业务幂等性保持 `NOT_VERIFIED`。 |
| 远端精确 HEAD CI | pending | PR 创建后观察四项必需检查。 |
| 主线、部署、用户验收 | excluded | 本 PR 仅审计，不合并、不发布、不部署。 |

## 状态边界

- 批次状态：审计证据生成完成，等待 PR 评审；不表示审批产品整改完成。
- 主线状态：未合并。
- 部署状态：未部署。
- 用户验收状态：不适用，本批没有产品功能变更。

## 下一步

提交单一审计 PR，绑定精确 HEAD，观察 `public_guard`、`professional_quality_gate`、`frontend_release_gate`、`merge_policy_gate`，等待 `INIT-DATA-04C-02` 产品设计评审。执行器不得在本 PR 中自行修复上述缺口或决定默认审批链。
