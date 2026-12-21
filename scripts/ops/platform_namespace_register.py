#!/usr/bin/env python3
"""Governed registration and activation of platform namespace identity."""

from __future__ import annotations

import os
import re

from scripts.ops.platform_database_receipt import operation_receipt


ENTRY = "platform.namespace.register"
CONFIRM_ENV = "SC_CONFIRM_PLATFORM_NAMESPACE_REGISTER"
CONFIRM_VALUE = "REGISTER_GOVERNED_PLATFORM_NAMESPACE"
OPERATION_ENV = "PLATFORM_NAMESPACE_OPERATION"
CONTROL_DB_ENV = "SC_PLATFORM_CONTROL_DB"
NAMESPACE_ID_ENV = "PLATFORM_NAMESPACE_ID"
ALIAS_ENV = "PLATFORM_NAMESPACE_ALIAS"
DISPLAY_NAME_ENV = "PLATFORM_NAMESPACE_DISPLAY_NAME"
DUTY_KEY_ENV = "PLATFORM_NAMESPACE_DUTY_KEY"
AUDIENCE_ENV = "PLATFORM_NAMESPACE_AUDIENCE"
DATABASE_ENV = "PLATFORM_NAMESPACE_DATABASE"
TENANT_KEY_ENV = "PLATFORM_NAMESPACE_TENANT_KEY"
REASON_ENV = "PLATFORM_NAMESPACE_REASON"
OUTPUT_ENV = "PLATFORM_NAMESPACE_OUTPUT"
EXECUTION_ID_ENV = "PLATFORM_NAMESPACE_EXECUTION_ID"
DEFAULT_OUTPUT = "/tmp/platform_namespace_register.json"

NAMESPACE_ID = re.compile(r"^ns_[0-9a-f]{12}$")
ALIAS = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
DUTY_KEY = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
SAFE_DATABASE = re.compile(r"^[a-z][a-z0-9_]{2,62}$")


class NamespaceRegistrationError(RuntimeError):
    pass


def resolve_request(environ) -> dict:
    if str(environ.get(CONFIRM_ENV) or "").strip() != CONFIRM_VALUE:
        raise NamespaceRegistrationError(
            "PLATFORM_NAMESPACE_REGISTRATION_CONFIRMATION_REQUIRED:" + CONFIRM_ENV
        )
    operation = str(environ.get(OPERATION_ENV) or "").strip()
    if operation not in {"register", "activate", "bind_tenant_key"}:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_OPERATION_INVALID")
    namespace_id = str(environ.get(NAMESPACE_ID_ENV) or "").strip()
    alias = str(environ.get(ALIAS_ENV) or "").strip()
    duty_key = str(environ.get(DUTY_KEY_ENV) or "").strip()
    audience = str(environ.get(AUDIENCE_ENV) or "").strip()
    database = str(environ.get(DATABASE_ENV) or "").strip()
    tenant_key = str(environ.get(TENANT_KEY_ENV) or "").strip()
    display_name = str(environ.get(DISPLAY_NAME_ENV) or "").strip()
    reason = str(environ.get(REASON_ENV) or "").strip()
    if not NAMESPACE_ID.fullmatch(namespace_id):
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_ID_INVALID")
    if not ALIAS.fullmatch(alias):
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_ALIAS_INVALID")
    if not DUTY_KEY.fullmatch(duty_key) or (operation == "register" and duty_key == "tenant"):
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_DUTY_KEY_INVALID")
    if audience not in {"platform-admin", "tenant"}:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_AUDIENCE_INVALID")
    if not SAFE_DATABASE.fullmatch(database):
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_DATABASE_INVALID")
    if audience == "tenant" and not tenant_key:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_TENANT_KEY_REQUIRED")
    if audience == "platform-admin" and tenant_key:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_PLATFORM_TENANT_KEY_FORBIDDEN")
    if not display_name:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_DISPLAY_NAME_REQUIRED")
    if not reason:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_REASON_REQUIRED")
    control_database = str(environ.get(CONTROL_DB_ENV) or "").strip()
    if not control_database:
        raise NamespaceRegistrationError("SC_PLATFORM_CONTROL_DB_REQUIRED")
    return {
        "operation": operation,
        "control_database": control_database,
        "namespace_id": namespace_id,
        "alias": alias,
        "display_name": display_name,
        "duty_key": duty_key,
        "audience": audience,
        "database": database,
        "tenant_key": tenant_key,
        "reason": reason,
        "output": str(environ.get(OUTPUT_ENV) or DEFAULT_OUTPUT).strip() or DEFAULT_OUTPUT,
    }


def identity_matches(record, request) -> bool:
    aliases = record["alias_ids"]
    primary = next(
        (
            row for row in aliases
            if row["alias"] == request["alias"]
            and row["alias_kind"] == "path"
            and not row["retired_at"]
        ),
        None,
    )
    return bool(
        primary
        and record["namespace_id"] == request["namespace_id"]
        and record["database_name"] == request["database"]
        and record["duty_key"] == request["duty_key"]
        and record["audience"] == request["audience"]
        and (record["tenant_key"] or "") == request["tenant_key"]
    )


def legacy_tenant_identity_matches(record, request) -> bool:
    """Match a legacy tenant namespace whose stable tenant key is still empty.

    Older seed rows predate the route projection's tenant-key requirement. The
    database, duty, audience and primary alias still identify the namespace
    unambiguously, so a dedicated bind operation may fill only the missing key.
    Once a key exists this matcher never authorises a replacement.
    """

    if request["audience"] != "tenant" or not request["tenant_key"]:
        return False
    if record["tenant_key"]:
        return False
    return identity_matches(
        dict(record, tenant_key=request["tenant_key"]),
        request,
    )


def _readback(record) -> dict:
    projection = record.deployment_projection()
    projection.update({
        "lifecycle_state": record.lifecycle_state,
        "tenant_key": record.tenant_key or "",
        "database_bound": bool(record.database_name),
    })
    return projection


def _record_dict(record) -> dict:
    return {
        "namespace_id": record.namespace_id,
        "database_name": record.database_name,
        "duty_key": record.duty_key,
        "audience": record.audience,
        "tenant_key": record.tenant_key or "",
        "alias_ids": [
            {
                "alias": alias.alias,
                "alias_kind": alias.alias_kind,
                "is_primary": bool(alias.is_primary),
                "retired_at": bool(alias.retired_at),
            }
            for alias in record.alias_ids
        ],
    }


def _run_operation(env, environ, receipt):
    request = resolve_request(environ)
    if env.cr.dbname != request["control_database"]:
        raise NamespaceRegistrationError("PLATFORM_NAMESPACE_CONTROL_DATABASE_MISMATCH")
    Namespace = env["sc.platform.namespace"].sudo()
    Alias = env["sc.platform.namespace.alias"].sudo()
    record = Namespace.search([("namespace_id", "=", request["namespace_id"])], limit=1)
    if request["operation"] == "register":
        if record:
            if not identity_matches(_record_dict(record), request):
                raise NamespaceRegistrationError("PLATFORM_NAMESPACE_IDENTITY_CONFLICT")
            changed = False
        else:
            if Alias.search([
                ("alias", "=", request["alias"]),
                ("alias_kind", "=", "path"),
                ("retired_at", "=", False),
            ], limit=1):
                raise NamespaceRegistrationError("PLATFORM_NAMESPACE_ALIAS_CONFLICT")
            if Namespace.search([("database_name", "=", request["database"])], limit=1):
                raise NamespaceRegistrationError("PLATFORM_NAMESPACE_DATABASE_CONFLICT")
            record = Namespace.create({
                "namespace_id": request["namespace_id"],
                "display_name": request["display_name"],
                "lifecycle_state": "declared",
                "database_name": request["database"],
                "duty_key": request["duty_key"],
                "tenant_key": request["tenant_key"] or False,
                "audience": request["audience"],
            })
            Alias.create({
                "alias": request["alias"],
                "alias_kind": "path",
                "namespace_id": record.id,
                "is_primary": True,
            })
            changed = True
    elif request["operation"] == "activate":
        if not record:
            raise NamespaceRegistrationError("PLATFORM_NAMESPACE_NOT_REGISTERED")
        if not identity_matches(_record_dict(record), request):
            raise NamespaceRegistrationError("PLATFORM_NAMESPACE_IDENTITY_CONFLICT")
        env["sc.platform.database.registration"]._assert_database_operational(request["database"])
        if record.lifecycle_state == "active":
            changed = False
        elif record.lifecycle_state in {"declared", "provisioned"}:
            record._assert_business_opening_before_activation(record._registration())
            record.write({"lifecycle_state": "active"})
            changed = True
        else:
            raise NamespaceRegistrationError("PLATFORM_NAMESPACE_NOT_ACTIVATABLE")
    else:
        if not record:
            raise NamespaceRegistrationError("PLATFORM_NAMESPACE_NOT_REGISTERED")
        if identity_matches(_record_dict(record), request):
            changed = False
        elif legacy_tenant_identity_matches(_record_dict(record), request):
            record.with_context(sc_platform_namespace_managed=True).sudo().write({
                "tenant_key": request["tenant_key"],
            })
            changed = True
        else:
            raise NamespaceRegistrationError("PLATFORM_NAMESPACE_IDENTITY_CONFLICT")
    try:
        receipt.effects["commit_state"] = "unknown"
        env.cr.commit()
    except Exception as error:
        try:
            env.cr.rollback()
        except Exception:
            pass
        raise NamespaceRegistrationError(
            "PLATFORM_NAMESPACE_COMMIT_UNCONFIRMED; do not replay blindly"
        ) from error
    record.invalidate_recordset()
    readback = _readback(record)
    result = {
        "ok": True,
        "entry": ENTRY,
        "operation": request["operation"],
        "namespace_id": request["namespace_id"],
        "alias": request["alias"],
        "changed": changed,
        "reason": request["reason"],
        "readback": readback,
    }
    receipt.effects["commit_state"] = "committed"
    return receipt.succeed(result)


def run(env, environ):
    request = resolve_request(environ)
    with operation_receipt(
        request["output"],
        ENTRY,
        environ.get(EXECUTION_ID_ENV),
        {
            key: str(environ.get(key) or "")
            for key in (
                OPERATION_ENV,
                NAMESPACE_ID_ENV,
                ALIAS_ENV,
                DISPLAY_NAME_ENV,
                DUTY_KEY_ENV,
                AUDIENCE_ENV,
                DATABASE_ENV,
                TENANT_KEY_ENV,
                REASON_ENV,
            )
        },
    ) as receipt:
        return _run_operation(env, environ, receipt)


def _entrypoint():
    shell_env = globals().get("env")
    if shell_env is None:
        raise SystemExit("platform namespace register must run through odoo shell")
    try:
        result = run(shell_env, os.environ)
    except Exception as error:
        print("[%s] FAILED: %s" % (ENTRY, error))
        raise
    print(
        "[%s] %s %s state=%s"
        % (ENTRY, result["namespace_id"], result["operation"], result["readback"]["lifecycle_state"])
    )


try:
    env  # noqa: B018
except NameError:
    pass
else:
    _entrypoint()
