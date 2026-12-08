# Contract producer and consumer map

## 1. Startup entry and `system.init`

Observed call chain:

```text
session.loadAppInit
  -> POST /api/v1/intent {intent: "system.init"}
  -> IntentDispatcher
  -> intent_router resolves SystemInitHandler
  -> SystemInitHandler.handle
     -> SystemInitIdentityPayload.build
     -> EffectiveDeliveryService.resolve
        -> DeliveryEngine.build
        -> PublishedSceneSurfaceService.build
        -> NavigationContractCompiler.compile
     -> SceneRuntimeOrchestrator.execute
        -> current Scene registry or explicit rollback snapshot
        -> SceneNormalizer + SceneDriftEngine + AutoDegradeEngine
     -> SystemInitSurfaceBuilder.apply
        -> contract governance
        -> capability groups
        -> role surface and role surface map
     -> build_workspace_home_contract when requested
     -> build_page_contracts
     -> SystemInitSceneRuntimeSurfaceBuilder.apply
        -> delivery policy filter
        -> scene_ready_contract
        -> scene navigation
        -> UI-base asset binding
     -> edition/release diagnostics
     -> build_startup_surface
     -> build_record_context_contract
     -> product identity + dictionary data
     -> final NavigationContractCompiler output
     -> SceneShellCompiler.merge_scene_ready_contract
     -> IntentExecutionResult(data, meta)
  -> session.ts populates identity, navigation, Scenes, capabilities,
     pageContracts, workspaceHome, recordContext and stores
```

Key source points:

- `frontend/apps/web/src/stores/session.ts:1363` constructs the startup request.
- `frontend/apps/web/src/stores/session.ts:1399` receives `AppInitResponse`.
- `addons/smart_core/handlers/system_init.py:1230` is the backend entry.
- `addons/smart_core/handlers/system_init.py:1594` applies role/capability surface.
- `addons/smart_core/handlers/system_init.py:1600` builds page contracts.
- `addons/smart_core/handlers/system_init.py:1637` builds Scene runtime surface.
- `addons/smart_core/handlers/system_init.py:1846` rebuilds the minimal startup surface.
- `addons/smart_core/handlers/system_init.py:1866` installs the final navigation.

The startup envelope is an orchestration result. No class name or field alone is
treated as the authority. The actual authority is the fact source consumed at
each producer step.

## 2. Navigation and route authority

```text
Odoo menu/action/view/ACL facts
  + user group/role facts
  + current product release policy
  + published Scene surface
  -> EffectiveDeliveryService.resolve
  -> DeliveryEngine.build
     -> MenuService.build_nav
     -> MenuService.build_route_authority
     -> SceneService / CapabilityService projections
  -> PublishedSceneSurfaceService.build
     -> NavigationContractCompiler.compile
        -> route authority filter
        -> canonical navigation projection
        -> scenario_surface provider
        -> SceneShellCompiler
        -> final route projection
  -> navigation
     { nav, route_authority, scenario_surface, integrity, product_policy, meta }
  -> frontend routeAuthority.ts / canonicalNavigation.ts / router
```

Consumers:

- `frontend/apps/web/src/stores/session.ts:1634` validates navigation integrity.
- `frontend/apps/web/src/stores/session.ts:1662` binds route authority to the
  current user, company and role.
- `frontend/apps/web/src/stores/session.ts:1674` parses Scenario Surface.
- `frontend/apps/web/src/stores/session.ts:1684` requires `navigation.nav`.
- `frontend/apps/web/src/app/canonicalNavigation.ts:108` checks tree identity,
  authority identity, route and state before creating the canonical model.
- `frontend/apps/web/src/router/index.ts:399` invokes current server route
  validation when context requirements exist.
- `addons/smart_core/handlers/route_authority_validate.py:159` reconstructs the
  same effective authority server-side.
- `addons/smart_core/security/intent_permission.py:161` also consumes the
  published authority for menu/action admission.

## 3. Scenes and Scene-ready delivery

```text
current sc.scene / menu / action facts (normal operation)
  OR exported snapshot (explicit pinned rollback / no current source)
  -> SceneRuntimeOrchestrator
  -> SceneNormalizer.resolve_targets
  -> delivery policy filter
  -> startup Scene subset
  -> scene_ready_contract builder
  -> UI-base contract asset binding
  -> SceneShellCompiler.merge_scene_ready_contract
  -> session.sceneReadyContract + scene registry merge
  -> SceneView / ActionView / ContractForm
```

Observed source points:

- `addons/smart_core/core/scene_runtime_orchestrator.py:58` explicitly prefers
  current installed declarations and treats the exported contract as rollback
  or fallback.
- `addons/smart_core/core/scene_ready_contract_builder.py:1604` creates complete
  Scene-ready entries and target metadata.
- `addons/smart_core/core/system_init_scene_runtime_surface_builder.py` chooses
  `registry` or full mode, filters delivery Scenes, builds Scene-ready output and
  preserves a navigation-only auxiliary carrier.
- `frontend/apps/web/src/stores/session.ts:1603` replaces the registry from
  `scenes`, then merges richer rows from `scene_ready_contract`.
- `frontend/apps/web/src/app/resolvers/sceneRegistry.ts:422` documents that
  `scenes` is inventory and Scene-ready is enrichment, not a replacement source.

## 4. `page_contracts` and `workspace_home`

Page contracts:

```text
system.init working data
  -> build_page_contracts
  -> session.pageContracts
  -> pageContract.ts
  -> decodePageOrchestrationContract
  -> router identity text, WorkbenchView and Home title/subtitle
```

Workspace home:

```text
capabilities + scenes + business facts + role/page providers
  -> build_workspace_home_contract
  -> session.workspaceHome
  -> getters for risk, my_objects, metrics, scene groups, ops
  -> useWorkspaceHome
  -> role-home UI
  + separate my.work.summary request
```

Confirmed consumption:

- `frontend/apps/web/src/composables/shared-surface/useWorkspaceHome.ts:74`
  reads title/subtitle from `page_contracts.home.page_orchestration.page`.
- `useWorkspaceHome.ts:135` reads `workspace_home.my_objects`.
- `useWorkspaceHome.ts:150-151` reads `workspace_home.layout.texts`.
- `session.ts:689-708` derives risk and object rows from `workspace_home.risk`
  and `workspace_home.my_objects`.
- `useWorkspaceHome.ts:229` separately requests `my.work.summary`.
- No read of `workspace_home.page_orchestration` exists in `useWorkspaceHome`.
  The page orchestration actually consumed by Home comes from
  `page_contracts.home`.

This proves a two-layout production surface. It does not by itself prove that
`workspace_home.page_orchestration` is dead: role consistency checks and other
diagnostic/evaluation consumers may exist. CG-07 must trace those before removal.

## 5. Capabilities

```text
extension hook smart_core_list_capabilities_for_user(_with_timings)
  OR sc.capability.to_public_dict
  -> normalize_capabilities
  -> contract governance
  -> capabilities
  -> build_capability_groups
  -> capability_groups
  -> session capabilityCatalog + capabilityGroups
  -> home/risk/groups and action hints
```

`build_capability_groups` performs `cap_copy = dict(cap)` and appends the full
copy into `bucket["capabilities"]`. It changes `group_sequence` on the nested
copy to `idx + 1`, where `idx` is the position in the complete input capability
list. It is not a group-local index: input order `A, B, A` yields A-member values
`1` and `3`. The group object's own `sequence` is separately normalized to a
contiguous `1..N` rank after groups are sorted. This proves payload duplication
and a same-field/different-semantic use independent of any sample artifact.

Frontend projection keeps only group key, label, icon, sequence, count and state
counts. It does not consume nested `group.capabilities`.

The reduction design must preserve the original input-index semantics that
currently determines member order. A key-reference group can be accepted only
if every consumer that needs members can reconstruct that order; the Web session
itself currently discards the nested members.

## 6. Unified Page Contract V2

```text
Scene target + native action/view facts + page configuration + authority
  -> UiContractV2Handler.handle
  -> PageAssembler / source adapters
  -> assemble_unified_page_contract_v2
  -> status/action/data/workflow/field projection
  -> trim by delivery profile
  -> validate final nodes and delivery requirements
  -> seal lifecycle / SHA-256
  -> frontend loadContractV2
  -> decodeContractV2Snapshot
  -> createContractV2Store
  -> semantic renderer registry
```

Observed source points:

- `addons/smart_core/handlers/ui_contract_v2.py:676` is the handler entry.
- `addons/smart_core/handlers/ui_contract_v2.py:1430` invokes the V2 assembler.
- `addons/smart_core/handlers/ui_contract_v2.py:1600-1607` validates delivered
  references and delivery requirements.
- `frontend/apps/web/src/app/contracts/v2/client.ts:126` calls the intent.
- `frontend/apps/web/src/app/contracts/v2/client.ts:134` performs strict
  frontend decoding.
- `frontend/apps/web/src/app/contracts/v2/schema.ts:4445` is the full snapshot
  decoder.

No independent backend component contract is present. UPGC carries page
semantics; frontend generator output maps semantic types to renderers.

## 7. Execution intents

The inventory identifies these production handlers:

- `api.data.create` and `api.data.write`: `handlers/api_data_write.py`
- `api.data.unlink`: `handlers/api_data_unlink.py`
- `api.data.batch`: `handlers/api_data_batch.py`
- `api.onchange`: `handlers/api_onchange.py`
- `execute_button`: `handlers/execute_button.py`
- common native execution boundary: `core/native_operation_proxy.py`

Their detailed contract-to-state-to-execution matrix is deliberately deferred to
CG-10. This batch records only that they are separate business-execution
contracts and must not be collapsed into page delivery.
