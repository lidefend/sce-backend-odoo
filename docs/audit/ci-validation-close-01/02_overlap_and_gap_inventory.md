# V1 Overlap and Gap Inventory

## 1. Duplicate planning

| Finding | Evidence | Consequence |
| --- | --- | --- |
| Path ownership is consumed, but impact is reinterpreted separately | local target rules, backend planner, risk classifier | one path can imply different scopes in different lanes |
| Local and remote frontend use different selectors | local incremental rules vs remote risk lane | standard/full scope can drift from local selection |
| Backend shard planner recomputes focused scope and reuse | `backend_suite_plan.py` | planner correctness needs separate tests from impact analysis |
| Acceptance evolution selects suites independently | acceptance binding + readiness planner | a check can be selected by neither, one, or both layers |
| Registries list tests/guards but do not decide execution | coverage and guard registries | registration cannot prove execution |

## 2. Duplicate execution surface

The current execution graph contains 107 Make targets shared by local Quick and
professional backend verification. This is not automatically duplicate test
assertions, but it is duplicate executable surface that currently has no common
cross-lane plan and reuse authority.

Other high-overlap pairs:

- frontend PR / release: 66 shared targets;
- local Quick / frontend release: 27 shared targets;
- local Quick / frontend PR: 21 shared targets.

## 3. Evidence reuse gaps

There are multiple valid identity models:

- run/check input digest and log hash;
- backend execution plan and test receipt;
- Quick exact-tree and scan receipt;
- acceptance suite input/adapter evidence;
- frontend release artifact provenance.

They do not share:

- one plan ID;
- one obligation graph;
- one decision record;
- one SKIP reason vocabulary;
- one cross-lane invalidation statement.

This makes correct reuse possible only inside each subsystem and leaves
cross-lane duplication unresolved.

## 4. Unknown and long-tail boundaries

- 640 Make targets are not referenced.
- 92 repository scripts have no reference.
- 1,166 lifecycle entries are manual/non-gate dispatch.
- 168 are file-reference-only.
- 83 are orphan lifecycle entries.

These entries are neither proof nor automatic exemption. They must remain
outside merge evidence until an executor and evidence adapter are declared.

## 5. Existing shadow planner status

The semantic shadow planner passes its 13-case matrix:

- false negative: 0;
- evidence reuse error: 0;
- obligation coverage: 1.0;
- unexpected unknown obligations: 0.

Cutover is still blocked by:

- required-gate dual-run not approved;
- independent cutover review not approved.

The convergence PR should therefore make the shadow planner the source of the
plan, then use adapters to compare migration scope before replacing old gates.
