# -*- coding: utf-8 -*-
"""Client contract version and carrier negotiation.

This module decides one delivery projection for one request. It is deliberately
independent of Odoo and rendering so the compatibility matrix is executable
without a database. The contracts themselves remain owned by Contract V2,
Page Orchestration and the semantic registry.
"""
from __future__ import annotations

from typing import Any, Iterable


NEGOTIATION_VERSION = "1.0.0"
CURRENT_CONTRACT_VERSION = "2.7.0"
CURRENT_PAGE_ORCHESTRATION_VERSION = "2.1.0"

PAGE_BLOCK_DATA_CAPABILITY = "page_block_data.v1"
ATTACHMENT_FACT_CAPABILITY = "attachment_fact.v1"
PAGE_BLOCK_ACTION_CAPABILITY = "page_block_action.v1"
KNOWN_CARRIERS = (
    PAGE_BLOCK_DATA_CAPABILITY,
    ATTACHMENT_FACT_CAPABILITY,
    PAGE_BLOCK_ACTION_CAPABILITY,
)
STABLE_CLIENT_TYPES = ("web_pc", "wx_mini", "harmony_h5")
INTERNAL_CLIENT_TYPE = "web_pc"
INTERNAL_ACCEPTED_CONTRACT_VERSIONS = ("2.7.x",)
WEB_CLIENT_CONTRACT_CAPABILITIES = (
    "container_tree.v2",
    "data_source.v2",
    "action_rule.v2",
    "relation_entry.v2",
    "status_contract.v2",
    "form_layout.children_owner.v1",
    "form.feedback.message.v1",
    "form.feedback.draft.v1",
    "form.navigation.anchor.v1",
    "form.display.ribbon.v1",
    "view.tree.v1",
    "view.kanban.v1",
    "view.form.v1",
    "view.pivot.v1",
    "view.graph.v1",
    "view.calendar.v1",
    "view.gantt.v1",
    "view.hierarchy.v1",
    "view.activity.v1",
    "view.dashboard.v1",
    "page_block_data.v1",
)

REASON_CONTRACT_VERSION_UNSUPPORTED = "CONTRACT_VERSION_UNSUPPORTED"


class ContractNegotiationError(ValueError):
    """Typed refusal with one stable transport reason."""

    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code


def _text(value: Any) -> str:
    return str(value or "").strip()


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        source: Iterable[Any] = value.split(",")
    elif isinstance(value, (list, tuple, set)):
        source = value
    else:
        source = ()
    return sorted({_text(item) for item in source if _text(item)})


def _alias_value(
    params: dict[str, Any],
    snake_name: str,
    camel_name: str,
) -> tuple[bool, Any]:
    """Read one declaration while refusing conflicting wire aliases."""

    snake_present = snake_name in params
    camel_present = camel_name in params
    if snake_present and camel_present and params[snake_name] != params[camel_name]:
        raise ContractNegotiationError(
            REASON_CONTRACT_VERSION_UNSUPPORTED,
            f"conflicting declarations: {snake_name} and {camel_name}",
        )
    if snake_present:
        return True, params[snake_name]
    if camel_present:
        return True, params[camel_name]
    return False, None


def accepted_minors(value: Any) -> tuple[int, ...]:
    """Return supported Contract V2 minor versions declared by the client."""

    minors: set[int] = set()
    for token in _string_list(value):
        normalized = token.lower()
        if not normalized.startswith("2."):
            continue
        suffix = normalized[2:]
        minor = suffix.split(".", 1)[0]
        if not minor.isdigit():
            continue
        parsed = int(minor)
        if parsed == 7:
            minors.add(parsed)
    return tuple(sorted(minors, reverse=True))


def negotiate_client_contract(
    *,
    client_type: Any,
    accepted_contract_versions: Any = None,
    client_contract_capabilities: Any = None,
) -> dict[str, Any]:
    """Choose one complete contract projection.

    Contract V2.7 is the only delivered protocol. Missing identity, missing
    version declaration or an unknown version fails closed; pre-production
    legacy projections are not retained as a second contract model.
    """

    resolved_client = _text(client_type)
    versions = _string_list(accepted_contract_versions)
    capabilities = _string_list(client_contract_capabilities)
    if not resolved_client:
        raise ContractNegotiationError(
            REASON_CONTRACT_VERSION_UNSUPPORTED,
            "client_type is required when contract versions or capabilities are declared",
        )
    if resolved_client not in STABLE_CLIENT_TYPES:
        raise ContractNegotiationError(
            REASON_CONTRACT_VERSION_UNSUPPORTED,
            f"unsupported client type: {resolved_client}",
        )
    if not versions:
        raise ContractNegotiationError(
            REASON_CONTRACT_VERSION_UNSUPPORTED,
            "accepted contract versions are required",
        )
    minors = accepted_minors(versions)
    if not minors:
        raise ContractNegotiationError(
            REASON_CONTRACT_VERSION_UNSUPPORTED,
            "no common Contract V2 version",
        )
    page_block_data_enabled = PAGE_BLOCK_DATA_CAPABILITY in capabilities
    page_block_action_enabled = PAGE_BLOCK_ACTION_CAPABILITY in capabilities
    if 7 in minors:
        compatibility_mode = (
            "page_block_data_and_action_v1"
            if page_block_data_enabled and page_block_action_enabled
            else "page_block_action_v1"
            if page_block_action_enabled
            else "page_block_data_v1"
        )
        return {
            "negotiationVersion": NEGOTIATION_VERSION,
            "status": "current",
            "clientType": resolved_client,
            "compatibilityMode": compatibility_mode,
            "acceptedContractVersions": versions,
            "clientContractCapabilities": capabilities,
            "contractVersion": CURRENT_CONTRACT_VERSION,
            "pageOrchestrationVersion": CURRENT_PAGE_ORCHESTRATION_VERSION,
            "carriers": {
                PAGE_BLOCK_DATA_CAPABILITY: {
                    "schemaVersion": "1.0.0",
                    "enabled": page_block_data_enabled,
                },
                ATTACHMENT_FACT_CAPABILITY: {"schemaVersion": "1.0.0", "enabled": False},
                PAGE_BLOCK_ACTION_CAPABILITY: {
                    "schemaVersion": "1.0.0",
                    "enabled": page_block_action_enabled,
                },
            },
        }
    raise ContractNegotiationError(
        REASON_CONTRACT_VERSION_UNSUPPORTED,
        "no common supported Contract V2 version",
    )


def carrier_enabled(negotiation: dict[str, Any], carrier: str) -> bool:
    carriers = negotiation.get("carriers") if isinstance(negotiation, dict) else {}
    row = carriers.get(carrier) if isinstance(carriers, dict) else {}
    return bool(isinstance(row, dict) and row.get("enabled") is True)


def with_internal_client_contract(
    params: Any = None,
    *,
    client_type: Any = None,
    capabilities: Any = None,
) -> dict[str, Any]:
    """Declare the protocol identity of a trusted backend-to-backend call.

    This helper is only for internal consumers of a contract handler. External
    requests must still declare their identity themselves, and explicit values
    supplied by a caller are preserved so old or malformed declarations remain
    fail-closed.
    """

    resolved = dict(params) if isinstance(params, dict) else {}
    declarations = (
        ("client_type", "clientType"),
        ("accepted_contract_versions", "acceptedContractVersions"),
        ("client_contract_capabilities", "clientContractCapabilities"),
    )
    defaults = {
        "client_type": _text(client_type) or INTERNAL_CLIENT_TYPE,
        "accepted_contract_versions": list(INTERNAL_ACCEPTED_CONTRACT_VERSIONS),
        "client_contract_capabilities": (
            list(capabilities) if isinstance(capabilities, (list, tuple, set)) else []
        ),
    }
    for snake_name, camel_name in declarations:
        present, value = _alias_value(resolved, snake_name, camel_name)
        if present:
            resolved[snake_name] = value
            resolved.pop(camel_name, None)
        else:
            resolved[snake_name] = defaults[snake_name]
    return resolved


def negotiate_payload(
    payload: Any,
    *,
    headers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Negotiate from an Odoo intent payload without importing Odoo."""

    envelope = payload if isinstance(payload, dict) else {}
    params = envelope.get("params") if isinstance(envelope.get("params"), dict) else envelope
    source_headers = headers if isinstance(headers, dict) else {}
    client_header = (
        source_headers.get("X-SC-Client-Type")
        or source_headers.get("x-sc-client-type")
    )
    _client_present, declared_client = _alias_value(params, "client_type", "clientType")
    _versions_present, accepted_versions = _alias_value(
        params, "accepted_contract_versions", "acceptedContractVersions",
    )
    _capabilities_present, capabilities = _alias_value(
        params, "client_contract_capabilities", "clientContractCapabilities",
    )
    return negotiate_client_contract(
        client_type=client_header or declared_client,
        accepted_contract_versions=accepted_versions,
        client_contract_capabilities=capabilities,
    )
