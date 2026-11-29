# Collaboration single-authority convergence

## Objective

C03 removes duplicate collaboration declarations from the form-surface carrier
and makes the frontend consume the runtime collaboration query contract.

## Scope

- `formStructureContract.surfaces` keeps region identity, content kind, source
  identity and the role-gated audit declaration.
- Duplicate surface capability flags are removed from producer, schema and
  decoder.
- Runtime collaboration remains the sole authority for chatter, attachments,
  audit query preference and timeline page size.
- Frontend timeline requests consume the declared intent, page size and
  `include_audit` value.

Excluded: timeline scope, four-view layout, action-contract migration, database
writes and deployment.

## Current identity

- Branch: `fix/collaboration-single-authority-20261129`
- Base: `21a0252c11e9f06e4623c20fd20febca31ab9b06`
- Stage: active dirty candidate.

## Validation plan

| Gate | State | Entry |
| --- | --- | --- |
| exact base/head identity | passed | `make agent.run.resume` |
| P0 surface projection | passed, 271 tests | `verify.form_structure_authority_unification.unit` |
| P1 real-model surface | passed, 4 tests | governed `local.test.test` ORM |
| Contract schema | passed, 9 tests | `verify.unified_page_contract.v2.schema` |
| Contract assembler | passed, 5 tests | `verify.unified_page_contract.v2.assembler` |
| Frontend collaboration | passed, 32 tests | `verify.frontend.professional_collaboration.unit` |
| Incremental planner | passed, 304 tests | `verify.frontend.dev.incremental.unit` |
| Frontend decision authority | passed, 21 tests; `unclassified=0` | `verify.frontend.decision_authority.unit` |
| frontend typecheck | passed | `verify.frontend.typecheck.strict` |
| affected local iteration | passed, 40 executed + 4 reused, 657 tests | `make ci.local.iteration` |
| generated evidence preparation | passed | `make ci.delivery.freeze.prepare` |
| exact-head remote integration | required | required PR CI |
| runtime/browser/deployment | excluded | no layout or deployment change |

## Findings and changes

- Surface projection emitted `timeline`, `remarks` and `attachments` flags that
  duplicated the runtime collaboration capability declaration. The flags are
  removed from the P1 hook, P0 normalizer, TS type/decoder and JSON Schema.
- The surface still owns region identity, title, role, content kind, source
  identity and the role-gated audit authorization.
- The frontend previously sent `include_audit: true` and no declared page size.
  Timeline requests now consume `intent`, `page_size` and `include_audit` from
  `runtimeContract.collaboration.timeline`; missing or malformed declarations
  fail closed.
- Follower, create, update and delete requests now carry the exact declared
  intent from the contract instead of restating a second API-side authority.
- The incremental planner now routes the existing professional collaboration
  guard and runtime files to their registered target.

## Evidence

- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/form_structure_authority_retry.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/form_structure_surface_orm.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/frontend_contract_retry.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/contract_basis_retry.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/typecheck_after_fallback.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/decision_authority_retry.log`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/ci_local_iteration_final.log`
- `.runtime/frontend-dev-validation/executions/20261129T071303Z-570782-144406514/receipt.json`
- `.runtime/agent-runs/COLLABORATION-SINGLE-AUTHORITY-20261129/freeze_prepare_final.log`

## Rollback

Revert the surface projection/schema change and frontend timeline consumption
together. No persisted data is changed.
