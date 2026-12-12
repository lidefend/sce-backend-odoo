# 前端运行 locale 统一解析 14

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-14`
- Goal：`FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213`
- Formal Product Layer：P0
- Layer Target：共享值、数值字段、BOQ、表单配置、全局消息、My Work、专业审计与协作呈现
- 目标：`runtimeIntlLocale` 成为前端 locale 解析唯一权威；调用方未显式传 locale 时使用运行 locale

## 契约与消费范围

- 涉及契约：金额/百分比/时长类型、digits、currency、unit、时间值；
- schema/store：不修改；
- 页面：共享值、数值字段、BOQ、表单配置时间、全局消息、My Work、专业审计和协作时间；
- 不做：精度、单位、时间来源、状态、权限或业务文案变更。

## 边界

- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署；
- 本批次作为单一大型前端呈现 PR 的组成部分。

## 验证

实现：

- 新增 `runtimeIntlLocale`，统一执行“显式 locale → 当前文档/navigator locale → 中文兜底”解析；
- 共享金额、小数、百分比、时长和通用数值字段统一经过该解析器；
- My Work 金额与搜索大小写折叠消费同一解析结果；
- BOQ 金额和导入时间消费同一解析结果；
- 表单配置操作时间、全局消息时间和评论/活动时间消费同一解析结果；
- 审计和协作模型内置默认解析，组件不再传递第二套 locale fallback；
- 保留显式 locale 参数覆盖能力；
- 中文显示基线测试改为显式 `zh_CN`，新增共享解析器、金额、My Work、BOQ、表单配置、审计和协作的运行 locale 默认行为断言。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.business_semantics.unit` | PASS | 40 个守卫测试；共享 locale、字段语义与业务值断言通过 |
| `verify.frontend.boq_import_preview.unit` | PASS | 10 个守卫测试；BOQ 金额与时间显式/运行时 locale 断言通过 |
| `verify.frontend.bound_form_configuration.unit` | PASS | 7+5+5+4+3 组断言；表单配置时间使用运行时 locale digits |
| `verify.frontend.state_dashboard.unit` | PASS | 28 个状态/工作台测试；My Work presentation 9 项 |
| `verify.frontend.professional_audit.unit` | PASS | 10 个模型用例；4 个守卫测试 |
| `verify.frontend.professional_collaboration.unit` | PASS | 79 个消息断言、12 个 SSR 检查、44 个守卫测试 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=648、runs=634、未闭合守卫残差保持 2 |

失败与归因：

- 既有中文金额断言在运行 locale 为 `en-US` 时产生 `CN¥` 符号差异；
- 根因是测试仍隐式依赖旧的默认中文 locale，已将中文基线改为显式 `zh_CN`；
- 产品格式化逻辑和新增 runtime locale 断言未回退。

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：共享业务值、数值字段、BOQ、表单配置时间、全局消息、My Work、专业审计和协作呈现；
- 启动链、Contract V2、schema、后端和数据库：否；
- 精度、currency/unit、时间来源、排序、权限或写入：否；
- 风险 P2：未显式传 locale 的调用方将随运行 locale 改变符号、分组符、数字系统和时间格式，
  这是本批次期望的统一默认行为。

## 产物

- business semantics 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/business_semantics-final.log`
- BOQ 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/boq_import_preview-final.log`
- 表单配置日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/bound_form_configuration-final.log`
- state dashboard 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/state_dashboard-final.log`
- audit 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/professional_audit-final.log`
- collaboration 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/professional_collaboration-final.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/typecheck-final.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/lint-final.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-LOCALE-DEFAULTS-14-20261213/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复各适配器分散的 locale 解析与固定 `zh-CN` 默认值；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

本批次作为一个较大 PR 提交，只执行一次精确 HEAD CI 和一次受保护合并。
