"""Installed-handler execution policy, independent of names and replay policy.

The access mode applies to the request's business subject. A mutation can affect
another owned record (for example an attachment), so it is a separate fact.
Native ACLs and record rules remain mandatory at the actual mutation site.
"""
from typing import Any, Dict


# Closed platform mechanisms, not an intent-name classification table.
_POLICY_FACTS = {
    "read": ("read", False),
    "create": ("create", True),
    "write": ("write", True),
    "unlink": ("unlink", True),
    "read_subject_mutation": ("read", True),
}
EXECUTION_POLICIES = frozenset(_POLICY_FACTS)
WRITE_MODES = frozenset({"create", "write", "unlink"})


class ExecutionPolicyDeclarationError(RuntimeError):
    code = "EXECUTION_POLICY_INVALID"


class ExecutionPolicyParameterError(ValueError):
    code = "INVALID_OPERATION"
    http_status = 400


class UnknownIntentPolicyError(ValueError):
    code = "INTENT_NOT_FOUND"
    http_status = 404


def nested_params(params: Dict[str, Any] | None) -> Dict[str, Any]:
    root = params if isinstance(params, dict) else {}
    nested = root.get("params")
    if isinstance(nested, dict):
        return nested
    payload = root.get("payload")
    return payload if isinstance(payload, dict) else root


def declared_execution_policies(handler_cls: type) -> tuple[str, ...]:
    # A new concrete intent cannot inherit another intent's operation by accident.
    policies = handler_cls.__dict__.get("EXECUTION_POLICIES")
    if (not isinstance(policies, tuple) or not policies
            or any(not isinstance(item, str) or item not in EXECUTION_POLICIES for item in policies)
            or len(set(policies)) != len(policies)):
        raise ExecutionPolicyDeclarationError(
            "%s must explicitly declare a nonempty closed EXECUTION_POLICIES tuple" % handler_cls.__name__)
    if len(policies) > 1 and (
            "execution_policy_for" not in handler_cls.__dict__
            or not callable(getattr(handler_cls, "execution_policy_for", None))):
        raise ExecutionPolicyDeclarationError(
            "%s must own its dynamic execution_policy_for resolver" % handler_cls.__name__)
    return policies


def handler_can_mutate(handler_cls: type) -> bool:
    """Possible effects come from the same closed facts as per-call admission."""
    return any(_POLICY_FACTS[policy][1] for policy in declared_execution_policies(handler_cls))


def policy_for_handler(handler_cls: type, params=None) -> dict:
    policies = declared_execution_policies(handler_cls)
    selected = policies[0] if len(policies) == 1 else handler_cls.execution_policy_for(
        params if isinstance(params, dict) else {})
    if selected not in policies:
        raise ExecutionPolicyDeclarationError(
            "%s selected an undeclared execution policy: %r" % (handler_cls.__name__, selected))
    access_mode, mutates = _POLICY_FACTS[selected]
    return {"policy": selected, "model_access": access_mode, "mutates": mutates}


def policy_for_intent(intent_name: str, params=None, *, env=None, handler_cls=None) -> dict:
    if handler_cls is None:
        if env is None:
            raise ExecutionPolicyDeclarationError("execution policy requires the installed registry or selected handler")
        from .extension_loader import handlers_for_env
        registry = handlers_for_env(env)
        name = str(intent_name or "").strip()
        handler_cls = registry.get(name) or registry.get(name.lower())
        if handler_cls is None:
            raise UnknownIntentPolicyError("Unknown intent: %s" % name)
    return policy_for_handler(handler_cls, params)


def normalize_intent_operation(intent_name: str, params=None, *, env=None, handler_cls=None) -> str:
    return policy_for_intent(intent_name, params, env=env, handler_cls=handler_cls)["policy"]


def access_mode_for_operation(operation: str) -> str:
    """Normalize explicit native operations; never classify an intent name."""
    op = str(operation or "").strip().lower()
    if op in {"create", "new", "import"}:
        return "create"
    if op in {"write", "update", "set", "archive", "activate", "assign", "unarchive",
              "batch", "batch.write", "batch.update"}:
        return "write"
    if op in {"unlink", "delete", "remove", "batch.unlink", "batch.delete"}:
        return "unlink"
    if op in {"read", "list", "default_get", "defaults", "count", "search_count", "export_csv", "onchange"}:
        return "read"
    raise ExecutionPolicyParameterError("Unsupported native operation: %s" % op)


def access_mode_for_intent(intent_name: str, params=None, *, env=None, handler_cls=None) -> str:
    return policy_for_intent(intent_name, params, env=env, handler_cls=handler_cls)["model_access"]


def is_write_intent(intent_name: str, params=None, *, env=None, handler_cls=None) -> bool:
    return policy_for_intent(intent_name, params, env=env, handler_cls=handler_cls)["mutates"]


def preview_write_error(intent_name, params=None, context=None, *, env=None, handler_cls=None):
    params = params if isinstance(params, dict) else {}
    contexts = [params, params.get("context"), context]
    preview = any(isinstance(item, dict) and (item.get("business_config_preview_token") or item.get("preview_token")) for item in contexts)
    if preview and is_write_intent(intent_name, params, env=env, handler_cls=handler_cls):
        return {"ok": False, "error": {"code": "CONFIG_PREVIEW_READ_ONLY", "reason_code": "CONFIG_PREVIEW_READ_ONLY", "message": "未发布配置预览不允许业务写入，请返回正式业务页面办理。"}}
    return None
