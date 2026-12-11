"""Project and validate registered, versioned collection field actions."""

from .record_write_version import TOKEN_FIELD, record_version_policy, supports_record_version

FIELD_ACTION_PARAM = "field_action"


def mutation_policy(env, model, operation):
    from ..utils.extension_hooks import call_extension_hook_first
    from ..utils.reason_codes import REASON_OK

    policy = call_extension_hook_first(
        env, "smart_core_api_data_mutation_policy", env, model, operation,
    )
    if isinstance(policy, dict):
        return policy
    return {"allowed": True, "reason_code": REASON_OK, "source": "smart_core_default"}


def supports_field_action(model, field):
    from ..utils.contract_governance_registry import _LEGACY_FIELD_PRESENTATION_REGISTRY

    profile = _LEGACY_FIELD_PRESENTATION_REGISTRY.get((model._name, field), {})
    if profile.get("mutation") != {
        "type": "field_toggle",
        "operation": "record_write",
        "field": field,
        "value_type": "boolean",
    }:
        return False
    if not supports_record_version(model) or not all(
        model.check_access_rights(mode, raise_exception=False) for mode in ("read", "write")
    ):
        return False
    descriptor = model.fields_get([field], ["type", "readonly"]).get(field, {})
    return descriptor.get("type") == "boolean" and descriptor.get("readonly") is False


def collection_field_actions(env, model_name, columns):
    if env is None or not columns or model_name not in env:
        return {}
    if mutation_policy(env, model_name, "write").get("allowed") is False:
        return {}
    model = env[model_name]
    return {
        field: {
            "type": "field_toggle",
            "field": field,
            "value_type": "boolean",
            "read": {
                "intent": "api.data",
                "operation": "read",
                "fields": ["id", field, TOKEN_FIELD],
                "records_field": "records",
            },
            "action_param": FIELD_ACTION_PARAM,
            "return_fields": [field],
            "version_policy": record_version_policy(),
        }
        for field in columns if supports_field_action(model, field)
    }
