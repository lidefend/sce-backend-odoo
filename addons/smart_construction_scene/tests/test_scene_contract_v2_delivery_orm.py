# -*- coding: utf-8 -*-
"""ORM proof that ordinary native pages do not become persistent Scenes."""

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.delivery.scene_shell_compiler import (
    native_delegate_scene_key,
)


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
            "smart_construction_core.menu_sc_project_management_scene"
        )
        scene = self.env["sc.scene"].sudo().search(
            [("code", "=", "project.management")],
            limit=1,
        )

        self.assertFalse(scene)
        self.assertFalse(menu.action)
        self.assertEqual(
            native_delegate_scene_key(
                menu_id=menu.id,
                action_id=action.id,
                menu_xmlid=menu.get_external_id().get(menu.id),
                action_xmlid=action.get_external_id().get(action.id),
            ),
            "entry.smart_construction_core.menu_sc_project_management_scene",
        )
