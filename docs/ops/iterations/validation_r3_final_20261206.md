# Validation R3 Final Closure (2026-12-06)

Status: verification_pending
Layer: P4 validation governance

## Objective

Close the field semantics, module execution, Release L3 evidence and selector
routing gaps identified after #1148, and repair the main push regression caused
by `backend_closure_required` being empty outside pull requests.

## Boundary

- No Odoo platform mechanism regression suite.
- No full module ORM as a substitute for product assertions.
- No Scene or Contract V2 product semantic change.
- No merge or deployment until clean exact-head checks pass.

## Implemented

- Native field deltas map positional Odoo arguments, including labels,
  `One2many.inverse_name`, `Selection`, and `Many2many` table arguments.
  Unknown, conflicting, or dynamic positional semantics block.
- Native field execution is grouped by the real owning module. The test module
  is `smart_core`; the installation template is the affected module.
- Release L3 evidence reparses the actual Odoo execution log and binds HEAD,
  database, cases, count, Receipt hash, and execution-log hash.
- Release assertion tokens are checked inside the declared test method body.
- The responsibility matrix now carries a real routing fixture and executable
  obligation target for each of the nine product responsibilities.
- Configuration and field execution save the local-test Receipt and real Odoo
  execution log; wrapper output is not used as test evidence.
- Main push/schedule/dispatch allow an empty backend closure output while PRs
  still require an explicit `true` or `false`.

## Local evidence

| Check | Result |
| --- | --- |
| `make verify.contract.mechanism_impact.unit` | 19 tests PASS |
| `make verify.release.business_completion.unit` | 4 tests PASS |
| `make verify.owned_logic_validation.unit` | 7 tests PASS |
| `make verify.test.coverage.registry` | 21 tests PASS; all declared tags dispositioned |
| `make verify.ci.workflow.contract` | PASS |
| `make verify.ci.scheduled_gates` | PASS |
| `make verify.ci.main_full_release.unit` | 6 evidence tests PASS |
| Configuration fact, real installed database | 2 tests PASS; database `sc_test_bb60bf7160ce_a947fa7baf29`; Receipt/log hash equal |
| Native field projection, real installed database | 1 test PASS; database `sc_test_bb60bf7160ce_467f41cf0cac`; Receipt/log hash equal |
| smart_core native alignment after Scene envelope fix | 81 tests PASS |
| Release L3 four business obligations | 4 tests PASS in dirty worktree; evidence correctly rejected pending clean commit |
| `make ci.local.iteration` | PASS; 21 targets executed, 1 reused; changed tests 109 |
| Clean Release L3 at `c9432ad37` | 4 tests PASS; database `sc_test_bb60bf7160ce_88da8df45c55`; Receipt/log/database identities match |

The temporary configuration and field mutations used for the two special
real-database probes were restored; neither product file remains modified.

## Current main state

At main `2a579b92f078963cd013865a46f4f670b09348de`:

| Workflow | Exact result |
| --- | --- |
| `public_guard` | success |
| `frontend_release_gate` | success |
| `professional_quality_gate` | failure at `Enforce complete backend closure` |
| `merge_policy_gate` | failure linked to the failed professional fact workflow |

The professional failure is the empty push output regression fixed in this
branch. `merge_policy_gate` is not an independent product failure.

## Remaining closure

- Commit the final documentation and run-state update.
- Rerun Release L3 from the final clean HEAD and verify all evidence hashes.
- Publish an independent P4 PR and accept only checks bound to its exact HEAD.
- Merge the P4 PR to repair main, then return to user-experience acceptance.
