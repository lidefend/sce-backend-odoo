"""Non-zero unit checks for the read-only approval authority audit."""
from __future__ import annotations

from copy import deepcopy
import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.audit import approval_authority_audit as audit


class ApprovalAuthorityAuditTest(unittest.TestCase):
    def test_policy_constants_cover_all_selection_models_and_scopes(self):
        constants = audit.parse_policy_constants()
        selection = dict(constants["BUSINESS_MODEL_SELECTION"])
        self.assertEqual(len(selection), 52)
        self.assertEqual(len(constants["APPROVAL_SCOPE_GROUP_XMLIDS"]), 17)
        self.assertEqual(len(constants["USER_VISIBLE_APPROVAL_TEMPLATES"]), 0)
        self.assertFalse(constants["USER_VISIBLE_TEMPLATE_CONSTANTS_PRESENT"])
        self.assertFalse(constants["APPLY_USER_VISIBLE_APPROVAL_TEMPLATES_PRESENT"])
        self.assertEqual(
            set(selection),
            set(constants["TIER_SYNC_SUPPORTED"]),
        )

    def test_xml_is_the_sole_default_policy_and_step_source(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        self.assertEqual(len(policies), 15)
        self.assertEqual(len(steps), 15)
        self.assertEqual(replaced, [])
        self.assertTrue(all(step["source_xmlid"] for step in steps))
        self.assertTrue(all(step["source_kind"] == "xml_seed" for step in steps))
        self.assertTrue(all(not row["effective_approval_required"] for row in policies))
        self.assertTrue(all(row["effective_mode"] == "none" for row in policies))
        self.assertTrue(all(row["effective_step_count"] == 1 for row in policies))
        policy_functions = [
            row
            for row in functions
            if row["model"] == "sc.approval.policy"
            and row["method"]
            in {"write", "search", "apply_user_visible_approval_templates"}
        ]
        self.assertEqual(policy_functions, [])

    def test_runtime_role_guard_matches_generated_xml_default_facts(self):
        constants = audit.parse_policy_constants()
        records, _functions = audit.parse_approval_xml()
        policies, steps, _replaced = audit.build_policy_facts(
            constants,
            records,
            runtime=None,
        )
        expected = {
            policy["code"]: {
                "mode": policy["effective_mode"],
                "required": policy["effective_approval_required"],
                "steps": [
                    step["scope_key"]
                    for step in sorted(
                        (
                            row
                            for row in steps
                            if row["policy_code"] == policy["code"]
                        ),
                        key=lambda row: row["sequence"],
                    )
                ],
            }
            for policy in policies
        }
        guard_path = audit.ROOT / "scripts/verify/user_role_approval_matrix_guard.py"
        tree = ast.parse(guard_path.read_text(encoding="utf-8"))
        assignment = next(
            node
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id == "EXPECTED_POLICY_STEPS"
                for target in node.targets
            )
        )
        actual = ast.literal_eval(assignment.value)
        self.assertEqual(actual, expected)

    def test_role_matrix_exposes_purchase_manager_and_duplicate_group(self):
        constants = audit.parse_policy_constants()
        rows, scopes = audit.build_role_scope_matrix(constants, runtime=None)
        self.assertEqual(len(rows), 17)
        self.assertEqual(scopes["purchase_manager"], ["purchase_manager"])
        self.assertEqual(scopes["business_admin"], [])
        by_scope = {row["scope_key"]: row for row in rows}
        self.assertEqual(by_scope["contract_user"]["duplicate_group"], "true")
        self.assertEqual(by_scope["operation_user"]["shared_group_with"], "contract_user")
        self.assertEqual(by_scope["business_admin"]["scope_label"], "配置审批执行人")
        self.assertEqual(
            by_scope["business_admin"]["policy_selection_label"],
            "配置审批执行人",
        )
        self.assertEqual(by_scope["business_admin"]["label_mismatch"], "false")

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
        self.assertEqual(by_model["sc.site.variation"]["tier_enabled"], "true")
        self.assertEqual(by_model["sc.contract.change"]["tier_enabled"], "true")
        self.assertNotIn(
            "业务单据直接审批（未接入统一规则）",
            {row["semantics"] for row in rows},
        )
        unified = [row for row in rows if row["tier_enabled"] == "true"]
        self.assertEqual(len(unified), 52)
        self.assertTrue(
            all(
                row["lifecycle_verification_status"] == "STATIC_ONLY"
                for row in unified
            )
        )
        expected_lifecycle = {
            "construction.contract": {
                "submit_state": "draft",
                "approved_state": "confirmed",
                "execution_state": "closed,running",
                "terminal_state": "closed",
                "no_policy_state": "confirmed",
            },
            "payment.request": {
                "submit_state": "submit",
                "approved_state": "approved",
                "rejected_state": "rejected",
                "execution_state": "done",
                "no_policy_state": "approved",
            },
            "project.material.plan": {
                "submit_state": "submit",
                "approved_state": "approved",
                "rejected_state": "draft",
                "no_policy_state": "approved",
            },
            "project.task": {
                "submit_state": "draft",
                "approved_state": "ready",
                "rejected_state": "draft",
                "execution_state": "done,in_progress",
            },
            "sc.settlement.order": {
                "submit_state": "submit",
                "approved_state": "approve",
                "rejected_state": "draft",
                "execution_state": "done",
            },
            "sc.material.settlement": {
                "submit_state": "submitted",
                "approved_state": "approved",
                "execution_state": "confirmed",
            },
        }
        for model, expected in expected_lifecycle.items():
            for field_name, expected_value in expected.items():
                self.assertEqual(
                    by_model[model][field_name],
                    expected_value,
                    (model, field_name),
                )
        self.assertNotIn("closed", by_model["construction.contract"]["approved_state"])
        self.assertNotIn("done", by_model["payment.request"]["approved_state"])

    def test_cost_accounting_professional_controls_are_covered(self):
        constants = audit.parse_policy_constants()
        records, _functions = audit.parse_approval_xml()
        policies, _steps, _replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        rows = audit.build_business_inventory(
            constants, audit.parse_model_facts(), policies
        )
        by_model = {row["model"]: row for row in rows}
        expected = {
            "project.cost.plan": (
                "成本管理",
                "adjusting,archived,published,validated",
                "action_publish,action_start_adjustment,action_validate",
            ),
            "project.cost.period": (
                "成本管理",
                "locked=false,locked=true",
                "action_lock_period,action_unlock_period",
            ),
            "project.budget": (
                "成本管理",
                "is_active=false,is_active=true",
                "action_archive_version,action_copy_version,action_set_active",
            ),
            "account.move": (
                "会计账务",
                "posted (native account.move.action_post delegation)",
                "action_post,button_draft",
            ),
        }
        for model, (domain, state, methods) in expected.items():
            self.assertIn(model, by_model)
            self.assertEqual(by_model[model]["business_domain"], domain)
            self.assertEqual(by_model[model]["tier_enabled"], "false")
            self.assertEqual(by_model[model]["execution_state"], state)
            self.assertEqual(by_model[model]["execution_method"], methods)
            self.assertEqual(
                by_model[model]["lifecycle_verification_status"],
                "STATIC_ONLY",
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
            policies,
            steps,
            replaced,
            role_scopes,
            business,
            runtime=None,
            constants=constants,
            functions=functions,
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
        by_id = {row["gap_id"]: row for row in gaps}
        self.assertEqual(by_id["G-006"]["status"], "GAP")
        self.assertEqual(by_id["G-011"]["status"], "GAP")
        self.assertEqual(by_id["G-012"]["status"], "CLOSED")

    def test_purchase_manager_gap_requires_installed_and_materialized_role_facts(
        self,
    ):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "environment_company_id": 7,
            "installed_role_catalog": [
                {
                    "role_code": "purchase_manager",
                    "enterprise_role": True,
                    "capability_group_xmlids": [
                        audit.PURCHASE_APPROVAL_GROUP_XMLID,
                    ],
                    "business_capabilities": ["purchase.approve"],
                },
            ],
            "installed_business_roles": [
                {
                    "code": "purchase_manager",
                    "source_kind": "product_default",
                    "state": "enabled",
                    "company_id": 7,
                    "current_version_id": 42,
                    "capability_group_xmlids": [
                        audit.PURCHASE_APPROVAL_GROUP_XMLID,
                    ],
                    "business_capabilities": ["purchase.approve"],
                },
            ],
        }

        def purchase_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {
                row["gap_id"]: row
                for row in gaps
            }["G-001"]

        self.assertEqual(purchase_gap(base_runtime)["status"], "CLOSED")
        missing_materialized = deepcopy(base_runtime)
        missing_materialized["installed_business_roles"] = []
        self.assertEqual(
            purchase_gap(missing_materialized)["status"],
            "GAP",
        )
        disabled = deepcopy(base_runtime)
        disabled["installed_business_roles"][0]["state"] = "disabled"
        self.assertEqual(purchase_gap(disabled)["status"], "GAP")
        wrong_company = deepcopy(base_runtime)
        wrong_company["installed_business_roles"][0]["company_id"] = 8
        self.assertEqual(purchase_gap(wrong_company)["status"], "GAP")
        unverified = deepcopy(base_runtime)
        unverified["verification_status"] = "NOT_VERIFIED"
        self.assertEqual(purchase_gap(unverified)["status"], "GAP")

    def test_reviewer_guard_gap_requires_complete_runtime_rollback_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "reviewer_guard": {
                "empty_group_rejected": True,
                "empty_group_error": "审批步骤没有启用状态的审批人，无法提交。",
                "empty_group_review_count": 0,
                "active_reviewer_accepted": True,
                "active_reviewer_count": 1,
                "active_reviewer_active_count": 1,
                "rollback_verified": True,
            },
        }

        def guard_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-004"]

        self.assertEqual(guard_gap(base_runtime)["status"], "CLOSED")
        self.assertEqual(
            audit.build_runtime_behavior(base_runtime)[3]["verification_status"],
            "VERIFIED",
        )
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("reviewer_guard")
        self.assertEqual(guard_gap(missing_probe)["status"], "GAP")
        created_review = deepcopy(base_runtime)
        created_review["reviewer_guard"]["empty_group_review_count"] = 1
        self.assertEqual(guard_gap(created_review)["status"], "GAP")
        inactive_reviewer = deepcopy(base_runtime)
        inactive_reviewer["reviewer_guard"]["active_reviewer_active_count"] = 0
        self.assertEqual(guard_gap(inactive_reviewer)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["reviewer_guard"]["rollback_verified"] = False
        self.assertEqual(guard_gap(unrolled_back)["status"], "GAP")
        unremoved_runtime = deepcopy(base_runtime)
        unremoved_runtime["cleanup"] = "failed"
        self.assertEqual(guard_gap(unremoved_runtime)["status"], "GAP")

    def test_in_flight_definition_gap_requires_revision_runtime_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_probe = {
            "revision_created": True,
            "old_definition_deactivated": True,
            "new_definition_active": True,
            "old_semantics_preserved": True,
            "step_points_to_revision": True,
            "pending_review_definition_preserved": True,
            "pending_review_group_preserved": True,
            "pending_reviewer_preserved": True,
            "new_reviewer_group_changed": True,
            "new_submission_uses_revision": True,
            "rollback_verified": True,
        }
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "in_flight_definition": base_probe,
        }

        def snapshot_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-005"]

        self.assertEqual(snapshot_gap(base_runtime)["status"], "CLOSED")
        self.assertEqual(
            audit.build_runtime_behavior(base_runtime)[10][
                "verification_status"
            ],
            "VERIFIED",
        )
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("in_flight_definition")
        self.assertEqual(snapshot_gap(missing_probe)["status"], "GAP")
        reused_definition = deepcopy(base_runtime)
        reused_definition["in_flight_definition"]["revision_created"] = False
        self.assertEqual(snapshot_gap(reused_definition)["status"], "GAP")
        mutated_old = deepcopy(base_runtime)
        mutated_old["in_flight_definition"]["old_semantics_preserved"] = False
        self.assertEqual(snapshot_gap(mutated_old)["status"], "GAP")
        old_selected_for_new = deepcopy(base_runtime)
        old_selected_for_new["in_flight_definition"][
            "new_submission_uses_revision"
        ] = False
        self.assertEqual(snapshot_gap(old_selected_for_new)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["in_flight_definition"]["rollback_verified"] = False
        self.assertEqual(snapshot_gap(unrolled_back)["status"], "GAP")

    def test_company_scoped_reviewers_require_bidirectional_runtime_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_probe = {
            "company_a_has_admin": True,
            "company_a_excludes_other_company": True,
            "company_b_has_other_company_user": True,
            "company_b_excludes_company_a_user": True,
            "rollback_verified": True,
        }
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "company_scoped_reviewers": base_probe,
        }

        def company_scope_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-010"]

        self.assertEqual(company_scope_gap(base_runtime)["status"], "CLOSED")
        self.assertEqual(
            audit.build_runtime_behavior(base_runtime)[9][
                "verification_status"
            ],
            "VERIFIED",
        )
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("company_scoped_reviewers")
        self.assertEqual(company_scope_gap(missing_probe)["status"], "STATIC_ONLY")
        cross_company_leak = deepcopy(base_runtime)
        cross_company_leak["company_scoped_reviewers"][
            "company_a_excludes_other_company"
        ] = False
        self.assertEqual(
            company_scope_gap(cross_company_leak)["status"],
            "STATIC_ONLY",
        )
        reverse_leak = deepcopy(base_runtime)
        reverse_leak["company_scoped_reviewers"][
            "company_b_excludes_company_a_user"
        ] = False
        self.assertEqual(company_scope_gap(reverse_leak)["status"], "STATIC_ONLY")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["company_scoped_reviewers"]["rollback_verified"] = False
        self.assertEqual(company_scope_gap(unrolled_back)["status"], "STATIC_ONLY")

    def test_self_approval_gap_requires_assignment_and_action_runtime_evidence(
        self,
    ):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_probe = {
            "self_only_rejected": True,
            "self_only_review_count": 0,
            "review_created": True,
            "requester_excluded": True,
            "independent_reviewer_assigned": True,
            "independent_can_review": True,
            "approve_blocked": True,
            "reject_blocked": True,
            "rollback_verified": True,
        }
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "self_approval": base_probe,
        }

        def self_approval_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-009"]

        self.assertEqual(self_approval_gap(base_runtime)["status"], "CLOSED")
        self.assertEqual(
            audit.build_runtime_behavior(base_runtime)[6][
                "verification_status"
            ],
            "VERIFIED",
        )
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("self_approval")
        self.assertEqual(self_approval_gap(missing_probe)["status"], "GAP")
        persisted = deepcopy(base_runtime)
        persisted["self_approval"]["self_only_review_count"] = 1
        self.assertEqual(self_approval_gap(persisted)["status"], "GAP")
        assigned = deepcopy(base_runtime)
        assigned["self_approval"]["requester_excluded"] = False
        self.assertEqual(self_approval_gap(assigned)["status"], "GAP")
        executable = deepcopy(base_runtime)
        executable["self_approval"]["approve_blocked"] = False
        self.assertEqual(self_approval_gap(executable)["status"], "GAP")
        reversed_action = deepcopy(base_runtime)
        reversed_action["self_approval"]["reject_blocked"] = False
        self.assertEqual(self_approval_gap(reversed_action)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["self_approval"]["rollback_verified"] = False
        self.assertEqual(self_approval_gap(unrolled_back)["status"], "GAP")

    def test_project_owner_gap_requires_current_owner_runtime_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_probe = {
            "owner_assigned": True,
            "peer_manager_excluded": True,
            "unowned_rejected": True,
            "unqualified_owner_rejected": True,
            "rollback_verified": True,
        }
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "project_owner_approval": base_probe,
        }

        def project_owner_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-003"]

        self.assertEqual(project_owner_gap(base_runtime)["status"], "CLOSED")
        behavior = audit.build_runtime_behavior(base_runtime)
        self.assertEqual(behavior[7]["verification_status"], "VERIFIED")
        self.assertEqual(behavior[8]["verification_status"], "VERIFIED")
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("project_owner_approval")
        self.assertEqual(project_owner_gap(missing_probe)["status"], "GAP")
        wrong_owner = deepcopy(base_runtime)
        wrong_owner["project_owner_approval"]["owner_assigned"] = False
        self.assertEqual(project_owner_gap(wrong_owner)["status"], "GAP")
        peer_included = deepcopy(base_runtime)
        peer_included["project_owner_approval"]["peer_manager_excluded"] = False
        self.assertEqual(project_owner_gap(peer_included)["status"], "GAP")
        unowned_allowed = deepcopy(base_runtime)
        unowned_allowed["project_owner_approval"]["unowned_rejected"] = False
        self.assertEqual(project_owner_gap(unowned_allowed)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["project_owner_approval"]["rollback_verified"] = False
        self.assertEqual(project_owner_gap(unrolled_back)["status"], "GAP")

    def test_same_group_consecutive_gap_requires_coalescing_runtime_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "consecutive_same_group": {
                "steps_share_definition": True,
                "single_review_created": True,
                "different_group_splits": True,
                "rollback_verified": True,
            },
        }

        def same_group_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-002"]

        self.assertEqual(same_group_gap(base_runtime)["status"], "CLOSED")
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("consecutive_same_group")
        self.assertEqual(same_group_gap(missing_probe)["status"], "GAP")
        duplicate_review = deepcopy(base_runtime)
        duplicate_review["consecutive_same_group"][
            "single_review_created"
        ] = False
        self.assertEqual(same_group_gap(duplicate_review)["status"], "GAP")
        no_split = deepcopy(base_runtime)
        no_split["consecutive_same_group"]["different_group_splits"] = False
        self.assertEqual(same_group_gap(no_split)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["consecutive_same_group"]["rollback_verified"] = False
        self.assertEqual(same_group_gap(unrolled_back)["status"], "GAP")

    def test_consecutive_reviewer_gap_requires_adjacent_dedupe_evidence(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "consecutive_reviewer_dedupe": {
                "two_reviews_created": True,
                "first_step_reviewers": True,
                "second_step_reviewers": True,
                "no_adjacent_overlap": True,
                "exhausted_rejected": True,
                "rollback_verified": True,
            },
        }

        def dedupe_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-008"]

        self.assertEqual(dedupe_gap(base_runtime)["status"], "CLOSED")
        self.assertEqual(
            audit.build_runtime_behavior(base_runtime)[5][
                "verification_status"
            ],
            "VERIFIED",
        )
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("consecutive_reviewer_dedupe")
        self.assertEqual(dedupe_gap(missing_probe)["status"], "GAP")
        overlap = deepcopy(base_runtime)
        overlap["consecutive_reviewer_dedupe"]["no_adjacent_overlap"] = False
        self.assertEqual(dedupe_gap(overlap)["status"], "GAP")
        exhausted_allowed = deepcopy(base_runtime)
        exhausted_allowed["consecutive_reviewer_dedupe"][
            "exhausted_rejected"
        ] = False
        self.assertEqual(dedupe_gap(exhausted_allowed)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["consecutive_reviewer_dedupe"]["rollback_verified"] = False
        self.assertEqual(dedupe_gap(unrolled_back)["status"], "GAP")

    def test_unified_variation_gap_requires_both_runtime_chains(self):
        constants = audit.parse_policy_constants()
        records, functions = audit.parse_approval_xml()
        policies, steps, replaced = audit.build_policy_facts(
            constants, records, runtime=None
        )
        business = audit.build_business_inventory(
            constants,
            audit.parse_model_facts(),
            policies,
        )
        _roles, role_scopes = audit.build_role_scope_matrix(
            constants,
            runtime=None,
        )
        base_runtime = {
            "verification_status": "VERIFIED",
            "cleanup": "removed",
            "unified_variation_approval": {
                "site_variation_submitted": True,
                "site_variation_review": True,
                "site_variation_confirmed": True,
                "contract_change_submitted": True,
                "contract_change_review": True,
                "contract_change_effective": True,
                "rollback_verified": True,
            },
        }

        def coverage_gap(runtime):
            gaps = audit.build_gap_register(
                policies,
                steps,
                replaced,
                role_scopes,
                business,
                runtime,
                constants=constants,
                functions=functions,
            )
            return {row["gap_id"]: row for row in gaps}["G-007"]

        self.assertEqual(coverage_gap(base_runtime)["status"], "CLOSED")
        missing_probe = deepcopy(base_runtime)
        missing_probe.pop("unified_variation_approval")
        self.assertEqual(coverage_gap(missing_probe)["status"], "GAP")
        site_missing_review = deepcopy(base_runtime)
        site_missing_review["unified_variation_approval"][
            "site_variation_review"
        ] = False
        self.assertEqual(coverage_gap(site_missing_review)["status"], "GAP")
        contract_not_effective = deepcopy(base_runtime)
        contract_not_effective["unified_variation_approval"][
            "contract_change_effective"
        ] = False
        self.assertEqual(coverage_gap(contract_not_effective)["status"], "GAP")
        unrolled_back = deepcopy(base_runtime)
        unrolled_back["unified_variation_approval"]["rollback_verified"] = False
        self.assertEqual(coverage_gap(unrolled_back)["status"], "GAP")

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
                self.assertEqual(matrix["summary"]["business_models"], 72)
                self.assertEqual(
                    matrix["summary"]["unified_lifecycle_models"], 52
                )
                self.assertEqual(
                    matrix["summary"]["unified_lifecycle_not_verified"], 0
                )
                self.assertEqual(matrix["summary"]["seed_policies"], 15)
                self.assertEqual(
                    matrix["summary"]["seed_policies_requiring_approval"], 0
                )
                self.assertEqual(
                    matrix["summary"]["seed_policies_with_one_suggested_step"],
                    15,
                )
                self.assertEqual(
                    matrix["summary"]["effective_approval_steps"], 15
                )
                self.assertEqual(
                    matrix["summary"]["python_template_policies"], 0
                )
                self.assertEqual(
                    matrix["summary"]["replaced_xml_step_xmlids"], 0
                )
                self.assertEqual(matrix["summary"]["gaps_closed"], 1)
                self.assertEqual(matrix["summary"]["gaps_open"], 11)
                self.assertIn(
                    "生命周期状态口径", first["approval_authority_audit.md"]
                )
                self.assertIn(
                    "成本、预算、期间及会计过账",
                    first["approval_authority_audit.md"],
                )
                business_header = first[
                    "approval_business_inventory.csv"
                ].splitlines()[0]
                for field_name in (
                    "submit_state",
                    "review_state",
                    "approved_state",
                    "rejected_state",
                    "execution_state",
                    "terminal_state",
                    "no_policy_state",
                    "lifecycle_verification_status",
                ):
                    self.assertIn(field_name, business_header)
            finally:
                audit.OUTPUT_DIR = old_output
                audit.RUNTIME_EVIDENCE = old_runtime

    def test_model_scan_order_is_independent_of_filesystem_iteration(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            module = root / "addons" / "order_probe"
            models = module / "models"
            models.mkdir(parents=True)
            (module / "__manifest__.py").write_text(
                "{'name': 'order_probe'}\n",
                encoding="utf-8",
            )
            (models / "a_extension.py").write_text(
                "from odoo import models\n"
                "class ProbeExtension(models.Model):\n"
                "    _inherit = 'order.probe'\n"
                "    _description = '扩展类描述'\n"
                "    def extension_method(self):\n"
                "        return True\n",
                encoding="utf-8",
            )
            (models / "z_model.py").write_text(
                "from odoo import models\n"
                "class Probe(models.Model):\n"
                "    _name = 'order.probe'\n"
                "    _description = '原始业务名称'\n"
                "    def primary_method(self):\n"
                "        return True\n",
                encoding="utf-8",
            )

            original_rglob = Path.rglob

            def rglob_in(reverse):
                def _walk(path, pattern):
                    return iter(sorted(
                        original_rglob(path, pattern),
                        reverse=reverse,
                    ))
                return _walk

            old_root = audit.ROOT
            audit.ROOT = root
            try:
                audit.parse_model_facts.cache_clear()
                with patch.object(Path, "rglob", rglob_in(False)):
                    forward = audit.parse_model_facts()
                audit.parse_model_facts.cache_clear()
                with patch.object(Path, "rglob", rglob_in(True)):
                    reverse = audit.parse_model_facts()
            finally:
                audit.parse_model_facts.cache_clear()
                audit.ROOT = old_root

            forward_methods = [
                method.name
                for method_list in forward["order.probe"].methods.values()
                for method in method_list
            ]
            reverse_methods = [
                method.name
                for method_list in reverse["order.probe"].methods.values()
                for method in method_list
            ]
            self.assertEqual(
                forward_methods,
                ["extension_method", "primary_method"],
            )
            self.assertEqual(reverse_methods, forward_methods)
            self.assertEqual(forward["order.probe"].description, "原始业务名称")
            self.assertEqual(reverse["order.probe"].description, "原始业务名称")

    def test_runtime_capture_program_compiles(self):
        program = audit._runtime_capture_program(
            source_policy_xmlids=["smart_construction_core.approval_policy_test"],
            source_step_xmlids=["smart_construction_core.approval_step_test"],
            policy_target_models=["payment.request"],
        )
        compile(program, "<approval-runtime-capture>", "exec")
        for field_name in (
            "tier_definition_id",
            "company_id",
            "approve_sequence",
            "definition_domain",
            "server_action_xmlid",
            "rejected_server_action_xmlid",
            "initial_approval_instance_count",
        ):
            self.assertIn(field_name, program)

    @staticmethod
    def _tier_runtime() -> dict:
        return {
            "environment_company_id": 1,
            "policies": [
                {
                    "code": "demo",
                    "name": "演示规则",
                    "target_model": "payment.request",
                    "company_id": 0,
                    "active": True,
                    "approval_required": True,
                    "mode": "linear",
                    "steps": [
                        {
                            "id": 11,
                            "name": "财务审核",
                            "sequence": 10,
                            "active": True,
                            "approve_group_xmlid": "smart_construction_core.group_finance",
                            "tier_definition_id": 101,
                            "amount_min": 100,
                            "amount_max": 500,
                        }
                    ],
                }
            ],
            "tier_definitions": [
                {
                    "id": 101,
                    "name": "演示规则 - 财务审核",
                    "model": "payment.request",
                    "company_id": 1,
                    "reviewer_group_xmlid": "smart_construction_core.group_finance",
                    "active": True,
                    "sequence": -1,
                    "approve_sequence": True,
                    "review_type": "group",
                    "definition_type": "domain",
                    "definition_domain": "[('amount', '>=', 100.0), ('amount', '<=', 500.0)]",
                    "server_action_xmlid": "smart_construction_core.demo_approved",
                    "rejected_server_action_xmlid": "smart_construction_core.demo_rejected",
                },
                {
                    "id": 202,
                    "name": "演示规则 - 旧步骤",
                    "model": "payment.request",
                    "company_id": 1,
                    "reviewer_group_xmlid": "smart_construction_core.group_finance",
                    "active": False,
                },
            ],
        }

    def test_tier_analysis_detects_deactivated_orphan(self):
        policies = [
            {
                "code": "demo",
                "name": "演示规则",
                "effective_approval_required": True,
                "effective_mode": "linear",
            }
        ]
        steps = [{"policy_code": "demo"}]
        constants = {"AMOUNT_CONDITION_FIELDS": {"payment.request": "amount"}}
        mapping = {
            "payment.request": [
                "smart_construction_core.demo_approved",
                "smart_construction_core.demo_rejected",
            ]
        }
        result = audit.analyze_tier_definitions(
            policies,
            steps,
            self._tier_runtime(),
            constants,
            mapping,
        )
        self.assertEqual(result["expected_count"], 1)
        self.assertEqual(result["matched_count"], 1)
        self.assertEqual(result["field_mismatch_count"], 0)
        self.assertEqual(len(result["inactive_orphans"]), 1)
        self.assertEqual(result["runtime_active_count"], 1)
        self.assertEqual(result["verification_status"], "VERIFIED")
        self.assertEqual(result["orphan_status"], "GAP")

    def test_tier_analysis_detects_every_compared_field_and_link_defect(self):
        constants = {"AMOUNT_CONDITION_FIELDS": {"payment.request": "amount"}}
        mapping = {
            "payment.request": [
                "smart_construction_core.demo_approved",
                "smart_construction_core.demo_rejected",
            ]
        }
        mutations = {
            "name": "错误名称",
            "model": "construction.contract",
            "company_id": 99,
            "active": False,
            "sequence": 0,
            "approve_sequence": False,
            "review_type": "user",
            "reviewer_group_xmlid": "wrong.group",
            "definition_type": "expression",
            "definition_domain": "[]",
            "server_action_xmlid": "wrong.approved",
            "rejected_server_action_xmlid": "wrong.rejected",
        }
        for field_name, wrong_value in mutations.items():
            with self.subTest(field=field_name):
                runtime = deepcopy(self._tier_runtime())
                runtime["tier_definitions"][0][field_name] = wrong_value
                result = audit.analyze_tier_definitions(
                    [], [], runtime, constants, mapping
                )
                mismatch_fields = {
                    row["field"] for row in result["mismatches"]
                }
                self.assertIn(field_name, mismatch_fields)
                self.assertEqual(result["verification_status"], "GAP")

        missing_link = deepcopy(self._tier_runtime())
        missing_link["policies"][0]["steps"][0]["tier_definition_id"] = 0
        missing_result = audit.analyze_tier_definitions(
            [], [], missing_link, constants, mapping
        )
        self.assertEqual(len(missing_result["missing_step_links"]), 1)
        self.assertEqual(missing_result["verification_status"], "GAP")

        duplicate_link = deepcopy(self._tier_runtime())
        second_step = dict(duplicate_link["policies"][0]["steps"][0])
        second_step.update({"id": 12, "name": "第二审核", "sequence": 20})
        duplicate_link["policies"][0]["steps"].append(second_step)
        duplicate_result = audit.analyze_tier_definitions(
            [], [], duplicate_link, constants, mapping
        )
        self.assertEqual(len(duplicate_result["duplicate_step_links"]), 1)
        self.assertEqual(duplicate_result["verification_status"], "GAP")

        active_orphan = deepcopy(self._tier_runtime())
        active_orphan["tier_definitions"].append(
            {
                "id": 303,
                "name": "意外启用",
                "model": "payment.request",
                "active": True,
            }
        )
        orphan_result = audit.analyze_tier_definitions(
            [], [], active_orphan, constants, mapping
        )
        self.assertEqual(len(orphan_result["unexpected_active_definitions"]), 1)
        self.assertEqual(orphan_result["verification_status"], "GAP")

    def test_runtime_readback_rejects_stale_database_identity(self):
        with self.assertRaisesRegex(
            audit.AuditError, "database identity mismatch"
        ):
            audit.validate_runtime_readback_database(
                {"database": "sc_init_std_old"},
                "sc_init_std_new",
            )
        identity = audit.validate_runtime_readback_database(
            {"database": "sc_init_std_same"},
            "sc_init_std_same",
        )
        self.assertEqual(identity["matched"], True)

    def test_tier_server_action_mapping_is_complete(self):
        facts = audit.parse_approval_server_actions()
        self.assertEqual(len(facts["mapping"]), 51)
        self.assertEqual(len(facts["actions"]), 102)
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
