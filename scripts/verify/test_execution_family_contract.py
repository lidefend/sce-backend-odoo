from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SMART_CORE = ROOT / "addons/smart_core"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_modules():
    odoo = types.ModuleType("odoo")
    odoo.__path__ = []
    exceptions = types.ModuleType("odoo.exceptions")

    class MissingError(Exception):
        pass

    exceptions.MissingError = MissingError
    sys.modules["odoo"] = odoo
    sys.modules["odoo.exceptions"] = exceptions

    package = "execution_family_contract_test"
    core_package = "%s.core" % package
    utils_package = "%s.utils" % package
    for name, path in (
        (package, ROOT / "addons/smart_core"),
        (core_package, SMART_CORE / "core"),
        (utils_package, SMART_CORE / "utils"),
    ):
        module = types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module

    policy = _load_module(
        "%s.intent_operation_policy" % core_package,
        SMART_CORE / "core/intent_operation_policy.py",
    )
    proxy = _load_module(
        "%s.native_operation_proxy" % core_package,
        SMART_CORE / "core/native_operation_proxy.py",
    )
    boundaries = _load_module(
        "%s.backend_contract_boundaries" % utils_package,
        SMART_CORE / "utils/backend_contract_boundaries.py",
    )
    family = _load_module(
        "%s.execution_family" % core_package,
        SMART_CORE / "core/execution_family.py",
    )
    return policy, proxy, boundaries, family


class ExecutionFamilyContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy, cls.proxy, cls.boundaries, cls.family = _load_modules()

    def _handler(self, intent, **attrs):
        return type("Handler", (), {"INTENT_TYPE": intent, "EXECUTION_POLICIES": ("read",), "SOURCE_KIND": "test_projection", "SOURCE_AUTHORITIES": ("test.model",), **attrs})

    def test_every_supported_family_requires_and_preserves_explicit_declaration(self):
        for family in self.family.EXECUTION_FAMILIES:
            with self.subTest(family=family):
                contract = self.family.handler_execution_contract(self._handler(
                    "example.operation", EXECUTION_FAMILY=family,
                    SOURCE_AUTHORITIES=("odoo.orm", "ir.rule")))
                self.assertEqual(contract["family"], family)
                self.assertTrue(contract["explicit"])
                self.assertTrue(contract["native_permission_required"])
                self.assertEqual(contract["authority_sources"], ["odoo.orm", "ir.rule"])

    def test_name_source_and_retry_hints_cannot_replace_a_missing_declaration(self):
        for intent in ("project.summary", "api.data.create", "auth.machine.token", "system.init"):
            with self.subTest(intent=intent):
                with self.assertRaisesRegex(self.family.ExecutionFamilyError, "missing EXECUTION_FAMILY"):
                    self.family.resolve_execution_family(self._handler(
                        intent, SOURCE_KIND="readonly_projection", NON_IDEMPOTENT_ALLOWED="write"))

    def test_generic_operation_cannot_declare_itself_a_read_projection(self):
        for intent, expected in self.family.GENERIC_EXECUTION_FAMILIES.items():
            with self.subTest(intent=intent):
                with self.assertRaisesRegex(self.family.ExecutionFamilyError, "must use"):
                    self.family.resolve_execution_family(self._handler(
                        intent, EXECUTION_FAMILY=self.family.PROJECTION_READ))
                self.assertEqual(self.family.resolve_execution_family(self._handler(
                    intent, EXECUTION_FAMILY=expected)), expected)

    def test_non_projection_authority_cannot_claim_projection_family(self):
        with self.assertRaisesRegex(self.family.ExecutionFamilyError, "non-projection authority"):
            self.family.resolve_execution_family(self._handler(
                "project.operation", EXECUTION_FAMILY=self.family.PROJECTION_READ,
                SOURCE_AUTHORITY={"projection_only": False, "write_authority": "project.project"}))

    def test_shared_handler_base_can_own_the_family_declaration(self):
        parent = self._handler("base.intent", EXECUTION_FAMILY=self.family.CONFIGURATION_LIFECYCLE)
        child = type("ConfigurationHandler", (parent,), {"INTENT_TYPE": "config.describe", "EXECUTION_POLICIES": ("read",)})
        contract = self.family.handler_execution_contract(child)
        self.assertEqual(contract["family"], self.family.CONFIGURATION_LIFECYCLE)
        self.assertTrue(contract["explicit"])

    def test_model_authority_is_preserved_for_explicit_business_command(self):
        contract = self.family.handler_execution_contract(self._handler(
            "project.execution.advance", EXECUTION_FAMILY=self.family.NATIVE_BUSINESS_COMMAND, EXECUTION_POLICIES=("write",),
            SOURCE_AUTHORITY={"kind": "model_transition", "projection_only": False,
                              "authorities": ["project.project", "odoo.orm"]}))
        self.assertTrue(contract["mutation_capable"])
        self.assertEqual(contract["authority_sources"], ["project.project", "odoo.orm"])
        self.assertEqual(contract["source_kind"], "model_transition")

    def test_effects_do_not_follow_family_or_source_names(self):
        for family in self.family.EXECUTION_FAMILIES:
            with self.subTest(family=family):
                read = self._handler("example.read", EXECUTION_FAMILY=family)
                mutation = self._handler("example.read", EXECUTION_FAMILY=family,
                                         EXECUTION_POLICIES=("read_subject_mutation",))
                self.assertFalse(self.family.handler_execution_contract(read)["mutation_capable"])
                self.assertTrue(self.family.handler_execution_contract(mutation)["mutation_capable"])

    def test_source_factory_is_the_runtime_descriptor_authority(self):
        handler = self._handler("example.source", EXECUTION_FAMILY=self.family.PROJECTION_READ,
            SOURCE_KIND="obsolete_name", SOURCE_AUTHORITIES=("obsolete.model",),
            source_authority_contract=staticmethod(lambda: {"kind": "actual_projection", "authorities": ["actual.model"]}))
        contract = self.family.handler_execution_contract(handler)
        self.assertEqual(contract["source_kind"], "actual_projection")
        self.assertEqual(contract["authority_sources"], ["actual.model"])

    def test_missing_or_malformed_source_is_rejected(self):
        for source in (None, {"kind": "", "authorities": ["model"]},
                       {"kind": "projection", "authorities": "model"},
                       {"kind": "projection", "authorities": []}):
            handler = self._handler("example.invalid", EXECUTION_FAMILY=self.family.PROJECTION_READ,
                                   source_authority_contract=staticmethod(lambda source=source: source))
            with self.subTest(source=source), self.assertRaises(self.family.ExecutionFamilyError):
                self.family.handler_execution_contract(handler)

    def test_invalid_explicit_family_fails_closed(self):
        with self.assertRaisesRegex(self.family.ExecutionFamilyError, "unsupported"):
            self.family.resolve_execution_family(self._handler("project.special", EXECUTION_FAMILY="anything"))


if __name__ == "__main__":
    unittest.main()
