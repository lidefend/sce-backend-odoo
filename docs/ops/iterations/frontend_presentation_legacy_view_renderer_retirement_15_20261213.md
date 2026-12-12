# Legacy view renderer stack retirement 15

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-15`
- Goal：`FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213`
- Formal Product Layer：P0
- Layer Target：通用字段、分组、页签与关系呈现
- 目标：退役没有运行时入口的 legacy view renderer 第二呈现链

## 盘点事实

- `ViewLayoutRenderer`、`ViewGroupRenderer`、`ViewNotebookRenderer`、`ViewFieldRenderer`、
  `ViewRelationalRenderer` 只互相导入，没有页面、路由、renderer registry 或动态加载入口；
- `ViewFieldRenderer` 仍以字段名 `name` 推断可编辑身份；
- `ViewRelationalRenderer` 仍直接执行关系数据操作；
- Contract V2 当前路径继续由 `ActionView`、`ContractFormPage`、共享表单树与
  `X2ManyRelationRenderer` 承担；
- `ActionView` 的视图切换、`ContractFormPage` 的编辑切换和配置设计器导航仍直接展开
  `route.query`，与现有 contract-query guard 的声明白名单要求不一致。

## 边界

- 不修改 Contract V2、后端、schema、路由或当前 runtime；
- 不修改 `X2ManyRelationRenderer`、`One2ManyCellEditor`、关系生命周期或业务动作；
- 不执行 ORM、数据库、浏览器矩阵或部署。

## 计划

1. 删除五个孤立 SFC；
2. 从架构 guard、关系 primitive guard、查询上下文 guard、选测映射和 acceptance 路径台账中移除退役路径；
3. 在架构 guard 中新增 fail-closed 断言，禁止该组件族重新进入 active frontend source；
4. 将三处未声明的 `route.query` 全量展开改为 `pickContractNavQuery`，仅保留契约导航键和显式附加参数；
5. 由既有生成器刷新呈现盘点、ownership、token、组件覆盖和 no-any 基线；
6. 运行离线定向验证。

## 验证

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.unified_page_contract.v2.web_architecture` | PASS | 7 tests；退役路径和 active source 引用均 fail-closed，debt findings=0 |
| `verify.frontend.relational_action_primitives.unit` | PASS | 11 tests；X2Many 12 个治理命令、只读展开和附件授权保持 |
| `verify.frontend.contract_query_context.guard` | PASS | 3 个正式页面/视图文件；不存在未声明 `...route.query` |
| `verify.frontend.rendering_detail_state.unit` | PASS | 79 tests；surfaces=193、gaps=0；视觉/官方设计/Token 清单一致 |
| `verify.frontend.component_driver_takeover.unit` | PASS | required=33、missing=0、bridge_only=0、adapter_unconsumed=0 |
| `verify.frontend.no_new_any_guard` | PASS | files=831、explicit any=18、unused allowance=0 |
| `verify.frontend.dev.incremental.unit` | PASS | 386 tests；选测、路径归属和 repair 边界通过 |
| `verify.frontend.typecheck.strict` | PASS | 当前 `ActionView`/`ContractFormPage` 严格类型通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 tests；goals=649、runs=635、未闭合守卫残差保持 2 |

失败与归因：

- 首次架构检查中，退役黑名单测试用临时目录拼接错误路径，属于验证工具缺陷；修正为稳定输出仓库相对路径或绝对路径后通过；
- 查询上下文 guard 在基线 main 上已暴露 `ActionView` 与 `ContractFormPage` 的
  `...route.query`，属于 P0 前端消费缺陷；改用既有 `pickContractNavQuery` 后通过；
- 呈现盘点首次并行检查时读到旧测试数量和一次生成清单读态，分别修正 29→26 的机器事实并重新生成/重跑，最终生成一致性通过。

## 回滚

恢复本批次删除的五个组件并回退对应 guard/生成清单即可；不涉及数据、权限、数据库或部署回滚。

## 产物

- architecture 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/web_architecture-final.log`
- relation primitive 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/relational_action_primitives-final.log`
- query context 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/contract_query_context-final.log`
- rendering detail 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/rendering_detail_state-final.log`
- component driver 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/component_driver_takeover-final.log`
- no-any 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/no_new_any-final.log`
- incremental 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/dev_incremental-final.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/typecheck-final.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/lint-final.log`
- ledger 日志：`.runtime/agent-runs/FRONTEND-LEGACY-VIEW-RENDERER-RETIREMENT-15-20261213/agent_ledger-final.log`
