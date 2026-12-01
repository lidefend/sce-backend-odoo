from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from scripts.verify import controller_execution_transport_guard as guard


class ControllerExecutionTransportGuardTest(unittest.TestCase):
    def _root(self, source: str) -> Path:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        path = root / "addons/smart_core/controllers/example.py"
        path.parent.mkdir(parents=True)
        path.write_text(dedent(source), encoding="utf-8")
        (root / "addons/smart_construction_core/controllers").mkdir(parents=True)
        return root

    def test_declared_intent_transport_passes(self):
        root = self._root("""
            class Controller:
                EXECUTION_TRANSPORT = "business_intent"
                @http.route("/api/v1/intent", auth="public")
                def handle(self):
                    pass
        """)
        self.assertTrue(guard.inspect(root)["ok"])

    def test_missing_transport_declaration_fails(self):
        root = self._root("""
            class Controller:
                @http.route("/api/v1/intent", auth="public")
                def handle(self):
                    pass
        """)
        self.assertTrue(any("missing EXECUTION_TRANSPORT" in error
                            for error in guard.inspect(root)["errors"]))

    def test_unknown_transport_fails(self):
        root = self._root("""
            class Controller:
                EXECUTION_TRANSPORT = "anything"
                @http.route("/api/v1/intent", auth="public")
                def handle(self):
                    pass
        """)
        self.assertTrue(any("unsupported transport" in error
                            for error in guard.inspect(root)["errors"]))

    def test_method_transport_can_override_mixed_controller(self):
        root = self._root("""
            class Controller:
                EXECUTION_TRANSPORT = "business_compatibility"
                @http.route("/api/login", auth="public")
                def login(self):
                    EXECUTION_TRANSPORT = "authentication"
                @http.route("/api/example", auth="user")
                def example(self):
                    pass
        """)
        payload = guard.inspect(root)
        self.assertFalse(payload["ok"])
        self.assertTrue(any("new direct business transport routes" in error
                            for error in payload["errors"]))

    def test_new_direct_business_route_is_rejected(self):
        root = self._root("""
            class Controller:
                EXECUTION_TRANSPORT = "business_compatibility"
                @http.route("/api/example", auth="user")
                def example(self):
                    pass
        """)
        self.assertTrue(any("new direct business transport routes" in error
                            for error in guard.inspect(root)["errors"]))

    def test_wrong_platform_transport_fails(self):
        root = self._root("""
            class Controller:
                EXECUTION_TRANSPORT = "business_compatibility"
                @http.route("/api/ops/job/status", auth="public")
                def job_status(self):
                    pass
        """)
        self.assertTrue(any("platform operation route has wrong transport" in error
                            for error in guard.inspect(root)["errors"]))


if __name__ == "__main__":
    unittest.main()
