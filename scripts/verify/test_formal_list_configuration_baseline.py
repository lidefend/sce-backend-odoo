"""Execute the shipped P1 hook with its real P0 composer and bounded ORM doubles."""
import ast
from copy import deepcopy
import importlib.util
import logging
from pathlib import Path
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('orchestrator_tests', ROOT / 'addons/smart_core/tests/test_view_orchestrator.py')
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)
helpers._load_orchestrator()
source = ROOT / 'addons/smart_construction_core/core_extension.py'
node = next(n for n in ast.parse(source.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == 'smart_core_source_content')
namespace = {'_user_confirmed_formal_list_action_ids': lambda env: {775},
             '_sc_text': lambda value: str(value or '').strip(),
             '_sc_positive_int': lambda value, default: int(value or default)}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), 'exec'), namespace)
import sys
sys.path.insert(0, str(ROOT / 'addons/smart_core'))
from core.contract_source_extensions import apply_source_content
from core.form_configuration_compiler import FormConfigurationError
from unittest.mock import patch


def finalize(env, data, context):
    declaration = namespace[node.name](env, data, context)
    return apply_source_content(env, data, declaration)



class Record:
    id = 10
    native_arch = '<tree><field name="name"/><field name="request_amount_display" sum="申请付款金额合计"/><field name="note" optional="hide"/></tree>'
    def get_view(self, **_): return {"arch": self.native_arch}
    def sudo(self): return self
    def browse(self, _): return self
    def exists(self): return True
    def with_context(self, **_): return self
    def with_user(self, _): return self
    def _safe_get_view_data(self, *_): return self.get_view()
    def _generate_from_fields_view_get(self, *_, view_data=None):
        if view_data != self.get_view():
            raise AssertionError("projection must consume the same native view")
        return self
    def get_contract_api(self, **_): return {'columns': [], 'columns_schema': []}
    def fields_get(self):
        return {'name': {'string': '编号', 'type': 'char'}, 'request_amount_display': {'type': 'monetary'}, 'note': {'type': 'char'}, 'amount': {'type': 'monetary'}, 'currency_id': {'type': 'many2one'}}


class FormalListConfigurationTest(unittest.TestCase):
    def run_hook(self, columns=None, rows=None, prior_schema=None):
        action = Record()
        action.res_model = 'payment.request'
        action.view_id = Record()
        action.view_id.arch_db = '<tree><field name="name"/><field name="request_amount_display" sum="申请付款金额合计"/><field name="note" optional="hide"/></tree>'
        class Env(dict): user = object()
        env = Env({'ir.actions.act_window': action, 'app.view.config': Record(), 'payment.request': Record()})
        data = {'model': 'payment.request', 'view_type': 'tree', 'action_id': 775, 'fields': {}, 'views': {}}
        if columns is not None:
            env['ui.business.config.contract'] = helpers._ConfigModel({'view_orchestration': {'views': {'tree': {'columns': rows or [{'name': name, 'sequence': i + 1} for i, name in enumerate(columns)]}}}})
            data['list_profile'] = {'columns': columns, 'fact_columns': columns, 'column_policy': {'reason': 'business_list_config_contract_authoritative'}}
        if prior_schema:
            data['views'] = {'tree': {'columns_schema': prior_schema}}
        before = deepcopy(data)
        result = finalize(env, data, {'view_type': 'tree'})
        self.assertEqual(data, before, 'source must not be mutated')
        return result

    def test_effective_inherited_view_is_the_native_fact(self):
        with patch.object(Record, 'native_arch', '<tree><field name="note" string="Inherited label"/></tree>'):
            result = self.run_hook()
        self.assertEqual(result['views']['tree']['columns'], ['note'])
        self.assertEqual(result['views']['tree']['columns_schema'][0]['label'], 'Inherited label')

    def test_invalid_native_surface_is_an_explicit_gap(self):
        with patch.object(Record, 'native_arch', '<form/>'):
            with self.assertRaises(FormConfigurationError) as caught:
                self.run_hook()
        self.assertEqual(caught.exception.code, 'NATIVE_LIST_FACTS_UNAVAILABLE')

    def test_missing_configured_column_cannot_be_silently_dropped(self):
        with self.assertRaises(FormConfigurationError) as caught:
            self.run_hook(['name', 'missing_column'])
        self.assertEqual(caught.exception.code, 'CONTRACT_COLUMN_PROJECTION_GAP')
        self.assertEqual(caught.exception.details['missing_columns'], ['missing_column'])

    def test_configured_column_can_use_authorized_native_model_metadata(self):
        result = self.run_hook(['amount', 'name'])
        self.assertEqual(result['views']['tree']['columns'], ['amount', 'name'])
        self.assertEqual(result['views']['tree']['columns_schema'][0]['type'], 'monetary')

    def test_missing_native_field_metadata_is_an_explicit_gap(self):
        with patch.object(Record, 'native_arch', '<tree><field name="unknown"/></tree>'):
            with self.assertRaises(FormConfigurationError) as caught:
                self.run_hook()
        self.assertEqual(caught.exception.code, 'CONTRACT_FIELD_PROJECTION_GAP')

    def test_missing_binding_reference_is_an_explicit_gap(self):
        metadata = Record().fields_get()
        del metadata['amount']
        with patch.object(Record, 'fields_get', return_value=metadata):
            with self.assertRaises(FormConfigurationError) as caught:
                self.run_hook()
        self.assertEqual(caught.exception.code, 'CONTRACT_FIELD_BINDING_GAP')

    def test_source_content_cannot_replace_contract_structure(self):
        source = {'views': {'tree': {'columns': ['name']}}}
        before = deepcopy(source)
        with self.assertRaises(FormConfigurationError):
            apply_source_content(None, source, {'schema': 'contract-source-content/v1',
                'authority': 'test', 'views': {}})
        self.assertEqual(source, before)

    def test_relation_restrictions_are_scoped_to_the_owner_occurrences(self):
        nested = {'policies': {'can_create': True, 'can_unlink': True}}
        relation = {'policies': {'can_create': False, 'can_unlink': True},
                    'form': {'subviews': {'line_ids': nested}}}
        source = {'model': 'parent', 'views': {'form': {
            'layout': [{'type': 'notebook', 'pages': [{'kind': 'field', 'name': 'line_ids',
                'field_info': {'subview': deepcopy(relation)}}]}],
            'subviews': {'line_ids': relation}}}}
        env = {'parent': types.SimpleNamespace(_fields={'line_ids': types.SimpleNamespace(type='one2many')})}
        declaration = {'schema': 'contract-source-content/v1', 'authority': 'test',
            'relation_restrictions': [{'owner_model': 'parent', 'field': 'line_ids',
            'allow_create': True, 'allow_unlink': False, 'reason_code': 'business_state'}]}
        result = apply_source_content(env, source, declaration)
        form = result['views']['form']
        for carrier in (form['subviews']['line_ids'], form['layout'][0]['pages'][0]['field_info']['subview']):
            self.assertFalse(carrier['policies']['can_create'])
            self.assertFalse(carrier['policies']['can_unlink'])
            self.assertTrue(carrier['form']['subviews']['line_ids']['policies']['can_unlink'])
        self.assertTrue(source['views']['form']['subviews']['line_ids']['policies']['can_unlink'])
        declaration['relation_restrictions'][0]['owner_model'] = 'foreign'
        with self.assertRaises(FormConfigurationError) as caught:
            apply_source_content(env, source, declaration)
        self.assertEqual(caught.exception.code, 'CONTRACT_RELATION_OWNER_MISMATCH')
        declaration['relation_restrictions'][0]['owner_model'] = 'parent'
        del source['views']['form']['subviews']['line_ids']['policies']
        with self.assertRaises(FormConfigurationError) as caught:
            apply_source_content(env, source, declaration)
        self.assertEqual(caught.exception.code, 'CONTRACT_RELATION_POLICY_GAP')

    def test_progress_entry_keeps_percentage_points_as_native_numbers(self):
        from xml.etree import ElementTree
        from core.unified_page_contract_v2_assembler import _field_widget, _strict_field_descriptor

        module = ROOT / 'addons/smart_construction_core'
        views = module / 'views'
        for filename, menu in (('menu.xml', 'menu_sc_project_progress'),
                               ('menu_business_taxonomy.xml', 'menu_sc_construction_progress')):
            entry = ElementTree.parse(views / filename).find(f".//menuitem[@id='{menu}']")
            self.assertEqual(entry.attrib['action'].removeprefix('smart_construction_core.'),
                             'action_project_progress_entry')
        xml = ElementTree.parse(views / 'core/cost_domain_views.xml')
        action = xml.find(".//record[@id='action_project_progress_entry']")
        self.assertEqual(action.findtext("field[@name='res_model']"), 'project.progress.entry')
        model = ast.parse((module / 'models/core/progress_entry.py').read_text())
        rate, = (node.value for node in ast.walk(model) if isinstance(node, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == 'progress_rate' for t in node.targets))
        self.assertEqual(rate.func.attr, 'Float')
        for kind in ('tree', 'form'):
            view = xml.find(f".//record[@id='view_project_progress_entry_{kind}']")
            self.assertEqual(view.findtext("field[@name='model']"), 'project.progress.entry')
            field, = view.findall(".//field[@name='progress_rate']")
            info = {'name': field.attrib['name'], 'type': 'float', 'native_widget': field.get('widget'),
                    'string': field.get('string', ast.literal_eval(rate.args[0]))}
            widget = _field_widget(info, layout_type='table' if kind == 'tree' else 'form')
            descriptor = _strict_field_descriptor(widget, model_name='project.progress.entry')
            self.assertEqual(descriptor['semanticType'], 'number', kind)
            self.assertIn('%', descriptor['label'])
            self.assertNotIn('unit', descriptor)
            if kind == 'form':
                self.assertEqual(field.get('readonly'), "state != 'draft'")
                self.assertIn('35%', field.attrib['help'])

    def test_plan_canonical_subview_reaches_the_assembled_occurrence(self):
        from core.unified_page_contract_v2_assembler import _normalize_native_layout_nodes

        field = types.SimpleNamespace(type='one2many', comodel_name='sc.plan.line')
        env = {'sc.plan': types.SimpleNamespace(_fields={'line_ids': field})}
        info = {'name': 'line_ids', 'type': field.type, 'relation': field.comodel_name}
        policy = {'can_create': True, 'can_unlink': True, 'inline_edit': True}
        source = {'model': 'sc.plan', 'view_type': 'form', 'fields': {'line_ids': info},
                  'views': {'form': {
                      'layout': [{'type': 'field', 'name': 'line_ids', 'fieldInfo': info}],
                      'subviews': {'line_ids': {'policies': policy}},
                  }}}
        for state, allowed in (('draft', True), ('confirmed', False)):
            with self.subTest(state=state):
                source['record'] = {'id': 7, 'state': state, 'validation_status': 'no'}
                contract = finalize(env, source, {})
                form = contract['views']['form']
                nodes = _normalize_native_layout_nodes(
                    form['layout'], contract['fields'], layout_type='form', form_subviews=form['subviews'],
                    container_status=[], widget_status=[],
                )
                actual = nodes[0]['fieldInfo']['subview']['policies']
                self.assertIs(actual['can_create'], allowed)
                self.assertIs(actual['can_unlink'], allowed)
                self.assertTrue(actual['inline_edit'])
                if not allowed:
                    self.assertEqual(actual['reason_code'], 'PLAN_NODE_BASELINE_LOCKED')
        self.assertTrue(policy['can_create'])
        self.assertNotIn('subview', info)

    def test_owner_policy_must_be_complete_and_consistent_before_locking(self):
        field = types.SimpleNamespace(type='one2many', comodel_name='child')
        env = {'parent': types.SimpleNamespace(_fields={'line_ids': field})}
        declaration = {'schema': 'contract-source-content/v1', 'authority': 'test',
            'relation_restrictions': [{'owner_model': 'parent', 'field': 'line_ids',
                'allow_create': False, 'allow_unlink': False, 'reason_code': 'locked'}]}
        native = {'policies': {'can_create': True, 'can_unlink': False}}
        occurrence = {'type': 'field', 'name': 'line_ids', 'fieldInfo': {'relation': 'child'}}
        form = {'layout': [occurrence], 'subviews': {'line_ids': native}}
        source = {'model': 'parent', 'views': {'form': form}}
        before = deepcopy(source)
        locked = apply_source_content(env, source, declaration)['views']['form']
        self.assertEqual(locked['subviews']['line_ids']['policies'],
                         {'can_create': False, 'can_unlink': False, 'reason_code': 'locked'})
        self.assertEqual(source, before)

        for name, local in (
            ('empty', {}), ('incomplete', {'policies': {'can_create': True}}),
            ('nonboolean', {'policies': {'can_create': 1, 'can_unlink': False}}),
            ('conflicting', {'policies': {'can_create': True, 'can_unlink': True}}),
        ):
            with self.subTest(name=name):
                candidate = deepcopy(source)
                candidate['views']['form']['layout'][0]['fieldInfo']['subview'] = local
                with self.assertRaises(FormConfigurationError) as caught:
                    apply_source_content(env, candidate, declaration)
                self.assertEqual(caught.exception.code, 'CONTRACT_RELATION_POLICY_GAP')

        occurrence['fieldInfo']['relation'] = 'different.child'
        with self.assertRaises(FormConfigurationError) as caught:
            apply_source_content(env, source, declaration)
        self.assertEqual(caught.exception.code, 'CONTRACT_RELATION_OWNER_MISMATCH')
        occurrence['fieldInfo']['relation'] = 'child'
        form['subviews'] = {'other_ids': native}
        source['fields'] = {'line_ids': {'subview': native}}
        with self.assertRaises(FormConfigurationError) as caught:
            apply_source_content(env, source, declaration)
        self.assertEqual(caught.exception.code, 'CONTRACT_RELATION_POLICY_GAP')

    def test_label_only_keeps_native_schema_and_locks(self):
        base = self.run_hook()
        columns = base['views']['tree']['columns']
        updated = self.run_hook(columns, [{'name': name, 'sequence': i + 1, **({'label': '改后编号'} if name == 'name' else {})} for i, name in enumerate(columns)])
        schema = updated['views']['tree']['columns_schema']
        expected = deepcopy(base['views']['tree']['columns_schema'])
        expected[0].update(label='改后编号', string='改后编号')
        self.assertEqual(schema, expected)
        self.assertEqual(updated['list_profile']['preference_policy'], base['list_profile']['preference_policy'])
        self.assertEqual(schema[1]['value_field'], 'amount')
        self.assertEqual(schema[1]['sort_field'], 'amount')
        self.assertEqual(schema[2]['optional'], 'hide')

    def test_full_configuration_can_reduce_and_reorder_columns(self):
        result = self.run_hook(['note', 'name'])
        self.assertEqual(result['views']['tree']['columns'], ['note', 'name'])
        self.assertEqual([r['name'] for r in result['views']['tree']['columns_schema']], ['note', 'name'])
        self.assertEqual(result['list_profile']['preference_policy']['locked_columns'], ['note', 'name'])
        self.assertFalse(result['list_profile']['preference_policy']['allow_visibility'])

    def test_formal_list_uses_the_tree_surface_identity(self):
        action = Record()
        action.res_model = 'payment.request'
        action.view_id = Record()
        action.view_id.arch_db = Record.native_arch
        class Env(dict):
            user = object()
        env = Env({'ir.actions.act_window': action, 'app.view.config': Record(),
                   'payment.request': Record()})
        data = {
            'model': 'payment.request',
            'view_type': 'tree',
            'action_id': 775,
            'view_id': 999,
            'fields': {},
            'views': {'tree': {
                'view_id': 777,
                'meta': {'projection_identity': {
                    'action_id': 775,
                    'model': 'payment.request',
                    'source_view_id': 777,
                }},
            }},
        }
        result = finalize(env, data, {'view_type': 'tree'})
        self.assertEqual(result['views']['tree']['columns'], ['name', 'request_amount_display', 'note'])

        data['views']['tree']['meta']['projection_identity']['source_view_id'] = 778
        with self.assertRaises(FormConfigurationError) as caught:
            finalize(env, data, {'view_type': 'tree'})
        self.assertEqual(caught.exception.code, 'CONTRACT_SOURCE_VIEW_MISMATCH')

    def test_explicit_visibility_is_still_applied(self):
        result = self.run_hook(['name', 'note'], [{'name': 'name', 'sequence': 1}, {'name': 'note', 'sequence': 2, 'visible': True}])
        self.assertEqual(result['views']['tree']['columns_schema'][1]['optional'], 'show')

    def test_non_native_extension_metadata_is_preserved(self):
        row = {'name': 'extra', 'type': 'selection', 'sort_field': 'amount', 'value_field': 'amount',
               'readonly': True, 'required': True, 'selection': [['one', 'One']], 'optional': 'hide'}
        result = self.run_hook(['name', 'extra'], prior_schema=[row])
        self.assertEqual(result['views']['tree']['columns_schema'][1], row)

    def test_explicit_editability_overrides_do_not_erase_other_metadata(self):
        row = {'name': 'extra', 'type': 'char', 'readonly': True, 'required': False, 'sort_field': 'code'}
        result = self.run_hook(['extra'], [{'name': 'extra', 'readonly': False, 'required': True}], [row])
        self.assertEqual(result['views']['tree']['columns_schema'], [{**row, 'readonly': False, 'required': True}])


if __name__ == '__main__': unittest.main()
