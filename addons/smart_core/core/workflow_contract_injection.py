# -*- coding: utf-8 -*-
"""Inject the canonical platform workflow contract into ui.contract.v2."""

from __future__ import annotations

from collections import Counter

from .form_configuration_compiler import FormConfigurationError
from .native_action_permission import (
    action_rule_allows_execution,
    action_status_allows_execution,
    resolve_action_status,
    window_action_target_matches,
)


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
    if model not in env.registry:
        return
    service = env["smart_core.workflow.contract"]
    try:
        if record_id <= 0:
            workflow_contract = service.describe_model_actions(model)
        else:
            record = env[model].browse(record_id).exists()
            workflow_contract = service.describe_record(record) if record else {}
        if not isinstance(workflow_contract, dict):
            raise ValueError("WORKFLOW_PROFILE_PROJECTION_INVALID")
        if not workflow_contract:
            if service.is_model_supported(model):
                raise ValueError("WORKFLOW_SUPPORTED_MODEL_PROJECTION_MISSING")
            return
    except Exception as exc:
        raise FormConfigurationError("WORKFLOW_PROFILE_PROJECTION_FAILED", "workflowContract") from exc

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


def native_workflow_action_refs(contract, workflow):
    """Reference ordinary delivered occurrences with an unambiguous action and status."""
    rules = [
        rule for rule in (contract.get("actionContract") or {}).get("actionRuleList") or []
        if isinstance(rule, dict)
    ]
    statuses = (contract.get("statusContract") or {}).get("buttonStatus") or []
    managed_methods = {
        action["method"]
        for action in (workflow.get("actions") or [])
        if action.get("method")
    }
    action_ids = Counter(_text(rule.get("actionId")) for rule in rules)
    backend_ids = Counter(_text(rule.get("backendIdentity")) for rule in rules)
    refs = []
    for rule in rules:
        action_id = _text(rule.get("actionId"))
        backend_id = _text(rule.get("backendIdentity"))
        if not action_id or not backend_id or action_ids[action_id] != 1 or backend_ids[backend_id] != 1:
            continue
        if (rule.get("nativeIdentity") or {}).get("authoritative") is not True:
            continue
        button = rule.get("button") or {}
        kind = button.get("type")
        name = _text(button.get("name"))
        if kind not in {"object", "action"} or not name:
            continue
        if kind == "object" and name in managed_methods:
            continue
        if kind == "action" and not window_action_target_matches(rule, name):
            continue
        if not action_rule_allows_execution(rule):
            continue
        status = resolve_action_status(rule, statuses, action_rules=rules)
        if status is not None and action_status_allows_execution(status):
            refs.append({"actionId": action_id, "backendIdentity": backend_id})
    return refs


def project_native_workflow_actions(env, contract, *, model, record_id, view_type):
    """Attach occurrence references and validate the final delivered workflow."""
    if view_type != "form" or not model:
        return
    workflow = contract.get("workflowContract") or {}
    if type(record_id) is int and record_id > 0:
        refs = native_workflow_action_refs(contract, workflow)
        if refs:
            workflow = {
                "model": model,
                "record_id": record_id,
                "availabilityScope": "native_occurrences",
                **workflow,
                "nativeActionRefs": refs,
            }
    if workflow:
        try:
            env["smart_core.workflow.contract"]._assert_workflow_contract_consistency(workflow, delivered=contract)
        except ValueError as exc:
            raise FormConfigurationError(str(exc), "workflowContract") from exc
        contract["workflowContract"] = workflow
