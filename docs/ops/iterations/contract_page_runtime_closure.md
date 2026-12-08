# Contract Page Runtime Closure

## Runtime finding

At `6c38c568`, native-delegate navigation reaches the project pages, but two
remaining runtime defects block user operation:

- Project initiation renders `manager_id` without its authoritative relation
  display name even though action context supplies a scalar user id.
- Project ledger collection triggers the legacy `ActionViewShell` session branch
  and raises a frontend initialization error before record opening.

## Batch boundary

- P0 Contract V2 `mainData` relation display projection.
- P0 product-page collection consumer: use `ActionView` directly from the Scene
  contract route.
- Focused backend/frontend tests and guards.
- No ACL, record rule, native action/view, business model or Scene mapping change.

## Validation

- `make verify.unified_page_contract.v2.runtime`: passed, 192 tests.
- `make verify.frontend.contract_runtime.guard`: passed, 844 files scanned.
- `make ci.local.iteration`: passed, 26 affected targets.
- `git diff --check`: passed.

The browser result remains the final proof and must be rerun after deployment.
