# 共享元数据 locale 收敛 03

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-03`
- Goal：`FRONTEND-PRESENTATION-METADATA-LOCALE-03-20261212`
- Layer Target：共享消息、协作和审计时间元数据
- 目标：移除用户可见元数据中的固定 `zh-CN`，统一消费运行时 locale

## 边界

- 不改变时间来源、排序、审计可见性、协作权限或消息身份；
- 不改变时区权威；
- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 验证

实现：

- 全局消息时间使用运行时 locale；
- 协作时间线、消息 `atLabel`、活动截止时间使用运行时 locale；
- 审计事件时间使用运行时 locale；
- 协作和审计 formatter 支持显式 locale，默认行为保持兼容；
- 原始时间字符串、时间来源、排序、权限和可见性未改变。

验证：

| 检查 | 结果 |
| --- | --- |
| `verify.frontend.professional_collaboration.unit` | PASS，44 个守卫测试；模型 79 个消息断言，SSR 组件 12 个断言 |
| `verify.frontend.professional_audit.unit` | PASS，4 个测试 |
| `verify.frontend.typecheck.strict` | PASS |
| `verify.frontend.lint.src` | PASS，0 errors；保留 4 个既有 warning |
| `verify.agent.ledger.unit` | PASS，18 个测试 |

失败与归因：

- 首次协作组件测试失败，因为测试宿主 `navigator.language=en-US`，组件已正确输出英文日期，但期望值仍固定中文；
- 按 `PIT-017` 修正测试期望，使其使用同一运行时 locale；产品实现没有回退。

未执行：

- ORM、数据库、部署或完整浏览器页面矩阵；
- 时区权威变更。
