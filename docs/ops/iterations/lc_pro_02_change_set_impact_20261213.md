# LC-PRO-02 change-set impact confirmation

日期：2026-12-13

## 批次信息

- 批次：`LC-PRO-02`
- Goal：`LC-PRO-02-CHANGE-SET-IMPACT-20261213`
- Formal Product Layer：P3
- Layer Target：业务配置统一变更集的发布/回滚影响确认
- Module：`frontend/apps/web`
- 基线：`5075d16194ff25ccc2349fc4c71c2d86dd6ce572`
- 目标：发布和回滚前展示批次内声明的页面、角色、配置类型、高风险项与公司范围

## 契约与消费范围

- `BusinessConfigChangeSet` 及其 `items[]` 是影响事实唯一来源；
- 页面范围由 `model + action_id + view_type/view_id` 的声明身份组成；
- 角色范围来自 `item.role_key`，公司范围来自 `changeSet.company_id`；
- 高风险数量来自 `item.risk_level`；
- 前端只聚合和呈现，不推导新的权限、写入范围或发布资格。

## 验证责任表

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | preflight | 绑定精确 main 与 worktree |
| backend contract/schema | excluded | none | 消费既有 change-set payload |
| focused impact model | required | `verify.business_config.unit` | 覆盖页面、角色、风险和去重聚合 |
| business-config guard inventory | required | `verify.business_config.guard_inventory` | 保障变更集守卫接线 |
| contract consumer boundary | required | `verify.frontend.contract_basis.unit` | 确认前端无新语义判断 |
| frontend lint/type | required | `verify.frontend.lint.src` / `verify.frontend.typecheck.strict` | 修改 Vue/TS |
| frontend build | required remotely | `frontend_release_gate` | 精确 HEAD 远端构建 |
| runtime/browser journey | deferred_remote | `verify.business_config.change_set_acceptance` | 需要受管管理员/普通用户运行态，本地不做伪证 |
| owning module ORM baseline | excluded | none | 无模型、服务、权限、状态或数据变化 |
| scheduled release | excluded | none | 未选择可部署版本 |

## 计划

1. 从 change-set items 生成确定性的影响摘要；
2. 在发布和回滚确认中显示页面、角色、配置类型、高风险项和公司；
3. 保持空角色、通用入口和重复范围的可审计表述；
4. 增加聚合与去重单元用例；
5. 执行非零离线检查和最终 PR 门禁。

## 验证

- 身份：本地候选 `5075d16194ff25ccc2349fc4c71c2d86dd6ce572` + 本批次未提交改动。
- 环境：离线静态、纯函数和 business-config 单元链；不涉及 ORM、数据库、部署或用户验收。
- 日志目录：`.runtime/agent-runs/LC-PRO-02-CHANGE-SET-IMPACT-20261213/`

| 检查 | 入口 | 结果 | 证据 |
| --- | --- | --- | --- |
| 影响摘聚合 | `verify.business_config.unit` | PASS | `business_config_unit-final.log`；change-set presentation 10 cases，发布边界 13 assertions，现有 business-config 非零测试通过 |
| Business-config guard inventory | `verify.business_config.guard_inventory` | PASS, 151 assertions | `guard_inventory-final.log`；negative_self_test=PASS |
| 契约基座 | `verify.frontend.contract_basis.unit` | PASS, 26 tests | `contract_basis-final.log`；bindings=48、exemptions=9、open_defects=0 |
| 前端增量 | `verify.frontend.dev.incremental.unit` | PASS, 386 tests | `dev_incremental-final.log` |
| 严格类型 | `verify.frontend.typecheck.strict` | PASS | `typecheck-final.log` |
| 源码 lint | `verify.frontend.lint.src` | PASS, 0 errors；4 个既有 warning | `lint-final.log`；warning 位于未修改的 `BatchFailureResult.vue` |
| Agent 台账 | `verify.agent.ledger.unit` | PASS, 18 tests | `agent_ledger-final.log`；goals、runs、binding 与开放项一致 |

三层责任状态：

- `local_targeted`：上述离线检查为候选受影响表层证据。
- `remote_integration`：待精确 HEAD PR CI，包括 frontend release build。
- `runtime/browser`：`verify.business_config.change_set_acceptance` 记为 `deferred_remote`；需要受管管理员、普通用户和隔离写入，本地不以静态证据替代。
- `scheduled_release`：排除；本批次未选择可部署版本。

## 回滚

撤回本批次提交即可恢复通用确认摘要；不改变后端变更集、版本或运行态数据。
