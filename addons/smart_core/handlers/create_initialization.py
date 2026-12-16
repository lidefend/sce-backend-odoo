"""Request-local composition of a native create form and its first onchange."""

import os
import time
from copy import deepcopy

from odoo.exceptions import AccessError

from ..core.http_result_policy import normalize_result_shape, result_http_status


def create_initialization_scene_allowed(scene_key: str) -> bool:
    allowed = os.environ.get("SC_CREATE_INITIALIZATION_SCENE", "").strip()
    return bool(allowed and scene_key == allowed)


def _same_tenant(actor, env):
    return (
        env.cr is actor.cr and env.uid == actor.uid and env.su == actor.su
        and env.company.id == actor.company.id and env.companies.ids == actor.companies.ids
    )


class _CreateFormAuthority:
    def __init__(self, actor, form, authorization, request_context):
        envelope = form["sceneEnvelope"]
        target = envelope["nativeTarget"]
        self.actor = actor
        self.request_context = deepcopy(dict(request_context))
        self.effective_context = deepcopy(dict(actor.context))
        self.identity = {
            "scene_key": envelope["identity"]["key"],
            "action_id": target["actionId"],
            "menu_id": target["menuId"],
            "model": form["pageInfo"]["model"],
            "view_id": form["dataContract"]["dataMeta"]["sourceContext"]["formViewId"],
        }
        self.authorization = authorization

    def take(self, record, request):
        env = record.env
        if (
            self.authorization is None or record or record._name != self.identity["model"]
            or not _same_tenant(self.actor, env)
            or dict(env.context) != self.effective_context or request.get("context") != self.request_context
            or any(request.get(key) != value for key, value in self.identity.items())
        ):
            raise AccessError("CREATE_INITIALIZATION_AUTHORITY_MISMATCH")
        authority = self.authorization
        self.authorization = None
        return authority


def initialize_created_form(parent, actor, form, source, scene_params, derive_input):
    """Compose declared defaults through the authorized API-data boundary."""
    model = form["pageInfo"]["model"]
    create_trace = getattr(parent, "_perf06_create_trace", None)

    def read_defaults(params):
        if params.get("model") != model or params.get("op") != "default_get":
            raise AccessError("CREATE_INITIALIZATION_DEFAULT_SCOPE_INVALID")
        defaults_started_at = time.monotonic() if create_trace is not None else 0
        result = normalize_result_shape(parent.execute_intent(
            "api.data", payload={"params": params}, context=actor.context,
        ))
        if create_trace is not None:
            create_trace["declared_defaults"] = (time.monotonic() - defaults_started_at) * 1000
        data = result.get("data")
        if (
            result.get("ok") is not True or result_http_status(result) != 200
            or not isinstance(data, dict) or not isinstance(data.get("record"), dict)
        ):
            raise AccessError("CREATE_INITIALIZATION_DEFAULTS_UNAVAILABLE")
        return {"record": data["record"], "fields": (result.get("meta") or {}).get("fields") or []}

    derive_started_at = time.monotonic() if create_trace is not None else 0
    draft = derive_input(actor, form, source, scene_params, read_defaults=read_defaults)
    if create_trace is not None:
        create_trace["derive_inputs"] = (
            (time.monotonic() - derive_started_at) * 1000 - create_trace.get("declared_defaults", 0)
        )
    return complete_create_initialization(parent, actor, form, source, draft["values"], draft["onchange_params"])


def complete_create_initialization(parent, actor, form, source, values, onchange_params):
    """Apply the ordinary onchange handler once with server-produced input.

    This helper is internal to Contract V2. Neither its authority carrier nor
    onchange parameters are accepted as values supplied by a create client.
    """
    from ..security.credential_service import assert_principal_scope
    from ..security.intent_permission import check_intent_target_permission
    from .api_onchange import ApiOnchangeHandler
    from .ui_contract_v2 import UiContractV2Handler

    page = form.get("pageInfo") or {}
    envelope = form.get("sceneEnvelope") or {}
    admitted_model = page.get("model")
    if (
        actor.su or (envelope.get("admission") or {}).get("mode") != "scene"
        or page.get("viewType") != "form" or not admitted_model
        or onchange_params.get("model") != admitted_model
        or any(onchange_params.get(key) for key in ("id", "res_id", "record_id"))
        or any(key in onchange_params for key in ("child_initialization", "child_onchange", "feedback_evaluation"))
    ):
        raise AccessError("CREATE_INITIALIZATION_SCOPE_INVALID")

    view_id = form["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
    if not view_id or onchange_params.get("view_id") != view_id:
        raise AccessError("CREATE_INITIALIZATION_VIEW_MISMATCH")
    params = {**onchange_params, "include_v2_patch": True}
    if not params.get("changed_fields"):
        # The current consumer does not invoke native onchange with no changed
        # fields. Use the existing empty-patch response, including its shape.
        params.update(values={}, changed_fields=[])
    principal = getattr(parent, "_execution_principal", None)
    create_trace = getattr(parent, "_perf06_create_trace", None)
    with actor.cr.savepoint():
        authority_started_at = time.monotonic() if create_trace is not None else 0
        if principal:
            assert_principal_scope(principal, intent_name=ApiOnchangeHandler.INTENT_TYPE, params=params, env=actor)
        check_intent_target_permission(actor, ApiOnchangeHandler.INTENT_TYPE, params)
        handler = ApiOnchangeHandler(actor, request=parent.request)
        handler._execution_principal = principal
        payload = {"params": params}
        request_context = handler._request_context(handler._collect_params(payload))
        record = actor[admitted_model].with_context(request_context)
        if not _same_tenant(actor, record.env):
            raise AccessError("CREATE_INITIALIZATION_COMPANY_SCOPE_MISMATCH")

        capture = UiContractV2Handler(record.env)
        capture._onchange_authorization_request = (record, view_id)
        capture._capture_onchange_authorization(form, source)
        authority = capture._onchange_authorization_result
        if authority is None or not authority[2]:
            raise AccessError("CREATE_INITIALIZATION_FORM_AUTHORITY_UNAVAILABLE")
        handler._create_initialization_authority = _CreateFormAuthority(
            record.env, form, authority, request_context,
        )
        if create_trace is not None:
            create_trace["initial_authority"] = (time.monotonic() - authority_started_at) * 1000
            handler._perf06_create_trace = create_trace
        result = handler.run(payload=payload)
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise AccessError("CREATE_INITIALIZATION_ONCHANGE_REJECTED")
        patch = result.get("unified_page_patch_v2")
        status = patch.get("statusPatch") if isinstance(patch, dict) else None
        if not isinstance(status, dict) or not isinstance(status.get("widgetStatus"), list):
            raise AccessError("CREATE_INITIALIZATION_ONCHANGE_INCOMPLETE")
    return {
        "status": "complete",
        "values": values,
        "changedFields": params.get("changed_fields") or [],
        "onchange": result,
    }
