# SC-CLOSE-02 Unified Scene Runtime

## Objective

Compile Composite Scene entry content into final Contract V2 in the backend and
make the frontend consume only that contract through the existing decoder,
store and renderer inputs.

## Boundary

- Formal Product Layer: P0 with a bounded P1 Scene content adapter
- Modules: `smart_core`, `smart_construction_core`, shared frontend runtime
- No My Work projection unification, Scene fact cleanup, budget changes,
  deployment or persistent data changes.

## Acceptance

- `project.management` entry produces final Contract V2 with declared block
  widgets and data sources.
- `SceneContractBlockGridView` no longer synthesizes a page contract or fetches
  runtime blocks.
- Native and Composite delivery share the Contract V2 decoder/store.
- Existing `PageRenderer` remains a presentation consumer of a declared view
  projection.

## Current State

Implementation and affected local validation are complete. The candidate is
`verification_pending` because exact-head remote integration and publication
have not been requested or performed.

## Delivered Chain

1. `UiContractV2Handler` resolves the effective Scene declaration and executes
   only the declared `entry_intent`.
2. `scene_entry_contract_compiler` hydrates declared runtime blocks and compiles
   the Scene entry into one `page_orchestration` source. It does not expose a
   second frontend page contract.
3. `assemble_unified_page_contract_v2()` remains the single final contract
   producer. Block widgets now retain the backend-declared `blockType` and
   `dataSource`.
4. `SceneContractBlockGridView` loads `ui.contract.v2` for the Scene and uses the
   same decoder/store path as native pages. It no longer synthesizes a page
   contract or issues block fetch requests.
5. `pageRendererProjection` is a strict field transport from final Contract V2
   into the existing `PageRenderer` input. Missing scene/page/container/widget/
   data-source declarations raise `ContractGapError`; there is no frontend
   fallback.

## Contract Authority Rule

Shared frontend runtime code and its composite runtime fixtures must not contain
construction-product model, scene or XMLID facts. Product facts belong to the
backend declaration/ORM verification layer.

`verify.frontend.contract_projection_authority.unit` rejects:

- product literals such as `project.management`, `project.project`,
  `payment.request`, `construction.contract`, or
  `smart_construction_core.*` in shared composite runtime/tests;
- hardcoded page type, layout, zone, display mode or priority in the renderer
  projection;
- frontend fallback operators in the projection;
- restoration of runtime block fetch or frontend contract synthesis.

The rule is wired into `verify.frontend.contract_basis.unit`,
`verify.frontend.pr.unit`, `verify.frontend.release.unit`, and the local
`ci.local.quick.run` lane.

## Validation

| Check | Result | Evidence |
| --- | --- | --- |
| `make ci.local.iteration` | PASS | `.runtime/frontend-dev-validation/executions/20261205T082100Z-3939576-963546727/receipt.json` |
| Contract V2 boundaries / node validation / assembler | 275 + 57 tests | `.runtime/agent-runs/SC-CLOSE-02-20261205/ui_contract_v2_boundaries.json`, `.../contract_assembler.json` |
| Scene entry + Composite runtime | 30 unittest tests plus non-zero Node/component assertions | `.runtime/agent-runs/SC-CLOSE-02-20261205/scene_entry_frontend.json` |
| Contract V2 consumer projection | 46 declared cases | `.runtime/agent-runs/SC-CLOSE-02-20261205/frontend_contract_consumer.json` |
| Frontend projection authority guard | 6 tests | `.runtime/agent-runs/SC-CLOSE-02-20261205/frontend_contract_projection_authority.json` |
| Frontend contract basis guard | 21 tests | `.runtime/agent-runs/SC-CLOSE-02-20261205/frontend_contract_basis.json` |
| Real ORM Composite Scene | 3 tests | `.runtime/agent-runs/SC-CLOSE-02-20261205/composite_scene_orm.json` |
| Frontend lint/typecheck | PASS | `make verify.frontend.lint.src`, `make verify.frontend.lint.scripts`, `make verify.frontend.typecheck.strict` |
| Generated evidence / freeze preparation | PASS | `make ci.delivery.freeze.prepare` |

The real ORM case creates a non-superuser project-manager identity, proves that
the project is visible under the canonical project authorization service, and
then generates the final Contract V2 through the real handler/assembler chain.

## State Boundaries

- Local targeted: passed on the dirty stage identity recorded by the run.
- Remote integration: not run; exact-head PR CI remains required after a later
  authorized publication.
- Scheduled release: excluded.
- Deployment and user acceptance: not run.
- No budget, persistent database, product business source or deployment state
  changed.

## Remote Integration Correction

The first PR #1144 run failed closed in `backend_impact_suite / plan` because
three runtime inputs in the PR's complete Contract V2 closure were not mapped to
an independent focused audit:

- `addons/smart_core/core/contract_lifecycle.py`
- `addons/smart_core/delivery/scene_shell_compiler.py`
- `addons/smart_core/handlers/ui_contract_v2_authority.py`

`backend_impact_suite / verify_coverage` failed because the plan artifact was
never produced; `backend_suite` was skipped as a downstream consequence. No
product test ran and failed.

The planner declarations now map the first two handler/lifecycle inputs to
`TestUiContractV2RevalidationOrm` and the Scene shell compiler to
`SceneShellCompilerTests`. The focused-plan regression asserts exact coverage.

Validation for the correction:

- `python3 scripts/ci/test_backend_suite_plan.py`: 88 tests PASS.
- `make verify.ci.precise_selection.unit`: 218 tests PASS.
- `make verify.ci.workflow.contract`: PASS.

## R2: Real ORM Ownership and Scene Identity

The first real backend run exposed two test-boundary defects:

1. The Composite Scene ORM test ran under `smart_core` but referenced the
   `smart_construction_core.group_sc_cap_project_manager` XMLID. That XMLID is
   not installed under the platform module's dependency boundary.
2. The Atomic Scene descriptor test hardcoded `projects.list` instead of
   deriving the native delegate key from the real Menu and Action XMLIDs.

Corrections:

- Moved the Composite Scene ORM proof to
  `smart_construction_core/tests/test_scene_contract_v2_delivery_orm.py`.
- Added `verify.scene_contract.v2.composite.orm` and registered the tag in the
  coverage registry.
- Kept the non-superuser project-manager authorization proof and the real
  `ui.contract.v2` handler/assembler chain.
- Removed the industry XMLID dependency from `smart_core` verification.
- Updated the Atomic descriptor test to derive `scene_key` through
  `native_delegate_scene_key()` from the declared Menu/Action identity.
- Scene Admission behavior was not relaxed.

R2 validation:

| Check | Result |
| --- | --- |
| `verify.ui_contract.v2.revalidation.orm` | 2 tests PASS |
| `verify.scene_contract.v2.composite.orm` | 1 test PASS |
| `verify.p0_contract_producer.p0a.descriptor_conformance` | 2 ORM tests plus descriptor decode PASS |
| `scripts/ci/test_backend_suite_plan.py` | 89 tests PASS |
| `verify.ci.precise_selection.unit` | 219 tests PASS |
| `verify.test.coverage.registry` | 21 tests PASS |
