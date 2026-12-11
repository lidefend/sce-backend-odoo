# Native relation search controls

Base `e7ee8de0d76cf32db37274037511e3019123651e`. P0 authorized relation search projection and read execution. L0 verifies the current SHA and write scope. L1 covers parser and transport regressions. L2 runs the sole installed product fact selector for the generated relation search controls. The selector includes installation and installed fact reconciliation. Existing installed XML business facts remain authoritative.

| Responsibility | Scope | Status |
| --- | --- | --- |
| local_targeted | API, schema, assembly and sole installed product fact selector | Required |
| remote_integration | Four required checks at exact PR HEAD and main base | Required |
| scheduled_release | Exact main release qualification | Excluded for PR |
| Extra ORM, persistent writes, browser matrix and deployment | Separate acceptance scope | Excluded |

The sole product ORM selector is `TestScenarioDirectInitialization.test_installed_database_facts_match_contract`. Evidence obligations are `database_installation` and `installed_facts_to_generated_contract`.

The final form node publishes `fieldInfo.relation_entry.search_dialog.execution` for its authorized native occurrence. The authorized relation action supplies its configured Search View, with the target model's default Search View used for occurrences without a configured action Search View. The digest identifies the current view. An empty facets array means the view declares no search panel dimensions. An unavailable control includes a reason code. Grouped, expanded, hierarchical, unlimited and additional-domain search panel dimensions currently report `RELATION_SEARCH_FACET_UNSUPPORTED`.

Send `source` and `view_token` from the declaration as `api.data/list`'s `relation_search` object. Use `filters` as an array of `{id, periods?}`, `group_by` as one declared grouping ID, `facets` as an array of dimension IDs whose values are requested, and `facet_values` as a map of selected values keyed by dimension ID. These selection keys are optional. Native adjacent filters are ORed within each group. The groups, facet selections and relation restriction are ANDed with the remaining list conditions and server-side business scope. The backend evaluates dates in the authenticated user's timezone and responds to outdated view identities with `RELATION_SEARCH_CHANGED`. Where the source needs unavailable draft fields, the query returns `RELATION_DRAFT_CONTEXT_REQUIRED`.

The existing list response supplies `group_summary`, `grouped_rows`, and `group_paging`. The server keeps the raw group domains private. Request more group rows with `group_page_offsets` keyed by the returned group key. `relation_facets` contains the requested dimensions. An available dimension supplies `values` with `id`, `label` and, when declared, `count` within the effective filtered candidate set. Unavailable dimensions supply `reason_code`.

The installed project customer occurrence verifies the generated controls, active filter intersection, native filter combination, group field and scope rejection. Offline tests cover date boundaries, unsupported dimensions, facet selections and propagation of the effective domain into the counting call. Native files determine the search controls and the authority replay uses the current authenticated actor.

The initial installed probe used default model-level search facts and exposed selection of the unrelated blacklist Search View. The candidate now uses the active relation action’s configured Search View. The fact assertion derives preset and group identities from that installed source (PIT-017).

Independent review identified a field-context mismatch, hidden search-panel dimensions, mixed filter and grouping boundaries, and stale assembled create responses. The same native field context now drives publication and execution. Hidden dimensions stay absent, supported dimensions honor their native limit, group controls delimit preset groups, and the handler rebuilds relation controls on a create reload while retaining source caching.
