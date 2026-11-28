# Daily Runtime Schema Recovery Order

## Identity and boundary

- Base: `7dc3ba12cfaa5f277d419dd821afeaad5d36d366`
- Branch: `fix/daily-runtime-schema-recovery-order-20261129`
- Formal Product Layer: P4
- Layer Target: daily runtime duty refresh and release orchestration
- Module: ops delivery tooling
- Standard vs user-specific: platform generic operations

While deploying main to the persistent daily runtime, `duty-refresh` recreated
the platform-control application from new source code but waited for its route
health. The new application required
`sc_subscription_plan.multi_company_enabled`, which the subsequent `upgrade`
step had not yet added. The deployment therefore had a circular dependency:
refresh waited for health that only upgrade could establish, while upgrade
could not run after the failed refresh.

The governed release orchestrator already implemented `resume-from`, but the
Make entry did not expose it, so an operator could not recover through the
governed lane after a confirmed partial deployment.

## Responsibility declaration

| Item | Decision |
| --- | --- |
| Why here | The defect is in P4 container sequencing and the P4 recovery entry. |
| Why not elsewhere | Odoo schema checks and route health checks remain strict; no product code or database row is changed to mask the cycle. |
| Blast radius | Refresh startup of the already-serving route and exposure of the existing resume argument. |
| Exclusions | Permission changes, schema/model changes, manual database repair and tenant business data. |

## Required gates

| Gate | State | Entry |
| --- | --- | --- |
| Exact identity | required | Git preflight |
| Daily duty carrier tests | required | `verify.daily.runtime.database.duty` |
| Release orchestration tests | required | `verify.daily.runtime.release_orchestration.unit` |
| Incremental local iteration | required | `make ci.local.iteration` |
| Read-only plan | required | `daily.runtime.main.release` with `DAILY_RUNTIME_RELEASE_PLAN=1` |
| Exact-head PR CI | required | protected PR required checks |

## Change

- Refresh starts the stateless route with `--no-deps` and waits only for the
  route's own health, preserving refresh-before-upgrade.
- Initialization and recreation retain the dependency on application health.
- `DAILY_RUNTIME_RELEASE_RESUME_FROM` now reaches the existing orchestration
  `--resume-from` option through the governed Make entry.

## Evidence

- `verify.daily.runtime.database.duty`: PASS, 267 tests.
- `verify.daily.runtime.release_orchestration.unit`: PASS, 57 tests.
- `make ci.local.iteration`: PASS, 10 affected governance targets. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T212202Z-3532062-958466481/receipt.json`.
- Read-only `make -n daily.runtime.main.release` with
  `DAILY_RUNTIME_RELEASE_RESUME_FROM=duty-refresh` includes the exact
  `--resume-from "duty-refresh"` argument.

The persistent runtime remains at the partially refreshed state recorded above
until this fix merges.
