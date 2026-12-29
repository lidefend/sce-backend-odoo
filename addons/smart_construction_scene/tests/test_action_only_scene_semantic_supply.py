# -*- coding: utf-8 -*-
import importlib.util
import os
import sys
import types
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree as ET


SCENE_DIR = Path(__file__).resolve().parents[1]


def _load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


odoo_mod = sys.modules.setdefault("odoo", types.ModuleType("odoo"))
addons_pkg = sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
addons_pkg.__path__ = [str(SCENE_DIR.parent)]
smart_construction_core_pkg = sys.modules.setdefault(
    "odoo.addons.smart_construction_core",
    types.ModuleType("odoo.addons.smart_construction_core"),
)
smart_construction_core_pkg.__path__ = [str(SCENE_DIR.parent / "smart_construction_core")]
smart_construction_core_services_pkg = sys.modules.setdefault(
    "odoo.addons.smart_construction_core.services",
    types.ModuleType("odoo.addons.smart_construction_core.services"),
)
smart_construction_core_services_pkg.__path__ = [
    str(SCENE_DIR.parent / "smart_construction_core" / "services")
]
scene_pkg = sys.modules.setdefault(
    "odoo.addons.smart_construction_scene",
    types.ModuleType("odoo.addons.smart_construction_scene"),
)
scene_pkg.__path__ = [str(SCENE_DIR)]
scene_services_pkg = sys.modules.setdefault(
    "odoo.addons.smart_construction_scene.services",
    types.ModuleType("odoo.addons.smart_construction_scene.services"),
)
scene_services_pkg.__path__ = [str(SCENE_DIR / "services")]


product_scene_entry_projection = _load_module(
    "odoo.addons.smart_construction_scene.services.product_scene_entry_projection",
    SCENE_DIR / "services" / "product_scene_entry_projection.py",
)
scene_registry_content = _load_module(
    "odoo.addons.smart_construction_scene.profiles.scene_registry_content",
    SCENE_DIR / "profiles" / "scene_registry_content.py",
)
core_extension_policy_maps = _load_module(
    "odoo.addons.smart_construction_core.core_extension_policy_maps",
    SCENE_DIR.parent / "smart_construction_core" / "core_extension_policy_maps.py",
)
payment_provider = _load_module(
    "odoo.addons.smart_construction_scene.providers.payment_entry_workbench_provider",
    SCENE_DIR / "providers" / "payment_entry_workbench_provider.py",
)
workspace_provider = _load_module(
    "odoo.addons.smart_construction_scene.profiles.workspace_home_scene_content",
    SCENE_DIR / "profiles" / "workspace_home_scene_content.py",
)


class TestSceneBusinessFactBoundary(unittest.TestCase):
    def test_approval_work_and_home_keep_distinct_native_menus(self):
        rows = product_scene_entry_projection.scene_entry_declarations()
        bindings = {row["scene_key"]: row["menu_xmlid"] for row in rows}
        self.assertEqual(len(rows), len(bindings))
        self.assertEqual(len(rows), len(set(bindings.values())))
        self.assertEqual(bindings["workspace.home"], "smart_construction_core.menu_sc_workspace_home")
        self.assertEqual(bindings["my_work.workspace"], "smart_construction_core.menu_sc_my_work")
        self.assertEqual(bindings["my_approval.workspace"], "smart_construction_core.menu_sc_my_approval")

    def test_product_menu_source_is_the_only_scene_entry_authority(self):
        rows = product_scene_entry_projection.scene_entry_declarations()
        product_source = product_scene_entry_projection._product_menu_source()
        self.assertEqual(
            {(row["scene_key"], row["menu_xmlid"]) for row in rows},
            {
                (row["target_scene_key"], row["menu_xmlid"])
                for row in product_source.load_raw_source()["entries"]
                if row.get("entry_target_policy") == "scene_entry"
            },
        )
        self.assertFalse(
            (SCENE_DIR.parents[1] / "config" / "product_scene_entry_bindings_v1.json").exists()
        )

    def test_worker_refreshes_scene_entries_when_canonical_source_changes(self):
        source = product_scene_entry_projection._product_menu_source()
        native_facts = source.native_facts()
        with TemporaryDirectory() as directory:
            path = Path(directory) / source.SOURCE_PATH.name
            xml = source.SOURCE_PATH.read_text(encoding="utf-8")
            path.write_text(xml, encoding="utf-8")
            with patch.object(source, "SOURCE_PATH", path), patch.object(source, "native_facts", return_value=native_facts):
                first = scene_registry_content.list_scene_entries()
                self.assertIn("my_work.workspace", {row["code"] for row in first})
                self.assertNotIn("test.refreshed.scene", {row["code"] for row in first})
                next_revision = path.stat().st_mtime_ns + 1_000_000_000
                path.write_text(xml.replace("my_work.workspace", "test.refreshed.scene"), encoding="utf-8")
                os.utime(path, ns=(next_revision, next_revision))
                second = scene_registry_content.list_scene_entries()
                self.assertIn("test.refreshed.scene", {row["code"] for row in second})
                self.assertNotIn("my_work.workspace", {row["code"] for row in second})

    def test_scene_registry_content_is_a_read_only_projection(self):
        rows = scene_registry_content.list_scene_entries()
        by_code = {row["code"]: row for row in rows}
        self.assertEqual(
            by_code["workspace.home"],
            {
                "code": "workspace.home",
                "name": "角色首页",
                "target": {"route": "/s/workspace.home"},
            },
        )
        self.assertEqual(by_code["my_work.workspace"]["target"], {"route": "/s/my_work.workspace"})
        self.assertEqual(
            by_code["my_approval.workspace"],
            {"code": "my_approval.workspace", "name": "我的审批",
             "target": {"route": "/s/my_approval.workspace"}},
        )
        composition_codes = {
            row["code"]
            for row in scene_registry_content.COMPOSITION_SCENE_IDENTITIES
        }
        self.assertTrue(composition_codes.issubset(by_code))
        for code in composition_codes:
            self.assertEqual(set(by_code[code]), {"code", "name", "target"})
            self.assertEqual(by_code[code]["target"], {"route": f"/s/{code}"})

    def test_published_scene_indexes_only_its_exact_menu_and_action(self):
        menu = "smart_construction_core.menu_sc_my_work"
        action = "smart_construction_core.action_sc_my_work"
        with patch.object(product_scene_entry_projection, "resolve_native_target", side_effect=lambda env, menu_xmlid: (
            {"action_xmlid": action, "model": "project.project", "view_type": "tree"}
            if menu_xmlid == menu else {}
        )):
            maps = product_scene_entry_projection.navigation_scene_maps(object())
        self.assertEqual(maps["menu_scene_map"][menu], "my_work.workspace")
        self.assertEqual(maps["action_xmlid_scene_map"][action], "my_work.workspace")
        self.assertEqual(maps.get("model_view_scene_map", {}), {})

    def test_ordinary_native_pages_have_no_static_scene_mapping(self):
        self.assertEqual(
            core_extension_policy_maps.NAV_MENU_SCENE_MAP,
            {},
        )
        self.assertEqual(core_extension_policy_maps.NAV_ACTION_SCENE_MAP, {})
        self.assertEqual(core_extension_policy_maps.NAV_MODEL_VIEW_SCENE_MAP, {})

    def test_payment_request_is_not_a_persistent_scene(self):
        scene_codes = {
            (field.text or "").strip()
            for field in ET.parse(
                SCENE_DIR / "data" / "sc_scene_orchestration.xml"
            ).getroot().iter("field")
            if field.get("name") == "code"
        }
        self.assertNotIn("finance.payment_requests", scene_codes)
        self.assertNotIn("projects.list", scene_codes)
        self.assertNotIn("my_work.workspace", scene_codes)
        self.assertIn("finance.workspace", scene_codes)

    def test_persistent_scene_data_contains_only_designed_compositions(self):
        codes = {
            (field.text or "").strip()
            for field in ET.parse(
                SCENE_DIR / "data" / "sc_scene_orchestration.xml"
            ).getroot().iter("field")
            if field.get("name") == "code"
        }
        self.assertEqual(
            codes,
            {
                "scene_smoke_default",
                "portal.lifecycle",
                "portal.capability_matrix",
                "portal.dashboard",
                "portal.shortcuts",
                "portal.notifications",
                "projects.dashboard",
                "projects.dashboard_focus",
                "contracts.workspace",
                "cost.analysis",
                "finance.workspace",
                "risk.center",
            },
        )

    def test_workspace_provider_remains_scene_content_not_native_identity(self):
        aliases = workspace_provider.build_scene_aliases()
        self.assertEqual(aliases["default"], "workspace.home")
        self.assertNotIn("menu_xmlid", aliases)
        self.assertNotIn("action_xmlid", aliases)

    def test_payment_provider_has_no_native_target_copy(self):
        payload = payment_provider.build(
            scene_key="finance.payment_requests",
            runtime={"company_id": 9},
        )
        self.assertNotIn("menu_xmlid", payload.get("primary_action") or {})
        self.assertNotIn("action_xmlid", payload.get("primary_action") or {})
        self.assertEqual(
            (payload.get("delivery_handoff") or {}).get("user_entry"),
            "scene:finance.payment_requests",
        )


if __name__ == "__main__":
    unittest.main()
