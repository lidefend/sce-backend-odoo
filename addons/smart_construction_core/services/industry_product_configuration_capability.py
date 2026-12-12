# -*- coding: utf-8 -*-
"""Pure projection for the P1 industry product capability catalog."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "product_configuration_capability.v1"
INDUSTRY_AUDIENCES = ("business_config_admin", "business_full")
AUDIENCE_ORDER = ("business_config_admin", "business_full")
PRIMARY_AUDIENCE_ORDER = ("business_config_admin", "business_full")
NON_INDUSTRY_CAPABILITY_PREFIXES = ("platform.", "support.")


def _is_industry_audience(value: Any) -> bool:
    return str(value or "").strip() in INDUSTRY_AUDIENCES


def load_manifest(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("product capability manifest must be an object")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unexpected product capability manifest schema")
    for row in payload.get("audiences") or []:
        if isinstance(row, dict) and not _is_industry_audience(row.get("key")):
            raise ValueError(
                "industry product capability manifest contains non-industry audience: %s"
                % str(row.get("key") or "").strip()
            )
    for row in payload.get("capabilities") or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("key") or "").strip()
        audience = str(row.get("audience") or "").strip()
        if not _is_industry_audience(audience):
            raise ValueError(
                "industry product capability manifest contains non-industry capability audience: %s"
                % (key or "<empty>")
            )
        if key.startswith(NON_INDUSTRY_CAPABILITY_PREFIXES):
            raise ValueError(
                "industry product capability manifest contains platform/support capability: %s"
                % key
            )
    return payload


def _has_group(user, xmlid: str) -> bool:
    checker = getattr(user, "has_group", None)
    if not callable(checker):
        return False
    try:
        return bool(checker(xmlid))
    except Exception:
        return False


def resolve_audiences(user) -> list[str]:
    matched: set[str] = set()
    if _has_group(
        user, "smart_construction_core.group_sc_cap_config_admin"
    ) or _has_group(
        user, "smart_construction_core.group_sc_cap_business_config_admin"
    ) or _has_group(
        user, "smart_construction_core.group_sc_super_admin"
    ):
        matched.add("business_config_admin")
    if _has_group(user, "smart_construction_core.group_sc_business_full"):
        matched.add("business_full")
    return [key for key in AUDIENCE_ORDER if key in matched]


def _capability_reason(status: str) -> str:
    return "available" if status in ("available", "partial") else "planned"


def build_catalog(manifest: dict[str, Any], audiences: Iterable[str]) -> dict[str, Any]:
    unsupported = sorted(set(audiences) - set(INDUSTRY_AUDIENCES))
    if unsupported:
        raise ValueError(
            "industry product capability catalog cannot project audiences: %s"
            % ", ".join(unsupported)
        )
    effective = set(audiences)
    if "business_config_admin" in effective:
        effective.add("business_full")

    capabilities: list[dict[str, Any]] = []
    status_by_key: dict[str, str] = {}
    for row in manifest.get("capabilities", []):
        if not isinstance(row, dict) or row.get("audience") not in effective:
            continue
        key = str(row.get("key") or "").strip()
        status = str(row.get("status") or "").strip()
        status_by_key[key] = status
        capabilities.append(
            {
                "key": key,
                "label": str(row.get("label") or "").strip(),
                "audience": str(row.get("audience") or "").strip(),
                "status": status,
                "available": status in ("available", "partial"),
                "reason": _capability_reason(status),
                "entry": str(row.get("entry") or "").strip(),
                "authority": str(row.get("authority") or "").strip(),
                "description": str(row.get("description") or "").strip(),
            }
        )

    login_home: dict[str, Any] = {}
    if "business_full" in effective:
        source_home = manifest.get("login_home") if isinstance(manifest.get("login_home"), dict) else {}
        blocks: list[dict[str, Any]] = []
        for block in source_home.get("blocks", []):
            if not isinstance(block, dict):
                continue
            key = str(block.get("key") or "").strip()
            capability_status = status_by_key.get("workspace." + key, "")
            available = capability_status in ("available", "partial") if capability_status else True
            blocks.append(
                {
                    "key": key,
                    "label": str(block.get("label") or "").strip(),
                    "required": bool(block.get("required")),
                    "authority": str(block.get("authority") or "").strip(),
                    "available": available,
                    "reason": "available" if available else "planned",
                }
            )
        login_home = {
            "audience": str(source_home.get("audience") or "").strip(),
            "blocks": blocks,
            "empty_state_policy": dict(source_home.get("empty_state_policy") or {}),
        }

    configuration_cards: list[dict[str, Any]] = []
    system_parameter_categories: list[dict[str, Any]] = []
    if "business_config_admin" in effective:
        for card in manifest.get("configuration_cards", []):
            if not isinstance(card, dict):
                continue
            status = str(card.get("status") or "").strip()
            configuration_cards.append(
                {
                    "key": str(card.get("key") or "").strip(),
                    "label": str(card.get("label") or "").strip(),
                    "status": status,
                    "available": status in ("available", "partial"),
                    "reason": _capability_reason(status),
                    "entry": str(card.get("entry") or "").strip(),
                    "authority": str(card.get("authority") or "").strip(),
                }
            )
        system_parameter_categories = [
            dict(row)
            for row in manifest.get("system_parameter_categories", [])
            if isinstance(row, dict)
        ]

    audience_rows = [
        dict(row)
        for row in manifest.get("audiences", [])
        if isinstance(row, dict) and row.get("key") in effective
    ]
    primary_audience = next(
        (key for key in PRIMARY_AUDIENCE_ORDER if key in effective),
        "",
    )
    return {
        "schema_version": str(manifest.get("schema_version") or "").strip(),
        "manifest_status": str(manifest.get("status") or "").strip(),
        "objective": str(manifest.get("objective") or "").strip(),
        "primary_audience": primary_audience,
        "audiences": audience_rows,
        "login_home": login_home,
        "configuration_cards": configuration_cards,
        "system_parameter_categories": system_parameter_categories,
        "capabilities": capabilities,
        "guardrails": list(manifest.get("guardrails") or []),
        "reason": "" if effective else "no_declared_capability_audience",
    }


def build_user_capabilities(env) -> dict[str, Any]:
    """Use the same final company-scoped navigation that startup publishes."""
    from odoo.addons.smart_core.core.system_init_request_context import SystemInitRequestContext
    from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
    from odoo.addons.smart_core.delivery.menu_service import MenuService

    delivery = EffectiveDeliveryService(env).resolve(request_context=SystemInitRequestContext(env))
    navigation = delivery.payload["navigation"]
    visible_pairs = set(MenuService._walk_nav_action_refs(navigation["nav"]))
    return project_user_capabilities(navigation.get("scenario_surface"), visible_pairs)


def project_user_capabilities(surface, visible_pairs) -> dict[str, Any]:
    tree = surface.get("tree") if isinstance(surface, dict) and surface.get("ok") is True else None
    centers = tree.get("centers") if isinstance(tree, dict) else None
    if not isinstance(centers, list):
        raise ValueError("effective scenario navigation is unavailable")

    items = []
    seen = set()
    for center in centers:
        placements = [
            (scenario["name"], scenario["entries"]) for scenario in center["scenarios"]
        ]
        placements.append(("", center["entries"]))
        for scenario_name, entries in placements:
            for row in entries:
                pair = (row["menu_id"], row["action_id"])
                if pair not in visible_pairs or pair in seen:
                    continue
                target = row.get("entry_target")
                if not isinstance(target, dict) or not target.get("type"):
                    raise ValueError("visible scenario entry has no handling target")
                seen.add(pair)
                items.append({
                    "key": row["menu_xmlid"],
                    "label": row["label"],
                    "status": "allow",
                    "status_label": "可进入",
                    "available": True,
                    "reason": "",
                    "reason_code": "",
                    "entry": center["name"],
                    "entry_key": center["key"],
                    "audience": "",
                    "authority": "当前公司场景交付",
                    "description": scenario_name,
                    "entry_target": target,
                })
    return {
        "items": items,
        "empty_message": "当前公司没有可进入的业务入口。",
    }
