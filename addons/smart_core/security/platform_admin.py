# -*- coding: utf-8 -*-
"""Administration responsibility checks owned by smart_core.

Two distinct responsibilities live here and must not be conflated:

``user_is_tenant_config_admin``
    Configuration administration inside the database the request already runs
    against.  This is the pre-batch-B group decision and it is what every
    product, industry, navigation, write-intent and portal surface must use.

``user_is_platform_control_admin``
    ADR-007 D6 platform-administration identity: group **and** the declared
    platform-control instance **and** the batch-C audience seam.  Only platform
    control APIs and the platform data plane may use it.
"""

from __future__ import annotations

import os
from enum import Enum
from typing import NamedTuple

PLATFORM_ADMIN_GROUP = "smart_core.group_smart_core_admin"
PLATFORM_CONFIGURATION_ADMIN_GROUP = PLATFORM_ADMIN_GROUP
SECURITY_ADMIN_GROUP = "smart_core.group_smart_core_security_admin"
SYSTEM_ADMIN_GROUP = "base.group_system"
BREAK_GLASS_TECHNICAL_ADMIN_GROUP = SYSTEM_ADMIN_GROUP

# ADR-007 D6: a platform-administration identity only exists inside the
# declared platform-control instance.  The declaration is a governance fact
# (``docs/governance/database_architecture_policy.md``), not something inferred
# from whichever database the request happens to reach.
DECLARED_PLATFORM_CONTROL_DB = "sc_platform_control"
PLATFORM_CONTROL_DB_PARAM = "sc.platform.control_db"
PLATFORM_CONTROL_DB_ENV = "SC_PLATFORM_CONTROL_DB"

# Batch C hook: once the namespace resolver exists, the platform-admin token
# audience is bound here.  It stays unbound in batch B on purpose so that no
# caller can mistake group membership for a namespace-scoped identity.
PLATFORM_ADMIN_IDENTITY_AUDIENCE = "platform-admin"

CAPABILITY_DISCOVERY_ADMIN_GROUPS = (
    PLATFORM_CONFIGURATION_ADMIN_GROUP,
)


class AdminDuty(str, Enum):
    PLATFORM_SYSTEM = "platform_system_admin"
    PLATFORM_OPERATIONS = "platform_operations_admin"
    TENANT_CONFIGURATION = "tenant_config_admin"
    TECHNICAL_RECOVERY = "technical_recovery_admin"


class PlatformAdminAssignments(NamedTuple):
    """Current platform assignments for one authenticated principal."""

    namespace_id: str
    user_id: int
    duties: frozenset[AdminDuty]


class ApprovedTechnicalRecovery(NamedTuple):
    """An operation whose scope, expiry and independent approval were verified."""

    namespace_id: str
    user_id: int
    operation: str


def resolve_admin_duties(
    user,
    namespace,
    *,
    platform_assignments: PlatformAdminAssignments | None = None,
    recovery: ApprovedTechnicalRecovery | None = None,
    operation: str = "",
) -> frozenset[AdminDuty]:
    """Classify duties for a server-resolved namespace and its current principal.

    The entitlement layer supplies platform assignments for this exact principal.
    The recovery input comes from the per-operation approval check. This policy
    classifies identity facts and grants no capability or business-data access.
    """

    user_id = getattr(user, "id", None)
    if not user_id or not namespace or not namespace.namespace_id:
        return frozenset()
    env = getattr(user, "env", None)
    database = _database_name(env)
    if not database or namespace.database_name != database:
        return frozenset()

    duties = set()
    principal = (namespace.namespace_id, user_id)
    is_platform = platform_instance_scope(env)["is_platform_control_instance"]
    if namespace.audience == PLATFORM_ADMIN_IDENTITY_AUDIENCE:
        if not is_platform:
            return frozenset()
        if (
            isinstance(platform_assignments, PlatformAdminAssignments)
            and (platform_assignments.namespace_id, platform_assignments.user_id) == principal
        ):
            duties.update(
                {AdminDuty.PLATFORM_SYSTEM, AdminDuty.PLATFORM_OPERATIONS}
                & platform_assignments.duties
            )
    elif namespace.audience == "tenant":
        if is_platform:
            return frozenset()
        if user_is_tenant_config_admin(user):
            duties.add(AdminDuty.TENANT_CONFIGURATION)
    else:
        return frozenset()

    if (
        operation
        and isinstance(recovery, ApprovedTechnicalRecovery)
        and (recovery.namespace_id, recovery.user_id, recovery.operation) == (*principal, operation)
    ):
        duties.add(AdminDuty.TECHNICAL_RECOVERY)

    return frozenset(duties)


def platform_admin_group_xmlids(*, include_system: bool = False) -> list[str]:
    xmlids = [PLATFORM_ADMIN_GROUP]
    if include_system:
        xmlids.append(SYSTEM_ADMIN_GROUP)
    return xmlids


def _database_name(env) -> str:
    """Return the database this environment is bound to, or an empty string."""

    if env is None:
        return ""
    try:
        return str(env.cr.dbname or "").strip()
    except Exception:
        return ""


def declared_platform_control_dbname(env=None) -> str:
    """Return the declared platform-control database name.

    Precedence: database parameter -> process environment -> governance
    constant.  The value is a declaration, never a guess derived from the
    connected database.
    """

    if env is not None:
        try:
            value = str(
                env["ir.config_parameter"].sudo().get_param(PLATFORM_CONTROL_DB_PARAM, "") or ""
            ).strip()
        except Exception:
            value = ""
        if value:
            return value
    value = str(os.environ.get(PLATFORM_CONTROL_DB_ENV, "") or "").strip()
    return value or DECLARED_PLATFORM_CONTROL_DB


def is_declared_platform_control_database(dbname, env=None) -> bool:
    """Return whether ``dbname`` is the declared platform-control database."""

    current = str(dbname or "").strip()
    if not current:
        return False
    return current == declared_platform_control_dbname(env)


def platform_instance_scope(env=None) -> dict:
    """Describe the instance a request is running against."""

    database = _database_name(env)
    declared = declared_platform_control_dbname(env)
    return {
        "database": database,
        "declared_platform_control_db": declared,
        "is_platform_control_instance": bool(database) and database == declared,
    }


def _current_identity_audience(env=None) -> str:
    """Resolve the audience this request/instance actually belongs to.

    The entry namespace is authoritative; internal callers fall back to the
    namespace the instance database declares.  Anything unresolved is "".
    """

    try:
        from .namespace_resolver import resolve_entry, resolve_instance
        from odoo.http import request as http_request

        # Outside an HTTP request the LocalProxy may be unbound. Internal ORM
        # calls still have an authoritative instance environment.
        try:
            httprequest = getattr(http_request, "httprequest", None)
            request_env = getattr(http_request, "env", None)
        except RuntimeError:
            httprequest = request_env = None
        headers = getattr(httprequest, "headers", None) or {}
        target_env = env if env is not None else request_env
        if headers:
            return resolve_entry(target_env, headers).audience
        return resolve_instance(target_env).audience
    except Exception:
        return ""


def _identity_audience_allows(identity_audience) -> bool:
    """Batch C: a platform-admin identity only exists in the platform audience.

    An unsupplied audience is resolved from the request/instance namespace; if
    it cannot be resolved the check fails closed instead of assuming one.
    """

    effective = identity_audience
    if effective is None:
        effective = _current_identity_audience()
    declared = PLATFORM_ADMIN_IDENTITY_AUDIENCE
    if not declared or not str(effective or "").strip():
        return False
    return str(effective).strip() == str(declared).strip()


def platform_control_scope(
    user,
    *,
    include_system: bool = False,
    env=None,
    identity_audience=None,
) -> dict:
    """Return every component of the platform-control decision.

    Platform control requires the group check **and** the declared
    platform-control instance.  Namespace isolation is not implemented in this
    batch: ``identity_audience`` is only a seam for batch C.
    """

    resolved_env = env if env is not None else getattr(user, "env", None)
    group_ok = _user_has_any_group(user, platform_admin_group_xmlids(include_system=include_system))
    instance = platform_instance_scope(resolved_env)
    if identity_audience is None:
        identity_audience = _current_identity_audience(resolved_env)
    audience_ok = _identity_audience_allows(identity_audience)
    return {
        "user_id": getattr(user, "id", None) if user else None,
        "group_ok": group_ok,
        "instance_ok": instance["is_platform_control_instance"],
        "database": instance["database"],
        "declared_platform_control_db": instance["declared_platform_control_db"],
        "identity_audience": identity_audience,
        "declared_identity_audience": PLATFORM_ADMIN_IDENTITY_AUDIENCE,
        "audience_ok": audience_ok,
        "is_platform_control_admin": bool(
            group_ok and instance["is_platform_control_instance"] and audience_ok
        ),
    }


# Historical name kept for callers that have not migrated; identical contract.
platform_admin_scope = platform_control_scope


def user_is_platform_control_admin(
    user,
    *,
    include_system: bool = False,
    env=None,
    identity_audience=None,
) -> bool:
    """Return whether ``user`` holds platform control on this instance."""

    if not user:
        return False
    scope = platform_control_scope(
        user,
        include_system=include_system,
        env=env,
        identity_audience=identity_audience,
    )
    return bool(scope["is_platform_control_admin"])


def tenant_config_scope(user, *, include_system: bool = False, env=None) -> dict:
    """Describe tenant-scoped configuration administration.

    The duty belongs to a **tenant** instance.  It is the configuration group
    evaluated in the database the user's environment is bound to, and it is
    never granted on the declared platform-control instance: the platform
    administrator's duty is a distinct responsibility (ADR-007 D6).  The two
    predicates are therefore mutually exclusive by construction.
    """

    resolved_env = env if env is not None else getattr(user, "env", None)
    group_ok = _user_has_any_group(
        user, platform_admin_group_xmlids(include_system=include_system)
    )
    instance = platform_instance_scope(resolved_env)
    return {
        "user_id": getattr(user, "id", None) if user else None,
        "group_ok": group_ok,
        "database": instance["database"],
        "is_platform_control_instance": instance["is_platform_control_instance"],
        "is_tenant_config_admin": bool(group_ok and not instance["is_platform_control_instance"]),
    }


def user_is_tenant_config_admin(user, *, include_system: bool = False, env=None) -> bool:
    """Return whether ``user`` configures the current tenant instance.

    This is the pre-batch-B semantics, restored explicitly: the group check
    evaluated in the current database.  It must not be used as evidence of
    platform-control authority.
    """

    if not user:
        return False
    return bool(tenant_config_scope(user, include_system=include_system, env=env)["is_tenant_config_admin"])


def user_is_platform_admin(
    user,
    *,
    include_system: bool = False,
    env=None,
    identity_audience=None,
) -> bool:
    """Deprecated explicit alias of :func:`user_is_platform_control_admin`.

    Kept only for historical imports from the industry facade module and from
    older callers.  It never means "group means platform administrator".
    """

    return user_is_platform_control_admin(
        user,
        include_system=include_system,
        env=env,
        identity_audience=identity_audience,
    )


def platform_admin_groups(env, *, include_system: bool = False):
    groups = []
    for xmlid in platform_admin_group_xmlids(include_system=include_system):
        group = env.ref(xmlid, raise_if_not_found=False)
        if group:
            groups.append(group)
    return groups


def _user_has_any_group(user, group_xmlids) -> bool:
    if not user:
        return False
    for xmlid in group_xmlids:
        try:
            if user.has_group(xmlid):
                return True
        except Exception:
            continue
    return False


def can_discover_platform_capabilities(user) -> bool:
    """Return whether the user may discover installed product capabilities.

    This is a navigation/configuration visibility decision only.  It must not
    be used as evidence of customer business-record access.
    """

    return _user_has_any_group(user, CAPABILITY_DISCOVERY_ADMIN_GROUPS)


def can_manage_system_configuration(user) -> bool:
    """Return whether system configuration entry points should be visible."""

    return _user_has_any_group(user, CAPABILITY_DISCOVERY_ADMIN_GROUPS)


def user_is_security_admin(user) -> bool:
    """Return whether the user has the independent security-admin identity."""

    return _user_has_any_group(user, (SECURITY_ADMIN_GROUP,))


def user_is_odoo_system_admin(user) -> bool:
    """Return whether the user belongs to the native Odoo system group."""

    return _user_has_any_group(user, (SYSTEM_ADMIN_GROUP,))


user_is_break_glass_technical_admin = user_is_odoo_system_admin


def has_customer_business_data_scope(user) -> bool:
    """Fail closed for scope inferred only from an administrator identity.

    Customer data scope is established by model ACLs, record rules, company
    scope and explicit business membership, never by these administrator
    identity groups alone.
    """

    del user
    return False
