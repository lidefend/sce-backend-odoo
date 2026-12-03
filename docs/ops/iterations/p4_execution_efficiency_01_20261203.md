# P4 execution efficiency

## Objective

Reduce avoidable CI and local delivery latency without reducing backend test
coverage or accepting stale evidence.

## Scope

- Backend shard planning uses measured module durations as its baseline and
  prefers authenticated historical durations when available. A module that is
  itself longer than the practical shard target is split at exact active test
  class boundaries.
- `pr.push` reuses a verified iteration receipt only when the current clean
  runtime tree, changed paths, targets and target logs all match.
- Governed worktree creation passes the primary worktree ENV_FILE by absolute
  path when the linked worktree has no local environment file.

## Exclusions

Product behavior, contracts, permissions, test assertions, performance budgets,
database contents, deployment and user acceptance.

## Validation

- Backend planner: 74 tests passed.
- Run `47074576214` exposed module-level shard times of
  `20m34s / 7m52s / 6m31s / 3m09s`. Receipt-level durations were
  `smart_construction_core=1115s` and `smart_core=344s`; the other modules
  totaled 270s and 60s. Module-only LPT therefore could not improve the
  1115s critical path.
- Runtime weights are rebound to those receipt durations. The exact full plan
  now splits `smart_construction_core` into four mutually exclusive active
  test-class selectors. Its 212 active classes and 1926 directly declared test
  methods are each assigned exactly once; the 205 classes observed in the
  previous real execution are all covered, with seven additional declared
  classes allowed to resolve to zero runtime tests.
- Estimated shard task loads before fixed job overhead are
  `344 / 549 / 339 / 557s`. The measured fixed overhead is roughly 120s per
  shard, so the expected next-run ceiling is about 11 minutes rather than
  20 minutes. The next exact-head run is the calibration sample; estimates are
  not presented as measured savings.
- Segment receipts carry their unique execution ID and independent database,
  log and runtime evidence. Final verification rejects a missing, duplicate,
  extra or non-exact segment selector.
- `verify.ci.workflow.contract` passed the composed planner, changed-coverage,
  receipt and dispatch suites, including 74 planner tests, 82 receipt tests,
  33 changed-coverage tests and 34 dispatch/workflow tests.
- `verify.ci.main_full_release.unit` passed six end-to-end fixture tests. It
  binds every receipt to its frozen task and rejects a segmented receipt that
  substitutes the whole-module selector.
- `verify.github_actions.security` passed 18 tests plus the workflow policy scan.
- Frontend incremental planner: 338 tests passed through
  `verify.frontend.dev.incremental.unit`.
- Push preflight: 9 tests passed; clean-HEAD receipt reuse precedes the normal
  iteration fallback.
- Worktree preparation: 9 tests passed; the primary absolute `ENV_FILE` is
  passed into linked-worktree preparation.
- `make ci.local.iteration` on clean HEAD `71abb130ce6031fb78b24963486f3c43c09f1dd6`
  passed 8 affected targets and produced receipt
  `.runtime/frontend-dev-validation/executions/20261203T102340Z-4048006-900801875/receipt.json`.

The heavy module is no longer an indivisible execution unit, but this batch does
not remove or relabel any test. It preserves the complete module and dependency
scope while allowing the four existing shard jobs to consume disjoint exact
test-class selections. PIT-079 records the module-level scheduling limit.


## Exact-head CI recovery (PIT-080)

Run `47086872609` for `c91c7e44e98736080652d1c05b788b237e2537a5`
finished failed. Shards 1, 2 and 3 rejected the new partition database namespace
before the affected ORM executions. The independent professional check
failed two coverage-registry fixture cases because the extracted shell fragment
now consumes `task_test_tags`, which the fixture had not initialized.

The P4 recovery accepts only the owning module's canonical `__part_N` execution
suffix and optional single `_retry1`, retaining exact run/attempt/shard, suite,
non-demo environment, module namespace and 63-character database constraints.
Industry partitions still take the fresh-installation path. The coverage fixture
explicitly initializes full-suite mode and empty partition selectors. A regression
executes the actual YAML loop and passes its generated database into the actual
preparation identity guard; malformed and cross-module names remain rejected.
No product source, test coverage, persistent database or deployment is changed.

Local recovery evidence (original HEAD plus declared repair diff):
- `make verify.test.dependency_baseline.unit verify.test.coverage.registry`: 15 + 21 tests passed;
  `.runtime/p4-shard-recovery-targeted.log`.
- `make verify.ci.workflow.contract`: passed, including 34 dispatch tests;
  `.runtime/p4-shard-recovery-workflow.log`.
- `make ci.local.iteration`: six affected targets passed;
  `.runtime/frontend-dev-validation/executions/20261203T104449Z-42624-265802209/receipt.json`.

Remote integration remains pending for the replacement clean candidate. Prior
local and remote results do not establish its integration or release qualification.
Next: freeze and independently review the repair, publish through `make pr.push`,
then read exact-head required CI and measured shard times. Rollback is a code
revert; this recovery performs no persistent runtime or data migration.


## Isolated home-object contract fixture (PIT-081)

Candidate `f2d595a52c83423055f99d872a3da03876e33b96` fixed the
preparation namespace and coverage-registry fixture failures. Its run
`47089641430` passed professional tool checks, public/frontend checks, demo,
acceptance, and product shards 0/1/2. Product shard 3 ran part 2 with 471 passing
tests and part 3 with 493 tests, of which one failed. The failing assertion in
`TestHomeObjectsContract` assumed preexisting business records in its database;
the test owned no fixture. The coverage failure is downstream of the missing
successful part-3 receipt, not permission to omit that segment.

The test-only P4 repair creates its own project in TransactionCase.setUp and
asserts that exact project ID in both direct home rows and system-init facts.
All original model, route, title and authority assertions remain. Product source
is unchanged; tests no longer depend on demo data or another test's records.
Local validation uses `make verify.changed_tests.orm` and the existing isolated
worktree project `sc-local-test-b492f43c73cb`, non-demo synthetic database and
filestore namespace verified by local_test_runner. No persistent data migration
is required. The first attempt prepares a missing module template, then executes
only the two tests in TestHomeObjectsContract.

Evidence: `.runtime/p4-shard-recovery/shard3-job.log`,
`.runtime/p4-shard-recovery/coverage-job.log`, and
`.runtime/p4-shard-recovery/home-objects-orm.log`. Replacement integration remains
pending. A duplicate incremental wrapper was stopped before its ORM step to
avoid contending with the already-running targeted attempt; that interrupted
wrapper is not passing evidence.

The first local attempt executed both tests successfully but its receipt was
rejected (`source_unchanged=false`): run/iteration documentation was updated
while the test was active. This is an executor evidence error (PIT-019), not a
passing gate. Keep that receipt and rerun the exact two tests with all tracked
inputs stationary, reusing the now-prepared pristine template.

The stable-input retry passed both real ORM tests, with source, test-surface,
profile and image identity unchanged. Receipt:
`.runtime/test-baseline/1796295998852227587/receipt.json`; log:
`.runtime/p4-shard-recovery/home-objects-orm-stable.log`. It reused the pristine
module template and created a distinct disposable attempt database.

`make ci.local.iteration` then passed seven affected targets, including the
changed-test ORM gate, workflow contract and coverage registry. Receipt:
`.runtime/frontend-dev-validation/executions/20261203T110732Z-194786-294960279/receipt.json`.


### Owner scope update: precise fact-to-contract validation

The owner clarified that native XML installation validity belongs to Odoo. Our
verification obligation is effective database facts -> complete contract ->
authorized executable behavior. The existing CSV matrix proves root/native
projection only; it does not prove restricted-role/state combinations or business
action execution. Those claims remain excluded unless their real tests run.

This change removes the hidden eight-entry action sample and fixed 142-entry
count. Both matrix tests execute the complete declared identity set; arbitrary
environment-only sharding is removed because it was absent from receipts.
Catalog content participates in local ORM input fingerprints. Declaration
universe validation remains a separate existing check.

Known planner/receipt control-plane edits use executable tool contracts instead
of automatically requiring all product/demo/acceptance suites. Workflow carriers,
database preparation and unknown backend tooling retain conservative closure.
Runtime changes cannot borrow coverage from an unrelated test edited in the same
module. Full scheduled release evidence is unchanged.

No broad view-directory exemption is introduced: a path is not proof of XML
record types, inheritance consumers, installed state or role/state coverage.
Until those dependencies are proved, owning/transitive integration remains due.
This limitation must not be described as complete business-contract coverage.

Validation: pending targeted workflow checks and full declared matrix ORM.


### P0/P1 boundary clarification and implementation

P1 retains business eligibility, calculations, state transitions and business
writes. P0 owns generic dispatch/native authorization enforcement and protocol
structure generation. Configuration changes, P1 business code changes and P0
mechanism changes therefore have different verification obligations.

The final mutable-contract hook is replaced by a content provider receiving only
source facts and request context. Its closed semantic slots are compiled by P0;
unknown root keys and permission grants through denial slots are rejected. The
retired unified-page normalizer was a no-op. Earlier projected-source mutators
remain under migration and are not represented as closed.

Current bounded checks: 7 content-boundary unit tests, 41 handler/node tests,
60 workflow rule tests and the assembler guard passed. Full declared matrix
observation failed with 51 findings across 142 entries; PIT-082 records that the
findings mix incorrect oracle scopes and possible mechanism defects. Original
shard recovery remote run 47093384298 passed at a24d11d1; it does not cover these
new changes. Targeted content/business ORM validation is next.


### Native capability admission and source compiler

Owner clarified that admitting a native module must expose any capability the
contract cannot represent; extension belongs to P0 and its consumers. This is
now recorded in AGENTS and the active architecture decision. Complete automated
module admission is not yet established and must not be claimed from these checks.

P1 source-tree mutation was replaced by typed source content compiled in P0.
Formal list generation now shares effective native view data with the parser;
missing field metadata, binding references and configured column projections
raise explicit gaps. P1 tax-tree synthesis was retired; native XML owns the field
occurrence. The existing declaration/alias behavior remains checked.

24 focused source/content tests and both extension responsibility guards passed.
Assembler guard passed before the latest native-identity correction and must be
refreshed. Prior 71-test ORM attempt had three schema compatibility errors;
corrections require a new targeted run. Independent review also identified the
inherited relation-restriction matching by field name as an unresolved scope
risk; complete module admission and the 142-entry matrix verdict remain open.


Follow-up: source restrictions now bind the owner model and root form
occurrences, without descending into a relation's child model. Missing policy
projections fail explicitly. Formal lists preserve explicit source view identity
and accept authorized model-field configuration extensions. The 71-test ORM
run had one error from a synthetic alias-only fixture; the fixture now uses
native fields and checks descriptors as well as column order. No failed result
was converted to a pass. The next ORM run must verify these corrections.

Create modifier hydration exposed an Odoo NewId when the `id` predicate was
missing from a new form. P0 now projects an unsaved id as false; 183 handler and
modifier boundary tests pass. Readiness calculation exceptions are propagated
instead of silently dropping the requested content. Full matrix audit remains
unresolved, and no new remote candidate has been published.


The corrected source/content candidate passed 73 targeted ORM tests (receipt
`.runtime/test-baseline/1796299102853184936/receipt.json`), including real
metadata-only explicit view identity, and passed the assembler guard. Native
list edit=false remains an effective-write denial for that entry under the
existing P0/consumer contract; the matrix assertion must not be weakened as an
inline-edit interpretation. Re-evaluate the prior matrix on the repaired view
identity and create-id production paths before changing any oracle.


### 嵌套视图发生位置与上下文修复

配置定义视图集合，P0 不得另设类型白名单。嵌套字段按当前用户、真实子模型及发生位置投影，空 fieldInfo、父子同名字段隔离已修复；每列独立保留 readonly/options/domain/context，最终装配编译列 domain，查询使用对应描述与上下文。原生 occurrence domain 优先于模型默认 domain，独立复核发现的覆盖错误已修正并加反例。

20 项 smart_core ORM 通过，回执 `.runtime/test-baseline/1796300687917025180/receipt.json`；集合语义、实际查询参数、装配守卫与严格类型检查通过。其后 context/domain 传递改动仍需当前验证。动态 parent/row context 尚无完整运行时承接，明确报 NATIVE_SUBVIEW_CONTEXT_GAP，不伪装配置错误或完整能力覆盖。当前未推送、未触发远端 CI、未合并。


### 精准验证与独立审计边界收敛

最新全集诊断回执 `1796300820102227917`：142 声明入口，两组对账共 8 项失败（上次34），集中在原生动态上下文和已发布的 partner 隐藏字段配置。补齐单层 parent/row 的有序上下文步骤、not 数据表达式、查询上下文和依赖失效；实际配置隐藏 user_id 应被尊重，oracle 读取同 actor/action context 下的 native get_view 与有效发布配置，搜索表面亦不再用 sudo 原始 arch。多层动态 frame 和动态 context 链未实现部分明确报 P0 NativeCapabilityGap，不能宣称完整支持。

21项嵌套ORM（`1796301726910373340`）、五个原失败入口回归一方法（`1796301735818619599`）、184项handler边界、查询正反例和严格类型检查通过。改动后的全集仍待当前审计回执。

全集对账拆为独立审计类，日常保留实际失败入口回归。backend计划显式登记 included/excluded 与原因；分片和非分片都遵从，同一策略进入回执身份。显式完整套件及审计实现变动执行全集；普通配置迭代不默认运行全集。旧回执缺少或不匹配审计范围不能授权复用。没有修改通过状态冒充完整机制基线。


### 当前声明全集对账通过

回执 `.runtime/test-baseline/1796302814516068352/receipt.json`：2 个完整审计方法成功，两个矩阵均为 142 个声明入口、0 项问题。原始日志为 `.runtime/p4-shard-recovery/final-declared-matrix.log`，结构化结果为 `.runtime/p4-shard-recovery/final-declared-matrix-summary.json`。范围是 configured administrator 的原生配置/契约投影，不代替所有角色、状态和业务写入回读，也不宣称任意未来模块能力均已支持。

冻结计划现在校验独立审计政策、focused范围和每个实际selector；历史估时只接受有限非负数，不改变类/方法数量/selector覆盖身份。161项计划器与回执测试通过。旧P1 finalize的权威闭环引用已迁移为P1 typed content provider与P0 validate/compile链路。当前需完成增量门禁、clean精确HEAD独立复核和新HEAD远端CI；尚未推送、未合并。


### 本地验证耗时整改（未宣称整体门禁通过）

本地执行器原为串行目标调度，远端四分片未用于本地。注册表修复后组合门禁通过34个目标，停于前端新增测试两处any；已修复并通过lint与集合语义。保留原回执，不重写为成功。便宜lint/typecheck前置，职责文档及三个守卫有独立入口，回执披露triggerPaths且明确仅目标级映射。尝试的manifest跨内容复用因依赖闭包未证明已撤回，严格复用规则保持。

剩余9个ORM入口去重为4次不同选择：两项page-finalize方法已在73项回执1796304312495856519实际执行；native_action.family覆盖view_set和contract；p0c与action_id入口的MODULE/TEST_TAGS完全相同。保留剩余检查责任，不再从头重复77目标。尚未实现本地分片，不能宣称整个效率目标已完成。


### 有界验证收尾

保留34项已通过目标及失败原回执，未重新执行整轮。剩余ORM按实际标签去重并合并：native family 27项通过（1796305514245176013），行业反馈/P0C/工作流50项通过（1796305527659128942）。前端生命周期夹具补嵌套描述；付款状态测试与语义声明测试改为调用实际P1声明/P0编译，分别203项和16项通过。最后未执行目标日志为`.runtime/p4-shard-recovery/final-unexecuted-targets.log`；源码lint和严格类型检查通过。组合门禁的失败历史保持，不伪造整体PASS。

当前本地定向证据已完成，待精确HEAD独立复核和远端集成。未实现本地并行、任意配置影响闭包或跨内容通用复用；这些限制不能冒充效率问题全部解决。


### 本地重复验证自动消除

P4计划器通过Make实际展开定义核对纯local.test配方、模块及正向selector包含关系，自动合并五个重复入口：native family覆盖view_set/contract，内容扩展类覆盖两项finalize方法，P0C覆盖同选择器action_id入口。未知配方、额外叶子先决条件、目标专属变量、排除selector均不去重；覆盖责任写入coveredOrmTargets，父目标必须真实执行通过。

当前变更计划79→74个本地目标，18→13个ORM入口，减少约28%独立ORM启动。339项测试11.259秒通过，其中真实Make载体只执行一次并保留组合selector；独立复核无剩余阻断。证据见`.runtime/p4-shard-recovery/orm-dedup-effective-make-tests.log`及`orm-dedup-comparison.json`。本次仅工具变化，不重跑既有业务ORM；未引入跨内容证据复用或并行调度。
