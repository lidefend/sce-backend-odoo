# FORM-AND-RELATION-CONTRACT-CLOSURE P0-C

P0 owns the versioned write receipt and its policy. The exact base is `79c408ab744f34e1bcba0c6a19715157777c09d4`. The existing installed project ledger action provides a generated contract witness. This batch affects form and collection writes using the published version policy. Rollback reverts the protected integration commit and requires a matching consumer version.

| Layer | Responsibility |
| --- | --- |
| L0 | Required exact base, candidate scope and clean publication identity |
| L1 | Required API projection and boundary tests, Schema, assembler and lifecycle checks |
| L2–L3 | Required `verify.product.fact_closure.orm` selecting exactly `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with both product obligations |
| L4 | Excluded for this backend candidate, paired frontend behavior is verified separately |
| L5 | Required independent review and four PR checks on the exact HEAD and current base |
| Scheduled main | Excluded from this PR, publication qualification belongs to scheduled mainline CI |

Full Quick, further ORM selection, native permission matrices, persistent environment writes and deployment are outside this batch.

## Consumer handoff

Form writes declare the receipt at `runtimeContract.recordVersionPolicy.receipt.field_results`. Collection field actions carry the same declaration in their own `version_policy`. When `record_status` is `available`, pair every `field_results` item with the corresponding position in `return_fields`. Repeated inputs retain their positions. A result with `status: available` has a value in `record`, including false and null values. The server includes the record ID as identity even if it was absent from `return_fields`.

An omitted result reports `unavailable` when the field identity or read access is unavailable. Unknown fields and fields protected by access controls yield the same result. The result omits the field name and value. A result of `not_projected` confirms the field was readable but absent from the authorized output. The consumer can use the reason to decide whether a scoped read is appropriate. When the entire record is unavailable, `record_status` carries that state and both `record` and `field_results` are absent.

## Validation

The API lane exercised 56 tests. The same authorized response is checked through both versioned form and collection writes. The projection tests cover repeated positions, false values, absent readable fields, hidden and unknown fields, an unexpected native read projection, records leaving scope, and native access denial. Schema, assembler, runtime and lifecycle checks passed. The unique product fact gate verifies the installed project ledger favorite declaration against the actual assembled receipt policy. Exact selector evidence and original execution logs are recorded in the active run.
