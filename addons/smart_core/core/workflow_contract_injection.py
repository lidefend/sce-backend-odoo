# -*- coding: utf-8 -*-
"""Inject the canonical platform workflow contract into ui.contract.v2."""

from __future__ import annotations

import logging

_logger = logging.getLogger(__name__)


def _text(value) -> str:
    return str(value or "").strip()


def inject_workflow_contract(env, contract, source, *, model, view_type):
    if view_type != "form" or not model:
        return
    if env is None or not getattr(env, "registry", None) or "smart_core.workflow.contract" not in env:
        return
    record_id = (
        source.get("record_id")
        or source.get("recordId")
        or ((source.get("head") or {}).get("record_id") if isinstance(source.get("head"), dict) else None)
    )
    try:
        record_id = int(record_id or 0)
    except Exception:
        record_id = 0
    try:
        service = env["smart_core.workflow.contract"]
        if model not in env.registry:
            return
        if record_id <= 0:
            workflow_contract = service.describe_model_actions(model)
        else:
            record = env[model].browse(record_id).exists()
            workflow_contract = service.describe_record(record) if record else {}
    except Exception:
        _logger.exception(
            "Failed to produce platform workflow contract for %s,%s", model, record_id
        )
        return
    if not isinstance(workflow_contract, dict) or not workflow_contract:
        return

    contract["workflowContract"] = workflow_contract
    status = contract.get("statusContract") if isinstance(contract.get("statusContract"), dict) else {}
    global_status = status.get("globalStatus") if isinstance(status.get("globalStatus"), dict) else {}
    if _text(workflow_contract.get("editability")) in {"readonly", "locked"}:
        global_status["pageAuth"] = "read"
        capabilities = global_status.get("effectiveRecordCapabilities")
        if isinstance(capabilities, dict):
            capabilities["write"] = False
        global_status["effectiveRenderProfile"] = "readonly"
    global_status["workflowPhase"] = workflow_contract.get("businessPhase")
    global_status["approvalPhase"] = workflow_contract.get("approvalPhase")
    status["globalStatus"] = global_status
    contract["statusContract"] = status


def project_native_workflow_actions(contract, *, model, record_id, view_type):
    """Project delivered native occurrences using their resolved action and status facts."""
    if view_type != "form" or not model or not record_id:
        return
    action_contract = contract.get("actionContract") or {}
    status_contract = contract.get("statusContract") or {}
    workflow = contract.get("workflowContract") or {}
    existing_actions = list(workflow.get("actions") or [])
    existing_available = list(workflow.get("availableActions") or [])
    # Existing workflow decisions govern those actions until their model facts
    # have been reconciled. An ordinary occurrence has no second authority.
    managed_methods = {
        _text(action.get("method"))
        for action in existing_actions + existing_available
        if _text(action.get("method"))
    }
    button_status = {
        status["backendIdentity"]: status
        for status in status_contract.get("buttonStatus") or []
        if status.get("backendIdentity")
    }
    declared, available = [], []
    for rule in action_contract.get("actionRuleList") or []:
        identity = rule.get("nativeIdentity") or {}
        backend_identity = _text(rule.get("backendIdentity"))
        if identity.get("authoritative") is not True or not backend_identity:
            continue
        button = rule.get("button") or {}
        kind = _text(button.get("type"))
        if kind not in {"object", "action"}:
            continue
        method = _text(button.get("name")) if kind == "object" else ""
        if (kind == "object" and not method) or method in managed_methods:
            continue
        target = dict(rule.get("target") or {})
        native_action = {
            "key": backend_identity,
            "backendIdentity": backend_identity,
            "nativeOccurrence": True,
            "intent": rule["intent"],
            "kind": kind,
            "label": rule.get("label") or identity.get("string") or rule["actionKey"],
            "target": target,
        }
        if method:
            target.setdefault("model", model)
            target.setdefault("id", record_id)
            target["method"] = method
            native_action["method"] = method
        status = button_status.get(backend_identity, {})
        visible = rule.get("authorizationAllowed") is True and status.get("visible") is not False
        enabled = (
            visible
            and status.get("disabled") is not True
            and rule.get("businessAvailable") is not False
            and rule.get("allowed") is True
            and rule.get("enabled") is True
            and rule.get("disabled") is not True
        )
        message = status.get("reasonMessage") or rule.get("reasonMessage")
        available.append({
            **native_action,
            "visible": visible,
            "enabled": enabled,
            "reason_code": status.get("reasonCode") or rule.get("reasonCode") or ("OK" if enabled else "ACTION_NOT_ALLOWED"),
            **({"blocked_message": message} if message else {}),
        })
        declared.append(native_action)
    if declared:
        contract["workflowContract"] = {
            "model": model,
            "record_id": record_id,
            "availabilityScope": "record",
            **workflow,
            "actions": [*existing_actions, *declared],
            "availableActions": [*existing_available, *available],
        }
