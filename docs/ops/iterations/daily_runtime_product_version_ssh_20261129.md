# Daily Runtime Product Version SSH Quoting

## Failure

The first deployment carrying automatic RC allocation synced the source
successfully, then failed before writing any version state. The SSH client
joined the multiline `python3 -c` program into the shell command without
quoting it, so the remote shell interpreted the program body as shell commands.

## Fix

The remote program is now shell-quoted as one argument, and every positional
argument is quoted separately. The existing version allocation, retry reuse and
partial-write repair behavior remains unchanged.

## Verification

- `verify.daily.runtime.product_version.unit`: PASS, 6 tests.
- `make ci.local.iteration`: PASS on the affected governance path. Receipt:
  `.runtime/frontend-dev-validation/executions/20261128T223007Z-4143514-589970864/receipt.json`.

The failed deployment had already synced source to the published main SHA but
had not written either duty environment or the build environment. Recovery can
resume after this transport fix is merged.
