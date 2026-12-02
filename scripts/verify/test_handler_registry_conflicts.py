from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
REGISTRY_PATH = ROOT / "addons/smart_core/core/handler_registry.py"


def _load_registry_module():
    package = "handler_registry_contract_test"
    core_package = "%s.core" % package
    sys.modules[package] = types.ModuleType(package)
    sys.modules[package].__path__ = []
    sys.modules[core_package] = types.ModuleType(core_package)
    sys.modules[core_package].__path__ = [str(REGISTRY_PATH.parent)]

    base_handler = types.ModuleType("%s.base_handler" % core_package)

    class BaseIntentHandler:
        INTENT_TYPE = "base.intent"
        ALIASES = ()

        def run(self, **kwargs):
            return kwargs

    base_handler.BaseIntentHandler = BaseIntentHandler
    sys.modules[base_handler.__name__] = base_handler

    handlers = types.ModuleType("%s.handlers" % package)
    handlers.__path__ = []
    sys.modules[handlers.__name__] = handlers

    name = "%s.handler_registry" % core_package
    spec = importlib.util.spec_from_file_location(name, REGISTRY_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module, BaseIntentHandler


class HandlerRegistryConflictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry_module, cls.base_handler = _load_registry_module()

    def _handler(self, name, intent, aliases=()):
        return type(
            name,
            (self.base_handler,),
            {"INTENT_TYPE": intent, "ALIASES": tuple(aliases), "EXECUTION_POLICIES": ("read",)},
        )

    def test_registration_rejects_run_override_before_publication(self):
        handler = self._handler("Override", "intent.override")
        handler.run = lambda self: True
        registry = {}
        with self.assertRaisesRegex(RuntimeError, "BaseIntentHandler.run"):
            self.registry_module.register_handler_declaration(registry, handler)
        self.assertEqual(registry, {})

    def test_declaration_registers_canonical_and_aliases(self):
        handler = self._handler("HandlerA", "intent.a", ("alias.a",))
        registry = {}
        intent, aliases = self.registry_module.register_handler_declaration(
            registry,
            handler,
            owner="module.a",
        )
        self.assertEqual(intent, "intent.a")
        self.assertEqual(aliases, ("alias.a",))
        self.assertIs(registry["intent.a"], handler)
        self.assertIs(registry["alias.a"], handler)

    def test_duplicate_canonical_owner_fails_closed(self):
        first = self._handler("HandlerA", "intent.a")
        second = self._handler("HandlerB", "intent.a")
        registry = {"intent.a": first}
        with self.assertRaisesRegex(
            self.registry_module.IntentRegistrationError,
            "intent registration conflict",
        ):
            self.registry_module.register_handler_declaration(registry, second)
        self.assertIs(registry["intent.a"], first)

    def test_alias_cannot_collide_with_foreign_canonical(self):
        first = self._handler("HandlerA", "intent.a")
        second = self._handler("HandlerB", "intent.b", ("intent.a",))
        registry = {"intent.a": first}
        with self.assertRaisesRegex(
            self.registry_module.IntentRegistrationError,
            "intent.a",
        ):
            self.registry_module.register_handler_declaration(registry, second)
        self.assertIs(registry["intent.a"], first)
        self.assertNotIn("intent.b", registry)

    def test_duplicate_alias_declaration_fails_closed(self):
        handler = self._handler("HandlerA", "intent.a", ("alias.a", "alias.a"))
        with self.assertRaises(self.registry_module.IntentRegistrationError):
            self.registry_module.register_handler_declaration({}, handler)

    def test_alias_cannot_equal_its_canonical_intent(self):
        handler = self._handler("HandlerA", "intent.a", ("intent.a",))
        with self.assertRaises(self.registry_module.IntentRegistrationError):
            self.registry_module.register_handler_declaration({}, handler)

    def test_repeated_same_owner_registration_is_idempotent(self):
        handler = self._handler("HandlerA", "intent.a", ("alias.a",))
        registry = {}
        self.registry_module.register_handler_declaration(registry, handler)
        self.registry_module.register_handler_declaration(registry, handler)
        self.assertIs(registry["intent.a"], handler)
        self.assertIs(registry["alias.a"], handler)


if __name__ == "__main__":
    unittest.main()
