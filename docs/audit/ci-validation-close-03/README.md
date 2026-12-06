# CI-VALIDATION-CLOSE-03 — Unified Validation Channel Consumption

Base: `480a81e03d04cc776683c7ba4e905fee7ef4df7c`, merged V3 PR #1146. The merged Tree equals reviewed V3 Tree `ca42f696c952edb94ec240e798cff6fa85b58b58`. Owner independent APPROVE is in the conversation; the owner reported HTTP 403 submitting the formal GitHub Review. Four exact-candidate required checks and protected merge passed; no GitHub review record is fabricated.

Formal Product Layer: P4. Layer Target: existing Local/PR/Release consumers and source authority adapters. Standard vs User-Specific: engineering standard. Why Here: execution and evidence responsibility belongs to tooling. Blast Radius: opt-in Local frontend dual-track consumption in the existing executor, paired-plan validation, V3 callback failure handling and affected tooling tests. No cutover is claimed.

## Current state and ordering

V1/V2/V3 are merged; V2 remains Shadow. V4 Local frontend exact-commit offline consumption is implemented as the first opt-in profile; strict source adapters and other channels remain pending. V5 has not started. This draft deliberately records missing integration as NOT IMPLEMENTED rather than calling a shared stage label or a matching Make target complete consumption.

| Order | Channel | Existing owner / actual decision boundary | Required next proof | State |
| --- | --- | --- | --- | --- |
| 1 | Local frontend | `make ci.local.frontend.iteration`; `frontend_dev_incremental.execute_worktree` and `execute_targets` independently select/partition targets and obtain receipts | Consume exact V2 plan/source once, preserve backend shared-contract handoff, expose legacy/unified mismatches, authenticate per-target original execution | Limited V2 dual-track profile implemented; V3 source adapter pending |
| 2 | Local backend | `make ci.local.backend.iteration`; same incremental module with backend channel and remote deferral | Same Check/Obligation identity, prove local versus deferred remote responsibility, retain owned-module authority | Not implemented |
| 3 | PR backend | `backend_impact_plan.py`, `backend_suite_plan.py`, `backend_changed_test_coverage.py`, `backend_test_receipt.py`; reusable backend workflow | Planner supplies responsibility; shard tool only allocates it; authenticate original workflow/artifact/checkout and runtime proof | Not implemented |
| 4 | PR frontend | `frontend_release_gate.yml`, existing frontend targets and managed ORM classifier | Exact plan artifact and candidate binding; actual frontend execution/coverage, no gate bypass | Not implemented |
| 5 | Release | Existing scheduled/release qualification workflow and `main_full_release_evidence.py` | Explicit Release obligations and mandatory checks; Local/PR evidence must not replace release-only proof | Not implemented |

## Findings that constrain the first implementation

1. `execute_worktree` selects `required` before invoking `execute_targets`; `execute_targets` independently selects again and computes channel/shared/deferred targets. V4 must identify a single injected execution plan, preserving current checks during dual-track comparison. Merely adding a plan filename to a receipt would not remove decision duplication.
2. `execute_targets` currently records `selectionGranularity=registered_target` and explicitly says its target assertions are not method-level dependency proof. These receipts cannot be promoted by assigning V2 assertions based only on matching Make target names.
3. Frontend shared-contract targets require a passed backend handoff receipt for the same run/identity. Unified consumption must retain this requirement, not bypass it by accepting a generic V3 REUSE verdict.
4. Existing local receipts may contain carried/reused target results. A source adapter must trace original executed results and immutable logs; carried results must not become new executions or renew expiry.
5. V2's semantic Checks include workflow-runtime, browser, unit and static checks. A Local consumer cannot treat all entrypoint strings as executable local Make targets. Unmapped stage responsibility must BLOCK; moving a check to PR/Release requires an explicit obligation owner.
6. V3 has a strict code callback boundary, not production adapters. Dependency `resolved` is a declaration to validate, not proof. Missing origin/environment/dependency evidence remains BLOCK.

## Source authentication and dependency closure work

| Source | Existing mechanisms to retain | Missing proof before strict reuse |
| --- | --- | --- |
| Local target receipt | `incremental_execution.verified_receipt`, receipt/log digests, target outcome parser, run/channel identity | Original execution provenance, Check-to-assertion mapping, complete target recipe/tool/source/Fixture/config closure, environment captured before/after |
| Quick | `local_quick_evidence.verify`, exact identity and composition/coverage verification | No blanket conversion; a specific Check's original part, assertions and closure must be proven without expanding eligibility |
| Backend/GitHub artifact | `backend_test_receipt.verify_github_origin`, workflow/source/artifact verification and isolated profile authority | Normalize only verified original bytes; retain environment/data/schema/readback restrictions; API success alone is not proof |
| GitHub status | Exact-head required workflow enforcement | Status alone is not a test receipt; no adapter based only on a green status |
| Legacy ledger | Original unit/runtime identity and source references | declared/reused is not execution. Locate authenticated original receipt or BLOCK |

The collector must include ignored but effective files, runtime configuration, fixtures, tools and trusted callback code. It must recheck inputs/environment after execution. Unknown imports/file reads/dynamic dependencies are blockers. Database names alone cannot establish equivalent data/schema.

Unexpected trusted-callback exceptions should receive a consistent BLOCK diagnostic at the consumer boundary, preserving interruption/cancellation semantics. This is the owner's non-blocking V3 hardening follow-up, not a reason to reopen #1146.

## Acceptance sequence and rollout boundary

For each channel: capture the existing scope and authority; build one exact-candidate V2 plan; prove the channel's mandatory/deferred obligation allocation; consume V3 decisions only through authenticated adapters; compare new and old check/assertion coverage; retain old execution until independently accepted V5 cutover. A target-name comparison alone is not assertion equivalence.

First milestone: Local frontend integration with negative tests for stale/mismatched plan/source, incomplete facts/obligations, unproved dependencies, environment mutation, forged/reused receipts, missing backend handoff and unknown stage ownership. It must show one semantic analysis and an independently authenticated original local execution before claiming safe reuse.

No broad ORM/browser run is authorized merely by this startup audit. Actual consumer changes will select their affected tooling tests. Required remote gates remain independent. V4 will not retire legacy planning/execution; four-class real-change safety/cost comparison and formal retirement belong to V5.

Initial startup evidence remains `.runtime/agent-runs/CI-VALIDATION-CLOSE-03-20261206/startup-exact-head.json`; it does not prove the implementation below. Fresh committed implementation checks are indexed at `.runtime/agent-runs/CI-VALIDATION-CLOSE-03-20261206/local-exact-head.json`. No full channel acceptance, production receipt adapter, cross-channel reuse or efficiency improvement is claimed.

## Local frontend implementation boundary

The existing `ci.local.frontend.iteration` accepts optional `LOCAL_UNIFIED_PLAN` and `LOCAL_UNIFIED_SOURCE` paths. Omit both to retain existing behavior. Supply both to consume the outputs of ONE prior `verification.validation.plan` invocation generated with `VALIDATION_STAGE=local`, `VALIDATION_WORKTREE=0` and the active run's exact baseline. The consumer never calls `plan_from_git`.

The initial profile requires a clean committed candidate. It checks full Base/HEAD/Tree/stage, independently compares the complete Git changed-path scope, re-normalizes the original source using V2's validator and compares the complete published unified plan. This detects mismatched source/plan pairs, rehashed omitted facts and duplicate JSON fields. Dirty worktrees, unsupported stage responsibility, runtime checks and recursive incremental-planner entrypoints BLOCK rather than being silently skipped. Dirty/environment-aware collection is future work, not declared complete.

`execute_worktree` computes the legacy comparison once and injects it into `execute_targets`; the latter adds the unified RUN targets without re-selecting them. Legacy-only targets are retained. New required targets cannot be excluded, silently deferred to another channel or satisfied by old caches/carried receipts. Shared-contract obligations still require backend handoff; strict unified shared-contract consumption is blocked until its handoff authority is implemented. New frontend-only runtime/ORM/browser responsibility is not inferred from target names.

The existing Make executor runs supported offline entries. The declared `ENV=dev` binding is preserved as an explicit Make assignment. A different Make variable context cannot inherit same-process prerequisite reuse. Existing execution receipts gain `unifiedValidation`: plan identity, Check/target/required-assertion allocation, legacy/unified target differences and explicit `assertion_execution_proven=false`, `strict_evidence_status=not_collected`, `cutover_eligible=false`. Target completion is not promoted into a strict V3 receipt. No additional evidence ledger is created.

Candidate identity is rechecked before execution and before writing successful final evidence. File or HEAD changes block success. Real Git + real semantic planner + real Make fixture tests prove this path and show that consumption performs no second semantic analysis. The fixture's docs command checks actual input contents and the declared environment; it is not evidence that production assertions were accepted.

A source plan's REUSE request currently BLOCKs with `certified Local source/closure adapter unavailable`. No Local/Quick/GitHub producer flags or legacy reused receipts are promoted. The source-adapter and closure obligations remain open; this first profile establishes plan consumption and execution plumbing, not safe historical Local reuse. Unexpected V3 origin callback Exceptions now return BLOCK with a sanitized exception class; KeyboardInterrupt/SystemExit propagate.

Remaining before Local acceptance: certified original-execution adapter and complete test/assertion/dependency/Fixture/environment manifests; before/after environment identity; strict shared-backend handoff; mappings for recursive/workflow/runtime checks. Continue in #1147; do not mark V4 complete or retire old planners.

The real Local plan entry exposed missing V3 evidence-tool semantic mapping (PIT-088). The existing semantic planner now assigns only the three registered evidence tool/test paths to a dedicated L4 evidence identity obligation and `verify.evidence.identity.unit`; neighboring unknown ops tools still BLOCK. This is a bounded registry correction, not another impact engine.
