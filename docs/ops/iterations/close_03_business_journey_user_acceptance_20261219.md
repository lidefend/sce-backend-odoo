# CLOSE-03 真实业务办理用户验收

基线：`87b4b3ccae0cc6270fc6ae7446652b9007d9cf4c`

本批次沿用已完成的 `sc-local-clean` 生命周期租户，由实际企业角色通过自定义前端办理首个合同及后续结算、付款业务。不得通过后台补业务数据绕过产品入口，也不新增测试或配置机制。

当前状态：批次验收完成。真实用户已通过自定义前端完成供应商、支出合同、结算单和付款申请办理；本批次不包含银行实际支付或部署。

## 一、真实办理结果

| 环节 | 办理角色 | 实际结果 | 证据 |
|---|---|---|---|
| 供应商 | 经营经办 `operation_close03` | 创建“CLOSE-03 钢材供应商”，`res.partner` ID 14 | `.runtime/close-03/lifecycle-supplier-create-flow.json` |
| 支出合同 | 合同管理员 `contract_close03` | 保存并提交“CLOSE-03 钢材采购合同”，编号 `CONOUT2600001`，合同 ID 1；合同金额 1,000 元、含税金额 1,130 元；通过“开始执行”进入执行中 | `.runtime/close-03/lifecycle-contract-create-flow.json`、`.runtime/close-03/lifecycle-contract-action-提交审批.json`、`.runtime/close-03/lifecycle-contract-action-开始执行.json` |
| 项目数据范围 | 配置管理员 | 在正式 D-11 页面为财务经办建立项目成员授权，用户 ID 10、授权 ID 2；未放宽财务全局规则 | `.runtime/close-03/lifecycle-admin-d11-finance-member-scope.json` |
| 支出结算 | 合同管理员 `contract_close03` | 先保存项目草稿，再补充来源合同及明细并保存；`STO2600001` 状态为批准，结算金额 1,000 元，1 条明细绑定 `CONOUT2600001` | `.runtime/close-03/lifecycle-settlement-create-flow.json`、`.runtime/close-03/lifecycle-settlement-complete-flow.json`、`.runtime/close-03/lifecycle-settlement-submit-flow.json` |
| 付款申请 | 财务经办 `finance_close03` | 基于已批准结算单创建并保存 `PRQ2600002`，申请金额 1,000 元，收款账户完整；未启用审批规则，提交后自动批准 | `.runtime/close-03/lifecycle-payment-create-flow.json`、`.runtime/close-03/lifecycle-payment-submit-flow.json` |

业务链中的合同、结算、付款申请均为同一项目、同一供应商和同一合同来源；所有正式页面请求均返回 HTTP 200，无失败响应。

## 二、本轮关闭的产品阻断

1. **合同引用统计不再要求合同岗位直接读取付款单。**
   `ConstructionContract._compute_ref_stats` 只做合同拥有的锁定和引用计数聚合；使用受控内部读取后，合同管理员可完成字段联动，但不会获得 `payment.request` 的直接访问权限。定向回归位于 `test_contract_center.py`。

2. **结算单不再把原始付款/采购关系作为结算岗位的前置权限。**
   `sc.settlement.order` 的 `payment_request_ids`、`payment_request_line_ids` 按财务只读能力过滤，`purchase_order_ids` 按采购只读能力过滤；结算金额、合同一致性和采购状态校验仍在模型内部以受控读取执行。合同管理员和财务经办无需直接访问财务或采购记录即可完成结算办理。定向回归位于 `test_um_p2_settlement_relation_aggregation_orm.py`。

3. **原生字段 `groups` 声明进入既有契约影响映射。**
   原生静态 `groups=` 不再被字段规划器误判为未解析关键字，而是进入安装事实与生成契约的字段对账范围；动态域仍保持 fail-closed。对应机制单测已补齐并通过。

## 三、验证结果

- 合同角色定向 ORM：1 条通过，回执 `.runtime/test-baseline/1797652619968352209/receipt.json`。
- 结算角色定向 ORM：1 条通过，回执 `.runtime/test-baseline/1797653553936771859/receipt.json`。
- 受影响合同/结算测试类：17 条通过，回执 `.runtime/test-baseline/1797655114956002825/receipt.json`。
- 字段影响机制单测：24 条通过。
- `make ci.local.iteration`：57 个必需目标通过（9 个实际执行，48 个有效复用），166 条测试、4 项静态检查通过；唯一产品事实 ORM 为 `VERIFIED`。
  - 本地迭代回执：`.runtime/frontend-dev-validation/executions/20261219T050400Z-2240133-3093577/receipt.json`
  - 唯一产品 ORM 回执：`.runtime/test-baseline/1797656647839443565/receipt.json`
  - ORM 范围摘要：`96f99f04ddc92f0a014e38477a1fd8cd33a2069a7453e32e7029da03755ecc7e`

## 四、边界与剩余事项

- 本批次完成到付款申请“已批准”，未执行付款登记、实际付款、银行回单或账务结清。
- 提交付款申请时产品提示“项目未满足资金承载条件”，用户按产品二次确认后提交；该提示属于资金配置风险，不阻断本次付款申请事实。
- `sc-local-clean` 的 `clean_business_counts` 因本次真实验收数据而非零，这是隔离验收环境的有意状态。
- 当前工作树未提交、未推送、未合并、未部署；主线集成、发布和部署状态不属于本批次结论。

本批次剩余阻断为 0，停止扩大范围。后续只在出现新的可复现产品缺陷或进入下一交付验收批次时继续处理。
