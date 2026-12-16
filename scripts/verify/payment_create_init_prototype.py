"""Run a request-local create/onchange comparison in a disposable Odoo fixture.

The caller supplies the private parameters of an observed first browser
onchange. This research harness has no intent registration or wire contract.
"""

from copy import deepcopy
import json
import sys
from unittest.mock import patch


def different_paths(left, right, path=()):
    if type(left) is not type(right):
        return [path]
    if isinstance(left, dict):
        result = []
        for key in sorted(left.keys() | right.keys()):
            child = (*path, key)
            if key not in left or key not in right:
                result.append(child)
            else:
                result.extend(different_paths(left[key], right[key], child))
        return result
    if isinstance(left, list):
        if len(left) != len(right):
            return [path]
        return [difference for index, (old, new) in enumerate(zip(left, right))
                for difference in different_paths(old, new, (*path, index))]
    return [] if left == right else [path]


def browser_json(value):
    """Preserve the JSON wire types after the browser parses and serializes numbers."""
    def normalize(item):
        if isinstance(item, dict):
            return {key: normalize(value) for key, value in item.items()}
        if isinstance(item, list):
            return [normalize(value) for value in item]
        if type(item) is float and item.is_integer():
            return int(item)
        return item
    return normalize(json.loads(json.dumps(value, default=str)))


def compare_payment_initialization(actor, scene_params, first_browser_params, browser_defaults, browser_default_record, browser_response):
    from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
    from odoo.addons.smart_core.handlers import ui_contract_v2

    from odoo.addons.smart_core.core.create_initial_input import derive_initial_input

    default_calls = []
    model_class = type(actor["payment.request"])
    original_default_get = model_class.default_get
    known_callers = {
        "_create_defaults_fingerprint": "cache_fingerprint",
        "_inject_create_defaults": "delivered_main_data",
        "_op_default_get": "declared_default_source",
        "derive_initial_input": "declared_default_source",
        "_execute_native_onchange": "onchange_completion",
    }

    def observe_default_get(recordset, fields):
        caller = sys._getframe(1)
        origin = "other"
        while caller is not None:
            name = caller.f_code.co_name
            if name in known_callers:
                origin = known_callers[name]
                break
            if caller.f_globals.get("__name__", "").endswith(".api_onchange"):
                origin = "onchange_completion"
                break
            caller = caller.f_back
        result = original_default_get(recordset, fields)
        default_calls.append({
            "source": origin,
            "model": recordset._name,
            "fields": list(fields),
            "effective_context_types": {
                key: type(value).__name__ for key, value in recordset.env.context.items()
            },
            "returned_types": {
                name: type(value).__name__ for name, value in result.items()
            },
        })
        return result

    with patch.object(model_class, "default_get", observe_default_get):
        report = compare_handlers(
            ui_contract_v2, ApiOnchangeHandler, actor, scene_params, first_browser_params,
            build_input=derive_initial_input, browser_defaults=browser_defaults, browser_default_record=browser_default_record,
            browser_response=browser_response,
        )
    report["native_default_calls"] = default_calls
    return report


def compare_handlers(ui, onchange_class, actor, scene_params, first_browser_params, *, build_input=None,
                     browser_defaults=None, browser_default_record=None, browser_response=None):
    """Exercise existing handlers and return only parity paths and call counts."""
    if not (
        scene_params.get("source_type") == "scene_contract"
        and scene_params.get("render_profile") == "create"
        and scene_params.get("view_type") in (None, "form")
        and scene_params.get("scene_key")
        and first_browser_params.get("model") == "payment.request"
        and not getattr(actor, "su", False)
        and first_browser_params.get("include_v2_patch") is True
        and first_browser_params.get("changed_fields")
        and not any(first_browser_params.get(key) for key in ("id", "res_id", "record_id"))
    ):
        raise ValueError("expected a published payment create Scene and its first onchange")

    runtime_sources = []
    original_seal = ui._authority.seal_runtime_contract
    create = ui.UiContractV2Handler(actor)

    def observe_seal(owner, contract, source, *args, **kwargs):
        if owner is create:
            runtime_sources.append(deepcopy(source))
        return original_seal(owner, contract, source, *args, **kwargs)

    with patch.object(ui._authority, "seal_runtime_contract", observe_seal):
        created = create.handle({"params": deepcopy(scene_params)})
    if not created.ok or len(runtime_sources) != 1 or not isinstance(created.data, dict):
        return {"result": "UNEXERCISED", "reason": "CREATE_DELIVERY_AUTHORITY_UNAVAILABLE"}
    form = created.data
    page = form.get("pageInfo") or {}
    envelope = form.get("sceneEnvelope") or {}
    target = envelope.get("nativeTarget") or {}
    context = ((form.get("dataContract") or {}).get("dataMeta") or {}).get("sourceContext") or {}
    if (
        page.get("viewType") != "form"
        or page.get("model") != first_browser_params["model"]
        or (envelope.get("admission") or {}).get("mode") != "scene"
        or (envelope.get("identity") or {}).get("key") != scene_params["scene_key"]
        or context.get("formViewId") != first_browser_params.get("view_id")
        or not target.get("actionId") or not target.get("menuId")
    ):
        return {"result": "UNEXERCISED", "reason": "CREATE_VIEW_OR_SCENE_IDENTITY_MISMATCH"}

    candidate_params = first_browser_params
    input_differences = []
    default_differences = []
    if build_input is not None:
        derived = build_input(actor, form, runtime_sources[0], scene_params)
        candidate_params = browser_json(derived["onchange_params"])
        input_differences = different_paths(first_browser_params, candidate_params)
        observed_defaults = {key: browser_defaults.get(key) for key in ("op", "model", "fields", "context")}
        observed_defaults["record"] = browser_default_record
        derived_defaults = {key: derived["default_reads"][key] for key in observed_defaults}
        default_differences = different_paths(observed_defaults, browser_json(derived_defaults))

    requests = []
    authority_results = []
    contract_handler = ui.UiContractV2Handler
    original_authorization = contract_handler.project_onchange_authorization

    def reference(owner, params, record):
        requests.append(deepcopy(params))
        result = original_authorization(owner, params, record)
        authority_results.append(result)
        return result

    with patch.object(contract_handler, "project_onchange_authorization", reference):
        old = onchange_class(actor).handle({"params": deepcopy(first_browser_params)})
    if not old.get("ok") or len(requests) != 1:
        return {"result": "UNEXERCISED", "reason": "REFERENCE_AUTHORITY_NOT_EXERCISED"}

    reused = 0

    def reuse(owner, params, record):
        nonlocal reused
        from odoo.exceptions import AccessError

        if (
            reused or record or record._name != first_browser_params["model"]
            or owner.env.cr is not actor.cr or owner.env.uid != actor.uid
            or owner.env.su != actor.su or owner.env.company.id != actor.company.id
            or owner.env.companies.ids != actor.companies.ids
            or different_paths(requests[0], params)
            or params.get("scene_key") != scene_params["scene_key"]
            or params.get("action_id") != target["actionId"]
            or params.get("menu_id") != target["menuId"]
        ):
            raise AccessError("CREATE_AUTHORITY_REUSE_SCOPE_MISMATCH")
        owner._onchange_authorization_request = (record, params["view_id"])
        try:
            owner._capture_onchange_authorization(deepcopy(form), deepcopy(runtime_sources[0]))
            authority = owner._onchange_authorization_result
            if authority is None:
                raise AccessError("CREATE_AUTHORITY_REUSE_UNAVAILABLE")
            authority_results.append(authority)
            reused += 1
            return authority
        finally:
            owner._onchange_authorization_request = None
            owner._onchange_authorization_result = None

    with patch.object(contract_handler, "project_onchange_authorization", reuse):
        new = onchange_class(actor).handle({"params": deepcopy(candidate_params)})

    def semantics(response):
        patch = response.get("unified_page_patch_v2") or {}
        return {**{key: response.get(key) for key in ("ok", "error", "data")},
                "v2_patch": {key: value for key, value in patch.items() if key != "meta"}}

    differences = different_paths(semantics(old), semantics(new))
    browser_differences = [] if browser_response is None else different_paths(
        semantics(browser_response), browser_json(semantics(old)),
    )
    def authority_semantics(result):
        contract, _, write_fields = result
        return {
            "global": (contract.get("statusContract") or {}).get("globalStatus"),
            "create_save": [
                {key: rule.get(key) for key in ("allowed", "disabled", "actionSemantics")}
                for rule in (contract.get("actionContract") or {}).get("actionRuleList") or []
                if rule.get("actionId") == "form.save"
            ],
            "model_write_fields": sorted(write_fields),
        }

    authority_differences = [] if reused != 1 else different_paths(
        authority_semantics(authority_results[0]), authority_semantics(authority_results[1]),
    )
    return {
        "result": "PASS" if reused == 1 and not any((
            differences, input_differences, default_differences, browser_differences, authority_differences,
        )) else "FAIL",
        "input_difference_paths": input_differences,
        "default_difference_paths": default_differences,
        "browser_output_difference_paths": browser_differences,
        "authority_difference_paths": authority_differences,
        "reference_contract_authorization_calls": len(requests),
        "reused_request_local_authorities": reused,
        "different_paths": differences,
    }
