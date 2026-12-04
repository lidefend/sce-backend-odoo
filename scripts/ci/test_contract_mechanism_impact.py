from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

try:
    from scripts.ci import contract_mechanism_impact as impact, ci_risk_classifier as risk
except ImportError:
    import contract_mechanism_impact as impact
    import ci_risk_classifier as risk


class ContractMechanismImpactTests(unittest.TestCase):
    def test_facts_are_inputs_not_mechanism_changes(self):
        paths = ['addons/smart_construction_core/views/core/project_views.xml',
                 'addons/smart_construction_core/data/business_categories.xml',
                 'addons/smart_construction_core/data/product_menu_source.json']
        result = impact.assess(paths)
        self.assertFalse(result['mechanism_changed'])
        self.assertEqual(sorted(paths), result['configuration_facts'])
        self.assertEqual('inherited_locked_mechanism', result['alignment'])
        self.assertFalse(result['tests_executed'])
        self.assertFalse(risk.classify(paths, event_name='pull_request').frontend_contract_release_required)
        # Configuration may still need native ORM validation; alignment reuse is
        # neither a permission bypass nor a claim that those tests have passed.
        self.assertTrue(risk.classify(paths, event_name='pull_request').orm_required)

    def test_mechanism_factors_are_independent_and_mixed_changes_cannot_mask_them(self):
        for path in ('addons/smart_core/core/native_view_projection.py',
                     'addons/smart_core/app_config_engine/services/native_parse_service.py',
                     'frontend/apps/web/src/app/contracts/v2/schema.ts',
                     'frontend/apps/web/src/app/contracts/onchangeFeedbackEvaluation.ts',
                     'frontend/apps/web/src/app/contracts/unifiedPageContractV2.ts',
                     'frontend/apps/web/src/pages/contractForm/one2manyUtils.ts',
                     'addons/smart_construction_core/core_extension_contract_normalizers.py',
                     'frontend/pnpm-lock.yaml'):
            with self.subTest(path=path):
                result = impact.assess([path, 'addons/example/views/form.xml'])
                self.assertTrue(result['mechanism_changed'])
                self.assertIn(path, result['factor_hits'])
                self.assertEqual('revalidation_required', result['alignment'])

    def test_tools_and_tests_do_not_change_production_conversion(self):
        result = impact.assess(['scripts/ci/contract_mechanism_impact.py',
                                'addons/smart_core/tests/test_ui_contract_v2.py'])
        self.assertFalse(result['mechanism_changed'])
        self.assertEqual(['scripts/ci/contract_mechanism_impact.py'], result['assessment_inputs'])

    def test_invalid_paths_do_not_inherit_alignment(self):
        for path in ('../x', '/absolute', 'a\\b', ''):
            self.assertTrue(impact.assess([path])['mechanism_changed'])

    def test_policy_change_cannot_certify_its_own_runtime_change(self):
        result = impact.assess(['config/ci/contract_mechanism_impact_v1.json',
                                'addons/example/views/form.xml'])
        self.assertTrue(result['mechanism_changed'])
        self.assertIn('assessment_and_runtime_changed_together',
                      result['factor_hits']['addons/example/views/form.xml'])

    def test_local_plan_and_remote_consume_the_same_factor_decision(self):
        from scripts.verify.frontend_dev_incremental import remote_scope_projection
        for paths in (['addons/example/views/form.xml'],
                      ['addons/smart_core/core/native_view_projection.py']):
            local = remote_scope_projection(paths)['contractMechanismImpact']
            remote = risk.classify(paths, event_name='pull_request').mechanism_impact
            self.assertEqual(local, remote)

    def test_vue_style_proof_rejects_rules_and_bindings(self):
        old = '<template><div>{{ label }}</div></template>\n<script setup>const label = 1</script>\n<style scoped>div { color: red; }</style>\n'
        self.assertTrue(impact.style_only(old, old.replace('red', 'blue')))
        for new in (old.replace('label = 1', 'label = 2'),
                    old.replace('{{ label }}', '{{ other }}'),
                    old.replace('scoped', ''), old.replace('red', 'v-bind(color)'),
                    old.replace('red', '@import "other.css"'),
                    old.replace('red', '</STYLE><SCRIPT>bad()</SCRIPT><STYLE>'),
                    old.replace('red', '@use "other.scss"'),
                    old + '<script>bad()</script>', old):
            with self.subTest(new=new):
                self.assertFalse(impact.style_only(old, new))

    def test_real_git_style_diff_narrows_remote_but_script_edit_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q'); git('config', 'user.email', 'ci@example.invalid'); git('config', 'user.name', 'CI')
            path = 'frontend/apps/web/src/components/design-system/ScDialog.vue'
            file = root / path; file.parent.mkdir(parents=True)
            file.write_text('<template><div/></template>\n<style scoped>div { color: red; }</style>\n')
            git('add', '.'); git('commit', '-qm', 'base'); base = git('rev-parse', 'HEAD')
            file.write_text(file.read_text().replace('red', 'blue'))
            git('add', '.'); git('commit', '-qm', 'style'); head = git('rev-parse', 'HEAD')
            with patch.object(risk, 'ROOT', root):
                result = risk.classify([path], event_name='pull_request', base=base, head=head)
            self.assertFalse(result.frontend_contract_release_required)
            self.assertEqual('standard', result.frontend_mode)
            self.assertEqual(1, len(result.mechanism_impact['semantic_proofs']))
            local = impact.assess([path], root=root, base=base, head='WORKTREE')
            self.assertEqual(result.mechanism_impact['factor_hits'], local['factor_hits'])
            self.assertEqual(result.mechanism_impact['semantic_proofs'], local['semantic_proofs'])
            file.write_text(file.read_text().replace('<div/>', '<div v-if="allowed"/>'))
            git('add', '.'); git('commit', '-qm', 'interpreter'); head = git('rev-parse', 'HEAD')
            self.assertTrue(impact.assess([path], root=root, base=base, head=head)['mechanism_changed'])
            self.assertTrue(impact.assess([path], root=root)['mechanism_changed'])

    def test_native_facts_narrow_local_and_remote_without_mechanism_regression(self):
        from scripts.verify import frontend_dev_incremental as local
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True,
                                      text=True, capture_output=True).stdout.strip()
            git('init', '-q'); git('config', 'user.email', 'ci@example.invalid'); git('config', 'user.name', 'CI')
            path = 'addons/smart_construction_core/views/core/contract_views.xml'
            file = root / path; file.parent.mkdir(parents=True)
            carrier = root / impact.CONFIG_TEST_PATH; carrier.parent.mkdir(parents=True)
            carrier.write_text('class TestConfigurationFactValidity: pass\n')
            (root / f'addons/{impact.CONFIG_MODULE}/__manifest__.py').write_text(repr({'data': ['views/core/contract_views.xml']}))
            original = '<odoo><record id="view" model="ir.ui.view"><field name="arch" type="xml"><form><group col="2"><field name="name"/></group></form></field></record></odoo>'
            file.write_text(original)
            git('add', '.'); git('commit', '-qm', 'baseline'); base = git('rev-parse', 'HEAD')
            file.write_text(original.replace('col="2"', 'col="4"'))
            with patch.object(local, 'ROOT', root), patch.object(local, 'resolve_run', return_value=('run', {'baseline_sha': base})):
                selected = local.select_iteration_targets([path])
            self.assertIn(impact.CONFIG_TARGET, selected)
            self.assertFalse(any(p.endswith(('.module_baseline', '.orm')) and p != impact.CONFIG_TARGET for p in selected))
            git('add', '.'); git('commit', '-qm', 'layout'); head = git('rev-parse', 'HEAD')
            remote = impact.native_configuration_scope([path], root=root, base=base, head=head)
            self.assertEqual(remote, json.loads(json.dumps(remote)))
            self.assertEqual(impact.CONFIG_MODULE, remote['module'])
            self.assertEqual([path], remote['paths'])
            self.assertIsNone(impact.native_configuration_scope([path, 'addons/smart_core/core/native_view_projection.py'], root=root, base=base, head=head))
            for invalid in (original.replace('col="2"', 'groups="base.group_system"'),
                            original.replace('name="name"', 'name="name" domain="[]"'),
                            original.replace('model="ir.ui.view"', 'model="ir.rule"'),
                            original.replace('id="view"', 'id="new_view"'),
                            '<odoo><function model="x" name="write"/></odoo>'):
                file.write_text(invalid)
                self.assertIsNone(impact.native_configuration_scope([path], root=root, base=base))
            file.write_text(original.replace('col="2"', 'col="4"'))
            carrier.write_text('changed carrier\n')
            self.assertIsNone(impact.native_configuration_scope([path], root=root, base=base))


if __name__ == '__main__':
    unittest.main()
