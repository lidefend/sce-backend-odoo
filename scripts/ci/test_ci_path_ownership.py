#!/usr/bin/env python3
from __future__ import annotations

import json
import unittest
from pathlib import Path

try:
    from scripts.ci import backend_impact_plan as planner
    from scripts.ci import ci_path_ownership as ownership
    from scripts.ci.ci_risk_classifier import classify
except ImportError:
    import backend_impact_plan as planner
    import ci_path_ownership as ownership
    from ci_risk_classifier import classify


def module(deps=()):
    return {
        "depends": set(deps),
        "tests": True,
        "installable": True,
        "file_inputs": [],
        "unresolved_file_reads": [],
        "unresolved_imports": [],
        "unresolved_sql": [],
        "external_imports": [],
        "sql_reads": [],
    }


class PathOwnershipRegistryTest(unittest.TestCase):
    def test_current_contract_guards_select_real_checks_without_orm(self):
        cases = {
            "scripts/verify/frontend_v2_policy_projection_guard.py": "verify.unified_page_contract.v2.stable_projection",
            "scripts/verify/test_frontend_v2_policy_projection_guard.py": "verify.unified_page_contract.v2.stable_projection",
            "scripts/verify/ui_contract_v2_contract_boundary_guard.py": "verify.unified_page_contract.v2.stable_projection",
            "scripts/verify/unified_page_contract_v2_intent_guard.py": "verify.unified_page_contract.v2.intent",
            "scripts/verify/unified_page_contract_v2_guard_inventory.py": "verify.unified_page_contract.v2.guard_inventory",
            "scripts/verify/test_unified_page_contract_v2_guard_inventory.py": "verify.unified_page_contract.v2.guard_inventory",
            "scripts/verify/system_init_contract_closure_guard.py": "verify.system_init.contract.closure.guard",
            "scripts/verify/test_web_unified_page_contract_v2_guard_row_identity.py": "verify.unified_page_contract.v2.web_consumer",
            "scripts/verify/web_contract_v2_frontend_architecture_guard.py": "verify.unified_page_contract.v2.web_architecture",
            "scripts/verify/test_web_contract_v2_frontend_architecture_guard.py": "verify.unified_page_contract.v2.web_architecture",
            "scripts/verify/construction_core_extension_policy_maps_split_guard.py": "verify.construction.policy_maps.unit",
            "scripts/verify/test_validation_delivery_plan.py": "verify.validation.delivery.unit",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                result = ownership.classify_paths([path])
                self.assertEqual(result.local_tool_checks, (target,))
                self.assertFalse(result.backend_changed)
                self.assertFalse(result.backend_runtime_changed)
                self.assertFalse(result.unknown_paths)

    def test_daily_runtime_duty_declaration_uses_deployment_checks(self):
        path = "config/ops/daily_runtime_database_duties.v1.json"
        neighbour = "config/ops/daily_runtime_database_duties.v2.json"
        result = ownership.classify_paths([path, neighbour])
        self.assertEqual(result.category_for(path).id, "daily_runtime_deployment")
        self.assertIn("verify.daily.runtime.database.duty", result.local_tool_checks)
        self.assertEqual(result.unknown_paths, (neighbour,))
        self.assertFalse(result.backend_runtime_changed)

    def test_demo_loading_selects_local_lifecycle(self):
        for path in (
            "scripts/demo/load_full.sh",
            "scripts/demo/load_release.sh",
            "scripts/dev/local_dev_demo_authority_preflight.py",
            "scripts/dev/local_dev_demo_authority_verify.sh",
            "scripts/dev/local_dev_product_release_prepare.py",
            "scripts/dev/local_platform_release_apply.py",
            "scripts/verify/test_local_dev_product_release_prepare.py",
        ):
            with self.subTest(path=path):
                result = ownership.classify_paths([path])
                self.assertFalse(result.unknown_paths)
                self.assertEqual(result.category_for(path).id, "local_platform_control")
                self.assertEqual(result.category_for(path).risk, "high")
                self.assertFalse(result.backend_runtime_changed)
                self.assertTrue(result.control_plane_changed)
                self.assertEqual(set(result.local_tool_checks), {"verify.local.development_lifecycle.unit"})
                self.assertEqual(set(result.tool_checks), set(result.local_tool_checks))

        neighbour = "scripts/dev/local_dev_product_release_prepare_v2.py"
        self.assertEqual(ownership.classify_paths([neighbour]).unknown_paths, (neighbour,))

    def test_only_opted_in_pure_owners_are_local_targets(self):
        result = ownership.classify_paths([
            "scripts/verify/new_product_browser.mjs",
            "docs/architecture/unified_page_contract_v2/snapshots/assembler_mapping_snapshot_v2.json",
            "scripts/ops/safe_branch_sync_main.py",
        ])
        self.assertEqual(set(result.local_tool_checks), {
            "verify.frontend.playwright_vendor_coupling.guard",
            "verify.contract.page_v1_zero_residue.guard",
        })
        self.assertGreater(len(result.tool_checks), len(result.local_tool_checks))

    def test_local_runtime_checks_stay_out_of_remote_tool_checks(self):
        path = "scripts/verify/local_dev_collaboration_realtime_user_journey.sh"
        result = ownership.classify_paths([path])
        self.assertEqual(
            result.category_for(path).tool_checks,
            ("verify.collaboration_realtime.user_acceptance.unit",),
        )
        self.assertEqual(
            set(result.local_tool_checks),
            {
                "verify.collaboration_realtime.user_acceptance.unit",
                "verify.local.dev.collaboration_realtime.user_journey",
            },
        )
        self.assertNotIn(
            "verify.local.dev.collaboration_realtime.user_journey",
            result.tool_checks,
        )

    def test_namespace_retained_evidence_is_local_only(self):
        path = "scripts/verify/platform_namespace_enrollment_evidence.py"
        result = ownership.classify_paths([path])
        self.assertEqual(
            result.category_for(path).tool_checks,
            ("verify.platform.namespace.enrollment.evidence.unit",),
        )
        self.assertEqual(
            set(result.local_tool_checks),
            {
                "verify.platform.namespace.enrollment.evidence",
                "verify.platform.namespace.enrollment.evidence.unit",
            },
        )
        self.assertNotIn(
            "verify.platform.namespace.enrollment.evidence",
            result.tool_checks,
        )

    def category(self, path: str) -> str:
        result = ownership.classify_paths([path])
        self.assertEqual([], list(result.unknown_paths))
        return result.assignments[path]

    def test_frontend_quality_tooling_is_not_backend_quality_tooling(self):
        result = ownership.classify_paths([
            "scripts/verify/frontend_contract_basis_guard.py",
            "scripts/verify/test_frontend_contract_basis_guard.py",
        ])
        self.assertEqual(
            set(result.assignments.values()),
            {"frontend_quality_tooling"},
        )
        self.assertTrue(result.frontend_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.control_plane_changed)

        ci_result = ownership.classify_paths([
            "scripts/ci/frontend_professional_extension_guard.py",
        ])
        self.assertEqual(
            ci_result.assignments["scripts/ci/frontend_professional_extension_guard.py"],
            "frontend_ci_tooling",
        )
        self.assertTrue(ci_result.frontend_changed)
        self.assertFalse(ci_result.backend_changed)
        self.assertTrue(ci_result.control_plane_changed)

    def test_non_frontend_verify_script_remains_backend_tooling(self):
        result = ownership.classify_paths([
            "scripts/verify/backend_contract_guard.py",
        ])
        self.assertEqual(result.assignments, {
            "scripts/verify/backend_contract_guard.py": "backend_quality_tooling",
        })
        self.assertTrue(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)

    def test_frontend_and_codex_makefiles_have_different_owners(self):
        result = ownership.classify_paths([
            "make/frontend.mk",
            "make/codex.mk",
            "make/frontend_professional_extensions.mk",
        ])
        self.assertEqual(result.assignments["make/frontend.mk"], "frontend_delivery_make")
        self.assertEqual(result.assignments["make/codex.mk"], "codex_control_plane")
        self.assertEqual(
            result.assignments["make/frontend_professional_extensions.mk"],
            "frontend_extension_make",
        )

    def test_agent_run_registration_and_governance_are_distinct(self):
        self.assertEqual(
            self.category(".agent/runs/FE-LOOP-02/run.json"),
            "agent_run_registration",
        )
        self.assertEqual(
            self.category(".agent/active-runs.json"),
            "agent_run_registration",
        )
        self.assertEqual(
            self.category(".agent/context.yaml"),
            "agent_governance",
        )
        self.assertEqual(
            self.category(".agent/decisions/ci-path-ownership.yaml"),
            "agent_governance",
        )

    def test_unknown_and_invalid_paths_are_visible(self):
        result = ownership.classify_paths(["unexpected/path.bin", "../escape.py"])
        self.assertEqual(result.unknown_paths, ("unexpected/path.bin",))
        self.assertEqual(len(result.invalid_paths), 1)

    def test_risk_policy_names_the_shared_ownership_registry(self):
        policy = json.loads(
            (Path(__file__).resolve().parents[2] / "config/ci/risk_tiering_v1.json").read_text()
        )
        self.assertEqual(
            policy["path_ownership_registry"],
            "config/ci/path_ownership_v1.json",
        )

    def test_production_frontend_static_delivery_has_no_orm_scope(self):
        for path in (
            "config/nginx/conf.d/production-candidate.conf",
            "scripts/render_nginx_conf.sh",
        ):
            result = ownership.classify_paths([path])
            self.assertEqual(
                result.assignments[path], "production_frontend_static_delivery"
            )
            self.assertEqual(
                result.category_for(path).tool_checks,
                ("verify.environment.topology.guard",),
            )
            self.assertTrue(result.frontend_changed)
            self.assertFalse(result.backend_runtime_changed)

    def test_known_toolchain_config_paths_have_exact_nonruntime_owners(self):
        probe = "config/frontend/probe_toolchain_registry.json"
        performance = "config/frontend/release_performance_budgets_v1.json"
        secrets = "config/security/secret_scan_false_positives.v1.json"
        result = ownership.classify_paths([probe, performance, secrets])

        self.assertEqual(result.assignments[probe], "frontend_probe_toolchain_config")
        self.assertEqual(
            result.assignments[performance],
            "frontend_performance_policy_config",
        )
        self.assertEqual(result.assignments[secrets], "security_scan_exception_config")
        self.assertEqual(result.unknown_paths, ())
        self.assertTrue(result.frontend_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertTrue(result.control_plane_changed)
        self.assertEqual(
            result.category_for(probe).tool_checks,
            ("verify.local.dev.project_profile_write.unit",),
        )
        self.assertEqual(
            result.category_for(performance).tool_checks,
            (
                "verify.frontend.performance.decision.unit",
                "verify.frontend.release_tools.unit",
            ),
        )
        self.assertEqual(
            result.category_for(secrets).tool_checks,
            ("security.secrets.scan",),
        )

    def test_acceptance_contract_inputs_have_exact_nonruntime_owners(self):
        expected = {
            "config/acceptance/evolution_binding.v1.json":
                "acceptance_evolution_binding_config",
            "config/acceptance/backend_contract_instance_v1.json":
                "acceptance_contract_instance_config",
            "config/acceptance/backend_contract_instance_daily_v1.json":
                "daily_acceptance_contract_instance_config",
            "config/contract/page_contract_v1_retirement_manifest.json":
                "contract_retirement_manifest_config",
            "config/contract/workflow_state_phase_dead_entries.v1.json":
                "native_view_workflow_action_coverage",
        }
        result = ownership.classify_paths(expected)
        self.assertEqual(result.assignments, expected)
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.frontend_changed)

    def test_exact_acceptance_carrier_paths_do_not_admit_neighbours(self):
        for path, category, check in (
            ("config/frontend/acceptance_environments_v1.json", "frontend_acceptance_policy_config",
             "verify.frontend.acceptance.environment.guard"),
            ("scripts/dev/frontend_acceptance_runtime_profile.py", "candidate_acceptance_tooling",
             "verify.candidate.profile.unit"),
            ("scripts/dev/frontend_release_disposable.py", "frontend_disposable_carrier",
             "verify.acceptance.disposable.unit"),
        ):
            with self.subTest(path=path):
                result = ownership.classify_paths([path])
                self.assertEqual(result.assignments[path], category)
                self.assertTrue(result.control_plane_changed)
                self.assertFalse(result.backend_runtime_changed)
                self.assertIn(check, result.tool_checks)
                neighbour = path.replace(".", "_other.")
                self.assertIn(neighbour, ownership.classify_paths([neighbour]).unknown_paths)

    def test_g1_acceptance_baseline_checks_evidence_and_all_fingerprinted_assets(self):
        baseline_check = "verify.g1.acceptance.baseline"
        for path in (
            "config/frontend/acceptance_environments_v1.json",
            "config/frontend/acceptance_evidence_contract_v1.schema.json",
            "config/frontend/acceptance_tool_matrix_v1.json",
            "docs/planning/custom-frontend-integration/G1_BASELINE_EVIDENCE.json",
        ):
            with self.subTest(path=path):
                result = ownership.classify_paths([path])
                self.assertIn(baseline_check, result.tool_checks)
                self.assertIn(baseline_check, result.local_tool_checks)
                self.assertIn("verify.frontend.acceptance.environment.guard", result.tool_checks)
                self.assertFalse(result.backend_runtime_changed)

        nearby_document = "docs/planning/custom-frontend-integration/G1_CAPABILITY_INVENTORY.md"
        result = ownership.classify_paths([nearby_document])
        self.assertNotIn(baseline_check, result.tool_checks)

    def test_candidate_acceptance_tooling_is_a_nonruntime_control_plane(self):
        paths = {
            "make/dev.mk",
            "scripts/dev/candidate_runtime_identity.py",
            "scripts/dev/frontend_acceptance_runtime.sh",
            "scripts/verify/test_candidate_runtime_identity.py",
            "scripts/verify/test_frontend_acceptance_candidate_guards.py",
            "scripts/verify/test_frontend_acceptance_runtime_profile.py",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(set(result.assignments.values()), {"candidate_acceptance_tooling"})
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.frontend_changed)
        self.assertEqual(
            result.category_for("scripts/dev/candidate_runtime_identity.py").tool_checks,
            (
                "verify.candidate.profile.unit",
                "verify.release.business_completion.unit",
            ),
        )

    def test_clean_page_probe_tooling_is_a_nonruntime_frontend_control_plane(self):
        paths = {
            "scripts/dev/local_clean_finance_pages_probe.mjs",
            "scripts/dev/local_clean_quality_tax_pages_probe.mjs",
            "scripts/dev/local_clean_enterprise_setup_probe.mjs",
            "scripts/dev/local_clean_finance_approval_configure_probe.mjs",
            "scripts/dev/local_clean_finance_approval_journey_probe.mjs",
            "scripts/dev/local_clean_finance_data_permission_probe.mjs",
            "scripts/dev/local_clean_finance_payment_journey_probe.mjs",
            "scripts/dev/local_clean_finance_e2e.sh",
            "scripts/dev/local_clean_finance_fixture.sh",
            "scripts/dev/local_clean_project_create_1489.sh",
            "scripts/dev/local_clean_project_create_1489_probe.mjs",
            "scripts/dev/local_clean_project_progress_1498.sh",
            "scripts/dev/local_clean_project_progress_1498_fixture.py",
            "scripts/dev/local_clean_project_progress_1498_probe.mjs",
            "scripts/dev/local_dev_material_acceptance_1495.sh",
            "scripts/dev/local_dev_material_acceptance_1495_ids.py",
            "scripts/dev/local_dev_material_acceptance_1495_probe.mjs",
            "scripts/dev/local_dev_material_stock_1496.sh",
            "scripts/dev/local_dev_material_stock_1496_activate.py",
            "scripts/dev/local_dev_material_stock_1496_flow.py",
            "scripts/dev/local_dev_material_stock_1496_ids.py",
            "scripts/dev/local_dev_material_stock_1496_probe.mjs",
            "scripts/dev/local_dev_material_stock_1496_readback.py",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(set(result.assignments.values()), {"browser_probe_tooling"})
        self.assertTrue(result.frontend_changed)
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.unknown_paths)
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(
                    result.category_for(path).tool_checks,
                    ("verify.frontend.playwright_vendor_coupling.guard",),
                )

    def test_shared_environment_loader_is_nonruntime_control_plane(self):
        paths = {
            "scripts/common/env.sh",
            "scripts/verify/test_common_env_explicit_path.py",
            "scripts/verify/test_env_external_topology_precedence.sh",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(
            set(result.assignments.values()),
            {"shared_runtime_environment_tooling"},
        )
        self.assertTrue(result.frontend_changed)
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.unknown_paths)
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(
                    result.category_for(path).tool_checks,
                    (
                        "verify.frontend.runtime_environment.unit",
                        "verify.local.development_lifecycle.unit",
                    ),
                )

    def test_frontend_acceptance_ci_tooling_is_nonruntime_control_plane(self):
        paths = {
            "scripts/ci/frontend_performance_control_checkout.sh",
            "scripts/ci/test_frontend_performance_control_checkout.py",
            "scripts/common/frontend_release_ci_identity.sh",
            "scripts/dev/frontend_acceptance_operation_entry.sh",
            "scripts/verify/frontend_release_ci_guard.py",
            "scripts/verify/test_frontend_release_ci_guard.py",
            "scripts/verify/test_frontend_release_ci_identity.py",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(set(result.assignments.values()), {"frontend_acceptance_ci_tooling"})
        self.assertTrue(result.frontend_changed)
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(
                    result.category_for(path).tool_checks,
                    ("verify.ci.scheduled_gates",),
                )

    def test_product_configuration_fact_owners_are_precise_control_plane(self):
        paths = {
            "config/frontend/candidate_contract_receipt_v1.schema.json",
            "config/p1_payment_request_capability_contract_v1.json",
            "config/product_menu_contract_v1.json",
            "config/product_scenario_organization_v1.json",
            "scripts/contract/generate_semantic_registry.py",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(
            set(result.assignments.values()),
            {"product_configuration_fact_owners"},
        )
        self.assertTrue(result.control_plane_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.frontend_changed)
        self.assertFalse(result.unknown_paths)
        self.assertEqual(
            set(result.tool_checks),
            {
                "verify.acceptance.evolution.binding.unit",
                "verify.native_business.declarations.guard",
                "verify.product.scenario.organization.unit",
                "verify.semantic.registry.lint",
            },
        )

    def test_database_lifecycle_tooling_selects_own_checks_without_managed_regression(self):
        paths = [
            "scripts/db/create.sh",
            "scripts/test/frontend_acceptance_db_ensure.sh",
        ]
        graph = {"kernel": module(), "bundle": module(["kernel"])}
        for path in paths:
            with self.subTest(path=path):
                registry = ownership.classify_paths([path])
                risk = classify([path], event_name="pull_request")
                backend = planner.select([path], graph, graph)

                self.assertEqual(
                    registry.assignments[path], "database_lifecycle_tooling"
                )
                self.assertFalse(risk.backend_changed)
                self.assertFalse(risk.backend_runtime_changed)
                self.assertTrue(risk.control_plane_changed)
                self.assertTrue(risk.orm_required)
                self.assertEqual(risk.orm_scopes, ())
                self.assertFalse(risk.managed_orm_required)
                self.assertEqual(risk.outputs()["payment_orm_required"], "false")
                self.assertEqual(backend["mode"], "incremental")
                self.assertEqual(backend["modules"], [])
                self.assertNotIn("shared_runtime:" + path, backend["reasons"])
                self.assertIn(
                    "verify.frontend.acceptance.db_preparation.unit",
                    backend["tool_checks"],
                )
                self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_ownership_tool_checks_name_registered_make_targets(self):
        makefiles = sorted((Path(__file__).resolve().parents[2] / "make").glob("*.mk"))
        targets_text = "\n".join(path.read_text(encoding="utf-8") for path in makefiles)
        checks = {
            target
            for category in ownership.load_registry().values()
            for target in category.tool_checks + category.local_runtime_checks
        }
        self.assertTrue(checks)
        for target in sorted(checks):
            with self.subTest(target=target):
                self.assertIn(f"{target}:", targets_text)


class FiveCiScenarioTest(unittest.TestCase):
    def setUp(self):
        self.graph = {
            "kernel": module(),
            "bundle": module(["kernel"]),
            "unrelated": module(),
        }

    def classify(self, *paths: str):
        return classify(paths, event_name="pull_request")

    def plan(self, *paths: str):
        return planner.select(list(paths), self.graph, self.graph)

    def test_pure_frontend_runs_frontend_scope_without_backend_or_orm(self):
        path = "frontend/apps/web/src/pages/ProjectList.vue"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "STANDARD")
        self.assertEqual(risk.frontend_mode, "standard")
        self.assertTrue(risk.frontend_changed)
        self.assertFalse(risk.backend_changed)
        self.assertFalse(risk.control_plane_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.orm_required)
        self.assertEqual(backend["modules"], [])
        self.assertEqual(backend["tool_checks"], [])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_pure_frontend_quality_tooling_skips_runtime_suite(self):
        path = "scripts/verify/frontend_contract_basis_guard.py"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "STANDARD")
        self.assertTrue(risk.frontend_changed)
        self.assertFalse(risk.frontend_runtime_changed)
        self.assertFalse(risk.backend_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.control_plane_changed)
        self.assertEqual(risk.frontend_mode, "skip")
        self.assertEqual(risk.professional_mode, "fast")
        self.assertEqual(backend["modules"], [])
        self.assertIn("verify.frontend.dev.incremental.unit", backend["tool_checks"])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_backend_quality_tooling_is_governance_without_runtime(self):
        path = "scripts/verify/backend_contract_guard.py"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "STANDARD")
        self.assertFalse(risk.frontend_changed)
        self.assertTrue(risk.backend_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.control_plane_changed)
        self.assertEqual(risk.professional_mode, "governance")
        self.assertFalse(risk.orm_required)
        self.assertEqual(backend["modules"], [])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_pure_backend_runs_only_selected_module_closure(self):
        path = "addons/bundle/models/record.py"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "STANDARD")
        self.assertFalse(risk.frontend_changed)
        self.assertTrue(risk.backend_changed)
        self.assertTrue(risk.backend_runtime_changed)
        self.assertFalse(risk.control_plane_changed)
        self.assertTrue(risk.orm_required)
        self.assertEqual(backend["modules"], ["bundle"])
        self.assertEqual(backend["mode"], "incremental")

    def test_mixed_change_keeps_frontend_and_backend_mandatory_scopes(self):
        frontend = "frontend/apps/web/src/pages/ProjectList.vue"
        backend_path = "addons/bundle/models/record.py"
        risk = self.classify(frontend, backend_path)
        backend = self.plan(frontend, backend_path)
        self.assertEqual(risk.lane, "STANDARD")
        self.assertTrue(risk.frontend_changed)
        self.assertTrue(risk.backend_changed)
        self.assertTrue(risk.backend_runtime_changed)
        self.assertFalse(risk.control_plane_changed)
        self.assertTrue(risk.orm_required)
        self.assertEqual(backend["modules"], ["bundle"])
        self.assertEqual(backend["mode"], "incremental")

    def test_backend_ci_tooling_requires_control_plane_and_product_responsibility(self):
        path = "scripts/ci/backend_impact_plan.py"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "HIGH_RISK")
        self.assertEqual(risk.professional_mode, "full")
        self.assertFalse(risk.frontend_changed)
        self.assertTrue(risk.backend_changed)
        self.assertTrue(risk.backend_tooling_changed)
        self.assertTrue(risk.control_plane_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.orm_required)
        self.assertEqual(backend["modules"], [])
        self.assertTrue(backend["required"])
        self.assertIn("verify.ci.workflow.contract", backend["tool_checks"])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_chatter_followers_archived_read_uses_precise_unit_target(self):
        paths = {
            "addons/smart_core/handlers/chatter_followers.py",
            "addons/smart_core/tests/test_chatter_followers_boundaries.py",
        }
        result = ownership.classify_paths(paths)
        self.assertEqual(
            set(result.assignments.values()),
            {"chatter_followers_archived_read"},
        )
        self.assertTrue(result.backend_runtime_changed)
        self.assertFalse(result.frontend_changed)
        self.assertEqual(
            set(result.tool_checks),
            {"verify.smart_core.chatter_followers.unit"},
        )

    def test_pure_p4_ci_contract_is_control_plane_not_backend_runtime(self):
        for path in (
            "scripts/ci/backend_iteration_lanes.py",
            "scripts/ci/test_backend_iteration_lanes.py",
            "scripts/ci/test_backend_test_suite_dispatch_contract.py",
        ):
            with self.subTest(path=path):
                risk = self.classify(path)
                backend = self.plan(path)
                self.assertEqual(risk.lane, "HIGH_RISK")
                self.assertEqual(risk.professional_mode, "full")
                self.assertFalse(risk.frontend_changed)
                self.assertFalse(risk.backend_changed)
                self.assertFalse(risk.backend_runtime_changed)
                self.assertFalse(risk.backend_tooling_changed)
                self.assertTrue(risk.control_plane_changed)
                self.assertFalse(risk.orm_required)
                self.assertEqual(backend["modules"], [])
                self.assertFalse(backend["required"])
                self.assertIn(
                    "verify.ci.workflow.contract",
                    backend["tool_checks"],
                )

    def test_contract_mechanism_tests_stay_on_their_own_unit_target(self):
        for path in (
            "scripts/ci/contract_mechanism_impact.py",
            "scripts/ci/test_contract_mechanism_impact.py",
            "config/ci/contract_mechanism_impact_v1.json",
            (
                "addons/smart_construction_core/tests/"
                "configuration_fact_reconciliation.py"
            ),
        ):
            with self.subTest(path=path):
                summary = ownership.classify_paths({path})
                self.assertFalse(summary.backend_changed)
                self.assertFalse(summary.backend_runtime_changed)
                self.assertTrue(summary.control_plane_changed)
                self.assertEqual(
                    set(summary.tool_checks),
                    {"verify.contract.mechanism_impact.unit"},
                )

    def test_dev_test_makefile_is_control_plane_tooling(self):
        risk = self.classify("make/dev_test.mk")
        backend = self.plan("make/dev_test.mk")
        self.assertEqual(risk.lane, "HIGH_RISK")
        self.assertFalse(risk.backend_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertTrue(risk.control_plane_changed)
        self.assertFalse(risk.orm_required)
        self.assertEqual(backend["modules"], [])
        self.assertFalse(backend["required"])
        self.assertIn("verify.ci.scheduled_gates", backend["tool_checks"])
        self.assertIn("verify.github_actions.security", backend["tool_checks"])

    def test_release_and_security_control_plane_do_not_trigger_module_suite(self):
        paths = [
            ".github/workflows/frontend_release_gate.yml",
            "scripts/release/publish.py",
            "scripts/verify/github_actions_security_guard.py",
        ]
        risk = self.classify(*paths)
        backend = self.plan(*paths)
        self.assertEqual(risk.lane, "HIGH_RISK")
        self.assertFalse(risk.frontend_changed)
        self.assertFalse(risk.backend_changed)
        self.assertTrue(risk.control_plane_changed)
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.orm_required)
        self.assertEqual(risk.frontend_mode, "skip")
        self.assertEqual(backend["modules"], [])
        self.assertIn("verify.ci.scheduled_gates", backend["tool_checks"])
        self.assertIn("verify.github_actions.security", backend["tool_checks"])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")

    def test_unknown_path_still_fails_closed(self):
        path = "unexpected/new-surface.bin"
        risk = self.classify(path)
        backend = self.plan(path)
        self.assertEqual(risk.lane, "HIGH_RISK")
        self.assertIn("unknown_path_fail_closed", risk.reasons)
        self.assertTrue(risk.orm_required)
        self.assertEqual(backend["mode"], "full")
        self.assertEqual(backend["modules"], sorted(self.graph))
        self.assertIn("unknown_impact:" + path, backend["reasons"])

    def test_frontend_and_codex_makefiles_trigger_different_checks(self):
        frontend_risk = self.classify("make/frontend.mk")
        codex_risk = self.classify("make/codex.mk")
        frontend_plan = self.plan("make/frontend.mk")
        codex_plan = self.plan("make/codex.mk")
        self.assertTrue(frontend_risk.frontend_changed)
        self.assertFalse(frontend_risk.backend_changed)
        self.assertFalse(frontend_risk.control_plane_changed)
        self.assertTrue(frontend_risk.frontend_full_required)
        self.assertFalse(codex_risk.frontend_changed)
        self.assertFalse(codex_risk.backend_changed)
        self.assertTrue(codex_risk.control_plane_changed)
        self.assertIn("verify.frontend.dev.incremental.unit", frontend_plan["tool_checks"])
        self.assertIn("verify.baseline.iteration.execution.policy", frontend_plan["tool_checks"])
        self.assertNotIn("verify.pr.push.unit", frontend_plan["tool_checks"])
        self.assertIn("verify.pr.push.unit", codex_plan["tool_checks"])
        self.assertIn(
            "verify.branch.governance.consistency",
            codex_plan["tool_checks"],
        )
        self.assertNotIn("verify.frontend.dev.incremental.unit", codex_plan["tool_checks"])

    def test_agent_registration_is_fast_but_governance_is_control_plane_high_risk(self):
        registration = self.classify(".agent/runs/FE-LOOP-02/run.json")
        governance = self.classify(".agent/context.yaml")
        self.assertEqual(registration.lane, "FAST")
        self.assertTrue(registration.control_plane_changed)
        self.assertFalse(registration.backend_changed)
        self.assertFalse(registration.orm_required)
        self.assertEqual(governance.lane, "HIGH_RISK")
        self.assertTrue(governance.control_plane_changed)
        self.assertFalse(governance.backend_changed)
        self.assertFalse(governance.orm_required)
        self.assertIn(
            "verify.agent.ledger.unit",
            self.plan(".agent/runs/FE-LOOP-02/run.json")["tool_checks"],
        )

    def test_known_880_tooling_paths_do_not_expand_to_backend_or_orm(self):
        paths = [
            ".agent/active-runs.json",
            ".agent/goals/DELIVERED-ENTRY-COVERAGE-PROJECT-SAVE-20261113.yaml",
            ".agent/runs/DELIVERED-ENTRY-COVERAGE-PROJECT-SAVE-20261113/run.json",
            "config/frontend/probe_toolchain_registry.json",
            "config/security/secret_scan_false_positives.v1.json",
            "docs/engineering_convergence/complexity_budget_report.md",
            "docs/engineering_convergence/split_plan_queue.md",
            "docs/engineering_convergence/test_inventory.csv",
            "docs/engineering_convergence/test_inventory_summary.md",
            "docs/ops/iterations/delivered_entry_coverage_project_save_20261113.md",
            "make/dev.mk",
            "make/frontend.mk",
            "scripts/ops/dev_acceptance_release_probe.py",
            "scripts/verify/business_entry_matrix_browser.mjs",
            "scripts/verify/business_entry_matrix_incremental.py",
            "scripts/verify/business_entry_matrix_model.mjs",
            "scripts/verify/business_entry_matrix_overlay.json",
            "scripts/verify/business_entry_matrix_reuse_identity.test.mjs",
            "scripts/verify/business_entry_matrix_runtime_route.test.mjs",
            "scripts/verify/business_entry_matrix_scope.mjs",
            "scripts/verify/business_entry_negative_closures.mjs",
            "scripts/verify/frontend_dev_incremental.py",
            "scripts/verify/local_dev_project_profile_write_browser.mjs",
            "scripts/verify/local_dev_project_profile_write_contract.mjs",
            "scripts/verify/local_dev_project_profile_write_contract.test.mjs",
            "scripts/verify/released_navigation_target.mjs",
            "scripts/verify/test_business_entry_matrix_incremental.py",
            "scripts/verify/test_daily_acceptance_fixture_lane.py",
            "scripts/verify/test_dev_acceptance_release_identity.py",
            "scripts/verify/test_frontend_dev_incremental.py",
            "scripts/verify/test_local_dev_project_profile_write_fixture.py",
        ]
        registry = ownership.classify_paths(paths)
        risk = self.classify(*paths)
        backend = self.plan(*paths)

        self.assertEqual(registry.unknown_paths, ())
        self.assertFalse(risk.backend_runtime_changed)
        self.assertFalse(risk.orm_required)
        self.assertEqual(backend["mode"], "incremental")
        self.assertEqual(backend["modules"], [])
        self.assertEqual(backend["scope_status"], "NOT_APPLICABLE")
        self.assertEqual(backend["reasons"], [])
        self.assertIn("verify.local.dev.project_profile_write.unit", backend["tool_checks"])
        self.assertIn("security.secrets.scan", backend["tool_checks"])
        self.assertEqual(risk.managed_orm_required, False)
        self.assertEqual(risk.outputs()["payment_orm_required"], "false")


if __name__ == "__main__":
    unittest.main()
