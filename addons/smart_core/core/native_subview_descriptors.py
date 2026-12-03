"""Project embedded field facts in their own model and occurrence scope."""
from copy import deepcopy
from dataclasses import dataclass

from .form_configuration_compiler import NativeCapabilityGap
try:
    from ..utils.native_field_descriptor import project_declared_field_temporal
except ImportError:  # pragma: no cover - standalone core tests import ``core``
    from utils.native_field_descriptor import project_declared_field_temporal

@dataclass(frozen=True)
class DeferredNativeContext:
    expression: dict


CONTAINERS = ("children", "pages", "tabs", "nodes", "items", "layout")


def project_native_descriptor(metadata):
    """Keep type-derived field semantics when rebuilding actor metadata."""
    descriptor = deepcopy(metadata)
    temporal = project_declared_field_temporal(
        descriptor.get("type") or descriptor.get("field_type") or descriptor.get("ttype")
    )
    if temporal:
        descriptor["temporal"] = temporal
    else:
        descriptor.pop("temporal", None)
    return descriptor


def owner_field_nodes(value):
    """Walk one model's layout, stopping at each field's child-view boundary."""
    if isinstance(value, list):
        for row in value:
            yield from owner_field_nodes(row)
    elif isinstance(value, dict):
        kind = str(value.get("type") or value.get("kind") or "").lower()
        if kind == "field" or value.get("fieldInfo") or value.get("field_info"):
            yield value
            return
        for key in CONTAINERS:
            yield from owner_field_nodes(value.get(key))


def embedded_field_names(subview):
    names = set()
    tree = subview.get("tree") or subview.get("list") or {}
    for key in ("columns", "columns_schema", "column_occurrences"):
        for row in tree.get(key) or []:
            name = row.get("name") if isinstance(row, dict) else row
            if isinstance(name, str) and name:
                names.add(name)
    for node in owner_field_nodes(subview.get("form")):
        if node.get("name"):
            names.add(node["name"])
    return names


def project_embedded_descriptors(data, *, model, fields_get, project_child, resolve_context=None, fields_get_in_context=None):
    """Use actor metadata and the existing projector, never a default child form.

    ``fields_get(model)`` must preserve actor field authority. ``project_child``
    applies existing relation policy to the exact embedded views and context.
    """
    owner_fields = None
    fields = data.get("fields") or {}
    seen = set()

    def project(host, subview, host_info):
        if not isinstance(subview, dict) or id(subview) in seen:
            return
        seen.add(id(subview))
        nonlocal owner_fields
        if owner_fields is None:
            owner_fields = fields_get(model)
        metadata = owner_fields.get(host)
        if not isinstance(metadata, dict) or metadata.get("type") not in {"one2many", "many2many"} or not metadata.get("relation"):
            raise NativeCapabilityGap("NATIVE_SUBVIEW_OWNER_GAP", host)
        relation = metadata["relation"]
        declared_relation = host_info.get("relation")
        if declared_relation and declared_relation != relation:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_OWNER_MISMATCH", host)
        context = dict(data.get("context") or {})
        if data.get("deferred_parent_context"):
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_DEPTH_GAP", host)
        expressions = []
        for carrier in (host_info, subview):
            raw = carrier.get("context")
            if raw is None or raw == "":
                continue
            if resolve_context:
                raw = resolve_context(raw, {**data, "context": context,
                    "deferred_parent_context": any("expression" in stage for stage in expressions)})
            if isinstance(raw, DeferredNativeContext):
                expressions.append({"scope": "parent", "expression": raw.expression})
                continue
            if not isinstance(raw, dict):
                raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", host)
            context.update(raw)
            expressions.append({"values": deepcopy(raw)})
        requested = embedded_field_names(subview)
        native = fields_get_in_context(relation, context) if fields_get_in_context else fields_get(relation)
        missing = sorted(name for name in requested if name not in native or not native[name].get("type"))
        if missing:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_FIELD_GAP", host, fields=missing)
        prior = subview.get("fields") or {}
        descriptors = {name: {**deepcopy(prior.get(name) or {}), **project_native_descriptor(native[name])}
                       for name in requested}
        child = {"model": relation, "fields": descriptors, "context": context,
                 "deferred_parent_context": any("expression" in stage for stage in expressions),
                 "views": {key: subview[key] for key in ("form", "tree", "list") if isinstance(subview.get(key), dict)}}
        for descriptor in descriptors.values():
            descriptor["context"] = deepcopy(context)
            if expressions:
                descriptor["nativeContextStages"] = deepcopy(expressions)
        project_child(child, relation)
        for name, descriptor in child["fields"].items():
            entry = descriptor.pop("relation_entry", None)
            if descriptor.get("type") in {"many2one", "one2many", "many2many"}:
                if not isinstance(entry, dict):
                    raise NativeCapabilityGap("NATIVE_SUBVIEW_RELATION_GAP", host + "." + name)
                descriptor["relationEntry"] = entry
        subview["fields"] = child["fields"]
        # Repeated fields can have different native restrictions. Preserve each
        # occurrence instead of merging its policy into the model descriptor.
        for kind in ("tree", "list"):
            tree = subview.get(kind)
            if not isinstance(tree, dict):
                continue
            for occurrence in tree.get("column_occurrences") or []:
                name = occurrence.get("name")
                if name not in descriptors:
                    raise NativeCapabilityGap("NATIVE_SUBVIEW_FIELD_GAP", host + "." + str(name))
                descriptor = project_native_descriptor(native[name])
                for key in ("modifiers", "widget_options", "domain", "context"):
                    if key in occurrence:
                        descriptor[key] = deepcopy(occurrence[key])
                attributes = occurrence.get("attributes") or {}
                for key in ("domain", "context"):
                    if key not in occurrence and key in attributes:
                        descriptor[key] = deepcopy(attributes[key])
                occurrence_context = deepcopy(context)
                occurrence_expressions = deepcopy(expressions)
                raw_context = descriptor.get("context")
                if raw_context:
                    resolved = resolve_context(raw_context, child) if resolve_context else raw_context
                    if isinstance(resolved, DeferredNativeContext):
                        occurrence_expressions.append({"scope": "row", "expression": resolved.expression})
                    elif isinstance(resolved, dict):
                        occurrence_context.update(resolved)
                        occurrence_expressions.append({"values": deepcopy(resolved)})
                    else:
                        raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", host + "." + name)
                descriptor["context"] = deepcopy(occurrence_context)
                if occurrence_expressions:
                    descriptor["nativeContextStages"] = occurrence_expressions
                isolated = {"model": relation, "fields": {name: descriptor},
                            "context": occurrence_context, "views": {}}
                project_child(isolated, relation)
                entry = descriptor.pop("relation_entry", None)
                if descriptor.get("type") in {"many2one", "one2many", "many2many"}:
                    if not isinstance(entry, dict):
                        raise NativeCapabilityGap("NATIVE_SUBVIEW_RELATION_GAP", host + "." + name)
                    descriptor["relationEntry"] = entry
                occurrence["fieldDescriptor"] = descriptor

    for view in (data.get("views") or {}).values():
        if not isinstance(view, dict):
            continue
        for node in owner_field_nodes(view):
            host = node.get("name")
            info = node.get("fieldInfo") or node.get("field_info") or fields.get(host) or {}
            subview = info.get("subview") or node.get("subview")
            if subview is not None:
                project(host, subview, info)
        for host, subview in (view.get("subviews") or {}).items():
            project(host, subview, fields.get(host) or {})
    for host, descriptor in fields.items():
        if isinstance(descriptor, dict) and descriptor.get("subview") is not None:
            project(host, descriptor["subview"], descriptor)
