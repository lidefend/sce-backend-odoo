# BOQ 导入预检 locale 收敛 07

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-07`
- Goal：`FRONTEND-PRESENTATION-BOQ-LOCALE-07-20261212`
- Layer Target：BOQ 导入预检金额与时间
- 目标：显示格式跟随运行 locale，不固定中文 locale

## 边界

- 不改变金额来源、最大小数位、时间来源、状态或权限；
- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 验证

实现：

- BOQ 预检金额和导入时间统一从运行 locale 解析 Intl locale；
- 调用方仍可显式传入 locale，便于行为验证和未来终端策略复用；
- 保持金额来源、最大 2 位小数、时间来源和无效日期原样回退；
- 新增 `en-US` / `de-DE` 金额与时间格式差异断言，避免再次固定中文格式。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.boq_import_preview.unit` | PASS | 125 个检查：SFC 22、model 66、block request 27、guard 10 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=641、runs=627、未闭合守卫残差保持 2 |

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：`frontend/apps/web` 的 BOQ 只读导入预检呈现；
- 启动链：否；
- Contract V2 / schema：否；
- 金额精度、时间值、状态、可见性和权限：否；
- 风险 P2：locale 化后的分组符、小数符和日期顺序会随用户环境变化，这是预期显示行为；
  写入值和接口事实仍保持原始形状。

## 产物

- 行为日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-BOQ-LOCALE-07-20261212/boq_import_preview.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-BOQ-LOCALE-07-20261212/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-BOQ-LOCALE-07-20261212/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-BOQ-LOCALE-07-20261212/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复固定 `zh-CN` 的显示格式；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

完成本批次提交后，从当前前端呈现盘点继续选择下一个独立缺口；没有新的契约或后端事实变化时，
仍不启动 ORM、数据库或浏览器矩阵。
