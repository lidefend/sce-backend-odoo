# Material Catalog Scene Responsibility Gap

## Separate responsibility record

- Discovered from: INIT-DATA-03
- Owner topic: Scene/product navigation responsibility synchronization
- Status: open, deferred to the scene responsibility topic
- Product menu source: `addons/smart_construction_core/data/product_policy_menu_sync.xml`

## Confirmed facts

The following atomic capability chain already exists:

1. Native menu `smart_construction_core.menu_sc_material_catalog`
2. Native action `smart_construction_core.action_sc_material_product_template`
3. Model `sc.material.catalog`
4. Material ACL groups for read, use and management
5. Scene key `material.catalog`
6. Capability `material.catalog.open`

The scenario product menu source does not include the native material catalog menu.
Because `project.material.plan` requires a material catalog before submission, scenario
navigation currently has a missing prerequisite entry.

## Mechanism cause

The current “automatic scenario” is a two-stage projection, not full native-menu
auto-discovery:

1. `product_policy_menu_sync.xml` explicitly selects product entries through its
   `entries` list.
2. `resolve_native_source()` resolves native menu/action/model facts only for those
   selected entries.
3. The scenario organizer only organizes the already-selected released pages.

Atomic capabilities use a separate scene/native-target map. Therefore
`material.catalog.open` and the native material catalog chain can exist while the
scenario product entry is absent. This is deterministic selection behavior, not a
random scan miss.

## Responsibility boundary

INIT-DATA-03 verifies and reports the atomic capability menu. It does not claim the
scenario product navigation is complete and does not insert the atomic capability into
the scenario product menu source.

The scene responsibility topic must decide:

- which scenario owns the material catalog prerequisite;
- its order relative to material plans and purchasing;
- whether it is released in standard and preview products;
- the corresponding navigation and Contract V2 journey.

Until then, GAP-01 remains `deferred_scene_responsibility`; atomic capability availability
must not be reported as scenario closure.
