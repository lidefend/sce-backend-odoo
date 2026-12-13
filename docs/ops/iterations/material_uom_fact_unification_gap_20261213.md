# MATERIAL-UOM-01 Material Unit Fact Unification

## Separate follow-up record

- Discovered from: INIT-DATA-03
- Status: next-priority follow-up, not part of PR #1260
- Scope owner: material master, material plan, procurement and cost quantity facts

## Confirmed source facts

- `sc.material.catalog` stores a display unit as `uom_text`.
- `project.material.plan.line` displays `material_uom_text`, but its relational
  `uom_id` is taken from the technical product.
- Material-plan purchase request generation sends
  `product_uom_id = line.uom_id.id or line.product_id.uom_id.id`.
- The default technical material product can therefore carry a different unit from
  the catalog text unit.

## Business risk

A user may see 12 m³ on the material plan while the procurement calculation receives
12 units of the technical product. This can change quantity, price and downstream cost
meaning even though the plan display appears correct.

## Required follow-up

MATERIAL-UOM-01 must establish one explicit material measurement fact shared by:

- material catalog;
- material plan display and quantity;
- purchase request;
- acceptance and stock movement;
- material settlement;
- actual cost collection.

The task must decide the relational unit field and conversion behavior, update the
optional material template, validate same-unit and converted-unit cases, and prove the
purchase/cost quantity chain before claiming end-to-end material handling complete.

Until then, INIT-DATA-03 only claims material master-data readiness and does not claim
the material-to-procurement calculation chain is complete.
