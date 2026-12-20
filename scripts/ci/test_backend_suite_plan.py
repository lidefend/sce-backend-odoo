"""Behavioral counterexamples for complete, bounded backend shard selection."""
import contextlib
import hashlib
import io
import json
import sys
import subprocess
import tempfile
import unittest
import copy
from pathlib import Path
from unittest.mock import patch

import backend_suite_plan as planner


class ShardPlanTest(unittest.TestCase):
    def setUp(self):
        closure = patch.object(
            planner.mechanism_impact,
            'product_fact_closure_scope',
            return_value=None,
        )
        closure.start()
        self.addCleanup(closure.stop)

    def test_product_fact_closure_rejects_native_and_unrelated_selectors(self):
        module = 'smart_construction_core'
        closure = {
            'schema': 'product-fact-closure/v1',
            'module': module,
            'target': 'verify.product.fact_closure.orm',
            'selector': f'*/{module}:TestScenarioDirectInitialization.test_installed_database_facts_match_contract',
            'selectors': [
                f'*/{module}:TestScenarioDirectInitialization.test_installed_database_facts_match_contract'
            ],
            'test_path': f'addons/{module}/tests/test_scenario_direct_entry_initialization.py',
            'paths': [f'addons/{module}/models/support/business_role.py'],
            'base': 'a' * 40,
            'head': 'b' * 40,
            'evidence_obligations': [
                'database_installation',
                'installed_facts_to_generated_contract',
            ],
            'reason': 'product_fact_installation_and_contract_reconciliation',
        }
        complete = {
            'base': 'a' * 40,
            'head': 'b' * 40,
            'modules': [module, 'smart_core'],
            'excluded': [],
            'changed_paths': [closure['paths'][0]],
            'changed_test_coverage': [
                {
                    'module': module,
                    'path': closure['test_path'],
                    'execution_selector': closure['selector'],
                },
                {
                    'module': module,
                    'path': f'addons/{module}/tests/test_business_role.py',
                    'execution_selector': f'*/{module}:TestBusinessRole.test_custom_role_business_duty_grants_native_capability',
                },
            ],
            'independent_audits': {'audits': []},
            'preparation_groups': [],
        }
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)), \
                patch.object(planner.mechanism_impact, 'product_fact_closure_scope', return_value=closure):
            result = planner.build_focused_plan('a' * 40, 'b' * 40)
        self.assertEqual([module], result['modules'])
        self.assertEqual(
            closure['selectors'],
            result['focused_selectors'][module],
        )
        self.assertEqual(
            [closure['selector']],
            [row['execution_selector'] for row in result['changed_test_coverage']],
        )
        self.assertEqual(
            [f'*/{module}:TestBusinessRole.test_custom_role_business_duty_grants_native_capability'],
            [row['execution_selector'] for row in result['nonselected_changed_tests']],
        )
        self.assertFalse(
            {
                row['execution_selector']
                for row in result['changed_test_coverage']
            }
            & {
                row['execution_selector']
                for row in result['nonselected_changed_tests']
            }
        )
        self.assertEqual(1, len(result['shards']))
        tampered = copy.deepcopy(result)
        tampered['focused_selectors'][module].append(f'*/{module}:TestBusinessRole')
        with self.assertRaisesRegex(ValueError, 'Odoo native or unrelated validation is forbidden'):
            planner.validate_execution_plan(result, tampered)

    def test_demo_only_closure_adds_sole_product_fact_method(self):
        module = 'smart_construction_core'
        changed_path = 'demo_addons/smart_construction_demo/seed/registry.py'
        closure = {
            'schema': 'product-fact-closure/v1',
            'module': module,
            'target': 'verify.product.fact_closure.orm',
            'selector': (
                f'*/{module}:TestScenarioDirectInitialization.'
                'test_installed_database_facts_match_contract'
            ),
            'selectors': [
                f'*/{module}:TestScenarioDirectInitialization.'
                'test_installed_database_facts_match_contract'
            ],
            'test_path': (
                f'addons/{module}/tests/'
                'test_scenario_direct_entry_initialization.py'
            ),
            'paths': [changed_path],
            'base': 'a' * 40,
            'head': 'b' * 40,
            'evidence_obligations': [
                'database_installation',
                'installed_facts_to_generated_contract',
            ],
            'reason': 'product_fact_installation_and_contract_reconciliation',
        }
        complete = {
            'base': 'a' * 40,
            'head': 'b' * 40,
            'modules': [],
            'excluded': [module],
            'changed_paths': [changed_path],
            'changed_test_coverage': [],
            'independent_audits': {'audits': []},
            'preparation_groups': [],
        }
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)), \
                patch.object(
                    planner.mechanism_impact,
                    'product_fact_closure_scope',
                    return_value=closure,
                ):
            result = planner.build_focused_plan('a' * 40, 'b' * 40)
        self.assertEqual([module], result['modules'])
        self.assertEqual([closure['selector']], result['focused_selectors'][module])
        self.assertEqual(
            [closure['selector']],
            [row['execution_selector'] for row in result['changed_test_coverage']],
        )
        self.assertEqual('product_fact_closure_only', result['focused_reason'])

        outside = dict(complete, changed_paths=['demo_addons/other/seed/registry.py'])
        with patch.object(planner, 'build_plan', return_value=outside), \
                patch.object(
                    planner.mechanism_impact,
                    'product_fact_closure_scope',
                    return_value=closure,
                ):
            with self.assertRaisesRegex(ValueError, 'outside backend changed inputs'):
                planner.build_focused_plan('a' * 40, 'b' * 40)

    def test_added_registration_selects_new_test_and_rejects_other_initialization(self):
        registration = 'addons/core/tests/__init__.py'
        new_test = 'addons/core/tests/test_new.py'
        paths = [registration, new_test]
        before = 'from . import test_existing\nfrom . import test_other\n'
        after = before + '\nfrom . import test_new\n'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(['git', '-c', 'core.hooksPath=/dev/null',
                    '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                    '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', *args],
                    cwd=root, stderr=subprocess.DEVNULL, text=True).strip()
            git('init', '-q'); (root / registration).parent.mkdir(parents=True)
            (root / registration).write_text(before)
            (root / 'addons/core/tests/test_preexisting.py').write_text('')
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            (root / new_test).write_text('class TestNew:\n    def test_new(self): pass\n')
            (root / registration).write_text(after)
            git('add', '.'); git('commit', '-qm', 'new test'); head = git('rev-parse', 'HEAD')
            with patch.object(planner.impact, 'ROOT', root):
                self.assertEqual({'core'}, planner.changed_test_modules(paths, set(), base=base, head=head))
                self.assertIsNone(planner.changed_test_modules([registration], set(), base=base, head=head))
                self.assertIsNone(planner.changed_test_modules(paths, set()))
                inherited = 'addons/core/tests/test_inherited.py'
                (root / inherited).write_text('from .test_existing import BaseCase\nclass TestInherited(BaseCase):\n    def setUp(self): pass\n')
                (root / registration).write_text(after + 'from . import test_inherited\n')
                git('add', '.'); git('commit', '-qm', 'inherited-only new class')
                self.assertIsNone(planner.changed_test_modules([*paths, inherited], set(), base=base, head=git('rev-parse', 'HEAD')))
                for invalid in (
                    'from . import test_new\n',
                    'from . import test_other\nfrom . import test_existing\nfrom . import test_new\n',
                    after + 'SIDE_EFFECT = True\n',
                    after.replace('from . import test_new', 'from . import test_new as other'),
                    after.replace('from . import test_new', 'import test_new'),
                    after + 'from . import test_new\n',
                    before + 'from . import test_preexisting\n',
                    before + 'if True:\n    from . import test_new\n',
                ):
                    (root / registration).write_text(invalid)
                    git('add', '.'); git('commit', '-qm', 'unproven registration')
                    with self.subTest(source=invalid):
                        self.assertIsNone(planner.changed_test_modules(paths, set(), base=base, head=git('rev-parse', 'HEAD')))
                (root / registration).unlink(); (root / registration).symlink_to('test_new.py')
                git('add', '.'); git('commit', '-qm', 'symlink')
                self.assertIsNone(planner.changed_test_modules(paths, set(), base=base, head=git('rev-parse', 'HEAD')))

    def test_reviewed_baseline_runs_declared_methods_and_freezes_obligation(self):
        module = 'smart_construction_core'
        path = f'addons/{module}/tests/test_example.py'
        baseline = {'module': module, 'tests': {path: ['TestExample.test_fact']},
                    'selectors': [f'/{module}:TestExample.test_fact']}
        complete = {
            'modules': [module, 'smart_core'],
            'reasons': ['unmapped'],
            'changed_paths': ['addons/smart_core/handler.py'],
            'changed_test_coverage': [
                {
                    'module': module,
                    'path': path,
                    'class': 'TestExample',
                    'method': 'test_fact',
                    'execution_selector': f'*/{module}:TestExample.test_fact',
                },
                {
                    'module': module,
                    'path': path,
                    'class': 'TestExample',
                    'method': 'test_unrelated',
                    'execution_selector': f'*/{module}:TestExample.test_unrelated',
                },
            ],
            'excluded': [],
        }
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)), \
                patch.object(planner.mechanism_impact, 'native_configuration_scope', return_value=None), \
                patch.object(planner.mechanism_impact, 'reviewed_generation_baseline', return_value=baseline), \
                patch.object(planner.impact, 'git', return_value='class TestExample:\n def test_fact(self): pass\n def test_unrelated(self): pass\n'):
            result = planner.build_focused_plan('a' * 40, 'b' * 40)
        self.assertEqual([module], result['modules'])
        self.assertEqual(baseline['selectors'], result['focused_selectors'][module])
        self.assertEqual(['test_fact'], [r['method'] for r in result['changed_test_coverage']])
        self.assertEqual(
            ['test_unrelated'],
            [r['method'] for r in result['nonselected_changed_tests']],
        )
        tampered = copy.deepcopy(result)
        tampered['generation_baseline_scope']['selectors'] = []
        with self.assertRaisesRegex(ValueError, 'generation_baseline_scope'):
            planner.validate_execution_plan(tampered, result)

    def test_native_configuration_runs_only_its_fact_carrier(self):
        module = 'smart_construction_core'
        path = f'addons/{module}/views/core/contract_views.xml'
        scope = {'module': module,
                 'selector': f'*/{module}:TestScenarioDirectInitialization.test_installed_database_facts_match_contract',
                 'test_path': f'addons/{module}/tests/test_scenario_direct_entry_initialization.py',
                 'reason': 'native_configuration_facts_with_locked_mechanism'}
        complete = {'modules': [module, 'smart_construction_scene'], 'reasons': [],
                    'excluded': ['unrelated'], 'changed_paths': [path],
                    'changed_test_coverage': [], 'independent_audits': {'audits': []}}
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)), \
                patch.object(planner.mechanism_impact, 'native_configuration_scope', return_value=scope) as proof:
            result = planner.build_focused_plan('a' * 40, 'b' * 40)
        self.assertEqual([module], result['modules'])
        self.assertEqual('focused', result['scope_mode'])
        self.assertEqual([scope['selector']], result['focused_selectors'][module])
        self.assertEqual([scope['test_path']], result['focused_orm_files'][module])
        self.assertIn('smart_construction_scene', result['excluded'])
        self.assertEqual(1, sum(len(shard['tasks']) for shard in result['shards']))
        self.assertEqual({}, result['module_segments'])
        tampered = copy.deepcopy(result)
        tampered['configuration_fact_scope']['reason'] = 'unproven'
        with self.assertRaisesRegex(ValueError, 'configuration_fact_scope'):
            planner.validate_execution_plan(tampered, result)
        proof.assert_called_once_with([path], root=planner.impact.ROOT, base='a' * 40, head='b' * 40)

    def test_independent_configuration_audit_has_explicit_execution_boundary(self):
        module = 'smart_construction_core'
        path = f'addons/{module}/tests/test_product_capability_contract_matrix.py'
        daily = planner.independent_audit_policy('base', [f'addons/{module}/views/partner.xml'], [module])
        excluded = daily['excluded_classes']
        self.assertEqual(
            excluded[module],
            [
                'ProjectIntakeContractGovernanceCase',
                'TestBusinessDataOwnershipGate',
                'TestBusinessRole',
                'TestCoreExtensionV2Finalize',
                'TestEquipmentUsageProduct',
                'TestFormalFormLowcode',
                'TestLaborProductCapability',
                'TestNativeMenuSceneAuthority',
                'TestP0ContractDescriptorConformanceEvidence',
                'TestP0StateClosure',
                'TestPaymentDomainPermissionIsolation',
                'TestProductCapabilityContractMatrix',
                'TestProductSystemParameterChange',
                'TestProjectMemberRoleSurface',
                'TestQualityAcceptanceCapability',
                'TestQueryCapabilityNativeAcl',
                'TestScenarioDirectInitialization',
                'TestSystemPermissionAccounting',
            ],
        )
        self.assertFalse(next(
            row for row in daily['audits']
            if row['class'] == 'TestProductCapabilityContractMatrix'
        )['included'])
        self.assertTrue(planner.independent_audit_policy('', [], [module])['audits'][0]['included'])
        self.assertTrue(next(
            row for row in planner.independent_audit_policy('base', [path], [module])['audits']
            if row['class'] == 'TestProductCapabilityContractMatrix'
        )['included'])
        counts = {'TestProductCapabilityContractMatrix': 2, 'TestNativeContextConfigurationRegression': 1,
                  'TestMechanism': 5}
        with patch.object(planner, '_active_test_class_counts', return_value=counts):
            tasks, manifest = planner.execution_tasks('head', [module], {module: 100},
                segment_limits={module: 2}, excluded_audits=excluded)
        covered = {name for segment in manifest[module] for name in segment['classes']}
        self.assertEqual(covered, {'TestNativeContextConfigurationRegression', 'TestMechanism'})
        tasks, _ = planner.execution_tasks('head', [module], {}, segment_limits={}, excluded_audits=excluded)
        self.assertEqual(
            tasks[0]['test_tags'],
            '/smart_construction_core,'
            '-*/smart_construction_core:ProjectIntakeContractGovernanceCase,'
            '-*/smart_construction_core:TestBusinessDataOwnershipGate,'
            '-*/smart_construction_core:TestBusinessRole,'
            '-*/smart_construction_core:TestCoreExtensionV2Finalize,'
            '-*/smart_construction_core:TestEquipmentUsageProduct,'
            '-*/smart_construction_core:TestFormalFormLowcode,'
            '-*/smart_construction_core:TestLaborProductCapability,'
            '-*/smart_construction_core:TestNativeMenuSceneAuthority,'
            '-*/smart_construction_core:TestP0ContractDescriptorConformanceEvidence,'
            '-*/smart_construction_core:TestP0StateClosure,'
            '-*/smart_construction_core:TestPaymentDomainPermissionIsolation,'
            '-*/smart_construction_core:TestProductCapabilityContractMatrix,'
            '-*/smart_construction_core:TestProductSystemParameterChange,'
            '-*/smart_construction_core:TestProjectMemberRoleSurface,'
            '-*/smart_construction_core:TestQualityAcceptanceCapability,'
            '-*/smart_construction_core:TestQueryCapabilityNativeAcl,'
            '-*/smart_construction_core:TestScenarioDirectInitialization,'
            '-*/smart_construction_core:TestSystemPermissionAccounting',
        )

    def test_runtime_input_audit_maps_api_data_to_business_role_class(self):
        runtime_path = 'addons/smart_core/handlers/api_data.py'
        policy = planner.independent_audit_policy(
            'base',
            [runtime_path],
            ['smart_construction_core', 'smart_construction_scene', 'smart_core'],
        )
        audit = next(
            row for row in policy['audits']
            if row['class'] == 'TestBusinessRole'
        )
        self.assertTrue(audit['included'])
        self.assertEqual('runtime_input_covered', audit['reason'])
        self.assertEqual([runtime_path], audit['covered_runtime_inputs'])
        self.assertNotIn(
            'TestBusinessRole',
            policy['excluded_classes'].get('smart_construction_core', []),
        )
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'modules': ['smart_construction_core', 'smart_core'],
            'scope_mode': 'full',
            'reasons': [],
            'changed_paths': [
                runtime_path,
                'addons/smart_core/tests/test_api_data_sudo_scope_order_boundaries.py',
                'addons/smart_construction_core/tests/test_business_role.py',
            ],
            'changed_deletions': [],
            'preparation_groups': [],
            'independent_audits': policy,
            'changed_test_coverage': [
                {
                    'path': 'addons/smart_core/tests/test_api_data_sudo_scope_order_boundaries.py',
                    'module': 'smart_core',
                    'kind': 'python',
                    'owner': 'backend_suite',
                    'execution_selector': (
                        '*/smart_core:TestApiDataSudoScopeOrderBoundaries.test_scope_does_not_write_readonly_company_fields'
                    ),
                },
                {
                    'path': 'addons/smart_construction_core/tests/test_business_role.py',
                    'module': 'smart_construction_core',
                    'kind': 'orm',
                    'owner': 'backend_suite',
                    'execution_selector': (
                        '*/smart_construction_core:TestBusinessRole.test_api_role_assignment_does_not_write_related_company_scope'
                    ),
                },
            ],
        }
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual('focused', planned['scope_mode'])
        self.assertEqual(
            ['smart_construction_core', 'smart_core'],
            planned['modules'],
        )
        self.assertIn(
            '*/smart_construction_core:TestBusinessRole',
            planned['focused_selectors']['smart_construction_core'],
        )

    def test_runtime_input_audit_maps_published_route_authority_to_cache_class(self):
        runtime_path = 'addons/smart_core/delivery/runtime_route_authority.py'
        policy = planner.independent_audit_policy(
            'base',
            [runtime_path],
            ['smart_core'],
        )
        audit = next(
            row for row in policy['audits']
            if row['class'] == 'TestPrincipalGroupSignatureRequestScopeORM'
        )
        self.assertTrue(audit['included'])
        self.assertEqual('runtime_input_covered', audit['reason'])
        self.assertEqual([runtime_path], audit['covered_runtime_inputs'])
        self.assertEqual(
            'verify.smart_core.principal_group_request_scope.orm',
            audit['target'],
        )

    def test_included_python_audit_stays_in_python_execution_lane(self):
        module = 'smart_construction_scene'
        path = f'addons/{module}/tests/test_action_only_scene_semantic_supply.py'
        complete = {
            'modules': [module],
            'reasons': [],
            'changed_paths': [
                f'addons/{module}/providers/material_center_provider.py',
                path,
            ],
            'changed_test_coverage': planner.changed_coverage.inventory(
                (Path(__file__).resolve().parents[2] / path).read_text(),
                path,
            ),
            'independent_audits': {
                'audits': [{
                    'module': module,
                    'class': 'TestActionOnlySceneSemanticSupply',
                    'path': path,
                    'target': 'verify.navigation.publication_consumers.unit',
                    'runtime_inputs': [
                        f'addons/{module}/providers/material_center_provider.py',
                    ],
                    'covered_runtime_inputs': [
                        f'addons/{module}/providers/material_center_provider.py',
                    ],
                    'included': True,
                }],
            },
            'excluded': [],
        }
        self.assertEqual(planner._test_file_kind('HEAD', path), 'python')
        with patch.object(planner, 'build_plan', return_value=copy.deepcopy(complete)), \
                patch.object(planner.mechanism_impact, 'native_configuration_scope', return_value=None), \
                patch.object(planner.mechanism_impact, 'reviewed_generation_baseline', return_value=None), \
                patch.object(planner, '_test_file_kind', return_value='python'):
            result = planner.build_focused_plan('a' * 40, 'b' * 40)
        self.assertIn(module, result['focused_python_files'])
        self.assertNotIn(module, result['focused_orm_files'])

    def test_project_entry_runtime_inputs_and_deletions_have_audit_coverage(self):
        runtime_paths = [
            'addons/smart_construction_core/core_extension.py',
            'addons/smart_construction_core/core_extension_policy_maps.py',
            'addons/smart_construction_core/data/product_policy_menu_sync.xml',
            'addons/smart_construction_core/services/capability_registry.py',
            'addons/smart_construction_core/services/contract_governance_overrides.py',
            'addons/smart_construction_core/services/scenario_surface_projection.py',
            'addons/smart_construction_scene/bootstrap/register_scene_providers.py',
            'addons/smart_construction_scene/providers/project_intake_provider.py',
            'addons/smart_construction_scene/scenes/projects/projects.intake.scene.yaml',
            'addons/smart_core/delivery/menu_service.py',
            'addons/smart_core/handlers/ui_contract_v2.py',
        ]
        modules = ['smart_construction_core', 'smart_construction_scene', 'smart_core']
        policy = planner.independent_audit_policy('base', runtime_paths, modules)
        covered = {
            path
            for audit in policy['audits']
            if audit['included']
            for path in audit['covered_runtime_inputs']
        }
        self.assertTrue(set(runtime_paths).issubset(covered))
        self.assertIn(
            'ProjectIntakeContractGovernanceCase',
            {
                audit['class']
                for audit in policy['audits']
                if audit['included']
            },
        )
        self.assertIn(
            'TestActionOnlySceneSemanticSupply',
            {
                audit['class']
                for audit in policy['audits']
                if audit['included']
            },
        )
        self.assertIn(
            'TestCoreExtensionV2Finalize',
            {
                audit['class']
                for audit in policy['audits']
                if audit['included']
            },
        )
        self.assertIn(
            'TestQueryCapabilityNativeAcl',
            {
                audit['class']
                for audit in policy['audits']
                if audit['included']
            },
        )
        self.assertIn(
            'TestUiContractV2RevalidationOrm',
            {
                audit['class']
                for audit in policy['audits']
                if audit['included']
            },
        )

    def test_form_persistence_runtime_inputs_have_exact_audit_coverage(self):
        runtime_paths = [
            'addons/smart_core/core/unified_page_contract_v2_assembler.py',
            'addons/smart_core/handlers/ui_contract_v2.py',
            'addons/smart_core/utils/contract_governance_form_render.py',
            'addons/smart_construction_core/data/tenant/scoped_business_models.v1.json',
        ]
        policy = planner.independent_audit_policy(
            'base', runtime_paths, ['smart_construction_core'],
        )
        covered = {
            path
            for audit in policy['audits']
            if audit['included']
            for path in audit['covered_runtime_inputs']
        }
        self.assertTrue(set(runtime_paths).issubset(covered))
        self.assertIn(
            'TestP0ContractDescriptorConformanceEvidence',
            {audit['class'] for audit in policy['audits'] if audit['included']},
        )
        self.assertIn(
            'TestBusinessDataOwnershipGate',
            {audit['class'] for audit in policy['audits'] if audit['included']},
        )

    def test_focused_gap_reports_runtime_inputs_without_audit_coverage(self):
        path = 'addons/core/models/uncovered.py'
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'modules': ['core'],
            'scope_mode': 'full',
            'reasons': [],
            'changed_paths': [path],
            'changed_deletions': [],
            'changed_test_coverage': [],
            'independent_audits': {'audits': []},
        }
        with (
            patch.object(planner, 'build_plan', return_value=complete),
            patch.object(
                planner.mechanism_impact,
                'native_configuration_scope',
                return_value=None,
            ),
            patch.object(
                planner.mechanism_impact,
                'reviewed_generation_baseline',
                return_value=None,
            ),
            patch.object(
                planner.mechanism_impact,
                'assess',
                return_value={
                    'configuration_facts': [],
                    'factor_hits': {path: ['generation_and_resolution']},
                },
            ),
        ):
            with self.assertRaises(ValueError) as error:
                planner.build_focused_plan('b' * 40, 'a' * 40)
        gaps = json.loads(str(error.exception))
        self.assertEqual([path], gaps['unmapped_runtime_inputs'])

    def test_scene_contract_runtime_inputs_have_exact_audit_coverage(self):
        runtime_paths = [
            'addons/smart_core/core/contract_lifecycle.py',
            'addons/smart_core/delivery/scene_shell_compiler.py',
            'addons/smart_core/handlers/ui_contract_v2_authority.py',
        ]
        policy = planner.independent_audit_policy('base', runtime_paths, ['smart_core'])
        covered = {
            path
            for audit in policy['audits']
            if audit['included']
            for path in audit['covered_runtime_inputs']
        }
        self.assertEqual(set(runtime_paths), covered)
        audits_by_class = {
            audit['class']: audit
            for audit in policy['audits']
            if audit['included']
        }
        self.assertEqual(
            {
                'addons/smart_core/core/contract_lifecycle.py',
                'addons/smart_core/handlers/ui_contract_v2_authority.py',
            },
            set(
                audits_by_class['TestUiContractV2RevalidationOrm'][
                    'covered_runtime_inputs'
                ]
            ),
        )
        self.assertEqual(
            ['addons/smart_core/delivery/scene_shell_compiler.py'],
            audits_by_class['SceneShellCompilerTests']['covered_runtime_inputs'],
        )

    def test_scene_runtime_orchestrator_input_has_exact_audit_coverage(self):
        runtime_path = 'addons/smart_core/core/scene_runtime_orchestrator.py'
        policy = planner.independent_audit_policy(
            'base',
            [runtime_path],
            ['smart_construction_scene', 'smart_core'],
        )
        included = {
            audit['class']: audit
            for audit in policy['audits']
            if audit['included']
        }
        self.assertEqual(
            [runtime_path],
            included['TestCompanyRouteScopeCache']['covered_runtime_inputs'],
        )
        self.assertEqual(
            'verify.scene.company_route_scope_cache.orm',
            included['TestCompanyRouteScopeCache']['target'],
        )

    def test_practice_payment_runtime_inputs_have_exact_audit_coverage(self):
        runtime_paths = [
            'addons/smart_construction_core/services/product_system_parameter_change.py',
            'addons/smart_core/core/unified_page_contract_v2_modifier_dependencies.py',
        ]
        policy = planner.independent_audit_policy(
            'base',
            runtime_paths,
            ['smart_construction_core', 'smart_core'],
        )
        included = {
            audit['class']: audit
            for audit in policy['audits']
            if audit['included']
        }
        self.assertEqual(
            [runtime_paths[0]],
            included['TestProductSystemParameterChange']['covered_runtime_inputs'],
        )
        self.assertEqual(
            [runtime_paths[1]],
            included['TestUiContractV2RevalidationOrm']['covered_runtime_inputs'],
        )

    def test_atomic_native_r3_runtime_inputs_have_exact_audit_coverage(self):
        runtime_paths = [
            'addons/smart_construction_scene/services/scenario_dependency_diagnosis.py',
            'addons/smart_core/core/scene_ready_contract_builder.py',
            'addons/smart_scene/core/scene_provider_registry.py',
        ]
        policy = planner.independent_audit_policy(
            'base',
            runtime_paths,
            ['smart_construction_scene', 'smart_core', 'smart_scene'],
        )
        included = {
            audit['class']: audit
            for audit in policy['audits']
            if audit['included']
        }
        self.assertEqual(
            [runtime_paths[0]],
            included['TestEnterpriseInitializationJourney']['covered_runtime_inputs'],
        )
        self.assertEqual(
            [runtime_paths[1]],
            included['TestSceneRuntimeContractChain']['covered_runtime_inputs'],
        )
        self.assertEqual(
            [runtime_paths[2]],
            included['TestSceneProviderRegistry']['covered_runtime_inputs'],
        )

    def test_atomic_scene_audit_owns_native_delivery_runtime_inputs(self):
        runtime_paths = [
            'addons/smart_construction_scene/data/project_management_scene.xml',
            'addons/smart_construction_scene/scenes/projects/project.management.scene.yaml',
        ]
        policy = planner.independent_audit_policy(
            'base',
            runtime_paths,
            ['smart_construction_core', 'smart_construction_scene', 'smart_core'],
        )
        included = {
            audit['class']: audit
            for audit in policy['audits']
            if audit['included']
        }
        self.assertEqual(
            runtime_paths,
            included['TestAtomicSceneNativeDeliveryOrm']['covered_runtime_inputs'],
        )
        self.assertEqual(
            'smart_construction_scene',
            included['TestAtomicSceneNativeDeliveryOrm']['module'],
        )
        self.assertNotIn('TestUiContractV2RevalidationOrm', included)

    def test_runtime_weight_baseline_is_bounded_and_nonempty(self):
        weights = planner.module_runtime_weights()
        self.assertIn('smart_construction_core', weights)
        self.assertGreater(
            weights['smart_construction_core'],
            weights['smart_construction_portal'],
        )
        self.assertTrue(all(type(value) is float and value > 0 for value in weights.values()))
        self.assertEqual(
            planner.module_segment_limits(),
            {'smart_construction_core': 4},
        )

    def test_class_segments_are_deterministic_balanced_and_exact(self):
        counts = {
            'TestLarge': 90,
            'TestSecond': 60,
            'TestThird': 50,
            'TestFourth': 40,
            'TestFifth': 30,
            'TestSixth': 20,
        }
        segments = planner.segment_class_counts(
            counts,
            module='core',
            total_duration_seconds=1000,
            limit=4,
        )
        self.assertEqual(len(segments), 4)
        flattened = [name for segment in segments for name in segment['classes']]
        self.assertEqual(sorted(flattened), sorted(counts))
        self.assertEqual(len(flattened), len(set(flattened)))
        self.assertEqual(
            sum(segment['test_method_count'] for segment in segments),
            sum(counts.values()),
        )
        self.assertEqual(
            segments,
            planner.segment_class_counts(
                dict(reversed(list(counts.items()))),
                module='core',
                total_duration_seconds=1000,
                limit=4,
            ),
        )
        self.assertLess(
            max(segment['test_method_count'] for segment in segments),
            sum(counts.values()),
        )

    def test_task_partition_keeps_segment_identity_and_installation_affinity(self):
        tasks = [
            {
                'module': 'core',
                'execution': f'core__part_{index}',
                'test_tags': f'*/core:Test{index}',
                'estimated_duration_seconds': duration,
            }
            for index, duration in enumerate((280, 280, 280, 280))
        ]
        tasks.extend([
            {
                'module': 'bundle',
                'execution': '',
                'test_tags': '',
                'estimated_duration_seconds': 78,
            },
            {
                'module': 'portal',
                'execution': '',
                'test_tags': '',
                'estimated_duration_seconds': 9,
            },
            {
                'module': 'smart_core',
                'execution': '',
                'test_tags': '',
                'estimated_duration_seconds': 344,
            },
        ])
        shards = planner.partition_tasks(
            tasks,
            groups=[['bundle', 'portal']],
        )
        task_keys = [
            (task['module'], task['execution'])
            for shard in shards
            for task in shard['tasks']
        ]
        self.assertEqual(
            sorted(task_keys),
            sorted((task['module'], task['execution']) for task in tasks),
        )
        self.assertEqual(len(task_keys), len(set(task_keys)))
        owners = {
            task['module']: shard['index']
            for shard in shards
            for task in shard['tasks']
            if task['module'] in {'bundle', 'portal'}
        }
        self.assertEqual(len(set(owners.values())), 1)
        self.assertLess(
            max(shard['estimated_duration_seconds'] for shard in shards)
            - min(shard['estimated_duration_seconds'] for shard in shards),
            300,
        )

    def test_real_full_plan_segments_only_the_declared_heavy_module(self):
        head = planner.impact.git('rev-parse', 'HEAD').strip()
        plan = planner.build_plan('', head)
        manifest = plan['module_segments']
        self.assertEqual(set(manifest), {'smart_construction_core'})
        segments = manifest['smart_construction_core']
        self.assertEqual(len(segments), 4)
        selectors = [
            selector
            for segment in segments
            for selector in segment['test_tags'].split(',')
            if selector
        ]
        self.assertEqual(len(selectors), len(set(selectors)))
        self.assertEqual(
            sum(segment['test_method_count'] for segment in segments),
            sum(planner._active_test_class_counts(
                head, 'smart_construction_core'
            ).values()),
        )
        task_keys = [
            (task['module'], task['execution'])
            for shard in plan['shards']
            for task in shard['tasks']
        ]
        self.assertEqual(len(task_keys), len(set(task_keys)))
        self.assertEqual(
            planner.validate_execution_plan(plan, plan),
            plan,
        )
        self.assertLessEqual(
            max(shard['estimated_duration_seconds'] for shard in plan['shards']),
            max(planner.module_runtime_weights()[name] for name in plan['modules']),
        )

    def test_frozen_coverage_binds_audit_and_selectors_but_not_estimates(self):
        with patch.object(planner, '_active_test_class_counts', return_value={'TestA': 1, 'TestB': 1}):
            tasks, manifest = planner.execution_tasks('head', ['core'], {'core': 100}, segment_limits={'core': 2})
        required = {'base': 'b' * 40, 'head': 'a' * 40, 'modules': ['core'],
                    'module_segments': manifest, 'shards': planner.partition_tasks(tasks),
                    'independent_audits': {'audits': [{'module': 'core', 'class': 'TestAudit', 'included': False}],
                                           'excluded_classes': {'core': ['TestAudit']}}}
        reestimated = copy.deepcopy(required)
        for segment in reestimated['module_segments']['core']:
            segment['estimated_duration_seconds'] = 40
        for task in planner.shard_task_rows(reestimated):
            task['estimated_duration_seconds'] = 40
        self.assertEqual(planner.validate_execution_plan(reestimated, required), reestimated)
        downgraded = copy.deepcopy(required)
        for shard in downgraded['shards']:
            del shard['tasks']
        with self.assertRaisesRegex(ValueError, 'downgrade'):
            planner.validate_execution_plan(downgraded, required)
        tampered = copy.deepcopy(required)
        tampered['independent_audits']['audits'][0]['included'] = True
        with self.assertRaisesRegex(ValueError, 'independent_audits'):
            planner.validate_execution_plan(tampered, required)
        tampered = copy.deepcopy(required)
        planner.shard_task_rows(tampered)[0]['test_tags'] = '*/core:TestOther'
        with self.assertRaisesRegex(ValueError, 'task selectors'):
            planner.validate_execution_plan(tampered, required)
        tampered = copy.deepcopy(required)
        planner.shard_task_rows(tampered)[0]['estimated_duration_seconds'] = float('nan')
        with self.assertRaisesRegex(ValueError, 'estimate'):
            planner.validate_execution_plan(tampered, required)

    def test_segment_receipts_must_cover_every_exact_task(self):
        segments = [
            {'id': f'core__part_{index}', 'test_method_count': 1}
            for index in range(4)
        ]
        tasks = [
            {
                'module': 'core',
                'execution': segment['id'],
                'test_tags': f'*/core:Test{index}',
                'estimated_duration_seconds': 1,
            }
            for index, segment in enumerate(segments)
        ]
        plan = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'modules': ['core'],
            'shards': [{
                'index': 0,
                'modules': ['core'],
                'tasks': tasks,
            }],
            'module_segments': {'core': segments},
        }
        receipts = [
            {
                'module': 'core',
                'kind': 'orm',
                'execution': segment['id'],
                'source_head': plan['head'],
                'integration_base': plan['base'],
                'exit_code': 0,
                'test_count': 1,
            }
            for segment in segments
        ]
        planner.verify_execution_coverage(plan, receipts)
        with self.assertRaisesRegex(ValueError, 'segmented execution receipts'):
            planner.verify_execution_coverage(plan, receipts[:-1])

    def test_frozen_file_lookups_do_not_rebuild_the_plan(self):
        plan = {
            'scope_mode': 'focused',
            'focused_selectors': {'core': ['*/core:TestOne.test_one']},
            'focused_orm_files': {'core': ['addons/core/tests/test_orm.py']},
            'focused_python_files': {'core': ['addons/core/tests/test_plain.py']},
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = f'{tmp}/plan.json'
            raw = (json.dumps(plan) + '\n').encode()
            with open(path, 'wb') as stream:
                stream.write(raw)
            digest = hashlib.sha256(raw).hexdigest()
            for flag, expected in (
                ('--selectors', '*/core:TestOne.test_one'),
                ('--orm-files', 'addons/core/tests/test_orm.py'),
                ('--python-files', 'addons/core/tests/test_plain.py'),
            ):
                with self.subTest(flag=flag), patch.object(
                    planner,
                    'build_plan',
                    side_effect=AssertionError('frozen lookup rebuilt the plan'),
                ), patch.object(
                    sys,
                    'argv',
                    [
                        'backend_suite_plan.py',
                        '--focused',
                        '--head',
                        'a' * 40,
                        '--frozen-plan',
                        path,
                        '--plan-sha256',
                        digest,
                        '--module',
                        'core',
                        flag,
                    ],
                ), contextlib.redirect_stdout(io.StringIO()) as output:
                    planner.main()
                self.assertEqual(expected, output.getvalue().strip())

    def test_frozen_module_task_lookup_preserves_segment_identity(self):
        plan = {
            'head': 'a' * 40,
            'base': '',
            'modules': ['core'],
            'shards': [{
                'index': 0,
                'modules': ['core'],
                'tasks': [
                    {
                        'module': 'core',
                        'execution': 'core__part_0',
                        'test_tags': '*/core:TestOne,*/core:TestTwo',
                        'estimated_duration_seconds': 10,
                    },
                    {
                        'module': 'core',
                        'execution': 'core__part_1',
                        'test_tags': '*/core:TestThree',
                        'estimated_duration_seconds': 9,
                    },
                ],
            }],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'plan.json'
            raw = (json.dumps(plan) + '\n').encode()
            path.write_bytes(raw)
            with patch.object(
                planner,
                'build_plan',
                side_effect=AssertionError('frozen lookup rebuilt the plan'),
            ), patch.object(
                sys,
                'argv',
                [
                    'backend_suite_plan.py',
                    '--head',
                    'a' * 40,
                    '--frozen-plan',
                    str(path),
                    '--plan-sha256',
                    hashlib.sha256(raw).hexdigest(),
                    '--shard',
                    '0',
                    '--module',
                    'core',
                    '--module-tasks',
                ],
            ), contextlib.redirect_stdout(io.StringIO()) as output:
                planner.main()
        tasks = [
            json.loads(line)
            for line in output.getvalue().splitlines()
        ]
        self.assertEqual(
            [task['execution'] for task in tasks],
            ['core__part_0', 'core__part_1'],
        )
        self.assertEqual(
            [task['test_tags'] for task in tasks],
            ['*/core:TestOne,*/core:TestTwo', '*/core:TestThree'],
        )

    def test_partition_preserves_exact_union_without_duplicates(self):
        for size in range(1, 31):
            names = [f'module_{index}' for index in range(size)]
            shards = planner.partition(names)
            self.assertEqual(len(shards), min(4, size))
            actual = [name for shard in shards for name in shard['modules']]
            self.assertEqual(sorted(actual), sorted(names))
            self.assertEqual(len(set(actual)), size)
            self.assertTrue(all(shard['modules'] for shard in shards))

    def test_order_is_deterministic(self):
        self.assertEqual(planner.partition(['c', 'b', 'a']), planner.partition(['a', 'b', 'c']))

    def test_historical_durations_balance_without_changing_scope(self):
        modules = [f'module_{index}' for index in range(14)]
        durations = {
            'module_0': 900,
            'module_1': 300,
            'module_2': 280,
            'module_3': 240,
            'module_4': 180,
            'module_5': 120,
            'module_6': 90,
            'module_7': 60,
        }
        weighted = planner.partition(modules, durations=durations)
        ordered = sorted(modules)
        round_robin_loads = [
            sum(durations.get(name, 1) for name in ordered[index::4])
            for index in range(4)
        ]
        all_modules = [name for shard in weighted for name in shard['modules']]
        self.assertEqual(sorted(all_modules), sorted(modules))
        self.assertEqual(len(all_modules), len(set(all_modules)))
        self.assertLess(
            max(shard['estimated_duration_seconds'] for shard in weighted),
            max(round_robin_loads),
        )
        self.assertEqual(
            weighted,
            planner.partition(list(reversed(modules)), durations=dict(reversed(list(durations.items())))),
        )

    def test_invalid_duration_weights_fail_closed(self):
        for durations in (
            {'missing': 1},
            {'a': -1},
            {'a': float('nan')},
            {'a': float('inf')},
            {'a': True},
        ):
            with self.subTest(durations=durations), self.assertRaises(ValueError):
                planner.partition(['a', 'b'], durations=durations)

    def test_zero_duration_weights_seed_every_shard_and_pass_plan_validation(self):
        for modules, durations in (
            (['a', 'b'], {'a': 0, 'b': 0}),
            (['a', 'b', 'c'], {'a': 10, 'b': 0, 'c': 0}),
            (['a', 'b', 'c', 'd'], {'a': 0, 'b': 0, 'c': 0, 'd': 0}),
        ):
            with self.subTest(modules=modules, durations=durations):
                required = {
                    'base': 'b' * 40,
                    'head': 'a' * 40,
                    'modules': sorted(modules),
                    'changed_test_coverage': [],
                    'shards': planner.partition(modules),
                }
                decisions = [
                    {
                        'target': module,
                        'decision': 'RUN',
                        'previous_actual_duration': durations[module],
                    }
                    for module in modules
                ]
                plan = planner.apply_reuse_decision(required, decisions)
                shards = plan['shards']
                self.assertTrue(all(shard['modules'] for shard in shards))
                flattened = [
                    module for shard in shards for module in shard['modules']
                ]
                self.assertEqual(sorted(flattened), sorted(modules))
                self.assertEqual(len(flattened), len(set(flattened)))
                self.assertEqual(
                    plan,
                    planner.validate_execution_plan(plan, required),
                )

    def test_dependency_affinity_keeps_one_preparation_and_exact_coverage(self):
        modules = ['core', 'demo', 'bundle', 'portal', 'seed', 'fixture', 'norm', 'small']
        group = ['bundle', 'portal', 'seed', 'fixture', 'norm']
        durations = dict(core=580, demo=500, bundle=490, portal=420, seed=420, fixture=430, norm=427, small=20)
        shards = planner.partition(modules, durations=durations, groups=[group])
        owners = {name: row['index'] for row in shards for name in row['modules']}
        self.assertEqual(len({owners[name] for name in group}), 1)
        self.assertNotEqual(owners['core'], owners['demo'])
        self.assertNotEqual(owners['core'], owners['portal'])
        self.assertNotEqual(owners['demo'], owners['portal'])
        self.assertEqual(sorted(owners), sorted(modules))
        self.assertEqual(shards, planner.partition(list(reversed(modules)), durations=durations, groups=[list(reversed(group))]))
        one = planner.partition(group, groups=[group])
        self.assertEqual(len(one), 1)
        self.assertEqual(one[0]['modules'], sorted(group))

    def test_invalid_affinity_groups_fail_closed(self):
        for groups in ([[]], [['a', 'a']], [['missing']], [['a'], ['a', 'b']]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                planner.partition(['a', 'b'], groups=groups)

    def test_preparation_affinity_uses_manifest_closure_not_test_imports(self):
        graph = {
            'smart_construction_core': {'manifest_depends': {'smart_core'}},
            'smart_construction_demo': {'manifest_depends': {'smart_construction_core'}},
            'portal': {'manifest_depends': {'smart_construction_core'}},
            'bundle': {'manifest_depends': {'portal'}},
            'test_reader': {'depends': {'smart_construction_core'}, 'manifest_depends': set()},
        }
        with patch.dict(planner.os.environ, {'TEST_TAGS_INPUT': ''}):
            self.assertEqual(planner.preparation_groups(graph, list(graph)), [['bundle', 'portal']])
        with patch.dict(planner.os.environ, {'TEST_TAGS_INPUT': 'sc_gate'}):
            self.assertEqual(planner.preparation_groups(graph, list(graph)), [])

    def test_affinity_survives_history_partition_and_frozen_identity_validation(self):
        required = dict(base='b'*40, head='a'*40, modules=['a', 'b', 'c'], changed_test_coverage=[], preparation_groups=[['a', 'b']], shards=planner.partition(['a', 'b', 'c'], groups=[['a', 'b']]))
        decisions = [dict(target=name, decision='RUN', previous_actual_duration=100) for name in required['modules']]
        plan = planner.apply_reuse_decision(required, decisions)
        self.assertEqual(plan['shards'][0]['modules'], ['a', 'b'])
        self.assertEqual(plan, planner.validate_execution_plan(plan, required))
        tampered = copy.deepcopy(plan)
        tampered['preparation_groups'] = []
        with self.assertRaises(ValueError):
            planner.validate_execution_plan(tampered, required)

    def test_invalid_scope_is_not_a_green_empty_matrix(self):
        for names in ([], ['a', 'a'], ['../a'], ['a;exit'], ['a\nb']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                planner.partition(names)

    def test_parallelism_is_bounded(self):
        for limit in (0, 5):
            with self.assertRaises(ValueError):
                planner.partition(['a'], limit)

    def test_premerge_cannot_override_scope(self):
        with patch.object(planner.impact, 'git', return_value='a' * 40), \
                patch.object(planner.impact, 'snapshot', return_value={}):
            with self.assertRaisesRegex(ValueError, 'cannot be overridden'):
                planner.build_plan('base', 'head', 'one_module')

    def test_scheduled_run_keeps_full_scope(self):
        graph = {name: {'depends': set(), 'tests': True, 'prefix': f'addons/{name}/'}
                 for name in ['a', 'b', 'c']}
        graph['c'].update(installable=False, tests=False)
        def git(*args):
            return '\n'.join(f'addons/{name}/tests' for name in graph) if args[0] == 'ls-tree' else 'a' * 40
        with patch.object(planner.impact, 'git', side_effect=git), \
                patch.object(planner.impact, 'snapshot', return_value=graph):
            plan = planner.build_plan('', 'head')
        self.assertEqual(plan['modules'], ['a', 'b', 'c'])
        self.assertEqual(plan['suite'], 'product')
        self.assertIn('explicit_full', plan['reasons'])

    def test_full_suites_partition_product_demo_and_acceptance(self):
        graph = {
            'product': {'prefix': 'addons/product/'},
            'acceptance_fixture': {'prefix': 'addons/acceptance_fixture/'},
            'demo': {'prefix': 'demo_addons/demo/'},
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'config/tenant').mkdir(parents=True)
            (root / 'config/tenant/module_sets.v1.json').write_text(json.dumps({
                'forbidden_implicit_modules': ['acceptance_fixture'],
            }))
            with patch.object(planner.impact, 'ROOT', root):
                product = planner.suite_modules('product', ['product', 'acceptance_fixture', 'demo'], graph)
                demo = planner.suite_modules('demo', ['product', 'acceptance_fixture', 'demo'], graph)
                acceptance = planner.suite_modules(
                    'acceptance',
                    ['product', 'acceptance_fixture', 'demo'],
                    graph,
                )
        self.assertEqual(product, ['product'])
        self.assertEqual(demo, ['demo'])
        self.assertEqual(acceptance, ['acceptance_fixture'])
        self.assertEqual(set(product + demo + acceptance), set(graph))
        self.assertEqual(len(product + demo + acceptance), len(set(product + demo + acceptance)))

    def test_incremental_product_suite_excludes_demo_and_acceptance_fixture(self):
        graph = {
            'product': {
                'prefix': 'addons/product/',
                'depends': set(),
                'manifest_depends': set(),
            },
            'acceptance_fixture': {
                'prefix': 'addons/acceptance_fixture/',
                'depends': set(),
                'manifest_depends': set(),
            },
            'demo': {
                'prefix': 'demo_addons/demo/',
                'depends': set(),
                'manifest_depends': set(),
            },
        }
        selected = {
            'modules': ['product', 'acceptance_fixture', 'demo'],
            'mode': 'full',
            'reasons': ['shared_runtime'],
        }
        coverage = [
            {'module': 'product', 'path': 'addons/product/tests/test_model.py'},
            {'module': 'acceptance_fixture', 'path': 'addons/acceptance_fixture/tests/test_fixture.py'},
            {'module': 'demo', 'path': 'demo_addons/demo/tests/test_demo.py'},
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'config/tenant').mkdir(parents=True)
            (root / 'config/tenant/module_sets.v1.json').write_text(json.dumps({
                'forbidden_implicit_modules': ['acceptance_fixture'],
            }))
            with patch.object(planner.impact, 'ROOT', root), \
                    patch.object(planner.impact, 'snapshot', return_value=graph), \
                    patch.object(planner.impact, 'select', return_value=selected), \
                    patch.object(planner.impact, 'git') as git, \
                    patch.object(planner.changed_coverage, 'changed_tests', return_value=coverage):
                git.side_effect = lambda *args: {
                    ('rev-parse', '--verify', 'base^{commit}'): 'b' * 40,
                    ('rev-parse', '--verify', 'head^{commit}'): 'a' * 40,
                    ('diff', '--no-renames', '--name-only', 'b' * 40, 'a' * 40, '--'): 'addons/product/model.py',
                    ('diff', '--no-renames', '--diff-filter=D', '--name-only', 'b' * 40, 'a' * 40, '--'): '',
                }[args]
                plan = planner.build_plan('base', 'head', suite='product')
        self.assertEqual(plan['modules'], ['product'])
        self.assertEqual(plan['suite'], 'product')
        self.assertEqual(plan['changed_test_coverage'], coverage[:1])

    def test_focused_fixture_only_product_partition_is_explicitly_not_applicable(self):
        fixture = 'smart_construction_acceptance_fixture'
        graph = {fixture: {'prefix': f'addons/{fixture}/', 'depends': set(), 'manifest_depends': set()}}
        for selected_modules in ([fixture], []):
            selected = {'modules': selected_modules, 'mode': 'impact', 'reasons': ['owned_change']}
            with self.subTest(modules=selected_modules), \
                    patch.object(planner.impact, 'snapshot', return_value=graph), \
                    patch.object(planner.impact, 'select', return_value=selected), \
                    patch.object(planner.impact, 'git') as git, \
                    patch.object(planner.changed_coverage, 'changed_tests', return_value=[]):
                git.side_effect = lambda *args: {
                    ('rev-parse', '--verify', 'base^{commit}'): 'b' * 40,
                    ('rev-parse', '--verify', 'head^{commit}'): 'a' * 40,
                    ('diff', '--no-renames', '--name-only', 'b' * 40, 'a' * 40, '--'): f'addons/{fixture}/tools/fixture.py',
                    ('diff', '--no-renames', '--diff-filter=D', '--name-only', 'b' * 40, 'a' * 40, '--'): '',
                }[args]
                plan = planner.build_focused_plan('base', 'head')
            self.assertEqual(plan['modules'], [])
            self.assertEqual(plan['shards'], [])
            self.assertEqual(plan['responsibility_excluded_modules'], selected_modules)
            self.assertIn('no_product_modules_after_partition', plan['reasons'])
            planner.verify_execution_coverage(plan, [])
        with self.assertRaisesRegex(ValueError, 'no runnable modules'):
            planner.suite_modules('product', [fixture], graph)
        self.assertEqual(planner.suite_modules('acceptance', [fixture], graph), [fixture])
        with self.assertRaisesRegex(ValueError, 'missing from graph'):
            planner.suite_modules('product', ['unknown'], graph, allow_empty=True)

    def test_full_plan_demands_registered_managed_methods(self):
        module = planner.changed_coverage.MANAGED_MODULE
        graph = {module: {'depends': set(), 'tests': True, 'prefix': f'addons/{module}/'}}
        rows = [{
            'module': module,
            'selector': '/fixture:Test.test_one',
            'owner': 'acceptance.frontend.fixture_orm',
        }]
        def git(*args):
            return f'addons/{module}/tests' if args[0] == 'ls-tree' else 'a' * 40
        with patch.object(planner.impact, 'git', side_effect=git), \
                patch.object(planner.impact, 'snapshot', return_value=graph), \
                patch.object(planner.changed_coverage, 'managed_tests', return_value=rows) as managed:
            plan = planner.build_plan('', 'head', suite='acceptance')
        self.assertEqual(rows, plan['changed_test_coverage'])
        self.assertEqual(plan['suite'], 'acceptance')
        managed.assert_called_once()

    def test_dispatch_rejects_unknown_or_duplicate_modules(self):
        graph = {'a': {'depends': set(), 'tests': True, 'prefix': 'addons/a/'}}
        def git(*args):
            return 'addons/a/tests' if args[0] == 'ls-tree' else 'a' * 40
        with patch.object(planner.impact, 'git', side_effect=git), \
                patch.object(planner.impact, 'snapshot', return_value=graph):
            for names in ('unknown', 'a,a'):
                with self.subTest(names=names), self.assertRaises(ValueError):
                    planner.build_plan('', 'head', names)

    def test_premerge_preserves_runtime_full_fallback(self):
        graph = {name: {'depends': set(), 'tests': True} for name in ['a', 'b']}
        def git(*args):
            return 'scripts/render_odoo_conf.py\n' if args[0] == 'diff' else 'a' * 40
        with patch.object(planner.impact, 'git', side_effect=git), \
                patch.object(planner.impact, 'snapshot', return_value=graph):
            plan = planner.build_plan('base', 'head')
        self.assertEqual(plan['modules'], ['a', 'b'])
        self.assertEqual(plan['mode'], 'full')

    def test_focused_request_preserves_existing_families_and_dependency_modules(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core', 'scene'],
            'changed_paths': [
                'addons/core/tests/test_flow.py',
                'addons/scene/tests/test_scene.py',
            ],
            'preparation_groups': [],
            'changed_test_coverage': [
                {
                    'path': 'addons/core/tests/test_flow.py',
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'orm',
                    'execution_selector': '*/core:TestFlow.test_one',
                },
                {
                    'path': 'addons/core/tests/test_flow.py',
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'orm',
                    'execution_selector': '*/core:TestFlow.test_two',
                },
                {
                    'module': 'fixture',
                    'owner': 'acceptance.frontend.fixture_orm',
                    'execution_selector': '*/fixture:TestFixture.test_managed',
                },
            ],
        }
        with patch.object(planner, 'build_plan', return_value=complete), \
                patch.object(planner.impact, 'snapshot', return_value={}), \
                patch.object(planner, 'preparation_groups', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_focused_plan_uses_exact_selectors_for_test_only_modules(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': ['addons/core/tests/test_flow.py'],
            'preparation_groups': [],
            'shards': [{'index': 0, 'modules': ['core']}],
            'changed_test_coverage': [
                {
                    'path': 'addons/core/tests/test_flow.py',
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'orm',
                    'execution_selector': '*/core:TestFlow.test_one',
                },
                {
                    'path': 'addons/core/tests/test_flow.py',
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'orm',
                    'execution_selector': '*/core:TestFlow.test_two',
                },
            ],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual('focused', planned['scope_mode'])
        self.assertEqual('test_only_changed_tests', planned['focused_reason'])
        self.assertEqual(['core'], planned['focused_modules'])
        self.assertEqual(
            ['*/core:TestFlow.test_one', '*/core:TestFlow.test_two'],
            planned['focused_selectors']['core'],
        )
        self.assertEqual(
            {'core': ['addons/core/tests/test_flow.py']},
            planned['focused_orm_files'],
        )

    def test_focused_selection_cannot_claim_an_unexecuted_full_audit(self):
        path = 'addons/core/tests/test_audit.py'
        for changed in ('TestRegression.test_one', 'TestAudit.test_one'):
            with self.subTest(changed=changed):
                complete = {'base': 'b' * 40, 'head': 'a' * 40, 'mode': 'impact',
                    'modules': ['core'], 'reasons': [], 'changed_paths': [path],
                    'changed_test_coverage': [{'path': path, 'module': 'core', 'owner': 'backend_suite',
                        'kind': 'orm', 'execution_selector': '*/core:' + changed}],
                    'independent_audits': {'audits': [{'module': 'core', 'class': 'TestAudit',
                        'path': path, 'included': True}]}}
                with patch.object(planner, 'build_plan', return_value=complete):
                    planned = planner.build_focused_plan('b' * 40, 'a' * 40)
                self.assertEqual(planned['scope_mode'], 'focused')
                self.assertIn('*/core:TestAudit', planned['focused_selectors']['core'])
                self.assertIn('*/core:' + changed, planned['focused_selectors']['core'])

    def test_changed_test_does_not_prove_runtime_or_shared_input_coverage(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'full',
            'scope_mode': 'full',
            'reasons': ['shared_runtime:docker-compose.yml'],
            'modules': ['core', 'scene'],
            'changed_paths': [
                'addons/core/models/document.py',
                'addons/core/tests/test_flow.py',
                'docker-compose.yml',
            ],
            'changed_deletions': [],
            'preparation_groups': [['core', 'scene']],
            'changed_test_coverage': [{
                'path': 'addons/core/tests/test_flow.py',
                'module': 'core',
                'owner': 'backend_suite',
                'kind': 'orm',
                'execution_selector': '*/core:TestFlow.test_one',
            }],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_test_edit_cannot_hide_shared_runtime_or_production_change(self):
        for extra, reasons, deleted in (
            ('addons/core/models/document.py', [], []),
            ('addons/core/models/removed.py', [], ['addons/core/models/removed.py']),
            ('Dockerfile', ['shared_runtime:Dockerfile'], []),
            ('scripts/unknown.py', ['unknown_impact:scripts/unknown.py'], []),
        ):
            complete = {
                'modules': ['core', 'consumer'], 'scope_mode': 'full',
                'reasons': reasons, 'changed_deletions': deleted,
                'changed_paths': ['addons/core/tests/test_flow.py', extra],
                'changed_test_coverage': [{
                    'module': 'core', 'owner': 'backend_suite', 'kind': 'orm',
                    'path': 'addons/core/tests/test_flow.py',
                    'execution_selector': '*/core:TestFlow.test_one',
                }],
            }
            with self.subTest(extra=extra), patch.object(planner, 'build_plan', return_value=complete):
                with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                    planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_runtime_deletions_remain_runtime_inputs_in_both_addon_roots(self):
        paths = ['addons/core/models/removed.py', 'demo_addons/demo/data/removed.xml']
        self.assertEqual({'core', 'demo'}, planner.changed_runtime_modules(paths, set(paths)))

    def test_focused_plan_narrows_dependent_modules_to_changed_test_owners(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core', 'scene'],
            'changed_paths': [
                'addons/core/tests/test_flow.py',
                'docs/ops/iteration.md',
                'frontend/apps/web/src/retired-product-page.vue',
            ],
            'changed_deletions': ['frontend/apps/web/src/retired-product-page.vue'],
            'preparation_groups': [['core', 'scene']],
            'shards': [
                {'index': 0, 'modules': ['core', 'scene']},
            ],
            'changed_test_coverage': [{
                'path': 'addons/core/tests/test_flow.py',
                'module': 'core',
                'owner': 'backend_suite',
                'kind': 'orm',
                'execution_selector': '*/core:TestFlow.test_one',
            }],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual('focused', planned['scope_mode'])
        self.assertEqual(['core'], planned['modules'])
        self.assertEqual([], planned['preparation_groups'])
        self.assertEqual([['core']], [row['modules'] for row in planned['shards']])

    def test_focused_plan_binds_python_file_scope(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': ['addons/core/tests/test_flow.py'],
            'preparation_groups': [],
            'changed_test_coverage': [{
                'path': 'addons/core/tests/test_flow.py',
                'module': 'core',
                'owner': 'backend_suite',
                'kind': 'python',
                'execution_selector': '*/core:TestFlow.test_one',
            }],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual(
            {'core': ['addons/core/tests/test_flow.py']},
            planned['focused_python_files'],
        )
        self.assertEqual({}, planned['focused_selectors'])

    def test_new_registration_executes_whole_orm_classes_or_python_files(self):
        path = 'addons/core/tests/test_new.py'
        for kind in ('orm', 'python'):
            complete = {'base': 'b' * 40, 'head': 'a' * 40, 'mode': 'incremental',
                        'scope_mode': 'full', 'reasons': [], 'modules': ['core'],
                        'changed_paths': [path, 'addons/core/tests/__init__.py'],
                        'preparation_groups': [], 'changed_test_coverage': [{
                            'path': path, 'module': 'core', 'owner': 'backend_suite',
                            'kind': kind, 'execution_selector': '*/core:TestNew.test_one'}]}
            with self.subTest(kind=kind), patch.object(planner, 'build_plan', return_value=complete), \
                    patch.object(planner, 'added_test_registration_only', return_value=True):
                planned = planner.build_focused_plan('b' * 40, 'a' * 40)
            self.assertEqual('focused', planned['scope_mode'])
            self.assertEqual({'core': ['*/core:TestNew']} if kind == 'orm' else {}, planned['focused_selectors'])
            self.assertEqual({'core': [path]}, planned['focused_orm_files' if kind == 'orm' else 'focused_python_files'])

    def test_focused_plan_binds_each_changed_python_file_once(self):
        paths = [
            'addons/core/tests/test_flow.py',
            'addons/core/tests/test_other.py',
        ]
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': paths,
            'preparation_groups': [],
            'changed_test_coverage': [
                {
                    'path': path,
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'python',
                    'execution_selector': '*/core:TestFlow.test_one',
                }
                for path in (paths[0], paths[1], paths[0])
            ],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual(paths, planned['focused_python_files']['core'])
        self.assertEqual({}, planned['focused_selectors'])

    def test_mixed_tests_keep_orm_selectors_and_python_files_separate(self):
        orm_path = 'addons/core/tests/test_orm.py'
        python_path = 'addons/core/tests/test_plain.py'
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': [orm_path, python_path],
            'changed_deletions': [],
            'preparation_groups': [],
            'changed_test_coverage': [
                {
                    'path': orm_path,
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'orm',
                    'execution_selector': '*/core:TestOrm.test_one',
                },
                {
                    'path': python_path,
                    'module': 'core',
                    'owner': 'backend_suite',
                    'kind': 'python',
                    'execution_selector': '*/core:TestPlain.test_two',
                },
                {
                    'path': 'addons/fixture/tests/test_managed.py',
                    'module': 'fixture',
                    'owner': 'acceptance.frontend.fixture_orm',
                    'kind': 'orm',
                    'execution_selector': '*/fixture:TestManaged.test_one',
                },
            ],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual(
            {'core': ['*/core:TestOrm.test_one']},
            planned['focused_selectors'],
        )
        self.assertEqual(
            {'core': [orm_path]},
            planned['focused_orm_files'],
        )
        self.assertEqual(
            {'core': [python_path]},
            planned['focused_python_files'],
        )

    def test_focused_plan_retains_full_scope_when_changed_test_is_deleted(self):
        deleted = 'addons/core/tests/test_removed.py'
        added = 'addons/core/tests/test_flow.py'
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': [added, deleted],
            'changed_deletions': [deleted],
            'preparation_groups': [],
            'changed_test_coverage': [{
                'path': added,
                'module': 'core',
                'owner': 'backend_suite',
                'kind': 'python',
                'execution_selector': '*/core:TestFlow.test_one',
            }],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_focused_plan_accepts_fully_covered_generation_only_inputs(self):
        generated = 'addons/core/contract_generated.py'
        schema = 'contracts/core-contract.yaml'
        audit_path = 'addons/core/tests/test_contract_schema.py'
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['consumer', 'core'],
            'changed_paths': [generated, schema],
            'changed_deletions': [],
            'preparation_groups': [],
            'independent_audits': {'audits': [{
                'module': 'core',
                'class': 'TestContractSchema',
                'path': audit_path,
                'target': 'verify.contract.schema.guard',
                'kind': 'python',
                'included': True,
                'covered_runtime_inputs': [generated],
                'covered_contract_generation_inputs': [generated, schema],
            }]},
            'changed_test_coverage': [],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual('focused', planned['scope_mode'])
        self.assertEqual(['core'], planned['modules'])
        self.assertIn('*/core:TestContractSchema', planned['focused_selectors']['core'])

    def test_control_plane_deletion_does_not_expand_backend_runtime_scope(self):
        runtime_path = 'addons/core/models/record.py'
        test_path = 'addons/core/tests/test_flow.py'
        retired_tool = 'scripts/verify/retired_guard.py'
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': [],
            'modules': ['core'],
            'changed_paths': [runtime_path, test_path, retired_tool],
            'changed_deletions': [retired_tool],
            'preparation_groups': [],
            'independent_audits': {'audits': [{
                'module': 'core',
                'class': 'TestAudit',
                'path': test_path,
                'included': True,
                'covered_runtime_inputs': [runtime_path],
            }]},
            'changed_test_coverage': [{
                'path': test_path,
                'module': 'core',
                'owner': 'backend_suite',
                'kind': 'orm',
                'execution_selector': '*/core:TestFlow.test_one',
            }],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            planned = planner.build_focused_plan('b' * 40, 'a' * 40)
        self.assertEqual('focused', planned['scope_mode'])
        self.assertEqual(['core'], planned['modules'])

    def test_focused_plan_retains_full_scope_for_production_or_helper_changes(self):
        rows = [{
            'module': 'core',
            'owner': 'backend_suite',
            'execution_selector': '*/core:TestFlow.test_one',
        }]
        for path in (
            'addons/core/models/record.py',
            'addons/core/tests/perm_matrix.py',
            'addons/core/tests/test_flow.py',
        ):
            complete = {
                'base': 'b' * 40,
                'head': 'a' * 40,
                'mode': 'incremental',
                'scope_mode': 'full',
                'reasons': [],
                'modules': ['core'],
                'changed_paths': [path],
                'preparation_groups': [],
                'changed_test_coverage': rows,
            }
            with self.subTest(path=path), patch.object(
                planner,
                'build_plan',
                return_value=complete,
            ):
                if path.endswith('/tests/test_flow.py'):
                    self.assertEqual('focused', planner.build_focused_plan('b' * 40, 'a' * 40)['scope_mode'])
                else:
                    with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                        planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_focused_plan_falls_back_to_complete_modules_without_changed_tests(self):
        complete = {
            'base': 'b' * 40,
            'head': 'a' * 40,
            'mode': 'incremental',
            'scope_mode': 'full',
            'reasons': ['backend_runtime_change'],
            'modules': ['core'],
            'preparation_groups': [],
            'changed_test_coverage': [],
        }
        with patch.object(planner, 'build_plan', return_value=complete):
            with self.assertRaisesRegex(ValueError, 'precise_validation_mapping_required'):
                planner.build_focused_plan('b' * 40, 'a' * 40)

    def test_focused_plan_rejects_selectors_outside_impact_scope(self):
        complete = {
            'modules': ['core'],
            'changed_test_coverage': [{
                'module': 'scene',
                'owner': 'backend_suite',
                'execution_selector': '*/scene:TestFlow.test_one',
            }],
        }
        with self.assertRaisesRegex(ValueError, 'outside the impact-safe'):
            planner.focused_scope(complete, complete['changed_test_coverage'])


class FrozenExecutionPlanTest(unittest.TestCase):
    def setUp(self):
        self.required = {'base': 'b' * 40, 'head': 'a' * 40,
                         'modules': ['a', 'b', 'c', 'd']}
        self.plan = {**self.required, 'shards': planner.partition(['b', 'c', 'd']),
                     'reuse_decision': {'reuse': ['a'], 'decisions': [
                         {'target': 'a', 'previous_receipt': {'locator': {'module': 'a'}}}]}}

    def test_reused_first_module_does_not_drop_last_module(self):
        with patch.object(planner, 'select_historical_receipts', return_value={
                'decisions': [{'target': 'a', 'decision': 'REUSE'}]}):
            result = planner.validate_execution_plan(self.plan, self.required)
        self.assertEqual([s['modules'] for s in result['shards']], [['b'], ['c'], ['d']])

    def test_missing_duplicate_overlap_and_wrong_identity_are_rejected(self):
        for mutation in ('missing', 'duplicate', 'overlap', 'head', 'base', 'modules'):
            plan = copy.deepcopy(self.plan)
            if mutation == 'missing': plan['shards'].pop()
            elif mutation == 'duplicate': plan['shards'][1]['modules'] = ['b']
            elif mutation == 'overlap': plan['shards'][0]['modules'] = ['a', 'b']
            else: plan[mutation] = 'invalid'
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                planner.validate_execution_plan(plan, self.required)

    def test_expired_reuse_is_not_trusted_from_plan(self):
        with patch.object(planner, 'select_historical_receipts', return_value={
                'decisions': [{'target': 'a', 'decision': 'RUN'}]}), self.assertRaises(ValueError):
            planner.validate_execution_plan(self.plan, self.required)

    def test_certified_isolated_reuse_is_rechecked_without_repartition(self):
        row = {'target': 'a', 'decision': 'REUSE', 'authority': 'isolated_python',
               'image_id': 'sha256:' + 'f' * 64, 'previous_receipt': {'locator': {'module': 'a'}}}
        self.plan['reuse_decision']['decisions'] = [row]
        with patch.object(planner, 'isolated_plan_reuse', return_value=row), patch.object(
                planner, 'select_historical_receipts', return_value={'decisions': []}):
            self.assertEqual(self.plan, planner.validate_execution_plan(self.plan, self.required))
        with patch.object(planner, 'isolated_plan_reuse', return_value=None), self.assertRaises(ValueError):
            planner.validate_execution_plan(self.plan, self.required)

    def test_actual_receipts_cover_each_executed_module_once(self):
        receipts = [{'source_head': self.plan['head'], 'integration_base': self.plan['base'],
                     'exit_code': 0, 'test_count': 1, 'module': m} for m in ['b', 'c', 'd']]
        planner.verify_execution_coverage(self.plan, receipts)
        for bad in (receipts[:-1], receipts + receipts[:1],
                    [dict(r, source_head='old') for r in receipts],
                    [dict(r, test_count=0) for r in receipts],
                    [dict(r, module='a') for r in receipts]):
            with self.assertRaises(ValueError): planner.verify_execution_coverage(self.plan, bad)

    def test_same_module_orm_and_multiple_python_executions_are_distinct(self):
        plan = {'base': 'b' * 40, 'head': 'a' * 40, 'shards': [{'index': 0, 'modules': ['core']}]}
        base = {'source_head': plan['head'], 'integration_base': plan['base'],
                'exit_code': 0, 'test_count': 23, 'module': 'core'}
        receipts = [
            {**base, 'kind': 'orm', 'execution': ''},
            {**base, 'kind': 'python', 'execution': 'test_ui_contract_v2_boundaries', 'test_count': 162},
            {**base, 'kind': 'python', 'execution': 'test_unified_page_contract_v2_mobile_compact', 'test_count': 137},
        ]
        planner.verify_execution_coverage(plan, receipts)
        with self.assertRaises(ValueError):
            planner.verify_execution_coverage(plan, receipts + [dict(receipts[2])])
        with self.assertRaises(ValueError):
            planner.verify_execution_coverage(plan, receipts + [
                {**base, 'kind': 'python', 'execution': 'bad/name', 'test_count': 1}])


class InputInventoryTest(unittest.TestCase):
    def setUp(self):
        self.graph={'core':{'prefix':'addons/core/','depends':{'base'},'file_inputs':[]},
                    'scene':{'prefix':'addons/scene/','depends':{'core'},'file_inputs':['docs/policy.json']},
                    'other':{'prefix':'addons/other/','depends':set(),'file_inputs':[]}}
        paths=['addons/core/model.py','addons/scene/tests/test_scene.py','addons/other/tests/test_other.py',
               'docs/policy.json','docs/narrative.md','scripts/test/test.sh']
        self.entries={path:{'mode':'100644','kind':'blob','oid':str(index+1)*40} for index,path in enumerate(paths)}

    def inventory(self,**kwargs):
        return planner.inventory_from_tree(kwargs.get('graph',self.graph),['scene','other'],kwargs.get('entries',self.entries))

    def test_transitive_sources_and_real_json_are_bound(self):
        result=self.inventory();target=result['targets']['scene']
        self.assertEqual(['core','scene'],target['declared_module_closure'])
        self.assertIn('docs/policy.json',target['input_paths'])
        self.assertIn('addons/core/model.py',target['input_paths'])
        self.assertNotIn('docs/narrative.md',result['files'])
        self.assertNotIn('docs/policy.json',result['targets']['other']['input_paths'])
        self.assertEqual(['base'],target['external_modules'])
        self.assertTrue(target['static_inputs_resolved'])
        self.assertFalse(target['dependency_closure_complete']);self.assertFalse(target['reuse_ready'])
        self.assertIn('dynamic_dependency_closure_not_certified', target['blockers'])

    def test_external_imports_and_sql_reads_are_bound_to_inputs(self):
        graph=copy.deepcopy(self.graph)
        graph['scene'].update(external_imports=['xlrd'], sql_reads=['deadbeef'])
        result=self.inventory(graph=graph)['targets']['scene']
        self.assertEqual(['xlrd'],result['external_imports'])
        self.assertEqual(['deadbeef'],result['sql_reads'])
        self.assertTrue(result['static_inputs_resolved'])
        self.assertFalse(result['dependency_closure_complete'])

    def test_unresolved_import_or_sql_blocks_closure(self):
        for key,blocker in [('unresolved_imports','unresolved_python_imports'),
                            ('unresolved_sql','unresolved_sql_execute_sites')]:
            with self.subTest(key=key):
                graph=copy.deepcopy(self.graph)
                graph['scene'][key]=['addons/scene/models/a.py:9']
                result=self.inventory(graph=graph)['targets']['scene']
                self.assertFalse(result['dependency_closure_complete'])
                self.assertIn(blocker,result['blockers'])

    def test_known_input_changes_only_change_matching_inventory(self):
        before=self.inventory()['targets']
        for changed,affected in [('docs/policy.json',{'scene'}),('addons/core/model.py',{'scene'}),
                                  ('scripts/test/test.sh',{'scene','other'}),('docs/narrative.md',set())]:
            entries=copy.deepcopy(self.entries);entries[changed]['oid']='a'*40
            after=self.inventory(entries=entries)['targets']
            self.assertEqual(affected,{name for name in before if before[name]['known_inputs_sha256']!=after[name]['known_inputs_sha256']})

    def test_missing_unresolved_and_special_inputs_remain_explicit(self):
        graph=copy.deepcopy(self.graph);graph['scene']['unresolved_file_reads']=['addons/scene/tests/test_scene.py:9']
        entries=copy.deepcopy(self.entries);del entries['docs/policy.json'];entries['addons/core/model.py']['mode']='120000'
        result=self.inventory(graph=graph,entries=entries)['targets']['scene']
        self.assertEqual(['docs/policy.json'],result['missing_file_inputs'])
        self.assertEqual(['addons/scene/tests/test_scene.py:9'],result['unresolved_file_reads'])
        self.assertEqual(['addons/core/model.py'],result['special_git_entries'])
        self.assertFalse(result['reuse_ready'])

    def test_cycles_and_order_do_not_change_result(self):
        self.graph['core']['depends'].add('scene')
        first=self.inventory()
        second=planner.inventory_from_tree(dict(reversed(list(self.graph.items()))),['other','scene'],dict(reversed(list(self.entries.items()))))
        self.assertEqual(first,second)

    def test_inventory_does_not_change_existing_selection_or_shards(self):
        graph={'a':{'depends':set(),'prefix':'addons/a/','tests':True}}
        def git(*args):return 'addons/a/tests' if args[0]=='ls-tree' else 'a'*40
        with patch.object(planner.impact,'git',side_effect=git),patch.object(planner.impact,'snapshot',return_value=graph), \
             patch.object(planner,'target_input_inventory',return_value={'diagnostic':True}):
            original=planner.build_plan('','head')
            observed=planner.build_plan('','head',include_inputs=True)
        self.assertEqual({'diagnostic':True},observed.pop('input_inventory'))
        self.assertEqual(original,observed)

    def test_tree_mode_and_blob_are_both_recorded(self):
        raw='100755 blob '+'a'*40+'\taddons/scene/tests/test_scene.py\0'
        with patch.object(planner.impact,'git',return_value=raw):
            result=planner.target_input_inventory('a'*40,self.graph,['scene'])
        self.assertEqual({'mode':'100755','kind':'blob','oid':'a'*40},result['files']['addons/scene/tests/test_scene.py'])
        self.assertFalse(result['reuse_authority'])


class CandidateComparisonTest(unittest.TestCase):
    def setUp(self):
        self.base, self.previous, self.head = 'a'*40, 'b'*40, 'c'*40
        self.plan = {'base': self.base, 'head': self.head, 'modules': ['core', 'scene'],
                     'shards': planner.partition(['core', 'scene'])}
        self.graph = {name: {'prefix': 'addons/'+name+'/', 'depends':set(), 'file_inputs':[]}
                      for name in self.plan['modules']}
        self.entries = {'addons/'+name+'/tests/test_one.py':
                        {'mode':'100644','kind':'blob','oid':'d'*40} for name in self.graph}
        self.before = planner.inventory_from_tree(self.graph, self.plan['modules'], self.entries)
        self.after = copy.deepcopy(self.before)

    def compare(self):
        with patch.object(planner.impact, 'git', side_effect=lambda *args: '1' if args[0]=='rev-list' else '') as git, \
             patch.object(planner.impact, 'snapshot', return_value=self.graph), \
             patch.object(planner, 'target_input_inventory', side_effect=[self.after, self.before]):
            result = planner.compare_previous_candidate(self.plan, self.previous)
        git.assert_any_call('merge-base', '--is-ancestor', self.previous, self.head)
        return result

    def test_distinct_baselines_and_no_ci_selection_mutation(self):
        original = copy.deepcopy(self.plan)
        result = self.compare()
        self.assertEqual(self.plan, original)
        self.assertEqual(self.base, result['integration_base'])
        self.assertEqual(self.previous, result['incremental_base'])
        self.assertFalse(result['execution_selection_changed'])
        self.assertEqual({'RUN':0,'REUSE':0,'BLOCK':2}, result['counts'])

    def test_changed_inputs_require_only_matching_target(self):
        entries = copy.deepcopy(self.entries)
        path = 'addons/scene/tests/test_one.py'; entries[path]['oid']='e'*40
        self.after = planner.inventory_from_tree(self.graph, self.plan['modules'], entries)
        result = self.compare()
        self.assertEqual({'RUN':1,'REUSE':0,'BLOCK':1}, result['counts'])
        row = next(row for row in result['decisions'] if row['target']=='scene')
        self.assertEqual([path], row['changed_known_inputs'])
        self.assertEqual('known_inputs_changed', row['reason'])

    def test_deleted_input_and_file_mode_are_not_equal(self):
        for mode in ('100755', None):
            entries = copy.deepcopy(self.entries); path='addons/core/tests/test_one.py'
            if mode: entries[path]['mode']=mode
            else: del entries[path]
            self.after=planner.inventory_from_tree(self.graph,self.plan['modules'],entries)
            with self.subTest(mode=mode):
                row=self.compare()['decisions'][0]
                self.assertEqual('RUN',row['decision'])
                self.assertEqual([path],row['changed_known_inputs'])

    def test_absent_previous_target_requires_run(self):
        del self.before['targets']['scene']
        row=self.compare()['decisions'][1]
        self.assertEqual('RUN',row['decision'])
        self.assertEqual('no_previous_target',row['reason'])

    def test_inventory_cannot_self_authorize_success_or_reuse(self):
        for target in self.before['targets'].values():
            target.update(status='passed',reuse_ready=True,dependency_closure_complete=True)
        result=self.compare()
        self.assertEqual(0,result['counts']['REUSE'])
        self.assertFalse(result['reuse_authority'])
        self.assertTrue(all(row['previous_receipt'] is None for row in result['decisions']))

    def test_non_exact_or_non_ancestor_candidate_refused(self):
        with self.assertRaises(ValueError):
            planner.compare_previous_candidate(self.plan, 'HEAD~1')
        import subprocess
        with patch.object(planner.impact,'git',side_effect=subprocess.CalledProcessError(1,['git'])):
            with self.assertRaises(subprocess.CalledProcessError):
                planner.compare_previous_candidate(self.plan,self.previous)

    def compare_history(self, history, inventories, distances):
        def git(*args):
            if args[0]=='rev-list':
                return str(distances[args[-1].split('..')[0]])
            return ''
        def inventory(sha, graph, modules):
            return self.after if sha==self.head else inventories[sha]
        with patch.object(planner.impact,'git',side_effect=git), \
             patch.object(planner.impact,'snapshot',return_value=self.graph), \
             patch.object(planner,'target_input_inventory',side_effect=inventory):
            return planner.compare_candidate_history(self.plan,history)

    def test_targets_can_select_different_historical_candidates(self):
        older='e'*40
        recent_entries=copy.deepcopy(self.entries)
        recent_entries['addons/scene/tests/test_one.py']['oid']='f'*40
        older_entries=copy.deepcopy(self.entries)
        older_entries['addons/core/tests/test_one.py']['oid']='f'*40
        histories={self.previous:planner.inventory_from_tree(self.graph,self.plan['modules'],recent_entries),
                   older:planner.inventory_from_tree(self.graph,self.plan['modules'],older_entries)}
        result=self.compare_history([self.previous,older],histories,{self.previous:1,older:3})
        self.assertEqual([self.previous,older],[r['input_comparison_candidate'] for r in result['decisions']])
        self.assertEqual({'RUN':0,'REUSE':0,'BLOCK':2},result['counts'])
        self.assertEqual(self.base,result['integration_base'])

    def test_history_order_and_duplicates_do_not_affect_selection(self):
        older='e'*40
        histories={self.previous:self.before,older:self.before}
        distances={self.previous:1,older:3}
        a=self.compare_history([older,self.previous,older],histories,distances)
        b=self.compare_history([self.previous,older],histories,distances)
        self.assertEqual(a,b)
        self.assertEqual([self.previous,self.previous],[r['input_comparison_candidate'] for r in a['decisions']])

    def test_same_candidate_retry_does_not_fabricate_success(self):
        result=self.compare_history([self.head],{}, {self.head:0})
        self.assertTrue(all(row['same_candidate_retry'] for row in result['decisions']))
        self.assertEqual({'RUN':0,'REUSE':0,'BLOCK':2},result['counts'])
        self.assertFalse(result['previous_candidate_execution_verified'])
        self.assertTrue(all(row['previous_receipt'] is None for row in result['decisions']))

    def test_empty_history_is_not_a_successful_empty_plan(self):
        with self.assertRaises(ValueError):
            planner.compare_candidate_history(self.plan,[])


class HistoricalReceiptSelectionTest(unittest.TestCase):
    def setUp(self):
        self.head='c'*40;self.old='b'*40
        self.plan={'head':self.head,'base':'a'*40,'modules':['core','scene']}
        self.inventory={'targets':{name:{'known_inputs_sha256':fingerprint,'blockers':['scope_not_certified']}
            for name,fingerprint in [('core','d'*64),('scene','e'*64)]}}
        self.results={}

    def locator(self,module,artifact,**overrides):
        return dict({'module':module,'head':self.old,'run_id':10,'attempt':1,'artifact_id':artifact,'shard':0},**overrides)

    def result(self,module,**overrides):
        return dict({'module':module,'source_head':self.old,'integrity':'verified','platform_origin':'verified',
            'scope_plan':{'target':module,'known_inputs_sha256':self.inventory['targets'][module]['known_inputs_sha256']},
            'issued_at':'2026-10-24T10:00:00+00:00','receipt_sha256':'f'*64,
            'actual_duration_seconds':12,'blockers':['environment_not_attested'],'reuse_ready':False},**overrides)

    def select(self,locators):
        def verify(**kwargs):
            value=self.results[kwargs['artifact_id']]
            if isinstance(value,Exception):raise value
            return value
        with patch.object(planner.impact,'git',return_value=''), \
             patch.object(planner.impact,'snapshot',return_value={}), \
             patch.object(planner,'target_input_inventory',return_value=self.inventory), \
             patch.object(planner.execution_receipt,'verify_github_origin',side_effect=verify):
            return planner.select_historical_receipts(self.plan,locators)

    def test_each_target_uses_its_authenticated_history(self):
        self.results={1:self.result('core'),2:self.result('scene',source_head=self.head)}
        rows=[self.locator('core',1),self.locator('scene',2,head=self.head,attempt=2)]
        original=copy.deepcopy(self.plan);result=self.select(rows)
        self.assertEqual(original,self.plan)
        self.assertEqual({'RUN':0,'REUSE':0,'BLOCK':2},result['counts'])
        self.assertEqual([1,2],[r['previous_receipt']['locator']['artifact_id'] for r in result['decisions']])

    def test_failed_or_expired_latest_does_not_hide_older_success(self):
        self.results={1:self.result('core'),2:ValueError('expired or failed attempt')}
        result=self.select([self.locator('core',2,attempt=2),self.locator('core',1)])
        row=result['decisions'][0]
        self.assertEqual(1,row['previous_receipt']['locator']['artifact_id'])
        self.assertEqual(1,len(row['rejected_candidates']))

    def test_matching_input_beats_newer_incompatible_result(self):
        self.results={1:self.result('core'),2:self.result('core',issued_at='2026-10-24T11:00:00+00:00',
            scope_plan={'target':'core','known_inputs_sha256':'0'*64})}
        result=self.select([self.locator('core',2),self.locator('core',1)])
        self.assertEqual(1,result['decisions'][0]['previous_receipt']['locator']['artifact_id'])

    def test_changed_inputs_require_run(self):
        self.results={1:self.result('core',scope_plan={'target':'core','known_inputs_sha256':'0'*64})}
        self.assertEqual('RUN',self.select([self.locator('core',1)])['decisions'][0]['decision'])

    def test_all_rejected_history_blocks_instead_of_green(self):
        self.results={1:ValueError('foreign repository')}
        result=self.select([self.locator('core',1)])
        self.assertEqual('BLOCK',result['decisions'][0]['decision'])
        self.assertEqual('history_authentication_failed',result['decisions'][0]['reason'])

    def test_isolated_authority_matching_receipt_selects_reuse(self):
        self.results={1:self.result('core',isolated_execution_authority='verified_workflow_execution')}
        result=self.select([self.locator('core',1)])
        row=result['decisions'][0]
        self.assertEqual('REUSE',row['decision'])
        self.assertTrue(row['reuse_authorized'])
        self.assertEqual('authenticated_reuse_ready_inputs_match',row['reason'])
        self.assertEqual(12,row['estimated_saved_time'])
        self.assertTrue(result['reuse_authority'])
        self.assertEqual({'RUN':1,'REUSE':1,'BLOCK':0},result['counts'])
        self.assertEqual('RUN',result['decisions'][1]['decision'])

    def test_locator_cannot_supply_verdict_or_escape_target(self):
        for change in ({'reuse_ready':True},{'head':'main'},{'module':'other'},{'attempt':True}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.select([{**self.locator('core',1),**change}])

    def test_source_authentication_does_not_authorize_reuse(self):
        self.results={1:self.result('core',reuse_ready=True,blockers=[])}
        result=self.select([self.locator('core',1)])
        self.assertFalse(result['reuse_authority'])
        self.assertEqual('BLOCK',result['decisions'][0]['decision'])
        self.assertEqual(0,result['decisions'][0]['estimated_saved_time'])

    def test_apply_reuse_decision_partitions_only_run_and_validates_coverage(self):
        decisions=[{'target':'core','decision':'REUSE'},
                   {'target':'scene','decision':'RUN','previous_actual_duration':20}]
        result=planner.apply_reuse_decision(self.plan,decisions)
        self.assertEqual(['scene'],[m for shard in result['shards'] for m in shard['modules']])
        self.assertEqual(['scene'],result['reuse_decision']['run'])
        self.assertEqual(['core'],result['reuse_decision']['reuse'])
        self.assertTrue(result['reuse_decision']['execution_required'])
        self.assertEqual(['scene'],result['shard_scheduling']['weighted_modules'])

    def test_focused_reuse_preserves_frozen_tasks_and_rejects_selector_tampering(self):
        source = copy.deepcopy(self.plan)
        source.update(scope_mode='focused', focused_selectors={'core': ['*/core:TestFacts']},
                      independent_audits={'excluded_classes': {'core': ['TestUnrelatedAudit']}},
                      shards=planner.partition_tasks([
                          {'module': module, 'execution': '', 'test_tags': '', 'estimated_duration_seconds': 1.0}
                          for module in source['modules']]))
        for reused in (set(), {'scene'}, set(source['modules'])):
            with self.subTest(reused=reused):
                decisions = [{'target': module, 'decision': 'REUSE' if module in reused else 'RUN',
                              'previous_receipt': {'locator': {'target': module}}}
                             for module in source['modules']]
                frozen = planner.apply_reuse_decision(source, decisions)
                roundtrip = json.loads(json.dumps(frozen))
                with patch.object(planner, 'select_historical_receipts', return_value={'decisions': decisions}) as authority:
                    planner.validate_execution_plan(roundtrip, source)
                    if reused:
                        authority.assert_called_once()
                if reused:
                    with patch.object(planner, 'select_historical_receipts', return_value={'decisions': []}):
                        with self.assertRaisesRegex(ValueError, 'reuse evidence is no longer valid'):
                            planner.validate_execution_plan(roundtrip, source)
                self.assertTrue(all(task['test_tags'] == '' for task in planner.shard_task_rows(frozen)))
                if frozen['shards']:
                    frozen['shards'][0]['tasks'][0]['test_tags'] = '/core'
                    with self.assertRaisesRegex(ValueError, 'frozen task selectors'):
                        planner.validate_execution_plan(frozen, source)

    def test_apply_reuse_decision_all_reuse_has_zero_shards(self):
        decisions=[{'target':'core','decision':'REUSE'},{'target':'scene','decision':'REUSE'}]
        result=planner.apply_reuse_decision(self.plan,decisions)
        self.assertEqual([],result['shards'])
        self.assertFalse(result['reuse_decision']['execution_required'])

    def test_apply_reuse_decision_refuses_blocked_targets(self):
        decisions=[{'target':'core','decision':'BLOCK'},{'target':'scene','decision':'RUN'}]
        with self.assertRaisesRegex(ValueError,'blocked targets'):
            planner.apply_reuse_decision(self.plan,decisions)

    def test_apply_reuse_decision_refuses_incomplete_or_invalid_scope(self):
        for decisions in ([], [{'target':'core','decision':'REUSE'}],
                [{'target':'core','decision':'REUSE'},{'target':'core','decision':'RUN'}],
                [{'target':'core','decision':'RUN'},{'target':'other','decision':'RUN'}],
                [{'target':'core','decision':'MAYBE'},{'target':'scene','decision':'RUN'}]):
            with self.subTest(decisions=decisions):
                with self.assertRaises(ValueError):
                    planner.apply_reuse_decision(self.plan,decisions)

    def test_empty_history_requires_execution_not_zero_test_pass(self):
        self.assertEqual({'RUN':2,'REUSE':0,'BLOCK':0},self.select([])['counts'])


if __name__ == '__main__':
    unittest.main()
