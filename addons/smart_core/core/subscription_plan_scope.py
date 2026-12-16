"""Read-only plan selection for one creation contract request."""

from contextlib import contextmanager
from contextvars import ContextVar

_plan_scope = ContextVar("subscription_plan_projection_scope", default=None)


@contextmanager
def subscription_plan_projection_scope(cursor):
    token = _plan_scope.set((cursor, {}))
    try:
        yield
    finally:
        _plan_scope.reset(token)


def resolve_projected_subscription_plan(env, company_id, today, load_plan):
    scope = _plan_scope.get()
    if scope is None or scope[0] is not env.cr:
        return load_plan()
    allowed_companies = env.context.get("allowed_company_ids") or ()
    if not isinstance(allowed_companies, (tuple, list)) or any(type(value) is not int for value in allowed_companies):
        return load_plan()
    # Only selection by company, date and active_test is memoized. Callers
    # still read the plan's flags and enforce current user/record permissions.
    key = (
        env.uid, env.su, company_id, tuple(allowed_companies),
        bool(env.context.get("active_test", True)), today,
    )
    plans = scope[1]
    if key in plans:
        return env["sc.subscription.plan"].sudo().browse(plans[key])
    plan = load_plan()
    plans[key] = plan.id if plan else False
    return plan
