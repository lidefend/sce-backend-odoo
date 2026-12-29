"""Compile industry content declarations; only P0 receives the output contract.

Providers receive source facts and request context, never the mutable final
contract. This is a closed set of semantic slots, not a generic patch protocol.
"""
from copy import deepcopy

SCHEMA = "contract-content/v1"
SLOTS = frozenset({
    "schema", "authority", "readiness", "hierarchy", "delete_denial",
    "business_actions", "field_presentation", "native_action_inputs",
})


def _mapping(value, keys, location):
    if not isinstance(value, dict) or set(value) - set(keys):
        raise ValueError("CONTRACT_CONTENT_INVALID:" + location)
    return value


def _shape(value, schema, location):
    if isinstance(schema, dict):
        _mapping(value, schema, location)
        for key, item in value.items():
            _shape(item, schema[key], location + "." + key)
    elif isinstance(schema, list):
        if not isinstance(value, list):
            raise ValueError("CONTRACT_CONTENT_INVALID:" + location)
        for index, item in enumerate(value):
            _shape(item, schema[0], location + "." + str(index))
    elif type(value) not in (schema if isinstance(schema, tuple) else (schema,)):
        raise ValueError("CONTRACT_CONTENT_INVALID:" + location)


# Closed platform content shapes. Industry providers select values and business
# method references; they cannot extend these keys or insert permission objects.
_TEXT = str
VOCABULARY = {
    **{key: str for key in ("fieldType", "introduceLabel", "actionModel")},
    "optionalDetails": {key: str for key in (
        "entryLabel", "populatedLabel", "directAmountMessage", "linkedAmountMessage",
        "lastRowRemovalActionLabel", "lastRowRemovalMessage")},
    "amountBinding": {key: str for key in (
        "mode", "sourceField", "targetField", "activeField", "stateField", "rounding", "emptyBehavior")},
    "actionMethods": {key: str for key in ("search", "preview", "introduce")},
    "introduceDialog": {
        **{key: str for key in (
            "purpose", "title", "description", "searchPlaceholder", "searchActionLabel",
            "searchLoadingLabel", "searchEmptyLabel", "resultContractLabel", "resultAmountLabel",
            "resultLineCountLabel", "resultLineCountSuffix", "switchSourceLabel", "selectAllLabel",
            "summarySelectedPrefix", "summaryLineCountSuffix", "summarySettlementAmountLabel",
            "summaryApplicableAmountLabel", "stateAppliedLabel", "stateApplicableLabel",
            "allAppliedLabel", "historyTitle", "historyCountSuffix", "historyExpandLabel",
            "historyCollapseLabel", "ratioModeLabel", "amountModeLabel", "ratioPlaceholder",
            "totalPlaceholder", "ratioHint", "amountHint", "applyTotalLabel", "cancelLabel",
            "confirmLabel", "recordRequiredMessage")},
        "columnLabels": {key: str for key in ("name", "contract", "settlementAmount", "applied", "remaining", "state")},
        "payloadFields": {key: str for key in ("record", "source", "sourceLines", "applyMode", "ratio", "totalAmount", "searchKeyword")},
    },
}
ACTION_CONTENT = {
    **{key: str for key in (
        "key", "action_key", "label", "kind", "name", "level", "source_widget_id",
        "selection", "method", "intent", "reason_code", "blocked_message", "warning_message",
        "suggested_action", "required_role_key", "required_role_label", "handoff_hint",
        "presentation_authority", "target_scope", "target", "url", "source_authority", "work_item_action_key")},
    **{key: bool for key in (
        "visible", "allowed", "enabled", "disabled", "business_available", "authorization_allowed",
        "force_block_available", "handoff_required", "requires_reason", "primary", "entitlement_evaluated")},
    **{key: [str] for key in ("visible_profiles", "advisory_reason_codes", "required_params", "required_group_xmlids")},
    "payload": {"method": str, "type": str},
    "advisory_warnings": [{"reason_code": str, "message": str, "suggested_action": str,
                           "reasons": [str], "hints": [str], "force_block_enabled": bool}],
    "presentation": {"tier": str, "semantic": str, "requires_confirmation": bool, "requires_reason": bool,
                     "reason_input": {key: str for key in ("title", "label", "help", "submit_label", "cancel_label")}},
    "presentation_priority": int,
    "action_semantics": {"kind": str, "purpose": str, "executor": str, "origin": str},
    "action_safety": {"classification": str, "requires_confirm": bool, "confirm_message": str, "reason_code": str},
    "refresh_policy": {"on_success": [str], "mode": str, "scope": str},
    # Route query values are data, validated separately as scalar arguments.
    "route": {"name": str, "params": {"model": str, "id": (str, int)}, "query": dict},
}


def _method(value):
    import re
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", value))


def validate_content(content):
    _mapping(content, SLOTS, "root")
    if content.get("schema") != SCHEMA or not isinstance(content.get("authority"), str) or not content["authority"].strip():
        raise ValueError("CONTRACT_CONTENT_AUTHORITY_REQUIRED")
    for slot in ("readiness", "hierarchy", "field_presentation"):
        if slot in content and not isinstance(content[slot], dict):
            raise ValueError("CONTRACT_CONTENT_INVALID:" + slot)
    if "business_actions" in content and not isinstance(content["business_actions"], list):
        raise ValueError("CONTRACT_CONTENT_INVALID:business_actions")
    if "hierarchy" in content:
        _shape(content["hierarchy"], {"facts": [{"key": str, "label": str, "value": (str, int, float, bool, type(None))}]}, "hierarchy")
        if "facts" not in content["hierarchy"]:
            raise ValueError("CONTRACT_CONTENT_INVALID:hierarchy.facts")
    # Input declarations can annotate existing native buttons only. They carry
    # neither action identity nor entitlement and cannot insert a new button.
    inputs = content.get("native_action_inputs", [])
    _shape(inputs, [{"method": str, "presentation": {
        key: ACTION_CONTENT["presentation"][key] for key in ("requires_reason", "reason_input")
    }}], "native_action_inputs")
    seen = set()
    for item in inputs:
        method = item.get("method")
        presentation = item.get("presentation", {})
        if (not _method(method) or method in seen or "requires_reason" not in presentation
                or not presentation.get("reason_input", {}).get("label", "").strip()):
            raise ValueError("CONTRACT_CONTENT_INVALID:native_action_inputs")
        seen.add(method)
    for action in content.get("business_actions", []):
        _shape(action, ACTION_CONTENT, "business_actions")
        if not action.get("key") or type(action.get("allowed")) is not bool or type(action.get("enabled")) is not bool:
            raise ValueError("CONTRACT_CONTENT_INVALID:action.identity_or_entitlement")
        if action.get("enabled") and (
            not action.get("allowed") or action.get("authorization_allowed") is False
            or action.get("business_available") is False or action.get("disabled") is True
        ):
            raise ValueError("CONTRACT_CONTENT_INVALID:action.entitlement")
        if action.get("kind") == "object":
            method = action.get("method")
            if not _method(method) or action.get("intent", "execute_button") != "execute_button":
                raise ValueError("CONTRACT_CONTENT_INVALID:action.method")
            payload = action.get("payload", {})
            if payload and (payload.get("method") != method or payload.get("type") != "object"):
                raise ValueError("CONTRACT_CONTENT_INVALID:action.payload")
        elif action.get("kind") == "open":
            if not str(action.get("url") or "").startswith("/") or str(action.get("url")).startswith("//"):
                raise ValueError("CONTRACT_CONTENT_INVALID:action.url")
        else:
            raise ValueError("CONTRACT_CONTENT_INVALID:action.kind")
        for value in (action.get("route") or {}).get("query", {}).values():
            if type(value) not in (str, int, float, bool, type(None)):
                raise ValueError("CONTRACT_CONTENT_INVALID:action.route.query")
    if "delete_denial" in content:
        denial = _mapping(content["delete_denial"], {"reason_code", "message"}, "delete_denial")
        if any(not isinstance(denial.get(k), str) or not denial[k] for k in ("reason_code", "message")):
            raise ValueError("CONTRACT_CONTENT_INVALID:delete_denial")
    if "readiness" in content:
        notice = _mapping(content["readiness"], {
            "visible", "status", "statusLabel", "state", "message", "nextStep",
            "nextStepAction", "reasonCode", "sourceAuthority",
        }, "readiness")
        _shape(notice, {key: (bool if key == "visible" else str) for key in notice}, "readiness")
        if type(notice.get("visible")) is not bool or not str(notice.get("sourceAuthority") or "").strip() or not str(notice.get("status") or "").strip():
            raise ValueError("CONTRACT_CONTENT_INVALID:readiness")
    if "field_presentation" in content:
        presentation = _mapping(content["field_presentation"], {"semantics", "vocabulary", "attachment_roles"}, "field_presentation")
        for key in ("semantics", "vocabulary", "attachment_roles"):
            if not isinstance(presentation.get(key, {}), dict):
                raise ValueError("CONTRACT_CONTENT_INVALID:field_presentation." + key)
        for key in ("semantics", "attachment_roles"):
            if any(not isinstance(k, str) or not isinstance(v, str) or not v for k, v in presentation.get(key, {}).items()):
                raise ValueError("CONTRACT_CONTENT_INVALID:field_presentation." + key)
        for semantic, vocabulary in presentation.get("vocabulary", {}).items():
            if not isinstance(semantic, str):
                raise ValueError("CONTRACT_CONTENT_INVALID:vocabulary.semantic")
            _shape(vocabulary, VOCABULARY, "vocabulary." + semantic)
            for method in vocabulary.get("actionMethods", {}).values():
                if not _method(method):
                    raise ValueError("CONTRACT_CONTENT_INVALID:vocabulary.actionMethods")


def _apply_field_presentation(contract, presentation):
    from .contract_runtime import semantic_resolver

    semantics = presentation.get("semantics", {})
    vocabulary = presentation.get("vocabulary", {})
    roles = presentation.get("attachment_roles", {})
    for code, semantic in semantics.items():
        if not isinstance(code, str) or not semantic_resolver.is_field_semantic(semantic):
            raise ValueError("CONTRACT_SEMANTIC_UNDECLARED:" + str(semantic))

    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        code = str(value.get("fieldCode") or value.get("name") or value.get("field") or "").strip()
        widget = bool(str(value.get("widgetType") or "").strip())
        descriptor = value.get("fieldDescriptor")
        config = value.get("componentConfig") or {}
        if widget and isinstance(descriptor, dict) and code in roles:
            if (descriptor.get("relation") or config.get("relation")) == "ir.attachment":
                descriptor["attachmentRole"] = roles[code]
        semantic = semantics.get(code)
        if not semantic:
            widget_id = str(value.get("widgetId") or "")
            semantic = next((meaning for name, meaning in semantics.items() if widget_id.startswith("field." + name)), None)
        if semantic:
            if widget:
                descriptor = descriptor if isinstance(descriptor, dict) else {}
                descriptor["semanticType"] = semantic
                descriptor.pop("componentKey", None)
                value["fieldDescriptor"] = descriptor
            value["semanticType"] = semantic
            value.pop("componentKey", None)
            if vocabulary.get(semantic):
                value["componentConfig"] = {**config, **deepcopy(vocabulary[semantic])}
        for key in ("children", "tabs", "pages", "nodes", "items", "widgetList"):
            visit(value.get(key))

    visit((contract.get("layoutContract") or {}).get("containerTree", []))


def requested_content_slots(contract):
    from .unified_page_contract_v2_assembler import _has_visible_submission_readiness_body_field
    return ["readiness"] if _has_visible_submission_readiness_body_field(contract) else []


def apply_contract_content(contract, content):
    """Validate first, then compile into a copy; invalid input cannot partly mutate output."""
    validate_content(content)
    from .unified_page_contract_v2_assembler import (
        _has_visible_submission_readiness_body_field,
        _suppress_notice_owned_body_fields,
    )

    out = deepcopy(contract)
    out.setdefault("layoutContract", {}).pop("componentRegistry", None)
    if "readiness" in content and _has_visible_submission_readiness_body_field(out):
        out.setdefault("noticeContract", {})["submissionReadiness"] = deepcopy(content["readiness"])
        _suppress_notice_owned_body_fields(out)
    if "hierarchy" in content:
        profile = out.setdefault("layoutContract", {}).setdefault("listProfile", {})
        profile.setdefault("collection_presentation", {}).setdefault("config", {})["governance"] = deepcopy(content["hierarchy"])
    if "delete_denial" in content:
        denial = content["delete_denial"]
        policy = out.setdefault("actionContract", {}).setdefault("deletePolicy", {})
        policy.update(allowed=False, delete_mode="none", reason_code=denial["reason_code"],
                      message=denial["message"], denied_reason_code=denial["reason_code"],
                      denied_message=denial["message"])
        capabilities = (out.get("statusContract") or {}).get("globalStatus", {}).get("effectiveRecordCapabilities")
        if isinstance(capabilities, dict):
            capabilities["unlink"] = False
    for slot, key in (("business_actions", "businessActions"),):
        if slot in content:
            out.setdefault("runtimeContract", {})[key] = deepcopy(content[slot])
    if content.get("native_action_inputs"):
        from .unified_page_contract_v2_assembler import (
            _bind_declared_action_input_contract, _declared_action_input_contract, _merge_declared_action_inputs,
        )
        inputs = {item["method"]: item for item in content["native_action_inputs"]}
        for rule in (out.get("actionContract") or {}).get("actionRuleList", []):
            button = rule.get("button") or {}
            declaration = inputs.get(button.get("name"))
            if declaration and button.get("type") == "object" and rule.get("executionScope") == "record":
                _bind_declared_action_input_contract(rule, _merge_declared_action_inputs(
                    _declared_action_input_contract(rule), _declared_action_input_contract(declaration),
                ))
    if "field_presentation" in content:
        _apply_field_presentation(out, content["field_presentation"])
    return out
