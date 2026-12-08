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
