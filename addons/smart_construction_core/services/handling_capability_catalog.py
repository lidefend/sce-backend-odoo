"""Project product handling capabilities from maintained business scenarios.

Industry capabilities are native selectable capability groups. A product
handling capability is the stable scenario code that composes existing native
entries. Role authorization selects handling capabilities; this service expands
them into the underlying native capability groups. It never grants access or
reimplements Odoo ACL/record-rule execution.
"""
from __future__ import annotations

from odoo import _
from odoo.addons.smart_core.delivery.handling_capability_authority import (
    handling_capabilities_for_groups as platform_handling_capabilities_for_groups,
    prepare_handling_catalog,
    resolve_handling_capabilities as platform_resolve_handling_capabilities,
)


def _text(value):
    return str(value or "").strip()


def _xmlid(record):
    return _text(record.get_external_id().get(record.id))


def _menu_chain(menu):
    Menu = menu.env["ir.ui.menu"]
    menu_ids = set()
    pending = list(menu)
    while pending:
        current = pending.pop()
        if not current or current.id in menu_ids:
            continue
        menu_ids.add(current.id)
        pending.append(current.parent_id)
    return Menu.browse(sorted(menu_ids))


def _scenario_group_authority(scenario):
    entry_menus = scenario.entry_ids.mapped("menu_id")
    menus = _menu_chain(entry_menus)
    action_groups = scenario.env["res.groups"]
    for menu in menus:
        action = menu.action
        if action:
            action_groups |= action.groups_id
    roots = menus.mapped("groups_id") | action_groups
    roots = roots.filtered("sc_business_capability_selectable")
    closure = roots | roots.trans_implied_ids
    capability_groups = closure.filtered("sc_business_capability_selectable")
    capability_codes = sorted({
        _text(group.sc_business_capability_code)
        for group in capability_groups
        if _text(group.sc_business_capability_code)
    })
    root_xmlids = sorted({xmlid for group in roots if (xmlid := _xmlid(group))})
    closure_xmlids = sorted({
        xmlid for group in closure if (xmlid := _xmlid(group))
    })
    facts = {
        code: {
            "group_xmlid": _xmlid(group),
            "label": _text(group.sc_business_capability_label) or group.name,
            "description": _text(group.sc_business_capability_description),
            "surface": _text(group.sc_business_capability_surface),
        }
        for group in capability_groups
        for code in [_text(group.sc_business_capability_code)]
        if code
    }
    return {
        "native_capability_group_xmlids": root_xmlids,
        "native_capability_closure_xmlids": closure_xmlids,
        "industry_capabilities": capability_codes,
        "industry_capability_facts": facts,
        "entry_xmlids": sorted({
            xmlid for menu in entry_menus if (xmlid := _xmlid(menu))
        }),
    }


def _product_scene_projection(env):
    policy = env["sc.product.policy"].sudo().search(
        [("product_key", "=", "construction.standard"), ("active", "=", True)],
        limit=1,
    )
    by_menu = {}
    released = set()
    for group in policy.menu_groups or []:
        for menu in group.get("menus") or []:
            menu_xmlid = _text(menu.get("menu_xmlid"))
            scene_key = _text(
                menu.get("scene_key") or menu.get("target_scene_key")
            )
            if menu_xmlid and scene_key:
                by_menu[menu_xmlid] = scene_key
                if _text(menu.get("release_state")) == "released":
                    released.add(scene_key)
    return by_menu, released


def handling_capability_catalog(
    env,
    *,
    include_unselectable=False,
    published_only=True,
):
    """Return product handling capabilities from maintained scenarios."""
    scenario_model = env["sc.product.scenario"].sudo().with_context(
        active_test=False
    )
    scenarios = scenario_model.search(
        [("active", "=", True)],
        order="sequence, id",
    )
    rows = []
    scene_by_menu, released_scenes = _product_scene_projection(env)
    for scenario in scenarios:
        if not scenario.entry_ids:
            continue
        authority = _scenario_group_authority(scenario)
        authority["entry_scene_keys"] = sorted({
            scene_by_menu[xmlid]
            for xmlid in authority["entry_xmlids"]
            if xmlid in scene_by_menu
        })
        if len(authority["entry_scene_keys"]) != len(authority["entry_xmlids"]):
            raise ValueError(
                _("产品办理能力存在未场景化入口：%s") % scenario.code
            )
        if published_only and not set(authority["entry_scene_keys"]) <= released_scenes:
            continue
        if not authority["native_capability_group_xmlids"] and not include_unselectable:
            continue
        rows.append(
            {
                "key": scenario.code,
                "label": scenario.name,
                "description": _text(scenario.description),
                "owner_center": _text(scenario.owner_center),
                "sequence": int(scenario.sequence or 10),
                **authority,
            }
        )
    return list(prepare_handling_catalog(rows).values())


def handling_capability_index(env):
    return {
        row["key"]: row
        for row in handling_capability_catalog(env, include_unselectable=True)
    }


def selectable_handling_capability_keys(env):
    return {
        row["key"]
        for row in handling_capability_catalog(env)
    }


def resolve_handling_capabilities(env, keys):
    return platform_resolve_handling_capabilities(
        handling_capability_index(env),
        keys,
    )


def handling_capabilities_for_groups(env, group_xmlids, *, catalog=None):
    """Return complete handling capabilities covered by one native group set."""
    groups = env["res.groups"].sudo().browse()
    for xmlid in group_xmlids or []:
        group = env.ref(xmlid, raise_if_not_found=False)
        if group and str(getattr(group, "_name", "")) == "res.groups":
            groups |= group
    closure_xmlids = {
        _xmlid(group) for group in (groups | groups.trans_implied_ids)
    }
    prepared = prepare_handling_catalog(
        catalog if catalog is not None else handling_capability_catalog(env)
    )
    return platform_handling_capabilities_for_groups(
        prepared,
        closure_xmlids,
    )
