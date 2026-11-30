# Native collection row record-entry contract repair

## Identity

- Baseline: `d767c0b05eea76ffd973f2a55ae9a8a253e6a8ce`
- Formal Product Layer: P0 platform kernel product
- Module: `smart_core`

## Observed blocker

After the Kanban title contract was repaired, `demo_full` opened the project
Kanban successfully. Clicking a project then stopped with:

```text
actionContract.actionRuleList.action.open_form.target.record_entry
```

The request already declared `action_id=676` and `menu_id=473`.

## Why the existing gates did not catch it

The failure spans several contracts, but no existing layer owned the complete
cross-field promise:

| Layer | Existing fact | Why this defect escaped |
| --- | --- | --- |
| Backend producer | Page action/menu facts were present | `_complete_native_row_record_entry()` only read `nativeActionContract.identity`; the scene-driven source shape has page action facts but no `nativeActionContract`. |
| Final delivery | `primary_field` and row actions were independently valid | No final backend check required a Kanban title to be renderable or a native form row-open action to contain a complete `record_entry`. |
| JSON Schema | `listProfile` used permissive `additionalProperties`; action `target` was an unconstrained object | A missing `primary_field`, `record_entry: null`, or incomplete row target remained schema-valid. |
| TypeScript decoder | It strictly decoded keys that were present | It did not require `primary_field` for Kanban or require `record_entry` when `page.row` opened a form, so failure moved to the first row click. |
| Focused tests | Native occurrence and action tests existed | The passing row-target cases carried `nativeActionContract`; no case exercised the scene source shape with page action/menu facts only. |
| Cache guard | Cache version and input fingerprints were enforced | It proved whether a cached contract could be stale, not whether the assembled contract was semantically executable. |
| Browser walkthrough | First complete user journey | It was the first gate to consume the combined page + click path, so it exposed the missing cross-field proof rather than a missing UI behavior. |

Structurally valid JSON was therefore mistaken for a complete product promise.
The consumer correctly stopped; the missing guarantee belonged to the backend
contract producer and its final delivery gate.

## Backend-first repair

1. `_complete_native_row_record_entry()` now resolves model/action/menu from the
   page action facts already present on the scene-driven source, publishing a
   complete `${id}` record entry. Frontend route synthesis remains prohibited.
2. `validate_contract_v2_delivery_requirements()` owns cross-field delivery
   obligations:
   - Kanban requires `primary_field`, membership in projected columns, and a
     renderable field descriptor.
   - Native `page.row` form-open actions require model, row identity, intent and
     write authority; action/menu IDs are validated when present.
3. The backend calls this validator after trimming and before the assembled
   cache write. The runtime seal performs the same proof for fresh, cached and
   scene deliveries. An incomplete contract cannot be promised to a client.
4. JSON Schema and the TypeScript decoder enforce the same declarations as
   defense in depth. The frontend still has no authority to repair or infer the
   missing facts.
5. The verification-lane planner now accepts a declared covering target for its
   owned subcheck. Previously, declaring `verify.verification.lane_coverage`
   still left `audit.verification.lane_coverage.check` unregistered.

## Release criterion

For delivery qualification, backend runtime contracts must be generated per
configured default product role and pass the same integrity checks before any
presentation verdict is considered. Presentation can prove consumption; it
cannot establish or compensate for backend contract completeness.

## Verification

- `verify.unified_page_contract.v2.schema`: PASS, 11 tests.
- `verify.unified_page_contract.v2.assembler`: PASS, source matrix 4.
- Delivery requirement unit suite: PASS, 6 tests.
- `test_ui_contract_v2_boundaries.py`: PASS, 178 tests.
- `verify.frontend.contract_v2_occurrence_authority.unit`: PASS, including 3
  defensive decoder cases.
- `verify.backend.contract_lifecycle.authority`: PASS at L4, 8/8 dimensions.
- Contract lifecycle/schema declaration sync: PASS, schema SHA
  `8ef6dd72935d`.
- `verify.frontend.contract_fidelity.plan.unit`: PASS, 44 tests.
- `verify.form_structure_authority_unification.unit`: PASS, 267 tests.
- `make ci.local.iteration` reached the frontend lint lane after all preceding
  affected gates passed. The local worktree dependency set lacks
  `vue-eslint-parser`, so that lane is `not_run + environment_defect`; remote
  exact-head CI remains required.

## Next delivery gate

Add a backend role-matrix contract qualification batch that enumerates the
product default roles, generates each configured runtime contract and applies
this validator plus action/target integrity checks. That matrix becomes a
release condition independent of browser presentation coverage.

## Direct product-suite recovery

The first merged prerequisite PR made the full direct product suite runnable.
That suite then exposed four open semantic families:

| Failure family | Classification | Closure |
| --- | --- | --- |
| Core-extension, daily-contract, settlement and ledger tests called removed `_dispatch_native_form_source` | Validation-tool/test debt | Updated to the current native source entrypoint with explicit `view_type=form`; 272 tests pass. |
| Business-role tests read toolbar actions from `row_actions` | Validation-tool/test debt | Read the native `header_buttons` region; all 48 business-role tests pass. |
| Native tree import declaration was parsed but not projected | Product contract gap | Parser now publishes `can_import`; assembler projects import through the shared collection capability rule. |
| Calendar/hierarchy row-open actions and model-only Kanban title were incomplete | Product contract gap | Backend now completes primary field and row `record_entry` from declared source/head/model rights. |

Verification after these repairs:

- Full `smart_construction_core` ORM module: PASS, 590 tests.
- `native_view_frontend_closure`: PASS, 4 tests.
- `business_role`: PASS, 48 tests.
- `core_extension_v2_finalize + uc4_native_lowcode`: PASS, 272 tests.
- Contract assembler guard: PASS with cache version v157.
- Frontend strict typecheck: PASS.
- `make ci.local.iteration`: all affected backend product, contract and frontend
  static targets PASS; the only remaining local blocker is the shared
  `node_modules` dependency layout missing `vue-eslint-parser`.

## Exact-head remote qualification and base refresh

PR #1078 at
`700c76b434ad4812729ae17517f2727808a50518`
completed the full remote product qualification with no failure:

- `frontend_release_gate`: PASS.
- `public_guard`: PASS.
- `professional_quality_gate`: PASS.
- `merge_policy_gate`: PASS.
- `backend_impact_suite` plan and all four shards: PASS.
- `backend_demo_suite`: PASS.
- `backend_acceptance_suite`: PASS.
- `professional_quality_checks`: PASS.

The governed merge preflight then blocked without changing `main` because the
GitHub PR still reported base
`d767c0b05eea76ffd973f2a55ae9a8a253e6a8ce`
while live `main` was
`e655325ec785f5987026c169194073ff9dfe699e`.
The candidate tree already contained the live-main commit. Revalidation is
required because the base binding gate correctly refuses stale PR metadata;
the remote results above cannot be inherited by the bookkeeping head.

The stale binding exposed a P4 merge-preflight defect rather than a product
defect. GitHub can retain the PR's submitted base after `main` advances. The
preflight now accepts that state only after proving both ancestry relations:

1. the submitted PR base is an ancestor of live `main`;
2. live `main` is an ancestor of the candidate HEAD.

It then retains the submitted SHA for audit and uses live `main` for impact and
evidence calculations. Either failed ancestry check remains a hard block. This
keeps the merge bound to the exact target it will actually use without allowing
an unsynchronized candidate.

The same rule is applied by the backend iteration receipt verifier, so both
preflight layers use one target-base fact instead of maintaining conflicting
stale-base checks.
