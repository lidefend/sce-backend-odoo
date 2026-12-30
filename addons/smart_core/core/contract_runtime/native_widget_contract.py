# -*- coding: utf-8 -*-
"""Project parsed native widget facts into Contract V2 field semantics.

This is the single P0 responsibility boundary between the native Odoo view
projection and the platform contract. It deliberately does not execute or mount
an Odoo embedded component:

* the parsed native widget token remains an occurrence/presentation fact;
* explicit native widget semantic rules remain available for widgets such as
  ``statusbar`` and ``list_activity``;
* presentation variants such as ``daterange`` derive their meaning from the
  canonical field/control facts;
* Contract V2 structural semantics (date, datetime, monetary, boolean) are
  fixed by the field type and cannot be downgraded by a presentation token.

Business modules may declare native views and field meanings through the
existing registries. They must not add a second widget-to-component map here.
"""

from __future__ import annotations

from typing import Any

from .semantic_resolver import (
    derive_semantic_match,
    field_semantic_definition,
    is_field_semantic,
    is_node_semantic,
    resolve_native_view_widget,
    resolve_native_widget,
)


CANONICAL_WIDGET_BY_FIELD_TYPE = {
    "char": "input",
    "text": "textarea",
    "html": "html",
    "integer": "number",
    "float": "number",
    "monetary": "monetary",
    "boolean": "boolean",
    "date": "date",
    "datetime": "datetime",
    "selection": "select",
    "many2one": "many2one",
    "one2many": "one2many",
    "many2many": "many2many",
    "binary": "binary",
    "json": "json",
    "properties": "display",
    "many2one_reference": "many2one",
    "reference": "many2one",
}

FIXED_SEMANTIC_BY_FIELD_TYPE = {
    "date": "date",
    "datetime": "datetime",
    "monetary": "money",
    "boolean": "boolean",
}


def _text(value: Any) -> str:
    return str(value if value is not None else "").strip()


# Odoo name_search default for an unfiltered native collection.
NATIVE_NAME_SEARCH_LIMIT = 100


def selects_existing_records(native_widget: str) -> bool:
    """Native collection occurrence with no target creation or opening action."""
    return _text(native_widget).lower() == "many2many_checkboxes"


def project_native_field_widget_contract(
    *,
    field_type: str,
    native_widget_type: str = "",
    fallback_widget_type: str = "",
    declared_semantic: str = "",
    legacy_descriptor: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Return the contract projection for one parsed native widget occurrence.

    The returned ``widgetType`` uses a known wire token. An unsupported
    native token is carried separately with its fail-closed semantic. ``canonicalWidgetType`` is the semantic derivation
    input and is intentionally exposed for audit/tests; it is not added to the
    wire descriptor by itself.
    """
    legacy = legacy_descriptor if isinstance(legacy_descriptor, dict) else {}
    normalized_field_type = _text(field_type).lower()
    native = _text(native_widget_type).lower()
    canonical = CANONICAL_WIDGET_BY_FIELD_TYPE.get(
        normalized_field_type,
        _text(fallback_widget_type).lower(),
    )
    if selects_existing_records(native):
        if normalized_field_type != "many2many":
            raise ValueError(f"CONTRACT_SEMANTIC_FIELD_TYPE_MISMATCH: {native}: {normalized_field_type}")
        # Derive from the authoritative field type even without a legacy descriptor.
        legacy = {**legacy, "ttype": normalized_field_type}
    unsupported = bool(native and resolve_native_widget(native)["status"] == "unsupported")
    widget_type = canonical if unsupported else native or canonical

    semantic_type = (
        "unsupported_native_widget" if unsupported
        else FIXED_SEMANTIC_BY_FIELD_TYPE.get(normalized_field_type)
    )
    if not semantic_type:
        semantic_type = _text(declared_semantic).lower()
    if not semantic_type:
        native_semantic, native_rule_matched = derive_semantic_match(legacy, widget_type)
        canonical_semantic, canonical_rule_matched = derive_semantic_match(
            legacy,
            canonical,
        )
        if native_rule_matched:
            semantic_type = native_semantic
        elif canonical_rule_matched:
            semantic_type = canonical_semantic
        else:
            semantic_type = native_semantic

    if not is_field_semantic(semantic_type):
        raise ValueError(f"CONTRACT_SEMANTIC_UNDECLARED: {semantic_type}")
    definition = field_semantic_definition(semantic_type)
    field_types = tuple(str(item) for item in definition.get("fieldTypes") or ())
    if field_types and "*" not in field_types and normalized_field_type not in field_types:
        raise ValueError(
            f"CONTRACT_SEMANTIC_FIELD_TYPE_MISMATCH: {semantic_type}: {normalized_field_type}"
        )
    return {
        "widgetType": widget_type,
        "nativeWidgetType": native,
        "canonicalWidgetType": canonical,
        "semanticType": semantic_type,
    }


def project_native_embedded_widget_contract(widget_name: str = "") -> dict[str, Any]:
    """Project one parsed ``<widget>`` node into a platform node contract.

    The native node name is retained by the caller as occurrence evidence. This
    function only resolves the registered contract component and support state;
    it never loads or executes the embedded Odoo JavaScript component.
    """
    normalized_widget_name = _text(widget_name).lower()
    resolution = resolve_native_view_widget(normalized_widget_name)
    semantic_type = _text(resolution.get("semantic"))
    if not is_node_semantic(semantic_type):
        raise ValueError(f"CONTRACT_NODE_SEMANTIC_UNDECLARED: {semantic_type}")
    payload_required = resolution.get("payloadRequired") is True
    payload_schema = _text(resolution.get("payloadSchema"))
    if payload_required != bool(payload_schema):
        raise ValueError(
            "native View widget payload contract must declare payload_schema "
            "exactly when payload_required is true"
        )
    return {
        "nativeWidget": normalized_widget_name,
        "semanticType": semantic_type,
        "widgetStatus": _text(resolution.get("status")),
        "reasonCode": _text(resolution.get("reasonCode")),
        "payloadRequired": payload_required,
        "payloadSchema": payload_schema,
    }
