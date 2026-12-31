#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static guard for the scenario product surface projection.

Pure Python (no Odoo). Loads the P1 scenario surface contract and every released
standard menu identity from product_menu_source, then proves the projection
regroups the complete surface into scenario/horizontal/direct-platform entries
without re-authoring identity.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
import types
from unittest.mock import Mock, patch
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


PMS = _load_module(
    "smart_construction_core.services.product_menu_source",
    ROOT / "addons/smart_construction_core/services/product_menu_source.py",
)
SCENARIO_PRODUCT_DECLARATIONS = _load_module(
    "smart_construction_core.services.scenario_product_declarations",
    ROOT / "addons/smart_construction_core/services/scenario_product_declarations.py",
)
for package_name in (
    "odoo",
    "odoo.addons",
    "odoo.addons.smart_core",
    "odoo.addons.smart_core.delivery",
    "odoo.addons.smart_construction_core",
    "odoo.addons.smart_construction_core.services",
):
    package = sys.modules.get(package_name) or types.ModuleType(package_name)
    package.__path__ = []
    sys.modules[package_name] = package
sys.modules[
    "odoo.addons.smart_construction_core.services.product_menu_source"
] = PMS
PRODUCT_CENTER_POLICY = _load_module(
    "odoo.addons.smart_core.delivery.product_center_policy",
    ROOT / "addons/smart_core/delivery/product_center_policy.py",
)
NAV_IDENTITY = _load_module(
    "odoo.addons.smart_core.core.navigation_identity",
    ROOT / "addons/smart_core/core/navigation_identity.py",
)
PROJ = _load_module(
    "smart_construction_core.services.scenario_surface_projection",
    ROOT / "addons/smart_construction_core/services/scenario_surface_projection.py",
)
SURFACE_PATH = ROOT / "addons/smart_construction_core/data/scenario_product_surface.json"


def load_scene_nav_builder():
    source_authority = types.SimpleNamespace(
        build_source_authority_contract=lambda **kwargs: kwargs,
    )
    nav_policy = types.SimpleNamespace(
        resolve_nav_group_policy=lambda *args, **kwargs: {
            "group_labels": {"projects": "项目管理", "workspace": "工作空间", "others": "其他场景"},
            "group_order": {"projects": 20, "workspace": 190, "others": 999},
            "group_aliases": {"project": "projects"},
            "source": "guard",
            "provider_key": "guard.scene_nav",
            "policy_version": "v1",
            "validation": {"ok": True, "issues": []},
        },
    )
    modules = {
        "odoo.addons.smart_core.core.navigation_identity": NAV_IDENTITY,
        "odoo.addons.smart_core.core.source_authority": source_authority,
        "odoo.addons.smart_scene.core.nav_policy_registry": nav_policy,
    }
    with patch.dict(sys.modules, modules):
        return _load_module(
            "scene_nav_contract_builder_guard",
            ROOT / "addons/smart_core/core/scene_nav_contract_builder.py",
        )


class SceneDeclarationConsumptionTest(unittest.TestCase):
    def test_declarations_empty_compatibility_and_ambiguity(self):
        scene = {"code": "scene.a", "target": {"menu_id": 10, "action_id": 20}}
        for declared, fallback_calls, expected in [
            ([scene], 0, {(10, 20): "scene.a"}), ([], 0, {}),
            (None, 1, {(10, 20): "scene.a"}), ({}, 1, {(10, 20): "scene.a"}),
        ]:
            with self.subTest(declared=declared):
                hook = Mock(return_value=declared)
                provider = Mock(return_value={"scenes": [scene]})
                with patch.dict(sys.modules, {
                    "odoo.addons.smart_core.utils.extension_hooks": types.SimpleNamespace(call_extension_hook_first=hook),
                    "odoo.addons.smart_core.core.scene_provider": types.SimpleNamespace(load_scenes_from_db_or_fallback=provider),
                }):
                    env = object()
                    self.assertEqual(PROJ._scene_targets_by_pair(env), (expected, []))
                    hook.assert_called_once_with(
                        env,
                        "smart_core_delivery_scene_declarations",
                        env,
                        request_context=None,
                    )
                    self.assertEqual(provider.call_count, fallback_calls)

    def test_declaration_xmlid_default_action_and_conflicts(self):
        scenes = [
            {"code": "scene.a", "target": {"menu_xmlid": "menu"}},
            {"key": "scene.b", "target": {"menu_id": "11", "action_xmlid": "action"}},
            {"code": "scene.c", "target": {"menu_id": 10, "action_id": 20}},
            {"code": "scene.a", "target": {"menu_id": 10, "action_id": 20}},
        ]
        action = types.SimpleNamespace(id=20)
        env = types.SimpleNamespace(ref=lambda key, **kw: {"menu": types.SimpleNamespace(id=10, action=action), "action": action}.get(key))
        with patch.dict(sys.modules, {
            "odoo.addons.smart_core.utils.extension_hooks": types.SimpleNamespace(call_extension_hook_first=lambda *args, **kwargs: scenes),
            "odoo.addons.smart_core.core.scene_provider": types.SimpleNamespace(load_scenes_from_db_or_fallback=Mock(side_effect=AssertionError("unused full projection"))),
        }):
            self.assertEqual(PROJ._scene_targets_by_pair(env), ({(11, 20): "scene.b"}, ["10/20"]))


def released_menu_xmlids():
    src = PMS.load_source()
    _contract, pub = PMS.project(src)
    standard = next(p for p in pub["products"] if p.get("edition_key") == "standard")
    return [row["menu_xmlid"] for group in standard["menu_groups"] for row in group["menus"]]


def released_menu_centers():
    source = PMS.load_source()
    centers = {}
    for center in source["product_contract"]["centers"]:
        for item in center["level_two"]:
            for leaf in item.get("children") or [item]:
                menu_xmlid = (leaf.get("binding") or {}).get("menu_xmlid")
                if menu_xmlid:
                    centers[menu_xmlid] = center
    return centers


HORIZONTAL_MENUS = [
    "smart_construction_core.menu_sc_workspace_home",
    "smart_construction_core.menu_sc_my_work",
    "smart_construction_core.menu_sc_operating_metrics_project",
    "smart_construction_core.menu_sc_project_kanban",
    "smart_construction_core.menu_sc_workbench_my_todo_fact",
    "smart_construction_core.menu_sc_product_message_notification_v1",
]
PLATFORM_MENUS = [
    "smart_construction_core.menu_sc_business_config_workbench",
    "smart_construction_core.menu_sc_approval_policy",
    "smart_construction_core.menu_ui_form_field_policy_business_config",
    "smart_construction_core.menu_ui_menu_config_policy_business_config",
    "smart_construction_core.menu_sc_product_data_permission_v1",
    "smart_construction_core.menu_sc_product_system_parameter_v1",
    "smart_construction_core.menu_sc_product_numbering_rule_v1",
    "smart_construction_core.menu_sc_runtime_user_management",
]
HORIZONTAL_ROOT = "smart_construction_core.menu_sc_workspace_center"
PLATFORM_ROOT = "smart_construction_core.menu_sc_business_config_center"


def native_parent_by_menu():
    mapping = {}
    for menu in HORIZONTAL_MENUS:
        mapping[menu] = HORIZONTAL_ROOT
    for menu in PLATFORM_MENUS:
        mapping[menu] = PLATFORM_ROOT
    return mapping


def synthetic_leaves(menu_xmlids, parent_by_menu=None):
    parent_by_menu = parent_by_menu or {}
    leaves = []
    for index, xmlid in enumerate(menu_xmlids, start=1):
        center = MENU_CENTERS.get(xmlid, {})
        leaves.append({
            "menu_xmlid": xmlid,
            "menu_id": index,
            "action_id": index,
            "action_xmlid": f"action.{index}",
            "model": "res.model",
            "view_modes": ["tree", "form"],
            "route": f"/a/{index}?menu_id={index}",
            "label": xmlid,
            "parent_menu_xmlid": parent_by_menu.get(xmlid, ""),
            "policy_center_key": center.get("center_key", ""),
            "policy_center_label": center.get("name", ""),
            "policy_center_sequence": center.get("sequence", 900),
        })
    return leaves


def synthetic_nav(menu_xmlids, parent_by_menu=None):
    parent_by_menu = parent_by_menu or {}
    nodes = []
    for index, xmlid in enumerate(menu_xmlids, start=1):
        center = MENU_CENTERS.get(xmlid, {})
        nodes.append({
            "xmlid": xmlid,
            "menu_xmlid": xmlid,
            "label": xmlid,
            "menu_id": index,
            "action_id": index,
            "model": "res.model",
            "view_modes": ["tree", "form"],
            "route": f"/a/{index}?menu_id={index}",
            "parent_menu_xmlid": parent_by_menu.get(xmlid, ""),
            "children": [],
            "canonical_navigation": {
                "schema_version": "1.0",
                "key": xmlid,
                "menu_id": index,
                "action_id": index,
                "label": xmlid,
                "route": f"/a/{index}?menu_id={index}",
                "state": "enabled",
            },
            "meta": {
                "policy_center_key": center.get("center_key", ""),
                "policy_center_label": center.get("name", ""),
                "policy_center_sequence": center.get("sequence", 900),
            },
        })
    return nodes


def synthetic_route_authority(menu_xmlids):
    return {
        "principal_scope": {"user_id": 1},
        "primary_actions": [
            {
                "menu_id": index,
                "action_id": index,
                "menu_xmlid": xmlid,
                "action_xmlid": f"action.{index}",
                "model": "res.model",
                "view_modes": ["tree", "form"],
                "route": f"/a/{index}?menu_id={index}",
            }
            for index, xmlid in enumerate(menu_xmlids, start=1)
        ],
    }


class _PolicyEnv(dict):
    """Native policy boundary fixture, independent of file-catalog fallback."""
    def __init__(self, workbench_name="工作台"):
        policy = Mock()
        policy.sudo.return_value = policy
        policy.search.return_value = policy
        policy.menu_groups = [
            {'center_key': 'workspace.home.workbench', 'group_label': '工作台',
             'native_menu_xmlid': HORIZONTAL_ROOT, 'navigation_placement': 'scenario'},
            {'center_key': 'construction.center.product_configuration', 'group_label': '产品配置',
             'native_menu_xmlid': PLATFORM_ROOT, 'navigation_placement': 'root'},
        ]
        super().__init__({'sc.product.policy': policy})
        self.workbench_name = workbench_name

    def ref(self, xmlid, raise_if_not_found=False):
        if xmlid == HORIZONTAL_ROOT:
            return types.SimpleNamespace(id=456, name=self.workbench_name, sequence=10)
        return None


class _PublishedPolicyService:
    def __init__(self, env):
        self.env = env

    def get_published_policy(self, *, product_key):
        assert product_key == 'construction.standard'
        return {'menu_groups': self.env['sc.product.policy'].menu_groups}


class ScenarioSurfaceProjectionGuard(unittest.TestCase):
    def setUp(self):
        name = 'odoo.addons.smart_core.delivery.product_policy_service'
        module = types.ModuleType(name)
        module.ProductPolicyService = _PublishedPolicyService
        patcher = patch.dict(sys.modules, {name: module})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_role_home_uses_first_workbench_group(self):
        builder = load_scene_nav_builder()
        payload = builder.build_scene_nav_contract({
            "scenes": [
                {
                    "code": "workspace.home",
                    "name": "角色首页",
                    "target": {"route": "/s/workspace.home"},
                },
                {
                    "code": "projects.list",
                    "name": "项目列表",
                    "target": {"action_xmlid": "smart_construction_core.action_sc_project_list"},
                },
            ],
            "role_surface": {"scene_candidates": ["workspace.home"]},
            "include_remaining_nav_scenes": True,
        })
        groups = payload["nav"][0]["children"]
        self.assertEqual(groups[0]["key"], "group:workspace.home.workbench")
        self.assertEqual(groups[0]["label"], "工作台")
        self.assertEqual(groups[0]["meta"]["canonical_group_key"], "workspace.home.workbench")
        self.assertEqual(groups[0]["children"][0]["scene_key"], "workspace.home")
        self.assertNotIn("我的场景", [group["label"] for group in groups])

    def test_native_config_surface_is_independent_of_released_business_catalog(self):
        leaf = {'menu_xmlid': 'test.native_workspace', 'menu_id': 901, 'action_id': 902,
                'label': 'Native workspace', 'route': '/s/test.workspace',
                'delivery_bucket': 'delivery_business_config',
                'entry_target': {'type': 'admin_surface', 'surface': 'test', 'route': '/s/test.workspace', 'delivery_scope': 'configuration'}}
        result = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=[leaf], include_platform=True)
        self.assertEqual(result['tree']['platform'], [leaf])
        self.assertEqual(result['tree']['centers'], [])
        self.assertEqual(result['diagnostics']['unmapped_count'], 0)
        self.assertEqual(PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=[leaf])['tree']['platform'], [])
        for delta in ({'delivery_bucket': 'released_product_policy'}, {'entry_target': {}}):
            denied = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=[dict(leaf, **delta)], include_platform=True)
            self.assertEqual(denied['tree']['platform'], [])
            self.assertEqual(denied['diagnostics']['unmapped_count'], 1)

    @classmethod
    def setUpClass(cls):
        cls.surface = PROJ.load_surface(SURFACE_PATH)
        cls.released = released_menu_xmlids()
        globals()["MENU_CENTERS"] = released_menu_centers()
        cls.parent_by_menu = native_parent_by_menu()
        cls.leaves = synthetic_leaves(cls.released, cls.parent_by_menu)

    def test_released_universe_matches_declared_standard_product(self):
        self.assertGreater(len(self.released), 0)

    def test_surface_maps_all_released_entries_and_only_them(self):
        index = PROJ.build_menu_index(self.surface, parent_by_menu=self.parent_by_menu)
        self.assertEqual(set(index), set(self.released))

    def test_runtime_user_management_is_enterprise_governance_scenario(self):
        assignments = PROJ.build_menu_assignments(
            self.surface,
            parent_by_menu=self.parent_by_menu,
        )
        rows = assignments["smart_construction_core.menu_sc_runtime_user_management"]
        self.assertEqual([row["location"] for row in rows], ["scenario"])
        self.assertEqual(rows[0]["scenario_key"], "config.enterprise_initialization")
        self.assertEqual(assignments["smart_construction_core.menu_sc_employee_management"][0]["scenario_key"],
                         "admin.organization")

    def test_scenario_source_does_not_own_center_or_published_counts(self):
        scenario_keys = [s["key"] for s in self.surface["scenarios"]]
        self.assertNotIn("centers", self.surface)
        self.assertNotIn("actual_scenario_count", self.surface["taxonomy"])
        self.assertEqual(len(scenario_keys), len(set(scenario_keys)))
        self.assertTrue(all(scenario_keys))

    def test_every_direct_platform_page_has_a_declared_scenario(self):
        bindings_by_menu = {}
        for scenario in self.surface["scenarios"]:
            for binding in scenario.get("bindings") or []:
                bindings_by_menu.setdefault(binding["menu_key"], set()).add(
                    scenario["key"]
                )
        direct_menus = {
            row["menu_xmlid"] for row in self.surface["direct_platform_pages"]
        }
        self.assertEqual(
            direct_menus - set(bindings_by_menu),
            set(),
            "direct platform pages must not bypass declared scenario management",
        )

    def test_role_home_is_an_independent_workbench_scenario(self):
        role_home_menu = (
            "smart_construction_core.menu_sc_workspace_home"
        )
        bound_scenarios = [
            scenario["key"]
            for scenario in self.surface["scenarios"]
            if any(
                binding["menu_key"] == role_home_menu
                for binding in scenario.get("bindings") or []
            )
        ]
        self.assertEqual(bound_scenarios, ["workspace.home"])
        role_home = next(
            scenario
            for scenario in self.surface["scenarios"]
            if scenario["key"] == "workspace.home"
        )
        self.assertEqual(
            role_home["owner_center"],
            "workspace.home.workbench",
        )
        workbench_scenarios = [
            scenario["key"]
            for scenario in self.surface["scenarios"]
            if scenario["owner_center"] == "workspace.home.workbench"
        ]
        self.assertEqual(
            workbench_scenarios,
            ["workspace.home", "work.my_queue", "my_approval.workspace"],
        )
        approval = next(s for s in self.surface["scenarios"] if s["key"] == "my_approval.workspace")
        self.assertEqual(
            [b["menu_key"] for b in approval["bindings"]],
            ["smart_construction_core.menu_sc_my_approval"],
        )

    def test_projection_groups_complete_released_surface_with_no_unmapped(self):
        result = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=self.leaves)
        self.assertTrue(result["ok"])
        self.assertEqual(result["diagnostics"]["unmapped_count"], 0)
        self.assertEqual(result["diagnostics"]["grouped_menu_count"], len(self.released))
        self.assertEqual(result["diagnostics"]["grouped_leaf_count"], len(self.released))
        self.assertEqual(
            {center["key"] for center in result["tree"]["centers"]},
            {
                center["stable_key"]
                for center in PMS.center_identity_contract()["centers"]
            },
        )

    def test_projection_preserves_approved_scenario_sequence(self):
        result = PROJ.project_scenario_navigation(
            surface=self.surface,
            authorized_leaves=self.leaves,
        )
        project_center = next(
            center
            for center in result["tree"]["centers"]
            if center["key"] == "construction.center.project"
        )
        approved_project_scenarios = [
            "project.initiation",
            "project.tender",
            "project.planning",
            "project.delivery_record",
            "project.quality",
            "project.safety",
        ]
        self.assertEqual(
            [
                row["key"]
                for row in project_center["scenarios"]
                if row["key"] in approved_project_scenarios
            ],
            approved_project_scenarios,
        )

    def test_projection_preserves_leaf_identity(self):
        result = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=self.leaves, include_platform=True)
        center_entries = [e for c in result["tree"]["centers"] for s in c["scenarios"] for i in s["intents"] for e in i["entries"]]
        platform = result["tree"]["platform"]
        self.assertEqual(len(center_entries), len(self.released))
        self.assertEqual(len(platform), 0)
        by_menu = {e["menu_xmlid"]: e for e in center_entries + platform}
        first = self.released[0]
        self.assertEqual(by_menu[first]["menu_xmlid"], first)
        self.assertEqual(by_menu[first]["route"], f"/a/1?menu_id=1")

    def test_empty_intents_are_omitted(self):
        result = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=self.leaves)
        ledger = next(
            s for c in result["tree"]["centers"] for s in c["scenarios"] if s["key"] == "cost.collection"
        )
        self.assertEqual([i["intent"] for i in ledger["intents"]], ["view"])

    def test_unmapped_leaf_reported_not_grouped(self):
        extra = dict(self.leaves[0], menu_xmlid="smart_construction_core.menu_not_in_surface", parent_menu_xmlid="")
        result = PROJ.project_scenario_navigation(surface=self.surface, authorized_leaves=self.leaves + [extra])
        self.assertEqual(result["diagnostics"]["unmapped_count"], 1)
        self.assertIn("smart_construction_core.menu_not_in_surface", result["diagnostics"]["unmapped_menu_xmlids"])
        self.assertEqual(result["diagnostics"]["grouped_menu_count"], len(self.released))

    def test_invalid_surface_returns_fallback_contract(self):
        result = PROJ.project_scenario_navigation(surface={"schema": "wrong"}, authorized_leaves=self.leaves)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error_code"], "SURFACE_INVALID")
        self.assertIsNone(result["tree"])

    def test_flatten_authorized_nav_leaves_preserves_identity(self):
        subset = self.released[:4]
        nav = synthetic_nav(subset)
        authority = synthetic_route_authority(subset)
        leaves = PROJ.flatten_authorized_nav_leaves(nav, authority)
        self.assertEqual(len(leaves), 4)
        self.assertEqual(leaves[0]["menu_xmlid"], subset[0])
        self.assertEqual(leaves[0]["action_xmlid"], "action.1")
        self.assertEqual(leaves[0]["route"], "/a/1?menu_id=1")

    def test_flatten_actionless_parent_preserves_native_parent(self):
        nav = [{"menu_id": 1, "xmlid": "core.root", "children": [
            {"menu_id": 2, "xmlid": "core.group",
             "canonical_navigation": {"menu_id": 2, "route": "/m/2"}, "children": [
                {"menu_id": 3, "action_id": 30, "xmlid": "core.leaf"},
            ]},
        ]}]
        leaves = PROJ.flatten_authorized_nav_leaves(nav, {})
        self.assertEqual(len(leaves), 1)
        self.assertEqual(leaves[0]["menu_xmlid"], "core.leaf")
        self.assertEqual(leaves[0]["parent_menu_xmlid"], "core.group")
        self.assertEqual(leaves[0]["center_menu_id"], 2)

    def test_routed_directory_is_not_its_own_canonical_child(self):
        import ast
        nav = [{"menu_id": 1, "xmlid": "core.root", "children": [
            {"menu_id": 2, "xmlid": "core.workspace", "label": "Workbench",
             "canonical_navigation": {"menu_id": 2, "route": "/m/2"}, "children": [
                {"menu_id": 3, "action_id": 30, "xmlid": "core.leaf", "label": "Plan"},
             ]},
        ]}]
        authority = {"primary_actions": [{"menu_id": 3, "action_id": 30,
            "route": "/a/30?menu_id=3", "route_kind": "PRIMARY_NAV"}],
            "menu_containers": [{"menu_id": 2, "route": "/m/2"}]}
        leaves = PROJ.flatten_authorized_nav_leaves(nav, authority)
        workspace = {"key": NAV_IDENTITY.WORKBENCH_GROUP_KEY, "name": "Workbench",
                     "config_menu_id": 2, "sequence": 10}
        for leaf in leaves:
            self.assertEqual(PROJ.composition_center_for_leaf(
                leaf, None, workspace_center=workspace)["config_menu_id"], 2)
        # Use the actual node builders and canonical identity validator. Only
        # ORM service initialization is omitted for these bounded native facts.
        with patch.dict(sys.modules):
            package = types.ModuleType("odoo.addons.smart_core.core")
            package.__path__ = []
            sys.modules[package.__name__] = package
            for name in ("navigation_entry_target", "source_authority", "delivery_menu_defaults"):
                _load_module("odoo.addons.smart_core.core." + name,
                             ROOT / "addons/smart_core/core" / (name + ".py"))
            path = ROOT / "addons/smart_core/delivery/menu_service.py"
            cls = next(node for node in ast.parse(path.read_text()).body
                       if isinstance(node, ast.ClassDef) and node.name == "MenuService")
            tree = ast.Module(body=[ast.ImportFrom(module="__future__",
                names=[ast.alias(name="annotations")], level=0), cls], type_ignores=[])
            scope = {}
            exec(compile(ast.fix_missing_locations(tree), str(path), "exec"), scope)
            service = scope["MenuService"].__new__(scope["MenuService"])
            sys.modules["odoo.addons.smart_core.delivery.menu_service"] = types.SimpleNamespace(
                MenuService=lambda env: service)
            centers = [{**workspace, "entries": leaves, "scenarios": []}]
            result = PROJ._scenarioized_navigation(_PolicyEnv(), centers, authority)
            center = result[0]["children"][0]
            self.assertEqual(center["canonical_navigation"]["menu_id"], 2)
            self.assertEqual([row["canonical_navigation"]["menu_id"] for row in center["children"]], [3])
            self.assertEqual(center["children"][0]["canonical_navigation"]["route"], "/a/30?menu_id=3")
            config = {
                "key": "construction.center.product_configuration",
                "name": "产品配置", "config_menu_id": 4, "sequence": 110,
                "entries": [{**leaves[0], "menu_id": 5, "action_id": 50,
                             "menu_xmlid": "core.configuration", "route": "/a/50?menu_id=5"}],
                "scenarios": [],
            }
            config_authority = {
                "primary_actions": authority["primary_actions"] + [
                    {"menu_id": 5, "action_id": 50, "route": "/a/50?menu_id=5", "route_kind": "PRIMARY_NAV"}],
                "menu_containers": authority["menu_containers"] + [{"menu_id": 4, "route": "/m/4"}],
            }
            roots = PROJ._scenarioized_navigation(_PolicyEnv(), centers + [config], config_authority)
            self.assertEqual([row["label"] for row in roots], ["业务场景", "产品配置"])
            self.assertEqual(len(roots[0]["children"]), 1)
            self.assertEqual(roots[1]["canonical_navigation"]["menu_id"], 4)
            self.assertEqual(roots[1]["children"][0]["canonical_navigation"]["route"], "/a/50?menu_id=5")
            config_only = PROJ._scenarioized_navigation(_PolicyEnv(), [config], config_authority)
            self.assertEqual([row["label"] for row in config_only], ["业务场景", "产品配置"])
            no_config_access = PROJ._scenarioized_navigation(_PolicyEnv(), centers + [{**config, "entries": []}], authority)
            self.assertEqual([row["label"] for row in no_config_access], ["业务场景"])
            with self.assertRaisesRegex(ValueError, "identity is duplicated"):
                PROJ._scenarioized_navigation(_PolicyEnv(),
                    [{**workspace, "entries": leaves + leaves, "scenarios": []}], authority)

    def test_flatten_actionless_sibling_does_not_inherit_previous_identity(self):
        nav = [
            {"menu_id": 1, "action_id": 10, "xmlid": "core.previous"},
            {"menu_id": 2, "meta": {"menu_xmlid": "core.group"}, "children": [
                {"menu_id": 3, "action_id": 30, "xmlid": "core.leaf"},
            ]},
        ]
        leaves = PROJ.flatten_authorized_nav_leaves(nav, {})
        self.assertEqual(leaves[1]["parent_menu_xmlid"], "core.group")

    def test_project_authorized_nav_end_to_end(self):
        nav = synthetic_nav(self.released, native_parent_by_menu())
        authority = synthetic_route_authority(self.released)
        result = PROJ.project_authorized_nav(nav=nav, route_authority=authority, surface=self.surface)
        self.assertTrue(result["ok"])
        self.assertEqual(result["diagnostics"]["grouped_menu_count"], len(self.released))
        self.assertEqual(result["diagnostics"]["unmapped_count"], 0)
        self.assertEqual(len(result["tree"]["platform"]), 0)

    def test_workspace_and_configuration_are_scenarios_not_exceptions(self):
        subset = HORIZONTAL_MENUS + PLATFORM_MENUS
        result = PROJ.project_authorized_nav(nav=synthetic_nav(subset, native_parent_by_menu()),
            route_authority=synthetic_route_authority(subset), surface=self.surface)
        self.assertEqual(
            {center["key"] for center in result["tree"]["centers"]},
            {
                "workspace.home.workbench",
                "construction.center.product_configuration",
            },
        )
        self.assertEqual(len(result["tree"]["platform"]), 0)
        # A seed without installed center facts cannot supply a runtime label.
        self.assertEqual(result["tree"]["platform_label"], "")
        declared = dict(self.surface, centers=[{
            'key': 'construction.center.product_configuration', 'name': 'Configured label'}])
        labeled = PROJ.project_authorized_nav(
            nav=synthetic_nav(subset, native_parent_by_menu()),
            route_authority=synthetic_route_authority(subset), surface=declared)
        self.assertEqual(labeled['tree']['platform_label'], 'Configured label')
        authority = synthetic_route_authority(subset)
        authority["primary_actions"] = authority["primary_actions"][:5]
        revoked = PROJ.project_authorized_nav(nav=synthetic_nav(subset[:5], native_parent_by_menu()), route_authority=authority, surface=self.surface)
        self.assertEqual(revoked["tree"]["platform"], [])

    def test_role_difference_only_authorized_scenarios_present(self):
        finance_only = [
            "smart_construction_core.menu_sc_user_payment_apply",
            "smart_construction_core.menu_sc_payment_execution",
            "smart_construction_core.menu_sc_funding_plan_summary",
        ]
        nav = synthetic_nav(finance_only)
        authority = synthetic_route_authority(finance_only)
        result = PROJ.project_authorized_nav(nav=nav, route_authority=authority, surface=self.surface)
        self.assertTrue(result["ok"])
        center_keys = {c["key"] for c in result["tree"]["centers"]}
        self.assertEqual(center_keys, {"construction.center.finance"})

    def test_scene_entry_leaf_without_action_is_collected(self):
        scene_entry_nav = [{
            "xmlid": "smart_construction_core.menu_sc_workspace_home",
            "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
            "label": "角色首页",
            "menu_id": 1,
            "action_id": 0,
            "route": "/m/1",
            "children": [],
            "canonical_navigation": {
                "schema_version": "1.0",
                "key": "smart_construction_core.menu_sc_workspace_home",
                "menu_id": 1,
                "action_id": 0,
                "label": "角色首页",
                "route": "/s/workspace.home",
                "state": "enabled",
            },
        }]
        leaves = PROJ.flatten_authorized_nav_leaves(scene_entry_nav, {})
        self.assertEqual(len(leaves), 1)
        self.assertEqual(leaves[0]["menu_xmlid"], "smart_construction_core.menu_sc_workspace_home")
        self.assertEqual(leaves[0]["action_id"], 0)
        self.assertEqual(leaves[0]["route"], "/s/workspace.home")

    def test_workspace_home_uses_declared_workbench_center(self):
        env = _PolicyEnv()
        center = PROJ.resolve_horizontal_work_center(env, self.surface)
        self.assertEqual(center, {
            "key": "workspace.home.workbench",
            "name": "工作台",
            "sequence": 10,
            "canonical_group_key": "workspace.home.workbench",
            "config_menu_id": 456,
            "native_center_xmlid": HORIZONTAL_ROOT,
        })
        self.assertEqual(center["key"], NAV_IDENTITY.WORKBENCH_GROUP_KEY)
        translated = PROJ.resolve_horizontal_work_center(
            _PolicyEnv("Workbench"),
            self.surface,
        )
        self.assertEqual(translated["key"], center["key"])
        self.assertEqual(translated["native_center_xmlid"], center["native_center_xmlid"])
        home = {
            "menu_xmlid": "scene.contract.workspace_home",
            "entry_target": {"type": "scene", "scene_key": "workspace.home"},
        }
        self.assertTrue(PROJ.is_workspace_home_leaf(home))
        self.assertEqual(
            PROJ.composition_center_for_leaf(home, None, workspace_center=center),
            center,
        )
        self.assertFalse(PROJ.is_workspace_home_leaf({
            "menu_xmlid": "smart_construction_core.menu_sc_project_project",
            "entry_target": {"type": "action"},
        }))
        self.assertEqual(
            PROJ.composition_center_for_leaf(
                {
                    "menu_xmlid": "smart_construction_core.menu_sc_my_work",
                    "policy_group_key": "construction.工作台",
                    "policy_group_label": "工作台",
                    "center_menu_id": 456,
                },
                None,
                workspace_center=center,
            )["key"],
            center["key"],
        )



class RuntimeMenuMetadataBatchTest(unittest.TestCase):
    def fixture(self, fail_batch=False):
        calls = []
        menus = []
        for mid, choices in [(9, ['native.first', 'alias.second']), (4, []), (7, ['native.seven'])]:
            menu = types.SimpleNamespace(id=mid, action=types.SimpleNamespace(id=80),
                                         sc_scenario_exempt=False, child_id=[])
            menu.get_external_id = Mock(return_value={mid: choices[0] if choices else ''})
            menus.append(menu)
        class Menus(list):
            def get_external_id(self):
                calls.append([m.id for m in self])
                if fail_batch: raise RuntimeError('batch unavailable')
                # Native selector owns multi-XMLID choice; no alternate selection.
                return {m.id: {9: 'native.first', 4: '', 7: 'native.seven'}[m.id] for m in self}
        class Scenarios(list):
            def mapped(self, path):
                assert path == 'entry_ids.menu_id'
                return Menus(menus[:2])
        entries = [types.SimpleNamespace(id=i+1, menu_id=menus[i], intent='view', sequence=20-i)
                   for i in [0, 1]]
        scenarios = Scenarios([types.SimpleNamespace(code='archived', name='Archived', active=False,
                                                     sequence=7, entry_ids=entries, owner_center='', enablement_scope='')])
        scenario_model, menu_model = Mock(), Mock()
        for model, records in [(scenario_model, scenarios), (menu_model, Menus(menus))]:
            model.sudo.return_value = model
            model.with_context.return_value = model
            model.search.return_value = records
        menu_model.search.side_effect = lambda domain: (
            Menus([]) if domain == [('sc_direct_platform_kind', '!=', False)] else Menus(menus))
        data_model = Mock()
        native_ids = {'native.first': 9, 'alias.second': 9, 'native.seven': 7}
        data_model._xmlid_to_res_model_res_id.side_effect = (
            lambda reference, raise_if_not_found=False:
            ('ir.ui.menu', native_ids[reference]) if reference in native_ids else (False, False)
        )
        menu_model.browse.side_effect = lambda ids: types.SimpleNamespace(
            exists=lambda: types.SimpleNamespace(ids=[mid for mid in ids if mid in {9, 4, 7}]),
        )
        env = {'sc.product.scenario': scenario_model, 'ir.ui.menu': menu_model,
               'ir.model.data': data_model}
        return env, menus, calls

    def test_native_choice_empty_ids_archived_binding_and_order_match_singletons(self):
        env, menus, calls = self.fixture()
        surface = PROJ.load_runtime_surface(env)
        scope = PROJ.runtime_menu_scope(env, surface)
        self.assertEqual(calls, [[9, 4], [9, 4, 7]])
        for menu in menus: menu.get_external_id.assert_not_called()
        with patch.object(PROJ, '_menu_external_ids', return_value={}):
            original_surface = PROJ.load_runtime_surface(env)
            original_scope = PROJ.runtime_menu_scope(env, original_surface)
        self.assertEqual(surface, original_surface)
        self.assertEqual(scope, original_scope)
        self.assertFalse(surface['scenarios'][0]['active'])
        self.assertEqual(surface['scenarios'][0]['intents']['view'], ['native.first', 'menu:4'])
        self.assertEqual(scope[2][80], ['native.first', 'menu:4', 'native.seven'])
        env['sc.product.scenario'].with_context.assert_called_with(active_test=False)
        env['ir.ui.menu'].with_context.assert_called_with(**{'ir.ui.menu.full_list': True})

    def test_failed_batch_preserves_original_singleton_fallback(self):
        good_env, _, _ = self.fixture()
        expected = PROJ.load_runtime_surface(good_env)
        env, menus, calls = self.fixture(fail_batch=True)
        self.assertEqual(PROJ.load_runtime_surface(env), expected)
        self.assertEqual(calls, [[9, 4]])
        self.assertEqual(menus[0].get_external_id.call_count, 1)
        self.assertEqual(menus[1].get_external_id.call_count, 1)
        with patch.object(PROJ, '_menu_external_ids', return_value={}):
            expected_scope = PROJ.runtime_menu_scope(good_env, expected)
        self.assertEqual(PROJ.runtime_menu_scope(env, expected), expected_scope)

    def test_singleton_failure_keeps_native_id_fallback_without_cross_call_cache(self):
        env, menus, _ = self.fixture(fail_batch=True)
        menus[0].get_external_id.side_effect = RuntimeError('singleton unavailable')
        surface = PROJ.load_runtime_surface(env)
        self.assertEqual(surface['scenarios'][0]['intents']['view'], ['menu:9', 'menu:4'])
        menus[0].get_external_id.side_effect = None
        self.assertEqual(PROJ.load_runtime_surface(env)['scenarios'][0]['intents']['view'],
                         ['native.first', 'menu:4'])

if __name__ == "__main__":
    sys.exit(0 if unittest.main(verbosity=2, exit=False).result.wasSuccessful() else 1)
