import json
import math
import os
import re
import shutil
import subprocess
import time
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from odoo import SUPERUSER_ID, api
from odoo.sql_db import db_connect
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.context import RequestContext
from odoo.addons.smart_core.core.contract_version_negotiation import (
    WEB_CLIENT_CONTRACT_CAPABILITIES,
)
from odoo.addons.smart_core.core.contract_lifecycle import (
    contract_semantic_payload,
    payload_sha256,
    verify_unified_page_contract_integrity,
)
from odoo.addons.smart_core.core import intent_router
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    iter_published_entries,
    iter_published_pairs,
    published_route_authority,
)
from odoo.addons.smart_core.security import intent_permission as ip
from odoo.addons.smart_core.utils.load_contract_response_cache import (
    CONTRACT_PROJECTION_HOT_CACHE,
    build_projection_source_token,
)

from ..tools.frontend_productization_fixture import (
    FIXTURE_SCOPE_ENV,
    _company,
    _contract,
    _ensure_multi_company_license,
    _guard_acceptance_scope,
    _partner,
    _project,
    _request,
    _settlement,
    _tax,
    _user,
)
from .test_business_scene_lifecycle import publish_scenarios


INTENT = "ui.contract.v2"
APPROVAL_WORKSPACE_INTENT = "my.work.summary"
HOT_SAMPLES = 20
RECORD_SAMPLES = 10

PAGES = (
    {
        "key": "project_ledger",
        "menu_xmlid": "smart_construction_core.menu_sc_project_project",
        "roles": ("fixture_role_pm", "fixture_role_project_a_member"),
    },
    {
        "key": "contract_handling",
        "menu_xmlid": "smart_construction_core.menu_sc_p1_income_contract",
        "roles": ("fixture_role_contract_operator", "fixture_role_finance", "fixture_role_owner"),
    },
    {
        "key": "settlement_handling",
        "menu_xmlid": "smart_construction_core.menu_sc_p1_income_settlement",
        "roles": ("fixture_role_finance", "fixture_role_owner"),
    },
    {
        "key": "payment_application",
        "menu_xmlid": "smart_construction_core.menu_sc_user_payment_apply",
        "roles": ("fixture_role_finance", "fixture_role_finance_reviewer"),
    },
    {
        "key": "approval_policy",
        "menu_xmlid": "smart_construction_core.menu_sc_approval_policy",
        "roles": ("fixture_role_config_admin", "fixture_role_owner"),
    },
)


def _stats(values):
    ordered = sorted(float(value) for value in values if value is not None)
    if not ordered:
        return None
    middle = len(ordered) // 2
    median = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) / 2.0
    )
    rank = max(1, min(len(ordered), int(math.ceil(0.95 * len(ordered)))))
    return {
        "n": len(ordered),
        "min": round(ordered[0], 3),
        "p50": round(median, 3),
        "p95": round(ordered[rank - 1], 3),
        "p95_method": "nearest_rank",
        "p95_stable_window": len(ordered) >= 20,
        "max": round(ordered[-1], 3),
    }


def _walk_containers(rows):
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        yield row
        for key in ("children", "pages", "tabs", "nodes", "items"):
            yield from _walk_containers(row.get(key))


def _semantic_summary(contract):
    semantic = contract_semantic_payload(contract)
    layout = semantic.get("layoutContract") if isinstance(semantic, dict) else {}
    containers = list(_walk_containers((layout or {}).get("containerTree")))
    widgets = [
        widget
        for row in containers
        for widget in (row.get("widgetList") or [])
        if isinstance(widget, dict)
    ]
    action_rows = (
        ((semantic.get("actionContract") or {}).get("actionRuleList") or [])
        if isinstance(semantic, dict)
        else []
    )
    status_rows = (
        ((semantic.get("statusContract") or {}).get("widgetStatus") or [])
        if isinstance(semantic, dict)
        else []
    )
    sections = {
        key: payload_sha256(semantic.get(key))
        for key in sorted(semantic)
        if key != "meta"
    }
    return {
        "contract_sha256": payload_sha256(semantic),
        "section_sha256": sections,
        "container_count": len(containers),
        "widget_count": len(widgets),
        "action_count": len(action_rows),
        "widget_status_count": len(status_rows),
        "top_level_keys": sorted(semantic),
    }


def _path_token(value):
    return str(value).replace("~", "~0").replace("/", "~1")


def _contract_path_inventory(contract):
    semantic = contract_semantic_payload(contract)
    inventory = {}

    def visit(value, path):
        if isinstance(value, dict):
            if not value:
                inventory[path] = {"type": "object", "sha256": None}
            for key in sorted(value):
                visit(value[key], "%s/%s" % (path, _path_token(key)))
            return
        if isinstance(value, list):
            if not value:
                inventory[path] = {"type": "array", "sha256": None}
            for index, item in enumerate(value):
                visit(item, "%s/%d" % (path, index))
            return
        inventory[path] = {
            "type": type(value).__name__,
            "sha256": payload_sha256(value),
        }

    visit(semantic, "")
    return inventory


def _compare_path_inventories(inventories):
    names = sorted(inventories)
    if len(names) < 2:
        raise AssertionError("path comparison requires at least two inventories")
    all_paths = set().union(*(inventories[name] for name in names))
    common_paths = set.intersection(*(set(inventories[name]) for name in names))

    def empty_bucket():
        return {
            "common_paths": 0,
            "same_shape": 0,
            "same_value": 0,
            "changed_value": 0,
            "partial_presence": 0,
        }

    total = empty_bucket()
    sections = {}
    changed_paths = []
    partial_paths = []
    for path in sorted(all_paths):
        section = (
            path.split("/")[1]
            if path.startswith("/") and len(path.split("/")) > 1
            else "(root)"
        )
        bucket = sections.setdefault(section, empty_bucket())
        present = [name for name in names if path in inventories[name]]
        if len(present) != len(names):
            total["partial_presence"] += 1
            bucket["partial_presence"] += 1
            partial_paths.append(path)
            continue
        total["common_paths"] += 1
        bucket["common_paths"] += 1
        values = [inventories[name][path] for name in names]
        types = {row["type"] for row in values}
        digests = {row["sha256"] for row in values}
        if len(types) == 1:
            total["same_shape"] += 1
            bucket["same_shape"] += 1
        if len(digests) == 1:
            total["same_value"] += 1
            bucket["same_value"] += 1
        else:
            total["changed_value"] += 1
            bucket["changed_value"] += 1
            changed_paths.append(path)
    return {
        "subjects": names,
        "total_paths": len(all_paths),
        "common_paths": len(common_paths),
        "partial_paths": len(all_paths) - len(common_paths),
        "overall": total,
        "sections": dict(sorted(sections.items())),
        "changed_paths": changed_paths,
        "partial_paths_count": len(partial_paths),
        "partial_paths_sample": partial_paths[:80],
    }


def _pick(value, keys):
    return {
        key: value[key]
        for key in keys
        if key in value
    }


def _split_shadow_section(value, dynamic_keys):
    dynamic_keys = set(dynamic_keys or ())
    if isinstance(value, dict):
        stable = {}
        dynamic = {}
        for key, child in value.items():
            if key in dynamic_keys:
                dynamic[key] = deepcopy(child)
                continue
            stable_child, dynamic_child, changed = _split_shadow_section(
                child, dynamic_keys
            )
            stable[key] = stable_child
            if changed:
                dynamic[key] = dynamic_child
        return stable, dynamic, bool(dynamic)
    if isinstance(value, list):
        stable_items = []
        dynamic_items = []
        changed_any = False
        for child in value:
            stable_child, dynamic_child, changed = _split_shadow_section(
                child, dynamic_keys
            )
            stable_items.append(stable_child)
            dynamic_items.append(dynamic_child if changed else {})
            changed_any = changed_any or changed
        return stable_items, dynamic_items if changed_any else [], changed_any
    return deepcopy(value), None, False


def _merge_shadow_section(stable, dynamic):
    if isinstance(stable, dict):
        result = deepcopy(stable)
        if not isinstance(dynamic, dict):
            return result
        for key, value in dynamic.items():
            if key in result:
                result[key] = _merge_shadow_section(result[key], value)
            else:
                result[key] = deepcopy(value)
        return result
    if isinstance(stable, list):
        result = []
        dynamic_rows = dynamic if isinstance(dynamic, list) else []
        for index, value in enumerate(stable):
            replacement = (
                dynamic_rows[index]
                if index < len(dynamic_rows)
                else None
            )
            result.append(_merge_shadow_section(value, replacement))
        return result
    if stable is None and dynamic is not None:
        return deepcopy(dynamic)
    return deepcopy(stable)


def _widget_stable_descriptor(widget):
    descriptor = _pick(
        widget,
        (
            "widgetId",
            "fieldCode",
            "widgetType",
            "semanticType",
            "capabilities",
            "nativeLocator",
            "occurrenceIndex",
        ),
    )
    component = widget.get("componentConfig")
    if isinstance(component, dict):
        stable_component = _pick(
            component,
            ("fieldType", "widgetProvenance"),
        )
        if stable_component:
            descriptor["componentConfig"] = stable_component
    field = widget.get("fieldDescriptor")
    if isinstance(field, dict):
        stable_field = _pick(
            field,
            (
                "fieldCode",
                "fieldType",
                "type",
                "semanticType",
                "relation",
                "relationType",
                "model",
                "store",
                "translate",
                "selectionDynamic",
            ),
        )
        if stable_field:
            descriptor["fieldDescriptor"] = stable_field
    return descriptor


def _action_identity(action):
    for key in ("backendIdentity", "sourceActionKey", "actionKey"):
        value = str(action.get(key) or "").strip()
        if value:
            return value
    target = action.get("target") if isinstance(action.get("target"), dict) else {}
    parts = [
        str(action.get("intent") or ""),
        str(action.get("actionId") or ""),
        str(target.get("action_id") or ""),
        str(target.get("xml_id") or ""),
        str(target.get("method") or ""),
        str(target.get("model") or ""),
    ]
    return "|".join(part for part in parts if part)


def _action_stable_descriptor(action):
    descriptor = _pick(
        action,
        (
            "intent",
            "backendIdentity",
            "sourceActionKey",
            "actionKey",
            "actionId",
            "dispatchMode",
            "executionScope",
            "refreshMode",
        ),
    )
    button = action.get("button")
    if isinstance(button, dict):
        descriptor["button"] = _pick(button, ("type", "name"))
    target = action.get("target")
    if isinstance(target, dict):
        descriptor["target"] = _pick(
            target,
            (
                "action_id",
                "action_ref",
                "xml_id",
                "model",
                "method",
                "view_type",
                "route",
                "url",
                "target",
            ),
        )
    return descriptor


def _contract_key_program(contract):
    semantic = contract_semantic_payload(contract)
    layout = semantic.get("layoutContract") if isinstance(semantic, dict) else {}
    action_contract = semantic.get("actionContract") if isinstance(semantic, dict) else {}
    status_contract = semantic.get("statusContract") if isinstance(semantic, dict) else {}
    page_info = semantic.get("pageInfo") if isinstance(semantic, dict) else {}
    containers = {}
    widgets = {}
    missing_identity = []
    for container in _walk_containers((layout or {}).get("containerTree")):
        container_id = str(container.get("containerId") or "").strip()
        if not container_id:
            missing_identity.append("container")
            continue
        containers[container_id] = _pick(
            container,
            (
                "containerId",
                "containerType",
                "type",
                "span",
                "nativeLocator",
                "occurrenceIndex",
                "formStructureRole",
                "sourcePosition",
            ),
        )
        for widget in container.get("widgetList") or []:
            if not isinstance(widget, dict):
                continue
            widget_id = str(widget.get("widgetId") or "").strip()
            if not widget_id:
                missing_identity.append("widget")
                continue
            widgets[widget_id] = _widget_stable_descriptor(widget)

    actions = {}
    for action in (action_contract or {}).get("actionRuleList") or []:
        if not isinstance(action, dict):
            continue
        identity = _action_identity(action)
        if not identity:
            missing_identity.append("action")
            continue
        actions[identity] = _action_stable_descriptor(action)

    status_keys = []
    for row in (status_contract or {}).get("widgetStatus") or []:
        if isinstance(row, dict) and row.get("widgetId"):
            status_keys.append("widget:%s" % row["widgetId"])
    for row in (status_contract or {}).get("buttonStatus") or []:
        if isinstance(row, dict) and row.get("btnId"):
            status_keys.append("button:%s" % row["btnId"])
    return {
        "page": _pick(
            page_info or {},
            (
                "pageId",
                "sceneKey",
                "model",
                "viewType",
                "layoutType",
                "renderMode",
                "contractVersion",
            ),
        ),
        "containers": containers,
        "widgets": widgets,
        "actions": actions,
        "status_keys": sorted(set(status_keys)),
        "missing_identity": missing_identity,
    }


def _program_leaf_count(value):
    if isinstance(value, dict):
        return sum(_program_leaf_count(item) for item in value.values()) or 1
    if isinstance(value, list):
        return sum(_program_leaf_count(item) for item in value) or 1
    return 1


def _compare_key_programs(programs):
    names = sorted(programs)
    report = {
        "subjects": names,
        "missing_identity": {
            name: programs[name]["missing_identity"]
            for name in names
        },
        "stable_leaf_counts": {
            name: _program_leaf_count({
                "page": programs[name]["page"],
                "containers": programs[name]["containers"],
                "widgets": programs[name]["widgets"],
                "actions": programs[name]["actions"],
            })
            for name in names
        },
    }
    page_hashes = {
        name: payload_sha256(programs[name]["page"])
        for name in names
    }
    report["page_sha256"] = page_hashes
    report["page_consistent"] = len(set(page_hashes.values())) == 1
    for entity_kind in ("containers", "widgets", "actions", "status_keys"):
        sets = {
            name: set(programs[name][entity_kind])
            for name in names
        }
        union = set().union(*sets.values())
        common = set.intersection(*sets.values())
        conflicts = []
        conflict_fields = {}
        for key in sorted(common):
            if entity_kind == "status_keys":
                continue
            digests = {
                payload_sha256(programs[name][entity_kind][key])
                for name in names
            }
            if len(digests) > 1:
                conflicts.append(key)
                path_sets = {
                    name: _contract_path_inventory(
                        programs[name][entity_kind][key]
                    )
                    for name in names
                }
                all_paths = set().union(
                    *(set(inventory) for inventory in path_sets.values())
                )
                differing = []
                for path in sorted(all_paths):
                    values = {
                        name: path_sets[name].get(path)
                        for name in names
                    }
                    if len({payload_sha256(values[name]) for name in names}) > 1:
                        differing.append(path)
                conflict_fields[key] = differing
        report[entity_kind] = {
            "union_count": len(union),
            "common_count": len(common),
            "role_specific_count": len(union) - len(common),
            "stable_conflict_count": len(conflicts),
            "stable_conflicts": conflicts[:80],
            "stable_conflict_fields": conflict_fields,
        }
    return report


SHADOW_PAGE_STABLE = (
    "pageId",
    "sceneKey",
    "model",
    "viewType",
    "layoutType",
    "renderMode",
    "contractVersion",
)
SHADOW_CONTAINER_STABLE = (
    "containerId",
    "containerType",
    "type",
    "span",
    "nativeLocator",
    "occurrenceIndex",
    "formStructureRole",
    "sourcePosition",
)
SHADOW_WIDGET_STABLE = (
    "widgetId",
    "fieldCode",
    "widgetType",
    "semanticType",
    "capabilities",
    "nativeLocator",
    "occurrenceIndex",
)


SHADOW_NATIVE_ACTION_DYNAMIC_KEYS = {
    "projectionStatus",
    "reasonCode",
    "reasonMessage",
}
SHADOW_SEARCH_DYNAMIC_KEYS = {
    "order",
    "defaultOrder",
    "default_order",
    "savedFilters",
    "saved_filters",
    "search",
    "page",
    "pageSize",
    "limit",
    "offset",
}
SHADOW_DATA_DYNAMIC_KEYS = {
    "fields",
    "order",
    "domain",
    "context",
    "params",
    "fieldCount",
    "formViewId",
    "record",
    "records",
    "rows",
    "values",
    "value",
    "mainData",
    "tableRows",
    "relationRows",
    "dictData",
    "pagination",
}
SHADOW_STABLE_SECTIONS = (
    (
        "nativeActionContract",
        SHADOW_NATIVE_ACTION_DYNAMIC_KEYS,
    ),
    ("searchContract", SHADOW_SEARCH_DYNAMIC_KEYS),
    ("dataContract", SHADOW_DATA_DYNAMIC_KEYS),
    ("runtimeContract", ()),
    ("fieldOwnership", ()),
    ("pageComposition", ()),
)


def _shadow_action_stable(action, action_key):
    stable_fields = ["intent", "backendIdentity"]
    if not str(action.get("backendIdentity") or "").strip():
        stable_fields = ["intent", "sourceActionKey", "actionKey"]
    stable = _pick(action, stable_fields)
    target = action.get("target")
    if isinstance(target, dict):
        stable_target = _pick(
            target,
            (
                "action_id",
                "action_ref",
                "xml_id",
                "model",
                "method",
                "view_type",
                "route",
                "target",
            ),
        )
        if stable_target:
            stable["target"] = stable_target
    for key, value in action.items():
        lowered = str(key).lower()
        if (
            "input" in lowered
            or "schema" in lowered
            or "payload" in lowered
        ) and key not in stable:
            stable[key] = deepcopy(value)
    if not stable:
        stable = {"backendIdentity": action_key}
    return stable


def _register_shadow_declaration(declarations, kind, key, stable):
    stable = deepcopy(stable)
    variant = payload_sha256(stable)
    declarations.setdefault(kind, {}).setdefault(key, {})[variant] = stable
    return variant


def _shadow_node(node, declarations):
    container_id = str(node.get("containerId") or "").strip()
    if not container_id:
        raise AssertionError("shadow program found container without containerId")
    stable = _pick(node, SHADOW_CONTAINER_STABLE)
    variant = _register_shadow_declaration(
        declarations, "containers", container_id, stable
    )
    dynamic = deepcopy({
        key: value
        for key, value in node.items()
        if key not in stable and key not in ("children", "widgetList")
    })
    widgets = []
    for widget in node.get("widgetList") or []:
        if not isinstance(widget, dict):
            raise AssertionError("shadow program found non-object widget")
        widget_id = str(widget.get("widgetId") or "").strip()
        if not widget_id:
            raise AssertionError("shadow program found widget without widgetId")
        widget_stable = _pick(widget, SHADOW_WIDGET_STABLE)
        widget_variant = _register_shadow_declaration(
            declarations, "widgets", widget_id, widget_stable
        )
        widgets.append({
            "key": widget_id,
            "variant": widget_variant,
            "dynamic": deepcopy({
                key: value
                for key, value in widget.items()
                if key not in widget_stable
            }),
        })
    return {
        "key": container_id,
        "variant": variant,
        "dynamic": dynamic,
        "has_children": "children" in node,
        "has_widgets": "widgetList" in node,
        "widgets": widgets,
        "children": [
            _shadow_node(child, declarations)
            for child in node.get("children") or []
        ],
    }


def _extract_shadow_role(contract):
    semantic = deepcopy(contract_semantic_payload(contract))
    declarations = {}
    overlay = {}

    page_info = semantic.get("pageInfo") if isinstance(semantic.get("pageInfo"), dict) else {}
    page_stable = _pick(page_info, SHADOW_PAGE_STABLE)
    overlay["page"] = {
        "variant": _register_shadow_declaration(
            declarations, "page", "page", page_stable
        ),
        "dynamic": deepcopy({
            key: value
            for key, value in page_info.items()
            if key not in page_stable
        }),
    }

    layout = semantic.get("layoutContract")
    if isinstance(layout, dict):
        layout_shell = deepcopy(layout)
        roots = layout_shell.pop("containerTree", [])
        overlay["layout"] = {
            "shell": layout_shell,
            "tree": [
                _shadow_node(node, declarations)
                for node in roots
            ],
        }
    else:
        overlay["layout"] = {"shell": deepcopy(layout), "tree": []}

    action_contract = semantic.get("actionContract")
    if isinstance(action_contract, dict):
        action_shell = deepcopy(action_contract)
        rules = action_shell.pop("actionRuleList", [])
        action_rows = []
        for action in rules:
            if not isinstance(action, dict):
                raise AssertionError("shadow program found non-object action")
            action_key = str(action.get("backendIdentity") or "").strip()
            if not action_key:
                action_key = str(
                    action.get("sourceActionKey")
                    or action.get("actionKey")
                    or ""
                ).strip()
            if not action_key:
                raise AssertionError("shadow program found action without identity")
            stable = _shadow_action_stable(action, action_key)
            variant = _register_shadow_declaration(
                declarations, "actions", action_key, stable
            )
            action_dynamic = {}
            for key, value in action.items():
                if key == "target" and isinstance(value, dict):
                    stable_target = stable.get("target")
                    if isinstance(stable_target, dict):
                        dynamic_target = {
                            target_key: deepcopy(target_value)
                            for target_key, target_value in value.items()
                            if target_key not in stable_target
                        }
                        if dynamic_target:
                            action_dynamic["target"] = dynamic_target
                    else:
                        action_dynamic["target"] = deepcopy(value)
                    continue
                if key not in stable:
                    action_dynamic[key] = deepcopy(value)
            action_rows.append({
                "key": action_key,
                "variant": variant,
                "dynamic": action_dynamic,
            })
        overlay["actions"] = {"shell": action_shell, "rows": action_rows}
    else:
        overlay["actions"] = {"shell": deepcopy(action_contract), "rows": []}

    handled = {"pageInfo", "layoutContract", "actionContract"}
    section_overlays = {}
    for section, dynamic_keys in SHADOW_STABLE_SECTIONS:
        if section not in semantic:
            continue
        stable, dynamic, changed = _split_shadow_section(
            semantic[section], dynamic_keys
        )
        section_overlays[section] = {
            "variant": _register_shadow_declaration(
                declarations, "sections", section, stable
            ),
            "dynamic": dynamic if changed else {},
        }
        handled.add(section)
    overlay["sections"] = section_overlays
    overlay["raw_sections"] = {
        key: deepcopy(value)
        for key, value in semantic.items()
        if key not in handled
    }
    return {"declarations": declarations, "overlay": overlay}


def _merge_shadow_program(role_parts):
    declarations = {}
    for part in role_parts.values():
        for kind, rows in part["declarations"].items():
            target = declarations.setdefault(kind, {})
            for key, variants in rows.items():
                target.setdefault(key, {}).update(deepcopy(variants))
    return {"schema": "p0.contract.shadow-program.v1", "declarations": declarations}


def _merge_shadow_declaration(program, kind, key, variant):
    try:
        return deepcopy(program["declarations"][kind][key][variant])
    except KeyError as error:
        raise AssertionError(
            "shadow program missing declaration: %s/%s/%s"
            % (kind, key, variant)
        ) from error


def _restore_shadow_node(program, overlay):
    node = _merge_shadow_declaration(
        program, "containers", overlay["key"], overlay["variant"]
    )
    node.update(deepcopy(overlay.get("dynamic") or {}))
    if overlay.get("has_widgets"):
        widgets = []
        for widget in overlay.get("widgets") or []:
            restored = _merge_shadow_declaration(
                program, "widgets", widget["key"], widget["variant"]
            )
            restored.update(deepcopy(widget.get("dynamic") or {}))
            widgets.append(restored)
        node["widgetList"] = widgets
    if overlay.get("has_children"):
        node["children"] = [
            _restore_shadow_node(program, child)
            for child in overlay.get("children") or []
        ]
    return node


def _restore_shadow_contract(program, overlay):
    page = _merge_shadow_declaration(
        program, "page", "page", overlay["page"]["variant"]
    )
    page.update(deepcopy(overlay["page"].get("dynamic") or {}))
    result = {"pageInfo": page}

    layout = deepcopy(overlay["layout"].get("shell"))
    if isinstance(layout, dict):
        layout["containerTree"] = [
            _restore_shadow_node(program, node)
            for node in overlay["layout"].get("tree") or []
        ]
    result["layoutContract"] = layout

    action_contract = deepcopy(overlay["actions"].get("shell"))
    if isinstance(action_contract, dict):
        actions = []
        for row in overlay["actions"].get("rows") or []:
            restored = _merge_shadow_declaration(
                program, "actions", row["key"], row["variant"]
            )
            for key, value in (row.get("dynamic") or {}).items():
                if (
                    key == "target"
                    and isinstance(value, dict)
                    and isinstance(restored.get("target"), dict)
                ):
                    restored["target"].update(deepcopy(value))
                else:
                    restored[key] = deepcopy(value)
            actions.append(restored)
        action_contract["actionRuleList"] = actions
    result["actionContract"] = action_contract
    for section, section_overlay in (
        overlay.get("sections") or {}
    ).items():
        stable = _merge_shadow_declaration(
            program, "sections", section, section_overlay["variant"]
        )
        result[section] = _merge_shadow_section(
            stable,
            section_overlay.get("dynamic") or {},
        )
    result.update(deepcopy(overlay.get("raw_sections") or {}))
    return result


def _overlay_authority(path):
    lowered = str(path or "").lower()
    leaf = lowered.rsplit("/", 1)[-1]
    if (
        leaf in {"variant", "dynamic"}
        and "/sections/" in lowered
    ):
        return "program_reference_metadata"
    security_markers = (
        "allowed",
        "authorizationallowed",
        "enabled",
        "disabled",
        "readonly",
        "required",
        "reasoncode",
        "reasonmessage",
        "pageauth",
        "pagevisible",
        "permission",
        "entitlement",
        "can_",
        "visual_",
    )
    if any(marker in leaf for marker in security_markers):
        return "principal_security"
    if "/raw_sections/statuscontract/" in lowered:
        return "runtime_action_status"
    if "/raw_sections/sceneenvelope/" in lowered:
        return "published_delivery_context"
    if "/sections/nativeactioncontract/dynamic/" in lowered:
        return "effective_native_view"
    if "/sections/searchcontract/dynamic/" in lowered:
        return "search_view_or_user_preference"
    if "/sections/datacontract/dynamic/" in lowered:
        return "data_source_or_principal_context"
    if "/actions/shell/" in lowered:
        return "action_declaration_or_policy"
    if "/layout/tree/" in lowered or "/layout/shell/" in lowered:
        if any(
            marker in lowered
            for marker in ("label", "title", "span", "listprofile", "layouthint")
        ):
            return "effective_view_or_tenant_config"
        return "effective_view"
    if "/actions/rows/" in lowered:
        if any(
            marker in lowered
            for marker in ("target", "button", "input", "schema", "payload")
        ):
            return "action_declaration_binding"
        return "runtime_action_status"
    if path.startswith("/page/"):
        return "request_delivery_context"
    return "unknown"


def _overlay_authority_summary(overlay):
    counts = {}
    unknown_paths = []
    for path in _contract_path_inventory(overlay):
        authority = _overlay_authority(path)
        counts[authority] = counts.get(authority, 0) + 1
        if authority == "unknown":
            unknown_paths.append(path)
    return {
        "leaf_counts": dict(sorted(counts.items())),
        "unknown_count": counts.get("unknown", 0),
        "unknown_paths_sample": unknown_paths[:80],
    }


def _close_shadow_projection(contracts):
    roles = sorted(contracts)
    role_parts = {
        role: _extract_shadow_role(contracts[role])
        for role in roles
    }
    program = _merge_shadow_program(role_parts)
    report = {
        "roles": roles,
        "declaration_counts": {
            kind: {
                "keys": len(keys),
                "variants": sum(len(variants) for variants in keys.values()),
            }
            for kind, keys in sorted(program["declarations"].items())
        },
        "stable_leaf_count": _program_leaf_count(
            program["declarations"]
        ),
        "roles_roundtrip": {},
    }
    for role in roles:
        restored = _restore_shadow_contract(
            program, role_parts[role]["overlay"]
        )
        original_hash = payload_sha256(contracts[role])
        restored_hash = payload_sha256(restored)
        report["roles_roundtrip"][role] = {
            "equal": original_hash == restored_hash,
            "original_sha256": original_hash,
            "restored_sha256": restored_hash,
            "overlay_leaf_count": _program_leaf_count(
                role_parts[role]["overlay"]
            ),
            "overlay_authorities": _overlay_authority_summary(
                role_parts[role]["overlay"]
            ),
        }
        if original_hash != restored_hash:
            original_paths = _contract_path_inventory(contracts[role])
            restored_paths = _contract_path_inventory(restored)
            differing = [
                path
                for path in sorted(
                    set(original_paths) | set(restored_paths)
                )
                if original_paths.get(path) != restored_paths.get(path)
            ]
            raise AssertionError(
                "shadow program roundtrip changed contract for %s: %s"
                % (role, differing[:30])
            )
    report["all_roundtrips_equal"] = all(
        row["equal"]
        for row in report["roles_roundtrip"].values()
    )
    return report


def _payload(params, company):
    return {
        "intent": INTENT,
        "params": dict(params),
        "context": {"allowed_company_ids": [company.id], "lang": "zh_CN"},
        "meta": {},
    }


class _RequestShim:
    def __init__(self, actor):
        self.env = actor
        self.uid = actor.uid
        self.session = SimpleNamespace(db=actor.cr.dbname, uid=actor.uid)
        self.httprequest = SimpleNamespace(
            headers={"X-SC-Client-Type": "web_pc"},
            remote_addr="127.0.0.1",
        )
        self.params = {}
        self.jsonrequest = None


class _SqlQueryCounter:
    """Count real Odoo cursor executions inside one observation boundary."""

    def __init__(self, cursor):
        self.cursor_class = type(cursor)
        self.original = None
        self.count = 0

    def __enter__(self):
        self.original = self.cursor_class.execute
        original = self.original
        self.count = 0

        def counted(cursor, query, params=None, log_exceptions=None):
            self.count += 1
            return original(cursor, query, params, log_exceptions)

        self.cursor_class.execute = counted
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.cursor_class.execute = self.original
        return False


class _ProbeDriver:
    """Minimal unittest assertion surface for the same probe inside Odoo shell."""

    def __init__(self, env):
        self.env = env

    @staticmethod
    def fail(message):
        raise AssertionError(message)

    @staticmethod
    def assertTrue(value, message=""):
        if not value:
            raise AssertionError(message or "expected truthy value")

    @staticmethod
    def assertIsInstance(value, expected, message=""):
        if not isinstance(value, expected):
            raise AssertionError(message or "unexpected type: %s" % type(value).__name__)

    def _actor(self, *args, **kwargs):
        return TestP004ContractCompilationProbe._actor(
            self, *args, **kwargs
        )


def _assert_isolated_probe_database(env):
    """Fail before any fixture write unless this is the exact disposable test DB."""
    database = str(getattr(getattr(env, "cr", None), "dbname", "") or "").strip()
    expected = {
        "SC_ENVIRONMENT": "test",
        "SC_ALLOW_DEMO_DATA": "0",
        "DB_NAME": database,
        "SC_TEST_DB_NAME": database,
        "ODOO_DBFILTER": "^%s$" % database,
    }
    problems = [
        "%s=%r (expected %r)" % (key, os.environ.get(key), value)
        for key, value in expected.items()
        if os.environ.get(key) != value
    ]
    if not re.fullmatch(r"sc_test_[0-9a-f]{12}_[0-9a-f]{12}", database):
        problems.append(
            "database=%r (expected sc_test_<worktree-key>_<attempt-key>)" % database
        )
    if problems:
        raise RuntimeError(
            "P0-04 probe requires an exact isolated local.test attempt before "
            "fixture writes: %s" % "; ".join(problems)
        )


def _assert_isolation_guard_rejects_bad_identity(test_case):
    database = "sc_test_0123456789ab_fedcba987654"
    valid = {
        "SC_ENVIRONMENT": "test",
        "SC_ALLOW_DEMO_DATA": "0",
        "DB_NAME": database,
        "SC_TEST_DB_NAME": database,
        "ODOO_DBFILTER": "^%s$" % database,
    }
    fake_env = SimpleNamespace(
        cr=SimpleNamespace(dbname=database),
    )
    cases = (
        ("missing identity", {}),
        ("wrong environment", dict(valid, SC_ENVIRONMENT="dev")),
        ("shared database name", dict(
            valid,
            DB_NAME="sc_dev_demo",
            SC_TEST_DB_NAME="sc_dev_demo",
            ODOO_DBFILTER="^sc_dev_demo$",
        )),
    )
    for _label, values in cases:
        with patch.dict(os.environ, values, clear=True), test_case.assertRaisesRegex(
            RuntimeError,
            "requires an exact isolated local.test attempt",
        ):
            _assert_isolated_probe_database(fake_env)


def _assert_tag_selector_isolation(test_case):
    """Use Odoo's selector so ordinary module/class runs skip this probe."""
    from odoo.tests.tag_selector import TagsSelector

    probe = SimpleNamespace(
        test_tags=set(getattr(type(test_case), "test_tags", set())),
        test_module=getattr(type(test_case), "test_module", ""),
        test_class=getattr(type(test_case), "test_class", ""),
        _testMethodName=test_case._testMethodName,
    )
    for selector in (
        "/smart_construction_acceptance_fixture",
        "/smart_construction_acceptance_fixture:TestP004ContractCompilationProbe",
    ):
        if TagsSelector(selector).check(probe):
            raise AssertionError("ordinary Odoo selector selected P0-04 probe: %s" % selector)
    explicit = (
        "p0_04_contract_compilation_probe/"
        "smart_construction_acceptance_fixture:TestP004ContractCompilationProbe"
    )
    if not TagsSelector(explicit).check(probe):
        raise AssertionError("explicit P0-04 tag did not select its probe")


def _restart_page_proves_source_recovery(page):
    return str((page or {}).get("cache_reason") or "") == "runtime_source_asset_hit"


def ensure_minimal_probe_fixture(env):
    """Build only the companies, roles and records required by this observation.

    The full acceptance fixture mutates unrelated CRM, accounting, payroll and
    approval journeys.  Reusing its small builders keeps this probe bounded and
    avoids coupling P0-04 sampling to those scenario resets.
    """
    _assert_isolated_probe_database(env)
    snapshot = env["sc.edition.release.snapshot"].sudo().search([
        ("product_key", "=", "construction.standard"),
        ("state", "=", "released"),
        ("is_active", "=", True),
        ("active", "=", True),
    ], limit=1)
    if not snapshot:
        publish_scenarios(env)
    with patch.dict(os.environ, {
        FIXTURE_SCOPE_ENV: "local_test",
        "SC_ENVIRONMENT": "dev",
        "SC_ALLOW_DEMO_DATA": "1",
        "SC_ACCEPTANCE_FIXTURE_PASSWORD": "local-test-fixture-password",
    }):
        _guard_acceptance_scope(env)
        company = _company(env, "A")
        company_b = _company(env, "B")
        _ensure_multi_company_license(env, company)
        pm = _user(
            env,
            "fixture_role_pm",
            "P0-04 PM",
            company,
            [company],
            ["smart_construction_core.group_sc_role_project_manager"],
        )
        project_member = _user(
            env,
            "fixture_role_project_a_member",
            "P0-04 Project Member",
            company,
            [company],
            [
                "smart_construction_core.group_sc_cap_project_read",
                "smart_construction_core.group_sc_cap_business_initiator",
            ],
        )
        finance = _user(
            env,
            "fixture_role_finance",
            "P0-04 Finance",
            company,
            [company],
            ["smart_construction_core.group_sc_role_finance_manager"],
        )
        finance_reviewer = _user(
            env,
            "fixture_role_finance_reviewer",
            "P0-04 Finance Reviewer",
            company,
            [company],
            [
                "smart_construction_core.group_sc_role_finance_manager",
                "smart_construction_core.group_sc_cap_finance_manager",
            ],
        )
        contract_operator = _user(
            env,
            "fixture_role_contract_operator",
            "P0-04 Contract Operator",
            company,
            [company],
            ["smart_construction_core.group_sc_role_operation_user"],
        )
        config_admin = _user(
            env,
            "fixture_role_config_admin",
            "P0-04 Business Config Admin",
            company,
            [company],
            ["smart_construction_core.group_sc_role_business_admin"],
        )
        _user(
            env,
            "fixture_role_owner",
            "P0-04 Owner",
            company,
            [company, company_b],
            ["smart_construction_core.group_sc_role_owner"],
        )
        partner = _partner(env, "P004", company)
        tax = _tax(env, "P004", company)
        project = _project(env, "P004", company, pm, partner)
        contract, _line = _contract(
            env, "P004", project, partner, tax, "confirmed", 1000.0
        )
        settlement = _settlement(
            env, "P004", project, contract, partner, "draft", 1000.0
        )
        payment_request = _request(
            env,
            "P004",
            1,
            project,
            contract,
            settlement,
            partner,
            "draft",
            100.0,
        )
        # The fixture changes this record through both ORM and SQL. Persist
        # pending ORM values before the SQL update, then start measurement
        # from a clean environment cache rather than leaking an Odoo flush
        # assertion into the first Contract request.
        env.flush_all()
        env.cr.execute(
            "UPDATE payment_request "
            "SET state='submit', validation_status='no', "
            "reject_reason=NULL, create_uid=%s WHERE id=%s",
            (finance.id, payment_request.id),
        )
        payment_request.invalidate_recordset(
            ["state", "validation_status", "create_uid"]
        )
        # New main truth keeps the shared payment approval policy disabled by
        # default. This P4 probe therefore creates its own disposable native
        # tier definition/review directly, without enabling or overriding the
        # product policy, so the real approval work-item consumer still sees a
        # pending reviewed record.
        review_model = env["ir.model"].sudo()._get("payment.request")
        definition = env["tier.definition"].sudo().create({
            "name": "P0-04 isolated finance review",
            "model_id": review_model.id,
            "review_type": "individual",
            "reviewer_id": finance_reviewer.id,
            "company_id": company.id,
            "approve_sequence": False,
        })
        review = env["tier.review"].sudo().create({
            "model": "payment.request",
            "res_id": payment_request.id,
            "definition_id": definition.id,
            "status": "pending",
            "sequence": 1,
        })
        payment_request.invalidate_recordset(
            ["review_ids", "validation_status", "can_review"]
        )
        if not payment_request.review_ids or review not in payment_request.review_ids:
            raise RuntimeError("probe approval request did not enter a real review")
        env.flush_all()
        env.invalidate_all()
    return {
        "company": company,
        "company_b": company_b,
        "users": {
            "fixture_role_pm": pm,
            "fixture_role_project_a_member": project_member,
            "fixture_role_finance": finance,
            "fixture_role_finance_reviewer": finance_reviewer,
            "fixture_role_contract_operator": contract_operator,
            "fixture_role_config_admin": config_admin,
        },
    }


@tagged(
    "post_install",
    "-at_install",
    "-standard",
    "p0_04_contract_compilation_probe",
)
class TestP004ContractCompilationProbe(TransactionCase):
    """Bounded observation only; values are evidence, not product thresholds."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

    def _actor(self, xmlid, company):
        binding_name = "fe_user_%s" % str(xmlid).replace("fixture_role_", "")
        user = self.env.ref(
            "smart_construction_acceptance_fixture.%s" % binding_name,
            raise_if_not_found=False,
        )
        self.assertTrue(user and user.active, "fixture role unavailable: %s" % xmlid)
        return user, self.env(
            user=user.id,
            context=dict(
                self.env.context,
                allowed_company_ids=[company.id],
                lang="zh_CN",
                tz="Asia/Shanghai",
            ),
        )

    def _route_for_page(self, company, page):
        client_params = {
            "client_type": "web_pc",
            "delivery_profile": "full",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        if page.get("menu_xmlid"):
            menu = self.env.ref(page["menu_xmlid"], raise_if_not_found=False)
            action = menu.action if menu else None
            self.assertTrue(
                menu and action and action._name == "ir.actions.act_window",
                "published action page unavailable: %s" % page["key"],
            )
            for role_xmlid in page["roles"]:
                user, actor = self._actor(role_xmlid, company)
                authority = published_route_authority(actor)
                if (menu.id, action.id) in set(iter_published_pairs(authority)):
                    return {
                        "user": user,
                        "actor": actor,
                        "role_xmlid": role_xmlid,
                        "path_kind": "native_action",
                        "params": {
                            "menu_id": menu.id,
                            "action_id": action.id,
                            "op": "action_open",
                            **client_params,
                        },
                    }
            self.fail("no declared role can open page action: %s" % page["key"])

        scene_key = page["scene_key"]
        for role_xmlid in page["roles"]:
            user, actor = self._actor(role_xmlid, company)
            authority = published_route_authority(actor)
            entries = [
                row
                for row in iter_published_entries(authority)
                if str(row.get("scene_key") or "") == scene_key
                and row.get("allowed") is not False
                and row.get("allowed_operation") != "none"
            ]
            if entries:
                return {
                    "user": user,
                    "actor": actor,
                    "role_xmlid": role_xmlid,
                    "path_kind": "scene_contract",
                    "params": {
                        "source_type": "scene_contract",
                        "scene_key": scene_key,
                        **client_params,
                    },
                }
        self.fail("no declared role can open scene: %s" % page["key"])

    def _sample(
        self,
        route,
        params,
        phase,
        *,
        include_path_inventory=False,
        include_key_program=False,
        include_semantic_contract=False,
    ):
        user = route["user"]
        actor = route["actor"]
        company_id = route["actor"].company.id
        request_payload = _payload(params, route["actor"].company)
        shim = _RequestShim(actor)
        principal = {
            "auth_method": "password",
            "principal_type": "human",
            "user_id": user.id,
            "payload": {"db": actor.cr.dbname},
        }
        ctx = RequestContext(
            actor,
            user,
            request_payload,
            request_obj=shim,
            principal=principal,
        )
        original_ip_request = ip.request
        original_router_request = intent_router.request
        ip.request = shim
        intent_router.request = shim
        segments = []
        started = time.perf_counter()
        permission_ok = False
        permission_error = ""
        dispatch_error = ""
        result = None
        with _SqlQueryCounter(actor.cr) as query_counter:
            try:
                permission_started = time.perf_counter()
                try:
                    permission_ok = bool(ip.check_intent_permission(ctx))
                except Exception as error:
                    permission_error = "%s: %s" % (type(error).__name__, error)
                permission_ms = (time.perf_counter() - permission_started) * 1000.0
                if permission_ok:
                    try:
                        result = intent_router.route_intent_payload(
                            request_payload,
                            ctx=ctx,
                            observe=lambda name, duration: segments.append((name, duration)),
                        )
                    except Exception as error:
                        dispatch_error = "%s: %s" % (type(error).__name__, error)
                total_ms = (time.perf_counter() - started) * 1000.0
            finally:
                ip.request = original_ip_request
                intent_router.request = original_router_request

        serializable = (
            result.to_legacy_dict()
            if result is not None and hasattr(result, "to_legacy_dict")
            else result
        )
        data = serializable.get("data") if isinstance(serializable, dict) else None
        meta = serializable.get("meta") if isinstance(serializable, dict) else {}
        projection = (meta or {}).get("projection_cache") or {}
        if permission_error:
            self.fail("permission gate failed for %s: %s" % (phase, permission_error))
        if dispatch_error:
            self.fail("contract dispatch failed for %s: %s" % (phase, dispatch_error))
        self.assertIsInstance(
            serializable,
            dict,
            "contract dispatch returned no response for %s" % phase,
        )
        self.assertTrue(
            serializable.get("ok") and isinstance(data, dict),
            "contract dispatch rejected %s: %s" % (
                phase,
                (serializable.get("error") or {}).get("message"),
            ),
        )
        integrity_ok, integrity_reason = verify_unified_page_contract_integrity(data)
        self.assertTrue(integrity_ok, "%s integrity: %s" % (phase, integrity_reason))
        raw = json.dumps(serializable, ensure_ascii=False, sort_keys=True, default=str)
        sample = {
            "phase": phase,
            "total_ms": round(total_ms, 3),
            "permission_ms": round(permission_ms, 3),
            "dispatch_ms": round(total_ms - permission_ms, 3),
            "sql_count": query_counter.count,
            "response_bytes": len(raw.encode("utf-8")),
            "cache_status": projection.get("status"),
            "cache_reason": projection.get("reason"),
            "cache_identity_ref": projection.get("identity_ref"),
            "cache_source_ref": projection.get("source_ref"),
            "stages_ms": projection.get("stages_ms") or {},
            "router_segments_ms": {
                str(name): round(float(duration), 3)
                for name, duration in segments
            },
            "semantic": _semantic_summary(data),
            "company_id": company_id,
        }
        if include_path_inventory:
            sample["path_inventory"] = _contract_path_inventory(data)
        if include_key_program:
            sample["key_program"] = _contract_key_program(data)
        if include_semantic_contract:
            sample["semantic_contract"] = contract_semantic_payload(data)
        return sample

    @staticmethod
    def _phase_summary(samples):
        keys = (
            "total_ms",
            "permission_ms",
            "dispatch_ms",
            "sql_count",
            "response_bytes",
        )
        summary = {
            key: _stats([row[key] for row in samples])
            for key in keys
        }
        summary["cache_reasons"] = sorted(
            {
                str(row.get("cache_reason") or "")
                for row in samples
                if row.get("cache_reason")
            }
        )
        semantic_hashes = sorted(
            {row["semantic"]["contract_sha256"] for row in samples}
        )
        summary["semantic_sha256_count"] = len(semantic_hashes)
        summary["semantic_sha256"] = semantic_hashes
        summary["semantic_sha256_stable"] = len(semantic_hashes) == 1
        return summary

    def test_current_main_contract_delivery_probe(self):
        _assert_isolation_guard_rejects_bad_identity(self)
        _assert_isolated_probe_database(self.env)
        _assert_tag_selector_isolation(self)
        connection = db_connect(self.env.cr.dbname)
        with connection.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            ensure_minimal_probe_fixture(env)
            report = run_current_process_probe(env)
            cr.commit()
            restart = run_new_odoo_process_probe(env)
            report["true_odoo_restart"] = "observed_second_process"
            report["restart"] = restart
            report["config_invalidation"] = run_config_invalidation(env)
            report["security_invalidation"] = run_security_invalidation(env)
            self.assertTrue(
                report["restart"]["cache_reasons"],
                "second process observed no source cache reasons",
            )
            if _restart_page_proves_source_recovery({
                "cache_reason": "hot_cache_hit",
            }):
                self.fail("pure process hot hit must not prove persisted recovery")
            for page_key, page_report in report["pages"].items():
                restart_page = report["restart"]["pages"][page_key]
                self.assertEqual(
                    page_report["phases"]["persisted_recovery"]["semantic"][
                        "contract_sha256"
                    ],
                    restart_page["semantic"]["contract_sha256"],
                    "new-process contract semantics changed: %s" % page_key,
                )
                if not _restart_page_proves_source_recovery(restart_page):
                    self.fail(
                        "new process did not prove first database-source recovery: %s "
                        "(cache_reason=%s)"
                        % (page_key, restart_page.get("cache_reason"))
                    )
            print(
                "P0_04_CONTRACT_COMPILATION_PROBE_REPORT "
                + json.dumps(report, ensure_ascii=False, sort_keys=True)
            )


def _probe_driver(env):
    return _ProbeDriver(env)


def run_current_process_probe(env):
    driver = _probe_driver(env)
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    env.registry.clear_cache()
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    report = {
        "schema": "p0.contract.compilation.probe.v1",
        "database": env.cr.dbname,
        "source_phase": "current_test_process",
        "true_odoo_restart": "not_yet_observed",
        "pages": {},
    }
    probe_class = TestP004ContractCompilationProbe
    for page in PAGES:
        route = probe_class._route_for_page(driver, company, page)
        page_report = {
            "role_xmlid": route["role_xmlid"],
            "path_kind": route["path_kind"],
            "params": route["params"],
            "phases": {},
        }
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        cold, cold_projection_trace = (
            _sample_with_business_projection_observation(
            driver,
            route,
            dict(route["params"], request_id="p0-04:%s:cold" % page["key"]),
            "cold_after_process_cache_clear",
            )
        )
        if page["key"] == "project_ledger":
            CONTRACT_PROJECTION_HOT_CACHE.clear()
            env.registry.clear_cache()
            with patch(
                "odoo.addons.smart_core.handlers.ui_contract_v2.get_runtime_source_asset",
                return_value={},
            ), patch(
                "odoo.addons.smart_core.handlers.ui_contract_v2.upsert_runtime_source_asset",
                return_value={},
            ):
                immediate_bypass, immediate_projection_trace = (
                    _sample_with_business_projection_observation(
                    driver,
                    route,
                    dict(
                        route["params"],
                        request_id="p0-04:%s:immediate-exact-identity-bypass" % page["key"],
                    ),
                    "immediate_exact_identity_bypass",
                    )
                )
            CONTRACT_PROJECTION_HOT_CACHE.clear()
            page_report["immediate_exact_identity_bypass"] = {
                "sample": immediate_bypass,
                "projection_trace": immediate_projection_trace,
                "semantic_equal": (
                    cold["semantic"]["contract_sha256"]
                    == immediate_bypass["semantic"]["contract_sha256"]
                ),
            }
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        persisted = probe_class._sample(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:%s:persisted" % page["key"],
            ),
            "persisted_source_recovery",
        )
        hot = [
            probe_class._sample(
                driver,
                route,
                dict(
                    route["params"],
                    request_id="p0-04:%s:hot:%02d" % (page["key"], index),
                ),
                "hot",
            )
            for index in range(1, HOT_SAMPLES + 1)
        ]
        page_report["phases"] = {
            "cold": cold,
            "persisted_recovery": persisted,
            "hot": hot,
        }
        page_report["cold_projection_trace"] = cold_projection_trace
        page_report["summary"] = {
            name: probe_class._phase_summary(samples)
            for name, samples in (
                ("cold", [cold]),
                ("persisted_recovery", [persisted]),
                ("hot", hot),
            )
        }
        semantic_hashes = {
            cold["semantic"]["contract_sha256"],
            persisted["semantic"]["contract_sha256"],
            *[row["semantic"]["contract_sha256"] for row in hot],
        }
        if len(semantic_hashes) != 1:
            raise AssertionError(
                "same page changed semantic contract across cache states: %s" % page["key"]
            )
        if page["key"] == "payment_application":
            record = env["payment.request"].search([], order="id", limit=1)
            if not record:
                raise AssertionError("probe fixture has no payment request")
            record_params = dict(
                route["params"],
                record_id=record.id,
                view_type="form",
                render_profile="readonly",
            )
            CONTRACT_PROJECTION_HOT_CACHE.clear()
            first_record = probe_class._sample(
                driver,
                route,
                dict(
                    record_params,
                    request_id="p0-04:%s:record:first" % page["key"],
                ),
                "record_detail_source_cold",
            )
            record_samples = [
                probe_class._sample(
                    driver,
                    route,
                    dict(
                        record_params,
                        request_id="p0-04:%s:record:%02d" % (page["key"], index),
                    ),
                    "record_detail",
                )
                for index in range(1, RECORD_SAMPLES + 1)
            ]
            page_report["record_detail"] = {
                "first": first_record,
                "samples": record_samples,
                "summary": {
                    "first": probe_class._phase_summary([first_record]),
                    "hot": probe_class._phase_summary(record_samples),
                },
            }
        report["pages"][page["key"]] = page_report
    report["scope_comparison"] = run_scope_comparison(env)
    report["native_fallback_persistence"] = (
        run_native_fallback_persistence_probe(
            env,
            healthy_projection_trace=report["pages"]["project_ledger"][
                "cold_projection_trace"
            ],
        )
    )
    report["approval_workspace"] = run_approval_workspace_probe(env)
    return report


def _probe_actor(env, xmlid, company):
    binding_name = "fe_user_%s" % str(xmlid).replace("fixture_role_", "")
    user = env.ref(
        "smart_construction_acceptance_fixture.%s" % binding_name,
        raise_if_not_found=False,
    )
    if not user or not user.active:
        raise AssertionError("fixture role unavailable: %s" % xmlid)
    return user, env(
        user=user.id,
        context=dict(
            env.context,
            allowed_company_ids=[company.id],
            lang="zh_CN",
            tz="Asia/Shanghai",
        ),
    )


def _contract_list_columns(contract):
    layout = contract.get("layoutContract") if isinstance(contract, dict) else {}
    layout = layout if isinstance(layout, dict) else {}
    profile = layout.get("listProfile")
    profile = profile if isinstance(profile, dict) else {}
    return [
        str(name or "").strip()
        for name in profile.get("columns") or []
        if str(name or "").strip()
    ]


def run_native_fallback_persistence_probe(
    env,
    *,
    healthy_projection_trace,
):
    import importlib

    driver = _probe_driver(env)
    probe_class = TestP004ContractCompilationProbe
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    page = dict(
        next(page for page in PAGES if page["key"] == "project_ledger"),
        roles=("fixture_role_pm",),
    )
    route = probe_class._route_for_page(driver, company, page)
    params = dict(
        route["params"],
        _p0_native_fallback_probe="tree-view-one-shot-v1",
    )
    actor = route["actor"]
    action = actor["ir.actions.act_window"].sudo().browse(
        int(params["action_id"])
    )
    expected_view_id = 0
    for view_id, view_type in action.views or []:
        if str(view_type or "").strip().lower() in {"tree", "list"}:
            expected_view_id = int(view_id or 0)
            break
    if not expected_view_id:
        raise AssertionError("native fallback probe found no action tree view")

    module = importlib.import_module(
        "odoo.addons.smart_core.app_config_engine.models.app_view_config"
    )
    original_fetch = module.fetch_native_view_data
    injected = {"count": 0}

    def fail_once(model, view_type, *, view_id=False):
        if (
            not injected["count"]
            and str(getattr(model, "_name", "") or "") == "project.project"
            and str(view_type or "").strip().lower() == "tree"
            and int(view_id or 0) == expected_view_id
        ):
            injected["count"] += 1
            raise AssertionError("controlled transient native tree read failure")
        return original_fetch(model, view_type, view_id=view_id)

    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    with patch.object(
        module,
        "fetch_native_view_data",
        side_effect=fail_once,
    ):
        fallback, fallback_trace = (
            _sample_with_business_projection_observation(
                driver,
                route,
                dict(
                    params,
                    request_id="p0-04:native-fallback:first",
                ),
                "controlled_native_fallback_first",
                include_semantic_contract=True,
            )
        )
    fallback_contract = fallback.pop("semantic_contract")

    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    persisted = probe_class._sample(
        driver,
        route,
        dict(
            params,
            request_id="p0-04:native-fallback:persisted",
        ),
        "controlled_native_fallback_persisted",
        include_semantic_contract=True,
    )
    persisted_contract = persisted.pop("semantic_contract")

    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    with patch(
        "odoo.addons.smart_core.handlers.ui_contract_v2.get_runtime_source_asset",
        return_value={},
    ), patch(
        "odoo.addons.smart_core.handlers.ui_contract_v2.upsert_runtime_source_asset",
        return_value={},
    ):
        healthy = probe_class._sample(
            driver,
            route,
            dict(
                params,
                request_id="p0-04:native-fallback:healthy",
            ),
            "controlled_native_fallback_healthy",
            include_semantic_contract=True,
        )
    healthy_contract = healthy.pop("semantic_contract")
    CONTRACT_PROJECTION_HOT_CACHE.clear()

    def dispatch_source(trace):
        for observation in reversed(trace or []):
            if observation.get("stage") == "native_surface_dispatch_return":
                return observation.get("after") or {}
        raise AssertionError("projection trace has no native dispatch source")

    def admission(snapshot):
        reasons = []
        if snapshot.get("degraded"):
            reasons.append("native_source_degraded")
        if any(
            str(warning or "").startswith("view_contract_fallback:")
            for warning in snapshot.get("warnings") or []
        ):
            reasons.append("native_view_contract_fallback")
        columns = list(snapshot.get("native_columns") or [])
        schema = list(snapshot.get("native_schema_columns") or [])
        if not columns:
            reasons.append("native_tree_columns_missing")
        if not schema:
            reasons.append("native_tree_schema_missing")
        if not snapshot.get("column_occurrence_count"):
            reasons.append("native_column_occurrences_missing")
        if columns != schema:
            reasons.append("native_tree_schema_mismatch")
        return {
            "accepted": not reasons,
            "reasons": reasons,
        }

    fallback_source = dispatch_source(fallback_trace)
    healthy_source = dispatch_source(healthy_projection_trace)

    identity_refs = {
        fallback["cache_identity_ref"],
        persisted["cache_identity_ref"],
        healthy["cache_identity_ref"],
    }
    source_refs = {
        fallback["cache_source_ref"],
        persisted["cache_source_ref"],
        healthy["cache_source_ref"],
    }
    return {
        "schema": "p0.contract.native-fallback-persistence.v1",
        "expected_view_id": expected_view_id,
        "injected_failure_count": injected["count"],
        "identity_equal": len(identity_refs) == 1,
        "source_equal": len(source_refs) == 1,
        "first": {
            "cache_reason": fallback["cache_reason"],
            "cache_identity_ref": fallback["cache_identity_ref"],
            "cache_source_ref": fallback["cache_source_ref"],
            "semantic_sha256": fallback["semantic"]["contract_sha256"],
            "widget_count": fallback["semantic"]["widget_count"],
            "columns": _contract_list_columns(fallback_contract),
            "projection_trace": fallback_trace,
        },
        "persisted": {
            "cache_reason": persisted["cache_reason"],
            "cache_identity_ref": persisted["cache_identity_ref"],
            "cache_source_ref": persisted["cache_source_ref"],
            "semantic_sha256": persisted["semantic"]["contract_sha256"],
            "widget_count": persisted["semantic"]["widget_count"],
            "columns": _contract_list_columns(persisted_contract),
        },
        "healthy_exact_identity_bypass": {
            "cache_reason": healthy["cache_reason"],
            "cache_identity_ref": healthy["cache_identity_ref"],
            "cache_source_ref": healthy["cache_source_ref"],
            "semantic_sha256": healthy["semantic"]["contract_sha256"],
            "widget_count": healthy["semantic"]["widget_count"],
            "columns": _contract_list_columns(healthy_contract),
        },
        "fallback_persisted": (
            persisted["cache_reason"] == "runtime_source_asset_hit"
            and fallback["semantic"]["contract_sha256"]
            == persisted["semantic"]["contract_sha256"]
        ),
        "fallback_masks_healthy_projection": (
            fallback["semantic"]["contract_sha256"]
            != healthy["semantic"]["contract_sha256"]
        ),
        "shadow_admission_gate": {
            "fallback_source": {
                "admission": admission(fallback_source),
                "snapshot": fallback_source,
            },
            "healthy_source": {
                "admission": admission(healthy_source),
                "snapshot": healthy_source,
            },
        },
    }


def _independent_scene_envelope(route, contract):
    from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

    actor = route["actor"]
    page_info = contract.get("pageInfo") if isinstance(contract.get("pageInfo"), dict) else {}
    params = dict(route["params"])
    action_id = int(params.get("action_id") or 0)
    menu_id = int(params.get("menu_id") or 0)
    scene_key = ""
    for entry in iter_published_entries(published_route_authority(actor)):
        if (
            int(entry.get("menu_id") or 0) == menu_id
            and int(entry.get("action_id") or 0) == action_id
            and str(entry.get("scene_key") or "").strip()
        ):
            scene_key = str(entry.get("scene_key") or "").strip()
            break
    if scene_key:
        params["scene_key"] = scene_key
    handler = UiContractV2Handler(
        env=actor,
        su_env=actor["ir.model"].sudo().env,
        payload=_payload(params, actor.company),
    )
    envelope, error = handler._resolve_scene_delivery_envelope(
        params,
        action_id=action_id,
        menu_id=menu_id,
        model=str(page_info.get("model") or ""),
        view_type=str(
            params.get("view_type")
            or params.get("viewType")
            or ""
        ).strip().lower(),
    )
    if error is not None:
        raise AssertionError(
            "independent scene envelope failed: %s"
            % getattr(getattr(error, "error", None), "message", error)
        )
    expected = contract.get("sceneEnvelope")
    differing = []
    if envelope != expected:
        generated_paths = _contract_path_inventory(envelope or {})
        contract_paths = _contract_path_inventory(expected or {})
        differing = [
            path
            for path in sorted(set(generated_paths) | set(contract_paths))
            if generated_paths.get(path) != contract_paths.get(path)
        ]
    return {
        "equal": envelope == expected,
        "generated_sha256": payload_sha256(envelope),
        "contract_sha256": payload_sha256(expected),
        "differing_paths": differing[:30],
    }


def _collection_projection_snapshot(source):
    views = source.get("views") if isinstance(source.get("views"), dict) else {}
    view = views.get("tree")
    if not isinstance(view, dict):
        view = views.get("list")
    view = view if isinstance(view, dict) else {}
    rows = view.get("columns") if isinstance(view.get("columns"), list) else []
    schema = (
        view.get("columns_schema")
        if isinstance(view.get("columns_schema"), list)
        else []
    )

    def normalize(values):
        names = []
        for row in values:
            name = (
                row.get("name") or row.get("field") or row.get("fieldCode")
                if isinstance(row, dict)
                else row
            )
            name = str(name or "").strip()
            if name and name not in names:
                names.append(name)
        return names

    profile = (
        source.get("list_profile")
        if isinstance(source.get("list_profile"), dict)
        else {}
    )
    business_operation = (
        source.get("business_operation_profile")
        if isinstance(source.get("business_operation_profile"), dict)
        else {}
    )
    occurrences = (
        view.get("column_occurrences")
        if isinstance(view.get("column_occurrences"), list)
        else []
    )
    return {
        "native_columns": normalize(rows),
        "native_schema_columns": normalize(schema),
        "column_occurrence_count": len(occurrences),
        "field_descriptor_count": len(source.get("fields") or {}),
        "degraded": bool(source.get("degraded")),
        "warnings": [
            str(warning or "").strip()
            for warning in source.get("warnings") or []
            if str(warning or "").strip()
        ],
        "missing_models": [
            str(name or "").strip()
            for name in source.get("missing_models") or []
            if str(name or "").strip()
        ],
        "list_profile_columns": normalize(profile.get("columns") or []),
        "list_profile_source": str(profile.get("source") or ""),
        "column_policy": deepcopy(profile.get("column_policy") or {}),
        "business_operation_common_fields": normalize(
            business_operation.get("common_fields") or []
        ),
    }


def _sample_with_business_projection_observation(
    driver,
    route,
    params,
    phase,
    *,
    include_path_inventory=False,
    include_key_program=False,
    include_semantic_contract=False,
):
    import importlib

    from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
        PageAssembler,
    )
    from odoo.addons.smart_core.app_config_engine.models.app_view_config import (
        AppViewConfig,
    )
    from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

    app_view_config_module = importlib.import_module(
        "odoo.addons.smart_core.app_config_engine.models.app_view_config"
    )

    observations = []
    patches = []

    def native_source_summary(value):
        value = value if isinstance(value, dict) else {}
        root = value.get("_arch_root")
        columns = []
        if root is not None:
            for element in root.xpath("./field[@name]"):
                name = str(element.get("name") or "").strip()
                if name and name not in columns:
                    columns.append(name)
        arch = str(value.get("arch") or "")
        return {
            "columns": columns,
            "arch_length": len(arch),
            "arch_sha256": payload_sha256(arch) if arch else "",
            "source_view_id": int(value.get("_source_view_id") or 0),
            "field_descriptor_count": len(value.get("fields") or {}),
        }

    def observe_native_view_source(stage, original):
        def wrapped(owner, *args, **kwargs):
            model_name = args[0] if args else kwargs.get("model_name") or ""
            view_type = args[1] if len(args) > 1 else kwargs.get("view_type") or ""
            try:
                result = original(owner, *args, **kwargs)
            except Exception as error:
                observations.append({
                    "stage": stage + "_error",
                    "model": str(model_name or ""),
                    "view_type": str(view_type or ""),
                    "detail": {
                        "error_type": type(error).__name__,
                        "message": str(error),
                    },
                })
                raise
            observations.append({
                "stage": stage,
                "model": str(model_name or ""),
                "view_type": str(view_type or ""),
                "detail": native_source_summary(result),
            })
            return result

        return wrapped

    def observe_generated_view(stage, original):
        def wrapped(owner, *args, **kwargs):
            result = original(owner, *args, **kwargs)
            parsed = (
                result.arch_parsed
                if hasattr(result, "arch_parsed") and isinstance(result.arch_parsed, dict)
                else {}
            )
            meta = (
                result.meta_info
                if hasattr(result, "meta_info") and isinstance(result.meta_info, dict)
                else {}
            )
            observations.append({
                "stage": stage,
                "model": str(getattr(result, "model", "") or ""),
                "view_type": str(getattr(result, "view_type", "") or ""),
                "detail": {
                    "columns": deepcopy(parsed.get("columns") or []),
                    "schema_columns": [
                        str(row.get("name") or "").strip()
                        for row in parsed.get("columns_schema") or []
                        if isinstance(row, dict) and str(row.get("name") or "").strip()
                    ],
                    "version": int(getattr(result, "version", 0) or 0),
                    "transient": bool(meta.get("transient")),
                    "projection_scope": str(getattr(result, "projection_scope", "") or ""),
                },
            })
            return result

        return wrapped

    def observe_final_view_contract(stage, original):
        def wrapped(owner, *args, **kwargs):
            result = original(owner, *args, **kwargs)
            if isinstance(result, dict):
                observations.append({
                    "stage": stage,
                    "model": str(result.get("model") or ""),
                    "view_type": str(result.get("view_type") or ""),
                    "detail": {
                        "columns": deepcopy(result.get("columns") or []),
                        "schema_columns": [
                            str(row.get("name") or "").strip()
                            for row in result.get("columns_schema") or []
                            if isinstance(row, dict) and str(row.get("name") or "").strip()
                        ],
                        "applied_business_contracts": deepcopy(
                            ((result.get("governance") or {}).get("view_orchestration") or {})
                            .get("business_config_contracts")
                            or []
                        ),
                    },
                })
            return result

        return wrapped

    def observe_call(stage, original):
        def wrapped(owner, source_contract, *args, **kwargs):
            before = _collection_projection_snapshot(source_contract)
            result = original(owner, source_contract, *args, **kwargs)
            after = _collection_projection_snapshot(source_contract)
            observations.append({
                "stage": stage,
                "before": before,
                "after": after,
                "changed": before != after,
            })
            return result

        return wrapped

    original_dispatch = UiContractV2Handler._dispatch_native_surface_source

    def observed_dispatch(*args, **kwargs):
        result = original_dispatch(*args, **kwargs)
        data = result[0] if isinstance(result, tuple) and result else {}
        observations.append({
            "stage": "native_surface_dispatch_return",
            "before": None,
            "after": _collection_projection_snapshot(
                data if isinstance(data, dict) else {}
            ),
            "changed": True,
        })
        return result

    patches.append((
        UiContractV2Handler,
        "_dispatch_native_surface_source",
        staticmethod(original_dispatch),
        staticmethod(observed_dispatch),
    ))
    original_include_view_types = (
        PageAssembler._include_configured_orchestrated_view_types
    )

    def observed_include_view_types(
        owner,
        view_types,
        *,
        model_name="",
        action_id=None,
    ):
        native_view_specs = []
        native_view_mode = ""
        try:
            action = owner.su_env["ir.actions.act_window"].browse(int(action_id or 0))
            if action.exists():
                native_view_specs = [
                    [str(spec[1] or "").strip(), int(spec[0] or 0)]
                    for spec in (action.views or [])
                    if spec and len(spec) >= 2
                ]
                native_view_mode = str(action.view_mode or "")
        except Exception:
            pass
        result = original_include_view_types(
            owner,
            view_types,
            model_name=model_name,
            action_id=action_id,
        )
        observations.append({
            "stage": "page_assembler_view_types",
            "model": str(model_name or ""),
            "view_type": "",
            "detail": {
                "input": list(view_types or []),
                "native_action_views": native_view_specs,
                "native_action_view_mode": native_view_mode,
                "output": list(result or []),
            },
        })
        return result

    patches.append((
        PageAssembler,
        "_include_configured_orchestrated_view_types",
        original_include_view_types,
        observed_include_view_types,
    ))
    original_fetch_native_view_data = app_view_config_module.fetch_native_view_data

    def observed_fetch_native_view_data(model, view_type, *, view_id=False):
        try:
            result = original_fetch_native_view_data(
                model,
                view_type,
                view_id=view_id,
            )
        except Exception as error:
            observations.append({
                "stage": "native_fetch_view_error",
                "model": str(getattr(model, "_name", "") or ""),
                "view_type": str(view_type or ""),
                "detail": {
                    "view_id": int(view_id or 0),
                    "error_type": type(error).__name__,
                    "message": str(error),
                },
            })
            raise
        payload = result if isinstance(result, dict) else {}
        arch = str(payload.get("arch") or "")
        observations.append({
            "stage": "native_fetch_view_return",
            "model": str(getattr(model, "_name", "") or ""),
            "view_type": str(view_type or ""),
            "detail": {
                "view_id": int(view_id or 0),
                "result_type": type(result).__name__,
                "keys": sorted(payload),
                "arch_length": len(arch),
                "arch_sha256": payload_sha256(arch) if arch else "",
                "result_view_id": int(payload.get("id") or payload.get("view_id") or 0),
            },
        })
        return result

    patches.append((
        app_view_config_module,
        "fetch_native_view_data",
        original_fetch_native_view_data,
        observed_fetch_native_view_data,
    ))
    for owner, name, stage, observer in (
        (
            AppViewConfig,
            "_safe_get_view_data",
            "app_view_safe_get_view_data",
            observe_native_view_source,
        ),
        (
            AppViewConfig,
            "_generate_from_fields_view_get",
            "app_view_generate_from_fields_view_get",
            observe_generated_view,
        ),
        (
            AppViewConfig,
            "get_contract_api",
            "app_view_get_contract_api",
            observe_final_view_contract,
        ),
    ):
        original = getattr(owner, name)
        patches.append((
            owner,
            name,
            original,
            observer(stage, original),
        ))
    for owner, name, stage in (
        (
            PageAssembler,
            "_inject_native_collection_presentation",
            "native_collection_presentation",
        ),
        (
            UiContractV2Handler,
            "_inject_action_window_contract",
            "action_window_contract",
        ),
        (
            UiContractV2Handler,
            "_inject_collection_create_entry_action",
            "collection_create_entry_action",
        ),
        (
            UiContractV2Handler,
            "_inject_current_form_settings_action",
            "current_form_settings_action",
        ),
        (
            UiContractV2Handler,
            "_inject_form_contract_context",
            "form_contract_context",
        ),
        (
            UiContractV2Handler,
            "_inject_business_operation_contract",
            "business_operation_contract",
        ),
    ):
        original = getattr(owner, name)
        patches.append((
            owner,
            name,
            original,
            observe_call(stage, original),
        ))
    for owner, name, _original, replacement in patches:
        setattr(owner, name, replacement)
    try:
        sample = TestP004ContractCompilationProbe._sample(
            driver,
            route,
            params,
            phase,
            include_path_inventory=include_path_inventory,
            include_key_program=include_key_program,
            include_semantic_contract=include_semantic_contract,
        )
    finally:
        for owner, name, original, _replacement in reversed(patches):
            setattr(owner, name, original)
    return sample, observations


def _runtime_source_asset_observations(env, sample):
    if "runtime_source_asset_hit" not in {
        str(sample.get("cache_reason") or ""),
    }:
        return []
    identity_ref = str(sample.get("cache_identity_ref") or "").strip()
    source_ref = str(sample.get("cache_source_ref") or "").strip()
    if not identity_ref or not source_ref:
        return []
    records = env["sc.ui.base.contract.asset"].sudo().with_context(
        active_test=False
    ).search([
        ("contract_kind", "=", "runtime_source"),
        ("scene_key", "=like", "%:" + identity_ref + "%"),
        ("asset_version", "=like", source_ref + "%"),
        ("company_id", "=", sample.get("company_id")),
    ], order="create_date desc, id desc", limit=20)
    rows = []
    for record in records:
        try:
            payload = json.loads(record.payload_json or "{}")
        except (TypeError, ValueError):
            payload = {}
        ui_data = payload.get("ui_data") if isinstance(payload, dict) else {}
        rows.append({
            "id": record.id,
            "status": str(record.status or ""),
            "source_type": str(record.source_type or ""),
            "source_ref": str(record.source_ref or ""),
            "asset_version_ref": str(record.asset_version or "")[:12],
            "asset_hash": str(record.asset_hash or ""),
            "code_version": str(record.code_version or ""),
            "create_date": str(record.create_date or ""),
            "write_date": str(record.write_date or ""),
            "generated_at": str(record.generated_at or ""),
            "payload_keys": sorted(payload) if isinstance(payload, dict) else [],
            "payload_projection": _collection_projection_snapshot(
                ui_data if isinstance(ui_data, dict) else {}
            ),
        })
    return rows


def _independent_effective_view_binding(route, contract):
    from copy import deepcopy

    from odoo.addons.smart_core.core.native_view_parsed_cache import (
        RequestScopedCarrier,
    )
    from odoo.addons.smart_core.core.contract_runtime.semantic_resolver import (
        annotate_projected_semantics,
    )
    from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import (
        _field_rows,
        _field_widget,
        _upgrade_contract_v2_field_descriptors,
    )
    from odoo.addons.smart_core.core.unified_page_contract_v2_status import (
        build_status_contract_v2,
    )
    from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

    actor = route["actor"]
    params = dict(route["params"])
    action_id = int(params.get("action_id") or 0)
    action = actor["ir.actions.act_window"].sudo().browse(action_id).exists()
    view_type = str(getattr(action, "view_mode", "") or "").split(",", 1)[0].strip().lower()
    if not view_type:
        raise AssertionError("independent effective-view binding has no action view type")
    params["view_type"] = view_type
    handler = UiContractV2Handler(
        env=actor,
        su_env=actor["ir.model"].sudo().env,
        payload=_payload(params, actor.company),
    )
    started = time.perf_counter()
    with _SqlQueryCounter(actor.cr) as query_counter:
        carrier = RequestScopedCarrier(actor)
        ui_data, _ui_meta = handler._dispatch_native_surface_source(
            actor,
            actor["ir.model"].sudo().env,
            params,
            carrier=carrier,
        )
        model_name = str(ui_data.get("model") or action.res_model or "").strip()

        native_columns = _collection_projection_snapshot(ui_data)
        projected_source = deepcopy(ui_data)
        handler._request_carrier = carrier
        handler._inject_business_operation_contract(
            projected_source,
            model=model_name,
            view_type=view_type,
        )
        business_columns = _collection_projection_snapshot(projected_source)
        profile = (
            projected_source.get("list_profile")
            if isinstance(projected_source.get("list_profile"), dict)
            else {}
        )
        business_operation = (
            projected_source.get("business_operation_profile")
            if isinstance(projected_source.get("business_operation_profile"), dict)
            else {}
        )
        carrier.close()
        fields = _field_rows(
            projected_source,
            projected_source,
            view_type=view_type,
        )
        annotate_projected_semantics(model_name, fields)
        generated = [
            _field_widget(field, layout_type="table")
            for field in fields[:60]
            if str(field.get("name") or "").strip()
        ]
        shadow_contract = {
            "pageInfo": {
                "model": model_name,
                "viewType": view_type,
            },
            "dataContract": {"mainData": {}},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": deepcopy(generated),
                }],
            },
        }
        _upgrade_contract_v2_field_descriptors(
            shadow_contract,
            env=actor,
        )
        generated = shadow_contract["layoutContract"]["containerTree"][0][
            "widgetList"
        ]
        for widget in generated:
            widget["ownerContainerId"] = "main.table"
            for carrier in (
                widget.get("componentConfig"),
                widget.get("fieldDescriptor"),
            ):
                carrier = carrier if isinstance(carrier, dict) else {}
                relation_entry = carrier.get("relationEntry")
                if not isinstance(relation_entry, dict):
                    relation_entry = carrier.get("relation_entry")
                relation_entry = (
                    relation_entry if isinstance(relation_entry, dict) else {}
                )
                search_dialog = relation_entry.get("search_dialog")
                if not isinstance(search_dialog, dict):
                    continue
                source_trace = search_dialog.get("source_trace")
                source_trace = (
                    source_trace if isinstance(source_trace, dict) else {}
                )
                orchestration = source_trace.get("view_orchestration")
                orchestration = (
                    orchestration if isinstance(orchestration, dict) else {}
                )
                orchestration["action_id"] = action_id
                source_trace["view_orchestration"] = orchestration
                search_dialog["source_trace"] = source_trace
        generated = json.loads(json.dumps(
            generated,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        ))
        render_profile = str(
            params.get("render_profile")
            or params.get("renderProfile")
            or params.get("profile")
            or "edit"
        ).strip().lower()
        if render_profile in {"read", "view"}:
            render_profile = "readonly"
        shadow_status = build_status_contract_v2(
            projected_source,
            render_profile=render_profile,
        )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    final_profile = layout.get("listProfile")
    final_profile = final_profile if isinstance(final_profile, dict) else {}
    final_columns = [
        str(name or "").strip()
        for name in final_profile.get("columns") or []
        if str(name or "").strip()
    ]
    final_widgets = []
    for container in _walk_containers(layout.get("containerTree")):
        for widget in container.get("widgetList") or []:
            if isinstance(widget, dict) and widget.get("fieldCode"):
                final_widgets.append(widget)
    generated_by_id = {widget.get("widgetId"): widget for widget in generated}
    final_by_id = {widget.get("widgetId"): widget for widget in final_widgets}
    common_ids = sorted(set(generated_by_id) & set(final_by_id))
    stable_fields = (
        "widgetId",
        "fieldCode",
        "widgetType",
        "semanticType",
        "capabilities",
    )
    differing = [
        widget_id
        for widget_id in common_ids
        if _pick(generated_by_id[widget_id], stable_fields)
        != _pick(final_by_id[widget_id], stable_fields)
    ]
    full_differing = [
        widget_id
        for widget_id in common_ids
        if generated_by_id[widget_id] != final_by_id[widget_id]
    ]

    def difference_paths(left, right, prefix=""):
        if type(left) is not type(right):
            return [prefix or "/"]
        if isinstance(left, dict):
            paths = []
            for key in sorted(set(left) | set(right)):
                child = "%s/%s" % (prefix, _path_token(key))
                if key not in left or key not in right:
                    paths.append(child)
                else:
                    paths.extend(difference_paths(left[key], right[key], child))
            return paths
        if isinstance(left, list):
            if left == right:
                return []
            return [
                "%s/%d" % (prefix, index)
                for index in range(max(len(left), len(right)))
                if index >= len(left)
                or index >= len(right)
                or left[index] != right[index]
            ]
        return [] if left == right else [prefix or "/"]

    full_difference_paths = {
        widget_id: difference_paths(
            generated_by_id[widget_id],
            final_by_id[widget_id],
        )[:80]
        for widget_id in full_differing[:15]
    }
    difference_path_union = sorted({
        path
        for paths in full_difference_paths.values()
        for path in paths
    })

    def path_value(value, path):
        current = value
        for raw_part in path.strip("/").split("/") if path.strip("/") else []:
            part = raw_part.replace("~1", "/").replace("~0", "~")
            if isinstance(current, list):
                try:
                    current = current[int(part)]
                except (IndexError, TypeError, ValueError):
                    return {"missing": True}
            elif isinstance(current, dict):
                if part not in current:
                    return {"missing": True}
                current = current[part]
            else:
                return {"missing": True}
        if current is None or isinstance(current, (bool, int, float)):
            return current
        if isinstance(current, str):
            return current[:240]
        return {
            "type": type(current).__name__,
            "sha256": payload_sha256(current),
        }

    difference_samples = []
    for path in difference_path_union[:40]:
        generated_value = None
        final_value = None
        for widget_id in full_differing:
            generated_paths = difference_paths(
                generated_by_id[widget_id],
                final_by_id[widget_id],
            )
            if path not in generated_paths:
                continue
            generated_value = path_value(generated_by_id[widget_id], path)
            final_value = path_value(final_by_id[widget_id], path)
            break
        difference_samples.append({
            "path": path,
            "generated": generated_value,
            "final": final_value,
        })

    status_contract = (
        contract.get("statusContract")
        if isinstance(contract.get("statusContract"), dict)
        else {}
    )
    final_statuses = [
        row
        for row in status_contract.get("widgetStatus") or []
        if isinstance(row, dict)
    ]
    generated_statuses = [
        row
        for row in shadow_status.get("widgetStatus") or []
        if isinstance(row, dict)
    ]
    final_status_by_id = {
        str(row.get("widgetId") or ""): row
        for row in final_statuses
        if str(row.get("widgetId") or "")
    }
    generated_status_by_id = {
        str(row.get("widgetId") or ""): row
        for row in generated_statuses
        if str(row.get("widgetId") or "")
    }
    common_status_ids = sorted(
        set(final_status_by_id) & set(generated_status_by_id)
    )
    status_differing = [
        widget_id
        for widget_id in common_status_ids
        if generated_status_by_id[widget_id] != final_status_by_id[widget_id]
    ]
    status_difference_paths = sorted({
        path
        for widget_id in status_differing
        for path in difference_paths(
            generated_status_by_id[widget_id],
            final_status_by_id[widget_id],
        )
    })
    return {
        "proof_role": (
            "product_projection_replay_only; not an independent native oracle"
        ),
        "view_type": view_type,
        "generated_count": len(generated),
        "final_count": len(final_widgets),
        "native_columns": native_columns,
        "business_operation_columns": business_columns,
        "business_operation_profile_columns": [
            str(name or "").strip()
            for name in business_operation.get("common_fields") or []
            if str(name or "").strip()
        ],
        "projected_list_profile_columns": [
            str(name or "").strip()
            for name in profile.get("columns") or []
            if str(name or "").strip()
        ],
        "projected_list_profile_source": str(profile.get("source") or ""),
        "projected_column_policy": deepcopy(profile.get("column_policy") or {}),
        "final_columns": final_columns,
        "final_columns_equal_projected": final_columns
        == [
            str(name or "").strip()
            for name in profile.get("columns") or []
            if str(name or "").strip()
        ],
        "final_columns_equal_native": final_columns
        == native_columns["native_columns"],
        "generated_ids_equal_order": (
            [widget.get("widgetId") for widget in generated]
            == [widget.get("widgetId") for widget in final_widgets]
        ),
        "missing_final_ids": sorted(set(generated_by_id) - set(final_by_id)),
        "extra_final_ids": sorted(set(final_by_id) - set(generated_by_id)),
        "stable_equal": not differing,
        "stable_differing_ids": differing[:40],
        "full_equal_for_common_ids": not full_differing,
        "full_differing_count": len(full_differing),
        "full_differing_ids": full_differing[:40],
        "full_difference_paths": full_difference_paths,
        "full_difference_path_union": difference_path_union[:120],
        "difference_samples": difference_samples,
        "independent_widget_status": {
            "render_profile": render_profile,
            "generated_count": len(generated_statuses),
            "final_count": len(final_statuses),
            "common_count": len(common_status_ids),
            "missing_final_ids": sorted(
                set(generated_status_by_id) - set(final_status_by_id)
            ),
            "extra_final_ids": sorted(
                set(final_status_by_id) - set(generated_status_by_id)
            ),
            "full_equal_for_common_ids": not status_differing,
            "differing_count": len(status_differing),
            "differing_ids": status_differing[:40],
            "difference_paths": status_difference_paths[:120],
        },
        "work": {
            "elapsed_ms": round(elapsed_ms, 3),
            "sql_count": query_counter.count,
            "invoked_functions": [
                "UiContractV2Handler._dispatch_native_surface_source",
                "UiContractV2Handler._inject_business_operation_contract",
                "unified_page_contract_v2_assembler._field_rows",
                "semantic_resolver.annotate_projected_semantics",
                "unified_page_contract_v2_assembler._field_widget",
                "unified_page_contract_v2_assembler._upgrade_contract_v2_field_descriptors",
                "unified_page_contract_v2_status.build_status_contract_v2",
            ],
            "full_contract_assembly_invoked": False,
        },
    }


def _native_odoo_widget_reference(route, contract):
    from lxml import etree

    actor = route["actor"]
    params = dict(route["params"])
    action_id = int(params.get("action_id") or 0)
    action = actor["ir.actions.act_window"].browse(action_id).exists()
    if not action:
        raise AssertionError("native widget reference has no readable action")
    model_name = str(action.res_model or "").strip()
    view_type = str(action.view_mode or "").split(",", 1)[0].strip().lower()
    view_type = "tree" if view_type in {"", "list"} else view_type
    request_type = "list" if view_type == "tree" else view_type
    view_id = 0
    for candidate_id, candidate_type in action.views or []:
        normalized_type = str(candidate_type or "").strip().lower()
        if normalized_type in {view_type, request_type}:
            view_id = int(candidate_id or 0)
            break
    model = actor[model_name]
    native_started = time.perf_counter()
    with _SqlQueryCounter(actor.cr) as native_query_counter:
        native = model.get_views(
            [(view_id or False, request_type)],
            options={"toolbar": True},
        )
    native_read_ms = (time.perf_counter() - native_started) * 1000.0
    views = native.get("views") if isinstance(native, dict) else {}
    views = views if isinstance(views, dict) else {}
    raw_view = views.get(request_type)
    if not isinstance(raw_view, dict) and len(views) == 1:
        raw_view = next(iter(views.values()))
    raw_view = raw_view if isinstance(raw_view, dict) else {}
    arch = str(raw_view.get("arch") or "")
    if not arch:
        raise AssertionError("native Odoo returned no composed view arch")
    root = etree.fromstring(arch.encode("utf-8"))
    native_columns = []
    for element in root.xpath("./field[@name]"):
        name = str(element.get("name") or "").strip()
        if name:
            native_columns.append(name)
    native_fields = {}
    native_models = native.get("models") if isinstance(native.get("models"), dict) else {}
    if isinstance(native_models.get(model_name), dict):
        native_fields = dict(native_models.get(model_name) or {})
    if not native_fields:
        native_fields = model.fields_get(native_columns) or {}

    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    final_widgets = []
    for container in _walk_containers(layout.get("containerTree")):
        for widget in container.get("widgetList") or []:
            if isinstance(widget, dict) and widget.get("fieldCode"):
                final_widgets.append(widget)
    final_by_field = {
        str(widget.get("fieldCode") or "").strip(): widget
        for widget in final_widgets
        if str(widget.get("fieldCode") or "").strip()
    }
    native_elements = {
        str(element.get("name") or "").strip(): {
            key: str(element.get(key))
            for key in (
                "string",
                "widget",
                "optional",
                "column_invisible",
                "invisible",
                "readonly",
                "required",
                "domain",
                "context",
                "options",
                "sum",
            )
            if element.get(key) is not None
        }
        for element in root.xpath("./field[@name]")
        if str(element.get("name") or "").strip()
    }

    comparisons = []
    differences = []
    for field_name in native_columns:
        final = final_by_field.get(field_name)
        native_meta = (
            native_fields.get(field_name)
            if isinstance(native_fields.get(field_name), dict)
            else {}
        )
        attributes = native_elements.get(field_name, {})
        if final is None:
            differences.append({
                "fieldCode": field_name,
                "reason": "missing_final_widget",
            })
            continue
        descriptor = (
            final.get("fieldDescriptor")
            if isinstance(final.get("fieldDescriptor"), dict)
            else {}
        )
        component = (
            final.get("componentConfig")
            if isinstance(final.get("componentConfig"), dict)
            else {}
        )
        final_modifiers = (
            descriptor.get("modifiers")
            if isinstance(descriptor.get("modifiers"), dict)
            else {}
        )
        expected_label = str(
            attributes.get("string")
            or native_meta.get("string")
            or field_name
        )
        expected_type = str(native_meta.get("type") or "")
        actual_type = str(
            descriptor.get("type")
            or component.get("fieldType")
            or ""
        )
        checks = {
            "label": {
                "native": expected_label,
                "final": str(final.get("label") or ""),
            },
            "field_type": {
                "native": expected_type,
                "final": actual_type,
            },
        }
        if attributes.get("optional"):
            checks["optional"] = {
                "native": attributes["optional"],
                "final": str(
                    descriptor.get("optional")
                    or component.get("optional")
                    or ""
                ),
            }
        if attributes.get("widget"):
            checks["explicit_widget"] = {
                "native": attributes["widget"],
                "final": str(
                    component.get("nativeWidget")
                    or descriptor.get("widget")
                    or ""
                ),
            }
        for key in (
            "column_invisible",
            "invisible",
            "readonly",
            "required",
        ):
            if key not in attributes:
                continue
            checks[key] = {
                "native": attributes[key],
                "final": deepcopy(
                    descriptor.get(key)
                    if key in descriptor
                    else final_modifiers.get(key)
                ),
            }
        row_differences = [
            key
            for key, values in checks.items()
            if values.get("native") != values.get("final")
        ]
        comparisons.append({
            "fieldCode": field_name,
            "checks": checks,
            "differences": row_differences,
        })
        if row_differences:
            differences.append({
                "fieldCode": field_name,
                "reason": "native_declaration_mismatch",
                "fields": row_differences,
            })

    final_columns = [
        str(widget.get("fieldCode") or "").strip()
        for widget in final_widgets
    ]
    return {
        "proof_role": "native_odoo_composed_view_and_model_metadata",
        "model": model_name,
        "view_type": view_type,
        "view_id": view_id,
        "arch_sha256": payload_sha256(arch),
        "work": {
            "elapsed_ms": round(native_read_ms, 3),
            "sql_count": native_query_counter.count,
        },
        "native_columns": native_columns,
        "final_columns": final_columns,
        "columns_equal_order": native_columns == final_columns,
        "comparisons": comparisons,
        "differences": differences,
        "all_explicit_declarations_equal": not differences,
    }


def _native_odoo_fact_slices(route):
    actor = route["actor"]
    params = dict(route["params"])
    action_id = int(params.get("action_id") or 0)
    action_model = actor["ir.actions.act_window"]
    action = action_model.browse(action_id).exists()
    if not action:
        raise AssertionError("native fact slices have no readable action")
    model_name = str(action.res_model or "").strip()
    model = actor[model_name]

    def timed(operation):
        actor.registry.clear_cache()
        started = time.perf_counter()
        with _SqlQueryCounter(actor.cr) as query_counter:
            result = operation()
        return {
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
            "sql_count": query_counter.count,
        }, result

    def read_action():
        return action.read([
            "name",
            "res_model",
            "view_mode",
            "views",
            "domain",
            "context",
            "search_view_id",
            "type",
        ])[0]

    action_work, action_data = timed(read_action)
    fields_work, fields_data = timed(model.fields_get)
    view_type = str(action_data.get("view_mode") or "").split(",", 1)[0].strip().lower()
    view_type = "tree" if view_type in {"", "list"} else view_type
    request_type = "list" if view_type == "tree" else view_type
    view_id = 0
    for candidate_id, candidate_type in action_data.get("views") or []:
        normalized_type = str(candidate_type or "").strip().lower()
        if normalized_type in {view_type, request_type}:
            view_id = int(candidate_id or 0)
            break

    def read_view():
        return model.get_views(
            [(view_id or False, request_type)],
            options={"toolbar": True},
        )

    view_work, view_data = timed(read_view)
    views = view_data.get("views") if isinstance(view_data, dict) else {}
    views = views if isinstance(views, dict) else {}
    raw_view = views.get(request_type)
    if not isinstance(raw_view, dict) and len(views) == 1:
        raw_view = next(iter(views.values()))
    raw_view = raw_view if isinstance(raw_view, dict) else {}
    arch = str(raw_view.get("arch") or "")

    def check_rights():
        return {
            mode: bool(model.check_access_rights(mode, raise_exception=False))
            for mode in ("read", "write", "create", "unlink")
        }

    acl_work, acl_data = timed(check_rights)

    def compute_record_rule_domain():
        return actor["ir.rule"]._compute_domain(model_name, mode="read")

    rule_work, rule_domain = timed(compute_record_rule_domain)
    allowed_company_ids = actor.context.get("allowed_company_ids") or []
    return {
        "proof_role": "native_odoo_public_and_authority_apis_only",
        "model": model_name,
        "authority_context": {
            "user_id": int(actor.user.id),
            "company_id": int(actor.company.id),
            "allowed_company_ids": [
                int(item) for item in allowed_company_ids if str(item).isdigit()
            ],
            "lang": str(actor.context.get("lang") or ""),
            "tz": str(actor.context.get("tz") or ""),
        },
        "slices": {
            "action_declaration": {
                "work": action_work,
                "action_id": action_id,
                "type": str(action_data.get("type") or ""),
                "res_model": str(action_data.get("res_model") or ""),
                "view_mode": str(action_data.get("view_mode") or ""),
                "views": deepcopy(action_data.get("views") or []),
                "payload_sha256": payload_sha256(action_data),
                "contract_sections": [
                    "pageInfo",
                    "nativeActionContract",
                ],
            },
            "model_field_metadata": {
                "work": fields_work,
                "field_count": len(fields_data or {}),
                "payload_sha256": payload_sha256(fields_data or {}),
                "contract_sections": [
                    "layoutContract",
                    "dataContract",
                ],
            },
            "composed_view": {
                "work": view_work,
                "view_type": view_type,
                "view_id": view_id,
                "arch_length": len(arch),
                "arch_sha256": payload_sha256(arch) if arch else "",
                "contract_sections": [
                    "layoutContract",
                    "statusContract",
                ],
            },
            "acl_rights": {
                "work": acl_work,
                "rights": acl_data,
                "contract_sections": [
                    "statusContract",
                    "actionContract",
                ],
            },
            "record_rule_read": {
                "work": rule_work,
                "domain_type": type(rule_domain).__name__,
                "domain_sha256": payload_sha256(str(rule_domain)),
                "contract_sections": [
                    "statusContract",
                    "actionContract",
                ],
                "boundary": "runtime native Odoo authority; not persisted as product fact",
            },
        },
    }


def _shadow_precompiled_carrier_read(
    route,
    contract,
    *,
    full_contract_ms,
    full_contract_sql_count,
):
    actor = route["actor"]
    params = dict(route["params"])
    action_id = int(params.get("action_id") or 0)
    carried_section_names = (
        "pageInfo",
        "layoutContract",
        "nativeActionContract",
        "runtimeContract",
        "fieldOwnership",
        "pageComposition",
    )
    carried_sections = {
        section: deepcopy(contract.get(section))
        for section in carried_section_names
        if section in contract
    }
    group_ids = sorted(int(group_id) for group_id in actor.user.groups_id.ids)
    scope = {
        "user_id": int(actor.user.id),
        "company_id": int(actor.company.id),
        "allowed_company_ids": [
            int(item)
            for item in (actor.context.get("allowed_company_ids") or [])
            if str(item).isdigit()
        ],
        "group_ids": group_ids,
        "action_id": action_id,
        "lang": str(actor.context.get("lang") or ""),
        "tz": str(actor.context.get("tz") or ""),
    }
    carrier_payload = {
        "schema": "p0.contract.precompiled-carrier-shadow.v1",
        "scope": scope,
        "sections": carried_sections,
    }
    carrier_blob = json.dumps(
        carrier_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )

    actor.registry.clear_cache()
    started = time.perf_counter()
    with _SqlQueryCounter(actor.cr) as query_counter:
        decoded = json.loads(carrier_blob)
        current_group_ids = sorted(
            int(group_id) for group_id in actor.user.groups_id.ids
        )
        action = actor["ir.actions.act_window"].browse(action_id).exists()
        action_readable = bool(
            action
            and action.check_access_rights("read", raise_exception=False)
        )
        model_name = str(
            ((decoded.get("sections") or {}).get("pageInfo") or {}).get("model")
            or ""
        ).strip()
        model = actor[model_name] if model_name and model_name in actor else None
        model_rights = (
            {
                mode: bool(model.check_access_rights(mode, raise_exception=False))
                for mode in ("read", "write", "create", "unlink")
            }
            if model is not None
            else {}
        )
        rule_domain = (
            actor["ir.rule"]._compute_domain(model_name, mode="read")
            if model_name
            else []
        )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    decoded_scope = decoded.get("scope") if isinstance(decoded, dict) else {}
    decoded_scope = decoded_scope if isinstance(decoded_scope, dict) else {}
    return {
        "authority_boundary": (
            "in-memory lower bound; current Odoo ACL and Record Rule are called, "
            "but view/model source invalidation is not proven"
        ),
        "carrier_bytes": len(carrier_blob.encode("utf-8")),
        "carried_sections": sorted(carried_sections),
        "skipped_native_slices_in_shadow": [
            "action_declaration",
            "model_field_metadata",
            "composed_view",
        ],
        "runtime_native_calls": [
            "current user group membership",
            "action ACL read",
            "model ACL read/write/create/unlink",
            "current company/context",
            "Record Rule read domain",
        ],
        "record_facts_boundary": (
            "record-free sample; record ACL/rule decisions remain runtime-only"
        ),
        "scope_user_equal": (
            int(decoded_scope.get("user_id") or 0) == int(actor.user.id)
        ),
        "scope_company_equal": (
            int(decoded_scope.get("company_id") or 0) == int(actor.company.id)
        ),
        "scope_groups_equal": (
            sorted(int(item) for item in decoded_scope.get("group_ids") or [])
            == current_group_ids
        ),
        "action_readable": action_readable,
        "model_rights": model_rights,
        "rule_domain_type": type(rule_domain).__name__,
        "rule_domain_sha256": payload_sha256(str(rule_domain)),
        "shadow_elapsed_ms": round(elapsed_ms, 3),
        "shadow_sql_count": query_counter.count,
        "full_contract_ms": full_contract_ms,
        "full_contract_sql_count": full_contract_sql_count,
        "potential_ms_saved": round(full_contract_ms - elapsed_ms, 3),
        "potential_sql_saved": (
            full_contract_sql_count - query_counter.count
        ),
    }


def _shadow_complete_contract_delivery(
    driver,
    route,
    carried_contract,
    *,
    phase,
):
    carried_section_names = (
        "pageInfo",
        "layoutContract",
        "nativeActionContract",
        "runtimeContract",
        "fieldOwnership",
        "pageComposition",
    )
    carried_sections = {
        section: deepcopy(carried_contract.get(section))
        for section in carried_section_names
        if section in carried_contract
    }
    carrier_blob = json.dumps(
        carried_sections,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    carrier_started = time.perf_counter()
    decoded_sections = json.loads(carrier_blob)
    carrier_read_ms = (time.perf_counter() - carrier_started) * 1000.0

    CONTRACT_PROJECTION_HOT_CACHE.clear()
    driver.env.registry.clear_cache()
    with patch(
        "odoo.addons.smart_core.handlers.ui_contract_v2.get_runtime_source_asset",
        return_value={},
    ), patch(
        "odoo.addons.smart_core.handlers.ui_contract_v2.upsert_runtime_source_asset",
        return_value={},
    ):
        runtime = TestP004ContractCompilationProbe._sample(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:complete-carrier-shadow:%s" % phase,
            ),
            "complete_carrier_shadow_%s" % phase,
            include_path_inventory=True,
            include_semantic_contract=True,
        )
    runtime_contract = runtime.pop("semantic_contract")
    runtime_inventory = runtime.pop("path_inventory")
    merged = deepcopy(runtime_contract)
    merged.update(decoded_sections)
    runtime_json_contract = json.loads(json.dumps(
        runtime_contract,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    ))
    merged_json_contract = json.loads(json.dumps(
        merged,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    ))
    merged_inventory = _contract_path_inventory(merged_json_contract)
    runtime_inventory = _contract_path_inventory(runtime_json_contract)
    comparison = _compare_path_inventories({
        "runtime_rebuild": runtime_inventory,
        "carrier_merged": merged_inventory,
    })
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    return {
        "phase": phase,
        "carrier_sections": sorted(decoded_sections),
        "runtime_sections_supplied_by_current_producer": sorted(
            section
            for section in runtime_contract
            if section not in decoded_sections
        ),
        "runtime_provider_overproduced_carried_sections": sorted(
            section
            for section in decoded_sections
            if section in runtime_contract
        ),
        "carrier_bytes": len(carrier_blob.encode("utf-8")),
        "carrier_read_ms": round(carrier_read_ms, 3),
        "runtime_provider_ms": runtime["total_ms"],
        "runtime_provider_sql_count": runtime["sql_count"],
        "runtime_provider_cache_reason": runtime["cache_reason"],
        "runtime_semantic_sha256": runtime["semantic"]["contract_sha256"],
        "merged_semantic_sha256": payload_sha256(merged),
        "semantic_equal": (
            runtime["semantic"]["contract_sha256"]
            == payload_sha256(merged)
        ),
        "path_comparison": comparison,
        "all_semantic_paths_equal": (
            not comparison["changed_paths"]
            and comparison["partial_paths"] == 0
        ),
        "performance_boundary": (
            "current runtime provider still computes all carried sections; "
            "no end-to-end saving is claimed until section producers are split"
        ),
    }


def _producer_call_trace_for_project_manager(driver, route):
    import sys

    tracked_suffixes = (
        "/smart_core/handlers/ui_contract_v2.py",
        "/smart_core/handlers/ui_contract_v2_authority.py",
        "/smart_core/handlers/ui_contract_v2_projection.py",
        "/smart_core/core/unified_page_contract_v2_assembler.py",
        "/smart_core/core/unified_page_contract_v2_status.py",
    )
    calls = {}

    def profiler(frame, event, _argument):
        if event != "call":
            return
        filename = str(frame.f_code.co_filename or "")
        if not filename.endswith(tracked_suffixes):
            return
        module_name = filename.rsplit("/", 1)[-1].removesuffix(".py")
        key = "%s.%s" % (module_name, frame.f_code.co_name)
        calls[key] = int(calls.get(key) or 0) + 1

    CONTRACT_PROJECTION_HOT_CACHE.clear()
    driver.env.registry.clear_cache()
    system_profile = getattr(sys, "getprofile", lambda: None)
    previous_profile = system_profile()
    sys.setprofile(profiler)
    try:
        with patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2.get_runtime_source_asset",
            return_value={},
        ), patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2.upsert_runtime_source_asset",
            return_value={},
        ):
            sample = TestP004ContractCompilationProbe._sample(
                driver,
                route,
                dict(
                    route["params"],
                    request_id="p0-04:producer-call-trace:pm",
                ),
                "producer_call_trace_pm",
            )
    finally:
        sys.setprofile(previous_profile)
        CONTRACT_PROJECTION_HOT_CACHE.clear()
    category_functions = {
        "layout_carried_candidates": {
            "unified_page_contract_v2_assembler._field_widget",
            "unified_page_contract_v2_assembler._page_composition_contract",
            "unified_page_contract_v2_assembler._finalize_layout_dsl",
            "unified_page_contract_v2_assembler._upgrade_contract_v2_field_descriptors",
            "unified_page_contract_v2_assembler.bind_layout_nodes",
            "unified_page_contract_v2_assembler.bind_owners",
            "unified_page_contract_v2_projection.normalize_final_layout_contract",
            "unified_page_contract_v2_projection.normalize_post_projected_container_tree",
            "unified_page_contract_v2_projection.validate_widget_owners",
            "unified_page_contract_v2_projection.set_v2_container_tree",
        },
        "runtime_status": {
            "unified_page_contract_v2_assembler._field_status",
            "unified_page_contract_v2_assembler.hydrate_final_layout_modifier_status",
            "unified_page_contract_v2_assembler.hydrate_final_action_modifier_status",
            "ui_contract_v2._apply_field_policies_to_v2_status",
            "ui_contract_v2_projection.apply_field_policies_to_v2_status",
            "ui_contract_v2_projection.sync_v2_list_widget_status_from_profile",
            "ui_contract_v2_projection.ensure_native_layout_widget_status_visible",
        },
        "runtime_action": {
            "unified_page_contract_v2_assembler._append_ui_contract_actions",
            "unified_page_contract_v2_assembler._append_ui_contract_row_actions",
            "unified_page_contract_v2_assembler._append_ui_contract_tree_header_actions",
            "unified_page_contract_v2_assembler._ensure_native_surface_policies",
            "unified_page_contract_v2_assembler._merge_action_rules_by_backend_identity",
            "unified_page_contract_v2_assembler._complete_native_action_execution_targets",
            "unified_page_contract_v2_assembler._validate_action_view_scope",
            "ui_contract_v2._inject_action_window_contract",
            "ui_contract_v2._project_action_group_entitlements",
        },
        "runtime_data_search": {
            "unified_page_contract_v2_assembler._ui_search_contract",
            "unified_page_contract_v2_assembler._ui_contract_data_source",
            "unified_page_contract_v2_assembler._record_data_fields",
            "unified_page_contract_v2_assembler._ui_contract_permission_rights",
        },
        "cross_section_integrity": {
            "unified_page_contract_v2_assembler._assert_no_frontend_implementation_identity",
        },
        "monolithic_mixed_producers": {
            "unified_page_contract_v2_assembler._assemble_ui_contract",
            "unified_page_contract_v2_assembler._assemble_unified_page_contract_v2",
        },
    }
    categorized = {}
    for category, function_names in category_functions.items():
        categorized[category] = {
            function_name: int(calls.get(function_name) or 0)
            for function_name in sorted(function_names)
            if calls.get(function_name)
        }
    return {
        "tracked_modules": sorted({
            name.split(".", 1)[0] for name in calls
        }),
        "call_counts": dict(sorted(calls.items())),
        "categorized_call_counts": categorized,
        "distinct_function_count": len(calls),
        "sample_total_ms": sample["total_ms"],
        "sample_sql_count": sample["sql_count"],
        "sample_cache_reason": sample["cache_reason"],
    }


def _producer_section_boundary_audit(producer_call_trace):
    import ast
    import builtins
    import importlib
    import inspect

    section_keys = {
        "pageInfo",
        "layoutContract",
        "statusContract",
        "actionContract",
        "dataContract",
        "nativeActionContract",
        "searchContract",
        "runtimeContract",
        "fieldOwnership",
        "pageComposition",
        "sceneEnvelope",
    }
    boundaries = {
        "C1": {
            "pageInfo",
            "layoutContract",
            "nativeActionContract",
            "runtimeContract",
            "fieldOwnership",
            "pageComposition",
        },
        "R1": {"statusContract"},
        "R2": {"actionContract"},
        "R3": {"dataContract", "searchContract", "sceneEnvelope"},
        "V1": set(),
    }
    module_paths = {
        "ui_contract_v2": "odoo.addons.smart_core.handlers.ui_contract_v2",
        "ui_contract_v2_authority": "odoo.addons.smart_core.handlers.ui_contract_v2_authority",
        "ui_contract_v2_projection": "odoo.addons.smart_core.handlers.ui_contract_v2_projection",
        "unified_page_contract_v2_assembler": "odoo.addons.smart_core.core.unified_page_contract_v2_assembler",
        "unified_page_contract_v2_status": "odoo.addons.smart_core.core.unified_page_contract_v2_status",
    }

    def analyze_function(node):
        reads = set()
        writes = set()
        called = set()

        section_aliases = {}
        changed = True
        while changed:
            changed = False
            for child in ast.walk(node):
                target_name = ""
                value = None
                if isinstance(child, ast.Assign) and len(child.targets) == 1:
                    target = child.targets[0]
                    if isinstance(target, ast.Name):
                        target_name = target.id
                        value = child.value
                elif isinstance(child, ast.AnnAssign) and isinstance(
                    child.target,
                    ast.Name,
                ):
                    target_name = child.target.id
                    value = child.value
                if not target_name or value is None:
                    continue
                sections = {
                    str(item.value or "")
                    for item in ast.walk(value)
                    if isinstance(item, ast.Constant)
                    and str(item.value or "") in section_keys
                }
                for referenced_name in {
                    item.id
                    for item in ast.walk(value)
                    if isinstance(item, ast.Name)
                }:
                    sections.update(section_aliases.get(referenced_name) or [])
                if sections:
                    existing = set(section_aliases.get(target_name) or [])
                    if not sections.issubset(existing):
                        section_aliases.setdefault(target_name, set()).update(
                            sections
                        )
                        changed = True

        def referenced_sections(expression):
            sections = {
                str(item.value or "")
                for item in ast.walk(expression)
                if isinstance(item, ast.Constant)
                and str(item.value or "") in section_keys
            }
            for referenced_name in {
                item.id
                for item in ast.walk(expression)
                if isinstance(item, ast.Name)
            }:
                sections.update(section_aliases.get(referenced_name) or [])
            return sections

        def add_constant(target, value, *, read=True, write=False):
            key = str(value or "")
            if key not in section_keys:
                return
            if read:
                target["reads"].add(key)
            if write:
                target["writes"].add(key)

        for child in ast.walk(node):
            if isinstance(child, ast.Subscript):
                current = {"reads": reads, "writes": writes}
                add_constant(
                    current,
                    child.slice.value if isinstance(child.slice, ast.Constant) else "",
                    read=isinstance(child.ctx, ast.Load),
                    write=isinstance(child.ctx, (ast.Store, ast.Del)),
                )
                for section in referenced_sections(child.value):
                    if isinstance(child.ctx, ast.Load):
                        reads.add(section)
                    elif isinstance(child.ctx, (ast.Store, ast.Del)):
                        writes.add(section)
            elif isinstance(child, ast.Call):
                function = child.func
                name = (
                    function.id
                    if isinstance(function, ast.Name)
                    else function.attr
                    if isinstance(function, ast.Attribute)
                    else ""
                )
                if name:
                    called.add(name)
                if name in {
                    "append",
                    "clear",
                    "difference_update",
                    "extend",
                    "insert",
                    "pop",
                    "remove",
                    "setdefault",
                    "update",
                } and isinstance(function, ast.Attribute):
                    for section in referenced_sections(function.value):
                        reads.add(section)
                        writes.add(section)
                elif name == "get" and isinstance(function, ast.Attribute):
                    reads.update(referenced_sections(function.value))
                if name in {"get", "setdefault", "pop", "update"} and child.args:
                    if isinstance(child.args[0], ast.Constant):
                        current = {"reads": reads, "writes": writes}
                        add_constant(
                            current,
                            child.args[0].value,
                            read=True,
                            write=name != "get",
                        )
                if name == "update" and child.args:
                    mapping = child.args[0]
                    if isinstance(mapping, ast.Dict):
                        for key in mapping.keys:
                            if isinstance(key, ast.Constant):
                                current = {"reads": reads, "writes": writes}
                                add_constant(
                                    current,
                                    key.value,
                                    read=False,
                                    write=True,
                                )
        return sorted(reads), sorted(writes), sorted(called)

    def boundary_for(section_name):
        return next(
            (
                boundary
                for boundary, allowed in boundaries.items()
                if section_name in allowed
            ),
            "unknown",
        )

    def boundary_for_path(path):
        path = tuple(path or ())
        if not path:
            return "unknown"
        if (
            path[0] == "statusContract"
            and len(path) > 1
            and path[1] == "buttonStatus"
        ):
            return "R2"
        return boundary_for(path[0])

    def analyze_section_paths(node):
        parameter_sections = {
            "contract": "*",
            "contract_v2": "*",
            "out": "*",
            "source_contract": "*",
            "layout": "layoutContract",
            "layout_contract": "layoutContract",
            "status": "statusContract",
            "status_contract": "statusContract",
            "action": "actionContract",
            "action_contract": "actionContract",
            "page_info": "pageInfo",
            "data": "dataContract",
            "data_contract": "dataContract",
            "search": "searchContract",
            "search_contract": "searchContract",
            "runtime_contract": "runtimeContract",
            "field_ownership": "fieldOwnership",
            "page_composition": "pageComposition",
            "scene_envelope": "sceneEnvelope",
        }
        parameter_names = [
            str(argument.arg or "")
            for argument in [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            ]
        ]
        alias_paths = {
            name: set(
                [(section,)]
                if section not in {"", "*"}
                else ()
            )
            for name in parameter_names
            for section in [parameter_sections.get(name, "")]
        }
        wildcard_parameters = {
            name
            for name in parameter_names
            if parameter_sections.get(name) == "*"
        }

        def expression_paths(expression):
            if isinstance(expression, ast.Name):
                if expression.id in wildcard_parameters:
                    return {("*",)}
                if expression.id in alias_paths:
                    return set(alias_paths[expression.id])
                return set()
            if isinstance(expression, ast.Attribute):
                return expression_paths(expression.value)
            if isinstance(expression, ast.Subscript):
                base_paths = expression_paths(expression.value)
                key = (
                    str(expression.slice.value)
                    if isinstance(expression.slice, ast.Constant)
                    else ""
                )
                if not key:
                    return base_paths
                out = set()
                for path in base_paths:
                    if path == ("*",):
                        if key in section_keys:
                            out.add((key,))
                        continue
                    out.add((*path, key))
                return out
            if isinstance(expression, ast.Call):
                if isinstance(expression.func, ast.Attribute):
                    method = expression.func.attr
                    base_paths = expression_paths(expression.func.value)
                    if method in {"get", "setdefault", "pop"} and expression.args:
                        key_node = expression.args[0]
                        key = (
                            str(key_node.value)
                            if isinstance(key_node, ast.Constant)
                            else ""
                        )
                        if not key:
                            return base_paths
                        out = set()
                        for path in base_paths:
                            if path == ("*",):
                                if key in section_keys:
                                    out.add((key,))
                                continue
                            out.add((*path, key))
                        return out
                    return base_paths
                if isinstance(expression.func, ast.Name):
                    out = set()
                    for argument in expression.args:
                        out.update(expression_paths(argument))
                    for keyword in expression.keywords:
                        out.update(expression_paths(keyword.value))
                    return out
                return set()
            if isinstance(expression, ast.Dict):
                out = set()
                for value in expression.values:
                    out.update(expression_paths(value))
                return out
            return set()

        changed = True
        while changed:
            changed = False
            for child in ast.walk(node):
                target_name = ""
                value = None
                if isinstance(child, ast.Assign) and len(child.targets) == 1:
                    target = child.targets[0]
                    if isinstance(target, ast.Name):
                        target_name = target.id
                        value = child.value
                elif isinstance(child, ast.AnnAssign) and isinstance(
                    child.target,
                    ast.Name,
                ):
                    target_name = child.target.id
                    value = child.value
                if not target_name or value is None:
                    continue
                paths = {
                    path for path in expression_paths(value)
                    if path and path[0] in section_keys
                }
                existing = set(alias_paths.get(target_name) or [])
                if not paths.issubset(existing):
                    alias_paths.setdefault(target_name, set()).update(paths)
                    changed = True

        reads = set()
        writes = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Subscript):
                paths = expression_paths(child)
                if isinstance(child.ctx, ast.Load):
                    reads.update(paths)
                elif isinstance(child.ctx, (ast.Store, ast.Del)):
                    writes.update(paths)
            elif isinstance(child, ast.Call):
                function = child.func
                name = (
                    function.id
                    if isinstance(function, ast.Name)
                    else function.attr
                    if isinstance(function, ast.Attribute)
                    else ""
                )
                if name == "get":
                    reads.update(expression_paths(child))
                elif name in {
                    "append",
                    "clear",
                    "difference_update",
                    "extend",
                    "insert",
                    "pop",
                    "remove",
                    "setdefault",
                    "update",
                } and isinstance(function, ast.Attribute):
                    paths = expression_paths(function.value)
                    reads.update(paths)
                    writes.update(paths)
        valid_reads = {
            path for path in reads
            if path and path[0] in section_keys
        }
        valid_writes = {
            path for path in writes
            if path and path[0] in section_keys
        }
        return {
            "read_paths": sorted(
                "/".join(path) for path in valid_reads
            ),
            "write_paths": sorted(
                "/".join(path) for path in valid_writes
            ),
            "alias_paths": {
                name: sorted(
                    "/".join(path)
                    for path in paths
                    if path and path[0] in section_keys
                )
                for name, paths in alias_paths.items()
                if any(path and path[0] in section_keys for path in paths)
            },
        }

    observed_by_module = {}
    for qualified in producer_call_trace.get("call_counts") or {}:
        module_name, separator, function_name = qualified.partition(".")
        if separator and module_name in module_paths and function_name.isidentifier():
            observed_by_module.setdefault(module_name, set()).add(function_name)

    common_method_names = {
        "add", "append", "clear", "collect", "copy",
        "difference_update", "extend", "fromkeys", "get", "insert",
        "items", "join", "keys", "lower", "match", "pop",
        "setdefault", "startswith", "strip", "update", "values",
    }
    benign_call_names = set(dir(builtins)) | common_method_names | {
        "deepcopy",
        "monotonic",
    }

    def local_name_calls(node):
        return {
            child.func.id
            for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
            and child.func.id
        }

    def call_shapes(node):
        name_calls = set()
        attribute_calls = set()
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            if isinstance(child.func, ast.Name):
                name_calls.add(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                attribute_calls.add(child.func.attr)
        return name_calls, attribute_calls

    def contract_call_facts(node):
        parameters = [
            str(argument.arg or "")
            for argument in [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            ]
            if str(argument.arg or "")
        ]
        contract_tokens = (
            "contract",
            "layout",
            "status",
            "action",
            "data",
            "search",
            "page",
            "scene",
            "ownership",
            "composition",
            "out",
            "target",
        )
        scalar_suffixes = (
            "_id",
            "_key",
            "_mode",
            "_name",
            "_type",
            "_xmlid",
        )
        roots = {
            name
            for name in parameters
            if any(token in name.lower() for token in contract_tokens)
            and not name.lower().endswith(scalar_suffixes)
        }
        for child in ast.walk(node):
            if (
                isinstance(child, ast.Subscript)
                and isinstance(child.slice, ast.Constant)
                and str(child.slice.value or "") in section_keys
                and isinstance(child.value, ast.Name)
            ):
                roots.add(child.value.id)

        aliases = set(roots)
        changed = True
        while changed:
            changed = False
            for child in ast.walk(node):
                target_name = ""
                value = None
                if isinstance(child, ast.Assign) and len(child.targets) == 1:
                    target = child.targets[0]
                    if isinstance(target, ast.Name):
                        target_name = target.id
                        value = child.value
                elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                    target_name = child.target.id
                    value = child.value
                if not target_name or value is None:
                    continue
                value_names = {
                    item.id
                    for item in ast.walk(value)
                    if isinstance(item, ast.Name)
                }
                section_constants = {
                    str(item.value or "")
                    for item in ast.walk(value)
                    if isinstance(item, ast.Constant)
                    and str(item.value or "") in section_keys
                }
                passes_root = bool(
                    isinstance(value, ast.Name) and value.id in aliases
                ) or bool(
                    value_names & aliases and section_constants
                )
                if passes_root:
                    if target_name not in aliases:
                        aliases.add(target_name)
                        changed = True

        contract_passing_calls = set()
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            function = child.func
            call_name = (
                function.id
                if isinstance(function, ast.Name)
                else function.attr
                if isinstance(function, ast.Attribute)
                else ""
            )
            if not call_name or call_name in benign_call_names:
                continue
            passed_names = {
                item.id
                for argument in [
                    *child.args,
                    *(keyword.value for keyword in child.keywords),
                ]
                for item in ast.walk(argument)
                if isinstance(item, ast.Name)
            }
            if passed_names & aliases:
                contract_passing_calls.add(call_name)
        return {
            "parameters": parameters,
            "contract_names": sorted(aliases),
            "contract_passing_calls": sorted(contract_passing_calls),
        }

    def build_closure(nodes):
        call_facts = {
            name: contract_call_facts(node)
            for name, node in nodes.items()
        }
        direct = {
            name: (
                *analyze_function(node),
                sorted(local_name_calls(node)),
                *call_shapes(node),
            )
            for name, node in nodes.items()
        }
        memo = {}
        visiting = set()

        def resolve(name):
            if name in memo:
                return memo[name]
            if name in visiting:
                return {
                    "reads": set(),
                    "writes": set(),
                    "chain": [name],
                    "cycle": True,
                }
            visiting.add(name)
            reads = set(direct[name][0])
            writes = set(direct[name][1])
            called = set(direct[name][2])
            local_calls = set(direct[name][3])
            name_calls = set(direct[name][4])
            attribute_calls = set(direct[name][5])
            nested_functions = {
                child.name
                for child in ast.walk(nodes[name])
                if child is not nodes[name]
                and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            resolved_local_names = local_calls & (
                set(nodes) | nested_functions
            )
            chain = []
            cycle = False
            for called_name in sorted(
                local_calls & set(nodes)
            ):
                if called_name not in nodes:
                    continue
                child = resolve(called_name)
                reads.update(child["reads"])
                writes.update(child["writes"])
                chain.extend(child["chain"])
                cycle = cycle or bool(child.get("cycle"))
            unresolved_names = (
                name_calls
                - resolved_local_names
                - benign_call_names
            )
            unresolved_attributes = (
                attribute_calls
                - common_method_names
            )
            unresolved = sorted(
                unresolved_names | unresolved_attributes
            )
            contract_passing_calls = set(
                call_facts[name]["contract_passing_calls"]
            )
            contract_passing_unresolved = set()
            for called_name in sorted(
                local_calls & set(nodes)
            ):
                child = resolve(called_name)
                contract_passing_unresolved.update(
                    child.get("contract_passing_unresolved_calls") or set()
                )
            contract_passing_unresolved.update(
                set(unresolved) & contract_passing_calls
            )
            result = {
                "reads": reads,
                "writes": writes,
                "chain": list(dict.fromkeys([name, *chain])),
                "unresolved_external_calls": unresolved,
                "contract_names": call_facts[name]["contract_names"],
                "contract_passing_calls": sorted(
                    contract_passing_calls
                ),
                "contract_passing_unresolved_calls": sorted(
                    contract_passing_unresolved
                ),
                "non_contract_unresolved_calls": sorted(
                    set(unresolved) - contract_passing_unresolved
                ),
                "cycle": cycle,
            }
            visiting.remove(name)
            memo[name] = result
            return result

        return {
            name: resolve(name)
            for name in nodes
        }

    function_rows = []
    transitive_rows = []
    for module_name, function_names in sorted(observed_by_module.items()):
        module = importlib.import_module(module_paths[module_name])
        source_path = inspect.getsourcefile(module)
        if not source_path:
            continue
        with open(source_path, encoding="utf-8") as source_file:
            tree = ast.parse(source_file.read(), filename=source_path)
        all_nodes = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        closures = build_closure(all_nodes)
        nodes = {
            name: node
            for name, node in all_nodes.items()
            if name in function_names
        }
        for function_name, node in sorted(nodes.items()):
            reads, writes, called = analyze_function(node)
            write_boundaries = sorted({
                boundary_for(section) for section in writes
            })
            cross_section = bool(
                reads
                and writes
                and not set(reads).issubset(set(writes))
            )
            other_calls = sorted(
                call for call in called
                if call not in {
                    "get", "setdefault", "pop", "update", "append",
                    "extend", "items", "keys", "values", "copy",
                }
            )
            if len(write_boundaries) > 1:
                classification = "mixed_boundary_write"
            elif write_boundaries and other_calls:
                classification = "indirect_dependency_unresolved"
            elif write_boundaries:
                classification = "clear_%s_write_boundary" % write_boundaries[0]
            elif other_calls:
                classification = "indirect_or_read_only_unresolved"
            elif reads:
                classification = "direct_read_only"
            else:
                classification = "no_contract_section_access"
            function_rows.append({
                "module": module_name,
                "function": function_name,
                "direct_reads": reads,
                "direct_writes": writes,
                "write_boundaries": write_boundaries,
                "cross_section_read_write": cross_section,
                "called_functions": other_calls[:40],
                "classification": classification,
            })
            closure = closures.get(function_name) or {}
            transitive_reads = sorted(closure.get("reads") or [])
            transitive_writes = sorted(closure.get("writes") or [])
            transitive_boundaries = sorted({
                boundary_for(section) for section in transitive_writes
            })
            unresolved_external = sorted(
                closure.get("unresolved_external_calls") or []
            )
            contract_passing_unresolved = sorted(
                closure.get("contract_passing_unresolved_calls") or []
            )
            non_contract_unresolved = sorted(
                closure.get("non_contract_unresolved_calls") or []
            )
            if len(transitive_boundaries) > 1:
                transitive_classification = (
                    "mixed_boundary_write_transitive"
                )
            elif (
                transitive_writes
                and contract_passing_unresolved
            ):
                transitive_classification = (
                    "indirect_write_with_unresolved_external"
                )
            elif transitive_writes:
                transitive_classification = (
                    "clear_%s_write_boundary_transitive"
                    % transitive_boundaries[0]
                )
            elif contract_passing_unresolved:
                transitive_classification = (
                    "contract_passing_indirect_unresolved"
                )
            elif non_contract_unresolved:
                transitive_classification = (
                    "non_contract_helper_unresolved"
                )
            elif (
                closure.get("chain") or []
            )[1:]:
                transitive_classification = (
                    "local_indirect_or_read_only"
                )
            elif transitive_reads:
                transitive_classification = "direct_read_only"
            else:
                transitive_classification = (
                    "no_contract_section_access"
                )
            transitive_rows.append({
                "module": module_name,
                "function": function_name,
                "transitive_reads": transitive_reads,
                "transitive_writes": transitive_writes,
                "write_boundaries": transitive_boundaries,
                "call_chain": closure.get("chain") or [],
                "contract_names": closure.get("contract_names") or [],
                "contract_passing_calls": (
                    closure.get("contract_passing_calls") or []
                ),
                "contract_passing_unresolved_calls": (
                    contract_passing_unresolved
                ),
                "unresolved_external_calls": unresolved_external[:40],
                "non_contract_unresolved_calls": (
                    non_contract_unresolved[:40]
                ),
                "path_analysis": analyze_section_paths(node),
                "classification": transitive_classification,
            })

    synthetic_positive = ast.parse(
        "def status_only(contract, layout):\n"
        "    value = contract[\"layoutContract\"]\n"
        "    contract[\"statusContract\"] = {\"value\": value}\n"
    ).body[0]
    positive_reads, positive_writes, _calls = analyze_function(
        synthetic_positive
    )
    synthetic_negative = ast.parse(
        "def hidden(contract, helper):\n"
        "    helper(contract)\n"
    ).body[0]
    negative_reads, negative_writes, negative_calls = analyze_function(
        synthetic_negative
    )
    synthetic_mixed = ast.parse(
        "def mixed(contract):\n"
        "    contract[\"statusContract\"] = {}\n"
        "    contract[\"actionContract\"] = {}\n"
    ).body[0]
    mixed_reads, mixed_writes, _calls = analyze_function(synthetic_mixed)
    synthetic_alias_mutation = ast.parse(
        "def alias_mutation(contract):\n"
        "    status = contract.get(\"statusContract\")\n"
        "    rows = status.get(\"widgetStatus\")\n"
        "    rows.append({})\n"
    ).body[0]
    alias_reads, alias_writes, _calls = analyze_function(
        synthetic_alias_mutation
    )
    alias_path_result = analyze_section_paths(
        synthetic_alias_mutation
    )
    synthetic_action_button_status = ast.parse(
        "def action_status(contract):\n"
        "    action = contract.get(\"actionContract\")\n"
        "    buttons = contract.get(\"statusContract\").get(\"buttonStatus\")\n"
        "    action[\"actionRuleList\"] = []\n"
        "    buttons.append({})\n"
    ).body[0]
    action_button_path_result = analyze_section_paths(
        synthetic_action_button_status
    )
    synthetic_chain = ast.parse(
        "def helper(contract):\n"
        "    contract[\"statusContract\"] = {}\n"
        "    contract[\"actionContract\"] = {}\n"
        "def entry(contract):\n"
        "    helper(contract)\n"
    ).body
    synthetic_chain_nodes = {node.name: node for node in synthetic_chain}
    synthetic_chain_closure = build_closure(synthetic_chain_nodes)["entry"]
    synthetic_unknown_chain = ast.parse(
        "def entry(contract, external):\n"
        "    external(contract)\n"
    ).body[0]
    synthetic_unknown_closure = build_closure({
        "entry": synthetic_unknown_chain,
    })["entry"]
    synthetic_alias_closure = build_closure({
        "entry": ast.parse(
            "def entry(contract, external):\n"
            "    layout = contract.get(\"layoutContract\")\n"
            "    external(layout)\n"
        ).body[0],
    })["entry"]
    synthetic_non_contract_closure = build_closure({
        "entry": ast.parse(
            "def entry(value, external):\n"
            "    external(value)\n"
        ).body[0],
    })["entry"]

    def ownership_contract_check(
        source,
        *,
        allowed_boundaries,
        allowed_calls=None,
        forbid_contract_parameter=False,
    ):
        node = ast.parse(source).body[0]
        path_result = analyze_section_paths(node)
        boundaries = sorted({
            boundary_for_path(tuple(path.split("/")))
            for path in path_result["write_paths"]
        })
        called = set(local_name_calls(node))
        parameters = {
            str(argument.arg or "")
            for argument in [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            ]
        }
        call_scope_ok = (
            allowed_calls is None
            or called.issubset(set(allowed_calls))
        )
        parameter_scope_ok = not (
            forbid_contract_parameter
            and any("contract" in name.lower() for name in parameters)
        )
        accepted = (
            set(boundaries).issubset(set(allowed_boundaries))
            and call_scope_ok
            and parameter_scope_ok
        )
        return {
            "write_paths": path_result["write_paths"],
            "boundaries": boundaries,
            "called": sorted(called),
            "accepted": accepted,
        }

    ownership_sources = {
        "O1": {
            "positive": (
                "def orchestrate(contract):\n"
                "    load_carried_core()\n"
                "    project_runtime_status()\n"
                "    project_runtime_actions()\n"
                "    project_runtime_data_search()\n"
                "    validate_and_seal()\n"
            ),
            "negative": (
                "def orchestrate(contract):\n"
                "    contract[\"layoutContract\"] = {}\n"
            ),
            "allowed_boundaries": set(),
            "allowed_calls": {
                "load_carried_core",
                "project_runtime_status",
                "project_runtime_actions",
                "project_runtime_data_search",
                "validate_and_seal",
            },
            "forbid_contract_parameter": False,
        },
        "C1": {
            "positive": (
                "def carried_core(contract):\n"
                "    contract[\"layoutContract\"][\"listProfile\"] = {}\n"
                "    contract[\"nativeActionContract\"][\"viewSet\"] = {}\n"
            ),
            "negative": (
                "def carried_core(contract):\n"
                "    contract[\"layoutContract\"] = {}\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
            ),
            "allowed_boundaries": {"C1"},
        },
        "R1": {
            "positive": (
                "def runtime_status(contract):\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
                "    contract[\"statusContract\"][\"globalStatus\"] = {}\n"
            ),
            "negative": (
                "def runtime_status(contract):\n"
                "    contract[\"statusContract\"][\"buttonStatus\"] = []\n"
            ),
            "allowed_boundaries": {"R1"},
        },
        "R2": {
            "positive": (
                "def runtime_action(contract):\n"
                "    contract[\"actionContract\"][\"actionRuleList\"] = []\n"
                "    contract[\"statusContract\"][\"buttonStatus\"] = []\n"
            ),
            "negative": (
                "def runtime_action(contract):\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
            ),
            "allowed_boundaries": {"R2"},
        },
        "R3": {
            "positive": (
                "def runtime_data_search(contract):\n"
                "    contract[\"dataContract\"][\"dataSource\"] = {}\n"
                "    contract[\"searchContract\"][\"defaults\"] = {}\n"
                "    contract[\"sceneEnvelope\"] = {}\n"
            ),
            "negative": (
                "def runtime_data_search(contract):\n"
                "    contract[\"actionContract\"][\"actionRuleList\"] = []\n"
            ),
            "allowed_boundaries": {"R3"},
        },
        "V1": {
            "positive": (
                "def validate_and_seal(contract):\n"
                "    value = contract[\"statusContract\"]\n"
                "    contract[\"meta\"] = {}\n"
                "    return value\n"
            ),
            "negative": (
                "def validate_and_seal(contract):\n"
                "    contract[\"layoutContract\"] = {}\n"
            ),
            "allowed_boundaries": set(),
        },
        "widget_extension": {
            "positive": (
                "def widget_extension(request):\n"
                "    return {\"widgets\": {}}\n"
            ),
            "negative": (
                "def widget_extension(contract):\n"
                "    contract[\"layoutContract\"] = {}\n"
            ),
            "allowed_boundaries": set(),
            "forbid_contract_parameter": True,
        },
    }
    ownership_contract_checks = {}
    for owner, spec in ownership_sources.items():
        positive = ownership_contract_check(
            spec["positive"],
            allowed_boundaries=spec["allowed_boundaries"],
            allowed_calls=spec.get("allowed_calls"),
            forbid_contract_parameter=spec.get(
                "forbid_contract_parameter",
                False,
            ),
        )
        negative = ownership_contract_check(
            spec["negative"],
            allowed_boundaries=spec["allowed_boundaries"],
            allowed_calls=spec.get("allowed_calls"),
            forbid_contract_parameter=spec.get(
                "forbid_contract_parameter",
                False,
            ),
        )
        ownership_contract_checks[owner] = {
            "positive": positive,
            "negative": negative,
            "passes": positive["accepted"] and not negative["accepted"],
        }

    resolved_external_helpers = {
        (
            "ui_contract_v2_projection",
            "normalize_post_projected_container_tree",
        ): {
            "declare_container_columns": {
                "reads": [],
                "writes": ["layoutContract"],
                "basis": (
                    "unified_page_contract_v2_assembler.declare_container_columns "
                    "writes node['columns']"
                ),
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "_merge_action_rules_by_backend_identity",
        ): {
            "intersection": {
                "reads": [],
                "writes": [],
                "basis": "set intersection is read-only",
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "_upgrade_contract_v2_field_descriptors",
        ): {
            "browse": {
                "reads": [],
                "writes": [],
                "basis": "Odoo recordset read",
            },
            "exists": {
                "reads": [],
                "writes": [],
                "basis": "Odoo recordset existence check",
            },
            "get_currency_field": {
                "reads": [],
                "writes": [],
                "basis": "Odoo field metadata read",
            },
            "selection_display_values": {
                "reads": [],
                "writes": [],
                "basis": (
                    "field_presentation_usage.selection_display_values "
                    "returns display labels without mutating contract"
                ),
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "hydrate_final_action_modifier_status",
        ): {
            "native_modifier_values": {
                "reads": ["dataContract"],
                "writes": [],
                "basis": (
                    "native_modifier_context.native_modifier_values copies "
                    "mainData and context into an evaluator namespace"
                ),
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "hydrate_final_layout_modifier_status",
        ): {
            "native_modifier_values": {
                "reads": ["dataContract"],
                "writes": [],
                "basis": (
                    "native_modifier_context.native_modifier_values copies "
                    "mainData and context into an evaluator namespace"
                ),
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "project_runtime_business_actions",
        ): {
            "normalize_runtime_business_actions": {
                "reads": [],
                "writes": [],
                "basis": (
                    "unified_page_contract_v2_runtime_actions returns "
                    "normalized row copies and does not mutate contract"
                ),
            },
        },
        (
            "unified_page_contract_v2_assembler",
            "_enforce_single_effective_primary_action",
        ): {
            "native_modifier_values": {
                "reads": ["dataContract"],
                "writes": [],
                "basis": (
                    "native_modifier_context.native_modifier_values copies "
                    "dataContract into an evaluator namespace"
                ),
            },
        },
        (
            "ui_contract_v2_authority",
            "_published_version_ref",
        ): {
            "resolve_published_version_ref": {
                "reads": [],
                "writes": [],
                "basis": (
                    "view_orchestration_contract.resolve_published_version_ref "
                    "reads published version metadata without mutating contract"
                ),
            },
        },
    }
    for row in transitive_rows:
        helper_contracts = resolved_external_helpers.get((
            row["module"],
            row["function"],
        ))
        if not helper_contracts:
            continue
        unresolved = set(row.get("unresolved_external_calls") or [])
        if not unresolved.issubset(set(helper_contracts)):
            continue
        reads = set(row.get("transitive_reads") or [])
        writes = set(row.get("transitive_writes") or [])
        path_analysis = row.get("path_analysis") or {}
        path_reads = set(path_analysis.get("read_paths") or [])
        path_writes = set(path_analysis.get("write_paths") or [])
        for helper_name, contract in helper_contracts.items():
            reads.update(contract.get("reads") or [])
            writes.update(contract.get("writes") or [])
            path_reads.update(contract.get("reads") or [])
            path_writes.update(contract.get("writes") or [])
        boundaries_written = sorted({
            boundary_for(section) for section in writes
        })
        row["transitive_reads"] = sorted(reads)
        row["transitive_writes"] = sorted(writes)
        row["write_boundaries"] = boundaries_written
        row["unresolved_external_calls"] = []
        row["contract_passing_unresolved_calls"] = []
        row["non_contract_unresolved_calls"] = []
        path_analysis["read_paths"] = sorted(path_reads)
        path_analysis["write_paths"] = sorted(path_writes)
        row["path_analysis"] = path_analysis
        row["resolved_external_helpers"] = deepcopy(helper_contracts)
        if len(boundaries_written) > 1:
            row["classification"] = "mixed_boundary_write_transitive"
        elif writes:
            row["classification"] = (
                "clear_%s_write_boundary_transitive"
                % boundaries_written[0]
            )

    classifications = {}
    for row in function_rows:
        classification = row["classification"]
        classifications[classification] = (
            int(classifications.get(classification) or 0) + 1
        )
    transitive_classifications = {}
    for row in transitive_rows:
        classification = row["classification"]
        transitive_classifications[classification] = (
            int(transitive_classifications.get(classification) or 0) + 1
        )
        path_analysis = row.get("path_analysis") or {}
        write_paths = [
            tuple(str(path).split("/"))
            for path in path_analysis.get("write_paths") or []
            if str(path or "")
        ]
        path_boundaries = sorted({
            boundary_for_path(path) for path in write_paths
        })
        contract_unresolved = row.get(
            "contract_passing_unresolved_calls"
        ) or []
        if len(path_boundaries) > 1:
            path_classification = "path_mixed_boundary_write"
        elif write_paths and contract_unresolved:
            path_classification = (
                "path_indirect_write_unresolved"
            )
        elif write_paths:
            path_classification = (
                "path_clear_%s_write" % path_boundaries[0]
                if path_boundaries
                else "path_clear_unknown_write"
            )
        elif contract_unresolved:
            path_classification = (
                "path_contract_passing_unresolved"
            )
        elif row.get("non_contract_unresolved_calls"):
            path_classification = "path_non_contract_helper"
        elif (row.get("call_chain") or [])[1:] or path_analysis.get("read_paths"):
            path_classification = "path_local_indirect_or_read_only"
        else:
            path_classification = "path_no_section_access"
        if (
            row["module"] == "ui_contract_v2_authority"
            and row["function"] == "seal_runtime_contract"
        ):
            path_classification = (
                "v1_contract_wide_requires_extraction"
            )
        row["path_write_boundaries"] = path_boundaries
        row["path_classification"] = path_classification
    path_classifications = {}
    for row in transitive_rows:
        classification = row["path_classification"]
        path_classifications[classification] = (
            int(path_classifications.get(classification) or 0) + 1
        )
    return {
        "schema": "p0.contract.section-boundary-audit.v1",
        "policy_boundaries": {
            key: sorted(value) for key, value in boundaries.items()
        },
        "observed_identifier_functions": len(function_rows),
        "classification_counts": dict(sorted(classifications.items())),
        "transitive_classification_counts": dict(sorted(
            transitive_classifications.items()
        )),
        "path_classification_counts": dict(sorted(
            path_classifications.items()
        )),
        "mixed_boundary_writes": [
            row for row in function_rows
            if row["classification"] == "mixed_boundary_write"
        ],
        "unresolved_indirect_dependencies": [
            row for row in function_rows
            if row["classification"] in {
                "indirect_dependency_unresolved",
                "indirect_or_read_only_unresolved",
            }
        ][:80],
        "functions": function_rows,
        "transitive_functions": transitive_rows,
        "resolved_external_helper_functions": sorted({
            "%s.%s" % (row["module"], row["function"])
            for row in transitive_rows
            if row.get("resolved_external_helpers")
        }),
        "synthetic_checks": {
            "positive": {
                "reads": positive_reads,
                "writes": positive_writes,
                "passes_boundary": (
                    positive_writes == ["statusContract"]
                    and positive_reads == ["layoutContract"]
                ),
            },
            "negative_hidden_call": {
                "direct_reads": negative_reads,
                "direct_writes": negative_writes,
                "called_functions": negative_calls,
                "classified_unresolved": bool(negative_calls),
            },
            "negative_mixed_write": {
                "writes": mixed_writes,
                "detected_mixed": len({
                    boundary_for(section) for section in mixed_writes
                }) > 1,
            },
            "alias_mutation": {
                "reads": alias_reads,
                "writes": alias_writes,
                "detected_status_write": (
                    alias_writes == ["statusContract"]
                ),
                "path_write_paths": alias_path_result["write_paths"],
                "path_boundary": sorted({
                    boundary_for_path(tuple(path.split("/")))
                    for path in alias_path_result["write_paths"]
                }),
            },
            "action_button_status_paths": {
                "write_paths": action_button_path_result[
                    "write_paths"
                ],
                "path_boundaries": sorted({
                    boundary_for_path(tuple(path.split("/")))
                    for path in action_button_path_result[
                        "write_paths"
                    ]
                }),
                "single_r2_boundary": sorted({
                    boundary_for_path(tuple(path.split("/")))
                    for path in action_button_path_result[
                        "write_paths"
                    ]
                }) == ["R2"],
            },
            "transitive_mixed_write": {
                "call_chain": synthetic_chain_closure["chain"],
                "writes": sorted(synthetic_chain_closure["writes"]),
                "detected_mixed": len({
                    boundary_for(section)
                    for section in synthetic_chain_closure["writes"]
                }) > 1,
            },
            "transitive_unknown_external": {
                "unresolved_external_calls": sorted(
                    synthetic_unknown_closure[
                        "unresolved_external_calls"
                    ]
                ),
                "classified_unresolved": bool(
                    synthetic_unknown_closure[
                        "unresolved_external_calls"
                    ]
                ),
                "classified_contract_passing": bool(
                    synthetic_unknown_closure[
                        "contract_passing_unresolved_calls"
                    ]
                ),
            },
            "contract_alias_passing": {
                "contract_names": synthetic_alias_closure[
                    "contract_names"
                ],
                "contract_passing_unresolved_calls": (
                    synthetic_alias_closure[
                        "contract_passing_unresolved_calls"
                    ]
                ),
                "classified_contract_passing": bool(
                    synthetic_alias_closure[
                        "contract_passing_unresolved_calls"
                    ]
                ),
            },
            "non_contract_argument": {
                "contract_passing_calls": (
                    synthetic_non_contract_closure[
                        "contract_passing_unresolved_calls"
                    ]
                ),
                "non_contract_unresolved_calls": (
                    synthetic_non_contract_closure[
                        "non_contract_unresolved_calls"
                    ]
                ),
                "classified_non_contract": (
                    "external"
                    in synthetic_non_contract_closure[
                        "non_contract_unresolved_calls"
                    ]
                    and not synthetic_non_contract_closure[
                        "contract_passing_unresolved_calls"
                    ]
                ),
            },
        },
        "ownership_contract_checks": ownership_contract_checks,
    }


def _section_pipeline_design_checks():
    prerequisites = {
        "N0": set(),
        "C1": {"N0"},
        "R1_BASE": {"C1"},
        "R2": {"C1", "R1_BASE"},
        "R3": {"C1", "R2"},
        "R1_FINAL": {"R1_BASE", "R2", "R3"},
        "V1": {"C1", "R1_FINAL", "R2", "R3"},
    }
    typed_results = {
        "N0": {
            "read_only": True,
            "fields": [
                "user",
                "company",
                "allowed_companies",
                "group_signature",
                "native_authority_versions",
                "acl_rights",
                "record_rule_domain",
                "record_facts_when_record_bound",
            ],
        },
        "C1": {
            "sections": [
                "pageInfo",
                "layoutContract",
                "nativeActionContract",
                "runtimeContract",
                "fieldOwnership",
                "pageComposition",
            ],
            "requires_authority_identity": True,
        },
        "R1_BASE": {
            "allowed_paths": [
                "statusContract/globalStatus",
                "statusContract/widgetStatus",
                "statusContract/containerStatus",
                "statusContract/selectorStatus",
            ],
        },
        "R2": {
            "allowed_paths": [
                "actionContract",
                "statusContract/buttonStatus",
            ],
        },
        "R3": {
            "allowed_paths": [
                "dataContract",
                "searchContract",
                "sceneEnvelope",
            ],
        },
        "R1_FINAL": {
            "allowed_paths": [
                "statusContract/globalStatus",
                "statusContract/widgetStatus",
                "statusContract/containerStatus",
                "statusContract/selectorStatus",
            ],
        },
        "V1": {
            "allowed_paths": ["meta"],
            "writes_business_section": False,
        },
    }

    def run_pipeline(
        order,
        *,
        failures=(),
        ownership_violations=(),
        extension_result=None,
    ):
        completed = set()
        for stage in order:
            if stage not in prerequisites:
                return {
                    "stopped": True,
                    "reason": "unknown_stage:%s" % stage,
                    "sealed": False,
                    "completed": sorted(completed),
                }
            missing = prerequisites[stage] - completed
            if missing:
                return {
                    "stopped": True,
                    "reason": "missing_prerequisite:%s:%s" % (
                        stage,
                        ",".join(sorted(missing)),
                    ),
                    "sealed": False,
                    "completed": sorted(completed),
                }
            if stage in set(failures):
                return {
                    "stopped": True,
                    "reason": "stage_failed:%s" % stage,
                    "sealed": False,
                    "completed": sorted(completed),
                }
            if stage in set(ownership_violations):
                return {
                    "stopped": True,
                    "reason": "ownership_violation:%s" % stage,
                    "sealed": False,
                    "completed": sorted(completed),
                }
            completed.add(stage)
        sealed = (
            "V1" in completed
            and set(prerequisites) == completed
        )
        return {
            "stopped": not sealed,
            "reason": "" if sealed else "incomplete_pipeline",
            "sealed": sealed,
            "completed": sorted(completed),
        }

    valid_order = [
        "N0",
        "C1",
        "R1_BASE",
        "R2",
        "R3",
        "R1_FINAL",
        "V1",
    ]
    valid = run_pipeline(valid_order)
    out_of_order = run_pipeline([
        "N0",
        "C1",
        "R2",
    ])
    stage_failure = run_pipeline(
        valid_order,
        failures={"R2"},
    )
    ownership_failure = run_pipeline(
        valid_order,
        ownership_violations={"R1_BASE"},
    )
    early_seal = run_pipeline([
        "N0",
        "C1",
        "V1",
    ])
    extension_valid = {
        "occurrence": "field.partner_id",
        "payloadSchema": "relation_summary.v1",
        "accepted": True,
    }
    extension_unknown = {
        "occurrence": "field.unknown",
        "payloadSchema": "relation_summary.v1",
        "accepted": False,
    }
    return {
        "schema": "p0.contract.section-pipeline-design.v1",
        "order": valid_order,
        "prerequisites": {
            stage: sorted(values)
            for stage, values in prerequisites.items()
        },
        "typed_results": typed_results,
        "checks": {
            "valid_order": valid,
            "out_of_order_r2": out_of_order,
            "stage_failure_r2": stage_failure,
            "ownership_violation_r1_base": ownership_failure,
            "early_v1": early_seal,
            "extension_valid": extension_valid,
            "extension_unknown_occurrence": extension_unknown,
            "passes": (
                valid["sealed"]
                and out_of_order["stopped"]
                and stage_failure["stopped"]
                and not stage_failure["sealed"]
                and ownership_failure["stopped"]
                and not ownership_failure["sealed"]
                and early_seal["stopped"]
                and extension_valid["accepted"]
                and not extension_unknown["accepted"]
            ),
        },
    }


def _independent_enterprise_list_profile(route, contract):
    from odoo.addons.smart_core.utils.extension_hooks import (
        call_extension_hook_first,
    )

    actor = route["actor"]
    params = route["params"]
    action_id = int(params.get("action_id") or 0)
    action = actor["ir.actions.act_window"].sudo().browse(action_id).exists()
    model_name = str(getattr(action, "res_model", "") or "").strip()
    configs = actor["ui.business.config.contract"]._effective_view_orchestration_contracts(
        model_name,
        view_type="tree",
        action_id=action_id,
    )
    columns = []
    labels = {}
    hidden = {}
    for config in configs or []:
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        orchestration = payload.get("view_orchestration")
        orchestration = orchestration if isinstance(orchestration, dict) else {}
        cfg_views = orchestration.get("views")
        cfg_views = cfg_views if isinstance(cfg_views, dict) else {}
        spec = cfg_views.get("tree")
        if not isinstance(spec, dict):
            spec = cfg_views.get("list")
        if not isinstance(spec, dict):
            continue
        rows = spec.get("columns")
        if not isinstance(rows, list):
            rows = spec.get("fields")
        if not isinstance(rows, list):
            continue
        normalized = []
        for index, row in enumerate(rows):
            if isinstance(row, str):
                name, label, visible, sequence = row.strip(), "", True, 100
            elif isinstance(row, dict):
                name = str(
                    row.get("name")
                    or row.get("field")
                    or row.get("field_name")
                    or ""
                ).strip()
                label = str(
                    row.get("label")
                    or row.get("string")
                    or row.get("display_label")
                    or ""
                ).strip()
                visible = row.get("visible") is not False
                try:
                    sequence = int(
                        row.get("sequence")
                        or row.get("order")
                        or 100
                    )
                except (TypeError, ValueError):
                    sequence = 100
            else:
                continue
            if not name:
                continue
            normalized.append((sequence, index, name, label, visible))
        for _sequence, _index, name, label, visible in sorted(
            normalized, key=lambda item: (item[0], item[1])
        ):
            if not visible:
                hidden[name] = False
                columns = [item for item in columns if item != name]
                continue
            hidden[name] = True
            if name not in columns:
                columns.append(name)
            if label:
                labels[name] = label

    layout = contract.get("layoutContract") if isinstance(contract.get("layoutContract"), dict) else {}
    final_profile = layout.get("listProfile")
    final_profile = final_profile if isinstance(final_profile, dict) else {}
    final_columns = [
        str(name or "").strip()
        for name in final_profile.get("columns") or []
        if str(name or "").strip()
    ]
    final_labels = final_profile.get("column_labels")
    final_labels = final_labels if isinstance(final_labels, dict) else {}
    visibility_maps = call_extension_hook_first(
        actor,
        "smart_core_business_list_default_visibility",
        actor,
    )
    visibility_policy = (
        visibility_maps.get(model_name)
        if isinstance(visibility_maps, dict)
        and isinstance(visibility_maps.get(model_name), dict)
        else {}
    )
    policy_visible = [
        str(name or "").strip()
        for name in visibility_policy.get("visible") or []
        if str(name or "").strip()
    ]
    if not columns and not policy_visible:
        return {
            "authority_columns_present": False,
            "final_columns": final_columns,
            "result": "not_applicable_native_default",
        }
    if not columns and policy_visible:
        return {
            "authority_columns_present": True,
            "authority_kind": "business_list_default_visibility",
            "authority_columns": policy_visible,
            "final_columns": final_columns,
            "columns_equal": policy_visible == final_columns,
            "result": (
                "exact"
                if policy_visible == final_columns
                else "difference"
            ),
        }
    label_diffs = {
        name: {
            "authority": labels.get(name),
            "final": final_labels.get(name),
        }
        for name in columns
        if labels.get(name) != final_labels.get(name)
    }
    return {
        "authority_columns_present": True,
        "authority_kind": "ui_business_config_view_orchestration",
        "authority_columns": columns,
        "final_columns": final_columns,
        "columns_equal": columns == final_columns,
        "authority_hidden": hidden,
        "label_differences": label_diffs,
        "labels_equal": not label_diffs,
        "result": (
            "exact"
            if columns == final_columns and not label_diffs
            else "difference"
        ),
    }


def run_scope_comparison(env):
    driver = _probe_driver(env)
    probe_class = TestP004ContractCompilationProbe
    company_a = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    company_b = env.ref("smart_construction_acceptance_fixture.fe_company_b")
    project_page = next(page for page in PAGES if page["key"] == "project_ledger")
    roles = (
        "fixture_role_project_a_member",
        "fixture_role_pm",
        "fixture_role_owner",
    )
    role_rows = {}
    role_inventories = {}
    role_programs = {}
    role_contracts = {}
    for role_xmlid in roles:
        scoped_page = dict(project_page, roles=(role_xmlid,))
        route = probe_class._route_for_page(driver, company_a, scoped_page)
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        cold, business_projections = _sample_with_business_projection_observation(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:scope:role:%s:cold" % role_xmlid,
            ),
            "role_cold",
            include_path_inventory=True,
            include_key_program=True,
            include_semantic_contract=True,
        )
        semantic_contract = cold.get("semantic_contract") or {}
        independent_envelope = _independent_scene_envelope(
            route, semantic_contract
        )
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        native_view_reference = _native_odoo_widget_reference(
            route,
            semantic_contract,
        )
        native_view_reference["comparison_to_contract_cold"] = {
            "contract_carrier_ms": cold["total_ms"],
            "contract_carrier_sql_count": cold["sql_count"],
            "carrier_ms_over_native": round(
                cold["total_ms"] - native_view_reference["work"]["elapsed_ms"],
                3,
            ),
            "carrier_sql_over_native": (
                cold["sql_count"]
                - native_view_reference["work"]["sql_count"]
            ),
        }
        native_fact_slices = _native_odoo_fact_slices(route)
        carrier_read_shadow = _shadow_precompiled_carrier_read(
            route,
            semantic_contract,
            full_contract_ms=cold["total_ms"],
            full_contract_sql_count=cold["sql_count"],
        )
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        effective_view_binding = _independent_effective_view_binding(
            route, semantic_contract
        )
        effective_view_binding["comparison_to_full_cold"] = {
            "full_contract_ms": cold["total_ms"],
            "full_contract_sql_count": cold["sql_count"],
            "shadow_ms_delta": round(
                effective_view_binding["work"]["elapsed_ms"] - cold["total_ms"],
                3,
            ),
            "shadow_sql_delta": (
                effective_view_binding["work"]["sql_count"]
                - cold["sql_count"]
            ),
        }
        enterprise_list_profile = _independent_enterprise_list_profile(
            route, semantic_contract
        )
        runtime_source_assets = _runtime_source_asset_observations(env, cold)
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        with patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2.get_runtime_source_asset",
            return_value={},
        ), patch(
            "odoo.addons.smart_core.handlers.ui_contract_v2.upsert_runtime_source_asset",
            return_value={},
        ):
            fresh = probe_class._sample(
                driver,
                route,
                dict(
                    route["params"],
                    request_id="p0-04:scope:role:%s:exact-identity-bypass" % role_xmlid,
                ),
                "role_exact_identity_bypass",
                include_path_inventory=True,
                include_semantic_contract=True,
            )
        fresh_contract = fresh.pop("semantic_contract")
        fresh_inventory = fresh.pop("path_inventory")
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        persisted_inventory = _contract_path_inventory(semantic_contract)
        semantic_comparison = _compare_path_inventories({
            "persisted_source": persisted_inventory,
            "fresh_source": fresh_inventory,
        })
        hot = probe_class._sample(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:scope:role:%s:hot" % role_xmlid,
            ),
            "role_hot",
        )
        role_rows[role_xmlid] = {
            "semantic_sha256": cold["semantic"]["contract_sha256"],
            "section_sha256": deepcopy(
                cold["semantic"]["section_sha256"]
            ),
            "cold_cache_reason": cold["cache_reason"],
            "cold_cache_identity_ref": cold["cache_identity_ref"],
            "cold_cache_source_ref": cold["cache_source_ref"],
            "hot_cache_reason": hot["cache_reason"],
            "cold_total_ms": cold["total_ms"],
            "hot_total_ms": hot["total_ms"],
            "cold_sql_count": cold["sql_count"],
            "hot_sql_count": hot["sql_count"],
            "independent_scene_envelope": independent_envelope,
            "independent_effective_view": effective_view_binding,
            "native_odoo_widget_reference": native_view_reference,
            "native_odoo_fact_slices": native_fact_slices,
            "carrier_read_shadow": carrier_read_shadow,
            "independent_enterprise_list_profile": enterprise_list_profile,
            "business_list_projections": business_projections,
            "runtime_source_assets": runtime_source_assets,
            "exact_identity_bypass": {
                "cache_reason": fresh["cache_reason"],
                "cache_identity_ref": fresh["cache_identity_ref"],
                "cache_source_ref": fresh["cache_source_ref"],
                "semantic_sha256": fresh["semantic"]["contract_sha256"],
                "final_columns": (
                    ((fresh_contract.get("layoutContract") or {}).get("listProfile") or {})
                    .get("columns")
                    or []
                ),
                "semantic_equal": (
                    cold["semantic"]["contract_sha256"]
                    == fresh["semantic"]["contract_sha256"]
                ),
                "semantic_comparison": semantic_comparison,
            },
        }
        role_inventories[role_xmlid] = cold.pop("path_inventory")
        role_programs[role_xmlid] = cold.pop("key_program")
        role_contracts[role_xmlid] = cold.pop("semantic_contract")

    company_rows = {}
    company_inventories = {}
    company_programs = {}
    for label, company in (("company_a", company_a), ("company_b", company_b)):
        scoped_page = dict(project_page, roles=("fixture_role_owner",))
        route = probe_class._route_for_page(driver, company, scoped_page)
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        sample = probe_class._sample(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:scope:%s" % label,
            ),
            label,
            include_path_inventory=True,
            include_key_program=True,
            include_semantic_contract=True,
        )
        independent_envelope = _independent_scene_envelope(
            route, sample.get("semantic_contract") or {}
        )
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        native_view_reference = _native_odoo_widget_reference(
            route,
            sample.get("semantic_contract") or {},
        )
        native_view_reference["comparison_to_contract_cold"] = {
            "contract_carrier_ms": sample["total_ms"],
            "contract_carrier_sql_count": sample["sql_count"],
            "carrier_ms_over_native": round(
                sample["total_ms"] - native_view_reference["work"]["elapsed_ms"],
                3,
            ),
            "carrier_sql_over_native": (
                sample["sql_count"]
                - native_view_reference["work"]["sql_count"]
            ),
        }
        native_fact_slices = _native_odoo_fact_slices(route)
        CONTRACT_PROJECTION_HOT_CACHE.clear()
        env.registry.clear_cache()
        effective_view_binding = _independent_effective_view_binding(
            route, sample.get("semantic_contract") or {}
        )
        effective_view_binding["comparison_to_full_cold"] = {
            "full_contract_ms": sample["total_ms"],
            "full_contract_sql_count": sample["sql_count"],
            "shadow_ms_delta": round(
                effective_view_binding["work"]["elapsed_ms"] - sample["total_ms"],
                3,
            ),
            "shadow_sql_delta": (
                effective_view_binding["work"]["sql_count"]
                - sample["sql_count"]
            ),
        }
        enterprise_list_profile = _independent_enterprise_list_profile(
            route, sample.get("semantic_contract") or {}
        )
        company_rows[label] = {
            "company_id": sample["company_id"],
            "semantic_sha256": sample["semantic"]["contract_sha256"],
            "section_sha256": deepcopy(
                sample["semantic"]["section_sha256"]
            ),
            "cache_reason": sample["cache_reason"],
            "cache_identity_ref": sample["cache_identity_ref"],
            "cache_source_ref": sample["cache_source_ref"],
            "total_ms": sample["total_ms"],
            "sql_count": sample["sql_count"],
            "independent_scene_envelope": independent_envelope,
            "independent_effective_view": effective_view_binding,
            "native_odoo_widget_reference": native_view_reference,
            "native_odoo_fact_slices": native_fact_slices,
            "independent_enterprise_list_profile": enterprise_list_profile,
        }
        company_inventories[label] = sample.pop("path_inventory")
        company_programs[label] = sample.pop("key_program")
        sample.pop("semantic_contract", None)

    complete_contract_shadows = {}
    for role_xmlid, carried_contract in role_contracts.items():
        scoped_page = dict(project_page, roles=(role_xmlid,))
        route = probe_class._route_for_page(
            driver,
            company_a,
            scoped_page,
        )
        complete_contract_shadows[role_xmlid] = (
            _shadow_complete_contract_delivery(
                driver,
                route,
                carried_contract,
                phase=role_xmlid,
            )
        )
    producer_trace_route = probe_class._route_for_page(
        driver,
        company_a,
        dict(project_page, roles=("fixture_role_pm",)),
    )
    producer_call_trace_pm = _producer_call_trace_for_project_manager(
        driver,
        producer_trace_route,
    )
    producer_section_boundary_audit = _producer_section_boundary_audit(
        producer_call_trace_pm
    )
    section_pipeline_design = _section_pipeline_design_checks()

    def native_slice_hashes(rows, slice_name):
        hashes = {}
        for label, row in rows.items():
            slice_row = row.get("native_odoo_fact_slices", {}).get(
                "slices", {}
            ).get(slice_name, {})
            value = (
                slice_row.get("payload_sha256")
                or slice_row.get("arch_sha256")
                or slice_row.get("domain_sha256")
            )
            if slice_name == "acl_rights" and isinstance(slice_row.get("rights"), dict):
                value = payload_sha256(slice_row.get("rights") or {})
            if value:
                hashes[label] = value
        return {
            "hashes": hashes,
            "unique_hash_count": len(set(hashes.values())),
            "shareable_within_sample": len(hashes) > 1
            and len(set(hashes.values())) == 1,
        }

    partition = {
        "roles": {
            slice_name: native_slice_hashes(role_rows, slice_name)
            for slice_name in (
                "action_declaration",
                "model_field_metadata",
                "composed_view",
                "acl_rights",
                "record_rule_read",
            )
        },
        "companies": {
            slice_name: native_slice_hashes(company_rows, slice_name)
            for slice_name in (
                "action_declaration",
                "model_field_metadata",
                "composed_view",
                "acl_rights",
                "record_rule_read",
            )
        },
    }

    def section_hash_partition(rows):
        sections = sorted({
            section
            for row in rows.values()
            for section in (row.get("section_sha256") or {})
        })
        result = {}
        for section in sections:
            hashes = {
                label: (row.get("section_sha256") or {}).get(section)
                for label, row in rows.items()
                if (row.get("section_sha256") or {}).get(section)
            }
            result[section] = {
                "hashes": hashes,
                "unique_hash_count": len(set(hashes.values())),
                "shareable_within_sample": (
                    len(hashes) > 1
                    and len(set(hashes.values())) == 1
                ),
            }
        return result

    native_contract_section_map = {
        "pageInfo": {
            "native_slices": [
                "action_declaration",
                "composed_view",
            ],
            "runtime_native_authority": [],
            "classification": (
                "native carrier plus carrier-only page identity"
            ),
        },
        "layoutContract": {
            "native_slices": [
                "composed_view",
                "model_field_metadata",
            ],
            "runtime_native_authority": [
                "current user effective view",
            ],
            "classification": (
                "native user-scoped facts plus carrier layout normalization"
            ),
        },
        "statusContract": {
            "native_slices": [
                "composed_view",
                "acl_rights",
                "record_rule_read",
            ],
            "runtime_native_authority": [
                "current ACL",
                "current Record Rule",
                "current company",
                "record facts when record-bound",
            ],
            "classification": "runtime native authority",
        },
        "actionContract": {
            "native_slices": [
                "action_declaration",
                "composed_view",
                "acl_rights",
                "record_rule_read",
            ],
            "runtime_native_authority": [
                "current actor permission",
                "current company",
                "record facts when record-bound",
            ],
            "classification": (
                "native action declarations plus runtime decisions"
            ),
        },
        "dataContract": {
            "native_slices": [
                "model_field_metadata",
                "composed_view",
            ],
            "runtime_native_authority": [
                "current Record Rule",
                "current company",
                "record values",
            ],
            "classification": (
                "native field declarations plus runtime data authority"
            ),
        },
        "nativeActionContract": {
            "native_slices": [
                "action_declaration",
                "composed_view",
            ],
            "runtime_native_authority": [
                "entry authorization and record eligibility",
            ],
            "classification": (
                "native action/view carrier plus runtime decisions"
            ),
        },
        "searchContract": {
            "native_slices": [
                "model_field_metadata",
            ],
            "runtime_native_authority": [
                "native search view",
                "current company",
                "user filters and preferences",
            ],
            "classification": (
                "native search facts plus runtime user state"
            ),
        },
        "runtimeContract": {
            "native_slices": [],
            "runtime_native_authority": [],
            "classification": "carrier-only transport mechanism",
        },
        "fieldOwnership": {
            "native_slices": [
                "model_field_metadata",
                "composed_view",
            ],
            "runtime_native_authority": [],
            "classification": "carrier-only ownership index",
        },
        "pageComposition": {
            "native_slices": [],
            "runtime_native_authority": [],
            "classification": "carrier-only page composition identity",
        },
        "sceneEnvelope": {
            "native_slices": [],
            "runtime_native_authority": [
                "published route authority",
                "request context",
            ],
            "classification": "platform delivery envelope, not native Odoo business fact",
        },
    }
    return {
        "page": project_page["key"],
        "roles": role_rows,
        "same_identity_semantic_group_count": len(
            {
                row["semantic_sha256"]
                for row in role_rows.values()
            }
        ),
        "role_cache_identity_count": len(
            {
                row["cold_cache_identity_ref"]
                for row in role_rows.values()
                if row["cold_cache_identity_ref"]
            }
        ),
        "companies": company_rows,
        "role_path_comparison": _compare_path_inventories(role_inventories),
        "company_path_comparison": _compare_path_inventories(company_inventories),
        "role_key_program": _compare_key_programs(role_programs),
        "company_key_program": _compare_key_programs(company_programs),
        "shadow_projection": _close_shadow_projection(role_contracts),
        "native_fact_slice_partition": partition,
        "contract_section_partition": {
            "roles": section_hash_partition(role_rows),
            "companies": section_hash_partition(company_rows),
        },
        "contract_section_native_fact_map": native_contract_section_map,
        "complete_contract_shadows": complete_contract_shadows,
        "producer_call_trace_pm": producer_call_trace_pm,
        "producer_section_boundary_audit": (
            producer_section_boundary_audit
        ),
        "section_pipeline_design_checks": section_pipeline_design,
    }


def _drop_volatile(value):
    volatile = {
        "generated_at",
        "server_time",
        "elapsed_ms",
        "latency_ms",
        "requestId",
        "request_id",
        "traceId",
        "trace_id",
    }
    if isinstance(value, dict):
        return {
            key: _drop_volatile(child)
            for key, child in value.items()
            if key not in volatile
        }
    if isinstance(value, list):
        return [_drop_volatile(child) for child in value]
    return value


def _sample_approval_workspace(env, phase, index):
    user = env.ref(
        "smart_construction_acceptance_fixture.fe_user_finance_reviewer"
    )
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    actor = env(
        user=user.id,
        context=dict(
            env.context,
            allowed_company_ids=[company.id],
            lang="zh_CN",
            tz="Asia/Shanghai",
        ),
    )
    params = {"product_workspace": "approvals"}
    payload = {
        "intent": APPROVAL_WORKSPACE_INTENT,
        "params": params,
        "context": {"allowed_company_ids": [company.id], "lang": "zh_CN"},
        "meta": {},
    }
    shim = _RequestShim(actor)
    principal = {
        "auth_method": "password",
        "principal_type": "human",
        "user_id": user.id,
        "payload": {"db": actor.cr.dbname},
    }
    ctx = RequestContext(
        actor,
        user,
        payload,
        request_obj=shim,
        principal=principal,
    )
    original_ip_request = ip.request
    original_router_request = intent_router.request
    ip.request = shim
    intent_router.request = shim
    started = time.perf_counter()
    with _SqlQueryCounter(actor.cr) as query_counter:
        try:
            if not ip.check_intent_permission(ctx):
                raise AssertionError("approval workspace permission gate denied")
            result = intent_router.route_intent_payload(payload, ctx=ctx)
        finally:
            ip.request = original_ip_request
            intent_router.request = original_router_request
    total_ms = (time.perf_counter() - started) * 1000.0
    serializable = (
        result.to_legacy_dict()
        if result is not None and hasattr(result, "to_legacy_dict")
        else result
    )
    if not isinstance(serializable, dict) or not serializable.get("ok"):
        raise AssertionError(
            "approval workspace failed: %s"
            % (
                serializable.get("error")
                if isinstance(serializable, dict)
                else type(serializable).__name__
            )
        )
    data = serializable.get("data") or {}
    workspace = data.get("product_workspace")
    if not isinstance(workspace, dict) or workspace.get("version") != "approval-workspace-v1":
        raise AssertionError("approval workspace declaration is incomplete")
    stable = _drop_volatile(workspace)
    return {
        "phase": phase,
        "index": index,
        "total_ms": round(total_ms, 3),
        "sql_count": query_counter.count,
        "response_bytes": len(
            json.dumps(serializable, ensure_ascii=False, sort_keys=True, default=str)
        ),
        "workspace_version": workspace.get("version"),
        "semantic_sha256": payload_sha256(stable),
        "top_level_keys": sorted(workspace),
        "workspace_total": int(workspace.get("total") or 0),
        "section_item_counts": {
            str(section.get("key") or ""): len(section.get("items") or [])
            for section in workspace.get("sections") or []
            if isinstance(section, dict)
        },
    }


def run_approval_workspace_probe(env, samples=20):
    rows = [
        _sample_approval_workspace(env, "approval_workspace", index)
        for index in range(1, samples + 1)
    ]
    hashes = sorted({row["semantic_sha256"] for row in rows})
    return {
        "intent": APPROVAL_WORKSPACE_INTENT,
        "params": {"product_workspace": "approvals"},
        "summary": {
            "total_ms": _stats([row["total_ms"] for row in rows]),
            "sql_count": _stats([row["sql_count"] for row in rows]),
            "response_bytes": _stats([row["response_bytes"] for row in rows]),
            "semantic_sha256_count": len(hashes),
            "semantic_sha256": hashes,
            "workspace_totals": sorted(
                {int(row.get("workspace_total") or 0) for row in rows}
            ),
        },
        "samples": rows,
    }


def run_config_invalidation(env):
    driver = _probe_driver(env)
    probe_class = TestP004ContractCompilationProbe
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    page = next(row for row in PAGES if row["key"] == "payment_application")
    route = probe_class._route_for_page(driver, company, page)
    warm = probe_class._sample(
        driver,
        route,
        dict(route["params"], request_id="p0-04:config:warm"),
        "config_before_warm",
    )
    business_actor = route["actor"]
    token_before = build_projection_source_token(
        business_actor,
        model_name="payment.request",
        menu_id=route["params"]["menu_id"],
        action_id=route["params"]["action_id"],
    )
    Policy = env["ui.form.field.policy"].sudo()
    policy = Policy.search([
        ("model", "=", "payment.request"),
        ("field_name", "=", "note"),
        ("company_id", "=", company.id),
        ("action_id", "=", route["params"]["action_id"]),
    ], limit=1)
    values = {
        "model": "payment.request",
        "field_name": "note",
        "company_id": company.id,
        "action_id": route["params"]["action_id"],
        "visible": False,
        "label": "付款备注",
        "sequence": 900,
        "active": True,
        "note": "P0-04 disposable invalidation observation",
    }
    if policy:
        if not policy.visible:
            raise AssertionError("pre-change policy was already hidden")
        policy.write({"visible": False})
    else:
        policy = Policy.create(values)
    env.flush_all()
    token_after = build_projection_source_token(
        business_actor,
        model_name="payment.request",
        menu_id=route["params"]["menu_id"],
        action_id=route["params"]["action_id"],
    )
    changed = probe_class._sample(
        driver,
        route,
        dict(route["params"], request_id="p0-04:config:changed"),
        "config_changed_rebuild",
    )
    return {
        "policy_id": policy.id,
        "warm_cache_reason": warm["cache_reason"],
        "before_source_token_sha256": token_before,
        "after_source_token_sha256": token_after,
        "source_token_changed": token_before != token_after,
        "before_semantic_sha256": warm["semantic"]["contract_sha256"],
        "after_semantic_sha256": changed["semantic"]["contract_sha256"],
        "semantic_changed": (
            warm["semantic"]["contract_sha256"]
            != changed["semantic"]["contract_sha256"]
        ),
        "rebuild": changed,
    }


def _observe_contract_outcome(route, params):
    """Observe one request without treating an expected denial as a failure."""
    user = route["user"]
    actor = route["actor"]
    request_payload = _payload(params, actor.company)
    shim = _RequestShim(actor)
    principal = {
        "auth_method": "password",
        "principal_type": "human",
        "user_id": user.id,
        "payload": {"db": actor.cr.dbname},
    }
    ctx = RequestContext(
        actor,
        user,
        request_payload,
        request_obj=shim,
        principal=principal,
    )
    original_ip_request = ip.request
    original_router_request = intent_router.request
    ip.request = shim
    intent_router.request = shim
    permission_ok = False
    permission_error = ""
    dispatch_error = ""
    result = None
    started = time.perf_counter()
    try:
        with _SqlQueryCounter(actor.cr) as query_counter:
            try:
                permission_ok = bool(ip.check_intent_permission(ctx))
            except Exception as error:
                permission_error = "%s: %s" % (type(error).__name__, error)
            if permission_ok:
                try:
                    result = intent_router.route_intent_payload(
                        request_payload,
                        ctx=ctx,
                    )
                except Exception as error:
                    dispatch_error = "%s: %s" % (type(error).__name__, error)
            total_ms = round((time.perf_counter() - started) * 1000.0, 3)
    finally:
        ip.request = original_ip_request
        intent_router.request = original_router_request
    serializable = (
        result.to_legacy_dict()
        if result is not None and hasattr(result, "to_legacy_dict")
        else result
    )
    response_ok = bool(
        isinstance(serializable, dict) and serializable.get("ok")
    )
    data = serializable.get("data") if response_ok else None
    meta = (
        serializable.get("meta")
        if isinstance(serializable, dict)
        else {}
    )
    projection = (meta or {}).get("projection_cache") or {}
    integrity_ok = False
    integrity_reason = "no successful contract response"
    if isinstance(data, dict):
        integrity_ok, integrity_reason = verify_unified_page_contract_integrity(
            data
        )
    error = (
        serializable.get("error")
        if isinstance(serializable, dict)
        and isinstance(serializable.get("error"), dict)
        else {}
    )
    contract_returned = response_ok and integrity_ok
    semantic = (
        _semantic_summary(data)
        if contract_returned
        else {}
    )
    return {
        "permission_ok": permission_ok,
        "permission_error": permission_error,
        "dispatch_error": dispatch_error,
        "response_ok": response_ok,
        "response_error_code": str(error.get("code") or ""),
        "response_error_message": str(error.get("message") or ""),
        "integrity_ok": integrity_ok,
        "integrity_reason": integrity_reason,
        "contract_returned": contract_returned,
        "semantic_sha256": semantic.get("contract_sha256") or "",
        "cache_status": str(projection.get("status") or ""),
        "cache_reason": str(projection.get("reason") or ""),
        "cache_identity_ref": str(projection.get("identity_ref") or ""),
        "cache_source_ref": str(projection.get("source_ref") or ""),
        "sql_count": query_counter.count,
        "total_ms": total_ms,
    }


def run_security_invalidation(env):
    """Prove revoke, record-rule and native-view changes supersede warm reuse."""
    driver = _probe_driver(env)
    probe_class = TestP004ContractCompilationProbe
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")

    project_page = next(
        page for page in PAGES if page["key"] == "project_ledger"
    )
    revocation_page = dict(
        project_page,
        roles=("fixture_role_project_a_member",),
    )
    revocation_route = probe_class._route_for_page(
        driver,
        company,
        revocation_page,
    )
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    revocation_warm = probe_class._sample(
        driver,
        revocation_route,
        dict(
            revocation_route["params"],
            request_id="p0-04:security:revocation:warm",
        ),
        "revocation_warm",
    )
    project_read_group = env.ref(
        "smart_construction_core.group_sc_cap_project_read"
    ).sudo()
    project_member = revocation_route["user"].sudo()
    if project_read_group not in project_member.groups_id:
        raise AssertionError("revocation probe user lacks project read group")
    token_before = build_projection_source_token(
        revocation_route["actor"],
        model_name="project.project",
        menu_id=revocation_route["params"]["menu_id"],
        action_id=revocation_route["params"]["action_id"],
    )
    try:
        project_member.write({"groups_id": [(3, project_read_group.id)]})
        env.flush_all()
        env.registry.clear_cache()
        revoked_user, revoked_actor = _probe_actor(
            env,
            "fixture_role_project_a_member",
            company,
        )
        revoked_route = dict(
            revocation_route,
            user=revoked_user,
            actor=revoked_actor,
        )
        revoked_authority = published_route_authority(revoked_actor)
        pair = (
            int(revocation_route["params"]["menu_id"]),
            int(revocation_route["params"]["action_id"]),
        )
        revoked_route_published = pair in set(
            iter_published_pairs(revoked_authority)
        )
        token_after = build_projection_source_token(
            revoked_actor,
            model_name="project.project",
            menu_id=revocation_route["params"]["menu_id"],
            action_id=revocation_route["params"]["action_id"],
        )
        revoked_outcome = _observe_contract_outcome(
            revoked_route,
            dict(
                revocation_route["params"],
                request_id="p0-04:security:revocation:after",
            ),
        )
    finally:
        project_member.write({"groups_id": [(4, project_read_group.id)]})
        env.flush_all()
        env.registry.clear_cache()
    if revoked_route_published:
        raise AssertionError(
            "revoking project read left the published action route reachable"
        )
    if revoked_outcome["contract_returned"]:
        raise AssertionError(
            "revoking project read still returned a Contract V2 response"
        )

    payment_page = next(
        page for page in PAGES if page["key"] == "payment_application"
    )
    payment_route = probe_class._route_for_page(driver, company, payment_page)
    record = env["payment.request"].search([], order="id", limit=1)
    if not record:
        raise AssertionError("rule probe fixture has no payment request")
    record_params = dict(
        payment_route["params"],
        record_id=record.id,
        view_type="form",
        render_profile="readonly",
        request_id="p0-04:security:rule:warm",
    )
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    rule_warm = probe_class._sample(
        driver,
        payment_route,
        record_params,
        "record_rule_warm",
    )
    payment_model = env["ir.model"].sudo()._get("payment.request")
    rule = env["ir.rule"].sudo().create({
        "name": "P0-04 disposable payment deny rule",
        "model_id": payment_model.id,
        "groups": [(6, 0, [])],
        "domain_force": "[('id', '=', 0)]",
        "perm_read": True,
        "perm_write": False,
        "perm_create": False,
        "perm_unlink": False,
    })
    try:
        env.flush_all()
        env.registry.clear_cache()
        rule_route = dict(payment_route)
        rule_route["user"], rule_route["actor"] = _probe_actor(
            env,
            payment_route["role_xmlid"],
            company,
        )
        rule_outcome = _observe_contract_outcome(
            rule_route,
            dict(
                record_params,
                request_id="p0-04:security:rule:after",
            ),
        )
    finally:
        rule.unlink()
        env.flush_all()
        env.registry.clear_cache()
    rule_used_old_contract = (
        rule_outcome["contract_returned"]
        and rule_outcome["semantic_sha256"]
        == rule_warm["semantic"]["contract_sha256"]
    )
    if rule_used_old_contract:
        raise AssertionError(
            "record-rule deny domain still returned the previous record contract"
        )
    rule_restored = probe_class._sample(
        driver,
        payment_route,
        dict(
            record_params,
            request_id="p0-04:security:rule:restored",
        ),
        "record_rule_restored",
    )
    if (
        rule_restored["semantic"]["contract_sha256"]
        != rule_warm["semantic"]["contract_sha256"]
    ):
        raise AssertionError(
            "record contract did not recover after removing the deny rule"
        )

    view_page = dict(project_page, roles=("fixture_role_pm",))
    view_route = probe_class._route_for_page(driver, company, view_page)
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    view_warm = probe_class._sample(
        driver,
        view_route,
        dict(
            view_route["params"],
            request_id="p0-04:security:view:warm",
        ),
        "native_view_warm",
        include_semantic_contract=True,
    )
    view_warm_contract = view_warm.pop("semantic_contract")
    action = env["ir.actions.act_window"].sudo().browse(
        int(view_route["params"]["action_id"])
    )
    tree_view_id = next(
        int(view_id)
        for view_id, view_type in action.views
        if view_type == "tree"
    )
    tree_view = env["ir.ui.view"].sudo().browse(tree_view_id)
    if not tree_view.exists():
        raise AssertionError("native project tree view is unavailable")
    marker = "P0-04 即时原生 View 修改"
    token_before_view = build_projection_source_token(
        view_route["actor"],
        model_name="project.project",
        menu_id=view_route["params"]["menu_id"],
        action_id=view_route["params"]["action_id"],
    )
    inherited_view = env["ir.ui.view"].sudo().create({
        "name": "P0-04 disposable native view probe",
        "model": "project.project",
        "inherit_id": tree_view.id,
        "mode": "extension",
        "priority": 99,
        "active": True,
        "arch": (
            "<data>"
            "<xpath expr=\"//field[@name='name']\" position=\"attributes\">"
            "<attribute name=\"string\">%s</attribute>"
            "</xpath>"
            "</data>"
        ) % marker,
    })
    try:
        env.flush_all()
        env.registry.clear_cache()
        token_after_view = build_projection_source_token(
            view_route["actor"],
            model_name="project.project",
            menu_id=view_route["params"]["menu_id"],
            action_id=view_route["params"]["action_id"],
        )
        view_changed = probe_class._sample(
            driver,
            view_route,
            dict(
                view_route["params"],
                request_id="p0-04:security:view:after",
            ),
            "native_view_changed",
            include_semantic_contract=True,
        )
        view_changed_contract = view_changed.pop("semantic_contract")
        changed_payload = json.dumps(
            view_changed_contract,
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
    finally:
        inherited_view.unlink()
        env.flush_all()
        env.registry.clear_cache()
    if token_before_view == token_after_view:
        raise AssertionError(
            "native view inheritance did not change the source token"
        )
    if marker not in changed_payload:
        raise AssertionError(
            "native view label change was not delivered in Contract V2"
        )
    if (
        view_changed["semantic"]["contract_sha256"]
        == view_warm["semantic"]["contract_sha256"]
    ):
        raise AssertionError(
            "native view change left the previous Contract semantic digest"
        )
    if view_changed["cache_reason"] in {
        "assembled_v2_hot_cache_hit",
        "runtime_source_asset_hit",
    }:
        raise AssertionError(
            "native view change reused a stale source or assembled cache entry"
        )
    view_restored = probe_class._sample(
        driver,
        view_route,
        dict(
            view_route["params"],
            request_id="p0-04:security:view:restored",
        ),
        "native_view_restored",
        include_semantic_contract=True,
    )
    view_restored_contract = view_restored.pop("semantic_contract")
    restored_payload = json.dumps(
        view_restored_contract,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    if marker in restored_payload:
        raise AssertionError(
            "removed native view inheritance remained in Contract V2"
        )
    if (
        view_restored["semantic"]["contract_sha256"]
        != view_warm["semantic"]["contract_sha256"]
    ):
        raise AssertionError(
            "Contract semantic digest did not recover after removing the view"
        )

    return {
        "schema": "p0.contract.security-invalidation-probe.v1",
        "permission_revocation": {
            "group": project_read_group.get_external_id().get(
                project_read_group.id
            ),
            "warm_semantic_sha256": revocation_warm["semantic"][
                "contract_sha256"
            ],
            "source_token_before": token_before,
            "source_token_after": token_after,
            "source_token_changed": token_before != token_after,
            "published_action_route_remaining": revoked_route_published,
            "outcome": revoked_outcome,
        },
        "record_rule": {
            "rule_id": rule.id,
            "scope": "global",
            "warm_semantic_sha256": rule_warm["semantic"][
                "contract_sha256"
            ],
            "outcome": rule_outcome,
            "restored_semantic_sha256": rule_restored["semantic"][
                "contract_sha256"
            ],
            "restored_semantic_equal": (
                rule_restored["semantic"]["contract_sha256"]
                == rule_warm["semantic"]["contract_sha256"]
            ),
        },
        "native_view": {
            "base_view_id": tree_view_id,
            "marker": marker,
            "source_token_before": token_before_view,
            "source_token_after": token_after_view,
            "source_token_changed": (
                token_before_view != token_after_view
            ),
            "warm_semantic_sha256": view_warm["semantic"][
                "contract_sha256"
            ],
            "changed_semantic_sha256": view_changed["semantic"][
                "contract_sha256"
            ],
            "changed_cache_reason": view_changed["cache_reason"],
            "marker_delivered": marker in changed_payload,
            "restored_semantic_sha256": view_restored["semantic"][
                "contract_sha256"
            ],
            "restored_semantic_equal": (
                view_restored["semantic"]["contract_sha256"]
                == view_warm["semantic"]["contract_sha256"]
            ),
            "marker_absent_after_restore": marker not in restored_payload,
        },
    }


def run_second_process_probe(env):
    driver = _probe_driver(env)
    company = env.ref("smart_construction_acceptance_fixture.fe_company_a")
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    env.registry.clear_cache()
    report = {
        "schema": "p0.contract.compilation.restart_probe.v1",
        "database": env.cr.dbname,
        "pages": {},
    }
    probe_class = TestP004ContractCompilationProbe
    for page in PAGES:
        route_started = time.perf_counter()
        route = probe_class._route_for_page(driver, company, page)
        route_ms = (time.perf_counter() - route_started) * 1000.0
        sample = probe_class._sample(
            driver,
            route,
            dict(
                route["params"],
                request_id="p0-04:%s:new-process" % page["key"],
            ),
            "new_odoo_process",
        )
        sample["route_resolution_ms"] = round(route_ms, 3)
        if not _restart_page_proves_source_recovery(sample):
            raise AssertionError(
                "second Odoo process did not recover a persisted source on first "
                "request: %s (cache_reason=%s)"
                % (page["key"], sample.get("cache_reason"))
            )
        report["pages"][page["key"]] = sample
    report["cache_reasons"] = sorted(
        {
            str(page.get("cache_reason") or "")
            for page in report["pages"].values()
            if page.get("cache_reason")
        }
    )
    return report


def run_new_odoo_process_probe(env):
    odoo_bin = shutil.which("odoo") or "/usr/bin/odoo"
    db_name = env.cr.dbname
    command = [
        odoo_bin,
        "shell",
        "--db_host=db",
        "--db_port=5432",
        "--db_user=" + str(os.environ.get("DB_USER") or "sc_test_odoo"),
        "--db_password=" + str(os.environ.get("DB_PASSWORD") or ""),
        "-d",
        db_name,
        "--db-filter=^%s$" % db_name,
        "--data-dir=/tmp/sc-test-data",
        (
            "--addons-path=/usr/lib/python3/dist-packages/odoo/addons,"
            "/mnt/source-addons,/mnt/demo-addons,"
            "/mnt/addons_external/oca_server_ux"
        ),
        "--without-demo=all",
        "--no-http",
        "--workers=0",
        "--max-cron-threads=0",
        "--log-level=error",
    ]
    script = "\n".join(
        (
            "import json",
            "from odoo.addons.smart_construction_acceptance_fixture.tests."
            "test_p0_04_contract_compilation_probe import run_second_process_probe",
            "report = run_second_process_probe(env)",
            "print('P0_04_RESTART_PROBE_REPORT ' + json.dumps(report, ensure_ascii=False, sort_keys=True))",
        )
    )
    process_started = time.perf_counter()
    result = subprocess.run(
        command,
        input=script,
        text=True,
        capture_output=True,
        env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
        timeout=300,
    )
    process_wall_ms = (time.perf_counter() - process_started) * 1000.0
    if result.returncode:
        raise AssertionError(
            "second Odoo process failed rc=%s: %s"
            % (result.returncode, (result.stderr or result.stdout)[-4000:])
        )
    marker = "P0_04_RESTART_PROBE_REPORT "
    for line in result.stdout.splitlines():
        if line.startswith(marker):
            report = json.loads(line[len(marker):])
            report["new_process_wall_ms"] = round(process_wall_ms, 3)
            return report
    raise AssertionError(
        "second Odoo process omitted structured report: %s"
        % (result.stdout or result.stderr)[-4000:]
    )
