# Enterprise Center Lifecycle Closure 01

## Identity

- Baseline: `6e975ffdd94cb1ea2b1d6d4ce3ca1c84e47bb9d7`
- Branch: `fix/enterprise-center-lifecycle-20261130`
- Formal Product Layer: P1 construction industry standard product
- Layer Target: `smart_construction_scene` center/scenario activation and the
  frontend contract consumer

## Reported defects

1. After enabling selected centers in enterprise initialization, reducing the
   selection or applying an empty set cannot close the previously enabled
   business.
2. Advanced individual scenario selection is a flat list and does not preserve
   the declared center hierarchy; users report missing/ungrouped scenarios.

## Root cause

`scenario.activation.centers.set` treats its `center_keys` as an enable-only
list. It writes `true` for the requested centers but never writes `false` for
previously enabled scenarios outside the request. The handler and frontend also
reject an empty selection, so the center lifecycle has no remove operation.

The catalog's scenario rows do not carry owner-center identity or ordering.
The frontend therefore loops all scenarios as one flat list and cannot render
the center hierarchy declared by the product scenario surface.

Owner interaction review exposed a second frontend-state defect: every catalog
load copied `recommended_center_keys` into the checked selection. After an
enterprise disabled all centers and the catalog reloaded, recommended centers
appeared checked again even though their actual status was `not_enabled`.

## Boundaries

- No permission or access-grant change.
- No customer data migration.
- No production deployment.
- Product-configuration scenarios remain outside the business catalog.

## Interaction contract

- Recommendations are presentation badges only and never imply checked or enabled state.
- Initial checked centers are exactly those with `enabled_scene_count > 0`.
- Saving is enabled only when the target center set differs from the current set,
  or a partial center still has scenes to complete.
- Checking a center and saving enables that complete center.
- Unchecking the last enabled center changes the button to "disable all business
  scenarios"; saving sends `center_keys: []`.
- The catalog reread after either operation derives checked state only from the
  authoritative enabled counts.

## Verification plan

- Focused pure contract tests for authoritative center reconciliation.
- Existing `TestEnterpriseInitializationJourney` ORM family.
- Frontend lifecycle tests, strict typecheck, lint and build.
- Local.dev browser journey covering enable one center, replace with another,
  disable all, and expand advanced scenarios by center.

## Results

| Gate | Result | Evidence |
| --- | --- | --- |
| P1 catalog and center contract | PASS, 107 tests | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-LIFECYCLE-CLOSURE-20261130/backend-unit.log` |
| Frontend scenario lifecycle | PASS, 15 center/advanced cases plus affected consumer suites | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-LIFECYCLE-CLOSURE-20261130/frontend-lifecycle.log` |
| Frontend strict typecheck and lint | PASS, warnings only | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-LIFECYCLE-CLOSURE-20261130/frontend-quality.log` |
| Frontend production build | PASS, fingerprint `ad1ce8292004fa6d60e37903bb3cbe587c0c268fe250764e194ba63ade635b35` | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-LIFECYCLE-CLOSURE-20261130/frontend-build-final.log` |
| Frontend scripts, consumer unit and projection guards | PASS | `.runtime/agent-runs/P1-ENTERPRISE-CENTER-LIFECYCLE-CLOSURE-20261130/static-consumer-governance.log` |
| Local ORM journey | not_run, environment_defect | Docker failed to create the isolated test network: `all predefined address pools have been fully subnetted` |
| Local browser journey | not_run, environment_defect | Same host Docker network exhaustion; no local runtime admission was available |
| Exact-head remote ORM/browser integration | required/pending | protected PR CI |

The Docker network failure is environment capacity, not a failing ORM assertion.
The remote exact-head CI remains required and is the owning-module baseline
execution lane.
