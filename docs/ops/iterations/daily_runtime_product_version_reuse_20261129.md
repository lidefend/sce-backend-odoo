# Daily Runtime Product Version Reuse

## Failure

After a successful refresh, both duty environments carry the selected RC but
do not need to carry the secondary deployment SHA. The allocator treated the
absence of that marker as a partial write and rewrote identical duty files on a
same-SHA retry.

## Fix

The build environment remains the deployment-SHA carrier. A target is reused
when all three environments already publish the same selected RC. If any
environment differs or lacks the RC, the allocator still repairs all duties.

## Verification

- `verify.daily.runtime.product_version.unit`: PASS, 7 tests.
- `make ci.local.iteration`: PASS. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T224938Z-112646-932664843/receipt.json`.

The persistent retry readback remains pending until this exact fix is merged;
the already deployed runtime stays on `RC 21`.
