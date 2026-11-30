from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
import unittest


class _BaseIntentHandler:
    def __init__(self, env=None, payload=None, context=None, request=None):
        self.env = env
        self.context = context or {}
        self.payload = payload or {}
        self.params = self.payload.get("params") or {}
        self.request = request


class _Record:
    def __init__(self, record_id, name="", model="", res_id=0):
        self.id = record_id
        self._name = name
        self.model = model
        self.res_model = model
        self.res_id = res_id
        self.mail_message_id = False

    def exists(self):
        return self

    def check_access_rule(self, mode):
        if self.id == 99:
            raise _AccessError("denied")

    def __bool__(self):
        return bool(self.id)


class _Model:
    def __init__(self, records, name):
        self.records = {row.id: row for row in records}
        self._name = name

    def browse(self, record_id):
        return self.records.get(int(record_id), _Record(0, name=self._name))

    def search(self, domain, limit=None):
        record_id = int(domain[0][2])
        return self.records.get(record_id, _Record(0, name=self._name))

    def check_access_rights(self, mode):
        return True


class _Bus:
    def __init__(self, rows):
        self.rows = rows
        self.polled_channels = None
        self.last = None

    def _poll(self, channels, last=0, ignore_ids=None):
        self.polled_channels = channels
        self.last = last
        return self.rows


class _AccessError(Exception):
    pass


class _UserError(Exception):
    pass


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    odoo_mod = types.ModuleType("odoo")
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = _AccessError
    exc_mod.UserError = _UserError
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
    project_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (
        int(record_id) != 98,
        {"applied": True},
    )
    request_mod = types.ModuleType("odoo.addons.smart_core.core.request_params")
    request_mod.parse_non_negative_int = _parse_non_negative_int
    sys.modules.update({
        "odoo": odoo_mod,
        "odoo.exceptions": exc_mod,
        "odoo.addons": addons_mod,
        "odoo.addons.smart_core": smart_core_mod,
        "odoo.addons.smart_core.handlers": handlers_mod,
        "odoo.addons.smart_core.core": core_mod,
        "odoo.addons.smart_core.utils": utils_mod,
        "odoo.addons.smart_core.core.base_handler": base_mod,
        "odoo.addons.smart_core.core.project_context": project_mod,
        "odoo.addons.smart_core.core.request_params": request_mod,
    })

    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(
        reason_name,
        root / "utils" / "reason_codes.py",
    )
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.chatter_events_poll"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(
        module_name,
        root / "handlers" / "chatter_events_poll.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _parse_non_negative_int(value, allow_empty=False):
    if value is None or value == "":
        return (None, None) if allow_empty else (None, "missing")
    if isinstance(value, bool):
        return None, "invalid"
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, "invalid"
    if parsed < 0:
        return None, "invalid"
    return parsed, None


class _Env(dict):
    def __init__(self, models, partner_id=5):
        super().__init__(models)
        self.user = types.SimpleNamespace(
            partner_id=types.SimpleNamespace(id=partner_id),
        )


class TestChatterEventsPollBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = _load_handler()

    def _env(self, notifications):
        task_model = _Model([_Record(7, name="project.task")], "project.task")
        message_model = _Model(
            [_Record(41, name="mail.message", model="project.task", res_id=7)],
            "mail.message",
        )
        bus = _Bus(notifications)
        env = _Env({
            "bus.bus": bus,
            "mail.message": message_model,
            "project.task": task_model,
        })
        return env, bus

    def _handler(self, env, request=None, **params):
        return self.module.ChatterEventsPollHandler(
            env=env,
            context={"trace_id": "poll-proof"},
            payload={"params": params},
            request=request,
        )

    def test_poll_reads_only_the_authenticated_partner_channel(self):
        notifications = [{
            "id": 21,
            "message": {
                "type": "mail.message/inbox",
                "payload": {"id": 41, "model": "project.task", "res_id": 7},
            },
        }]
        env, bus = self._env(notifications)

        data, meta = self._handler(env, last_event_id=20).handle()

        self.assertEqual(bus.polled_channels, [env.user.partner_id])
        self.assertEqual(bus.last, 20)
        self.assertEqual(data, {
            "mode": "poll",
            "cursor": 21,
            "has_more": False,
            "signals": [{
                "kind": "timeline_refresh",
                "event_id": 21,
                "model": "project.task",
                "res_id": 7,
            }],
        })
        self.assertEqual(meta["polled_channel_type"], "res.partner")

    def test_record_insert_resolves_message_identity_without_returning_payload(self):
        notifications = [{
            "id": 22,
            "message": {
                "type": "mail.record/insert",
                "payload": {
                    "Message": {"id": 41, "body": "must not cross the poll boundary"},
                },
            },
        }]
        env, _bus = self._env(notifications)

        data, _meta = self._handler(env, last_event_id=0).handle()

        self.assertEqual(data["signals"][0]["model"], "project.task")
        self.assertEqual(data["signals"][0]["res_id"], 7)
        self.assertNotIn("must not cross the poll boundary", repr(data))

    def test_denied_or_out_of_scope_records_advance_cursor_without_signal(self):
        notifications = [
            {
                "id": 31,
                "message": {
                    "type": "mail.message/inbox",
                    "payload": {"id": 99, "model": "project.task", "res_id": 99},
                },
            },
            {
                "id": 32,
                "message": {
                    "type": "mail.message/inbox",
                    "payload": {"id": 98, "model": "project.task", "res_id": 98},
                },
            },
            {
                "id": 33,
                "message": {
                    "type": "mail.activity/updated",
                    "payload": {"activity_created": True},
                },
            },
        ]
        env, _bus = self._env(notifications)
        env["project.task"].records[99] = _Record(99, name="project.task")
        env["project.task"].records[98] = _Record(98, name="project.task")

        data, _meta = self._handler(env, last_event_id=30).handle()

        self.assertEqual(data["cursor"], 33)
        self.assertEqual(data["signals"], [])

    def test_client_channel_authority_is_rejected(self):
        env, bus = self._env([])

        result = self._handler(env, last_event_id=0, channels=["project.task:7"]).handle()

        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertIsNone(bus.polled_channels)

    def test_invalid_cursor_is_rejected(self):
        env, bus = self._env([])

        result = self._handler(env, last_event_id=-1).handle()

        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["reason_code"], "USER_ERROR")
        self.assertIsNone(bus.polled_channels)

    def test_session_cookie_request_without_bearer_auth_is_rejected(self):
        env, bus = self._env([])
        request = types.SimpleNamespace(
            httprequest=types.SimpleNamespace(headers={}),
        )

        result = self._handler(env, request=request, last_event_id=0).handle()

        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED")
        self.assertIsNone(bus.polled_channels)

    def test_bearer_request_can_reach_the_partner_channel_adapter(self):
        env, bus = self._env([])
        request = types.SimpleNamespace(
            httprequest=types.SimpleNamespace(
                headers={"Authorization": "Bearer signed-interactive-jwt"},
            ),
        )

        data, _meta = self._handler(env, request=request, last_event_id=0).handle()

        self.assertEqual(data["mode"], "poll")
        self.assertEqual(bus.polled_channels, [env.user.partner_id])

    def test_zero_cursor_and_empty_poll_stay_idempotent(self):
        env, bus = self._env([])

        data, _meta = self._handler(env, last_event_id=0).handle()

        self.assertEqual(data["cursor"], 0)
        self.assertEqual(data["signals"], [])
        self.assertEqual(bus.last, 0)

    def test_poll_batches_without_skipping_events(self):
        notifications = [
            {
                "id": index,
                "message": {
                    "type": "mail.message/inbox",
                    "payload": {"id": index, "model": "project.task", "res_id": 7},
                },
            }
            for index in range(1, 102)
        ]
        env, _bus = self._env(notifications)

        data, _meta = self._handler(env, last_event_id=0).handle()

        self.assertTrue(data["has_more"])
        self.assertEqual(data["cursor"], 100)
        self.assertEqual(len(data["signals"]), 100)

    def test_source_authority_is_projection_only(self):
        authority = self.module.ChatterEventsPollHandler.source_authority_contract()

        self.assertEqual(authority["kind"], "odoo_bus_collaboration_invalidation_projection")
        self.assertIn("bus.bus", authority["authorities"])
        self.assertTrue(authority["projection_only"])
        self.assertTrue(authority["no_business_fact_authority"])


if __name__ == "__main__":
    unittest.main()
