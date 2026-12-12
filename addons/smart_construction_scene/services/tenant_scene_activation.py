# -*- coding: utf-8 -*-
"""Pure tenant scene activation decisions.

Keeps PRODUCT_RELEASED (product publication) and TENANT_ENABLED (enterprise
choice) separate. It never stores ROLE_ASSIGNED or USER_ACCESSIBLE: role
applicability is projected from the existing role candidate maps, and user
reachability is computed at runtime by Navigation Authority + ACL/Record Rules.
"""
from __future__ import annotations

from typing import Any


ENTERPRISE_SETUP_CODE = "enterprise.setup"
ENABLEMENT_PARAM_PREFIX = "sc.scene.tenant.enablement."
ENABLEMENT_STORAGE_SOURCE = "ir.config_parameter"


def enablement_param_key(company_id, scene_key) -> str:
    return f"{ENABLEMENT_PARAM_PREFIX}{int(company_id)}.{str(scene_key or '').strip()}"


def _enablement_param_key(company_id, scene_key) -> str:
    """Backward-compatible key helper."""
    return enablement_param_key(company_id, scene_key)


def _enabled_config_value(value) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def read_tenant_enablements(env, company_id, scene_keys) -> dict[str, bool]:
    """Read one company's native decisions and remaining legacy rows in batches."""
    by_parameter = {enablement_param_key(company_id, key): key for key in scene_keys}
    if not by_parameter:
        return {}
    rows = env["ir.config_parameter"].sudo().search_read(
        [("key", "in", list(by_parameter))], ["key", "value"],
    )
    decisions = {
        by_parameter[row["key"]]: _enabled_config_value(row["value"])
        for row in rows
        if row["value"]
    }
    missing = set(by_parameter.values()) - decisions.keys()
    if missing and "sc.scene.company.enablement" in env:
        rows = env["sc.scene.company.enablement"].sudo().search_read(
            [("company_id", "=", company_id), ("scene_key", "in", sorted(missing))],
            ["scene_key", "enabled"],
        )
        decisions.update({row["scene_key"]: bool(row["enabled"]) for row in rows})
    return decisions


def read_tenant_enablement(env, company_id, scene_key) -> bool:
    """Read the tenant enablement decision from the governed native config."""
    if env is None:
        return False
    try:
        value = env["ir.config_parameter"].sudo().get_param(
            enablement_param_key(company_id, scene_key)
        )
        if value:
            return _enabled_config_value(value)
    except Exception:
        pass
    # Legacy compatibility read: existing enablement records remain authoritative
    # until they are migrated to the native config carrier. Read-only.
    try:
        record = env["sc.scene.company.enablement"].sudo().search(
            [("company_id", "=", int(company_id)), ("scene_key", "=", str(scene_key or "").strip())],
            limit=1,
        )
        return bool(record.enabled) if record else False
    except Exception:
        return False


def write_tenant_enablement(env, company_id, scene_key, enabled: bool) -> None:
    """Record the tenant enablement decision in the governed native config."""
    if env is None:
        return
    env["ir.config_parameter"].sudo().set_param(
        enablement_param_key(company_id, scene_key), "1" if enabled else "0"
    )
    # Odoo caches ``get_param`` at registry level. The write may clear the cache
    # before the row is flushed, so another request can repopulate the old value.
    # Clear once more after the write has completed; the handler's immediate
    # authoritative readback must observe the value committed by this request.
    registry = getattr(env, "registry", None)
    clear_cache = getattr(registry, "clear_cache", None)
    if callable(clear_cache):
        clear_cache()


def resolve_scene_menu(scene_key: str, entries: list[dict[str, Any]] | None = None) -> str:
    """Map a scene key to the product entry's current native menu."""
    key = str(scene_key or "").strip()
    if not key:
        return ""
    from odoo.addons.smart_construction_scene.services.product_scene_entry_projection import (
        resolve_scene_menu as resolve_product_scene_menu,
    )
    product_menu = resolve_product_scene_menu(key)
    if product_menu:
        return product_menu
    if entries is None:
        from odoo.addons.smart_construction_scene.profiles.scene_registry_content import (
            list_scene_entries,
        )
        entries = list_scene_entries()
    for entry in entries:
        if not isinstance(entry, dict) or str(entry.get("code") or entry.get("key") or "").strip() != key:
            continue
        target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
        return str(target.get("menu_xmlid") or "").strip()
    return ""


def resolve_entry_release_state(entry: dict[str, Any], release_state_by_menu: dict[str, str]) -> str:
    """Read standard-edition qualification from the entry's published menu binding.

    Scene version lifecycle values are deliberately not inputs to this decision.
    Unknown or menu-less entries cannot acquire release qualification here.
    """
    target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
    menu_xmlid = str(target.get("menu_xmlid") or "").strip()
    return str(release_state_by_menu.get(menu_xmlid) or "").strip() if menu_xmlid else ""


def resolve_entry_surface(entry: dict[str, Any], surface_index: dict | None) -> dict | None:
    """Read business grouping by menu binding, never by legacy scene-key equality.

    This is descriptive projection only. It must not translate or broaden a
    company's persisted enablement decision to the business scenario group.
    """
    scene_key = str(entry.get("code") or entry.get("key") or "").strip()
    from odoo.addons.smart_construction_scene.services.product_scene_entry_projection import (
        resolve_scene_menu,
    )
    menu_xmlid = resolve_scene_menu(scene_key)
    if not menu_xmlid:
        target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
    location = (surface_index or {}).get(menu_xmlid)
    return dict(location) if location else None


def published_business_scene_keys(env, release_state_by_menu=None) -> set[str]:
    """Resolve the published business catalog once for a recordset."""
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import load_runtime_surface
    from odoo.addons.smart_construction_scene.services.business_scene_enablement import BUSINESS_PREFIX, business_catalog
    surface = load_runtime_surface(env)
    if release_state_by_menu is None and not surface.get("runtime_scope"):
        from odoo.addons.smart_construction_core.services.product_menu_source import load_published_menu_release_states
        release_state_by_menu = load_published_menu_release_states(env)
    return {
        BUSINESS_PREFIX + row["scene_key"]
        for row in business_catalog(surface, release_state_by_menu or {}, {})
        if row["product_released"]
    }


def resolve_product_released(
    scene_key: str,
    *,
    env=None,
    entries: list[dict[str, Any]] | None = None,
    release_state_by_menu: dict[str, str] | None = None,
) -> bool:
    """Whether the product publishes the scene's menu for the standard edition."""
    from odoo.addons.smart_construction_scene.services.business_scene_enablement import BUSINESS_PREFIX
    if scene_key.startswith(BUSINESS_PREFIX):
        return scene_key in published_business_scene_keys(env, release_state_by_menu)
    menu_xmlid = resolve_scene_menu(scene_key, entries=entries)
    if not menu_xmlid:
        return False
    if release_state_by_menu is None:
        from odoo.addons.smart_construction_core.services.product_menu_source import (
            load_published_menu_release_states,
        )
        release_state_by_menu = load_published_menu_release_states(env)
    return resolve_entry_release_state({"target": {"menu_xmlid": menu_xmlid}}, release_state_by_menu) == "released"


def decide_tenant_enablement(
    *,
    product_released: bool,
    currently_enabled: bool,
    requested: bool,
) -> tuple[bool, bool]:
    """Return ``(allowed, next_enabled)``.

    - A preview (not product-released) scene can never be tenant-enabled.
    - Disable is always allowed and never touches business facts.
    - Enable/disable is idempotent: a no-op is allowed and yields no change.
    """
    if requested and not product_released:
        return (False, currently_enabled)
    return (True, requested)
