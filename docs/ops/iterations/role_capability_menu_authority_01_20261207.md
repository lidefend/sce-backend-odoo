# Role, Capability and Menu Authority Convergence

## Identity

- Branch: `refactor/role-capability-menu-authority-20261207`
- Baseline: `0a3009522608a30cdabb09a1f387484f8a93e168`
- Layer: P1 construction-product role, capability and native permission projection

## Objective

Enterprise business roles compose product capability groups directly. Capability
groups inherit native Odoo permission groups. Product menus consume the permission
groups declared by their native actions. Department, position and company membership
remain organizational facts and never grant permission.

## Explicit Exclusions

- No replacement per-N menu visibility authority.
- No direct enterprise-role selection of native technical groups.
- No product responsibility for Odoo's native ACL, menu or installation mechanisms.
- No frontend role, menu or permission inference.
- No merge or deployment until exact-head checks pass.

## Scope

- Enterprise role version composition and product-default authority snapshots.
- Capability-group selection and native group inheritance.
- Native action to menu permission parity.
- Scene action identities that must match the menu-backed native action.
- Affected tests and generated product-policy projections that still carry the
  retired `pNN` entry authority.

## Verification Responsibility

| Gate | State | Entry | Reason |
| --- | --- | --- | --- |
| role/capability group authority guard | required | `make verify.role_capability_group_authority.unit` | Static product composition and retired-authority checks |
| product menu contract | required | `make verify.product.menu.contract_v1.guard` | Product policy and checksum consistency |
| business role ORM | required | `make verify.business_role.orm` | Product-default snapshots and enterprise role composition |
| payment authorization ORM | required | `make verify.payment.authorization_boundary.orm` | Menu/action/ACL user boundary on affected finance entries |
| context workspace and funding tests | deferred to affected module CI | owning module test target | Tests were updated to remove retired entry grant fixtures |
| exact-head required PR CI | required | GitHub protected PR checks | Proves the final integration identity |

## Evidence

| Check | Result | Count | Evidence |
| --- | --- | --- | --- |
| Role/capability authority guard | PASS | 10 | `.runtime/role-capability-menu-authority/role_capability_guard_final.log` |
| Product menu contract | PASS | 8 | `.runtime/role-capability-menu-authority/product_menu_contract_final.log` |
| Business entry universe | PASS | 6 | `.runtime/role-capability-menu-authority/business_entry_universe.log` |
| Role surface exposure declarations | PASS | 11 | `.runtime/role-capability-menu-authority/role_exposure_guard.log` |
| Frontend path selection regression | PASS | 1 | targeted `test_operation_entry_paths_select_navigation_and_role_surface` |
| Business role ORM | PASS | 67 | `.runtime/role-capability-menu-authority/business_role.log` |
| Capability registry and native entry closure | PASS | 22 | `.runtime/role-capability-menu-authority/business_capability_authorization_final.log` |
| Role/experience/funding ORM | PASS | 35 | `.runtime/role-capability-menu-authority/affected_role_tests.log` |
| Payment authorization ORM | PASS | 7 | `.runtime/role-capability-menu-authority/payment_authorization.log` |
| Business configuration change-set ORM | PASS | 31 | `.runtime/role-capability-menu-authority/business_config_change_set.log` |
| Workspace entry authority ORM | PASS | 11 | `.runtime/role-capability-menu-authority/workspace_entry_authority.log` |
| Context workspace native lowcode | PASS | 36 | `.runtime/role-capability-menu-authority/context_workspace_single_class.log` |
| User feedback business views | PASS | 66 | `.runtime/role-capability-menu-authority/user_feedback_single_class.log` |

Installation was exercised from disposable databases and exposed two product-owned
defects that were fixed in the same chain:

- `cleanup_entry_visibility_groups` lacked `@api.model`, causing module installation
  to fail while loading the parity data file.
- `sc.business.role.capability.group` lacked native access and company-rule facts,
  causing role composition reads to fail with `AccessError`.

### Validation-Tool Exclusions

- `verify.frontend.dev.incremental.unit`: 374 of 376 tests passed. The two failures
  are existing real-Node TAP parser assertions unrelated to the changed entry-path
  selector; the affected selector test passed independently.
- A broad `user_feedback,uc4_native_lowcode` run also selects unrelated historical
  low-code tests that call Contract V2 without Scene identity. The directly modified
  classes passed independently and are the evidence used here.

## Next Exact Step

Review the complete diff, decide the commit boundary, then publish a clean exact-head
candidate through the protected PR flow. No merge or deployment is authorized by this
record.
