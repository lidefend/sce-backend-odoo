# -*- coding: utf-8 -*-
from __future__ import annotations

import ast
import json
import logging
import re
import time
from copy import deepcopy
from typing import Any

_logger = logging.getLogger(__name__)

from .native_relation_domain import compile_relation_domain
from .native_analysis_metadata import valid_field_metadata
from .native_action_contract import build_native_action_contract
from .native_view_occurrence import build_native_occurrence_identity
from .native_widget_profile import resolve_widget_contract, widget_source_and_value
from .contract_runtime.native_widget_contract import (
    project_native_embedded_widget_contract as _project_native_embedded_widget_contract,
    project_native_field_widget_contract as _project_native_field_widget_contract,
    NATIVE_NAME_SEARCH_LIMIT,
    selects_existing_records,
)
from .native_modifier_comparison import compare_python_modifier
from .native_modifier_context import evaluate_context_modifier, native_modifier_values, native_field_value
from .navigation_entry_target import normalize_entry_target, resolve_scene_key

from .field_presentation_usage import assert_field_body_usage, selection_display_values, statically_hidden
from .form_structure_authority import TECHNICAL_FIELD_CODES
from .action_semantics_vocabulary import (
    EXECUTORS as ACTION_SEMANTICS_EXECUTORS,
    KINDS as ACTION_SEMANTICS_KINDS,
    OPERATIONS as ACTION_SEMANTICS_OPERATIONS,
    PURPOSES as ACTION_SEMANTICS_PURPOSES,
    is_declared as action_semantics_purpose_is_declared,
)
from .contract_lifecycle import payload_sha256, seal_unified_page_contract, strip_request_transport_identity
from .contract_section_result import SectionProducerResult
from .contract_runtime.semantic_resolver import (
    annotate_projected_semantics as _annotate_projected_semantics,
    is_field_semantic as _is_field_semantic,
    is_node_semantic as _is_node_semantic,
    semantic_widget_type as _semantic_widget_type,
)
from .contract_runtime.semantic_resolver import FALLBACK_SEMANTIC as _DISPLAY_SEMANTIC
from .source_authority import build_source_authority_contract
from .unified_page_contract_v2_permissions import permission_auth_level, resolve_permission_rights
from .unified_page_contract_v2_runtime_actions import normalize_runtime_business_actions
from .unified_page_contract_v2_action import append_onchange_rules, normalize_target_scope, normalize_trigger_type
from .unified_page_contract_v2_form_structure import normalize_form_structure_contract_roles
try:
    from ..utils.collection_action_capability import build_collection_capabilities
except ImportError:  # pragma: no cover - standalone core tests import ``core``
    from utils.collection_action_capability import build_collection_capabilities
try:
    from ..utils.contract_governance_field_semantics import project_declared_field_temporal
except ImportError:  # pragma: no cover - standalone core tests import this package as ``core``
    from utils.contract_governance_field_semantics import project_declared_field_temporal
try:
    from ..utils.contract_governance_form_render import reconcile_render_profile
except ImportError:  # pragma: no cover - standalone core tests import this package as ``core``
    from utils.contract_governance_form_render import reconcile_render_profile

CONTRACT_VERSION = "2.7.0"
SOURCE_KIND = "unified_page_contract_v2_assembler_projection"
SOURCE_AUTHORITIES = ("ui_contract", "page_orchestration", "scene_contract", "unified_page_contract_v2_schema")
NO_BUSINESS_FACT_AUTHORITY = True
TRACE_FIELD_TOKENS = ("legacy", "source", "origin", "external", "import", "migration", "trace", "old_")
NOTE_FIELD_TOKENS = ("note", "remark", "description", "memo", "comment", "说明", "备注")
_KANBAN_ROW_ACTION_REGISTRY: dict[tuple[str, str], dict[str, Any]] = {}
_ACTION_SOURCE_VIEW_TYPES = {
    "native_form_header": "form",
    "native_form_stat": "form",
    "native_form_layout_button": "form",
    "native_tree_row_action": "tree",
    "native_list_row_action": "tree",
    "native_kanban_row_action": "kanban",
}
_COLLECTION_VIEW_TYPES = {"tree", "list", "kanban", "calendar", "hierarchy", "activity"}
_VIEW_FIELD_ORDER_TYPES = {"tree", "list", "kanban", "calendar", "hierarchy"}
_VIEW_SCHEMA_TYPES = {"tree", "list", "kanban"}
NATIVE_HIERARCHY_PAGE_SIZE = 50
def source_authority_contract() -> dict[str, Any]:
    return build_source_authority_contract(
        kind=SOURCE_KIND,
        authorities=SOURCE_AUTHORITIES,
        no_business_fact_authority=NO_BUSINESS_FACT_AUTHORITY,
        runtime_carrier="unified_page_contract_v2_assembler",
    )

PATCH_VERSION = "2.7.0"
STABLE_CLIENT_TYPES = {"web_pc", "wx_mini", "harmony_h5"}


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _native_view_payload(collection_view: Any, view_type: str) -> dict[str, Any]:
    """Resolve either the parser carrier or its wrapped view-type carrier."""
    if not isinstance(collection_view, dict):
        return {}
    direct_markers = {
        "activity": {"field_occurrences", "node_occurrences", "template"},
        "calendar": {"date_start", "date_stop", "date_slots"},
        "graph": {"measures", "dimensions", "type_default"},
        "hierarchy": {"parent_field"},
        "pivot": {"measures", "dimensions", "defaults"},
    }
    if any(key in collection_view for key in direct_markers.get(view_type, set())):
        return collection_view
    nested = collection_view.get(view_type)
    if isinstance(nested, dict) and nested:
        return nested
    return collection_view


def _validated_analysis_projection(collection_view: Any, view_type: str) -> dict[str, Any]:
    if view_type not in {"pivot", "graph"}:
        raise ValueError(f"unsupported analysis view type {view_type}")
    if not isinstance(collection_view, dict):
        raise ValueError(f"native {view_type} view carrier must be an object")
    native_analysis = _native_view_payload(collection_view, view_type)
    if not isinstance(native_analysis, dict) or not native_analysis:
        raise ValueError(f"native {view_type} projection is required")
    for key in ("measures", "dimensions"):
        rows = native_analysis.get(key)
        if not isinstance(rows, list):
            raise ValueError(f"native {view_type} {key} must be an array")
        if not all(valid_field_metadata(row) for row in rows):
            raise ValueError(f"native {view_type} {key}: ANALYSIS_FIELD_METADATA_INVALID")
    return native_analysis


def _validated_activity_projection(collection_view: Any) -> dict[str, Any]:
    if not isinstance(collection_view, dict):
        raise ValueError("native Activity view carrier must be an object")
    native_activity = _native_view_payload(collection_view, "activity")
    if not isinstance(native_activity, dict) or not native_activity:
        raise ValueError("native Activity projection is required")
    for key in ("field_occurrences", "node_occurrences", "actions"):
        rows = native_activity.get(key)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"native Activity {key} must be an object array")
    for key in ("native_attrs", "template"):
        if not isinstance(native_activity.get(key), dict) or not native_activity.get(key):
            raise ValueError(f"native Activity {key} is required")
    if not native_activity["field_occurrences"] or not native_activity["node_occurrences"]:
        raise ValueError("native Activity occurrence evidence is required")
    template = native_activity["template"]
    if not isinstance(template.get("nodes"), list) or not template.get("nodes"):
        raise ValueError("native Activity template nodes are required")

    def occurrence_identity(row: dict[str, Any], *, tag: str = "") -> tuple[Any, ...]:
        return (
            tag or row.get("tag"), row.get("native_locator"), row.get("occurrence_index"),
            row.get("source_position"), row.get("attributes"), row.get("text", ""), row.get("tail", ""),
        )

    node_by_locator: dict[str, dict[str, Any]] = {}
    source_positions: set[int] = set()
    for row in native_activity["node_occurrences"]:
        locator = _text(row.get("native_locator"))
        position = row.get("source_position")
        if (not locator or locator in node_by_locator or not _text(row.get("tag"))
                or not isinstance(row.get("occurrence_index"), int) or row["occurrence_index"] < 1
                or not isinstance(position, int) or position < 0 or position in source_positions
                or not isinstance(row.get("attributes"), dict)):
            raise ValueError("native Activity node occurrence identity is invalid")
        node_by_locator[locator] = row
        source_positions.add(position)

    for row in native_activity["field_occurrences"]:
        locator = _text(row.get("native_locator"))
        node = node_by_locator.get(locator)
        if (not node or occurrence_identity(row, tag="field") != occurrence_identity(node)
                or _text(row.get("name")) != _text(_dict(node.get("attributes")).get("name"))):
            raise ValueError("native Activity field occurrence evidence mismatch")

    def validate_template_nodes(rows: list[Any]) -> None:
        discovered_names: list[str] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("native Activity template node must be an object")
            node = node_by_locator.get(_text(row.get("native_locator")))
            if not node or occurrence_identity(row) != occurrence_identity(node):
                raise ValueError("native Activity template occurrence evidence mismatch")
            template_name = _text(_dict(row.get("attributes")).get("t-name"))
            if template_name:
                discovered_names.append(template_name)
            children = row.get("children", [])
            if not isinstance(children, list):
                raise ValueError("native Activity template children must be an array")
            discovered_names.extend(validate_template_nodes(children))
        return discovered_names

    template_root = node_by_locator.get(_text(template.get("native_locator")))
    if (not template_root or _text(template_root.get("tag")) != "templates"
            or template.get("occurrence_index") != template_root.get("occurrence_index")):
        raise ValueError("native Activity template root evidence mismatch")
    discovered_names = validate_template_nodes(template["nodes"])
    if template.get("names") != discovered_names:
        raise ValueError("native Activity template names evidence mismatch")

    valid_button_nodes = {
        locator: row for locator, row in node_by_locator.items()
        if _text(row.get("tag")) == "button"
        and _text(_dict(row.get("attributes")).get("name"))
        and _text(_dict(row.get("attributes")).get("type")).lower() in {"object", "action"}
    }
    action_by_locator: dict[str, dict[str, Any]] = {}
    for action in native_activity["actions"]:
        locator = _text(action.get("native_locator"))
        node = valid_button_nodes.get(locator)
        attributes = _dict(node.get("attributes")) if node else {}
        expected_identity = {
            "authoritative": True, "canonical_region": "activity.actions",
            "native_locator": locator, "occurrence_index": node.get("occurrence_index") if node else None,
            "type": _text(attributes.get("type")).lower(), "name": _text(attributes.get("name")),
            "id": attributes.get("id") or "", "context_raw": attributes.get("context") or "",
            "domain_raw": attributes.get("domain") or "", "confirm": attributes.get("confirm") or "",
            "special": attributes.get("special") or "", "data_hotkey": attributes.get("data-hotkey") or "",
        }
        if (not node or locator in action_by_locator
                or action.get("occurrence_index") != node.get("occurrence_index")
                or action.get("source_position") != node.get("source_position")
                or action.get("attributes") != attributes
                or _text(action.get("name")) != expected_identity["name"]
                or _text(action.get("type")).lower() != expected_identity["type"]
                or action.get("native_identity") != expected_identity):
            raise ValueError("native Activity action occurrence evidence mismatch")
        action_by_locator[locator] = action
    if set(action_by_locator) != set(valid_button_nodes):
        raise ValueError("native Activity action occurrence parity mismatch")
    return native_activity


def _validated_calendar_projection(collection_view: Any) -> dict[str, Any]:
    if not isinstance(collection_view, dict):
        raise ValueError("native Calendar view carrier must be an object")
    native_calendar = _native_view_payload(collection_view, "calendar")
    if not isinstance(native_calendar, dict) or not native_calendar:
        raise ValueError("native Calendar projection is required")
    date_slots = _dict(native_calendar.get("date_slots"))
    color_slots = _dict(native_calendar.get("color_slots"))
    native_attrs = _dict(native_calendar.get("native_attrs"))
    normalized = deepcopy(native_calendar)
    normalized["date_start"] = _text(
        native_calendar.get("date_start") or date_slots.get("start")
    )
    normalized["date_stop"] = _text(
        native_calendar.get("date_stop") or date_slots.get("stop")
    )
    normalized["color"] = _text(
        native_calendar.get("color") or color_slots.get("color")
    )
    normalized["default_scale"] = _text(
        native_calendar.get("default_scale")
        or native_calendar.get("mode")
        or native_attrs.get("default_scale")
        or native_attrs.get("mode"),
        "month",
    )
    if "event_open_popup" not in normalized:
        normalized["event_open_popup"] = native_attrs.get("event_open_popup")
    normalized["native_attrs"] = deepcopy(native_attrs)
    normalized["fields"] = _list(native_calendar.get("fields"))
    date_start = _text(normalized.get("date_start"))
    date_stop = _text(normalized.get("date_stop"))
    if not date_start or not date_stop or date_start == date_stop:
        raise ValueError("native Calendar date_start/date_stop must be distinct")
    return normalized


def _validated_hierarchy_projection(collection_view: Any) -> dict[str, Any]:
    if not isinstance(collection_view, dict):
        raise ValueError("native Hierarchy view carrier must be an object")
    native_hierarchy = _native_view_payload(collection_view, "hierarchy")
    if not isinstance(native_hierarchy, dict) or not native_hierarchy:
        raise ValueError("native Hierarchy projection is required")
    if not _text(native_hierarchy.get("parent_field")):
        raise ValueError("native Hierarchy parent_field is required")
    for key in ("fields", "node_occurrences", "template_names", "actions"):
        if not isinstance(native_hierarchy.get(key), list):
            raise ValueError(f"native Hierarchy {key} must be an array")
    return native_hierarchy


def _native_hierarchy_renderer_config(
    native_hierarchy: dict[str, Any],
    *,
    model: str,
    page_name: str,
    order: str,
    domain: list[Any],
) -> dict[str, Any]:
    field_rows = [
        row for row in _list(native_hierarchy.get("fields"))
        if isinstance(row, dict) and _text(row.get("name"))
    ]
    field_names = list(dict.fromkeys(_text(row.get("name")) for row in field_rows))
    parent_field = _text(native_hierarchy.get("parent_field"))
    if parent_field not in field_names:
        field_names.append(parent_field)
    if "id" not in field_names:
        field_names.insert(0, "id")
    label_field = _text(native_hierarchy.get("label_field"))
    if not label_field or label_field not in field_names:
        raise ValueError("native Hierarchy label_field must reference an owning field")
    columns = []
    for row in field_rows:
        name = _text(row.get("name"))
        descriptor = _dict(row.get("fieldDescriptor"))
        columns.append({
            "field": name,
            "label": _text(descriptor.get("label") or row.get("label"), name),
            "type": _text(descriptor.get("type") or row.get("field_type")),
            "currencyField": _text(
                descriptor.get("currencyField") or row.get("currency_field")
            ),
            "digits": deepcopy(descriptor.get("digits") or row.get("digits") or []),
        })
    return {
        "title": page_name,
        "surface_aria": "%s层级数据浏览" % page_name,
        "tree_title": page_name,
        "tree": {
            "levels": [{
                "key": "native",
                "model": model,
                "fields": field_names,
                "label_field": label_field,
                "code_field": "",
                "self_parent_field": parent_field,
                "order": order or "id asc",
            }],
        },
        "list": {
            "model": model,
            "fields": field_names,
            "columns": columns,
            "bindings": {
                "native": {"field": parent_field, "operator": "="},
            },
            "order": order or "id asc",
            "page_size": NATIVE_HIERARCHY_PAGE_SIZE,
            "domain": deepcopy(domain),
        },
        "detail": {
            "title": "记录详情",
            "sections": [{"title": "字段", "fields": deepcopy(columns)}],
        },
        "labels": {
            "surface_aria": "%s层级数据浏览" % page_name,
            "search_label": "搜索",
            "search_placeholder": "搜索层级记录",
            "all": "全部",
            "empty_children": "无子节点",
            "total_prefix": "共",
            "total_suffix": "条",
            "loading": "加载中…",
            "refresh": "刷新",
            "previous": "上一页",
            "next": "下一页",
            "page_prefix": "第",
            "page_suffix": "页",
            "load_error": "层级数据加载失败",
            "open": "打开",
            "select_hint": "选择记录查看详情",
            "resize_left": "调整层级列宽度",
            "resize_right": "调整详情列宽度",
        },
    }


def _text(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text or default


def _has_action_constraint_value(value: Any) -> bool:
    if isinstance(value, (list, tuple, set)):
        return any(_text(item) for item in value)
    return value not in (None, "", False)


def register_kanban_row_action(model_name: str, action: dict[str, Any], *, view_type: str = "kanban") -> None:
    model = _text(model_name)
    view = _text(view_type, "kanban")
    if model and isinstance(action, dict):
        _KANBAN_ROW_ACTION_REGISTRY[(model, view)] = deepcopy(action)


def _formal_container_type(value: Any, default: str = "section") -> str:
    node_type = _text(value, default).lower()
    return "section" if node_type == "sheet" else node_type


# The formal container identity grammar of ``$defs.id``.  A value outside this
# grammar is display copy (a localized label or a native caption), never an
# identity.
_FORMAL_CONTAINER_ID = re.compile(r"^[a-zA-Z][a-zA-Z0-9_.:-]*$")


def _stable_id(value: Any, fallback: str) -> str:
    raw = _text(value, fallback)
    out = []
    for char in raw:
        if char.isalnum() or char in "_.:-":
            out.append(char)
        elif char in " /":
            out.append(".")
    normalized = "".join(out).strip(".")
    if not normalized:
        normalized = fallback
    if not normalized[0].isalpha():
        normalized = f"id.{normalized}"
    return normalized


def _fingerprint(value: Any) -> str:
    return payload_sha256(value)[:16]


def _resolve_source_type(source: dict[str, Any], explicit: str = "") -> str:
    if explicit:
        return explicit
    if _dict(source.get("scene_contract")):
        return "scene_contract"
    if _dict(source.get("page_orchestration")):
        return "page_orchestration"
    if "meta_fields" in source or source.get("view_type"):
        return "ui.contract"
    if "patch" in source or "modifiers_patch" in source:
        return "api.onchange"
    if _dict(source.get("page")) and _list(source.get("zones")):
        return "page_orchestration"
    if _dict(source.get("identity")) and _dict(source.get("page")):
        return "scene_contract"
    return "unknown"


REFERENCE_FIELD_TYPES = frozenset({"many2one_reference", "reference"})


def _widget_type_from_field(field: dict[str, Any]) -> str:
    ttype = _text(field.get("ttype") or field.get("type")).lower()
    if ttype in {"selection", "many2one"}:
        return "select"
    if ttype in {"date", "datetime"}:
        return ttype
    if ttype in {"integer", "float", "monetary"}:
        return "number"
    if ttype in {"one2many", "many2many"}:
        widget_options = _dict(field.get("widget_options") or field.get("options"))
        if ttype == "many2many" and widget_options.get("color_field"):
            return "many2many_tags"
        return "table"
    if ttype in {"text", "html"}:
        return "textarea"
    if ttype in {"boolean"}:
        return "checkbox"
    if ttype == "binary":
        return "binary"
    if ttype == "json":
        # No client registers a JSON editor, and no text input can carry an
        # object value.  Declare the readable display instead of falling
        # through to an input the resolver must then reject.
        return "display"
    if ttype == "properties":
        return "display"
    if ttype in REFERENCE_FIELD_TYPES:
        # Same governed fallback for reference types: the readable display
        # keeps the declared type and the target-model pointer on the widget
        # instead of masquerading as a text value.
        return "display"
    return "input"


CANONICAL_WIDGET_TYPES = frozenset({
    "input", "select", "date", "datetime", "number", "table", "upload", "button",
    "textarea", "checkbox", "radio", "tree", "gantt", "relation", "display", "binary",
    "many2many_tags",
})

NATIVE_WIDGET_TYPE_ALIASES = {
    "selection": "select",
    "many2one": "select",
    "many2many": "table",
    "one2many": "table",
    "one2many_list": "table",
    "boolean": "checkbox",
    "boolean_toggle": "checkbox",
    "monetary": "number",
    "float_time": "number",
    "percentage": "number",
    "percentpie": "number",
    "statusbar": "display",
    "image": "binary",
    "html": "textarea",
    "handle": "number",
    "phone": "input",
    "url": "input",
    "email": "input",
}


def _canonical_widget_type(native_widget: str, field: dict[str, Any]) -> str:
    normalized = _text(native_widget).lower()
    # The declared field type outranks every widget spelling for JSON: neither
    # an explicit name nor a producer-filled default may bind an object value
    # to a control that cannot carry it.
    if _text(field.get("ttype") or field.get("type")).lower() == "json":
        return _widget_type_from_field(field)
    # Reference types carry the same precedence for the same reason: no client
    # registers a reference editor, so neither an explicit widget name nor a
    # producer-filled default may bind a (model, id) pair to a control that
    # cannot carry it.
    if _text(field.get("ttype") or field.get("type")).lower() in REFERENCE_FIELD_TYPES:
        return _widget_type_from_field(field)
    if normalized in CANONICAL_WIDGET_TYPES:
        return normalized
    if normalized in NATIVE_WIDGET_TYPE_ALIASES:
        return NATIVE_WIDGET_TYPE_ALIASES[normalized]
    return _widget_type_from_field(field)


def _base_contract(
    *,
    page_id: str,
    scene_key: str,
    page_name: str,
    model: str,
    view_type: str,
    layout_type: str,
    client_type: str,
    source_type: str,
    source_payload: dict[str, Any],
    request_id: str,
) -> dict[str, Any]:
    client = client_type if client_type in STABLE_CLIENT_TYPES else "web_pc"
    # ``meta.etag``/``snapshotId``/``traceId``/``requestId`` written here are
    # placeholders: ``assemble_unified_page_contract_v2`` always seals the
    # contract before returning, and the seal overwrites every one of them from
    # the lifecycle digests.  Fingerprinting the whole source graph here only to
    # fill those placeholders made every assembly hash the source twice (the
    # seal hashes it again).  A stable page identity is enough for the
    # placeholders and keeps ``_base_contract`` deterministic for its own tests.
    # ``source_payload`` stays in the signature because callers pass the graph
    # they assembled from; it is deliberately not walked.
    del source_payload
    fp = _stable_id(f"{page_id}|{source_type}", "upc.base")
    return {
        "pageInfo": {
            "pageId": _stable_id(page_id, "page.generated"),
            "sceneKey": _stable_id(scene_key, _stable_id(page_id, "scene.generated")),
            "pageName": page_name or page_id,
            "model": model,
            "viewType": view_type,
            "layoutType": layout_type,
            "renderMode": "governed",
            "contractVersion": CONTRACT_VERSION,
            "clientType": client,
        },
        "layoutContract": {
            "pageId": _stable_id(page_id, "page.generated"),
            "layoutType": layout_type,
            "adaptMode": "pc" if client == "web_pc" else "mobile",
            "containerTree": [],
            "layoutHints": {},
            "listProfile": {},
        },
        "statusContract": {
            "globalStatus": {"pageVisible": True, "pageAuth": "read"},
            "containerStatus": [],
            "widgetStatus": [],
            "buttonStatus": [],
            "selectorStatus": [],
        },
        "actionContract": {
            "actionRuleList": [],
            "dependencyGraph": {},
            "deletePolicy": {},
            "surfacePolicies": {},
        },
        "dataContract": {
            "mainData": {},
            "tableRows": {},
            "relationRows": {},
            "dictData": {},
            "pagination": {},
            "dataSource": {},
            "dataMeta": {},
        },
        "runtimeContract": {
            "patchStrategy": "incremental",
            "cachePolicy": "etag",
            "optimistic": False,
            "lazyContainer": [],
            "virtualization": {},
            "retryPolicy": {"maxRetries": 1},
        },
        "meta": {
            "etag": f"upc-v2-{fp}",
            "snapshotId": f"snapshot.upc.v2.{fp}",
            "traceId": f"trace.upc.v2.{fp}",
            "requestId": _stable_id(request_id, f"request.upc.v2.{fp}"),
            "sourceType": source_type,
        },
    }


# The contract owns the page's semantic zones.  ``native_view_reuse_frontend_spec_v1.md``
# sections 4.3 and 5 make ``zone`` backend semantic elevation output and the
# renderer's only structural input, so the renderer must never re-derive a zone
# from an unrelated facet.  These are the zones the projection can determine from
# native structure identity; additional zones are added here when the projection
# can authoritatively determine them, never invented beside them.
ZONE_DETAIL = "detail_zone"
ZONE_COLLABORATION = "collaboration_zone"
ZONE_ATTACHMENT = "attachment_zone"
CONTAINER_ZONE_DEFAULT = ZONE_DETAIL
COLLABORATION_CONTAINER_KINDS = frozenset({
    "chatter", "activity", "activities", "timeline", "followers", "mail_thread",
})
ATTACHMENT_CONTAINER_KINDS = frozenset({"attachment", "attachments"})


# The contract owns the container's field-grid column count exactly as it owns
# the zone: the renderer presents the declared number and never re-derives one
# from its own component default.  The official component system arranges a
# field group as ``repeat(2, minmax(0, 1fr))`` (@sc/ui SceneObjectPage
# ``.scene-field-grid``) and the native ``<group>`` default is ``col="2"``, so
# an undeclared grid resolves to the same two columns on every surface.
CONTAINER_GRID_COLUMNS_DEFAULT = 2
CONTAINER_FIELD_CHILD_KIND = "field"
CONTAINER_LEAF_KINDS = frozenset({"field", "widget", "button", "label", "text", "i"})
_LEGACY_NATIVE_ALERT_TOKENS = frozenset({"alert", "alert-info", "alert-warning", "alert-danger"})
def _normalize_feedback_condition(value: Any) -> Any:
    """Strip assembler provenance keys the feedback validator does not accept."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, list):
        return [_normalize_feedback_condition(item) for item in value]
    if not isinstance(value, dict):
        return value
    return {
        key: _normalize_feedback_condition(item)
        for key, item in value.items()
        if key not in ("semantics", "raw")
    }


def declared_container_columns(node: dict[str, Any]) -> int | None:
    """Declare the effective field-grid columns of a grid-owning container.

    Only a container that owns at least one direct field child has a grid to
    declare, so every other node publishes no ``columns`` and no renderer has to
    invent one.  The container's own ``col``/``cols``/``columns`` declaration
    always wins; the official grid default applies only when the contract has no
    declaration of its own.
    """
    if not isinstance(node.get("children"), list):
        return None
    kind = _text(node.get("containerType") or node.get("type") or node.get("kind")).lower()
    if kind in CONTAINER_LEAF_KINDS:
        return None
    owns_field_child = any(
        _text(child.get("containerType") or child.get("type") or child.get("kind")).lower() == CONTAINER_FIELD_CHILD_KIND
        for child in node.get("children")
        if isinstance(child, dict)
    )
    if not owns_field_child:
        return None
    attrs = node.get("attributes") if isinstance(node.get("attributes"), dict) else {}
    declarations = []
    for carrier, keys in ((node, ("columns", "cols", "col")), (attrs, ("columns", "cols", "col"))):
        for key in keys:
            if key not in carrier:
                continue
            value = carrier[key]
            from .form_structure_authority import validated_field_grid_columns
            value = validated_field_grid_columns(value, native_text=True)
            declarations.append(value)
    if len(set(declarations)) > 1:
        raise ValueError("conflicting declared container columns")
    return declarations[0] if declarations else CONTAINER_GRID_COLUMNS_DEFAULT



def declare_container_columns(node: dict[str, Any]) -> bool:
    """Publish a container's declared field-grid column count.

    The single applier of :func:`declared_container_columns`; the assembler, the
    post-projection boundary and a late P1 projection all publish through this
    call, so a grid-owning container carries exactly one declaration resolved by
    one rule instead of each surface keeping a default of its own.
    """
    columns = declared_container_columns(node)
    if not columns:
        return False
    node["columns"] = columns
    return True


def _declared_container_zone(node: dict[str, Any], inherited_zone: str) -> str:
    """Declare the container's zone from its native structure identity.

    A nested container keeps its ancestor's zone, so the declaration is already
    the *effective* zone: the renderer resolves no inheritance and no default.
    """
    kind = _text(node.get("containerType") or node.get("type") or node.get("kind")).lower()
    if kind in COLLABORATION_CONTAINER_KINDS:
        return ZONE_COLLABORATION
    if kind in ATTACHMENT_CONTAINER_KINDS:
        return ZONE_ATTACHMENT
    return inherited_zone


def _relation_subview_create_denied(value: Any) -> bool:
    subview = _dict(value)
    if not subview:
        return False
    modifiers = _dict(subview.get("modifiers"))
    attributes = _dict(subview.get("attributes"))
    capabilities = _dict(subview.get("capabilities"))
    policies = _dict(subview.get("policies"))
    if _modifier_true(modifiers.get("readonly")) or _modifier_true(
        attributes.get("readonly")
    ):
        return True
    for source in (subview, modifiers, attributes):
        if "create" in source:
            candidate = source.get("create")
            if candidate is False or (
                isinstance(candidate, str)
                and candidate.strip().lower() in {"0", "false"}
            ):
                return True
    for source in (subview, capabilities, policies):
        if "can_create" in source and _modifier_true(source.get("can_create")) is False:
            return True
    for key in ("tree", "list", "form", "kanban"):
        if _relation_subview_create_denied(subview.get(key)):
            return True
    return False


def _relation_entry_owners(node: dict[str, Any]) -> list[tuple[dict[str, Any], str, dict[str, Any]]]:
    owners: list[tuple[dict[str, Any], str, dict[str, Any]]] = []

    def collect(source: Any, key: str) -> None:
        source_dict = _dict(source)
        entry = _dict(source_dict.get(key))
        if entry:
            owners.append((source_dict, key, entry))

    collect(node.get("componentConfig"), "relationEntry")
    field_info = _dict(node.get("fieldInfo"))
    collect(field_info, "relationEntry")
    collect(field_info, "relation_entry")
    for widget in _list(node.get("widgetList")):
        if not isinstance(widget, dict):
            continue
        collect(widget.get("componentConfig"), "relationEntry")
        collect(widget.get("fieldDescriptor"), "relationEntry")
    return owners


def _tighten_relation_entry_authority(
    nodes: list[Any], bound_widgets: dict[str, dict[str, Any]] | None = None,
) -> None:
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        if _text(node.get("type") or node.get("kind")).lower() == "field":
            field_info = _dict(node.get("fieldInfo"))
            # Nested fields carry their descriptor on the parent container.
            # Use the already validated occurrence identity, never the field name.
            widget = (bound_widgets or {}).get(_text(node.get("widgetId")))
            occurrence = node if not widget else {**node, "widgetList": [widget]}
            owners = _relation_entry_owners(occurrence)
            if owners:
                fingerprints = {
                    json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str)
                    for _source, _key, entry in owners
                }
                if len(fingerprints) != 1:
                    raise ValueError(
                        "field relationEntry carriers disagree for %s"
                        % _text(node.get("name") or node.get("fieldCode"), "unknown")
                    )
                entry = deepcopy(owners[0][2])
                present, readonly_value = _field_modifier_constraint(
                    node, "readonly"
                )
                parent_readonly = present and _modifier_true(readonly_value)
                subview_readonly = (
                    any(
                        _relation_subview_create_denied(_dict(source).get("subview"))
                        for source, _key, _entry in owners
                    )
                    or _relation_subview_create_denied(field_info.get("subview"))
                    or any(
                        _relation_subview_create_denied(value)
                        for source, _key, _entry in owners
                        for value in _dict(_dict(source).get("subviews")).values()
                    )
                    or any(
                        _relation_subview_create_denied(value)
                        for value in _dict(field_info.get("subviews")).values()
                    )
                )
                # Enforce the effective occurrence after target ACLs and policy hooks.
                # A sibling occurrence may still allow creating the same target.
                existing_only = selects_existing_records(_dict(node.get("componentConfig")).get("nativeWidget"))
                if existing_only:
                    entry["can_open"] = False
                    entry["options_limit"] = NATIVE_NAME_SEARCH_LIMIT
                if existing_only or (entry.get("can_create") is True and (parent_readonly or subview_readonly)):
                    entry["can_create"] = False
                    entry["create_mode"] = "disabled"
                    entry["reason_code"] = (
                        "RELATION_ENTRY_READONLY_AUTHORITY" if parent_readonly
                        else "RELATION_ENTRY_CREATE_DENIED_BY_SUBVIEW" if subview_readonly
                        else "FIELD_CREATE_DISABLED"
                    )
                    if isinstance(entry.get("inline_create"), dict):
                        entry["inline_create"].update(
                            enabled=False, create_on_no_match=False, name_field="",
                            reason_code="RELATION_CREATE_FORBIDDEN",
                        )
                    for source, key, _original in owners:
                        source[key] = deepcopy(entry)
        _tighten_relation_entry_authority(node.get("children"), bound_widgets)
        _tighten_relation_entry_authority(node.get("widgetList"), bound_widgets)


def _produce_final_layout_dsl(
    layout_snapshot: dict[str, Any],
) -> SectionProducerResult:
    layout = deepcopy(_dict(layout_snapshot))
    roots = layout.get("containerTree")
    if not isinstance(roots, list):
        raise ValueError("layoutContract.containerTree must be an array")
    container_ids: set[str] = set()
    bound_widgets: dict[str, dict[str, Any]] = {}

    def normalize(nodes: list[Any], path: str, inherited_zone: str = CONTAINER_ZONE_DEFAULT) -> None:
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                raise ValueError(f"{path}[{index}] must be an object")
            node_path = f"{path}[{index}]"
            container_id = _text(
                node.get("containerId")
                or node.get("widgetId")
                or node.get("nativeLocator")
                or node.get("name")
            )
            if not container_id:
                raise ValueError(f"{node_path}.containerId is required")
            node["containerId"] = container_id
            if container_id in container_ids:
                raise ValueError(f"duplicate layout containerId: {container_id}")
            container_ids.add(container_id)
            child_carriers: list[tuple[str, list[Any]]] = []
            for key in ("children", "pages", "tabs", "nodes", "items"):
                if key in node and not isinstance(node.get(key), list):
                    raise ValueError(f"{node_path}.{key} must be an array")
                rows = node.get(key) if isinstance(node.get(key), list) else []
                if rows:
                    child_carriers.append((key, rows))
            if len(child_carriers) > 1:
                carriers = ",".join(key for key, _rows in child_carriers)
                raise ValueError(f"{node_path} has ambiguous parallel child carriers: {carriers}")
            node["children"] = child_carriers[0][1] if child_carriers else []
            for legacy_key in ("pages", "tabs", "nodes", "items"):
                node.pop(legacy_key, None)
            if "widgetList" in node and not isinstance(node.get("widgetList"), list):
                raise ValueError(f"{node_path}.widgetList must be an array")
            node.setdefault("widgetList", [])
            node["zone"] = _declared_container_zone(node, inherited_zone)
            declare_container_columns(node)
            normalize(node["children"], f"{node_path}.children", node["zone"])

    def bind_owners(nodes: list[Any], path: str) -> None:
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                continue
            node_path = f"{path}[{index}]"
            child_owners: dict[str, list[dict[str, Any]]] = {}
            for child in _list(node.get("children")):
                if not isinstance(child, dict):
                    continue
                if _text(child.get("containerType") or child.get("type")).lower() != "field":
                    continue
                child_widget_id = _text(child.get("widgetId"))
                if child_widget_id:
                    child_owners.setdefault(child_widget_id, []).append(child)
            for widget_index, widget in enumerate(_list(node.get("widgetList"))):
                if not isinstance(widget, dict):
                    raise ValueError(f"{node_path}.widgetList[{widget_index}] must be an object")
                widget_id = _text(widget.get("widgetId"))
                if not widget_id:
                    raise ValueError(f"{node_path}.widgetList[{widget_index}].widgetId is required")
                matches = child_owners.get(widget_id, [])
                if len(matches) > 1:
                    raise ValueError(f"widget {widget_id} has ambiguous field owners")
                owner = matches[0] if matches else node
                owner_id = _text(owner.get("containerId"))
                existing_owner = _text(widget.get("ownerContainerId"))
                if existing_owner and existing_owner != owner_id:
                    raise ValueError(f"widget {widget_id} owner conflicts: {existing_owner} != {owner_id}")
                if widget_id in bound_widgets:
                    raise ValueError(f"duplicate layout widgetId: {widget_id}")
                bound_widgets[widget_id] = widget
                widget["ownerContainerId"] = owner_id
                for source_name in (
                    "nativeLocator", "occurrenceIndex", "sourcePosition", "formStructureRole",
                ):
                    if source_name in owner and source_name not in widget:
                        widget[source_name] = deepcopy(owner.get(source_name))
            bind_owners(_list(node.get("children")), f"{node_path}.children")

    normalize(roots, "layoutContract.containerTree")
    bind_owners(roots, "layoutContract.containerTree")
    _tighten_relation_entry_authority(roots, bound_widgets)
    layout["containerTree"] = roots
    return {
        "owner": "C1",
        "paths": ("layoutContract",),
        "patches": {"layoutContract": layout},
    }


def _finalize_layout_dsl(contract: dict[str, Any]) -> None:
    result = _produce_final_layout_dsl(
        _dict(contract.get("layoutContract"))
    )
    _apply_final_layout_dsl(contract, result)


def _apply_final_layout_dsl(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    layout = _dict(contract.get("layoutContract"))
    layout.clear()
    layout.update(result["patches"]["layoutContract"])
    contract["layoutContract"] = layout


def assemble_unified_page_contract_v2(source_contract, *, node_actor_env=None, **kwargs):
    """Explicit node declarations are validated before scoped body admission exits."""
    from .node_component_validation import KEYS, validate_final_nodes
    from .field_presentation_usage import _feedback_assembly_scope
    from .form_configuration_compiler import FormConfigurationError
    from .native_advisory import project as project_native_advisory
    draft_feedback = kwargs.pop("draft_feedback", None)
    carrier = kwargs.pop("carrier", None)
    proof_sink = kwargs.pop("node_validation_proof", None)
    if isinstance(proof_sink, dict):
        proof_sink.clear()
    source_contract = project_native_advisory(source_contract, node_actor_env)
    raw_nodes = []
    def collect(value):
        if isinstance(value, list):
            for row in value:
                collect(row)
        elif isinstance(value, dict):
            if "type" in value or "semanticType" in value:
                raw_nodes.append(value)
            for key in ("children", "pages", "tabs", "nodes", "items"):
                if key in value:
                    collect(value[key])
    source = _dict(source_contract)
    marker = _dict(source.get("nativeFormProjection"))
    ui = _dict(source.get("ui")) or source
    raw_layout = marker.get("layout") if marker else _dict(_dict(ui.get("views")).get("form")).get("layout", [])
    collect(raw_layout)
    declarations = [n for n in raw_nodes if n.get("semanticType") in KEYS]
    if not declarations:
        contract = _assemble_unified_page_contract_v2(
            source_contract, node_actor_env=node_actor_env, **kwargs,
        )
        return contract
    references = set()
    for node in declarations:
        config = node.get("componentConfig")
        if not isinstance(config, dict):
            raise FormConfigurationError("FEEDBACK_CONFIG_INVALID", "componentConfig")
        ref = config.get("contentRef")
        if isinstance(ref, dict) and isinstance(ref.get("containerId"), str):
            references.add(ref["containerId"])
    admitted = set()
    for node in raw_nodes:
        if node.get("type") != "field":
            continue
        locator = node.get("native_locator") or node.get("nativeLocator")
        occurrence = node.get("occurrence_index", node.get("occurrenceIndex"))
        name = node.get("name")
        if not name or not locator or type(occurrence) is not int:
            continue
        widget_id = f"field.{name}.occ.{_fingerprint({'locator': locator, 'occurrence': occurrence})}"
        if widget_id in references:
            admitted.add((name, locator, occurrence))
    with _feedback_assembly_scope(admitted):
        try:
            contract = _assemble_unified_page_contract_v2(
                source_contract, node_actor_env=node_actor_env, **kwargs,
            )
        except FormConfigurationError:
            raise
        except ValueError as exc:
            raise FormConfigurationError("FEEDBACK_CONFIG_INVALID", "layoutContract.containerTree") from exc
        from .node_component_validation import walk
        tree = contract["layoutContract"]["containerTree"]
        projected = [n for n, _ in walk(tree) if n.get("semanticType") in KEYS]
        if len(projected) != len(declarations):
            raise FormConfigurationError(
                "FEEDBACK_CONFIG_INVALID",
                "layoutContract.containerTree",
                declared=len(declarations),
                projected=len(projected),
            )
        parsed_view = None
        if carrier is not None and node_actor_env is not None:
            model = _text(source.get("model") or source_contract.get("model"))
            resolved_view_id = _positive_int(
                source.get("view_id")
                or _dict(source.get("view_ids_by_type")).get("form")
                or _dict(_dict(source.get("views")).get("form")).get("view_id"),
                0,
            )
            if model and resolved_view_id:
                parsed_view = carrier.fetch(node_actor_env, model, "form", resolved_view_id)
        proof = validate_final_nodes(
            node_actor_env,
            contract,
            deepcopy(tree),
            apply_visibility=False,
            draft_feedback=draft_feedback,
            parsed_view=parsed_view,
            evaluate_runtime=False,
            collect_proof=True,
        )
        if isinstance(proof_sink, dict):
            proof_sink.update(proof or {})
        _assert_no_frontend_implementation_identity(contract)
        return contract


def _has_visible_submission_readiness_body_field(contract: dict[str, Any]) -> bool:
    """True when a native readiness occurrence exists and is not statically hidden.

    The notice replaces the native body occurrence, so an occurrence hidden by
    its own ``invisible`` or by a hidden ancestor must not produce a page-header
    notice either.
    """
    tree = contract.get("layoutContract")
    if not isinstance(tree, dict):
        return False
    roots = tree.get("containerTree")
    if not isinstance(roots, list):
        return False

    def walk(nodes: list[Any], ancestor_hidden: bool = False) -> bool:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            hidden = ancestor_hidden or statically_hidden(node)
            if _text(node.get("type") or node.get("containerType")).lower() == "field" \
                    and _text(node.get("name")) == "submission_readiness_display":
                # A field can occur more than once in one view. Skip hidden
                # occurrences and keep scanning; any visible occurrence is
                # enough to justify the page-header notice.
                if not hidden:
                    return True
                continue
            children = node.get("children")
            if isinstance(children, list) and walk(children, hidden):
                return True
        return False

    return walk(roots)


def _suppress_notice_owned_body_fields(contract: dict[str, Any]) -> None:
    """Hide native body occurrences of a field published through ``noticeContract``.

    The readiness content is handed to the page-header notice, so the native
    body occurrence must not render a second time. Only the layout occurrence
    is suppressed: the field value, widget status/auth and the native XML stay
    authoritative. Nodes are never removed from ``children``, so parent
    ``widgetList`` ownership bindings remain intact. A container whose every
    direct field child is one such field (the single-field project-overview
    readiness group) is suppressed as well, so its now-empty group caption does
    not survive as a stray heading.
    """
    tree = contract.get("layoutContract")
    if not isinstance(tree, dict):
        return
    roots = tree.get("containerTree")
    if not isinstance(roots, list):
        return

    def walk(nodes: list[Any]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            children = node.get("children")
            if isinstance(children, list):
                walk(children)
            kind = _text(node.get("type") or node.get("containerType")).lower()
            if kind == "field":
                if _text(node.get("name")) == "submission_readiness_display":
                    node["visible"] = False
                continue
            if children and all(
                isinstance(child, dict)
                and _text(child.get("type") or child.get("containerType")).lower() == "field"
                and _text(child.get("name")) == "submission_readiness_display"
                for child in children
            ):
                node["visible"] = False

    walk(roots)


def _native_view_identity_for(source: dict[str, Any], view_type: str) -> dict[str, Any]:
    key = "tree" if _text(view_type).lower() in {"tree", "list"} else _text(view_type).lower()
    views = _dict(_dict(source.get("ui")).get("views")) or _dict(source.get("views"))
    view = _dict(views.get(key))
    identity = _dict(view.get("viewIdentity") or view.get("view_identity"))
    actual_type = _text(identity.get("viewType"))
    if identity and not actual_type:
        # A legacy view identity carrier is not a P0-4 occurrence identity.
        return {}
    if identity and actual_type != key:
        raise ValueError(
            "native View identity type mismatch: expected=%s actual=%s"
            % (key, actual_type)
        )
    return identity


def _bind_native_occurrence_identities(
    contract: dict[str, Any],
    source: dict[str, Any],
    *,
    view_identity: dict[str, Any] | None = None,
) -> None:
    """Bind one deterministic identity shape to native Form/List/button nodes."""
    page_info = _dict(contract.get("pageInfo"))
    view_type = _text(page_info.get("viewType") or page_info.get("layoutType")).lower()
    if view_type not in {"form", "tree", "list"}:
        return
    view_identity = view_identity or _native_view_identity_for(source, view_type)
    if not view_identity:
        return

    def occurrence(
        *,
        kind: str,
        name: Any,
        locator: Any,
        index: Any,
        source_position: Any = None,
        native_attributes: Any = None,
    ) -> dict[str, Any]:
        return build_native_occurrence_identity(
            view_identity,
            kind=kind,
            name=name,
            native_locator=locator,
            occurrence_index=index,
            source_position=source_position,
            native_attributes=native_attributes,
        )

    field_identities: dict[str, dict[str, Any]] = {}

    def bind_layout_nodes(nodes: list[Any]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            bind_layout_nodes(_list(node.get("children")))
            locator = _text(node.get("nativeLocator") or node.get("native_locator"))
            occurrence_index = _positive_int(
                node.get("occurrenceIndex") or node.get("occurrence_index"),
                0,
            )
            if locator and occurrence_index:
                node_type = _text(node.get("type") or node.get("containerType")).lower()
                identity_kind = (
                    node_type if node_type in {"field", "widget"} else "container"
                )
                identity_name = _text(
                    node.get("name")
                    or node.get("fieldCode")
                    or node.get("containerId")
                    or node_type
                )
                native_identity = occurrence(
                    kind=identity_kind,
                    name=identity_name,
                    locator=locator,
                    index=occurrence_index,
                    source_position=node.get("sourcePosition", node.get("source_position")),
                    native_attributes=node.get("attributes"),
                )
                node["nativeIdentity"] = native_identity
                if identity_kind == "field":
                    for identity_key in (
                        node.get("containerId"),
                        node.get("widgetId"),
                    ):
                        identity_key = _text(identity_key)
                        if identity_key:
                            field_identities[identity_key] = native_identity
                for widget in _list(node.get("widgetList")):
                    if isinstance(widget, dict):
                        owner_key = _text(
                            widget.get("ownerContainerId")
                            or widget.get("owner_container_id")
                            or widget.get("widgetId")
                        )
                        owner_identity = field_identities.get(owner_key)
                        if owner_identity:
                            widget["nativeIdentity"] = deepcopy(owner_identity)
                        else:
                            widget.pop("nativeIdentity", None)

    bind_layout_nodes(_list(_dict(contract.get("layoutContract")).get("containerTree")))

    for rule in _list(_dict(contract.get("actionContract")).get("actionRuleList")):
        if not isinstance(rule, dict):
            continue
        native_identity = _dict(rule.get("nativeIdentity"))
        locator = _text(
            native_identity.get("nativeLocator")
            or native_identity.get("native_locator")
        )
        occurrence_index = _positive_int(
            native_identity.get("occurrenceIndex")
            or native_identity.get("occurrence_index"),
            0,
        )
        if not locator or not occurrence_index:
            continue
        normalized_native_identity = occurrence(
            kind="button",
            name=(
                native_identity.get("name")
                or rule.get("actionKey")
                or rule.get("actionId")
            ),
            locator=locator,
            index=occurrence_index,
            source_position=native_identity.get(
                "sourcePosition",
                native_identity.get("source_position"),
            ),
            native_attributes={
                "context": native_identity.get("contextRaw") or native_identity.get("context_raw"),
                "domain": native_identity.get("domainRaw") or native_identity.get("domain_raw"),
                "options": native_identity.get("optionsRaw") or native_identity.get("options_raw"),
            },
        )
        normalized_native_identity.update({
            key: deepcopy(native_identity.get(key))
            for key in (
                "type", "id", "string", "title", "help", "special", "icon",
            )
            if native_identity.get(key) not in (None, "")
        })
        normalized_native_identity.update({
            canonical: deepcopy(native_identity.get(source))
            for source, canonical in (
                ("data_hotkey", "dataHotkey"),
                ("canonical_region", "canonicalRegion"),
                ("projection_region", "projectionRegion"),
                ("confirm_raw", "confirmRaw"),
            )
            if native_identity.get(source) not in (None, "")
        })
        normalized_native_identity["authoritative"] = (
            native_identity.get("authoritative") is not False
        )
        rule["nativeIdentity"] = normalized_native_identity

    collection_key = "tree" if view_type in {"tree", "list"} else view_type
    views = _dict(_dict(source.get("ui")).get("views")) or _dict(source.get("views"))
    collection_view = _dict(views.get(collection_key))
    if collection_key != "tree":
        return
    column_occurrences: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for row in _list(collection_view.get("column_occurrences")):
        if not isinstance(row, dict):
            continue
        field_code = _text(row.get("name"))
        attributes = _dict(row.get("attributes"))
        native_identity = occurrence(
            kind="column",
            name=field_code,
            locator=row.get("native_locator"),
            index=row.get("occurrence_index"),
            source_position=row.get("source_position"),
            native_attributes=attributes,
        )
        occurrence_key = _text(native_identity.get("occurrenceKey"))
        if not occurrence_key or occurrence_key in seen_keys:
            raise ValueError("duplicate or missing List column occurrence identity")
        seen_keys.add(occurrence_key)
        column_occurrences.append({
            "occurrenceKey": occurrence_key,
            "fieldCode": field_code,
            "nativeIdentity": native_identity,
            "label": _text(attributes.get("string") or row.get("label") or field_code),
            "widget": _text(attributes.get("widget") or row.get("widget")),
            "optional": _text(attributes.get("optional")),
            "sum": _text(attributes.get("sum")),
            "modifiers": deepcopy(_dict(row.get("modifiers"))),
            "domainRaw": _text(attributes.get("domain")),
            "contextRaw": _text(attributes.get("context")),
            "optionsRaw": _text(attributes.get("options")),
        })
    if column_occurrences:
        profile = _dict(_dict(contract.get("layoutContract")).get("listProfile"))
        profile["columnOccurrences"] = column_occurrences
        profile["sourceAuthority"] = {
            "kind": "native_tree_view_occurrences",
            "authorities": ["ir.ui.view", "ir.model.fields", "ir.actions.act_window"],
            "projectionOnly": True,
            "noBusinessFactAuthority": True,
            "runtimeCarrier": "ui.contract.v2.layoutContract.listProfile",
        }
        contract["layoutContract"]["listProfile"] = profile


def _evaluate_native_occurrence_identities(
    contract_snapshot: dict[str, Any],
    source: dict[str, Any],
    *,
    view_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    projection = deepcopy(_dict(contract_snapshot))
    _bind_native_occurrence_identities(
        projection,
        source,
        view_identity=view_identity,
    )
    return {
        "layoutContract": _dict(projection.get("layoutContract")),
        "actionContract": _dict(projection.get("actionContract")),
    }


def _produce_native_occurrence_layout(
    evaluation: dict[str, Any],
) -> SectionProducerResult:
    return {
        "owner": "C1",
        "paths": ("layoutContract",),
        "patches": {
            "layoutContract": deepcopy(
                _dict(evaluation.get("layoutContract"))
            ),
        },
    }


def _produce_native_occurrence_actions(
    evaluation: dict[str, Any],
) -> SectionProducerResult:
    return {
        "owner": "R2",
        "paths": ("actionContract",),
        "patches": {
            "actionContract": deepcopy(
                _dict(evaluation.get("actionContract"))
            ),
        },
    }


def rebind_native_occurrence_identities(
    contract: dict[str, Any],
    source: dict[str, Any],
    *,
    view_identity: dict[str, Any] | None = None,
) -> None:
    """Restore native occurrence authority after post-assembly mutations.

    Handler finalizers may merge new Action rules or replace List profiles after
    the initial assembly. Those mutations can reintroduce legacy action
    identities or drop column occurrences. The final response boundary rebinds
    the same deterministic identity function once, instead of asking every
    extension to duplicate P0-4 projection rules.
    """
    _bind_native_occurrence_identities(
        contract,
        source,
        view_identity=view_identity,
    )


def _page_composition_field_codes(contract: dict[str, Any]) -> set[str]:
    codes: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        node_type = _text(value.get("type") or value.get("containerType")).lower()
        if node_type == "field":
            name = _text(value.get("name") or value.get("fieldCode"))
            if name:
                codes.add(name)
        widget_id = _text(value.get("widgetId"))
        if widget_id and widget_id.startswith("field."):
            codes.add(widget_id.split(".", 1)[1].rsplit(".occ.", 1)[0])
        for key in ("children", "widgetList"):
            visit(value.get(key))

    visit(_dict(contract.get("layoutContract")).get("containerTree"))
    for key in _dict(_dict(contract.get("dataContract")).get("mainData")):
        codes.add(key)
    return codes


def _page_composition_widget_field_codes(contract: dict[str, Any]) -> set[str]:
    """Field codes of actual rendered form widgets, excluding chatter/system
    field nodes that are not part of the business field projection."""
    codes: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        widget_id = _text(value.get("widgetId"))
        if widget_id and widget_id.startswith("field."):
            codes.add(widget_id.split(".", 1)[1].rsplit(".occ.", 1)[0])
        for key in ("children", "widgetList"):
            visit(value.get(key))

    visit(_dict(contract.get("layoutContract")).get("containerTree"))
    return codes


def _produce_page_composition_contract(
    contract: dict[str, Any],
    source: dict[str, Any],
) -> SectionProducerResult:
    form_structure_source = _dict(source.get("formStructureContract") or source.get("form_structure_contract"))
    form_governance = _dict(source.get("form_governance"))
    raw_ownership = (
        source.get("field_ownership")
        or source.get("fieldOwnership")
        or form_structure_source.get("fieldOwnership")
        or form_governance.get("field_ownership")
    )
    ownership = deepcopy(raw_ownership) if isinstance(raw_ownership, dict) else {}
    slots = _list(_dict(contract.get("formStructureContract")).get("slots"))
    slot_ids = {
        _text(item.get("id") or item.get("slot"))
        for item in slots
        if isinstance(item, dict) and _text(item.get("id") or item.get("slot"))
    }
    field_groups = _list(
        _dict(
            _dict(contract.get("dataContract")).get("dataMeta")
        ).get("fieldGroups", {}).get("groups")
    )
    group_ids = {
        _text(item.get("id") or item.get("name") or item.get("group"))
        for item in field_groups
        if isinstance(item, dict) and _text(item.get("id") or item.get("name") or item.get("group"))
    }
    for slot in slots:
        for group in _list(slot.get("groups")):
            group_identity = _text(group.get("name") or group.get("id") or group.get("group"))
            if group_identity:
                group_ids.add(group_identity)
    field_codes = _page_composition_field_codes(contract)
    widget_field_codes = _page_composition_widget_field_codes(contract)
    owned_field_codes = {
        (_text(raw_field_ref)[6:] if _text(raw_field_ref).startswith("field:") else _text(raw_field_ref))
        for raw_field_ref in ownership
    }
    diagnostics: list[dict[str, Any]] = []
    seen_fields: set[str] = set()
    normalized: dict[str, dict[str, Any]] = {}
    identity_slot_present = "identity" in slot_ids

    def _diag(code: str, rule: str, **extra: Any) -> None:
        row: dict[str, Any] = {
            "code": code,
            "severity": "error",
            "validationRule": rule,
            "model": _text(contract.get("pageInfo", {}).get("model")),
            "action_id": _positive_int(source.get("action_id"), 0) or None,
            "view_id": _positive_int(source.get("view_id"), 0) or None,
        }
        row.update(extra)
        diagnostics.append(row)

    for raw_field_ref, raw_entry in ownership.items():
        field_ref = _text(raw_field_ref)
        entry = _dict(raw_entry)
        field_code = field_ref[6:] if field_ref.startswith("field:") else field_ref
        slot_ref = _text(entry.get("ownerSlotRef"))
        group_ref = _text(entry.get("ownerGroupRef"))
        if not field_code or not field_code in field_codes:
            _diag("PAGE_COMPOSITION_FIELD_REF_INVALID", "V1", fieldRef=field_ref)
        slot_id = slot_ref[5:] if slot_ref.startswith("slot:") else slot_ref
        if not slot_ref or slot_id not in slot_ids:
            _diag("PAGE_COMPOSITION_SLOT_REF_INVALID", "V2", fieldRef=field_ref, ownerSlotRef=slot_ref)
        if group_ref:
            group_id = group_ref[6:] if group_ref.startswith("group:") else group_ref
            if group_id not in group_ids:
                _diag("PAGE_COMPOSITION_GROUP_REF_INVALID", "V3", fieldRef=field_ref, ownerGroupRef=group_ref)
        if slot_id == "identity" and not identity_slot_present:
            _diag("PAGE_COMPOSITION_IDENTITY_SLOT_MISSING", "V5", fieldRef=field_ref, ownerSlotRef=slot_ref)
        if slot_id != "identity" and not group_ref:
            _diag("PAGE_COMPOSITION_SECTION_GROUP_MISSING", "V6", fieldRef=field_ref, ownerSlotRef=slot_ref)
        if field_ref in seen_fields:
            _diag("PAGE_COMPOSITION_DUPLICATE_PRIMARY", "V4", fieldRef=field_ref)
        seen_fields.add(field_ref)
        normalized[field_ref] = {"ownerSlotRef": slot_ref, **({"ownerGroupRef": group_ref} if group_ref else {})}

    composition_class = "formal"
    if diagnostics:
        composition_class = "incomplete"
    if not ownership:
        legacy_compatible = source.get("legacy_compatible") is True
        composition_class = "legacy_compatible" if legacy_compatible else "unclassified_historical"
        diagnostics.append({
            "code": "PAGE_COMPOSITION_FIELD_OWNERSHIP_MISSING",
            "severity": "warning",
            "validationRule": "V10",
            "legacyCompatible": legacy_compatible,
        })

    page_composition = {
        "class": composition_class,
        "diagnostics": diagnostics,
        "schemaVersion": _text(_dict(contract.get("pageInfo")).get("contractVersion")),
        "permissionSemanticsPreserved": True,
    }
    return {
        "owner": "C1",
        "paths": ("fieldOwnership", "pageComposition"),
        "patches": {
            "fieldOwnership": normalized,
            "pageComposition": page_composition,
        },
    }


def _page_composition_contract(
    contract: dict[str, Any],
    source: dict[str, Any],
) -> None:
    result = _produce_page_composition_contract(contract, source)
    _apply_page_composition_contract(contract, result)


def _apply_page_composition_contract(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    contract["fieldOwnership"] = _sync_contract_value(
        contract.get("fieldOwnership"),
        result["patches"]["fieldOwnership"],
    )
    contract["pageComposition"] = _sync_contract_value(
        contract.get("pageComposition"),
        result["patches"]["pageComposition"],
    )


def _native_relation_color_tree(subview: dict[str, Any]) -> dict[str, Any]:
    """Project the supported read-only native relation name and color columns."""
    if _dict(subview.get("policies")).get("inline_edit") is not False:
        return {}
    tree = _dict(subview.get("tree"))
    rows = _list(tree.get("column_occurrences"))
    if len(rows) != 2 or not all(isinstance(row, dict) for row in rows):
        return {}
    if any(
        _dict(row.get("modifiers")).get(flag) or _dict(row.get("attributes")).get(flag) not in (None, "", False)
        for row in rows for flag in ("invisible", "column_invisible")
    ):
        return {}
    name = next((row for row in rows if row.get("name") == "display_name"
                 and row.get("widget_source") != "native_explicit"), None)
    color = next((row for row in rows if row.get("widget") == "color_picker"
                  and row.get("widget_source") == "native_explicit"
                  and row.get("field_type") == "integer"), None)
    if not name or not color or name is color or not color.get("name") or not color.get("native_locator"):
        return {}
    schema = {_text(row.get("name")): row for row in _list(tree.get("columns_schema")) if isinstance(row, dict)}
    def label(row):
        return _text(_dict(row.get("attributes")).get("string") or schema.get(row["name"], {}).get("label"))
    name_label, color_label = label(name), label(color)
    if not name_label or not color_label:
        return {}
    return {
        "colorField": color["name"],
        "colorLocator": color["native_locator"],
        "nameLabel": name_label,
        "colorLabel": color_label,
        "colorFirst": rows[0] is color,
    }


def _strict_field_descriptor(
    widget: dict[str, Any],
    *,
    currency_digits_by_field: dict[str, list[int]] | None = None,
    model_name: str = "",
    dynamic_selection_fields: set[str] | None = None,
) -> dict[str, Any] | None:
    dynamic_selection_fields = dynamic_selection_fields or set()
    legacy = _dict(widget.get("fieldDescriptor"))
    config = _dict(widget.get("componentConfig"))
    if not legacy:
        return None
    field_type = _text(config.get("fieldType") or legacy.get("type") or legacy.get("ttype"))
    # ``legacy.widget`` may be a compatibility default such as ``char`` or
    # ``float``. Only the occurrence-level nativeWidget marker is authoritative;
    # otherwise project the field type to a token in native_widgets.
    projection = _project_native_field_widget_contract(
        field_type=field_type,
        native_widget_type=_text(config.get("nativeWidget")),
        fallback_widget_type=_text(widget.get("widgetType")),
        declared_semantic=_text(config.get("semanticType") or legacy.get("semantic")),
        legacy_descriptor=legacy,
    )
    widget_type = projection["widgetType"]
    semantic_type = projection["semanticType"]
    descriptor = {
        "schemaVersion": "1.0.0",
        "fieldCode": _text(widget.get("fieldCode") or legacy.get("name")),
        "label": _text(widget.get("label") or legacy.get("string") or legacy.get("label")),
        "fieldType": field_type,
        "widgetType": widget_type,
        "semanticType": semantic_type,
    }
    for key in ("required", "readonly", "invisible", "technical"):
        if isinstance(config.get(key), bool):
            descriptor[key] = config[key]
        elif isinstance(legacy.get(key), bool):
            descriptor[key] = legacy[key]
    if semantic_type == "unsupported_native_widget" or widget_type in {"activity_exception", "label_selection"}:
        descriptor["readonly"] = True
    if field_type == "properties":
        # Odoo properties are a structured editor protocol. Until the shared
        # frontend declares one, keep the field out of the ordinary business
        # body and never project its structured value as char-like text.
        descriptor["readonly"] = True
        descriptor["technical"] = True
    if field_type == "many2one_reference":
        # The native producer already resolved model_field. The final wire
        # boundary must preserve that declaration, never reconstruct it.
        reference_model_field = config.get("referenceModelField")
        if (not isinstance(reference_model_field, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", reference_model_field)
                or reference_model_field == descriptor["fieldCode"]):
            raise ValueError("FIELD_DESCRIPTOR_REFERENCE_MODEL_FIELD_INVALID")
        descriptor["referenceModelField"] = reference_model_field
    relation = _text(config.get("relation") or legacy.get("relation"))
    relation_field = _text(config.get("relationField") or legacy.get("relation_field"))
    selection = (
        config.get("selection")
        if isinstance(config.get("selection"), list) and config.get("selection")
        else legacy.get("selection")
    )
    currency_field = _text(
        config.get("currencyField")
        or config.get("currency_field")
        or legacy.get("currencyField")
        or legacy.get("currency_field")
    )
    field_code = _text(widget.get("fieldCode") or legacy.get("name"))
    digits = config.get("digits") if isinstance(config.get("digits"), list) else legacy.get("digits")
    if (
        field_type == "monetary"
        and not isinstance(digits, list)
        and currency_digits_by_field
    ):
        digits = currency_digits_by_field.get(field_code)
    attachment_role = _text(config.get("attachmentRole") or legacy.get("attachmentRole"))
    if relation == "ir.attachment" and not attachment_role and model_name and field_code:
        attachment_role = f"attachment:{model_name}:{field_code}"
    if relation:
        descriptor["relation"] = relation
    if relation_field:
        descriptor["relationField"] = relation_field
    relation_active_actions = legacy.get("relationActiveActions")
    if relation_active_actions is None:
        relation_active_actions = legacy.get("relation_active_actions")
    if isinstance(relation_active_actions, dict) and relation_active_actions:
        descriptor["relationActiveActions"] = deepcopy(relation_active_actions)
    for key in ("domain", "domainExpression", "context"):
        value = config.get(key)
        if value is None:
            value = legacy.get(key)
        if value is None and key == "domainExpression":
            # Native occurrences compile snake_case metadata before the final
            # wire descriptor is normalized to camelCase. Keep that expression
            # (including explicit unsupported declarations) with its raw domain.
            value = legacy.get("domain_expression")
        if value is not None:
            descriptor[key] = deepcopy(value)
    for key in ("relationEntry", "widgetOptions", "subview", "formStructureRole"):
        value = config.get(key)
        if not isinstance(value, dict):
            value = legacy.get(key)
        if isinstance(value, dict) and value:
            descriptor[key] = deepcopy(value)
    subview = _dict(descriptor.get("subview"))
    subview.pop("readonlyColorTree", None)
    if field_type == "many2many" and _dict(descriptor.get("relationEntry")).get("can_read") is True:
        native_color_tree = _native_relation_color_tree(subview)
        if native_color_tree:
            subview["readonlyColorTree"] = native_color_tree
    if widget_type == "activity_exception":
        # Odoo's native activity_exception declares this sibling dependency.
        descriptor.setdefault("widgetOptions", {})["activityExceptionIconField"] = "activity_exception_icon"
    for key in ("filename", "surfaceRole", "help"):
        value = _text(config.get(key) or legacy.get(key))
        if value:
            descriptor[key] = value
    ui_usage = _text(config.get("uiUsage") or legacy.get("uiUsage") or legacy.get("sc_ui_usage"))
    if ui_usage:
        descriptor["uiUsage"] = ui_usage
    if isinstance(selection, list) and selection:
        pairs: list[list[str]] = []
        for item in selection:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                key, label = item
            elif isinstance(item, dict):
                key = item.get("value", item.get("key"))
                label = item.get("label")
            else:
                continue
            if _text(key) and _text(label):
                pairs.append([_text(key), _text(label)])
        if pairs:
            descriptor["selection"] = pairs
    if (
        field_type == "selection"
        and field_code in dynamic_selection_fields
        and not descriptor.get("selection")
    ):
        descriptor["selection"] = []
        descriptor["selectionDynamic"] = True
    if isinstance(digits, list) and len(digits) == 2:
        descriptor["digits"] = digits
    if currency_field:
        descriptor["currencyField"] = currency_field
    size = config.get("size") if isinstance(config.get("size"), int) else legacy.get("size")
    if isinstance(size, int) and size > 0:
        descriptor["size"] = size
    for source_key, contract_key in (
        ("change_default", "changeDefault"),
        ("definition_record", "definitionRecord"),
        ("definition_record_field", "definitionRecordField"),
        ("group_operator", "groupOperator"),
        ("searchable", "searchable"),
        ("sortable", "sortable"),
        ("store", "store"),
        ("translate", "translate"),
        ("trim", "trim"),
    ):
        value = config.get(source_key)
        if value is None:
            value = legacy.get(source_key)
        if isinstance(value, (bool, str)) and value != "":
            descriptor[contract_key] = value
    related = config.get("related") if config.get("related") is not None else legacy.get("related")
    if isinstance(related, str) and related.strip():
        related = [related.strip()]
    if isinstance(related, (list, tuple)):
        related_path = [str(item).strip() for item in related if str(item).strip()]
        if related_path:
            descriptor["related"] = related_path
    if semantic_type == "percentage":
        descriptor["unit"] = {"kind": "percent", "code": "percent", "label": "%"}
    elif semantic_type == "duration":
        descriptor["unit"] = {"kind": "duration", "code": "hour", "label": "小时"}
    temporal = project_declared_field_temporal(field_type)
    if temporal:
        descriptor["temporal"] = temporal
    if relation == "ir.attachment" and attachment_role:
        descriptor["attachmentRole"] = attachment_role
    if semantic_type == "money" and not descriptor.get("currencyField"):
        return None
    return descriptor


def _produce_upgraded_contract_layout(
    contract_snapshot: dict[str, Any],
    *,
    env: Any = None,
) -> SectionProducerResult:
    source_contract = _dict(contract_snapshot)
    layout = deepcopy(_dict(source_contract.get("layoutContract")))
    currency_digits_by_field: dict[str, list[int]] = {}
    main_data = _dict(_dict(source_contract.get("dataContract")).get("mainData"))
    page_info = _dict(source_contract.get("pageInfo"))
    model_name = _text(page_info.get("model"))
    record_id = _positive_int(main_data.get("id"), 0)
    monetary_field_codes: set[str] = set()
    dynamic_selection_fields: set[str] = set()
    labels = {}
    if env is not None and model_name and record_id:
        labels = selection_display_values(env[model_name], [main_data]).get(record_id, {})
    if env is not None and model_name:
        try:
            model = env[model_name]
            for field_name, field_obj in getattr(model, "_fields", {}).items():
                if getattr(field_obj, "type", None) != "selection":
                    continue
                raw_selection = getattr(field_obj, "selection", None)
                if callable(raw_selection) or (
                    isinstance(raw_selection, str)
                    and callable(getattr(model, raw_selection, None))
                ):
                    dynamic_selection_fields.add(field_name)
        except Exception:
            dynamic_selection_fields = set()

    def collect_currency_fields(rows: list[Any]) -> None:
        for row in rows:
            node = _dict(row)
            for widget in _list(node.get("widgetList")):
                config = _dict(_dict(widget).get("componentConfig"))
                legacy = _dict(_dict(widget).get("fieldDescriptor"))
                field_code = _text(_dict(widget).get("fieldCode") or legacy.get("name"))
                if _text(config.get("fieldType")) == "monetary" and field_code:
                    monetary_field_codes.add(field_code)
            collect_currency_fields(_list(node.get("children")))

    collect_currency_fields(_list(layout.get("containerTree")))
    if env is not None and model_name and monetary_field_codes:
        model = env[model_name]
        record = model.browse(record_id).exists() if record_id else model.browse()
        for field_code in monetary_field_codes:
            field = getattr(model, "_fields", {}).get(field_code)
            if field is None or getattr(field, "type", "") != "monetary":
                continue
            try:
                currency_field = field.get_currency_field(model)
                currency = record[currency_field] if record else None
            except Exception:
                currency = None
            precision = currency.decimal_places if currency else None
            if type(precision) is int and precision >= 0:
                currency_digits_by_field[field_code] = [16, precision]

    def walk(rows: list[Any]) -> None:
        for row in rows:
            node = _dict(row)
            node.pop("_relationActiveActions", None)
            widgets = _list(node.get("widgetList"))
            for widget in widgets:
                if not isinstance(widget, dict):
                    continue
                strict = _strict_field_descriptor(
                    widget,
                    currency_digits_by_field=currency_digits_by_field,
                    model_name=model_name,
                    dynamic_selection_fields=dynamic_selection_fields,
                )
                if strict:
                    display = labels.get(strict["fieldCode"])
                    if display and strict.get("selection"):
                        for pair in strict["selection"]:
                            if pair[0] == display["value"]:
                                pair[1] = display["label"]
                    widget["fieldDescriptor"] = strict
                    widget.pop("componentKey", None)
                elif _text(_dict(widget.get("fieldDescriptor")).get("type") or _dict(widget.get("fieldDescriptor")).get("ttype")) == "monetary":
                    widget.pop("fieldDescriptor", None)
            walk(_list(node.get("children")))

    walk(_list(layout.get("containerTree")))
    return {
        "owner": "C1",
        "paths": ("layoutContract",),
        "patches": {"layoutContract": layout},
    }


def _upgrade_contract_v2_field_descriptors(
    contract: dict[str, Any],
    *,
    env: Any = None,
) -> dict[str, Any]:
    """Compatibility return wrapper around the pure C1 layout upgrade."""
    result = _produce_upgraded_contract_layout(contract, env=env)
    out = dict(contract)
    out["layoutContract"] = result["patches"]["layoutContract"]
    return out


def _apply_upgraded_contract_layout(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    layout_contract = _dict(contract.get("layoutContract"))
    contract["layoutContract"] = _sync_contract_value(
        layout_contract,
        result["patches"]["layoutContract"],
    )


def _assert_no_frontend_implementation_identity(value: Any, path: str = "$") -> None:
    """Backend V2.7 contract may not publish renderer/component identities."""
    opaque_value_keys = {
        "dataContract", "dataPatch", "dataMeta", "mainData", "datasets",
        "payload", "actionPayload", "context", "domain", "options", "optionsRaw",
        "values", "value", "value_json", "valueJson", "default_vals",
    }
    if isinstance(value, list):
        for index, item in enumerate(value):
            _assert_no_frontend_implementation_identity(item, f"{path}[{index}]")
        return
    if not isinstance(value, dict):
        return
    for key, child in value.items():
        if key in {"componentKey", "component_key", "componentRegistry"}:
            raise ValueError(
                f"CONTRACT_V27_FRONTEND_IMPLEMENTATION_IDENTITY:{path}.{key}"
            )
        if key in opaque_value_keys:
            continue
        _assert_no_frontend_implementation_identity(child, f"{path}.{key}")


def _produce_scene_envelope(
    scene_envelope_snapshot: dict[str, Any] | None,
) -> SectionProducerResult:
    patches: dict[str, dict[str, Any]] = {}
    if isinstance(scene_envelope_snapshot, dict) and scene_envelope_snapshot:
        patches = {"sceneEnvelope": deepcopy(scene_envelope_snapshot)}
    return {
        "owner": "R3",
        "paths": ("sceneEnvelope",),
        "patches": patches,
    }


def _apply_scene_envelope(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("sceneEnvelope")
    if not patch:
        return
    contract["sceneEnvelope"] = _sync_contract_value(
        contract.get("sceneEnvelope"),
        patch,
    )


def _assemble_unified_page_contract_v2(
    source_contract: dict[str, Any],
    *,
    source_type: str = "",
    client_type: str = "web_pc",
    request_id: str = "request.upc.v2.assembler",
    trace_id: str = "",
    stage_timings: dict[str, int] | None = None,
    node_actor_env=None,
    contract_version: str = CONTRACT_VERSION,
    scene_envelope: dict[str, Any] | None = None,
    runtime_source_digest: dict[str, str] | None = None,
) -> dict[str, Any]:
    started_at = time.monotonic()
    source = _dict(source_contract)
    resolved = _resolve_source_type(source, source_type)
    payload = _extract_source_payload(source, resolved)
    if resolved == "scene_contract":
        contract = _assemble_scene_contract(payload, client_type=client_type, request_id=request_id)
    elif resolved == "page_orchestration":
        contract = _assemble_page_orchestration(payload, client_type=client_type, request_id=request_id)
    elif resolved == "ui.contract":
        contract = _assemble_ui_contract(
            source,
            client_type=client_type,
            request_id=request_id,
            source_type=resolved,
            fact_env=node_actor_env,
        )
    elif resolved == "native_form_projection":
        contract = _assemble_native_form_projection(
            source,
            client_type=client_type,
            request_id=request_id,
            fact_env=node_actor_env,
        )
    elif resolved == "native_surface_projection":
        contract = _assemble_ui_contract(
            source,
            client_type=client_type,
            request_id=request_id,
            source_type=resolved,
            fact_env=node_actor_env,
        )
    else:
        contract = _assemble_unknown(source, client_type=client_type, request_id=request_id)
    native_target_result = _produce_native_action_execution_targets(
        _dict(contract.get("actionContract")),
        node_actor_env,
    )
    _apply_action_contract_result(contract, native_target_result)
    assembled_at = time.monotonic()
    occurrence_evaluation = _evaluate_native_occurrence_identities(
        contract,
        source,
    )
    occurrence_layout_result = _produce_native_occurrence_layout(
        occurrence_evaluation
    )
    occurrence_action_result = _produce_native_occurrence_actions(
        occurrence_evaluation
    )
    _apply_collection_visual_profiles(contract, occurrence_layout_result)
    _apply_action_contract_result(contract, occurrence_action_result)
    widget_evaluation = _evaluate_native_view_widget_payloads(
        contract,
        node_actor_env,
    )
    widget_layout_result = _produce_native_widget_payload_layout(
        _dict(contract.get("layoutContract")),
        widget_evaluation,
    )
    widget_status_result = _produce_native_widget_payload_status(
        _dict(contract.get("statusContract")),
        widget_evaluation,
    )
    _apply_native_widget_payload_layout(contract, widget_layout_result)
    _apply_native_widget_payload_status(contract, widget_status_result)
    merge_result = _produce_merged_action_rules(contract)
    _apply_action_contract_result(contract, merge_result)
    merged_status_patch = merge_result["patches"].get("statusContract")
    if merged_status_patch:
        _apply_computed_action_button_statuses(
            contract,
            merged_status_patch["buttonStatus"],
        )
    _validate_action_view_scope(
        contract,
        action_bound=bool(source.get("action_identity") and source.get("action_view_set")),
    )
    demotion_result = _produce_native_inherited_action_demotion(
        _dict(contract.get("actionContract"))
    )
    _apply_action_contract_result(contract, demotion_result)
    actions_merged_at = time.monotonic()
    layout_action_result = _produce_native_layout_action_references(
        _dict(contract.get("layoutContract")),
        _dict(contract.get("actionContract")),
    )
    _apply_collection_visual_profiles(contract, layout_action_result)
    final_layout_result = _produce_final_layout_dsl(
        _dict(contract.get("layoutContract"))
    )
    _apply_final_layout_dsl(contract, final_layout_result)
    actions_bound_at = time.monotonic()
    if resolved in {
        "ui.contract",
        "native_form_projection",
        "native_surface_projection",
    }:
        page_composition_result = _produce_page_composition_contract(
            contract,
            source,
        )
        _apply_page_composition_contract(contract, page_composition_result)
    if re.match(r"^2\.[67]\.", contract_version):
        upgrade_result = _produce_upgraded_contract_layout(
            contract,
            env=node_actor_env,
        )
        _apply_upgraded_contract_layout(contract, upgrade_result)
    projected_contract = {
        **contract,
        "pageInfo": {
            **(_dict(contract.get("pageInfo"))),
            "contractVersion": contract_version,
        },
    }
    scene_result = _produce_scene_envelope(scene_envelope)
    _apply_scene_envelope(projected_contract, scene_result)
    _assert_no_frontend_implementation_identity(projected_contract)
    seal_source = source if resolved in {
        "ui.contract", "native_form_projection", "native_surface_projection",
    } else payload
    if runtime_source_digest is not None:
        # The caller delivers only after applying runtime facts. Preserve the
        # assembly source identity without hashing a contract that will change.
        runtime_source_digest["sourceSha256"] = payload_sha256(strip_request_transport_identity(seal_source))
    else:
        projected_contract = seal_unified_page_contract(
            projected_contract,
            source_payload=seal_source,
            source_type=resolved,
            request_id=request_id,
            trace_id=trace_id,
            client_type=client_type,
            stage="assembly",
            generator=SOURCE_KIND,
            generator_version=CONTRACT_VERSION,
            source_authority=source_authority_contract(),
        )
    if stage_timings is not None:
        stage_timings.update({
            "v2_source_assembly": int((assembled_at - started_at) * 1000),
            "v2_action_merge": int((actions_merged_at - assembled_at) * 1000),
            "v2_action_binding": int((actions_bound_at - actions_merged_at) * 1000),
            "v2_seal": int((time.monotonic() - actions_bound_at) * 1000),
        })
    return projected_contract


def _evaluate_native_view_widget_payloads(
    contract: dict[str, Any],
    env: Any,
) -> dict[str, Any]:
    """Evaluate declared embedded-widget payloads without mutating the Contract.

    The kernel owns only transport and validation. A product extension returns
    data keyed by the already-stable occurrence identity; it never supplies a
    field read set, ACL decision or component key.
    """
    nodes: list[dict[str, Any]] = []

    def visit(rows: Any) -> None:
        for row in _list(rows):
            if not isinstance(row, dict):
                continue
            config = _dict(row.get("componentConfig"))
            widget_name = _text(
                config.get("nativeWidget") or row.get("widget") or row.get("name")
            )
            resolution = _project_native_embedded_widget_contract(widget_name)
            if (
                row.get("type") == "widget"
                and resolution.get("payloadRequired") is True
                and row.get("semanticType") == resolution.get("semanticType")
            ):
                nodes.append(row)
            visit(row.get("children"))

    visit(_dict(contract.get("layoutContract")).get("containerTree"))
    if not nodes:
        return {"outcomes": []}
    main_data = _dict(_dict(contract.get("dataContract")).get("mainData"))
    occurrences: list[dict[str, Any]] = []
    seen_occurrences: set[str] = set()
    for node in nodes:
        occurrence_key = _text(
            _dict(node.get("nativeIdentity")).get("occurrenceKey")
        )
        if occurrence_key and occurrence_key in seen_occurrences:
            raise ValueError(
                f"NATIVE_VIEW_WIDGET_OCCURRENCE_DUPLICATED:{occurrence_key}"
            )
        if occurrence_key:
            seen_occurrences.add(occurrence_key)
        native_widget = _text(node.get("widget") or node.get("name"))
        resolution = _project_native_embedded_widget_contract(native_widget)
        occurrences.append({
            "containerId": _text(node.get("containerId")),
            "occurrenceKey": occurrence_key,
            "nativeWidget": native_widget,
            "semanticType": _text(node.get("semanticType")),
            "title": _text(node.get("title") or node.get("label")),
            "options": deepcopy(
                _dict(node.get("componentConfig")).get("options")
            ),
            "payloadSchema": _text(resolution.get("payloadSchema")),
        })
    request = {
        "model": _text(_dict(contract.get("pageInfo")).get("model")),
        "recordId": _positive_int(main_data.get("id"), 0),
        "viewType": _text(_dict(contract.get("pageInfo")).get("viewType")),
        "widgets": [
            {
                "occurrenceKey": occurrence["occurrenceKey"],
                "nativeWidget": occurrence["nativeWidget"],
                "semanticType": occurrence["semanticType"],
                "title": occurrence["title"],
                "options": deepcopy(occurrence["options"]),
                "payloadSchema": occurrence["payloadSchema"],
            }
            for occurrence in occurrences
        ],
    }
    payload: Any = {}
    if env is not None:
        try:
            from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
            payload = call_extension_hook_first(
                env,
                "smart_core_native_view_widget_payload",
                env,
                deepcopy(request),
            )
        except Exception as error:
            _logger.warning("[native_view_widget_payload] provider failed: %s", error)
            payload = {}
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("NATIVE_VIEW_WIDGET_PAYLOAD_RESPONSE_INVALID")
    response = payload.get("widgets", {})
    if not isinstance(response, dict):
        raise ValueError("NATIVE_VIEW_WIDGET_PAYLOAD_WIDGETS_INVALID")
    known_occurrences = {
        occurrence["occurrenceKey"]
        for occurrence in occurrences
        if occurrence["occurrenceKey"]
    }
    unknown_occurrences = sorted(set(response) - known_occurrences)
    if unknown_occurrences:
        raise ValueError(
            "NATIVE_VIEW_WIDGET_OCCURRENCE_UNKNOWN:"
            + ",".join(str(item) for item in unknown_occurrences)
        )
    outcomes: list[dict[str, Any]] = []
    for occurrence in occurrences:
        occurrence_key = occurrence["occurrenceKey"]
        response_row = response.get(occurrence_key) if occurrence_key else None
        if response_row is None:
            outcomes.append({
                "containerId": occurrence["containerId"],
                "valid": False,
            })
            continue
        if not isinstance(response_row, dict):
            raise ValueError(
                f"NATIVE_VIEW_WIDGET_PAYLOAD_ENTRY_INVALID:{occurrence_key}"
            )
        if (
            _text(response_row.get("payloadSchema"))
            != occurrence["payloadSchema"]
        ):
            raise ValueError(
                f"NATIVE_VIEW_WIDGET_PAYLOAD_SCHEMA_MISMATCH:{occurrence_key}"
            )
        if not isinstance(response_row.get("payload"), dict):
            raise ValueError(
                f"NATIVE_VIEW_WIDGET_PAYLOAD_DATA_INVALID:{occurrence_key}"
            )
        authority = response_row.get("sourceAuthority")
        if not (
            isinstance(authority, dict)
            and _text(authority.get("kind"))
            and _text(authority.get("module"))
            and isinstance(authority.get("projectionOnly"), bool)
            and isinstance(authority.get("noBusinessFactAuthority"), bool)
        ):
            raise ValueError(
                f"NATIVE_VIEW_WIDGET_PAYLOAD_AUTHORITY_INVALID:{occurrence_key}"
            )
        outcomes.append({
            "containerId": occurrence["containerId"],
            "valid": True,
            "payloadSchema": occurrence["payloadSchema"],
            "payload": deepcopy(response_row["payload"]),
            "sourceAuthority": deepcopy(authority),
        })
    return {"outcomes": outcomes}


def _produce_native_widget_payload_layout(
    layout_snapshot: dict[str, Any],
    evaluation: dict[str, Any],
) -> SectionProducerResult:
    layout = deepcopy(_dict(layout_snapshot))
    outcomes = {
        _text(outcome.get("containerId")): outcome
        for outcome in _list(evaluation.get("outcomes"))
        if isinstance(outcome, dict) and _text(outcome.get("containerId"))
    }

    def visit(rows: Any) -> None:
        for row in _list(rows):
            if not isinstance(row, dict):
                continue
            outcome = outcomes.get(_text(row.get("containerId")))
            if outcome is not None:
                config = _dict(row.get("componentConfig"))
                if outcome.get("valid") is True:
                    config.update({
                        "payloadSchema": outcome["payloadSchema"],
                        "payload": deepcopy(outcome["payload"]),
                        "payloadSourceAuthority": deepcopy(
                            outcome["sourceAuthority"]
                        ),
                    })
                else:
                    unsupported = _project_native_embedded_widget_contract("")
                    row["semanticType"] = unsupported["semanticType"]
                    config.update({
                        "widgetStatus": "unsupported",
                        "reasonCode": "NATIVE_VIEW_WIDGET_PAYLOAD_UNAVAILABLE",
                    })
                    for key in (
                        "payloadSchema",
                        "payload",
                        "payloadSourceAuthority",
                    ):
                        config.pop(key, None)
                row["componentConfig"] = config
            visit(row.get("children"))

    visit(layout.get("containerTree"))
    return {
        "owner": "C1",
        "paths": ("layoutContract/containerTree/widgets",),
        "patches": (
            {"layoutContract": layout}
            if outcomes
            else {}
        ),
    }


def _produce_native_widget_payload_status(
    status_snapshot: dict[str, Any],
    evaluation: dict[str, Any],
) -> SectionProducerResult:
    status = deepcopy(_dict(status_snapshot))
    outcomes = {
        _text(outcome.get("containerId")): outcome
        for outcome in _list(evaluation.get("outcomes"))
        if isinstance(outcome, dict) and _text(outcome.get("containerId"))
    }
    for row in _list(status.get("containerStatus")):
        if not isinstance(row, dict):
            continue
        outcome = outcomes.get(_text(row.get("containerId")))
        if outcome is None:
            continue
        if outcome.get("valid") is True:
            row["disabled"] = False
            row.pop("reasonCode", None)
        else:
            row["disabled"] = True
            row["reasonCode"] = "NATIVE_VIEW_WIDGET_PAYLOAD_UNAVAILABLE"
    return {
        "owner": "R1",
        "paths": ("statusContract/containerStatus",),
        "patches": (
            {"statusContract": status}
            if outcomes
            else {}
        ),
    }


def _apply_native_widget_payload_layout(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("layoutContract")
    if not patch:
        return
    layout_contract = _dict(contract.get("layoutContract"))
    contract["layoutContract"] = _sync_contract_value(
        layout_contract,
        patch,
    )


def _apply_native_widget_payload_status(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("statusContract")
    if not patch:
        return
    status_contract = _dict(contract.get("statusContract"))
    contract["statusContract"] = _sync_contract_value(
        status_contract,
        patch,
    )


def _project_native_view_widget_payloads(contract: dict[str, Any], env: Any) -> None:
    """Validate one extension response, then apply its C1 and R1 projections."""
    evaluation = _evaluate_native_view_widget_payloads(contract, env)
    layout_result = _produce_native_widget_payload_layout(
        _dict(contract.get("layoutContract")),
        evaluation,
    )
    status_result = _produce_native_widget_payload_status(
        _dict(contract.get("statusContract")),
        evaluation,
    )
    _apply_native_widget_payload_layout(contract, layout_result)
    _apply_native_widget_payload_status(contract, status_result)


def _validate_action_view_scope(
    contract: dict[str, Any],
    *,
    action_bound: bool = True,
) -> None:
    """Keep native action identity on the active page View.

    Form header/stat/layout actions are meaningful only on a Form surface.
    Publishing them in a Kanban/List contract creates a self-contradictory
    payload and forces the strict client decoder to reject the whole page.
    """
    if not action_bound:
        # Model-only pages have no Action View Set whose ownership can be
        # reconciled; their existing action projection remains unchanged.
        return
    page = _dict(contract.get("pageInfo"))
    active_view_type = _text(page.get("viewType")).lower()
    active_view_type = "tree" if active_view_type in {"list", "tree"} else active_view_type
    for rule in _list(_dict(contract.get("actionContract")).get("actionRuleList")):
        if not isinstance(rule, dict):
            continue
        source_channel = _text(rule.get("sourceChannel"))
        source_view_type = _ACTION_SOURCE_VIEW_TYPES.get(source_channel)
        if not source_view_type:
            matched = re.match(r"^native_(form|tree|list|kanban)_", source_channel)
            if matched:
                source_view_type = matched.group(1)
                source_view_type = "tree" if source_view_type == "list" else source_view_type
        if source_view_type and active_view_type != source_view_type:
            raise ValueError(
                "ACTION_VIEW_SCOPE_MISMATCH:"
                f"active={active_view_type}:source={source_view_type}:"
                f"channel={source_channel}"
            )
        identity = _dict(rule.get("nativeIdentity") or rule.get("native_identity"))
        identity_view_type = _text(
            identity.get("viewType") or identity.get("view_type")
        ).lower()
        identity_view_type = (
            "tree" if identity_view_type in {"list", "tree"} else identity_view_type
        )
        if identity_view_type and identity_view_type != active_view_type:
            raise ValueError(
                "ACTION_VIEW_SCOPE_MISMATCH:"
                f"active={active_view_type}:identity={identity_view_type}:"
                f"channel={source_channel}"
            )
        identity_model = _text(identity.get("model"))
        active_model = _text(page.get("model"))
        if identity_model and identity_model != active_model:
            raise ValueError(
                "ACTION_VIEW_SCOPE_MISMATCH:"
                f"active_model={active_model}:identity_model={identity_model}:"
                f"channel={source_channel}"
            )


def requested_view_type_matches(contract: dict[str, Any], requested_view_type: str) -> bool:
    """Whether the delivered contract is the View the client requested."""
    if not _dict(contract.get("nativeActionContract")):
        # Legacy/model-only contracts do not negotiate an Action View Set.
        return True
    requested = _text(requested_view_type).split(",")[0].strip().lower()
    if not requested:
        return True
    requested = "tree" if requested in {"tree", "list"} else requested
    delivered = _text(_dict(contract.get("pageInfo")).get("viewType")).lower()
    delivered = "tree" if delivered in {"tree", "list"} else delivered
    return requested == delivered


def requested_view_renderer_supported(contract: dict[str, Any]) -> bool:
    """Whether the active native Action View is renderable by the client."""
    native_action = _dict(contract.get("nativeActionContract"))
    if not native_action:
        return True
    view_set = _dict(native_action.get("viewSet"))
    active = _text(view_set.get("activeViewType")).lower()
    active = "tree" if active in {"tree", "list"} else active
    row = next(
        (
            item for item in _list(view_set.get("orderedViews"))
            if isinstance(item, dict)
            and _text(item.get("viewType")).lower() == active
        ),
        None,
    )
    return not row or _text(row.get("rendererStatus")).lower() != "unsupported"


def assemble_unified_page_patch_v2(
    onchange_payload: dict[str, Any],
    *,
    action_id: str = "api.onchange.patch",
    request_id: str = "request.upc.v2.patch",
) -> dict[str, Any]:
    source = _dict(onchange_payload)
    data_patch = {}
    if _dict(source.get("patch")):
        data_patch["mainData"] = deepcopy(source.get("patch"))
    status_patch = {"widgetStatus": []}
    authorized_rows = _dict(source.get("authorized_widget_status"))
    all_modifiers = _dict(source.get("modifiers_patch"))
    for field_name, modifiers in all_modifiers.items():
        if field_name in authorized_rows:
            continue
        row = {"widgetId": f"field.{_stable_id(field_name, 'field')}"}
        if isinstance(modifiers, dict):
            if "readonly" in modifiers:
                row["readonly"] = bool(modifiers.get("readonly"))
            if "required" in modifiers:
                row["required"] = bool(modifiers.get("required"))
            if "invisible" in modifiers:
                row["visible"] = not bool(modifiers.get("invisible"))
        status_patch["widgetStatus"].append(row)
    for field_name, rows in authorized_rows.items():
        modifiers = _dict(all_modifiers.get(field_name))
        for row in deepcopy(_list(rows)):
            if modifiers.get("readonly") is True:
                row["readonly"] = True
                if row["auth"] != "none":
                    row["auth"] = "read"
            if modifiers.get("invisible") is True:
                row.update(visible=False, auth="none")
            if modifiers.get("required") is True:
                row["required"] = True
            status_patch["widgetStatus"].append(row)
    line_patches = _list(source.get("line_patches"))
    if line_patches:
        data_patch["relationRows"] = {"line_patches": deepcopy(line_patches)}
    fp = _fingerprint(source)
    patch = {
        "updateType": "partial",
        "layoutPatch": {},
        "statusPatch": status_patch,
        "dataPatch": data_patch,
        "runtimePatch": {},
        "meta": {
            "contractVersion": PATCH_VERSION,
            "etag": f"upc-v2-patch-{fp}",
            "snapshotId": f"snapshot.upc.v2.patch.{fp}",
            "traceId": f"trace.upc.v2.patch.{fp}",
            "requestId": _stable_id(request_id, f"request.upc.v2.patch.{fp}"),
            "actionId": _stable_id(action_id, "api.onchange.patch"),
            "sourceType": "api.onchange",
        },
    }
    _assert_no_frontend_implementation_identity(patch)
    return patch


def _extract_source_payload(source: dict[str, Any], source_type: str) -> dict[str, Any]:
    if source_type == "scene_contract":
        return _dict(source.get("scene_contract")) or source
    if source_type == "page_orchestration":
        return _dict(source.get("page_orchestration")) or source
    return source


def _assemble_scene_contract(source: dict[str, Any], *, client_type: str, request_id: str) -> dict[str, Any]:
    identity = _dict(source.get("identity"))
    page = _dict(source.get("page"))
    state = _dict(source.get("state"))
    actions = _dict(source.get("actions"))
    page_id = _stable_id(identity.get("scene_key"), "scene.page")
    contract = _base_contract(
        page_id=page_id,
        scene_key=identity.get("scene_key") or page_id,
        page_name=_text(identity.get("title"), page_id),
        model="",
        view_type="combine",
        layout_type="combine",
        client_type=client_type,
        source_type="scene_contract",
        source_payload=source,
        request_id=request_id,
    )
    blocks = [item for item in _list(page.get("blocks")) if isinstance(item, dict)]
    widgets = []
    for block in blocks:
        widget = _block_widget(block)
        widgets.append(widget)
        contract["statusContract"]["widgetStatus"].append(
            {
                "widgetId": widget["widgetId"],
                "visible": True,
                "readonly": True,
                "required": False,
                "disabled": False,
                "auth": "read",
            }
        )
    container_id = f"container.{page_id}.primary"
    contract["layoutContract"]["containerTree"] = [
        {
            "containerId": container_id,
            "containerType": "section",
            "title": _text(identity.get("title"), page_id),
            "span": 12,
            "styleToken": "sceneSection",
            "children": [],
            "widgetList": widgets,
        }
    ]
    contract["statusContract"]["containerStatus"].append({"containerId": container_id, "visible": True, "disabled": False})
    contract["statusContract"]["globalStatus"]["reasonCode"] = _text(state.get("reason_code"), "SCENE_READY")
    _append_actions(contract, actions.get("primary_actions"), source_widget_id=widgets[0]["widgetId"] if widgets else "page.root")
    _append_actions(contract, actions.get("secondary_actions"), source_widget_id=widgets[0]["widgetId"] if widgets else "page.root")
    return contract


def _block_widget(block: dict[str, Any]) -> dict[str, Any]:
    block_key = _stable_id(block.get("key"), "block")
    return {
        "widgetId": f"block.{block_key}",
        "widgetType": "display",
        "fieldCode": block_key,
        "label": _text(block.get("title"), block_key),
        "span": 12,
        "semanticType": _DISPLAY_SEMANTIC,
        "capabilities": [],
        "componentConfig": {
            "blockType": _text(block.get("block_type"), "runtime_block"),
            "dataSource": _text(block.get("data_source")),
        },
    }


def _assemble_page_orchestration(source: dict[str, Any], *, client_type: str, request_id: str) -> dict[str, Any]:
    page = _dict(source.get("page"))
    page_id = _stable_id(page.get("scene_key") or page.get("key"), "page.orchestration")
    contract = _base_contract(
        page_id=page_id,
        scene_key=page.get("scene_key") or page_id,
        page_name=_text(page.get("title"), page_id),
        model="",
        view_type="combine",
        layout_type="combine",
        client_type=client_type,
        source_type="page_orchestration",
        source_payload=source,
        request_id=request_id,
    )
    containers = []
    for zone in _list(source.get("zones")):
        if not isinstance(zone, dict):
            continue
        container_id = f"zone.{_stable_id(zone.get('key'), 'zone')}"
        widgets = []
        for block in _list(zone.get("blocks")):
            if not isinstance(block, dict):
                continue
            widget = _block_widget(block)
            widgets.append(widget)
            contract["statusContract"]["widgetStatus"].append(
                {
                    "widgetId": widget["widgetId"],
                    "visible": True,
                    "readonly": True,
                    "required": False,
                    "disabled": False,
                    "auth": "read",
                }
            )
        containers.append(
            {
                "containerId": container_id,
                "containerType": "section",
                "title": _text(zone.get("title"), container_id),
                "span": 12,
                "styleToken": _text(zone.get("display_mode"), "zone"),
                "children": [],
                "widgetList": widgets,
            }
        )
        contract["statusContract"]["containerStatus"].append({"containerId": container_id, "visible": True, "disabled": False})
    contract["layoutContract"]["containerTree"] = containers
    contract["dataContract"]["dataSource"] = deepcopy(_dict(source.get("data_sources")))
    action_schema = _dict(source.get("action_schema")).get("actions")
    _append_action_schema(contract, _dict(action_schema), source_widget_id="page.root")
    return contract


def _assemble_ui_contract(
    source: dict[str, Any],
    *,
    client_type: str,
    request_id: str,
    source_type: str = "ui.contract",
    fact_env=None,
) -> dict[str, Any]:
    ui = _dict(source)
    head = _dict(source.get("head") or ui.get("head"))
    model = _text(source.get("model") or ui.get("model") or head.get("model"))
    # `head.view_type` carries the requested view list ("tree,form") because a
    # model holds several views, and `pageInfo` is an enumerated single page.
    # Resolve the active view first so the joined string never reaches the
    # closed enums; `list` normalizes to `tree` as in the native toolbar resolver.
    raw_view_type = _text(
        source.get("view_type")
        or ui.get("view_type")
        or _dict(source.get("head") or ui.get("head")).get("view_type"),
        "form",
    ).split(",")[0].strip()
    view_type = "tree" if raw_view_type == "list" else (raw_view_type or "form")
    record_id = _positive_int(source.get("record_id") or source.get("recordId") or ui.get("record_id") or ui.get("recordId"), 0)
    collection_layout_types = {
        "form", "kanban", "pivot", "graph", "calendar", "gantt", "hierarchy",
        "activity", "dashboard",
    }
    layout_type = "table" if view_type in {"tree", "list"} else view_type if view_type in collection_layout_types else "form"
    page_id = _stable_id(f"{model}.{view_type}" if model else f"ui.{view_type}", "ui.contract")
    contract = _base_contract(
        page_id=page_id,
        scene_key=page_id,
        page_name=_text(ui.get("title") or source.get("title") or head.get("title") or source.get("case"), page_id),
        model=model,
        view_type="list" if view_type == "tree" else view_type,
        layout_type=layout_type,
        client_type=client_type,
        source_type=source_type,
        source_payload=source,
        request_id=request_id,
    )
    native_action_result = _produce_native_action_contract_core(
        _dict(source),
        model=model,
        view_type=view_type,
    )
    _apply_native_action_contract_core(contract, native_action_result)
    native_action_contract = _dict(contract.get("nativeActionContract"))
    fields = _field_rows(source, ui, view_type=view_type)
    # The entity's declared field semantics (contracts/domain/*.yaml, projected
    # into the addon carrier) become a descriptor-level declaration here.  This
    # is the runtime end of "declare a semantic, get a component" -- the field
    # facts only have to agree with the declaration, not restate it.
    _annotate_projected_semantics(model, fields)
    source_context = _ui_source_context(_dict(source), _dict(ui))
    render_profile = _text(source_context.get("renderProfile")).lower()
    source_context_context = _dict(source_context.get("context"))
    form_modifier_record = {
        **source_context_context,
        **deepcopy(_dict(source.get("record"))),
    }
    raw_field_map = _dict(ui.get("fields") or source.get("fields"))
    fields_by_name: dict[str, dict[str, Any]] = {}
    for key, value in raw_field_map.items():
        if not isinstance(value, dict):
            continue
        name = _text(key or value.get("name"))
        if not name:
            continue
        fields_by_name[name] = deepcopy(value)
        fields_by_name[name].setdefault("name", name)
    for row in fields:
        if not isinstance(row, dict):
            continue
        name = _text(row.get("name"))
        if not name:
            continue
        fields_by_name[name] = {
            **fields_by_name.get(name, {}),
            **deepcopy(row),
        }
        fields_by_name[name].setdefault("name", name)
    _annotate_projected_semantics(model, list(fields_by_name.values()))
    widgets = []
    form_layout = _dict(_dict(ui.get("views")).get("form"))
    intake_result = _produce_form_intake_runtime(
        form_layout,
        render_profile=render_profile,
    )
    _apply_runtime_contract_metadata(contract, intake_result)
    carried_evaluation = _evaluate_ui_carried_core(
        form_layout,
        _dict(source),
        fields,
        fields_by_name,
        _list(
            _dict(contract.get("statusContract")).get("containerStatus")
        ),
        _list(
            _dict(contract.get("statusContract")).get("widgetStatus")
        ),
        layout_type=layout_type,
        model=model,
        view_type=view_type,
        page_name=_text(
            _dict(contract.get("pageInfo")).get("pageName")
        ),
        form_modifier_record=form_modifier_record,
    )
    fields_by_name = carried_evaluation["fieldsByName"]
    form_structure_contract = carried_evaluation["formStructureContract"]
    form_structure_applied = carried_evaluation["formStructureApplied"]
    _apply_collection_visual_profiles(
        contract,
        carried_evaluation["layoutResult"],
    )
    _apply_ui_carried_core_status(
        contract,
        carried_evaluation["statusResult"],
    )
    collection_view_key = "tree" if view_type in {"tree", "list"} else view_type
    collection_view = _dict(_dict(ui.get("views")).get(collection_view_key))
    visual_profile_result = _produce_collection_visual_profiles(
        _dict(contract.get("layoutContract")),
        view_type,
        collection_view,
    )
    _apply_collection_visual_profiles(contract, visual_profile_result)
    search_result = _produce_search_contract(_dict(source), _dict(ui))
    search_contract = search_result["patches"].get("searchContract", {})
    analysis_profile_result = _produce_analysis_hierarchy_profiles(
        _dict(contract.get("layoutContract")),
        view_type,
        collection_view,
        _dict(native_action_contract),
        search_contract,
        model=model,
        page_name=_text(_dict(contract.get("pageInfo")).get("pageName")),
        source_snapshot=_dict(source),
    )
    _apply_collection_visual_profiles(contract, analysis_profile_result)
    runtime_metadata_result = _produce_runtime_contract_metadata(
        _dict(ui),
        _dict(source),
        _dict(form_structure_contract),
        form_structure_applied=form_structure_applied,
    )
    _apply_runtime_contract_metadata(contract, runtime_metadata_result)
    data_meta_result = _produce_data_meta_source_projection(
        _dict(source),
        field_count=len(fields),
    )
    _apply_data_meta_source_projection(contract, data_meta_result)
    form_capabilities = _dict(form_layout.get("capabilities"))
    global_status_result = _produce_global_status_projection(
        form_capabilities,
        _dict(source),
        _dict(ui),
        render_profile=render_profile,
        source_context=source_context_context,
    )
    _apply_global_status_projection(contract, global_status_result)
    global_status = _dict(
        _dict(contract.get("statusContract")).get("globalStatus")
    )
    effective_record_capabilities = _dict(
        global_status.get("effectiveRecordCapabilities")
    )
    if effective_record_capabilities:
        collection_alignment = _produce_collection_import_alignment(
            _dict(contract.get("actionContract")),
            effective_record_capabilities,
        )
        _apply_collection_import_alignment(
            contract,
            collection_alignment,
        )
    effective_render_profile = (
        _text(global_status.get("effectiveRenderProfile"))
        or render_profile
    )
    page_auth_result = _produce_page_auth_projection(
        _dict(source_context),
        _dict(source),
        _dict(ui),
        effective_render_profile=effective_render_profile,
        view_type=view_type,
    )
    data_runtime_result = _produce_data_runtime_projection(
        _dict(source_context),
        _dict(source),
        _dict(_dict(contract.get("dataContract")).get("mainData")),
        fields_by_name=fields_by_name,
        model=model,
        fact_env=fact_env,
    )
    _apply_global_status_projection(contract, page_auth_result)
    _apply_data_runtime_projection(contract, data_runtime_result)
    collaboration_result = _produce_collaboration_runtime_contract(
        _dict(contract.get("runtimeContract")),
        _dict(source.get("collaboration")),
    )
    _apply_collaboration_runtime_contract(contract, collaboration_result)
    main_data = _dict(_dict(contract.get("dataContract")).get("mainData"))
    decoration_result = _produce_button_display_labels(
        _dict(contract.get("layoutContract")),
        main_data,
        fields_by_name,
    )
    _apply_collection_visual_profiles(contract, decoration_result)
    data_search_result = _produce_data_search_contract(
        model=model,
        view_type=view_type,
        fields=fields,
        record_id=record_id,
        source_snapshot=_dict(source),
        ui_snapshot=_dict(ui),
        search_snapshot=search_contract,
    )
    _apply_data_search_contract(contract, data_search_result)
    standard_save_result = _produce_standard_form_save_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        source,
        ui,
        render_profile=render_profile,
        layout_type=layout_type,
    )
    _apply_standard_form_save_action(contract, standard_save_result)
    if view_type == "form":
        onchange_result = _produce_onchange_action_rules(
            _dict(contract.get("actionContract")),
            source,
        )
        _apply_onchange_action_rules(contract, onchange_result)
    collection_create_result = _produce_collection_create_entry_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        source,
        model=model,
        view_type=view_type,
    )
    _apply_collection_create_entry_action(
        contract,
        collection_create_result,
    )
    page_action_result = _produce_ui_contract_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("layoutContract")),
        ui,
        source_widget_id="page.root",
        main_data=contract["dataContract"]["mainData"],
    )
    _apply_appended_actions(contract, page_action_result)
    tree_header_result = _produce_ui_contract_tree_header_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        ui,
    )
    _apply_appended_actions(contract, tree_header_result)
    row_action_result = _produce_ui_contract_row_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        _dict(contract.get("nativeActionContract")),
        ui,
        source=source,
    )
    _apply_appended_actions(contract, row_action_result)
    kanban_row_result = _produce_registered_kanban_row_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        _dict(contract.get("nativeActionContract")),
        model=model,
        view_type=view_type,
        ui=ui,
        source=source,
    )
    _apply_appended_actions(contract, kanban_row_result)
    page_info = _dict(contract.get("pageInfo"))
    layout_contract = _dict(contract.get("layoutContract"))
    primary_surface_result = _complete_native_list_primary_field(
        page_info,
        layout_contract,
        source,
    )
    primary_surface_patch = primary_surface_result["patches"].get("layoutContract")
    projected_layout = dict(layout_contract)
    if primary_surface_patch:
        projected_layout["listProfile"] = primary_surface_patch["listProfile"]
    layout_surface_result = _produce_collection_layout_policy(
        page_info,
        projected_layout,
        source,
    )
    action_surface_result = _produce_collection_action_policy(
        _dict(contract.get("actionContract")),
        page_info,
        _dict(contract.get("statusContract")),
        source,
    )
    _apply_collection_layout_policy(contract, primary_surface_result)
    _apply_collection_layout_policy(contract, layout_surface_result)
    _apply_collection_action_policy(contract, action_surface_result)
    surface_policies = contract["actionContract"].get("surfacePolicies", {})
    surface_policies.pop("collection_field_actions", None)
    if view_type == "tree":
        from .collection_field_action import collection_field_actions

        column_names = [
            name for row in _list(collection_view.get("columns"))
            if (name := _text(row.get("name") if isinstance(row, dict) else row)) in fields_by_name
        ]
        field_actions = collection_field_actions(fact_env, model, column_names)
        if field_actions:
            surface_policies["collection_field_actions"] = field_actions
    persistence_result = _produce_form_persistence_reconciliation(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("runtimeContract")),
    )
    _apply_form_persistence_reconciliation(contract, persistence_result)
    return contract


def _assemble_native_form_projection(
    source: dict[str, Any],
    *,
    client_type: str,
    request_id: str,
    fact_env=None,
) -> dict[str, Any]:
    marker = _dict(source.get("nativeFormProjection"))
    authority = _dict(marker.get("sourceAuthority"))
    model = _text(source.get("model"))
    if marker.get("schemaVersion") != "2.0":
        raise ValueError("native form projection schemaVersion must be 2.0")
    if _text(marker.get("model")) != model or _text(marker.get("viewType")) != "form":
        raise ValueError("native form projection identity mismatch")
    if _text(source.get("view_type")) != "form":
        raise ValueError("native form projection source view_type must be form")
    if authority.get("kind") != "native_form_projection":
        raise ValueError("native form projection authority kind mismatch")
    if authority.get("projectionOnly") is not True or authority.get("noBusinessFactAuthority") is not True:
        raise ValueError("native form projection authority boundary is incomplete")
    field_descriptors = marker.get("fieldDescriptors")
    layout = marker.get("layout")
    capabilities = marker.get("capabilities")
    subviews = marker.get("subviews")
    header_buttons = marker.get("headerButtons")
    if not isinstance(field_descriptors, dict):
        raise ValueError("native form projection fieldDescriptors must be an object")
    if not isinstance(layout, list) or not layout:
        raise ValueError("native form projection resolved layout is missing")
    if not isinstance(capabilities, dict) or not isinstance(subviews, dict):
        raise ValueError("native form projection capabilities and subviews must be objects")
    if not isinstance(header_buttons, list):
        raise ValueError("native form projection headerButtons must be an array")
    field_names = set(field_descriptors)

    def validate_occurrences(nodes: list[Any], *, parent_path: str = "layout") -> None:
        for node_index, raw in enumerate(nodes):
            node_path = f"{parent_path}[{node_index}]"
            if not isinstance(raw, dict):
                raise ValueError(f"native form projection {node_path} must be an object")
            node_type = _text(raw.get("type") or raw.get("kind")).lower()
            if node_type == "field":
                field_name = _text(raw.get("name") or raw.get("field"))
                native_locator = _text(raw.get("native_locator") or raw.get("nativeLocator"))
                occurrence_index = _positive_int(
                    raw.get("occurrence_index") or raw.get("occurrenceIndex"),
                    0,
                )
                source_position = (
                    raw.get("source_position")
                    if "source_position" in raw
                    else raw.get("sourcePosition")
                )
                if not field_name or field_name not in field_names:
                    raise ValueError(
                        f"native form projection {node_path} field descriptor identity mismatch: "
                        f"field={field_name!r}"
                    )
                if not native_locator or occurrence_index <= 0:
                    raise ValueError(
                        f"native form projection {node_path} field occurrence identity is incomplete: "
                        f"field={field_name!r} locator={native_locator!r} "
                        f"occurrence_index={occurrence_index!r} source_position={source_position!r}"
                    )
                if not isinstance(source_position, int) or isinstance(source_position, bool) or source_position < 0:
                    raise ValueError(
                        f"native form projection {node_path} field source_position is invalid: "
                        f"field={field_name!r} source_position={source_position!r}"
                    )
            children = raw.get("children")
            if isinstance(children, list):
                validate_occurrences(children, parent_path=f"{node_path}.children")

    validate_occurrences(layout)
    # The marker is the single source definition for this assembly. Own one
    # isolated graph and let the canonical input aliases read from it; the V2
    # builders copy the nodes they mutate. Copying the same layout, descriptors,
    # subviews and actions alongside the marker produced several full copies of
    # the same form before assembly even started.
    owned_marker = deepcopy(marker)
    page = _dict(owned_marker.get("page"))
    actions = _dict(owned_marker.get("actions"))
    runtime = _dict(owned_marker.get("runtime"))
    canonical_source = {
        "nativeFormProjection": owned_marker,
        "model": model,
        "view_type": "form",
        "action_identity": deepcopy(_dict(page.get("actionIdentity"))),
        "action_view_set": deepcopy(_dict(page.get("actionViewSet"))),
        "action_entry_refs": deepcopy(_list(page.get("actionEntryRefs"))),
        "title": page.get("title"),
        "head": _dict(page.get("head")),
        "view_ids_by_type": {"form": page.get("formViewId")},
        "record_id": page.get("recordId"),
        "render_profile": page.get("renderProfile"),
        "domain": _list(page.get("domain")),
        "domain_raw": page.get("domainRaw"),
        "context": _dict(page.get("context")),
        "context_raw": page.get("contextRaw"),
        "order": page.get("order"),
        "limit": page.get("limit"),
        "record": _dict(owned_marker.get("record")),
        "search": _dict(owned_marker.get("search")),
        "permissions": _dict(owned_marker.get("permissions")),
        "fields": _dict(owned_marker.get("fieldDescriptors")),
        "onchange_fields": _list(actions.get("onchangeFields")),
        "buttons": _list(actions.get("buttons")),
        "business_actions": _list(actions.get("businessActions")),
        "toolbar": _dict(actions.get("toolbar")),
        "action_groups": _list(actions.get("actionGroups")),
        "action_policies": _dict(actions.get("actionPolicies")),
        "action_schema": _dict(actions.get("actionSchema")),
        "collaboration": _dict(runtime.get("collaboration")),
        "record_version": _dict(runtime.get("recordVersion")),
        "record_identity": _dict(runtime.get("recordIdentity")),
        "data_sources": _dict(runtime.get("dataSources")),
        "business_operation_profile": _dict(runtime.get("businessOperationProfile")),
        "form_governance": deepcopy(_dict(source.get("form_governance"))),
        "visible_fields": _list(runtime.get("visibleFields")),
        "field_groups": _list(runtime.get("fieldGroups")),
        "formStructureContract": _dict(runtime.get("formStructureContract")),
        "views": {
            "form": {
                "layout": _list(owned_marker.get("layout")),
                "capabilities": _dict(owned_marker.get("capabilities")),
                "subviews": _dict(owned_marker.get("subviews")),
                "header_buttons": _list(owned_marker.get("headerButtons")),
                "stat_buttons": _list(actions.get("statButtons")),
            }
        },
        "header_buttons": _list(owned_marker.get("headerButtons")),
    }
    contract = _assemble_ui_contract(
        canonical_source,
        client_type=client_type,
        request_id=request_id,
        source_type="native_form_projection",
        fact_env=fact_env,
    )
    runtime_extensions = {
        "intakeAutosave": _normalize_intake_autosave_policy(
            runtime.get("intakeAutosave"),
            render_profile=_text(page.get("renderProfile")).lower(),
        ),
        "fieldSemantics": deepcopy(_dict(runtime.get("fieldSemantics"))),
        "validationRules": deepcopy(_list(runtime.get("validationRules"))),
        "governance": deepcopy(_dict(runtime.get("governance"))),
    }
    if any(bool(value) for value in runtime_extensions.values()):
        runtime_contract = _dict(contract.get("runtimeContract"))
        if not runtime_contract:
            runtime_contract = {}
            contract["runtimeContract"] = runtime_contract
        for key, value in runtime_extensions.items():
            if not value:
                continue
            # The projected runtime may carry its own governance (for example
            # view_orchestration). The declared form governance was already
            # written onto runtimeContract.governance by the source assembly, so
            # merge rather than replace; otherwise a projected view would drop
            # the entry's declared create-flow semantics.
            if key == "governance":
                merged = _dict(runtime_contract.get("governance"))
                merged.update(value)
                runtime_contract[key] = merged
                continue
            runtime_contract[key] = value
    return contract


def _ui_search_contract(source: dict[str, Any], ui: dict[str, Any]) -> dict[str, Any]:
    raw = ui.get("search") if isinstance(ui.get("search"), dict) else source.get("search")
    search = _dict(raw)
    if not search:
        return {}
    out: dict[str, Any] = {}
    for key in ("default_sort", "default_order", "mode"):
        value = search.get(key)
        if _text(value):
            out[key] = deepcopy(value)
    for key in ("filters", "saved_filters"):
        value = search.get(key)
        if isinstance(value, list):
            rows = []
            for item in value:
                if not isinstance(item, dict):
                    continue
                row = deepcopy(item)
                if key == "filters" and not _text(row.get("key")) and _text(row.get("name")):
                    row["key"] = _text(row.get("name"))
                rows.append(row)
            if rows:
                out[key] = rows
    raw_groups = search.get("group_by_fields") or search.get("group_by")
    if isinstance(raw_groups, list):
        groups = []
        for item in raw_groups:
            if isinstance(item, dict):
                groups.append(deepcopy(item))
                continue
            field = _text(item)
            if field:
                groups.append({"key": field, "field": field, "label": field})
        if groups:
            out["group_by"] = groups
    raw_fields = search.get("fields") or search.get("search_fields")
    if isinstance(raw_fields, list):
        fields = [deepcopy(item) for item in raw_fields if isinstance(item, dict)]
        if fields:
            out["fields"] = fields
    for key in ("favorites", "custom", "ui_labels", "defaults"):
        value = search.get(key)
        if isinstance(value, dict):
            out[key] = deepcopy(value)
    native_identity = search.get("nativeIdentity") or search.get("native_identity")
    if isinstance(native_identity, dict) and native_identity:
        out["nativeIdentity"] = _canonical_search_native_identity(native_identity)
    search_panel = search.get("search_panel") or search.get("searchpanel")
    if isinstance(search_panel, dict):
        out["search_panel"] = deepcopy(search_panel)
    return out


def _produce_search_contract(
    source_snapshot: dict[str, Any],
    ui_snapshot: dict[str, Any],
) -> SectionProducerResult:
    search_contract = _ui_search_contract(source_snapshot, ui_snapshot)
    return {
        "owner": "R3",
        "paths": ("searchContract",),
        "patches": (
            {"searchContract": search_contract}
            if search_contract
            else {}
        ),
    }


def _produce_runtime_contract_metadata(
    ui_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
    form_structure_snapshot: dict[str, Any],
    *,
    form_structure_applied: bool,
) -> SectionProducerResult:
    ui = _dict(ui_snapshot)
    source = _dict(source_snapshot)
    runtime_patch: dict[str, Any] = {}
    interaction_mode = _text(_dict(ui.get("head")).get("interaction_mode"))
    if interaction_mode:
        runtime_patch["interactionMode"] = interaction_mode
        runtime_patch["actionTarget"] = _text(
            _dict(ui.get("head")).get("action_target"),
            "current",
        )
    record_version_policy = _dict(
        ui.get("record_version")
        or _dict(ui.get("head")).get("record_version")
    )
    if record_version_policy:
        runtime_patch["recordVersionPolicy"] = deepcopy(record_version_policy)
    declared_form_governance = _dict(
        ui.get("form_governance") or source.get("form_governance")
    )
    if declared_form_governance:
        runtime_patch["governance"] = {
            "form_governance": deepcopy(declared_form_governance),
        }
    patches: dict[str, dict[str, Any]] = {}
    if runtime_patch:
        patches["runtimeContract"] = runtime_patch
    if form_structure_snapshot and form_structure_applied:
        patches["formStructureContract"] = deepcopy(
            _dict(form_structure_snapshot)
        )
    return {
        "owner": "C1",
        "paths": (
            "runtimeContract/interactionMode",
            "runtimeContract/actionTarget",
            "runtimeContract/recordVersionPolicy",
            "runtimeContract/governance/form_governance",
            "formStructureContract",
        ),
        "patches": patches,
    }


def _produce_native_action_contract_core(
    source_snapshot: dict[str, Any],
    *,
    model: str,
    view_type: str,
) -> SectionProducerResult:
    source = _dict(source_snapshot)
    native_action_contract = build_native_action_contract(
        model=model,
        active_view_type=view_type,
        action_identity=source.get("action_identity"),
        view_set=source.get("action_view_set"),
        search_identity=_dict(
            _dict(source.get("search")).get("nativeIdentity")
        ),
        domain=source.get("domain"),
        domain_raw=source.get("domain_raw"),
        context=source.get("context"),
        context_raw=source.get("context_raw"),
        access_policy=source.get("access_policy"),
        entry_refs=source.get("action_entry_refs"),
    )
    return {
        "owner": "C1",
        "paths": ("nativeActionContract",),
        "patches": (
            {"nativeActionContract": deepcopy(native_action_contract)}
            if native_action_contract
            else {}
        ),
    }


def _apply_native_action_contract_core(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("nativeActionContract")
    if not patch:
        return
    contract["nativeActionContract"] = _sync_contract_value(
        contract.get("nativeActionContract"),
        patch,
    )


def _produce_form_intake_runtime(
    form_layout_snapshot: dict[str, Any],
    *,
    render_profile: str,
) -> SectionProducerResult:
    policy = _normalize_intake_autosave_policy(
        _dict(form_layout_snapshot).get("autosave"),
        render_profile=render_profile,
    )
    return {
        "owner": "C1",
        "paths": ("runtimeContract/intakeAutosave",),
        "patches": (
            {"runtimeContract": {"intakeAutosave": policy}}
            if policy
            else {}
        ),
    }


def _produce_global_status_projection(
    form_capabilities_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
    ui_snapshot: dict[str, Any],
    *,
    render_profile: str,
    source_context: dict[str, Any],
) -> SectionProducerResult:
    form_capabilities = deepcopy(_dict(form_capabilities_snapshot))
    global_status: dict[str, Any] = {}
    for key in (
        "modelRights",
        "recordRights",
        "viewCapabilities",
        "entryCapabilities",
        "effectiveRecordCapabilities",
    ):
        verdict = _dict(form_capabilities.get(key))
        if verdict:
            global_status[key] = deepcopy(verdict)
    record_denied_reasons = _dict(
        _dict(_dict(_dict(source_snapshot).get("permissions")).get("record")).get(
            "denied_reason"
        )
    )
    if record_denied_reasons:
        global_status["recordDeniedReasons"] = deepcopy(record_denied_reasons)
    effective_record_capabilities = _ui_contract_permission_rights(
        _dict(source_snapshot),
        _dict(ui_snapshot),
    )
    if effective_record_capabilities:
        global_status["effectiveRecordCapabilities"] = deepcopy(
            effective_record_capabilities
        )
    view_capabilities = _dict(form_capabilities.get("viewCapabilities"))
    if "create" not in view_capabilities and "can_create" in form_capabilities:
        view_capabilities["create"] = _modifier_true(
            form_capabilities.get("can_create")
        )
    entry_capabilities = _dict(form_capabilities.get("entryCapabilities"))
    if "create" not in entry_capabilities:
        context = _dict(source_context)
        entry_capabilities["create"] = not (
            ("create" in context and not _modifier_true(context.get("create")))
            or _modifier_true(context.get("no_create"))
        )
    effective_render_profile = reconcile_render_profile(
        _text(form_capabilities.get("effectiveRenderProfile") or render_profile),
        effective_record_capabilities,
        view_capabilities=view_capabilities,
        entry_capabilities=entry_capabilities,
    )
    if effective_render_profile in {"create", "edit", "readonly"}:
        global_status["effectiveRenderProfile"] = effective_render_profile
    if (
        effective_render_profile == "create"
        and effective_record_capabilities.get("create") is not True
    ):
        global_status["pageVisible"] = False
        global_status["pageAuth"] = "none"
        global_status["reasonCode"] = "FORM_CREATE_NOT_ALLOWED"
    return {
        "owner": "R1",
        "paths": (
            "statusContract/globalStatus/modelRights",
            "statusContract/globalStatus/recordRights",
            "statusContract/globalStatus/viewCapabilities",
            "statusContract/globalStatus/entryCapabilities",
            "statusContract/globalStatus/effectiveRecordCapabilities",
            "statusContract/globalStatus/recordDeniedReasons",
            "statusContract/globalStatus/effectiveRenderProfile",
            "statusContract/globalStatus/pageVisible",
            "statusContract/globalStatus/pageAuth",
            "statusContract/globalStatus/reasonCode",
        ),
        "patches": (
            {"statusContract": {"globalStatus": global_status}}
            if global_status
            else {}
        ),
    }


def _apply_global_status_projection(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("statusContract")
    if not patch:
        return
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        status_contract = {}
        contract["statusContract"] = status_contract
    global_status = _dict(status_contract.get("globalStatus"))
    for key, value in patch["globalStatus"].items():
        if key in global_status:
            global_status[key] = _sync_contract_value(
                global_status[key],
                value,
            )
        else:
            global_status[key] = value
    status_contract["globalStatus"] = global_status


def _apply_runtime_contract_metadata(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    runtime_patch = result["patches"].get("runtimeContract")
    if runtime_patch:
        runtime_contract = contract.get("runtimeContract")
        if not isinstance(runtime_contract, dict):
            runtime_contract = {}
            contract["runtimeContract"] = runtime_contract
        for key, value in runtime_patch.items():
            if key == "governance":
                governance = _dict(runtime_contract.get("governance"))
                governance.update(deepcopy(value))
                runtime_contract["governance"] = governance
            elif key in runtime_contract:
                runtime_contract[key] = _sync_contract_value(
                    runtime_contract[key],
                    value,
                )
            else:
                runtime_contract[key] = value
    form_structure = result["patches"].get("formStructureContract")
    if form_structure:
        contract["formStructureContract"] = _sync_contract_value(
            contract.get("formStructureContract"),
            form_structure,
        )


def _produce_data_meta_source_projection(
    source_snapshot: dict[str, Any],
    *,
    field_count: int,
) -> SectionProducerResult:
    source = _dict(source_snapshot)
    data_meta: dict[str, Any] = {"fieldCount": field_count}
    record_identity = _dict(source.get("record_identity"))
    if record_identity:
        title_field = _text(record_identity.get("titleField"))
        if record_identity.get("source") != "native_model_rec_name" or not title_field:
            raise ValueError(
                "record identity requires native model field authority"
            )
        data_meta["recordIdentity"] = {
            "source": "native_model_rec_name",
            "titleField": title_field,
        }
    business_operation_profile = _dict(
        source.get("business_operation_profile")
    )
    if business_operation_profile:
        profile_projection = deepcopy(business_operation_profile)
        profile_projection["sourceAuthority"] = (
            _metadata_projection_source_authority(
                runtime_carrier="ui.contract.v2.dataMeta.businessOperationProfile",
                source_key="business_operation_profile",
            )
        )
        data_meta["businessOperationProfile"] = profile_projection
    visible_fields = [
        _text(item)
        for item in _list(source.get("visible_fields"))
        if _text(item)
    ]
    if visible_fields:
        data_meta["visibleFields"] = {
            "fields": visible_fields,
            "sourceAuthority": _metadata_projection_source_authority(
                runtime_carrier="ui.contract.v2.dataMeta.visibleFields",
                source_key="visible_fields",
            ),
        }
    field_groups = [
        deepcopy(item)
        for item in _list(source.get("field_groups"))
        if isinstance(item, dict)
    ]
    if field_groups:
        data_meta["fieldGroups"] = {
            "groups": field_groups,
            "sourceAuthority": _metadata_projection_source_authority(
                runtime_carrier="ui.contract.v2.dataMeta.fieldGroups",
                source_key="field_groups",
            ),
        }
    return {
        "owner": "R3",
        "paths": (
            "dataContract/dataMeta/fieldCount",
            "dataContract/dataMeta/recordIdentity",
            "dataContract/dataMeta/businessOperationProfile",
            "dataContract/dataMeta/visibleFields",
            "dataContract/dataMeta/fieldGroups",
        ),
        "patches": {
            "dataContract": {"dataMeta": data_meta},
        },
    }


def _apply_data_meta_source_projection(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("dataContract")
    if not patch:
        return
    data_contract = contract.get("dataContract")
    if not isinstance(data_contract, dict):
        data_contract = {}
        contract["dataContract"] = data_contract
    data_meta = _dict(data_contract.get("dataMeta"))
    for key, value in patch["dataMeta"].items():
        if key in data_meta:
            data_meta[key] = _sync_contract_value(data_meta[key], value)
        else:
            data_meta[key] = value
    data_contract["dataMeta"] = data_meta


def _produce_page_auth_projection(
    source_context_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
    ui_snapshot: dict[str, Any],
    *,
    effective_render_profile: str,
    view_type: str,
) -> SectionProducerResult:
    patches: dict[str, dict[str, Any]] = {}
    if source_context_snapshot:
        patches = {
            "statusContract": {
                "globalStatus": {
                    "pageAuth": _ui_contract_page_auth(
                        _dict(source_snapshot),
                        _dict(ui_snapshot),
                        effective_render_profile,
                        view_type,
                    ),
                },
            },
        }
    return {
        "owner": "R1",
        "paths": ("statusContract/globalStatus/pageAuth",),
        "patches": patches,
    }


def _produce_data_runtime_projection(
    source_context_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
    main_data_snapshot: dict[str, Any],
    *,
    fields_by_name: dict[str, dict[str, Any]],
    model: str,
    fact_env: Any,
) -> SectionProducerResult:
    source_context = _dict(source_context_snapshot)
    source = _dict(source_snapshot)
    main_data = deepcopy(_dict(main_data_snapshot))
    data_meta: dict[str, Any] = {}
    if source_context:
        data_meta["sourceContext"] = deepcopy(source_context)
        if source_context.get("renderProfile") == "create":
            defaults = _default_values_from_context(
                _dict(source_context.get("context"))
            )
            if defaults:
                defaults = _project_default_relation_values(
                    defaults,
                    fields_by_name=fields_by_name,
                    model=model,
                    fact_env=fact_env,
                )
                main_data.update(defaults)
    source_record = _dict(source.get("record"))
    if source_record:
        main_data.update(deepcopy(source_record))
    projected_main_data = _project_default_relation_values(
        main_data,
        fields_by_name=fields_by_name,
        model=model,
        fact_env=fact_env,
    )
    data_patch: dict[str, Any] = {"mainData": projected_main_data}
    if data_meta:
        data_patch["dataMeta"] = data_meta
    return {
        "owner": "R3",
        "paths": (
            "dataContract/dataMeta/sourceContext",
            "dataContract/mainData",
        ),
        "patches": {
            "dataContract": data_patch,
        },
    }


def _apply_data_runtime_projection(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("dataContract")
    if not patch:
        return
    data_contract = contract.get("dataContract")
    if not isinstance(data_contract, dict):
        data_contract = {}
        contract["dataContract"] = data_contract
    if "dataMeta" in patch:
        data_meta = _dict(data_contract.get("dataMeta"))
        for key, value in patch["dataMeta"].items():
            if key in data_meta:
                data_meta[key] = _sync_contract_value(data_meta[key], value)
            else:
                data_meta[key] = value
        data_contract["dataMeta"] = data_meta
    if "mainData" in patch:
        data_contract["mainData"] = _sync_contract_value(
            data_contract.get("mainData"),
            patch["mainData"],
        )


def _produce_data_search_contract(
    *,
    model: str,
    view_type: str,
    fields: list[Any],
    record_id: int,
    source_snapshot: dict[str, Any],
    ui_snapshot: dict[str, Any],
    search_snapshot: dict[str, Any],
) -> SectionProducerResult:
    data_source = _ui_contract_data_source(
        model=model,
        view_type=view_type,
        fields=fields,
        record_id=record_id,
        source=source_snapshot,
        ui=ui_snapshot,
    )
    patches: dict[str, dict[str, Any]] = {}
    if data_source:
        patches["dataContract"] = {
            "dataSource": {"primary": data_source},
        }
    if search_snapshot:
        alignment = _align_search_contract_order(
            search_snapshot,
            _dict(_dict(data_source).get("params")).get("order"),
        )
        patches["searchContract"] = (
            alignment["patches"].get("searchContract")
            or deepcopy(search_snapshot)
        )
    return {
        "owner": "R3",
        "paths": (
            "dataContract/dataSource/primary",
            "searchContract",
        ),
        "patches": patches,
    }


def _apply_data_search_contract(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    data_patch = result["patches"].get("dataContract")
    if data_patch:
        data_contract = _dict(contract.get("dataContract"))
        data_source = _dict(data_contract.get("dataSource"))
        data_source["primary"] = _sync_contract_value(
            data_source.get("primary"),
            data_patch["dataSource"]["primary"],
        )
        data_contract["dataSource"] = data_source
        contract["dataContract"] = data_contract
    search_patch = result["patches"].get("searchContract")
    if search_patch:
        contract["searchContract"] = _sync_contract_value(
            contract.get("searchContract"),
            search_patch,
        )


def _canonical_search_native_identity(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "model": _text(value.get("model")),
        "actionId": (
            _positive_int(value.get("actionId"), 0)
            or _positive_int(value.get("action_id"), 0)
            or None
        ),
        "viewId": (
            _positive_int(value.get("viewId"), 0)
            or _positive_int(value.get("view_id"), 0)
        ),
        "viewXmlId": _text(value.get("viewXmlId") or value.get("view_xmlid")),
        "authority": _text(value.get("authority")),
        "sourceLocator": _text(value.get("sourceLocator") or value.get("source_locator")),
    }


def _normalize_intake_autosave_policy(value: Any, *, render_profile: str) -> dict[str, Any]:
    """Validate and copy a declared local intake-draft policy."""
    policy = _dict(value)
    if not policy:
        return {}
    required = (
        "schemaVersion",
        "policyVersion",
        "enabled",
        "appliesTo",
        "scope",
        "storage",
        "retention",
        "recovery",
        "identity",
        "fields",
        "coverage",
    )
    missing = [key for key in required if key not in policy]
    if missing:
        raise ValueError("intakeAutosave policy missing %s" % ", ".join(missing))
    if _text(policy.get("schemaVersion")) != "intake_autosave_policy.v1":
        raise ValueError("intakeAutosave policy schemaVersion is unsupported")
    if _positive_int(policy.get("policyVersion"), 0) <= 0:
        raise ValueError("intakeAutosave policyVersion must be positive")
    if not isinstance(policy.get("enabled"), bool):
        raise ValueError("intakeAutosave enabled must be boolean")
    if list(policy.get("appliesTo") or []) != ["create"]:
        raise ValueError("intakeAutosave policy must apply only to create input")
    if not _text(policy.get("scope")):
        raise ValueError("intakeAutosave scope is required")
    storage = _dict(policy.get("storage"))
    if (
        _text(storage.get("kind")) != "browser_local_storage"
        or not _text(storage.get("keyPrefix"))
        or _positive_int(storage.get("payloadVersion"), 0) <= 0
    ):
        raise ValueError("intakeAutosave storage declaration is incomplete")
    retention = _dict(policy.get("retention"))
    if (
        _positive_int(retention.get("seconds"), 0) <= 0
        or _text(retention.get("basis")) != "last_valid_input"
    ):
        raise ValueError("intakeAutosave retention declaration is incomplete")
    recovery = _dict(policy.get("recovery"))
    if (
        _text(recovery.get("strategy")) != "prompt_restore_or_discard"
        or set(recovery.get("actions") or []) != {"restore", "discard"}
    ):
        raise ValueError("intakeAutosave recovery declaration is incomplete")
    identity = _dict(policy.get("identity"))
    required_scopes = identity.get("requiredScopes")
    if not isinstance(required_scopes, list) or not required_scopes:
        raise ValueError("intakeAutosave identity scopes are required")
    fields = policy.get("fields")
    if not isinstance(fields, list):
        raise ValueError("intakeAutosave fields must be an array")
    enabled = policy.get("enabled") is True
    if enabled and render_profile != "create":
        raise ValueError("intakeAutosave cannot enable on a non-create form")
    if enabled and not fields:
        raise ValueError("enabled intakeAutosave requires allowed fields")
    seen_fields = set()
    for row in fields:
        if not isinstance(row, dict):
            raise ValueError("intakeAutosave field row must be an object")
        name = _text(row.get("name"))
        if (
            not name
            or name in seen_fields
            or not _text(row.get("type"))
            or not _text(row.get("inputKind"))
            or row.get("readonly") is not False
            or row.get("allowEmpty") is not True
            or _text(row.get("source")) != "effective_create_form"
            or not isinstance(row.get("constraints"), dict)
        ):
            raise ValueError("intakeAutosave field declaration is incomplete")
        seen_fields.add(name)
    coverage = _dict(policy.get("coverage"))
    if (
        coverage.get("fields") is not True
        or any(coverage.get(key) is not False for key in (
            "attachments",
            "binary",
            "unsavedChildRecords",
            "workflowState",
            "serverDefaults",
        ))
    ):
        raise ValueError("intakeAutosave coverage cannot claim unsupported carriers")
    return deepcopy(policy)


def _collaboration_mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be an object")
    return value


def _collaboration_keys(value: dict[str, Any], allowed: set[str], path: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"{path} contains unknown keys: {unknown}")


def _collaboration_text(
    value: dict[str, Any],
    key: str,
    path: str,
    *,
    required: bool = False,
) -> str:
    if key not in value:
        if required:
            raise ValueError(f"{path}.{key} is required")
        return ""
    raw = value.get(key)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"{path}.{key} must be a non-empty string")
    return raw.strip()


def _collaboration_bool(
    value: dict[str, Any],
    key: str,
    path: str,
    *,
    required: bool = False,
) -> bool:
    if key not in value:
        if required:
            raise ValueError(f"{path}.{key} is required")
        return False
    raw = value.get(key)
    if not isinstance(raw, bool):
        raise ValueError(f"{path}.{key} must be a boolean")
    return raw


def _collaboration_string_list(
    value: dict[str, Any],
    key: str,
    path: str,
    *,
    required: bool = False,
) -> list[str]:
    if key not in value:
        if required:
            raise ValueError(f"{path}.{key} is required")
        return []
    raw = value.get(key)
    if not isinstance(raw, list) or any(not isinstance(item, str) or not item.strip() for item in raw):
        raise ValueError(f"{path}.{key} must be an array of non-empty strings")
    normalized = [item.strip() for item in raw]
    if len(set(normalized)) != len(normalized):
        raise ValueError(f"{path}.{key} must not contain duplicates")
    return normalized


def _validate_collaboration_action_payload(value: Any, path: str) -> None:
    payload = _collaboration_mapping(value, path)
    _collaboration_keys(
        payload,
        {
            "mode",
            "execute_intent",
            "allows_notification_recipients",
            "activity_type_xmlid",
            "fields",
        },
        path,
    )
    mode = _collaboration_text(payload, "mode", path, required=True)
    execute_intent = _collaboration_text(payload, "execute_intent", path, required=True)
    expected_intent = {
        "message": "chatter.post",
        "note": "chatter.post",
        "activity": "chatter.activity.schedule",
    }.get(mode)
    if expected_intent is None:
        raise ValueError(f"{path}.mode must be message, note, or activity")
    if execute_intent != expected_intent:
        raise ValueError(f"{path}.execute_intent must equal {expected_intent}")
    if "allows_notification_recipients" in payload:
        _collaboration_bool(payload, "allows_notification_recipients", path, required=True)
    if "activity_type_xmlid" in payload:
        _collaboration_text(payload, "activity_type_xmlid", path)
    if "fields" in payload:
        fields = payload.get("fields")
        if not isinstance(fields, list):
            raise ValueError(f"{path}.fields must be an array")
        for index, raw_field in enumerate(fields):
            field_path = f"{path}.fields[{index}]"
            field = _collaboration_mapping(raw_field, field_path)
            _collaboration_keys(field, {"name", "label", "type", "required"}, field_path)
            _collaboration_text(field, "name", field_path, required=True)
            _collaboration_text(field, "label", field_path, required=True)
            _collaboration_text(field, "type", field_path, required=True)
            _collaboration_bool(field, "required", field_path, required=True)


def _validate_collaboration_action(value: Any, path: str) -> None:
    action = _collaboration_mapping(value, path)
    _collaboration_keys(
        action,
        {"key", "label", "kind", "level", "selection", "intent", "payload"},
        path,
    )
    _collaboration_text(action, "key", path, required=True)
    _collaboration_text(action, "label", path, required=True)
    if _collaboration_text(action, "kind", path, required=True) != "chatter":
        raise ValueError(f"{path}.kind must equal chatter")
    if _collaboration_text(action, "level", path, required=True) != "chatter":
        raise ValueError(f"{path}.level must equal chatter")
    if _collaboration_text(action, "selection", path, required=True) not in {"none", "single", "multi"}:
        raise ValueError(f"{path}.selection must be none, single, or multi")
    intent = _collaboration_text(action, "intent", path, required=True)
    if intent not in {"message", "note", "activity"}:
        raise ValueError(f"{path}.intent must be message, note, or activity")
    payload = _collaboration_mapping(action.get("payload"), f"{path}.payload")
    _validate_collaboration_action_payload(payload, f"{path}.payload")
    if _collaboration_text(payload, "mode", f"{path}.payload", required=True) != intent:
        raise ValueError(f"{path}.payload.mode must match action intent")


def _validate_collaboration_chatter(value: Any, path: str) -> bool:
    chatter = _collaboration_mapping(value, path)
    _collaboration_keys(chatter, {"enabled", "label", "fields", "features", "actions"}, path)
    enabled = _collaboration_bool(chatter, "enabled", path, required=True)
    if "label" in chatter:
        _collaboration_text(chatter, "label", path)
    if "fields" in chatter:
        _collaboration_string_list(chatter, "fields", path)
    if "features" in chatter:
        features = _collaboration_mapping(chatter.get("features"), f"{path}.features")
        _collaboration_keys(features, {"message", "note", "activity", "follower"}, f"{path}.features")
        for key in ("message", "note", "activity"):
            _collaboration_bool(features, key, f"{path}.features", required=True)
        if "follower" in features:
            _collaboration_bool(features, "follower", f"{path}.features")
    if "actions" in chatter:
        actions = chatter.get("actions")
        if not isinstance(actions, list):
            raise ValueError(f"{path}.actions must be an array")
        for index, action in enumerate(actions):
            _validate_collaboration_action(action, f"{path}.actions[{index}]")
    if not enabled:
        return False
    _collaboration_text(chatter, "label", path, required=True)
    if "features" not in chatter:
        raise ValueError(f"{path}.features is required when enabled")
    if "actions" not in chatter:
        raise ValueError(f"{path}.actions is required when enabled")
    return True


def _validate_collaboration_file_transfer(
    value: Any,
    path: str,
    *,
    expected_intent: str,
) -> None:
    transfer = _collaboration_mapping(value, path)
    _collaboration_keys(transfer, {"intent", "enabled", "max_bytes", "accepted_types"}, path)
    if _collaboration_text(transfer, "intent", path, required=True) != expected_intent:
        raise ValueError(f"{path}.intent must equal {expected_intent}")
    if "enabled" in transfer:
        _collaboration_bool(transfer, "enabled", path)
    if "max_bytes" in transfer:
        max_bytes = transfer.get("max_bytes")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise ValueError(f"{path}.max_bytes must be a positive integer")
    if "accepted_types" in transfer:
        _collaboration_string_list(transfer, "accepted_types", path)


def _validate_collaboration_attachments(value: Any, path: str) -> bool:
    attachments = _collaboration_mapping(value, path)
    _collaboration_keys(attachments, {"enabled", "label", "field", "upload", "download", "ui_labels"}, path)
    enabled = _collaboration_bool(attachments, "enabled", path, required=True)
    if "label" in attachments:
        _collaboration_text(attachments, "label", path)
    if "field" in attachments:
        _collaboration_text(attachments, "field", path)
    if "upload" in attachments:
        _validate_collaboration_file_transfer(
            attachments.get("upload"),
            f"{path}.upload",
            expected_intent="file.upload",
        )
    if "download" in attachments:
        _validate_collaboration_file_transfer(
            attachments.get("download"),
            f"{path}.download",
            expected_intent="file.download",
        )
    if "ui_labels" in attachments:
        labels = _collaboration_mapping(attachments.get("ui_labels"), f"{path}.ui_labels")
        for key, value in labels.items():
            if not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip():
                raise ValueError(f"{path}.ui_labels must map non-empty strings")
    if not enabled:
        return False
    _collaboration_text(attachments, "label", path, required=True)
    for key in ("upload", "download", "ui_labels"):
        if key not in attachments:
            raise ValueError(f"{path}.{key} is required when enabled")
    return True


def _validate_collaboration_followers(value: Any, path: str) -> None:
    followers = _collaboration_mapping(value, path)
    _collaboration_keys(followers, {"enabled", "label", "list_intent", "update_intent", "actions"}, path)
    enabled = _collaboration_bool(followers, "enabled", path, required=True)
    if "label" in followers:
        _collaboration_text(followers, "label", path)
    if "list_intent" in followers and _collaboration_text(followers, "list_intent", path) != "chatter.followers.list":
        raise ValueError(f"{path}.list_intent must equal chatter.followers.list")
    if "update_intent" in followers and _collaboration_text(followers, "update_intent", path) != "chatter.followers.update":
        raise ValueError(f"{path}.update_intent must equal chatter.followers.update")
    if "actions" in followers:
        actions = _collaboration_mapping(followers.get("actions"), f"{path}.actions")
        _collaboration_keys(actions, {"follow", "unfollow"}, f"{path}.actions")
        for action in ("follow", "unfollow"):
            action_path = f"{path}.actions.{action}"
            row = _collaboration_mapping(actions.get(action), action_path)
            _collaboration_keys(row, {"label", "enabled"}, action_path)
            _collaboration_text(row, "label", action_path, required=True)
            _collaboration_bool(row, "enabled", action_path, required=True)
    if not enabled:
        return
    _collaboration_text(followers, "label", path, required=True)
    if _collaboration_text(followers, "list_intent", path, required=True) != "chatter.followers.list":
        raise ValueError(f"{path}.list_intent must equal chatter.followers.list")
    if _collaboration_text(followers, "update_intent", path, required=True) != "chatter.followers.update":
        raise ValueError(f"{path}.update_intent must equal chatter.followers.update")
    if "actions" not in followers:
        raise ValueError(f"{path}.actions is required when enabled")


def _validate_collaboration_timeline(value: Any, path: str) -> None:
    timeline = _collaboration_mapping(value, path)
    _collaboration_keys(
        timeline,
        {"enabled", "intent", "include_audit", "page_size", "scopes", "default_scope"},
        path,
    )
    _collaboration_bool(timeline, "enabled", path, required=True)
    if _collaboration_text(timeline, "intent", path, required=True) != "chatter.timeline":
        raise ValueError(f"{path}.intent must equal chatter.timeline")
    _collaboration_bool(timeline, "include_audit", path, required=True)
    page_size = timeline.get("page_size")
    if isinstance(page_size, bool) or not isinstance(page_size, int) or not 1 <= page_size <= 120:
        raise ValueError(f"{path}.page_size must be an integer between 1 and 120")
    scopes = _collaboration_string_list(timeline, "scopes", path, required=True)
    allowed_scopes = {"activity", "todo", "attachments", "audit"}
    if not scopes or not set(scopes) <= allowed_scopes:
        raise ValueError(f"{path}.scopes must declare activity, todo, attachments, or audit")
    default_scope = _collaboration_text(timeline, "default_scope", path, required=True)
    if default_scope not in scopes:
        raise ValueError(f"{path}.default_scope must be included in scopes")


def _validate_collaboration_events(value: Any, path: str) -> bool:
    events = _collaboration_mapping(value, path)
    _collaboration_keys(
        events,
        {
            "enabled",
            "mode",
            "intent",
            "interval_ms",
            "initial_cursor",
            "pause_when_hidden",
            "signal_kind",
        },
        path,
    )
    enabled = _collaboration_bool(events, "enabled", path, required=True)
    if _collaboration_text(events, "mode", path, required=True) != "poll":
        raise ValueError(f"{path}.mode must equal poll")
    if _collaboration_text(events, "intent", path, required=True) != "chatter.events.poll":
        raise ValueError(f"{path}.intent must equal chatter.events.poll")
    interval_ms = events.get("interval_ms")
    if (
        isinstance(interval_ms, bool)
        or not isinstance(interval_ms, int)
        or not 1000 <= interval_ms <= 60000
    ):
        raise ValueError(f"{path}.interval_ms must be an integer between 1000 and 60000")
    initial_cursor = events.get("initial_cursor")
    if (
        isinstance(initial_cursor, bool)
        or not isinstance(initial_cursor, int)
        or initial_cursor < 0
    ):
        raise ValueError(f"{path}.initial_cursor must be a non-negative integer")
    _collaboration_bool(events, "pause_when_hidden", path, required=True)
    if _collaboration_text(events, "signal_kind", path, required=True) != "timeline_refresh":
        raise ValueError(f"{path}.signal_kind must equal timeline_refresh")
    return enabled


def _validate_collaboration_source_authority(value: Any, path: str) -> None:
    authority = _collaboration_mapping(value, path)
    _collaboration_keys(
        authority,
        {"kind", "authorities", "projection_only", "rebuildable", "no_business_fact_authority", "runtime_carrier"},
        path,
    )
    if _collaboration_text(authority, "kind", path, required=True) != "ui_contract_v2_collaboration_projection":
        raise ValueError(f"{path}.kind must equal ui_contract_v2_collaboration_projection")
    allowed_authorities = {
        "mail.thread",
        "mail.followers",
        "mail.activity",
        "ir.attachment",
        "ir.rule",
        "bus.bus",
        "extension_hook",
    }
    authorities = _collaboration_string_list(authority, "authorities", path, required=True)
    if not set(authorities) <= allowed_authorities:
        raise ValueError(f"{path}.authorities contains an unknown authority")
    for key in ("projection_only", "rebuildable", "no_business_fact_authority"):
        if not _collaboration_bool(authority, key, path, required=True):
            raise ValueError(f"{path}.{key} must be true")
    if _collaboration_text(authority, "runtime_carrier", path, required=True) != "ui.contract.v2.collaboration":
        raise ValueError(f"{path}.runtime_carrier must equal ui.contract.v2.collaboration")


def _validate_collaboration_contract(value: Any) -> dict[str, Any]:
    collaboration = _collaboration_mapping(value, "runtimeContract.collaboration")
    _collaboration_keys(
        collaboration,
        {
            "user_search_intent",
            "chatter",
            "attachments",
            "followers",
            "timeline",
            "events",
            "sourceAuthority",
        },
        "runtimeContract.collaboration",
    )
    user_search_intent = _collaboration_text(
        collaboration,
        "user_search_intent",
        "runtimeContract.collaboration",
    )
    if user_search_intent and user_search_intent != "collaboration.users.search":
        raise ValueError("runtimeContract.collaboration.user_search_intent must equal collaboration.users.search")
    chatter_enabled = (
        _validate_collaboration_chatter(
            collaboration.get("chatter"),
            "runtimeContract.collaboration.chatter",
        )
        if "chatter" in collaboration
        else False
    )
    attachments_enabled = (
        _validate_collaboration_attachments(
            collaboration.get("attachments"),
            "runtimeContract.collaboration.attachments",
        )
        if "attachments" in collaboration
        else False
    )
    if not chatter_enabled and not attachments_enabled:
        raise ValueError("runtimeContract.collaboration must enable chatter or attachments")
    if chatter_enabled and user_search_intent != "collaboration.users.search":
        raise ValueError(
            "runtimeContract.collaboration.user_search_intent is required when chatter is enabled"
        )
    if "followers" in collaboration:
        _validate_collaboration_followers(
            collaboration.get("followers"),
            "runtimeContract.collaboration.followers",
        )
    _validate_collaboration_timeline(
        collaboration.get("timeline"),
        "runtimeContract.collaboration.timeline",
    )
    events_enabled = _validate_collaboration_events(
        collaboration.get("events"),
        "runtimeContract.collaboration.events",
    )
    timeline = _collaboration_mapping(
        collaboration.get("timeline"),
        "runtimeContract.collaboration.timeline",
    )
    if _collaboration_bool(
        timeline,
        "enabled",
        "runtimeContract.collaboration.timeline",
        required=True,
    ) and not events_enabled:
        raise ValueError(
            "runtimeContract.collaboration.events must be enabled when timeline is enabled"
        )
    _validate_collaboration_source_authority(
        collaboration.get("sourceAuthority"),
        "runtimeContract.collaboration.sourceAuthority",
    )
    return deepcopy(collaboration)


def _produce_collaboration_runtime_contract(
    runtime_snapshot: dict[str, Any],
    collaboration_snapshot: dict[str, Any],
) -> SectionProducerResult:
    patches: dict[str, dict[str, Any]] = {}
    if collaboration_snapshot:
        patches = {
            "runtimeContract": {
                "collaboration": _validate_collaboration_contract(
                    collaboration_snapshot
                ),
            },
        }
    return {
        "owner": "C1",
        "paths": ("runtimeContract/collaboration",),
        "patches": patches,
    }


def _apply_collaboration_runtime_contract(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("runtimeContract")
    if not patch:
        return
    runtime_contract = _dict(contract.get("runtimeContract"))
    runtime_contract["collaboration"] = _sync_contract_value(
        runtime_contract.get("collaboration"),
        patch["collaboration"],
    )
    contract["runtimeContract"] = runtime_contract


def _inject_collaboration_runtime_contract(contract: dict[str, Any], collaboration: dict[str, Any]) -> None:
    """Compatibility wrapper around the C1 collaboration producer."""
    result = _produce_collaboration_runtime_contract(
        _dict(contract.get("runtimeContract")),
        collaboration,
    )
    _apply_collaboration_runtime_contract(contract, result)


def _field_rows(source: dict[str, Any], ui: dict[str, Any], *, view_type: str = "") -> list[dict[str, Any]]:
    rows = source.get("meta_fields")
    if isinstance(rows, list) and rows:
        if view_type in _VIEW_FIELD_ORDER_TYPES:
            view_fields = _view_field_names(ui, view_type)
            schema_by_name = (
                _view_column_schema_by_name(ui, view_type)
                if view_type in _VIEW_SCHEMA_TYPES
                else {}
            )
            row_by_name: dict[str, dict[str, Any]] = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                name = _text(row.get("name") or row.get("field") or row.get("fieldCode"))
                if name and name not in row_by_name:
                    row_by_name[name] = row
            if view_fields:
                out = []
                for name in view_fields:
                    row = row_by_name.get(name)
                    if row is None and view_type == "kanban":
                        row = _dict(ui.get("fields") or source.get("fields")).get(name)
                    if view_type == "kanban" and not isinstance(row, dict):
                        raise ValueError("kanban declared field missing authorized descriptor: %s" % name)
                    item = dict(row) if isinstance(row, dict) else {}
                    item.setdefault("name", name)
                    assert_field_body_usage(item, name)
                    schema = schema_by_name.get(name)
                    if schema:
                        item.update(schema)
                        item.setdefault("name", name)
                    out.append(item)
                return out
            out = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                item = dict(row)
                name = _text(item.get("name") or item.get("field") or item.get("fieldCode"))
                assert_field_body_usage(item, name)
                schema = schema_by_name.get(name)
                if schema:
                    item.update(schema)
                    item.setdefault("name", name)
                out.append(item)
            return out
        return [row for row in rows if isinstance(row, dict)]
    fields = ui.get("fields") or source.get("fields")
    layout_labels = _form_layout_field_labels(ui) if view_type == "form" else {}
    if isinstance(fields, dict) and view_type == "form" and layout_labels:
        out = []
        for name, label in layout_labels.items():
            value = fields.get(name)
            row = dict(value) if isinstance(value, dict) else {}
            row.setdefault("name", name)
            row["string"] = label
            row["label"] = label
            out.append(row)
        return out
    if isinstance(fields, dict) and view_type in _VIEW_FIELD_ORDER_TYPES:
        view_fields = _view_field_names(ui, view_type)
        schema_by_name = (
            _view_column_schema_by_name(ui, view_type)
            if view_type in _VIEW_SCHEMA_TYPES
            else {}
        )
        if view_fields:
            out = []
            for name in view_fields:
                value = fields.get(name)
                if view_type == "kanban" and not isinstance(value, dict):
                    raise ValueError("kanban declared field missing authorized descriptor: %s" % name)
                row = dict(value) if isinstance(value, dict) else {}
                schema = schema_by_name.get(name)
                if schema:
                    row.update(schema)
                row.setdefault("name", name)
                out.append(row)
            return out
    if isinstance(fields, dict):
        out = []
        for key, value in fields.items():
            row = dict(value) if isinstance(value, dict) else {}
            row.setdefault("name", key)
            label = layout_labels.get(key)
            if label:
                row["string"] = label
                row["label"] = label
            out.append(row)
        return out
    return []


def _form_layout_field_labels(ui: dict[str, Any]) -> dict[str, str]:
    form = _dict(_dict(ui.get("views")).get("form"))
    labels: dict[str, str] = {}

    def walk(obj: Any) -> None:
        if isinstance(obj, dict):
            node_type = _text(obj.get("type") or obj.get("kind")).lower()
            name = _text(obj.get("name") or obj.get("field"))
            if node_type == "field" and name:
                field_info = _dict(obj.get("fieldInfo") or obj.get("field_info"))
                label = _text(obj.get("string") or obj.get("label") or field_info.get("string") or field_info.get("label"))
                if label:
                    labels[name] = label
            for value in obj.values():
                walk(value)
            return
        if isinstance(obj, list):
            for value in obj:
                walk(value)

    walk(form.get("layout"))
    return labels


def _view_field_names(ui: dict[str, Any], view_type: str) -> list[str]:
    views = _dict(ui.get("views"))
    candidates = [view_type]
    if view_type == "tree":
        candidates.append("list")
    if view_type == "list":
        candidates.append("tree")
    out: list[str] = []
    for key in candidates:
        view = _dict(views.get(key))
        payloads = [view]
        if isinstance(view.get(key), dict):
            payloads.append(view[key])
        for payload in payloads:
            for raw_name in _list(payload.get("columns") or payload.get("fields")):
                name = _text(raw_name.get("name") or raw_name.get("field") or raw_name.get("fieldCode")) if isinstance(raw_name, dict) else _text(raw_name)
                if name and name not in out:
                    out.append(name)
            for row in _list(payload.get("columnsSchema") or payload.get("columns_schema")):
                if not isinstance(row, dict):
                    continue
                name = _text(row.get("name") or row.get("field") or row.get("fieldCode"))
                if name and name not in out:
                    out.append(name)
        if key == "kanban":
            # The renderer consumes these published collection columns as well
            # as native template fields. Project their descriptors from the
            # same authorized source; never stringify a field declaration.
            for raw_name in _list(_dict(ui.get("list_profile")).get("columns")):
                name = _text(raw_name.get("name") or raw_name.get("field") or raw_name.get("fieldCode")) if isinstance(raw_name, dict) else _text(raw_name)
                if name and name not in out:
                    out.append(name)
            kanban = _dict(view.get("kanban"))
            semantics = _dict(
                kanban.get("template_semantics")
                or view.get("template_semantics")
            )
            for raw_name in _list(semantics.get("fieldNames")):
                name = _text(raw_name)
                if name and name not in out:
                    out.append(name)
        if out:
            return out
    return out


def _view_column_schema_by_name(ui: dict[str, Any], view_type: str) -> dict[str, dict[str, Any]]:
    views = _dict(ui.get("views"))
    candidates = [view_type]
    if view_type == "tree":
        candidates.append("list")
    if view_type == "list":
        candidates.append("tree")
    for key in candidates:
        view = _dict(views.get(key))
        out: dict[str, dict[str, Any]] = {}
        nested_view = _dict(view.get(key))
        for row in _list(
            view.get("columnsSchema") or view.get("columns_schema")
            or nested_view.get("columnsSchema") or nested_view.get("columns_schema")
        ):
            if not isinstance(row, dict):
                continue
            name = _text(row.get("name") or row.get("field") or row.get("fieldCode"))
            if not name or name in out:
                continue
            out[name] = dict(row)
            out[name].setdefault("name", name)
        # Column policies may preserve the declared token but omit its source.
        # The actual occurrence is authoritative only when the name selects
        # one native column and its Widget agrees with the rendered column.
        occurrences: dict[str, list[dict[str, Any]]] = {}
        for row in _list(view.get("column_occurrences") or nested_view.get("column_occurrences")):
            if isinstance(row, dict):
                occurrences.setdefault(_text(row.get("name")), []).append(row)
        for name, schema in out.items():
            native_columns = occurrences.get(name, [])
            if len(native_columns) == 1:
                native_column = native_columns[0]
                if (native_column.get("widget_source") == "native_explicit"
                        and _text(native_column.get("widget")) == _text(schema.get("widget"))):
                    schema["widget_source"] = "native_explicit"
                    semantics = _dict(native_column.get("widget_semantics"))
                    if schema.get("widget") == "analytic_distribution" and semantics.get("kind") == "weighted_relation":
                        schema["widget_options"] = {**_dict(schema.get("widget_options")), **deepcopy(semantics)}
        if out:
            return out
    return {}


def _field_widget(field: dict[str, Any], *, layout_type: str) -> dict[str, Any]:
    field = deepcopy(field)
    if _text(field.get("ttype") or field.get("type")).lower() == "properties":
        field.setdefault("semantic", "readable_value")
    if isinstance(field.get("domain"), str) and field["domain"].strip():
        field["domain_expression"] = compile_relation_domain(field["domain"])
    assert_field_body_usage(field, str(field.get("name") or "field"), hidden=statically_hidden(field))
    field_name = _stable_id(field.get("name"), "field")
    native_locator = _text(field.get("native_locator") or field.get("nativeLocator"))
    occurrence_index = _positive_int(
        field.get("occurrence_index") or field.get("occurrenceIndex"),
        0,
    )
    source_position = field.get("source_position", field.get("sourcePosition"))
    widget_id = f"field.{field_name}"
    if layout_type == "form" and native_locator:
        widget_id = f"field.{field_name}.occ.{_fingerprint({'locator': native_locator, 'occurrence': occurrence_index})}"
    _widget_source, native_widget, declared_widget = widget_source_and_value(field)
    widget_type = "table" if layout_type == "table" else _canonical_widget_type(declared_widget, field)
    widget_resolution = resolve_widget_contract(
        field,
        resolved_widget_type=widget_type,
        semantic_widget_type=_semantic_widget_type(native_widget or declared_widget, widget_type),
    )
    semantic_type = widget_resolution["semantic"]
    provenance = widget_resolution["provenance"]
    capabilities = ["sortable", "filterable"] if layout_type == "table" else []
    if widget_type == "select":
        capabilities.append("searchable")
    component_config = {}
    for key in (
        "optional", "invisible", "column_invisible", "readonly", "required",
        "display_field", "value_field", "aggregation_field", "data_type",
        "currency_field", "digits", "precision", "sum", "aggregate", "aggregate_label",
        "sort_field", "filter_field", "export_field", "semantic_status",
        "reason_code", "source_authority",
        "native_locator", "occurrence_index", "source_position", "modifiers",
        "model_field",
    ):
        if key in field:
            component_config[key] = deepcopy(field.get(key))
    field_type = _text(field.get("ttype") or field.get("type")).lower()
    if field_type:
        component_config["fieldType"] = field_type
    if native_widget:
        component_config["nativeWidget"] = native_widget
    component_config["widgetProvenance"] = provenance
    selection = field.get("selection")
    if field_type == "selection" and isinstance(selection, (list, tuple)):
        component_config["selection"] = deepcopy(list(selection))
    if _text(field.get("relation")):
        component_config["relation"] = _text(field.get("relation"))
    if field_type in REFERENCE_FIELD_TYPES:
        model_field = _text(field.get("model_field"))
        if model_field:
            # Canonical wire alias for the polymorphic target-model pointer.
            component_config["referenceModelField"] = model_field
    relation_entry = _dict(field.get("relation_entry"))
    if relation_entry:
        component_config["relationEntry"] = deepcopy(relation_entry)
    widget_options = _dict(field.get("widget_options") or field.get("options"))
    if widget_options:
        component_config["widgetOptions"] = deepcopy(widget_options)
    widget_semantics = _dict(field.get("widget_semantics"))
    if widget_semantics:
        component_config["widgetSemantics"] = deepcopy(widget_semantics)
    return {
        "widgetId": widget_id,
        "widgetType": widget_type,
        "fieldCode": field_name,
        "label": _text(field.get("string") or field.get("label"), field_name),
        "span": 12 if layout_type == "table" else 6,
        "semanticType": semantic_type,
        "capabilities": capabilities,
        "componentConfig": component_config,
        "fieldDescriptor": deepcopy(field),
    }


def _native_field_node(node: dict[str, Any], field: dict[str, Any], *, layout_type: str) -> dict[str, Any]:
    field_name = _stable_id(node.get("name") or node.get("field") or field.get("name"), "field")
    label = _text(
        node.get("string")
        or node.get("label")
        or node.get("title")
        or _dict(node.get("fieldInfo")).get("label")
        or _dict(node.get("field_info")).get("label")
        or field.get("string")
        or field.get("label"),
        field_name,
    )
    field_source = deepcopy(field)
    field_info = _dict(node.get("fieldInfo") or node.get("field_info"))
    field_info_source = _text(field_info.get("widget_source") or field_info.get("widgetSource")).lower()
    field_widget_source = _text(field.get("widget_source") or field.get("widgetSource")).lower()
    field_native_widget = (
        _text(field.get("native_widget") or field.get("nativeWidget") or field.get("widget"))
        if field_widget_source == "native_explicit"
        else ""
    )
    field_source.update({k: deepcopy(v) for k, v in field_info.items() if k not in {"label", "string"}})
    field_source["sc_ui_usage"] = field.get("sc_ui_usage", "fact")
    if statically_hidden(node):
        field_source["invisible"] = True
    field_source["name"] = field_name
    for source_key, target_key in (
        ("native_locator", "native_locator"),
        ("nativeLocator", "native_locator"),
        ("occurrence_index", "occurrence_index"),
        ("occurrenceIndex", "occurrence_index"),
        ("source_position", "source_position"),
        ("sourcePosition", "source_position"),
        ("modifiers", "modifiers"),
        ("relation_entry", "relation_entry"),
        ("relation_active_actions", "relation_active_actions"),
    ):
        if source_key in node:
            field_source[target_key] = deepcopy(node.get(source_key))
    field_source.setdefault("string", label)
    field_source.setdefault("label", label)
    attributes = _dict(node.get("attributes") or node.get("attrs"))
    xml_widget = _text(attributes.get("widget"))
    xml_domain = str(attributes.get("domain") or "")
    xml_context = str(attributes.get("context") or "")
    node_widget = _text(node.get("widget"))
    if xml_widget:
        field_source["widget"] = xml_widget
        field_source["widget_source"] = "native_explicit"
    elif field_info_source:
        # fieldInfo is the occurrence-level parser result. Its source marker is
        # authoritative over the canonical node/widget projection.
        field_source["widget_source"] = field_info_source
        field_source["widget"] = _text(
            field_info.get("native_widget")
            or field_info.get("nativeWidget")
            or field_info.get("widget")
        )
    elif field_native_widget:
        # Legacy occurrence callers may carry the marker on the field source
        # while fieldInfo only repeats the canonical component type.
        field_source["widget"] = field_native_widget
        field_source["widget_source"] = "native_explicit"
    elif node_widget and not _text(field_source.get("widget")):
        # The canonical node value is a rendering result, not evidence that the
        # original View XML declared a Widget. Preserve it for compatibility,
        # but never let it override an existing native or metadata-derived
        # source.
        field_source["widget"] = node_widget
        field_source.setdefault("widget_source", "compatibility_default")
    if xml_domain.strip():
        field_source["domain"] = xml_domain
    if xml_context.strip():
        field_source["context"] = xml_context
    widget = _field_widget(field_source, layout_type=layout_type)
    component_config = deepcopy(widget.get("componentConfig") or {})
    field_info["name"] = field_name
    field_info["label"] = label
    field_info["widget"] = component_config.get("nativeWidget") or widget["widgetType"]
    for key in ("type", "ttype", "relation", "relation_entry", "widget_options", "options"):
        if key in field_source and key not in field_info:
            field_info[key] = deepcopy(field_source.get(key))
    out = deepcopy(node)
    out["type"] = "field"
    out["name"] = field_name
    out["string"] = label
    out["label"] = label
    out["fieldInfo"] = field_info
    temporal = project_declared_field_temporal(
        field_source.get("type")
        or field_info.get("type")
        or field.get("type")
    )
    if temporal:
        out["temporal"] = temporal
    out["widget"] = widget["widgetType"]
    out["semanticType"] = widget["semanticType"]
    out["componentConfig"] = component_config
    out["widgetId"] = widget["widgetId"]
    if isinstance(node.get("relation_active_actions"), dict):
        out["_relationActiveActions"] = deepcopy(node.get("relation_active_actions"))
    native_locator = _text(field_source.get("native_locator"))
    if layout_type == "form" and native_locator:
        out["nativeLocator"] = native_locator
        out["occurrenceIndex"] = _positive_int(field_source.get("occurrence_index"), 0)
        out["sourcePosition"] = field_source.get("source_position")
    # Native parser evidence is snake_case at the producer boundary, while the
    # normalized V2 layout wire is camelCase.  Do not leave both spellings on
    # the strict layout node: componentConfig retains the producer evidence and
    # the canonical node fields above carry its governed projection.
    for producer_key in (
        "native_locator", "occurrence_index", "source_position", "relation_entry",
        "relation_active_actions",
    ):
        out.pop(producer_key, None)
    return out


def _field_source_with_node_info(node: dict[str, Any], field: dict[str, Any], *, fallback_name: str = "") -> dict[str, Any]:
    field_name = _stable_id(node.get("name") or node.get("field") or field.get("name") or fallback_name, "field")
    field_source = deepcopy(field) if isinstance(field, dict) else {}
    field_info = _dict(node.get("fieldInfo") or node.get("field_info"))
    field_source.update({k: deepcopy(v) for k, v in field_info.items() if k not in {"label", "string"}})
    if isinstance(node.get("_relationActiveActions"), dict):
        field_source["relation_active_actions"] = deepcopy(node.get("_relationActiveActions"))
    field_source["sc_ui_usage"] = field.get("sc_ui_usage", "fact")
    if statically_hidden(node):
        field_source["invisible"] = True
    field_modifiers = _dict(field_info.get("modifiers"))
    for key in ("readonly", "required", "invisible", "column_invisible"):
        if key in field_modifiers and key not in field_source:
            field_source[key] = deepcopy(field_modifiers.get(key))
    for key in (
        "readonly", "required", "invisible", "column_invisible", "sum",
        "display_field", "value_field", "aggregation_field", "data_type",
        "currency_field", "precision", "aggregate", "aggregate_label",
        "sort_field", "filter_field", "export_field", "semantic_status",
        "reason_code", "source_authority",
        "native_locator", "occurrence_index", "source_position", "modifiers", "relation_entry",
        "relation_active_actions",
    ):
        if key in node:
            field_source[key] = deepcopy(node.get(key))
    for canonical_key, producer_key in (
        ("nativeLocator", "native_locator"),
        ("occurrenceIndex", "occurrence_index"),
        ("sourcePosition", "source_position"),
    ):
        if canonical_key in node:
            field_source[producer_key] = deepcopy(node.get(canonical_key))
    field_source["name"] = field_name
    native_label = _text(node.get("string") or node.get("label") or field_info.get("label"))
    if native_label:
        # The final native occurrence owns its control label.  fields_get()
        # supplies a model fallback, but must not overwrite an explicit
        # occurrence label carried by the resolved view.
        field_source["string"] = native_label
        field_source["label"] = native_label
    else:
        field_source.setdefault("string", field_name)
        field_source.setdefault("label", field_source.get("string", field_name))
    attributes = _dict(node.get("attributes") or node.get("attrs"))
    native_widget = _text(attributes.get("widget"))
    if native_widget:
        field_source["widget"] = native_widget
        field_source["widget_source"] = "native_explicit"
    native_domain = str(attributes.get("domain") or "")
    if native_domain.strip():
        field_source["domain"] = native_domain
    native_context = str(attributes.get("context") or "")
    if native_context.strip():
        field_source["context"] = native_context
    return field_source


def _direct_field_widgets_from_nodes(
    nodes: list[dict[str, Any]],
    fields_by_name: dict[str, dict[str, Any]],
    *,
    layout_type: str,
) -> list[dict[str, Any]]:
    widgets: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if _text(node.get("type") or node.get("kind")).lower() != "field":
            continue
        field_name = _stable_id(node.get("name") or node.get("field"), "field")
        field = _dict(fields_by_name.get(field_name))
        if not field:
            field = {"name": field_name, "string": _text(node.get("string") or node.get("label"), field_name)}
        field_source = _field_source_with_node_info(node, field, fallback_name=field_name)
        widgets.append(_field_widget(field_source, layout_type=layout_type))
    return widgets


def _project_legacy_native_alert(node: dict[str, Any]) -> dict[str, Any] | None:
    """Project Odoo legacy ``alert`` markup into an explicit feedback node."""
    if node.get("semanticType"):
        return None
    attributes = _dict(node.get("attributes") or node.get("attrs"))
    classes = {_text(item) for item in _text(attributes.get("class")).split() if item}
    is_alert = any(item in classes for item in _LEGACY_NATIVE_ALERT_TOKENS)
    if not is_alert and _text(attributes.get("role")).lower() != "alert":
        return None
    # A CSS alert class carries presentation, not business severity; the only
    # derivable semantics is a generic advisory message.
    purpose = "advisory"
    source = None
    for child in _list(node.get("children")):
        if not isinstance(child, dict):
            continue
        kind = _text(child.get("type") or child.get("kind")).lower()
        if kind == "field" or (kind in ("text", "div", "span", "label", "p") and _text(child.get("text"))):
            source = child
            break
    if source is None:
        raise ValueError("legacy native alert has no resolvable content source")
    source_kind = _text(source.get("type") or source.get("kind")).lower()
    if source_kind != "field":
        if source.get("native_locator") and "nativeLocator" not in source:
            source["nativeLocator"] = source.get("native_locator")
        if source.get("occurrence_index") and "occurrenceIndex" not in source:
            source["occurrenceIndex"] = _positive_int(source.get("occurrence_index"), 0)
    if not _dict(source.get("sourceAuthority")):
        source["sourceAuthority"] = {
            "kind": "native_view",
            "no_business_fact_authority": True,
        }
    source_id = _text(source.get("containerId") or source.get("widgetId"))
    if not source_id:
        raise ValueError("legacy native alert content source has no identity")
    modifiers = _dict(node.get("modifiers"))
    if not isinstance(modifiers.get("invisible"), (dict, bool)):
        raise ValueError("legacy native alert has no declared visibility condition")
    if isinstance(modifiers.get("invisible"), dict):
        modifiers["invisible"] = _normalize_feedback_condition(modifiers["invisible"])
        node["modifiers"] = modifiers
    node["semanticType"] = "feedback_message"
    node["componentConfig"] = {
        "purpose": purpose,
        "contentRef": {"containerId": source_id},
    }
    return source


def _compile_native_subview_domain_expressions(value: dict[str, Any]) -> dict[str, Any]:
    """Keep each native subview domain paired with its compiled occurrence.

    Native subview field maps are projected beside the form field descriptors
    rather than through ``_field_widget``. Compile every declared raw domain in
    the subview itself so consumers never combine a subview domain with a
    compiled expression from a different same-named form occurrence.
    """
    out = deepcopy(value)
    fields = _dict(out.get("fields"))
    for field in fields.values():
        if not isinstance(field, dict):
            continue
        raw_domain = field.get("domain")
        if isinstance(raw_domain, str) and raw_domain.strip():
            field["domain_expression"] = compile_relation_domain(raw_domain)
        nested = field.get("subview")
        if isinstance(nested, dict):
            field["subview"] = _compile_native_subview_domain_expressions(nested)
    for kind in ("tree", "list"):
        for occurrence in _list(_dict(out.get(kind)).get("column_occurrences")):
            descriptor = _dict(occurrence.get("fieldDescriptor"))
            raw_domain = descriptor.get("domain")
            if isinstance(raw_domain, str) and raw_domain.strip():
                descriptor["domain_expression"] = compile_relation_domain(raw_domain)
    for key in ("subview", "subviews"):
        nested = out.get(key)
        if isinstance(nested, dict):
            out[key] = _compile_native_subview_domain_expressions(nested)
    return out


_NATIVE_LAYOUT_CHILD_CARRIERS = ("children", "pages", "tabs", "nodes", "items")


def _copy_native_layout_node(row: dict[str, Any], node_type: str) -> dict[str, Any]:
    if node_type in {"field", "widget"}:
        return deepcopy(row)
    # The recursive projection owns its child copies. Copying the full
    # subtree here would copy every descendant once for each ancestor.
    return deepcopy({key: value for key, value in row.items() if key not in _NATIVE_LAYOUT_CHILD_CARRIERS})


def _normalize_native_layout_nodes(
    rows: list[dict[str, Any]],
    fields_by_name: dict[str, dict[str, Any]],
    *,
    layout_type: str,
    model: str = "",
    form_subviews: dict[str, Any] | None = None,
    container_status: list[dict[str, Any]],
    widget_status: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
    path: str = "native",
    container_ids: set[str] | None = None,
    root_level: bool = True,
) -> list[dict[str, Any]]:
    used_container_ids = container_ids if container_ids is not None else set()
    out: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        node_path = f"{path}.{index}"
        node_type = _text(row.get("type") or row.get("kind"), "group").lower()
        node = _copy_native_layout_node(row, node_type)
        alias_pairs = (
            ("field_info", "fieldInfo"),
            ("attrs", "attributes"),
            ("field_size", "fieldSize"),
            ("source_authority", "sourceAuthority"),
            ("form_structure", "formStructure"),
            ("form_structure_role", "formStructureRole"),
            ("button_type", "buttonType"),
            ("container_id", "containerId"),
            ("container_type", "containerType"),
            ("widget_id", "widgetId"),
            ("source_authority", "sourceAuthority"),
        )
        for alias, canonical in alias_pairs:
            if alias in node and canonical not in node:
                node[canonical] = deepcopy(node.get(alias))
        for alias, canonical in (
            ("native_locator", "nativeLocator"),
            ("occurrence_index", "occurrenceIndex"),
            ("source_position", "sourcePosition"),
        ):
            if alias in node and canonical not in node:
                node[canonical] = deepcopy(node.get(alias))
        node["type"] = node_type
        native_attributes = _dict(node.get("attributes") or node.get("attrs"))
        node_name = _text(node.get("name") or node.get("field") or native_attributes.get("name"))
        if node_name:
            node["name"] = node_name
        for alias in (
            "kind", "field", "native_locator", "occurrence_index", "source_position",
            *(pair[0] for pair in alias_pairs),
        ):
            node.pop(alias, None)
        label = _text(node.get("string") or node.get("label") or node.get("title"))
        if label:
            node["string"] = label
            node["label"] = label
        invisible = _apply_contextual_invisible_modifier(node, context or {})
        if invisible is not None:
            node["invisible"] = invisible
        if node_type == "field":
            field = _dict(fields_by_name.get(node_name)) if node_name else {}
            for key in ("readonly", "required", "invisible", "column_invisible"):
                if key in field and key not in node:
                    node[key] = deepcopy(field.get(key))
            assert_field_body_usage(field, node_path, hidden=statically_hidden(node), occurrence=node)
            normalized = _native_field_node(node, field, layout_type=layout_type)
            if node_name:
                subview = _dict((form_subviews or {}).get(node_name))
                if subview:
                    field_info = _dict(normalized.get("fieldInfo"))
                    field_info["subview"] = _compile_native_subview_domain_expressions(subview)
                    normalized["fieldInfo"] = field_info
            widget_source = _field_source_with_node_info(normalized, field, fallback_name=node_name or _text(field.get("name")))
            widget = _field_widget(widget_source, layout_type=layout_type)
            container_id = widget["widgetId"]
            if container_id in used_container_ids:
                raise ValueError("native form field container identity is duplicated")
            used_container_ids.add(container_id)
            normalized["containerId"] = container_id
            # A native field occurrence is a layout node, not a formal
            # container registry member. Its type remains authoritative.
            normalized.pop("containerType", None)
            normalized["children"] = []
            # A field nested below a container is carried by that parent's
            # widgetList.  A parser/governance producer may, however, emit a
            # field at the form root.  Such an occurrence has no parent to
            # carry its descriptor, so it must own the exact same strict
            # widget itself instead of leaking an ownerless occurrence into
            # the formal V2 wire.
            if root_level:
                widget["ownerContainerId"] = container_id
                normalized["widgetList"] = [widget]
            else:
                normalized["widgetList"] = []
            widget_status.append(_field_status(
                widget_source,
                widget["widgetId"],
                context=context,
                occurrence=bool(
                    _text(widget_source.get("native_locator"))
                    and _positive_int(widget_source.get("occurrence_index"), 0)
                ),
            ))
            out.append(normalized)
            continue
        if node_type == "widget":
            attributes = _dict(node.get("attributes"))
            native_widget_name = _text(attributes.get("name"))
            projected_widget_name = _text(node.get("widget") or node_name)
            if native_widget_name and any(
                candidate and candidate != native_widget_name
                for candidate in (node_name, _text(node.get("widget")))
            ):
                raise ValueError("embedded native widget name conflicts with native attributes")
            widget_name = native_widget_name or projected_widget_name
            native_locator = _text(node.get("nativeLocator"))
            occurrence_index = _positive_int(node.get("occurrenceIndex"), 0)
            resolution = _project_native_embedded_widget_contract(widget_name)
            identity_complete = bool(native_locator and occurrence_index)
            supported = (
                identity_complete
                and resolution.get("widgetStatus") == "ready"
                and bool(resolution.get("semanticType"))
            )
            projected_widget_status = "ready" if supported else "unsupported"
            semantic_type = (
                resolution.get("semanticType")
                if supported
                else _project_native_embedded_widget_contract("")["semanticType"]
            )
            unsupported_reason = (
                ""
                if supported
                else (
                    "NATIVE_VIEW_WIDGET_IDENTITY_MISSING"
                    if not identity_complete
                    else (resolution.get("reasonCode") or "NATIVE_VIEW_WIDGET_UNSUPPORTED")
                )
            )
            structural_id = f"widget.{node_path}"
            identity_seed = ".".join(
                part for part in (
                    widget_name,
                    native_locator,
                    str(occurrence_index or ""),
                ) if part
            )
            container_id = _stable_id(identity_seed, structural_id)
            if container_id in used_container_ids:
                container_id = f"{container_id}.{node_path}"
            used_container_ids.add(container_id)
            node["containerId"] = container_id
            node["containerType"] = "widget"
            node["semanticType"] = semantic_type
            component_config: dict[str, Any] = {
                "nativeWidget": widget_name,
                "widgetStatus": projected_widget_status,
                "identityComplete": identity_complete,
            }
            if supported and resolution.get("payloadRequired") is True:
                component_config["payloadSchema"] = resolution["payloadSchema"]
            options_raw = node.get("options_raw", attributes.get("options"))
            options_resolution = _text(node.get("options_resolution")).lower()
            native_options_raw = attributes.get("options")
            if (
                native_options_raw is not None
                and node.get("options_raw") is not None
                and str(node.get("options_raw")) != str(native_options_raw)
            ):
                raise ValueError("embedded native widget options conflict with native attributes")
            if options_raw is not None or "options" in node:
                if options_resolution not in {"parsed", "unsupported"}:
                    options_resolution = "unsupported"
                component_config["optionsRaw"] = deepcopy(options_raw)
                component_config["optionsResolution"] = options_resolution
                if "options" in node:
                    component_config["options"] = deepcopy(node.get("options"))
            else:
                component_config["optionsResolution"] = "none"
            if not supported:
                component_config["reasonCode"] = unsupported_reason
            node["componentConfig"] = component_config
            node.setdefault("span", 24)
            node.pop("options_raw", None)
            node.pop("options_resolution", None)
            node.setdefault("title", label)
            node.setdefault("label", label)
            node.setdefault("sourceAuthority", {
                "kind": "native_view",
                "projectionOnly": True,
                "noBusinessFactAuthority": True,
            })
            container_status.append({
                "containerId": container_id,
                "visible": not bool(invisible),
                "disabled": not supported,
                **({"reasonCode": unsupported_reason} if unsupported_reason else {}),
            })
            out.append(node)
            continue
        # Stable container identity is structural metadata, never display copy.
        # A label-only native group keeps its caption in string/label/title and
        # takes its identity from its structural position instead.
        container_id = _text(node.get("containerId") or node.get("container_id") or node_name)
        structural_id = f"{node_type}.{node_path}"
        container_id = _stable_id(container_id, structural_id) if container_id else structural_id
        if not _FORMAL_CONTAINER_ID.match(container_id):
            container_id = structural_id
        if container_id in used_container_ids:
            container_id = f"{container_id}.{node_path}"
        used_container_ids.add(container_id)
        node["containerId"] = container_id
        node["containerType"] = _formal_container_type(node_type)
        # Anonymous native containers intentionally keep an empty title.
        node.setdefault("title", label)
        node.setdefault("label", label)
        container_status.append({"containerId": container_id, "visible": not bool(invisible), "disabled": False})
        child_carriers: list[tuple[str, list[Any]]] = []
        for key in _NATIVE_LAYOUT_CHILD_CARRIERS:
            if key in row and not isinstance(row.get(key), list):
                raise ValueError(f"native layout node {node_path}.{key} must be an array")
            child_rows = row.get(key) or []
            if child_rows:
                child_carriers.append((key, child_rows))
        if len(child_carriers) > 1:
            carriers = ",".join(key for key, _rows in child_carriers)
            raise ValueError(
                f"native layout node {node_path} has ambiguous parallel child carriers: {carriers}"
            )
        source_key, source_children = child_carriers[0] if child_carriers else ("children", [])
        if any(not isinstance(item, dict) for item in source_children):
            raise ValueError(f"native layout node {node_path}.{source_key} must contain objects")
        node["children"] = _normalize_native_layout_nodes(
            source_children,
            fields_by_name,
            layout_type=layout_type,
            model=model,
            form_subviews=form_subviews,
            container_status=container_status,
            widget_status=widget_status,
            context=context,
            path=f"{node_path}.{source_key}",
            container_ids=used_container_ids,
            root_level=False,
        )
        _project_legacy_native_alert(node)
        for legacy_key in ("pages", "tabs", "nodes", "items"):
            node.pop(legacy_key, None)
        direct_widgets = _direct_field_widgets_from_nodes(
            _list(node.get("children")), fields_by_name, layout_type=layout_type,
        )
        if direct_widgets:
            child_by_widget_id = {
                _text(child.get("widgetId")): child
                for child in _list(node.get("children"))
                if isinstance(child, dict) and _text(child.get("widgetId"))
            }
            normalized_direct_widgets: list[dict[str, Any]] = []
            for widget in direct_widgets:
                owner = child_by_widget_id.get(_text(widget.get("widgetId")))
                if not owner:
                    raise ValueError(
                        f"native layout widget {_text(widget.get('widgetId'))} has no direct owner"
                    )
                widget["ownerContainerId"] = _text(owner.get("containerId"))
                for source_name in (
                    "nativeLocator", "occurrenceIndex", "sourcePosition", "formStructureRole",
                ):
                    if source_name in owner:
                        widget[source_name] = deepcopy(owner.get(source_name))
                normalized_direct_widgets.append(widget)
            node["widgetList"] = normalized_direct_widgets
        elif not isinstance(node.get("widgetList"), list):
            node["widgetList"] = []
        node.pop("_relationActiveActions", None)
        out.append(node)
    return out


def _walk_native_nodes(nodes: list[dict[str, Any]]):
    for node in nodes:
        if not isinstance(node, dict):
            continue
        yield node
        for key in ("children", "pages", "tabs", "nodes", "items"):
            child_rows = node.get(key)
            if isinstance(child_rows, list):
                yield from _walk_native_nodes([item for item in child_rows if isinstance(item, dict)])




def _apply_form_structure_roles_to_tree(
    container_tree: list[dict[str, Any]],
    structure_contract: dict[str, Any],
) -> None:
    """Annotate native nodes without changing their structure or membership.

    An explicitly anchored native group may bind itself to an existing
    form-structure group through ``data-sc-form-structure-group``.  When every
    governed field below that anchor belongs to the declared group, carry the
    same identity onto the container so the existing native-section renderer
    can consume the authoritative title.  Anchors without that association and
    unanchored layout groups deliberately remain layout-only.
    """
    field_roles = _dict(structure_contract.get("fieldRoles") or structure_contract.get("field_roles"))
    if not field_roles:
        return

    def apply(node: dict[str, Any]) -> set[tuple[str, str, str]]:
        node_type = _text(node.get("type") or node.get("kind") or node.get("containerType")).lower()
        identities: set[tuple[str, str, str]] = set()
        if node_type == "field":
            field_name = _text(node.get("name") or node.get("field") or node.get("fieldCode"))
            role = _dict(field_roles.get(field_name))
            if role:
                node["formStructureRole"] = deepcopy(role)
                identity = (
                    _text(role.get("role")),
                    _text(role.get("slot")),
                    _text(role.get("group")),
                )
                if all(identity):
                    identities.add(identity)
                for widget in _list(node.get("widgetList")):
                    if isinstance(widget, dict):
                        widget["formStructureRole"] = deepcopy(role)
        for key in ("children", "pages", "tabs", "nodes", "items"):
            for child in _list(node.get(key)):
                if isinstance(child, dict):
                    identities.update(apply(child))
        attributes = _dict(node.get("attributes") or node.get("attrs"))
        explicit_anchor = _text(attributes.get("data-sc-anchor"))
        declared_group = _text(attributes.get("data-sc-form-structure-group"))
        if node_type == "group" and explicit_anchor and declared_group and len(identities) == 1:
            role_name, slot_name, group_name = next(iter(identities))
            if declared_group in {slot_name, group_name}:
                node["formStructureRole"] = {
                    "role": role_name,
                    "slot": slot_name,
                    "group": group_name,
                }
        return identities

    for row in container_tree:
        if isinstance(row, dict):
            apply(row)


def _project_form_structure_to_layout(
    structure_contract: dict[str, Any],
    container_tree: list[dict[str, Any]],
    available_fields: set[str],
) -> dict[str, Any]:
    """Bind the semantic structure to fields owned by the final native tree."""
    projected_fields: set[str] = set()
    native_field_labels: dict[str, set[str]] = {}
    native_widget_labels: dict[str, set[str]] = {}

    def collect(nodes: Any) -> None:
        for node in _list(nodes):
            if not isinstance(node, dict):
                continue
            if _text(node.get("type") or node.get("containerType")).lower() == "field":
                field_name = _text(node.get("name") or node.get("fieldCode"))
                if field_name:
                    projected_fields.add(field_name)
                    label = _text(
                        node.get("string")
                        or node.get("label")
                        or _dict(node.get("fieldInfo")).get("label")
                    )
                    if label:
                        native_field_labels.setdefault(field_name, set()).add(label)
            for widget in _list(node.get("widgetList")):
                if not isinstance(widget, dict):
                    continue
                field_name = _text(widget.get("fieldCode") or widget.get("name"))
                label = _text(widget.get("label"))
                if field_name and label:
                    native_widget_labels.setdefault(field_name, set()).add(label)
            collect(node.get("children"))

    collect(container_tree)
    out = deepcopy(structure_contract)

    def project_refs(value: Any, path: str) -> list[str]:
        refs: list[str] = []
        for raw in _list(value):
            field_name = _text(raw)
            if not field_name or field_name not in available_fields:
                raise ValueError(f"{path} references unknown field: {field_name or '<empty>'}")
            if field_name in projected_fields and field_name not in refs:
                refs.append(field_name)
        return refs

    for slot_index, slot in enumerate(_list(out.get("slots"))):
        if not isinstance(slot, dict):
            continue
        slot["fieldRefs"] = project_refs(
            slot.get("fieldRefs"), f"formStructureContract.slots[{slot_index}].fieldRefs",
        )
        for group_index, group in enumerate(_list(slot.get("groups"))):
            if not isinstance(group, dict):
                continue
            group["fieldRefs"] = project_refs(
                group.get("fieldRefs"),
                f"formStructureContract.slots[{slot_index}].groups[{group_index}].fieldRefs",
            )
    field_roles = _dict(out.get("fieldRoles"))
    out["fieldRoles"] = {
        field_name: deepcopy(role)
        for field_name, role in field_roles.items()
        if field_name in projected_fields
    }
    if _text(out.get("structureAuthority")) == "native_form_slots":
        def bind_native_labels(raw_labels: Any, field_refs: Any) -> dict[str, str]:
            labels = {
                _text(name): _text(label)
                for name, label in _dict(raw_labels).items()
                if _text(name) and _text(label)
            }
            for field_name in project_refs(field_refs, "formStructureContract.fieldLabels"):
                candidates = native_widget_labels.get(field_name) or native_field_labels.get(field_name, set())
                if len(candidates) == 1:
                    labels[field_name] = next(iter(candidates))
                elif len(candidates) > 1:
                    # A name-level label cannot represent distinct native
                    # occurrences.  Leave the name-level override absent so
                    # each widget keeps its own resolved-view label.
                    labels.pop(field_name, None)
            return labels

        all_refs: list[str] = []
        for slot in _list(out.get("slots")):
            if not isinstance(slot, dict):
                continue
            for field_name in _list(slot.get("fieldRefs")):
                if _text(field_name) and _text(field_name) not in all_refs:
                    all_refs.append(_text(field_name))
            for group in _list(slot.get("groups")):
                if not isinstance(group, dict):
                    continue
                refs = _list(group.get("fieldRefs"))
                group["fieldLabels"] = bind_native_labels(group.get("fieldLabels"), refs)
                for field_name in refs:
                    if _text(field_name) and _text(field_name) not in all_refs:
                        all_refs.append(_text(field_name))
        out["fieldLabels"] = bind_native_labels(out.get("fieldLabels"), all_refs)
    return out


def _is_attachment_field_name(name: str, fields_by_name: dict[str, dict[str, Any]]) -> bool:
    if not name:
        return False
    field = _dict(fields_by_name.get(name))
    field_type = _text(field.get("type") or field.get("ttype")).lower()
    relation = _text(field.get("relation") or field.get("comodel_name") or field.get("comodel")).lower()
    return name == "attachment_ids" or (field_type == "many2many" and relation == "ir.attachment")


def _remove_attachment_field_nodes(nodes: list[dict[str, Any]], fields_by_name: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_type = _text(node.get("type") or node.get("kind")).lower()
        node_name = _text(node.get("name") or node.get("field"))
        if node_type == "field" and _is_attachment_field_name(node_name, fields_by_name):
            continue
        next_node = deepcopy(node)
        for key in ("children", "pages", "tabs", "nodes", "items", "groups", "fields"):
            child_rows = next_node.get(key)
            if isinstance(child_rows, list):
                next_node[key] = _remove_attachment_field_nodes(
                    [row for row in child_rows if isinstance(row, dict)],
                    fields_by_name,
                )
        widgets = next_node.get("widgetList")
        if isinstance(widgets, list):
            next_node["widgetList"] = [
                widget
                for widget in widgets
                if not _is_attachment_field_name(_text(_dict(widget).get("fieldCode")), fields_by_name)
            ]
        cleaned.append(next_node)
    return cleaned


def _badge_count(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, list):
        return len(value)
    if isinstance(value, tuple):
        return len(value)
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return None


def _button_badge_count_source(
    badge: dict[str, Any],
    main_data: dict[str, Any],
    fields_by_name: dict[str, dict[str, Any]],
    layout_nodes: list[dict[str, Any]],
) -> tuple[int | None, str, str]:
    field_name = _text(badge.get("count_field") or badge.get("field") or badge.get("fieldCode"))
    badge_label = _text(badge.get("label"))
    if field_name and field_name in main_data:
        return _badge_count(main_data.get(field_name)), badge_label, field_name
    short_label = badge_label or field_name
    if short_label:
        short_label = re.sub(r"管理$", "", short_label).strip() or short_label
    def _matches_candidate(candidate_name: str, candidate_label: str) -> bool:
        return bool(short_label and (short_label in candidate_label or short_label in candidate_name))
    def _walk_layout(nodes: list[dict[str, Any]]):
        for row in nodes:
            if not isinstance(row, dict):
                continue
            row_type = _text(row.get("type") or row.get("kind")).lower()
            if row_type == "field":
                candidate_name = _text(row.get("name") or row.get("field"))
                candidate_meta = _dict(row.get("fieldInfo") or row.get("field_info"))
                candidate_label = _text(
                    row.get("label")
                    or row.get("string")
                    or candidate_meta.get("label")
                    or candidate_meta.get("string")
                    or candidate_name
                )
                candidate_type = _text(candidate_meta.get("type") or candidate_meta.get("ttype") or row.get("widget")).lower()
                if candidate_name in main_data and candidate_type in {"one2many", "many2many"} and _matches_candidate(candidate_name, candidate_label):
                    return candidate_name
            for key in ("children", "pages", "tabs", "nodes", "items"):
                child_rows = row.get(key)
                if isinstance(child_rows, list):
                    candidate = _walk_layout(child_rows)
                    if candidate:
                        return candidate
        return ""
    layout_candidate = _walk_layout(layout_nodes or [])
    if layout_candidate:
        return _badge_count(main_data.get(layout_candidate)), short_label, layout_candidate
    for candidate_name, candidate_meta in fields_by_name.items():
        candidate_type = _text(candidate_meta.get("type") or candidate_meta.get("ttype")).lower()
        if candidate_type not in {"one2many", "many2many"}:
            continue
        candidate_label = _text(candidate_meta.get("string") or candidate_meta.get("label") or candidate_name)
        if short_label and (short_label in candidate_label or short_label in candidate_name):
            return _badge_count(main_data.get(candidate_name)), short_label, candidate_name
    return None, short_label, ""


def _decorate_button_display_labels(
    nodes: list[dict[str, Any]],
    main_data: dict[str, Any],
    fields_by_name: dict[str, dict[str, Any]],
    layout_nodes: list[dict[str, Any]] | None = None,
) -> None:
    root_nodes = layout_nodes or nodes
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if _text(node.get("type") or node.get("kind")).lower() == "button":
            action = _dict(node.get("action"))
            badge = _dict(action.get("badge") or node.get("badge"))
            if badge.get("kind") == "monetary":
                metadata = _dict(fields_by_name.get(_text(badge.get("field"))))
                currency_field = _text(metadata.get("currency_field") or metadata.get("currencyField"))
                if (_text(metadata.get("type") or metadata.get("ttype")) == "monetary"
                        and currency_field and currency_field in fields_by_name):
                    badge["currency_field"] = currency_field
                    badge["label"] = _text(badge.get("label") or metadata.get("string") or metadata.get("label"))
                    badge["digits"] = _list(metadata.get("digits"))
            else:
                count, resolved_label, source_field = _button_badge_count_source(badge, main_data, fields_by_name, root_nodes)
                if _text(badge.get("field")) and not _text(badge.get("count_field")):
                    badge["count_field"] = _text(badge.get("field"))
                if source_field:
                    badge["source_field"] = source_field
                if count is not None:
                    display_label = f"{count}{resolved_label or _text(node.get('displayLabel') or action.get('displayLabel') or badge.get('label'))}"
                    node["displayLabel"] = display_label
                    action["displayLabel"] = display_label
            action["badge"] = badge
            if action:
                node["action"] = action
        for key in ("children", "pages", "tabs", "nodes", "items"):
            child_rows = node.get(key)
            if isinstance(child_rows, list) and child_rows:
                _decorate_button_display_labels(child_rows, main_data, fields_by_name, root_nodes)


def _ui_contract_data_source(
    *,
    model: str,
    view_type: str,
    fields: list[dict[str, Any]],
    record_id: int = 0,
    source: dict[str, Any] | None = None,
    ui: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not model:
        return {}
    field_names = _record_data_fields(fields)
    if "id" not in field_names:
        field_names.insert(0, "id")
    extra_params = _ui_data_source_extra_params(_dict(source), _dict(ui))
    source_authority = _data_source_authority(model=model, view_type=view_type)
    if view_type == "form":
        if record_id <= 0:
            return {
                "query": "api.data",
                "intent": "api.data",
                "cachePolicy": "none",
                "consistency": "strong",
                "sourceAuthority": source_authority,
                "params": {
                    "op": "default_get",
                    "model": model,
                    "fields": field_names[:80],
                    **extra_params,
                },
            }
        return {
            "query": "api.data",
            "intent": "api.data",
            "cachePolicy": "none",
            "consistency": "strong",
            "sourceAuthority": source_authority,
            "params": {
                "op": "read",
                "model": model,
                "ids": [record_id],
                "fields": field_names[:80],
                **extra_params,
            },
        }
    if view_type not in _COLLECTION_VIEW_TYPES:
        return {}
    return {
        "query": "api.data",
        "intent": "api.data",
        "cachePolicy": "none",
        "consistency": "strong",
        "sourceAuthority": source_authority,
        "params": {
            "op": "list",
            "model": model,
            "fields": field_names[:40],
            "limit": 20,
            "offset": 0,
            "need_total": True,
            **extra_params,
        },
        "pagination": {
            "mode": "offset",
            "limit": 20,
            "offsetParam": "offset",
            "nextOffsetField": "next_offset",
            "totalField": "total",
        },
    }


def _data_source_authority(*, model: str, view_type: str) -> dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "runtime_carrier": "ui.contract.v2.dataContract.dataSource",
        "projection_only": True,
        "no_business_fact_authority": True,
        "fact_authority": "odoo.model",
        "model": model,
        "view_type": view_type,
    }


def _metadata_projection_source_authority(*, runtime_carrier: str, source_key: str) -> dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "runtime_carrier": runtime_carrier,
        "projection_only": True,
        "no_business_fact_authority": True,
        "formal_projection": True,
        "fact_authority": "source_contract_projection",
        "source_key": source_key,
    }


def _context_literal(raw: str) -> dict[str, Any] | None:
    try:
        try:
            parsed = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) and all(isinstance(key, str) for key in parsed) else None
    except (ValueError, TypeError, RecursionError):
        return None


def _context_literal_is_projected(literal: dict[str, Any], context: dict[str, Any]) -> bool:
    try:
        if not literal.keys() <= context.keys():
            return False
        return json.dumps(literal, sort_keys=True, allow_nan=False) == json.dumps(
            {key: context[key] for key in literal}, sort_keys=True, allow_nan=False,
        )
    except (ValueError, TypeError, RecursionError):
        return False


def _ui_data_source_extra_params(source: dict[str, Any], ui: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    source_meta = _dict(source.get("source_meta"))
    action = _dict(ui.get("action"))
    search = _dict(ui.get("search"))
    search_defaults = _dict(search.get("defaults"))
    for key in ("domain_raw", "domainRaw"):
        value = source.get(key) or source_meta.get(key) or ui.get(key) or action.get(key) or search_defaults.get(key)
        if _text(value):
            out["domain_raw"] = value
            break
    domain = source.get("domain") or source_meta.get("domain") or ui.get("domain") or action.get("domain")
    if isinstance(domain, list):
        out.setdefault("domain", deepcopy(domain))
    context = next((owner["context"] for owner in (source, source_meta, ui, action)
                    if isinstance(owner.get("context"), dict)), None)
    if isinstance(context, dict):
        out.setdefault("context", deepcopy(context))
    raw_contexts = [
        _text(owner.get(key))
        for key in ("context_raw", "contextRaw")
        for owner in (source, source_meta, ui, action, search_defaults)
        if _text(owner.get(key))
    ]
    native_action_context = _text(source.get("native_action_context_raw"))
    if native_action_context or raw_contexts:
        # Native context provides defaults. The request's route context is last.
        ordered = reversed(dict.fromkeys(filter(None, (*raw_contexts, native_action_context))))
        residual = []
        for raw in ordered:
            literal = _context_literal(raw)
            if literal is None:
                residual.append(raw)
            elif residual or not _context_literal_is_projected(literal, context or {}):
                # Replay a literal after a dynamic fragment to preserve overrides.
                residual.append(repr(literal))
        out["context_raw"] = (
            "{" + ", ".join(f"**({raw})" for raw in residual) + "}"
            if len(residual) > 1 else next(iter(residual), "")
        )
    order = (
        source.get("order")
        or source_meta.get("order")
        or ui.get("order")
        or action.get("order")
        or _effective_collection_view_order(ui)
        or search_defaults.get("order")
    )
    if _text(order):
        out["order"] = _text(order)
    limit = source.get("limit") or source_meta.get("limit") or ui.get("limit") or search_defaults.get("limit")
    parsed_limit = _positive_int(limit, 0)
    if parsed_limit:
        out["limit"] = parsed_limit
    return out


def _effective_collection_view_order(ui: dict[str, Any]) -> str:
    views = _dict(ui.get("views"))
    for view_key in ("tree", "list", "kanban", "calendar", "hierarchy", "activity"):
        view = _dict(views.get(view_key))
        order = _text(view.get("default_order") or view.get("order"))
        if order:
            return order
    return ""


def _align_search_contract_order(
    search_snapshot: dict[str, Any],
    order: Any,
) -> SectionProducerResult:
    effective_order = _text(order)
    search_contract = deepcopy(_dict(search_snapshot))
    patches: dict[str, dict[str, Any]] = {}
    if effective_order:
        defaults = _dict(search_contract.get("defaults"))
        defaults["order"] = effective_order
        search_contract["defaults"] = defaults
        for key in ("default_order", "default_sort"):
            if key in search_contract:
                search_contract[key] = effective_order
        patches = {"searchContract": search_contract}
    return {
        "owner": "R3",
        "paths": ("searchContract",),
        "patches": patches,
    }


def _ui_source_context(source: dict[str, Any], ui: dict[str, Any]) -> dict[str, Any]:
    transport = _ui_data_source_extra_params(source, ui)
    out = {
        key: deepcopy(value)
        for key, value in transport.items()
        if key in {"context", "domain", "order", "limit"}
    }
    if _text(transport.get("context_raw")):
        out["contextRaw"] = _text(transport.get("context_raw"))
    if _text(transport.get("domain_raw")):
        out["domainRaw"] = _text(transport.get("domain_raw"))
    form_meta = _dict(_dict(_dict(ui.get("views")).get("form")).get("meta"))
    form_view_id = _positive_int(_dict(source.get("view_ids_by_type")).get("form"), 0)
    if not form_view_id:
        form_view_id = _positive_int(_dict(form_meta.get("projection_identity")).get("source_view_id"), 0)
    if form_view_id:
        out["formViewId"] = form_view_id
    source_meta = _dict(source.get("source_meta"))
    action = _dict(ui.get("action"))
    head = _dict(ui.get("head"))
    render_profile = _text(
        source.get("effective_render_profile")
        or source.get("effectiveRenderProfile")
        or source.get("render_profile")
        or source.get("renderProfile")
        or source_meta.get("render_profile")
        or source_meta.get("renderProfile")
        or ui.get("render_profile")
        or ui.get("renderProfile")
        or head.get("render_profile")
        or head.get("renderProfile")
        or action.get("render_profile")
        or action.get("renderProfile")
    ).lower()
    if render_profile in {"read", "view"}:
        render_profile = "readonly"
    if render_profile in {"create", "edit", "readonly"}:
        out["renderProfile"] = render_profile
    context = next((owner["context"] for owner in (source, source_meta, ui, head, action)
                    if isinstance(owner.get("context"), dict)), None)
    if isinstance(context, dict):
        out.setdefault("context", deepcopy(context))
    domain = source.get("domain") or source_meta.get("domain") or ui.get("domain") or head.get("domain") or action.get("domain")
    if isinstance(domain, list):
        out.setdefault("domain", deepcopy(domain))
    return out


def _ui_contract_permission_rights(source: dict[str, Any], ui: dict[str, Any]) -> dict[str, Any]:
    form_capabilities = _dict(_dict(_dict(ui.get("views")).get("form")).get("capabilities"))
    effective_record_capabilities = _dict(form_capabilities.get("effectiveRecordCapabilities"))
    permission_sources = [
        _dict(_dict(ui.get("head")).get("permissions")),
        _dict(_dict(source.get("head")).get("permissions")),
        _dict(ui.get("permissions")),
        _dict(source.get("permissions")),
        _dict(source.get("permission_surface")),
    ]
    rights: dict[str, Any] = dict(effective_record_capabilities)
    if not rights:
        for row in permission_sources:
            resolved = resolve_permission_rights(row)
            if resolved:
                rights = dict(resolved)
                break
    view_type = _text(ui.get("view_type") or source.get("view_type") or _dict(ui.get("head")).get("view_type")).split(",")[0].strip()
    if rights and view_type:
        # Model ACL is necessary but not sufficient. Native view capabilities
        # and action-context denials are page/operation facts and must narrow the
        # same effective rights consumed by the terminal. This applies to forms
        # as well as collections: ``<form edit="false">`` is page-level readonly.
        context = _dict(_ui_source_context(source, ui).get("context"))
        views = _dict(ui.get("views"))
        if view_type in {
            "tree", "list", "kanban", "pivot", "graph", "calendar", "gantt",
            "hierarchy", "activity",
        }:
            capability_kinds = {
                view_type,
                "tree" if view_type == "list" else view_type,
                "form",
            }
        else:
            capability_kinds = {view_type}
        for operation, capability_key, context_key, context_denial_key in (
            ("create", "can_create", "create", "no_create"),
            ("write", "can_write", "edit", "no_edit"),
            ("unlink", "can_delete", "delete", "no_delete"),
        ):
            allowed = rights.get(operation) is True
            if context_key in context:
                allowed = allowed and _modifier_true(context[context_key])
            if _modifier_true(context.get(context_denial_key)):
                allowed = False
            for kind in capability_kinds:
                capabilities = _dict(
                    _dict(views.get(kind)).get("capabilities")
                )
                if capability_key in capabilities:
                    allowed = allowed and _modifier_true(
                        capabilities[capability_key]
                    )
            rights[operation] = allowed
    return rights


def _produce_collection_import_alignment(
    action_snapshot: dict[str, Any],
    effective_rights_snapshot: dict[str, Any],
) -> SectionProducerResult:
    """Remove list import when the final native creation capability is denied."""
    action_contract = deepcopy(_dict(action_snapshot))
    effective_rights = _dict(effective_rights_snapshot)
    patches: dict[str, dict[str, Any]] = {}
    if effective_rights.get("create") is not True:
        surface_policies = _dict(action_contract.get("surfacePolicies"))
        capabilities = _dict(surface_policies.get("collection_capabilities"))
        actions = capabilities.get("actions")
        if isinstance(actions, list):
            retained = [
                deepcopy(action)
                for action in actions
                if not (
                    isinstance(action, dict)
                    and _text(action.get("action")).lower() == "import"
                    and _text(action.get("scope")).lower() == "collection"
                )
            ]
            capabilities["actions"] = retained
            capabilities["enabled"] = bool(retained)
            surface_policies["collection_capabilities"] = capabilities
            patches = {
                "actionContract": {"surfacePolicies": surface_policies},
            }
    return {
        "owner": "R2",
        "paths": ("actionContract/surfacePolicies",),
        "patches": patches,
    }


def align_collection_import_with_effective_create(
    contract: dict[str, Any],
    effective_rights: dict[str, Any],
) -> None:
    """Apply collection import alignment through the narrow R2 write boundary."""
    result = _produce_collection_import_alignment(
        _dict(contract.get("actionContract")),
        effective_rights,
    )
    _apply_collection_import_alignment(contract, result)


def _apply_collection_import_alignment(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = _dict(contract.get("actionContract"))
    action_contract["surfacePolicies"] = _sync_contract_value(
        action_contract.get("surfacePolicies"),
        patch["surfacePolicies"],
    )
    contract["actionContract"] = action_contract


def _ui_contract_page_auth(source: dict[str, Any], ui: dict[str, Any], render_profile: str, view_type: str) -> str:
    rights = _ui_contract_permission_rights(source, ui)
    record_id = _positive_int(
        source.get("record_id")
        or source.get("recordId")
        or source.get("res_id")
        or source.get("resId")
        or ui.get("record_id")
        or ui.get("recordId"),
        0,
    )
    if record_id and rights.get("read") is not True:
        return "none"
    if render_profile == "create" and rights.get("create") is not True:
        return "none"
    if render_profile == "readonly":
        return "read" if rights.get("read") is True else "none"
    source_context = _ui_source_context(source, ui)
    context = _dict(source_context.get("context"))
    if (
        context.get("sc_runtime_user_management") is True
        and render_profile in {"create", "edit"}
    ):
        return "edit"
    if rights:
        return permission_auth_level(rights, fallback="read")
    if render_profile in {"create", "edit"}:
        return "edit"
    return "read" if view_type in _COLLECTION_VIEW_TYPES else "edit"


def _collection_create_entry_action_rule(
    source: dict[str, Any],
    status_snapshot: dict[str, Any],
    *,
    model: str,
    view_type: str,
) -> dict[str, Any] | None:
    """Project the producer's authorized collection 新建 action into V2.

    A collection entry's ``entryCapabilities.create`` is a presentation/entry
    restriction, not the user's creation entitlement, and it carries no target.
    The producer resolves the actual creation target (the entry's standard
    create form, or an entry-declared override such as 项目立项).  A direct
    target is authorized by the collection's own effective create capability
    already assembled into ``globalStatus.effectiveRecordCapabilities``; a
    delegated target carries the producer's authorization verdict.  This
    function publishes that verdict as one ``actionRuleList`` rule so the
    frontend shows and executes the same target; a missing or unauthorized
    declaration fails closed.
    """
    if view_type not in _COLLECTION_VIEW_TYPES:
        return None
    entry = _dict(source.get("collectionCreateEntry"))
    if not entry:
        return None
    kind = _text(entry.get("kind"), "record_create")
    target_model = _text(entry.get("model") or model)
    if kind == "action":
        authorized = entry.get("authorizationAllowed") is True
        evaluated = entry.get("entitlementEvaluated") is True
        action_id = _positive_int(entry.get("action_id"), 0)
        target: dict[str, Any] = {
            "type": "action",
            "action_id": action_id,
            "action_xmlid": _text(entry.get("action_xmlid")),
            "menu_id": _positive_int(entry.get("menu_id"), 0),
        }
        if not action_id:
            # A declared override that cannot be resolved to a real action is a
            # contract gap, never a grant.
            target = {}
    else:
        effective_capabilities = _dict(
            _dict(status_snapshot).get("globalStatus")
        ).get("effectiveRecordCapabilities")
        effective_capabilities = _dict(effective_capabilities)
        authorized = effective_capabilities.get("create") is True
        evaluated = True
        target = {"type": "record_create", "model": target_model}
    required_groups = [
        _text(item) for item in _list(entry.get("requiredGroups")) if _text(item)
    ]
    allowed = bool(authorized and evaluated and target)
    action_rule: dict[str, Any] = {
        "actionId": "action.list.create",
        "actionKey": "list.create",
        "sourceActionKey": "list.create",
        "backendIdentity": "contract_action:list.create",
        "label": _text(entry.get("label"), "新建"),
        "intent": "ui.contract",
        "target": target,
        "button": {},
        "triggerType": "click",
        "sourceWidgetId": "page.root",
        "targetIds": [],
        "dispatchMode": "server",
        "targetScope": "page",
        "refreshMode": "none",
        "sourceChannel": "platform_collection_create_entry",
        "presentationAuthority": "native_contract",
        "presentationPriority": 100,
        "allowed": allowed,
        "enabled": allowed,
        "authorizationAllowed": authorized,
        "entitlementEvaluated": evaluated,
    }
    if required_groups:
        action_rule["permissionConstraints"] = {"requiredGroups": required_groups}
    reason_code = _text(entry.get("reasonCode"))
    if reason_code:
        action_rule["reasonCode"] = reason_code
    return action_rule


def _produce_collection_create_entry_action(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    source: dict[str, Any],
    *,
    model: str,
    view_type: str,
) -> SectionProducerResult:
    action_contract = deepcopy(_dict(action_snapshot))
    action_rules = _list(action_contract.get("actionRuleList"))
    action_rule = _collection_create_entry_action_rule(
        source,
        status_snapshot,
        model=model,
        view_type=view_type,
    )
    patches: dict[str, dict[str, Any]] = {}
    if action_rule is not None:
        action_rules.append(action_rule)
        patches = {
            "actionContract": {"actionRuleList": action_rules},
        }
    return {
        "owner": "R2",
        "paths": ("actionContract/actionRuleList",),
        "patches": patches,
    }


def _apply_collection_create_entry_action(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = _dict(contract.get("actionContract"))
    action_contract["actionRuleList"] = _sync_contract_value(
        action_contract.get("actionRuleList"),
        patch["actionRuleList"],
    )


def _append_collection_create_entry_action(
    contract: dict[str, Any],
    source: dict[str, Any],
    *,
    model: str,
    view_type: str,
) -> None:
    result = _produce_collection_create_entry_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        source,
        model=model,
        view_type=view_type,
    )
    _apply_collection_create_entry_action(contract, result)


def _standard_form_save_action_rule(
    source: dict[str, Any],
    ui: dict[str, Any],
    *,
    render_profile: str,
    layout_type: str,
) -> dict[str, Any] | None:
    if layout_type != "form" or render_profile not in {"create", "edit"}:
        return None
    rights = _ui_contract_permission_rights(source, ui)
    required_right = "create" if render_profile == "create" else "write"
    if rights.get(required_right) is not True:
        return None
    form_governance = _dict(source.get("form_governance"))
    governed_primary_label = _text(form_governance.get("primary_action_label"))
    persistence_purpose = _text(form_governance.get("primary_action_purpose")) or "save"
    if not action_semantics_purpose_is_declared(
        "persistence",
        persistence_purpose,
        "record.save",
    ):
        raise ValueError(
            f"FORM_PERSISTENCE_PURPOSE_UNSUPPORTED: {persistence_purpose}"
        )
    action_id = "form.save"
    backend_identity = "contract_action:form.save"
    return {
        "actionId": action_id,
        "actionKey": action_id,
        "sourceActionKey": action_id,
        "backendIdentity": backend_identity,
        # The entry declares what saving means when it publishes form_governance.
        # Generic persistence means "save"; "save_draft" is selected only by an
        # explicit declaration or by a contract that also declares submit.
        "label": governed_primary_label or (
            "保存草稿" if persistence_purpose == "save_draft" else "保存"
        ),
        "intent": "api.data",
        "target": {"model": _text(source.get("model") or ui.get("model")), "operation": required_right},
        "actionSemantics": {
            "kind": "persistence", "purpose": persistence_purpose, "executor": "record.save",
            "origin": "platform_form_action", "operation": required_right,
        },
        "button": {},
        "triggerType": "submit",
        "sourceWidgetId": "page.root",
        "targetIds": ["page.root"],
        "dispatchMode": "serverBlocking",
        "targetScope": "page",
        "refreshMode": "partial",
        "sourceChannel": "platform_form_action",
        "presentationAuthority": "platform_contract",
        "presentationPriority": 100,
        "presentation": {"tier": "primary" if governed_primary_label else "secondary"},
        "visibleProfiles": [render_profile],
        "allowed": True,
        "enabled": True,
        "disabled": False,
        "entitlementEvaluated": True,
        "sourceTrace": [{
            "actionId": action_id,
            "sourceActionKey": action_id,
            "sourceWidgetId": "page.root",
            "sourceChannel": "platform_form_action",
            "presentationAuthority": "platform_contract",
            "requiredRight": required_right,
            "entitlementEvaluated": True,
        }],
    }


def _produce_standard_form_save_action(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    source: dict[str, Any],
    ui: dict[str, Any],
    *,
    render_profile: str,
    layout_type: str,
) -> SectionProducerResult:
    action_contract = deepcopy(_dict(action_snapshot))
    status_contract = deepcopy(_dict(status_snapshot))
    action_rule = _standard_form_save_action_rule(
        source,
        ui,
        render_profile=render_profile,
        layout_type=layout_type,
    )
    patches: dict[str, dict[str, Any]] = {}
    if action_rule is not None:
        action_contract.setdefault("actionRuleList", []).append(action_rule)
        action_contract.setdefault("dependencyGraph", {}).setdefault(
            "page.root",
            [],
        ).append("form.save")
        status_contract.setdefault("buttonStatus", []).append({
            "btnId": "btn.form.save",
            "backendIdentity": "contract_action:form.save",
            "visible": True,
            "disabled": False,
        })
        patches = {
            "actionContract": {
                "actionRuleList": action_contract["actionRuleList"],
                "dependencyGraph": action_contract["dependencyGraph"],
            },
            "statusContract": {
                "buttonStatus": status_contract["buttonStatus"],
            },
        }
    return {
        "owner": "R2",
        "paths": (
            "actionContract/actionRuleList",
            "actionContract/dependencyGraph",
            "statusContract/buttonStatus",
        ),
        "patches": patches,
    }


def _apply_standard_form_save_action(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    action_patch = result["patches"].get("actionContract")
    if action_patch:
        action_contract = _dict(contract.get("actionContract"))
        action_contract["actionRuleList"] = _sync_contract_value(
            action_contract.get("actionRuleList"),
            action_patch["actionRuleList"],
        )
        action_contract["dependencyGraph"] = _sync_contract_value(
            action_contract.get("dependencyGraph"),
            action_patch["dependencyGraph"],
        )
    status_patch = result["patches"].get("statusContract")
    if status_patch:
        status_contract = _dict(contract.get("statusContract"))
        status_contract["buttonStatus"] = _sync_contract_value(
            status_contract.get("buttonStatus"),
            status_patch["buttonStatus"],
        )


def _append_standard_form_save_action(
    contract: dict[str, Any],
    source: dict[str, Any],
    ui: dict[str, Any],
    *,
    render_profile: str,
    layout_type: str,
) -> None:
    result = _produce_standard_form_save_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        source,
        ui,
        render_profile=render_profile,
        layout_type=layout_type,
    )
    _apply_standard_form_save_action(contract, result)


def _produce_form_persistence_reconciliation(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    runtime_snapshot: dict[str, Any],
) -> SectionProducerResult:
    """Produce the R2 form persistence action reconciliation."""
    action_contract = deepcopy(_dict(action_snapshot))
    status_contract = deepcopy(_dict(status_snapshot))
    rules = [
        row for row in _list(action_contract.get("actionRuleList"))
        if isinstance(row, dict)
    ]
    save_rule = next((
        row for row in rules
        if row.get("actionId") == "form.save"
        and _dict(row.get("actionSemantics")).get("executor") == "record.save"
    ), None)
    action_patch: dict[str, Any] = {}
    status_patch: dict[str, Any] = {}
    if save_rule is not None:
        runtime_governance = _dict(
            _dict(runtime_snapshot.get("governance"))
        )
        capabilities = _dict(
            _dict(_dict(status_contract.get("globalStatus")).get(
                "effectiveRecordCapabilities"
            ))
        )
        if (
            _dict(save_rule.get("target")).get("operation") == "write"
            and capabilities.get("write") is False
        ):
            action_contract["actionRuleList"].remove(save_rule)
            dependency_graph = _dict(action_contract.get("dependencyGraph"))
            for action_ids in dependency_graph.values():
                if isinstance(action_ids, list):
                    action_ids[:] = [
                        action_id
                        for action_id in action_ids
                        if action_id != "form.save"
                    ]
            action_contract["dependencyGraph"] = dependency_graph
            status_contract["buttonStatus"] = [
                row for row in _list(status_contract.get("buttonStatus"))
                if _dict(row).get("backendIdentity") != save_rule["backendIdentity"]
                and _dict(row).get("btnId") != "btn.form.save"
            ]
            action_patch = {
                "actionRuleList": action_contract["actionRuleList"],
                "dependencyGraph": dependency_graph,
            }
            status_patch = {
                "buttonStatus": status_contract["buttonStatus"],
            }
        else:
            form_governance = _dict(runtime_governance.get("form_governance"))
            declared_purpose = _text(
                form_governance.get("primary_action_purpose")
            )
            declared_label = _text(form_governance.get("primary_action_label"))
            if declared_purpose and not action_semantics_purpose_is_declared(
                "persistence",
                declared_purpose,
                "record.save",
            ):
                raise ValueError(
                    f"FORM_PERSISTENCE_PURPOSE_UNSUPPORTED: {declared_purpose}"
                )
            purpose = declared_purpose or "save"
            semantics = dict(_dict(save_rule.get("actionSemantics")))
            semantics.update({
                "kind": "persistence",
                "purpose": purpose,
                "executor": "record.save",
                "origin": "platform_form_action",
            })
            save_rule["actionSemantics"] = semantics
            if not declared_label:
                save_rule["label"] = (
                    "保存草稿" if purpose == "save_draft" else "保存"
                )
            action_patch = {
                "actionRuleList": action_contract["actionRuleList"],
            }
    patches: dict[str, dict[str, Any]] = {}
    if action_patch:
        patches["actionContract"] = action_patch
    if status_patch:
        patches["statusContract"] = status_patch
    return {
        "owner": "R2",
        "paths": (
            "actionContract/actionRuleList",
            "actionContract/dependencyGraph",
            "statusContract/buttonStatus",
        ),
        "patches": patches,
    }


def _produce_onchange_action_rules(
    action_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
) -> SectionProducerResult:
    action_contract = deepcopy(_dict(action_snapshot))
    append_onchange_rules(action_contract, _dict(source_snapshot))
    patches: dict[str, dict[str, Any]] = {}
    if action_contract:
        patches = {
            "actionContract": {
                "actionRuleList": action_contract.get("actionRuleList", []),
                "dependencyGraph": action_contract.get("dependencyGraph", {}),
            },
        }
    return {
        "owner": "R2",
        "paths": (
            "actionContract/actionRuleList",
            "actionContract/dependencyGraph",
        ),
        "patches": patches,
    }


def _apply_onchange_action_rules(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = _dict(contract.get("actionContract"))
    action_contract["actionRuleList"] = _sync_contract_value(
        action_contract.get("actionRuleList"),
        patch["actionRuleList"],
    )
    action_contract["dependencyGraph"] = _sync_contract_value(
        action_contract.get("dependencyGraph"),
        patch["dependencyGraph"],
    )


def _produce_button_display_labels(
    layout_snapshot: dict[str, Any],
    main_data_snapshot: dict[str, Any],
    fields_by_name_snapshot: dict[str, dict[str, Any]],
) -> SectionProducerResult:
    layout_contract = deepcopy(_dict(layout_snapshot))
    nodes = _list(layout_contract.get("containerTree"))
    _decorate_button_display_labels(
        nodes,
        deepcopy(_dict(main_data_snapshot)),
        deepcopy(_dict(fields_by_name_snapshot)),
    )
    layout_contract["containerTree"] = nodes
    return {
        "owner": "C1",
        "paths": ("layoutContract/containerTree",),
        "patches": {"layoutContract": layout_contract},
    }


def _apply_form_persistence_reconciliation(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    action_patch = result["patches"].get("actionContract")
    if action_patch:
        action_contract = _dict(contract.get("actionContract"))
        if "actionRuleList" in action_patch:
            action_contract["actionRuleList"] = _sync_contract_value(
                action_contract.get("actionRuleList"),
                action_patch["actionRuleList"],
            )
        if "dependencyGraph" in action_patch:
            action_contract["dependencyGraph"] = _sync_contract_value(
                action_contract.get("dependencyGraph"),
                action_patch["dependencyGraph"],
            )
    status_patch = result["patches"].get("statusContract")
    if status_patch:
        status_contract = _dict(contract.get("statusContract"))
        status_contract["buttonStatus"] = _sync_contract_value(
            status_contract.get("buttonStatus"),
            status_patch["buttonStatus"],
        )


def reconcile_form_persistence_action(contract: dict[str, Any]) -> dict[str, Any]:
    """Keep ordinary save and draft-before-submit meanings globally consistent.

    The platform persistence action always targets record create/write. Its
    business meaning is:

    - ``save_draft`` only when the owning form declaration explicitly
      selects that purpose;
    - ``save`` for every other persisted form.

    An explicit ``form_governance.primary_action_purpose`` remains authoritative.
    The label follows that purpose only when the form owner did not declare one.
    """
    result = _produce_form_persistence_reconciliation(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("runtimeContract")),
    )
    _apply_form_persistence_reconciliation(contract, result)
    return contract


def _default_values_from_context(context: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in context.items():
        if not isinstance(key, str) or not key.startswith("default_"):
            continue
        field_name = _stable_id(key[len("default_") :], "")
        if field_name:
            out[field_name] = deepcopy(value)
    return out


def _project_default_relation_values(
    defaults: dict[str, Any],
    *,
    fields_by_name: dict[str, dict[str, Any]],
    model: str,
    fact_env,
) -> dict[str, Any]:
    """Publish authoritative display labels for default Many2one values.

    Action context carries ``default_<field>=<id>`` while Contract V2 relation
    values require the same ``[id, label]`` pair returned by ``default_get``.
    The fact owner resolves the label at projection time; the frontend must not
    query or infer it from a naked database id.
    """

    projected = deepcopy(defaults)
    if fact_env is None or not model:
        return projected
    for field_name, value in list(projected.items()):
        descriptor = _dict(fields_by_name.get(field_name))
        if _text(descriptor.get("type") or descriptor.get("fieldType")).lower() != "many2one":
            continue
        comodel = _text(
            descriptor.get("relation")
            or descriptor.get("comodel")
            or descriptor.get("comodelName")
        )
        if not comodel:
            continue
        if isinstance(value, (list, tuple)) or isinstance(value, bool):
            continue
        record_id = _positive_int(value, 0)
        if record_id <= 0:
            continue
        try:
            record = fact_env[comodel].browse(record_id).exists()
            display_name = _text(getattr(record, "display_name", ""))
        except Exception:
            display_name = ""
        if display_name:
            projected[field_name] = [record_id, display_name]
    return projected


def _record_data_fields(fields: list[dict[str, Any]]) -> list[str]:
    out: list[str] = []
    technical_prefixes = ("access_", "activity_", "message_", "website_")
    technical_fields = {"active", "create_date", "create_uid", "display_name", "write_date", "write_uid"}
    for field in fields:
        name = _stable_id(field.get("name"), "")
        if not name or name == "id" or name.startswith("__"):
            continue
        if name in technical_fields or any(name.startswith(prefix) for prefix in technical_prefixes):
            continue
        if name not in out:
            out.append(name)
    return out or ["display_name"]


def _positive_int(value: Any, fallback: int = 0) -> int:
    try:
        parsed = int(value)
        if parsed > 0:
            return parsed
    except Exception:
        pass
    return fallback


def _modifier_true(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, dict):
        return value.get("kind") == "static" and value.get("value") is True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return False


def _field_modifier_constraint(field: dict[str, Any], key: str) -> tuple[bool, Any]:
    modifiers = _dict(field.get("modifiers"))
    attributes = _dict(field.get("attributes"))
    attribute_modifiers = _dict(attributes.get("modifiers"))
    for source in (modifiers, attribute_modifiers, field, attributes):
        if key in source:
            return True, source.get(key)
    return False, None


def _field_modifier_verdict(field: dict[str, Any], key: str, record: dict[str, Any]) -> tuple[bool, bool | None]:
    present, value = _field_modifier_constraint(field, key)
    if not present:
        return False, False
    return True, _evaluate_action_modifier(value, record, strict=True)


def _contextual_modifier_true(value: Any, context: dict[str, Any]) -> bool | None:
    if value is True:
        return True
    if value is False or value is None:
        return False if value is False else None
    if not isinstance(value, str):
        return None
    expr = value.strip()
    if not expr:
        return None
    static = expr.lower()
    if static in {"1", "true", "yes"}:
        return True
    if static in {"0", "false", "no"}:
        return False
    match = re.fullmatch(
        r"context\.get\(\s*['\"]([A-Za-z_][A-Za-z0-9_]*)['\"]\s*\)\s*(==|!=)\s*['\"]([^'\"]*)['\"]",
        expr,
    )
    if not match:
        return None
    key, operator, expected = match.groups()
    actual = context.get(key)
    if operator == "==":
        return str(actual or "") == expected
    return str(actual or "") != expected


def _apply_contextual_invisible_modifier(node: dict[str, Any], context: dict[str, Any]) -> bool | None:
    attributes = _dict(node.get("attributes"))
    attribute_modifiers = _dict(attributes.get("modifiers"))
    modifiers = _dict(node.get("modifiers"))
    # Compiled expressions retain their declaration and bind context at final
    # evaluation. Legacy raw-string folding must not overwrite that AST.
    if any(isinstance(item, dict) for item in (node.get("invisible"),
            modifiers.get("invisible"), attribute_modifiers.get("invisible"))):
        return None
    candidates = [
        node.get("invisible"),
        attributes.get("invisible"),
        attribute_modifiers.get("invisible"),
        modifiers.get("invisible"),
    ]
    resolved: bool | None = None
    for candidate in candidates:
        resolved = _contextual_modifier_true(candidate, context)
        if resolved is not None:
            break
    if resolved is None:
        return None
    node["invisible"] = resolved
    if attributes:
        attributes["invisible"] = resolved
        if attribute_modifiers:
            attribute_modifiers["invisible"] = resolved
            attributes["modifiers"] = attribute_modifiers
        node["attributes"] = attributes
    if modifiers:
        modifiers["invisible"] = resolved
        node["modifiers"] = modifiers
    return resolved


def _field_status(
    field: dict[str, Any],
    widget_id: str,
    *,
    context: dict[str, Any] | None = None,
    occurrence: bool = False,
) -> dict[str, Any]:
    field_info = _dict(field.get("fieldInfo"))
    component_config = _dict(field.get("componentConfig"))
    field_type = _text(
        field.get("type")
        or field.get("ttype")
        or field_info.get("type")
        or field_info.get("ttype")
        or component_config.get("fieldType")
    ).lower()
    readonly_properties = field_type == "properties"
    if not occurrence:
        invisible_value = _field_modifier_constraint(field, "invisible")[1]
        column_invisible_value = _field_modifier_constraint(field, "column_invisible")[1]
        contextual_invisible = _contextual_modifier_true(invisible_value, context or {})
        contextual_column_invisible = _contextual_modifier_true(column_invisible_value, context or {})
        invisible = _modifier_true(invisible_value) if contextual_invisible is None else contextual_invisible
        column_invisible = (
            _modifier_true(column_invisible_value)
            if contextual_column_invisible is None
            else contextual_column_invisible
        )
        readonly = readonly_properties or _modifier_true(_field_modifier_constraint(field, "readonly")[1])
        required = _modifier_true(_field_modifier_constraint(field, "required")[1])
        return {
            "widgetId": widget_id,
            "visible": not invisible and not column_invisible,
            "readonly": readonly,
            "required": required,
            "disabled": False,
            "auth": "read" if readonly else "edit",
        }
    record = context or {}
    _, invisible = _field_modifier_verdict(field, "invisible", record)
    _, column_invisible = _field_modifier_verdict(field, "column_invisible", record)
    _, readonly = _field_modifier_verdict(field, "readonly", record)
    _, required = _field_modifier_verdict(field, "required", record)
    unresolved = any(value is None for value in (invisible, column_invisible, readonly, required))
    visible = invisible is False and column_invisible is False
    readonly_value = readonly_properties or readonly is not False
    required_value = required is not False
    return {
        "widgetId": widget_id,
        "visible": visible,
        "readonly": readonly_value,
        "required": required_value,
        "disabled": unresolved,
        "auth": "none" if not visible else "read" if readonly_value or unresolved else "edit",
        **({"reasonCode": "NATIVE_MODIFIER_UNRESOLVED"} if unresolved else {}),
    }


def _produce_appended_actions(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    rows: Any,
    *,
    source_widget_id: str,
) -> SectionProducerResult:
    action_contract = deepcopy(_dict(action_snapshot))
    action_contract.setdefault("actionRuleList", [])
    action_contract.setdefault("dependencyGraph", {})
    status_contract = deepcopy(_dict(status_snapshot))
    status_contract.setdefault("buttonStatus", [])
    contract = {
        "actionContract": action_contract,
        "statusContract": status_contract,
    }
    changed = False
    for row in _list(rows):
        if not isinstance(row, dict):
            continue
        source_key = _stable_id(row.get("key") or row.get("intent"), "action")
        key = source_key
        existing_action_ids = {
            _text(item.get("actionId"))
            for item in _list(_dict(contract.get("actionContract")).get("actionRuleList"))
            if isinstance(item, dict)
        }
        suffix = 2
        while f"action.{key}" in existing_action_ids:
            key = f"{source_key}.{suffix}"
            suffix += 1
        action_id = f"action.{key}"
        label = _text(row.get("label") or row.get("name") or row.get("title"), source_key)
        intent = _text(row.get("intent"), "ui.contract")
        source_id = _text(row.get("sourceWidgetId") or row.get("source_widget_id"), source_widget_id)
        allowed = row.get("allowed") is not False
        enabled = row.get("enabled") is not False
        disabled = row.get("disabled") is True or not allowed or not enabled
        authorization_hidden = row.get("authorization_allowed") is False
        reason_code = (
            "ACTION_NOT_AUTHORIZED"
            if authorization_hidden
            else _text(row.get("reason_code") or row.get("reasonCode"), "ACTION_NOT_ALLOWED")
        )
        reason_message = _text(
            row.get("reason_message")
            or row.get("reasonMessage")
            or row.get("blocked_message")
            or row.get("blockedMessage")
        )
        reason_payload = {
            "reasonCode": reason_code,
            **({"reasonMessage": reason_message} if reason_message else {}),
        }
        native_identity = deepcopy(_dict(
            row.get("native_identity") or row.get("nativeIdentity")
        ))
        action_rule = {
                "actionId": action_id,
                "actionKey": key,
                "sourceActionKey": source_key,
                "label": label,
                "intent": intent,
                "target": deepcopy(_dict(row.get("target"))),
                "button": deepcopy(_dict(row.get("button"))),
                "triggerType": normalize_trigger_type(row.get("trigger") or row.get("display_mode")),
                "sourceWidgetId": source_id,
                "targetIds": [],
                "dispatchMode": "server",
                "executionScope": _text(row.get("execution_scope"), "record"),
                "targetScope": normalize_target_scope(row.get("target_scope") or row.get("level")),
                "refreshMode": "partial",
                "sourceChannel": _text(row.get("source_channel"), "contract_action"),
                "presentationAuthority": _text(row.get("presentation_authority"), "native_contract"),
                "presentationPriority": _positive_int(row.get("presentation_priority"), 100),
                "sourceTrace": [{
                "actionId": action_id,
                "sourceActionKey": source_key,
                "sourceWidgetId": source_id,
                    "label": label,
                    "sourceChannel": _text(row.get("source_channel"), "contract_action"),
                    "presentationAuthority": _text(row.get("presentation_authority"), "native_contract"),
                    "businessAvailable": row.get("business_available"),
                    "authorizationAllowed": row.get("authorization_allowed"),
                    "entitlementEvaluated": bool(row.get("entitlement_evaluated")),
                }],
            }
        selection = _text(row.get("selection")).lower()
        if selection and selection not in {"none", "single", "multi"}:
            raise ValueError("ACTION_SELECTION_SCOPE_INVALID")
        if selection:
            action_rule["selection"] = selection
        if native_identity:
            action_rule["nativeIdentity"] = native_identity
        if disabled or authorization_hidden:
            action_rule.update(reason_payload)
        # Native visibility/safety remains declarative.  Preserve it so the
        # product renderer can evaluate the same Odoo view conditions against
        # current form data instead of inventing action-specific branches.
        for source_key, target_key in (
            ("visible", "visible"),
            ("modifiers", "modifiers"),
            ("invisible", "invisible"),
            ("visible_profiles", "visibleProfiles"),
            ("presentation", "presentation"),
            ("action_safety", "actionSafety"),
            ("refresh_policy", "refreshPolicy"),
            ("allowed", "allowed"),
            ("enabled", "enabled"),
            ("disabled", "disabled"),
            ("permission_constraints", "permissionConstraints"),
            ("entitlement_evaluated", "entitlementEvaluated"),
            ("authorization_allowed", "authorizationAllowed"),
            ("business_available", "businessAvailable"),
        ):
            if row.get(source_key) is not None:
                action_rule[target_key] = deepcopy(row.get(source_key))
        # A runtime-declared purpose goes through the same single authority as a
        # policy declaration.  Copying the declaration verbatim would let this
        # channel publish a `(kind, purpose, executor)` combination every
        # terminal drops, looking declared while nothing can read it.
        declared_semantics = declared_action_semantics(row.get("action_semantics"))
        if declared_semantics is not None:
            action_rule["actionSemantics"] = declared_semantics
        _bind_declared_action_input_contract(action_rule, _declared_action_input_contract(row))
        contract["actionContract"]["actionRuleList"].append(action_rule)
        contract["actionContract"]["dependencyGraph"].setdefault(source_id, []).append(action_id)
        contract["statusContract"]["buttonStatus"].append({
            "btnId": f"btn.{key}",
            # Visibility and executability are independent only when the
            # action authority explicitly declares that visibility. Unknown
            # permission remains fail-closed.
            "visible": (
                not authorization_hidden
                and row.get("visible") is not False
                and (allowed or row.get("visible") is True)
            ),
            "disabled": disabled,
            **(reason_payload if disabled or authorization_hidden else {}),
        })
        changed = True
    return {
        "owner": "R2",
        "paths": (
            "actionContract/actionRuleList",
            "actionContract/dependencyGraph",
            "statusContract/buttonStatus",
        ),
        "patches": (
            {
                "actionContract": {
                    "actionRuleList": action_contract["actionRuleList"],
                    "dependencyGraph": action_contract["dependencyGraph"],
                },
                "statusContract": {
                    "buttonStatus": status_contract["buttonStatus"],
                },
            }
            if changed
            else {}
        ),
    }


def _apply_appended_actions(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    action_patch = result["patches"].get("actionContract")
    if action_patch:
        action_contract = contract.get("actionContract")
        if not isinstance(action_contract, dict):
            action_contract = {}
            contract["actionContract"] = action_contract
        action_contract["actionRuleList"] = _sync_contract_value(
            action_contract.get("actionRuleList"),
            action_patch["actionRuleList"],
        )
        action_contract["dependencyGraph"] = _sync_contract_value(
            action_contract.get("dependencyGraph"),
            action_patch["dependencyGraph"],
        )
    status_patch = result["patches"].get("statusContract")
    if status_patch:
        status_contract = contract.get("statusContract")
        if isinstance(status_contract, dict):
            status_contract["buttonStatus"] = _sync_contract_value(
                status_contract.get("buttonStatus"),
                status_patch["buttonStatus"],
            )


def _append_actions(contract: dict[str, Any], rows: Any, *, source_widget_id: str) -> None:
    result = _produce_appended_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        rows,
        source_widget_id=source_widget_id,
    )
    _apply_appended_actions(contract, result)


def project_print_actions(contract: dict[str, Any], reports) -> None:
    """Local printing consumes the rendered form. Only documents require a report."""
    rows = []
    if _dict(contract.get("pageInfo")).get("viewType") == "form":
        rows.append({
            "key": "form.print", "label": "打印当前表单", "intent": "window.print",
            "backend_identity": "contract_action:form.print", "source_channel": "platform_form_action",
            "execution_scope": "context", "selection": "none", "dispatch_mode": "local",
            "visible_profiles": ["create", "edit", "readonly"], "presentation": {"tier": "secondary"},
        })
    rows.extend(reports)
    for row in rows:
        _append_actions(contract, [{
            **row, "allowed": True, "enabled": True, "disabled": False,
            "authorization_allowed": True, "entitlement_evaluated": True,
        }], source_widget_id="page.header")
        rule = contract["actionContract"]["actionRuleList"][-1]
        rule.update(backendIdentity=row["backend_identity"], refreshMode="none",
                    dispatchMode=row.get("dispatch_mode", "server"))
        contract["statusContract"]["buttonStatus"][-1]["backendIdentity"] = row["backend_identity"]


def project_runtime_business_actions(contract: dict[str, Any], *, work_item: bool = False) -> dict[str, Any]:
    """Promote extension business actions into the canonical V2 action authority."""
    runtime = _dict(contract.get("runtimeContract"))
    business_actions = _list(runtime.get("businessActions"))
    if not business_actions:
        return reconcile_form_persistence_action(contract)

    existing_runtime_keys = {
        _text(trace.get("sourceActionKey") or trace.get("actionKey"))
        for rule in _list(_dict(contract.get("actionContract")).get("actionRuleList"))
        if isinstance(rule, dict)
        for trace in _list(rule.get("sourceTrace"))
        if isinstance(trace, dict) and _text(trace.get("sourceChannel")) == "runtime_business_action"
    }
    normalized = normalize_runtime_business_actions(
        business_actions,
        existing_keys=existing_runtime_keys,
    )

    if normalized:
        existing_rules = [
            row
            for row in _list(_dict(contract.get("actionContract")).get("actionRuleList"))
            if isinstance(row, dict)
        ]
        projected: list[dict[str, Any]] = []
        for runtime_action in normalized:
            runtime_button = _dict(runtime_action.get("button"))
            runtime_name = _text(runtime_button.get("name") or runtime_button.get("method"))
            runtime_type = _text(
                runtime_button.get("type") or runtime_button.get("buttonType"),
                "object",
            ).lower()
            native_occurrences = [
                row
                for row in existing_rules
                if runtime_name
                and _text(_dict(row.get("button")).get("name") or _dict(row.get("button")).get("method")) == runtime_name
                and _text(
                    _dict(row.get("button")).get("type") or _dict(row.get("button")).get("buttonType"),
                    "object",
                ).lower() == runtime_type
                and _dict(row.get("nativeIdentity") or row.get("native_identity")).get("authoritative") is True
                and _text(
                    _dict(row.get("nativeIdentity") or row.get("native_identity")).get("nativeLocator")
                    or _dict(row.get("nativeIdentity") or row.get("native_identity")).get("native_locator")
                )
            ]
            if native_occurrences and not _dict(
                runtime_action.get("nativeIdentity") or runtime_action.get("native_identity")
            ):
                projected.extend({
                    **deepcopy(runtime_action),
                    "native_identity": deepcopy(
                        _dict(native_rule.get("nativeIdentity") or native_rule.get("native_identity"))
                    ),
                } for native_rule in native_occurrences)
            else:
                projected.append(runtime_action)
            work_item_key = _text(runtime_action.get("work_item_action_key"))
            if work_item and work_item_key:
                projected.append({
                    **deepcopy(runtime_action),
                    "key": work_item_key,
                    "source_channel": "assigned_work_item_action",
                    "source_widget_id": "page.header",
                })
        _append_actions(contract, projected, source_widget_id="page.header")
        _merge_action_rules_by_backend_identity(contract)
    return reconcile_form_persistence_action(contract)


def _action_rule_declared_method(rule: dict[str, Any]) -> str:
    button = _dict(rule.get("button"))
    return _text(button.get("name") or button.get("method") or rule.get("method_name"))


def declared_action_meaning(semantics: Any) -> tuple[str, ...]:
    """The business meaning a declaration carries, without its provenance.

    Two authorities naming the same purpose for the same method agree, even when
    they sign the declaration with their own `origin`.  Only a difference in what
    the action *does* is a conflict; comparing provenance would turn a corroborated
    purpose into a false ambiguity.
    """
    declared = _dict(semantics)
    return tuple(
        _text(declared.get(key)).lower()
        for key in ("kind", "purpose", "executor", "operation")
    )


def _declared_action_input_contract(row: dict[str, Any]) -> dict[str, Any]:
    required_params = [
        _text(item)
        for item in _list(row.get("required_params") or row.get("requiredParams"))
        if _text(item)
    ]
    presentation = _dict(row.get("presentation"))
    reason_flags = {
        source[key]
        for source in (row, presentation)
        for key in ("requires_reason", "requiresReason")
        if isinstance(source.get(key), bool)
    }
    if "reason" in required_params:
        reason_flags.add(True)
    if len(reason_flags) > 1:
        raise ValueError("NATIVE_ACTION_INPUT_CONFLICT:requires_reason")
    requires_reason = next(iter(reason_flags), None)
    if requires_reason and "reason" not in required_params:
        required_params.append("reason")
    reason_input = _dict(presentation.get("reason_input") or presentation.get("reasonInput"))
    submission_requirements = _list(presentation.get("submission_requirements"))
    return {
        **({"required_params": sorted(set(required_params))} if required_params else {}),
        **({"requires_reason": requires_reason} if requires_reason is not None else {}),
        **({"reason_input": deepcopy(reason_input)} if reason_input else {}),
        **({"submission_requirements": deepcopy(submission_requirements)} if submission_requirements else {}),
    }


def _merge_declared_action_inputs(current: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(current)
    for key, value in incoming.items():
        if key in merged and merged[key] != value:
            raise ValueError(f"NATIVE_ACTION_INPUT_CONFLICT:{key}")
        merged[key] = deepcopy(value)
    return merged


def _bind_declared_action_input_contract(rule: dict[str, Any], declaration: dict[str, Any]) -> None:
    required_params = _list(declaration.get("required_params"))
    if required_params:
        rule["required_params"] = list(required_params)
    presentation_fields = {
        key: deepcopy(declaration[key])
        for key in ("requires_reason", "reason_input", "submission_requirements")
        if key in declaration
    }
    if presentation_fields:
        rule["presentation"] = {**_dict(rule.get("presentation")), **presentation_fields}
    if "requires_reason" in declaration:
        rule["requires_reason"] = declaration["requires_reason"]


def _action_backend_identity(rule: dict[str, Any]) -> str:
    # Platform persistence is a contract command, not a generic target action.
    # Adding its create/write target must not change the producer's identity.
    if (_dict(rule.get("actionSemantics")).get("executor") == "record.save"
            and rule.get("sourceChannel") == "platform_form_action"):
        return _text(rule.get("backendIdentity"))
    if rule.get("sourceChannel") == "assigned_work_item_action":
        return f"assigned_work_item:{_text(rule.get('sourceActionKey'))}"
    native_identity = _dict(rule.get("nativeIdentity") or rule.get("native_identity"))
    native_locator = _text(
        native_identity.get("nativeLocator") or native_identity.get("native_locator")
    )
    if native_identity.get("authoritative") is True and native_locator:
        native_type = _text(native_identity.get("type"), "object").lower()
        native_name = _text(native_identity.get("name"), "anonymous")
        occurrence_index = _positive_int(
            native_identity.get("occurrenceIndex") or native_identity.get("occurrence_index"),
            1,
        )
        return f"native_button:{native_type}:{native_name}:{native_locator}:{occurrence_index}"
    button = _dict(rule.get("button"))
    button_type = _text(button.get("type") or button.get("buttonType"), "object").lower()
    method = _text(button.get("name") or button.get("method"))
    if button_type in {"server", "server_action"}:
        server_action_id = _positive_int(button.get("server_action_id"), 0)
        if server_action_id:
            return f"server_action:{server_action_id}"
    # ``type=action`` names are Odoo action references, not model methods.
    # Keep the stable window-action identity so the same backend authority is
    # shared by Contract V2, Canonical presentation and execution.
    if method and button_type != "action":
        return f"button:{button_type}:{method}"
    target = _dict(rule.get("target"))
    raw_action_ref = _text(
        target.get("action_ref")
        or target.get("xml_id")
        or target.get("xmlid")
        or target.get("ref")
    )
    action_id = _positive_int(
        target.get("action_id") or target.get("actionId") or raw_action_ref,
        0,
    )
    if action_id:
        if rule.get("sourceChannel") == "bound_model_action" and _text(target.get("url")):
            return f"url_action:{action_id}"
        return f"window_action:{action_id}"
    if raw_action_ref:
        return f"window_action_ref:{raw_action_ref}"
    url = _text(target.get("url"))
    route = _text(target.get("route"))
    if url:
        return f"url:{url}"
    if route:
        return f"route:{route}"
    stable_target = {
        key: target.get(key)
        for key in ("url", "route", "target", "model", "view_type", "mode", "client_mode")
        if target.get(key) not in (None, "")
    }
    if set(stable_target) == {"view_type"}:
        stable_target = {}
    if stable_target:
        return "target:" + json.dumps(stable_target, ensure_ascii=False, sort_keys=True, default=str)
    return "contract_action:" + _text(rule.get("actionId") or rule.get("actionKey"), "unknown")


def _native_layout_action_backend_identity(action: dict[str, Any]) -> str:
    payload = _dict(action.get("payload"))
    kind = _text(action.get("kind") or action.get("type")).lower()
    intent = _text(action.get("intent")).lower()
    action_id = _positive_int(payload.get("action_id") or action.get("action_id"), 0)
    if kind in {"open", "url"} or intent in {"open", "url"} or action_id:
        return _action_backend_identity({
            "nativeIdentity": deepcopy(_dict(action.get("native_identity") or action.get("nativeIdentity"))),
            "target": {
                "action_id": action_id,
                "action_ref": payload.get("ref") or action.get("ref"),
                "xml_id": payload.get("xml_id") or action.get("xml_id"),
                "url": payload.get("url") or action.get("url"),
                "route": payload.get("route") or action.get("route"),
            },
        })
    return _action_backend_identity({
        "nativeIdentity": deepcopy(_dict(action.get("native_identity") or action.get("nativeIdentity"))),
        "button": {
            "name": _text(action.get("name") or action.get("method_name") or payload.get("method")),
            "type": _text(action.get("button_type") or payload.get("type") or action.get("type"), "object"),
        },
    })


def _bind_native_layout_action_references(contract: dict[str, Any]) -> None:
    rules = {
        _text(rule.get("backendIdentity")): rule
        for rule in _list(_dict(contract.get("actionContract")).get("actionRuleList"))
        if isinstance(rule, dict) and _text(rule.get("backendIdentity"))
    }
    container_tree = _list(_dict(contract.get("layoutContract")).get("containerTree"))
    for node in _walk_native_nodes(container_tree):
        if _text(node.get("type") or node.get("containerType")).lower() != "button":
            continue
        action = _dict(node.get("action"))
        identity = _native_layout_action_backend_identity(action)
        rule = rules.get(identity)
        if not rule:
            continue
        node["action"] = {
            **action,
            "backendIdentity": identity,
            "actionId": _text(rule.get("actionId")),
        }


def _produce_native_action_execution_targets(
    action_snapshot: dict[str, Any],
    env: Any,
) -> SectionProducerResult:
    projection = {"actionContract": deepcopy(_dict(action_snapshot))}
    _complete_native_action_execution_targets(projection, env)
    action_contract = _dict(projection.get("actionContract"))
    return {
        "owner": "R2",
        "paths": ("actionContract",),
        "patches": (
            {"actionContract": action_contract}
            if action_contract
            else {}
        ),
    }


def _produce_native_layout_action_references(
    layout_snapshot: dict[str, Any],
    action_snapshot: dict[str, Any],
) -> SectionProducerResult:
    projection = {
        "layoutContract": deepcopy(_dict(layout_snapshot)),
        "actionContract": deepcopy(_dict(action_snapshot)),
    }
    _bind_native_layout_action_references(projection)
    return {
        "owner": "C1",
        "paths": ("layoutContract/containerTree",),
        "patches": {
            "layoutContract": _dict(projection.get("layoutContract")),
        },
    }


def _produce_merged_action_rules(
    contract_snapshot: dict[str, Any],
) -> SectionProducerResult:
    projection = deepcopy(_dict(contract_snapshot))
    _merge_action_rules_by_backend_identity(projection)
    action_contract = _dict(projection.get("actionContract"))
    button_statuses = _list(
        _dict(projection.get("statusContract")).get("buttonStatus")
    )
    return {
        "owner": "R2",
        "paths": (
            "actionContract",
            "statusContract/buttonStatus",
        ),
        "patches": {
            "actionContract": action_contract,
            "statusContract": {"buttonStatus": button_statuses},
        },
    }


def _apply_action_contract_result(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = _dict(contract.get("actionContract"))
    contract["actionContract"] = _sync_contract_value(
        action_contract,
        patch,
    )


def _produce_native_inherited_action_demotion(
    action_snapshot: dict[str, Any],
) -> SectionProducerResult:
    projection = {"actionContract": deepcopy(_dict(action_snapshot))}
    _demote_native_inherited_actions_to_overflow(projection)
    action_contract = _dict(projection.get("actionContract"))
    return {
        "owner": "R2",
        "paths": ("actionContract",),
        "patches": (
            {"actionContract": action_contract}
            if action_contract
            else {}
        ),
    }


def _complete_native_action_execution_targets(
    contract: dict[str, Any],
    env: Any,
) -> None:
    """Publish the executable semantics of native ``type=action`` buttons.

    Window actions become recordless Scene navigation. Server actions become
    context-scoped backend execution using the same model context without
    inventing a source record. Unsupported or unresolved action references stay
    fail-closed. Consumers dispatch from the declared scope and never infer it
    from an action reference.
    """
    if env is None:
        return
    actions = _dict(contract.get("actionContract")).get("actionRuleList")
    for rule in _list(actions):
        if not isinstance(rule, dict):
            continue
        if _text(rule.get("executionScope")).lower() != "navigation":
            continue
        button = _dict(rule.get("button"))
        if _text(button.get("type")).lower() != "action":
            continue
        target = _dict(rule.get("target"))
        if _dict(target.get("entry_target")).get("type"):
            continue
        raw_reference = _text(
            target.get("action_id")
            or target.get("action_ref")
            or target.get("xml_id")
            or button.get("name")
        )
        if not raw_reference:
            continue
        if raw_reference.isdigit():
            action = env["ir.actions.act_window"].sudo().browse(int(raw_reference)).exists()
            if not action:
                action = env["ir.actions.server"].sudo().browse(int(raw_reference)).exists()
        else:
            action = env.ref(raw_reference, raise_if_not_found=False)
        if not action:
            continue
        action_model = getattr(action, "_name", "")
        if action_model == "ir.actions.server":
            action_id = _positive_int(action.id, 0)
            xml_id = _text(action.get_external_id().get(action.id)) if hasattr(action, "get_external_id") else ""
            rule.update({
                "executionScope": "context",
                "intent": "execute_button",
                "button": {
                    "name": str(action_id),
                    "type": "server_action",
                    "server_action_id": action_id,
                    **({"xml_id": xml_id} if xml_id else {}),
                },
                "target": {},
            })
            continue
        if action_model != "ir.actions.act_window":
            continue
        action_id = _positive_int(action.id, 0)
        model = _text(action.res_model)
        view_modes = [
            value.strip()
            for value in _text(action.view_mode).split(",")
            if value.strip()
        ]
        scene_key = _resolve_native_action_scene_key(
            env,
            action=action,
            action_id=action_id,
            model=model,
            view_modes=view_modes,
        )
        if not scene_key:
            continue
        target.update({
            "action_id": action_id,
            "model": model,
            "view_type": view_modes[0] if view_modes else _text(target.get("view_type")),
            "view_modes": view_modes,
        })
        target["entry_target"] = normalize_entry_target(
            env=env,
            scene_key=scene_key,
            action_id=action_id,
            model=model,
            view_modes=view_modes,
        )
        rule["target"] = target


def _extension_scene_maps(env: Any) -> dict[str, Any]:
    try:
        from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first

        payload = call_extension_hook_first(env, "smart_core_nav_scene_maps", env)
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _resolve_native_action_scene_key(
    env: Any,
    *,
    action: Any,
    action_id: int,
    model: str,
    view_modes: list[str],
) -> str:
    """Resolve one Scene from action identity, then one unique model/view fact."""
    maps = _extension_scene_maps(env)
    external_ids = action.get_external_id() if hasattr(action, "get_external_id") else {}
    action_xmlid = _text(external_ids.get(action.id)) if isinstance(external_ids, dict) else ""
    action_scene_map = _dict(maps.get("action_xmlid_scene_map"))
    if action_xmlid and _text(action_scene_map.get(action_xmlid)):
        return _text(action_scene_map.get(action_xmlid))

    model_view_scene_map = _dict(maps.get("model_view_scene_map"))
    candidates: set[str] = set()
    for raw_view_mode in view_modes:
        view_mode = "list" if _text(raw_view_mode).lower() in {"tree", "list", "kanban"} else _text(raw_view_mode).lower()
        for key in ((model, view_mode), f"{model}:{view_mode}"):
            scene_key = _text(model_view_scene_map.get(key))
            if scene_key:
                candidates.add(scene_key)
    if len(candidates) == 1:
        return next(iter(candidates))
    resolved = resolve_scene_key(
        env,
        action_id=action_id,
        model=model,
        view_modes=view_modes,
    )
    if resolved:
        return resolved
    return _native_delegate_scene_key(
        action_id=action_id,
        action_xmlid=action_xmlid,
    )


def _native_delegate_scene_key(*, action_id: int, action_xmlid: str) -> str:
    try:
        from ..delivery.scene_identity import native_delegate_scene_key
    except ImportError:
        from delivery.scene_identity import native_delegate_scene_key
    return native_delegate_scene_key(
        action_id=action_id,
        action_xmlid=action_xmlid,
    )


def _action_explicitly_visible(rule: dict[str, Any]) -> bool:
    visible = rule.get("visible")
    return visible is True or visible == {"attrs": {"invisible": {"kind": "static", "value": False}}}


def _action_invisible_constraint(rule: dict[str, Any]) -> Any:
    visible = _dict(rule.get("visible"))
    visible_attrs = _dict(visible.get("attrs"))
    modifiers = _dict(rule.get("modifiers"))
    for value in (rule.get("invisible"), modifiers.get("invisible"), visible_attrs.get("invisible")):
        if value not in (None, False, "", 0):
            return deepcopy(value)
    if (
        (rule.get("allowed") is False and not _action_explicitly_visible(rule))
        or rule.get("visible") is False
    ):
        return {"kind": "static", "value": True}
    return None


def _action_visibility_constraint_is_business_explainable(value: Any) -> bool:
    """Whether one runtime business reason can explain the entire hide verdict.

    A composite native modifier can contain conditions unrelated to the
    producer's business-state reason. Overriding such a verdict would expose an
    action whose native visibility contract still denies it. Only one dynamic
    leaf condition may be promoted to a visible-disabled business explanation;
    static hides and composite expressions remain authoritative.
    """
    if not isinstance(value, dict):
        return False
    kind = _text(value.get("kind"))
    if kind == "not":
        return _action_visibility_constraint_is_business_explainable(value.get("expr"))
    return kind in {"value_truthy", "value_compare", "field_truthy", "field_compare"}


def _action_permission_clause(row: dict[str, Any]) -> dict[str, Any]:
    aliases = {
        "requiredGroups": (
            "requiredGroups", "required_groups", "required_groups_xmlids",
            "groups", "groups_id", "groups_xmlids",
        ),
        "allowedRoles": (
            "allowedRoles", "allowed_roles", "allowed_role_codes",
        ),
        "allowedUsers": (
            "allowedUsers", "allowed_users", "allowed_user_ids",
            "required_users", "required_user_ids", "required_user_id", "required_user",
        ),
    }
    clause: dict[str, Any] = {}
    existing = _dict(row.get("permissionConstraints"))
    for target, keys in aliases.items():
        values: list[str] = []
        for key in keys:
            raw = row.get(key)
            if raw is None:
                raw = existing.get(key) or existing.get(target)
            for item in raw if isinstance(raw, list) else [raw] if raw not in (None, "") else []:
                value = _text(item)
                if value and value not in values:
                    values.append(value)
        if values:
            clause[target] = values
    if clause and "entitlement_evaluated" in row:
        clause["entitlementEvaluated"] = bool(row.get("entitlement_evaluated"))
    return clause


def _action_presentation_priority(row: dict[str, Any]) -> int:
    return _positive_int(row.get("presentationPriority"), 100)


def _action_primary_location_priority(row: dict[str, Any]) -> int:
    """Prefer workflow/header authority over deep layout tools on equal authority."""
    source_channel = _text(row.get("sourceChannel")).lower()
    if source_channel == "native_form_header":
        return 30
    if source_channel == "contract_header":
        return 20
    if source_channel == "native_form_layout_button":
        return 10
    return 0


def _merge_action_rules_by_backend_identity(contract: dict[str, Any]) -> None:
    action_contract = _dict(contract.get("actionContract"))
    rows = [deepcopy(row) for row in _list(action_contract.get("actionRuleList")) if isinstance(row, dict)]
    if not rows:
        return
    merged: list[dict[str, Any]] = []
    by_identity: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        identity = _action_backend_identity(row)
        synthesized_trace = {
            "actionId": _text(row.get("actionId")),
            "actionKey": _text(row.get("actionKey")),
            "sourceActionKey": _text(row.get("sourceActionKey") or row.get("actionKey")),
            "sourceWidgetId": _text(row.get("sourceWidgetId")),
            "label": _text(row.get("label")),
            "sequence": index,
            "sourceChannel": _text(row.get("sourceChannel")),
            "presentationAuthority": _text(row.get("presentationAuthority"), "native_contract"),
            "button": deepcopy(_dict(row.get("button"))),
            "target": deepcopy(_dict(row.get("target"))),
            "constraints": {
                key: deepcopy(row.get(key))
                for key in (
                    "allowed", "enabled", "disabled", "business_available", "authorization_allowed",
                    "visible", "modifiers", "invisible", "visibleProfiles",
                )
                if row.get(key) is not None
            },
            "permissionConstraints": deepcopy(_dict(row.get("permissionConstraints"))),
            "entitlementEvaluated": bool(row.get("entitlement_evaluated")),
            "reasonCode": _text(row.get("reasonCode") or row.get("reason_code")),
            "reasonMessage": _text(row.get("reasonMessage") or row.get("reason_message")),
        }
        existing_trace = [
            {**synthesized_trace, **deepcopy(item)}
            for item in _list(row.get("sourceTrace"))
            if isinstance(item, dict)
        ]
        trace_rows = existing_trace or [synthesized_trace]
        existing_permission = _dict(row.get("permissionConstraints"))
        permission_clauses = [
            deepcopy(item)
            for item in _list(existing_permission.get("clauses"))
            if isinstance(item, dict)
        ]
        if not permission_clauses:
            permission_clause = _action_permission_clause(row)
            if permission_clause:
                permission_clauses.append(permission_clause)
        if permission_clauses:
            row["permissionConstraints"] = {
                "policy": "all_sources_must_allow",
                "clauses": permission_clauses,
            }
        if identity not in by_identity:
            row["backendIdentity"] = identity
            row["sourceTrace"] = trace_rows
            by_identity[identity] = row
            merged.append(row)
            continue
        current = by_identity[identity]
        current.setdefault("sourceTrace", []).extend(trace_rows)
        incoming_semantics = row.get("actionSemantics")
        if incoming_semantics is not None:
            if current.get("actionSemantics") is None:
                current["actionSemantics"] = deepcopy(incoming_semantics)
            elif current["actionSemantics"] != incoming_semantics:
                # Conflicts stay explicit; consumers must not infer a winner.
                current["actionSemantics"] = {"conflict": True}
        if permission_clauses:
            current_permission = _dict(current.get("permissionConstraints"))
            clauses = [
                deepcopy(item)
                for item in _list(current_permission.get("clauses"))
                if isinstance(item, dict)
            ]
            clauses.extend(permission_clauses)
            current["permissionConstraints"] = {
                "policy": "all_sources_must_allow",
                "clauses": clauses,
            }
        constraints = [
            value
            for value in (_action_invisible_constraint(current), _action_invisible_constraint(row))
            if value not in (None, False, "", 0)
        ]
        if constraints:
            invisible = constraints[0] if len(constraints) == 1 else {"kind": "any", "exprs": constraints}
            current["visible"] = {"attrs": {"invisible": invisible}}
            current.pop("invisible", None)
            current.pop("modifiers", None)
        profile_sets = [
            {str(item) for item in _list(candidate.get("visibleProfiles")) if str(item)}
            for candidate in (current, row)
            if candidate.get("visibleProfiles") is not None
        ]
        if profile_sets:
            current["visibleProfiles"] = sorted(set.intersection(*profile_sets))
        current["allowed"] = current.get("allowed", True) is not False and row.get("allowed", True) is not False
        current["enabled"] = current.get("enabled", True) is not False and row.get("enabled", True) is not False
        current["disabled"] = current.get("disabled", False) is True or row.get("disabled", False) is True
        current_safety = _dict(current.get("actionSafety"))
        incoming_safety = _dict(row.get("actionSafety"))
        if incoming_safety.get("classification") == "danger" or current_safety.get("classification") == "danger":
            stricter = incoming_safety if incoming_safety.get("classification") == "danger" else current_safety
            current["actionSafety"] = {
                **current_safety,
                **incoming_safety,
                **stricter,
                "classification": "danger",
                "requires_confirm": bool(
                    current_safety.get("requires_confirm") or incoming_safety.get("requires_confirm")
                ),
            }
        if not _dict(current.get("refreshPolicy")) and _dict(row.get("refreshPolicy")):
            current["refreshPolicy"] = deepcopy(row.get("refreshPolicy"))
        declared_inputs = _merge_declared_action_inputs(
            _declared_action_input_contract(current),
            _declared_action_input_contract(row),
        )
        native_guidance = _dict(current.get("presentation")).get("action_guidance")
        incoming_guidance = _dict(row.get("presentation")).get("action_guidance")
        if native_guidance is not None and incoming_guidance is not None and native_guidance != incoming_guidance:
            raise ValueError("NATIVE_ACTION_GUIDANCE_CONFLICT")
        declared_guidance = native_guidance if native_guidance is not None else incoming_guidance
        if _action_presentation_priority(row) > _action_presentation_priority(current):
            current["label"] = _text(row.get("label"), _text(current.get("label")))
            if _dict(row.get("presentation")):
                incoming_presentation = deepcopy(_dict(row.get("presentation")))
                native_icon = _text(_dict(current.get("presentation")).get("icon"))
                if native_icon and not _text(incoming_presentation.get("icon")):
                    incoming_presentation["icon"] = native_icon
                current["presentation"] = incoming_presentation
            current["presentationAuthority"] = _text(row.get("presentationAuthority"), "product_contract")
            current["presentationPriority"] = _action_presentation_priority(row)
        elif not _dict(current.get("presentation")) and _dict(row.get("presentation")):
            current["presentation"] = deepcopy(row.get("presentation"))
        _bind_declared_action_input_contract(current, declared_inputs)
        if declared_guidance is not None:
            current.setdefault("presentation", {})["action_guidance"] = deepcopy(declared_guidance)
        if not _text(current.get("reasonCode")) and _text(row.get("reasonCode")):
            current["reasonCode"] = row.get("reasonCode")
        if not _text(current.get("reasonMessage")) and _text(row.get("reasonMessage")):
            current["reasonMessage"] = row.get("reasonMessage")
    action_contract["actionRuleList"] = merged
    source_action_to_winner: dict[str, str] = {}
    source_key_to_identity: dict[str, str] = {}
    for row in merged:
        winner_id = _text(row.get("actionId"))
        identity = _text(row.get("backendIdentity"))
        for trace in _list(row.get("sourceTrace")):
            if not isinstance(trace, dict):
                continue
            source_id = _text(trace.get("actionId"))
            source_key = _text(trace.get("actionKey"))
            if source_id and winner_id:
                source_action_to_winner[source_id] = winner_id
            if source_key and identity:
                source_key_to_identity[source_key] = identity
    graph = _dict(action_contract.get("dependencyGraph"))
    action_contract["dependencyGraph"] = {
        source: list(dict.fromkeys(
            source_action_to_winner.get(_text(target), _text(target))
            for target in _list(targets)
            if _text(target)
        ))
        for source, targets in graph.items()
    }
    action_contract["identityPolicy"] = {
        "version": "2.0.0",
        "object": "button_type_and_backend_method",
        "window": "action_id",
        "url": "absolute_url_or_route",
        "target": "stable_target_identity",
        "constraintMerge": "fail_closed",
        "presentationPrecedence": "highest_declared_authority",
    }
    contract["actionContract"] = action_contract
    statuses = _list(_dict(contract.get("statusContract")).get("buttonStatus"))
    status_by_identity: dict[str, dict[str, Any]] = {}
    passthrough_statuses: list[dict[str, Any]] = []
    for status in statuses:
        if not isinstance(status, dict):
            continue
        btn_id = _text(status.get("btnId"))
        key = btn_id[4:] if btn_id.startswith("btn.") else ""
        identity = source_key_to_identity.get(key, "")
        if not identity:
            passthrough_statuses.append(status)
            continue
        if identity not in status_by_identity:
            status_by_identity[identity] = {**status, "backendIdentity": identity}
            continue
        current = status_by_identity[identity]
        current["visible"] = current.get("visible", True) is not False and status.get("visible", True) is not False
        current["disabled"] = current.get("disabled", False) is True or status.get("disabled", False) is True
        if not current.get("reasonCode") and status.get("reasonCode"):
            current["reasonCode"] = status.get("reasonCode")
    rules_by_identity = {
        _text(row.get("backendIdentity")): row
        for row in merged
        if _text(row.get("backendIdentity"))
    }
    for identity, status in status_by_identity.items():
        rule = rules_by_identity.get(identity) or {}
        denied = (
            rule.get("allowed") is False
            or rule.get("enabled") is False
            or rule.get("disabled") is True
        )
        if denied:
            status["visible"] = (
                True if _action_explicitly_visible(rule)
                else status.get("visible", True) is not False and rule.get("allowed") is not False
            )
            status["disabled"] = True
            trace_reason = next(
                (
                    _text(trace.get("reasonCode") or trace.get("reason_code"))
                    for trace in _list(rule.get("sourceTrace"))
                    if isinstance(trace, dict)
                    and _text(trace.get("reasonCode") or trace.get("reason_code")) not in {"", "OK"}
                ),
                "",
            )
            if _text(status.get("reasonCode")) in {"", "OK"}:
                status["reasonCode"] = trace_reason or "ACTION_NOT_ALLOWED"
        if not _text(status.get("reasonMessage")) and _text(rule.get("reasonMessage")):
            status["reasonMessage"] = rule["reasonMessage"]
    contract["statusContract"]["buttonStatus"] = [*status_by_identity.values(), *passthrough_statuses]
    # A singleton runtime action must obey the same schema as a merged native
    # action. Keep boolean source facts in sourceTrace, not the final rule.
    for row in merged:
        if isinstance(row.get("visible"), bool):
            row["visible"] = {"attrs": {"invisible": {"kind": "static", "value": not row["visible"]}}}
    _enforce_single_effective_primary_action(contract)


def _demote_native_inherited_actions_to_overflow(contract: dict[str, Any]) -> None:
    """无产品身份的操作默认收敛到 overflow，不进入产品主操作区。

    判断标准唯一是「产品身份」：presentationAuthority 为 product_contract、
    或已显式声明 tier 的操作都有产品身份，保留在主操作区；其余来自原生
    继承、既无产品身份也无显式 tier 的操作（如平台模块的 Download vCard/
    发短信/授权门户/隐私查询等）统一降级为 overflow——「没有产品身份的
    操作默认不进入产品主界面」。不管技术上是否原生，产品身份唯一确定。
    """
    action_contract = _dict(contract.get("actionContract"))
    rows = _list(action_contract.get("actionRuleList"))
    for row in rows:
        if not isinstance(row, dict):
            continue
        authority = _text(row.get("presentationAuthority"), "native_contract").lower()
        if authority == "product_contract":
            continue
        presentation = _dict(row.get("presentation"))
        tier = _text(presentation.get("tier")).lower()
        if tier in {"primary", "secondary", "overflow", "configuration"}:
            continue
        row["presentation"] = {**presentation, "tier": "overflow"}


def _compare_action_value(actual: Any, operator: str, expected: Any) -> bool | None:
    left = actual[0] if isinstance(actual, (list, tuple)) and actual else actual
    if operator in {"=", "=="}:
        return left == expected
    if operator in {"!=", "<>"}:
        return left != expected
    if operator == "in":
        if not isinstance(expected, (list, tuple, set)):
            return None
        return left in expected
    if operator == "not in":
        if not isinstance(expected, (list, tuple, set)):
            return None
        return left not in expected
    try:
        if operator == ">":
            return left > expected
        if operator == ">=":
            return left >= expected
        if operator == "<":
            return left < expected
        if operator == "<=":
            return left <= expected
    except (TypeError, ValueError):
        return None
    return None


def _evaluate_action_modifier(value: Any, record: dict[str, Any], *, strict: bool = False) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    if value in (0, "0", "false", "False"):
        return False
    if value in (1, "1", "true", "True"):
        return True
    if not isinstance(value, dict):
        return None
    kind = _text(value.get("kind"))
    if kind in {"value_truthy", "value_compare"}:
        return evaluate_context_modifier(value, record)
    if kind == "static":
        static_value = value.get("value")
        return static_value if isinstance(static_value, bool) else None
    if kind == "not":
        resolved = _evaluate_action_modifier(value.get("expr"), record, strict=strict)
        return None if resolved is None else not resolved
    if kind in {"all", "any"}:
        values = [_evaluate_action_modifier(item, record, strict=strict) for item in _list(value.get("exprs"))]
        if any(item is None for item in values):
            return None
        if kind == "all":
            if False in values:
                return False
            return True if values and all(item is True for item in values) else None
        if True in values:
            return True
        return False if values and all(item is False for item in values) else None
    field = _text(value.get("field"))
    if not field or field not in record:
        return None
    if kind == "field_truthy":
        known, actual = native_field_value(record, field)
        return bool(actual) if known else None
    if kind == "field_compare":
        value_field = _text(value.get("value_field"))
        if value_field:
            if value_field not in record:
                return None
            expected = record.get(value_field)
        else:
            if "value" not in value:
                return None
            expected = value.get("value")
        semantics = value.get("semantics")
        if semantics == "python":
            known, actual = native_field_value(record, field)
            if value_field:
                expected_known, expected = native_field_value(record, value_field)
                known = known and expected_known
            return compare_python_modifier(actual, _text(value.get("operator")), expected) if known else None
        if semantics is not None:
            return None
        compared = _compare_action_value(record.get(field), _text(value.get("operator")), expected)
        return compared
    return None


def _enforce_single_effective_primary_action(contract: dict[str, Any]) -> None:
    action_contract = _dict(contract.get("actionContract"))
    rows = _list(action_contract.get("actionRuleList"))
    record = native_modifier_values(contract)
    previous_resolution = _dict(action_contract.pop("primaryResolution", {}))
    previously_demoted = {
        _text(item.get("actionId"))
        for item in _list(previous_resolution.get("demoted"))
        if isinstance(item, dict) and _text(item.get("previousTier")).lower() == "primary"
    }
    for row in rows:
        if isinstance(row, dict) and _text(row.get("actionId")) in previously_demoted:
            row["presentation"] = {**_dict(row.get("presentation")), "tier": "primary"}
    status_by_btn_id = {
        _text(status.get("btnId")): status
        for status in _list(_dict(contract.get("statusContract")).get("buttonStatus"))
        if isinstance(status, dict) and _text(status.get("btnId"))
    }
    status_by_identity = {
        _text(status.get("backendIdentity")): status
        for status in status_by_btn_id.values()
        if _text(status.get("backendIdentity"))
    }
    effective: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or _text(_dict(row.get("presentation")).get("tier")).lower() != "primary":
            continue
        if row.get("allowed") is False or row.get("enabled") is False or row.get("disabled") is True:
            continue
        action_key = _text(row.get("actionKey"))
        status = status_by_identity.get(_text(row.get("backendIdentity"))) or status_by_btn_id.get(f"btn.{action_key}")
        if status and (status.get("visible") is False or status.get("disabled") is True):
            continue
        invisible = _action_invisible_constraint(row)
        verdict = _evaluate_action_modifier(invisible, record) if invisible is not None else False
        if verdict is False:
            effective.append(row)
    if len(effective) <= 1:
        return
    # Product presentation authority remains dominant. On equal authority,
    # a workflow/header action outranks a deep layout tool; source order is
    # only the final stable tie-break and cannot promote a notebook utility.
    winner = max(
        effective,
        key=lambda row: (
            _action_presentation_priority(row),
            _action_primary_location_priority(row),
        ),
    )
    conflicts = []
    for row in effective:
        if row is winner:
            continue
        presentation = _dict(row.get("presentation"))
        row["presentation"] = {**presentation, "tier": "secondary"}
        conflicts.append({
            "backendIdentity": row.get("backendIdentity"),
            "actionId": row.get("actionId"),
            "previousTier": "primary",
            "effectiveTier": "secondary",
        })
    action_contract["primaryResolution"] = {
        "policy": "single_effective_primary_per_record_state",
        "winner": winner.get("backendIdentity") or winner.get("actionId"),
        "demoted": conflicts,
    }


def _produce_action_authorization_visibility(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
) -> SectionProducerResult:
    """Actor denial hides the action; business-state denial may stay visible."""
    action_contract = _dict(action_snapshot)
    status_contract = dict(_dict(status_snapshot))
    statuses = [
        dict(status) if isinstance(status, dict) else status
        for status in _list(status_contract.get("buttonStatus"))
    ]
    for rule in _list(action_contract.get("actionRuleList")):
        if not isinstance(rule, dict) or rule.get("authorizationAllowed") is not False:
            continue
        identity = _text(rule.get("backendIdentity"))
        btn_id = "btn." + _text(rule.get("actionKey"))
        matches = [
            status for status in statuses
            if isinstance(status, dict) and (
                bool(identity) and _text(status.get("backendIdentity")) == identity
                or not status.get("backendIdentity") and status.get("btnId") == btn_id
            )
        ]
        reason = _text(
            rule.get("reasonCode")
            or next((status.get("reasonCode") for status in matches if _text(status.get("reasonCode")) not in {"", "OK"}), ""),
            "ACTION_NOT_AUTHORIZED",
        )
        for status in matches:
            status["visible"] = False
            status["disabled"] = True
            status.pop("visibilityExplanation", None)
            status["reasonCode"] = reason
            if _text(rule.get("reasonMessage")):
                status["reasonMessage"] = rule["reasonMessage"]
    status_contract["buttonStatus"] = statuses
    return {
        "owner": "R2",
        "paths": ("statusContract/buttonStatus",),
        "patches": {"statusContract": status_contract},
    }


def _sync_dict_rows(
    current_rows: Any,
    computed_statuses: list[Any],
) -> list[Any]:
    """Synchronize computed rows while retaining existing list and row identities."""
    statuses = current_rows if isinstance(current_rows, list) else []
    for index, computed in enumerate(computed_statuses):
        if index < len(statuses) and isinstance(statuses[index], dict) and isinstance(computed, dict):
            statuses[index].clear()
            statuses[index].update(computed)
        elif index < len(statuses):
            statuses[index] = computed
        else:
            statuses.append(computed)
    return statuses


def _apply_computed_action_button_statuses(
    contract: dict[str, Any],
    statuses: list[Any],
) -> None:
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        return
    status_contract["buttonStatus"] = _sync_dict_rows(
        status_contract.get("buttonStatus"),
        statuses,
    )


def _enforce_action_authorization_visibility(contract: dict[str, Any]) -> None:
    action_contract = contract.get("actionContract")
    status_contract = contract.get("statusContract")
    if not isinstance(action_contract, dict) or not isinstance(status_contract, dict):
        return
    if "buttonStatus" not in status_contract:
        return
    result = _produce_action_authorization_visibility(
        action_contract,
        status_contract,
    )
    status_contract["buttonStatus"] = _sync_dict_rows(
        status_contract.get("buttonStatus"),
        result["patches"]["statusContract"]["buttonStatus"],
    )


def _evaluate_final_action_modifier_state(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    record_snapshot: dict[str, Any],
    *,
    record_id: Any = None,
) -> SectionProducerResult:
    """Seal action visibility after late modifier dependencies are hydrated."""
    action_contract = _dict(action_snapshot)
    status_contract = _dict(status_snapshot)
    rows = [
        dict(row) if isinstance(row, dict) else row
        for row in _list(action_contract.get("actionRuleList"))
    ]
    statuses = [
        dict(status) if isinstance(status, dict) else status
        for status in _list(status_contract.get("buttonStatus"))
    ]
    record = _dict(record_snapshot)
    status_by_btn_id = {
        _text(status.get("btnId")): status
        for status in statuses
        if isinstance(status, dict) and _text(status.get("btnId"))
    }
    status_by_identity = {
        _text(status.get("backendIdentity")): status
        for status in statuses
        if isinstance(status, dict) and _text(status.get("backendIdentity"))
    }
    runtime_business_by_button: dict[tuple[str, str], dict[str, Any]] = {}
    for candidate in rows:
        if not isinstance(candidate, dict):
            continue
        source_channels = {
            _text(candidate.get("sourceChannel")),
            *(
                _text(trace.get("sourceChannel"))
                for trace in _list(candidate.get("sourceTrace"))
                if isinstance(trace, dict)
            ),
        }
        if "runtime_business_action" not in source_channels:
            continue
        button = _dict(candidate.get("button"))
        button_name = _text(button.get("name") or button.get("method"))
        if not button_name:
            continue
        button_type = _text(button.get("type") or button.get("buttonType"), "object").lower()
        runtime_business_by_button[(button_type, button_name)] = candidate
    for row in rows:
        if not isinstance(row, dict):
            continue
        button = _dict(row.get("button"))
        button_name = _text(button.get("name") or button.get("method"))
        button_type = _text(button.get("type") or button.get("buttonType"), "object").lower()
        runtime_business = runtime_business_by_button.get((button_type, button_name)) if button_name else None
        if runtime_business is not None and runtime_business is not row:
            _bind_declared_action_input_contract(row, _merge_declared_action_inputs(
                _declared_action_input_contract(row),
                _declared_action_input_contract(runtime_business),
            ))
            for field_name in (
                "businessAvailable", "authorizationAllowed", "entitlementEvaluated",
                "allowed", "enabled", "disabled",
            ):
                value = runtime_business.get(field_name)
                if isinstance(value, bool):
                    row[field_name] = value
            if _dict(runtime_business.get("actionSafety")):
                row["actionSafety"] = deepcopy(runtime_business.get("actionSafety"))
            if _dict(runtime_business.get("refreshPolicy")):
                row["refreshPolicy"] = deepcopy(runtime_business.get("refreshPolicy"))
            if _text(runtime_business.get("reasonCode")):
                row["reasonCode"] = runtime_business.get("reasonCode")
        invisible = _action_invisible_constraint(row)
        if row.get("sourceChannel") == "native_tree_row_action":
            # Collection status describes permission. Row predicates use each
            # list record and are sealed here when reauthorizing execution.
            if not _positive_int(record_id, 0):
                continue
            visibility = _dict(row.get("visible"))
            if visibility.get("domain") or (
                visibility.get("states") and record.get("state") not in visibility["states"]
            ):
                invisible = True
        if invisible is None:
            continue
        action_key = _text(row.get("actionKey"))
        btn_id = f"btn.{action_key}"
        status = status_by_identity.get(_text(row.get("backendIdentity"))) or status_by_btn_id.get(btn_id)
        if status is None:
            status = {"btnId": btn_id, "visible": True, "disabled": False}
            statuses.append(status)
            status_by_btn_id[btn_id] = status
        status.pop("visibilityExplanation", None)
        modifier_authoritative = (
            _text(row.get("sourceChannel")) == "native_form_header"
            and _text(_dict(row.get("button")).get("type")) == "object"
            and bool(_text(
                _dict(row.get("nativeIdentity")).get("nativeLocator")
                or _dict(row.get("nativeIdentity")).get("native_locator")
            ))
        )
        permission_resolved = (
            isinstance(row.get("allowed"), bool)
            and isinstance(row.get("enabled"), bool)
            and isinstance(row.get("disabled"), bool)
        )
        verdict = _evaluate_action_modifier(invisible, record, strict=True)
        if verdict is True or verdict is None:
            # 状态判定（依赖字段缺失，或当前状态下应隐藏）不等于权限被拒绝。
            # 原生 header object 按钮的权限由 Odoo 原生评估且 allowed/enabled/
            # disabled 均已确定，因此必须如实记录 entitlement 已评估，使前端
            # explicitAuthority 契约校验依据权限事实，而不是把状态可见性快照
            # 误判成“未评估”。可见性仍由状态契约与声明 modifier 共同决定，
            # 未解析依赖仍保持 fail-closed。
            if modifier_authoritative and permission_resolved:
                row["entitlementEvaluated"] = True
            if verdict is True:
                business_state_explained = (
                    runtime_business is not None
                    and isinstance(runtime_business.get("businessAvailable"), bool)
                    and runtime_business.get("authorizationAllowed") is not False
                    and bool(_text(runtime_business.get("reasonCode")))
                    and _action_visibility_constraint_is_business_explainable(invisible)
                )
                if business_state_explained:
                    status["visible"] = True
                    status["disabled"] = True
                    status["visibilityExplanation"] = "business_state"
                    status["reasonCode"] = runtime_business.get("reasonCode")
                    if _text(runtime_business.get("reasonMessage")):
                        status["reasonMessage"] = runtime_business["reasonMessage"]
                else:
                    status["visible"] = False
                    status.setdefault("reasonCode", "ACTION_NOT_VISIBLE_IN_STATE")
            else:
                status["visible"] = False
                status["disabled"] = True
                status["reasonCode"] = "ACTION_VISIBILITY_UNRESOLVED"
        else:
            status["visible"] = True
            evaluated_traces = [
                trace for trace in _list(row.get("sourceTrace"))
                if isinstance(trace, dict) and trace.get("entitlementEvaluated") is True
            ]
            authorization_results = [
                trace.get("authorizationAllowed") for trace in evaluated_traces
                if isinstance(trace.get("authorizationAllowed"), bool)
            ]
            # 原生 header object 按钮（工作流/提交类）的权限由 Odoo 原生评估，
            # allowed/enabled/disabled 均已确定；其 sourceTrace 未显式标记
            # entitlementEvaluated 属装配缺口，此处补记（与状态判定分支共用同一
            # 判定，见上方 modifier_authoritative / permission_resolved）。
            entitlement_evaluated = (
                row.get("entitlementEvaluated") is True
                or bool(evaluated_traces)
                or (modifier_authoritative and permission_resolved)
            )
            authorization_allowed = (
                row.get("authorizationAllowed") is True
                or row.get("allowed") is True
                or (bool(authorization_results) and all(result is True for result in authorization_results))
            )
            if (
                runtime_business is None
                and modifier_authoritative
                and entitlement_evaluated
                and authorization_allowed
            ):
                row["businessAvailable"] = True
                row["authorizationAllowed"] = True
                row["entitlementEvaluated"] = True
                row["allowed"] = True
                row["enabled"] = True
                row["disabled"] = False
                status["disabled"] = False
                if _text(status.get("reasonCode")) in {
                    "ACTION_NOT_ALLOWED", "ACTION_NOT_VISIBLE_IN_STATE", "ACTION_VISIBILITY_UNRESOLVED",
                }:
                    status.pop("reasonCode", None)
            elif runtime_business is not None:
                denied = (
                    row.get("allowed") is False
                    or row.get("enabled") is False
                    or row.get("disabled") is True
                )
                status["disabled"] = denied
                if denied:
                    status["reasonCode"] = _text(row.get("reasonCode"), "ACTION_NOT_ALLOWED")
                elif _text(status.get("reasonCode")) in {
                    "ACTION_NOT_ALLOWED", "ACTION_NOT_VISIBLE_IN_STATE", "ACTION_VISIBILITY_UNRESOLVED",
                }:
                    status.pop("reasonCode", None)
    return {
        "owner": "R2",
        "paths": (
            "actionContract/actionRuleList",
            "statusContract/buttonStatus",
        ),
        "patches": {
            "actionContract": {"actionRuleList": rows},
            "statusContract": {"buttonStatus": statuses},
        },
    }


def _apply_final_action_modifier_state(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    """Apply action/button R2 state without rewriting unrelated status facts."""
    action_contract = contract.get("actionContract")
    if isinstance(action_contract, dict):
        action_rows = action_contract.get("actionRuleList")
        computed_rows = result["patches"]["actionContract"]["actionRuleList"]
        if isinstance(action_rows, list):
            action_contract["actionRuleList"] = _sync_dict_rows(
                action_rows,
                computed_rows,
            )
    status_contract = contract.get("statusContract")
    if isinstance(status_contract, dict):
        status_contract["buttonStatus"] = _sync_dict_rows(
            status_contract.get("buttonStatus"),
            result["patches"]["statusContract"]["buttonStatus"],
        )


def hydrate_final_action_modifier_status(contract: dict[str, Any], *, record_id: Any = None) -> None:
    """Evaluate R2 action state, apply it, then seal primary and authorization."""
    action_contract = _dict(contract.get("actionContract"))
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        status_contract = {}
        contract["statusContract"] = status_contract
    result = _evaluate_final_action_modifier_state(
        action_contract,
        status_contract,
        native_modifier_values(contract),
        record_id=record_id,
    )
    _apply_final_action_modifier_state(contract, result)
    _enforce_single_effective_primary_action(contract)
    _enforce_action_authorization_visibility(contract)


def _produce_final_layout_modifier_status(
    layout_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    record_snapshot: dict[str, Any],
) -> SectionProducerResult:
    """Resolve native field/container visibility against final record data.

    Native view modifiers remain attached to the normalized node tree.  This
    final pass runs after modifier dependencies are hydrated, so Canonical
    consumers receive the same ancestor visibility verdict as the Odoo form.
    Unknown dynamic predicates fail closed.
    """
    layout = _dict(layout_snapshot)
    tree = _list(layout.get("containerTree"))
    status_contract = dict(_dict(status_snapshot))
    record = _dict(record_snapshot)
    container_statuses = _list(status_contract.get("containerStatus"))
    widget_statuses = _list(status_contract.get("widgetStatus"))
    container_statuses = [
        dict(status) if isinstance(status, dict) else status
        for status in container_statuses
    ]
    widget_statuses = [
        dict(status) if isinstance(status, dict) else status
        for status in widget_statuses
    ]
    container_by_id = {
        _text(row.get("containerId")): row
        for row in container_statuses
        if isinstance(row, dict) and _text(row.get("containerId"))
    }
    widget_by_id = {
        _text(row.get("widgetId")): row
        for row in widget_statuses
        if isinstance(row, dict) and _text(row.get("widgetId"))
    }
    descriptor_by_widget_id: dict[str, dict[str, Any]] = {}

    def collect_widget_descriptors(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                collect_widget_descriptors(item)
            return
        if not isinstance(value, dict):
            return
        for widget in _list(value.get("widgetList")):
            widget_data = _dict(widget)
            widget_id = _text(widget_data.get("widgetId"))
            descriptor = _dict(widget_data.get("fieldDescriptor"))
            if widget_id and descriptor:
                descriptor_by_widget_id[widget_id] = descriptor
        for key in ("children", "pages", "tabs", "nodes", "items"):
            collect_widget_descriptors(value.get(key))

    collect_widget_descriptors(tree)

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        node_type = _text(value.get("type") or value.get("containerType")).lower()
        if node_type == "field":
            widget_id = _text(value.get("widgetId") or f"field.{_text(value.get('name'))}")
            status = widget_by_id.get(widget_id)
            if isinstance(status, dict):
                descriptor = _dict(descriptor_by_widget_id.get(widget_id))
                readonly_properties = _text(descriptor.get("fieldType")).lower() == "properties"
                if ".occ." not in widget_id:
                    present, constraint = _field_modifier_constraint(value, "invisible")
                    if present:
                        verdict = _evaluate_action_modifier(constraint, record, strict=True)
                        if verdict is True:
                            status["visible"] = False
                            status.setdefault("reasonCode", "NATIVE_MODIFIER_INVISIBLE")
                        elif verdict is False:
                            status["visible"] = True
                            if status.get("reasonCode") in {"NATIVE_MODIFIER_INVISIBLE", "NATIVE_MODIFIER_UNRESOLVED"}:
                                status.pop("reasonCode", None)
                        else:
                            status["visible"] = False
                            status["disabled"] = True
                            status["reasonCode"] = "NATIVE_MODIFIER_UNRESOLVED"
                    for key in ("children", "pages", "tabs", "nodes", "items"):
                        visit(value.get(key))
                    return
                _, invisible = _field_modifier_verdict(value, "invisible", record)
                _, column_invisible = _field_modifier_verdict(value, "column_invisible", record)
                _, readonly = _field_modifier_verdict(value, "readonly", record)
                _, required = _field_modifier_verdict(value, "required", record)
                unresolved = any(item is None for item in (invisible, column_invisible, readonly, required))
                # Re-evaluate dynamic modifiers without discarding fixed field constraints.
                status["visible"] = (
                    descriptor.get("invisible") is not True and invisible is False and column_invisible is False
                )
                status["readonly"] = (
                    descriptor.get("readonly") is True or readonly_properties or readonly is not False
                )
                status["required"] = descriptor.get("required") is True or required is not False
                status["disabled"] = unresolved
                status["auth"] = "none" if not status["visible"] else "read" if status["readonly"] or unresolved else "edit"
                if unresolved:
                    status["reasonCode"] = "NATIVE_MODIFIER_UNRESOLVED"
                elif not status["visible"]:
                    status["reasonCode"] = "NATIVE_MODIFIER_INVISIBLE"
                elif status.get("reasonCode") in {"NATIVE_MODIFIER_INVISIBLE", "NATIVE_MODIFIER_UNRESOLVED"}:
                    status.pop("reasonCode", None)
        else:
            present, constraint = _field_modifier_constraint(value, "invisible")
            if present:
                verdict = _evaluate_action_modifier(constraint, record, strict=True)
                container_id = _text(value.get("containerId"))
                status = container_by_id.get(container_id)
                if isinstance(status, dict):
                    if verdict is True:
                        status["visible"] = False
                        status.setdefault("reasonCode", "NATIVE_MODIFIER_INVISIBLE")
                    elif verdict is False:
                        status["visible"] = True
                        if status.get("reasonCode") in {"NATIVE_MODIFIER_INVISIBLE", "NATIVE_MODIFIER_UNRESOLVED"}:
                            status.pop("reasonCode", None)
                    else:
                        status["visible"] = False
                        status["disabled"] = True
                        status["reasonCode"] = "NATIVE_MODIFIER_UNRESOLVED"
        for key in ("children", "pages", "tabs", "nodes", "items"):
            visit(value.get(key))

    visit(tree)
    status_contract["containerStatus"] = container_statuses
    status_contract["widgetStatus"] = widget_statuses
    return {
        "owner": "R1",
        "paths": (
            "statusContract/containerStatus",
            "statusContract/widgetStatus",
        ),
        "patches": {"statusContract": status_contract},
    }


def hydrate_final_layout_modifier_status(contract: dict[str, Any]) -> None:
    """Apply final layout visibility before the R2 authorization pass."""
    if not isinstance(contract, dict):
        return
    layout_contract = _dict(contract.get("layoutContract"))
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        status_contract = {}
        contract["statusContract"] = status_contract
    result = _produce_final_layout_modifier_status(
        layout_contract,
        status_contract,
        native_modifier_values(contract),
    )
    status_patch = result["patches"]["statusContract"]
    status_contract["containerStatus"] = _sync_dict_rows(
        status_contract.get("containerStatus"),
        status_patch["containerStatus"],
    )
    status_contract["widgetStatus"] = _sync_dict_rows(
        status_contract.get("widgetStatus"),
        status_patch["widgetStatus"],
    )
    _enforce_action_authorization_visibility(contract)


def _append_action_schema(contract: dict[str, Any], actions: dict[str, Any], *, source_widget_id: str) -> None:
    for key, row in actions.items():
        action_key = _stable_id(key, "action")
        action_id = f"action.{action_key}"
        source_row = _dict(row)
        allowed = source_row.get("allowed") is not False
        enabled = source_row.get("enabled") is not False
        disabled = source_row.get("disabled") is True or not allowed or not enabled
        authorization_hidden = source_row.get("authorization_allowed") is False
        reason_code = (
            "ACTION_NOT_AUTHORIZED"
            if authorization_hidden
            else _text(source_row.get("reason_code") or source_row.get("reasonCode"), "ACTION_NOT_ALLOWED")
        )
        reason_message = _text(
            source_row.get("reason_message")
            or source_row.get("reasonMessage")
            or source_row.get("blocked_message")
            or source_row.get("blockedMessage")
        )
        reason_payload = {
            "reasonCode": reason_code,
            **({"reasonMessage": reason_message} if reason_message else {}),
        }
        contract["actionContract"]["actionRuleList"].append(
            {
                "actionId": action_id,
                "actionKey": action_key,
                "sourceActionKey": action_key,
                "label": _text(source_row.get("label") or source_row.get("name") or source_row.get("title"), action_key),
                "intent": _text(source_row.get("intent"), "ui.contract"),
                "target": deepcopy(_dict(source_row.get("target"))),
                "button": deepcopy(_dict(source_row.get("button"))),
                "triggerType": "click",
                "sourceWidgetId": source_widget_id,
                "targetIds": [],
                "dispatchMode": "server",
                "targetScope": "page",
                "refreshMode": "partial",
                "sourceChannel": _text(source_row.get("sourceChannel") or source_row.get("source_channel"), "contract_action"),
                **({
                    "authorizationAllowed": source_row.get("authorization_allowed"),
                } if isinstance(source_row.get("authorization_allowed"), bool) else {}),
                **({
                    "businessAvailable": source_row.get("business_available"),
                } if isinstance(source_row.get("business_available"), bool) else {}),
                "allowed": allowed,
                "enabled": enabled,
                "disabled": disabled,
                **(reason_payload if disabled or authorization_hidden else {}),
            }
        )
        contract["statusContract"]["buttonStatus"].append({
            "btnId": f"btn.{action_key}",
            "visible": not authorization_hidden and source_row.get("visible") is not False,
            "disabled": disabled,
            **(reason_payload if disabled or authorization_hidden else {}),
        })


def _native_layout_button_authority(action: dict[str, Any]) -> dict[str, Any] | None:
    """Publish the entitlement verdict the native form view already decided.

    A declared native form-layout button only reaches the contract because the
    native view composition kept it for the acting user: Odoo resolves
    ``get_view`` per user and removes every node whose declared ``groups`` that
    user does not satisfy.  The authoritative native occurrence identity
    (``native_identity.authoritative`` plus a ``native_locator``) is therefore
    the owner's declaration that this button belongs to the acting user's view,
    and the platform must publish that entitlement as the consumable verdict.

    Without it the action rule carries no ``allowed``/``enabled``/``disabled``
    facts, so the consumer's declared-consistency gate can only drop the action
    and a button the native client renders disappears from the product surface.
    Visibility in a record state stays with the declared ``invisible`` modifier
    and is never turned into a permission denial here.

    A node that still declares a group restriction is deliberately left
    unresolved (fail-closed) instead of being authorized by assumption.
    """
    identity = _dict(action.get("native_identity") or action.get("nativeIdentity"))
    if (
        identity.get("authoritative") is not True
        or not _text(identity.get("nativeLocator") or identity.get("native_locator"))
    ):
        return None
    declared_groups = (
        _dict(action.get("payload")).get("groups_xmlids")
        or action.get("groups_xmlids")
        or action.get("groups")
    )
    if _has_action_constraint_value(declared_groups):
        return None
    # An owner's explicit deny stays a deny; the platform only supplies the
    # entitlement evaluation the rule is missing, never overrides a verdict.
    declared_allowed = action.get("allowed") if isinstance(action.get("allowed"), bool) else None
    declared_enabled = action.get("enabled") if isinstance(action.get("enabled"), bool) else None
    granted = declared_allowed is not False and declared_enabled is not False
    return {
        "entitlement_evaluated": True,
        "authorization_allowed": granted,
        "allowed": granted,
        "enabled": granted,
        "disabled": not granted,
    }


def _governed_platform_action_group_rows(ui: dict[str, Any]) -> list[dict[str, Any]]:
    """Return only P0-local mode actions from their single governed carrier."""
    rows: list[dict[str, Any]] = []
    for raw_group in _list(ui.get("action_groups")):
        group = _dict(raw_group)
        authority = _dict(group.get("source_authority"))
        if not (
            authority.get("projection_only") is True
            and authority.get("no_business_fact_authority") is True
            and _text(authority.get("owner_layer")) == "business_view_orchestration"
        ):
            continue
        for raw_action in _list(group.get("actions")):
            action = _dict(raw_action)
            intent = _text(action.get("intent"))
            source_widget_id = _text(action.get("sourceWidgetId") or action.get("source_widget_id"))
            target_scope = _text(action.get("target_scope") or action.get("targetScope"))
            if not (
                intent.startswith("ui.")
                and target_scope in {"mode", "widget"}
                and (source_widget_id.startswith("mode.") or source_widget_id.startswith("field."))
            ):
                continue
            rows.append({
                **action,
                # ``mode`` is a PageAssembler-local orchestration scope.  It
                # maps to the closed V2 runtime scope; falling through the
                # generic normalizer would incorrectly promote it to page.
                "target_scope": "runtime" if target_scope == "mode" else "widget",
                "source_authority": authority,
                "_source_channel": "governed_platform_action_group",
                "_presentation_priority": 100,
                "_presentation_authority": "native_contract",
            })
    return rows


def _produce_ui_contract_actions(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    layout_snapshot: dict[str, Any],
    ui: dict[str, Any],
    *,
    source_widget_id: str,
    main_data: dict[str, Any] | None = None,
) -> SectionProducerResult:
    contract = {"layoutContract": deepcopy(_dict(layout_snapshot))}
    rows: list[dict[str, Any]] = []
    active_view_type = _text(ui.get("view_type") or _dict(ui.get("head")).get("view_type")).split(",")[0]
    if active_view_type == "list":
        active_view_type = "tree"
    active_view = _dict(_dict(ui.get("views")).get(active_view_type))
    form_view = _dict(_dict(ui.get("views")).get("form")) if active_view_type == "form" else {}
    form_meta = _dict(form_view.get("meta"))
    projection_identity = _dict(form_meta.get("projection_identity"))
    explicit_form_view = (
        active_view_type == "form"
        and _positive_int(projection_identity.get("source_view_id"), 0) > 0
    )

    def collect_native_layout_buttons(value: Any, *, parent_type: str = "") -> None:
        if isinstance(value, list):
            for item in value:
                collect_native_layout_buttons(item, parent_type=parent_type)
            return
        if not isinstance(value, dict):
            return
        node_type = _text(value.get("type") or value.get("kind")).lower()
        if node_type == "button":
            action = _dict(value.get("action"))
            if action and parent_type != "header" and _text(action.get("level")).lower() != "header":
                authority = _native_layout_button_authority(action) or {}
                native_region = (
                    "footer"
                    if parent_type == "footer"
                    else _text(action.get("level"), "body")
                )
                presentation = _dict(action.get("presentation"))
                presentation["region"] = native_region
                rows.append({
                    **action,
                    **authority,
                    "presentation": presentation,
                    "_source_channel": "native_form_layout_button",
                    "sourceWidgetId": _text(value.get("containerId"), "page.root"),
                })
        for child_key in ("children", "pages", "tabs", "nodes", "items"):
            collect_native_layout_buttons(value.get(child_key), parent_type=node_type)

    if active_view_type == "form":
        collect_native_layout_buttons(_dict(contract.get("layoutContract")).get("containerTree"))
        for source_channel, header_button_source in (
            ("native_form_header", form_view.get("header_buttons")),
            ("contract_header", ui.get("header_buttons")),
        ):
            for row in _list(header_button_source):
                if isinstance(row, dict):
                    rows.append({
                        **row,
                        "level": _text(row.get("level"), "header"),
                        "target_scope": _text(row.get("target_scope"), "header"),
                        "_source_channel": source_channel,
                    })
        for row in _list(form_view.get("stat_buttons")):
            if isinstance(row, dict):
                rows.append({
                    **row,
                    "level": _text(row.get("level"), "smart"),
                    "target_scope": _text(row.get("target_scope"), "page"),
                    "_source_channel": "native_form_stat",
                })
    for key, priority, authority in (
        ("buttons", 100, "native_contract"),
        ("business_actions", 300, "product_contract"),
        ("actions", 100, "native_contract"),
    ):
        for row in _list(active_view.get(key)):
            if isinstance(row, dict):
                rows.append({
                    **row,
                    "_source_channel": f"native_{active_view_type}_{key}",
                    "_presentation_priority": priority,
                    "_presentation_authority": authority,
                })
    for group in _list(active_view.get("action_groups")):
        for row in _list(_dict(group).get("actions")):
            if isinstance(row, dict):
                rows.append({
                    **row,
                    "_source_channel": f"native_{active_view_type}_action_group",
                    "_presentation_priority": 250,
                    "_presentation_authority": "product_contract",
                })
    active_view_toolbar = _dict(active_view.get("toolbar"))
    for slot in ("header", "sidebar", "footer"):
        for row in _list(active_view_toolbar.get(slot)):
            if isinstance(row, dict):
                rows.append({
                    **row,
                    "_source_channel": f"native_{active_view_type}_toolbar.{slot}",
                })
    if not explicit_form_view:
        # Without an effective native form carrier these top-level contract
        # rows are the only action source and retain their existing semantics.
        for key, priority, authority in (
            ("buttons", 100, "native_contract"),
            ("business_actions", 300, "product_contract"),
        ):
            for row in _list(ui.get(key)):
                if isinstance(row, dict):
                    source_kind = _text(_dict(row.get("source_authority")).get("kind"))
                    rows.append({
                        **row,
                        "_source_channel": (
                            "bound_model_action"
                            if source_kind == "odoo_native_bound_action_projection"
                            else key
                        ),
                        "_presentation_priority": priority,
                        "_presentation_authority": authority,
                    })
        toolbar = _dict(ui.get("toolbar"))
        for key in ("header", "sidebar", "footer"):
            for row in _list(toolbar.get(key)):
                if isinstance(row, dict):
                    rows.append({**row, "_source_channel": f"contract_toolbar.{key}"})
        for group in _list(ui.get("action_groups")):
            authority = _dict(_dict(group).get("source_authority"))
            if (
                authority.get("projection_only") is True
                and authority.get("no_business_fact_authority") is True
                and _text(authority.get("owner_layer")) == "business_view_orchestration"
            ):
                continue
            for row in _list(_dict(group).get("actions")):
                if isinstance(row, dict):
                    rows.append({
                        **row,
                        "_source_channel": "product_action_group",
                        "_presentation_priority": 250,
                        "_presentation_authority": "product_contract",
                    })
    else:
        # An effective native form already owns business buttons.  Only
        # explicitly bound Odoo actions and P0 projection-only controls may
        # enter from top-level carriers; ungoverned overlays fail closed.
        for row in _list(ui.get("buttons")):
            if not isinstance(row, dict):
                continue
            source_authority = _dict(row.get("source_authority"))
            source_kind = _text(source_authority.get("kind"))
            governed_projection = (
                source_authority.get("projection_only") is True
                and source_authority.get("no_business_fact_authority") is True
                and _text(source_authority.get("owner_layer")) == "business_view_orchestration"
            )
            if source_kind != "odoo_native_bound_action_projection" and not governed_projection:
                continue
            rows.append({
                **row,
                "_source_channel": (
                    "bound_model_action"
                    if source_kind == "odoo_native_bound_action_projection"
                    else "governed_platform_action"
                ),
                "_presentation_priority": 100,
                "_presentation_authority": "native_contract",
            })
    rows.extend(_governed_platform_action_group_rows(ui))
    binding_source_kind = "odoo_native_bound_action_projection"
    binding_sources = {}
    for row in rows:
        if _dict(row.get("source_authority")).get("kind") != binding_source_kind:
            continue
        payload = _dict(row.get("payload"))
        action_id = _positive_int(payload.get("server_action_id") or payload.get("action_id"), 0)
        if action_id:
            binding_sources.setdefault(action_id, row)

    normalized: list[dict[str, Any]] = []
    action_policies = _dict(ui.get("action_policies"))
    for row in rows:
        source_channel = _text(row.get("_source_channel"), "contract_action")
        native_identity = _dict(row.get("native_identity") or row.get("nativeIdentity"))
        if native_identity and native_identity.get("authoritative") is False:
            continue
        raw_key = _text(row.get("key") or row.get("name") or row.get("type") or row.get("string"), "action")
        key = _stable_id(raw_key, "action")
        policy = _dict(action_policies.get(raw_key) or action_policies.get(key))
        enabled_when = _dict(policy.get("enabled_when") or policy.get("enabledWhen"))
        kind = _text(row.get("kind") or row.get("type"))
        payload = _dict(row.get("payload"))
        # Match the partial Odoo toolbar row with the native model binding
        # before constructing its executor. Keep each carrier's own permission
        # and presentation facts for the existing fail-closed merge.
        action_id = _positive_int(payload.get("server_action_id") or payload.get("action_id"), 0)
        model_binding = not native_identity and (
            _dict(row.get("source_authority")).get("kind") == binding_source_kind
            or (
                row.get("source_group") in ("action", "relate")
                and action_id > 0
                and bool(_list(payload.get("binding_view_types")))
            )
        )
        binding = {}
        unresolved_binding = False
        if model_binding:
            source_channel = "bound_model_action"
            binding = binding_sources.get(action_id, {})
            binding_payload = _dict(binding.get("payload"))
            native_kind = {
                "ir.actions.act_window": "open",
                "ir.actions.server": "server",
                "ir.actions.act_url": "url",
                "ir.actions.report": "report",
            }.get(payload.get("native_type"))
            kind = _text(binding.get("kind")) or native_kind or (
                kind if _dict(row.get("source_authority")).get("kind") == binding_source_kind else ""
            )
            payload = {
                **payload,
                **{
                    field: binding_payload[field]
                    for field in (
                        "action_id", "server_action_id", "xml_id", "ref", "view_mode",
                        "context_raw", "domain_raw", "url", "target",
                    )
                    if field in binding_payload and binding_payload[field] is not None
                },
            }
            unresolved_binding = kind not in {"open", "server", "url", "report"} or (
                kind == "url" and not _text(payload.get("url"))
            )
        # Print bindings are refreshed at delivery, never window navigation.
        if kind == "report" or row.get("source_group") == "print" or payload.get("native_type") == "ir.actions.report":
            continue
        intent = _text(row.get("intent"))
        badge = _dict(row.get("badge"))
        display_label = _text(row.get("displayLabel") or row.get("display_label"))
        if badge and not display_label and main_data:
            badge_field = _text(badge.get("field") or badge.get("fieldCode"))
            badge_label = _text(badge.get("label"))
            count = _badge_count(main_data.get(badge_field)) if badge_field else None
            if count is not None and badge_label:
                display_label = f"{count}{badge_label}"
        permission_constraints = {
            constraint_key: deepcopy(
                policy.get(constraint_key)
                if policy.get(constraint_key) is not None
                else enabled_when.get(constraint_key)
                if enabled_when.get(constraint_key) is not None
                else payload.get(constraint_key)
                if payload.get(constraint_key) is not None
                else row.get(constraint_key)
            )
            for constraint_key in (
                "required_groups", "required_groups_xmlids", "groups", "groups_id", "groups_xmlids",
                "allowed_roles", "allowed_role_codes",
                "allowed_users", "allowed_user_ids", "required_users", "required_user_ids",
                "required_user_id", "required_user",
            )
            if (
                policy.get(constraint_key) is not None
                or enabled_when.get(constraint_key) is not None
                or payload.get(constraint_key) is not None
                or row.get(constraint_key) is not None
            )
        }
        permission_constraints = {
            key: value for key, value in permission_constraints.items()
            if _has_action_constraint_value(value)
        }
        entitlement_evaluated = bool(
            policy.get("entitlement_evaluated")
            or row.get("entitlement_evaluated")
        )
        explicit_permission_verdict = any(
            isinstance(source.get(key), bool)
            for source in (policy, row)
            for key in ("allowed", "enabled")
        )
        permission_unresolved = bool(permission_constraints) and (
            not entitlement_evaluated or not explicit_permission_verdict
        )
        execution_scope = _text(row.get("execution_scope"), "record")
        if unresolved_binding:
            action_intent = "ui.contract"
            target = {}
            button = {}
        elif kind == "server" or payload.get("server_action_id"):
            action_intent = "execute_button"
            target = {}
            button = {
                "name": (
                    _text(binding.get("name") or binding.get("key") or action_id)
                    if model_binding else _text(row.get("name") or row.get("key"), key)
                ),
                "type": "server_action",
                "server_action_id": payload.get("server_action_id") or (action_id if model_binding else None),
                "xml_id": payload.get("xml_id"),
            }
        elif (
            kind in {"open", "url"}
            or intent in {"open", "url"}
            or _positive_int(row.get("action_id"), 0)
            or any(payload.get(key) for key in ("action_id", "ref", "xml_id", "url", "route"))
        ):
            action_intent = "ui.contract"
            raw_action_ref = payload.get("ref") or row.get("ref")
            raw_action_xmlid = payload.get("xml_id") or row.get("xml_id")
            target = {
                "action_id": payload.get("action_id") or row.get("action_id"),
                "action_ref": raw_action_ref,
                "xml_id": raw_action_xmlid,
                "menu_id": payload.get("menu_id") or row.get("menu_id"),
                "model": binding.get("target_model") or row.get("target_model") or payload.get("res_model") or row.get("model"),
                "view_type": _text(payload.get("view_mode"), "tree").split(",")[0],
                "domain_raw": payload.get("domain_raw"),
                "context_raw": payload.get("context_raw"),
                "url": payload.get("url"),
                "route": payload.get("route") or row.get("route"),
                "target": payload.get("target") or _dict(binding.get("params")).get("target"),
            }
            # A native ``<button type="action">`` declaration is an Odoo
            # window-action button on *every* native form carrier (page header,
            # form body layout, stat button); the declaration is the authority,
            # never the carrier's channel name.  Such a button executes inside
            # the current record authority and is not a menu route, so the
            # platform must preserve the Odoo action-button identity for the
            # governed ``execute_button`` adapter, which re-authorizes the
            # action against this very contract rule.  Flattening it into an
            # unauthorised ``/a/:id`` navigation, or dropping the identity and
            # leaving an unresolvable ``open`` row, is what silently broke the
            # declared button.  A model-bound projection keeps the same identity.
            declared_window_action_button = _text(payload.get("type")).lower() == "action"
            action_button = (
                (model_binding and kind == "open")
                or (
                    source_channel.startswith("native_form_")
                    and declared_window_action_button
                )
            )
            button = ({
                "name": _text(
                    target.get("action_id")
                    or target.get("action_ref")
                    or target.get("xml_id")
                ),
                "type": "action",
            } if action_button else {})
            if action_button:
                action_intent = "execute_button"
            if action_button or (model_binding and kind == "url"):
                execution_scope = "navigation"
        else:
            action_intent = _text(row.get("intent"), "execute_button")
            target = deepcopy(_dict(row.get("target")))
            button = {
                "name": _text(
                    row.get("name")
                    or row.get("button_name")
                    or row.get("method_name")
                    or payload.get("method"),
                    key,
                ),
                "type": _text(
                    row.get("type")
                    or row.get("button_type")
                    or payload.get("type"),
                    "object",
                ),
            }
        normalized.append(
            {
                "key": key,
                "label": _text(
                    policy.get("label")
                    or row.get("label")
                    or row.get("string")
                    or row.get("name"),
                    key,
                ),
                "displayLabel": display_label,
                "intent": action_intent,
                "target": target,
                "button": button,
                "execution_scope": execution_scope,
                "badge": badge or None,
                "sourceWidgetId": _text(row.get("sourceWidgetId") or row.get("source_widget_id")),
                "target_scope": _text(row.get("target_scope") or row.get("level"), "page"),
                "trigger": _text(row.get("trigger"), "click"),
                "visible": deepcopy(row.get("visible")),
                "modifiers": deepcopy(row.get("modifiers")),
                "invisible": deepcopy(row.get("invisible")),
                "visible_profiles": deepcopy(
                    policy.get("visible_profiles")
                    if "visible_profiles" in policy
                    else row.get("visible_profiles")
                ),
                "presentation": deepcopy(policy.get("presentation") or row.get("presentation")),
                "action_safety": deepcopy(policy.get("action_safety") or row.get("action_safety")),
                "allowed": False if unresolved_binding or permission_unresolved or policy.get("allowed") is False or row.get("allowed") is False else row.get("allowed", policy.get("allowed")),
                "enabled": False if unresolved_binding or permission_unresolved or policy.get("enabled") is False or row.get("enabled") is False else row.get("enabled", policy.get("enabled")),
                "disabled": True if policy.get("disabled") is True or row.get("disabled") is True else row.get("disabled", policy.get("disabled")),
                "business_available": row.get("business_available"),
                "authorization_allowed": row.get("authorization_allowed"),
                "reason_code": (
                    policy.get("reason_code")
                    or policy.get("disabled_reason_code")
                    or row.get("reason_code")
                    or row.get("disabled_reason_code")
                    or ("NATIVE_ACTION_BINDING_UNRESOLVED" if unresolved_binding else "")
                    or ("ACTION_PERMISSION_UNRESOLVED" if permission_unresolved else "")
                ),
                "permission_constraints": permission_constraints,
                "entitlement_evaluated": entitlement_evaluated,
                "source_channel": source_channel,
                "presentation_priority": _positive_int(
                    policy.get("presentation_priority")
                    or row.get("presentation_priority")
                    or row.get("_presentation_priority")
                    or (300 if policy.get("label") or policy.get("presentation") else 0),
                    100,
                ),
                "presentation_authority": _text(
                    policy.get("presentation_authority")
                    or row.get("presentation_authority")
                    or row.get("_presentation_authority")
                    or ("product_contract" if policy.get("label") or policy.get("presentation") else ""),
                    "native_contract",
                ),
                "native_identity": deepcopy(native_identity),
                "action_semantics": _row_declared_action_semantics(row, policy),
                **_declared_action_input_contract(row),
            }
        )
    return _produce_appended_actions(
        action_snapshot,
        status_snapshot,
        normalized,
        source_widget_id=source_widget_id,
    )


def _append_ui_contract_actions(
    contract: dict[str, Any],
    ui: dict[str, Any],
    *,
    source_widget_id: str,
    main_data: dict[str, Any] | None = None,
) -> None:
    result = _produce_ui_contract_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("layoutContract")),
        ui,
        source_widget_id=source_widget_id,
        main_data=main_data,
    )
    _apply_appended_actions(contract, result)


# The published vocabulary of a declared action purpose
# (`docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json`,
# `$defs.actionRule.actionSemantics`).  The platform only *carries* a business
# owner's declaration; it never derives a purpose from a method name, a label or
# a button position.
# The declared action-semantics vocabulary has exactly one authority
# (`action_semantics_vocabulary`); the published schema and the Web consumer are
# projections a guard compares against it.  A local copy here would re-create
# the drift that import removes.
DECLARED_ACTION_SEMANTICS_KINDS = ACTION_SEMANTICS_KINDS
DECLARED_ACTION_SEMANTICS_PURPOSES = ACTION_SEMANTICS_PURPOSES
DECLARED_ACTION_SEMANTICS_EXECUTORS = ACTION_SEMANTICS_EXECUTORS
DECLARED_ACTION_SEMANTICS_OPERATIONS = ACTION_SEMANTICS_OPERATIONS


def declared_action_semantics(value: Any) -> dict[str, Any] | None:
    """Return a schema-valid declared action purpose, or ``None``.

    A declaration outside the published vocabulary is dropped so the action
    stays visibly undeclared.  It must never enter the delivered contract as if
    it were an approved business meaning, and the platform must not fill the gap
    with a guess of its own.
    """
    declared = _dict(value)
    if declared.get("conflict") is True:
        return {"conflict": True}
    kind = _text(declared.get("kind")).lower()
    purpose = _text(declared.get("purpose")).lower()
    executor = _text(declared.get("executor")).lower()
    origin = _text(declared.get("origin"))
    if (
        kind not in DECLARED_ACTION_SEMANTICS_KINDS
        or purpose not in DECLARED_ACTION_SEMANTICS_PURPOSES
        or executor not in DECLARED_ACTION_SEMANTICS_EXECUTORS
        or not action_semantics_purpose_is_declared(kind, purpose, executor)
        or not origin
    ):
        # A combination outside the vocabulary is dropped here instead of being
        # published: it would look declared while every terminal discards it,
        # which is precisely the silent gap this has to expose.
        return None
    semantics = {"kind": kind, "purpose": purpose, "executor": executor, "origin": origin}
    operation = _text(declared.get("operation")).lower()
    if operation in DECLARED_ACTION_SEMANTICS_OPERATIONS:
        semantics["operation"] = operation
    return semantics


def _row_declared_action_semantics(
    row: dict[str, Any],
    policy: dict[str, Any],
) -> dict[str, Any] | None:
    """The purpose the action's owner declared for this occurrence.

    The declaration travels either as a direct row field or inside the declared
    business action that the owning module attached to the same native button.
    Both are declarations by the same authority; neither is inferred here.
    """
    business_action = _dict(row.get("business_action") or row.get("businessAction"))
    for candidate in (
        policy.get("action_semantics") or policy.get("actionSemantics"),
        row.get("action_semantics") or row.get("actionSemantics"),
        business_action.get("action_semantics") or business_action.get("actionSemantics"),
    ):
        declared = declared_action_semantics(candidate)
        if declared:
            return declared
    return None


def _default_native_row_open(row: dict[str, Any], target: dict[str, Any]) -> bool:
    return (
        _text(row.get("intent"), "open").lower() == "open"
        and _text(target.get("view_type")).lower() == "form"
        and not any(target.get(key) for key in (
            "record_entry", "entry_target", "action_id", "action_ref", "xml_id",
            "url", "route", "target", "scene_key", "sceneKey",
        ))
    )


def _complete_native_row_record_entry(
    contract: dict[str, Any],
    ui: dict[str, Any],
    row: dict[str, Any],
    target: dict[str, Any],
    *,
    source: dict[str, Any] | None = None,
) -> None:
    """Complete the default native row-open target from declared page facts.

    Native tree/kanban rows publish an ``open`` action whose target identifies
    the form View but no record instance. The page model, Action identity, active
    menu and model write authority are already declared facts of the same
    contract. Publishing their record-entry projection removes the frontend's
    former need to synthesize ``/f|/r/<model>/<row.id>`` from presentation state.
    Explicit action, route, scene, URL and record-entry targets remain untouched.
    """

    if not _default_native_row_open(row, target):
        return

    page_info = _dict(contract.get("pageInfo"))
    native_action = _dict(contract.get("nativeActionContract"))
    action_identity = _dict(native_action.get("identity"))
    source_row = _dict(source)
    source_action = _dict(source_row.get("action") or ui.get("action"))
    source_head = _dict(source_row.get("head") or ui.get("head"))
    model = _text(action_identity.get("model") or page_info.get("model") or source_row.get("model"))
    action_id = _positive_int(
        action_identity.get("actionId")
        or source_head.get("action_id")
        or source_head.get("actionId")
        or source_row.get("action_id")
        or source_row.get("actionId")
        or source_action.get("id")
        or source_action.get("action_id")
        or source_action.get("actionId"),
        0,
    )
    global_status = _dict(_dict(contract.get("statusContract")).get("globalStatus"))
    write_authority = _dict(global_status.get("effectiveRecordCapabilities")).get("write")
    if not isinstance(write_authority, bool):
        write_authority = _dict(global_status.get("modelRights")).get("write")
    if not model or not action_id or not isinstance(write_authority, bool):
        return

    source_context = _dict(_ui_source_context(source_row, ui).get("context"))
    menu_id = _positive_int(source_context.get("active_menu_id"), 0)
    if not menu_id:
        menu_id = _positive_int(
            source_head.get("menu_id")
            or source_head.get("menuId")
            or source_row.get("menu_id")
            or source_row.get("menuId")
            or source_action.get("menu_id")
            or source_action.get("menuId"),
            0,
        )
    if not menu_id:
        entry_refs = [
            item for item in _list(native_action.get("entryRefs"))
            if isinstance(item, dict) and _text(item.get("kind")) == "menu"
        ]
        menu_id = _positive_int(entry_refs[0].get("menuId") if entry_refs else 0, 0)

    target["model"] = model
    target["action_id"] = action_id
    if menu_id:
        target["menu_id"] = menu_id
    target["record_entry"] = {
        "model": model,
        "record_id": "${id}",
        "entry_intent": "open",
        "model_write_authority": write_authority,
        "action_id": action_id,
        **({"menu_id": menu_id} if menu_id else {}),
    }


def _complete_native_list_primary_field(
    page_info_snapshot: dict[str, Any],
    layout_snapshot: dict[str, Any],
    source: dict[str, Any],
) -> SectionProducerResult:
    """Produce the declared native Kanban title when a profile is present."""
    page_info = _dict(page_info_snapshot)
    patches: dict[str, dict[str, Any]] = {}
    if _text(page_info.get("viewType")).lower() == "kanban":
        layout = deepcopy(_dict(layout_snapshot))
        profile = _dict(layout.get("listProfile"))
        columns = [
            _text(value)
            for value in _list(profile.get("columns"))
            if _text(value)
        ]
        if profile and not _text(profile.get("primary_field")) and columns:
            source_profile = _dict(source.get("list_profile"))
            kanban_view = _dict(_dict(source.get("views")).get("kanban"))
            kanban_profile = _dict(kanban_view.get("kanban_profile"))
            primary_fields = [
                _text(value)
                for value in _list(kanban_profile.get("primary_fields"))
                if _text(value)
            ]
            candidates = (
                _text(source_profile.get("primary_field")),
                _text(source_profile.get("title_field")),
                _text(kanban_profile.get("title_field")),
                *(primary_fields[:1]),
                "name",
                columns[0],
            )
            primary_field = next(
                (value for value in candidates if value and value in columns),
                "",
            )
            if primary_field:
                profile["primary_field"] = primary_field
                if not _text(profile.get("row_primary")):
                    profile["row_primary"] = primary_field
                patches = {
                    "layoutContract": {"listProfile": profile},
                }
    return {
        "owner": "C1",
        "paths": ("layoutContract/listProfile",),
        "patches": patches,
    }


def _row_open_view_available(contract: dict[str, Any]) -> bool:
    native_action = _dict(contract.get("nativeActionContract"))
    if not native_action:
        return True
    view_set = _dict(native_action.get("viewSet"))
    for view in _list(view_set.get("orderedViews")):
        row = _dict(view)
        if _text(row.get("viewType")).lower() != "form":
            continue
        if _text(row.get("projectionStatus")).lower() == "blocked":
            continue
        if _text(row.get("rendererStatus")).lower() == "unsupported":
            continue
        return True
    return False


def _produce_ui_contract_row_actions(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    page_info_snapshot: dict[str, Any],
    native_action_snapshot: dict[str, Any],
    ui: dict[str, Any],
    *,
    source: dict[str, Any] | None = None,
) -> SectionProducerResult:
    contract = {
        "pageInfo": deepcopy(_dict(page_info_snapshot)),
        "nativeActionContract": deepcopy(_dict(native_action_snapshot)),
        "statusContract": deepcopy(_dict(status_snapshot)),
    }
    views = _dict(ui.get("views"))
    rows: list[dict[str, Any]] = []
    active_view_type = _text(_dict(contract.get("pageInfo")).get("viewType")).lower()
    active_view_type = "tree" if active_view_type in {"tree", "list"} else active_view_type
    view = _dict(views.get(active_view_type))
    for row in _list(view.get("row_actions")):
        if isinstance(row, dict):
            rows.append({**row, "_source_channel": f"native_{active_view_type}_row_action"})
    if (
        not rows
        and active_view_type in {"calendar", "hierarchy", "activity"}
        and _row_open_view_available(contract)
    ):
        rows.append({
            "key": "open_form",
            "name": "open_form",
            "label": "打开",
            "intent": "open",
            "kind": "open",
            "trigger": "row_click",
            "level": "row",
            "target": {"view_type": "form"},
            "_source_channel": f"contract_{active_view_type}_row_action",
        })
    normalized: list[dict[str, Any]] = []
    action_policies = _dict(ui.get("action_policies"))
    for row in rows:
        native_identity = _dict(row.get("native_identity") or row.get("nativeIdentity"))
        if native_identity and native_identity.get("authoritative") is False:
            continue
        raw_key = _text(row.get("key") or row.get("name") or row.get("intent"), "row_action")
        key = _stable_id(raw_key, "row_action")
        if key == "open_form" and not _row_open_view_available(contract):
            continue
        policy = _dict(action_policies.get(raw_key) or action_policies.get(key))
        enabled_when = _dict(policy.get("enabled_when") or policy.get("enabledWhen"))
        kind = _text(row.get("kind") or row.get("type")).lower()
        intent = _text(row.get("intent")).lower()
        payload = _dict(row.get("payload"))
        permission_constraints = {
            constraint_key: deepcopy(
                policy.get(constraint_key)
                if policy.get(constraint_key) is not None
                else enabled_when.get(constraint_key)
                if enabled_when.get(constraint_key) is not None
                else payload.get(constraint_key)
                if payload.get(constraint_key) is not None
                else row.get(constraint_key)
            )
            for constraint_key in (
                "required_groups", "required_groups_xmlids", "groups", "groups_id", "groups_xmlids",
                "allowed_roles", "allowed_role_codes",
                "allowed_users", "allowed_user_ids", "required_users", "required_user_ids",
                "required_user_id", "required_user",
            )
            if (
                policy.get(constraint_key) is not None
                or enabled_when.get(constraint_key) is not None
                or payload.get(constraint_key) is not None
                or row.get(constraint_key) is not None
            )
        }
        permission_constraints = {
            key: value for key, value in permission_constraints.items()
            if _has_action_constraint_value(value)
        }
        entitlement_evaluated = bool(
            policy.get("entitlement_evaluated")
            or payload.get("entitlement_evaluated")
            or row.get("entitlement_evaluated")
        )
        explicit_permission_verdict = any(
            isinstance(source.get(verdict_key), bool)
            for source in (policy, payload, row)
            for verdict_key in ("allowed", "enabled")
        )
        # Explicit native collection configuration consumes the same effective
        # write right as execute_button. Unresolved group clauses stay denied.
        if (row.get("execution_scope") == "recordset" and kind == "object"
                and not permission_constraints):
            rights = _dict(_dict(_dict(ui.get("permissions")).get("effective")).get("rights"))
            if isinstance(rights.get("write"), bool):
                row = dict(row)
                allowed = rights["write"] and row.get("allowed") is not False
                row.update(allowed=allowed, enabled=allowed and row.get("enabled") is not False,
                           disabled=not allowed or row.get("disabled") is True)
                entitlement_evaluated = True
                explicit_permission_verdict = True
        permission_unresolved = bool(permission_constraints) and (
            not entitlement_evaluated or not explicit_permission_verdict
        )
        if kind == "server" or payload.get("server_action_id"):
            target = {}
            button = {
                "name": _text(row.get("name") or row.get("key"), key),
                "type": "server_action",
                "server_action_id": payload.get("server_action_id"),
                "xml_id": payload.get("xml_id"),
            }
        elif (
            kind in {"open", "url"}
            or intent in {"open", "url"}
            or _positive_int(row.get("action_id"), 0)
            or any(payload.get(candidate) for candidate in ("action_id", "ref", "xml_id", "url", "route"))
        ):
            target = {
                "action_id": payload.get("action_id") or row.get("action_id"),
                "action_ref": payload.get("ref") or row.get("ref"),
                "xml_id": payload.get("xml_id") or row.get("xml_id"),
                "model": row.get("target_model") or row.get("model"),
                "view_type": _text(payload.get("view_mode"), "form").split(",")[0],
                "domain_raw": payload.get("domain_raw"),
                "context_raw": payload.get("context_raw"),
                "url": payload.get("url"),
                "route": payload.get("route") or row.get("route"),
                "target": payload.get("target"),
            }
            button = {}
            _complete_native_row_record_entry(contract, ui, row, target, source=source)
        else:
            target = deepcopy(_dict(row.get("target")))
            button = deepcopy(_dict(row.get("button")))
            button.setdefault(
                "name",
                _text(
                    row.get("name")
                    or row.get("button_name")
                    or row.get("method_name")
                    or payload.get("method"),
                    key,
                ),
            )
            button.setdefault(
                "type",
                _text(
                    row.get("type")
                    or row.get("button_type")
                    or payload.get("type"),
                    "object",
                ),
            )
        source_channel = _text(
            row.get("_source_channel"), "native_row_action"
        )
        action_intent = _text(row.get("intent"), "open").lower()
        if (
            source_channel.startswith("native_")
            and not native_identity
            and action_intent in {"open", "url"}
            and not button
        ):
            # Generic row navigation has no native button occurrence. Publish it
            # as contract-derived behavior instead of mislabelling it as a
            # native action authority.
            source_channel = source_channel.replace(
                "native_", "contract_", 1
            )
        normalized.append({
            "key": key,
            "name": row.get("name") or key,
            "label": _text(row.get("label") or row.get("string") or row.get("name"), key),
            "intent": _text(row.get("intent"), "open"),
            "target": target,
            "button": button,
            "trigger": _text(row.get("trigger") or row.get("display_mode"), "row_click"),
            "level": _text(row.get("level"), "row"),
            "target_scope": _text(row.get("target_scope"), "row"),
            "execution_scope": _text(row.get("execution_scope"), "record"),
            "visible": deepcopy(row.get("visible")),
            "modifiers": deepcopy(row.get("modifiers")),
            "invisible": deepcopy(row.get("invisible")),
            "visible_profiles": deepcopy(row.get("visible_profiles")),
            "presentation": deepcopy(row.get("presentation")),
            "action_safety": deepcopy(row.get("action_safety")),
            "allowed": False if permission_unresolved or policy.get("allowed") is False or row.get("allowed") is False else row.get("allowed", policy.get("allowed")),
            "enabled": False if permission_unresolved or policy.get("enabled") is False or row.get("enabled") is False else row.get("enabled", policy.get("enabled")),
            "disabled": True if policy.get("disabled") is True or row.get("disabled") is True else row.get("disabled", policy.get("disabled")),
            "reason_code": (
                policy.get("reason_code")
                or policy.get("disabled_reason_code")
                or row.get("reason_code")
                or row.get("disabled_reason_code")
                or ("ACTION_PERMISSION_UNRESOLVED" if permission_unresolved else "")
            ),
            "permission_constraints": permission_constraints,
            "entitlement_evaluated": entitlement_evaluated,
            "source_channel": source_channel,
            "presentation_authority": _text(row.get("presentation_authority"), "native_contract"),
            "presentation_priority": _positive_int(row.get("presentation_priority"), 100),
            "native_identity": deepcopy(native_identity),
        })
    return _produce_appended_actions(
        action_snapshot,
        status_snapshot,
        normalized,
        source_widget_id="page.row",
    )


def _append_ui_contract_row_actions(
    contract: dict[str, Any],
    ui: dict[str, Any],
    *,
    source: dict[str, Any] | None = None,
) -> None:
    result = _produce_ui_contract_row_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        _dict(contract.get("nativeActionContract")),
        ui,
        source=source,
    )
    _apply_appended_actions(contract, result)


def _sync_contract_value(current_value: Any, computed_value: Any) -> Any:
    """Apply detached section results without replacing stable container identities."""
    if isinstance(current_value, dict) and isinstance(computed_value, dict):
        for key in list(current_value):
            if key not in computed_value:
                current_value.pop(key)
        for key, value in computed_value.items():
            if key in current_value:
                current_value[key] = _sync_contract_value(
                    current_value[key],
                    value,
                )
            else:
                current_value[key] = value
        return current_value
    if isinstance(current_value, list) and isinstance(computed_value, list):
        common_length = min(len(current_value), len(computed_value))
        for index in range(common_length):
            current_value[index] = _sync_contract_value(
                current_value[index],
                computed_value[index],
            )
        if len(current_value) > len(computed_value):
            del current_value[common_length:]
        elif len(computed_value) > len(current_value):
            current_value.extend(computed_value[common_length:])
        return current_value
    return computed_value


def _produce_collection_layout_policy(
    page_info_snapshot: dict[str, Any],
    layout_snapshot: dict[str, Any],
    source: dict[str, Any],
) -> SectionProducerResult:
    page_info = _dict(page_info_snapshot)
    view_type = _text(page_info.get("viewType")).lower()
    patches: dict[str, dict[str, Any]] = {}
    if view_type in {"tree", "list", "kanban"}:
        layout = _dict(layout_snapshot)
        list_profile = _dict(layout.get("listProfile"))
        if list_profile and not _dict(list_profile.get("preference_policy")):
            source_profile = _dict(source.get("list_profile"))
            declared_preference = _dict(source_profile.get("preference_policy"))
            columns = [
                _text(value)
                for value in _list(list_profile.get("columns"))
                if _text(value)
            ]
            profile = deepcopy(list_profile)
            profile["preference_policy"] = {
                "scope": "ui_only",
                "allow_visibility": True,
                "allow_order": view_type != "kanban",
                "allow_width": True,
                "locked_columns": [],
                **declared_preference,
                "must_request_columns": columns,
            }
            patches = {
                "layoutContract": {"listProfile": profile},
            }
    return {
        "owner": "C1",
        "paths": ("layoutContract/listProfile",),
        "patches": patches,
    }


def _produce_collection_visual_profiles(
    layout_snapshot: dict[str, Any],
    view_type: str,
    collection_view_snapshot: dict[str, Any],
) -> SectionProducerResult:
    layout = deepcopy(_dict(layout_snapshot))
    collection_view = _dict(collection_view_snapshot)
    changed = False
    if view_type == "kanban":
        kanban_block = _dict(collection_view.get("kanban"))
        qweb_semantics = _dict(
            kanban_block.get("template_semantics")
            or collection_view.get("template_semantics")
        )
        if qweb_semantics:
            profile = _dict(layout.get("listProfile"))
            existing_columns = [
                _text(value)
                for value in _list(profile.get("columns"))
                if _text(value)
            ]
            semantic_columns = [
                _text(value)
                for value in _list(
                    qweb_semantics.get("displayFieldNames")
                    or qweb_semantics.get("fieldNames")
                )
                if _text(value)
            ]
            profile["columns"] = list(
                dict.fromkeys([*semantic_columns, *existing_columns])
            )
            layout["listProfile"] = profile
            changed = True
    collection_presentation = _dict(
        collection_view.get("collection_presentation")
    )
    if collection_presentation:
        profile = _dict(layout.get("listProfile"))
        profile["collection_presentation"] = deepcopy(collection_presentation)
        profile["sourceAuthority"] = {
            "kind": "native_collection_presentation_projection",
            "authorities": [
                "ir.ui.view",
                "ir.model.fields",
                "ir.actions.act_window",
            ],
            "projection_only": True,
            "no_business_fact_authority": True,
            "runtime_carrier": "ui.contract.v2.layoutContract.listProfile",
        }
        layout["listProfile"] = profile
        changed = True
    if view_type == "activity":
        native_activity = _validated_activity_projection(collection_view)
        layout["activityProfile"] = {
            "activityTypeSlots": deepcopy(
                _dict(native_activity.get("activity_type_slots"))
            ),
            "deadlineSlots": deepcopy(
                _dict(native_activity.get("deadline_slots"))
            ),
            "assigneeSlots": deepcopy(
                _dict(native_activity.get("assignee_slots"))
            ),
            "fieldOccurrences": deepcopy(
                native_activity["field_occurrences"]
            ),
            "nativeAttrs": deepcopy(
                _dict(native_activity.get("native_attrs"))
            ),
            "nodeOccurrences": deepcopy(
                native_activity["node_occurrences"]
            ),
            "template": deepcopy(_dict(native_activity.get("template"))),
            "templateQwebPresent": bool(native_activity.get("template_qweb")),
            "actions": deepcopy(native_activity["actions"]),
            "actionCount": len(native_activity["actions"]),
            "sourceAuthority": {
                "kind": "native_activity_view_projection",
                "authorities": [
                    "ir.ui.view",
                    "ir.model.fields",
                    "ir.actions.act_window",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "runtime_carrier": "ui.contract.v2.layoutContract.activityProfile",
            },
        }
        changed = True
    if view_type == "calendar":
        native_calendar = _validated_calendar_projection(collection_view)
        layout["calendarProfile"] = {
            "dateStart": _text(native_calendar.get("date_start")),
            "dateStop": _text(native_calendar.get("date_stop")),
            "color": _text(native_calendar.get("color")),
            "defaultScale": _text(native_calendar.get("default_scale")),
            "eventOpenPopup": native_calendar.get("event_open_popup"),
            "fieldNames": [
                _text(row.get("name"))
                for row in _list(native_calendar.get("fields"))
                if isinstance(row, dict) and _text(row.get("name"))
            ],
            "nativeAttrs": deepcopy(
                _dict(native_calendar.get("native_attrs"))
            ),
            "sourceAuthority": {
                "kind": "native_calendar_view_projection",
                "authorities": [
                    "ir.ui.view",
                    "ir.model.fields",
                    "ir.actions.act_window",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "runtime_carrier": "ui.contract.v2.layoutContract.calendarProfile",
            },
        }
        changed = True
    return {
        "owner": "C1",
        "paths": (
            "layoutContract/listProfile",
            "layoutContract/activityProfile",
            "layoutContract/calendarProfile",
        ),
        "patches": (
            {"layoutContract": layout}
            if changed
            else {}
        ),
    }


def _evaluate_ui_carried_core(
    form_layout_snapshot: dict[str, Any],
    source_snapshot: dict[str, Any],
    fields_snapshot: list[Any],
    fields_by_name_snapshot: dict[str, dict[str, Any]],
    container_status_snapshot: list[Any],
    widget_status_snapshot: list[Any],
    *,
    layout_type: str,
    model: str,
    view_type: str,
    page_name: str,
    form_modifier_record: dict[str, Any],
) -> dict[str, Any]:
    form_layout = _dict(form_layout_snapshot)
    source = _dict(source_snapshot)
    fields = _list(fields_snapshot)
    fields_by_name = deepcopy(_dict(fields_by_name_snapshot))
    container_status = deepcopy(_list(container_status_snapshot))
    widget_status = deepcopy(_list(widget_status_snapshot))
    modifier_record = deepcopy(_dict(form_modifier_record))
    for field_name, modifiers in _dict(
        form_layout.get("field_modifiers")
    ).items():
        if not isinstance(modifiers, dict):
            continue
        normalized_name = _text(field_name)
        if not normalized_name:
            continue
        field_source = fields_by_name.setdefault(
            normalized_name,
            {"name": normalized_name},
        )
        for key in ("readonly", "required", "invisible", "column_invisible"):
            if key in modifiers and key not in field_source:
                field_source[key] = deepcopy(modifiers.get(key))
    layout_rows = (
        form_layout.get("layout")
        if isinstance(form_layout.get("layout"), list)
        else []
    )
    native_layout_rows = [
        deepcopy(row) for row in layout_rows if isinstance(row, dict)
    ]
    if not any(
        _text(row.get("type") or row.get("kind")).lower() == "header"
        for row in native_layout_rows
    ):
        header_buttons = []
        for button_source in (
            form_layout.get("header_buttons"),
            source.get("header_buttons"),
        ):
            if isinstance(button_source, list):
                header_buttons.extend(button_source)
        button_children = []
        for button in header_buttons:
            if not isinstance(button, dict):
                continue
            button_name = _text(
                button.get("name")
                or button.get("method")
                or _dict(button.get("payload")).get("method")
            )
            if not button_name:
                continue
            button_label = _text(
                button.get("label") or button.get("string") or button_name,
                button_name,
            )
            button_kind = _text(
                button.get("kind")
                or _dict(button.get("payload")).get("type"),
                "object",
            )
            button_children.append({
                "type": "button",
                "name": button_name,
                "label": button_label,
                "string": button_label,
                "buttonType": button_kind,
                "action": deepcopy(button),
            })
        if button_children:
            native_layout_rows.insert(0, {
                "type": "header",
                "children": button_children,
                "sourceAuthority": {
                    "kind": SOURCE_KIND,
                    "runtime_carrier": "ui_contract_form_header_buttons",
                    "no_business_fact_authority": True,
                },
            })
    form_subviews = _dict(form_layout.get("subviews"))
    form_structure_contract = deepcopy(
        _dict(
            source.get("formStructureContract")
            or source.get("form_structure_contract")
        )
    )
    if form_structure_contract:
        normalize_form_structure_contract_roles(form_structure_contract)
    form_structure_applied = False
    if layout_type == "form" and native_layout_rows:
        native_widget_status: list[dict[str, Any]] = []
        container_tree = _normalize_native_layout_nodes(
            native_layout_rows,
            fields_by_name,
            layout_type=layout_type,
            model=model,
            form_subviews=form_subviews,
            container_status=container_status,
            widget_status=native_widget_status,
            context=modifier_record,
        )
        widget_status = native_widget_status
        if form_structure_contract:
            form_structure_contract = _project_form_structure_to_layout(
                form_structure_contract,
                container_tree,
                set(fields_by_name),
            )
            _apply_form_structure_roles_to_tree(
                container_tree,
                form_structure_contract,
            )
            form_structure_applied = True
    elif layout_type == "form":
        container_id = "main.form"
        sheet_id = f"{container_id}.sheet"
        group_id = f"{container_id}.group"
        field_nodes = [
            _native_field_node(
                {"type": "field", "name": _text(field.get("name"), "")},
                _dict(field),
                layout_type=layout_type,
            )
            for field in fields[:60]
            if _text(field.get("name"))
        ]
        container_tree = [
            {
                "type": "sheet",
                "name": sheet_id,
                "containerId": sheet_id,
                "containerType": _formal_container_type("sheet"),
                "string": page_name,
                "label": page_name,
                "span": 12,
                "children": [
                    {
                        "type": "group",
                        "name": group_id,
                        "containerId": group_id,
                        "containerType": "group",
                        "string": page_name,
                        "label": page_name,
                        "children": field_nodes,
                        "widgetList": [
                            _field_widget(_dict(field), layout_type=layout_type)
                            for field in fields[:60]
                            if _text(field.get("name"))
                        ],
                    }
                ],
                "widgetList": [],
            }
        ]
        for widget in container_tree[0]["children"][0]["widgetList"]:
            widget_status.append(_field_status(
                next(
                    (
                        row
                        for row in fields
                        if _text(row.get("name"))
                        == _text(widget.get("fieldCode"))
                    ),
                    {},
                ),
                widget["widgetId"],
            ))
        container_status.extend([
            {
                "containerId": sheet_id,
                "visible": True,
                "disabled": False,
            },
            {
                "containerId": group_id,
                "visible": True,
                "disabled": False,
            },
        ])
        if form_structure_contract:
            form_structure_contract = _project_form_structure_to_layout(
                form_structure_contract,
                container_tree,
                set(fields_by_name),
            )
            _apply_form_structure_roles_to_tree(
                container_tree,
                form_structure_contract,
            )
            form_structure_applied = True
    else:
        container_id = "main.table"
        table_widgets = []
        for field in fields[:60]:
            widget = _field_widget(field, layout_type=layout_type)
            table_widgets.append(widget)
            widget_status.append(_field_status(field, widget["widgetId"]))
        container_tree = [
            {
                "type": "section",
                "name": container_id,
                "containerId": container_id,
                "containerType": "section",
                "string": page_name,
                "label": page_name,
                "span": 12,
                "styleToken": "tableSection",
                "children": [],
                "widgetList": table_widgets,
            }
        ]
        container_status.append({
            "containerId": container_id,
            "visible": True,
            "disabled": False,
        })
    from .layout_semantics import standardize_form_container_semantics
    standardize_form_container_semantics(
        container_tree,
        model=model,
        view_type=view_type,
        source=source,
    )
    return {
        "fieldsByName": fields_by_name,
        "formStructureContract": form_structure_contract,
        "formStructureApplied": form_structure_applied,
        "layoutResult": {
            "owner": "C1",
            "paths": ("layoutContract/containerTree",),
            "patches": {"layoutContract": {"containerTree": container_tree}},
        },
        "statusResult": {
            "owner": "R1",
            "paths": (
                "statusContract/containerStatus",
                "statusContract/widgetStatus",
            ),
            "patches": {
                "statusContract": {
                    "containerStatus": container_status,
                    "widgetStatus": widget_status,
                },
            },
        },
    }


def _apply_ui_carried_core_status(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("statusContract")
    if not patch:
        return
    status_contract = contract.get("statusContract")
    if not isinstance(status_contract, dict):
        status_contract = {}
        contract["statusContract"] = status_contract
    if "containerStatus" in patch:
        status_contract["containerStatus"] = _sync_contract_value(
            status_contract.get("containerStatus"),
            patch["containerStatus"],
        )
    if "widgetStatus" in patch:
        status_contract["widgetStatus"] = _sync_contract_value(
            status_contract.get("widgetStatus"),
            patch["widgetStatus"],
        )


def _apply_collection_visual_profiles(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("layoutContract")
    if not patch:
        return
    layout_contract = _dict(contract.get("layoutContract"))
    for key, value in patch.items():
        if key in layout_contract:
            layout_contract[key] = _sync_contract_value(
                layout_contract[key],
                value,
            )
        else:
            layout_contract[key] = value
    contract["layoutContract"] = layout_contract


def _produce_analysis_hierarchy_profiles(
    layout_snapshot: dict[str, Any],
    view_type: str,
    collection_view_snapshot: dict[str, Any],
    native_action_snapshot: dict[str, Any],
    search_snapshot: dict[str, Any],
    *,
    model: str,
    page_name: str,
    source_snapshot: dict[str, Any],
) -> SectionProducerResult:
    layout = deepcopy(_dict(layout_snapshot))
    collection_view = _dict(collection_view_snapshot)
    search_contract = _dict(search_snapshot)
    changed = False
    if view_type in {"pivot", "graph"} and collection_view.get(view_type):
        native_analysis = _validated_analysis_projection(
            collection_view,
            view_type,
        )
        profile_key = f"{view_type}Profile"
        profile = {
            "measures": deepcopy(native_analysis["measures"]),
            "dimensions": deepcopy(native_analysis["dimensions"]),
            "defaults": deepcopy(_dict(native_analysis.get("defaults"))),
            "sourceAuthority": {
                "kind": f"native_{view_type}_view_projection",
                "authorities": [
                    "ir.ui.view",
                    "ir.model.fields",
                    "ir.actions.act_window",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "runtime_carrier": (
                    f"ui.contract.v2.layoutContract.{profile_key}"
                ),
            },
        }
        if view_type == "graph":
            profile["typeDefault"] = _text(
                native_analysis.get("type_default"),
                "bar",
            )
        action_facts = _dict(native_action_snapshot)
        action_scope = _dict(action_facts.get("actionScope"))
        analysis_views = [
            (item.get("viewId"), item.get("viewXmlId"))
            for item in _list(
                _dict(action_facts.get("viewSet")).get("orderedViews")
            )
            if isinstance(item, dict) and item.get("viewType") == view_type
        ]
        profile["queryRevision"] = payload_sha256({
            "profile": profile,
            "action": action_facts.get("identity"),
            "views": analysis_views,
            "domain": action_scope.get("domainRaw") or action_scope.get("domain"),
            "context": action_scope.get("contextRaw"),
            "search_view": action_facts.get("search"),
            "search_definition": {
                key: search_contract[key]
                for key in ("filters", "group_by", "fields", "search_panel")
                if key in search_contract
            },
        })
        layout[profile_key] = profile
        changed = True
    if view_type == "hierarchy":
        native_hierarchy = _validated_hierarchy_projection(collection_view)
        profile = deepcopy(native_hierarchy)
        profile["sourceAuthority"] = {
            "kind": "native_hierarchy_view_projection",
            "authorities": [
                "ir.ui.view",
                "ir.model.fields",
                "ir.actions.act_window",
            ],
            "projection_only": True,
            "no_business_fact_authority": True,
            "runtime_carrier": (
                "ui.contract.v2.layoutContract.listProfile.hierarchyProfile"
            ),
        }
        list_profile = _dict(layout.get("listProfile"))
        list_profile["hierarchyProfile"] = profile
        list_profile["collection_presentation"] = {
            "semantic": "hierarchy_browser",
            "enabled": True,
            "label": page_name,
            "source": "native_hierarchy_view",
            "config": _native_hierarchy_renderer_config(
                native_hierarchy,
                model=model,
                page_name=page_name,
                order=_text(native_hierarchy.get("order"), "id asc"),
                domain=_list(
                    _dict(_dict(source_snapshot).get("action_scope")).get("domain")
                    or _dict(source_snapshot).get("domain")
                ),
            ),
        }
        layout["listProfile"] = list_profile
        changed = True
    return {
        "owner": "C1",
        "paths": (
            "layoutContract/pivotProfile",
            "layoutContract/graphProfile",
            "layoutContract/listProfile/hierarchyProfile",
            "layoutContract/listProfile/collection_presentation",
        ),
        "patches": (
            {"layoutContract": layout}
            if changed
            else {}
        ),
    }


def _apply_collection_layout_policy(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("layoutContract")
    if not patch:
        return
    layout_contract = _dict(contract.get("layoutContract"))
    layout_contract["listProfile"] = _sync_contract_value(
        layout_contract.get("listProfile"),
        patch["listProfile"],
    )
    contract["layoutContract"] = layout_contract


def _produce_collection_action_policy(
    action_snapshot: dict[str, Any],
    page_info_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    source: dict[str, Any],
) -> SectionProducerResult:
    page_info = _dict(page_info_snapshot)
    view_type = _text(page_info.get("viewType")).lower()
    patches: dict[str, dict[str, Any]] = {}
    if view_type in {"tree", "list", "kanban", "pivot", "graph"}:
        action_contract = _dict(action_snapshot)
        surface_policies = {
            **deepcopy(_dict(source.get("surface_policies"))),
            **deepcopy(_dict(action_contract.get("surfacePolicies"))),
        }
        surface_policies.setdefault("filters_primary_max", 4)
        surface_policies.setdefault("filters_max", 8)
        surface_policies.setdefault("actions_primary_max", 3)
        surface_policies.setdefault("actions_max", 8)
        if view_type not in {"pivot", "graph"}:
            surface_policies.setdefault("delete_mode", "none")
            surface_policies.setdefault("batch_policy", {
                "enabled": False,
                "active_field": "",
                "archive_value": None,
                "activate_value": None,
                "delete_allowed": False,
                "delete_only_mode": False,
                "delete_mode": "none",
                "available_actions": [],
                "execution_intents": {},
                "execution_operations": {},
            })
            surface_policies.setdefault("selection_policy", {
                "enabled": True,
                "mode": "multiple",
                "scope": "current_page",
                "requires_batch_action": False,
                "action_source": "batch_policy.available_actions",
            })
            surface_policies.setdefault("collection_capabilities", {
                "enabled": False,
                "actions": [],
            })
            surface_policies.setdefault("record_open_policy", {
                "carry_query_mode": "preserve",
            })
            native_view = _dict(_dict(source.get("views")).get(
                "tree" if view_type == "list" else view_type
            ))
            native_capabilities = _dict(native_view.get("capabilities"))
            effective_rights = _dict(
                _dict(_dict(status_snapshot).get("globalStatus")).get(
                    "effectiveRecordCapabilities"
                )
            )
            if (
                view_type in {"tree", "list"}
                and not _list(_dict(surface_policies.get("collection_capabilities")).get("actions"))
                and native_capabilities.get("can_import") is True
                and effective_rights.get("create") is True
            ):
                capabilities = build_collection_capabilities(
                    selection_actions=[],
                    rights=effective_rights,
                    fields_map=_dict(source.get("fields")),
                    has_list_view=True,
                )
                if capabilities.get("actions"):
                    surface_policies["collection_capabilities"] = capabilities
            from .batch_result_protocol import batch_result_policy
            from .import_idempotency_protocol import import_idempotency_policy

            surface_policies["batch_failure_results"] = batch_result_policy()
            surface_policies["import_idempotency"] = import_idempotency_policy()
        patches = {
            "actionContract": {"surfacePolicies": surface_policies},
        }
    return {
        "owner": "R2",
        "paths": ("actionContract/surfacePolicies",),
        "patches": patches,
    }


def _apply_collection_action_policy(
    contract: dict[str, Any],
    result: SectionProducerResult,
) -> None:
    patch = result["patches"].get("actionContract")
    if not patch:
        return
    action_contract = _dict(contract.get("actionContract"))
    action_contract["surfacePolicies"] = _sync_contract_value(
        action_contract.get("surfacePolicies"),
        patch["surfacePolicies"],
    )
    contract["actionContract"] = action_contract


def _ensure_native_surface_policies(
    contract: dict[str, Any],
    source: dict[str, Any],
) -> None:
    """Evaluate C1 layout and R2 collection policies before atomic application."""
    page_info = _dict(contract.get("pageInfo"))
    layout_contract = _dict(contract.get("layoutContract"))
    primary_result = _complete_native_list_primary_field(
        page_info,
        layout_contract,
        source,
    )
    primary_patch = primary_result["patches"].get("layoutContract")
    projected_layout = dict(layout_contract)
    if primary_patch:
        projected_layout["listProfile"] = primary_patch["listProfile"]
    layout_result = _produce_collection_layout_policy(
        page_info,
        projected_layout,
        source,
    )
    action_result = _produce_collection_action_policy(
        _dict(contract.get("actionContract")),
        page_info,
        _dict(contract.get("statusContract")),
        source,
    )
    _apply_collection_layout_policy(contract, primary_result)
    _apply_collection_layout_policy(contract, layout_result)
    _apply_collection_action_policy(contract, action_result)


def _produce_ui_contract_tree_header_actions(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    page_info_snapshot: dict[str, Any],
    ui: dict[str, Any],
) -> SectionProducerResult:
    """Project tree header buttons through the page header channel."""

    view_type = _text(page_info_snapshot.get("viewType")).lower()
    views = _dict(ui.get("views"))
    view = _dict(views.get("tree") or views.get("list"))
    rows = []
    if view_type in {"tree", "list"}:
        for row in _list(view.get("header_buttons")):
            if not isinstance(row, dict):
                continue
            native_identity = _dict(
                row.get("native_identity") or row.get("nativeIdentity")
            )
            locator = _text(
                native_identity.get("native_locator")
                or native_identity.get("nativeLocator")
            )
            projection_region = _text(
                native_identity.get("projection_region")
                or native_identity.get("projectionRegion")
            )
            if locator and "/header[" not in locator:
                raise ValueError("NATIVE_TREE_HEADER_ACTION_LOCATOR_MISMATCH")
            if projection_region and projection_region != "header_buttons":
                raise ValueError("NATIVE_TREE_HEADER_ACTION_REGION_MISMATCH")
            payload = _dict(row.get("payload"))
            method = _text(
                payload.get("method")
                or _dict(row.get("button")).get("name")
                or row.get("name")
            )
            if not method:
                raise ValueError("NATIVE_TREE_HEADER_ACTION_IDENTITY_MISSING")
            button_type = _text(
                payload.get("type") or _dict(row.get("button")).get("type"),
                "object",
            ).lower()
            rows.append({
                **row,
                "key": method,
                "name": method,
                "button": {
                    **_dict(row.get("button")),
                    "name": method,
                    "type": button_type,
                },
                "trigger": "click",
                "target_scope": "page",
                "execution_scope": (
                    "navigation"
                    if button_type in {"action", "url"}
                    else row.get("execution_scope")
                ),
                "source_widget_id": "page.header",
                "source_channel": "native_tree_toolbar_action",
            })
    return _produce_appended_actions(
        action_snapshot,
        status_snapshot,
        rows,
        source_widget_id="page.header",
    )


def _append_ui_contract_tree_header_actions(
    contract: dict[str, Any],
    ui: dict[str, Any],
) -> None:
    result = _produce_ui_contract_tree_header_actions(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        ui,
    )
    _apply_appended_actions(contract, result)


def _produce_registered_kanban_row_action(
    action_snapshot: dict[str, Any],
    status_snapshot: dict[str, Any],
    page_info_snapshot: dict[str, Any],
    native_action_snapshot: dict[str, Any],
    *,
    model: str,
    view_type: str,
    ui: dict[str, Any],
    source: dict[str, Any],
) -> SectionProducerResult:
    action = _KANBAN_ROW_ACTION_REGISTRY.get((_text(model), _text(view_type)))
    rows: list[dict[str, Any]] = []
    if action:
        existing_rows = _list(_dict(action_snapshot).get("actionRuleList"))
        already_projected = any(
            isinstance(row, dict)
            and (
                _text(row.get("triggerType")) == "row_click"
                or _text(row.get("sourceWidgetId")) == "page.row"
            )
            for row in existing_rows
        )
        if not already_projected:
            action = deepcopy(action)
            target = _dict(action.get("target"))
            projection_context = {
                "pageInfo": deepcopy(_dict(page_info_snapshot)),
                "nativeActionContract": deepcopy(
                    _dict(native_action_snapshot)
                ),
                "statusContract": deepcopy(_dict(status_snapshot)),
            }
            if _default_native_row_open(action, target):
                if _row_open_view_available(projection_context):
                    _complete_native_row_record_entry(
                        projection_context,
                        ui,
                        action,
                        target,
                        source=source,
                    )
                    if target.get("record_entry"):
                        action["source_channel"] = "contract_kanban_row_action"
                else:
                    action = None
            if action is not None:
                rows = [action]
    return _produce_appended_actions(
        action_snapshot,
        status_snapshot,
        rows,
        source_widget_id="page.row",
    )


def _append_registered_kanban_row_action(
    contract: dict[str, Any],
    *,
    model: str,
    view_type: str,
    ui: dict[str, Any],
    source: dict[str, Any],
) -> None:
    result = _produce_registered_kanban_row_action(
        _dict(contract.get("actionContract")),
        _dict(contract.get("statusContract")),
        _dict(contract.get("pageInfo")),
        _dict(contract.get("nativeActionContract")),
        model=model,
        view_type=view_type,
        ui=ui,
        source=source,
    )
    _apply_appended_actions(contract, result)


def _assemble_unknown(source: dict[str, Any], *, client_type: str, request_id: str) -> dict[str, Any]:
    return _base_contract(
        page_id="unknown.contract",
        scene_key="unknown.contract",
        page_name="Unknown Contract",
        model="",
        view_type="combine",
        layout_type="combine",
        client_type=client_type,
        source_type="unknown",
        source_payload=source,
        request_id=request_id,
    )
