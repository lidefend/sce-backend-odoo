# Floorplan 标题 occurrence 收敛 04

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-04`
- Goal：`FRONTEND-PRESENTATION-TITLE-OCCURRENCE-04-20261212`
- Layer Target：Canonical form floorplan 标题呈现
- 目标：禁止仅按标题文本折叠不同业务分组

## 边界

- 不实施页头与原生命名字段的协议投影；
- 不修改字段可见性、权限、记录身份或写行为；
- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 验证

实现：

- `suppressRepeatedTitles` 不再以标题文本作为 occurrence 身份；
- 有语义声明时使用 `semanticRole + semanticSlot + semanticGroup`；
- 无语义声明时使用 `nodeId`；
- 同名但 semantic group 不同的容器均保留标题；
- 同一语义 occurrence 的重复投影仍折叠重复标题。

验证：

| 检查 | 结果 |
| --- | --- |
| `verify.frontend.canonical_form_presenter.unit` | PASS，177 个 presenter 断言 |
| `verify.frontend.typecheck.strict` | PASS |
| `verify.frontend.lint.src` | PASS，0 errors；保留 4 个既有 warning |
| `verify.agent.ledger.unit` | PASS，18 个测试 |

失败与归因：

- 首个模型级测试未进入 summary 投影，属于测试构造方式过度间接；
- 改为直接验证 floorplan 纯函数，覆盖同身份折叠与不同 semantic group 保留两个方向。

未执行：

- ORM、数据库、部署或浏览器矩阵；
- 页头与原生命名字段之间的标题身份协议。
