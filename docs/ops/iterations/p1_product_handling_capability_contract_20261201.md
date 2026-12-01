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
.runtime/test-baseline/1796115654608940887/receipt.json
```

## Validation

| Gate | Result | Evidence |
|---|---|---|
| Product handling contract matrix | passed, 142/142 | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/product_capability_contract_orm.log` |
| Native action family ORM | passed, 27 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/native_action_family_orm.log` |
| Business role ORM | passed, 62 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/business_role_orm.log` |
| Execute-button authority | passed, 43 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/execute_button_authority_unit.log` |
| Navigation delivery | passed, 182 tests | `.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/navigation_delivery_unit.log` |
| Frontend incremental planner | passed, 314 tests | current command output |
| Test coverage registry | passed | current command output |
| Guard registry | passed | current command output |

`ci.local.iteration` reached the product test plan but the disposable
PostgreSQL test container crashed while preparing the
`smart_construction_bundle` template:

```text
ERROR: could not resize shared memory segment: No space left on device
FATAL: the database system is in recovery mode
```

This is classified as `environment_defect`, not a product failure. The failed
logs are preserved under:

```text
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration.log
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration_r2.log
.runtime/agent-runs/P1-PRODUCT-HANDLING-CAPABILITY-CONTRACT-20261201/ci_local_iteration_r3.log
.runtime/test-baseline/1796116144944293650/prepare.log
```

The affected targeted gates and the requested product-wide backend matrix passed
independently. Exact-head remote CI remains mandatory.

## Status

Backend product-handling contract matrix: passed for the recorded candidate
inputs.

Native action family regression and role ORM family passed. Browser/user
acceptance is explicitly `not_run` for this round by owner decision.

Completion dimensions:

- Batch validation: passed at the affected backend family level.
- Local full iteration: `not_run + environment_defect` because of the test
  PostgreSQL shared-memory crash.
- Mainline integration: pending exact-head remote CI and protected merge.
- Deployment: not run.
- User acceptance: `not_run` by owner decision for this backend-only round.
