# -*- coding: utf-8 -*-
"""Pure scenario-surface navigation projection (P1, smart_construction_core).

Regroups already-authorized navigation leaves into the scenario product surface.
It deliberately does NOT resolve menus/actions, grant authority, expand ACL, or
fabricate routes: every leaf identity (menu_id / action_id / action_xmlid /
model / view_modes / route) is supplied by the authorized canonical-navigation +
route-authority delivery and is only re-attached under its declared
scenario/intent. Invalid surface data returns an explicit error contract so the
caller can fall back to the legacy navigation instead of emitting a broken tree.
"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable

from odoo.addons.smart_core.core.navigation_identity import (
    WORKBENCH_GROUP_KEY,
    WORKSPACE_SCENE_KEY as WORKSPACE_HOME_SCENE_KEY,
)
from odoo.addons.smart_core.delivery.product_center_policy import (
    stable_center_key as stable_published_center_key,
)
from .product_menu_source import center_identity, stable_center_key


SURFACE_PATH = Path(__file__).resolve().parents[1] / "data" / "scenario_product_surface.json"
SCHEMA = "construction.scenario_product_surface.v2"
DIRECT_PLATFORM_DECLARATIONS = tuple(
    {
        "menu_xmlid": str(row.get("menu_xmlid") or "").strip(),
        "kind": str(row.get("kind") or "").strip(),
    }
    for row in json.loads(SURFACE_PATH.read_text(encoding="utf-8")).get(
        "direct_platform_pages",
        [],
    )
    if isinstance(row, dict)
)
INTENT_ORDER = ("handle", "view", "approve", "report", "master_data")
INTENT_LABELS = {
    "handle": "办理",
    "view": "查看",
    "approve": "审批",
    "report": "报表",
    "master_data": "基础信息维护",
}
WORKSPACE_HOME_MENU_XMLIDS = {
    "scene.contract.workspace_home",
    "smart_construction_core.menu_sc_workspace_home",
}


def load_surface(path: Path | str = SURFACE_PATH) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ValueError(f"invalid scenario product surface schema: {data.get('schema')!r}")
    return data


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int_or(value: Any, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _first_declared(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return default


def _scenario_location_sort_key(location: dict[str, Any]):
    return (
        _int_or(location.get("scenario_sequence"), 10),
        _int_or(location.get("sequence"), 10),
        _text(location.get("scenario_key")),
        _text(location.get("intent")),
        _int_or(location.get("entry_id"), 0),
    )


def build_menu_assignments(
    surface: dict[str, Any],
    *,
    parent_by_menu: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Return every declared placement for each native menu identity.

    One menu may be referenced by multiple scenarios. Repeating the same menu
    inside one scenario or mixing it between a direct surface and a scenario is
    ambiguous and rejected. The returned rows are composition references only;
    they never author native menu/action facts.
    """
    assignments: dict[str, list[dict[str, Any]]] = {}

    def claim(menu_xmlid: str, location: str, **meta: Any) -> None:
        key = _text(menu_xmlid)
        if not key:
            raise ValueError("empty menu_xmlid in scenario product surface")
        row = {
            "location": location,
            "scenario_key": _text(meta.get("scenario_key")),
            "scenario_name": _text(meta.get("scenario_name")),
            "scenario_active": bool(meta.get("scenario_active", True)),
            "scenario_sequence": _int_or(meta.get("scenario_sequence"), 10),
            "intent": _text(meta.get("intent")),
            "sequence": _int_or(meta.get("sequence"), 10),
            "entry_id": _int_or(meta.get("entry_id"), 0),
            "menu_id": _int_or(meta.get("menu_id"), 0),
            "center_key": _text(meta.get("center_key")),
            "center_name": _text(meta.get("center_name")),
            "center_sequence": _int_or(meta.get("center_sequence"), 10),
            "source_db": _text(meta.get("source_db")),
        }
        existing = assignments.setdefault(key, [])
        if location != "scenario":
            if existing:
                raise ValueError(f"duplicate menu assignment in scenario product surface: {key}")
        else:
            same_scenario = any(
                item.get("location") == "scenario"
                and item.get("scenario_key") == row["scenario_key"]
                for item in existing
            )
            if same_scenario or any(item.get("location") != "scenario" for item in existing):
                raise ValueError(f"duplicate menu assignment in scenario product surface: {key}")
        existing.append(row)

    scenario_keys: set[str] = set()
    for scenario in surface.get("scenarios", []) or []:
        if not isinstance(scenario, dict) or not isinstance(scenario.get("key"), str):
            raise ValueError("scenario key must be a nonempty string")
        scenario_key = _text(scenario.get("key"))
        if not scenario_key:
            raise ValueError("empty scenario key in scenario product surface")
        if scenario_key in scenario_keys:
            raise ValueError(f"duplicate scenario key in scenario product surface: {scenario_key}")
        scenario_keys.add(scenario_key)
        scenario_name = _text(scenario.get("name") or scenario_key)
        scenario_sequence = _int_or(scenario.get("sequence"), 10)
        bindings = scenario.get("bindings")
        if isinstance(bindings, list) and bindings:
            for binding in bindings:
                if not isinstance(binding, dict):
                    raise ValueError("scenario binding must be an object")
                claim(
                    binding.get("menu_key"),
                    "scenario",
                    scenario_key=scenario_key,
                    scenario_name=scenario_name,
                    scenario_active=scenario.get("active", True),
                    scenario_sequence=scenario_sequence,
                    intent=binding.get("intent"),
                    sequence=binding.get("sequence"),
                    entry_id=binding.get("entry_id"),
                    menu_id=binding.get("menu_id"),
                    center_key=binding.get("center_key"),
                    center_name=binding.get("center_name"),
                    center_sequence=binding.get("center_sequence"),
                    source_db=_first_declared(
                        binding.get("source_db"),
                        scenario.get("source_db"),
                        default="",
                    ),
                )
            continue
        for intent, menus in (scenario.get("intents") or {}).items():
            for menu in menus or []:
                claim(
                    menu,
                    "scenario",
                    scenario_key=scenario_key,
                    scenario_name=scenario_name,
                    scenario_active=scenario.get("active", True),
                    scenario_sequence=scenario_sequence,
                    intent=intent,
                )
    return assignments


def build_menu_index(
    surface: dict[str, Any],
    *,
    parent_by_menu: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return one deterministic representative plus every scenario placement."""
    assignments = build_menu_assignments(surface, parent_by_menu=parent_by_menu)
    index: dict[str, dict[str, Any]] = {}
    for menu_key, rows in assignments.items():
        locations = sorted(rows, key=_scenario_location_sort_key)
        representative = dict(locations[0])
        representative["scenario_locations"] = [dict(row) for row in locations]
        index[menu_key] = representative
    return index


def resolve_native_parent_by_menu(env, surface: dict[str, Any]) -> dict[str, str]:
    """Resolve each horizontal/platform menu's native parent xmlid from the menu tree."""
    mapping: dict[str, str] = {}
    if env is None:
        return mapping
    try:
        for section in ("horizontal_work_center", "platform_support"):
            root_xmlid = _text((surface.get(section) or {}).get("root_menu_xmlid"))
            if not root_xmlid:
                continue
            try:
                root = env.ref(root_xmlid, raise_if_not_found=False)
            except Exception:
                continue
            if not root:
                continue
            for child in getattr(root, "child_id", []) or []:
                try:
                    ext = child.get_external_id().get(child.id)
                    child_xmlid = _text(ext) if ext else ""
                except Exception:
                    child_xmlid = ""
                if child_xmlid:
                    mapping[child_xmlid] = root_xmlid
    except Exception:
        return {}
    return mapping


def _group_leaves(
    leaves: Iterable[dict[str, Any]],
    index: dict[str, dict[str, str]],
) -> tuple[dict[str, Any], list[str]]:
    by_menu: dict[str, list[dict[str, Any]]] = {}
    unmapped: list[str] = []
    for leaf in leaves:
        if not isinstance(leaf, dict):
            continue
        menu_xmlid = _text(leaf.get("menu_xmlid") or leaf.get("xmlid"))
        if not menu_xmlid:
            continue
        meta = index.get(menu_xmlid)
        if not meta:
            unmapped.append(menu_xmlid)
            continue
        by_menu.setdefault(menu_xmlid, []).append(dict(leaf))
    return by_menu, unmapped


def project_scenario_navigation(
    *,
    surface: dict[str, Any] | None = None,
    authorized_leaves: Iterable[dict[str, Any]],
    include_platform: bool = False,
) -> dict[str, Any]:
    """Project authorized leaves into domain -> scenario -> intent -> entries.

    `authorized_leaves` are the already-filtered navigation leaves supplied by
    the canonical-navigation + route-authority delivery. Only leaves whose
    menu_xmlid is declared in the surface are regrouped; unmapped leaves remain
    in the legacy navigation and are reported in diagnostics.
    """
    try:
        source = surface if surface is not None else load_surface()
        if _text(source.get("schema")) != SCHEMA:
            raise ValueError(f"invalid scenario product surface schema: {source.get('schema')!r}")
        leaves = list(authorized_leaves)
        parent_by_menu = {
            _text(leaf.get("menu_xmlid")): _text(leaf.get("parent_menu_xmlid"))
            for leaf in leaves
            if isinstance(leaf, dict) and _text(leaf.get("menu_xmlid"))
        }
        index = build_menu_index(source, parent_by_menu=parent_by_menu)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "error_code": "SURFACE_INVALID",
            "message": _text(exc),
            "tree": None,
        }

    authorized_leaves = leaves
    by_menu, unmapped = _group_leaves(authorized_leaves, index)
    # Native configuration workspaces have their own authorized action
    # declaration and lifecycle, independent of the released business catalogue.
    native_platform = [dict(leaf) for leaf in authorized_leaves
                       if isinstance(leaf, dict)
                       and _text(leaf.get("menu_xmlid")) not in index
                       and leaf.get("delivery_bucket") == "delivery_business_config"
                       and (leaf.get("entry_target") or {}).get("delivery_scope") == "configuration"]
    native_platform_keys = {leaf["menu_xmlid"] for leaf in native_platform}
    unmapped = [key for key in unmapped if key not in native_platform_keys]

    scenario_rows: dict[str, dict[str, Any]] = {
        _text(s.get("key")): s for s in (source.get("scenarios") or []) if _text(s.get("key"))
    }

    centers: dict[str, dict[str, Any]] = {}
    for key, scenario in scenario_rows.items():
        by_center: dict[str, dict[str, Any]] = {}
        for intent in INTENT_ORDER:
            for menu in (scenario.get("intents") or {}).get(intent, []) or []:
                for leaf in by_menu.get(_text(menu), []):
                    center_key = _text(leaf.get("policy_center_key")) or "system.entry"
                    center = by_center.setdefault(center_key, {
                        "key": center_key,
                        "name": _text(leaf.get("policy_center_label")) or "系统入口",
                        "sequence": _int_or(leaf.get("policy_center_sequence"), 900),
                        "scenario": {
                            "key": key,
                            "name": _text(scenario.get("name") or key),
                            "type": _text(scenario.get("type")),
                            "sequence": _int_or(scenario.get("sequence"), 10),
                            "intents": {},
                        },
                    })
                    center["scenario"]["intents"].setdefault(intent, []).append(leaf)
        for center_key, center in by_center.items():
            target_center = centers.setdefault(center_key, {
                "key": center_key,
                "name": center["name"],
                "sequence": center["sequence"],
                "scenarios": {},
            })
            scenario_node = target_center["scenarios"].setdefault(
                key,
                {
                    "key": key,
                    "name": _text(scenario.get("name") or key),
                    "type": _text(scenario.get("type")),
                    "sequence": _int_or(scenario.get("sequence"), 10),
                    "intents": [],
                },
            )
            scenario_node["intents"] = [
                {
                    "intent": intent,
                    "label": INTENT_LABELS.get(intent, intent),
                    "entries": center["scenario"]["intents"][intent],
                }
                for intent in INTENT_ORDER
                if center["scenario"]["intents"].get(intent)
            ]
    center_rows = []
    for center in sorted(centers.values(), key=lambda item: (item["sequence"], item["key"])):
        center_rows.append({
            "key": center["key"],
            "name": center["name"],
            "scenarios": [
                center["scenarios"][key]
                for key in sorted(
                    center["scenarios"],
                    key=lambda key: (
                        _int_or(center["scenarios"][key].get("sequence"), 10),
                        key,
                    ),
                )
            ],
        })

    platform = list(native_platform)
    product_configuration = center_identity(
        "construction.center.product_configuration"
    ) or {}

    grouped_menu_count = sum(len(v) for v in by_menu.values()) + len(native_platform)
    return {
        "ok": True,
        "tree": {
            "centers": center_rows,
            "platform": platform if include_platform else [],
            "platform_label": _text(product_configuration.get("name")),
        },
        "diagnostics": {
            "authorized_leaf_count": sum(1 for leaf in authorized_leaves if isinstance(leaf, dict) and _text(leaf.get("menu_xmlid") or leaf.get("xmlid"))),
            "grouped_menu_count": grouped_menu_count,
            "grouped_leaf_count": grouped_menu_count,
            "unmapped_menu_xmlids": unmapped,
            "unmapped_count": len(unmapped),
            "center_count": len(center_rows),
            "scenario_count": sum(len(c["scenarios"]) for c in center_rows),
            "intent_count": sum(len(s["intents"]) for c in center_rows for s in c["scenarios"]),
        },
    }


def _route_authority_by_pair(route_authority: dict[str, Any] | None) -> dict[tuple[int, int], dict[str, Any]]:
    authority = route_authority if isinstance(route_authority, dict) else {}
    by_pair: dict[tuple[int, int], dict[str, Any]] = {}
    for bucket in ("primary_actions", "role_home_actions", "contextual_actions", "admin_actions"):
        for entry in authority.get(bucket) or []:
            if not isinstance(entry, dict):
                continue
            try:
                pair = (int(entry.get("menu_id") or 0), int(entry.get("action_id") or 0))
            except (TypeError, ValueError):
                pair = (0, 0)
            if pair[0] > 0 and pair[1] > 0:
                by_pair[pair] = entry
    return by_pair


def flatten_authorized_nav_leaves(
    nav: Iterable[dict[str, Any]],
    route_authority: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Flatten the final authorized canonical-navigation tree into leaf rows.

    The projection never resolves or authorizes anything; it only re-attaches
    the leaf identity already emitted by the navigation delivery. ``action_xmlid``
    is recovered from the route-authority pair so the projection preserves the
    original XML identity without consulting the ORM.
    """
    authority_by_pair = _route_authority_by_pair(route_authority)
    leaves: list[dict[str, Any]] = []

    def walk(
        nodes: Iterable[dict[str, Any]],
        parent_menu_xmlid: str = "",
        parent_group_key: str = "",
        parent_group_label: str = "",
        parent_center_key: str = "",
        parent_center_label: str = "",
        parent_center_sequence: int = 0,
        center_menu_id: int = 0,
        depth: int = 0,
    ) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
            carrier = node.get("canonical_navigation") if isinstance(node.get("canonical_navigation"), dict) else {}
            try:
                menu_id = int(node.get("menu_id") or meta.get("menu_id") or carrier.get("menu_id") or 0)
                action_id = int(node.get("action_id") or meta.get("action_id") or carrier.get("action_id") or 0)
            except (TypeError, ValueError):
                menu_id, action_id = 0, 0
            children = node.get("children") or []
            route = _text(carrier.get("route") or node.get("route") or meta.get("route"))
            entry = authority_by_pair.get((menu_id, action_id), {})
            menu_xmlid = _text(node.get("menu_xmlid") or node.get("xmlid") or meta.get("menu_xmlid") or entry.get("menu_xmlid"))
            label = _text(node.get("label") or node.get("name") or carrier.get("label"))
            group_label = _text(
                node.get("policy_group_label")
                or node.get("group_label")
                or meta.get("policy_group_label")
                or meta.get("group_label")
            )
            group_key = _text(
                node.get("policy_group_key")
                or node.get("group_key")
                or meta.get("policy_group_key")
                or meta.get("group_key")
                or parent_group_key
            )
            center_key = _text(
                node.get("policy_center_key")
                or node.get("center_key")
                or meta.get("policy_center_key")
                or meta.get("center_key")
                or parent_center_key
            )
            center_label = _text(
                node.get("policy_center_label")
                or node.get("center_label")
                or meta.get("policy_center_label")
                or meta.get("center_label")
                or parent_center_label
            )
            try:
                center_sequence = int(_first_declared(
                    node.get("policy_center_sequence"),
                    node.get("center_sequence"),
                    meta.get("policy_center_sequence"),
                    meta.get("center_sequence"),
                    parent_center_sequence,
                    default=0,
                ))
            except (TypeError, ValueError):
                center_sequence = parent_center_sequence
            # The center is the delivery tree's direct child of the business
            # root (depth 1). Its stable identity is the native center menu id
            # carried on the group node, never the editable display name.
            native_center_id = 0
            try:
                native_center_id = int(
                    carrier.get("menu_id")
                    or node.get("config_menu_id")
                    or meta.get("config_menu_id")
                    or 0
                )
            except (TypeError, ValueError):
                native_center_id = 0
            if depth == 1:
                group_label = group_label or label
                # Always rebase to this center node (even to zero), so a
                # sibling whose native id is missing never inherits the
                # previous sibling's center.
                center_menu_id = native_center_id
                center_key = center_key or group_key
                center_label = center_label or group_label
            effective_group_label = group_label or parent_group_label
            # A routed directory is still a parent, not an executable leaf.
            # Reattaching it below its own center duplicates the native menu
            # identity. Actionless scene leaves retain their declared routes.
            if menu_id > 0 and (action_id > 0 or (route and not children)):
                leaf_parent = _text(node.get("parent_menu_xmlid") or meta.get("parent_menu_xmlid")) or parent_menu_xmlid
                leaves.append({
                    "menu_xmlid": menu_xmlid,
                    "menu_id": menu_id,
                    "action_id": action_id,
                    "action_xmlid": _text(entry.get("action_xmlid")),
                    "model": _text(node.get("model") or meta.get("model") or entry.get("model")),
                    "view_modes": node.get("view_modes") or meta.get("view_modes") or entry.get("view_modes") or [],
                    "sequence": int(_first_declared(
                        node.get("sequence"),
                        meta.get("sequence"),
                        default=1000,
                    )),
                    "route": route,
                    "label": label,
                    "delivery_bucket": _text(node.get("delivery_bucket") or meta.get("delivery_bucket")),
                    "entry_target": node.get("entry_target") or {},
                    "parent_menu_xmlid": leaf_parent,
                    "policy_group_key": group_key,
                    "policy_group_label": effective_group_label,
                    "policy_center_key": center_key,
                    "policy_center_label": center_label,
                    "policy_center_sequence": center_sequence,
                    "center_menu_id": center_menu_id,
                })
            if children:
                walk(
                    children,
                    menu_xmlid,
                    group_key,
                    effective_group_label,
                    center_key,
                    center_label,
                    center_sequence,
                    center_menu_id,
                    depth + 1,
                )

    walk(nav or [])
    return leaves


def project_authorized_nav(
    *,
    nav: Iterable[dict[str, Any]],
    route_authority: dict[str, Any] | None = None,
    surface: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convenience: flatten the authorized nav and project the scenario surface."""
    leaves = flatten_authorized_nav_leaves(nav, route_authority=route_authority)
    return project_scenario_navigation(
        surface=surface,
        authorized_leaves=leaves,
        # Leaves are already native-authorized; regrouping must not discard
        # tenant configuration entries just because no business scene is enabled.
        include_platform=True,
    )


BUSINESS_ROOT_XMLID = "smart_construction_core.menu_sc_root"
SCENARIO_INTENT_LABELS = {
    "handle": "办理",
    "view": "查看",
    "approve": "审批",
    "report": "报表",
    "master_data": "基础信息维护",
}


def _menu_external_id(env, menu) -> str:
    try:
        external = menu.get_external_id().get(menu.id)
        return _text(external)
    except Exception:
        return ""


def _menu_external_ids(menus) -> dict[int, str]:
    """Use Odoo's native XMLID choice, including authoritative empty values."""
    if not menus:
        return {}
    try:
        native = menus.get_external_id()
        return {menu.id: _text(native.get(menu.id)) for menu in menus}
    except Exception:
        # Leave failed metadata unresolved so callers retain singleton fallback.
        return {}


def legacy_native_center_seed(env, menu) -> dict[str, Any]:
    """Read the current native center once for migration/seed initialization."""
    if env is None:
        return {}
    current = menu
    center = None
    for _ in range(32):
        parent = current.parent_id
        if not parent:
            break
        if _menu_external_id(env, parent) == BUSINESS_ROOT_XMLID:
            center = current
            break
        current = parent
    if center is None:
        candidate = getattr(menu, "sc_product_center_id", None)
        if (
            candidate
            and candidate.parent_id
            and _menu_external_id(env, candidate.parent_id) == BUSINESS_ROOT_XMLID
        ):
            center = candidate
    if center is None:
        return {
            "center_key": "system.entry",
            "center_name": "系统入口",
            "center_sequence": 900,
        }
    center_xmlid = _menu_external_id(env, center)
    identity = center_identity(center_xmlid) or center_identity(_text(center.name))
    stable_key = (
        _text(identity.get("stable_key"))
        if identity
        else stable_center_key(center_xmlid) or f"center:{center.id}"
    )
    return {
        "center_key": stable_key,
        "center_name": _text(identity.get("name") if identity else center.name) or stable_key,
        "center_sequence": _int_or(
            identity.get("sequence") if identity else center.sequence,
            10,
        ),
    }


def load_maintained_runtime_surface(env):
    """Read maintained scenario facts; files are never a runtime fallback.

    Archived bindings remain present so authorization cannot mistake them for
    an exemption. Native IDs cover menus without an external identifier.
    """
    if env is None:
        raise ValueError("scenario runtime requires an Odoo environment")
    from .scenario_product_declarations import SCENARIO_ENABLEMENT_SCOPE_BY_KEY
    scenarios = env["sc.product.scenario"].sudo().with_context(active_test=False).search([])
    menu_xmlids = _menu_external_ids(scenarios.mapped("entry_ids.menu_id"))
    source_db = _text(getattr(getattr(env, "cr", None), "dbname", ""))
    rows = []
    centers: dict[str, dict[str, Any]] = {}
    for scenario in scenarios:
        intents = {}
        bindings = []
        for entry in scenario.entry_ids:
            menu = entry.menu_id
            xmlid = menu_xmlids[menu.id] if menu.id in menu_xmlids else _menu_external_id(env, menu)
            key = xmlid or f"menu:{menu.id}"
            intents.setdefault(entry.intent, []).append(key)
            center_key = _text(getattr(entry, "center_key", ""))
            center_name = _text(getattr(entry, "center_name", ""))
            center_sequence = _int_or(getattr(entry, "center_sequence", 10), 10)
            if not center_key and hasattr(menu, "parent_id"):
                center = legacy_native_center_seed(env, menu)
                center_key = _text(center.get("center_key"))
                center_name = _text(center.get("center_name"))
                center_sequence = _int_or(center.get("center_sequence"), 10)
            bindings.append({
                "entry_id": int(getattr(entry, "id", 0) or 0),
                "menu_id": menu.id,
                "menu_key": key,
                "sequence": entry.sequence,
                "intent": entry.intent,
                "center_key": center_key,
                "center_name": center_name,
                "center_sequence": center_sequence,
                "source_db": source_db,
            })
            if center_key:
                center = centers.setdefault(center_key, {
                    "key": center_key,
                    "name": center_name or center_key,
                    "sequence": center_sequence,
                    "scenarios": [],
                })
                if scenario.code not in center["scenarios"]:
                    center["scenarios"].append(scenario.code)
        row = {
            "key": scenario.code,
            "name": scenario.name,
            "active": bool(scenario.active),
            "sequence": scenario.sequence,
            "intents": intents,
            "bindings": bindings,
        }
        if scenario.code in SCENARIO_ENABLEMENT_SCOPE_BY_KEY:
            row["enablement_scope"] = SCENARIO_ENABLEMENT_SCOPE_BY_KEY[scenario.code]
        rows.append(row)
    rows = [row for row in rows if row["bindings"]]
    direct_declarations = DIRECT_PLATFORM_DECLARATIONS
    if not direct_declarations:
        raise ValueError("scenario product surface requires direct_platform_pages")
    direct_platform_pages = []
    ref = getattr(env, "ref", None)
    if not callable(ref):
        ref = None
    for declaration in direct_declarations:
        if ref is None:
            break
        xmlid = declaration["menu_xmlid"]
        menu = ref(xmlid, raise_if_not_found=False)
        if not menu or str(getattr(menu, "_name", "")) != "ir.ui.menu":
            continue
        center = legacy_native_center_seed(env, menu)
        direct_platform_pages.append({
            "menu_xmlid": xmlid,
            "menu_id": int(menu.id),
            "kind": declaration["kind"],
            **center,
            "source_db": source_db,
        })
    return {
        "schema": SCHEMA,
        "centers": sorted(
            centers.values(),
            key=lambda item: (item["sequence"], item["key"]),
        ),
        "scenarios": rows,
        "direct_platform_pages": direct_platform_pages,
        "source_db": source_db,
        "runtime_scope": "maintained_draft",
    }


def load_published_runtime_surface(
    env,
    *,
    product_key: str = "construction.standard",
) -> dict[str, Any] | None:
    """Return composition fixed by the active released product snapshot."""
    if env is None:
        return None
    from .scenario_product_declarations import SCENARIO_ENABLEMENT_SCOPE_BY_KEY
    empty = {
        "schema": SCHEMA,
        "centers": [],
        "scenarios": [],
        "runtime_scope": "published_release_without_composition",
    }
    registry_models = getattr(getattr(env, "registry", None), "models", {})
    if "sc.edition.release.snapshot" not in registry_models:
        return None
    try:
        from odoo.addons.smart_core.delivery.product_policy_service import (
            ProductPolicyService,
        )

        policy_service = ProductPolicyService(env)
        policy = policy_service.get_published_policy(
            product_key=_text(product_key),
            require_current_schema=False,
        )
    except Exception:
        return empty
    if policy is None:
        return empty
    if not isinstance(policy, dict):
        return empty
    composition = policy.get("business_scene_composition")
    if (
        not isinstance(composition, dict)
        or not isinstance(composition.get("centers"), list)
        or not isinstance(composition.get("scenarios"), list)
    ):
        return empty
    if _text(composition.get("schema")) != SCHEMA:
        return empty
    published = deepcopy(composition)
    for scenario in published.get("scenarios") or []:
        if not isinstance(scenario, dict):
            continue
        scene_key = _text(scenario.get("key"))
        if scene_key in SCENARIO_ENABLEMENT_SCOPE_BY_KEY:
            scenario["enablement_scope"] = SCENARIO_ENABLEMENT_SCOPE_BY_KEY[scene_key]
    published["runtime_scope"] = "published_release"
    return published


def load_runtime_surface(env):
    """Read the published composition; never expose draft scenes at runtime."""
    published = load_published_runtime_surface(env)
    return published if published is not None else load_maintained_runtime_surface(env)


def _execution_database(env) -> str:
    return _text(getattr(getattr(env, "cr", None), "dbname", ""))


def _resolved_scenario_menu_id(
    env,
    menu_key: str,
    location: dict[str, Any],
    surface: dict[str, Any],
    resolved_xmlids=None,
) -> int:
    """Resolve one scenario reference to the menu ID used by the current DB."""
    reference = _text(menu_key)
    source_db = _text(location.get("source_db") or surface.get("source_db"))
    execution_db = _execution_database(env)
    if reference.startswith("menu:"):
        if execution_db and source_db != execution_db:
            return 0
        return _int_or(reference.split(":", 1)[1], 0)
    if "." in reference:
        if resolved_xmlids is not None:
            return resolved_xmlids.get(reference, 0)
        ref = getattr(env, "ref", None)
        if callable(ref):
            try:
                menu = ref(reference, raise_if_not_found=False)
            except Exception:
                menu = None
            return int(getattr(menu, "id", 0) or 0)
    return _int_or(location.get("menu_id"), 0)


def _native_xmlid_ids(env, references):
    """Resolve native identities with one existence query per model.

    This is env.ref's XMLID lookup and existence check, without repeating that
    query per scene location. ACL and company qualification stay downstream;
    no result survives this projection call.
    """
    if not references:
        return {}
    resolved, by_model = {}, {}
    data = env["ir.model.data"]
    for reference in set(references):
        try:
            model, record_id = data._xmlid_to_res_model_res_id(reference, raise_if_not_found=False)
        except Exception:
            continue
        if model and record_id:
            resolved[reference] = (model, record_id)
            by_model.setdefault(model, set()).add(record_id)
    existing = {}
    for model, record_ids in by_model.items():
        try:
            existing[model] = set(env[model].browse(sorted(record_ids)).exists().ids)
        except Exception:
            existing[model] = set()
    return {reference: record_id for reference, (model, record_id) in resolved.items()
            if record_id in existing[model]}


def _resolved_menu_index(env, surface: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Normalize declared menu references to execution-database identities.

    XMLIDs are stable across databases and resolve through ``env.ref``. Numeric
    identities are executable only when their declared source is the current
    database; a coincident number in a foreign database is not a mapping.
    """
    index: dict[str, dict[str, Any]] = {}
    declared_index = build_menu_index(surface)
    resolved_xmlids = _native_xmlid_ids(
        env, [_text(key) for key in declared_index if "." in _text(key) and not _text(key).startswith("menu:")],
    ) if env is not None else None
    for menu_key, location in declared_index.items():
        numeric_reference = _text(menu_key).startswith("menu:")
        declared_locations = _scenario_locations(location)
        resolved_locations = []
        for declared_location in declared_locations:
            menu_id = _resolved_scenario_menu_id(
                env,
                menu_key,
                declared_location,
                surface,
                resolved_xmlids,
            )
            if menu_id <= 0:
                continue
            resolved_locations.append({
                **deepcopy(declared_location),
                "menu_id": menu_id,
            })

        menu_id = _resolved_scenario_menu_id(env, menu_key, location, surface, resolved_xmlids)
        if menu_id <= 0 and resolved_locations:
            menu_id = int(resolved_locations[0]["menu_id"])
        if numeric_reference and menu_id <= 0:
            continue
        if numeric_reference and declared_locations and not resolved_locations:
            continue

        resolved = {
            **deepcopy(location),
            "menu_id": menu_id,
        }
        if resolved_locations:
            resolved["scenario_locations"] = resolved_locations
            resolved.update({
                key: value
                for key, value in resolved_locations[0].items()
                if key != "menu_id"
            })
        index[menu_key] = resolved
    return index


def runtime_menu_scope(env, surface=None):
    """Index all native menus as bound, explicitly exempt, or missing.

    This is a projection of persisted facts, not a second editable registry.
    The index and ID/action maps share the same current native identities.
    """
    surface = load_runtime_surface(env) if surface is None else surface
    direct_platform_kinds = {
        _text(row.get("menu_xmlid")): _text(row.get("kind"))
        for row in DIRECT_PLATFORM_DECLARATIONS
        if _text(row.get("menu_xmlid"))
    }
    direct_platform_kinds.update({
        _text(row.get("menu_xmlid")): _text(row.get("kind"))
        for row in surface.get("direct_platform_pages") or []
        if isinstance(row, dict) and _text(row.get("menu_xmlid"))
    })
    index = _resolved_menu_index(env, surface)
    declared_keys_by_menu_id: dict[int, list[str]] = {}
    for menu_key, location in index.items():
        menu_id = _int_or(location.get("menu_id"), 0)
        if menu_id > 0:
            declared_keys_by_menu_id.setdefault(menu_id, []).append(menu_key)
    by_id, by_action = {}, {}
    # The scene-fact index must cover every native menu, not just the menus the
    # current principal may see. Odoo filters ir.ui.menu search by the caller's
    # menu groups even under sudo unless the full-list context is set, so a
    # role that cannot yet see a configuration menu would silently drop it from
    # this index and then misclassify its route as BUSINESS_SCENARIO_CONFIGURATION_MISSING.
    menus = env["ir.ui.menu"].sudo().with_context(
        **{"ir.ui.menu.full_list": True}
    ).search([])
    menu_xmlids = _menu_external_ids(menus)
    for menu in menus:
        xmlid = menu_xmlids[menu.id] if menu.id in menu_xmlids else _menu_external_id(env, menu)
        key = xmlid or f"menu:{menu.id}"
        by_id[menu.id] = key
        if menu.action:
            by_action.setdefault(menu.action.id, []).append(key)
        declared_keys = (
            [key] if key in index else declared_keys_by_menu_id.get(menu.id, [])
        )
        if not declared_keys:
            direct_platform_exempt = bool(
                menu.sc_scenario_exempt and key in direct_platform_kinds
            )
            index[key] = {
                "location": (
                    "exempt"
                    if menu.sc_scenario_exempt
                    else "container"
                    if not menu.action and menu.child_id
                    else "missing"
                ),
                "scenario_key": "",
                "scenario_name": "",
                "scenario_locations": [],
                "menu_id": menu.id,
                "direct_platform_exempt": direct_platform_exempt,
                "direct_platform_kind": (
                    direct_platform_kinds.get(key, "")
                    if direct_platform_exempt
                    else ""
                ),
            }
            continue
        for declared_key in declared_keys:
            location = index.pop(declared_key)
            location["menu_id"] = menu.id
            location["direct_platform_exempt"] = bool(
                menu.sc_scenario_exempt and xmlid in direct_platform_kinds
            )
            location["direct_platform_kind"] = (
                direct_platform_kinds.get(xmlid, "")
                if location["direct_platform_exempt"]
                else ""
            )
            for scenario_location in location.get("scenario_locations") or []:
                scenario_location["menu_id"] = menu.id
            existing = index.get(key)
            if not existing or existing.get("location") != "scenario":
                index[key] = location
                continue
            existing.setdefault("scenario_locations", []).extend(
                location.get("scenario_locations") or []
            )
    local_menu_ids = {int(menu.id) for menu in menus}
    index = {
        key: location
        for key, location in index.items()
        if int(location.get("menu_id") or 0) in local_menu_ids
    }
    return index, by_id, by_action


def _scenario_locations(location: dict[str, Any]) -> list[dict[str, Any]]:
    candidates = location.get("scenario_locations")
    if isinstance(candidates, list) and candidates:
        return [row for row in candidates if isinstance(row, dict)]
    if location.get("location") == "scenario":
        return [location]
    return []


def _scenario_entries_by_menu(
    env,
    *,
    surface: dict[str, Any] | None = None,
) -> dict[int, list[dict[str, Any]]]:
    """Index published/maintained scenario references by native menu ID."""
    if surface is None:
        try:
            surface = load_runtime_surface(env)
        except (KeyError, AttributeError):
            surface = None
    if surface is None:
        if env is None:
            return {}
        Entry = env["sc.product.scenario.entry"].sudo()
        result: dict[int, list[dict[str, Any]]] = {}
        for entry in Entry.search([]):
            if not entry.menu_id or not entry.scenario_id:
                continue
            intent = _text(entry.intent)
            result.setdefault(int(entry.menu_id.id), []).append({
                "entry_id": int(getattr(entry, "id", 0) or 0),
                "scenario_key": _text(entry.scenario_id.code),
                "scenario_name": _text(entry.scenario_id.name),
                "scenario_active": bool(entry.scenario_id.active),
                "scenario_sequence": int(entry.scenario_id.sequence),
                "sequence": int(entry.sequence),
                "intent": intent,
                "intent_label": SCENARIO_INTENT_LABELS.get(intent, intent),
                "center_key": _text(entry.center_key),
                "center_name": _text(entry.center_name),
                "center_sequence": _int_or(entry.center_sequence, 10),
            })
        for bindings in result.values():
            bindings.sort(key=lambda item: (
                item["scenario_sequence"],
                item["sequence"],
                item["scenario_key"],
                item["intent"],
                item["entry_id"],
            ))
        return result
    index = _resolved_menu_index(env, surface)
    result: dict[int, list[dict[str, Any]]] = {}
    for menu_key, location in index.items():
        menu_id = _int_or(location.get("menu_id"), 0)
        if menu_id <= 0:
            continue
        for row in _scenario_locations(location):
            intent = _text(row.get("intent"))
            result.setdefault(menu_id, []).append({
                "entry_id": _int_or(row.get("entry_id"), 0),
                "scenario_key": _text(row.get("scenario_key")),
                "scenario_name": _text(row.get("scenario_name")),
                "scenario_active": bool(row.get("scenario_active", True)),
                "scenario_sequence": _int_or(row.get("scenario_sequence"), 10),
                "sequence": _int_or(row.get("sequence"), 10),
                "intent": intent,
                "intent_label": SCENARIO_INTENT_LABELS.get(intent, intent),
                "center_key": _text(row.get("center_key")),
                "center_name": _text(row.get("center_name")),
                "center_sequence": _int_or(row.get("center_sequence"), 10),
            })
    for bindings in result.values():
        bindings.sort(key=lambda item: (
            item["scenario_sequence"],
            item["sequence"],
            item["scenario_key"],
            item["intent"],
            item["entry_id"],
        ))
    return result


def _selected_scenario_binding(
    bindings: list[dict[str, Any]],
    route_authority: dict[str, Any] | None,
    menu_id: int,
) -> dict[str, Any] | None:
    authority = route_authority if isinstance(route_authority, dict) else {}
    composition = authority.get("scenario_composition")
    if isinstance(composition, dict):
        selected = composition.get("selected_by_menu")
        if isinstance(selected, dict):
            candidate = selected.get(str(menu_id))
            if (
                isinstance(candidate, dict)
                and candidate.get("location") in ("scenario", "exempt")
            ):
                return {**candidate, "scenario_active": bool(candidate.get("scenario_active", True))}
            return None
    return next((binding for binding in bindings if binding.get("scenario_active")), None)


def _scenario_navigation_eligible(binding: dict[str, Any] | None) -> bool:
    """Keep route authority separate from business-center navigation.

    A direct exemption keeps an already-authorized internal route usable while
    enterprise initialization is in progress. It must not materialize a
    disabled business center in navigation. Configuration surfaces remain
    independently navigable because they configure the product rather than
    represent enabled business work.
    """
    if not isinstance(binding, dict) or not binding.get("direct_exempt"):
        return True
    return binding.get("direct_platform_kind") == "configuration"


def is_workspace_home_leaf(leaf: dict[str, Any]) -> bool:
    menu_xmlid = _text(leaf.get("menu_xmlid") or leaf.get("xmlid"))
    entry_target = leaf.get("entry_target") if isinstance(leaf.get("entry_target"), dict) else {}
    scene_key = _text(leaf.get("scene_key") or entry_target.get("scene_key"))
    return menu_xmlid in WORKSPACE_HOME_MENU_XMLIDS or scene_key == WORKSPACE_HOME_SCENE_KEY


def resolve_horizontal_work_center(env, surface: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Resolve the workbench center from the product-center skeleton."""
    if env is None:
        return None
    try:
        source = surface if isinstance(surface, dict) else load_surface()
        identity = center_identity(WORKBENCH_GROUP_KEY)
        root_xmlid = _text((identity or {}).get("native_menu_xmlid"))
        menu = env.ref(root_xmlid, raise_if_not_found=False) if root_xmlid else None
    except Exception:
        return None
    name = _text(getattr(menu, "name", ""))
    if not menu or not name:
        return None
    return {
        "key": WORKBENCH_GROUP_KEY,
        "name": name,
        "sequence": _int_or(getattr(menu, "sequence", 0), 10),
        "canonical_group_key": WORKBENCH_GROUP_KEY,
        "config_menu_id": int(getattr(menu, "id", 0) or 0),
        "native_center_xmlid": root_xmlid,
    }


def is_horizontal_work_center_leaf(leaf: dict[str, Any], center: dict[str, Any] | None) -> bool:
    if is_workspace_home_leaf(leaf):
        return True
    center = center if isinstance(center, dict) else {}
    config_menu_id = int(center.get("config_menu_id") or 0)
    if config_menu_id and int(leaf.get("center_menu_id") or 0) == config_menu_id:
        return True
    center_xmlid = _text(center.get("native_center_xmlid"))
    return bool(center_xmlid and _text(leaf.get("parent_menu_xmlid")) == center_xmlid)


def composition_center_for_leaf(
    leaf: dict[str, Any],
    binding: dict[str, Any] | None,
    *,
    workspace_center: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve center from published policy, then native fallback composition."""
    raw_policy_center_key = _text(leaf.get("policy_center_key"))
    policy_center_key = (
        stable_published_center_key(raw_policy_center_key)
        or stable_center_key(raw_policy_center_key)
    )
    if policy_center_key:
        return {
            "key": policy_center_key,
            "name": _text(leaf.get("policy_center_label")) or policy_center_key,
            "sequence": _int_or(leaf.get("policy_center_sequence"), 10),
            "published_center": True,
        }
    if workspace_center and is_horizontal_work_center_leaf(leaf, workspace_center):
        return dict(workspace_center)
    binding = binding if isinstance(binding, dict) else {}
    center_key = _text(binding.get("center_key"))
    if center_key:
        identity = center_identity(center_key)
        stable_key = _text(identity.get("stable_key")) if identity else stable_center_key(center_key)
        return {
            "key": stable_key or center_key,
            "name": _text(binding.get("center_name"))
            or _text(identity.get("name") if identity else "")
            or stable_key
            or center_key,
            "sequence": _int_or(
                binding.get("center_sequence"),
                _int_or(identity.get("sequence") if identity else 10, 10),
            ),
        }
    group_key = _text(
        leaf.get("policy_group_key")
        or (leaf.get("meta") or {}).get("group_key")
    )
    group_label = _text(
        leaf.get("policy_group_label")
        or (leaf.get("meta") or {}).get("group_label")
    )
    if group_key or group_label:
        identity = center_identity(group_key) or center_identity(group_label)
        stable_key = (
            _text(identity.get("stable_key"))
            if identity
            else stable_center_key(group_key)
        )
        return {
            "key": stable_key or group_key or f"policy:{group_label}",
            "name": group_label
            or _text(identity.get("name") if identity else "")
            or stable_key
            or group_key,
            "sequence": _int_or(
                identity.get("sequence") if identity else 500,
                500,
            ),
        }
    return {
        "key": "system.entry",
        "name": "系统入口",
        "sequence": 900,
    }


def _native_primary_center_sequences(env) -> dict[str, int]:
    """Read the declared order of the product's native primary centers.

    Policy-group fallback leaves do not carry a center record. Without this
    native projection every unconfigured center receives the same placeholder
    sequence, making the final order depend on delivery insertion order.
    """
    if env is None:
        return {}
    try:
        root = env.ref(BUSINESS_ROOT_XMLID, raise_if_not_found=False)
    except Exception:
        return {}
    if not root:
        return {}
    try:
        menus = env["ir.ui.menu"].sudo().search([("parent_id", "=", root.id)])
    except Exception:
        return {}
    sequences: dict[str, int] = {}
    for menu in menus or []:
        name = _text(getattr(menu, "name", ""))
        if not name:
            continue
        sequence = _int_or(getattr(menu, "sequence", None), 0)
        if sequence <= 0:
            continue
        sequences[name] = min(sequence, sequences.get(name, sequence))
    return sequences


def _scene_targets_by_pair(
    env,
    *,
    request_context=None,
) -> tuple[dict[tuple[int, int], str], list[str]]:
    """Compose scene identities over existing native menu/action facts.

    The scene registry owns scene composition identities, not a second copy of
    the native action. This index only associates an existing action/menu pair
    with the scene page that composes it. Ambiguous pairs are excluded so a
    route can never be selected by iteration order.
    """
    if env is None:
        return {}, []
    try:
        from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
    except ModuleNotFoundError:
        scenes = None
    else:
        scenes = call_extension_hook_first(
            env,
            "smart_core_delivery_scene_declarations",
            env,
            request_context=request_context,
        )
    # An empty declaration list is authoritative; only older providers fall back.
    if not isinstance(scenes, list):
        try:
            from odoo.addons.smart_core.core.scene_provider import load_scenes_from_db_or_fallback
        except ModuleNotFoundError:
            return {}, []
        payload = load_scenes_from_db_or_fallback(env, drift=None, logger=None) or {}
        scenes = payload.get("scenes") or []
    by_pair: dict[tuple[int, int], str] = {}
    ambiguous: set[str] = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            continue
        scene_key = _text(scene.get("code") or scene.get("key") or scene.get("scene_key"))
        target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
        if not scene_key or not target:
            continue
        try:
            action_id = int(target.get("action_id") or 0)
            menu_id = int(target.get("menu_id") or 0)
        except (TypeError, ValueError):
            action_id, menu_id = 0, 0
        if action_id <= 0:
            action_xmlid = _text(target.get("action_xmlid"))
            if action_xmlid:
                try:
                    action = env.ref(action_xmlid, raise_if_not_found=False)
                except Exception:
                    action = None
                action_id = int(getattr(action, "id", 0) or 0)
        if menu_id <= 0:
            menu_xmlid = _text(target.get("menu_xmlid"))
            try:
                menu = env.ref(menu_xmlid, raise_if_not_found=False) if menu_xmlid else None
            except Exception:
                menu = None
            menu_id = int(getattr(menu, "id", 0) or 0)
            if menu and action_id <= 0:
                action_id = int(getattr(getattr(menu, "action", None), "id", 0) or 0)
        if menu_id <= 0 or action_id <= 0:
            continue
        pair = (menu_id, action_id)
        previous = by_pair.get(pair)
        if previous and previous != scene_key:
            by_pair.pop(pair, None)
            ambiguous.add(f"{menu_id}/{action_id}")
            continue
        if f"{menu_id}/{action_id}" not in ambiguous:
            by_pair[pair] = scene_key
    return by_pair, sorted(ambiguous)


def _apply_scene_target_projection(
    leaf: dict[str, Any],
    scene_targets: dict[tuple[int, int], str],
) -> None:
    existing_target = leaf.get("entry_target") if isinstance(leaf.get("entry_target"), dict) else {}
    if _text(existing_target.get("type")) == "admin_surface":
        # A native action may declare an explicit configuration workspace
        # (for example sc_web_surface=business_config). That route is the
        # action's authority and must not be replaced by the generic
        # menu/action-to-scene compatibility projection.
        return
    pair = (
        int(leaf.get("menu_id") or 0),
        int(leaf.get("action_id") or 0),
    )
    scene_key = scene_targets.get(pair)
    if not scene_key:
        return
    leaf["scene_key"] = scene_key
    next_target = {
        "type": "scene",
        "scene_key": scene_key,
        "compatibility_refs": {
            key: value
            for key, value in {
                "menu_id": pair[0],
                "action_id": pair[1],
                "model": leaf.get("model"),
                "view_modes": leaf.get("view_modes"),
            }.items()
            if value not in (None, "", [])
        },
    }
    for keep in ("record_entry", "delivery_scope", "root_menu_xmlid", "presentation"):
        if existing_target.get(keep) not in (None, "", [], {}):
            next_target[keep] = existing_target[keep]
    leaf["entry_target"] = next_target
    leaf["route"] = ""


def _scenarioized_navigation(env, centers, route_authority) -> list[dict[str, Any]]:
    """Project scenario centers into the final canonical navigation contract."""
    try:
        from odoo.addons.smart_core.core.delivery_menu_defaults import (
            build_delivery_menu_child,
            build_delivery_menu_group,
            build_delivery_menu_root,
        )
        from odoo.addons.smart_core.delivery.menu_service import MenuService
    except ModuleNotFoundError:
        return []

    def child(entry):
        row = dict(entry)
        row["menu_key"] = (
            f"scenario.entry.{int(row.get('menu_id') or 0)}."
            f"{int(row.get('action_id') or 0)}"
        )
        return build_delivery_menu_child(row)

    group_nodes = []
    root_nodes = []
    for center in centers or []:
        if not isinstance(center, dict):
            continue
        children = []
        for scenario in center.get("scenarios") or []:
            scenario_children = [
                node
                for entry in scenario.get("entries") or []
                if (node := child(entry))
            ]
            if not scenario_children:
                continue
            children.append(build_delivery_menu_group(
                f"scenario.{center.get('key')}.{scenario.get('key')}",
                _text(scenario.get("name") or scenario.get("key")),
                scenario_children,
            ))
        children.extend(
            node
            for entry in center.get("entries") or []
            if (node := child(entry))
        )
        if not children:
            continue
        config_menu_id = int(center.get("config_menu_id") or 0)
        center_menu = (
            env.ref(center.get("key"), raise_if_not_found=False)
            if not config_menu_id and "." in _text(center.get("key"))
            else None
        )
        group_node = build_delivery_menu_group(
            _text(center.get("key")) or f"scenario.center.{center.get('sequence')}",
            _text(center.get("name") or center.get("key")),
            children,
            config_menu_id=config_menu_id or int(getattr(center_menu, "id", 0) or 0),
        )
        if center.get("canonical_group_key"):
            group_node["meta"]["canonical_group_key"] = _text(center.get("canonical_group_key"))
        if center.get("native_center_xmlid"):
            group_node["meta"]["native_center_xmlid"] = _text(center.get("native_center_xmlid"))
        identity = center_identity(center.get("canonical_group_key") or center.get("key"))
        if identity and identity.get("navigation_placement") == "root":
            root_nodes.append(group_node)
        else:
            group_nodes.append(group_node)
    if group_nodes:
        root = build_delivery_menu_root(group_nodes, "")
        root["key"] = "root:scenario_navigation"
        root["label"] = "业务场景"
        root["title"] = "业务场景"
        root_nodes.insert(0, root)
    return MenuService(env).project_canonical_navigation(root_nodes, route_authority)


def project_authorized_nav_with_env(
    env,
    nav,
    route_authority=None,
    *,
    request_context=None,
) -> dict[str, Any]:
    """Project authorized navigation into composed center -> scenario -> entries.

    Reads the maintainable ``sc.product.scenario`` bindings server-side and only
    re-attaches already-authorized leaves; it never grants authority and never
    widens the current user's entry set. Entries without an active scenario are
    kept under their center with ``configured=false`` so authorized work does
    not silently disappear. Center ownership comes from scenario composition;
    policy grouping is the explicit fallback for unconfigured entries.
    """
    leaves = flatten_authorized_nav_leaves(nav, route_authority=route_authority)
    workspace_center = resolve_horizontal_work_center(env)
    if not workspace_center and any(is_workspace_home_leaf(leaf) for leaf in leaves):
        workspace_center = {
            "key": WORKBENCH_GROUP_KEY,
            "name": "工作台",
            "sequence": 10,
            "canonical_group_key": WORKBENCH_GROUP_KEY,
        }
    native_primary_center_sequences = _native_primary_center_sequences(env)
    # Execution-only contextual/admin rows are not navigation declarations.
    # Group authorized navigation candidates by menu before supplementing leaves.
    candidates_by_menu = {}
    for bucket in ("primary_actions", "role_home_actions"):
        for row in (route_authority.get(bucket) if isinstance(route_authority, dict) else []) or []:
            if not isinstance(row, dict):
                continue
            menu_id, action_id = int(row.get("menu_id") or 0), int(row.get("action_id") or 0)
            if menu_id > 0 and action_id > 0:
                candidates_by_menu.setdefault(menu_id, {}).setdefault(action_id, row)
    direct_menu_ids = {
        int(leaf.get("menu_id") or 0)
        for leaf in leaves
        if int(leaf.get("menu_id") or 0) > 0
    }
    direct_menu_ids.update(candidates_by_menu)
    native_menu_sequences = {}
    native_menu_actions = {}
    if direct_menu_ids and env is not None:
        menus = env["ir.ui.menu"].sudo().browse(sorted(direct_menu_ids)).exists()
        native_menu_sequences = {
            int(menu.id): int(menu.sequence or 0)
            for menu in menus
            if int(menu.id or 0) > 0
        }
        native_menu_actions = {
            int(menu.id): int(getattr(getattr(menu, "action", None), "id", 0) or 0)
            for menu in menus
        }
    scene_targets, ambiguous_scene_targets = _scene_targets_by_pair(
        env,
        request_context=request_context,
    )
    for leaf in leaves:
        _apply_scene_target_projection(leaf, scene_targets)
    published_surface = (
        route_authority.get("business_scene_composition")
        if isinstance(route_authority, dict)
        and isinstance(route_authority.get("business_scene_composition"), dict)
        and isinstance(
            route_authority.get("business_scene_composition", {}).get("scenarios"),
            list,
        )
        else None
    )
    scenario_by_menu = _scenario_entries_by_menu(
        env,
        surface=published_surface,
    )
    represented_menu_ids = {int(leaf.get("menu_id") or 0) for leaf in leaves}
    ambiguous_primary_menu_ids = []
    for menu_id, candidates in sorted(candidates_by_menu.items()):
        # The already-published navigation owns the menu's entry identity.
        if menu_id in represented_menu_ids:
            continue
        bindings = scenario_by_menu.get(menu_id) or []
        binding = _selected_scenario_binding(bindings, route_authority, menu_id)
        if (
            not binding
            or not binding.get("scenario_active")
            or not _scenario_navigation_eligible(binding)
        ):
            continue
        if len(candidates) == 1:
            action_id, row = next(iter(candidates.items()))
        else:
            # Native metadata only disambiguates existing authorized rows; it
            # cannot introduce a new action or choose an arbitrary first row.
            action_id = native_menu_actions.get(menu_id)
            row = candidates.get(action_id)
            if row is None:
                ambiguous_primary_menu_ids.append(menu_id)
                continue
        menu_xmlid = _text(row.get("menu_xmlid") or row.get("menu_key")) or f"menu:{menu_id}"
        leaf = {
            **row,
            "menu_id": menu_id,
            "action_id": action_id,
            "menu_xmlid": menu_xmlid,
            "label": _text(row.get("name") or row.get("label")) or menu_xmlid,
            "route": _text(row.get("route")) or f"/a/{action_id}?menu_id={menu_id}",
            "sequence": _int_or(binding.get("sequence"), 1000),
            "children": [],
        }
        _apply_scene_target_projection(leaf, scene_targets)
        leaves.append(leaf)
        represented_menu_ids.add(menu_id)
    composition = (
        route_authority.get("scenario_composition")
        if isinstance(route_authority, dict)
        and isinstance(route_authority.get("scenario_composition"), dict)
        else {}
    )
    shared_by_menu = (
        composition.get("shared_by_menu")
        if isinstance(composition.get("shared_by_menu"), dict)
        else {}
    )
    center_enablement = (
        composition.get("center_enablement")
        if isinstance(composition.get("center_enablement"), dict)
        else {}
    )
    centers: dict[str, dict[str, Any]] = {}
    for leaf in leaves:
        menu_id = int(leaf.get("menu_id") or 0)
        # Synthetic menu containers (center headers with a /m/ route and no
        # stable XMLID) are grouping nodes, not user entries; they must not be
        # re-attached as children of themselves.
        if not _text(leaf.get("menu_xmlid")):
            continue
        bindings = scenario_by_menu.get(menu_id) or []
        binding = _selected_scenario_binding(bindings, route_authority, menu_id)
        if not _scenario_navigation_eligible(binding):
            continue
        policy_center_key = (
            stable_published_center_key(_text(leaf.get("policy_center_key")))
            or stable_center_key(_text(leaf.get("policy_center_key")))
        )
        if (
            not binding
            and policy_center_key in center_enablement
            and center_enablement.get(policy_center_key) is not True
        ):
            continue
        center_binding = binding or (bindings[0] if bindings else None)
        center = composition_center_for_leaf(
            leaf,
            center_binding,
            workspace_center=workspace_center,
        )
        native_center_sequence = native_primary_center_sequences.get(_text(center.get("name")))
        if native_center_sequence is not None and not center.get("published_center"):
            center = dict(center, sequence=native_center_sequence)
        node = centers.setdefault(center["key"], {
            "key": center["key"],
            "name": center["name"],
            "sequence": center["sequence"],
            "canonical_group_key": _text(center.get("canonical_group_key")),
            "config_menu_id": int(center.get("config_menu_id") or 0),
            "native_center_xmlid": _text(center.get("native_center_xmlid")),
            "scenarios": {},
            "entries": [],
        })
        entry = dict(leaf)
        entry["sequence"] = (
            0
            if is_workspace_home_leaf(leaf)
            else binding["sequence"]
            if binding and binding.get("scenario_active")
            else native_menu_sequences.get(
                menu_id,
                _int_or(leaf.get("sequence"), 1000),
            )
        )
        if binding and binding.get("scenario_active"):
            entry["intent"] = binding["intent"]
            entry["intent_label"] = (
                binding.get("intent_label")
                or SCENARIO_INTENT_LABELS.get(binding["intent"], binding["intent"])
            )
            entry["configured"] = True
            scenario_key = binding["scenario_key"]
            scenario_node = node["scenarios"].setdefault(scenario_key, {
                "key": scenario_key,
                "name": binding["scenario_name"],
                "sequence": _int_or(binding.get("scenario_sequence"), 10),
                "entries": [],
            })
            scenario_node["entries"].append(entry)
        else:
            entry["intent"] = ""
            entry["intent_label"] = ""
            entry["configured"] = False
            node["entries"].append(entry)
    center_rows: list[dict[str, Any]] = []
    for center in sorted(centers.values(), key=lambda item: (item["sequence"], item["key"])):
        scenarios = []
        for scenario in sorted(center["scenarios"].values(), key=lambda item: (item["sequence"], item["key"])):
            scenario["entries"].sort(key=lambda item: (item["sequence"], item["menu_xmlid"], item["menu_id"]))
            scenarios.append(scenario)
        center["entries"].sort(key=lambda item: (item["sequence"], item["menu_xmlid"], item["menu_id"]))
        center_rows.append({
            "key": center["key"],
            "name": center["name"],
            "sequence": center["sequence"],
            "canonical_group_key": center.get("canonical_group_key"),
            "config_menu_id": center.get("config_menu_id"),
            "native_center_xmlid": center.get("native_center_xmlid"),
            "scenarios": scenarios,
            "entries": center["entries"],
        })
    scenarioized_nav = _scenarioized_navigation(env, center_rows, route_authority)
    return {
        "ok": True,
        "tree": {"centers": center_rows},
        "nav": scenarioized_nav,
        "diagnostics": {
            "authorized_leaf_count": sum(1 for leaf in leaves if isinstance(leaf, dict) and _text(leaf.get("menu_xmlid") or leaf.get("xmlid"))),
            "center_count": len(center_rows),
            "scenario_count": sum(len(c["scenarios"]) for c in center_rows),
            "unconfigured_entry_count": sum(len(c["entries"]) for c in center_rows),
            "ambiguous_scene_targets": ambiguous_scene_targets,
            "ambiguous_primary_menu_ids": ambiguous_primary_menu_ids,
            "shared_capability_count": len(shared_by_menu),
            "shared_capability_placements": shared_by_menu,
        },
    }
