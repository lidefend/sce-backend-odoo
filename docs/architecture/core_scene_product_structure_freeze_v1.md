# Core / Scene Product Structure Freeze v1

Date: 2026-12-07  
Decision: `ARCH-DECISION-012`

## Final structure

```text
P0 smart_core
  generic infrastructure, contract, permission execution,
  release, navigation and Scene runtime

P1 smart_construction_core
  complete construction industry product

P1 smart_construction_scene
  Scene access and extension adapter
```

`smart_construction_scene` is not a second product catalog and not a second
industry product. It connects the complete industry product to the generic
Scene runtime.

## Locked ownership

### `smart_construction_core`

Owns and continues to own:

- business models and state machines
- native View, Action, Menu, ACL and Record Rule
- product configuration and user-facing business capabilities
- enterprise roles and default roles
- product catalog and default data
- Scene declarations and product entry organization
- product installation, upgrade and data migration

### `smart_construction_scene`

Owns only:

- Scene runtime integration
- Scene declaration and registration mechanics supplied to the runtime
- composition of existing industry handling capabilities
- workspace and Scene entry adaptation
- extension hooks required by the construction product

It must not:

- create industry business models
- duplicate product catalog, role or permission facts
- create a second product menu publication authority
- become a prerequisite for the core industry business chain to run

## Frozen migration

The following physical migrations are frozen permanently:

- moving `sc.scene`, `sc.capability`, `sc.product.scenario` or `sc.business.role`
  model families from Core to Scene
- moving product ACL, default data, XMLIDs or `ir.model.data` records
- splitting product and native execution groups solely for directory ownership
- moving already-working product configuration or role services to Scene

No M01-M06 migration batch is active or planned.

## Audit disposition

| Audit finding | Decision |
| --- | --- |
| 18 product/Scene model definitions in Core | Accept; Core is the complete industry product |
| 28 product-model ACL rows in Core | Accept |
| 31 product default-data records in Core | Accept |
| 41 groups used by both product semantics and native execution | Keep physical structure; review semantic correctness |
| 3 duplicate product definition locations | Eliminate duplicate facts without module migration |
| 20 Core -> Scene imports | Selectively remediate only for install order, cycles, runtime instability or responsibility confusion |
| Scene extends Core's `sc.product.scenario` | Accept as an extension relation |

The audit facts remain in
`docs/audit/p1_core_scene_ownership_closure_01/`. Its earlier proposed
Scene-owned migration target is historical and must not be implemented.

## Non-negotiable follow-up

Freezing migration does not permit a second fact source. The three
byte-identical duplicate product definition files must be consolidated without
moving module ownership. Core -> Scene imports must be reviewed by runtime risk,
not by an unconditional dependency rule.

## Reevaluation

Module splitting is reconsidered only when a truly reusable, independently
installable generic Scene product capability exists and has passed independent
product and runtime acceptance.

Architecture serves the product. The working business chain is not refactored
to satisfy a directory diagram.
