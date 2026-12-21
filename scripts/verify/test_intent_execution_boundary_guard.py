from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from scripts.verify import intent_execution_boundary_guard as guard


class IntentExecutionBoundaryGuardTest(unittest.TestCase):
    def test_direct_handler_calls_cannot_reenter_through_constructor_or_alias(self):
        for expression in ("ChildHandler().handle()", "delegate.handle()", "self.handle()"):
            with self.subTest(expression=expression):
                tree = ast.parse("class H:\n def handle(self):\n  return " + expression)
                self.assertEqual(len(guard.nested_handler_call_errors(tree)), 1)

    def test_same_instance_implementation_inheritance_is_not_nested_dispatch(self):
        tree = ast.parse("class Base: pass\nclass Middle(Base): pass\nclass H(Middle):\n def handle(self):\n  super().handle()\n  Base.handle(self)\n  self.execute_intent('child', payload={})\n")
        self.assertEqual(guard.nested_handler_call_errors(tree), [])
        tree = ast.parse("class H:\n def handle(self):\n  ForeignHandler.handle(self)\n")
        self.assertEqual(len(guard.nested_handler_call_errors(tree)), 1)

    def _root(self, handler_source: str) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        proxy = root / guard.PROXY_PATH
        proxy.parent.mkdir(parents=True)
        proxy.write_text(
            "GENERIC_EXECUTION_INTENTS = frozenset({'api.data.create'})\n"
            "GENERIC_EXECUTION_SOURCE_KINDS = frozenset({'odoo_orm_write_proxy'})\n",
            encoding="utf-8",
        )
        model = root / "addons/example/models/payment_request.py"
        model.parent.mkdir(parents=True)
        model.write_text(
            'class PaymentRequest:\n    _name = "payment.request"\n',
            encoding="utf-8",
        )
        handler = root / "addons/smart_core/handlers/api_data_write.py"
        handler.parent.mkdir(parents=True)
        handler.write_text(dedent(handler_source), encoding="utf-8")
        return root

    def test_closed_generic_handler_using_proxy_passes(self):
        root = self._root(
            """
            from ..core.native_operation_proxy import NativeOperationProxy

            class ApiDataWriteHandler:
                INTENT_TYPE = "api.data.create"
                SOURCE_KIND = "odoo_orm_write_proxy"

                def _proxy(self):
                    return NativeOperationProxy(self.env)
            """
        )
        self.assertTrue(guard.inspect(root)["ok"])

    def test_handler_cannot_override_authorized_run_entry(self):
        root = self._root("""
            class Handler:
                INTENT_TYPE = "read.example"
                def run(self):
                    return self.handle()
        """)
        self.assertTrue(any("overrides the unified run" in error
                            for error in guard.inspect(root)["errors"]))

    def test_new_api_data_operation_is_rejected(self):
        root = self._root(
            """
            class ApiDataPromoteHandler:
                INTENT_TYPE = "api.data.promote"
            """
        )
        errors = guard.inspect(root)["errors"]
        self.assertTrue(any("unregistered api.data operation intent" in error for error in errors))

    def test_declared_readonly_analysis_operation_is_allowed(self):
        root = self._root("""
            class ApiDataWriteHandler:
                INTENT_TYPE = "api.data.create"
                SOURCE_KIND = "odoo_orm_write_proxy"
                def _proxy(self):
                    return NativeOperationProxy(self.env)

            class ApiDataAggregateHandler:
                INTENT_TYPE = "api.data.aggregate"
                EXECUTION_POLICIES = ("read",)
        """)
        (root / guard.PROXY_PATH).write_text(
            "GENERIC_EXECUTION_INTENTS = frozenset({'api.data.create'})\n"
            "GENERIC_EXECUTION_SOURCE_KINDS = frozenset({'odoo_orm_write_proxy'})\n",
            encoding="utf-8",
        )
        self.assertTrue(guard.inspect(root)["ok"])

    def test_generic_handler_without_proxy_is_rejected(self):
        root = self._root(
            """
            class ApiDataWriteHandler:
                INTENT_TYPE = "api.data.create"
                SOURCE_KIND = "odoo_orm_write_proxy"
            """
        )
        errors = guard.inspect(root)["errors"]
        self.assertTrue(any("NativeOperationProxy" in error for error in errors))

    def test_new_model_bound_public_intent_is_rejected(self):
        root = self._root(
            """
            class ApprovePayment:
                INTENT_TYPE = "payment.request.approve"
            """
        )
        errors = guard.inspect(root)["errors"]
        self.assertTrue(any("new model-bound public intent is forbidden" in error for error in errors))

    def test_retired_intent_cannot_return_as_alias(self):
        root = self._root('class Handler:\n    INTENT_TYPE = "api.data.create"\n    ALIASES = ["payment.request.approve"]\n    SOURCE_KIND = "odoo_orm_write_proxy"\n    def handle(self):\n        return NativeOperationProxy(self.env)\n')
        self.assertTrue(any("new model-bound public intent is forbidden" in error
                            for error in guard.inspect(root)["errors"]))

    def _data_root(self, create_call="NativeOperationProxy(self.env).create(model, vals)",
                   retry_call="NativeOperationProxy(self.env).create(model, retry_vals)",
                   write_call="NativeOperationProxy(self.env).write(records, vals)"):
        root = self._root(f'''
            class ApiDataHandler:
                INTENT_TYPE = "api.data"
                SOURCE_KIND = "odoo_orm_proxy"
                def _op_create(self):
                    {create_call}
                    {retry_call}
                def _op_write(self):
                    {write_call}
        ''')
        (root / guard.PROXY_PATH).write_text(
            "GENERIC_EXECUTION_INTENTS = frozenset({'api.data'})\n"
            "GENERIC_EXECUTION_SOURCE_KINDS = frozenset({'odoo_orm_proxy'})\n")
        return root

    def test_multipurpose_data_entry_using_proxy_passes(self):
        self.assertTrue(guard.inspect(self._data_root())["ok"])

    def test_data_entry_cannot_be_omitted_from_generic_set(self):
        root = self._data_root()
        (root / guard.PROXY_PATH).write_text(
            "GENERIC_EXECUTION_INTENTS = frozenset({'api.data.create'})\n"
            "GENERIC_EXECUTION_SOURCE_KINDS = frozenset({'odoo_orm_proxy'})\n")
        self.assertTrue(any("public mutation entry missing" in e for e in guard.inspect(root)["errors"]))

    def test_proxy_presence_does_not_hide_direct_initial_retry_or_write(self):
        for overrides in ({"create_call": "model.create(vals)"},
                          {"retry_call": "model.create(retry_vals)"},
                          {"write_call": "records.write(vals)"}):
            with self.subTest(overrides=overrides):
                errors = guard.inspect(self._data_root(**overrides))["errors"]
                self.assertTrue(any("bypasses NativeOperationProxy" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
