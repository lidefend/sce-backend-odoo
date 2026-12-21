"""Seal native action rows with the same authority used by execution."""

from __future__ import annotations

import re
from typing import Any, NamedTuple

try:
    from odoo.exceptions import AccessError
except ImportError:  # pragma: no cover - host-runnable contract guards stub odoo
    class AccessError(Exception):
        pass


DECLARATION = "_sc_native_button_actions"
READONLY_NAVIGATION = "_sc_readonly_navigation_button_methods"
PURPOSES = {"navigation", "document_helper", "other"}
ACCESS_MODES = {"read", "write"}
_METHOD = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")


class NativeButtonDeclarationError(ValueError):
    """The owner supplied ambiguous or invalid button authority."""


class NativeButtonFact(NamedTuple):
    purpose: str
    access_mode: str
    implementation: str = "model"


def declared_model(name, inherits) -> str:
    if isinstance(name, str) and name:
        return name
    if isinstance(inherits, str):
        return inherits
    if isinstance(inherits, (tuple, list)) and len(inherits) == 1 and isinstance(inherits[0], str):
        return inherits[0]
    return ""


def declared_button_facts(rows) -> dict[str, NativeButtonFact]:
    if not isinstance(rows, (tuple, list)):
        raise NativeButtonDeclarationError(f"{DECLARATION} must be a sequence of declarations")
    facts = {}
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) not in (3, 4):
            raise NativeButtonDeclarationError("expected method, purpose and access mode")
        method, purpose, access_mode, *implementation = row
        if not isinstance(method, str) or not _METHOD.fullmatch(method):
            raise NativeButtonDeclarationError(f"invalid public method: {method!r}")
        if not isinstance(purpose, str) or purpose not in PURPOSES:
            raise NativeButtonDeclarationError(f"{method}: invalid purpose {purpose!r}")
        if not isinstance(access_mode, str) or access_mode not in ACCESS_MODES:
            raise NativeButtonDeclarationError(f"{method}: invalid access mode {access_mode!r}")
        if implementation and implementation != ["odoo"]:
            raise NativeButtonDeclarationError(f"{method}: invalid implementation owner")
        if method in facts:
            raise NativeButtonDeclarationError(f"{method}: duplicate declaration")
        facts[method] = NativeButtonFact(purpose, access_mode, *implementation)
    return facts


def model_button_fact(model, method: str) -> NativeButtonFact | None:
    """Resolve explicit facts for this exact model, including same-model extensions."""
    model_name = getattr(model, "_name", "")
    fact = None
    for cls in type(model).__mro__:
        attrs = vars(cls)
        if DECLARATION not in attrs:
            continue
        if declared_model(attrs.get("_name"), attrs.get("_inherit")) != model_name:
            continue
        declared = declared_button_facts(attrs[DECLARATION]).get(method)
        if not declared:
            continue
        if fact is not None:
            raise NativeButtonDeclarationError(f"{model_name}.{method}: duplicate declaration")
        fact = declared
    readonly = method in (getattr(model, READONLY_NAVIGATION, ()) or ())
    if fact is not None:
        if readonly:
            raise NativeButtonDeclarationError(f"{model_name}.{method}: conflicts with readonly navigation")
        if not callable(getattr(model, method, None)):
            raise NativeButtonDeclarationError(f"{model_name}.{method}: method is unavailable")
        return fact
    return NativeButtonFact("navigation", "read") if readonly else None


_REVIEW_DECISION_METHODS = {
    "action_approval_decision",
    "action_approval_reject",
    "reject_tier",
    "validate_tier",
}


def is_read_scoped_button(env_model, method_name: str) -> bool:
    return method_name in (getattr(env_model, "_sc_read_scoped_button_methods", ()) or ())


def button_access_mode(env_model, method_name: str) -> str:
    """One access-mode authority shared by execution and contract production."""
    try:
        fact = model_button_fact(env_model, method_name)
        return _effective_access_mode(env_model, method_name, fact)
    except NativeButtonDeclarationError as error:
        raise AccessError("ACTION_AUTHORITY_DECLARATION_INVALID") from error


def _effective_access_mode(model, method: str, fact: NativeButtonFact | None) -> str:
    if is_read_scoped_button(model, method):
        if fact is not None and fact.access_mode != "read":
            raise NativeButtonDeclarationError(f"{method}: conflicts with read-scoped access")
        return "read"
    return fact.access_mode if fact else "write"


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _row_has_declared_verdict(row: dict[str, Any]) -> bool:
    if isinstance(row.get("authorizationAllowed"), bool):
        return True
    if row.get("entitlementEvaluated") is True:
        return True
    source_channel = _text(row.get("sourceChannel"))
    if source_channel in {"runtime_business_action", "product_contract"} and any(
        key in row
        for key in (
            "businessAvailable",
            "allowed",
            "enabled",
            "disabled",
        )
    ):
        return True
    return any(
        isinstance(trace, dict) and trace.get("entitlementEvaluated") is True
        for trace in row.get("sourceTrace") or []
    )


def _sync_status_contract(
    contract: dict[str, Any],
    row: dict[str, Any],
    *,
    allowed: bool,
    reason_code: str = "",
    reason_message: str = "",
) -> None:
    backend_identity = _text(row.get("backendIdentity"))
    action_key = _text(row.get("actionKey"))
    btn_id = f"btn.{action_key}" if action_key else ""
    statuses = _dict(contract.get("statusContract")).get("buttonStatus")
    if not isinstance(statuses, list):
        return
    status = next(
        (
            item
            for item in statuses
            if isinstance(item, dict)
            and (
                (backend_identity and _text(item.get("backendIdentity")) == backend_identity)
                or (btn_id and _text(item.get("btnId")) == btn_id)
            )
        ),
        None,
    )
    if status is None:
        status = {"btnId": btn_id} if btn_id else {}
        if not status:
            return
        statuses.append(status)
    if backend_identity:
        status["backendIdentity"] = backend_identity
    status["visible"] = bool(allowed)
    status["disabled"] = not allowed
    if reason_code:
        status["reasonCode"] = reason_code
    else:
        status.pop("reasonCode", None)
    if reason_message:
        status["reasonMessage"] = reason_message
    else:
        status.pop("reasonMessage", None)


def _record_rule_allows(model, record_id: int, access_mode: str) -> tuple[bool, str]:
    if record_id <= 0:
        return True, ""
    try:
        record = model.browse(record_id)
        if not record.exists():
            return False, "ACTION_RECORD_NOT_FOUND"
        record.check_access_rule(access_mode)
    except AccessError:
        return False, "ACTION_RECORD_PERMISSION_DENIED"
    except Exception:
        return False, "ACTION_RECORD_AUTHORITY_UNRESOLVED"
    return True, ""


def row_record_entry_available(row: dict[str, Any], status: dict[str, Any]) -> bool:
    if row.get("sourceWidgetId") != "page.row":
        return False
    target = _dict(row.get("target"))
    entry = _dict(_dict(target.get("entry_target")).get("record_entry") or target.get("record_entry"))
    if not (_text(entry.get("model")) and entry.get("record_id") and entry.get("entry_intent")):
        return False
    if (row.get("disabled") is True or any(row.get(key) is False for key in
            ("allowed", "enabled", "visible", "authorizationAllowed", "businessAvailable"))):
        return False
    action_id = _text(row.get("actionId"))
    action_key = _text(row.get("actionKey"))
    aliases = {value for key in (action_id, action_key) if key for value in (key, f"btn.{key}")}
    backend_id = row.get("backendIdentity")
    buttons = status.get("buttonStatus")
    if not isinstance(buttons, list):
        buttons = []
    return not any(
        (button.get("visible") is False or button.get("disabled") is True)
        for button in buttons
        if isinstance(button, dict) and (
            (button.get("btnId") or button.get("buttonId") or button.get("actionId")) in aliases
            or (backend_id and button.get("backendIdentity") == backend_id)
        )
    )


def _is_native_row_open(contract: dict[str, Any], row: dict[str, Any], model: str) -> bool:
    """Recognize the published row link back into its current native action."""
    if row.get("sourceWidgetId") != "page.row" or row.get("intent") != "open" or _dict(row.get("button")):
        return False
    channel = _text(row.get("sourceChannel"))
    if not (channel.startswith("contract_") and channel.endswith("_row_action")):
        return False
    if row.get("permissionConstraints"):
        return False
    target = _dict(row.get("target"))
    entry = _dict(target.get("record_entry"))
    native = _dict(contract.get("nativeActionContract"))
    identity = _dict(native.get("identity"))
    action_id = identity.get("actionId")
    page_status = _dict(_dict(contract.get("statusContract")).get("globalStatus"))
    return (
        type(action_id) is int and action_id > 0
        and identity.get("actionType") == "ir.actions.act_window"
        and identity.get("model") == target.get("model") == entry.get("model") == model
        and action_id == target.get("action_id") == entry.get("action_id")
        and entry.get("record_id") == "${id}" and entry.get("entry_intent") == "open"
        and _dict(native.get("projectionAvailability")).get("status") == "available"
        and page_status.get("pageVisible") is not False and page_status.get("pageAuth") in {"read", "edit", "admin"}
    )


def apply_native_action_permission_verdicts(
    env,
    contract: dict[str, Any],
    *,
    model: str,
    record_id: Any = 0,
) -> None:
    """Add explicit verdicts without overriding declared business actions.

    Missing or malformed native authority is denied. Record rules remain runtime
    ORM facts and are checked against the current record when one is supplied.
    """
    if not isinstance(contract, dict) or not model:
        return
    try:
        env_model = env[model]
    except Exception:
        return
    try:
        record_id = int(record_id or 0)
    except (TypeError, ValueError):
        record_id = 0

    action_contract = _dict(contract.get("actionContract"))
    rows = action_contract.get("actionRuleList")
    if not isinstance(rows, list):
        return
    model_access_cache: dict[str, bool] = {}
    record_rule_cache: dict[str, tuple[bool, str]] = {}
    for row in rows:
        if not isinstance(row, dict) or _row_has_declared_verdict(row) or row.get("intent") == "api.onchange":
            continue
        button = _dict(row.get("button"))
        button_type = _text(button.get("type") or button.get("buttonType")).lower() or "object"
        method_name = _text(
            button.get("name")
            or button.get("method")
            or _dict(row.get("target")).get("method")
        )
        row_open = _is_native_row_open(contract, row, model)
        if row_open and not row_record_entry_available(row, _dict(contract.get("statusContract"))):
            continue
        if not method_name and not row_open:
            row.update(
                authorizationAllowed=False,
                entitlementEvaluated=True,
                allowed=False,
                enabled=False,
                disabled=True,
                reasonCode="ACTION_IDENTITY_UNRESOLVED",
            )
            _sync_status_contract(
                contract,
                row,
                allowed=False,
                reason_code="ACTION_IDENTITY_UNRESOLVED",
            )
            continue

        if row_open:
            access_mode = "read"
        elif button_type == "server" or button_type == "server_action":
            access_mode = "write"
        elif button_type == "action":
            access_mode = "read"
        elif button_type == "object":
            if not callable(getattr(env_model, method_name, None)):
                row.update(
                    authorizationAllowed=False,
                    entitlementEvaluated=True,
                    allowed=False,
                    enabled=False,
                    disabled=True,
                    reasonCode="ACTION_METHOD_NOT_CALLABLE",
                )
                _sync_status_contract(
                    contract,
                    row,
                    allowed=False,
                    reason_code="ACTION_METHOD_NOT_CALLABLE",
                )
                continue
            try:
                fact = model_button_fact(env_model, method_name)
                access_mode = (
                    "read" if method_name in _REVIEW_DECISION_METHODS
                    else _effective_access_mode(env_model, method_name, fact)
                )
            except NativeButtonDeclarationError:
                reason_code = "ACTION_AUTHORITY_DECLARATION_INVALID"
                row.update(
                    authorizationAllowed=False,
                    entitlementEvaluated=True,
                    allowed=False,
                    enabled=False,
                    disabled=True,
                    reasonCode=reason_code,
                )
                _sync_status_contract(contract, row, allowed=False, reason_code=reason_code)
                continue
            if fact:
                source = {
                    "source": "model_native_button",
                    "purpose": fact.purpose,
                    "accessMode": access_mode,
                }
                trace = row.get("sourceTrace") or []
                if source not in trace:
                    row["sourceTrace"] = [*trace, source]
        else:
            row.update(
                authorizationAllowed=False,
                entitlementEvaluated=True,
                allowed=False,
                enabled=False,
                disabled=True,
                reasonCode="ACTION_TYPE_UNRESOLVED",
            )
            _sync_status_contract(
                contract,
                row,
                allowed=False,
                reason_code="ACTION_TYPE_UNRESOLVED",
            )
            continue

        if access_mode not in model_access_cache:
            try:
                model_access_cache[access_mode] = bool(
                    env_model.check_access_rights(
                        access_mode,
                        raise_exception=False,
                    )
                )
            except Exception:
                model_access_cache[access_mode] = False
        allowed = model_access_cache[access_mode]
        reason_code = "" if allowed else "ACTION_PERMISSION_DENIED"
        if allowed:
            if access_mode not in record_rule_cache:
                record_rule_cache[access_mode] = _record_rule_allows(
                    env_model,
                    record_id,
                    access_mode,
                )
            allowed, reason_code = record_rule_cache[access_mode]
        row.update(
            authorizationAllowed=allowed,
            entitlementEvaluated=True,
            allowed=allowed,
            enabled=allowed,
            disabled=not allowed,
            **({"reasonCode": reason_code} if reason_code else {}),
        )
        _sync_status_contract(
            contract,
            row,
            allowed=allowed,
            reason_code=reason_code,
        )
