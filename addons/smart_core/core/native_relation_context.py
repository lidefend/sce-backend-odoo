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


def relation_fields(root, *, include_ancestors=False):
    def walk(node, locator, ancestors):
        positions = {}
        for child in node:
            tag = child.tag
            positions[tag] = positions.get(tag, 0) + 1
            path = f"{locator}/{tag}[{positions[tag]}]"
            if tag == "field":
                yield path, child, ancestors if include_ancestors else ()
            else:
                yield from walk(child, path, (*ancestors, child))
    fields = walk(root, "/form[1]", (root,))
    return fields if include_ancestors else ((path, node) for path, node, _ in fields)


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


def declare_parent_dependency(info, operation, status, binding=None):
    draft_defaults = binding.get("draft_defaults") if binding is not None else None
    accepts_draft_values = status == "requires_draft_values" and binding is not None
    policy = {
        "parent_field_authority": (
            "draft_record_defaults" if draft_defaults is not None else "saved_record"
        ),
        "accepts_draft_values": accepts_draft_values,
        "dependency_status": status,
        "dependency_required_code": RELATION_DRAFT_CONTEXT_REQUIRED,
    }
    if draft_defaults is not None:
        policy["draft_defaults"] = deepcopy(draft_defaults)
    if accepts_draft_values:
        policy["draft_input"] = {
            "carrier": "domain",
            **{key: value for key, value in binding.items() if key != "draft_defaults"},
        }
    info.setdefault("relationDraftPolicy", {})[operation] = policy


def candidate_dependency_status(parent, record_id, field_name, raw_context, raw_domain):
    if record_id:
        return "saved_parent", None
    if parent is None:
        return "unresolved", None
    from odoo.exceptions import AccessError, UserError
    try:
        record_context(parent, 0, raw_context or "{}")
        raw_domain = _domain_source(parent, field_name, raw_domain)
        try:
            _evaluate_domain(parent, raw_domain)
        except NativeRelationDraftContextRequired:
            try:
                defaults = _draft_domain_default_values(parent, field_name, raw_domain)
            except AccessError:
                raise
            except UserError:
                # A virtual record may need company setup before its defaults can be read.
                defaults = None
            if defaults is not None:
                try:
                    _evaluate_domain(parent, raw_domain, defaults)
                except NativeRelationDraftContextRequired:
                    pass
                else:
                    return "independent", {"draft_defaults": defaults}
            try:
                binding = _draft_domain_binding(parent, field_name, raw_domain)
            except AccessError:
                raise
            except UserError:
                binding = None
            if binding:
                return "requires_draft_values", binding
            return "requires_saved_parent", None
    except NativeRelationDraftContextRequired:
        return "requires_saved_parent", None
    except (AccessError, NativeRelationContextError):
        return "unresolved", None
    return "independent", None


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


def candidate_source(env, source, target_model, params, context, in_scope, *, include_ancestors=False):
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
    matches = [
        (node, ancestors)
        for path, node, ancestors in relation_fields(load_relation_view(parent, view_id), include_ancestors=True)
        if path == source["locator"] and node.get("name") == field_name
    ]
    if len(matches) != 1:
        raise NativeRelationContextError("missing native relation occurrence")
    node, ancestors = matches[0]
    return (parent, node, ancestors) if include_ancestors else (parent, node)


def resolve_relation_business_domain(parent, field_name, draft, admitted_fields, params, context, in_scope):
    """Derive the operation's business restriction from typed, admitted dependencies."""
    dependencies = getattr(parent, "_relation_query_dependencies", lambda name: ())(field_name)
    if not isinstance(draft, dict) or draft.keys() - set(dependencies) or draft.keys() - admitted_fields:
        raise NativeRelationDraftContextRequired("relation draft includes an unadmitted dependency")
    if not dependencies:
        return []
    parent.check_field_access_rights("read", list(dependencies))
    facts = parent.read(list(dependencies))[0] if parent else parent.default_get(list(dependencies))
    facts = {name: facts[name] for name in dependencies if name in facts}
    for name in dependencies:
        field = parent._fields[name]
        if name not in draft:
            if name not in facts:
                raise NativeRelationDraftContextRequired("missing parent draft dependency")
            if field.type == "many2one":
                facts[name] = _normalize_existing_relation_id(facts[name])
            continue
        value = draft[name]
        if field.type == "selection":
            if type(value) is not str or value not in field.get_values(parent.env):
                raise NativeRelationContextError("invalid draft selection")
        elif field.type == "many2one":
            if value is not False:
                if type(value) is not int or not 0 < value <= 9007199254740991:
                    raise NativeRelationContextError("invalid draft relation identity")
                target = parent.env[field.comodel_name]
                target.check_access_rights("read")
                record = target.browse(value).exists()
                if not record or not in_scope(target, value, params, context)[0]:
                    raise NativeRelationContextError("draft relation source unavailable")
                record.check_access_rule("read")
        else:
            raise NativeRelationContextError("unsupported draft dependency type")
        facts[name] = value
    domain = parent.new(facts)._relation_query_business_domain(field_name)
    if not isinstance(domain, list):
        raise NativeRelationContextError("invalid relation business domain")
    return domain


def _normalize_existing_relation_id(value):
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return value[0]
    return value



def resolve_candidate_query(env, source, target_model, params, context, in_scope, domain):
    parent, node = candidate_source(env, source, target_model, params, context, in_scope)
    record_id, field_name = source["record_id"], source["field"]
    resolved_context = record_context(parent, record_id, node.get("context") or "{}")
    if not record_id:
        raw_domain = _domain_source(parent, field_name, node.get("domain"))
        try:
            _evaluate_domain(parent, raw_domain)
        except NativeRelationDraftContextRequired:
            defaults = _draft_domain_default_values(parent, field_name, raw_domain)
            if defaults is not None:
                try:
                    return resolved_context, _evaluate_domain(parent, raw_domain, defaults)
                except NativeRelationDraftContextRequired:
                    pass
            binding = _draft_domain_binding(parent, field_name, raw_domain)
            if not binding:
                raise
            values = _draft_domain_values(parent, binding, domain, params, context, in_scope)
            return resolved_context, _evaluate_domain(parent, raw_domain, values)
    return resolved_context, []


def _domain_source(parent, field_name, raw):
    return raw or parent.fields_get([field_name], attributes=["domain"]).get(field_name, {}).get("domain")


def _evaluate_domain(parent, raw, values=None):
    if isinstance(raw, str):
        raw = record_context(parent, parent.id if parent else 0, "{'domain': " + raw + "}", values)["domain"]
    if raw is None or raw is False:
        return []
    if not isinstance(raw, list):
        raise NativeRelationContextError("invalid native relation domain")
    return raw


def _draft_domain_dependencies(parent, raw_domain):
    if not isinstance(raw_domain, str) or not raw_domain.strip():
        return ()
    try:
        namespace = context_namespace(
            parent._name, 0, dict(parent.env.context), {}, parent.env.uid, fields=parent._fields,
        )
        expression = compile_native_context(raw_domain, namespace)
    except (KeyError, TypeError, ValueError, NativeRelationContextError):
        return None
    dependencies = tuple(expression.get("dependencies") or ())
    if any(name not in parent._fields for name in dependencies):
        return None
    return dependencies


def _draft_domain_default_values(parent, field_name, raw_domain):
    """Resolve a native relation domain from the current virtual draft record.

    Odoo applies defaults, related fields and computed values to a new virtual
    record before evaluating a field domain.  Saving the record is not part of
    that operation.  This helper follows the same native semantics in memory;
    it never trusts unvalidated values supplied by the browser.
    """
    dependencies = _draft_domain_dependencies(parent, raw_domain)
    if not dependencies:
        return None
    supported_types = {
        "many2one", "selection", "char", "boolean", "integer", "float",
    }
    if any(parent._fields[name].type not in supported_types for name in dependencies):
        return None
    parent.check_field_access_rights("read", list(dependencies))
    try:
        draft = parent.new({})
    except (TypeError, ValueError):
        return None
    if getattr(draft, "_fields", None) is not parent._fields:
        return None
    values = {}
    for name in dependencies:
        field = parent._fields[name]
        try:
            raw_value = draft[name]
        except (KeyError, TypeError, ValueError):
            continue
        if field.type == "many2one":
            record = raw_value if raw_value else False
            value = record.id if record else False
            if type(value) is not int or value <= 0:
                continue
        elif field.type in {"char", "selection"}:
            value = raw_value
            if not isinstance(value, str) or not value:
                continue
        elif field.type == "boolean":
            value = bool(raw_value)
        else:
            value = raw_value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
        values[name] = value
    return values


def resolve_candidate_domain(parent, field_name, raw, *, values=None):
    raw_domain = _domain_source(parent, field_name, raw)
    if values is not None:
        return _evaluate_domain(parent, raw_domain, values)
    try:
        return _evaluate_domain(parent, raw_domain)
    except NativeRelationDraftContextRequired:
        defaults = _draft_domain_default_values(parent, field_name, raw_domain)
        if defaults is None:
            raise
        return _evaluate_domain(parent, raw_domain, defaults)


def _draft_domain_binding(parent, field_name, raw):
    # The already structured candidate request can carry one native Many2one
    # equality operand. Arbitrary expressions and other values need a saved row.
    namespace = context_namespace(parent._name, 0, dict(parent.env.context), {}, parent.env.uid, fields=parent._fields)
    expression = compile_native_context(raw, namespace)
    tree = expression.get("tree") or {}
    if tree.get("kind") != "sequence":
        return None
    dependencies = expression["dependencies"]
    defaults = (_draft_domain_default_values(parent, field_name, raw) or {}
                if len(dependencies) > 1 else {})
    unresolved = set(dependencies) - defaults.keys()
    if len(unresolved) != 1:
        return None
    parent_name, = unresolved
    source_field = parent._fields.get(parent_name)
    if not source_field or source_field.type != "many2one":
        return None
    matches = []
    for clause in tree["items"]:
        operands = clause.get("items") or []
        if (clause.get("kind") not in {"tuple", "sequence"} or len(operands) != 3
                or operands[0].get("kind") != "literal" or not isinstance(operands[0].get("value"), str)
                or operands[1] != {"kind": "literal", "value": "="}):
            return None
        if operands[2] == {"kind": "field", "name": parent_name}:
            matches.append(operands[0]["value"])
        elif not (
            operands[2].get("kind") == "literal"
            or (operands[2].get("kind") == "field" and operands[2].get("name") in defaults)
        ):
            return None
    if len(matches) != 1:
        return None
    target_name, = matches
    target = parent.env[parent._fields[field_name].comodel_name]
    target_field = target._fields.get(target_name)
    if (not target_field or target_field.type != "many2one"
            or source_field.comodel_name != target_field.comodel_name):
        return None
    parent.check_field_access_rights("write", [parent_name])
    return {
        "parent_field": parent_name, "target_field": target_name, "operator": "=",
        **({"draft_defaults": defaults} if defaults else {}),
    }


def _draft_domain_values(parent, binding, domain, params, context, in_scope):
    target_name = binding["target_field"]
    proposed = [
        clause[2] for clause in domain
        if isinstance(clause, (list, tuple)) and len(clause) == 3
        and clause[0] == target_name and clause[1] == binding["operator"]
    ]
    if (not proposed or any(type(value) is not int or not 0 < value <= 9007199254740991 for value in proposed)
            or len(set(proposed)) != 1):
        raise NativeRelationDraftContextRequired("missing or ambiguous parent draft relation")
    value = proposed[0]
    parent_name = binding["parent_field"]
    model = parent.env[parent._fields[parent_name].comodel_name]
    model.check_access_rights("read")
    record = model.browse(value).exists()
    if not record or not in_scope(model, value, params, context)[0]:
        raise NativeRelationContextError("draft relation source unavailable")
    record.check_access_rule("read")
    return {**binding.get("draft_defaults", {}), parent_name: value}
