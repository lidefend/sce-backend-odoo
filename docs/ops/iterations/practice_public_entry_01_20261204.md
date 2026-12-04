# Practice Public Entry 01

## Batch identity

- Goal: `PRACTICE-PUBLIC-ENTRY-01-20261204`
- Branch: `feature/practice-public-entry-20261204`
- Baseline: `ec88c82ade446df0d9412e3f01dc3d3417406be5`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: daily runtime namespace route entry and Nginx map consumption
- Module: `daily_runtime_ops`
- Reason: namespace projection, upstream binding and route render are deployment facts
- Why not elsewhere: tenant routing must not be hard-coded in frontend or business modules
- Blast radius: generated runtime entry, generated route maps, duty stack mounts and Nginx include; no tenant business data

## Required behavior

Active platform namespace projections are joined with the exact duty upstreams
from the daily runtime declaration. The serving duty receives a generated map
for all active namespaces. Each non-serving duty receives a map containing only
its own tenant alias and forwards to its own `odoo:8069`. A public tenant prefix
is preserved by the serving entry and stripped once by the tenant's private
Nginx before Odoo receives the native path.

The generated route entry is not a tracked customer identity. It is written to
the ignored runtime evidence area from the platform projection and the managed
duty instances after exact identity checks.

## Exclusions

- No tenant business rows, first administrator, company registration or namespace projection in the tenant database.
- No production gateway deployment.
- No module install, upgrade or seed.
- No public release before exact-head integration.

## State boundaries

- Batch: local targeted validation passed; remote integration pending
- Mainline: not integrated
- Deployment: the isolated empty `practice` tenant exists only on the daily deployment host; public route and tenant namespace are not changed yet
- User acceptance: not started

## Verification responsibility

| Gate | State | Target | Reason |
| --- | --- | --- | --- |
| Exact identity | required | Git preflight + `make agent.run.resume` | Bind branch, baseline and owned scope |
| Route-entry behavior | passed, 7 tests | `make verify.daily.runtime.namespace.route_entry.unit` | Validate projection, binding, lifecycle and map failures |
| Platform namespace control | passed, 6 tests | `make verify.platform.namespace.register.unit` | Legacy tenant-key bind fails closed and never rewrites an existing key |
| Duty route consumption | passed, 176 tests | `make verify.daily.runtime.database.duty` | Validate one mount and one map per duty, no static customer identity |
| Release route consumption | passed, 58 tests | `make verify.daily.runtime.deployment_identity.unit` | The generated entry and its active tenant duties drive release refresh/upgrade/verify |
| Route manifest contract | passed, 24 tests | `make verify.production.route_manifest` | Preserve generated-map contract and database-free output |
| Planner and ownership | passed, 358 tests | `make verify.frontend.dev.incremental.unit` | Ensure changed inputs select the owning checks |
| Remote integration | required | exact-head required PR CI | Candidate integration against current base |
| Deployment and user acceptance | excluded | after protected merge | PR integration is not deployment |

## Results

The first complete affected-set iteration passed all 20 required targets. The
final focused iteration after review fixes passed all 12 required targets:

```text
.runtime/frontend-dev-validation/executions/20261204T143855Z-151436-313352343/receipt.json
```

The generated entry builder composes active platform namespace facts with
runtime duty upstreams, renders the public map through the existing production
route manifest code, and gives each private duty a fail-closed local map. It
also validates the route's tenant key against the managed duty declaration.

The production route manifest now accepts the tenant-key format already stored
by the platform registries (`sc-demo-main`, `practice`, and future keys), rather
than requiring a second synthetic `ten_` identity.

The platform namespace control entry now has a dedicated
`bind_tenant_key` operation. It can fill only an empty legacy tenant key after
matching namespace ID, database, duty, audience and primary alias; it cannot
replace an existing key.

Independent review found and this candidate fixes two integration regressions:

1. The daily release previously generated the namespace runtime entry but still
   refreshed the static entry and only `demo/platform_control`. Release
   `duty-refresh`, `duty-upgrade` and `entry-verify` now consume the generated
   entry and its active duty selection.
2. A tenant request crossed two Nginx layers whose cookie rewrites could both
   add `/t/<tenant>/`. The serving entry now owns namespace cookie scoping;
   private platform and tenant faces explicitly preserve `/`.
3. Route-map reporting and forwarded request headers used `daily-<hash>` versus
   `entry-<hash>` for the same entry. Both now use one version function.

## Local empty tenant boundary

The local-only infrastructure delivery is complete on the deployment host:

- control registration: declared for tenant `practice`;
- database: `sc_tenant_practice_dev`, owned by `sc_tenant_practice_dev_app`;
- four services healthy;
- Odoo and tenant Nginx bound only to `127.0.0.1`;
- ten product modules installed;
- demo and acceptance-fixture modules uninstalled;
- project, contract, settlement and payment-request counts are all zero.

This does not make `/t/practice/` usable. The platform namespace still must be
registered and activated, the demo namespace's legacy empty tenant key must be
bound, and the tenant database still needs its namespace projection and first
administrator. Those are explicit deployment/user-delivery steps, not claims of
this source batch.

## Pre-existing validation warning

`complexity_baseline_lock` reports root `Makefile` 276 lines against its frozen
reference 272. The root file is unchanged by this batch and the guard returns
PASS; this warning is not attributed to the route work.
