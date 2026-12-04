# Daily Duty Database Lifecycle 01

## Batch identity

- Goal: `DAILY-DUTY-DATABASE-LIFECYCLE-01-20261205`
- Branch: `feature/daily-duty-database-lifecycle-20261205`
- Baseline: `59e1e37cce29cfca13f49bd59fde4f76fbfaa9c2`
- Formal Product Layer: P4
- Layer Target: daily runtime duty database lifecycle transport
- Module: `daily_runtime_ops`
- Reason: the reviewed lifecycle entry has no production runtime binding
- Why not elsewhere: the platform lifecycle model remains the only state writer
- Blast radius: one transport, focused tests and its path routing

## Required behavior

- `readback` performs no write and proves the current registration state.
- `apply` accepts one declared lifecycle operation and requires an exact
  confirmation.
- Target database, control database, cluster identity and maintenance
  credentials are resolved from the declared duty and rendered environment.
- The reviewed lifecycle source is embedded and its SHA-256 is recorded.
- The operation runs in the declared platform Odoo container with a temporary
  root-owned maintenance identity mounted read-only.
- Returned execution, request, commit state, registration, audit and database
  readback must all match before evidence is written.
- The two remote runbook targets are registered as `ops_runbook`; the reviewed
  lane baseline grows by those two identities and records the current measured
  zero-reference total. No CI lane writes the persistent database.

## State boundaries

- Batch: implementing
- Mainline: not integrated
- Deployment: not changed by local validation
- User acceptance: not started
