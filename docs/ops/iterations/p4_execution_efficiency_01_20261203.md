# P4 execution efficiency

## Objective

Reduce avoidable CI and local delivery latency without reducing backend test
coverage or accepting stale evidence.

## Scope

- Backend shard planning uses measured module durations as its baseline and
  prefers authenticated historical durations when available.
- `pr.push` reuses a verified iteration receipt only when the current clean
  runtime tree, changed paths, targets and target logs all match.
- Governed worktree creation passes the primary worktree ENV_FILE by absolute
  path when the linked worktree has no local environment file.

## Exclusions

Product behavior, contracts, permissions, test assertions, performance budgets,
database contents, deployment and user acceptance.

## Validation

- Backend planner: 69 tests passed.
- A full product plan now reports reviewed observed module seconds:
  `smart_construction_core=625`, `smart_core=260`, dependency-affinity group
  `=173`, remaining modules `=50`; module coverage is unchanged.
- Frontend incremental planner: 338 tests passed through
  `verify.frontend.dev.incremental.unit`.
- Push preflight: 9 tests passed; clean-HEAD receipt reuse precedes the normal
  iteration fallback.
- Worktree preparation: 9 tests passed; the primary absolute `ENV_FILE` is
  passed into linked-worktree preparation.
- `make ci.local.iteration`: 11 affected targets passed and produced receipt
  `.runtime/frontend-dev-validation/executions/20261203T085607Z-3201793-964487370/receipt.json`.

The heavy `smart_construction_core` module remains the critical path because it
is an indivisible module test unit. This batch removes false equal-weight
estimates and prevents other modules from being hidden behind the heavy unit;
it does not delete tests or claim that the module's own 625-second execution can
disappear.
