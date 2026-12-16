# Scheduled CI recovery

Baseline: `2828c240974f7c03dc338b0279dccdc994d51ef4`.
Branch: `fix/scheduled-ci-recovery-20261216`.

## Objective

Remove the deterministic defects found by the scheduled mainline CI group without
disabling schedules, weakening required gates, broadening payment permissions or
rewriting Git history.

## Confirmed causes and owning fixes

| Area | Classification and owning fix |
| --- | --- |
| Repository history | `RH007` baseline-evidence defect: three reachable historical generated-audit blobs exceed 5 MiB. They are registered by exact path and blob in `repository_oversized_blob_exceptions.v1.json`; history is unchanged. |
| Repository history | `RH018` validation false positive: 18 superseded revisions of the synthetic user-import fixture in the merged standard-role work contain mobile-number-shaped placeholders. The current fixture already uses `synthetic-phone-*`; the exact historical blobs are registered in `personal_data_false_positives.json`. |
| Professional quality | `PIT-017` validation-tool defect: a Scene routing helper replaced the fixture's declared model with `res.partner`, and the minimal fake `Env` did not support the native `context`/`with_context` contract. The helper now preserves the fixture model and the fake `Env` supplies only that required context capability. |
| Professional quality | `PIT-017` validation-tool defect: the payment submitter and finance reviewer used capability-only synthetic principals but lacked the project-funding read capability required to read `payment.request.amount`. Both principals now receive that existing capability. No product ACL or record rule is broadened. |
| Frontend release | `PIT-017` validation-tool defect: assertions compared `Intl.NumberFormat` output against one ICU symbol spelling, while supported Node 22 ICU returns `CN¥` instead of `¥`. The affected assertions accept both spellings while retaining exact grouping, decimal precision and sign checks. |
| Frontend release | P1 declaration defect: settlement compliance visibility included business-config and material-read groups whose effective closures cannot read `payment.request`. Those two groups are removed from the four settlement fields, aligning visibility with the existing payment-request read authority without expanding access. |
| History guard | P4 scoped-exception defect: candidate-ancestry scans treated repository-wide exceptions that remain live on other public refs as stale. Candidate mode now accepts an unused exception only when the exact blob/path is still reachable from another public ref; genuinely unreachable entries still fail `RH021`. |
| Incremental selection | P4 ownership gap: the repository history exception registries had no explicit path-to-target registration, so the local incremental planner rejected the security-registry change. The two `config/security` registries now map to `verify.repository.clean_history`; the existing personal-data registry mapping remains unchanged so its selected target set does not widen. |

The merge-policy and release-candidate gates fail because those prerequisite gates fail.

## PR integration follow-up

At PR #1275 head `7bd3b357d`, the professional gate reported three `RH021`
findings and the merge policy gate propagated that failure. The professional
runner had the exact candidate and `origin/main`, but the registered audit
blobs are retained by the public `fix/init-data-fact-audit-integrity-20261213`
branch. The P4 checkout now fetches public branch and tag refs before the full
professional lane or an explicit repository history tool check, then re-proves
candidate identity. The exception registry and its stale-entry checks retain
their existing scope and policy.

Independent review of `62efe5eda` reproduced a false `RH021` when a retained
oversized blob appeared at two paths. Candidate exception liveness now uses
complete committed path occurrences, as the incremental scan already did.
The regression models the registered path being omitted from the one-path
`rev-list` result. Unreachable exact path/blob pairs still fail.

## Boundary

This batch does not modify scheduled cron expressions, performance budgets, public
approval behavior, payment-request ACLs, deployment configuration or Practice.

## Validation evidence

| Entry | Result |
| --- | --- |
| `make verify.repository.clean_history` | PASS: history, secret and personal-data scans; 54,479 blobs scanned; zero confirmed findings |
| `repository_clean_history_guard.py --candidate-head 227edf142…` | PASS: candidate-ancestry scan accepts public-ref-live exceptions and retains three exact live oversized entries |
| `make verify.repository.clean_history.unit` | PASS: 62 tests across the target and its prerequisite |
| `make verify.trusted_scan.unit` | PASS: 80 tests |
| `make verify.frontend.dev.incremental.unit` | PASS: 386 tests |
| `make verify.node_component_capabilities.unit` | PASS: 17 tests |
| `make verify.frontend.collection_view_semantics.unit` | PASS |
| `make verify.frontend.business_semantics.unit` | PASS: 40 tests |
| `make verify.frontend.state_dashboard.unit` | PASS: 28 tests |
| `make verify.frontend.delivery_hardening.guard` | PASS: 47 settlement visibility tests plus delivery guards |
| `make verify.ci.scheduled_gates` | PASS |
| `make verify.ci.path_ownership.unit` | PASS: 33 tests |
| `make verify.ci.workflow.contract` | PASS: 651 tests across the target and its prerequisites |
| `make ci.generated_evidence.preflight` | PASS; all content-bound generated evidence current |
| `make verify.agent.ledger.unit` | PASS: 18 tests |
| `make verify.release.business_completion.orm` | PASS on clean commit `d0a3476aa`: 4/4 tests and `ORM_RESULT_GUARD=PASS` |
| `make verify.product.fact_closure.orm` | PASS: sole selector `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, 1/1 test, database installation and installed-fact/generated-contract obligations |
| `make ci.local.iteration` | BLOCKED at independent pre-existing `verify.p0_contract_producer.p0a.descriptor_conformance`; the configured affected checks and `local.incremental` declared targets passed before that known target |

The remaining `descriptor_conformance` failure is the same independently recorded
`PIT-134` local mechanism/template debt: three
`SCENE_NATIVE_TARGET_NOT_AUTHORIZED` cases in the reused
`smart_construction_bundle` template. This batch does not modify that scene
delivery mechanism or its test fixture, so it is recorded as an external local
blocker rather than counted as a pass or used to expand this PR.

No merge, deployment or Practice change is performed by this batch.
