# Practice Contract Line Onchange Currency 01

日期：2026-12-08

## 产品结果

关闭 Practice 新增支出合同明细时的 `ONCHANGE_SPEC_INVALID`：

- 前端金额列按 Contract V2 线协议携带只读 `currency_id`，用于保持货币语义。
- P0 构造原生子视图规格时只收集 XML 中出现的列，漏掉了 monetary 字段依赖的
  货币字段。
- 后端随后把同一请求中的 `currency_id` 判定为授权子视图外字段并返回 422。
- 首次部署后继续回放又发现：`construction.contract.expense.line_ids` 是 related
  one2many，直接 `inverse_name` 为空；真实 inverse 位于委托父模型
  `construction.contract.contract_id`。

## 责任层

- P0 `smart_core`：`build_native_onchange_spec()` 在遇到 monetary 字段时，将当前用户
  可读的声明货币字段纳入原生 onchange 规格。未知字段、无读权限字段和未声明子视图
  仍保持 fail-closed。
- P0 `smart_core`：child initialization 从子模型的 many2one 关系中解析 native inverse，
  并允许目标是当前模型或其 `_inherits` 委托父模型；仍要求 inverse 唯一或由字段声明，
  不存在反而不匹配时继续拒绝。传给委托父模型的草稿只保留该父模型声明的字段，
  避免把叶子模型字段注入基模型 `new()`。
- P4 本地选测：把原生 onchange 规格及边界测试显式映射到
  `verify.onchange.feedback_evaluation.unit`，避免新增机制输入落成未映射路径。
- P4 远端选测：在 backend runtime weights 中登记同一 Python 边界类及其 runtime
  inputs，确保精确 PR 计划不把 `native_onchange_spec.py` 判为未映射输入。
- P1 施工模型和视图无需修改；`construction.contract.line.price_contract` 已正确声明
  `currency_id`。

## 验收

- `make verify.onchange.feedback_evaluation.unit`：30 项通过，覆盖 monetary 子字段、
  委托父模型 inverse 和委托父草稿字段投影。
- `make ci.local.iteration`：最终 HEAD 通过；执行 3 个受影响目标并复用 5 个未变回执，
  包含 onchange、业务配置、intent 授权、前端增量选测、测试覆盖和 Agent 治理。
- 修复分支精确 SHA `5f8c22fcea8579be1030543a34922668a969dc4b` 已部署到 daily
  runtime，Practice 的 `runtime-version` 回读源码、构建身份均为该 SHA。
- Practice 新建支出合同 `CONOUT2600002` 成功，并添加 1 条合同明细：工程量 `1`、
  单价 `1000`，页面保存后合同状态为 `draft`。
- 审批模式 `single` 发布后，付款策略物化为 1 步 `财务中心审核`，
  `approval_scope_key=finance_manager`。
- 付款申请 `PRQ2600003` 通过真实页面提交，ORM 回读为 `submit`，并生成一条
  `pending` 财务审批待办。
- `practice_finance` 通过真实页面执行审批通过；付款申请和审批记录均回读为
  `approved`。

部分证据：

- `.runtime/practice-business-payment-flow-20261208/admin-expense-contract-create.json`
- `.runtime/practice-business-payment-flow-20261208/admin-expense-contract-created.png`
- `.runtime/practice-business-payment-flow-20261208/finance-payment-approval.json`
- `.runtime/practice-business-payment-flow-20261208/finance-payment-approved.png`

部署聚合编排的首次前端构建曾被运行机 `SIGABRT` 终止，按 environment defect 记录；
同一精确 SHA 的前端构建重试通过，随后 demo、platform、Practice 三套 duty 的
refresh 与 upgrade 全部通过。该环境失败不冒充聚合发布 PASS，也不影响本次 Practice
真实业务验收。

## 边界

不修改 ACL、Record Rule、业务角色、Scene、产品审批策略或持久数据库结构。
