# Mainline scheduled CI long-chain repair, batch 4 (2026-12-02)

## Exact identity

- Repository: `sce-backend-odoo`
- Baseline main: `1eee22575605f2c931ad8cb93468d9ac9a040865`
- Parent scheduled repair PR: #1097
- Failed exact-main operator full audit:
  - `professional_quality_gate.yml`: `46753863425`
  - `frontend_release_gate.yml`: `46753879652`

## Responsibility declaration

- Formal Product Layer: P0 + P1 + P4
- Layer Target: temporal relation subviews, capability-key data and exact-main guards
- Standard vs User-Specific: platform/industry standard plus repository delivery mechanism

## Observed independent failures

| Producer | First effective failure | Classification |
| --- | --- | --- |
| frontend release browser | settlement `payment_request_ids` child `date_request` has no `temporal` | P0 contract projection defect |
| capability lint | three business-role keys have four segments | P1 declaration data defect |
| platform database governance guard | native tenant and namespace management are rejected as undeclared callers | P4 guard reconciliation |
| backend suite (2) | focused tests omit `view.form.v1` or test an empty capability set before component refusal | test fixture defect |

Worker coverage and release-condition failures are downstream of the failed
producer jobs.

## Repair

1. Native relation subview columns now carry the canonical date/datetime
   `temporal` projection in both the native parser and form-policy subview path.
2. The three business-role capability keys now use the declared three-segment
   convention: `business.role_version.manage`,
   `business.role_assignment.manage`, and `business.role_audit.read`.
3. The database governance guard now has an explicit caller allowlist. The
   governed ops entry and the native platform-management surface are both
   checked; native callers must retain both the platform-manager gate and the
   superuser governed principal. Any other production caller fails closed.
4. Focused contract tests declare the current `web_pc` capability catalog, and
   the negative preview test removes only the candidate component capability so
   the intended component refusal remains discriminating.
5. The assembled contract cache advances to `v170`; its source digest is
   re-pinned to
   `96e7aa810f3d914d60c0cf28c54ae2c5f6538af600e843a1684d9f523fa1b0d3`.
6. The incremental planner maps the database governance guard and its tests to
   their owning target.

## Local verification

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| combined affected ORM set | PASS, 483 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/focused-orm-04.log` |
| `verify.product_capability_contract.orm` | PASS, 2 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/registered-orm-08.log` |
| `verify.business_role.orm` | PASS, 63 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/registered-orm-08.log` |
| `verify.platform.database.governance.guard` | PASS, 19 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/database-governance-16.log` |
| `verify.unified_page_contract.v2.assembler` | PASS | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/assembler-07.log` |
| `verify.unified_page_contract.v2.professional_backend` | PASS | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/professional-backend-07.log` |
| `verify.frontend.dev.incremental.unit` | PASS, 316 tests | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/frontend-incremental-16.log` |
| `ci.local.iteration` | PASS, 36 required targets, 1,349 tests | `.runtime/frontend-dev-validation/executions/20261201T231309Z-1555150-611270060/receipt.json` |
| `ci.delivery.freeze.prepare` | PASS | `.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/freeze-prepare-19.log` |

The focused ORM run first exposed an incorrect test access path for the subview
carrier. That assertion was corrected and the exact method passed before the
full 483-test set was rerun successfully.

The canonical temporal helper import was then moved from the column loop to the
function entry. That source-only cleanup changed the assembly fingerprint but not
behavior; the exact temporal ORM method, assembler/professional backend stack,
database governance guard and the final 36-target local iteration all passed
after the cleanup.

## PR shard follow-up

PR #1098 run `46770776504`, job `backend_impact_suite / backend_suite (1)`
(`143084131425`), initially logged transient database connection failures, but its
uploaded execution observation proves the terminal cause was four deterministic
contract failures: `4 failed, 0 error(s) of 1907 tests`.

All four failures returned the same contract refusal,
`REQUESTED_VIEW_RENDERER_UNSUPPORTED` at `nativeActionContract.viewSet`, because
the test requests declared a `web_pc` client without `view.form.v1`. The product
consumer remains fail-closed. The P4 fixture repair uses the canonical
`WEB_CLIENT_CONTRACT_CAPABILITIES` declaration in:

- `addons/smart_construction_core/tests/test_p1_payment_request_capability.py`
- `addons/smart_construction_core/tests/test_policy_document_capability.py`
- `addons/smart_construction_core/tests/test_tender_award_fact.py`

Original execution artifact:
`.runtime/agent-runs/MAIN-SCHEDULED-CI-LONG-CHAIN-04-20261202/pr-1098-product-1-artifact.zip`
(SHA256 `5405723f0ef32daa03fe5edf77ea6ff6f5b607e60332febb5e9fe50400bdbf8a`).

| Entrypoint | Result | Evidence |
| --- | --- | --- |
| four original failing methods | PASS, 4 tests | `.runtime/test-baseline/1796169380230897869/receipt.json` |
| `verify.changed_tests.orm` | PASS, 237 tests across 13 classes | `.runtime/test-baseline/1796169452207232027/receipt.json` |
| `ci.local.iteration` after fixture repair | PASS, 38 targets, 1,366 tests | `.runtime/frontend-dev-validation/executions/20261202T000058Z-1891928-766547616/receipt.json` |

The exact PR head remains invalidated until these fixture changes are committed and
checked by a new exact-head remote run.

## Current state

- Batch: `verification_pending` until clean commit and exact-head PR CI.
- Mainline: batch 3 merged as `1eee22575605f2c931ad8cb93468d9ac9a040865`.
- Mainline integration for this batch: `not_run`.
- Scheduled release: prior exact-main audit failed; a fresh post-merge audit is
  required and no release qualification is claimed.
- Deployment/user acceptance: not applicable.
