# Platform Capability Explorer import scope repair

## Identity

- Baseline: `d767c0b05eea76ffd973f2a55ae9a8a253e6a8ce`
- Formal Product Layer: P0 platform kernel product
- Module: `smart_core`

## Observed failure

The full backend product suite and the governed isolated `admin_close_01` ORM
sample reproduced:

```text
'not_verified' != 'qualified'
```

The explorer reported that every extension provider failed with:

```text
local variable 'importlib' referenced before assignment
```

The same baseline `d767c0b05eea` reproduces the failure, so this is pre-existing
mainline debt rather than a regression from the Contract V2 row-entry change.

## Root cause

`_merge_extension_contributions()` contains a fallback-only local
`import importlib.util`. Python therefore treats `importlib` as local for the
whole function. In the normal Odoo package import path the fallback is not
executed, and the later `importlib.import_module()` raises before extension
contributions, including product qualification facts, can be merged.

## Repair

Import `importlib.util` at module scope and remove the function-local binding.
Add a regression test that executes the extension merge through the normal
package import shape and verifies provider facts survive.

## Verification

- `verify.platform.capability_explorer.unit`: PASS, 28 focused tests plus all
  owning runtime-probe and contribution tests.
- `verify.admin_close_01.backend.unit`: PASS, 106 tests.
- `make ci.local.iteration`: PASS, governance plus Platform Capability Explorer
  owner checks.
- Baseline reproduction: the same `admin_close_01` ORM assertion fails at
  `d767c0b05eea`, proving this is pre-existing mainline debt rather than a
  regression from the Contract V2 row-entry branch.
- The secondary worktree's `local.test.test` entry is `not_run` because its
  inherited shared local-test env file is rejected by the runner before tests
  execute (`environment_defect`). Exact-head remote CI remains required and
  will run the full affected product suite.

## Rollback

Revert the module-scope import correction and the normal-package regression
test. No database, configuration or persistent data is changed.
