# PC-CONFIG-CLOSEOUT-04：审批配置产品化与在途审批边界收敛

## 当前身份

- 基线：`d9d40ad03c44df8f8827dedbf93d6d5f9ca48f77`
- 分支：`feature/pc-config-closeout-04-r2-20261231`
- 产品层：P1 施工产品配置；配置事实映射属于 P4
- 模块：`smart_construction_core`

## 目标

不重建审批引擎，收敛并验证以下既有责任边界：

- 产品默认审批策略真实归属；
- 企业覆盖策略隔离；
- 在途审批链不随规则变更被改写；
- 审批岗位人员由现有有效角色和真实用户派生；
- 审批配置入口同时承载策略维护和运行结果回读。

## 源码事实与处置

1. `approval_policy_seed.xml` 继续作为 15 条产品默认规则的首次安装来源，规则以
   `company_id=False` 表示。标准的 `_check_rule_company` 已拒绝非超级用户创建、
   修改或删除共享规则及其步骤；`get_active_policy` 已按“公司专属优先、共享默认回退”
   解析。配置 Handler 也只为当前公司查找或创建规则。本批不重复实现这套机制，只补
   真实非超级用户、批量写入和公司覆盖回读测试。
2. `sc.approval.scope` 的 `user_ids` 是 `res.groups` 当前成员投影；反向写入和旧用户向导
   均明确拒绝授权。项目经理资格在提交与决策时再次限定为单据所属项目负责人。原种子
   说明仍声称“不自动限定”，现已与新建设置同源修正，避免向企业展示错误规则。
3. 在途审批使用已经创建的 `tier.review` 与 `tier.definition` 实例。步骤变化只为后续
   提交建立新的定义，不覆盖原定义的审批组、条件、顺序或回调；原审批人撤权后也不会
   替换为新审批人。本批只增加可见的回归覆盖，不改变运行时实现。
4. `config.approval` 现有正式入口保持不变：
   `menu_sc_approval_scope` 改为“回读/查看”，因为人员不能在审批岗位页直接设置；
   `menu_sc_approval_policy` 保持办理，明确企业保存公司专属规则、共享默认规则只读回退。
   变更从 `product_policy_menu_sync.xml` 权威产品事实生成到场景、导航与文档投影。
5. 产品事实门禁最初无法消费本次 `approval_scope_seed.xml` 的说明变化，报
   `outside native configuration facts`。补齐的唯一映射是把 `sc.approval.scope` 列入
   既有原生配置模型集合，并由消费映射指向其正式菜单/模型；不增加第二套配置或验证通道。

## 非目标

- 不整改 PC-05 或 PC-06。
- 不新增审批模型、角色权威、权限体系或前端规则。
- 不部署，不写入练习租户或持久业务数据。
- 不改变现有 ACL、Record Rule、审批执行入口或产品菜单 XMLID。

## 验证

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| `make verify.product.scenario.organization.unit` | PASS，20 tests | `.runtime/frontend-dev-validation/executions/20261231T135517Z-115793-870549088/verify.product.scenario.organization.unit.log` |
| `make verify.product.menu.contract_v1.guard` | PASS，9 tests | 当前候选命令回执 |
| `make verify.ci.precise_selection.unit` | PASS，266 tests | 当前候选命令回执 |
| `make ci.local.iteration` | PASS；最终候选执行 2、复用 15 个必需目标 | `.runtime/frontend-dev-validation/executions/20261231T140629Z-314818-966679452/receipt.json` |
| `make verify.product.fact_closure.orm` | PASS，1/1；安装态事实与生成契约一致 | `.runtime/test-baseline/1798726002370829128/receipt.json` |
| `make verify.changed_tests.orm` | PASS，9/9；真实非超级用户拒绝、公司覆盖、在途定义和撤权复验 | `.runtime/test-baseline/1798725951622326614/receipt.json` |

失败记录与分类：

- 首次 `ci.local.iteration` 在产品事实对账前失败：
  `ValueError: outside native configuration facts`。根因是 P4 配置事实映射漏列
  `sc.approval.scope`，已补映射及负向单元测试；原日志：
  `.runtime/test-baseline/1798724712491598749/odoo.log`。
- 旧 `verify.local.dev.system_permission.approval_scope.orm` 使用未升级持久开发库，
  类初始化因缺少 `res_users.sc_tenant_owner_company_authority` 列而失败，0 tests。
  分类为 `environment_defect`；未改动持久数据库，改用 `verify.changed_tests.orm`
  的隔离测试库完成相同类。
- 隔离类首次执行时，一处测试错误使用 Odoo 不支持的异常元组；修正后真实拒绝已生效，
  但测试误把 OCA 内部状态固定为 `waiting`，实际拒绝前后均为 `pending`。最终断言改为
  拒绝前后状态不变，9/9 通过。

## 交付状态

- 本地批次：验证通过，待提交独立 PR 和精确 HEAD 远端 CI。
- 主线集成：未完成。
- 部署：未执行。
- 用户验收：未执行，且本批不部署。

## 主线同步

首次 Draft PR 发布后，远端 `main` 前进到
`34d7c988b93aecb68e7612d985daef0b09afc989`。通过受管
`workspace.branch.merge-main` 保留已发布提交历史并生成普通双亲同步提交，
无冲突；当前 run 基线随后更新为该精确 `main`。主线提交自带选测工具变化，
因此同步后的候选需要重新执行受管增量验证，不能复用同步前选测器的通过结论。

R1 推送后 `main` 再次前进到
`f9c975a902e39a948e7d0728b0a9d05975cdf7f2`，再次通过同一受管入口无冲突合入，
run 基线更新到该精确提交；同步带入的本地增量执行器变化按新选测输入重新验证。

## PC-04-R1 双公司隔离补证

独立终审要求增加公司 A/B 的规则隔离反例。新增测试首先暴露了一个产品默认数据
归属缺口：15 条首次安装策略未显式写入 `company_id=False`，安装时因此被 ORM
默认公司填充为当前公司，企业 B 无法回退到所谓的共享默认策略。

按审批配置原有职责，只对 `approval_policy_seed.xml` 的 15 条策略显式声明
`company_id=False`；未修改审批模型、解析机制、授权体系、OCA 审批链、菜单或场景身份。
重建隔离模板后，以下断言通过：

- 公司 A 返回 A 的专属规则，公司 B 返回共享默认规则；
- 修改公司 A 的专属规则后，公司 B 的有效规则仍为原共享默认规则；
- 公司 B 的普通业务配置管理员不能读取或修改公司 A 的专属规则。
- P4 配置事实映射同步识别 `sc.approval.policy` 及其 `sc.approval.step` 安装记录，
  已由 266 项精确选测单元验证；未改变授权或业务解析逻辑。

本轮结果：

- `verify.changed_tests.orm`：9/9 PASS，
  回执 `.runtime/test-baseline/1798728457212573966/receipt.json`；
- `verify.product.fact_closure.orm`：1/1 PASS，
  回执 `.runtime/test-baseline/1798728787659356807/receipt.json`。

## PC-04-R2 首次安装与旧安装升级一致性

独立终审发现：显式 `company_id=False` 只修复全新安装；旧安装库中的 15 条
`noupdate="1"` 产品默认策略仍可能保留启动公司归属。本批保留种子文件的升级保护，
以版本 `17.0.0.204` 的 `pre-migrate.py` 仅修复这 15 个已知 XML-ID 的
`company_id`，不重建企业规则，也不改写步骤、名称、审批模式或写入时间。

隔离升级回放由受管 `verify.approval.default_ownership.upgrade.orm` 执行：先全新安装并
断言 15 条默认策略共享，再把旧安装缺陷模拟到同一批 XML-ID，创建公司 B 的企业专属
合同审批规则及两个步骤，真实执行两次 `-u smart_construction_core` 后逐项回读。

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 目标场景回放 | PASS，4 tests；三阶段 `prepare`、`after_upgrade_1`、`after_upgrade_2` | `.runtime/test-baseline/1798735063220653744/receipt.json` |
| 共享归属恢复 | 15/15 从公司 1 收敛为共享，`write_date` 保持原值 | 同上 |
| 企业专属记录 | 合同策略及两个步骤逐字段不变 | 同上 |
| 双公司有效规则 | 公司 A 回退共享默认，公司 B 命中企业专属策略 | 同上 |
| 重复升级稳定性 | 第二次升级结果与第一次一致 | 同上 |
| 覆盖登记 | PASS，20 tests | `make verify.test.coverage.registry` |

### 分支载体裁定

`python3 scripts/ci/remediation_logic_review.py --worktree` 返回 `blocked`，明确列出：

- 新增运行时文件
  `addons/smart_construction_core/migrations/17.0.0.204/pre-migrate.py`；
- 新增运行时文件
  `scripts/test/approval_default_ownership_upgrade_rehearsal.py`；
- 新增 Make 入口 `verify.approval.default_ownership.upgrade.orm`。

仓库硬规则要求整改分支只修复既有入口，新增运行时逻辑必须转入独立
`feature/*` / `refactor/*` 专题；治理提交豁免只适用于治理逻辑，不能承载这项 P1
产品数据修复。所有者已经裁定将 PC-04 连同 R2 转入独立 `feature/*` Draft PR：
保留已审查的 PC-04 提交历史，新增 R2 提交，新 PR 建立后停用旧 `fix/*` PR #1532，
不合并。R2 从未提交或推送到 `fix/*`。

### 2027-01-01 提交基线治理

转入新分支后，整改分支规则检查返回 `not_required`，R2 的治理归属已经解决。
随后 `ci.local.iteration` 与仓库真实验证提交钩子均在同一处失败：
`audit.verification.lane_coverage.check` 报告 35 条既有验证登记在
`review_by=2026-12-31` 后过期。该日期跨年造成的基线漂移不属于 PC-04 或 R2，
本批未改动这些登记，也不能在 R2 中顺手刷新无关治理基线。

所有者授权对这 35 条登记重新复核。治理维护确认它们仍属于按需诊断、人工运行手册、
受管验收或运维入口，因此保留 disposition、owner 和原因，只把复核期限更新为
`2027-03-31`；同时按真实静态测量重新冻结基线，零引用目标上限从 638 收敛为 637。
治理变更作为独立提交 `2846ff088`
（`governance: refresh expired verification lane reviews`）存在，不包含任何 PC-04/R2
产品文件。复核记录见
`docs/ops/iterations/verification_lane_disposition_review_20270101.md`。

`audit.verification.lane_coverage.check` PASS；治理单元测试 77/77 PASS。治理提交的
真实提交钩子已通过，R2 文件随后恢复并继续作为独立产品提交处理。

### PC-04-R2 精确候选验证

精确候选 `5f9761c0d95284075c65ed276766d6d1ba06a37e` 上：

- `verify.approval.default_ownership.upgrade.orm` PASS，4/4；真实执行两次模块升级，
  15 条共享归属、写入时间、企业规则和双公司解析均回读一致；
- `verify.product.fact_closure.orm` PASS，1/1；安装态事实与生成契约一致；
- `ci.local.iteration` 完成了 16 个必需目标的执行或复用，其中 15 个实际执行，
  非零测试和产品事实 ORM 均通过，但最终因执行侧效应被拒绝为整轮通过：
  `verify.init_data.fact_inventory.static` 重写了三份已在主线陈旧的初始化清单，
  使执行器报告 `source changed during execution; refreeze required`。

三份清单是本次验证工具生成的未提交工作树副作用，不属于 R2 源码。已按
`validation_tool_defect` 清理，未把主线陈旧清单混入候选；该披露不冒充
`ci.local.iteration` 通过。远端四项必需检查仍须绑定推送后的精确 HEAD。

## PC-04-R2 主线同步

PR #1536 的已发布提交通过受管
`workspace.branch.merge-main` 两阶段入口同步到精确 main
`daf917f31d278f9fff055ae1515e987e8a59065e`，生成保留现有提交历史的本地
merge commit `e0964ef69f1fd594ef7c5e3d3d9c5a6cbfc76eb6`；两个父提交分别是
旧 PR HEAD `63975b2630c21dfffbe09d039102cb18a36d35b2` 和上述 main。

同步前后字节对账一致：

- 迁移文件 SHA-256 均为
  `0ddc26b9145fc32868be7980144e22938f7d54a669378d81d8b7b0a57218454c`；
- 审批策略种子 SHA-256 均为
  `f493a9d8f1db111b117d74a3dd673b33b110ec9a575a8118e0b3920eda26b81a`；
- 种子仍恰好声明 15 个产品默认 XML-ID，且 15 条均显式 `company_id=False`。

主线同步恢复了精确源码集成，但不继承旧候选 CI。后续验证必须绑定同步后的
最终 HEAD。

## 初始化清单验证器独立治理

独立治理 PR #1537 将静态验证目标改为只读，并在 main 形成 squash merge
`e882056b3502388c42f4cfb40628166b0ce7ddde`。该变更不属于 PC-04/R2 产品源码。

PR #1536 随后通过受管两阶段入口同步到该精确 main，生成本地 merge commit
`98d1d27d9690f02830be957546ae55165a5fbef2`；两个父提交是已获批产品候选
`88d7f41dafa4f3d6e5a66a324690649399112c06` 和上述 main。迁移及种子哈希保持为：

- 迁移：`0ddc26b9145fc32868be7980144e22938f7d54a669378d81d8b7b0a57218454c`
- 种子：`f493a9d8f1db111b117d74a3dd673b33b110ec9a575a8118e0b3920eda26b81a`

该同步只把只读验证器带入候选基线，不改变 PC-04 产品事实。

同步后的只读初始化清单验证正确发现 `17.0.0.204` 新迁移尚未进入静态审计报告。
通过显式 `write-static` 入口刷新后，迁移生产者由 19 增至 20，事实行由 5446
增至 5447，初始化源文件由 1437 增至 1438；新增源文件的唯一产品原因是
`addons/smart_construction_core/migrations/17.0.0.204/pre-migrate.py`。

最终复审期间 main 又前进到
`156c4e008139336d98f9799396439f433338b56f`（PR #1538）。PR #1536 再次通过受管
两阶段入口合入该精确主线，生成 merge commit
`ae0df3ed75b2d0eaddd726bc3b8f795354e625ce`。冲突只发生在两份自动生成的收敛报告，
均由 `refresh.generated_evidence` 重新生成。合并结果同时恢复 main 已有的
`verify.local.clean.project_create_1489` 零引用登记及 638 上限；没有扩大超过 main
的验证面。迁移、种子和只读初始化清单验证器均未发生变化。
