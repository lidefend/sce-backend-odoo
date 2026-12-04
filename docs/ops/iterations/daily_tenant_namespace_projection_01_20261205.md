# Daily Tenant Namespace Projection 01

## Batch identity

- Goal: `DAILY-TENANT-NAMESPACE-PROJECTION-01-20261205`
- Branch: `fix/tenant-namespace-projection-20261205`
- Baseline: `aa4cb5747c51d55698a88a5c402e00b7bd20f010`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: active customer namespace projection into the declared tenant database
- Module: `daily_runtime_ops`
- Standard vs User-Specific: platform delivery transport consuming exact platform and duty facts
- Why Here: namespace truth already lives in the platform control registry and the tenant needs an exact local projection carrier
- Why Not Elsewhere: frontend routing and business modules must not write or infer namespace records, and operators must not use ad hoc Odoo shell or SQL
- Blast Radius: one transport, its focused tests, one Make entry, affected-check routing and this batch record

## Required behavior

The transport reads one fresh platform namespace projection, selects exactly one
active namespace for the declared customer duty, verifies its alias, audience,
tenant key and immutable namespace identity, then runs a program in that duty's
own Odoo container.

`apply` creates or reuses that exact local namespace and primary path alias,
declares `customer_production`, and writes `sc.tenant.bound_tenant_key`.
Replaying the same facts changes nothing. A conflicting local namespace,
database binding or alias fails before commit. `readback` performs no write.

## Exclusions

- No business company, business row or first human administrator is created.
- No Demo or platform-control namespace record is changed.
- No frontend, contract, permission or industry product semantics are changed.

## Pre-iteration gate table

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| Exact base/head identity | required | Git preflight + run record | Bind the P4 transport to main `aa4cb574` |
| Owning tool tests | required | `verify.daily.runtime.namespace.projection.unit` | Prove selection, target binding and fail-closed receipt behavior |
| Namespace producer/consumer | required | route-entry unit and production route manifest | The new transport consumes their validated projection contract |
| Affected planner | required | frontend incremental unit | A change to the tool must select the owning projection and route checks |
| Verification-lane debt register | required | `audit.verification.lane_coverage.check` | Register the explicit runtime entry and re-freeze its reviewed identity |
| Runtime write readback | deferred to explicit deployment | `daily.runtime.namespace.projection` | Source validation must pass before the exact practice duty is written |
| Remote required gates | required | exact-head PR checks | Remote integration remains mandatory |
| Scheduled release | excluded | scheduled mainline CI | A bounded P4 transport change does not change the scheduled-release obligation |

## State boundaries

- Batch: clean exact-head local validation passed; remote integration pending
- Mainline: not integrated
- Deployment: no write performed by source validation
- User acceptance: not started

## Local evidence

- `verify.daily.runtime.namespace.projection.unit`: 10 tests passed.
- `verify.daily.runtime.namespace.route_entry.unit`: 9 tests passed.
- `verify.production.route_manifest`: 24 tests passed.
- `verify.frontend.dev.incremental.unit`: 359 tests passed.
- `verify.verification.lane.coverage`: 77 tests passed.
- `make ci.local.iteration`: 13 required targets and 612 observed tests passed
  on clean HEAD `21da9189a20c4c196e54de7966dd9be11ffd6e7a`.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T182302Z-1817062-355190582/receipt.json`.

## Rollback

Remove the transport and do not replay an unapproved namespace projection. A
projected local namespace is additive and does not remove business data; any
later correction must use a governed projection or retirement entry.
