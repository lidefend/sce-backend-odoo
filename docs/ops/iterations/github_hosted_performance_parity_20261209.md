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

## First exact-main runtime result

PR #1186 merged at `2fcb8767f8edeedfbc17f1c4bf6165c462420a54`. Its exact-main
release dispatch reached the new control step, but the frozen CI identity rejected
the Base working tree because it only represented the Candidate:

`DENY: isolated frontend release checkout identity mismatch`

The control checkout did not alter Candidate `CHECKOUT_SHA`, `SC_SOURCE_REVISION`,
the environment file, database identity or volumes. The identity contract lacked an
explicit representation for the legitimate Base-control role. The follow-up adds
`SC_FRONTEND_RELEASE_CONTROL_SHA`, requiring a distinct declared working-tree HEAD
that is an ancestor of the unchanged Candidate identity. It does not bypass or
relabel the original frozen identity.

The follow-up verification passed:

- `python3 scripts/verify/test_frontend_release_ci_identity.py`: 15 tests, including
  declared ancestor control, missing/malformed control, same-SHA control and a
  non-ancestor control rejection.
- `make verify.frontend.delivery_hardening.guard`: 65 tests.
- `make verify.ci.scheduled_gates`: passed.
- `make verify.frontend.dev.incremental.unit`: passed after the identity paths were
  mapped to their owning scheduled gate.
- `make ci.local.iteration`: 30 affected targets passed with no unmapped paths,
  receipt
  `.runtime/frontend-dev-validation/executions/20261209T052546Z-4070047-111422521/receipt.json`.
- Remote PR #1187 then exposed the CI ownership layer: the identity implementation
  was locally mapped but not registered in `config/ci/path_ownership_v1.json`.
  It is now owned by the existing `frontend_acceptance_ci_tooling` control-plane
  category, covered by `verify.ci.path_ownership.unit` and
  `verify.ci.scheduled_gates`. A local replay returns `ownership_blocked=false`
  with no unknown paths.
- `pr.publish.preflight` now replays `scripts/ci/ci_path_ownership.py` over the
  exact `PR_BACKEND_PLAN_BASE..PR_BACKEND_PLAN_HEAD` path set. An unknown path now
  blocks publication locally before push, using the same ownership registry that
  the remote professional authorization job consumes.

## Candidate harness bootstrap

The next exact-main run reached the Base checkout but still executed the Base
commit's older identity harness, so the Base commit failed the newly introduced
control mode before product measurement could start.

The fix separates product source from measurement harness:

- `frontend_performance_control_checkout.sh prepare` validates Candidate/control
  ancestry, switches product source to Base, and overlays only the Candidate-owned
  identity harness by immutable Git blob hash.
- `restore` restores the Candidate harness and detached Candidate checkout, then
  verifies both HEAD and harness blob identity.
- The workflow calls those two tested actions instead of carrying inline checkout
  mutation.

The offline state-machine test covers Base source plus Candidate harness, exact
restoration, same-SHA rejection, malformed control, non-ancestor control and a
missing Candidate object. No remote run is used to discover these local state
transitions.

The first real Base run then exposed one final lifecycle detail: the checkout
helper itself lived in the Candidate worktree, so switching to Base removed the
code needed by the restore trap. The workflow now copies that helper to a
run-scoped `RUNNER_TEMP` path before switching and invokes both prepare and
restore through the external copy. The helper itself remains hash-verified and
still restores Candidate index, worktree and harness identity.

Local verification for this batch:

- `make verify.ci.frontend_performance_control_checkout.unit`: 5 tests passed.
- `python3 scripts/verify/test_frontend_release_ci_identity.py`: 15 tests passed.
- `make verify.ci.scheduled_gates`: passed.
- `make verify.frontend.delivery_hardening.guard`: 65 tests passed.
- `make verify.frontend.dev.incremental.unit`: passed.
- `make ci.local.iteration`: 18 executed targets passed with 17 reused and no
  unmapped paths, receipt
  `.runtime/frontend-dev-validation/executions/20261209T061355Z-461562-579277293/receipt.json`.

## Rollback

Revert the workflow control step and the performance decision/gate changes. No
product schema, data, permission or deployment change is part of this batch.
