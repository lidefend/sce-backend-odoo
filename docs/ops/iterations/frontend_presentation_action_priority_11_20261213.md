# 表单动作呈现优先级收敛 11

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-11`
- Goal：`FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213`
- Formal Product Layer：P0
- Layer Target：Canonical form action ordering
- 目标：动作顺序消费契约 `presentationPriority`，不再按本地文案排序

## 契约与消费范围

- 涉及契约：`ui.contract.v2` 动作 `presentation.tier`、`presentationPriority` 与声明顺序；
- schema/store：只补齐前端动作呈现类型，不改变后端 schema；
- 页面：表单动作条；
- 不做：动作可见性、授权、可执行性、标签、目标或刷新策略变更。

## 边界

- 不修改 Contract V2、后端或数据库；
- 不执行 ORM、浏览器矩阵或部署；
- 契约未声明 priority 时保留原始声明顺序。

## 验证

实现：

- `ContractAction` 呈现类型补齐 `presentationPriority`；
- 动作归一化同时消费 `presentationPriority` 和 `presentation_priority`；
- 动作顺序固定为：
  - `presentation.tier`；
  - 声明 `presentationPriority` 高值优先；
  - 相同声明值保持契约原始顺序；
- 移除按 `level`、本地 label 文案和中文 locale 的二次排序；
- 新增高 priority 优先与相同 priority 保持声明顺序两组断言。

验证：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.approval_contract.closure.unit` | PASS | 12 个动作批准闭环用例 |
| `verify.frontend.canonical_form_presenter.unit` | PASS | 177 个 presenter 断言 |
| `verify.frontend.typecheck.strict` | PASS | TypeScript strict typecheck 通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 个测试；goals=645、runs=631、未闭合守卫残差保持 2 |

失败与归因：

- 首轮新增 priority 断言失败，根因是动作归一化层只保留 `presentation` 对象，漏带契约顶层
  `presentationPriority`；已修归一化映射，未修改或削弱断言。

未执行：

- ORM、数据库升级、安装后事实对账；
- 浏览器矩阵、运行态、部署或用户验收。

## 影响与风险

- 影响模块：Canonical form 动作条；
- 启动链、Contract V2、schema、后端和数据库：否；
- 动作标签、可见性、授权、可执行性、目标或刷新策略：否；
- 风险 P2：此前依赖本地 label 顺序的表面可能在无 priority 时恢复为契约声明顺序，
  这是本批次期望的单一权威行为。

## 产物

- approval 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213/approval_contract.log`
- canonical presenter 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213/canonical_form_presenter.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213/typecheck.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213/lint.log`
- ledger 最终日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-ACTION-PRIORITY-11-20261213/agent_ledger-final.log`

## 回滚

撤回本批次提交即可恢复旧的 tier/level/label 排序；不涉及契约、数据、权限、数据库或部署回滚。

## 后续

提交后发布精确 HEAD，由远端必需检查验证动作呈现候选；合并、部署和用户验收分别判定。
