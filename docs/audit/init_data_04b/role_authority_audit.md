# INIT-DATA-04B 企业角色授权事实报告

本报告由源码与配置静态提取，不修改 Odoo 运行时授权，也不把浏览器可达性当作证明。

- source_digest: `99542602419c6e2e24211d252b09aefc8f003b5ca56b33703e1949d5d41a81d5`
- product_role_count: 12
- sc_role_group_count: 22
- candidate_role_count: 18

## 产品默认角色

| 角色 | 声明能力 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 系统管理员 (`system_admin`) | 0 | 0 | 3 | 62 | 1 | 2 | 0 |
| 体验用户 (`experience`) | 0 | 0 | 3 | 13 | 1 | 2 | 0 |
| 业务全功能 (`business_full`) | 41 | 41 | 64 | 237 | 9 | 117 | 15 |
| 业务配置管理员 (`business_config_admin`) | 0 | 0 | 8 | 71 | 1 | 2 | 0 |
| 管理层 (`executive`) | 9 | 9 | 19 | 176 | 8 | 56 | 2 |
| 企业负责人 (`owner`) | 5 | 5 | 14 | 91 | 5 | 26 | 1 |
| 项目经理 (`pm`) | 13 | 13 | 27 | 184 | 9 | 74 | 6 |
| 经营经办 (`operation_user`) | 8 | 8 | 18 | 111 | 6 | 30 | 4 |
| 财务主管 (`finance`) | 7 | 7 | 18 | 175 | 7 | 55 | 3 |
| 成本管理 (`cost`) | 5 | 5 | 14 | 99 | 5 | 25 | 2 |
| 会计账务 (`accounting`) | 4 | 4 | 19 | 73 | 3 | 19 | 0 |
| 项目成员 (`project_member`) | 9 | 9 | 20 | 148 | 7 | 52 | 3 |

## SC 角色组

| 角色组 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|
| SC 角色 - 会计账务负责人 (`smart_construction_core.group_sc_role_accounting_manager`) | 4 | 17 | 73 | 3 | 19 | 0 |
| SC 角色 - 会计账务只读 (`smart_construction_core.group_sc_role_accounting_read`) | 2 | 12 | 73 | 3 | 19 | 0 |
| SC 角色 - 会计账务经办 (`smart_construction_core.group_sc_role_accounting_user`) | 3 | 15 | 73 | 3 | 19 | 0 |
| SC 角色 - 企业业务配置管理员 (`smart_construction_core.group_sc_role_business_admin`) | 0 | 8 | 71 | 1 | 2 | 0 |
| SC 角色 - 合同管理员 (`smart_construction_core.group_sc_role_contract_admin`) | 5 | 14 | 89 | 4 | 23 | 3 |
| SC 角色 - 成本员 (`smart_construction_core.group_sc_role_cost_user`) | 4 | 13 | 98 | 5 | 25 | 1 |
| SC 角色 - 管理层/总经理 (`smart_construction_core.group_sc_role_executive`) | 9 | 19 | 176 | 8 | 56 | 2 |
| SC 角色 - 体验用户 (`smart_construction_core.group_sc_role_experience`) | 0 | 3 | 13 | 1 | 2 | 0 |
| SC 角色 - 财务经理 (`smart_construction_core.group_sc_role_finance_manager`) | 7 | 17 | 175 | 7 | 55 | 3 |
| SC 角色 - 财务助理/经办 (`smart_construction_core.group_sc_role_finance_user`) | 5 | 15 | 158 | 7 | 54 | 2 |
| SC 角色 - 通用角色 (`smart_construction_core.group_sc_role_general_user`) | 2 | 11 | 76 | 4 | 18 | 0 |
| SC 角色 - 物资主管 (`smart_construction_core.group_sc_role_material_manager`) | 4 | 15 | 103 | 4 | 28 | 1 |
| SC 角色 - 物资员 (`smart_construction_core.group_sc_role_material_user`) | 3 | 13 | 103 | 4 | 28 | 0 |
| SC 角色 - 经营经办 (`smart_construction_core.group_sc_role_operation_user`) | 8 | 18 | 111 | 6 | 30 | 4 |
| SC 角色 - 企业负责人 (`smart_construction_core.group_sc_role_owner`) | 5 | 14 | 91 | 5 | 26 | 1 |
| SC 角色 - 客商资料管理员 (`smart_construction_core.group_sc_role_partner_manager`) | 2 | 7 | 37 | 4 | 7 | 1 |
| SC 角色 - 项目负责人 (`smart_construction_core.group_sc_role_project_manager`) | 13 | 27 | 184 | 9 | 74 | 6 |
| SC 角色 - 项目部/工程部经办 (`smart_construction_core.group_sc_role_project_user`) | 9 | 20 | 148 | 7 | 52 | 3 |
| SC 角色 - 采购员 (`smart_construction_core.group_sc_role_purchase_user`) | 4 | 14 | 102 | 4 | 28 | 0 |
| SC 角色 - 结算主管 (`smart_construction_core.group_sc_role_settlement_manager`) | 7 | 17 | 94 | 5 | 23 | 2 |
| SC 角色 - 结算经办 (`smart_construction_core.group_sc_role_settlement_user`) | 5 | 14 | 94 | 5 | 23 | 1 |
| SC 角色 - 受限财务 (`smart_construction_core.group_sc_role_temporary_finance`) | 2 | 11 | 126 | 6 | 34 | 1 |

## 业务配置管理员专项核查

当前闭包：8 个组、0 项业务能力、71 个模型权限、1 个静态可见中心、2 个静态可见场景、0 个审批岗位。

全业务继承路径：**0**。
未授权经营模型权限：**0**。

| 全业务继承路径 |
|---|
| 无 |

整改前 68 个组、41 项业务能力、264 个模型权限、11 个静态候选中心、142 个静态候选场景、16 个审批岗位和 2 条全业务继承路径的基线，保存在 `.runtime/init-data-04b-03/pre-change-role-authority-matrix.json`；本报告的整改后值全部由当前源码和配置重新提取。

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

## 18 个候选角色

| 候选角色 | 分类 | 能力 | 模型权限 | 中心 | 场景 |
|---|---|---:|---:|---:|---:|
| 企业负责人 (`enterprise_owner`) | 现有能力完整，可直接交付 | 5 | 91 | 5 | 26 |
| 管理层 (`executive`) | 现有能力完整，可直接交付 | 9 | 176 | 8 | 56 |
| 业务配置管理员 (`business_config_admin`) | 现有能力完整，可直接交付 | 0 | 71 | 1 | 2 |
| 经营经办 (`operation_user`) | 现有能力完整，可直接交付 | 8 | 111 | 6 | 30 |
| 经营主管 (`operation_manager`) | 现有能力可以组合 | 10 | 111 | 6 | 30 |
| 项目经理 (`pm`) | 现有能力完整，可直接交付 | 13 | 184 | 9 | 74 |
| 项目成员 (`project_member`) | 现有能力完整，可直接交付 | 9 | 148 | 7 | 52 |
| 合同管理员 (`contract_manager`) | 现有能力可以组合 | 5 | 89 | 4 | 23 |
| 成本管理 (`cost`) | 现有能力完整，可直接交付 | 5 | 99 | 5 | 25 |
| 采购经办 (`purchase_user`) | 现有能力可以组合 | 4 | 102 | 4 | 28 |
| 物资经办 (`material_user`) | 现有能力可以组合 | 3 | 103 | 4 | 28 |
| 物资主管 (`material_manager`) | 现有能力可以组合 | 4 | 103 | 4 | 28 |
| 结算经办 (`settlement_user`) | 现有能力可以组合 | 5 | 94 | 5 | 23 |
| 结算主管 (`settlement_manager`) | 现有能力可以组合 | 7 | 94 | 5 | 23 |
| 财务经办 (`finance_user`) | 现有能力可以组合 | 5 | 158 | 7 | 54 |
| 财务主管 (`finance_manager`) | 现有能力可以组合 | 7 | 175 | 7 | 55 |
| 会计账务 (`accounting`) | 现有能力完整，可直接交付 | 4 | 73 | 3 | 19 |
| 客商资料管理员 (`partner_manager`) | 现有能力可以组合 | 2 | 37 | 4 | 7 |

## 特殊身份

| 身份 | 产品定位 |
|---|---|
| 系统管理员 (`system_admin`) | 平台管理身份，不进入企业业务角色默认目录 |
| 体验用户 (`experience`) | Demo 与体验身份，不进入企业业务角色默认目录 |
| 业务全功能 (`business_full`) | 受控全业务授权，不自动叠加给配置管理员 |
| 受限财务 (`temporary_finance`) | 专项受限授权组合，暂不默认交付 |

## 整改依赖

- `formal_business_product_menu_policy_v1.json`：产品默认角色目录与角色落地候选。
- `sc_role_groups.xml`、`sc_role_entry_groups.xml`：SC 角色组的直接身份和能力组合。
- `sc_capability_groups.xml`：完整继承闭包和能力组职责。
- `ir.model.access.csv`、`ir.rule`：模型权限和数据范围投影。
- `approval_policy.py`：审批岗位执行组映射。
- `business_role.py`：角色分配权限、目标范围和自提权边界。

## 验证边界

矩阵来自源码、XML、CSV、JSON 和 Python 常量的静态提取。未创建用户、未重放登录、未执行浏览器导航，也未修改任何授权事实。导航结果表示声明层面的候选可见面，不是浏览器实测结论。
