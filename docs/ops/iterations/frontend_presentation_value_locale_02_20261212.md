# 共享业务值 locale 表达收敛 02

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-02`
- Goal：`FRONTEND-PRESENTATION-VALUE-LOCALE-02-20261212`
- Formal Product Layer：P0 通用前端呈现
- Layer Target：共享业务值 formatter 与直接消费组件
- Module：`frontend/apps/web`
- 目标：金额、百分比和时长显示消费调用方声明的 locale，不再在共享 formatter 内静默强制中文 locale

## 边界

- 契约继续决定字段类型、精度、单位、币种和时区权威；
- 前端只决定 locale 对应的数字排版；
- 编辑输入与写回值形状不变；
- 不修改 Contract V2、后端、权限、数据库或运行环境；
- 不执行 ORM、浏览器矩阵、部署或用户验收。

## 实施与验证

实现：

- `presentDeclaredBusinessValue()` 将 `locale` 传递给金额、百分比和时长 formatter；
- 新增统一的 Intl locale 规范化，兼容 `en_US` 与 `en-US`；
- `formatBusinessPercentage()`、`formatBusinessDuration()` 支持显式 locale；
- My Work 金额事实支持调用方 locale；
- `ProfessionalBusinessValueControl` 使用运行时 locale；
- 编辑输入、写回值、契约精度、币种和单位语义未改变。

验证：

| 检查 | 结果 |
| --- | --- |
| `verify.frontend.business_semantics.unit` | PASS，40 个守卫测试；新增金额、百分比、时长和 My Work 的 en_US 断言 |
| `verify.frontend.professional_business_value.unit` | PASS，34 个模型/守卫测试；Chromium 94 个断言，覆盖 zh_CN/en_US、1440/390 |
| `verify.frontend.typecheck.strict` | PASS |
| `verify.frontend.lint.src` | PASS，0 errors；保留 4 个既有 `BatchFailureResult.vue` warning |
| `verify.agent.ledger.unit` | PASS，18 个测试 |

未执行：

- ORM、数据库、部署或浏览器页面矩阵；
- 时区权威或用户 locale 持久化变更。

当前状态：

- 批次实现：完成；
- 本地定向验证：完成；
- 精确候选提交：待提交；
- 远端 PR 集成：未开始；
- 部署与用户验收：不适用。
