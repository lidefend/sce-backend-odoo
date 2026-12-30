"""Policy for a verified enterprise-opening role authorization.

The opening declaration is an independent authorization source only while it
is current, signed as a V2 payload, and bound to one enterprise-opening task.
This module owns the transport-neutral facts.  Construction-specific role
identity remains in the product module that owns business roles.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from uuid import UUID

from .database_governance import TENANT_OWNER_GRANT_OPERATION, TENANT_OWNER_REVOKE_OPERATION


SCHEMA_VERSION_V1 = "tenant_customer_bootstrap.v1"
SCHEMA_VERSION_V2 = "tenant_customer_bootstrap.v2"
SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION_V1, SCHEMA_VERSION_V2)
FIRST_AUTHORIZATION_FIELDS = frozenset({
    "role_code",
    "role_source_digest",
    "instance_generation",
    "database_uuid",
    "executor_identity_key",
    "issued_at_utc",
    "valid_until_utc",
})
ROLE_CODE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
UTC_TIMESTAMP = "%Y-%m-%dT%H:%M:%SZ"
MAX_AUTHORIZATION_WINDOW = timedelta(hours=72)
SIGNED_IMPORT_GROUP = "smart_core.group_smart_core_tenant_payload_importer"


class FirstAuthorizationPolicyError(ValueError):
    """The declaration or qualification cannot authorize a first grant."""


def _fail(rule: str) -> None:
    raise FirstAuthorizationPolicyError(rule)


def _text(value) -> str:
    return str(value or "").strip()


def _timestamp(value, field: str) -> datetime:
    text = _text(value)
    try:
        parsed = datetime.strptime(text, UTC_TIMESTAMP)
    except ValueError:
        _fail(f"{field.upper()}_INVALID")
    if parsed.strftime(UTC_TIMESTAMP) != text:
        _fail(f"{field.upper()}_INVALID")
    return parsed


def validate_declaration(block, *, now=None, check_window=True) -> dict:
    """Validate the signed V2 first-authorization block.

    Role ownership is deliberately not decided here; P1 must additionally
    require its sole allowed product role.  This policy proves that the signed
    authorization has one role target and an explicit bounded validity window.
    """
    if not isinstance(block, dict) or set(block) != FIRST_AUTHORIZATION_FIELDS:
        _fail("FIRST_AUTHORIZATION_DECLARATION_INVALID")
    role_code = _text(block.get("role_code"))
    if not ROLE_CODE.fullmatch(role_code):
        _fail("FIRST_AUTHORIZATION_ROLE_CODE_INVALID")
    scope = {
        field: _text(block[field])
        for field in ("role_source_digest", "instance_generation", "database_uuid", "executor_identity_key")
    }
    if not re.fullmatch(r"[0-9a-f]{64}", scope["role_source_digest"]):
        _fail("FIRST_AUTHORIZATION_ROLE_DIGEST_INVALID")
    if not re.fullmatch(r"[a-zA-Z_][\w]*\.[a-zA-Z_][\w]*", scope["executor_identity_key"]):
        _fail("FIRST_AUTHORIZATION_EXECUTOR_IDENTITY_INVALID")
    if any(not scope[field] or len(scope[field]) > 128 for field in ("instance_generation", "database_uuid")):
        _fail("FIRST_AUTHORIZATION_INSTANCE_INVALID")
    issued_at = _timestamp(block.get("issued_at_utc"), "issued_at_utc")
    valid_until = _timestamp(block.get("valid_until_utc"), "valid_until_utc")
    if valid_until <= issued_at:
        _fail("FIRST_AUTHORIZATION_WINDOW_INVALID")
    if valid_until - issued_at > MAX_AUTHORIZATION_WINDOW:
        _fail("FIRST_AUTHORIZATION_WINDOW_TOO_LONG")
    if check_window:
        current = now if now is not None else datetime.utcnow()
        if not isinstance(current, datetime):
            _fail("FIRST_AUTHORIZATION_CLOCK_INVALID")
        if current < issued_at:
            _fail("FIRST_AUTHORIZATION_NOT_YET_VALID")
        if current >= valid_until:
            _fail("FIRST_AUTHORIZATION_EXPIRED")
    return {
        **scope,
        "role_code": role_code,
        "issued_at_utc": issued_at.strftime(UTC_TIMESTAMP),
        "valid_until_utc": valid_until.strftime(UTC_TIMESTAMP),
    }


SUPPLEMENT_SCHEMA = "tenant_role_supplement.v1"


def supplement_subject(declaration, key_digest):
    """The platform decision binds exact canonical declaration bytes and the PEM digest."""
    if not isinstance(key_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", key_digest):
        _fail("ROLE_SUPPLEMENT_PUBLIC_KEY_DIGEST_INVALID")

    def digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    return digest({
        "operation": "role_supplement",
        "declaration_sha256": digest(declaration),
        "public_key_sha256": key_digest,
    })
SUPPLEMENT_IDS = {"company_id", "registration_id", "beneficiary_id", "assignment_id", "role_version_id"}
SUPPLEMENT_FIELDS = FIRST_AUTHORIZATION_FIELDS | SUPPLEMENT_IDS | {
    "schema_version", "authorization_id", "tenant_key", "namespace_id", "database_oid", "evidence_ref",
}


def validate_supplement(block, *, now=None, check_window=True):
    """Validate one declared role supplement before reading either database."""
    if not isinstance(block, dict) or set(block) != SUPPLEMENT_FIELDS or block["schema_version"] != SUPPLEMENT_SCHEMA:
        _fail("ROLE_SUPPLEMENT_DECLARATION_INVALID")
    if any(type(block[key]) is not int or block[key] <= 0 for key in SUPPLEMENT_IDS):
        _fail("ROLE_SUPPLEMENT_TARGET_INVALID")
    patterns = {
        "tenant_key": r"[a-z][a-z0-9_]{2,62}",
        "namespace_id": r"ns_[0-9a-f]{12}",
        "database_oid": r"[1-9][0-9]{0,9}",
        "evidence_ref": r"[^\s]{1,250}",
    }
    if any(not isinstance(block[key], str) or not re.fullmatch(pattern, block[key])
           for key, pattern in patterns.items()):
        _fail("ROLE_SUPPLEMENT_SCOPE_INVALID")
    for key in ("authorization_id", "instance_generation", "database_uuid"):
        value = block[key]
        try:
            if not isinstance(value, str) or str(UUID(value)) != value:
                _fail("ROLE_SUPPLEMENT_INSTANCE_INVALID")
        except ValueError:
            _fail("ROLE_SUPPLEMENT_INSTANCE_INVALID")
    authorization = {key: block[key] for key in FIRST_AUTHORIZATION_FIELDS}
    if validate_declaration(authorization, now=now, check_window=check_window) != authorization:
        _fail("ROLE_SUPPLEMENT_DECLARATION_INVALID")
    return dict(block)



TENANT_OWNER_SCHEMA = "tenant_owner_authorization.v1"
TENANT_OWNER_ROLE_CODE = "tenant_owner"
TENANT_OWNER_TARGET_IDS = {"company_id", "registration_id", "beneficiary_id", "role_id", "role_version_id"}
TENANT_OWNER_REVOCATION_IDS = {"assignment_id", "grant_event_id"}
TENANT_OWNER_FIELDS = FIRST_AUTHORIZATION_FIELDS | TENANT_OWNER_TARGET_IDS | {
    "schema_version", "authorization_id", "operation", "tenant_key", "database", "database_oid",
}


def validate_tenant_owner_authorization(block, *, now=None, check_window=True):
    """Bind one independently approved action to a published role on one tenant instance."""
    if not isinstance(block, dict):
        _fail("TENANT_OWNER_DECLARATION_INVALID")
    operation = block.get("operation")
    fields = TENANT_OWNER_FIELDS
    ids = TENANT_OWNER_TARGET_IDS
    if operation == TENANT_OWNER_REVOKE_OPERATION:
        fields = fields | TENANT_OWNER_REVOCATION_IDS
        ids = ids | TENANT_OWNER_REVOCATION_IDS
    elif operation != TENANT_OWNER_GRANT_OPERATION:
        _fail("TENANT_OWNER_OPERATION_INVALID")
    if set(block) != fields or block["schema_version"] != TENANT_OWNER_SCHEMA:
        _fail("TENANT_OWNER_DECLARATION_INVALID")
    if block["role_code"] != TENANT_OWNER_ROLE_CODE:
        _fail("TENANT_OWNER_ROLE_INVALID")
    if any(type(block[key]) is not int or block[key] <= 0 for key in ids):
        _fail("TENANT_OWNER_TARGET_INVALID")
    for key, pattern in (
        ("tenant_key", r"[a-z][a-z0-9_]{2,62}"),
        ("database", r"[a-z][a-z0-9_]{2,62}"),
        ("database_oid", r"[1-9][0-9]{0,9}"),
    ):
        if not isinstance(block[key], str) or not re.fullmatch(pattern, block[key]):
            _fail("TENANT_OWNER_INSTANCE_INVALID")
    for key in ("authorization_id", "instance_generation", "database_uuid"):
        value = block[key]
        try:
            if not isinstance(value, str) or str(UUID(value)) != value:
                _fail("TENANT_OWNER_INSTANCE_INVALID")
        except ValueError:
            _fail("TENANT_OWNER_INSTANCE_INVALID")
    authorization = {key: block[key] for key in FIRST_AUTHORIZATION_FIELDS}
    if validate_declaration(authorization, now=now, check_window=check_window) != authorization:
        _fail("TENANT_OWNER_DECLARATION_INVALID")
    return dict(block)


def tenant_owner_subject(declaration):
    """Bind the exact canonical owner authorization to the platform approval."""
    validated = validate_tenant_owner_authorization(declaration, check_window=False)
    return hashlib.sha256(json.dumps(
        validated, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()


def validate_binding(
    *,
    opening_task_id,
    instance_generation,
    database_uuid,
    tenant_key,
    company_id,
    executor_id,
    beneficiary_id,
    role_id,
    role_version_id,
) -> dict:
    """Validate the dynamic facts to which the signed target is bound."""
    if (
        not isinstance(opening_task_id, int)
        or isinstance(opening_task_id, bool)
        or opening_task_id <= 0
    ):
        _fail("FIRST_AUTHORIZATION_OPENING_TASK_REQUIRED")
    for name, value in (
        ("instance_generation", instance_generation),
        ("database_uuid", database_uuid),
        ("tenant_key", tenant_key),
    ):
        if not _text(value) or len(_text(value)) > 128:
            _fail(f"FIRST_AUTHORIZATION_{name.upper()}_REQUIRED")
    positive = {
        "company_id": company_id,
        "executor_id": executor_id,
        "beneficiary_id": beneficiary_id,
        "role_id": role_id,
        "role_version_id": role_version_id,
    }
    for name, value in positive.items():
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            _fail(f"FIRST_AUTHORIZATION_{name.upper()}_REQUIRED")
    if executor_id == beneficiary_id:
        _fail("FIRST_AUTHORIZATION_INDEPENDENT_EXECUTOR_REQUIRED")
    return {
        "opening_task_id": opening_task_id,
        "instance_generation": _text(instance_generation),
        "database_uuid": _text(database_uuid),
        "tenant_key": _text(tenant_key),
        **positive,
    }


def qualification_key(binding: dict) -> str:
    """Stable idempotency key for one platform task on one tenant instance."""
    validated = validate_binding(**{
        key: binding.get(key)
        for key in (
            "opening_task_id",
            "instance_generation",
            "database_uuid",
            "tenant_key",
            "company_id",
            "executor_id",
            "beneficiary_id",
            "role_id",
            "role_version_id",
        )
    })
    canonical = json.dumps(
        validated,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def assert_signed_import_executor(env, identity_xmlid: str) -> dict:
    """Require the declared, currently imported, independent managed executor."""
    from odoo import SUPERUSER_ID
    from odoo.exceptions import AccessError

    from odoo.addons.smart_core.models.tenant_payload_import_batch import (
        _assert_signed_import_boundary,
    )
    from odoo.addons.smart_core.security import tenant_payload_operator

    executor = env.ref(identity_xmlid, raise_if_not_found=False)
    if (
        not executor
        or executor._name != "res.users"
        or executor.id == SUPERUSER_ID
        or not executor.active
    ):
        _fail("FIRST_AUTHORIZATION_EXECUTOR_UNAVAILABLE")
    _assert_signed_import_boundary(env)
    report = tenant_payload_operator.assert_import_operator(
        env,
        identity_xmlid=identity_xmlid,
    )
    if env.uid != executor.id:
        raise AccessError("FIRST_AUTHORIZATION_EXECUTOR_MISMATCH")
    operator = report.get("operator") or {}
    if not operator.get("is_importer") or operator.get("has_native_api_keys"):
        raise AccessError("FIRST_AUTHORIZATION_IMPORT_SCOPE_REQUIRED")
    return report
