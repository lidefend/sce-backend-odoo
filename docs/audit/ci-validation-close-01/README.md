# CI Validation Convergence · V1 Current-Main Audit

## Status

- Task: `CI-VALIDATION-CLOSE-01`
- Phase: V1 fact audit + V2 shadow plan adapter
- Source HEAD: `89be717d2de62729ef4333e3988cc9089592acf3`
- Product behavior changes: none
- Runtime/database writes: none
- Policy: unknown impact is BLOCK; no affected assertion may be skipped to improve latency.

## Decision

The repository already contains a substantial verification surface and a working
shadow semantic planner. The immediate problem is not absence of tests. It is
that local and remote paths still derive execution scope through separate
decision exits:

- local target selection;
- backend impact planning;
- backend suite sharding/reuse;
- CI risk-lane classification;
- acceptance-evolution selection;
- evidence-authority reuse.

They share some registry facts, but they do not share one versioned,
machine-readable execution plan.

## Current-main facts

The refreshed inventory reports:

| Metric | Count |
| --- | ---: |
| Inventory items | 2,642 |
| Make targets | 2,659 |
| Workflow jobs / steps | 28 / 181 |
| Gate-anchor reachable targets | 283 |
| Gate-enforced Make targets | 276 |
| Gate-enforced scripts | 654 |
| Script lifecycle entries | 1,684 |
| Gate-enforced lifecycle entries | 267 |
| Manual/non-gate lifecycle entries | 1,166 |
| Zero-reference Make targets | 640 |
| Repository scripts with zero references | 92 |

Direct target-set overlap remains material:

| Anchor pair | Shared target count |
| --- | ---: |
| `ci.local.quick.run` / `ci.professional.backend.shard-verify` | 107 |
| `ci.local.quick.run` / `verify.frontend.pr.unit` | 21 |
| `ci.local.quick.run` / `verify.frontend.release.audit` | 27 |
| `verify.frontend.pr.unit` / `verify.frontend.release.audit` | 66 |

Shared target IDs do not by themselves prove duplicate assertions, but they do
prove duplicate execution/planning surface that cannot be resolved without a
common obligation and evidence model.

## Existing shadow planner

`scripts/ops/change_impact_planner.py` already implements the right direction:

- semantic change facts;
- dependency graph;
- obligations and assertions;
- RUN/REUSE/BLOCK shadow decisions;
- evidence invalidation fingerprints.

Its acceptance replay passes 13/13 cases with zero false negatives, zero
evidence-reuse errors and obligation coverage 1.0. It still reports:

```text
cutover_eligible=false
```

The blockers are the absence of an approved required-gate dual-run and
independent cutover review. Therefore this PR must converge the existing
mechanisms into that planner; it must not create a parallel planner.

## V2 target architecture

```text
Exact base/head/tree
        |
        v
One semantic impact analysis
  path ownership + dependency graph + obligations
        |
        v
One validation plan
  RUN / REUSE / SKIP / BLOCK
        |
        +--> local executor
        +--> PR sharding executor
        +--> release executor
        |
        v
Evidence verifier
  plan digest + input digest + environment + assertion closure
        |
        v
Exact-head required gates
```

The backend shard planner remains the backend shard allocator. The frontend
incremental runner remains a local executor. GitHub Actions remain the remote
executor. None may independently reinterpret product impact.

## Deliverables in this phase

- `01_entrypoint_and_call_graph.md`
- `02_overlap_and_gap_inventory.md`
- `03_v2_plan_contract.md`
- `04_metrics_baseline.json`

V1 audit findings inform the V2 shadow implementation; independent review and
exact-head integration remain pending.

V2 is now implemented in shadow mode. The existing semantic planner remains
the only analysis engine; `validation_plan.py` normalizes its result into the
single `sce.validation.plan.v1` contract. Required gates still do not consume
the new plan until V4/V5.

## Takeover validation (2026-12-06)

V2 now preserves blocked source plans, rejects malformed/duplicate/unknown check
decisions, requires matching reuse fingerprints and assertion closure, and refuses
layer skips without reverse triggers. Worktree identity binds tracked diffs and
untracked file bytes/modes; changes during planning are rejected. A blocked plan
returns a nonzero CLI exit code. All behavior remains P4 shadow-only.

Local incremental validation passed: 3 affected targets executed (14 adapter tests,
29 planner tests, 13 acceptance replay cases), with 6 unchanged targets reused by
the existing receipt verifier. Original logs and candidate identity are indexed in
the current run. No database or product runtime changes occurred.

Batch: V2 locally validated, independent review pending. Mainline: not integrated.
Deployment and user acceptance: excluded. V3 evidence verification, V4 executor
adapters and V5 dual-run/cutover approval remain incomplete. Revert the V2 commit
to roll back; required gates have not switched to this plan.

## R3 review remediation (2026-12-06)

Owner review of `3d334e8a656d491db0a6c3a30ece8cb2e3f4ee6c` requested
changes for duplicate semantic planning, duplicate Check definitions and silently
ignored Layer dispositions. All three are corrected in the P4 adapter/Make
wiring, with fresh negative tests and planning-time identity mutation tests.
Details: `05_v2_shadow_plan_adapter.md`.

Fresh targeted checks passed: adapter 26, semantic planner 29, acceptance replay
13/13, selector 362, and workflow contract suite. Original logs use
`.runtime/ci-validation-close-01-r3-*.log`; current run indexes the evidence.

The new candidate still requires owner independent re-review and its own remote
required checks. No approval from the reviewed HEAD carries forward. V3/V4/V5
remain incomplete; this revision does not begin their implementation, switch
executors or modify product source. Revert the R3 correction commit to return
to the reviewed adapter; required CI gates remain in force either way.

## R4 owner re-review remediation

Review of `6eb980323f3994fb1f50bc820542c65b5aefde9a` identified missing
Layer declarations, malformed/uncovered obligations, early Graph publication
and incomplete dirty-to-commit evidence binding. R4 addresses only these P4
adapter boundaries. The original semantic analysis engine and required CI
remain unchanged. See `05_v2_shadow_plan_adapter.md` for failure behavior and
output publication limits.

All requested validation will be executed on the committed R4 candidate. The
run's `results.r4.exact_candidate_receipt` is the authoritative post-commit
identity/log index, also summarized in the PR. Pre-commit development checks
and prior R3 results are not substituted for this evidence. Until that receipt
is populated and new exact-head CI plus owner re-review pass, status remains
verification_pending. No merge, deployment or V3 work is authorized here.

## R5 final V2 boundary corrections

Owner review of `d6b82ce7e47bbbed92d19f557015328c4b6b9c00` identified two
remaining gaps: legitimate empty plans were blocked, while an individual changed
fact could have no verification responsibility. R5 adds Git-proven `no_changes`
normalization and per-fact obligation/N/A enforcement only. Details and limits
are in `05_v2_shadow_plan_adapter.md`. No semantic engine, product, database or
required-gate changes are included.

The current run indexes the R5 immutable post-commit receipt with full candidate
identity, commands, results and log hashes. Only affected adapter/planner/replay,
real combined entrypoints, local incremental validation and generated evidence
are rerun. Prior selector/workflow results are not relabeled as new executions.
V2 stability still requires this exact candidate's required CI and independent
re-review; no merge or V3 work is authorized.
