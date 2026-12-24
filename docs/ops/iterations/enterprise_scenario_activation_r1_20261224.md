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
