# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from unittest.mock import patch
from pathlib import Path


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
core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
core_pkg.__path__ = [str(SMART_CORE_DIR / "core")]

delivery_menu_defaults = _load_module(
    "odoo.addons.smart_core.core.delivery_menu_defaults",
    SMART_CORE_DIR / "core" / "delivery_menu_defaults.py",
)
_load_module(
    "odoo.addons.smart_core.core.source_authority",
    SMART_CORE_DIR / "core" / "source_authority.py",
)
_load_module(
    "odoo.addons.smart_core.delivery.menu_delivery_convergence_service",
    SMART_CORE_DIR / "delivery" / "menu_delivery_convergence_service.py",
)
menu_service = _load_module(
    "odoo.addons.smart_core.delivery.menu_service",
    SMART_CORE_DIR / "delivery" / "menu_service.py",
)


class TestDeliveryMenuEntryTarget(unittest.TestCase):
    def test_exact_primary_entry_is_distinct_from_model_discovery(self):
        chosen = {
            "menu_xmlid": "fixture.chosen",
            "action_xmlid": "fixture.action",
            "model": "fixture.settlement",
            "group_key": "fixture.finance",
        }
        sibling = {**chosen, "menu_xmlid": "fixture.sibling"}
        policy = {
            "primary_menu_xmlids": [chosen["menu_xmlid"]],
            "model_blocklist": [chosen["model"]],
            "model_prefix_blocklist": ["fixture."],
        }
        allowed = menu_service.MenuService._role_surface_menu_allowed
        self.assertTrue(allowed(chosen, policy))
        self.assertFalse(allowed(sibling, policy))
        for field, value in (
            ("menu_blocklist_xmlids", chosen["menu_xmlid"]),
            ("denied_menu_xmlids", chosen["menu_xmlid"]),
            ("action_blocklist_xmlids", chosen["action_xmlid"]),
            ("group_key_blocklist", chosen["group_key"]),
        ):
            with self.subTest(field=field):
                self.assertFalse(allowed(chosen, {**policy, field: [value]}))

    def test_action_group_intersection_filters_native_nav_and_route(self):
        class GroupSet:
            def __init__(self, ids):
                self.ids = set(ids)

            def __and__(self, other):
                return GroupSet(self.ids & set(other.ids))

            def __bool__(self):
                return bool(self.ids)

        class Action:
            id = 601
            name = 'Expense'
            _name = 'ir.actions.act_window'
            active = True
            res_model = 'res.partner'
            view_mode = 'tree,form'
            groups_id = GroupSet({7})
            view_id = None
            domain = '[]'
            context = "{}"

            def sudo(self):
                return self

        class Model:
            def sudo(self):
                return self

            def browse(self, _value):
                return self

            def exists(self):
                return Action()

            def check_access_rights(self, _operation, raise_exception=False):
                return True

        action_record = Action()
        menu_record = types.SimpleNamespace(id=501, _name="ir.ui.menu", action=action_record, groups_id=GroupSet(set()))
        menu_record.sudo = lambda: menu_record

        class Env(dict):
            user = None

            def ref(self, xmlid, raise_if_not_found=False):
                return {'test.action_expense': action_record, 'test.expense': menu_record}.get(xmlid)

        service = menu_service.MenuService(Env({
            'ir.actions.act_window': Model(),
            'res.partner': Model(),
        }))
        service.env.user = types.SimpleNamespace(groups_id=GroupSet({8}))
        row = {
            'menu_id': 501, 'action_id': 601, 'action_exists': True,
            'action_model': 'ir.actions.act_window',
            'menu_xmlid': 'test.expense', 'name': 'Expense',
        }
        fact = {
            'menu_id': 501, 'name': 'Expense', 'menu_xmlid': 'test.expense',
            'action_id': 601, 'action_model': 'ir.actions.act_window',
            'action_meta': {'res_model': 'res.partner', 'view_mode': 'tree,form'},
            'children': [],
        }
        nodes = menu_service.MenuService._menu_fact_tree_as_native([fact])
        self.assertEqual(nodes[0]['action_model'], 'ir.actions.act_window')
        self.assertEqual(service._filter_native_action_groups(nodes), [])
        native_nodes = [{
            'menu_id': 501,
            'name': 'Expense',
            'menu_xmlid': 'test.expense',
            'action_id': 601,
            'action_type': 'ir.actions.act_window',
            'children': [],
            'meta': {
                'menu_id': 501,
                'menu_xmlid': 'test.expense',
                'action_id': 601,
                'action_type': 'ir.actions.act_window',
            },
        }]
        self.assertEqual(service._filter_native_action_groups(native_nodes), [])
        denied_parents = [{
            'menu_id': 501,
            'name': 'Expense',
            'menu_xmlid': 'test.expense',
            'action_id': 601,
            'action_type': 'ir.actions.act_window',
            'model': 'res.partner',
            'action_xmlid': 'test.action_expense',
            'route': '/a/601',
            'children': [{
                'menu_id': 502,
                'name': 'Allowed child',
                'menu_xmlid': 'test.allowed_child',
                'children': [],
            }],
        }]
        filtered_parent = service._filter_native_action_groups(denied_parents)
        self.assertEqual(len(filtered_parent), 1)
        self.assertEqual(filtered_parent[0]['children'][0]['menu_id'], 502)
        for key in ('action_id', 'action_type', 'action_xmlid', 'model', 'route'):
            self.assertNotIn(key, filtered_parent[0])
        with patch.object(menu_service, 'can_discover_platform_capabilities', return_value=False):
            self.assertFalse(service._policy_menu_user_authorized(
                {
                    'menu_id': 501,
                    'menu_xmlid': 'test.expense',
                    'action_id': 601,
                    'action_xmlid': 'test.action_expense',
                },
                {'ids': {501}, 'xmlids': {'test.expense'}, 'scenes': set(), 'routes': set()},
            ))
        self.assertIsNone(service._route_entry_from_menu(
            row, route_kind='PRIMARY_NAV', source='native',
            action_xmlids={('ir.actions.act_window', 601): 'test.action_expense'},
        ))
        self.assertIsNone(service._route_entry_from_action_spec({
            'menu_xmlid': 'test.expense',
            'action_xmlid': 'test.action_expense',
            'allowed_operation': 'read',
        }, route_kind='CONTEXTUAL_ROUTE'))

        service.env.user.groups_id = GroupSet({7})
        filtered = service._filter_native_action_groups(nodes)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0]['action_id'], 601)
        filtered_native = service._filter_native_action_groups(native_nodes)
        self.assertEqual(len(filtered_native), 1)
        self.assertEqual(filtered_native[0]['action_id'], 601)
        self.assertIsNotNone(service._route_entry_from_menu(
            row, route_kind='PRIMARY_NAV', source='native',
            action_xmlids={('ir.actions.act_window', 601): 'test.action_expense'},
        ))
        self.assertIsNotNone(service._route_entry_from_action_spec({
            'menu_xmlid': 'test.expense',
            'action_xmlid': 'test.action_expense',
            'allowed_operation': 'read',
        }, route_kind='CONTEXTUAL_ROUTE'))

        # A valid action cannot authorize a missing or differently bound menu.
        self.assertIsNone(service._route_entry_from_action_spec({
            'menu_xmlid': 'test.missing', 'action_xmlid': 'test.action_expense',
        }, route_kind='CONTEXTUAL_ROUTE'))
        menu_record.action = Action()
        self.assertIsNone(service._route_entry_from_action_spec({
            'menu_xmlid': 'test.expense', 'action_xmlid': 'test.action_expense',
        }, route_kind='CONTEXTUAL_ROUTE'))

        spec = {'menu_xmlid': 'test.expense', 'action_xmlid': 'test.action_expense'}
        self.assertIsNotNone(service._route_entry_from_action_spec(
            spec, route_kind='CONTEXTUAL_ROUTE', allow_declared_carrier=True,
        ))
        menu_record.action.groups_id = GroupSet({9})
        self.assertIsNone(service._route_entry_from_action_spec(
            spec, route_kind='CONTEXTUAL_ROUTE', allow_declared_carrier=True,
        ))
        menu_record.action.groups_id = GroupSet({7})
        with patch.object(service, '_action_is_runtime_allowed',
                          side_effect=lambda action, operation: action is action_record):
            self.assertIsNone(service._route_entry_from_action_spec(
                spec, route_kind='CONTEXTUAL_ROUTE', allow_declared_carrier=True,
            ))

    def test_native_configuration_scope_survives_route_publication(self):
        action = types.SimpleNamespace(id=601, name='Setup', _name='ir.actions.act_window')
        model = types.SimpleNamespace(sudo=lambda: model, browse=lambda value: model, exists=lambda: action)
        service = menu_service.MenuService({'ir.actions.act_window': model})
        base = {'menu_id': 501, 'action_id': 601, 'action_exists': True,
                'action_model': 'ir.actions.act_window', 'menu_xmlid': 'test.setup', 'name': 'Setup'}
        for scope, expected in [('', False), ("'sc_delivery_scope': 'configuration',", True),
                                ("'sc_delivery_scope': 'unknown',", False)]:
            context = "{" + scope + "'sc_web_surface': 'business_config'}"
            with patch.object(service, '_action_is_runtime_allowed', return_value=True):
                entry = service._route_entry_from_menu(dict(base, action_meta={'context': context}),
                    route_kind='PRIMARY_NAV', source='native', action_xmlids={('ir.actions.act_window', 601): 'test.action'})
            self.assertEqual(entry.get('delivery_bucket') == 'delivery_business_config', expected)
            authority = service.filter_route_authority_by_publication({'primary_actions': [entry]},
                filter_nodes=lambda nodes: [n for n in nodes if n['meta'].get('delivery_bucket') == 'delivery_business_config'])
            self.assertEqual(bool(authority['primary_actions']), expected)
            with patch.object(service, '_action_is_runtime_allowed', return_value=False):
                self.assertIsNone(service._route_entry_from_menu(dict(base, action_meta={'context': context}),
                    route_kind='PRIMARY_NAV', source='native'))

    def test_closed_edition_retains_only_declared_native_config_surfaces(self):
        service = menu_service.MenuService(object())
        declared = {'menu_id': 501, 'action_id': 601, 'menu_xmlid': 'test.setup',
                    'menu_key': 'test.setup', 'label': 'Setup',
                    'scene_source': 'native_business_config_menu_projection',
                    'entry_target': {'type': 'admin_surface', 'surface': 'business_config', 'delivery_scope': 'configuration'}}
        ordinary = dict(declared, menu_id=502, action_id=602, menu_xmlid='test.other', menu_key='test.other', entry_target={})
        groups = [{'group_key': 'platform.config', 'group_label': 'Configuration', 'menus': [declared, ordinary]}]
        with patch.object(menu_service, 'native_config_delivery_groups', return_value=groups), \
             patch.object(service, '_authorization_native_nav', return_value=[]), \
             patch.object(service, '_native_group_config_menu_ids_by_label', return_value={}):
            nav = service.build_nav(policy={'menu_groups': []}, role_surface=self._runtime_role_surface('business_config_admin'), native_nav=[])
        self.assertEqual(set(service._walk_nav_action_refs(nav)), {(501, 601)})

    def test_web_surface_entry_target_projects_only_declared_fields(self):
        target = menu_service.build_web_surface_entry_target(
            "{'sc_web_surface': 'business_config',"
            " 'business_config_root_menu_xmlid': 'smart_construction_core.menu_sc_root'}",
            menu_id=431,
            action_id=737,
            model="ui.business.config.contract",
            view_modes=["tree", "form"],
        )
        self.assertEqual(target["type"], "admin_surface")
        self.assertEqual(target["surface"], "business_config")
        self.assertEqual(target["route"], "/admin/business-config")
        self.assertEqual(target["root_menu_xmlid"], "smart_construction_core.menu_sc_root")
        self.assertEqual(target["compatibility_refs"]["menu_id"], 431)
        self.assertEqual(target["compatibility_refs"]["action_id"], 737)
        # An action that declares no web surface at all stays on the
        # compatibility path; only a partial declaration is a contract defect.
        self.assertEqual(menu_service.build_web_surface_entry_target(""), {})
        self.assertEqual(menu_service.build_web_surface_entry_target("{'search_default_visible': 1}"), {})
        self.assertEqual(menu_service.build_web_surface_entry_target({}), {})

    def test_partial_web_surface_declaration_is_an_explicit_gap_target(self):
        # A route spelling is no longer a declaration source at all.
        with self.assertRaisesRegex(ValueError, "ROUTE_FACT_DECLARATION_FORBIDDEN"):
            menu_service.build_web_surface_entry_target(
                "{'sc_web_route': '/admin/business-config'}"
            )

        surface_only = menu_service.build_web_surface_entry_target(
            "{'sc_web_surface': 'business_config'}"
        )
        self.assertEqual(surface_only["type"], "admin_surface")
        self.assertEqual(surface_only["surface"], "business_config")
        self.assertEqual(surface_only["route"], "/admin/business-config")

        config_scope = menu_service.build_web_surface_entry_target(
            "{'sc_delivery_scope': 'configuration'}",
            menu_id=713,
            action_id=961,
            model="res.company",
            view_modes=["form"],
        )
        self.assertEqual(config_scope["type"], "compatibility")
        self.assertEqual(config_scope["route"], "/a/961?menu_id=713")
        self.assertEqual(config_scope["delivery_scope"], "configuration")

        # A declaration the static parser cannot read must not be dropped
        # either: the keys are present, so the target stays explicit.
        unparsed = menu_service.build_web_surface_entry_target(
            "{'sc_web_surface': MODEL_SURFACE}"
        )
        self.assertEqual(unparsed["type"], "admin_surface")
        self.assertEqual(unparsed["surface"], "")
        self.assertEqual(unparsed["route"], "")

    def test_final_routes_are_derived_from_the_scenario_composed_identity(self):
        nav = [{
            "key": "menu_714",
            "label": "我的工作",
            "menu_id": 714,
            "action_id": 962,
            "route": "/a/962?menu_id=714",
            "scene_key": "my_work.workspace",
            "entry_target": {
                "type": "scene",
                "scene_key": "my_work.workspace",
                "route": "/a/962?menu_id=714",
            },
            "meta": {
                "menu_id": 714,
                "action_id": 962,
                "route": "/a/962?menu_id=714",
                "scene_key": "my_work.workspace",
            },
        }]
        authority = {
            "primary_actions": [{
                "menu_id": 714,
                "action_id": 962,
                "route": "/a/962?menu_id=714",
            }],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
        }

        projected_nav, projected_authority = (
            menu_service.MenuService.project_final_navigation_routes(nav, authority)
        )

        node = projected_nav[0]
        self.assertEqual(node["route"], "/s/my_work.workspace")
        self.assertEqual(node["meta"]["route"], "/s/my_work.workspace")
        self.assertEqual(node["entry_target"]["route"], "/s/my_work.workspace")
        self.assertEqual(
            projected_authority["primary_actions"][0]["route"],
            "/s/my_work.workspace",
        )
        self.assertEqual(
            projected_authority["primary_actions"][0]["entry_target"]["scene_key"],
            "my_work.workspace",
        )
        product_policy = menu_service.MenuService.project_navigation_product_policy(
            projected_nav,
            product_key="construction.standard",
            edition_key="standard",
            role_code="business_full",
            role_codes=["business_full"],
        )
        self.assertEqual(product_policy["source"], "scenarioized_navigation.nav")
        self.assertEqual(product_policy["entry_count"], 1)
        self.assertEqual(product_policy["action_entry_count"], 1)
        self.assertEqual(product_policy["scene_entry_count"], 1)
        self.assertEqual(product_policy["entries"][0]["route"], "/s/my_work.workspace")
        self.assertEqual(product_policy["entries"][0]["scene_key"], "my_work.workspace")

    def test_final_route_preserves_an_explicit_admin_surface(self):
        nav = [{
            "key": "scenario.entry.431.808",
            "label": "表单配置",
            "menu_id": 431,
            "action_id": 808,
            "route": "/s/entry.smart_construction_core.menu_sc_business_config_workbench",
            "scene_key": "entry.smart_construction_core.menu_sc_business_config_workbench",
            "entry_target": {
                "type": "admin_surface",
                "surface": "business_config",
                "route": "/admin/business-config",
            },
            "meta": {
                "menu_id": 431,
                "action_id": 808,
                "route": "/s/entry.smart_construction_core.menu_sc_business_config_workbench",
                "scene_key": "entry.smart_construction_core.menu_sc_business_config_workbench",
                "entry_target": {
                    "type": "admin_surface",
                    "surface": "business_config",
                    "route": "/admin/business-config",
                },
            },
            "children": [],
        }]
        authority = {
            "primary_actions": [],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [{
                "menu_id": 431,
                "action_id": 808,
                "route": "/admin/business-config",
                "entry_target": {
                    "type": "admin_surface",
                    "surface": "business_config",
                    "route": "/admin/business-config",
                },
            }],
            "menu_containers": [],
        }

        projected_nav, projected_authority = (
            menu_service.MenuService.project_final_navigation_routes(nav, authority)
        )

        node = projected_nav[0]
        self.assertEqual(node["route"], "/admin/business-config")
        self.assertEqual(node["entry_target"]["type"], "admin_surface")
        self.assertEqual(
            projected_authority["admin_actions"][0]["route"],
            "/admin/business-config",
        )
        self.assertNotIn("scene_key", node)

        stale_node = dict(nav[0], entry_target={
            "type": "scene", "scene_key": nav[0]["scene_key"],
        })
        reconciled, _ = menu_service.MenuService.project_final_navigation_routes([stale_node], authority)
        self.assertEqual(reconciled[0]["entry_target"]["type"], "admin_surface")
        self.assertEqual(reconciled[0]["route"], "/admin/business-config")

    def test_final_routes_do_not_publish_unbacked_directory_routes(self):
        nav = [{
            "key": "group:smart_construction_core.menu_sc_project_center",
            "label": "项目中心",
            "menu_id": 305,
            "config_menu_id": 305,
            "route": "/m/305",
            "meta": {
                "menu_id": 305,
                "route": "/m/305",
            },
            "canonical_navigation": {
                "schema_version": "1.0",
                "route": "/m/305",
                "authority": {
                    "state": "container",
                    "source": "system.init.navigation.nav",
                    "key": "container:305",
                },
            },
            "children": [{
                "key": "scenario.entry.469.676",
                "label": "项目看板",
                "menu_id": 469,
                "action_id": 676,
                "scene_key": "project.dashboard",
                "route": "/a/676?menu_id=469",
                "meta": {
                    "menu_id": 469,
                    "action_id": 676,
                    "scene_key": "project.dashboard",
                    "route": "/a/676?menu_id=469",
                },
                "canonical_navigation": {
                    "schema_version": "1.0",
                    "route": "/a/676?menu_id=469",
                },
                "children": [],
            }],
        }]
        authority = {
            "primary_actions": [{
                "menu_id": 469,
                "action_id": 676,
                "route": "/a/676?menu_id=469",
            }],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
            "menu_containers": [],
        }

        projected_nav, projected_authority = (
            menu_service.MenuService.project_final_navigation_routes(nav, authority)
        )

        project_center = projected_nav[0]
        self.assertNotIn("route", project_center)
        self.assertNotIn("route", project_center["meta"])
        self.assertIsNone(project_center["canonical_navigation"]["route"])
        self.assertEqual(
            project_center["canonical_navigation"]["authority"],
            {
                "state": "container",
                "source": "system.init.navigation.nav",
                "key": "container:305",
            },
        )
        self.assertEqual(project_center["children"][0]["route"], "/s/project.dashboard")
        self.assertEqual(projected_authority["menu_containers"], [])

    def test_final_route_keeps_an_exactly_authorized_container(self):
        nav = [{
            "key": "group:test.project_center",
            "label": "项目中心",
            "menu_id": 305,
            "route": "/m/stale",
            "meta": {"menu_id": 305, "route": "/m/stale"},
            "canonical_navigation": {
                "schema_version": "1.0",
                "route": "/m/stale",
            },
            "children": [{
                "key": "menu_469",
                "label": "项目看板",
                "menu_id": 469,
                "action_id": 676,
                "children": [],
            }],
        }]
        authority = {
            "primary_actions": [{"menu_id": 469, "action_id": 676}],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
            "menu_containers": [{
                "menu_id": 305,
                "route_kind": "PRIMARY_NAV",
                "route": "/m/stale",
                "source": "role_surface.menu_xmlids",
            }],
        }

        projected_nav, projected_authority = (
            menu_service.MenuService.project_final_navigation_routes(nav, authority)
        )

        self.assertEqual(projected_nav[0]["route"], "/m/305")
        self.assertEqual(
            projected_nav[0]["canonical_navigation"]["route"],
            "/m/305",
        )
        self.assertEqual(
            projected_authority["menu_containers"][0]["route"],
            "/m/305",
        )

    def test_native_platform_capability_grants_function_visibility_not_model_acl(self):
        class DeniedModel:
            def check_access_rights(self, operation, raise_exception=False):
                return False
        class Env:
            user = types.SimpleNamespace(has_group=lambda key: key == "smart_core.group_smart_core_admin")
            def __contains__(self, model):
                return model == "business.record"
            def __getitem__(self, model):
                return DeniedModel()
        service = menu_service.MenuService(Env())
        self.assertTrue(service._policy_menu_user_authorized({"menu_xmlid": "test.capability"}, {}))
        action = types.SimpleNamespace(active=True, _name="ir.actions.act_window", res_model="business.record")
        for operation in ("read", "write", "create", "unlink"):
            self.assertFalse(service._action_is_runtime_allowed(action, operation))

    def test_admin_discovery_reads_native_authority_not_partial_delivery_projection(self):
        env = object()
        facts = types.SimpleNamespace(tree=[{"menu_id": 101, "menu_xmlid": "test.menu_101",
                                            "name": "Authorized", "action_id": 201, "action_meta": {}}])
        provider = types.SimpleNamespace(
            export_navigation_menu_facts=lambda: facts,
        )
        service = menu_service.MenuService(env)
        with patch.object(menu_service, "MenuFactService", return_value=provider) as factory:
            native = service._authorization_native_nav(self._runtime_role_surface("system_admin"), [])
        factory.assert_called_once_with(env)
        self.assertEqual(service._native_authorized_menu_index(native)["ids"], {101})

    def test_edition_membership_is_closed_despite_role_exposure(self):
        service = menu_service.MenuService()
        def row(number):
            return {"menu_xmlid": f"test.menu_{number}", "menu_key": str(number), "label": str(number),
                    "menu_id": number, "action_id": number + 100, "route": f"/a/{number+100}?menu_id={number}",
                    "res_model": "project.project", "release_state": "released", "enabled": True}
        native = [{"label": "项目中心", "children": [self._native_leaf(
            label=str(n), menu_id=n, action_id=n+100, route=f"/a/{n+100}?menu_id={n}") for n in (101, 102)]}]
        for role in ("employee", "system_admin", "business_config_admin"):
            for declared, expected in (([101], {101}), ([101, 102], {101, 102}), ([], set()), ([101, 103], {101})):
                with self.subTest(role=role, declared=declared):
                    policy = {"menu_groups": [{"group_key": "project", "group_label": "项目中心", "menus": [row(n) for n in declared]}]}
                    surface = self._runtime_role_surface(role, primary_menu_xmlids=["test.menu_101", "test.menu_102", "test.menu_103"])
                    nav = service.build_nav(policy=policy, role_surface=surface, native_nav=native)
                    self.assertEqual({menu for menu, action in service._walk_nav_action_refs(nav)}, expected)

    def test_primary_route_membership_cannot_bypass_nav_but_admin_is_independent(self):
        service = menu_service.MenuService()
        first = {"menu_id": 101, "action_id": 201}
        other = {"menu_id": 102, "action_id": 202}
        buckets = {"primary_actions": [first, other], "role_home_actions": [other],
                   "admin_actions": [other], "contextual_actions": [other], "denied_actions": [],
                   "menu_containers": [{"menu_id": 102, "route_kind": "PRIMARY_NAV"},
                                       {"menu_id": 102, "route_kind": "ADMIN_ROUTE"}]}
        service._intersect_primary_authority_with_nav(buckets, [first])
        self.assertEqual(buckets["primary_actions"], [first])
        self.assertEqual(buckets["role_home_actions"], [])
        self.assertEqual(buckets["admin_actions"], [other])
        self.assertEqual(buckets["contextual_actions"], [other])
        self.assertEqual(buckets["menu_containers"], [{"menu_id": 102, "route_kind": "ADMIN_ROUTE"}])

    def _register_acceptance_menu_labels(self):
        for label in ("用户核对菜单", "用户验收"):
            menu_service.register_customer_acceptance_group_label(label)
            menu_service.register_preview_group_anchor_skipped_label(label)

    def _native_leaf(self, **overrides):
        menu_id = overrides.get("menu_id", 379)
        row = {
            "label": overrides.get("label", "项目台账"),
            "menu_id": menu_id,
            "route": overrides.get("route", "/a/506?menu_id=379"),
            "scene_key": overrides.get("scene_key", ""),
            "meta": {
                "menu_id": menu_id,
                "menu_xmlid": overrides.get("menu_xmlid", f"test.menu_{menu_id}"),
                "route": overrides.get("route", "/a/506?menu_id=379"),
                "scene_key": overrides.get("scene_key", ""),
                "action_id": overrides.get("action_id", 506),
                "model": overrides.get("model", "project.project"),
            },
        }
        return row

    def _runtime_role_surface(self, role_code="employee", **overrides):
        surface = {
            "role_code": role_code,
            "exposure_policy_declared": True,
            "discover_installed_capabilities": True,
        }
        surface.update(overrides)
        return surface

    def test_canonical_navigation_projection_owns_parent_and_authority_identity(self):
        nav = [{
            "key": "root:synthetic",
            "label": "业务根",
            "children": [{
                "key": "menu_3",
                "menu_id": 3,
                "label": "项目台账",
                "sequence": 7,
                "meta": {"action_id": 30, "icon": "project"},
                "children": [],
            }],
        }]
        authority = {
            "primary_actions": [{
                "route_kind": "PRIMARY_NAV",
                "menu_id": 3,
                "menu_xmlid": "test.menu_leaf",
                "action_id": 30,
                "action_xmlid": "test.action_leaf",
                "route": "/a/30?menu_id=3",
                "source": "route_authority",
            }],
        }

        projected = menu_service.MenuService.project_canonical_navigation(nav, authority)

        root = projected[0]["canonical_navigation"]
        leaf = projected[0]["children"][0]["canonical_navigation"]
        self.assertEqual(root["menu_id"], None)
        self.assertEqual(root["state"], "container")
        self.assertEqual(leaf["parent_chain"], [{"key": "root:synthetic", "menu_id": None, "label": "业务根"}])
        self.assertEqual(leaf["route"], "/a/30?menu_id=3")
        self.assertEqual(leaf["order"], 0)
        self.assertEqual(
            leaf["authority"]["key"],
            "PRIMARY_NAV:test.menu_leaf:test.action_leaf",
        )

    def test_canonical_navigation_projection_rejects_missing_authority(self):
        nav = [{"key": "menu_3", "menu_id": 3, "label": "项目台账", "meta": {"action_id": 30}}]
        with self.assertRaisesRegex(ValueError, "lacks exact authority"):
            menu_service.MenuService.project_canonical_navigation(nav, {})

    def test_menu_container_requires_exact_authorized_route(self):
        authority = {
            "menu_containers": [{
                "route_kind": "PRIMARY_NAV",
                "menu_id": 8,
                "menu_xmlid": "test.menu_container",
                "route": "/m/8",
                "source": "role_surface.menu_xmlids",
            }],
        }
        nav = [{"key": "menu_8", "menu_id": 8, "label": "项目中心", "route": "/m/8"}]

        filtered = menu_service.MenuService.filter_nav_by_route_authority(nav, authority)
        projected = menu_service.MenuService.project_canonical_navigation(filtered, authority)

        self.assertEqual(len(projected), 1)
        canonical = projected[0]["canonical_navigation"]
        self.assertEqual(canonical["state"], "enabled")
        self.assertEqual(canonical["route"], "/m/8")
        self.assertEqual(canonical["authority"]["state"], "allowed")
        self.assertEqual(
            canonical["authority"]["key"],
            "PRIMARY_NAV:test.menu_container:container",
        )

        self.assertEqual(
            menu_service.MenuService.filter_nav_by_route_authority(
                [{**nav[0], "route": "/m/9"}],
                authority,
            ),
            [],
        )

    def test_unowned_route_only_node_is_removed(self):
        nav = [{"key": "menu_8", "menu_id": 8, "label": "项目中心", "route": "/m/8"}]
        self.assertEqual(
            menu_service.MenuService.filter_nav_by_route_authority(nav, {}),
            [],
        )

    def test_canonical_navigation_projection_rejects_disabled_without_reason(self):
        # Only a node that owns a target can be declared "disabled".  A pure
        # directory group carries ``is_clickable=False`` as its container
        # identity and must project ``state="container"``; a target-owning
        # entry marked non-clickable still requires a server reason.
        nav = [{
            "key": "root",
            "menu_id": 1,
            "label": "业务根",
            "meta": {"action_id": 10},
            "is_clickable": False,
            "children": [{"key": "child", "menu_id": 2, "label": "子项", "meta": {"action_id": 30}, "children": []}],
        }]
        with self.assertRaisesRegex(ValueError, "requires a server reason"):
            menu_service.MenuService.project_canonical_navigation(nav, {
                "primary_actions": [
                    {
                        "route_kind": "PRIMARY_NAV", "menu_id": 1, "menu_xmlid": "test.root",
                        "action_id": 10, "action_xmlid": "test.action_root", "route": "/a/10?menu_id=1",
                        "source": "route_authority",
                    },
                    {
                        "route_kind": "PRIMARY_NAV", "menu_id": 2, "menu_xmlid": "test.child",
                        "action_id": 30, "action_xmlid": "test.action", "route": "/a/30?menu_id=2",
                        "source": "route_authority",
                    },
                ],
            })

    def test_canonical_navigation_projection_rejects_duplicate_menu_identity(self):
        leaf = {"key": "child", "menu_id": 2, "label": "子项", "meta": {"action_id": 30}}
        authority = {
            "primary_actions": [{
                "route_kind": "PRIMARY_NAV", "menu_id": 2, "menu_xmlid": "test.child",
                "action_id": 30, "action_xmlid": "test.action", "route": "/a/30?menu_id=2",
                "source": "route_authority",
            }],
        }
        with self.assertRaisesRegex(ValueError, "identity is duplicated"):
            menu_service.MenuService.project_canonical_navigation([leaf, dict(leaf)], authority)

    def test_followup_nodes_are_last_within_each_sibling_group(self):
        service = menu_service.MenuService()
        nodes = [
            {"label": "后续能力", "sequence": 10, "meta": {"product_domain_label": "后续上线"}},
            {"label": "已上线能力二", "sequence": 30, "meta": {"product_domain_label": "正式能力"}},
            {"label": "已上线能力一", "sequence": 20, "meta": {"product_domain_label": "正式能力"}},
        ]

        sorted_nodes = service._sort_delivery_nodes(nodes)

        self.assertEqual(
            [node["label"] for node in sorted_nodes],
            ["已上线能力一", "已上线能力二", "后续能力"],
        )

    def test_followup_only_directory_is_last_within_siblings(self):
        service = menu_service.MenuService()
        nodes = [
            {
                "label": "待上线目录",
                "sequence": 5,
                "children": [
                    {"label": "待上线页面", "sequence": 5, "meta": {"product_domain": "quality_roadmap"}},
                ],
            },
            {"label": "正式目录", "sequence": 20, "children": [{"label": "正式页面", "sequence": 20}]},
        ]

        sorted_nodes = service._sort_delivery_nodes(nodes)

        self.assertEqual([node["label"] for node in sorted_nodes], ["正式目录", "待上线目录"])

    def test_admin_capability_discovery_keeps_installed_business_and_config_entries(self):
        project_xmlid = "smart_construction_core.menu_sc_project_project"
        config_xmlid = "smart_construction_core.menu_ui_menu_config_policy_business_config"
        native = [{
            "label": "智能施工",
            "xmlid": "smart_construction_core.menu_sc_root",
            "children": [
                self._native_leaf(
                    label="项目台账",
                    menu_xmlid=project_xmlid,
                    menu_id=379,
                    action_id=506,
                    model="project.project",
                ),
                self._native_leaf(
                    label="菜单配置",
                    menu_xmlid=config_xmlid,
                    menu_id=598,
                    action_id=786,
                    model="ui.menu.config.policy",
                ),
            ],
        }]
        role_surface = {
            "role_code": "system_admin",
            "exposure_policy_declared": True,
            "discover_installed_capabilities": True,
            "admin_menu_xmlids": [config_xmlid],
            "primary_menu_xmlids": [],
            "role_home_menu_xmlids": [],
            "denied_menu_xmlids": [],
        }

        projected = menu_service.MenuService._filter_primary_native_nodes(
            native,
            role_surface,
        )

        leaves = projected[0]["children"]
        self.assertEqual(
            {menu_service.MenuService._node_menu_xmlid(node) for node in leaves},
            {project_xmlid, config_xmlid},
        )

    def test_installed_capability_discovery_does_not_imply_platform_admin(self):
        source = (SMART_CORE_DIR / "delivery" / "menu_service.py").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'is_admin = bool((role_surface or {}).get("is_platform_admin"))',
            source,
        )
        self.assertNotIn(
            'is_admin = bool((role_surface or {}).get("is_platform_admin")) '
            "or discovers_capabilities",
            source,
        )

    def test_navigation_prunes_every_action_without_matching_route_authority(self):
        nav = [{
            "label": "业务菜单",
            "children": [
                self._native_leaf(label="已授权", menu_id=10, action_id=20),
                self._native_leaf(label="未授权", menu_id=11, action_id=21),
                self._native_leaf(
                    label="场景入口",
                    menu_id=12,
                    action_id=22,
                    route="/s/projects.list",
                    scene_key="projects.list",
                ),
            ],
        }]
        authority = {
            "primary_actions": [
                {"menu_id": 10, "action_id": 20},
                {"menu_id": 12, "action_id": 22},
            ],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
        }

        projected = menu_service.MenuService.filter_nav_by_route_authority(nav, authority)

        self.assertEqual(
            [row["label"] for row in projected[0]["children"]],
            ["已授权", "场景入口"],
        )

    def test_navigation_prunes_scene_action_without_matching_route_authority(self):
        nav = [{
            "label": "业务菜单",
            "children": [
                self._native_leaf(
                    label="无权场景入口",
                    menu_id=12,
                    action_id=22,
                    route="/s/projects.list",
                    scene_key="projects.list",
                ),
            ],
        }]

        projected = menu_service.MenuService.filter_nav_by_route_authority(
            nav,
            {
                "primary_actions": [],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        )

        self.assertEqual(projected, [])

    def test_navigation_downgrades_denied_action_parent_and_keeps_authorized_child(self):
        authorized_child = self._native_leaf(
            label="有权子场景",
            menu_id=13,
            action_id=23,
            route="/s/projects.list",
            scene_key="projects.list",
        )
        denied_parent = self._native_leaf(
            label="无权父场景",
            menu_id=12,
            action_id=22,
            route="/s/projects.workspace",
            scene_key="projects.workspace",
        )
        denied_parent["children"] = [authorized_child]

        projected = menu_service.MenuService.filter_nav_by_route_authority(
            [denied_parent],
            {
                "primary_actions": [{"menu_id": 13, "action_id": 23}],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        )

        self.assertEqual(len(projected), 1)
        container = projected[0]
        self.assertEqual(container["target_type"], "directory")
        self.assertEqual(container["delivery_mode"], "none")
        self.assertFalse(container["is_clickable"])
        self.assertEqual(container["reason_code"], "DIRECTORY_ONLY")
        for key in ("action_id", "route", "scene_key", "entry_target", "target"):
            self.assertNotIn(key, container)
            self.assertNotIn(key, container["meta"])
        self.assertEqual([row["label"] for row in container["children"]], ["有权子场景"])
        self.assertEqual(container["children"][0]["meta"]["action_id"], 23)

    def test_client_action_is_native_odoo_only_and_not_product_runtime_allowed(self):
        action = types.SimpleNamespace(
            active=True,
            _name="ir.actions.client",
            res_model="",
        )

        self.assertFalse(
            menu_service.MenuService(env={})._action_is_runtime_allowed(action, "read")
        )

    def test_native_route_discovery_keeps_new_product_menu_reusing_contextual_action(self):
        self.assertFalse(
            menu_service.MenuService._native_route_discovery_blocked(
                (682, 600),
                existing_pairs=set(),
                reserved_pairs={(333, 600)},
                denied_action_ids=set(),
            )
        )
        self.assertTrue(
            menu_service.MenuService._native_route_discovery_blocked(
                (682, 600),
                existing_pairs=set(),
                reserved_pairs=set(),
                denied_action_ids={600},
            )
        )

    def test_model_less_window_action_is_not_runtime_allowed(self):
        action = types.SimpleNamespace(
            active=True,
            _name="ir.actions.act_window",
            res_model="",
        )

        self.assertFalse(
            menu_service.MenuService(env={})._action_is_runtime_allowed(action, "read")
        )

    def test_scene_menu_child_exposes_formal_entry_target_with_native_refs(self):
        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_379",
                "label": "项目台账",
                "menu_id": 379,
                "action_id": 506,
                "route": "/s/projects.list",
                "scene_key": "projects.list",
            }
        )

        meta = node["meta"]
        self.assertEqual(meta["scene_key"], "projects.list")
        self.assertEqual(
            node["entry_target"],
            {
                "type": "scene",
                "scene_key": "projects.list",
                "route": "/s/projects.list",
                "compatibility_refs": {
                    "menu_id": 379,
                    "action_id": 506,
                },
            },
        )

    def test_existing_entry_target_is_preserved_as_backend_authority(self):
        entry_target = {
            "type": "scene",
            "scene_key": "finance.payment_requests",
            "route": "/s/finance.payment_requests",
        }
        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_payment",
                "label": "付款申请",
                "menu_id": 500,
                "action_id": 600,
                "route": "/s/finance.payment_requests",
                "scene_key": "finance.payment_requests",
                "entry_target": entry_target,
            }
        )

        self.assertEqual(node["entry_target"], entry_target)

    def test_zero_sequence_is_an_explicit_navigation_order(self):
        child = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_first",
                "label": "First",
                "menu_id": 10,
                "action_id": 20,
                "sequence": 0,
            }
        )
        later = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_later",
                "label": "Later",
                "menu_id": 30,
                "action_id": 40,
                "sequence": 10,
            }
        )
        self.assertEqual(child["sequence"], 0)
        ordered = menu_service.MenuService(env={})._sort_delivery_nodes([later, child])
        self.assertEqual([node["menu_id"] for node in ordered], [10, 30])

    def test_zero_center_sequence_is_written_to_the_group_node(self):
        group = menu_service.apply_delivery_group_sequence(
            {"key": "construction.center.project"},
            {"sequence": 0},
        )
        self.assertEqual(group["sequence"], 0)

    def test_project_ledger_query_menu_uses_current_project_scope(self):
        delivery_menu_defaults.register_current_project_scope_model("project.project")

        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_379",
                "label": "项目台账",
                "menu_id": 379,
                "action_id": 506,
                "model": "project.project",
                "entry_intent": "query",
            }
        )

        self.assertEqual(node["meta"]["project_scope_policy"], "current_project")
        self.assertEqual(node["meta"]["record_scope_policy"], "current_record")

    def test_non_project_query_menu_stays_global_scope(self):
        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_598",
                "label": "客户",
                "menu_id": 598,
                "action_id": 786,
                "model": "res.partner",
                "entry_intent": "query",
            }
        )

        self.assertEqual(node["meta"]["project_scope_policy"], "global")
        self.assertEqual(node["meta"]["record_scope_policy"], "global")

    def test_native_action_menu_child_exposes_compatibility_entry_target(self):
        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.menu_500",
                "label": "原生动作",
                "menu_id": 500,
                "action_id": 600,
                "model": "res.partner",
                "view_modes": ["tree", "form"],
            }
        )

        self.assertEqual(
            node["entry_target"],
            {
                "type": "compatibility",
                "route": "/a/600",
                "compatibility_refs": {
                    "menu_id": 500,
                    "action_id": 600,
                    "model": "res.partner",
                    "view_modes": ["tree", "form"],
                },
            },
        )

    def test_policy_meta_fields_do_not_overwrite_node_key(self):
        node = delivery_menu_defaults.build_delivery_menu_child(
            {
                "menu_key": "system.policy.smart_construction_core_menu_sc_tax_certificate_registration_user",
                "label": "外经证登记",
                "action_id": 762,
                "model": "sc.legacy.payment.residual.fact",
                "route": "/a/762",
                "project_scope_policy": "current_project",
            }
        )

        self.assertEqual(
            node.get("key"),
            "system.policy.smart_construction_core_menu_sc_tax_certificate_registration_user",
        )
        self.assertNotEqual(node.get("key"), "project_scope_policy")
        self.assertEqual(node["meta"]["record_scope_policy"], "current_record")

    def test_policy_menu_convergence_uses_each_policy_group_label(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.config_center",
                        "group_label": "配置中心",
                        "menus": [
                            {
                                "menu_key": "customer",
                                "label": "客户",
                                "menu_id": 598,
                                "route": "/a/786?menu_id=598",
                                "action_id": 786,
                                "res_model": "res.partner",
                            }
                        ],
                    },
                    {
                        "group_key": "construction.project_center",
                        "group_label": "项目中心",
                        "menus": [
                            {
                                "menu_key": "project",
                                "label": "项目台账",
                                "menu_id": 379,
                                "route": "/a/506?menu_id=379",
                                "action_id": 506,
                                "res_model": "project.project",
                            }
                        ],
                    },
                ]
            },
            role_surface=self._runtime_role_surface(),
            native_nav=[
                {
                    "label": "项目中心",
                    "children": [
                        self._native_leaf(
                            label="项目台账",
                            menu_id=379,
                            route="/a/506?menu_id=379",
                            action_id=506,
                            model="project.project",
                        )
                    ],
                }
            ],
        )

        groups = (nav[0].get("children") or []) if nav else []
        self.assertEqual([group.get("label") for group in groups], ["项目中心"])
        self.assertEqual(groups[0]["children"][0]["label"], "项目台账")

    def test_policy_menu_convergence_honors_business_config_admin_flag(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.config_center",
                        "group_label": "配置中心",
                        "menus": [
                            {
                                "menu_key": "customer",
                                "label": "客户",
                                "menu_id": 598,
                                "route": "/a/786?menu_id=598",
                                "action_id": 786,
                                "res_model": "res.partner",
                            }
                        ],
                    }
                ]
            },
            role_surface=self._runtime_role_surface(is_business_config_admin=True),
            native_nav=[
                {
                    "label": "配置中心",
                    "children": [
                        self._native_leaf(
                            label="客户",
                            menu_id=598,
                            route="/a/786?menu_id=598",
                            action_id=786,
                            model="res.partner",
                        )
                    ],
                }
            ],
        )

        groups = (nav[0].get("children") or []) if nav else []
        self.assertEqual([group.get("label") for group in groups], ["产品配置"])
        self.assertEqual(groups[0]["children"][0]["label"], "客户")

    def test_business_config_role_does_not_grant_policy_menu_without_authorization(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.master_data",
                        "group_label": "基础资料",
                        "menus": [
                            {
                                "menu_key": "customer",
                                "label": "客户",
                                "menu_id": 598,
                                "route": "/a/786?menu_id=598",
                                "action_id": 786,
                                "res_model": "res.partner",
                            }
                        ],
                    }
                ]
            },
            role_surface=self._runtime_role_surface("business_config_admin", is_business_config_admin=True),
            native_nav=[],
        )

        groups = (nav[0].get("children") or []) if nav else []
        self.assertEqual(groups, [])

    def test_policy_menu_surface_is_filtered_by_native_authorized_menu_fact(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.project_center",
                        "group_label": "项目中心",
                        "menus": [
                            {
                                "menu_key": "project",
                                "label": "项目台账",
                                "menu_id": 379,
                                "route": "/a/506?menu_id=379",
                                "action_id": 506,
                                "res_model": "project.project",
                            },
                            {
                                "menu_key": "finance",
                                "label": "付款申请",
                                "menu_id": 600,
                                "route": "/a/700?menu_id=600",
                                "action_id": 700,
                                "res_model": "payment.request",
                            },
                        ],
                    }
                ]
            },
            role_surface={"role_code": "employee", "discover_installed_capabilities": True},
            native_nav=[
                {
                    "label": "项目中心",
                    "children": [
                        self._native_leaf(
                            label="项目台账",
                            menu_id=379,
                            route="/a/506?menu_id=379",
                            action_id=506,
                            model="project.project",
                        )
                    ],
                }
            ],
        )

        groups = (nav[0].get("children") or []) if nav else []
        labels = [child.get("label") for group in groups for child in group.get("children") or []]
        self.assertEqual(labels, ["项目台账"])

    def test_policy_menu_without_native_fact_is_not_authorized_by_env_fallback(self):
        class _Model:
            def check_access_rights(self, *_args, **_kwargs):
                return True

        class _Env:
            user = types.SimpleNamespace(groups_id=types.SimpleNamespace(ids=[]))

            def __contains__(self, key):
                return key == "project.project"

            def __getitem__(self, key):
                if key == "project.project":
                    return _Model()
                raise KeyError(key)

            def ref(self, *_args, **_kwargs):
                return types.SimpleNamespace(
                    active=True,
                    groups_id=types.SimpleNamespace(ids=[]),
                    action=types.SimpleNamespace(res_model="project.project"),
                )

        allowed = menu_service.MenuService(_Env())._policy_menu_user_authorized(
            {
                "menu_key": "project",
                "label": "项目台账",
                "menu_xmlid": "smart_construction_core.menu_project",
                "menu_id": 379,
                "route": "/a/506?menu_id=379",
                "res_model": "project.project",
            },
            {"ids": set(), "xmlids": set(), "scenes": set(), "routes": set()},
            is_admin=False,
        )

        self.assertFalse(allowed)

    def test_released_inactive_menu_uses_groups_and_model_acl_without_native_tree(self):
        class _Groups:
            def __init__(self, values=()):
                self.values = set(values)

            def __bool__(self):
                return bool(self.values)

            def __and__(self, other):
                return _Groups(self.values & other.values)

        class _Model:
            def check_access_rights(self, *_args, **_kwargs):
                return True

        action = types.SimpleNamespace(
            _name="ir.actions.act_window",
            active=True,
            res_model="project.project",
            groups_id=_Groups(),
        )
        action.sudo = lambda: action
        menu = types.SimpleNamespace(
            _name="ir.ui.menu",
            active=False,
            groups_id=_Groups({"project_user"}),
            action=action,
        )
        menu.sudo = lambda: menu

        class _Env:
            user = types.SimpleNamespace(groups_id=_Groups({"project_user"}))

            def __contains__(self, key):
                return key == "project.project"

            def __getitem__(self, key):
                if key == "project.project":
                    return _Model()
                if key == "res.groups":
                    return _Groups()
                raise KeyError(key)

            def ref(self, xmlid, **_kwargs):
                return action if xmlid == "example.action_project" else menu

        allowed = menu_service.MenuService(_Env())._policy_menu_user_authorized(
            {
                "menu_xmlid": "example.menu_project",
                "action_xmlid": "example.action_project",
                "model": "project.project",
            },
            {"ids": set(), "xmlids": set(), "scenes": set(), "routes": set()},
        )

        self.assertTrue(allowed)

    def test_action_only_policy_route_uses_zero_authority_menu_id(self):
        node = {
            "menu_id": 912345678,
            "action_id": 903,
            "route": "/a/903",
            "meta": {"synthetic": True, "action_id": 903},
            "children": [],
        }

        self.assertEqual(menu_service.MenuService._node_route_menu_id(node), 0)
        kept = menu_service.MenuService.filter_nav_by_route_authority(
            [node],
            {"primary_actions": [{"menu_id": 0, "action_id": 903}]},
        )

        self.assertEqual(len(kept), 1)

    def test_visible_parent_menu_is_authorized_but_unlisted_sibling_is_not(self):
        service = menu_service.MenuService()
        native = [{
            "label": "财务中心",
            "menu_id": 600,
            "children": [
                self._native_leaf(label="付款申请", menu_id=606),
                self._native_leaf(label="未授权兄弟", menu_id=607),
            ],
        }]
        index = service._native_authorized_menu_index(native)
        self.assertIn(600, index["ids"])
        self.assertIn(606, index["ids"])
        self.assertNotIn(608, index["ids"])
        policy = {"menu_groups": [{"group_key": "finance", "group_label": "财务中心", "menus": [
            {"menu_key": "payment", "label": "付款申请", "menu_id": 606, "action_id": 1, "release_state": "released"},
            {"menu_key": "sibling", "label": "未授权菜单", "menu_id": 608, "action_id": 2, "release_state": "released"},
        ]}]}
        nav = service.build_nav(policy=policy, role_surface=self._runtime_role_surface(), native_nav=native)
        labels = [leaf.get("label") for group in (nav[0].get("children") or []) for leaf in (group.get("children") or [])]
        self.assertIn("付款申请", labels)
        self.assertNotIn("未授权菜单", labels)

    def test_policy_scene_route_menu_is_allowed_when_authorized_by_route(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.finance",
                        "group_label": "财务中心",
                        "menus": [
                            {
                                "menu_key": "finance_workspace",
                                "label": "财务综合办理",
                                "route": "/s/finance.workspace",
                                "scene_key": "finance.workspace",
                                "release_state": "released",
                                "enabled": True,
                            }
                        ],
                    }
                ]
            },
            role_surface={"role_code": "employee", "discover_installed_capabilities": True},
            native_nav=[
                {
                    "label": "财务中心",
                    "children": [
                        self._native_leaf(
                            label="财务综合办理",
                            menu_id=540,
                            route="/s/finance.workspace",
                            scene_key="finance.workspace",
                            action_id=0,
                            model="",
                        )
                    ],
                }
            ],
        )

        groups = (nav[0].get("children") or []) if nav else []
        self.assertEqual([group.get("label") for group in groups], ["财务中心"])
        child = groups[0]["children"][0]
        self.assertEqual(child["label"], "财务综合办理")
        self.assertEqual(child["entry_target"]["scene_key"], "finance.workspace")

    def test_user_acceptance_container_is_not_used_as_native_preview_group(self):
        self._register_acceptance_menu_labels()

        groups = menu_service.MenuService()._native_preview_menus(
            native_nav=[
                {
                    "label": "系统菜单",
                    "children": [
                        {
                            "label": "用户核对菜单",
                            "menu_id": 100,
                            "children": [
                                {
                                    "label": "基础资料",
                                    "menu_id": 101,
                                    "children": [
                                        self._native_leaf(
                                            label="供应商/合作单位",
                                            menu_id=652,
                                            route="/a/900?menu_id=652",
                                            action_id=900,
                                            model="res.partner",
                                        )
                                    ],
                                },
                                {
                                    "label": "发票税务",
                                    "menu_id": 102,
                                    "children": [
                                        self._native_leaf(
                                            label="预缴税款",
                                            menu_id=709,
                                            route="/a/901?menu_id=709",
                                            action_id=901,
                                            model="sc.prepaid.tax",
                                        )
                                    ],
                                },
                            ],
                        }
                    ],
                }
            ],
            policy={},
        )

        self.assertEqual([group.get("group_label") for group in groups], ["基础资料", "发票税务"])
        self.assertEqual([group["menus"][0]["label"] for group in groups], ["供应商/合作单位", "预缴税款"])

    def test_empty_policy_native_preview_is_marked_outside_stable_menu_authority(self):
        nav = menu_service.MenuService().build_nav(
            policy={},
            role_surface={"role_code": "employee", "discover_installed_capabilities": True},
            native_nav=[
                {
                    "label": "项目中心",
                    "children": [
                        self._native_leaf(
                            label="项目台账",
                            menu_id=379,
                            route="/a/506?menu_id=379",
                            action_id=506,
                            model="project.project",
                        )
                    ],
                }
            ],
        )

        service = menu_service.MenuService()
        meta = service.describe_nav(nav)
        group = nav[0]["children"][0]
        child = group["children"][0]

        self.assertTrue(group["meta"]["native_preview"])
        self.assertEqual(group["meta"]["runtime_authority"], "native_preview_only")
        self.assertEqual(child["meta"]["scene_source"], "native_preview")
        self.assertEqual(meta["stable_group_count"], 0)
        self.assertEqual(meta["native_preview_group_count"], 1)
        self.assertEqual(meta["stable_leaf_count"], 0)
        self.assertEqual(meta["native_preview_leaf_count"], 1)

    def test_native_preview_group_preserves_explicit_parent_action_target(self):
        nav = menu_service.MenuService().build_nav(
            policy={},
            role_surface={
                "role_code": "business_config_admin",
                "exposure_policy_declared": True,
                "primary_menu_xmlids": ["sc_norm_engine.menu_sc_norm_item"],
            },
            native_nav=[
                {
                    "label": "定额引擎",
                    "menu_id": 616,
                    "action_id": 829,
                    "meta": {
                        "menu_id": 616,
                        "menu_xmlid": "sc_norm_engine.menu_sc_norm_root",
                        "action_id": 829,
                        "action_xmlid": "sc_norm_engine.action_sc_norm_item",
                        "model": "sc.norm.item",
                    },
                    "children": [
                        self._native_leaf(
                            label="定额子目",
                            menu_id=619,
                            route="/a/829?menu_id=619",
                            action_id=829,
                            model="sc.norm.item",
                            menu_xmlid="sc_norm_engine.menu_sc_norm_item",
                        )
                    ],
                }
            ],
        )

        group = next(row for row in nav[0]["children"] if row.get("label") == "定额引擎")
        self.assertEqual(group.get("menu_id"), 616)
        self.assertEqual(group.get("action_id"), 829)
        self.assertEqual(group.get("action_xmlid"), "sc_norm_engine.action_sc_norm_item")
        self.assertEqual(group.get("model"), "sc.norm.item")
        self.assertTrue((group.get("meta") or {}).get("explicit_group_entry_target"))

    def test_targetless_group_remains_expand_only(self):
        group = delivery_menu_defaults.build_delivery_menu_group(
            "construction.directory",
            "普通目录",
            [{"label": "子菜单", "menu_id": 1001, "children": []}],
            config_menu_id=1000,
        )

        self.assertNotIn("action_id", group)
        self.assertNotIn("route", group)
        self.assertFalse((group.get("meta") or {}).get("explicit_group_entry_target", False))

    def test_same_native_entry_and_policy_directory_merge_into_one_clickable_node(self):
        service = menu_service.MenuService()
        nodes = service._merge_explicit_entry_with_directory([
            {
                "key": "system.menu_616",
                "label": "定额引擎",
                "menu_id": 616,
                "action_id": 829,
                "model": "sc.norm.item",
                "route": "/a/829?menu_id=616",
                "children": [],
                "meta": {
                    "menu_xmlid": "sc_norm_engine.menu_sc_norm_root",
                    "action_xmlid": "sc_norm_engine.action_sc_norm_item",
                },
            },
            {
                "key": "group:construction.config.norm",
                "label": "定额引擎",
                "menu_id": 882860817,
                "children": [{"label": "定额子目", "menu_id": 619, "children": []}],
                "meta": {"explicit_menu_path_group": True},
            },
        ])

        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].get("menu_id"), 616)
        self.assertEqual(nodes[0].get("menu_xmlid"), "sc_norm_engine.menu_sc_norm_root")
        self.assertEqual(nodes[0].get("action_id"), 829)
        self.assertEqual(nodes[0].get("action_xmlid"), "sc_norm_engine.action_sc_norm_item")
        self.assertEqual(nodes[0].get("route"), "/a/829?menu_id=616")
        self.assertEqual(len(nodes[0].get("children") or []), 1)
        self.assertTrue((nodes[0].get("meta") or {}).get("explicit_group_entry_target"))
        self.assertEqual(
            (nodes[0].get("meta") or {}).get("menu_xmlid"),
            "sc_norm_engine.menu_sc_norm_root",
        )

    def test_ambiguous_same_label_entries_do_not_merge_into_policy_directory(self):
        service = menu_service.MenuService()
        entries = [
            {"key": f"entry.{menu_id}", "label": "同名入口", "menu_id": menu_id,
             "action_id": action_id, "children": []}
            for menu_id, action_id in ((101, 201), (102, 202))
        ]
        nodes = service._merge_explicit_entry_with_directory(entries + [{
            "key": "group:directory",
            "label": "同名入口",
            "children": [{"label": "子项", "menu_id": 103, "children": []}],
            "meta": {"explicit_menu_path_group": True},
        }])

        self.assertEqual(len(nodes), 3)
        directory = next(node for node in nodes if node.get("children"))
        self.assertNotIn("action_id", directory)

    def test_user_acceptance_policy_menu_keeps_legacy_subgroups(self):
        self._register_acceptance_menu_labels()

        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.用户核对菜单",
                        "group_label": "用户核对菜单",
                        "menus": [
                            {
                                "menu_key": "supplier",
                                "label": "供应商/合作单位",
                                "menu_id": 652,
                                "route": "/a/706?menu_id=652",
                                "action_id": 706,
                                "res_model": "res.partner",
                                "release_state": "released",
                                "enabled": True,
                                "visible_menu_path": "智慧施工管理平台 / 用户核对菜单 / 基础资料 / 供应商/合作单位",
                            },
                            {
                                "menu_key": "tax",
                                "label": "预缴税款",
                                "menu_id": 709,
                                "route": "/a/715?menu_id=709",
                                "action_id": 715,
                                "res_model": "sc.prepaid.tax",
                                "release_state": "released",
                                "enabled": True,
                                "visible_menu_path": "智慧施工管理平台 / 用户核对菜单 / 发票税务 / 预缴税款",
                            },
                        ],
                    }
                ]
            },
            role_surface=self._runtime_role_surface(is_platform_admin=True),
            native_nav=[self._native_leaf(menu_id=652, action_id=706, model="res.partner", route="/a/706?menu_id=652"), self._native_leaf(menu_id=709, action_id=715, model="sc.prepaid.tax", route="/a/715?menu_id=709")],
        )

        root_groups = nav[0].get("children") or []
        acceptance = next(group for group in root_groups if group.get("label") == "用户核对菜单")
        subgroup_labels = [group.get("label") for group in acceptance.get("children") or []]
        leaf_labels = [
            child.get("label")
            for group in acceptance.get("children") or []
            for child in group.get("children") or []
        ]
        self.assertEqual(subgroup_labels, ["基础资料", "发票税务"])
        self.assertEqual(leaf_labels, ["供应商/合作单位", "预缴税款"])

    def test_native_handling_entries_remain_distinct_without_category_merge(self):
        common = {
            "res_model": "sc.expense.claim",
            "integration_model": "sc.expense.claim",
            "integration_action_id": 626,
            "integration_action_xmlid": "smart_construction_core.action_sc_expense_claim",
            "integration_view_modes": ["tree", "form"],
            "integration_entry_target": {
                "type": "compatibility",
                "route": "/a/626",
                "compatibility_refs": {"action_id": 626, "model": "sc.expense.claim"},
            },
            "entry_intent": "handling",
            "entry_intent_label": "办理",
            "disposition_policy": "merge_by_category",
            "release_state": "released",
            "enabled": True,
        }
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.finance",
                        "group_label": "财务中心",
                        "menus": [
                            {
                                **common,
                                "menu_key": "expense",
                                "label": "费用/保证金申请",
                                "menu_id": 700,
                                "route": "/a/626?menu_id=700",
                                "action_id": 626,
                                "menu_xmlid": "smart_construction_core.menu_sc_expense_claim",
                                "integration_target": "sc.expense.claim 费用/保证金申请",
                            },
                            {
                                **common,
                                "menu_key": "deposit_refund",
                                "label": "保证金退回",
                                "menu_id": 732,
                                "route": "/a/813?menu_id=732",
                                "action_id": 813,
                                "menu_xmlid": "smart_construction_core.menu_sc_deposit_refund",
                                "integration_target": "sc.expense.claim 保证金退回",
                            },
                        ],
                    }
                ]
            },
            role_surface={"role_code": "employee", "discover_installed_capabilities": True},
            native_nav=[
                {
                    "label": "财务中心",
                    "children": [
                        self._native_leaf(
                            label="费用/保证金申请",
                            menu_id=700,
                            route="/a/626?menu_id=700",
                            action_id=626,
                            model="sc.expense.claim",
                            menu_xmlid="smart_construction_core.menu_sc_expense_claim",
                        ),
                        self._native_leaf(
                            label="保证金退回",
                            menu_id=732,
                            route="/a/813?menu_id=732",
                            action_id=813,
                            model="sc.expense.claim",
                            menu_xmlid="smart_construction_core.menu_sc_deposit_refund",
                        ),
                    ],
                }
            ],
        )

        labels = [
            child.get("label")
            for group in (nav[0].get("children") or [])
            for child in (group.get("children") or [])
        ]
        self.assertIn("费用/保证金申请", labels)
        self.assertIn("保证金退回", labels)
        expense_node = next(
            child
            for group in (nav[0].get("children") or [])
            for child in (group.get("children") or [])
            if child.get("label") == "费用/保证金申请"
        )
        self.assertEqual(expense_node.get("route"), "/a/626?menu_id=700")
        self.assertEqual(expense_node.get("action_id"), 626)
        self.assertEqual(expense_node.get("model"), "sc.expense.claim")
        self.assertEqual((expense_node.get("meta") or {}).get("record_scope_policy"), "current_record")
        self.assertEqual((expense_node.get("meta") or {}).get("project_scope_policy"), "current_project")
        self.assertEqual((expense_node.get("entry_target") or {}).get("type"), "compatibility")
        self.assertEqual(
            ((expense_node.get("entry_target") or {}).get("compatibility_refs") or {}).get("model"),
            "sc.expense.claim",
        )

    def test_explicit_menu_path_group_stays_directory_not_handling_entry(self):
        common = {
            "res_model": "sc.receipt.income",
            "integration_model": "sc.receipt.income",
            "integration_action_id": 778,
            "integration_action_xmlid": "smart_construction_core.action_sc_receipt_income",
            "integration_view_modes": ["tree", "form"],
            "integration_entry_target": {
                "type": "compatibility",
                "route": "/a/778",
                "compatibility_refs": {"action_id": 778, "model": "sc.receipt.income"},
            },
            "entry_intent": "handling",
            "entry_intent_label": "办理",
            "disposition_policy": "merge_by_category",
            "integration_target": "sc.receipt.income 收款登记",
            "release_state": "released",
            "enabled": True,
        }
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.finance",
                        "group_label": "财务中心",
                        "menus": [
                            {
                                **common,
                                "menu_key": "receipt",
                                "label": "收入",
                                "menu_id": 539,
                                "route": "/a/778?menu_id=539",
                                "action_id": 778,
                                "menu_xmlid": "smart_construction_core.menu_sc_user_income",
                                "visible_menu_path": "智慧施工管理平台 / 财务中心 / 收款管理 / 收入",
                            }
                        ],
                    }
                ]
            },
            role_surface={
                "role_code": "business_config_admin",
                "discover_installed_capabilities": True,
                "is_business_config_admin": True,
            },
            native_nav=[self._native_leaf(menu_id=539, action_id=778, menu_xmlid="smart_construction_core.menu_sc_user_income", model="sc.receipt.income", route="/a/778?menu_id=539")],
        )

        finance = next(group for group in (nav[0].get("children") or []) if group.get("label") == "财务中心")
        receipt_group = next(child for child in finance.get("children") or [] if child.get("label") == "收款管理")
        receipt_meta = receipt_group.get("meta") or {}
        self.assertTrue(receipt_meta.get("explicit_menu_path_group"))
        self.assertNotIn("entry_intent", receipt_meta)
        self.assertNotIn("entry_target", receipt_meta)
        self.assertNotIn("business_entry_group", receipt_meta)
        leaf = receipt_group["children"][0]
        self.assertEqual(leaf.get("label"), "收入")
        self.assertEqual((leaf.get("meta") or {}).get("entry_intent"), "handling")

    def test_explicit_menu_path_group_uses_native_group_config_menu_id(self):
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.config",
                        "group_label": "配置中心",
                        "menus": [
                            {
                                "menu_key": "menu_config",
                                "label": "菜单配置",
                                "menu_id": 646,
                                "route": "/a/841?menu_id=646",
                                "action_id": 841,
                                "menu_xmlid": "smart_construction_core.menu_ui_menu_config_policy_business_config",
                                "res_model": "ui.menu.config.policy",
                                "visible_menu_path": "智慧施工管理平台 / 配置中心 / 低代码系统配置 / 菜单配置",
                                "entry_intent": "config",
                                "release_state": "released",
                                "enabled": True,
                            }
                        ],
                    }
                ]
            },
            role_surface=self._runtime_role_surface("business_config_admin", is_business_config_admin=True),
            native_nav=[
                {
                    "label": "智慧施工管理平台",
                    "menu_id": 291,
                    "children": [
                        {
                            "label": "配置中心",
                            "menu_id": 297,
                            "children": [
                                {
                                    "label": "低代码系统配置",
                                    "menu_id": 861,
                                    "children": [
                                        self._native_leaf(
                                            label="菜单配置",
                                            menu_id=646,
                                            route="/a/841?menu_id=646",
                                            action_id=841,
                                            model="ui.menu.config.policy",
                                        )
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
        )

        config_center = next(group for group in (nav[0].get("children") or []) if group.get("label") == "产品配置")
        lowcode_group = next(child for child in config_center.get("children") or [] if child.get("label") == "低代码系统配置")
        self.assertEqual(lowcode_group.get("config_menu_id"), 861)
        self.assertTrue(lowcode_group.get("configurable"))
        self.assertEqual((lowcode_group.get("config_ref") or {}).get("id"), 861)

    def test_legacy_config_center_policy_merges_into_product_configuration(self):
        menu_xmlid = "smart_construction_core.menu_ui_menu_config_policy_business_config"
        nav = menu_service.MenuService().build_nav(
            policy={
                "menu_groups": [
                    {
                        "group_key": "construction.config",
                        "group_label": "配置中心",
                        "menus": [
                            {
                                "menu_key": "menu_config",
                                "label": "菜单配置",
                                "menu_id": 419,
                                "route": "/a/98?menu_id=419",
                                "action_id": 98,
                                "menu_xmlid": menu_xmlid,
                                "res_model": "ui.menu.config.policy",
                                "visible_menu_path": "智慧施工管理平台 / 配置中心 / 低代码系统配置 / 菜单配置",
                                "entry_intent": "config",
                                "release_state": "released",
                                "enabled": True,
                            }
                        ],
                    }
                ]
            },
            role_surface={
                "role_code": "business_config_admin",
                "discover_installed_capabilities": True,
            },
            native_nav=[
                {
                    "label": "智慧施工管理平台",
                    "menu_id": 291,
                    "meta": {"menu_xmlid": "smart_construction_core.menu_sc_root"},
                    "children": [
                        {
                            "label": "产品配置",
                            "menu_id": 297,
                            "meta": {"menu_xmlid": "smart_construction_core.menu_sc_business_config_center"},
                            "children": [
                                {
                                    "label": "低代码系统配置",
                                    "menu_id": 861,
                                    "meta": {"menu_xmlid": "smart_construction_core.menu_sc_lowcode_system_config_group"},
                                    "children": [
                                        self._native_leaf(
                                            label="菜单配置",
                                            menu_xmlid=menu_xmlid,
                                            menu_id=419,
                                            route="/a/98?menu_id=419",
                                            action_id=98,
                                            model="ui.menu.config.policy",
                                        )
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ],
        )

        labels = [group.get("label") for group in (nav[0].get("children") or [])]
        self.assertEqual(labels.count("产品配置"), 1)
        self.assertNotIn("配置中心", labels)


if __name__ == "__main__":
    unittest.main()
