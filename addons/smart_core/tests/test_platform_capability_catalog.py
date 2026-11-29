#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]


def _load_package():
    package_name = "platform_capability_catalog_test"
    package = types.ModuleType(package_name)
    package.__path__ = [str(ROOT / "core")]
    sys.modules[package_name] = package
    return package_name


def _load_contract(package_name: str):
    name = package_name + ".platform_duty_contract"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, ROOT / "core" / "platform_duty_contract.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader
    spec.loader.exec_module(module)
    return module


def _load_catalog(package_name: str):
    _load_contract(package_name)
    name = package_name + ".platform_capability_catalog"
    sys.modules.pop(name, None)
    spec = importlib.util.spec_from_file_location(name, ROOT / "core" / "platform_capability_catalog.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader
    spec.loader.exec_module(module)
    return module


catalog_contract = _load_catalog(_load_package())


def _load_handler():
    package_names = (
        "odoo",
        "odoo.addons",
        "odoo.addons.smart_core",
        "odoo.addons.smart_core.core",
        "odoo.addons.smart_core.handlers",
        "odoo.addons.smart_core.security",
    )
    stubs = {}
    for package_name in package_names:
        package = types.ModuleType(package_name)
        package.__path__ = []
        stubs[package_name] = package

    class AccessError(Exception):
        pass

    class BaseIntentHandler:
        def __init__(self, env=None):
            self.env = env

    exceptions = types.ModuleType("odoo.exceptions")
    exceptions.AccessError = AccessError
    stubs["odoo.exceptions"] = exceptions

    base_handler = types.ModuleType(
        "odoo.addons.smart_core.core.base_handler"
    )
    base_handler.BaseIntentHandler = BaseIntentHandler
    stubs["odoo.addons.smart_core.core.base_handler"] = base_handler

    catalog_builder = types.ModuleType(
        "odoo.addons.smart_core.core.platform_capability_catalog"
    )

    def build_platform_capability_catalog(
        *, is_platform_control_admin, namespace_id=None, is_support=False
    ):
        return {
            "audiences": ["platform_admin"] if is_platform_control_admin else [],
            "capabilities": [],
            "namespace_id": namespace_id,
            "is_support": is_support,
        }

    catalog_builder.build_platform_capability_catalog = (
        build_platform_capability_catalog
    )
    stubs["odoo.addons.smart_core.core.platform_capability_catalog"] = (
        catalog_builder
    )

    platform_admin = types.ModuleType(
        "odoo.addons.smart_core.security.platform_admin"
    )
    platform_admin.platform_control_scope = (
        lambda user, env=None: dict(user.authorization_scope)
    )
    stubs["odoo.addons.smart_core.security.platform_admin"] = platform_admin

    with mock.patch.dict(sys.modules, stubs):
        spec = importlib.util.spec_from_file_location(
            "platform_capability_catalog_handler_test",
            ROOT / "handlers" / "platform_capability_catalog.py",
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader
        spec.loader.exec_module(module)
    return module, AccessError


handler_contract, HandlerAccessError = _load_handler()


class _User:
    def __init__(self, authorization_scope):
        self.authorization_scope = authorization_scope


class _Env:
    def __init__(self, authorization_scope):
        self.user = _User(authorization_scope)


class PlatformCapabilityCatalogTests(unittest.TestCase):
    def test_platform_catalog_comes_from_p0_duties_only(self):
        result = catalog_contract.build_platform_capability_catalog(
            is_platform_control_admin=True,
            namespace_id="ns_000000000001",
        )
        self.assertEqual(result["audiences"], ["platform_admin"])
        self.assertTrue(result["capabilities"])
        self.assertTrue(all(row["key"].startswith("platform.") for row in result["capabilities"]))
        self.assertTrue(all(row["audience"] == "platform_admin" for row in result["capabilities"]))
        self.assertTrue(all(row["authority"] == "platform_duty_contract" for row in result["capabilities"]))
        self.assertFalse(any(
            row["key"].startswith(("workspace.", "config.", "support."))
            for row in result["capabilities"]
        ))

    def test_plain_user_gets_no_platform_or_support_capabilities(self):
        result = catalog_contract.build_platform_capability_catalog(
            is_platform_control_admin=False,
        )
        self.assertEqual(result["audiences"], [])
        self.assertEqual(result["capabilities"], [])
        self.assertEqual(result["primary_audience"], "")

    def test_support_projection_is_separate_and_not_claimed_available(self):
        result = catalog_contract.build_platform_capability_catalog(
            is_platform_control_admin=False,
            is_support=True,
        )
        self.assertEqual(result["audiences"], ["support"])
        self.assertEqual([row["key"] for row in result["capabilities"]], ["support.diagnostics"])
        self.assertFalse(result["capabilities"][0]["available"])

    def test_platform_and_support_cannot_be_combined(self):
        with self.assertRaisesRegex(ValueError, "must remain separate"):
            catalog_contract.build_platform_capability_catalog(
                is_platform_control_admin=True,
                is_support=True,
            )


class PlatformCapabilityCatalogHandlerTests(unittest.TestCase):
    def _handler(self, authorization_scope):
        return handler_contract.PlatformCapabilityCatalogHandler(
            env=_Env(authorization_scope)
        )

    def test_verified_platform_control_admin_receives_catalog(self):
        handler = self._handler({
            "is_platform_control_admin": True,
            "namespace_id": "ns_000000000001",
        })
        self.assertTrue(handler._check_permissions())
        result = handler.handle()
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["audiences"], ["platform_admin"])
        self.assertEqual(
            result["data"]["namespace_id"],
            "ns_000000000001",
        )

    def test_platform_group_on_tenant_instance_is_rejected(self):
        handler = self._handler({
            "is_platform_control_admin": False,
            "reason_code": "PLATFORM_INSTANCE_REQUIRED",
        })
        with self.assertRaisesRegex(
            HandlerAccessError,
            "requires platform control",
        ):
            handler._check_permissions()

    def test_tenant_config_admin_is_rejected(self):
        handler = self._handler({
            "is_platform_control_admin": False,
            "is_tenant_config_admin": True,
        })
        with self.assertRaisesRegex(
            HandlerAccessError,
            "requires platform control",
        ):
            handler._check_permissions()

    def test_unresolved_platform_audience_is_rejected(self):
        handler = self._handler({
            "is_platform_control_admin": False,
            "reason_code": "IDENTITY_AUDIENCE_UNRESOLVED",
        })
        with self.assertRaisesRegex(
            HandlerAccessError,
            "requires platform control",
        ):
            handler._check_permissions()


if __name__ == "__main__":
    unittest.main()
