# FORM-AND-RELATION-CONTRACT-CLOSURE P0-E1

P0 owns native import identity, durable claims and scoped replay. The baseline is `92615a2f4dea1c6f21d585e13c00385d000f9e60`. The change affects collection import and the private result column on the existing idempotency model. The release must coordinate the frontend contract and a selected `smart_core` upgrade.

| Layer | Responsibility |
| --- | --- |
| L0 | Exact mainline base, candidate scope and clean publication identity |
| L1 | Native import and shared idempotency tests, Schema, assembler and lifecycle checks |
| L2–L3 | Only `verify.product.fact_closure.orm` selecting `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with installation and generated fact alignment |
| L4 | Excluded from this backend candidate, paired frontend behavior is verified separately |
| L5 | Independent review and four required PR checks on the exact HEAD and current base |
| Scheduled main | Excluded from this PR, release qualification belongs to scheduled mainline CI |

## Consumer handoff

The collection policy is at `actionContract.surfacePolicies.import_idempotency`. The native import describe response carries the same `idempotency_policy`. Generate and retain an `import:v2:` key for each intended execution. The key is scoped to the actor and effective company. Within that scope, the file digest and parser format, resolved column mapping, parser options, model, operation and effective native/business context determine whether delivery is a replay or a conflict. A key in flight returns `IDEMPOTENCY_IN_FLIGHT`.

On commit or replay, `imported_count` is the original committed count. A restricted receipt contains only IDs still readable in the original business scope and may have fewer IDs than the count. Preview rows and native diagnostics are outside the persisted receipt. Failed executions release their claim. Describe, inspect and validate leave the execution key unclaimed. The outer savepoint also rolls back ancillary native mapping changes during validation. [Odoo 17 native import implementation](https://raw.githubusercontent.com/odoo/odoo/17.0/addons/base_import/models/base_import.py)

## Cutover and rollback

Drain existing import writers before deploying the paired candidate. Reconcile outstanding old-key submissions before issuing a new key. Old audit entries lack the complete request identity and cannot be treated as authoritative receipts. The server requires the new key namespace for execution. An unresolved submission keeps its original key while the active version is available. An operational rollback must pause imports until pending executions are reconciled and retain the new idempotency rows.

## Validation

43 tests cover the import and shared idempotency surfaces. They check effective options, source content, mappings, keys and scope, protected receipt storage, read access after a replay, database claim collision handling and failure rollback. The assembler initially detected a stale cache-input digest after the policy was refined. Its digest was refreshed for the already-bumped cache version and checked again. The unique product gate verifies the shared receipt column and actual collection contract after installation.
