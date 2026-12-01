# Mainline scheduled CI long-chain repair (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `363154ec7f4dfcfbefa8744e08ea5f2230433981`
- Candidate branch: `fix/main-scheduled-ci-long-chain-20261202`
- Failed scheduled main: `eb9c58cf78ab09ad23431c4640d3abe2e49eadd7`
- Failed scheduled slot: `2026-11-30T18:00:00+00:00`

## Responsibility declaration

- Formal Product Layer: P4
- Layer Target: scheduled-CI verification and frontend release evidence tooling
- Module: `scripts/verify`
- Standard vs User-Specific: repository delivery mechanism
- Why Here: both roots are deterministic defects in verification code.
- Why Not Elsewhere: product and frontend sources already pass their owner tests; changing them to satisfy stale checks would alter product behavior.
- Blast Radius: offline test-baseline isolation and professional-audit source validation only.

## Observed failure roots

The natural scheduled round at `eb9c58cf78ab` produced independent failures:

| Producer | Failed command | Root |
| --- | --- | --- |
| `professional_quality_gate` | `verify.test.baseline` | `test_isolation_probe.test_order_independent_modules_pass` compared the sequence of independent module log lines as result drift. |
| `frontend_release_gate` | `verify.frontend.release.unit` | `frontend_professional_audit_guard.py` still required the retired direct audit-event binding. |

`merge_policy_gate` and `release_candidate_gate` failed because their producer
workflows failed. They are cascades and are not repaired independently.

## Required gate preflight

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | passed | Git identity | Resolved before mutation |
| owning module baseline coverage | excluded | not applicable | No P0/P1 runtime behavior |
| existing affected test families | required | both focused unittest modules | Existing assertions are changed |
| focused changed tests | required | focused unittest and owning Make targets | Positive and negative regression coverage |
| contract/schema/consumer | excluded | not applicable | No contract change |
| frontend lint/type/build | excluded | not applicable | No frontend source change; full release units still run |
| runtime/browser journey | excluded | not applicable | No user-visible source change; scheduled full lane retains ownership |
| remote required gates | required | exact-head PR CI | Publication and merge gate |

## Repair

Both failures were reproduced on the clean baseline before the first edit.

1. `isolation_probe.py` now compares the sorted normalized result lines. This
   keeps every result-bearing line in the comparison while allowing independent
   module logs to appear in a different order. New tests prove reordered logs
   pass and changed result content still fails.
2. `frontend_professional_audit_guard.py` now verifies the current
   contract-authorized scope chain: the surface forwards `auditDeclared`, the
   panel computes `auditAuthorized` from declaration plus visibility, and the
   collaboration model filters the audit scope by that authority. Negative
   cases reject removing either authorization step.
3. The incremental planner now routes both verification implementations and
   tests to their existing non-zero owner targets instead of reporting the
   implementation paths as unmapped. `verify.test.isolation` is explicitly
   recognized as an offline target.

## Local verification

All evidence is bound to baseline/dirty candidate
`363154ec7f4dfcfbefa8744e08ea5f2230433981` plus the explicit working-tree scope.

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| `make verify.test.isolation` | PASS, 5 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/isolation.log` |
| `make verify.frontend.professional_audit.unit` | PASS, 13 checks | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/professional-audit-rerun1.log` |
| `make verify.test.baseline` | PASS, 400 cases, 3 orders, quarantine 0 | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/offline-baseline.log` |
| `make verify.frontend.dev.incremental.unit` | PASS, 316 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/incremental-planner.log` |
| `make verify.frontend.release.unit` | PASS, 2,276 machine-declared tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/frontend-release-unit-rerun1.log` |
| `make verify.ci.scheduled_gates` | PASS, 130 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/scheduled-gates.log` |
| `make ci.local.iteration` | PASS; all required targets reused or executed | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/local-iteration-rerun2.log` |
| `make ci.delivery.freeze.prepare` | PASS; generated reports current | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-20261202/freeze-prepare-rerun1.log` |

All six registered run checks are reusable with unchanged declared inputs and
original log hashes. Freeze preparation refreshed only the complexity report and
split-plan queue for the two intentionally larger planner files.

## Current state

- Batch: `verification_pending` until freeze preparation, clean commit and
  exact-head PR checks pass.
- Mainline: `not_run`.
- Scheduled release: `not_run` for this candidate; the failed scheduled evidence
  at `eb9c58cf78ab` is historical input, not a current pass.
- Deployment/user acceptance: not applicable.
