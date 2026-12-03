"""Independent metadata and occurrence counterexamples for embedded projection."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'addons/smart_core'))
from core.native_subview_descriptors import owner_field_nodes, project_embedded_descriptors
from core.form_configuration_compiler import FormConfigurationError


class EmbeddedDescriptorTest(unittest.TestCase):
    def fixture(self):
        native = {
            'parent': {'line_ids': {'type': 'one2many', 'relation': 'child'},
                       'other_ids': {'type': 'one2many', 'relation': 'child'},
                       'create_uid': {'type': 'many2one', 'relation': 'parent.actor'}},
            'child': {'create_uid': {'type': 'many2one', 'relation': 'res.users', 'readonly': True}},
        }
        subview = {'tree': {'columns': ['create_uid']}, 'fields': {
            'create_uid': {'type': 'char', 'relation': 'parent.actor'},
            'private_field': {'type': 'char'},
        }}
        data = {'fields': native['parent'], 'views': {'form': {'layout': [
            {'type': 'field', 'name': 'line_ids', 'fieldInfo': {'relation': 'child',
                'context': {'case': 'first'}, 'subview': deepcopy(subview)}},
            {'kind': 'field', 'name': 'other_ids', 'field_info': {'relation': 'child',
                'context': {'case': 'second'}, 'subview': deepcopy(subview)}},
        ]}}}
        return native, data

    def test_actor_metadata_owner_and_occurrence_context_are_preserved(self):
        native, data = self.fixture()
        calls = []
        def project(child, model):
            calls.append((model, child['context']['case']))
            self.assertEqual(set(child['fields']), {'create_uid'})
            descriptor = child['fields']['create_uid']
            self.assertEqual(descriptor['relation'], 'res.users')
            descriptor['relation_entry'] = {'model': descriptor['relation'],
                'can_read': child['context']['case'] == 'first', 'can_create': False}
        project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__, project_child=project)
        nodes = data['views']['form']['layout']
        first = nodes[0]['fieldInfo']['subview']['fields']['create_uid']
        second = nodes[1]['field_info']['subview']['fields']['create_uid']
        self.assertEqual(calls, [('child', 'first'), ('child', 'second')])
        self.assertEqual(first['type'], 'many2one')
        self.assertTrue(first['readonly'])
        self.assertTrue(first['relationEntry']['can_read'])
        self.assertFalse(second['relationEntry']['can_read'])

    def test_repeated_columns_keep_independent_native_restrictions(self):
        native, data = self.fixture()
        native['child']['create_uid']['readonly'] = False
        native['child']['create_uid']['domain'] = []
        tree = data['views']['form']['layout'][0]['fieldInfo']['subview']['tree']
        tree['column_occurrences'] = [
            {'name': 'create_uid', 'widget_options': {'no_create': True}, 'context': {'case': 'blocked'}, 'attributes': {'domain': "[('active', '=', True)]"}},
            {'name': 'create_uid', 'widget_options': {}, 'context': {'case': 'allowed'}, 'attributes': {'domain': "[('active', '=', False)]"}},
        ]
        def project(child, model):
            for descriptor in child['fields'].values():
                descriptor['relation_entry'] = {
                    'can_create': not descriptor.get('widget_options', {}).get('no_create'),
                    'context_case': child['context']['case'],
                }
        project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__, project_child=project)
        rows = tree['column_occurrences']
        self.assertEqual(rows[0]['fieldDescriptor']['domain'], "[('active', '=', True)]")
        self.assertEqual(rows[1]['fieldDescriptor']['domain'], "[('active', '=', False)]")
        self.assertFalse(rows[0]['fieldDescriptor']['relationEntry']['can_create'])
        self.assertTrue(rows[1]['fieldDescriptor']['relationEntry']['can_create'])
        self.assertEqual(rows[0]['fieldDescriptor']['relationEntry']['context_case'], 'blocked')
        self.assertEqual(rows[1]['fieldDescriptor']['relationEntry']['context_case'], 'allowed')

    def test_rebuilt_descriptors_keep_declared_temporal_authority(self):
        native, data = self.fixture()
        native['child']['date_request'] = {'type': 'date'}
        tree = data['views']['form']['layout'][0]['fieldInfo']['subview']['tree']
        tree['columns'] = ['date_request']
        tree['column_occurrences'] = [{'name': 'date_request'}]
        def project(child, _model):
            for descriptor in child['fields'].values():
                if descriptor.get('relation'):
                    descriptor['relation_entry'] = {'model': descriptor['relation']}

        project_embedded_descriptors(
            data,
            model='parent',
            fields_get=native.__getitem__,
            project_child=project,
        )
        expected = {'kind': 'date', 'timezoneAuthority': 'not_applicable'}
        subview = data['views']['form']['layout'][0]['fieldInfo']['subview']
        self.assertEqual(subview['fields']['date_request']['temporal'], expected)
        self.assertEqual(
            tree['column_occurrences'][0]['fieldDescriptor']['temporal'],
            expected,
        )

    def test_unresolved_context_is_explicit_gap(self):
        native, data = self.fixture()
        data['views']['form']['layout'][0]['fieldInfo']['context'] = "{'x': parent.missing}"
        with self.assertRaises(FormConfigurationError) as caught:
            project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__, project_child=lambda *_: None)
        self.assertEqual(caught.exception.code, 'NATIVE_SUBVIEW_CONTEXT_GAP')

    def test_nested_deferred_parent_context_is_explicit_gap(self):
        native, data = self.fixture()
        data['deferred_parent_context'] = True
        with self.assertRaises(FormConfigurationError) as caught:
            project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__, project_child=lambda *_: None)
        self.assertEqual(caught.exception.code, 'NATIVE_SUBVIEW_CONTEXT_DEPTH_GAP')

    def test_actor_denied_field_cannot_be_restored_from_old_metadata(self):
        native, data = self.fixture()
        native['child'] = {}
        with self.assertRaises(FormConfigurationError) as caught:
            project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__,
                project_child=lambda *_: self.fail('denied field reached projection'))
        self.assertEqual(caught.exception.code, 'NATIVE_SUBVIEW_FIELD_GAP')

    def test_missing_relation_projection_is_a_gap(self):
        native, data = self.fixture()
        with self.assertRaises(FormConfigurationError) as caught:
            project_embedded_descriptors(data, model='parent', fields_get=native.__getitem__, project_child=lambda *_: None)
        self.assertEqual(caught.exception.code, 'NATIVE_SUBVIEW_RELATION_GAP')

    def test_owner_field_walk_does_not_cross_into_child_views(self):
        nested = {'kind': 'field', 'name': 'same_name', 'field_info': {'subview': {
            'form': {'layout': [{'type': 'field', 'name': 'same_name'}]}}}}
        self.assertEqual(list(owner_field_nodes({'pages': [{'items': [nested]}]})), [nested])


if __name__ == '__main__':
    unittest.main()
