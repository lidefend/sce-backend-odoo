# -*- coding: utf-8 -*-
"""Platform company-access helpers for industry modules."""

from __future__ import annotations

from typing import Any

from odoo import fields

from .data_space import CUSTOMER_PURPOSE, registration_scope_domain


def platform_authorized_company_ids(user):
    """Intersect native grants, the home subscription and the bound tenant.

    Company selection in request context must never select the licensing plan.
    Read the plan on each resolution so expiry/revocation also affects sessions
    issued before the subscription changed. No entitlement row is written.
    """
    user.ensure_one()
    home = user.sudo().company_id
    granted = set(user.sudo().company_ids.ids)
    if not home or home.id not in granted:
        return []
    tenant_key = user.env["ir.config_parameter"].sudo().get_param("sc.tenant.bound_tenant_key")
    if tenant_key:
        registrations = user.env["sc.tenant.company.registration"].sudo().search(
            registration_scope_domain(sorted(granted), (CUSTOMER_PURPOSE,))
            + [("tenant_key", "=", tenant_key)]
        )
        granted &= set(registrations.company_id.ids)
        if home.id not in granted:
            return []
    plan = user.env['sc.entitlement'].sudo()._resolve_plan(home)
    if plan and plan.active and plan.multi_company_enabled:
        return sorted(granted)
    return [home.id]


def platform_entitlement_payload(env, user) -> dict[str, Any]:
    try:
        payload = env["sc.entitlement"].get_payload(user)
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def platform_feature_flags_for_user(env, user) -> dict[str, Any]:
    flags = platform_entitlement_payload(env, user).get("flags")
    return flags if isinstance(flags, dict) else {}


def platform_feature_flags_for_user_readonly(env, user) -> dict[str, Any]:
    """Resolve current plan flags without synchronizing entitlement rows."""

    if not user or not getattr(user, "company_id", None):
        return {}
    try:
        plan = env["sc.entitlement"].sudo()._resolve_plan(user.company_id)
    except Exception:
        return {}
    flags = getattr(plan, "feature_flags_json", None) if plan else None
    return dict(flags) if isinstance(flags, dict) else {}


def platform_limits_for_company(env, company) -> dict[str, Any]:
    if not company:
        return {}
    try:
        ent = env["sc.entitlement"].get_effective(company)
    except Exception:
        return {}
    limits = getattr(ent, "effective_limits_json", None)
    return limits if isinstance(limits, dict) else {}


def platform_limit_for_company(env, company, key: str, default: int = 0) -> int:
    limits = platform_limits_for_company(env, company)
    try:
        return int(limits.get(str(key or "").strip()) or default)
    except Exception:
        return int(default or 0)


def platform_usage_map(env, company) -> dict[str, Any]:
    if not company:
        return {}
    try:
        usage = env["sc.usage.counter"].get_usage_map(company)
    except Exception:
        return {}
    return usage if isinstance(usage, dict) else {}


def platform_usage_value(env, company, key: str, default: Any = None) -> Any:
    return platform_usage_map(env, company).get(str(key or "").strip(), default)


def platform_bump_usage(env, company, key: str, delta: int = 1) -> bool:
    """Bump a platform usage counter through its P0-owned access boundary."""

    if not company:
        return False
    usage = env.get("sc.usage.counter")
    if usage is None:
        return False
    usage.bump(company, str(key or "").strip(), int(delta or 0))
    return True


def start_platform_ops_job(env, vals: dict[str, Any]):
    payload = dict(vals or {})
    payload.setdefault("status", "running")
    payload.setdefault("started_at", fields.Datetime.now())
    return env["sc.ops.job"].sudo().create(payload)


def finish_platform_ops_job(job, *, result_json: Any = None, error_message: str = ""):
    vals = {"finished_at": fields.Datetime.now()}
    if error_message:
        vals.update({"status": "failed", "error_message": str(error_message)})
    else:
        vals.update({"status": "done", "result_json": result_json or []})
    job.write(vals)
    return job
