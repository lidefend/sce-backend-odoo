# -*- coding: utf-8 -*-
from odoo import _
from odoo.exceptions import AccessError, UserError


def raise_guard(code, obj, action, reasons=None, hints=None):
    """Raise standardized guard error.

    code: short identifier for tests/logs, e.g. P0_STATE_ILLEGAL_TRANSITION
    obj: object label, e.g. 项目[市政道路提升工程]
    action: action label, e.g. 状态变更
    reasons/hints: list of strings
    """
    reasons = reasons or []
    hints = hints or []
    lines = [_(f"[SC_GUARD:{code}] {obj}：{action} 被拒绝")]
    if reasons:
        lines.append(_("原因："))
        lines.extend([f"- {r}" for r in reasons])
    if hints:
        lines.append(_("建议："))
        lines.extend([f"- {h}" for h in hints])
    error = UserError("\n".join(lines))
    error.sc_guard_details = {"code": code, "reasons": tuple(reasons), "hints": tuple(hints)}
    raise error


def readiness_blocker(check, fallback_code):
    """Read the first failure from a pure business validator."""
    try:
        check()
    except AccessError:
        raise
    except UserError as exc:
        details = getattr(exc, "sc_guard_details", {})
        reasons = details.get("reasons") or ()
        return {"reason_code": details.get("code") or fallback_code,
                "message": reasons[0] if reasons else str(exc)}
    return None


def require_draft_creation(model, vals_list, *, legacy_identity=()):
    """Check the effective initial state before the ORM fills missing values."""
    defaults = model.default_get(["state"])
    for values in vals_list:
        if values.get("state", defaults.get("state")) == "draft":
            continue
        if (
            legacy_identity
            and model.env.context.get("sc_tenant_payload_import")
            and all(values.get(field) for field in legacy_identity)
        ):
            model.env["sc.tenant.payload.adapter"].assert_import_operator()
            continue
        raise UserError(_("新建单据必须从草稿开始。"))
