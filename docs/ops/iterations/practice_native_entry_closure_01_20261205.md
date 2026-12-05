# Practice Native Entry Closure 01

## Batch identity

- Goal: `PRACTICE-NATIVE-ENTRY-CLOSURE-01-20261205`
- Branch: `fix/practice-native-entry-closure-20261205`
- Baseline: `1439f8dfbd42afc84afb5e81609a2571168cad4c`
- Stage base: `2630e1b37`
- Layers: P0 scene navigation boundary and P1 project-initiation entry
- Standard: construction product standard

## Product result

Project initiation is an Odoo menu/action/view business entry, not a scene.
`workspace.home` remains a scene. Menu 379 and action 796 open the native project
form directly, and business navigation roots no longer depend on a project scene
registration.

## Required gates

| Gate | Requirement | State |
| --- | --- | --- |
| Architecture | Project scenes removed; menu/action direct; navigation root independent | pending |
| Contract | action refs, backend identities, confirmation and state labels preserved | pending |
| Practice user journey | create, reopen, submit, confirm, start, consistency readback | pending |
| Integration | clean exact HEAD, required CI, protected merge, clean release | pending |

## Reproduction evidence

- Preserved audit baseline: `2630e1b37`
- Practice project: `project.project` ID 1, company 10, manager 6
- Submit trace: `6a3258b6-6c15-4b38-92e4-5eecb3811847`
- Start trace: `39ca56b1-591d-4ca0-b8e8-61eee9c4bf6c`
- Final UI: 在建 / 立项已通过
- Final ORM: `in_progress` / `approved`

## Target-level incremental reuse

The first candidate runs exposed a validation-cost defect: changing one file in
the same dirty worktree invalidated the whole execution receipt, so testing one
corrected target re-executed every affected target.

The local executor now records:

- a content manifest for the candidate's changed paths;
- a mapped-input digest for each target;
- only the targets selected by paths whose content changed since that receipt.

Whole-candidate runtime identity and authority hashes remain execution-integrity
guards, but they no longer force a full target replay on the same candidate.
Changes during execution still block the receipt, and runtime readback or
verifier-authority changes still invalidate the dependent evidence.

Evidence:

- `verify.frontend.dev.incremental.unit`: 362 tests passed, including separate
  frontend, backend and governance invalidation cases.
- Full affected execution:
  `.runtime/frontend-dev-validation/executions/20261205T040140Z-1884994-43240397/receipt.json`
  passed with 17 executed and 21 reused targets.
- Unchanged rerun:
  `.runtime/frontend-dev-validation/executions/20261205T040600Z-1920787-717208473/receipt.json`
  passed with `executedTargetCount=0` and `reusedTargetCount=38`.
- Historical pitfall: `PIT-112`.

## Remote focused-plan mapping

The first PR 1143 backend plan stopped before sharding because the remote
focused planner did not yet declare the changed runtime inputs and product menu
configuration artifact. The business tests had not started.

The repair binds the changed runtime facts to their existing full test classes
through `backend_module_runtime_weights_v1.json`, allows deleted runtime inputs
only when the same independent audit covers them, and classifies
`config/product_menu_contract_v1.json` as a configuration artifact.

Evidence:

- `verify.ci.precise_selection.unit`: 217 tests passed.
- `verify.ci.path_ownership.unit`: 31 tests passed.
- Direct `backend_suite_plan.py --focused` replay for
  `1439f8df..d13c66d8` produced a three-module focused plan with three
  shards, seven included independent audits, and no unresolved runtime input.
- `core_extension.py` is executed through
  `TestCoreExtensionV2Finalize`; `core_extension_policy_maps.py` is executed
  through `TestQueryCapabilityNativeAcl`.
- Planner failures now report every runtime input that lacks independent-audit
  coverage, rather than hiding covered mechanism factors behind an empty
  diagnostic list.
- Historical pitfall: `PIT-113`.

The first final-HEAD remote run then exercised the general assembler cache
input guard even though local target selection had mapped `core_extension.py`
only to page-finalize checks. The changed extension is an assembled-contract
cache input, so the repair:

- re-pinned `ASSEMBLED_CACHE_INPUTS_SHA256` to
  `c0be3e73a3c11c0ca4a66ba78b6ef5a59876963ddab27e6506aa8f8dbd5ac6d4`;
- bumped `ASSEMBLED_CONTRACT_CACHE_VERSION` from `v189` to `v190`;
- added `verify.unified_page_contract.v2.assembler` to the local selector for
  `core_extension.py` and its focused test.
- bound `ui_contract_v2.py` to
  `TestUiContractV2RevalidationOrm`, so the remote planner runs the existing
  handler freshness proof before sharding.

Evidence:

- `verify.unified_page_contract.v2.assembler`: 57 tests passed and the guard
  accepted `sources=4`.
- `verify.frontend.dev.incremental.unit`: 362 tests passed.
- Final focused planner replay: three shards, eight included independent
  audits, and no unresolved runtime input.
- Historical pitfall: `PIT-009`.

## Non-goals

- No `workspace.home` redesign.
- No compatibility alias for project initiation.
- No normalizer workaround as the architecture fix.
- No unrelated scene migration in this batch.
- No merge or deployment before all four gates pass.
