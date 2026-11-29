# Collaboration timeline scoped queries

## Objective

C04 makes the existing `chatter.timeline` intent expose bounded collaboration
data scopes without creating new intents or per-view handlers.

## Scope

- Supported explicit scopes: `activity`, `todo`, `attachments`, `audit`.
- Requests without `scope` preserve the existing merged timeline.
- Explicit scopes return authoritative totals for the selected category.
- The Contract V2 collaboration timeline declaration names its available scopes
  and default scope.
- Existing server-side audit authorization remains mandatory.

Excluded: frontend four-view layout, new action execution machinery, timeline
database changes, deployment and user acceptance.

## Current identity

- Branch: `fix/collaboration-timeline-scope-20261129`
- Base: `66ccf714ef6eb6ea7661616c9b47c1d84de1bb33`
- Stage: active dirty candidate.

## Validation plan

| Gate | State | Entry |
| --- | --- | --- |
| exact base/head identity | passed | `make agent.run.resume` |
| handler scope and pagination | passed, 21 tests | `verify.smart_core.chatter_timeline.unit` |
| Contract V2 schema | passed, 9 tests | `verify.unified_page_contract.v2.schema` |
| Contract assembler | passed, 5 tests | `verify.unified_page_contract.v2.assembler` |
| frontend decoder | passed, 36 tests | `verify.frontend.contract_v2_runtime_policy.unit` |
| professional collaboration | passed, 32 tests | `verify.frontend.professional_collaboration.unit` |
| real ORM authorization/scopes | passed, 9 tests | governed `local.test.test` |
| affected local iteration | passed, 36 targets, 840 tests | `make ci.local.iteration` |
| generated evidence preparation | passed | `make ci.delivery.freeze.prepare` |
| exact-head remote integration | required | required PR CI |
| browser/four-view layout | excluded | C05 |

## Rollback

Revert the handler scope branch, contract scope declaration and focused tests
together. No persisted data changes.

## Implementation

- `chatter.timeline` accepts explicit `activity`, `todo`, `attachments` and
  `audit` scopes while preserving the legacy merged request when `scope` is
  absent.
- Explicit scopes query only their declared source, page it, and return a full
  scope total instead of page-local category counts.
- Timeline items declare `at_kind=occurred|created|due`.
- Contract V2 declares `scopes` and `default_scope=activity`; Decoder, Schema and
  Assembler reject unknown or cross-field-inconsistent declarations.
- Existing audit authorization remains mandatory and is skipped entirely for
  non-audit scopes.

## Evidence

- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/chatter_timeline_unit_retry.log`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/schema_retry.log`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/assembler.log`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/frontend_contract.log`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/chatter_timeline_scope_orm.log`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/ci_local_iteration_retry.log`
- `.runtime/frontend-dev-validation/executions/20261129T075217Z-984202-121162819/receipt.json`
- `.runtime/agent-runs/COLLABORATION-TIMELINE-SCOPE-20261129/freeze_prepare.log`
