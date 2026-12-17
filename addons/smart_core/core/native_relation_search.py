"""Search controls and execution identity for native relation candidate lists."""

import json
from dataclasses import dataclass
from datetime import datetime, time, timezone
from hashlib import sha256
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

from odoo import _, fields
from odoo.exceptions import AccessError
from odoo.osv.expression import AND, OR
from odoo.tools.safe_eval import safe_eval

from .contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from .native_relation_context import (
    RELATION_DRAFT_CONTEXT_REQUIRED, NativeRelationContextError, NativeRelationDraftContextRequired,
    SCOPE_KEYS, candidate_dependency_status, record_context, resolve_relation_search_domain,
)
from .native_relation_search_scope import RelationSearchOperation, bind_relation_search_operation
from .relation_action_authority import _entry_source, _relation_fields


class RelationSearchError(ValueError):
    pass


_PERIODS = {
    "this_month": "本月",
    "last_month": "上月", "antepenultimate_month": "上上月",
    "first_quarter": "第一季度", "second_quarter": "第二季度",
    "third_quarter": "第三季度", "fourth_quarter": "第四季度",
    "this_year": "本年", "last_year": "上年", "antepenultimate_year": "上上年",
}
_INTERVALS = {"year", "quarter", "month", "week", "day"}


_MONTH_OFFSETS = {"this_month": 0, "last_month": -1, "antepenultimate_month": -2}
_QUARTER_MONTHS = {"first_quarter": 1, "second_quarter": 4, "third_quarter": 7, "fourth_quarter": 10}
_YEAR_OFFSETS = {"this_year": 0, "last_year": -1, "antepenultimate_year": -2}


def _shift_month(date, months):
    year, month = divmod(date.year * 12 + date.month - 1 + months, 12)
    return date.replace(year=year, month=month + 1, day=1)


def _date_bounds(today, periods):
    years, parts = [], []
    for period in periods:
        if period in _YEAR_OFFSETS:
            years.append(today.year + _YEAR_OFFSETS[period])
        elif period in _MONTH_OFFSETS:
            month = _shift_month(today, _MONTH_OFFSETS[period])
            parts.append((month.year, month.month, 1))
        else:
            parts.append((today.year, _QUARTER_MONTHS[period], 3))
    if years and parts:
        parts = [(year, month, months) for year in years for _, month, months in parts]
    elif years:
        parts = [(year, 1, 12) for year in years]
    for year, month, months in parts:
        start = today.replace(year=year, month=month, day=1)
        yield start, _shift_month(start, months)


def _date_domain(target, field_name, start, stop):
    if target._fields[field_name].type == "datetime":
        tz = ZoneInfo(target.env.context.get("tz") or target.env.user.tz or "UTC")

        def utc_midnight(value):
            local = datetime.combine(value, time.min, tzinfo=tz)
            return fields.Datetime.to_string(local.astimezone(timezone.utc).replace(tzinfo=None))

        start, stop = utc_midnight(start), utc_midnight(stop)
    else:
        start, stop = fields.Date.to_string(start), fields.Date.to_string(stop)
    return [(field_name, ">=", start), (field_name, "<", stop)]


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

    def visit(container, path):
        group_start = 0
        for index, node in enumerate(container):
            occurrence = f"{path}/{index}"
            if node.tag != "filter":
                group_start = index + 1
            if node.tag == "group":
                visit(node, occurrence)
            elif node.tag == "filter":
                if append_filter(node, occurrence, f"{path}/{group_start}"):
                    group_start = index + 1
            elif node.tag == "searchpanel":
                for field_index, facet in enumerate(node.findall("field")):
                    append_facet(facet, f"{occurrence}/{field_index}")

    def append_filter(node, identity, group):
        label = node.get("string") or node.get("name")
        try:
            options = _native_expression(node.get("context"), scope, {})
            group_fields = options.get("group_by") if isinstance(options, dict) else None
            if _native_expression(node.get("invisible"), scope, False):
                return bool(group_fields)
            domain = _native_expression(node.get("domain"), scope, [])
        except (TypeError, NameError, ValueError, AttributeError):
            filters[identity] = ({"id": identity, "label": label, "available": False, "reason_code": "RELATION_SEARCH_FILTER_UNRESOLVED"}, None)
            return
        date_field = node.get("date")
        if group_fields and set(options) == {"group_by"} and not domain and not date_field:
            declared = [group_fields] if isinstance(group_fields, str) else group_fields
            if not isinstance(declared, (list, tuple)):
                return True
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
            return True
        foreign_context = not isinstance(options, dict) or bool(options)
        readable_date = not date_field or metadata.get(date_field, {}).get("type") in {"date", "datetime"}
        if foreign_context or not isinstance(domain, (list, tuple)) or not readable_date:
            filters[identity] = ({"id": identity, "label": label, "available": False, "reason_code": "RELATION_SEARCH_FILTER_UNRESOLVED"}, None)
            return
        row = {"id": identity, "label": label, "available": True, "combination_group": group}
        if date_field:
            row["periods"] = [{"id": key, "label": _(label)} for key, label in _PERIODS.items()]
            defaults = [key.strip() for key in (node.get("default_period") or "this_month").split(",")]
            if any(key not in _PERIODS for key in defaults):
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

    visit(root, "/search")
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
_ACTOR_SCOPE_KEYS = SCOPE_KEYS - {"context", "uid", "su", "force_company"}


def _effective_candidate_target(contract, parent, target_model, raw_context):
    source = ((contract.get("dataContract") or {}).get("dataMeta") or {}).get("sourceContext") or {}
    parent_context = {
        **parent.env.context, **(source.get("context") or {}),
        **{key: val for key, val in parent.env.context.items() if key in _ACTOR_SCOPE_KEYS},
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


def _read_search_definition(target, entry, compiled):
    view_id = _target_search_view(target, entry)
    env = target.env
    key = (
        id(env.cr), env.uid, env.su, env.company.id, tuple(env.companies.ids),
        target._name, view_id, json.dumps(dict(env.context), default=str, sort_keys=True),
    )
    if key not in compiled:
        compiled[key] = compile_relation_search(target, view_id)
    return compiled[key]


def _searchable_occurrences(form, parent, *, action_id, menu_id, published_entries):
    """Read relation authority from the effective form facts shared by both consumers."""
    page = form.get("pageInfo") or {}
    capabilities = ((form.get("statusContract") or {}).get("globalStatus") or {}).get(
        "effectiveRecordCapabilities") or {}
    if (
        page.get("model") != parent._name or page.get("viewType") != "form"
        or capabilities.get("read" if parent else "create") is not True
    ):
        return
    try:
        route = _entry_source(form, action_id, menu_id, parent, published_entries)
    except AccessError:
        route = None
    primary = route[0] if route else None
    for node in _relation_fields(form):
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
        reference = {**source, "entry": primary}
        raw_context = (node.get("attributes") or {}).get("context") or info.get("contextRaw")
        yield reference, model, entry, info, raw_context, (node.get("attributes") or {}).get("domain")


def _search_target(form, parent, field_name, model, raw_context, raw_domain):
    candidate_parent, target = _effective_candidate_target(form, parent, model, raw_context)
    if not candidate_parent:
        dependency, _binding = candidate_dependency_status(
            candidate_parent, 0, field_name, raw_context, raw_domain,
        )
        if dependency == "unresolved":
            raise NativeRelationContextError("unresolved relation dependency")
        if dependency == "requires_saved_parent":
            raise NativeRelationDraftContextRequired("missing parent draft field values")
    return candidate_parent, target


def _search_spec(source, definition):
    view_id, token, filters, groups, facets = definition
    return {
        **_PROTOCOL, "available": True, "source": source,
        "view_id": view_id, "view_token": token,
        "filters": [item[0] for item in filters.values()],
        "group_by": list(groups.values()),
        "facets": list(facets.values()),
    }


def project_relation_search(contract, parent, *, action_id, menu_id, published_entries):
    projected = False
    compiled = {}
    for source, model, entry, info, raw_context, raw_domain in _searchable_occurrences(
        contract, parent, action_id=action_id, menu_id=menu_id, published_entries=published_entries,
    ):
        projected = True
        spec = {"available": False, "reason_code": "RELATION_SEARCH_VIEW_UNAVAILABLE", "source": source}
        if action_id and source["entry"] is None:
            spec = {"available": False, "reason_code": "RELATION_SEARCH_SOURCE_UNAVAILABLE"}
        else:
            try:
                _, target = _search_target(contract, parent, source["field"], model, raw_context, raw_domain)
                spec = _search_spec(source, _read_search_definition(target, entry, compiled))
            except NativeRelationDraftContextRequired:
                spec["reason_code"] = RELATION_DRAFT_CONTEXT_REQUIRED
            except (AccessError, NativeRelationContextError, RelationSearchError):
                pass
        entry_key = "relation_entry" if "relation_entry" in info else "relationEntry"
        info[entry_key] = {**entry, "search_dialog": {**entry["search_dialog"], "execution": spec}}
    return projected


@dataclass(frozen=True)
class RelationSearchAuthority:
    parent: object
    target: object
    entry: dict
    raw_domain: str | None


def resolve_relation_search_authority(form, operation, *, action_id, menu_id, published_entries):
    matches = [
        entry for source, model, entry, _, _, _ in _searchable_occurrences(
            form, operation.parent, action_id=action_id, menu_id=menu_id,
            published_entries=published_entries,
        )
        if source == operation.source and model == operation.model and (not action_id or source["entry"])
    ]
    if len(matches) != 1:
        raise AccessError("RELATION_SEARCH_SOURCE_DENIED")
    raw_domain = operation.native_node.get("domain")
    parent, target = _search_target(
        form, operation.parent, operation.source["field"], operation.model,
        operation.native_node.get("context"), raw_domain,
    )
    return RelationSearchAuthority(parent, target, matches[0], raw_domain)


def restore_eager_relation_presentations(contract, *, model, build, entry_owners):
    """Keep eager display only where the same occurrence cannot fetch it on demand."""
    retained = set()
    owners_by_widget_id = {}
    for node in _relation_fields(contract):
        info = node.get("fieldInfo") or {}
        entry = info.get("relation_entry") or info.get("relationEntry") or {}
        dialog = entry.get("search_dialog") or {}
        if dialog.get("presentation") == "deferred" and (dialog.get("execution") or {}).get("available") is True:
            # Presentation carriers are copies of this same native occurrence.
            # The frontend reads execution authority from its fieldInfo.
            retained.update(id(owner) for _container, _key, owner in entry_owners(node))
            if node.get("widgetId") and node.get("containerId"):
                owners_by_widget_id[node["widgetId"]] = node["containerId"]

    pending = [contract]
    built = {}
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(value)
            continue
        if not isinstance(value, dict):
            continue
        for widget in value.get("widgetList") or []:
            if not isinstance(widget, dict):
                continue
            owner = owners_by_widget_id.get(widget.get("widgetId"))
            if owner and owner == widget.get("ownerContainerId"):
                retained.update(
                    id(entry) for _container, _key, entry in entry_owners({"widgetList": [widget]})
                )
        dialog = value.get("search_dialog")
        if isinstance(dialog, dict) and dialog.get("presentation") == "deferred":
            execution = dialog.get("execution") or {}
            if id(value) not in retained and execution.get("available") is not True:
                target = value.get("relation_model") or value.get("model")
                if target not in built:
                    built[target] = build(target, model_name=model)
                value["search_dialog"] = {**built[target], **({"execution": execution} if execution else {})}
        pending.extend(value.values())


def _request_spec(search):
    if not isinstance(search, dict) or set(search) - {
        "source", "view_token", "filters", "group_by", "facets", "facet_values", "include_presentation", "draft_value",
    }:
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    if (not isinstance(search.get("source"), dict) or not isinstance(search.get("view_token"), str)
            or type(search.get("include_presentation", False)) is not bool):
        raise RelationSearchError("RELATION_SEARCH_INVALID")
    if "draft_value" in search and (
        type(search["draft_value"]) is not int or not 0 < search["draft_value"] <= 9007199254740991
    ):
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
            allowed = {period["id"] for period in row["periods"]}
            if (not isinstance(periods, list) or not periods or len(periods) > len(allowed)
                    or not all(isinstance(period, str) and period in allowed for period in periods)
                    or len(set(periods)) != len(periods)):
                raise RelationSearchError("RELATION_SEARCH_FILTER_UNAVAILABLE")
            today = fields.Date.context_today(target)
            date_domains = [_date_domain(target, date_field, start, stop)
                            for start, stop in _date_bounds(today, periods)]
            domain = AND([domain, OR(date_domains)])
        elif "periods" in selection:
            raise RelationSearchError("RELATION_SEARCH_FILTER_UNAVAILABLE")
        groups.setdefault(row["combination_group"], []).append(domain)
    return AND([OR(domains) for domains in groups.values()])


def _load_source(handler, source, target_model, params, context, *, include_presentation):
    from .intent_router import execute_nested_intent
    from .native_relation_context import candidate_source
    from .project_context import record_in_business_scope

    native_source = {key: val for key, val in source.items() if key != "entry"}
    context = {**handler.env.context, **{key: val for key, val in context.items() if key in _ACTOR_SCOPE_KEYS}}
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
    operation = RelationSearchOperation(source, parent, native_node, target_model, include_presentation)
    result = execute_nested_intent(
        handler, "ui.contract.v2", payload={"params": query}, context=context,
        handler_scope=lambda child: bind_relation_search_operation(child, operation),
    )
    authority = getattr(result, "data", None)
    if getattr(result, "ok", False) is True and isinstance(authority, RelationSearchAuthority):
        return authority
    raise AccessError("RELATION_SEARCH_SOURCE_DENIED")


def prepare_relation_search(handler, model, search, params, context):
    from .project_context import record_in_business_scope

    filters, group, facet_ids, facet_values = _request_spec(search)
    authority = _load_source(
        handler, search["source"], model, params, context,
        include_presentation=search.get("include_presentation", False),
    )
    parent, target, entry = authority.parent, authority.target, authority.entry
    definition = compile_relation_search(target, _target_search_view(target, entry))
    _, token, definitions, groups, facets = definition
    if search["view_token"] != token:
        raise RelationSearchError("RELATION_SEARCH_CHANGED")

    if group is not None and group not in groups:
        raise RelationSearchError("RELATION_SEARCH_GROUP_UNAVAILABLE")
    if any(key not in facets or not facets[key]["available"] for key in facet_ids):
        raise RelationSearchError("RELATION_SEARCH_FACET_UNAVAILABLE")
    native_domain = resolve_relation_search_domain(
        parent, search["source"]["field"], authority.raw_domain, search.get("draft_value"),
        params=params, context=dict(parent.env.context), in_scope=record_in_business_scope,
    )
    domain = AND([native_domain, entry.get("domain") or [],
                  _select_filters(target, filters, definitions), _select_facets(target, facets, facet_values)])
    presentation = None
    if search.get("include_presentation"):
        dialog = entry.get("search_dialog") or {}
        columns, fields, limit = (dialog.get(key) for key in ("columns", "read_fields", "limit"))
        if (
            not isinstance(columns, list) or not columns
            or not isinstance(fields, list) or "id" not in fields
            or not all(isinstance(name, str) and name.strip() == name and name for name in fields)
            or not all(
                isinstance(column, dict) and column.get("name") in fields
                and isinstance(column.get("label"), str) and column["label"].strip()
                for column in columns
            )
            or type(limit) is not int or limit < 1
        ):
            raise RelationSearchError("RELATION_SEARCH_PRESENTATION_UNAVAILABLE")
        presentation = {**dialog, "execution": _search_spec(search["source"], definition)}
    return target, domain, groups[group]["field"] if group else None, [facets[key] for key in facet_ids], presentation


def _select_facets(target, facets, selected):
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


def facet_results(target, facets, domain):
    result = []
    for facet in facets:
        method = target.search_panel_select_range if facet["select"] == "one" else target.search_panel_select_multi_range
        try:
            field = target._fields[facet["field"]]
            if field.type != "selection":
                target.env[field.comodel_name].check_access_rights("read")
            values = method(
                facet["field"], search_domain=domain, enable_counters=facet["count"],
                expand=False, hierarchize=False, limit=facet["limit"],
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
        if values.get("error_msg"):
            row.update(status="unavailable", reason_code="RELATION_SEARCH_FACET_LIMIT")
        else:
            row.update(status="available", values=[
                {"id": value["id"], "label": value["display_name"],
                 **({"count": value["__count"]} if facet["count"] else {})}
                for value in rows
            ])
        result.append(row)
    return result
