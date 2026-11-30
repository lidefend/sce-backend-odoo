"""Shared REQUIRED_GROUPS semantics for intent execution and projection.

Groups remain native Odoo groups and a declaration is any-of. Tenant
configuration administrators retain configuration duties only for explicitly
declared configuration intents; configuration identity never skips a business
command's group gate. Model ACLs, record rules and request scope remain separate
mandatory checks.
"""
from odoo.addons.smart_core.security.platform_admin import user_is_tenant_config_admin
from odoo.addons.smart_core.utils.backend_contract_boundaries import (
    APPROVAL_POLICY_INTENTS,
    BUSINESS_CONFIG_INTENTS,
    FORM_FIELD_CONFIG_INTENTS,
    MENU_CONFIG_INTENTS,
)

try:
    from odoo.addons.smart_core.security.platform_admin import (
        user_is_platform_control_admin,
    )
except ImportError:
    # Partial carrier stubs used by isolated tests must not turn a missing
    # platform predicate into an authorization grant.
    def user_is_platform_control_admin(_user):
        return False




TENANT_CONFIG_INTENT_NAMES = frozenset(
    value
    for mapping in (
        BUSINESS_CONFIG_INTENTS,
        FORM_FIELD_CONFIG_INTENTS,
        MENU_CONFIG_INTENTS,
        APPROVAL_POLICY_INTENTS,
    )
    for value in mapping.values()
)


def is_tenant_configuration_intent(intent_name):
    return str(intent_name or "").strip() in TENANT_CONFIG_INTENT_NAMES


def handler_allows_tenant_config_admin(handler_cls):
    """Return whether this handler owns configuration-administration duty.

    The declaration is intentionally narrow: known configuration intents or an
    explicit handler opt-in. A generic administrator identity is never enough
    for a business command.
    """
    return bool(
        getattr(handler_cls, "TENANT_CONFIG_ADMIN_ALLOWED", False)
        or is_tenant_configuration_intent(getattr(handler_cls, "INTENT_TYPE", ""))
    )


def handler_allows_platform_control_admin(handler_cls):
    """Return whether the handler explicitly serves platform-control operations."""

    return bool(getattr(handler_cls, "PLATFORM_CONTROL_ADMIN_ALLOWED", False))


def user_has_required_groups(user, required_groups, *, allow_tenant_config_admin=False):
    required = list(required_groups or [])
    if not required:
        return True
    if not user or any(not isinstance(group, str) or not group.strip() for group in required):
        return False
    if allow_tenant_config_admin:
        try:
            if user_is_tenant_config_admin(user):
                return True
        except Exception:
            pass
    for group in required:
        try:
            if user.has_group(group.strip()):
                return True
        except Exception:
            continue
    return False


def normalize_required_groups(env, required_groups):
    """Resolve native group references once; malformed declarations fail closed."""
    result = []
    for group in required_groups or []:
        if isinstance(group, str):
            xmlid = group.strip()
            if "." not in xmlid:
                return None
        else:
            group_id = group if isinstance(group, int) else getattr(group, "id", None)
            if not group_id or (not isinstance(group, int) and getattr(group, "_name", None) != "res.groups"):
                return None
            row = env["ir.model.data"].sudo().search([
                ("model", "=", "res.groups"), ("res_id", "=", group_id),
            ], limit=1)
            if not row or not row.module or not row.name:
                return None
            xmlid = f"{row.module}.{row.name}"
        result.append(xmlid)
    return result


def handler_group_decision(env, user, handler_cls, *, require_declaration=False):
    """Return one authorization decision consumed by execution and projections."""
    declared = getattr(handler_cls, "REQUIRED_GROUPS", []) or []
    groups = normalize_required_groups(env, declared)
    valid = groups is not None and (bool(groups) or not require_declaration)
    allow_tenant_config_admin = handler_allows_tenant_config_admin(handler_cls)
    allow_platform_control_admin = handler_allows_platform_control_admin(handler_cls)
    platform_control_admin = False
    if valid and allow_platform_control_admin:
        try:
            platform_control_admin = user_is_platform_control_admin(user)
        except Exception:
            platform_control_admin = False
    allowed = bool(
        valid
        and (
            platform_control_admin
            or user_has_required_groups(
                user,
                groups,
                allow_tenant_config_admin=allow_tenant_config_admin,
            )
        )
    )
    return {"allowed": allowed, "required_groups": groups or [],
            "tenant_config_admin_scope": allow_tenant_config_admin,
            "platform_control_admin_scope": allow_platform_control_admin,
            "platform_control_admin": platform_control_admin,
            "reason_code": "OK" if allowed else "PERMISSION_DENIED"}


def authorize_handler(env, handler_cls, *, require_declaration=False):
    from odoo.exceptions import AccessError
    decision = handler_group_decision(env, env.user, handler_cls, require_declaration=require_declaration)
    if not decision["allowed"]:
        raise AccessError("PERMISSION_DENIED: intent REQUIRED_GROUPS not satisfied: %s" %
                          getattr(handler_cls, "INTENT_TYPE", handler_cls.__name__))
    return decision


def registered_handlers(env):
    from ..core.extension_loader import handlers_for_env
    return handlers_for_env(env)


def authorize_intent(env, intent_name, params):
    """Request-chain group gate; native model/record/scope checks remain mandatory."""
    from ..core.intent_operation_policy import is_write_intent
    registry = registered_handlers(env)
    handler_cls = registry.get(intent_name) or registry.get(intent_name.lower())
    if handler_cls is None:
        # Unknown intents are rejected by the router, never executed here.
        return None
    non_idempotent = bool(str(getattr(handler_cls, "NON_IDEMPOTENT_ALLOWED", "") or "").strip())
    return authorize_handler(env, handler_cls,
        require_declaration=is_write_intent(intent_name, params, non_idempotent=non_idempotent))
