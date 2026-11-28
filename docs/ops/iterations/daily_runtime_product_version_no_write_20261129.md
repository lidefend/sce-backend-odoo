# Daily Runtime Product Version No-Write Reuse

## Failure

The allocator classified a same-SHA retry as reuse, but still entered the write
loop to add the secondary deployment SHA to duty environments. That produced a
correct RC with unnecessary backups and file writes.

## Fix

The reuse branch now performs no backup or environment write. Readback requires
the selected RC everywhere and requires the deployment SHA only in the build
environment that owns it. Allocate and repair paths continue to verify exact
SHA and RC values in every target.

## Verification

- `verify.daily.runtime.product_version.unit`: PASS, 7 tests.
- `make ci.local.iteration`: PASS. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T230302Z-224304-490016230/receipt.json`.

The persistent zero-write readback remains pending until this exact fix is
merged. The active runtime remains on `RC 22`.
