# P1 Product Handling Capability Contract 2026-12-01

## Ownership

- Formal Product Layer: P1 construction industry product, supported by P0 Contract V2 projection
- Layer Target: explicit product handling menu -> native window action/model/view facts -> delivered Contract V2
- Modules: `smart_core`, `smart_construction_core`
- Standard vs User-Specific: construction industry standard
- Why Here: P1 owns the formal handling menus, actions and views; P0 owns the generic projection that must preserve their identity.
- Why Not Elsewhere: the frontend and verification tools cannot infer missing action identity, view identity or permissions.
- Exclusions: no browser journey, no user-acceptance claim, no disabled-scenario activation, no production or customer-tenant mutation.

## Delivery Standard

The current round uses the backend product-delivery standard:

```text
Odoo configuration facts
  -> atomic capability maturity for one native action family
  -> delivered Contract V2 alignment
```

Browser rendering and end-user acceptance remain a later layer and are not
required to establish this round's backend contract conclusion.

Atomic capabilities do not inherently require menus. Buttons and other native
actions remain valid atomic capabilities in their own families. A product
handling capability does require one explicit menu entry.

## Fact Boundaries

| Fact | Canonical carrier | Meaning |
|---|---|---|
| Product handling entry | `ir.ui.menu` XML | Stable menu identity, hierarchy, groups and bound action |
| Native action | `ir.actions.act_window` XML | Target model, declared view modes, explicit views, search view, domain and context |
| Native view | `ir.ui.view` XML | Model, view type and arch |
| Permission | ACL CSV and record-rule XML | Model/record access |
| Contract | generated Contract V2 | Transport projection only; never a replacement product fact |
| Atomic capability identity | `sc.capability` XML | Capability declarations for composed role handling |

`menu_business_taxonomy.xml` contains both menu facts and action facts. It does
not bind a menu directly to a view type. The menu binds an action; the action
declares view modes; Odoo resolves explicit action views or model default views.

## Defects Corrected

- Role-version opening now retains the declared window action and hidden menu identity across navigation.
- Role audit rows now expose a read-only human-readable detail surface without raw JSON widgets.
- Atomic capability maturity is derived from installed modules, models, views, actions, menus, groups, ACL, rules and methods.
- Contract V2 now carries resolved default view IDs for every declared action view mode instead of publishing `viewId=0` as ready.
- Native form projection now retains the action identity, ordered view set and menu entry refs instead of dropping them during canonicalization.
- The comprehensive cost action declares `graph`; its missing graph view is now supplied by a real Odoo graph view rather than deleting the declared product intent.
- Relation authority is validated per native occurrence. A readonly occurrence no longer poisons an editable occurrence of the same field, and a child subview cannot change its parent field's authority by reusing a field name.
- Subview relation creation is now tightened from native `policies.can_create`, `capabilities.can_create` and `create=false`. `edit=false` no longer incorrectly denies creation.
- A tightened relation authority is written consistently to `fieldInfo`, node `componentConfig`, widget `componentConfig` and the delivered `fieldDescriptor`; no consumer receives a stale copy.
- Embedded native widgets remain `type=widget` layout nodes. Their occurrence identity, semantic type, option resolution, payload schema and payload source authority are checked separately from field descriptors.
- Editable Contract V2 forms are checked separately from readonly native action projections. This exposes the platform persistence action instead of hiding it behind a readonly contract.
- `form.save` now has a constrained semantic contract: `save` or `save_draft`, executor `record.save`, matching create/write target, stable backend identity, source trace and button status. A form that publishes `submit` must publish `save_draft` for persistence.
- Contract-derived tree row navigation no longer claims `native_tree_row_action` without a native button occurrence. It is published as `contract_tree_row_action`.
- Non-native actions are checked for stable identity, intent, source channel and source trace. Business/object execution requires semantics declared by the single shared vocabulary.
- Page-level state is computed as the intersection of model ACL, record rules, native View capabilities and action-context restrictions. `<form edit="false">` now lowers `effectiveRecordCapabilities.write` for every view family and, on an edit request, lowers `effectiveRenderProfile` to `readonly`.
- The real `menu_sc_enterprise_initialization` form is the representative page-readonly sample: its effective native form declares `create`, `edit` and `delete` denied, and Contract V2 projects all three denials.
- The form consumer now requires `effectiveRecordCapabilities`; an existing contract that omits the effective verdict raises `ContractGapError` instead of silently disabling the page.
- `buildContractFormActions` retains the platform `form.save` rule even though its trigger is `submit`, and carries the full target/intent into semantics validation. Save availability now comes from that declared action rather than rights alone.
- Save button labels, “save before submit” guidance, validation feedback and collaboration copy consume the declared `form.save` label. Dispatch identity remains the stable technical `record.save` executor.
- Native modifier evaluation now resolves every declared field through `resolveDeclaredModifierFieldValue(snapshot, live, field)`, so live form values and the contract snapshot use one ordered authority.
- The frontend contract-basis ledger now binds page effective state and platform form persistence: 45 declaration bindings, 9 mechanism exemptions, 3 registered logic sites and 0 open defects.
- P0 contract-producer source-evidence hashes were re-pinned to the current assembler and Contract V2 handler after the semantic changes, preventing stale source authority.

## Backend Conclusion

The registered product handling matrix reads all 142 formal entries in
`docs/product/frontend_business_entry_acceptance_v1.csv` and checks:

- explicit menu exists and binds the declared action;
- action is a registered native window action for the declared model;
- owning module and model are present;
- every declared action view mode is represented by a real model/view fact;
- every explicit action view and action search view matches that fact;
- admin surfaces use the backend nav projection and compatibility refs;
- the delivered Contract V2 carries matching action XMLID, action ID, model and menu entry;
- all supported native view types (`tree`, `form`, `kanban`, `pivot`, `graph`, `calendar`, `gantt`, `hierarchy`, `activity`, `dashboard`) remain covered by the same rule.

The first successful matrix run after the fixes reported:

```text
row_count=142
aligned_count=142
issue_count=0
```

Receipt:

```text
.runtime/test-baseline/1796122455894522305/receipt.json
```

The record-aware action-control matrix then exercised eight formal product
entries without claiming exhaustive page coverage:

```text
scope_count=142
row_count=8
view_count=16
view_types={form: 7, tree: 7, kanban: 2}
search_contract_count=7
button_count=30
button_types={object: 9, action: 21}
relation_field_count=72
subview_relation_field_count=38
embedded_widget_count=1
embedded_widgets=[web_ribbon]
persistence_action_purposes={save: 3, save_draft: 1}
persistence_actions=[
  business_role: save,
  project_tender: save,
  cost_ledger: save,
  income_contract: save_draft
]
action_authority_rule_evaluations={native: 123, non_native: 5112}
native_form_denials={create: 1, write: 1, unlink: 1}
native_form_denials_by_entry={
  enterprise_initialization: [create, unlink, write]
}
issue_count=0
```

The earlier `73` was an unfiltered XML occurrence count and is not retained as
a record/user-visible button claim. The corrected matrix first applies the
actor's native `groups` expression and the selected record's `invisible`
modifier, then compares the remaining 30 buttons with Contract V2. Unsaved
`oe_stat_button` occurrences are excluded from the create profile because they
cannot act without a persisted record. Existing-record readonly/edit contracts
must bind the selected record ID and model exactly.

Receipt:

```text
.runtime/test-baseline/1796122455894522305/receipt.json
```

This proves the representative mechanism for model-backed views, search,
collection capabilities, object/window-action buttons, parent and subview
relations, and a native embedded widget. It is not a percentage claim over all
652 object buttons, 34 action buttons or every runtime action produced by
Python.

## Element Coverage and Exclusions

| Capability family | Current evidence | Coverage conclusion |
|---|---|---|
| Window/model/form/tree/kanban | 142/142 formal entries for action/view identity; 16 real views in the representative action-control sample | Established for the declared product entries and representative controls |
| Search/filter/group | 7 real search contracts; declared search fields, filters and group-by fields checked | Established for the representative sample |
| Object button | 9 record/user-eligible buttons; method callable, contract identity and execution boundary covered by `execute_button` tests | Representative mechanism established; not all 652 static buttons |
| Window-action button | 21 record/user-eligible buttons; target action identity checked | Representative mechanism established; not all 34 static action buttons |
| Relation field / subview | 72 parent occurrences and 38 subview relation occurrences | Representative mechanism established without field-name collapse |
| Embedded native widget | `web_ribbon` real node; registry/payload/fail-closed unit evidence for `sc_insight_banner`, `sc_stage_requirements` and `sc_next_actions` | Carrier mechanism established; payload-bearing product record sample remains follow-up |
| Server action | Execution/dispatcher boundary tests exist; no representative user-facing product matrix row | Conditional / not product-matrix complete |
| Client action | Existing compatibility path; no first-class Contract V2 family sample | Omission |
| URL/report action | Specialized assembler tests exist; no first-class Contract V2 target and product row | Omission |
| Import/export | Collection negative gate exists; no positive real import/export product sample | Omission |
| Activity/attachment | Collaboration contract presence exists; no representative execution journey in this backend matrix | Omission |
| Automation/cron/projection | Operational or read-only infrastructure | Excluded from user-facing atomic action coverage |

No unsupported omission is silently counted as passed.

## Validation

| Gate | Result | Evidence |
|---|---|---|
| Product handling contract matrix | passed, 2 tests; 142/142 entry identity plus 8-entry record-aware controls | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-product-capability-full.log` |
| Native action family ORM | passed, 27 tests | `.runtime/test-baseline/1796122080708775236/receipt.json` |
| Business role ORM | passed, 63 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-business-role-full.log` |
| Execute-button authority | passed, 43 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/execute_button_authority_unit.log` |
| Navigation delivery | passed, 182 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/navigation_delivery_unit.log` |
| Frontend incremental planner | passed, 314 tests | current command output |
| Test coverage registry | passed | current command output |
| Guard registry | passed | current command output |
| Relation/subview unit boundary | passed, 28 tests | `addons/smart_core/tests/test_relation_entry_contract.py` |
| Contract V2 mobile/compact boundaries | passed, 163 tests | `addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py` |
| Representative action-control ORM | passed, 1 test, 0 issues, 30 record/user-eligible controls | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-product-matrix-record-identity.log` |
| Contract V2 assembler guard | passed | `make verify.unified_page_contract.v2.assembler` |
| Frontend strict typecheck | passed | `make verify.frontend.typecheck.strict` |
| Frontend lint | passed, 0 warnings | `make verify.frontend.lint.src` |
| Contract header/save action | passed, including `form.save purpose=save_draft` | `make verify.frontend.contract_header_action.unit` |
| Frontend contract basis | passed, 45 bindings, 0 open defects | `make verify.frontend.contract_basis.unit` |
| Product page header | passed, 78 unit tests and header guard | `make verify.frontend.product_page_header.unit` |
| Native collaboration copy | passed | `make verify.frontend.native_collaboration_presentation.unit` |
| Create/save user journey | passed | `make verify.frontend.create_record_user_journey.unit` |
| Node component/embedded consumption | passed, 48 cases | `make verify.frontend.node_component.unit` |
| Canonical form presenter | passed, 177 core cases plus declared-action cases | `make verify.frontend.canonical_form_presenter.unit` |
| P0 contract fidelity plan | passed, 44 tests | `make verify.frontend.contract_fidelity.plan.unit` |

`verify.frontend.quick.gate` passed every affected page/action/relation/modifier
gate and reached the static build. The build is `not_run + environment_defect`
because `.env.dev` is absent:

```text
frontend static build env file not found: .env.dev
```

The earlier disposable PostgreSQL shared-memory crash was recovered. The final
affected iteration covered 75 selected paths; the executor receipt reports 47
valid results reused and 29 executed:

```text
[local.incremental] PASSED layers=frontend,backend,contract,governance executed=29
.runtime/frontend-dev-validation/executions/20261201T132619Z-2419246-32828417/receipt.json
```

The earlier failed logs remain preserved as superseded environment evidence:

```text
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration.log
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration_r2.log
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration_r3.log
.runtime/test-baseline/1796116144944293650/prepare.log
```

Exact-head remote CI remains mandatory.

## Requested Review Remediation

The `REQUEST_CHANGES` findings bound to
`b221eb28f24bb29b760b883d0fa13bc7a16f330b` are addressed as follows:

1. One2many modifiers now resolve only from the already-projected modifier
   value set. A regression proves that re-overlaying the original
   `formData.line_ids` would restore the deleted row, while the corrected path
   evaluates the live empty relation.
2. The collaboration dependency now receives a typed computed save label
   derived from `ContractAction.label`. A real composable-wiring test captures
   that computed ref and proves the user copy contains the declared label and
   never `[object Object]`.
3. The representative matrix now sends `record_id` independently from `model`,
   asserts the returned contract's model and record identity, and distinguishes
   create, existing-record readonly and existing-record edit. Native expected
   buttons are filtered by the acting user's groups and the selected record's
   native `invisible` modifier before comparison.
4. Scene publication now evaluates maturity against
   `tile._merge_payload(cap.default_payload, tile.payload_override)`. Invalid
   native references and action/model mismatches are blockers, and a negative
   test proves a valid default capability cannot pass when a tile override
   targets another action while retaining the original menu.
5. Follow-up review caught that the matrix assigned `render_profile=create` to
   empty tree/kanban requests. Collection requests now remain `readonly`;
   `create` is limited to a form with no record. Collection assertions also
   require display-profile delivery and reject a page closed by
   `FORM_CREATE_NOT_ALLOWED`.

Local evidence for this remediation:

| Check | Result | Evidence |
|---|---|---|
| Effective scene maturity negative case | passed, 1 focused test | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-effective-scene-maturity.log` |
| Business role ORM family | passed, 63 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-business-role-full.log` |
| Record-aware product matrix | passed, 2 tests, 0 issues | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-product-capability-full.log` |
| Collection request semantics follow-up | passed, 1 test, 0 issues, 7 tree + 2 kanban display requests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-product-matrix-collection-semantics.log` |
| Modifier/collection contract lane | passed, including 3739 modifier differential cases | `make verify.frontend.collection_view_semantics.unit` |
| Collaboration action-label wiring | passed, 1 Node test executable | `make verify.frontend.native_collaboration_presentation.unit` |
| Frontend strict typecheck | passed | `make verify.frontend.typecheck.strict` |
| Frontend script lint | passed, 0 errors, 3 pre-existing warnings | `make verify.frontend.lint.scripts` |
| P0 real-contract evidence capability negotiation | passed, 2 ORM + 2 decode cases | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-polymorphic-ref-integration.log` |
| Local affected iteration | passed, 75 paths; 47 reused, 29 executed | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-ci-local-iteration-r6.log` |
| Freeze preparation | passed | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/review-freeze-prepare.log` |

These local results do not replace the four required checks on the new exact
HEAD.

## Status

Backend product-handling contract matrix and frontend contract consumption:
passed for the recorded candidate inputs.

Native action family regression and role ORM family passed. Browser/user
acceptance is explicitly `not_run`.

Completion dimensions:

- Batch validation: passed at the affected backend and frontend family level.
- Local full affected iteration: passed (`ci.local.iteration`, 75 paths).
- Mainline integration: pending exact-head remote CI and protected merge.
- Deployment: not run.
- User acceptance: `not_run`; the frontend gates prove contract consumption,
  not a browser user journey.
