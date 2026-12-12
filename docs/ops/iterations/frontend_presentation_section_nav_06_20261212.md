# 表单章节导航 occurrence 收敛 06

日期：2026-12-12

## 批次信息

- 批次：`FE-PRESENTATION-06`
- Goal：`FRONTEND-PRESENTATION-SECTION-NAV-06-20261212`
- Layer Target：Canonical form 章节导航
- 目标：标题只作显示，导航去重和活动项身份改用声明 occurrence

## 边界

- 不改变章节顺序、标题、可见性、权限或业务内容；
- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 验证

实现：

- 新增声明 occurrence 到导航身份的纯投影：
  - `data-section-source-identity`
  - `data-form-section-target`
  - `data-contract-container-id`
  - `data-canonical-node-id`
  - 无声明身份时使用当前 DOM occurrence 位置。
- 标题继续作为导航显示文案，但不再作为 key、去重身份、活动项身份或点击目标；
- 同名但身份不同的章节同时保留；同一身份仅折叠重复投影；
- subordinate 章节仍不进入主导航；
- 活动项、`aria-current`、移动端选择值和滚动定位统一消费导航身份。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.native_section_navigation.unit` | PASS | 39 个章节导航断言 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=640、runs=626、未闭合守卫残差保持 2 |

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：`frontend/apps/web` 的表单章节导航；
- 启动链：否；
- Contract V2 / schema：否；
- 章节标题、顺序、可见性、权限、字段值和动作：否；
- 风险 P2：完全未声明身份的章节使用 DOM 位置身份，页面重排后位置会变化；
  该类章节保持可见，不会因身份缺失被静默隐藏。

## 产物

- 行为日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-SECTION-NAV-06-20261212/native_section_navigation.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-SECTION-NAV-06-20261212/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-SECTION-NAV-06-20261212/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-SECTION-NAV-06-20261212/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复按标题排序和去重的旧导航；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

完成本批次提交后，从当前前端呈现盘点继续选择下一个独立缺口；没有新的契约或后端事实变化时，
仍不启动 ORM、数据库或浏览器矩阵。
