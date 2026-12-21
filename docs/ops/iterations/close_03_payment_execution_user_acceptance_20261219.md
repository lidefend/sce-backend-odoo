# CLOSE-03 付款执行用户验收

基线：`87b4b3ccae0cc6270fc6ae7446652b9007d9cf4c`

本批次沿用 `sc-local-clean` 生命周期租户，从已自动批准的付款申请 `PRQ2600002` 继续办理正式付款登记与实际付款，随后回读付款申请、结算单和合同的已付金额及状态。

当前状态：批次验收完成。付款申请、付款执行、结算执行金额和合同累计已付已全部对齐；本批次不包含外部银行实际扣款或部署。

## 一、真实办理结果

| 对象 | 办理结果 |
|---|---|
| 付款申请 | `PRQ2600002` 最终为“已完成”，申请金额 1,000 元 |
| 新付款执行 | 财务经办生成并确认 `PE2600002`，财务主管标记“已付款”，实付 1,000 元，付款方式“银行转账” |
| 原付款执行 | 修复前生成的 `PE2600001` 已由财务主管填写冲销原因后撤销；状态“已取消”，撤销类型“已付款冲销”，旧台账与审计记录保留 |
| 结算单 | `STO2600001` 显示已付累计 1,000 元、未付款金额 0 元、可付余额 0 元 |
| 支出合同 | `CONOUT2600001` 显示已结算 1,000 元、累计已付 1,000 元、未付款金额 130 元（合同含税金额 1,130 元） |
| 角色回读 | 配置管理员创建并激活标准角色“结算主管”用户 `settlement_manager_close03`（用户 ID 13），该岗位正式回读合同实际已付金额 |

真实办理证据：

- `.runtime/close-03/lifecycle-payment-execution-open-flow.json`
- `.runtime/close-03/lifecycle-payment-execution-create-flow.json`
- `.runtime/close-03/lifecycle-payment-execution-paid-flow.json`
- `.runtime/close-03/lifecycle-payment-execution-reverse-flow.json`
- `.runtime/close-03/lifecycle-settlement-manager-user-flow.json`
- `.runtime/close-03/lifecycle-settlement-manager-paid-readback.json`（修复前反例：合同累计已付 0）
- `.runtime/close-03/lifecycle-settlement-manager-paid-readback-after-fix.json`（修复后正例：合同累计已付 1,000）
- `.runtime/close-03/lifecycle-payment-record-inspect.json`（付款申请已完成）

## 二、本轮关闭的产品阻断

**付款台账合同分摊遗漏结算合同。** 当付款申请以标准结算单为依据、但未显式保存 `contract_id` 时，付款台账分摊只检查付款申请头合同，生成“缺少依据”的未分配台账，导致结算已付款而合同累计已付仍为 0。

修复位于 P1 `payment.ledger`：

- 付款申请头合同与结算头合同共同作为直接分摊候选。
- 两者一致时生成完整、不可变的合同分摊。
- 两者冲突或缺少依据时仍进入待核对，不猜测合同。
- 付款执行自身的合同头仍不能作为分摊依据。

受影响回归：

- `TestContractPaymentAllocationFact` 整组 15 条通过。
- 两条专项边界断言通过，回执 `.runtime/test-baseline/1797658446048211331/receipt.json`。
- 整组回执 `.runtime/test-baseline/1797658697481596798/receipt.json`。

## 三、最终验证

- `make ci.local.iteration`：57 个必需目标全部实际执行并通过，未复用旧回执；1,281 条测试、18 项静态检查通过。
  - 本地迭代回执：`.runtime/frontend-dev-validation/executions/20261219T053922Z-2556769-209938460/receipt.json`
  - 唯一产品 ORM 回执：`.runtime/test-baseline/1797659592813908823/receipt.json`
  - 唯一产品 ORM：`VERIFIED`
  - ORM 范围摘要：`4b8d98685e4c8ca28ff0e104cf489a81959b218f7dd3a671f258809c0b366787`

## 四、边界与结论

- “已付款”是隔离租户内的产品付款登记和台账记账，不代表外部银行真实扣款或银企直连。
- 付款申请 `PRQ2600002` 仍保留此前“项目未满足资金承载条件”的配置风险提示；该提示不阻断本次付款事实。
- 当前工作树未提交、未推送、未合并、未部署；主线集成、版本发布和部署资格不属于本批次结论。

本批次剩余阻断为 0，停止扩大范围。
