# Chatter tracking values timeline fix

## Identity and boundary

- Base: `b27d15ffc598c29fd1fdea084a9e090ecb74e1b5`
- Branch: `fix/fe-chatter-tracking-values-20261129`
- Formal Product Layer: P0
- Layer Target: smart_core chatter timeline contract and generic frontend consumer
- Module: `smart_core`, `frontend`
- Standard vs User-Specific: platform standard

The runtime already stores field changes in Odoo-native
`mail.tracking.value` records. The current `chatter.timeline` projection drops
those records and returns only an empty message body.

## Responsibility

| Item | Decision |
| --- | --- |
| Why here | `smart_core` owns the cross-product timeline projection; the frontend owns generic rendering. |
| Why not elsewhere | The frontend cannot infer changes from model names or free-form text, and no company-specific audit table is needed. |
| Blast radius | Message items with tracked field changes in `chatter.timeline`. |
| Exclusions | Database migration, permissions, write semantics, and company-specific behavior. |

## Required gates

| Gate | State | Owner target |
| --- | --- | --- |
| Exact base/head identity | required | Git preflight |
| Focused timeline contract | required | `verify.smart_core.chatter_timeline.unit` |
| Owning module baseline | required | `verify.smart_core.close_02.module_baseline` |
| Frontend collaboration consumer | required | `verify.frontend.professional_collaboration.unit` |
| Incremental selector | required | `verify.frontend.dev.incremental.unit` |
| Exact-head remote CI | required | protected PR checks |

## Observed defect

For `res.company#1`, Odoo persisted `mail.message#1668` and
`mail.tracking.value#85` with `公司名称` changing from
`四川智汇某某建设集团有限公司` to `中国智汇某某建设集团有限公司`.
The timeline contract returned an empty-body entry labelled `备注`.

## Status

- Focused timeline contract: PASS, 16 tests.
- Owning `smart_core` module baseline: PASS, 509 tests.
  Receipt: `.runtime/test-baseline/1795923329537474481/receipt.json`.
- Native tracking authorization ORM class: PASS, 6 tests.
  Receipt: `.runtime/test-baseline/1795923408679575290/receipt.json`.
- Frontend collaboration unit and browser rendering: PASS, 32 unittest
  cases, 14 browser checks, zero console errors and zero network requests.
- Frontend lint: PASS, zero errors.
- Frontend strict typecheck: PASS.
- Contract fidelity plan: PASS, 44 tests.
- `ci.local.iteration`: PASS, 14 affected targets. Receipt:
  `.runtime/frontend-dev-validation/executions/20261129T034437Z-2725074-530159345/receipt.json`.
- Production frontend builder inside the isolated ORM carrier: PASS.
- Registered `verify.frontend.build`: not run because this worktree has no
  `.env.dev`; its Docker-based production frontend builder passed in the
  isolated ORM run.
- Exact-head remote CI: pending.

## Native coverage boundary

Odoo native tracking is field opt-in, not a blanket ORM audit:

- the model must implement `mail.thread`;
- the field must declare `tracking=True` or a tracking sequence;
- `mail_notrack` / `tracking_disable` context disables the behavior; and
- the projection filters tracking values against fields readable by the caller.

Observed daily-runtime tracked field counts include:

| Model | Tracked fields |
| --- | ---: |
| `res.company` | 7 |
| `res.partner` | 16 |
| `project.project` | 12 |
| `project.task` | 12 |
| `sc.general.contract` | 2 |
| `sc.expense.claim` | 1 |
| `sc.settlement.order` | 4 |

`sc.audit.log` remains required for business actions, state transitions,
idempotency, actor/trace and explicit before/after business summaries that
native field tracking does not represent.

## Implementation

- `chatter.timeline` now declares `mail.tracking.value` as an authority.
- Tracking-only notifications expose an ordered `changes` array with field,
  label, old value and new value.
- Tracking values are bounded to the already-authorized message and filtered by
  model field readability.
- Tracking notifications do not expose reply/delete actions because Odoo does
  not permit modifying messages carrying tracking values.
- The generic frontend timeline parses and renders the structured changes.
