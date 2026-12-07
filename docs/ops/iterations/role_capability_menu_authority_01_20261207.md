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
- Product-default authority snapshots that bind the current native inheritance
  graph and ACL facts, rejecting later drift before a role is granted.
- Enterprise role versions that accept only capability groups; legacy capability
  definitions remain readable for already-published versions but cannot create,
  update or publish a new authority path.
- Direct and indirect exclusion of configuration-administration groups from every
  enterprise-selectable capability closure.
- Remote backend responsibility declarations and the exact synthetic-history
  disposition required by the governed public scan.

## Verification Responsibility

| Gate | State | Entry | Reason |
| --- | --- | --- | --- |
| role/capability group authority guard | required | `make verify.role_capability_group_authority.unit` | Static product composition and retired-authority checks |
| product menu contract | required | `make verify.product.menu.contract_v1.guard` | Product policy and checksum consistency |
| business role ORM | required | `make verify.business_role.orm` | Product-default snapshots and enterprise role composition |
| payment authorization ORM | required | `make verify.payment.authorization_boundary.orm` | Menu/action/ACL user boundary on affected finance entries |
| test coverage registry | required | `make verify.test.coverage.registry` | Every changed ORM group has a truthful execution disposition |
| backend impact plan | required | `make verify.ci.backend_impact_plan.unit` | Changed runtime inputs resolve to real backend responsibilities |
| path ownership | required | `make verify.ci.path_ownership.unit` | Product and CI files remain mapped to their owning layers |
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
| Business role ORM after R1-R3 | PASS | 75 | `.runtime/role-capability-menu-authority/business_role_r1_r4.log` |
| Capability registry and native entry closure | PASS | 22 | `.runtime/role-capability-menu-authority/business_capability_authorization_final.log` |
| Role/experience/funding ORM | PASS | 35 | `.runtime/role-capability-menu-authority/affected_role_tests.log` |
| Payment authorization ORM after RH018 fixture replacement | PASS | 7 | `.runtime/role-capability-menu-authority/payment_authorization_r1_r4.log` |
| Business configuration change-set ORM | PASS | 31 | `.runtime/role-capability-menu-authority/business_config_change_set.log` |
| Workspace entry authority ORM | PASS | 11 | `.runtime/role-capability-menu-authority/workspace_entry_authority.log` |
| Context workspace native lowcode | PASS | 36 | `.runtime/role-capability-menu-authority/context_workspace_single_class.log` |
| User feedback business views | PASS | 66 | `.runtime/role-capability-menu-authority/user_feedback_single_class.log` |
| Test coverage registry after R4 | PASS | 21 | `.runtime/role-capability-menu-authority/test_coverage_registry_r1_r4.log` |
| Backend impact plan after R4 | PASS | 42 | `.runtime/role-capability-menu-authority/backend_impact_plan_r1_r4.log` |
| Path ownership after R4 | PASS | 32 | `.runtime/role-capability-menu-authority/path_ownership_r1_r4.log` |
| Role and menu guards after R4 | PASS | 10 + 8 | `.runtime/role-capability-menu-authority/role_menu_guards_r1_r4.log` |
| Acceptance fixture responsibility target | PASS | 1 | `.runtime/role-capability-menu-authority/template_fixture_r1_r4.log` |
| Verification lane coverage after target wiring | PASS | 77 | `.runtime/role-capability-menu-authority/lane_coverage_after_wire.log` |
| Exact-candidate backend impact plan replay | PASS | plan | `.runtime/role-capability-menu-authority/backend_impact_replay.log` |
| Exact-candidate focused backend suite plan | PASS | plan | `.runtime/role-capability-menu-authority/backend_suite_replay.log` |
| Retired authority, history scope and scene provider selector regression | PASS | 3 | `.runtime/role-capability-menu-authority/frontend_selector_regression.log` |
| Whole-branch incremental plan after selector repair | PASS | unmapped=0 | `.runtime/role-capability-menu-authority/frontend_incremental_plan_after_fix.log` |
| Frontend delivery hardening after material-read visibility alignment | PASS | 44 | `.runtime/role-capability-menu-authority/frontend_delivery_hardening_after_fix.log` |
| Local differential module upgrade | PASS | 2 modules | Upgraded `smart_construction_core,smart_construction_scene` on a disposable clone of the existing test database; no full module installation |
| Native Action menu must not become an Actionless Scene carrier | PASS | 1 | `.runtime/role-capability-menu-authority/native_action_menu_scope_test.log` |
| Scene-only fresh install and extension registration | PASS | 1 install | Cloned the disposable core database, installed only `smart_construction_scene`; `post_init_hook` registered the scene extension while preserving core extension modules |
| Capability to native entry and ACL closure | PASS | 11 | `TestNativeMenuSceneAuthority` and the native query/action boundary; includes quality/safety domain groups and settlement read-only entry |
| Material form Scene admission and configuration journey | PASS | 1 | Preview, publish and rollback passed after resolving the declared `material.inbound` Scene and menu identity |
| Scene semantic supply and extension registration | PASS | 66 | `test_action_only_scene_semantic_supply.py`, including idempotent extension-module registration |
| Settlement read entry after ACL-context correction | PASS | 1 | `.runtime/role-capability-menu-authority/settlement_action_acl_r3.log` |
| Native menu, action and Scene authority | PASS | 10 | `.runtime/role-capability-menu-authority/native_menu_scene_authority_r3.log` |
| Capability registry and native authorization family | PASS | 22 | `.runtime/role-capability-menu-authority/business_capability_authorization_r3.log` |
| Formal form core and Scene admission | PASS | 3 | `.runtime/role-capability-menu-authority/formal_form_scene_admission_r3.log` |
| Workflow and backend selection contracts | PASS | 93 + 42 + 32 + 21 | `verify.ci.workflow.contract`, backend impact, path ownership and coverage registry |
| Exact-candidate backend plan | PASS | plan | `.runtime/role-capability-menu-authority/backend_suite_plan_efac_worktree.log` |
| Native navigation projection | PASS | 12 | `.runtime/role-capability-menu-authority/menu_authority_closure_diag10.log` |
| Menu entry and publication consumers | PASS | 57 + 31 | `test_delivery_menu_entry_target.py`, `test_entry_publication_authority.py` |
| Menu, Action, ACL and Scene closure | PASS | 14 | `.runtime/role-capability-menu-authority/menu_authority_closure_class_final.log` |
| Capability authorization family | PASS | 22 | `.runtime/role-capability-menu-authority/menu_authority_capability_authorization.log` |
| Business-role owning family | PASS | 92 | `.runtime/role-capability-menu-authority/menu_authority_business_role.log` |
| Scene semantic supply | PASS | 66 | `test_action_only_scene_semantic_supply.py` |

The local exact-candidate lane uses `repository.clean_history.candidate`, which scans
the same complete candidate ancestry as the remote PR gate. The scheduled/public
`repository.clean_history.scan` remains unchanged and continues to audit all public
references. This separates unrelated local branch residue from the candidate under
validation without adding a history exception or weakening the release scan.

Installation was exercised from disposable databases and exposed two product-owned
defects that were fixed in the same chain:

- `cleanup_entry_visibility_groups` lacked `@api.model`, causing module installation
  to fail while loading the parity data file.
- `sc.business.role.capability.group` lacked native access and company-rule facts,
  causing role composition reads to fail with `AccessError`.

### R3 定向修正

The income and expense settlement actions are visible to settlement readers as well
as settlement operators. Their action context previously forced `create=True` and
`edit=True`, which promised a write operation to the read-only audience even though
the native ACL correctly denied it. The action context now carries only presentation
and filtering facts; create, write and unlink remain decided by the native model ACL.
The operator and manager paths retain their write ACL, while the reader remains
read-only and the management role can enter the settlement lists without being
promised an unavailable write operation.

`TestMaterialFormSceneAdmission` was also corrected from a core-module independent
audit to the `smart_construction_scene` audit set. Its file path, test identity and
runtime inputs now belong to the same module, so the workflow contract no longer
creates an impossible core audit entry.

The settlement action context belongs to the capability-registry runtime surface:
the exact capability test family verifies that the same action cannot promise write
operations to a read-only audience or to a role whose native ACL does not permit
them. The path is declared on `TestQueryCapabilityNativeAcl`, whose registered target
executes the capability-registry family, so focused planning no longer reports an
unmapped runtime input.

### MENU-AUTHORITY-CLOSURE-01

Navigation now consumes one request-scoped native projection. Odoo
`_visible_menu_ids()` remains authoritative for action-backed menus, target
model read access and admitted folder ancestors. Authorized actionless Scene
leaves are added only when their own menu groups authorize them; ancestors are
added only while every ancestor is authorized and no invisible action parent is
bypassed. A disconnected node is never promoted to a root.

`MenuFactService.entry_access()` now fails closed on native menu/action identity
drift. An action-backed menu must point to the exact requested action; an
actionless Scene carrier must resolve to a valid action and cannot be a shared
parent container; a pure container cannot be presented as an executable action.

Scene-to-menu group projection skips every menu with children. Container
visibility is the explicit product capability-group union, while each child
Scene or Action continues to own its own narrow permission fact. Container
membership checks read the parent relation directly because Odoo's inverse
`child_id` cache can be stale during data synchronization.

### Validation-Tool Exclusions

- `verify.product.project_center.wave1.guard` is already stale at the exact
  starting HEAD: it still expects the material and subcontract groups directly
  under the project center while the committed product structure places them
  under the supply-chain center. Reproducing the same guard against
  `HEAD:menu_product_project_wave1.xml` yields the same seven findings. This
  batch does not modify that file, and the current
  `verify.product.primary_center.candidate.guard` passes.
- `verify.frontend.dev.incremental.unit`: 374 of 376 tests passed. The two failures
  are existing real-Node TAP parser assertions unrelated to the changed entry-path
  selector; the affected selector test passed independently.
- A broad `user_feedback,uc4_native_lowcode` run also selects unrelated historical
  low-code tests that call Contract V2 without Scene identity. The directly modified
  classes passed independently and are the evidence used here.
- Local XML/model iteration uses the registered disposable database as an upgrade
  seed and runs only the affected module upgrade. The fresh-install consequence
  remains a remote exact-head responsibility; repeating a 69-module fresh install
  locally does not add product-responsibility evidence.
- The local all-ref clean-history scan still sees an immutable oversized audit blob
  on an unrelated local recovery branch. The PR gate scans candidate ancestry; this
  branch-local debt is recorded as an audit finding rather than widening the
  candidate diff or suppressing the RH007 rule.

### R4 Public-Scan Disposition

The current payment fixture no longer carries a bank-account-shaped synthetic value.
The previous immutable test blob is registered by its exact rule, path and full Git
blob SHA as a synthetic false positive. No directory, wildcard or mutable-branch
exemption was added.

## Next Exact Step

Publish the clean reviewed candidate through the protected PR flow, then verify every
required check against the new exact HEAD. No merge or deployment is authorized by
this record until all required checks bind that exact candidate.
