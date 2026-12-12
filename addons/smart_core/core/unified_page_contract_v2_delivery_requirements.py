"""Fail-closed checks for semantics the delivered UI must be able to execute.

The JSON schema and TypeScript decoder prove that independently valid fields
have valid shapes.  They cannot, by themselves, prove that a Kanban page has a
renderable title field or that a native row-open action has a record entry.
Those are cross-field delivery requirements owned by the P0 contract producer.
"""
from __future__ import annotations

from typing import Any

from .form_configuration_compiler import FormConfigurationError


ROW_PLACEMENT_WIDGET_ID = "page.row"
RECORD_ENTRY_INTENTS = frozenset({
    "open",
    "handling",
    "explicit_readonly",
    "explicit_edit",
})
WRITE_IMPLYING_RECORD_ENTRY_INTENTS = frozenset({
    "open",
    "handling",
    "explicit_edit",
})
EXPLICIT_ROW_TARGET_KEYS = frozenset({
    "entry_target",
    "route",
    "scene_key",
    "sceneKey",
    "url",
})
NATIVE_FORM_OPEN_ACTIONS = frozenset({
    "action.open_form",
    "open_form",
})


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _positive_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _walk_containers(rows: Any):
    for row in rows if isinstance(rows, list) else []:
        node = _dict(row)
        if not node:
            continue
        yield node
        yield from _walk_containers(node.get("children"))


def _declared_field_descriptors(contract: dict[str, Any]) -> dict[str, str]:
    descriptors: dict[str, str] = {}
    for node in _walk_containers(_dict(contract.get("layoutContract")).get("containerTree")):
        for raw_widget in node.get("widgetList") if isinstance(node.get("widgetList"), list) else []:
            widget = _dict(raw_widget)
            descriptor = _dict(widget.get("fieldDescriptor"))
            name = _text(
                widget.get("fieldCode")
                or descriptor.get("fieldCode")
                or descriptor.get("name")
            )
            field_type = _text(
                descriptor.get("fieldType")
                or descriptor.get("type")
                or descriptor.get("ttype")
            )
            if name and field_type:
                descriptors[name] = field_type
    return descriptors


def _kanban_primary_field_errors(contract: dict[str, Any]) -> list[tuple[str, str]]:
    page_info = _dict(contract.get("pageInfo"))
    if _text(page_info.get("viewType")).lower() != "kanban":
        return []
    layout = _dict(contract.get("layoutContract"))
    profile = _dict(layout.get("listProfile"))
    if not profile:
        return [(
            "CONTRACT_V2_KANBAN_LIST_PROFILE_MISSING",
            "layoutContract.listProfile",
        )]

    raw_columns = profile.get("columns")
    columns = [
        _text(value)
        for value in (raw_columns if isinstance(raw_columns, list) else [])
    ]
    columns = [value for value in columns if value]
    if not columns:
        return [(
            "CONTRACT_V2_KANBAN_COLUMNS_MISSING",
            "layoutContract.listProfile.columns",
        )]

    primary_field = _text(profile.get("primary_field"))
    if not primary_field:
        return [(
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_MISSING",
            "layoutContract.listProfile.primary_field",
        )]
    if primary_field not in columns:
        return [(
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_NOT_DECLARED",
            "layoutContract.listProfile.primary_field",
        )]
    if primary_field not in _declared_field_descriptors(contract):
        return [(
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_DESCRIPTOR_MISSING",
            f"layoutContract.listProfile.primary_field.{primary_field}.fieldDescriptor",
        )]
    return []


def _row_action_requires_form_entry(rule: dict[str, Any]) -> bool:
    if _text(rule.get("sourceWidgetId")) != ROW_PLACEMENT_WIDGET_ID:
        return False
    target = _dict(rule.get("target"))
    if any(key in target for key in EXPLICIT_ROW_TARGET_KEYS):
        return False
    view_type = _text(target.get("view_type") or target.get("viewType")).lower()
    action_identity = _text(rule.get("actionKey") or rule.get("actionId"))
    return (
        view_type == "form"
        or action_identity in NATIVE_FORM_OPEN_ACTIONS
    )


def _record_entry_errors(
    *,
    page_info: dict[str, Any],
    target: dict[str, Any],
    entry: Any,
    path: str,
) -> list[tuple[str, str]]:
    if not isinstance(entry, dict):
        return [("CONTRACT_V2_ROW_RECORD_ENTRY_INVALID", path)]

    model = _text(entry.get("model"))
    if not model:
        return [("CONTRACT_V2_ROW_RECORD_ENTRY_MODEL_MISSING", f"{path}.model")]
    target_model = _text(target.get("model") or page_info.get("model"))
    if target_model and model != target_model:
        return [("CONTRACT_V2_ROW_RECORD_ENTRY_MODEL_MISMATCH", f"{path}.model")]

    record_id = entry.get("record_id")
    if record_id != "${id}":
        return [("CONTRACT_V2_ROW_RECORD_ENTRY_IDENTITY_INVALID", f"{path}.record_id")]

    intent = _text(entry.get("entry_intent"))
    if intent not in RECORD_ENTRY_INTENTS:
        return [("CONTRACT_V2_ROW_RECORD_ENTRY_INTENT_INVALID", f"{path}.entry_intent")]
    if intent in WRITE_IMPLYING_RECORD_ENTRY_INTENTS and not isinstance(
        entry.get("model_write_authority"),
        bool,
    ):
        return [(
            "CONTRACT_V2_ROW_RECORD_ENTRY_WRITE_AUTHORITY_MISSING",
            f"{path}.model_write_authority",
        )]
    if "model_write_authority" in entry and not isinstance(
        entry.get("model_write_authority"),
        bool,
    ):
        return [(
            "CONTRACT_V2_ROW_RECORD_ENTRY_WRITE_AUTHORITY_INVALID",
            f"{path}.model_write_authority",
        )]
    for key, code in (
        ("action_id", "CONTRACT_V2_ROW_RECORD_ENTRY_ACTION_ID_INVALID"),
        ("menu_id", "CONTRACT_V2_ROW_RECORD_ENTRY_MENU_ID_INVALID"),
    ):
        if key in entry and _positive_int(entry.get(key)) <= 0:
            return [(code, f"{path}.{key}")]
    return []


def _row_record_entry_errors(contract: dict[str, Any]) -> list[tuple[str, str]]:
    page_info = _dict(contract.get("pageInfo"))
    action_contract = _dict(contract.get("actionContract"))
    errors: list[tuple[str, str]] = []
    for index, raw_rule in enumerate(
        action_contract.get("actionRuleList")
        if isinstance(action_contract.get("actionRuleList"), list)
        else []
    ):
        rule = _dict(raw_rule)
        target = _dict(rule.get("target"))
        path = f"actionContract.actionRuleList[{index}].target.record_entry"
        has_entry = "record_entry" in target
        if not has_entry:
            if _row_action_requires_form_entry(rule):
                errors.append(("CONTRACT_V2_ROW_FORM_RECORD_ENTRY_MISSING", path))
            continue
        errors.extend(_record_entry_errors(
            page_info=page_info,
            target=target,
            entry=target.get("record_entry"),
            path=path,
        ))
    return errors


def _relation_create_errors(contract: dict[str, Any]) -> list[tuple[str, str]]:
    errors = []
    tree = _dict(contract.get("layoutContract")).get("containerTree")
    for node in _walk_containers(tree):
        node_path = f"layoutContract.containerTree.{_text(node.get('containerId'))}"
        widgets = node.get("widgetList")
        owners = [(node_path, node)]
        if isinstance(widgets, list):
            owners.extend((f"{node_path}.widgetList[{index}]", _dict(widget))
                          for index, widget in enumerate(widgets))
        for owner_path, owner in owners:
            for carrier in ("fieldInfo", "fieldDescriptor", "componentConfig"):
                carrier_data = _dict(owner.get(carrier))
                for key in ("relation_entry", "relationEntry"):
                    entry = _dict(carrier_data.get(key))
                    mode = _text(entry.get("create_mode")).lower()
                    if entry.get("can_create") is not True or mode not in {"page", "dialog"}:
                        continue
                    path = f"{owner_path}.{carrier}.{key}"
                    target = _dict(entry.get("entry_target"))
                    scene = entry.get("scene_key") or entry.get("sceneKey") or target.get("scene_key")
                    if not isinstance(scene, str) or not scene.strip():
                        errors.append(("CONTRACT_V2_RELATION_CREATE_SCENE_MISSING", f"{path}.scene_key"))
                    if not _positive_int(entry.get("action_id")):
                        errors.append(("CONTRACT_V2_RELATION_CREATE_ACTION_MISSING", f"{path}.action_id"))
                    if mode == "dialog" and not _positive_int(entry.get("menu_id")):
                        errors.append(("CONTRACT_V2_RELATION_CREATE_MENU_MISSING", f"{path}.menu_id"))
    return errors


def contract_v2_delivery_requirement_errors(
    contract: Any,
) -> list[tuple[str, str]]:
    """Return every producer obligation the delivered client must be able to meet."""
    if not isinstance(contract, dict):
        return [("CONTRACT_V2_DELIVERY_INVALID", "$")]
    return [
        *_kanban_primary_field_errors(contract),
        *_row_record_entry_errors(contract),
        *_relation_create_errors(contract),
    ]


def validate_contract_v2_delivery_requirements(contract: Any) -> None:
    """Reject an incomplete final contract before it can reach the client."""
    errors = contract_v2_delivery_requirement_errors(contract)
    if errors:
        code, target = errors[0]
        raise FormConfigurationError(code, target, requirements=len(errors))
