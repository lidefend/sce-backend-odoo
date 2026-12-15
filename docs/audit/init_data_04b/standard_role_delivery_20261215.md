# INIT-DATA-04B-04B 标准企业业务角色交付

## 交付结论

本批以维护中的 `product_policy_menu_sync.xml` 为唯一产品事实源，冻结并初始化 18 个
标准企业业务角色。平台管理、体验、业务全功能和受限财务保持独立身份，不进入企业标准角色
目录。

角色名称、职责说明、禁止职责、能力组合及数据范围的产品事实见：

- `standard_role_catalog.csv`
- `role_authority_matrix.json`
- `role_authority_matrix_summary.csv`
- `candidate_role_feasibility.csv`

## 18 个标准企业角色

保留 9 个既有角色编码，新增 9 个角色编码。

| 编码 | 角色 | 状态 | 核心职责 | 项目金额访问 |
|---|---|---|---|---|
| `owner` | 企业负责人 | 保留 | 企业经营决策、重大事项及经营结果查看 | 经营、资金、成本利润 |
| `executive` | 管理层 | 保留 | 经营分析、管理监督及规则指定审批 | 经营、资金、成本利润 |
| `business_config_admin` | 业务配置管理员 | 保留 | 企业组织、人员、角色、授权、数据范围、审批规则和基础配置 | 无 |
| `operation_user` | 经营经办 | 保留 | 市场经营、客商、合同和结算资料办理 | 经营 |
| `operation_manager` | 经营主管 | 新增 | 经营信息、合同和结算办理及规则指定审核 | 经营 |
| `pm` | 项目经理 | 保留 | 授权项目的履约、进度、物资、成本和经营协同 | 经营、资金、成本利润 |
| `project_member` | 项目成员 | 保留 | 参与项目的施工任务、进度、质量、安全和资料协同 | 无 |
| `contract_manager` | 合同管理员 | 新增 | 合同主数据、变更、履约和结算关联及规则指定审核 | 经营 |
| `cost` | 成本管理 | 保留 | 目标成本、预算、工程清单计价、成本归集和利润分析 | 经营、成本利润 |
| `purchase_user` | 采购经办 | 新增 | 询价、采购订单、到货和采购履约跟踪 | 无 |
| `material_user` | 物资经办 | 新增 | 材料计划、验收、出入库、退库和现场收发 | 无 |
| `material_manager` | 物资主管 | 新增 | 物资计划、收发存、现场业务及规则指定审核 | 无 |
| `settlement_user` | 结算经办 | 新增 | 计量、结算编制、调整和收付款关联资料 | 经营、资金 |
| `settlement_manager` | 结算主管 | 新增 | 计量、结算和调整业务及规则指定审核 | 经营、资金 |
| `finance_user` | 财务经办 | 新增 | 收付款、资金账户和财务相关业务单据 | 资金 |
| `finance` | 财务主管 | 保留 | 资金、收付款、财务监督及授权项目经营结果查看 | 经营、资金、成本利润 |
| `accounting` | 会计账务 | 保留 | 会计核算、凭证、账务管理及核算所需项目结果查看 | 经营、资金、成本利润 |
| `partner_manager` | 客商资料管理员 | 新增 | 客户、供应商、客商基础资料和黑名单维护 | 无 |

项目基本信息只作为客商资料管理员的导航前提开放；该角色不获得任何项目经营、资金或成本利润
金额。所有角色默认公司范围为 `authorized_companies`，经营模式范围为 `all`，实际数据继续
与企业授权的公司、经营模式、项目成员和记录规则取交集。

## 角色授权矩阵

能力组合和静态授权事实由 `scripts/audit/build_role_authority_matrix.py` 从当前 XML、CSV
和产品契约生成，不另建第二套权限配置。

- `role_authority_matrix.json`：角色组的完整闭包、模型权限、记录规则来源、审批岗位和
  场景声明。
- `role_authority_matrix_summary.csv`：产品身份与 SC 角色组的汇总读数。
- `candidate_role_feasibility.csv`：18 个标准企业角色的职责、禁止职责、能力、数据范围、
  场景数量和完整性分类。
- `role_scenario_visibility_matrix.csv`：角色到入口、中心和场景的静态可见面明细。
- `project_amount_authorization_matrix.csv`：18 个角色对项目经营、资金和成本利润三类金额
  的声明值与闭包回读值。
- `project_data_scope_alignment.csv`：产品项目范围声明、实际项目记录规则、同公司未参与
  项目可见性和未授权公司拒绝结果。
- `role_prohibited_responsibility_alignment.csv`：采购、物资等关键禁止职责与付款申请、
  合同金额和材料结算付款字段的静态对账。

所有标准企业角色的 `project_amount_authorization_matrix.csv` 声明列与回读列逐项一致。
`business_config_admin` 和 `project_member` 三类金额均为 0；`finance_user` 只获得资金
金额；`cost` 获得经营与成本利润；`settlement_user` 和 `settlement_manager` 获得经营与
资金；`executive`、`owner`、`pm`、`finance` 和 `accounting` 获得三类金额。

项目驾驶舱的成本衍生指标也纳入同一成本利润能力：`cost_actual_pct`、`cost_commit_pct`、
`health_state` 和三条驾驶舱告警对普通项目成员及配置管理员隐藏，具有项目成本利润能力的
角色仍可读取。

## R1 角色边界收口

- `group_sc_cap_project_company_read` 提供授权公司与经营模式内的项目只读范围，不携带项目
  经办或项目金额能力。`project_member` 继续仅可见参与项目。
- 物资只读能力组不再携带 `payment.request` 模型读取。合同金额、比例、结算和付款执行金额
  统一由现有项目经营或资金能力组保护，采购与物资角色没有相应能力组。
- 材料结算与周转材料租赁结算的付款关联及付款金额字段对无资金能力角色隐藏；受控内部计算
  继续使用提权完成，不改变材料验收、出入库和采购履约办理。
- 静态矩阵现在明确断言关键禁止职责，任一合同金额、付款申请或材料结算付款字段缺失权限
  声明都会阻断生成。

## R2 付款办理收口

- 付款申请跳转在返回前由当前用户环境重新执行 ACL 和记录规则裁决；内部生成和候选关联
  读取不直接成为用户可见 Action 身份。
- 无可见付款申请时只返回不含 `res_id`/`domain` 的办理通知；多条时 Action Domain
  只包含当前用户可读取的记录。
- 材料结算付款汇总一次收集结算集合的付款申请并调用一次台账聚合，再回填各结算的申请
  数量、已申请、已付款和未付款金额，避免按记录数增长 SQL 查询。

## 默认初始化与身份隔离

- `sc.business.role.import_product_default_roles` 只物化 `enterprise_role=true` 的
  18 个产品角色。
- `system_admin`、`experience`、`business_full` 继续留在身份声明目录中，但
  `enterprise_role=false`，不会被导入企业角色表，也不能作为普通产品角色创建。
- `temporary_finance` 保持独立特殊身份，不进入 18 个标准企业角色。
- 已发布的角色版本继续以真实原生组、字段权限和记录规则为执行来源；角色目录本身不授予
  权限。
- 顶层产品菜单的可达组包含业务配置与客商能力，落实业务配置管理员维护部门/组织的入口；
  客商资料管理员仅增加项目基本信息读取作为客户档案所在项目中心的导航前提，不获得任何
  项目金额。角色表面暴露守卫回读为 `roles=21`、`no_role=0`。
- 审批继续统一由企业审批规则裁决；角色的审批能力仅构成可被规则引用的岗位资格，不改变
  审批引擎。
- 受管企业首个管理员的开通路径按同样的 18 角色集合核对，不把特殊身份误计为企业角色数。

## 产品事实闭环证据

唯一必需入口：

```bash
make verify.product.fact_closure.orm
```

实际结果：

- 唯一用例：
  `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`
- `ORM_RESULT_GUARD=PASS tests=1`
- 数据库：worktree 隔离的 `sc_test_4281d1bdb2fb_ca40500f35b8`
- 证据义务：`database_installation`、`installed_facts_to_generated_contract`
- 原始日志：`.runtime/test-baseline/1797292368942791043/odoo.log`
- 日志 SHA-256：`d3d3c93fd468707dc29752ac007d53d96fd7769d2cf23599f8ea94d8c221dff0`
- 执行回执：`.runtime/test-baseline/1797292368942791043/receipt.json`

该用例从安装后的 `sc.product.policy`、`sc.business.role` 和角色版本快照回读 18 个企业
角色及三个特殊身份的隔离结果，并与生成的产品契约逐项对账；同时验证配置管理员与普通
项目成员不能读取项目金额及成本衍生指标，项目经理和具备成本能力后的读取边界正确。
R1 还验证采购、物资三角色的公司项目范围、合同与材料结算金额拒绝、付款申请模型拒绝、
必要采购和验收办理保持，以及撤销后的专业办理拒绝。

静态与契约检查同时覆盖：

- `make verify.init_data.role_authority_matrix.audit`
- `make verify.role_capability_group_authority.unit`
- `make verify.role_surface.landing.contract.unit`
- `make verify.frontend.role_surface_exposure_declaration.guard`
- `make verify.docs.links`
- `python3 scripts/ops/promote_product_ten_center_policy.py`
- `python3 -m unittest scripts.ops.test_daily_runtime_tenant_customer_bootstrap`

## 仍然存在的职责缺口

以下不是本批标准角色初始化阻断项，不与 18 个角色混算：

1. 质量、安全、机械设备、劳务、分包、招投标和税务等专业能力有明确能力组和业务入口，
   但本批不新增对应默认角色；需要时由后续角色目录扩展或企业自定义角色组合。
2. 本批只向新初始化和显式产品角色导入交付 18 个默认角色，不对既有企业角色分配做历史
   迁移；已有企业仍保留其已发布版本和授权来源。
3. 静态矩阵不解析仓库外原生模块的菜单声明，未解析的外部菜单不会计入“已验证可见面”；
   这些入口继续由安装态原生权限和 Contract V2 投影裁决，不能据本静态矩阵替代实际契约
   结论。

## 回滚

回退本批提交即可恢复上一版产品角色目录和角色组组合。本批没有历史数据库迁移，撤销源代码
不会自动删除企业已经发布的角色版本、授权记录或用户数据。
