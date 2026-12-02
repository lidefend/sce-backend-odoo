# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from odoo.exceptions import AccessError

from odoo.addons.smart_construction_core.handlers.product_surface_projection import (
    CapabilityMatrixIntentHandler,
    PortalDashboardIntentHandler,
    PortalLifecycleContractIntentHandler,
    PortalExecuteButtonContractIntentHandler,
    ProjectCapabilitiesIntentHandler,
    ProjectInsightIntentHandler,
    ScenePreferenceGetIntentHandler,
    ScenePreferenceSetIntentHandler,
)


@tagged("post_install", "-at_install", "product_surface_projection")
class TestProductSurfaceProjectionHandlers(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project = cls.env["project.project"].create({"name": "Projection handler project"})

    def _run(self, handler_cls, params, *, family="projection_read"):
        result = handler_cls(
            self.env,
            payload={"intent": handler_cls.INTENT_TYPE, "params": params},
        ).run()
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok"), envelope)
        self.assertEqual(handler_cls.execution_family(), family)
        authority = envelope["meta"]["source_authority"]
        self.assertEqual(authority["kind"], handler_cls.SOURCE_KIND)
        self.assertEqual(authority["authorities"], list(handler_cls.SOURCE_AUTHORITIES))
        return envelope["data"]

    def test_capability_matrix_projects_schema_and_sections(self):
        data = self._run(CapabilityMatrixIntentHandler, {})
        self.assertEqual(data["schema_version"], "capability-matrix-v1")
        self.assertIsInstance(data.get("sections"), list)

    def test_project_capabilities_binds_visible_project_identity(self):
        data = self._run(ProjectCapabilitiesIntentHandler, {"project_id": self.project.id})
        self.assertEqual(data["project_id"], self.project.id)
        self.assertEqual(data["schema_version"], "lifecycle-capability-v1")

    def test_project_insight_reads_the_project(self):
        data = self._run(ProjectInsightIntentHandler, {"project_id": self.project.id})
        self.assertIsInstance(data, dict)

    def test_project_insight_rejects_another_model_identity(self):
        result = ProjectInsightIntentHandler(self.env, payload={
            "intent": "project.insight",
            "params": {"model": "project.task", "project_id": self.project.id},
        }).run()
        result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertFalse(result.get("ok"), result)

    def test_portal_dashboard_projects_visible_entries(self):
        data = self._run(PortalDashboardIntentHandler, {})
        self.assertEqual(data["schema_version"], "portal-dashboard-v1")
        self.assertIsInstance(data.get("entries"), list)

    def test_lifecycle_contract_resolves_through_installed_registry(self):
        from odoo.addons.smart_core.core.intent_router import resolve_handler

        handler_cls = resolve_handler("portal.lifecycle.contract", self.env)
        self.assertIs(handler_cls, PortalLifecycleContractIntentHandler)
        data = self._run(handler_cls, {"route": "/portal/lifecycle"})
        self.assertEqual(data["schema_version"], "portal-lifecycle-v1")
        self.assertEqual(data["profile"]["company_id"], self.env.company.id)
        self.assertNotIn("login", data["profile"])
        self.assertNotIn("db", data["profile"])

    def test_lifecycle_contract_respects_disabled_configuration(self):
        self.env["ir.config_parameter"].sudo().set_param("sc.portal.lifecycle.enabled", "0")
        result = PortalLifecycleContractIntentHandler(self.env).run()
        result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 404)

    def test_portal_action_contract_projects_native_access(self):
        data = self._run(PortalExecuteButtonContractIntentHandler, {
            "model": "project.project",
            "res_id": self.project.id,
            "method": "action_portal_ping",
        })
        self.assertTrue(data["allowed"])
        self.assertEqual(data["target"]["model"], "project.project")
        self.assertEqual(data["target"]["res_id"], self.project.id)

    def test_scene_preference_get_is_read_only(self):
        data = self._run(ScenePreferenceGetIntentHandler, {})
        self.assertEqual(data["pinned_tile_keys"], [])
        self.assertFalse(self.env["sc.user.preference"].search([
            ("user_id", "=", self.env.user.id),
        ]))

    def test_scene_preference_set_uses_actor_owned_record(self):
        data = self._run(
            ScenePreferenceSetIntentHandler,
            {"pinned_tile_keys": ["project.board"], "recent_tiles": ["contract.ledger"]},
            family="configuration_lifecycle",
        )
        self.assertEqual(data["pinned_tile_keys"], ["project.board"])
        preference = self.env["sc.user.preference"].search([
            ("user_id", "=", self.env.user.id),
        ], limit=1)
        self.assertTrue(preference)
        self.assertEqual(preference.recent_tiles, ["contract.ledger"])

    def test_preference_actor_cannot_target_another_users_record(self):
        actor = new_test_user(self.env, login="projection_preference_actor",
                              groups="smart_construction_core.group_sc_internal_user")
        other = new_test_user(self.env, login="projection_preference_other",
                              groups="smart_construction_core.group_sc_internal_user")
        foreign = self.env["sc.user.preference"].create({
            "user_id": other.id, "pinned_tile_keys": ["unchanged"],
        })
        result = ScenePreferenceSetIntentHandler(self.env(user=actor), payload={
            "intent": "scene.preference.set",
            "params": {"user_id": other.id, "id": foreign.id,
                       "pinned_tile_keys": ["actor-only"]},
        }).run()
        result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(foreign.pinned_tile_keys, ["unchanged"])
        own = self.env["sc.user.preference"].search([("user_id", "=", actor.id)])
        self.assertEqual(own.pinned_tile_keys, ["actor-only"])
        with self.assertRaises(AccessError):
            foreign.with_user(actor).write({"pinned_tile_keys": ["forbidden"]})

    def test_invalid_preference_has_no_partial_write(self):
        preference = self.env["sc.user.preference"].create({
            "user_id": self.env.user.id, "pinned_tile_keys": ["original"],
        })
        result = ScenePreferenceSetIntentHandler(self.env, payload={
            "intent": "scene.preference.set",
            "params": {"pinned_tile_keys": ["must-not-stick"], "recent_tiles": "invalid"},
        }).run()
        result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertFalse(result.get("ok"), result)
        self.assertEqual(preference.pinned_tile_keys, ["original"])
