# Collaboration four-view frontend consumption

## Scope

- Baseline: `d0d1c1951af42a8b4ad206809609d8dbf62684d1`
- Branch: `fix/collaboration-four-view-20261129`
- Layer: P0 generic frontend contract consumer
- Module: `frontend/apps/web`

The already merged Contract V2 collaboration declaration owns the available
timeline scopes, default scope and page size. This batch only changes how the
generic frontend presents and navigates those declared facts.

## Required behavior

- Render only the scopes declared by `runtimeContract.collaboration.timeline`.
- Start at the declared default scope.
- Request one explicit scope at a time with the declared page size.
- Keep pagination and the server-returned total per scope.
- Render audit only when the collaboration surface and the contract permit it.
- Fail closed instead of inventing a missing scope, count or permission.

## Explicit exclusions

- No backend handler, contract, schema or permission changes.
- No database migration, deployment or user acceptance claim.
- No project-, role- or customer-specific collaboration semantics.

## Planned verification

| Gate | Responsibility | Entry |
| --- | --- | --- |
| Frontend static and model checks | Local targeted | `make verify.frontend.professional_collaboration.unit` |
| Contract presentation checks | Local targeted | `make verify.frontend.native_collaboration_presentation.unit` |
| Visible collaboration components | Local browser | `make verify.frontend.collaboration_primitives.browser` |
| Affected local plan | Local targeted | `make ci.local.iteration` |
| Exact candidate integration | Remote PR | Required PR checks on current head/base |

## Status

Implementation is locally verified. No backend or persistent runtime state has
changed.

## Local results

| Check | Result | Evidence |
| --- | --- | --- |
| `make ci.local.iteration` | PASS, 19 affected targets | `.runtime/agent-runs/COLLABORATION-FOUR-VIEW-20261129/ci_local_iteration.log` |
| `make verify.frontend.professional_collaboration.unit` | PASS, 35 Python tests plus TypeScript/model and SSR component checks | `.runtime/agent-runs/COLLABORATION-FOUR-VIEW-20261129/professional_collaboration.log` |
| `make verify.frontend.native_collaboration_presentation.unit` | PASS | `.runtime/agent-runs/COLLABORATION-FOUR-VIEW-20261129/native_presentation.log` |
| `make verify.frontend.collaboration_primitives.browser` | PASS, four declared views and readonly boundary | `.runtime/agent-runs/COLLABORATION-FOUR-VIEW-20261129/collaboration_browser.log` |
| `make verify.frontend.style_system.guard` | PASS, no new local styling or hardcoded color | iteration log |
| `make verify.frontend.contract_basis.unit` | PASS, open defects 0 | iteration log |
| `make verify.frontend.decision_authority.unit` | PASS, unclassified findings 0 | local command log |

The view switcher uses the formal `ScTabs` adapter. No new collaboration-local
CSS rule or inline style was retained; spacing remains owned by the existing
design-system composition and parent grid.

The first browser attempt exposed a validation-harness selector ambiguity.
The next attempt exposed a real component-composition defect: attachment upload
and attachment timeline were mutually exclusive template branches. The final
composition renders both, and the rerun passed with no browser console errors.

## Remaining work

- Review generated evidence changes and commit the exact C05 candidate.
- Publish the PR and wait for all required exact-head checks.
- Deployment and user acceptance are not part of this batch and remain not run.
