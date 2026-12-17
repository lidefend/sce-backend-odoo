"""Deliver the first native onchange of an authorized create Scene."""

import os
import time

from odoo.exceptions import AccessError
from odoo.tools.safe_eval import safe_eval

from ..core.native_onchange_spec import build_native_onchange_spec, normalize_native_onchange_values
from ..core.project_context import record_in_business_scope
from ..core.request_params import parse_positive_int
from ..security.credential_service import assert_principal_scope
from ..security.intent_authorization import authorize_handler
from ..security.intent_permission import check_intent_target_permission
from .api_onchange import ApiOnchangeHandler
from .ui_contract_v2_authority import resolve_form_write_fields


def create_initialization_scene_allowed(scene_key):
    return bool(scene_key and scene_key == os.environ.get("SC_CREATE_INITIALIZATION_SCENE", "").strip())


def verified_create_relation_defaults(model, requested, names):
    """Only native relation identifiers may arrive as per-navigation defaults."""
    defaults = {}
    for key, value in requested.items():
        name = key.removeprefix("default_")
        if key == name or name not in names or model._fields[name].type != "many2one" or value is False:
            continue
        identity, invalid = parse_positive_int(value)
        if invalid or not identity:
            raise AccessError("CREATE_INITIALIZATION_RELATION_INVALID")
        target = model.env[model._fields[name].comodel_name]
        target.check_access_rights("read")
        relation = target.browse(identity).exists()
        if not relation or not record_in_business_scope(target, identity, context=model.env.context)[0]:
            raise AccessError("CREATE_INITIALIZATION_RELATION_UNAVAILABLE")
        relation.check_access_rule("read")
        defaults[key] = identity
    return defaults


def initialize_created_form(actor, form, route_defaults, *, principal=None, stages_ms=None):
    envelope = form["sceneEnvelope"]
    target = envelope["nativeTarget"]
    page = form["pageInfo"]
    if actor.su or envelope["admission"]["mode"] != "scene" or page["viewType"] != "form":
        raise AccessError("CREATE_INITIALIZATION_SCOPE_INVALID")
    name = page["model"]
    context = {key: value for key, value in actor.context.items() if not key.startswith("default_")}
    model = actor[name].with_context(context)
    view_id = form["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
    writable = resolve_form_write_fields(model, view_id, form)
    if not view_id or not writable:
        raise AccessError("CREATE_INITIALIZATION_FORM_AUTHORITY_UNAVAILABLE")
    operation = {"model": name, "action_id": target["actionId"], "menu_id": target["menuId"],
                 "scene_key": envelope["identity"]["key"], "view_id": view_id}
    if principal:
        assert_principal_scope(principal, intent_name=ApiOnchangeHandler.INTENT_TYPE, params=operation, env=model.env)
    authorize_handler(model.env, ApiOnchangeHandler)
    check_intent_target_permission(model.env, ApiOnchangeHandler.INTENT_TYPE, operation)

    action = model.env["ir.actions.act_window"].browse(target["actionId"]).exists()
    if not action or action.res_model != name:
        raise AccessError("CREATE_INITIALIZATION_ACTION_MISMATCH")
    action_context = safe_eval(action.context or "{}", {
        "uid": actor.uid, "context": context, "active_model": name, "active_id": False, "active_ids": [],
    })
    if not isinstance(action_context, dict):
        raise AccessError("CREATE_INITIALIZATION_ACTION_CONTEXT_INVALID")
    # Defaults from the published native Action are authoritative, including
    # hidden business-direction fields. Explicit relation hints may override
    # their corresponding Action defaults after native scope checks.
    action_defaults = {
        key: value for key, value in action_context.items()
        if isinstance(key, str) and key.startswith("default_")
    }
    fields_spec, _, effective_view = build_native_onchange_spec(model, view_id, include_view_id=True)
    if effective_view != view_id:
        raise AccessError("CREATE_INITIALIZATION_VIEW_MISMATCH")
    relation_defaults = verified_create_relation_defaults(model, route_defaults, fields_spec.keys() & writable)
    model = model.with_context(**{**action_defaults, **relation_defaults})
    native_started_at = time.monotonic()
    result = model.onchange({}, [], fields_spec)
    if stages_ms is not None:
        stages_ms["create_initialization_native_onchange"] = int((time.monotonic() - native_started_at) * 1000)
    adapter = ApiOnchangeHandler(model.env)
    if not adapter._valid_native_result(result) or not isinstance(result.get("value"), dict):
        raise AccessError("CREATE_INITIALIZATION_ONCHANGE_INVALID")
    values = normalize_native_onchange_values(model, result.get("value") or {})
    modifiers = adapter._normalize_modifiers_patch(model, result.get("modifiers_patch"))
    for field, domain in adapter._normalize_domain_patch(model, result.get("domain")).items():
        modifiers.setdefault(field, {})["domain"] = domain
    line_patches = adapter._normalize_line_patches(model, result.get("line_patches"))
    response = adapter._with_v2_patch_if_requested({
        "ok": True,
        "data": {
            "schema_version": "v1", "patch": {}, "modifiers_patch": modifiers,
            "line_patches": line_patches, "warnings": adapter._normalize_warning_list(result.get("warning")),
            "applied_fields": [],
        },
    }, {"include_v2_patch": True})
    return {"status": "complete", "values": values, "changedFields": [], "onchange": response}
