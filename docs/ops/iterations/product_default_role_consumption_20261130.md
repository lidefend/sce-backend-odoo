# Product Default Role Consumption 01

## Identity

- Baseline: `61574ddd0eaef9191f17297a0da3b04b6d81ee8d`
- Branch: `fix/product-default-role-consumption-20261130`
- Formal Product Layer: P0 generic contract consumption and P1 construction role product
- Modules: `smart_core`, `smart_construction_core`

## Confirmed failure

The authenticated daily API returned zero `sc.business.role` rows while the
product contract declared the default role catalog. The same create-form
contract declared `code` editable and required with native `readonly="id"`, but
the frontend evaluated the unsaved `NewId_0x...` identity as truthy and rendered
the field read-only.

## Owner boundary

- The product role catalog is the source owner of default role data.
- Tenants receive company-owned copies that they may modify locally.
- Tenant modifications must never write back to the product declaration.
- The product may explicitly reset tenant copies to the product defaults.
- Existing user assignments remain bound to their published role versions.
- The frontend must not synthesize missing role rows.
- `code` remains required; the defect is its incorrect create-state readonly evaluation.

## Validation responsibility

| Gate | State | Owner target | Reason |
| --- | --- | --- | --- |
| Exact base/head identity | required | clean candidate preflight | every change |
| Owning module baseline coverage | required | exact-head backend CI | P0/P1 runtime behavior |
| Existing affected test families | required | business-role and modifier suites | changed models and consumer mechanics |
| Focused changed tests | required | `verify.business_role.orm`, `verify.frontend.collection_view_semantics.unit` | product import/reset and NewId semantics |
| Contract/schema consumer | required | role catalog and create-form contract checks | product faces consumed by role UI |
| Frontend lint/type/build | required | frontend iteration and release gate | frontend source changed |
| Runtime/browser journey | required after merge | governed daily deployment plus `wutao` browser acceptance | user-visible role management |
| Remote required gates | required | exact-head PR checks | integration responsibility |

## Result

Implemented:

- Generic modifier field resolution now treats Odoo `NewId_0x...` as an
  unsaved record identity (`false`) while preserving truthy persisted ids.
- `smart_construction_core` imports the product-declared default roles through
  the existing product role catalog authority.
- Each tenant company receives an editable copy with `source_kind=product_default`,
  a stable product role code and a published product-default version.
- Product-default versions retain the exact native group roots and source digest.
- Tenant edits remain local. Product upgrades add immutable product-default
  versions without overwriting a tenant's current choice.
- `恢复产品默认` resets only the selected product role's tenant copy and current
  default version. Existing user assignment versions remain unchanged.
- Product default role codes are reserved from tenant custom-role creation.

## Verification

| Check | Result | Evidence |
| --- | --- | --- |
| Native modifier and collection semantics | PASS | `make verify.frontend.collection_view_semantics.unit` |
| Role surface and product role catalog | PASS, 35 tests | `make verify.role_surface.landing.contract.unit` |
| Business-role ORM | PASS, 51 tests | `.runtime/test-baseline/1796046216537426130/receipt.json` |
| Full affected iteration | PASS, 14 targets, 616 tests | `.runtime/frontend-dev-validation/executions/20261130T132200Z-2728644-484215575/receipt.json` |
| Final backend affected iteration | PASS, 7 targets, 205 tests | `.runtime/frontend-dev-validation/executions/20261130T134315Z-2861647-314217819/receipt.json` |
| Extension lifecycle ORM | PASS, 2 tests | `.runtime/test-baseline/1796045296796313791/receipt.json` |
| Scene lifecycle ORM | PASS, 101 tests | `.runtime/test-baseline/1796045144611819182/receipt.json` |

The scaffold-wide strict typecheck, lint, contract and governance lane also
completed successfully within the full affected iteration.

The first ORM attempt was blocked before execution by Docker address-pool
exhaustion. Stale `sc-local-test-*` containers and networks were removed; all
test containers, networks, volumes and template markers were removed again
after validation. Persistent `sc-local-dev` resources were not touched.

Daily browser acceptance and exact-head PR integration remain pending.
