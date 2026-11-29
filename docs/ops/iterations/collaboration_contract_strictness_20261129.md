# Collaboration Contract V2 strictness

## Objective

C02 closes the gap where `runtimeContract.collaboration` is a loose object with
different producer, assembler and consumer understandings.

The existing Contract V2 carrier remains authoritative. This batch only defines
and validates its current wire shape; it does not introduce a new protocol,
intent, handler or view layout.

## Scope

- Explicit collaboration types in the frontend contract model.
- Strict nested Decoder and cross-field checks.
- Formal JSON Schema definitions.
- Assembler validation and complete projection of every accepted key.
- Cache-version re-pin for changed assembly code.
- P4 correction that classifies the existing static render-authority matrix as a
  static proof instead of a zero-test test runner.

Excluded: duplicate capability cleanup, timeline `scope`, action-contract
migration, frontend four-view rendering, database writes and deployment.

## Current identity

- Branch: `fix/collaboration-contract-strictness-20261129`
- Base: `b8afa10d3e1db1e3d39c6123d86fe8d12f1c195a`
- Stage: dirty verification candidate; no commit or remote evidence yet.
- Schema authority: version `2.7.0`, SHA-256
  `e06b8702e18e69f393f02602fa169a283c98af409349fbe36be38f610c91e7c0`.

## Validation plan

| Gate | State | Entry |
| --- | --- | --- |
| exact base/head identity | passed | `make agent.run.resume` |
| TS Decoder positive/negative cases | passed, 35 | `make verify.frontend.contract_v2_runtime_policy.unit` |
| JSON Schema positive/negative cases | passed, 9 | `make verify.unified_page_contract.v2.schema` |
| assembler projection/rejection cases | passed, 5 | `make verify.unified_page_contract.v2.assembler` |
| incremental proof classification | passed, 304 | `make verify.frontend.dev.incremental.unit` |
| frontend decision authority | passed, 21 | `make verify.frontend.decision_authority.unit` |
| affected local iteration | passed, 24 executed + 8 reused, 406 executed tests | `make ci.local.iteration` |
| generated evidence preparation | passed, candidate still unfrozen | `make ci.delivery.freeze.prepare` |
| exact-head remote integration | required | required PR CI |
| runtime/browser/deployment | excluded | no runtime UI behavior or deployment change |

## Defects found and closed during verification

- The shared V2 policy projection whitelist did not recognize the newly formal
  collaboration keys. The keys were registered in the existing whitelist.
- The incremental executor classified
  `verify.frontend.contract_v2_render_authority.unit` as a test because of its
  compatibility suffix, although its recipe emits a static matrix PASS. The
  executor now declares that exact target as a static proof, with a regression
  test; zero-test test targets remain rejected.
- Disabled collaboration branches could skip nested validation in the assembler,
  and the frontend accepted empty optional text or empty UI-label keys. Assembler,
  TS Decoder and JSON Schema now validate present nested values regardless of the
  enabled flag.
- The decision scanner initially treated three contract type members written as
  `intent:` unions as executable intent decisions. The contract now uses named
  semantic aliases for action, file-transfer and timeline values; no non-intent
  value was added to the published intent catalog.
- Contract schema synchronization, cache-input pinning and the remediation source
  hash were re-pinned after these changes.

## Evidence

- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/collaboration_decoder_final.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/collaboration_schema_final.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/collaboration_assembler_final_repin.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/incremental_execution_classification.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/frontend_decision_authority_final.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/frontend_component_driver_takeover_final.log`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/ci_local_iteration_after_component_refresh.log`
- `.runtime/frontend-dev-validation/executions/20261129T061049Z-4126593-785716100/receipt.json`
- `.runtime/agent-runs/COLLABORATION-CONTRACT-STRICTNESS-20261129/logs/ci_delivery_freeze_prepare_final.log`

## Rollback

Revert the type/decoder/schema definitions, assembler validator, cache pin and
tests together. The P4 classification exception can be reverted independently.
No persisted data is changed.
