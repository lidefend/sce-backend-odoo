# SystemInit Contract Integrity Audit

## Outcome

Current `system.init` has a working producer/consumer chain, but its formal
envelope is not governed as one contract. Navigation has strong subsection
checks, while the overall response has no complete live Schema and no unified
runtime decoder.

The runtime sample was generated from backend source
`cea1d4297141b42ce7c3185780083e46fedb1874`. Consumer and validation facts were
rechecked against current main `e87c8ff6e4586da8fab25c1ace334753f83fe7a7`,
including the product-page Scene contract convergence.

## Findings

### SI-01 — Top-level Schema is incomplete

- Priority: P0
- Evidence: `contracts/schemas/system-init.yaml` declares 4 of 28 observed fields.
- Risk: unknown and missing fields cannot be detected from the startup envelope.

### SI-02 — Type and schema coverage diverge

- Priority: P0
- Evidence: `AppInitResponse` directly intersects 15/28 fields; 13 observed fields
  are undeclared, while 4 declared fields do not appear in the sample.
- Risk: TypeScript gives false confidence and cannot act as the runtime contract.

### SI-03 — No unified runtime response decoder

- Priority: P0
- Evidence: `session.ts` mixes direct access, manual maps, a local record-context
  normalizer and type assertions. No complete `AppInitResponse` decoder was found.
- Risk: malformed top-level envelopes are accepted until a nested consumer fails.

### SI-04 — Mode boundaries are implicit

- Priority: P0
- Evidence: boot/preload/debug and user/HUD are controlled in handler branches,
  but no Schema declares conditional-required or forbidden fields.
- Risk: diagnostics can leak into user mode or startup fields can disappear
  without a contract error.

### SI-05 — `preload` and debug governance delivery are disconnected

- Priority: P1
- Evidence: source attaches `preload` but it was not observed in the delivered
  responses. In debug mode, `scene_governance` is produced first as an
  intermediate top-level object, then transported only as
  `startup_inspect.scene_governance`. `session.ts` defines `sceneGovernance` and
  reads `result.scene_governance`; `AppShell.vue` and `SceneHealthView.vue` read
  the store value. No effective assignment connects the nested transport to the
  store.
- Risk: the UI has read sites but no demonstrated data path. Keeping the store
  and UI while missing the assignment can make a diagnostic feature appear
  implemented when it is disconnected.

### SI-06 — Version carrier mismatch

- Priority: P1
- Evidence: the response publishes `version.scene_version`, while `session.ts`
  reads nonexistent top-level `scene_version` / `sceneVersion`.
- Risk: the store's `sceneVersion` remains null and provides no reliable
  lifecycle identity.

### SI-07 — Several startup fields have no current web consumer

- Priority: P1
- Evidence: no direct web startup consumer was found for `intents`,
  `role_surface_provider_meta`, `scene_channel`, `scene_contract_ref`, `version`,
  `init_meta`, `scene_action_surface_strategy`, `edition_runtime`,
  `dictionary_data_meta` or `contract_mode`; `role_surface_map` is stored but not read.
- Risk: startup payload contains data with unclear delivery necessity.
- Constraint: other clients and backend diagnostics may still consume them;
  removal requires owner review.

### SI-08 — Guards cover nested behavior but not envelope closure

- Priority: P1
- Evidence: navigation, release preview, home/page orchestration and mode
  stability have guards; no guard executes `system-init.yaml` and no guard maps
  every top-level field to producer and consumer.
- Risk: local regressions can pass all existing guards while the declared
  startup contract remains incomplete.

### SI-09 — Navigation design statements need source-level qualification

- Priority: P1
- Evidence: `domain` and `context` are still copied into action meta by
  `router/index.ts`; entry `source` is compared by
  `canonicalNavigation.ts`. They cannot be classified as no-consumer fields from
  the older design document.
- Risk: field-removal work based on the design document would break current
  page admission and canonical navigation validation.

### SI-10 — Scenario Surface mirror has different backend and user boundaries

- Priority: P1
- Evidence: `NavigationContractCompiler` creates `scenario_surface.nav` for
  Scene-shell/route compilation, while the user projection removes it and the
  Web session consumes only `tree.centers`.
- Risk: treating the user-response absence as proof that the backend carrier is
  unused would remove an input still needed before response projection.

## Deferred work

- No product source change in this batch.
- No schema or decoder implementation in this batch.
- No field deletion.
- Database-level cache and incremental update remain a later qualification task.

## Validation evidence

| Check | Result | Evidence |
| --- | --- | --- |
| real SystemInit user/boot sample | passed | 28 fields, 295,641 compact bytes, SHA-256 `64591df0...` |
| boot/on-demand/preload/debug/HUD mode sampling | passed | all five handlers returned success; mode matrix records 27/28/28/28/31 fields |
| audit metadata | passed, 18 tests | `verify.agent.ledger.unit` |
| navigation delivery guards | passed, 222 tests | `verify.backend.navigation_delivery.unit` |
| SystemInit menu/dictionary boundary | passed, 7 tests | `verify.system_init.menu_boundary.guard` |
| frontend nested home/page consumers | passed | both nested orchestration guards |
| navigation and Route Authority source audit | passed | `navigation_authority_audit.md`; sampled buckets and current consumers traced |
| action-surface strategy payload | static pass; live not run | live branch skipped because no governed `E2E_BASE_URL` was supplied |
| `scene_governance` consumer-chain source audit | passed | producer, transport, store and UI read sites traced; end-to-end assignment is disconnected |
| documentation links | passed | `verify.docs.links` |
| affected incremental iteration | passed | backend/governance planner and all selected targets exited zero |

## Next review boundary

Review the field classifications and the two anomalous conditional carriers
before authorizing the SystemInit V2 Schema and unified decoder implementation.
