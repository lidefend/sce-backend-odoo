# -*- coding: utf-8 -*-
import ast
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock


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

    module_name = "odoo.addons.smart_core.handlers.chatter_followers"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "chatter_followers.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestChatterFollowerBoundaries(unittest.TestCase):
    def test_invalid_update_action_fails_before_environment_access(self):
        module = _load_handler()
        result = module.ChatterFollowersUpdateHandler(env={}, params={"action": "replace"}).handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "action 无效")

    def test_invalid_record_id_fails_closed(self):
        module = _load_handler()
        result = module.ChatterFollowersListHandler(
            env={"x.model": object()}, params={"model": "x.model", "res_id": "bad"}
        ).handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "res_id 无效")

    def test_missing_model_and_record_fail_closed(self):
        module = _load_handler()
        result = module.ChatterFollowersListHandler(env={}, params={}).handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "缺少参数 model/res_id")

    def test_source_authority_declares_projection_and_current_user_write_proxy(self):
        module = _load_handler()
        read_contract = module.ChatterFollowersListHandler.source_authority_contract()
        write_contract = module.ChatterFollowersUpdateHandler.source_authority_contract()
        self.assertTrue(read_contract["projection_only"])
        self.assertFalse(read_contract["write_proxy"])
        self.assertFalse(write_contract["projection_only"])
        self.assertTrue(write_contract["write_proxy"])
        self.assertIn("mail.followers", write_contract["authorities"])

    @staticmethod
    def _follower_target():
        Model = MagicMock()
        record = Model.browse.return_value.exists.return_value
        record.id = 9
        record._name = "x.model"
        record._fields = {"message_follower_ids": object()}
        env = MagicMock()
        env.__contains__.return_value = True
        env.__getitem__.return_value = Model
        env.user.partner_id.id = 4
        return env, Model, record

    def test_scope_allows_archived_follower_reads_without_advertising_updates(self):
        module = _load_handler()
        env, Model, record = self._follower_target()
        read_scope_model = Model.with_context.return_value
        partners = record.message_partner_ids.exists.return_value
        partners.__iter__.return_value = iter(())
        context = {"company_id": 7}

        def check_scope(model, record_id, params, request_context):
            self.assertEqual((record_id, request_context), (9, context))
            return model is read_scope_model, {"applied": True}

        module.record_in_business_scope = check_scope
        params = {"model": "x.model", "res_id": 9}
        result = module.ChatterFollowersListHandler(env, params, context).handle()
        self.assertIsInstance(result, tuple, result)
        self.assertEqual(result[0]["items"], [])
        self.assertFalse(result[0]["can_follow"])
        self.assertFalse(result[0]["can_unfollow"])
        Model.with_context.assert_called_once_with(active_test=False)
        record.check_access_rule.assert_called_once_with("read")
        partners.check_access_rule.assert_called_once_with("read")

        Model.with_context.reset_mock()
        update = module.ChatterFollowersUpdateHandler(
            env, {**params, "action": "follow"}, context,
        ).handle()
        self.assertEqual(update["code"], 403)
        Model.with_context.assert_not_called()
        record.message_subscribe.assert_not_called()

    def test_active_target_preserves_follower_projection_and_update(self):
        module = _load_handler()
        env, Model, record = self._follower_target()
        partner = types.SimpleNamespace(id=5, display_name="Synthetic follower", email="fixture@example.test")
        record.message_partner_ids.exists.return_value.__iter__.return_value = [partner]
        params = {"model": "x.model", "res_id": 9}

        result, _meta = module.ChatterFollowersListHandler(env, params).handle()
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["items"][0]["partner_id"], partner.id)
        self.assertTrue(result["can_follow"])
        self.assertFalse(result["can_unfollow"])
        result, _meta = module.ChatterFollowersUpdateHandler(
            env, {**params, "action": "follow"},
        ).handle()
        self.assertTrue(result["result"]["is_following"])
        record.message_subscribe.assert_called_once_with(partner_ids=[4])
        Model.with_context.assert_not_called()

    def test_archived_follower_lookup_preserves_company_and_native_read_boundary(self):
        module = _load_handler()
        params = {"model": "x.model", "res_id": 9}
        for denial in ("company_scope", "read_acl", "read_rule", "partner_rule"):
            with self.subTest(denial=denial):
                env, Model, record = self._follower_target()
                context = {"company_id": 7}
                module.record_in_business_scope = lambda model, *_: (
                    denial != "company_scope" and model is Model.with_context.return_value,
                    {"applied": True},
                )
                if denial == "read_acl":
                    Model.check_access_rights.side_effect = module.AccessError("read ACL")
                elif denial == "read_rule":
                    record.check_access_rule.side_effect = module.AccessError("read rule")
                elif denial == "partner_rule":
                    record.message_partner_ids.exists.return_value.check_access_rule.side_effect = module.AccessError(
                        "partner rule",
                    )
                result = module.ChatterFollowersListHandler(env, params, context).handle()
                self.assertEqual(result["code"], 403)
                if denial in {"company_scope", "read_acl", "read_rule"}:
                    record.message_partner_ids.exists.assert_not_called()

    def test_normalized_contract_carrier_preserves_follower_capability(self):
        root = Path(__file__).resolve().parents[1]
        assembler = (root / "core" / "unified_page_contract_v2_assembler.py").read_text(encoding="utf-8")
        validator = next(
            node for node in ast.parse(assembler).body
            if isinstance(node, ast.FunctionDef) and node.name == "_validate_collaboration_contract"
        )
        follower_validations = [
            node for node in ast.walk(validator)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "_validate_collaboration_followers"
        ]
        self.assertEqual(len(follower_validations), 1)
        self.assertEqual(ast.unparse(follower_validations[0].args[0]), "collaboration.get('followers')")


if __name__ == "__main__":
    unittest.main()
