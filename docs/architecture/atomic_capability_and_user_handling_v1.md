# Atomic Capability and User Handling Capability v1

Status: active product standard

Scope of the first enforced version: model-backed window/form capabilities.
The cross-family audit and remaining native families are defined in
`native_atomic_capability_contract_coverage_v1.md`.

Canonical carriers:

- models, fields and methods: Python model declarations;
- views, actions, menus and record rules: Odoo XML;
- ACL: `ir.model.access.csv`;
- atomic capability identities: `sc.capability` records loaded from XML;
- user handling compositions: `sc.scene` and `sc.scene.tile` records loaded
  from XML.

JSON is permitted only as a generated transport, projection or evidence format.
It is never the maintained source of model, view, action, permission or
handling-composition facts.

## Configuration Carrier Boundaries

An Odoo XML file is a package, not a fact unit. Each `<record>` or `<menuitem>`
inside it is one independently identified fact. Loading menu and action records
from the same file does not combine them into a "composite fact"; composition
happens only later in the resolver and Contract V2 projection.

New or modified configuration must use the owning fact family:

- menus and menu hierarchy belong to menu declarations;
- `ir.actions.act_window` and other actions belong to action declarations;
- `ir.ui.view` records belong to view declarations;
- ACL remains in CSV and record rules remain in security XML;
- cross-family references use stable XMLIDs, never copied inline definitions.

The repository still contains historical mixed carriers. In particular,
`smart_construction_core/views/menu_business_taxonomy.xml` currently packages
153 `menuitem` records, 73 `ir.ui.menu` overrides, 55 window actions and 4 action
view bindings in one file. It is registered here as legacy mixed packaging that
must shrink rather than grow during subsequent configuration work. A separate
migration may split it by fact family without changing XMLIDs or runtime
behavior.

An action's `view_mode` is an action declaration. The effective view set is
resolved from explicit action views and model default views, then projected by
Contract V2. Product delivery requires the declared types, resolved view IDs,
search view and contract view set to agree.

This standard separates two questions that must not be conflated.

## 1. Atomic Capability Maturity

An atomic capability answers: **can one product capability exist and execute
against the current Odoo database for the current principal?**

It is mature only when all of the following are authoritative Odoo facts:

1. the owning module is installed;
2. the model is registered;
3. required fields exist in the registry;
4. required tree/form views exist and are effective for the model;
5. the window action exists and targets the same model;
6. the menu exists and is bound to that action;
7. menu and action group boundaries admit the current principal;
8. model ACL admits every declared operation;
9. record-rule facts exist where the capability requires scoped records;
10. declared model methods are callable;
11. required buttons exist in the effective form view; and
12. the delivered Contract V2 contains the declared actions for the current
    state.

Only item 12 is contract alignment. Items 1-11 are database facts and are the
authority for atomic capability maturity. They are derived from the Odoo facts
referenced by an `sc.capability` record. Source declarations, browser
appearance and executor behavior cannot substitute for these facts.

## 2. User Handling Capability

A user handling capability answers: **can a user solve one complete task by
organizing mature atomic capabilities in the correct order and state?**

The existing `sc.scene` and `sc.scene.tile` Odoo records declare:

- entry atomic capability;
- ordered `inspect`, `action` and `readback` steps;
- exact atomic action roles and methods;
- required source states;
- produced states and models;
- failure and recovery steps; and
- an authoritative final readback.

A handling capability cannot redefine models, views, actions, ACL, record rules
or methods. It composes only atomic capabilities whose maturity is established.
Scene validation must reject publication when any referenced atomic capability
is immature.

## 3. Verification Order

The required order is:

```text
database atomic facts
  -> atomic capability maturity
  -> delivered Contract V2 alignment
  -> user handling composition
  -> browser user journey
```

Failures must remain at the earliest failing layer:

- missing model/view/action/permission/method: fix product configuration data;
- contract missing or contradictory: fix the contract producer;
- missing order/state/readback: fix the user handling declaration or
  orchestration;
- correct facts and declarations but wrong rendered interaction: fix the
  consumer;
- executor accepts anything outside the declared action identity: fix the
  execution boundary.

## 4. First Enforced Capability Family

The first enforced family is enterprise business-role administration:

- `business_role`
- `business_role_version`
- `user_role_assignment`
- `business_role_event`

Handling scenes:

- configure and publish a role permission version;
- assign a published version to enterprise users;
- disable or re-enable a role without deleting historical facts.

The ORM gate reads the real database registry, views, actions, menus, ACLs,
record rules, methods, scene tile order and Contract V2 output before any
browser test is allowed to claim product completion.

## 5. Completion Vocabulary

- `ATOMIC_MATURE`: every database fact and contract action for one atomic
  capability is present and aligned.
- `CONTRACT_MATCHED`: the delivered Contract V2 represents the established
  database facts without addition or omission.
- `HANDLING_COMPLETE`: the declared handling sequence reaches all required
  states and ends with authoritative readback.
- `USER_ACCEPTED`: the real user completes the handling sequence in the actual
  product UI.

These states are independent; a later state never erases an earlier failure.
