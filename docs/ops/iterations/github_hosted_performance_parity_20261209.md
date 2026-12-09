# GitHub Hosted Performance Parity 01

## Batch boundary

- Goal: `GITHUB-HOSTED-PERFORMANCE-PARITY-01`
- Branch: `fix/github-full-performance-profile-20261209`
- Baseline: `6d591121143172a018367c0a5b7172cbbaa374f6`
- Formal Product Layer: P4
- Layer Target: GitHub frontend release performance qualification
- Module: release verification

## Finding

The complete release gate remains on GitHub-hosted infrastructure by requirement.
Its governed absolute performance baseline was captured on 18 CPUs, while the
hosted runner observed four CPUs. Comparing the candidate directly with that
cross-hardware baseline produced a false release regression after product
journeys completed successfully.

## Repair

- Keep every release event on `ubuntu-latest`.
- Measure an expanded pre-change Base in the same job before measuring the candidate.
- Reuse the same database name, browser, base URL and measurement session.
- Validate that Base and candidate SHAs are distinct, executable identities with valid samples.
- Use same-environment median regression for hosted qualification while retaining
  the candidate's absolute result for audit.
- Keep absolute budgets authoritative when no control group is supplied, including
  matching-hardware local runs.
- Fail closed when control evidence is absent, incomplete, same-SHA or environment-mismatched.

## Verification

- `make ci.local.iteration`: passed the final affected set with six non-zero targets
  after reuse, receipt
  `.runtime/frontend-dev-validation/executions/20261209T045516Z-3746924-374461818/receipt.json`.
- `make verify.frontend.performance.decision.unit`: 16 tests passed.
- `make verify.frontend.performance.gate.unit`: 9 tests passed.
- `make verify.frontend.delivery_hardening.guard`: 65 tests plus the architecture guard passed.
- `make verify.ci.scheduled_gates`: passed, including workflow contract and security guards.

Exact-head GitHub CI and the exact-main full release event remain the runtime
integration proofs. Local completion does not establish remote success.

## Runtime decision

The final candidate report retains both facts:

- `absolute_result`: the result against the governed absolute budget.
- `result`: the GitHub-hosted qualification against the same-environment Base control.

If the control is missing, incomplete, not executable, in a different environment or
shares the candidate SHA, the gate does not qualify a pass. A control group is never
reconstructed from only the candidate samples.

## Rollback

Revert the workflow control step and the performance decision/gate changes. No
product schema, data, permission or deployment change is part of this batch.
