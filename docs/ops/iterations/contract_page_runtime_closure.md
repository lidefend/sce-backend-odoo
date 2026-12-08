# Contract Page Runtime Closure

## Runtime finding

At `6c38c568`, native-delegate navigation reaches the project pages, but the
runtime still exposed two deeper producer/consumer defects:

- Project initiation renders `manager_id` without its authoritative relation
  display name even though action context supplies a scalar user id. The
  handler had treated every request without an explicit profile as `edit`, so
  the recorded creation defaults never reached the contract.
- Project ledger collection triggers the legacy `ActionViewShell` session branch
  and raises a frontend initialization error before record opening. The direct
  `ActionView` consumer read `actionContract` from `sceneKey` before that ref was
  initialized.

## Batch boundary

- P0 record-free native form semantics: derive `create` only when the effective
  Action's first view is `form` and there is no record identity or active record.
- P0 Contract V2 `mainData` relation display projection.
- P0 product-page consumer initialization: declare the contract ref before scene
  identity consumption.
- Focused backend/frontend tests and guards.
- No ACL, record rule, native action/view, business model or Scene mapping change.

## Validation

- `make verify.unified_page_contract.v2.runtime`: passed, 192 tests.
- `make verify.p0_contract_producer.p0a.descriptor_conformance`: passed, 3
  tests in the first deployment candidate, including the nested
  `scene_contract` request without a flat `render_profile`.
- The first deployed acceptance then exposed a second concrete producer defect:
  a record request carried `record_id` and `render_profile=edit` but no explicit
  `view_type`, so dispatch resolved the action's first tree view while the
  handler attempted to refresh a form marker. The handler now derives `form`
  from record/render identity before dispatch; the focused target passes 4
  tests.
- `make verify.node_component_validation.unit`: passed, 235 tests.
- `make verify.frontend.contract_runtime.guard`: passed, 844 files scanned.
- `make verify.unified_page_contract.v2.assembler`: passed after bumping the
  assembled cache version and re-pinning its input digest.
- `make ci.local.iteration`: passed all 35 affected targets; the subsequent
  `.gitignore`-only affected set passed with 2 executed and 34 reused.
- After the record-form correction, `make ci.local.iteration` passed all 36
  affected targets.
- The runtime matrix then proved both product surfaces, but its probe still
  classified Scene wrapper requests as having no action/model. The probe now
  normalizes request identity from the authoritative contract response
  (`sceneEnvelope.nativeTarget`, `pageInfo`, and `sourceContext`).
- `node scripts/verify/business_entry_matrix_runtime_route.test.mjs`: passed,
  49 cases.
- `make verify.frontend.business_entry.matrix.browser` on deployed
  `2a9746e0f` / RC 80: passed with 2 entries, 0 problems and 0 console errors.
- `frontend/apps/web` lint and strict typecheck: passed.
- `frontend/apps/web` production build: passed.
- `git diff --check`: passed.

The prior `ci.local.iteration` receipt predates this root-cause correction and is
not reused. The browser result remains the final proof and must be rerun after
deployment for the project-ledger and project-initiation entries.

## Validation responsibility closure

The first rerun on the rebased candidate exposed a P4 selector gap rather than a
product failure: `requirements-odoo.txt` was a real Odoo process dependency but
had no local affected-target owner, so `ci.local.iteration` correctly stopped
with `unmappedPathCount=1`. The dependency is now grouped with the Docker build
runtime rule and selects `verify.ci.workflow.contract`; the selector retains
fail-closed behavior for genuinely unknown paths.

- `make verify.frontend.dev.incremental.unit`: passed, 378 tests, including the
  new dependency-path ownership assertion.
- `make ci.local.iteration`: passed, 43 executed targets, 0 blocked targets.
  The run covered frontend lint/strict typecheck, P0 contract production and
  consumption, ORM evidence, runtime orchestration, generated-report freshness
  and governance checks.
- Generated complexity and split-plan evidence were refreshed through their
  declared generators after the test-owner change.

The deployed-runtime proof remains intentionally separate: the candidate must
first be committed and released through `daily.runtime.candidate.release`, then
the two affected browser entries must be observed against the served revision
and build identity.

## Deployed user-path acceptance

Candidate `e5c526edb98ccdb5ad4f3505ce1d5c7b6b4c4051` passed the single
`daily.runtime.candidate.release` entry for `demo` and `platform_control`.
Authoritative readback reports:

- Product version `1.0.0-rc.84`.
- Served source and git SHA
  `e5c526edb98ccdb5ad4f3505ce1d5c7b6b4c4051`.
- Served frontend build
  `b93a711948973a994b1adbede7ef4a41910048d093512e14383518c048798359`.
- Published `construction.standard` and `construction.preview` snapshots 73 and
  74, each with 142 released pages and zero preview pages.
- Healthy `demo` and `platform_control` database, Redis, Odoo and Nginx
  containers, plus matching runtime-version and build-info readback.

The browser matrix ran as the actual `demo_role_pm` principal with the registered
daily overlay and observed two entries against that exact served revision:

- `smart_construction_core.menu_sc_project_project`: table rendered 15 records,
  search/detail readback passed, and the record contract opened without browser
  errors.
- `smart_construction_core.menu_sc_project_initiation`: the form opened as
  `form/create`, not edit, and exposed the declared creation defaults and
  authoritative relation display values.
- Aggregate result: `problems=0`, `console_errors=0`,
  `completeness=complete`. Evidence:
  `.runtime/acceptance/e5c526ed-scene-routes-pm/summary.json`.

Two failed attempts before this result were classified as validation-input
errors, not product defects: the negative-closure probe was first pointed at the
fixture overlay while using the daily database, and the matrix then excluded the
two already-passed entries until explicit reverification was requested. Reusing
the registered daily overlay and `SC_ENTRY_MATRIX_INCLUDE_PASSED=1` closed those
input errors without weakening the assertions.

## Publisher planner closure

The first `pr.push` preflight exposed the remaining cross-planner split: the
local planner selected an owner for `requirements-odoo.txt`, while the remote
backend planner still treated that exact path as an unresolved shared runtime
input. `.gitignore` was likewise reported as unknown impact even though it
already had a local verification owner.

The remote planner now gives an explicitly registered exact path precedence over
the broad `GLOBAL` fallback:

- `requirements-odoo.txt` selects `verify.ci.workflow.contract`.
- `.gitignore` selects `verify.pr.push.unit`.
- Broad categories and files such as `scripts/ci/orm_result_guard.sh` retain
  the existing conservative full-scope behavior.
- Truly unknown paths still fail closed.

Verified results:

- `make verify.ci.backend_impact_plan.unit`: 44 tests passed, including the
  exact-override positive case and the existing shared-runner full-scope case.
- `make verify.ci.backend_plan.exact`: passed with `reasons=[]`,
  `scope_mode=focused`, and only `smart_construction_core` and `smart_core`.
- `make verify.ci.workflow.contract`: passed.
