# Contract asset inventory

## Audit identity and evidence rules

- Repository: `sce-backend-odoo`
- Mainline baseline at final alignment: `931c0b08d065554192223f156aa1e15d2e85bd96`
- Audit branch: `audit/CONTRACT-GOVERNANCE-01-20261208`
- Scope: CG-01 through CG-06, read-only
- Source tree and repository verification assets are available.
- The originally referenced artifact was not mounted in the workspace, so a
  current isolated sample was obtained after enabling the governed clean profile:
  `sc-contract-governance-clean/sc_contract_governance_clean`, installed from
  candidate HEAD `787f966906c1e8657516ad90d4deefa1d400442e`.
- The sample used `base.user_admin` and the exact Web startup shape:
  `scene=web`, `with_preload=false`, `scene_ready_mode=registry`,
  `with=["workspace_home"]`, `client_type=web_pc`, `2.7.x`.
- Compact response size: `468168` bytes; 28 top-level data fields.
- The local nginx entry could not start because the base local compose lacks the
  route-map mount required by its template. The sample therefore comes from the
  governed Odoo container shell and is not claimed as nginx-entry acceptance.

This inventory records observed producers and consumers, not architecture inferred
from a filename, class name, or JSON field name.

## A. Initialization and identity

| Asset | Actual intent | Actual producer | Authority source | Schema / version | Actual consumer | Existing verification | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `system.init` envelope | One startup projection containing identity, navigation, scenes, capabilities and page payloads | `addons/smart_core/handlers/system_init.py::SystemInitHandler.handle`; `core/system_init_payload_builder.py::SystemInitPayloadBuilder.build_startup_surface` | Multiple Odoo and extension facts coordinated by `SystemInitHandler` | `contracts/schemas/system-init.yaml`; `AppInitResponse`; handler advertises `2.0.0` | `frontend/apps/web/src/stores/session.ts::loadAppInit` | `test_intent_smoke`, `test_system_init_payload_builder_semantics`, contract smoke/report scripts | Mainline; schema not runtime-enforced |
| `user` | Principal and tenant identity | `core/system_init_identity_payload.py::SystemInitIdentityPayload.build` | `res.users`, `res.company`, `res.groups` | Schema object only; TS narrower | `session.ts`; `AppShell.vue` | identity and platform-duty unit tests | Mainline; overexposure candidates remain |
| `record_context` | Company/record/operation selection and request scope | `core/project_context.py::build_record_context_contract` | Product context configuration plus Odoo company/record facts | TS `RecordContextContract`; no YAML schema | `session.ts`; `useWorkspaceHome.ts`; router | request-context and project-context tests | Mainline |
| `role_surface` | Effective role, landing target and role menu/scene declarations | `identity/identity_resolver.py::IdentityResolver.build_role_surface` | Group XMLIDs, role metadata, authorized nav/scenes, selected provider overrides | Partly typed in TS | `session.ts`; navigation and home projections | role/capability authority tests | Mainline |
| `role_surface_map` | Full role catalogue projection | `IdentityResolver.build_role_surface_map_payload` | Loaded role metadata | Loosely typed | Stored by `session.ts`; no subsequent semantic branch found | No focused whole-map consumption guard found | Mainline diagnostic candidate |
| `role_surface_provider_meta` | Provider selection and ambiguity diagnostics | `core/system_init_surface_builder.py::_pick_role_surface_provider` | Runtime role providers and override priority | No schema | No frontend consumer found | Role/provider tests only | Diagnostic |
| `feature_flags` | Runtime capability switches | `core/scene_component_driver_feature_flags.py::resolve_system_feature_flags` | Runtime config plus platform user facts | TS record | `session.ts`; ActionView/ContractForm driver gates | feature-flag unit tests | Mainline |

## B. Navigation and Scene

| Asset | Actual intent | Actual producer | Authority source | Schema / version | Actual consumer | Existing verification | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `navigation` | Sole compiled app navigation and route authority carrier | `delivery/effective_delivery_service.py`; `delivery/published_scene_surface_service.py`; `delivery/navigation_contract_compiler.py::NavigationContractCompiler.compile`; finalized in `SystemInitHandler` | Effective product delivery, native menu/action facts, role surface, published scene surface, public policy | YAML navigation shell; TS `AppInitResponse.navigation`; `2.0.0` | `session.ts`; `canonicalNavigation.ts`; router | navigation compiler, canonical navigation, route authority and single-consumer tests | Mainline |
| `route_authority` | Admission decisions for six semantic route buckets | `delivery/menu_service.py::MenuService.build_route_authority`; merged/coalesced by `EffectiveDeliveryService` | Native action/menu/ACL facts plus role declarations and publication; not a frontend-derived allowlist | YAML shell only; TS strict route-authority decoder; `2.0.0` | `app/routeAuthority.ts`; `canonicalNavigation.ts`; router; backend `route.authority.validate` and intent permission | strict decoder unit tests, route-authority consumers, permission guards | Mainline |
| `scenario_surface` | Scenario-center presentation tree | P1 hook `smart_construction_core::smart_core_scenario_surface_projection`; injected by `NavigationContractCompiler` | Authorized nav and route authority | No YAML schema; TS parser | `app/scenarioSurface.ts::parseScenarioSurface`; home quick links | scenario projection and tenant activation tests | Mainline |
| `scenes` | Effective runtime Scene catalogue and Scene target inventory | `core/scene_runtime_orchestrator.py::SceneRuntimeOrchestrator`; current DB registry via `scene_provider.py`, with explicit rollback/fallback snapshot | Odoo Scene declarations/menu/action facts; exported snapshot only for rollback or absent current source | Internal `scenes` objects; no complete YAML schema | `session.ts`; `sceneRegistry.ts`; router; SceneView/ActionView | Scene orchestrator, normalizer, target and fallback tests | Mainline |
| `scene_ready_contract` | Scene delivery rows carrying target, page surfaces, action surface and entry semantics | `core/scene_runtime_surface_builder.py`; `core/scene_ready_contract_builder.py::build_scene_ready_contract`; registry mode builder; later merged by `SceneShellCompiler` | Filtered effective scenes, native target facts, UI-base assets, Scene provider content | `2.0.0`; TS loose/partial; no YAML top-level schema | `session.ts`; `sceneReadyResolver.ts`; SceneView; ContractForm | Scene-ready semantic, runtime surface, shell compiler and strict-gap tests | Mainline |
| `scene_shells` | Internal Scene shell rows used to merge Scene-ready delivery | `delivery/scene_shell_compiler.py` | Compiled navigation and designed Scene keys | Internal source carrier | Backend merge into `scene_ready_contract`; not delivered as a separate frontend contract | Scene shell compiler tests | Internal source |

## C. Page and workspace delivery

| Asset | Actual intent | Actual producer | Authority source | Schema / version | Actual consumer | Existing verification | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `page_contracts` | Startup page identity/text/action/data orchestration | `core/page_contracts_builder.py::build_page_contracts`; profile/provider extension content | Scene/page declarations, role/company profiles, text/action providers | Runtime `2.0.0`; TS `PageContract`; frontend `PageOrchestration` strict decoder | `session.ts`; `app/pageContract.ts`; router; WorkbenchView; useWorkspaceHome | page orchestration schema, target completion and frontend consumption guards | Mainline |
| `workspace_home` | Role-home data projection plus a second page layout/orchestration description | `core/workspace_home_contract_builder.py::build_workspace_home_contract` | Capabilities, Scenes, business facts, role copy and workspace providers | Runtime `2.0.0`; TS broad object; no complete strict decoder | `session.ts`; `useWorkspaceHome.ts`; role-home components | workspace-home semantic and frontend/home orchestration guards | Mainline; ownership ambiguity |
| `workspace_home_ref` | Pointer/hint to the workspace contract | `SystemInitPayloadBuilder` and `SystemInitHandler` | Whether `workspace_home` was requested | TS inline type | Stored by `session.ts`; no independent semantic consumer found | No focused consumer guard found | Mainline / likely diagnostic |
| `ui.contract.v2` | Scene-bound unified page contract | `handlers/ui_contract_v2.py::UiContractV2Handler.handle`; `core/unified_page_contract_v2_assembler.py::assemble_unified_page_contract_v2` | Scene target identity, native view/action projection, governed page content, Odoo permissions and workflow | `docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json`; `2.7.x` | `frontend/apps/web/src/app/contracts/v2/client.ts`; strict `schema.ts` decoder; page renderer | schema, assembler, lifecycle, frontend runtime and consumption guards | Mainline |
| `ui.contract` | Legacy/default page contract and preload path | `handlers/ui_contract.py`; page assembler/contract service | Native/page orchestration and runtime source | Lite/full runtime variants | `session.loadWorkspaceHomeOnDemand` and page runtime paths | contract projection and live-scope guards | Mainline compatibility |
| `load_contract` | Lite preview/runtime page contract | `handlers/load_contract.py`; unified-lite adapters/preview | Page/action/view sources | Unified Page Contract Lite schema | Frontend lite runtime/preview | Lite schema, preview and negative guards | Mainline |

## D. Capabilities, product and diagnostics

| Asset | Actual intent | Actual producer | Authority source | Schema / version | Actual consumer | Existing verification | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `capabilities` | Authorized product capability rows | `core/capability_provider.py::load_capabilities_for_user` then `normalize_capabilities` and governance filtering | `sc.capability.to_public_dict`, extension hook, route authority and role surface | TS partial; no YAML schema | `session.ts`; product capability projection; home risk/groups | capability catalog, role and permission tests | Mainline |
| `capability_groups` | Grouping/count projection for capabilities | `capability_provider.py::build_capability_groups` | The already produced capability rows | TS group metadata; no schema | `session.ts` uses group metadata; nested `capabilities` are discarded during projection | capability catalog tests; no reference-shape guard | Mainline; duplicate payload |
| `edition_runtime` | Requested/effective product identity and release diagnostics | `SystemInitHandler` after `EffectiveDeliveryService` | Product policy, release snapshot/audit and platform release gate | No schema | No direct frontend consumer found; release diagnostics are backend/operator evidence | release policy and release-operator tests | Diagnostic |
| `ext_facts` / `dictionary_data_meta` | Extension-provided runtime and dictionary facts | `system_init_extension_fact_merger.py`; `system_init_dictionary_data_helper.py` | Extension hooks and runtime dictionaries | Broad TS map / no schema | `session.ts` consumes product facts; other extension keys are not generally interpreted | extension merger and dictionary scope tests | Mixed runtime/diagnostic |
| `semantic_runtime` / `released_scene_semantic_surface` | Optional Scene semantic startup surfaces | Scene runtime semantic bridge/builders | Scene declarations and released semantic content | No complete startup schema | No direct whole-object startup consumer identified in this batch | Scene semantic guards | Optional / needs field-level follow-up |

## E. Data and execution intents

| Asset | Actual producer | Actual frontend/backend chain | Verification status |
| --- | --- | --- | --- |
| `api.data.create` / `api.data.write` | `handlers/api_data_write.py` | Contract V2 form state -> write intent -> `NativeOperationProxy`/native ACL -> business write | Intent execution, ACL and write-boundary tests exist; full CG-10 mapping is deferred |
| `api.data.unlink` | `handlers/api_data_unlink.py` | Contract page action -> unlink intent -> native permission and business execution | Existing execution guards; CG-10 mapping deferred |
| `api.data.batch` | `handlers/api_data_batch.py` | Collection/page action -> batch intent -> native execution | Existing batch boundaries; CG-10 mapping deferred |
| `api.onchange` | `handlers/api_onchange.py` | Form edit -> onchange -> patch/modifiers/lines -> contract state | Schema and journey guards; CG-10 mapping deferred |
| `execute_button` | `handlers/execute_button.py` | Contract action -> button action -> native action authorization/execution -> readback | Authority and server-action tests; CG-10 mapping deferred |
| Workflow / approval | `core/workflow_contract_injection.py`; `models/workflow_contract.py`; approval services | Contract V2 status/workflow semantics -> action -> business state | Workflow guards; CG-10 mapping deferred |

## F. Lifecycle and cache assets

| Asset | Producer | Consumer / boundary | Current status |
| --- | --- | --- | --- |
| Contract V2 schema and enum registry | `unified_page_contract_v2.schema.json`; semantic/native registries | Backend assembler and frontend strict decoder | Mainline authority |
| Contract lifecycle seal | `core/contract_lifecycle.py` | `ui_contract_v2` response and backend lifecycle guard | Mainline |
| Assembled V2 hot cache | `handlers/ui_contract_v2.py`; `utils/load_contract_response_cache.py` | Exact code-input cache version and semantic digest gates | Mainline |
| Frontend V2 cache / ETag | `frontend/apps/web/src/app/contracts/v2/client.ts` | Session/company/context epoch plus runtime cache policy | Mainline |
| `system.init` startup cache/profile | `SystemInitResponseMetaBuilder`; `SystemInitPayloadBuilder`; navigation/page caches | Startup ETags and request-bound startup projection | Mainline; cache partition audit belongs to CG-11 |

## Existing verification assets directly relevant to this batch

| Asset | What it actually checks | Limit |
| --- | --- | --- |
| `scripts/verify/backend_contract_lifecycle_authority_guard.py` | Backend Contract V2 lifecycle authority and negative cases | Does not validate full SystemInit Schema |
| `scripts/verify/unified_page_contract_v2_guard_inventory.py` | Contract V2 guard inventory integrity | Does not enforce SystemInit coverage |
| `scripts/verify/page_orchestration_target_completion_guard.py` | Page orchestration targets and content completion | Depends on declared page assets |
| `scripts/verify/frontend_page_contract_orchestration_consumption_guard.py` | Frontend consumes page orchestration carriers | Page contract only |
| `scripts/verify/frontend_home_orchestration_consumption_guard.py` | Home orchestration consumption wiring | Does not prove every `workspace_home` field is consumed |
| `scripts/verify/frontend_product_contract_consumption_guard.py` | Product contract consumption boundaries | Not a full startup decoder |
| `addons/smart_core/tests/test_system_init_payload_builder_semantics.py` | Startup projection trimming and key semantics | Not the complete live response |
| `addons/smart_core/tests/test_route_authority_single_consumer.py` | One published route-authority source and consumer boundary | No per-field retention proof |
| `addons/smart_core/tests/test_navigation_contract_compiler.py` | Navigation/Scenario/Scene shell compilation | No response-size governance |
| `frontend/apps/web/scripts/route_authority_guard_test.ts` | Frontend route-authority strict decode and bucket behavior | Entry field necessity is only partly covered |

## Status summary

- Formal Contract V2.7 is materially stronger than `system.init`: JSON Schema,
  enum registry, backend assembler, strict frontend decoder, lifecycle seal,
  SHA-256 and cache gates are all present.
- `system.init` has a producer hierarchy and meaningful consumers, but its YAML
  schema constrains only `navigation` and a few coarse top-level keys.
- The existing verification system already covers many component semantics.
  The missing control is a normalized, versioned whole-startup contract.
