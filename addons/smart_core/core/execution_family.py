"""Machine-readable responsibility contract for intent handlers.

Execution families classify mechanism and ownership. They do not grant
permission: native Odoo ACLs, record rules, request scope and model guards remain
the only execution authority.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .native_operation_proxy import GENERIC_EXECUTION_INTENTS
from .intent_operation_policy import declared_execution_policies, handler_can_mutate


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

class ExecutionFamilyError(RuntimeError):
    code = "EXECUTION_FAMILY_INVALID"


def _source_authority(handler_cls: type) -> Mapping[str, Any]:
    # A method can add projection metadata, but its resulting descriptor is the
    # same authority consumed by registration and runtime execution. Base's
    # implementation resolves declarative attributes without calling us back.
    factory = getattr(handler_cls, "source_authority_contract", None)
    value = factory() if callable(factory) else getattr(handler_cls, "SOURCE_AUTHORITY", {})
    if not isinstance(value, Mapping):
        raise ExecutionFamilyError("%s has invalid source authority" % handler_cls.__name__)
    result = dict(value)
    kind = result.get("kind", getattr(handler_cls, "SOURCE_KIND", ""))
    authorities = result.get("authorities", getattr(handler_cls, "SOURCE_AUTHORITIES", ()))
    if (not isinstance(kind, str) or not kind.strip()
            or not isinstance(authorities, (list, tuple)) or not authorities
            or any(not isinstance(item, str) or not item.strip() for item in authorities)):
        raise ExecutionFamilyError("%s must declare source kind and nonempty authority sources" % handler_cls.__name__)
    result["kind"] = kind.strip()
    result["authorities"] = list(dict.fromkeys(item.strip() for item in authorities))
    return result


def resolve_execution_family(handler_cls: type) -> str:
    family = str(getattr(handler_cls, "EXECUTION_FAMILY", "") or "").strip()
    if not family:
        raise ExecutionFamilyError("%s is missing EXECUTION_FAMILY" % handler_cls.__name__)
    if family not in EXECUTION_FAMILIES:
        raise ExecutionFamilyError(
            "%s declares unsupported EXECUTION_FAMILY=%s" % (handler_cls.__name__, family)
        )
    intent = str(getattr(handler_cls, "INTENT_TYPE", "") or "").strip()
    required = GENERIC_EXECUTION_FAMILIES.get(intent)
    if required and family != required:
        raise ExecutionFamilyError("%s must use %s for %s" % (handler_cls.__name__, required, intent))
    if family == PROJECTION_READ and _source_authority(handler_cls).get("projection_only") is False:
        raise ExecutionFamilyError("%s declares a non-projection authority as projection_read" % handler_cls.__name__)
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
        "execution_policies": list(declared_execution_policies(handler_cls)),
        "explicit": bool(str(getattr(handler_cls, "EXECUTION_FAMILY", "") or "").strip()),
        "mutation_capable": handler_can_mutate(handler_cls),
        "transport": transport,
        "source_kind": source_authority["kind"],
        "authority_sources": list(authorities),
        "result_contract": "intent_envelope_v1",
        "native_permission_required": True,
    }
