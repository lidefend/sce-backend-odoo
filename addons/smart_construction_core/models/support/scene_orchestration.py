# -*- coding: utf-8 -*-
from __future__ import annotations

from copy import deepcopy
import logging
import re

from odoo import api, models, fields, _
from odoo.exceptions import UserError
from odoo.addons.smart_core.security.platform_company_access import (
    platform_bump_usage,
    platform_feature_flags_for_user,
    platform_limit_for_company,
    platform_usage_value,
)
from odoo.addons.smart_core.security.platform_admin import user_is_tenant_config_admin

CAPABILITY_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")

_logger = logging.getLogger(__name__)


class ScCapabilityGroup(models.Model):
    _name = "sc.capability.group"
    _description = "SC Capability Group"
    _order = "sequence, id"

    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    key = fields.Char(required=True, index=True)
    label = fields.Char(required=True)
    icon = fields.Char()
    capability_ids = fields.One2many("sc.capability", "group_id", string="Capabilities")

    _sql_constraints = [
        ("sc_capability_group_key_uniq", "unique(key)", "Capability group key must be unique."),
    ]


class ScCapability(models.Model):
    _name = "sc.capability"
    _description = "SC Capability Catalog"
    _order = "sequence, id"
    SOURCE_KIND = "scene_delivery_capability_catalog"
    SOURCE_AUTHORITIES = ("ir.ui.menu", "ir.actions", "res.groups", "smart_core.intent")

    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    key = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    group_id = fields.Many2one("sc.capability.group", string="Capability Group", ondelete="set null")
    ui_label = fields.Char()
    ui_hint = fields.Char()
    intent = fields.Char(help="Intent to execute, e.g. ui.contract / api.data / execute_button")
    required_flag = fields.Char(help="Entitlement flag required to use this capability")
    operations = fields.Char(
        default="read",
        help="Comma-separated native model operations required by this capability.",
    )
    maturity_family = fields.Selection(
        [
            ("window_form", "Window / Model / Views"),
            ("object_action", "Object Action"),
            ("server_action", "Server Action"),
            ("client_action", "Client Action"),
            ("url_action", "URL Action"),
            ("report_action", "Report Action"),
            ("collection_command", "Collection Command"),
            ("collaboration", "Collaboration"),
            ("projection", "Projection"),
            ("automation", "Automation"),
        ],
        help="Native capability family used by the maturity validator.",
    )
    default_payload = fields.Json()
    required_group_ids = fields.Many2many("res.groups", string="Required Groups")
    role_scope = fields.Char(help="Comma-separated role codes, e.g. project_manager,finance_manager")
    capability_scope = fields.Char(help="Comma-separated dependency capability keys")
    tags = fields.Char(help="Comma-separated tags, e.g. project,contract,cost")
    status = fields.Selection(
        [("alpha", "Alpha"), ("beta", "Beta"), ("ga", "GA")],
        default="alpha",
        required=True,
    )
    version = fields.Char(default="v0.1")
    smoke_test = fields.Boolean(default=False, help="Include in capability smoke tests")
    is_test = fields.Boolean(default=False, help="Mark as test-only capability (excluded from lint by default)")

    _sql_constraints = [
        ("sc_capability_key_uniq", "unique(key)", "Capability key must be unique."),
    ]

    def write(self, vals):
        result = super().write(vals)
        if {"default_payload", "active"} & set(vals):
            self.env.registry.clear_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env.registry.clear_cache()
        return result

    @api.model
    def source_authority_contract(self):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "delivery_only": True,
            "no_business_fact_authority": True,
        }

    def _user_allowed(self, user):
        self.ensure_one()
        return bool(self._access_context(user).get("allowed"))

    def _user_visible(self, user):
        self.ensure_one()
        return bool(self._access_context(user).get("visible"))

    @api.model
    def _csv_items(self, raw):
        if not raw:
            return []
        return [x.strip() for x in str(raw).split(",") if x and x.strip()]

    def _role_codes_for_user(self, user):
        if not user:
            return set()
        role_codes = set()
        group_xmlids = user.groups_id.get_external_id().values()
        prefix = "smart_construction_core.group_sc_role_"
        for xmlid in group_xmlids:
            if isinstance(xmlid, str) and xmlid.startswith(prefix):
                role_codes.add(xmlid[len(prefix):])
        if user_is_tenant_config_admin(user):
            role_codes.add("admin")
        return role_codes

    def _flag_enabled(self, flags, flag):
        if not flag:
            return True
        val = (flags or {}).get(flag)
        if isinstance(val, bool):
            return val is True
        if isinstance(val, (int, float)):
            return val == 1
        if isinstance(val, str):
            return val.strip().lower() in {"1", "true", "yes", "y", "on"}
        return False

    @api.model
    def _reason_message(self, reason_code):
        code = str(reason_code or "").upper()
        reason_map = {
            "CAPABILITY_SCOPE_CYCLE": _("能力依赖存在循环"),
            "ROLE_SCOPE_MISMATCH": _("角色范围不匹配"),
            "PERMISSION_DENIED": _("权限不足"),
            "FEATURE_DISABLED": _("订阅未开通"),
            "CAPABILITY_SCOPE_MISSING": _("缺少前置能力"),
            "ACCESS_RESTRICTED": _("当前能力不可用"),
        }
        return reason_map.get(code) or _("当前能力不可用")

    @api.model
    def _normalize_access_result(self, access):
        data = dict(access or {})
        state = str(data.get("state") or "").upper()
        reason_code = str(data.get("reason_code") or "").upper()
        reason = str(data.get("reason") or "")
        if state == "LOCKED":
            if not reason_code:
                reason_code = "ACCESS_RESTRICTED"
            if not reason:
                reason = self._reason_message(reason_code)
        data["state"] = state
        data["reason_code"] = reason_code
        data["reason"] = reason
        return data

    def _access_context(self, user, *, payload=None, published_authority=None):
        return self._normalize_access_result(
            self._access_context_inner(
                user,
                seen=set(),
                payload=payload,
                published_authority=published_authority,
            )
        )

    def _access_context_inner(self, user, seen, *, payload=None, published_authority=None):
        self.ensure_one()
        seen = set(seen or set())
        cap_key = str(self.key or f"id:{self.id}")
        if cap_key in seen:
            return self._normalize_access_result({
                "visible": True,
                "allowed": False,
                "state": "LOCKED",
                "reason_code": "CAPABILITY_SCOPE_CYCLE",
                "reason": self._reason_message("CAPABILITY_SCOPE_CYCLE"),
            })
        seen.add(cap_key)

        payload = self._resolve_payload(self.default_payload if payload is None else payload)
        native_bound = any(payload.get(key) for key in ("action_id", "menu_id", "action_xmlid", "menu_xmlid"))
        if native_bound:
            from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService
            if not user or payload.get("native_reference_error"):
                return self._normalize_access_result({
                    "visible": True, "allowed": False, "state": "LOCKED",
                    "reason_code": "NAVIGATION_AUTHORITY_DENIED",
                    "reason": _("原生入口未获当前有效交付准入"),
                    "decision_source": "odoo_native_permission",
                })
            native_access = MenuFactService(user.with_user(user).env).entry_access(
                menu_id=int(payload.get("menu_id") or 0),
                menu_xmlid=str(payload.get("menu_xmlid") or ""),
                action_id=int(payload.get("action_id") or 0),
                action_xmlid=str(payload.get("action_xmlid") or ""),
                access_mode=(self._csv_items(self.operations) or ["read"])[0],
            )
            if not native_access.get("allowed"):
                return self._normalize_access_result({
                    "visible": True, "allowed": False, "state": "LOCKED",
                    "reason_code": native_access.get("reason_code") or "NAVIGATION_AUTHORITY_DENIED",
                    "reason": _("原生入口未获当前有效交付准入"),
                    "decision_source": "odoo_native_permission",
                })
        else:
            # Role/group mismatch: hide from directory.
            role_scope_items = self._csv_items(self.role_scope)
            if role_scope_items:
                role_codes = self._role_codes_for_user(user)
                if not (set(role_scope_items) & role_codes):
                    return self._normalize_access_result({
                        "visible": False,
                        "allowed": False,
                        "state": "LOCKED",
                        "reason_code": "ROLE_SCOPE_MISMATCH",
                        "reason": self._reason_message("ROLE_SCOPE_MISMATCH"),
                    })
            if self.required_group_ids and not bool(self.required_group_ids & user.groups_id):
                return self._normalize_access_result({
                    "visible": False,
                    "allowed": False,
                    "state": "LOCKED",
                    "reason_code": "PERMISSION_DENIED",
                    "reason": self._reason_message("PERMISSION_DENIED"),
                })

        reason_code = ""
        reason = ""
        allowed = True

        # Entitlement mismatch: visible but locked.
        if self.required_flag:
            flags = platform_feature_flags_for_user(self.env, user) if user else {}
            if not self._flag_enabled(flags, self.required_flag):
                allowed = False
                reason_code = "FEATURE_DISABLED"
                reason = self._reason_message("FEATURE_DISABLED")

        # Capability dependency mismatch: visible but locked.
        dep_keys = self._csv_items(self.capability_scope)
        if dep_keys:
            deps = self.sudo().search([("key", "in", dep_keys), ("active", "=", True)])
            dep_map = {cap.key: cap for cap in deps}
            missing = []
            for key in dep_keys:
                dep = dep_map.get(key)
                if not dep:
                    missing.append(key)
                    continue
                dep_access = dep._access_context_inner(
                    user,
                    seen=seen,
                    published_authority=published_authority,
                )
                if not dep_access.get("allowed"):
                    missing.append(key)
            if missing:
                allowed = False
                reason_code = "CAPABILITY_SCOPE_MISSING"
                reason = _("缺少前置能力: %s") % ",".join(missing)

        state = "READY" if self.status == "ga" else "PREVIEW"
        if not allowed:
            state = "LOCKED"
        return self._normalize_access_result({
            "visible": True,
            "allowed": allowed,
            "state": state,
            "reason_code": reason_code,
            "reason": reason,
        })

    def _resolve_payload(self, payload):
        resolved = dict(payload or {})
        for kind, model in (("menu", "ir.ui.menu"), ("action", "ir.actions.actions")):
            xmlid = resolved.get(f"{kind}_xmlid")
            raw_id = resolved.get(f"{kind}_id")
            if not xmlid and not raw_id:
                continue
            try:
                record_id = int(raw_id or 0)
                ref = self.env.ref(xmlid, raise_if_not_found=False) if xmlid else self.env[model].browse(record_id).exists()
                valid_type = bool(ref) and (ref._name == model if kind == "menu" else ref._name.startswith("ir.actions."))
                if not valid_type or (raw_id and (record_id <= 0 or ref.id != record_id)):
                    raise ValueError("invalid native reference")
                resolved[f"{kind}_id"] = ref.id
            except (TypeError, ValueError, KeyError):
                resolved["native_reference_error"] = "NATIVE_REFERENCE_INVALID"
        return resolved

    def _atomic_capability_maturity(self, user=None, *, payload=None):
        """Derive maturity from Odoo model/view/action/menu/ACL facts.

        The capability record contributes only its stable audit identity and
        native references. This method never treats the payload as a replacement
        for Odoo metadata and never grants authority by itself.
        """
        self.ensure_one()
        actor = (user or self.env.user).with_user(user or self.env.user)
        family = str(self.maturity_family or "").strip()
        if not family:
            return {
                "capability": self.key,
                "family": "",
                "applicable": False,
                "mature": False,
                "reason_code": "ATOMIC_CAPABILITY_FAMILY_UNDECLARED",
                "checks": [],
                "blockers": ["ATOMIC_CAPABILITY_FAMILY_UNDECLARED"],
            }
        if family != "window_form":
            return {
                "capability": self.key,
                "family": family,
                "applicable": False,
                "mature": False,
                "reason_code": "ATOMIC_CAPABILITY_VALIDATOR_NOT_IMPLEMENTED",
                "checks": [],
                "blockers": ["ATOMIC_CAPABILITY_VALIDATOR_NOT_IMPLEMENTED"],
            }
        payload = self._resolve_payload(self.default_payload if payload is None else payload)
        if payload.get("native_reference_error"):
            return {
                "capability": self.key,
                "family": family,
                "applicable": True,
                "mature": False,
                "reason_code": "ATOMIC_NATIVE_REFERENCE_INVALID",
                "checks": [{
                    "check": "native_references_valid",
                    "passed": False,
                    "detail": payload["native_reference_error"],
                }],
                "blockers": ["ATOMIC_NATIVE_REFERENCE_INVALID"],
            }
        native_bound = any(
            payload.get(key)
            for key in ("action_id", "menu_id", "action_xmlid", "menu_xmlid", "model")
        )
        if not native_bound:
            return {
                "capability": self.key,
                "applicable": False,
                "mature": False,
                "reason_code": "ATOMIC_NATIVE_REFERENCE_MISSING",
                "checks": [],
                "blockers": ["ATOMIC_NATIVE_REFERENCE_MISSING"],
            }

        checks = []
        blockers = []

        def check(name, passed, detail=""):
            row = {"check": name, "passed": bool(passed)}
            if detail:
                row["detail"] = str(detail)
            checks.append(row)
            if not passed:
                blockers.append(name)

        action = actor.env.ref(
            str(payload.get("action_xmlid") or ""),
            raise_if_not_found=False,
        ) if payload.get("action_xmlid") else actor.env["ir.actions.actions"].browse(
            int(payload.get("action_id") or 0)
        ).exists()
        check("action_registered", bool(action), payload.get("action_xmlid") or payload.get("action_id"))
        if not action:
            return {
                "capability": self.key,
                "applicable": True,
                "mature": False,
                "reason_code": blockers[0],
                "checks": checks,
                "blockers": blockers,
            }
        if action._name != "ir.actions.act_window":
            return {
                "capability": self.key,
                "family": family,
                "applicable": False,
                "mature": False,
                "reason_code": "ATOMIC_CAPABILITY_FAMILY_MISMATCH",
                "action_id": action.id,
                "action_type": action._name,
                "checks": checks,
                "blockers": ["ATOMIC_CAPABILITY_FAMILY_MISMATCH"],
            }

        model_name = str(payload.get("model") or action.res_model or "").strip()
        check("action_model_declared", bool(model_name), model_name)
        check("model_registered", bool(model_name) and model_name in actor.env, model_name)
        if not model_name or model_name not in actor.env:
            return {
                "capability": self.key,
                "applicable": True,
                "mature": False,
                "reason_code": blockers[0],
                "checks": checks,
                "blockers": blockers,
            }
        check(
            "action_model_matches",
            model_name == str(getattr(action, "res_model", "") or "").strip(),
            "%s == %s" % (model_name, action.res_model),
        )
        model = actor.env[model_name].with_user(actor)
        module_name = str(getattr(model, "_module", "") or "").strip()
        module = actor.env["ir.module.module"].sudo().search(
            [("name", "=", module_name)], limit=1
        )
        check("module_installed", bool(module) and module.state == "installed", module_name)
        check("fields_registered", bool(model._fields), "%s fields" % len(model._fields))

        menu = actor.env.ref(
            str(payload.get("menu_xmlid") or ""),
            raise_if_not_found=False,
        ) if payload.get("menu_xmlid") else actor.env["ir.ui.menu"].browse(
            int(payload.get("menu_id") or 0)
        ).exists()
        check("menu_registered", bool(menu), payload.get("menu_xmlid") or payload.get("menu_id"))
        check("menu_action_bound", bool(menu and menu.action == action), _("菜单与动作绑定"))
        action_groups = getattr(action, "groups_id", actor.env["res.groups"])
        menu_groups = getattr(menu, "groups_id", actor.env["res.groups"])
        check("action_groups_allow_actor", not action_groups or bool(action_groups & actor.groups_id), "")
        check("menu_groups_allow_actor", not menu_groups or bool(menu_groups & actor.groups_id), "")

        view_modes = [
            value.strip()
            for value in str(getattr(action, "view_mode", "") or "").split(",")
            if value.strip()
        ]
        effective_views = {}
        form_buttons = set()
        for view_type in view_modes:
            declared_view = action.view_id if action.view_id and action.view_id.type == view_type else None
            if not declared_view:
                declared_view = actor.env["ir.ui.view"].sudo().search([
                    ("model", "=", model_name),
                    ("type", "=", view_type),
                    ("active", "=", True),
                ], order="priority,id", limit=1)
            check("view_%s_registered" % view_type, bool(declared_view), view_type)
            if declared_view:
                effective_views[view_type] = declared_view.id
                if view_type == "form":
                    arch = declared_view._get_combined_arch()
                    for button in arch.iter("button"):
                        name = str(button.get("name") or "").strip()
                        button_type = str(button.get("type") or "object").strip()
                        if not name:
                            continue
                        form_buttons.add((name, button_type))
                        if button_type == "object":
                            check(
                                "method_callable_%s" % name,
                                callable(getattr(model, name, None)),
                                name,
                            )

        for operation in self._csv_items(self.operations) or ["read"]:
            check(
                "acl_%s" % operation,
                bool(model.check_access_rights(operation, raise_exception=False)),
                model_name,
            )
        record_rule_count = actor.env["ir.rule"].sudo().with_context(
            active_test=False
        ).search_count([("model_id.model", "=", model_name)])
        check("record_rules_registered", record_rule_count > 0, str(record_rule_count))
        reason_code = blockers[0] if blockers else "ATOMIC_CAPABILITY_MATURE"
        return {
            "capability": self.key,
            "family": family,
            "applicable": True,
            "mature": not blockers,
            "reason_code": reason_code,
            "model": model_name,
            "action_id": action.id,
            "menu_id": menu.id if menu else 0,
            "view_ids": effective_views,
            "form_buttons": [
                {"method": method, "type": button_type}
                for method, button_type in sorted(form_buttons)
            ],
            "checks": checks,
            "blockers": blockers,
        }

    def atomic_contract_alignment(self, contract, *, view_type="form"):
        """Compare delivered native buttons with their effective database view."""
        maturity = self._atomic_capability_maturity()
        blockers = list(maturity.get("blockers") or [])
        if maturity.get("family") != "window_form":
            return {
                "capability": self.key,
                "status": "NOT_APPLICABLE",
                "blockers": blockers,
            }
        native_buttons = {
            (row["method"], row["type"])
            for row in maturity.get("form_buttons") or []
            if isinstance(row, dict)
        } if view_type == "form" else set()
        contract_methods = set()
        rules = ((contract or {}).get("actionContract") or {}).get("actionRuleList") or []
        for rule in rules:
            button = rule.get("button") if isinstance(rule, dict) else None
            if not isinstance(button, dict):
                continue
            if str(rule.get("actionId") or rule.get("actionKey") or "").startswith("current_form_"):
                continue
            name = str(button.get("name") or "").strip()
            if name.startswith("current_form_"):
                continue
            button_type = str(button.get("type") or "object").strip()
            if name:
                contract_methods.add((name, button_type))
        if view_type == "form":
            missing = sorted(native_buttons - contract_methods)
            extra = sorted(contract_methods - native_buttons)
            if missing:
                blockers.append("CONTRACT_NATIVE_BUTTON_MISSING")
            if extra:
                blockers.append("CONTRACT_NATIVE_BUTTON_UNDECLARED")
            return {
                "capability": self.key,
                "status": "MATCHED" if not blockers else "MISMATCH",
                "missing_buttons": missing,
                "extra_buttons": extra,
                "blockers": blockers,
            }
        return {
            "capability": self.key,
            "status": "MATCHED" if not blockers else "MISMATCH",
            "blockers": blockers,
        }

    def _is_readonly_semantic(self) -> bool:
        self.ensure_one()
        key = str(self.key or "").strip().lower()
        tags = {tag.strip().lower() for tag in str(self.tags or "").split(",") if tag and tag.strip()}
        return key.endswith(".read") or key.endswith("_read") or "readonly" in tags or "read_only" in tags

    def _semantic_capability_state(self, access: dict) -> tuple[str, str]:
        self.ensure_one()
        allowed = bool((access or {}).get("allowed"))
        reason = str((access or {}).get("reason") or "").strip()
        reason_code = str((access or {}).get("reason_code") or "").strip()
        status = str(self.status or "").strip().lower()
        if not allowed:
            if not reason and reason_code:
                reason = self._reason_message(reason_code)
            return "deny", reason
        if self._is_readonly_semantic():
            return "readonly", _("当前能力为只读模式")
        if status == "alpha":
            return "coming_soon", _("能力尚在建设中，即将开放")
        if status == "beta":
            return "pending", _("能力处于试运行阶段")
        return "allow", ""

    def to_public_dict(self, user):
        self.ensure_one()
        group_xmlids = self.required_group_ids.get_external_id()
        payload = self._resolve_payload(self.default_payload or {})
        access = self._access_context(user)
        capability_state, capability_state_reason = self._semantic_capability_state(access)
        return {
            "key": self.key,
            "name": self.name,
            "group_key": self.group_id.key if self.group_id else "",
            "group_label": self.group_id.label if self.group_id else "",
            "group_icon": self.group_id.icon if self.group_id else "",
            "group_sequence": self.group_id.sequence if self.group_id else 0,
            "ui_label": self.ui_label or self.name,
            "ui_hint": self.ui_hint or "",
            "intent": self.intent or "",
            "required_flag": self.required_flag or "",
            "default_payload": payload,
            "required_groups": [
                group_xmlids.get(g.id)
                for g in self.required_group_ids
                if group_xmlids.get(g.id)
            ],
            "role_scope": self._csv_items(self.role_scope),
            "capability_scope": self._csv_items(self.capability_scope),
            "tags": [t.strip() for t in (self.tags or "").split(",") if t.strip()],
            "status": self.status,
            "version": self.version,
            "smoke_test": bool(self.smoke_test),
            "state": access.get("state"),
            "capability_state": capability_state,
            "capability_state_reason": capability_state_reason,
            "reason_code": access.get("reason_code"),
            "reason": access.get("reason"),
            "source_authority": self.source_authority_contract(),
        }

    @api.model
    def lint_capabilities(self, ignore_keys=None, include_tests=False):
        issues = []
        domain = [("active", "=", True)]
        if not include_tests:
            domain.append(("is_test", "=", False))
        caps = self.search(domain, order="sequence, id")
        allowed_intents = self.env["sc.scene"].browse()._get_allowed_intents()
        ignore_set = {k for k in (ignore_keys or []) if k}
        seen_keys = {}
        for cap in caps:
            if not cap.is_test and isinstance(cap.key, str) and cap.key.startswith("scene.validation."):
                # Auto-heal legacy test-only capabilities created by smoke imports.
                try:
                    cap.sudo().write({"is_test": True})
                except Exception:
                    _logger.debug("Unable to auto-heal validation capability test flag.", exc_info=True)
            if cap.is_test and not include_tests:
                continue
            if cap.key in ignore_set:
                continue
            if cap.key in seen_keys:
                issues.append({
                    "code": "DUPLICATE_KEY",
                    "message": _("Duplicate capability key."),
                    "detail": {"capability_key": cap.key, "capability_id": cap.id},
                })
            seen_keys[cap.key] = cap.id
            if not CAPABILITY_KEY_RE.match(str(cap.key or "").strip()):
                issues.append({
                    "code": "KEY_FORMAT_INVALID",
                    "message": _("Capability key does not match naming convention."),
                    "detail": {"capability_key": cap.key},
                })
            if not cap.group_id:
                issues.append({
                    "code": "GROUP_KEY_REQUIRED",
                    "message": _("Capability group is required."),
                    "detail": {"capability_key": cap.key},
                })

            if not cap.intent:
                issues.append({
                    "code": "INTENT_MISSING",
                    "message": _("Capability intent is missing."),
                    "detail": {"capability_key": cap.key},
                })
            elif cap.intent not in allowed_intents:
                issues.append({
                    "code": "INTENT_NOT_ALLOWED",
                    "message": _("Capability intent is not allowed."),
                    "detail": {"capability_key": cap.key, "intent": cap.intent},
                })

            if cap.required_group_ids:
                group_xmlids = cap.required_group_ids.get_external_id()
                missing = [
                    g.id for g in cap.required_group_ids if not group_xmlids.get(g.id)
                ]
                if missing:
                    issues.append({
                        "code": "GROUP_XMLID_MISSING",
                        "message": _("Required groups missing xmlid."),
                        "detail": {"capability_key": cap.key, "group_ids": missing},
                    })

            role_scope_items = self._csv_items(cap.role_scope)
            if role_scope_items:
                known_roles = set()
                groups = self.env["res.groups"].sudo().search([
                    ("category_id", "=", self.env.ref("smart_construction_core.module_category_smart_construction").id),
                ])
                for xmlid in groups.get_external_id().values():
                    prefix = "smart_construction_core.group_sc_role_"
                    if isinstance(xmlid, str) and xmlid.startswith(prefix):
                        known_roles.add(xmlid[len(prefix):])
                unknown_roles = [r for r in role_scope_items if r not in known_roles]
                if unknown_roles:
                    issues.append({
                        "code": "ROLE_SCOPE_UNKNOWN",
                        "message": _("Role scope contains unknown role codes."),
                        "detail": {"capability_key": cap.key, "role_scope": unknown_roles},
                    })

            for dep_key in self._csv_items(cap.capability_scope):
                dep = self.search([("key", "=", dep_key)], limit=1)
                if not dep:
                    issues.append({
                        "code": "CAPABILITY_SCOPE_NOT_FOUND",
                        "message": _("Capability scope key not found."),
                        "detail": {"capability_key": cap.key, "dependency": dep_key},
                    })

            payload = cap.default_payload or {}
            menu_xmlid = payload.get("menu_xmlid")
            if menu_xmlid and not self.env.ref(menu_xmlid, raise_if_not_found=False):
                issues.append({
                    "code": "MENU_XMLID_NOT_FOUND",
                    "message": _("Menu xmlid not found."),
                    "detail": {"capability_key": cap.key, "menu_xmlid": menu_xmlid},
                })
            action_xmlid = payload.get("action_xmlid")
            if action_xmlid and not self.env.ref(action_xmlid, raise_if_not_found=False):
                issues.append({
                    "code": "ACTION_XMLID_NOT_FOUND",
                    "message": _("Action xmlid not found."),
                    "detail": {"capability_key": cap.key, "action_xmlid": action_xmlid},
                })
            menu_id = payload.get("menu_id")
            if menu_id:
                try:
                    if not self.env["ir.ui.menu"].browse(int(menu_id)).exists():
                        raise ValueError
                except Exception:
                    issues.append({
                        "code": "MENU_ID_NOT_FOUND",
                        "message": _("Menu id not found."),
                        "detail": {"capability_key": cap.key, "menu_id": menu_id},
                    })
            action_id = payload.get("action_id")
            if action_id:
                try:
                    if not self.env["ir.actions.actions"].browse(int(action_id)).exists():
                        raise ValueError
                except Exception:
                    issues.append({
                        "code": "ACTION_ID_NOT_FOUND",
                        "message": _("Action id not found."),
                        "detail": {"capability_key": cap.key, "action_id": action_id},
                    })

        return issues


class ScScene(models.Model):
    _name = "sc.scene"
    _description = "SC Scene"
    _order = "sequence, id"
    SOURCE_KIND = "scene_delivery_orchestration"
    SOURCE_AUTHORITIES = ("sc.capability", "ir.ui.menu", "ir.actions", "res.groups")

    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    code = fields.Char(required=True, index=True)
    layout = fields.Selection([("grid", "Grid"), ("flow", "Flow")], default="grid")
    is_default = fields.Boolean(default=False)
    is_test = fields.Boolean(default=False, help="Mark as test-only scene (hidden by default).")
    version = fields.Char(default="v0.1")
    state = fields.Selection(
        [("draft", "Draft"), ("published", "Published"), ("archived", "Archived")],
        default="draft",
        required=True,
    )
    published_at = fields.Datetime()
    published_by = fields.Many2one("res.users")
    active_version_id = fields.Many2one("sc.scene.version", ondelete="set null")
    description = fields.Char()
    tile_ids = fields.One2many("sc.scene.tile", "scene_id", string="Tiles")

    _sql_constraints = [
        ("sc_scene_code_uniq", "unique(code)", "Scene code must be unique."),
    ]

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

    @api.model
    def source_authority_contract(self):
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "delivery_only": True,
            "no_business_fact_authority": True,
        }

    def _user_allowed(self, user):
        self.ensure_one()
        if not user:
            return False
        target = self.to_effective_definition_dict().get("target")
        if not isinstance(target, dict):
            return False
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        access = MenuFactService(user.with_user(user).env).entry_access(
            menu_id=int(target.get("menu_id") or 0),
            menu_xmlid=str(target.get("menu_xmlid") or ""),
            action_id=int(target.get("action_id") or 0),
            action_xmlid=str(target.get("action_xmlid") or ""),
            access_mode="read",
        )
        return bool(access.get("allowed"))

    def to_effective_definition_dict(self):
        """Read the effective declaration without evaluating capability access."""
        self.ensure_one()
        version_payload = self.active_version_id.payload_json if self.active_version_id else None
        if self.state == "published" and isinstance(version_payload, dict):
            return deepcopy(version_payload)
        return self._build_version_payload()

    def to_public_dict(self, user):
        payload = self.to_effective_definition_dict()
        payload["tiles"] = self._filter_payload_tiles(payload.get("tiles") or [], user)
        return payload

    def _build_version_payload(self):
        """Freeze the product definition, never one publisher's access view."""
        self.ensure_one()
        tiles = []
        for tile in self.tile_ids.filtered(lambda t: t.active and t.visible):
            tiles.append(tile.to_definition_dict())
        return {
            "code": self.code,
            "name": self.name,
            "layout": self.layout,
            "is_default": bool(self.is_default),
            "is_test": bool(self.is_test),
            "version": self.version,
            "tiles": tiles,
            "source_authority": self.source_authority_contract(),
        }

    def _filter_payload_tiles(self, payload_tiles, user, *, published_authority=None):
        Cap = self.env["sc.capability"].sudo()
        keys = [str(tile.get("key") or "") for tile in payload_tiles if isinstance(tile, dict)]
        caps = Cap.search([("key", "in", [k for k in keys if k]), ("active", "=", True)])
        cap_map = {cap.key: cap for cap in caps}
        filtered = []
        for tile in payload_tiles:
            if not isinstance(tile, dict):
                continue
            key = str(tile.get("key") or "")
            cap = cap_map.get(key)
            if not cap:
                continue
            access = cap._access_context(
                user,
                payload=tile.get("payload") or {},
                published_authority=published_authority,
            )
            if not access.get("visible"):
                continue
            item = dict(tile)
            item["status"] = cap.status
            item["role_scope"] = cap._csv_items(cap.role_scope)
            item["capability_scope"] = cap._csv_items(cap.capability_scope)
            item["allowed"] = bool(access.get("allowed"))
            item["user_visible"] = bool(access.get("visible"))
            item["state"] = access.get("state")
            item["reason_code"] = access.get("reason_code")
            item["reason"] = access.get("reason")
            filtered.append(item)
        return filtered

    def _get_allowed_intents(self):
        param = self.env["ir.config_parameter"].sudo().get_param("sc.scene.allowed_intents", "")
        if param:
            return {v.strip() for v in param.split(",") if v.strip()}
        return {
            "ui.contract",
            "api.data",
            "execute_button",
            "system.init",
            "system.ping",
            "login",
        }

    def _validate_scene(self):
        self.ensure_one()
        issues = []
        allowed_intents = self._get_allowed_intents()
        for tile in self.tile_ids.filtered(lambda t: t.active and t.visible):
            cap = tile.capability_id
            if not cap:
                issues.append({
                    "code": "CAPABILITY_MISSING",
                    "message": _("Tile has no capability."),
                    "detail": {"tile_id": tile.id},
                })
                continue
            if not cap.active:
                issues.append({
                    "code": "CAPABILITY_INACTIVE",
                    "message": _("Capability is inactive."),
                    "detail": {"tile_id": tile.id, "capability_key": cap.key},
                })
            payload = tile._merge_payload(cap.default_payload or {}, tile.payload_override or {})
            maturity = cap._atomic_capability_maturity(
                user=self.env.user,
                payload=payload,
            )
            if cap.maturity_family and not maturity.get("mature"):
                issues.append({
                    "code": "ATOMIC_CAPABILITY_IMMATURE",
                    "message": _("Capability database facts are incomplete."),
                    "detail": {
                        "tile_id": tile.id,
                        "capability_key": cap.key,
                        "blockers": maturity.get("blockers") or [],
                    },
                })
            if cap.intent and cap.intent not in allowed_intents:
                issues.append({
                    "code": "INTENT_NOT_ALLOWED",
                    "message": _("Capability intent is not allowed."),
                    "detail": {"tile_id": tile.id, "capability_key": cap.key, "intent": cap.intent},
                })

            if cap.required_group_ids:
                group_xmlids = cap.required_group_ids.get_external_id()
                missing = [
                    g.id for g in cap.required_group_ids if not group_xmlids.get(g.id)
                ]
                if missing:
                    issues.append({
                        "code": "GROUP_XMLID_MISSING",
                        "message": _("Required groups missing xmlid."),
                        "detail": {"tile_id": tile.id, "capability_key": cap.key, "group_ids": missing},
                    })

            menu_xmlid = payload.get("menu_xmlid")
            if menu_xmlid:
                if not self.env.ref(menu_xmlid, raise_if_not_found=False):
                    issues.append({
                        "code": "MENU_XMLID_NOT_FOUND",
                        "message": _("Menu xmlid not found."),
                        "detail": {"tile_id": tile.id, "menu_xmlid": menu_xmlid},
                    })
            action_xmlid = payload.get("action_xmlid")
            if action_xmlid:
                if not self.env.ref(action_xmlid, raise_if_not_found=False):
                    issues.append({
                        "code": "ACTION_XMLID_NOT_FOUND",
                        "message": _("Action xmlid not found."),
                        "detail": {"tile_id": tile.id, "action_xmlid": action_xmlid},
                    })
            menu_id = payload.get("menu_id")
            if menu_id:
                if not self.env["ir.ui.menu"].browse(int(menu_id)).exists():
                    issues.append({
                        "code": "MENU_ID_NOT_FOUND",
                        "message": _("Menu id not found."),
                        "detail": {"tile_id": tile.id, "menu_id": menu_id},
                    })
            action_id = payload.get("action_id")
            if action_id:
                if not self.env["ir.actions.actions"].browse(int(action_id)).exists():
                    issues.append({
                        "code": "ACTION_ID_NOT_FOUND",
                        "message": _("Action id not found."),
                        "detail": {"tile_id": tile.id, "action_id": action_id},
                    })

        status = "pass" if not issues else "fail"
        validation = self.env["sc.scene.validation"].sudo().create({
            "scene_id": self.id,
            "status": status,
            "issues_json": issues,
            "checked_at": fields.Datetime.now(),
            "checked_by": self.env.user.id,
        })
        return status, issues, validation

    def _log_audit(self, event, version=None, payload_diff=None):
        self.env["sc.scene.audit.log"].sudo().create({
            "event": event,
            "actor_user_id": self.env.user.id,
            "scene_id": self.id,
            "version_id": version.id if version else None,
            "payload_diff": payload_diff or {},
            "created_at": fields.Datetime.now(),
        })

    def action_publish(self):
        for scene in self:
            company = scene.env.user.company_id
            max_scenes = platform_limit_for_company(scene.env, company, "max_scenes")
            if max_scenes:
                current = platform_usage_value(scene.env, company, "scenes_published")
                if current is None:
                    current = scene.env["sc.scene"].search_count([
                        ("active", "=", True),
                        ("state", "=", "published"),
                        ("is_test", "=", False),
                    ])
                if current >= max_scenes:
                    raise UserError(
                        _("LIMIT_EXCEEDED: max_scenes=%s current=%s") % (max_scenes, current)
                    )
            status, issues, validation = scene._validate_scene()
            if status != "pass":
                raise UserError(
                    _("Scene validation failed. Please fix issues before publish. (validation_id=%s)")
                    % validation.id
                )
            payload = scene._build_version_payload()
            version_seq = scene.env["sc.scene.version"].search_count([("scene_id", "=", scene.id)]) + 1
            ver = scene.env["sc.scene.version"].create({
                "scene_id": scene.id,
                "version": f"v{version_seq}",
                "payload_json": payload,
                "note": self.env.context.get("publish_note") or "",
                "source": self.env.context.get("publish_source") or "manual",
            })
            scene.write({
                "active_version_id": ver.id,
                "state": "published",
                "published_at": fields.Datetime.now(),
                "published_by": scene.env.user.id,
            })
            scene._log_audit("publish", version=ver)
            platform_bump_usage(scene.env, scene.env.user.company_id, "scenes_published", 1)

    def action_archive(self):
        self.write({"state": "archived"})
        for scene in self:
            scene._log_audit("archive")

    def action_set_active_version(self, version_id):
        version = self.env["sc.scene.version"].browse(version_id)
        if version and version.scene_id and version.scene_id.id in self.ids:
            version.scene_id.write({
                "active_version_id": version.id,
                "state": "published",
                "published_at": fields.Datetime.now(),
                "published_by": self.env.user.id,
            })
            version.scene_id._log_audit("rollback", version=version)


class ScSceneTile(models.Model):
    _name = "sc.scene.tile"
    _description = "SC Scene Tile"
    _order = "sequence, id"

    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    scene_id = fields.Many2one("sc.scene", required=True, ondelete="cascade")
    capability_id = fields.Many2one("sc.capability", required=True, ondelete="restrict")
    title = fields.Char()
    subtitle = fields.Char()
    icon = fields.Char()
    badge = fields.Char()
    visible = fields.Boolean(default=True)
    span = fields.Integer(default=1)
    min_width = fields.Integer(default=200)
    payload_override = fields.Json()
    version = fields.Char(default="v0.1")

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

    def _merge_payload(self, base_payload, override_payload):
        payload = dict(base_payload or {})
        if isinstance(override_payload, dict):
            payload.update(override_payload)
        return payload

    def _resolved_public_payload(self):
        self.ensure_one()
        cap = self.capability_id
        payload = self._merge_payload(cap.default_payload or {}, self.payload_override or {})
        if payload.get("action_xmlid") and not payload.get("action_id"):
            action_ref = self.env.ref(payload.get("action_xmlid"), raise_if_not_found=False)
            if action_ref:
                payload["action_id"] = action_ref.id
        if payload.get("menu_xmlid") and not payload.get("menu_id"):
            menu_ref = self.env.ref(payload.get("menu_xmlid"), raise_if_not_found=False)
            if menu_ref:
                payload["menu_id"] = menu_ref.id
        return payload

    def to_definition_dict(self):
        """Return the product-owned tile definition without user access verdicts."""
        self.ensure_one()
        cap = self.capability_id
        return {
            "key": cap.key,
            "title": self.title or cap.ui_label or cap.name,
            "subtitle": self.subtitle or cap.ui_hint or "",
            "icon": self.icon or "",
            "badge": self.badge or "",
            "sequence": self.sequence,
            "visible": bool(self.visible),
            "span": self.span,
            "min_width": self.min_width,
            "intent": cap.intent or "",
            "payload": self._resolved_public_payload(),
            "status": cap.status,
            "version": cap.version,
            "role_scope": cap._csv_items(cap.role_scope),
            "capability_scope": cap._csv_items(cap.capability_scope),
        }

    def to_public_dict(self, user):
        self.ensure_one()
        cap = self.capability_id
        row = self.to_definition_dict()
        access = cap._access_context(user, payload=row["payload"])
        row.update({
            "allowed": bool(access.get("allowed")),
            "user_visible": bool(access.get("visible")),
            "state": access.get("state"),
            "reason_code": access.get("reason_code"),
            "reason": access.get("reason"),
        })
        return row


class ScSceneVersion(models.Model):
    _name = "sc.scene.version"
    _description = "SC Scene Version"
    _order = "create_date desc, id desc"

    scene_id = fields.Many2one("sc.scene", required=True, ondelete="cascade")
    version = fields.Char(required=True)
    payload_json = fields.Json(required=True)
    note = fields.Char()
    source = fields.Selection(
        [("manual", "Manual"), ("import", "Import"), ("system", "System")],
        default="manual",
    )
    product_release_state = fields.Selection(
        [
            ("STANDARD_RELEASE", "STANDARD_RELEASE"),
            ("OPTIONAL_CAPABILITY", "OPTIONAL_CAPABILITY"),
            ("PREVIEW", "PREVIEW"),
            ("NOT_READY", "NOT_READY"),
        ],
        default="PREVIEW",
        required=True,
    )
    product_edition = fields.Char(default="construction.standard")
    release_approved_by = fields.Many2one("res.users")
    release_approved_at = fields.Datetime()
    release_approval_ref = fields.Char()
    create_date = fields.Datetime(readonly=True)
    create_uid = fields.Many2one("res.users", readonly=True)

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


class ScUserPreference(models.Model):
    _name = "sc.user.preference"
    _description = "SC User Preference"
    _order = "id desc"

    user_id = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    default_scene_id = fields.Many2one("sc.scene", ondelete="set null")
    pinned_tile_keys = fields.Json()
    recent_tiles = fields.Json()

    _sql_constraints = [
        ("sc_user_pref_user_uniq", "unique(user_id)", "Preference already exists for user."),
    ]

    @classmethod
    def get_or_create(cls, env, user):
        pref = env["sc.user.preference"].sudo().search([("user_id", "=", user.id)], limit=1)
        if pref:
            return pref
        return env["sc.user.preference"].sudo().create({"user_id": user.id})


class ScSceneValidation(models.Model):
    _name = "sc.scene.validation"
    _description = "SC Scene Validation"
    _order = "checked_at desc, id desc"

    scene_id = fields.Many2one("sc.scene", required=True, ondelete="cascade")
    status = fields.Selection([("pass", "Pass"), ("fail", "Fail")], required=True)
    issues_json = fields.Json()
    checked_at = fields.Datetime()
    checked_by = fields.Many2one("res.users")


class ScSceneAuditLog(models.Model):
    _name = "sc.scene.audit.log"
    _description = "SC Scene Audit Log"
    _order = "created_at desc, id desc"

    event = fields.Selection(
        [
            ("publish", "Publish"),
            ("rollback", "Rollback"),
            ("archive", "Archive"),
            ("import", "Import"),
            ("export", "Export"),
            ("update_pref", "Update Preference"),
        ],
        required=True,
    )
    actor_user_id = fields.Many2one("res.users")
    scene_id = fields.Many2one("sc.scene", ondelete="set null")
    version_id = fields.Many2one("sc.scene.version", ondelete="set null")
    payload_diff = fields.Json()
    created_at = fields.Datetime()


class ScCapabilityAuditLog(models.Model):
    _name = "sc.capability.audit.log"
    _description = "SC Capability Audit Log"
    _order = "created_at desc, id desc"

    event = fields.Selection(
        [
            ("create", "Create"),
            ("update", "Update"),
            ("import", "Import"),
        ],
        required=True,
    )
    actor_user_id = fields.Many2one("res.users")
    capability_id = fields.Many2one("sc.capability", ondelete="set null")
    source_pack_id = fields.Char()
    payload_diff = fields.Json()
    created_at = fields.Datetime()
