# P0-F3 Attachment upload parent write receipt

Base `781c2ad1773ec998a43c50664b7c2f9289f89f24`. The Web closeout reproduced a parent record write during attachment upload without a corresponding version receipt. The backend owns the distinction between attachment-only creation and a parent write.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | API and assembler checks plus `make ci.local.iteration` | Required |
| remote_integration | Four required checks on the exact backend PR HEAD and main base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Browser, extra ORM selectors, persistent writes and deployment | Independent integration and release scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with both `database_installation` and `installed_facts_to_generated_contract`.

Form contracts publish `actionContract.surfacePolicies.attachment_upload_parent_write`. An upload either creates only the attachment, also links the native parent field, or links a versioned parent field. The versioned case takes the same scope, `if_match` and `return_fields` as the parent record write. Upload and link occur after the row-version comparison inside one savepoint. `data.parent_record` includes the declared effect and, for versioned links, the authorized write projection and resulting version.

The product fact test uses an installed payment application and exercises the file handler, the parent read, and a stale retry. The original test probe used one transaction timestamp both to create and update the fixture. Following PIT-017, the fixture now starts with an explicit older parent timestamp so the test detects a link-table-only mutation without changing the production version mechanism. Timeline pagination, deletion, and field-role attachment projections remain separately tracked.
