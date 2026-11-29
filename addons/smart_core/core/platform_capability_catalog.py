"""P0 projection of platform and support capabilities.

Platform duty facts remain owned by :mod:`platform_duty_contract`. This module
only projects those facts into the capability-catalog shape used by callers.
It does not infer platform identity from groups and does not depend on any
industry module.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .platform_duty_contract import (
    CONTRACT_VERSION as PLATFORM_DUTY_CONTRACT_VERSION,
    SOURCE as PLATFORM_DUTY_SOURCE,
    build_platform_duty_surface,
    declared_platform_duty_keys,
)


SCHEMA_VERSION = "platform_capability_catalog.v1"
AUDIENCE_PLATFORM = "platform_admin"
AUDIENCE_SUPPORT = "support"
SOURCE = "smart_core.core.platform_capability_catalog"
DEFAULT_MANIFEST = Path(__file__).resolve().parents[1] / "data" / "platform_capability_catalog_v1.json"


def load_platform_capability_manifest(path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("platform capability manifest must be an object")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unexpected platform capability manifest schema")
    audiences = {
        str(row.get("key") or "").strip()
        for row in payload.get("audiences") or []
        if isinstance(row, dict)
    }
    if audiences != {AUDIENCE_PLATFORM, AUDIENCE_SUPPORT}:
        raise ValueError("platform capability manifest audiences are invalid")
    duty_keys = sorted(str(key) for key in payload.get("platform_duty_keys") or [])
    if duty_keys != declared_platform_duty_keys():
        raise ValueError("platform capability manifest duty binding drifted")
    for row in payload.get("support_capabilities") or []:
        if not isinstance(row, dict):
            raise ValueError("support capability rows must be objects")
        key = str(row.get("key") or "").strip()
        if not key.startswith("support."):
            raise ValueError("platform manifest contains a non-support support capability")
        if str(row.get("audience") or "").strip() != AUDIENCE_SUPPORT:
            raise ValueError("support capability audience must be support")
    return payload


def _platform_rows(surface: dict[str, Any] | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for duty in (surface or {}).get("duties") or []:
        if not isinstance(duty, dict):
            continue
        route = str(duty.get("route") or "").strip()
        action_xmlid = str(duty.get("action_xmlid") or "").strip()
        for capability in duty.get("capabilities") or []:
            key = str(capability or "").strip()
            if not key:
                continue
            rows.append({
                "key": key,
                "label": str(duty.get("label") or key),
                "audience": AUDIENCE_PLATFORM,
                "status": "available" if duty.get("state") == "available" else "planned",
                "available": duty.get("state") == "available",
                "reason": "available" if duty.get("state") == "available" else "planned",
                "entry": route or action_xmlid or str(duty.get("key") or ""),
                "authority": PLATFORM_DUTY_SOURCE,
                "description": str(duty.get("description") or ""),
                "duty_key": str(duty.get("key") or ""),
            })
    return rows


def build_platform_capability_catalog(
    *,
    is_platform_control_admin: bool,
    is_support: bool = False,
    namespace_id: str | None = None,
    action_routes: dict | None = None,
) -> dict[str, Any]:
    """Project one verified P0 audience without deriving identity from groups."""

    manifest = load_platform_capability_manifest()
    if is_platform_control_admin and is_support:
        raise ValueError("platform and support audiences must remain separate")
    if is_platform_control_admin:
        surface = build_platform_duty_surface(
            is_platform_control_admin=True,
            is_tenant_config_admin=False,
            namespace_id=namespace_id,
            action_routes=action_routes,
        )
        audiences = [AUDIENCE_PLATFORM]
        capabilities = _platform_rows(surface)
        primary_audience = AUDIENCE_PLATFORM
    elif is_support:
        audiences = [AUDIENCE_SUPPORT]
        capabilities = [
            {
                **row,
                "available": row["status"] == "available",
                "reason": "available" if row["status"] == "available" else "planned",
            }
            for row in manifest["support_capabilities"]
        ]
        primary_audience = AUDIENCE_SUPPORT
    else:
        audiences = []
        capabilities = []
        primary_audience = ""

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "locked",
        "primary_audience": primary_audience,
        "audiences": audiences,
        "capabilities": capabilities,
        "source": SOURCE,
        "manifest": str(DEFAULT_MANIFEST.relative_to(DEFAULT_MANIFEST.parents[2])),
        "platform_duty_contract_version": PLATFORM_DUTY_CONTRACT_VERSION,
        "namespace_id": str(namespace_id) if namespace_id else None,
    }
