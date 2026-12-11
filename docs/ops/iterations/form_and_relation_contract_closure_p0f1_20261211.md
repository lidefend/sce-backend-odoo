# P0-F1 Relation field context

Base `57cfbba7e0a212759f1245e1fc4bf828aa63d170`. P0 native field context, read queries and child onchange. Installed product XML provides the input facts.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Current identity, affected API tests, schema and assembly, one product facts selector via `make ci.local.iteration` | Required |
| remote_integration | Four mandatory checks at exact PR HEAD and live main base | Required |
| scheduled_release | Qualification of main through scheduled CI | Excluded for PR |
| Browser, persistent writes and deployment | Exact frontend pairing and delivery are subsequent activities | Excluded |

Product ORM selector `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, obligations `database_installation` and `installed_facts_to_generated_contract`.

## Wire and execution

- A native relation occurrence publishes `fieldInfo.relationContext` with model, view ID, parent record ID, field and native locator. Record ID zero represents a new parent. The normalized widget descriptor carries resolved `context`. Each widget gets the result for its own occurrence.
- Candidate requests send the reference as `api.data/list` parameter `relation_context`. The backend loads the effective form as the current user, validates the parent record and scope, checks the field occurrence and target, resolves native facts and runs candidate reads under the resolved context. Contextual queries use the native model ordering. In Odoo 17, the customer mode orders by customer rank and retains other matching partners.
- Child initialization and onchange use the existing `api.onchange` handler and current native form. Where duplicate field occurrences differ, the child request supplies the published `locator`. The server resolves context from authorized parent and draft facts before applying defaults or running child onchange. An ambiguous occurrence, unresolved dependency or scope change fails closed.
- The frontend worktree retains ownership of passing the new reference and locator. The candidate backend includes no frontend edits.

The first installed-facts attempt reached the project form context assertions and exposed a test construction error at the candidate API call. The case now uses the installed intent handler's normal `run` entry point.

The next isolated ORM attempt collected one test and matched both evidence obligations. The runner rejected its receipt because this iteration record changed during execution. Source, verification inputs and documentation stay fixed across the repeated governed attempt. The rejected receipt remains linked to PIT-057.
