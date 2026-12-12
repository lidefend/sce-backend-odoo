# My Work 搜索 locale 收敛 12

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-12`
- Goal：`FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213`
- Formal Product Layer：P0
- Layer Target：My Work 搜索呈现
- 目标：搜索大小写归一化跟随运行 locale

## 契约与消费范围

- 涉及契约：`ui.contract` 派生 My Work `search_text`；
- schema/store：不修改；
- 页面：共享 My Work 工作空间搜索；
- 不做：搜索数据范围、排序、权限、动作或业务文案变更。

## 边界

- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署；
- 本批次与后续剩余呈现批次共用同一个 PR。

## 验证

实现：

- 在 My Work presenter 增加纯搜索匹配函数；
- 搜索文本和查询词使用运行 locale 做大小写归一化；
- 共享 My Work 组件删除固定 `zh-CN` 搜索分支，改为消费统一函数；
- 新增 English、Turkish 特殊大小写与空查询断言。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.state_dashboard.unit` | PASS | 28 个状态/工作台测试；My Work presentation 8 项断言 |
| `verify.frontend.my_work_approval.guard` | PASS | 契约工作项、动作和展示守卫通过；presentation 6 项 |
| `verify.frontend.rendering_detail_state.unit` | PASS | 79 个测试；196 个表面、gap=0 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=646、runs=632、未闭合守卫残差保持 2 |

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：共享 My Work 搜索；
- 启动链、Contract V2、schema、后端和数据库：否；
- 数据范围、排序、权限、动作和业务文案：否；
- 风险 P2：搜索大小写规则会随用户 locale 变化，这是预期查询行为；
  返回记录身份和后端数据范围不变。

## 产物

- state dashboard 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/state_dashboard.log`
- My Work guard 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/my_work_guard.log`
- rendering 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/rendering_detail.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-MYWORK-SEARCH-12-20261213/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复固定 `zh-CN` 搜索归一化；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

本批次与后续剩余呈现批次共用同一个 PR；全部批次完成后一次性执行精确 HEAD CI 和受保护合并。
