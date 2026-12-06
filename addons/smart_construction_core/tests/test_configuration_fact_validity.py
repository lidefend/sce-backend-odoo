"""Reconcile installed configuration and contracts without mechanism regression."""
import ast
import hashlib
import json
import os
import re
from pathlib import Path
from lxml import etree

from odoo.tests import tagged
from odoo.tools.safe_eval import safe_eval
from .test_product_capability_contract_matrix import ProductCapabilityContractFacts


@tagged('post_install', '-at_install', 'configuration_fact_validity')
class TestConfigurationFactValidity(ProductCapabilityContractFacts):
    """The fast lane consumes exact source scope, then reads the same database.

    Explicit module baselines retain the original all-declaration existence audit.
    A scoped lane also reconciles changed source values and generated contracts.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        raw = os.environ.get('SC_CONFIGURATION_FACT_SCOPE', '')
        cls.fact_scope = json.loads(raw) if raw else None
        cls.configuration_models = set()
        cls.configuration_actions = set()
        cls.configuration_menus = set()
        if cls.fact_scope:
            scope = cls.fact_scope
            if scope.get('unresolved_fact_scope'):
                raise AssertionError('configuration result mapping required: ' + scope['unresolved_fact_scope'])
            if scope.get('module') != 'smart_construction_core' or not scope.get('paths'):
                raise AssertionError('invalid configuration fact scope')
            root = Path(__file__).resolve().parents[1]
            prefix = 'addons/smart_construction_core/'
            manifest = ast.literal_eval((root / '__manifest__.py').read_text())
            for path in scope['paths']:
                relative = path.removeprefix(prefix)
                if not path.startswith(prefix) or relative not in manifest['data'] or '..' in Path(relative).parts:
                    raise AssertionError('configuration path is not installed: ' + path)
                file = root / relative
                if hashlib.sha256(file.read_bytes()).hexdigest() != scope['source_sha256'][path]:
                    raise AssertionError('configuration source changed after planning: ' + path)
                for identity, model in scope['record_identities'][path]:
                    xmlid = identity if '.' in identity else 'smart_construction_core.' + identity
                    record = cls.env.ref(xmlid)
                    if record._name != model:
                        raise AssertionError('installed model differs: ' + xmlid)
                    if model in ('ir.ui.view', 'ui.business.config.contract'):
                        cls.configuration_models.add(record.model)
                    elif model in ('ir.model.access', 'ir.rule'):
                        cls.configuration_models.add(record.model_id.model)
                    elif model == 'ir.actions.act_window':
                        cls.configuration_actions.add(xmlid)
                    elif model == 'ir.actions.act_window.view':
                        cls.configuration_actions.update(record.act_window_id.get_external_id().values())
                    elif model == 'ir.ui.menu':
                        cls.configuration_menus.add(xmlid)

    @classmethod
    def _matrix_rows(cls):
        all_rows, _ = super()._matrix_rows()
        if not cls.fact_scope:
            return all_rows, all_rows
        rows = [row for row in all_rows or [] if
                row['model'] in cls.configuration_models or
                row['action_xmlid'] in cls.configuration_actions or
                row['menu_xmlid'] in cls.configuration_menus]
        if not rows:
            raise AssertionError('configuration projection has no declared consumer; coverage is unresolved')
        # The parent audit checks exact set equality against this scoped declaration.
        return rows, rows

    def test_scoped_configuration_contract_projection(self):
        if not self.fact_scope:
            # Full matrix has its own explicit audit class; no duplicate work.
            self.skipTest('projection is owned by the separate full audit outside the scoped lane')
        self._audit_all_product_handling_capabilities_align_with_contract_facts()
        self._audit_all_product_action_controls_align_with_native_contract_facts()

    def _assert_source_values(self, relative, identity, record):
        if not self.fact_scope:
            return
        path = 'addons/smart_construction_core/' + relative
        changes = self.fact_scope['changed_values'][path][identity]
        for name, source in changes.items():
            if record._name == 'ir.ui.menu':
                field_name = {'parent': 'parent_id'}.get(name, name)
                expected = source
                if name in ('parent', 'action'):
                    xmlid = source if '.' in source else 'smart_construction_core.' + source
                    expected = self.env.ref(xmlid)
                elif name == 'groups':
                    for token in source.split(','):
                        excluded = token.startswith('-')
                        xmlid = token.lstrip('-')
                        self.assertEqual(self.env.ref(xmlid) in record.groups_id, not excluded)
                    continue
                elif name == 'sequence':
                    expected = int(source)
                elif name == 'active':
                    expected = source.lower() not in ('false', '0')
            else:
                field = etree.fromstring(source.encode())
                field_name = name
                if field.get('ref'):
                    xmlid = field.get('ref')
                    expected = self.env.ref(xmlid if '.' in xmlid else 'smart_construction_core.' + xmlid)
                elif field.get('type') == 'xml':
                    expected = ''.join(etree.tostring(child, encoding='unicode') for child in field)
                    expected = re.sub(
                        r'%\(([^)]+)\)d',
                        lambda match: str(
                            self.env.ref(
                                match.group(1)
                                if '.' in match.group(1)
                                else 'smart_construction_core.' + match.group(1)
                            ).id
                        ),
                        expected,
                    )
                    # arch is a computed facade over arch_db; compare parsed XML,
                    # ignoring indentation only, not attributes or child order.
                    parser = etree.XMLParser(remove_blank_text=True)
                    actual = record.with_context(lang=None)[name]
                    self.assertEqual(etree.tostring(etree.fromstring(actual.encode(), parser)),
                                     etree.tostring(etree.fromstring(expected.encode(), parser)),
                                     (identity, name, 'installed XML differs from source'))
                    continue
                elif field.get('eval') is not None:
                    expected = safe_eval(field.get('eval'), {'ref': lambda x: self.env.ref(x if '.' in x else 'smart_construction_core.' + x).id})
                    if isinstance(expected, (list, tuple)) and record._fields[name].type in ('many2many', 'one2many'):
                        for command in expected:
                            if command[0] == 6:
                                self.assertEqual(set(record[name].ids), set(command[2]))
                            elif command[0] in (3, 4):
                                self.assertEqual(command[1] in record[name].ids, command[0] == 4)
                            else:
                                self.fail('unsupported relational result obligation: %r' % (command,))
                        continue
                    if isinstance(expected, (list, tuple, dict)) and record._fields[name].type != 'json':
                        self.fail('structured value requires explicit result comparison')
                else:
                    expected = field.text or False
                    descriptor = record._fields[name]
                    if descriptor.type == 'integer':
                        expected = int(expected)
                    elif descriptor.type == 'boolean':
                        expected = str(expected).lower() not in ('false', '0', '')
            actual = record.with_context(lang=None)[field_name]
            if record._fields[field_name].type == 'many2one' and expected is False:
                actual = bool(actual)
            self.assertEqual(actual, expected,
                             (identity, field_name, 'installed value differs from changed declaration'))

    def test_changed_value_comparison_rejects_installed_drift(self):
        action = self.env.ref('smart_construction_core.action_sc_receipt_income')
        relative = 'views/core/receipt_income_views.xml'
        identity = 'action_sc_receipt_income'
        field = etree.Element('field', name='name')
        field.text = action.with_context(lang=None).name
        original_scope = self.fact_scope
        self.fact_scope = {'changed_values': {'addons/smart_construction_core/' + relative: {
            identity: {'name': etree.tostring(field, encoding='unicode')}}}}
        try:
            self._assert_source_values(relative, identity, action)
            action.with_context(lang=None).name = 'Deliberate installed-fact mismatch'
            with self.assertRaises(AssertionError):
                self._assert_source_values(relative, identity, action)
        finally:
            self.fact_scope = original_scope
        # CSV uses the same normalized field obligations, including local refs
        # and empty optional groups. Exercise their actual ORM values as well.
        acl = self.env.ref('smart_construction_core.access_sc_receipt_income_read')
        relative = 'security/ir.model.access.csv'
        identity = 'access_sc_receipt_income_read'
        acl.group_id = False
        self.fact_scope = {'changed_values': {'addons/smart_construction_core/' + relative: {
            identity: {'group_id': '<field name="group_id" eval="False"/>',
                       'model_id': '<field name="model_id" ref="model_sc_receipt_income"/>',
                       'perm_write': '<field name="perm_write" eval="False"/>'}}}}
        try:
            self._assert_source_values(relative, identity, acl)
            acl.perm_write = True
            with self.assertRaises(AssertionError):
                self._assert_source_values(relative, identity, acl)
        finally:
            self.fact_scope = original_scope
        # TransactionCase rolls back the isolated test mutations.

    def test_installed_native_configuration_facts(self):
        module = 'smart_construction_core'
        root = Path(__file__).resolve().parents[1]
        manifest = ast.literal_eval((root / '__manifest__.py').read_text())
        checked = set()
        native = {'ir.ui.view', 'ir.ui.menu', 'ir.actions.act_window', 'ir.actions.act_window.view',
                  'ui.business.config.contract', 'ir.model.access', 'ir.rule'}
        paths = ([p.split('addons/smart_construction_core/', 1)[1] for p in self.fact_scope['paths']]
                 if self.fact_scope else manifest.get('data', []))
        for relative in paths:
            if self.fact_scope and relative.endswith('.csv'):
                path = 'addons/smart_construction_core/' + relative
                for identity, model in self.fact_scope['record_identities'][path]:
                    xmlid = identity if '.' in identity else f'{module}.{identity}'
                    record = self.env.ref(xmlid)
                    self.assertEqual(record._name, model)
                    self._assert_source_values(relative, identity, record)
                    checked.add(xmlid)
                continue
            if not relative.startswith(('views/', 'data/', 'security/')) or not relative.endswith('.xml'):
                continue
            tree = etree.parse(str(root / relative))
            for declaration in tree.xpath('//record[@id] | //menuitem[@id]'):
                model = 'ir.ui.menu' if declaration.tag == 'menuitem' else declaration.get('model')
                if model not in native:
                    continue
                identity = declaration.get('id')
                xmlid = identity if '.' in identity else f'{module}.{identity}'
                with self.subTest(source=relative, xmlid=xmlid):
                    record = self.env.ref(xmlid, raise_if_not_found=False)
                    self.assertTrue(record and record.exists(), f'missing configured fact: {xmlid}')
                    self.assertEqual(model, record._name)
                    self._assert_source_values(relative, identity, record)
                    if model == 'ir.ui.view':
                        record._check_xml()
                    elif model == 'ir.actions.act_window':
                        self.assertIn(record.res_model, self.env)
                        self.assertTrue(record.view_mode)
                    elif model == 'ir.actions.act_window.view':
                        self.assertTrue(record.act_window_id)
                    checked.add(xmlid)
        self.assertGreater(len(checked), 0, 'no installed native configuration facts checked')
