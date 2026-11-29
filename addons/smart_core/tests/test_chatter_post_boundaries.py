# -*- coding: utf-8 -*-
import importlib.util
import re
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace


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
        UserError=type("UserError", (Exception,), {}),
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

    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "utils" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.chatter_post"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "chatter_post.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestChatterPostBoundaries(unittest.TestCase):
    def setUp(self):
        self.module = _load_handler()

    def test_non_positive_res_id_returns_user_error(self):
        handler = self.module.ChatterPostHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": 0, "body": "Hello"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_invalid_res_id_returns_user_error(self):
        handler = self.module.ChatterPostHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": "bad", "body": "Hello"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_unknown_mode_fails_closed_before_record_access(self):
        handler = self.module.ChatterPostHandler(
            env={"x.model": object()},
            params={"model": "x.model", "res_id": 1, "body": "Hello", "mode": "broadcast"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "mode 无效")

    def test_message_delegates_to_native_thread_lifecycle(self):
        record = _FakeRecord(41)
        env = _FakeEnv(
            models={"x.model": _FakeModel(record)},
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Native comment",
                "subject": "Comment subject",
                "parent_id": 77,
                "mention_user_ids": [601],
            },
        )
        recipients = _FakeUserset(
            env,
            [SimpleNamespace(partner_id=SimpleNamespace(id=701))],
        )
        handler._resolve_recipient_users = lambda **kwargs: recipients
        env.models["mail.message"] = _FakeModel(None, search_row=SimpleNamespace(id=77))

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(record.message_post_calls, 1)
        self.assertEqual(record.message_post_kwargs["body"], "Native comment")
        self.assertEqual(record.message_post_kwargs["subject"], "Comment subject")
        self.assertEqual(record.message_post_kwargs["message_type"], "comment")
        self.assertEqual(record.message_post_kwargs["subtype_xmlid"], "mail.mt_comment")
        self.assertEqual(record.message_post_kwargs["partner_ids"], [701])
        self.assertEqual(record.message_post_kwargs["parent_id"], 77)
        self.assertEqual(record.message_post_kwargs["email_from"], "author <author@example.invalid>")
        self.assertFalse(getattr(env, "mail_message_created", False))

    def test_note_uses_native_note_subtype_without_recipient_indexing(self):
        record = _FakeRecord(42)
        env = _FakeEnv(
            models={"x.model": _FakeModel(record)},
            user=_fake_user(501, login="author"),
        )
        env.models["res.users"] = _FakeUserset(env, [])
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Internal note @someone",
                "mode": "note",
            },
        )
        handler._resolve_recipient_users = lambda **kwargs: self.fail(
            "notes must not resolve notification recipients"
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(record.message_post_calls, 1)
        self.assertEqual(record.message_post_kwargs["subtype_xmlid"], "mail.mt_note")
        self.assertNotIn("partner_ids", record.message_post_kwargs)

    def test_note_with_explicit_recipient_fails_before_native_post(self):
        record = _FakeRecord(43)
        env = _FakeEnv(
            models={"x.model": _FakeModel(record)},
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Internal note",
                "mode": "note",
                "mention_user_ids": [601],
            },
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertEqual(result["error"]["message"], "内部备注不能指定通知接收人")
        self.assertEqual(record.message_post_calls, 0)

    def test_unauthorized_recipient_blocks_message_creation(self):
        record = _FakeRecord(44)
        env = _FakeEnv(
            models={"x.model": _FakeModel(record)},
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Comment",
                "mention_user_ids": [602],
            },
        )
        handler._resolve_recipient_users = lambda **kwargs: None

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertEqual(record.message_post_calls, 0)

    def test_parent_message_must_belong_to_the_same_record(self):
        record = _FakeRecord(45)
        env = _FakeEnv(
            models={
                "x.model": _FakeModel(record),
                "mail.message": _FakeModel(None, search_row=None),
            },
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Reply",
                "parent_id": 999,
            },
        )
        handler._resolve_recipient_users = lambda **kwargs: _FakeUserset(env, [])

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "回复消息不属于当前业务记录")
        self.assertEqual(record.message_post_calls, 0)

    def test_verified_messages_attachment_is_delegated_to_native_post(self):
        record = _FakeRecord(46)
        attachment = _FakeAttachment(
            attachment_id=901,
            res_model="x.model",
            res_id=record.id,
        )
        env = _FakeEnv(
            models={
                "x.model": _FakeModel(record),
                "ir.attachment": _FakeAttachmentModel([attachment]),
            },
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Comment with evidence",
                "attachment_ids": [attachment.id],
            },
        )
        handler._resolve_recipient_users = lambda **kwargs: _FakeUserset(env, [])

        result = handler.handle()

        self.assertTrue(result["ok"], result)
        self.assertEqual(record.message_post_kwargs["attachment_ids"], [attachment.id])
        self.assertEqual(result["data"]["result"]["attachment_ids"], [attachment.id])

    def test_attachment_from_another_record_blocks_message_creation(self):
        record = _FakeRecord(47)
        attachment = _FakeAttachment(
            attachment_id=902,
            res_model="x.model",
            res_id=record.id + 1,
        )
        env = _FakeEnv(
            models={
                "x.model": _FakeModel(record),
                "ir.attachment": _FakeAttachmentModel([attachment]),
            },
            user=_fake_user(501, login="author"),
        )
        handler = self.module.ChatterPostHandler(
            env=env,
            params={
                "model": "x.model",
                "res_id": record.id,
                "body": "Invalid attachment",
                "attachment_ids": [attachment.id],
            },
        )
        handler._resolve_recipient_users = lambda **kwargs: _FakeUserset(env, [])

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "附件不属于当前业务记录或无权访问")
        self.assertEqual(record.message_post_calls, 0)

    def test_source_contains_no_direct_message_or_partner_relation_write(self):
        source_path = Path(self.module.__file__)
        source = source_path.read_text(encoding="utf-8")

        self.assertNotRegex(
            source,
            re.compile(r'mail\.message["\']?\s*\]?[^\n]*\.create\s*\('),
        )
        self.assertNotIn("self.env.cr.execute", source)
        self.assertNotIn("INSERT INTO", source)
        self.assertIn(".message_post(**post_kwargs)", source)


class _FakeEnv(dict):
    def __init__(self, models, user):
        super().__init__(models)
        self.models = models
        self.user = user

    def __getitem__(self, name):
        return self.models[name]


class _FakeModel:
    def __init__(self, record, search_row=None):
        self.record = record
        self.search_row = search_row
        self.access_checks = []

    def check_access_rights(self, operation):
        self.access_checks.append(operation)

    def browse(self, record_id):
        return self.record

    def search(self, domain, limit=None):
        return _FakeSearchResult(self.search_row)


class _FakeRecord:
    def __init__(self, record_id):
        self.id = record_id
        self.message_post_calls = 0
        self.message_post_kwargs = {}
        self.context_updates = None

    def exists(self):
        return self

    def check_access_rule(self, operation):
        return None

    def with_context(self, **context):
        self.context_updates = context
        return self

    def message_post(self, **kwargs):
        self.message_post_calls += 1
        self.message_post_kwargs = kwargs
        return SimpleNamespace(id=801)


class _FakeUserset:
    def __init__(self, env, users):
        self._env = env
        self._users = users

    def __iter__(self):
        return iter(self._users)

    def __bool__(self):
        return bool(self._users)

    def mapped(self, field):
        return [getattr(user, field) for user in self._users]


class _FakeSearchResult:
    def __init__(self, row):
        self._row = row
        self.id = getattr(row, "id", False)

    def __bool__(self):
        return bool(self._row)


class _FakeAttachment:
    def __init__(self, attachment_id, res_model, res_id):
        self.id = attachment_id
        self.res_model = res_model
        self.res_id = res_id

    def check_access_rights(self, operation):
        return None

    def check_access_rule(self, operation):
        return None


class _FakeAttachmentModel:
    def __init__(self, attachments):
        self._attachments = attachments

    def browse(self, ids):
        wanted = set(ids)
        return _FakeAttachmentSet(
            [
                attachment
                for attachment in self._attachments
                if attachment.id in wanted
            ]
        )


class _FakeAttachmentSet:
    def __init__(self, attachments):
        self._attachments = attachments

    @property
    def ids(self):
        return [attachment.id for attachment in self._attachments]

    def exists(self):
        return self

    def __iter__(self):
        return iter(self._attachments)


def _fake_user(user_id, login):
    partner = SimpleNamespace(id=user_id + 100, email="")
    return SimpleNamespace(
        id=user_id,
        login=login,
        name=login,
        display_name=login,
        email="",
        email_formatted="",
        partner_id=partner,
    )


if __name__ == "__main__":
    unittest.main()
