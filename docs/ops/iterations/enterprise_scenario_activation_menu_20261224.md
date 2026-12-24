# Enterprise Scenario Activation Menu — 2026-12-24

- Branch: `fix/enterprise-scenario-activation-menu-20261224`
- Baseline: `e416ef1228967734fc9592fe9cc9486477beacb3`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: enterprise business-scene navigation and direct activation
- Module: `smart_construction_core`, `smart_construction_scene`, `frontend`

## Problem

Issue #1362 reports that Product Configuration → Scenarios and Pages → Business
Scenarios still opens the product scenario-definition list. That list exposes
technical sequence/code fields and edits the product definition's `active`
flag, rather than recording the current company's usage selection.

The repository already contains:

- `ScenarioActivationPanel` and `useScenarioActivation`;
- the company-scoped `scenario.activation.catalog.get`,
  `scenario.activation.set`, and `scenario.activation.centers.set` services;
- published navigation and menu hierarchy in `scenario_product_surface.json`.

## Responsibility boundary

`Formal Product Layer`: P1.

`Layer Target`: construction-product enterprise scenario configuration.

`Why Here`: the published menu hierarchy and company use choices are P1
product facts. The existing scene service already owns the mutation and
readback.

`Why Not Elsewhere`: product scenario definitions remain the source of product
composition and must not become a second company state store. Role and data
permission authority remain separate. `smart_core` receives no construction
specific navigation or copy.

`Blast Radius`: the published Business Scenarios menu target, the existing
activation panel presentation, and its regression proof. No new enablement
model or configuration key is added.

## Implementation direction

- Reuse the existing company-scoped activation page for the original Business
  Scenarios menu while leaving the product-definition action and views intact.
- Render published centers, scenarios, and menus as an expandable tree with
  direct switches.
- Keep stored company selection distinct from effective enablement and display
  server-provided blocked/not-effective reasons.
- Preserve child choices while a parent is closed and refresh application
  navigation after an authoritative write.
- Keep role authorization and data permission explicitly separate from this
  enterprise business-scope choice.

## Validation plan

| Gate | State | Owner | Reason |
| --- | --- | --- | --- |
| Exact branch/base and dirty scope | required | local preflight | binds this P1 candidate |
| Published menu target contract | required | product fact closure and targeted unit tests | original menu must enter company activation, not product definitions |
| Panel/composable direct switch behavior | required | `verify.frontend.workspace_scenario_lifecycle.unit` | verifies real consumer behavior and recovery |
| Product fact closure | required | `verify.product.fact_closure.orm` | preserves install and installed-fact contract reconciliation |
| Remote required checks | required | exact-head PR CI | integration gate |

## Result

Implemented:

- The original `业务场景` menu now points to
  `smart_construction_core.action_sc_product_scenario_business_scope`, whose
  declared `sc_web_surface` is `enterprise_business_scope`.
- The product-definition action `action_sc_product_scenario` and its tree/form
  views remain independent and unchanged.
- Product menu XMLIDs remain `noupdate`. The standard module migration
  `17.0.0.199/pre-migrate.py` releases that protection only for the target menu
  so its reviewed native XML declaration can apply once on existing databases;
  every other protected product menu remains untouched.
- `ScenarioActivationPanel` now renders direct switches at center, scenario and
  menu levels. The separate Save step was removed.
- Center/scenario/menu state distinguishes the company selection from effective
  state and reports parent/product blocking from the server contract.
- An unconfirmed failed write restores the prior switch state and keeps the
  tree available with an error message. A committed write whose navigation
  refresh fails retains the existing read-only refresh recovery path.
- The catalog contract version is `scenario_activation_catalog.v6`; menus are
  ordered by their published sequence and carry the declared sequence in the
  contract.
- Because `business_scene_enablement.py` is already an assembled contract cache
  input, the existing P0 cache identity is bumped from `v321` to `v322` and its
  recorded input digest is re-pinned. This invalidates stale assembled contracts
  without introducing another cache or reconciliation mechanism.

Verified:

- `make verify.frontend.workspace_scenario_lifecycle.unit`: passed, including
  110 server-consumer checks, the real composable lifecycle, failure rollback,
  center/scenario/menu switch rendering, company isolation and stale-response
  rejection.
- `make verify.frontend.typecheck.strict`: passed.
- `make verify.frontend.build`: passed.
- `make verify.frontend.page_contract_boundary.guard`: passed, including the
  published menu target and independent product-definition action checks.
- `make verify.product.menu.monotonic.unit verify.product.menu.native_inventory.unit`:
  passed.
- `make verify.contract.structure_lock`: passed.
- `make verify.unified_page_contract.v2.assembler`: passed with 69 tests and
  `sources=4` after applying PIT-009's existing cache re-pin.
- `make verify.product.fact_closure.orm`: independently passed in this
  worktree with the single mandated test:
  `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`;
  receipt:
  `.runtime/test-baseline/1798106259936162623/receipt.json`.
- `make ci.local.iteration`: passed with 14 affected targets, 169 non-zero
  tests, zero unmapped paths, and the mandated product fact target and scope
  `f47281de0322866ea6f7d669ffbab80159bb4dca078c9ab27db86e4383806895`.
  Receipt:
  `.runtime/frontend-dev-validation/executions/20261224T100550Z-2182695-571986769/receipt.json`.
- After the P0 cache re-pin, `make ci.local.iteration`: passed with 7 affected
  targets, 97 non-zero tests and zero unmapped paths. Receipt:
  `.runtime/frontend-dev-validation/executions/20261224T101532Z-2219535-273199201/receipt.json`.

The real-browser acceptance journey on a clean or deployed target remains the
final product-acceptance step after this candidate is integrated.

An intermediate `make pr.publish` preflight failed before any remote mutation
because the changed assembly input had not yet been re-pinned. The failure was
classified as a baseline/evidence defect under PIT-009 and fixed in the owning
cache identity; no product assertion was weakened.
