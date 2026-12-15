"""Execute native analysis for a caller-scoped recordset and a projected view."""

from odoo import _
from odoo.osv.expression import AND, OR

from .contract_lifecycle import payload_sha256
from .native_analysis_metadata import valid_field_metadata


DATE_INTERVALS = ("year", "quarter", "month", "week", "day")
AGGREGATE_OPERATORS = {"sum", "avg", "min", "max", "count", "count_distinct", "bool_and", "bool_or"}
PIVOT_AXIS_SIZE = 24
PIVOT_BRANCH_SIZE = 25
DRILLDOWN_PAGE_SIZE = 25
DRILLDOWN_PAGE_MAX = 100
PIVOT_BRANCH_FIELDS = {"date", "datetime", "many2one", "selection", "boolean", "char", "integer"}
FILTER_OPERATORS = {"=", "!=", "<", "<=", ">", ">=", "in", "not in"}


class AnalysisQueryError(ValueError):
    def __init__(self, reason, message, status=400):
        super().__init__(message)
        self.reason = reason
        self.status = status


def _native_count_measure():
    return {"name": "__count", "label": _("Count"), "fieldType": "integer"}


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
        fields["__count"] = _native_count_measure()
    if any(name not in fields for name in requested):
        raise AnalysisQueryError("ANALYSIS_FIELD_DENIED", "当前分析视图未声明该字段", 403)
    model.check_field_access_rights("read", [name for name in requested if name != "__count"])
    return [fields[name] for name in requested]


def analysis_filter_domain(model, profile, filters, search_fields):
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
        _require_field_metadata(item, field)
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
        _require_field_metadata(item, field)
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


def _require_field_metadata(item, field):
    if not valid_field_metadata(item) or item["fieldType"] != field.type:
        raise AnalysisQueryError("ANALYSIS_FIELD_METADATA_INVALID", "分析字段缺少有效的原生显示声明", 422)


def _measure_values(group, measures):
    count = group["analysis_record_count"]
    values = {}
    for index, item in enumerate(measures):
        name = item["name"]
        if name == "__count":
            values[name] = count
        elif not count and item["operator"] in {"bool_and", "bool_or"}:
            values[name] = None
        else:
            values[name] = group.get(f"analysis_value_{index}")
    return values


def _group_identity(group, groupby):
    ranges = group.get("__range") or {}
    keys = [
        (group[key][0] if isinstance(group[key], (tuple, list)) else group[key])
        if not ranges.get(key) else ranges[key]
        for key in groupby
    ]
    return payload_sha256(keys)


def pivot_layout_options(model, profile):
    """Project the current user's executable choices from the published view."""
    readable = set(model.check_field_access_rights("read", None))
    dimensions, measures = {}, {}
    for item in profile["dimensions"]:
        name = item["name"]
        field = model._fields.get(name)
        if (name in readable and not item.get("invisible") and field and field.store
                and field.type in PIVOT_BRANCH_FIELDS):
            interval = item.get("interval")
            if not interval or (field.type in {"date", "datetime"} and interval in DATE_INTERVALS):
                dimensions.setdefault(name, item)
    for item in profile["measures"]:
        name = item["name"]
        field = model._fields.get(name)
        if (name in readable and not item.get("invisible") and field and field.store
                and (item.get("aggregate") or field.group_operator) in AGGREGATE_OPERATORS):
            measures.setdefault(name, item)
    measures["__count"] = _native_count_measure()
    return dimensions, measures


def validate_pivot_layout(params, dimensions):
    if "pivot_layout" not in params:
        return None
    layout = params["pivot_layout"]
    if (params.get("view_type") != "pivot" or not isinstance(params.get("pivot_axes"), dict)
            or not isinstance(layout, dict) or set(layout) != {"row", "column"}
            or any(not isinstance(names, list) or len(names) > len(dimensions) for names in layout.values())):
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "自选透视行列轴无效")
    names = layout["row"] + layout["column"]
    if any(not isinstance(name, str) or name not in dimensions for name in names):
        raise AnalysisQueryError("ANALYSIS_FIELD_DENIED", "当前分析视图未声明可选维度", 403)
    if len(set(names)) != len(names):
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "同一维度不能重复出现在透视行列轴")
    return {
        axis: [f"{name}:{dimensions[name]['interval']}" if dimensions[name].get("interval") else name for name in values]
        for axis, values in layout.items()
    }


def _pivot_axes(params, profile, groupby, layout=None):
    axes = params.get("pivot_axes")
    if axes is None:
        return None, None
    if params.get("view_type") != "pivot" or not isinstance(axes, dict) or set(axes) != {"row", "column"}:
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "透视行列轴无效")
    row, column = axes["row"], axes["column"]
    defaults = profile.get("defaults") or {}
    configured = [layout["row"], layout["column"]] if layout is not None else [
        defaults.get("rowGroupBy", []), defaults.get("columnGroupBy", []),
    ]
    if not isinstance(row, list) or not isinstance(column, list) or row + column != params.get("dimensions", []):
        raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "透视行列轴须遵循当前视图声明")
    candidates = [configured] if layout is not None else [configured, configured[::-1]]
    for first, second in candidates:
        if (row == [name.split(":")[0] for name in first[:len(row)]]
                and column == [name.split(":")[0] for name in second[:len(column)]]):
            return {"row": groupby[:len(row)], "column": groupby[len(row):]}, {"row": first, "column": second}
    raise AnalysisQueryError("ANALYSIS_AXES_INVALID", "透视行列轴须遵循当前视图声明")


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


def _axis_entries(axes, axis_rows):
    return {
        axis: [{"key": _group_identity(group, grouping), "values": [group[spec] for spec in grouping]}
               for group in axis_rows[axis]]
        for axis, grouping in axes.items()
    }


def _axis_margins(axes, axis_rows, measures):
    return {
        axis: [{"key": _group_identity(group, grouping), **_aggregate_values(group, measures)} for group in axis_rows[axis]]
        for axis, grouping in axes.items()
    }


def _read_pivot_axes(model, domain, fields, axes, offsets):
    if (not axes or not isinstance(offsets, dict) or set(offsets) != set(axes)
            or any(type(offset) is not int or offset < 0 or offset % PIVOT_AXIS_SIZE for offset in offsets.values())
            or any(offsets[axis] and not grouping for axis, grouping in axes.items())):
        raise AnalysisQueryError("ANALYSIS_PAGE_INVALID", "透视行列分页参数无效")
    pages, navigation = {}, {}
    for axis, grouping in axes.items():
        offset = offsets[axis]
        results = model.read_group(domain, fields, grouping, offset=offset, limit=PIVOT_AXIS_SIZE + 1, lazy=False)
        pages[axis] = results[:PIVOT_AXIS_SIZE]
        navigation[axis] = {
            "offset": offset, "previousOffset": offset - PIVOT_AXIS_SIZE if offset else None,
            "nextOffset": offset + PIVOT_AXIS_SIZE if len(results) > PIVOT_AXIS_SIZE else None,
        }
    return pages, navigation


def _visible_axis_domain(axes, pages):
    return AND([
        OR([group["__domain"] for group in pages[axis]])
        for axis, grouping in axes.items() if grouping
    ])


def _branch_capable(model, axes, configured, axis):
    current = axes[axis]
    declared = configured[axis]
    if not current or len(current) >= len(declared):
        return False
    next_spec = declared[len(current)]
    names = [spec.split(":")[0] for spec in [*axes["row"], *axes["column"], next_spec]]
    return len(names) == len(set(names)) and all(
        name in model._fields and model._fields[name].store and model._fields[name].type in PIVOT_BRANCH_FIELDS
        for name in names
    )


def _branch_key(query_key, axis, parent, offset, group, grouping):
    return payload_sha256([query_key, axis, parent, offset, _group_identity(group, grouping)])


def _branch_links(model, query_key, axes, configured, axis_rows, *, parent=None, offset=0, active_axis=None):
    return {
        axis: {
            _group_identity(group, grouping): _branch_key(query_key, axis, parent, offset, group, grouping)
            for group in axis_rows[axis]
        }
        for axis, grouping in axes.items()
        if (active_axis is None or axis == active_axis) and _branch_capable(model, axes, configured, axis)
    }


def _resolve_branch(model, domain, fields, measures, profile, params, query_key, axes, configured, root_rows, *, native_windows=False):
    branch = params.get("pivot_branch")
    if not axes or not isinstance(branch, dict) or set(branch) != {"axis", "path", "offset"}:
        raise AnalysisQueryError("ANALYSIS_BRANCH_INVALID", "透视分支身份无效")
    axis, path, offset = branch["axis"], branch["path"], branch["offset"]
    if (axis not in ("row", "column") or not isinstance(path, list) or not path
            or type(offset) is not int or offset < 0 or offset % PIVOT_BRANCH_SIZE
            or any(not isinstance(node, dict) or set(node) != {"key", "offset"}
                   or not isinstance(node["key"], str) or len(node["key"]) != 64
                   or type(node["offset"]) is not int or node["offset"] < 0 or node["offset"] % PIVOT_BRANCH_SIZE
                   for node in path)
            or path[0]["offset"] != 0
            or len(path) > len(configured[axis]) - len(axes[axis])):
        raise AnalysisQueryError("ANALYSIS_BRANCH_INVALID", "透视分支身份无效")

    opposite = "column" if axis == "row" else "row"
    visible = {_group_identity(group, axes[opposite]): group for group in root_rows[opposite]}
    if native_windows:
        opposite_scope = _visible_axis_domain(
            {opposite: axes[opposite]}, {opposite: root_rows[opposite]},
        )
    else:
        opposite_scope = _pivot_margin_domain(model, axes[opposite], visible) if axes[opposite] and visible else []
    page, parent = root_rows[axis], None
    axes = dict(axes)
    descriptors = {item["name"]: item for item in profile["dimensions"]}

    for index, node in enumerate(path):
        if not _branch_capable(model, axes, configured, axis):
            raise AnalysisQueryError("ANALYSIS_BRANCH_UNAVAILABLE", "当前透视维度没有可展开的下一层", 422)
        grouping = axes[axis]
        if index:
            page = model.read_group(domain, fields, grouping, offset=node["offset"], limit=PIVOT_BRANCH_SIZE, lazy=False)
        match = next((group for group in page
                      if _branch_key(query_key, axis, parent, node["offset"], group, grouping) == node["key"]), None)
        if match is not None and not index and not native_windows:
            parent_key = _group_identity(match, grouping)
            candidates = model.read_group(
                AND([domain, _pivot_margin_domain(model, grouping, {parent_key: match})]),
                fields, grouping, lazy=False,
            )
            match = next((group for group in candidates if _group_identity(group, grouping) == parent_key), None)
        if match is None:
            raise AnalysisQueryError("ANALYSIS_BRANCH_CHANGED", "当前分支已更新，请重新打开", 409)
        domain = AND([domain, match["__domain"]])
        parent = node["key"]
        spec = configured[axis][len(grouping)]
        name, separator, grain = spec.partition(":")
        if name not in descriptors or descriptors[name].get("invisible"):
            raise AnalysisQueryError("ANALYSIS_BRANCH_UNAVAILABLE", "当前透视维度没有可展开的下一层", 422)
        model.check_field_access_rights("read", [name])
        _, next_grouping = _dimension_specs(model, [descriptors[name]], {name: grain} if separator else {})
        axes[axis] = [*grouping, *next_grouping]

    grouping = axes[axis]
    window = model.read_group(domain, fields, grouping, offset=offset, limit=PIVOT_BRANCH_SIZE + 1, lazy=False)
    children = window[:PIVOT_BRANCH_SIZE]
    dimensions, groupby = [], axes["row"] + axes["column"]
    for spec in groupby:
        name, separator, grain = spec.partition(":")
        projected, _ = _dimension_specs(model, [descriptors[name]], {name: grain} if separator else {})
        dimensions.extend(projected)
    child_groups = {_group_identity(group, grouping): group for group in children}
    bounds = _visible_axis_domain({axis: grouping}, {axis: children}) if children else []
    cells = model.read_group(AND([domain, bounds, opposite_scope]), fields, groupby, lazy=False) if children else []
    cells = [group for group in cells
             if _group_identity(group, grouping) in child_groups and _group_identity(group, axes[opposite]) in visible]
    opposite_margins = [
        group for group in model.read_group(AND([domain, opposite_scope]), fields, axes[opposite], lazy=False)
        if _group_identity(group, axes[opposite]) in visible
    ]
    axis_rows = {axis: children, opposite: list(visible.values())}

    return {
        "domain": domain, "cells": cells, "dimensions": dimensions, "groupby": groupby, "axes": axes,
        "links": _branch_links(model, query_key, axes, configured, {axis: children}, parent=parent, offset=offset, active_axis=axis),
        "next_offset": offset + PIVOT_BRANCH_SIZE if len(window) > PIVOT_BRANCH_SIZE else None,
        "margins": _axis_margins(axes, {axis: children, opposite: opposite_margins}, measures),
        "entries": _axis_entries(axes, axis_rows),
        "identity": {"axis": axis, "path": path, "offset": offset,
                     "axes": {name: [spec.split(":")[0] for spec in values] for name, values in axes.items()}},
    }


def _read_drilldown_page(model, domain, key, page):
    if not isinstance(page, dict) or set(page) != {"offset", "limit"}:
        raise AnalysisQueryError("ANALYSIS_DRILLDOWN_PAGE_INVALID", "下钻明细分页参数无效")
    offset, limit = page["offset"], page["limit"]
    if (type(offset) is not int or not 0 <= offset <= 2**53 - 1
            or type(limit) is not int or not 1 <= limit <= DRILLDOWN_PAGE_MAX):
        raise AnalysisQueryError("ANALYSIS_DRILLDOWN_PAGE_INVALID", "下钻明细分页参数无效")
    count = model.search_count(domain)
    records = model.search(domain, order="id", offset=offset, limit=limit) if offset < count else model.browse()
    return {
        "groupKey": key, "recordIds": records.ids, "recordCount": count,
        "offset": offset, "previousOffset": max(0, offset - limit) if offset else None,
        "nextOffset": offset + limit if offset + limit < count else None,
    }


def run_native_analysis(model, scope_domain, profile, params, *, search_fields=()):
    model.check_access_rights("read")
    dimensions = _select_fields(model, profile["dimensions"], params.get("dimensions", []), allow_empty=True)
    requested_measures = params.get("measures")
    if requested_measures == [] and not any(not item.get("invisible") for item in profile["measures"]):
        requested_measures = ["__count"]
    measures = _select_fields(model, profile["measures"], requested_measures, native_count=True)
    dimensions, groupby = _dimension_specs(model, dimensions, params.get("intervals", {}))
    options = pivot_layout_options(model, profile) if (
        params.get("view_type") == "pivot" and ("pivot_layout" in params
                                               or ("pivot_window" in params and "pivot_branch" not in params
                                                   and "drilldown" not in params))
    ) else None
    layout = validate_pivot_layout(params, options[0] if options else {})
    axes, configured = _pivot_axes(params, profile, groupby, layout)
    domain = AND([scope_domain, analysis_filter_domain(model, profile, params.get("filters", []), search_fields)])
    measures, fields = _measure_specs(model, domain, measures)
    offset, limit = params.get("offset", 0), params.get("limit", 100)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 200:
        raise AnalysisQueryError("ANALYSIS_PAGE_INVALID", "分析分组分页参数无效")
    root_rows, axis_navigation = None, None
    if "pivot_window" in params:
        root_rows, axis_navigation = _read_pivot_axes(model, domain, fields, axes, params["pivot_window"])
        visible = AND([domain, _visible_axis_domain(axes, root_rows)])
        window = model.read_group(visible, fields, groupby, lazy=False) if groupby else []
        allowed = {side: {_group_identity(group, axes[side]) for group in root_rows[side]} for side in axes}
        window = [
            group for group in window
            if all(_group_identity(group, grouping) in allowed[side] for side, grouping in axes.items())
        ]
        next_offset = None
    else:
        window = model.read_group(domain, fields, groupby, offset=offset, limit=limit + 1, lazy=False) if groupby else []
        next_offset = offset + limit if len(window) > limit else None
        window = window[:limit]
    query_key = payload_sha256({
        "scene": params.get("scene_key"), "revision": params.get("query_revision"),
        "user": model.env.uid, "company": model.env.company.id, "domain": domain,
        "groupby": groupby, "offset": offset, "limit": limit, "pivot_window": params.get("pivot_window"),
        "axes": axes, "layout": configured, "measures": [item["name"] for item in measures],
    })

    branch = None
    axis_rows = root_rows if root_rows is not None else {side: window for side in (axes or {})}
    if "pivot_branch" in params:
        branch = _resolve_branch(
            model, domain, fields, measures, profile, params, query_key, axes, configured, axis_rows,
            native_windows=root_rows is not None,
        )
        domain, window, dimensions = branch["domain"], branch["cells"], branch["dimensions"]
        groupby, axes, next_offset = branch["groupby"], branch["axes"], branch["next_offset"]

    def drill_key(group):
        return payload_sha256([query_key, branch["identity"] if branch else None, _group_identity(group, groupby)])

    if "drilldown" in params:
        drilldown = params["drilldown"]
        if (profile.get("defaults") or {}).get("disableLinking") is not False:
            raise AnalysisQueryError("ANALYSIS_DRILLDOWN_DENIED", "当前原生分析视图未启用下钻", 403)
        if not isinstance(drilldown, str) or not drilldown:
            raise AnalysisQueryError("ANALYSIS_DRILLDOWN_INVALID", "分析下钻身份无效")
        for group in window:
            if drill_key(group) == drilldown:
                scoped = AND([domain, group["__domain"]])
                return _read_drilldown_page(model, scoped, drilldown, params.get(
                    "drilldown_page", {"offset": 0, "limit": DRILLDOWN_PAGE_SIZE},
                ))
        raise AnalysisQueryError("ANALYSIS_DRILLDOWN_CHANGED", "当前筛选或分析分组已更新，请重新查询", 409)
    total = next(
        (root_rows[axis][0] for axis, grouping in (axes or {}).items() if not grouping and root_rows and root_rows[axis]),
        None,
    ) if not branch else None
    if total is None:
        total = model.read_group(domain, fields, [], lazy=False)[0]
    groups = [{
        "key": drill_key(group),
        "values": [group[name] for name in groupby],
        "ranges": group.get("__range") or {},
        **_aggregate_values(group, measures),
        **({"axisKeys": {axis: _group_identity(group, grouping) for axis, grouping in axes.items()}}
           if axes is not None else {}),
    } for group in window]
    extras = {}
    if axes:
        if branch:
            extras = {"pivotMargins": branch["margins"], "pivotLinks": branch["links"],
                      "pivotBranch": branch["identity"], "pivotAxisEntries": branch["entries"]}
        else:
            margins = _axis_margins(axes, root_rows, measures) if root_rows is not None else _pivot_margins(
                model, domain, fields, measures, axes, window, groupby, total,
            )
            extras = {"pivotMargins": margins, "pivotLinks": _branch_links(model, query_key, axes, configured, axis_rows)}
            if root_rows is not None:
                extras.update(pivotAxisEntries=_axis_entries(axes, root_rows), pivotWindow=axis_navigation)
            if options:
                extras["pivotOptions"] = {
                    "dimensions": list(options[0].values()), "measures": list(options[1].values()),
                    "axes": {axis: [spec.split(":")[0] for spec in grouping] for axis, grouping in configured.items()},
                }
    return {
        "scope": "filtered_dataset",
        "dimensions": dimensions,
        "measures": measures,
        "groups": groups,
        "nextOffset": next_offset,
        "totals": _aggregate_values(total, measures),
        **extras,
    }
