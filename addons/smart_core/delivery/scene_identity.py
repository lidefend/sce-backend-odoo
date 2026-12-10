"""Provider-neutral native Scene identity rules."""
from __future__ import annotations

import re


def _text(value):
    return str(value or "").strip()


def _to_int(value):
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def scene_identity_component(value):
    value = _text(value)
    if re.fullmatch(r"[a-z0-9_]+", value) and not value.startswith("x0_"):
        return value
    return "x0_" + value.encode("utf-8").hex()


def native_scene_key_from_target(target):
    target = target if isinstance(target, dict) else {}
    menu_xmlid = _text(target.get("menu_xmlid"))
    if menu_xmlid:
        owner, _, tail = menu_xmlid.partition(".")
        return "entry.%s.%s" % (
            scene_identity_component(owner or "odoo"),
            scene_identity_component(tail or menu_xmlid),
        )
    action_xmlid = _text(target.get("action_xmlid"))
    if action_xmlid and _to_int(target.get("menu_id")):
        return "entry.runtime.menu_%s.action_%s" % (
            _to_int(target.get("menu_id")),
            action_xmlid.encode("utf-8").hex(),
        )
    if action_xmlid:
        owner, _, tail = action_xmlid.partition(".")
        return "entry.%s.%s" % (
            scene_identity_component(owner or "odoo"),
            scene_identity_component(tail or action_xmlid),
        )
    return "entry.runtime.menu_%s_action_%s" % (
        _to_int(target.get("menu_id")),
        _to_int(target.get("action_id")),
    )


def native_delegate_scene_key(
    *,
    menu_id=0,
    action_id=0,
    menu_xmlid="",
    action_xmlid="",
):
    """Return the single stable Scene identity for a native entry."""
    return native_scene_key_from_target({
        "menu_id": _to_int(menu_id),
        "action_id": _to_int(action_id),
        "menu_xmlid": _text(menu_xmlid),
        "action_xmlid": _text(action_xmlid),
    })
