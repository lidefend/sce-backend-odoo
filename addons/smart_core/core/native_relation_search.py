"""Search controls and execution identity for native relation candidate lists."""

import json
from datetime import datetime
from hashlib import sha256
from xml.etree import ElementTree

from odoo import _, fields
from odoo.exceptions import AccessError
from odoo.osv.expression import AND, OR
from odoo.tools.safe_eval import safe_eval

from .contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from .native_action_search_view import native_search_items
from .native_relation_context import (
    RELATION_DRAFT_CONTEXT_REQUIRED, NativeRelationContextError, NativeRelationDraftContextRequired,
    SCOPE_KEYS, candidate_dependency_status, record_context, resolve_candidate_domain, resolve_candidate_query,
)
from .native_search_periods import (
    NATIVE_SEARCH_PERIODS, native_default_periods, native_period_domain, valid_search_periods,
)
from .relation_action_authority import _entry_source, _relation_fields, positive_relation_id


class RelationSearchError(ValueError):
    pass


_INTERVALS = {"year", "quarter", "month", "week", "day"}


def _search_scope(target):
    from dateutil.relativedelta import relativedelta

    ctx = dict(target.env.context)
    return {
        "uid": target.env.uid, "context": ctx,
        "allowed_company_ids": target.env.companies.ids, "company_id": target.env.company.id,
        "active_id": ctx.get("active_id"), "active_ids": ctx.get("active_ids") or [],
        "active_model": ctx.get("active_model"), "context_today": lambda: fields.Date.context_today(target),
        "datetime": datetime, "relativedelta": relativedelta,
    }


def _native_expression(expression, scope, default):
    return safe_eval(expression, dict(scope)) if expression else default


def compile_relation_search(target, view_id=None):
    target.check_access_rights("read")
    view = target.get_view(view_id=view_id, view_type="search")
    if view_id and view.get("id") != view_id:
        raise RelationSearchError("RELATION_SEARCH_VIEW_UNAVAILABLE")
    arch = view.get("arch")
    if not isinstance(arch, str):
        raise RelationSearchError("RELATION_SEARCH_VIEW_UNAVAILABLE")
    try:
        root = ElementTree.fromstring(arch)
    except ElementTree.ParseError as exc:
        raise RelationSearchError("RELATION_SEARCH_VIEW_UNAVAILABLE") from exc
    if root.tag != "search":
        raise RelationSearchError("RELATION_SEARCH_VIEW_UNAVAILABLE")
    metadata = target.fields_get(attributes=["type", "string"])
    scope = _search_scope(target)
    filters, grouping, facets = {}, {}, {}

    def is_group_by(node):
        try:
            context = _native_expression(node.get("context"), scope, {})
        except (TypeError, NameError, ValueError, AttributeError):
            return False
        return isinstance(context, dict) and bool(context.get("group_by"))

    def append_filter(node, identity, group):
        label = node.get("string") or node.get("name")
        try:
            options = _native_expression(node.get("context"), scope, {})
            group_fields = options.get("group_by") if isinstance(options, dict) else None
            if _native_expression(node.get("invisible"), scope, False):
                return
            domain = _native_expression(node.get("domain"), scope, [])
        except (TypeError, NameError, ValueError, AttributeError):
            filters[identity] = ({"id": identity, "label": label, "available": False, "reason_code": "RELATION_SEARCH_FILTER_UNRESOLVED"}, None)
            return
        date_field = node.get("date")
        if group_fields and set(options) == {"group_by"} and not domain and not date_field:
            declared = [group_fields] if isinstance(group_fields, str) else group_fields
            if not isinstance(declared, (list, tuple)):
                return
            for position, grouping_field in enumerate(declared):
                if not isinstance(grouping_field, str):
                    continue
                name, separator, interval = grouping_field.partition(":")
                if name not in metadata or not target._fields[name].store:
                    continue
                temporal = metadata[name].get("type") in {"date", "datetime"}
                if separator and (not temporal or interval not in _INTERVALS):
                    continue
                if temporal and not interval:
                    grouping_field = f"{name}:month"
                group_id = f"{identity}/{position}"
                grouping[group_id] = {"id": group_id, "label": label, "field": grouping_field}
            return
        foreign_context = not isinstance(options, dict) or bool(options)
        readable_date = not date_field or metadata.get(date_field, {}).get("type") in {"date", "datetime"}
        if foreign_context or not isinstance(domain, (list, tuple)) or not readable_date:
            filters[identity] = ({"id": identity, "label": label, "available": False, "reason_code": "RELATION_SEARCH_FILTER_UNRESOLVED"}, None)
            return
        row = {"id": identity, "label": label, "available": True, "combination_group": group}
        if date_field:
            row["periods"] = [{"id": key, "label": _(label)} for key, label in NATIVE_SEARCH_PERIODS.items()]
            defaults = native_default_periods(node.get("default_period"))
            if not valid_search_periods(defaults):
                filters[identity] = ({"id": identity, "label": label, "available": False,
                                      "reason_code": "RELATION_SEARCH_FILTER_UNRESOLVED"}, None)
                return
            row["default_periods"] = defaults
        filters[identity] = row, (list(domain), date_field)

    def append_facet(node, identity):
        name = node.get("name")
        if name not in metadata:
            return
        try:
            if _native_expression(node.get("invisible"), scope, False):
                return
            limit = int(node.get("limit", "200"))
            expand = bool(_native_expression(node.get("expand"), scope, False))
            counters = bool(_native_expression(node.get("enable_counters"), scope, False))
            facet_domain = _native_expression(node.get("domain"), scope, [])
            hierarchize = bool(_native_expression(node.get("hierarchize"), scope, True))
        except (TypeError, NameError, ValueError, AttributeError):
            return
        select = node.get("select") or "one"
        field_type = metadata[name].get("type")
        field = target._fields[name]
        hierarchy = False
        if select == "one" and field_type == "many2one" and hierarchize:
            related = target.env[field.comodel_name]
            hierarchy = related._parent_name in related._fields
        available = (field_type in {"many2one", "selection", "many2many"}
                     and (field_type != "many2many" or select == "multi")
                     and select in {"one", "multi"} and field.store
                     and not (facet_domain or node.get("groupby") or expand or hierarchy) and limit > 0)
        row = {"id": identity, "field": name, "label": node.get("string") or metadata[name]["string"],
               "select": select, "available": available, "count": counters, "limit": max(0, limit)}
        if not available:
            row["reason_code"] = "RELATION_SEARCH_FACET_UNSUPPORTED"
        facets[identity] = row

    for node, occurrence, group in native_search_items(root, is_group_by):
        if node.tag == "searchpanel":
            for field_index, facet in enumerate(node.findall("field")):
                append_facet(facet, f"{occurrence}/{field_index}")
        else:
            append_filter(node, occurrence, group or occurrence)
    view_id = view.get("id") or 0
    controls = [[item[0] for item in filters.values()], list(grouping.values()), list(facets.values())]
    identity_data = json.dumps([target._name, view_id, arch, controls], sort_keys=True, ensure_ascii=False)
    return view_id, sha256(identity_data.encode()).hexdigest(), filters, grouping, facets




_PROTOCOL = {
    "intent": "api.data",
    "operation": "list",
    "parameter": "relation_search",
    "filter_combination": "or_within_group_and_across_groups",
    "scope": "effective_relation_candidates",
    "facets_result": "relation_facets",
    "facet_count_scope": "current_filtered_candidates",
    "group_result": ["group_summary", "grouped_rows", "group_paging"],
    "stale": "RELATION_SEARCH_CHANGED",
    "draft_dependency": RELATION_DRAFT_CONTEXT_REQUIRED,
}
_REPLAY_SCOPE_KEYS = SCOPE_KEYS - {"context", "uid", "su", "force_company"}


def _effective_candidate_target(contract, parent, target_model, raw_context):
    source = ((contract.get("dataContract") or {}).get("dataMeta") or {}).get("sourceContext") or {}
    parent_context = {
        **parent.env.context, **(source.get("context") or {}),
        **{key: val for key, val in parent.env.context.items() if key in _REPLAY_SCOPE_KEYS},
    }
    parent = parent.with_context(parent_context)
    record_id = parent.id if parent else 0
    field_context = record_context(parent, record_id, raw_context or "{}")
    target_context = {
        **parent_context, "active_model": parent._name, "active_id": record_id or False,
        "active_ids": [record_id] if record_id else [], **field_context,
    }
    return parent, parent.env[target_model].with_context(target_context)


def _target_search_view(target, entry):
    if not (entry.get("can_open") is True and entry.get("action_id")):
        return None
    action = target.env["ir.actions.act_window"].browse(entry["action_id"]).exists()
    if action and action.res_model == target._name:
        return action.search_view_id.id or None
    return None


def project_relation_search(contract, parent, *, action_id, menu_id, published_entries):
    projected = False
    page = contract.get("pageInfo") or {}
    capabilities = ((contract.get("statusContract") or {}).get("globalStatus") or {}).get(
        "effectiveRecordCapabilities") or {}
    if page.get("viewType") != "form" or not capabilities.get("read" if parent else "create"):
        return projected
    try:
        route = _entry_source(contract, action_id, menu_id, parent, published_entries)
        if route is None and parent and action_id and not menu_id and not any(
            positive_relation_id(row.get("action_id")) == action_id for row in published_entries
        ):
            # A delivered auxiliary form may have no published navigation entry.
            # pageInfo already identifies the resolved form. The Scene target's
            # optional view type can be empty when the Action selects its form.
            scene = contract.get("sceneEnvelope") or {}
            target = scene.get("nativeTarget") or {}
            native = contract.get("nativeActionContract") or {}
            identity = native.get("identity") or {}
            native_scope = native.get("actionScope") or {}
            env = parent.env
            company_id = env.company.id
            if (
                (scene.get("identity") or {}).get("sourceAuthority") == "scene_shell_final_contract_projection"
                and target.get("actionId") == action_id and target.get("menuId") == 0
                and target.get("model") == parent._name
                and identity.get("actionId") == action_id and identity.get("model") == parent._name
                and identity.get("actionType") == "ir.actions.act_window"
                and (native.get("projectionAvailability") or {}).get("status") == "available"
                and (contract.get("runtimeContract") or {}).get("actionTarget") == "new"
                and (native_scope.get("sourceAuthority") or {}).get("kind") == "ir.actions.act_window"
                and isinstance(native_scope.get("domain"), list)
            ):
                from .project_context import apply_business_scope_domain
                from ..delivery.runtime_route_authority import published_route_authority
                from ..handlers.ui_contract_v2_authority import scene_native_target_admitted

                authority = published_route_authority(env)
                if not scene_native_target_admitted(authority, company_id, 0, action_id) or any(
                    positive_relation_id(row.get("action_id")) == action_id
                    and row.get("menu_id", 0) == 0
                    for row in authority.get("denied_actions") or []
                ):
                    raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
                # Form delivery checks record access, but not membership in the Action domain.
                scoped = parent.with_context(allowed_company_ids=[company_id], force_company=False)
                domain, scope = apply_business_scope_domain(
                    scoped, native_scope["domain"], {"company_id": company_id}, scoped.env.context,
                )
                if not scope.get("project_operation_strategy_mismatch") and scoped.search_count(
                    AND([domain, [("id", "=", parent.id)]]), limit=1,
                ):
                    route = ({"kind": "action", "action_id": action_id, "menu_id": 0}, {})
    except (AccessError, ValueError, TypeError):
        route = None
    primary = route[0] if route else None
    compiled = {}
    for node in _relation_fields(contract):
        info = node.get("fieldInfo") or {}
        entry = info.get("relation_entry") or info.get("relationEntry") or {}
        source = info.get("relationContext")
        dialog = entry.get("search_dialog")
        if not (source and isinstance(dialog, dict) and entry.get("can_read") is True):
            continue
        native = parent._fields.get(source["field"])
        model = entry.get("relation_model") or entry.get("model")
        if not native or native.comodel_name != model:
            continue
        projected = True
        if action_id and primary is None:
            entry_key = "relation_entry" if "relation_entry" in info else "relationEntry"
            info[entry_key] = {**entry, "search_dialog": {
                **dialog, "execution": {"available": False, "reason_code": "RELATION_SEARCH_SOURCE_UNAVAILABLE"},
            }}
            continue
        reference = {**source, "entry": primary}
        spec = {"available": False, "reason_code": "RELATION_SEARCH_VIEW_UNAVAILABLE", "source": reference}
        try:
            raw_context = (node.get("attributes") or {}).get("context") or info.get("contextRaw")
            candidate_parent, target = _effective_candidate_target(contract, parent, model, raw_context)
            if not candidate_parent:
                status, _binding = candidate_dependency_status(
                    candidate_parent, 0, source["field"], raw_context,
                    (node.get("attributes") or {}).get("domain"),
                )
                if status == "requires_saved_parent":
                    raise NativeRelationDraftContextRequired("missing parent draft field values")
                if status == "unresolved":
                    raise NativeRelationContextError("relation draft inputs are unavailable")
            search_view = _target_search_view(target, entry)
            key = (model, search_view, json.dumps(dict(target.env.context), default=str, sort_keys=True))
            if key not in compiled:
                compiled[key] = compile_relation_search(target, search_view)
            view_id, token, filters, groups, facets = compiled[key]
            spec = {
                **_PROTOCOL, "available": True, "source": reference,
                "view_id": view_id, "view_token": token,
                "filters": [item[0] for item in filters.values()],
                "group_by": list(groups.values()),
                "facets": list(facets.values()),
            }
        except NativeRelationDraftContextRequired:
            spec["reason_code"] = RELATION_DRAFT_CONTEXT_REQUIRED
        except (AccessError, NativeRelationContextError, RelationSearchError):
            pass
        entry_key = "relation_entry" if "relation_entry" in info else "relationEntry"
        info[entry_key] = {**entry, "search_dialog": {**dialog, "execution": spec}}
    return projected


def _request_spec(search):
    if not isinstance(search, dict) or set(search) - {"source", "view_token", "filters", "group_by", "facets", "facet_values"}:
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    if not isinstance(search.get("source"), dict) or not isinstance(search.get("view_token"), str):
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    filters = search.get("filters", [])
    facets = search.get("facets", [])
    group = search.get("group_by")
    facet_values = search.get("facet_values", {})
    if (not isinstance(filters, list) or len(filters) > 40 or not all(
            isinstance(item, dict) and set(item) <= {"id", "periods"} and isinstance(item.get("id"), str)
            for item in filters)
            or not isinstance(facets, list) or len(facets) > 20
            or not all(isinstance(name, str) for name in facets)
            or (group is not None and not isinstance(group, str))):
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    if len({item["id"] for item in filters}) != len(filters) or len(set(facets)) != len(facets):
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    if not isinstance(facet_values, dict) or len(facet_values) > 20:
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    return filters, group, facets, facet_values


def _select_filters(target, requested, definitions):
    groups = {}
    for selection in requested:
        current = definitions.get(selection["id"])
        if not current or not current[0]["available"]:
            raise RelationSearchError("RELATION_SEARCH_FILTER_UNAVAILABLE")
        row, (domain, date_field) = current
        periods = selection.get("periods", row.get("default_periods"))
        if date_field:
            if not valid_search_periods(periods):
                raise RelationSearchError("RELATION_SEARCH_FILTER_UNAVAILABLE")
            domain = AND([domain, native_period_domain(target, date_field, periods)])
        elif "periods" in selection:
            raise RelationSearchError("RELATION_SEARCH_FILTER_UNAVAILABLE")
        groups.setdefault(row["combination_group"], []).append(domain)
    return AND([OR(domains) for domains in groups.values()])


def _load_source(handler, source, target_model, params, context):
    from .native_relation_context import candidate_source
    from .project_context import record_in_business_scope

    native_source = {key: val for key, val in source.items() if key != "entry"}
    context = {**handler.env.context, **{key: val for key, val in context.items() if key in _REPLAY_SCOPE_KEYS}}
    parent, native_node = candidate_source(
        handler.env, native_source, target_model, params, context, record_in_business_scope,
    )
    route = source.get("entry")
    query = {
        "op": "model", "model": parent._name, "view_id": native_source["view_id"], "view_type": "form",
        "render_profile": "readonly" if parent else "create", "client_type": "web_pc", "delivery_profile": "full",
        "accepted_contract_versions": ["2.7.x"], "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    if parent:
        query["record_id"] = parent.id
    if route is not None:
        if not isinstance(route, dict) or set(route) - {"kind", "action_id", "menu_id", "scene_key"}:
            raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
        if route.get("kind") == "scene":
            query.update(source_type="scene_contract", scene_key=route.get("scene_key"))
        else:
            from ..handlers.ui_contract_v2_authority import native_relation_scene_key

            action, menu = route.get("action_id"), route.get("menu_id")
            if type(action) is not int or action < 1 or type(menu) is not int or menu < 0:
                raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
            query.update(action_id=action, menu_id=menu, scene_key=native_relation_scene_key(handler.env, action, menu))
            native_action = handler.env["ir.actions.act_window"].sudo().browse(action).exists()
            requested_view = native_source.get("view_id")
            if native_action and requested_view:
                action_view_ids = {
                    int(row[0])
                    for row in native_action.views
                    if row and row[0]
                }
                if int(requested_view) not in action_view_ids:
                    # Odoo may resolve the effective form from the action's
                    # view_mode when the action binds no explicit form ID.
                    # Replaying that effective view as an explicit override
                    # would be rejected; omit it and let the same action
                    # resolve the view, then verify the returned source below.
                    query.pop("view_id", None)
    result = handler.execute_intent("ui.contract.v2", payload={"params": query}, context=context)
    envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
    if isinstance(envelope, dict) and envelope.get("ok") is True:
        contract = envelope.get("data") or {}
        for node in _relation_fields(contract):
            info = node.get("fieldInfo") or {}
            entry = info.get("relation_entry") or info.get("relationEntry") or {}
            spec = ((entry.get("search_dialog") or {}).get("execution") or {})
            if spec.get("source") == source and entry.get("can_read") is True:
                return contract, parent, native_node, entry, spec
    raise AccessError("RELATION_SEARCH_SOURCE_DENIED")


def resolve_relation_operation_facts(handler, source, target_model, params, context, *, draft, admitted_fields):
    """Resolve operation facts for IR-10 parity evaluation without delivering a parent page.

    The caller supplies its server-side admitted fields. Dynamic visibility and draft
    context expressions still need parity coverage before wiring the public query.
    """
    from .native_action_view_set import build_action_view_set, resolve_requested_action_view
    from .native_relation_context import candidate_source, resolve_relation_business_domain
    from .project_context import record_in_business_scope
    from .relation_action_authority import resolve_relation_entry
    from ..delivery.runtime_route_authority import iter_published_entries, published_route_authority
    from ..security.intent_permission import check_intent_target_permission

    route = source.get("entry") if isinstance(source, dict) else None
    if not isinstance(route, dict) or route.get("kind") not in {"scene", "menu", "action"}:
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    action_id, menu_id = route.get("action_id"), route.get("menu_id")
    if type(action_id) is not int or action_id <= 0 or type(menu_id) is not int or menu_id < 0:
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    scope = {**handler.env.context, **{key: val for key, val in context.items() if key in _REPLAY_SCOPE_KEYS}}
    parent, node, ancestors = candidate_source(
        handler.env, {key: val for key, val in source.items() if key != "entry"},
        target_model, params, scope, record_in_business_scope, include_ancestors=True,
    )
    authority = published_route_authority(parent.env)
    entry = resolve_relation_entry(
        parent, action_id, menu_id, route.get("scene_key"), iter_published_entries(authority),
    )
    if not entry or entry[0] != route:
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    check_intent_target_permission(parent.env, "api.data", {
        "model": parent._name, "op": "read", "action_id": action_id, "menu_id": menu_id,
        "record_id": parent.id if parent else 0,
    })
    action = parent.env["ir.actions.act_window"].browse(action_id).exists()
    if not action or action.res_model != parent._name:
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    view_set = build_action_view_set(views=action.views, view_mode=action.view_mode)
    decision = resolve_requested_action_view(view_set, requested_view_type="form")
    form_view = decision["view"].get("viewId")
    if not form_view and decision["allowed"]:
        form_view = parent.get_view(view_type="form").get("id")
    if not decision["allowed"] or source["view_id"] != form_view:
        decision = resolve_requested_action_view(
            view_set, requested_view_id=source["view_id"], requested_view_type="form",
        )
        if not decision["allowed"]:
            raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    if any(
        (element.get(marker) or "").strip().lower() not in {"", "0", "false"}
        for element in (*ancestors, node) for marker in ("invisible", "column_invisible", "disabled")
    ):
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    field_name = source["field"]
    business_domain = resolve_relation_business_domain(
        parent, field_name, draft, admitted_fields, params, scope, record_in_business_scope,
    )
    record_id = parent.id if parent else 0
    field_context = record_context(parent, record_id, node.get("context") or "{}", draft)
    parent_domain = resolve_candidate_domain(parent, field_name, node.get("domain"), values=draft)
    target = parent.env[target_model].with_context({
        **field_context, "active_model": parent._name, "active_id": record_id or False,
        "active_ids": [record_id] if record_id else [],
    })
    target.check_access_rights("read")
    return target, AND([parent_domain, business_domain])



def prepare_relation_search(handler, model, search, params, context):
    filters, group, facet_ids, facet_values = _request_spec(search)
    contract, parent, node, entry, spec = _load_source(handler, search["source"], model, params, context)
    if spec.get("reason_code") == RELATION_DRAFT_CONTEXT_REQUIRED:
        raise NativeRelationDraftContextRequired("missing parent draft field values")
    if search["view_token"] != spec.get("view_token"):
        raise RelationSearchError("RELATION_SEARCH_CHANGED")
    parent, target = _effective_candidate_target(contract, parent, model, node.get("context"))
    _, token, definitions, groups, facets = compile_relation_search(target, _target_search_view(target, entry))
    if token != spec["view_token"]:
        raise RelationSearchError("RELATION_SEARCH_CHANGED")
    if group is not None and group not in groups:
        raise RelationSearchError("RELATION_SEARCH_GROUP_UNAVAILABLE")
    if any(key not in facets or not facets[key]["available"] for key in facet_ids):
        raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
    from .project_context import record_in_business_scope

    parent_domain = resolve_candidate_query(
        parent, node, search["source"]["field"], params, record_in_business_scope,
        handler._dig(params, "domain", []),
    )
    domain = AND([parent_domain, entry.get("domain") or [], _select_filters(target, filters, definitions),
                  select_facet_domain(target, facets, facet_values)])
    return target, domain, groups[group]["field"] if group else None, [facets[key] for key in facet_ids]


def select_facet_domain(target, facets, selected):
    domain = []
    for key, values in selected.items():
        facet = facets.get(key)
        if not facet or not facet["available"] or not isinstance(values, list) or not values:
            raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
        name = facet["field"]
        if len(values) > (1 if facet["select"] == "one" else 40):
            raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
        if target._fields[name].type == "selection":
            choices = {choice[0] for choice in target.fields_get([name])[name]["selection"]}
            valid = all(isinstance(value, str) and value in choices for value in values)
        else:
            valid = all(type(value) is int and 0 < value <= 9007199254740991 for value in values)
            if valid:
                related = target.env[target._fields[name].comodel_name].search([("id", "in", values)])
                valid = set(related.ids) == set(values)
        if not valid:
            raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
        domain.append((name, "in", values))
    return domain


def hierarchical_facet_relation_domain(target, field_name, root=None):
    """Constrain hierarchy queries through the related model's own read rules."""
    field = target._fields[field_name]
    related = target.env[field.comodel_name]
    related.check_access_rights("read")
    if field.auto_join:
        raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
    related_domain = [("id", "child_of", root)] if root is not None else [("id", "!=", False)]
    if related._active_name and related.env.context.get("active_test", True):
        related_domain.append((related._active_name, "=", True))
    return [(field_name, "any", related_domain)]


def facet_results(target, facets, domain, *, section_domains=None):
    result = []
    for facet in facets:
        method = target.search_panel_select_range if facet["select"] == "one" else target.search_panel_select_multi_range
        try:
            field = target._fields[facet["field"]]
            if field.type != "selection":
                target.env[field.comodel_name].check_access_rights("read")
            hierarchical = facet.get("hierarchical", False)
            search_domain = AND([domain, hierarchical_facet_relation_domain(target, facet["field"])]) if hierarchical else domain
            values = method(
                facet["field"], search_domain=search_domain, enable_counters=facet["count"],
                expand=False, hierarchize=hierarchical, limit=facet["limit"],
                **((section_domains or {}).get(facet["id"]) or {}),
            )
            rows = values.get("values", [])
            if rows and field.type != "selection":
                # Native range labels may be derived from grouped foreign keys.
                # Reapply the active actor's read scope to the referenced values.
                allowed = target.env[field.comodel_name].search([("id", "in", [row["id"] for row in rows])])
                readable = set(allowed.ids)
                rows = [row for row in rows if row["id"] in readable]
        except AccessError:
            result.append({"id": facet["id"], "status": "unavailable", "reason_code": "RELATION_SEARCH_FACET_UNAVAILABLE"})
            continue
        row = {"id": facet["id"]}
        parent_field = values.get("parent_field") if hierarchical else None
        if values.get("error_msg"):
            row.update(status="unavailable", reason_code="RELATION_SEARCH_FACET_LIMIT")
        else:
            row.update(status="available", values=[
                {"id": value["id"], "label": value["display_name"],
                 **({"parentId": value[parent_field] or None} if parent_field else {}),
                 **({"count": value["__count"]} if facet["count"] else {})}
                for value in rows
            ])
        result.append(row)
    return result
