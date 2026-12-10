"""Generic product-handling capability admission and resolution.

Odoo owns atomic-capability discovery. Industry layers provide explicit Scene
composition rows; this module owns the provider-neutral rules that validate
those rows and expand a selected handling capability into native group
identities. It never evaluates ACLs or grants access.
"""
from __future__ import annotations

from collections import OrderedDict


class HandlingCapabilityAuthorityError(ValueError):
    """A Scene handling capability violates the platform authority contract."""


def prepare_handling_catalog(rows):
    catalog = OrderedDict()
    for row in rows or []:
        if not isinstance(row, dict):
            raise HandlingCapabilityAuthorityError("HANDLING_CAPABILITY_ROW_INVALID")
        key = str(row.get("key") or "").strip()
        if not key or key in catalog:
            raise HandlingCapabilityAuthorityError(
                "HANDLING_CAPABILITY_KEY_INVALID:%s" % key
            )
        groups = sorted({
            str(group or "").strip()
            for group in row.get("native_capability_group_xmlids") or []
            if str(group or "").strip()
        })
        industry = sorted({
            str(capability or "").strip()
            for capability in row.get("industry_capabilities") or []
            if str(capability or "").strip()
        })
        entry_scenes = sorted({
            str(scene_key or "").strip()
            for scene_key in row.get("entry_scene_keys") or []
            if str(scene_key or "").strip()
        })
        prepared = dict(row)
        prepared.update(
            key=key,
            native_capability_group_xmlids=groups,
            industry_capabilities=industry,
            entry_scene_keys=entry_scenes,
        )
        catalog[key] = prepared
    return catalog


def resolve_handling_capabilities(catalog, selected_keys):
    requested = sorted({
        str(key or "").strip()
        for key in selected_keys or []
        if str(key or "").strip()
    })
    if not requested:
        raise HandlingCapabilityAuthorityError("HANDLING_CAPABILITY_SELECTION_EMPTY")
    unknown = sorted(set(requested) - set(catalog))
    if unknown:
        raise HandlingCapabilityAuthorityError(
            "HANDLING_CAPABILITY_UNKNOWN:" + ",".join(unknown)
        )
    unselectable = sorted(
        key
        for key in requested
        if not catalog[key]["native_capability_group_xmlids"]
    )
    if unselectable:
        raise HandlingCapabilityAuthorityError(
            "HANDLING_CAPABILITY_WITHOUT_NATIVE_GROUPS:" + ",".join(unselectable)
        )
    roots = sorted({
        group_xmlid
        for key in requested
        for group_xmlid in catalog[key]["native_capability_group_xmlids"]
    })
    industry = sorted({
        capability
        for key in requested
        for capability in catalog[key]["industry_capabilities"]
    })
    facts = OrderedDict()
    for key in requested:
        row = catalog[key]
        facts[key] = {
            "label": str(row.get("label") or key),
            "description": str(row.get("description") or ""),
            "owner_center": str(row.get("owner_center") or ""),
            "industry_capabilities": list(row["industry_capabilities"]),
            "native_capability_group_xmlids": list(
                row["native_capability_group_xmlids"]
            ),
            "entry_scene_keys": list(row["entry_scene_keys"]),
        }
    return {
        "handling_capability_keys": requested,
        "handling_capability_facts": dict(facts),
        "industry_capabilities": industry,
        "native_capability_group_xmlids": roots,
    }


def handling_capabilities_for_groups(catalog, group_xmlids):
    closure = {
        str(group or "").strip()
        for group in group_xmlids or []
        if str(group or "").strip()
    }
    return [
        key
        for key, row in catalog.items()
        if row["native_capability_group_xmlids"]
        and set(row["native_capability_group_xmlids"]) <= closure
    ]


def validate_handling_admission(*, product_entry_scenes, admitted_menu_xmlids):
    """Validate the project/product-owned Scene admission step."""
    product_entry_scenes = {
        str(menu_xmlid or "").strip(): str(scene_key or "").strip()
        for menu_xmlid, scene_key in (product_entry_scenes or {}).items()
        if str(menu_xmlid or "").strip()
    }
    admitted = {
        str(menu_xmlid or "").strip()
        for menu_xmlid in admitted_menu_xmlids or []
        if str(menu_xmlid or "").strip()
    }
    missing_scene_identity = sorted(
        menu_xmlid
        for menu_xmlid, scene_key in product_entry_scenes.items()
        if not scene_key
    )
    unadmitted = sorted(set(product_entry_scenes) - admitted)
    orphaned = sorted(admitted - set(product_entry_scenes))
    duplicate_scene_keys = sorted({
        scene_key
        for scene_key in product_entry_scenes.values()
        if scene_key and list(product_entry_scenes.values()).count(scene_key) > 1
    })
    return {
        "missing_scene_identity": missing_scene_identity,
        "unadmitted_product_entries": unadmitted,
        "admitted_non_product_entries": orphaned,
        "duplicate_scene_identity": duplicate_scene_keys,
        "product_entry_count": len(product_entry_scenes),
        "admitted_entry_count": len(admitted),
    }
