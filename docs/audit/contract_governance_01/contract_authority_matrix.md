# Contract authority matrix

`Unique authority` means the source that defines the product fact. Other rows are
projections or carriers and may not create a competing fact.

| Product fact | Unique authority | Projection producer | Actual frontend consumer | Other copies / derivation | Lifecycle | Invalidation condition |
| --- | --- | --- | --- | --- | --- | --- |
| User identity | Odoo user/company/group records plus platform duty declarations | `SystemInitIdentityPayload.build` | `session.user`; shell identity and role flows | `role_surface` derives role from the same groups | Request identity | User, group or company change; session invalid |
| Company and allowed scope | Odoo user company, allowed company context and product scope policy | `build_record_context_contract`; identity payload | session record context, company selector, every intent request context | `user.company_id`, `record_context.company_id`, route `principal_scope.company_id` | Request scope | Company membership/selection changes |
| Effective role | Role metadata plus native group membership XMLIDs | `IdentityResolver.build_role_surface` | session role surface, landing route and navigation filters | `role_surface_map` exposes all role metadata separately | Principal + request | Group/role metadata or selected provider changes |
| Capability authorization | `sc.capability.to_public_dict` or extension capability hook, then governance/authority filters | `load_capabilities_for_user`; `normalize_capabilities` | capability catalog, home actions, capability groups | `capability_groups` deep-copies every capability | Principal + release + context | Capability source, role, company, release or scope changes |
| Navigation tree | Effective delivery qualification plus native menu/action facts and role surface | `DeliveryEngine.build`; `NavigationContractCompiler.compile` | canonical sidebar and router | `navigation.nav` and Scene navigation are carriers, not independent authorities | Principal + release + context | Native menu/action/ACL, role, company, policy or publication changes |
| Route admission | `MenuService.build_route_authority`, then EffectiveDelivery merge/coalesce | `navigation.route_authority` | strict route decoder, canonical nav, router, backend validate intent | Six buckets split decisions; no frontend bucket merge is authoritative | Principal + request context | Identity, ACL, role declaration, publication, route constraint change |
| Scene registry | Current installed Odoo Scene declarations; exported snapshot only for explicit rollback or no current source | `SceneRuntimeOrchestrator`; `SceneNormalizer` | Scene registry, router, SceneView/ActionView | `scene_ready_contract` enriches/selects delivery rows but does not replace the inventory | Principal + release + company | Scene declaration, menu/action target or rollback source changes |
| Scene target | Native action/menu/model/view identity resolved for a Scene | `SceneNormalizer.resolve_targets`; Scene-ready builder target projection | SceneView, ActionView, ContractForm entry | `scenes[].target`, `scene_ready_contract.scenes[].meta.target`, `entry_target` | Scene + principal + company | Action/menu/view/model resolution or authorization changes |
| Page structure | Page/Scene declarations and P0 orchestration schema | `build_page_contracts`; UI contract V2 / Lite builders | pageContract decoder, page renderers, WorkbenchView | `workspace_home.page_orchestration` is a second page-like description | Page + role/company profile | Page source, role/company profile or contract version changes |
| Workspace-home business rows | Existing business facts, capabilities and Scene data projected for home | `build_workspace_home_contract` | `workspaceHomeRiskAlertRows`, object rows, metrics, text and home UI | Title/subtitle come from `page_contracts.home`; work tasks come from `my.work.summary` | Role/company/request | Business facts, capability state, role, company or home profile changes |
| Record context | Product context configuration plus Odoo company/record rules | `build_record_context_contract` | record selector and context query on requests | Same request context may appear in route admission | Request scope | Company, operation strategy or selected record changes |
| Contract V2 field semantics | Native model/view/action metadata projected through Contract V2 assembler | `assemble_unified_page_contract_v2` | strict V2 decoder, store and semantic renderer | Frontend generator maps semantic type to renderer; it does not redefine field facts | Page + record + principal + company | Model/view/action/config/version or record dependency changes |
| Contract V2 button/action status | Native action groups, ACL/record rules, field state and business guard | V2 action/status projection in assembler/handler | V2 status decoder and renderer | Disabled reason is the final projection; frontend must not recalculate authorization | Page + record + principal | Record state, user authority, config or action contract changes |
| Data and execution result | Odoo ORM/business service under `NativeOperationProxy` or native button execution | `api.data.*`, `api.onchange`, `execute_button` | contract form/action runtime | Contract declares intent; backend remains execution authority | Request + transaction | Record, user, company, action or business-state change |
| Contract lifecycle identity | Contract generation code + source facts + lifecycle seal | `seal_unified_page_contract`; cache version pins | V2 ETag/cache and decoder | SHA-256 verifies bytes; it does not replace source authority | Published/current response | Any declared source/tool input change, cache version change or source fact change |

## Derived-carrier conclusions

1. `capability_groups` is derived from `capabilities`. The current implementation
   embeds complete capability copies. The group is a valid presentation
   projection; the nested full objects are not a separate capability authority.
2. `navigation.nav` and `navigation.scenario_surface.nav` are both carriers of
   the same authorized tree. The current compiler copies the final nav into the
   Scenario Surface and the frontend consumes only `scenario_surface.tree.centers`.
3. `nav_meta.platform_release_gate` and
   `edition_runtime.diagnostics.platform_release_gate` are byte-identical
   projections of one release snapshot/gate result in the current sample.
   `navigation.meta.platform_release_gate` is a conditional third carrier and is
   absent here. No frontend `system.init` consumer of the duplicated copies was
   found; backend runtime probes do consume `nav_meta`.
4. `workspace_home` is not a second authority for page structure. Current Home
   title/subtitle and canonical orchestration are read from
   `page_contracts.home`; workspace data/text/risk/object facts are read from
   `workspace_home`. Any unused workspace orchestration must be audited with role
   consistency evidence before removal.
5. `scenes` and `scene_ready_contract` are different delivery layers. The former
   is the effective Scene inventory; the latter is selected/enriched delivery
   content. They must not be merged merely because both have Scene keys.

## Fields with unresolved disposition

| Field group | Why unresolved | Required next proof |
| --- | --- | --- |
| `user.groups_xmlids` | Decoded and copied into action metadata; no authorization branch uses them directly | CG-06/CG-08: verify every downstream consumer and classify as diagnostic/transitional |
| `role_surface_map` | Stored in session; no later semantic branch found in this batch | CG-04/CG-06: prove management/diagnostic consumers or mark declared-but-unconsumed |
| `role_surface_provider_meta` | No frontend consumer found | CG-04: move to diagnostic or explicitly justify |
| `scene_channel`, `scene_channel_selector`, `scene_channel_source_ref`, `scene_contract_ref` | Mostly stored/typed; Scene health uses separate health payloads | CG-04/CG-11: determine diagnostic/runtime-carrier need |
| `workspace_home.page_orchestration` | Produced but not on Home's current consumption path | CG-07: role consistency and alternate consumers |
| `domain`, `context` in route-authority entries | Current router copies them into action meta and ActionView uses action-meta context/domain | CG-06/CG-10: field is not safe to delete based on older documentation |
| `required_capability` | Decoded/retained but no authorization branch found in frontend | CG-06: diagnose or move to backend-only |
| `source` | Used in canonical authority provenance/identity comparisons | CG-06: remove only after canonical carrier semantics are migrated |
| `platform_release_gate` copies | One current gate object is copied to multiple startup locations | CG-06/CG-11: choose one diagnostic reference and preserve backend readback needs |
