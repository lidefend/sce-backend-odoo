# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, context=None):
        self.env = env or {}
        self.params = params or {}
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
    _install_module("odoo.addons")
    smart_core_mod = _install_module("odoo.addons.smart_core")
    handlers_mod = _install_module("odoo.addons.smart_core.handlers")
    core_mod = _install_module("odoo.addons.smart_core.core")
    utils_mod = _install_module("odoo.addons.smart_core.utils")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]
    _install_module("odoo.addons.smart_core.core.base_handler", BaseIntentHandler=_BaseIntentHandler)
    project_mod = _install_module("odoo.addons.smart_core.core.project_context")
    project_mod.record_scope_denied_response = lambda meta, message="": {"ok": False, "meta": meta, "message": message}
    project_mod.project_scope_denied_response = lambda meta: {"ok": False, "meta": meta}
    project_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (True, {"applied": False})
    project_mod.record_in_project_scope = lambda model, record_id, project_id: (True, {"applied": False})
    project_mod.selected_record_context_id_from_context = lambda params, context: None
    project_mod.selected_project_id_from_context = lambda params, context: None
    _install_module("odoo.addons.smart_core.utils.extension_hooks", call_extension_hook_first=lambda *args, **kwargs: None)

    module_name = "odoo.addons.smart_core.handlers.file_upload"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "file_upload.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestFileUploadBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()

    def test_non_positive_res_id_returns_bad_request(self):
        handler = self.module.FileUploadHandler(
            env={"res.partner": object()},
            params={"model": "res.partner", "res_id": 0, "data": "QQ=="},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_invalid_res_id_returns_bad_request(self):
        handler = self.module.FileUploadHandler(
            env={"res.partner": object()},
            params={"model": "res.partner", "res_id": "bad", "data": "QQ=="},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_declared_mime_type_rules_match_exact_and_wildcard(self):
        self.assertTrue(self.module.mimetype_is_accepted("text/plain; charset=utf-8", ["text/plain"]))
        self.assertTrue(self.module.mimetype_is_accepted("image/png", ["image/*"]))
        self.assertFalse(self.module.mimetype_is_accepted("application/pdf", ["image/*"]))
        self.assertTrue(self.module.mimetype_is_accepted("application/pdf", []))

    def test_upload_policy_uses_the_model_allowlist_as_enabled_authority(self):
        policy_module = sys.modules[
            "odoo.addons.smart_core.core.file_transfer_policy"
        ]
        with patch.object(
            policy_module,
            "allowed_file_upload_models",
            return_value={"project.project"},
        ):
            allowed = self.module.resolve_file_upload_policy({}, "project.project")
            denied = self.module.resolve_file_upload_policy({}, "res.partner")

        self.assertEqual(allowed["intent"], "file.upload")
        self.assertTrue(allowed["enabled"])
        self.assertEqual(
            allowed["max_bytes"],
            policy_module.DEFAULT_FILE_UPLOAD_MAX_BYTES,
        )
        self.assertFalse(denied["enabled"])

    def test_contract_producers_consume_the_shared_upload_policy(self):
        root = Path(__file__).resolve().parents[1]
        paths = (
            root / "handlers" / "ui_contract_v2.py",
            root / "handlers" / "load_contract.py",
            root / "app_config_engine" / "services" / "view_Parser" / "parsers Tree Form.py",
        )
        for path in paths:
            with self.subTest(path=path.name):
                source = path.read_text(encoding="utf-8")
                self.assertIn("resolve_file_upload_policy", source)
                self.assertNotIn("5 * 1024 * 1024", source)

    def test_non_allowlisted_model_is_rejected_before_record_access(self):
        self._set_policy(enabled=False)
        handler = self.module.FileUploadHandler(
            env={"res.partner": object()},
            params={
                "model": "res.partner",
                "res_id": 1,
                "name": "note.txt",
                "mimetype": "text/plain",
                "data": "SGVsbG8=",
            },
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["message"], "模型不允许上传附件")

    def test_contract_mime_type_and_size_are_enforced_before_creation(self):
        cases = [
            (
                {
                    "max_bytes": 64,
                    "accepted_types": ["image/*"],
                },
                {"mimetype": "text/plain", "data": "SGVsbG8="},
                415,
                "文件类型不允许",
            ),
            (
                {
                    "max_bytes": 3,
                    "accepted_types": ["text/plain"],
                },
                {"mimetype": "text/plain", "data": "SGVsbG8="},
                413,
                "文件过大",
            ),
        ]
        for policy, params, code, message in cases:
            with self.subTest(code=code):
                self._set_policy(enabled=True, **policy)
                handler = self.module.FileUploadHandler(
                    env={"project.project": object()},
                    params={
                        "model": "project.project",
                        "res_id": 1,
                        "name": "evidence",
                        **params,
                    },
                )

                result = handler.handle()

                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], code)
                self.assertEqual(result["error"]["message"], message)

    def test_successful_upload_links_record_attachment_once(self):
        policy = self._set_policy(
            enabled=True,
            max_bytes=64,
            accepted_types=["text/plain"],
        )
        attachment = SimpleNamespace(id=81, name="evidence.txt")
        attachment_model = _FakeAttachmentModel(attachment)
        record = _FakeRecord(11)
        env = _FakeEnv(
            {
                "project.project": _FakeModel(record),
                "ir.attachment": attachment_model,
            }
        )
        handler = self.module.FileUploadHandler(
            env=env,
            context={"trace_id": "upload-proof"},
            params={
                "model": "project.project",
                "res_id": record.id,
                "name": " evidence.txt ",
                "mimetype": "text/plain; charset=utf-8",
                "data": "SGVsbG8=",
            },
        )

        result = handler.handle()

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["id"], attachment.id)
        self.assertEqual(result["meta"]["upload_policy"], policy)
        self.assertEqual(record.writes, [{"attachment_ids": [(4, attachment.id)]}])
        self.assertEqual(attachment_model.create_vals["name"], "evidence.txt")
        self.assertEqual(attachment_model.create_vals["mimetype"], "text/plain")
        self.assertEqual(attachment_model.create_vals["res_model"], "project.project")
        self.assertEqual(attachment_model.create_vals["res_id"], record.id)

    def test_ordinary_attachment_does_not_write_parent(self):
        self._set_policy(enabled=True)
        record = _FakeRecord(11)
        record._fields.clear()
        attachment_model = _FakeAttachmentModel(SimpleNamespace(id=81, name="note.txt"))
        env = _FakeEnv({"project.project": _FakeModel(record), "ir.attachment": attachment_model})
        handler = self.module.FileUploadHandler(env=env, params={
            "model": "project.project", "res_id": 11, "data": "SGVsbG8=",
        })
        result = handler.handle()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["parent_record"], {"effect": "attachment_only"})
        self.assertEqual(record.writes, [])

    def test_parent_version_is_checked_before_creating_an_attachment(self):
        self._set_policy(enabled=True)
        record = _FakeRecord(11)
        record._fields["write_date"] = object()
        attachment_model = _FakeAttachmentModel(SimpleNamespace(id=81, name="note.txt"))
        env = _FakeEnv({"project.project": _FakeModel(record), "ir.attachment": attachment_model})
        record.env = env
        env.flush_all = Mock()
        api = Mock()
        api._request_context.return_value = {}
        api._record_version_conflict.return_value = {"ok": False, "error": {"code": 409}}
        api._write_record_projection.return_value = {
            "record_status": "available", "record": {"attachment_ids": [81]},
            "field_results": [{"status": "available"}],
        }
        _install_module("odoo.addons.smart_core.handlers.api_data", ApiDataHandler=Mock(return_value=api))
        handler = self.module.FileUploadHandler(env=env, params={
            "model": "project.project", "res_id": 11, "data": "SGVsbG8=",
            "return_fields": ["attachment_ids"],
        })
        version_policy = self.module.attachment_upload_parent_write_policy(env["project.project"])
        self.assertEqual(version_policy["version_policy"], "recordVersionPolicy")
        self.assertEqual(handler.handle()["error"]["code"], 400)
        handler.params["if_match"] = "row:baseline"
        with patch.object(self.module, "read_row_version", return_value="row:stale") as version:
            self.assertEqual(handler.handle()["error"]["code"], 409)
            version.assert_called_once_with(record, {"applied": False}, lock=True)
        self.assertIsNone(attachment_model.create_vals)
        self.assertEqual(record.writes, [])
        with patch.object(self.module, "read_row_version", side_effect=["row:baseline", "row:after"]):
            result = handler.handle()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["parent_record"], {
            "effect": "versioned_parent_link", "record_version": "row:after",
            **api._write_record_projection.return_value,
        })
        self.assertEqual(record.writes, [{"attachment_ids": [(4, 81)]}])
        env.flush_all.assert_called_once()

    def _set_policy(self, *, enabled, **overrides):
        policy = {
            "intent": "file.upload",
            "enabled": enabled,
            "max_bytes": 5 * 1024 * 1024,
            "accepted_types": [],
            **overrides,
        }
        original = self.module.resolve_file_upload_policy
        self.module.resolve_file_upload_policy = lambda env, model: dict(policy)
        self.addCleanup(setattr, self.module, "resolve_file_upload_policy", original)
        return policy


class _FakeEnv(dict):
    def __init__(self, models):
        super().__init__(models)
        self.cr = _FakeCursor()


class _FakeCursor:
    @contextmanager
    def savepoint(self):
        yield


class _FakeModel:
    def __init__(self, record):
        self.record = record
        self._auto = self._log_access = True
        self._fields = record._fields

    def with_context(self, context):
        return self

    def check_access_rights(self, operation):
        return None

    def browse(self, record_id):
        return self.record


class _FakeAttachmentModel:
    def __init__(self, attachment):
        self.attachment = attachment
        self.create_vals = None

    def with_context(self, context):
        return self

    def create(self, vals):
        self.create_vals = vals
        return self.attachment


class _FakeRecord:
    def __init__(self, record_id):
        self.id = record_id
        self._fields = {
            "attachment_ids": SimpleNamespace(
                type="many2many",
                comodel_name="ir.attachment",
            )
        }
        self.writes = []

    def exists(self):
        return self

    def check_access_rights(self, operation):
        return None

    def check_access_rule(self, operation):
        return None

    def write(self, vals):
        self.writes.append(vals)


if __name__ == "__main__":
    unittest.main()
