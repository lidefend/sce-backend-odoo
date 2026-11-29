# Collaboration audit authorization P0

## Objective

Close the `chatter.timeline` audit authorization bypass identified by
COLLABORATION-CONTRACT-AUDIT-01. `include_audit` remains a query preference;
server-side capability authorization alone decides whether `sc.audit.log`
content may be returned.

## C00 mainline delta

- Audit baseline: `b27d15ffc598c29fd1fdea084a9e090ecb74e1b5`.
- Current main and C01 base: `7e8add63e348c2eeb53b787a7248dc6effa7fd61`.
- PR #1053 added native `mail.tracking.value` projection and tests.
- It did not change the audit authorization branch, Contract V2 producer,
  assembler, TypeScript types/decoder, frontend collaboration contracts, or
  existing `chatter.timeline` callers.
- The original P0 remains reproducible at current main: `include_audit=true`
  reaches `sc.audit.log.sudo()`, while the declared audit capability remains
  `governance.runtime.audit`.

## Ownership

- P0 `smart_core`: generic collaboration-audit authorization hook declaration
  and fail-closed handler consumption.
- P1 `smart_construction_core`: resolve the hook from the existing
  `governance.runtime.audit` capability definition.
- Excluded: frontend, Contract V2 schema, timeline scope pagination, audit ACLs,
  audit record-rule changes, persistent database writes, deployment and PR.

## Acceptance

- A project-read user receives messages, activities and attachments but no
  audit items.
- An executive role with `governance.runtime.audit` receives audit items.
- Missing or failing authorization resolution omits audit without breaking the
  rest of the timeline.
- `include_audit=false` still suppresses audit for authorized callers.
- Focused pure tests, hook-contract checks and the real ORM role test collect and
  pass non-zero.
- The P0 contract-producer evidence hash for `chatter_timeline.py` is refreshed
  because the handler authorization input changed; its assertion remains exact.

## Validation plan

| Gate | State | Entry |
| --- | --- | --- |
| exact base/head identity | pending | Git preflight |
| focused handler behavior | required | `make verify.smart_core.chatter_timeline.unit` |
| extension hook contracts | required | `make verify.extension.hook_contracts.unit` |
| affected ORM capability and authorization family | required | `make verify.daily.permission_truth.capability.orm` |
| existing form-surface audit gate | diagnostic_passed | `local.test.test` with `TestFormStructureSurfaceCapabilityOrm`, 4 tests |
| smart_core owning-module baseline | deferred_remote | exact-head PR CI |
| smart_construction_core owning-module baseline | deferred_remote | exact-head PR CI |
| frontend/runtime journey | excluded | no frontend or user-visible layout change |
| database migration | excluded | no schema or persisted-data change |

## Rollback

Revert the hook declaration, handler gate, product hook implementation and
focused tests together. The change does not write or migrate audit, project or
business records.

## Implementation

- `smart_core` now declares the single-owner
  `smart_core_authorize_collaboration_audit` hook.
- `chatter.timeline` treats `include_audit` as a query preference and resolves a
  separate server authorization decision after parent-record visibility and
  business-scope checks.
- Missing hook output, denial, or hook failure omits audit while preserving the
  remaining timeline.
- `smart_construction_core` resolves the hook from
  `governance.runtime.audit`; the same helper now feeds the audit sub-surface
  authorization, eliminating a second capability interpretation.
- Focused tests assert that project readers receive no audit, executive users
  receive audit, and explicit skip remains effective.
- The P0 remediation design's exact source hash for `chatter_timeline.py` moved
  from `3796e92a...` to `4ec778fc...`.

## Verification results

| Check | Identity | Result |
| --- | --- | --- |
| `verify.smart_core.chatter_timeline.unit` | 19 tests | PASS |
| `verify.extension.hook_contracts.unit` | 9 tests | PASS |
| `verify.daily.permission_truth.capability.orm` | 94 ORM tests, including 8 timeline authorization cases | PASS |
| existing `TestFormStructureSurfaceCapabilityOrm` diagnostic | 4 ORM tests | PASS |
| `ci.local.backend.iteration` | 9 affected targets, governance through page-finalize | PASS |
| `audit.verification.lane_coverage.check` | frozen identity set unchanged | PASS |
| `ci.delivery.freeze.prepare` | generated evidence refresh and assertions | PASS |

An initial temporary authorization test entry used a separate Compose project
and failed before test execution because Docker's predefined address pools were
exhausted. The check was not counted as passed. The same source behavior was
then executed through the already registered worktree-scoped `local.test`
project and the permission-truth lane, which passed with non-zero ORM tests.

The module-wide `smart_core` and `smart_construction_core` baselines remain
`deferred_remote`; they are required on the exact PR HEAD against current main.
No frontend, browser, deployment or persistent-database verification is claimed.

Freeze preparation refreshed the informational complexity report and split-plan
queue for `core_extension.py`; both are included in the candidate scope.
