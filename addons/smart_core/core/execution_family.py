"""Machine-readable responsibility contract for intent handlers.

Execution families classify mechanism and ownership. They do not grant
permission: native Odoo ACLs, record rules, request scope and model guards remain
the only execution authority.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..utils.backend_contract_boundaries import (
    APPROVAL_POLICY_INTENTS,
    BUSINESS_CONFIG_INTENTS,
    FORM_FIELD_CONFIG_INTENTS,
    MENU_CONFIG_INTENTS,
)
from .intent_operation_policy import is_write_intent
from .native_operation_proxy import GENERIC_EXECUTION_INTENTS


PROJECTION_READ = "projection_read"
NATIVE_CRUD = "native_crud"
NATIVE_BUSINESS_COMMAND = "native_business_command"
CONFIGURATION_LIFECYCLE = "configuration_lifecycle"
COLLABORATION_COMMAND = "collaboration_command"
FILE_TRANSPORT = "file_transport"
AUTHENTICATION = "authentication"
PLATFORM_OPERATION = "platform_operation"

EXECUTION_FAMILIES = frozenset({
    PROJECTION_READ,
    NATIVE_CRUD,
    NATIVE_BUSINESS_COMMAND,
    CONFIGURATION_LIFECYCLE,
    COLLABORATION_COMMAND,
    FILE_TRANSPORT,
    AUTHENTICATION,
    PLATFORM_OPERATION,
})
MUTATION_CAPABLE_FAMILIES = frozenset({
    NATIVE_CRUD,
    NATIVE_BUSINESS_COMMAND,
    CONFIGURATION_LIFECYCLE,
    COLLABORATION_COMMAND,
    FILE_TRANSPORT,
    PLATFORM_OPERATION,
})

GENERIC_EXECUTION_FAMILIES = {
    "api.data": NATIVE_CRUD,
    "api.data.create": NATIVE_CRUD,
    "api.data.write": NATIVE_CRUD,
    "api.data.unlink": NATIVE_CRUD,
    "api.data.batch": NATIVE_CRUD,
    "api.data.import": NATIVE_CRUD,
    "api.onchange": NATIVE_CRUD,
    "execute_button": NATIVE_BUSINESS_COMMAND,
}
if set(GENERIC_EXECUTION_FAMILIES) != set(GENERIC_EXECUTION_INTENTS) | {"api.data.import"}:
    raise RuntimeError("generic execution family map must match the native and import surfaces")

CONFIGURATION_INTENTS = frozenset(
    value
    for mapping in (
        BUSINESS_CONFIG_INTENTS,
        FORM_FIELD_CONFIG_INTENTS,
        MENU_CONFIG_INTENTS,
        APPROVAL_POLICY_INTENTS,
    )
    for value in mapping.values()
) | frozenset({
    "search.favorite.set",
    "search.favorite.delete",
    "scene.preference.set",
    "user.view.preference.set",
})

CONFIGURATION_PREFIXES = (
    "sc.product.system_parameter.",
    "scenario.activation.",
)
AUTHENTICATION_PREFIXES = ("auth.",)
COLLABORATION_PREFIXES = ("chatter.", "global.message.")
FILE_PREFIXES = ("file.",)
PLATFORM_PREFIXES = (
    "platform.",
    "release.operator.",
    "scene.governance.",
    "scene.package.",
    "telemetry.",
    "usage.",
)


class ExecutionFamilyError(RuntimeError):
    code = "EXECUTION_FAMILY_INVALID"


def _intent_type(handler_cls: type) -> str:
    return str(getattr(handler_cls, "INTENT_TYPE", "") or "").strip()


def _source_kind(handler_cls: type) -> str:
    return str(getattr(handler_cls, "SOURCE_KIND", "") or "").strip().lower()


def _source_authority(handler_cls: type) -> Mapping[str, Any]:
    value = getattr(handler_cls, "SOURCE_AUTHORITY", {})
    return value if isinstance(value, Mapping) else {}


def _prefix_match(value: str, prefixes: tuple[str, ...]) -> bool:
    return any(value.startswith(prefix) for prefix in prefixes)


def _infer_family(handler_cls: type) -> str:
    intent = _intent_type(handler_cls)
    source_kind = _source_kind(handler_cls)
    source_authority = _source_authority(handler_cls)

    if intent in GENERIC_EXECUTION_FAMILIES:
        return GENERIC_EXECUTION_FAMILIES[intent]
    if intent in CONFIGURATION_INTENTS or _prefix_match(intent, CONFIGURATION_PREFIXES):
        return CONFIGURATION_LIFECYCLE
    if _prefix_match(intent, AUTHENTICATION_PREFIXES) or "auth_session" in source_kind:
        return AUTHENTICATION
    if (
        _prefix_match(intent, COLLABORATION_PREFIXES)
        or "collaboration" in source_kind
        or "chatter_" in source_kind
    ):
        return COLLABORATION_COMMAND
    if _prefix_match(intent, FILE_PREFIXES) or "attachment_" in source_kind:
        return FILE_TRANSPORT
    if _prefix_match(intent, PLATFORM_PREFIXES) or source_kind.startswith("release_"):
        return PLATFORM_OPERATION

    if (
        source_authority.get("projection_only") is False
        or bool(source_authority.get("write_authority"))
        or bool(source_authority.get("runtime_authority"))
    ):
        return NATIVE_BUSINESS_COMMAND
    if "projection" in source_kind:
        return PROJECTION_READ

    non_idempotent = bool(str(getattr(handler_cls, "NON_IDEMPOTENT_ALLOWED", "") or "").strip())
    if non_idempotent or is_write_intent(intent, non_idempotent=non_idempotent):
        return NATIVE_BUSINESS_COMMAND
    return PROJECTION_READ


def resolve_execution_family(handler_cls: type) -> str:
    explicit = str(getattr(handler_cls, "EXECUTION_FAMILY", "") or "").strip()
    if explicit and explicit not in EXECUTION_FAMILIES:
        raise ExecutionFamilyError(
            "%s declares unsupported EXECUTION_FAMILY=%s"
            % (handler_cls.__name__, explicit)
        )
    family = explicit or _infer_family(handler_cls)
    if family not in EXECUTION_FAMILIES:
        raise ExecutionFamilyError(
            "%s resolved an unsupported execution family=%s"
            % (handler_cls.__name__, family)
        )
    return family


def handler_execution_contract(handler_cls: type) -> dict[str, Any]:
    family = resolve_execution_family(handler_cls)
    source_authority = _source_authority(handler_cls)
    authorities = source_authority.get("authorities")
    if not isinstance(authorities, (list, tuple)):
        authorities = getattr(handler_cls, "SOURCE_AUTHORITIES", ()) or ()
    authorities = tuple(dict.fromkeys(str(value) for value in authorities if str(value).strip()))
    transport = {
        AUTHENTICATION: "authentication",
        PLATFORM_OPERATION: "platform_control",
    }.get(family, "intent")
    return {
        "family": family,
        "explicit": bool(str(getattr(handler_cls, "EXECUTION_FAMILY", "") or "").strip()),
        "mutation_capable": family in MUTATION_CAPABLE_FAMILIES,
        "transport": transport,
        "source_kind": str(source_authority.get("kind") or getattr(handler_cls, "SOURCE_KIND", "") or ""),
        "authority_sources": list(authorities),
        "result_contract": "intent_envelope_v1",
        "native_permission_required": True,
    }
