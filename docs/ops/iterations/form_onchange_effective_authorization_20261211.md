# Effective authorization in form onchange

Base `5c46398eefdff5dc756d03a8c8118fce2ba34784`. The independently reproduced failure is missing effective widget authorization when an original form occurrence unlocks. The backend applies the same native modifier and field policy verdict to data and widget status and keeps each occurrence's identity.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Onchange API, V2 status and assembly checks, plus `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Exact main release qualification | Excluded for PR |
| Extra ORM, persistent writes, frontend and deployment | Separate acceptance scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. Evidence obligations are `database_installation` and `installed_facts_to_generated_contract`.

The prior remote candidate’s installed product fact test passed. The owning offline validation fixture required the new authorization projection input after delivery validation (PIT-017). The fixture covers ordinary and onchange requests and confirms rejected contracts never reach authorization capture.
