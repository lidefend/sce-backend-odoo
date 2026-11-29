# Business collaboration foundation

## Scope

- Original baseline: `b4cfb53a4c5ac408e416c6f160c0b64e3a6edff2`
- Replayed onto current main: `1aa7df528186d82749675a38674921c41ac5f8e8`
- Branch: `fix/business-collaboration-foundation-r1r2-20261129`
- Formal Product Layer: P0
- Layer Target: generic business collaboration message lifecycle
- Module: `smart_core`

R1 restores Odoo-native message creation. R2 makes the recipient boundary
explicit: only an active internal user who can read the target business record
may be added as a per-message recipient. R3/R4 add one shared upload policy and
native message attachment relations.

## Required behavior

- Comments use `mail.mt_comment` through `record.message_post()`.
- Internal notes use `mail.mt_note` through `record.message_post()`.
- Notes do not accept or parse notification recipients.
- Explicit users and partners are authorized against the current business
  record, including company isolation and Odoo record rules.
- Authorized recipients remain per-message and do not become followers.
- A reply parent must belong to the same model and record.
- Immediate SMTP delivery is suppressed in this foundation batch; inbox and
  Bus remain native Odoo effects of `message_post()`. Email delivery results
  are not asserted here and remain a later notification-policy concern.
- File upload is enabled only for allowlisted models and executes the same
  contract byte limit and accepted MIME declaration used by page contracts.
- Uploaded attachments and message attachments are distinct relationships:
  the business record relation and `message_attachment_rel` are both retained.

## Exclusions

- No Contract V2 schema change.
- No frontend change.
- No Discuss, Bus subscription, unified message center or global message
  migration.
- R3/R4 add upload-policy and message-attachment behavior; attachments are not
  redefined as formal archives.

## Validation plan

| Layer | Entry | Responsibility |
| --- | --- | --- |
| Identity | Git preflight + `make agent.run.resume` | Bind the exact baseline, branch and owned dirty scope before further edits |
| L1 | `make verify.smart_core.chatter_post.unit` | Native delegation and fail-closed unit behavior |
| L1 | `make verify.smart_core.file_upload.unit` | Upload allowlist, MIME, byte-limit and native message relation boundaries |
| L2 | `verify.changed_tests.orm` | Real ORM, subtype, notification and recipient authorization through the registered changed-test lane |
| Selection control | `verify.frontend.dev.incremental.unit` | The changed `chatter.post` handler selects its owning focused test instead of an unmapped-path block |
| Coverage registry | `verify.test.coverage.registry` | The new real-ORM tag has an explicit on-demand disposition and a current generated snapshot |
| Owning module baseline | `verify.smart_core.close_02.module_baseline` | Existing `smart_core` behavior remains valid; execution is deferred to exact-head PR CI |
| Affected existing family | `/smart_core:TestOdooNativeAlignmentBoundaries` | Existing native-alignment consumer of `chatter_post`; execution is selected by the local impact plan |
| Contract/schema/consumer | excluded | R1/R2 changes execution semantics only; no Contract V2, intent schema or frontend shape changes |
| Frontend lint/type/build | excluded | No frontend source changes |
| Runtime/browser journey | excluded | No page layout or frontend interaction change; the affected backend behavior is proved through the governed real-ORM lane |
| Remote required checks | required | Exact-head protected PR checks, including owning-module integration coverage |
| Local plan | `make ci.local.iteration` | Affected backend, contract and governance targets |
| Remote | exact-head required PR CI | Owning-module and integration coverage |

## Status

R1/R2/R3/R4 implementation and local targeted verification have passed. No
schema migration, deployment or persistent-data change was made.

| Check | Result |
| --- | --- |
| Governed main sync | PASS; replayed `b7bf8b029` onto main `1aa7df528`, producing `b26e638e4` with no semantic conflicts |
| `verify.smart_core.chatter_post.unit` | PASS, 11 tests after attachment linkage |
| `verify.smart_core.file_upload.unit` | PASS, 8 tests |
| `verify.changed_tests.orm` | PASS, 12 real-ORM tests |
| `verify.frontend.dev.incremental.unit` | PASS, 307 tests |
| `verify.test.coverage.registry` | PASS, 21 tests |
| `verify.native_advisory.unit` | PASS, 71 tests |
| `verify.frontend.contract_fidelity.plan.unit` | PASS, 44 tests |
| `verify.unified_page_contract.v2.assembler` | PASS, 5 tests |
| `ci.local.iteration` | PASS; 20 affected backend, contract and governance targets executed |
| `verify.smart_core.close_02.module_baseline` | `deferred_remote`; exact-head PR CI owns the module baseline |

Original logs are stored under
`.runtime/agent-runs/BUSINESS-COLLABORATION-FOUNDATION-01-R1R2/`; generated
reports and test databases are not tracked.

The existing frontend note composer can still offer reminder recipients.
Selecting one for a note now receives the intentional fail-closed HTTP 400
until the later shared-contract/frontend batch removes that control for notes.
Normal comments and notes without recipients are supported.

R3/R4 now enforce the same server-owned upload policy in all page contract
producers and the write handler. Verified uploads remain attached to the current
business record, and comments carrying those attachments create native
`message_attachment_rel` rows. Cross-record attachment ids fail before message
creation.

The future EXT-01 external-channel collection topic is recorded as product
direction only and is excluded from this batch.
