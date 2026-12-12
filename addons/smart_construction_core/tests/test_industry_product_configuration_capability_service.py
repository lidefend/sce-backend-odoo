#!/usr/bin/env python3
from __future__ import annotations

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SERVICE_PATH = (
    ROOT
    / "addons/smart_construction_core/services/industry_product_configuration_capability.py"
)
MANIFEST_PATH = ROOT / "config/industry_product_configuration_capability_v1.json"
MODULE_MANIFEST_PATH = (
    ROOT
    / "addons/smart_construction_core/data/industry_product_configuration_capability_v1.json"
)


def _load_service():
    spec = importlib.util.spec_from_file_location(
        "industry_product_configuration_capability_service", SERVICE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


service = _load_service()


class FakeUser:
    def __init__(self, groups):
        self.groups = set(groups)

    def has_group(self, xmlid):
        return xmlid in self.groups


class ProductConfigurationCapabilityServiceTest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    def test_business_full_sees_workspace_and_business_not_platform(self):
        user = FakeUser({"smart_construction_core.group_sc_business_full"})
        audiences = service.resolve_audiences(user)
        catalog = service.build_catalog(self.manifest, audiences)
        keys = {row["key"] for row in catalog["capabilities"]}
        self.assertIn("workspace.today_actions", keys)
        self.assertIn("business.centers", keys)
        self.assertNotIn("platform.tenant_company", keys)
        self.assertEqual(catalog["configuration_cards"], [])
        self.assertEqual(len(catalog["login_home"]["blocks"]), 6)

    def test_business_config_admin_gets_cards_and_business_capabilities(self):
        user = FakeUser(
            {"smart_construction_core.group_sc_cap_business_config_admin"}
        )
        audiences = service.resolve_audiences(user)
        catalog = service.build_catalog(self.manifest, audiences)
        keys = {row["key"] for row in catalog["capabilities"]}
        self.assertIn("workspace.today_actions", keys)
        self.assertIn("config.system_parameters", keys)
        self.assertNotIn("platform.tenant_company", keys)
        self.assertEqual(len(catalog["configuration_cards"]), 8)
        self.assertEqual(len(catalog["system_parameter_categories"]), 6)

    def test_platform_admin_group_gets_no_industry_or_platform_capabilities(self):
        user = FakeUser({"smart_core.group_smart_core_admin"})
        audiences = service.resolve_audiences(user)
        catalog = service.build_catalog(self.manifest, audiences)
        self.assertEqual(audiences, [])
        self.assertEqual(catalog["capabilities"], [])
        self.assertEqual(catalog["audiences"], [])
        self.assertEqual(catalog["reason"], "no_declared_capability_audience")

    def test_industry_super_admin_gets_industry_not_platform_capabilities(self):
        user = FakeUser({"smart_construction_core.group_sc_super_admin"})
        audiences = service.resolve_audiences(user)
        catalog = service.build_catalog(self.manifest, audiences)
        keys = {row["key"] for row in catalog["capabilities"]}
        self.assertEqual(audiences, ["business_config_admin"])
        self.assertEqual(
            {row["key"] for row in catalog["audiences"]},
            {"business_config_admin", "business_full"},
        )
        self.assertIn("config.system_parameters", keys)
        self.assertIn("workspace.today_actions", keys)
        self.assertFalse(any(key.startswith(("platform.", "support.")) for key in keys))

    def test_non_industry_audiences_are_rejected(self):
        for audience in ("platform_admin", "support"):
            with self.subTest(audience=audience):
                with self.assertRaisesRegex(ValueError, "cannot project audiences"):
                    service.build_catalog(self.manifest, [audience])

    def test_capability_map_is_available(self):
        catalog = service.build_catalog(self.manifest, ["business_full"])
        row = next(
            item
            for item in catalog["capabilities"]
            if item["key"] == "workspace.capability_map"
        )
        self.assertTrue(row["available"])
        self.assertEqual(row["status"], "available")

    def test_planned_capability_projection_marks_not_available(self):
        manifest = {
            "capabilities": [
                {
                    "key": "workspace.example",
                    "label": "示例能力",
                    "audience": "business_full",
                    "status": "planned",
                    "entry": "workspace.example",
                    "authority": "system.init capabilities",
                    "description": "示例",
                }
            ]
        }
        catalog = service.build_catalog(manifest, ["business_full"])
        row = catalog["capabilities"][0]
        self.assertFalse(row["available"])
        self.assertEqual(row["reason"], "planned")

    def test_no_platform_capability_leaks_into_business_full(self):
        catalog = service.build_catalog(self.manifest, ["business_full"])
        keys = {row["key"] for row in catalog["capabilities"]}
        self.assertFalse(any(key.startswith(("platform.", "support.")) for key in keys))

    def test_manifest_has_only_industry_audiences_and_capabilities(self):
        self.assertEqual(
            {row["key"] for row in self.manifest["audiences"]},
            set(service.INDUSTRY_AUDIENCES),
        )
        self.assertFalse(
            any(
                row["audience"] not in service.INDUSTRY_AUDIENCES
                or row["key"].startswith(service.NON_INDUSTRY_CAPABILITY_PREFIXES)
                for row in self.manifest["capabilities"]
            )
        )

    def test_loader_rejects_platform_audience_and_capability(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["audiences"].append({
            "key": "platform_admin",
            "label": "平台管理员",
            "description": "must not live in P1",
        })
        manifest["capabilities"].append({
            "key": "platform.tenant_company",
            "label": "租户与公司",
            "audience": "platform_admin",
            "status": "available",
            "entry": "platform_control",
            "authority": "P0",
            "description": "must not live in P1",
        })
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-industry audience"):
                service.load_manifest(path)

    def test_runtime_manifest_copy_matches_product_manifest(self):
        self.assertEqual(
            MODULE_MANIFEST_PATH.read_bytes(),
            MANIFEST_PATH.read_bytes(),
        )


class UserCapabilityProjectionTest(unittest.TestCase):
    def test_projects_only_final_navigation_in_center_and_scenario_order(self):
        def entry(menu_id, label):
            return {
                "menu_id": menu_id,
                "action_id": menu_id * 10,
                "menu_xmlid": f"test.menu_{menu_id}",
                "label": label,
                "entry_target": {"type": "scene", "scene_key": f"entry.menu_{menu_id}"},
            }

        payment = entry(20, "付款申请")
        surface = {"ok": True, "tree": {"centers": [
            {"key": "finance", "name": "财务中心", "entries": [payment], "scenarios": [
                {"name": "付款办理", "entries": [payment, entry(99, "已撤销入口")]},
            ]},
            {"key": "project", "name": "项目中心", "entries": [entry(10, "立项")], "scenarios": []},
        ]}}
        items = service.project_user_capabilities(surface, {(20, 200), (10, 100)})["items"]
        self.assertEqual([row["entry_key"] for row in items], ["finance", "project"])
        self.assertEqual([row["entry"] for row in items], ["财务中心", "项目中心"])
        self.assertEqual([row["label"] for row in items], ["付款申请", "立项"])
        self.assertEqual(items[0]["description"], "付款办理")
        self.assertEqual(items[0]["entry_target"], payment["entry_target"])

    def test_empty_scenario_surface_stays_empty(self):
        surface = service.project_user_capabilities({"ok": True, "tree": {"centers": []}}, set())
        self.assertEqual(surface["items"], [])
        self.assertTrue(surface["empty_message"])

    def test_missing_surface_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "effective scenario navigation is unavailable"):
            service.project_user_capabilities(None, set())


if __name__ == "__main__":
    unittest.main()
