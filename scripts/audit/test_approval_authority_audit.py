"""Non-zero unit checks for the read-only approval authority audit."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.audit import approval_authority_audit as audit


class ApprovalAuthorityAuditTest(unittest.TestCase):
    def test_policy_constants_cover_all_selection_models_and_scopes(self):
        constants = audit.parse_policy_constants()
        selection = dict(constants["BUSINESS_MODEL_SELECTION"])
        self.assertEqual(len(selection), 50)
        self.assertEqual(len(constants["APPROVAL_SCOPE_GROUP_XMLIDS"]), 17)
        self.assertEqual(len(constants["USER_VISIBLE_APPROVAL_TEMPLATES"]), 7)
        self.assertEqual(
            set(selection),
            set(constants["TIER_SYNC_SUPPORTED"]),
        )

    def test_python_templates_explain_seven_replaced_xmlids_and_twenty_seven_steps(self):
        constants = audit.parse_policy_constants()
        records, _functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        self.assertEqual(len(policies), 15)
        self.assertEqual(len(policies), sum(1 for _ in policies))
        self.assertEqual(len(steps), 35)
        self.assertEqual(len(replaced), 7)
        self.assertEqual(
            len([row for row in steps if not row["source_xmlid"]]),
            27,
        )
        self.assertTrue(
            {
                "smart_construction_core.approval_step_project_contract_10",
                "smart_construction_core.approval_step_general_contract_10",
                "smart_construction_core.approval_step_purchase_order_10",
                "smart_construction_core.approval_step_settlement_order_10",
                "smart_construction_core.approval_step_payment_request_10",
                "smart_construction_core.approval_step_receipt_income_10",
                "smart_construction_core.approval_step_settlement_adjustment_10",
            }.issubset(set(replaced))
        )

    def test_role_matrix_exposes_purchase_gap_and_duplicate_group(self):
        constants = audit.parse_policy_constants()
        rows, scopes = audit.build_role_scope_matrix(constants, runtime=None)
        self.assertEqual(len(rows), 17)
        self.assertEqual(scopes["purchase_manager"], [])
        self.assertEqual(scopes["business_admin"], [])
        by_scope = {row["scope_key"]: row for row in rows}
        self.assertEqual(by_scope["contract_user"]["duplicate_group"], "true")
        self.assertEqual(by_scope["operation_user"]["shared_group_with"], "contract_user")
        self.assertEqual(by_scope["business_admin"]["scope_label"], "配置审批执行人")
        self.assertEqual(
            by_scope["business_admin"]["policy_selection_label"],
            "业务配置管理员",
        )
        self.assertEqual(by_scope["business_admin"]["label_mismatch"], "true")

    def test_business_inventory_includes_unified_and_direct_models(self):
        constants = audit.parse_policy_constants()
        records, _functions = audit.parse_approval_xml()
        policies, _steps, _replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        models = audit.parse_model_facts()
        rows = audit.build_business_inventory(constants, models, policies)
        by_model = {row["model"]: row for row in rows}
        self.assertEqual(by_model["purchase.order"]["tier_enabled"], "true")
        self.assertEqual(by_model["sc.site.variation"]["tier_enabled"], "false")
        self.assertEqual(by_model["sc.contract.change"]["tier_enabled"], "false")
        self.assertIn(
            "业务单据直接审批（未接入统一规则）",
            {row["semantics"] for row in rows},
        )

    def test_gap_register_contains_required_findings_without_repairing_them(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        models = audit.parse_model_facts()
        business = audit.build_business_inventory(constants, models, policies)
        _roles, role_scopes = audit.build_role_scope_matrix(constants, runtime=None)
        gaps = audit.build_gap_register(
            policies, steps, replaced, role_scopes, business, runtime=None
        )
        ids = {row["gap_id"] for row in gaps}
        self.assertTrue(
            {
                "G-001",
                "G-002",
                "G-003",
                "G-004",
                "G-005",
                "G-006",
                "G-011",
            }.issubset(ids)
        )
        self.assertTrue(all(row["title"] for row in gaps))
        self.assertTrue(all(gap["source_evidence"] for gap in gaps))

    def test_static_generation_is_deterministic_and_has_required_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            old_output = audit.OUTPUT_DIR
            old_runtime = audit.RUNTIME_EVIDENCE
            try:
                audit.OUTPUT_DIR = Path(temp)
                audit.RUNTIME_EVIDENCE = Path(temp) / "approval_runtime_evidence.json"
                first = audit.generate_outputs(runtime=None)
                second = audit.generate_outputs(runtime=None)
                self.assertEqual(first, second)
                self.assertEqual(
                    set(first),
                    {
                        "approval_authority_audit.md",
                        "approval_business_inventory.csv",
                        "approval_initialization_inventory.csv",
                        "approval_role_scope_matrix.csv",
                        "approval_runtime_behavior.csv",
                        "approval_configuration_surface.csv",
                        "approval_execution_closure.csv",
                        "approval_gap_register.csv",
                        "approval_authority_matrix.json",
                    },
                )
                matrix = json.loads(first["approval_authority_matrix.json"])
                self.assertEqual(
                    matrix["schema"],
                    "sce.init_data_04c.approval_authority_matrix.v1",
                )
                self.assertEqual(len(matrix["runtime_behavior"]), 16)
            finally:
                audit.OUTPUT_DIR = old_output
                audit.RUNTIME_EVIDENCE = old_runtime

    def test_runtime_capture_program_compiles(self):
        program = audit._runtime_capture_program(
            source_policy_xmlids=["smart_construction_core.approval_policy_test"],
            source_step_xmlids=["smart_construction_core.approval_step_test"],
            policy_target_models=["payment.request"],
        )
        compile(program, "<approval-runtime-capture>", "exec")

    def test_tier_analysis_detects_deactivated_orphan(self):
        policies = [
            {
                "code": "demo",
                "name": "演示规则",
                "effective_approval_required": True,
                "effective_mode": "single",
            }
        ]
        steps = [
            {
                "policy_code": "demo",
                "target_model": "payment.request",
                "name": "财务审核",
                "group_xmlid": "smart_construction_core.group_finance",
                "scope_key": "finance_manager",
            }
        ]
        runtime = {
            "tier_definitions": [
                {
                    "id": 1,
                    "name": "演示规则 - 财务审核",
                    "model": "payment.request",
                    "reviewer_group_xmlid": "smart_construction_core.group_finance",
                    "active": True,
                },
                {
                    "id": 2,
                    "name": "演示规则 - 旧步骤",
                    "model": "payment.request",
                    "reviewer_group_xmlid": "smart_construction_core.group_finance",
                    "active": False,
                },
            ]
        }
        result = audit.analyze_tier_definitions(policies, steps, runtime)
        self.assertEqual(result["expected_count"], 1)
        self.assertEqual(result["matched_count"], 1)
        self.assertEqual(len(result["inactive_orphans"]), 1)
        self.assertEqual(result["runtime_active_count"], 1)

    def test_tier_server_action_mapping_is_complete(self):
        facts = audit.parse_approval_server_actions()
        self.assertEqual(len(facts["mapping"]), 49)
        self.assertEqual(len(facts["actions"]), 98)
        self.assertEqual(facts["missing_mapped_xmlids"], [])
        self.assertEqual(facts["unclaimed_tier_actions"], [])

    def test_csv_and_hook_scan_coverage_is_explicit(self):
        facts = audit.scan_auxiliary_initialization_sources()
        self.assertGreater(facts["csv_files_scanned"], 0)
        self.assertGreater(len(facts["manifest_hooks"]), 0)
        self.assertEqual(facts["csv_approval_producers"], [])
        self.assertEqual(facts["approval_hook_producers"], [])


if __name__ == "__main__":
    unittest.main()
