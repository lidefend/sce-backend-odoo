# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, payload=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.payload = payload or {}
        self.context = context or {}


class _Model:
    _fields = {"name": object(), "project_id": object()}

    def with_context(self, context):
        return self

    def browse(self, record_id):
        return _Record(record_id)

    def check_access_rights(self, mode):
        return True


class _Record:
    write_calls = []

    def __init__(self, record_id):
        self.id = record_id

    def exists(self):
        return self

    def write(self, vals):
        self.write_calls.append(vals)

    def check_access_rule(self, mode):
        return True

    def check_access_rights(self, mode):
        return True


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
    _install_module(
        "odoo.addons.smart_core.core.project_context",
        apply_business_scope_domain=lambda env_model, domain, params=None, context=None: (domain, {"applied": False}),
        apply_project_scope_domain=lambda env_model, domain, project_id: (domain, {"applied": False}),
        record_scope_denied_response=lambda meta, message="": {"ok": False, "meta": meta, "message": message},
        project_scope_denied_response=lambda meta: {"ok": False, "meta": meta},
        record_in_business_scope=lambda env_model, record_id, params=None, context=None: (True, {"applied": False}),
        record_in_project_scope=lambda env_model, record_id, project_id: (True, {"applied": False}),
        selected_record_context_id_from_context=lambda params, context: None,
        selected_project_id_from_context=lambda params, context: None,
    )
    _install_module(
        "odoo.addons.smart_core.utils.idempotency",
        apply_idempotency_identity=lambda data, **kwargs: {**data, **kwargs},
        build_idempotency_conflict_response=lambda **kwargs: {"ok": False},
        build_idempotency_fingerprint=lambda payload, normalize_id_keys=None: "fp",
        find_recent_audit_entry=lambda *args, **kwargs: None,
        normalize_request_id=lambda value, prefix: value or f"{prefix}_1",
        replay_window_seconds=lambda default, env_key=None: default,
    )
    _install_module("odoo.addons.smart_core.utils.extension_hooks", call_extension_hook_first=lambda *args, **kwargs: None)

    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "utils" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.api_data_write"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "api_data_write.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestApiDataWriteIdBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()

    def test_invalid_record_id_returns_invalid_id(self):
        handler = self.module.ApiDataWriteHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "id": "bad", "vals": {"name": "A"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "INVALID_ID")

    def test_non_positive_record_id_returns_invalid_id(self):
        handler = self.module.ApiDataWriteHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "ids": [0], "vals": {"name": "A"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "INVALID_ID")

    def test_string_false_dry_run_still_writes(self):
        _Record.write_calls = []
        handler = self.module.ApiDataWriteHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "id": 9, "vals": {"name": "A"}, "dry_run": "false"},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertTrue(result["ok"])
        self.assertFalse(result["data"]["dry_run"])
        self.assertEqual(_Record.write_calls, [{"name": "A"}])

    def test_dedicated_mutations_classify_empty_invoice_totals_before_orm(self):
        tax_field = types.SimpleNamespace(type="binary", inverse="_inverse_tax_totals")

        class InvoiceRecord(_Record):
            _fields = {"tax_totals": tax_field}

            def __iter__(self):
                return iter([self])

            def is_invoice(self, include_receipts=False):
                return True

        class InvoiceModel(_Model):
            _fields = InvoiceRecord._fields

            def __init__(self):
                self.record = InvoiceRecord(9)
                self.record.write_calls = []
                self.create_calls = []

            def default_get(self, fields):
                return {"move_type": "out_invoice"}

            def get_invoice_types(self, include_receipts=False):
                return ["out_invoice"]

            def browse(self, record_id):
                return self.record

            def create(self, vals):
                self.create_calls.append(vals)
                return self.record

        model = InvoiceModel()
        for value in (False, None):
            for intent, handler_type, params in (
                ("api.data.create", self.module.ApiDataCreateHandler, {}),
                ("api.data.write", self.module.ApiDataWriteHandler, {"id": 9}),
            ):
                with self.subTest(intent=intent, value=value):
                    handler = handler_type(env={"account.move": model}, params={
                        "model": "account.move", "vals": {"tax_totals": value}, **params,
                    })
                    result = handler.handle(payload={"intent": intent})
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["code"], 422)
                    self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(model.create_calls, [])
        self.assertEqual(model.record.write_calls, [])

    def test_write_rejects_invalid_project_id(self):
        self.module.selected_record_context_id_from_context = lambda params, context: 3
        handler = self.module.ApiDataWriteHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "id": 9, "vals": {"project_id": "bad"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "project_id 无效")

    def test_create_rejects_invalid_project_id(self):
        self.module.selected_record_context_id_from_context = lambda params, context: 3
        self.module.apply_business_scope_domain = lambda env_model, domain, params=None, context=None: (
            domain,
            {"applied": True, "project_id": 3},
        )
        handler = self.module.ApiDataCreateHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "vals": {"name": "A", "project_id": "bad"}},
        )

        result = handler.handle(payload={"intent": "api.data.create"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "project_id 无效")


    def test_unknown_model_field_is_rejected_before_orm_write(self):
        handler = self.module.ApiDataWriteHandler(
            env={"res.partner": _Model()},
            params={"model": "res.partner", "id": 9, "vals": {"__unknown_field": "A"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertIn("__unknown_field", result["error"]["message"])

    def test_create_uses_native_acl_without_a_secondary_model_allowlist(self):
        class NativeCreateModel(_Model):
            def __init__(self):
                self.access_modes = []
                self.create_calls = []

            def check_access_rights(self, mode):
                self.access_modes.append(mode)

            def create(self, vals):
                self.create_calls.append(vals)
                return _Record(42)

        model = NativeCreateModel()
        handler = self.module.ApiDataCreateHandler(
            env={"hr.job": model},
            params={"model": "hr.job", "vals": {"name": "Tenant role"}},
        )

        result = handler.handle(payload={"intent": "api.data.create"})

        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["id"], 42)
        self.assertEqual(model.access_modes, ["create"])
        self.assertEqual(model.create_calls, [{"name": "Tenant role"}])
        self.assertFalse(hasattr(self.module.ApiDataWriteHandler, "ALLOWED_MODELS"))


    def test_create_denied_by_native_acl_never_reaches_model_create(self):
        access_error = self.module.AccessError

        class NativeDeniedModel(_Model):
            def __init__(self):
                self.create_calls = []

            def check_access_rights(self, mode):
                raise access_error("native create ACL denied")

            def create(self, vals):
                self.create_calls.append(vals)
                return _Record(42)

        model = NativeDeniedModel()
        handler = self.module.ApiDataCreateHandler(
            env={"hr.job": model},
            params={"model": "hr.job", "vals": {"name": "Denied role"}},
        )

        result = handler.handle(payload={"intent": "api.data.create"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertEqual(model.create_calls, [])


    def test_write_uses_native_acl_and_record_rule_before_write(self):
        class NativeWriteRecord(_Record):
            def __init__(self, record_id):
                super().__init__(record_id)
                self.access_modes = []
                self.rule_modes = []

            def check_access_rights(self, mode):
                self.access_modes.append(mode)

            def check_access_rule(self, mode):
                self.rule_modes.append(mode)

        class NativeWriteModel(_Model):
            def __init__(self):
                self.record = NativeWriteRecord(9)
                self.access_modes = []

            def browse(self, record_id):
                return self.record

            def check_access_rights(self, mode):
                self.access_modes.append(mode)

        model = NativeWriteModel()
        handler = self.module.ApiDataWriteHandler(
            env={"project.project": model},
            params={"model": "project.project", "id": 9, "vals": {"name": "Updated"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertTrue(result["ok"])
        self.assertEqual(model.record.access_modes, ["write"])
        self.assertEqual(model.record.rule_modes, ["write"])
        self.assertEqual(model.record.write_calls, [{"name": "Updated"}])

    def test_write_denied_by_native_record_rule_never_reaches_write(self):
        access_error = self.module.AccessError

        class NativeRuleDeniedRecord(_Record):
            def check_access_rule(self, mode):
                raise access_error("native record rule denied")

        class NativeRuleDeniedModel(_Model):
            def browse(self, record_id):
                return NativeRuleDeniedRecord(record_id)

        model = NativeRuleDeniedModel()
        handler = self.module.ApiDataWriteHandler(
            env={"project.project": model},
            params={"model": "project.project", "id": 9, "vals": {"name": "Denied"}},
        )

        _Record.write_calls = []
        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertEqual(_Record.write_calls, [])

    def test_runtime_config_models_cannot_use_generic_write_proxy(self):
        handler = self.module.ApiDataWriteHandler(
            env={"ui.form.field.policy": _Model()},
            params={"model": "ui.form.field.policy", "id": 9, "vals": {"field_name": "x_bad"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "UNSUPPORTED_SOURCE")
        self.assertIn("专用配置入口", result["error"]["message"])

    def test_approval_policy_cannot_use_generic_create_proxy(self):
        handler = self.module.ApiDataCreateHandler(
            env={"sc.approval.policy": _Model()},
            params={"model": "sc.approval.policy", "vals": {"name": "Bad Policy"}},
        )

        result = handler.handle(payload={"intent": "api.data.create"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "UNSUPPORTED_SOURCE")
        self.assertIn("专用配置入口", result["error"]["message"])

    def test_product_definition_model_cannot_use_generic_write_proxy(self):
        handler = self.module.ApiDataWriteHandler(
            env={"sc.product.scenario": _Model()},
            params={"model": "sc.product.scenario", "id": 9, "vals": {"name": "Tenant rewrite"}},
        )

        result = handler.handle(payload={"intent": "api.data.write"})

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "UNSUPPORTED_SOURCE")
        self.assertIn("产品发布入口", result["error"]["message"])



if __name__ == "__main__":
    unittest.main()
