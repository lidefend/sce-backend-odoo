# LC-PRO-03 P3 governed state bands

日期：2026-12-13

## 批次信息

- 批次：`LC-PRO-03`
- Goal：`LC-PRO-03-P3-STATE-BANDS-20261213`
- Formal Product Layer：P3
- Layer Target：管理端加载/错误状态组件所有权
- Module：`frontend/apps/web`
- 基线：`973a9d8497bbf69ec7fe6caac934c294e5b5974e`

## 契约与消费范围

- 页面分区、标题和错误文案继续来自既有 page contract；
- `BusinessConfigChangeSet` 继续决定待发布变更状态；
- 本批次只把瞬时 loading/error 呈现交给共享状态 primitive；
- 不新增业务状态、权限、动作或数据判断。

## 验证责任表

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | preflight | 绑定精确 main 与 worktree |
| backend contract/schema | excluded | none | 无后端变化 |
| rendering ownership | required | `verify.frontend.rendering_detail_state.unit` | 机器清单必须记录实际 primitive:state |
| business-config unit | required | `verify.business_config.unit` | change-set panel 状态行为 |
| page-contract consumption | required | `verify.frontend.page_contract.orchestration_consumption.guard` | 场景页面分区放置保持 |
| scene governance | required | `verify.frontend.scene_governance_consumption.guard` | 场景健康事实保持 |
| product contract consumption | required | `verify.frontend.product.contract_consumption.guard` | 页面契约消费保持 |
| contract basis | required | `verify.frontend.contract_basis.unit` | 无新前端语义判断 |
| frontend lint/type | required | `verify.frontend.lint.src` / `verify.frontend.typecheck.strict` | 修改 Vue |
| frontend build | required remotely | `frontend_release_gate` | 精确 HEAD 远端构建 |
| runtime/browser | deferred_remote | existing scene/admin journeys | 需要受管管理员运行态 |
| ORM/database | excluded | none | 无模型或数据变化 |

## 计划

1. change-set 面板采用 `ScInlineState` 与 `ScErrorState`；
2. 场景健康、场景包和使用分析采用共享 loading primitive；
3. 保留既有 rich error panel 和 page-contract 分区顺序；
4. 在 P3 ownership ledger 中登记实际状态带；
5. 刷新机器清单并运行非零定向检查。

## 验证

- 身份：本地候选 `973a9d8497bbf69ec7fe6caac934c294e5b5974e` + 本批次未提交改动。
- 环境：离线静态、契约消费、机器清单和单元检查；不涉及 ORM、数据库、部署或用户验收。
- 日志目录：`.runtime/agent-runs/LC-PRO-03-P3-STATE-BANDS-20261213/`

| 检查 | 入口 | 结果 | 证据 |
| --- | --- | --- | --- |
| 渲染细节机器所有权 | `verify.frontend.rendering_detail_state.unit` | PASS, 79 tests | `rendering_detail-final.log`；P3 state-band owner 8 → 12；surfaces=193 gaps=0 |
| Business-config unit | `verify.business_config.unit` | PASS | `business_config_unit-final.log` |
| 页面契约编排消费 | `verify.frontend.page_contract.orchestration_consumption.guard` | PASS, 7 tests | `page_contract-final.log` |
| 场景治理消费 | `verify.frontend.scene_governance_consumption.guard` | PASS | `scene_governance-final.log` |
| 产品契约消费 | `verify.frontend.product.contract_consumption.guard` | PASS | `product_contract-final.log` |
| 契约基座 | `verify.frontend.contract_basis.unit` | PASS, 26 tests | `contract_basis-final.log`；bindings=48、open_defects=0 |
| 前端增量 | `verify.frontend.dev.incremental.unit` | PASS, 386 tests | `dev_incremental-final.log` |
| 严格类型 | `verify.frontend.typecheck.strict` | PASS | `typecheck-final.log` |
| 源码 lint | `verify.frontend.lint.src` | PASS, 0 errors；4 个既有 warning | `lint-final.log` |
| Agent 台账 | `verify.agent.ledger.unit` | PASS, 18 tests | `agent_ledger-final.log`；goals、runs、binding 与开放项一致 |

三层责任状态：

- `local_targeted`：上述离线检查覆盖状态组件采用、页面契约分区和机器清单。
- `remote_integration`：待精确 HEAD PR CI，包括 frontend release build。
- `runtime/browser`：受管 P3 管理端旅程待远端/验收环境执行。
- `scheduled_release`：排除；本批次未选择可部署版本。

## 回滚

撤回本批次提交即可恢复原状态呈现；无数据或部署回滚。
