# Workspace Home Scenario Convergence 01

## Identity

- Baseline: `99a9df0d7897e3b7b68aaa17e4e5733aa9dadb91`
- Branch: `fix/workspace-home-scenario-convergence-20261130`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: product scenario composition and enterprise center management

## Reported defect

The workbench's advanced management list does not expose "角色首页". The page
is currently hidden inside the composite `work.my_queue` scenario together with
my work, todo and notifications. This makes a first-class scene root behave as
an implementation exception instead of following the same scenario model as
other released pages.

## Convergence rule

- Centers remain the only grouping authority.
- Every advanced management row is a declared scenario with one owner center.
- A page that must be independently enabled or disabled may not share its
  scenario with unrelated workbench pages.
- The frontend may not synthesize role-homepage names or grouping.
- Product projection guards must reject future page/scenario exceptions.

## Implementation

- Add a distinct `workspace.home` scenario under `workspace.home.workbench`.
- Move `menu_sc_workspace_home` out of `work.my_queue`.
- Keep my work, todo and notification under `work.my_queue`.
- Assert the product surface and center catalog expose two workbench scenarios.

## Results

| Gate | Result | Evidence |
| --- | --- | --- |
| Scenario composition and projection guard | PASS, 101 tests | `.runtime/agent-runs/P1-WORKSPACE-HOME-SCENARIO-CONVERGENCE-20261130/scenario-composition-final.log` |
| Enterprise center catalog | PASS, 198 tests | `.runtime/agent-runs/P1-WORKSPACE-HOME-SCENARIO-CONVERGENCE-20261130/enterprise-center-catalog-final.log` |
| Scene fact-data boundary | PASS, 1 test | command output in the run ledger |
| Agent ledger consistency | PASS, 18 tests | command output in the run ledger |
| Business-entry universe | PASS, 5 tests; 143 pages and 43 business scenarios | command output in the run ledger |
| Exact-head remote integration | required/pending | protected PR CI |
| Daily browser acceptance | required/pending after deployment | `wutao` on the daily tenant entry |

The new guard asserts that every direct platform page has a declared scenario,
that `menu_sc_workspace_home` belongs only to `workspace.home`, and that the
workbench exposes exactly `workspace.home` and `work.my_queue`.

The source generator now carries `enablement_scope` and `surface_type` into the
runtime scenario projection. This prevents lifecycle-only configuration
scenarios from being mistaken for business activation scenarios.

The full owning-module backend suite also exposed one stale test expectation:
when the active release snapshot is unavailable, the delivery service correctly
fails closed instead of continuing to the role homepage. The test now asserts
that authoritative behavior in both the route-scope and product-policy suites.
