"""Execute native analysis for a caller-scoped recordset and a projected view."""

from odoo import _
from odoo.osv.expression import AND, OR

from .contract_lifecycle import payload_sha256


DATE_INTERVALS = ("year", "quarter", "month", "week", "day")
AGGREGATE_OPERATORS = {"sum", "avg", "min", "max", "count", "count_distinct", "bool_and", "bool_or"}
FILTER_OPERATORS = {"=", "!=", "<", "<=", ">", ">=", "in", "not in"}


class AnalysisQueryError(ValueError):
    def __init__(self, reason, message, status=400):
        super().__init__(message)
        self.reason = reason
        self.status = status


def _select_fields(model, declared, requested, *, allow_empty=False, native_count=False):
    if (not isinstance(requested, list)
            or (not requested and not allow_empty)
            or any(not isinstance(name, str) or not name for name in requested)
            or len(set(requested)) != len(requested)):
        raise AnalysisQueryError("ANALYSIS_SELECTION_INVALID", "分析字段选择无效")
    fields = {
        entry["name"]: entry for entry in declared
        if not entry.get("invisible") and entry["name"] in model._fields
    }
    if native_count:
        fields["__count"] = {"name": "__count", "label": _("Count"), "fieldType": "integer"}
    if any(name not in fields for name in requested):
        raise AnalysisQueryError("ANALYSIS_FIELD_DENIED", "当前分析视图未声明该字段", 403)
    model.check_field_access_rights("read", [name for name in requested if name != "__count"])
    return [fields[name] for name in requested]


def _filter_domain(model, profile, filters, search_fields):
    if not isinstance(filters, list):
        raise AnalysisQueryError("ANALYSIS_FILTER_INVALID", "分析筛选必须为列表")
    declared = [*profile["dimensions"], *({"name": name} for name in search_fields if name)]
    domain = []
    for item in filters:
        if not isinstance(item, dict) or set(item) != {"field", "operator", "value"}:
            raise AnalysisQueryError("ANALYSIS_FILTER_INVALID", "分析筛选项无效")
        name, operator, value = item["field"], item["operator"], item["value"]
        _select_fields(model, declared, [name])
        if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
            raise AnalysisQueryError("ANALYSIS_FILTER_INVALID", "分析筛选操作无效")
        values = value if isinstance(value, list) else [value]
        if ((operator in {"in", "not in"}) != isinstance(value, list)
                or any(type(part) not in (str, int, float, bool) for part in values)):
            raise AnalysisQueryError("ANALYSIS_FILTER_INVALID", "分析筛选值无效")
        domain.append((name, operator, value))
    return domain


def _dimension_specs(model, selected, intervals):
    if not isinstance(intervals, dict) or set(intervals) - {item["name"] for item in selected}:
        raise AnalysisQueryError("ANALYSIS_INTERVAL_UNSUPPORTED", "日期粒度须用于当前已选择的日期维度", 422)
    descriptors, groupby = [], []
    for item in selected:
        name = item["name"]
        field = model._fields[name]
        if not field.store:
            raise AnalysisQueryError("ANALYSIS_DIMENSION_UNSUPPORTED", "该原生维度尚不能在数据库中分组", 422)
        interval = item.get("interval")
        descriptor = dict(item)
        if field.type in {"date", "datetime"}:
            interval = intervals.get(name, interval or "month")
            if interval not in DATE_INTERVALS:
                raise AnalysisQueryError("ANALYSIS_INTERVAL_UNSUPPORTED", "当前日期粒度尚未接入", 422)
            descriptor["intervalOptions"] = list(DATE_INTERVALS)
        elif interval or name in intervals:
            raise AnalysisQueryError("ANALYSIS_INTERVAL_UNSUPPORTED", "日期粒度需要日期维度", 422)
        groupby.append(f"{name}:{interval}" if interval else name)
        descriptors.append({**descriptor, "interval": interval})
    return descriptors, groupby


def _currency(model, domain, name):
    field = model._fields.get(name)
    if not field:
        raise AnalysisQueryError("ANALYSIS_CURRENCY_UNAVAILABLE", "金额度量缺少币种依据", 422)
    model.check_field_access_rights("read", [name])
    if field.store:
        groups = model.read_group(domain, [name], [name], limit=2, lazy=False)
        values = [group[name] for group in groups]
        if len(values) <= 1 and all(values):
            return values[0][0] if values else None
    else:
        related = field.related
        path = related if isinstance(related, str) else ".".join(related or ())
        currency = model.env.company.currency_id.id
        if (
            path == "company_id.currency_id" and currency
            and not model.search_count(AND([domain, [(path, "!=", currency)]]), limit=1)
        ):
            return currency
    raise AnalysisQueryError("ANALYSIS_CURRENCY_UNAVAILABLE", "统计范围内的金额没有统一币种", 422)


def _measure_specs(model, domain, selected):
    descriptors, fields = [], ["analysis_record_count:count(id)"]
    currencies = {}
    for index, item in enumerate(selected):
        name = item["name"]
        if name == "__count":
            descriptors.append({**item, "operator": "count"})
            continue
        field = model._fields[name]
        operation = item.get("aggregate") or field.group_operator
        if not field.store or operation not in AGGREGATE_OPERATORS:
            raise AnalysisQueryError("ANALYSIS_AGGREGATE_UNSUPPORTED", "该原生度量缺少可执行的聚合定义", 422)
        alias = f"analysis_value_{index}"
        fields.append(f"{alias}:{operation}({name})")
        descriptor = {**item, "operator": operation}
        if field.type == "monetary":
            name = field.currency_field
            if name not in currencies:
                currencies[name] = _currency(model, domain, name)
            descriptor["currencyId"] = currencies[name]
        descriptors.append(descriptor)
    return descriptors, fields


def _measure_values(group, measures):
    return {
        item["name"]: group["analysis_record_count"] if item["name"] == "__count" else group.get(f"analysis_value_{index}")
        for index, item in enumerate(measures)
    }


def _group_identity(group, groupby):
    ranges = group.get("__range") or {}
    keys = [
        (group[key][0] if isinstance(group[key], (tuple, list)) else group[key])
        if not ranges.get(key) else ranges[key]
        for key in groupby
    ]
    return payload_sha256(keys)


def _pivot_axes(params, profile, groupby):
    axes = params.get("pivot_axes")
    if axes is None:
        return None
    if params.get("view_type") != "pivot" or not isinstance(axes, dict) or set(axes) != {"row", "column"}:
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "透视行列轴无效")
    row, column = axes["row"], axes["column"]
    defaults = profile.get("defaults") or {}
    first = [name.split(":")[0] for name in defaults.get("rowGroupBy", [])]
    second = [name.split(":")[0] for name in defaults.get("columnGroupBy", [])]
    if (not isinstance(row, list) or not isinstance(column, list)
            or row + column != params.get("dimensions", [])
            or not (
                (row == first[:len(row)] and column == second[:len(column)])
                or (row == second[:len(row)] and column == first[:len(column)])
            )):
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "透视行列轴须遵循当前视图声明")
    return {"row": groupby[:len(row)], "column": groupby[len(row):]}


def _aggregate_values(group, measures):
    return {"measures": _measure_values(group, measures), "recordCount": group["analysis_record_count"]}


def _pivot_margin_domain(model, grouping, visible):
    """Use visible axis keys to avoid materializing unrelated margins."""
    cases = []
    for group in visible.values():
        conditions = []
        for spec in grouping:
            name = spec.split(":")[0]
            field_type = model._fields[name].type
            value = group[spec]
            if field_type in {"date", "datetime"}:
                bounds = (group.get("__range") or {}).get(spec)
                if bounds:
                    conditions.extend([(name, ">=", bounds["from"]), (name, "<", bounds["to"])])
                elif not value:
                    conditions.append((name, "=", False))
            elif field_type in {"many2one", "selection", "boolean", "char", "integer"}:
                conditions.append((name, "=", value[0] if isinstance(value, (tuple, list)) else value))
        if not conditions:
            return []
        cases.append(conditions)
    return OR(cases)


def _pivot_margins(model, domain, fields, measures, axes, window, groupby, total):
    margins = {}
    for axis, grouping in axes.items():
        visible = {_group_identity(group, grouping): group for group in window}
        if not visible:
            margins[axis] = []
            continue
        if not grouping:
            results = [total]
        elif grouping == groupby:
            results = window
        else:
            # Compute each margin at its own grain over the same authorised dataset.
            narrowed = AND([domain, _pivot_margin_domain(model, grouping, visible)])
            results = model.read_group(narrowed, fields, grouping, lazy=False)
        margins[axis] = [
            {"key": key, **_aggregate_values(group, measures)}
            for group in results if (key := _group_identity(group, grouping)) in visible
        ]
    return margins


def run_native_analysis(model, scope_domain, profile, params, *, search_fields=()):
    model.check_access_rights("read")
    dimensions = _select_fields(model, profile["dimensions"], params.get("dimensions", []), allow_empty=True)
    measures = _select_fields(model, profile["measures"], params.get("measures"), native_count=True)
    dimensions, groupby = _dimension_specs(model, dimensions, params.get("intervals", {}))
    axes = _pivot_axes(params, profile, groupby)
    domain = AND([scope_domain, _filter_domain(model, profile, params.get("filters", []), search_fields)])
    measures, fields = _measure_specs(model, domain, measures)
    offset, limit = params.get("offset", 0), params.get("limit", 100)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise AnalysisQueryError("ANALYSIS_PAGE_INVALID", "分析分组分页参数无效")
    if groupby:
        window = model.read_group(domain, fields, groupby, offset=offset, limit=limit + 1, lazy=False)
    else:
        window = []
    query_key = payload_sha256({
        "scene": params.get("scene_key"), "revision": params.get("query_revision"),
        "user": model.env.uid, "company": model.env.company.id, "domain": domain,
        "groupby": groupby, "offset": offset, "limit": limit,
    })

    def drill_key(group):
        return payload_sha256([query_key, _group_identity(group, groupby)])

    drilldown = params.get("drilldown")
    if drilldown is not None:
        if (profile.get("defaults") or {}).get("disableLinking") is not False:
            raise AnalysisQueryError("ANALYSIS_DRILLDOWN_DENIED", "当前原生分析视图未启用下钻", 403)
        if not isinstance(drilldown, str) or not drilldown:
            raise AnalysisQueryError("ANALYSIS_DRILLDOWN_INVALID", "分析下钻身份无效")
        for group in window[:limit]:
            if drill_key(group) == drilldown:
                scoped = AND([domain, group["__domain"]])
                records = model.search(scoped, order="id", limit=limit)
                return {"groupKey": drilldown, "recordIds": records.ids, "recordCount": model.search_count(scoped)}
        raise AnalysisQueryError("ANALYSIS_DRILLDOWN_CHANGED", "当前筛选或分析分组已更新，请重新查询", 409)
    total = model.read_group(domain, fields, [], lazy=False)[0]
    groups = [{
        "key": drill_key(group),
        "values": [group[name] for name in groupby],
        "ranges": group.get("__range") or {},
        **_aggregate_values(group, measures),
        **({"axisKeys": {axis: _group_identity(group, grouping) for axis, grouping in axes.items()}}
           if axes is not None else {}),
    } for group in window[:limit]]
    return {
        "scope": "filtered_dataset",
        "dimensions": dimensions,
        "measures": measures,
        "groups": groups,
        "nextOffset": offset + limit if len(window) > limit else None,
        "totals": _aggregate_values(total, measures),
        **({"pivotMargins": _pivot_margins(model, domain, fields, measures, axes, window[:limit], groupby, total)}
           if axes is not None else {}),
    }
