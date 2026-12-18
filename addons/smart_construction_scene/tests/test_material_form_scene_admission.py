from odoo.addons.smart_construction_core.tests.business_case import (
    BusinessTransactionCase,
)
from odoo.addons.smart_core.core.node_component_capabilities import (
    DRAFT_FEEDBACK_CAPABILITY,
    NODE_CAPABILITIES,
)
from odoo.tests.common import tagged


@tagged("post_install", "-at_install", "formal_form_lowcode")
class TestMaterialFormSceneAdmission(BusinessTransactionCase):
    def test_business_config_preview_uses_declared_material_scene(self):
        from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
            PageAssembler,
        )
        from odoo.addons.smart_core.handlers.business_config_change_set import (
            BusinessConfigChangeSetOpenHandler,
            BusinessConfigChangeSetPreviewHandler,
            BusinessConfigChangeSetStageHandler,
        )
        from odoo.addons.smart_core.handlers.ui_contract_v2 import (
            UiContractV2Handler,
            authoritative_form_role_key,
        )

        self.env.user.write({
            "groups_id": [
                (
                    4,
                    self.env.ref(
                        "smart_construction_core.group_sc_cap_material_read"
                    ).id,
                ),
            ],
        })
        self.env.user.invalidate_recordset(["groups_id"])
        action = self.env.ref(
            "smart_construction_core.action_sc_material_inbound_handling"
        )
        view = self.env.ref(
            "smart_construction_core.view_sc_material_inbound_form"
        )
        role = authoritative_form_role_key(self.env)
        declarations = UiContractV2Handler(
            self.env,
            su_env=self.env["ir.model"].sudo().env,
        )._scene_declarations("")
        self.assertFalse(
            any(
                str(row.get("code") or row.get("key") or "") == "material.inbound"
                for row in declarations
            )
        )
        from odoo.addons.smart_core.delivery.scene_shell_compiler import native_delegate_scene_key
        menu = self.env.ref("smart_construction_core.menu_sc_material_inbound")
        self.assertEqual(
            native_delegate_scene_key(
                menu_id=menu.id,
                action_id=action.id,
                menu_xmlid=menu.get_external_id().get(menu.id),
                action_xmlid=action.get_external_id().get(action.id),
            ),
            "entry.smart_construction_core.menu_sc_material_inbound",
        )

        data, _description = PageAssembler(
            self.env,
            self.env["ir.model"].sudo().env,
        ).assemble_page_contract({
            "model": action.res_model,
            "action_id": action.id,
            "view_id": 0,
            "view_types": ["form"],
            "view_type": "form",
        })

        def walk(rows):
            for node in rows:
                if not isinstance(node, dict):
                    continue
                yield node
                for key in ("children", "pages", "tabs", "nodes", "items"):
                    if isinstance(node.get(key), list):
                        yield from walk(node[key])

        field = next(
            node
            for node in walk(data["views"]["form"]["layout"])
            if node.get("type") == "field" and node.get("name") == "keeper_id"
        )

        def invoke(handler_cls, **params):
            result = handler_cls(self.env).handle(payload={
                "params": {
                    "role_key": role,
                    "client_type": "web_pc",
                    "client_contract_capabilities": [
                        *NODE_CAPABILITIES.values(),
                        DRAFT_FEEDBACK_CAPABILITY,
                        "view.form.v1",
                        "view.tree.v1",
                    ],
                    **params,
                },
            })
            self.assertTrue(result.get("ok"), result)
            return result["data"]

        opened = invoke(BusinessConfigChangeSetOpenHandler)
        invoke(
            BusinessConfigChangeSetStageHandler,
            change_set_token=opened["token"],
            config_type="form",
            target_key="view_orchestration:material_scene_admission",
            model=action.res_model,
            view_type="form",
            action_id=action.id,
            view_id=view.id,
            draft_payload={
                "view_orchestration": {
                    "views": {
                        "form": {
                            "node_patches": [{
                                "target": field["native_locator"],
                                "expected": {
                                    key: field.get(key)
                                    for key in ("type", "name", "occurrence_index")
                                },
                                "set": {"label": "物资场景准入"},
                            }],
                        },
                    },
                },
            },
        )
        preview = invoke(
            BusinessConfigChangeSetPreviewHandler,
            change_set_token=opened["token"],
        )
        self.assertTrue(preview["preview"]["token"])

