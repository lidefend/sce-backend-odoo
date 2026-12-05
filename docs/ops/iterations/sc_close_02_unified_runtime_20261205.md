# SC-CLOSE-02 Unified Scene Runtime

## Objective

Close the Atomic Scene delivery path over native Menu/Action/Model/View and
Contract V2. A Scene identifies and organizes native capability; it does not
produce a second business page.

## Boundary

- Formal Product Layer: P0 mechanism with bounded P1 native scene declarations
- Modules: `smart_core`, `smart_construction_core`,
  `smart_construction_scene`, shared frontend runtime
- No deferred Composite compiler, My Work projection unification, budget change,
  deployment or persistent data change.

## Acceptance

- Every user-delivered Scene resolves to a real native target or fails closed.
- `project.management` resolves its declared Menu, Action, Model and Form View,
  maps `project_id` to a permission-checked `record_id`, and emits Contract V2.
- The frontend consumes only Contract V2 and contains no project-specific page
  synthesis.
- Duplicate `project.dashboard` identity, providers and dormant Composite block
  production are removed.

## Current State

The R3 implementation and affected local validation are complete. The candidate
remains `verification_pending` until the new exact HEAD passes required remote
integration checks.

## Historical R1/R2 Chain (Superseded)

The following chain records the earlier Composite implementation. It is retained
as history and is no longer the active delivery design.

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

- Moved the initial Composite Scene ORM proof into the construction product
  test boundary. R5 later relocated the renamed Atomic proof to its owning
  `smart_construction_scene` module.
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

## R3: Atomic Native Delivery and Validation Closure

R3 supersedes the bounded Composite compiler direction:

- deleted `scene_entry_contract_compiler.py`;
- removed `entry_intent`, runtime block hydration and page orchestration from
  `project.management` delivery;
- converted `project.management` to a minimal Atomic declaration over Menu
  `smart_construction_core.menu_sc_project_management_scene`, Action
  `smart_construction_core.action_project_dashboard`, Model `project.project`
  and Form View
  `smart_construction_core.view_project_dashboard_readonly_form`;
- mapped `project_id` to `record_id` through the backend authority boundary;
- removed the duplicate `project.dashboard` scene identity and its provider
  registrations;
- removed `project.dashboard` from the product role-landing source of truth and
  regenerated the shipped and verifier menu projections;
- added the Scene declaration ownership guard.

The validation selector was corrected so registered checks are not automatically
included. Only targets selected by changed paths are executed. On the final
affected run, 19 unchanged passed targets were reused and 17 affected targets
executed; `coveredOrmTargets` was empty.

Latest local evidence:

| Check | Result |
| --- | --- |
| `make verify.frontend.dev.incremental.plan` | 39 affected targets, zero unmapped paths, zero ORM |
| `make ci.local.iteration` | PASS, 17 executed, 19 resumed |
| `verify.role_surface.landing.contract.unit` | 35 tests PASS |
| `verify.scene.declaration.ownership.unit` | 5 tests PASS |
| `verify.scene.provider.registry.guard` | PASS |
| `verify.test.coverage.registry` | 21 tests PASS |
| `verify.unified_page_contract.v2.assembler` | PASS |
| Frontend lint, typecheck, navigation and Contract V2 consumption targets | PASS |

Receipt:
`.runtime/frontend-dev-validation/executions/20261205T104744Z-1034408-289665265/receipt.json`

All remaining state is unchanged: remote integration is not yet run on this
candidate, and no merge, deployment or user acceptance is claimed.

## R4: Remote Focused-Planner Alignment

The first exact-head remote backend plan rejected three runtime inputs that had
no declared owning audit:

- `addons/smart_construction_scene/services/scenario_dependency_diagnosis.py`
- `addons/smart_core/core/scene_ready_contract_builder.py`
- `addons/smart_scene/core/scene_provider_registry.py`

The mappings now bind those inputs to exact owning tests:

| Runtime input | Owning verification |
| --- | --- |
| scenario dependency diagnosis | `TestEnterpriseInitializationJourney` |
| Scene-ready Contract builder | `TestSceneRuntimeContractChain` |
| smart_scene provider registry | `TestSceneProviderRegistry` |

The new Provider Registry ORM guard also proved that the container addons root
cannot be discovered by directory name alone. `_resolve_addons_root()` now
recognizes the root through `smart_scene/__manifest__.py`, so local and
container layouts use the same authority.

R4 validation:

| Check | Result |
| --- | --- |
| `scripts.ci.test_backend_suite_plan` | 90 tests PASS |
| `verify.ci.workflow.contract` | 34 tests PASS |
| `verify.test.coverage.registry` | 21 tests PASS |
| `verify.enterprise.initialization.journey.orm` | 3 tests PASS |
| `verify.scene.runtime.contract_chain.orm` | 11 tests PASS |
| `verify.scene.provider.registry.orm` | 1 test PASS |
| `make ci.local.iteration` | PASS, 7 affected targets |

This keeps remote selection focused: the planner may choose exact owning classes,
but it does not expand these changes into all-module suites or unrelated ORM.

## R5: Exact-Head Shard Closure

The first focused remote run reached the owning tests but shard 0 failed:

- three existing `TestCoreExtensionV2Finalize` calls passed native Action/Menu
  parameters without the now-required Scene identity;
- `TestAtomicSceneNativeDeliveryOrm` ran from the wrong module and could not see
  the Scene-owned declaration;
- a dormant `project.management.scene.yaml` still injected Composite
  `workspace` zones into the Atomic declaration.

Corrections:

- native page tests derive `scene_key` from their real Action/Menu XMLIDs;
- the Atomic ORM proof now lives under `smart_construction_scene`, where its
  declared data is installed;
- the obsolete Composite YAML asset is removed;
- the published Scene record explicitly declares its complete identity and
  `v3` state;
- Scene declaration discovery uses the handler's privileged declaration env,
  while Action/View/record access remains evaluated under the caller;
- an empty declaration hook falls back to the DB/provider source instead of
  treating emptiness as authoritative success.
- `verify.project.dashboard.contract` now validates the Atomic Scene ownership
  and provider boundary instead of executing the retired Composite zones/blocks
  guards.
- `make/dev_test.mk` is classified as P4 control-plane tooling rather than
  backend runtime, so validation wiring changes do not trigger a product-module
  ORM full fallback.
- obsolete Composite dashboard guards are moved to `scripts/verify/retired/`
  and marked retired in the guard registry.

R5 validation:

| Check | Result |
| --- | --- |
| exact `smart_construction_core` owner classes | 98 tests PASS |
| `verify.scene_contract.v2.atomic_native.orm` | 3 tests PASS |
| `verify.node_component_validation.unit` | 182 + 52 tests PASS |
| `scripts.ci.test_backend_suite_plan` | 90 tests PASS |
| `verify.test.coverage.registry` | 21 tests PASS |

## R6: Independent Review Corrections

The independent review of `cb9f29b8` found four issues in the current delivery
path. R6 fixes them without expanding into the separately excluded legacy Scene
fact-ownership cleanup.

### Canonical Scene identity on embedded native pages

Canonical `/s/<scene>` routes keep their identity in route params while removing
duplicate Scene query keys. `ContractFormPage` previously read only query
identity, so an embedded native action could lose the Scene before Contract V2
admission.

`resolveSceneRouteKey()` now resolves the identity from route params, route meta,
or query in that order. The form contract loader uses the same helper.

### Declared native View selection

When an Atomic Scene declares `view_xmlid`, the backend now:

- resolves the XMLID to its real `ir.ui.view`;
- verifies Model and View type;
- verifies that the View belongs to the declared Action view set;
- passes the resolved `view_id` into the native Contract V2 request.

The real ORM test now asserts the final
`dataContract.dataMeta.sourceContext.formViewId` equals the declared View. A
counterexample declaration that points to an unbound project Form View returns
`SCENE_NATIVE_TARGET_INVALID`.

### Declared block and page actions

The shared V2 projection now maps `actionContract.actionRuleList` back to the
declared `sourceWidgetId`:

- widget actions become `block.actions`;
- `page.root` actions become page global actions;
- an action referencing an undeclared widget fails closed.

This keeps backend action identity, intent, and target available to the existing
PageRenderer instead of dropping them during presentation adaptation.

### Generic record context

`SceneContractBlockGridView` no longer hardcodes `project_id`. It reads the
selected Scene's declared `record_id_from` key and sends that declared context to
the backend. The shared guard now rejects product context keys in generic
runtime sources.

### Scene organization classification

Navigation relations no longer imply a Composite page. Explicit `scene_type`
wins; otherwise only page/composition facts classify an untyped legacy Scene as
Composite. `related_scenes` and `tiles` remain navigation metadata.

### R6 validation

| Check | Result |
| --- | --- |
| `verify.frontend.scene_entry_contract.unit` | 77 + 89 + 12 + 110 assertions/cases PASS |
| `verify.frontend.contract_v2_runtime_policy.unit` | 8 composite projection cases PASS |
| `verify.frontend.contract_projection_authority.unit` | 7 tests plus guard PASS |
| `verify.scene.shell_compiler.unit` | 17 tests PASS |
| `verify.scene_contract.v2.atomic_native.orm` | 4 real ORM tests PASS |
| `verify.frontend.lint.src` | PASS |
| `verify.frontend.lint.scripts` | PASS |
| `verify.frontend.typecheck.strict` | PASS |
| `verify.frontend.contract_basis.unit` | 15 tests plus guard PASS |
| `verify.frontend.standard_preview.unit` | 145 tests PASS |

### Explicit remaining boundary

R6 does not migrate the other active legacy page-producing Scene declarations.
The PR claim is therefore limited to the Atomic Scene native delivery closure.
Migrating or retiring those Composite Scene facts remains a separate product
iteration.
