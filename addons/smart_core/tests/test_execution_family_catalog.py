from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.core.execution_family import EXECUTION_FAMILIES
@tagged("post_install", "-at_install", "sc_gate", "extension_runtime_context")
class TestExecutionFamilyCatalog(TransactionCase):
    def test_authentication_effects_are_denied_before_preview_or_read_parent_execution(self):
        from odoo.exceptions import AccessError
        from odoo.addons.smart_core.core.intent_router import resolve_handler
        from odoo.addons.smart_core.handlers.user_view_preference import UserViewPreferenceGetHandler
        parent = UserViewPreferenceGetHandler(self.env)
        for name in ('login', 'auth.logout', 'auth.machine.token', 'auth.credential.list'):
            with self.subTest(intent=name):
                handler_cls = resolve_handler(name, self.env)
                self.assertTrue(handler_cls.execution_contract()['mutation_capable'])
                with patch.object(handler_cls, 'handle') as execute:
                    result = handler_cls(self.env, context={'preview_token': 'test-preview'}).run()
                    self.assertEqual(result['error']['code'], 'CONFIG_PREVIEW_READ_ONLY')
                    with self.assertRaisesRegex(AccessError, 'NESTED_INTENT_EFFECT_ESCALATION_DENIED'):
                        parent.execute_intent(name, payload={})
                    execute.assert_not_called()

    def _nested_actor(self):
        from odoo.addons.smart_core.handlers.api_data_write import ApiDataWriteHandler
        actor = self.env["res.users"].create({"name": "Nested intent actor", "login": "nested_intent_actor",
            "company_id": self.env.company.id, "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])]})
        return ApiDataWriteHandler(self.env(user=actor.id, su=False))

    def test_nested_installed_command_enforces_child_group_gate(self):
        from odoo.exceptions import AccessError
        parent = self._nested_actor()
        menu = self.env["ir.ui.menu"].create({"name": "Nested protected menu"})
        with self.assertRaises(AccessError):
            parent.execute_intent("ui.menu_config.menu.delete", payload={"menu_id": menu.id})
        self.assertTrue(menu.exists())

    def test_nested_installed_command_enforces_actor_record_rule_before_write(self):
        from odoo.exceptions import AccessError
        parent = self._nested_actor()
        subject = self.env["res.partner"].create({"name": "Nested protected subject"})
        self.env["ir.rule"].create({"name": "Deny nested subject write",
            "model_id": self.env["ir.model"]._get_id("res.partner"),
            "domain_force": "[('id', '!=', %s)]" % subject.id, "perm_write": True})
        with self.assertRaises(AccessError):
            parent.execute_intent("api.data.write", payload={"model": "res.partner", "id": subject.id,
                "vals": {"name": "Unauthorized mutation"}})
        self.assertEqual(subject.name, "Nested protected subject")

    def test_installed_aliases_match_http_and_direct_resolution(self):
        from odoo.addons.smart_core.core.extension_loader import handlers_for_env
        from odoo.addons.smart_core.core.intent_router import canonical_intent_name, resolve_handler

        registry = handlers_for_env(self.env)
        for alias, canonical in (
            ("bootstrap", "session.bootstrap"),
            ("app.init", "system.init"),
            ("auth.login", "login"),
        ):
            with self.subTest(alias=alias):
                self.assertEqual(canonical_intent_name(alias, self.env), canonical)
                self.assertIs(registry[alias], registry[canonical])
                self.assertIs(resolve_handler(alias, self.env), resolve_handler(canonical, self.env))
        self.assertNotIn("bootstrap", registry["system.init"].ALIASES)
        for operation in ("api.data.create", "api.data.write"):
            self.assertEqual(canonical_intent_name(operation, self.env), operation)
        self.assertIsNot(registry["api.data.create"], registry["api.data.write"])

    def test_every_installed_name_resolves_its_declared_canonical_owner(self):
        from odoo.addons.smart_core.core.extension_loader import handlers_for_env
        from odoo.addons.smart_core.core.handler_registry import declared_handler_names
        from odoo.addons.smart_core.core.intent_router import canonical_intent_name, resolve_handler

        registry = handlers_for_env(self.env)
        self.assertTrue(registry)
        for name, handler in registry.items():
            with self.subTest(name=name):
                self.assertIn(name, declared_handler_names(handler))
                self.assertIs(registry[handler.INTENT_TYPE], handler)
                self.assertEqual(canonical_intent_name(name, self.env), handler.INTENT_TYPE)
                self.assertIs(resolve_handler(name, self.env), handler)
                self.assertTrue(handler.execution_contract()["explicit"])
                self.assertEqual(handler.execution_contract()["execution_policies"], list(handler.__dict__["EXECUTION_POLICIES"]))
                for declared_name in declared_handler_names(handler):
                    self.assertIs(registry[declared_name], handler)

    def test_every_declared_handler_resolves_one_execution_contract(self):
        addons_root = Path(__file__).resolve().parents[2]
        handler_modules = []
        for handlers_dir in sorted(addons_root.glob("*/handlers")):
            package_name = "odoo.addons.%s.handlers" % handlers_dir.parent.name
            try:
                package = importlib.import_module(package_name)
            except ModuleNotFoundError:
                continue
            handler_modules.append(package)
            for module_info in pkgutil.walk_packages(
                package.__path__,
                prefix=package.__name__ + ".",
            ):
                module_name = module_info.name.rsplit(".", 1)[-1]
                if module_name.startswith(("_", "test_", "tests", "tmp_")):
                    continue
                handler_modules.append(importlib.import_module(module_info.name))

        handlers = {}
        for module in handler_modules:
            for _, candidate in inspect.getmembers(module, inspect.isclass):
                if candidate is BaseIntentHandler or not issubclass(candidate, BaseIntentHandler):
                    continue
                intent = str(getattr(candidate, "INTENT_TYPE", "") or "").strip()
                if not intent or intent == BaseIntentHandler.INTENT_TYPE:
                    continue
                handlers[candidate] = intent

        self.assertGreaterEqual(len(handlers), 100)
        families = set()
        for handler, intent in handlers.items():
            with self.subTest(intent=intent, handler=handler.__name__):
                contract = handler.execution_contract()
                families.add(contract["family"])
                self.assertIn(contract["family"], EXECUTION_FAMILIES)
                self.assertTrue(contract["explicit"])
                self.assertIn(
                    contract["transport"],
                    {"intent", "authentication", "platform_control"},
                )
                self.assertTrue(contract["native_permission_required"])
                self.assertTrue(contract["authority_sources"])
                source = handler.source_authority_contract()
                self.assertEqual(contract["source_kind"], source["kind"].strip())
                self.assertEqual(contract["authority_sources"], list(dict.fromkeys(
                    value.strip() for value in source["authorities"])))
                self.assertEqual(contract["mutation_capable"], any(
                    policy != "read" for policy in handler.EXECUTION_POLICIES))
                self.assertEqual(contract["result_contract"], "intent_envelope_v1")
        self.assertEqual(families, EXECUTION_FAMILIES)
