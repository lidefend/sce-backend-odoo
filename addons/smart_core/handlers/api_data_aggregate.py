"""Whole-scope analysis of the current published Scene and native view."""

from ast import literal_eval

from odoo import _
from odoo.exceptions import AccessError, UserError
from odoo.osv.expression import AND, OR

from ..core.base_handler import BaseIntentHandler
from ..core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from ..core.intent_operation_policy import nested_params
from ..core.native_analysis_export import export_pivot_window, xlsxwriter
from ..core.native_analysis_query import (
    DATE_INTERVALS, AnalysisQueryError, analysis_filter_domain, pivot_layout_options, run_native_analysis, validate_pivot_layout,
)
from ..core.native_analysis_search_panel import resolve_analysis_search_panel
from ..core.native_search_periods import (
    NATIVE_SEARCH_PERIODS, native_default_periods, native_period_domain, valid_search_periods,
)
from ..core.project_context import (
    apply_business_scope_domain,
    project_scope_domain,
    selected_company_id_from_context,
    selected_operation_strategy_from_context,
    selected_project_id_from_context,
)
from ..delivery.runtime_route_authority import (
    evaluate_published_action_data_scope,
    iter_published_entries,
    published_route_authority,
)


REQUEST_KEYS = {
    "scene_key", "view_type", "query_revision", "dimensions", "measures",
    "filters", "project_id", "offset", "limit", "drilldown", "drilldown_page", "pivot_axes", "pivot_layout", "pivot_branch", "pivot_window", "pivot_export", "intervals",
    # The standard Intent carrier also sends the selected business context.
    "context", "current_project_id", "company_id", "current_company_id",
    "operation_strategy", "operationStrategy", "lang", "tz",
    "search_filter", "search_filters", "search_periods", "search_panel", "favorite_filter", "search_term", "search_group",
}


def _projected_rows(rows, identity):
    index = {}
    for row in rows or []:
        if isinstance(row, dict) and row.get(identity) is not None:
            index.setdefault(str(row[identity]), []).append(row)
    return index


def _published_search_item(model, row, *, favorite=False, date_filter=None, periods=None):
    raw_domain = row.get("domain_raw") or row.get("domain")
    raw_context = row.get("context_raw") or row.get("context")
    if favorite:
        raw_domain = literal_eval(raw_domain) if isinstance(raw_domain, str) else raw_domain
        raw_context = literal_eval(raw_context) if isinstance(raw_context, str) else raw_context
    if (row.get("attributes") or {}).get("invisible") not in (None, "", "False", "0"):
        raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前分析尚不能应用该原生筛选", 422)
    _, domain, context = evaluate_published_action_data_scope(model.env, {
        "model": model._name, "domain": raw_domain, "context": raw_context,
    })
    if context.keys() - {"group_by"}:
        raise AnalysisQueryError("ANALYSIS_FILTER_CONTEXT_UNAVAILABLE", "当前分析暂不支持该筛选上下文", 422)
    if row.get("date"):
        if not date_filter:
            raise AnalysisQueryError("ANALYSIS_DATE_FILTER_UNAVAILABLE", "当前分析无法应用该原生日期筛选", 422)
        field, defaults = date_filter
        domain = AND([domain, native_period_domain(model, field, periods or defaults)])
    return domain, context.get("group_by")


def _group_specs(value):
    specs = [value] if isinstance(value, str) else value
    if not isinstance(specs, (list, tuple)) or any(not isinstance(spec, str) or not spec for spec in specs):
        raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "原生分组声明不可用", 422)
    return list(specs)


def _search_groups(model, search):
    candidates = {}
    grouped = _projected_rows(search.get("group_by"), "key")
    for key, rows in grouped.items():
        if len(rows) != 1:
            continue
        row = rows[0]
        if (row.get("attributes") or {}).get("invisible") not in (None, "", "False", "0"):
            continue
        specs = _group_specs(row.get("field"))
        candidates[key] = (row.get("label") or key, specs)
    names = sorted({spec.split(":")[0] for _, specs in candidates.values() for spec in specs})
    fields = model.fields_get(names, attributes=["string", "type", "selection"]) if names else {}
    options = {}
    for key, (label, specs) in candidates.items():
        columns = [spec.partition(":") for spec in specs]
        if all(
            name in fields and model._fields[name].store
            and (not sep or (fields[name]["type"] in {"date", "datetime"} and interval in DATE_INTERVALS))
            for name, sep, interval in columns
        ):
            options[key] = (label, specs, fields)
    return options


def _search_group_key(groups, grouping):
    specs = _group_specs(grouping)
    matching = [key for key, (_, declared, _) in groups.items() if declared == specs]
    if len(matching) != 1:
        raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "分析分组未在当前搜索视图发布", 422)
    return matching[0]


def _search_field_default(model, row, value):
    name = row["name"]
    field = model._fields.get(name)
    if (not field or row.get("filter_domain_raw") or row.get("context_raw")
            or (row.get("attributes") or {}).get("invisible") not in (None, "", "False", "0")):
        raise AnalysisQueryError("ANALYSIS_DEFAULT_FILTER_UNAVAILABLE", "当前分析无法应用原生字段默认值", 422)
    model.check_field_access_rights("read", [name])
    values = value if isinstance(value, (list, tuple)) else [value]
    if field.type == "many2one" and all(type(item) is int and item > 0 for item in values):
        return [(name, "in", list(values))]
    operator = row.get("operator") or ("ilike" if field.type in {"char", "text"} else "=")
    if operator in {"=", "ilike"} and field.type in {"char", "text", "selection", "integer", "float", "boolean", "date", "datetime"}:
        if all(type(item) in (str, int, float, bool) for item in values):
            return OR([[(name, operator, item)] for item in values])
    raise AnalysisQueryError("ANALYSIS_DEFAULT_FILTER_UNAVAILABLE", "当前分析无法应用原生字段默认值", 422)


def _selected_search_filters(params, filters):
    if "search_filters" in params:
        selection = params["search_filters"]
        if ("search_filter" in params or not isinstance(selection, list) or len(selection) > len(filters)
                or any(not isinstance(key, str) or not key for key in selection)
                or len(set(selection)) != len(selection)):
            raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前视图无法应用所选筛选", 422)
        return selection
    if "search_filter" in params:
        key = params["search_filter"]
        if not isinstance(key, str) or not key:
            raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前视图无法应用所选筛选", 422)
        return [key]
    return None


def _native_filter_domain(items):
    groups = {}
    for row, domain in items:
        group = row.get("combination_group")
        if len(items) > 1 and (not isinstance(group, str) or not group):
            raise AnalysisQueryError("ANALYSIS_FILTER_GROUP_UNAVAILABLE", "筛选组合未在当前搜索视图发布", 422)
        groups.setdefault(group, []).append(domain)
    # Each native group is a disjunction. An empty filter domain is an unrestricted alternative.
    return AND([OR(domains) for domains in groups.values() if all(domains)])


def _search_date_filters(model, filters, selection, requested):
    rows = {key: items[0] for key, items in filters.items() if len(items) == 1 and items[0].get("date")}
    names = sorted({row["date"] for row in rows.values()})
    readable = model.fields_get(names, attributes=["type"]) if names else {}
    date_filters = {}
    for key, row in rows.items():
        name = row["date"]
        attrs = row.get("attributes") or {}
        periods = native_default_periods(attrs.get("default_period"))
        if (readable.get(name, {}).get("type") in {"date", "datetime"} and model._fields[name].store
                and attrs.get("invisible") in (None, "", "False", "0") and valid_search_periods(periods)):
            date_filters[key] = (name, periods)
    if not isinstance(requested, dict) or any(
        key not in date_filters or key not in (selection or []) or not valid_search_periods(periods)
        for key, periods in requested.items()
    ):
        raise AnalysisQueryError("ANALYSIS_DATE_FILTER_UNAVAILABLE", "当前分析视图无法应用所选日期周期", 422)
    return date_filters


def _search_scope(model, scoped, search, action_context, params):
    domains = [scoped]
    filters = _projected_rows(search.get("filters"), "key")
    favorites = _projected_rows(search.get("saved_filters"), "id")
    groups = _search_groups(model, search)
    group_rows = _projected_rows(search.get("group_by"), "key")
    search_fields = _projected_rows(search.get("fields"), "name")
    selected_groups, active_defaults = [], []
    default_items = []
    selection = _selected_search_filters(params, filters)
    requested_periods = params.get("search_periods", {})
    date_filters = _search_date_filters(model, filters, selection, requested_periods)
    use_default_filters = selection is None and "favorite_filter" not in params
    if use_default_filters:
        for name, value in action_context.items():
            if not value:
                continue
            if not name.startswith("search_default_"):
                continue
            key = name[len("search_default_"):]
            matches = filters.get(key, [])
            field_rows = search_fields.get(key, [])
            if not matches and not field_rows and key in groups:
                selected_groups.append((value if type(value) is int else 100, key))
                continue
            if not matches and len(field_rows) == 1:
                domains.append(_search_field_default(model, field_rows[0], value))
                active_defaults.append(field_rows[0].get("label") or key)
                continue
            if len(matches) != 1 or field_rows:
                raise AnalysisQueryError("ANALYSIS_DEFAULT_FILTER_UNAVAILABLE", "当前分析无法应用原生默认筛选", 422)
            domain, grouping = _published_search_item(model, matches[0], date_filter=date_filters.get(key))
            if grouping:
                if key not in groups or groups[key][1] != _group_specs(grouping):
                    raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "原生默认分组不可用", 422)
                selected_groups.append((value if type(value) is int else 100, key))
            if not grouping or domain:
                default_items.append((matches[0], domain))

    selected_group_keys = [key for _, key in sorted(selected_groups, key=lambda item: item[0])]
    if not selected_group_keys and action_context.get("group_by"):
        selected_group_keys = [_search_group_key(groups, action_context["group_by"])]
    native_items = []
    if use_default_filters:
        native_items = default_items
        active_defaults.extend(row.get("label") or row["key"] for row, _ in native_items)
    for key in selection or []:
        matches = filters.get(key, [])
        if len(matches) != 1:
            raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前视图无法应用所选筛选", 422)
        row = matches[0]
        domain, grouping = _published_search_item(
            model, row, date_filter=date_filters.get(key), periods=requested_periods.get(key),
        )
        if grouping:
            selected_group_keys = [key] if key in groups and groups[key][1] == _group_specs(grouping) else [
                _search_group_key(groups, grouping),
            ]
        if not grouping or domain:
            native_items.append((row, domain))
    domains.append(_native_filter_domain(native_items))

    if "favorite_filter" in params:
        key = params["favorite_filter"]
        matches = favorites.get(key, []) if isinstance(key, str) and key else []
        if len(matches) != 1:
            raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前视图无法应用所选收藏", 422)
        domain, grouping = _published_search_item(model, matches[0], favorite=True)
        domains.append(domain)
        if grouping:
            selected_group_keys = [_search_group_key(groups, grouping)]

    if "search_group" in params:
        key = params["search_group"]
        if not isinstance(key, str) or (key and key not in groups):
            raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "分析分组未在当前搜索视图发布", 422)
        if key:
            domain, grouping = _published_search_item(model, group_rows[key][0])
            if grouping and _group_specs(grouping) != groups[key][1]:
                raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "分析分组声明不可用", 422)
            domains.append(domain)
        selected_group_keys = [key] if key else []

    declared_fields = {row.get("name") or row.get("field") for row in search.get("fields") or []}
    term = params.get("search_term", "")
    if not isinstance(term, str) or len(term) > 200:
        raise AnalysisQueryError("ANALYSIS_SEARCH_INVALID", "分析搜索内容无效")
    if term.strip():
        searchable = [name for name in sorted(declared_fields - {None, ""})
                      if name in model._fields and model._fields[name].type in {"char", "text"}]
        if not searchable:
            raise AnalysisQueryError("ANALYSIS_SEARCH_UNAVAILABLE", "该分析视图缺少可用的原生文本搜索字段", 422)
        model.check_field_access_rights("read", searchable)
        domains.append(OR([[(name, "ilike", term.strip())] for name in searchable]))
    active_filters = [row["key"] for row, _ in native_items]
    options = [{"key": key, "label": _(label)} for key, label in NATIVE_SEARCH_PERIODS.items()] if date_filters else []
    date_controls = [
        {"key": key, "label": filters[key][0].get("label") or key, "options": options,
         "activePeriods": requested_periods.get(key, defaults) if key in active_filters else []}
        for key, (_, defaults) in date_filters.items()
    ]
    return AND(domains), declared_fields, groups, selected_group_keys, active_defaults, active_filters, date_controls


def _search_analysis_layout(profile, params, search_groups, selected):
    descriptors = {field["name"]: field for field in profile["dimensions"]}
    chosen = {}
    for key in selected:
        _, specs, fields = search_groups[key]
        for spec in specs:
            name, sep, interval = spec.partition(":")
            field = fields[name]
            descriptor = descriptors.get(name, {
                "name": name, "label": field["string"], "fieldType": field["type"], "selection": field.get("selection"),
            })
            if descriptor.get("invisible"):
                raise AnalysisQueryError("ANALYSIS_SEARCH_GROUP_UNAVAILABLE", "当前分析分组不可见", 422)
            chosen.setdefault(name, {**descriptor, "interval": interval if sep else None})

    execution = {**params, "dimensions": list(chosen)}
    defaults = profile["defaults"]
    if params["view_type"] == "pivot":
        columns = [spec.split(":")[0] for spec in defaults["columnGroupBy"] if spec.split(":")[0] not in chosen]
        execution["pivot_axes"] = {"row": list(chosen), "column": columns}
        execution["dimensions"] += columns
        defaults = {**defaults, "rowGroupBy": list(chosen), "columnGroupBy": columns}
    effective_profile = {**profile, "dimensions": list({**descriptors, **chosen}.values()), "defaults": defaults}
    return effective_profile, execution


class ApiDataAggregateHandler(BaseIntentHandler):
    INTENT_TYPE = "api.data.aggregate"
    DESCRIPTION = "Published Scene whole-scope native view analysis"
    EXECUTION_POLICIES = ("read",)
    EXECUTION_FAMILY = "native_crud"
    SOURCE_KIND = "native_analysis_execution"
    SOURCE_AUTHORITIES = ("published.scene", "ir.actions.act_window", "ir.ui.view", "odoo.orm")

    def handle(self, payload=None, ctx=None):
        params = nested_params(payload if payload is not None else self.params)
        try:
            return self._aggregate(params), {}
        except AnalysisQueryError as exc:
            return self._error(exc.status, exc.reason, str(exc))
        except AccessError:
            return self._error(403, "ANALYSIS_SCOPE_DENIED", "当前用户无权读取该分析范围")
        except (SyntaxError, ValueError, UserError):
            return self._error(422, "ANALYSIS_QUERY_UNAVAILABLE", "当前原生分析查询无法执行")

    @staticmethod
    def _error(status, reason, message):
        return {"ok": False, "code": status, "error": {"code": reason, "reason_code": reason, "message": message}}

    def _aggregate(self, params):
        scene = params.get("scene_key")
        view_type = params.get("view_type")
        revision = params.get("query_revision")
        project = params.get("project_id")
        request_context = params.get("context", {})
        if (
            params.keys() - REQUEST_KEYS or not isinstance(scene, str) or not scene.strip()
            or view_type not in ("pivot", "graph") or not isinstance(revision, str) or not revision
            or not isinstance(request_context, dict)
            or (project is not None and (type(project) is not int or project <= 0))
        ):
            raise AnalysisQueryError("ANALYSIS_REQUEST_INVALID", "分析请求必须提供场景、视图及契约版本")
        exporting = "pivot_export" in params
        if exporting and (params["pivot_export"] != "xlsx" or view_type != "pivot"
                          or "pivot_window" not in params or "drilldown" in params
                          or "drilldown_page" in params or xlsxwriter is None):
            raise AnalysisQueryError("ANALYSIS_EXPORT_UNAVAILABLE", "当前分析窗口无法导出", 422)
        if "drilldown_page" in params and "drilldown" not in params:
            raise AnalysisQueryError("ANALYSIS_DRILLDOWN_PAGE_INVALID", "分页须基于当前分析分组")
        if any(source.get(key) for source in (self.context, request_context)
               for key in ("preview_token", "business_config_preview_token")):
            raise AccessError("ANALYSIS_PREVIEW_NOT_AUTHORIZED")
        company = self.env.company.id
        if any(
            selected_company_id_from_context(source) not in (0, company)
            for source in (params, request_context, self.env.context)
        ):
            raise AccessError("ANALYSIS_COMPANY_SCOPE_MISMATCH")
        authority = published_route_authority(self.env)
        entries = [
            row for row in iter_published_entries(authority)
            if (row.get("scene_key") == scene or any(
                ref.get("scene_key") == scene for ref in row.get("scene_references") or []
                if isinstance(ref, dict)
            ))
            and row.get("allowed") is not False and row.get("allowed_operation") in {"read", "write"}
        ]
        if len(entries) != 1 or (authority.get("principal_scope") or {}).get("company_id") != company:
            raise AccessError("ANALYSIS_SCENE_NOT_AUTHORIZED")
        entry = entries[0]
        if (entry.get("action_model") != "ir.actions.act_window" or not entry.get("action_id")
                or entry.get("context_requirements") or not entry.get("model")):
            raise AccessError("ANALYSIS_SCENE_TARGET_UNAVAILABLE")

        # The page owner resolves the actual effective view and field projection.
        result = self.execute_intent("ui.contract.v2", payload={"params": {
            "source_type": "scene_contract",
            "scene_key": scene,
            "view_type": view_type,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }})
        reply = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        if not reply.get("ok") or not isinstance(reply.get("data"), dict):
            raise AccessError("ANALYSIS_VIEW_NOT_AUTHORIZED")
        contract = reply["data"]
        target = contract.get("sceneEnvelope", {}).get("nativeTarget", {})
        if (
            target.get("actionId") != entry["action_id"]
            or (target.get("menuId") or 0) != (entry.get("menu_id") or 0)
            or target.get("model") != entry["model"]
            or contract.get("pageInfo", {}).get("viewType") != view_type
        ):
            raise AccessError("ANALYSIS_VIEW_NOT_AUTHORIZED")
        profile = (contract.get("layoutContract") or {}).get(f"{view_type}Profile")
        if not profile:
            raise AnalysisQueryError("ANALYSIS_PROFILE_UNAVAILABLE", "当前视图缺少原生分析声明", 422)
        if revision != profile.get("queryRevision"):
            raise AnalysisQueryError("ANALYSIS_CONTRACT_CHANGED", "分析视图契约已更新，请重新打开页面", 409)

        env = self.env(context={
            "allowed_company_ids": [company],
            "lang": self.env.lang,
            "tz": self.env.user.tz or "UTC",
        })
        context, domain, action_context = evaluate_published_action_data_scope(env, entry)
        model = env[entry["model"]].with_context(context).sudo(False)
        scopes = (params, request_context, self.env.context, context)
        projects = {selected_project_id_from_context(source) for source in scopes} - {0}
        if project:
            projects.add(project)
        strategies = {selected_operation_strategy_from_context(source) for source in scopes} - {""}
        if len(projects) > 1:
            raise AccessError("ANALYSIS_PROJECT_SCOPE_MISMATCH")
        if len(strategies) > 1:
            raise AccessError("ANALYSIS_OPERATION_SCOPE_MISMATCH")
        selected = next(iter(projects), 0)
        if selected and not project_scope_domain(model, selected):
            raise AnalysisQueryError("ANALYSIS_PROJECT_SCOPE_UNAVAILABLE", "当前报表未提供项目范围", 422)
        scoped, _ = apply_business_scope_domain(model, domain, {
            "company_id": company,
            "current_project_id": selected,
            "operation_strategy": next(iter(strategies), ""),
        }, context)
        search = contract.get("searchContract") or {}
        authority_domain = scoped
        scoped, search_fields, groups, selected, defaults, active_filters, date_controls = _search_scope(
            model, scoped, search, action_context, params,
        )
        execution = params
        if selected:
            if "pivot_layout" in params:
                validate_pivot_layout(params, pivot_layout_options(model, profile)[0])
            profile, execution = _search_analysis_layout(profile, params, groups, selected)
            execution.pop("pivot_layout", None)
        panel = []
        if (search.get("search_panel") or {}).get("sections") or "search_panel" in params:
            search_domain = AND([scoped, analysis_filter_domain(model, profile, execution.get("filters", []), search_fields)])
            scoped, panel = resolve_analysis_search_panel(
                model, search.get("search_panel"), authority_domain, search_domain, action_context, params,
                controls=not exporting and "drilldown" not in params and "pivot_branch" not in params,
            )
            execution = {**execution, "filters": []}
        result = run_native_analysis(model, scoped, profile, execution, search_fields=search_fields)
        if view_type == "pivot" and "pivot_window" in execution and "drilldown" not in params:
            if exporting:
                if not result.get("totals", {}).get("recordCount"):
                    raise AnalysisQueryError("ANALYSIS_EXPORT_UNAVAILABLE", "当前透视范围没有可导出的记录", 422)
                axes = (result.get("pivotBranch") or {}).get("axes") or execution["pivot_axes"]
                title = contract.get("pageInfo", {}).get("title")
                return export_pivot_window(result, axes, title, search=search)
            result["pivotExport"] = "xlsx" if xlsxwriter is not None else None
        if "drilldown" not in params:
            result["search"] = {
                "groups": [{"key": key, "label": item[0]} for key, item in groups.items()],
                "selectedGroups": selected, "defaultFilters": defaults, "activeFilters": active_filters,
                "pivotAxes": execution.get("pivot_axes"), "dateFilters": date_controls, "panel": panel,
            }
        return result
