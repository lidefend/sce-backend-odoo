# Canonical record title authority 17

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-17`
- Goal：`FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213`
- Formal Product Layer：P0
- Layer Target：Canonical form record-title presentation
- 目标：创建态标题占位过滤只消费 `recordIdentity.titleField`

## 契约与消费范围

- 契约：`dataContract.dataMeta.recordIdentity.titleField`；
- presenter：将声明字段带入 canonical render model；
- floorplan：只在字段身份与声明标题字段完全一致时过滤未解析 `New`/`/`；
- 页面：记录表单创建态。

## 边界

- 不修改 recordIdentity 的后端投影或契约 schema；
- 不修改页面标题文案、翻译、权限或工作流；
- 不执行 ORM、浏览器矩阵或部署。

## 计划

1. 在 canonical render model identity 中携带 `recordTitleField`；
2. floorplan 删除 `name/display_name` 字面清单；
3. 标题占位过滤严格比较声明 titleField；
4. 增加声明字段命中和非命中回归；
5. 将 canonical floorplan 纳入共享表面字段名推断 guard；
6. 执行离线定向验证。

## 验证

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.canonical_form_presenter.unit` | PASS | 声明标题字段与非标题同名字段正反例通过 |
| `verify.frontend.shared_surface_semantic_boundary.guard` | PASS | 3 tests；canonical floorplan 纳入字段名分支守卫 |
| `verify.frontend.contract_form_dirty_semantics.unit` | PASS | 1 个 node test；表单 dirty/occurrence 语义保持 |
| `verify.frontend.contract_basis.unit` | PASS | 8+18 tests；bindings=48、open_defects=0 |
| `verify.frontend.dev.incremental.unit` | PASS | 386 tests；canonical form 输入选测通过 |
| `verify.frontend.typecheck.strict` | PASS | render model、presenter、floorplan 严格类型通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 tests；goals=651、runs=637、未闭合守卫残差保持 2 |

## 回滚

撤回本批次提交即可恢复原字段名判断；无数据、权限或部署回滚。

## 产物

- canonical form 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/canonical_form_presenter-final.log`
- shared surface 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/shared_surface_guard-final.log`
- dirty semantics 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/contract_form_dirty_semantics-final.log`
- contract basis 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/contract_basis-final.log`
- incremental 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/dev_incremental-final.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/typecheck-final.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/lint-final.log`
- ledger 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-RECORD-TITLE-AUTHORITY-17-20261213/agent_ledger-final.log`
