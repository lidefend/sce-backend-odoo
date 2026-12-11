# FORM-AND-RELATION-CONTRACT-CLOSURE P0-B

- Base: `b34affe4a33adc3d033cb6244e51cb190c2fdac4`
- Owner: P0 `smart_core`, standard collection field action and versioned execution.
- Impact: list declaration for a registered writable Boolean field, targeted read, atomic write, and scoped receipt. P1 provides the existing native favorite registration.
- Scope and identity: see the active run. Candidate is dirty during iteration.
- Rollback: revert the protected integration commit. No persistent database migration is required.

| Layer | Responsibility |
| --- | --- |
| L0 | Required, exact base, scope, and clean publish identity |
| L1 | Required, affected API tests, Schema, lifecycle, and assembled cache input guard |
| L2–L3 | Required, only `verify.product.fact_closure.orm`, covering `database_installation` and `installed_facts_to_generated_contract` |
| L4 | Excluded, backend-only candidate, no frontend changes or browser matrix |
| L5 | Required, independent review and exact PR HEAD versus current base required checks |
| Scheduled main | Excluded from this candidate, mainline release qualification belongs to the scheduled lane |

No full Quick, additional ORM selector, native permission matrix, persistent DB mutation, deployment, or frontend pairing is in this backend batch.

## Consumer handoff

Read the field action from `actionContract.surfacePolicies.collection_field_actions`. The project ledger's installed `boolean_favorite` occurrence supplies the field. Use the same company and business scope as the collection. The action's read request carries the declared fields, the row ID, and `field_action` set to the declared field. The response supplies the current value and token at the same row revision. The executor checks native read and write access before issuing that baseline.

Write the same row with `field_action`, a single Boolean in `vals`, the token in `if_match`, and the declared `return_fields`. The existing atomic comparison and write produce the new `record_version`, `record_status`, and the authorized `record` when available. A 409 requires another scoped read.

## Local evidence

- 54 affected API tests passed, including scoped read and write, permission denial, field mismatch and stale version. The initial execution had a test assertion that read the wrong error-envelope key. The corrected assertion passed under the existing handler envelope. Original logs: `.runtime/form-relation-p0b-api.log` and `.runtime/form-relation-p0b-api-retry.log`.
- 11 API import tests passed on the shared handler. Schema (four examples), assembler, runtime and lifecycle guards passed.
- `make ci.local.iteration` ran exactly one test using `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. It installed the affected modules, compared the effective project ledger favorite column with the published action, and reported both product obligations. The attempt database was absent after cleanup. Source identity and selector are recorded in `.runtime/test-baseline/1796979614876871673/receipt.json`.
- Exact-head PR integration and separate frontend pairing are tracked after publication.
