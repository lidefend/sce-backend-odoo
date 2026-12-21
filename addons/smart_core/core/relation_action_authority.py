"""Publish and revalidate a record-bound relation route from a delivered form."""

import json


def positive_relation_id(value):
    # IDs in this browser protocol are exact JS-safe integers, never coercions.
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return 0
    if isinstance(value, str) and (len(value) > 16 or not value.isascii() or not value.isdecimal() or value.startswith('0')):
        return 0
    parsed = int(value) if value else 0
    return parsed if 0 < parsed <= 9007199254740991 else 0


def relation_menu_id(value):
    if type(value) is int and value == 0:
        return 0
    return positive_relation_id(value) or None


def _source_context(entry, parent):
    requirements = entry.get("context_requirements") or {}
    if not requirements:
        return {}
    if requirements.get("record_model") != parent._name:
        return None

    context = {}
    for query_key, field_key in (
        ("record_query", None),
        ("company_query", "record_company_field"),
        ("selected_record_query", "record_selected_context_field"),
    ):
        name = requirements.get(query_key)
        if not name:
            continue
        if name in {"action_id", "menu_id", "relation_origin", "work_item_origin", "model", "record_id"}:
            return None
        if field_key is None:
            value = parent.id
        else:
            field_name = requirements.get(field_key)
            field = parent._fields.get(field_name)
            if not field or field.type != "many2one":
                return None
            if field_name not in parent.check_field_access_rights("read", [field_name]):
                return None
            value = parent[field_name].id
        if value:
            context[name] = value
    if any(key not in context for key in requirements.get("required_query") or []):
        return None
    return context


def _entry_source(contract, action_id, menu_id, parent, published_entries):
    scene = contract.get("sceneEnvelope") or {}
    identity = scene.get("identity") or {}
    scene_key = identity.get("key") if identity.get("sourceAuthority") == "effective_scene_declaration" else None
    target = scene.get("nativeTarget") or {}
    if scene_key and (
        target.get("model") != parent._name
        or positive_relation_id(target.get("actionId")) != action_id
        or (positive_relation_id(target.get("menuId")) or 0) != menu_id
    ):
        return None
    return resolve_relation_entry(parent, action_id, menu_id, scene_key, published_entries)


def resolve_relation_entry(parent, action_id, menu_id, scene_key, published_entries):
    """Resolve the existing published entry for delivery or an individual operation."""
    if not action_id:
        return None
    matching = [
        row for row in published_entries
        if row.get("model") == parent._name
        and positive_relation_id(row.get("action_id")) == action_id
        and (positive_relation_id(row.get("menu_id")) or 0) == menu_id
        and row.get("allowed") is not False and row.get("allowed_operation") != "none"
    ]
    if scene_key:
        matching = [
            row for row in matching
            if row.get("scene_key") == scene_key
            or any(ref.get("scene_key") == scene_key for ref in row.get("scene_references") or [])
        ]
    if len(matching) != 1:
        return None
    context = _source_context(matching[0], parent)
    if context is None:
        return None
    source = {"kind": "menu" if menu_id else "action", "action_id": action_id, "menu_id": menu_id}
    if scene_key:
        source.update(kind="scene", scene_key=scene_key)
    return source, context


def _form_fields(nodes, visibility):
    for node in nodes or []:
        if not isinstance(node, dict):
            continue
        is_field = node.get("type") == "field"
        status_id = node.get("widgetId" if is_field else "containerId")
        visible = visibility.get(status_id)
        if visible is False or (visible is None and (
            node.get("invisible") is True or (node.get("modifiers") or {}).get("invisible") not in (None, False)
        )):
            continue
        if is_field:
            # Child subviews have their own record and occurrence namespace.
            yield node
        else:
            yield from _form_fields(node.get("children"), visibility)


def _relation_fields(contract):
    status_contract = contract.get("statusContract") or {}
    visibility = {
        status.get(id_key): status.get("visible")
        for status_key, id_key in (("widgetStatus", "widgetId"), ("containerStatus", "containerId"))
        for status in status_contract.get(status_key) or []
        if status.get(id_key)
    }
    return _form_fields((contract.get("layoutContract") or {}).get("containerTree"), visibility)


def _can_read(contract):
    return (contract.get("statusContract", {}).get("globalStatus", {})
            .get("effectiveRecordCapabilities", {}).get("read") is True)


def project_relation_origins(contract, *, parent, action_id, menu_id, published_entries):
    page = contract.get("pageInfo") or {}
    if (not parent or page.get("viewType") != "form"
            or page.get("model") != parent._name or not _can_read(contract)):
        return
    resolved = _entry_source(contract, action_id, menu_id, parent, published_entries)
    if not resolved:
        return
    source, context = resolved
    for node in _relation_fields(contract):
        field_info = node.get("fieldInfo") or {}
        entry = field_info.get("relation_entry") or field_info.get("relationEntry")
        occurrence = (node.get("nativeIdentity") or {}).get("occurrenceKey")
        if not (entry and occurrence and entry.get("can_read") is True and entry.get("can_open") is True):
            continue
        target_action_id = positive_relation_id(entry.get("action_id"))
        field_name = node.get("name")
        native_field = parent._fields.get(field_name)
        if not target_action_id or not native_field or getattr(native_field, "comodel_name", None) != entry.get("model"):
            continue
        field_info["relation_origin"] = {
            "model": parent._name, "record_id": parent.id, "field": field_name,
            "occurrence_key": occurrence, "source": source, "context": context,
            "target": {"model": entry["model"], "action_id": target_action_id,
                       "menu_id": positive_relation_id(entry.get("menu_id")) or 0},
        }


def validate_relation_action_origin(env, origin, *, model, record_id, load_contract, validate_entry,
                                    target_action_id=None, target_menu_id=None):
    def require(condition, reason):
        if not condition:
            raise ValueError(reason)

    require(isinstance(origin, dict), "ACTION_RELATION_ORIGIN_MISSING")
    source, target = origin.get("source"), origin.get("target")
    parent_model, field_name = origin.get("model"), origin.get("field")
    parent_id = positive_relation_id(origin.get("record_id"))
    require(isinstance(source, dict) and isinstance(target, dict) and isinstance(parent_model, str)
            and isinstance(field_name, str) and parent_id and positive_relation_id(record_id),
            "ACTION_RELATION_ORIGIN_INCOMPLETE")
    action_id, menu_id = positive_relation_id(source.get("action_id")), relation_menu_id(source.get("menu_id"))
    kind, scene_key = source.get("kind"), source.get("scene_key")
    require(action_id and (
        (kind == "menu" and menu_id and scene_key is None)
        or (kind == "action" and menu_id == 0 and scene_key is None)
        or (kind == "scene" and menu_id is not None and isinstance(scene_key, str) and scene_key)
    ), "ACTION_RELATION_ORIGIN_INCOMPLETE")
    declared_action = positive_relation_id(target.get("action_id"))
    declared_menu = relation_menu_id(target.get("menu_id"))
    require(target.get("model") == model and declared_action and declared_menu is not None
            and (target_action_id is None or target_action_id == declared_action)
            and (target_menu_id is None or target_menu_id == declared_menu),
            "ACTION_RELATION_TARGET_MISMATCH")
    require(parent_model in env, "ACTION_RELATION_PARENT_NOT_FOUND")
    parent = env[parent_model].browse(parent_id).exists()
    require(bool(parent), "ACTION_RELATION_PARENT_NOT_FOUND")
    parent.check_access_rights("read")
    parent.check_access_rule("read")
    field = parent._fields.get(field_name)
    require(field and field.type in ("many2one", "one2many", "many2many")
            and field.comodel_name == model, "ACTION_RELATION_FIELD_MISMATCH")
    parent.check_field_access_rights("read", [field_name])
    require(record_id in parent[field_name].ids, "ACTION_RELATION_RECORD_MISMATCH")
    if kind != "scene":
        require(validate_entry(source, parent), "ACTION_RELATION_ENTRY_DENIED")
    contract = load_contract(model=parent_model, record_id=parent_id, action_id=action_id, menu_id=menu_id,
                             scene_key=scene_key or "")
    require(_can_read(contract), "ACTION_RELATION_PARENT_CONTRACT_DENIED")
    expected = json.dumps(origin, sort_keys=True)
    for node in _relation_fields(contract):
        projected = (node.get("fieldInfo") or {}).get("relation_origin")
        if projected and json.dumps(projected, sort_keys=True) == expected:
            return declared_action, declared_menu
    raise ValueError("ACTION_RELATION_OPEN_NOT_AUTHORIZED")


def validate_published_relation_entry(authority, source, parent, dispatch):
    resolved = _entry_source({}, source["action_id"], source["menu_id"], parent, authority)
    if not resolved:
        return False
    _, context = resolved
    result = dispatch({"action_id": source["action_id"], "menu_id": source["menu_id"], **context})
    envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
    data = (envelope.get("data") or {}) if isinstance(envelope, dict) else {}
    return (isinstance(envelope, dict) and envelope.get("ok") is True and data.get("allowed") is True
            and data.get("action_id") == source["action_id"] and data.get("menu_id") == source["menu_id"]
            and data.get("model") == parent._name)
