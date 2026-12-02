# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path


class _FakeCursor:
    dbname = "test_db"


class _FakeEnv:
    def __init__(self):
        self.cr = _FakeCursor()
        self.context = {}
        self.uid = 7
        self.registry = object()

    def __call__(self, context=None, user=None):
        del user
        env = _FakeEnv()
        env.context = context or {}
        return env


class _FakeRequest:
    def __init__(self):
        self.env = _FakeEnv()
        self.uid = 7


class _TrackingCursor:
    dbname = "other_db"

    def __init__(self):
        self.commits = 0
        self.rollbacks = 0
        self.closed = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed += 1


def _load_router(fake_request, handler_cls):
    root = Path(__file__).resolve().parents[1]
    module_path = root / "core" / "intent_router.py"

    odoo_mod = types.ModuleType("odoo")
    odoo_mod.SUPERUSER_ID = 1
    odoo_mod.registry = lambda db: None
    api_mod = types.SimpleNamespace(
        Environment=lambda cr, uid, context: types.SimpleNamespace(
            cr=cr,
            uid=uid,
            context=context,
            registry=object(),
        )
    )
    odoo_mod.api = api_mod

    http_mod = types.ModuleType("odoo.http")
    http_mod.request = fake_request

    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    smart_core_mod.__path__ = [str(root)]
    core_mod.__path__ = [str(root / "core")]

    base_handler_mod = types.ModuleType("odoo.addons.smart_core.core.base_handler")
    base_handler_mod.BaseIntentHandler = object
    registry_mod = types.ModuleType("odoo.addons.smart_core.core.handler_registry")
    registry_mod.HANDLER_REGISTRY = {"demo.intent": handler_cls}
    extension_loader_mod = types.ModuleType("odoo.addons.smart_core.core.extension_loader")
    extension_loader_mod.load_extensions = lambda env, registry: None
    extension_loader_mod.handlers_for_env = lambda env: registry_mod.HANDLER_REGISTRY

    sys.modules.update(
        {
            "odoo": odoo_mod,
            "odoo.http": http_mod,
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.core": core_mod,
            "odoo.addons.smart_core.core.base_handler": base_handler_mod,
            "odoo.addons.smart_core.core.handler_registry": registry_mod,
            "odoo.addons.smart_core.core.extension_loader": extension_loader_mod,
        }
    )

    identity_name = "odoo.addons.smart_core.core.request_identity"
    sys.modules.pop(identity_name, None)
    identity_spec = importlib.util.spec_from_file_location(identity_name, root / "core" / "request_identity.py")
    identity_mod = importlib.util.module_from_spec(identity_spec)
    sys.modules[identity_name] = identity_mod
    identity_spec.loader.exec_module(identity_mod)

    name = "odoo.addons.smart_core.core.intent_router"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_database_boundary():
    root = Path(__file__).resolve().parents[1]
    path = root / "core" / "database_request_boundary.py"
    spec = importlib.util.spec_from_file_location("router_database_boundary_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestIntentRouterPayloadEnvelope(unittest.TestCase):
    def test_request_cannot_forward_extension_enablement_authority(self):
        request = _FakeRequest()
        request.env.context = {"sc.core.extension_modules": "smart_owner_core"}
        router = _load_router(request, object)
        env, su_env, cursor = router._build_envs({}, {
            "sc.core.extension_modules": "smart_construction_core", "lang": "en_US",
        })
        self.assertEqual(env.context, {"lang": "en_US"})
        self.assertEqual(su_env.context, {"lang": "en_US"})
        self.assertIsNone(cursor)

    def test_locked_database_normalization_keeps_router_registry_on_effective_db(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            pass

        router = _load_router(_FakeRequest(), Handler)
        boundary = _load_database_boundary()
        registry_calls = []
        router.odoo.registry = lambda db: registry_calls.append(db)

        for client_db in ("sc_prod", "r8_missing_database"):
            with self.subTest(client_db=client_db):
                params, target = boundary.normalize_database_params(
                    {"db": client_db, "database": client_db},
                    effective_db="test_db",
                    trusted_lock=True,
                )
                env, _su_env, cursor = router._build_envs(params, {})
                self.assertEqual(target, "test_db")
                self.assertEqual(params, {"db": "test_db", "database": "test_db"})
                self.assertEqual(env.cr.dbname, "test_db")
                self.assertIsNone(cursor)

        self.assertEqual(registry_calls, [])

    def test_dispatch_keeps_handler_payload_as_canonical_envelope(self):
        seen = {}

        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                seen["init_payload"] = kwargs.get("payload")
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                seen["run_payload"] = payload
                seen["ctx"] = ctx
                return {"ok": True}

        router = _load_router(_FakeRequest(), Handler)

        result = router._dispatch(
            "demo.intent",
            {"x": 1},
            {"trace": "t"},
            {"action_id": 41, "menu_id": 51},
        )

        expected = {
            "intent": "demo.intent",
            "params": {"x": 1},
            "context": {"trace": "t"},
            "meta": {"action_id": 41, "menu_id": 51},
        }
        self.assertEqual(result, {"ok": True})
        self.assertEqual(seen["init_payload"], expected)
        self.assertEqual(seen["run_payload"], expected)
        self.assertEqual(seen["ctx"], {"trace": "t"})

    def test_route_intent_payload_preserves_top_level_meta(self):
        seen = {}

        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                seen["init_payload"] = kwargs.get("payload")
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                seen["run_payload"] = payload
                return {"ok": True}

        router = _load_router(_FakeRequest(), Handler)
        payload = {
            "intent": "demo.intent",
            "params": {"x": 1},
            "context": {"trace": "t"},
            "meta": {"action_id": 41, "menu_id": 51},
        }

        result = router.route_intent_payload(payload, ctx=object())

        self.assertEqual(result, {"ok": True})
        self.assertEqual(seen["init_payload"], payload)
        self.assertEqual(seen["run_payload"], payload)

    def test_machine_credential_payload_cannot_select_another_registry(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            pass

        router = _load_router(_FakeRequest(), Handler)
        registry_calls = []
        router.odoo.registry = lambda db: registry_calls.append(db)

        env, _su_env, cursor = router._build_envs(
            {"db": "other_database"},
            {},
            intent="auth.machine.token",
        )

        self.assertEqual(env.cr.dbname, "test_db")
        self.assertIsNone(cursor)
        self.assertEqual(registry_calls, [])

    def test_extra_cursor_rolls_back_when_handler_returns_error_result(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                del payload, ctx
                return {"ok": False, "code": 400, "error": {"message": "bad"}}

        router = _load_router(_FakeRequest(), Handler)
        tracking_cr = _TrackingCursor()
        env = _FakeEnv()
        env.cr = tracking_cr
        env.registry = object()
        router._build_envs = lambda params, context, intent="": (env, object(), tracking_cr)

        result = router._dispatch("demo.intent", {"x": 1}, {})

        self.assertFalse(result["ok"])
        self.assertEqual(tracking_cr.commits, 0)
        self.assertEqual(tracking_cr.rollbacks, 1)
        self.assertEqual(tracking_cr.closed, 1)

    def test_extra_cursor_rolls_back_when_handler_returns_string_false_ok(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                del payload, ctx
                return {"ok": "false", "code": 400, "error": {"message": "bad"}}

        router = _load_router(_FakeRequest(), Handler)
        tracking_cr = _TrackingCursor()
        env = _FakeEnv()
        env.cr = tracking_cr
        env.registry = object()
        router._build_envs = lambda params, context, intent="": (env, object(), tracking_cr)

        result = router._dispatch("demo.intent", {"x": 1}, {})

        self.assertEqual(result["ok"], "false")
        self.assertEqual(tracking_cr.commits, 0)
        self.assertEqual(tracking_cr.rollbacks, 1)
        self.assertEqual(tracking_cr.closed, 1)

    def test_extra_cursor_rolls_back_when_handler_raises(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                del payload, ctx
                raise RuntimeError("boom")

        router = _load_router(_FakeRequest(), Handler)
        tracking_cr = _TrackingCursor()
        env = _FakeEnv()
        env.cr = tracking_cr
        env.registry = object()
        router._build_envs = lambda params, context, intent="": (env, object(), tracking_cr)

        with self.assertRaises(RuntimeError):
            router._dispatch("demo.intent", {"x": 1}, {})

        self.assertEqual(tracking_cr.commits, 0)
        self.assertEqual(tracking_cr.rollbacks, 1)
        self.assertEqual(tracking_cr.closed, 1)

    def test_extra_cursor_commits_when_handler_returns_success_result(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                self.registry = None
                self.cr = None
                self.uid = None

            def run(self, payload=None, ctx=None):
                del payload, ctx
                return {"ok": True}

        router = _load_router(_FakeRequest(), Handler)
        tracking_cr = _TrackingCursor()
        env = _FakeEnv()
        env.cr = tracking_cr
        env.registry = object()
        router._build_envs = lambda params, context, intent="": (env, object(), tracking_cr)

        result = router._dispatch("demo.intent", {"x": 1}, {})

        self.assertTrue(result["ok"])
        self.assertEqual(tracking_cr.commits, 1)
        self.assertEqual(tracking_cr.rollbacks, 0)
        self.assertEqual(tracking_cr.closed, 1)


    def test_extra_cursor_uses_the_same_http_outcome_for_all_result_shapes(self):
        from types import SimpleNamespace
        cases = [
            ({"ok": True, "code": 500}, False),
            ({"error": {"code": 403}}, False),
            (({}, 422), False),
            (SimpleNamespace(to_legacy_dict=lambda: {"ok": False, "code": 500}), False),
            (SimpleNamespace(status_code=503, headers={}, get_data=lambda: b"failed"), False),
            (SimpleNamespace(status_code=200, headers={}, get_data=lambda: b"ok"), True),
            (({}, 201), True),
        ]
        for returned, success in cases:
            with self.subTest(result=returned, success=success):
                class Handler:
                    INTENT_TYPE = "demo.intent"
                    def __init__(self, **kwargs):
                        pass
                    def run(self, **kwargs):
                        return returned
                router = _load_router(_FakeRequest(), Handler)
                cursor = _TrackingCursor()
                env = _FakeEnv()
                env.cr = cursor
                router._build_envs = lambda *a, **kw: (env, object(), cursor)
                self.assertIs(router._dispatch("demo.intent", {}, {}), returned)
                self.assertEqual((cursor.commits, cursor.rollbacks, cursor.closed), (int(success), int(not success), 1))

    def test_extra_cursor_commit_failure_cannot_return_success(self):
        class Handler:
            INTENT_TYPE = "demo.intent"
            def __init__(self, **kwargs):
                pass
            def run(self, **kwargs):
                return {"ok": True}

        class FailingCursor(_TrackingCursor):
            def commit(self):
                super().commit()
                raise RuntimeError("commit rejected")

        router = _load_router(_FakeRequest(), Handler)
        cursor = FailingCursor()
        env = _FakeEnv()
        env.cr = cursor
        router._build_envs = lambda params, context, intent="": (env, object(), cursor)
        with self.assertRaisesRegex(RuntimeError, "commit rejected"):
            router._dispatch("demo.intent", {}, {})
        self.assertEqual((cursor.commits, cursor.rollbacks, cursor.closed), (1, 1, 1))

    def test_alias_dispatch_uses_registered_canonical_identity(self):
        seen = []
        class Handler:
            INTENT_TYPE = "demo.canonical"
            def __init__(self, **kwargs):
                pass
            def run(self, payload=None, **kwargs):
                seen.append(payload["intent"])
                return {"ok": True}
        router = _load_router(_FakeRequest(), Handler)
        self.assertTrue(router._dispatch("demo.intent", {}, {})["ok"])
        self.assertEqual(seen, ["demo.canonical"])


class TestNestedIntentExecution(unittest.TestCase):
    def setUp(self):
        from contextlib import contextmanager
        from unittest.mock import Mock, patch
        events = self.events = []
        writes = self.writes = []
        class Cursor(_TrackingCursor):
            dbname = "test_db"
            @contextmanager
            def savepoint(self):
                before = list(writes)
                try:
                    yield
                except Exception:
                    writes[:] = before
                    events.append("savepoint_rollback")
                    raise
        class Env(_FakeEnv):
            def __call__(self, context=None, user=None):
                assert user is None, "nested calls must preserve actor identity"
                env = Env()
                env.cr = self.cr
                env.context = context
                return env
        class Child:
            INTENT_TYPE = "child.canonical"
            EXECUTION_POLICIES = ("write",)
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
            def run(child, **kwargs):
                events.append(("run", child.env.uid, child.env.context, child._execution_principal, kwargs))
                writes.append("child mutation")
                return self.result
        self.child = Child
        self.result = {"ok": True}
        self.router = _load_router(_FakeRequest(), Child)
        self.parent = types.SimpleNamespace(env=Env(), context={}, params={}, payload={}, request=object(), is_write=lambda: True)
        self.parent.env.cr = Cursor()
        permissions = types.ModuleType("odoo.addons.smart_core.security.intent_permission")
        permissions.check_intent_target_permission = self.target_gate = Mock(side_effect=lambda env, intent, params, **kwargs: events.append(("target", env.uid, intent, params)))
        credentials = types.ModuleType("odoo.addons.smart_core.security.credential_service")
        credentials.assert_principal_scope = self.principal_gate = Mock()
        exceptions = types.ModuleType("odoo.exceptions")
        exceptions.AccessError = PermissionError
        self.modules = patch.dict(sys.modules, {permissions.__name__: permissions, credentials.__name__: credentials, exceptions.__name__: exceptions})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_alias_uses_actor_native_gate_and_trusted_principal_without_commit(self):
        principal = {"trusted": True}
        self.parent._execution_principal = principal
        result = self.router.execute_nested_intent(self.parent, "demo.intent", payload={"params": {"id": 17}, "principal": {"forged": True}})
        self.assertTrue(result["ok"])
        self.assertEqual(self.events[0], ("target", 7, "child.canonical", {"id": 17}))
        self.assertIs(self.events[1][3], principal)
        self.assertEqual(self.events[1][4]["payload"]["intent"], "child.canonical")
        self.principal_gate.assert_called_once()
        self.assertIs(self.principal_gate.call_args.args[0], principal)
        self.assertEqual(self.parent.env.cr.commits, 0)
        self.assertEqual(self.parent.env.cr.closed, 0)

    def test_target_denial_precedes_child_body(self):
        self.target_gate.side_effect = PermissionError("record rule denied")
        with self.assertRaises(PermissionError):
            self.router.execute_nested_intent(self.parent, "demo.intent")
        self.assertEqual(self.writes, [])

    def test_machine_scope_denial_precedes_native_gate_and_child(self):
        self.parent._execution_principal = {"trusted": True}
        self.principal_gate.side_effect = PermissionError("scope denied")
        with self.assertRaises(PermissionError):
            self.router.execute_nested_intent(self.parent, "demo.intent")
        self.target_gate.assert_not_called()
        self.assertEqual(self.writes, [])

    def test_read_parent_cannot_escalate_to_declared_mutation(self):
        self.parent.is_write = lambda: False
        with self.assertRaisesRegex(PermissionError, "EFFECT_ESCALATION"):
            self.router.execute_nested_intent(self.parent, "demo.intent")
        self.target_gate.assert_not_called()

    def test_child_failure_rolls_back_only_its_savepoint(self):
        self.writes.append("parent mutation")
        self.result = {"ok": False, "error": {"code": "DENIED"}}
        result = self.router.execute_nested_intent(self.parent, "demo.intent")
        self.assertIs(result, self.result)
        self.assertEqual(self.writes, ["parent mutation"])
        self.assertEqual(self.parent.env.cr.rollbacks, 0)
        self.assertIn("savepoint_rollback", self.events)

    def test_child_exception_rolls_back_and_propagates(self):
        def run(child, **kwargs):
            self.writes.append("child mutation")
            raise ValueError("failed after write")
        self.child.run = run
        with self.assertRaisesRegex(ValueError, "failed after write"):
            self.router.execute_nested_intent(self.parent, "demo.intent")
        self.assertEqual(self.writes, [])

    def test_database_switch_and_unknown_intent_are_rejected(self):
        with self.assertRaisesRegex(PermissionError, "DATABASE_SWITCH"):
            self.router.execute_nested_intent(self.parent, "demo.intent", payload={"db": "other_db"})
        with self.assertRaises(self.router.UnknownIntentPolicyError):
            self.router.execute_nested_intent(self.parent, "uninstalled.intent")
        self.target_gate.assert_not_called()

    def test_child_cannot_erase_parent_preview_or_enable_modules(self):
        self.parent.context = {"preview_token": "parent-preview"}
        self.parent.params = {"business_config_preview_token": "param-preview"}
        self.router.execute_nested_intent(self.parent, "demo.intent", context={"preview_token": False, "sc.core.extension_modules": "uninstalled"})
        context = self.events[1][2]
        self.assertEqual(context["preview_token"], "parent-preview")
        self.assertEqual(context["business_config_preview_token"], "param-preview")
        self.assertNotIn("sc.core.extension_modules", context)


if __name__ == "__main__":
    unittest.main()
