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

Local, PR and release adapters will consume the same `plan_sha256` in V4.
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
