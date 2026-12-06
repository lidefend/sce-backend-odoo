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
