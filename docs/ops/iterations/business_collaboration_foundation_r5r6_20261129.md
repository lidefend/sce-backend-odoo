# Business collaboration foundation R5/R6

## Scope

- Baseline: `ba8a46bd4397f5393c0ef82be27d93d7761e565f`
- Branch: `fix/business-collaboration-foundation-r5r6-20261129`
- Formal Product Layer: P0
- Layer Target: generic collaboration timeline projection and shared frontend consumption
- Modules: `smart_core`, `frontend`

## Required behavior

- Message timeline entries expose authorized attachments linked through
  Odoo-native `message_attachment_rel`.
- Comment composition supports choosing, uploading and submitting message
  attachments with the existing `chatter.post` intent.
- Internal notes do not offer notification recipients.
- Upload controls consume the declared byte limit and accepted MIME types.
- Existing shared Contract V2 and collaboration components remain the only
  frontend runtime.

## Exclusions

- No new intent or message store.
- No Bus, Discuss or unified inbox work.
- No external channel ingestion.
- No archive-management model.

## Validation plan

| Gate | State | Owner target |
| --- | --- | --- |
| Focused backend timeline | required | `verify.smart_core.chatter_timeline.unit` |
| Focused frontend collaboration | required | `verify.frontend.professional_collaboration.unit` |
| Real ORM attachment relation | required | changed-test ORM lane |
| Contract producer/consumer | required | affected contract checks via `ci.local.iteration` |
| Owning module baselines | deferred remote | exact-head PR CI |
| Browser journey | required after code convergence | existing governed collaboration browser checks |

## Status

Contract gap audit completed:

- timeline message entries do not project their native attachments;
- note mode currently exposes recipient controls that the backend rejects;
- upload controls only consume `max_bytes`, not `accepted_types`;
- comment submission does not carry message attachment ids.

Implementation converged locally. No migration or deployment is planned.

## Local validation

| Gate | Result | Observed evidence |
| --- | --- | --- |
| `verify.smart_core.chatter_timeline.unit` | PASS | 22 tests; only native message attachments readable by the acting user are projected; other-record attachments receive no download intent |
| `verify.frontend.professional_collaboration.unit` | PASS | 38 tests; model contract cases and SSR component cases pass |
| Collaboration browser behavior | PASS | Chromium 147 checks=17, console errors=0, network requests=0, authorized message attachment opened |
| `verify.unified_page_contract.v2.assembler` | PASS | 5 tests; recipient capability is accepted and validated; cache version v137 |
| `verify.changed_tests.orm` | PASS | 4 real-ORM tests; comment and internal-note attachments pass through native `message_attachment_rel` and timeline readback |
| `verify.frontend.dev.incremental.unit` | PASS | 307 tests for affected selection, reuse, interruption and handoff behavior |
| `ci.local.iteration` | PASS | all 47 affected targets executed; receipt `.runtime/frontend-dev-validation/executions/20261129T140504Z-577522-670334224/receipt.json` |
| `ci.delivery.freeze.prepare` | PASS | Generated semantic, inventory, complexity, split-plan and decision-authority evidence refreshed; content-bound preflight passed |

The affected-set planner is the authority for the 47-target list. Existing lint
warnings are non-blocking and remain outside this batch. Owning-module baselines
are deferred to exact-head remote PR CI as required by the repository policy.

## Current exact next step

Commit the reviewed scope, publish it as one R5/R6 PR through the governed entry,
and verify the required checks bind to that exact PR HEAD before merge. The batch
remains `verification_pending` until those remote checks are observed successful.

## PR #1062 remote recovery

Exact-head remote CI initially passed 12 checks, then failed
`frontend_release_gate` because the real payment-request page stopped with
`TypeError: Cannot read properties of undefined (reading 'value')`.

Classification: `product_defect` in the frontend consumer wiring.

Root cause:

- `useRecordActionPresentation` declared `messageAttachmentFiles`,
  `selectMessageAttachment` and `removeMessageAttachment`;
- `ContractFormPage` did not forward those dependencies;
- the collaboration panel then evaluated `messageAttachmentFiles.value` against
  `undefined`.

The fix forwards the state and listeners, and
`frontend_professional_collaboration_guard` now rejects the same omission.

Post-fix local validation:

- collaboration browser behavior: PASS, 17 checks, no console error or network
  request;
- strict frontend typecheck: PASS;
- canonical form presenter and create-record journey: PASS;
- `ci.local.iteration`: PASS, 42 affected targets executed;
- component-driver inventory: refreshed and verified.

Current next step: commit this wiring fix, update existing PR #1062, and wait for
required checks on the new exact head.
