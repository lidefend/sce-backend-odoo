# INIT-DATA-04C approval review safety

Baseline: `4ed02411ca8d52acb9815d4d527372f8ee625b0b`.
Candidate: `feature/init-data-approval-review-safety-20261216`.

## Product responsibility

This batch continues on one initialization-data approval-safety branch and
locally closes all eight remaining approval gaps:

- G-004: a matching enabled approval step without an active reviewer fails
  before any `tier.review` is created.
- G-005: changing approval configuration while a review is waiting or pending
  creates a new Tier Definition revision without mutating the definition used
  by the in-flight review.
- G-010: reviewer computation and the pre-creation guard retain only enabled
  users allowed in the record company.
- G-009: the requester is excluded from stored reviewers and cannot approve or
  reject their own document.
- G-003: a `project_manager` approval step binds only to the current project
  owner when that owner remains qualified; peers and unowned projects do not
  receive a review instance.
- G-002: consecutive active steps with the same group and amount domain share
  one Tier Definition and one approval level.
- G-008: adjacent reviews exclude reviewers already assigned to the immediately
  preceding step; exhaustion fails before review creation.
- G-007: contract changes and site variations now support unified approval
  policies and Tier Validation callbacks while preserving direct handling when
  no policy is configured.

## Formal layer declaration

- Formal Product Layer: P1 construction industry standard product, with P4 evidence generation.
- Layer Target: equivalent consecutive-step coalescing, company- and project-owner-aware approval guards, Tier Definition revision on in-flight sync, and derived approval audit.
- Module: `smart_construction_core`; existing `init_data_04c` audit tooling.
- Standard vs User-Specific: enterprise standard product fact.
- Why Here: all construction business models using tier validation share this submission path, and the gap affects every enabled approval policy.
- Why Not Elsewhere: OCA and native Odoo source is read-only; frontend cannot derive approval readiness; persistent role, ACL, company-filter and policy-default changes are outside G-004.
- Blast Radius: enabled or future approval submissions whose matched step has no active reviewer; no default policy, role, ACL, view or schema change.

## Acceptance

- Empty active reviewer group raises a user-facing error before review creation.
- An active reviewer preserves the positive submission path.
- A policy change with waiting/pending reviews creates a new active definition,
  links the step to it, and leaves the old definition's name, reviewer group,
  domain and callback semantics unchanged while stopping it from future matching.
- Existing reviews retain the old reviewer group and new submissions use the new
  revision.
- A shared reviewer group may contain users from multiple companies, but each
  review stores only enabled reviewers allowed in its own company; a company
  with no such reviewer fails before review creation.
- A group containing only the requester fails before review creation; when an
  independent reviewer exists, the requester is excluded from stored reviewers
  and direct approve/reject calls are denied.
- A `project_manager` step includes the current project owner only when that
  user is an enabled member of the qualification group and company; other
  managers are excluded and unowned or unqualified projects fail closed.
- Consecutive active steps with the same group and domain share one definition
  and create one approval review; changing the group or domain splits them.
- Every adjacent approval step removes prior-step reviewers; if no independent
  remaining reviewer exists, no review is created.
- The sole product fact selector proves these paths on a freshly installed database.
- The isolated approval runtime audit records empty rejection, zero persisted
  reviews, active acceptance, immutable old semantics, new-revision use, rollback
  and disposable-database cleanup.
- All eight registered gaps close only when every corresponding runtime fact is
  verified; incomplete fixtures leave their gap open.

## Excluded scope

No default approval policy is enabled and no registered approval gap remains
open. No role, ACL, default approval policy, OCA/native source,
frontend, persistent migration, deployment or user acceptance is changed.

## Validation responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact identity | required | Git identity and agent run ledger | clean baseline and branch binding |
| static/pure audit | required | `make verify.init_data.approval_audit.unit` | complete and invalid runtime-proof counterexamples |
| generated audit reconciliation | required | `make verify.init_data.approval_audit.static` | keep G-004 open without complete runtime proof |
| governed product fact closure | required | `make verify.product.fact_closure.orm` | sole selector plus installation and installed-to-contract obligations |
| isolated runtime audit | required | `make verify.init_data.approval_audit.runtime` | empty rejection, active acceptance, rollback and database removal |
| affected module baseline | excluded | not applicable | highest-priority product rule forbids ORM selectors beyond the sole product fact selector |
| frontend | excluded | not applicable | no frontend or contract declaration changes |
| remote integration | required | exact-head required PR CI | exact candidate and current target base |
| scheduled release | excluded | not applicable | PR integration is not release qualification |

## Execution log

- Reused the continuing initialization-data worktree and product branch based on
  current main `4ed02411ca8d52acb9815d4d527372f8ee625b0b`; no new worktree was created.
- Registered the bounded P1/P4 objective before product edits.
- Extended the shared `tier.validation` preparation hook so every matching group
  step checks for at least one active reviewer before OCA creates any
  `tier.review`.
- Added the negative empty-group path and positive active-reviewer path to the
  sole product fact selector. All synthetic policy, project, reviewer membership
  and review records run inside a savepoint that is rolled back.
- Extended the disposable standard-install audit with the same negative, positive,
  no-review and rollback facts. G-004 closes only when all facts are verified and
  the disposable database has been removed.
- Extended `sync_tier_definitions` so a live review prevents semantic mutation of
  its definition. The step receives a new definition revision and the old
  definition is deactivated; its reviewer group, domain and callbacks remain
  byte-for-byte stable.
- Extended the sole selector and runtime audit with a live-review configuration
  change, an old review identity check, a new submission check and rollback of
  both role-group changes and definition revisions.
- Centralized the enabled/company-membership reviewer filter so submission
  gating and stored `tier.review.reviewer_ids` cannot disagree. The product and
  runtime checks use a shared group with one user in each of two companies and
  verify exclusion in both directions.
- Excluded the requester from reviewer assignment and added explicit approval
  and rejection denial checks, while proving that a separate eligible reviewer
  remains available.
- Bound `project_manager` steps to the current project's `user_id`, retaining
  only that qualified owner while excluding peer managers and rejecting
  unowned or unqualified projects before review creation.
- Coalesced adjacent active steps with matching group and amount domain into
  one Tier Definition, while a group change split the chain again.
- Added ordered adjacent-review reviewer computation and persistence so the
  stored reviewer set matches the pre-creation availability decision.
- Registered contract changes and site variations in unified policy selection,
  added review-version callbacks and model actions, and proved both configured
  and no-policy flows while rolling back all synthetic records.
- Regenerated the approval audit and complexity reports after the source change.

## Installed and runtime facts

| Fact | Result |
| --- | ---: |
| Empty active reviewer group | rejected before review creation |
| Reviews persisted after rejection | 0 |
| Active reviewer assigned | positive review created |
| Active reviewers on positive review | 1 |
| In-flight review definition revision created | true |
| Old definition deactivated for future matching | true |
| Old reviewer group, domain and callbacks preserved | true |
| Pending review retains old definition and reviewer | true |
| New submission uses new definition and reviewer group | true |
| Company A review contains only company A user | true |
| Company A review excludes company B user | true |
| Company B review contains only company B user | true |
| Company B review excludes company A user | true |
| Requester-only approval group | rejected before review creation |
| Requester in stored reviewers | false |
| Independent reviewer assigned | true |
| Requester direct approve/reject | both denied |
| Current project owner assigned | true |
| Other qualified project manager excluded | true |
| Unowned project submission | rejected before review creation |
| Current owner outside qualification group | rejected before review creation |
| Consecutive equivalent steps | shared one definition and one review |
| Changed approval group | split into distinct definitions |
| Adjacent reviewer overlap | excluded and persisted |
| Reviewer exhaustion after de-duplication | rejected before creation |
| Contract change through unified policy | submitted -> review -> effective |
| Site variation through unified policy | submitted -> review -> confirmed |
| No-in-flight shared definition group/domain split | distinct active definitions |
| No-in-flight disable/reorder/delete | remaining active definitions preserved |
| Repeated Tier Definition synchronization | stable mapping and active definitions |
| Project owner changed during review | old assignee blocked; no substitution |
| Reviewer inactive, role revoked or company eligibility lost | blocked; no substitution |
| Adjacent-step membership changed during review | blocked; no substitution |
| Synthetic fixture rollback | restored |
| Disposable approval-audit database | `sc_init_std_07676d618caf`, identity matched, cleanup `removed` |
| Approval gaps closed | 12 |
| Approval gaps still open | 0 |

## Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`; exactly one selector, `database_installation` and `installed_facts_to_generated_contract`; all configured and no-policy paths verified | PASS, 1 |
| Approval audit unit | `make verify.init_data.approval_audit.unit` | PASS, 26 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; all registered approval safety, 03R-A definition reconciliation and 03R-B dynamic eligibility facts verified; disposable database removed | PASS |
| Generated audit verification | `make verify.init_data.approval_audit.static` | PASS, 26 |
| Generated reports | `make ci.generated_evidence.preflight` | PASS, 18 |
| Incremental iteration | `make ci.local.iteration` | PASS |

The affected module baseline is intentionally excluded because the repository's
highest-priority product rule forbids ORM selectors beyond the sole product fact
selector. No browser, persistent migration, deployment or release qualification was
selected.

## 03R independent-review remediation

- Reopened G-002 after reproducing the reviewed no-in-flight failure through
  the sole real ORM selector: changing the second step's group left both steps
  on one definition, and disabling the second step also disabled the first
  step's definition.
- Replaced per-step mutation with desired-run reconciliation. Adjacent active
  steps with the same group and amount domain share one definition; group or
  amount changes split them; disabling, reordering or deleting a step preserves
  all remaining definitions; repeated sync is stable. Definitions referenced by
  live reviews keep their original semantics.
- Added decision-time eligibility re-adjudication for the original reviewer
  assignment: enabled state, current role membership, record company, current
  project owner and adjacent-step eligibility are checked before approve or
  reject. No replacement reviewer is assigned; no effective original reviewer
  raises a configuration error before review or business facts change.
- Removed contradictory audit text and hard-coded counts from the generator.
  Approval model and scope counts now come from parsed declarations; role
  matrix, configuration surface, execution closure, report, gap register and
  machine matrix consume the same current fact and verified runtime evidence
  set. Execution closure no longer carries stale hard-coded `GAP` rows.
- Extended the disposable runtime audit with no-in-flight group/domain split,
  disable, reorder, delete, repeated-sync and in-flight preservation probes plus
  the five dynamic reviewer-eligibility changes and no-substitution checks.
- Regenerated all approval audit outputs and complexity/split-plan evidence.

## 04C-04A read-only configuration usability audit

- Added a generated ten-capability matrix, ten-row configuration gap register
  and standalone report under `docs/audit/init_data_04c`.
- Current installed facts: 52 configurable business models, 17 approval
  scopes, 19 standard enterprise roles with 15 producing scope mappings,
  15 rules, 15 steps, 0 enabled rules, 0 approval instances and 0 configured
  approval-scope users in the standard empty-company baseline.
- Confirmed that runtime approval safety and configuration prevention are not
  equivalent: invalid configurations fail closed during submission or decision,
  but effective company headcount, role provenance, project-owner dynamics,
  step/adjacent-chain reachability, amount overlap/gaps, applicant-only groups,
  in-flight impact and structured remediation feedback are not yet available
  before enablement.
- Recorded ten gaps `ACFG-001` through `ACFG-010` as `OPEN`. No 04B product
  implementation, default approval enablement, role/ACL change or new approval
  engine is included.

## 04D-01 enterprise initialization fact investigation

- Added a read-only twelve-domain matrix and report under
  `docs/audit/init_data_04d`.
- Mapped enterprise basics, departments, jobs, employees/users, business roles,
  approval configuration, dictionaries, cost subjects, materials, finance,
  project management and scene entries to their existing authoritative models,
  computation mechanisms, management entries and contract projection.
- Found that the existing `build_enterprise_enablement_contract()` exposes only
  four steps and hard-codes department, employee and user status as `pending`;
  cost, materials, finance, project and scene facts are not represented in the
  enterprise initialization view.
- Recorded five investigation gaps without adding initialization-status models,
  completion flags, a second configuration center or any product data writes.

## 04C-04B approval configuration usability

- Replaced the old step-only `active_count > 0` implication with explicit rule
  state handling. A step save no longer enables or disables approval. An
  explicit enable/disable, mode and complete step list are validated and saved
  in one handler request; an invalid change to an enabled rule leaves policy,
  steps and Tier Definitions unchanged, while a disabled rule retains its draft
  steps.
- Added one backend `sc.approval.configuration.diagnostic` authority. It reuses
  the existing company/group eligibility, current project-owner,
  requester-avoidance, adjacent-reviewer and Tier-definition coalescing rules;
  it does not introduce a second approval engine.
- The read-only diagnostic returns company-filtered scope headcount, qualified
  role provenance, dynamic project-owner facts, one-reviewer risk, missing
  scope/no-step findings, adjacent exhaustion, amount coverage and actual
  matched chains, in-flight review impact and structured remediation metadata.
  Amount overlaps remain valid and show the resulting chain; only uncovered
  ranges block.
- The same precheck rejects an empty effective scope for each of the 52
  declared business models. A disabled rule can still save a complete draft;
  no standard role, ACL, person or default approval rule is created or enabled.
- The configuration GET contract accepts a read-only proposed draft for
  diagnosis, and the paired frontend sends one atomic explicit rule/step write
  only after backend diagnosis succeeds. The frontend renders backend scope and
  issue facts, does not recompute eligibility, and now permits draft step
  editing while approval is disabled.
- Extended the disposable standard-install runtime audit with all configuration
  usability probes and source-only gap closure predicates. ACFG-001 through
  ACFG-011 close only when the complete runtime probe and rollback checks are
  present; otherwise the generated register remains OPEN.
- Regenerated the approval report, business inventory, capability matrix,
  configuration gap register, execution closure, runtime behavior, machine
  matrix and isolated-install evidence from the same current fact set.

### Installed and runtime facts

| Fact | Result |
| --- | ---: |
| Configurable business models using the common precheck | 52 |
| Company-filtered scope headcount verified | true |
| Role provenance returned | true |
| Project-owner scope marked runtime-dependent | true |
| Single-reviewer applicant-avoidance warning | true |
| Empty-scope enable rejected with zero policy writes | true |
| Draft saved while a scope has no reviewer | true |
| Step-only save preserves disabled/enabled rule state | true |
| Explicit rule and steps committed together | true |
| Explicit disable retains draft steps | true |
| Invalid change to an enabled rule rejected atomically | true |
| Same-group adjacent steps retain coalesced semantics | true |
| Adjacent reviewer exhaustion blocks enable | true |
| Amount overlap allowed and actual chain shown | true |
| Amount gap blocks enable | true |
| In-flight review impact shown with preservation semantics | true |
| Structured response diagnostics returned | true |
| Configuration usability gaps closed | 11 |
| Standard installation: roles / rules / steps / enabled / instances | 19 / 15 / 15 / 0 / 0 |

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Approval audit unit | `make verify.init_data.approval_audit.unit` | PASS, 27 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; disposable database identity matched and cleanup `removed` | PASS |
| Generated audit verification | `make verify.init_data.approval_audit.static` | PASS |
| Approval configuration targets | `make verify.business_config.approval_targets.unit` | PASS, 28+8 backend and 20 frontend cases |
| Frontend strict typecheck | `make verify.frontend.typecheck.strict` | PASS |
| Frontend source lint | `make verify.frontend.lint.src` | PASS, 0 errors; 4 existing unrelated warnings |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 checks |
| Product fact closure | `make verify.product.fact_closure.orm`; sole selector, `database_installation` and `installed_facts_to_generated_contract`, cleanup `absent` | PASS, 1 |
| Incremental iteration | `make ci.local.iteration`; one affected backend target executed, ORM guard PASS | PASS, 1 |

The backend diagnostic contract and frontend `businessConfigSurface`
consumption are registered as one paired task in the same active run. The
candidate pairing identity is source commit
`c3a83caa2307e5bee552c7bea203f70fdc0cc9be`; both sides are bound to the
same-candidate `verify.business_config.approval_targets.unit` receipt with 36
backend cases and 20 frontend-consumption cases.

## 04D-02 read-only fact and contract design

- Added the twelve-domain read-only design under
  `docs/audit/init_data_04d/enterprise_initialization_readonly_fact_design.md`.
- Defined the six mutually exclusive states: `not_applicable`, `forbidden`,
  `misconfigured`, `not_configured`, `runtime_dependent` and `ready`.
- Fixed `env.company` as the request company authority and required mismatch
  rejection instead of reading `user.company_id`.
- Defined domain summaries, facts, structured issues and existing-contract
  actions without adding a persisted initialization model, completion marker,
  percentage or configuration center.
- Required on-demand domain reads after page entry rather than loading business
  facts in `system.init`; approval configuration must consume the 04B
  diagnostic directly.
- Updated the 04D-01 matrix and investigation so they no longer describe the
  closed approval configuration gaps as open. No 04D product implementation,
  role/ACL change, default data or persisted business fact was introduced.

## 04B-R dynamic reviewer configuration correction

- Replaced the adjacent reviewer check that subtracted whole qualification
  pools with an outcome over actual company users, the current requester and
  the single current-project owner variable. A chain is blocking only when no
  valid applicant/project-owner context can execute it; mixed outcomes return
  `ADJACENT_REVIEWER_RUNTIME_DEPENDENT` as a warning, and an exhausted runtime
  context is still blocked by the real submission guard.
- Added real ORM reconciliation for the reviewed example: project-owner pool
  A/B and finance reviewer B allow owner A to pass to B, while owner B is
  rejected before any review is created. A one-owner/one-finance combination
  with no possible context still blocks configuration enablement.
- Extended the disposable audit with the dynamic configuration outcome and
  runtime oracle. ACFG-007 now requires both the deterministic exhaustion and
  dynamic-risk proofs; all 11 configuration gaps remain bound to runtime
  evidence and close only with complete probe and rollback facts.
- Replaced the remaining historical `configuration_feedback`,
  `installed_fact` and `runtime_enforcement` descriptions with current
  behavior. Generated reports, capability matrix, gap register and machine
  matrix now agree that headcount, role provenance, amount coverage,
  pre-enable diagnostics and structured actions are present.

## 04D-03 and 04D-04 first-six-domain implementation

- Added one P1 read-only domain service and two Intent handlers:
  `enterprise.initialization.catalog.get` returns only a six-domain directory;
  `enterprise.initialization.domain.get` evaluates exactly one requested
  domain. Opening the page or login never bulk-evaluates approval rules.
- Every request uses `env.company`; a supplied `company_id` must equal that
  current company or the handler returns `COMPANY_CONTEXT_MISMATCH`. Company
  access is checked before domain facts, and an unauthorized domain returns
  `forbidden` with no counts, facts, issues or actions.
- The response contract contains facts, six mutually exclusive domain states,
  structured issues and existing native action references. Service read
  failures remain load errors with retry and are not converted into a
  configuration state.
- Implemented D-01 through D-06 from current authoritative facts:
  company identity and cost source; department scope and hierarchy;
  company-scoped jobs; separate employee/account/link facts; enabled roles
  versus active personnel assignments; and approval configuration.
- D-06 invokes the existing 04B `sc.approval.configuration.diagnostic` and
  returns only aggregate policy, reviewer, blocking, dynamic and in-flight
  counts. It exposes no reviewer ID list or in-flight business record.
- Replaced the four hardcoded `pending` open-company steps in
  `build_enterprise_enablement_contract` with the same light on-demand domain
  directory. The action now declares the `enterprise_initialization` admin
  surface and projects `/admin/enterprise-initialization`.
- Added the paired frontend view. It requests the catalog on entry, requests a
  domain only after selection, rejects cross-company or stale responses,
  re-evaluates after company-context activation and opens remediation through
  the current user's route authority by action XMLID.
- No initialization state model, completion percentage, manual marker, second
  configuration center, default data, role or ACL change was added.

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make ci.local.iteration` on the bundle install, sole ORM selector, receipt `.runtime/test-baseline/1797479919183073842/receipt.json`; obligations `database_installation` and `installed_facts_to_generated_contract` | PASS, 1 |
| Approval audit unit | `make verify.init_data.approval_audit.unit` | PASS, 27 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; dynamic fields verified, all 52 models checked, cleanup `removed` | PASS |
| Approval audit generation | `make verify.init_data.approval_audit.static`; no stale capability feedback | PASS |
| Frontend lifecycle and component | `make verify.frontend.workspace_scenario_lifecycle.unit`; catalog-on-demand, domain detail, company switch, stale response, unmount | PASS |
| Route authority and bootstrap policy | `make verify.nav.pro01r.route_authority.unit`; 14 bootstrap policy cases | PASS |
| Frontend strict typecheck | `make verify.frontend.typecheck.strict` | PASS |
| Frontend source lint | `make verify.frontend.lint.src` | PASS, 0 errors; 4 existing unrelated warnings |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 |

D-07 through D-12 were outside that earlier batch and were held for the next
stage review. Their implementation and verification are recorded below.

The 04B-R and 04D backend/frontend pair is bound to implementation commit
`23d15e4a3ceba972430208bb259ffe6d80de92b6`. The governed publication
preflight executes the sole product selector on the metadata head containing
that source commit; the paired frontend lifecycle target remains
`verify.frontend.workspace_scenario_lifecycle.unit`.

## 04B-R2, 04D-R and D-07–D-12 implementation

- The 04B diagnostic now preserves every valid requester/project-owner context
  class instead of dropping applicant-avoidance failures. A chain with no
  executable context returns either adjacent exhaustion or applicant
  exhaustion and blocks enablement; mixed outcomes remain runtime-dependent.
  Request-local caches reuse company users, scope facts and in-flight reviews
  across one diagnosis request.
- D-06 now calls the native `get_active_policy()` selection for every configured
  model. A company rule overrides its shared rule, inventory counts remain
  separate from effective counts, and historical waiting/pending reviews are
  counted independently of whether a rule is currently enabled.
- D-04 employee links only accept enabled internal users with current-company
  access. D-05 distinguishes configured, published and effectively assigned
  roles, and excludes draft assignments and unpublished versions.
- The frontend rejects a domain response whose `domain_id` differs from the
  request target. A `forbidden` receipt must have empty facts, issues and
  actions; every visible domain must include at least one fact.
- Added D-07 through D-12 reads for dictionaries, cost configuration, material
  readiness, finance settings, project creation/lifecycle and scene delivery.
  Missing business records remain `not_applicable` where that is a valid empty
  tenant state. D-12 is contributed by `smart_construction_scene` through a
  stateless abstract diagnostic extension; `smart_construction_core` has no
  reverse import and no UI contract is eagerly produced.
- Added native remediation references for these domains in the existing
  initialization views. No initialization state table, completion marker,
  second configuration center, prefabricated people, default approval or ACL
  change was introduced.

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`; core and bundle receipts `.runtime/test-baseline/1797483271670678881/receipt.json` and `.runtime/test-baseline/1797484175077935199/receipt.json` | PASS, 1 each |
| Approval audit unit | `make verify.init_data.approval_audit.unit` | PASS, 27 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; applicant exhaustion and legal amount overlap both verified, cleanup `removed` | PASS |
| Generated audit verification | `make verify.init_data.approval_audit.static`; 11 CLOSED / 0 OPEN | PASS |
| Frontend lifecycle and native initialization contracts | `make verify.frontend.workspace_scenario_lifecycle.unit` and `make verify.navigation.publication_consumers.unit` | PASS |
| Frontend strict typecheck and lint | `make verify.frontend.typecheck.strict` and `make verify.frontend.lint.src` | PASS, 0 lint errors |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 checks |
| Incremental iteration | `make ci.local.iteration`; bundle ORM target and all guards | PASS |

The implementation and generated evidence above are bound to source commit
`6b9dc72ba06ab87d56192a83c00fa87e070e4cae`. Publication still runs the
governed exact candidate preflight before updating the original PR.

## INIT-DATA-04D-05 初始化事实权威收口

- D-12 不再用 `load_runtime_surface()` 把发布快照当成安装事实：发布和安装分别读取，
  公司启用使用 `company_delivery_selection()` 返回的 `scoped_index`，用户授权使用
  `runtime_menu_scope()` 在当前数据库解析出的菜单身份。
- D-12 的可渲染事实改为读取 `ir.actions.act_window.views` 解析后的 View Set，只把
  具有真实 `viewId` 且有客户端渲染器的行计为可渲染；仅有受支持的 `view_mode`
  不再算证明。安装态测试同时替换页面处理器和 Contract V2 组装入口，断言完整页面
  生产调用次数为零。
- 审批诊断的可能申请人限定为当前公司启用的内部账号，并进一步使用目标模型原生
  读取 ACL 排除无资格账号。外部共享账号和没有模型读取资格的账号不能制造可行组合；
  内部 ACL 通过但具体业务提交资格未知时保留办理时动态风险。
- 单步骤审批不再被标为连续审批风险。只有确定性申请人耗尽仍使用申请人耗尽阻断；
  存在其他未知申请人的混合结果只保留单审批人风险提示。
- D-07 从当前公司已启用业务场景 Action 的目标模型字段域派生所需字典类型，不再固定
  五种全局必需字典。D-08 移除对阶段要求的重复判定。D-09 在物资业务启用但无材料
  档案时报告 `not_configured`，并只在库存场景要求仓库与内部库位。D-10 不再把具体
  单据付款账户固定为 `runtime_dependent`。D-11 在项目业务启用但尚无项目时报告
  `not_configured`，阶段要求为空表示采用默认流程。
- 新增 `docs/audit/init_data_04d/enterprise_initialization_fact_authority_audit.md`
  与 `enterprise_initialization_gap_register.csv` 独立登记本次发现；04C 的 11 项
  ACFG 缺口保持原关闭口径，不因本轮新增发现重开。

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Product fact closure | `make verify.product.fact_closure.orm`; core receipt `.runtime/test-baseline/1797487757712634694/receipt.json` | PASS, 1 |
| Bundle product fact closure | `make ci.local.iteration`; bundle receipt `.runtime/test-baseline/1797491135439752259/receipt.json`; D-12 uses actual scene extension and page-production call count is zero | PASS, 1 |
| Approval audit unit | `make verify.init_data.approval_audit.unit`; 27 generator tests | PASS |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; external applicant excluded, internal chain-outside applicant dynamic, single-step classification, cleanup `removed` | PASS |
| Approval audit generation | `make verify.init_data.approval_audit.static`; ACFG remains 11 CLOSED / 0 OPEN | PASS |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 checks |

INIT-DATA-04D-05 source and audit materials are bound to commit
`5a17a0a64db0815bf926b9b061b77fe7ddde7579`. The bundle receipt binds the same
implementation bytes; PR integration remains subject to the separate
exact-head remote checks.

## INIT-DATA-04D-06 最终定点收口

- D-12 的有效业务范围先对发布场景身份和当前维护安装场景身份取交集，再要求安装
  声明在当前数据库存在可解析绑定，并经过公司场景、中心和菜单选择。只有发布与安装
  不重合时，各层独立数量可以存在，但公司有效启用、用户授权和可交付数量均为零，
  不返回 ready。D-07～D-11 的适用性统一消费该有效范围。
- D-12 页面生产守卫现在同时拦截 `UiContractV2Handler.handle`、
  `unified_page_contract_v2_assembler.assemble_unified_page_contract_v2` 以及
  `ui_contract_v2` 模块中已经直接导入的同名函数引用。测试额外故意调用一次
  `ui_contract_v2.assemble_unified_page_contract_v2`，确认守卫会记录调用并失败，
  不再存在直接导入引用漏拦的覆盖缺口。
- D-10 在财务、税务和会计场景均未启用时提前返回 `not_applicable`，不再查询
  `account.account`、`account.journal` 或 `account.tax`。
- 审批申请人的 ACL 探测异常单列为未确认集合，不进入已确认可读申请人，也不能
  产生确定的 `safe` 或 `applicant_exhausted`。运行证据
  `applicant_scope_acl_exception_unconfirmed=true` 证明异常保留为动态风险。
- `enterprise_initialization_gap_register.csv` 新增 04D-06A～06E；04C 审批
  缺口保持 11 CLOSED / 0 OPEN，不因本次资格异常修正重开。

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Bundle product fact closure | `make ci.local.iteration`; receipt `.runtime/test-baseline/1797494166637488154/receipt.json` | PASS, 1 |
| Approval audit unit | `make verify.init_data.approval_audit.unit` | PASS, 27 |
| Approval runtime audit | `make verify.init_data.approval_audit.runtime`; ACL exception unconfirmed, cleanup `removed` | PASS |
| Approval audit generation | `make verify.init_data.approval_audit.static`; 11 CLOSED / 0 OPEN | PASS |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 checks |

## INIT-DATA-04D-06R 项目适用性最终修正

- D-11 删除了由历史项目反推业务适用性的 `bool(projects) or`。项目适用性现在只来自
  发布、安装、数据库绑定和公司选择交集后的有效业务范围。
- 项目业务不适用时，D-11 在查询 `project.project`、项目阶段和项目负责人资格前直接
  返回全 `not_applicable` 事实；历史项目不再触发初始化诊断。
- bundle 安装态回归覆盖：发布为空但存在有效项目、仅发布财务业务但存在项目和缺失
  阶段、项目业务停用但存在历史项目，三者均为 `not_applicable`；项目业务启用后
  无项目为 `not_configured`，完整项目为 `ready`。
- `enterprise_initialization_gap_register.csv` 新增 `INIT-DATA-04D-06R`。本轮不改
  审批诊断或前端，不重新运行审批审计和前端验证。

### Validation evidence

| Result | Tool / evidence | Status |
| --- | --- | --- |
| Bundle product fact closure | `make ci.local.iteration`; receipt `.runtime/test-baseline/1797497159423608283/receipt.json` | PASS, 1 |
| Generated evidence | `make ci.generated_evidence.preflight` | PASS, 18 checks |

INIT-DATA-04D-06R implementation and audit records are bound to source commit
`ee7e40eccfe2d395b31d2652b4a70e5558ad5b05`. Publication still runs the
governed clean-HEAD preflight before updating PR #1277.

INIT-DATA-04D-06 implementation and audit records are bound to source commit
`429b8089686b5a6b7dd63638fe11915602b0e778`. Publication still runs the
governed clean-HEAD preflight before updating PR #1277.

## Mainline integration merge

- Merged exact main `fb9f1d9991add5466f95bdba64d96a703f807372` into the
  published branch with governed merge mode; merge commit
  `7126dd4258f8d3c66cc94ec1b1096a4fb7fdb90b` preserves the original branch and
  main as parents.
- Conflict resolution preserved both histories. The only code conflicts were
  the assembled-contract cache version and pin in `ui_contract_v2.py` and its
  guard. The merged cache version advances to `v281`, with a recomputed digest
  for the merged assembly inputs (`8c934641...`).
- Complexity, split-plan and component-driver generated reports were regenerated
  from the merged source. `make verify.unified_page_contract.v2.assembler` and
  `make ci.local.iteration` passed on the merge candidate; bundle ORM receipt is
  `.runtime/test-baseline/1797506035131584716/receipt.json`.

Remote exact-head checks remain the final integration gate after pushing this
merged candidate.

After the merged candidate was pushed, `professional_quality_checks` failed only
its approval audit generation check with `installed_source_digest` drift caused
by newly merged main source files. This was classified as
`baseline_evidence_defect`. `make verify.init_data.approval_audit.runtime`
re-captured the isolated installation evidence and
`make verify.init_data.approval_audit.static` passed again; the resulting
evidence-only refresh is committed as
`390d24f70d4bccca0b6ec6b3eb6865f5b0730618`.

The first exact-head remote run also exposed two independent integration
defects:

- `frontend_release_gate` rejected the enterprise initialization panel because
  it rendered boolean facts with local `是/否` literals. The component now
  consumes `FIELD_VALUE_TRUE_TEXT` and `FIELD_VALUE_FALSE_TEXT` from the
  platform field-semantics authority; localized-display, component,
  typecheck and lint checks pass.
- `public_guard` classified two historical snapshots of the 04D gap register
  as bank account patterns because an audit receipt timestamp followed the
  word `account`. Both exact blob/path pairs are now registered as false
  positives; the rule remains unchanged. The clean-history guard and its 44
  tests pass.

The local clean-history scan and final source candidate are bound to
`48f1ed935a84614afff62fc4167f313ef092b4d3`.

## Completion status

| Dimension | Status |
| --- | --- |
| Batch acceptance | 03R retained; 04B-R2 and 04D-R corrected; 04D-05 fact-authority correction and D-01–D-12 verified on core/bundle installs; exact-head PR CI pending |
| Mainline integration | Exact main `fb9f1d999` merged locally in `7126dd425`; local merged-candidate checks passed; exact-head remote checks pending |
| Deployment | Not run |
| User acceptance | Not started |
