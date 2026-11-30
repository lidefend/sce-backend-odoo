# Native Intent Write Authority - 2026-11-30

## Scope

- Goal: `NATIVE-INTENT-WRITE-AUTHORITY-20261130`
- Branch: `fix/native-intent-write-authority-20261130`
- Baseline: `9b57b93638c93f3a15569cdcbfd4acf7705f1932`
- Formal Product Layer: P0 platform kernel, with P1 hook cleanup and P4 audit synchronization.
- Layer Target: generic `api.data.create` / `api.data.write` intent authorization.
- Modules: `smart_core`, `smart_construction_core`.
- Standard vs User-Specific: platform standard.
- Contract impact: none. This candidate does not change models, schemas, views, frontend contracts or frontend sources.

## Decision

The temporary per-model/per-field generic write allowlist is removed. Ordinary
generic create/write requests are authorized by native Odoo model ACLs, record
rules and model-owned guards. Dedicated runtime-configuration models continue
to require their dedicated lifecycle intents.

The generic write channel remains a single intent proxy. No replacement
allowlist, model-name inference, frontend permission logic or second
authorization engine is introduced.

Generic execution intents are now a closed P0 surface and execute through
`NativeOperationProxy`. Public intent identity is an operation/capability name,
not a model name. Existing model-bound intents are frozen migration debt in
`scripts/verify/baselines/intent_model_bound_migration_v1.json`; new entries and
aliases that begin with a declared Odoo model are rejected by
`verify.intent.execution_boundary.guard`.

## Validation responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| exact base/head identity | required | dirty-scope run preflight | always |
| owning module baseline coverage | deferred_remote | exact-head PR CI | P0/P1 behavior changed |
| existing affected test families | required | affected planner and owning-module CI | dependency map changed |
| focused changed tests | required | `make ci.local.iteration` | native ACL/rule behavior |
| contract/schema/consumer | excluded | not applicable | no contract or frontend change |
| runtime/browser journey | deferred_after_merge | daily `wutao` role journey | user-visible acceptance follows successful deployment |
| remote required gates | required | exact-head required PR CI | publication and merge |

## Implementation

- Removed `ApiDataWriteHandler.ALLOWED_MODELS`, extension-hook lookup, field filtering and
  custom-field allowlist expansion.
- Preserved model existence, unknown-field, project/company scope, idempotency and
  dedicated-config-model checks.
- Preserved native `check_access_rights("create"/"write")` and
  `check_access_rule("write")` calls.
- Removed the obsolete P1 write-allowlist contribution and hook declaration.
- Routed generic write, unlink, batch, onchange and button access checks through
  `NativeOperationProxy`.
- Removed the generic unlink model allowlist and state policy from execution;
  native ACL, record rules and model-owned unlink guards are authoritative.
- Inlined the unsaved Odoo `NewId` matcher so the generic modifier module remains
  load-time environment-blind while preserving its runtime semantics.
- Updated tests and registry audit metadata to describe native ACL/rule authority.

## Exclusions

- No ACL, group, record-rule or role-assignment changes.
- No file upload, file download or unlink policy changes.
- No persistent database migration.
- No deployment before exact-head CI passes.

## Result

Status: `verification_pending`

Local affected validation passed: 41 targets executed with zero failure. This
includes native write/unlink/batch ACL and record-rule coverage, button and
onchange authority, file upload, extension lifecycle, model-bound intent
freezing, frontend NewId semantics and contract assembly cache invalidation.

Exact-head PR integration, deployment and `wutao` browser acceptance remain
separate later states.
