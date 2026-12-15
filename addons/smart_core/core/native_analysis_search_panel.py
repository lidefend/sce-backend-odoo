"""Execute the Search Panel sections belonging to a published analysis view."""

from collections import Counter, defaultdict

from odoo.exceptions import AccessError
from odoo.osv.expression import AND

from .native_analysis_query import AnalysisQueryError
from .native_relation_search import (
    RelationSearchError, facet_results, hierarchical_facet_relation_domain, select_facet_domain,
)


def _panel_error():
    return AnalysisQueryError("ANALYSIS_SEARCH_PANEL_UNAVAILABLE", "当前分析视图无法应用所选面板筛选", 422)


def _switch(value, default=False):
    if value in (None, ""):
        return default
    if value not in ("0", "1", "False", "True"):
        raise ValueError("dynamic panel setting")
    return value in ("1", "True")


def _sections(model, rows):
    counts = Counter(row["field"] for row in rows)
    readable = model.fields_get(list(counts), attributes=["type", "string"])
    sections = {}
    for row in rows:
        name = row["field"]
        key = row["native_locator"]
        attrs = row.get("attributes") or {}
        selection = row.get("select") or "one"
        field = model._fields.get(name)
        field_type = readable.get(name, {}).get("type")
        section = {"id": key, "field": name, "label": row.get("label") or name,
                   "select": selection, "available": False}
        sections[key] = section
        try:
            if _switch(attrs.get("invisible")):
                del sections[key]
                continue
            limit = int(row.get("limit") or 200)
            count = _switch(attrs.get("enable_counters"))
            expand = _switch(attrs.get("expand"))
            hierarchical = False
            if field_type == "many2one" and selection == "one" and _switch(row.get("hierarchize"), True):
                related = model.env[field.comodel_name]
                hierarchical = related._parent_name in related._fields
        except (TypeError, ValueError):
            continue
        if (counts[name] == 1 and field_type in {"many2one", "many2many", "selection"}
                and field.store and selection in {"one", "multi"}
                and (field_type != "many2many" or selection == "multi")
                and not (row.get("domain_raw") or row.get("groupby") or expand)
                and (not hierarchical or not field.auto_join)
                and limit > 0):
            section.update(available=True, count=count, limit=limit, hierarchical=hierarchical)
    return sections


def _selected_values(sections, context, params):
    if "search_panel" in params:
        selected = params["search_panel"]
        if not isinstance(selected, dict) or len(selected) > len(sections):
            raise _panel_error()
        return selected
    return {
        key: value if isinstance(value, list) else [value]
        for key, section in sections.items()
        if (value := context.get(f"searchpanel_default_{section['field']}"))
    }


def _hierarchy_choice_domain(model, authority_domain, section, root):
    """Use the native range to keep only complete, readable descendant paths."""
    field_name = section["field"]
    branch_scope = AND([authority_domain, hierarchical_facet_relation_domain(model, field_name, root)])
    reply, = facet_results(model, [{**section, "count": False}], branch_scope)
    if reply["status"] != "available":
        raise _panel_error()
    children = defaultdict(list)
    value_ids = set()
    for item in reply["values"]:
        children[item.get("parentId")].append(item["id"])
        value_ids.add(item["id"])
    if root not in value_ids:
        raise _panel_error()
    branch, pending = set(), [root]
    while pending:
        node = pending.pop()
        if node in branch:
            raise _panel_error()
        branch.add(node)
        pending.extend(children[node])
    return [(field_name, "in", sorted(branch))]


def resolve_analysis_search_panel(model, published, authority_domain, search_domain, context, params, *, controls):
    """Apply selected categories and filters, and compute each range without its own selection."""
    rows = [
        row for row in (published or {}).get("sections", [])
        if row.get("field") and row.get("native_locator")
        and params["view_type"] in (row.get("view_types") or [])
    ]
    sections = _sections(model, rows) if rows else {}
    selected = _selected_values(sections, context, params)
    choices = {}
    for key, values in selected.items():
        try:
            domain = select_facet_domain(model, sections, {key: values})
            section = sections[key]
            name = section["field"]
            if section["hierarchical"]:
                choices[key] = _hierarchy_choice_domain(model, authority_domain, section, values[0])
                continue
            if len(set(values)) != len(values) or any(
                not model.search_count(AND([authority_domain, [(name, "in", [value])]]), limit=1)
                for value in values
            ):
                raise _panel_error()
        except (AccessError, RelationSearchError) as exc:
            raise _panel_error() from exc
        choices[key] = domain

    panel = []
    if controls and sections:
        available = [section for section in sections.values() if section["available"]]
        section_domains = {
            section["id"]: {
                "category_domain": AND([
                    domain for key, domain in choices.items()
                    if key != section["id"] and sections[key]["select"] == "one"
                ]),
                "filter_domain": AND([
                    domain for key, domain in choices.items()
                    if key != section["id"] and sections[key]["select"] == "multi"
                ]),
            } for section in available
        }
        ranges = {item["id"]: item for item in facet_results(
            model, available, search_domain, section_domains=section_domains,
        )}
        panel = [
            {**ranges.get(key, {"id": key, "status": "unavailable", "reason_code": "ANALYSIS_SEARCH_PANEL_UNSUPPORTED"}),
             "label": section["label"], "select": section["select"], "activeValues": selected.get(key, []),
             "hierarchical": section.get("hierarchical", False)}
            for key, section in sections.items()
        ]
    return AND([search_domain, *choices.values()]) if choices else search_domain, panel
