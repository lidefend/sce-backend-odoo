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


def _decode_scene_identity_component(value):
    value = _text(value)
    if not value.startswith("x0_"):
        return value
    try:
        decoded = bytes.fromhex(value[3:]).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return ""
    return decoded if decoded and "\x00" not in decoded else ""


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


def native_delegate_reference_from_scene_key(scene_key):
    """Reverse one stable native-delegate Scene key into an exact lookup reference."""
    key = _text(scene_key)
    match = re.fullmatch(r"entry\.runtime\.menu_(\d+)_action_(\d+)", key)
    if match:
        return {
            "menu_id": _to_int(match.group(1)),
            "action_id": _to_int(match.group(2)),
            "action_xmlid": "",
        }
    match = re.fullmatch(r"entry\.runtime\.menu_(\d+)\.action_([0-9a-f]+)", key)
    if match:
        try:
            action_xmlid = bytes.fromhex(match.group(2)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return {}
        return {
            "menu_id": _to_int(match.group(1)),
            "action_id": 0,
            "action_xmlid": _text(action_xmlid),
        }
    if not key.startswith("entry."):
        return {}
    module, separator, name = key[len("entry."):].partition(".")
    module = _decode_scene_identity_component(module)
    name = _decode_scene_identity_component(name)
    if not separator or not module or not name or module == "runtime":
        return {}
    return {
        "menu_id": 0,
        "action_id": 0,
        # The stable form does not encode the referenced model.
        "xmlid": f"{module}.{name}",
    }
