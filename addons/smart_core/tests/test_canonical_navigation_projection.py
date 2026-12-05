# -*- coding: utf-8 -*-
"""Lock on the server-owned canonical navigation projection.

``MenuService.project_canonical_navigation`` is the single projection that turns
the authorized delivery tree into the client's ``canonical_navigation`` v1
carrier.  The client resolves a node without an action target and without a
container authority to ``state="container"``.  The projection used to read
``is_clickable=False`` as "explicitly disabled" on every node, while the
delivery engine marks each published directory group with exactly that flag and
``reason_code=DIRECTORY_ONLY``.  Publishing any product policy that grouped menu
leaves therefore made ``system.init`` fail closed for every user of that policy.
"""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.delivery.menu_service import MenuService


@tagged("post_install", "-at_install", "canonical_navigation_projection")
class TestCanonicalNavigationProjection(TransactionCase):

    @staticmethod
    def _authority(menu_id, action_id, route):
        return {
            "primary_actions": [{
                "menu_id": menu_id,
                "action_id": action_id,
                "route_kind": "menu_action",
                "menu_xmlid": "test.menu_%s" % menu_id,
                "action_xmlid": "test.action_%s" % action_id,
                "source": "unit-test",
                "route": route,
            }],
            "menu_containers": [],
        }

    def test_declared_directory_group_is_a_container_not_a_disabled_entry(self):
        nav = [{
            "key": "root:system_menu",
            "label": "系统菜单",
            "menu_id": 0,
            "children": [{
                "key": "group:catalog.cost.center.budget",
                "label": "项目预算",
                "menu_id": 0,
                "is_clickable": False,
                "availability_status": "ok",
                "reason_code": "DIRECTORY_ONLY",
                "target_type": "directory",
                "delivery_mode": "none",
                "children": [{
                    "key": "system.policy.385",
                    "label": "预算清单",
                    "menu_id": 385,
                    "action_id": 620,
                    "children": [],
                }],
            }],
        }]
        projected = MenuService.project_canonical_navigation(
            nav, self._authority(385, 620, "/a/620?menu_id=385")
        )
        directory = projected[0]["children"][0]
        self.assertEqual(directory["canonical_navigation"]["state"], "container")
        self.assertIsNone(directory["canonical_navigation"]["disabled_reason"])
        self.assertEqual(
            directory["children"][0]["canonical_navigation"]["state"], "enabled"
        )

    def test_action_entry_marked_non_clickable_still_requires_a_server_reason(self):
        nav = [{
            "key": "system.policy.385",
            "label": "预算清单",
            "menu_id": 385,
            "action_id": 620,
            "is_clickable": False,
            "children": [],
        }]
        with self.assertRaises(ValueError) as caught:
            MenuService.project_canonical_navigation(
                nav, self._authority(385, 620, "/a/620?menu_id=385")
            )
        self.assertIn("385/620", str(caught.exception))

    def test_action_entry_marked_non_clickable_with_reason_projects_disabled(self):
        nav = [{
            "key": "system.policy.385",
            "label": "预算清单",
            "menu_id": 385,
            "action_id": 620,
            "is_clickable": False,
            "disabled_reason": "当前账号无权执行此操作",
            "children": [],
        }]
        projected = MenuService.project_canonical_navigation(
            nav, self._authority(385, 620, "/a/620?menu_id=385")
        )
        carrier = projected[0]["canonical_navigation"]
        self.assertEqual(carrier["state"], "disabled")
        self.assertEqual(carrier["disabled_reason"], "当前账号无权执行此操作")

    @staticmethod
    def _declared_authority(menu_id, xmlid, scene_key, route):
        return {
            "primary_actions": [],
            "role_home_actions": [{
                "route_kind": "ROLE_HOME_ACTION",
                "menu_id": menu_id,
                "menu_xmlid": xmlid,
                "action_id": 0,
                "name": "角色首页",
                "scene_key": scene_key,
                "route": route,
                "entry_target": {"type": "scene", "scene_key": scene_key, "route": route},
                "allowed_operation": "read",
                "required_capability": "menu_container_visible",
                "context_requirements": {},
                "source": "nav.declared_entry",
            }],
            "menu_containers": [],
        }

    def test_contract_declared_scene_anchor_projects_as_an_enabled_target(self):
        menu_id = 1004
        nav = [{
            "key": "system.entry.1004",
            "label": "角色首页",
            "menu_id": menu_id,
            "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
            "action_id": 0,
            "scene_key": "workspace.home",
            "route": "/s/workspace.home",
            "entry_target": {"type": "scene", "scene_key": "workspace.home", "route": "/s/workspace.home"},
            "children": [],
        }]
        projected = MenuService.project_canonical_navigation(
            nav,
            self._declared_authority(
                menu_id,
                "smart_construction_core.menu_sc_workspace_home",
                "workspace.home",
                "/s/workspace.home",
            ),
        )
        carrier = projected[0]["canonical_navigation"]
        self.assertEqual(carrier["state"], "enabled")
        self.assertEqual(carrier["route"], "/s/workspace.home")
        self.assertEqual(carrier["authority"]["state"], "allowed")
        self.assertEqual(
            carrier["authority"]["key"],
            "ROLE_HOME_ACTION:smart_construction_core.menu_sc_workspace_home:workspace.home",
        )

    def test_actionless_leaf_without_a_declared_entry_still_fails_closed(self):
        nav = [{
            "key": "system.entry.1004",
            "label": "角色首页",
            "menu_id": 1004,
            "action_id": 0,
            "children": [],
        }]
        with self.assertRaises(ValueError) as caught:
            MenuService.project_canonical_navigation(nav, {"primary_actions": [], "menu_containers": []})
        self.assertIn("neither target nor children", str(caught.exception))

    def test_explicit_empty_navigation_root_projects_as_a_container(self):
        nav = [{
            "key": "root:scenario_navigation",
            "label": "业务场景",
            "menu_id": 880000001,
            "children": [],
            "meta": {
                "node_kind": "navigation_root",
                "allow_empty_container": True,
            },
        }]
        projected = MenuService.project_canonical_navigation(
            nav,
            {"primary_actions": [], "menu_containers": []},
        )
        self.assertEqual(projected[0]["canonical_navigation"]["state"], "container")

    def test_empty_allowlist_on_a_non_root_node_stays_closed(self):
        nav = [{
            "key": "group:empty",
            "label": "空分组",
            "menu_id": 0,
            "children": [],
            "meta": {"allow_empty_container": True},
        }]
        with self.assertRaises(ValueError) as caught:
            MenuService.project_canonical_navigation(
                nav,
                {"primary_actions": [], "menu_containers": []},
            )
        self.assertIn("neither target nor children", str(caught.exception))

    def test_directory_declaring_blocked_availability_still_requires_a_reason(self):
        nav = [{
            "key": "group:catalog.report.center",
            "label": "报表中心",
            "menu_id": 0,
            "is_clickable": False,
            "availability_status": "blocked",
            "children": [{
                "key": "system.policy.591",
                "label": "库存统计表",
                "menu_id": 591,
                "action_id": 825,
                "children": [],
            }],
        }]
        with self.assertRaises(ValueError):
            MenuService.project_canonical_navigation(
                nav, self._authority(591, 825, "/a/825?menu_id=591")
            )
