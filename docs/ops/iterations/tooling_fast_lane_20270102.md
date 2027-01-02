# Tooling local fast lane

Run-level `validation_baseline` is a minimum product-logic coverage set, not a
tax on every local continuation. It applies when the changed paths can affect
product, contract, frontend, or validation-selection behavior.

Pure agent bookkeeping, narrative documentation, and local test execution
tooling retain their owner checks without inheriting the full owned-logic
backend and frontend matrix. Unclassified, invalid, or mixed product/tooling
changes remain fail-closed and keep the baseline.

## Verification

- `make verify.frontend.dev.incremental.unit`: 407 tests passed.
- `make verify.ci.precise_selection.unit`: 269 tests passed.
- A representative `.agent` + iteration record + local template tooling &
  tests path set reported `validation_baseline_applies=false`, selected five
  owner targets, and classified them as `governance` only.
