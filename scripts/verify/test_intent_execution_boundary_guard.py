from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from scripts.verify import intent_execution_boundary_guard as guard


class IntentExecutionBoundaryGuardTest(unittest.TestCase):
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
        baseline = root / guard.MODEL_BOUND_MIGRATION_PATH
        baseline.parent.mkdir(parents=True)
        baseline.write_text('{"schema_version": 1, "intents": {}}\n', encoding="utf-8")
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

    def test_new_api_data_operation_is_rejected(self):
        root = self._root(
            """
            class ApiDataPromoteHandler:
                INTENT_TYPE = "api.data.promote"
            """
        )
        errors = guard.inspect(root)["errors"]
        self.assertTrue(any("unregistered api.data operation intent" in error for error in errors))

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
            class PaymentRequestApproveHandler:
                INTENT_TYPE = "payment.request.approve"
            """
        )
        errors = guard.inspect(root)["errors"]
        self.assertTrue(any("new model-bound public intent is forbidden" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
