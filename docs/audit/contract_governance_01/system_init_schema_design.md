# SystemInit V2 schema and runtime validation design

This is a design only. No schema or source was modified.

## Current implementation facts

The coverage concepts below are intentionally separate. They must not be
collapsed into a generic “fields are missing” task.

### 1. YAML top-level coverage

- The current isolated response contains 28 top-level data fields.
- `contracts/schemas/system-init.yaml` declares 4 of those 28:
  `navigation`, `user`, `scene_ready_contract`, `page_contracts`.
- Only `navigation` and `user` are required.
- It does not set `additionalProperties: false`.
- The other 24 actual top-level fields are undefined by the YAML root.
- The current full sample validates with zero errors because unknown top-level
  fields are allowed. This pass does not mean the YAML covers the payload.

### 2. `AppInitResponse` top-level coverage

- `AppInitResponse` declares 19 top-level properties.
- 15 of those intersect the current 28-field sample:
  `capabilities`, `capability_groups`, `default_route`, `ext_facts`,
  `feature_flags`, `intents`, `navigation`, `product_version`,
  `record_context`, `role_surface`, `role_surface_map`, `source_revision`,
  `user`, `workspace_home`, `workspace_home_ref`.
- 13 sample fields are not declared by the interface:
  `contract_mode`, `dictionary_data_meta`, `edition_runtime`, `init_meta`,
  `nav_meta`, `page_contracts`, `role_surface_provider_meta`,
  `scene_action_surface_strategy`, `scene_channel`, `scene_contract_ref`,
  `scene_ready_contract`, `scenes`, `version`.
- 4 interface fields do not occur in this sample: `meta`, `intents_meta`,
  `intent_catalog`, `intent_catalog_ref`. `meta` is also an envelope-level
  concept, so it must not be blindly added to the data schema; it needs an
  explicit placement decision.
- `session.ts` uses intersection types/casts for undeclared fields including
  `scenes`, `scene_version` in other modes, `page_contracts`,
  `scene_ready_contract`, `scene_governance` in diagnostic modes, `nav_meta`,
  `scene_validation_recovery_strategy`, `edition_runtime` and `init_meta`.

### 3. Internally loose declarations by owner

- `default_route` is top-level declared but has a broad `object | string`
  shape.
- `workspace_home` is top-level declared as `Record<string, unknown>` rather
  than a typed data projection.
- Navigation and Route Authority shells are typed, but nav items and route
  bucket entries are unconstrained arrays.
- `scene_ready_contract` and `page_contracts` are declared by YAML as
  unconstrained objects, but neither is a top-level field of
  `AppInitResponse`. Their current frontend access uses casts/assertions and
  separate local types.
- Capability items and groups have partial TypeScript declarations; groups retain
  nested records whose member shape is not fully typed.

`default_route` and `workspace_home` need internal shape contracts, not duplicate
top-level type declarations. `scene_ready_contract` and `page_contracts` need
both a top-level declaration decision and internal shape contracts; their only
current top-level declaration is in YAML.

### 4. Runtime decoding

- No validator enforces the complete response against `system-init.yaml`.
- No complete frontend startup decoder equivalent to
  `decodeContractV2Snapshot` exists.
- Partial decoders already exist and should be reused: Route Authority
  normalization/principal binding, Page Orchestration decoding, Scene registry
  validation, Scene-ready resolution and structured capability assertions.
- `IntentDispatcher` advertises `system.init` contract/schema `2.0.0`, but that
  advertisement is not backed by whole-payload validation.

## Required V2 shape

1. One canonical schema object with `$schema`, `$id`, root `type: object`,
   `required`, `properties`, `additionalProperties: false`, and shared
   `$defs`.
2. Separate response-meta schema from response-data schema.
3. Explicit build/contract modes:
   - boot user mode;
   - preload mode;
   - debug/HUD mode.
   Use `oneOf`/`if-then` only for fields whose presence is truly mode-specific.
4. Reference authoritative sub-contracts instead of repeating unconstrained
   object shells:
   - Identity;
   - RecordContext;
   - NavigationContract;
   - RouteAuthorityContract and entries;
   - Scene registry;
   - SceneReadyContract;
   - PageContracts/PageOrchestration;
   - WorkspaceHome;
   - Capability catalog/groups;
   - Edition/release diagnostic references.
5. Mark compatibility and diagnostic fields as such in the schema description.
   Their continued use must be backed by a consumer or readback authority.
6. Define unknown-field behavior per object. Product/runtime objects should fail
   closed. Versioned extension containers may use a declared extension map.

## Backend enforcement

Add one P0-owned output validator immediately before constructing
`IntentExecutionResult`:

```text
SystemInitPayloadBuilder.finalize(data, meta)
  -> SystemInitSchemaValidator.validate(data, mode=..., contract_version=...)
  -> fail with structured CONTRACT_GAP error
  -> IntentExecutionResult
```

The validator must consume the same schema artifact used by TypeScript
generation/tests. It must not be a duplicate handwritten mini-schema. Validation
must cover the actual response `data` and declared meta fields.

## Frontend enforcement

Replace `intentRequest<AppInitResponse>` plus field-by-field assertions with:

```text
raw response
  -> decodeAppInitResponse(raw)
  -> typed AppInitResponse
  -> session state
```

The decoder should fail closed with an explicit path such as
`navigation.route_authority.primary_actions[3].entry_target`. Existing strict
Route Authority and Page Orchestration decoders should be reused, not
reimplemented.

TypeScript types should be generated from the schema or verified against it so a
hand-edited interface cannot silently drift.

## Acceptance for a later implementation batch

- Schema validation rejects missing required fields, wrong types, unknown root
  fields and invalid mode combinations.
- Backend output validation and frontend decoder both reject the same negative
  fixtures.
- The real current `system.init` artifact validates unchanged.
- Existing route-authority, Scene-ready, page-orchestration and capability
  consumers retain their current behavior.
- The validation error identifies the exact path and declaration layer.
