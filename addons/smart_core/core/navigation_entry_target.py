# -*- coding: utf-8 -*-
from __future__ import annotations

import ast
from typing import Any, Dict


SOURCE_KIND = "navigation_entry_target_projection"
SOURCE_AUTHORITIES = ("scene_registry", "ir.ui.menu", "ir.actions", "odoo_action_result")
NO_BUSINESS_FACT_AUTHORITY = True
SCENE_ROUTE_PREFIX = "/s/"
ADMIN_SURFACE_ROUTES = {
    "business_config": "/admin/business-config",
    "menu_config": "/admin/menu-config",
    "enterprise_initialization": "/admin/enterprise-initialization",
    "enterprise_business_scope": "/admin/enterprise-initialization/business-scope",
    "system_parameters": "/admin/system-parameters",
}


def _text(value) -> str:
    return str(value or "").strip()


def _to_int(value) -> int:
    try:
        parsed = int(value)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


def scene_route(scene_key) -> str:
    """Derive the only route shape owned by the scene projection."""
    key = _text(scene_key)
    return f"{SCENE_ROUTE_PREFIX}{key}" if key else ""


def action_route(action_id, menu_id=None) -> str:
    """Derive a native window-action route from its stable identities."""
    normalized_action_id = _to_int(action_id)
    optional_menu_id = _to_int(menu_id)
    if not normalized_action_id:
        return ""
    route = f"/a/{normalized_action_id}"
    return f"{route}?menu_id={optional_menu_id}" if optional_menu_id else route


def menu_container_route(menu_id) -> str:
    """Derive a directory/container route from its native menu identity."""
    normalized_menu_id = _to_int(menu_id)
    return f"/m/{normalized_menu_id}" if normalized_menu_id else ""


def admin_surface_route(surface) -> str:
    """Derive a registered P0 administration route from its surface identity."""
    return ADMIN_SURFACE_ROUTES.get(_text(surface), "")


def derive_entry_route(
    *,
    scene_key="",
    action_id=None,
    menu_id=None,
    surface="",
) -> str:
    """Return a route from entry identity, never from maintained route data."""
    return (
        scene_route(scene_key)
        or action_route(action_id, menu_id)
        or menu_container_route(menu_id)
        or admin_surface_route(surface)
    )


def target_route(entry_target) -> str:
    """Derive a route from an explicit target identity."""
    target = entry_target if isinstance(entry_target, dict) else {}
    target_type = _text(target.get("type"))
    if target_type == "scene":
        return scene_route(target.get("scene_key"))
    if target_type == "admin_surface":
        return admin_surface_route(target.get("surface"))
    return ""


def _view_modes(value) -> list[str]:
    if isinstance(value, list):
        return [_text(item) for item in value if _text(item)]
    if isinstance(value, str):
        return [_text(item) for item in value.split(",") if _text(item)]
    return []


def _context_mapping(value) -> dict:
    """Read a statically declared action context without evaluating code."""
    if isinstance(value, dict):
        return dict(value)
    text = _text(value)
    if not text:
        return {}
    try:
        parsed = ast.literal_eval(text)
    except (SyntaxError, ValueError):
        return {}
    return dict(parsed) if isinstance(parsed, dict) else {}


def _mentions_web_surface(context) -> bool:
    """Detect a surface declaration the static parser could not read.

    The declaration keys are literal in the action context; if they are present
    but the context cannot be parsed, the declaration is incomplete from the
    consumer's point of view and must not degrade to the compatibility path.
    """
    text = context if isinstance(context, str) else ""
    return bool(text) and (
        "sc_web_surface" in text
        or "sc_web_route" in text
    )


def build_web_surface_entry_target(
    context,
    *,
    menu_id=None,
    action_id=None,
    model: str = "",
    view_modes=None,
) -> dict:
    """Project a declared target identity into one explicit entry target.

    Native declarations may publish a surface or target scene identity. The
    route is always derived by the navigation projection; ``sc_web_route`` is a
    forbidden second source and fails closed if a legacy declaration remains.
    """
    declared = _context_mapping(context)
    surface = _text(declared.get("sc_web_surface"))
    if "sc_web_route" in declared or (
        isinstance(context, str) and "sc_web_route" in context
    ):
        raise ValueError("ROUTE_FACT_DECLARATION_FORBIDDEN: sc_web_route")
    # A plain action may declare no web surface at all; it stays on the
    # compatibility path.  A *partial* surface declaration is a contract defect,
    # not an absent declaration: project it as an explicit ``admin_surface``
    # with the missing field empty so the consumer fails closed with a contract
    # gap instead of silently degrading to ``compatibility``.
    declared_any = (
        "sc_web_surface" in declared
        or "sc_delivery_scope" in declared
        or _mentions_web_surface(context)
    )
    if not surface and not declared_any:
        return {}
    compatibility_refs = _build_compatibility_refs(
        menu_id=menu_id,
        action_id=action_id,
        model=model,
        view_modes=view_modes,
    )
    if surface or "sc_web_surface" in declared or _mentions_web_surface(context):
        entry_target = {
            "type": "admin_surface",
            "surface": surface,
            "route": admin_surface_route(surface),
        }
    else:
        entry_target = {
            "type": "compatibility",
            "route": action_route(action_id, menu_id),
            "compatibility_refs": compatibility_refs,
        }
    # Presentation is not admission. Only an explicit native action scope
    # declares a configuration workspace independent of business publication.
    if declared.get("sc_delivery_scope") == "configuration":
        entry_target["delivery_scope"] = "configuration"
    root_menu_xmlid = _text(declared.get("business_config_root_menu_xmlid"))
    if root_menu_xmlid:
        entry_target["root_menu_xmlid"] = root_menu_xmlid
    if compatibility_refs:
        entry_target["compatibility_refs"] = compatibility_refs
    return entry_target


def build_scene_entry_target(
    *,
    env=None,
    scene_key: str,
    route: str = "",
    menu_id=None,
    action_id=None,
    model: str = "",
    view_modes=None,
    record_id=None,
    entry_intent: str = "",
) -> dict:
    normalized_scene_key = _text(scene_key)
    normalized_route = _text(route)
    if not normalized_scene_key and normalized_route.startswith("/s/"):
        normalized_scene_key = normalized_route.replace("/s/", "", 1).strip("/")
    if not normalized_scene_key:
        return {}
    normalized_route = scene_route(normalized_scene_key)
    entry_target = {
        "type": "scene",
        "scene_key": normalized_scene_key,
        "route": normalized_route,
    }
    compatibility_refs = _build_compatibility_refs(
        menu_id=menu_id,
        action_id=action_id,
        model=model,
        view_modes=view_modes,
    )
    if compatibility_refs:
        entry_target["compatibility_refs"] = compatibility_refs
    record_entry = _build_record_entry(
        env=env,
        model=model,
        record_id=record_id,
        action_id=action_id,
        menu_id=menu_id,
        entry_intent=entry_intent,
    )
    if record_entry:
        entry_target["record_entry"] = record_entry
    return entry_target


def build_compatibility_entry_target(
    *,
    env=None,
    route: str = "",
    menu_id=None,
    action_id=None,
    model: str = "",
    view_modes=None,
    record_id=None,
    url: str = "",
    target_type: str = "",
    delivery_mode: str = "",
    entry_intent: str = "",
) -> dict:
    normalized_action_id = _to_int(action_id)
    normalized_url = _text(url)
    normalized_route = _text(route)
    if not normalized_route and normalized_url:
        normalized_route = normalized_url
    if not normalized_route and normalized_action_id:
        normalized_route = f"/a/{normalized_action_id}"

    compatibility_refs = _build_compatibility_refs(
        menu_id=menu_id,
        action_id=normalized_action_id,
        model=model,
        view_modes=view_modes,
    )
    if normalized_url:
        compatibility_refs["url"] = normalized_url
    if _text(target_type):
        compatibility_refs["target_type"] = _text(target_type)
    if _text(delivery_mode):
        compatibility_refs["delivery_mode"] = _text(delivery_mode)
    if not compatibility_refs and not normalized_route:
        return {}

    entry_target = {
        "type": "compatibility",
        "route": normalized_route,
        "compatibility_refs": compatibility_refs,
    }
    record_entry = _build_record_entry(
        env=env,
        model=model,
        record_id=record_id,
        action_id=normalized_action_id,
        menu_id=menu_id,
        entry_intent=entry_intent,
    )
    if record_entry:
        entry_target["record_entry"] = record_entry
    return entry_target


def normalize_entry_target(
    *,
    env=None,
    entry_target=None,
    scene_key: str = "",
    route: str = "",
    menu_id=None,
    action_id=None,
    model: str = "",
    view_modes=None,
    record_id=None,
    url: str = "",
    target_type: str = "",
    delivery_mode: str = "",
    entry_intent: str = "",
) -> dict:
    if isinstance(entry_target, dict) and _text(entry_target.get("type")):
        return _normalize_explicit_record_entry(
            env,
            entry_target,
            entry_intent=entry_intent,
        )
    resolved_scene_key = _text(scene_key) or resolve_scene_key(
        env,
        menu_id=menu_id,
        action_id=action_id,
        model=model,
        view_modes=view_modes,
    )
    if resolved_scene_key:
        return build_scene_entry_target(
            env=env,
            scene_key=resolved_scene_key,
            route=route,
            menu_id=menu_id,
            action_id=action_id,
            model=model,
            view_modes=view_modes,
            record_id=record_id,
            entry_intent=entry_intent,
        )
    return build_compatibility_entry_target(
        env=env,
        route=route,
        menu_id=menu_id,
        action_id=action_id,
        model=model,
        view_modes=view_modes,
        record_id=record_id,
        url=url,
        target_type=target_type,
        delivery_mode=delivery_mode,
        entry_intent=entry_intent,
    )


def normalize_odoo_action_result(
    env,
    result,
    *,
    menu_id=None,
    source_model: str = "",
    source_record_id=None,
    scene_key: str = "",
    _depth: int = 0,
) -> dict | None:
    if not isinstance(result, dict):
        return None
    payload = dict(result)
    action_type = _text(payload.get("type"))
    if action_type == "ir.actions.client" and payload.get("tag") == "display_notification":
        notification = payload.get("params")
        if not isinstance(notification, dict):
            raise ValueError("ACTION_NOTIFICATION_PARAMS_INVALID")
        notification = dict(notification)
        if not isinstance(notification.get("message"), str) or not notification["message"].strip():
            raise ValueError("ACTION_NOTIFICATION_MESSAGE_REQUIRED")
        # Registered P0 optional-presentation defaults for native notifications.
        notification.setdefault("type", "warning")
        notification.setdefault("sticky", False)
        notification.setdefault("title", "")
        if notification["type"] not in ("info", "success", "warning", "danger"):
            raise ValueError("ACTION_NOTIFICATION_TYPE_INVALID")
        if type(notification["sticky"]) is not bool or not isinstance(notification["title"], str):
            raise ValueError("ACTION_NOTIFICATION_PRESENTATION_INVALID")
        if "next" in notification:
            next_declared = notification["next"]
            if not isinstance(next_declared, dict) or not (
                next_declared.get("type") == "ir.actions.act_window"
                or (next_declared.get("type") == "ir.actions.client" and next_declared.get("tag") == "reload")
            ):
                raise ValueError("ACTION_NOTIFICATION_NEXT_UNSUPPORTED")
        payload["params"] = notification
    # A model method may intentionally open an action owned by a different
    # authorized menu.  Preserve that explicit backend entry authority instead
    # of pairing the returned action with the caller's current menu.
    action_model = _text(payload.get("res_model"))
    model = action_model or _text(source_model)
    action_target = _text(payload.get("target")).lower()
    auxiliary = action_type == "ir.actions.act_window" and action_target == "new"
    view_id = _explicit_form_view_id(payload)
    explicit_action_id = _to_int(payload.get("id") or payload.get("action_id") or payload.get("actionId"))
    if action_type == "ir.actions.act_window" and not explicit_action_id:
        xmlid = _text(payload.get("xml_id") or payload.get("action_xmlid"))
        if xmlid:
            declared = env.ref(xmlid, raise_if_not_found=False)
            if declared and declared._name == "ir.actions.act_window":
                explicit_action_id = declared.id
    # An action owned by another model cannot lend its Scene or its explicit
    # entry to this destination. Check before accepting an explicit entry.
    conflict = bool(action_model and _declared_action_conflicts_with_target_model(
        env, explicit_action_id, action_model,
    ))
    if conflict:
        for key in ("id", "action_id", "actionId", "action_ref", "actionRef", "xml_id",
                    "xmlId", "action_xmlid", "actionXmlid", "actionXmlId", "action_xml_id",
                    "scene_key", "sceneKey", "entry_target", "entryTarget",
                    "menu_id", "menuId", "menu_xmlid", "menuXmlid", "menuXmlId"):
            payload.pop(key, None)
        explicit_action_id = 0
        scene_key = ""
    effective_menu_id = _to_int(payload.get("menu_id")) or (0 if conflict or auxiliary else _to_int(menu_id))
    if auxiliary and explicit_action_id:
        # Rebuild the window from its actual destination. A supplied target
        # cannot replace that action's form, model, route or record identity.
        payload.pop("entry_target", None)
    if isinstance(payload.get("entry_target"), dict) and _text(payload["entry_target"].get("type")):
        payload["entry_target"] = _normalize_explicit_record_entry(
            env,
            payload["entry_target"],
            entry_intent=_action_result_entry_intent(payload),
        )
        if _text(scene_key):
            payload["entry_target"].setdefault("scene_key", _text(scene_key))
        _project_action_result_presentation(payload["entry_target"], payload)
        if not (action_type == "ir.actions.client" and payload.get("tag") == "display_notification"):
            return payload
    action_type = _text(payload.get("type"))
    if not action_type.startswith("ir.actions."):
        return payload
    if action_type == "ir.actions.client" and _text(payload.get("tag")).lower() == "reload":
        return payload
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    next_action = params.get("next") if isinstance(params.get("next"), dict) else None
    nested_entry_target = {}
    if next_action and action_type == "ir.actions.client" and _depth < 2:
        normalized_next = normalize_odoo_action_result(
            env,
            next_action,
            menu_id=effective_menu_id,
            source_model=source_model,
            source_record_id=source_record_id,
            _depth=_depth + 1,
        ) or next_action
        nested_entry_target = normalized_next.get("entry_target") if isinstance(normalized_next.get("entry_target"), dict) else {}
        payload["params"] = {
            **params,
            "next": normalized_next,
        }

    if action_type == "ir.actions.client" and payload.get("tag") == "display_notification":
        if nested_entry_target:
            payload["entry_target"] = nested_entry_target
        return payload

    explicit_record_id = _to_int(payload.get("res_id"))
    # A business action that declares its own destination already carries the
    # authoritative identity of that entry.  Resolving a model-level action id
    # would attach an action the caller never returned and that the current
    # user may not be authorized for; a menu-less record/form destination is
    # expressed by the related-record carrier instead.
    declared_destination = bool(
        action_type == "ir.actions.act_window"
        and model
        and (explicit_record_id or action_target == "new")
    )
    action_id = explicit_action_id or (
        0 if declared_destination else _resolve_action_id_for_model(env, model)
    )
    if action_id:
        payload.setdefault("id", action_id)
        payload.setdefault("action_id", action_id)
    source_record_matches_target = not action_model or action_model == _text(source_model)
    record_id = explicit_record_id or (
        _to_int(source_record_id)
        if action_target != "new" and source_record_matches_target
        else 0
    )
    view_modes = payload.get("view_mode") or payload.get("view_modes")
    url = _text(payload.get("url")) if action_type == "ir.actions.act_url" else ""
    route = url if url else (
        f"/f/{model}/new"
        if action_type == "ir.actions.act_window" and action_target == "new" and model
        else ""
    )
    explicit_form_destination = bool(
        action_type == "ir.actions.act_window"
        and model
        and (action_target == "new" or explicit_record_id)
    )
    entry_target = nested_entry_target or (
        build_compatibility_entry_target(
            env=env,
            menu_id=effective_menu_id,
            action_id=action_id,
            model=model,
            view_modes=view_modes,
            record_id=record_id,
            route=route,
            target_type="action",
            delivery_mode="odoo_action_result",
            entry_intent=_action_result_entry_intent(payload),
        )
        if explicit_form_destination
        else normalize_entry_target(
            env=env,
            menu_id=effective_menu_id,
            action_id=action_id,
            model=model,
            view_modes=view_modes,
            record_id=record_id,
            url=url,
            route=route,
            target_type="url" if url else "action",
            delivery_mode="external_url" if url else "odoo_action_result",
            entry_intent=_action_result_entry_intent(payload),
        )
    )
    if entry_target:
        if _text(scene_key):
            entry_target.setdefault("scene_key", _text(scene_key))
        if view_id:
            compatibility_refs = entry_target.setdefault("compatibility_refs", {})
            if isinstance(compatibility_refs, dict):
                compatibility_refs["view_id"] = view_id
        _project_action_result_presentation(entry_target, payload)
        payload["entry_target"] = entry_target
    return payload


def _project_action_result_presentation(entry_target: dict, payload: dict) -> None:
    """Keep transient action display authority with its normalized target."""
    title = _text(payload.get("name"))
    if not title:
        return
    presentation = entry_target.get("presentation")
    presentation = dict(presentation) if isinstance(presentation, dict) else {}
    presentation.update(
        {
            "title": title,
            "title_authority": "odoo_action_result",
        }
    )
    activity_scope = _text(payload.get("activity_scope"))
    if activity_scope:
        presentation["activity_scope"] = activity_scope
    entry_target["presentation"] = presentation


def _explicit_form_view_id(payload: dict) -> int:
    direct_view_id = _to_int(payload.get("view_id"))
    if direct_view_id:
        return direct_view_id
    views = payload.get("views")
    if not isinstance(views, (list, tuple)):
        return 0
    for row in views:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        if _normalize_view_mode(row[1]) == "form":
            return _to_int(row[0])
    return 0


def resolve_scene_key(env, *, menu_id=None, action_id=None, model: str = "", view_modes=None) -> str:
    normalized_menu_id = _to_int(menu_id)
    normalized_action_id = _to_int(action_id)
    normalized_model = _text(model)
    normalized_view_modes = [_normalize_view_mode(item) for item in _view_modes(view_modes)]
    normalized_view_modes = [item for item in normalized_view_modes if item]

    rows = _load_scene_configs(env)

    def native_id(target, row, kind):
        value = _to_int(target.get(kind + "_id") or row.get(kind + "_id"))
        if value:
            return value
        xmlid = _text(target.get(kind + "_xmlid") or row.get(kind + "_xmlid"))
        if xmlid and env is not None:
            record = env.ref(xmlid, raise_if_not_found=False)
            expected = "ir.ui.menu" if kind == "menu" else "ir.actions.act_window"
            if record and getattr(record, "_name", "") == expected:
                return _to_int(record.id)
        return 0

    # Native identity outranks model/view similarity across the entire catalog.
    # A known entry must never acquire a different scene merely by sharing a model.
    for kind, requested in (("menu", normalized_menu_id), ("action", normalized_action_id)):
        if not requested:
            continue
        for row in rows:
            scene_key = _text(row.get("scene_key") or row.get("code") or row.get("key"))
            target = row.get("target") if isinstance(row.get("target"), dict) else {}
            if not scene_key or native_id(target, row, kind) != requested:
                continue
            target_action = native_id(target, row, "action")
            target_menu = native_id(target, row, "menu")
            if normalized_action_id and target_action and target_action != normalized_action_id:
                continue
            if normalized_menu_id and target_menu and target_menu != normalized_menu_id:
                continue
            return scene_key
    if normalized_menu_id or normalized_action_id:
        return ""
    for row in rows:
        target = row.get("target") if isinstance(row.get("target"), dict) else {}
        target_model = _text(target.get("model") or row.get("model"))
        target_view = _normalize_view_mode(target.get("view_mode") or target.get("view_type") or row.get("view_mode"))
        if normalized_model and target_model == normalized_model and target_view in normalized_view_modes:
            return _text(row.get("scene_key") or row.get("code") or row.get("key"))
    return ""


def _declared_action_conflicts_with_target_model(env, action_id: int, target_model: str) -> bool:
    """An explicit action identity is authoritative only for its own model.

    A business action that declares a target model but returns an action id
    owned by a different model is internally inconsistent.  Existence,
    readability and authorization of an action remain with the existing route
    authority; this only refuses to pair a mismatched action identity with the
    declared destination.

    An action that cannot be read keeps its declared identity: no conflict can
    be established, so nothing is dropped, and **no authorization is implied**
    either -- this helper never asserts that an entry may be opened.  The
    final access decision stays with the backend/route authority, which refuses
    an entry whose action the caller is not entitled to.
    """
    if not action_id or not target_model or env is None:
        return False
    try:
        action = env["ir.actions.act_window"].sudo().browse(action_id)
        if not action.exists():
            return False
        action_model = _text(action.res_model)
    except Exception:
        return False
    return bool(action_model) and action_model != target_model


def _resolve_action_id_for_model(env, model: str) -> int:
    normalized_model = _text(model)
    if env is None or not normalized_model:
        return 0
    try:
        action = env["ir.actions.act_window"].sudo().search([("res_model", "=", normalized_model)], order="id", limit=1)
        return _to_int(action.id)
    except Exception:
        return 0


def _load_scene_configs(env) -> list[dict]:
    if env is None:
        return []
    try:
        from odoo.addons.smart_core.core.scene_registry_provider import load_scene_configs

        rows = load_scene_configs(env) or []
        return [row for row in rows if isinstance(row, dict)]
    except Exception:
        return []


def _normalize_view_mode(value) -> str:
    normalized = _text(value).lower()
    if normalized in {"tree", "list", "kanban"}:
        return "list"
    if normalized == "form":
        return "form"
    return normalized


def _build_compatibility_refs(*, menu_id=None, action_id=None, model: str = "", view_modes=None) -> Dict[str, Any]:
    refs: Dict[str, Any] = {}
    normalized_menu_id = _to_int(menu_id)
    normalized_action_id = _to_int(action_id)
    normalized_model = _text(model)
    normalized_view_modes = _view_modes(view_modes)
    if normalized_menu_id:
        refs["menu_id"] = normalized_menu_id
    if normalized_action_id:
        refs["action_id"] = normalized_action_id
    if normalized_model:
        refs["model"] = normalized_model
    if normalized_view_modes:
        refs["view_modes"] = normalized_view_modes
    return refs


def _build_record_entry(*, env=None, model: str = "", record_id=None, action_id=None, menu_id=None, entry_intent: str = "") -> dict:
    normalized_model = _text(model)
    normalized_record_id = _to_int(record_id)
    if not normalized_model or not normalized_record_id:
        return {}
    record_entry = {
        "model": normalized_model,
        "record_id": normalized_record_id,
        "entry_intent": _normalize_record_entry_intent(entry_intent),
    }
    model_write_authority = _resolve_model_write_authority(env, normalized_model)
    if model_write_authority is not None:
        record_entry["model_write_authority"] = model_write_authority
    normalized_action_id = _to_int(action_id)
    normalized_menu_id = _to_int(menu_id)
    if normalized_action_id:
        record_entry["action_id"] = normalized_action_id
    if normalized_menu_id:
        record_entry["menu_id"] = normalized_menu_id
    return record_entry


def _normalize_record_entry_intent(value) -> str:
    normalized = _text(value).lower()
    return normalized if normalized in {"open", "handling", "explicit_readonly", "explicit_edit"} else "open"


def _action_result_entry_intent(payload: dict) -> str:
    explicit = payload.get("entry_intent")
    if explicit is not None:
        return _normalize_record_entry_intent(explicit)
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    return _normalize_record_entry_intent(context.get("entry_intent"))


def _resolve_model_write_authority(env, model: str):
    if env is None or not model:
        return None
    try:
        return bool(env[model].check_access_rights("write", raise_exception=False))
    except Exception:
        return None


def _normalize_explicit_record_entry(env, entry_target: dict, *, entry_intent: str = "") -> dict:
    """Complete an existing formal record carrier without consulting its route."""
    target = dict(entry_target)
    raw_record_entry = target.get("record_entry")
    if not isinstance(raw_record_entry, dict):
        return target
    record_entry = dict(raw_record_entry)
    model = _text(record_entry.get("model"))
    record_id = _to_int(record_entry.get("record_id"))
    if not model or not record_id:
        return target
    record_entry["model"] = model
    record_entry["record_id"] = record_id
    record_entry["entry_intent"] = _normalize_record_entry_intent(
        record_entry.get("entry_intent") or entry_intent
    )
    if not isinstance(record_entry.get("model_write_authority"), bool):
        model_write_authority = _resolve_model_write_authority(env, model)
        if model_write_authority is not None:
            record_entry["model_write_authority"] = model_write_authority
        else:
            record_entry.pop("model_write_authority", None)
    target["record_entry"] = record_entry
    return target
