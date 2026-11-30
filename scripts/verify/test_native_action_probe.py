import ast
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.verify.native_action_probe import action_rules, execute_action, payment_entry

ROOT = Path(__file__).resolve().parents[2]


class NativeActionProbeTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.rule = {'button': {'name': 'action_apply', 'type': 'object'},
                     'actionId': 'apply', 'backendIdentity': 'object:action_apply',
                     'sourceWidgetId': 'page.header', 'allowed': True, 'enabled': True, 'disabled': False}

    def request(self, intent, params, **kwargs):
        self.calls.append((intent, params, kwargs))
        return (200, {'ok': True, 'data': {'actionContract': {'actionRuleList': [self.rule]}}})

    def test_execution_consumes_fresh_declared_identity(self):
        entry = {'action_id': 2, 'menu_id': 3}
        execute_action(self.request, 'x.document', 7, 'action_apply', entry, {'reason': 'checked'})
        self.assertEqual([c[0] for c in self.calls], ['ui.contract.v2', 'execute_button'])
        self.assertEqual(self.calls[0][1]['record_id'], 7)
        self.assertEqual(self.calls[1][1]['button']['backend_identity'], self.rule['backendIdentity'])
        self.assertEqual(self.calls[1][1]['action_params'], {'reason': 'checked'})
        self.assertEqual(self.calls[1][2]['meta'], entry)

    def test_denial_stops_before_execution(self):
        self.rule['allowed'] = False
        with self.assertRaises(RuntimeError):
            execute_action(self.request, 'x.document', 7, 'action_apply', {'action_id': 2, 'menu_id': 3})
        self.assertEqual(len(self.calls), 1)

    def test_entry_identity_cannot_be_guessed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                payment_entry()
        with patch.dict(os.environ, {'PAYMENT_REQUEST_ACTION_ID': '2', 'PAYMENT_REQUEST_MENU_ID': '3'}):
            self.assertEqual(payment_entry(), {'action_id': 2, 'menu_id': 3})

    def test_failed_contract_has_no_action_authority(self):
        self.assertEqual(action_rules(lambda *args: (403, {'ok': False}), 'x.document', 7, {}), [])

    def test_updated_python_probes_parse(self):
        for name in ('seed_delivery_minimum', 'delivery_business_success_ready', 'delivery_simulation_ready',
                     'frontend_financial_workspace_action_smoke', 'intent_write_smoke', 'intent_write_runtime_smoke'):
            path = ROOT / 'scripts/verify' / (name + '.py')
            ast.parse(path.read_text(), filename=str(path))

    def test_deleted_handlers_have_no_runtime_importers(self):
        removed = ('handlers.payment_request_approval', 'handlers.payment_request_execute',
                   'handlers.payment_request_available_actions', 'handlers.payment_request_settlement_introduce',
                   'handlers.boq_line_patch')
        for root in (ROOT / 'addons/smart_construction_core', ROOT / 'addons/smart_core'):
            for path in root.rglob('*.py'):
                if 'tests' in path.parts:
                    continue
                source = path.read_text()
                for name in removed:
                    self.assertNotIn(name, source, str(path))
