"""Project the product-owned default role catalog into tenant role copies."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .locked_menu_policy_contract import (
    role_catalog,
    role_catalog_resolution,
)


SOURCE_KIND = "product_default"
SOURCE_AUTHORITY = "sc.product.policy:role_catalog"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _unique(values) -> list[str]:
    result = []
    for value in values or []:
        text = _text(value)
        if text and text not in result:
            result.append(text)
    return result


def _digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_product_default_roles(env=None) -> dict[str, Any]:
    """Return the complete product-owned role definitions from one authority."""
    from .role_catalog_contract import load_database_role_contract
    contract = load_database_role_contract(env, published=False)
    catalog = role_catalog(contract)
    resolution = role_catalog_resolution(contract)
    rows = catalog.get("default_roles")
    if not isinstance(rows, list) or not rows:
        raise ValueError("PRODUCT_DEFAULT_ROLE_ROWS_MISSING")
    metadata = resolution.get("metadata") or {}
    explicit_groups = resolution.get("bindings") or {}
    capability_groups = resolution.get("capability_groups") or {}
    synthetic = set(resolution.get("synthetic_role_codes") or ())
    roles = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("PRODUCT_DEFAULT_ROLE_ROW_INVALID")
        code = _text(row.get("role_code"))
        if not code or code in seen or code in synthetic:
            raise ValueError("PRODUCT_DEFAULT_ROLE_CODE_INVALID: %s" % code)
        seen.add(code)
        group_xmlids = _unique(
            list(explicit_groups.get(code) or [])
            + list(capability_groups.get(code) or [])
        )
        if not group_xmlids:
            raise ValueError("PRODUCT_DEFAULT_ROLE_GROUPS_MISSING: %s" % code)
        role_meta = metadata.get(code) if isinstance(metadata.get(code), dict) else {}
        payload = {
            "role_code": code,
            "label": _text(row.get("label")) or _text(role_meta.get("label")) or code,
            "precedence": _int(row.get("precedence"), 10),
            "identity_role": row.get("identity_role", True) is not False,
            "exclusive_surface": row.get("exclusive_surface") is True,
            "group_xmlids": group_xmlids,
            "capability_group_xmlids": _unique(capability_groups.get(code) or []),
        }
        payload["source_digest"] = _digest(payload)
        roles.append(payload)
    roles.sort(key=lambda item: (item["precedence"], item["role_code"]))
    return {
        "authority": SOURCE_AUTHORITY,
        "contract_sha256": _text(contract.get("sha256")),
        "contract_path": _text(contract.get("path")),
        "catalog_version": _text(resolution.get("catalog_version")),
        "roles": roles,
    }


def product_default_role(code: str, env=None) -> dict[str, Any]:
    role_code = _text(code)
    for row in load_product_default_roles(env)["roles"]:
        if row["role_code"] == role_code:
            return row
    raise ValueError("PRODUCT_DEFAULT_ROLE_MISSING: %s" % role_code)


def resolve_product_default_groups(env, role: dict[str, Any]):
    groups = env["res.groups"].sudo().browse()
    for xmlid in role.get("group_xmlids") or []:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or str(getattr(group, "_name", "")) != "res.groups":
            raise ValueError("PRODUCT_DEFAULT_ROLE_GROUP_MISSING: %s" % xmlid)
        groups |= group
    if not groups:
        raise ValueError("PRODUCT_DEFAULT_ROLE_GROUPS_EMPTY: %s" % role.get("role_code"))
    return groups


def product_default_authority_snapshot(env, role: dict[str, Any]) -> dict[str, Any]:
    catalog = load_product_default_roles(env)
    roots = resolve_product_default_groups(env, role)
    closure = roots | roots.trans_implied_ids
    return {
        "source": SOURCE_AUTHORITY,
        "source_kind": SOURCE_KIND,
        "role_code": role["role_code"],
        "source_digest": role["source_digest"],
        "catalog_version": catalog["catalog_version"],
        "contract_sha256": catalog["contract_sha256"],
        "group_xmlids": list(role["group_xmlids"]),
        "roots": sorted(roots.ids),
        "capability_facts": {},
        "graph": [
            [group.id, sorted(group.implied_ids.ids)]
            for group in closure.sorted("id")
        ],
    }
