from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.verify.frontend_dev_incremental import (
    BASE_FRONTEND_TARGETS,
    FALLBACK_TARGET,
    FRONTEND_SOURCE_ROOTS,
    FRONTEND_SOURCE_TARGETS,
    FRONTEND_SOURCE_SUFFIXES,
    RULES,
    CHANNEL_ALL,
    CHANNEL_BACKEND,
    CHANNEL_FRONTEND,
    channel_target_class,
    channel_target_sets,
    execute_targets,
    implicitly_registered_offline_targets,
    iteration_scope,
    iteration_plan,
    print_plan,
    registered_iteration_targets,
    remote_integration_targets,
    remote_scope_projection,
    reusable_execution_results,
    reusable_execution_targets,
    select_targets,
    select_channel_targets,
    select_iteration_targets,
    target_layers,
    selected_iteration_targets,
    validation_baseline_applies,
    validation_exclusion_targets,
    validation_inclusion_targets,
    worktree_changed_paths,
)
from scripts.ops.incremental_execution import current_identity, reuse_identity
from scripts.ops.incremental_execution import committed_runtime_tree_sha256
from scripts.test.product_fact_scope_transport import decode_scope
from scripts.verify import frontend_dev_incremental as incremental
from scripts.verify.frontend_style_system_guard import (
    RECORD_RUNTIME_SIZE_LIMITS,
    SIZE_LIMITS,
)

ROOT = Path(__file__).resolve().parents[2]


class DictionaryDeliveryIterationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.git("init", "-q")
        self.runtime = "addons/smart_core/core/system_init_dictionary_data_helper.py"
        self.regression = incremental.DICTIONARY_DELIVERY_TEST
        self.paths = [self.runtime, self.regression]
        for name in self.paths:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        self.write(self.runtime, "def _fetch_home_blocks(): return 1")
        self.write(self.regression, "class TestDictionaryScopeDelivery: pass")
        self.git("add", ".")
        self.git("-c", "user.email=test@example.org", "-c", "user.name=Test",
                 "commit", "-qm", "baseline")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.write(self.runtime, "def _fetch_home_blocks(): return 2")
        self.write(self.regression, "class TestDictionaryScopeDelivery: value = 2")
        self.scope = {"target": "verify.product.fact_closure.orm",
                      "native_field_scope": {"head": "WORKTREE"}, "configuration_fact_scope": None}

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True)

    def write(self, name, value):
        (self.root / name).write_text(value + "\n")

    def classify(self):
        with mock.patch.object(incremental, "resolve_run", return_value=None), mock.patch.object(
            incremental.contract_mechanism_impact, "product_fact_closure_scope", return_value=self.scope
        ):
            return incremental.product_fact_closure_scope_for_iteration(
                self.paths, root=self.root, iteration_base=self.base)

    def test_historical_proof_and_complete_consumer_delta_required(self):
        self.assertEqual(self.classify(), self.scope)
        with mock.patch.object(incremental, "verified_checkpoint_closure", return_value=True):
            local = self.classify()
            self.assertEqual(local["localOrmTarget"], "verify.changed_tests.orm")
            self.assertEqual(local["verifiedHead"], self.base)
            self.assertEqual(local["target"], self.scope["target"])
            self.write("unlisted.xml", "<odoo/>")
            self.assertEqual(self.classify(), self.scope)
            (self.root / "unlisted.xml").unlink()
            self.write(self.runtime, "def unrelated(): return 2")
            self.assertEqual(self.classify(), self.scope)

    def test_invalid_or_missing_log_cannot_replace_product_closure(self):
        directory = self.root / ".runtime/test-baseline/1234"
        directory.mkdir(parents=True)
        row = {"head": self.base, "status": "passed", "dirty": "",
               "native_field_scope": {"head": "WORKTREE"}}
        (directory / "receipt.json").write_text(json.dumps(row))
        with mock.patch.object(incremental.product_fact_closure_evidence, "validate_evidence",
                               side_effect=ValueError("digest mismatch")) as validate:
            self.assertFalse(incremental.verified_checkpoint_closure(self.root, self.base, self.scope))
            validate.assert_not_called()
            (directory / "odoo.log").write_text("invalid")
            self.assertFalse(incremental.verified_checkpoint_closure(self.root, self.base, self.scope))
            self.assertEqual(validate.call_args.kwargs["expected_head"], self.base)
            self.assertTrue(validate.call_args.kwargs["require_clean_head"])


class FrontendDevelopmentIncrementalTest(unittest.TestCase):
    def setUp(self) -> None:
        closure = mock.patch.object(
            incremental.contract_mechanism_impact,
            'product_fact_closure_scope',
            return_value=None,
        )
        closure.start()
        self.addCleanup(closure.stop)

    def test_p4_test_tools_select_only_their_own_unit(self) -> None:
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
                self.assertEqual(
                    select_iteration_targets([path]),
                    ["verify.contract.mechanism_impact.unit"],
                )

    def test_product_fact_closure_is_the_only_selected_iteration_target(self) -> None:
        scope = {
            'schema': 'product-fact-closure/v1',
            'module': 'smart_construction_core',
            'target': 'verify.product.fact_closure.orm',
            'selector': '*/smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract',
            'selectors': [
                '*/smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract'
            ],
            'test_path': 'addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py',
            'paths': [
                'addons/smart_construction_core/models/support/business_role.py',
            ],
            'evidence_obligations': [
                'database_installation',
                'installed_facts_to_generated_contract',
            ],
            'reason': 'product_fact_installation_and_contract_reconciliation',
        }
        paths = [
            'addons/smart_construction_core/models/support/business_role.py',
            'addons/smart_construction_core/tests/test_business_role.py',
            'addons/smart_core/core/unified_page_contract_v2_assembler.py',
            'frontend/apps/web/src/views/ActionView.vue',
        ]
        with mock.patch.object(
            incremental.contract_mechanism_impact,
            'product_fact_closure_scope',
            return_value=scope,
        ):
            selected = set(select_iteration_targets(paths))
            self.assertIn('verify.product.fact_closure.orm', selected)
            self.assertEqual(
                selected,
                selected_iteration_targets(
                    {
                        'validation_baseline': {
                            'id': 'OWNED-LOGIC-CONTRACT-V1',
                            'path': 'config/ci/owned_logic_validation_baseline_v1.json',
                        },
                        'validation_inclusions': {
                            'targets': ['verify.business_role.orm'],
                        },
                    },
                    paths,
                ),
            )
            self.assertFalse({
                target for target in selected
                if target.endswith('.orm')
                and target != 'verify.product.fact_closure.orm'
            })
            self.assertFalse({
                target for target in selected
                if '.module_baseline' in target
            })
            self.assertIn(
                'verify.business_role.orm',
                set(select_targets(paths)),
            )
            self.assertNotIn('verify.business_role.orm', selected)
            self.assertIn('verify.role_capability_group_authority.unit', selected)
            orm_evidence = {
                'verify.contract.polymorphic_reference.integration',
                'verify.contract.relation_active_actions.integration',
                'verify.p0_contract_producer.p0a.descriptor_conformance',
                'verify.p0_contract_producer.p0a.money',
            }
            ordinary_selection = set(select_targets(paths))
            self.assertTrue(orm_evidence <= ordinary_selection)
            self.assertFalse(orm_evidence & selected)
            for invalid_selection in (
                selected - {scope['target']},
                selected | orm_evidence,
            ):
                with self.assertRaisesRegex(incremental.RunError, 'sole ORM target'):
                    incremental.require_sole_product_orm_target(invalid_selection, scope)

    def test_reusable_product_fact_requires_exact_scope_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / ".runtime/product/run.log"
            log.parent.mkdir(parents=True)
            digest = "a" * 64
            log.write_text(
                "[product.fact.closure] VERIFIED "
                f"selector=*/smart_construction_core:Test.product "
                f"scope_sha256={digest}\n",
                encoding="utf-8",
            )
            row = {"source_log": str(log.relative_to(root))}
            result = incremental.reusable_product_fact_result(
                root,
                row,
                digest,
            )
            self.assertEqual(result["scopeSha256"], digest)
            self.assertIsNone(
                incremental.reusable_product_fact_result(
                    root,
                    row,
                    "b" * 64,
                )
            )
            self.assertIsNone(
                incremental.reusable_product_fact_result(
                    root,
                    {"source_log": "../outside.log"},
                    digest,
                )
            )

    def test_validation_baseline_shares_one_channel_authority(self) -> None:
        run = {
            "validation_baseline": {
                "id": "OWNED-LOGIC-CONTRACT-V1",
                "path": "config/ci/owned_logic_validation_baseline_v1.json",
                "channel": "backend",
            },
        }
        targets = validation_inclusion_targets(run)
        self.assertIn("verify.ui_contract.v2.revalidation.orm", targets)
        self.assertIn("verify.unified_page_contract.v2.assembler", targets)
        self.assertNotIn("verify.frontend.typecheck.strict", targets)
        with self.assertRaisesRegex(incremental.RunError, "baseline id mismatch"):
            validation_inclusion_targets({
                "validation_baseline": {
                    "id": "OTHER-BASELINE",
                    "path": "config/ci/owned_logic_validation_baseline_v1.json",
                },
            })
        with self.assertRaisesRegex(incremental.RunError, "baseline path mismatch"):
            validation_inclusion_targets({
                "validation_baseline": {
                    "id": "OWNED-LOGIC-CONTRACT-V1",
                    "path": "config/ci/other.json",
                },
            })

    def test_validation_inclusions_limit_local_scope_to_core_targets(self) -> None:
        run = {
            "validation_inclusions": {
                "targets": [
                    "verify.unified_page_contract.v2.assembler",
                    "verify.frontend.contract_v2_runtime_policy.unit",
                    "verify.unrelated.orm",
                ],
            },
            "validation_exclusions": {
                "targets": ["verify.unrelated.orm"],
            },
        }
        self.assertEqual(
            validation_inclusion_targets(run),
            {
                "verify.unified_page_contract.v2.assembler",
                "verify.frontend.contract_v2_runtime_policy.unit",
                "verify.unrelated.orm",
            },
        )
        self.assertEqual(
            selected_iteration_targets(run, ["any/changed/path.py"]),
            {
                "verify.unified_page_contract.v2.assembler",
                "verify.frontend.contract_v2_runtime_policy.unit",
            },
        )

    def test_owned_baseline_is_minimum_not_exclusive_scope(self) -> None:
        run = {
            "validation_baseline": {
                "id": "OWNED-LOGIC-CONTRACT-V1",
                "path": "config/ci/owned_logic_validation_baseline_v1.json",
            },
        }
        paths = ["addons/smart_construction_core/tests/test_company_project_refund_feedback.py"]
        affected = set(select_iteration_targets(paths))
        selected = selected_iteration_targets(run, paths)
        self.assertTrue(affected)
        self.assertLessEqual(affected, selected)
        baseline = validation_inclusion_targets(run)
        self.assertIsNotNone(baseline)
        self.assertLessEqual(baseline, selected)

    def test_change_categories_keep_affected_obligations_beside_owned_baseline(self) -> None:
        run = {
            "validation_baseline": {
                "id": "OWNED-LOGIC-CONTRACT-V1",
                "path": "config/ci/owned_logic_validation_baseline_v1.json",
            },
        }
        cases = {
            "industry_business_model": (
                "addons/smart_construction_core/models/core/settlement_order.py",
                "verify.business_config.unit",
            ),
            "acl_record_rule": (
                "addons/smart_construction_core/security/ir.model.access.csv",
                "verify.smart_construction_core.module_baseline",
            ),
            "frontend_component": (
                "frontend/apps/web/src/pages/ContractPageRoute.vue",
                "verify.frontend.navigation_shell.unit",
            ),
            "contract_producer": (
                "addons/smart_core/core/contract_lifecycle.py",
                "verify.frontend.contract_v2_render_authority.unit",
            ),
            "configuration_fact": (
                "addons/smart_construction_core/data/product_menu_source.json",
                "verify.frontend.navigation_policy.unit",
            ),
            "ci_release_tooling": (
                "scripts/ci/owned_logic_validation_plan.py",
                "verify.owned_logic_validation.unit",
            ),
        }
        baseline = validation_inclusion_targets(run)
        self.assertIsNotNone(baseline)
        for category, (path, affected_target) in cases.items():
            with self.subTest(category=category):
                selected = selected_iteration_targets(run, [path])
                self.assertLessEqual(baseline, selected)
                self.assertIn(affected_target, selected)

    def test_validation_baseline_does_not_widen_tooling_only_changes(self) -> None:
        run = {
            "validation_baseline": {
                "id": "OWNED-LOGIC-CONTRACT-V1",
                "path": "config/ci/owned_logic_validation_baseline_v1.json",
            },
        }
        paths = [
            ".agent/active-runs.json",
            ".agent/runs/TOOLING-FAST-LANE-20270102/run.json",
            "docs/ops/iterations/tooling_fast_lane_20270102.md",
            "scripts/dev/local_test_inputs.py",
            "scripts/dev/product_test_template_archive.py",
            "scripts/dev/run_changed_odoo_tests.py",
            "scripts/ops/test_safe_worktree_create.py",
            "make/codex.mk",
            "scripts/verify/test_local_test_runner.py",
            "scripts/verify/test_run_changed_odoo_tests.py",
        ]
        baseline = validation_inclusion_targets(run)
        self.assertTrue(baseline)
        self.assertFalse(validation_baseline_applies(paths))
        self.assertEqual(
            validation_inclusion_targets(run, paths=paths),
            set(),
        )
        selected = selected_iteration_targets(run, paths)
        self.assertEqual(
            selected,
            set(select_iteration_targets(paths)),
        )
        self.assertIn("verify.agent.ledger.unit", selected)
        self.assertIn("verify.changed.odoo.tests.unit", selected)
        layers = target_layers(selected)
        self.assertNotIn("frontend", layers)
        self.assertNotIn("backend", layers)

    def test_validation_baseline_stays_on_owned_logic_surfaces(self) -> None:
        run = {
            "validation_baseline": {
                "id": "OWNED-LOGIC-CONTRACT-V1",
                "path": "config/ci/owned_logic_validation_baseline_v1.json",
            },
        }
        baseline = validation_inclusion_targets(run)
        for path in (
            "addons/smart_construction_core/tests/test_company_project_refund_feedback.py",
            "frontend/apps/web/src/pages/ContractPageRoute.vue",
            "scripts/ci/owned_logic_validation_plan.py",
        ):
            with self.subTest(path=path):
                self.assertTrue(validation_baseline_applies([path]))
                self.assertEqual(
                    validation_inclusion_targets(run, paths=[path]),
                    baseline,
                )
                self.assertLessEqual(
                    baseline,
                    set(selected_iteration_targets(run, [path])),
                )

    def test_validation_baseline_fails_closed_for_unknown_or_mixed_changes(self) -> None:
        tooling = ".agent/active-runs.json"
        product = (
            "frontend/apps/web/src/pages/ContractPageRoute.vue"
        )
        self.assertTrue(validation_baseline_applies([
            "unknown/unregistered_surface.py",
        ]))
        self.assertTrue(validation_baseline_applies([
            tooling,
            product,
        ]))
        self.assertTrue(validation_baseline_applies(["../outside.py"]))

    def test_unified_evidence_inputs_select_strict_and_legacy_regressions(self) -> None:
        for path in ("scripts/ops/evidence_scope.py", "scripts/ops/test_evidence_scope.py",
                     "scripts/ops/test_unified_evidence_identity.py"):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.evidence.identity.unit"])

    def test_reviewed_generation_selects_only_approved_backend_and_independent_tools(self):
        paths = ['addons/smart_core/handlers/system_init.py',
                 'addons/smart_construction_core/tests/test_workflow_contract_backend.py',
                 'scripts/ci/backend_suite_plan.py']
        selected = incremental.select_iteration_targets(paths, generation_scope={'id': 'reviewed'})
        self.assertIn('verify.contract.generation.baseline.unit', selected)
        self.assertEqual(incremental.remote_integration_targets(selected),
                         {'verify.contract.generation.baseline.installed'})
        self.assertIn('verify.ci.workflow.contract', selected)
        self.assertFalse(any(t.endswith('.orm') or 'module_baseline' in t for t in selected))
        without_proof = incremental.select_iteration_targets(paths, generation_scope=None)
        self.assertNotIn('verify.contract.generation.baseline.unit', without_proof)

    def test_changed_reviewed_inputs_report_gap_instead_of_old_module_fallback(self):
        with self.assertRaisesRegex(incremental.RunError, 'precise_validation_mapping_required'):
            incremental.select_iteration_targets(['addons/smart_core/handlers/system_init.py'],
                generation_scope={'unresolved_generation_scope': 'new dispatcher input'})

    def test_retirement_tool_changes_do_not_expand_to_business_modules(self):
        selected = select_targets(['scripts/ops/finance_legacy_cash_ledger_backfill.py',
                                   'scripts/verify/data_scope_declarations.json',
                                   'scripts/verify/test_payment_approval_state_machine.py'])
        self.assertIn('verify.payment.approval_state_machine.unit', selected)
        self.assertIn('verify.sc_data_scope.rule_coverage', selected)
        self.assertFalse(any(t.endswith('.orm') or 'module_baseline' in t for t in selected))

    def test_configuration_with_tool_changes_preserves_independent_tool_check(self):
        selected = incremental.select_iteration_targets(
            ['addons/smart_construction_core/views/a.xml', 'scripts/ci/backend_suite_plan.py'],
            configuration_scope={'target': 'verify.configuration.fact_validity.orm'},
            generation_scope=None)
        self.assertIn('verify.configuration.fact_validity.orm', selected)
        self.assertIn('verify.ci.workflow.contract', selected)

    def test_generation_decision_is_shared_by_all_per_path_obligations(self):
        paths = ['addons/smart_core/handlers/system_init.py', 'scripts/ci/backend_suite_plan.py']
        with mock.patch.object(incremental, 'generation_scope_for_iteration', return_value={'id': 'reviewed'}) as proof:
            selected = incremental.iteration_path_targets(paths)
        proof.assert_called_once_with(paths, source_head='WORKTREE')
        self.assertEqual(selected[paths[0]], {'verify.contract.generation.baseline.unit',
                                           'verify.contract.generation.baseline.installed'})
        self.assertIn('verify.ci.workflow.contract', selected[paths[1]])

    def test_configuration_scope_is_frozen_once_for_per_path_selection(self):
        paths = ['addons/smart_construction_core/views/a.xml',
                 'addons/smart_construction_core/views/b.xml']
        scope = {'target': 'verify.configuration.fact_validity.orm'}
        with mock.patch.object(incremental, 'configuration_scope_for_iteration', return_value=scope) as proof:
            selected = incremental.iteration_path_targets(paths)
        proof.assert_called_once_with(paths, source_head='WORKTREE')
        for targets in selected.values():
            self.assertIn(scope['target'], targets)
            self.assertFalse(any(t.endswith('.module_baseline') for t in targets))
        with mock.patch.object(incremental, 'configuration_scope_for_iteration', return_value=None) as proof:
            selected = incremental.iteration_path_targets(paths)
        proof.assert_called_once()
        self.assertFalse(any(scope['target'] in targets for targets in selected.values()))

    def test_native_projection_extensions_select_owning_checks(self):
        for path in ("addons/smart_core/core/native_subview_descriptors.py",
                     "addons/smart_core/core/native_relation_domain.py"):
            selected = select_targets([path])
            self.assertIn("verify.unified_page_contract.v2.assembler", selected)
            self.assertIn("verify.frontend.professional_detail_collection.unit", selected)
        selected = select_targets(["addons/smart_core/core/contract_source_extensions.py"])
        self.assertIn("verify.business_config.formal_list.unit", selected)
        self.assertNotIn("verify.frontend.professional_detail_collection.unit", selected)

    def test_deleted_odoo_test_path_does_not_attempt_ast_parsing(self):
        missing = "addons/smart_construction_core/tests/test_deleted_by_rename.py"
        with mock.patch.object(
            incremental.changed_odoo_tests,
            "odoo_test_classes",
        ) as odoo_test_classes:
            select_iteration_targets([missing])
        odoo_test_classes.assert_not_called()

    def test_platform_industry_capability_files_have_explicit_targets(self):
        cases = {
            "addons/smart_core/data/platform_capability_catalog_v1.json":
                "verify.platform.duty.contract.unit",
            "config/industry_product_configuration_capability_v1.json":
                "verify.industry_product_configuration.capability",
            "scripts/dev/changed_odoo_tests.py":
                "verify.industry_product_configuration.capability.rename_recovery",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_iteration_targets([path]))

    def test_product_configuration_authority_paths_have_explicit_targets(self):
        cases = {
            "addons/smart_core/utils/backend_contract_boundaries.py":
                "verify.business_config.unit",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_iteration_targets([path]))

    def test_business_category_retirement_guard_has_exact_owner(self):
        selected = set(select_iteration_targets([
            "scripts/verify/business_category_retirement_guard.py",
        ]))
        self.assertTrue({
            "verify.business_config.unit",
            "verify.guard.registry",
            "verify.verification.lane_coverage",
        }.issubset(selected))

    def test_audited_producers_keep_live_make_owners_without_business_suites(self):
        from scripts.audit.verification_lane_coverage import parse_make
        from scripts.verify.frontend_dev_incremental import AUDITED_TEST_PRODUCER_OWNERS
        root = Path(__file__).resolve().parents[2]
        targets, recipes, _prerequisites, _phony = parse_make(root)
        for target, producers in AUDITED_TEST_PRODUCER_OWNERS.items():
            for producer in producers:
                with self.subTest(producer=producer, target=target):
                    self.assertTrue((root / producer).is_file())
                    self.assertIn(target, targets)
                    commands = "\n".join(recipes[target])
                    module = producer.removesuffix(".py").replace("/", ".")
                    self.assertTrue(producer in commands or module in commands)
                    selected = set(select_iteration_targets([producer]))
                    self.assertIn(target, selected)
                    self.assertIn(target, implicitly_registered_offline_targets(selected))
                    self.assertFalse(any(t.endswith((".orm", ".module_baseline")) for t in selected))

    def test_unknown_similarly_named_producer_cannot_borrow_audited_owner(self):
        for path in ("scripts/ci/test_lane_telemetry.py.unregistered", "backup/scripts/ci/test_lane_telemetry.py"):
            with self.subTest(path=path):
                self.assertNotIn("verify.lane.telemetry.unit", select_iteration_targets([path]))
                self.assertEqual(select_iteration_targets([path]), [])

    def test_local_iteration_lane_wrapper_has_telemetry_test_owner(self):
        selected = set(select_iteration_targets([
            "scripts/ops/local_iteration_lane.py",
        ]))
        self.assertIn("verify.lane.telemetry.unit", selected)

    def test_shared_form_guard_tools_map_to_their_nonzero_gates(self):
        cases = {
            "scripts/verify/frontend_form_canvas_wide_grid_guard.py":
                "verify.frontend.form_canvas_layout.guard",
            "scripts/verify/test_frontend_form_canvas_wide_grid_guard.py":
                "verify.frontend.form_canvas_layout.guard",
            "scripts/verify/modifiers_runtime_guard.py":
                "verify.frontend.modifiers_runtime.guard",
            "scripts/verify/onchange_line_patch_guard.py":
                "verify.frontend.onchange_line_patch.guard",
            "scripts/verify/relation_read_closure_guard.py":
                "verify.frontend.relation_read_closure.guard",
            "scripts/verify/x2many_inline_edit_guard.py":
                "verify.frontend.x2many_inline_edit.guard",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_handler_declarations_select_installed_registry_contract(self):
        for module in ("smart_core", "smart_construction_core", "smart_construction_scene", "smart_owner_core"):
            with self.subTest(module=module):
                selected = select_iteration_targets([f"addons/{module}/handlers/new_command.py"])
                self.assertIn("verify.intent.execution_boundary.guard", selected)
                self.assertIn("verify.extension.runtime_context.orm", selected)
        self.assertNotIn("verify.extension.runtime_context.orm",
                         select_iteration_targets(["docs/unrelated.md"]))
        selected = select_iteration_targets(["addons/smart_construction_core/handlers/product_surface_projection.py"])
        self.assertIn("verify.product_surface_projection.orm", selected)

    def test_portal_lifecycle_inputs_select_real_projection_and_transport_guards(self):
        for path in (
            "addons/smart_construction_core/services/portal_lifecycle_contract_service.py",
            "addons/smart_construction_portal/controllers/portal_controller.py",
            "addons/smart_construction_portal/services/portal_contract_service.py",
            "addons/smart_construction_portal/tests/test_portal_contract_dashboard.py",
            "addons/smart_construction_portal/static/src/services/api.js",
        ):
            with self.subTest(path=path):
                targets = select_iteration_targets([path])
                self.assertIn("verify.product_surface_projection.orm", targets)
                self.assertIn("verify.intent.execution_boundary.guard", targets)
        self.assertNotIn("verify.product_surface_projection.orm",
                         select_iteration_targets(["docs/unrelated.md"]))

    def test_release_tool_tests_remain_in_full_lane_without_selecting_full_lane(self):
        from scripts.audit.verification_lane_coverage import parse_make
        _targets, _recipes, prerequisites, _phony = parse_make(Path(__file__).resolve().parents[2])
        self.assertIn("verify.frontend.release_tools.unit", prerequisites["verify.frontend.release.unit"])
        self.assertEqual(
            set(prerequisites["verify.frontend.release_tools.unit"]),
            {
                "guard.prod.forbid",
                "verify.frontend.performance.decision.unit",
                "verify.frontend.performance.gate.unit",
            },
        )
        selected = select_iteration_targets(["scripts/verify/frontend_performance_budget.test.mjs"])
        self.assertIn("verify.frontend.release_tools.unit", selected)
        self.assertNotIn("verify.frontend.release.unit", selected)
        for path in (
            "scripts/verify/frontend_runtime_performance_sample.mjs",
            "scripts/verify/frontend_performance_harness.mjs",
            "scripts/verify/frontend_performance_harness.paths",
        ):
            with self.subTest(path=path):
                sampled = select_iteration_targets([path])
                self.assertIn("verify.frontend.release_tools.unit", sampled)
                self.assertNotIn("verify.frontend.release.unit", sampled)
        self.assertNotIn("verify.frontend.release_tools.unit", select_iteration_targets(["docs/unrelated.md"]))

    def test_native_import_synthetic_browser_is_available_in_development(self):
        targets = select_targets(["frontend/apps/web/src/app/action_runtime/nativeImportLifecycle.ts"])
        self.assertIn("verify.frontend.native_import.browser", targets)
        self.assertIn("verify.frontend.collection_action_capability.unit", targets)

    def test_mobile_relation_context_selects_its_two_existing_test_targets(self):
        selected = select_targets(["frontend/apps/mobile/src/pages/contract/nativeRelationContext.ts"])
        self.assertEqual(set(selected), {
            "verify.frontend.mobile_many2one_candidates.unit",
            "verify.frontend.mobile_relation_child_interaction.unit",
        })

    def test_relation_search_selects_each_affected_consumer(self):
        mobile = "verify.frontend.mobile_many2one_candidates.unit"
        web = "verify.frontend.professional_relation_lifecycle.unit"
        self.assertEqual(set(select_targets(["frontend/apps/mobile/src/pages/contract/RelationPickerSearchControls.vue"])), {mobile})
        self.assertIn(web, select_targets(["frontend/apps/web/src/pages/contractForm/RelationSearchControlsPanel.vue"]))
        self.assertTrue({mobile, web}.issubset(select_targets(["frontend/packages/schema/src/nativeRelationSearch.ts"])))
        self.assertTrue({mobile, web}.isdisjoint(select_targets(["docs/unrelated.md"])))
        quick_create = "verify.frontend.relation_quick_create.unit"
        self.assertTrue({mobile, web, quick_create}.issubset(select_targets(["frontend/packages/schema/src/nativeRelationDraft.ts"])))
        self.assertIn(quick_create, select_targets(["frontend/apps/web/src/pages/contractForm/relationQuickCreate.ts"]))
        self.assertNotIn(quick_create, select_targets(["docs/unrelated.md"]))

    def test_guard_sources_select_their_executable_make_targets(self):
        cases = {
            "scripts/verify/contract_form_action_plan_builder_guard.py": "verify.contract_form.action_plan.guard",
            "scripts/verify/hierarchy_browser_architecture_guard.py": "verify.frontend.hierarchy_browser.architecture.guard",
            "scripts/verify/test_frontend_system_state_recovery_guard.py": "verify.frontend.system_state_recovery.unit",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_shared_ownership_guards_and_test_script_lint_are_selected(self):
        cases = {
            "addons/smart_construction_core/core_extension.py":
                "verify.native_view.workflow_action_coverage",
            "docs/architecture/unified_page_contract_v2/snapshots/assembler_mapping_snapshot_v2.json":
                "verify.contract.page_v1_zero_residue.guard",
            "scripts/verify/enterprise_reconstruction_import_browser.mjs":
                "verify.frontend.playwright_vendor_coupling.guard",
            "frontend/apps/web/scripts/contract_v2_occurrence_authority_test.ts":
                "verify.frontend.lint.scripts",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn(expected, targets)
                if not path.startswith("addons/"):
                    self.assertFalse(any(target.endswith((".orm", ".module_baseline")) for target in targets))
        self.assertNotIn("verify.frontend.lint.scripts", select_targets(["frontend/apps/web/src/api/scene.ts"]))

    def test_canonical_store_and_relation_consumers_select_lifecycle_regression(self):
        for path in (
            "frontend/apps/web/src/app/contracts/v2/store.ts",
            "frontend/apps/web/src/pages/contractForm/useRecordRelationshipFields.ts",
            "frontend/apps/web/scripts/professional_relation_lifecycle_model_test.ts",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.professional_relation_lifecycle.unit", select_targets([path]))

    def test_model_import_and_company_scope_facts_are_not_unmapped(self):
        for path, guard in (
            ('addons/smart_construction_core/models/support/__init__.py', 'verify.backend.model_declaration.guard'),
            ('addons/smart_construction_core/data/tenant/scoped_business_models.v1.json', 'verify.sc_data_scope.rule_coverage'),
            ('scripts/verify/data_scope_declarations.json', 'verify.sc_data_scope.rule_coverage'),
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn(guard, targets)
                if path.startswith('addons/'):
                    self.assertIn('verify.smart_construction_core.module_baseline', targets)
                else:
                    self.assertNotIn('verify.smart_construction_core.module_baseline', targets)

    def test_authority_sources_and_native_isolation_have_targeted_regressions(self):
        for path, target in (
            ('addons/smart_core/models/group_authority_reconciliation.py', 'verify.group_authority.sources.orm'),
            ('addons/smart_core/models/res_users_group_authority.py', 'verify.group_authority.sources.orm'),
            ('addons/smart_core/security/group_assignment.py', 'verify.group_authority.sources.orm'),
            ('addons/smart_core/tests/test_group_authority_sources.py', 'verify.group_authority.sources.orm'),
            ('addons/smart_construction_core/models/support/task_extend.py', 'verify.auth02.native_isolation.orm'),
            ('addons/smart_construction_core/tests/test_native_company_project_isolation.py', 'verify.auth02.native_isolation.orm'),
        ):
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_business_capability_authorization_selects_contract_and_projection_checks(self):
        for path in (
            'addons/smart_construction_core/services/business_capability_authorization.py',
            'addons/smart_construction_core/services/capability_registry.py',
            'addons/smart_construction_core/core_extension_capability_rows.py',
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn('verify.business_capability.authorization.unit', targets)
                self.assertIn('verify.business_capability.authorization.orm', targets)
                self.assertIn('verify.smart_construction_core.module_baseline', targets)

    def test_enterprise_scenario_configuration_fact_paths_select_scene_contracts(self):
        for path in (
            'addons/smart_construction_scene/models/product_scenario_activation.py',
            'addons/smart_construction_scene/views/enterprise_scenario_activation_views.xml',
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), [
                    'verify.daily.permission_truth.capability.orm',
                    'verify.navigation.publication_consumers.unit',
                    'verify.scenario.center_projection.guard',
                ])

    def test_channel_targets_partition_without_losing_shared_or_union_members(self):
        targets = {
            "verify.frontend.lint.src",
            "verify.frontend.typecheck.strict",
            "verify.smart_construction_core.changed_tests.orm",
            "verify.smart_core.close_02.module_baseline",
            "verify.unified_page_contract.v2",
            "verify.frontend.contract_v2_occurrence_authority.unit",
            "verify.agent.resume.unit",
        }
        partition = channel_target_sets(targets)
        self.assertEqual(
            set(partition["backend"]) | set(partition["frontend"]),
            targets,
        )
        self.assertEqual(
            partition["shared"],
            [
                "verify.agent.resume.unit",
                "verify.frontend.contract_v2_occurrence_authority.unit",
                "verify.unified_page_contract.v2",
            ],
        )
        self.assertEqual(
            partition["frontendOnly"],
            ["verify.frontend.lint.src", "verify.frontend.typecheck.strict"],
        )
        self.assertEqual(
            partition["backendOnly"],
            [
                "verify.smart_construction_core.changed_tests.orm",
                "verify.smart_core.close_02.module_baseline",
            ],
        )
        self.assertEqual(
            select_channel_targets(targets, CHANNEL_ALL),
            sorted(targets),
        )

    def test_channel_classification_keeps_contract_and_governance_shared(self):
        self.assertEqual(
            channel_target_class("verify.frontend.contract_v2_occurrence_authority.unit"),
            "shared",
        )
        self.assertEqual(
            channel_target_class("verify.agent.resume.unit"),
            "shared",
        )
        self.assertEqual(
            channel_target_class("verify.frontend.lint.src"),
            CHANNEL_FRONTEND,
        )
        self.assertEqual(
            channel_target_class("verify.smart_construction_core.changed_tests.orm"),
            CHANNEL_BACKEND,
        )

    def test_shared_contract_path_is_visible_to_both_channels(self):
        paths = ["frontend/apps/web/src/app/contracts/v2/schema.ts"]
        targets = select_iteration_targets(paths)
        partition = channel_target_sets(targets, paths=paths)
        self.assertIn("verify.frontend.lint.src", partition["backend"])
        self.assertIn("verify.frontend.typecheck.strict", partition["backend"])
        self.assertTrue(partition["sharedContract"])
        self.assertTrue(set(partition["sharedContract"]) <= set(partition["frontend"]))

    def test_lane_coverage_is_selected_only_for_verification_surface_changes(self):
        demo_paths = [
            "demo_addons/smart_construction_demo/data/demo/wutao_full_product_user.xml",
            "demo_addons/smart_construction_demo/seed/steps/step_demo_users.py",
        ]
        for path in demo_paths:
            with self.subTest(path=path):
                self.assertNotIn(
                    "audit.verification.lane_coverage.check",
                    select_iteration_targets([path]),
                )

        for path in (
            "make/ci.mk",
            ".github/workflows/professional_quality_gate.yml",
            "scripts/audit/verification_lane_dispositions.json",
            "scripts/verify/registry.yaml",
            "scripts/verify/frontend_dev_incremental.py",
            "scripts/ops/local_quick_evidence.py",
            "docs/audit/guard_registry/guard_registry.json",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "audit.verification.lane_coverage.check",
                    select_iteration_targets([path]),
                )

    def test_backend_and_frontend_channels_keep_deferred_module_baseline(self):
        targets = select_iteration_targets([
            "addons/smart_core/handlers/business_config_change_set.py",
        ])
        backend = set(select_channel_targets(targets, CHANNEL_BACKEND))
        frontend = set(select_channel_targets(targets, CHANNEL_FRONTEND))
        self.assertIn("verify.smart_core.close_02.module_baseline", backend)
        self.assertEqual(frontend, set())
        self.assertEqual(
            remote_integration_targets(backend),
            {"verify.smart_core.close_02.module_baseline"},
        )

    def test_real_backend_frontend_and_mixed_paths_select_expected_channels(self):
        backend_path = "addons/smart_core/handlers/business_config_change_set.py"
        frontend_path = "frontend/apps/web/src/views/ActionView.vue"
        backend_targets = select_iteration_targets([backend_path])
        frontend_targets = select_iteration_targets([frontend_path])
        self.assertTrue(select_channel_targets(backend_targets, CHANNEL_BACKEND))
        self.assertFalse(select_channel_targets(backend_targets, CHANNEL_FRONTEND))
        self.assertTrue(select_channel_targets(frontend_targets, CHANNEL_FRONTEND))
        self.assertEqual(["verify.unified_page_contract.v2.stable_projection"],
                         select_channel_targets(frontend_targets, CHANNEL_BACKEND))
        mixed = select_iteration_targets([backend_path, frontend_path])
        mixed_partition = channel_target_sets(
            mixed,
            paths=[backend_path, frontend_path],
        )
        self.assertTrue(mixed_partition["backendOnly"])
        self.assertTrue(mixed_partition["frontendOnly"])
        self.assertEqual(
            set(mixed_partition["backend"]) | set(mixed_partition["frontend"]),
            set(mixed),
        )

    def test_remote_scope_projection_records_each_exact_head_responsibility(self):
        cases = {
            "addons/smart_core/handlers/business_config_change_set.py": {
                "backendSuiteRequired": True,
                "backendSeedModules": ["smart_core"],
                "frontendReleaseGateRequired": False,
                "controlPlaneChanged": False,
            },
            "addons/smart_core/tests/test_authentication_compatibility.py": {
                "backendSuiteRequired": True,
                "backendSeedModules": ["smart_core"],
                "frontendReleaseGateRequired": False,
                "controlPlaneChanged": False,
            },
            "frontend/apps/web/src/views/ActionView.vue": {
                "backendSuiteRequired": False,
                "backendSeedModules": [],
                "frontendReleaseGateRequired": True,
                "controlPlaneChanged": False,
            },
            "frontend/apps/web/src/app/contracts/v2/schema.ts": {
                "backendSuiteRequired": False,
                "backendSeedModules": [],
                "frontendReleaseGateRequired": True,
                "controlPlaneChanged": False,
            },
            "make/ci.mk": {
                "backendSuiteRequired": False,
                "backendSeedModules": [],
                "frontendReleaseGateRequired": False,
                "controlPlaneChanged": True,
            },
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                scope = remote_scope_projection([path])
                for key, value in expected.items():
                    self.assertEqual(value, scope[key])
                self.assertEqual(
                    "exact_head_remote_planners",
                    scope["authority"],
                )

        unknown = remote_scope_projection(["unexpected/runtime/loader.py"])
        self.assertTrue(unknown["backendSuiteRequired"])
        self.assertEqual(
            ["unexpected/runtime/loader.py"],
            unknown["unknownPaths"],
        )

    def test_covering_reusable_check_satisfies_its_selected_subcheck(self):
        checks = {
            "lane_coverage": {
                "target": "verify.verification.lane_coverage",
                "status": "reusable",
                "source_receipt": ".runtime/EXAMPLE/lane_coverage.json",
                "source_log": ".runtime/lane_coverage.log",
                "source_log_sha256": "a" * 64,
            },
        }
        required = {"audit.verification.lane_coverage.check"}
        reusable, covered_by = reusable_execution_targets(required, checks)
        self.assertEqual(required, reusable)
        self.assertEqual(
            {
                "audit.verification.lane_coverage.check":
                    "verify.verification.lane_coverage",
            },
            covered_by,
        )
        row = reusable_execution_results(
            checks,
            reusable,
            covered_by,
        )["audit.verification.lane_coverage.check"]
        self.assertEqual(
            "audit.verification.lane_coverage.check",
            row["target"],
        )
        self.assertIn(
            "verify.verification.lane_coverage",
            row["reuseReason"],
        )

    def test_covering_check_registration_owns_its_selected_subcheck(self):
        run = {
            "checks": {
                "lane_coverage": {
                    "target": "verify.verification.lane_coverage",
                    "inputs": ["make/ci.mk"],
                    "kind": "offline",
                },
            },
        }
        self.assertIn(
            "audit.verification.lane_coverage.check",
            registered_iteration_targets(
                run,
                {"audit.verification.lane_coverage.check"},
            ),
        )

    def test_plan_does_not_execute_a_subcheck_covered_by_a_reusable_check(self):
        output = io.StringIO()
        with redirect_stdout(output):
            print_plan(
                ["make/ci.mk"],
                checks={
                    "lane_coverage": {
                        "target": "verify.verification.lane_coverage",
                        "status": "reusable",
                    },
                },
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        subcheck = "audit.verification.lane_coverage.check"
        self.assertIn(subcheck, payload["reusedTargets"])
        self.assertNotIn(subcheck, payload["targets"])
        self.assertNotIn(subcheck, payload["registrationMissingTargets"])
        self.assertEqual(
            "verify.verification.lane_coverage",
            payload["reusedTargetCoverage"][subcheck],
        )

    def test_local_channels_and_remote_exact_scope_use_the_same_path_facts(self):
        from scripts.ci import backend_impact_plan

        graph = {
            "smart_core": {
                "depends": set(),
                "tests": True,
                "installable": True,
            },
            "smart_construction_core": {
                "depends": {"smart_core"},
                "tests": True,
                "installable": True,
            },
        }
        production = "addons/smart_core/handlers/business_config_change_set.py"
        production_targets = select_iteration_targets([production])
        production_partition = channel_target_sets(
            production_targets,
            paths=[production],
        )
        production_remote = backend_impact_plan.select(
            [production],
            graph,
            graph,
        )
        self.assertTrue(production_partition["backend"])
        self.assertFalse(production_partition["frontend"])
        self.assertEqual(
            ["smart_construction_core", "smart_core"],
            production_remote["modules"],
        )
        self.assertEqual(
            {"verify.smart_core.close_02.module_baseline"},
            remote_integration_targets(production_partition["backend"]),
        )

        test_only = (
            "addons/smart_core/tests/"
            "test_authentication_compatibility.py"
        )
        test_targets = select_iteration_targets([test_only])
        test_partition = channel_target_sets(test_targets, paths=[test_only])
        test_remote = backend_impact_plan.select([test_only], graph, graph)
        self.assertEqual(
            ["verify.changed_tests.orm", "verify.test.coverage.registry"],
            test_partition["backend"],
        )
        self.assertEqual([], test_partition["frontend"])
        self.assertEqual(
            ["smart_construction_core", "smart_core"],
            test_remote["modules"],
        )
        self.assertEqual(
            set(),
            remote_integration_targets(test_partition["backend"]),
        )
        test_scope = remote_scope_projection([test_only])
        self.assertTrue(test_scope["backendSuiteRequired"])
        self.assertEqual(["smart_core"], test_scope["backendSeedModules"])

        frontend = "frontend/apps/web/src/views/ActionView.vue"
        frontend_targets = select_iteration_targets([frontend])
        frontend_partition = channel_target_sets(
            frontend_targets,
            paths=[frontend],
        )
        self.assertEqual(["verify.unified_page_contract.v2.stable_projection"], frontend_partition["backend"])
        self.assertTrue(frontend_partition["frontend"])
        self.assertEqual(
            [],
            backend_impact_plan.select([frontend], graph, graph)["modules"],
        )
        self.assertTrue(
            remote_scope_projection([frontend])[
                "frontendReleaseGateRequired"
            ]
        )

        contract = "frontend/apps/web/src/app/contracts/v2/schema.ts"
        contract_targets = select_iteration_targets([contract])
        contract_partition = channel_target_sets(
            contract_targets,
            paths=[contract],
        )
        self.assertTrue(contract_partition["backend"])
        self.assertTrue(contract_partition["frontend"])
        self.assertTrue(contract_partition["sharedContract"])
        self.assertEqual(
            [],
            backend_impact_plan.select([contract], graph, graph)["modules"],
        )

        control = "make/ci.mk"
        control_targets = select_iteration_targets([control])
        control_partition = channel_target_sets(control_targets, paths=[control])
        control_remote = backend_impact_plan.select([control], graph, graph)
        self.assertEqual([], control_remote["modules"])
        self.assertEqual(
            [
                "verify.baseline.iteration.execution.policy",
                "verify.ci.workflow.contract",
                "verify.test.coverage.registry",
            ],
            control_remote["tool_checks"],
        )
        self.assertNotIn("verify.ci.workflow.contract", control_targets)
        self.assertEqual(
            set(control_targets),
            set(control_partition["backend"]) | set(control_partition["frontend"]),
        )

    def test_remote_entries_preserve_exact_head_scope_and_owner_execution(self):
        professional = (
            ROOT / ".github/workflows/professional_quality_gate.yml"
        ).read_text(encoding="utf-8")
        self.assertIn(
            '--base "${BASE_SHA}"',
            professional,
        )
        self.assertIn(
            '--head "${CHECKOUT_SHA}"',
            professional,
        )
        self.assertIn(
            '["make", "--no-print-directory", "verify.product.fact_closure.orm"]',
            professional,
        )
        self.assertNotIn("backend_impact_suite", professional)
        self.assertNotIn("backend_iteration_lanes.py plan", professional)
        self.assertIn("make ${TOOL_CHECKS}", professional)
        self.assertIn(
            'test "${TOOL_CHECKS_RAN}" = true',
            professional,
        )

        backend_suite = (
            ROOT / ".github/workflows/backend_test_suite.yml"
        ).read_text(encoding="utf-8")
        for fragment in (
            'test "$(git rev-parse HEAD)" = "${HEAD_SHA}"',
            '--frozen-plan "${RUNNER_TEMP}/frozen-plan/backend-plan.json"',
            '--plan-sha256 "${PLAN_SHA256}"',
            '--shard "${SHARD_INDEX}"',
            '--module "${module}" --selectors',
        ):
            self.assertIn(fragment, backend_suite)

        frontend = (
            ROOT / ".github/workflows/frontend_release_gate.yml"
        ).read_text(encoding="utf-8")
        for fragment in (
            "ref: ${{ env.CHECKOUT_SHA }}",
            'test "$(git rev-parse HEAD)" = "${CHECKOUT_SHA}"',
            "Resolve effective frontend lane",
            "pnpm -C frontend/apps/web lint:src",
            "pnpm -C frontend/apps/web typecheck:strict",
            "pnpm -C frontend/apps/web test",
        ):
            self.assertIn(fragment, frontend)

    def test_backend_handoff_receipt_is_channel_and_run_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / ".runtime/frontend-dev-validation/executions/one/verify.unified_page_contract.v2.log"
            log.parent.mkdir(parents=True)
            log.write_text("contract ok\n")
            identity = {
                "head": "a" * 40,
                "runtimeTreeSha256": "b" * 64,
                "authoritySha256": {"authority.py": "c" * 64},
                "worktreeClean": False,
            }
            receipt = {
                "status": "passed",
                "verificationPassed": True,
                "channel": CHANNEL_BACKEND,
                "runId": "RUN",
                "identity": identity,
                "changedPathSha256": {},
                "requiredTargets": ["verify.unified_page_contract.v2"],
                "targetResults": [{
                    "target": "verify.unified_page_contract.v2",
                    "status": "passed",
                    "returncode": 0,
                    "triggerPaths": [],
                    "targetInputSha256": incremental.target_input_sha256(root, []),
                    "log": str(log.relative_to(root)),
                    "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
                }],
                "notRunTargets": [],
            }
            path = log.parent / "receipt.json"
            path.write_text(json.dumps(receipt))
            found, _, rows = incremental.resumable_receipt_results(
                root,
                [],
                ["verify.unified_page_contract.v2"],
                identity=identity,
                channel=CHANNEL_BACKEND,
                run_id="RUN",
            )
            self.assertEqual(found, path)
            self.assertIn("verify.unified_page_contract.v2", rows)
            self.assertTrue(
                incremental.channel_receipt_complete_pass(
                    found,
                    {"verify.unified_page_contract.v2"},
                )
            )
            self.assertEqual(
                incremental.resumable_receipt_results(
                    root,
                    [],
                    ["verify.unified_page_contract.v2"],
                    identity=identity,
                    channel=CHANNEL_FRONTEND,
                    run_id="RUN",
                )[0],
                None,
            )
            receipt["status"] = "failed"
            receipt["verificationPassed"] = False
            path.write_text(json.dumps(receipt))
            self.assertFalse(
                incremental.channel_receipt_complete_pass(
                    path,
                    {"verify.unified_page_contract.v2"},
                )
            )

    def test_backend_handoff_rejects_changed_environment_readback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / ".runtime/frontend-dev-validation/executions/env/verify.contract.unit.log"
            log.parent.mkdir(parents=True)
            log.write_text("Ran 2 tests in 0.01s\nOK\n", encoding="utf-8")
            source_identity = {
                "head": "a" * 40,
                "runtimeTreeSha256": "b" * 64,
                "authoritySha256": {"authority.py": "c" * 64},
                "environmentReadbackSha256": "d" * 64,
                "worktreeClean": True,
            }
            current_identity = {
                **source_identity,
                "environmentReadbackSha256": "e" * 64,
            }
            receipt = {
                "status": "passed",
                "verificationPassed": True,
                "channel": CHANNEL_BACKEND,
                "runId": "RUN",
                "identity": source_identity,
                "requiredTargets": ["verify.contract.unit"],
                "targetResults": [{
                    "target": "verify.contract.unit",
                    "status": "passed",
                    "returncode": 0,
                    "log": log.relative_to(root).as_posix(),
                    "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
                }],
                "notRunTargets": [],
            }
            (log.parent / "receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            found, _, rows = incremental.resumable_receipt_results(
                root,
                [],
                ["verify.contract.unit"],
                identity=current_identity,
                channel=CHANNEL_BACKEND,
                run_id="RUN",
            )
            self.assertIsNone(found)
            self.assertEqual({}, rows)

    def test_frontend_shared_contract_targets_block_without_backend_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state_path = root / ".runtime/state.json"
            receipt_dir = root / ".runtime/one"
            identity = {
                "head": "a" * 40,
                "tree": "d" * 40,
                "runtimeTreeSha256": "b" * 64,
                "authoritySha256": {"authority.py": "c" * 64},
                "worktreeClean": False,
            }
            with mock.patch.object(incremental, "STATE_PATH", state_path), \
                    mock.patch.object(incremental, "_run_make_target") as run:
                status = execute_targets(
                    ["frontend/apps/web/src/app/contracts/v2/schema.ts"],
                    root=root,
                    channel=CHANNEL_FRONTEND,
                    run_id="RUN",
                    worktree_identity=identity,
                    receipt_dir=receipt_dir,
                )
            self.assertEqual(status, 2)
            run.assert_not_called()
            receipt = json.loads((receipt_dir / "receipt.json").read_text())
            self.assertEqual(receipt["channelHandoffStatus"], "missing")
            self.assertIn("backend contract handoff", receipt["reason"])
            self.assertEqual(
                incremental.resumable_receipt_results(
                    root,
                    [],
                    ["verify.unified_page_contract.v2"],
                    identity=identity,
                    channel=CHANNEL_BACKEND,
                    run_id="OTHER",
                )[0],
                None,
            )

    def test_industry_business_model_02_paths_route_to_batch_checks(self):
        paths = (
            "addons/smart_construction_core/handlers/my_work_summary.py",
            "addons/smart_construction_core/models/core/boq.py",
            "addons/smart_construction_core/models/core/plan_management.py",
            "addons/smart_construction_core/models/core/project_core.py",
            "addons/smart_construction_core/models/core/settlement.py",
            "addons/smart_construction_core/services/project_dashboard_builders/project_progress_builder.py",
            "addons/smart_construction_core/services/project_execution_builders/project_execution_tasks_builder.py",
            "addons/smart_construction_core/views/core/plan_management_views.xml",
            "addons/smart_construction_core/wizard/project_task_from_boq_wizard.py",
            "scripts/e2e/e2e_boq_to_wbs_task_preflight.py",
            "scripts/verify/industry_business_model_02_data_audit.py",
        )
        for path in paths:
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.industry_business_model_02.orm", targets)
                if path == "scripts/verify/industry_business_model_02_data_audit.py":
                    self.assertIn("verify.industry_business_model_02.data_audit", targets)
                else:
                    self.assertNotIn("verify.industry_business_model_02.data_audit", targets)

    def test_polymorphic_contract_selects_real_producer_decoder_chain(self):
        for path in (
            "addons/smart_core/core/unified_page_contract_v2_assembler.py",
            "frontend/apps/web/src/app/contracts/v2/fieldDescriptor.ts",
            "frontend/apps/web/src/app/contracts/v2/types.ts",
            "docs/architecture/p0_contract_producer_01/contract_v2_field_descriptor.schema.json",
            "frontend/apps/web/scripts/polymorphic_reference_real_contract_test.ts",
            "frontend/apps/web/scripts/relation_active_actions_real_contract_test.ts",
            "scripts/verify/p0_contract_producer_descriptor_evidence.py",
            "addons/smart_construction_core/tests/test_p0_contract_producer_p0a.py",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.contract.polymorphic_reference.integration", select_targets([path]))
                self.assertIn("verify.contract.relation_active_actions.integration", select_targets([path]))
        handler_targets = select_targets(["addons/smart_core/handlers/ui_contract_v2.py"])
        self.assertIn("verify.unified_page_contract.v2.assembler", handler_targets)
        self.assertNotIn("verify.contract.polymorphic_reference.integration", handler_targets)
        self.assertNotIn("verify.contract.relation_active_actions.integration", handler_targets)
        self.assertNotIn("verify.contract.polymorphic_reference.integration", select_targets([
            "addons/smart_construction_core/models/core/payment_request.py",
        ]))

    def test_navigation_projection_selects_real_identity_and_policy_consumers(self):
        for path in (
            "addons/smart_core/app_config_engine/services/dispatchers/nav_dispatcher.py",
            "addons/smart_core/delivery/product_center_policy.py",
            "addons/smart_core/delivery/product_policy_service.py",
            "addons/smart_construction_core/services/scenario_surface_projection.py",
        ):
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.navigation.projection.orm", targets)
                self.assertNotIn("verify.payment.work_projection.orm", targets)
        self.assertNotIn("verify.navigation.projection.orm", select_targets([
            "addons/smart_construction_core/models/core/payment_request.py",
        ]))

    def test_payment_reservation_and_projection_select_real_orm_consumers(self):
        for path in (
            "addons/smart_construction_core/models/support/operating_metrics.py",
            "addons/smart_construction_core/models/core/payment_request.py",
            "addons/smart_construction_core/services/payment_request_work_item_service.py",
        ):
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.payment.work_projection.orm", targets)

    def test_native_form_changes_select_workflow_authority_guards(self):
        targets = set(select_targets([
            "addons/smart_construction_core/models/core/project_core.py",
            "addons/smart_construction_core/tests/test_workflow_contract_backend.py",
        ]))
        self.assertIn("verify.native_view.workflow_action_coverage", targets)
        self.assertIn("verify.payment.approval_state_machine.unit", targets)

    def test_method_scoped_file_targets_do_not_widen_unrelated_changes(self):
        base = "a" * 40
        common = {
            "root": ROOT,
            "iteration_base": base,
            "product_fact_scope": None,
            "generation_scope": None,
            "configuration_scope": None,
        }
        project_core = (
            "addons/smart_construction_core/models/core/project_core.py"
        )
        with mock.patch.object(
            incremental.contract_mechanism_impact,
            "_method_delta",
            return_value=(
                {"_exec_structure_action", "action_open_wbs_planning"},
                True,
            ),
        ):
            targets = set(select_iteration_targets([project_core], **common))
        self.assertNotIn(
            "verify.payment.approval_state_machine.unit",
            targets,
        )
        with mock.patch.object(
            incremental.contract_mechanism_impact,
            "_method_delta",
            return_value=({"_validate_lifecycle_transition"}, True),
        ):
            targets = set(select_iteration_targets([project_core], **common))
        self.assertIn(
            "verify.payment.approval_state_machine.unit",
            targets,
        )

        finalize_tests = (
            "addons/smart_construction_core/tests/"
            "test_core_extension_v2_finalize.py"
        )
        with mock.patch.object(
            incremental.contract_mechanism_impact,
            "_method_delta",
            return_value=(
                {"test_project_ledger_form_preserves_field_and_child_acl_boundaries"},
                True,
            ),
        ):
            targets = set(select_iteration_targets([finalize_tests], **common))
        self.assertFalse({
            "verify.page.finalize.authority.orm",
            "verify.page.project_finalize.authority.orm",
            "verify.unified_page_contract.v2.assembler",
        } & targets)

        with mock.patch.object(
            incremental.contract_mechanism_impact,
            "_method_delta",
            return_value=(
                {"test_partner_field_hiding_is_a_published_page_declaration"},
                True,
            ),
        ):
            targets = set(select_iteration_targets([finalize_tests], **common))
        self.assertIn("verify.page.finalize.authority.orm", targets)
        self.assertNotIn("verify.page.project_finalize.authority.orm", targets)
        self.assertNotIn("verify.unified_page_contract.v2.assembler", targets)

    def test_selected_iteration_targets_preserves_method_checkpoint(self):
        base = "b" * 40
        with mock.patch.object(
            incremental,
            "product_fact_closure_scope_for_iteration",
            return_value=None,
        ), mock.patch.object(
            incremental,
            "validation_inclusion_targets",
            return_value=None,
        ), mock.patch.object(
            incremental,
            "select_iteration_targets",
            return_value=[],
        ) as select:
            selected_iteration_targets(
                {},
                ["addons/example/models/record.py"],
                root=ROOT,
                iteration_base=base,
            )
        select.assert_called_once_with(
            ["addons/example/models/record.py"],
            root=ROOT,
            iteration_base=base,
        )

    def test_baseline_debt_routes_are_owning_module_checks(self):
        cases = {
            "addons/smart_core/core/view_orchestrator.py": "verify.smart_core.close_02.module_baseline",
            "addons/smart_core/tests/test_tenant_extension_storage.py": "verify.smart_core.close_02.module_baseline",
            "addons/smart_construction_core/tests/test_source_bounded_data_space_rules.py": "verify.smart_construction_core.module_baseline",
            "addons/smart_construction_core/views/menu_business_taxonomy.xml": "verify.smart_construction_core.module_baseline",
            "addons/smart_construction_scene/tests/test_source_bounded_scene_rules.py": "verify.smart_construction_scene.module_baseline",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))
        self.assertEqual(
            select_targets(["addons/smart_core/tests/test_unknown_new_family.py"]),
            [],
        )

    def test_test_only_module_changes_select_changed_classes_not_full_baseline(self):
        targets = select_iteration_targets([
            "addons/smart_construction_core/tests/test_context_workspace_native_lowcode.py",
            "addons/smart_construction_core/tests/test_native_advisory_draft.py",
        ])
        self.assertIn(
            "verify.changed_tests.orm",
            targets,
        )
        self.assertNotIn(
            "verify.smart_construction_core.module_baseline",
            targets,
        )
        overlapping = select_iteration_targets([
            "addons/smart_construction_core/tests/test_context_workspace_native_lowcode.py",
            "addons/smart_construction_core/tests/test_tender_award_fact.py",
        ])
        self.assertIn("verify.changed_tests.orm", overlapping)
        self.assertNotIn("verify.tender_award_fact.orm", overlapping)
        self.assertEqual(
            select_iteration_targets([
                "addons/smart_construction_acceptance_fixture/tests/test_business_scene_lifecycle.py"
            ]),
            [
                "verify.changed_tests.orm",
                "verify.daily_dev.acceptance_fixture.unit",
                "verify.test.coverage.registry",
            ],
        )

    def test_offline_unittest_change_selects_registered_unit_not_odoo_orm(self):
        targets = select_iteration_targets([
            "addons/smart_core/tests/test_business_config_surface.py",
        ])
        self.assertIn("verify.business_config.unit", targets)
        self.assertNotIn("verify.changed_tests.orm", targets)

    def test_non_test_prefix_orm_classes_keep_changed_orm_route(self):
        paths = [
            "addons/smart_core/tests/test_submission_readiness_notice_suppression.py",
            "addons/smart_construction_core/tests/test_submission_readiness_notice_p1.py",
        ]
        for path in paths:
            with self.subTest(path=path):
                self.assertIn("verify.changed_tests.orm", select_iteration_targets([path]))
        self.assertIn(
            "verify.changed_tests.orm",
            select_iteration_targets([
                "addons/smart_core/tests/test_localized_display.py",
                "addons/smart_core/tests/test_submission_readiness_notice_suppression.py",
            ]),
        )

    def test_production_change_keeps_owning_module_baseline(self):
        targets = select_iteration_targets([
            "addons/smart_core/handlers/business_config_change_set.py",
            "addons/smart_core/tests/test_business_config_change_set.py",
        ])
        self.assertIn("verify.smart_core.close_02.module_baseline", targets)
        self.assertNotIn("verify.changed_tests.orm", targets)

    def test_full_module_baselines_are_deferred_to_remote_integration(self):
        self.assertEqual(
            remote_integration_targets({
                "verify.smart_core.close_02.module_baseline",
                "verify.smart_construction_core.module_baseline",
                "verify.changed_tests.orm",
                "verify.changed.odoo.tests.unit",
            }),
            {
                "verify.smart_core.close_02.module_baseline",
                "verify.smart_construction_core.module_baseline",
            },
        )

    def test_implicit_registration_is_limited_to_pure_target_families(self):
        targets = {
            "verify.alpha.unit",
            "verify.beta.guard",
            "verify.gamma.assembler",
            "verify.delta.contract",
            "verify.epsilon.coverage",
            "verify.zeta.lane_coverage",
            "verify.zeta.policy",
            "verify.eta.orm",
            "verify.theta.browser",
            "verify.iota",
        }
        self.assertEqual(
            implicitly_registered_offline_targets(targets),
            {
                "verify.alpha.unit",
                "verify.beta.guard",
                "verify.gamma.assembler",
                "verify.delta.contract",
                "verify.epsilon.coverage",
                "verify.zeta.lane_coverage",
                "verify.zeta.policy",
            },
        )

    def test_explicit_validation_exclusions_remove_only_declared_targets(self):
        excluded = "verify.product_center.policy.orm"
        self.assertEqual(
            validation_exclusion_targets({
                "validation_exclusions": {"targets": [excluded]},
            }),
            {excluded},
        )
        output = io.StringIO()
        with redirect_stdout(output):
            print_plan(
                [
                    "addons/smart_construction_core/models/support/product_policy_sync.py"
                ],
                excluded_targets={excluded},
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertNotIn(excluded, payload["requiredTargets"])
        self.assertEqual(payload["excludedTargets"], [excluded])
        with self.assertRaises(incremental.RunError):
            validation_exclusion_targets({
                "validation_exclusions": {"targets": ["not-a-verify-target"]},
            })

    def test_shared_release_assertions_are_required_before_merge(self):
        makefile = (ROOT / "make/frontend.mk").read_text()
        def prerequisites(target):
            return " ".join(re.findall(r"^" + re.escape(target) + r":(.*)$", makefile, re.M)).split()
        # The full-source scan must not depend on recognizing a new filename.
        self.assertIn("verify.frontend.localized_display.unit", prerequisites("verify.frontend.systemic.convergence.static"))
        self.assertIn("verify.frontend.localized_display.unit", prerequisites("verify.frontend.pr.unit"))
        self.assertIn("verify.frontend.contract_reason_dialog.browser", prerequisites("verify.frontend.pr.unit"))
        self.assertIn(
            "verify.frontend.systemic.convergence.static",
            select_targets(["frontend/apps/web/src/new-area/NewSurface.vue"]),
        )
        ci = (ROOT / "make/ci.mk").read_text()
        for target in (
            "ci.local.iteration",
            "ci.local.backend.iteration",
            "ci.local.frontend.iteration",
        ):
            dependency_line = re.search(
                r"^" + re.escape(target) + r":(.*)$",
                ci,
                re.M,
            )
            self.assertIsNotNone(dependency_line)
            self.assertNotIn(
                "verify.frontend.systemic.convergence.static",
                dependency_line.group(1),
            )

    def test_incremental_targets_enable_database_template_reuse(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "target.log"
            completed = subprocess.CompletedProcess(
                ["make", "verify.node_component_validation.unit"],
                0,
                stdout="PASS cases=1\n",
                stderr="",
            )
            with mock.patch.dict(
                incremental.os.environ,
                {"LOCAL_TEST_TEMPLATE_MODULE": ""},
            ), mock.patch.object(
                incremental.subprocess,
                "run",
                return_value=completed,
            ) as run:
                result = incremental._run_make_target(
                    "verify.node_component_validation.unit",
                    Path(directory),
                    log_path,
                )
        self.assertEqual(result["status"], "passed")
        self.assertEqual(run.call_args.kwargs["env"]["LOCAL_TEST_REUSE_DATABASE"], "1")
        self.assertEqual(
            run.call_args.kwargs["env"]["LOCAL_TEST_TEMPLATE_MODULE"],
            "smart_construction_bundle",
        )

    def test_incremental_targets_allow_a_declared_superset_template(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "target.log"
            completed = subprocess.CompletedProcess(
                ["make", "verify.node_component_validation.unit"],
                0,
                stdout="PASS cases=1\n",
                stderr="",
            )
            with mock.patch.dict(
                incremental.os.environ,
                {
                    "LOCAL_TEST_TEMPLATE_MODULE":
                        "smart_construction_acceptance_fixture",
                },
            ), mock.patch.object(
                incremental.subprocess,
                "run",
                return_value=completed,
            ) as run:
                incremental._run_make_target(
                    "verify.node_component_validation.unit",
                    Path(directory),
                    log_path,
                )
        self.assertEqual(
            run.call_args.kwargs["env"]["LOCAL_TEST_TEMPLATE_MODULE"],
            "smart_construction_acceptance_fixture",
        )

    def test_performance_consumption_regressions_have_executable_owners(self):
        for path, owner in [
            ("addons/smart_core/core/system_init_extension_fact_merger.py", "verify.backend.navigation_delivery.unit"),
            ("addons/smart_core/tests/test_system_init_extension_fact_merger.py", "verify.backend.navigation_delivery.unit"),
            ("frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/src/pages/contractForm/useRecordRelationshipNavigation.ts", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/src/pages/contractForm/useRecordRelationships.ts", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/scripts/readonly_block_component_test.mjs", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/scripts/relation_column_descriptor_authority_test.ts", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/src/pages/contractForm/relationDescriptor.ts", "verify.frontend.professional_relation_field.unit"),
            ("frontend/apps/web/scripts/relation_entry_option_limits_test.ts", "verify.frontend.professional_relation_field.unit"),
        ]:
            with self.subTest(path=path):
                self.assertIn(owner, select_targets([path]))

    def test_product_language_scan_roots_select_the_language_guard(self):
        for path in (
            "addons/smart_core/handlers/api_data_import.py",
            "addons/smart_core/handlers/ui_contract_v2.py",
            "docs/low_code_config_capability_iteration.md",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.product_language.guard", select_targets([path]))

    def test_native_view_label_scope_owner_is_registered(self):
        for path in (
            "scripts/ci/native_view_label_scope.py",
            "scripts/ci/test_native_view_label_scope.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.ci.orm_selection.unit",
                        "verify.ci.workflow.contract",
                    ],
                )

    def test_chatter_tracking_value_owners_are_registered(self):
        for path in (
            "addons/smart_core/handlers/chatter_timeline.py",
            "addons/smart_core/tests/test_chatter_timeline_boundaries.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.smart_core.chatter_timeline.unit",
                    select_targets([path]),
                )
        for path in (
            "addons/smart_core/handlers/chatter_post.py",
            "addons/smart_core/tests/test_chatter_post_boundaries.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.smart_core.chatter_post.unit",
                    select_targets([path]),
                )
        for path in (
            "addons/smart_core/handlers/chatter_followers.py",
            "addons/smart_core/tests/test_chatter_followers_boundaries.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.smart_core.chatter_followers.unit",
                    select_targets([path]),
                )
        for path in (
            "frontend/apps/web/scripts/professional_collaboration_message_component_test.mjs",
            "frontend/apps/web/scripts/professional_collaboration_model_test.ts",
            "frontend/apps/web/src/api/chatter.ts",
            "frontend/apps/web/src/pages/contractForm/collaborationContract.ts",
            "frontend/apps/web/src/pages/contractForm/NativeCollaborationPanel.css",
            "frontend/apps/web/src/pages/contractForm/ProfessionalCollaborationTimeline.vue",
            "frontend/apps/web/src/pages/contractForm/professionalCollaborationModel.ts",
            "frontend/apps/web/src/pages/contractForm/useNativeAttachmentRuntime.ts",
            "frontend/apps/web/src/pages/contractForm/useNativeChatterRuntime.ts",
            "frontend/apps/web/src/pages/contractForm/useRecordCollaborationPresentation.ts",
            "scripts/verify/frontend_professional_collaboration_guard.py",
            "scripts/verify/test_frontend_professional_collaboration_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.professional_collaboration.unit",
                    select_targets([path]),
                )

    def test_file_upload_policy_owners_are_registered(self):
        for path in (
            "addons/smart_core/core/file_transfer_policy.py",
            "addons/smart_core/handlers/file_upload.py",
            "addons/smart_core/handlers/load_contract.py",
            "addons/smart_core/tests/test_file_upload_boundaries.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.smart_core.file_upload.unit",
                    select_targets([path]),
                )

    def test_branch_cleanup_paths_keep_their_worktree_guard(self):
        for path in (
            "scripts/ops/branch_cleanup_safe.sh",
            "scripts/ops/test_safe_worktree_cleanup.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.workspace.worktree.guard"],
                )

    def test_demo_module_paths_select_demo_lifecycle_contracts(self) -> None:
        demo_targets = [
            "verify.demo.lifecycle.unit",
            "verify.demo.scenario_step.unit",
        ]
        for path in (
            "demo_addons/smart_construction_demo/README.md",
            "demo_addons/smart_construction_demo/data/base/20_projects.xml",
            "demo_addons/smart_construction_demo/models/project_demo_cockpit_seed.py",
            "demo_addons/smart_construction_demo/seed/registry.py",
            "demo_addons/smart_construction_demo/seed/steps/step_demo_business_chain.py",
            "demo_addons/smart_construction_demo/tests/test_demo_supplemental_flows.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), demo_targets)
        self.assertEqual(
            select_targets([
                "demo_addons/smart_construction_demo/tests/test_demo_golden_chain.py"
            ]),
            demo_targets + ["verify.local.dev.golden_chain.orm"],
        )

    def test_demo_role_scope_inputs_select_their_existing_owner(self) -> None:
        for path in (
            "scripts/verify/demo_usage_foundation_role_scope_manifest.json",
            "scripts/verify/demo_usage_foundation_role_scope_probe.py",
            "scripts/verify/test_demo_usage_foundation_role_scope_probe.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.demo.usage_foundation_role_scope.unit"],
                )

    def test_bundle_system_product_release_inputs_select_their_owner(self) -> None:
        for path in (
            "addons/smart_construction_bundle/migrations/0.1.2/post-migrate.py",
            "addons/smart_construction_bundle/tests/__init__.py",
            "addons/smart_construction_bundle/tests/test_system_product_release.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.extension.lifecycle.orm",
                        "verify.smart_construction_bundle.system_product_baseline.orm",
                    ],
                )

    def test_semantic_registry_declarations_keep_generator_and_lint(self) -> None:
        self.assertEqual(
            select_targets([
                "contracts/registry/component.yaml",
                "contracts/registry/registry.schema.json",
                "contracts/registry/semantic.yaml",
            ]),
            [
                "verify.frontend.contract_fidelity.plan.unit",
                "verify.frontend.professional_component_registry.unit",
                "verify.semantic.registry.lint",
            ],
        )

    def test_acceptance_evolution_inputs_select_their_binding_lock(self) -> None:
        for path in (
            "config/acceptance/evolution_binding.v1.json",
            "scripts/verify/acceptance_evolution_binding_guard.py",
            "scripts/verify/test_acceptance_evolution_binding_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.acceptance.evolution.binding.unit"],
                )

    def test_presentation_targets_select_the_acceptance_semantics_lock(self) -> None:
        for path in (
            "config/acceptance/frontend_presentation_targets.v1.json",
            "scripts/verify/frontend_product_page_header_browser.mjs",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    (["verify.frontend.playwright_vendor_coupling.guard"] if path.endswith(".mjs") else [])
                    + ["verify.frontend.presentation.lane.unit"],
                )

    def test_formal_project_views_select_the_product_structure_lock(self) -> None:
        for path in (
            "addons/smart_construction_core/views/core/project_views.xml",
            "addons/smart_construction_core/views/core/project_overview_views.xml",
            "scripts/verify/test_product_view_structure_contract.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.product_view_structure.contract.unit"],
                )

    def test_backend_contract_instance_selects_list_surface_receipt(self) -> None:
        self.assertEqual(
            select_targets(["config/acceptance/backend_contract_instance_v1.json"]),
            ["verify.frontend.acceptance.environment.guard"],
        )

    def test_daily_contract_instance_selects_daily_declaration_tests(self) -> None:
        self.assertEqual(
            select_targets(["config/acceptance/backend_contract_instance_daily_v1.json"]),
            ["verify.daily_dev.acceptance_fixture.unit"],
        )

    def test_page_block_action_inputs_select_p0c_owners(self) -> None:
        self.assertEqual(
            select_targets([
                "addons/smart_core/core/action_target_schema.py"
            ]),
            [
                "verify.frontend.page_contract_boundary.guard",
                "verify.p0_contract_producer.p0c.unit",
                "verify.page_contract.action_schema_semantics.guard",
            ],
        )
        self.assertEqual(
            select_targets([
                "addons/smart_core/core/page_block_action_contract.py"
            ]),
            [
                "verify.p0_contract_producer.p0a.backend_unit",
                "verify.p0_contract_producer.p0a.descriptor_conformance",
                "verify.p0_contract_producer.p0a.money",
                "verify.p0_contract_producer.p0a.unit",
                "verify.p0_contract_producer.p0c.orm",
                "verify.p0_contract_producer.p0c.unit",
            ],
        )
        self.assertEqual(
            select_targets([
                "frontend/apps/web/src/app/pageOrchestration.ts"
            ]),
            [
                "verify.frontend.lint.src",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.p0_contract_producer.p0c.unit",
            ],
        )
        self.assertEqual(
            select_targets([
                "frontend/apps/web/src/app/runtime/actionViewContractActionRuntime.ts"
            ]),
            [
                "verify.execute_button.authority.unit",
                "verify.frontend.lint.src",
                "verify.frontend.product_language.guard",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.p0_c_fix01.action_id.orm",
                "verify.p0_c_fix01.action_id.unit",
                "verify.p0_contract_producer.p0c.orm",
                "verify.p0_contract_producer.p0c.unit",
            ],
        )
        self.assertEqual(
            select_targets([
                "scripts/verify/action_view_contract_action_runtime_smoke.js"
            ]),
            ["verify.action_view_runtime_smoke.behavior"],
        )
        for path in (
            "frontend/apps/web/src/app/contract/actionPrompt.ts",
            "frontend/packages/schema/src/actionConfirmationWire.ts",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.action_view_runtime_smoke.behavior", select_targets([path]))

    def test_contract_consumer_declaration_changes_select_their_owners(self) -> None:
        cases = {
            "addons/smart_construction_core/tests/test_tender_award_fact.py": [
                "verify.tender_award_fact.orm",
            ],
            "addons/smart_core/handlers/route_authority_validate.py": [
                "verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard",
                "verify.execute_button.authority.unit",
                "verify.product.entry_publication.unit",
            ],
            "scripts/verify/acceptance_contract_receipt_test.mjs": [
                "verify.frontend.list_surface_search_contract.unit",
            ],
            "scripts/verify/daily_demo_contract_api_acceptance.py": [
                "verify.daily.demo.contract.api.unit",
            ],
            "scripts/verify/daily_demo_runtime_performance.py": [
                "verify.local.dev.runtime.performance.unit",
            ],
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), sorted(expected))

    def test_page_identity_sources_and_tests_select_their_own_guard(self) -> None:
        for path in (
            "frontend/apps/web/src/app/pageIdentity.ts",
            "frontend/apps/web/src/app/pageIdentityAdapters.ts",
            "frontend/apps/web/src/app/pageIdentityRoute.ts",
            "frontend/apps/web/src/app/pageIdentityCoordinator.ts",
            "frontend/apps/web/src/app/pageIdentityRuntime.ts",
            "frontend/apps/web/src/app/usePublishedPageIdentity.ts",
            "scripts/verify/frontend_page_identity_smoke.js",
            "scripts/verify/frontend_page_identity_lifecycle_smoke.js",
            "scripts/verify/frontend_page_identity_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.page_identity",
                    select_targets([path]),
                )
        self.assertNotIn(
            "verify.frontend.page_identity",
            select_targets([
                "frontend/apps/web/src/app/businessScenarioNavigation.ts",
                "scripts/verify/frontend_product_page_header_browser.mjs",
            ]),
        )

    def test_navigation_context_selects_action_view_runtime_smoke(self) -> None:
        for path in (
            "frontend/apps/web/src/app/navigationContext.ts",
            "scripts/verify/navigation_context_smoke.js",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.action_view_runtime_smoke.behavior",
                    select_targets([path]),
                )
        self.assertNotIn(
            "verify.action_view_runtime_smoke.behavior",
            select_targets(["frontend/apps/web/src/app/businessScenarioNavigation.ts"]),
        )

    def test_activity_company_scope_selects_activity_and_session_suites(self) -> None:
        for path in (
            "frontend/apps/web/src/app/activityPageRetention.ts",
            "frontend/apps/web/src/composables/shared-surface/useWorkspaceHome.ts",
            "frontend/apps/web/scripts/activity_page_retention_test.ts",
        ):
            with self.subTest(path=path):
                selected = select_targets([path])
                self.assertIn("verify.frontend.state_dashboard.unit", selected)
                self.assertIn("verify.frontend.session_persistence.snapshot.unit", selected)
                self.assertIn("verify.frontend.session_persistence.recovery.unit", selected)
        self.assertNotIn(
            "verify.frontend.state_dashboard.unit",
            select_targets(["frontend/apps/web/src/app/pageIdentity.ts"]),
        )

    def test_route_query_inputs_select_canonical_url_checks(self) -> None:
        for path in (
            "frontend/apps/web/src/app/routeQuery.ts",
            "frontend/apps/web/src/app/runtime/actionViewRoutePresetRuntime.ts",
            "frontend/apps/web/src/pages/ContractPageRoute.vue",
            "frontend/apps/web/scripts/record_entry_contract_test.ts",
            "frontend/apps/web/scripts/route_query_normalization_test.ts",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.route_query.unit",
                    select_targets([path]),
                )
        self.assertNotIn(
            "verify.frontend.route_query.unit",
            select_targets(["frontend/apps/web/src/app/businessScenarioNavigation.ts"]),
        )

    def test_expression_feedback_and_responsive_inputs_route_to_owning_units(self) -> None:
        self.assertEqual(
            select_targets(["frontend/apps/web/src/app/routeFailure.ts"]),
            [
                "verify.frontend.lint.src",
                "verify.frontend.product_page_header.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.nav.pro01r.route_authority.unit",
            ],
        )
        self.assertEqual(
            select_targets(["frontend/apps/web/src/app/relationReadRouteAuthority.ts"]),
            [
                "verify.frontend.lint.src",
                "verify.frontend.record_form_return.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )
        self.assertIn(
            "verify.frontend.action_view_selection_feedback.unit",
            select_targets(["frontend/apps/web/src/app/runtime/actionViewSelectionExportRuntime.ts"]),
        )
        self.assertEqual(
            set(select_targets(["frontend/apps/web/src/components/product-page-header/ProductPageHeader.vue"])),
            {
                "verify.frontend.lint.src",
                "verify.frontend.product_page_header.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            },
        )
        self.assertEqual(
            set(select_targets(["frontend/apps/web/src/pages/ContractPageRoute.vue"])),
            {
                "verify.frontend.contract_basis.unit",
                "verify.frontend.contract_projection_authority.unit",
                "verify.frontend.contract_v2_runtime_policy.unit",
                "verify.frontend.delivery_hardening.guard",
                "verify.frontend.lint.src",
                "verify.frontend.navigation_shell.unit",
                "verify.frontend.product_page_header.unit",
                "verify.frontend.route_query.unit",
                "verify.frontend.scene_entry_contract.unit",
                "verify.frontend.style_system.guard",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            },
        )

    def test_acceptance_runtime_tooling_routes_to_its_owning_unit(self) -> None:
        for path in (
            "scripts/dev/backend_acceptance_up.sh",
            "scripts/verify/test_acceptance_artifact.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.acceptance.artifact.unit"],
                )
        for path in (
            "scripts/dev/frontend_acceptance_baseline_rebuild.sh",
            "scripts/verify/test_frontend_acceptance_baseline_rebuild.py",
            "scripts/verify/test_frontend_acceptance_carrier_discard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.acceptance.runtime.tooling.unit"],
                )

    def test_candidate_runtime_identity_tools_select_their_unit(self) -> None:
        for path in (
            "scripts/dev/candidate_runtime_identity.py",
            "scripts/verify/test_candidate_runtime_identity.py",
            "scripts/verify/test_frontend_acceptance_candidate_guards.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.candidate.profile.unit"],
                )

    def test_delivery_plan_inputs_select_the_delivery_unit(self) -> None:
        for path in (
            "scripts/ops/validation_delivery_plan.py",
            "scripts/verify/test_validation_delivery_plan.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.validation.delivery.unit"],
                )

    def test_quick_receipt_verifier_inputs_select_the_joint_consistency_unit(self) -> None:
        for path in (
            "scripts/ops/local_quick_evidence.py",
            "scripts/ops/test_local_quick_evidence.py",
            "scripts/verify/test_local_quick_evidence.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.branch.governance.consistency"],
                )
        for path in (
            "scripts/ops/quick_input_scope.py",
            "scripts/ops/test_quick_input_scope.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.quick.input_scope.unit"],
                )

    def test_component_takeover_inputs_select_their_inventory_lock(self) -> None:
        for path in (
            "scripts/audit/generate_frontend_component_driver_takeover_inventory.py",
            "scripts/audit/test_generate_frontend_component_driver_takeover_inventory.py",
            "docs/frontend_productization/rendering-detail/component-driver-takeover-inventory-v1.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.component_driver_takeover.unit"],
                )

    def test_rendering_evidence_inputs_select_their_registered_units(self) -> None:
        cases = {
            "scripts/audit/generate_frontend_rendering_detail_inventory.py": "verify.frontend.rendering_detail_state.unit",
            "scripts/audit/generate_frontend_visual_projection_inventory.py": "verify.frontend.rendering_detail_state.unit",
            "scripts/verify/frontend_rendering_detail_state_guard.py": "verify.frontend.rendering_detail_state.unit",
            "frontend/apps/web/src/components/product-shell/EnterpriseSidebarCatalog.vue": "verify.frontend.rendering_detail_state.unit",
            "docs/frontend_productization/rendering-detail/component-professionalization-inventory-v1.json": "verify.frontend.rendering_detail_state.unit",
            "frontend/apps/web/scripts/view_type_render_coverage_probe.ts": "verify.frontend.view_type_render_coverage.guard",
            "scripts/verify/frontend_project_domain_rollout.py": "verify.frontend.project_domain_rollout.unit",
            "scripts/verify/frontend_state_dashboard_browser.mjs": "verify.frontend.state_dashboard.unit",
            "scripts/audit/generate_frontend_professionalization_baseline.py": "verify.frontend.style_system.guard",
            "scripts/verify/test_design_token_system.py": "verify.frontend.style_system.guard",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_contract_structure_fingerprint_keeps_its_lock(self) -> None:
        self.assertEqual(
            select_targets(["contracts/generated/contract_structure_fingerprint.json"]),
            ["verify.contract.structure_lock"],
        )

    def test_native_intent_authority_cleanup_paths_have_owning_units(self) -> None:
        cases = {
            "addons/smart_construction_core/core_extension_policy_accessors.py":
                "verify.construction.policy_maps.unit",
            "scripts/ops/registry_audit/registry_export.py":
                "verify.admin-vis-p3.registry-audit",
        }
        for path, target in cases.items():
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_form_section_host_changes_select_ssr_detail_collection(self) -> None:
        self.assertIn(
            "verify.frontend.professional_detail_collection.unit",
            select_targets(["frontend/apps/web/src/components/template/FormSection.vue"]),
        )

    def test_relation_heading_ssr_test_selects_its_executor(self) -> None:
        self.assertEqual(
            select_targets(["frontend/apps/web/scripts/relation_heading_component_test.mjs"]),
            ["verify.frontend.professional_detail_collection.unit"],
        )

    def test_professional_workflow_guard_selects_its_nonzero_executor(self) -> None:
        for path in (
            "frontend/apps/web/src/pages/contractForm/CanonicalActionBar.vue",
            "frontend/apps/web/src/pages/contractForm/ContractFormProductHeader.vue",
            "frontend/apps/web/src/pages/contractForm/professionalWorkflowModel.ts",
            "frontend/apps/web/src/pages/contractForm/workflowReasonTrigger.ts",
            "frontend/apps/web/src/components/design-system/ScDropdown.vue",
            "frontend/apps/web/src/components/design-system/ScPopover.vue",
            "frontend/packages/ui/src/components/primitives/SceneButton.vue",
            "frontend/apps/web/scripts/professional_workflow_model_test.ts",
            "frontend/apps/web/scripts/workflow_reason_trigger_test.ts",
            "frontend/apps/web/scripts/workflow_disabled_reason_browser_test.mjs",
            "frontend/apps/web/scripts/form_contract_authority_browser_test.mjs",
            "docs/architecture/unified_page_contract_v2/examples/form_project.json",
            "scripts/verify/frontend_professional_workflow_guard.py",
            "scripts/verify/test_frontend_professional_workflow_guard.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn("verify.frontend.professional_workflow.unit", targets)
                self.assertNotIn("verify.frontend.native_form_action_presentation.browser", targets)
        self.assertIn("verify.frontend.playwright_vendor_coupling.guard", select_targets([
            "frontend/apps/web/scripts/form_contract_authority_browser_test.mjs",
        ]))

    def test_overlay_lifecycle_inputs_select_the_shared_primitive_guard(self) -> None:
        for path in (
            "frontend/apps/web/src/components/design-system/ScDialog.vue",
            "frontend/apps/web/src/components/design-system/ScDrawer.vue",
            "frontend/apps/web/src/composables/useModalLifecycle.ts",
            "frontend/apps/web/src/views/ActionView.vue",
            "frontend/apps/web/src/components/attachment/AttachmentViewer.vue",
            "frontend/apps/web/src/components/GlobalMessagePanel.vue",
            "frontend/apps/web/src/components/product-shell/ProductMobileNavigationDrawer.vue",
            "scripts/verify/frontend_overlay_lifecycle_guard.py",
            "scripts/verify/test_frontend_overlay_lifecycle_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.overlay_lifecycle.unit",
                    select_targets([path]),
                )

    def test_generic_form_and_relation_surfaces_select_static_owners_only(self) -> None:
        for path in (
            "frontend/apps/web/src/pages/contractForm/canonicalFormRenderer.ts",
            "frontend/apps/web/src/app/presentation/contractFormPresenter.ts",
            "frontend/apps/web/src/pages/contractForm/CanonicalFormNodeRenderer.vue",
            "frontend/apps/web/src/pages/contractForm/canonicalNativeFormBridge.ts",
            "frontend/apps/web/src/pages/contractForm/useRecordFormActions.ts",
            "frontend/apps/web/src/pages/contractForm/RelationSearchDialog.vue",
            "frontend/apps/web/src/components/template/FormSection.vue",
            "frontend/apps/web/src/components/template/formSection.types.ts",
            "frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn("verify.frontend.canonical_form_presenter.unit", targets)
                self.assertIn("verify.frontend.primitive_adapter.unit", targets)
                self.assertFalse(any("browser" in target for target in targets))

    def test_professional_workflow_unit_executes_interaction_browser(self) -> None:
        source = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        block = source.split("verify.frontend.professional_workflow.unit:", 1)[1].split(
            ".PHONY:", 1
        )[0]
        for script in ("workflow_disabled_reason_browser_test.mjs", "form_contract_authority_browser_test.mjs"):
            self.assertIn(f"node frontend/apps/web/scripts/{script}", block)

    def test_primitive_port_inputs_select_port_contract(self) -> None:
        source_targets = set(select_targets([
            "frontend/packages/ui/src/primitive-port/types.ts",
        ]))
        self.assertIn("verify.frontend.primitive_port.unit", source_targets)
        self.assertIn("verify.frontend.scene_primitive_adapter.unit", source_targets)
        self.assertTrue(set(BASE_FRONTEND_TARGETS).issubset(source_targets))

        for path in (
            "frontend/apps/web/scripts/primitive_port_runtime_test.ts",
            "frontend/apps/web/scripts/primitive_port_type_test.ts",
            "frontend/apps/web/tsconfig.primitive-port.json",
            "scripts/verify/frontend_primitive_port_guard.py",
            "scripts/verify/test_frontend_primitive_port_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.primitive_port.unit", select_targets([path]))

    def test_scene_primitive_adapter_inputs_select_real_component_contract(self) -> None:
        for path in (
            "frontend/apps/web/src/components/design-system/scene-adapter/ScSceneButton.vue",
            "frontend/apps/web/src/components/design-system/scene-adapter/buttonContract.ts",
            "frontend/apps/web/scripts/scene_primitive_adapter_test.mjs",
            "frontend/apps/web/scripts/scene_primitive_adapter_bundle.mjs",
            "frontend/apps/web/scripts/scene_primitive_text_controls_test.mjs",
            "frontend/apps/web/tsconfig.scene-primitive-adapter.json",
            "scripts/verify/frontend_scene_primitive_adapter_guard.py",
            "scripts/verify/test_frontend_scene_primitive_adapter_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.scene_primitive_adapter.unit",
                    select_targets([path]),
                )

    def test_scene_button_behavior_test_change_runs_real_browser_contract(self) -> None:
        targets = select_targets([
            "frontend/apps/web/scripts/scene_primitive_adapter_test.mjs",
        ])
        self.assertIn("verify.frontend.scene_primitive_adapter.unit", targets)
        self.assertIn("verify.frontend.scene_primitive_contract.behavior", targets)

    def test_scene_text_and_adapter_changes_run_real_browser_contract(self) -> None:
        for path in (
            "frontend/apps/web/src/components/design-system/scene-adapter/ScSceneInput.vue",
            "frontend/apps/web/scripts/scene_primitive_text_controls_test.mjs",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.scene_primitive_contract.behavior",
                    select_targets([path]),
                )

    def test_action_view_create_boundary_selects_its_executable_contract(self) -> None:
        for path in (
            "frontend/apps/web/src/views/ActionView.vue",
            "frontend/apps/web/src/app/runtime/actionViewInteractionRuntime.ts",
            "frontend/apps/web/scripts/action_view_collection_create_authority_test.ts",
            "scripts/verify/frontend_action_view_page_actions_guard.py",
            "scripts/verify/test_frontend_action_view_page_actions_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.action_view_page_actions.unit",
                    select_targets([path]),
                )

    def test_business_value_semantics_select_cross_page_executor(self) -> None:
        for path in (
            "frontend/apps/web/src/app/presentation/businessValuePresentation.ts",
            "frontend/apps/web/src/app/contracts/actionViewActivityContract.ts",
            "frontend/apps/web/src/app/runtimeTimeZone.ts",
            "frontend/apps/web/src/pages/KanbanPage.vue",
            "frontend/apps/web/src/components/page/blocks/BlockMetricRow.vue",
            "frontend/apps/web/src/components/professional-fields/ProfessionalBaseFieldControl.vue",
            "frontend/apps/web/scripts/duration_business_value_browser_test.mjs",
            "frontend/apps/web/scripts/list_surface_component_test.mjs",
            "frontend/apps/web/src/pages/contractForm/ContractFormNativeCanvas.vue",
            "frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue",
            "scripts/verify/frontend_business_semantics_guard.py",
            "addons/smart_core/utils/contract_governance_field_semantics.py",
            "scripts/verify/frontend_localized_display_contract_test.ts",
            "scripts/verify/frontend_collection_status_presentation.test.mjs",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.business_semantics.unit",
                    select_targets([path]),
                )
        shared_authority_targets = select_targets([
            "frontend/apps/web/src/app/presentation/businessValuePresentation.ts",
        ])
        for target in (
            "verify.frontend.professional_business_value.unit",
            "verify.frontend.canonical_form_presenter.unit",
            "verify.frontend.my_work_approval.guard",
            "verify.frontend.payment_settlement_introduce.amount.unit",
            "verify.frontend.hierarchical_worksheet.unit",
            "verify.frontend.action_surface_renderer_registry.unit",
            "verify.frontend.collection_view_semantics.unit",
            "verify.frontend.collection_kanban_record_card.unit",
            "verify.frontend.collection_row_cell.unit",
        ):
            with self.subTest(target=target):
                self.assertIn(target, shared_authority_targets)
        self.assertIn(
            "verify.frontend.boq_import_preview.unit",
            select_targets(["frontend/apps/web/src/app/presentation/boqImportPreview.ts"]),
        )

    def test_navigation_and_release_evidence_tools_select_their_units(self) -> None:
        self.assertEqual(
            select_targets(["config/frontend/authoritative_navigation.json"]),
            [
                "verify.frontend.navigation_policy.unit",
                "verify.frontend.navigation_shell.unit",
                "verify.frontend.release_tools.unit",
                "verify.frontend.role_surface_exposure_declaration.guard",
                "verify.role_capability_group_authority.unit",
            ],
        )
        for path in (
            "scripts/verify/frontend_navigation_audit.mjs",
            "scripts/verify/frontend_navigation_audit.test.mjs",
            "scripts/verify/frontend_release_navigation_policy_guard.py",
            "scripts/verify/test_frontend_release_navigation_policy_guard.py",
            "scripts/verify/frontend_release_audit.py",
            "scripts/verify/test_frontend_release_audit.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.navigation_policy.unit", "verify.frontend.release_tools.unit"],
                )
        for path in (
            "scripts/release/frontend_release_evidence.py",
            "scripts/verify/test_frontend_release_evidence_bundle.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.evidence_bundle.unit"],
                )

    def test_relational_action_primitives_run_for_each_guard_input(self) -> None:
        for path in (
            "scripts/verify/frontend_relational_action_primitives_guard.py",
            "scripts/verify/test_frontend_relational_action_primitives_guard.py",
            "frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue",
            "frontend/apps/web/src/components/template/One2ManyCellEditor.vue",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.relational_action_primitives.unit", select_targets([path]))

    def test_performance_measurement_decision_and_gate_inputs_are_owned(self) -> None:
        for path in (
            "scripts/verify/frontend_performance_decision.mjs",
            "scripts/verify/frontend_performance_decision.test.mjs",
            "config/frontend/release_performance_budgets_v1.json",
        ):
            with self.subTest(path=path):
                selected = select_targets([path])
                self.assertIn("verify.frontend.performance.decision.unit", selected)
                self.assertIn("verify.frontend.release_tools.unit", selected)
        for path in (
            "scripts/verify/frontend_performance_gate.sh",
            "scripts/verify/test_frontend_performance_gate.py",
        ):
            with self.subTest(path=path):
                selected = select_targets([path])
                self.assertIn("verify.frontend.performance.gate.unit", selected)
                self.assertNotIn("verify.frontend.release.unit", selected)

    def test_navigation_contract_compiler_selects_navigation_and_boundary(self) -> None:
        for path in (
            "addons/smart_core/delivery/navigation_contract_compiler.py",
            "addons/smart_core/handlers/system_init.py",
            "addons/smart_core/tests/test_navigation_contract_compiler.py",
            "addons/smart_core/tests/test_system_init_final_route_authority_static.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.backend.navigation_delivery.unit",
                        "verify.scenario.center_projection.guard",
                        "verify.system_init.menu_boundary.guard",
                    ] if path != "addons/smart_core/handlers/system_init.py" else [
                        "verify.backend.navigation_delivery.unit",
                        "verify.extension.runtime_context.orm",
                        "verify.frontend.system_init.contract.unit",
                        "verify.frontend.typecheck.strict",
                        "verify.intent.execution_boundary.guard",
                        "verify.platform.duty.contract.unit",
                        "verify.platform.multi_company.orm",
                        "verify.scenario.center_projection.guard",
                        "verify.smart_core.close_02.module_baseline",
                        "verify.system_init.contract.schema.guard",
                        "verify.system_init.menu_boundary.guard",
                        "verify.test.coverage.registry",
                    ],
                )

    def test_platform_duty_dependencies_select_contract(self) -> None:
        for path in (
            "addons/smart_core/core/platform_duty_contract.py",
            "addons/smart_core/core/system_init_identity_payload.py",
            "addons/smart_core/security/platform_admin.py",
            "addons/smart_core/controllers/platform_duty_controller.py",
            "addons/smart_core/controllers/platform_ops_controller.py",
            "addons/smart_core/delivery/effective_delivery_service.py",
            "addons/smart_core/handlers/system_init.py",
            "addons/smart_core/views/platform_company_access_views.xml",
            "addons/smart_core/data/sc_platform_namespace_seed.xml",
            "frontend/apps/web/src/components/platform-duty/dutyAction.ts",
            "frontend/apps/web/src/components/platform-duty/dutyAction.test.ts",
            "frontend/apps/web/src/components/platform-duty/PlatformDutyPanel.vue",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.platform.duty.contract.unit", select_targets([path]))

    def test_startup_smoke_selects_real_lifecycle_orm(self) -> None:
        self.assertEqual(select_targets(["addons/smart_core/tests/test_intent_smoke.py"]), [
            "verify.frontend.system_init.contract.unit",
            "verify.frontend.typecheck.strict",
            "verify.smart_core.intent_smoke.orm",
            "verify.system_init.contract.schema.guard",
            "verify.test.coverage.registry",
        ])

    def test_executable_contract_cases_select_catalog_validation(self) -> None:
        self.assertIn("verify.contract.catalog", select_targets(["docs/contract/cases.yml"]))

    def test_runtime_capability_catalog_selects_its_projection_unit(self) -> None:
        for path in (
            "addons/smart_core/delivery/runtime_capability_catalog.py",
            "addons/smart_core/tests/test_runtime_capability_catalog.py",
            "addons/smart_core/tests/test_backend_semantic_copy_supply.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.runtime_capability_catalog.unit"],
                )
        self.assertEqual(
            select_targets([
                "addons/smart_core/delivery/product_policy_catalog_sync_service.py"
            ]),
            [
                "verify.capability.identity_boundary.unit",
                "verify.runtime_capability_catalog.unit",
            ],
        )

    def test_platform_capability_explorer_selects_its_readonly_unit(self) -> None:
        for path in (
            "addons/smart_core/delivery/platform_capability_explorer.py",
            "addons/smart_core/delivery/platform_capability_scenarios.py",
            "addons/smart_core/data/platform_capability_scenarios_v1.json",
            "addons/smart_core/delivery/platform_catalog_action_contract.py",
            "addons/smart_core/handlers/platform_capability_explorer.py",
            "addons/smart_core/tests/test_platform_capability_explorer.py",
            "addons/smart_construction_core/services/platform_capability_explorer_contributions.py",
            "addons/smart_construction_core/tests/test_platform_capability_explorer_contributions.py",
            "scripts/verify/platform_capability_explorer_runtime_probe.py",
            "scripts/verify/test_platform_capability_explorer_runtime_probe.py",
            "scripts/ops/odoo_shell_exec.sh",
        ):
            with self.subTest(path=path):
                expected = {"verify.platform.capability_explorer.unit"}
                if path == "addons/smart_core/handlers/platform_capability_explorer.py":
                    expected.update({"verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard"})
                if path == "addons/smart_core/data/platform_capability_scenarios_v1.json":
                    expected.add("verify.extension.consumers.unit")
                self.assertEqual(select_targets([path]), sorted(expected))

    def test_intent_router_purity_guard_selects_extension_consumers(self) -> None:
        self.assertIn(
            "verify.extension.consumers.unit",
            select_targets(["scripts/verify/intent_router_purity_guard.py"]),
        )

    def test_v2_source_side_contract_carriers_select_assembler_chain(self) -> None:
        expected = [
            "verify.business_config.formal_list.unit",
            "verify.contract.entry_equivalence.guard",
            "verify.form_structure_authority_unification.unit",
            "verify.ui_contract.v2.revalidation.orm",
            "verify.unified_page_contract.v2.assembler",
        ]
        for path in (
            "addons/smart_core/app_config_engine/models/contract_mixin.py",
            "addons/smart_core/app_config_engine/services/contract_governance_filter.py",
            "addons/smart_core/app_config_engine/services/normalizer.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), expected)
        targets = select_targets([
            "addons/smart_construction_core/services/product_menu_source.py"
        ])
        self.assertTrue({
            "verify.capability.identity_boundary.unit",
            "verify.platform.capability_explorer.unit",
            "verify.product_center.policy.unit",
        } <= set(targets))
        self.assertIn(
            "verify.construction.policy_maps.unit",
            targets,
        )

    def test_collection_revalidation_tracks_real_import_dependencies(self) -> None:
        target = "verify.frontend.contract_v2_collection_revalidation.unit"
        for path in (
            "frontend/apps/web/src/app/contracts/v2/schema.ts",
            "frontend/apps/web/src/app/contracts/v2/store.ts",
            "frontend/apps/web/src/app/contracts/v2/clientCapabilities.ts",
            "frontend/apps/web/src/app/contracts/v2/carrierCapabilities.ts",
            "frontend/apps/web/src/app/contextEpoch.ts",
            "frontend/apps/web/src/api/intents.ts",
            "frontend/apps/web/src/api/modelContractProfile.ts",
            "frontend/apps/web/src/stores/session.ts",
        ):
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))

    def test_admin_close_management_surfaces_select_their_owning_families(self) -> None:
        for path in (
            "addons/smart_core/delivery/platform_management_action_contract.py",
            "addons/smart_core/delivery/release_operator_contract_registry.py",
            "addons/smart_core/delivery/release_operator_surface_service.py",
            "addons/smart_core/tests/test_release_operator_surface_copy_backend.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.admin_close_01.backend.unit"],
                )
        self.assertEqual(
            select_targets([
                "addons/smart_core/delivery/release_operator_read_model_service.py"
            ]),
            [
                "verify.admin_close_01.backend.unit",
                "verify.product_center.policy.unit",
            ],
        )

    def test_p0_user_navigation_preview_selects_its_owning_family(self) -> None:
        expected = [
            "verify.p0.user_navigation_preview.orm",
            "verify.p0.user_navigation_preview.runtime",
            "verify.p0.user_navigation_preview.unit",
        ]
        for path in (
            "addons/smart_core/tests/test_release_runtime_user_preview.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), expected)
        for path in (
            "addons/smart_construction_scene/handlers/scenario_activation.py",
            "addons/smart_construction_scene/services/tenant_scene_activation.py",
            "addons/smart_construction_scene/services/scenario_activation_catalog.py",
            "addons/smart_construction_scene/tests/test_admin_close_01_platform_to_enterprise.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.admin_close_01.runtime.orm",
                        "verify.daily.permission_truth.capability.orm",
                        *(["verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard"] if path == "addons/smart_construction_scene/handlers/scenario_activation.py" else []),
                        "verify.navigation.publication_consumers.unit",
                    ],
                )

    def test_native_scene_inventory_selects_its_evidence_unit(self) -> None:
        for path in (
            "scripts/audit/native_scene_inventory.py",
            "scripts/audit/test_native_scene_inventory.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.native_scene.inventory.unit"],
                )

    def test_docs_link_tooling_selects_docs_links(self) -> None:
        for path in (
            "scripts/verify/docs_links.py",
            "scripts/verify/test_docs_links.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.docs.links"],
                )

    def test_platform_capability_explorer_frontend_selects_its_consumer_unit(self) -> None:
        for path in (
            "frontend/apps/web/src/api/platformCapabilityExplorer.ts",
            "frontend/apps/web/src/app/platformCapabilityExplorerPresentation.ts",
            "frontend/apps/web/src/app/platformCapabilityExplorerRequestGate.ts",
            "frontend/apps/web/src/views/PlatformCapabilityExplorerView.vue",
            "frontend/apps/web/src/app/adminRouteAccess.ts",
            "frontend/apps/web/scripts/admin_route_access_test.ts",
            "frontend/apps/web/scripts/platform_capability_explorer_test.ts",
            "frontend/apps/web/scripts/platform_capability_explorer_browser.mjs",
            "frontend/apps/web/scripts/platform_capability_explorer_browser_support.mjs",
            "frontend/apps/web/scripts/platform_capability_explorer_browser_support_test.mjs",
        ):
            with self.subTest(path=path):
                expected = (
                    [
                        "verify.frontend.lint.src",
                        "verify.frontend.platform_capability_explorer.unit",
                        "verify.frontend.systemic.convergence.static",
                        "verify.frontend.typecheck.strict",
                    ]
                    if path.startswith("frontend/apps/web/src/")
                    else (["verify.frontend.lint.scripts"] if path.endswith(".ts") else [])
                    + ["verify.frontend.platform_capability_explorer.unit"]
                )
                self.assertEqual(
                    select_targets([path]),
                    expected,
                )

    def test_page_contract_builder_selects_contract_boundary_gates(self) -> None:
        self.assertEqual(
            select_targets(["addons/smart_core/core/page_contracts_builder.py"]),
            [
                "verify.frontend.page_contract_boundary.guard",
                "verify.p0_contract_producer.p0c.unit",
                "verify.page_contract.action_schema_semantics.guard",
            ],
        )
        self.assertEqual(
            select_targets(["scripts/verify/frontend_page_contract_boundary_guard.py"]),
            ["verify.frontend.page_contract_boundary.guard"],
        )

    def test_decision_authority_artifacts_select_their_unit(self) -> None:
        for path in (
            "scripts/verify/frontend_decision_authority.py",
            "scripts/verify/frontend_decision_authority_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.decision_authority.unit"],
                )

    def test_scene_shell_compiler_selects_its_navigation_unit(self) -> None:
        for path in (
            "addons/smart_core/delivery/scene_shell_compiler.py",
            "addons/smart_core/tests/test_scene_shell_compiler.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.scene.shell_compiler.unit"],
                )

    def test_scene_shell_frontend_contract_selects_its_consumer_unit(self) -> None:
        self.assertEqual(
            select_targets(["frontend/apps/web/src/app/resolvers/sceneRegistry.ts"]),
            [
                "verify.frontend.lint.src",
                "verify.frontend.scene_shell_contract.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )
        self.assertEqual(
            select_targets(["frontend/apps/web/scripts/scene_shell_contract_test.ts"]),
            ["verify.frontend.lint.scripts", "verify.frontend.scene_shell_contract.unit"],
        )

    def test_enterprise_configuration_consumer_tool_selects_its_unit_guard(self) -> None:
        for path in (
            "scripts/verify/local_dev_enterprise_configuration_consumer.mjs",
            "scripts/verify/local_dev_enterprise_configuration_consumer.sh",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.local.dev.enterprise_configuration.consumer.unit"],
                )
        makefile = (ROOT / "make/dev.mk").read_text(encoding="utf-8")
        wrapper = makefile.split(
            "verify.local.dev.enterprise_configuration.consumer:", 1
        )[1].split("\n\n", 1)[0]
        runner = makefile.split(
            "verify.local.dev.enterprise_configuration.consumer.run:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("local_dev_write_lease.sh", wrapper)
        self.assertIn("local.dev.write_lease.require", runner)
        self.assertIn("C02_RUNTIME_CANDIDATE_SHA", runner)
        self.assertIn("TEST_TOOL_GIT_HEAD", runner)
        self.assertIn('SCENARIO_ONLY="$(C02_SCENARIO_ONLY)"', runner)
        script = (
            ROOT / "scripts/verify/local_dev_enterprise_configuration_consumer.mjs"
        ).read_text(encoding="utf-8")
        self.assertIn("process.env.C02_SCENARIO_ONLY", script)
        self.assertIn("scenario_only", script)

    def test_initialization_consumer_contract_selects_both_consumers(self) -> None:
        self.assertEqual(
            set(select_targets([
                "scripts/verify/"
                "enterprise_initialization_consumer_contract.mjs",
            ])),
            {
                "verify.enterprise.reconstruction.unit",
                "verify.local.dev.enterprise_configuration.consumer.unit",
            },
        )

    def test_menu_metadata_batch_selects_its_executable_suite(self) -> None:
        self.assertEqual(select_targets(['scripts/verify/test_menu_metadata_batch.py']),
                         ['verify.product.menu.metadata_batch.unit'])
        self.assertIn('verify.product.menu.metadata_batch.unit',
                      select_targets(['addons/smart_core/delivery/menu_service.py']))

    def test_scenario_center_composition_selects_center_and_navigation_guards(self) -> None:
        self.assertEqual(
            select_targets([
                "addons/smart_construction_core/models/support/product_scenario.py"
            ]),
            [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.product_center.policy.orm",
                "verify.product_center.policy.unit",
                "verify.scenario.center_projection.guard",
            ],
        )
        expected_by_path = {
            "addons/smart_construction_core/services/scenario_surface_projection.py": [
                "verify.navigation.projection.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
            "scripts/verify/scenario_center_projection_guard.py": [
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
        }
        for path, expected in expected_by_path.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), expected)

    def test_project_scene_removal_inputs_select_navigation_consumers(self) -> None:
        expected = [
            "verify.daily.permission_truth.capability.orm",
            "verify.navigation.publication_consumers.unit",
            "verify.scenario.center_projection.guard",
        ]
        for path in (
            "addons/smart_construction_core/data/product_policy_menu_sync.xml",
            "addons/smart_construction_scene/bootstrap/register_scene_providers.py",
            "addons/smart_construction_scene/providers/project_intake_provider.py",
            "addons/smart_construction_scene/scenes/projects/projects.intake.scene.yaml",
        ):
            with self.subTest(path=path):
                if path.endswith("register_scene_providers.py"):
                    self.assertEqual(
                        select_targets([path]),
                        [
                            "verify.frontend.scene_entry_contract.unit",
                            "verify.navigation.publication_consumers.unit",
                            "verify.scene.provider.registry.guard",
                        ],
                    )
                else:
                    self.assertTrue(
                        set(expected) <= set(select_targets([path]))
                    )

    def test_moved_industry_orm_selects_both_owning_module_baselines(self):
        self.assertEqual(select_targets([
            "addons/smart_core/tests/test_um_p3_material_settlement_purchase_authority_orm.py",
            "addons/smart_construction_core/tests/test_um_p3_material_settlement_purchase_authority_orm.py",
        ]), ["verify.smart_construction_core.module_baseline", "verify.smart_core.close_02.module_baseline"])

    def test_scenario_center_migration_and_view_select_orm_and_center_guards(self) -> None:
        for path in (
            "addons/smart_construction_core/__manifest__.py",
            "addons/smart_construction_core/migrations/17.0.0.179/post-migrate.py",
            "addons/smart_construction_core/views/support/product_scenario_views.xml",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn(
                    "verify.scenario.center_projection.guard",
                    targets,
                )
                if path.endswith("__manifest__.py"):
                    self.assertTrue({
                        "verify.extension.lifecycle.orm",
                        "verify.smart_construction_core.module_baseline",
                    } <= set(targets))

    def test_backend_collection_inputs_select_only_offline_workflow_checks(self) -> None:
        for path in (
            "scripts/ci/backend_impact_plan.py",
            "scripts/ci/test_backend_impact_plan.py",
            "scripts/ci/backend_suite_plan.py",
            "scripts/ci/test_backend_suite_plan.py",
            "scripts/ci/backend_changed_test_coverage.py",
            "scripts/ci/test_backend_changed_test_coverage.py",
            "scripts/ci/backend_test_receipt.py",
            "scripts/ci/test_backend_test_receipt.py",
            "scripts/verify/backend_contract_fact_readback_probe.py",
            "scripts/verify/test_backend_contract_fact_readback_probe.py",
            "scripts/test/test.sh",
            "scripts/ci/enforce_complexity_baseline_lock.py",
            "scripts/ci/test_complexity_baseline_report.py",
            "docs/engineering_convergence/complexity_baseline_lock.json",
            "scripts/test/dependency_baseline.py",
            "scripts/test/test_dependency_baseline.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]),
                    (["verify.ci.backend_impact_plan.unit"] if path == "scripts/ci/test_backend_impact_plan.py" else [])
                    + ["verify.ci.workflow.contract"])
        for path in (
            "scripts/ci/backend_iteration_lanes.py",
            "scripts/ci/test_backend_iteration_lanes.py",
            "scripts/ci/test_backend_test_suite_dispatch_contract.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), [
                    "verify.ci.workflow.contract",
                ])

    def test_build_and_test_isolation_select_existing_tool_owners(self):
        for path in ("Dockerfile", "requirements-odoo.txt"):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.ci.workflow.contract"],
                )
        self.assertEqual(select_targets(["docker-compose.test-isolation.yml"]), [
            "verify.ci.workflow.contract", "verify.local.development_lifecycle.unit",
        ])

    def test_backend_workflow_selects_security_before_final_delivery(self) -> None:
        self.assertEqual(select_targets([".github/workflows/backend_test_suite.yml"]), [
            "verify.ci.workflow.contract", "verify.github_actions.security",
        ])

    def test_frontend_cleanup_selects_workflow_contract(self) -> None:
        self.assertEqual(
            select_targets(["scripts/ci/self_hosted_runner_cleanup.sh"]),
            ["verify.ci.workflow.contract"],
        )

    def test_required_pr_workflows_select_contract_and_security_checks(self) -> None:
        for path in (
            ".github/workflows/frontend_release_gate.yml",
            ".github/workflows/merge_policy_gate.yml",
            ".github/workflows/professional_quality_gate.yml",
            ".github/workflows/public_guard.yml",
            ".github/workflows/release_candidate_gate.yml",
            "scripts/ci/scheduled_validation.py",
            "scripts/ci/select_authoritative_workflow_run.py",
            "scripts/ci/test_select_authoritative_workflow_run.py",
            "scripts/ci/test_self_hosted_runner_cleanup.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), [
                    "verify.ci.scheduled_gates",
                    "verify.ci.workflow.contract",
                ])

    def test_release_condition_inputs_select_ci_and_scheduled_contracts(self) -> None:
        for path in (
            "scripts/ci/release_condition.py",
            "scripts/ci/test_release_condition.py",
            "scripts/ci/test_release_candidate_gate.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), [
                    "verify.ci.scheduled_gates",
                    "verify.ci.workflow.contract",
                ])

    def test_acceptance_login_route_inputs_select_scheduled_gates(self) -> None:
        for path in (
            "scripts/common/frontend_release_ci_identity.sh",
            "scripts/verify/frontend_release_ci_guard.py",
            "scripts/verify/test_frontend_release_ci_guard.py",
            "scripts/verify/test_frontend_release_ci_identity.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.ci.scheduled_gates"])
        self.assertEqual(
            select_targets(["scripts/dev/frontend_acceptance_operation_entry.sh"]),
            ["verify.ci.scheduled_gates", "verify.frontend.standard_preview.unit"],
        )

    def test_main_full_release_dispatch_selects_its_unit_and_scheduled_gate(self) -> None:
        for path in (
            "scripts/ci/main_full_release_dispatch.py",
            "scripts/ci/test_main_full_release_dispatch.py",
            "scripts/ci/main_full_release_evidence.py",
            "scripts/ci/test_main_full_release_evidence.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.ci.scheduled_gates"],
                )

    def test_current_static_guard_consumers_select_their_owning_checks(self) -> None:
        page_header_paths = (
            "scripts/verify/frontend_product_page_header_guard.py",
            "scripts/verify/test_frontend_product_page_header_guard.py",
        )
        for path in page_header_paths:
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.product_page_header.unit"],
                )
        for path in (
            "frontend/apps/web/src/router/index.ts",
            "frontend/apps/web/src/views/MyWorkView.vue",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.product_page_header.unit",
                    select_targets([path]),
                )
                self.assertIn("verify.frontend.lint.src", select_targets([path]))
                self.assertIn("verify.frontend.typecheck.strict", select_targets([path]))

        for route_path in (
            "frontend/apps/web/src/pages/ContractFormRoute.vue",
            "frontend/apps/web/src/pages/contractFormRouteLoader.ts",
        ):
            with self.subTest(route_path=route_path):
                self.assertIn("verify.frontend.delivery_hardening.guard", select_targets([route_path]))
                self.assertIn("verify.frontend.startup_performance.unit", select_targets([route_path]))

        delivery_paths = (
            "scripts/verify/frontend_delivery_hardening_guard.py",
            "scripts/verify/test_frontend_delivery_hardening_guard.py",
        )
        for path in delivery_paths:
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.delivery_hardening.guard",
                    select_targets([path]),
                )
        for path in (
            "frontend/apps/web/src/App.vue",
            "frontend/apps/web/src/app/activityPageCacheIdentity.ts",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.delivery_hardening.guard",
                    select_targets([path]),
                )
                self.assertIn("verify.frontend.lint.src", select_targets([path]))
                self.assertIn("verify.frontend.typecheck.strict", select_targets([path]))

        self.assertEqual(
            select_targets(["scripts/verify/unified_page_contract_v2_assembler_guard.py"]),
            ["verify.unified_page_contract.v2.assembler"],
        )
        self.assertEqual(
            select_targets([
                "scripts/verify/test_unified_page_contract_v2_assembler_guard.py"
            ]),
            ["verify.unified_page_contract.v2.assembler"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/unified_page_contract_v2_guard_inventory.py"]),
            ["verify.unified_page_contract.v2.guard_inventory"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/test_unified_page_contract_v2_guard_inventory.py"]),
            ["verify.unified_page_contract.v2.guard_inventory"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/system_init_contract_closure_guard.py"]),
            ["verify.system_init.contract.closure.guard"],
        )
        runtime_route_targets = select_targets([
            "addons/smart_core/delivery/runtime_route_authority.py",
        ])
        self.assertIn("verify.product.entry_publication.unit", runtime_route_targets)
        self.assertIn(
            "verify.smart_core.principal_group_request_scope.orm",
            runtime_route_targets,
        )
        self.assertIn(
            "verify.unified_page_contract.v2.assembler",
            select_targets(["addons/smart_core/core/unified_page_contract_v2_assembler.py"]),
        )
        self.assertEqual(
            select_targets(["scripts/test/frontend_acceptance_db_ensure.sh"]),
            ["verify.frontend.acceptance.db_preparation.unit"],
        )
        self.assertEqual(
            select_targets(["scripts/db/create.sh"]),
            ["verify.frontend.acceptance.db_preparation.unit"],
        )

    def test_test_coverage_registry_audit_selects_its_executable_check(self) -> None:
        for path in (
            "scripts/verify/test_coverage_registry.yaml",
            "scripts/verify/test_test_coverage_registry_audit.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.test.coverage.registry"],
                )

    def test_native_action_view_set_paths_select_their_runtime_and_contract_l2(self) -> None:
        expected = {
            "verify.native_action.view_set.unit",
            "verify.native_action.view_set.orm",
            "verify.unified_page_contract.v2.assembler",
            "verify.contract.entry_equivalence.guard",
        }
        for path in (
            "addons/smart_core/core/native_action_view_set.py",
            "addons/smart_core/app_config_engine/services/resolvers/action_resolver.py",
            "addons/smart_core/handlers/ui_contract_preview.py",
            "addons/smart_core/tests/test_native_action_view_set_integration.py",
            "scripts/verify/test_native_action_view_set.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(set(select_targets([path])), expected | ({"verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard"} if path == "addons/smart_core/handlers/ui_contract_preview.py" else set()))

    def test_contract_governance_loader_paths_select_the_architecture_suite(self) -> None:
        self.assertEqual(
            set(select_targets(["addons/smart_core/utils/contract_governance.py"])),
            {
                "verify.contract.architecture.suite",
                "verify.unified_page_contract.v2.assembler",
            },
        )
        for path in (
            "addons/smart_core/utils/contract_governance.py",
            "addons/smart_core/utils/contract_governance_form_render.py",
            "docs/engineering_convergence/ui_contract_v2_responsibility_map.md",
            "scripts/verify/contract_governance_form_render_split_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.contract.architecture.suite",
                        "verify.unified_page_contract.v2.assembler",
                    ],
                )

    def test_responsibility_guard_tool_has_its_own_static_target(self):
        self.assertEqual(select_targets(['scripts/verify/ui_contract_v2_responsibility_map_guard.py']),
                         ['verify.ui_contract_v2.responsibility.guard'])

    def test_native_action_search_view_paths_select_their_runtime_and_contract_l2(self) -> None:
        expected = {
            "verify.native_action.search_view.unit",
            "verify.native_action.search_view.orm",
            "verify.unified_page_contract.v2.assembler",
            "verify.contract.entry_equivalence.guard",
        }
        for path in (
            "addons/smart_core/core/native_action_search_view.py",
            "addons/smart_core/app_config_engine/models/app_search_config.py",
            "addons/smart_core/app_config_engine/models/app_view_config.py",
            "addons/smart_core/tests/test_native_action_search_view_integration.py",
            "scripts/verify/test_native_action_search_view.py",
        ):
            with self.subTest(path=path):
                self.assertLessEqual(expected, set(select_targets([path])))

    def test_native_relation_search_selects_existing_api_boundaries(self) -> None:
        target = "verify.smart_core.api_data_list_boundaries.unit"
        for path in (
            "addons/smart_core/core/native_relation_context.py",
            "addons/smart_core/core/native_relation_search.py",
            "addons/smart_core/core/relation_action_authority.py",
            "addons/smart_core/handlers/api_data.py",
            "addons/smart_core/handlers/ui_contract_v2.py",
            "addons/smart_core/handlers/ui_contract_v2_authority.py",
            "addons/smart_core/tests/test_api_data_list_param_boundaries.py",
        ):
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))
        self.assertNotIn(target, select_targets(["frontend/apps/web/src/components/action/HierarchicalWorksheet.vue"]))

    def test_native_action_contract_paths_select_atomic_backend_and_frontend_l2(self) -> None:
        backend_expected = {
            "verify.native_action.contract.unit",
            "verify.native_action.contract.orm",
            "verify.unified_page_contract.v2.assembler",
        }
        for path in (
            "addons/smart_core/core/native_action_contract.py",
            "addons/smart_core/app_config_engine/utils/payload.py",
            "addons/smart_core/handlers/ui_contract.py",
            "addons/smart_core/tests/test_native_action_contract_integration.py",
            "scripts/verify/test_native_action_contract.py",
        ):
            with self.subTest(path=path):
                self.assertLessEqual(backend_expected, set(select_targets([path])))
        for path in (
            "frontend/apps/web/src/app/contracts/actionViewSurfaceContract.ts",
            "frontend/apps/web/src/app/action_runtime/useActionViewModeRuntime.ts",
            "frontend/apps/web/scripts/collection_view_semantics_test.ts",
        ):
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.frontend.contract_record_action_state.unit", targets)
                self.assertIn("verify.frontend.collection_view_semantics.unit", targets)
        self.assertEqual(
            select_targets(["scripts/verify/backend_contract_lifecycle_authority_guard.py"]),
            ["verify.backend.contract_lifecycle.authority"],
        )
        for path in (
            "config/ci/owned_logic_validation_baseline_v1.json",
            "config/ci/owned_logic_responsibility_v1.json",
            "scripts/ci/owned_logic_validation_plan.py",
            "scripts/ci/test_owned_logic_validation.py",
            "scripts/ci/test_owned_logic_validation_plan.py",
            "scripts/ops/owned_logic_validation.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.owned_logic_validation.unit"],
                )
        self.assertEqual(
            select_targets(["make/dev_test.mk"]),
            ["verify.frontend.dev.incremental.unit"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/test_backend_contract_lifecycle_authority_guard.py"]),
            ["verify.backend.contract_lifecycle.authority"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/unified_page_contract_v2_intent_guard.py"]),
            ["verify.unified_page_contract.v2.intent"],
        )
        for path in (
            "frontend/apps/mobile/src/pages/contract/index.vue",
            "frontend/apps/mobile/src/pages/contract/intentFailure.ts",
            "frontend/apps/mobile/src/pages/contract/attachmentTimeline.ts",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.unified_page_contract.v2.intent", select_targets([path]))
        self.assertIn("verify.frontend.collection_field_action.unit", select_targets([
            "frontend/apps/web/src/app/action_runtime/useActionViewCollectionFieldRuntime.ts",
        ]))
        self.assertEqual(
            select_targets(["scripts/verify/unified_page_contract_v2_web_consumer_guard.py"]),
            ["verify.unified_page_contract.v2.web_consumer"],
        )

    def test_native_occurrence_paths_select_producer_and_decoder_gates(self) -> None:
        expected = {
            "verify.native_occurrence.contract.unit",
            "verify.native_occurrence.contract.orm",
            "verify.unified_page_contract.v2.assembler",
        }
        for path in (
            "addons/smart_core/core/native_view_occurrence.py",
            "addons/smart_core/tests/test_native_occurrence_contract_integration.py",
            "scripts/verify/test_native_occurrence_contract.py",
        ):
            with self.subTest(path=path):
                self.assertLessEqual(expected, set(select_targets([path])))

    def test_contract_retirement_manifest_selects_zero_residue_guard(self) -> None:
        self.assertEqual(
            select_targets(["config/contract/page_contract_v1_retirement_manifest.json"]),
            ["verify.contract.page_v1_zero_residue.guard"],
        )
        self.assertEqual(
            select_targets(["scripts/verify/web_contract_v2_frontend_architecture_guard.py"]),
            ["verify.unified_page_contract.v2.web_architecture"],
        )

    def test_action_semantics_backend_paths_select_existing_executors(self) -> None:
        self.assertIn(
            "verify.frontend.contract_header_action.unit",
            select_targets([
                "addons/smart_construction_core/services/financial_workspace_contract.py",
                "addons/smart_construction_core/tests/test_p1_payment_request_capability.py",
            ]),
        )
        for path in (
            "addons/smart_core/core/unified_page_contract_v2_assembler.py",
            "addons/smart_core/tests/test_unified_page_contract_v2_mobile_compact.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                for target in (
                    "verify.unified_page_contract.v2.assembler",
                    "verify.unified_page_contract.v2.action",
                    "verify.unified_page_contract.v2.status",
                    "verify.unified_page_contract.v2.runtime",
                ):
                    self.assertIn(target, targets)
        self.assertEqual(
            select_targets([
                "addons/smart_core/tests/test_execute_button_server_action_boundaries.py",
            ]),
            ["verify.approval.contract_closure.orm", "verify.execute_button.authority.unit"],
        )

    def test_fidelity_target_selects_actual_inputs_without_historical_handler_hashes(self):
        from scripts.verify.contract_fidelity_plan_guard import UNIT_INPUTS
        target = "verify.frontend.contract_fidelity.plan.unit"
        for path in UNIT_INPUTS:
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))
        for path in ("addons/smart_core/handlers/file_download.py", "addons/smart_core/handlers/ui_contract_v2.py",
                     "addons/smart_core/security/intent_permission.py"):
            with self.subTest(path=path):
                selected = select_targets([path])
                self.assertNotIn(target, selected)
                self.assertTrue(selected, "runtime inputs still require their real owning tests")

    def test_stable_projection_all_declared_read_inputs_select_guard(self):
        import re
        target = "verify.unified_page_contract.v2.stable_projection"
        guards = ("scripts/verify/frontend_v2_policy_projection_guard.py",
                  "scripts/verify/ui_contract_v2_contract_boundary_guard.py")
        paths = set(guards) | {"scripts/verify/test_frontend_v2_policy_projection_guard.py"}
        for guard_path in guards:
            paths.update(re.findall(r'ROOT / "([^"]+)"', (ROOT / guard_path).read_text()))
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(target, select_targets([path]))
        self.assertNotIn(target, select_targets(["docs/ops/unrelated_note.md"]))
        self.assertNotIn(target, select_targets(["frontend/apps/web/src/components/Unrelated.vue"]))

    def test_contract_visibility_proof_inputs_select_their_executors(self) -> None:
        self.assertEqual(
            select_targets([
                "frontend/apps/web/src/app/contracts/v2/schema.ts",
                "frontend/apps/web/src/app/contracts/v2/types.ts",
            ]),
            [
                "verify.contract.polymorphic_reference.integration",
                "verify.contract.relation_active_actions.integration",
                "verify.frontend.canonical_form_presenter.unit",
                "verify.frontend.contract_fidelity.plan.unit",
                "verify.frontend.contract_record_action_state.unit",
                "verify.frontend.contract_v2_collection_revalidation.unit",
                "verify.frontend.contract_v2_occurrence_authority.unit",
                "verify.frontend.contract_v2_runtime_policy.unit",
                "verify.frontend.lint.src",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.unified_page_contract.v2.assembler",
                "verify.unified_page_contract.v2.stable_projection",
            ],
        )
        for path in (
            "docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json",
            "docs/architecture/unified_page_contract_v2/examples/form_project.json",
            "addons/smart_core/core/contract_lifecycle.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.backend.contract_lifecycle.authority"]
                    + (["verify.frontend.contract_fidelity.plan.unit"] if path.endswith("examples/form_project.json") else [])
                    + ["verify.frontend.contract_v2_render_authority.unit"]
                    + (["verify.frontend.professional_workflow.unit"] if path.endswith("examples/form_project.json") else [])
                    + ["verify.unified_page_contract.v2.schema"]
                    + (["verify.unified_page_contract.v2.stable_projection"]
                         if path.endswith("unified_page_contract_v2.schema.json") else []),
                )
        for path in (
            "scripts/verify/contract_v2_render_authority_matrix.py",
            "docs/frontend_productization/rendering-detail/contract-v2-render-authority-matrix-v1.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.contract_v2_render_authority.unit"],
                )
        self.assertEqual(
            select_targets(["scripts/verify/frontend_contract_record_action_state.test.mjs"]),
            ["verify.frontend.contract_record_action_state.unit"],
        )
        for path in (
            "scripts/verify/unified_page_contract_v2_schema_guard.py",
            "scripts/verify/test_unified_page_contract_v2_schema_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.unified_page_contract.v2.schema"],
                )
        for path in (
            "scripts/verify/native_view_workflow_action_coverage_guard.py",
            "scripts/verify/test_native_view_workflow_action_coverage_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.native_view.workflow_action_coverage"],
                )
        self.assertEqual(
            select_targets(["scripts/verify/frontend_authenticated_intent.mjs"]),
            [
                "verify.frontend.delivery_hardening.guard",
                "verify.frontend.standard_preview.unit",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/views/core/settlement_views.xml"]),
            ["verify.frontend.delivery_hardening.guard"],
        )
        for path in (
            "scripts/verify/frontend_delivery_hardening_browser.mjs",
            "scripts/verify/frontend_delivery_hardening_runtime_ids.py",
            "scripts/verify/test_frontend_delivery_hardening_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    sorted([
                        "verify.frontend.delivery_hardening.guard",
                        "verify.frontend.release_tools.unit",
                        "verify.frontend.standard_preview.unit",
                    ] + (["verify.frontend.playwright_vendor_coupling.guard"] if path.endswith(".mjs") else [])),
                )
        self.assertEqual(
            select_targets(["scripts/verify/contract_form_runtime_state_protocol_guard.py"]),
            ["verify.contract.architecture.suite"],
        )
        for path in (
            "addons/smart_construction_core/__init__.py",
            "addons/smart_construction_scene/services/capability_scene_targets.py",
            "addons/smart_core/core/capability_provider.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.daily.permission_truth.capability.orm", "verify.extension.lifecycle.orm",
                     "verify.smart_construction_core.module_baseline"]
                    if path.endswith("__init__.py") else ["verify.daily.permission_truth.capability.orm"],
                )
        self.assertEqual(
            select_targets(["addons/smart_core/utils/extension_hooks.py"]),
            [
                "verify.daily.permission_truth.capability.orm",
                "verify.extension.hook_authority.orm",
                "verify.extension.hook_contracts.unit",
                "verify.extension.hook_resolver.unit",
                "verify.extension.native_alignment.orm",
                "verify.smart_core.file_download.unit",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/core_extension.py"]),
            [
                "verify.frontend.collection_row_action_identity.unit",
                "verify.native_view.workflow_action_coverage",
                "verify.navigation.publication_consumers.unit",
                "verify.unified_page_contract.v2.assembler",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/services/capability_registry.py"]),
            [
                "verify.business_capability.authorization.orm",
                "verify.business_capability.authorization.unit",
                "verify.capability.identity_boundary.unit",
                "verify.daily.permission_truth.capability.orm",
                "verify.smart_construction_core.module_baseline",
            ],
        )
        for path in (
            "addons/smart_construction_scene/models/product_policy.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.daily.permission_truth.capability.orm",
                        "verify.navigation.publication_consumers.unit",
                    ],
                )
        self.assertEqual(
            select_targets([
                "addons/smart_construction_scene/tests/test_tenant_scene_activation.py",
            ]),
            [
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
                "verify.test.coverage.registry",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/models/support/product_scenario.py"]),
            [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.product_center.policy.orm",
                "verify.product_center.policy.unit",
                "verify.scenario.center_projection.guard",
            ],
        )
        self.assertEqual(
            select_targets([
                "addons/smart_construction_scene/tests/test_company_route_scope_cache.py",
            ]),
            ["verify.scene.company_route_scope_cache.orm"],
        )
        targets = select_targets([
            "addons/smart_construction_core/data/product_menu_source.json",
        ])
        self.assertTrue({
            "verify.frontend.navigation_policy.unit",
            "verify.frontend.role_surface_exposure_declaration.guard",
            "verify.role_capability_group_authority.unit",
            "verify.role_surface.landing.contract.unit",
            "verify.workflow_action_semantics.guard",
        } <= set(targets))
        self.assertIn(
            "verify.construction.policy_maps.unit",
            targets,
        )
        for path in (
            "scripts/verify/frontend_acceptance_login_probe.py",
            "scripts/verify/test_frontend_acceptance_login_probe.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.acceptance_login_probe.unit"],
                )
        self.assertEqual(
            select_targets(["scripts/ci/personal_data_false_positives.json"]),
            [
                "repository.clean_history.candidate",
                "security.personal_data_scan",
                "verify.repository.clean_history.unit",
            ],
        )
        for path in (
            "scripts/verify/frontend_v2_policy_projection_guard.py",
            "scripts/verify/test_frontend_v2_policy_projection_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.form_structure_authority_unification.unit",
                     "verify.unified_page_contract.v2.stable_projection"],
                )

    def test_workbench_guard_maps_to_its_existing_executor(self) -> None:
        targets = incremental.select_iteration_targets(
            ["scripts/verify/product_workbench_wave1_guard.py"],
        )
        self.assertIn("verify.product.workbench.wave1.guard", targets)

    def test_backend_security_guard_selects_its_own_tests(self) -> None:
        for path in ("scripts/verify/github_actions_security_guard.py",
                     "scripts/verify/test_github_actions_security_guard.py"):
            self.assertEqual(select_targets([path]), ["verify.github_actions.security"])

    def test_backend_authority_closure_guard_selects_its_own_unit(self) -> None:
        for path in (
            "scripts/verify/backend_authority_closure_guard.py",
            "scripts/verify/test_backend_authority_closure_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.backend.authority_closure.unit"],
                )

    def test_approval_contract_inputs_select_backend_and_frontend_owners(self) -> None:
        self.assertEqual(
            set(select_targets([
                "addons/smart_construction_core/services/review_work_item_service.py",
            ])),
            {
                "verify.general_contract.review_authority.unit",
                "verify.approval.contract_closure.orm",
            },
        )
        frontend_targets = set(select_targets([
            "frontend/apps/web/src/pages/contractForm/contractActionPresentation.ts",
        ]))
        self.assertTrue({
                "verify.frontend.approval_contract.closure.unit",
                "verify.frontend.contract_header_action.unit",
                "verify.frontend.canonical_form_presenter.unit",
                "verify.frontend.lint.src",
                "verify.frontend.typecheck.strict",
        } <= frontend_targets)

    def test_retired_handler_deletions_require_native_execution_proof(self):
        for name in ("payment_request_approval", "payment_request_execute", "boq_line_patch"):
            targets = select_targets([f"addons/smart_construction_core/handlers/{name}.py"])
            self.assertIn("verify.native_business.execution.orm", targets)
            self.assertIn("verify.intent.execution_boundary.guard", targets)

    def test_owner_domain_behavior_selects_its_own_module(self):
        for path in ("handlers/owner_payment_request.py", "services/capability_registry_owner.py",
                     "tests/test_core_extension_contract.py"):
            targets = select_targets(["addons/smart_owner_core/" + path])
            self.assertIn("verify.smart_owner_core.extension_module_baseline", targets)
            self.assertNotIn("verify.smart_construction_core.module_baseline", targets)

    def test_file_download_authority_and_consumed_scope_helpers_select_real_tests(self):
        for relative in ("handlers/file_download.py", "tests/test_file_download_authorization.py"):
            self.assertIn("verify.smart_core.file_download.orm", select_targets(["addons/smart_core/" + relative]))
        for relative in ("handlers/file_download.py", "tests/test_file_download_locator_policy.py",
                         "core/project_context.py", "core/request_params.py", "utils/extension_hooks.py"):
            self.assertIn("verify.smart_core.file_download.unit", select_targets(["addons/smart_core/" + relative]))

    def test_company_authority_guard_and_tests_share_the_same_owner(self):
        for filename in ("platform_company_access_manifest_guard.py", "test_platform_company_access_manifest_guard.py"):
            self.assertIn("verify.platform_company_access_manifest.guard",
                          select_targets(["scripts/verify/" + filename]))

    def test_retired_app_entries_select_live_navigation_and_retirement_guard(self):
        for name in ("app_catalog", "app_nav", "app_open"):
            targets = set(select_targets([f"addons/smart_construction_core/handlers/{name}.py"]))
            self.assertIn("verify.backend.navigation_delivery.unit", targets)
            self.assertIn("verify.backend.app_entry.retirement.guard", targets)
        for name in ("test_app_shell_boundaries", "test_admin_predicate_split"):
            self.assertIn("verify.backend.navigation_delivery.unit", select_targets([
                f"addons/smart_core/tests/{name}.py",
            ]))
        self.assertNotIn("verify.backend.app_entry.retirement.guard", select_targets([
            "docs/architecture/backend_execution_chain_convergence_v1.md",
        ]))

    def test_startup_release_summary_selects_producer_and_preview_consumers(self):
        targets = set(select_targets([
            "addons/smart_core/core/platform_release_gate_summary.py",
        ]))

        self.assertIn("verify.backend.navigation_delivery.unit", targets)
        self.assertIn("verify.p0.user_navigation_preview.unit", targets)
        self.assertIn("verify.p0.user_navigation_preview.orm", targets)
        self.assertIn("verify.p0.user_navigation_preview.runtime", targets)

    def test_transaction_outcome_consumers_select_behavioral_checks(self):
        cases = {
            "addons/smart_core/core/http_result_policy.py": {
                "verify.extension.consumers.unit",
                "verify.intent_group.authorization.unit",
                "verify.local.dev.runtime.performance.unit",
            },
            "addons/smart_core/controllers/intent_dispatcher.py": {
                "verify.intent_group.authorization.unit",
                "verify.local.dev.runtime.performance.unit",
            },
            "addons/smart_core/core/intent_router.py": {
                "verify.extension.consumers.unit",
                "verify.local.dev.runtime.performance.unit",
            },
        }
        for path, required in cases.items():
            with self.subTest(path=path):
                self.assertTrue(required <= set(select_targets([path])))
        self.assertNotIn("verify.local.dev.runtime.performance.unit", select_targets([
            "docs/architecture/backend_execution_chain_convergence_v1.md",
        ]))

    def test_operation_policy_and_bootstrap_select_runtime_owners(self):
        for path in ("core/intent_operation_policy.py", "tests/test_intent_operation_policy.py",
                     "tests/test_http_result_policy.py"):
            self.assertIn("verify.intent_group.authorization.unit",
                          select_targets(["addons/smart_core/" + path]))
        self.assertIn("verify.extension.runtime_context.orm",
                      select_targets(["addons/smart_core/handlers/session_bootstrap.py"]))
        self.assertNotIn("verify.extension.runtime_context.orm",
                         select_targets(["docs/architecture/backend_execution_chain_convergence_v1.md"]))

    def test_authorization_boundary_paths_select_their_owning_checks(self) -> None:
        for name in ("load_metadata", "load_view", "meta_describe"):
            self.assertIn("verify.intent_group.authorization.unit",
                          select_targets([f"addons/smart_core/handlers/{name}.py"]))
        self.assertEqual(
            select_targets(["addons/smart_core/security/intent_authorization.py"]),
            [
                "verify.extension.consumers.unit",
                "verify.intent_group.authorization.unit",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_core/handlers/permission_check.py"]),
            ["verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard", "verify.permission_check.availability.unit"],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/models/core/payment_request.py"]),
            ["verify.native_view.workflow_action_coverage", "verify.payment.approval_state_machine.unit",
             "verify.payment.authorization_boundary.orm", "verify.payment.work_projection.orm"],
        )

    def test_capability_identity_paths_select_their_owning_check(self) -> None:
        for path in (
            "scripts/verify/test_capability_identity_boundary.py",
            "addons/smart_core/delivery/capability_service.py",
            "addons/smart_construction_core/services/product_capability_admission.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.capability.identity_boundary.unit"],
                )
        targets = select_targets([
            "addons/smart_construction_core/services/product_menu_source.py"
        ])
        self.assertTrue({
            "verify.capability.identity_boundary.unit",
            "verify.platform.capability_explorer.unit",
            "verify.product_center.policy.unit",
        } <= set(targets))
        self.assertIn(
            "verify.construction.policy_maps.unit",
            targets,
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/services/capability_registry.py"]),
            [
                "verify.business_capability.authorization.orm",
                "verify.business_capability.authorization.unit",
                "verify.capability.identity_boundary.unit",
                "verify.daily.permission_truth.capability.orm",
                "verify.smart_construction_core.module_baseline",
            ],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/tests/test_capability_registry_service.py"]),
            [
                "verify.business_capability.authorization.orm",
                "verify.business_capability.authorization.unit",
                "verify.capability.identity_boundary.orm",
                "verify.daily.permission_truth.capability.orm",
                "verify.smart_construction_core.module_baseline",
            ],
        )
        targets = select_targets([
            "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json"
        ])
        self.assertTrue({
            "verify.frontend.navigation_policy.unit",
            "verify.frontend.role_surface_exposure_declaration.guard",
            "verify.product.menu.contract_v1.guard",
            "verify.product_center.policy.unit",
            "verify.role_capability_group_authority.unit",
            "verify.role_surface.landing.contract.unit",
            "verify.unified_page_contract.v2.stable_projection",
            "verify.workflow_action_semantics.guard",
        } <= set(targets))
        self.assertIn(
            "verify.construction.policy_maps.unit",
            targets,
        )

    def test_operation_entry_paths_select_navigation_and_role_surface(self) -> None:
        for path in (
            "addons/smart_construction_core/security/sc_role_entry_groups.xml",
            "addons/smart_construction_core/security/sc_discover_entry_groups.xml",
            "addons/smart_construction_core/data/menu_action_group_parity.xml",
            "addons/smart_construction_core/data/menu_entry_group_rebinding.json",
            "addons/smart_construction_core/data/menu_entry_group_rebinding.xml",
            "addons/smart_construction_core/security/action_groups_patch.xml",
            "addons/smart_construction_core/security/sc_entry_groups.xml",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.frontend.navigation_shell.unit",
                        "verify.role_capability_group_authority.unit",
                        "verify.role_surface.landing.contract.unit",
                    ],
                )
        for path in (
            "docs/product/frontend_business_entry_acceptance_v1.csv",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.frontend.business_entry.matrix.universe",
                        "verify.role_capability_group_authority.unit",
                    ],
                )

    def test_payment_scene_provider_selects_provider_and_navigation_checks(self) -> None:
        self.assertEqual(
            select_targets([
                "addons/smart_construction_scene/providers/payment_entry_workbench_provider.py"
            ]),
            [
                "verify.frontend.scene_entry_contract.unit",
                "verify.navigation.publication_consumers.unit",
                "verify.scene.provider.registry.guard",
            ],
        )

    def test_administration_wave_paths_select_their_release_guard(self) -> None:
        for path in (
            "addons/smart_construction_core/views/menu_product_administration_wave1.xml",
            "addons/smart_construction_core/views/core/office_admin_document_views.xml",
            "addons/smart_construction_core/views/menu_product_contract_completion_v1.xml",
            "addons/smart_construction_core/security/ir.model.access.csv",
            "addons/smart_construction_core/security/sc_record_rules.xml",
            "addons/smart_construction_core/__manifest__.py",
            "scripts/verify/product_administration_center_wave1_guard.py",
            "scripts/verify/test_product_administration_center_wave1_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.product.administration_center.wave1.guard",
                    select_targets([path]),
                )

    def test_scene_publication_paths_select_their_owning_check(self) -> None:
        for path in (
            "addons/smart_construction_core/models/support/scene_orchestration.py",
            "addons/smart_construction_core/tests/test_scene_publish_usage_backend.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.scene.publication_authority.orm"],
                )

    def test_page_finalize_paths_select_their_owning_check(self) -> None:
        for path in (
            "addons/smart_construction_core/data/view_orchestration_form_section_contract_data.xml",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.page.finalize.authority.orm"],
                )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/core_extension.py"]),
            [
                "verify.frontend.collection_row_action_identity.unit",
                "verify.native_view.workflow_action_coverage",
                "verify.navigation.publication_consumers.unit",
                "verify.unified_page_contract.v2.assembler",
            ],
        )
        self.assertEqual(
            select_targets([
                "addons/smart_construction_core/tests/test_core_extension_v2_finalize.py"
            ]),
            [
                "verify.page.finalize.authority.orm",
                "verify.page.project_finalize.authority.orm",
                "verify.unified_page_contract.v2.assembler",
            ],
        )

    def test_unknown_backend_tool_stays_unmapped(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            print_plan(["scripts/ci/unknown_backend_collector.py"])
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertTrue(payload["manualNonZeroL2Required"])
        self.assertEqual(payload["targets"], [])
        self.assertFalse(payload["candidateEvidence"])
        self.assertFalse(payload["testsRun"])

    def test_collection_aggregate_guard_inputs_select_their_own_unit(self) -> None:
        for path in (
            "scripts/verify/frontend_collection_aggregate_footer_guard.py",
            "scripts/verify/test_frontend_collection_aggregate_footer_guard.py",
        ):
            self.assertEqual(
                select_targets([path]),
                ["verify.frontend.collection_aggregate_footer.unit"],
            )

    def test_backend_mapping_does_not_mask_unknown_frontend_input(self) -> None:
        paths = ["scripts/ci/backend_test_receipt.py",
                 "frontend/apps/web/src/newFeature.ts"]
        expected = sorted({
            "verify.ci.workflow.contract",
            FALLBACK_TARGET,
            *FRONTEND_SOURCE_TARGETS,
        })
        self.assertEqual(select_targets(paths), expected)
        self.assertEqual(select_targets(list(reversed(paths))), expected)

    def test_mixed_known_frontend_and_backend_keeps_both_scopes(self) -> None:
        frontend = "frontend/apps/web/src/views/LoginView.vue"
        backend = "scripts/ci/backend_test_receipt.py"
        self.assertEqual(select_targets([frontend, backend]),
                         sorted(set(select_targets([frontend]) + select_targets([backend]))))

    def test_known_frontend_mapping_does_not_mask_another_unknown_path(self) -> None:
        known = "frontend/apps/web/src/views/LoginView.vue"
        self.assertIn(FALLBACK_TARGET, select_targets([
            known, "frontend/apps/web/src/newFeature.ts",
        ]))

    def test_auth_entry_changes_select_only_auth_surface_checks(self) -> None:
        targets = select_targets(["frontend/apps/web/src/views/LoginView.vue"])
        self.assertEqual(
            targets,
            [
                "verify.frontend.auth_credential.guard",
                "verify.frontend.auth_surface.guard",
                "verify.frontend.lint.src",
                "verify.frontend.page_pattern_reference_parity.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )

    def test_activation_and_recovery_changes_share_auth_surface_checks(self) -> None:
        for path in (
            "frontend/apps/web/src/views/AccountActivationView.vue",
            "frontend/apps/web/src/views/PasswordRecoveryView.vue",
        ):
            self.assertEqual(
                select_targets([path]),
                [
                    "verify.frontend.auth_credential.guard",
                    "verify.frontend.auth_surface.guard",
                    "verify.frontend.lint.src",
                    "verify.frontend.page_pattern_reference_parity.unit",
                    "verify.frontend.systemic.convergence.static",
                    "verify.frontend.typecheck.strict",
                ],
            )

    def test_related_changes_are_merged_and_deduplicated(self) -> None:
        targets = select_targets(
            [
                "frontend/apps/web/src/layouts/AppShell.vue",
                "frontend/apps/web/src/layouts/AppShell.css",
                "frontend/apps/web/src/components/design-system/ScCard.vue",
            ]
        )
        self.assertEqual(targets.count("verify.frontend.page_pattern_reference_parity.unit"), 1)
        self.assertIn("verify.frontend.navigation_shell.unit", targets)
        self.assertIn("verify.frontend.primitive_adapter.unit", targets)
        for path in (
            "frontend/apps/web/src/components/MenuTree.vue",
            "frontend/apps/web/src/components/product-shell/ProductSideNavigation.vue",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.frontend.navigation_shell.unit",
                    select_targets([path]),
                )

    def test_scene_route_change_recommends_scene_entry_contract(self) -> None:
        # The scene runtime is cached by <KeepAlive> and its route ownership rule
        # must be re-verified whenever the view or the rule module changes.
        scene_route_targets = select_targets(["frontend/apps/web/src/pages/ContractPageRoute.vue"])
        self.assertIn("verify.frontend.scene_entry_contract.unit", scene_route_targets)
        self.assertIn("verify.frontend.route_query.unit", scene_route_targets)
        self.assertEqual(
            select_targets(["frontend/apps/web/src/app/sceneEntryContract.ts"]),
            [
                "verify.frontend.lint.src",
                "verify.frontend.navigation_shell.unit",
                "verify.frontend.route_query.unit",
                "verify.frontend.scene_entry_contract.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )
        self.assertEqual(
            select_targets([
                "addons/smart_core/tests/test_scene_provider_target_identity_merge.py",
            ]),
            [
                "verify.frontend.navigation_shell.unit",
                "verify.frontend.scene_entry_contract.unit",
            ],
        )

    def test_size_ratcheted_files_route_to_the_size_guard(self) -> None:
        # A file with a size ratchet can only be caught by style_system.guard.
        # If the ratchet is extended without extending the routing, the file
        # silently falls back to typecheck and can grow past its limit again.
        ratcheted = [path.relative_to(Path(__file__).resolve().parents[2]).as_posix() for path in SIZE_LIMITS]
        ratcheted += [
            f"frontend/apps/web/src/pages/contractForm/{name}"
            for name in RECORD_RUNTIME_SIZE_LIMITS
        ]
        self.assertTrue(ratcheted)
        for path in ratcheted:
            with self.subTest(path=path):
                self.assertIn("verify.frontend.style_system.guard", select_targets([path]))

    def test_live_scene_and_readonly_block_paths_select_their_authority_checks(self) -> None:
        scene_targets = select_targets(["frontend/apps/web/src/app/contracts/v2/pageEntry.ts"])
        self.assertIn("verify.frontend.scene_entry_contract.unit", scene_targets)
        self.assertIn("verify.frontend.contract_projection_authority.unit", scene_targets)
        chart = "verify.frontend.chart_dataset.unit"
        boq = "verify.frontend.boq_import_preview.unit"
        for path, expected in (
            ("app/readonlyBlockRequest.ts", {chart, boq}),
            ("api/chartFetch.ts", {chart}),
            ("api/boqImportPreview.ts", {boq}),
            ("components/page/blocks/BlockChartDataset.vue", {chart}),
            ("components/page/blocks/BlockBoqImportPreview.vue", {boq}),
        ):
            with self.subTest(path=path):
                targets = select_targets([f"frontend/apps/web/src/{path}"])
                self.assertIn("verify.frontend.contract_projection_authority.unit", targets)
                self.assertEqual({chart, boq}.intersection(targets), expected)

    def test_contract_basis_ledger_and_guard_changes_route_to_the_contract_gate(self) -> None:
        # The ledger and its guard are the direct inputs of the contract-basis
        # behavioural lock. A change to either one that falls through as
        # "unmapped" leaves the completeness gap to be found only at delivery
        # freeze time, so both must route to the contract gate explicitly.
        for path in (
            "docs/architecture/frontend_contract_basis_ledger.json",
            "scripts/verify/frontend_contract_basis_guard.py",
            "scripts/verify/test_frontend_contract_basis_guard.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn("verify.frontend.contract_basis.unit", targets)
                self.assertIn("verify.frontend.contract_basis.enforce", targets)

    def test_guard_registry_inputs_route_to_the_registry_audit(self) -> None:
        for path in (
            "scripts/verify/registry.yaml",
            "scripts/verify/guard_registry_audit.py",
            "scripts/verify/test_guard_registry_audit.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.guard.registry"])

    def test_change_impact_inventory_inputs_route_to_their_audit_unit(self) -> None:
        for path in (
            "scripts/audit/generate_change_impact_verification_inventory.py",
            "scripts/audit/test_generate_change_impact_verification_inventory.py",
            "make/help.mk",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.change_impact.acceptance",
                        "verify.change_impact.verification.unit",
                    ],
                )

    def test_change_impact_planner_inputs_route_to_the_planner_unit(self) -> None:
        for path in (
            "scripts/ops/change_impact_planner.py",
            "scripts/ops/change_impact_graph.py",
            "scripts/ops/change_impact_evidence.py",
            "scripts/ops/change_impact_acceptance.py",
            "scripts/ops/test_change_impact_planner.py",
            "scripts/ops/test_change_impact_graph.py",
            "scripts/ops/test_change_impact_evidence.py",
            "scripts/ops/test_validation_plan.py",
            "scripts/ops/typescript_change_facts.mjs",
            "scripts/ops/validation_plan.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.change_impact.acceptance",
                        "verify.change_impact.plan.unit",
                        "verify.validation.plan.unit",
                    ],
                )

    def test_contract_handler_chain_routes_to_its_backend_unit_suites(self) -> None:
        # The v2 contract handler chain is asserted by backend unit suites.  It
        # must not fall through as "unmapped": on 2026-10-10 the chain was edited
        # while only frontend targets ran, so a runtime NameError in
        # `project_form_structure_surfaces` broke every served form contract
        # before this route existed.
        for path in (
            "addons/smart_core/handlers/ui_contract_v2.py",
            "addons/smart_core/handlers/ui_contract_v2_projection.py",
            "addons/smart_core/core/form_structure_authority.py",
            "addons/smart_core/core/native_view_projection.py",
            "addons/smart_core/core/unified_page_contract_v2_modifier_dependencies.py",
            "addons/smart_core/app_config_engine/models/app_view_config.py",
            "addons/smart_core/app_config_engine/services/assemblers/page_assembler.py",
            "addons/smart_core/tests/test_odoo_native_alignment_boundaries.py",
            "scripts/verify/contract_v2_entry_equivalence_guard.py",
            "scripts/verify/test_contract_v2_entry_equivalence_guard.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                if path.endswith("/ui_contract_v2.py"):
                    self.assertEqual(
                        targets,
                        [
                            "verify.frontend.product_language.guard",
                            "verify.node_component_validation.unit",
                            "verify.scene.declaration.ownership.unit",
                            "verify.smart_core.api_data_list_boundaries.unit",
                            "verify.unified_page_contract.v2.assembler",
                            "verify.unified_page_contract.v2.stable_projection",
                        ],
                    )
                    continue
                self.assertIn("verify.business_config.formal_list.unit", targets)
                self.assertIn("verify.unified_page_contract.v2.assembler", targets)
                self.assertIn("verify.contract.entry_equivalence.guard", targets)
                self.assertIn("verify.form_structure_authority_unification.unit", targets)
                if path.endswith("/assemblers/page_assembler.py"):
                    self.assertIn("verify.native_action.family.orm", targets)

    def test_contract_runtime_carriers_route_to_their_own_executors(self) -> None:
        expected = {
            "addons/smart_construction_core/core_extension_project_layout.py": [
                "verify.unified_page_contract.v2.assembler",
            ],
            "addons/smart_core/core/record_error_proof.py": [
                "verify.record_error_proof.unit",
            ],
            "addons/smart_core/tests/test_record_error_proof.py": [
                "verify.record_error_proof.unit",
            ],
            "addons/smart_core/core/unified_page_contract_v2_client.py": [
                "verify.unified_page_contract.v2.client",
            ],
            "scripts/verify/unified_page_contract_v2_client_guard.py": [
                "verify.unified_page_contract.v2.client",
            ],
            "addons/smart_core/core/unified_page_contract_v2_runtime.py": [
                "verify.unified_page_contract.v2.runtime",
                "verify.unified_page_contract.v2.stable_projection",
            ],
            "addons/smart_core/tests/test_unified_page_contract_v2_runtime.py": [
                "verify.unified_page_contract.v2.runtime",
            ],
            "scripts/verify/unified_page_contract_v2_runtime_guard.py": [
                "verify.unified_page_contract.v2.runtime",
            ],
        }
        for path, targets in expected.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), targets)

    def test_retired_compatibility_tool_maps_to_the_current_contract_plan(self) -> None:
        for path in (
            "addons/smart_core/core/contract_version_compatibility.py",
            "scripts/verify/test_contract_version_compatibility.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.contract_fidelity.plan.unit"],
                )

    def test_configuration_permission_sources_select_owning_validation(self) -> None:
        for path in (
            "addons/smart_construction_core/data/runtime_user_defaults.xml",
            "addons/smart_construction_core/models/support/organization_department.py",
            "addons/smart_construction_core/models/support/runtime_user_management.py",
            "addons/smart_construction_core/security/runtime_user_permission_groups.xml",
            "addons/smart_construction_core/views/support/organization_department_views.xml",
            "addons/smart_construction_core/views/support/runtime_user_management_views.xml",
        ):
            with self.subTest(path=path):
                selected = select_targets([path])
                self.assertIn("verify.runtime_user_management.orm", selected)
                self.assertIn("verify.smart_construction_core.module_baseline", selected)
        for path in ("addons/smart_construction_core/security/ir.model.access.csv",
                     "addons/smart_construction_core/security/contract_settlement_capability_bridge.xml"):
            self.assertIn("verify.role_capability_group_authority.unit", select_targets([path]))
        for path in ("addons/smart_core/handlers/api_data.py",
                     "addons/smart_core/models/res_users_group_authority.py"):
            self.assertIn("verify.smart_core.close_02.module_baseline", select_targets([path]))

    def test_shared_group_parser_selects_all_reachability_consumers(self) -> None:
        self.assertTrue({
            "verify.role_capability_group_authority.unit",
            "verify.role_surface.landing.contract.unit",
            "verify.frontend.role_surface_exposure_declaration.guard",
            "verify.frontend.delivery_hardening.guard",
        }.issubset(select_targets(["scripts/verify/role_capability_group_authority_guard.py"])))

    def test_platform_company_policy_selects_native_and_credential_regressions(self):
        for path in (
            'addons/smart_core/models/ir_rule_company_authorization.py',
            'addons/smart_core/security/platform_company_access.py',
            'addons/smart_core/handlers/system_init.py',
            'addons/smart_core/models/subscription.py',
            'addons/smart_core/security/auth.py',
        ):
            with self.subTest(path=path):
                self.assertIn('verify.platform.multi_company.orm', select_targets([path]))
                self.assertIn('verify.smart_core.close_02.module_baseline', select_targets([path]))

    def test_native_role_and_personnel_changes_select_their_orm_owners(self) -> None:
        self.assertEqual(
            select_targets(["addons/smart_core/security/group_assignment.py"]),
            [
                "verify.group_authority.sources.orm",
                "verify.runtime_user_management.orm",
                "verify.system.permission_role.assignment.unit",
            ],
        )
        self.assertEqual(
            select_targets([
                "addons/smart_construction_core/tests/test_runtime_user_management.py",
            ]),
            ["verify.runtime_user_management.orm"],
        )
        self.assertEqual(
            select_targets(["addons/smart_construction_core/tests/test_product_job.py"]),
            ["verify.product_job.orm"],
        )

    def test_low_code_workbench_context_paths_select_behavior_owners(self) -> None:
        workbench_paths = (
            "frontend/apps/web/src/app/contextEpoch.ts",
            "frontend/apps/web/src/views/BusinessConfigSurfaceView.vue",
            "frontend/apps/web/src/views/businessConfigSurface/BusinessConfigEditorPanels.vue",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigEditorIntent.ts",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigProductExperience.ts",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigPublishLifecycle.ts",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigRemediationLifecycle.ts",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigScopeLifecycle.ts",
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigVersions.ts",
            "frontend/apps/web/scripts/business_config_context_race_test.mjs",
            "scripts/verify/low_code_publish_boundary_guard.mjs",
        )
        for path in workbench_paths:
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.business_config.unit", targets)
                self.assertFalse(any(".orm" in target for target in targets))

        approval_targets = set(select_targets([
            "frontend/apps/web/src/views/businessConfigSurface/useBusinessConfigApprovalEditor.ts",
            "frontend/apps/web/scripts/business_config_approval_target_test.mjs",
        ]))
        self.assertEqual(
            approval_targets,
            {
                "verify.business_config.approval_targets.unit",
                *FRONTEND_SOURCE_TARGETS,
            },
        )
        shared_context_targets = set(select_targets([
            "frontend/apps/web/src/app/contextEpoch.ts",
        ]))
        self.assertIn("verify.business_config.unit", shared_context_targets)
        self.assertIn("verify.business_config.approval_targets.unit", shared_context_targets)

    def test_enterprise_initialization_diagnosis_routes_to_navigation_consumers(self) -> None:
        for path in (
            "addons/smart_construction_core/services/enterprise_initialization_diagnosis.py",
            "addons/smart_construction_scene/models/enterprise_initialization_diagnosis.py",
            "addons/smart_construction_core/tests/test_enterprise_setup_native_contracts.py",
            "scripts/ops/test_scene_internal_action_authority.py",
        ):
            with self.subTest(path=path):
                targets = set(select_targets([path]))
                self.assertIn("verify.navigation.publication_consumers.unit", targets)
                self.assertFalse(any(".orm" in target for target in targets))

    def test_controlled_feedback_chain_routes_to_unit_and_orm_owners(self) -> None:
        for path in (
            "addons/smart_core/core/native_advisory.py",
            "addons/smart_core/core/draft_feedback.py",
            "addons/smart_core/core/node_component_validation.py",
            "addons/smart_core/tests/test_native_advisory.py",
            "addons/smart_construction_core/tests/test_conditioned_processing_feedback.py",
            "addons/smart_construction_core/tests/test_company_project_refund_feedback.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn("verify.native_advisory.unit", targets)
                self.assertIn("verify.node_component_validation.unit", targets)
                self.assertIn(
                    "verify.local.dev.conditioned.feedback.orm",
                    targets,
                )
        self.assertEqual(
            select_targets([
                "addons/smart_core/tests/test_node_component_validation.py",
            ]),
            [
                "verify.node_component_validation.unit",
                "verify.test.coverage.registry",
            ],
        )

    def test_presentation_vocabulary_change_routes_to_the_parity_guard(self) -> None:
        # The projection publishes declared presentation tokens and the renderer
        # implements them.  Editing either side (or the parity guard) must route to
        # the guard that proves every accepted token has a renderer rule; on
        # 2026-10-10 the renderer implemented none of the vocabulary while the
        # projection published it, and the region collapsed on the served contract.
        for path in (
            "frontend/apps/web/src/components/template/NativeFormTreeRenderer.vue",
            "addons/smart_core/handlers/ui_contract_v2_projection.py",
            "scripts/verify/form_container_presentation_consumption_guard.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.form_container_presentation.guard",
                    select_targets([path]),
                )

    def test_customer_identity_boundary_change_routes_to_its_guards(self) -> None:
        # The product tree may not carry a customer identity; the governed duty
        # binding under ops_root replaces it. The customer side of that boundary
        # was last found at the frozen candidate, after the whole batch had been
        # reviewed, so editing any file that decides the boundary routes to the
        # boundary guard and the resolver's own unit target instead.
        for path in (
            "config/ops/daily_runtime_database_duties.v1.json",
            "config/ops/daily_runtime_duty_stack.env",
            "config/ops/daily_runtime_duty_stack.yml",
            "scripts/ops/daily_runtime_duty_identity.py",
            "scripts/ops/daily_runtime_database_duty.py",
            "scripts/ops/daily_runtime_tenant_topology_inventory.py",
            "scripts/ops/daily_runtime_tenant_addons_deliver.py",
            "scripts/ops/daily_runtime_tenant_recovery_contract_v1.json",
            "scripts/ops/test_daily_runtime_duty_identity.py",
            "scripts/verify/tenant_product_payload_boundary_guard.py",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                self.assertIn("verify.tenant.product_payload_boundary", targets)
                self.assertIn("verify.daily.runtime.duty.identity.unit", targets)

    def test_production_frontend_delivery_config_routes_to_topology_guard(self) -> None:
        self.assertEqual(
            select_targets(["config/nginx/conf.d/production-candidate.conf"]),
            ["verify.environment.topology.guard"],
        )

    def test_planner_change_routes_to_the_planner_behaviour_lock(self) -> None:
        # The planner code, its lock and the makefile that defines the target
        # names are one contract. Without this route a renamed target turns
        # "reuse the smallest affected check" into a hard make failure.
        for path in (
            "scripts/verify/frontend_dev_incremental.py",
            "scripts/verify/test_frontend_dev_incremental.py",
            "make/frontend.mk",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.dev.incremental.unit"],
                )

    def test_agent_run_context_change_routes_to_its_own_unit(self) -> None:
        for path in (
            "scripts/ops/agent_run_context.py",
            "scripts/verify/test_agent_run_context.py",
            "scripts/ops/generated_evidence_paths.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.agent.resume.unit",
                    select_targets([path]),
                )

    def test_scenario_composition_paths_keep_their_responsibility_targets(self) -> None:
        expected = {
            "addons/smart_construction_core/migrations/17.0.0.182/post-migrate.py": [
                "verify.capability.identity_boundary.orm",
            ],
            "addons/smart_construction_core/migrations/17.0.0.183/post-migrate.py": [
                "verify.smart_construction_core.close_03.preview_promotion.orm",
            ],
            "addons/smart_construction_core/migrations/17.0.0.189/post-migrate.py": [
                "verify.smart_construction_core.close_03.preview_promotion.orm",
            ],
            "addons/smart_construction_core/core_extension_hook_facts.py": [
                "verify.business_config.unit",
                "verify.frontend.navigation_shell.unit",
                "verify.role_surface.landing.contract.unit",
            ],
            "addons/smart_core/handlers/menu_configuration.py": [
                "verify.business_config.unit",
                "verify.extension.runtime_context.orm", "verify.intent.execution_boundary.guard",
                "verify.frontend.navigation_shell.unit",
            ],
            "addons/smart_construction_core/tests/test_locked_menu_policy_initialization.py": [
                "verify.capability.identity_boundary.orm",
                "verify.product_center.policy.orm",
                "verify.product_center.policy.unit",
                "verify.smart_construction_core.close_03.preview_promotion.orm",
            ],
            "addons/smart_construction_core/services/contract_governance_overrides.py": [
                "verify.intake_autosave.contract.unit",
                "verify.project_intake.contract_governance.unit",
            ],
            "addons/smart_construction_core/tests/test_project_intake_contract_governance.py": [
                "verify.intake_autosave.contract.unit",
                "verify.project_intake.contract_governance.unit",
            ],
            "addons/smart_construction_core/tests/test_project_initiation_native_lowcode.py": [
                "verify.project_intake.contract_governance.unit",
            ],
            "scripts/verify/close_03_intake_autosave_samples.mjs": [
                "verify.backend.close_03.intake_autosave.samples",
            ],
            "scripts/verify/close_03_intake_autosave_samples_validate.py": [
                "verify.backend.close_03.intake_autosave.samples",
            ],
            "scripts/verify/close_03_project_intake_browser.mjs": [
                "verify.frontend.playwright_vendor_coupling.guard",
                "verify.intake_autosave.contract.unit",
            ],
            "scripts/verify/local_dev_native_projection_audit.py": [
                "verify.local.dev.native_projection.audit.unit",
            ],
            "scripts/verify/product_menu_contract_v1_guard.py": [
                "verify.product.menu.contract_v1.guard",
            ],
            "scripts/verify/test_product_menu_contract_v1_guard.py": [
                "verify.product.menu.contract_v1.guard",
            ],
            "addons/smart_construction_core/views/menu_product_navigation_v2.xml": [
                "verify.product.menu.runtime_closeout.guard",
            ],
            "config/ops/local-platform-empty-addons/.gitkeep": [
                "verify.local.development_lifecycle.unit",
            ],
            "config/product_menu_release_manifest_v2.json": [
                "verify.product.menu.contract_v1.guard",
                "verify.product.primary_center.baseline.guard",
            ],
            "scripts/verify/product_menu_release_manifest_v2_guard.py": [
                "verify.product.menu.contract_v1.guard",
                "verify.product.primary_center.baseline.guard",
            ],
            "scripts/verify/product_primary_center_baseline_guard.py": [
                "verify.product.primary_center.baseline.guard",
            ],
            "scripts/verify/product_primary_center_candidate_guard.py": [
                "verify.product.primary_center.candidate.guard",
            ],
            "scripts/verify/scenario_seed_runtime_readback.py": [
                "verify.nav01.native_authority.unit",
            ],
            "scripts/verify/fact_layer_authority_guard.py": [
                "verify.nav01.native_authority.unit",
            ],
            "config/product_scenario_organization_v1.json": [
                "verify.acceptance.evolution.binding.unit",
                "verify.native_business.declarations.guard",
                "verify.product.scenario.organization.unit",
                "verify.semantic.registry.lint",
            ],
            "addons/smart_construction_core/views/menu_product_configuration_wave1.xml": [
                "verify.navigation.publication_consumers.unit",
                "verify.product.configuration_center.wave1.guard",
                "verify.product.menu.contract_v1.guard",
            ],
            "scripts/audit/build_scenario_product_organization.py": [
                "verify.product.scenario.organization.unit",
            ],
            "scripts/audit/test_build_scenario_product_organization.py": [
                "verify.product.scenario.organization.unit",
            ],
            "scripts/ops/test_promote_product_ten_center_policy.py": [
                "verify.product.menu.contract_v1.guard",
            ],
            "addons/smart_construction_acceptance_fixture/tests/test_scenario_navigation_maintenance.py": [
                "verify.daily_dev.acceptance_fixture.unit",
            ],
            "addons/smart_construction_core/data/product_scenario_seed.xml": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
            "addons/smart_construction_core/data/scenario_product_surface.json": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
            "addons/smart_construction_core/migrations/17.0.0.180/pre-migrate.py": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
                "verify.smart_construction_core.migration_compatibility.orm",
            ],
            "addons/smart_construction_core/migrations/17.0.0.181/pre-migrate.py": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
                "verify.smart_construction_core.migration_compatibility.orm",
            ],
            "addons/smart_construction_core/tests/test_scenario_direct_entry_initialization.py": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
                "verify.smart_construction_core.migration_compatibility.orm",
            ],
            "addons/smart_construction_core/security/sc_capability_groups.xml": [
                "verify.frontend.navigation_policy.unit",
                "verify.frontend.role_surface_exposure_declaration.guard",
                "verify.role_capability_group_authority.unit",
                "verify.role_surface.landing.contract.unit",
                "verify.workflow_action_semantics.guard",
            ],
            "addons/smart_construction_core/core_extension_actor_roles.py": [
                "verify.frontend.navigation_policy.unit",
                "verify.frontend.role_surface_exposure_declaration.guard",
                "verify.role_capability_group_authority.unit",
                "verify.role_surface.landing.contract.unit",
                "verify.workflow_action_semantics.guard",
            ],
            "addons/smart_construction_scene/services/business_scene_enablement.py": [
                "verify.daily.permission_truth.capability.orm",
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
            "addons/smart_core/core/navigation_entry_target.py": [
                "verify.backend.navigation_delivery.unit",
                "verify.scenario.center_projection.guard",
                "verify.system_init.menu_boundary.guard",
            ],
            "addons/smart_core/delivery/native_config_menu_projection.py": [
                "verify.backend.navigation_delivery.unit",
                "verify.scenario.center_projection.guard",
                "verify.system_init.menu_boundary.guard",
            ],
            "addons/smart_core/tests/test_entry_publication_authority.py": [
                "verify.product.entry_publication.unit",
                "verify.smart_core.principal_group_request_scope.orm",
            ],
            "addons/smart_core/tests/test_platform_admin_duty_contract.py": [
                "verify.platform.duty.contract.unit",
            ],
            "addons/smart_construction_scene/tests/test_scene_registry_yaml_asset_merge.py": [
                "verify.navigation.publication_consumers.unit",
            ],
            "config/product_menu_contract_v1.json": [
                "verify.acceptance.evolution.binding.unit",
                "verify.native_business.declarations.guard",
                "verify.product.menu.contract_v1.guard",
                "verify.product.scenario.organization.unit",
                "verify.product_center.policy.unit",
                "verify.semantic.registry.lint",
            ],
            "scripts/verify/scene_fact_data_boundary_guard.py": [
                "verify.navigation.publication_consumers.unit",
                "verify.scenario.center_projection.guard",
            ],
        }
        for path, targets in expected.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), sorted(targets))

    def test_project_evidence_summary_routes_only_to_dashboard_contract(self) -> None:
        for path in (
            "addons/smart_construction_core/services/__init__.py",
            "addons/smart_construction_core/services/project_dashboard_service.py",
            "addons/smart_construction_core/services/project_evidence_summary_service.py",
            "addons/smart_construction_core/tests/__init__.py",
            "addons/smart_construction_core/tests/test_project_evidence_summary_service.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.project.dashboard.contract"],
                )
        for path in (
            "scripts/verify/project_dashboard_contract_snapshot_export.py",
            "scripts/verify/project_dashboard_snapshot_freshness_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.project.dashboard.snapshot"],
                )

    def test_retired_composite_dashboard_guards_route_to_registry_checks(self) -> None:
        names = (
            "project_management_contract_guard.py",
            "project_dashboard_assembly_guard.py",
            "project_dashboard_block_payload_guard.py",
            "project_dashboard_block_schema_guard.py",
            "project_dashboard_intent_guard.py",
            "project_dashboard_metric_semantics_guard.py",
            "project_dashboard_project_id_order_guard.py",
            "project_dashboard_runtime_chain_guard.py",
        )
        for path in (
            *(f"scripts/verify/{name}" for name in names),
            *(f"scripts/verify/retired/{name}" for name in names),
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.guard.registry",
                        "verify.test.coverage.registry",
                    ],
                )

    def test_release_probe_change_selects_the_fixture_consumer(self) -> None:
        self.assertCountEqual(
            select_targets(["scripts/ops/dev_acceptance_release_probe.py"]),
            [
                "verify.daily_dev.acceptance_fixture.unit",
                "verify.frontend.acceptance.environment.guard",
            ],
        )

    def test_governed_make_lane_change_routes_to_the_iteration_policy_guard(self) -> None:
        # The baseline iteration policy guard declares which targets each
        # governed make lane must still provide. A lane edit therefore has to be
        # validated by that guard; without this route the lane was reported as
        # an unmapped path whose L2 target could only be picked by hand.
        for path in (
            "make/runtime_ops.mk",
            "make/dev.mk",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.baseline.iteration.execution.policy",
                        "verify.frontend.standard_preview.unit",
                    ]
                    if path == "make/runtime_ops.mk"
                    else ["verify.baseline.iteration.execution.policy"],
                )
        self.assertEqual(
            select_targets([
                "scripts/dev/frontend_release_acceptance_database.sh",
            ]),
            ["verify.frontend.standard_preview.unit"],
        )
        self.assertEqual(
            select_targets(["make/ci.mk"]),
            [
                "verify.baseline.iteration.execution.policy",
                "verify.frontend.dev.incremental.unit",
            ],
        )
        self.assertEqual(
            select_targets(["scripts/verify/frontend_static_release_audit.py"]),
            ["verify.ci.workflow.contract"],
        )

    def test_published_face_target_projection_routes_to_its_daily_guard(self) -> None:
        for path in (
            "addons/smart_core/delivery/edition_release_snapshot_service.py",
            "addons/smart_core/tests/test_release_preflight_target_validation.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.daily.published_face.target.unit",
                        *(
                            ["verify.product_center.policy.unit"]
                            if path.endswith("edition_release_snapshot_service.py")
                            else []
                        ),
                    ],
                )
        self.assertEqual(
            select_targets(["make/guards.mk"]),
            ["verify.guard.registry"],
        )
        for path in (
            "addons/smart_core/delivery/menu_service.py",
            "addons/smart_core/tests/test_delivery_menu_entry_target.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.backend.navigation_delivery.unit", *(["verify.product.menu.metadata_batch.unit"] if path.endswith("/menu_service.py") else []), "verify.workspace.entry_authority.orm"],
                )

    def test_native_scene_identity_test_selects_navigation_checks(self):
        self.assertEqual(select_targets(["addons/smart_core/tests/test_navigation_entry_target.py"]), [
            "verify.backend.navigation_delivery.unit", "verify.scenario.center_projection.guard",
            "verify.system_init.menu_boundary.guard",
        ])

    def test_startup_payload_projection_selects_navigation_checks(self):
        for path in ("addons/smart_core/core/system_init_payload_builder.py", "addons/smart_core/tests/test_system_init_payload_builder_semantics.py"):
            self.assertEqual(select_targets([path]), ["verify.backend.navigation_delivery.unit", "verify.scenario.center_projection.guard", "verify.system_init.menu_boundary.guard"])

    def test_workspace_authority_tests_select_their_orm(self):
        for path in (
            "addons/smart_construction_bundle/tests/test_workspace_role_routes.py",
            "addons/smart_construction_bundle/tests/test_company_project_refund_workspace.py",
            "addons/smart_construction_bundle/tests/test_current_account_workspace.py",
            "addons/smart_construction_bundle/tests/test_team_loan_deduction_workspace.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.workspace.entry_authority.orm"])

    def test_acceptance_fixture_and_browser_tools_select_owned_checks(self) -> None:
        self.assertEqual(
            select_targets(["scripts/verify/frontend_my_work_approval_guard.py"]),
            ["verify.frontend.my_work_approval.guard"],
        )
        for path in (
            "scripts/dev/frontend_cached_dependencies_restore.sh",
            "scripts/dev/frontend_standard_preview.py",
            "scripts/dev/frontend_acceptance_runtime.sh",
            "scripts/dev/frontend_acceptance_up.sh",
            "scripts/verify/frontend_menu_navigation_diagnostic.py",
            "scripts/verify/frontend_my_work_approval_browser.mjs",
            "scripts/verify/frontend_my_work_approval_runtime.py",
            "scripts/verify/frontend_my_work_approval_runtime_ids.py",
            "scripts/verify/test_frontend_release_local_entry.py",
            "scripts/verify/test_frontend_standard_preview.py",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.standard_preview.unit", select_targets([path]))
        for path in (
            "addons/smart_construction_acceptance_fixture/tools/frontend_productization_fixture.py",
            "addons/smart_construction_acceptance_fixture/tests/test_business_scene_lifecycle.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.daily_dev.acceptance_fixture.unit"],
                )

    def test_delivery_scan_and_policy_tools_select_owned_checks(self) -> None:
        for path in (
            "scripts/ci/secret_scan.py",
            "scripts/ci/personal_data_scan.py",
            "scripts/ci/trusted_scan_scope.py",
            "scripts/ci/test_trusted_scan_scope.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.trusted_scan.unit"],
                )
        self.assertEqual(select_targets(["scripts/verify/repository_clean_history_guard.py"]),
                         ["verify.repository.clean_history.unit", "verify.trusted_scan.unit"])
        self.assertEqual(select_targets(["scripts/verify/test_repository_clean_history_guard.py"]),
                         ["verify.repository.clean_history.unit"])
        for path in (
            "scripts/verify/construction_core_extension_policy_maps_split_guard.py",
            "scripts/verify/test_construction_core_extension_policy_maps_split_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.construction.policy_maps.unit"],
                )
        for path in (
            "scripts/verify/construction_core_extension_capability_rows_split_guard.py",
            "scripts/verify/construction_core_extension_contract_normalizers_split_guard.py",
            "scripts/verify/construction_core_extension_responsibility_map_guard.py",
            "docs/engineering_convergence/construction_core_extension_responsibility_map.md",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.construction.extension.boundaries"])

    def test_role_catalog_inputs_select_construction_policy_maps_guard(self) -> None:
        inputs = (
            "addons/smart_construction_core/services/locked_menu_policy_contract.py",
            "addons/smart_construction_core/core_extension_policy_maps.py",
            "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json",
            "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json.sha256",
            "addons/smart_construction_core/data/product_menu_source.json",
            "addons/smart_construction_core/data/product_policy_menu_sync.xml",
            "addons/smart_construction_core/services/product_menu_source.py",
        )
        for path in inputs:
            with self.subTest(path=path):
                self.assertIn(
                    "verify.construction.policy_maps.unit",
                    select_targets([path]),
                )
        self.assertIn(
            "verify.product_center.policy.unit",
            select_targets([
                "addons/smart_construction_core/core_extension_policy_maps.py"
            ]),
        )
        self.assertIn(
            "verify.capability.identity_boundary.unit",
            select_targets([
                "addons/smart_construction_core/services/product_menu_source.py"
            ]),
        )

    def test_primitive_adapter_guard_changes_route_to_their_owned_contract(self) -> None:
        for path in (
            "scripts/verify/frontend_primitive_adapter_guard.py",
            "scripts/verify/test_frontend_primitive_adapter_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.primitive_adapter.unit"],
                )

    def test_merge_readiness_tools_select_their_owned_unit_checks(self) -> None:
        for path in ("scripts/ops/integration_cycle.py", "scripts/ops/test_integration_cycle.py"):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.integration.cycle.unit"])

    def test_publish_mode_change_runs_the_publish_preflight_contract(self) -> None:
        self.assertEqual(
            select_targets(["make/codex.mk"]),
            [
                "verify.baseline.iteration.execution.policy",
                "verify.branch.governance.consistency",
                "verify.ci.path_ownership.unit",
                "verify.pr.push.unit",
                "verify.pr.review.unit",
            ],
        )
        self.assertEqual(
            select_targets(["scripts/verify/test_pr_publish_preflight.py"]),
            ["verify.pr.push.unit"],
        )
        self.assertEqual(
            select_targets(["scripts/ops/pr_review_submit.py"]),
            ["verify.pr.review.unit"],
        )
        self.assertEqual(
            select_targets(["scripts/ops/test_pr_review_submit.py"]),
            ["verify.pr.review.unit"],
        )

    def test_release_acceptance_evidence_uses_the_existing_maturity_suite(self) -> None:
        for path in (
            "addons/smart_construction_core/data/capability_acceptance_contracts_v1.json",
            "scripts/verify/capability_maturity_evidence.py",
            "scripts/verify/test_capability_maturity_evidence.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), ["verify.capability.maturity.unit"])

    def test_release_readiness_files_select_their_own_checks(self) -> None:
        for path, target in (
            ("docs/architecture/backend_business_model_ownership_specs_v1.json",
             "verify.product.business_entry.ownership.guard"),
            ("scripts/verify/test_business_entry_ownership_guard.py",
             "verify.product.business_entry.ownership.guard"),
            ("scripts/verify/product_cost_center_wave1_guard.py", "verify.product.cost_center.wave1.guard"),
            ("scripts/verify/product_project_center_wave1_guard.py", "verify.product.project_center.wave1.guard"),
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), [target])

    def test_path_ownership_and_agent_files_route_to_their_own_checks(self) -> None:
        self.assertEqual(
            select_targets(["config/ci/path_ownership_v1.json"]),
            [
                "verify.ci.path_ownership.unit",
                "verify.ci.workflow.contract",
            ],
        )
        self.assertEqual(
            select_targets(["config/ci/risk_tiering_v1.json"]),
            [
                "verify.ci.path_ownership.unit",
                "verify.ci.workflow.contract",
            ],
        )
        self.assertEqual(
            select_targets([".agent/runs/FE-LOOP-02/run.json"]),
            ["verify.agent.ledger.unit"],
        )
        self.assertEqual(
            select_targets([".github/workflows/merge_policy_gate.yml"]),
            [
                "verify.ci.scheduled_gates",
                "verify.ci.workflow.contract",
            ],
        )

    def test_every_recommended_target_is_defined_by_a_makefile(self) -> None:
        # A recommendation that no makefile defines would break the smallest
        # affected check and push the reader back to a manual, broad run.
        makefiles = sorted((Path(__file__).resolve().parents[2] / "make").glob("*.mk"))
        self.assertTrue(makefiles)
        text = "\n".join(path.read_text(encoding="utf-8") for path in makefiles)
        targets = sorted({target for rule in RULES for target in rule.targets} | {FALLBACK_TARGET})
        self.assertTrue(targets)

        def has_executable_path(target: str, seen: set[str]) -> bool:
            if target in seen:
                return False
            seen.add(target)
            match = re.search(
                rf"(?m)^{re.escape(target)}\s*:([^\n]*)\n((?:\t[^\n]*\n)*)",
                text,
            )
            if match is None:
                return False
            if match.group(2).strip():
                return True
            dependencies = [
                dependency
                for dependency in match.group(1).split()
                if dependency not in {"guard.prod.forbid"}
            ]
            return any(has_executable_path(dependency, seen) for dependency in dependencies)

        for target in targets:
            with self.subTest(target=target):
                self.assertTrue(
                    has_executable_path(target, set()),
                    f"{target} has no executable recipe or executable dependency",
                )

    def test_run_bookkeeping_alone_is_not_an_unmapped_product_path(self) -> None:
        # Reconciling `.agent/` state carries no frontend source input: reporting
        # it as unmapped would demand a manual L2 selection with nothing to pick.
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(
                    [
                        ".agent/active-runs.json",
                        ".agent/runs/TEST/run.json",
                    ]
                ),
                0,
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertEqual(payload["unmappedPaths"], [])
        self.assertFalse(payload["manualNonZeroL2Required"])

    def test_list_surface_probe_change_routes_to_its_contract_lock(self) -> None:
        # The probe and the contract-lock test that pins its assertions are one
        # contract: editing either one must run the lock, otherwise a stale
        # assertion reaches the daily lane before anyone notices.
        for path in (
            "scripts/verify/frontend_list_surface_structure_browser.mjs",
            "scripts/verify/test_frontend_list_surface_search_contract.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.list_surface_search_contract.unit"]
                    + (["verify.frontend.playwright_vendor_coupling.guard"] if path.endswith(".mjs") else []),
                )

    def test_collection_row_and_optional_column_guards_route_to_their_owned_units(self) -> None:
        for path in (
            "scripts/verify/frontend_collection_row_cell_guard.py",
            "scripts/verify/test_frontend_collection_row_cell_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.collection_row_cell.unit"],
                )
        self.assertEqual(
            select_targets(["scripts/verify/frontend_list_optional_columns_contract_test.ts"]),
            ["verify.frontend.list_optional_columns.unit"],
        )

    def test_scheduled_ci_tools_route_to_their_owning_units(self) -> None:
        for path in (
            "scripts/verify/isolation_probe.py",
            "scripts/verify/test_isolation_probe.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.test.isolation"],
                )
        for path in (
            "scripts/verify/frontend_professional_audit_guard.py",
            "scripts/verify/test_frontend_professional_audit_guard.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.professional_audit.unit"],
                )

    def test_narrative_documentation_is_not_an_unmapped_product_path(self) -> None:
        # Writing an iteration record is a documentation-only change, which the
        # recorded reuse decision says does not invalidate a unit. Reporting it as
        # unmapped demanded a manual L2 selection with nothing to select.
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(["docs/ops/iterations/example_20261009.md"]),
                0,
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertEqual(payload["unmappedPaths"], [])
        self.assertFalse(payload["manualNonZeroL2Required"])

    def test_governed_contract_ledger_still_routes_over_the_docs_exemption(self) -> None:
        # `docs/` is exempt only when nothing maps it; the governed contract-basis
        # ledger stays routed to its behavioural gate.
        targets = select_targets(["docs/architecture/frontend_contract_basis_ledger.json"])
        self.assertIn("verify.frontend.contract_basis.enforce", targets)

    def test_real_unmapped_path_still_requires_manual_l2(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(
                    [
                        ".agent/active-runs.json",
                        "addons/smart_core/models/example.py",
                    ]
                ),
                0,
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertEqual(payload["unmappedPaths"], ["addons/smart_core/models/example.py"])
        self.assertTrue(payload["manualNonZeroL2Required"])

    def test_platform_tenant_and_native_selection_paths_are_registered(self) -> None:
        expected = {
            "addons/smart_core/model/ui_form_custom_field_wizard.py": [
                "verify.native_selection.reflection.guard",
                "verify.smart_core.close_02.module_baseline",
            ],
            "addons/smart_core/model/ui_tenant_extension_field.py": [
                "verify.native_selection.reflection.guard",
                "verify.smart_core.close_02.module_baseline",
            ],
            "addons/smart_core/models/user_activation.py": [
                "verify.native_selection.reflection.guard",
                "verify.smart_core.close_02.module_baseline",
            ],
            "addons/smart_core/models/platform_database_registry.py": [
                "verify.local.development_lifecycle.unit",
                "verify.platform.database.rehearsal.unit",
                "verify.platform.duty.contract.unit",
                "verify.platform.multi_company.orm",
                "verify.platform.namespace.enrollment.evidence.unit",
                "verify.platform.namespace.register.unit",
                "verify.smart_core.close_02.module_baseline",
            ],
            "addons/smart_core/models/platform_tenant_management.py": [
                "verify.local.development_lifecycle.unit",
                "verify.platform.database.governance.guard",
                "verify.platform.database.rehearsal.unit",
                "verify.platform.duty.contract.unit",
                "verify.platform.multi_company.orm",
                "verify.platform.namespace.enrollment.evidence.unit",
                "verify.platform.namespace.register.unit",
                "verify.smart_core.close_02.module_baseline",
            ],
            "addons/smart_core/security/ir.model.access.csv": [
                "verify.local.development_lifecycle.unit",
                "verify.platform.database.rehearsal.unit",
                "verify.platform.duty.contract.unit",
                "verify.platform.multi_company.orm",
                "verify.platform.namespace.enrollment.evidence.unit",
                "verify.platform.namespace.register.unit",
                "verify.smart_core.close_02.module_baseline",
            ],
            "scripts/verify/native_selection_declaration_guard.py": [
                "verify.native_selection.reflection.guard",
                "verify.smart_core.close_02.module_baseline",
            ],
            "scripts/verify/test_native_selection_declaration_guard.py": [
                "verify.native_selection.reflection.guard",
                "verify.smart_core.close_02.module_baseline",
            ],
            "scripts/verify/platform_database_governance_guard.py": [
                "verify.platform.database.governance.guard",
            ],
            "scripts/ops/platform_database_rehearsal_runtime.py": [
                "verify.platform.database.governance.guard",
                "verify.platform.database.rehearsal.unit",
                "verify.platform.duty.contract.unit",
                "verify.platform.namespace.enrollment.evidence.unit",
                "verify.platform.namespace.register.unit",
            ],
            "scripts/verify/test_platform_database_governance.py": [
                "verify.platform.database.governance.guard",
            ],
        }
        for path, targets in expected.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), targets)
        self.assertEqual(select_targets(["ARCHITECTURE_GUARD.md"]), [])

    def test_daily_namespace_route_paths_select_their_real_dependencies(self) -> None:
        expected = {
            "scripts/ops/daily_runtime_namespace_route_entry.py": [
                "verify.daily.runtime.namespace.control.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/test_daily_runtime_namespace_route_entry.py": [
                "verify.daily.runtime.namespace.control.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/daily_runtime_namespace_control.py": [
                "verify.daily.runtime.namespace.control.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/test_daily_runtime_namespace_control.py": [
                "verify.daily.runtime.namespace.control.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/daily_runtime_tenant_namespace_projection.py": [
                "verify.daily.runtime.namespace.projection.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/test_daily_runtime_tenant_namespace_projection.py": [
                "verify.daily.runtime.namespace.projection.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.production.route_manifest",
            ],
            "scripts/ops/daily_runtime_tenant_customer_bootstrap.py": [
                "verify.daily.runtime.tenant.customer_bootstrap.unit",
            ],
            "scripts/ops/test_daily_runtime_tenant_customer_bootstrap.py": [
                "verify.daily.runtime.tenant.customer_bootstrap.unit",
            ],
            "scripts/ops/daily_runtime_entry_verify.py": [
                "verify.daily.runtime.entry",
            ],
            "config/nginx/templates/default.conf.template": [
                "verify.daily.runtime.database.duty",
                "verify.daily.runtime.duty.identity.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.daily.runtime.product_version.unit",
                "verify.tenant.product_payload_boundary",
            ],
            "config/ops/daily_runtime_duty_stack.env": [
                "verify.daily.runtime.database.duty",
                "verify.daily.runtime.duty.identity.unit",
                "verify.daily.runtime.namespace.route_entry.unit",
                "verify.daily.runtime.product_version.unit",
                "verify.tenant.product_payload_boundary",
            ],
        }
        for path, targets in expected.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), targets)

    def test_database_lifecycle_transport_paths_select_the_governed_entry(self) -> None:
        expected = (
            "scripts/ops/daily_runtime_duty_database_lifecycle.py",
            "scripts/ops/test_daily_runtime_duty_database_lifecycle.py",
            "scripts/ops/platform_database_lifecycle_apply.py",
        )
        for path in expected:
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    [
                        "verify.daily.duty.database_lifecycle",
                        "verify.platform.database.lifecycle.unit",
                    ],
                )
        self.assertEqual(
            select_targets(["make/daily_candidate.mk"]),
            [
                "verify.daily.duty.database_lifecycle",
                "verify.platform.database.lifecycle.unit",
                "verify.r10.performance_ab.profile",
            ],
        )

    def test_execution_pitfall_sources_route_to_their_own_gate(self) -> None:
        expected = {
            ".agent/EXECUTION_PITFALLS.md": [
                "verify.agent.ledger.unit",
                "verify.agent.pitfalls.unit",
                "verify.agent.resume.unit",
            ],
            "scripts/ops/agent_execution_pitfalls.py": [
                "verify.agent.pitfalls.unit",
                "verify.agent.resume.unit",
            ],
            "scripts/verify/test_agent_execution_pitfalls.py": [
                "verify.agent.pitfalls.unit",
                "verify.agent.resume.unit",
            ],
        }
        for path, targets in expected.items():
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), targets)

    def test_template_consumer_change_recommends_primitive_adapter(self) -> None:
        targets = select_targets(
            ["frontend/apps/web/src/components/template/X2ManyRelationRenderer.vue"]
        )
        self.assertIn("verify.frontend.primitive_adapter.unit", targets)

    def test_ui_package_theme_change_recommends_primitive_adapter(self) -> None:
        targets = select_targets(["frontend/packages/ui/src/kits/tdesign/theme.css"])
        self.assertIn("verify.frontend.primitive_adapter.unit", targets)

    def test_design_token_change_recommends_style_system_guard(self) -> None:
        for path in (
            "frontend/packages/design-tokens/tokens/pattern.json",
            "frontend/packages/design-tokens/dist/web/tokens.light.css",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.style_system.guard"],
                )

    def test_rich_text_sanitizer_inputs_select_the_browser_guard(self) -> None:
        for path in (
            "frontend/apps/web/src/utils/safeHtmlLinkTarget.ts",
            "frontend/apps/web/src/utils/sanitizeReadonlyHtml.ts",
            "frontend/apps/web/src/utils/sanitizeRestrictedHtml.ts",
        ):
            with self.subTest(path=path):
                self.assertIn("verify.frontend.rich_text.guard", select_targets([path]))

    def test_unmapped_frontend_change_fails_safe_to_typecheck(self) -> None:
        self.assertEqual(
            select_targets(["frontend/apps/web/src/new-area/NewSurface.vue"]),
            list(FRONTEND_SOURCE_TARGETS),
        )

    def test_single_vue_change_always_selects_lint_and_strict_typecheck(self) -> None:
        targets = select_targets([
            "frontend/apps/web/src/components/template/FormSection.vue",
        ])
        for target in BASE_FRONTEND_TARGETS:
            self.assertIn(target, targets)
        self.assertIn("verify.frontend.canonical_form_presenter.unit", targets)
        self.assertIn("verify.frontend.contract_v2_occurrence_authority.unit", targets)

    def test_single_ts_change_always_selects_lint_and_strict_typecheck(self) -> None:
        targets = select_targets(["frontend/apps/web/src/utils/money.ts"])
        self.assertEqual(targets, list(FRONTEND_SOURCE_TARGETS))

    def test_web_tsx_change_uses_the_same_base_targets(self) -> None:
        targets = select_targets(["frontend/apps/web/src/components/Probe.tsx"])
        self.assertEqual(targets, list(FRONTEND_SOURCE_TARGETS))

    def test_shared_ui_ts_tsx_and_vue_use_base_targets(self) -> None:
        for path in (
            "frontend/packages/ui/src/primitives.ts",
            "frontend/packages/ui/src/components/Probe.tsx",
            "frontend/packages/ui/src/components/SceneObjectPage.vue",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                for target in BASE_FRONTEND_TARGETS:
                    self.assertIn(target, targets)

    def test_frontend_lint_and_typecheck_config_changes_use_base_targets(self) -> None:
        for path in (
            "frontend/apps/web/package.json",
            "frontend/apps/web/.eslintrc.cjs",
            "frontend/apps/web/tsconfig.strict.json",
            "frontend/packages/ui/package.json",
            "frontend/packages/ui/tsconfig.json",
        ):
            with self.subTest(path=path):
                targets = select_targets([path])
                for target in BASE_FRONTEND_TARGETS:
                    self.assertIn(target, targets)

    def test_mixed_frontend_and_backend_keeps_base_and_both_specialties(self) -> None:
        targets = select_targets([
            "frontend/apps/web/src/views/LoginView.vue",
            "scripts/ci/backend_test_receipt.py",
        ])
        self.assertEqual(
            targets,
            [
                "verify.ci.workflow.contract",
                "verify.frontend.auth_credential.guard",
                "verify.frontend.auth_surface.guard",
                "verify.frontend.lint.src",
                "verify.frontend.page_pattern_reference_parity.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )

    def test_renderer_registry_and_test_share_the_registration_locks(self) -> None:
        registry = "frontend/apps/web/src/app/presentation/professionalComponentRegistry.ts"
        test = "frontend/apps/web/scripts/professional_component_registry_test.ts"
        self.assertEqual(
            select_targets(["contracts/registry/component.yaml", registry, test]),
            [
                "verify.frontend.lint.scripts",
                "verify.frontend.lint.src",
                "verify.frontend.professional_component_registry.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.semantic.registry.lint",
            ],
        )

    def test_renderer_extension_entry_gets_base_plus_registry_lock(self) -> None:
        targets = select_targets([
            "frontend/apps/web/src/extensions/industryRenderers.ts",
        ])
        self.assertEqual(
            targets,
            [
                "verify.frontend.lint.src",
                "verify.frontend.professional_component_registry.unit",
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
                "verify.semantic.registry.lint",
            ],
        )

    def test_native_widget_sources_select_provenance_and_registry_checks(self) -> None:
        self.assertEqual(
            select_targets(["addons/smart_core/core/native_widget_profile.py"]),
            [
                "verify.native_advisory.unit",
                "verify.native_widget.provenance.unit",
                "verify.semantic.registry.lint",
                "verify.unified_page_contract.v2.assembler",
                "verify.unified_page_contract.v2.runtime",
            ],
        )

    def test_parser_source_selects_standalone_parser_and_contract_consumers(self) -> None:
        targets = set(select_targets([
            "addons/smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py",
        ]))
        self.assertIn("verify.native_advisory.unit", targets)
        self.assertIn("verify.unified_page_contract.v2.runtime", targets)

    def test_merge_control_plane_selects_branch_governance_regression(self) -> None:
        self.assertIn(
            "verify.branch.governance.consistency",
            select_targets(["make/codex.mk"]),
        )

    def test_test_declarations_and_imports_select_registry_audit(self) -> None:
        for path in (
            "addons/smart_core/tests/test_native_view_parser_surfaces.py",
            "addons/smart_core/tests/__init__.py",
            "scripts/verify/test_coverage_registry.yaml",
            "scripts/ci/backend_impact_plan.py",
        ):
            with self.subTest(path=path):
                self.assertIn(
                    "verify.test.coverage.registry",
                    select_iteration_targets([path]),
                )

    def test_native_field_descriptor_selects_producer_and_registry_checks(self) -> None:
        self.assertEqual(
            select_targets([
                "addons/smart_core/utils/native_field_descriptor.py",
                "addons/smart_core/tests/test_native_view_parser_surfaces.py",
            ]),
            [
                "verify.frontend.collection_view_semantics.unit",
                "verify.native_advisory.unit",
                "verify.native_widget.provenance.unit",
                "verify.semantic.registry.lint",
                "verify.unified_page_contract.v2.assembler",
                "verify.unified_page_contract.v2.runtime",
            ],
        )

    def test_semantic_registry_tools_keep_their_generator_and_node_locks(self) -> None:
        self.assertEqual(
            select_targets([
                "scripts/verify/semantic_registry_lint.py",
                "scripts/verify/test_semantic_registry_lint.py",
                "scripts/verify/test_node_component_registry.py",
            ]),
            [
                "verify.semantic.registry.lint",
            ],
        )

    def test_construction_semantic_declarations_keep_the_registry_lint(self) -> None:
        self.assertEqual(
            select_targets([
                "addons/smart_construction_core/core_extension_contract_normalizers.py",
                "scripts/verify/test_construction_semantic_declarations.py",
            ]),
            [
                "verify.semantic.registry.lint",
            ],
        )

    def test_contract_make_fragment_keeps_the_generator_lock(self) -> None:
        self.assertEqual(
            select_targets(["make/contract.mk"]),
            ["verify.semantic.registry.lint"],
        )

    def test_candidate_static_proxy_paths_keep_their_proxy_unit(self) -> None:
        self.assertEqual(
            select_targets([
                "scripts/release/static_proxy_target.mjs",
                "scripts/release/release_static_server.mjs",
                "scripts/dev/local_dev_candidate_frontend.py",
                "scripts/verify/test_frontend_acceptance_runtime_profile.py",
                "scripts/verify/static_proxy_target_test.mjs",
            ]),
            ["verify.local.dev.static_proxy_target.unit"],
        )

    def test_payment_settlement_journey_keeps_local_lifecycle_contract(self) -> None:
        self.assertEqual(
            select_targets([
                "scripts/verify/local_dev_payment_settlement_component_journey.mjs",
                "scripts/verify/local_dev_payment_settlement_component_journey.sh",
            ]),
            ["verify.local.dev.payment_settlement_journey.unit"],
        )

    def test_local_test_database_reuse_keeps_lifecycle_unit(self) -> None:
        self.assertEqual(
            select_targets(["scripts/dev/local_test_runner.py"]),
            [
                "verify.changed.odoo.tests.unit",
                "verify.ci.workflow.contract",
                "verify.local.development_lifecycle.unit",
                "verify.orm.guard.self_test",
            ],
        )
        self.assertEqual(
            select_targets(["scripts/verify/test_local_test_runner.py"]),
            [
                "verify.changed.odoo.tests.unit",
                "verify.ci.workflow.contract",
                "verify.local.development_lifecycle.unit",
            ],
        )
        for path in (
            "scripts/verify/test_local_development_lifecycle.py",
            "docker-compose.yml",
            "scripts/dev/local_platform_control.py",
            "scripts/dev/local_platform_release_apply.py",
            "scripts/verify/test_local_platform_control.py",
            "config/ops/local_platform_control.v1.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.local.development_lifecycle.unit"],
                )
        for path in (
            "scripts/dev/local_dev_frontend_quick.py",
            "scripts/verify/test_local_dev_frontend_quick.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.local.dev.frontend.quick.unit"],
                )

    def test_clean_page_probes_keep_lifecycle_and_playwright_checks(self) -> None:
        expected = [
            "verify.frontend.playwright_vendor_coupling.guard",
            "verify.local.development_lifecycle.unit",
        ]
        for path in (
            "scripts/dev/local_clean_finance_pages_probe.mjs",
            "scripts/dev/local_clean_quality_tax_pages_probe.mjs",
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
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), expected)
        self.assertEqual(
            set(select_targets([
                "scripts/dev/local_clean_enterprise_setup_probe.mjs",
            ])),
            {
                "verify.frontend.playwright_vendor_coupling.guard",
                "verify.local.dev.enterprise_configuration.consumer.unit",
                "verify.local.development_lifecycle.unit",
            },
        )
        self.assertNotIn(
            "verify.frontend.playwright_vendor_coupling.guard",
            select_targets(["scripts/dev/local_test_runner.py"]),
        )

    def test_common_environment_keeps_runtime_identity_checks(self) -> None:
        expected = [
            "verify.frontend.runtime_environment.unit",
            "verify.local.development_lifecycle.unit",
        ]
        for path in (
            "scripts/common/env.sh",
            "scripts/verify/test_common_env_explicit_path.py",
            "scripts/verify/test_env_external_topology_precedence.sh",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_targets([path]), expected)

    def test_detail_collection_guard_keeps_its_behavior_target(self) -> None:
        self.assertEqual(
            select_targets([
                "scripts/verify/frontend_professional_detail_collection_guard.py",
                "scripts/verify/test_frontend_professional_detail_collection_guard.py",
            ]),
            [
                "verify.frontend.professional_detail_collection.unit",
            ],
        )

    def test_incremental_executor_guard_change_runs_its_own_unit(self) -> None:
        for path in (
            "scripts/verify/frontend_dev_incremental.py",
            "scripts/ops/incremental_execution.py",
            "scripts/verify/test_incremental_environment.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.frontend.dev.incremental.unit"],
                )

    def test_generated_evidence_registry_routes_to_both_consumers(self) -> None:
        self.assertEqual(
            select_targets(["scripts/ops/generated_evidence_paths.py"]),
            [
                "verify.agent.resume.unit",
                "verify.workspace.branch.sync-main",
            ],
        )

    def test_published_branch_sync_inputs_route_to_their_unit(self) -> None:
        for path in (
            "scripts/ops/gitee_published_branch_sync.py",
            "scripts/ops/github_published_branch_sync.py",
            "scripts/ops/test_gitee_published_branch_sync.py",
            "scripts/ops/test_github_published_branch_sync.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    select_targets([path]),
                    ["verify.workspace.branch.sync-github.unit"],
                )

    def test_execution_policy_guard_change_runs_its_own_unit(self) -> None:
        self.assertEqual(
            select_targets([
                "scripts/verify/baseline_iteration_execution_policy_guard.py",
            ]),
            ["verify.baseline.iteration.execution.policy"],
        )

    def test_non_frontend_change_does_not_trigger_frontend_validation(self) -> None:
        self.assertEqual(select_targets(["docs/example.md"]), [])

    def test_development_selection_never_contains_candidate_work(self) -> None:
        targets = select_targets(
            [
                "frontend/apps/web/src/views/LoginView.vue",
                "frontend/apps/web/src/pages/contractForm/ContractForm.vue",
            ]
        )
        joined = " ".join(targets)
        for forbidden in ("quick", "build", "browser", "release", "fingerprint"):
            self.assertNotIn(forbidden, joined)

    def test_worktree_plan_includes_committed_dirty_and_untracked_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(["git", "-C", str(root), "config", "user.name", "Codex Test"], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "codex-test@example.invalid"],
                check=True,
            )
            baseline = root / "baseline.txt"
            baseline.write_text("baseline\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "baseline.txt"], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "baseline"], check=True)
            baseline_sha = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                check=True,
                text=True,
                stdout=subprocess.PIPE,
            ).stdout.strip()
            subprocess.run(
                ["git", "-C", str(root), "update-ref", "refs/remotes/origin/main", baseline_sha],
                check=True,
            )

            committed = root / "frontend/apps/web/src/components/template/Committed.vue"
            committed.parent.mkdir(parents=True)
            committed.write_text("committed\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(root), "add", "."], check=True)
            subprocess.run(["git", "-C", str(root), "commit", "-qm", "topic"], check=True)
            committed.write_text("dirty\n", encoding="utf-8")
            untracked = root / "frontend/packages/ui/src/new-theme.css"
            untracked.parent.mkdir(parents=True)
            untracked.write_text("untracked\n", encoding="utf-8")

            self.assertEqual(
                worktree_changed_paths(root),
                [
                    "frontend/apps/web/src/components/template/Committed.vue",
                    "frontend/packages/ui/src/new-theme.css",
                ],
            )

    def test_plan_reports_recommendations_without_running_tests(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(["frontend/packages/ui/src/kits/tdesign/theme.css"]),
                0,
            )
        text = output.getvalue()
        self.assertIn('"status": "recommendation_only"', text)
        self.assertIn('"testsRun": false', text)
        self.assertIn("verify.frontend.primitive_adapter.unit", text)

    def test_plan_keeps_manual_l2_for_unmapped_paths_in_mixed_change(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(
                    [
                        "frontend/packages/ui/src/kits/tdesign/theme.css",
                        "addons/smart_core/models/example.py",
                    ]
                ),
                0,
            )
        text = output.getvalue()
        self.assertIn('"manualNonZeroL2Required": true', text)
        self.assertIn('"unmappedPathCount": 1', text)
        self.assertIn('"unmappedPaths": ["addons/smart_core/models/example.py"]', text)
        self.assertIn("verify.frontend.primitive_adapter.unit", text)

    def test_plan_reports_planner_owned_targets_without_duplicate_run_registration(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(
                    ["frontend/apps/web/src/utils/money.ts"],
                    registered_targets={"verify.frontend.typecheck.strict"},
                ),
                0,
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertEqual(
            payload["registrationMissingTargets"],
            [
                "verify.frontend.lint.src",
                "verify.frontend.systemic.convergence.static",
            ],
        )
        self.assertEqual(payload["registrationMode"], "planner_managed")
        self.assertTrue(payload["executionReady"])
        self.assertFalse(payload["testsRun"])
        self.assertFalse(payload["manualNonZeroL2Required"])

    def test_planner_target_set_is_not_reduced_to_explicit_run_registration(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan(
                    [
                        "frontend/apps/web/src/app/presentation/professionalComponentRegistry.ts",
                        "frontend/apps/web/src/components/template/FormSection.vue",
                        "frontend/apps/web/src/utils/money.ts",
                    ],
                    registered_targets={"verify.frontend.expression.unit"},
                ),
                0,
            )
        payload = json.loads(output.getvalue().split("] ", 1)[1])
        self.assertTrue(payload["executionReady"])
        self.assertEqual(payload["registrationMode"], "planner_managed")
        self.assertIn("verify.frontend.lint.src", payload["registrationMissingTargets"])
        self.assertIn("verify.frontend.typecheck.strict", payload["registrationMissingTargets"])
        self.assertIn(
            "verify.frontend.professional_component_registry.unit",
            payload["registrationMissingTargets"],
        )
        self.assertFalse(payload["testsRun"])

    def test_precommit_generated_refresh_routes_to_lane_coverage(self) -> None:
        self.assertEqual(
            select_targets(["scripts/ops/pre-commit_refresh_generated.sh"]),
            ["verify.verification.lane_coverage"],
        )


class FrontendCoverageContractTest(unittest.TestCase):
    root = Path(__file__).resolve().parents[2]

    def target_block(self, text: str, target: str) -> str:
        match = re.search(
            rf"(?m)^{re.escape(target)}\s*:[^\n]*(?:\n\t[^\n]*)*",
            text,
        )
        self.assertIsNotNone(match, f"missing make target: {target}")
        return match.group(0)

    def test_base_targets_consume_shared_ui_checks(self) -> None:
        makefile = (self.root / "make/frontend.mk").read_text(encoding="utf-8")
        lint_header = re.search(
            r"(?m)^verify\.frontend\.lint\.src\s*:([^\n]*)",
            makefile,
        )
        typecheck_header = re.search(
            r"(?m)^verify\.frontend\.typecheck\.strict\s*:([^\n]*)",
            makefile,
        )
        self.assertIsNotNone(lint_header)
        self.assertIsNotNone(typecheck_header)
        self.assertIn("verify.frontend.ui.lint", lint_header.group(1))
        self.assertIn("verify.frontend.ui.typecheck.strict", typecheck_header.group(1))

        lint = self.target_block(makefile, "verify.frontend.ui.lint")
        self.assertIn("../../packages/ui/src", lint)
        self.assertIn("--ext .ts,.tsx,.vue", lint)
        typecheck = self.target_block(makefile, "verify.frontend.ui.typecheck.strict")
        self.assertIn("-p frontend/packages/ui/tsconfig.json", typecheck)

    def test_web_lint_script_covers_supported_typescript_suffixes(self) -> None:
        package = json.loads(
            (self.root / "frontend/apps/web/package.json").read_text(encoding="utf-8")
        )
        self.assertIn("--ext .ts,.tsx,.vue", package["scripts"]["lint:src"])

    def test_shared_ui_tsconfig_covers_supported_source_suffixes(self) -> None:
        config = json.loads(
            (self.root / "frontend/packages/ui/tsconfig.json").read_text(encoding="utf-8")
        )
        include = set(config["include"])
        self.assertIn("src/**/*.ts", include)
        self.assertIn("src/**/*.tsx", include)
        self.assertIn("src/**/*.vue", include)

    def test_planner_roots_and_suffixes_all_select_base_checks(self) -> None:
        for root in FRONTEND_SOURCE_ROOTS:
            for suffix in FRONTEND_SOURCE_SUFFIXES:
                path = f"{root}__coverage_probe{suffix}"
                with self.subTest(path=path):
                    targets = select_targets([path])
                    for target in FRONTEND_SOURCE_TARGETS:
                        self.assertIn(target, targets)


class IncrementalExecutionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.root.joinpath("frontend/apps/web/src").mkdir(parents=True)
        self.root.joinpath("frontend/apps/web/src/NewSurface.vue").write_text(
            "<template />\n",
            encoding="utf-8",
        )
        binaries = self.root / "frontend/apps/web/node_modules/.bin"
        binaries.mkdir(parents=True)
        for tool in ("eslint", "vue-tsc", "esbuild", "node"):
            binary = binaries / tool
            binary.write_text("#!/bin/sh\n", encoding="utf-8")
            binary.chmod(0o755)
        self.root.joinpath("Makefile").write_text(
            "verify.frontend.lint.src:\n"
            "\t@printf 'lint check executed\\n'\n"
            "verify.frontend.systemic.convergence.static:\n"
            "\t@printf 'systemic static executed\\n'\n"
            "verify.frontend.typecheck.strict:\n"
            "\t@printf 'typecheck executed\\n'\n",
            encoding="utf-8",
        )
        self.state_patch = mock.patch(
            "scripts.verify.frontend_dev_incremental.write_state"
        )
        self.state_patch.start()
        self.addCleanup(self.state_patch.stop)

    def execute(
        self,
        *,
        registered=None,
        blocked=None,
        reusable=None,
        paths=None,
        identity=None,
    ) -> tuple[int, dict]:
        receipt_dir = self.root / f"receipt-{len(list(self.root.glob('receipt-*')))}"
        output = io.StringIO()
        with redirect_stdout(output):
            code = execute_targets(
                paths or ["frontend/apps/web/src/NewSurface.vue"],
                root=self.root,
                registered_targets=registered,
                blocked_targets=blocked,
                reusable_targets=reusable,
                reusable_results={
                    target: self.reusable_result(target)
                    for target in (reusable or set())
                },
                receipt_dir=receipt_dir,
                worktree_identity=identity or {
                    "head": "a" * 40,
                    "worktreeClean": True,
                    "authoritySha256": {"planner.py": "b" * 64},
                },
            )
        return code, json.loads((receipt_dir / "receipt.json").read_text())

    def reusable_result(self, target: str) -> dict:
        log = self.root / ".runtime" / "reused" / f"{target}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"{target}:reused\n", encoding="utf-8")
        return {
            "target": target,
            "status": "passed",
            "returncode": 0,
            "durationSeconds": 0.0,
            "log": log.relative_to(self.root).as_posix(),
            "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            "reusedFrom": ".runtime/agent-runs/TEST/unit.json",
            "reuseReason": "test fixture",
        }

    def test_execution_runs_each_required_target_and_records_logs(self) -> None:
        code, receipt = self.execute(registered=set(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(code, 0)
        self.assertEqual(receipt["status"], "passed")
        self.assertTrue(receipt["testsRun"])
        self.assertTrue(receipt["verificationPassed"])
        self.assertEqual(
            [row["target"] for row in receipt["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        for row in receipt["targetResults"]:
            self.assertEqual(row["returncode"], 0)
            self.assertEqual(len(row["logSha256"]), 64)
            self.assertTrue((self.root / row["log"]).is_file())

    def test_zero_test_target_fails_even_when_make_exits_zero(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.zero.unit:\n"
            "\t@printf 'Ran 0 tests in 0.001s\\nOK\\n'\n",
            encoding="utf-8",
        )
        log = self.root / "zero-unit.log"
        result = incremental._run_make_target(
            "verify.zero.unit",
            self.root,
            log,
        )
        self.assertEqual("test", result["executionKind"])
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, result["returncode"])
        self.assertEqual(0, result["testCount"])
        self.assertTrue(result["explicitZeroTestEvidence"])
        self.assertIn("zero collected tests", result["statusReason"])

    def test_all_skipped_test_target_is_not_executed_success(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.skipped.unit:\n"
            "\t@printf 'Ran 1 test in 0.001s\\n\\nOK (skipped=1)\\n'\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.skipped.unit",
            self.root,
            self.root / "skipped-unit.log",
        )
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, result["testCount"])
        self.assertEqual(1, result["testCollectedCount"])
        self.assertEqual(1, result["testSkippedCount"])
        self.assertTrue(result["allTestsSkippedEvidence"])
        self.assertIn("skipped every", result["statusReason"])

    def test_naked_pass_is_not_nonzero_test_execution_evidence(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.naked-pass.unit:\n"
            "\t@printf 'PASS\\n'\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.naked-pass.unit",
            self.root,
            self.root / "naked-pass-unit.log",
        )
        self.assertEqual("failed", result["status"])
        self.assertEqual(0, result["testCount"])
        self.assertEqual("none", result["testExecutionEvidence"])
        self.assertIn("zero executed tests", result["statusReason"])

    def test_incomplete_test_summary_fails_even_when_make_exits_zero(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.incomplete.unit:\n"
            "\t@printf 'Ran 5 tests in 0.001s\\n'\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.incomplete.unit",
            self.root,
            self.root / "incomplete-unit.log",
        )
        self.assertEqual(0, result["returncode"])
        self.assertEqual(5, result["testCount"])
        self.assertEqual("unknown", result["testSummaryStatus"])
        self.assertEqual("failed", result["status"])
        self.assertIn("no successful final runner summary", result["statusReason"])

    def test_nonzero_final_test_summary_passes(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.nonzero.unit:\n"
            "\t@printf 'Ran 2 tests in 0.001s\\n\\nOK\\n'\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.nonzero.unit",
            self.root,
            self.root / "nonzero-unit.log",
        )
        self.assertEqual("passed", result["status"])
        self.assertEqual(2, result["testCount"])
        self.assertEqual(2, result["testCollectedCount"])
        self.assertEqual(0, result["testSkippedCount"])

    def test_nested_zero_test_diagnostic_does_not_override_outer_result(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.wrapped-zero.unit:\n"
            f"\t@PYTHONPATH={ROOT} python3 -m unittest "
            "scripts.verify.test_frontend_dev_incremental."
            "IncrementalExecutionTest."
            "test_zero_test_target_fails_even_when_make_exits_zero\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.wrapped-zero.unit",
            self.root,
            self.root / "wrapped-zero-unit.log",
        )
        self.assertEqual("passed", result["status"])
        self.assertEqual(1, result["testCount"])
        self.assertEqual("unittest-summary", result["testSummarySource"])

    def _run_two_node_runners(self, recipe):
        self.root.joinpath("fail.test.mjs").write_text(
            "import test from 'node:test'; test('failure', () => { throw Error('expected'); });\n")
        self.root.joinpath("pass.test.mjs").write_text(
            "import test from 'node:test'; test('success', () => {});\n")
        self.root.joinpath("Makefile").write_text("verify.runners.unit:\n\t@" + recipe + "\n")
        return incremental._run_make_target("verify.runners.unit", self.root, self.root / "runners.log")

    def test_real_shell_cannot_hide_first_node_runner_failure(self):
        for failed in ("node --test --test-reporter=tap fail.test.mjs", "node --test --test-reporter=tap fail.test.mjs | cat"):
            with self.subTest(failed=failed):
                result = self._run_two_node_runners(failed + "; node --test --test-reporter=tap pass.test.mjs")
                self.assertEqual("failed", result["status"])
                self.assertNotEqual(0, result["returncode"])
                self.assertNotIn("# Subtest: success", (self.root / "runners.log").read_text())

    def test_real_shell_explicit_negative_runner_remains_legal(self):
        result = self._run_two_node_runners(
            "if node --test --test-reporter=tap fail.test.mjs; then exit 1; fi; node --test --test-reporter=tap pass.test.mjs")
        self.assertEqual(0, result["returncode"])
        self.assertEqual("passed", result["status"])
        self.assertEqual(1, result["testCount"])

    def test_route_lease_producer_selects_and_executes_real_make_target(self):
        target = "verify.frontend.action_view_route_lease_race.unit"
        for path in ("scripts/verify/frontend_action_view_route_lease_race.test.mjs",
                     "frontend/apps/web/src/app/actionViewRouteLeaseCore.js"):
            targets = incremental.select_iteration_targets([path])
            self.assertIn(target, targets)
        result = incremental._run_make_target(target, ROOT, self.root / "real-route-lease.log")
        self.assertEqual("passed", result["status"])
        self.assertGreater(result["testCount"], 0)

    def _run_node_tap(self, source):
        self.root.joinpath("tap.test.mjs").write_text(
            "import test from 'node:test';\n" + source, encoding="utf-8",
        )
        self.root.joinpath("Makefile").write_text(
            "verify.tap.unit:\n\t@node --test --test-reporter=tap tap.test.mjs\n",
            encoding="utf-8",
        )
        return incremental._run_make_target(
            "verify.tap.unit", self.root, self.root / "tap.log",
        )

    def test_real_node_tap_all_skipped_is_rejected(self):
        result = self._run_node_tap(
            "test('not executed', {skip: true}, () => { throw Error('must not run'); });\n"
        )
        self.assertEqual(0, result["returncode"])
        self.assertEqual("failed", result["status"])
        self.assertEqual(1, result["testCollectedCount"])
        self.assertEqual(1, result["testSkippedCount"])
        self.assertEqual(0, result["testPassedCount"])
        self.assertEqual(0, result["testCount"])

    def test_real_node_tap_success_and_todo_are_separate(self):
        result = self._run_node_tap(
            "test('executed', () => {});\n"
            "test('todo', {todo: true}, () => {});\n"
            "test('skipped', {skip: true}, () => {});\n"
        )
        self.assertEqual("passed", result["status"])
        self.assertEqual(3, result["testCollectedCount"])
        self.assertEqual(1, result["testCount"])
        self.assertEqual(1, result["testTodoCount"])
        self.assertEqual(1, result["testSkippedCount"])

    def test_real_node_tap_failure_is_not_success(self):
        for source, counter in (
            ("test('failure', () => { throw Error('expected'); });\n", "testFailedCount"),
        ):
            with self.subTest(counter=counter):
                result = self._run_node_tap(source)
                self.assertEqual("failed", result["status"])
                self.assertEqual("failed", result["testSummaryStatus"])
                self.assertEqual(1, result[counter])

    def test_tap_cancelled_and_todo_counters_never_count_as_execution(self):
        for cancelled, todo, status in ((1, 0, "failed"), (0, 1, "ok")):
            with self.subTest(cancelled=cancelled, todo=todo):
                output = (
                    "TAP version 13\n1..1\n# tests 1\n# suites 0\n# pass 0\n# fail 0\n"
                    f"# cancelled {cancelled}\n# skipped 0\n# todo {todo}\n# duration_ms 1.0\n"
                )
                metrics = incremental.test_execution_metrics(output)
                self.assertEqual(status, metrics["testSummaryStatus"])
                self.assertEqual(cancelled, metrics["testCancelledCount"])
                self.assertEqual(todo, metrics["testTodoCount"])
                self.assertEqual(0, metrics["testCount"])
                self.assertEqual("none", metrics["testExecutionEvidence"])

    def test_odoo_test_result_is_an_attributable_summary(self):
        success = incremental.test_execution_metrics(
            "2026-11-30 05:49:03,318 1 INFO sc_dev_demo odoo.tests.result: "
            "0 failed, 0 error(s) of 1 tests when loading database 'sc_dev_demo'\n"
        )
        self.assertEqual(1, success["testCount"])
        self.assertEqual(1, success["testCollectedCount"])
        self.assertEqual("ok", success["testSummaryStatus"])
        self.assertEqual("odoo-summary", success["testSummarySource"])
        self.assertEqual("odoo-summary", success["testExecutionEvidence"])

        failure = incremental.test_execution_metrics(
            "2026-11-30 05:49:03,318 1 INFO sc_dev_demo odoo.tests.result: "
            "1 failed, 0 error(s) of 1 tests when loading database 'sc_dev_demo'\n"
        )
        self.assertEqual("failed", failure["testSummaryStatus"])
        self.assertEqual(1, failure["testCount"])

    def test_incomplete_tap_does_not_inherit_previous_success(self):
        for output in (
            "# tests 5\n",
            "Ran 2 tests in 0.001s\nOK\n# tests 5\n",
            "2026-11-30 05:49:03,318 1 INFO sc_dev_demo odoo.tests.result: "
            "0 failed, 0 error(s) of 0 tests when loading database 'sc_dev_demo'\n",
            "# tests 5\n# suites 0\n# pass 5\n# fail 0\n",
            "# tests 5\n# suites 0\n# pass 1\n# fail 0\n"
            "# cancelled 0\n# skipped 0\n# todo 0\n# duration_ms 1.0\n",
        ):
            with self.subTest(output=output):
                metrics = incremental.test_execution_metrics(output)
                self.assertEqual("unknown", metrics["testSummaryStatus"])
                self.assertEqual("none", metrics["testExecutionEvidence"])
                self.assertEqual(0, metrics["testCount"])
        self.root.joinpath("Makefile").write_text(
            "verify.partial.unit:\n\t@printf '# tests 5\\n'\n", encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.partial.unit", self.root, self.root / "partial.log",
        )
        self.assertEqual(0, result["returncode"])
        self.assertEqual("failed", result["status"])

    def test_existing_frontend_make_producer_has_attributable_execution(self):
        result = incremental._run_make_target(
            "verify.frontend.action_view_route_lease_race.unit",
            ROOT, self.root / "native-frontend.log",
        )
        self.assertEqual(0, result["returncode"])
        self.assertEqual("passed", result["status"])
        self.assertEqual("tap-summary", result["testSummarySource"])
        self.assertEqual(1, result["testPassedCount"])
        self.assertEqual(1, result["testCount"])

    def test_final_aggregate_summary_supersedes_inner_runner_summaries(self) -> None:
        metrics = incremental.test_execution_metrics(
            "Ran 1 test in 0.001s\n\nOK\n"
            "[changed-tests] PASS tests=17 modules=3 reused=2 executed=1\n"
        )
        self.assertEqual(17, metrics["testCount"])
        self.assertEqual(17, metrics["testCollectedCount"])
        self.assertEqual("runner-summary", metrics["testSummarySource"])

    def test_static_target_does_not_need_a_fabricated_test_count(self) -> None:
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.static.guard:\n"
            "\t@printf 'contract assertion passed\\n'\n",
            encoding="utf-8",
        )
        result = incremental._run_make_target(
            "verify.static.guard",
            self.root,
            self.root / "static-guard.log",
        )
        self.assertEqual("static", result["executionKind"])
        self.assertEqual("passed", result["status"])
        self.assertEqual(0, result["testCount"])

    def test_contract_v2_render_matrix_is_classified_as_static_proof(self) -> None:
        self.assertEqual(
            "static",
            incremental.target_execution_kind(
                "verify.frontend.contract_v2_render_authority.unit"
            ),
        )
        self.assertEqual(
            "static",
            incremental.target_execution_kind(
                "verify.intake_autosave.contract.unit"
            ),
        )

    def test_reusable_check_targets_are_not_executed(self) -> None:
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            reusable={FRONTEND_SOURCE_TARGETS[0]},
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            [row["target"] for row in receipt["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertEqual(
            receipt["targetOrder"],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertEqual(
            receipt["executionTargetOrder"],
            list(FRONTEND_SOURCE_TARGETS[1:]),
        )
        self.assertTrue(receipt["targetResults"][0]["reusedFrom"])
        self.assertNotIn("reusedFrom", receipt["targetResults"][1])
        self.assertEqual(receipt["requiredTargets"], list(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(receipt["reusedTargets"], [FRONTEND_SOURCE_TARGETS[0]])
        self.assertEqual(receipt["reusedTargetCount"], 1)
        self.assertEqual(receipt["executedTargetCount"], 2)
        self.assertTrue(receipt["verificationPassed"])

    def test_reusable_check_results_require_materialized_log_evidence(self) -> None:
        checks = {
            "complete": {
                "target": "verify.example",
                "status": "reusable",
                "test_count": 2,
                "source_receipt": ".runtime/agent-runs/TEST/example.json",
                "source_log": ".runtime/example.log",
                "source_log_sha256": "a" * 64,
            },
            "incomplete": {
                "target": "verify.missing",
                "status": "reusable",
                "test_count": 1,
            },
        }
        self.assertEqual(
            set(incremental.reusable_check_results(checks)),
            {"verify.example"},
        )

    def test_all_reusable_check_targets_pass_without_running_make(self) -> None:
        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            side_effect=AssertionError("reusable checks must not rerun"),
        ):
            code, receipt = self.execute(
                registered=set(FRONTEND_SOURCE_TARGETS),
                reusable=set(FRONTEND_SOURCE_TARGETS),
            )
        self.assertEqual(code, 0)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(
            [row["target"] for row in receipt["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertTrue(
            all(row.get("reusedFrom") for row in receipt["targetResults"])
        )
        self.assertEqual(receipt["reusedTargets"], list(FRONTEND_SOURCE_TARGETS))
        self.assertFalse(receipt["testsRun"])
        self.assertEqual(receipt["executedTargetCount"], 0)
        self.assertTrue(receipt["verificationPassed"])

    def test_mixed_execution_receipt_reuses_completely_on_identical_rerun(self) -> None:
        identity = {
            "head": "a" * 40,
            "tree": "c" * 40,
            "worktreeClean": True,
            "runtimeTreeSha256": "d" * 64,
            "authoritySha256": {"planner.py": "b" * 64},
        }
        first_code, first = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            reusable={FRONTEND_SOURCE_TARGETS[0]},
            identity=identity,
        )
        self.assertEqual(first_code, 0)
        self.assertEqual(
            [row["target"] for row in first["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertEqual(first["executedTargetCount"], 2)
        self.assertEqual(first["reusedTargetCount"], 1)

        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            side_effect=AssertionError("complete mixed receipt must be reusable"),
        ):
            second_code, second = self.execute(
                registered=set(FRONTEND_SOURCE_TARGETS),
                identity=identity,
            )
        self.assertEqual(second_code, 0)
        self.assertTrue(second["reused"])
        self.assertEqual(second["executedTargetCount"], 0)
        self.assertEqual(second["reusedTargetCount"], len(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(second["targetResults"], [])

    def test_product_fact_target_receives_exact_planned_scopes(self) -> None:
        target = "verify.product.fact_closure.orm"
        path = "addons/smart_construction_core/views/a.xml"
        self.root.joinpath(path).parent.mkdir(parents=True, exist_ok=True)
        self.root.joinpath(path).write_text("<odoo/>\n", encoding="utf-8")
        configuration = {
            "paths": [path],
            "scope": "configuration",
            "padding": "scope-" * 22000,
        }
        self.assertGreater(
            len(json.dumps(configuration, separators=(",", ":")).encode()),
            131000,
        )
        native = {"mapping_status": "ready", "scope": "field"}
        digest = "d" * 64
        scope = {
            "target": target,
            "selector": (
                "*/smart_construction_core:TestScenarioDirectInitialization."
                "test_installed_database_facts_match_contract"
            ),
            "paths": [path],
            "configuration_fact_scope": configuration,
            "native_field_scope": native,
            "scope_sha256": digest,
            "residual_runtime_paths": [],
            "product_fact_only": True,
        }
        calls = []

        def run_target(
            target,
            root,
            log_path,
            *,
            environment=None,
            **_kwargs,
        ):
            calls.append(environment)
            self.assertTrue(
                environment["SC_CONFIGURATION_FACT_SCOPE"].startswith(
                    "zlib-base64:"
                )
            )
            self.assertEqual(
                json.loads(
                    decode_scope(
                        environment["SC_CONFIGURATION_FACT_SCOPE"]
                    )
                ),
                configuration,
            )
            subprocess.run(
                ["/bin/true"],
                env={**os.environ, **environment},
                check=True,
            )
            log_path.write_text(
                "[product.fact.closure] VERIFIED "
                f"selector={scope['selector']} "
                f"scope_sha256={digest}\n",
                encoding="utf-8",
            )
            return {
                "target": target,
                "command": ["make", "--no-print-directory", target],
                "status": "passed",
                "returncode": 0,
                "durationSeconds": 0.0,
                "log": str(log_path),
                "logSha256": hashlib.sha256(
                    log_path.read_bytes()
                ).hexdigest(),
            }

        receipt_dir = self.root / "product-scope-receipt"
        with (
            mock.patch.object(
                incremental,
                "product_fact_closure_scope_for_iteration",
                return_value=scope,
            ),
            mock.patch.object(
                incremental,
                "iteration_path_targets",
                return_value={path: {target}},
            ),
            mock.patch.object(
                incremental,
                "_run_make_target",
                side_effect=run_target,
            ),
        ):
            code = execute_targets(
                [path],
                root=self.root,
                prepared_targets=[target],
                registered_targets={target},
                non_reusable_targets={target},
                receipt_dir=receipt_dir,
                worktree_identity={
                    "head": "a" * 40,
                    "worktreeClean": True,
                    "authoritySha256": {
                        "planner.py": "b" * 64,
                    },
                },
            )
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            json.loads(
                decode_scope(calls[0]["SC_CONFIGURATION_FACT_SCOPE"])
            ),
            configuration,
        )
        self.assertEqual(
            json.loads(
                decode_scope(calls[0]["SC_NATIVE_FIELD_SCOPE"])
            ),
            native,
        )
        receipt = json.loads(
            (receipt_dir / "receipt.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            receipt["targetResults"][0]["scopeSha256"],
            digest,
        )
        self.assertEqual(
            receipt["productFactScope"]["scopeSha256"],
            digest,
        )
        mismatch_dir = self.root / "product-scope-mismatch"

        def run_wrong_scope(
            target,
            root,
            log_path,
            **_kwargs,
        ):
            log_path.write_text(
                "[product.fact.closure] VERIFIED "
                f"selector={scope['selector']} "
                f"scope_sha256={'f' * 64}\n",
                encoding="utf-8",
            )
            return {
                "target": target,
                "command": ["make", "--no-print-directory", target],
                "status": "passed",
                "returncode": 0,
                "durationSeconds": 0.0,
                "log": str(log_path),
                "logSha256": hashlib.sha256(
                    log_path.read_bytes()
                ).hexdigest(),
            }

        with (
            mock.patch.object(
                incremental,
                "product_fact_closure_scope_for_iteration",
                return_value=scope,
            ),
            mock.patch.object(
                incremental,
                "iteration_path_targets",
                return_value={path: {target}},
            ),
            mock.patch.object(
                incremental,
                "_run_make_target",
                side_effect=run_wrong_scope,
            ),
        ):
            mismatch_code = execute_targets(
                [path],
                root=self.root,
                prepared_targets=[target],
                registered_targets={target},
                non_reusable_targets={target},
                receipt_dir=mismatch_dir,
                worktree_identity={
                    "head": "a" * 40,
                    "worktreeClean": True,
                    "authoritySha256": {
                        "planner.py": "b" * 64,
                    },
                },
            )
        self.assertNotEqual(mismatch_code, 0)
        mismatch = json.loads(
            (mismatch_dir / "receipt.json").read_text(encoding="utf-8")
        )
        self.assertEqual(mismatch["status"], "failed")
        self.assertEqual(
            mismatch["targetResults"][0]["reason"],
            "product fact closure scope differs from plan",
        )

    def test_tsx_execution_uses_the_same_base_targets(self) -> None:
        path = "frontend/apps/web/src/NewSurface.tsx"
        self.root.joinpath(path).write_text("export const probe = true;\n", encoding="utf-8")
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            paths=[path],
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            [row["target"] for row in receipt["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertTrue(receipt["verificationPassed"])

    def test_shared_ui_source_execution_includes_base_and_focused_checks(self) -> None:
        path = "frontend/packages/ui/src/components/Probe.tsx"
        self.root.joinpath(path).parent.mkdir(parents=True)
        self.root.joinpath(path).write_text("export const probe = true;\n", encoding="utf-8")
        self.root.joinpath("Makefile").write_text(
            self.root.joinpath("Makefile").read_text(encoding="utf-8")
            + "verify.frontend.primitive_adapter.unit:\n"
            "\t@printf 'primitive adapter executed PASS cases=1\\n'\n"
            "verify.frontend.page_pattern_reference_parity.unit:\n"
            "\t@printf 'page pattern executed PASS cases=1\\n'\n",
            encoding="utf-8",
        )
        required = set(select_targets([path]))
        code, receipt = self.execute(registered=required, paths=[path])
        self.assertEqual(code, 0)
        self.assertTrue(set(FRONTEND_SOURCE_TARGETS).issubset(receipt["requiredTargets"]))
        self.assertIn("verify.frontend.primitive_adapter.unit", receipt["requiredTargets"])
        self.assertTrue(receipt["verificationPassed"])

    def test_missing_run_registration_is_owned_by_the_planner(self) -> None:
        code, receipt = self.execute(registered={"verify.frontend.lint.src"})
        self.assertEqual(code, 0)
        self.assertEqual(receipt["status"], "passed")
        self.assertEqual(receipt["registrationMode"], "planner_managed")
        self.assertEqual(
            receipt["registrationMissingTargets"],
            [
                "verify.frontend.systemic.convergence.static",
                "verify.frontend.typecheck.strict",
            ],
        )
        self.assertEqual(
            [row["target"] for row in receipt["targetResults"]],
            list(FRONTEND_SOURCE_TARGETS),
        )
        self.assertEqual(receipt["notRunTargets"], [])
        self.assertTrue(receipt["testsRun"])
        self.assertTrue(receipt["verificationPassed"])

    def test_identical_clean_execution_reuses_verified_receipt_without_rerun(self) -> None:
        identity = {
            "head": "a" * 40,
            "worktreeClean": True,
            "authoritySha256": {"planner.py": "b" * 64},
        }
        first_code, first = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity=identity,
        )
        self.assertEqual(first_code, 0)
        self.assertFalse(first["reused"])
        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            side_effect=AssertionError("reusable execution must not rerun targets"),
        ):
            second_code, second = self.execute(
                registered=set(FRONTEND_SOURCE_TARGETS),
                identity=identity,
            )
        self.assertEqual(second_code, 0)
        self.assertTrue(second["reused"])
        self.assertEqual(second["status"], "passed")
        self.assertEqual(second["reusedTargetCount"], len(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(second["targetResults"], [])
        self.assertFalse(second["testsRun"])
        self.assertTrue(second["verificationPassed"])
        self.assertEqual(second["sourceReceipt"], "receipt-0/receipt.json")

    def test_equivalent_dirty_and_clean_identity_reuses_verified_receipt(self) -> None:
        clean = {
            "head": "a" * 40,
            "worktreeClean": True,
            "runtimeTreeSha256": "c" * 64,
            "authoritySha256": {"planner.py": "b" * 64},
        }
        dirty = {**clean, "worktreeClean": False}
        first_code, first = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity=dirty,
        )
        self.assertEqual(first_code, 0)
        self.assertFalse(first["reused"])
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity=clean,
        )
        self.assertEqual(code, 0)
        self.assertTrue(receipt["reused"])
        self.assertEqual(receipt["targetResults"], [])
        self.assertEqual(receipt["sourceReceipt"], "receipt-0/receipt.json")

    def test_changed_runtime_tree_does_not_reuse_verified_receipt(self) -> None:
        identity = {
            "head": "a" * 40,
            "worktreeClean": True,
            "runtimeTreeSha256": "c" * 64,
            "authoritySha256": {"planner.py": "b" * 64},
        }
        self.execute(registered=set(FRONTEND_SOURCE_TARGETS), identity=identity)
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity={**identity, "runtimeTreeSha256": "d" * 64},
        )
        self.assertEqual(code, 0)
        self.assertFalse(receipt["reused"])
        self.assertTrue(receipt["targetResults"])

    def test_tampered_target_log_invalidates_reuse(self) -> None:
        identity = {
            "head": "a" * 40,
            "worktreeClean": True,
            "authoritySha256": {"planner.py": "b" * 64},
        }
        _, first = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity=identity,
        )
        log = self.root / first["targetResults"][0]["log"]
        log.write_text("tampered\n", encoding="utf-8")
        code, second = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            identity=identity,
        )
        self.assertEqual(code, 0)
        self.assertFalse(second["reused"])
        self.assertTrue(second["targetResults"])

    def test_unchanged_recorded_failure_blocks_instead_of_blind_retry(self) -> None:
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            blocked={"verify.frontend.typecheck.strict"},
        )
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["blockedTargets"], ["verify.frontend.typecheck.strict"])
        self.assertEqual(receipt["targetResults"], [])

    def test_system_node_does_not_require_a_fake_npm_node_binary(self):
        with mock.patch.object(incremental.shutil, "which", return_value="/usr/bin/node"):
            self.assertEqual(incremental.environment_blockers(self.root,
                ["verify.native_sidebar.scene_contract.unit"]), [])

    def test_missing_system_node_still_blocks_its_actual_consumer(self):
        with mock.patch.object(incremental.shutil, "which", return_value=None):
            self.assertEqual(incremental.environment_blockers(self.root,
                ["verify.native_sidebar.scene_contract.unit"]), ["PATH:node"])
            self.assertEqual(incremental.environment_blockers(self.root,
                ["verify.intent.execution_boundary.guard"]), [])

    def test_missing_frontend_toolchain_blocks_before_target_execution(self) -> None:
        self.root.joinpath("frontend/apps/web/node_modules/.bin/eslint").unlink()
        code, receipt = self.execute(registered=set(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(
            receipt["environmentMissing"],
            ["frontend/apps/web/node_modules/.bin/eslint"],
        )
        self.assertEqual(receipt["targetResults"], [])
        self.assertEqual(receipt["notRunTargets"], list(FRONTEND_SOURCE_TARGETS))

    def test_no_relevant_l2_is_not_run_not_pass(self) -> None:
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            paths=["docs/record.md"],
        )
        self.assertEqual(code, 0)
        self.assertEqual(receipt["status"], "not_run")
        self.assertFalse(receipt["testsRun"])
        self.assertFalse(receipt["verificationPassed"])

    def test_unknown_producer_alias_is_blocked_by_real_executor(self) -> None:
        path = "scripts/ci/test_lane_telemetry.py.unregistered"
        code, receipt = self.execute(registered={"verify.lane.telemetry.unit"}, paths=[path])
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["unmappedPaths"], [path])
        self.assertEqual(receipt["targetResults"], [])
        self.assertFalse(receipt["verificationPassed"])

    def test_pure_unmapped_source_is_blocked_with_nonzero_exit(self) -> None:
        path = "addons/smart_core/models/example.py"
        code, receipt = self.execute(
            registered=set(FRONTEND_SOURCE_TARGETS),
            paths=[path],
        )
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(receipt["unmappedPaths"], [path])
        self.assertEqual(receipt["requiredTargets"], [])
        self.assertEqual(receipt["targetResults"], [])
        self.assertFalse(receipt["testsRun"])
        self.assertFalse(receipt["verificationPassed"])

    def test_target_failure_is_failed_and_preserves_nonzero_exit(self) -> None:
        self.root.joinpath("Makefile").write_text(
            "verify.frontend.lint.src:\n"
            "\t@printf 'lint check executed\\n'\n"
            "verify.frontend.systemic.convergence.static:\n"
            "\t@printf 'systemic static executed\\n'\n"
            "verify.frontend.typecheck.strict:\n"
            "\t@exit 7\n",
            encoding="utf-8",
        )
        code, receipt = self.execute(registered=set(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(code, 1)
        self.assertEqual(receipt["status"], "failed")
        self.assertNotEqual(receipt["targetResults"][-1]["returncode"], 0)
        self.assertEqual(receipt["notRunTargets"], ["verify.frontend.systemic.convergence.static"])
        self.assertFalse(receipt["verificationPassed"])

    def test_interruption_is_distinct_from_failure_and_not_pass(self) -> None:
        interrupted = {
            "target": "verify.frontend.lint.src",
            "command": ["make", "--no-print-directory", "verify.frontend.lint.src"],
            "status": "interrupted",
            "returncode": 130,
            "durationSeconds": 0.1,
            "log": "receipt/interrupted.log",
            "logSha256": "a" * 64,
        }
        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            return_value=interrupted,
        ):
            code, receipt = self.execute(registered=set(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(code, 130)
        self.assertEqual(receipt["status"], "interrupted")
        self.assertEqual(receipt["executedTargetCount"], 1)
        self.assertFalse(receipt["verificationPassed"])

    def test_target_start_failure_is_blocked_not_failed(self) -> None:
        blocked = {
            "target": "verify.frontend.lint.src",
            "command": ["make", "--no-print-directory", "verify.frontend.lint.src"],
            "status": "blocked",
            "returncode": None,
            "durationSeconds": 0.1,
            "reason": "make could not start",
            "log": "receipt/blocked.log",
            "logSha256": "b" * 64,
        }
        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            return_value=blocked,
        ):
            code, receipt = self.execute(registered=set(FRONTEND_SOURCE_TARGETS))
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertEqual(
            receipt["notRunTargets"],
            ["verify.frontend.systemic.convergence.static", "verify.frontend.typecheck.strict"],
        )
        self.assertFalse(receipt["verificationPassed"])


class IncrementalExecutionIdentityTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.name", "Codex Test"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.email", "codex@example.invalid"],
            check=True,
        )
        self.authority = self.root / "planner.py"
        self.authority.write_text("one\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "base"], check=True)

    def test_clean_head_identity_binds_head_and_authority_bytes(self) -> None:
        identity = current_identity(self.root, (self.authority,))
        self.assertEqual(identity["head"], subprocess.check_output(
            ["git", "-C", str(self.root), "rev-parse", "HEAD"],
            text=True,
        ).strip())
        self.assertTrue(identity["worktreeClean"])
        self.assertEqual(len(identity["authoritySha256"]["planner.py"]), 64)

    def test_committed_runtime_digest_matches_clean_worktree(self) -> None:
        head = subprocess.check_output(
            ["git", "-C", str(self.root), "rev-parse", "HEAD"],
            text=True,
        ).strip()
        identity = current_identity(self.root, (self.authority,))
        self.assertEqual(
            identity["runtimeTreeSha256"],
            committed_runtime_tree_sha256(self.root, head),
        )

    def test_dirty_worktree_hashes_current_runtime_bytes(self) -> None:
        clean = current_identity(self.root, (self.authority,))
        self.authority.write_text("two\n", encoding="utf-8")
        dirty = current_identity(self.root, (self.authority,))
        self.assertFalse(dirty["worktreeClean"])
        self.assertNotEqual(clean["runtimeTreeSha256"], dirty["runtimeTreeSha256"])

    def test_committing_equivalent_dirty_runtime_keeps_reuse_identity(self) -> None:
        self.authority.write_text("two\n", encoding="utf-8")
        dirty = current_identity(self.root, (self.authority,))
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "source"], check=True)
        clean = current_identity(self.root, (self.authority,))
        self.assertTrue(clean["worktreeClean"])
        self.assertNotEqual(dirty["head"], clean["head"])
        self.assertEqual(reuse_identity(dirty), reuse_identity(clean))

    def test_bookkeeping_commit_keeps_runtime_reuse_identity(self) -> None:
        before = current_identity(self.root, (self.authority,))
        (self.root / "docs").mkdir()
        (self.root / "docs/record.md").write_text("record\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "docs"], check=True)
        after = current_identity(self.root, (self.authority,))
        self.assertNotEqual(before["head"], after["head"])
        self.assertEqual(reuse_identity(before), reuse_identity(after))

    def test_runtime_source_commit_changes_reuse_identity(self) -> None:
        before = current_identity(self.root, (self.authority,))
        self.authority.write_text("two\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "source"], check=True)
        after = current_identity(self.root, (self.authority,))
        self.assertNotEqual(reuse_identity(before), reuse_identity(after))


class InterruptedExecutionResumeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.name", "Codex Test"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(self.root), "config", "user.email", "codex@example.invalid"],
            check=True,
        )
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        source.parent.mkdir(parents=True)
        source.write_text("<template />\n", encoding="utf-8")
        safe_sync = self.root / "scripts/ops/safe_branch_sync_main.py"
        safe_sync.parent.mkdir(parents=True)
        safe_sync.write_text("VERSION = 1\n", encoding="utf-8")
        self.root.joinpath(".gitignore").write_text(".runtime/\n", encoding="utf-8")
        binaries = self.root / "frontend/apps/web/node_modules/.bin"
        binaries.mkdir(parents=True)
        for tool in ("eslint", "vue-tsc", "esbuild"):
            binary = binaries / tool
            binary.write_text("#!/bin/sh\n", encoding="utf-8")
            binary.chmod(0o755)
        self.root.joinpath("Makefile").write_text(
            "verify.frontend.lint.src:\n"
            "\t@printf 'lint check executed\\n'\n"
            "verify.frontend.systemic.convergence.static:\n"
            "\t@printf 'systemic static executed\\n'\n"
            "verify.frontend.typecheck.strict:\n"
            "\t@printf 'typecheck executed\\n'\n"
            "verify.workspace.branch.sync-main:\n"
            "\t@printf 'sync check executed\\n'\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "base"], check=True)
        self.state_patch = mock.patch(
            "scripts.verify.frontend_dev_incremental.write_state"
        )
        self.state_patch.start()
        self.addCleanup(self.state_patch.stop)
        self.paths = [
            "frontend/apps/web/src/NewSurface.vue",
            "scripts/ops/safe_branch_sync_main.py",
        ]

    def _execute(
        self,
        directory: str,
        *,
        interrupted: bool,
        failed_target: str | None = None,
        non_reusable_targets: set[str] | None = None,
    ) -> dict:
        calls = []

        def run_target(target: str, root: Path, log_path: Path) -> dict:
            calls.append(target)
            if failed_target and target == failed_target:
                status = "failed"
            elif interrupted and target == "verify.workspace.branch.sync-main":
                status = "interrupted"
            else:
                status = "passed"
            log_path.write_text(f"{target}:{status}\n", encoding="utf-8")
            return {
                "target": target,
                "command": ["make", "--no-print-directory", target],
                "status": status,
                "returncode": 0 if status == "passed" else (1 if status == "failed" else 130),
                "durationSeconds": 0.1,
                "log": str(log_path),
                "logSha256": hashlib.sha256(log_path.read_bytes()).hexdigest(),
            }

        with mock.patch(
            "scripts.verify.frontend_dev_incremental._run_make_target",
            side_effect=run_target,
        ):
            code = execute_targets(
                self.paths,
                root=self.root,
                non_reusable_targets=non_reusable_targets,
                registered_targets={
                    "verify.frontend.lint.src",
                    "verify.frontend.typecheck.strict",
                    "verify.workspace.branch.sync-main",
                },
                receipt_dir=self.root
                / ".runtime/frontend-dev-validation/executions"
                / directory,
                worktree_identity=incremental.current_execution_identity(self.root),
            )
        receipt = json.loads(
            (
                self.root
                / ".runtime/frontend-dev-validation/executions"
                / directory
                / "receipt.json"
            ).read_text(encoding="utf-8")
        )
        receipt["_code"] = code
        receipt["_calls"] = calls
        return receipt

    def test_interrupted_prefix_is_resumed_and_changed_target_is_rechecked(self) -> None:
        first = self._execute("first", interrupted=True)
        self.assertEqual(first["_code"], 130)
        self.assertEqual(first["status"], "interrupted")

        safe_sync = self.root / "scripts/ops/safe_branch_sync_main.py"
        safe_sync.write_text("VERSION = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "tool"], check=True)

        second = self._execute("second", interrupted=False)
        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["status"], "passed")
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["executedTargetCount"], 1)
        self.assertEqual(second["reusedTargetCount"], 3)
        self.assertEqual(
            second["sourceReceipt"],
            ".runtime/frontend-dev-validation/executions/first/receipt.json",
        )
        self.assertTrue(
            all(
                row.get("reusedFrom") == second["sourceReceipt"]
                for row in second["targetResults"]
                if row["target"] != "verify.workspace.branch.sync-main"
            )
        )

    def test_dirty_non_runtime_path_does_not_block_same_head_resume(self) -> None:
        first = self._execute("first", interrupted=True)
        self.assertEqual(first["_code"], 130)
        docs = self.root / "docs/notes.md"
        docs.parent.mkdir(parents=True)
        docs.write_text("uncommitted bookkeeping\n", encoding="utf-8")

        receipt, head, rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.frontend.lint.src"],
        )

        self.assertEqual(
            receipt,
            self.root
            / ".runtime/frontend-dev-validation/executions/first/receipt.json",
        )
        self.assertEqual(head, first["identity"]["head"])
        self.assertEqual(set(rows), {"verify.frontend.lint.src"})

    def test_dirty_candidate_same_identity_resumes_passed_prefix(self) -> None:
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        source.write_text("<template><main /></template>\n", encoding="utf-8")
        safe_sync = self.root / "scripts/ops/safe_branch_sync_main.py"
        safe_sync.write_text("VERSION = 2\n", encoding="utf-8")
        self.assertFalse(current_identity(self.root)["worktreeClean"])

        first = self._execute("first", interrupted=True)
        self.assertEqual(first["_code"], 130)
        second = self._execute("second", interrupted=False)

        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["executedTargetCount"], 1)
        self.assertEqual(second["reusedTargetCount"], 3)
        self.assertEqual(
            second["sourceReceipt"],
            ".runtime/frontend-dev-validation/executions/first/receipt.json",
        )

    def test_same_head_change_only_invalidates_selected_targets(self) -> None:
        first = self._execute("first", interrupted=False)
        self.assertEqual(first["_code"], 0)
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        source.write_text("<template><div /></template>\n", encoding="utf-8")

        safe_receipt, _, safe_rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.workspace.branch.sync-main"],
        )
        self.assertEqual(
            safe_receipt,
            self.root
            / ".runtime/frontend-dev-validation/executions/first/receipt.json",
        )
        self.assertEqual(set(safe_rows), {"verify.workspace.branch.sync-main"})

        changed_receipt, _, changed_rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.frontend.lint.src"],
        )
        self.assertIsNone(changed_receipt)
        self.assertEqual(changed_rows, {})

    def test_target_input_digest_invalidates_a_changed_selected_file(self) -> None:
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        trigger_paths = ["frontend/apps/web/src/NewSurface.vue"]
        before = incremental.target_input_sha256(self.root, trigger_paths)
        source.write_text("<template><section /></template>\n", encoding="utf-8")
        after = incremental.target_input_sha256(self.root, trigger_paths)
        self.assertNotEqual(before, after)

    def test_changed_path_invalidation_is_layer_agnostic(self) -> None:
        cases = (
            (
                "frontend/apps/web/src/NewSurface.vue",
                "verify.frontend.lint.src",
            ),
            (
                "addons/smart_core/delivery/menu_service.py",
                "verify.backend.navigation_delivery.unit",
            ),
            (
                ".agent/EXECUTION_PITFALLS.md",
                "verify.agent.pitfalls.unit",
            ),
        )
        originals = {}
        for path, _target in cases:
            file = self.root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("version = 1\n", encoding="utf-8")
            originals[path] = file.read_text(encoding="utf-8")
        receipt_identity = current_identity(self.root)
        receipt_head = receipt_identity["head"]
        receipt = {
            "changedPathSha256": incremental.source_path_manifest(
                self.root,
                [path for path, _target in cases],
            ),
        }
        for path, expected_target in cases:
            with self.subTest(layer=path):
                file = self.root / path
                file.write_text("version = 2\n", encoding="utf-8")
                with mock.patch.object(
                    incremental,
                    "select_iteration_targets",
                    side_effect=lambda paths, **kwargs: (
                        [expected_target] if path in paths else []
                    ),
                ):
                    invalidated = incremental.invalidated_targets_since_receipt(
                        self.root,
                        receipt,
                        receipt_head,
                        receipt_identity,
                        current_identity(self.root),
                    )
                self.assertEqual(invalidated, {expected_target})
                file.write_text(originals[path], encoding="utf-8")

    def test_shared_contract_receipt_is_invalidated_by_contract_commit(self) -> None:
        contract = self.root / "frontend/apps/web/src/app/contracts/v2/schema.ts"
        contract.parent.mkdir(parents=True)
        contract.write_text("export const version = 1;\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "contract"], check=True)
        source_identity = incremental.current_execution_identity(self.root)
        target = "verify.frontend.canonical_form_presenter.unit"
        receipt_dir = (
            self.root / ".runtime/frontend-dev-validation/executions/backend-contract"
        )
        receipt_dir.mkdir(parents=True)
        log = receipt_dir / f"{target}.log"
        log.write_text("Ran 3 tests in 0.01s\nOK\n", encoding="utf-8")
        (receipt_dir / "receipt.json").write_text(json.dumps({
            "status": "passed",
            "verificationPassed": True,
            "channel": CHANNEL_BACKEND,
            "runId": "RUN",
            "identity": source_identity,
            "requiredTargets": [target],
            "targetResults": [{
                "target": target,
                "status": "passed",
                "returncode": 0,
                "log": log.relative_to(self.root).as_posix(),
                "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            }],
            "notRunTargets": [],
        }), encoding="utf-8")

        contract.write_text("export const version = 2;\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "contract change"], check=True)

        receipt, _, rows = incremental.resumable_receipt_results(
            self.root,
            ["frontend/apps/web/src/app/contracts/v2/schema.ts"],
            [target],
            identity=incremental.current_execution_identity(self.root),
            channel=CHANNEL_BACKEND,
            run_id="RUN",
        )
        self.assertIsNone(receipt)
        self.assertEqual({}, rows)

    def test_shared_contract_receipt_rejects_same_head_dirty_contract_change(self) -> None:
        contract = self.root / "frontend/apps/web/src/app/contracts/v2/schema.ts"
        contract.parent.mkdir(parents=True)
        contract.write_text("export const version = 1;\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "contract"], check=True)
        target = "verify.frontend.canonical_form_presenter.unit"
        receipt_dir = (
            self.root / ".runtime/frontend-dev-validation/executions/backend-contract-dirty"
        )
        receipt_dir.mkdir(parents=True)
        log = receipt_dir / f"{target}.log"
        log.write_text("Ran 3 tests in 0.01s\nOK\n", encoding="utf-8")
        identity = incremental.current_execution_identity(self.root)
        (receipt_dir / "receipt.json").write_text(json.dumps({
            "status": "passed",
            "verificationPassed": True,
            "channel": CHANNEL_BACKEND,
            "runId": "RUN",
            "identity": identity,
            "requiredTargets": [target],
            "targetResults": [{
                "target": target,
                "status": "passed",
                "returncode": 0,
                "log": log.relative_to(self.root).as_posix(),
                "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            }],
            "notRunTargets": [],
        }), encoding="utf-8")
        contract.write_text("export const version = 2;\n", encoding="utf-8")

        receipt, _, rows = incremental.resumable_receipt_results(
            self.root,
            ["frontend/apps/web/src/app/contracts/v2/schema.ts"],
            [target],
            identity=incremental.current_execution_identity(self.root),
            channel=CHANNEL_BACKEND,
            run_id="RUN",
        )
        self.assertIsNone(receipt)
        self.assertEqual({}, rows)

    def test_reverted_dirty_fix_cannot_survive_unrelated_commit(self) -> None:
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        original = source.read_text()
        source.write_text("<template><main /></template>\n")
        first = self._execute("first", interrupted=True)
        self.assertFalse(first["identity"]["worktreeClean"])
        source.write_text(original)
        self.root.joinpath("note.md").write_text("unrelated documentation\n")
        subprocess.run(["git", "-C", str(self.root), "add", "note.md"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "note"], check=True)
        second = self._execute("second", interrupted=False)
        self.assertEqual(second["_code"], 0)
        self.assertIn("verify.frontend.lint.src", second["_calls"])
        self.assertIn("verify.frontend.typecheck.strict", second["_calls"])
        self.assertEqual(second["reusedTargetCount"], 0)

    def test_clean_commit_of_same_runtime_identity_resumes_passed_prefix(self) -> None:
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        source.write_text("<template><main /></template>\n", encoding="utf-8")
        first = self._execute("first", interrupted=True)
        self.assertEqual(first["_code"], 130)

        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "-qm", "candidate"],
            check=True,
        )
        second = self._execute("second", interrupted=False)

        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["reusedTargetCount"], 3)

    def test_changed_verifier_authority_blocks_resume(self) -> None:
        self._execute("first", interrupted=True)
        authority = self.root / "make/frontend.mk"
        authority.parent.mkdir(parents=True)
        authority.write_text("# changed resume authority\n", encoding="utf-8")

        receipt, _, rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.frontend.lint.src"],
        )

        self.assertIsNone(receipt)
        self.assertEqual(rows, {})

    def test_non_ancestor_receipt_head_blocks_resume(self) -> None:
        self._execute("first", interrupted=True)
        source = self.root / "frontend/apps/web/src/NewSurface.vue"
        source.write_text("<template><div /></template>\n", encoding="utf-8")
        with mock.patch.object(incremental, "_is_ancestor", return_value=False):
            receipt, _, rows = incremental.resumable_receipt_results(
                self.root,
                self.paths,
                ["verify.frontend.lint.src"],
            )

        self.assertIsNone(receipt)
        self.assertEqual(rows, {})

    def test_rewritten_commit_with_same_runtime_identity_resumes(self) -> None:
        first = self._execute("first", interrupted=True)
        self.assertEqual(first["_code"], 130)
        environment = dict(
            incremental.os.environ,
            GIT_COMMITTER_DATE="2030-01-01T00:00:00+0000",
        )
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "--amend", "--no-edit", "--allow-empty"],
            check=True,
            env=environment,
        )

        receipt, _, rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.frontend.lint.src"],
        )

        self.assertIsNotNone(receipt)
        self.assertEqual(set(rows), {"verify.frontend.lint.src"})

    def test_complete_pass_is_preferred_over_newer_interrupted_receipt(self) -> None:
        complete = self._execute("complete", interrupted=False)
        self.assertEqual(complete["_code"], 0)

        safe_sync = self.root / "scripts/ops/safe_branch_sync_main.py"
        safe_sync.write_text("VERSION = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "-qm", "tool"],
            check=True,
        )
        interrupted = self._execute("interrupted", interrupted=True)
        self.assertEqual(interrupted["_code"], 130)

        receipt, head, rows = incremental.resumable_receipt_results(
            self.root,
            self.paths,
            ["verify.frontend.lint.src"],
        )
        self.assertEqual(
            receipt,
            self.root
            / ".runtime/frontend-dev-validation/executions/complete/receipt.json",
        )
        self.assertEqual(head, complete["identity"]["head"])
        self.assertEqual(set(rows), {"verify.frontend.lint.src"})

    def test_passed_receipt_reuses_unaffected_targets_after_source_change(self) -> None:
        first = self._execute("first", interrupted=False)
        self.assertEqual(first["_code"], 0)
        self.assertEqual(first["status"], "passed")

        safe_sync = self.root / "scripts/ops/safe_branch_sync_main.py"
        safe_sync.write_text("VERSION = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "tool"], check=True)

        second = self._execute("second", interrupted=False)
        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["status"], "passed")
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["executedTargetCount"], 1)
        self.assertEqual(second["reusedTargetCount"], 3)
        self.assertEqual(
            second["sourceReceipt"],
            ".runtime/frontend-dev-validation/executions/first/receipt.json",
        )

    def test_registry_audit_invalidated_by_selector_change_executes_and_fails(self) -> None:
        planner = self.root / "scripts/ci/backend_impact_plan.py"
        planner.parent.mkdir(parents=True)
        planner.write_text("VERSION = 1\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "-qm", "planner"],
            check=True,
        )
        self.paths.append("scripts/ci/backend_impact_plan.py")

        first = self._execute("registry-first", interrupted=False)
        self.assertEqual(first["_code"], 0)
        self.assertIn("verify.test.coverage.registry", first["_calls"])

        planner.write_text("VERSION = 2\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "commit", "-qm", "planner change"],
            check=True,
        )
        second = self._execute(
            "registry-second",
            interrupted=False,
            failed_target="verify.test.coverage.registry",
        )

        self.assertEqual(second["_code"], 1)
        self.assertEqual(second["status"], "failed")
        self.assertIn("verify.test.coverage.registry", second["_calls"])
        self.assertIn("verify.ci.workflow.contract", second["_calls"])
        self.assertNotIn("verify.frontend.lint.src", second["_calls"])
        self.assertIn("verify.frontend.lint.src", second["reusedTargets"])

    def test_new_unrelated_target_does_not_rerun_passed_business_targets(self) -> None:
        self.paths = ["frontend/apps/web/src/NewSurface.vue"]
        first = self._execute("first", interrupted=False)
        self.assertEqual(first["_code"], 0)
        self.paths.append("scripts/ops/safe_branch_sync_main.py")
        second = self._execute("second", interrupted=False)
        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["reusedTargetCount"], 3)

    def test_declared_stale_input_cannot_be_overridden_by_aggregate(self) -> None:
        self._execute("first", interrupted=False)
        target = "verify.workspace.branch.sync-main"
        second = self._execute("second", interrupted=False, non_reusable_targets={target})
        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["_calls"], [target])
        self.assertEqual(second["reusedTargetCount"], 3)

    def test_remaining_target_subset_reuses_only_verified_source_rows(self) -> None:
        self._execute("first", interrupted=False)
        target = "verify.frontend.typecheck.strict"
        receipt, _, rows = incremental.resumable_receipt_results(
            self.root, self.paths + ["docs/new-note.md"], [target],
        )
        self.assertIsNotNone(receipt)
        self.assertEqual([target], list(rows))
        source = json.loads(receipt.read_text())
        row = next(row for row in source["targetResults"] if row["target"] == target)
        (self.root / row["log"]).write_text("tampered\n")
        self.assertEqual({}, incremental.resumable_receipt_results(
            self.root, self.paths, [target],
        )[2])

    def test_failed_receipt_reuses_only_verified_passed_targets(self) -> None:
        first = self._execute(
            "first",
            interrupted=False,
            failed_target="verify.workspace.branch.sync-main",
        )
        self.assertEqual(first["_code"], 1)
        self.assertEqual(first["status"], "failed")

        second = self._execute("second", interrupted=False)
        self.assertEqual(second["_code"], 0)
        self.assertEqual(second["_calls"], ["verify.workspace.branch.sync-main"])
        self.assertEqual(second["reusedTargetCount"], 3)


class RunScopedPlannerTest(unittest.TestCase):
    def setUp(self):
        from scripts.verify.test_agent_run_context import RunContextTest
        self.fixture = RunContextTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def _install_checkpoint_authority(self) -> None:
        for path in incremental.CHECKPOINT_AUTHORITY_PATHS:
            self.fixture.write(path, (ROOT / path).read_text(encoding="utf-8"))

    def _write_checkpoint_receipt(
        self,
        head: str,
        changed_paths: list[str],
        *,
        baseline_sha: str,
        baseline_kind: str = "run_baseline",
        mutate=None,
        reused_only: bool = False,
    ) -> Path:
        fixture = self.fixture
        affected = incremental.select_iteration_targets(
            changed_paths,
            root=fixture.root,
            iteration_base=baseline_sha,
        )
        remote = incremental.remote_integration_targets(affected)
        targets = sorted(set(affected) - remote)
        folder = fixture.root / ".runtime/frontend-dev-validation/executions" / f"checkpoint-{head[:8]}"
        folder.mkdir(parents=True, exist_ok=True)
        result_rows = []
        for index, target in enumerate(targets):
            log = folder / f"{index}-{target}.log"
            log.write_text(f"{target}:passed\n", encoding="utf-8")
            result_rows.append({
                "target": target,
                "status": "passed",
                "returncode": 0,
                "log": str(log),
                "logSha256": hashlib.sha256(log.read_bytes()).hexdigest(),
                **({
                    "reusedFrom": ".runtime/prior/receipt.json",
                    "reuseReason": "verified passed target from prior execution",
                } if reused_only else {}),
            })
        receipt = {
            "schemaVersion": 1,
            "mode": "development_incremental_execution",
            "status": "passed",
            "verificationPassed": True,
            "testsRun": not reused_only,
            **({
                "reused": True,
                "executedTargetCount": 0,
                "reusedTargetCount": len(targets),
            } if reused_only else {}),
            "identity": {
                "head": head,
                "tree": fixture.git("rev-parse", f"{head}^{{tree}}"),
                "worktreeClean": True,
                "runtimeTreeSha256": committed_runtime_tree_sha256(fixture.root, head),
                "authoritySha256": {
                    path: hashlib.sha256(incremental._historical_blob(fixture.root, head, path)).hexdigest()
                    for path in incremental.CHECKPOINT_AUTHORITY_PATHS
                },
            },
            "changedPaths": changed_paths,
            "requiredTargets": targets,
            "deferredRemoteTargets": sorted(remote),
            "targetOrder": targets,
            "targetResults": result_rows,
            "notRunTargets": [],
            "iterationBaselineSha": baseline_sha,
            "iterationBaselineKind": baseline_kind,
        }
        if mutate is not None:
            mutate(receipt)
        path = folder / "receipt.json"
        path.write_text(json.dumps(receipt), encoding="utf-8")
        return path

    def test_nonempty_enterprise_scope_survives_historical_dictionary_replay(self):
        from scripts.ci.test_product_fact_closure_evidence import fixture as closure_fixture
        from scripts.dev import run_changed_odoo_tests

        repo = self.fixture
        self._install_checkpoint_authority()
        runtime = "addons/smart_core/core/system_init_dictionary_data_helper.py"
        regression = incremental.DICTIONARY_DELIVERY_TEST
        enterprise = "addons/smart_construction_core/services/enterprise_initialization_diagnosis.py"
        for module in ("smart_core", "smart_construction_core"):
            repo.write(f"addons/{module}/__manifest__.py", "{}")
        repo.write(runtime, "def _fetch_home_blocks(): return 1")
        test_class = "from odoo.tests import TransactionCase\nclass TestDictionaryScopeDelivery(TransactionCase):\n"
        repo.write(regression, test_class + "    def test_delivery(self): pass\n")
        repo.write(enterprise, "def diagnose(): return 1")
        repo.git("add", ".")
        repo.git("commit", "-qm", "baseline with installed dictionary consumers")
        base = repo.git("rev-parse", "HEAD")
        repo.run["baseline_sha"] = base
        repo.save()
        repo.write(enterprise, "def diagnose(): return 2")
        repo.git("add", ".")
        repo.git("commit", "-qm", "enterprise installation facts")
        checkpoint = repo.git("rev-parse", "HEAD")
        first_delta = incremental._committed_paths_between(repo.root, base, checkpoint)
        scope = incremental.product_fact_closure_scope_for_iteration(first_delta, root=repo.root)
        configuration = scope["configuration_fact_scope"]
        self.assertEqual(configuration["business_regressions"], ["enterprise"])
        self.assertEqual(configuration["head"], "WORKTREE")
        proof, log = closure_fixture(configuration_scope=configuration, native_field_scope=scope["native_field_scope"])
        proof["head"] = checkpoint
        attempt = repo.root / ".runtime/test-baseline/100"
        attempt.mkdir(parents=True)
        (attempt / "receipt.json").write_text(json.dumps(proof))
        (attempt / "odoo.log").write_bytes(log)
        self._write_checkpoint_receipt(checkpoint, first_delta, baseline_sha=base)

        repo.write(runtime, "def _fetch_home_blocks(): return 2")
        repo.write(regression, test_class + "    def test_delivery(self): self.assertEqual(self.env.company, self.env.user.company_id)\n")
        repo.git("add", ".")
        repo.git("commit", "-qm", "dictionary delivery correction")
        candidate = repo.git("rev-parse", "HEAD")
        paths = sorted([regression, runtime])
        local = incremental.select_iteration_targets(paths, root=repo.root, iteration_base=checkpoint)
        self.assertIn("verify.changed_tests.orm", local)
        self.assertNotIn("verify.product.fact_closure.orm", local)
        replay, remote = incremental._historical_iteration_partition(repo.root, candidate, paths, checkpoint)
        self.assertEqual(set(replay) | set(remote), set(local))
        aggregate = self._write_checkpoint_receipt(
            candidate, paths, baseline_sha=checkpoint, baseline_kind="verified_incremental_receipt")
        self.assertTrue(incremental._checkpoint_receipt_closed(repo.root, json.loads(aggregate.read_text())))
        self.assertEqual(iteration_scope(repo.root, repo.run), (candidate, "verified_incremental_receipt", []))
        self.assertEqual(run_changed_odoo_tests.plan(repo.root),
                         {"smart_construction_core": ["/smart_construction_core:TestDictionaryScopeDelivery"]})

        for changed in ({"base": "f" * 40}, {"business_regressions": []}):
            with self.subTest(changed=changed):
                drifted = {**scope, "configuration_fact_scope": {**configuration, **changed}}
                self.assertFalse(incremental.verified_checkpoint_closure(repo.root, checkpoint, drifted))
        bad_scope = {**configuration, "head": candidate}
        invalid, invalid_log = closure_fixture(configuration_scope=bad_scope, native_field_scope=scope["native_field_scope"])
        (attempt / "receipt.json").write_text(json.dumps({**invalid, "head": checkpoint}))
        (attempt / "odoo.log").write_bytes(invalid_log)
        self.assertFalse(incremental.verified_checkpoint_closure(repo.root, checkpoint, scope))
        (attempt / "receipt.json").write_text(json.dumps(proof))
        (attempt / "odoo.log").write_bytes(log + b"corrupted")
        fallback = incremental.select_iteration_targets(paths, root=repo.root, iteration_base=checkpoint)
        self.assertIn("verify.product.fact_closure.orm", fallback)
        self.assertNotIn("verify.changed_tests.orm", fallback)

    def test_registered_run_does_not_need_origin_or_reinventory_branch_history(self):
        fixture = self.fixture
        fixture.run['baseline_sha'] = fixture.git('rev-parse', 'HEAD')
        fixture.save()
        fixture.write('source/new.py', 'change')
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(iteration_plan(fixture.root), 0)
        self.assertIn('.agent/runs/TEST/run.json', output.getvalue())
        self.assertNotIn('branch_fallback', output.getvalue())
        self.assertNotIn('source/a.py', output.getvalue())
        self.assertIn('source/new.py', output.getvalue())

    def test_verified_ancestor_receipt_becomes_incremental_checkpoint(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        checkpoint_path = 'frontend/apps/web/src/Checkpoint.vue'
        latest_path = 'frontend/apps/web/src/Latest.vue'
        fixture.write(checkpoint_path, 'checkpoint')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'checkpoint')
        checkpoint = fixture.git('rev-parse', 'HEAD')
        checkpoint_paths = fixture.git(
            'diff', '--name-only', fixture.run['baseline_sha'], checkpoint
        ).splitlines()
        self._write_checkpoint_receipt(
            checkpoint,
            checkpoint_paths,
            baseline_sha=fixture.run['baseline_sha'],
            mutate=lambda receipt: receipt['targetResults'][0].update({
                'reusedFrom': '.runtime/agent-runs/TEST/source.json',
                'reuseReason': 'verified source row',
            }),
        )
        self.assertEqual(iteration_scope(fixture.root, fixture.run),
                         (checkpoint, "verified_incremental_receipt", []))
        self.assertEqual(iteration_scope(fixture.root, fixture.run, replay_closed_delta=True),
                         (fixture.run["baseline_sha"], "run_baseline", checkpoint_paths))
        fixture.write(latest_path, 'latest')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'latest')

        resolved_checkpoint, kind, paths = iteration_scope(fixture.root, fixture.run)
        self.assertEqual(resolved_checkpoint, checkpoint)
        self.assertEqual(kind, 'verified_incremental_receipt')
        self.assertEqual(paths, [latest_path])
        self.assertEqual(iteration_scope(fixture.root, fixture.run, replay_closed_delta=True)[2], [latest_path])

        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(iteration_plan(fixture.root), 0)
        payload = json.loads(output.getvalue().split('] ', 1)[1])
        self.assertEqual(payload['iterationBaselineSha'], checkpoint)
        self.assertEqual(payload['iterationBaselineKind'], 'verified_incremental_receipt')
        self.assertEqual(payload['changedPathCount'], 1)

    def test_all_reused_clean_receipt_is_a_closed_checkpoint(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        checkpoint_path = "frontend/apps/web/src/ReusedCheckpoint.vue"
        latest_path = "frontend/apps/web/src/ReusedLatest.vue"
        fixture.write(checkpoint_path, "checkpoint")
        fixture.git("add", ".")
        fixture.git("commit", "-qm", "reused checkpoint")
        checkpoint = fixture.git("rev-parse", "HEAD")
        checkpoint_paths = fixture.git(
            "diff", "--name-only", fixture.run["baseline_sha"], checkpoint
        ).splitlines()
        self._write_checkpoint_receipt(
            checkpoint,
            checkpoint_paths,
            baseline_sha=fixture.run["baseline_sha"],
            reused_only=True,
        )
        fixture.write(latest_path, "latest")
        fixture.git("add", ".")
        fixture.git("commit", "-qm", "latest after reused checkpoint")

        resolved, kind, paths = iteration_scope(fixture.root, fixture.run)
        self.assertEqual(resolved, checkpoint)
        self.assertEqual(kind, "verified_incremental_receipt")
        self.assertEqual(paths, [latest_path])

    def test_local_checkpoint_preserves_remote_module_obligations(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        fixture.write('addons/smart_core/models/user_activation.py', 'checkpoint')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'backend checkpoint')
        checkpoint = fixture.git('rev-parse', 'HEAD')
        paths = fixture.git('diff', '--name-only', fixture.run['baseline_sha'], checkpoint).splitlines()
        path = self._write_checkpoint_receipt(checkpoint, paths, baseline_sha=fixture.run['baseline_sha'])
        receipt = json.loads(path.read_text())
        identity = incremental.current_execution_identity(fixture.root)
        self.assertEqual(identity['authoritySha256'], receipt['identity']['authoritySha256'])
        self.assertTrue(receipt['deferredRemoteTargets'])
        self.assertNotIn('verify.smart_core.close_02.module_baseline', receipt['requiredTargets'])
        self.assertEqual(iteration_scope(fixture.root, fixture.run)[:2],
                         (checkpoint, 'verified_incremental_receipt'))
        mutations = {
            'missing remote obligation': lambda r: r.pop('deferredRemoteTargets'),
            'invented remote obligation': lambda r: r['deferredRemoteTargets'].append('verify.unknown.module_baseline'),
            'local test deferred': lambda r: r['deferredRemoteTargets'].append(r['requiredTargets'][0]),
            'local failure': lambda r: r['targetResults'][0].update(status='failed', returncode=1),
            'partial channel': lambda r: r.update(channel='backend'),
            'excluded check': lambda r: r.update(excludedTargets=[r['requiredTargets'][0]]),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                damaged = json.loads(json.dumps(receipt))
                mutate(damaged)
                path.write_text(json.dumps(damaged))
                self.assertEqual(iteration_scope(fixture.root, fixture.run)[:2],
                                 (fixture.run['baseline_sha'], 'run_baseline'))

    def test_incomplete_checkpoint_receipts_fall_back_to_run_baseline(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        checkpoint_path = 'frontend/apps/web/src/Checkpoint.vue'
        latest_path = 'frontend/apps/web/src/Latest.vue'
        fixture.write(checkpoint_path, 'checkpoint')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'checkpoint')
        checkpoint = fixture.git('rev-parse', 'HEAD')
        checkpoint_paths = fixture.git(
            'diff', '--name-only', fixture.run['baseline_sha'], checkpoint
        ).splitlines()
        fixture.write(latest_path, 'latest')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'latest')

        def assert_fallback(label: str, mutate) -> None:
            receipt_path = self._write_checkpoint_receipt(
                checkpoint,
                checkpoint_paths,
                baseline_sha=fixture.run['baseline_sha'],
                mutate=mutate,
            )
            resolved, kind, _ = iteration_scope(fixture.root, fixture.run)
            self.assertEqual(resolved, fixture.run['baseline_sha'], label)
            self.assertEqual(kind, 'run_baseline', label)
            receipt_path.unlink()

        assert_fallback('empty targetResults', lambda receipt: receipt.update({
            'targetResults': [],
        }))
        assert_fallback('missing target result', lambda receipt: receipt.update({
            'targetResults': receipt['targetResults'][1:],
        }))
        assert_fallback('forged pass result', lambda receipt: receipt['targetResults'][0].update({
            'status': 'failed',
            'returncode': 1,
        }))
        assert_fallback('open not-run closure', lambda receipt: receipt.update({
            'notRunTargets': list(receipt['requiredTargets']),
        }))
        assert_fallback('replaced runtime digest', lambda receipt: receipt['identity'].update({
            'runtimeTreeSha256': 'f' * 64,
        }))
        assert_fallback('replaced authority digest', lambda receipt: receipt['identity'][
            'authoritySha256'
        ].update({
            'make/frontend.mk': 'f' * 64,
        }))

    def test_broken_checkpoint_source_chain_falls_back_to_run_baseline(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        checkpoint_path = 'frontend/apps/web/src/Checkpoint.vue'
        latest_path = 'frontend/apps/web/src/Latest.vue'
        unreceipted_parent = fixture.git('rev-parse', 'HEAD')
        fixture.write(checkpoint_path, 'checkpoint')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'checkpoint')
        checkpoint = fixture.git('rev-parse', 'HEAD')
        checkpoint_paths = fixture.git(
            'diff', '--name-only', unreceipted_parent, checkpoint
        ).splitlines()
        self._write_checkpoint_receipt(
            checkpoint,
            checkpoint_paths,
            baseline_sha=unreceipted_parent,
            baseline_kind='verified_incremental_receipt',
        )
        fixture.write(latest_path, 'latest')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'latest')
        resolved, kind, _ = iteration_scope(fixture.root, fixture.run)
        self.assertEqual(resolved, fixture.run['baseline_sha'])
        self.assertEqual(kind, 'run_baseline')

    def test_historical_target_mapping_mismatch_falls_back_to_run_baseline(self):
        fixture = self.fixture
        self._install_checkpoint_authority()
        mapping_path = 'scripts/verify/frontend_dev_incremental.py'
        fixture.write(
            mapping_path,
            fixture.root.joinpath(mapping_path).read_text(encoding='utf-8')
            + (
                '\n_original_select_targets = select_targets\n'
                'def select_targets(paths):\n'
                '    return [target for target in _original_select_targets(paths) '
                'if target != "verify.frontend.typecheck.strict"]\n'
            ),
        )
        fixture.write('frontend/apps/web/src/Checkpoint.vue', 'checkpoint')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'checkpoint with changed mapping')
        checkpoint = fixture.git('rev-parse', 'HEAD')
        checkpoint_paths = fixture.git(
            'diff', '--name-only', fixture.run['baseline_sha'], checkpoint
        ).splitlines()
        self._write_checkpoint_receipt(
            checkpoint,
            checkpoint_paths,
            baseline_sha=fixture.run['baseline_sha'],
        )
        fixture.write('frontend/apps/web/src/Latest.vue', 'latest')
        fixture.git('add', '.')
        fixture.git('commit', '-qm', 'latest')
        resolved, kind, _ = iteration_scope(fixture.root, fixture.run)
        self.assertEqual(resolved, fixture.run['baseline_sha'])
        self.assertEqual(kind, 'run_baseline')

    def test_unverified_receipt_falls_back_to_run_baseline(self):
        fixture = self.fixture
        receipt_path = (
            fixture.root
            / '.runtime/frontend-dev-validation/executions/unverified/receipt.json'
        )
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps({
            'status': 'failed',
            'verificationPassed': False,
            'identity': {'head': fixture.git('rev-parse', 'HEAD'), 'worktreeClean': True},
        }), encoding='utf-8')
        checkpoint, kind, _ = iteration_scope(fixture.root, fixture.run)
        self.assertEqual(checkpoint, fixture.run['baseline_sha'])
        self.assertEqual(kind, 'run_baseline')

    def test_receipt_advice_never_claims_tests_ran(self):
        self.fixture.receipt()
        output = io.StringIO()
        with redirect_stdout(output): iteration_plan(self.fixture.root)
        self.assertIn('reusable', output.getvalue())
        self.assertIn('"testsRun": false', output.getvalue())

    def test_reusable_target_is_not_recommended_again(self):
        self.fixture.receipt()
        output = io.StringIO()
        with redirect_stdout(output): iteration_plan(self.fixture.root)
        payload = json.loads(output.getvalue().split('] ', 1)[1])
        self.assertIn('verify.test', payload['reusedTargets'])
        self.assertNotIn('verify.test', payload['targets'])

    def test_worktree_execution_passes_reusable_checks_to_the_executor(self):
        fixture = self.fixture
        with (
            mock.patch.object(
                incremental,
                "resolve_run",
                return_value=(".agent/runs/TEST/run.json", fixture.run),
            ),
            mock.patch.object(
                incremental,
                "iteration_scope",
                return_value=(fixture.run["baseline_sha"], "run_baseline", ["source/a.py"]),
            ),
            mock.patch.object(incremental, "select_targets", return_value=["verify.test"]),
            mock.patch.object(
                incremental,
                "check_states",
                return_value={
                    "unit": {
                        "target": "verify.test",
                        "status": "reusable",
                        "test_count": 2,
                        "source_receipt": ".runtime/agent-runs/TEST/unit.json",
                        "source_log": ".runtime/check.log",
                        "source_log_sha256": "a" * 64,
                    },
                },
            ),
            mock.patch.object(incremental, "execute_targets", return_value=0) as execute,
        ):
            self.assertEqual(incremental.execute_worktree(fixture.root), 0)
        self.assertEqual(execute.call_args.kwargs["reusable_targets"], {"verify.test"})
        self.assertEqual(
            execute.call_args.kwargs["reusable_results"]["verify.test"]["log"],
            ".runtime/check.log",
        )

    def test_clean_worktree_reuse_requires_verified_exact_receipt(self):
        fixture = self.fixture
        with (
            mock.patch.object(
                incremental,
                "resolve_run",
                return_value=(".agent/runs/TEST/run.json", fixture.run),
            ),
            mock.patch.object(
                incremental,
                "iteration_scope",
                return_value=(fixture.run["baseline_sha"], "run_baseline", ["source/a.py"]),
            ),
            mock.patch.object(incremental, "validation_exclusion_targets", return_value=set()),
            mock.patch.object(incremental, "select_targets", return_value=["verify.test"]),
            mock.patch.object(incremental, "check_states", return_value={}),
            mock.patch.object(
                incremental,
                "governed_environment_identity",
                return_value={"head": "a" * 40, "worktreeClean": True},
            ),
            mock.patch.object(
                incremental,
                "incremental_verified_receipt",
                return_value=fixture.root / ".runtime/exact/receipt.json",
            ) as verified,
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(incremental.reuse_clean_worktree(fixture.root), 0)
        self.assertIn("CLEAN_REUSE passed", output.getvalue())
        verified.assert_called_once()

    def test_clean_worktree_reuse_fails_closed_for_dirty_or_missing_evidence(self):
        fixture = self.fixture
        base = (
            mock.patch.object(
                incremental,
                "resolve_run",
                return_value=(".agent/runs/TEST/run.json", fixture.run),
            ),
            mock.patch.object(
                incremental,
                "iteration_scope",
                return_value=(fixture.run["baseline_sha"], "run_baseline", ["source/a.py"]),
            ),
            mock.patch.object(incremental, "validation_exclusion_targets", return_value=set()),
            mock.patch.object(incremental, "select_targets", return_value=["verify.test"]),
            mock.patch.object(incremental, "check_states", return_value={}),
        )
        for identity, receipt, reason in (
            ({"worktreeClean": False}, None, "worktree_dirty"),
            ({"worktreeClean": True}, None, "verified_exact_receipt_missing"),
        ):
            with self.subTest(reason=reason):
                with (
                    base[0], base[1], base[2], base[3], base[4],
                    mock.patch.object(
                        incremental,
                        "governed_environment_identity",
                        return_value=identity,
                    ),
                    mock.patch.object(
                        incremental,
                        "incremental_verified_receipt",
                        return_value=receipt,
                    ),
                    redirect_stdout(io.StringIO()) as output,
                ):
                    self.assertEqual(incremental.reuse_clean_worktree(fixture.root), 1)
                self.assertIn(reason, output.getvalue())

    def test_historical_iteration_reuses_the_executor_orm_coalescing(self):
        source = '''\
def select_iteration_targets(paths):
    return ["verify.owner.orm", "verify.child.orm"]

def remote_integration_targets(targets):
    return set()
'''
        with (
            mock.patch.object(incremental, "_historical_blob", return_value=source.encode()),
            mock.patch.object(
                incremental,
                "coalesce_orm_targets",
                return_value=(
                    ["verify.owner.orm"],
                    {"verify.child.orm": "verify.owner.orm"},
                ),
            ) as coalesce,
        ):
            local, remote = incremental._historical_iteration_partition(
                self.fixture.root,
                "a" * 40,
                ["source/a.py"],
            )
        self.assertEqual(local, ["verify.owner.orm"])
        self.assertEqual(remote, [])
        coalesce.assert_called_once_with(
            self.fixture.root,
            ["verify.owner.orm", "verify.child.orm"],
        )

    def test_worktree_execution_auto_registers_only_offline_affected_targets(self):
        fixture = self.fixture
        with (
            mock.patch.object(
                incremental,
                "resolve_run",
                return_value=(".agent/runs/TEST/run.json", fixture.run),
            ),
            mock.patch.object(
                incremental,
                "iteration_scope",
                return_value=(fixture.run["baseline_sha"], "run_baseline", ["source/a.py"]),
            ),
            mock.patch.object(
                incremental,
                "select_targets",
                return_value=["verify.alpha.unit", "verify.beta.orm"],
            ),
            mock.patch.object(incremental, "check_states", return_value={}),
            mock.patch.object(incremental, "execute_targets", return_value=0) as execute,
        ):
            self.assertEqual(incremental.execute_worktree(fixture.root), 0)

        self.assertEqual(
            execute.call_args.kwargs["registered_targets"],
            {"verify.alpha.unit", "verify.test"},
        )
        self.assertEqual(
            execute.call_args.kwargs["non_reusable_targets"],
            set(),
        )

    def test_runtime_readback_requires_current_evidence_but_unregistered_targets_can_reuse(self):
        fixture = self.fixture
        for kind in ("runtime", None, "offline", "unregistered"):
            with self.subTest(kind=kind):
                check = {"target": "verify.test"}
                if kind is not None:
                    check["kind"] = kind
                run = {**fixture.run, "checks": {} if kind == "unregistered" else {"unit": check}}
                with (
                    mock.patch.object(incremental, "resolve_run", return_value=("run.json", run)),
                    mock.patch.object(incremental, "iteration_scope", return_value=(
                        fixture.run["baseline_sha"], "run_baseline", ["source/a.py"])),
                    mock.patch.object(incremental, "select_targets", return_value=["verify.test"]),
                    mock.patch.object(incremental, "check_states", return_value=(
                        {} if kind == "unregistered" else {
                            "unit": {"target": "verify.test", "status": "not_run"}})),
                    mock.patch.object(incremental, "execute_targets", return_value=0) as execute,
                ):
                    self.assertEqual(incremental.execute_worktree(fixture.root), 0)
                self.assertEqual(
                    {"verify.test"} if kind in ("runtime", None) else set(),
                    execute.call_args.kwargs["non_reusable_targets"],
                )

    def test_unchanged_failure_is_blocked_not_blindly_retried(self):
        self.fixture.receipt('failed', 2)
        output = io.StringIO()
        with redirect_stdout(output): iteration_plan(self.fixture.root)
        payload = json.loads(output.getvalue().split('] ', 1)[1])
        self.assertIn('verify.test', payload['blockedTargets'])
        self.assertNotIn('verify.test', payload['targets'])

    def test_unmet_dependency_is_blocked_in_recommendations(self):
        self.fixture.second_check()
        output = io.StringIO()
        with redirect_stdout(output): iteration_plan(self.fixture.root)
        payload = json.loads(output.getvalue().split('] ', 1)[1])
        self.assertEqual(payload['recordedChecks']['second']['status'], 'blocked')
        self.assertIn('verify.test', payload['blockedTargets'])
        self.assertNotIn('verify.test', payload['targets'])

    def test_recorded_checks_do_not_execute_without_a_current_path_owner(self):
        self.fixture.run["checks"]["unrelated"] = {
            "target": "verify.other",
            "inputs": ["source/a.py"],
            "kind": "offline",
        }
        self.fixture.save()
        output = io.StringIO()
        with redirect_stdout(output):
            iteration_plan(self.fixture.root)
        payload = json.loads(output.getvalue().split('] ', 1)[1])
        self.assertIn("unrelated", payload["recordedChecks"])
        self.assertNotIn("verify.other", payload["targets"])

    def test_missing_registration_cannot_trigger_full_branch_inventory(self):
        from scripts.ops.agent_run_context import RunError
        (self.fixture.root / ".agent/active-runs.json").unlink()
        with self.assertRaises(RunError): iteration_plan(self.fixture.root)

    def test_invalid_registration_cannot_silently_fallback(self):
        from scripts.ops.agent_run_context import RunError
        self.fixture.run['branch'] = 'fix/other'
        self.fixture.save()
        with self.assertRaises(RunError): iteration_plan(self.fixture.root)

    def test_identity_architecture_inputs_select_their_owner(self):
        self.assertEqual(
            select_targets([
                "scripts/verify/identity_architecture_audit_guard.py"
            ]),
            ["verify.identity.architecture.audit.unit"],
        )

    def test_mixed_targets_report_backend_frontend_and_governance_layers(self):
        self.assertEqual(
            target_layers([
                "verify.frontend.typecheck.strict",
                "verify.daily.permission_truth.capability.orm",
                "verify.identity.architecture.audit.unit",
            ]),
            ["frontend", "backend", "governance"],
        )

    def test_plan_reports_execution_layers_and_neutral_entrypoint(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(
                print_plan([
                    "frontend/apps/web/src/NewSurface.tsx",
                    "addons/smart_construction_scene/__manifest__.py",
                    "scripts/verify/identity_architecture_audit_guard.py",
                ]),
                0,
            )
        label, raw_payload = output.getvalue().split("] ", 1)
        payload = json.loads(raw_payload)
        self.assertEqual(label, "[local.incremental.plan")
        self.assertEqual(
            payload["requiredLayers"],
            ["frontend", "backend", "governance"],
        )
        self.assertEqual(
            payload["executionLayers"],
            ["frontend", "backend", "governance"],
        )


class SameExecutionPrerequisiteEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".runtime").mkdir()
        (self.root / ".gitignore").write_text(".runtime/\n")
        self.write_make()
        (self.root / "source.txt").write_text("original\n")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "fixture"], check=True)

    def write_make(self, *, extra_child="", parent_variable="", child_count=1):
        (self.root / "Makefile").write_text(
            ".PHONY: verify.child.unit verify.parent.unit\n"
            "verify.child.unit:\n"
            "\t@echo child >> .runtime/calls\n"
            + ("\t@" + extra_child + "\n" if extra_child else "")
            + f"\t@printf 'Ran {child_count} tests in 0.001s\\nOK\\n'\n"
            + parent_variable
            + "verify.parent.unit: verify.child.unit\n"
            "\t@echo parent >> .runtime/calls\n"
            "\t@printf 'Ran 1 tests in 0.001s\\nOK\\n'\n"
        )

    def execute(self):
        targets = ["verify.child.unit", "verify.parent.unit"]
        directory = self.root / ".runtime" / "execution"
        with mock.patch.object(incremental, "select_iteration_targets", return_value=targets), \
             mock.patch.object(incremental, "write_state"):
            result = execute_targets(["source.txt"], root=self.root,
                registered_targets=set(targets), offline_targets=set(targets), receipt_dir=directory)
        return result, json.loads((directory / "receipt.json").read_text())

    def test_actual_make_runs_a_proven_prerequisite_once(self):
        code, receipt = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child", "parent"])
        parent = receipt["targetResults"][1]
        self.assertEqual(parent["satisfiedPrerequisites"], ["verify.child.unit"])
        self.assertEqual(parent["prerequisiteEvidence"]["verify.child.unit"]["logSha256"],
                         receipt["targetResults"][0]["logSha256"])
        self.assertEqual(receipt["testCount"], 2)
        self.assertGreaterEqual(
            receipt["targetResults"][0]["finishedAtEpoch"],
            receipt["targetResults"][0]["startedAtEpoch"],
        )
        cost = receipt["deliveryCost"]
        self.assertEqual(cost["schemaVersion"], "local-iteration-delivery-cost/v1")
        self.assertEqual(cost["targetExecution"]["executedTargetCount"], 2)
        self.assertGreaterEqual(cost["wallSeconds"], 0)

    def test_target_specific_variables_keep_distinct_execution_contexts(self):
        self.write_make(parent_variable="verify.parent.unit: MODE=other\n")
        code, receipt = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child", "child", "parent"])
        self.assertNotIn("satisfiedPrerequisites", receipt["targetResults"][1])

    def test_source_change_blocks_prerequisite_reuse(self):
        self.write_make(extra_child="echo changed > source.txt")
        code, receipt = self.execute()
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertIn("source changed", receipt["reason"])
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child"])

    def test_zero_test_child_cannot_be_hidden_by_positive_parent(self):
        self.write_make(child_count=0)
        code, receipt = self.execute()
        self.assertEqual(code, 1)
        self.assertEqual(receipt["targetResults"][0]["status"], "failed")
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child"])

    def test_old_file_option_does_not_suppress_recursive_make(self):
        (self.root / "inner.mk").write_text(
            ".PHONY: verify.child.unit\nverify.child.unit:\n\t@echo nested >> .runtime/calls\n")
        with (self.root / "Makefile").open("a") as stream:
            stream.write("\t@$(MAKE) --no-print-directory -f inner.mk verify.child.unit\n")
        code, _receipt = self.execute()
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child", "parent", "nested"])

    def test_runtime_and_failed_targets_are_not_eligible(self):
        with (self.root / "Makefile").open("a") as stream:
            stream.write(".PHONY: verify.database.orm\nverify.parent.unit: verify.database.orm\n")
        rows = {"verify.child.unit": {"status": "failed", "returncode": 1},
                "verify.database.orm": {"status": "passed", "returncode": 0}}
        self.assertEqual(incremental.completed_make_prerequisites(self.root, "verify.parent.unit", rows,
            declared_offline={"verify.child.unit"}), [])


class DeliveryCostTelemetryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.baseline = self.root / ".runtime/test-baseline/1790000000000000001"
        self.baseline.mkdir(parents=True)
        self.log = self.root / ".runtime/target.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)

    def cost(self, payload: dict, elapsed: float = 12.5) -> dict:
        with mock.patch.object(
            incremental.time,
            "monotonic",
            return_value=100.0 + elapsed,
        ):
            return incremental.delivery_cost(
                self.root,
                payload,
                started_monotonic=100.0,
                started_epoch=1_700_000_000.0,
            )

    def test_copies_only_allowlisted_template_observations(self):
        receipt = self.baseline / "receipt.json"
        receipt.write_text(json.dumps({
            "status": "passed",
            "head": "a" * 40,
            "template_module": "smart_construction_core",
            "template_key": "b" * 64,
            "template_decision": "reuse",
            "database_template_reused": True,
            "template_asset_identity": "c" * 64,
            "template_asset_store": "local",
            "template_identity_sha256": "d" * 64,
            "template_observation_digest": "e" * 64,
            "credential": "must-not-copy",
            "orm_metrics": {
                "template_and_clone_seconds": 7.25,
                "clone_seconds": 0.75,
                "post_test_seconds": 4.5,
                "template_restore_seconds": 5.5,
                "template_rebuild_seconds": None,
                "template_asset_publish_seconds": 0.125,
                "lock_acquisition_seconds": 0.002,
            },
        }), encoding="utf-8")
        self.log.write_text(
            f"[local.test] receipt={receipt}\n"
            f"[local.test] receipt={receipt}\n",
            encoding="utf-8",
        )
        payload = {
            "status": "passed",
            "executedTargetCount": 1,
            "reusedTargetCount": 1,
            "targetResults": [
                {
                    "target": "verify.product.fact_closure.orm",
                    "status": "passed",
                    "durationSeconds": 12.0,
                    "log": ".runtime/target.log",
                },
                {
                    "target": "verify.frontend.lint.src",
                    "status": "passed",
                    "durationSeconds": 99.0,
                    "reusedFrom": ".runtime/prior/receipt.json",
                },
            ],
        }

        cost = self.cost(payload)

        self.assertEqual(cost["wallSeconds"], 12.5)
        self.assertEqual(cost["targetExecution"], {
            "executedTargetSeconds": 12.0,
            "executedTargetCount": 1,
            "reusedTargetCount": 1,
            "intervalUnionSeconds": 0.0,
            "intervals": [],
        })
        self.assertEqual(cost["evidenceReuse"]["sourceReceipts"], [
            ".runtime/prior/receipt.json",
        ])
        self.assertEqual(len(cost["templateOperations"]), 1)
        operation = cost["templateOperations"][0]
        self.assertEqual(operation["receipt"], str(receipt.relative_to(self.root)))
        self.assertEqual(operation["templateDecision"], "reuse")
        self.assertEqual(operation["templateAndCloneSeconds"], 7.25)
        self.assertEqual(operation["cloneSeconds"], 0.75)
        self.assertEqual(operation["postTestSeconds"], 4.5)
        self.assertEqual(operation["templateRestoreSeconds"], 5.5)
        self.assertNotIn("templateRebuildSeconds", operation)
        self.assertEqual(operation["templateAssetPublishSeconds"], 0.125)
        self.assertEqual(operation["lockAcquisitionSeconds"], 0.002)
        self.assertEqual(operation["receiptSha256"], hashlib.sha256(receipt.read_bytes()).hexdigest())
        self.assertNotIn("credential", operation)
        self.assertEqual(cost["unobservable"], [])
        self.assertEqual(payload["status"], "passed")

    def test_invalid_references_are_explicit_without_changing_result(self):
        missing = (
            self.root
            / ".runtime/test-baseline/1790000000000000002/receipt.json"
        )
        invalid = self.baseline / "receipt.json"
        invalid.parent.mkdir(parents=True, exist_ok=True)
        invalid.write_text("{not-json", encoding="utf-8")
        outside = self.root / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        self.log.write_text(
            f"[local.test] receipt={missing}\n"
            f"[local.test] receipt={invalid}\n"
            f"[local.test] receipt={outside}\n",
            encoding="utf-8",
        )
        payload = {
            "status": "failed",
            "reusedTargetCount": 0,
            "targetResults": [{
                "target": "verify.product.fact_closure.orm",
                "status": "failed",
                "durationSeconds": 3.0,
                "log": ".runtime/target.log",
            }],
        }

        cost = self.cost(payload)

        self.assertEqual(payload["status"], "failed")
        self.assertEqual(cost["templateOperations"], [])
        self.assertEqual(
            [row["reason"] for row in cost["unobservable"]],
            [
                "receipt_missing",
                "receipt_unreadable",
                "receipt_path_outside_allowed_root",
            ],
        )

    def test_outside_target_log_is_not_read(self):
        receipt = self.baseline / "receipt.json"
        receipt.write_text(json.dumps({
            "status": "passed",
            "template_key": "b" * 64,
            "credential": "must-not-copy",
        }), encoding="utf-8")
        outside_log = self.root / "outside.log"
        outside_log.write_text(
            f"[local.test] receipt={receipt}\n",
            encoding="utf-8",
        )
        payload = {
            "status": "passed",
            "executedTargetCount": 1,
            "reusedTargetCount": 0,
            "targetResults": [{
                "target": "verify.product.fact_closure.orm",
                "status": "passed",
                "durationSeconds": 1.0,
                "log": str(outside_log),
            }],
        }

        cost = self.cost(payload)

        self.assertEqual(cost["templateOperations"], [])
        self.assertEqual(cost["unobservable"], [{
            "target": "verify.product.fact_closure.orm",
            "reason": "log_path_outside_allowed_root",
        }])
        self.assertEqual(payload["status"], "passed")

    def test_reused_target_does_not_recount_historical_template_operations(self):
        receipt = self.baseline / "receipt.json"
        receipt.write_text(json.dumps({
            "status": "passed",
            "template_key": "b" * 64,
            "template_decision": "reuse",
            "orm_metrics": {
                "template_and_clone_seconds": 7.25,
                "clone_seconds": 0.75,
            },
        }), encoding="utf-8")
        historical_log = self.root / ".runtime/historical.log"
        historical_log.write_text(
            f"[local.test] receipt={receipt}\n",
            encoding="utf-8",
        )
        payload = {
            "status": "passed",
            "executedTargetCount": 0,
            "reusedTargetCount": 1,
            "targetResults": [{
                "target": "verify.product.fact_closure.orm",
                "status": "passed",
                "durationSeconds": 19.0,
                "log": str(historical_log),
                "reusedFrom": ".runtime/prior/receipt.json",
            }],
        }

        cost = self.cost(payload)

        self.assertEqual(cost["templateOperations"], [])
        self.assertEqual(cost["targetExecution"]["executedTargetSeconds"], 0.0)
        self.assertEqual(cost["evidenceReuse"], {
            "reusedTargetCount": 1,
            "sourceReceipts": [".runtime/prior/receipt.json"],
        })
        self.assertEqual(cost["unobservable"], [])

    def test_oversized_target_log_is_not_scanned(self):
        receipt = self.baseline / "receipt.json"
        receipt.write_text(json.dumps({
            "status": "passed",
            "template_key": "b" * 64,
        }), encoding="utf-8")
        oversized_log = self.root / ".runtime/oversized.log"
        oversized_log.write_text(
            f"[local.test] receipt={receipt}\n" + ("x" * 100),
            encoding="utf-8",
        )
        payload = {
            "status": "passed",
            "executedTargetCount": 1,
            "reusedTargetCount": 0,
            "targetResults": [{
                "target": "verify.product.fact_closure.orm",
                "status": "passed",
                "durationSeconds": 1.0,
                "log": str(oversized_log),
            }],
        }

        with mock.patch.object(
            incremental,
            "LOCAL_TEST_TARGET_LOG_LIMIT_BYTES",
            64,
        ):
            cost = self.cost(payload)

        self.assertEqual(cost["templateOperations"], [])
        self.assertEqual(cost["unobservable"], [{
            "target": "verify.product.fact_closure.orm",
            "reason": "target_log_too_large",
        }])
        self.assertEqual(payload["status"], "passed")

    def test_interval_union_uses_overlap_instead_of_summing(self):
        payload = {
            "status": "passed",
            "executedTargetCount": 2,
            "reusedTargetCount": 0,
            "targetResults": [
                {
                    "target": "verify.one.unit",
                    "status": "passed",
                    "durationSeconds": 20.0,
                    "startedAtEpoch": 100.0,
                    "finishedAtEpoch": 120.0,
                },
                {
                    "target": "verify.two.unit",
                    "status": "passed",
                    "durationSeconds": 20.0,
                    "startedAtEpoch": 110.0,
                    "finishedAtEpoch": 130.0,
                },
            ],
        }

        cost = self.cost(payload, elapsed=31.0)

        self.assertEqual(cost["targetExecution"]["executedTargetSeconds"], 40.0)
        self.assertEqual(cost["targetExecution"]["intervalUnionSeconds"], 30.0)
        self.assertEqual(cost["targetExecution"]["intervals"], [
            {
                "target": "verify.one.unit",
                "startedAtEpoch": 100.0,
                "finishedAtEpoch": 120.0,
            },
            {
                "target": "verify.two.unit",
                "startedAtEpoch": 110.0,
                "finishedAtEpoch": 130.0,
            },
        ])

    def test_failure_owner_uses_bounded_execution_shapes(self):
        self.assertIsNone(incremental.delivery_failure_owner({"status": "passed"}))
        self.assertEqual(
            incremental.delivery_failure_owner({
                "status": "blocked",
                "environmentMissing": ["node"],
            }),
            "environment_defect",
        )
        self.assertEqual(
            incremental.delivery_failure_owner({
                "status": "blocked",
                "reason": "reusable target evidence is incomplete",
            }),
            "baseline_evidence_defect",
        )
        self.assertEqual(
            incremental.delivery_failure_owner({
                "status": "failed",
                "targetResults": [{
                    "status": "failed",
                    "statusReason": "test target reported zero collected tests",
                }],
            }),
            "validation_tool_defect",
        )
        self.assertEqual(
            incremental.delivery_failure_owner({
                "status": "failed",
                "targetResults": [{
                    "status": "failed",
                    "statusReason": "target exited nonzero",
                }],
            }),
            "product_defect",
        )


class UnifiedLocalExecutionTest(unittest.TestCase):
    setUp = SameExecutionPrerequisiteEvidenceTest.setUp
    write_make = SameExecutionPrerequisiteEvidenceTest.write_make

    def consumption(self):
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()
        return {"mode": "dual_track", "identity": {"head_sha": git("rev-parse", "HEAD"),
                "tree_sha": git("rev-parse", "HEAD^{tree}"), "plan_sha256": "a" * 64},
                "targets": ["verify.parent.unit"], "checks": [],
                "strict_evidence_status": "not_collected", "assertion_execution_proven": False,
                "cutover_eligible": False}

    def execute(self, consumption, **kwargs):
        directory = self.root / ".runtime" / "execution"
        shared = kwargs.pop("shared", False)
        def partition(targets, **unused):
            return {"shared": list(targets), "sharedContract": ["verify.parent.unit"] if shared else [],
                    "backendOnly": [], "frontendOnly": []}
        with mock.patch.object(incremental, "select_iteration_targets", side_effect=AssertionError("reselection")), \
             mock.patch.object(incremental, "iteration_path_targets", return_value={"source.txt": {"verify.child.unit"}}), \
             mock.patch.object(incremental, "channel_target_sets", side_effect=partition), \
             mock.patch.object(incremental, "select_channel_targets", side_effect=lambda targets, *a, **k: targets), \
             mock.patch.object(incremental, "write_state"):
            code = execute_targets(["source.txt"], root=self.root, channel=CHANNEL_FRONTEND,
                prepared_targets=["verify.child.unit"], unified_consumption=consumption,
                registered_targets={"verify.child.unit", "verify.parent.unit"},
                offline_targets={"verify.child.unit", "verify.parent.unit"}, receipt_dir=directory, **kwargs)
        return code, json.loads((directory / "receipt.json").read_text())

    def test_actual_make_retains_legacy_and_executes_unified_once(self):
        code, receipt = self.execute(self.consumption())
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child", "parent"])
        self.assertEqual(receipt["requiredTargets"], ["verify.child.unit", "verify.parent.unit"])
        report = receipt["unifiedValidation"]
        self.assertEqual(report["unifiedOnlyTargets"], ["verify.parent.unit"])
        self.assertEqual(report["legacyOnlyTargets"], ["verify.child.unit"])
        self.assertFalse(report["assertion_execution_proven"])
        self.assertEqual(report["strict_evidence_status"], "not_collected")

    def test_legacy_cache_cannot_waive_unified_run(self):
        with mock.patch.object(incremental, "incremental_verified_receipt") as cache:
            code, receipt = self.execute(self.consumption(), reusable_targets={"verify.parent.unit"},
                reusable_results={"verify.parent.unit": {"status": "passed", "returncode": 0}})
        cache.assert_not_called()
        self.assertEqual(code, 0)
        self.assertIn("parent", (self.root / ".runtime/calls").read_text())
        self.assertIn("verify.parent.unit", [r["target"] for r in receipt["targetResults"]])

    def test_plan_make_variables_do_not_reuse_other_context_prerequisites(self):
        consumption = self.consumption()
        consumption["checks"] = [{"target": "verify.parent.unit", "make_variables": {"ENV": "dev"}}]
        code, receipt = self.execute(consumption)
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/calls").read_text().splitlines(), ["child", "child", "parent"])
        parent = next(row for row in receipt["targetResults"] if row["target"] == "verify.parent.unit")
        self.assertNotIn("satisfiedPrerequisites", parent)
        self.assertIn("ENV=dev", parent["command"])

    def test_shared_contract_handoff_cannot_be_bypassed(self):
        with self.assertRaisesRegex(incremental.RunError, "certified backend handoff"):
            self.execute(self.consumption(), shared=True)
        self.assertFalse((self.root / ".runtime/calls").exists())

    def test_change_between_plan_consumption_and_execution_blocks(self):
        consumption = self.consumption()
        (self.root / "source.txt").write_text("changed")
        with self.assertRaisesRegex(incremental.RunError, "candidate invalid"):
            self.execute(consumption)
        self.assertFalse((self.root / ".runtime/calls").exists())

    def test_head_change_during_execution_blocks_success_receipt(self):
        self.write_make(extra_child="git -c user.name=Test -c user.email=test@example.invalid commit --allow-empty -qm moved")
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "recipe"], cwd=self.root, check=True)
        code, receipt = self.execute(self.consumption())
        self.assertEqual(code, 2)
        self.assertEqual(receipt["status"], "blocked")
        self.assertFalse(receipt["verificationPassed"])
        self.assertIn("candidate changed", receipt["reason"])

    def test_real_published_plan_through_existing_make_executor(self):
        from scripts.ops import validation_plan, change_impact_planner
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()
        (self.root / "example.md").write_text("before\n")
        with (self.root / "Makefile").open("a") as stream:
            stream.write('ENV=prod\n.PHONY: verify.docs.links\nverify.docs.links:\n'
                         '\t@test "$(ENV)" = dev\n'
                         '\t@grep -q after example.md\n'
                         '\t@echo checked > .runtime/docs-executed\n')
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "docs profile")
        base = git("rev-parse", "HEAD")
        (self.root / "example.md").write_text("after\n")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qam", "doc change")
        plan, source = self.root / ".runtime/plan.json", self.root / ".runtime/source.json"
        with mock.patch.object(validation_plan, "ROOT", self.root), \
             mock.patch.object(change_impact_planner, "ROOT", self.root):
            validation_plan.build_plan(base=base, head="HEAD", stage="local", output=plan, source_output=source)
        with mock.patch.object(change_impact_planner, "plan_from_git", side_effect=AssertionError("replanning")):
            consumption = validation_plan.load_local_consumption(plan, source, root=self.root, base=base)
        directory = self.root / ".runtime/execution"
        with mock.patch.object(incremental, "select_iteration_targets", side_effect=AssertionError("reselection")), \
             mock.patch.object(incremental, "iteration_path_targets", return_value={"example.md": {"verify.docs.links"}}), \
             mock.patch.object(incremental, "write_state"):
            code = execute_targets(["example.md"], root=self.root, channel=CHANNEL_FRONTEND,
                prepared_targets=["verify.docs.links"], unified_consumption=consumption,
                registered_targets={"verify.docs.links"}, receipt_dir=directory)
        self.assertEqual(code, 0)
        self.assertEqual((self.root / ".runtime/docs-executed").read_text().strip(), "checked")
        receipt = json.loads((directory / "receipt.json").read_text())
        self.assertEqual(receipt["unifiedValidation"]["identity"], consumption["identity"])
        self.assertIn("ENV=dev", receipt["targetResults"][0]["command"])
        self.assertFalse(receipt["unifiedValidation"]["assertion_execution_proven"])


class OrmTargetCoalescingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "make").mkdir()
        (self.root / "Makefile").write_text("include make/guards.mk\n.PHONY: guard.prod.forbid\nguard.prod.forbid:\n\t@true\n")
        self.owner = "verify.native_action.family.orm"
        self.child = "verify.native_action.contract.orm"
        self.recipe = self.root / "make/guards.mk"
        self.original = (
            self.owner + ": guard.prod.forbid\n"
            "\t@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_contract,native_action_view_set\n\n"
            + self.child + ": guard.prod.forbid\n"
            "\t@$(MAKE) --no-print-directory local.test.test MODULE=smart_core TEST_TAGS=native_action_contract\n")
        self.recipe.write_text(self.original)

    def selected(self):
        return incremental.coalesce_orm_targets(self.root, [self.owner, self.child])

    def test_verified_union_runs_one_real_make_carrier(self):
        targets, covered = self.selected()
        self.assertEqual(targets, [self.owner])
        self.assertEqual(covered, {self.child: self.owner})
        (self.root / "Makefile").write_text(
            "include make/guards.mk\n.PHONY: guard.prod.forbid local.test.test\n"
            "guard.prod.forbid:\n\t@true\nlocal.test.test:\n\t@echo CARRIER:$(MODULE):$(TEST_TAGS)\n")
        result = subprocess.run(["make", "--no-print-directory", *targets], cwd=self.root, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("CARRIER:"), 1)
        self.assertIn("native_action_contract,native_action_view_set", result.stdout)

    def test_recipe_drift_never_silently_drops_a_target(self):
        mutations = [
            self.original.replace("TEST_TAGS=native_action_contract,native_action_view_set", "TEST_TAGS=native_action_view_set"),
            self.original.replace("MODULE=smart_core", "MODULE=another", 1),
            self.original.replace(self.child + ": guard.prod.forbid", self.child + ": guard.prod.forbid extra.check"),
            self.original + "\t@echo extra-assertion\n",
            self.original + "\n" + self.child + ": guard.prod.forbid\n\t@false\n",
            self.original.replace("TEST_TAGS=native_action_contract,native_action_view_set", "TEST_TAGS=native_action_contract,-native_action_view_set"),
            self.original.replace("@$(MAKE)", "@SPECIAL=1 $(MAKE)", 1),
        ]
        for source in mutations:
            with self.subTest(source=source):
                self.recipe.write_text(source)
                self.assertEqual(self.selected(), ([self.owner, self.child], {}))

    def test_root_prerequisite_and_target_environment_are_not_dropped(self):
        makefile = self.root / "Makefile"
        original = makefile.read_text()
        for extra in (self.child + ": extra.check\nextra.check:\n\t@false\n",
                      self.child + ": export SPECIAL = 1\n"):
            with self.subTest(extra=extra):
                makefile.write_text(original + extra)
                self.assertEqual(self.selected(), ([self.owner, self.child], {}))

    def test_child_alone_is_never_dropped(self):
        self.assertEqual(incremental.coalesce_orm_targets(self.root, [self.child]), ([self.child], {}))

    def test_real_repository_covers_exactly_five_duplicate_entries(self):
        owners = list(incremental.ORM_COVERAGE_CANDIDATES)
        children = [child for rows in incremental.ORM_COVERAGE_CANDIDATES.values() for child in rows]
        targets, covered = incremental.coalesce_orm_targets(incremental.ROOT, owners + children)
        self.assertEqual(targets, owners)
        self.assertEqual(set(covered), set(children))
        self.assertEqual(len(covered), 5)


if __name__ == "__main__":
    unittest.main()
