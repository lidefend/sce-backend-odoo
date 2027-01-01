# Split Plan Queue

Generated from `complexity_budget_report.md` split-plan-required files.

## Summary

- Split-plan files: `116`
- P0: `0`
- P1: `48`
- P2: `68`

## Queue

| Priority | Lines | Owner | File | Decomposition Direction |
| --- | ---: | --- | --- | --- |
| P1 | 10441 | Platform owner | `addons/smart_core/core/unified_page_contract_v2_assembler.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 8624 | DevOps owner | `scripts/audit/approval_authority_audit.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 8534 | DevOps owner | `scripts/verify/test_frontend_dev_incremental.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 8465 | DevOps owner | `scripts/verify/frontend_dev_incremental.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 7683 | Construction backend owner | `addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 7328 | Platform owner | `addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 7322 | Platform owner | `addons/smart_core/tests/test_ui_contract_v2_boundaries.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 7111 | DevOps owner | `scripts/verify/frontend_scene_component_bridge_guard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 6620 | Architecture owner | `addons/smart_construction_acceptance_fixture/tests/test_p0_04_contract_compilation_probe.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 5273 | DevOps owner | `scripts/verify/business_config_approval_runtime_smoke.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 5129 | Platform owner | `addons/smart_core/handlers/ui_contract_v2.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 5028 | DevOps owner | `scripts/verify/local_dev_candidate_visual_smoke.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 4979 | DevOps owner | `scripts/verify/test_payment_approval_state_machine.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 4925 | Platform owner | `addons/smart_core/app_config_engine/services/assemblers/page_assembler.py` | Separate parser/assembler/dispatcher responsibilities and preserve backend source-of-truth boundary. |
| P1 | 4643 | Frontend owner | `frontend/apps/web/src/app/contracts/v2/schema.ts` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 4606 | DevOps owner | `scripts/ops/daily_runtime_database_duty.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 4101 | Frontend owner | `frontend/apps/web/src/views/ActionView.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P1 | 4062 | Construction backend owner | `addons/smart_construction_core/models/core/material_acceptance.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P1 | 3994 | Construction backend owner | `addons/smart_construction_core/models/core/payment_request.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P1 | 3946 | Architecture owner | `addons/smart_construction_scene/tests/test_tenant_scene_activation.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 3845 | DevOps owner | `scripts/ops/test_daily_runtime_database_duty.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 3756 | Construction backend owner | `addons/smart_construction_core/tests/test_p0_state_closure.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 3667 | Platform owner | `addons/smart_core/handlers/form_field_configuration.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 3454 | Platform owner | `addons/smart_core/tests/test_form_field_configuration_params.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 3432 | Platform owner | `addons/smart_core/delivery/menu_service.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 3263 | Construction backend owner | `addons/smart_construction_core/security/sc_record_rules.xml` | Split data/view records by product domain and manifest load order. |
| P1 | 3222 | Platform owner | `addons/smart_core/tests/test_menu_configuration_audit.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 3169 | Platform owner | `addons/smart_core/handlers/api_data.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 3139 | Construction backend owner | `addons/smart_construction_core/tests/test_business_role.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 2928 | Platform owner | `addons/smart_core/core/workspace_home_contract_builder.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 2836 | Platform owner | `addons/smart_core/tests/test_api_data_list_param_boundaries.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 2767 | Platform owner | `addons/smart_core/delivery/platform_capability_explorer.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 2587 | Platform owner | `addons/smart_core/tests/test_odoo_native_alignment_boundaries.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 2135 | Platform owner | `addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py` | Separate parser/assembler/dispatcher responsibilities and preserve backend source-of-truth boundary. |
| P1 | 2047 | Platform owner | `addons/smart_core/tests/test_delivery_menu_entry_target.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 1983 | Platform owner | `addons/smart_core/handlers/system_init.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 1932 | Platform owner | `addons/smart_core/handlers/menu_configuration.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 1878 | Platform owner | `addons/smart_core/tests/test_native_view_parser_surfaces.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 1871 | Platform owner | `addons/smart_core/delivery/edition_release_snapshot_service.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 1847 | Platform owner | `addons/smart_core/delivery/release_operator_read_model_service.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 1815 | Platform owner | `addons/smart_core/core/page_contracts_builder.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 1684 | Platform owner | `addons/smart_core/core/scene_ready_contract_builder.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P1 | 1659 | Platform owner | `addons/smart_core/handlers/ui_contract_v2_projection.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 1657 | Platform owner | `addons/smart_core/tests/test_execute_button_server_action_boundaries.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 1656 | Platform owner | `addons/smart_core/app_config_engine/models/app_view_config.py` | Separate parser/assembler/dispatcher responsibilities and preserve backend source-of-truth boundary. |
| P1 | 1564 | Platform owner | `addons/smart_core/tests/test_load_contract_response_cache.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P1 | 1559 | Platform owner | `addons/smart_core/handlers/business_config_surface.py` | Extract parsing, validation, assembly, and response mapping into owned services. |
| P1 | 1552 | Platform owner | `addons/smart_core/tests/test_view_orchestrator.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 2837 | DevOps owner | `scripts/ci/test_contract_mechanism_impact.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2814 | Construction backend owner | `addons/smart_construction_core/tests/test_user_feedback_business_views.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 2765 | Construction backend owner | `addons/smart_construction_core/tests/test_p1_payment_request_capability.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 2658 | Frontend owner | `frontend/apps/web/src/pages/ContractFormPage.vue` | Assessed Wave3 Round2 (no further split value; 5587→1857 integration shell). Keep under P2 growth guard. |
| P2 | 2564 | Construction backend owner | `addons/smart_construction_core/wizard/project_boq_import_wizard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2547 | DevOps owner | `scripts/ci/contract_mechanism_impact.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2472 | DevOps owner | `scripts/verify/test_frontend_professional_component_registry_guard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2461 | DevOps owner | `scripts/ops/daily_runtime_tenant_customer_bootstrap.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2421 | DevOps owner | `scripts/audit/build_scenario_product_organization.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2399 | DevOps owner | `scripts/audit/init_data_fact_inventory.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2351 | DevOps owner | `scripts/verify/frontend_delivery_hardening_browser.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2342 | DevOps owner | `scripts/verify/backend_business_fact_model_audit.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2250 | DevOps owner | `scripts/verify/registry.yaml` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2234 | DevOps owner | `scripts/ci/test_backend_suite_plan.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2229 | DevOps owner | `scripts/verify/local_dev_project_profile_write_browser.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2159 | Construction backend owner | `addons/smart_construction_core/services/enterprise_initialization_diagnosis.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2153 | Frontend owner | `frontend/apps/web/src/pages/ListPage.vue` | Assessed Wave3 Round12 (no further split value; component/helper extraction done, max logic block 51 lines). Keep under P2 growth guard. |
| P2 | 2147 | Architecture owner | `addons/smart_construction_acceptance_fixture/tools/frontend_productization_fixture.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2123 | Construction backend owner | `addons/smart_construction_core/models/core/subcontract_management.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 2111 | DevOps owner | `scripts/verify/frontend_professional_component_registry_guard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2103 | Construction backend owner | `addons/smart_construction_core/models/support/business_role.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 2068 | DevOps owner | `scripts/audit/generate_change_impact_verification_inventory.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2063 | DevOps owner | `scripts/verify/test_coverage_registry.yaml` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2048 | Construction backend owner | `addons/smart_construction_core/tests/configuration_fact_reconciliation.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 2037 | DevOps owner | `scripts/audit/build_role_authority_matrix.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 2021 | Construction backend owner | `addons/smart_construction_core/models/core/project_core.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 2004 | Construction backend owner | `addons/smart_construction_core/tests/test_project_authorization_foundation.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 1970 | Construction backend owner | `addons/smart_construction_core/tests/test_product_capability_contract_matrix.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 1916 | Construction backend owner | `addons/smart_construction_core/tests/test_p1_finance_projection_authority.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 1897 | Frontend owner | `frontend/apps/web/src/views/ReleaseOperatorView.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P2 | 1895 | Construction backend owner | `addons/smart_construction_core/models/support/business_role_change.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 1859 | Frontend owner | `frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P2 | 1858 | Construction backend owner | `addons/smart_construction_core/core_extension.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1838 | Frontend owner | `frontend/apps/web/src/stores/session.ts` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1836 | DevOps owner | `scripts/ci/test_ci_risk_workflow_contract.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1834 | DevOps owner | `scripts/verify/local_dev_payment_request_floorplan_submit.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1830 | DevOps owner | `scripts/audit/verification_lane_coverage.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1818 | Frontend owner | `frontend/apps/web/src/components/template/FormSection.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P2 | 1798 | DevOps owner | `scripts/dev/local_test_runner.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1782 | DevOps owner | `scripts/verify/test_local_test_runner.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1774 | DevOps owner | `scripts/verify/business_entry_matrix_browser.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1770 | DevOps owner | `scripts/verify/industry_module_product_boundary_guard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1769 | DevOps owner | `scripts/verify/frontend_list_surface_structure_browser.mjs` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1765 | Frontend owner | `frontend/apps/web/src/components/template/NativeFormTreeRenderer.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P2 | 1763 | Construction backend owner | `addons/smart_construction_core/tests/test_context_workspace_native_lowcode.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 1745 | DevOps owner | `scripts/verify/test_frontend_standard_preview.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1730 | DevOps owner | `scripts/verify/system_performance_baseline.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1687 | Construction backend owner | `addons/smart_construction_core/models/core/settlement_order.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 1687 | Construction backend owner | `addons/smart_construction_core/services/scenario_surface_projection.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1680 | Frontend owner | `frontend/apps/web/src/layouts/AppShell.vue` | Extract composables, child panels, data adapters, and action handlers; keep the route component as orchestration shell. |
| P2 | 1669 | DevOps owner | `scripts/release/release_publication.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1654 | DevOps owner | `scripts/audit/test_approval_authority_audit.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1636 | DevOps owner | `scripts/ops/test_daily_runtime_tenant_customer_bootstrap.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1623 | Construction backend owner | `addons/smart_construction_core/tests/test_core_extension_v2_finalize.py` | Split fixtures, scenario builders, and assertion groups by behavior area. |
| P2 | 1618 | DevOps owner | `scripts/ops/registry_audit_environment.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1602 | DevOps owner | `scripts/ci/backend_suite_plan.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1592 | DevOps owner | `scripts/ops/dev_acceptance_release_probe.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1583 | DevOps owner | `scripts/verify/test_acceptance_evolution_binding_guard.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1538 | DevOps owner | `scripts/ops/agent_dispatch_inbox.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1523 | Construction backend owner | `addons/smart_construction_core/core_extension_policy_maps.py` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1511 | Construction backend owner | `addons/smart_construction_core/models/support/contract_center.py` | Extract service methods for cross-model workflow, amount, and policy logic. |
| P2 | 1132 | DevOps owner | `.github/workflows/professional_quality_gate.yml` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 1102 | DevOps owner | `scripts/dev/frontend_acceptance_runtime.sh` | Move reusable logic into small scripts and keep shell as thin entrypoint. |
| P2 | 927 | DevOps owner | `.github/workflows/backend_test_suite.yml` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 802 | DevOps owner | `.github/workflows/frontend_release_gate.yml` | Define owner-specific decomposition plan before adding unrelated behavior. |
| P2 | 599 | DevOps owner | `scripts/audit/smoke_role_matrix.sh` | Move reusable logic into small scripts and keep shell as thin entrypoint. |
| P2 | 551 | DevOps owner | `scripts/ops/audit_project_actions.sh` | Move reusable logic into small scripts and keep shell as thin entrypoint. |
| P2 | 538 | DevOps owner | `scripts/test/frontend_productization_fixture.sh` | Move reusable logic into small scripts and keep shell as thin entrypoint. |

## Enforcement Rule

- P0 files require a split plan before accepting non-defect feature additions.
- P1 files require owner review when touched.
- P2 files may be handled opportunistically, but should not grow without reason.
