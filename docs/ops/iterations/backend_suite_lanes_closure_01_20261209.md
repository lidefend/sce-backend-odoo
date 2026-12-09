# Backend Suite Lanes Closure 01

## Identity

- Branch: `fix/backend-suite-lanes-closure-20261209`
- Baseline: `7cc41042587943270c8cef79a31ab9da4bef3efc`
- Formal Product Layer: P1/P4

## Observed Failures

The exact-main dedicated backend suites were dispatched together:

- product: `backend_test_suite (product)` run `48332149307`
- demo: `auxiliary_backend_suite` run `48332149202`
- acceptance: same auxiliary run

Demo passed. Product shard 2 reported 15 failures in three existing
`smart_construction_core` test classes because their Contract V2 calls omitted
the already-required native-delegate `scene_key`. Scene admission correctly
returned `SCENE_ADMISSION_REQUIRED`.

Acceptance reported one setUpClass error in
`TestSystemInitSceneReadyResponseCapture`: the capture test ran during module
loading and tried to initialize the acceptance fixture before the module reached
the post-install phase. Its coverage step failed as a consequence because the
module produced no valid execution receipt.

## Required Result

- Supply the exact native-delegate Scene key from each product test action.
- Mark the acceptance capture class `post_install`, `-at_install`.
- Do not weaken Scene admission or fixture state checks.
- Rerun all three dedicated lanes on the exact candidate.

## Current State

Implementation is complete for the local affected surface.

Additional authorization defects were exposed while preparing the disposable
test template:

- `executive`, `pm` and `finance` declared `accounting.view` without a matching
  native capability closure.
- Finance read needed native model ACLs, but must not inherit the accounting
  handling group or expand the native accounting parent-menu authority.
- `Chart of Accounts` is guarded by an accounting-manager parent chain; the
  product now exposes its own accounting-read menu carrier under the accounting
  center.
- `ProjectEntryContextService` still evaluated user operation strategies after
  project resolution had failed with `AccessError`; unavailable responses now
  use static fallback options and perform no post-error business read.
- Payment request submission now consumes its stored settlement-compliance
  snapshot instead of recomputing the settlement through purchase-order reads
  that the finance operator is not authorized to perform.
- The incremental selector now maps the project context service to the owning
  module baseline and the accounting menu wrapper to the navigation publication
  consumer target.
- The exact backend planner now registers the accounting permission test as an
  independent audit for native ACL, capability-group and accounting-menu
  configuration inputs; its planner unit expectation is updated with the same
  execution boundary.
- The accounting-chart product entry now uses a product-owned action with the
  same accounting-read group as its menu, and all product/scenario navigation
  sources reference that wrapper identity.
- The incremental selector test now mirrors the already-effective projection
  for `authoritative_navigation.json`: navigation policy, navigation shell,
  release tools, role-surface exposure and capability-group authority.

## Local Evidence

- `verify.changed_tests.orm`: PASS, 165 tests across
  `smart_construction_acceptance_fixture` and `smart_construction_core`.
- `TestSystemPermissionAccounting`: PASS, 21 tests.
- `TestProjectAuthorizationFoundation` + `TestTaxFilingNativeLowcode`: PASS,
  38 tests.
- `verify.system.init.scene_ready.runtime_replay`: PASS, ORM capture 1 test and
  response replay `roles=3`.
- Product role/runtime-carrier static alignment: PASS, 11 tests.
- `verify.frontend.dev.incremental.unit`: PASS, 378 tests.
- `ci.local.iteration`: PASS, 51 affected targets across frontend, backend,
  contract and governance layers.

The local evidence is bound to the current dirty source fingerprint. Remote
product, demo and acceptance lanes remain required on the committed exact HEAD.
