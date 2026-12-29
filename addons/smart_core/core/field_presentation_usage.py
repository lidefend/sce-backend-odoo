"""Native field usage authority shared by metadata, configuration and projection."""
from .form_configuration_compiler import FormConfigurationError
from contextlib import contextmanager
from contextvars import ContextVar


_feedback_occurrences = ContextVar("checked_form_feedback_occurrences", default=frozenset())


@contextmanager
def _feedback_assembly_scope(occurrences):
    """Private provisional scope; assembler must validate before returning."""
    token = _feedback_occurrences.set(frozenset(occurrences))
    try:
        yield
    finally:
        _feedback_occurrences.reset(token)


def selection_display_values(model, rows):
    """Project record-bound labels only for native selections already read.

    Keep raw values intact for domains, writes and actions. Bind each label to
    the requested field, row id and current value. Never apply one row's label
    to the shared selection or to an unsaved change.
    """
    if not callable(getattr(model, "_sc_selection_display_values", None)):
        return {}
    by_id = {row["id"]: row for row in rows
             if isinstance(row, dict) and type(row.get("id")) is int and row["id"] > 0}
    fields = {name for row in by_id.values() for name in row
              if getattr(model._fields.get(name), "type", None) == "selection"}
    if not by_id or not fields:
        return {}
    projected = model.browse(list(by_id))._sc_selection_display_values(fields)
    result = {}
    for rid, row in by_id.items():
        labels = projected.get(rid, {})
        for name in fields.intersection(row, labels):
            item = labels[name]
            if not isinstance(item, dict) or item.get("value") != row[name]:
                continue
            label = item.get("label")
            if isinstance(label, str) and label.strip():
                result.setdefault(rid, {})[name] = {"value": row[name], "label": label.strip()}
    return result


def field_presentation_usage(value=None):
    # P0 declares ordinary native fields to be facts unless their owner says otherwise.
    if value is None:
        return "fact"
    if type(value) is not str or value not in {"fact", "interaction"}:
        raise FormConfigurationError("FIELD_PRESENTATION_USAGE_INVALID", "sc_ui_usage")
    return value


def assert_field_body_usage(metadata, target, *, hidden=False, occurrence=None):
    usage = field_presentation_usage(metadata.get("sc_ui_usage"))
    if usage == "interaction" and not hidden:
        source = occurrence if isinstance(occurrence, dict) else metadata
        identity = (metadata.get("name") or source.get("name"),
                    source.get("native_locator") or source.get("nativeLocator"),
                    source.get("occurrence_index", source.get("occurrenceIndex")))
        if identity in _feedback_occurrences.get():
            return
        raise FormConfigurationError("INTERACTION_FIELD_BODY_FORBIDDEN", target)


def statically_hidden(node):
    attributes = node.get("attributes") or node.get("attrs") or {}
    return node.get("visible") is False or any(
        carrier.get("invisible") is True or carrier.get("invisible") in (1, "1", "True", "true")
        for carrier in (node, attributes) if isinstance(carrier, dict)
    )


def assert_configuration_field_usage(spec, fields):
    """Validate declared body references, including sections and precise patches."""
    def check(name, row, path):
        field = fields.get(name)
        if field is None:
            return
        metadata = field if isinstance(field, dict) else {"sc_ui_usage": getattr(field, "sc_ui_usage", None)}
        assert_field_body_usage(metadata, path, hidden=statically_hidden(row))

    def visit(value, path, carrier=""):
        if isinstance(value, list):
            for index, row in enumerate(value):
                visit(row, f"{path}[{index}]", carrier)
        elif isinstance(value, dict):
            name = value.get("name") or value.get("field") or value.get("field_name")
            if (carrier in {"fields", "field_slots", "columns"} or value.get("type") == "field") and isinstance(name, str):
                check(name, value, path)
            if carrier == "node_patches":
                expected = value.get("expected") or {}
                if expected.get("type") == "field" and expected.get("name"):
                    check(expected["name"], value.get("set") or {}, path)
            for key, nested in value.items():
                if isinstance(nested, (dict, list)):
                    visit(nested, f"{path}.{key}", key)
        elif isinstance(value, str) and carrier in {"fields", "field_slots", "columns"}:
            check(value, {}, path)
    visit(spec, "view_orchestration")
