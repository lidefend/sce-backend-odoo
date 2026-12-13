# INIT-DATA-04B 企业角色授权事实报告

本报告由源码与配置静态提取，不修改 Odoo 运行时授权，也不把浏览器可达性当作证明。

- source_digest: `388d24ccb1de3efd6455b2e2be6a5341ee717e962f854314b373e56b1551f795`
- product_role_count: 12
- sc_role_group_count: 22
- candidate_role_count: 18

## 产品默认角色

| 角色 | 声明能力 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 系统管理员 (`system_admin`) | 0 | 0 | 3 | 12 | 1 | 2 | 0 |
| 体验用户 (`experience`) | 0 | 0 | 3 | 4 | 1 | 2 | 0 |
| 业务全功能 (`business_full`) | 41 | 41 | 63 | 228 | 9 | 117 | 15 |
| 业务配置管理员（全功能） (`business_config_admin`) | 41 | 41 | 68 | 264 | 11 | 142 | 16 |
| 管理层 (`executive`) | 9 | 9 | 18 | 167 | 8 | 56 | 2 |
| 企业负责人 (`owner`) | 5 | 5 | 13 | 82 | 5 | 26 | 1 |
| 项目经理 (`pm`) | 13 | 13 | 26 | 175 | 9 | 74 | 6 |
| 经营经办 (`operation_user`) | 8 | 8 | 17 | 102 | 6 | 30 | 4 |
| 财务主管 (`finance`) | 7 | 7 | 17 | 166 | 7 | 55 | 3 |
| 成本管理 (`cost`) | 5 | 5 | 13 | 90 | 5 | 25 | 2 |
| 会计账务 (`accounting`) | 4 | 4 | 18 | 64 | 3 | 19 | 0 |
| 项目成员 (`project_member`) | 9 | 9 | 19 | 139 | 7 | 52 | 3 |

## SC 角色组

| 角色组 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |
|---|---:|---:|---:|---:|---:|---:|
| SC 角色 - 会计账务负责人 (`smart_construction_core.group_sc_role_accounting_manager`) | 4 | 16 | 64 | 3 | 19 | 0 |
| SC 角色 - 会计账务只读 (`smart_construction_core.group_sc_role_accounting_read`) | 2 | 11 | 64 | 3 | 19 | 0 |
| SC 角色 - 会计账务经办 (`smart_construction_core.group_sc_role_accounting_user`) | 3 | 14 | 64 | 3 | 19 | 0 |
| SC 角色 - 租户业务管理员 (`smart_construction_core.group_sc_role_business_admin`) | 41 | 68 | 264 | 11 | 142 | 16 |
| SC 角色 - 合同管理员 (`smart_construction_core.group_sc_role_contract_admin`) | 5 | 13 | 80 | 4 | 23 | 3 |
| SC 角色 - 成本员 (`smart_construction_core.group_sc_role_cost_user`) | 4 | 12 | 89 | 5 | 25 | 1 |
| SC 角色 - 管理层/总经理 (`smart_construction_core.group_sc_role_executive`) | 9 | 18 | 167 | 8 | 56 | 2 |
| SC 角色 - 体验用户 (`smart_construction_core.group_sc_role_experience`) | 0 | 3 | 4 | 1 | 2 | 0 |
| SC 角色 - 财务经理 (`smart_construction_core.group_sc_role_finance_manager`) | 7 | 16 | 166 | 7 | 55 | 3 |
| SC 角色 - 财务助理/经办 (`smart_construction_core.group_sc_role_finance_user`) | 5 | 14 | 149 | 7 | 54 | 2 |
| SC 角色 - 通用角色 (`smart_construction_core.group_sc_role_general_user`) | 2 | 10 | 67 | 4 | 18 | 0 |
| SC 角色 - 物资主管 (`smart_construction_core.group_sc_role_material_manager`) | 4 | 14 | 94 | 4 | 28 | 1 |
| SC 角色 - 物资员 (`smart_construction_core.group_sc_role_material_user`) | 3 | 12 | 94 | 4 | 28 | 0 |
| SC 角色 - 经营经办 (`smart_construction_core.group_sc_role_operation_user`) | 8 | 17 | 102 | 6 | 30 | 4 |
| SC 角色 - 企业负责人 (`smart_construction_core.group_sc_role_owner`) | 5 | 13 | 82 | 5 | 26 | 1 |
| SC 角色 - 客商资料管理员 (`smart_construction_core.group_sc_role_partner_manager`) | 2 | 7 | 28 | 4 | 7 | 1 |
| SC 角色 - 项目负责人 (`smart_construction_core.group_sc_role_project_manager`) | 13 | 26 | 175 | 9 | 74 | 6 |
| SC 角色 - 项目部/工程部经办 (`smart_construction_core.group_sc_role_project_user`) | 9 | 19 | 139 | 7 | 52 | 3 |
| SC 角色 - 采购员 (`smart_construction_core.group_sc_role_purchase_user`) | 4 | 13 | 93 | 4 | 28 | 0 |
| SC 角色 - 结算主管 (`smart_construction_core.group_sc_role_settlement_manager`) | 7 | 16 | 85 | 5 | 23 | 2 |
| SC 角色 - 结算经办 (`smart_construction_core.group_sc_role_settlement_user`) | 5 | 13 | 85 | 5 | 23 | 1 |
| SC 角色 - 受限财务 (`smart_construction_core.group_sc_role_temporary_finance`) | 2 | 10 | 117 | 6 | 34 | 1 |

## 业务配置管理员专项核查

当前闭包：68 个组、41 项业务能力、264 个模型权限。

| 场景 | 丢失能力 | 丢失模型 | 丢失中心 | 丢失场景 | 丢失审批岗位 |
|---|---:|---:|---:|---:|---:|
| remove_role_full_wrapper | 0 | 0 | 0 | 0 | 0 |
| remove_config_full_package | 0 | 0 | 0 | 0 | 0 |
| remove_both_full_paths | 39 | 185 | 5 | 110 | 14 |

同时移除两条全业务继承路径后，闭包降至 11 个组、2 项业务能力、79 个模型权限；配置中心仍保留，项目、合同、成本、财务和税务经营中心退出配置管理员默认可见面。

仍需裁定：`group_sc_cap_data_read` 当前仍留在最小配置闭包内，可能与本轮 D03“不默认授予全企业经营数据查看”的目标冲突。

关键事实：

- 只移除 `group_sc_role_business_admin -> group_sc_business_full` 不会削减全业务权限，因为 `group_sc_cap_business_config_admin` 仍继承全业务能力包。
- 只移除 `group_sc_cap_business_config_admin -> group_sc_cap_business_full` 也不会削减全业务权限，因为角色组仍通过 `group_sc_business_full` 获得全业务能力包。
- 必须同时处理两条继承路径，才能真正把配置治理与经营办理分离。

### 最小配置能力现状

| 模型 | 读 | 写 | 创建 | 删除 |
|---|---|---|---|---|
| 部门 (`hr.department`) | 1 | 1 | 1 | 1 |
| 岗位 (`hr.job`) | 1 | 1 | 1 | 0 |
| 员工 (`hr.employee`) | 1 | 1 | 0 | 0 |
| 用户账号 (`res.users`) | 1 | 1 | 1 | 0 |
| 企业业务角色 (`sc.business.role`) | 1 | 1 | 1 | 1 |
| 角色权限方案 (`sc.business.role.version`) | 1 | 1 | 1 | 1 |
| 用户角色分配 (`sc.user.role.assignment`) | 1 | 1 | 1 | 1 |
| 项目数据范围 (`sc.project.member.assignment`) | 1 | 1 | 1 | 0 |
| 审批策略 (`sc.approval.policy`) | 1 | 1 | 1 | 1 |
| 审批岗位 (`sc.approval.scope`) | 1 | 1 | 1 | 0 |

### 配置管理员专项回答

1. 移除 `group_sc_business_full` 后实际不损失配置能力，也不损失全业务能力；另一条继承路径仍生效。
2. 配置入口本身可由配置能力包支撑；但全业务包同时提供了经营办理能力，不能据此把两项职责视为同一职责。
3. 部门、岗位、员工、用户和角色配置均有对应模型权限；员工创建通过用户档案受控服务完成，原生员工 ACL 只授予更新权限。
4. 项目成员范围和审批策略均有配置权限；审批岗位删除权限保持关闭。
5. **高风险发现**：当前分配服务只检查业务配置管理权限、目标用户可维护范围和角色分配审批，未发现“授予角色不得超过操作者自身有效授权”的上限规则，也未发现禁止向本人授权。源码层面存在配置管理员向自己分配更高权限角色的路径，实施 04B 时必须优先关闭。
6. 第一个配置管理员由受管企业开通流程写入明确的初始组根，产品默认角色导入本身不分配真实人员。

## 18 个候选角色

| 候选角色 | 分类 | 能力 | 模型权限 | 中心 | 场景 |
|---|---|---:|---:|---:|---:|
| 企业负责人 (`enterprise_owner`) | 现有能力完整，可直接交付 | 5 | 82 | 5 | 26 |
| 管理层 (`executive`) | 现有能力完整，可直接交付 | 9 | 167 | 8 | 56 |
| 业务配置管理员 (`business_config_admin`) | 现有能力完整，可直接交付 | 41 | 264 | 11 | 142 |
| 经营经办 (`operation_user`) | 现有能力完整，可直接交付 | 8 | 102 | 6 | 30 |
| 经营主管 (`operation_manager`) | 现有能力可以组合 | 10 | 102 | 6 | 30 |
| 项目经理 (`pm`) | 现有能力完整，可直接交付 | 13 | 175 | 9 | 74 |
| 项目成员 (`project_member`) | 现有能力完整，可直接交付 | 9 | 139 | 7 | 52 |
| 合同管理员 (`contract_manager`) | 现有能力可以组合 | 5 | 80 | 4 | 23 |
| 成本管理 (`cost`) | 现有能力完整，可直接交付 | 5 | 90 | 5 | 25 |
| 采购经办 (`purchase_user`) | 现有能力可以组合 | 4 | 93 | 4 | 28 |
| 物资经办 (`material_user`) | 现有能力可以组合 | 3 | 94 | 4 | 28 |
| 物资主管 (`material_manager`) | 现有能力可以组合 | 4 | 94 | 4 | 28 |
| 结算经办 (`settlement_user`) | 现有能力可以组合 | 5 | 85 | 5 | 23 |
| 结算主管 (`settlement_manager`) | 现有能力可以组合 | 7 | 85 | 5 | 23 |
| 财务经办 (`finance_user`) | 现有能力可以组合 | 5 | 149 | 7 | 54 |
| 财务主管 (`finance_manager`) | 现有能力可以组合 | 7 | 166 | 7 | 55 |
| 会计账务 (`accounting`) | 现有能力完整，可直接交付 | 4 | 64 | 3 | 19 |
| 客商资料管理员 (`partner_manager`) | 现有能力可以组合 | 2 | 28 | 4 | 7 |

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
