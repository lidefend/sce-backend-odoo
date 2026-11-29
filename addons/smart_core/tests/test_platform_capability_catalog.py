#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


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


if __name__ == "__main__":
    unittest.main()
