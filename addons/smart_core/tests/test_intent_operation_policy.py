"""Execution policies bind selected handlers and their real parameter protocols."""
import ast
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class TestIntentOperationPolicy(unittest.TestCase):
    def setUp(self):
        name = "policy_test.intent_operation_policy"
        spec = importlib.util.spec_from_file_location(name, ROOT / "core/intent_operation_policy.py")
        self.policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.policy)
        package = types.ModuleType("policy_test")
        package.__path__ = []
        loader = types.ModuleType("policy_test.extension_loader")
        loader.handlers_for_env = lambda env: env["handlers"]
        self.modules = patch.dict(sys.modules, {"policy_test": package, "policy_test.extension_loader": loader})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def handler(self, *policies, **attributes):
        return type("SelectedHandler", (), {"EXECUTION_POLICIES": policies, **attributes})

    def source_handler(self, filename, class_name):
        """Execute exact declaration/resolver AST, excluding unrelated Odoo code."""
        tree = ast.parse((ROOT / "handlers" / filename).read_text())
        original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
        body = [n for n in original.body if
                (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "EXECUTION_POLICIES" for t in n.targets))
                or (isinstance(n, ast.FunctionDef) and n.name in {"execution_policy_for", "operation_for_params", "machine_access_for", "bootstrap_requested", "_collect_params"})]
        helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"_to_bool", "_is_empty_param"}]
        cls = ast.ClassDef(name=class_name, bases=[], keywords=[], body=body, decorator_list=[])
        module = ast.fix_missing_locations(ast.Module(body=helpers + [cls], type_ignores=[]))
        namespace = {"Any": object, "Dict": dict, "ExecutionPolicyParameterError": self.policy.ExecutionPolicyParameterError,
                     "LEGACY_FILE_URL_PREFIX": "legacy-file://", "LEGACY_FILE_ID_URL_PREFIX": "legacy-file-id://"}
        exec(compile(module, str(ROOT / "handlers" / filename), "exec"), namespace)
        return namespace[class_name]

    def test_api_execution_cannot_replace_admitted_operation_from_envelope(self):
        cls = self.source_handler("api_data.py", "ApiDataHandler")
        handler = cls()
        for params in ({"op": "read"}, {"args": {"op": "read"}}, {}):
            handler.params = params
            handler.payload = {"params": params, "op": "write"}
            collected = handler._collect_params({"op": "create"})
            self.assertEqual(cls.execution_policy_for(collected), cls.execution_policy_for(params))
            self.assertEqual(cls.execution_policy_for(collected), "read")

    def test_missing_invalid_or_inherited_declarations_fail_closed(self):
        parent = self.handler("read")
        for cls in (type("Missing", (), {}), type("Inherited", (parent,), {}), self.handler(), self.handler("unknown"), self.handler("read", "read")):
            with self.subTest(cls=cls), self.assertRaises(self.policy.ExecutionPolicyDeclarationError):
                self.policy.policy_for_handler(cls)

    def test_dynamic_policy_requires_owned_resolver_and_closed_result(self):
        with self.assertRaises(self.policy.ExecutionPolicyDeclarationError):
            self.policy.policy_for_handler(self.handler("read", "write"))
        cls = self.handler("read", "write", execution_policy_for=classmethod(lambda cls, params: "unlink"))
        with self.assertRaises(self.policy.ExecutionPolicyDeclarationError):
            self.policy.policy_for_handler(cls)

    def test_installed_alias_resolves_same_handler_policy(self):
        cls = self.handler("write")
        env = {"handlers": {"unexpected.enter": cls, "legacy.alias": cls}}
        for name in env["handlers"]:
            self.assertEqual(self.policy.access_mode_for_intent(name, {"op": "read"}, env=env), "write")
        with self.assertRaises(self.policy.UnknownIntentPolicyError):
            self.policy.access_mode_for_intent("uninstalled.create", {}, env=env)

    def test_names_family_and_replay_reason_are_not_execution_authority(self):
        cls = self.handler("read", EXECUTION_FAMILY="configuration_lifecycle", NON_IDEMPOTENT_ALLOWED="some replay rationale")
        self.assertFalse(self.policy.is_write_intent("misleading.create", {}, handler_cls=cls))
        with self.assertRaises(self.policy.ExecutionPolicyDeclarationError):
            self.policy.is_write_intent("api.data.write", {})

    def test_unrelated_payload_operation_cannot_downgrade_fixed_commands(self):
        for value in ("create", "write", "unlink"):
            cls = self.handler(value)
            for params in ({"op": "read"}, {"params": {"op": "read"}}, {"payload": {"op": "list"}}):
                self.assertTrue(self.policy.is_write_intent("command.enter", params, handler_cls=cls))
                error = self.policy.preview_write_error("command.enter", params, {"preview_token": "preview"}, handler_cls=cls)
                self.assertEqual(error["error"]["code"], "CONFIG_PREVIEW_READ_ONLY")

    def test_real_api_data_decoder_matches_machine_admission(self):
        cls = self.source_handler("api_data.py", "ApiDataHandler")
        for operation in ("list", "read", "default_get", "defaults", "count", "search_count", "export_csv", "create", "write"):
            mode = operation if operation in {"create", "write"} else "read"
            for params in ({"op": operation}, {"args": {"op": operation}}):
                self.assertEqual(self.policy.policy_for_handler(cls, params)["model_access"], mode)
                self.assertEqual(cls.machine_access_for(params), "read" if mode == "read" else "write")
        self.assertEqual(self.policy.policy_for_handler(cls, {"op": "read", "args": {"op": "write"}})["model_access"], "read")
        for operation in ("batch", "delete", "unknown"):
            with self.assertRaises(self.policy.ExecutionPolicyParameterError) as raised:
                self.policy.policy_for_handler(cls, {"op": operation})
            self.assertEqual(raised.exception.http_status, 400)
            self.assertEqual(cls.machine_access_for({"op": operation}), "deny")

    def test_real_batch_action_does_not_invent_unlink_authority(self):
        cls = self.source_handler("api_data_batch.py", "ApiDataBatchHandler")
        for action in ("archive", "activate", "assign", "delete"):
            self.assertEqual(self.policy.policy_for_handler(cls, {"action": action, "vals": {"name": "x"}})["model_access"], "write")

    def test_menu_versions_bootstrap_is_a_declared_mutation(self):
        cls = self.source_handler("menu_configuration.py", "MenuConfigurationVersionsHandler")
        self.assertFalse(self.policy.policy_for_handler(cls, {})["mutates"])
        for key in ("allow_bootstrap", "allowBootstrap", "bootstrap"):
            self.assertTrue(self.policy.policy_for_handler(cls, {key: True})["mutates"])
            self.assertFalse(self.policy.policy_for_handler(cls, {key: "false"})["mutates"])

    def test_change_set_resume_is_read_but_fresh_can_create(self):
        cls = self.source_handler("business_config_change_set.py", "BusinessConfigChangeSetOpenHandler")
        self.assertFalse(self.policy.policy_for_handler(cls, {"resume_only": True})["mutates"])
        self.assertTrue(self.policy.policy_for_handler(cls, {"resume_only": True, "fresh": True})["mutates"])

    def test_file_materialization_is_separate_from_subject_read_permission(self):
        cls = self.source_handler("file_download.py", "FileDownloadHandler")
        self.assertFalse(self.policy.policy_for_handler(cls, {"id": 1})["mutates"])
        self.assertFalse(self.policy.policy_for_handler(cls, {"name": "existing.pdf"})["mutates"])
        policy = self.policy.policy_for_handler(cls, {"model": "res.partner", "res_id": 7})
        self.assertTrue(policy["mutates"])
        self.assertEqual(policy["model_access"], "read")

    def test_unknown_native_operation_is_not_silently_read(self):
        with self.assertRaises(self.policy.ExecutionPolicyParameterError):
            self.policy.access_mode_for_operation("unknown")


if __name__ == "__main__":
    unittest.main()
