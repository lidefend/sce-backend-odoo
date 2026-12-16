import base64
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import zlib


MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "addons/smart_core/controllers/payment_chain_diagnostic.py"
)
spec = importlib.util.spec_from_file_location("payment_chain_diagnostic", MODULE_PATH)
diagnostic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diagnostic)


class PaymentChainDiagnosticTest(unittest.TestCase):
    def test_acceptance_selector_only_targets_payment_create(self):
        create = {"scene_key": diagnostic.SCENE, "render_profile": "create"}
        self.assertTrue(diagnostic.is_payment_chain_request("ui.contract.v2", create))
        self.assertFalse(diagnostic.is_payment_chain_request("ui.contract.v2", {**create, "record_id": 12}))
        self.assertFalse(diagnostic.is_payment_chain_request("ui.contract.v2", {**create, "render_profile": "edit"}))
        self.assertTrue(diagnostic.is_payment_chain_request("api.data", {"model": "payment.request", "op": "default_get"}))
        self.assertFalse(diagnostic.is_payment_chain_request("api.onchange", {"model": "payment.request", "res_id": 12}))

    def test_nested_calls_have_exclusive_query_counts_and_only_field_names(self):
        namespace = {"cursor": SimpleNamespace(sql_log_count=0)}
        exec(compile(
            "def default_get(self, fields_list):\n"
            "    cursor.sql_log_count += 1\n"
            "    return {'amount': 647.8}\n",
            "/opt/odoo/models.py", "exec",
        ), namespace)
        exec(compile(
            "def default_get(self, fields_list):\n"
            "    cursor.sql_log_count += 1\n"
            "    return parent_defaults(self, fields_list + ['state'])\n",
            "/mnt/extra-addons/smart_construction_core/models/core/payment_request.py", "exec",
        ), {**namespace, "parent_defaults": namespace["default_get"]}, namespace)
        exec(compile(
            "def _inject_create_defaults(self):\n"
            "    cursor.sql_log_count += 1\n"
            "    return default_get(self, ['amount', 'partner_id'])\n",
            "/app/smart_core/app_config_engine/services/assemblers/page_assembler.py", "exec",
        ), namespace)
        trace = diagnostic.PaymentChainTrace(namespace["cursor"])
        with trace.observe():
            namespace["_inject_create_defaults"](SimpleNamespace(_name="payment.request"))
        result = json.loads(zlib.decompress(base64.urlsafe_b64decode(trace.encode([], [], []))))
        parent = result["stages"]["page_assembler._inject_create_defaults"]
        self.assertEqual(result["sql"], 3)
        self.assertEqual(parent["calls"], 1)
        self.assertEqual(parent["sql"], 3)
        self.assertEqual(parent["sql_self"], 1)
        self.assertEqual(result["stages"]["odoo.default_get"]["calls"], 1)
        self.assertEqual(result["stages"]["odoo.default_get"]["sql_self"], 2)
        self.assertLessEqual(parent["self_ms"], parent["total_ms"])
        self.assertEqual(result["default_get"], [{
            "parent": "page_assembler._inject_create_defaults",
            "model": "payment.request", "fields": ["amount", "partner_id"],
        }])
        self.assertNotIn("647.8", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
