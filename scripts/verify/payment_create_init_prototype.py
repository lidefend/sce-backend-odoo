"""Run a request-local create/onchange comparison in a disposable Odoo fixture.

The caller supplies the private parameters of an observed first browser
onchange. This research harness has no intent registration or wire contract.
"""

from copy import deepcopy
import json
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


def compare_payment_initialization(actor, scene_params, first_browser_params, browser_defaults, browser_default_record):
    from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
    from odoo.addons.smart_core.handlers import ui_contract_v2

    from odoo.addons.smart_core.core.create_initial_input import derive_initial_input

    return compare_handlers(
        ui_contract_v2, ApiOnchangeHandler, actor, scene_params, first_browser_params,
        build_input=derive_initial_input, browser_defaults=browser_defaults, browser_default_record=browser_default_record,
    )


def compare_handlers(ui, onchange_class, actor, scene_params, first_browser_params, *, build_input=None, browser_defaults=None, browser_default_record=None):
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
        candidate_params = json.loads(json.dumps(derived["onchange_params"], default=str))
        input_differences = different_paths(first_browser_params, candidate_params)
        observed_defaults = {key: browser_defaults.get(key) for key in ("model", "fields", "context")}
        observed_defaults["record"] = browser_default_record
        derived_defaults = {key: derived["default_reads"][key] for key in observed_defaults}
        default_differences = different_paths(observed_defaults, json.loads(json.dumps(derived_defaults, default=str)))

    requests = []
    contract_handler = ui.UiContractV2Handler
    original_authorization = contract_handler.project_onchange_authorization

    def reference(owner, params, record):
        requests.append(deepcopy(params))
        return original_authorization(owner, params, record)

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
    return {
        "result": "PASS" if reused == 1 and not differences and not input_differences and not default_differences else "FAIL",
        "input_difference_paths": input_differences,
        "default_difference_paths": default_differences,
        "reference_contract_authorization_calls": len(requests),
        "reused_request_local_authorities": reused,
        "different_paths": differences,
    }
