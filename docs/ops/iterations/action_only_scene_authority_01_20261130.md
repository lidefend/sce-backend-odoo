# Action-only scene record authority

## Scope

- Original baseline main: `5e6e7d2737b8734df2c74cc2f1d7569cc5713a31`
- Rebased candidate base: `9a2a477591ebfc0ccb5512ac9c015bf5a0b9aa55`
- Branch: `fix/action-only-scene-authority-20261130`
- Formal Product Layer: P0 platform kernel product
- Layer Target: Execute-button contract authority and action-only route provenance
- Module: `smart_core`

## Current evidence

Opening `project.task/156` from canonical `/s/task.center` succeeds. Submitting
the record then returns:

```text
ACTION_CONTRACT_AUTHORITY_MISSING
```

The execute request carries `action_id=358`, exact button identity and source
widget identity, but no `menu_id`, `relation_origin` or `work_item_origin`.
The current authority adapter treats the missing menu as no route provenance and
exits before fresh action-contract validation.

## Intended correction

When an object action carries an action id but no menu, revalidate that action
against current runtime route authority. Accept only an allowed action-only
route whose returned action identity matches the request. Then continue through
the existing fresh contract, record ACL/rule and exact button/status checks.

Collection execution remains menu-required. No synthetic menu or scenario
enablement is introduced.

## Validation responsibility

| Gate | State | Reason |
| --- | --- | --- |
| exact base/head identity | required | Bind the repair to merged main and the exact candidate. |
| execute-button authority unit | required | Prove positive and negative action-only route cases. |
| owning module baseline | deferred_remote | Exact-head PR CI owns integration coverage. |
| runtime task submit | required | Verify the action reaches authoritative execution. |
| scheduled release | excluded | No release qualification is requested. |

## Exclusions

- permissions and record rules
- scenario enablement data
- QWeb/hierarchy parsing
- task workflow semantics
- database schema migration
- production deployment

## Current status

Implementation and focused validation are complete.

The menu-less action route now resolves `action_id=358` to the published
`CONTEXTUAL_ROUTE` for `project.task`; an invalid carrier menu remains denied.
Fresh Contract V2 replay now declares the same complete Web client capability
set used by the frontend, so page ribbon and page-block capabilities cannot be
silently dropped by the backend authority reader.

## Validation evidence

| Check | Result |
| --- | --- |
| `make verify.execute_button.authority.unit` | PASS, 42 tests |
| cross-stack client capability guard | PASS, 63 tests |
| contract fidelity plan guard | PASS, 44 tests |
| action-only scene ORM tests | PASS, 3 tests |
| task-center runtime journey to `execute_button` | PASS, reached `project.task.action_prepare_task` |
| restricted principal and initialization regression set | PASS, 6 tests |
| `verify.daily.permission_truth.capability.orm` | PASS, 101 tests |
| `make ci.local.iteration` | PASS, 24 targets, 18 test targets, 534 tests |
| `make ci.delivery.freeze.prepare` | PASS, generated evidence current |

The runtime journey then stopped on the genuine business guard
`TASK_GUARD_MISSING_FIELDS: work_id`. The current synthetic task has no WBS
association, and the `project.task` form contract does not publish `work_id`.
That is a separate P1 construction-product contract inconsistency, not a
missing action-only route authority. It is recorded for an independent P1
repair and is excluded from this P0 candidate.

The first incremental run also exposed a real P0 over-publication: an
action-only target could survive for a principal configured with
`deny_all_navigation`, and menu-backed initialization scenes synthesized a
duplicate internal action. The implementation now applies the principal action,
model and model-prefix blocklists before publishing an action-only target, and
only synthesizes the target action when the scene genuinely has no menu carrier.

Remote exact-head quality also required re-pinning the assembled Contract V2
cache identity after the backend capability declaration changed:
`ASSEMBLED_CONTRACT_CACHE_VERSION=v147` and
`ASSEMBLED_CACHE_INPUTS_SHA256=8bbad84b...c456` now bind the new assembly
inputs. `make verify.unified_page_contract.v2.assembler` passes after the
re-pin, and the Contract V2 fidelity source-evidence pin was refreshed with its
44-test guard passing.

Merge preflight also exposed a P4 evidence-classification defect: the close
tool treated the presence of conditionally skipped demo/acceptance workflow jobs
as proof that all backend lanes ran. Automatic closure now requires the three
exact-head plan artifacts; otherwise the governed receipt lane remains
mandatory.

Mainline advanced to `9a2a47759` while the first PR was under full backend
verification. The governed published-branch sync appended that exact main,
regenerated the allowed generated-report conflict, and moved the assembled
contract cache from main's v149 to v150 with digest
`9686f382748cf44fb745186b6d088d08d91725b69a90b9304ceb1526907560d5`.
The merged-base cross-stack guard also added the new `view.hierarchy.v1`
capability to the backend Web client replay and both shipped acceptance
requests.

After synchronization, `make ci.local.iteration` passed 34 affected targets
across frontend, backend, contract and governance layers.
