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
- P1 施工模型和视图无需修改；`construction.contract.line.price_contract` 已正确声明
  `currency_id`。

## 验收

- `make verify.onchange.feedback_evaluation.unit`：覆盖 monetary 子字段和委托父模型
  inverse 的 child initialization。
- `make ci.local.iteration`：通过；执行 8 个受影响目标，包含 onchange、业务配置、
  intent 授权、前端增量选测、测试覆盖和 Agent 治理。
- 受管部署后在 Practice 真实页面添加合同金额行并保存。
- 继续验证合同依据、付款提交进入 `submit`、财务主管审批后进入 `approved`。

## 边界

不修改 ACL、Record Rule、业务角色、Scene、产品审批策略或持久数据库结构。
