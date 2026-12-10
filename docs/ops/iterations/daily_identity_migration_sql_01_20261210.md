# Daily Identity Migration SQL 01

## Identity

- Branch: `fix/daily-identity-migration-sql-20261210`
- Baseline: `180aba4140aaf2e25790c943eae2aef3cadafdda`
- Formal product layer: P1

## Observed Failure

The merged 17.0.0.191 pre-migration called a model method introduced by the
same module version. Odoo executes `pre-migrate` against the previous registry,
so `sc.product.policy` did not yet expose that method. Demo and practice
upgrades failed before module data loading.

## Required Result

- Pre-migration reads the shipped product contract directly.
- It updates only `role_catalog` and `role_surface` JSONB columns.
- It does not depend on new model code or perform demo business-data migration.
- The actual daily upgrade completes after the fix reaches main.

## Local Evidence

- `TestScenarioDirectInitialization`: PASS, 22 tests.
- The migration test flushes the stale ORM value, executes the real pre-migrate
  entry, invalidates the direct-SQL write, and proves default-role import
  succeeds against the native capability closure.
- `ci.local.iteration`: PASS, 25 affected targets.
- `verify.frontend.dev.incremental.unit`: PASS, 378 tests.

Remote backend suites and the real daily upgrade remain required.
