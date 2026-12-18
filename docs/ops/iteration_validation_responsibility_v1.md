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

The effective-fact oracle is Odoo itself: installed registry, menus, actions,
views, ACL and runtime resolution are consumed through production code. The
validator must not create a parallel fact resolver, alternative ORM, or a
fixture-only truth path. Test doubles are limited to negative and branch cases;
they cannot prove configured facts or replace the production contract chain.

Failure ownership is direct: wrong configuration facts return to the
configuration owner; wrong generation or dispatch returns to P0; missing or
broken Odoo-native behavior is a platform prerequisite outside this product
validation layer.

The active run declares the exact local proof surface through
`validation_baseline` (the shared configuration) or an explicit
`validation_inclusions.targets` overlay. The required set is
`B + Delta + R`: the shared owned-logic baseline, exact changed product
responsibility, and explicit risk obligations. Local execution is restricted to
that union:

- Contract generation and lifecycle logic.
- Contract dispatch and frontend consumption logic.
- Changed installed configuration facts and their Contract V2 projection.
- Changed installed field declarations and their Contract V2 descriptors.
- Affected P0/P1 business, permission and workflow assertions.
- Owning tests and static checks for changed verification tools.

Targets outside that explicit set are not executed by the ordinary local, PR or
release lanes. Platform installation/upgrade may run first to make the
installed-ready database available, but that preparation is a prerequisite, not
additional validation evidence and not a reason to add Odoo mechanism tests.

The single source for those targets is
`config/ci/owned_logic_validation_baseline_v1.json`. Local iteration, the
professional PR/release backend producer and the frontend release gate consume
its backend, frontend and tooling channels respectively. The release candidate
gate aggregates those same producer results; it does not introduce another test
selection or Odoo mechanism suite.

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

Ordinary local, PR and release lanes do not run whole product modules, full
browser matrices, demo/acceptance suites or Quick. Those remain explicit audit
or diagnostic tools. The shared owned-logic baseline supplies the ordinary
validation target set for every lane.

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
| Local targeted | A developer change; `make ci.local.iteration` | Current HEAD plus explicit dirty scope | Owned-logic backend, tooling and frontend channels, with non-zero targeted tests | `local_diff_confidence` | PR integration, release eligibility or Odoo mechanism proof |
| Remote integration | Ordinary PR open/sync; the four required PR workflows | Exact PR HEAD against the current target base | Owned-logic backend/tooling in `professional_quality_gate` and frontend in `frontend_release_gate` | The merge gate when every current required check passes | Scheduled mainline release eligibility |
| Explicit candidate | PR `ci:candidate` label | Exact candidate HEAD/base | The same owned-logic backend/tooling/frontend plans | Exact candidate-build eligibility | A different test universe, operator mainline audit or scheduled result |
| Operator full release | `make release.main_full EXPECTED_MAIN=<sha>` | Exact main head/tree, four newly dispatched `workflow_dispatch` runs | Same public/professional/frontend/release-condition set and same owned-logic plans as the scheduled lane | `operator_full_audit` candidate-build eligibility | A `scheduled_mainline` observation, PR merge acceptance or deployment authorization |
| Scheduled release | Cron `0 18 * * *` on `main` | One scheduled slot, exact current main head and tree | `public_guard`, `professional_quality_gate` with owned-logic plus product fact closure ORM, `frontend_release_gate` with owned-logic plus build, and `release_candidate_gate` | `candidate_build_eligible` for that exact current main head/tree | PR merge acceptance, deployment authorization, Odoo mechanism proof or a substitute for a PR's exact-head checks |

The scheduled four-workflow set is intentional. `release_candidate_gate` is
not a substitute for the three producer workflows: it waits for the exact-head,
same-scheduled-slot runs of `public_guard`, `professional_quality_gate` and
`frontend_release_gate`, then materializes the
`sce.release_condition.v1` artifact. Release evidence separately verifies the
exact backend, tooling and frontend plan identities produced by those same
workflows, plus the authenticated product-fact closure and frontend build
steps. `merge_policy_gate` remains the PR merge aggregator and is not a
mainline release producer.

Demo and acceptance diagnostics use the same `backend_test_suite` carrier only
through an explicit owner dispatch selecting `demo` or `acceptance`. They are
neither ordinary product iteration paths nor scheduled release evidence, and do
not establish Odoo installation, ORM, ACL or native-view correctness for a
product candidate. Product ORM evidence remains exclusively
`verify.product.fact_closure.orm`.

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

## Owned-logic validation routing

The shared baseline is partitioned into three channels without overlap:

| Channel | Responsibility | Ordinary consumers |
| --- | --- | --- |
| Backend | Contract V2 generation, lifecycle, dispatch and runtime conformance through the production Odoo fact path | Local iteration; professional PR/release producer |
| Tooling | Selection logic, workflow contracts and the owned-logic baseline loader/planner | Local iteration; professional PR/release producer |
| Frontend | Contract consumption, renderer policy, lint and strict type checking | Local iteration; frontend PR/release producer |

The local run executes all three channels. The two PR/release producer
workflows execute their channels against the exact candidate identity, each
emits a deterministic plan artifact, and release evidence requires the exact
backend, tooling and frontend target sets and plan digests from the baseline.
`deferredRemoteTargets` remains a planner compatibility marker for an explicit
module-baseline audit; the ordinary owned-logic plan does not add those targets.

Configuration changes remain inputs to the contract mechanism. Their owning
validation is:

1. The module must install or upgrade successfully before validation starts;
   failure there is a platform/configuration prerequisite failure.
2. From that installed-ready database and candidate runtime, execute the scoped
   `configuration_fact_scope`: changed record XMLIDs, installed values,
   authorization facts and their generated Contract V2 projections.
3. Execute the scoped `native_field_scope` for ordinary or relational field
   declarations. Static labels, relation targets, compute/related/inverse
   bindings and selection values are read from installed facts and compared
   with the production descriptor projection. Dynamic domain/default/groups or
   field removal without an exact result mapping records `BLOCK`.
4. Route a wrong configured fact to its configuration owner, wrong generated or
   dispatched contract to P0/P1 product logic, and wrong presentation to the
   frontend consumer.

No file-extension rule, changed-path count, module baseline, browser matrix,
demo suite or acceptance suite adds Odoo-native proof obligations to the
ordinary lanes. Explicit audit commands remain available, but their results do
not replace or expand the shared baseline.

### P4 validation of validation tooling

A validation-tooling PR does not inherit product P0/P1 contract or ORM tests
merely because a tool file or an existing test carrier maps broadly to those
paths. Its local responsibility is the affected tooling unit/contract set,
Workflow and Release evidence verification, plus the exact installed-fact probe
or L3 sample that exercises the changed mechanism.

The active run records any product targets excluded by this rule under
`validation_exclusions`, with the reason that the candidate changes no product
code, configuration, contract or runtime behavior. This is an explicit SKIP,
not a path-based fallback. Remote PR checks still evaluate the exact candidate
against its current base.

Unknown, invalid or nonexistent product paths fail closed before a producer
plan is accepted. The responsibility matrix is cross-checked against path
ownership, the real selector entrypoints and executable assertion targets, so
a selector name cannot exist only as documentation.

## Candidate and Release business completion

Candidate and Release retain an independent L3 obligation. The focused contract
`config/ci/release_business_completion_v1.json` binds reviewed existing tests
for contract approval, payment approval/rejection, project and contract
readback, and Company A/B isolation. The producer runs only those exact tests;
it does not install or execute complete product, demo or acceptance module
suites.

The Release evidence verifier requires:

- exact current-main head and tree;
- a clean, non-zero `local.test` receipt;
- exact reviewed selectors and test identities;
- receipt and execution-log SHA256;
- the obligation set from the Release business-completion contract.

The frontend release report remains the independent L2 consumer proof for
startup, rendering, action execution, roles, accessibility, responsive layout,
error recovery, performance and static release guards.
