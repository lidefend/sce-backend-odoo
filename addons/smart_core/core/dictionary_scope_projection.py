# -*- coding: utf-8 -*-
"""The one scope vocabulary for ``sc.dictionary`` startup projection.

``sc.dictionary.scope_type`` is ``global`` / ``company`` / ``role``. All three
have a delivery meaning in the startup contract:

* ``global`` — the platform-level (and industry-module published) reference set
  publishes under the ``__global__`` bucket;
* ``company`` — a company-level reference publishes for exactly the companies
  the acting principal is authorized for, and for no other principal;
* ``role`` — publishes under its own role code.

The company case has no bucket of its own because the startup contract is built
per principal: a company-level row is delivered *for that principal's own
company*, which is what the ``__global__`` bucket already means inside a
per-principal payload. It is therefore delivered only when the row's
``scope_ref`` names a company in the caller's authorized company reference set,
and withheld (never promoted) otherwise.

``scope_ref`` for a company row is the ``res.company`` id rendered as a string.
The authorized set comes from the single data-space authority
(``res.users._sc_data_company_ids()``) through ``authorized_company_references``
below — the one adapter both producers call, so no producer can widen a scope to
make delivery succeed. The bucket decision itself stays pure. An unknown scope,
a company row without authority and a company row without a usable reference are
all *withheld and reported*, never published as global.
"""
from __future__ import annotations

from typing import Iterable, Optional, Tuple

GLOBAL_SCOPE = "global"
COMPANY_SCOPE = "company"
ROLE_SCOPE = "role"
GLOBAL_BUCKET = "__global__"
DELIVERED_SCOPES = (GLOBAL_SCOPE, COMPANY_SCOPE, ROLE_SCOPE)

DISPOSITION_DELIVERED = "delivered"
DISPOSITION_UNKNOWN_SCOPE = "unknown_scope"
DISPOSITION_MISSING_REFERENCE = "missing_reference"
DISPOSITION_MISSING_COMPANY_OWNER = "missing_company_owner"
DISPOSITION_UNAUTHORIZED_COMPANY = "unauthorized_company"

_WITHHELD_DISPOSITIONS = (
    DISPOSITION_UNKNOWN_SCOPE,
    DISPOSITION_MISSING_REFERENCE,
    DISPOSITION_MISSING_COMPANY_OWNER,
    DISPOSITION_UNAUTHORIZED_COMPANY,
)


def company_scope_references(company_ids: Iterable) -> frozenset:
    """Normalize an authorized company id collection into ``scope_ref`` form."""
    return frozenset(str(int(company_id)) for company_id in company_ids or ())


def deliverable_scope_domain(
    authorized_company_refs: Iterable = (),
    current_company_ref=None,
) -> list:
    """Return the native ORM domain for rows this principal may receive.

    Scope filtering belongs in the query that applies the delivery limit.
    Filtering after ``limit=200`` lets another company's rows starve the
    principal's legitimate rows, even though those rows are later discarded.
    """
    authorized = company_scope_references(authorized_company_refs)
    company_ids = sorted(int(reference) for reference in authorized)
    if current_company_ref is None:
        company_scope_refs = sorted(authorized)
    else:
        normalized_current = relation_company_reference(current_company_ref)
        company_scope_refs = [normalized_current] if normalized_current in authorized else []
    return [
        "|",
        "|",
        ("scope_type", "=", GLOBAL_SCOPE),
        "&",
        ("scope_type", "=", COMPANY_SCOPE),
        ("scope_ref", "in", company_scope_refs),
        "&",
        ("scope_type", "=", ROLE_SCOPE),
        ("company_id", "in", company_ids),
    ]


def relation_company_reference(value) -> str:
    """Normalize one read relation value into the string company reference."""
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if isinstance(value, bool) or value in (None, ""):
        return ""
    try:
        company_id = int(value)
    except (TypeError, ValueError):
        return ""
    return str(company_id) if company_id > 0 else ""


def dictionary_payload_company_id(row) -> int:
    """Return the company that owns one delivered dictionary row, or ``0``."""
    company = relation_company_reference((row or {}).get("company_id"))
    if not company and (row or {}).get("scope_type") == COMPANY_SCOPE:
        company = relation_company_reference((row or {}).get("scope_ref"))
    return int(company) if company else 0


def authorized_company_references(env) -> Tuple[frozenset, str]:
    """Resolve the acting principal's company reference set from the authority.

    ``res.users._sc_data_company_ids()`` is the data-space company authority
    (registered, active, purpose-bounded, bootstrap company excluded). Resolution
    is fail-closed: an unavailable or failing authority yields the empty set, so
    company-level rows are withheld and counted instead of published to everyone.
    """
    user = getattr(env, "user", None)
    resolver = getattr(user, "_sc_data_company_ids", None)
    if not callable(resolver):
        return frozenset(), "unavailable"
    try:
        return company_scope_references(resolver()), "res_users_sc_data_company_ids"
    except Exception:
        return frozenset(), "unresolved"


def scope_disposition(
    scope_type: str,
    scope_ref: str,
    authorized_company_refs: Iterable = (),
    company_ref: str = "",
) -> Tuple[Optional[str], str]:
    """Return ``(bucket, reason)`` for one row; ``bucket`` is ``None`` on withhold."""
    scope = (scope_type or "").strip()
    ref = (scope_ref or "").strip()
    company = relation_company_reference(company_ref)
    if scope == GLOBAL_SCOPE:
        return GLOBAL_BUCKET, DISPOSITION_DELIVERED
    if scope == ROLE_SCOPE:
        if not ref:
            return None, DISPOSITION_MISSING_REFERENCE
        if not company:
            return None, DISPOSITION_MISSING_COMPANY_OWNER
        if company not in company_scope_references(authorized_company_refs):
            return None, DISPOSITION_UNAUTHORIZED_COMPANY
        return ref, DISPOSITION_DELIVERED
    if scope == COMPANY_SCOPE:
        if not ref:
            return None, DISPOSITION_MISSING_REFERENCE
        if ref in company_scope_references(authorized_company_refs):
            return GLOBAL_BUCKET, DISPOSITION_DELIVERED
        return None, DISPOSITION_UNAUTHORIZED_COMPANY
    return None, DISPOSITION_UNKNOWN_SCOPE


def projection_bucket(
    scope_type: str,
    scope_ref: str,
    authorized_company_refs: Iterable = (),
    company_ref: str = "",
) -> Optional[str]:
    """Return the delivery bucket for a row, or ``None`` when undeliverable."""
    bucket, _reason = scope_disposition(
        scope_type,
        scope_ref,
        authorized_company_refs,
        company_ref,
    )
    return bucket
