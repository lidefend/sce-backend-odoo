"""Derive the initial native form draft from the current server contract."""

import math



def _nodes(rows):
    for node in rows:
        yield node
        for key in ("children", "pages", "tabs", "items", "nodes"):
            yield from _nodes(node.get(key) or [])


def _ids(value):
    if not isinstance(value, (list, tuple)):
        value = [value]
    result = []
    for item in value:
        if isinstance(item, (list, tuple)):
            item = item[0] if item else None
        if isinstance(item, dict):
            item = item.get("id")
        try:
            number = int(item)
        except (ValueError, TypeError):
            continue
        if type(item) is not bool and number > 0 and number not in result:
            result.append(number)
    return result


def _native_value(kind, value, descriptor):
    if kind == "boolean":
        return bool(value)
    if kind == "many2one":
        return next(iter(_ids(value)), False)
    if kind == "many2many":
        if isinstance(value, (list, tuple)) and value and all(
            isinstance(item, (list, tuple)) and len(item) >= 2 and type(item[0]) is int
            and 0 <= item[0] <= 6 for item in value
        ):
            return value
        return [[6, 0, _ids(value)]]
    if kind == "one2many":
        if not value:
            return []
        raise ValueError("initial one2many rows require explicit normalization")
    if kind in {"integer", "float", "monetary"}:
        if value is None:
            return None
        if type(value) is bool or value == "":
            return False
        try:
            number = float(value)
        except (ValueError, TypeError):
            return False
        if not math.isfinite(number):
            return False
        if kind == "integer":
            return int(number)
        digits = descriptor.get("digits") or []
        if kind == "monetary" and len(digits) == 2 and type(digits[1]) is int and 0 <= digits[1] <= 20:
            factor = 10 ** digits[1]
            number = math.floor((number + math.ulp(1.0)) * factor + 0.5) / factor
        return int(number) if number.is_integer() else number
    if kind == "date":
        return str(value)[:10] if value else False
    if kind == "datetime":
        return str(value).replace("T", " ") if value else False
    if kind in {"char", "text", "html"}:
        if type(value) is bool:
            return "true" if value else "false"
        return str(value) if value is not None else ""
    return value


def _present(value, kind):
    if value is False:
        return kind == "boolean"
    return bool(value)


def derive_initial_input(actor, form, source, scene_params, *, read_defaults=None):
    """Read only current server-owned declarations and native defaults."""
    from ..handlers.api_data import ApiDataHandler
    from ..handlers.ui_contract_v2 import _merge_route_default_context
    from ..handlers.ui_contract_v2_projection import project_onchange_widget_status

    data = form["dataContract"]
    meta = data["dataMeta"]
    identity = meta["sourceContext"]
    model = form["pageInfo"]["model"]
    target = form["sceneEnvelope"]["nativeTarget"]
    primary = data["dataSource"]["primary"]
    params = primary["params"]
    if (primary.get("intent") or primary.get("query")) != "api.data" or params.get("op") != "default_get" or params.get("model") != model:
        raise ValueError("create form does not declare its authoritative defaults")
    nodes = list(_nodes(form["layoutContract"]["containerTree"]))
    fields = {
        widget["fieldCode"]: widget["fieldDescriptor"]
        for node in nodes
        for widget in node.get("widgetList") or []
        if widget.get("fieldCode") and widget.get("fieldDescriptor")
    }
    kinds = {name: descriptor.get("fieldType") or "" for name, descriptor in fields.items()}
    default_fields = sorted(set(params["fields"]) & (fields.keys() | {"display_name"}))
    default_context = params.get("context") or {}
    default_request = {**params, "fields": default_fields, "context": default_context}
    if read_defaults is None:
        def read_defaults(request):
            result = ApiDataHandler(actor).run(payload={"params": request})
            if not isinstance(result, tuple) or len(result) != 2:
                raise ValueError("create form default source did not return data")
            return result[0]
    explicit_defaults = read_defaults(default_request).get("record")
    if not isinstance(explicit_defaults, dict):
        raise ValueError("create form default source did not return a record")
    main_data = data.get("mainData") or {}
    defaults = dict(main_data)
    route_defaults = _merge_route_default_context(scene_params.get("context") or {}, scene_params.get("context_raw") or scene_params.get("contextRaw"))
    for context in (route_defaults, identity.get("context") or {}):
        for key, value in context.items():
            if not key.startswith("default_") or key.endswith("_label"):
                continue
            name = key[8:]
            if not _present(defaults.get(name), kinds.get(name)):
                defaults[name] = value
    for name, value in explicit_defaults.items():
        previous = defaults.get(name)
        defaults[name] = previous if (
            kinds.get(name) == "many2one" and type(value) is int and value > 0
            and isinstance(previous, (tuple, list)) and len(previous) == 2 and previous[0] == value
            and isinstance(previous[1], str) and previous[1].strip()
        ) else value
    values = {name: _native_value(kinds[name], defaults.get(name, ""), descriptor)
              for name, descriptor in fields.items()}
    order = dict.fromkeys(
        [node.get("fieldCode") or node.get("name") for node in nodes if node.get("type") == "field"]
        + list(fields)
    )
    rules = form.get("actionContract", {}).get("actionRuleList") or []
    onchange_names = {
        rule.get("sourceWidgetId", "")[6:] for rule in rules
        if rule.get("sourceWidgetId", "").startswith("field.")
        and rule.get("triggerType", "").lower() in {"change", "select", "blur"}
        and rule.get("dispatchMode", "").lower().startswith("server")
    }
    # The initial UI's changed-field selection starts from the delivered status.
    # The handler still independently checks live draft admission before Odoo.
    _, editable = project_onchange_widget_status(
        form, source, (), {name: values[name] for name in onchange_names & values.keys()}, set(fields),
    )
    onchange_params = {
        "model": model, "view_id": identity["formViewId"], "values": values,
        "changed_fields": [name for name in order if name in editable and name in defaults and name in onchange_names],
        "context": {
            **(identity.get("context") or {}),
            "active_action_id": target["actionId"], "active_menu_id": target["menuId"],
        },
        "include_v2_patch": True,
    }
    return {"values": defaults, "onchange_params": onchange_params, "default_reads": {
        "op": default_request["op"], "model": model, "fields": default_fields,
        "context": default_context, "record": explicit_defaults,
    }}
