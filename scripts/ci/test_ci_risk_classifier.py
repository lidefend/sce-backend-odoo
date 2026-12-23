#!/usr/bin/env python3
from __future__ import annotations

import json
import unittest
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

try:
    from scripts.ci import ci_risk_classifier
    from scripts.ci import candidate_publication_boundary
except ImportError:  # Direct script execution adds scripts/ci to sys.path.
    import ci_risk_classifier
    import candidate_publication_boundary


native_view_label_scope = ci_risk_classifier.native_view_label_scope
classify = ci_risk_classifier.classify



class NativeReuseReviewTests(unittest.TestCase):
    path = "addons/industry/models/users.py"
    review = ci_risk_classifier.native_reuse_review

    def test_only_semantic_risks_are_reported(self):
        before = """
class Users(models.Model):
    _inherit = "res.users"

    def write(self, vals):
        self.sudo().check()
        return super().write(vals)
"""
        normal = before.replace("self.sudo().check()", """# existing internal check
        self.sudo( ).check( )""").replace(
            "def write(self, vals):", 'def write(self, vals):\n        """Clarified docstring."""'
        ) + """
    business_note = fields.Char()

    def _display_business_note(self):
        return self.business_note

    def default_get(self, fields_list):
        return super().default_get(fields_list)
"""
        self.assertEqual(list(self.review.candidates_for_path(self.path, before, normal)), [])
        changed = before.replace(
            "return super().write(vals)", """
        teams = self.env["project.team"]
        teams.sudo().write(vals)
        return super().write(vals)"""
        ) + """
    login_copy = fields.Char(related="login")
    computed_login = fields.Char(compute="_compute_login_copy")

    def _compute_login_copy(self):
        for user in self:
            user.computed_login = (user.login or "").strip()
"""
        entries = list(self.review.candidates_for_path(self.path, before, changed))
        self.assertCountEqual(
            [(entry["member"], entry["signal"]) for entry in entries],
            [
                ("write", "lifecycle_override"), ("write", "cross_model_write"),
                ("write", "privileged_execution"), ("login_copy", "field_alias"),
                ("computed_login", "field_alias"),
            ],
        )

    def test_real_pr_1329_replay_detects_lifecycle_changes_without_legacy_alias(self):
        head = "496d155f760f3c29f77e8d2d1d79399a49fdfe33"
        base = "7b92bb64282547bd9d61e24fb0e80f47ec9ec310"
        root = ci_risk_classifier.ROOT
        path = "addons/smart_construction_core/models/support/runtime_user_management.py"
        report = self.review.assess(root, base, head, "fix/historical-1329", [path])
        self.assertEqual(report["status"], "missing_evidence")
        overrides = {
            entry["member"] for entry in report["candidates"]
            if entry["signal"] == "lifecycle_override"
        }
        self.assertEqual(overrides, {"create", "write", "load"})
        self.assertFalse(any(
            entry["member"] == "sc_runtime_source_login" for entry in report["candidates"]
        ))

    def test_real_invitation_changes_invalidate_existing_evidence(self):
        root = ci_risk_classifier.ROOT
        path = "addons/smart_construction_core/models/support/runtime_user_management.py"
        base = "7b92bb64282547bd9d61e24fb0e80f47ec9ec310"
        head = "496d155f760f3c29f77e8d2d1d79399a49fdfe33"
        branch = "fix/historical-1329"
        record = ".agent/runs/USERS/run.json"
        original = self.review._blob(root, head, path)
        blobs = {
            ("base", path): self.review._blob(root, base, path),
            ("head", path): original,
            ("head", ".agent/active-runs.json"): json.dumps({"branches": {branch: record}}),
        }
        evidence = {
            "decision": "Minimal extension", "upstream": "Odoo auth_signup",
            "gap": "Native import skips invitations", "extension": "Queue invitations",
            "verification": "Product fact closure",
        }
        with patch.object(self.review, "_git", return_value="base"), patch.object(
            self.review, "_blob", side_effect=lambda _root, rev, file: blobs.get((rev, file), "")
        ):
            def review():
                return self.review.assess(root, "base", "head", branch, [path])

            initial = review()
            evidence["candidate_digest"] = initial["candidate_digest"]
            blobs[("head", record)] = json.dumps({"branch": branch, "native_reuse": evidence})
            self.assertEqual(review()["status"], "ready_for_review")
            for old, new in (
                ("timedelta(days=1)", "timedelta(days=7)"),
                ("force_send=False", "force_send=True"),
                ('self.sudo().filtered("active")', "self.sudo()"),
            ):
                with self.subTest(change=new):
                    self.assertIn(old, original)
                    blobs[("head", path)] = original.replace(old, new)
                    changed = review()
                    self.assertEqual(changed["status"], "missing_evidence")
                    self.assertNotEqual(changed["candidate_digest"], initial["candidate_digest"])
            marker = "    def _sc_queue_import_invitations(self):"
            self.assertIn(marker, original)
            blobs[("head", path)] = original.replace(
                marker, marker + '\n        """Document the native invitation flow."""\n        # Queue invitations.'
            )
            self.assertEqual(review()["status"], "ready_for_review")

    def test_changed_existing_risk_and_field_compute_are_reviewed(self):
        before = """
class Users(models.Model):
    _inherit = "res.users"
    alias = fields.Char(compute="_compute_alias", store=False)

    def _compute_alias(self):
        for user in self:
            user.alias = user.login

    def _existing_risk(self):
        self.sudo().check()
        return False
"""
        for old, new, member, signal in (
            ("store=False", "store=True", "alias", "field_alias"),
            ("user.alias = user.login", "user.alias = user.login.upper()", "alias", "field_alias"),
            ("return False", "return True", "_existing_risk", "privileged_execution"),
        ):
            with self.subTest(member=member, change=new):
                candidates = list(self.review.candidates_for_path(
                    self.path, before, before.replace(old, new),
                ))
                self.assertEqual([(row["member"], row["signal"]) for row in candidates], [(member, signal)])

    def test_model_binding_order_env_aliases_and_uncertain_calls(self):
        source = """
class Users(models.Model):
    _inherit = "res.users"

    def _writes_before_rebinding(self, vals):
        records = self.env["res.partner"]
        records.write(vals)
        records = self

    def _through_env_alias(self, vals):
        env = self.env
        records = env["res.partner"]
        records.write(vals)

    def _native_write_after_rebinding(self, vals):
        records = self.env["res.partner"]
        records = self
        records.write(vals)

    def _chooses_superuser(self):
        self.with_user(user=SUPERUSER_ID).check()

    def _chooses_known_user(self):
        self.with_user(user=27).check()

    def _chooses_unknown_user(self, operator):
        self.with_user(user=operator).check()

    def _chooses_model_at_runtime(self, model_name, vals):
        env = self.env
        env[model_name].write(vals)

    def _writes_related_recordset(self, vals):
        self.partner_id.write(vals)

    def _chooses_model_in_branch(self, use_partner, vals):
        records = self
        if use_partner:
            records = self.env["res.partner"]
        records.write(vals)
"""
        candidates = list(self.review.candidates_for_path(self.path, "", source))
        self.assertCountEqual(
            [(row["member"], row["signal"]) for row in candidates],
            [
                ("_writes_before_rebinding", "cross_model_write"),
                ("_through_env_alias", "cross_model_write"),
                ("_chooses_superuser", "privileged_execution"),
                ("_chooses_unknown_user", "unresolved_privilege"),
                ("_chooses_model_at_runtime", "unresolved_model_write"),
                ("_chooses_model_in_branch", "unresolved_model_write"),
                ("_writes_related_recordset", "unresolved_model_write"),
            ],
        )

    def test_record_parameter_environment_and_alias(self):
        original = """
class ApprovalPolicy(models.Model):
    _inherit = "sc.approval.policy"

    def _start_submission_review(self, record, model_name, vals):
        return record
"""
        for setup, expression, expected in (
            ("", 'record.env["res.partner"].create(vals)', ["cross_model_write"]),
            ("env = record.env", 'env["res.partner"].create(vals)', ["cross_model_write"]),
            ("", "record.env[model_name].create(vals)", ["unresolved_model_write"]),
            ("env = record.env", "env[model_name].create(vals)", ["unresolved_model_write"]),
            ("env = record.env", 'env["sc.approval.policy"].create(vals)', []),
            ("", "record.create(vals)", []),
        ):
            with self.subTest(expression=expression):
                statements = [statement for statement in (setup, expression) if statement]
                updated = original.replace(
                    "        return record",
                    "\n".join(f"        {statement}" for statement in (*statements, "return record")),
                )
                candidates = self.review.candidates_for_path(self.path, original, updated)
                self.assertEqual([candidate["signal"] for candidate in candidates], expected)

    def test_requires_matching_task_evidence_for_the_exact_candidate_digest(self):
        class_source = """class Users(models.Model):
    _inherit = "res.users"
    def create(self, vals):
        return super().create(self._prepare_values(vals))
"""
        branch = "fix/users"
        record = ".agent/runs/USERS/run.json"
        blobs = {
            ("ancestor", self.path): "",
            ("head", self.path): class_source,
            ("head", ".agent/active-runs.json"): json.dumps({"branches": {branch: record}}),
        }
        with patch.object(self.review, "_git", return_value="ancestor"), patch.object(
            self.review, "_blob", side_effect=lambda _root, rev, path: blobs.get((rev, path), "")
        ):
            def review():
                return self.review.assess(Path("."), "base", "head", branch, [self.path])

            report = review()
            self.assertEqual(report["status"], "missing_evidence")
            blobs[("head", record)] = json.dumps({
                "branch": branch,
                "native_reuse": {
                    "candidate_digest": report["candidate_digest"],
                    "decision": "Minimal Odoo extension",
                    "upstream": "Odoo res.users.create",
                    "gap": "Industry-only values",
                    "extension": "Prepare industry values before delegating",
                    "verification": "Existing product fact closure",
                },
            })
            self.assertEqual(review()["status"], "ready_for_review")
            blobs[("head", self.path)] = class_source.replace("_prepare_values", "_other_values")
            self.assertEqual(review()["status"], "missing_evidence")


class CIRiskClassifierTests(unittest.TestCase):
    def lane(self, *paths: str, event: str = "pull_request", ref: str = "") -> str:
        return classify(paths, event_name=event, ref=ref).lane

    def test_candidate_publication_requires_a_release_branch(self):
        allowed = candidate_publication_boundary.assess_candidate_publication(
            event_name="pull_request",
            head_ref="release/v2.0.0-rc2",
            candidate_requested=True,
        )
        self.assertTrue(allowed["allowed"])
        for event_name, ref, head_ref in (
            ("pull_request", "", "feature/ordinary-product-iteration"),
            ("pull_request", "", "fix/ordinary-product-defect"),
            ("workflow_dispatch", "refs/heads/feature/ordinary-product-iteration", ""),
            ("schedule", "refs/heads/main", ""),
        ):
            with self.subTest(event=event_name, head_ref=head_ref, ref=ref):
                with self.assertRaisesRegex(
                    candidate_publication_boundary.CandidatePublicationBoundaryError,
                    "limited to release/\\* branches",
                ):
                    candidate_publication_boundary.assess_candidate_publication(
                        event_name=event_name,
                        ref=ref,
                        head_ref=head_ref,
                        candidate_requested=True,
                    )
        dispatched = candidate_publication_boundary.assess_candidate_publication(
            event_name="workflow_dispatch",
            ref="refs/heads/release/v2.0.0-rc2",
            candidate_requested=True,
        )
        self.assertTrue(dispatched["allowed"])

    def test_candidate_publication_block_is_fail_closed_in_classification(self):
        blocked = classify(
            ["docs/ops/runbook.md"],
            event_name="pull_request",
            head_ref="feature/ordinary-product-iteration",
            candidate_requested=True,
        )
        self.assertTrue(blocked.candidate_publication_blocked)
        self.assertEqual(blocked.outputs()["ownership_blocked"], "true")
        self.assertEqual(
            blocked.outputs()["candidate_publication_blocked"],
            "true",
        )
        allowed = classify(
            ["docs/ops/runbook.md"],
            event_name="pull_request",
            head_ref="release/v2.0.0-rc2",
            candidate_requested=True,
        )
        self.assertFalse(allowed.candidate_publication_blocked)
        self.assertEqual(allowed.outputs()["ownership_blocked"], "false")

    def test_git_diff_includes_deletions_and_both_rename_owners(self):
        with patch.object(ci_risk_classifier.subprocess, 'run', return_value=SimpleNamespace(
                stdout='addons/old/models/a.py\naddons/new/models/a.py\n')) as run:
            paths = ci_risk_classifier.changed_paths('base', 'head')
        command = run.call_args.args[0]
        self.assertIn('--no-renames', command)
        self.assertFalse(any(value.startswith('--diff-filter') for value in command))
        self.assertTrue(classify(paths, event_name='pull_request').orm_required)

    def test_python310_checks_select_only_affected_standalone_tools(self):
        for tool in ci_risk_classifier.PYTHON310_TOOLS:
            for path in (f"scripts/release/{tool}.py", f"scripts/release/test_{tool}.py"):
                self.assertEqual(classify([path], event_name="pull_request").python310_tools, (tool,))
        for path in ("addons/smart_core/handlers/ui_contract_v2.py",
                     "addons/smart_construction_core/views/core/payment_request_views.xml",
                     ".github/workflows/professional_quality_gate.yml"):
            self.assertEqual(classify([path], event_name="pull_request").python310_tools, ())
        self.assertEqual(classify([], event_name="schedule", ref="refs/heads/main").python310_tools,
                         ci_risk_classifier.PYTHON310_TOOLS)

    def test_documentation_is_fast(self) -> None:
        self.assertEqual(self.lane("docs/ops/runbook.md"), "FAST")

    def test_native_view_label_only_scope_keeps_installation_and_fact_lane(self) -> None:
        paths = (
            "addons/smart_construction_core/views/support/enterprise_initialization_views.xml",
            ".agent/active-runs.json",
            "docs/ops/iterations/example.md",
        )
        qualified = native_view_label_scope.LabelScope(
            True,
            (paths[0],),
            paths[1:],
            "native_view_string_labels_only",
        )
        with patch.object(
            native_view_label_scope,
            "qualify_change",
            return_value=qualified,
        ):
            result = classify(
                paths,
                event_name="pull_request",
                base="a" * 40,
                head="b" * 40,
            )
        self.assertEqual(result.lane, "FAST")
        self.assertEqual(
            result.reasons,
            ("native_view_string_labels_only",),
        )
        self.assertFalse(result.orm_required)
        self.assertEqual(result.professional_mode, "configuration")
        self.assertEqual(result.frontend_mode, "skip")

    def test_native_view_non_label_change_stays_out_of_fast_lane(self) -> None:
        paths = (
            "addons/smart_construction_core/views/support/enterprise_initialization_views.xml",
        )
        rejected = native_view_label_scope.LabelScope(
            False,
            paths,
            (),
            "non_label_change:" + paths[0],
        )
        with patch.object(
            native_view_label_scope,
            "qualify_change",
            return_value=rejected,
        ):
            result = classify(
                paths,
                event_name="pull_request",
                base="a" * 40,
                head="b" * 40,
            )
        self.assertNotEqual(result.lane, "FAST")

    def test_executable_snapshot_and_browser_probes_are_not_docs_or_backend_runtime(self) -> None:
        for path in (
            "docs/architecture/unified_page_contract_v2/snapshots/assembler_mapping_snapshot_v2.json",
            "scripts/verify/enterprise_reconstruction_browser.mjs",
            "scripts/verify/new_product_browser.mjs",
        ):
            with self.subTest(path=path):
                result = classify([path], event_name="pull_request")
                self.assertEqual(result.professional_mode, "governance")
                self.assertEqual(result.frontend_mode, "skip")
                self.assertFalse(result.backend_runtime_changed)
                self.assertFalse(result.backend_tooling_changed)
                self.assertFalse(result.orm_required)

    def test_planner_unit_keeps_ci_risk_checks_without_database_execution(self) -> None:
        result = classify(["scripts/ci/test_backend_impact_plan.py"], event_name="pull_request")
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertFalse(result.backend_tooling_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.orm_required)
        self.assertEqual(result.frontend_mode, "skip")

    def test_tooling_maintenance_lane_is_fast(self) -> None:
        result = classify(
            [
                "scripts/ops/tooling_maintenance.py",
                "scripts/ops/test_tooling_maintenance.py",
                "docs/ops/tooling_maintenance_fast_lane_20261020.md",
            ],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "FAST")
        self.assertEqual(result.professional_mode, "fast")
        self.assertEqual(result.frontend_mode, "skip")
        self.assertFalse(result.backend_changed)

    def test_agent_workflow_metadata_is_fast(self) -> None:
        result = classify(
            [
                ".agent/workflows/frontend-professionalization.yaml",
                "docs/ops/iterations/delivery_context_switch_log_v1.md",
            ],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "FAST")
        self.assertEqual(result.frontend_mode, "skip")
        self.assertEqual(result.professional_mode, "fast")

    def test_other_agent_authority_remains_fail_closed(self) -> None:
        self.assertEqual(self.lane(".agent/context.yaml"), "HIGH_RISK")
        self.assertEqual(self.lane(".agent/decisions/runtime-authority.yaml"), "HIGH_RISK")

    def test_missing_or_unsafe_path_ownership_registry_is_rejected(self) -> None:
        load_policy = ci_risk_classifier.load_policy
        for bad in ("", "../ownership.json", "/tmp/ownership.json",
                    "config/ci/missing-ownership.json", 1):
            with self.subTest(value=bad):
                policy = load_policy()
                policy["path_ownership_registry"] = bad
                with self.assertRaises(ValueError):
                    classify(["docs/readme.md"], event_name="pull_request", policy=policy)

    def test_version_only_change_is_fast_but_not_unclassified(self) -> None:
        result = classify(["VERSION"], event_name="pull_request")
        self.assertEqual(result.lane, "FAST")
        self.assertEqual(result.professional_mode, "fast")
        self.assertEqual(result.frontend_mode, "skip")

    def test_frontend_is_standard(self) -> None:
        result = classify(
            ["frontend/apps/web/src/pages/ListPage.vue"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "STANDARD")
        self.assertEqual(result.frontend_mode, "standard")
        self.assertTrue(result.frontend_runtime_changed)

    def test_contract_runtime_changes_require_the_authoritative_frontend_release(self) -> None:
        for path in (
            "frontend/apps/web/src/app/contracts/v2/schema.ts",
            "addons/smart_core/app_config_engine/services/assemblers/page_assembler.py",
            "addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py",
            "addons/smart_core/core/contract_lifecycle.py",
            "addons/smart_core/core/contract_runtime/semantic_resolver.py",
            "addons/smart_core/core/unified_page_contract_v2_assembler.py",
            "addons/smart_core/handlers/ui_contract_v2.py",
            "addons/smart_core/utils/contract_governance_field_semantics.py",
            "addons/smart_construction_core/core_extension_contract_normalizers.py",
            "frontend/apps/web/src/components/design-system/ScDialog.vue",
            "frontend/apps/web/src/components/design-system/ScDrawer.vue",
            "frontend/apps/web/src/composables/useModalLifecycle.ts",
            "frontend/apps/web/src/pages/contractForm/canonicalFormRenderer.ts",
            "frontend/apps/web/src/pages/contractForm/CanonicalFormNodeRenderer.vue",
            "frontend/apps/web/src/pages/contractForm/canonicalNativeFormBridge.ts",
            "frontend/apps/web/src/pages/contractForm/useRecordFormActions.ts",
            "frontend/apps/web/src/pages/contractForm/useRecordRelationshipFields.ts",
            "frontend/apps/web/src/pages/contractForm/one2manyUtils.ts",
            "frontend/apps/web/src/pages/contractForm/RelationSearchDialog.vue",
            "frontend/apps/web/src/components/template/FormSection.vue",
            "frontend/apps/web/src/components/template/formSection.types.ts",
            "frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue",
        ):
            with self.subTest(path=path):
                result = classify([path], event_name="pull_request")
                self.assertFalse(result.frontend_contract_release_required)
                self.assertNotEqual('full', result.frontend_mode)
                self.assertFalse(result.frontend_contract_diagnostic_required)
        self.assertFalse(
            classify(
                ["frontend/apps/web/src/pages/ProjectListPage.vue"],
                event_name="pull_request",
            ).frontend_contract_diagnostic_required
        )
        self.assertFalse(
            classify(
                ["frontend/apps/web/src/components/template/UnrelatedPanel.vue"],
                event_name="pull_request",
            ).frontend_contract_diagnostic_required
        )
        unrelated_backend = classify(
            ["addons/smart_construction_core/models/core/funding_baseline.py"],
            event_name="pull_request",
        )
        self.assertFalse(unrelated_backend.frontend_contract_diagnostic_required)
        self.assertNotEqual("full", unrelated_backend.frontend_mode)

    def test_professional_frontend_delivery_batch_avoids_release_and_backend_lanes(self) -> None:
        result = classify(
            [
                "frontend/apps/web/src/components/professional-fields/ProfessionalRelationFieldControl.vue",
                "frontend/apps/web/scripts/professional_relation_field_model_test.ts",
                "scripts/verify/frontend_professional_relation_field_guard.py",
                "scripts/verify/test_frontend_professional_relation_field_guard.py",
                "make/frontend_professional_extensions.mk",
            ],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "STANDARD")
        self.assertEqual(result.frontend_mode, "standard")
        self.assertEqual(result.professional_mode, "standard_frontend")
        self.assertTrue(result.frontend_changed)
        self.assertFalse(result.backend_changed)
        self.assertFalse(result.frontend_full_required)

    def test_only_exact_frontend_extension_makefile_is_standard(self) -> None:
        self.assertEqual(
            self.lane("make/frontend_professional_extensions.mk"),
            "STANDARD",
        )
        self.assertEqual(self.lane("make/frontend.mk"), "HIGH_RISK")
        self.assertEqual(self.lane("make/ci.mk"), "HIGH_RISK")

    def test_non_frontend_verify_script_remains_backend(self) -> None:
        result = classify(
            ["scripts/verify/backend_contract_guard.py"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "STANDARD")
        self.assertTrue(result.backend_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertFalse(result.frontend_changed)
        self.assertEqual(result.professional_mode, "governance")

    def test_frontend_guard_name_cannot_override_identity_high_risk_rule(self) -> None:
        result = classify(
            ["scripts/verify/frontend_professional_identity_lock_guard.py"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.professional_mode, "full")

    def test_backend_is_standard(self) -> None:
        result = classify(
            ["addons/smart_construction_core/models/optional_product_projection.py"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "STANDARD")
        self.assertEqual(result.professional_mode, "standard_backend")

    def test_backend_ci_harness_is_backend_tooling_and_control_plane(self) -> None:
        result = classify(
            ["scripts/ci/backend_suite_plan.py"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertTrue(result.backend_changed)
        self.assertTrue(result.control_plane_changed)
        self.assertTrue(result.backend_tooling_changed)
        self.assertFalse(result.backend_runtime_changed)
        self.assertIn("backend_ci_harness", result.ownership_categories)
        self.assertEqual("true", result.outputs()["backend_tooling_changed"])

    def test_p4_executor_batch_does_not_require_orm(self) -> None:
        result = classify([
            '.agent/context.yaml', '.agent/runs/P4-INCREMENTAL-RESUME/run.json',
            '.codex/skills/project-governance-codex/SKILL.md', 'AGENTS.md',
            'make/ci.mk', 'make/codex.mk', 'make/dev_test.mk',
            'scripts/ops/agent_run_context.py',
            'scripts/verify/test_agent_run_context.py', 'scripts/verify/frontend_dev_incremental.py',
            'scripts/ci/trusted_scan_scope.py', 'config/ci/risk_tiering_v1.json',
            '.github/workflows/professional_quality_gate.yml',
        ], event_name='pull_request')
        self.assertEqual(result.lane, 'HIGH_RISK')
        self.assertTrue(result.backend_changed)  # broad existing static-test ownership retained
        self.assertFalse(result.orm_required)
        self.assertEqual(result.outputs()['orm_required'], 'false')

    def test_orm_runtime_and_runner_changes_still_require_orm(self) -> None:
        for path in ('addons/smart_core/models/core.py', 'customer_addons/acme/models.py',
                     'addons_external/oca_server_ux/security/ir.model.access.csv',
                     'addons_external/oca_server_ux/models/model.py',
                     'addons_external/oca_server_ux/__manifest__.py',
                     'addons_external/oca_server_ux/security/groups.xml',
                     'demo_addons/demo/security/ir.model.access.csv',
                     'addons/smart_construction_core/tests/test_payment_settlement_component_profile.py',
                     'scripts/test/admin_vis_p3_project_record_rule_orm.sh', 'scripts/ci/orm_result_guard.sh',
                     'requirements-odoo.txt', 'Dockerfile', 'docker-compose.yml',
                     'migrations/upgrade.py', 'tests/runtime/test_model.py'):
            with self.subTest(path=path):
                self.assertTrue(classify([path], event_name='pull_request').orm_required)
        self.assertTrue(classify(['scripts/ops/agent_run_context.py',
                                 'addons/smart_core/models/core.py'], event_name='pull_request').orm_required)

    def test_acceptance_database_tooling_requires_managed_orm_not_module_suite(self):
        for path in (
            'scripts/db/create.sh',
            'scripts/test/frontend_acceptance_db_ensure.sh',
        ):
            with self.subTest(path=path):
                result = classify([path], event_name='pull_request')
                self.assertEqual(result.lane, 'HIGH_RISK')
                self.assertEqual(result.professional_mode, 'full')
                self.assertFalse(result.backend_changed)
                self.assertFalse(result.backend_runtime_changed)
                self.assertTrue(result.control_plane_changed)
                self.assertTrue(result.orm_required)
                self.assertEqual(result.orm_scopes, ())
                self.assertFalse(result.managed_orm_required)
                self.assertEqual(result.outputs()['payment_orm_required'], 'false')
                self.assertEqual(result.outputs()['managed_orm_required'], 'false')

    def test_generic_scripts_test_runner_remains_full_backend_runtime(self):
        result = classify(['scripts/test/unrelated_runner.sh'], event_name='pull_request')
        self.assertTrue(result.backend_changed)
        self.assertTrue(result.backend_runtime_changed)
        self.assertTrue(result.orm_required)
        self.assertIn('module_suite', result.orm_scopes)
        self.assertNotIn('payment_settlement', result.orm_scopes)
        self.assertNotIn('navigation_maintenance', result.orm_scopes)
        self.assertFalse(result.managed_orm_required)

    def test_formal_ci_names_do_not_match_the_orm_runtime_glob(self) -> None:
        for path in (
            "scripts/ci/gitee_formal_executor.py",
            "scripts/ci/gitee_formal_queue.py",
            "scripts/ci/gitee_formal_worker.py",
        ):
            with self.subTest(path=path):
                result = classify([path], event_name="pull_request")
                self.assertTrue(result.control_plane_changed)
                self.assertFalse(result.backend_runtime_changed)
                self.assertFalse(result.orm_required)
                self.assertEqual(result.orm_scopes, ())
        for path in (
            "scripts/ci/orm_result_guard.sh",
            "scripts/ci/frontend_fixture_orm_entry.sh",
        ):
            with self.subTest(path=path):
                self.assertTrue(classify([path], event_name="pull_request").orm_required)

    def test_orm_unknown_empty_release_and_missing_policy_fail_closed(self) -> None:
        for paths in ([], ['unclassified/runtime.bin'], ['../invalid.py']):
            self.assertTrue(classify(paths, event_name='pull_request').orm_required)
        self.assertTrue(classify(['docs/readme.md'], event_name='workflow_dispatch').orm_required)
        self.assertTrue(classify(['docs/readme.md'], event_name='push', ref='refs/tags/v1').orm_required)
        load_policy = ci_risk_classifier.load_policy
        policy = load_policy();policy.pop('orm_runtime_paths')
        with self.assertRaises(ValueError):
            classify(['docs/readme.md'], event_name='pull_request', policy=policy)
        for key in ('orm_runtime_paths', 'orm_non_runtime_context_paths'):
            for bad in ('addons/**', [False], ['']):
                policy = load_policy();policy[key] = bad
                with self.assertRaises(ValueError):
                    classify(['docs/readme.md'], event_name='pull_request', policy=policy)

    def test_security_xml_is_high_risk(self) -> None:
        self.assertEqual(
            self.lane("addons/smart_core/security/smart_core_groups.xml"),
            "HIGH_RISK",
        )

    def test_importer_is_high_risk(self) -> None:
        self.assertEqual(
            self.lane("addons/smart_core/services/tenant_payload_importer.py"),
            "HIGH_RISK",
        )

    def test_migration_is_high_risk(self) -> None:
        self.assertEqual(self.lane("migrations/18.0.1/post.py"), "HIGH_RISK")

    def test_workflow_is_high_risk(self) -> None:
        result = classify(
            [".github/workflows/professional_quality_gate.yml"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "skip")
        self.assertFalse(result.frontend_runtime_changed)

    def test_frontend_gate_workflow_requires_full_frontend_release(self) -> None:
        result = classify(
            [".github/workflows/frontend_release_gate.yml"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "skip")

    def test_ci_risk_policy_change_is_high_risk_without_product_frontend_release(self) -> None:
        result = classify(
            [
                "config/ci/risk_tiering_v1.json",
                "scripts/ci/test_ci_risk_classifier.py",
            ],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.professional_mode, "full")
        self.assertEqual(result.frontend_mode, "skip")

    def test_docker_and_release_are_high_risk_on_pr(self) -> None:
        self.assertEqual(self.lane("Dockerfile"), "HIGH_RISK")
        result = classify(["scripts/release/publish.py"], event_name="pull_request")
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "skip")
        self.assertEqual(result.professional_mode, "full")

    def test_frontend_release_image_is_full(self) -> None:
        result = classify(
            ["Dockerfile.production-frontend-builder"],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "skip")

    def test_mixed_change_uses_highest_risk(self) -> None:
        self.assertEqual(
            self.lane("docs/readme.md", "addons/smart_core/security/ir.model.access.csv"),
            "HIGH_RISK",
        )

    def test_unknown_path_fails_closed(self) -> None:
        head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[2],
            text=True,
        ).strip()
        for path in (
            "unexpected/new-surface.bin",
            "addons/unregistered/models/new_logic.py",
            "frontend/apps/web/src/unregistered/NewSurface.vue",
        ):
            with self.subTest(path=path):
                result = classify(
                    [path],
                    event_name="pull_request",
                    base=head,
                    head=head,
                )
                self.assertEqual(result.lane, "HIGH_RISK")
                self.assertEqual(result.outputs()["ownership_blocked"], "true")

    def test_empty_change_set_fails_closed(self) -> None:
        self.assertEqual(self.lane(), "HIGH_RISK")

    def test_dispatch_and_tag_are_release(self) -> None:
        self.assertEqual(self.lane(event="workflow_dispatch"), "RELEASE")
        self.assertEqual(
            self.lane("docs/release.md", event="push", ref="refs/tags/v1.0.0"),
            "RELEASE",
        )

    def test_schedule_is_a_full_audit_not_an_empty_change_set(self) -> None:
        result = classify([], event_name="schedule")
        self.assertEqual(result.lane, "RELEASE")
        self.assertEqual(result.reasons, ("schedule_full_audit",))
        self.assertEqual(result.frontend_mode, "full")
        self.assertEqual(result.professional_mode, "full")

    def test_lockfiles_are_high_risk(self) -> None:
        result = classify(["frontend/pnpm-lock.yaml"], event_name="pull_request")
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "standard")

    def test_mixed_backend_risk_and_frontend_source_is_standard_frontend(self) -> None:
        result = classify(
            [
                "addons/smart_core/security/ir.model.access.csv",
                "frontend/apps/web/src/App.vue",
            ],
            event_name="pull_request",
        )
        self.assertEqual(result.lane, "HIGH_RISK")
        self.assertEqual(result.frontend_mode, "standard")

    def test_path_escape_fails_closed(self) -> None:
        self.assertEqual(self.lane("../security.xml"), "HIGH_RISK")

    def test_owner_contract_scope_disables_orm_only_for_exact_scope(self) -> None:
        base = "f0df3409eca16f0852764aca4632307b026873a4"
        branch = "feature/scene-close-02-published-scenario-composition-20261120"
        result = classify(
            ["config/ci/contract_only_scopes.json"],
            event_name="pull_request",
            head_ref=branch,
            base=base,
            head="b" * 40,
        )
        self.assertEqual(
            result.contract_only_scope,
            "SCENE-CLOSE-02-PUBLISHED-SCENARIO-COMPOSITION-20261120",
        )
        self.assertFalse(result.orm_required)
        self.assertFalse(result.managed_orm_required)
        self.assertIn(
            "verify.navigation.publication_consumers.unit",
            result.contract_only_targets,
        )

        outside = classify(
            ["addons/smart_core/delivery/not-declared.py"],
            event_name="pull_request",
            head_ref=branch,
            base=base,
            head="b" * 40,
        )
        self.assertEqual(outside.contract_only_scope, "")
        self.assertFalse(outside.managed_orm_required)


class BackendRecipeScopeTests(unittest.TestCase):
    before = ('SHARED := unchanged\n'
              'verify.ci.workflow.contract: guard.prod.forbid verify.ci.orm_selection.unit\n'
              '\t@python3 scripts/ci/test_a.py\n'
              '\t@echo "PASS"\n\n'
              'frontend.other:\n\t@echo "frontend"\n')
    after = before.replace('\t@python3 scripts/ci/test_a.py\n',
                           '\t@python3 scripts/ci/test_a.py\n'
                           '\t@python3 -m unittest scripts.verify.test_backend_probe\n')
    local_before = (
        'ci.local.iteration: guard\n\t@old-all\n'
        'ci.local.backend.iteration: guard\n\t@old-backend\n'
        'ci.local.frontend.iteration: guard\n\t@old-frontend\n'
        'frontend.release:\n\t@pnpm test\n'
    )
    local_after = (
        'ci.local.iteration: guard\n\t@new-all\n'
        'ci.local.backend.iteration: guard\n\t@new-backend\n'
        'ci.local.frontend.iteration: guard\n\t@new-frontend\n'
        'frontend.release:\n\t@pnpm test\n'
    )
    scheduled_before = (
        'verify.ci.scheduled_gates: guard\n\t@old-scheduled\n'
        'unrelated:\n\t@unchanged\n'
    )
    scheduled_after = (
        'verify.ci.scheduled_gates: guard\n\t@new-scheduled\n'
        'unrelated:\n\t@unchanged\n'
    )

    def verification_pair(self):
        artifact = ci_risk_classifier.P4_ARTIFACT_COMMAND + '\n'
        before = self.before + self.local_before + self.scheduled_before.replace(
            '\t@old-scheduled\n', artifact)
        after = self.after + self.local_after + self.scheduled_after.replace(
            'verify.ci.scheduled_gates:',
            ci_risk_classifier.P4_ARTIFACT_DECLARATION + 'verify.ci.scheduled_gates:',
        ).replace('\t@new-scheduled\n', artifact.rstrip('\n') +
                  ' --artifacts "$(CI_HOST_ARTIFACT_ROOT)"\n')
        return before, after + ci_risk_classifier.P4_VERIFICATION_ENTRIES

    def test_combined_verification_scope_preserves_every_unowned_byte(self):
        before, after = self.verification_pair()
        self.assertTrue(ci_risk_classifier.verification_recipe_only(before, after))
        self.assertTrue(ci_risk_classifier.verification_recipe_only(after, before))
        self.assertFalse(ci_risk_classifier.verification_recipe_only(before, before))
        for changed in (
            after + 'TEST_TAGS = /other\n',
            after + 'include another.mk\n',
            after + 'unknown.target:\n\t@python3 scripts/ci/test_probe.py\n',
            after + 'export CI_HOST_ARTIFACT_ROOT\n',
            after + 'shared:\n\t@echo $(CI_HOST_ARTIFACT_ROOT)\n',
            after.replace('verify.ci.scheduled_gates: guard', 'verify.ci.scheduled_gates: other'),
            after + '\t@echo extra\n',
            after.replace('@new-all', '@$(eval SHARED := changed)'),
            after.replace('@new-all', '@$(shell echo changed)'),
            after.replace('@new-all', '@new-all' + chr(92) + '\n\tmore'),
            after.replace('artifacts,.runtime/ci-host-artifacts', 'other,.runtime/ci-host-artifacts'),
            after + ci_risk_classifier.P4_VERIFICATION_ENTRIES,
        ):
            with self.subTest(changed=changed):
                self.assertFalse(ci_risk_classifier.verification_recipe_only(before, changed))

    def test_combined_scope_binds_exact_git_and_verification_recipe(self):
        before, after = self.verification_pair()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                    '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', *args],
                    cwd=root, stderr=subprocess.DEVNULL, text=True).strip()
            git('init', '-q'); (root / 'make').mkdir()
            path = root / 'make/ci.mk'; path.write_text(before)
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            path.write_text(after); git('add', '.'); git('commit', '-qm', 'tools')
            head = git('rev-parse', 'HEAD')
            with patch.object(ci_risk_classifier, 'ROOT', root):
                self.assertTrue(ci_risk_classifier.git_verification_recipe_only(base, head))
                result = classify(['make/ci.mk'], event_name='pull_request', base=base, head=head)
                self.assertEqual('skip', result.frontend_mode)
                path.write_text(after + 'SHARED := changed\n')
                self.assertTrue(ci_risk_classifier.git_verification_recipe_only(base, head))
                git('add', '.'); git('commit', '-qm', 'runtime')
                self.assertFalse(ci_risk_classifier.git_verification_recipe_only(base, git('rev-parse', 'HEAD')))
                path.unlink(); path.symlink_to('../target.mk')
                git('add', '.'); git('commit', '-qm', 'symlink')
                self.assertFalse(ci_risk_classifier.git_verification_recipe_only(base, git('rev-parse', 'HEAD')))
        self.assertFalse(ci_risk_classifier.git_verification_recipe_only('main', 'HEAD'))

    def test_literal_backend_recipe_change_is_recognized(self):
        self.assertTrue(ci_risk_classifier.backend_recipe_only(self.before, self.after))
        self.assertTrue(ci_risk_classifier.backend_recipe_only(self.after, self.before))
        self.assertFalse(ci_risk_classifier.backend_recipe_only(self.before, self.before))

    def test_other_bytes_and_dynamic_commands_remain_conservative(self):
        for changed in (
            self.after.replace('unchanged', 'changed'),
            self.after.replace('guard.prod.forbid ', ''),
            self.after.replace('echo "frontend"', 'echo "changed"'),
            self.after + 'include extra.mk\n',
            self.after + '\t$(eval SHARED := changed)\n',
            self.after.replace('scripts.verify.test_backend_probe', '$(PROBE)'),
            self.after.replace('scripts.verify.test_backend_probe', 'scripts.verify.test_backend_probe; false'),
            self.after.replace('scripts.verify.test_backend_probe\n', 'scripts.verify.test_backend_probe\\\n\tmore\n'),
            self.after.replace('scripts.verify.test_backend_probe', 'scripts.verify.test_backend_probe # extra'),
            self.after.replace('\t@echo "PASS"', '\t@echo "different"'),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(ci_risk_classifier.backend_recipe_only(self.before, changed))

    def test_local_iteration_recipe_scope_is_exact(self):
        self.assertTrue(
            ci_risk_classifier.local_iteration_recipe_only(
                self.local_before,
                self.local_after,
            )
        )
        self.assertFalse(
            ci_risk_classifier.local_iteration_recipe_only(
                self.local_before,
                self.local_before,
            )
        )
        for changed in (
            self.local_after.replace('@pnpm test', '@pnpm lint'),
            self.local_after + 'ci.local.iteration:\n\t@duplicate\n',
            self.local_after.replace(
                'ci.local.frontend.iteration: guard\n',
                '',
            ),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(
                    ci_risk_classifier.local_iteration_recipe_only(
                        self.local_before,
                        changed,
                    )
                )
        with patch.object(
            ci_risk_classifier,
            "git_local_iteration_recipe_only",
            return_value=True,
        ):
            result = classify(
                ["make/ci.mk"],
                event_name="pull_request",
                base="a" * 40,
                head="b" * 40,
            )
        self.assertEqual("skip", result.frontend_mode)
        self.assertFalse(result.frontend_runtime_changed)
        self.assertIn(
            "make_ci_local_iteration_only_exact_git_scope",
            result.reasons,
        )

    def test_path_only_and_missing_identity_keep_full(self):
        self.assertEqual(classify(['make/ci.mk'], event_name='pull_request').frontend_mode, 'skip')
        self.assertFalse(ci_risk_classifier.git_backend_recipe_only('main', 'HEAD'))
        with patch.object(ci_risk_classifier.subprocess, 'run', side_effect=subprocess.TimeoutExpired('git', 15)):
            self.assertFalse(ci_risk_classifier.git_backend_recipe_only('a'*40, 'b'*40))

    def test_scheduled_gate_recipe_scope_skips_unrelated_frontend_runtime(self):
        self.assertTrue(
            ci_risk_classifier.scheduled_gate_recipe_only(
                self.scheduled_before,
                self.scheduled_after,
            )
        )
        self.assertFalse(
            ci_risk_classifier.scheduled_gate_recipe_only(
                self.scheduled_before,
                self.scheduled_before,
            )
        )
        self.assertFalse(
            ci_risk_classifier.scheduled_gate_recipe_only(
                self.scheduled_before,
                self.scheduled_after.replace('unrelated:', 'unrelated-changed:'),
            )
        )
        with patch.object(
            ci_risk_classifier,
            "git_scheduled_gate_recipe_only",
            return_value=True,
        ):
            result = classify(
                ["make/ci.mk"],
                event_name="pull_request",
                base="a" * 40,
                head="b" * 40,
            )
        self.assertEqual("skip", result.frontend_mode)
        self.assertFalse(result.frontend_runtime_changed)
        self.assertIn(
            "make_ci_scheduled_gate_recipe_only_exact_git_scope",
            result.reasons,
        )

    def test_exact_git_scope_preserves_other_triggers_and_ignores_dirty_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                    '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', *args], cwd=root, stderr=subprocess.DEVNULL,
                    text=True).strip()
            git('init', '-q'); (root/'make').mkdir()
            path = root/'make/ci.mk'; path.write_text(self.before)
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            path.write_text(self.after)
            git('add', '.'); git('commit', '-qm', 'backend recipe'); head = git('rev-parse', 'HEAD')
            path.write_text('uncommitted unrelated content\n')
            with patch.object(ci_risk_classifier, 'ROOT', root):
                result = classify(['make/ci.mk'], event_name='pull_request', base=base, head=head)
                self.assertEqual(result.frontend_mode, 'skip')
                self.assertEqual(result.professional_mode, 'full')
                self.assertEqual(result.lane, 'HIGH_RISK')
                self.assertIn('make_ci_backend_recipe_only_exact_git_scope', result.reasons)
                for extra, expected in [('frontend/pnpm-lock.yaml', 'standard'),
                                        ('frontend/apps/web/src/new.ts', 'standard')]:
                    self.assertEqual(classify(['make/ci.mk', extra], event_name='pull_request',
                        base=base, head=head).frontend_mode, expected)
                self.assertEqual(classify(['make/ci.mk'], event_name='workflow_dispatch',
                    base=base, head=head).frontend_mode, 'full')
                for newline in ('\r\n', '\r'):
                    path.write_bytes(self.after.replace('unchanged\n', 'unchanged'+newline).encode())
                    git('add', '.'); git('commit', '-qm', 'retained newline bytes change')
                    self.assertFalse(ci_risk_classifier.git_backend_recipe_only(base, git('rev-parse', 'HEAD')))
                path.write_text(self.after.replace('unchanged', 'changed'))
                git('add', '.'); git('commit', '-qm', 'global change'); global_head = git('rev-parse', 'HEAD')
                self.assertEqual(classify(['make/ci.mk'], event_name='pull_request',
                    base=base, head=global_head).frontend_mode, 'skip')
                # Diverged target branch: scope is merge-base..head, not base..head.
                git('checkout', '-q', base)
                path.write_text(self.before.replace('unchanged', 'other branch'))
                git('add', '.'); git('commit', '-qm', 'base advances'); advanced = git('rev-parse', 'HEAD')
                self.assertTrue(ci_risk_classifier.git_backend_recipe_only(advanced, head))
                git('checkout', '-q', head); path.unlink(); path.symlink_to('other.mk')
                git('add', '.'); git('commit', '-qm', 'symlink'); link_head = git('rev-parse', 'HEAD')
                self.assertFalse(ci_risk_classifier.git_backend_recipe_only(base, link_head))


class ORMScopeTests(unittest.TestCase):
    def test_navigation_does_not_select_payment(self):
        result = classify(['addons/smart_construction_core/models/support/product_scenario.py'], event_name='pull_request')
        self.assertNotIn('navigation_maintenance', result.orm_scopes)
        self.assertNotIn('payment_settlement', result.orm_scopes)

    def test_scene_fact_consumers_produce_managed_navigation_receipts(self):
        # Keep this cross-layer assertion tied to the selection registry so a
        # future backend-only path cannot silently lose its ORM producer.
        import json
        registry = json.loads((Path(__file__).resolve().parents[2] /
                               'config/acceptance/evolution_binding.v1.json').read_text())
        rule = next(row for row in registry['rules'] if row['id'] == 'scenario-fact-and-enablement')
        for path in rule['paths']:
            with self.subTest(path=path):
                result = classify([path], event_name='pull_request')
                self.assertNotIn('navigation_maintenance', result.orm_scopes)
                self.assertFalse(result.managed_orm_required)
                self.assertNotIn('payment_settlement', result.orm_scopes)

    def test_payment_and_shared_changes_select_dedicated_regression(self):
        for path in ['addons/smart_construction_core/models/payment_request.py',
                     'addons/smart_core/models/base.py', 'scripts/test/test.sh']:
            with self.subTest(path=path):
                self.assertNotIn('payment_settlement', classify([path], event_name='pull_request').orm_scopes)

    def test_unrelated_module_still_selects_module_suite(self):
        self.assertEqual(('module_suite',), classify(['addons/other/models/record.py'], event_name='pull_request').orm_scopes)


class BackendTestRuntimeScopeTests(unittest.TestCase):
    def test_exact_test_scope_removes_only_product_runtime_quality_duty(self):
        registration = 'addons/smart_construction_core/tests/__init__.py'
        test = 'addons/smart_construction_core/tests/test_added.py'
        existing = 'addons/smart_construction_core/tests/test_existing.py'
        model = 'addons/smart_construction_core/models/example.py'
        lifecycle = 'scripts/test/frontend_acceptance_db_ensure.sh'
        before = 'from . import test_existing\n'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                    '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', *args],
                    cwd=root, stderr=subprocess.DEVNULL, text=True).strip()
            git('init', '-q')
            for path, text in ((registration, before), (existing, 'class TestExisting: pass\n'), (model, '# original\n'), (lifecycle, '# initial\n')):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_text(text)
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            (root / registration).write_text(before + 'from . import test_added\n')
            (root / test).write_text('from odoo.tests import TransactionCase\nclass TestAdded(TransactionCase):\n    def test_fact(self): pass\n')
            git('add', '.'); git('commit', '-qm', 'test only'); head = git('rev-parse', 'HEAD')
            with patch.object(ci_risk_classifier, 'ROOT', root):
                result = classify([registration, test], event_name='pull_request', base=base, head=head)
                self.assertFalse(result.backend_runtime_changed)
                self.assertTrue(result.backend_changed)
                self.assertTrue(result.orm_required)
                self.assertIn('module_suite', result.orm_scopes)
                self.assertEqual((registration, test), result.backend_test_paths)
                self.assertEqual('true', result.outputs()['backend_test_changed'])
                self.assertEqual('false', result.outputs()['backend_runtime_changed'])
                # Ordinary non-high-risk test changes choose governance directly;
                # HIGH_RISK/full is likewise downgraded by the workflow's runtime flag.
                self.assertIn(result.professional_mode, ('governance', 'full'))
                self.assertTrue(classify([registration, test], event_name='pull_request').backend_runtime_changed)
                for event in ('schedule', 'workflow_dispatch'):
                    release = classify([registration, test], event_name=event, base=base, head=head)
                    self.assertTrue(release.backend_runtime_changed)
                    self.assertEqual('full', release.professional_mode)
                (root / lifecycle).write_text('# changed lifecycle tool\n')
                git('add', '.'); git('commit', '-qm', 'mixed lifecycle')
                combined = classify([registration, test, lifecycle], event_name='pull_request', base=base, head=git('rev-parse', 'HEAD'))
                self.assertFalse(combined.backend_runtime_changed)
                self.assertEqual(('module_suite',), combined.orm_scopes)
                lifecycle_only = classify([lifecycle], event_name='pull_request', base=base, head=git('rev-parse', 'HEAD'))
                self.assertEqual((), lifecycle_only.orm_scopes)
                (root / registration).write_text('unsafe()\n')
                self.assertFalse(classify([registration, test], event_name='pull_request', base=base, head=head).backend_runtime_changed)
                git('add', '.'); git('commit', '-qm', 'unsafe initialization')
                unsafe = git('rev-parse', 'HEAD')
                self.assertTrue(classify([registration, test], event_name='pull_request', base=base, head=unsafe).backend_runtime_changed)
                (root / registration).write_text(before + 'from . import test_added\n')
                (root / model).write_text('# changed runtime\n')
                git('add', '.'); git('commit', '-qm', 'mixed runtime')
                mixed = classify([registration, test, model], event_name='pull_request', base=base, head=git('rev-parse', 'HEAD'))
                self.assertTrue(mixed.backend_runtime_changed)
                self.assertTrue(mixed.orm_required)
                self.assertIn(mixed.professional_mode, ('standard_backend', 'full'))
                (root / existing).unlink(); git('add', '.'); git('commit', '-qm', 'test deletion')
                deleted = classify([existing], event_name='pull_request', base=base, head=git('rev-parse', 'HEAD'))
                self.assertTrue(deleted.backend_runtime_changed)
                self.assertEqual((), deleted.backend_test_paths)
                (root / test).unlink(); (root / test).symlink_to('test_existing.py')
                git('add', '.'); git('commit', '-qm', 'special file')
                linked = classify([test], event_name='pull_request', base=base, head=git('rev-parse', 'HEAD'))
                self.assertTrue(linked.backend_runtime_changed)
                self.assertEqual((), linked.backend_test_paths)


if __name__ == "__main__":
    unittest.main()
