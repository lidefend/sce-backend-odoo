# SystemInit Contract Integrity Backlog

These items are ordered by dependency. No item authorizes field removal by itself.
The implementation evidence below closes the SystemInit contract-integrity plan;
owner review is still required before merge.

| ID | Priority | Work | Status | Evidence |
| --- | --- | --- | --- | --- |
| SI-01 | P0 | Choose one formal SystemInit envelope schema source and define unknown-field policy | passed | `contracts/schemas/system-init.yaml`; `verify.system_init.contract.schema.guard` |
| SI-02 | P0 | Align/generate `AppInitResponse` from the selected schema | passed | Generated TypeScript carrier and nested binding checks |
| SI-03 | P0 | Add one runtime response decoder that composes existing local decoders | passed | `frontend/apps/web/src/app/systemInitContract.ts`; frontend contract tests |
| SI-04 | P0 | Encode boot/preload/debug and user/HUD conditional requirements | passed | Schema `allOf` mode rules and combined Debug+HUD tests |
| SI-05 | P1 | Resolve preload and the debug governance delivery chain | passed | Debug `startup_inspect.scene_governance` assignment and retired top-level preload carrier |
| SI-06 | P1 | Resolve the scene version carrier | passed | Session reads `result.version.scene_version` |
| SI-07 | P1 | Classify fields without a current Web consumer | passed | Schema lifecycle and backend-only/extension dispositions |
| SI-08 | P1 | Add a producer-consumer field registry and consistency guard | passed | `x-sce-client-consumers` and executable consumer evidence |
| SI-09 | P1 | Add final backend response validation and frontend decode failure tests | passed | `SystemInitHandler` final validation and decoder tests |
| SI-10 | P2 | Assess cache identity and incremental update | passed | Route-authority ORM cache binds database, user, company, allowed companies, product context and principal group signature; no incremental startup patch is implemented |
| SI-11 | P1 | Define Route Authority migration by actual consumers | passed | `route_authority_field_layering_v1.json`; `verify.system_init.contract.closure.guard` |
| SI-12 | P1 | Separate Scenario Surface compile inputs from user response carriers | passed | Compiler nav retention, user projection removal, non-user retention and frontend `tree.centers` guards |

## SI-01 acceptance

- Every observed and conditional field is declared or explicitly excluded.
- Requiredness, nullability, defaults and unknown-field behavior are explicit.
- The schema has a live validation entrypoint.

## SI-03 acceptance

- Unknown top-level fields fail closed according to the declared policy.
- Missing required fields fail before the session store mutates state.
- Existing `normalizeRecordContext`, Scenario Surface and partial capability
  handling become sub-decoders rather than competing contract authorities.

## SI-05 acceptance

- Choose one canonical delivery path for debug `scene_governance`.
- If retained, the backend carries it at the declared path, the store assigns
  from that exact path and an end-to-end Guard proves producer → transport →
  store → UI.
- If retired, remove or explicitly retire the producer, store state and UI read
  sites without leaving a false consumer claim.
- Resolve whether `preload` should be a declared field, a debug-only carrier or
  a removed producer branch.

## SI-08 acceptance

- Every formal field maps to a producer, authority, consumer and lifecycle.
- A declared field without a consumer is either documented as externally consumed
  or reported.
- A consumed field without a declaration fails the guard.
