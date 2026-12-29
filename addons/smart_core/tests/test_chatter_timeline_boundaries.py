# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, context=None):
        self.env = env or {}
        self.params = params or {}
        self.context = context or {}


class _Record:
    id = 7

    def exists(self):
        return self

    def check_access_rule(self, mode):
        return True


class _Model:
    def __init__(self, *, active=True, active_test=True):
        self.active = active
        self.active_test = active_test

    def with_context(self, *, active_test):
        return type(self)(active=self.active, active_test=active_test)

    def browse(self, record_id):
        return _Record()

    def search(self, domain, limit=None):
        if domain != [("id", "=", 7)] or limit != 1 or (not self.active and self.active_test):
            return None
        return _Record()

    def check_access_rights(self, mode):
        return True


class _EmptySearchModel:
    def search(self, *args, **kwargs):
        return []


class _FieldDefinitionModel:
    def fields_get(self, attributes=None):
        return {
            "name": {"string": "公司名称"},
            "secret": {"string": "Secret"},
        }


class _TrackingValue:
    def __init__(self, *, tracking_id, message_id, field_name, label, old, new, ttype="char"):
        self.id = tracking_id
        self.mail_message_id = types.SimpleNamespace(id=message_id)
        self.field_id = types.SimpleNamespace(
            name=field_name,
            field_description=label,
            ttype=ttype,
        )
        self.old_value_char = old
        self.new_value_char = new
        self.old_value_text = False
        self.new_value_text = False
        self.old_value_integer = 0
        self.new_value_integer = 0
        self.old_value_float = 0.0
        self.new_value_float = 0.0
        self.old_value_datetime = False
        self.new_value_datetime = False


class _TrackingModel:
    def __init__(self, rows):
        self.rows = rows

    def sudo(self):
        return self

    def search(self, *args, **kwargs):
        return self.rows


class _Env(dict):
    user = types.SimpleNamespace(
        _is_admin=lambda: False,
        partner_id=types.SimpleNamespace(id=1),
        id=1,
    )


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    odoo_mod = types.ModuleType("odoo")
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = type("AccessError", (Exception,), {})
    exc_mod.UserError = type("UserError", (Exception,), {})
    odoo_mod.exceptions = exc_mod

    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    handlers_mod = types.ModuleType("odoo.addons.smart_core.handlers")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    utils_mod = types.ModuleType("odoo.addons.smart_core.utils")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]

    base_mod = types.ModuleType("odoo.addons.smart_core.core.base_handler")
    base_mod.BaseIntentHandler = _BaseIntentHandler

    project_mod = types.ModuleType("odoo.addons.smart_core.core.project_context")
    project_mod.record_scope_denied_response = lambda meta, message="": {"ok": False, "meta": meta, "message": message}
    project_mod.project_scope_denied_response = lambda meta: {"ok": False, "meta": meta}
    project_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (True, {"applied": False})
    project_mod.record_in_project_scope = lambda model, record_id, project_id: (True, {"applied": False})
    project_mod.selected_record_context_id_from_context = lambda params, context: None
    project_mod.selected_project_id_from_context = lambda params, context: None

    sys.modules.update(
        {
            "odoo": odoo_mod,
            "odoo.exceptions": exc_mod,
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.handlers": handlers_mod,
            "odoo.addons.smart_core.core": core_mod,
            "odoo.addons.smart_core.utils": utils_mod,
            "odoo.addons.smart_core.core.base_handler": base_mod,
            "odoo.addons.smart_core.core.project_context": project_mod,
        }
    )

    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "utils" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.chatter_timeline"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "chatter_timeline.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestChatterTimelineBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()

    def test_timeline_instants_use_explicit_utc(self):
        self.assertEqual(self.module._to_utc_iso(datetime(2026, 11, 30, 3, 55, 50)), "2026-11-30T03:55:50+00:00")
        self.assertEqual(self.module._to_utc_iso("2026-11-30T11:55:50+08:00"), "2026-11-30T03:55:50+00:00")
        self.assertEqual(self.module._to_utc_iso("2026-11-30T03:55:50.125+00:00"), "2026-11-30T03:55:50.125000+00:00")
        self.assertIsNone(self.module._to_utc_iso(None))

    def test_activity_status_projection_is_backend_authoritative(self):
        today = date(2026, 9, 2)
        self.assertEqual(
            self.module._activity_status_projection(today - timedelta(days=1), today),
            {"code": "overdue", "label": "已逾期"},
        )
        self.assertEqual(
            self.module._activity_status_projection(today, today),
            {"code": "pending", "label": "待处理"},
        )

    def test_activity_projection_exposes_only_exact_update_authority(self):
        source = (Path(__file__).resolve().parents[1] / "handlers" / "chatter_timeline.py").read_text(encoding="utf-8")
        activity_projection = source.split('"type": "activity"', 1)[1].split("return items", 1)[0]

        self.assertIn('"update_intent": "chatter.activity.update"', activity_projection)
        self.assertIn('"can_complete": is_assignee or is_admin', activity_projection)
        self.assertIn('"can_cancel": is_assignee or is_admin or is_owner', activity_projection)
        self.assertNotIn('"can_edit"', activity_projection)
        self.assertNotIn('"can_delete"', activity_projection)

    def test_message_projection_exposes_only_exact_reply_authority(self):
        source = (Path(__file__).resolve().parents[1] / "handlers" / "chatter_timeline.py").read_text(encoding="utf-8")
        message_projection = source.split('"type": "message"', 1)[1].split("return items", 1)[0]

        self.assertIn('"reply_intent": "chatter.post" if can_modify else ""', message_projection)
        self.assertIn('"can_reply": can_modify', message_projection)
        self.assertNotIn('"can_edit"', message_projection)

    def test_native_tracking_values_are_projected_as_structured_changes(self):
        tracking = _TrackingValue(
            tracking_id=85,
            message_id=1668,
            field_name="name",
            label="公司名称",
            old="四川智汇某某建设集团有限公司",
            new="中国智汇某某建设集团有限公司",
        )
        handler = self.module.ChatterTimelineHandler(
            env=_Env(
                {
                    "res.company": _FieldDefinitionModel(),
                    "mail.tracking.value": _TrackingModel([tracking]),
                }
            ),
            params={"model": "res.company", "res_id": 1},
        )

        changes = handler._load_tracking_changes("res.company", [1668])

        self.assertEqual(
            changes,
            {
                1668: [
                    {
                        "field": "name",
                        "label": "公司名称",
                        "old": "四川智汇某某建设集团有限公司",
                        "new": "中国智汇某某建设集团有限公司",
                    }
                ]
            },
        )
        self.assertIn(
            "mail.tracking.value",
            self.module.ChatterTimelineHandler.SOURCE_AUTHORITIES,
        )

    def test_tracking_values_respect_model_field_readability(self):
        hidden = _TrackingValue(
            tracking_id=9,
            message_id=7,
            field_name="not_readable",
            label="Hidden",
            old="old",
            new="new",
        )
        handler = self.module.ChatterTimelineHandler(
            env=_Env(
                {
                    "res.company": _FieldDefinitionModel(),
                    "mail.tracking.value": _TrackingModel([hidden]),
                }
            ),
            params={"model": "res.company", "res_id": 1},
        )

        self.assertEqual(handler._load_tracking_changes("res.company", [7]), {})

    def test_attachment_download_projection_requires_exact_authorized_subject(self):
        project = self.module._attachment_download_projection(
            "project.project", 7, "project.project", 7, {"project.project"},
        )
        wrong_record = self.module._attachment_download_projection(
            "project.project", 7, "project.project", 8, {"project.project"},
        )
        disallowed = self.module._attachment_download_projection(
            "project.project", 7, "project.project", 7, set(),
        )

        self.assertEqual(project, {"can_download": True, "download_intent": "file.download"})
        self.assertEqual(wrong_record, {"can_download": False, "download_intent": ""})
        self.assertEqual(disallowed, {"can_download": False, "download_intent": ""})

    def test_message_attachment_projection_uses_only_authorized_native_relations(self):
        access_error = self.module.AccessError

        class Attachment:
            def __init__(self, attachment_id, *, res_id=7, denied=False):
                self.id = attachment_id
                self.res_model = "project.project"
                self.res_id = res_id
                self.name = f"evidence-{attachment_id}.txt"
                self.mimetype = "text/plain"
                self.file_size = attachment_id
                self.create_date = "2026-11-29T10:00:00"
                self.create_uid = types.SimpleNamespace(
                    id=2,
                    display_name="Uploader",
                )
                self.denied = denied

            def check_access_rights(self, mode):
                if self.denied:
                    raise access_error("denied")

            def check_access_rule(self, mode):
                if self.denied:
                    raise access_error("denied")

        message = types.SimpleNamespace(
            attachment_ids=[
                Attachment(11),
                Attachment(12, denied=True),
                Attachment(13, res_id=8),
            ]
        )
        handler = self.module.ChatterTimelineHandler(env=_Env({"ir.attachment": object()}))
        original_allowed_models = self.module.allowed_file_download_models
        original_download_subject = self.module.resolve_file_download_auth_subject
        self.module.allowed_file_download_models = lambda env: {"project.project"}
        self.module.resolve_file_download_auth_subject = (
            lambda env, attachment: (attachment.res_model, attachment.res_id)
        )
        try:
            projection = handler._message_attachment_projection(
                message,
                "project.project",
                7,
                deletable_attachments=set(),
                download_allowed_models={"project.project"},
            )
        finally:
            self.module.allowed_file_download_models = original_allowed_models
            self.module.resolve_file_download_auth_subject = original_download_subject

        self.assertEqual([item["id"] for item in projection], [11, 13])
        self.assertEqual(
            projection[0],
            {
                "id": 11,
                "name": "evidence-11.txt",
                "mimetype": "text/plain",
                "file_size": 11,
                "created_by_name": "Uploader",
                "created_at": "2026-11-29T10:00:00+00:00",
                "can_download": True,
                "download_intent": "file.download",
                "can_delete": False,
                "delete_intent": "",
            },
        )
        self.assertEqual(
            projection[1]["download_intent"],
            "",
            "an attachment from another business record must not inherit download authority",
        )

    def test_missing_target_returns_structured_error(self):
        handler = self.module.ChatterTimelineHandler(env={}, params={}, context={"trace_id": "trace"})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "MISSING_PARAMS")
        self.assertEqual(result["meta"]["trace_id"], "trace")

    def test_archived_form_target_keeps_scope_and_original_message_visibility(self):
        model = _Model(active=False)
        self.assertFalse(model.search([("id", "=", 7)], limit=1))
        self.assertEqual(model.browse(7).exists().id, 7)
        seen = []

        def scope(target, record_id, params, context):
            seen.append((record_id, context["company_id"]))
            return bool(target.search([("id", "=", record_id)], limit=1)), {}

        self.module.record_in_business_scope = scope
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": model}), context={"company_id": 42},
            params={"model": "x.model", "res_id": 7, "scope": "activity"},
        )
        handler._load_messages = lambda *args, **kwargs: []
        handler._count_scope_items = lambda *args, **kwargs: 0
        result = handler.handle()
        self.assertIsInstance(result, tuple, result)
        self.assertEqual(result[0]["items"], [])
        self.assertEqual(seen, [(7, 42)])
        self.assertTrue(model.active_test)

    def test_archived_target_read_does_not_grant_message_access(self):
        class PrivateMessages:
            def search(messages, domain, **kwargs):
                self.assertEqual(domain, [("model", "=", "x.model"), ("res_id", "=", 7)])
                raise self.module.AccessError("private message")

        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model(active=False), "mail.message": PrivateMessages()}),
            params={"model": "x.model", "res_id": 7, "scope": "activity"},
        )
        result = handler.handle()
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertNotIn("private message", str(result))

    def test_archived_target_denials_never_load_messages(self):
        class Restricted(_Model):
            def check_access_rights(model, mode):
                if denial == "acl":
                    raise self.module.AccessError("denied")

            def search(model, domain, limit=None):
                if denial == "missing":
                    return None
                record = super().search(domain, limit)
                if record and denial == "rule":
                    def deny(mode):
                        raise self.module.AccessError("denied")
                    record.check_access_rule = deny
                return record

        for denial in ("acl", "rule", "missing", "scope"):
            with self.subTest(denial=denial):
                self.module.record_in_business_scope = lambda *args: (denial != "scope", {})
                handler = self.module.ChatterTimelineHandler(
                    env=_Env({"x.model": Restricted(active=False)}),
                    params={"model": "x.model", "res_id": 7, "scope": "activity"},
                )
                handler._load_messages = lambda *a, **kw: self.fail("unauthorized read")
                result = handler.handle()
                self.assertEqual(result["code"], 404)
                self.assertEqual(result["error"]["reason_code"], "NOT_FOUND")

    def test_unknown_model_returns_not_found_without_env_lookup(self):
        handler = self.module.ChatterTimelineHandler(env={}, params={"model": "missing.model", "res_id": 1})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 404)
        self.assertEqual(result["error"]["reason_code"], "NOT_FOUND")

    def test_invalid_res_id_returns_user_error(self):
        handler = self.module.ChatterTimelineHandler(env={"x.model": object()}, params={"model": "x.model", "res_id": "bad"})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")

    def test_non_positive_res_id_returns_user_error(self):
        handler = self.module.ChatterTimelineHandler(env={"x.model": object()}, params={"model": "x.model", "res_id": 0})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_invalid_limit_returns_user_error(self):
        handler = self.module.ChatterTimelineHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": 7, "limit": "bad"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "limit 无效")

    def test_invalid_offset_returns_user_error(self):
        handler = self.module.ChatterTimelineHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": 7, "offset": -1},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "offset 无效")

    def test_string_false_include_audit_skips_audit_authority(self):
        self.module.call_extension_hook_first = lambda *args, **kwargs: self.fail(
            "include_audit=false must not resolve audit authorization"
        )
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model(), "mail.message": _EmptySearchModel(), "ir.attachment": _EmptySearchModel()}),
            params={"model": "x.model", "res_id": 7, "include_audit": "false"},
        )

        result = handler.handle()

        self.assertIsInstance(result, tuple)
        data, meta = result
        self.assertEqual(data["counts"]["audit"], 0)
        self.assertEqual(data["paging"], {"offset": 0, "limit": 40, "next_offset": None, "has_more": False})
        self.assertEqual(data["auxiliary_authorities"], [])
        self.assertEqual(meta["auxiliary_authorities"], [])

    def test_include_audit_without_authorization_hook_returns_no_audit(self):
        self.module.call_extension_hook_first = lambda *args, **kwargs: None
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model(), "mail.message": _EmptySearchModel(), "ir.attachment": _EmptySearchModel()}),
            params={"model": "x.model", "res_id": 7, "include_audit": True},
        )
        handler._load_messages = lambda *args, **kwargs: []
        handler._load_attachments = lambda *args, **kwargs: []
        handler._load_activities = lambda *args, **kwargs: []
        handler._load_audit_items = lambda *args, **kwargs: self.fail(
            "audit facts must not be read without server authorization"
        )

        data, meta = handler.handle()

        self.assertEqual(data["counts"]["audit"], 0)
        self.assertEqual(data["auxiliary_authorities"], [])
        self.assertEqual(meta["auxiliary_authorities"], [])

    def test_authorized_include_audit_reads_audit_projection(self):
        calls = []
        self.module.call_extension_hook_first = lambda *args, **kwargs: {
            "allowed": True,
            "authorization": {"state": "allow"},
        }
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model(), "mail.message": _EmptySearchModel(), "ir.attachment": _EmptySearchModel()}),
            params={"model": "x.model", "res_id": 7, "include_audit": True},
        )
        handler._load_messages = lambda *args, **kwargs: []
        handler._load_attachments = lambda *args, **kwargs: []
        handler._load_activities = lambda *args, **kwargs: []
        handler._load_audit_items = lambda *args, **kwargs: calls.append(args) or [
            {"key": "l-1", "type": "audit", "at": "2026-11-29T10:00:00"}
        ]

        data, meta = handler.handle()

        self.assertEqual(calls, [("x.model", 7, 41)])
        self.assertEqual(data["counts"]["audit"], 1)
        self.assertEqual(data["auxiliary_authorities"], ["sc.audit.log"])
        self.assertEqual(meta["auxiliary_authorities"], ["sc.audit.log"])

    def test_audit_authorization_failure_fails_closed(self):
        def fail_authorization(*args, **kwargs):
            raise RuntimeError("authorization authority unavailable")

        self.module.call_extension_hook_first = fail_authorization
        with self.assertLogs(level="WARNING"):
            authorized = self.module._collaboration_audit_authorized(_Env(), "x.model", 7)

        self.assertFalse(authorized)

    def test_offset_pages_the_merged_timeline_without_dropping_items(self):
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model()}),
            params={"model": "x.model", "res_id": 7, "limit": 2, "offset": 2, "include_audit": False},
        )
        handler._load_messages = lambda model, res_id, limit, can_reply=False: [
            {"key": "m-1", "type": "message", "at": "2026-08-11T12:00:00"},
            {"key": "m-2", "type": "message", "at": "2026-08-11T10:00:00"},
        ]
        handler._load_attachments = lambda model, res_id, limit: [
            {"key": "a-1", "type": "attachment", "at": "2026-08-11T11:00:00"},
            {"key": "a-2", "type": "attachment", "at": "2026-08-11T09:00:00"},
            {"key": "a-3", "type": "attachment", "at": "2026-08-11T08:00:00"},
        ]
        handler._load_activities = lambda model, res_id, limit: []

        data, _meta = handler.handle()

        self.assertEqual([item["key"] for item in data["items"]], ["m-2", "a-2"])
        self.assertEqual(data["paging"], {"offset": 2, "limit": 2, "next_offset": 4, "has_more": True})
        self.assertEqual(data["counts"]["total"], 2)

    def test_attachment_pages_order_before_limiting_and_reject_a_changed_prefix(self):
        model = "payment.request"
        day = datetime(2026, 12, 11, 12)
        rows = [
            types.SimpleNamespace(id=record_id, create_date=created, write_date=written,
                                  create_uid=None, res_model=model, res_id=7,
                                  name=f"file-{record_id}", mimetype="text/plain", file_size=5)
            for record_id, created, written in (
                (9, day, day),
                (8, None, day),
                (7, day - timedelta(days=1), day),
                (6, day + timedelta(days=1), day),
                (5, None, None),
            )
        ]
        searches = []

        def search(domain, order, limit):
            searches.append((domain, order, limit))
            if order == "id desc":  # The previous production query.
                return sorted(rows, key=lambda row: row.id, reverse=True)[:limit]
            field = order.split()[0]
            dated = domain[-1] == ("create_date", "!=", False)
            candidates = [row for row in rows if bool(row.create_date) == dated]
            return sorted(candidates, key=lambda row: (getattr(row, field) or datetime.min, row.id),
                          reverse=True)[:limit]

        handler = self.module.ChatterTimelineHandler(
            env=_Env({model: _Model(), "ir.attachment": types.SimpleNamespace(
                search=search, search_count=lambda domain: len(rows),
            )}),
            params={"model": model, "res_id": 7, "scope": "attachments", "limit": 2},
        )
        first, _ = handler.handle()
        self.assertEqual([row["id"] for row in first["items"]], [6, 9])
        self.assertEqual(first["paging"]["next_offset"], 2)
        self.assertTrue(all(query[2] == 3 for query in searches))
        self.assertEqual([query[1] for query in searches], [
            "create_date desc, id desc", "write_date desc nulls last, id desc",
        ])
        handler.params.update(
            offset=first["paging"]["next_offset"],
            attachment_page_anchor=first["paging"]["next_attachment_page_anchor"],
        )
        second, _ = handler.handle()
        self.assertEqual([row["id"] for row in second["items"]], [8, 7])
        handler.params.update(
            offset=second["paging"]["next_offset"],
            attachment_page_anchor=second["paging"]["next_attachment_page_anchor"],
        )
        third, _ = handler.handle()
        self.assertEqual([row["id"] for row in third["items"]], [5])
        self.assertFalse(third["paging"]["has_more"])
        self.assertNotIn("next_attachment_page_anchor", third["paging"])

        # Move a row ahead of the consumed prefix without changing total.
        rows[2].create_date = day + timedelta(days=2)
        handler.params.update(offset=2, attachment_page_anchor=first["paging"]["next_attachment_page_anchor"])
        stale = handler.handle()
        self.assertEqual(stale["code"], 409)
        self.assertEqual(stale["error"]["reason_code"], "ATTACHMENT_PAGE_CHANGED")
        self.assertNotIn("items", stale)

    def test_attachment_anchor_is_only_valid_on_attachment_continuations(self):
        for scope, offset, token in (("activity", 1, "a" * 64), ("attachments", 0, "a" * 64),
                                      ("attachments", 1, []), ("attachments", 1, "bad")):
            with self.subTest(scope=scope, offset=offset, token=token):
                handler = self.module.ChatterTimelineHandler(
                    env=_Env({"payment.request": _Model()}),
                    params={"model": "payment.request", "res_id": 7, "scope": scope,
                            "offset": offset, "attachment_page_anchor": token},
                )
                self.assertEqual(handler.handle()["code"], 400)

    def test_explicit_scope_only_queries_its_source_and_returns_scope_total(self):
        self.module.call_extension_hook_first = lambda *args, **kwargs: self.fail(
            "activity scope must not resolve audit authorization"
        )
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model()}),
            params={
                "model": "x.model",
                "res_id": 7,
                "scope": "activity",
                "limit": 2,
                "offset": 1,
                "include_audit": True,
            },
        )
        handler._load_messages = lambda model, res_id, limit, can_reply=False: [
            {"key": "m-1", "type": "message", "at": "2026-08-11T12:00:00", "at_kind": "occurred"},
            {"key": "m-2", "type": "message", "at": "2026-08-11T11:00:00", "at_kind": "occurred"},
            {"key": "m-3", "type": "message", "at": "2026-08-11T10:00:00", "at_kind": "occurred"},
            {"key": "m-4", "type": "message", "at": "2026-08-11T09:00:00", "at_kind": "occurred"},
        ]
        handler._load_attachments = lambda *args, **kwargs: self.fail("activity scope loaded attachments")
        handler._load_activities = lambda *args, **kwargs: self.fail("activity scope loaded todo items")
        handler._load_audit_items = lambda *args, **kwargs: self.fail("activity scope loaded audit items")
        handler._count_scope_items = lambda model, res_id, scope, include_audit: 7

        data, _meta = handler.handle()

        self.assertEqual(data["scope"], "activity")
        self.assertEqual(data["counts_scope"], "scope")
        self.assertEqual(data["counts"], {
            "messages": 7, "attachments": 0, "activities": 0, "audit": 0, "total": 7,
        })
        self.assertEqual([item["key"] for item in data["items"]], ["m-2", "m-3"])
        self.assertEqual(data["paging"], {
            "offset": 1, "limit": 2, "next_offset": 3, "has_more": True,
        })

    def test_invalid_scope_returns_user_error(self):
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model()}),
            params={"model": "x.model", "res_id": 7, "scope": "payments"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "scope 无效")

    def test_message_loader_receives_explicit_write_authority(self):
        handler = self.module.ChatterTimelineHandler(
            env=_Env({"x.model": _Model()}),
            params={"model": "x.model", "res_id": 7, "include_audit": False},
        )
        observed = []
        handler._load_messages = lambda model, res_id, limit, can_reply=False: observed.append(can_reply) or []
        handler._load_attachments = lambda model, res_id, limit: []
        handler._load_activities = lambda model, res_id, limit: []

        handler.handle()

        self.assertEqual(observed, [True])

    def test_technical_audit_identifiers_are_not_product_labels(self):
        self.assertEqual(
            self.module._audit_event_label("action_submit", "payment_submitted"),
            "业务操作",
        )
        self.assertEqual(
            self.module._audit_event_label("提交付款申请", "payment_submitted"),
            "提交付款申请",
        )


if __name__ == "__main__":
    unittest.main()
