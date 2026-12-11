# Payment funding advisory contract

Base `499baf289a342cd154ef308b547dcf7c2da7df02`. Current work is P1 in the backend worktree. The request, preparation check, and native action confirmation share the payment funding authority and fidelity of its published reasons. There is no schema or stored data change. The implementation takes effect with the backend code load and reverts with the owning commit.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Native workflow action checks and `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Extra ORM, real tenant writes, frontend and deployment | Separate acceptance authorization | Excluded |

The product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with obligations `database_installation` and `installed_facts_to_generated_contract`.
