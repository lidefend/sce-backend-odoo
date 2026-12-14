# INIT-DATA-04B-04A 项目经营信息授权分层

## 结论

项目基础读取不再隐式授予项目金额读取能力。30 个 `project.project` Monetary 字段
按业务含义划分为项目经营信息、项目资金金额和项目成本利润三类，并分别由独立能力组控制。

普通项目成员默认只保留项目基本信息和项目任务履约能力；项目经理、企业负责人、管理层、
财务主管和会计账务按职责组合完整项目金额能力。

## 权限结构

| 信息层级 | 原生能力组 | 负责内容 |
| --- | --- | --- |
| 项目基本信息 | `group_sc_cap_project_read` | 项目名称、编码、公司、状态及项目基本读取 |
| 项目履约 | `group_sc_cap_project_user` | 项目任务、进度、质量、安全、资料等履约办理 |
| 项目经营信息 | `group_sc_cap_project_operation_read` | 合同、计量、结算、经营收入和开票汇总 |
| 项目资金金额 | `group_sc_cap_project_funding_read` | 已付、未付、资金上限、占用、余额及收付款申请 |
| 项目成本利润 | `group_sc_cap_project_cost_profit_read` | 预算、成本、清单计价、毛利、分析科目余额和成本类驾驶舱 |
| 完整项目金额汇总 | `group_sc_cap_project_financial_read` | 兼容汇总组，仅隐含上述三类金额能力 |

`group_sc_cap_project_read` 不再隐含 `group_sc_cap_project_financial_read`。

## 30 个金额字段分类

| 类别 | 字段数 | 字段 |
| --- | ---: | --- |
| 项目经营信息 | 8 | `pay_contract_total`、`pay_settlement_total`、`contract_amount`、`subcontract_amount`、`contract_income_total`、`contract_expense_total`、`dashboard_revenue_actual`、`dashboard_invoice_amount` |
| 项目资金金额 | 7 | `pay_paid_total`、`pay_unpaid_total`、`funding_cap_amount`、`funding_reserved_amount`、`funding_remaining_amount`、`dashboard_payment_in`、`dashboard_payment_out` |
| 项目成本利润 | 15 | `analytic_account_balance`、`budget_total`、`cost_committed`、`cost_actual`、`cost_variance`、`boq_amount_total`、`boq_amount_building`、`boq_amount_installation`、`boq_amount_leaf_total`、`budget_active_cost_target`、`budget_active_revenue_target`、`cost_ledger_amount_actual`、`cost_budget_gap`、`dashboard_cost_actual`、`dashboard_profit_actual` |

三类集合互不重叠，并完整覆盖当前安装模型中全部 30 个 Monetary 字段。

## 默认角色组合

| 角色 | 项目基础/履约 | 经营信息 | 资金金额 | 成本利润 |
| --- | :---: | :---: | :---: | :---: |
| 企业负责人 `owner` | 基础 | 是 | 是 | 是 |
| 管理层 `executive` | 基础 | 是 | 是 | 是 |
| 项目经理 `pm` | 基础/履约 | 是 | 是 | 是 |
| 项目成员 `project_member` | 基础/履约 | 否 | 否 | 否 |
| 经营经办 `operation_user` | 基础 | 是 | 否 | 否 |
| 成本管理 `cost` | 基础 | 是 | 否 | 是 |
| 财务主管 `finance` | 基础 | 是 | 是 | 是 |
| 会计账务 `accounting` | 基础 | 是 | 是 | 是 |
| 业务配置管理员 `business_config_admin` | 仅必要选择 | 否 | 否 | 否 |
| 业务全功能 `business_full` | 基础/履约 | 是 | 是 | 是 |

经营、资金和成本利润权限仍受公司、项目成员范围及经营模式数据范围约束。

## 角色目录同步

`project_member` 的产品能力声明收口为 `project.operate`、`project.view`；普通项目成员不再
通过产品默认角色声明合同、成本、物资或结算办理能力。

`operation_user` 保留合同、经营和结算能力，不再声明成本查看。其他既有角色编码未增加，
18 个标准角色目录留待 INIT-DATA-04B-04B 单独实施。

## 安装事实验证

唯一入口 `make verify.product.fact_closure.orm` 已通过，非零执行 1 个产品事实用例，
同时覆盖安装与安装事实到生成契约的对账。验证内容包括：

- 普通项目成员读取项目基本资料成功。
- 普通项目成员创建项目任务成功。
- 普通项目成员读取全部 30 个金额字段均被拒绝。
- 普通项目成员的 Contract V2 项目表单投影不包含受限金额字段。
- 直接增加成本利润能力后仅成本利润字段可读，经营和资金字段仍被拒绝。
- 撤销直接能力后恢复全部拒绝。
- 项目经理角色获得三类金额能力并对授权项目回读成功。
- 配置管理员继续维护项目成员，但读取全部金额字段仍被拒绝。
- `business_full` 兼容身份继续保留完整项目金额能力。

原始日志：

```text
.runtime/init-data-04b-04a/product-fact-closure.log
```

## 验证边界

- 不扩展原生组继承、ACL 或 `has_group` 机制回归矩阵。
- 不修改前端运行时；Contract V2 字段省略由后端真实投影证明。
- 不执行历史迁移、不修改 Practice、不部署。
