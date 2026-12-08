# SystemInit V2 schema and runtime validation design

This is a design only. No schema or source was modified.

## Current implementation facts

- The current isolated response contains 28 top-level data fields.
- `contracts/schemas/system-init.yaml` defines only four root properties:
  `navigation`, `user`, `scene_ready_contract`, `page_contracts`.
- Only `navigation` and `user` are required.
- It does not set `additionalProperties: false`.
- `scene_ready_contract` and `page_contracts` are unconstrained objects.
- Navigation and Route Authority shells are typed, but nav items and route bucket
  entries are unconstrained arrays.
- `AppInitResponse` currently declares 19 top-level properties. The handler and
  builders can emit additional startup fields, including `nav_meta`,
  `navigation`, `scenes`, `scene_ready_contract`, `page_contracts`,
  `edition_runtime`, `scene_validation_recovery_strategy`,
  `workspace_home_ref`, `record_context`, `contract_negotiation` and others.
- `session.ts` uses extra intersection types and casts for fields absent from
  `AppInitResponse`, including `scenes`, `scene_version`, `page_contracts`,
  `scene_ready_contract`, `scene_governance`, `workspace_home`, `nav_meta`,
  `default_route`, `scene_validation_recovery_strategy` and navigation details.
- No runtime validation against `system-init.yaml` was found. There is no full
  frontend startup decoder equivalent to `decodeContractV2Snapshot`.
- `IntentDispatcher` advertises `system.init` contract/schema `2.0.0`, but that
  advertisement is not backed by whole-payload validation.
- The current 28-field sample validates against the sparse YAML because unknown
  top-level fields are allowed; 24 actual fields are absent from the schema
  definitions. Thirteen actual fields are absent from `AppInitResponse`.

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
