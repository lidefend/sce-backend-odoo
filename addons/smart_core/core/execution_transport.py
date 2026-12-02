"""Declared HTTP transport families for backend controllers.

Transport classification does not grant access. Authentication and authorization
remain owned by Odoo sessions/tokens, native ACLs and record rules.
"""
from __future__ import annotations


BUSINESS_INTENT = "business_intent"
AUTHENTICATION = "authentication"
PLATFORM_CONTROL = "platform_control"
BUSINESS_COMPATIBILITY = "business_compatibility"
PUBLIC_PRODUCT_CATALOG = "public_product_catalog"
RUNTIME_REFERENCE = "runtime_reference"
FILE_TRANSPORT = "file_transport"
PAGE_CARRIER = "page_carrier"

EXECUTION_TRANSPORTS = frozenset({
    BUSINESS_INTENT,
    AUTHENTICATION,
    PLATFORM_CONTROL,
    BUSINESS_COMPATIBILITY,
    PUBLIC_PRODUCT_CATALOG,
    RUNTIME_REFERENCE,
    FILE_TRANSPORT,
    PAGE_CARRIER,
})

BUSINESS_TRANSPORTS = frozenset({
    BUSINESS_INTENT,
    BUSINESS_COMPATIBILITY,
})

NON_BUSINESS_TRANSPORTS = EXECUTION_TRANSPORTS - BUSINESS_TRANSPORTS


def validate_execution_transport(value: str) -> str:
    transport = str(value or "").strip()
    if transport not in EXECUTION_TRANSPORTS:
        raise ValueError("unsupported execution transport: %s" % (transport or "<empty>"))
    return transport
