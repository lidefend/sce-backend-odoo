# -*- coding: utf-8 -*-
"""ORM proof that ordinary native pages do not become persistent Scenes."""

from odoo.tests.common import TransactionCase, tagged

from ..services.capability_scene_targets import build_capability_entry_target


@tagged(
    "post_install",
    "-at_install",
    "smart_construction_core",
    "scene_contract_v2_atomic_native_orm",
)
class TestAtomicSceneNativeDeliveryOrm(TransactionCase):
    def test_project_management_is_a_request_time_native_delegate(self):
        action = self.env.ref("smart_construction_core.action_project_dashboard")
        menu = self.env.ref(
            "smart_construction_core.menu_sc_project_kanban"
        )
        scene = self.env["sc.scene"].sudo().search(
            [("code", "=", "project.management")],
            limit=1,
        )

        self.assertFalse(scene)
        self.assertEqual(menu.action, action)
        for key in ("project.dashboard.enter", "project.dashboard.open"):
            target = build_capability_entry_target(key, env=self.env)
            self.assertEqual(target["menu_xmlid"], menu.get_external_id()[menu.id])
            self.assertEqual(target["action_xmlid"], action.get_external_id()[action.id])
            self.assertEqual(target["scene_key"], "entry.smart_construction_core.menu_sc_project_kanban")
