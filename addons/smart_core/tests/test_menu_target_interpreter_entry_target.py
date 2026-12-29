# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


SMART_CORE_DIR = Path(__file__).resolve().parents[1]


def _load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


sys.modules.setdefault("odoo", types.ModuleType("odoo"))
sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
smart_core_pkg.__path__ = [str(SMART_CORE_DIR)]
delivery_pkg = sys.modules.setdefault("odoo.addons.smart_core.delivery", types.ModuleType("odoo.addons.smart_core.delivery"))
delivery_pkg.__path__ = [str(SMART_CORE_DIR / "delivery")]

menu_target_interpreter_service = _load_module(
    "odoo.addons.smart_core.delivery.menu_target_interpreter_service",
    SMART_CORE_DIR / "delivery" / "menu_target_interpreter_service.py",
)

MenuTargetInterpreterService = menu_target_interpreter_service.MenuTargetInterpreterService


class TestMenuTargetInterpreterEntryTarget(unittest.TestCase):
    def test_extension_scene_map_resolves_formal_scene_before_navigation(self):
        service = MenuTargetInterpreterService(env=object())
        id_by_xmlid = {
            "smart_construction_core.menu_sc_project_project": 379,
            "smart_construction_core.action_sc_project_list": 506,
        }
        extension_maps = {
            "menu_scene_map": {
                "smart_construction_core.menu_sc_project_project": "projects.list",
            },
            "action_xmlid_scene_map": {
                "smart_construction_core.action_sc_project_list": "projects.list",
            },
            "model_view_scene_map": {
                ("project.project", "list"): "projects.list",
            },
        }
        with (
            patch.object(menu_target_interpreter_service, "call_extension_hook_first", return_value=extension_maps),
            patch.object(service, "_resolve_xmlid_to_res_id", side_effect=lambda xmlid, **_kwargs: id_by_xmlid.get(xmlid)),
        ):
            target = service.resolve_scene_target(
                menu_id=379,
                action_id=506,
                model="project.project",
                view_modes=["tree", "kanban", "form"],
            )

        self.assertEqual(target["type"], "scene")
        self.assertEqual(target["scene_key"], "projects.list")
        self.assertEqual(target["route"], "/s/projects.list")
        self.assertEqual(target["compatibility_refs"]["menu_id"], 379)
        self.assertEqual(target["compatibility_refs"]["action_id"], 506)

    def test_scene_node_exposes_formal_entry_target(self):
        service = MenuTargetInterpreterService(env=None)
        nav_fact = {
            "flat": [
                {
                    "menu_id": 11,
                    "key": "menu:11",
                    "name": "项目台账",
                    "has_children": False,
                    "action_raw": "ir.actions.act_window,484",
                    "action_type": "ir.actions.act_window",
                    "action_id": 484,
                    "action_exists": True,
                    "action_meta": {},
                }
            ],
            "tree": [],
        }

        explained = service.interpret(
            nav_fact,
            scene_map={"menu_id_to_scene": {"11": "projects.list"}},
            policy={},
        )
        row = explained["flat"][0]

        self.assertEqual(row["target_type"], "scene")
        self.assertEqual(row["scene_key"], "projects.list")
        self.assertEqual(row["native_action_id"], 484)
        self.assertIsNone(row["native_model"])
        self.assertIsNone(row["native_view_mode"])
        self.assertEqual(row["confidence"], "high")
        self.assertFalse(row["compatibility_used"])
        self.assertEqual(row["route"], "/s/projects.list")
        self.assertEqual(
            row["entry_target"],
            {
                "type": "scene",
                "scene_key": "projects.list",
                "route": "/s/projects.list",
                "compatibility_refs": {
                    "menu_id": 11,
                    "action_id": 484,
                },
            },
        )

    def test_native_node_exposes_compatibility_entry_target(self):
        service = MenuTargetInterpreterService(env=None)
        nav_fact = {
            "flat": [
                {
                    "menu_id": 12,
                    "key": "menu:12",
                    "name": "原生动作",
                    "has_children": False,
                    "action_raw": "ir.actions.server,501",
                    "action_type": "ir.actions.server",
                    "action_id": 501,
                    "action_exists": True,
                    "action_meta": {},
                }
            ],
            "tree": [],
        }

        explained = service.interpret(nav_fact, scene_map={}, policy={})
        row = explained["flat"][0]

        self.assertEqual(row["target_type"], "native")
        self.assertIsNone(row["scene_key"])
        self.assertEqual(row["native_action_id"], 501)
        self.assertIsNone(row["native_model"])
        self.assertIsNone(row["native_view_mode"])
        self.assertEqual(row["confidence"], "medium")
        self.assertTrue(row["compatibility_used"])
        self.assertEqual(row["route"], "/native/action/501?menu_id=12")
        self.assertEqual(
            row["entry_target"],
            {
                "type": "compatibility",
                "route": "/native/action/501?menu_id=12",
                "compatibility_refs": {
                    "menu_id": 12,
                    "action_id": 501,
                    "target_type": "native",
                    "delivery_mode": "native_bridge",
                },
            },
        )

    def test_scene_node_prefers_registry_route_when_supplied(self):
        service = MenuTargetInterpreterService(env=None)
        nav_fact = {
            "flat": [
                {
                    "menu_id": 21,
                    "key": "menu:21",
                    "name": "财务中心",
                    "has_children": False,
                    "action_raw": "ir.actions.act_window,621",
                    "action_type": "ir.actions.act_window",
                    "action_id": 621,
                    "action_exists": True,
                    "action_meta": {},
                }
            ],
            "tree": [],
        }

        explained = service.interpret(
            nav_fact,
            scene_map={
                "entries": [
                    {
                        "code": "finance.center",
                        "target": {
                            "route": "/s/finance.workspace",
                            "menu_id": 21,
                            "action_id": 621,
                        },
                    }
                ]
            },
            policy={},
        )
        row = explained["flat"][0]

        self.assertEqual(row["target_type"], "scene")
        self.assertEqual(row["route"], "/s/finance.workspace")
        self.assertEqual(row["entry_target"]["route"], "/s/finance.workspace")

    def test_exact_identity_blocks_model_view_fallback_in_navigation_and_config(self):
        adapter_class = _load_module(
            "odoo.addons.smart_core.adapters.odoo_nav_adapter",
            SMART_CORE_DIR / "adapters" / "odoo_nav_adapter.py",
        ).OdooNavAdapter
        service = MenuTargetInterpreterService(env=object())
        # All window actions have the same model and view, but independent identities.
        cases = [
            ("my_work", 81, 181, "my_work.workspace"),
            ("home", 82, None, "workspace.home"),
            ("project_list", 83, 183, "entry.project.list"),
            ("dashboard", 84, 184, "entry.project.dashboard"),
            ("lifecycle", 85, 185, "entry.project.lifecycle"),
            ("initiation", 86, 186, "entry.project.initiation"),
            ("new_native_action", 87, 187, None),
        ]
        rows = {name: (menu_id, action_id, scene) for name, menu_id, action_id, scene in cases}
        xmlid_to_id = {
            **{f"example.menu_{name}": menu_id for name, menu_id, _, _ in cases},
            **{f"example.action_{name}": action_id for name, _, action_id, _ in cases if action_id},
        }
        maps = {
            "menu_scene_map": {
                f"example.menu_{name}": scene for name, (_, _, scene) in rows.items()
                if scene and name != "initiation"
            },
            "action_xmlid_scene_map": {
                "example.action_my_work": "my_work.workspace",
                "example.action_initiation": "entry.project.initiation",
            },
            "model_view_scene_map": {("project.project", "list"): "my_work.workspace"},
        }
        with (
            patch.object(menu_target_interpreter_service, "call_extension_hook_first", return_value=maps),
            patch.object(service, "_resolve_xmlid_to_res_id", side_effect=lambda xmlid, **_: xmlid_to_id.get(xmlid)),
            patch.object(service, "_load_scene_registry_entries", return_value=[]),
        ):
            for name, menu_id, action_id, scene in cases:
                with self.subTest(entry=name):
                    action_meta = {"res_model": "project.project", "view_mode": "tree,form"} if action_id else {}
                    node = {
                        "menu_id": menu_id,
                        "action_id": action_id,
                        "action_raw": f"ir.actions.act_window,{action_id}" if action_id else "",
                        "action_type": "ir.actions.act_window" if action_id else "",
                        "action_exists": bool(action_id),
                        "action_meta": action_meta,
                    }
                    expected_route = f"/s/{scene}" if scene else f"/a/{action_id}?menu_id={menu_id}"
                    result = service.interpret({"flat": [node]})["flat"][0]
                    self.assertEqual(result["route"], expected_route)
                    self.assertEqual(result["scene_key"], scene)

                    # Menu configuration backfills via this same public resolver.
                    config = service.resolve_scene_target(
                        menu_id=menu_id, action_id=action_id,
                        model="project.project", view_modes=["tree", "form"],
                    )
                    self.assertEqual(config.get("scene_key"), scene)
                    if scene:
                        self.assertEqual(config["route"], expected_route)
                    else:
                        self.assertEqual(config, {})

                    adapter = adapter_class()
                    adapter.menu_scene_map.update(maps["menu_scene_map"])
                    adapter.action_xmlid_scene_map.update(maps["action_xmlid_scene_map"])
                    adapter.model_view_scene_map.update(maps["model_view_scene_map"])
                    navigation = {
                        "menu_id": menu_id,
                        "xmlid": f"example.menu_{name}",
                        "meta": {
                            "action_id": action_id,
                            "action_xmlid": f"example.action_{name}" if action_id else None,
                            "model": "project.project",
                            "view_mode": "tree",
                        },
                    }
                    adapter._apply_scene_keys(None, [navigation])
                    self.assertEqual(navigation.get("scene_key"), scene)
            fallback = service.resolve_scene_target(model="project.project", view_modes=["tree"])
            self.assertEqual(fallback["scene_key"], "my_work.workspace")

    def test_native_action_does_not_inherit_model_only_scene(self):
        service = MenuTargetInterpreterService()
        nav_fact = {"flat": [{
            "menu_id": 31,
            "action_id": 246,
            "action_raw": "ir.actions.act_window,246",
            "action_type": "ir.actions.act_window",
            "action_exists": True,
            "action_meta": {"res_model": "res.company", "view_mode": "form"},
        }]}
        scene_map = {"entries": [{
            "code": "enterprise.company",
            "target": {"model": "res.company", "view_type": "form"},
        }]}
        row = service.interpret(nav_fact, scene_map=scene_map)["flat"][0]
        self.assertEqual(row["target_type"], "action")
        self.assertEqual(row["route"], "/a/246?menu_id=31")
        self.assertIsNone(row["scene_key"])

    def test_scene_node_does_not_leak_source_menu_action_query_identity(self):
        service = MenuTargetInterpreterService(env=None)
        nav_fact = {
            "flat": [
                {
                    "menu_id": 289,
                    "key": "menu:289",
                    "name": "脏菜单入口",
                    "has_children": False,
                    "action_raw": "ir.actions.act_window,486",
                    "action_type": "ir.actions.act_window",
                    "action_id": 486,
                    "action_exists": True,
                    "action_meta": {},
                }
            ],
            "tree": [],
        }

        explained = service.interpret(
            nav_fact,
            scene_map={"menu_id_to_scene": {"289": "contract.center"}},
            policy={},
        )
        row = explained["flat"][0]

        self.assertEqual(row["target_type"], "scene")
        self.assertEqual(row["route"], "/s/contract.center")
        self.assertEqual(row["scene_key"], "contract.center")
        self.assertEqual(row["native_action_id"], 486)
        self.assertEqual(row["confidence"], "high")
        self.assertFalse(row["compatibility_used"])
        self.assertEqual(
            row["entry_target"],
            {
                "type": "scene",
                "scene_key": "contract.center",
                "route": "/s/contract.center",
                "compatibility_refs": {
                    "menu_id": 289,
                    "action_id": 486,
                },
            },
        )

    def test_custom_action_node_exposes_native_fact_and_compatibility_marker(self):
        service = MenuTargetInterpreterService(env=None)
        nav_fact = {
            "flat": [
                {
                    "menu_id": 41,
                    "key": "menu:41",
                    "name": "原生列表",
                    "has_children": False,
                    "action_raw": "ir.actions.act_window,601",
                    "action_type": "ir.actions.act_window",
                    "action_id": 601,
                    "action_exists": True,
                    "action_meta": {
                        "res_model": "project.task",
                        "view_mode": "tree,form",
                    },
                }
            ],
            "tree": [],
        }

        explained = service.interpret(nav_fact, scene_map={}, policy={})
        row = explained["flat"][0]

        self.assertEqual(row["target_type"], "action")
        self.assertIsNone(row["scene_key"])
        self.assertEqual(row["native_action_id"], 601)
        self.assertEqual(row["native_model"], "project.task")
        self.assertEqual(row["native_view_mode"], "tree,form")
        self.assertEqual(row["confidence"], "medium")
        self.assertTrue(row["compatibility_used"])
        self.assertEqual(row["route"], "/a/601?menu_id=41")
        self.assertEqual(row["entry_target"]["type"], "compatibility")


if __name__ == "__main__":
    unittest.main()
