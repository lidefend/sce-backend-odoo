# -*- coding: utf-8 -*-
from __future__ import annotations

from copy import deepcopy
import time
from typing import Any, Dict, Tuple

from odoo.addons.smart_construction_scene import scene_registry
from odoo.addons.smart_core.delivery.scene_shell_compiler import (
    native_delegate_scene_key,
)


_SCENE_CONFIGS_CACHE: dict[str, list[dict[str, Any]]] = {}
_SCENE_MAP_CACHE: dict[str, dict[str, dict[str, Any]]] = {}
_TARGET_SCENE_LOOKUP_CACHE: dict[str, dict[tuple[str, str], str]] = {}

CAPABILITY_SCENE_MAP_FACT = "capability_scene_targets.scene_map"
CAPABILITY_TARGET_SCENE_LOOKUP_FACT = "capability_scene_targets.target_scene_lookup"


CAPABILITY_ENTRY_SCENE_MAP: dict[str, str] = {
    "project.board.open": "projects.ledger",
    "project.dashboard.enter": "project.management",
    "project.dashboard.open": "project.management",
    "project.plan_bootstrap.enter": "project.plan_bootstrap",
    "project.execution.enter": "project.execution",
    "project.execution.advance": "project.execution",
    "project.lifecycle.open": "portal.lifecycle",
    "project.task.list": "task.center",
    "project.task.board": "task.board",
    "project.document.open": "projects.ledger",
    "project.structure.manage": "cost.project_boq",
    "project.risk.list": "projects.ledger",
    "project.weekly_report.open": "projects.ledger",
    "project.lifecycle.transition": "portal.lifecycle",
    "finance.payment_request.form": "finance.payment_requests",
    "finance.approval.center": "finance.center",
    "finance.invoice.list": "finance.center",
    "finance.plan.funding": "finance.center",
    "finance.metrics.operating": "finance.operating_metrics",
    "finance.exception.monitor": "finance.operating_metrics",
    "cost.budget.manage": "cost.project_budget",
    "cost.boq.manage": "cost.project_boq",
    "cost.progress.report": "cost.project_progress",
    "contract.settlement.audit": "finance.settlement_orders",
    "analytics.dashboard.executive": "projects.dashboard",
    "analytics.lifecycle.monitor": "portal.lifecycle",
    "analytics.exception.list": "finance.operating_metrics",
    "analytics.project.focus": "projects.list",
    "governance.capability.matrix": "portal.capability_matrix",
    "governance.scene.openability": "portal.capability_matrix",
    "governance.runtime.audit": "portal.dashboard",
    "material.catalog.open": "material.catalog",
    "material.procurement.list": "material.procurement",
    "labor.plan.manage": "labor.management",
    "labor.request.list": "labor.request",
    "labor.attendance.list": "labor.attendance",
    "labor.settlement.list": "labor.settlement",
    "equipment.plan.manage": "equipment.management",
    "equipment.request.list": "equipment.request",
    "equipment.usage.list": "equipment.usage",
    "equipment.settlement.list": "equipment.settlement",
    "construction.plan.manage": "construction.plan",
    "construction.plan.report": "construction.plan_report",
    "construction.diary.open": "construction.diary",
    "quality.issue.list": "quality.center",
    "quality.rectification.list": "quality.rectification",
    "quality.recheck.list": "quality.recheck",
    "safety.issue.list": "safety.center",
    "safety.rectification.list": "safety.rectification",
    "safety.recheck.list": "safety.recheck",
    "workspace.today.focus": "portal.dashboard",
    "workspace.project.watch": "projects.list",
}

CAPABILITY_ENTRY_NATIVE_TARGETS: dict[str, dict[str, Any]] = {
    "project.board.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
    "project.dashboard.enter": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_management_scene",
        "action_xmlid": "smart_construction_core.action_project_dashboard",
    },
    "project.dashboard.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_management_scene",
        "action_xmlid": "smart_construction_core.action_project_dashboard",
    },
    "project.task.list": {
        "action_xmlid": "project.action_view_all_task",
    },
    "project.task.board": {
        "action_xmlid": "project.action_view_all_task",
        "view_type": "kanban",
    },
    "project.document.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
    "project.structure.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_boq_root",
    },
    "project.risk.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
    "project.weekly_report.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
    "finance.payment_request.form": {
        "menu_xmlid": "smart_construction_core.menu_sc_user_payment_apply",
    },
    "finance.approval.center": {
        "menu_xmlid": "smart_construction_core.menu_sc_tier_review_my_payment_request",
    },
    "finance.invoice.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_invoice_input",
    },
    "finance.plan.funding": {
        "menu_xmlid": "smart_construction_core.menu_sc_funding_plan_summary",
    },
    "finance.metrics.operating": {
        "menu_xmlid": "smart_construction_core.menu_sc_operating_metrics_project",
    },
    "finance.exception.monitor": {
        "menu_xmlid": "smart_construction_core.menu_sc_operating_metrics_project",
    },
    "cost.budget.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_p1_project_budget",
    },
    "cost.boq.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_boq_root",
    },
    "cost.progress.report": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_progress",
    },
    "contract.settlement.audit": {
        "menu_xmlid": "smart_construction_core.menu_sc_settlement_order",
    },
    "analytics.exception.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_operating_metrics_project",
    },
    "analytics.project.focus": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
    "material.catalog.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_material_catalog",
    },
    "material.procurement.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_material_purchase_request",
    },
    "labor.plan.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_labor_plan",
    },
    "labor.request.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_labor_request",
    },
    "labor.attendance.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_attendance_checkin",
    },
    "labor.settlement.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_labor_settlement",
    },
    "equipment.plan.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_equipment_plan",
    },
    "equipment.request.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_equipment_request",
    },
    "equipment.usage.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_equipment_usage",
    },
    "equipment.settlement.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_equipment_settlement",
    },
    "construction.plan.manage": {
        "menu_xmlid": "smart_construction_core.menu_sc_plan",
    },
    "construction.plan.report": {
        "menu_xmlid": "smart_construction_core.menu_sc_plan_report",
    },
    "construction.diary.open": {
        "menu_xmlid": "smart_construction_core.menu_sc_construction_diary",
    },
    "quality.issue.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_quality_issue",
    },
    "quality.rectification.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_quality_rectification",
    },
    "quality.recheck.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_quality_recheck",
    },
    "safety.issue.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_safety_issue",
    },
    "safety.rectification.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_safety_rectification",
    },
    "safety.recheck.list": {
        "menu_xmlid": "smart_construction_core.menu_sc_safety_recheck",
    },
    "workspace.project.watch": {
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
    },
}

EXECUTION_SOURCE_SCENE_MAP: dict[str, str] = {
    "construction.contract": "contracts.list",
    "payment.request": "finance.payment_requests",
    "sc.settlement.order": "settlement",
}


def _resolve_ref_id(
    env,
    xmlid: str,
    cache: dict[str, int | None] | None = None,
) -> int | None:
    value = str(xmlid or "").strip()
    if not value:
        return None
    if cache is not None and value in cache:
        return cache[value]
    rec = env.ref(value, raise_if_not_found=False)
    resolved = int(rec.id) if rec else None
    if cache is not None:
        cache[value] = resolved
    return resolved


def _first_view_type(action) -> str:
    for row in getattr(action, "view_ids", []) or []:
        view_mode = str(getattr(row, "view_mode", "") or "").strip()
        if view_mode:
            return view_mode
    view_mode = str(getattr(action, "view_mode", "") or "").strip()
    return view_mode.split(",", 1)[0].strip() if view_mode else ""


def _resolve_native_target_for_capability(
    capability_key: str,
    *,
    env=None,
) -> dict[str, Any]:
    target = deepcopy(
        CAPABILITY_ENTRY_NATIVE_TARGETS.get(str(capability_key or "").strip()) or {}
    )
    if not target or env is None:
        return target
    menu_xmlid = str(target.get("menu_xmlid") or "").strip()
    if menu_xmlid:
        menu = env.ref(menu_xmlid, raise_if_not_found=False)
        if menu:
            menu = menu.sudo()
            action = getattr(menu, "action", None)
            if action:
                action = action.sudo()
                action_xmlid = str(
                    action.get_external_id().get(action.id) or ""
                ).strip()
                if action_xmlid:
                    target["action_xmlid"] = action_xmlid
                model = str(getattr(action, "res_model", "") or "").strip()
                if model:
                    target["model"] = model
                view_type = _first_view_type(action)
                if view_type:
                    target["view_type"] = view_type
    return target


def _native_target_scene_key(target: dict[str, Any]) -> str:
    if not isinstance(target, dict):
        return ""
    if not (target.get("menu_xmlid") or target.get("action_xmlid")):
        return ""
    return native_delegate_scene_key(
        menu_xmlid=str(target.get("menu_xmlid") or ""),
        action_xmlid=str(target.get("action_xmlid") or ""),
    )


def native_capability_targets_by_menu(env) -> dict[str, dict[str, Any]]:
    """Resolve capability entries that are carried by actionless native menus."""
    targets: dict[str, dict[str, Any]] = {}
    for capability_key in CAPABILITY_ENTRY_NATIVE_TARGETS:
        target = _resolve_native_target_for_capability(
            capability_key,
            env=env,
        )
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
        action_xmlid = str(target.get("action_xmlid") or "").strip()
        if not menu_xmlid or not action_xmlid:
            continue
        action = env.ref(action_xmlid, raise_if_not_found=False)
        if not action:
            continue
        row = {
            "scene_key": _native_target_scene_key(target),
            "action_xmlid": action_xmlid,
            "action_id": int(action.id),
        }
        existing = targets.get(menu_xmlid)
        if existing and existing.get("action_xmlid") != action_xmlid:
            raise ValueError(
                "NATIVE_CAPABILITY_MENU_ACTION_AMBIGUOUS:%s" % menu_xmlid
            )
        targets[menu_xmlid] = row
    return targets


def _resolve_scene_map(env) -> dict[str, dict[str, Any]]:
    scenes = scene_registry.load_scene_configs(env)
    out: dict[str, dict[str, Any]] = {}
    for scene in scenes or []:
        if not isinstance(scene, dict):
            continue
        key = str(scene.get("code") or scene.get("key") or "").strip()
        if not key:
            continue
        out[key] = dict(scene)
    return out


def _scene_cache_key(env) -> str:
    try:
        dbname = str(getattr(getattr(env, "cr", None), "dbname", "") or "").strip()
    except Exception:
        dbname = ""
    return dbname or "__default__"


def _load_scene_map_with_timings(
    env,
    *,
    request_context=None,
) -> Tuple[dict[str, dict[str, Any]], dict[str, int]]:
    def load_scene_map() -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
        timings_ms: dict[str, int] = {}
        request_loader = getattr(
            scene_registry,
            "load_effective_scene_declarations_with_timings_for_request",
            None,
        )
        if callable(request_loader):
            scenes, scene_config_timings_ms = request_loader(
                env,
                request_context=request_context,
            )
        else:
            scenes, scene_config_timings_ms = (
                scene_registry.load_effective_scene_declarations_with_timings(env)
            )
        if isinstance(scene_config_timings_ms, dict):
            for key, value in scene_config_timings_ms.items():
                timings_ms[key] = int(value)
        map_ts = time.perf_counter()
        scene_map = {}
        for scene in scenes or []:
            if not isinstance(scene, dict):
                continue
            scene_key = str(scene.get("code") or scene.get("key") or "").strip()
            if not scene_key:
                continue
            scene_map[scene_key] = {
                field: (
                    dict(scene[field])
                    if field == "target" and isinstance(scene[field], dict)
                    else scene[field]
                )
                for field in ("target", "alias_of", "identity_owner")
                if field in scene
            }
        timings_ms["build_scene_map"] = int((time.perf_counter() - map_ts) * 1000)
        return scene_map, timings_ms

    if request_context is not None:
        def load():
            scene_map, timings_ms = load_scene_map()
            return {
                "scene_map": scene_map,
                "timings_ms": timings_ms,
            }

        fact, loaded = request_context.resolve(CAPABILITY_SCENE_MAP_FACT, load)
        return (
            fact.get("scene_map") if isinstance(fact, dict) else {},
            dict(fact.get("timings_ms") or {}) if loaded and isinstance(fact, dict) else {},
        )

    cache_key = _scene_cache_key(env)
    cached_map = _SCENE_MAP_CACHE.get(cache_key)
    if isinstance(cached_map, dict):
        return cached_map, {
            "load_scene_configs_cache_hit": 0,
            "build_scene_map_cache_hit": 0,
        }

    scenes, scene_config_timings_ms = (
        scene_registry.load_effective_scene_declarations_with_timings(env)
    )
    timings_ms = {
        str(key): int(value)
        for key, value in (scene_config_timings_ms or {}).items()
        if isinstance(value, (int, float))
    }
    if isinstance(scenes, list):
        _SCENE_CONFIGS_CACHE[cache_key] = list(scenes)
    map_ts = time.perf_counter()
    scene_map = {}
    for scene in scenes or []:
        if not isinstance(scene, dict):
            continue
        scene_key = str(scene.get("code") or scene.get("key") or "").strip()
        if not scene_key:
            continue
        scene_map[scene_key] = {
            field: scene[field]
            for field in ("target", "alias_of", "identity_owner")
            if field in scene
        }
    timings_ms["build_scene_map"] = int((time.perf_counter() - map_ts) * 1000)
    _SCENE_MAP_CACHE[cache_key] = scene_map
    return scene_map, timings_ms


def _target_scene_lookup_from_map(
    scene_map: dict[str, dict[str, Any]],
) -> dict[tuple[str, str], str]:
    lookup: dict[tuple[str, str], str] = {}

    def _claim(scene_key: str, scene: dict[str, Any]) -> None:
        target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
        action_xmlid = str(target.get("action_xmlid") or "").strip()
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
        model = str(target.get("model") or "").strip()
        view_mode = str(target.get("view_mode") or target.get("view_type") or "").strip().lower()
        if action_xmlid:
            lookup.setdefault(("action_xmlid", action_xmlid), scene_key)
        if menu_xmlid:
            lookup.setdefault(("menu_xmlid", menu_xmlid), scene_key)
        if model and view_mode:
            lookup.setdefault(("model_view", f"{model}:{view_mode}"), scene_key)

    claims = [
        (scene_key, scene)
        for scene_key, scene in (scene_map or {}).items()
        if isinstance(scene, dict) and not str(scene.get("alias_of") or "").strip()
    ]
    # A declared canonical owner owns the identity; order-dependent claimants
    # only fill identities that no canonical scene claims. Aliases never claim.
    for scene_key, scene in claims:
        if scene.get("identity_owner"):
            _claim(scene_key, scene)
    for scene_key, scene in claims:
        if not scene.get("identity_owner"):
            _claim(scene_key, scene)
    return lookup


def _build_target_scene_lookup(
    env,
    *,
    request_context=None,
) -> dict[tuple[str, str], str]:
    if request_context is not None:
        def load():
            scene_map, _timings = _load_scene_map_with_timings(
                env,
                request_context=request_context,
            )
            return _target_scene_lookup_from_map(scene_map)

        lookup, _loaded = request_context.resolve(
            CAPABILITY_TARGET_SCENE_LOOKUP_FACT,
            load,
        )
        return lookup if isinstance(lookup, dict) else {}

    cache_key = _scene_cache_key(env)
    cached = _TARGET_SCENE_LOOKUP_CACHE.get(cache_key)
    if isinstance(cached, dict):
        return cached

    scene_map, _timings = _load_scene_map_with_timings(env)
    lookup = _target_scene_lookup_from_map(scene_map)
    _TARGET_SCENE_LOOKUP_CACHE[cache_key] = lookup
    return lookup


def _derive_scene_key_from_explicit_target(
    env,
    explicit_target: dict[str, Any] | None = None,
    *,
    request_context=None,
) -> str:
    if not env or not isinstance(explicit_target, dict):
        return ""
    lookup = _build_target_scene_lookup(env, request_context=request_context)
    action_xmlid = str(explicit_target.get("action_xmlid") or "").strip()
    if action_xmlid:
        scene_key = str(lookup.get(("action_xmlid", action_xmlid), "") or "").strip()
        if scene_key:
            return scene_key
    menu_xmlid = str(explicit_target.get("menu_xmlid") or "").strip()
    if menu_xmlid:
        scene_key = str(lookup.get(("menu_xmlid", menu_xmlid), "") or "").strip()
        if scene_key:
            return scene_key
    model = str(explicit_target.get("model") or "").strip()
    view_mode = str(explicit_target.get("view_mode") or explicit_target.get("view_type") or "").strip().lower()
    if model and view_mode:
        return str(lookup.get(("model_view", f"{model}:{view_mode}"), "") or "").strip()
    return ""


def resolve_capability_entry_scene_key(
    capability_key: str,
    *,
    env=None,
    explicit_target: dict[str, Any] | None = None,
    request_context=None,
) -> str:
    native_target = _resolve_native_target_for_capability(
        capability_key,
        env=env,
    )
    return _resolve_capability_entry_scene_key(
        capability_key, native_target, env, explicit_target, request_context,
    )


def _resolve_capability_entry_scene_key(capability_key, native_target, env, explicit_target, request_context):
    native_scene_key = _native_target_scene_key(native_target)
    if native_scene_key:
        return native_scene_key
    resolved = str(CAPABILITY_ENTRY_SCENE_MAP.get(str(capability_key or "").strip(), "") or "").strip()
    if resolved:
        return resolved
    return _derive_scene_key_from_explicit_target(
        env,
        explicit_target=explicit_target,
        request_context=request_context,
    )


def build_capability_entry_target(
    capability_key: str,
    explicit_target: dict[str, Any] | None = None,
    *,
    env=None,
    request_context=None,
) -> dict[str, Any]:
    native_target = _resolve_native_target_for_capability(
        capability_key,
        env=env,
    )
    target = dict(explicit_target or native_target or {})
    if native_target:
        target = {**native_target, **target}
        target["target_mode"] = "native_delegate"
    scene_key = _resolve_capability_entry_scene_key(
        capability_key, native_target, env, explicit_target, request_context,
    )
    if scene_key and not str(target.get("scene_key") or "").strip():
        target["scene_key"] = scene_key
    return target


def resolve_capability_entry_target_payload(
    env,
    capability_key: str,
    explicit_target: dict[str, Any] | None = None,
    *,
    request_context=None,
) -> dict[str, Any]:
    payload, _timings = resolve_capability_entry_target_payload_with_timings(
        env,
        capability_key,
        explicit_target=explicit_target,
        request_context=request_context,
    )
    return payload


def resolve_capability_entry_target_payload_with_timings(
    env,
    capability_key: str,
    explicit_target: dict[str, Any] | None = None,
    ref_id_cache: dict[str, int | None] | None = None,
    *,
    request_context=None,
) -> Tuple[dict[str, Any], dict[str, int]]:
    started_at = time.perf_counter()
    target = build_capability_entry_target(
        capability_key,
        explicit_target=explicit_target,
        env=env,
        request_context=request_context,
    )
    build_ms = int((time.perf_counter() - started_at) * 1000)
    payload, timings_ms = project_capability_entry_target_payload(
        env, target, ref_id_cache=ref_id_cache, request_context=request_context,
    )
    return payload, {"build_capability_entry_target": build_ms, **timings_ms}


def project_capability_entry_target_payload(
    env,
    target: dict[str, Any],
    *,
    ref_id_cache: dict[str, int | None] | None = None,
    request_context=None,
) -> Tuple[dict[str, Any], dict[str, int]]:
    """Project execution parameters from the target already delivered to the caller."""
    timings_ms: dict[str, int] = {}

    def _mark(stage: str, started_at: float) -> float:
        timings_ms[stage] = int((time.perf_counter() - started_at) * 1000)
        return time.perf_counter()

    stage_ts = time.perf_counter()
    scene_key = str(target.get("scene_key") or "").strip()
    native_delegate = target.get("target_mode") == "native_delegate"
    payload: dict[str, Any] = {}
    scene = {}
    if scene_key:
        payload["scene_key"] = scene_key
        scene_ts = time.perf_counter()
        scene_map, scene_map_timings_ms = _load_scene_map_with_timings(
            env,
            request_context=request_context,
        )
        scene_ts = _mark("resolve_scene_map", scene_ts)
        if isinstance(scene_map_timings_ms, dict):
            for key, value in scene_map_timings_ms.items():
                timings_ms[f"scene_registry.{key}"] = int(value)
        scene = scene_map.get(scene_key) or {}
        scene_target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
        payload["route"] = str(scene_target.get("route") or f"/workbench?scene={scene_key}")
        for key in ("model", "view_type", "view_mode", "record_id"):
            if scene_target.get(key) not in (None, ""):
                payload[key] = scene_target.get(key)
        action_xmlid = str(scene_target.get("action_xmlid") or "").strip()
        menu_xmlid = str(scene_target.get("menu_xmlid") or "").strip()
        action_id = scene_target.get("action_id")
        menu_id = scene_target.get("menu_id")
        xmlid_ts = time.perf_counter()
        if action_xmlid and not action_id:
            action_id = _resolve_ref_id(env, action_xmlid, ref_id_cache)
        if menu_xmlid and not menu_id:
            menu_id = _resolve_ref_id(env, menu_xmlid, ref_id_cache)
        _mark("resolve_xmlids", xmlid_ts)
        if action_id:
            payload["action_id"] = int(action_id)
        if menu_id:
            payload["menu_id"] = int(menu_id)
        stage_ts = _mark("scene_target_payload", stage_ts)
    for key in ("route", "model", "view_type", "view_mode", "record_id", "action_id", "menu_id"):
        if target.get(key) not in (None, ""):
            payload[key] = target.get(key)
    action_xmlid = str(target.get("action_xmlid") or "").strip()
    menu_xmlid = str(target.get("menu_xmlid") or "").strip()
    if action_xmlid and not payload.get("action_id"):
        action_id = _resolve_ref_id(env, action_xmlid, ref_id_cache)
        if action_id:
            payload["action_id"] = int(action_id)
            action = env.ref(action_xmlid, raise_if_not_found=False).with_user(env.user)
            if action and action._name == "ir.actions.act_window" and action.res_model:
                payload.setdefault("model", action.res_model)
    if menu_xmlid and not payload.get("menu_id"):
        menu_id = _resolve_ref_id(env, menu_xmlid, ref_id_cache)
        if menu_id:
            payload["menu_id"] = int(menu_id)
    if payload.get("action_id") and (native_delegate or not scene):
        route = "/a/%s" % int(payload["action_id"])
        if payload.get("menu_id"):
            route += "?menu_id=%s" % int(payload["menu_id"])
        payload["route"] = route
    _mark("overlay_explicit_target", stage_ts)
    return payload, timings_ms


def resolve_execution_projection_scene_key(source_model: str, explicit_scene_key: str = "") -> str:
    explicit = str(explicit_scene_key or "").strip()
    if explicit:
        return explicit
    return str(EXECUTION_SOURCE_SCENE_MAP.get(str(source_model or "").strip(), "projects.list") or "projects.list")
