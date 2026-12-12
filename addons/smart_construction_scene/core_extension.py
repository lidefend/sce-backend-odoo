# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Any

from odoo.addons.smart_construction_scene import scene_registry
from odoo.addons.smart_construction_core.services import role_surface_contract as _role_surface_contract
from odoo.addons.smart_construction_core.services import role_catalog_contract as _role_catalog_contract

from odoo.addons.smart_construction_core.core_extension_policy_maps import (
    NAV_ACTION_SCENE_MAP,
    NAV_MENU_SCENE_MAP,
    NAV_MODEL_VIEW_SCENE_MAP,
    ROLE_GROUPS_CAPABILITY_FALLBACK,
    ROLE_GROUPS_EXPLICIT,
    ROLE_PRECEDENCE,
    ROLE_SURFACE_OVERRIDES,
)

SURFACE_NAV_ALLOWLIST = {}

SURFACE_DEEP_LINK_ALLOWLIST = {}

SURFACE_POLICY_DEFAULT_NAME = "construction_pm_v1"
SURFACE_POLICY_DEFAULT_FILE = "docs/product/delivery/v1/construction_pm_v1_scene_surface_policy.json"

CRITICAL_SCENE_TARGET_OVERRIDES = {"workspace.home"}

CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = {}

def _normalize_view_mode(raw: Any) -> str:
    value = str(raw or "").strip().lower()
    if value in {"tree", "list", "kanban"}:
        return "list"
    if value in {"form"}:
        return "form"
    return value


def _load_effective_scene_declarations_for_request(env, request_context=None, *, scene_key=""):
    from odoo.addons.smart_construction_scene.profiles import scene_registry_content

    loader = getattr(
        scene_registry,
        "load_effective_scene_declarations_for_request",
        None,
    )
    if callable(loader):
        options = {"scene_key": scene_key} if scene_key else {}
        declared = loader(env, request_context=request_context, **options)
    else:
        declared = scene_registry.load_effective_scene_declarations(env)
    by_key = {
        str(row.get("code") or row.get("key") or "").strip(): row
        for row in (declared or [])
        if isinstance(row, dict) and str(row.get("code") or row.get("key") or "").strip()
        and (not scene_key or str(row.get("code") or row.get("key") or "").strip() == scene_key)
    }
    # Action-only scenes have a product target action but no native menu
    # carrier, so they do not appear as menu-bound effective declarations.
    # Preserve their canonical target in the same declaration stream; the
    # generic delivery layer can then publish the action as contextual route
    # provenance without inventing a second scene registry.
    for row in scene_registry_content.list_scene_entries():
        if not isinstance(row, dict) or str(row.get("alias_of") or "").strip():
            continue
        key = str(row.get("code") or row.get("key") or "").strip()
        target = row.get("target") if isinstance(row.get("target"), dict) else {}
        if (
            key
            and (not scene_key or key == scene_key)
            and key not in by_key
            and str(target.get("action_xmlid") or "").strip()
            and not str(target.get("menu_xmlid") or "").strip()
        ):
            by_key[key] = row
    return list(by_key.values())


def _derive_nav_scene_maps_from_registry(
    env,
    *,
    request_context=None,
) -> dict[str, dict[Any, str]]:
    # Effective declarations change with imports and published DB versions.
    # The shared result uses registry caching; no independent dbname cache.
    menu_scene_map: dict[str, str] = {}
    action_xmlid_scene_map: dict[str, str] = {}
    model_view_scene_map: dict[tuple[str, str], str] = {}

    try:
        scenes = _load_effective_scene_declarations_for_request(
            env,
            request_context=request_context,
        )
    except Exception:
        scenes = []

    def _claim(scene: dict) -> None:
        scene_key = str(scene.get("code") or scene.get("key") or "").strip()
        if not scene_key:
            return
        target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
        action_xmlid = str(target.get("action_xmlid") or "").strip()
        model = str(target.get("model") or "").strip()
        view_mode = _normalize_view_mode(target.get("view_mode") or target.get("view_type"))

        if menu_xmlid and menu_xmlid not in menu_scene_map:
            menu_scene_map[menu_xmlid] = scene_key
        if action_xmlid and action_xmlid not in action_xmlid_scene_map:
            action_xmlid_scene_map[action_xmlid] = scene_key
        if model and view_mode and (model, view_mode) not in model_view_scene_map:
            model_view_scene_map[(model, view_mode)] = scene_key

    claims = [
        scene
        for scene in (scenes or [])
        if isinstance(scene, dict) and not str(scene.get("alias_of") or "").strip()
    ]
    # Declared canonical owners own the identity; remaining claimants only fill
    # identities no canonical scene claims, and aliases never claim.
    for scene in claims:
        if scene.get("identity_owner"):
            _claim(scene)
    for scene in claims:
        if not scene.get("identity_owner"):
            _claim(scene)

    derived = {
        "menu_scene_map": menu_scene_map,
        "action_xmlid_scene_map": action_xmlid_scene_map,
        "model_view_scene_map": model_view_scene_map,
    }
    return derived


def get_intent_handler_contributions():
    try:
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import (
            ScenarioActivationCatalogGetHandler,
            ScenarioCenterActivationSetHandler,
            ScenarioActivationSetHandler,
            WorkspaceScenarioProjectionGetHandler,
        )
        from odoo.addons.smart_construction_scene.handlers.enterprise_readiness import (
            EnterpriseReadinessDiagnosisGetHandler,
        )
        from odoo.addons.smart_construction_scene.handlers.scenario_dependency import (
            ScenarioDependencyDiagnosisGetHandler,
        )
        return [
            ScenarioActivationCatalogGetHandler,
            ScenarioActivationSetHandler,
            ScenarioCenterActivationSetHandler,
            WorkspaceScenarioProjectionGetHandler,
            EnterpriseReadinessDiagnosisGetHandler,
            ScenarioDependencyDiagnosisGetHandler,
        ]
    except Exception:  # pragma: no cover - keep the loader fail-safe
        return []


def smart_core_register(registry):
    """Register smart_construction_scene intent handlers via the platform loader."""
    if not isinstance(registry, dict):
        return
    for handler_cls in get_intent_handler_contributions():
        intent = getattr(handler_cls, "INTENT_TYPE", "")
        if intent:
            registry[intent] = handler_cls


def _contract_role_surface_overrides() -> dict:
    """Project the versioned contract role landing surface for this provider."""
    overrides, _receipt = _role_surface_contract.apply_contract_role_landing(ROLE_SURFACE_OVERRIDES)
    return overrides


def _contract_role_catalog_maps() -> tuple[dict, dict]:
    """Project the versioned role catalog over this provider's role maps."""
    base = {
        "role_precedence": ROLE_PRECEDENCE,
        "role_groups_explicit": ROLE_GROUPS_EXPLICIT,
        "role_groups_capability_fallback": ROLE_GROUPS_CAPABILITY_FALLBACK,
        "role_meta": {
            role: {
                key: meta[key]
                for key in ("label", "identity_role", "exclusive_surface")
                if key in meta
            }
            for role, meta in ROLE_SURFACE_OVERRIDES.items()
            if isinstance(meta, dict)
        },
        "capability_role_codes": (),
        "capability_fallback_order": (),
        "synthetic_role_codes": (),
    }
    return _role_catalog_contract.apply_contract_role_catalog(base)


def smart_core_identity_profile(env):
    del env
    role_catalog_maps, _receipt = _contract_role_catalog_maps()
    return {
        "role_surface_map": _contract_role_surface_overrides(),
        "role_groups_explicit": role_catalog_maps.get("role_groups_explicit") or ROLE_GROUPS_EXPLICIT,
        "role_groups_capability_fallback": role_catalog_maps.get("role_groups_capability_fallback")
        or ROLE_GROUPS_CAPABILITY_FALLBACK,
        "role_precedence": role_catalog_maps.get("role_precedence") or ROLE_PRECEDENCE,
        "role_meta": role_catalog_maps.get("role_meta") or {},
        "capability_role_codes": role_catalog_maps.get("capability_role_codes") or (),
        "capability_fallback_order": role_catalog_maps.get("capability_fallback_order") or (),
        "synthetic_role_codes": role_catalog_maps.get("synthetic_role_codes") or (),
        "role_catalog_receipt": _receipt,
    }


def smart_core_nav_scene_maps(env, *, request_context=None):
    derived = _derive_nav_scene_maps_from_registry(
        env,
        request_context=request_context,
    )
    # Scene Registry is the dynamic authority. Static Scene maps are retained
    # only as compatibility gaps for data not yet represented in the registry.
    menu_scene_map = dict(NAV_MENU_SCENE_MAP)
    action_xmlid_scene_map = dict(NAV_ACTION_SCENE_MAP)
    model_view_scene_map = dict(NAV_MODEL_VIEW_SCENE_MAP)
    menu_scene_map.update(derived.get("menu_scene_map") or {})
    action_xmlid_scene_map.update(derived.get("action_xmlid_scene_map") or {})
    model_view_scene_map.update(derived.get("model_view_scene_map") or {})
    from odoo.addons.smart_construction_scene.services.product_scene_entry_projection import (
        navigation_scene_maps,
    )
    product_maps = navigation_scene_maps(env)
    menu_scene_map.update(product_maps.get("menu_scene_map") or {})
    action_xmlid_scene_map.update(product_maps.get("action_xmlid_scene_map") or {})
    model_view_scene_map.update(product_maps.get("model_view_scene_map") or {})
    return {
        "menu_scene_map": menu_scene_map,
        "action_xmlid_scene_map": action_xmlid_scene_map,
        "model_view_scene_map": model_view_scene_map,
    }


def smart_core_load_scene_configs(
    env,
    drift=None,
    published_authority=None,
    *,
    request_context=None,
):
    loader = getattr(scene_registry, "load_scene_configs_for_request", None)
    if callable(loader):
        return loader(
            env,
            drift=drift,
            published_authority=published_authority,
            request_context=request_context,
        )
    return scene_registry.load_scene_configs(
        env,
        drift=drift,
        published_authority=published_authority,
    )


def smart_core_has_db_scenes(env):
    return scene_registry.has_db_scenes(env)


def smart_core_get_scene_version(env):
    del env
    return scene_registry.get_scene_version()


def smart_core_get_schema_version(env):
    del env
    return scene_registry.get_schema_version()


def smart_core_surface_nav_allowlist(env):
    del env
    return {str(surface): list(codes) for surface, codes in SURFACE_NAV_ALLOWLIST.items()}


def smart_core_surface_deep_link_allowlist(env):
    del env
    return {str(surface): list(codes) for surface, codes in SURFACE_DEEP_LINK_ALLOWLIST.items()}


def smart_core_surface_policy_default_name(env):
    del env
    return SURFACE_POLICY_DEFAULT_NAME


def smart_core_surface_policy_file_default(env):
    del env
    return SURFACE_POLICY_DEFAULT_FILE


def smart_core_critical_scene_target_overrides(env):
    del env
    return list(CRITICAL_SCENE_TARGET_OVERRIDES)


def smart_core_critical_scene_target_route_overrides(env):
    del env
    return dict(CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES)


def smart_core_delivery_scene_declarations(env, *, request_context=None, scene_key=""):
    """Effective declarations shared with pages, optionally for one Scene."""
    declarations = _load_effective_scene_declarations_for_request(
        env,
        request_context=request_context,
        scene_key=scene_key,
    )
    from odoo.addons.smart_construction_scene.services.product_scene_entry_projection import (
        project_declarations,
    )
    projected = project_declarations(env, declarations)
    return {"declarations": projected} if scene_key else projected


def smart_core_navigation_authority_filter(env, authority, *, request_context=None):
    """Apply tenant-selected scenario composition to route authority.

    This is a scene-layer authority producer, not an initialization rule. It
    consumes native menu/action identities already released by P0, removes
    routes from unselected scenarios, and leaves an explicit composition
    selection for the final scenarioized navigation projection.
    """
    if not isinstance(authority, dict):
        return None
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
        load_runtime_surface,
        runtime_menu_scope,
    )
    from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
        filter_business_authority,
    )

    published_surface = authority.get("business_scene_composition")
    surface = (
        published_surface
        if isinstance(published_surface, dict)
        and isinstance(published_surface.get("scenarios"), list)
        else load_runtime_surface(env)
    )
    index, menu_xmlids_by_id, menu_xmlids_by_action = runtime_menu_scope(env, surface)
    company_id = int(env.company.id or 0)
    # Product release selects the released composition. Native menu, Action and
    # model ACL already decide whether the current user may use an entry. A
    # tenant scene-enablement record must not become a second authorization fact
    # that suppresses every business entry when no such record was created.
    enabled = {
        str(scene.get("key") or "").strip(): bool(scene.get("active", True))
        for scene in surface.get("scenarios") or []
        if str(scene.get("key") or "").strip()
    }
    return filter_business_authority(
        authority,
        surface_index=index,
        enabled=enabled,
        entries=_load_effective_scene_declarations_for_request(
            env,
            request_context=request_context,
        ),
        menu_xmlids_by_id=menu_xmlids_by_id,
        menu_xmlids_by_action=menu_xmlids_by_action,
        company_id=company_id,
    )


def smart_core_extend_system_init(data, env, user):
    del user
    try:
        ext_facts = data.get("ext_facts")
        if not isinstance(ext_facts, dict):
            ext_facts = {}
        module_facts = ext_facts.get("smart_construction_scene")
        if not isinstance(module_facts, dict):
            module_facts = {}

        ext_facts["smart_construction_scene"] = module_facts
        data["ext_facts"] = ext_facts
    except Exception:
        return None
    return None
