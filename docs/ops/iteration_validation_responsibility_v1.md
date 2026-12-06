# Iteration Validation Responsibility v1

Status: active  
Authority: `AGENTS.md`
BASELINE_ITERATION_EXECUTION_POLICY=v1

## Local core-logic boundary

Local validation proves the repository-owned logic, not Odoo platform behavior.
Odoo installation/upgrade, ORM execution, native menu/action/view resolution and
ACL enforcement are platform inputs. A configuration or module declaration that
Odoo cannot load is rejected by the platform itself and does not justify a local
ORM class regression.

Installation and upgrade are prerequisites resolved before validation starts.
Once an installed-ready database and the candidate backend runtime are
available, validation reads their effective facts and asserts that generated
Contract V2 and frontend consumption match repository-owned expectations.
The platform preparation itself is not recorded as validation evidence.

The effective-fact oracle is Odoo itself: installed registry, menus, actions,
views, ACL and runtime resolution are consumed through production code. The
validator must not create a parallel fact resolver, alternative ORM, or a
fixture-only truth path. Test doubles are limited to negative and branch cases;
they cannot prove configured facts or replace the production contract chain.

Failure ownership is direct: wrong configuration facts return to the
configuration owner; wrong generation or dispatch returns to P0; missing or
broken Odoo-native behavior is a platform prerequisite outside this product
validation layer.

The active run declares the exact local proof surface in
`validation_inclusions.targets`. Local execution is restricted to:

- Contract generation and lifecycle logic.
- Contract dispatch and frontend consumption logic.
- Owning tests and static checks for changed verification tools.

Targets outside that explicit set are not executed locally. Complete backend
workflows may still run in exact-head PR integration or scheduled release
validation, where they are platform integration evidence rather than a local
replacement for Odoo mechanism tests.

Before the first mutation or validation run, every executor must declare three
separate lanes:

1. `local_targeted`: affected static, contract and non-zero targeted tests.
2. `remote_integration`: exact PR HEAD against the current target base.
3. `scheduled_release`: current remote main release qualification.

No lane substitutes for another.

New run records use schema v2. `make agent.run.resume` fail-closes before a
check starts when the three-lane declaration is absent, incomplete, includes
an unexplained exclusion, or omits an entrypoint for a required lane. Schema v1
records remain readable for historical branches only.

Small changes do not run the full `smart_construction_core` module suite locally.
Full module, full browser and Quick suites belong to explicit audit or remote CI.
The local planner records every affected `*.module_baseline` as
`deferredRemoteTargets`; it remains part of `completeAffectedTargets` and must
be executed by the exact-head remote integration lane.

Test-only module changes select the changed test classes through
`verify.changed_tests.orm`. An unchanged passed local.test receipt is reused
only when HEAD, complete source fingerprint, module, exact tag set and original
log bytes match. No receipt is reused across a source change.

`local.test` is worktree-scoped: the Compose project, volumes and non-blocking
lock are derived from the worktree root. The reusable module template is the
default, and each attempt clones a fresh database named
`sc_test_<worktree-key>_<attempt-key>`. A busy lock in the current worktree is an
`environment_defect`, not a PR blocker: do not wait or steal it, run unaffected
offline checks, commit, and create the PR. Exact-head remote CI is then the
integration authority.

A normal PR requires a clean committed HEAD, bounded diff, and accurate local
targeted evidence. Merge requires current exact-head required remote checks.
Scheduled CI separately determines whether the resulting mainline is eligible
for release.

## Lane authority matrix

| Lane | Trigger and entry | Exact identity | Required execution | It may establish | It must not establish |
| --- | --- | --- | --- | --- | --- |
| Local targeted | A developer change; `make ci.local.iteration`, backend/frontend lane entries | Current HEAD plus explicit dirty scope | Affected static, contract and non-zero targeted tests | `local_diff_confidence` | PR integration, full module baseline, release eligibility |
| Remote integration | Ordinary PR open/sync; the four required PR workflows | Exact PR HEAD against the current target base | Risk-selected affected surface; test-only backend changes use the owning changed tests, not unrelated dependency consumers | The merge gate when every current required check passes | Scheduled mainline release eligibility |
| Explicit candidate | PR `ci:candidate` label | Exact candidate HEAD/base | Full candidate professional/frontend/backend checks | Exact candidate-build eligibility | An ordinary PR shortcut, operator mainline audit or scheduled mainline result |
| Operator full release | `make release.main_full EXPECTED_MAIN=<sha>` | Exact main head/tree, five newly dispatched `workflow_dispatch` runs | Same full public/professional/nested-backend/frontend/merge/release-condition set as the scheduled lane | `operator_full_audit` candidate-build eligibility | A `scheduled_mainline` observation, PR merge acceptance or deployment authorization |
| Scheduled release | Cron `0 18 * * *` on `main` | One scheduled slot, exact current main head and tree | `public_guard`, `professional_quality_gate`, `frontend_release_gate`, `merge_policy_gate` and `release_candidate_gate`; professional nests the full `product` backend suite. Demo and acceptance responsibilities run in the independent `auxiliary_backend_suite` workflow | `candidate_build_eligible` for that exact current main head/tree | PR merge acceptance, deployment authorization, or a substitute for a PR's exact-head checks |

The scheduled five-workflow set is intentional. `release_candidate_gate` is
not a substitute for the four producer workflows: it waits for the exact-head,
same-scheduled-slot runs of `public_guard`, `professional_quality_gate`,
`frontend_release_gate` and `merge_policy_gate`, then materializes the
`sce.release_condition.v1` artifact. The nested backend suite is not a separate
schedule trigger; it is invoked by the full professional lane and enumerates
the complete product suite without a PR base.

Backend responsibility is release-carrier driven:

- `product`: modules under the product path, excluding explicit test-only
  carriers.
- `demo`: modules from `demo_addons`.
- `acceptance`: explicitly forbidden implicit test carriers such as the
  acceptance fixture.

The three sets must partition every runnable backend module without overlap.
Demo or acceptance failure blocks its own lane, not product candidate-build
eligibility. They still run on the same schedule to preserve full coverage and
publish independent evidence.

Backend CI-harness iterations use one explicit close entry:

`make ci.backend.iteration.close EXPECTED_HEAD=<full-sha>`

The exact-head professional gate remains the product producer. When its frozen
plan is full, the close entry reuses it and dispatches only demo and acceptance.
Every selected run and plan must bind the same head, suite and complete module
set. One `.runtime/backend-iteration/<head>.json` receipt records the three run
ids, plan artifact digests and the no-duplicate-product decision. Merge
preflight live-verifies this receipt for changes to the backend CI/test harness.
This closes the remote chain without adding a second product execution.

The scheduled condition is only `candidate_build_eligible`. It remains
`deployment_ready=false`; deployment approval and runtime readback are later,
separate authorities.

The release-condition assembler must re-read `refs/heads/main` and reject a
validated head that is no longer the current main. A main movement after the
producer runs begin makes their evidence stale for scheduled release
qualification even when each producer completed successfully.

An explicit candidate label is a PR candidate lane. Owner
`workflow_dispatch` on main is an operator full-release audit and is recorded
as `operator_full_audit`, never as `scheduled_mainline`.
Conversely, a scheduled run cannot replace the current PR HEAD checks because
its source is `main`, not the PR head.

Ordinary PR open/synchronize events do not start `release_candidate_gate`.
The gate starts only from the explicit `ci:candidate` label event, so unrelated
PR lifecycle events do not create a no-op candidate check. Apply the label to
the exact head being qualified; a later head requires a new explicit candidate
event.

## Impact-routed verification surface

Verification-tool checks follow their actual execution surface:

- `audit.verification.lane_coverage.check` is selected only when Make, workflow,
  guard-registry, verification-lane or planner inputs change.
- A passed `verify.verification.lane_coverage` receipt covers its internal audit
  subcheck for the same run and source identity. The plan records this through
  `reusedTargetCoverage`; covered targets are not executed twice.
- Planner changes route to `verify.frontend.dev.incremental.unit`. Run-context
  and generated-evidence-registry changes route to `verify.agent.resume.unit`;
  these are separate contracts.
- Local `make/ci.mk` changes run the lane policy and planner tests. The full CI
  workflow contract remains the exact-head remote control-plane responsibility.
- Unknown or invalid paths remain fail-closed. Shared-contract channel handoff
  and deferred remote module baselines are unchanged.

When target main advances, merge the current main into the PR branch, update the
active run baseline to that exact main SHA, and rerun the affected local set.
Previously recorded exact-head remote checks do not carry across the new base.

## Remote exact-set rules

- Frontend runtime and frontend tooling ownership are separate. Tooling-only
  changes still run their registered tool checks, but skip frontend
  lint/typecheck/test/build. Actual `frontend/**` runtime changes retain the
  standard or full frontend lane.
- A `make/ci.mk` edit may skip the remote frontend runtime lane only when an
  exact Git-tree proof shows every changed byte belongs to the three
  `ci.local.*iteration` target blocks or to the
  `verify.ci.scheduled_gates` recipe body. Any other Make change remains
  conservatively full.
- Backend focused planning uses exact changed-test selectors or exact changed
  pure-Python files only when every backend change is a direct `tests/test*.py`
  change and selector coverage is complete. Execution is narrowed to the
  modules that own those changed tests; unaffected dependency consumers are
  not rerun. Production code, test helpers, deleted tests, mixed changes and
  incomplete selectors retain full impacted-module coverage.

## 配置事实与前端呈现的快速迭代（2026-12-04）

所有者裁定：事实配置是契约化逻辑的输入，输入改变不等于转换逻辑改变。
契约化逻辑未变化时，生产与消费的对齐性沿用锁定基线，不重新做跨端全量对账。
该结论只说明对齐机制未变，不表示新配置合法、界面正确或测试已经执行。

唯一影响判定由 `config/ci/contract_mechanism_impact_v1.json` 与
`scripts/ci/contract_mechanism_impact.py` 提供，本地计划和远端风险分类共用。
因素独立列为：生成/解析、协议/schema、前端解释、扩展接线、运行依赖；
现有机制清单中的路径也纳入判定。安全权限、业务规则、配置有效性仍有自己的验证责任，
不能因“不影响契约化逻辑”而免除。

| 实际变化 | 对齐结论 | 本次需要验证 |
| --- | --- | --- |
| 视图、菜单、动作参数等 XML/JSON 配置事实 | 继承锁定机制 | 配置语法、引用、原生约束及受影响业务检查 |
| 普通呈现资源；通用 Vue 组件仅末尾 style 内容变更且脚本/模板/属性完全未变 | 继承锁定机制 | 相关呈现检查、前端 lint/type/build；必要的页面/状态验证 |
| 解析、组合、转换、schema、前端契约解释代码 | 需要机制验证 | 命中因素及消费者回归，权威跨端验证 |
| 影响机制的扩展接线、运行依赖 | 需要机制验证 | 依赖变化对应的机制及集成验证 |
| 测试或选测工具本身 | 独立工具验证 | 工具正反例和实际消费者；工具与运行码混改时不能自证减测 |

操作路径：

1. 开始时只恢复当前 run：`make agent.run.resume`。不重扫历史，不重建未失效环境。
2. 先看影响：`make verify.frontend.dev.incremental.plan`。
   计划中的 `remoteIntegrationScope.contractMechanismImpact` 包含因素命中、事实/呈现清单、
   精确基线和对齐结论；本地 dirty 结果标为 `WORKTREE`，不冒充提交证据。
3. 配置走 `make ci.local.backend.iteration`；呈现走 `make ci.local.frontend.iteration`；
   同时修改二者时只跑一次 `make ci.local.iteration`，不再依次重复三条入口。
   同一计划同时展示必跑、复用和下沉远端项目。
4. 发布普通 PR，通过 open/synchronize 触发当前 HEAD 的四项必需 CI。
   不用 `ci:candidate` 或 full-release dispatch 补发普通迭代；它们主动要求全量候选证明。
5. 机制未变不因 XML 文件位于某模块就增加跨端对账；仍按原生配置/业务影响决定 ORM。
   当前 owning-module 依赖不完整的配置仍保留远端模块验证，这是配置/业务覆盖限制，
   不能报告为机制失效。后续缩小该范围需补配置到测试依赖，不能粗暴关闭 ORM。

普通呈现变化不保证自动成为纯样式变化：没有精确 Git 差异、修改 script/template、
增删样式块、改样式属性、动态 CSS 绑定或外部样式导入时，不采用纯样式证明。
计划不是 PASS。只有命中机制因素时才要求重新证明契约化对齐；不重复运行未受影响的
机制测试来解释配置内容变更。


后端快速分支由同一判定器的 `native_configuration_scope` 证明，首批落到
`smart_construction_core` 已存在的原生视图、菜单、窗口动作 XML 事实。
精确 base/head 之间记录身份、权限和查询策略不变，且配置检查载体未变时：

- 本地移除该变更触发的 `.module_baseline` 和其他重型 ORM 目标，执行
  `verify.configuration.fact_validity.orm`；仍保留命中的离线配置守卫。
- 普通 PR 后端计划使用 `focused`，只选择
  `TestConfigurationFactValidity`，不传播到未改动的下游模块，不跑整模块分片。
- 检查真实安装后的声明身份、视图原生有效性、动作模型与视图关系；不重新调用
  契约生成器做全入口对账。有效模板可复用，实际测试仍要求非零。
- 创建/删除记录、ACL/规则、分组/domain/context 策略变化、业务数据 seed、执行命令、
  不支持模块或混合源码变化不能借用该范围证明，仍选择各自已有的验证。
- 定时全量、显式 candidate 和 full suite 继续使用完整基线；普通配置 PR 不触发它们。

本地 plan/receipt 的 `configurationFactScope` 与远端 frozen plan 的
`configuration_fact_scope` 记录同一个证明，包括源文件、记录身份、精确基线与候选、
实际测试选择器。合并前 frozen plan 校验也验证该字段，不接受手改减测计划。

纯验证工具的 Make 改动采用组合 P4 片段证明：已声明的本地工具配方、固定配置测试入口、局部产物目录声明可同时变化，剥离这些片段后其余字节必须一致。固定 ORM 入口仅调用原有 local.test.test 的所属模块/测试类，不改共享执行器。未知目标、共享变量、前置依赖及运行环境变化仍按原规则验证；不能仅因修改 make/ci.mk 就把多个已证明的工具片段扩大为 product/demo/acceptance 全量。

新增测试的 tests/__init__.py 只有在精确 Git 证明“仅新增对本候选新建普通 test_*.py 的直接相对导入，原导入顺序和集合不变”时，才随新增测试进入 focused 计划。新增业务代码、已有测试的重新注册、删除/重排、条件导入或其他初始化逻辑仍回退；纯规划器测试登记为工具检查，不扩散到数据库套件。

标准后端质量路径只由产品运行源码/依赖或无法证明的初始化变化触发。精确 Git 证明的直接测试文件及安全新增登记独立报告为 backend_test_paths，保留 backend_changed、ORM、module_suite 和实际测试覆盖责任；与工具混改进入治理检查及所属工具检查，不能因此取消测试。与数据库生命周期工具混改仍同时保留 module_suite 与 managed_acceptance。定时和显式全量审计保持全量。
