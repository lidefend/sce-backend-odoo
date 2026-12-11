# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock, Mock, patch
from pathlib import Path


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.context = context or {}


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    odoo_mod = types.ModuleType("odoo")
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = type("AccessError", (Exception,), {})
    exc_mod.UserError = type("UserError", (Exception,), {})
    odoo_mod.exceptions = exc_mod
    modules = {
        "odoo": odoo_mod,
        "odoo.exceptions": exc_mod,
        "odoo.addons": types.ModuleType("odoo.addons"),
        "odoo.addons.smart_core": types.ModuleType("odoo.addons.smart_core"),
        "odoo.addons.smart_core.handlers": types.ModuleType("odoo.addons.smart_core.handlers"),
        "odoo.addons.smart_core.core": types.ModuleType("odoo.addons.smart_core.core"),
    }
    for name, module in modules.items():
        sys.modules[name] = module
    modules["odoo.addons.smart_core"].__path__ = [str(root)]
    modules["odoo.addons.smart_core.handlers"].__path__ = [str(root / "handlers")]
    modules["odoo.addons.smart_core.core"].__path__ = [str(root / "core")]
    base_mod = types.ModuleType("odoo.addons.smart_core.core.base_handler")
    base_mod.BaseIntentHandler = _BaseIntentHandler
    params_mod = types.ModuleType("odoo.addons.smart_core.core.request_params")
    params_mod.parse_positive_int = lambda value: (int(value), None) if str(value).isdigit() and int(value) > 0 else (None, "invalid")
    context_mod = types.ModuleType("odoo.addons.smart_core.core.project_context")
    context_mod.record_scope_denied_response = lambda meta: {"ok": False, "code": 403, "meta": meta}
    context_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (True, {"applied": False})
    sys.modules[base_mod.__name__] = base_mod
    sys.modules[params_mod.__name__] = params_mod
    sys.modules[context_mod.__name__] = context_mod
    module_name = "odoo.addons.smart_core.handlers.chatter_attachment_delete"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "chatter_attachment_delete.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestChatterAttachmentDeleteBoundaries(unittest.TestCase):
    def test_missing_target_fails_before_environment_access(self):
        module = _load_handler()
        result = module.ChatterAttachmentDeleteHandler(env={}, params={}).handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)

    def test_invalid_identifiers_fail_closed(self):
        module = _load_handler()
        result = module.ChatterAttachmentDeleteHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": "bad", "attachment_id": "also-bad"},
        ).handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)

    def _linked_case(self):
        module = _load_handler()
        Model = MagicMock()
        Model._auto = True
        Model._log_access = True
        Model._fields = {"attachment_ids": Mock(type="many2many", comodel_name="ir.attachment", store=True), "write_date": Mock()}
        Model.with_context.return_value = Model
        record = Model.browse.return_value.exists.return_value
        record.id = 7
        record.__getitem__.return_value.ids = [8]
        record.sudo.return_value = record
        record._fields = Model._fields
        record._sc_attachment_parent_write_allowed = None
        module.attachments_with_external_references = Mock(return_value=set())
        module.attachment_parent_links = Mock(side_effect=lambda parent, ids: {8: list(parent._fields.keys() - {"write_date"})})
        attachment = record.env["ir.attachment"].search.return_value
        attachment.id = 8
        attachment.create_uid.id = 6
        user = Mock(id=6)
        user._is_admin.return_value = False
        env = MagicMock(user=user)
        env.__contains__.return_value = True
        env.__getitem__.return_value = Model
        events = []

        @contextmanager
        def savepoint():
            events.append("begin")
            try:
                yield
            except Exception:
                events.append("rollback")
                raise
            else:
                events.append("commit")

        record.env.cr.savepoint = savepoint
        attachment.unlink.side_effect = lambda: events.append("delete_attachment")
        api_data = types.ModuleType("odoo.addons.smart_core.handlers.api_data")
        api_data.ApiDataHandler = Mock()
        api = api_data.ApiDataHandler.return_value
        api._request_context.return_value = {}
        api._write_record_projection.return_value = {
            "record_status": "available", "record": {"attachment_ids": []}, "field_results": [{"status": "available"}],
        }
        api._record_version_conflict.return_value = {"ok": False, "reason": "RECORD_VERSION_CONFLICT"}
        native = types.ModuleType("odoo.addons.smart_core.core.native_operation_proxy")
        native.NativeOperationProxy = Mock()
        native.NativeOperationProxy.return_value.write.side_effect = lambda *args: events.append("unlink_parent")
        for stub in (api_data, native):
            sys.modules[stub.__name__] = stub
        params = {
            "model": "x.parent", "res_id": 7, "attachment_id": 8,
            "if_match": "row:current", "return_fields": ["attachment_ids"],
        }
        handler = module.ChatterAttachmentDeleteHandler(env=env, params=params)
        return module, handler, record, attachment, events, api

    def test_linked_delete_checks_version_before_parent_and_attachment_mutations(self):
        module, handler, record, _, events, api = self._linked_case()

        def revision(rec, scope, lock=False):
            self.assertIs(rec, record)
            events.append("locked_version" if lock else "new_version")
            return "row:current" if lock else "row:next"

        with patch.object(module, "read_row_version", side_effect=revision):
            result, _ = handler.handle()
        self.assertEqual(events, ["begin", "locked_version", "unlink_parent", "delete_attachment", "new_version", "commit"])
        self.assertEqual(result["parent_record"]["record_version"], "row:next")
        self.assertEqual(result["parent_record"]["record"], {"attachment_ids": []})
        api._write_record_projection.assert_called_once()

    def test_role_attachment_cannot_delete_protected_evidence(self):
        module, handler, record, attachment, events, _ = self._linked_case()
        role = record._fields.pop("attachment_ids")
        record._fields.update(tech_attachment_ids=role, biz_attachment_ids=role)
        module.attachments_with_external_references.return_value = {8}
        with patch.object(module, "read_row_version", return_value="row:current") as revision:
            response = handler.handle()
        self.assertEqual(response["error"]["reason_code"], "ATTACHMENT_IN_USE")
        revision.assert_called_once()
        attachment.unlink.assert_not_called()
        self.assertEqual(events, ["begin", "commit"])

    def test_multiple_role_links_require_permission_for_every_parent_field(self):
        module, handler, record, attachment, events, _ = self._linked_case()
        role = record._fields.pop("attachment_ids")
        record._fields.update(tech_attachment_ids=role, biz_attachment_ids=role)
        record.check_field_access_rights.side_effect = module.AccessError("hidden role")
        with patch.object(module, "read_row_version", return_value="row:current"):
            response = handler.handle()
        self.assertEqual(response["code"], 403)
        record.check_field_access_rights.assert_called_once()
        operation, fields = record.check_field_access_rights.call_args.args
        self.assertEqual(operation, "read")
        self.assertEqual(set(fields), {"tech_attachment_ids", "biz_attachment_ids"})
        attachment.unlink.assert_not_called()
        self.assertEqual(events, ["begin", "rollback"])

    def test_parent_unlink_that_leaves_a_physical_relation_rolls_back(self):
        module, handler, _, attachment, events, _ = self._linked_case()
        module.attachments_with_external_references.side_effect = (set(), {8})
        with patch.object(module, "read_row_version", return_value="row:current"):
            response = handler.handle()
        self.assertEqual(response["error"]["reason_code"], "ATTACHMENT_IN_USE")
        self.assertEqual(events, ["begin", "unlink_parent", "rollback"])
        attachment.unlink.assert_not_called()

    def test_stale_delete_does_not_write_and_receipt_failure_rolls_back(self):
        module, handler, _, attachment, events, api = self._linked_case()
        with patch.object(module, "read_row_version", return_value="row:stale"):
            self.assertEqual(handler.handle()["reason"], "RECORD_VERSION_CONFLICT")
        self.assertEqual(events, ["begin", "commit"])
        attachment.unlink.assert_not_called()
        events.clear()
        api._write_record_projection.side_effect = RuntimeError("failed receipt")
        with patch.object(module, "read_row_version", return_value="row:current"), patch.object(module._logger, "exception"):
            response = handler.handle()
        self.assertEqual(response["code"], 500)
        self.assertEqual(events, ["begin", "unlink_parent", "delete_attachment", "rollback"])

    def test_source_authority_is_an_explicit_write_proxy(self):
        module = _load_handler()
        contract = module.ChatterAttachmentDeleteHandler.source_authority_contract()
        self.assertFalse(contract["projection_only"])
        self.assertTrue(contract["write_proxy"])
        self.assertIn("ir.attachment", contract["authorities"])

    def test_timeline_projects_delete_only_with_exact_intent(self):
        root = Path(__file__).resolve().parents[1]
        timeline = (root / "handlers" / "chatter_timeline.py").read_text(encoding="utf-8")
        self.assertIn('"delete_intent": "chatter.attachment.delete" if can_delete else ""', timeline)
        self.assertIn("is_direct_attachment", timeline)


if __name__ == "__main__":
    unittest.main()
