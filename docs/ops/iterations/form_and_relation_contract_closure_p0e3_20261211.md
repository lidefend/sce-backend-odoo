# P0-E3 Atomic relation quick creation

Base `db2cdbd8e72a6c70afcf32b32d2d503a9c3bc840`. P0 owns form-occurrence authorization, matching mechanics and transaction execution. Existing relation declarations and business scope supply the matching conditions and creation defaults.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Exact diff, affected API and contract checks through `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact backend PR HEAD and current target base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Browser, persistent writes and deployment | Frontend consumption and separate release scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract` with `database_installation` and `installed_facts_to_generated_contract` obligations.

The final form occurrence publishes `fieldInfo.relationQuickCreate`. It supplies the target and source required by `api.data` with `op=relation_quick_create` and a keyword. Execution reloads the authorized form, verifies its exact field occurrence, resolves native context and domain, and applies business scope. Draft-dependent rules return `RELATION_DRAFT_CONTEXT_REQUIRED`.

The default policy prefers one exact literal match and otherwise accepts one literal containing match. The contract tax model retains its percentage normalization and matches the exact rate within the creation company. Ambiguous or unreadable matches return the same conflict without a record identity. A successful result identifies an authorized record and whether it matched or was created.

A unique target-model fence row is updated inside the same savepoint as matching and creation. PostgreSQL rejects a stale repeatable-read snapshot, and the operation returns a retryable conflict. The fence covers concurrent requests through this operation, including different keywords with overlapping matches. A created record that fails final scope or read authorization rolls back with the fence.

## PR #1221 review follow-up

The assembler fingerprint now includes the P1 relation entry policy that supplies the tax quick-create defaults and domain. The sole installed product fact test uses the published daily-contract menu and verifies the native tax field locator, final matching strategy, source identity and creation company. It calls the installed API handler to verify that equivalent percentage inputs create and reuse one rate inside the isolated test transaction.

The initial probe exposed the missing scene identity on the native menu reload and the use of a synthetic draft ID in the nested ACL request. The runtime reload uses the existing scene resolver and submits the create render profile without a persisted record ID. The failure and recovery apply PIT-017 and PIT-028. Real PostgreSQL two-session acceptance remains a separate pre-enable check.
