# INIT-DATA-04B-04A 项目经营信息授权分层

## 结论

项目基础读取不再隐式授予项目金额读取能力。30 个 `project.project` Monetary 字段
按业务含义划分为项目经营信息、项目资金金额和项目成本利润三类，并分别由独立能力组控制。

普通项目成员默认只保留项目基本信息和项目任务履约能力；项目经理、企业负责人、管理层、
财务主管和会计账务按职责组合完整项目金额能力。

R1 进一步关闭了降权后由项目基础组携带出来的人员专业数据入口：普通项目成员只能读取
所参与项目的 BOQ 工程量，不能读取清单计价字段、未参与项目的 BOQ、结算、工资发放、
资金往来、标书或其他专业金额；这些业务继续由现有合同、成本、结算、财务及项目经理
能力承接。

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

## R1 专项收口

### 项目数据范围

- `project.boq.line` 的读取入口由项目经办组和项目成本利润组分别承载，记录规则同时覆盖
  项目负责人、项目关注成员、成本经办和项目成本利润读取者。
- `project.boq.version`、`project.boq.import.batch` 和 `project.boq.allocation` 的读取入口
  收回项目成本利润能力；分摊新增项目范围、成本审批范围及公司范围规则。
- 普通项目成员只保留 `quantity`、`qty_planned`、`qty_done`、`qty_remain`、
  `allocated_quantity`、`unallocated_quantity` 等履约数量；单价、合价、导入金额、计算
  金额、差异、费率和计价基数统一要求 `group_sc_cap_project_cost_profit_read`。

### 专业数据权限回收

以下模型不再由 `group_sc_cap_project_user` 或
`group_sc_cap_project_workspace_read` 默认携带：

- 工程量清单版本、导入批次和执行范围分配。
- 结算单及结算调整。
- 薪资核算、工资发放登记。
- 资金往来、项目收付款事实和项目往来单位余额。
- 费用报销、融资借款和班组借扣款工作台。
- 招标信息、投标、标书管理及投标文件购买。
- 项目经营指标、外经证登记和劳务分包报表。

项目成员仍受上述模型自身 ACL、记录规则和字段权限的双重约束；新增或撤销专业角色不再
改变项目基础读取定义。

### 关联金额字段

除项目主表外，项目基础或履约入口下的金额字段也使用统一能力组保护：

- `project.task.boq_amount_total`。
- `construction.work.breakdown.boq_amount_total`。
- `construction.execution.scope.allocated_amount`。
- `sc.site.variation.estimated_amount_delta`。

合同汇总字段在字段已获授权时，以受控环境计算来源事实，不额外开放
`construction.contract` 明细读取；分析科目余额字段也只对已获项目成本利润能力的
调用者投影。

### 原生入口及角色表面

- 招标、项目薪资、班组借扣款、结算调整、结算单、项目经营指标、项目资金往来和外经证
  的 Action/Menu 不再以项目只读组或项目经办组放行。
- `project_member` 契约表面移除合同中心及班组借扣款上下文入口；项目经理保留团队借扣款
  工作台和既有招标入口，财务、成本、结算角色继续使用各自原生入口。

按自动生成的授权矩阵对账，本次整改前后的项目成员静态事实为：

| 指标 | 整改前 | 整改后 |
|---|---:|---:|
| 权限组闭包 | 12 | 12 |
| 具模型权限的模型数 | 82 | 56 |
| 生效记录规则数（含全局规则） | 249 | 251 |
| 静态可见场景 | 23 | 14 |

模型权限统计只作为静态对照，不代表原生机制测试结论；最终产品结论仍以安装后数据库事实
和生成契约逐项一致为准。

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

R1 同时将项目基础组不再承载的专业模型及其原生组织入口从 `project_member` 的默认组合中
移除；不会修改其他业务角色已有的专业能力组合。

## 安装事实验证

唯一入口 `make verify.product.fact_closure.orm` 在最终候选上通过，非零执行 1 个产品事实
用例，同时覆盖安装与安装事实到生成契约的对账。验证内容包括：

- 业务配置管理员通过正式项目成员关系添加普通项目成员，且项目负责人是不同用户。
- 普通项目成员读取所参与项目基本资料并创建项目任务成功。
- 普通项目成员读取全部 30 个金额字段均被拒绝。
- 普通项目成员读取参与项目的 BOQ 工程量成功，读取单价和合价字段被拒绝；读取未参与
  项目的 BOQ 被拒绝。
- 项目任务、WBS、执行范围和工程签证中的关联金额字段被拒绝。
- 普通项目成员读取 BOQ 版本、导入批次、分摊、结算、工资、资金往来、融资费用、标书、
  经营指标、外经证和劳务分包报表均被拒绝。
- 普通项目成员的 Contract V2 项目表单保留名称、编码、公司和状态字段，但不交付受限金额
  字段。
- 通过正式企业角色分配增加成本能力后，项目预算和清单计价可读；资金金额仍不可读。
- 撤销额外成本角色后恢复项目成员边界，参与项目的 BOQ 数量仍可读，其他金额重新拒绝。
- 项目经理角色获得三类金额能力并对授权项目回读成功。
- 配置管理员继续维护项目成员，但读取全部金额字段仍被拒绝。
- `business_full` 兼容身份继续保留完整项目金额能力。

原始日志：

```text
.runtime/test-baseline/1797243239359905452/odoo.log
```

## 验证边界

- 不扩展原生组继承、ACL 或 `has_group` 机制回归矩阵。
- 不修改前端运行时；Contract V2 字段省略由后端真实投影证明。
- 不执行历史迁移、不修改 Practice、不部署。
