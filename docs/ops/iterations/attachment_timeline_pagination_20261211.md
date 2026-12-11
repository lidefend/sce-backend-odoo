# Attachment timeline pagination

Base `a2259683168a31c9af8a125befe935117b6d24c8`. The frontend reproduced two pages of an unchanged four-attachment payment timeline as `[9,8]` and `[8,7]`. The query selected its prefix by ID before the final chronological order.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | Timeline, assembly, lifecycle and `make ci.local.iteration` | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Qualification of exact main after integration | Excluded for PR |
| Browser, extra ORM, persistent writes and deployment | Independent terminal and release scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`, with obligations `database_installation` and `installed_facts_to_generated_contract`.

The attachment query selects the latest candidates before truncation. The published order uses creation time, falls back to write time for legacy rows without a creation date, and resolves equal times by descending attachment ID.

The form advertises `actionContract.surfacePolicies.attachment_timeline_paging`. An attachment-only response with more rows provides `paging.next_attachment_page_anchor` alongside `paging.next_offset`. A consumer sends both on the next read. The handler compares the authorized prefix in the current request against the anchor and returns HTTP 409 with `ATTACHMENT_PAGE_CHANGED` if the consumed prefix has changed. The consumer restarts at offset zero. The remaining tail is read live when the prefix is unchanged. Requests that only send the original offset keep live offset pagination.

The installed payment test covers rows whose IDs disagree with creation order, a legacy row tied with a dated row, two complete pages, and a same-count change that invalidates continuation. Frontend use of the anchor and exact-version pairing remain independent.
