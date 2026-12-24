"""Build Odoo 17 onchange output fields from the authorized native form."""
from xml.etree import ElementTree as etree


class NativeOnchangeSpecError(ValueError):
    pass


def build_native_onchange_spec(model, view_id=None, *, include_root=False, include_view_id=False):
    # get_view applies the current user's group restrictions and inherited views.
    view = model.get_view(view_id=view_id, view_type="form")
    if view.get("id"):
        # Metadata-only binding after current-user get_view, as in draft_feedback.
        source = model.env["ir.ui.view"].sudo().browse(view["id"])
        if source.model != model._name or source.type != "form":
            raise NativeOnchangeSpecError("view model/type mismatch")
    arch = view.get("arch")
    if not isinstance(arch, (str, bytes)) or not arch:
        raise NativeOnchangeSpecError("missing form architecture")
    try:
        root = etree.fromstring(arch)
    except etree.ParseError as exc:
        raise NativeOnchangeSpecError("invalid form XML") from exc
    if root.tag != "form":
        raise NativeOnchangeSpecError("invalid form architecture")

    def merge(target, incoming):
        for name, spec in incoming.items():
            current = target.setdefault(name, {})
            if "fields" in spec:
                merge(current.setdefault("fields", {}), spec["fields"])

    # Self-referential implicit subviews (for example res.partner.child_ids)
    # must not resolve infinitely. Explicit subviews are finite XML and are not
    # guarded here; only the unbounded comodel-default fallback is.
    resolving = set()

    def implicit_subview(current_model, field):
        """Resolve an x2many field that has no explicit inline subview.

        The child onchange fields come from the comodel's default form view,
        still scoped to the current user by ``get_view``. The result is merged
        exactly like an explicit subview and carries the same fail-closed
        semantics (unknown view field or read-denied field raises).
        """
        comodel_name = field.comodel_name
        if comodel_name in resolving:
            return {}
        resolving.add(comodel_name)
        try:
            comodel = current_model.env[comodel_name]
            comodel.check_access_rights("read")
            implicit = comodel.get_view(view_type="form")
            implicit_arch = implicit.get("arch") if isinstance(implicit, dict) else None
            if not isinstance(implicit_arch, (str, bytes)) or not implicit_arch:
                raise NativeOnchangeSpecError("missing implicit relation subview")
            try:
                implicit_root = etree.fromstring(implicit_arch)
            except etree.ParseError as exc:
                raise NativeOnchangeSpecError("invalid implicit relation subview") from exc
            if implicit_root.tag != "form":
                raise NativeOnchangeSpecError("invalid implicit relation subview architecture")
            return collect(comodel, implicit_root)
        finally:
            resolving.discard(comodel_name)

    def collect(current_model, container):
        current_model.check_access_rights("read")
        result = {}

        def walk(node):
            for child in node:
                if child.tag != "field":
                    walk(child)
                    continue
                name = child.get("name")
                field = current_model._fields.get(name)
                if not field:
                    raise NativeOnchangeSpecError("unknown view field")
                current_model.check_field_access_rights("read", [name])
                spec = {}
                if field.type == "monetary":
                    # Monetary metadata is part of the native wire format even
                    # when the currency field is deliberately absent from the
                    # rendered x2many tree. The frontend must send it so native
                    # onchange receives the same monetary scope as the form.
                    currency_name = field.currency_field or "currency_id"
                    currency_field = current_model._fields.get(currency_name)
                    if currency_field and currency_field.type == "many2one":
                        current_model.check_field_access_rights("read", [currency_name])
                        merge(result, {currency_name: {"fields": {"display_name": {}}}})
                if field.type == "many2one":
                    spec["fields"] = {"display_name": {}}
                if field.type in ("one2many", "many2many"):
                    nested = {}
                    explicit = False
                    for subview in child:
                        if subview.tag in ("tree", "list", "form", "kanban"):
                            explicit = True
                            merge(nested, collect(current_model.env[field.comodel_name], subview))
                    if not explicit:
                        nested = implicit_subview(current_model, field)
                    if nested:
                        spec["fields"] = nested
                merge(result, {name: spec})
        walk(container)
        return result

    spec = collect(model, root)
    if include_view_id:
        return spec, root, view.get("id") or view_id
    return (spec, root) if include_root else spec



def native_form_input_occurrences(root):
    """Return native writable occurrences and fields requiring modifier evaluation."""
    eligible, dynamic = set(), set()
    false_values = {"", "false", "0"}
    true_values = {"true", "1"}

    def walk(node, blocked=False, conditional=False):
        restrictions = {
            (node.get(marker) or "").strip().lower()
            for marker in ("readonly", "invisible", "column_invisible", "disabled")
        }
        blocked = blocked or bool(restrictions & true_values)
        conditional = conditional or bool(restrictions - false_values - true_values)
        if node.tag == "field":
            name = node.get("name")
            if name and not blocked:
                eligible.add(name)
            if name and (conditional or (node.get("required") or "").strip().lower() not in false_values | true_values):
                dynamic.add(name)
            return
        for child in node:
            walk(child, blocked, conditional)

    walk(root)
    return eligible, dynamic

def normalize_native_onchange_values(model, values):
    """Keep the public relation wire format while consuming web_read objects."""
    output = dict(values)
    for name, value in values.items():
        field = model._fields.get(name)
        if field is None:
            continue
        if field.type == "many2one" and isinstance(value, dict):
            record_id = value.get("id")
            if record_id is False:
                output[name] = False
            elif type(record_id) is int and record_id > 0 and value.keys() == {"id"}:
                # The native Web spec can omit the label for hidden relations.
                output[name] = record_id
            elif type(record_id) is int and record_id > 0 and isinstance(value.get("display_name"), str):
                output[name] = [record_id, value["display_name"]]
            else:
                raise NativeOnchangeSpecError("invalid native many2one result")
        elif field.type in ("one2many", "many2many") and isinstance(value, (list, tuple)):
            commands = []
            for command in value:
                if (isinstance(command, (list, tuple)) and len(command) == 3
                        and command[0] in (0, 1, 4) and isinstance(command[2], dict)):
                    commands.append([command[0], command[1], normalize_native_onchange_values(
                        model.env[field.comodel_name], command[2])])
                else:
                    commands.append(command)
            output[name] = commands
    return output


def initialize_native_child(parent, parent_values, parent_spec, block, parent_id=0, *, view=None):
    return _evaluate_native_child(parent, parent_values, parent_spec, block, parent_id, initialize=True, view=view)


def onchange_native_child(parent, parent_values, parent_spec, block, parent_id=0, *, view=None):
    return _evaluate_native_child(parent, parent_values, parent_spec, block, parent_id, initialize=False, view=view)


def _native_child_inverse_name(parent, child, relation_field):
    """Resolve the native child link, including delegated parent models."""
    parent_models = {parent._name}
    inherits = getattr(parent, "_inherits", None)
    if isinstance(inherits, dict):
        parent_models.update(inherits)
    candidates = [
        name
        for name, field in child._fields.items()
        if field.type == "many2one" and field.comodel_name in parent_models
    ]
    declared = (
        getattr(relation_field, "inverse_name", None)
        or getattr(relation_field, "relation_field", None)
    )
    if declared in candidates:
        return declared
    if len(candidates) == 1:
        return candidates[0]
    return None


def _many2one_id(value):
    if value in (False, None):
        return False
    if type(value) is int:
        return value
    if isinstance(value, (list, tuple)) and value and type(value[0]) is int:
        return value[0]
    if isinstance(value, dict) and type(value.get("id")) is int:
        return value["id"]
    raise NativeOnchangeSpecError("invalid parent relation identity")


def _native_related_child_binding(parent, child, relation_field):
    """Resolve one writable related one2many through its declared parent link."""
    related = getattr(relation_field, "related", None)
    if not isinstance(related, str):
        return None
    parts = related.split(".")
    if len(parts) != 2:
        return None
    parent_field_name, target_relation_name = parts
    parent_field = parent._fields.get(parent_field_name)
    if not parent_field or parent_field.type != "many2one":
        return None
    intermediate_model = parent.env[parent_field.comodel_name]
    target_relation = intermediate_model._fields.get(target_relation_name)
    if (
        not target_relation
        or target_relation.type != "one2many"
        or target_relation.comodel_name != child._name
    ):
        return None
    inverse_name = (
        getattr(target_relation, "inverse_name", None)
        or getattr(target_relation, "relation_field", None)
    )
    inverse_field = child._fields.get(inverse_name)
    if (
        not inverse_name
        or not inverse_field
        or inverse_field.type != "many2one"
        or inverse_field.comodel_name != parent_field.comodel_name
    ):
        return None
    return {
        "inverse_name": inverse_name,
        "owner_field_name": parent_field_name,
    }


def _native_child_onchange_value(field, value):
    # Relational reads return IDs, while Odoo's onchange prefetch indexes
    # command tuples for a nested relation in the authorized fields spec.
    if (field.type == "many2many" and isinstance(value, list) and value
            and all(type(record_id) is int and record_id > 0 for record_id in value)):
        from odoo import Command

        return [Command.set(value)]
    return value


def _evaluate_native_child(parent, parent_values, parent_spec, block, parent_id, *, initialize, view):
    """Run child ORM semantics with the authorized parent view and inverse."""
    keys = {'field', 'fields', 'values'} if initialize else {'field', 'fields', 'values', 'changed_fields', 'record_id'}
    if type(block) is not dict or set(block) - {"locator"} != keys:
        raise NativeOnchangeSpecError('invalid child initialization request')
    name, names, values = block['field'], block['fields'], block['values']
    locator = block.get('locator')
    if locator is not None and (not isinstance(locator, str) or not locator):
        raise NativeOnchangeSpecError('invalid child field occurrence')
    if type(name) is not str or type(names) is not list or not names or any(type(n) is not str for n in names):
        raise NativeOnchangeSpecError('invalid child field selection')
    field = parent._fields.get(name)
    if not field or field.type != 'one2many' or name not in parent_spec:
        raise NativeOnchangeSpecError('child relation absent from authorized parent view')
    child = parent.env[field.comodel_name]
    child.check_access_rights('read')
    inverse = _native_child_inverse_name(parent, child, field)
    related_binding = None
    if not inverse:
        related_binding = _native_related_child_binding(parent, child, field)
        inverse = (related_binding or {}).get("inverse_name")
    inverse_field = child._fields.get(inverse)
    parent_models = {parent._name, *(getattr(parent, "_inherits", None) or {})}
    if (
        not inverse
        or not inverse_field
        or inverse_field.type != 'many2one'
        or (
            related_binding is None
            and inverse_field.comodel_name not in parent_models
        )
    ):
        raise NativeOnchangeSpecError('invalid inverse relation')
    allowed = parent_spec[name].get('fields', {})
    if len(set(names)) != len(names) or any(n not in allowed or n in ('id', inverse) for n in names):
        raise NativeOnchangeSpecError('child fields outside authorized subview')
    if type(values) is not dict or any(n not in names for n in values):
        raise NativeOnchangeSpecError('child defaults outside requested fields')
    if any(n not in parent_spec and n != 'id' for n in parent_values):
        raise NativeOnchangeSpecError('parent draft fields outside authorized view')
    if 'id' in parent_values and parent_values['id'] not in (False, parent_id):
        raise NativeOnchangeSpecError('parent identity mismatch')
    parent.check_field_access_rights('read', list(parent_values))
    child.check_field_access_rights('read', [*names, inverse])
    changed = [] if initialize else block['changed_fields']
    child_id = 0 if initialize else block['record_id']
    if type(child_id) is not int or child_id < 0:
        raise NativeOnchangeSpecError('invalid child identity')
    if not initialize and (type(changed) is not list or not changed
                           or any(type(n) is not str or n not in names or n not in values for n in changed)
                           or len(set(changed)) != len(changed)):
        raise NativeOnchangeSpecError('invalid changed child fields')
    owner_id = parent_id
    if related_binding:
        owner_field_name = related_binding["owner_field_name"]
        if owner_field_name not in parent_spec or owner_field_name not in parent_values:
            raise NativeOnchangeSpecError('related child owner absent from parent view')
        parent.check_field_access_rights('read', [owner_field_name])
        owner_id = _many2one_id(parent_values[owner_field_name])
        if not owner_id:
            raise NativeOnchangeSpecError('related child owner is empty')
    if child_id:
        if not parent_id:
            raise NativeOnchangeSpecError('existing child requires persisted parent')
        child = child.browse(child_id).exists()
        if not child:
            raise NativeOnchangeSpecError('child does not exist')
        child.check_access_rule('read')
        if child[inverse].id != owner_id:
            raise NativeOnchangeSpecError('child belongs to another parent')
    else:
        child.check_access_rights('create')
    inverse_fields = (
        parent._fields
        if inverse_field.comodel_name == parent._name
        else parent.env[inverse_field.comodel_name]._fields
    )
    parent_draft = {
        name: value
        for name, value in parent_values.items()
        if name != 'id' and name != inverse and name in inverse_fields
    }
    if parent_id:
        parent_draft['id'] = parent_id
    field_context = {}
    if view is not None:
        from .native_relation_context import NativeRelationContextError, occurrence_context, record_context

        try:
            raw = occurrence_context(view, name, locator)
            field_context = record_context(parent, parent_id, raw, parent_values)
        except NativeRelationContextError as exc:
            raise NativeOnchangeSpecError(str(exc)) from exc
    if field_context:
        child = child.with_context(**field_context)
        if initialize:
            values = {**child.default_get(names), **values}
    child_values = {
        **{
            name: _native_child_onchange_value(child._fields[name], value)
            for name, value in values.items()
        },
        inverse: owner_id if related_binding else parent_draft,
    }
    return child, child.onchange(child_values, changed, {n: allowed[n] for n in names})
