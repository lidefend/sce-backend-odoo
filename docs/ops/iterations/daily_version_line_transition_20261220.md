# Daily Runtime Version-Line Transition

## Scope

- Layer: P4 daily runtime deployment tooling.
- Baseline main: `563ddfe0c0ef223de2c72d52eb505de7e4d87b7c`.
- Affected path: daily product-version allocation and its focused tests.

## Failure

The governed daily main deployment of the tracked release line completed bundle sync from
`b2fb32626db529860b67bae753c35b94f3ee51ee` to
`563ddfe0c0ef223de2c72d52eb505de7e4d87b7c`, then stopped at
`version-prepare` with `DAILY_PRODUCT_VERSION_BASE_DRIFT`.

Existing daily duty environment files still carried the prior
`1.0.0-rc.20` version line while `VERSION` had moved to the next formal release
line. The
allocator treated every cross-line transition as drift, including a valid
forward transition.

## Remediation

- Permit transitions from an older product-version line to a higher tracked
  line.
- Allocate the first daily RC after the tracked target RC and ignore old-line
  RC numbers when choosing the new number.
- Preserve same-line reuse, partial-write repair, target ambiguity rejection,
  and regression rejection.
- Continue to reject attempts to move to a lower core line.

No product source, contract, business data or server environment file is
edited directly by this code batch.

## Verification

- Required focused unit: `make verify.daily.runtime.product_version.unit`.
- Product release version duplicate guard: `make verify.product.release.version`
  passed; test fixtures use synthetic version lines rather than repeating the
  tracked product version.
- Governed runtime proof: merge the exact main follow-up, then rerun
  `daily.runtime.main.release` from the currently synced `563ddfe0c…` daily
  runtime to the new main, allowing the normal version allocation, frontend
  build, duty refresh/upgrade, source alignment, published-face convergence,
  entry verification and build-identity readback to complete. Candidate mode is
  not a substitute because its base entry omits the already-projected
  `customer_tenant_practice` duty.
- Integration: exact-head required PR checks.
