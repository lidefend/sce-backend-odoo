# Daily Runtime Published-Face Plan Order 01

## Batch

- Layer: P4
- Branch: `fix/daily-published-face-test-order-20261206`
- Baseline: `9a0ceb39596875cbf1c83647d2e331c08eed2261`

## Root cause

The release coupled-face test searched target strings across the entire
orchestration source. A target string used before `plan_steps()` made the
comparison report a false ordering defect even though the governed plan itself
was ordered correctly.

## Change

The assertion now searches only the `plan_steps()` source body.

## Boundaries

- No product code or contract behavior changes.
- No validation architecture change.
- No database or runtime mutation in this batch.

## Validation

- `make verify.daily.runtime.published_face.converge`: 32 tests passed.
- Exact-head protected PR CI
