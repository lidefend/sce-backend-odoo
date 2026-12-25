# -*- coding: utf-8 -*-
"""Business scenario enablement; legacy entry keys never grant a scenario."""
from __future__ import annotations

from copy import deepcopy

BUSINESS_PREFIX = "business.v1:"
BUSINESS_SCOPE = "business.v1"
CENTER_SCOPE = "business.center.v1"
MENU_SCOPE = "business.menu.v1"
AUTHORITY_BUCKETS = ("primary_actions", "role_home_actions", "contextual_actions", "admin_actions", "menu_containers")
ENTERPRISE_INITIALIZATION_SCOPE = "enterprise_initialization"
ENTERPRISE_INITIALIZATION_SOURCES = frozenset({
    "native_business_config_menu_projection",
    "scene_internal_action_authority",
})


def business_key(scene_key):
    return BUSINESS_PREFIX + scene_key


def business_states(stored):
    return {key[len(BUSINESS_PREFIX):]: value is True for key, value in stored.items()
            if key.startswith(BUSINESS_PREFIX)}


def center_key(center):
    return f"{CENTER_SCOPE}:{center}"


def menu_key(scene, menu):
    return f"{MENU_SCOPE}:{scene}:{menu}"


def company_delivery_selection(env, company_id, surface, index):
    """Read company choices once, then apply them to the published placements."""
    from .tenant_scene_activation import read_tenant_enablements

    scenes = {
        str(scene["key"]).strip(): scene
        for scene in surface.get("scenarios") or []
        if str(scene.get("key") or "").strip()
    }
    centers = {
        str(row["key"]).strip() for row in surface.get("centers") or []
        if str(row.get("key") or "").strip()
    }
    centers.update(scene["owner_center"] for scene in scenes.values() if scene.get("owner_center"))
    centers.update(
        placement["center_key"]
        for location in index.values()
        for placement in _scenario_locations(location)
        if placement.get("center_key")
    )
    keys = {business_key(scene) for scene in scenes} | {center_key(center) for center in centers}
    keys.update(
        menu_key(placement["scenario_key"], menu)
        for menu, location in index.items()
        for placement in _scenario_locations(location)
    )
    choices = read_tenant_enablements(env, company_id, keys) if company_id else {}
    scoped_index = {}
    for menu, location in index.items():
        placements = _scenario_locations(location)
        if placements:
            scoped_index[menu] = {**location, "scenario_locations": [
                {
                    **placement,
                    "company_center_enabled": choices.get(center_key(placement.get("center_key")), True),
                    "company_menu_enabled": choices.get(menu_key(placement["scenario_key"], menu), True),
                }
                for placement in placements
            ]}
        else:
            scoped_index[menu] = location
    scene_selection = {
        scene: bool(definition.get("active", True))
        and choices.get(business_key(scene), True)
        for scene, definition in scenes.items()
    }
    effective_keys = effective_business_scene_keys(
        surface,
        scoped_index,
        scene_selection,
    )
    effective = {scene: scene in effective_keys for scene in scenes}
    return effective, choices, scoped_index


def business_catalog(surface, release_states, stored, *, can_manage=False, company_selection=None, menu_labels=None):
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import build_menu_index

    if company_selection is None:
        enabled, choices, index = business_states(stored), {}, build_menu_index(surface)
    else:
        enabled, choices, index = company_selection
    rows = []
    runtime_scope = str(surface.get("runtime_scope") or "").strip()
    centers = {
        str(center.get("key") or "").strip(): center
        for center in (surface.get("centers") or [])
        if isinstance(center, dict) and str(center.get("key") or "").strip()
    }
    for scene in surface.get("scenarios") or []:
        key = scene["key"].strip()
        scope = str(
            scene.get("enablement_scope")
            or BUSINESS_SCOPE
        ).strip()
        if scope != BUSINESS_SCOPE:
            continue
        menus = [
            menu
            for menu, location in index.items()
            if any(
                candidate.get("location") == "scenario"
                and candidate.get("scenario_key") == key
                for candidate in _scenario_locations(location)
            )
        ]
        if runtime_scope == "published_release":
            released = list(menus) if scene.get("active", True) else []
        elif runtime_scope:
            released = []
        else:
            # Compatibility for callers invoking this pure function without a
            # runtime-scope annotation. Production runtime readers always pass
            # published_release or maintained_draft.
            released = [menu for menu in menus if release_states.get(menu) == "released"]
        is_enabled = enabled.get(key, False)
        selected = choices.get(business_key(key), bool(scene.get("active", True))) if company_selection is not None else is_enabled
        released = list(menus) if scene.get("active", True) and runtime_scope == "published_release" else released
        if not scene.get("active", True):
            released = []
        if company_selection is not None and not released:
            is_enabled = False
        actions = []
        if can_manage and selected:
            actions.append({"key": "disable", "label": "停用", "enabled": False})
        elif can_manage and released:
            actions.append({"key": "enable", "label": "启用", "enabled": True})
        scenario_sequence = _int_or(scene.get("sequence"), 10)
        placements = {}
        for menu in menus:
            location = index[menu]
            placement = next(
                item
                for item in _scenario_locations(location)
                if item["scenario_key"] == key
            )
            placement_center_key = str(
                placement.get("center_key")
                or scene.get("owner_center")
                or ""
            ).strip()
            center = centers.get(placement_center_key) or {}
            center_name = str(center.get("name") or "").strip()
            if center_name == placement_center_key:
                center_name = ""
            placement_name = str(placement.get("center_name") or "").strip()
            if placement_name == placement_center_key:
                placement_name = ""
            owner_name = str(scene.get("owner_center_name") or "").strip()
            if owner_name in {
                str(scene.get("owner_center") or "").strip(),
                placement_center_key,
            }:
                owner_name = ""
            placement_center_label = (
                center_name
                or placement_name
                or owner_name
                or "未命名业务中心"
            )
            placement_center_sequence = _int_or(
                center.get("sequence"),
                _int_or(placement.get("center_sequence"), 999),
            )
            bucket = placements.setdefault(placement_center_key, {
                "center_key": placement_center_key,
                "center_label": placement_center_label,
                "center_sequence": placement_center_sequence,
                "_released_menu_count": 0,
                "_effective_menu_count": 0,
                "_configured_menu_count": 0,
                "menus": [],
            })
            if menu not in released:
                continue
            bucket["_released_menu_count"] += 1
            menu_enabled = choices.get(menu_key(key, menu), True)
            if menu_enabled:
                bucket["_configured_menu_count"] += 1
            center_enabled = choices.get(center_key(placement_center_key), True)
            effective_enabled = scenario_placement_enabled(
                location,
                {
                    **placement,
                    "company_center_enabled": center_enabled,
                    "company_menu_enabled": menu_enabled,
                },
                {key: bool(selected)},
            )
            if company_selection is None:
                effective_enabled = bool(selected)
            if effective_enabled:
                bucket["_effective_menu_count"] += 1
            if company_selection is None or menu not in (menu_labels or {}):
                continue
            if effective_enabled:
                status = "本企业已启用"
            elif not selected:
                status = "所属业务场景已停用"
            elif not center_enabled:
                status = "所属业务中心已停用"
            elif not menu_enabled:
                status = "本企业已停用"
            else:
                status = "已配置启用，当前无启用菜单"
            bucket["menus"].append({
                    "menu_xmlid": menu,
                    "enablement_scope": MENU_SCOPE,
                    "label": menu_labels[menu],
                    "configured_enabled": menu_enabled,
                    "effective_enabled": effective_enabled,
                    "status_label": status,
                    "sequence": _int_or(placement.get("sequence"), 10),
                    "actions": ([{
                        "key": "disable" if menu_enabled else "enable",
                        "label": "停用菜单" if menu_enabled else "启用菜单",
                        "enabled": not menu_enabled,
                    }] if can_manage else []),
                })
        if not placements:
            fallback_center_key = str(scene.get("owner_center") or "").strip()
            fallback_center = centers.get(fallback_center_key) or {}
            center_name = str(fallback_center.get("name") or "").strip()
            if center_name == fallback_center_key:
                center_name = ""
            owner_name = str(scene.get("owner_center_name") or "").strip()
            if owner_name == fallback_center_key:
                owner_name = ""
            placements[fallback_center_key] = {
                "center_key": fallback_center_key,
                "center_label": center_name or owner_name or "未命名业务中心",
                "center_sequence": _int_or(fallback_center.get("sequence"), 999),
                "_released_menu_count": 0,
                "_effective_menu_count": 0,
                "_configured_menu_count": 0,
                "menus": [],
            }
        placement_rows = []
        configured_menu_count_by_center = {}
        for bucket in placements.values():
            bucket["menus"].sort(key=lambda menu: (
                menu["sequence"],
                menu["label"],
                menu["menu_xmlid"],
            ))
            released_menu_count = bucket.pop("_released_menu_count")
            effective_menu_count = bucket.pop("_effective_menu_count")
            configured_menu_count_by_center[bucket["center_key"]] = bucket.pop(
                "_configured_menu_count"
            )
            if not released:
                placement_status = "产品未发布，当前不可启用"
            elif effective_menu_count == released_menu_count and effective_menu_count:
                placement_status = "本企业已启用"
            elif effective_menu_count:
                placement_status = (
                    f"本中心已启用 {effective_menu_count}/{released_menu_count} 个菜单"
                )
            elif not selected:
                placement_status = "所属业务场景已停用"
            elif not choices.get(center_key(bucket["center_key"]), True) and company_selection is not None:
                placement_status = "所属业务中心已停用"
            elif configured_menu_count_by_center[bucket["center_key"]] == 0:
                placement_status = "本中心菜单均已停用"
            else:
                placement_status = "本中心暂无启用菜单"
            placement_rows.append({
                **bucket,
                "released_menu_count": released_menu_count,
                "effective_menu_count": effective_menu_count,
                "effective_enabled": effective_menu_count > 0,
                "status_label": placement_status,
            })
        placement_rows.sort(key=lambda row: (
            row["center_sequence"],
            row["center_key"],
        ))
        effective_enabled = any(
            row["effective_enabled"]
            for row in placement_rows
        )
        placement_center_keys = [
            row["center_key"]
            for row in placement_rows
        ]
        center_choices = [
            choices.get(center_key(center), True)
            for center in placement_center_keys
        ] if company_selection is not None else [True]
        all_menus_disabled = bool(placement_rows) and all(
            configured_menu_count_by_center.get(row["center_key"], 0) == 0
            for row in placement_rows
        )
        if not released:
            status = "已保存启用，产品未发布" if selected else "产品未发布，不可启用"
        elif not selected:
            status = "本企业已停用"
        elif effective_enabled:
            status = "本企业已启用"
        elif center_choices and all(not enabled for enabled in center_choices):
            status = "已配置启用，全部所属业务中心已停用"
        elif all_menus_disabled:
            status = "已配置启用，全部菜单已停用"
        else:
            status = "已配置启用，当前无启用菜单"
        owner_center = str(scene.get("owner_center") or "").strip()
        cross_center = len(placement_rows) > 1 or any(
            center_key != owner_center
            for center_key in placement_center_keys
            if owner_center
        )
        if len(placement_rows) > 1:
            cross_center_label = (
                "场景开关同时影响 "
                f"{len(placement_rows)} 个业务中心："
                + "、".join(row["center_label"] for row in placement_rows)
            )
        elif cross_center:
            cross_center_label = (
                f"已按实际导航归属到 {placement_rows[0]['center_label']}"
                "；场景开关影响该入口"
            )
        else:
            cross_center_label = ""
        rows.append({"scene_key": key, "name": scene.get("name") or key,
                     "enablement_scope": BUSINESS_SCOPE, "product_released": bool(released),
                     "configured_enabled": selected, "effective_enabled": effective_enabled,
                     "placements": placement_rows,
                     "center_keys": placement_center_keys,
                     "cross_center": cross_center,
                     "cross_center_label": cross_center_label,
                     "released_menu_count": sum(
                         row["released_menu_count"]
                         for row in placement_rows
                     ),
                     "status_label": status,
                     "release_label": "已发布" if released else "未发布",
                     "scenario_sequence": scenario_sequence,
                     "actions": actions})
    rows.sort(key=lambda row: (
        row["placements"][0]["center_sequence"] if row["placements"] else 999,
        row["scenario_sequence"],
        row["scene_key"],
    ))
    return rows


def _scenario_locations(location):
    if not isinstance(location, dict):
        return []
    candidates = location.get("scenario_locations")
    if isinstance(candidates, list) and candidates:
        return [row for row in candidates if isinstance(row, dict)]
    if location.get("location") == "scenario":
        return [location]
    return []


def _initialization_authority_row(row, entry, menu_xmlid):
    """Whether a producer-published row belongs to the pre-scene initialization lifecycle.

    Business-scene selection starts after enterprise initialization. Only the
    exact native initialization identity (or the already-supported menu-less
    internal handling action) may cross that boundary. This never creates an
    entry and never accepts a client-declared scope.
    """
    if not isinstance(row, dict) or not isinstance(entry, dict):
        return False
    if entry.get("enablement_scope") != ENTERPRISE_INITIALIZATION_SCOPE:
        return False
    if row.get("allowed") is False or row.get("allowed_operation") == "none":
        return False
    source = str(row.get("source") or "").strip()
    if source not in ENTERPRISE_INITIALIZATION_SOURCES:
        return False
    if source == "scene_internal_action_authority":
        return not row.get("menu_xmlid") and not row.get("menu_id")
    target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
    return bool(
        str(row.get("menu_xmlid") or menu_xmlid or "").strip()
        == str(target.get("menu_xmlid") or "").strip()
        and str(row.get("action_xmlid") or "").strip()
        == str(target.get("action_xmlid") or "").strip()
        and _int_or(row.get("action_id"), 0) > 0
    )


def _int_or(value, default):
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _location_sort_key(location):
    return (
        _int_or(location.get("scenario_sequence"), 10),
        _int_or(location.get("sequence"), 10),
        str(location.get("scenario_key") or ""),
        str(location.get("intent") or ""),
        _int_or(location.get("entry_id"), 0),
    )


def enabled_scenario_locations(location, enabled):
    """Return enabled scenario placements in declared composition order."""
    rows = [
        candidate
        for candidate in _scenario_locations(location)
        if scenario_placement_enabled(location, candidate, enabled)
    ]
    return sorted(rows, key=_location_sort_key)


def scenario_placement_enabled(
    location,
    placement,
    enabled,
    *,
    route_exemption=False,
):
    """Resolve one placement under enterprise scope and optional direct-route exemption."""
    if not isinstance(location, dict) or not isinstance(placement, dict):
        return False
    if not placement.get("scenario_active", True):
        return False
    if not placement.get("company_center_enabled", True):
        return False
    if not placement.get("company_menu_enabled", True):
        return False
    if route_exemption and location.get("direct_platform_exempt"):
        return True
    scenario_key = str(placement.get("scenario_key") or "").strip()
    return bool(scenario_key and enabled.get(scenario_key) is True)


def effective_business_scene_keys(surface, index, enabled):
    business_keys = {
        scene["key"] for scene in surface.get("scenarios") or []
        if scene.get("enablement_scope", BUSINESS_SCOPE) == BUSINESS_SCOPE
    }
    return {
        placement["scenario_key"]
        for location in index.values()
        for placement in enabled_scenario_locations(location, enabled)
        if placement["scenario_key"] in business_keys
    }


def location_business_enabled(location, enabled):
    if not location or location["location"] == "missing":
        return False
    scenario_locations = _scenario_locations(location)
    if scenario_locations:
        if location.get("direct_platform_exempt"):
            return any(
                scenario_placement_enabled(
                    location,
                    candidate,
                    enabled,
                    route_exemption=True,
                )
                for candidate in scenario_locations
            )
        return bool(enabled_scenario_locations(location, enabled))
    if location.get("direct_platform_exempt"):
        return True
    return location["location"] in ("exempt", "horizontal", "platform")


def entry_business_enabled(entry, surface_index, enabled):
    menu = (entry.get("target") or {}).get("menu_xmlid")
    return location_business_enabled(surface_index.get(menu), enabled)


def scenario_center_enablement(surface_index, enabled):
    """Return enabled state for every center with scenario placements."""
    states = {}
    for location in (surface_index or {}).values():
        for candidate in _scenario_locations(location):
            center_key = str(candidate.get("center_key") or "").strip()
            if center_key:
                states.setdefault(center_key, False)
        for candidate in enabled_scenario_locations(location, enabled):
            center_key = str(candidate.get("center_key") or "").strip()
            if not center_key:
                continue
            states[center_key] = True
    return states


def scenario_composition_selection(surface_index, enabled, *, company_id=0, menu_keys=None):
    """Project enabled scenario references for one final menu placement.

    A native menu may be referenced by multiple scenarios. The final navigation
    carries one node per native menu, while the remaining enabled placements are
    retained as diagnostics. Ordering is part of the scenario composition
    declaration, never ORM/query order.
    """
    selected_by_menu = {}
    shared_by_menu = {}
    allowed_menu_keys = set(menu_keys) if menu_keys is not None else None
    for menu_key, location in sorted((surface_index or {}).items()):
        if allowed_menu_keys is not None and menu_key not in allowed_menu_keys:
            continue
        candidates = sorted(_scenario_locations(location), key=_location_sort_key)
        menu_id = int(location.get("menu_id") or 0)
        if menu_id <= 0:
            continue
        enabled_locations = enabled_scenario_locations(location, enabled)
        scoped_locations = [
            candidate
            for candidate in candidates
            if scenario_placement_enabled(
                location,
                candidate,
                enabled,
                route_exemption=True,
            )
        ]
        route_exempted = False
        if enabled_locations:
            selected = dict(enabled_locations[0])
        elif location.get("direct_platform_exempt") and scoped_locations:
            selected = dict(scoped_locations[0])
            route_exempted = True
        elif location.get("direct_platform_exempt") and not candidates:
            selected = {"location": "exempt", "scenario_active": False}
            route_exempted = True
        elif candidates:
            selected = {}
        else:
            continue
        if route_exempted:
            selected["direct_exempt"] = True
            selected["direct_platform_kind"] = str(
                location.get("direct_platform_kind") or ""
            )
        selected["menu_key"] = menu_key
        selected["available_scenario_keys"] = [
            str(candidate.get("scenario_key") or "") for candidate in candidates
        ]
        selected_by_menu[str(menu_id)] = selected
        alternatives = [dict(candidate) for candidate in enabled_locations[1:]]
        if alternatives:
            shared_by_menu[str(menu_id)] = alternatives
    return {
        "authority": "sc.product.scenario.entry + tenant business scenario selection",
        "company_id": int(company_id or 0),
        "center_enablement": scenario_center_enablement(surface_index, enabled),
        "selection_order": "scenario.sequence, entry.sequence, scenario_key, intent, entry.id",
        "selected_by_menu": selected_by_menu,
        "shared_by_menu": shared_by_menu,
    }


def filter_business_authority(authority, *, surface_index, enabled, entries, menu_xmlids_by_id,
                              menu_xmlids_by_action=None, company_id=0):
    """Only remove existing authority; never manufacture allowed routes.

    Legacy aliases resolve through their menu binding, never textual key equality.
    Missing bindings fail closed, including bare actions without an authorized
    menu carrier. Only the explicit initialization lifecycle exception below is
    menu-less. The caller supplies current native menu identities.
    """
    # Native membership is used only to restrict rows already published by P0.
    # A bare action shared by multiple delivery surfaces remains usable through
    # any enabled surface; an explicit menu/legacy route retains its own scope.
    action_menus = menu_xmlids_by_action or {}
    authority_menu_keys = set()
    published_menu_pairs = set()
    for bucket in AUTHORITY_BUCKETS:
        for row in authority.get(bucket) or []:
            menu = row.get("menu_xmlid") or menu_xmlids_by_id.get(row.get("menu_id"))
            if menu:
                authority_menu_keys.add(menu)
            elif row.get("action_id"):
                authority_menu_keys.update(action_menus.get(row["action_id"], ()))
            if menu and row.get("action_id") and row.get("allowed") is not False:
                published_menu_pairs.add((row["action_id"], menu))
    result = deepcopy(authority)
    result["scenario_composition"] = scenario_composition_selection(
        surface_index,
        enabled,
        company_id=company_id,
        menu_keys=authority_menu_keys,
    )
    entry_by_key = {entry["code"]: entry for entry in entries if entry.get("code")}
    initialization_entry_by_menu = {}
    for entry in entries:
        if entry.get("enablement_scope") != ENTERPRISE_INITIALIZATION_SCOPE:
            continue
        target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
        if menu_xmlid:
            initialization_entry_by_menu[menu_xmlid] = entry
    denied = result.setdefault("denied_actions", [])
    for bucket in AUTHORITY_BUCKETS:
        kept = []
        for row in result.get(bucket) or []:
            menu = row.get("menu_xmlid") or menu_xmlids_by_id.get(row.get("menu_id"))
            location = surface_index.get(menu)
            legacy = entry_by_key.get(row.get("scene_key"))
            initialization_entry = initialization_entry_by_menu.get(menu) or legacy
            # Initialization precedes business-scene enablement. Preserve only
            # producer-published rows with the exact initialization identity;
            # resolving the legacy scene's menu must not make either the native
            # admin entry or internal handling action look like an unselected
            # business page.
            if _initialization_authority_row(row, initialization_entry, menu):
                kept.append(row)
                continue
            target = legacy.get("target") if isinstance(legacy, dict) and isinstance(legacy.get("target"), dict) else {}
            if (
                row.get("source") == "scene_internal_action_authority"
                and legacy is not None
                and not menu
                and not row.get("menu_id")
                and str(target.get("action_xmlid") or "").strip()
                and not str(target.get("menu_xmlid") or "").strip()
                and str(target.get("action_xmlid") or "").strip() == str(row.get("action_xmlid") or "").strip()
            ):
                kept.append(row)
                continue
            if not location and legacy and not menu and not row.get("menu_id"):
                location = surface_index.get((legacy.get("target") or {}).get("menu_xmlid"))
            allowed = location_business_enabled(location, enabled)
            if not location and legacy is None and not row.get("scene_key") and not menu and not row.get("menu_id"):
                locations = [surface_index[xmlid] for xmlid in action_menus.get(row.get("action_id"), ())
                             if xmlid in surface_index and (row.get("action_id"), xmlid) in published_menu_pairs]
                if locations:
                    allowed = any(location_business_enabled(item, enabled) for item in locations)
            if bucket == "menu_containers" and location and location["location"] == "container" and not row.get("action_id"):
                allowed = True
            if allowed:
                kept.append(row)
            else:
                denied.append({**row, "route_kind": "DENIED", "allowed_operation": "none",
                               "reason_code": ("BUSINESS_SCENARIO_CONFIGURATION_MISSING"
                                               if not location or location["location"] == "missing"
                                               else "BUSINESS_SCENARIO_NOT_ENABLED")})
        result[bucket] = kept
    return result
