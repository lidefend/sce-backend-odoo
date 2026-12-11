# Authorized related field read projection

Base `547ca51d93625a6242f007a4693fd5a5f8201b07`. The frontend reproduced missing tender attachment names and incomplete notification references. The native role relation and model-field declaration supply these read dependencies.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Data API and `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Browser, extra ORM, persistent writes and deployment | Independent terminal and release scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with obligations `database_installation` and `installed_facts_to_generated_contract`.

Attachment labels are returned under the existing `__display_values` map, keyed by the exact readable parent relation field. Regular reads, list results and grouped samples use the same label authority. Native reference fields can carry the companion declared by `referenceModelField` when the current principal may read that companion. For versioned reads both values are captured in the guarded read window. The parent scope, child attachment access and companion field access are enforced by the existing data API authority.
