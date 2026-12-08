# SystemInit Contract Inventory

## Sample identity

- Audit/consumer baseline: `e87c8ff6e4586da8fab25c1ace334753f83fe7a7`
- Runtime sample source commit: `cea1d4297141b42ce7c3185780083e46fedb1874`
- Database: disposable `sc-local-clean/sc_clean`
- Login: active `base.user_admin`
- Request: `contract_mode=user`, boot, `with=["workspace_home"]`
- Compact response: 295,641 bytes
- SHA-256: `64591df0804931926c6aa3f38185636f1bc06ae90d3d40973bfd2bbca1be5d8b`
- Observed top-level data fields: 28 with `workspace_home` requested; 27 in plain boot

Detailed machine-readable inventory:
`contract_inventory.json`.

## Independent coverage

| Representation | Coverage | Gaps |
| --- | ---: | --- |
| `contracts/schemas/system-init.yaml` | 4/28 | only `navigation` and `user` are required; `scene_ready_contract` and `page_contracts` are loose objects |
| `AppInitResponse` | 15/28 direct intersections | 13 observed fields absent; 4 type-only fields absent from the sample |
| Full runtime response decoder | 0/1 | no complete SystemInit decoder found |
| Existing field or boundary Guard | partial | guards cover navigation, release preview, nested home/page orchestration and selected modes, not the full envelope |

`AppInitResponse` type-only fields not present in the sample:
`intent_catalog_ref`, `intents_meta`, `intent_catalog`, `meta`.

## Lifecycle classes

- `startup_core`: required to establish identity, navigation, capability registry,
  record context and session rendering.
- `startup_context`: startup metadata or composed startup surfaces whose absence
  must be explicit for the consumer.
- `startup_capability`: capability and scene discovery inputs.
- `on_demand`: `workspace_home`, requested through `with=workspace_home` or preload.
- `diagnostic`: provider, Edition, dictionary and mode diagnostics.

The field-by-field classification is in `system_init_field_matrix.csv`.

## Conditional response fields

The plain boot sample does not contain:

- `hud`
- `scene_diagnostics`
- `scene_channel_selector`
- `scene_channel_source_ref`
- `scene_governance`
- `startup_inspect`
- `preload`

Mode sampling is recorded in `system_init_mode_matrix.csv`. HUD adds `hud`,
`scene_diagnostics`, channel selector/source and the Scenario nav mirror. Debug
adds the top-level `startup_inspect` carrier.

The debug `scene_governance` producer first assigns an intermediate top-level
value, but `SystemInitPayloadBuilder.build_startup_surface()` transports it only
as `startup_inspect.scene_governance`. `session.ts` defines scene governance
state and reads `result.scene_governance`; `AppShell.vue` and
`SceneHealthView.vue` read that store state. No effective assignment connects
the nested payload to the store, so UI reads alone do not prove a working Web
consumer. `preload` and `scene_governance` require an explicit
reconnect-or-retire decision in the next implementation batch. The conditional
producer/consumer boundary is in `system_init_conditional_field_matrix.csv` and
the machine-readable `conditional_findings` section of `contract_inventory.json`.
