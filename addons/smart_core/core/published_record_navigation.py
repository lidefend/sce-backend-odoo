"""Record navigation grounded in the current principal's published form destinations."""

from datetime import datetime

from odoo.exceptions import AccessError
from odoo.osv.expression import AND
from odoo.tools.safe_eval import safe_eval

from .navigation_entry_target import build_scene_entry_target
from .project_context import business_scope_domain, selected_business_scope_from_context
from ..delivery.runtime_route_authority import (
    iter_published_entries,
    published_route_authority,
)


def _evaluate_published_action_data_scope(env, entry, *, record_id=0):
    """Evaluate the published Action's ORM context and domain in the current company."""
    company_id = env.company.id
    scope = {
        "allowed_company_ids": [company_id],
        "company_id": company_id,
        "current_company_id": company_id,
    }
    context = {**env.context, **scope}
    context.pop("force_company", None)
    namespace = {
        "uid": env.uid, "user": env.user, "context": context, **scope,
        "active_id": record_id or context.get("active_id"),
        "active_ids": [record_id] if record_id else context.get("active_ids") or [],
        "active_model": str(entry.get("model") or "").strip(),
        "context_today": lambda: datetime.now().date(),
        "datetime": datetime,
    }
    raw_context = entry.get("context") or {}
    action_context = safe_eval(raw_context, namespace) if isinstance(raw_context, str) else raw_context
    if not isinstance(action_context, dict):
        raise ValueError("Invalid published Action context")
    context = {**context, **action_context, **scope}
    context.pop("force_company", None)
    namespace["context"] = context
    raw_domain = entry.get("domain") or []
    domain = safe_eval(raw_domain, namespace) if isinstance(raw_domain, str) else raw_domain
    if not isinstance(domain, (list, tuple)):
        raise ValueError("Invalid published Action domain")
    return context, list(domain), action_context

def published_form_record_target(source):
    """Resolve a source record to a form admitted by the current publication."""
    source.ensure_one()
    env = source.env
    authority = published_route_authority(env)
    if (authority.get("principal_scope") or {}).get("company_id") != env.company.id:
        return {}
    for entry in iter_published_entries(authority):
        if (
            entry.get("model") != source._name or entry.get("action_model") != "ir.actions.act_window"
            or not entry.get("scene_key") or not entry.get("action_id") or entry.get("allowed") is False
            or entry.get("allowed_operation") not in {"read", "write"} or entry.get("context_requirements")
            or "form" not in (entry.get("view_modes") or ())
        ):
            continue
        try:
            context, domain, action_context = _evaluate_published_action_data_scope(
                env, entry, record_id=source.id,
            )
            if action_context.get("sc_web_surface"):
                continue
            scope = selected_business_scope_from_context({}, context)
            scope["company_id"] = env.company.id
            model = env[source._name].with_context(context)
            record_domain = AND([domain, business_scope_domain(model, scope), [("id", "=", source.id)]])
            if not model.search_count(record_domain, limit=1):
                continue
        except (AccessError, TypeError, ValueError):
            continue
        return build_scene_entry_target(
            env=env, scene_key=entry["scene_key"], model=source._name, record_id=source.id,
            action_id=entry["action_id"], menu_id=entry.get("menu_id"), view_modes=["form"],
        )
    return {}
