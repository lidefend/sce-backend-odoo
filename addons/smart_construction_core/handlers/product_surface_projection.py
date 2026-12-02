# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler


class _ProductProjectionHandler(BaseIntentHandler):
    EXECUTION_FAMILY = "projection_read"
    NO_BUSINESS_FACT_AUTHORITY = True

    def _meta(self):
        return {
            "intent": self.INTENT_TYPE,
            "source_authority": self.source_authority_contract(),
        }

    def _ok(self, data):
        return {"ok": True, "data": data, "meta": self._meta()}


class CapabilityMatrixIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "capability.matrix"
    DESCRIPTION = "Project the current user's capability matrix"
    SOURCE_KIND = "industry_capability_matrix_projection"
    SOURCE_AUTHORITIES = (
        "sc.capability",
        "res.groups",
        "ir.ui.menu",
        "ir.actions.act_window",
    )

    def handle(self, payload=None, ctx=None):
        from ..services.capability_matrix_service import CapabilityMatrixService

        data = CapabilityMatrixService(self.env).build_matrix()
        data["schema_version"] = "capability-matrix-v1"
        return self._ok(data)


class ProjectCapabilitiesIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "project.capabilities"
    DESCRIPTION = "Project lifecycle capabilities for one visible project"
    SOURCE_KIND = "project_lifecycle_capability_projection"
    SOURCE_AUTHORITIES = (
        "project.project",
        "lifecycle_capability_matrix",
        "ir.model.access",
        "ir.rule",
    )

    def handle(self, payload=None, ctx=None):
        from ..services.lifecycle_capability_service import LifecycleCapabilityService

        project_id = self.get_int("project_id") or self.get_int("id")
        if project_id <= 0:
            return self.err(400, "project_id invalid")
        project = self.env["project.project"].browse(project_id).exists()
        if not project:
            return self.err(404, "Project not found")
        project.check_access_rights("read")
        project.check_access_rule("read")
        data = LifecycleCapabilityService(self.env).describe_project(project)
        data["project_id"] = project.id
        data["schema_version"] = "lifecycle-capability-v1"
        return self._ok(data)


class ProjectInsightIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "project.insight"
    DESCRIPTION = "Project the authoritative business insight for one visible project"
    SOURCE_KIND = "project_business_insight_projection"
    SOURCE_AUTHORITIES = (
        "project.project",
        "sc.business.fact",
        "ir.model.access",
        "ir.rule",
    )

    def handle(self, payload=None, ctx=None):
        from ..services.insight.project_insight_service import ProjectInsightService

        if self.get_str("model", "project.project") != "project.project":
            return self.err(400, "project.insight requires model project.project")

        project_id = self.get_int("project_id") or self.get_int("id")
        if project_id <= 0:
            return self.err(400, "project_id invalid")
        project = self.env["project.project"].browse(project_id).exists()
        if not project:
            return self.err(404, "Project not found")
        project.check_access_rights("read")
        project.check_access_rule("read")
        scene = self.get_str("scene", "project.entry") or "project.entry"
        return self._ok(ProjectInsightService(self.env).get_insight(project, scene=scene))


class PortalDashboardIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "portal.dashboard"
    DESCRIPTION = "Project the current user's portal dashboard entries"
    SOURCE_KIND = "portal_dashboard_projection"
    SOURCE_AUTHORITIES = (
        "ir.ui.menu",
        "ir.actions.act_window",
        "res.groups",
    )

    def handle(self, payload=None, ctx=None):
        from ..services.portal_dashboard_service import PortalDashboardService

        data = PortalDashboardService(self.env).build_dashboard()
        data["schema_version"] = "portal-dashboard-v1"
        return self._ok(data)


class PortalLifecycleContractIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "portal.lifecycle.contract"
    DESCRIPTION = "Project the lifecycle dashboard contract through the intent boundary"
    SOURCE_KIND = "portal_lifecycle_contract_projection"
    SOURCE_AUTHORITIES = ("lifecycle_capability_matrix", "res.company", "res.users", "ir.config_parameter")

    def handle(self, payload=None, ctx=None):
        from ..services.portal_lifecycle_contract_service import PortalContractService

        enabled = self.env["ir.config_parameter"].sudo().get_param("sc.portal.lifecycle.enabled", "1")
        if str(enabled).strip().lower() not in {"1", "true", "yes", "on"}:
            return self.err(404, "Portal disabled")
        return self._ok(PortalContractService(self.env).build_lifecycle_dashboard(
            route=self.get_str("route", "/portal/lifecycle"),
            trace_id=(self.context or {}).get("trace_id"),
        ))




def _preference_payload(preference):
    return {
        "default_scene": preference.default_scene_id.code if preference.default_scene_id else None,
        "pinned_tile_keys": preference.pinned_tile_keys or [],
        "recent_tiles": preference.recent_tiles or [],
    }


class ScenePreferenceGetIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "scene.preference.get"
    DESCRIPTION = "Read the current user's scene preferences"
    SOURCE_KIND = "scene_user_preference_projection"
    SOURCE_AUTHORITIES = (
        "sc.user.preference",
        "sc.scene",
        "ir.rule",
    )

    def handle(self, payload=None, ctx=None):
        preference = self.env["sc.user.preference"].search(
            [("user_id", "=", self.env.user.id)],
            limit=1,
        )
        return self._ok(_preference_payload(preference) if preference else {
            "default_scene": None,
            "pinned_tile_keys": [],
            "recent_tiles": [],
        })


class ScenePreferenceSetIntentHandler(_ProductProjectionHandler):
    ACL_MODE = 'record_rule'
    EXECUTION_POLICIES = ('read_subject_mutation',)
    INTENT_TYPE = "scene.preference.set"
    DESCRIPTION = "Update the current user's scene preferences"
    EXECUTION_FAMILY = "configuration_lifecycle"
    REQUIRED_GROUPS = ["smart_construction_core.group_sc_internal_user"]
    SOURCE_KIND = "scene_user_preference_configuration"
    SOURCE_AUTHORITIES = (
        "sc.user.preference",
        "sc.scene",
        "ir.model.access",
        "ir.rule",
    )

    def handle(self, payload=None, ctx=None):
        values = {}
        default_scene_code = self.get_str("default_scene")
        if default_scene_code:
            scene = self.env["sc.scene"].search([
                ("code", "=", default_scene_code),
                ("state", "=", "published"),
            ], limit=1)
            if not scene or not scene._user_allowed(self.env.user):
                return self.err(403, "default_scene is not available to the current user")
            values["default_scene_id"] = scene.id
        for field in ("pinned_tile_keys", "recent_tiles"):
            if field in self.params:
                value = self.params[field]
                if not isinstance(value, list):
                    return self.err(400, "%s must be a list" % field)
                values[field] = value

        Preference = self.env["sc.user.preference"]
        preference = Preference.search(
            [("user_id", "=", self.env.user.id)], limit=1,
        )
        if preference:
            preference.write(values)
        else:
            preference = Preference.create({"user_id": self.env.user.id, **values})
        return self._ok(_preference_payload(preference))


class SceneCatalogIntentHandler(_ProductProjectionHandler):
    EXECUTION_POLICIES = ('read',)
    INTENT_TYPE = "scene.catalog"
    SOURCE_KIND = "native_scene_catalog_projection"
    SOURCE_AUTHORITIES = ("sc.scene", "sc.user.preference", "ir.model.access", "ir.rule")

    def handle(self, payload=None, ctx=None):
        from ..services.scene_template_apply_service import user_is_scene_configuration_admin
        include_tests = self.get_bool("include_tests", False) and user_is_scene_configuration_admin(self.env.user)
        domain = [("active", "=", True), ("state", "=", "published")]
        if not include_tests:
            domain.append(("is_test", "=", False))
        scenes = self.env["sc.scene"].search(domain, order="sequence, id")
        visible = {scene.id: scene.to_public_dict(self.env.user) for scene in scenes if scene._user_allowed(self.env.user)}
        rows = list(visible.values())
        pref = self.env["sc.user.preference"].search([("user_id", "=", self.env.uid)], limit=1)
        preferred = visible.get(pref.default_scene_id.id) if pref else None
        default = preferred["code"] if preferred else None
        if not default:
            default = next((row["code"] for row in rows if row.get("is_default")), rows[0]["code"] if rows else None)
        return self._ok({"scenes": rows, "count": len(rows), "default_scene": default})
