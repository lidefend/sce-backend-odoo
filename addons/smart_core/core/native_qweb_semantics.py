# -*- coding: utf-8 -*-
"""Canonical semantic projection for native QWeb templates."""
from __future__ import annotations

import re
from typing import Any

from lxml import etree


SCHEMA_VERSION = "1.0.0"
_FIELD_ROOT_RE = re.compile(r"\b(?:record|doc|object)\.([A-Za-z_][A-Za-z0-9_]*)")
_VALUE_ROOT_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.value\b")
_DOTTED_FIELD_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\.([A-Za-z_][A-Za-z0-9_]*)\b")
_DISPLAY_EXPRESSION_ATTRIBUTES = ("t-field", "t-esc", "t-out", "t-raw")


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _field_references(expression: Any, known_fields: set[str]) -> list[str]:
    source = _text(expression)
    names = _FIELD_ROOT_RE.findall(source)
    names.extend(_VALUE_ROOT_RE.findall(source))
    names.extend(_DOTTED_FIELD_RE.findall(source))
    result = []
    for name in names:
        if known_fields and name not in known_fields:
            continue
        if name not in result:
            result.append(name)
    return result


def _expression_kind(attribute: str) -> str:
    if attribute in {"t-if", "t-elif", "t-else"}:
        return "condition"
    if attribute in {"t-foreach", "t-as"}:
        return "iteration"
    if attribute in {"t-set", "t-value"}:
        return "assignment"
    if attribute in {"t-field", "t-esc", "t-out", "t-raw"}:
        return "value"
    if attribute == "t-call":
        return "include"
    if attribute.startswith("t-att"):
        return "attribute"
    return "expression"


def _display_field_references(row: dict[str, Any], known_fields: set[str]) -> list[tuple[str, str]]:
    """Return fields whose values the template presents at this node.

    Expressions used by ``t-set`` and ``t-att*`` are data dependencies, not
    display occurrences. Keeping the two sets explicit prevents a calculation
    variable from becoming the first visible field in a card or list profile.
    """
    attributes = dict(row.get("attributes") or {})
    rows: list[tuple[str, str]] = []
    if row.get("tag") == "field":
        name = _text(attributes.get("name"))
        if name and (not known_fields or name in known_fields):
            rows.append((name, "field"))
    for attribute in _DISPLAY_EXPRESSION_ATTRIBUTES:
        expression = _text(attributes.get(attribute))
        if not expression:
            continue
        for name in _field_references(expression, known_fields):
            rows.append((name, attribute))
    return rows


def _walk(root, parent_locator=""):
    position = 0

    def visit(node, parent):
        nonlocal position
        tag = _text(node.tag)
        siblings = list(node.getparent()) if node.getparent() is not None else [node]
        identity = _text(node.get("name") or node.get("t-name"))
        same = [
            item for item in siblings
            if _text(item.tag) == tag
            and _text(item.get("name") or item.get("t-name")) == identity
        ]
        occurrence = next((index for index, item in enumerate(same, 1) if item is node), 1)
        segment = f"{tag}[{occurrence}]"
        locator = f"{parent}/{segment}" if parent else segment
        row = {
            "tag": tag,
            "nativeLocator": locator,
            "occurrenceIndex": occurrence,
            "sourcePosition": position,
            "attributes": dict(node.attrib),
        }
        position += 1
        row["children"] = [visit(child, locator) for child in node]
        return row

    return [visit(root, parent_locator)]


def _flatten(rows):
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        yield row
        yield from _flatten(row.get("children"))


def project_qweb_semantics(
    *,
    root=None,
    arch: str = "",
    fields: dict[str, Any] | None = None,
    model: str = "",
    identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project QWeb structure into executable Contract V2 semantics."""
    if root is None:
        source = _text(arch)
        if not source:
            raise ValueError("qweb arch or root is required")
        root = etree.fromstring(source.encode("utf-8"))
    node_rows = _walk(root)
    flat = list(_flatten(node_rows))
    field_meta = fields if isinstance(fields, dict) else {}
    known_fields = {str(name) for name in field_meta}
    template_names = [
        _text(row["attributes"].get("t-name"))
        for row in flat
        if _text(row["attributes"].get("t-name"))
    ]
    display_field_rows: list[dict[str, Any]] = []
    for row in flat:
        for name, expression_attribute in _display_field_references(row, known_fields):
            display_field_rows.append({
                "name": name,
                "expressionAttribute": expression_attribute,
                "nativeLocator": row["nativeLocator"],
                "occurrenceIndex": row["occurrenceIndex"],
                "sourcePosition": row["sourcePosition"],
            })

    expression_rows = []
    field_locations: dict[str, list[str]] = {}
    for occurrence in display_field_rows:
        name = occurrence["name"]
        locator = occurrence["nativeLocator"]
        field_locations.setdefault(name, [])
        if locator not in field_locations[name]:
            field_locations[name].append(locator)
    for row in flat:
        for attribute, raw_value in sorted((row["attributes"] or {}).items()):
            if not attribute.startswith("t-"):
                continue
            expression = _text(raw_value)
            field_names = _field_references(expression, known_fields)
            for name in field_names:
                field_locations.setdefault(name, [])
                if row["nativeLocator"] not in field_locations[name]:
                    field_locations[name].append(row["nativeLocator"])
            expression_rows.append({
                "kind": _expression_kind(attribute),
                "attribute": attribute,
                "expression": expression,
                "fieldNames": field_names,
                "nativeLocator": row["nativeLocator"],
            })

    action_rows = []
    include_rows = []
    for row in flat:
        attributes = dict(row["attributes"] or {})
        action_type = _text(attributes.get("type")).lower()
        action_name = _text(attributes.get("name"))
        if row["tag"] == "button" and action_type in {"object", "action"} and action_name:
            action_rows.append({
                "name": action_name,
                "type": action_type,
                "label": _text(attributes.get("string")),
                "nativeLocator": row["nativeLocator"],
                "occurrenceIndex": row["occurrenceIndex"],
                "attributes": attributes,
                "executionAuthority": "odoo_action_contract",
            })
        include_name = _text(attributes.get("t-call"))
        if include_name:
            include_rows.append({
                "name": include_name,
                "nativeLocator": row["nativeLocator"],
            })

    identity_row = identity if isinstance(identity, dict) else {}
    display_names = list(dict.fromkeys(row["name"] for row in display_field_rows))
    dependency_names = [
        name
        for row in expression_rows
        for name in row["fieldNames"]
    ]
    ordered_names = list(dict.fromkeys([*display_names, *dependency_names]))
    return {
        "schemaVersion": SCHEMA_VERSION,
        "templateIdentity": {
            "names": template_names,
            "rootTag": _text(root.tag),
            "viewId": int(identity_row.get("view_id") or 0),
            "xmlId": _text(identity_row.get("xml_id")),
            "model": _text(identity_row.get("model") or model),
        },
        "displayFieldNames": display_names,
        "displayFieldOccurrences": display_field_rows,
        "dependencyFieldNames": list(dict.fromkeys(dependency_names)),
        "fieldNames": ordered_names,
        "fieldOccurrences": [
            {
                "name": name,
                "label": _text((field_meta.get(name) or {}).get("string")) or name,
                "fieldType": _text((field_meta.get(name) or {}).get("type")),
                "nativeLocators": field_locations[name],
            }
            for name in ordered_names
        ],
        "actionOccurrences": action_rows,
        "includeOccurrences": include_rows,
        "expressionOccurrences": expression_rows,
        "nodeOccurrences": node_rows,
        "execution": {
            "rawTemplateExecution": False,
            "contractSemanticExecution": True,
        },
        "sourceAuthority": {
            "kind": "native_qweb_semantic_projection",
            "authorities": [
                "ir.ui.view:qweb",
                "ir.model.fields",
                "ui.contract.v2",
            ],
            "projectionOnly": True,
            "noBusinessFactAuthority": True,
            "runtimeCarrier": "ui.contract.v2",
        },
    }
