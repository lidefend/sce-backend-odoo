# P4 CI tooling lane

## Objective

Remove the unnecessary backend product, demo and acceptance closure expansion
from pure P4 CI planning and contract-tool changes without weakening runtime,
database or required-check coverage.

## Ownership

- Formal layer: P4 operations delivery tooling.
- Changed mechanism: CI path ownership and backend closure routing.
- Product, contract, permission, frontend, database and deployment behavior are
  out of scope.

## Intended behavior

- Backend CI planners and their contract tests are control-plane tooling, not
  backend runtime.
- `make/ci.mk` requires backend product/demo/acceptance closure unless the exact
  committed diff is confined to an already proven P4 recipe scope.
- Runtime workflows, test runners, Compose files, mixed changes and unclassified
  input continue to fail closed to the previous broad route.
- All P4 changes retain their registered non-zero CI unit and workflow-contract
  checks, exact-head required CI and protected merge policy.

## Validation

- `verify.ci.path_ownership.unit`: 30 tests passed.
- `verify.backend_iteration_lanes.unit`: 20 tests passed.
- `verify.ci.workflow.contract`: 560 tests passed.
- `make ci.local.iteration`: governance lane passed and reused the four
  unchanged affected target results.
- Exact changed-path classification: `backend=false`, `backend_runtime=false`,
  `backend_tooling=false`, `orm_required=false`.
- `backend_iteration_lanes.required_for_paths`: current P4 change set reports
  `backend_closure_required=false`.
- `make ci.delivery.freeze.prepare`: passed and refreshed generated evidence.

Negative coverage retains the broad route when `p4_make_ci_recipe_only()` cannot
prove the exact recipe scope and when a real backend CI harness path is mixed
into the change set.

## Mainline integration

PR #1115 merged source
`c8dc9d31e59b9bc64bade61b9714ec453e460a2c` as squash commit
`0d62cffb2e7ce145479f8edfdbd891e31ee46b46`. Its exact-head CI confirmed the
intended split: pure P4 checks ran successfully, while product, demo and
acceptance backend closure jobs were skipped. The separate #1114 test-carrier
change still selected the real product backend shards.

## Rollback

Revert the ownership category, closure-routing change and tests. No product data,
database or deployed state requires restoration.
