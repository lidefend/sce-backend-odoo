# -*- coding: utf-8 -*-
"""Real ORM proof for Composite Scene delivery through final Contract V2."""

import types

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_construction_core.services.project_authorization_service import (
    ProjectAuthorizationService,
)


@tagged(
    "post_install",
    "-at_install",
    "smart_construction_core",
    "scene_contract_v2_composite_orm",
)
class TestCompositeSceneContractV2Orm(TransactionCase):
    def _envelope(self, result):
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok", True), envelope)
        return envelope

    def test_composite_scene_uses_the_same_contract_v2_envelope(self):
        caller = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Composite Contract V2 caller",
            "login": "composite_contract_v2_caller",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("smart_construction_core.group_sc_cap_project_manager").id,
            ])],
        })
        project = self.env["project.project"].create({
            "name": "Composite Contract V2 project",
            "company_id": self.env.company.id,
            "manager_id": caller.id,
            "user_id": caller.id,
        })
        caller_env = self.env(user=caller)
        self.assertFalse(caller_env.su)
        self.assertTrue(caller_env["project.project"].search([("id", "=", project.id)]))
        resolution = ProjectAuthorizationService(caller_env).resolve(project_id=project.id)
        self.assertTrue(resolution.available, resolution.diagnostics)

        handler = UiContractV2Handler(
            caller_env,
            su_env=self.env["ir.model"].sudo().env,
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers={}),
            ),
        )
        result = self._envelope(handler.handle({
            "source_type": "scene_contract",
            "scene_key": "project.management",
            "project_id": project.id,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": [
                "container_tree.v2",
                "data_source.v2",
                "action_rule.v2",
            ],
            "delivery_profile": "full",
        }))
        contract = result["data"]
        envelope = contract["sceneEnvelope"]
        self.assertEqual(envelope["schemaVersion"], "1.0.0")
        self.assertEqual(envelope["identity"]["key"], "project.management")
        self.assertEqual(envelope["identity"]["organization"], "composite")
        self.assertEqual(envelope["admission"]["mode"], "scene")
        self.assertEqual(result["meta"]["source_type"], "page_orchestration")
        self.assertNotIn("page_orchestration", contract)
        blocks = [
            widget
            for container in contract["layoutContract"]["containerTree"]
            for widget in container.get("widgetList") or []
        ]
        self.assertTrue(blocks)
        self.assertTrue(all(widget["componentConfig"].get("blockType") for widget in blocks))
        self.assertIn("progress", contract["dataContract"]["dataSource"])
