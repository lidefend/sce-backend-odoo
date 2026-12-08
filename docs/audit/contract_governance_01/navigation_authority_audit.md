# Navigation and route authority audit

## 1. Current source chain

The effective navigation chain is:

```text
current product/release identity
  + native menu/action/ACL facts
  + role surface
  -> EffectiveDeliveryService.resolve
  -> DeliveryEngine.build
  -> PublishedSceneSurfaceService.build
  -> NavigationContractCompiler.compile
     -> role/authority filtering
     -> canonical navigation projection
     -> scenario_surface_projection hook
     -> SceneShellCompiler
     -> final route projection
     -> scenario_surface nav synchronization
     -> navigation.product_policy projection
  -> navigation
```

Important source points:

- `addons/smart_core/delivery/effective_delivery_service.py:185`
  resolves effective delivery and route authority.
- `addons/smart_core/delivery/published_scene_surface_service.py:70`
  invokes `NavigationContractCompiler`.
- `addons/smart_core/delivery/navigation_contract_compiler.py:245`
  begins the final navigation contract.
- `addons/smart_core/delivery/navigation_contract_compiler.py:275`
  attaches Scenario Surface.
- `addons/smart_core/delivery/navigation_contract_compiler.py:299`
  synchronizes final routes and copies nav into Scenario Surface.
- `addons/smart_core/handlers/system_init.py:1866`
  installs the final navigation tree; a later carrier cleanup removes transient
  top-level `data.nav` in user mode, as confirmed by the current sample.

## 2. Distinct collections that must not be merged

| Collection | Current meaning | Producer | Consumer |
| --- | --- | --- | --- |
| `navigation.nav` | Final authorized app navigation tree | Navigation compiler | session canonical navigation and router |
| `navigation.scenario_surface.tree.centers` | Scenario-center presentation grouping of authorized leaves | P1 Scenario projection | Scenario parser and Home quick links |
| `navigation.scenario_surface.nav` | Auxiliary second copy of authorized/scenarioized nav | Scenario projection, then overwritten by `_sync_scenario_surface_routes` with `deepcopy(nav)` | No frontend consumer found |
| `data.nav` | Transient source assignment, removed before final user-mode response | `SystemInitHandler` | Confirmed absent from the current full sample |
| `scene_ready_contract.scenes` | Selected/enriched Scene delivery rows | Scene-ready builder | SceneView, ActionView, ContractForm |
| `scenes` | Effective Scene registry inventory | Scene orchestrator | Scene registry and router |

The owner-reported counts 56/12/20/15 corresponded to a different role/runtime
sample. The current isolated full sample has 12 Scene inventory rows, 5
Scene-ready rows and 1 startup Scene-subset row, while still confirming that
these collections have different producers and consumers.

## 3. Confirmed navigation duplication

The Scenario provider already returns:

```text
{ ok, tree.centers, nav, diagnostics }
```

After Scene shell compilation and final route projection,
`_sync_scenario_surface_routes` executes:

```python
surface["nav"] = deepcopy(nav)
```

The frontend `parseScenarioSurface`:

- requires `contract.ok === true`;
- requires `tree.centers` to be an array;
- parses centers, Scenarios and entries;
- does not read `scenario_surface.nav`;
- does not read `scenario_surface.diagnostics`.

This proves a source-level duplicate tree and unused frontend payload. It does
not yet prove no backend probe/export consumes the mirror. Removal requires a
targeted consumer search in CG-07/CG-11.

The current isolated full response confirms that top-level `data.nav` is absent
in user mode. Source inspection showed it is assigned transiently and removed by
the final carrier cleanup. It is not a live removal candidate.

## 4. Route Authority bucket semantics

The six buckets are not interchangeable:

| Bucket | Current semantic role | Actual consumer |
| --- | --- | --- |
| `primary_actions` | Primary navigation/admission entries | route decoder, canonical nav, router |
| `role_home_actions` | Role-home/declared target entries, including actionless declared targets | route decoder, canonical nav, router |
| `contextual_actions` | Context-dependent or action-scoped routes | route decoder, router, backend validation |
| `admin_actions` | Admin/control routes | route decoder, router, backend validation |
| `denied_actions` | Explicit denial record with reason | backend `route.authority.validate`; frontend decoder retains bucket but active-entry helpers intentionally exclude it |
| `menu_containers` | Authorized actionless directory/menu carriers | canonical navigation |

`denied_actions` must remain. The backend intent permission and route validation
paths use the effective authority, and `route_authority_validate.py:171` checks
`denied_actions` to preserve `PRODUCT_ENTRY_NOT_RELEASED` and related failure
semantics.

## 5. Route entry field findings

### Still required or transitional

- `action_xmlid`, `menu_xmlid`, `action_id`, `menu_id`: exact entry identity and
  canonical matching.
- `route_kind`: bucket semantics.
- `route`, `scene_key`, `entry_target`: navigation and declared target.
- `name`, `action_name`: page identity/title.
- `allowed_operation`: Scene navigation admission and route policy.
- `context_requirements`: client precheck plus server validation.
- `model`, `view_modes`, `view_id`: still copied to action meta and used by
  ActionView/ContractForm.
- `domain`, `context`: still copied to action meta. ActionView reads
  `actionMeta.context`; action load paths use domain/context/raw variants.

### Unresolved or diagnostic

- `required_capability`: decoded and retained, but no frontend authorization
  branch was found. It may move to backend diagnostics after all guard/carrier
  comparisons are updated.
- `source`: used in canonical navigation authority provenance and exact carrier
  equality. It is not an authorization input, but it cannot be removed until the
  canonical navigation carrier changes with it.
- `reason_code`: required for denial diagnostics, but the frontend
  `RouteAuthorityEntry` interface and `normalizeEntry` currently do not retain it.
  This is a schema/type gap, not a reason to remove backend data.

## 6. Reconciliation with `route_entry_contract_field_layering_v1.md`

The architecture document remains a useful target-state statement, but one
current-code conclusion in it is stale:

| Field | Old document statement | Current observed evidence | Audit conclusion |
| --- | --- | --- | --- |
| `domain`, `context` | No consumer | Router copies to action meta; ActionView consumes action-meta context and domain is merged in action load paths | Do not remove yet |
| `required_capability` | No consumer | Decoder retains it but no authorization branch found | Diagnostic/transitional, requires carrier change |
| `source` | No consumer | Canonical navigation requires exact authority provenance equality | Migration dependency, not simple deletion |
| `model` | Transitional | Still page-required | Preserve until entry-key data protocol exists |
| `view_modes`, `view_id` | Transitional | Still consumed by action/page runtime | Preserve |

## 7. Entry-key migration preconditions

The current public URL and data calls remain model-based. Before removing
`model`, `view_modes`, `view_id`, `domain` or `context` from the client:

1. data list/read/create/write/action intents accept an `entry_key`;
2. backend resolves entry -> native model/action/view/domain/context and
   reauthorizes the current user/company/record;
3. routes stop exposing model identity as the leading product address;
4. canonical navigation identity no longer includes fields being removed;
5. frontend form/list/action runtime proves the same behavior through entry
   identity;
6. affected Contract V2 and route-authority guards reject omitted/ambiguous
   targets.

Until then, field trimming would replace known model identity with frontend
guessing and is not approved.

## 8. Navigation lifecycle and cache observations

- Navigation is rebuilt from effective delivery, not read from a frontend menu
  copy.
- `NavigationContractCompiler` refuses visible pairs absent from the authorized
  pair set.
- `SceneShellCompiler.normalize_consumer_target_carriers` rewrites consumer
  target carriers at the end of `system.init`.
- `route.authority.validate` reconstructs the effective authority using the same
  runtime path.
- `intent_permission` consumes the published route authority for menu/action
  admission.

This supports the existing design decision: retain Route Authority and migrate
field layering incrementally.

## 9. Required follow-up before remediation

1. Retain the captured current `system.init` sample and its isolated environment
   identity with the review package.
2. Search backend probes, exports, release preview services and diagnostics for
   `scenario_surface.nav`.
3. Add `reason_code` to frontend denied-entry decoding if client diagnostics are
   required.
4. Prove ActionView's end-to-end use of `domain`/`context` in CG-10 before any
   route-entry trimming.
5. Inventory canonical navigation guards before changing `source`.
6. Do not delete `denied_actions`, `entry_target`, `model`, `view_modes` or
   `view_id` in this audit.
