# INIT-DATA-04B 企业角色授权事实报告

本报告由源码与配置静态提取，不修改 Odoo 运行时授权，也不把浏览器可达性当作证明。

- source_digest: `53b50285b57d97631c225345e9a73bff66cc937aaba8d9a7757e1a3cea884e37`
- product_identity_role_count: 22
- standard_enterprise_role_count: 19
- sc_role_group_count: 24

## 产品身份目录

| 角色 | 声明能力 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 系统管理员 (`system_admin`) | 0 | 0 | 3 | 62 | 0 | 0 | 0 |
| 体验用户 (`experience`) | 0 | 0 | 3 | 13 | 0 | 0 | 0 |
| 业务全功能 (`business_full`) | 41 | 41 | 67 | 237 | 9 | 115 | 15 |
| 业务配置管理员 (`business_config_admin`) | 0 | 0 | 8 | 71 | 3 | 19 | 0 |
| 管理层 (`executive`) | 9 | 9 | 23 | 166 | 7 | 51 | 2 |
| 企业负责人 (`owner`) | 5 | 5 | 18 | 79 | 4 | 20 | 1 |
| 项目经理 (`pm`) | 13 | 13 | 31 | 184 | 8 | 72 | 6 |
| 经营经办 (`operation_user`) | 7 | 7 | 18 | 76 | 5 | 24 | 4 |
| 经营主管 (`operation_manager`) | 9 | 9 | 20 | 76 | 5 | 24 | 6 |
| 财务主管 (`finance`) | 7 | 7 | 21 | 165 | 6 | 50 | 3 |
| 财务经办 (`finance_user`) | 5 | 5 | 16 | 144 | 6 | 49 | 2 |
| 合同管理员 (`contract_manager`) | 7 | 7 | 17 | 72 | 3 | 18 | 5 |
| 采购经办 (`purchase_user`) | 4 | 4 | 14 | 82 | 3 | 23 | 0 |
| 采购主管 (`purchase_manager`) | 4 | 4 | 15 | 59 | 3 | 13 | 1 |
| 物资经办 (`material_user`) | 3 | 3 | 13 | 83 | 3 | 23 | 0 |
| 物资主管 (`material_manager`) | 4 | 4 | 15 | 83 | 3 | 23 | 1 |
| 结算经办 (`settlement_user`) | 5 | 5 | 16 | 77 | 4 | 20 | 1 |
| 成本管理 (`cost`) | 5 | 5 | 16 | 88 | 4 | 20 | 2 |
| 结算主管 (`settlement_manager`) | 7 | 7 | 19 | 77 | 4 | 20 | 2 |
| 会计账务 (`accounting`) | 4 | 4 | 23 | 58 | 3 | 14 | 0 |
| 项目成员 (`project_member`) | 2 | 2 | 12 | 56 | 2 | 12 | 1 |
| 客商资料管理员 (`partner_manager`) | 2 | 2 | 11 | 35 | 3 | 13 | 1 |

## SC 角色组

| 角色组 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|
| SC 角色 - 会计账务负责人 (`smart_construction_core.group_sc_role_accounting_manager`) | 4 | 21 | 58 | 3 | 14 | 0 |
| SC 角色 - 会计账务只读 (`smart_construction_core.group_sc_role_accounting_read`) | 2 | 16 | 58 | 3 | 14 | 0 |
| SC 角色 - 会计账务经办 (`smart_construction_core.group_sc_role_accounting_user`) | 3 | 19 | 58 | 3 | 14 | 0 |
| SC 角色 - 企业业务配置管理员 (`smart_construction_core.group_sc_role_business_admin`) | 0 | 8 | 71 | 3 | 19 | 0 |
| SC 角色 - 合同管理员 (`smart_construction_core.group_sc_role_contract_admin`) | 7 | 17 | 72 | 3 | 18 | 5 |
| SC 角色 - 成本管理 (`smart_construction_core.group_sc_role_cost_user`) | 4 | 15 | 87 | 4 | 20 | 1 |
| SC 角色 - 管理层 (`smart_construction_core.group_sc_role_executive`) | 9 | 23 | 166 | 7 | 51 | 2 |
| SC 角色 - 体验用户 (`smart_construction_core.group_sc_role_experience`) | 0 | 3 | 13 | 0 | 0 | 0 |
| SC 角色 - 财务主管 (`smart_construction_core.group_sc_role_finance_manager`) | 7 | 21 | 165 | 6 | 50 | 3 |
| SC 角色 - 财务经办 (`smart_construction_core.group_sc_role_finance_user`) | 5 | 16 | 144 | 6 | 49 | 2 |
| SC 角色 - 通用角色 (`smart_construction_core.group_sc_role_general_user`) | 2 | 10 | 58 | 3 | 12 | 0 |
| SC 角色 - 物资主管 (`smart_construction_core.group_sc_role_material_manager`) | 4 | 15 | 83 | 3 | 23 | 1 |
| SC 角色 - 物资经办 (`smart_construction_core.group_sc_role_material_user`) | 3 | 13 | 83 | 3 | 23 | 0 |
| SC 角色 - 经营主管 (`smart_construction_core.group_sc_role_operation_manager`) | 9 | 20 | 76 | 5 | 24 | 6 |
| SC 角色 - 经营经办 (`smart_construction_core.group_sc_role_operation_user`) | 7 | 18 | 76 | 5 | 24 | 4 |
| SC 角色 - 企业负责人 (`smart_construction_core.group_sc_role_owner`) | 5 | 18 | 79 | 4 | 20 | 1 |
| SC 角色 - 客商资料管理员 (`smart_construction_core.group_sc_role_partner_manager`) | 2 | 11 | 35 | 3 | 13 | 1 |
| SC 角色 - 项目经理 (`smart_construction_core.group_sc_role_project_manager`) | 13 | 31 | 184 | 8 | 72 | 6 |
| SC 角色 - 项目成员 (`smart_construction_core.group_sc_role_project_user`) | 2 | 12 | 56 | 2 | 12 | 1 |
| SC 角色 - 采购主管 (`smart_construction_core.group_sc_role_purchase_manager`) | 4 | 15 | 59 | 3 | 13 | 1 |
| SC 角色 - 采购经办 (`smart_construction_core.group_sc_role_purchase_user`) | 4 | 14 | 82 | 3 | 23 | 0 |
| SC 角色 - 结算主管 (`smart_construction_core.group_sc_role_settlement_manager`) | 7 | 19 | 77 | 4 | 20 | 2 |
| SC 角色 - 结算经办 (`smart_construction_core.group_sc_role_settlement_user`) | 5 | 16 | 77 | 4 | 20 | 1 |
| SC 角色 - 受限财务 (`smart_construction_core.group_sc_role_temporary_finance`) | 2 | 14 | 115 | 5 | 29 | 1 |

## 业务配置管理员专项核查

当前闭包：8 个组、0 项业务能力、71 个模型权限、3 个静态可见中心、19 个静态可见场景、0 个审批岗位。

全业务继承路径：**0**。
未授权经营模型权限：**0**。

| 全业务继承路径 |
|---|
| 无 |

04B-03 整改前 68 个组、41 项业务能力、264 个模型权限、11 个静态候选中心、142 个静态候选场景、16 个审批岗位和 2 条全业务继承路径的历史对照，保存在 `.runtime/init-data-04b-03/pre-change-role-authority-matrix.json`；本报告的角色、能力、权限和场景数值全部由当前源码与配置重新提取。

### 最小配置能力现状

| 模型 | 读 | 写 | 创建 | 删除 |
|---|---|---|---|---|
| 业务字典 (`sc.dictionary`) | 1 | 1 | 1 | 1 |
| 部门 (`hr.department`) | 1 | 1 | 1 | 1 |
| 岗位 (`hr.job`) | 1 | 1 | 1 | 0 |
| 员工 (`hr.employee`) | 1 | 1 | 1 | 0 |
| 用户账号 (`res.users`) | 1 | 1 | 1 | 0 |
| 企业业务角色 (`sc.business.role`) | 1 | 1 | 1 | 1 |
| 角色权限方案 (`sc.business.role.version`) | 1 | 1 | 1 | 1 |
| 用户角色分配 (`sc.user.role.assignment`) | 1 | 1 | 1 | 1 |
| 项目数据范围 (`sc.project.member.assignment`) | 1 | 1 | 1 | 0 |
| 审批策略 (`sc.approval.policy`) | 1 | 1 | 1 | 1 |
| 审批岗位 (`sc.approval.scope`) | 1 | 1 | 1 | 0 |

### 配置管理员专项回答

1. 两条全业务继承路径均已移除，配置身份不再获得任何经营能力包或运营数据读取包。
2. 配置入口保留部门、岗位、员工、用户、企业角色、角色版本、人员授权、项目成员范围、审批规则、业务字典、场景、系统参数和编码规则。
3. 项目只保留成员范围配置所需的选择性只读权限，创建和经营办理均关闭。
4. 合同、采购、物资、设备、劳务、成本、结算、财务、会计、税务和报表经营权限不进入配置管理员默认模型权限。
5. `business_admin` 审批岗位映射到独立的配置审批执行组；配置管理员身份本身不再自动取得该审批资格。`partner_manager` 审批岗位也不再进入配置闭包。
6. 第一个配置管理员由受管企业开通流程写入明确的初始组根，因此继承同一已降权能力闭包。

## 19 个标准企业角色

| 角色 | 分类 | 项目金额类别 | 能力 | 模型权限 | 中心 | 场景 |
|---|---|---|---:|---:|---:|---:|
| 业务配置管理员 (`business_config_admin`) | 标准企业角色事实完整 | — | 0 | 71 | 3 | 19 |
| 管理层 (`executive`) | 标准企业角色事实完整 | operating, funding, cost_profit | 9 | 166 | 7 | 51 |
| 企业负责人 (`owner`) | 标准企业角色事实完整 | operating, funding, cost_profit | 5 | 79 | 4 | 20 |
| 项目经理 (`pm`) | 标准企业角色事实完整 | operating, funding, cost_profit | 13 | 184 | 8 | 72 |
| 经营经办 (`operation_user`) | 标准企业角色事实完整 | operating | 7 | 76 | 5 | 24 |
| 经营主管 (`operation_manager`) | 标准企业角色事实完整 | operating | 9 | 76 | 5 | 24 |
| 财务主管 (`finance`) | 标准企业角色事实完整 | operating, funding, cost_profit | 7 | 165 | 6 | 50 |
| 财务经办 (`finance_user`) | 标准企业角色事实完整 | funding | 5 | 144 | 6 | 49 |
| 合同管理员 (`contract_manager`) | 标准企业角色事实完整 | operating | 7 | 72 | 3 | 18 |
| 采购经办 (`purchase_user`) | 标准企业角色事实完整 | — | 4 | 82 | 3 | 23 |
| 采购主管 (`purchase_manager`) | 标准企业角色事实完整 | — | 4 | 59 | 3 | 13 |
| 物资经办 (`material_user`) | 标准企业角色事实完整 | — | 3 | 83 | 3 | 23 |
| 物资主管 (`material_manager`) | 标准企业角色事实完整 | — | 4 | 83 | 3 | 23 |
| 结算经办 (`settlement_user`) | 标准企业角色事实完整 | operating, funding | 5 | 77 | 4 | 20 |
| 成本管理 (`cost`) | 标准企业角色事实完整 | operating, cost_profit | 5 | 88 | 4 | 20 |
| 结算主管 (`settlement_manager`) | 标准企业角色事实完整 | operating, funding | 7 | 77 | 4 | 20 |
| 会计账务 (`accounting`) | 标准企业角色事实完整 | operating, funding, cost_profit | 4 | 58 | 3 | 14 |
| 项目成员 (`project_member`) | 标准企业角色事实完整 | — | 2 | 56 | 2 | 12 |
| 客商资料管理员 (`partner_manager`) | 标准企业角色事实完整 | — | 2 | 35 | 3 | 13 |

## 项目数据范围对齐

| 角色 | 产品声明 | 实际范围 | 已参与项目 | 未参与同公司项目 | 未授权公司项目 | 结果 |
|---|---|---|---|---|---|---|
| 业务配置管理员 (`business_config_admin`) | `project_identity_selection_only` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 管理层 (`executive`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 企业负责人 (`owner`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 项目经理 (`pm`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 经营经办 (`operation_user`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 经营主管 (`operation_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 财务主管 (`finance`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 财务经办 (`finance_user`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 合同管理员 (`contract_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 采购经办 (`purchase_user`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 采购主管 (`purchase_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 物资经办 (`material_user`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 物资主管 (`material_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 结算经办 (`settlement_user`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 成本管理 (`cost`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 结算主管 (`settlement_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 会计账务 (`accounting`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |
| 项目成员 (`project_member`) | `assigned_projects` | `assigned_projects` | 允许 | 拒绝 | 拒绝 | aligned |
| 客商资料管理员 (`partner_manager`) | `authorized_company_projects` | `company_read` | 允许 | 允许 | 拒绝 | aligned |

## 禁止职责与权限事实

| 角色 | 禁止职责 | 检查 | 实际 | 结果 |
|---|---|---|---|---|
| 全部角色 | 专业经营金额不得因字段权限缺失而裸读 | `contract_financial_fields_declared` | complete | aligned |
| 全部角色 | 专业经营金额不得因字段权限缺失而裸读 | `payment_request_amount_fields_declared` | complete | aligned |
| 全部角色 | 专业经营金额不得因字段权限缺失而裸读 | `material_payment_fields_declared` | complete | aligned |
| 采购经办 (`purchase_user`) | 不默认读取项目成本利润、合同结算或资金信息 | `payment_request_model_denied` | none | aligned |
| 采购经办 (`purchase_user`) | 不默认读取项目成本利润、合同结算或资金信息 | `contract_amount_fields_denied` | none | aligned |
| 采购经办 (`purchase_user`) | 不默认读取项目成本利润、合同结算或资金信息 | `material_payment_fields_denied` | none | aligned |
| 采购主管 (`purchase_manager`) | 不自动获得物资审批、库存收发、财务付款、会计核算或税务申报能力 | `payment_request_model_denied` | none | aligned |
| 采购主管 (`purchase_manager`) | 不自动获得物资审批、库存收发、财务付款、会计核算或税务申报能力 | `contract_amount_fields_denied` | none | aligned |
| 采购主管 (`purchase_manager`) | 不自动获得物资审批、库存收发、财务付款、会计核算或税务申报能力 | `material_payment_fields_denied` | none | aligned |
| 物资经办 (`material_user`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `payment_request_model_denied` | none | aligned |
| 物资经办 (`material_user`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `contract_amount_fields_denied` | none | aligned |
| 物资经办 (`material_user`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `material_payment_fields_denied` | none | aligned |
| 物资主管 (`material_manager`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `payment_request_model_denied` | none | aligned |
| 物资主管 (`material_manager`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `contract_amount_fields_denied` | none | aligned |
| 物资主管 (`material_manager`) | 不默认读取项目成本利润、合同结算、资金支付或工资数据 | `material_payment_fields_denied` | none | aligned |

## 特殊身份

| 身份 | 产品定位 |
|---|---|
| 系统管理员 (`system_admin`) | 平台管理身份，不进入企业标准业务角色目录 |
| 体验用户 (`experience`) | 体验与演示身份，不进入企业标准业务角色目录 |
| 业务全功能 (`business_full`) | 受控兼容身份，仅用于明确授权的特殊全业务场景 |
| 受限财务 (`temporary_finance`) | 专项受限财务身份，不进入企业标准业务角色目录 |

## 事实载体

- `product_policy_menu_sync.xml`：维护中的产品角色目录、角色范围和职责产品事实。
- `formal_business_product_menu_policy_v1.json`：由 XML 生成的只读契约投影。
- `sc_role_groups.xml`、`sc_role_entry_groups.xml`：SC 角色组的直接身份和能力组合。
- `sc_capability_groups.xml`：完整继承闭包和能力组职责。
- `ir.model.access.csv`、`ir.rule`：模型权限和数据范围投影。
- `approval_policy.py`：审批岗位执行组映射。
- `business_role.py`：角色分配权限、目标范围和自提权边界。

## 验证边界

矩阵来自源码、XML、CSV、JSON 和 Python 常量的静态提取。未创建用户、未重放登录、未执行浏览器导航，也未修改任何授权事实。导航结果表示声明层面的可见面，不是浏览器实测结论；安装与契约一致性由唯一产品事实闭环证明。
