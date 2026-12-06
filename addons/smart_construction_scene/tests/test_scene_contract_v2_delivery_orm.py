# -*- coding: utf-8 -*-
"""Scene-owned ORM proof for Atomic delivery through the native Contract V2 path."""

import types
from copy import deepcopy

from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.contract_version_negotiation import (
    WEB_CLIENT_CONTRACT_CAPABILITIES,
)
from odoo.addons.smart_core.delivery.scene_shell_compiler import (
    scene_declaration_organization,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_construction_scene.scene_registry import (
    load_effective_scene_declarations,
)


@tagged(
    "post_install",
    "-at_install",
    "smart_construction_core",
    "scene_contract_v2_atomic_native_orm",
)
class TestAtomicSceneNativeDeliveryOrm(TransactionCase):
    def _envelope(self, result):
        return result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result

    def _handler(self, user):
        user_env = self.env(
            user=user,
            context={
                **self.env.context,
                "allowed_company_ids": user.company_ids.ids,
            },
        )
        handler = UiContractV2Handler(
            user_env,
            su_env=self.env["ir.model"].sudo().env,
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers={}),
            ),
        )
        handler._scene_declarations = lambda: load_effective_scene_declarations(
            self.env
        )
        return handler

    def _request(self, **params):
        return {
            "source_type": "scene_contract",
            "scene_key": "project.management",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            "delivery_profile": "full",
            **params,
        }

    def _caller(self):
        return self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Atomic Contract V2 caller",
            "login": "atomic_contract_v2_caller",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("smart_construction_core.group_sc_cap_project_manager").id,
            ])],
        })

    def test_project_management_uses_declared_native_action_and_view(self):
        caller = self._caller()
        scene = self.env["sc.scene"].sudo().search([
            ("code", "=", "project.management"),
        ], limit=1)
        self.assertTrue(scene)
        self.assertEqual(scene.state, "published")
        self.assertTrue(scene.active_version_id)
        self.assertEqual(scene.active_version_id.payload_json.get("scene_type"), "atomic")
        self.assertEqual(
            scene.active_version_id.payload_json["target"]["record_id_from"],
            "project_id",
        )
        handler = self._handler(caller)
        declaration_codes = {
            str(row.get("code") or row.get("key") or "").strip()
            for row in handler._scene_declarations()
            if isinstance(row, dict)
        }
        self.assertIn("project.management", declaration_codes, sorted(declaration_codes))
        declaration = handler._scene_declaration("project.management")
        declared_target = declaration.get("target") or {}
        for key in (
            "action_xmlid",
            "menu_xmlid",
            "model",
            "view_xmlid",
            "view_type",
            "record_id_from",
        ):
            self.assertEqual(
                declared_target.get(key),
                scene.active_version_id.payload_json["target"].get(key),
                key,
            )
        self.assertEqual(
            scene_declaration_organization(declaration),
            "atomic",
            {
                key: declaration.get(key)
                for key in (
                    "scene_type",
                    "tiles",
                    "providers",
                    "provider_refs",
                    "related_scenes",
                    "blocks",
                    "page",
                )
            },
        )
        project = self.env["project.project"].create({
            "name": "Atomic Contract V2 project",
            "company_id": self.env.company.id,
            "manager_id": caller.id,
            "user_id": caller.id,
        })
        result = self._envelope(handler.handle(
            self._request(project_id=project.id)
        ))
        self.assertTrue(result.get("ok"), result)

        contract = result["data"]
        envelope = contract["sceneEnvelope"]
        action = self.env.ref("smart_construction_core.action_project_dashboard")
        menu = self.env.ref("smart_construction_core.menu_sc_project_management_scene")
        view = self.env.ref(
            "smart_construction_core.view_project_dashboard_readonly_form"
        )

        self.assertEqual(envelope["schemaVersion"], "1.0.0")
        self.assertEqual(envelope["identity"]["key"], "project.management")
        self.assertEqual(envelope["identity"]["organization"], "atomic")
        self.assertEqual(envelope["admission"]["mode"], "scene")
        self.assertEqual(envelope["nativeTarget"]["actionId"], action.id)
        self.assertEqual(envelope["nativeTarget"]["menuId"], menu.id)
        self.assertEqual(envelope["nativeTarget"]["model"], "project.project")
        self.assertEqual(envelope["nativeTarget"]["viewType"], "form")
        self.assertEqual(contract["pageInfo"]["viewType"], "form")
        self.assertEqual(contract["dataContract"]["mainData"]["id"], project.id)
        self.assertEqual(
            contract["dataContract"]["dataMeta"]["sourceContext"]["formViewId"],
            view.id,
        )
        self.assertEqual(view.model, "project.project")
        self.assertEqual(result["meta"]["source_type"], "native_form_projection")
        self.assertNotIn("page_orchestration", contract)
        self.assertTrue(
            contract["layoutContract"]["containerTree"],
            "the native form projection must retain the selected native view",
        )

    def test_declared_view_must_belong_to_the_native_action(self):
        handler = self._handler(self._caller())
        declaration = deepcopy(handler._scene_declaration("project.management"))
        declaration["target"]["view_xmlid"] = (
            "smart_construction_core.view_project_form_sc_core"
        )
        native_params, error = handler._resolve_scene_native_request(
            declaration,
            {"scene_key": "project.management"},
        )
        self.assertIsNone(native_params)
        self.assertIsNotNone(error)
        self.assertEqual(error.code, 409)
        self.assertIn("is not bound to action", error.error["message"])

    def test_missing_declared_record_context_fails_closed(self):
        result = self._envelope(self._handler(self._caller()).handle(self._request()))
        self.assertFalse(result.get("ok", True))
        self.assertEqual(result["error"]["code"], 409)
        self.assertIn("SCENE_RECORD_CONTEXT_INVALID", result["error"]["message"])

    def test_declared_record_context_is_revalidated_by_record_rules(self):
        caller = self._caller()
        other_company = self.env["res.company"].create({
            "name": "Atomic Contract V2 other company",
        })
        other_project = self.env["project.project"].create({
            "name": "Atomic Contract V2 denied project",
            "company_id": other_company.id,
            "manager_id": caller.id,
            "user_id": caller.id,
        })
        with self.assertRaises(AccessError):
            self._handler(caller).handle(
                self._request(project_id=other_project.id)
            )
