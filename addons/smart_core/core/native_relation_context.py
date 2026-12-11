"""Resolve native relation context from the authorized form and its record facts."""

from copy import deepcopy
from xml.etree import ElementTree

from .native_relation_domain import compile_native_context


class NativeRelationContextError(ValueError):
    pass


class NativeRelationDraftContextRequired(NativeRelationContextError):
    pass


RELATION_TYPES = {"many2one", "one2many", "many2many"}
RELATION_DRAFT_CONTEXT_REQUIRED = "RELATION_DRAFT_CONTEXT_REQUIRED"
SCOPE_KEYS = {
    "allowed_company_ids", "company_id", "current_company_id", "force_company", "default_company_id",
    "current_project_id", "selected_project_id", "project_id", "project_context", "default_project_id",
    "record_context_id", "current_record_context_id",
    "operation_strategy", "operationStrategy", "current_operation_strategy", "currentOperationStrategy",
    "default_operation_strategy", "context",
    "uid", "su",
}


def _evaluate(node, values):
    kind = node["kind"]
    if kind == "literal":
        return node["value"]
    if kind == "field":
        return values[node["name"]]
    if kind == "mapping":
        return {entry["key"]: _evaluate(entry["value"], values) for entry in node["entries"]}
    items = node["items"]
    if kind in {"and", "or"}:
        for item in items:
            value = _evaluate(item, values)
            if bool(value) == (kind == "or"):
                break
        return value
    result = [_evaluate(item, values) for item in items]
    if kind in {"sequence", "tuple"}:
        return result
    if kind == "not":
        return not result[0]
    if kind == "concat":
        return result[0] + result[1]
    raise NativeRelationContextError("unsupported native field context")


def evaluate_field_context(raw, namespace, load_fields=None):
    if isinstance(raw, dict):
        return deepcopy(raw)
    expression = compile_native_context(raw, namespace) if isinstance(raw, str) else {}
    tree = expression.get("tree") or {}
    if tree.get("kind") != "mapping":
        raise NativeRelationContextError("invalid native field context mapping")
    values = dict(namespace)
    missing = set(expression["dependencies"]) - values.keys()
    if missing and load_fields:
        values.update(load_fields(missing))
    try:
        return _evaluate(tree, values)
    except (KeyError, TypeError, ValueError) as exc:
        raise NativeRelationContextError("unresolved native field context") from exc


def context_namespace(model, record_id, context, values, uid=None, *, fields=()):
    active_id = record_id or False
    request = {**context, "active_model": model, "active_id": active_id,
               "active_ids": [active_id] if active_id else []}
    field_names = set(fields)
    request_constants = {key: value for key, value in context.items() if key not in field_names}
    return {**request_constants, **values, "id": active_id, "context": request, "uid": uid,
            "active_model": model, "active_id": active_id, "active_ids": request["active_ids"]}


def relation_fields(root):
    def walk(node, locator):
        positions = {}
        for child in node:
            tag = child.tag
            positions[tag] = positions.get(tag, 0) + 1
            path = f"{locator}/{tag}[{positions[tag]}]"
            if tag == "field":
                yield path, child
            else:
                yield from walk(child, path)
    return walk(root, "/form[1]")


def load_relation_view(parent, view_id=None):
    view = parent.get_view(view_id=view_id or None, view_type="form")
    try:
        root = ElementTree.fromstring(view["arch"])
    except (KeyError, TypeError, ElementTree.ParseError) as exc:
        raise NativeRelationContextError("invalid native relation form") from exc
    if root.tag != "form" or (view_id and view.get("id") != view_id):
        raise NativeRelationContextError("native relation view mismatch")
    if view_id:
        native = parent.env["ir.ui.view"].sudo().browse(view_id).exists()
        if not native or native.model != parent._name or native.type != "form":
            raise NativeRelationContextError("native relation view mismatch")
    return root


def occurrence_context(root, name, locator=None):
    matches = {
        node.get("context") or "{}"
        for path, node in relation_fields(root)
        if node.get("name") == name and (locator is None or path == locator)
    }
    if len(matches) != 1:
        raise NativeRelationContextError("ambiguous or missing relation field occurrence")
    return matches.pop()


def declare_parent_dependency(info, operation, status):
    info.setdefault("relationDraftPolicy", {})[operation] = {
        "parent_field_authority": "saved_record",
        "accepts_draft_values": False,
        "dependency_status": status,
        "dependency_required_code": RELATION_DRAFT_CONTEXT_REQUIRED,
    }


def candidate_dependency_status(parent, record_id, field_name, raw_context, raw_domain):
    if record_id:
        return "saved_parent"
    if parent is None:
        return "unresolved"
    from odoo.exceptions import AccessError
    try:
        _candidate_context(parent, 0, field_name, raw_context, raw_domain)
    except NativeRelationDraftContextRequired:
        return "requires_saved_parent"
    except (AccessError, NativeRelationContextError):
        return "unresolved"
    return "independent"


def record_context(parent, record_id, raw, values=None):
    if raw == "{}":
        return {}
    fields = parent._fields
    draft = dict(values or {})

    def normalize(name, value):
        if fields[name].type == "many2one" and isinstance(value, (list, tuple)):
            return value[0] if value else False
        return value

    def load(missing):
        if missing - fields.keys():
            raise NativeRelationContextError("unknown relation context dependency")
        names = sorted(missing)
        parent.check_field_access_rights("read", names)
        if not record_id:
            raise NativeRelationDraftContextRequired("missing parent draft field values")
        return {key: normalize(key, val) for key, val in parent.read(names)[0].items() if key in missing}

    base = dict(parent.env.context)
    namespace = context_namespace(
        parent._name, record_id, base,
        {key: normalize(key, val) for key, val in draft.items() if key in fields},
        parent.env.uid, fields=fields,
    )
    resolved = evaluate_field_context(raw, namespace, load)
    for key in resolved.keys() & SCOPE_KEYS:
        if resolved[key] != base.get(key):
            raise NativeRelationContextError("relation field context changes request authority")
    return resolved


def candidate_source(env, source, target_model, params, context, in_scope):
    keys = {"model", "record_id", "view_id", "field", "locator"}
    if not isinstance(source, dict) or set(source) != keys:
        raise NativeRelationContextError("invalid relation context reference")
    model, record_id, view_id = (source[key] for key in ("model", "record_id", "view_id"))
    if (not isinstance(model, str) or model not in env
            or type(record_id) is not int or not 0 <= record_id <= 9007199254740991
            or type(view_id) is not int or not 0 < view_id <= 9007199254740991
            or not all(isinstance(source[key], str) and source[key] for key in ("field", "locator"))):
        raise NativeRelationContextError("invalid relation context source")
    parent = env[model].with_context(context)
    parent.check_access_rights("read" if record_id else "create")
    if record_id:
        parent = parent.browse(record_id).exists()
        if not parent or not in_scope(parent, record_id, params, context)[0]:
            raise NativeRelationContextError("relation context source unavailable")
        parent.check_access_rule("read")
    field_name = source["field"]
    field = parent._fields.get(field_name)
    if field is None or field.type not in RELATION_TYPES or field.comodel_name != target_model:
        raise NativeRelationContextError("relation context target mismatch")
    parent.check_field_access_rights("read", [field_name])
    nodes = [node for path, node in relation_fields(load_relation_view(parent, view_id))
             if path == source["locator"] and node.get("name") == field_name]
    if len(nodes) != 1:
        raise NativeRelationContextError("missing native relation occurrence")
    return parent, nodes[0]


def resolve_candidate_context(env, source, target_model, params, context, in_scope):
    parent, node = candidate_source(env, source, target_model, params, context, in_scope)
    return _candidate_context(parent, source["record_id"], source["field"], node.get("context"), node.get("domain"))


def _candidate_context(parent, record_id, field_name, raw_context, raw_domain):
    resolved = record_context(parent, record_id, raw_context or "{}")
    if not record_id:
        # Draft availability also depends on the native occurrence domain. The
        # existing list request still supplies its candidate filtering domain.
        resolve_candidate_domain(parent, field_name, raw_domain)
    return resolved


def resolve_candidate_domain(parent, field_name, raw):
    if not raw:
        raw = parent.fields_get([field_name], attributes=["domain"]).get(field_name, {}).get("domain")
    if isinstance(raw, str):
        raw = record_context(parent, parent.id if parent else 0, "{'domain': " + raw + "}")["domain"]
    if raw is None or raw is False:
        return []
    if not isinstance(raw, list):
        raise NativeRelationContextError("invalid native relation domain")
    return raw
