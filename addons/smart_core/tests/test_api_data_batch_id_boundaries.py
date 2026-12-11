# -*- coding: utf-8 -*-
import importlib.util
import base64
import re
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, payload=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.payload = payload or {}
        self.context = context or {}


def _install_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    exc_mod = _install_module(
        "odoo.exceptions",
        AccessError=type("AccessError", (Exception,), {}),
        MissingError=type("MissingError", (Exception,), {}),
    )
    _install_module("odoo", exceptions=exc_mod)

    smart_core_mod = _install_module("odoo.addons.smart_core")
    handlers_mod = _install_module("odoo.addons.smart_core.handlers")
    core_mod = _install_module("odoo.addons.smart_core.core")
    utils_mod = _install_module("odoo.addons.smart_core.utils")
    _install_module("odoo.addons")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]

    _install_module("odoo.addons.smart_core.core.base_handler", BaseIntentHandler=_BaseIntentHandler)
    _install_module(
        "odoo.addons.smart_core.core.project_context",
        apply_business_scope_domain=lambda env_model, domain, params=None, context=None: (domain, {"applied": False}),
        apply_project_scope_domain=lambda env_model, domain, project_id: (domain, {"applied": False}),
        selected_record_context_id_from_context=lambda params, context: None,
        selected_project_id_from_context=lambda params, context: None,
    )
    _install_module(
        "odoo.addons.smart_core.utils.idempotency",
        apply_idempotency_identity=lambda data, **kwargs: {**data, **kwargs},
        build_idempotency_fingerprint=lambda payload, normalize_id_keys=None: "fp",
        build_idempotency_conflict_response=lambda **kwargs: {"ok": False, "error": {"code": "CONFLICT"}},
        enrich_replay_contract=lambda data, **kwargs: {**data, **kwargs},
        normalize_request_id=lambda value, prefix: value or f"{prefix}_1",
        build_idempotency_in_flight_response=lambda **kwargs: {"ok": False, "code": 409},
        claim_write_idempotency=lambda *args, **kwargs: {"mode": "claimed", "record_id": 7},
        complete_write_idempotency=lambda *args, **kwargs: {"recorded": True, "record_id": 7},
    )

    reason_name = "odoo.addons.smart_core.handlers.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "handlers" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.api_data_batch"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "api_data_batch.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestApiDataBatchIdBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()

    def test_invalid_list_id_rejects_entire_batch(self):
        handler = self.module.ApiDataBatchHandler(params={"model": "x.model", "ids": [1, "bad"], "vals": {"name": "A"}})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "ids 无效")

    def test_non_positive_id_rejects_entire_batch(self):
        handler = self.module.ApiDataBatchHandler(params={"model": "x.model", "ids": [0], "vals": {"name": "A"}})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "ids 无效")

    def test_assign_rejects_invalid_assignee_id(self):
        handler = self.module.ApiDataBatchHandler(
            params={"model": "x.model", "ids": [1], "action": "assign", "assignee_id": "bad"}
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "assignee_id 无效")

    def test_assign_rejects_missing_assignee_id(self):
        handler = self.module.ApiDataBatchHandler(
            params={"model": "x.model", "ids": [1], "action": "assign"}
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "assignee_id 无效")

    def test_invalid_failed_limit_returns_bad_request(self):
        handler = self.module.ApiDataBatchHandler(
            params={"model": "x.model", "ids": [1], "vals": {"name": "A"}, "failed_limit": "bad"}
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertIn("批量结果查询接口", result["error"]["message"])

    def test_negative_failed_offset_returns_bad_request(self):
        handler = self.module.ApiDataBatchHandler(
            params={"model": "x.model", "ids": [1], "vals": {"name": "A"}, "failed_offset": -1}
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertIn("批量结果查询接口", result["error"]["message"])

    def test_invalid_if_match_map_returns_bad_request(self):
        cases = [
            "bad",
            {"bad": "etag"},
            {"1": ""},
            {"0": "etag"},
        ]
        for value in cases:
            with self.subTest(value=value):
                handler = self.module.ApiDataBatchHandler(
                    params={"model": "x.model", "ids": [1], "vals": {"name": "A"}, "if_match_map": value}
                )

                result = handler.handle()

                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], 400)
                self.assertEqual(result["error"]["message"], "if_match_map 无效")

    def test_failed_csv_uses_utc_timestamped_filename(self):
        result = self.module._build_failed_csv(
            "x.model",
            "write",
            [{"id": 7, "reason_code": "WRITE_FAILED", "message": "failed"}],
        )

        self.assertRegex(result["file_name"], r"^x_model_write_failed_\d{8}_\d{6}\.csv$")
        self.assertEqual(result["count"], 1)
        content = base64.b64decode(result["content_b64"]).decode("utf-8-sig")
        self.assertIn("WRITE_FAILED", content)
        self.assertIsNotNone(re.search(r"x\.model,write,7", content))


    def _batch_fixture(self):
        env = MagicMock()
        model = MagicMock(_name="x.model", _fields={"name": object()})
        model.with_context.return_value = model
        model.env.company.id = 4
        model.env.companies.ids = [3, 4]
        store = Mock()
        env.__contains__.side_effect = lambda value: value == "x.model"
        env.__getitem__.side_effect = {"x.model": model, self.module.BATCH_RESULT_MODEL: store}.__getitem__
        env.get.return_value = None
        return env, model, store

    def test_batch_returns_summary_and_replays_the_same_batch_without_writes(self):
        env, model, store = self._batch_fixture()
        record = Mock()
        gone = Mock()
        model.browse.side_effect = [record, gone]
        record.exists.return_value = record
        gone.exists.return_value = None
        def persist(**kwargs):
            return 77, {
                "batch_id": kwargs["batch_id"], "expires_at": "2026-12-12T10:00:00Z",
                "model": kwargs["model"], "action": kwargs["action"],
                "succeeded": kwargs["succeeded"], "failed": len(kwargs["failures"]),
                "trace_id": kwargs["trace_id"],
            }
        store._store_snapshot.side_effect = persist
        handler = self.module.ApiDataBatchHandler(env=env, params={
            "model": "x.model", "ids": [1, 2, 1], "vals": {"name": "A"}, "idempotency_key": "same",
        })
        with patch.object(self.module, "complete_write_idempotency", return_value={"record_id": 7, "recorded": True}) as complete:
            first = handler.handle()
        result = first["data"]
        self.assertEqual((result["succeeded"], result["failed"]), (1, 1))
        self.assertNotIn("failures", result)
        self.assertNotIn("results", result)
        self.assertEqual(store._store_snapshot.call_args.kwargs["failures"], [{"id": 2, "reason_code": "NOT_FOUND"}])
        stored_pointer = complete.call_args.kwargs["result"]
        self.assertEqual(stored_pointer, {"receipt_id": 77})
        self.assertEqual(complete.call_args.kwargs["company_id"], 4)
        store._replay_receipt.return_value = result
        with patch.object(self.module, "claim_write_idempotency", return_value={"mode": "replay", "replay_payload": stored_pointer}):
            replay = handler.handle()["data"]
        self.assertEqual(store._replay_receipt.call_args.kwargs["scope"]["company_id"], 4)
        self.assertEqual(replay["batch_id"], result["batch_id"])
        self.assertTrue(replay["idempotent_replay"])
        store._store_snapshot.assert_called_once()
        record.write.assert_called_once_with({"name": "A"})

    def test_failed_snapshot_persistence_aborts_batch_before_completing_claim(self):
        env, model, store = self._batch_fixture()
        store._store_snapshot.side_effect = RuntimeError("snapshot unavailable")
        handler = self.module.ApiDataBatchHandler(env=env, params={
            "model": "x.model", "ids": [1], "vals": {"name": "A"},
        })
        with patch.object(self.module, "complete_write_idempotency") as complete:
            with self.assertRaisesRegex(RuntimeError, "snapshot unavailable"):
                handler.handle()
        complete.assert_not_called()
        exit_calls = env.cr.savepoint.return_value.__exit__.call_args_list
        self.assertIs(exit_calls[-1].args[0], RuntimeError)

    def test_read_pages_are_stable_and_redact_records_after_access_changes(self):
        env, model, store = self._batch_fixture()
        snapshot = Mock(
            batch_id="a" * 32, cursor_secret="stored-secret",
            failures=[
                {"id": 1, "reason_code": "CONFLICT"},
                {"id": 2, "reason_code": "WRITE_FAILED"},
                {"id": 3, "reason_code": "PERMISSION_DENIED"},
            ],
        )
        store._open_snapshot.return_value = snapshot
        model.search.side_effect = [Mock(ids=[1]), Mock(ids=[3])]
        params = {"model": "x.model", "batch_id": snapshot.batch_id, "limit": 2}
        first = self.module.ApiDataBatchResultHandler(env=env, params=params).handle()["data"]
        self.assertEqual(first["total"], 3)
        self.assertEqual([row["id"] for row in first["failures"]], [1, None])
        self.assertEqual(first["failures"][1]["reason_code"], "BATCH_ROW_UNAVAILABLE")
        self.assertNotIn("message", first["failures"][1])
        page_two_request = {**params, "cursor": first["next_cursor"]}
        second = self.module.ApiDataBatchResultHandler(env=env, params=page_two_request).handle()["data"]
        self.assertEqual([row["id"] for row in second["failures"]], [3])
        self.assertIsNone(second["next_cursor"])
        for bad_request in (
            {**page_two_request, "limit": 1},
            {**page_two_request, "cursor": first["next_cursor"] + "0"},
        ):
            self.assertEqual(self.module.ApiDataBatchResultHandler(env=env, params=bad_request).handle()["code"], 400)
        self.assertEqual(store._open_snapshot.call_args.kwargs["scope"]["company_id"], 4)
        self.assertEqual(model.search.call_count, 2)
        model.browse.assert_not_called()
        env.cr.savepoint.assert_not_called()
        store._store_snapshot.assert_not_called()

    def test_snapshot_lookup_requires_actor_company_model_scope_and_unexpired_identity(self):
        root = Path(__file__).resolve().parents[1]
        odoo = sys.modules["odoo"]
        odoo.api = types.SimpleNamespace(model=lambda method: method, autovacuum=lambda method: method)
        odoo.fields = Mock()
        odoo.models = types.SimpleNamespace(Model=object)
        pkg = _install_module("odoo.addons.smart_core.models")
        pkg.__path__ = [str(root / "models")]
        spec = importlib.util.spec_from_file_location(
            pkg.__name__ + ".api_data_batch_result", root / "models" / "api_data_batch_result.py",
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        store = Mock()
        store.env.uid = 9
        odoo.fields.Datetime.now.return_value = "now"
        scope = {"company_id": 4, "project_id": 5}
        summary = {"batch_id": "batch"}
        snapshot = Mock(scope={"binding": scope, "receipt": summary})
        store.sudo.return_value.search.return_value = snapshot
        store._find_for_scope.side_effect = lambda domain, **kwargs: module.ApiDataBatchResult._find_for_scope(store, domain, **kwargs)
        lookup = module.ApiDataBatchResult._open_snapshot
        self.assertIs(lookup(store, batch_id="batch", model="x.model", scope=scope), snapshot)
        store.sudo.return_value.search.assert_called_once_with([
            ("batch_id", "=", "batch"), ("expires_at", ">", "now"), ("actor_uid", "=", 9),
            ("company_id", "=", 4), ("subject_model", "=", "x.model"),
        ], limit=1)
        self.assertEqual(module.ApiDataBatchResult._replay_receipt(store, receipt_id=7, model="x.model", scope=scope), summary)
        self.assertEqual(store.sudo.return_value.search.call_args.args[0][0], ("id", "=", 7))
        self.assertIs(
            lookup(store, batch_id="batch", model="x.model", scope={**scope, "project_id": 6}),
            store.browse.return_value,
        )

    def test_query_redacts_unavailable_batch_and_never_accepts_write_op(self):
        env, model, store = self._batch_fixture()
        store._open_snapshot.return_value = None
        params = {"model": "x.model", "batch_id": "a" * 32}
        handler = self.module.ApiDataBatchResultHandler(env=env, params=params)
        result = handler.handle()
        self.assertEqual((result["code"], result["error"]["reason_code"]), (404, "BATCH_RESULT_UNAVAILABLE"))
        model.search.assert_not_called()
        handler.params = {**params, "op": "write", "vals": {"name": "A"}}
        self.assertEqual(handler.handle()["code"], 400)
        store._open_snapshot.assert_called_once()


if __name__ == "__main__":
    unittest.main()
