# Enterprise Scenario Activation R1 — 2026-12-24

- Branch: `fix/enterprise-scenario-activation-r1-20261224`
- Baseline: `f266e28d960bdeaf76abb17dc05d6dc6369561d1`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: enterprise business-scene tree, effective state and center writes
- Modules: `smart_construction_scene`, `frontend`

## Review findings

Independent review of PR #1364 found three product defects:

- R1-01: cross-center menus were grouped under each scene's `owner_center`
  instead of their published navigation center.
- R1-02: center and scene statistics used stored scene selection instead of
  whether at least one menu was actually effective.
- R1-03: a row-level center switch submitted the full center set, allowing a
  stale page to overwrite a concurrent center change.

PR #1364 had already been merged through the governed flow when this review
arrived. No deployment or persistent database write occurred. Remediation is
therefore carried on a new branch and must not be merged until re-review.

## Required implementation

- Build the configuration tree from published menu placements.
- Preserve one company-scoped scene enablement fact while showing the scene
  under every center where it has published menus.
- Use the existing effective-state decision for catalog rows, center counts,
  write readback and navigation.
- Add targeted mode to the existing center activation intent and retain bulk
  center selection.
- Do not add a parallel directory, storage key or permission mechanism.

## Fact-layer configuration rule

The owner added a highest-priority repository constraint on 2026-12-24:

- Resolve an expressible requirement in the owning fact configuration first.
- Do not add a parallel key, policy, registry, model, handler, intent,
  coordinator or frontend constant for the same fact.
- Treat policy JSON, checksums, baselines and reports as generated projections,
  never as another hand-maintained runtime source.
- Require an explicit owner decision and evidence of a fact-layer gap before
  adding a new authority or mechanism.

For the published Business Scenarios menu, the native window action already
declares `sc_web_surface=enterprise_business_scope`. The existing navigation
projection therefore remains the only route authority. The menu-source
generator now carries that action projection into the generated product menu
policy; the page-boundary guard derives the expected value with the same shared
projection function and fails when the generated policy carries a different
target.

## Validation

- `make verify.frontend.page_contract_boundary.guard`: PASS.
- `make verify.product_center.policy.unit`: 17 tests PASS, including the
  native-action-to-published-menu equality check.
- `make verify.product.menu.release_manifest_v2.guard`: 23 tests PASS and the
  144-page generated manifest matches its policy.
- A negative guard probe replaced the generated target with a parallel value
  and was rejected before any downstream validation.
- `make ci.local.iteration`: PASS with exact affected target selection.
  Receipt:
  `.runtime/frontend-dev-validation/executions/20261224T121935Z-2471202-474123236/receipt.json`.
- Unique installed-fact ORM gate: 1 expected test PASS, receipt
  `.runtime/test-baseline/1798114780660281970/receipt.json`.
- `make verify.frontend.workspace_scenario_lifecycle.unit`: PASS. Receipt:
  `.runtime/agent-runs/ENTERPRISE-SCENARIO-ACTIVATION-R1-20261224/frontend_lifecycle.json`.

## Independent R2 review

The independent review of PR #1365 at `3c8fb332b` identified four remaining
defects:

- Workbench `workbench_direct` exemptions were skipped before catalog placement
  construction, so three published workbench scenes disappeared from the tree
  and counts.
- Catalog, route, center and workspace consumers did not consistently apply
  the same effective-placement decision.
- Sidebar authorization was global by scene key instead of scoped by center.
- Two test fixtures still referenced the retired `tenant_enabled` field or
  restored workbench scenes by their old owner center.

### R2 correction

- One existing `scenario_placement_enabled` decision now owns placement scope
  for catalog, center, navigation, workspace and diagnosis consumers.
- Direct route exemption only affects the existing route-authority boundary;
  it no longer removes a menu from the catalog or bypasses company center/menu
  scope.
- The formal workbench declarations now remain in the published tree and
  contribute to the workbench center while preserving all six
  `sc_scenario_exempt` installation facts.
- Sidebar authorization is indexed by `center_key + scene_key`, so an entry
  authorized in one center cannot suppress the missing-entry state in another.
- Regression fixtures now model formal direct declarations instead of marking
  all bound scenario menus as non-exempt.
- Acceptance assertions use `configured_enabled` and `effective_enabled`, and
  restore scenes by published placement instead of the historical owner
  center.
- `AGENTS.md` now prohibits free-form `local.test.test` module/tag execution by
  Codex; daily validation must use `make ci.local.iteration` or a registered
  `verify.*` target with an explicit assertion-to-selector mapping.

### R2 evidence

- `python3 addons/smart_construction_scene/tests/test_tenant_scene_activation.py`:
  115 tests PASS.
- `make verify.frontend.navigation_shell.unit`: PASS, including the
  `resource.labor` authorization in project center and missing prompt in supply
  chain center case.
- `make verify.frontend.typecheck.strict`: PASS.
- `make verify.daily_dev.acceptance_fixture.unit`: 40 tests PASS.
- `make ci.local.iteration`: PASS for the exact affected plan, 10 required
  targets, receipt
  `.runtime/frontend-dev-validation/executions/20261224T140930Z-2641559-38856883/receipt.json`.
- `make verify.product.fact_closure.orm`: required test 1/1 PASS. Receipt:
  `.runtime/test-baseline/1798121413518874035/receipt.json`.
- The changed `business_scene_enablement.py` is an existing assembled-contract
  input. Per PIT-009, the existing cache version was advanced from `v323` to
  `v324` and its input digest re-pinned; `make
  verify.unified_page_contract.v2.assembler` passes.
- The changed Odoo journey test was syntax-checked but could not reach its
  R2-04 section: D-01's native-handling projection fails earlier on the
  unchanged `NATIVE_HANDLING_BUTTON_REQUIRES_ACTION` path. No rerun through a
  broad test tag is allowed or counted as evidence.

## Independent R3 review

The second independent review at `3400ecdc3` found two remaining product
defects and required an installed-state and browser closure:

- R3-01: the catalog skipped direct-exempt menu details and returned counts
  without the corresponding menu rows; the real activation handler therefore
  returned 404 for eight published business entries.
- R3-02: a normal enabled direct menu was marked `direct_exempt`, and the
  formal navigation filter excludes that marker for non-configuration menus.

### R3 correction

- Catalog menu-label projection includes every published business placement;
  direct exemptions no longer remove menu details.
- `direct_exempt` is emitted only when the selected route exists because the
  scenario switch is disabled and the direct exemption preserves route
  authority. Normally enabled direct entries remain ordinary navigation
  entries.
- The formal catalog and `scenario.activation.set` handler are exercised
  against all 127 installed business menus and all eight direct business
  entries in the isolated Odoo test database.
- The installed-state check verifies native menu labels and that normal direct
  selections do not carry the fallback-only route marker.

### R3 evidence

- Isolated Odoo installed-state method
  `TestScenarioDirectInitialization.test_installed_catalog_delivers_and_toggles_every_direct_business_menu`:
  1/1 PASS, receipt
  `.runtime/test-baseline/1798124563522319887/receipt.json`.
- `python3 addons/smart_construction_scene/tests/test_tenant_scene_activation.py`:
  116 tests PASS, including formal handler activation for all eight direct
  business menus and the normal-navigation eligibility counterexample.
- `make ci.local.iteration`: PASS for the exact affected plan, 6 required
  targets, receipt
  `.runtime/frontend-dev-validation/executions/20261224T152024Z-2759095-688656154/receipt.json`.

## Independent R4 review

The third independent review at `dc410a03e` left two local S2 defects:

- `business_catalog()` still derived placement denominators and the
  "all menus disabled" reason from the optional `menus` projection. Workspace
  consumers omit that projection, producing `1/0` placement labels and a
  different scenario status from the configuration catalog for the same
  company facts.
- The frontend complete-catalog guard accepted a placement whose declared
  released/effective counts disagreed with its returned menu details.

### R4 correction

- The shared catalog state calculation counts configured-enabled menus
  independently of whether menu details are requested.
- Placement denominators use `released_menu_count`; partial-effective and
  all-menus-disabled reasons no longer depend on `len(placement.menus)`.
- Catalogs with and without menu details now return identical scenario and
  placement state, counts and reasons for the same configuration.
- The complete frontend catalog requires
  `released_menu_count === menus.length` and
  `effective_menu_count === effective menu details`; the workspace contract
  remains free to omit menu details.
- The changed `business_scene_enablement.py` is an existing assembled-contract
  input, so the cache version advances from `v325` to `v326` and its digest is
  re-pinned.

### R4 evidence

- `make verify.frontend.workspace_scenario_lifecycle.unit`: PASS; backend
  scenario activation 117 tests pass, and the actual frontend catalog consumer
  rejects missing menu details and inconsistent effective counts.
- `make ci.local.iteration`: PASS for the affected plan, including strict
  typecheck, contract assembly guard and the unique product-fact ORM closure.
