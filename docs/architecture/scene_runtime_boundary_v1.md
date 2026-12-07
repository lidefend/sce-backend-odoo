# Scene Runtime Boundary v1

Date: 2026-12-07  
Decision: `ARCH-DECISION-011`

## 1. Three different concepts

The system must not use one word to mean three different things.

| Layer | Responsibility | Current persistent carrier |
| --- | --- | --- |
| Business surface organization | Group released pages into business capabilities and handling surfaces | `config/product_scenario_organization_v1.json`, `sc.product.scenario` |
| Native page delivery | Decide which menu, action, model, view, ACL and record rule execute the page | native Odoo facts |
| Industry product and Scene composition | Define product centers, handling surfaces, user-facing capabilities, roles, menu publication and real compositions | `smart_construction_core`, with `smart_construction_scene` providing Scene runtime access and extension |

Business surface organization is not a runtime `sc.scene`. A list or form being
part of a business surface does not mean that the list or form needs a Scene
version.

## 2. Ordinary page chain

```text
User clicks
  -> native menu/action authorization
  -> smart_core derives a native-delegate scene key
  -> ui.contract.v2 resolves native action/model/view
  -> PageAssembler/OdooViewParser builds Contract V2
  -> frontend renders the Contract V2 page
```

The native-delegate Scene is request-time identity only. It is not persisted
in `sc.scene` and does not copy fields, columns, filters, actions or permissions.

Examples:

- `projects.list`
- `finance.payment_requests`
- `material.inbound`
- `enterprise.setup`

## 3. Designed Scene chain

```text
Product entry explicitly declared as scene_entry
  -> current native menu/action remains the access authority
  -> sc.scene version supplies only composition
  -> Contract V2 still obtains fields/views/actions/ACL from native facts
  -> frontend renders the composed scene
```

Persistent Scene data is justified only for a real composition, such as:

- role workspace
- dashboard with cross-model blocks
- approval or handling workbench
- staged multi-scene workflow

The current persistent composition set is locked in
`addons/smart_construction_scene/data/sc_scene_orchestration.xml`.

## 4. Single mapping authority

The product catalog stored in `smart_construction_core` is accepted current
ownership. `product_menu_source` is the only product authority allowed to
declare:

```json
{
  "entry_target_policy": "scene_entry",
  "target_scene_key": "workspace.home"
}
```

The Scene access extension reads this declaration and resolves the current
native menu and action at request time. It must not maintain another file or
Python dictionary containing the same menu-to-Scene relation.

See [Core / Scene Product Structure Freeze v1](core_scene_product_structure_freeze_v1.md)
for the final ownership and frozen migration decision.

## 5. Scene layer must not maintain

- `menu_xmlid`
- `action_xmlid`
- `model`
- `view_xmlid`
- fields, columns or labels
- filters or default sort
- action specifications or role variants
- data-source bindings for ordinary list/form pages
- ACL, group, visibility or record-rule facts
- route strings

## 6. Change classification

Before changing a Scene, classify the problem:

| Problem | Owner |
| --- | --- |
| Menu/action/model/view/ACL is wrong or absent | native fact owner |
| Product entry belongs to another business surface | `product_menu_source` / scenario organization |
| Real composition is missing or wrong | Scene composition |
| Ordinary page has no composition value | do not create a Scene version |

## 7. Current closure

This boundary keeps the Scene responsibility layer installed and available for
future real composition. It does not implement new default page orchestration.
Existing genuine workspace and dashboard compositions remain; ordinary business
pages return to native delivery.

Retiring already-persisted non-composition Scene rows from a long-lived database
is a separate governed data migration. Source cleanup, disposable-install
verification and the migration plan must not be presented as an executed
persistent-data cleanup.
