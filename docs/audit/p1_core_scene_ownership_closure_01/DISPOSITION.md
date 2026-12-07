# Audit Disposition

Decision: `ARCH-DECISION-012`

Final structure:

```text
smart_construction_core = complete construction industry product
smart_construction_scene = Scene runtime access and extension adapter
smart_core = generic runtime mechanisms
```

No physical Core-to-Scene migration is authorized.

| Finding | Count | Disposition |
| --- | ---: | --- |
| Product/Scene models in Core | 18 | Accept current ownership |
| Product-model ACL in Core | 28 | Accept current ownership |
| Product default data in Core | 31 | Accept current ownership |
| Mixed product/native permission groups | 41 | Keep physical structure; review semantic correctness only |
| Duplicate product definition locations | 3 | Consolidate duplicate facts without module migration |
| Core -> Scene imports | 20 | Selective remediation only for install order, cycles, runtime instability or responsibility confusion |
| Scene extends Core-owned `sc.product.scenario` | 1 | Accept as an extension relation |

The three duplicate facts are byte-identical:

- `industry_product_configuration_capability_v1.json`
- `product_primary_center_baseline_v1.json`
- `product_system_parameter_catalog_v1.json`

Their canonical module-owned copies remain the product facts. Repository-level
copies may be removed or converted to generated references without moving
module ownership.

Frozen work:

- moving models, XMLIDs, ACL, default data or `ir.model.data`
- splitting mixed permission groups solely for directory ownership
- M01-M06 migration design and implementation
- restructuring a working business chain to satisfy a module diagram
