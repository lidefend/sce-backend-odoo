# Company Scene Delivery Authority 2026-12-12

## Scope

- Formal Product Layer: P0 platform delivery plus P1 construction product projection.
- Layer Target: effective scene delivery and personal capability taxonomy.
- Affected Modules: `smart_core`, `smart_construction_scene`, `smart_construction_core`.
- Baseline: main `296f9ad508322a8cb978207661725ebbae4fa2fc`.

## Findings

- P1 scene authority filtering used the published scene definition's `active`
  flag instead of the current company's `business.v1:*` enablement decision.
- P0 scenario navigation kept the original navigation when scenario projection
  failed and treated a legal empty scenario result as a reason to fall back.
- Personal capability groups used `项目管理/财务管理/成本管理` while the
  locked product centers and user menu use `项目中心/财务中心/成本中心`.

## Required Result

Navigation, handling routes and legacy-link admission consume one current-company
enabled-scene set. Disabled scenes cannot leak authorized entries. A scene
projection failure is explicit; an enabled-scene result with no business centers
may remain empty except for authorized configuration entries. Personal capability
reuse the finalized scenario navigation for center, scenario, label, order and handling target.

## Verification

- Takeover branch `fix/company-scene-delivery-takeover-20261212` starts at
  main `296f9ad508322a8cb978207661725ebbae4fa2fc`. Prior changes were copied
  from the original pending worktree.
- The release's active scenes are the defaults for companies without explicit
  choices. The startup authority, enterprise configuration catalog and workspace
  projection share the company decision resolver. Explicit stops override those
  defaults. The Web consumer already refreshes startup after a verified write.
- Passed `verify.navigation_contract_compiler.unit` (13 tests) and
  `verify.industry_product_configuration.capability` (24 tests and its guard).
  Source log `.runtime/company-scene-verification/targeted.log`.
- Passed `verify.frontend.workspace_scenario_lifecycle.unit`, including 108
  scenario activation tests, 11 workspace lifecycle checks and 15 scenario
  management checks. Source log
  `.runtime/company-scene-verification/frontend-final.log`.
- Nine retired Docker test networks were released to restore the isolated
  local test profile. The company route suite passed 18 tests, the capability
  authorization suite passed 23 tests, and the installed product fact closure
  passed its single selected test. Source logs are under
  `.runtime/company-scene-verification/`: `company-capabilities-revocation-orm.log`,
  `recovered-verify.business_capability.authorization.orm.log` and
  `recovered-verify.product.fact_closure.orm.log`.
- The current-company integration case runs the actual startup and personal
  capability handlers for the same actor in companies A, B and A again. It
  checks that the project menu and its handling target agree, then revokes the
  scene and verifies the previously eligible route is denied.

## My Capabilities follow-up

- The personal capability contract now reads the compiled navigation used by
  startup and keeps only the entries still present in its final menu. It preserves
  center order and uses each entry's declared handling target. Opening a card uses
  the Web route builder already used by navigation.
- The product catalog and workspace lifecycle targets passed. The current deployed
  demo was sampled read-only to confirm the source shape: 141 visible entries in
  11 centers, all with scene or administrative handling targets. This sample
  identifies the source contract and does not validate the candidate deployment.
- A loopback browser harness mounted the actual My Capabilities view and
  router with controlled responses. It verified A → B → A entry refresh and
  the click into the declared handling route. Source log
  `.runtime/company-scene-verification/my-capabilities-component.log`.
  The existing product capability browser target contains the live click
  assertion. Paired candidate browser and deployment acceptance remain pending.

## Center, scenario and menu hierarchy

- Enterprise configuration exposes one expandable hierarchy. The catalog v5 and
  center receipt v2 distinguish configured choices from effective delivery.
  Center changes preserve descendant scene and menu preferences. A menu choice
  is scoped to one published scene placement.
- Effective route authority applies the company center, scene and menu choices
  before compiling startup navigation and My Capabilities. A shared entry
  remains reachable through another enabled placement. Authorized enterprise
  configuration routes remain available for recovery.
- The browser component harness verifies expanding the hierarchy, submitting
  the exact scene/menu identity and maintaining expansion after refresh
  (`.runtime/company-scene-verification/hierarchy-component-final.log`).
- The assembler guard pins cache version v268 to the scenario selection and
  navigation compiler inputs. Paired candidate browser acceptance and exact
  PR integration are separate from local verification.

The hierarchy contract reuses the current product publication and company
configuration storage. Catalog v5 carries `business_centers[].scene_keys`,
`business_scenarios[].center_key` and `business_scenarios[].menus` with display
names, server-owned status labels and declared actions. Center receipt v2 reports
the final enabled scene keys. The Web consumer uses those facts to render
and validate the hierarchy and owns the disclosure interaction.

Final local hierarchy evidence is under `.runtime/company-scene-verification/`.
`hierarchy-contract-orm.log` records 21 company routing and initialization tests.
`hierarchy-product-facts-orm.log` records the selected installed product fact
test in the same scene-enabled template. `hierarchy-contract-final-unit.log`
records the assembler, 109 activation tests, and 32 capability consumer cases.
The final type check, static build and component browser checks also passed.

Independent review identified admission, exemption and readiness mismatches.
The Scene handler checks the resolved menu/action in the effective company before
contract assembly or cache reads. Management uses the canonical runtime menu
index and excludes protected direct entries from menu controls. Readiness counts
effective business scenario placements. The ORM regression reads the actual
legacy Scene contract before and after a company menu stop. The affected ORM
suite passed 21 tests and the workspace and assembler checks passed.
