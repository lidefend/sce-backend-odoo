# INIT-DATA-04B-04B 企业标准业务角色初始化

## 批次目标

在现有角色版本、能力组、产品字段权限和统一审批机制之上，交付 18 个面向建筑企业的
标准业务角色，使新企业完成初始化后能够按真实岗位分配职责。

## 责任层

- Formal Product Layer：P1 construction-industry standard enterprise role catalog
- Layer Target：标准角色职责、能力组合、项目金额访问层级和企业角色默认初始化
- Module：`smart_construction_core`
- Standard facts：18 个企业标准角色、职责与禁止职责、能力组合及默认数据范围
- Tenant facts：企业发布的角色版本、公司及经营模式范围、具体人员授权
- Underlying native mechanisms：现有 `res.groups`、角色版本、菜单动作、ACL、记录规则和统一审批规则

## 冻结范围

- 更新维护中的 XML 产品事实及由其生成的 JSON、校验基线。
- 保留 9 个既有企业角色编码，新增 9 个标准企业角色编码。
- 将 `system_admin`、`experience`、`business_full` 与 `temporary_finance` 保留为独立特殊身份，
  不纳入 18 个标准企业角色目录。
- 标准角色使用现有能力组表达专业办理范围，并明确项目经营、资金、成本利润三类金额访问。
- 更新自动生成的角色授权、角色场景、项目金额三类矩阵以及角色职责缺口。
- 在唯一产品事实闭环中证明安装结果与生成契约逐项一致。
- 按 R1 复审收口采购、物资角色的合同金额与付款申请边界，并补齐项目数据范围及
  禁止职责与实际权限事实的对账。

## 明确不做

- 不新增权限框架、授权引擎或数据范围模型。
- 不修改审批引擎和业务流程推进原则。
- 不修改前端运行时。
- 不新增平台管理员或其他特殊身份到企业角色目录。
- 不执行历史数据库迁移，不修改 Practice，不部署。
- 不把 Odoo 原生组继承、ACL、记录规则或类级角色回归扩展为本地或常规 CI 验证矩阵。

## 验证责任

| 层 | 状态 | 入口 | 原因 |
|---|---|---|---|
| L0 身份与范围 | required | `git` preflight、当前 run | 绑定 main `3baa88da53680a3ea7f671e103272996804d2e9b` 与单一候选工作树 |
| L1 静态事实 | required | 角色矩阵审计及相关离线守卫 | 生成矩阵、内容绑定基线与角色声明必须一致 |
| L2 非零定向 | required | 受影响离线单测 | 角色目录投影、企业角色筛选与矩阵生成 |
| L3 产品事实闭环 | required | `make verify.product.fact_closure.orm` | 只选择 `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`，证明 XML 可安装且安装后数据库事实与契约一致 |
| L4 浏览器/发布候选 | excluded | — | 本批不修改前端、不部署、不选择发布版本 |
| L5 精确 PR 集成 | required | exact-head required PR CI | 单 PR 合并前的远端集成门禁 |

## 产品事实冻结

### 角色目录

- 企业角色目录严格为 18 个：保留 `owner`、`executive`、`business_config_admin`、
  `operation_user`、`pm`、`project_member`、`cost`、`finance`、`accounting`，新增
  `operation_manager`、`contract_manager`、`purchase_user`、`material_user`、
  `material_manager`、`settlement_user`、`settlement_manager`、`finance_user`、
  `partner_manager`。
- 每个角色在维护中的产品事实中声明职责说明、禁止职责、公司范围、经营模式范围、
  项目数据范围、项目三类金额访问和统一审批规则处理方式。
- `system_admin`、`experience`、`business_full` 保留为身份目录中的非企业角色；
  `temporary_finance` 继续作为独立特殊身份。它们都不进入 18 个标准企业角色导入结果。
- 产品角色目录中的能力声明与真实角色组闭包逐项一致；角色默认导入校验还会核对项目经营、
  资金、成本利润三个能力组的实际闭包。

### 角色组与初始化

- 新增 `group_sc_role_operation_manager`，并保持其为可由企业角色流程组合的能力来源。
- 合同管理员角色组使用合同经理能力组；客商资料管理员角色组移除宽泛的数据中心只读组，
  仅保留客商维护和项目基本信息读取导航前提。
- 财务主管与财务经办拆分身份组：`finance` 只绑定主管组，`finance_user` 绑定经办组，
  两者能力链保持既有继承关系，避免同一个经办组同时解析成两个产品角色。
- `sc.business.role.import_product_default_roles` 只为企业初始化物化 18 个
  `enterprise_role=true` 的角色。受管企业开通脚本同步采用同一企业角色集合核对回执。

### 项目金额与衍生指标

- 项目经营、资金、成本利润三类金额权限继续由三个现有能力组表达，并写入角色产品事实与
  角色版本快照。
- 成本衍生指标 `cost_actual_pct`、`cost_commit_pct`、`health_state` 和三条成本告警统一
  使用项目成本利润能力组保护；普通项目成员和配置管理员不能读取，项目经理及成本角色
  保持合法读取。
- 客商资料管理员的 `project.view` 只用于项目中心内客户档案入口的导航前提，不包含任何
  项目金额能力。

### R1 职责与权限对账

- 新增只读能力组 `group_sc_cap_project_company_read`，仅提供授权公司及经营模式范围内的
  项目读取，不授予项目经办或项目金额权限。声明为 `authorized_company_projects` 的标准
  角色通过该能力组落实范围，`project_member` 继续只读取参与项目。
- `group_sc_cap_material_read` 不再携带 `payment.request` 模型读取；合同模型仅保留合同
  身份读取，合同金额、比例和执行金额分别由项目经营或资金能力组保护。
- 付款申请、付款申请明细及材料结算关联字段的金额权限沿用现有项目经营、资金能力组，
  不新增第二套字段权限机制。材料结算和租赁结算中的付款关联与付款金额对无资金能力
  角色隐藏，内部汇总使用受控提权，不阻断材料验收、出入库和采购关联。
- 角色矩阵新增 `project_data_scope_alignment.csv` 与
  `role_prohibited_responsibility_alignment.csv`，逐项对账产品声明、实际记录规则、
  禁止职责和金额字段声明。

### R2 付款办理收口

- 材料结算的付款申请跳转在返回前重新通过当前用户环境执行 ACL 和记录规则查询；
  `sudo()` 只用于内部生成和候选关联读取。没有可见付款申请时返回不含 `res_id` 或
  `domain` 的办理通知。
- 多条已授权付款申请只将当前用户可读记录写入 Action Domain；单条记录跳转和材料结算
  自动生成付款申请后的入口使用同一裁决。
- 材料结算付款汇总恢复集合级批量计算：一次收集当前结算集合的付款申请，调用一次台账
  聚合，再按结算回填数量、已申请、已付款和未付款金额。
- 唯一产品事实闭环补充无 ACL、有 ACL 但记录规则不可见、部分可见、材料经理继续生成
  付款申请，以及多结算一次聚合且金额正确的验证。

### 菜单与场景事实

- 产品顶层菜单补入 `group_sc_cap_business_config_admin` 和
  `group_sc_cap_contact_manager`，使业务配置管理员和客商资料管理员能进入各自已声明的
  产品入口；子菜单、动作和模型 ACL 继续分别授权。
- `config/frontend/role_surface_exposure_declarations_v1.json` 补齐 9 个新增企业角色的
  身份组声明，角色表面暴露守卫覆盖 21 个身份（18 个企业角色与 3 个非企业身份），
  `no_role=0`。
- `docs/product/frontend_business_entry_acceptance_v1.csv` 修正部门管理入口的真实菜单
  链与动作组，未放宽角色表面守卫。

## 验证结果

### 唯一产品事实闭环

```text
make verify.product.fact_closure.orm
```

- 结果：`ORM_RESULT_GUARD=PASS tests=1`
- 唯一执行用例：
  `smart_construction_core.tests.test_scenario_direct_entry_initialization:TestScenarioDirectInitialization.test_installed_database_facts_match_contract`
- 证据义务：`database_installation`、`installed_facts_to_generated_contract`
- 隔离执行数据库：`sc_test_4281d1bdb2fb_ca40500f35b8`
- 原始日志：`.runtime/test-baseline/1797292368942791043/odoo.log`
- 日志 SHA-256：`d3d3c93fd468707dc29752ac007d53d96fd7769d2cf23599f8ea94d8c221dff0`
- 执行回执：`.runtime/test-baseline/1797292368942791043/receipt.json`

用例验证了 18 个企业角色及三个特殊身份的隔离、角色与版本快照的职责元数据、
项目三类金额能力、配置管理员和普通项目成员的项目金额及成本衍生指标拒绝、撤销额外
业务角色后的回退，以及项目经理和成本能力的正向读取。R1 进一步验证采购经办、物资经办、
物资主管的公司项目范围、合同与材料结算金额拒绝、付款申请模型拒绝，以及采购单创建、
材料验收创建和主管读取能力；撤销后专业办理能力恢复拒绝。

### 受影响静态与契约检查

| 检查 | 结果 |
|---|---|
| `make verify.init_data.role_authority_matrix.audit` | 通过，21 个身份、23 个角色组、18 个标准企业角色 |
| `make verify.role_capability_group_authority.unit` | 通过，13 个用例 |
| `make verify.role_surface.landing.contract.unit` | 通过，35 个用例 |
| `make verify.frontend.role_surface_exposure_declaration.guard` | 通过，`roles=21 excluded=1 no_role=0` |
| `make verify.daily.runtime.tenant.customer_bootstrap.unit` | 通过，21 个用例 |
| `make verify.construction.policy_maps.unit` | 通过，11 个用例 |
| `make verify.workflow_action_semantics.guard` | 通过，20 个用例 |
| `make verify.agent.ledger.unit` | 通过，18 个用例 |
| `python3 scripts/ops/promote_product_ten_center_policy.py` | 通过，XML 与 7 个生成产物一致 |
| `make verify.docs.links` | 通过，报告写入工作树 `.runtime/docs-links/` |

本批没有把 Odoo 原生权限机制或 `TestBusinessRole` 类级回归纳入本地验证计划。唯一的
Odoo ORM 执行是上述产品事实闭环；浏览器和发布验收不适用于本批。
文档链接报告改为使用工作树受管运行目录，避免共享 `artifacts/` 目录权限阻断；该工具
检查只证明文档链接，不替代产品事实闭环。

## 仍待后续

- 质量、安全、机械设备、劳务、分包、招投标和税务等专业职责未新增独立默认角色，继续由
  现有企业自定义角色或后续标准角色目录扩展承载。
- 既有企业的角色分配不做历史迁移；本批只交付新初始化和显式导入的产品角色集合。
- 静态角色场景矩阵不读取仓库外模块的原生菜单定义；未解析的外部入口继续由安装态原生权限
  和最终契约消费负责，不能以静态矩阵替代产品事实闭环。

## 结果状态

- 批次验收：完成（本地静态、契约矩阵及唯一产品事实闭环通过）。
- 主线集成：待提交单一 PR 并经精确 HEAD 必需 CI 通过后受保护合并。
- 部署：未执行。
- 用户交付：未宣称。
