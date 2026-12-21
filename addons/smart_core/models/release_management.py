# -*- coding: utf-8 -*-
from __future__ import annotations

from copy import deepcopy
from typing import Any

from odoo import api, fields, models, tools
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first


def _text(value: Any) -> str:
    return str(value or "").strip()


class ScProductPolicy(models.Model):
    _name = "sc.product.policy"
    _description = "SC Product Release Policy"
    _order = "base_product_key, edition_key, product_key, id"

    active = fields.Boolean(default=True)
    product_key = fields.Char(required=True, index=True)
    base_product_key = fields.Char(required=True, index=True, default="platform")
    edition_key = fields.Char(required=True, index=True, default="standard")
    state = fields.Selection(
        [("draft", "Draft"), ("preview", "Preview"), ("stable", "Stable"), ("archived", "Archived")],
        default="draft",
        required=True,
        index=True,
    )
    access_level = fields.Selection(
        [("public", "Public"), ("internal", "Internal"), ("role_restricted", "Role Restricted")],
        default="public",
        required=True,
    )
    label = fields.Char(required=True)
    version = fields.Char(default="v1")
    allowed_role_codes = fields.Json(default=list)
    scene_version_bindings = fields.Json(default=dict)
    menu_groups = fields.Json(default=list)
    scenes = fields.Json(default=list)
    business_scene_composition = fields.Json(default=dict)
    capabilities = fields.Json(default=list)
    note = fields.Text()

    _sql_constraints = [
        ("sc_product_policy_product_key_uniq", "unique(product_key)", "Product key must be unique."),
    ]

    @api.model
    def _sc_route_authority_cache_key(self):
        from odoo.addons.smart_core.delivery.runtime_route_authority import principal_group_signature

        return principal_group_signature(self.env)

    @api.model
    @tools.ormcache(
        "self.env.cr.dbname",
        "self.env.user.id",
        "self.env.company.id",
        "tuple(self.env.context.get('allowed_company_ids') or ())",
        "self.env.su",
        "tuple((key, str(self.env.context.get(key) or '')) for key in ('product_key', 'base_product_key', 'edition_key', 'delivery_product_key', 'delivery_base_product_key', 'delivery_edition_key'))",
        "str(self.env.context.get('sc.bundle') or '')",
        "self._sc_route_authority_cache_key()",
    )
    def _published_route_snapshot(self, *, qualified_authority=None):
        """Published route authority for the current principal, process-cached.

        The value is stored in Odoo's default registry cache bucket, so core
        menu / action / xmlid / rule / user writes invalidate it across
        workers. Publication writes below signal the same bucket explicitly.
        """
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            _build_runtime_route_authority,
            index_published_scene_targets,
        )

        authority = (
            _build_runtime_route_authority(self.env)
            if qualified_authority is None else deepcopy(qualified_authority)
        )
        return authority, index_published_scene_targets(authority)

    @api.model
    def published_route_authority(self):
        return self._published_route_snapshot()[0]

    @api.model
    def _remember_startup_route_authority(self, delivery):
        from odoo.addons.smart_core.delivery.effective_delivery_inputs import _resolve_startup_delivery_identity

        # Admission uses the effective product of this environment. Startup can
        # explicitly request a different product. Such results belong to their
        # own request and must not prime this environment's publication cache.
        expected = _resolve_startup_delivery_identity(self.env, dict(self.env.context or {}))
        keys = ("product_key", "base_product_key", "edition_key")
        if any(expected[key] != delivery.identity[key] for key in keys):
            return
        self._published_route_snapshot(qualified_authority=delivery.route_authority)

    @api.model
    def _apply_company_route_scope(self, authority):
        """Extension seam for current company delivery restrictions, never grants."""
        return authority

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env.registry.clear_cache()
        return records

    def write(self, vals):
        if "menu_groups" in vals:
            from odoo.addons.smart_core.delivery.product_policy_normalization import (
                normalize_product_policy_for_env,
            )

            normalized_groups = []
            normalized_capabilities = vals.get("capabilities")
            for rec in self:
                normalized = normalize_product_policy_for_env(
                    rec.env,
                    {
                        **rec.to_runtime_dict(),
                        **vals,
                    },
                )
                normalized_groups.append(normalized.get("menu_groups") or [])
                if normalized_capabilities is None:
                    normalized_capabilities = normalized.get("capabilities")
            if len(self) > 1 and any(
                groups != normalized_groups[0]
                for groups in normalized_groups[1:]
            ):
                from odoo.exceptions import ValidationError

                raise ValidationError(
                    "Product center policy write across multiple policies must "
                    "resolve to the same normalized definitions."
                )
            if len(self) == 1:
                vals = dict(vals)
                vals["menu_groups"] = normalized_groups[0]
                if normalized_capabilities is not None:
                    vals["capabilities"] = normalized_capabilities
        draft_fields = {"menu_groups", "scenes", "business_scene_composition", "capabilities", "scene_version_bindings", "state",
                        "access_level", "allowed_role_codes", "label", "version", "active",
                        "product_key", "base_product_key", "edition_key", "role_catalog", "role_surface"} & set(vals)
        if draft_fields:
            from odoo.exceptions import ValidationError
            for rec in self:
                if all(rec[name] == vals[name] for name in draft_fields):
                    continue
                configured = self.env["ir.config_parameter"].sudo().get_param("smart_core.platform_release_db", "")
                if configured:
                    from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
                    try:
                        ProductPolicyService(self.env)._load_published_policy(
                            product_key=rec.product_key, require_current_schema=True)
                    except Exception as exc:
                        raise ValidationError("Re-freeze and publish the existing catalog before editing; release identity could not be verified: %s" % exc) from exc
                else:
                    published = self.env["sc.edition.release.snapshot"].sudo().search([
                        ("product_key", "=", rec.product_key), ("active", "=", True),
                        ("state", "=", "released"), ("is_active", "=", True)], limit=1)
                    payload = published.snapshot_json if published else {}
                    if published and (not isinstance(payload, dict) or payload.get("policy_snapshot_schema") != "maintained_product_policy.v1"):
                        raise ValidationError("Re-freeze and publish the existing catalog before editing a legacy published policy.")
        result = super().write(vals)
        self.env.registry.clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env.registry.clear_cache()
        return result

    @api.model
    def ensure_platform_default_product_policies(self):
        from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
        from odoo.addons.smart_core.delivery.product_policy_catalog_sync_service import ProductPolicyCatalogSyncService

        service = ProductPolicyService(self.env)
        catalog_sync = ProductPolicyCatalogSyncService(self.env)
        extension_defaults = call_extension_hook_first(
            self.env,
            "smart_core_default_product_policy_specs",
            self.env,
        )
        defaults = list(extension_defaults) if isinstance(extension_defaults, (list, tuple)) else []
        defaults += [
            ("platform.standard", "平台内核标准版"),
            ("platform.preview", "平台内核预览版"),
        ]
        for product_key, label in defaults:
            if self.sudo().with_context(active_test=False).search([("product_key", "=", product_key)], limit=1):
                continue  # Existing empty/archived records are deliberate maintenance.
            identity_base = product_key.split(".", 1)[0] if "." in product_key else product_key
            if catalog_sync._is_catalog_backed_product(
                identity={
                    "product_key": product_key,
                    "base_product_key": identity_base,
                    "edition_key": product_key.split(".", 1)[1] if "." in product_key else "standard",
                }
            ):
                policy = catalog_sync.build_catalog_policy_payload(product_key=product_key)
            else:
                policy = service.get_policy(product_key=product_key)
            values = {
                "active": True,
                "product_key": product_key,
                "base_product_key": _text(policy.get("base_product_key")) or product_key.split(".", 1)[0],
                "edition_key": _text(policy.get("edition_key")) or product_key.split(".", 1)[1],
                "state": "preview" if product_key.endswith(".preview") else (_text(policy.get("state")) or "stable"),
                "access_level": _text(policy.get("access_level")) or "public",
                "allowed_role_codes": policy.get("allowed_role_codes") if isinstance(policy.get("allowed_role_codes"), list) else [],
                "label": label,
                "version": _text(policy.get("version")) or "v1",
                "scene_version_bindings": policy.get("scene_version_bindings") if isinstance(policy.get("scene_version_bindings"), dict) else {},
                "menu_groups": policy.get("menu_groups") if isinstance(policy.get("menu_groups"), list) else [],
                "scenes": policy.get("scenes") if isinstance(policy.get("scenes"), list) else [],
                "business_scene_composition": policy.get("business_scene_composition") if isinstance(policy.get("business_scene_composition"), dict) else {},
                "capabilities": policy.get("capabilities") if isinstance(policy.get("capabilities"), list) else [],
                "note": "platform seeded product policy",
            }
            rec = self.sudo().search([("product_key", "=", product_key)], limit=1)
            if rec:
                rec.write(values)
            else:
                self.sudo().create(values)
        self.env["ir.config_parameter"].sudo().set_param(
            "smart_core.release_operator.product_base_keys",
            ",".join(dict.fromkeys([_text(key).split(".", 1)[0] for key, _label in defaults if _text(key)])),
        )
        return True

    def to_runtime_dict(self) -> dict[str, Any]:
        from odoo.addons.smart_core.delivery.product_policy_service import ProductPolicyService
        from odoo.addons.smart_core.delivery.product_policy_normalization import (
            normalize_product_policy_for_env,
        )

        self.ensure_one()
        payload = {
            "id": int(self.id),
            "active": bool(self.active),
            "product_key": _text(self.product_key),
            "base_product_key": _text(self.base_product_key),
            "edition_key": _text(self.edition_key),
            "state": _text(self.state),
            "access_level": _text(self.access_level),
            "allowed_role_codes": self.allowed_role_codes if isinstance(self.allowed_role_codes, list) else [],
            "label": _text(self.label),
            "version": _text(self.version) or "v1",
            "scene_version_bindings": self.scene_version_bindings if isinstance(self.scene_version_bindings, dict) else {},
            "menu_groups": self.menu_groups if isinstance(self.menu_groups, list) else [],
            "scenes": self.scenes if isinstance(self.scenes, list) else [],
            "business_scene_composition": self.business_scene_composition if isinstance(self.business_scene_composition, dict) else {},
            "capabilities": self.capabilities if isinstance(self.capabilities, list) else [],
            "note": _text(self.note),
            "policy_source_authority": ProductPolicyService.source_authority_contract(),
        }
        return normalize_product_policy_for_env(self.env, payload)

    def action_freeze_candidate(self):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService

        for rec in self:
            EditionReleaseSnapshotService(rec.env).freeze_release_surface(
                product_key=rec.product_key,
                version=rec.version or "v1",
                note="frozen by platform product policy action",
                replace_active=False,
            )
        return True


class ScSceneSnapshot(models.Model):
    _name = "sc.scene.snapshot"
    _description = "SC Scene Release Snapshot"
    _order = "scene_key, product_key, version desc, id desc"

    active = fields.Boolean(default=True)
    scene_key = fields.Char(required=True, index=True)
    product_key = fields.Char(required=True, index=True)
    version = fields.Char(default="v1", required=True, index=True)
    channel = fields.Char(default="stable", required=True, index=True)
    state = fields.Selection(
        [("draft", "Draft"), ("stable", "Stable"), ("archived", "Archived")],
        default="draft",
        required=True,
        index=True,
    )
    is_active = fields.Boolean(default=False, index=True)
    contract_json = fields.Json(default=dict)
    meta_json = fields.Json(default=dict)
    source_ref = fields.Char()
    note = fields.Text()

    def to_runtime_dict(self) -> dict[str, Any]:
        self.ensure_one()
        return {
            "id": int(self.id),
            "active": bool(self.active),
            "scene_key": _text(self.scene_key),
            "product_key": _text(self.product_key),
            "version": _text(self.version) or "v1",
            "channel": _text(self.channel) or "stable",
            "state": _text(self.state),
            "is_active": bool(self.is_active),
            "contract_json": self.contract_json if isinstance(self.contract_json, dict) else {},
            "meta_json": self.meta_json if isinstance(self.meta_json, dict) else {},
            "source_ref": _text(self.source_ref),
            "note": _text(self.note),
        }


class ScEditionReleaseSnapshot(models.Model):
    _name = "sc.edition.release.snapshot"
    _description = "SC Edition Release Snapshot"
    _order = "released_at desc, activated_at desc, frozen_at desc, id desc"

    active = fields.Boolean(default=True)
    state = fields.Selection(
        [("candidate", "Candidate"), ("approved", "Approved"), ("released", "Released"), ("superseded", "Superseded")],
        default="candidate",
        required=True,
        index=True,
    )
    product_key = fields.Char(required=True, index=True)
    base_product_key = fields.Char(required=True, index=True)
    edition_key = fields.Char(required=True, index=True)
    label = fields.Char()
    version = fields.Char(default="v1", required=True, index=True)
    channel = fields.Char(default="stable", required=True, index=True)
    is_active = fields.Boolean(default=False, index=True)
    frozen_at = fields.Datetime()
    approved_at = fields.Datetime()
    released_at = fields.Datetime()
    activated_at = fields.Datetime()
    superseded_at = fields.Datetime()
    source_policy_id = fields.Many2one("sc.product.policy", ondelete="set null")
    promoted_from_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    rollback_target_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    replaced_by_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    snapshot_json = fields.Json(default=dict)
    meta_json = fields.Json(default=dict)
    state_reason = fields.Char()
    promotion_note = fields.Char()
    note = fields.Text()

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state == "candidate"

    def to_runtime_dict(self) -> dict[str, Any]:
        self.ensure_one()
        snapshot = self.snapshot_json
        metadata = self.meta_json
        return {
            "id": int(self.id),
            "active": bool(self.active),
            "state": _text(self.state) or "candidate",
            "product_key": _text(self.product_key),
            "base_product_key": _text(self.base_product_key),
            "edition_key": _text(self.edition_key),
            "label": _text(self.label),
            "version": _text(self.version) or "v1",
            "channel": _text(self.channel) or "stable",
            "is_active": bool(self.is_active),
            "frozen_at": self.frozen_at.isoformat() if self.frozen_at else "",
            "approved_at": self.approved_at.isoformat() if self.approved_at else "",
            "released_at": self.released_at.isoformat() if self.released_at else "",
            "activated_at": self.activated_at.isoformat() if self.activated_at else "",
            "superseded_at": self.superseded_at.isoformat() if self.superseded_at else "",
            "source_policy_id": int(self.source_policy_id.id) if self.source_policy_id else 0,
            "promoted_from_snapshot_id": int(self.promoted_from_snapshot_id.id) if self.promoted_from_snapshot_id else 0,
            "rollback_target_snapshot_id": int(self.rollback_target_snapshot_id.id) if self.rollback_target_snapshot_id else 0,
            "replaced_by_snapshot_id": int(self.replaced_by_snapshot_id.id) if self.replaced_by_snapshot_id else 0,
            "snapshot_json": snapshot if isinstance(snapshot, dict) else {},
            "meta_json": metadata if isinstance(metadata, dict) else {},
            "state_reason": _text(self.state_reason),
            "promotion_note": _text(self.promotion_note),
            "note": _text(self.note),
        }

    def action_approve(self):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_promotion_service import EditionReleaseSnapshotPromotionService

        service = EditionReleaseSnapshotPromotionService(self.env)
        for rec in self:
            service.promote_to_approved(int(rec.id), state_reason="approved_from_platform_admin", promotion_note="approved from platform admin")
        return True

    def action_release(self):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_promotion_service import EditionReleaseSnapshotPromotionService

        service = EditionReleaseSnapshotPromotionService(self.env)
        for rec in self:
            service.promote_to_released(
                int(rec.id),
                replace_active=True,
                state_reason="released_from_platform_admin",
                promotion_note="released from platform admin",
            )
        return True

    def action_supersede(self):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_promotion_service import EditionReleaseSnapshotPromotionService

        service = EditionReleaseSnapshotPromotionService(self.env)
        for rec in self:
            service.supersede(int(rec.id), state_reason="superseded_from_platform_admin", promotion_note="superseded from platform admin")
        return True

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env.registry.clear_cache()
        return records

    def write(self, vals):
        result = super().write(vals)
        self.env.registry.clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env.registry.clear_cache()
        return result


class ScReleaseAction(models.Model):
    _name = "sc.release.action"
    _description = "SC Release Action"
    _order = "requested_at desc, id desc"

    active = fields.Boolean(default=True)
    name = fields.Char(required=True)
    action_type = fields.Char(required=True, index=True)
    state = fields.Selection(
        [("pending", "Pending"), ("running", "Running"), ("done", "Done"), ("failed", "Failed"), ("canceled", "Canceled")],
        default="pending",
        required=True,
        index=True,
    )
    product_key = fields.Char(required=True, index=True)
    base_product_key = fields.Char(index=True)
    edition_key = fields.Char(index=True)
    requested_by_user_id = fields.Many2one("res.users", ondelete="set null")
    requested_at = fields.Datetime(default=fields.Datetime.now)
    executed_at = fields.Datetime()
    completed_at = fields.Datetime()
    source_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    target_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    result_snapshot_id = fields.Many2one("sc.edition.release.snapshot", ondelete="set null")
    policy_key = fields.Char()
    approval_required = fields.Boolean(default=False)
    approval_state = fields.Selection(
        [("not_required", "Not Required"), ("pending_approval", "Pending Approval"), ("approved", "Approved"), ("rejected", "Rejected")],
        default="not_required",
        required=True,
    )
    approved_by_user_id = fields.Many2one("res.users", ondelete="set null")
    approved_at = fields.Datetime()
    approval_note = fields.Char()
    allowed_executor_role_codes_json = fields.Json(default=list)
    required_approver_role_codes_json = fields.Json(default=list)
    policy_snapshot_json = fields.Json(default=dict)
    reason_code = fields.Char()
    note = fields.Text()
    request_payload_json = fields.Json(default=dict)
    result_payload_json = fields.Json(default=dict)
    diagnostics_json = fields.Json(default=dict)
    execution_protocol_version = fields.Char(default="v1")
    execution_trace_json = fields.Json(default=dict)

    def to_runtime_dict(self) -> dict[str, Any]:
        self.ensure_one()
        return {
            "id": int(self.id),
            "active": bool(self.active),
            "name": _text(self.name),
            "action_type": _text(self.action_type),
            "state": _text(self.state) or "pending",
            "product_key": _text(self.product_key),
            "base_product_key": _text(self.base_product_key),
            "edition_key": _text(self.edition_key),
            "requested_by_user_id": int(self.requested_by_user_id.id) if self.requested_by_user_id else 0,
            "requested_at": self.requested_at.isoformat() if self.requested_at else "",
            "executed_at": self.executed_at.isoformat() if self.executed_at else "",
            "completed_at": self.completed_at.isoformat() if self.completed_at else "",
            "source_snapshot_id": int(self.source_snapshot_id.id) if self.source_snapshot_id else 0,
            "target_snapshot_id": int(self.target_snapshot_id.id) if self.target_snapshot_id else 0,
            "result_snapshot_id": int(self.result_snapshot_id.id) if self.result_snapshot_id else 0,
            "policy_key": _text(self.policy_key),
            "approval_required": bool(self.approval_required),
            "approval_state": _text(self.approval_state) or "not_required",
            "approved_by_user_id": int(self.approved_by_user_id.id) if self.approved_by_user_id else 0,
            "approved_at": self.approved_at.isoformat() if self.approved_at else "",
            "approval_note": _text(self.approval_note),
            "allowed_executor_role_codes_json": self.allowed_executor_role_codes_json if isinstance(self.allowed_executor_role_codes_json, list) else [],
            "required_approver_role_codes_json": self.required_approver_role_codes_json if isinstance(self.required_approver_role_codes_json, list) else [],
            "policy_snapshot_json": self.policy_snapshot_json if isinstance(self.policy_snapshot_json, dict) else {},
            "reason_code": _text(self.reason_code),
            "note": _text(self.note),
            "request_payload_json": self.request_payload_json if isinstance(self.request_payload_json, dict) else {},
            "result_payload_json": self.result_payload_json if isinstance(self.result_payload_json, dict) else {},
            "diagnostics_json": self.diagnostics_json if isinstance(self.diagnostics_json, dict) else {},
            "execution_protocol_version": _text(self.execution_protocol_version),
            "execution_trace_json": self.execution_trace_json if isinstance(self.execution_trace_json, dict) else {},
        }
