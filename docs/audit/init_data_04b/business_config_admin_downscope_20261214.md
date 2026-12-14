# INIT-DATA-04B-03 业务配置管理员降权对账

## 结论

默认业务配置管理员已从“全功能业务身份”收口为企业配置身份。整改后没有再继承
`group_sc_business_full`、`group_sc_cap_business_full`、`group_sc_cap_data_read`
或 `group_sc_cap_contact_manager`，也不再默认进入经营业务审批岗位。

本报告由
`scripts/audit/build_role_authority_matrix.py`
从当前产品角色契约、组声明、ACL、记录规则、菜单/动作和审批常量静态提取。

## 整改前后

| 指标 | 整改前 | 整改后 |
| --- | ---: | ---: |
| 权限组闭包 | 68 | 8 |
| 业务能力 | 41 | 0 |
| 模型权限 | 264 | 71 |
| 静态候选中心 | 11 | 1 |
| 静态候选场景 | 142 | 2 |
| 审批岗位 | 16 | 0 |
| 全业务继承路径 | 2 | 0 |
| 经营模型权限 | 待对账 | 0 |

整改前原始矩阵保存在
`.runtime/init-data-04b-03/pre-change-role-authority-matrix.json`，SHA-256：

```text
15bdd882204162cc8adde04eb53514bb3346c4e97547d5b1f93bfa32391c508c
```

## 保留的配置能力

| 配置事项 | 模型权限 |
| --- | --- |
| 企业信息 | `res.company` 读、写 |
| 部门 | `hr.department` 读、写、创建、删除 |
| 岗位 | `hr.job` 读、写、创建，不允许删除 |
| 员工档案 | `hr.employee` 读、写、创建，不允许删除 |
| 员工资源 | `resource.resource` 读、写、创建，不允许删除 |
| 用户账号 | `res.users` 读、写、创建，不允许删除 |
| 业务角色 | `sc.business.role` 读、写、创建、删除 |
| 角色版本 | `sc.business.role.version` 读、写、创建、删除 |
| 人员角色分配 | `sc.user.role.assignment` 读、写、创建、删除 |
| 项目成员数据范围 | `sc.project.member.assignment` 读、写、创建，不允许删除 |
| 审批规则 | `sc.approval.policy` 读、写、创建、删除 |
| 审批岗位 | `sc.approval.scope` 读、写、创建，不允许删除 |
| 业务字典 | `sc.dictionary` 读、写、创建、删除 |
| 项目选择 | `project.project` 只读 |

项目经营金额字段由独立 `group_sc_cap_project_financial_read` 控制。配置管理员可以读取
项目身份、名称、编码、公司和生命周期状态，但不能读取项目模型上的经营金额字段。

### R2 项目金额字段覆盖

`project.project` 当前共有 30 个经营金额字段，已全部设置统一的原生字段读取权限：

| 业务范围 | 字段数 | 字段 |
| --- | ---: | --- |
| 预算、承诺成本、实际成本、成本差异 | 4 | `budget_total`、`cost_committed`、`cost_actual`、`cost_variance` |
| 合同、结算、付款 | 4 | `pay_contract_total`、`pay_settlement_total`、`pay_paid_total`、`pay_unpaid_total` |
| 资金范围 | 3 | `funding_cap_amount`、`funding_reserved_amount`、`funding_remaining_amount` |
| 工程清单 | 4 | `boq_amount_total`、`boq_amount_building`、`boq_amount_installation`、`boq_amount_leaf_total` |
| 当前预算与台账成本 | 4 | `budget_active_cost_target`、`budget_active_revenue_target`、`cost_ledger_amount_actual`、`cost_budget_gap` |
| 合同汇总 | 4 | `contract_amount`、`subcontract_amount`、`contract_income_total`、`contract_expense_total` |
| 驾驶舱 | 6 | `dashboard_revenue_actual`、`dashboard_cost_actual`、`dashboard_profit_actual`、`dashboard_invoice_amount`、`dashboard_payment_in`、`dashboard_payment_out` |
| 原生分析科目 | 1 | `analytic_account_balance` |

其中工程清单叶子合价虽由 `compute_sudo=True` 形成存储事实，仍通过原生字段权限控制读取。
配置管理员可以配置项目成员范围，但读取上述任一字段均被拒绝。独立分配项目经理角色后，
存储型经营金额可正常读取；撤销该角色后恢复拒绝。

静态授权矩阵中的 71 项“模型权限”描述模型级 ACL，与这 30 项字段级读取权限是两个不同
层级。字段权限不会新增模型 ACL，也不改变本轮降权矩阵的模型口径。

## 撤出的经营权限

配置管理员默认不再获得以下经营事实的直接模型权限：

- 项目立项和项目经办。
- 合同、合同收入、合同支出及合同履约。
- 采购、物资计划、出入库、材料价格和材料租赁。
- 劳务、设备、成本、结算。
- 付款、收款、发票、会计和税务申报。
- 工资、薪酬、办公资产、行政办理单据。
- 经营报表和劳务分包报表。
- 历史工作流运行数据。

## 审批职责

`business_admin` 审批岗位继续作为配置类审批岗位存在，但映射到独立的
`group_sc_cap_configuration_approver`。业务配置管理员不会因配置身份自动取得该审批组。
`partner_manager` 审批岗位依赖的 `group_sc_cap_contact_manager` 也已退出配置闭包。

## 配置面拆分

员工业务记录由原生 `hr.employee` 承载，`res.users` 通过 `employee_id` 和人员反写字段
映射员工信息。产品配置面复用同一 `res.users` 身份模型，拆成两个独立视图面：

| 配置面 | Action | 模型 | 职责 |
| --- | --- | --- | --- |
| 用户账号 | `action_sc_runtime_user_management` | `res.users` | 登录账号、姓名、联系方式、启用状态、界面语言、时区和归属公司 |
| 员工档案 | `action_sc_employee_management` | `res.users` | 员工关联、部门、岗位、在职状态和人员档案附件 |

两个 Action 使用不同 View 和不同菜单身份，不建立第二个用户模型。批次导入只处理用户账号，
模板字段为 `login`、`name`、`email`、`phone`、`active`、`lang`、`tz`；员工建立和部门岗位同步
只能从已有账号的员工档案配置面进入。员工档案面关闭直接新建，避免绕过账号登录身份；
这样账号批量导入不会隐式创建员工档案。员工档案及组织关系的独立批量导入登记为
`EMPLOYEE-IMPORT-01`，不在本批实施。

## 矩阵覆盖边界

静态矩阵纳入 `smart_construction_core` 与 `smart_core` 两个仓库内模块的 ACL，并按角色组
闭包计算。原生 Odoo 通用 `base.group_user` 自带的基础 ACL 不逐项镜像；本批不再继承
`hr.group_hr_user`，员工建档改用明确的 `hr.employee` 与 `resource.resource` 行业配置 ACL。
选定配置模型的真实读写、删除拒绝和全部项目经营金额字段拒绝由唯一产品事实闭环实测。

## 验证边界

- 本报告不把菜单可见、字符串存在或静态闭包单独当作产品办理能力证明。
- 安装数据库事实与最终生成契约的闭环由
  `make verify.product.fact_closure.orm`
  唯一证明。
- 未扩展 Odoo 原生组继承、ACL、Record Rule、`has_group` 或浏览器权限矩阵验证。
- 未执行历史迁移、未修改 Practice、未部署。
