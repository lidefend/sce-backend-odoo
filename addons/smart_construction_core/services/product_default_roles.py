"""Project the product-owned default role catalog into tenant role copies."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .locked_menu_policy_contract import (
    role_catalog,
    role_catalog_resolution,
)
from . import business_capability_catalog


SOURCE_KIND = "product_default"
SOURCE_AUTHORITY = "sc.product.policy:role_catalog"
AUTHORITY_SNAPSHOT_SCHEMA_VERSION = 2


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


def _group_authority(env, group_xmlids: list[str]) -> tuple[list[str], list[str]]:
    groups = env["res.groups"].sudo()
    for xmlid in group_xmlids:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or str(getattr(group, "_name", "")) != "res.groups":
            raise ValueError("PRODUCT_DEFAULT_ROLE_GROUP_MISSING: %s" % xmlid)
        groups |= group
    closure = groups | groups.trans_implied_ids
    external = closure.get_external_id()
    capability_group_xmlids = sorted(
        xmlid
        for xmlid in external.values()
        if xmlid and ".group_sc_cap_" in xmlid
    )
    identity_group_xmlids = sorted(
        xmlid
        for group in groups
        for xmlid in [external.get(group.id)]
        if xmlid and ".group_sc_cap_" not in xmlid
    )
    return identity_group_xmlids, capability_group_xmlids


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
        if env is None:
            raise ValueError("PRODUCT_DEFAULT_ROLE_ENV_REQUIRED: %s" % code)
        identity_group_xmlids, capability_group_xmlids = _group_authority(env, group_xmlids)
        business_capabilities = sorted(set(
            _text(value)
            for value in row.get("business_capabilities") or []
            if _text(value)
        ))
        unknown_capabilities = [
            key for key in business_capabilities
            if not business_capability_catalog.capability_definition(key)
        ]
        if unknown_capabilities:
            raise ValueError(
                "PRODUCT_DEFAULT_ROLE_CAPABILITY_UNKNOWN: %s:%s"
                % (code, ",".join(unknown_capabilities))
            )
        business_group_xmlids = business_capability_catalog.group_xmlids(
            business_capabilities
        )
        root_groups = resolve_product_default_groups(env, {
            "role_code": code,
            "group_xmlids": group_xmlids,
        })
        closure_groups = root_groups | root_groups.trans_implied_ids
        closure_xmlids = {
            xmlid
            for group_id, xmlid in closure_groups.get_external_id().items()
            if xmlid
        }
        missing_business_groups = [
            xmlid for xmlid in business_group_xmlids
            if xmlid not in closure_xmlids
        ]
        if missing_business_groups:
            raise ValueError(
                "PRODUCT_DEFAULT_ROLE_CAPABILITY_GROUP_MISSING: %s:%s"
                % (code, ",".join(missing_business_groups))
            )
        role_meta = metadata.get(code) if isinstance(metadata.get(code), dict) else {}
        payload = {
            "role_code": code,
            "label": _text(row.get("label")) or _text(role_meta.get("label")) or code,
            "precedence": _int(row.get("precedence"), 10),
            "identity_role": row.get("identity_role", True) is not False,
            "exclusive_surface": row.get("exclusive_surface") is True,
            "group_xmlids": group_xmlids,
            "identity_group_xmlids": identity_group_xmlids,
            "capability_group_xmlids": capability_group_xmlids,
            "business_capabilities": business_capabilities,
            "business_group_xmlids": business_group_xmlids,
            "company_scope_mode": _text(row.get("company_scope_mode")) or "authorized_companies",
            "operation_strategy_scope": _text(row.get("operation_strategy_scope")) or "all",
            "authority_snapshot_schema_version": AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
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
    identity_groups = env["res.groups"].sudo()
    for xmlid in role.get("identity_group_xmlids") or []:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or str(getattr(group, "_name", "")) != "res.groups":
            raise ValueError("PRODUCT_DEFAULT_ROLE_IDENTITY_GROUP_MISSING: %s" % xmlid)
        identity_groups |= group
    capability_groups = env["res.groups"].sudo()
    for xmlid in role.get("capability_group_xmlids") or []:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or str(getattr(group, "_name", "")) != "res.groups":
            raise ValueError("PRODUCT_DEFAULT_ROLE_CAPABILITY_GROUP_MISSING: %s" % xmlid)
        capability_groups |= group
    roots = identity_groups | capability_groups
    closure = roots | roots.trans_implied_ids
    capability_facts = {
        key: business_capability_catalog.business_fact(key)
        for key in role.get("business_capabilities") or []
        if business_capability_catalog.business_fact(key)
    }
    access = env["ir.model.access"].sudo().with_context(active_test=False).search([
        ("active", "=", True),
        ("group_id", "in", closure.ids),
    ])
    return {
        "authority_snapshot_schema_version": AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
        "source": SOURCE_AUTHORITY,
        "source_kind": SOURCE_KIND,
        "role_code": role["role_code"],
        "source_digest": role["source_digest"],
        "catalog_version": catalog["catalog_version"],
        "contract_sha256": catalog["contract_sha256"],
        "group_xmlids": list(role["group_xmlids"]),
        "identity_group_xmlids": list(role.get("identity_group_xmlids") or []),
        "capability_group_xmlids": list(role.get("capability_group_xmlids") or []),
        "business_capabilities": list(role.get("business_capabilities") or []),
        "business_group_xmlids": list(role.get("business_group_xmlids") or []),
        "company_scope_mode": role.get("company_scope_mode") or "authorized_companies",
        "operation_strategy_scope": role.get("operation_strategy_scope") or "all",
        "roots": sorted(roots.ids),
        "keys": sorted(role.get("business_capabilities") or []),
        "capability_facts": capability_facts,
        "acl": [
            [
                row.id,
                row.model_id.model,
                row.group_id.id,
                row.perm_read,
                row.perm_write,
                row.perm_create,
                row.perm_unlink,
            ]
            for row in access.sorted("id")
        ],
        "graph": [
            [group.id, sorted(group.implied_ids.ids)]
            for group in closure.sorted("id")
        ],
    }
