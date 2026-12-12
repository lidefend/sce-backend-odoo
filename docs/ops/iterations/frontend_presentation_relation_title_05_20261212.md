# 关系节点标题 occurrence 收敛 05

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-05`
- Goal：`FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212`
- Layer Target：Canonical relation group 标题
- 目标：仅在语义身份一致时折叠关系容器标题

## 边界

- 不改变关系字段可见性、权限、数据或动作；
- 不改变集合标题本身；
- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 验证

实现：

- 关系容器标题仅在同时满足以下条件时折叠：
  - 容器内只有一个可见业务关系字段；
  - 容器和字段都声明了 semantic occurrence identity；
  - 两边 identity 完全一致。
- semantic identity 由已声明的 `semanticRole + semanticSlot + semanticGroup` 组成，不再使用标题文本；
- 同文案但 semantic group 不同、或任一 identity 未声明的容器保留标题；
- 导出 `projectRelationNode` 作为纯呈现行为入口，直接验证匹配、不同、未决三种身份结果。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.canonical_form_presenter.unit` | PASS | 177 个 presenter 断言 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=639、runs=625、未闭合守卫残差保持 2 |

失败与归因：

- 页级测试路径过于间接，未进入 presenter summary 投影；按 `PIT-017` 改为直接验证纯 projector，
  未回退或削弱产品断言。

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：仅 `frontend/apps/web` 的 canonical form presenter；
- 启动链：否；
- Contract V2 / schema：否；
- 默认路由、字段可见性、权限、关系值或写行为：否；
- 风险 P2：identity 声明缺失时标题可能多显示一次，但保持内容可见并阻止错误折叠，属于
  fail-visible 的安全降级。

## 产物

- presenter 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/canonical_form_presenter.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/lint.log`
- ledger 首次日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/agent_ledger.log`
- ledger 中间日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/agent_ledger-final.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RELATION-TITLE-05-20261212/agent_ledger-final-r2.log`

## 回滚

撤回本批次提交即可恢复按标题文本判断的旧行为；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

完成本批次提交后，从当前前端呈现盘点继续选择下一个独立缺口；没有新的契约或后端事实变化时，
仍不启动 ORM、数据库或浏览器矩阵。
