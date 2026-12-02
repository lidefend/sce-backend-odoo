# BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202

## Scope

- Formal Product Layer: P0 platform kernel, with P1 consumer cleanup and P4
  audit tooling.
- Layer Target: backend intent transport, dispatch, handler registry, native
  operation execution and direct HTTP execution surfaces.
- Module: `smart_core`, `smart_construction_core`.
- Standard vs User-Specific: platform standard.
- Original baseline: `363154ec7f4dfcfbefa8744e08ea5f2230433981`.
- Current replay base: `a13d670bf1d977a3c4e6c6ae11c54b99f3abc2cd`.
- Branch: `refactor/backend-execution-chain-governance-20261202`.

## Phase 0 Result

This phase establishes the static baseline only. It does not modify product
behavior.

Current repository facts:

- 51 controller routes across the two backend modules;
- 40 routes declared with `auth=public` and 11 with `auth=user`;
- 172 static handler intent declarations (`smart_core`: 122,
  `smart_construction_core`: 50);
- 27 handler files containing 112 direct `create`/`write`/`unlink` calls;
- three duplicate static intent declarations: `app.catalog`, `app.nav`,
  `app.open`.

These counts are static inventory, not proof that every declaration is active
in the runtime registry. Runtime reconciliation must account for computed intent
constants and database-configured extension loading.

## Initial Findings

1. `/api/v1/intent` already has centralized identity, intent permission,
   handler group authorization, transaction and response handling.
2. Direct HTTP controllers still expose business-like surfaces for execute
   button, menus, metadata, preferences, portal dashboards and capability
   matrices.
3. Generic mutation intents are closed and use `NativeOperationProxy`; the
   remaining problem is not generic CRUD.
4. Most direct ORM mutations are configuration, collaboration or domain
   commands. They require explicit ownership classification, not a blanket
   replacement.
5. The construction module declares unused duplicate app-shell handler classes;
   its active contribution map does not register them.
6. Exact duplicate registrations currently warn and overwrite inside the base
   registry. Cross-module extension-loader conflicts fail closed, but the base
   registry and alias path are not equally strict.
7. `BaseIntentHandler` exposes `su_env` to every handler. It remains legitimate
   for selected read-only metadata/projection work but is not safe as an
   implicit mutation authority.

## Decision Boundary

The target model separates:

- projection reads;
- native CRUD;
- native business commands;
- configuration lifecycle commands;
- collaboration commands;
- file transport;
- authentication;
- platform operations.

The owner must confirm the exception and command categories before source
changes. See `docs/architecture/backend_execution_chain_convergence_v1.md`.

## Static Evidence Commands

```text
AST scan of handler INTENT_TYPE declarations
AST scan of controller @http.route declarations
AST scan of handler create/write/unlink call sites
AST duplicate-intent scan across smart_core and smart_construction_core
source review of intent_dispatcher, intent_router, BaseIntentHandler,
intent_authorization, intent_permission, NativeOperationProxy,
extension_loader and handler_registry
```

## Local Check Receipts

| Check | Result | Evidence |
| --- | --- | --- |
| `verify.docs.links` | passed, 5 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/docs-links-phase1.log` |
| `verify.agent.ledger.unit` | passed, 18 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/agent-ledger-phase1.log` |
| `verify.intent.execution_boundary.guard` | passed, 58 tests | `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/intent-boundary-phase1.log` |

All three checks are registered in the active run and currently resolve as
reusable for the same HEAD and declared inputs. These are local governance
receipts, not PR integration or release evidence.

## Phase 1 Progress

The first identity-registry convergence is implemented:

- platform handler auto-registration no longer warns and overwrites on duplicate
  canonical intents or aliases;
- canonical and alias ownership is preflighted as one declaration and published
  atomically, so a failed alias collision leaves no partial handler entry;
- extension loading rejects undeclared names and normalizes declared aliases
  through the same ownership rule;
- empty, malformed and duplicate aliases fail closed.

The affected `verify.intent.execution_boundary.guard` entry passed with 58 tests
across the generic native operation boundaries, registry conflict cases,
extension lifecycle cases and the existing execution-boundary guard.

The owning-module runtime lane then loaded the real `smart_core` registry through
the isolated `local.test` profile:

```text
make local.test.test MODULE=smart_core TEST_TAGS=extension_runtime_context
```

The disposable attempt database
`sc_test_8a2ebaf70936_f0ba63f48410` passed 6 tests with `source_unchanged=true`.
The original log is
`.runtime/test-baseline/1796154750605668019/odoo.log`; its machine receipt is
`.runtime/test-baseline/1796154750605668019/receipt.json`. This verifies that the
real handler catalog still builds and is isolated by Odoo Registry.

`verify.changed_tests.orm` was not used as the result owner because it correctly
rejected the mixed production-plus-test change as outside its test-only lane.
The owning-module `local.test` result above is the runtime evidence instead.

The default incremental entry then passed with no unmapped paths:

```text
make ci.local.iteration
```

It executed six targets and reported 147 tests: 101 permission-truth ORM cases,
2 extension-lifecycle ORM cases, 6 extension-runtime ORM cases, 17 extension
runtime unit cases and 21 test-coverage registry cases. It also reused the 58
execution-boundary tests, 315 planner cases and 18 agent-ledger cases unchanged.
The machine receipt is
`.runtime/frontend-dev-validation/executions/20261201T195718Z-221457-825559015/receipt.json`.

The next increment adds the machine-readable execution-family contract. The
affected offline boundary entry now passes 68 tests, including decisions for
generic native operations, configuration lifecycle, authentication,
collaboration, file transport, platform operations, model-owned commands,
projection reads and invalid explicit declarations.

The real Odoo catalog test imports every repository handler package, resolves at
least 100 concrete handler classes and asserts that all eight execution families
are represented. It passed 7 tests through the disposable `local.test` profile:

```text
make verify.extension.runtime_context.orm
```

The original log is
`.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/execution-family-extension-runtime-orm-final.log`.

The first full incremental run for this increment stopped in
`verify.daily.permission_truth.capability.orm`: the server logged HTTP 200 for
`system.init`, while the client raised `requests`/`urllib3` `TimeoutError` in
`TestIntentSmoke.test_system_init_intent`. There was no permission, registry or
contract assertion failure. The exact failing test then passed in isolation:

```text
make local.test.test MODULE=smart_core \
  TEST_TAGS=/smart_core:TestIntentSmoke.test_system_init_intent \
  LOCAL_TEST_TEMPLATE_MODULE=smart_construction_bundle
```

This failure is classified as `environment_defect` under concurrent long-chain
CI load. It is not converted into a full-target PASS.

The transport registry is now declared on every controller and checked by the
same boundary entry. All 39 routes currently resolve as:

- one `business_intent` route;
- 10 `authentication` routes;
- 20 `platform_control` routes;
- three `public_product_catalog` routes;
- one `runtime_reference` route;
- four frozen `business_compatibility` routes.

The compatibility routes are an explicit only-shrink
baseline. Adding another one fails the guard. Authentication, platform control,
catalog and runtime-reference remain explicit non-business-intent transports.
The boundary entry now passes 74 tests with zero route-classification errors.

Five direct routes were retired first because their unique intent successors
already exist and no current product consumer remains:

- `/api/execute_button` -> intent `execute_button`;
- `/api/menu/tree` and `/api/user_menus` -> `app.init` / `system.init`;
- `/api/meta/describe_model` -> intent `meta.describe_model`;
- `/api/ui/contract`, which already returned a permanent 410 response.

The controller transport guard reported 46 routes and 11 compatibility routes
at that checkpoint. The frontend API smoke entry follows login with
`/api/v1/intent` and `app.init`, so it verifies the supported business entry
instead of the retired menu route.

The portal projection family was then moved behind five thin P1 intents:
`capability.matrix`, `project.capabilities`, `project.insight`,
`portal.dashboard` and `portal.action.contract`. The portal JavaScript
now consumes those intents, and the corresponding direct construction-module
controllers were retired. The user preference endpoints were moved behind
`scene.preference.get` and `scene.preference.set`, and both product frontend
clients now consume those intents. The transport guard now reports 39 routes,
four compatibility routes and zero errors.

The four remaining compatibility entries are `/api/portal/execute_button`,
`/api/scenes/my`, `/api/scenes/export` and `/api/scenes/import`.

Mutation authority is now closed at the base handler. The `su_env` property
raises for every mutation-capable execution family; projection families retain
their existing metadata access. The mutation-only `metadata_env` exception
requires an explicit read-only declaration and the current `execute_button`
implementation uses it only to load the action contract and route authority.
Final button execution remains on the actor `env`.

Validation for this increment:

- `verify.intent_group.authorization.unit`: 61 tests passed, including denial of
  `su_env` reads and writes for mutation handlers and the declared read-only
  metadata exception;
- `verify.execute_button.authority.unit`: 43 tests passed;
- `verify.native_business.execution.orm`: 7 real ORM cases passed after the
  lazy signature mapping was corrected.

Retiring the remaining four compatibility routes remains pending. No database
migration, deployment or user acceptance was performed.

## Mainline Impact Repair

The first exact-head backend impact run exposed five mainline-facing failures.
Four were test-client declaration drift: the shipped renderer advertises
`view.form.v1`, while the affected form-contract tests supplied only node
capabilities and were therefore correctly denied by the Action View renderer
gate. The tests now declare the same renderer capability as the production web
client. The remaining failure was a P1 default-data defect: three business-role
capability keys had four segments and violated the repository's three-segment
capability naming convention. The keys are now
`business.role_version.manage`, `business.role_assignment.manage` and
`business.role_audit.read`.

The affected class set passed 136 tests in a disposable `local.test` database:
`TestCapabilityLintGate`, `TestBusinessRole`,
`TestCoreExtensionV2Finalize`, `TestCompanyProjectRefundFeedback` and
`TestContextWorkspaceNativeLowcode`.

## Status

- Phase 0 static inventory: complete.
- Runtime registry reconciliation: not run.
- Product code changes: Phase 1 fail-closed identity registry,
  execution-family contract, controller transport registry and mutation-safe
  superuser boundary implemented.
- PR: not created.
- Deployment: not run.
- User acceptance: not run.

## Next Exact Step

Retire or delegate the remaining four frozen direct-business compatibility routes while
preserving the actor-only mutation environment and native permission chain.


## Owner takeover and final architecture requirement

The owner requires whole-chain architectural convergence, especially Handler responsibility, and supersedes prior experimental approaches as the target design. Section 8 of the existing architecture standard records ten evidence-backed mechanism gaps, the target Handler responsibility/effect model and final exit conditions. Existing implementation is not presumed conformant. Original evidence remains historical; obsolete execution paths must be removed once their authoritative replacement is verified.

Inherited candidate validation passed 43 affected targets with receipt `.runtime/frontend-dev-validation/executions/20261202T084826Z-1480247-743781703/receipt.json`; raw log `takeover-iteration.log` under this run. This proves the selected existing assertions, not final architectural closure. The source inventory is `takeover-whole-chain-static.json`. Next work starts with canonical identity and explicit execution declarations, not merely the four registered legacy routes.


### 2026-12-02 接管续进：操作身份与实际执行

所有者确认创建/编辑统一维护、权限驱动交互、操作身份分离；已写入架构标准 §8.4。
创建与更新共享内部实现但使用独立注册类，bootstrap/app.init/auth.login 由安装态注册表
统一解析。固定命令不再接受任意 op 参数降级写权限、预览限制或回滚判断。
基类来源响应消费执行描述的 kind/authorities；项目洞察保留模型身份并拒绝非项目模型。
偏好写入先验证所有输入再执行一次 actor 环境写入，非管理员跨用户目标不能覆盖他人记录。
内部额外游标提交失败现在传播失败并关闭游标，不再返回业务成功。

验证证据（均为本工作树已登记一次性测试或离线检查）：
- 安装态身份与注册：8 tests PASS，`.runtime/test-baseline/1796202856861318890/receipt.json`。
- 实际创建/更新、缺失 ID 拒绝、幂等与投影：18 tests PASS，`.runtime/test-baseline/1796203239327300660/receipt.json`。
- 加入来源契约、真实普通用户偏好隔离与无部分写入断言：20 tests PASS，`.runtime/test-baseline/1796203360280530421/receipt.json`。
- `verify.intent_group.authorization.unit`、执行边界、台账与文档检查通过；固定操作负例及失败回滚检查纳入受管目标。
- `verify.extension.consumers.unit` 通过，包含 canonical alias 分发与提交失败不得返回成功的回归。
- 日志均在 `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/`，分别为
  `canonical-operation-orm.log`、`canonical-mutation-projection-orm.log`、`source-authority-actor-orm.log`、
  `fixed-operation-policy.log` 和 `canonical-dispatch-transaction.log`。

这是已完成的局部机制验证，不是整体架构收口。§8.2 的显式 family/effect 全量迁移、
业务 sudo 与跨 Handler 调用、剩余业务路由/控制面定责、占位成功退役仍需实施和验证。
主线六条全量长链属于独立已合并版本 58c69ef83baa84522adfb602efb6280d5cf5c06c；
不能把其结果作为本分支当前未提交候选的集成证据。

增量预检首次拒绝把带参数的 local.test 命令登记为 verify check；属于验证元数据缺陷（PIT-055），已移回 local_targeted 执行责任，保留实际回执，复用既有投影 verify 目标。失败日志：`operation-convergence-iteration.log`。

第二次增量预检发现 operation policy 与 session.bootstrap 缺少选测映射（验证工具覆盖缺陷，PIT-055）。已补对应权限/事务单测与安装态注册回归映射，并验证无关文档不会选择该 ORM；日志 `operation-convergence-iteration-v2.log`。


操作身份候选增量验证通过：54 个受影响目标，回执 `.runtime/frontend-dev-validation/executions/20261202T092537Z-1749757-544334418/receipt.json`，原始日志 `operation-convergence-iteration-v3.log`；包含模块生命周期和实际注册验证，exit 0。
后续范围依所有者裁定：业主仅保留独立域/扩展体系并明确未实现，不补建业务功能，产品发布方式待专项分析。已纳入架构标准 §8.5。
下一批应用已暂存的业主不可用语义与风险命令 actor ACL/record-rule 修正；上述 54 目标证据对应本批之前的候选，新的受影响验证单独记录，不继承为新代码通过。


业主域最小边界验证通过：7 tests，`.runtime/test-baseline/1796204831995340225/receipt.json`；预留注册保留、角色检查正常，实际调用返回 FEATURE_NOT_IMPLEMENTED/501，能力目录 coming_soon，未实现任何业主业务流程。
风险命令原生权限验证通过：5 tests，`.runtime/test-baseline/1796204719585899512/receipt.json`；移除业务 sudo，允许项目成员执行自身项目动作，拒绝只读角色写入和跨项目写入，失败后实际记录状态不变。
上述回执均 source_unchanged=true，测试载体清理完成；日志 `owner-domain-reservation-orm.log` 与 `risk-actor-orm.log`。主线性能复验由另一已登记工作树负责，不作为本候选证据。


### 主线合并检查点（2026-12-02）

- 后端已实现检查点：`85f0fe74779dcb04168fdc63c4fe5d986db02992`；合入主线 `58c69ef83baa84522adfb602efb6280d5cf5c06c`，当前 run baseline 同步到该主线，避免将主线已有改动计入专题范围。
- 三处测试冲突保留主线实际 Web 客户端能力集合及缺少 draft 能力的负例；保留双方 system.init 的身份别名与公司作用域修复。
- 首次合并检查命中 `PIT-009`：装配输入组合变化，沿用主线 v174 的输入摘要不成立。已将缓存版本提升至 v175，并按实际合并源码重新生成输入摘要和 handler 来源哈希；未放宽守卫。原始失败：`.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/main-merge-targeted.log`。
- 修复后 `make verify.unified_page_contract.v2.assembler verify.intent_group.authorization.unit verify.extension.consumers.unit verify.frontend.dev.incremental.unit` 退出 0；选测单元 319 项通过。原始日志：`.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/main-merge-targeted-v2.log`。生成报告由登记入口刷新。
- 本检查点仅证明上述合并相关断言；前序 ORM 证据保留原候选身份，不能冒充合并后远端集成。完整执行职责、实际副作用和事务权威收敛仍未完成，继续按架构标准第 8 节推进。


### Handler 执行身份收敛（2026-12-02）

- `BaseIntentHandler.run()` 在权限与业务执行前校验载荷身份，仅接受 Handler 正式身份及声明别名；权限/预览的写判断统一使用 Handler 声明。规范化复制载荷，避免改写调用者对象。
- 普通 create/write 的共享内部实现也拒绝跨操作载荷；不能利用直接 `.handle()` 调用改变操作身份。该防线不意味着其他跨 Handler `.handle()` 调用已完成退役。
- `verify.intent_group.authorization.unit`、`verify.extension.consumers.unit`、`verify.intent.execution_boundary.guard` 均退出 0。边界检查初次发现四个创建负例仍实例化编辑 Handler，属于 `PIT-017` 的过期验证调用；已改为正式创建 Handler，保留原 ACL/参数断言。最初误用不存在 Make 名称未执行检查；随后使用已登记目标。
- 新增真实 ORM 身份不匹配断言：create/write 相互冒充时记录数量及已有记录名称均不变。`local.test.test MODULE=smart_construction_core TEST_TAGS=/smart_construction_core:TestApiDataWriteUnlinkIdempotencyBackend` **11 项通过**，源码未变化，隔离数据库清理为 absent。回执 `.runtime/test-baseline/1796205457705951784/receipt.json`。
- 原始日志统一位于本 run 的 `.runtime/agent-runs/BACKEND-EXECUTION-CHAIN-GOVERNANCE-20261202/handler-identity-*`。下一步继续职责/效果声明及安装态全量对账；此前主线复验仍运行，未宣称收口。

合并后身份收敛的 `make ci.local.iteration` 已退出 0：实际执行 49 个受影响目标，回执状态 passed，测试计数 1392。回执 `.runtime/frontend-dev-validation/executions/20261202T095850Z-1999892-42674771/receipt.json`；完整日志 `identity-convergence-iteration.log`。本地精准验证已通过，未替代后端候选的远端集成、完整模块覆盖或整个架构退出标准。


### 门户执行入口收敛（2026-12-02，验证中）

P1 生命周期契约服务迁到 `smart_construction_core/services/portal_lifecycle_contract_service.py`，保留原投影行为；新增已登记的 `portal.lifecycle.contract` 薄 Handler。门户客户端及 smoke 调用迁入 `/api/v1/intent`，删除旧直达业务 API；快照和审计工具直接导入同一服务。门户页与认证桥接分别显式声明 page_carrier/authentication；运输守卫扩展到所有 addons/customer_addons 模块。非用户定制；不更改业主域、不改变持久数据库或部署。

静态 `verify.intent.execution_boundary.guard` 与 `verify.platform_company_access_manifest.guard` 通过：43 条路由，原有兼容业务路由仍 4 条；新增模块漏声明、客户模块漏声明、API/认证伪装为 page_carrier 均有负例。真实 ORM 将验证安装态 intent 解析、租户公司绑定、敏感字段默认不返回及禁用配置，既有门户契约测试验证迁移服务的原行为。三层责任：本地定向；P0/P1 及门户 owning-module 覆盖待远端；本专题尚未获得主线发布资格。

门户定向验证完成：`verify.product_surface_projection.orm` 12 项通过，回执 `.runtime/test-baseline/1796206779796265526/receipt.json`；原 `TestPortalLifecycleDashboardContract` 4 项通过，回执 `.runtime/test-baseline/1796206930612010175/receipt.json`。两次均源码未变、一次性库已清理；选测单元 320 项通过。此处仅记录该切面本地证明，最终受影响增量与远端 owning-module 覆盖继续承担集成责任。


### 显式 Handler 职责（2026-12-02，验证中）

在已复核的四个模块 Handler 源声明中增加 130 处显式职责（公共同职责基类继承声明不重复），删除 `_infer_family` 及未知即 projection_read 的回退。修正 bootstrap 的认证职责、BOQ 导出的文件职责、项目立项创建的业务命令职责、租户场景包/治理的配置职责。已有作者声明保留；未实现业主能力继续显式不可用，不实现业主业务。声明存在不等于实际副作用已闭合。

注册校验现在拒绝缺失或非法职责；generic 关闭协议不得冒充只读；非投影来源不得声明投影职责。新增安装态所有 canonical/alias 名称对账与源声明 explicit 断言。原名称推断测试退役为缺声明拒绝和约束负例，不保留推断兼容路径。

静态执行边界、权限单元、extension consumers 检查通过。契约装配相关输入依 PIT-009 同步升至 v176 并重算真实来源摘要。下一步运行安装态 registry/extension 精准 ORM；远端仍承担受影响 owning-module baseline，后续继续操作效果、跨 Handler 调用及事务所有权收敛。

安装态职责验证完成：`verify.extension.runtime_context.orm` **9 项通过**，包含所有安装态 canonical/alias 所有者核对、声明 explicit 断言及源 Handler 职责合同覆盖。回执 `.runtime/test-baseline/1796207408720379541/receipt.json`，源码未变、一次性库已清理。职责缺省推断已移除；效果/事务等其余退出条件仍未完成。

变更选测补齐：所有四个模块的 Handler 声明都必须选择安装态 registry 契约与执行边界守卫，同时保留原有行为专项与远端模块基线；无关文档不能触发 registry ORM。门户审计/smoke 工具的消费路径映射到其实际投影服务 ORM 与运输守卫；尚未执行门户页面浏览器 smoke，不将其报告为已验证 UI。新增映射是为关闭本轮计划发现的未映射源路径（PIT-055），不减少已有验证责任。

显式职责增量首轮被拆分守卫阻断：门户新增 Handler 的独立加载桩遗漏（PIT-055），未进入下游验收。已补齐加载桩及 `portal.lifecycle.contract` 注册断言，保留缺失即失败规则；原始日志 `explicit-family-iteration.log`，复验另存 v2 日志。

显式职责增量 v2 在第 21 个目标的契约保真检查失败（PIT-009）。逐项核对 source_evidence，发现 ui_contract、chatter_timeline、file_download、file_upload、chatter_attachment_delete 五个文件都仅新增显式职责，但仍保留旧摘要。已按当前真实内容更新这五项，不改断言。v3 的摘要脚本因额外不匹配而主动拒绝写入，外层仍误启动验证；该未修复运行已中断，不计通过。复验使用 v4 日志并先执行廉价保真检查。

增量 v4 在选测单元发现 10 个失败（PIT-055）：新增 Handler 注册检查未纳入旧的精确预期集合，且后端执行边界 guard 被默认归为 governance/shared，误进入前端通道。现依据实际 Make recipe 将该 guard 明确归后端，并逐项补齐旧测试的新增检查预期，保留全部原行为专项与无关路径负例。`verify.frontend.dev.incremental.unit` 321 项通过，日志 `explicit-family-selection-v5.log`。整个受影响增量尚待通过，未宣布架构收口。

增量 v5 的第 25 个目标因持久开发环境缺模型阻断：`verify.industry_business_model_02.data_audit` 在 sc_dev_demo 读取 construction.work.breakdown 时 KeyError（PIT-017）；原始日志保留于 `.runtime/agent-runs/INDUSTRY-BUSINESS-MODEL-02/data_audit_raw.log`。逐项回查选测输入，唯一命中变更为 my_work_summary.py 新增 EXECUTION_FAMILY=projection_read，业务模型/关系/数据均未变。本 run 显式排除该目标的本地增量执行，状态 not_run + environment_defect，不标通过；保留 industry_business_model_02 精准 ORM 与远端 owning-module 覆盖。未对持久库迁移、安装模块或造数据；该排除不构成真实数据验收。

显式职责阶段增量 v6 退出 0：53 个目标实际执行、12 个复用，测试计数 1162；回执 `20261202T115246Z-2798385-645815728/receipt.json`。持久开发库 data_audit 仍 not_run + environment_defect，不计通过。

### 请求事务与响应归一化（本地受影响验证通过）

实际登记开发运行器 Odoo 源码证明 `_serve_db` 委托 `service.model.retrying`，后者统一 flush/commit 并处理并发重试；旧控制器“HTTP 不会自动提交”的注释与提前 commit 均与实际所有权不符。只读源码证据见 `transaction-draft/installed-odoo-transaction-source.json`，未连接数据库写入。

P0 标准请求事务由 Odoo 负责成功提交；intent 适配器按响应事实回滚失败，不再按名称推断。统一既有结果归一化供 HTTP 与独立游标消费，覆盖 JSON、Response、元组和类型化结果；转换异常不再变成隐式成功，显式 token 错误也不能被重写为成功。删除控制器内的提前 commit，保留框架在响应序列化后提交；独立游标仍在自身边界提交/回滚/关闭。草案诊断已复现旧源码失败，应用后仅登记检查才形成正式验证。后续效果声明和跨 Handler 调用仍未完成。

事务阶段登记精准验证通过：authorization/extension consumers/runtime performance 三个入口退出 0（`transaction-targeted.log`），其中响应/真实控制器方法 23 项、路由 13 项。选测依赖覆盖 HTTP 结果策略、控制器与路由的实际消费者；选测 322 项及执行/运输守卫通过（`transaction-selector.log`），无关文档负例仍保持。完整受影响增量待执行，远端模块集成尚未执行。

事务阶段 `make ci.local.iteration` 退出 0：66 个目标执行通过，1650 项测试；回执 `.runtime/frontend-dev-validation/executions/20261202T121248Z-2954642-356115236/receipt.json`，原始日志 `transaction-iteration.log`。请求提前提交已移除，响应失败与独立游标提交判定共用结果事实。既有持久库 data_audit 的 not_run 环境限制保留；远端 owning-module 集成尚待候选发布，不能宣称整体架构收口。下一阶段删除无注册消费者的旧 P1 app 入口，迁移其测试到实际 P0 入口并禁止回流。

### 退役重复 app 入口（验证中）

删除无安装态注册消费者的 P1 app.catalog/app.nav/app.open 三份旧实现。身份测试改为实际 P0 app_shell 的导航发现与身份隔离，明确发现能力不授予业务数据；行业来源断言也改为当前 P0 三个类。P4 旧入口可选守卫改为禁止文件回流，并覆盖三种重新加入负例。既有 navigation Make 入口补上两个真实消费者测试，选测保留安装态 registry/模块集成责任。草案校验 10 项身份与 1 项退役负例仅作诊断，应用后登记验证尚待完成。

退役阶段首轮导航真实消费者测试通过，但误选行业全量守卫，报出 7 项跨主题既有检查差异（PIT-055）：场景未加载资产、其他来源空 pass、历史结算文案、dashboard_focus 旧 route 字面断言；见 `retired-app-targeted.log`。原全量入口默认 all 保留且不记通过；新增受管 `verify.backend.app_entry.retirement.guard` 仅调用同一退役规则并执行守卫测试，本主题选测改为精确责任入口。其余 7 项作为未闭合全量审计结果保留，不擅自修改业务资产或继承全量通过。

精确退役守卫及其 16 项测试通过；选测新负例发现三个 P0 消费者路径误插入 extension lifecycle 规则，未命中导航测试（PIT-055，`retired-app-targeted-v2.log`）。已将新增路径移至实际 navigation owner 规则，保留原扩展规则和断言；只复验已变化选测。

退役阶段精准验证完成：实际 P0 导航与身份测试通过（首轮日志），精确退役守卫 16 项通过（v2），选测 323 项通过（v3）。行业来源 ORM 13 项通过，复用工作树隔离模板、一次性库完成并清理，回执 `.runtime/test-baseline/1796214674809560151/receipt.json`，日志 `retired-app-native-alignment-orm.log`。下一步受影响增量；行业全量守卫 7 项跨主题差异仍不记通过。

退役增量在第 49 个目标阻断：公司权限守卫仍把已删除 P1 app_catalog/app_open 当作必需权威源（PIT-055，`retired-app-iteration.log`）。现将相同具名管理员谓词与禁止硬编码 base.group_system 的断言迁到实际 P0 app_shell；该实际入口缺失仍失败，不加入可选忽略名单。新增守卫回归证明旧重复路径已退出、当前源必须存在。

### P4 验证职责与同轮重复执行收敛

所有者明确要求无关、重复、职责交叉和证据冗长一并收口。实证发现三组重复 Make 前置目标：ci.path_ownership、backend.navigation_delivery、p0a.backend_unit 均先独立执行，再被父目标重复运行（`repeated-make-prerequisites.json`）。现由真实直接依赖与本轮成功结果决定消重，父命令保留日志关联、全源码冻结校验；不同目标变量、失败/零测试、运行态目标不复用，递归 Make 仍正常执行。登记 `verify.frontend.dev.incremental.unit` 329 项通过，含真实 Make 单次执行、递归、源漂移、零收集和变量隔离回归（`validation-convergence-unit.log`）。

持久开发库 data_audit 从普通模型源码选测分离，隔离 ORM 覆盖保留；审计脚本自身变化仍选择审计责任。此前缺模型的持久数据审计没有被修复或记通过，只是不再成为无关源码变更的默认前提。公司权限守卫已迁到实际 P0 app_shell 并通过（`retired-app-company-authority.log`）。

另证实事务阶段 dirty 回执的 runtime/authority 摘要与随后 5f682b395 提交完全一致，但 dirty 来源不能作为后续已变更源码的跨轮复用锚。后续按精准测试 → 提交冻结 → aggregate 验证执行，让既有 clean 回执复用机制生效，不重写旧回执或创建平行证据引擎。当前将先提交已定向验证源码，再运行干净候选的受影响增量。

显式 offline 接线复验曾因参数误加到 print_plan 而非 execute_targets 失败（PIT-055，validation-convergence-unit-v2.log）；已修复实际调用边界，v3 登记入口 329 项通过、退出 0。三个 offline 检查完整输入保守覆盖 core、scripts、config、contracts、make 与 Makefile，避免借后缀推断运行属性。

干净 b2eadb9a4 增量在执行前阻断：公司权限守卫测试文件缺少选测 owner（PIT-055，retirement-validation-clean-iteration.log）。生产守卫已有映射，现补齐其测试文件到相同入口，并增加对应选测回归。该次未启动目标执行、不记通过。

### 干净候选验证与剩余收敛

67d3967e1aac9f34a087fc2b25430c238b9499ca 的 ci.local.iteration 退出 0：67 个目标、1675 项测试，worktreeClean=true。回执 `.runtime/frontend-dev-validation/executions/20261202T125935Z-3318704-754911460/receipt.json`。三个父检查实际复用了同轮成功前置：ci.workflow.contract→ci.path_ownership、frontend.navigation_shell→backend.navigation_delivery、p0a.unit→p0a.backend_unit；各自原始日志与摘要仍在。

主线独立任务已完成：517385a9ff0d523e120178dcae8182dfdad2d0f2 六项 workflow_dispatch 长链全部 success，受管 release.main_full.verify 退出 0，返回 operator_full_audit PASS；主线原任务日志 main-517385a9-verify-resumed.log。不再重复启动该已通过长链；本分支后续变更仍需精确候选 PR 集成。

接下来修复七项行业审计差异及附件权限顺序。dashboard_focus 路由仍从身份派生，退役的是源码重复字面量；守卫改验精确绑定与派生一致性。删除未加载支付台账 XML、重复空 target 场景、无作用 owner 中间类及未注册版本化测试 Handler；保留历史结算只读行为。file.download 在历史定位/派生附件创建前检查实际 actor 的模型 ACL、记录规则与业务范围，再校验实际附件关联主体。草稿诊断 2 项仅用于设计，不替代应用后的受管验证。

本阶段应用后行业全量守卫通过（6 个模块，17 项守卫测试），七项原失败均已消解；file.download 22 项单元通过，场景真实消费者 66 项通过。选测首轮因 extension_hooks 新增实际下载消费者而触发旧精确期望列表失败（PIT-055，file-authority-selector.log），已保留原责任集合并加入新增下载检查。未伪装原失败为通过。

选测依赖修复后 v3 331 项通过（file-authority-selector-v3.log）；新登记 file_download ORM 包含三项真实 actor ACL/record-rule 与允许创建检查，尚待执行。后续不在每个子阶段重复整轮增量，先完成精准检查与架构改动，再冻结最终候选验证。

9a20e897e88363151e9de5a54257e60c8a1b6642 附件原生权限 3 项 ORM 通过；回执 `.runtime/test-baseline/1796217662656874884/receipt.json`，file-download-native-authority.log，隔离模板/attempt 完成并清理。下一阶段由实际注册 Handler 声明执行策略，区分业务写入效应和请求主体模型访问模式；不再使用名字、family 或幂等例外推断。api.data.batch 实际仅 write（包括 archive/activate/assign/vals），不是 unlink；评论/附件删除对业务主体要求 write，对子记录 unlink 仍由原处理器执行。


### 显式操作策略收敛（当前候选，尚未远端集成）

192 个具体 Handler 显式声明 `EXECUTION_POLICIES`。读写权限、预览禁止变更和源审计
共同消费 P0 封闭策略；名称、职责 family、重放说明均不再充当操作判断依据。
`read_subject_mutation` 区分业务对象读取权限与派生记录变更。动态协议只由具体
Handler 的解析器决定，非法操作拒绝；api.data 执行不得用 envelope 覆盖已准入操作。
权限矩阵、场景源检查复用同一个声明读取器，移除重复命名分类和重复所有者覆盖。

项目执行主状态写入移除 sudo，在任务回调前绑定 actor 并检查原生 ACL/记录规则；
后续消息与跟进活动也使用 actor。新增 ORM 证明传入 sudo 记录不能提升 actor 权限，
一致性失败会回滚回调写入和项目状态。跟进活动的补充拒绝断言等待本候选验证。

本地定向证据（以下日志均在本 run 的 `.runtime/agent-runs/` 目录）：
- `operation-policy-consumers-v4.log`：97 项通过，策略与权限消费。
- `operation-policy-boundaries-v2.log`：执行边界及新增源声明负例通过。
- `operation-policy-extension-consumers-v2.log`：既有扩展消费者通过。
- `operation-policy-source-guards-v3.log`：192 个声明、85 个可能变更入口，分组/ACL 守卫通过。
- `operation-policy-selector-v1.log`：331 项通过；后续新增 dispatcher 选测映射仍需验证。
- `operation-policy-contract-cache-v2.log`：缓存版本更新为 v177 后定向断言通过。
- `operation-policy-native-authority-v1.log`：项目执行 11 项、文件下载 3 项通过；
  回执分别为 `.runtime/test-baseline/1796219055027111137/receipt.json` 与
  `.runtime/test-baseline/1796219209590544585/receipt.json`。均为记录脏树指纹的实际结果，
  不得当作 clean HEAD 或后续活动补充代码的证明。一次性库已清理。

保留失败事实：consumers-v1/v2、boundaries-v1、extension-consumers-v1 是旧测试夹具
未显式声明策略/安装注册表（PIT-055）；contract-cache-v1 是源码变化后的缓存 pin
失效（PIT-009）。修正实际消费者与夹具，不恢复运行时名称推断。
`operation-policy-failure-record.log` 另记录 run.record 因缺 pending 回执拒绝，不能补造
开始时间或冒充已登记执行；原始日志与 local.test 自身回执作为本阶段索引。
主线 517385a9 全量长链 PASS 保留，不重跑、不作为本分支的新候选 CI。
跨 Handler 调用、四条业务兼容路由、pack 配置职责与来源一致性仍未收口。

### 嵌套执行与验证职责（2026-12-02）

跨 Handler 组合统一经安装注册表、主体权限、机器 scope、run 与 savepoint；
不再直接调用另一个 Handler 的 handle。子命令不能换库、清除继承预览、
从只读父命令发起变更或覆盖外层事务；失败只撤销子命令写入。注册器拒绝覆盖 run。

P4 移除旧设计文档的授权布尔值和当前源码哈希门槛：设计参考不能授权实现或证明执行。
契约、解码器与行为断言保留，选测按实际输入；p0a 共用 fidelity 的 Make 前置目标。

本阶段唯一证据索引（日志位于本 run 的 .runtime/agent-runs 目录）：
- operation-policy-installed-clean-v1.log：clean 006816972 的扩展 9、dispatcher 5、原生业务 12 项通过。
- nested-execution-authority-v3.log、nested-execution-environment-fix.log：嵌套权限/事务、原生动作消费者通过。
- nested-execution-p0-consumers-v3.log、nested-execution-config-consumers-v2.log：P0 消费者及配置定向测试通过；后者末尾旧 scene_health 夹具失败由前者修正。
- nested-execution-orm-v2.log：扩展 11 项通过（1796220608914342003）；原生业务因测试菜单未发布失败。
- nested-execution-orm-v3.log：原生业务 13 项通过（1796220858439498001）、配置变更集 31 项通过（1796220895844227224）。
  原生业务提供精确发布授权夹具，另证明未发布入口拒绝且无写入；不声称覆盖真实产品发布。
- evidence-reference-selector-v3.log：331 项选测测试通过，含相关选中与无关排除。
- nested-execution-contract-cache-v1.log：v178 缓存输入校验通过。

ORM 回执均在 .runtime/test-baseline/<编号>/receipt.json，绑定实际脏树指纹，
source_unchanged=true、隔离库 cleanup=absent；不冒充后续 clean SHA 的远端结果。
失败根因：旧夹具未经过共享门禁/缺少声明（PIT-055）；Odoo Environment
必须调用 env(context=...) 而非 with_context（PIT-017），保留 v1 失败日志。
现存远端主线 517385a9 全量通过；本分支远端集成仍待完成。

### 门户演示执行与历史报告退役

移除仅返回提示的 portal ping 模型方法、独立 HTTP、服务、只读契约、扩展钩子和
门户按钮消费者。门户工作台与生命周期投影保留。快照工具的 execute_method 原始
方法旁路同步移除，原生执行只用已有 intent.invoke + 新鲜动作契约授权。
旧快照作为历史材料保留，已移除要求演示方法永存的守卫及专用验证入口。

12 项安装态投影 ORM 通过：portal-retirement-orm-v1.log，
.runtime/test-baseline/1796221152829169307/receipt.json；注册表和模型断言确认
演示入口不再可执行，其他投影和偏好功能仍通过。静态边界、行业守卫、扩展消费者、
两个扩展拆分守卫通过。真实模块删除触发一次隔离模板更新，未修改持久库。

P4 历史 semantic/week2/phasex 报告链退役：它把旧快照的固定能力数量和报告存在
冒充当前行为，再逐层汇总。实际发现 system.init 历史数量漂移，原始失败保存在
portal-retirement-exporter-v1.log 与 historical-semantic-drift.json（PIT-009）。
不修改旧快照使其变绿，不以删除报告宣称行为通过。当前准入继续由受影响真实测试、
精确 PR 集成与精确 main 发布资格分别承担；产品交付清单移除过时 phasex 汇总项。

portal-retirement-final-focused.log：执行边界、行业守卫、扩展消费者与 331 项选测测试全部通过。
提交门禁发现 3 条已退役目标仍留在僵尸面登记名册（PIT-009）；同步删除登记，不提高冻结上限。

### 执行描述归一

移除 family 的副作用分类表：mutation_capable 只消费闭合执行策略。来源类方法、
字典和属性统一归一后供注册/执行目录消费；基类不再递归依赖 execution_contract，
非法来源拒绝。原有来源扩展元数据保留，不将来源字符串当作权限。
execution-descriptor-convergence-v1.log：10 项职责/来源测试及既有边界、扩展消费者通过。
execution-descriptor-orm-v1.log：安装态目录 11 项、配置变更集 31 项通过，回执
1796221458742702817 与 1796221606487528058；源码未变、隔离库清理完成。
当前标准文档替换旧阶段方案，明确尚未闭合的 scene/pack 入口与配置元数据覆盖边界。
