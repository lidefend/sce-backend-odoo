#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pure guard for the scenario-center navigation projection.

Exercises ``project_authorized_nav_with_env`` against a fake Odoo environment:
centers come from scenario-entry composition metadata, with delivery-policy
grouping as the fallback for unconfigured entries.
"""
from __future__ import annotations

import ast
import copy
from contextlib import contextmanager
from unittest.mock import patch
import importlib.util
import sys
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
NAV_IDENTITY_SPEC = importlib.util.spec_from_file_location(
    "odoo.addons.smart_core.core.navigation_identity",
    ROOT / "addons/smart_core/core/navigation_identity.py",
)
NAV_IDENTITY = importlib.util.module_from_spec(NAV_IDENTITY_SPEC)
NAV_IDENTITY_SPEC.loader.exec_module(NAV_IDENTITY)
sys.modules["odoo.addons.smart_core.core.navigation_identity"] = NAV_IDENTITY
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
PRODUCT_CENTER_POLICY_NAME = "odoo.addons.smart_core.delivery.product_center_policy"
PRODUCT_CENTER_POLICY_SPEC = importlib.util.spec_from_file_location(
    PRODUCT_CENTER_POLICY_NAME,
    ROOT / "addons/smart_core/delivery/product_center_policy.py",
)
PRODUCT_CENTER_POLICY = importlib.util.module_from_spec(PRODUCT_CENTER_POLICY_SPEC)
sys.modules[PRODUCT_CENTER_POLICY_NAME] = PRODUCT_CENTER_POLICY
PRODUCT_CENTER_POLICY_SPEC.loader.exec_module(PRODUCT_CENTER_POLICY)
PRODUCT_MENU_SOURCE_NAME = (
    "odoo.addons.smart_construction_core.services.product_menu_source"
)
PRODUCT_MENU_SOURCE_SPEC = importlib.util.spec_from_file_location(
    PRODUCT_MENU_SOURCE_NAME,
    ROOT / "addons/smart_construction_core/services/product_menu_source.py",
)
PRODUCT_MENU_SOURCE = importlib.util.module_from_spec(PRODUCT_MENU_SOURCE_SPEC)
sys.modules[PRODUCT_MENU_SOURCE_NAME] = PRODUCT_MENU_SOURCE
PRODUCT_MENU_SOURCE_SPEC.loader.exec_module(PRODUCT_MENU_SOURCE)
ROLE_POLICY_SPEC = importlib.util.spec_from_file_location(
    "odoo.addons.smart_construction_core.core_extension_policy_maps",
    ROOT / "addons/smart_construction_core/core_extension_policy_maps.py",
)
ROLE_POLICY = importlib.util.module_from_spec(ROLE_POLICY_SPEC)
sys.modules[ROLE_POLICY_SPEC.name] = ROLE_POLICY
ROLE_POLICY_SPEC.loader.exec_module(ROLE_POLICY)
SPEC = importlib.util.spec_from_file_location(
    "smart_construction_core.services.scenario_surface_projection",
    ROOT / "addons/smart_construction_core/services/scenario_surface_projection.py",
)
PROJ = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = PROJ
SPEC.loader.exec_module(PROJ)
# Independent fixture facts; no disk catalog supplies expected identities.
FINANCE_CENTER_STABLE_KEY = "construction.center.finance"
PROJECT_CENTER_STABLE_KEY = "construction.center.project"


class _Policy:
    """Explicit installed/published facts for this projection fixture."""
    def __init__(self):
        self.menu_groups = [
            {'center_key': FINANCE_CENTER_STABLE_KEY,
             'native_menu_xmlid': 'smart_construction_core.menu_sc_finance_center',
             'group_label': '财务账款', 'sequence': 50},
            {'center_key': PROJECT_CENTER_STABLE_KEY,
             'native_menu_xmlid': 'smart_construction_core.menu_sc_project_center',
             'group_label': '项目中心', 'sequence': 20},
            {'center_key': 'construction.center.product_configuration',
             'native_menu_xmlid': 'smart_construction_core.menu_sc_business_config_center',
             'group_label': '产品配置', 'sequence': 100},
        ]

    def sudo(self):
        return self

    def search(self, domain, limit=None):
        assert domain == [('product_key', '=', 'construction.standard')]
        assert limit == 1
        return self


class _PublishedPolicyService:
    def __init__(self, env):
        self.env = env

    def get_published_policy(self, *, product_key):
        assert product_key == 'construction.standard'
        return {'menu_groups': copy.deepcopy(self.env.policy.menu_groups)}




class _Menu:
    def __init__(self, menu_id, parent, name, xmlid, sequence=10):
        self.id = menu_id
        self.parent_id = parent
        self.name = name
        self.xmlid = xmlid
        self.sequence = sequence
        self.sc_product_center_id = None

    def get_external_id(self):
        return {self.id: self.xmlid}


class _Menus:
    def __init__(self, by_id):
        self.by_id = by_id

    def sudo(self):
        return self

    def browse(self, ids):
        return _Recordset(self.by_id[int(i)] for i in ids if int(i) in self.by_id)

    def search(self, domain):
        out = []
        for menu in self.by_id.values():
            ok = True
            for field, op, value in domain:
                if field == "parent_id":
                    parent = menu.parent_id
                    pid = parent.id if parent else 0
                    target = value.id if hasattr(value, "id") else value
                    if op == "=" and pid != target:
                        ok = False
            if ok:
                out.append(menu)
        return _Recordset(out)


class _Recordset(list):
    def exists(self):
        return self


class _Entry:
    def __init__(
        self,
        menu,
        scenario,
        sequence=10,
        *,
        center_key="",
        center_name="",
        center_sequence=10,
    ):
        self.menu_id = menu
        self.scenario_id = scenario
        self.sequence = sequence
        self.center_key = center_key
        self.center_name = center_name
        self.center_sequence = center_sequence

    @property
    def intent(self):
        return "handle"


class _Entries:
    def __init__(self, entries):
        self.entries = entries

    def sudo(self):
        return self

    def search(self, _domain):
        return self.entries


class _Scenario:
    def __init__(self, code, name, active=True, sequence=10):
        self.code = code
        self.name = name
        self.active = active
        self.sequence = sequence


class _Env:
    def __init__(self):
        self.policy = _Policy()
        root = _Menu(1, None, "智慧施工管理平台", "smart_construction_core.menu_sc_root")
        finance = _Menu(10, root, "财务账款", "smart_construction_core.menu_sc_finance_center", 50)
        project = _Menu(20, root, "项目中心", "smart_construction_core.menu_sc_project_center", 20)
        administration = _Menu(30, root, "行政中心", "smart_construction_core.menu_sc_hr_admin_center", 90)
        product_configuration = _Menu(40, root, "产品配置", "smart_construction_core.menu_sc_business_config_center", 100)
        self.menus = {
            1: root,
            10: finance,
            20: project,
            30: administration,
            40: product_configuration,
            101: _Menu(101, finance, "付款申请", "smart_construction_core.menu_sc_user_payment_apply"),
            201: _Menu(201, project, "未配置入口", "smart_construction_core.menu_sc_unconfigured"),
            301: _Menu(301, administration, "用户账号", "smart_construction_core.menu_sc_runtime_user_management"),
            401: _Menu(401, product_configuration, "表单配置", "smart_construction_core.menu_sc_business_config_workbench"),
        }
        payment = _Scenario("payment.capital", "付款与资金办理")
        self.entries = _Entries([
            _Entry(
                self.menus[101],
                payment,
                center_key=FINANCE_CENTER_STABLE_KEY,
                center_name="财务账款",
                center_sequence=50,
            )
        ])

    def __getitem__(self, key):
        if key == "sc.product.policy":
            return self.policy
        if key == "ir.ui.menu":
            return _Menus(self.menus)
        if key == "sc.product.scenario.entry":
            return self.entries
        raise KeyError(key)

    def ref(self, xmlid, raise_if_not_found=True):
        for menu in self.menus.values():
            if menu.xmlid == xmlid:
                return menu
        if raise_if_not_found:
            raise ValueError(xmlid)
        return None


def _leaf(
    menu_id,
    action_id,
    label,
    xmlid,
    *,
    policy_group_key="",
    policy_group_label="",
    sequence=1000,
):
    return {
        "menu_id": menu_id,
        "action_id": action_id,
        "route": f"/a/{action_id}?menu_id={menu_id}",
        "label": label,
        "menu_xmlid": xmlid,
        "model": "test.model",
        "view_modes": ["tree"],
        "sequence": sequence,
        "policy_group_key": policy_group_key,
        "policy_group_label": policy_group_label,
        "children": [],
    }


@contextmanager
def _canonical_projection():
    # Actual builders and validator; only ORM initialization is omitted.
    with patch.dict(sys.modules):
        package = types.ModuleType("odoo.addons.smart_core.core")
        package.__path__ = []
        sys.modules[package.__name__] = package
        for name in ("navigation_entry_target", "source_authority", "delivery_menu_defaults"):
            spec = importlib.util.spec_from_file_location(
                "odoo.addons.smart_core.core." + name,
                ROOT / "addons/smart_core/core" / (name + ".py"))
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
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
        yield


def _canonical_leaves(nodes):
    return [node for node in nodes if not node.get("children")] + [
        leaf for node in nodes for leaf in _canonical_leaves(node.get("children") or [])]


class ScenarioCenterProjectionGuard(unittest.TestCase):
    def setUp(self):
        service_module = types.ModuleType('odoo.addons.smart_core.delivery.product_policy_service')
        service_module.ProductPolicyService = _PublishedPolicyService
        patcher = patch.dict(sys.modules, {service_module.__name__: service_module})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_unbound_direct_configuration_survives_disabled_center(self):
        env = _Env()
        leaf = _leaf(
            401,
            4011,
            "表单配置",
            "smart_construction_core.menu_sc_business_config_workbench",
            policy_group_key="platform.config",
            policy_group_label="产品配置",
        )
        leaf.update({
            "delivery_bucket": "delivery_business_config",
            "entry_target": {
                "type": "compatibility",
                "delivery_scope": "configuration",
            },
            "policy_center_key": "construction.center.product_configuration",
            "policy_center_label": "产品配置",
            "policy_center_sequence": 110,
        })
        authority = {
            "admin_actions": [dict(leaf)],
            "scenario_composition": {
                "center_enablement": {
                    "construction.center.product_configuration": False,
                },
                "selected_by_menu": {
                    "401": {
                        "location": "exempt",
                        "scenario_active": False,
                        "direct_exempt": True,
                        "direct_platform_kind": "configuration",
                        "available_scenario_keys": [],
                    },
                },
            },
        }
        before = copy.deepcopy(authority)
        with _canonical_projection():
            result = PROJ.project_authorized_nav_with_env(
                env,
                [leaf],
                authority,
            )
        leaves = _canonical_leaves(result["nav"])
        self.assertEqual(
            [node["label"] for node in result["nav"]],
            ["业务场景", "产品配置"],
        )
        self.assertEqual(
            [
                row["canonical_navigation"]["menu_id"]
                for row in leaves
                if row["canonical_navigation"]["menu_id"]
            ],
            [401],
        )
        direct_leaf = next(
            row for row in leaves
            if row["canonical_navigation"]["menu_id"] == 401
        )
        self.assertEqual(
            direct_leaf["canonical_navigation"]["route"],
            "/a/4011?menu_id=401",
        )
        self.assertEqual(authority, before)

    def test_role_authorization_placements_are_context_only(self):
        env = _Env()
        role_routes = [
            _leaf(401, 4011, "企业角色分配", "smart_construction_core.menu_user_role_assignment"),
            _leaf(402, 4021, "角色授权调整", "smart_construction_core.menu_business_role_change"),
        ]
        authority = {
            "contextual_actions": copy.deepcopy(role_routes),
            "primary_actions": copy.deepcopy(role_routes),
        }
        before = copy.deepcopy(authority)
        with _canonical_projection():
            result = PROJ.project_authorized_nav_with_env(env, role_routes[:1], authority)
        self.assertTrue(result["ok"], result)
        self.assertEqual(_canonical_leaves(result["nav"]), [])
        self.assertEqual(authority, before)

    def test_existing_navigation_identity_survives_other_executable_actions(self):
        env = _Env()
        published = _leaf(101, 946, "Published", env.menus[101].xmlid)
        published["route"] = "/s/published.payment"
        others = [_leaf(101, action, "Context", env.menus[101].xmlid)
                  for action in (870, 785, 876)]
        for bucket in ("contextual_actions", "admin_actions", "primary_actions", "role_home_actions"):
            for rows in (others, list(reversed(others))):
                with self.subTest(bucket=bucket, order=[row["action_id"] for row in rows]):
                    authority = {"primary_actions": [dict(published)]}
                    authority.setdefault(bucket, []).extend(rows)
                    before = copy.deepcopy(authority)
                    with _canonical_projection():
                        result = PROJ.project_authorized_nav_with_env(env, [published], authority)
                    leaves = _canonical_leaves(result["nav"])
                    self.assertEqual(len(leaves), 1)
                    self.assertEqual(leaves[0]["canonical_navigation"]["menu_id"], 101)
                    self.assertEqual(leaves[0]["canonical_navigation"]["route"], "/s/published.payment")
                    self.assertEqual(result["tree"]["centers"][0]["scenarios"][0]["entries"][0]["action_id"], 946)
                    self.assertEqual(authority, before)

    def test_supplement_requires_navigation_authority_and_unique_menu_identity(self):
        env = _Env()
        rows = [_leaf(101, action, "Entry", env.menus[101].xmlid) for action in (870, 946)]
        for bucket in ("contextual_actions", "admin_actions"):
            with self.subTest(bucket=bucket), _canonical_projection():
                result = PROJ.project_authorized_nav_with_env(env, [], {bucket: rows[:1]})
                self.assertEqual(result["nav"], [])
        for reverse in (False, True):
            authority = {"primary_actions": list(reversed(rows)) if reverse else rows}
            env.menus[101].action = types.SimpleNamespace(id=946)
            with self.subTest(reverse=reverse), _canonical_projection():
                result = PROJ.project_authorized_nav_with_env(env, [], authority)
                leaves = _canonical_leaves(result["nav"])
                self.assertEqual(len(leaves), 1)
                self.assertEqual(leaves[0]["canonical_navigation"]["route"], "/a/946?menu_id=101")
            env.menus[101].action = types.SimpleNamespace(id=999)
            with _canonical_projection():
                result = PROJ.project_authorized_nav_with_env(env, [], authority)
                self.assertEqual(result["nav"], [])
                self.assertEqual(result["diagnostics"]["ambiguous_primary_menu_ids"], [101])
        env.menus[101].action = types.SimpleNamespace(id=946)
        for primary, home in ((rows[:1], rows[1:]), (rows[1:], rows[:1])):
            with _canonical_projection():
                result = PROJ.project_authorized_nav_with_env(env, [], {
                    "primary_actions": primary, "role_home_actions": home})
                leaves = _canonical_leaves(result["nav"])
                self.assertEqual(len(leaves), 1)
                self.assertEqual(leaves[0]["canonical_navigation"]["route"], "/a/946?menu_id=101")
        # A single authorized role-home candidate remains discoverable even if
        # the published action differs from the native metadata reference.
        with _canonical_projection():
            result = PROJ.project_authorized_nav_with_env(env, [], {"role_home_actions": rows[:1]})
            self.assertEqual(_canonical_leaves(result["nav"])[0]["canonical_navigation"]["route"], "/a/870?menu_id=101")

    def test_center_comes_from_scenario_composition_and_policy_fallback(self):
        env = _Env()
        nav = [
            _leaf(101, 1011, "付款申请", "smart_construction_core.menu_sc_user_payment_apply"),
            _leaf(
                201,
                2011,
                "未配置入口",
                "smart_construction_core.menu_sc_unconfigured",
                policy_group_key="policy.project_center",
                policy_group_label="项目中心",
            ),
        ]
        result = PROJ.project_authorized_nav_with_env(env, nav, {})
        self.assertTrue(result["ok"])
        centers = {center["key"]: center for center in result["tree"]["centers"]}
        self.assertIn(FINANCE_CENTER_STABLE_KEY, centers)
        self.assertIn("policy.project_center", centers)
        finance = centers[FINANCE_CENTER_STABLE_KEY]
        self.assertEqual(finance["scenarios"][0]["key"], "payment.capital")
        self.assertEqual(finance["scenarios"][0]["entries"][0]["configured"], True)
        project = centers["policy.project_center"]
        self.assertEqual(project["entries"][0]["configured"], False)

    def test_disabled_scenario_keeps_authorized_entry_unconfigured(self):
        env = _Env()
        env.entries = _Entries([_Entry(
            env.menus[101],
            _Scenario("payment.capital", "付款与资金办理", active=False),
            center_key=FINANCE_CENTER_STABLE_KEY,
            center_name="财务账款",
            center_sequence=50,
        )])
        nav = [_leaf(101, 1011, "付款申请", "smart_construction_core.menu_sc_user_payment_apply")]
        result = PROJ.project_authorized_nav_with_env(env, nav, {})
        centers = result["tree"]["centers"]
        finance = next(c for c in centers if c["key"] == FINANCE_CENTER_STABLE_KEY)
        self.assertEqual(finance["scenarios"], [])
        self.assertEqual(finance["entries"][0]["configured"], False)

    def test_shared_capability_is_projected_once_at_selected_tenant_placement(self):
        env = _Env()
        primary = env.entries.entries[0]
        alternative = _Entry(
            env.menus[101],
            _Scenario("cost.budget", "成本与预算管理", sequence=20),
            sequence=20,
            center_key=PROJECT_CENTER_STABLE_KEY,
            center_name=env.menus[20].name,
            center_sequence=env.menus[20].sequence,
        )
        env.entries = _Entries([primary, alternative])
        authority = {
            "primary_actions": [{
                "menu_id": 101,
                "action_id": 1011,
                "menu_xmlid": env.menus[101].xmlid,
            }],
            "scenario_composition": {
                "selected_by_menu": {
                    "101": {
                        "location": "scenario",
                        "scenario_key": "payment.capital",
                        "scenario_name": "付款与资金办理",
                        "scenario_sequence": 10,
                        "sequence": 10,
                        "entry_id": 1,
                        "intent": "handle",
                        "center_key": FINANCE_CENTER_STABLE_KEY,
                        "center_name": env.menus[10].name,
                        "center_sequence": env.menus[10].sequence,
                    }
                },
                "shared_by_menu": {
                    "101": [{
                        "scenario_key": "cost.budget",
                        "scenario_name": "成本与预算管理",
                        "center_key": PROJECT_CENTER_STABLE_KEY,
                    }]
                },
            },
        }
        nav = [_leaf(101, 1011, "付款申请", env.menus[101].xmlid)]
        result = PROJ.project_authorized_nav_with_env(env, nav, authority)
        centers = result["tree"]["centers"]
        self.assertEqual(len(centers), 1)
        self.assertEqual(centers[0]["key"], FINANCE_CENTER_STABLE_KEY)
        self.assertEqual(len(centers[0]["scenarios"]), 1)
        self.assertEqual(centers[0]["scenarios"][0]["key"], "payment.capital")
        self.assertEqual(len(centers[0]["scenarios"][0]["entries"]), 1)
        self.assertEqual(result["diagnostics"]["shared_capability_count"], 1)
        self.assertEqual(
            result["diagnostics"]["shared_capability_placements"]["101"][0]["scenario_key"],
            "cost.budget",
        )

    def test_stable_center_identity_fallback_for_native_core_menus(self):
        # External menus retain a database association even after center rename
        # makes the legacy delivery group's label lookup return no center ID.
        env = _Env()
        account_root = _Menu(999, None, "Invoicing", "account.menu_finance")
        account_menu = _Menu(1001, account_root, "Journal Entries", "account.menu_action_move_journal_line_form")
        env.menus[999] = account_root
        env.menus[1001] = account_menu
        account_menu.sc_product_center_id = env.menus[10]
        env.menus[10].name = "Renamed accounting center"
        env.entries = _Entries([_Entry(
            account_menu,
            _Scenario("accounting.management", "会计核算"),
            center_key=FINANCE_CENTER_STABLE_KEY,
            center_name="财务账款",
            center_sequence=50,
        )])
        leaf = dict(_leaf(1001, 10011, "日记账分录", "account.menu_action_move_journal_line_form"))
        center_group = {
            "label": "财务账款",
            "menu_id": 900,
            "canonical_navigation": {"menu_id": 0},
            "children": [leaf],
        }
        nav = [{"label": "系统菜单", "children": [center_group]}]
        result = PROJ.project_authorized_nav_with_env(env, nav, {})
        centers = result["tree"]["centers"]
        finance = next(c for c in centers if c["key"] == FINANCE_CENTER_STABLE_KEY)
        self.assertEqual(finance["scenarios"][0]["key"], "accounting.management")
        self.assertEqual(finance["name"], "财务账款")

    def test_generic_published_center_is_not_limited_to_construction_aliases(self):
        env = _Env()
        leaf = {
            **_leaf(101, 1011, "Published reports", env.menus[101].xmlid),
            "policy_center_key": "acme.center.reporting",
            "policy_center_label": "Published reports",
            "policy_center_sequence": 0,
        }
        center = PROJ.composition_center_for_leaf(
            leaf,
            {
                "center_key": "construction.center.project",
                "center_name": "Current live project",
                "center_sequence": 99,
            },
        )
        self.assertEqual(center["key"], "acme.center.reporting")
        self.assertEqual(center["name"], "Published reports")
        self.assertEqual(center["sequence"], 0)
        self.assertTrue(center["published_center"])

    def test_moved_native_menu_does_not_change_composed_center(self):
        env = _Env()
        env.menus[101].parent_id = env.menus[20]
        env.menus[101].sc_product_center_id = env.menus[10]
        nav = [{"label": "System", "children": [{
            "label": "Old center", "canonical_navigation": {"menu_id": 10},
            "children": [_leaf(101, 1011, "Payment", env.menus[101].xmlid)],
        }]}]
        centers = PROJ.project_authorized_nav_with_env(env, nav, {})["tree"]["centers"]
        self.assertEqual([c["key"] for c in centers], [FINANCE_CENTER_STABLE_KEY])

    def test_entry_sequence_and_stable_tie_breaker(self):
        env = _Env()
        env.menus[201].parent_id = env.menus[10]
        scenario = env.entries.entries[0].scenario_id
        env.entries = _Entries([
            _Entry(
                env.menus[101],
                scenario,
                9,
                center_key=FINANCE_CENTER_STABLE_KEY,
                center_name=env.menus[10].name,
                center_sequence=env.menus[10].sequence,
            ),
            _Entry(
                env.menus[201],
                scenario,
                0,
                center_key=FINANCE_CENTER_STABLE_KEY,
                center_name=env.menus[10].name,
                center_sequence=env.menus[10].sequence,
            ),
        ])
        nav = [_leaf(101, 1011, "A", env.menus[101].xmlid), _leaf(201, 2011, "Z", env.menus[201].xmlid)]
        def entries():
            return PROJ.project_authorized_nav_with_env(env, nav, {})["tree"]["centers"][0]["scenarios"][0]["entries"]
        self.assertEqual([e["menu_id"] for e in entries()], [201, 101])
        self.assertEqual(entries()[0]["sequence"], 0)
        env.entries.entries[0].sequence = 0
        self.assertEqual([e["menu_id"] for e in entries()], [201, 101])  # XMLID, not label

    def test_direct_entry_order_uses_native_menu_sequence(self):
        env = _Env()
        env.entries = _Entries([])
        env.menus[201].parent_id = env.menus[10]
        env.menus[201].sequence = 0
        nav = [
            _leaf(
                101,
                1011,
                "A",
                env.menus[101].xmlid,
                policy_group_key=env.menus[10].xmlid,
                policy_group_label=env.menus[10].name,
            ),
            _leaf(
                201,
                2011,
                "Z",
                env.menus[201].xmlid,
                policy_group_key=env.menus[10].xmlid,
                policy_group_label=env.menus[10].name,
            ),
        ]
        entries = PROJ.project_authorized_nav_with_env(env, nav, {})["tree"]["centers"][0]["entries"]
        self.assertEqual([e["menu_id"] for e in entries], [201, 101])

    def test_policy_centers_use_native_primary_center_sequence(self):
        env = _Env()
        nav = [
            _leaf(
                401,
                4011,
                "表单配置",
                env.menus[401].xmlid,
                policy_group_key="catalog.产品配置",
                policy_group_label="产品配置",
            ),
            _leaf(
                301,
                3011,
                "用户账号",
                env.menus[301].xmlid,
                policy_group_key="catalog.行政中心",
                policy_group_label="行政中心",
            ),
        ]
        centers = PROJ.project_authorized_nav_with_env(env, nav, {})["tree"]["centers"]
        self.assertEqual(
            [(center["name"], center["sequence"]) for center in centers],
            [("行政中心", 90), ("产品配置", 100)],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
