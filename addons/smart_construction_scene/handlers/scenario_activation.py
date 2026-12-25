# -*- coding: utf-8 -*-
from __future__ import annotations

import logging

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_construction_scene.services.workspace_scenario_projection import (
    resolve_request_company,
    bind_company_context,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    BUSINESS_PREFIX,
    BUSINESS_SCOPE,
    CENTER_SCOPE,
    MENU_SCOPE,
    business_catalog,
    business_key,
    center_key as center_decision_key,
    company_delivery_selection,
    enabled_scenario_locations,
    menu_key,
)
from odoo.addons.smart_construction_scene.services.tenant_scene_activation import (
    ENABLEMENT_STORAGE_SOURCE,
    enablement_param_key,
)

_logger = logging.getLogger(__name__)

CATALOG_VERSION = "scenario_activation_catalog.v7"
CENTER_ACTIVATION_VERSION = "scenario_center_activation.v3"
PRODUCT_CONFIGURATION_CENTER_KEY = "construction.center.product_configuration"
BUSINESS_CENTER_KEYS = (
    "workspace.home.workbench",
    "construction.center.project",
    "construction.center.contract",
    "construction.center.cost",
    "construction.center.supply_chain",
    "construction.center.finance",
    "construction.center.tax",
    "construction.center.accounting",
    "construction.center.reporting",
    "construction.center.administration",
)
RECOMMENDED_CENTER_KEYS = (
    "workspace.home.workbench",
    "construction.center.project",
    "construction.center.contract",
    "construction.center.cost",
    "construction.center.finance",
    "construction.center.reporting",
)


def _resolve_request_company(env, params):
    """Return the validated company id for a client request.

    A client-supplied company hint is never trusted: an explicitly requested
    company outside the principal's allowed set is rejected instead of silently
    falling back. An omitted hint resolves to the principal's default company
    through ``resolve_allowed_company_id``.
    """
    requested = params.get("company_id") if isinstance(params, dict) else None
    platform_scope = getattr(env.user, "_sc_authorized_company_ids", None)
    authorized = platform_scope() if callable(platform_scope) else env.user.company_ids.ids
    return resolve_request_company(requested, authorized, env.company.id or 0)


def _product_surface_index(env=None):
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import runtime_menu_scope
    return runtime_menu_scope(env)[0]


def _actor_fact(env) -> dict:
    user = getattr(env, "user", None)
    can_manage = bool(
        getattr(user, "has_group", lambda _group: False)(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
    )
    try:
        from odoo.addons.smart_core.security.platform_admin import (
            user_is_platform_control_admin,
        )

        platform_admin = bool(user_is_platform_control_admin(user))
    except Exception:
        platform_admin = False
    return {
        "user_id": int(getattr(user, "id", 0) or 0),
        "login": str(getattr(user, "login", "") or "").strip(),
        "name": str(getattr(user, "name", "") or "").strip(),
        "can_manage_enterprise_configuration": can_manage,
        "platform_admin": platform_admin,
        "read_only_notice": (
            ""
            if can_manage
            else "当前账号仅可查看本企业业务场景配置。"
        ),
        "source": "res.users + smart_construction_core.group_sc_cap_business_config_admin",
    }


def _target_scope(env, company_id: int) -> dict:
    company = getattr(env, "company", None)
    company_name = (
        str(getattr(company, "name", "") or "").strip()
        if int(getattr(company, "id", 0) or 0) == int(company_id)
        else ""
    )
    return {
        "kind": "enterprise_scenario_enablement",
        "company_id": int(company_id),
        "company_name": company_name,
        "target_role_scope": {
            "mode": "not_role_scoped",
            "target_role_key": "",
            "reason_code": "SCENARIO_ENABLEMENT_COMPANY_SCOPED",
            "meaning": "本页只决定当前企业启用哪些业务；用户能否办理由企业角色授权决定，可操作哪些数据由数据权限决定。",
        },
        "is_global_product_release": False,
        "source": "res.company + ir.config_parameter",
    }


def _business_center_catalog(surface, business_scenarios, choices):
    centers = {}
    for center in surface.get("centers") or []:
        if not isinstance(center, dict):
            continue
        key = str(center.get("key") or "").strip()
        if key:
            center_name = str(center.get("name") or "").strip()
            centers[key] = {
                "key": key,
                "name": (
                    center_name
                    if center_name and center_name != key
                    else "未命名业务中心"
                ),
                "sequence": int(center.get("sequence") or 999),
            }
    placements_by_center = {}
    for scene in business_scenarios:
        if not isinstance(scene, dict):
            continue
        for placement in scene.get("placements") or []:
            if not isinstance(placement, dict):
                continue
            key = str(placement.get("center_key") or "").strip()
            if not key:
                continue
            center_name = str(placement.get("center_label") or "").strip()
            centers.setdefault(key, {
                "key": key,
                "name": (
                    center_name
                    if center_name and center_name != key
                    else "未命名业务中心"
                ),
                "sequence": int(placement.get("center_sequence") or 999),
            })
            placements_by_center.setdefault(key, []).append((scene, placement))
    ordered_keys = sorted(
        (key for key in centers if placements_by_center.get(key)),
        key=lambda key: (
            centers[key]["sequence"],
            0 if key in BUSINESS_CENTER_KEYS else 1,
            BUSINESS_CENTER_KEYS.index(key) if key in BUSINESS_CENTER_KEYS else 0,
            key,
        ),
    )
    rows = []
    for center_key in ordered_keys:
        center = centers[center_key]
        entries = sorted(
            placements_by_center.get(center_key, []),
            key=lambda item: (
                int(item[0].get("scenario_sequence") or 10),
                str(item[0].get("scene_key") or ""),
            ),
        )
        scene_keys = list(dict.fromkeys(
            str(scene.get("scene_key") or "").strip()
            for scene, _placement in entries
            if str(scene.get("scene_key") or "").strip()
        ))
        enabled_scene_count = sum(
            bool(placement.get("effective_enabled"))
            for _scene, placement in entries
        )
        released = any(
            bool(scene.get("product_released"))
            and bool(scene.get("enable_allowed"))
            and int(placement.get("released_menu_count") or 0) > 0
            for scene, placement in entries
        )
        selected = released and choices.get(center_decision_key(center_key), True)
        if not released:
            state = "blocked"
            state_label = "产品未就绪"
        elif not selected:
            state = "not_enabled"
            state_label = "本企业已停用"
        elif not entries:
            state = "selected"
            state_label = "本企业已启用，暂无场景"
        elif enabled_scene_count == len(entries):
            state = "enabled"
            state_label = "本企业已启用"
        elif enabled_scene_count:
            state = "partial"
            state_label = "部分场景已启用"
        else:
            state = "selected"
            state_label = "本企业已启用，当前无启用场景"
        rows.append({
            "key": center_key,
            "name": center["name"],
            "sequence": center["sequence"],
            "scene_keys": scene_keys,
            "scene_count": len(scene_keys),
            "enabled_scene_count": enabled_scene_count,
            "configured_enabled": selected,
            "status": state,
            "status_label": state_label,
            "recommended": center_key in RECOMMENDED_CENTER_KEYS,
            "enable_allowed": released,
        })
    return rows


def _catalog(env, company_id=0, *, include_menus=True):
    from odoo.addons.smart_construction_core.services.product_menu_source import (
        load_published_menu_release_projection,
    )
    release_projection = load_published_menu_release_projection(env)
    release_state_by_menu = release_projection.get("menu_release_states") or {}
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
        load_runtime_surface,
        runtime_menu_scope,
    )

    surface = load_runtime_surface(env)
    index = runtime_menu_scope(env, surface)[0]
    selection = company_delivery_selection(env, company_id, surface, index)
    _, choices, _ = selection
    selection_confirmed = any(
        key.startswith(BUSINESS_PREFIX)
        or key.startswith(CENTER_SCOPE + ":")
        for key in choices
    )
    can_manage = bool(env.user.has_group("smart_construction_core.group_sc_cap_business_config_admin"))
    menu_labels = {}
    for menu, location in (index.items() if include_menus else ()):
        if location.get("location") != "scenario":
            continue
        native_menu = env.ref(menu, raise_if_not_found=False)
        menu_labels[menu] = getattr(native_menu, "name", "") or menu
    business_scenarios = business_catalog(
        surface, release_state_by_menu, {}, can_manage=can_manage,
        company_selection=selection, menu_labels=menu_labels,
    )
    standard_snapshot = next(
        (
            row
            for row in release_projection.get("snapshots") or []
            if isinstance(row, dict)
            and row.get("product_key") == "construction.standard"
        ),
        {},
    )
    business_evidence = {
        "product_key": "construction.standard",
        "qualified": bool(standard_snapshot.get("applied")),
        "snapshot_id": int(standard_snapshot.get("snapshot_id") or 0),
        "version": str(standard_snapshot.get("version") or "").strip(),
        "fingerprint": str(standard_snapshot.get("fingerprint") or "").strip(),
        "source": "sc.edition.release.snapshot",
    }
    for row in business_scenarios:
        qualification_status = (
            "qualified" if row.get("product_released") else "not_qualified"
        )
        row["product_qualification"] = {
            "status": qualification_status,
            "label": "成立" if qualification_status == "qualified" else "不成立",
            "reason_code": (
                "PRODUCT_QUALIFIED"
                if row.get("product_released")
                else "PRODUCT_NOT_RELEASED"
            ),
            "evidence": business_evidence,
        }
        row["enablement_blockers"] = (
            [] if row.get("product_released") else ["PRODUCT_NOT_RELEASED"]
        )
        row["enable_allowed"] = bool(row.get("product_released"))
    published_menu_keys = set(release_state_by_menu)
    scenario_menu_keys = {
        menu_key
        for menu_key, location in index.items()
        if any(
            candidate.get("location") == "scenario"
            for candidate in (
                location.get("scenario_locations")
                if isinstance(location.get("scenario_locations"), list)
                else [location]
            )
            if isinstance(candidate, dict)
        )
    }
    scenario_bound_page_keys = published_menu_keys & scenario_menu_keys
    standard_snapshot = next(
        (
            row
            for row in release_projection.get("snapshots") or []
            if isinstance(row, dict)
            and row.get("product_key") == "construction.standard"
        ),
        {},
    )
    blockers = []
    if not standard_snapshot.get("applied"):
        blockers.append(
            str(standard_snapshot.get("reason") or "PRODUCT_RELEASE_UNVERIFIED")
        )
    if not business_scenarios:
        blockers.append("SCENARIO_COMPOSITION_EMPTY")
    business_centers = _business_center_catalog(surface, business_scenarios, choices)
    business_center_count = len(business_centers)
    center_count = business_center_count
    unassigned_page_count = len(published_menu_keys - scenario_menu_keys)
    effective_scene_count = len([
        row for row in business_scenarios
        if row.get("effective_enabled")
    ])
    if not published_menu_keys:
        catalog_summary = "当前没有已发布的正式产品页面"
    else:
        catalog_summary = (
            f"已发布产品页面 {len(published_menu_keys)} 项 · 可选业务中心 {business_center_count} 个"
            f" · 企业已启用业务场景 {effective_scene_count}/{len(business_scenarios)} 个"
        )
        if unassigned_page_count:
            catalog_summary += f" · {unassigned_page_count} 个页面尚未纳入办理场景"
        else:
            catalog_summary += " · 页面均已纳入办理场景"
    blocker_text = " · ".join(blockers) if blockers else "当前没有可启停业务场景"
    return {
        "contract_version": CATALOG_VERSION,
        "published_page_count": len(published_menu_keys),
        "published_snapshot": {
            "snapshot_id": int(standard_snapshot.get("snapshot_id") or 0),
            "version": str(standard_snapshot.get("version") or ""),
            "fingerprint": str(standard_snapshot.get("fingerprint") or ""),
            "applied": bool(standard_snapshot.get("applied")),
        },
        "catalog_status": "ready" if not blockers else "blocked",
        "catalog_blockers": blockers,
        "catalog_presentation": {
            "title": "企业业务中心启用",
            "summary": catalog_summary,
            "empty_label": f"{catalog_summary}，{blocker_text}。",
        },
        "catalog_cardinality": {
            "published_page_count": len(published_menu_keys),
            "scenario_bound_page_count": len(scenario_bound_page_keys),
            "unscenarioized_published_page_count": unassigned_page_count,
            "center_count": center_count,
            "business_scenario_count": len(business_scenarios),
            "configured_business_scenario_count": len([
                row for row in business_scenarios
                if row.get("configured_enabled")
            ]),
            "effective_business_scenario_count": effective_scene_count,
            "placement_scenario_count": sum(
                int(center.get("scene_count") or 0)
                for center in business_centers
            ),
            "actionable_business_scenario_count": len(
                [row for row in business_scenarios if row.get("actions")]
            ),
        },
        "business_scenarios": business_scenarios,
        "business_centers": business_centers,
        "center_activation": {
            "contract_version": CENTER_ACTIVATION_VERSION,
            "title": "业务中心、场景和菜单",
            "description": (
                "请确认企业准备使用的业务中心。"
                "停用业务中心后，其下场景和菜单暂不启用，但下级单独设置会保留；"
                "重新启用后按已保存的下级设置恢复。本页不改变角色授权和数据权限。"
            ),
            "selection_label": "已选择业务中心",
            "selection_count_label": "个业务中心",
            "apply_label": "保存业务中心设置",
            "intent": "scenario.activation.centers.set",
            "selection_confirmed": selection_confirmed,
            "recommended_center_keys": [
                center["key"]
                for center in business_centers
                if center["recommended"]
            ],
        },
        "company_id": company_id,
        "actor": _actor_fact(env),
        "target_scope": _target_scope(env, company_id) if company_id else {},
    }


class ScenarioActivationCatalogGetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = "scenario.activation.catalog.get"
    DESCRIPTION = "企业场景接入目录"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "scenario_activation_projection",
        "authorities": [
            "sc.scene",
            "sc.product.scenario",
            "ir.config_parameter",
            "sc.scene.company.enablement.legacy_read",
            "product_menu_source",
        ],
        "projection_only": True,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        params = params if params is not None else self.params or {}
        company_id, error = _resolve_request_company(self.env, params)
        if error:
            return {"ok": False, "error": error}
        env = bind_company_context(self.env, company_id)
        return {"ok": True, "data": _catalog(env, company_id=company_id), "meta": {}}


class ScenarioActivationSetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = "scenario.activation.set"
    REQUIRED_GROUPS = ["smart_construction_core.group_sc_cap_business_config_admin"]
    ACL_MODE = "explicit_check"
    DESCRIPTION = "企业场景启用/停用"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "scenario_activation_mutation",
        "authorities": [
            "ir.config_parameter",
            "sc.scene.company.enablement.legacy_read",
            "product_menu_source",
        ],
        "projection_only": False,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        params = params if params is not None else self.params
        if not isinstance(params, dict):
            return {"ok": False, "error": {"code": 400, "message": "invalid activation parameters"}}
        # Mutations require explicit JSON booleans. In particular, "false" is
        # truthy in Python and an omitted value must never mean "disable".
        enabled = params.get("enabled")
        if not isinstance(enabled, bool):
            return {"ok": False, "error": {"code": 400, "message": "enabled must be a boolean"}}
        scene_key = params.get("scene_key")
        if not isinstance(scene_key, str) or not scene_key.strip():
            return {"ok": False, "error": {"code": 400, "message": "scene_key must be a nonempty string"}}
        scene_key = scene_key.strip()
        company_id, error = _resolve_request_company(self.env, params)
        if error:
            return {"ok": False, "error": error}
        env = bind_company_context(self.env, company_id)
        scope = params.get("enablement_scope", "scene_entry.v1")
        if scope not in ("scene_entry.v1", BUSINESS_SCOPE, MENU_SCOPE):
            return {"ok": False, "error": {"code": 400, "message": "invalid enablement_scope"}}
        target_menu = {}
        catalog = None
        if scope in (BUSINESS_SCOPE, MENU_SCOPE):
            catalog = _catalog(env, company_id)
            candidates = catalog["business_scenarios"]
            candidate = next((row for row in candidates if row["scene_key"] == scene_key), None)
            if candidate is None:
                return {"ok": False, "error": {"code": 404, "message": "unknown business scenario"}}
            if enabled and not candidate["product_released"]:
                return {"ok": False, "error": {"code": 409, "message": "business scenario not released"}}
            stored_key = business_key(scene_key)
            if scope == MENU_SCOPE:
                target_xmlid = params.get("menu_xmlid")
                if not isinstance(target_xmlid, str) or not target_xmlid.strip():
                    return {"ok": False, "error": {"code": 400, "message": "menu_xmlid must be a nonempty string"}}
                target_xmlid = target_xmlid.strip()
                if not any(
                    menu["menu_xmlid"] == target_xmlid
                    for placement in candidate["placements"]
                    for menu in placement["menus"]
                ):
                    return {"ok": False, "error": {"code": 404, "message": "menu is not published in this scenario"}}
                stored_key = menu_key(scene_key, target_xmlid)
                target_menu = {"menu_xmlid": target_xmlid}
        else:
            # Reserved namespace is only writable through the explicit business contract.
            if scene_key.startswith("business."):
                return {"ok": False, "error": {"code": 400, "message": "explicit business scope required"}}
            stored_key = scene_key
        company = env["res.company"].browse(company_id).exists()
        if not company:
            return {"ok": False, "error": {"code": 404, "message": "company not found"}}
        if enabled and scope == "scene_entry.v1":
            from odoo.addons.smart_construction_scene.services.scenario_dependency_diagnosis import (
                diagnose_scenario_dependencies,
            )

            diagnosis = diagnose_scenario_dependencies(
                env, scene_key=scene_key, company_id=company.id
            )
            if not diagnosis.get("enable_allowed"):
                return {
                    "ok": False,
                    "error": {
                        "code": 409,
                        "message": "enablement blocked",
                        "details": diagnosis.get("blocking_dependencies") or [],
                    },
                }
        from odoo.addons.smart_construction_scene.services.tenant_scene_activation import (
            read_tenant_enablement,
            write_tenant_enablement,
        )

        write_tenant_enablement(env, company.id, stored_key, enabled)
        persisted_enabled = read_tenant_enablement(env, company.id, stored_key)
        if persisted_enabled is not enabled:
            return {
                "ok": False,
                "error": {
                    "code": 409,
                    "message": "enablement readback does not match the requested state",
                    "details": {
                        "company_id": int(company.id),
                        "scene_key": scene_key,
                        "requested": enabled,
                        "readback": persisted_enabled,
                    },
                },
            }
        catalog_readback = None
        if scope in (BUSINESS_SCOPE, MENU_SCOPE):
            reread = _catalog(env, company_id)
            reread_row = next(
                row for row in reread["business_scenarios"]
                if row["scene_key"] == scene_key
            )
            if scope == MENU_SCOPE:
                reread_menu = next(
                    menu
                    for placement in reread_row["placements"]
                    for menu in placement["menus"]
                    if menu["menu_xmlid"] == target_menu["menu_xmlid"]
                )
                configured_enabled = reread_menu["configured_enabled"]
                effective_enabled = reread_menu["effective_enabled"]
            else:
                configured_enabled = reread_row["configured_enabled"]
                effective_enabled = reread_row["effective_enabled"]
            catalog_readback = {
                "company_id": int(company.id),
                "scene_key": scene_key,
                **target_menu,
                "configured_enabled": configured_enabled,
                "effective_enabled": effective_enabled,
                "effective_business_scene_count": reread["catalog_cardinality"][
                    "effective_business_scenario_count"
                ],
            }
        return {
            "ok": True,
            "data": {
                **target_menu,
                "scene_key": scene_key,
                "stored_scene_key": stored_key,
                "enablement_scope": scope,
                "enabled": enabled,
                "actor": _actor_fact(env),
                "target_scope": _target_scope(env, company.id),
                "catalog_readback": catalog_readback,
                "readback": {
                    **target_menu,
                    "enabled": persisted_enabled,
                    "company_id": int(company.id),
                    "requested_scene_key": scene_key,
                    "stored_scene_key": stored_key,
                    "enablement_scope": scope,
                    "target_state": enabled,
                    "source": ENABLEMENT_STORAGE_SOURCE,
                    "storage_key": enablement_param_key(company.id, stored_key),
                    "write_committed": True,
                    "access_granted": False,
                },
            },
            "meta": {},
        }


class ScenarioCenterActivationSetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = "scenario.activation.centers.set"
    REQUIRED_GROUPS = ["smart_construction_core.group_sc_cap_business_config_admin"]
    ACL_MODE = "explicit_check"
    DESCRIPTION = "企业业务中心启用"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "enterprise_center_activation_mutation",
        "authorities": [
            "sc.product.scenario",
            "ir.config_parameter",
            "sc.edition.release.snapshot",
        ],
        "projection_only": False,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        params = params if params is not None else self.params
        if not isinstance(params, dict):
            return {"ok": False, "error": {"code": 400, "message": "invalid center activation parameters"}}
        update_mode = params.get("update_mode")
        if update_mode not in ("center", "bulk"):
            return {
                "ok": False,
                "error": {"code": 400, "message": "update_mode must be center or bulk"},
            }
        target_center_key = ""
        target_enabled = None
        requested_center_keys = []
        if update_mode == "center":
            target_center_key = params.get("center_key")
            target_enabled = params.get("enabled")
            if not isinstance(target_center_key, str) or not target_center_key.strip():
                return {
                    "ok": False,
                    "error": {"code": 400, "message": "center_key must be a nonempty string"},
                }
            target_center_key = target_center_key.strip()
            if not isinstance(target_enabled, bool):
                return {
                    "ok": False,
                    "error": {"code": 400, "message": "enabled must be a boolean"},
                }
        else:
            center_keys = params.get("center_keys")
            if (
                not isinstance(center_keys, list)
                or any(not isinstance(key, str) or not key.strip() for key in center_keys)
            ):
                return {
                    "ok": False,
                    "error": {"code": 400, "message": "center_keys must be a string list"},
                }
            requested_center_keys = list(dict.fromkeys(key.strip() for key in center_keys))
        company_id, error = _resolve_request_company(self.env, params)
        if error:
            return {"ok": False, "error": error}
        env = bind_company_context(self.env, company_id)
        catalog = _catalog(env, company_id=company_id)
        centers = {
            center["key"]: center
            for center in ((catalog.get("business_centers") or []))
            if isinstance(center, dict)
        }
        affected_center_keys = (
            [target_center_key]
            if update_mode == "center"
            else sorted(centers)
        )
        validation_center_keys = (
            [target_center_key]
            if update_mode == "center"
            else requested_center_keys
        )
        unknown = sorted(set(validation_center_keys) - set(centers))
        if unknown:
            return {"ok": False, "error": {"code": 400, "message": "unknown business center", "details": unknown}}
        blocked = []
        if update_mode == "center":
            target = centers[target_center_key]
            if target_enabled and (
                not target.get("enable_allowed")
                or not target.get("scene_keys")
            ):
                blocked = [target_center_key]
        else:
            blocked = [
                centers[key]["key"]
                for key in requested_center_keys
                if not centers[key].get("enable_allowed")
                or not centers[key].get("scene_keys")
            ]
        if blocked:
            return {"ok": False, "error": {"code": 409, "message": "business center not released", "details": blocked}}
        from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement

        try:
            with env.cr.savepoint():
                if update_mode == "center":
                    write_tenant_enablement(
                        env,
                        company_id,
                        center_decision_key(target_center_key),
                        target_enabled,
                    )
                else:
                    target_centers = set(requested_center_keys)
                    for key in centers:
                        write_tenant_enablement(
                            env,
                            company_id,
                            center_decision_key(key),
                            key in target_centers,
                        )
                delivered = _catalog(env, company_id)
                selected_center_keys = {
                    row["key"]
                    for row in delivered["business_centers"]
                    if row["configured_enabled"]
                }
                if (
                    update_mode == "center"
                    and (target_center_key in selected_center_keys) is not target_enabled
                ):
                    raise RuntimeError("business center enablement readback mismatch")
                if (
                    update_mode == "bulk"
                    and selected_center_keys != set(requested_center_keys)
                ):
                    raise RuntimeError("business center enablement readback mismatch")
                delivered_centers = {
                    row["key"]: row
                    for row in delivered["business_centers"]
                }
                center_updates = [
                    {
                        "center_key": key,
                        "configured_enabled": delivered_centers[key]["configured_enabled"],
                        "scene_count": delivered_centers[key]["scene_count"],
                        "enabled_scene_count": delivered_centers[key]["enabled_scene_count"],
                    }
                    for key in affected_center_keys
                ]
                scene_keys = sorted(
                    row["scene_key"] for row in delivered["business_scenarios"]
                    if row["effective_enabled"]
                )
        except Exception:
            _logger.exception("Business center selection could not be saved")
            return {
                "ok": False,
                "error": {
                    "code": 409,
                    "message": "business center enablement was rolled back",
                },
            }
        return {
            "ok": True,
            "data": {
                "contract_version": CENTER_ACTIVATION_VERSION,
                "company_id": company_id,
                "update_mode": update_mode,
                "center_keys": sorted(selected_center_keys),
                "affected_center_keys": affected_center_keys,
                "center_updates": center_updates,
                "scene_keys": scene_keys,
                "enabled_scene_count": len(scene_keys),
                "actor": _actor_fact(env),
                "target_scope": _target_scope(env, company_id),
                "readback": {
                    "company_id": company_id,
                    "update_mode": update_mode,
                    "center_keys": sorted(selected_center_keys),
                    "affected_center_keys": affected_center_keys,
                    "center_updates": center_updates,
                    "scene_keys": scene_keys,
                    "enabled_scene_count": len(scene_keys),
                    "source": ENABLEMENT_STORAGE_SOURCE,
                    "write_committed": True,
                    "access_granted": False,
                },
            },
            "meta": {},
        }


class WorkspaceScenarioProjectionGetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "workspace.scenario.projection.get"
    DESCRIPTION = "当前用户工作空间场景投影"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "workspace_scenario_projection",
        "authorities": [
            "ir.config_parameter",
            "sc.scene.company.enablement.legacy_read",
            "sc.edition.release.snapshot",
            "published_route_authority",
        ],
        "projection_only": True,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_route_authority
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
            load_runtime_surface,
            runtime_menu_scope,
        )
        params = params if params is not None else self.params or {}
        company_id, error = _resolve_request_company(self.env, params)
        if error:
            return {"ok": False, "error": error}
        env = bind_company_context(self.env, company_id)
        surface = load_runtime_surface(env)
        index = runtime_menu_scope(env, surface)[0] or {}
        release_states = {
            str(menu_key): str(location.get("release_state") or "released")
            for menu_key, location in index.items()
        }
        selection = company_delivery_selection(env, company_id, surface, index)
        enabled, _, index = selection
        rows = business_catalog(surface, release_states, {}, company_selection=selection)
        authority = published_route_authority(env)
        allowed_menu_xmlids = {
            str(row.get("menu_xmlid") or "").strip()
            for bucket in (
                "primary_actions",
                "role_home_actions",
                "contextual_actions",
                "admin_actions",
            )
            for row in (authority.get(bucket) or [])
            if isinstance(row, dict)
            and row.get("allowed") is not False
            and row.get("allowed_operation") != "none"
            and str(row.get("menu_xmlid") or "").strip()
        }
        scenario_menu_keys = {}
        for menu_xmlid in allowed_menu_xmlids:
            for placement in enabled_scenario_locations(index.get(menu_xmlid), enabled):
                scenario_menu_keys.setdefault(placement["scenario_key"], set()).add(menu_xmlid)
        projected_rows = []
        for row in rows:
            role_assigned = bool(
                scenario_menu_keys.get(row["scene_key"], set())
                & allowed_menu_xmlids
            )
            projected_rows.append({
                **row,
                "role_assigned": role_assigned,
                "workspace_candidate": bool(
                    row["product_released"]
                    and row["effective_enabled"]
                    and role_assigned
                ),
            })
        return {
            "ok": True,
            "data": {
                "contract_version": "workspace_scenario_projection.v3",
                "rows": projected_rows,
                "row_count": len(projected_rows),
                "workspace_candidate_count": len([
                    row for row in projected_rows if row["workspace_candidate"]
                ]),
            },
            "meta": {},
        }
