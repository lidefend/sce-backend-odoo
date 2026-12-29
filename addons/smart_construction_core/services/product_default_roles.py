"""Project the product-owned default role catalog into tenant role copies."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .locked_menu_policy_contract import (
    role_catalog,
    role_catalog_resolution,
)
from .handling_capability_catalog import (
    handling_capabilities_for_groups,
    handling_capability_catalog,
)


SOURCE_KIND = "product_default"
SOURCE_AUTHORITY = "sc.product.policy:role_catalog"
AUTHORITY_SNAPSHOT_SCHEMA_VERSION = 2
PROJECT_AMOUNT_CAPABILITY_GROUPS = {
    "operating": (
        "smart_construction_core.group_sc_cap_project_operation_read"
    ),
    "funding": "smart_construction_core.group_sc_cap_project_funding_read",
    "cost_profit": (
        "smart_construction_core.group_sc_cap_project_cost_profit_read"
    ),
}
PROJECT_AMOUNT_CATEGORY_ORDER = ("operating", "funding", "cost_profit")
PROJECT_AMOUNT_CATEGORIES = frozenset(PROJECT_AMOUNT_CAPABILITY_GROUPS)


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


def _native_authority_facts(env, roots):
    """Return the installed native authority for a role's root groups."""
    closure = roots | roots.trans_implied_ids
    graph = [
        [group.id, sorted(group.implied_ids.ids)]
        for group in closure.sorted("id")
    ]
    access = env["ir.model.access"].sudo().with_context(
        active_test=False
    ).search([
        ("active", "=", True),
        ("group_id", "in", closure.ids),
    ])
    acl = [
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
    ]
    return closure, graph, acl


def _native_authority_digest(env, roots, closure, graph, acl):
    """Build a stable identity from installed groups, graph and ACL facts.

    XMLIDs are used instead of database row identifiers so equivalent
    installations share a product-version identity. Rows without XMLIDs keep
    their semantic tuple and multiplicity; they therefore remain visible to
    authority drift checks.
    """
    group_xmlids = closure.get_external_id()
    access_rows = env["ir.model.data"].sudo().search([
        ("model", "=", "ir.model.access"),
        ("res_id", "in", [row[0] for row in acl]),
    ])
    access_xmlids = {
        row.res_id: "%s.%s" % (row.module, row.name)
        for row in access_rows
    }

    def group_identity(group_id):
        return group_xmlids.get(group_id) or "id:%s" % group_id

    canonical_graph = [
        [
            group_identity(group_id),
            sorted(group_identity(implied_id) for implied_id in implied_ids),
        ]
        for group_id, implied_ids in graph
    ]
    canonical_acl = [
        [
            access_xmlids.get(row_id) or "installed-row",
            model,
            group_identity(group_id),
            perm_read,
            perm_write,
            perm_create,
            perm_unlink,
        ]
        for (
            row_id,
            model,
            group_id,
            perm_read,
            perm_write,
            perm_create,
            perm_unlink,
        ) in acl
    ]
    return _digest({
        "roots": sorted(group_identity(group.id) for group in roots),
        "graph": canonical_graph,
        "acl": canonical_acl,
    })


def is_purchase_read_acl_completion(env, frozen_acl, current_acl):
    """Recognize the two installed purchase-read ACLs in older role snapshots."""
    frozen = {tuple(row) for row in frozen_acl or []}
    current = {tuple(row) for row in current_acl or []}
    if not frozen <= current:
        return False
    added = current - frozen
    if not added:
        return True
    group = env.ref("smart_construction_core.group_sc_cap_purchase_read")
    expected = {
        (access.id, model, group.id, True, False, False, False)
        for xmlid, model in (
            ("access_purchase_order_purchase_read", "purchase.order"),
            ("access_purchase_order_line_purchase_read", "purchase.order.line"),
        )
        if (access := env.ref("smart_construction_core." + xmlid, raise_if_not_found=False))
    }
    return added <= expected


def is_install_reconcilable_authority(env, frozen, current):
    """Whether an unassigned default can adopt completed installation facts.

    Product modules may install ACL rows into an already-materialized role
    group. Such rows carry module XMLIDs and can legitimately complete the
    current product version before its first assignment. Missing, changed, or
    undeclared ACL rows remain drift and must still fail closed.
    """
    if (
        sorted(frozen.get("roots") or []) != sorted(current.get("roots") or [])
        or frozen.get("graph") != current.get("graph")
    ):
        return False
    frozen_acl = {
        row[0]: tuple(row[1:])
        for row in frozen.get("acl") or []
    }
    current_acl = {
        row[0]: tuple(row[1:])
        for row in current.get("acl") or []
    }
    if any(
        current_acl.get(row_id) != values
        for row_id, values in frozen_acl.items()
    ):
        return False
    added_ids = sorted(set(current_acl) - set(frozen_acl))
    if not added_ids:
        return True
    data_rows = env["ir.model.data"].sudo().search([
        ("model", "=", "ir.model.access"),
        ("res_id", "in", added_ids),
    ])
    external_by_id = {}
    for data in data_rows:
        external_by_id.setdefault(data.res_id, []).append(data.module)
    installed_modules = set(
        env["ir.module.module"].sudo().search([
            ("name", "in", sorted({
                module
                for modules in external_by_id.values()
                for module in modules
            })),
            ("state", "=", "installed"),
        ]).mapped("name")
    )
    return all(
        external_by_id.get(row_id)
        and any(
            module in installed_modules
            for module in external_by_id[row_id]
        )
        for row_id in added_ids
    )


def _group_authority(
    env,
    group_xmlids: list[str],
    declared_capability_codes: list[str],
) -> tuple[list[str], list[str], dict[str, dict[str, Any]], set[str]]:
    groups = env["res.groups"].sudo()
    for xmlid in group_xmlids:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or str(getattr(group, "_name", "")) != "res.groups":
            raise ValueError("PRODUCT_DEFAULT_ROLE_GROUP_MISSING: %s" % xmlid)
        groups |= group
    closure = groups | groups.trans_implied_ids
    external = closure.get_external_id()
    capability_groups = closure.filtered(
        "sc_business_capability_selectable"
    )
    actual_codes = {
        str(group.sc_business_capability_code or "").strip(): group
        for group in capability_groups
        if str(group.sc_business_capability_code or "").strip()
    }
    declared_codes = set(declared_capability_codes)
    missing_codes = sorted(declared_codes - set(actual_codes))
    undeclared_codes = sorted(set(actual_codes) - declared_codes)
    if missing_codes or undeclared_codes:
        raise ValueError(
            "PRODUCT_DEFAULT_ROLE_CAPABILITY_CLOSURE_MISMATCH:"
            "missing=%s:undeclared=%s"
            % (",".join(missing_codes), ",".join(undeclared_codes))
        )
    missing_xmlids = sorted(
        group.sc_business_capability_code
        for group in capability_groups
        if not external.get(group.id)
    )
    if missing_xmlids:
        raise ValueError(
            "PRODUCT_DEFAULT_ROLE_CAPABILITY_XMLID_MISSING:%s"
            % ",".join(missing_xmlids)
        )
    capability_ids = set(capability_groups.ids)
    capability_group_xmlids = sorted(
        xmlid
        for group_id, xmlid in external.items()
        if xmlid and group_id in capability_ids
    )
    identity_group_xmlids = sorted(
        xmlid
        for group in groups
        for xmlid in [external.get(group.id)]
        if xmlid and not group.sc_business_capability_selectable
    )
    capability_facts = {
        code: {
            "group_xmlid": external.get(group.id),
            "label": group.sc_business_capability_label or group.name,
            "description": group.sc_business_capability_description or "",
            "surface": group.sc_business_capability_surface or "",
            "sequence": group.sc_business_capability_sequence,
        }
        for code, group in sorted(actual_codes.items())
    }
    closure_xmlids = {
        xmlid
        for group_id, xmlid in external.items()
        if xmlid and group_id in closure.ids
    }
    return (
        identity_group_xmlids,
        capability_group_xmlids,
        capability_facts,
        closure_xmlids,
    )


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
    handling_catalog = handling_capability_catalog(env)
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
        business_capabilities = sorted(set(
            _text(value)
            for value in row.get("business_capabilities") or []
            if _text(value)
        ))
        (
            identity_group_xmlids,
            capability_group_xmlids,
            capability_facts,
            closure_xmlids,
        ) = _group_authority(
            env,
            group_xmlids,
            business_capabilities,
        )
        # Native res.groups are the sole authorization source. The contract
        # may still carry presentation-only business-capability keys, but they
        # never produce or validate a permission mapping.
        roots = resolve_product_default_groups(env, {
            "role_code": code,
            "group_xmlids": identity_group_xmlids + capability_group_xmlids,
        })
        closure, graph, acl = _native_authority_facts(env, roots)
        native_authority_digest = _native_authority_digest(
            env,
            roots,
            closure,
            graph,
            acl,
        )
        role_meta = metadata.get(code) if isinstance(metadata.get(code), dict) else {}
        enterprise_role = row.get("enterprise_role", True) is not False
        prohibited_responsibilities = _unique(
            row.get("prohibited_responsibilities") or []
        )
        project_amount_access = _unique(
            row.get("project_amount_access") or []
        )
        invalid_project_amounts = sorted(
            set(project_amount_access) - PROJECT_AMOUNT_CATEGORIES
        )
        if invalid_project_amounts:
            raise ValueError(
                "PRODUCT_DEFAULT_ROLE_PROJECT_AMOUNT_INVALID:"
                "%s:%s"
                % (code, ",".join(invalid_project_amounts))
            )
        observed_project_amount_access = [
            category
            for category in PROJECT_AMOUNT_CATEGORY_ORDER
            if PROJECT_AMOUNT_CAPABILITY_GROUPS[category] in closure_xmlids
        ]
        if set(observed_project_amount_access) != set(project_amount_access):
            raise ValueError(
                "PRODUCT_DEFAULT_ROLE_PROJECT_AMOUNT_MISMATCH:"
                "%s:declared=%s:observed=%s"
                % (
                    code,
                    ",".join(sorted(project_amount_access)),
                    ",".join(observed_project_amount_access),
                )
            )
        if enterprise_role and not _text(row.get("description")):
            raise ValueError(
                "PRODUCT_DEFAULT_ENTERPRISE_ROLE_DESCRIPTION_MISSING: %s" % code
            )
        if enterprise_role and not prohibited_responsibilities:
            raise ValueError(
                "PRODUCT_DEFAULT_ENTERPRISE_ROLE_PROHIBITIONS_MISSING: %s" % code
            )
        if enterprise_role and not _text(row.get("project_data_scope")):
            raise ValueError(
                "PRODUCT_DEFAULT_ENTERPRISE_ROLE_PROJECT_SCOPE_MISSING: %s" % code
            )
        if enterprise_role and not _text(row.get("approval_handling")):
            raise ValueError(
                "PRODUCT_DEFAULT_ENTERPRISE_ROLE_APPROVAL_HANDLING_MISSING: %s" % code
            )
        payload = {
            "role_code": code,
            "label": _text(row.get("label")) or _text(role_meta.get("label")) or code,
            "precedence": _int(row.get("precedence"), 10),
            "enterprise_role": enterprise_role,
            "identity_role": row.get("identity_role", True) is not False,
            "exclusive_surface": row.get("exclusive_surface") is True,
            "description": _text(row.get("description")),
            "prohibited_responsibilities": prohibited_responsibilities,
            "project_amount_access": project_amount_access,
            "project_data_scope": _text(row.get("project_data_scope")),
            "approval_handling": _text(row.get("approval_handling")),
            "group_xmlids": group_xmlids,
            "identity_group_xmlids": identity_group_xmlids,
            "capability_group_xmlids": capability_group_xmlids,
            "business_capabilities": business_capabilities,
            "capability_facts": capability_facts,
            "company_scope_mode": _text(row.get("company_scope_mode")) or "authorized_companies",
            "operation_strategy_scope": _text(row.get("operation_strategy_scope")) or "all",
            "authority_snapshot_schema_version": AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
            "native_authority_digest": native_authority_digest,
            "handling_capability_keys": handling_capabilities_for_groups(
                env,
                group_xmlids,
                catalog=handling_catalog,
            ),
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
    closure, graph, acl = _native_authority_facts(env, roots)
    group_facts = {
        xmlid: {"label": str(env.ref(xmlid).name or xmlid)}
        for xmlid in role.get("capability_group_xmlids") or []
    }
    return {
        "authority_snapshot_schema_version": AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
        "source": SOURCE_AUTHORITY,
        "source_kind": SOURCE_KIND,
        "role_code": role["role_code"],
        "source_digest": role["source_digest"],
        "catalog_version": catalog["catalog_version"],
        "contract_sha256": catalog["contract_sha256"],
        "enterprise_role": role.get("enterprise_role") is True,
        "description": role.get("description") or "",
        "prohibited_responsibilities": list(
            role.get("prohibited_responsibilities") or []
        ),
        "project_amount_access": list(role.get("project_amount_access") or []),
        "project_data_scope": role.get("project_data_scope") or "",
        "approval_handling": role.get("approval_handling") or "",
        "group_xmlids": list(role["group_xmlids"]),
        "identity_group_xmlids": list(role.get("identity_group_xmlids") or []),
        "capability_group_xmlids": list(role.get("capability_group_xmlids") or []),
        "business_capabilities": list(role.get("business_capabilities") or []),
        "company_scope_mode": role.get("company_scope_mode") or "authorized_companies",
        "operation_strategy_scope": role.get("operation_strategy_scope") or "all",
        "roots": sorted(roots.ids),
        "native_authority_digest": _native_authority_digest(
            env,
            roots,
            closure,
            graph,
            acl,
        ),
        "business_capability_facts": {
            code: dict(fact)
            for code, fact in (role.get("capability_facts") or {}).items()
        },
        "capability_group_facts": group_facts,
        "acl": acl,
        "graph": graph,
    }
