# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from unittest.mock import patch
from pathlib import Path


def _load_base_handler():
    root = Path(__file__).resolve().parents[1]
    base_path = root / "core" / "base_handler.py"
    policy_path = root / "core" / "intent_operation_policy.py"

    odoo_mod = types.ModuleType("odoo")
    api_mod = types.SimpleNamespace(Environment=lambda cr, uid, context: types.SimpleNamespace(cr=cr, uid=uid, context=context))
    odoo_mod.api = api_mod
    odoo_mod.SUPERUSER_ID = 1
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = Exception
    exc_mod.MissingError = Exception

    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    smart_core_mod.__path__ = [str(root)]
    core_mod.__path__ = [str(root / "core")]

    sys.modules.update(
        {
            "odoo": odoo_mod,
            "odoo.exceptions": exc_mod,
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.core": core_mod,
        }
    )

    policy_name = "odoo.addons.smart_core.core.intent_operation_policy"
    sys.modules.pop(policy_name, None)
    policy_spec = importlib.util.spec_from_file_location(policy_name, policy_path)
    policy_module = importlib.util.module_from_spec(policy_spec)
    sys.modules[policy_name] = policy_module
    policy_spec.loader.exec_module(policy_module)

    execution_family_name = "odoo.addons.smart_core.core.execution_family"
    execution_family_module = types.ModuleType(execution_family_name)
    def execution_contract(handler_cls):
        mutation_capable = bool(getattr(handler_cls, "STUB_MUTATION_CAPABLE", False))
        return {
            "family": "native_business_command" if mutation_capable else "projection_read",
            "explicit": False,
            "mutation_capable": mutation_capable,
            "transport": "intent",
            "source_kind": "",
            "authority_sources": ["odoo.env"],
            "result_contract": "intent_envelope_v1",
            "native_permission_required": True,
        }

    execution_family_module.handler_execution_contract = execution_contract
    sys.modules[execution_family_name] = execution_family_module

    base_name = "odoo.addons.smart_core.core.base_handler"
    sys.modules.pop(base_name, None)
    base_spec = importlib.util.spec_from_file_location(base_name, base_path)
    base_module = importlib.util.module_from_spec(base_spec)
    sys.modules[base_name] = base_module
    base_spec.loader.exec_module(base_module)
    return base_module


class _FakeEnv:
    cr = object()
    uid = 5
    context = {}

    class _User:
        def has_group(self, xmlid):
            return xmlid == "allowed.group"

    user = _User()


class TestBaseHandlerTypeError(unittest.TestCase):
    def setUp(self):
        self.base = _load_base_handler()

    def test_preview_rejects_writes_before_handler_or_group_bypass(self):
        for intent, params, non_idempotent in [
            ("api.data", {"op": "create"}, ""),
            ("api.data", {"op": "write"}, ""),
            ("api.data", {"op": "unlink"}, ""),
            ("file.upload", {}, ""),
            ("action.execute", {}, ""),
            ("custom.operation", {}, "mutation"),
        ]:
            with self.subTest(intent=intent, params=params):
                class Handler(self.base.BaseIntentHandler):
                    INTENT_TYPE = intent
                    EXECUTION_POLICIES = ('write',) if intent != 'read.intent' else ('read',)
                    NON_IDEMPOTENT_ALLOWED = non_idempotent
                    def handle(self):
                        self.fail_if_called = True
                        raise AssertionError("preview reached mutation")
                result = Handler(env=_FakeEnv()).run(payload={"intent": intent, "params": params}, ctx={"business_config_preview_token": "test"})
                self.assertEqual(result["error"]["code"], "CONFIG_PREVIEW_READ_ONLY")

    def test_preview_still_allows_read_handler(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "api.data"
            EXECUTION_POLICIES = ('read',)
            def handle(self):
                return {"ok": True}
        self.assertTrue(Handler(env=_FakeEnv()).run(payload={"params": {"op": "read", "preview_token": "test"}})["ok"])

    def test_projection_handler_can_use_superuser_metadata_environment(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "read.intent"
            EXECUTION_POLICIES = ('read',)

        handler = Handler(env=_FakeEnv())
        self.assertIs(handler.su_env, handler._su_env)

    def test_mutation_handler_cannot_access_superuser_environment(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "business.command"
            EXECUTION_POLICIES = ('write',)
            STUB_MUTATION_CAPABLE = True

        handler = Handler(env=_FakeEnv())
        with self.assertRaisesRegex(Exception, "SUPERUSER_ENV_NOT_AUTHORIZED_FOR_MUTATION"):
            _ = handler.su_env
        with self.assertRaisesRegex(Exception, "SUPERUSER_ENV_NOT_AUTHORIZED_FOR_MUTATION"):
            handler.su_env = object()

    def test_mutation_handler_metadata_environment_requires_explicit_read_only_declaration(self):
        class UndeclaredHandler(self.base.BaseIntentHandler):
            INTENT_TYPE = "business.command"
            EXECUTION_POLICIES = ('write',)
            STUB_MUTATION_CAPABLE = True

        class DeclaredHandler(self.base.BaseIntentHandler):
            INTENT_TYPE = "business.command"
            EXECUTION_POLICIES = ('write',)
            STUB_MUTATION_CAPABLE = True
            READ_ONLY_METADATA_ENV_ALLOWED = True

        with self.assertRaisesRegex(Exception, "READ_ONLY_METADATA_ENV_NOT_DECLARED"):
            _ = UndeclaredHandler(env=_FakeEnv()).metadata_env
        declared = DeclaredHandler(env=_FakeEnv())
        self.assertIs(declared.metadata_env, declared._su_env)

    def test_internal_type_error_is_not_swallowed_by_signature_fallback(self):
        calls = []
        base_cls = self.base.BaseIntentHandler

        class Handler(base_cls):
            INTENT_TYPE = "read.intent"
            EXECUTION_POLICIES = ('read',)

            def handle(self, payload=None, ctx=None):
                calls.append((payload, ctx))
                raise TypeError("business type error")

        handler = Handler(env=_FakeEnv())

        with self.assertRaises(TypeError) as raised:
            handler.run(payload={"params": {"x": 1}}, ctx={"trace": "t"})

        self.assertEqual(str(raised.exception), "business type error")
        self.assertEqual(len(calls), 1)

    def test_legacy_params_context_signature_still_receives_mapped_arguments(self):
        base_cls = self.base.BaseIntentHandler

        class Handler(base_cls):
            INTENT_TYPE = "read.intent"
            EXECUTION_POLICIES = ('read',)

            def handle(self, params, context):
                return {"params": params, "context": context}

        handler = Handler(env=_FakeEnv())

        result = handler.run(payload={"params": {"x": 1}}, ctx={"trace": "t"})

        self.assertEqual(result["params"], {"x": 1})
        self.assertEqual(result["context"], {"trace": "t"})

    def test_payload_cannot_change_selected_handler_operation(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "api.data.write"
            EXECUTION_POLICIES = ('write',)
            REQUIRED_GROUPS = ["allowed.group"]

            def handle(self):
                raise AssertionError("mismatched identity reached business execution")

        handler = Handler(env=_FakeEnv())
        for claimed in ("api.data.create", "api.data", "read.intent"):
            with self.subTest(claimed=claimed):
                result = handler.run(payload={"intent": claimed, "params": {}})
                self.assertEqual(result["error"]["code"], "INTENT_IDENTITY_MISMATCH")
                self.assertTrue(handler.is_write())

    def test_declared_alias_cannot_downgrade_preview_write_protection(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "api.data.write"
            EXECUTION_POLICIES = ('write',)
            ALIASES = ["legacy.record"]

            def handle(self):
                raise AssertionError("alias reached mutation in preview")

        original = {"intent": "legacy.record", "params": {}}
        handler = Handler(env=_FakeEnv())
        result = handler.run(payload=original, ctx={"preview_token": "test"})
        self.assertEqual(result["error"]["code"], "CONFIG_PREVIEW_READ_ONLY")
        self.assertEqual(handler.payload["intent"], "api.data.write")
        self.assertEqual(original["intent"], "legacy.record")

    def test_required_groups_allow_any_declared_group(self):
        base_cls = self.base.BaseIntentHandler

        class Handler(base_cls):
            INTENT_TYPE = "api.data.write"
            EXECUTION_POLICIES = ('write',)
            REQUIRED_GROUPS = ["missing.group", "allowed.group"]

            def handle(self):
                return {"ok": True}

        handler = Handler(env=_FakeEnv())

        result = handler.run(payload={"intent": "api.data.write", "params": {"model": "x.model"}})

        self.assertEqual(result, {"ok": True})

    def test_declared_read_groups_are_enforced_before_body(self):
        for intent in ("read.intent", "api.data.write"):
            class Handler(self.base.BaseIntentHandler):
                INTENT_TYPE = intent
                EXECUTION_POLICIES = ('write',) if intent != 'read.intent' else ('read',)
                REQUIRED_GROUPS = ["missing.group"]
                def handle(self):
                    raise AssertionError("unauthorized handler body reached")
            with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
                Handler(env=_FakeEnv()).run()

    def test_group_projection_matches_execution_for_partial_membership_and_denial(self):
        registry = types.ModuleType("odoo.addons.smart_core.core.handler_registry")
        class Allowed(self.base.BaseIntentHandler):
            INTENT_TYPE = "read.allowed"
            EXECUTION_POLICIES = ('read',)
            REQUIRED_GROUPS = ["missing.group", "allowed.group"]
            ALIASES = ["read.alias"]
            def handle(self):
                return True
        class Denied(Allowed):
            INTENT_TYPE = "read.denied"
            EXECUTION_POLICIES = ('read',)
            REQUIRED_GROUPS = ["missing.group"]
            ALIASES = []
        class ConfigAllowed(self.base.BaseIntentHandler):
            INTENT_TYPE = "ui.business_config.contract.save"
            EXECUTION_POLICIES = ('write',)
            REQUIRED_GROUPS = ["missing.group"]
            def handle(self):
                return True
        registry.HANDLER_REGISTRY = {
            "read.allowed": Allowed,
            "read.denied": Denied,
            "ui.business_config.contract.save": ConfigAllowed,
        }
        name = "odoo.addons.smart_core.core.intent_surface_builder"
        spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / "core/intent_surface_builder.py")
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"odoo.addons.smart_core.core.handler_registry": registry}):
            spec.loader.exec_module(module)
        module.registered_handlers = lambda env: registry.HANDLER_REGISTRY
        visible, metadata = module.IntentSurfaceBuilder().collect(_FakeEnv(), _FakeEnv.user)
        self.assertEqual(visible, ["read.allowed"])
        self.assertEqual(metadata["read.allowed"]["aliases"], ["read.alias"])
        self.assertTrue(Allowed(env=_FakeEnv()).run())
        with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
            Denied(env=_FakeEnv()).run()
        policy = sys.modules["odoo.addons.smart_core.security.intent_authorization"]
        with patch.object(policy, "registered_handlers", return_value=registry.HANDLER_REGISTRY):
            self.assertTrue(policy.authorize_intent(_FakeEnv(), "read.allowed", {})["allowed"])
            with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
                policy.authorize_intent(_FakeEnv(), "read.denied", {})
        with patch.object(policy, "user_is_tenant_config_admin", return_value=True):
            visible, _ = module.IntentSurfaceBuilder().collect(_FakeEnv(), _FakeEnv.user)
            self.assertEqual(visible, ["read.allowed", "ui.business_config.contract.save"])
            with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
                Denied(env=_FakeEnv()).run()
            self.assertTrue(ConfigAllowed(env=_FakeEnv()).run())

    def test_platform_control_admin_opt_in_uses_existing_platform_identity(self):
        policy = sys.modules["odoo.addons.smart_core.security.intent_authorization"]

        class PlatformAction(self.base.BaseIntentHandler):
            INTENT_TYPE = "execute_button"
            EXECUTION_POLICIES = ('write',)
            REQUIRED_GROUPS = ["missing.group"]
            PLATFORM_CONTROL_ADMIN_ALLOWED = True

            def handle(self):
                return True

        with patch.object(
            policy,
            "user_is_platform_control_admin",
            return_value=True,
        ):
            decision = policy.handler_group_decision(
                _FakeEnv(),
                _FakeEnv.user,
                PlatformAction,
            )
            self.assertTrue(decision["allowed"])
            self.assertTrue(decision["platform_control_admin"])
            self.assertTrue(PlatformAction(env=_FakeEnv()).run())

        with patch.object(
            policy,
            "user_is_platform_control_admin",
            return_value=False,
        ):
            decision = policy.handler_group_decision(
                _FakeEnv(),
                _FakeEnv.user,
                PlatformAction,
            )
            self.assertFalse(decision["allowed"])
            with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
                PlatformAction(env=_FakeEnv()).run()

    def test_group_gate_runs_once_per_execution_and_does_not_cache_allow(self):
        calls = []
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "api.data.write"
            EXECUTION_POLICIES = ('write',)
            REQUIRED_GROUPS = ["allowed.group"]
            def handle(self):
                calls.append("executed")
                return True
        handler = Handler(env=_FakeEnv())
        with patch.object(self.base, "authorize_handler", wraps=self.base.authorize_handler) as gate:
            self.assertTrue(handler.run())
            gate.assert_called_once()
            with patch.object(handler.env.user, "has_group", return_value=False):
                with self.assertRaisesRegex(Exception, "PERMISSION_DENIED"):
                    handler.run(payload={"params": {}, "context": {"authorized": True}})
            self.assertEqual(gate.call_count, 2)
        self.assertEqual(calls, ["executed"])

    def test_missing_write_declaration_remains_denied(self):
        class Handler(self.base.BaseIntentHandler):
            INTENT_TYPE = "api.data.write"
            EXECUTION_POLICIES = ('write',)
            def handle(self):
                raise AssertionError("undeclared write reached")
        with self.assertRaisesRegex(Exception, "REQUIRED_GROUPS"):
            Handler(env=_FakeEnv()).run()

    def test_var_keyword_handler_receives_runtime_mapping(self):
        base_cls = self.base.BaseIntentHandler

        class Handler(base_cls):
            INTENT_TYPE = "read.intent"
            EXECUTION_POLICIES = ('read',)

            def handle(self, **kwargs):
                return kwargs

        handler = Handler(env=_FakeEnv(), request="request-obj")

        result = handler.run(payload={"intent": "read.intent", "params": {"x": 1}}, ctx={"trace": "t"})

        self.assertEqual(result["payload"], {"intent": "read.intent", "params": {"x": 1}})
        self.assertEqual(result["params"], {"x": 1})
        self.assertEqual(result["ctx"], {"trace": "t"})
        self.assertIs(result["env"], handler.env)
        self.assertEqual(result["request"], "request-obj")


if __name__ == "__main__":
    unittest.main()
