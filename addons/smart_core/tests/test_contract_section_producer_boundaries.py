#!/usr/bin/env python3
"""Ownership guard for Contract V2 section producers.

This is a pure-Python source guard.  It deliberately does not import Odoo or
execute Contract production.  Its purpose is to keep producer ownership
explicit while Contract V2 is progressively split into C1/R1/R2/R3/V1.
"""

from __future__ import annotations

import ast
import builtins
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]

TRACKED_MODULES = {
    "ui_contract_v2": "addons/smart_core/handlers/ui_contract_v2.py",
    "ui_contract_v2_authority": "addons/smart_core/handlers/ui_contract_v2_authority.py",
    "ui_contract_v2_projection": "addons/smart_core/handlers/ui_contract_v2_projection.py",
    "unified_page_contract_v2_assembler": (
        "addons/smart_core/core/unified_page_contract_v2_assembler.py"
    ),
    "unified_page_contract_v2_status": (
        "addons/smart_core/core/unified_page_contract_v2_status.py"
    ),
    "unified_page_contract_v2_runtime_actions": (
        "addons/smart_core/core/unified_page_contract_v2_runtime_actions.py"
    ),
}

SECTION_KEYS = {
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

BOUNDARIES = {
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

COMMON_METHODS = {
    "add",
    "append",
    "clear",
    "collect",
    "copy",
    "difference_update",
    "extend",
    "fromkeys",
    "get",
    "insert",
    "intersection",
    "items",
    "join",
    "keys",
    "lower",
    "match",
    "pop",
    "remove",
    "setdefault",
    "startswith",
    "strip",
    "update",
    "values",
}

BENIGN_CALLS = set(dir(builtins)) | COMMON_METHODS | {
    "deepcopy",
    "monotonic",
}

TYPED_SECTION_PRODUCER_CALLS = {
    "_produce_collection_import_alignment",
}


def boundary_for(section):
    if section == "statusContract":
        return "R1", "R2"
    return next(
        (
            owner
            for owner, sections in BOUNDARIES.items()
            if section in sections
        ),
        "unknown",
    )


def boundary_for_path(path):
    parts = tuple(str(path or "").split("/")) if isinstance(path, str) else tuple(path)
    if not parts or not parts[0]:
        return "unknown"
    if parts[0] == "statusContract":
        if len(parts) > 1 and parts[1] == "buttonStatus":
            return "R2"
        return "R1"
    return boundary_for(parts[0])


def _parameter_names(node):
    return [
        str(argument.arg or "")
        for argument in [
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
        ]
        if str(argument.arg or "")
    ]


def _call_names(node):
    names = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        if isinstance(child.func, ast.Name):
            names.add(child.func.id)
        elif isinstance(child.func, ast.Attribute):
            names.add(child.func.attr)
    return names


def _local_name_calls(node):
    return {
        child.func.id
        for child in ast.walk(node)
        if isinstance(child, ast.Call)
        and isinstance(child.func, ast.Name)
        and child.func.id
    }


def analyze_function(node):
    """Return direct/alias-aware Contract paths and Contract-call facts."""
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
    parameter_names = _parameter_names(node)
    alias_paths = {
        name: (
            {(section,)}
            if section and section != "*"
            else set()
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
            return set(alias_paths.get(expression.id) or ())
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
                    if key in SECTION_KEYS:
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
                            if key in SECTION_KEYS:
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
            elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
                target_name = child.target.id
                value = child.value
            if not target_name or value is None:
                continue
            if isinstance(
                value,
                (ast.Dict, ast.List, ast.Set, ast.Tuple),
            ):
                continue
            if (
                isinstance(value, ast.Call)
                and isinstance(value.func, ast.Name)
                and value.func.id == "deepcopy"
            ):
                continue
            paths = {
                path
                for path in expression_paths(value)
                if path and path[0] in SECTION_KEYS
            }
            existing = set(alias_paths.get(target_name) or ())
            if not paths.issubset(existing):
                alias_paths.setdefault(target_name, set()).update(paths)
                changed = True

    read_paths = set()
    write_paths = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Subscript):
            paths = expression_paths(child)
            if isinstance(child.ctx, ast.Load):
                read_paths.update(paths)
            elif isinstance(child.ctx, (ast.Store, ast.Del)):
                write_paths.update(paths)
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
                read_paths.update(expression_paths(child))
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
                read_paths.update(paths)
                write_paths.update(paths)

    valid_reads = {
        "/".join(path)
        for path in read_paths
        if path and path[0] in SECTION_KEYS
    }
    valid_writes = {
        "/".join(path)
        for path in write_paths
        if path and path[0] in SECTION_KEYS
    }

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
    scalar_suffixes = ("_id", "_key", "_mode", "_name", "_type", "_xmlid")
    contract_names = {
        name
        for name in parameter_names
        if any(token in name.lower() for token in contract_tokens)
        and not name.lower().endswith(scalar_suffixes)
    }
    contract_names.update({
        name
        for name, paths in alias_paths.items()
        if any(path and path[0] in SECTION_KEYS for path in paths)
    })
    contract_passing_calls = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        call_name = (
            child.func.id
            if isinstance(child.func, ast.Name)
            else child.func.attr
            if isinstance(child.func, ast.Attribute)
            else ""
        )
        if not call_name or call_name in BENIGN_CALLS:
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
        if passed_names & contract_names:
            contract_passing_calls.add(call_name)
    return {
        "read_paths": sorted(valid_reads),
        "write_paths": sorted(valid_writes),
        "called_names": _call_names(node),
        "local_name_calls": _local_name_calls(node),
        "contract_names": sorted(contract_names),
        "contract_passing_calls": sorted(contract_passing_calls),
    }


def build_module_closure(nodes):
    direct = {
        name: analyze_function(node)
        for name, node in nodes.items()
    }
    memo = {}
    visiting = set()

    def resolve(name):
        if name in memo:
            return memo[name]
        if name in visiting:
            return {
                "read_paths": set(),
                "write_paths": set(),
                "chain": [name],
                "cycle": True,
                "contract_passing_unresolved_calls": set(),
                "non_contract_unresolved_calls": set(),
            }
        visiting.add(name)
        data = direct[name]
        node = nodes[name]
        read_paths = set(data["read_paths"])
        write_paths = set(data["write_paths"])
        called = set(data["called_names"])
        local_calls = set(data["local_name_calls"])
        nested_functions = {
            child.name
            for child in ast.walk(node)
            if child is not node
            and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        resolved_local_names = local_calls & (set(nodes) | nested_functions)
        chain = []
        contract_unresolved = set()
        for called_name in sorted(local_calls & set(nodes)):
            child = resolve(called_name)
            read_paths.update(child["read_paths"])
            write_paths.update(child["write_paths"])
            chain.extend(child["chain"])
            contract_unresolved.update(
                child["contract_passing_unresolved_calls"]
            )
        name_calls = {
            child.func.id
            for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Name)
        }
        attribute_calls = {
            child.func.attr
            for child in ast.walk(node)
            if isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
        }
        unresolved_names = name_calls - resolved_local_names - BENIGN_CALLS
        unresolved_attributes = attribute_calls - COMMON_METHODS
        unresolved = (
            unresolved_names | unresolved_attributes
        ) - TYPED_SECTION_PRODUCER_CALLS
        contract_unresolved.update(
            set(data["contract_passing_calls"]) & unresolved
        )
        result = {
            "read_paths": read_paths,
            "write_paths": write_paths,
            "chain": list(dict.fromkeys([name, *chain])),
            "cycle": False,
            "unresolved_calls": sorted(unresolved),
            "contract_passing_unresolved_calls": sorted(contract_unresolved),
            "non_contract_unresolved_calls": sorted(
                unresolved - contract_unresolved
            ),
        }
        visiting.remove(name)
        memo[name] = result
        return result

    return direct, {
        name: resolve(name)
        for name in nodes
    }


def classify_paths(write_paths, contract_unresolved):
    boundaries = sorted({
        boundary_for_path(path) for path in write_paths
    })
    if len(boundaries) > 1:
        classification = "path_mixed_boundary_write"
    elif write_paths and contract_unresolved:
        classification = "path_indirect_write_unresolved"
    elif write_paths:
        classification = "path_clear_%s_write" % boundaries[0]
    elif contract_unresolved:
        classification = "path_contract_passing_unresolved"
    else:
        classification = "path_no_boundary_write"
    return boundaries, classification


def analyze_source(source):
    node = ast.parse(source).body[0]
    direct = analyze_function(node)
    boundaries, classification = classify_paths(
        direct["write_paths"],
        sorted(
            set(direct["contract_passing_calls"])
            & set(direct["called_names"])
        ),
    )
    return {
        **direct,
        "boundaries": boundaries,
        "classification": classification,
    }


def validate_ownership(
    source,
    owner,
    *,
    allowed_calls=None,
    forbid_contract_parameter=False,
):
    node = ast.parse(source).body[0]
    analysis = analyze_function(node)
    boundaries = sorted({
        boundary_for_path(path) for path in analysis["write_paths"]
    })
    allowed_boundaries = {
        "C1": {"C1"},
        "R1": {"R1"},
        "R2": {"R2"},
        "R3": {"R3"},
        "O1": set(),
        "V1": set(),
        "EXT": set(),
    }[owner]
    called = analysis["local_name_calls"]
    call_scope_ok = (
        allowed_calls is None
        or called.issubset(set(allowed_calls))
    )
    parameters = _parameter_names(node)
    parameter_scope_ok = not (
        forbid_contract_parameter
        and any("contract" in name.lower() for name in parameters)
    )
    return {
        "write_paths": analysis["write_paths"],
        "boundaries": boundaries,
        "called": sorted(called),
        "accepted": (
            set(boundaries).issubset(allowed_boundaries)
            and call_scope_ok
            and parameter_scope_ok
        ),
    }


def repository_audit():
    rows = {}
    function_count = 0
    for module_name, relative_path in sorted(TRACKED_MODULES.items()):
        path = REPO_ROOT / relative_path
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        nodes = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        function_count += len(nodes)
        direct, closures = build_module_closure(nodes)
        for name in sorted(nodes):
            closure = closures[name]
            boundaries, classification = classify_paths(
                closure["write_paths"],
                closure["contract_passing_unresolved_calls"],
            )
            qualified = "%s.%s" % (module_name, name)
            rows[qualified] = {
                "module": module_name,
                "function": name,
                "direct": direct[name],
                "transitive": closure,
                "write_boundaries": boundaries,
                "classification": classification,
            }
    keys = set(rows)
    observed = sorted(RUNTIME_OBSERVED_FUNCTIONS & keys)
    not_observed = sorted(keys - set(observed))
    return {
        "function_count": function_count,
        "rows": rows,
        "runtime_observed_functions": observed,
        "runtime_observed_count": len(observed),
        "not_observed_functions": not_observed,
        "not_observed_count": len(not_observed),
        "path_mixed": sorted(
            key
            for key, row in rows.items()
            if row["classification"] == "path_mixed_boundary_write"
        ),
        "writers": sorted(
            key
            for key, row in rows.items()
            if row["transitive"]["write_paths"]
        ),
        "contract_passing_unresolved": sorted(
            key
            for key, row in rows.items()
            if row["classification"] == "path_contract_passing_unresolved"
        ),
    }


# S0 baseline: populated from the complete static scan rather than the
# single-page runtime trace.  Changes require an intentional boundary update.
REGISTERED_PATH_MIXED = {
    "ui_contract_v2_projection.normalize_final_layout_contract",
    "ui_contract_v2_projection.project_v2_source_policies",
    "unified_page_contract_v2_assembler._assemble_native_form_projection",
    "unified_page_contract_v2_assembler._assemble_ui_contract",
    "unified_page_contract_v2_assembler._assemble_unified_page_contract_v2",
    "unified_page_contract_v2_assembler._ensure_native_surface_policies",
    "unified_page_contract_v2_assembler._project_native_view_widget_payloads",
    "unified_page_contract_v2_assembler.assemble_unified_page_contract_v2",
    "unified_page_contract_v2_assembler.hydrate_final_action_modifier_status",
    "unified_page_contract_v2_assembler.hydrate_final_layout_modifier_status",
    "ui_contract_v2_authority.project_runtime_contract_state",
}

REGISTERED_WRITERS = {
    "ui_contract_v2_authority.apply_form_record_save_authority",
    "ui_contract_v2_authority.project_runtime_contract_state",
    "ui_contract_v2_authority.project_runtime_print_actions",
    "ui_contract_v2_authority.project_runtime_saved_search",
    "ui_contract_v2_projection._resolve_form_draft_facts",
    "ui_contract_v2_projection.apply_create_initialization",
    "ui_contract_v2_projection._apply_action_source_policy",
    "ui_contract_v2_projection.apply_field_policies_to_v2_status",
    "ui_contract_v2_projection._apply_layout_list_profile_source_policy",
    "ui_contract_v2_projection._apply_list_widget_status_projection",
    "ui_contract_v2_projection.ensure_native_layout_widget_status_visible",
    "ui_contract_v2_projection.evaluate_form_draft_status",
    "ui_contract_v2_projection.normalize_component_registry_entries",
    "ui_contract_v2_projection.normalize_final_layout_contract",
    "ui_contract_v2_projection.normalize_layout_hints_entries",
    "ui_contract_v2_projection.normalize_post_projected_container_tree",
    "ui_contract_v2_projection.project_onchange_widget_status",
    "ui_contract_v2_projection.project_v2_collaboration_policies",
    "ui_contract_v2_projection.project_v2_source_policies",
    "ui_contract_v2_projection.resolve_form_draft_facts",
    "ui_contract_v2_projection.set_v2_container_tree",
    "ui_contract_v2_projection.set_v2_data_meta",
    "ui_contract_v2_projection.set_v2_widget_status",
    "ui_contract_v2_projection.sync_v2_list_widget_status_from_profile",
    "unified_page_contract_v2_assembler._append_action_schema",
    "unified_page_contract_v2_assembler._append_actions",
    "unified_page_contract_v2_assembler._append_collection_create_entry_action",
    "unified_page_contract_v2_assembler._append_registered_kanban_row_action",
    "unified_page_contract_v2_assembler._append_standard_form_save_action",
    "unified_page_contract_v2_assembler._append_ui_contract_actions",
    "unified_page_contract_v2_assembler._append_ui_contract_row_actions",
    "unified_page_contract_v2_assembler._append_ui_contract_tree_header_actions",
    "unified_page_contract_v2_assembler._apply_appended_actions",
    "unified_page_contract_v2_assembler._apply_collection_action_policy",
    "unified_page_contract_v2_assembler._apply_collection_import_alignment",
    "unified_page_contract_v2_assembler._apply_collection_layout_policy",
    "unified_page_contract_v2_assembler._apply_collection_visual_profiles",
    "unified_page_contract_v2_assembler._apply_computed_action_button_statuses",
    "unified_page_contract_v2_assembler._apply_collection_create_entry_action",
    "unified_page_contract_v2_assembler._apply_collaboration_runtime_contract",
    "unified_page_contract_v2_assembler._apply_action_contract_result",
    "unified_page_contract_v2_assembler._apply_data_search_contract",
    "unified_page_contract_v2_assembler._apply_data_meta_source_projection",
    "unified_page_contract_v2_assembler._apply_data_runtime_projection",
    "unified_page_contract_v2_assembler._apply_final_action_modifier_state",
    "unified_page_contract_v2_assembler._apply_form_persistence_reconciliation",
    "unified_page_contract_v2_assembler._apply_final_layout_dsl",
    "unified_page_contract_v2_assembler._apply_global_status_projection",
    "unified_page_contract_v2_assembler._apply_native_widget_payload_layout",
    "unified_page_contract_v2_assembler._apply_native_widget_payload_status",
    "unified_page_contract_v2_assembler._apply_native_action_contract_core",
    "unified_page_contract_v2_assembler._apply_onchange_action_rules",
    "unified_page_contract_v2_assembler._apply_page_composition_contract",
    "unified_page_contract_v2_assembler._apply_scene_envelope",
    "unified_page_contract_v2_assembler._apply_runtime_contract_metadata",
    "unified_page_contract_v2_assembler._apply_standard_form_save_action",
    "unified_page_contract_v2_assembler._apply_ui_carried_core_status",
    "unified_page_contract_v2_assembler._apply_upgraded_contract_layout",
    "unified_page_contract_v2_assembler._assemble_native_form_projection",
    "unified_page_contract_v2_assembler._assemble_page_orchestration",
    "unified_page_contract_v2_assembler._assemble_scene_contract",
    "unified_page_contract_v2_assembler._assemble_ui_contract",
    "unified_page_contract_v2_assembler._assemble_unified_page_contract_v2",
    "unified_page_contract_v2_assembler._bind_native_occurrence_identities",
    "unified_page_contract_v2_assembler._enforce_action_authorization_visibility",
    "unified_page_contract_v2_assembler._enforce_single_effective_primary_action",
    "unified_page_contract_v2_assembler._ensure_native_surface_policies",
    "unified_page_contract_v2_assembler._evaluate_native_occurrence_identities",
    "unified_page_contract_v2_assembler._finalize_layout_dsl",
    "unified_page_contract_v2_assembler._inject_collaboration_runtime_contract",
    "unified_page_contract_v2_assembler._merge_action_rules_by_backend_identity",
    "unified_page_contract_v2_assembler._page_composition_contract",
    "unified_page_contract_v2_assembler._project_native_view_widget_payloads",
    "unified_page_contract_v2_assembler._produce_merged_action_rules",
    "unified_page_contract_v2_assembler.align_collection_import_with_effective_create",
    "unified_page_contract_v2_assembler.assemble_unified_page_contract_v2",
    "unified_page_contract_v2_assembler.hydrate_final_action_modifier_status",
    "unified_page_contract_v2_assembler.hydrate_final_layout_modifier_status",
    "unified_page_contract_v2_assembler.project_print_actions",
    "unified_page_contract_v2_assembler.project_runtime_business_actions",
    "unified_page_contract_v2_assembler.rebind_native_occurrence_identities",
    "unified_page_contract_v2_assembler.reconcile_form_persistence_action",
}

REGISTERED_CONTRACT_UNRESOLVED = {
    "ui_contract_v2_authority._published_version_ref",
    "ui_contract_v2_authority.seal_runtime_contract",
    "ui_contract_v2_projection._native_cleared_relation_predicates",
}

REGISTERED_FUNCTION_COUNT = 359

RUNTIME_OBSERVED_FUNCTIONS = set("""
ui_contract_v2._digest_pair ui_contract_v2._is_sha256_hex ui_contract_v2._merge_route_default_context
ui_contract_v2._safe_eval_action_value ui_contract_v2._surface_text ui_contract_v2.sealed_semantic_digests
ui_contract_v2_authority._default_delivery_sink ui_contract_v2_authority._delivered_view_type
ui_contract_v2_authority._external_id ui_contract_v2_authority._find_scene_declaration
ui_contract_v2_authority._log_observation ui_contract_v2_authority._native_target_payload
ui_contract_v2_authority._positive_int ui_contract_v2_authority._published_version_ref
ui_contract_v2_authority._scene_context ui_contract_v2_authority._scene_envelope
ui_contract_v2_authority._scene_target_action_id ui_contract_v2_authority._scene_target_menu_id
ui_contract_v2_authority.apply_form_record_save_authority ui_contract_v2_authority.emit_delivery_observation
ui_contract_v2_authority.native_relation_scene_key ui_contract_v2_authority.project_action_group_entitlements
ui_contract_v2_authority.published_relation_create_scene_key
ui_contract_v2_authority.resolve_scene_delivery_envelope ui_contract_v2_authority.resolve_scene_native_request
ui_contract_v2_authority.resolve_trace_id ui_contract_v2_authority.scene_native_target_admitted
ui_contract_v2_authority.seal_runtime_contract ui_contract_v2_projection._declared_node_classes
ui_contract_v2_projection._layout_span_value ui_contract_v2_projection._node_type
ui_contract_v2_projection._stable_container_id ui_contract_v2_projection.apply_field_policies_to_v2_status
ui_contract_v2_projection.declared_layout_columns ui_contract_v2_projection.declared_presentation_tokens
ui_contract_v2_projection.descendant_field_column_span
ui_contract_v2_projection.ensure_native_layout_widget_status_visible
ui_contract_v2_projection.normalize_component_registry_entries
ui_contract_v2_projection.normalize_final_layout_contract
ui_contract_v2_projection.normalize_layout_hints_entries
ui_contract_v2_projection.normalize_post_projected_container_tree
ui_contract_v2_projection.project_v2_collaboration_policies
ui_contract_v2_projection.project_v2_source_policies ui_contract_v2_projection.set_v2_container_tree
ui_contract_v2_projection.set_v2_widget_status
ui_contract_v2_projection.sync_v2_list_widget_status_from_profile
unified_page_contract_v2_assembler._action_backend_identity
unified_page_contract_v2_assembler._action_invisible_constraint
unified_page_contract_v2_assembler._action_permission_clause
unified_page_contract_v2_assembler._action_presentation_priority
unified_page_contract_v2_assembler._align_search_contract_order
unified_page_contract_v2_assembler._append_actions
unified_page_contract_v2_assembler._append_collection_create_entry_action
unified_page_contract_v2_assembler._append_registered_kanban_row_action
unified_page_contract_v2_assembler._append_standard_form_save_action
unified_page_contract_v2_assembler._append_ui_contract_actions
unified_page_contract_v2_assembler._append_ui_contract_row_actions
unified_page_contract_v2_assembler._append_ui_contract_tree_header_actions
unified_page_contract_v2_assembler._assemble_ui_contract
unified_page_contract_v2_assembler._assemble_unified_page_contract_v2
unified_page_contract_v2_assembler._assert_no_frontend_implementation_identity
unified_page_contract_v2_assembler._base_contract
unified_page_contract_v2_assembler._bind_declared_action_input_contract
unified_page_contract_v2_assembler._bind_native_layout_action_references
unified_page_contract_v2_assembler._bind_native_occurrence_identities
unified_page_contract_v2_assembler._canonical_search_native_identity
unified_page_contract_v2_assembler._complete_native_action_execution_targets
unified_page_contract_v2_assembler._complete_native_list_primary_field
unified_page_contract_v2_assembler._complete_native_row_record_entry
unified_page_contract_v2_assembler._context_literal
unified_page_contract_v2_assembler._context_literal_is_projected
unified_page_contract_v2_assembler._contextual_modifier_true
unified_page_contract_v2_assembler._data_source_authority
unified_page_contract_v2_assembler._declared_action_input_contract
unified_page_contract_v2_assembler._declared_container_zone
unified_page_contract_v2_assembler._decorate_button_display_labels
unified_page_contract_v2_assembler._default_native_row_open
unified_page_contract_v2_assembler._demote_native_inherited_actions_to_overflow
unified_page_contract_v2_assembler._dict unified_page_contract_v2_assembler._effective_collection_view_order
unified_page_contract_v2_assembler._enforce_action_authorization_visibility
unified_page_contract_v2_assembler._enforce_single_effective_primary_action
unified_page_contract_v2_assembler._ensure_native_surface_policies
unified_page_contract_v2_assembler._extension_scene_maps
unified_page_contract_v2_assembler._extract_source_payload
unified_page_contract_v2_assembler._field_modifier_constraint unified_page_contract_v2_assembler._field_rows
unified_page_contract_v2_assembler._field_status unified_page_contract_v2_assembler._field_widget
unified_page_contract_v2_assembler._finalize_layout_dsl
unified_page_contract_v2_assembler._governed_platform_action_group_rows
unified_page_contract_v2_assembler._has_action_constraint_value
unified_page_contract_v2_assembler._has_visible_submission_readiness_body_field
unified_page_contract_v2_assembler._inject_collaboration_runtime_contract
unified_page_contract_v2_assembler._list
unified_page_contract_v2_assembler._merge_action_rules_by_backend_identity
unified_page_contract_v2_assembler._merge_declared_action_inputs
unified_page_contract_v2_assembler._metadata_projection_source_authority
unified_page_contract_v2_assembler._modifier_true
unified_page_contract_v2_assembler._native_delegate_scene_key
unified_page_contract_v2_assembler._native_view_identity_for
unified_page_contract_v2_assembler._normalize_intake_autosave_policy
unified_page_contract_v2_assembler._page_composition_contract
unified_page_contract_v2_assembler._page_composition_field_codes
unified_page_contract_v2_assembler._page_composition_widget_field_codes
unified_page_contract_v2_assembler._positive_int
unified_page_contract_v2_assembler._project_default_relation_values
unified_page_contract_v2_assembler._project_native_view_widget_payloads
unified_page_contract_v2_assembler._record_data_fields
unified_page_contract_v2_assembler._resolve_native_action_scene_key
unified_page_contract_v2_assembler._resolve_source_type
unified_page_contract_v2_assembler._row_declared_action_semantics
unified_page_contract_v2_assembler._row_open_view_available unified_page_contract_v2_assembler._stable_id
unified_page_contract_v2_assembler._strict_field_descriptor unified_page_contract_v2_assembler._text
unified_page_contract_v2_assembler._tighten_relation_entry_authority
unified_page_contract_v2_assembler._ui_contract_data_source
unified_page_contract_v2_assembler._ui_contract_page_auth
unified_page_contract_v2_assembler._ui_contract_permission_rights
unified_page_contract_v2_assembler._ui_data_source_extra_params
unified_page_contract_v2_assembler._ui_search_contract unified_page_contract_v2_assembler._ui_source_context
unified_page_contract_v2_assembler._upgrade_contract_v2_field_descriptors
unified_page_contract_v2_assembler._validate_action_view_scope
unified_page_contract_v2_assembler._view_column_schema_by_name
unified_page_contract_v2_assembler._view_field_names unified_page_contract_v2_assembler._walk_native_nodes
unified_page_contract_v2_assembler.align_collection_import_with_effective_create
unified_page_contract_v2_assembler.assemble_unified_page_contract_v2
unified_page_contract_v2_assembler.declare_container_columns
unified_page_contract_v2_assembler.declared_action_semantics
unified_page_contract_v2_assembler.declared_container_columns
unified_page_contract_v2_assembler.hydrate_final_action_modifier_status
unified_page_contract_v2_assembler.hydrate_final_layout_modifier_status
unified_page_contract_v2_assembler.project_print_actions
unified_page_contract_v2_assembler.project_runtime_business_actions
unified_page_contract_v2_assembler.rebind_native_occurrence_identities
unified_page_contract_v2_assembler.reconcile_form_persistence_action
unified_page_contract_v2_assembler.requested_view_renderer_supported
unified_page_contract_v2_assembler.requested_view_type_matches
unified_page_contract_v2_assembler.source_authority_contract
""".split())


class TestContractSectionProducerBoundaries(unittest.TestCase):
    def test_orchestrators_only_call_explicit_stage_boundaries(self):
        audit = repository_audit()
        cases = {
            "unified_page_contract_v2_assembler._assemble_ui_contract": (
                lambda name: name.startswith("_apply_")
            ),
            "unified_page_contract_v2_assembler._assemble_unified_page_contract_v2": (
                lambda name: (
                    name.startswith(("_apply_", "_produce_", "_evaluate_"))
                    or name in {
                        "_assemble_ui_contract",
                        "_assemble_native_form_projection",
                        "_assemble_page_orchestration",
                        "_assemble_scene_contract",
                        "_assemble_unknown",
                    }
                )
            ),
            "unified_page_contract_v2_assembler.assemble_unified_page_contract_v2": (
                lambda name: name == "_assemble_unified_page_contract_v2"
            ),
        }
        for qualified, allowed in cases.items():
            with self.subTest(orchestrator=qualified):
                row = audit["rows"][qualified]
                self.assertEqual(row["direct"]["write_paths"], [])
                mutable_calls = {
                    name
                    for name in row["direct"]["local_name_calls"]
                    if audit["rows"].get(
                        f"unified_page_contract_v2_assembler.{name}",
                        {},
                    ).get("transitive", {}).get("write_paths")
                }
                self.assertTrue(
                    all(allowed(name) for name in mutable_calls),
                    mutable_calls,
                )

    def test_clear_boundaries_pass(self):
        cases = {
            "C1": (
                "def c1(contract):\n"
                "    contract[\"layoutContract\"][\"listProfile\"] = {}\n"
            ),
            "R1": (
                "def r1(contract):\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
            ),
            "R2": (
                "def r2(contract):\n"
                "    contract[\"actionContract\"][\"actionRuleList\"] = []\n"
                "    contract[\"statusContract\"][\"buttonStatus\"] = []\n"
            ),
            "R3": (
                "def r3(contract):\n"
                "    contract[\"dataContract\"][\"dataSource\"] = {}\n"
                "    contract[\"searchContract\"][\"defaults\"] = {}\n"
                "    contract[\"sceneEnvelope\"] = {}\n"
            ),
        }
        for owner, source in cases.items():
            with self.subTest(owner=owner):
                result = validate_ownership(source, owner)
                self.assertTrue(result["accepted"], result)

    def test_mixed_section_writes_fail_closed(self):
        cases = {
            "C1": (
                "def mixed(contract):\n"
                "    contract[\"layoutContract\"] = {}\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
            ),
            "R1": (
                "def mixed(contract):\n"
                "    contract[\"statusContract\"][\"buttonStatus\"] = []\n"
            ),
            "R2": (
                "def mixed(contract):\n"
                "    contract[\"statusContract\"][\"widgetStatus\"] = []\n"
            ),
        }
        for owner, source in cases.items():
            with self.subTest(owner=owner):
                self.assertFalse(validate_ownership(source, owner)["accepted"])

    def test_contract_alias_and_mutable_method_write_is_detected(self):
        result = analyze_source(
            "def mutate(contract):\n"
            "    status = contract.get(\"statusContract\")\n"
            "    rows = status.get(\"widgetStatus\")\n"
            "    rows.append({})\n"
        )
        self.assertEqual(result["write_paths"], ["statusContract/widgetStatus"])
        self.assertEqual(result["boundaries"], ["R1"])

    def test_unknown_contract_helper_is_unresolved(self):
        result = analyze_source(
            "def entry(contract, external):\n"
            "    external(contract)\n"
        )
        self.assertIn("external", result["contract_passing_calls"])

    def test_o1_direct_section_write_is_rejected(self):
        result = validate_ownership(
            "def orchestrate(contract):\n"
            "    contract[\"layoutContract\"] = {}\n",
            "O1",
        )
        self.assertFalse(result["accepted"], result)

    def test_v1_business_section_write_is_rejected(self):
        accepted = validate_ownership(
            "def validate(contract):\n"
            "    value = contract[\"statusContract\"]\n"
            "    contract[\"meta\"] = {}\n"
            "    return value\n",
            "V1",
        )
        rejected = validate_ownership(
            "def validate(contract):\n"
            "    contract[\"layoutContract\"] = {}\n",
            "V1",
        )
        self.assertTrue(accepted["accepted"], accepted)
        self.assertFalse(rejected["accepted"], rejected)

    def test_widget_extension_contract_is_read_only(self):
        accepted = validate_ownership(
            "def extension(request):\n"
            "    return {\"widgets\": {}}\n",
            "EXT",
            forbid_contract_parameter=True,
        )
        rejected = validate_ownership(
            "def extension(contract):\n"
            "    contract[\"layoutContract\"] = {}\n",
            "EXT",
            forbid_contract_parameter=True,
        )
        self.assertTrue(accepted["accepted"], accepted)
        self.assertFalse(rejected["accepted"], rejected)

    def test_typed_section_producers_return_section_results(self):
        expected = {
            (
                "ui_contract_v2_projection",
                "_produce_normalized_component_registry",
            ): (
                "C1",
                ("layoutContract",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_normalized_layout_hints",
            ): (
                "C1",
                ("layoutContract/layoutHints",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_v2_container_tree",
            ): (
                "C1",
                ("layoutContract/containerTree",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_v2_widget_status",
            ): (
                "R1",
                ("statusContract/widgetStatus",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_normalized_projected_container_tree",
            ): (
                "C1",
                ("layoutContract/containerTree",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_reconciled_container_status",
            ): (
                "R1",
                ("statusContract/containerStatus",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_layout_list_profile_source_policy",
            ): (
                "C1",
                ("layoutContract/listProfile",),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_action_source_policy",
            ): (
                "R2",
                (
                    "actionContract/deletePolicy",
                    "actionContract/surfacePolicies",
                ),
            ),
            (
                "ui_contract_v2_projection",
                "_produce_list_widget_status_from_profile",
            ): (
                "R1",
                ("statusContract/widgetStatus",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_final_layout_dsl",
            ): (
                "C1",
                ("layoutContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_page_composition_contract",
            ): (
                "C1",
                ("fieldOwnership", "pageComposition"),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_action_authorization_visibility",
            ): (
                "R2",
                ("statusContract/buttonStatus",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_final_layout_modifier_status",
            ): (
                "R1",
                (
                    "statusContract/containerStatus",
                    "statusContract/widgetStatus",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collection_import_alignment",
            ): (
                "R2",
                ("actionContract/surfacePolicies",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_complete_native_list_primary_field",
            ): (
                "C1",
                ("layoutContract/listProfile",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collection_layout_policy",
            ): (
                "C1",
                ("layoutContract/listProfile",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collection_action_policy",
            ): (
                "R2",
                ("actionContract/surfacePolicies",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_evaluate_final_action_modifier_state",
            ): (
                "R2",
                (
                    "actionContract/actionRuleList",
                    "statusContract/buttonStatus",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_search_contract",
            ): (
                "R3",
                ("searchContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_data_search_contract",
            ): (
                "R3",
                (
                    "dataContract/dataSource/primary",
                    "searchContract",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_align_search_contract_order",
            ): (
                "R3",
                ("searchContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_scene_envelope",
            ): (
                "R3",
                ("sceneEnvelope",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_widget_payload_layout",
            ): (
                "C1",
                ("layoutContract/containerTree/widgets",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_widget_payload_status",
            ): (
                "R1",
                ("statusContract/containerStatus",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_upgraded_contract_layout",
            ): (
                "C1",
                ("layoutContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collaboration_runtime_contract",
            ): (
                "C1",
                ("runtimeContract/collaboration",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_runtime_contract_metadata",
            ): (
                "C1",
                (
                    "runtimeContract/interactionMode",
                    "runtimeContract/actionTarget",
                    "runtimeContract/recordVersionPolicy",
                    "runtimeContract/governance/form_governance",
                    "formStructureContract",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_global_status_projection",
            ): (
                "R1",
                (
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
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_data_meta_source_projection",
            ): (
                "R3",
                (
                    "dataContract/dataMeta/fieldCount",
                    "dataContract/dataMeta/recordIdentity",
                    "dataContract/dataMeta/businessOperationProfile",
                    "dataContract/dataMeta/visibleFields",
                    "dataContract/dataMeta/fieldGroups",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_page_auth_projection",
            ): (
                "R1",
                ("statusContract/globalStatus/pageAuth",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_data_runtime_projection",
            ): (
                "R3",
                (
                    "dataContract/dataMeta/sourceContext",
                    "dataContract/mainData",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collection_visual_profiles",
            ): (
                "C1",
                (
                    "layoutContract/listProfile",
                    "layoutContract/activityProfile",
                    "layoutContract/calendarProfile",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_analysis_hierarchy_profiles",
            ): (
                "C1",
                (
                    "layoutContract/pivotProfile",
                    "layoutContract/graphProfile",
                    "layoutContract/listProfile/hierarchyProfile",
                    "layoutContract/listProfile/collection_presentation",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_action_contract_core",
            ): (
                "C1",
                ("nativeActionContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_form_intake_runtime",
            ): (
                "C1",
                ("runtimeContract/intakeAutosave",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_onchange_action_rules",
            ): (
                "R2",
                (
                    "actionContract/actionRuleList",
                    "actionContract/dependencyGraph",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_button_display_labels",
            ): (
                "C1",
                ("layoutContract/containerTree",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_occurrence_layout",
            ): (
                "C1",
                ("layoutContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_occurrence_actions",
            ): (
                "R2",
                ("actionContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_action_execution_targets",
            ): (
                "R2",
                ("actionContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_layout_action_references",
            ): (
                "C1",
                ("layoutContract/containerTree",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_merged_action_rules",
            ): (
                "R2",
                (
                    "actionContract",
                    "statusContract/buttonStatus",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_native_inherited_action_demotion",
            ): (
                "R2",
                ("actionContract",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_form_persistence_reconciliation",
            ): (
                "R2",
                (
                    "actionContract/actionRuleList",
                    "actionContract/dependencyGraph",
                    "statusContract/buttonStatus",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_appended_actions",
            ): (
                "R2",
                (
                    "actionContract/actionRuleList",
                    "actionContract/dependencyGraph",
                    "statusContract/buttonStatus",
                ),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_collection_create_entry_action",
            ): (
                "R2",
                ("actionContract/actionRuleList",),
            ),
            (
                "unified_page_contract_v2_assembler",
                "_produce_standard_form_save_action",
            ): (
                "R2",
                (
                    "actionContract/actionRuleList",
                    "actionContract/dependencyGraph",
                    "statusContract/buttonStatus",
                ),
            ),
        }
        wrappers = {
            "normalize_component_registry_entries",
            "normalize_layout_hints_entries",
            "set_v2_container_tree",
            "set_v2_widget_status",
        }
        modules = {
            module_name: ast.parse(
                (REPO_ROOT / relative_path).read_text(encoding="utf-8"),
                filename=str(REPO_ROOT / relative_path),
            )
            for module_name, relative_path in TRACKED_MODULES.items()
        }
        audit = repository_audit()
        for (module_name, name), (owner, section_paths) in expected.items():
            with self.subTest(module=module_name, producer=name):
                nodes = {
                    node.name: node
                    for node in modules[module_name].body
                    if isinstance(node, ast.FunctionDef)
                }
                result = analyze_function(nodes[name])
                self.assertEqual(result["write_paths"], [])
                return_nodes = [
                    child.value
                    for child in ast.walk(nodes[name])
                    if isinstance(child, ast.Return)
                    and isinstance(child.value, ast.Dict)
                ]
                self.assertEqual(len(return_nodes), 1)
                values = {
                    ast.literal_eval(key): ast.literal_eval(value)
                    for key, value in zip(
                        return_nodes[0].keys,
                        return_nodes[0].values,
                    )
                    if isinstance(key, ast.Constant)
                    and isinstance(value, (ast.Constant, ast.Tuple))
                }
                self.assertEqual(values["owner"], owner)
                self.assertEqual(values["paths"], section_paths)
        for wrapper in wrappers:
            with self.subTest(wrapper=wrapper):
                qualified = (
                    "ui_contract_v2_projection.%s" % wrapper
                )
                self.assertIn(qualified, REGISTERED_WRITERS)
                self.assertTrue(
                    audit["rows"][qualified]["transitive"]["write_paths"]
                )

    def test_repository_baseline_has_no_unregistered_writer(self):
        audit = repository_audit()
        actual_mixed = set(audit["path_mixed"])
        actual_writers = set(audit["writers"])
        actual_contract_unresolved = set(
            audit["contract_passing_unresolved"]
        )
        self.assertEqual(
            audit["function_count"],
            REGISTERED_FUNCTION_COUNT,
        )
        self.assertEqual(
            set(audit["runtime_observed_functions"]),
            RUNTIME_OBSERVED_FUNCTIONS,
            "runtime-observed static baseline changed",
        )
        self.assertEqual(
            audit["not_observed_count"],
            REGISTERED_FUNCTION_COUNT - len(RUNTIME_OBSERVED_FUNCTIONS),
        )
        self.assertEqual(
            actual_mixed,
            REGISTERED_PATH_MIXED,
            "unregistered path-mixed producers: %s"
            % sorted(actual_mixed - REGISTERED_PATH_MIXED),
        )
        self.assertEqual(
            actual_writers,
            REGISTERED_WRITERS,
            "unregistered Contract section writers: %s"
            % sorted(actual_writers - REGISTERED_WRITERS),
        )
        self.assertEqual(
            actual_contract_unresolved,
            REGISTERED_CONTRACT_UNRESOLVED,
            "unregistered Contract-passing unresolved functions: %s"
            % sorted(
                actual_contract_unresolved
                - REGISTERED_CONTRACT_UNRESOLVED
            ),
        )


if __name__ == "__main__":
    unittest.main()
