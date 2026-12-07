# P1 Core/Scene Ownership Closure 01

Status: read-only audit

> Governance status: the proposed Core-to-Scene migration is permanently
> frozen by `ARCH-DECISION-012`. Findings are retained as audit evidence.
> See [DISPOSITION.md](DISPOSITION.md) for accepted-current and
> selective-remediation decisions. Target-owner columns record the
> historical proposal, not the final architecture.

- Branch: `fix/scene-business-fact-projection-20261207`
- Source HEAD marker: `5f0afba994b6ce26c277ddf6350abe2e88651091`
- Files: 1723
- Models: 482
- Data rows: 4391
- Dependency edges: 615
- Permission groups: 97
- Findings: 147
- Wrong-owner models: 19
- Wrong-owner files: 38

## Manifest dependency direction

| Module | Depends |
| --- | --- |
| `smart_core` | `base`, `web` |
| `smart_construction_core` | `project`, `purchase`, `purchase_stock`, `stock`, `account`, `hr`, `mail`, `auth_signup`, `uom`, `product`, `web`, `smart_core`, `base_tier_validation`, `base_tier_validation_server_action` |
| `smart_construction_scene` | `smart_scene`, `smart_construction_core` |

## Finding summary

| Finding | Count |
| --- | ---: |
| `CORE_ACL_FOR_SCENE_MODEL` | 28 |
| `CORE_DEFINES_SCENE_PRODUCT_MODEL` | 18 |
| `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | 20 |
| `CORE_PRODUCES_SCENE_PRODUCT_DATA` | 31 |
| `CORE_REFERENCES_SCENE_IDENTITY` | 5 |
| `DUPLICATE_PRODUCT_DEFINITION` | 3 |
| `SCENE_EXTENDS_CORE_OWNED_PRODUCT_MODEL` | 1 |
| `SHARED_PRODUCT_NATIVE_PERMISSION_GROUP` | 41 |

## Critical conclusions

- `smart_construction_core` directly imports `smart_construction_scene` in 20 places while its manifest has no Scene dependency.
- The industry module defines 18 product/Scene models, including `sc.scene`, `sc.product.scenario` and `sc.business.role` families.
- The industry module produces 31 product/Scene XML records and owns 28 ACL rows for those models.
- 41 `group_sc_cap_*` groups currently carry both user-facing business capability semantics and native Action/ACL execution.
- 3 product definition files exist in both repository config and module data locations.
- The current target dependency cannot be enforced until the hidden imports, model definitions, data producers and shared permission groups are migrated.


## Blocking ownership gaps

| Severity | Code | Evidence |
| --- | --- | --- |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:80 access_sc_capability_read model=sc.capability |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:81 access_sc_capability_admin model=sc.capability |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:82 access_sc_capability_group_read model=sc.capability.group |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:83 access_sc_capability_group_admin model=sc.capability.group |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:84 access_sc_scene_read model=sc.scene |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:85 access_sc_scene_admin model=sc.scene |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:86 access_sc_scene_tile_read model=sc.scene.tile |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:87 access_sc_scene_tile_admin model=sc.scene.tile |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:88 access_sc_scene_version_read model=sc.scene.version |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:89 access_sc_scene_version_admin model=sc.scene.version |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:92 access_sc_scene_validation_read model=sc.scene.validation |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:93 access_sc_scene_validation_admin model=sc.scene.validation |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:94 access_sc_scene_audit_read model=sc.scene.audit.log |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:95 access_sc_scene_audit_admin model=sc.scene.audit.log |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:96 access_sc_capability_audit_read model=sc.capability.audit.log |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:97 access_sc_capability_audit_admin model=sc.capability.audit.log |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:805 access_sc_product_scenario_config_admin model=sc.product.scenario |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:806 access_sc_product_scenario_entry_config_admin model=sc.product.scenario.entry |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:807 access_sc_product_scenario_product_maintainer model=sc.product.scenario |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:808 access_sc_product_scenario_entry_product_maintainer model=sc.product.scenario.entry |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:813 access_sc_business_role_config_admin model=sc.business.role |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:814 access_sc_business_role_capability_config_admin model=sc.business.role.capability |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:815 access_sc_business_role_capability_group_config_admin model=sc.business.role.capability.group |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:816 access_sc_user_role_assignment_config_admin model=sc.user.role.assignment |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:817 access_sc_business_role_event_config_admin model=sc.business.role.event |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:818 access_sc_business_role_version_config_admin model=sc.business.role.version |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:819 access_sc_business_role_change_config_admin model=sc.business.role.change |
| P1 | `CORE_ACL_FOR_SCENE_MODEL` | addons/smart_construction_core/security/ir.model.access.csv:820 access_sc_business_role_change_assigned_reviewer model=sc.business.role.change |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/core/list_batch_archive_extensions.py:255 ScListBatchArchiveSceneVersion model=sc.scene.version |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:69 BusinessRole model=sc.business.role |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:311 BusinessRoleVersion model=sc.business.role.version |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:731 BusinessRoleCapability model=sc.business.role.capability |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:793 BusinessRoleCapabilityGroup model=sc.business.role.capability.group |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:831 UserRoleAssignment model=sc.user.role.assignment |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role.py:1001 BusinessRoleEvent model=sc.business.role.event |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/business_role_change.py:15 BusinessRoleChange model=sc.business.role.change |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/product_scenario.py:38 ScProductScenario model=sc.product.scenario |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/product_scenario.py:278 ScProductScenarioEntry model=sc.product.scenario.entry |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:23 ScCapabilityGroup model=sc.capability.group |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:40 ScCapability model=sc.capability |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:759 ScScene model=sc.scene |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:1068 ScSceneTile model=sc.scene.tile |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:1160 ScSceneVersion model=sc.scene.version |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:1229 ScSceneValidation model=sc.scene.validation |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:1241 ScSceneAuditLog model=sc.scene.audit.log |
| P1 | `CORE_DEFINES_SCENE_PRODUCT_MODEL` | addons/smart_construction_core/models/support/scene_orchestration.py:1264 ScCapabilityAuditLog model=sc.capability.audit.log |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/core_extension_service_builders.py:6 odoo.addons.smart_construction_scene.services.scene_package_service |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/core_extension_service_builders.py:14 odoo.addons.smart_construction_scene.services.scene_governance_service |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/cost_tracking_enter.py:17 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/my_work_summary.py:34 odoo.addons.smart_construction_scene.services.my_work_scene_targets |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/payment_slice_enter.py:17 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/project_dashboard_enter.py:19 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/project_execution_enter.py:19 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/project_plan_bootstrap_enter.py:19 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/handlers/settlement_slice_enter.py:17 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/models/support/product_policy_sync.py:1172 odoo.addons.smart_construction_scene |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/capability_matrix_service.py:96 odoo.addons.smart_construction_scene |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/capability_registry.py:17 odoo.addons.smart_construction_scene |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/capability_registry.py:18 odoo.addons.smart_construction_scene.services.capability_scene_targets |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/my_work_aggregate_service.py:4 odoo.addons.smart_construction_scene.services.my_work_scene_targets |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/platform_capability_explorer_contributions.py:276 odoo.addons.smart_construction_scene.services.tenant_scene_activation |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/platform_capability_explorer_contributions.py:280 odoo.addons.smart_construction_scene.services.business_scene_enablement |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/services/project_execution_item_projection_service.py:6 odoo.addons.smart_construction_scene.services.capability_scene_targets |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/tests/test_business_role.py:1046 odoo.addons.smart_construction_scene.handlers.scenario_activation |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py:19 odoo.addons.smart_construction_scene.services.business_scene_enablement |
| P1 | `CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY` | addons/smart_construction_core/wizard/project_quick_create_wizard.py:5 odoo.addons.smart_construction_scene.services.project_management_entry_target |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_cap_business_role_assignment_manage model=sc.capability |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_cap_business_role_audit_read model=sc.capability |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_cap_business_role_manage model=sc.capability |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_cap_business_role_version_manage model=sc.capability |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_assignment model=sc.scene |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_assignment_audit model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_assignment_users model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_assignment_version model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_configuration model=sc.scene |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_configuration_audit model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_configuration_capability model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_business_role_capability_seed.xml: smart_construction_core.sc_scene_business_role_configuration_version model=sc.scene.tile |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_capability_group_seed.xml: smart_construction_core.sc_cap_group_analytics model=sc.capability.group |
| P1 | `CORE_PRODUCES_SCENE_PRODUCT_DATA` | addons/smart_construction_core/data/sc_capability_group_seed.xml: smart_construction_core.sc_cap_group_contract_management model=sc.capability.group |
| ... |  | 67 additional rows in JSON |

## Audit boundary

- Product code was not changed.
- This audit reports ownership and dependency facts; it does not authorize migration.
- XMIDs remain stable identities during migration unless a separately governed move is approved.
- The final product structure is fixed by ARCH-DECISION-012.
- Physical Core -> Scene model, permission, XMLID and data migration is frozen.
