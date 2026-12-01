# Form Persistence Semantics 01

## Identity

- Baseline: `6d0fd91c784fb30738e2f26e52ad24da17e523d9`
- Branch: `fix/form-persistence-semantics-20261201`
- Formal Product Layer: P0 generic contract vocabulary, with P1 workflow-surface classification
- Modules: `smart_core`, `smart_construction_core`, frontend schema

## Confirmed defect

The business-role create form publishes `form.save` as:

```text
label=保存草稿
kind=persistence
purpose=save_draft
executor=record.save
```

The operation immediately creates a durable `sc.business.role` row in state
`enabled`; no draft state is created and no submit transition is involved. The
page therefore promises a lifecycle that the record does not have.

The root cause is the shared assembler's unconditional generic default. It
hardcodes `save_draft` and `保存草稿` for every create/edit form that has the
required native write permission, even when the owning product face has not
declared a draft-before-submit lifecycle.

## Boundary

- `submit` remains an independent `contract.action` business intent.
- `record.save` supports both ordinary persistence (`save`) and an explicitly
  declared draft persistence (`save_draft`).
- P0 owns the generic meaning and Contract V2 projection.
- P1 owns whether a business model actually has a draft-before-submit lifecycle.
- The frontend consumes the published label and purpose and does not infer either.
- A form without a declared `submit` action publishes ordinary `save`; a form
  that declares `submit` publishes `save_draft` for persistence and keeps
  `submit` as a separate business action.
- An explicit `form_governance.primary_action_purpose` remains authoritative.
- Every effective workflow profile declares one explicit `surface_kind`.
  Missing, invalid or conflicting classification fails closed.
- `business_document` requires a real `submit` method reachable from a declared
  draft state. Other surfaces keep their own native lifecycle and never receive
  an inferred draft-approval purpose.

This is a system-wide rule rather than a business-role exception. The earlier
P1 role-specific override was removed.

## Verified system facts before convergence

| Fact | Authority | Consequence |
| --- | --- | --- |
| 69 effective workflow profiles are published | P1 workflow profile registry merged by P0 | Draft persistence is a workflow-wide capability, not a three-model exception |
| `sc.approval.policy.is_approval_required(model, company)` decides whether an approval chain runs | User/enterprise approval configuration | The same document can advance directly or enter approval without changing frontend semantics |
| `submit_target_state()` returns submitted when approval is configured and approved otherwise | Approval-policy runtime | Direct pass is a configured policy outcome, not a different button intent |
| `direct_handling` previously replaced submit with a model-specific completion action when no approval policy applied | P1 profile and approval-policy runtime | Removed because it made the same business lifecycle expose different user intents by policy |
| Models outside workflow profiles, such as `sc.business.role`, have no draft lifecycle | P1 profile absence | They publish ordinary `save` |
| A method-less workflow `save_draft` action duplicated `form.save` | P1 workflow action catalog | Removed; `form.save` is the only user-visible persistence action |
| Native Odoo operational models (`account.move`, `purchase.order`, `stock.picking`) have no custom approval profile | Native Odoo ownership | They keep their native states and data boundary; no custom approval fields or save-draft purpose are injected |

## Runtime surface classification

The 69 effective profiles are classified explicitly rather than inferred from
model names or defaulted to business documents.

| Surface kind | Count | Profiles |
| --- | ---: | --- |
| `business_document` | 62 | Every profile with the complete draft, submit and policy-routed approval lifecycle |
| `projection` | 2 | `sc.dashboard.cockpit.fact`, `sc.workbench.item` |
| `operational_task` | 2 | `project.risk.action`, `sc.safety.patrol.task` |
| `master_data` | 1 | `sc.hazard.source` |
| `governance` | 1 | `sc.workflow.instance` |
| `product_configuration` | 1 | `sc.edition.release.snapshot` |

The seven non-document surfaces do not publish `保存草稿` or `提交审批`.
They retain their native actions: risk claim/escalate/close, hazard
report/control/close, patrol plan/complete, release candidate/approve/release,
and the existing projection/governance actions.

The resulting source chain is:

```text
workflow profile / business form declaration
  -> Contract V2 form.save purpose and submit business action
  -> frontend persistence or contract.action executor
  -> unified api.data / execute_button
  -> native ACL, record rules and business validation
  -> authoritative record readback
```

## Validation plan

| Gate | Responsibility |
| --- | --- |
| Contract schema and shared vocabulary | `verify.unified_page_contract.v2.schema` |
| Contract producer | `verify.unified_page_contract.v2.assembler` |
| Frontend semantic decoder | `verify.frontend.contract_header_action.unit` |
| Business-role role surface | `verify.business_role.orm` |
| Remote integration | exact-head required PR CI |
| User acceptance after merge | governed daily deployment and `wutao` browser readback |

## Status

Implemented and locally validated:

- Action-semantics vocabulary and schema now publish `save` and `save_draft`.
- Contract V2 defaults generic persistence to `保存 / save`.
- All 69 effective profiles declare an explicit `surface_kind`; 62 business
  documents declare `primary_action_purpose=save_draft` and a reachable
  `submit` action.
- The previous exception map was replaced by one complete classification table;
  unclassified, invalid or conflicting profiles fail contract generation.
- Seven non-document surfaces retain native lifecycles and do not receive an
  inferred draft-approval purpose.
- `submit` remains a separate business action, and approval execution remains
  controlled by user/enterprise approval-policy configuration.
- Explicit `primary_action_purpose` is validated against the shared vocabulary.
- Assembled-contract cache is bumped to v162 with its input digest re-pinned.
- `sc.business.role` has no submit action and now publishes `保存 / save`.

| Check | Result | Evidence |
| --- | --- | --- |
| Contract schema | PASS, 11 tests | `make verify.unified_page_contract.v2.schema` |
| Contract assembler | PASS | `make verify.unified_page_contract.v2.assembler` |
| Workflow action semantics | PASS, 20 tests | `make verify.workflow_action_semantics.guard` |
| Frontend action semantics | PASS | `make verify.frontend.contract_header_action.unit` |
| P0 Contract V2 unit module | PASS, 159 tests | `python3 addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py` |
| Workflow profile registry unit | PASS, 9 tests | Direct module execution |
| Changed ORM scope | PASS, 105 tests across `smart_core` and `smart_construction_core` | `.runtime/test-baseline/1796089526603034545/receipt.json` |
| Full affected local iteration | PASS, 35 executed targets and 1405 tests | `.runtime/frontend-dev-validation/executions/20261201T013551Z-2629297-810181203/receipt.json` |

The workflow adapter removes `direct_handling`: approval configuration changes
whether `submit` stops at an approval phase or continues directly to approved,
but it no longer changes the visible business action into a model-specific
`complete/confirm` shortcut. Native Odoo models remain outside the custom workflow
data boundary.

Remote exact-head CI, merge, deployment and user-visible browser readback remain
pending.
