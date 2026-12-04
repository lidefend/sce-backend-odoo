# Daily Tenant Customer Bootstrap Cache Signal 01

## Batch identity

- Goal: `DAILY-TENANT-CUSTOMER-BOOTSTRAP-CACHE-SIGNAL-01-20261205`
- Branch: `fix/tenant-customer-bootstrap-cache-signal-20261205`
- Baseline: `c8dc020bfe85d95eccb67903da417f2bf1fb2355`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: signed customer bootstrap cross-process cache lifecycle
- Module: `daily_runtime_ops`
- Pitfall: `PIT-105`

## Defect

The signed practice apply and readback passed, and ordinary password login
returned HTTP 200. The first `system.init` then returned HTTP 403 with
`Access to unauthorized or invalid companies`.

The database and token both contained `company_id=10` and
`allowed_company_ids=[10]`. A governed Odoo worker restart made the same
`system.init` pass. The shell process had committed the identity write without
calling `registry.signal_changes()`, leaving long-running workers with stale
caches.

## Required behavior

- Commit the apply transaction.
- Immediately signal Odoo's cross-process cache invalidation.
- Keep `system.init` usable without an operator restart.
- Reject removal of the commit-to-signal sequence in regression.

## State boundaries

- Batch: local validation passed; clean exact-head and remote integration pending
- Mainline: not integrated
- Practice runtime: apply/readback/login accepted; five protected models remain empty
- User acceptance: accepted after one governed cache-clearing restart

## Local evidence

- `make verify.daily.runtime.tenant.customer_bootstrap.unit`: 10 tests passed.
- `make ci.local.iteration`: affected ledger, pitfall, resume and bootstrap
  targets passed with 18, 7, 7, 70 and 10 non-zero assertions.
- Iteration receipt:
  `.runtime/frontend-dev-validation/executions/20261204T214007Z-3251896-533057029/receipt.json`.
- Run-scoped unit receipt:
  `.runtime/agent-runs/DAILY-TENANT-CUSTOMER-BOOTSTRAP-CACHE-SIGNAL-01-20261205/tenant_customer_bootstrap.json`.

## Rollback

Revert the explicit registry signal. The committed tenant state remains valid,
but long-running Odoo workers can retain stale identity caches until restarted.
