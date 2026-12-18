"""Reconcile installed configuration and contracts without mechanism regression."""
import ast
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch
from lxml import etree

from odoo.tests import tagged
from .configuration_fact_reconciliation import (
    ConfigurationFactReconciliationMixin,
    select_configuration_consumer_rows,
)
from .test_product_capability_contract_matrix import ProductCapabilityContractFacts


@tagged('post_install', '-at_install', 'configuration_fact_validity')
class TestConfigurationFactValidity(
    ConfigurationFactReconciliationMixin,
    ProductCapabilityContractFacts,
):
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
        with patch.object(self, "_contract_for", return_value={}):
            with self.assertRaises(AssertionError):
                self._audit_all_product_action_controls_align_with_native_contract_facts()
        checked = self._assert_configuration_consumers(
            self.fact_scope,
            [(
                "addons/smart_construction_core/security/ir.model.access.csv",
                "access_sc_product_system_parameter_change_config_admin",
                "ir.model.access",
            )],
        )
        self.assertGreater(checked, 0)
        with self.assertRaisesRegex(
            AssertionError,
            (
                "access_sc_business_role_capability_config_admin.*"
                "sc\\.business\\.role\\.capability"
            ),
        ):
            self._assert_configuration_consumers(
                self.fact_scope,
                [
                    (
                        "addons/smart_construction_core/security/"
                        "ir.model.access.csv",
                        "access_project_project_sc_read",
                        "ir.model.access",
                    ),
                    (
                        "addons/smart_construction_core/security/"
                        "ir.model.access.csv",
                        "access_sc_business_role_capability_"
                        "config_admin",
                        "ir.model.access",
                    ),
                ],
            )
        _, deduplicated = select_configuration_consumer_rows(
            [{
                "menu_xmlid": "smart_construction_core.menu_project",
                "action_xmlid": "smart_construction_core.action_project",
                "model": "project.project",
            }],
            requirements=[
                {"models": ["project.project"]},
                {
                    "actions": [
                        "smart_construction_core.action_project"
                    ]
                },
            ],
        )
        self.assertEqual(len(deduplicated), 1)
        with self.assertRaisesRegex(
            ValueError,
            "access_sc_product_system_parameter_change_config_admin",
        ):
            select_configuration_consumer_rows(
                [
                    {
                        "menu_xmlid": "smart_construction_core.menu_project",
                        "action_xmlid": "smart_construction_core.action_project",
                        "model": "project.project",
                    },
                    {
                        "menu_xmlid": "smart_construction_core.menu_unmapped",
                        "action_xmlid": "smart_construction_core.action_unmapped",
                        "model": "product.model",
                    },
                ],
                requirements=[
                    {
                        "source": {
                            "path": "addons/project/project_views.xml",
                            "xmlid": "project.action_project",
                            "record_model": "ir.actions.act_window",
                            "target_model": "project.project",
                        },
                        "models": ["project.project"],
                    },
                    {
                        "source": {
                            "path": (
                                "addons/smart_construction_core/security/"
                                "ir.model.access.csv"
                            ),
                            "xmlid": (
                                "smart_construction_core."
                                "access_sc_product_system_parameter_change_"
                                "config_admin"
                            ),
                            "record_model": "ir.model.access",
                            "target_model": "missing.model",
                        },
                        "models": ["missing.model"],
                    },
                ],
            )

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
        policy_tree = etree.parse(
            str(
                Path(__file__).resolve().parents[1]
                / "data/product_policy_menu_sync.xml"
            )
        )
        policy_source = next(
            ast.literal_eval(node.find("value").get("eval"))
            for node in policy_tree.xpath("//function")
            if node.get("name")
            == "sync_construction_menu_product_policies"
        )
        policy = self.env["sc.product.policy"].sudo().with_context(
            active_test=False
        ).search(
            [("product_key", "=", "construction.standard")],
            limit=1,
        )
        self.assertTrue(policy)
        policy.allowed_role_codes = ["installed-fact-drift"]
        with self.assertRaises(AssertionError):
            self._assert_construction_policy_source(policy_source)
        # TransactionCase rolls back the isolated test mutations.

    def test_installed_native_configuration_facts(self):
        if self.fact_scope:
            self.assert_scoped_configuration_facts(self.fact_scope)
            return

        module = 'smart_construction_core'
        root = Path(__file__).resolve().parents[1]
        manifest = ast.literal_eval((root / '__manifest__.py').read_text())
        checked = set()
        native = {'ir.ui.view', 'ir.ui.menu', 'ir.actions.act_window', 'ir.actions.act_window.view',
                  'ui.business.config.contract', 'ir.model.access', 'ir.rule'}
        paths = manifest.get('data', [])
        for relative in paths:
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
