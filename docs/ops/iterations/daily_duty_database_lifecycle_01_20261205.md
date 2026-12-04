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

- Batch: targeted and host readback validation passed; freeze and independent review pending
- Mainline: not integrated
- Deployment: not changed by local validation
- User acceptance: not started

## Follow-up shell fix

The first post-merge apply invocation stopped in the Make recipe because the
inline reason regex contained an unquoted semicolon. The Python transport did
not start and no database operation was attempted.

The fix stores the regex in a single-quoted shell variable before `[[ =~ ]]`,
matching the existing duty registration entry. A regression extracts the real
recipe, substitutes a reason containing `;`, and executes it through Bash.

The fix candidate passed 13 lifecycle tests and the five-target affected local
increment. The prior failed apply made no database operation; retry remains
pending a new exact clean HEAD and merge.

The target database may live in a different cluster from the platform control
database. The transport now supplies a separate target maintenance identity,
derived from the target duty's rendered environment and declared cluster system
identifier. Control writes and audit reconciliation continue to use the control
maintenance identity; target presence and admission use the target identity.

The two clusters are on separate Docker networks. Apply now uses a disposable
Odoo shell container attached to both declared networks, with the exact control
image, mounts and rendered environment. Maintenance configs address unique DB
container names rather than the ambiguous service alias `db`; the helper is
removed on exit.

The first retry caught a parameter-name error in the new connection selector:
the config file path was passed where the environment variable name was
required. The implementation now selects the target environment variable name;
the resolved path stays inside the container environment.

## Cluster identity follow-up

After the shell fix was merged, the next attempt reached the Python transport but
stopped because `duty_identity.resolve()` intentionally returns a normalized
runtime identity without `cluster.system_identifier`. The complete control duty
row carries that fact. The transport now reads it from the full row while the
normalized identity continues to supply database, container and compose checks.
No database operation was attempted by the failed invocation.

## Evidence

- `verify.daily.duty.database_lifecycle`: 12 tests.
- `make ci.local.iteration`: 10 required targets passed, 699 test observations.
- Receipt:
  `.runtime/frontend-dev-validation/executions/20261204T164253Z-1078335-682827285/receipt.json`
- Exact clean HEAD `aae713df13a752c2f5fd892a6a45cfa41e4897c0`
  installed the immutable tool on `sc-root`; the read-only lifecycle
  transport returned `PASS` with two identical reads, `writes=0`, and practice
  registration state `declared`, operation 17.
- Evidence on the deployment host:
  `/tmp/practice-lifecycle-readback.json`.
