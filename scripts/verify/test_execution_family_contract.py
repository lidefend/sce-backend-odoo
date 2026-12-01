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
        return type("Handler", (), {"INTENT_TYPE": intent, **attrs})

    def test_generic_surface_has_one_family_per_closed_intent(self):
        self.assertEqual(
            self.family.resolve_execution_family(
                self._handler("api.data.create", SOURCE_KIND="odoo_orm_write_proxy")
            ),
            self.family.NATIVE_CRUD,
        )
        self.assertEqual(
            self.family.resolve_execution_family(
                self._handler("execute_button", SOURCE_KIND="odoo_model_button_proxy")
            ),
            self.family.NATIVE_BUSINESS_COMMAND,
        )

    def test_configuration_contract_wins_before_write_token_inference(self):
        intent = self.boundaries.BUSINESS_CONFIG_INTENTS["contract_publish"]
        self.assertEqual(
            self.family.resolve_execution_family(self._handler(intent)),
            self.family.CONFIGURATION_LIFECYCLE,
        )

    def test_authentication_collaboration_and_file_families_are_distinct(self):
        cases = (
            ("auth.machine.token", {}, self.family.AUTHENTICATION),
            ("chatter.post", {"SOURCE_KIND": "odoo_collaboration_message_write_proxy"},
             self.family.COLLABORATION_COMMAND),
            ("file.upload", {"SOURCE_KIND": "odoo_attachment_upload_proxy"},
             self.family.FILE_TRANSPORT),
        )
        for intent, attrs, expected in cases:
            with self.subTest(intent=intent):
                self.assertEqual(
                    self.family.resolve_execution_family(self._handler(intent, **attrs)),
                    expected,
                )

    def test_platform_operation_is_not_treated_as_tenant_business_command(self):
        self.assertEqual(
            self.family.resolve_execution_family(
                self._handler("release.operator.promote", NON_IDEMPOTENT_ALLOWED="state write")
            ),
            self.family.PLATFORM_OPERATION,
        )

    def test_model_owned_source_authority_resolves_to_business_command(self):
        handler = self._handler(
            "project.execution.advance",
            SOURCE_AUTHORITY={
                "kind": "project_execution_odoo_model_transition_proxy",
                "projection_only": False,
                "write_authority": "project.project",
                "authorities": ["project.project", "odoo.orm"],
            },
        )
        contract = self.family.handler_execution_contract(handler)
        self.assertEqual(contract["family"], self.family.NATIVE_BUSINESS_COMMAND)
        self.assertTrue(contract["mutation_capable"])
        self.assertEqual(contract["transport"], "intent")
        self.assertEqual(contract["authority_sources"], ["project.project", "odoo.orm"])

    def test_projection_kind_stays_read_only(self):
        contract = self.family.handler_execution_contract(
            self._handler(
                "system.init",
                SOURCE_KIND="odoo_native_startup_surface_projection",
            )
        )
        self.assertEqual(contract["family"], self.family.PROJECTION_READ)
        self.assertFalse(contract["mutation_capable"])
        self.assertTrue(contract["native_permission_required"])

    def test_non_idempotent_declaration_marks_business_command(self):
        self.assertEqual(
            self.family.resolve_execution_family(
                self._handler("project.custom.action", NON_IDEMPOTENT_ALLOWED="state write")
            ),
            self.family.NATIVE_BUSINESS_COMMAND,
        )

    def test_unknown_intent_without_command_facts_is_projection(self):
        self.assertEqual(
            self.family.resolve_execution_family(self._handler("project.summary")),
            self.family.PROJECTION_READ,
        )

    def test_explicit_family_wins_and_is_auditable(self):
        contract = self.family.handler_execution_contract(
            self._handler(
                "project.special",
                EXECUTION_FAMILY=self.family.PLATFORM_OPERATION,
                SOURCE_KIND="project_special_projection",
            )
        )
        self.assertEqual(contract["family"], self.family.PLATFORM_OPERATION)
        self.assertTrue(contract["explicit"])
        self.assertEqual(contract["transport"], "platform_control")

    def test_invalid_explicit_family_fails_closed(self):
        with self.assertRaisesRegex(self.family.ExecutionFamilyError, "unsupported"):
            self.family.resolve_execution_family(
                self._handler("project.special", EXECUTION_FAMILY="anything")
            )


if __name__ == "__main__":
    unittest.main()
