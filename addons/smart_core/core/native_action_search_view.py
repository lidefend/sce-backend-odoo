"""Pure native Search View identity normalization."""
from __future__ import annotations

from typing import Any


ACTION_SEARCH_VIEW_AUTHORITY = "action_search_view"
MODEL_SEARCH_VIEW_AUTHORITY = "model_default_search_view"
ACTION_SEARCH_VIEW_SOURCE = "ir.actions.act_window.search_view_id"
MODEL_SEARCH_VIEW_SOURCE = "ir.ui.view:search"


def _positive_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def build_search_native_identity(
    *,
    model: Any,
    action_id: Any = 0,
    view_id: Any = 0,
    view_xmlid: Any = "",
    authority: Any = "",
) -> dict[str, Any]:
    """Build the runtime native Search View identity.

    This function does not resolve Odoo views. It only normalizes the identity
    already established by ActionResolver or app.view.config.
    """
    normalized_model = str(model or "").strip()
    normalized_authority = str(authority or "").strip()
    normalized_view_id = _positive_int(view_id)
    normalized_action_id = _positive_int(action_id)
    if not normalized_model:
        raise ValueError("native search identity requires a model")
    if normalized_authority not in {
        ACTION_SEARCH_VIEW_AUTHORITY,
        MODEL_SEARCH_VIEW_AUTHORITY,
    }:
        raise ValueError("native search identity authority is invalid")
    if normalized_view_id <= 0:
        raise ValueError("native search identity requires a resolved view id")
    if normalized_authority == ACTION_SEARCH_VIEW_AUTHORITY and normalized_action_id <= 0:
        raise ValueError("Action-bound search identity requires an action id")
    source_locator = (
        ACTION_SEARCH_VIEW_SOURCE
        if normalized_authority == ACTION_SEARCH_VIEW_AUTHORITY
        else MODEL_SEARCH_VIEW_SOURCE
    )
    return {
        "model": normalized_model,
        "actionId": normalized_action_id or None,
        "viewId": normalized_view_id,
        "viewXmlId": str(view_xmlid or "").strip(),
        "authority": normalized_authority,
        "sourceLocator": source_locator,
    }


def native_search_items(container, is_group_by, path="/search"):
    """Resolve ordered native occurrences and the OR boundary of ordinary filters."""
    group_start = None
    for index, node in enumerate(child for child in container if isinstance(child.tag, str)):
        occurrence = f"{path}/{index}"
        if node.tag == "filter":
            if is_group_by(node):
                group_start = None
                yield node, occurrence, None
            else:
                group_start = group_start or occurrence
                yield node, occurrence, group_start
        elif node.tag == "group":
            group_start = None
            yield from native_search_items(node, is_group_by, occurrence)
        elif node.tag in ("field", "separator"):
            group_start = None
        elif node.tag == "searchpanel":
            yield node, occurrence, None


def project_native_search_panel_section(field, panel, occurrence):
    """Preserve the native section controls from the effective search view."""
    name = (field.get("name") or "").strip()
    return {
        "field": name,
        "name": name,
        "label": field.get("string") or name,
        "domain_raw": field.get("domain") or "",
        "groupby": field.get("groupby") or "",
        "hierarchize": field.get("hierarchize"),
        "select": field.get("select"),
        "limit": field.get("limit"),
        "view_types": [item.strip() for item in (panel.get("view_types") or "kanban,list").split(",") if item.strip()],
        **occurrence,
    }
