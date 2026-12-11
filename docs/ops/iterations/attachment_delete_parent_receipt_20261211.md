# Attachment deletion and the parent record revision

Base `7fecbdd5ad33378dc46f7801b1f6bb9dbe171a47`. P0 versions deletion of an owned native relationship. L0 verifies the current SHA and write scope. L1 covers the handler, schema and declared inputs. L2 runs the sole installed configuration facts selector on the installed payment application.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Attachment handlers, schema, assembly and sole installed product fact selector | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Exact main release qualification | Excluded for PR |
| Extra ORM, persistent writes, browser matrix and deployment | Separate acceptance scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. Evidence obligations are `database_installation` and `installed_facts_to_generated_contract`.

`actionContract.surfacePolicies.attachment_delete_parent_write` describes the deletion intent and its possible effect on the parent. A versioned parent requires the current `if_match` and a nonempty `return_fields` list declared by the deletion policy. The declaration contains its own version binding for both edit and read-only forms. Confirmed direct attachment ownership and the parent business scope gate the operation. A linked attachment is explicitly removed from the native parent relation and physically deleted in the same savepoint. The response reports the new revision and authorized projection in `data.parent_record`. A direct attachment with no parent relationship write reports `effect=attachment_only`, retaining the current parent revision. Conflict and permission loss continue to require an authoritative reload before further versioned writes.

The installed payment selector checks an old token rejection, removal of the native link, the new revision and receipt, and a direct unattached row whose deletion does not advance the revision.

Frontend follow-up at `34f7adb868f622dc2e193d8be5ab344df771a171` reproduced the stable projection guard failure on main. The central policy projector now publishes timeline paging, upload and delete from the effective collaboration surface. The existing paging and upload declarations keep their published shapes. The stable projection guard checks the original producer boundary.

The independent review required coverage of native role attachment fields, preservation of award evidence and external native references, and agreement between the timeline and the parent write policy. The handler updates all direct parent attachment fields it is authorized to edit. A physical deletion with another native reference fails with `ATTACHMENT_IN_USE`. The timeline applies the same authorization and reference checks. The payment model uses its existing write-state rule to supply the attachment write verdict.

A subsequent review identified that ORM field domains can hide live Many2many associations. Authorization now starts with physical membership, verifies each native writable field, and confirms the unlink left no protected reference before the file is removed. The installed tender test masks an existing role association with its native field domain and confirms that the physical link stays intact.
