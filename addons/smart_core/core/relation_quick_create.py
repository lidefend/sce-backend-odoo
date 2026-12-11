"""Resolve or create a candidate under the delivered form field's authority."""

from odoo.exceptions import AccessError, MissingError, ValidationError
from odoo.osv.expression import AND

from .contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from .native_relation_context import (
    RELATION_DRAFT_CONTEXT_REQUIRED, SCOPE_KEYS, NativeRelationContextError, NativeRelationDraftContextRequired,
    declare_parent_dependency, record_context,
)
from .project_context import record_in_business_scope
from .relation_action_authority import (
    _entry_source, _relation_fields, positive_relation_id, relation_menu_id,
)

POLICY = {
    "intent": "api.data",
    "operation": "relation_quick_create",
    "match": "exact_then_single_contains",
    "normalization": "trim_keyword_case_insensitive_literal",
    "scope": "authorized_form_field_and_business_scope",
    "conflict": "RELATION_QUICK_CREATE_CONFLICT",
    "retry": "RELATION_QUICK_CREATE_RETRY",
    "result": ["id", "label", "outcome"],
}

SCOPE_CONTEXT_KEYS = (SCOPE_KEYS - {"context", "uid", "su", "force_company"}) | {"lang", "tz"}


def project_quick_create(contract, *, parent, action_id, menu_id, published_entries):
    page = contract.get("pageInfo") or {}
    status = contract.get("statusContract") or {}
    capabilities = (status.get("globalStatus") or {}).get("effectiveRecordCapabilities") or {}
    if (page.get("model") != parent._name or page.get("viewType") != "form"
            or capabilities.get("write" if parent else "create") is not True):
        return
    resolved = _entry_source(contract, action_id, menu_id, parent, published_entries)
    if resolved is None:
        return
    source, _ = resolved
    editable = {row.get("widgetId") for row in status.get("widgetStatus") or [] if row.get("auth") == "edit"}
    for node in _relation_fields(contract):
        info = node.get("fieldInfo") or {}
        entry = info.get("relation_entry") or info.get("relationEntry") or {}
        inline = entry.get("inline_create") or {}
        identity = node.get("nativeIdentity") or {}
        name = node.get("name")
        field = parent._fields.get(name)
        if not (field and field.type in {"many2one", "many2many"}
                and node.get("widgetId") in editable and identity.get("authoritative") is True
                and identity.get("occurrenceKey") and entry.get("can_read") is True
                and entry.get("can_create") is True and inline.get("enabled") is True
                and inline.get("create_on_no_match") is True and inline.get("name_field")):
            continue
        target = field.comodel_name
        if target != (entry.get("relation_model") or entry.get("model")):
            continue
        target_model = parent.env[target]
        match_field = target_model._fields.get(inline["name_field"])
        if not match_field or match_field.type != "char" or not match_field.store:
            continue
        adapter = getattr(target_model, "_sc_relation_quick_create_match", None)
        match_policy = adapter(entry.get("default_vals") or {}) if adapter else None
        dependency_status = "saved_parent"
        if not parent:
            try:
                _conditions(parent, node, info, dict(parent.env.context))
                dependency_status = "independent"
            except NativeRelationDraftContextRequired:
                dependency_status = "requires_saved_parent"
            except (AccessError, NativeRelationContextError):
                dependency_status = "unresolved"
        declare_parent_dependency(info, "quick_create", dependency_status)
        info["relationQuickCreate"] = {
            **POLICY, "match_field": inline["name_field"], **(match_policy or {}), "model": target,
            "source": {"model": parent._name, "record_id": parent.id if parent else 0,
                       "field": name, "occurrence_key": identity["occurrenceKey"], **source},
        }


def _load_occurrence(handler, model, source, context):
    required = {"model", "record_id", "field", "occurrence_key", "kind", "action_id", "menu_id"}
    if not isinstance(source, dict) or set(source) - {"scene_key"} != required:
        raise AccessError("RELATION_QUICK_CREATE_DENIED")
    parent_model, record_id = source["model"], source["record_id"]
    action_id, menu_id = positive_relation_id(source["action_id"]), relation_menu_id(source["menu_id"])
    kind, scene = source["kind"], source.get("scene_key")
    if (not isinstance(parent_model, str) or parent_model not in handler.env or type(record_id) is not int
            or (record_id != 0 and not positive_relation_id(record_id)) or not action_id or menu_id is None
            or not ((kind == "menu" and menu_id and not scene) or (kind == "action" and menu_id == 0 and not scene)
                    or (kind == "scene" and isinstance(scene, str) and scene))):
        raise AccessError("RELATION_QUICK_CREATE_DENIED")
    parent = handler.env[parent_model].with_context(context)
    operation = "write" if record_id else "create"
    parent.check_access_rights(operation)
    if record_id:
        parent = parent.browse(record_id).exists()
        if not parent or not record_in_business_scope(parent, record_id, {}, context)[0]:
            raise AccessError("RELATION_QUICK_CREATE_DENIED")
        parent.check_access_rule(operation)
    name = source["field"]
    if not isinstance(name, str):
        raise AccessError("RELATION_QUICK_CREATE_DENIED")
    parent.check_field_access_rights(operation, [name])
    params = {
        "model": parent_model,
        "view_type": "form", "render_profile": "edit" if record_id else "create",
        "delivery_profile": "full", "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    if record_id:
        params["record_id"] = record_id
    if kind == "scene":
        params.update(source_type="scene_contract", scene_key=scene)
    else:
        from ..handlers.ui_contract_v2_authority import native_relation_scene_key

        params.update(op="model", action_id=action_id, menu_id=menu_id,
                      scene_key=native_relation_scene_key(handler.env, action_id, menu_id))
    result = handler.execute_intent("ui.contract.v2", payload={"params": params}, context=context)
    envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
    if isinstance(envelope, dict) and envelope.get("ok") is True:
        for node in _relation_fields(envelope.get("data") or {}):
            info = node.get("fieldInfo") or {}
            quick = info.get("relationQuickCreate") or {}
            if quick.get("model") == model and quick.get("source") == source:
                return parent, node, info, quick
    raise AccessError("RELATION_QUICK_CREATE_DENIED")


def _conditions(parent, node, info, context):
    entry = info.get("relation_entry") or info.get("relationEntry") or {}
    attrs = node.get("attributes") or {}
    record_id = parent.id if parent else 0
    raw_context = attrs.get("context") or info.get("contextRaw") or info.get("context") or "{}"
    resolved = record_context(parent, record_id, raw_context)
    raw_domain = next(
        (owner["domain"] for owner in (attrs, node, info) if owner.get("domain") not in (None, "")),
        None,
    )
    if raw_domain is None and node.get("name"):
        name = node["name"]
        raw_domain = parent.fields_get([name], attributes=["domain"]).get(name, {}).get("domain")
    if raw_domain is None or raw_domain is False:
        raw_domain = []
    if isinstance(raw_domain, str):
        raw_domain = record_context(parent, record_id, "{'domain': " + raw_domain + "}")["domain"]
    if not isinstance(raw_domain, list):
        raise NativeRelationContextError("invalid relation domain")
    vals = dict(entry.get("default_vals") or {})
    sources = entry.get("default_from_fields") or {}
    if sources:
        if not record_id:
            raise NativeRelationDraftContextRequired("missing parent draft default values")
        names = sorted(set(sources.values()))
        parent.check_field_access_rights("read", names)
        row = parent.read(names)[0]
        for key, name in sources.items():
            value = row[name]
            vals[key] = value[0] if value and parent._fields[name].type == "many2one" else value
    return AND([raw_domain, entry.get("domain") or []]), vals, {**context, **resolved}


def _fence(cr, model):
    # A row update forces stale repeatable-read snapshots to fail. A lock
    # alone would allow a stale duplicate lookup. Match sets can overlap
    # across keywords, companies and shared records.
    cr.execute(
        """
        INSERT INTO sc_relation_quick_create_fence (model) VALUES (%s)
        ON CONFLICT (model) DO UPDATE SET model = EXCLUDED.model
        """,
        (model,),
    )


def _match(records, domain, field, keyword):
    literal = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    exact = records.search(AND([domain, [(field, "=ilike", literal)]]), limit=2)
    return exact or records.search(AND([domain, [(field, "ilike", literal)]]), limit=2)


class _Abort(Exception):
    def __init__(self, response):
        self.response = response


def execute_quick_create(handler, model, params, context):
    keyword = handler._dig(params, "keyword")
    if not isinstance(keyword, str) or not keyword.strip():
        return handler._err(400, "请输入要新建的名称", "RELATION_QUICK_CREATE_KEYWORD_REQUIRED")
    keyword = keyword.strip()
    context = {key: value for key, value in context.items() if key in SCOPE_CONTEXT_KEYS}
    try:
        with handler._mutation_savepoint():
            parent, node, info, quick = _load_occurrence(handler, model, handler._dig(params, "source"), context)
            domain, vals, context = _conditions(parent, node, info, context)
            target = handler.env[model].with_context(context)
            name_field = quick["match_field"]
            target.check_access_rights("read")
            target.check_field_access_rights("read", [name_field, "display_name"])
            field = target._fields.get(name_field)
            if not field or not field.store:
                raise AccessError("RELATION_QUICK_CREATE_DENIED")
            # Accessing companies validates the request's company context before
            # the hidden-duplicate check runs with elevated record visibility.
            companies = target.env.companies
            domain, scope = handler._apply_record_scope(target, domain, {}, context)
            company_id = scope.get("company_id")
            if scope.get("project_operation_strategy_mismatch") or (company_id and company_id not in companies.ids):
                raise AccessError("RELATION_QUICK_CREATE_DENIED")
            company = target._fields.get("company_id")
            if company and getattr(company, "comodel_name", None) == "res.company":
                domain = AND([domain, ["|", ("company_id", "=", False), ("company_id", "in", companies.ids)]])
            conflict = handler._err(409, "无法唯一确定可用的关联记录", POLICY["conflict"])
            _fence(handler.env.cr, model)
            if quick["match"] == POLICY["match"]:
                matches = _match(target.sudo(), domain, name_field, keyword)
                vals[name_field] = keyword
            else:
                if company and vals.get("company_id"):
                    domain = AND([domain, [("company_id", "=", vals["company_id"])]])
                match_domain, create_values = target._sc_relation_quick_create_match(vals, keyword)
                matches = target.sudo().with_context(active_test=False).search(AND([domain, match_domain]), limit=2)
                vals.update(create_values)
            if len(matches) > 1:
                raise _Abort(conflict)
            if matches:
                record_id, outcome = matches.id, "matched"
            else:
                response = handler._op_create(model, {"vals": vals, "op": POLICY["operation"]}, context, False)
                if not isinstance(response, tuple):
                    raise _Abort(response)
                record_id, outcome = response[0]["id"], "created"
            allowed = target.search(AND([domain, [("id", "=", record_id)]]), limit=1)
            if not allowed:
                raise _Abort(conflict)
            label = allowed.read(["display_name"])[0]["display_name"]
            return {"id": allowed.id, "label": label, "outcome": outcome}, {"op": POLICY["operation"], "model": model}
    except _Abort as exc:
        return exc.response
    except NativeRelationDraftContextRequired:
        return handler._err(422, "关系快速创建需要新建父记录的草稿字段", RELATION_DRAFT_CONTEXT_REQUIRED)
    except ValidationError as exc:
        return handler._err(422, str(exc), "RELATION_QUICK_CREATE_KEYWORD_INVALID")
    except (AccessError, MissingError, NativeRelationContextError):
        return handler._err(403, "当前表单字段不允许快速创建", "RELATION_QUICK_CREATE_DENIED")
    except Exception as exc:
        if getattr(exc, "pgcode", None) in {"40001", "40P01", "55P03"}:
            return handler._err(409, "关联记录正在变化，请重新请求", POLICY["retry"])
        raise
