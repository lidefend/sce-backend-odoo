# SC-CLOSE-01 Scene Envelope

## Objective

Establish one P0 Scene admission envelope for Atomic and Composite scenes and
carry it into the final Contract V2 without replacing the native page identity.

## Boundary

- Formal Product Layer: P0
- Module: `smart_core`
- Standard vs User-Specific: platform-neutral
- No Scene content cleanup, frontend runtime unification, business data or
  deployment changes are part of this batch.

## Acceptance

- Action/menu business delivery requires a valid Scene identity and native target.
- Model-only technical projection carries an explicit exemption envelope.
- `pageInfo.pageId`, `pageInfo.sceneKey`, model and view type retain native page identity.
- The envelope participates in the sealed source identity and ETag.
- Atomic and Composite scenes share one envelope shape.

## Current State

Implementation and affected local validation are complete. The goal remains
`verification_pending` because no exact-head PR CI, deployment or user journey
has been run.

## Implemented Contract

Contract V2 now carries a top-level `sceneEnvelope` with six closed sections:

- `schemaVersion`
- `admission`: `scene` or explicit technical `exempt`
- `identity`: Scene key, atomic/composite organization and definition digest
- `nativeTarget`: native action/menu/model/view route
- `context`: company and allowed-company scope
- `composition`: composition fingerprint and provider references

`pageInfo.pageId` and `pageInfo.sceneKey` remain native page identity. They are
not overwritten with Scene identity.

The same envelope shape is produced for:

- native-delegate Atomic scenes;
- designed Composite scenes;
- model-only technical projections with an explicit exemption reason.

Action/menu page delivery without a valid Scene now fails closed with
`SCENE_ADMISSION_REQUIRED`. Unknown, conflicting or actionless native page
scenes fail with `SCENE_ADMISSION_INVALID`. The envelope is inserted into the
source payload before assembly, so it participates in `sourceSha256`,
`contractSha256` and ETag. The assembled cache version was advanced to
`ui-contract-v2-demand-driven-snapshot-v193` and its input digest re-pinned.

## Architecture Samples

### Atomic: project initiation

A real ORM contract request resolves these native identities from XMLIDs:

- menu `smart_construction_core.menu_sc_project_initiation`
- action `smart_construction_core.action_project_initiation`
- model `project.project`
- native form view

The resulting Contract V2 carries the generated Atomic Scene key, native
action/menu IDs and `project.project` target. The native page identity remains
distinct from the Scene identity.

### Composite: project management

A real ORM `source_type=scene_contract` request for `project.management` returns
the same Contract V2 schema and Scene envelope shape. The envelope records
`organization=composite`, Scene admission and the declared target. This proves
the envelope/protocol unification; rendering-runtime unification remains
SC-CLOSE-02.

## Validation

- Full affected incremental receipt:
  `.runtime/frontend-dev-validation/executions/20261205T071932Z-3401081-868751446/receipt.json`
- Final no-change incremental receipt:
  `.runtime/frontend-dev-validation/executions/20261205T072349Z-3440590-556115832/receipt.json`
- `make ci.local.iteration`: PASS, all required affected targets zero.
- Scene shell compiler: 17 tests.
- UI Contract V2 boundaries/node validation: 52 tests.
- Contract schema: 11 tests.
- Contract assembler: 44 tests.
- Backend contract lifecycle authority: 13 tests.
- Frontend Contract V2 runtime policy: 6 test groups, including 4 Scene
  envelope cases.
- Frontend PR surface: PASS, including strict TypeScript, lint, 271 P0
  contract-producer tests, component driver inventory and contract consumers.
- UI Contract V2 real ORM revalidation: 3 tests, including Atomic
  `project.project` page and Composite `project.management`.
- P0 contract evidence ORM: 3 tests, including real initiation menu/action and
  polymorphic-reference contract.
- Conditioned/cost/workspace/refund feedback ORM: 27 tests.
- `make agent.run.resume`: all seven registered checks reusable.

## Remaining Scope

- SC-CLOSE-02: remove frontend PageOrchestration synthesis and make Composite
  pages consume the same backend Contract V2 through the existing
  decoder/store/runtime.
- SC-CLOSE-03: Scene fact-ownership cleanup.
- SC-CLOSE-04: My Work projection unification.
- SC-CLOSE-05: Scene/native/principal version and invalidation design.
- SC-CLOSE-06: exact-head PR CI, controlled deployment and Practice user
  acceptance.

No budget, database, deployment or product business source was changed.
