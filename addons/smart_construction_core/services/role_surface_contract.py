# -*- coding: utf-8 -*-
"""Role entry and landing projection from existing product facts.

The released role landing policy is declarative contract data
(``formal_business_product_menu_policy.v1`` -> ``products[].role_surface``).
Landing stays owned by the product contract. Authorized duty entries
reuse the published scenario declaration and the reader's effective grants.

Runtime reads stay fail-safe: when the contract cannot be read the projection
returns no overlay, and the P0 identity resolver still guarantees the
platform-safe landing scene, so a user can never be sent to a scene the
published route authority does not grant.
"""

from __future__ import annotations

from ast import literal_eval
from typing import Any

from odoo.addons.smart_core.delivery.scene_identity import (
    native_delegate_reference_from_scene_key,
    native_delegate_scene_key,
)
from odoo.addons.smart_construction_core.services.locked_menu_policy_contract import (
    PLATFORM_SAFE_LANDING_SCENE,
    REQUIRED_PRODUCT_KEYS,
    LockedMenuPolicyContractError,
    role_landing_candidates,
)

SOURCE_KIND = "formal_product_role_surface_contract_projection"
SOURCE_AUTHORITIES = ("sc.edition.release.snapshot.policy.role_surface",)
NO_BUSINESS_FACT_AUTHORITY = True
PROVIDER_KEY = "role_surface_contract"

def load_role_surface_contract(env=None, *, published=True, load_contract=None) -> dict:
    """Read role landing declarations from the active database publication."""
    result: dict[str, Any] = {"status": "unavailable", "reason": "database_role_facts_unavailable"}
    try:
        from .role_catalog_contract import load_database_role_contract
        contract = load_contract() if load_contract is not None else load_database_role_contract(env, published=published)
        declared: dict[str, list[str]] = {}
        for product_key in contract['products']:
            for role_code, candidates in role_landing_candidates(contract, product_key).items():
                declared[role_code] = list(candidates)
        result = {
            "status": "ok",
            "sha256": contract.get("sha256"),
            "path": contract.get("path"),
            "roles": declared,
        }
    except LockedMenuPolicyContractError as exc:
        result = {"status": "unavailable", "reason": exc.code, "detail": exc.detail}
    except Exception as exc:  # pragma: no cover - defensive, never break login
        result = {"status": "unavailable", "reason": type(exc).__name__}
    return result


def apply_contract_role_landing(role_surface_overrides: dict | None, env=None, *, load_contract=None) -> tuple[dict, dict]:
    """Overlay the contract-declared landing candidates onto the provider slot.

    Returns the overlaid overrides plus a projection receipt for diagnostics.
    """
    base: dict[str, dict] = {}
    for role_code, role_meta in (role_surface_overrides or {}).items():
        role_key = str(role_code or "").strip()
        if not role_key:
            continue
        base[role_key] = dict(role_meta) if isinstance(role_meta, dict) else {}

    contract = load_role_surface_contract(env, load_contract=load_contract)
    declared = contract.get("roles") if isinstance(contract.get("roles"), dict) else {}
    overlaid: list[str] = []
    for role_code, candidates in declared.items():
        role_key = str(role_code or "").strip()
        if not role_key or not candidates:
            continue
        target = base.setdefault(role_key, {})
        if list(target.get("landing_scene_candidates") or []) != list(candidates):
            target["landing_scene_candidates"] = list(candidates)
            overlaid.append(role_key)

    receipt = {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "provider_key": PROVIDER_KEY,
        "contract_status": contract.get("status"),
        "contract_sha256": contract.get("sha256"),
        "contract_reason": contract.get("reason"),
        "declared_role_count": len(declared),
        "overlaid_roles": sorted(overlaid),
        "platform_safe_landing_scene": PLATFORM_SAFE_LANDING_SCENE,
    }
    return base, receipt


def _handling_entry_scene_keys(facts):
    """Return exact entries from a selected scene, or None for native duties."""
    # Default snapshots are authored as native duties. Their handling capability
    # coverage, when present, describes a derived display rather than selection.
    if facts.get("source_kind") == "product_default":
        return None
    keys = facts.get("handling_capability_keys") or ()
    rows = facts.get("handling_capability_facts") or {}
    if not keys and not rows:
        return None
    return {
        entry for key in keys
        for entry in (rows.get(key) or {}).get("entry_scene_keys", ())
    }


def _window_action_context(action):
    try:
        context = literal_eval(action.context or "{}")
    except (SyntaxError, ValueError):
        return {}
    return context if isinstance(context, dict) else {}


def variation_handling_scope_domain(env, facts):
    """Bound scene-selected roles to their native variation entry categories."""
    entry_keys = _handling_entry_scene_keys(facts)
    if entry_keys is None:
        return []
    categories = set()
    for entry in entry_keys:
        reference = native_delegate_reference_from_scene_key(entry).get("xmlid")
        menu = env.ref(reference, raise_if_not_found=False) if reference else None
        if not menu or menu._name != "ir.ui.menu":
            continue
        action = menu.sudo().action
        if action and action._name == "ir.actions.act_window" and action.res_model == "sc.site.variation":
            category = _window_action_context(action).get("default_variation_scope")
            if category in ("general", "subcontract"):
                categories.add(category)
    return [("variation_scope", "in", sorted(categories))]


def principal_duty_menu_xmlids(env):
    """Return allowed duties and prevent scene carrier groups from rediscovering them."""
    from .scenario_surface_projection import load_published_runtime_surface

    user = env.user
    company_id = env.company.id
    grants = list(user._sc_business_role_grants())
    if not grants:
        return [], []
    has_scene_grant = any(_handling_entry_scene_keys(facts) is not None for _, _, facts in grants)

    variation_model = "sc.site.variation"
    settlement_model = "sc.settlement.order"
    settlement_xmlid = "smart_construction_core.group_sc_cap_settlement_user"
    material_xmlid = "smart_construction_core.group_sc_cap_material_user"
    equipment_xmlid = "smart_construction_core.group_sc_cap_equipment_user"
    native_duty_by_scene = {
        "supply.procurement": (material_xmlid, None),
        "supply.inventory": (material_xmlid, None),
        "resource.equipment": (equipment_xmlid, ("sc.equipment.plan", "sc.equipment.request")),
    }
    native_variation_acls = user._sc_role_scope_native_acls(variation_model)
    native_duty_xmlids = {xmlid for xmlid, _ in native_duty_by_scene.values()}
    native_duty_groups = {}
    effective_groups = set(user.groups_id.ids)
    qualified_grants = []
    for companies, strategies, facts in grants:
        if company_id not in companies or not strategies:
            continue
        selected_xmlids = facts.get("capability_group_xmlids", ())
        selected = user._sc_resolved_group_ids(selected_xmlids) & effective_groups
        pending = [
            group_id for acl_id, model, group_id, readable, *_ in facts.get("acl", ())
            if model == variation_model and readable and group_id in selected
            and native_variation_acls.get((acl_id, model, group_id), (False,))[0]
        ]
        graph = dict(facts.get("graph", ()))
        variation_groups = set()
        while pending:
            group_id = pending.pop()
            if group_id in graph and group_id not in variation_groups:
                variation_groups.add(group_id)
                pending.extend(graph[group_id])
        settlement_allowed = settlement_xmlid in selected_xmlids and user.has_group(settlement_xmlid)
        explicit_duty_groups = set()
        for xmlid in native_duty_xmlids.intersection(selected_xmlids):
            if xmlid not in native_duty_groups:
                native_duty_groups[xmlid] = user._sc_resolved_group_ids([xmlid])
            explicit_duty_groups.update(native_duty_groups[xmlid] & selected)
        native_duty_acl = {}
        if explicit_duty_groups:
            for acl_id, model, group_id, readable, writable, creatable, *_ in facts.get("acl", ()):
                if group_id in explicit_duty_groups and readable and writable and creatable:
                    native_duty_acl.setdefault((group_id, model), set()).add((acl_id, model, group_id))
        if variation_groups or settlement_allowed or native_duty_acl:
            qualified_grants.append((
                _handling_entry_scene_keys(facts),
                variation_groups & effective_groups,
                settlement_allowed,
                native_duty_acl,
            ))
    if not qualified_grants and not has_scene_grant:
        return [], []

    models_by_scene = {
        "project.delivery_record": variation_model,
        "resource.subcontract": variation_model,
        "contract.settlement": settlement_model,
    }
    surface = load_published_runtime_surface(env) or {}
    entries = []
    denied = []
    live_duty_acls = {}
    for scene in surface.get("scenarios", ()):
        scene_key = scene.get("key")
        model = models_by_scene.get(scene_key)
        duty_xmlid, duty_models = native_duty_by_scene.get(scene_key, (None, None))
        duty_groups = native_duty_groups.get(duty_xmlid)
        if not (model or duty_groups) or not scene.get("active"):
            continue
        for xmlid in (scene.get("intents") or {}).get("handle", ()):
            menu = env.ref(xmlid, raise_if_not_found=False)
            if not menu or menu._name != "ir.ui.menu":
                continue
            action = menu.sudo().action
            if not action or action._name != "ir.actions.act_window":
                continue
            if model and action.res_model != model:
                continue

            if model == settlement_model and _window_action_context(action).get("default_settlement_type") not in ("in", "out"):
                continue
            entry_key = native_delegate_scene_key(menu_xmlid=xmlid)
            action_groups = set(action.groups_id.ids)
            if duty_groups:
                target_model = action.res_model
                if duty_models is not None and target_model not in duty_models:
                    continue
                # Catalog administration is separate from project stock handling.
                if target_model == "sc.material.catalog" or (action_groups and not action_groups & effective_groups):
                    continue
                matching_acls = {
                    identity
                    for scene_keys, _, _, acl in qualified_grants
                    if scene_keys is None or entry_key in scene_keys
                    for group_id in duty_groups
                    for identity in acl.get((group_id, target_model), ())
                }
                if not matching_acls:
                    continue
                if target_model not in live_duty_acls:
                    live_duty_acls[target_model] = user._sc_role_scope_native_acls(target_model)
                live = live_duty_acls[target_model]
                if any(all(live.get(identity, (False,))[:3]) for identity in matching_acls):
                    entries.append(xmlid)
                continue
            if any(
                (scene_keys is None or entry_key in scene_keys)
                and (settlement if model == settlement_model else bool(variation & action_groups))
                for scene_keys, variation, settlement, _ in qualified_grants
            ):
                entries.append(xmlid)
            elif has_scene_grant:
                denied.append(xmlid)
    return list(dict.fromkeys(entries)), list(dict.fromkeys(denied))
