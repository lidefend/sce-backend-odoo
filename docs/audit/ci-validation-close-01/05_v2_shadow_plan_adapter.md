# V2 Shadow Validation Plan Adapter

## Implementation

`scripts/ops/validation_plan.py` consumes the existing
`change_impact_planner.plan_from_git()` output and emits
`sce.validation.plan.v1`.

This is an adapter, not a second planner. Semantic facts, dependency edges,
obligations, assertion coverage, check selection and evidence fingerprints
continue to come from the existing shadow planner.

## Plan identity

The normalized plan binds:

- exact base SHA;
- exact head SHA;
- exact head tree SHA;
- dirty-worktree digest when `--worktree` is used;
- local, PR or release stage;
- deterministic `plan_sha256`.

## Decisions

The adapter emits:

- `RUN` for a selected check without matching current evidence;
- `REUSE` only when the semantic planner has authorized matching evidence;
- `SKIP` only for layer non-applicability with a reverse trigger;
- `BLOCK` for invalid decisions, unknown semantics, uncovered assertions or
  obligations without a check.

## Current safety boundary

The adapter remains:

- `implementation_mode=shadow`;
- `cutover_eligible=false`;
- disconnected from required-gate pass/fail;
- forbidden from treating a plan as execution evidence.

V2 stage labels distinguish plan identity only; all three labels still use the
same semantic scope. V4 must define stage-required checks, executor consumption
and cross-stage reuse before any dual-run cutover claim.
Legacy/new dual-run remains mandatory before V5 cutover.

## Current-main replay

On the governance branch, the worktree plan reports:

```text
stage=local
status=planned
RUN=3
REUSE=0
SKIP=3
BLOCK=0
```

The three `SKIP` entries are L1/L2/L3 layer dispositions. They do not mark any
changed path or assertion as skipped.

## R3 owner-review corrections

Both `verification.change-impact.plan` and `verification.validation.plan` now
share the latter target's single adapter invocation. `--source-output` preserves
the original `change_impact_plan.v2` output from that same call; graph output is
forwarded to the existing planner. Requesting both targets in one Make invocation
does not perform a second analysis. Independent Make invocations remain separate
requests; this change adds no persistent plan cache.

Check definitions and decisions require nonempty string IDs. Duplicate check
definitions are retained in diagnostic input and cause BLOCK, even when they
cover different assertions. Missing, unknown or duplicate execution decisions
also block. Layer dispositions accept only declared layer identities and these
states: `required` with an obligation, `not_applicable` with reason and reverse
trigger and no conflicting obligation, or `blocked_unknown` which blocks.
Malformed structures, unknown states and duplicate layers always block.

Regression tests mutate staged, unstaged and untracked files, and advance HEAD
during planning. All reject the inconsistent candidate before publishing plan
outputs. The dirty digest covers Git-visible changes, not ignored environment
files; V3 must declare relevant environment/configuration inputs explicitly.

Fresh R3 validation: 26 adapter tests, 29 semantic planner tests, 13 acceptance
replays, 362 selector tests, and the CI workflow contract suite passed. The real
combined Make invocation emitted matching unified/source plans (3 RUN, 3 layer
SKIP, 0 BLOCK). Logs and subsequent iteration/remote state are indexed in the
same run; these results do not establish a measured system-wide speedup.

## R4 integrity and publication boundary

The adapter now requires L1, L2 and L3 dispositions exactly once. L4 remains a
delivery-governance obligation and is not required in this disposition set.
Every obligation is structurally validated (unique nonempty ID, legal layer,
nonempty unique assertion/source lists). Its sources must match change facts
that reference its ID. Every assertion must be covered by a valid selected
check/decision, and the check target and claimed coverage must agree with the
existing planner registry. Invalid rows are diagnosed, never silently filtered
into a successful plan. Upstream assertion_closure alone is insufficient.

The existing planner writes a graph only to a private temporary path. After
source identity, worktree identity and adapter validation pass, all requested
outputs are staged, then individually atomically replaced. Caught publication
errors restore prior outputs; failed identity or blocked plans leave all formal
outputs unchanged. Governance-only analysis intentionally has no graph and
publishes JSON null to replace a stale graph. No second analysis is introduced.
Separate output paths cannot provide crash-atomic multi-file transactions;
consumers must require a successful command result. If storage also refuses
rollback, recovery backups are retained and the command fails.

R4 evidence is collected after the implementation commit on a clean exact HEAD.
The tracked run indexes `.runtime/agent-runs/CI-VALIDATION-CLOSE-01-20261206/`
`r4-exact-head.json`; that immutable receipt records full Base/HEAD/Tree, each
command's start/end identity, exit result, log path and SHA256. PR 1145 reproduces
the complete candidate identity and command/hash table for independent review.
A Git commit cannot embed its own SHA without changing that SHA, so post-commit
identity is retained in this indexed receipt and the PR, not falsely attached
to a dirty pre-commit PASS. R3 dirty results remain historical only.

V2 remains shadow-only. V3 evidence architecture, V4 stage-specific execution
and V5 measured dual-run are not implemented by this correction.

## R5 no-change and per-fact responsibility boundary

The real semantic planner's no-change result uses `status=passed`, empty
change_facts/obligations/checks/decisions, zero coverage counts, and explicit
L1/L2/L3 N/A declarations; it does not claim assertion closure. The adapter
accepts that shape only after independently verifying there are no Git paths
in the complete base-to-head scope (plus tracked and untracked worktree changes
when requested). Path filtering or empty semantic output cannot establish this
proof. The normalized status is `no_changes`, never a test PASS; no closure
field is fabricated. Nonempty candidates retain all existing coverage checks.

Each change fact must reference at least one existing obligation, with the
already-enforced reverse source mapping and assertion coverage. An empty list
blocks even if another fact has valid obligations. The sole explicit exception
is a source-owned `verification_disposition` object with
`state=not_applicable`, a nonempty `reason` and `reverse_condition`; it emits a
path-bound SKIP, not a test PASS. Obligations and N/A cannot coexist on one fact.
No existing semantic mappings are changed to N/A and source unknowns still block.

Tests use actual Git repositories and the existing planner's real empty return
structure for same-HEAD and same-tree/different-commit cases. They also reject
false empty results over committed, staged, unstaged and untracked changes, and
mixed mapped/unmapped facts. R5 validation is limited to affected P4 tools and
uses the run's `r5-exact-head.json` post-commit receipt. V2 remains Shadow; V3
is not started and no system-wide governance completion is claimed.
