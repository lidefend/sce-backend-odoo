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


def principal_primary_menu_xmlids(env):
    """Project precise primary entries for independent duties in the approved scope."""
    from .scenario_surface_projection import load_published_runtime_surface

    user = env.user
    company_id = env.company.id
    grants = [
        facts for companies, strategies, facts in user._sc_business_role_grants()
        if company_id in companies and strategies and (facts or {}).get("capability_group_xmlids")
    ]
    if not grants:
        return []

    variation_model = "sc.site.variation"
    settlement_model = "sc.settlement.order"
    settlement_xmlid = "smart_construction_core.group_sc_cap_settlement_user"
    settlement_allowed = user.has_group(settlement_xmlid) and any(
        settlement_xmlid in facts["capability_group_xmlids"] for facts in grants
    )
    native_variation_acls = user._sc_role_scope_native_acls(variation_model)
    effective_groups = set(user.groups_id.ids)
    variation_groups = set()
    for facts in grants:
        selected = {
            group.id for xmlid in facts["capability_group_xmlids"]
            if (group := env.ref(xmlid, raise_if_not_found=False)) and group._name == "res.groups"
        }
        variation_groups.update(
            group_id for acl_id, model, group_id, readable, *_ in facts.get("acl", ())
            if model == variation_model and readable
            and group_id in selected and group_id in effective_groups
            and native_variation_acls.get((acl_id, model, group_id), (False,))[0]
        )
    if not variation_groups and not settlement_allowed:
        return []

    # Only direct duties qualify. Implied groups are used below to match the
    # same selected duty to its native action, never to discover a new duty.
    variation_duties = env["res.groups"].sudo().browse(sorted(variation_groups))
    action_group_ids = [
        set((group | group.trans_implied_ids).ids) for group in variation_duties
    ]
    models_by_scene = {
        "project.delivery_record": variation_model,
        "resource.subcontract": variation_model,
        "contract.settlement": settlement_model,
    }
    surface = load_published_runtime_surface(env) or {}
    entries = []
    for scene in surface.get("scenarios", ()):
        model = models_by_scene.get(scene.get("key"))
        if not model or not scene.get("active"):
            continue
        for xmlid in (scene.get("intents") or {}).get("handle", ()):
            menu = env.ref(xmlid, raise_if_not_found=False)
            if not menu or menu._name != "ir.ui.menu":
                continue
            action = menu.sudo().action
            if not action or action._name != "ir.actions.act_window" or action.res_model != model:
                continue

            if model == settlement_model:
                # Preserve the existing settlement overlay's duty and subtype scope.
                if not settlement_allowed:
                    continue
                try:
                    context = literal_eval(action.context or "{}")
                except (SyntaxError, ValueError):
                    continue
                if not isinstance(context, dict) or context.get("default_settlement_type") not in {"in", "out"}:
                    continue
            elif not any(
                group_ids.intersection(action.groups_id.ids) for group_ids in action_group_ids
            ):
                continue
            entries.append(xmlid)
    return list(dict.fromkeys(entries))
