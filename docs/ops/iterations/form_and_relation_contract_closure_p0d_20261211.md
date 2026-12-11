# FORM-AND-RELATION-CONTRACT-CLOSURE P0-D

P0 owns the batch execution receipt, scoped failure snapshot and read-only pagination. Base `ea69ddafa1ee77225282076fdf2ed437a42e1bb6`. The change affects `api.data.batch` and the collection surface contract. Release requires a matching frontend and a selected module upgrade for the result table. Rollback restores the prior paired candidate.

| Layer | Responsibility |
| --- | --- |
| L0 | Exact base, candidate scope and clean publication identity |
| L1 | Batch API and idempotency regression tests, Schema, assembler and lifecycle checks |
| L2–L3 | Only `verify.product.fact_closure.orm` selecting `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with installation and generated fact alignment |
| L4 | Excluded from this backend candidate, paired frontend behavior is verified separately |
| L5 | Independent review and all four required PR checks on the exact HEAD and current base |
| Scheduled main | Excluded from this PR, publication qualification belongs to scheduled mainline CI |

## Consumer handoff

`actionContract.surfacePolicies.batch_failure_results` declares the result protocol. Execute the selection through `api.data.batch` with a stable idempotency key. The receipt carries `batch_id`, `expires_at`, `succeeded` and `failed`. A replay yields the same committed batch identity. Batch details expire 24 hours after completion and are subsequently cleared by the regular Odoo cleanup mechanism. The batch receipt stays in the same private model for authenticated replay. The generic idempotency record holds an internal reference instead of the batch identity and counts.

Use `batch.result.query` with `op=read`, the model, batch ID and the same company and business scope. Begin without a cursor and use `next_cursor` with the same page limit. A null cursor ends traversal. Result rows keep the original submitted order. A row with `BATCH_ROW_UNAVAILABLE` has a null ID and carries no private details. An expired, unknown or unauthorized batch returns the same unavailable response. `op=export_csv` on the result query produces an export from the same authorized projection.

## Validation

The execution boundary and idempotency checks executed 115 tests. The focused batch tests cover receipt replay, savepoint rollback when snapshot persistence fails, scoped paging, cursor tampering, current-record redaction, and snapshot identity and expiry filters. Contract Schema, assembler and lifecycle checks passed. The optional legacy list batch closure guard failed on the unmodified base because it expects direct ACL calls in handlers that already delegate access to the native operation proxy. The execution boundary checks exercise that proxy. No verification path was reclassified to bypass the planner. The initial execution guard rejected a projection intent in the generic native-write namespace. The result query now has its own namespace. An earlier diagnostic reported a test count of 80 for the failed guard execution. Its original log records 92 collected tests before the static guard failure. The final count comes from the successful execution logs.
