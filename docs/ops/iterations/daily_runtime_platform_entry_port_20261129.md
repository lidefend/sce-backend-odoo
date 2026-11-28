# Daily Runtime Platform Entry Port

## Identity and boundary

- Base: `3a64c2d4df07e84ba182438c327bbdb01a3a8ab7`
- Branch: `fix/daily-runtime-platform-entry-port-20261129`
- Formal Product Layer: P4
- Layer Target: daily runtime release orchestration
- Module: ops delivery tooling
- Standard vs user-specific: platform generic operations

The daily release plan used the public serving entry's port for every duty. As
a result, platform-control source revision readback targeted
`18081/platform-admin`, which is the demo listener, instead of the declared
platform-control listener at `18082`.

## Responsibility declaration

| Item | Decision |
| --- | --- |
| Why here | The incorrect mapping exists only in the P4 release orchestrator. |
| Why not elsewhere | Deployment ports do not belong in Odoo platform or tenant product code, and business data must not compensate for a tool defect. |
| Blast radius | Source revision readback URLs derived by the daily release plan. |
| Exclusions | Frontend behavior, Odoo modules, permissions, business data and persistent runtime writes. |

## Required gates

| Gate | State | Entry |
| --- | --- | --- |
| Exact identity | required | Git preflight |
| Focused non-zero unit | required | `verify.daily.runtime.release_orchestration.unit` |
| Incremental local iteration | required | `make ci.local.iteration` |
| Read-only exact plan | required | `daily.runtime.main.release` with `DAILY_RUNTIME_RELEASE_PLAN=1` |
| Exact-head PR CI | required | protected PR required checks |

## Contract

The orchestration tool reads each duty's `routing.nginx_host_port` from
`config/ops/daily_runtime_database_duties.v1.json`. The demo readback remains
`http://127.0.0.1:18081/t/demo`; platform-control readback becomes
`http://127.0.0.1:18082/platform-admin`.

## Evidence

- `verify.daily.runtime.release_orchestration.unit`: PASS, 57 tests.
- `make ci.local.iteration`: PASS on the dirty stage identity
  `3a64c2d4df07e84ba182438c327bbdb01a3a8ab7`; two affected targets executed,
  75 tests passed. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T210414Z-3382350-972949706/receipt.json`.
- Read-only `daily.runtime.main.release` plan: PASS and reported
  `http://127.0.0.1:18081/t/demo` for demo and
  `http://127.0.0.1:18082/platform-admin` for platform control.
The persistent runtime was not mutated by this batch. Deployment resumes only
after this exact fix is merged to main.
