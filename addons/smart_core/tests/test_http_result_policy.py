# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path


def _load_policy():
    root = Path(__file__).resolve().parents[1]
    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    smart_core_mod.__path__ = [str(root)]
    core_mod.__path__ = [str(root / "core")]
    sys.modules.update(
        {
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.core": core_mod,
        }
    )
    policy_name = "odoo.addons.smart_core.core.intent_operation_policy"
    sys.modules.pop(policy_name, None)
    policy_spec = importlib.util.spec_from_file_location(policy_name, root / "core" / "intent_operation_policy.py")
    policy_module = importlib.util.module_from_spec(policy_spec)
    sys.modules[policy_name] = policy_module
    policy_spec.loader.exec_module(policy_module)

    module_name = "odoo.addons.smart_core.core.http_result_policy"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "core" / "http_result_policy.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestHttpResultPolicy(unittest.TestCase):
    def setUp(self):
        self.policy = _load_policy()

    def test_missing_parameters_and_producer_declared_not_found_keep_client_status(self):
        self.assertEqual(self.policy.result_http_status({
            "ok": False, "error": {"code": "MISSING_PARAMS", "message": "project_id is required"},
        }), 400)
        self.assertEqual(self.policy.result_http_status({
            "ok": False, "code": 404, "error": {"code": "BATCH_NOT_FOUND", "message": "No batch"},
        }), 404)

    def test_valid_int_or_string_status_is_preserved(self):
        self.assertEqual(self.policy.result_http_status({"code": 201}), 201)
        self.assertEqual(self.policy.result_http_status({"code": "404"}), 404)

    def test_invalid_success_status_falls_back_to_default(self):
        self.assertEqual(self.policy.result_http_status({"ok": True, "code": "bad"}), 200)
        self.assertEqual(self.policy.result_http_status({"ok": True, "code": 999}), 200)

    def test_invalid_error_status_becomes_internal_error(self):
        self.assertEqual(self.policy.result_http_status({"ok": False, "code": "bad"}), 500)
        self.assertEqual(self.policy.result_http_status({"ok": False, "code": 0}), 500)

    def test_error_status_can_come_from_nested_error_code(self):
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"code": 404, "message": "missing"}}),
            404,
        )
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"code": "PERMISSION_DENIED", "message": "denied"}}),
            403,
        )

    def test_known_symbolic_error_codes_map_to_http_status(self):
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"code": "AUTH_REQUIRED", "message": "auth"}}),
            401,
        )
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"code": "LIMIT_EXCEEDED", "message": "limit"}}),
            429,
        )
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"code": "unknown_symbol", "message": "unknown"}}),
            500,
        )

    def test_top_level_symbolic_error_code_maps_to_http_status(self):
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "code": "PERMISSION_DENIED", "error": {"message": "denied"}}),
            403,
        )

    def test_error_without_numeric_status_defaults_to_internal_error(self):
        self.assertEqual(
            self.policy.result_http_status({"ok": False, "error": {"message": "bad"}}),
            500,
        )

    def test_success_flag_normalizes_common_false_values(self):
        self.assertFalse(self.policy.result_is_success({"ok": "false"}))
        self.assertFalse(self.policy.result_is_success({"ok": "0"}))
        self.assertFalse(self.policy.result_is_success({"ok": 0}))
        self.assertTrue(self.policy.result_is_success({"ok": "true"}))
        self.assertTrue(self.policy.result_is_success({}))

    def test_invalid_string_false_status_becomes_internal_error(self):
        self.assertEqual(self.policy.result_http_status({"ok": "false", "code": "bad"}), 500)

    def test_normalize_result_ok_rewrites_string_flags_to_booleans(self):
        payload = {"ok": "false"}
        self.policy.normalize_result_ok(payload)
        self.assertIs(payload["ok"], False)

        payload = {"ok": "true"}
        self.policy.normalize_result_ok(payload)
        self.assertIs(payload["ok"], True)

    def test_successful_write_defers_commit_to_odoo_request_owner(self):
        self.assertEqual(
            self.policy.response_requires_rollback({'ok': True}, 200),
            False,
        )
        self.assertEqual(
            self.policy.response_requires_rollback({'ok': False}, 400),
            True,
        )
        self.assertEqual(
            self.policy.response_requires_rollback({'ok': 'false'}, 200),
            True,
        )

    def test_command_failure_rolls_back_despite_read_operation_parameter(self):
        for intent in ("execute_button", "ui.business_config.contract.publish",
                       "scene.preference.set"):
            with self.subTest(intent=intent):
                self.assertEqual(self.policy.response_requires_rollback({'ok': False}, 400), True)

    def test_typed_failure_flags_and_broken_conversion_cannot_become_success(self):
        from types import SimpleNamespace
        self.assertFalse(self.policy.execution_result_succeeded(SimpleNamespace(ok="false", data={})))
        with self.assertRaises(TypeError):
            self.policy.execution_result_succeeded(SimpleNamespace(to_legacy_dict=lambda: []))
        def broken():
            raise ValueError("conversion failed")
        with self.assertRaisesRegex(ValueError, "conversion failed"):
            self.policy.execution_result_succeeded(SimpleNamespace(to_legacy_dict=broken))

    def test_token_payload_cannot_erase_explicit_failure(self):
        payload = self.policy.normalize_result_shape({"token": "", "ok": False, "error": {"code": 401}})
        self.assertFalse(payload["ok"])
        self.assertFalse(self.policy.execution_result_succeeded(payload))

    def test_failure_rollback_uses_response_facts_only(self):
        for result, status in (({"ok": False}, 200), ({"ok": True}, 500), (None, 403)):
            with self.subTest(result=result, status=status):
                self.assertTrue(self.policy.response_requires_rollback(result, status))

    def test_read_transaction_action_does_not_touch_cursor(self):
        self.assertEqual(
            self.policy.response_requires_rollback({'ok': True}, 200),
            False,
        )

    def test_normalize_error_result_builds_envelope_for_malformed_errors(self):
        normalized = self.policy.normalize_error_result(
            {"ok": False, "error": {"detail": "bad"}},
            500,
            status_code_mapper=lambda status: "INTERNAL_ERROR" if status == 500 else "OTHER",
            error_envelope_builder=lambda **kwargs: {"ok": False, "error": {"code": kwargs["code"], "message": kwargs["message"]}},
            trace_id="trace",
            api_version="v1",
            contract_version="1.0",
        )

        self.assertEqual(normalized["error"]["code"], "INTERNAL_ERROR")
        self.assertIn("bad", normalized["error"]["message"])

    def test_normalize_error_result_converts_numeric_http_error_code_to_symbolic_code(self):
        normalized = self.policy.normalize_error_result(
            {"ok": False, "error": {"code": 404, "message": "missing"}},
            404,
            status_code_mapper=lambda status: "INTENT_NOT_FOUND" if status == 404 else "OTHER",
            error_envelope_builder=lambda **kwargs: kwargs,
            trace_id="trace",
            api_version="v1",
            contract_version="1.0",
        )

        self.assertEqual(normalized["error"]["code"], "INTENT_NOT_FOUND")
        self.assertEqual(normalized["error"]["message"], "missing")


class TestIntentControllerTransactionOwner(unittest.TestCase):
    """Execute the shipped HTTP method with a cursor and transport boundary."""

    def invoke(self, result, *, serialization_error=False, intent="project.initiation.enter"):
        import ast
        import time
        from types import SimpleNamespace
        from unittest.mock import Mock

        source = Path(__file__).resolve().parents[1] / "controllers" / "intent_dispatcher.py"
        tree = ast.parse(source.read_text())
        owner = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "IntentDispatcher")
        method = next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == "handle_intent")
        method.decorator_list = []
        cursor = Mock(dbname="sc_test")
        error_response = SimpleNamespace(status_code=500, headers={})
        def serialize(data, *, status, headers):
            if serialization_error:
                raise ValueError("serialization failed after handler mutation")
            return SimpleNamespace(status_code=status, headers=headers, data=data)
        request = SimpleNamespace(
            httprequest=SimpleNamespace(headers={}, method="POST", get_json=lambda **kw: {"intent": intent, "params": {}}),
            session=SimpleNamespace(db="sc_test"), env=SimpleNamespace(cr=cursor),
            make_json_response=serialize,
            make_response=lambda data, *, status: SimpleNamespace(status_code=status, headers={}, data=data),
        )
        policy = _load_policy()
        ns = dict(request=request, time=time, Dict=dict, Any=object, _logger=Mock(), API_VERSION="v1",
            get_trace_id=lambda headers: "test", _canon_intent=lambda name: name,
            _is_anon_req=lambda headers: False, RequestContext=SimpleNamespace(from_payload=lambda payload: SimpleNamespace()),
            check_intent_permission=lambda ctx: None, route_intent_payload=lambda *a, **kw: result,
            _is_response=lambda row: hasattr(row, "status_code"), _normalize_result_shape=lambda row: row,
            normalize_result_ok=policy.normalize_result_ok, _cors_headers=lambda: {},
            result_http_status=policy.result_http_status, result_is_success=policy.result_is_success,
            response_requires_rollback=policy.response_requires_rollback,
            normalize_error_result=lambda row, *a, **kw: row, map_http_status_to_code=lambda status: "ERROR",
            build_error_envelope=lambda **kw: {}, _contract_version_for_intent=lambda name: "1",
            _schema_version_for_intent=lambda name: "1", _rollback_request_env=lambda *a: cursor.rollback(),
            _error_response=lambda *a, **kw: error_response, INTERNAL_ERROR="INTERNAL_ERROR")
        for node in ast.walk(method):
            if isinstance(node, ast.ExceptHandler) and node.type:
                for symbol in ast.walk(node.type):
                    if isinstance(symbol, ast.Name) and symbol.id != "Exception":
                        ns[symbol.id] = type(symbol.id, (Exception,), {})
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), "exec"), ns)
        return ns["handle_intent"](SimpleNamespace()), cursor

    def test_successful_mutation_never_commits_before_response_serialization(self):
        response, cursor = self.invoke({"ok": True, "data": {}}, intent="api.data.write")
        self.assertEqual(response.status_code, 200)
        cursor.commit.assert_not_called()
        cursor.rollback.assert_not_called()

    def test_failure_envelope_rolls_back_even_without_a_write_name(self):
        response, cursor = self.invoke({"ok": False, "error": {"code": 422, "message": "rejected"}})
        self.assertEqual(response.status_code, 422)
        cursor.rollback.assert_called_once_with()
        cursor.commit.assert_not_called()

    def test_raw_response_failure_rolls_back_and_success_defers_commit(self):
        from types import SimpleNamespace
        for status in (200, 304, 403, 500):
            with self.subTest(status=status):
                raw = SimpleNamespace(status_code=status, headers={})
                response, cursor = self.invoke(raw)
                self.assertIs(response, raw)
                self.assertEqual(cursor.rollback.call_count, int(status >= 400))
                cursor.commit.assert_not_called()

    def test_not_modified_defers_commit_to_request_owner(self):
        response, cursor = self.invoke({"ok": True, "code": 304, "meta": {"etag": "version"}})
        self.assertEqual(response.status_code, 304)
        self.assertEqual(response.data, "")
        cursor.commit.assert_not_called()
        cursor.rollback.assert_not_called()

    def test_create_initialization_http_response_is_complete_and_noncacheable(self):
        initialization = {"status": "complete", "values": {"state": "draft"}}
        result = {"ok": True, "data": {"createInitialization": initialization}, "meta": {"etag": "delivery"}}
        response, cursor = self.invoke(result, intent="ui.contract.v2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["createInitialization"], initialization)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertNotIn("ETag", response.headers)
        cursor.rollback.assert_not_called()

        ordinary, _cursor = self.invoke({"ok": True, "data": {}, "meta": {"etag": "delivery"}}, intent="ui.contract.v2")
        self.assertEqual(ordinary.headers.get("ETag"), '"delivery"')
        self.assertNotIn("Cache-Control", ordinary.headers)

    def test_create_initialization_timing_uses_correlated_header_and_existing_serializer(self):
        timings = {f"perf06_b{index:02d}": float(index) for index in range(1, 9)}
        data = {"createInitialization": {"status": "complete", "values": {}}}
        result = {"ok": True, "data": data, "meta": {"create_initialization_timing_ms": timings}}
        response, _cursor = self.invoke(result, intent="ui.contract.v2")
        server_timing = dict(part.split(";dur=", 1) for part in response.headers["Server-Timing"].split(", "))
        self.assertEqual(response.headers["X-Trace-Id"], response.data["meta"]["trace_id"])
        self.assertEqual(response.data["data"], data)
        self.assertGreaterEqual(float(server_timing["perf06_b01"]), timings["perf06_b01"])
        for name, duration in timings.items():
            if name != "perf06_b01":
                self.assertEqual(float(server_timing[name]), duration)
        self.assertEqual(server_timing["perf06_b09"], server_timing["json_response"])

        ordinary = {"ok": True, "data": {"pageInfo": {}}, "meta": {}}
        no_trace, _cursor = self.invoke(ordinary, intent="ui.contract.v2")
        self.assertNotIn("perf06_", no_trace.headers["Server-Timing"])

    def test_serialization_failure_cannot_follow_an_early_commit(self):
        response, cursor = self.invoke({"ok": True, "data": {}}, serialization_error=True, intent="api.data.write")
        self.assertEqual(response.status_code, 500)
        cursor.rollback.assert_called_once_with()
        cursor.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
