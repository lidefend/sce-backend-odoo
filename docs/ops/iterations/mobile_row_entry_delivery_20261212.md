# Mobile collection record entry delivery

Base `c9b3cc453b7635185d1308fa4149d67ac72db913`. P0 reserves a slot for an existing available row record entry within the compact action limit. The native action and authorization are published before trimming. The wire schema, database schema and installed configuration require no migration. Reverting the commit restores the former trim behavior and cache identity.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Source and diff identity, affected assembly and compact projection, schema and action guards, installed product facts | Required |
| remote_integration | Four required checks on exact PR head and main base | Required |
| scheduled_release | Mainline release qualification | Excluded for PR |
| Additional ORM, terminal matrix and deployment | Separate acceptance scopes | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. Evidence obligations are `database_installation` and `installed_facts_to_generated_contract`.

Frontend `a4d8c21a3` recorded the exact production projector dropping the native row entry behind five other actions. The compact projection will preserve its budget and deliver the existing available row entry with the same target, status and dependency graph linkage.

The installed project entry exposed a second issue along the same row-opening path. The native action permission pass interpreted the projected navigation as a nameless object method. Row opening now uses read access only when the record target belongs to the same available native window action and page model. Explicit verdicts and unrelated actions retain their original authority.
