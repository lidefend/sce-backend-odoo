# Daily Identity Declarations Upgrade 01

## Identity

- Branch: `fix/daily-identity-declarations-upgrade-20261210`
- Baseline: `72a0f99306f496297974ebb26d8e9d70d7cc4e3f`
- Formal product layer: P1/P4

## Observed Failure

Daily runtime deployment from `399481f33883cc66363237b574008b7686515970`
to `72a0f99306f496297974ebb26d8e9d70d7cc4e3f` completed code sync, product
version preparation, frontend build and duty refresh. The `duty-upgrade` phase
then failed for `sc_demo` and `sc_tenant_practice_dev` with:

`PRODUCT_DEFAULT_ROLE_CAPABILITY_CLOSURE_MISMATCH:missing=:undeclared=<41 capabilities>`

## Root Cause

Existing databases carry `smart_construction_core.identity_declarations.v1`.
The installation-only `initialize_identity_declarations` entry therefore skips
rewriting `sc.product.policy.role_catalog` and `role_surface`. The database role
catalog retained empty `business_capabilities` for every default role while the
new native group closure already exposed all 41 selectable capability groups.
The strict default-role import correctly rejected that second fact.

## Required Result

- Refresh standard and preview identity declarations before default-role import.
- Keep the existing group/catalog exact-match validation unchanged.
- Do not hand-edit tenant policy rows outside the module migration.
- Resume the real daily upgrade after the exact mainline repair is merged.

## Local Evidence

- `TestScenarioDirectInitialization`: PASS, 22 tests.
- The new test first reproduces the closure mismatch with stale declarations,
  then runs the migration and proves default-role import and native capability
  closure agree again.
- `ci.local.iteration`: PASS, 27 affected targets.
- `verify.frontend.dev.incremental.unit`: PASS, 378 tests.

Remote product, demo and acceptance lanes plus the real daily upgrade remain
required on the committed exact HEAD.
