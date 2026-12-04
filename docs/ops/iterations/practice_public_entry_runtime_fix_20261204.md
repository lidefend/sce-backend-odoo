# Practice Public Entry Runtime Fix

## Batch identity

- Goal: `PRACTICE-PUBLIC-ENTRY-RUNTIME-FIX-20261204`
- Branch: `fix/practice-public-entry-runtime-fix-20261204`
- Baseline: `ae1fbc42497cfc2e467c550c4f47566ec19d3eaa`
- Formal Product Layer: P4 operations delivery tool
- Layer Target: direct execution boundary of the generated namespace route entry
- Module: `daily_runtime_ops`
- Reason: the first real deployment plan failed before reading platform facts
- Why not elsewhere: module discovery belongs to the executable, not route data or Nginx
- Blast radius: one sys.path boundary and one direct-execution regression

## Failure

The merged Make entry invokes:

```text
python3 scripts/ops/daily_runtime_namespace_route_entry.py ...
```

Python sets `sys.path[0]` to `scripts/ops`, so imports such as `scripts.ops` fail
unless the repository root is explicitly inserted first. Unit tests imported the
module through the package path and therefore did not exercise the real command.

## Required behavior

- Direct execution adds the repository root before importing repository modules.
- Both script execution and package/module imports continue to work.
- The regression invokes the real script file with `--help` and no PYTHONPATH.

## State boundaries

- Batch: direct-execution regression passed
- Mainline: not integrated
- Deployment: latest main remains at its pre-fix release state
- User acceptance: not started

## Results

- `verify.daily.runtime.namespace.route_entry.unit`: PASS, 8 tests.
- The non-zero regression launches the real script with
  `python3 scripts/ops/daily_runtime_namespace_route_entry.py --help` and an
  environment without `PYTHONPATH`.
- PIT-101 records the module-import-versus-script-execution boundary.
