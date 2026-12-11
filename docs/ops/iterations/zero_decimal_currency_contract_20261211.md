# Zero-decimal currency precision

Base `c3d7de59ffebe7535efd7f21995af6a4c3bd54ad`. The frontend reproduced a payment amount descriptor with `[16, 2]` while its currency declared zero decimal places. The assembler now treats native zero as a valid stored precision.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Monetary descriptor, assembler, cache guard and `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Browser, extra ORM, persistent writes and deployment | Independent terminal and release scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with obligations `database_installation` and `installed_facts_to_generated_contract`.
