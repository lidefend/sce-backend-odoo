# SystemInit Producer and Consumer Map

## Actual call chain

1. `SystemInitHandler.handle(payload)` resolves `contract_mode` and `build_mode`.
2. Navigation, identity, capabilities, scenes and release state are resolved by
   their owning services.
3. `SystemInitPayloadBuilder.build_base(...)` creates the initial carrier.
4. Extension hooks contribute facts; scene runtime and release services add
   Scene-ready and Edition data.
5. `SystemInitPayloadBuilder.build_startup_surface(...)` applies the startup
   projection and boot/preload/debug shape.
6. `SystemInitPayloadBuilder.project_user_response_surface(...)` applies the
   final user-only reductions.
7. The frontend `session.ts` store consumes fields through direct access,
   partial normalizers and type assertions.

## Producer groups

| Producer | Fields |
| --- | --- |
| `SystemInitIdentityPayload` and user/company resolution | `user`, role flags, company identity |
| `EffectiveDeliveryService`, `NavigationContractCompiler`, `SceneShellCompiler` | `navigation`, final routes, `nav_meta`, default landing |
| `capability_provider`, license extension, platform-duty merge | `capabilities`, `capability_groups` |
| `IdentityResolver` and `SystemInitSurfaceBuilder` | `role_surface`, `role_surface_map`, `role_surface_provider_meta` |
| `SceneRuntimeOrchestrator` and `SceneRuntimeSurfaceBuilder` | `scenes`, `scene_ready_contract`, scene diagnostics |
| `build_page_contracts` | `page_contracts` |
| `build_workspace_home_contract` | `workspace_home`, `workspace_home_ref` |
| release snapshot and audit services | `edition_runtime`, release gate, snapshot references |
| `build_record_context_contract` | `record_context` |
| extension-fact hook and dictionary projection | `ext_facts`, `dictionary_data_meta` |
| `SystemInitPayloadBuilder` | `version`, `init_meta`, final startup projection |

## Consumer groups

| Consumer | Fields |
| --- | --- |
| `frontend/apps/web/src/stores/session.ts` | `user`, `feature_flags`, `capabilities`, `capability_groups`, `scenes`, `role_surface`, `role_surface_map`, `record_context`, `product_version`, `source_revision`, `workspace_home`, `workspace_home_ref`, `page_contracts`, `scene_ready_contract`, `navigation`, `default_route` |
| `AppShell.vue` and app shell views | identity, navigation, record context, product identity, workspace/home data |
| `scenarioSurface.ts` | `navigation.scenario_surface.tree.centers` |
| Scene and Action views | `scenes`, `scene_ready_contract`, navigation routes and capabilities |
| workspace home composables | `workspace_home` projections and `nav_meta` |
| intent/API clients | `record_context.request_context` |
| `ReleaseRuntimeUserPreviewService` | `navigation`, `nav_meta.platform_release_gate`, `edition_runtime.effective` |

## Fields with no direct web startup consumer

Source inspection found no direct web startup consumer for:

- `intents`
- `role_surface_provider_meta`
- `scene_channel`
- `scene_contract_ref`
- `version`
- `init_meta`
- `scene_action_surface_strategy`
- `edition_runtime`
- `dictionary_data_meta`
- `contract_mode`
- `role_surface_map` is stored by the web store but has no downstream read.

These fields are not automatically removable. They may serve other clients,
backend diagnostics or future consumers; this audit records the current web
consumer boundary only.

## Contract mismatches

- `session.ts` reads a nonexistent top-level `scene_version`; the real value is
  under `version.scene_version`.
- `init_meta` is returned but the web store's `initMeta` is assembled from
  `meta`, `nav_meta`, `product_version` and `source_revision`.
- `preload` is attached by the handler in preload/debug paths but did not appear
  in any sampled top-level response.
- `scene_governance` has a debug producer branch but did not appear in the
  sampled debug response.
