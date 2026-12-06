# V2 Unified Validation Plan Contract

## 1. Single plan object

V2 implementation status: the existing `change_impact_planner.py` remains the
only semantic analysis engine. `scripts/ops/validation_plan.py` normalizes its
output to `sce.validation.plan.v1` and emits deterministic RUN/REUSE/SKIP/BLOCK
decisions. It is still shadow-only and does not replace required gates.

```json
{
  "schema": "sce.validation.plan.v1",
  "identity": {
    "base_sha": "...",
    "head_sha": "...",
    "tree_sha": "...",
    "stage": "local | pr | release",
    "plan_sha256": "..."
  },
  "change_facts": [],
  "obligations": [],
  "decisions": [
    {
      "stage": "local | pr | release",
      "decision": "RUN | REUSE | SKIP | BLOCK",
      "check_id": "...",
      "reason": "...",
      "input_fingerprint": "...",
      "evidence_fingerprint": "...",
      "assertion_closure": false
    }
  ],
  "coverage": {
    "required_obligations": 0,
    "covered_obligations": 0,
    "required_assertions": 0,
    "covered_assertions": 0,
    "assertion_closure": false,
    "decision_counts": {"run": 0, "reuse": 0, "skip": 0, "block": 0},
    "blocked": 0,
    "unknown": 0
  }
}
```

`RUN`, `REUSE`, `SKIP` and `BLOCK` are mutually exclusive.

## 2. Ownership

| Component | Owns | Must not own |
| --- | --- | --- |
| semantic impact planner | change facts, obligations, graph | Make recipes or CI scheduling |
| path/module/test registries | declared facts and ownership | execution decisions |
| backend suite planner | sharding and backend task packing | product impact reinterpretation |
| local runner | executing local plan decisions | private scope selection |
| GitHub Actions | exact-head execution and evidence upload | a second impact analysis |
| evidence verifier | input/assertion/environment validity | guessing missing dependencies |
| required merge gate | exact-head gate completion | product PASS beyond child assertions |

## 3. Decision rules

- Selected check with matching authorized input/assertion/environment evidence: `REUSE`.
- Touched obligation with sufficient mapped checks: `RUN`.
- Deterministic non-applicability with reverse trigger: `SKIP`.
- Missing map, unknown semantic, invalid identity or incomplete assertion coverage: `BLOCK`.
- Missing or stale execution evidence selects `RUN`; inconsistent claimed reuse is `BLOCK`.
- A registry entry alone is never `PASS`.
- A historical green check never satisfies current exact-head integration.

## 4. Migration stages

1. V1: current-main audit and call graph.
2. V2: produce the unified plan in shadow mode from the existing semantic planner.
3. V3: add evidence decision adapter and invalidation tests.
4. V4: make local, PR and release adapters consume the same plan ID.
5. V5: dual-run four representative changes and compare coverage/cost.

## 5. V5 comparison set

| Case | Required proof |
| --- | --- |
| single frontend component | same affected UI assertions, no backend ORM |
| single backend business module | owning module coverage, no unrelated modules |
| shared Contract V2 producer | L1 obligations plus affected L2/L3 consumers |
| CI tooling-only | governance owners only, no product runtime |

The comparison must report:

- false negatives;
- evidence reuse errors;
- unknown obligations;
- target/script execution counts;
- actual lane duration;
- unrelated checks executed.

## 6. Cutover conditions

Cutover is permitted only when:

- shadow and old planners have been dual-run on exact candidates;
- no affected assertion is lost;
- all unknown mappings are explicit;
- stale evidence is rejected;
- evidence reuse is independently verified;
- exact-head required CI remains authoritative;
- independent review approves the migration and rollback.

The plan preserves `environment_identity` from the semantic planner. Coverage
counts describe planned assertion mapping, never executed passes. Worktree mode
adds `dirty_worktree_sha256` from actual tracked diffs and untracked bytes/modes.

## R3 validation and stage boundary

The adapter verifies Check definition uniqueness before building membership sets;
ID type errors and duplicate definitions are BLOCK, not deduplication. Required
layers must have obligations, non-applicable layers require explicit reason and
reverse trigger, and blocked/unknown/duplicate/malformed dispositions are BLOCK.
The compatibility and unified outputs share one `plan_from_git()` call.

Local, PR and Release currently differ in identity, not semantic scope. V4 must
define stage-required checks and permitted cross-stage reuse; V2 does not claim
three executor channels have converged. V3 evidence identity and V5 measured
dual-run/independent acceptance remain pending.

R4 additionally requires the complete L1/L2/L3 disposition set and independently
reconciles obligation IDs, sources and assertion coverage against change facts
and the existing selected-check registry. L4 is not a mandatory disposition.
Graph/Source/Unified outputs are staged until all adapter and candidate identity
checks pass; failure preserves prior formal outputs. The command exit status
remains mandatory because separate files are not a crash-atomic transaction.

R5 adds `status=no_changes` for the real planner's empty result, contingent on
independent empty Git scope, empty facts/obligations/checks/decisions, zero
coverage counts and complete N/A layers. This status proves no applicable change,
not executed tests. Every nonempty fact needs an obligation or an explicit
source-owned N/A disposition with reason and reverse condition; unknown or
unexplained facts block even in an otherwise covered mixed plan.
