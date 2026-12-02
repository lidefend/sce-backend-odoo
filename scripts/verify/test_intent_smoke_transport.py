"""Public smoke callers preserve canonical intent, actor headers and failure facts."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intent_smoke_utils import invoke_intent, require_ok


class IntentSmokeTransportTest(unittest.TestCase):
    def test_transport_preserves_explicit_false_and_actor_headers(self):
        params = {"dry_run": False, "company_ids": [7]}
        headers = {"Authorization": "Bearer synthetic-test-token"}
        with patch("python_http_smoke_utils.http_post_json", return_value=(200, {"ok": True})) as send:
            invoke_intent("http://localhost/api/v1/intent", "pack.batch_upgrade", params, headers=headers)
        send.assert_called_once_with("http://localhost/api/v1/intent",
            {"intent": "pack.batch_upgrade", "params": params}, headers=headers)

    def test_anonymous_probe_does_not_acquire_authentication(self):
        response = (403, {"ok": False, "error": {"code": "PERMISSION_DENIED"}})
        with patch("python_http_smoke_utils.http_post_json", return_value=response) as send:
            self.assertEqual(invoke_intent("http://localhost/api/v1/intent", "scene.catalog", headers={}), response)
        self.assertEqual(send.call_args.kwargs["headers"], {})

    def test_domain_failure_is_not_a_successful_http_smoke(self):
        for status, body in ((200, {"ok": False}), (403, {"ok": True})):
            with self.subTest(status=status), self.assertRaises(RuntimeError):
                require_ok(status, body, "configuration")
