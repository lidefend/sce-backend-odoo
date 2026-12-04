"""Validate native configuration facts without rerunning contract conversion."""
import ast
from pathlib import Path
from lxml import etree

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'configuration_fact_validity')
class TestConfigurationFactValidity(TransactionCase):
    def test_installed_native_configuration_facts(self):
        module = 'smart_construction_core'
        root = Path(__file__).resolve().parents[1]
        manifest = ast.literal_eval((root / '__manifest__.py').read_text())
        checked = set()
        native = {'ir.ui.view', 'ir.ui.menu', 'ir.actions.act_window', 'ir.actions.act_window.view'}
        for relative in manifest.get('data', []):
            if not relative.startswith(('views/', 'data/')) or not relative.endswith('.xml'):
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
                    if model == 'ir.ui.view':
                        record._check_xml()
                    elif model == 'ir.actions.act_window':
                        self.assertIn(record.res_model, self.env)
                        self.assertTrue(record.view_mode)
                    elif model == 'ir.actions.act_window.view':
                        self.assertTrue(record.act_window_id)
                    checked.add(xmlid)
        self.assertGreater(len(checked), 0, 'no installed native configuration facts checked')
