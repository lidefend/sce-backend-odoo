# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
import re
from copy import deepcopy
from typing import Any, Callable

from ..core.contract_lifecycle import seal_unified_page_contract, verify_unified_page_contract_integrity
from ..core import contract_slo_persistence as _slo_store
from ..core.contract_slo_telemetry import build_observation, emit_observation_line
from ..core.unified_page_contract_v2_delivery_requirements import (
    validate_contract_v2_delivery_requirements,
)
from ..core.view_orchestration_contract import resolve_published_version_ref
from ..delivery.scene_shell_compiler import (
    SCENE_ENVELOPE_SCHEMA_VERSION,
    SCENE_ORGANIZATION_ATOMIC,
    SCENE_ORGANIZATION_COMPOSITE,
    native_delegate_scene_key,
    scene_composition_fingerprint,
    scene_declaration_key,
    scene_declaration_organization,
    scene_definition_fingerprint,
    scene_provider_refs,
)

_logger = logging.getLogger(__name__)

REASON_ACTION_GROUP_ACCESS_DENIED = "ACTION_GROUP_ACCESS_DENIED"
REASON_SCENE_ACTION_BINDING_INVALID = "SCENE_ACTION_BINDING_INVALID"
REASON_SCENE_ADMISSION_REQUIRED = "SCENE_ADMISSION_REQUIRED"
REASON_SCENE_ADMISSION_INVALID = "SCENE_ADMISSION_INVALID"
REASON_SCENE_ENVELOPE_EXEMPT = "TECHNICAL_MODEL_PROJECTION_EXEMPT"
REASON_SCENE_TARGET_INVALID = "SCENE_NATIVE_TARGET_INVALID"
REASON_SCENE_RECORD_CONTEXT_INVALID = "SCENE_RECORD_CONTEXT_INVALID"


def resolve_form_write_fields(record, view_id, form_facts):
    """Resolve current create or write authority for the requested native form."""
    from odoo.exceptions import AccessError

    data = form_facts.get("dataContract") or {}
    context = (data.get("dataMeta") or {}).get("sourceContext") or {}
    page = form_facts.get("pageInfo") or {}
    status = (form_facts.get("statusContract") or {}).get("globalStatus") or {}
    if (
        page.get("model") != record._name or page.get("viewType") != "form"
        or context.get("formViewId") != view_id or status.get("pageVisible") is not True
    ):
        return None
    operation = "write" if record else "create"
    write_fields = set()
    can_save = any(
        rule.get("actionId") == "form.save"
        and (rule.get("actionSemantics") or {}).get("operation") == operation
        and rule.get("allowed") is True and rule.get("disabled") is not True
        for rule in (form_facts.get("actionContract") or {}).get("actionRuleList") or []
    )
    if can_save and status.get("pageAuth") in {"edit", "admin"}:
        try:
            record.check_access_rights(operation)
            if record:
                record.check_access_rule("write")
            write_fields = {
                name for name in record.check_field_access_rights("write", None)
                if name != "id" and not record._fields[name].readonly
            }
        except AccessError:
            pass
    return write_fields


def apply_form_record_save_authority(contract, record):
    """Apply the model's record-specific form constraint without changing button authority."""
    if not record or (contract.get("pageInfo") or {}).get("viewType") != "form":
        return
    can_save = getattr(record, "_sc_can_save_form", None)
    if not callable(can_save) or can_save() is not False:
        return
    status = contract["statusContract"]["globalStatus"]
    status.setdefault("effectiveRecordCapabilities", {})["write"] = False
    status["effectiveRenderProfile"] = "readonly"
    if status.get("pageAuth") in {"edit", "admin"}:
        status["pageAuth"] = "read"


def project_action_group_entitlements(env, source_contract: dict[str, Any], logger) -> None:
    """Resolve backend group constraints into final client-safe button status."""
    policies = source_contract.get("action_policies")
    if not isinstance(policies, dict):
        return
    user = getattr(env, "user", None)
    for action_key, raw_policy in policies.items():
        if not isinstance(raw_policy, dict):
            continue
        enabled_when = raw_policy.get("enabled_when")
        if not isinstance(enabled_when, dict):
            continue
        required_groups = [
            str(item or "").strip()
            for item in (enabled_when.get("required_groups") or [])
            if str(item or "").strip()
        ]
        if not required_groups:
            continue
        allowed = False
        if user is not None:
            try:
                allowed = any(bool(user.has_group(xmlid)) for xmlid in required_groups)
            except Exception:
                logger.warning(
                    "ui.contract.v2 group entitlement projection failed action=%s",
                    action_key,
                    exc_info=True,
                )
        projected_when = dict(enabled_when)
        projected_when.pop("required_groups", None)
        raw_policy["enabled_when"] = projected_when
        raw_policy["entitlement_evaluated"] = True
        raw_policy["enabled"] = bool(raw_policy.get("enabled", True)) and allowed
        if not allowed:
            raw_policy["reason_code"] = REASON_ACTION_GROUP_ACCESS_DENIED
            raw_policy["disabled_reason"] = str(
                raw_policy.get("disabled_reason") or "当前账号无权执行此操作"
            )


def _xmlid_record_id(env, xmlid: str) -> int:
    value = str(xmlid or "").strip()
    if not value or env is None:
        return 0
    try:
        return _positive_int(getattr(env.ref(value), "id", 0))
    except Exception:
        return 0


def _scene_target_action_id(scene: dict[str, Any], env=None) -> int:
    target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
    candidates = [target]
    entry_target = target.get("entry_target") if isinstance(target.get("entry_target"), dict) else {}
    candidates.extend(
        row
        for row in (
            entry_target,
            entry_target.get("compatibility_refs"),
            entry_target.get("record_entry"),
            entry_target.get("list_entry"),
        )
        if isinstance(row, dict)
    )
    for row in candidates:
        try:
            action_id = int(row.get("action_id") or 0)
        except (TypeError, ValueError):
            action_id = 0
        if action_id > 0:
            return action_id
    action_xmlid = str(target.get("action_xmlid") or target.get("actionXmlId") or "").strip()
    if action_xmlid:
        return _xmlid_record_id(env, action_xmlid)
    return 0


def _scene_target_menu_id(scene: dict[str, Any], env=None) -> int:
    target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
    menu_id = _positive_int(target.get("menu_id") or target.get("menuId"))
    if menu_id:
        return menu_id
    return _xmlid_record_id(
        env,
        str(target.get("menu_xmlid") or target.get("menuXmlId") or ""),
    )


def _positive_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _external_id(env, model_name: str, record_id: int) -> str:
    if record_id <= 0:
        return ""
    try:
        record = env[model_name].sudo().browse(record_id).exists()
        if not record:
            return ""
        return str(record.get_external_id().get(record_id) or "").strip()
    except Exception:
        return ""


def native_relation_scene_key(env, action_id, menu_id):
    return native_delegate_scene_key(
        menu_id=menu_id, action_id=action_id,
        menu_xmlid=_external_id(env, "ir.ui.menu", menu_id),
        action_xmlid=_external_id(env, "ir.actions.act_window", action_id),
    )



def resolve_form_operation_entry(env, context):
    """Resolve the native route named by the established form context."""
    from ..core.request_params import parse_positive_int

    entry = {
        key: context[context_key]
        for key, context_key in (("action_id", "active_action_id"), ("menu_id", "active_menu_id"))
        if context.get(context_key)
    }
    action_id, _ = parse_positive_int(entry.get("action_id"), allow_empty=True)
    if action_id:
        menu_id, _ = parse_positive_int(entry.get("menu_id"), allow_empty=True)
        entry["scene_key"] = native_relation_scene_key(env, action_id, menu_id or 0)
    return entry


def form_has_input_policy(env, model, view_id, context):
    """Detect published form policy before choosing the narrow native path."""
    if "ui.form.field.policy" not in env:
        return False
    from ..core.request_params import parse_positive_int

    action_id, _ = parse_positive_int(context.get("active_action_id"), allow_empty=True)
    return bool(env["ui.form.field.policy"].sudo()._effective_policies(
        model, action_id=action_id or None, view_id=view_id, user=env.user,
    ))


def resolve_native_create_onchange_facts(record, request):
    """Use operation-sized native facts for explicitly native create surfaces.

    The caller has checked the Intent target and authenticated principal.
    Published overlays, existing records and composite inputs still require
    the established authority path until they can be projected independently.
    """
    from odoo.exceptions import AccessError
    from odoo.tools.safe_eval import safe_eval

    from ..core.draft_feedback import DraftFeedbackError, _native_layout
    from ..core.native_action_view_set import build_action_view_set, resolve_requested_action_view
    from ..core.request_params import parse_positive_int
    from ..core.unified_page_contract_v2_assembler import (
        _append_standard_form_save_action, _normalize_native_layout_nodes,
        hydrate_final_action_modifier_status, hydrate_final_layout_modifier_status,
        reconcile_form_persistence_action,
    )
    from ..core.unified_page_contract_v2_modifier_dependencies import (
        hydrate_final_modifier_dependencies,
    )
    from ..core.unified_page_contract_v2_status import build_status_contract_v2
    from ..delivery.runtime_route_authority import published_native_scene_rows, published_route_authority
    from ..utils.extension_hooks import call_extension_hook_first
    from .ui_contract_v2 import authoritative_form_role_key

    if record or record.env.su:
        return None
    env = record.env
    name, view_id = record._name, request["view_id"]
    scope = request["context"]
    action_id, action_error = parse_positive_int(request.get("action_id"), allow_empty=True)
    menu_id, menu_error = parse_positive_int(request.get("menu_id"), allow_empty=True)
    scene = request.get("scene_key")
    if action_error or menu_error or not (action_id and menu_id and scene):
        return None

    authority = published_route_authority(env)
    bindings = published_native_scene_rows(authority, scene)
    entry = bindings.get((menu_id, action_id))
    if not scene_native_target_admitted(authority, env.company.id, menu_id, action_id):
        raise AccessError("ONCHANGE_FORM_AUTHORITY_UNAVAILABLE")
    if len(bindings) != 1 or not entry or entry.get("model") != name or entry.get("context_requirements"):
        return None
    action = env["ir.actions.act_window"].sudo().browse(action_id).exists()
    menu = env["ir.ui.menu"].sudo().browse(menu_id).exists()
    if not action or action.res_model != name or not menu or menu.action != action:
        return None
    view_set = build_action_view_set(views=action.views, view_mode=action.view_mode)
    decision = resolve_requested_action_view(view_set, requested_view_type="form")
    if not decision.get("allowed") or (decision.get("view") or {}).get("viewId") != view_id:
        return None

    # The effective declaration must explicitly keep the native layout as
    # owner. This lane has no interpreter for overlays that change input
    # eligibility or field occurrences, so those requests use the old path.
    configs = env["ui.business.config.contract"]._effective_view_orchestration_contracts(
        name, view_type="form", action_id=action_id, view_id=view_id,
        role_key=lambda: authoritative_form_role_key(env),
    )
    if len(configs) != 1:
        return None
    declaration = configs[0].contract_json
    if not isinstance(declaration, dict) or set(declaration) != {"view_orchestration"}:
        return None
    orchestration = declaration.get("view_orchestration")
    if not isinstance(orchestration, dict) or set(orchestration) - {"context", "views"}:
        return None
    form = (orchestration.get("views") or {}).get("form")
    if not isinstance(form, dict) or set(form) - {"title", "composition_mode"}:
        return None
    if form.get("composition_mode") != "native_semantic_surface" or form_has_input_policy(env, name, view_id, scope):
        return None
    if env["app.view.config"].sudo().search_count([
        ("model", "=", name), ("view_type", "=", "form"), ("fragment_ids", "!=", False),
    ], limit=1) or env["app.view.variant"].sudo().search_count([
        ("model", "=", name), ("view_type", "=", "form"), ("is_active", "=", True),
    ], limit=1):
        return None

    try:
        native_context = safe_eval(action.context or "{}", {
            "uid": env.uid, "context": dict(env.context),
            "active_model": name, "active_id": False, "active_ids": [],
        })
        if not isinstance(native_context, dict):
            return None
        expected_defaults = {key: value for key, value in native_context.items() if key.startswith("default_")}
        if any(key.startswith("default_") and (key not in expected_defaults or expected_defaults[key] != value)
               for key, value in scope.items()):
            return None
        model = record.with_context(**native_context)
        model.check_access_rights("create")
        layout, metadata, root = _native_layout(model, view_id, include_root=True)
    except (DraftFeedbackError, TypeError, ValueError):
        return None

    # Keep only create forms without child operations in the first rollout.
    xml_fields = {node.get("name") for node in root.iter("field")}
    native_fields = model._fields
    if root.get("create", "1").strip().lower() not in {"1", "true"} or any(
        native_fields[name].type in {"one2many", "many2many"}
        for name in xml_fields & native_fields.keys()
    ):
        return None
    names = sorted(xml_fields & metadata.keys())
    # The full form access policy can deny the whole page when a required
    # relation target becomes unreadable. Account for every native relation
    # here; ambiguous or dynamically scoped cases use the full authority.
    relation_models = {
        native_fields[field_name].comodel_name
        for field_name in names
        if native_fields[field_name].type == "many2one"
    }
    if any(not env[target].check_access_rights("read", raise_exception=False) for target in relation_models):
        return None

    defaults = model.default_get(names)
    hook_source = {
        "model": name, "view_type": "form", "action_id": action_id, "context": dict(model.env.context),
        "fields": metadata, "views": {"form": {"layout": layout}}, "record": defaults,
    }
    if call_extension_hook_first(
        env, "smart_core_model_specific_form_contract_policy", env,
        {"model": name, "fields": metadata, "data": hook_source},
    ) or call_extension_hook_first(
        env, "smart_core_source_content", env, hook_source, {"view_type": "form"},
    ):
        return None
    container_status, widget_status = [], []
    tree = _normalize_native_layout_nodes(
        layout, metadata, layout_type="form", model=name, container_status=container_status,
        widget_status=widget_status, context=defaults,
    )
    effective_context = dict(model.env.context)
    source = {
        "model": name, "view_type": "form", "render_profile": "create",
        "permissions": {"rights": {"read": True, "create": True}},
        "context": effective_context,
    }
    status = build_status_contract_v2(source, render_profile="create")
    status["globalStatus"].update({
        "effectiveRenderProfile": "create", "effectiveRecordCapabilities": {"create": True},
    })
    status.update(containerStatus=container_status, widgetStatus=widget_status)
    facts = {
        "pageInfo": {"model": name, "viewType": "form"},
        "layoutContract": {"layoutType": "form", "containerTree": tree},
        "statusContract": status,
        "actionContract": {"actionRuleList": [], "dependencyGraph": {}},
        "dataContract": {
            "mainData": defaults, "dataMeta": {"sourceContext": {"context": effective_context, "formViewId": view_id}},
        },
    }
    _append_standard_form_save_action(facts, source, source, render_profile="create", layout_type="form")
    facts = reconcile_form_persistence_action(facts)
    hydrate_final_action_modifier_status(facts)
    writable = resolve_form_write_fields(model, view_id, facts)
    if not writable:
        # Let the established path provide the precise deny/readonly result
        # when the native operation does not have a usable Save action.
        return None
    hydrate_final_modifier_dependencies(env, facts, model=name, record_id=None, view_type="form")
    hydrate_final_layout_modifier_status(facts)
    return facts, source, writable

def published_relation_create_scene_key(env, action_id, menu_id, relation, *, request_context=None):
    from ..delivery.runtime_route_authority import (
        published_native_scene_rows,
        published_route_authority,
    )

    key = native_relation_scene_key(env, action_id, menu_id)
    authority = published_route_authority(env, request_context=request_context)
    rows = published_native_scene_rows(authority, key) if key else {}
    row = rows.get((menu_id, action_id))
    if len(rows) != 1 or row is None or row.get("context_requirements"):
        return ""
    if str(row.get("model") or "").strip() != relation:
        return ""
    return key


def _scene_context(env) -> dict[str, Any]:
    company = getattr(env, "company", None)
    company_id = _positive_int(getattr(company, "id", 0))
    context = getattr(env, "context", None)
    context = context if isinstance(context, dict) else {}
    raw_companies = context.get("allowed_company_ids") or ([company_id] if company_id else [])
    allowed_company_ids = sorted({
        value
        for raw in raw_companies if (value := _positive_int(raw)) > 0
    })
    return {
        "companyId": company_id,
        "allowedCompanyIds": allowed_company_ids,
    }


def scene_native_target_admitted(authority: dict, company_id: int, menu_id: int, action_id: int) -> bool:
    from ..delivery.runtime_route_authority import iter_published_entries, menu_publication_decision

    scope = authority.get("principal_scope") if isinstance(authority, dict) else None
    if not company_id or not isinstance(scope, dict) or scope.get("company_id") != company_id:
        return False

    if menu_id:
        return menu_publication_decision(authority, menu_id, action_id) is True

    # Menu-less native actions can still serve authorized nested operations.
    # An explicit company denial removes a bare entry when no enabled
    # placement still admits the action.
    company_denied = any(
        _positive_int(row.get("action_id")) == action_id
        and row.get("reason_code") == "BUSINESS_SCENARIO_NOT_ENABLED"
        for row in (authority or {}).get("denied_actions") or []
        if isinstance(row, dict)
    )
    return not company_denied or any(
        _positive_int(row.get("action_id")) == action_id
        and row.get("allowed") is not False and row.get("allowed_operation") != "none"
        for row in iter_published_entries(authority)
    )


def resolve_scene_native_request(
    env,
    declaration: dict[str, Any],
    params: dict[str, Any],
    error_factory: Callable[[int, str], Any],
):
    """Translate one declared Scene target into the native Contract V2 request.

    A Scene is an identity and admission envelope. It does not produce a page,
    fields, actions or data. The native Action/View/Model path remains the only
    page producer, and record context is mapped and revalidated here.
    """
    scene = declaration if isinstance(declaration, dict) else {}
    scene_key = scene_declaration_key(scene)
    target = scene.get("target") if isinstance(scene.get("target"), dict) else {}
    if not scene_key or not target:
        return None, error_factory(
            409,
            f"{REASON_SCENE_TARGET_INVALID}: scene declaration or target is missing",
        )

    action_id = _scene_target_action_id(scene, env)
    menu_id = _scene_target_menu_id(scene, env)
    if action_id <= 0:
        return None, error_factory(
            409,
            f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} has no native Action",
        )

    action = None
    model = str(target.get("model") or "").strip()
    view_type = str(
        target.get("view_type") or target.get("viewType") or ""
    ).strip().lower()
    if view_type == "list":
        view_type = "tree"
    if action_id > 0:
        try:
            action = env["ir.actions.act_window"].sudo().browse(action_id).exists()
        except Exception:
            action = None
        if not action:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} action={action_id} is missing",
            )
        action_model = str(action.res_model or "").strip()
        if model and action_model != model:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} action model={action_model}",
            )
        model = model or action_model
        action_view_modes = {
            str(row.view_mode or "").strip().lower()
            for row in action.view_ids
            if str(row.view_mode or "").strip()
        }
        if not action_view_modes:
            action_view_modes = {
                value.strip().lower()
                for value in str(action.view_mode or "").split(",")
                if value.strip()
            }
        if view_type and action_view_modes and view_type not in action_view_modes:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} view_type={view_type}",
            )

    if menu_id > 0:
        try:
            menu = env["ir.ui.menu"].sudo().browse(menu_id).exists()
        except Exception:
            menu = None
        if not menu:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} menu={menu_id} is missing",
            )
        menu_action_id = _positive_int(getattr(menu.action, "id", 0))
        if menu_action_id != action_id:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} menu/action mismatch",
            )
    declared_view_id = 0
    view_xmlid = str(target.get("view_xmlid") or target.get("viewXmlId") or "").strip()
    if view_xmlid:
        declared_view_id = _xmlid_record_id(env, view_xmlid)
        view_record = (
            env["ir.ui.view"].sudo().browse(declared_view_id).exists()
            if declared_view_id > 0
            else None
        )
        if not view_record:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} view={view_xmlid} is missing",
            )
        view_model = str(view_record.model or "").strip()
        if model and view_model != model:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} view model={view_model}",
            )
        if view_type and str(view_record.type or "").strip().lower() != view_type:
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} view type mismatch",
            )
        if action:
            action_view_ids = {
                _positive_int(getattr(row, "view_id", False)) for row in action.view_ids
            }
            action_view_ids.update({
                _positive_int(getattr(action, "view_id", False)),
                _positive_int(getattr(action, "search_view_id", False)),
            })
            action_view_ids.discard(0)
            if declared_view_id not in action_view_ids:
                return None, error_factory(
                    409,
                    f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} "
                    f"view={view_xmlid} is not bound to action={action_id}",
                )

    # Keep record and view options, but bind the native read target and
    # dispatcher operation exclusively from the verified Scene.
    native_params = dict(params)
    for key in (
        "sourceType", "entry_intent", "intent", "id", "actionId", "action_xmlid",
        "action_xml_id", "actionXmlId", "menuId", "menu_xmlid", "menu_xml_id", "menuXmlId",
        "model_code", "modelCode", "view_xmlid", "viewXmlId",
    ):
        native_params.pop(key, None)
    native_params.update({
        "source_type": "ui.contract",
        "scene_key": scene_key,
        "action_id": action_id,
        "menu_id": menu_id,
        "model": model,
        "op": "action_open",
        "subject": "action",
    })
    if view_type:
        native_params["view_type"] = view_type
    if declared_view_id > 0:
        native_params["view_id"] = declared_view_id

    request_context = native_params.get("context")
    if menu_id and isinstance(request_context, dict):
        native_params["context"] = {
            **request_context,
            "active_menu_id": menu_id,
            "active_action_id": action_id,
        }

    record_id_from = str(
        target.get("record_id_from") or target.get("recordIdFrom") or ""
    ).strip()
    if record_id_from:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", record_id_from):
            return None, error_factory(
                409,
                f"{REASON_SCENE_TARGET_INVALID}: scene={scene_key} invalid record_id_from",
            )
        context = params.get("context") if isinstance(params.get("context"), dict) else {}
        raw_record_id = (
            params.get(record_id_from)
            or params.get("record_id")
            or params.get("recordId")
            or context.get(record_id_from)
        )
        record_id = _positive_int(raw_record_id)
        if record_id <= 0:
            return None, error_factory(
                409,
                f"{REASON_SCENE_RECORD_CONTEXT_INVALID}: scene={scene_key} "
                f"requires context key {record_id_from}",
            )
        native_params["record_id"] = record_id
        native_context = (
            dict(native_params.get("context"))
            if isinstance(native_params.get("context"), dict)
            else {}
        )
        native_context.update({
            "active_id": record_id,
            "active_ids": [record_id],
            "active_model": model,
        })
        native_params["context"] = native_context
    return native_params, None


def _find_scene_declaration(declarations: Any, scene_key: str) -> dict[str, Any]:
    for row in declarations if isinstance(declarations, list) else []:
        if not isinstance(row, dict):
            continue
        if scene_declaration_key(row) == scene_key:
            return row
    return {}


def _native_target_payload(
    *,
    action_id: int,
    menu_id: int,
    model: str,
    view_type: str,
    route: str,
) -> dict[str, Any]:
    normalized_view_type = str(view_type or "").strip().lower()
    if normalized_view_type == "list":
        normalized_view_type = "tree"
    return {
        "actionId": action_id,
        "menuId": menu_id,
        "model": str(model or "").strip(),
        "viewType": normalized_view_type,
        "route": str(route or "").strip(),
    }


def _scene_envelope(
    *,
    scene_key: str,
    organization: str,
    definition_sha256: str,
    native_target: dict[str, Any],
    context: dict[str, Any],
    composition_fingerprint: str,
    provider_refs: list[str],
    reason_code: str,
    source_authority: str,
) -> dict[str, Any]:
    return {
        "schemaVersion": SCENE_ENVELOPE_SCHEMA_VERSION,
        "admission": {
            "mode": "scene",
            "reasonCode": reason_code,
        },
        "identity": {
            "key": scene_key,
            "organization": organization,
            "definitionSha256": definition_sha256,
            "sourceAuthority": source_authority,
        },
        "nativeTarget": native_target,
        "context": context,
        "composition": {
            "fingerprint": composition_fingerprint,
            "providerRefs": provider_refs,
        },
    }


def resolve_scene_delivery_envelope(
    env,
    declarations: Any,
    params: dict[str, Any],
    error_factory: Callable[[int, str], Any],
    *,
    action_id: int = 0,
    menu_id: int = 0,
    model: str = "",
    view_type: str = "",
    allow_declared_native_target: bool = False,
):
    """Resolve one mandatory Scene envelope for a Contract V2 page delivery."""
    scene_key = str(params.get("scene_key") or params.get("sceneKey") or "").strip()
    native_target = _native_target_payload(
        action_id=_positive_int(action_id),
        menu_id=_positive_int(menu_id),
        model=model,
        view_type=view_type,
        route=f"/s/{scene_key}" if scene_key else "",
    )
    context = _scene_context(env)
    declaration = _find_scene_declaration(declarations, scene_key) if scene_key else {}
    if scene_key and declaration:
        expected_action_id = _scene_target_action_id(declaration, env)
        target = declaration.get("target") if isinstance(declaration.get("target"), dict) else {}
        expected_menu_id = _positive_int(target.get("menu_id") or target.get("menuId"))
        if not expected_menu_id:
            expected_menu_id = _xmlid_record_id(
                env,
                str(target.get("menu_xmlid") or target.get("menuXmlId") or ""),
            )
        if (
            not allow_declared_native_target
            and native_target["actionId"] > 0
            and expected_action_id <= 0
        ):
            return None, error_factory(
                409,
                f"{REASON_SCENE_ADMISSION_INVALID}: scene={scene_key} lacks native action target",
            )
        if expected_action_id > 0:
            if native_target["actionId"] <= 0 and allow_declared_native_target:
                native_target["actionId"] = expected_action_id
            elif native_target["actionId"] != expected_action_id:
                return None, error_factory(
                    409,
                    f"{REASON_SCENE_ADMISSION_INVALID}: scene={scene_key} "
                    f"action_id={native_target['actionId'] or 'missing'}",
                )
        if expected_menu_id > 0:
            if native_target["menuId"] <= 0 and allow_declared_native_target:
                native_target["menuId"] = expected_menu_id
            elif native_target["menuId"] != expected_menu_id:
                return None, error_factory(
                    409,
                    f"{REASON_SCENE_ADMISSION_INVALID}: scene={scene_key} "
                    f"menu_id={native_target['menuId'] or 'missing'}",
                )
        route = str(target.get("route") or f"/s/{scene_key}").strip()
        native_target["route"] = route
        if not native_target["viewType"]:
            native_target["viewType"] = str(
                target.get("view_type") or target.get("viewType") or ""
            ).strip().lower()
        if not native_target["model"]:
            native_target["model"] = str(target.get("model") or "").strip()
        organization = scene_declaration_organization(declaration)
        if organization not in {SCENE_ORGANIZATION_ATOMIC, SCENE_ORGANIZATION_COMPOSITE}:
            organization = SCENE_ORGANIZATION_ATOMIC
        return _scene_envelope(
            scene_key=scene_key,
            organization=organization,
            definition_sha256=scene_definition_fingerprint(declaration),
            native_target=native_target,
            context=context,
            composition_fingerprint=scene_composition_fingerprint(declaration),
            provider_refs=scene_provider_refs(declaration),
            reason_code="SCENE_DECLARATION_VALID",
            source_authority="effective_scene_declaration",
        ), None

    if scene_key and (native_target["actionId"] > 0 or native_target["menuId"] > 0):
        menu_xmlid = _external_id(env, "ir.ui.menu", native_target["menuId"])
        action_xmlid = _external_id(env, "ir.actions.act_window", native_target["actionId"])
        expected_scene_key = native_delegate_scene_key(
            menu_id=native_target["menuId"],
            action_id=native_target["actionId"],
            menu_xmlid=menu_xmlid,
            action_xmlid=action_xmlid,
        )
        if scene_key != expected_scene_key:
            return None, error_factory(
                409,
                f"{REASON_SCENE_ADMISSION_INVALID}: native delegate scene_key={scene_key} "
                f"expected={expected_scene_key}",
            )
        shell_declaration = {
            "code": scene_key,
            "scene_type": "atomic",
            "target": {
                "action_id": native_target["actionId"],
                "menu_id": native_target["menuId"],
                "model": native_target["model"],
                "view_type": native_target["viewType"],
                "route": native_target["route"],
            },
        }
        return _scene_envelope(
            scene_key=scene_key,
            organization=SCENE_ORGANIZATION_ATOMIC,
            definition_sha256=scene_definition_fingerprint(shell_declaration),
            native_target=native_target,
            context=context,
            composition_fingerprint=scene_composition_fingerprint(shell_declaration),
            provider_refs=[],
            reason_code="NATIVE_DELEGATE_VALID",
            source_authority="scene_shell_final_contract_projection",
        ), None

    if scene_key:
        return None, error_factory(
            409,
            f"{REASON_SCENE_ADMISSION_INVALID}: scene={scene_key} has no native page target",
        )
    if native_target["actionId"] > 0 or native_target["menuId"] > 0:
        return None, error_factory(
            409,
            f"{REASON_SCENE_ADMISSION_REQUIRED}: action/menu page delivery requires scene_key",
        )
    if not str(model or "").strip():
        return None, error_factory(
            409,
            f"{REASON_SCENE_ADMISSION_INVALID}: page delivery lacks model or scene target",
        )
    exemption = {
        "reasonCode": REASON_SCENE_ENVELOPE_EXEMPT,
        "model": str(model or "").strip(),
        "viewType": str(view_type or "").strip().lower(),
    }
    return {
        "schemaVersion": SCENE_ENVELOPE_SCHEMA_VERSION,
        "admission": {
            "mode": "exempt",
            "reasonCode": REASON_SCENE_ENVELOPE_EXEMPT,
        },
        "identity": {
            "key": "scene.exempt.technical_model_projection",
            "organization": "exempt",
            "definitionSha256": scene_definition_fingerprint(exemption),
            "sourceAuthority": "technical_model_projection",
        },
        "nativeTarget": native_target,
        "context": context,
        "composition": {
            "fingerprint": scene_composition_fingerprint(exemption),
            "providerRefs": [],
        },
    }, None


def validate_scene_action_binding(payload: dict[str, Any], params: dict[str, Any], error_factory: Callable[[int, str], Any]):
    """Validate only concrete registry bindings; semantic scene hints are not authorities."""
    scene_key = str(params.get("scene_key") or params.get("sceneKey") or "").strip()
    if not scene_key:
        return None
    scene = next(
        (
            row
            for row in (payload.get("scenes") or [])
            if isinstance(row, dict)
            and str(row.get("code") or row.get("key") or "").strip() == scene_key
        ),
        None,
    )
    # Action-first entries also carry scene_key as a governed routing hint.
    # Only a registry row with a concrete action is an equality authority.
    if not scene:
        return None
    expected_action_id = _scene_target_action_id(scene)
    if expected_action_id <= 0:
        return None
    try:
        requested_action_id = int(params.get("action_id") or params.get("actionId") or 0)
    except (TypeError, ValueError):
        requested_action_id = 0
    if requested_action_id <= 0:
        return error_factory(409, f"{REASON_SCENE_ACTION_BINDING_INVALID}: scene request missing action_id")
    if expected_action_id != requested_action_id:
        return error_factory(
            409,
            f"{REASON_SCENE_ACTION_BINDING_INVALID}: scene={scene_key} action_id={requested_action_id}",
        )
    return None


def resolve_trace_id(context: Any, meta: Any = None) -> str:
    context_body = context if isinstance(context, dict) else {}
    meta_body = meta if isinstance(meta, dict) else {}
    return str(
        context_body.get("trace_id")
        or meta_body.get("trace_id")
        or meta_body.get("traceId")
        or ""
    ).strip()


def _log_observation(line: str) -> None:
    _logger.info(line)


def _default_delivery_sink(env):
    """Log the canonical line, then persist it when the observation store is on.

    The persisted payload is the same canonical line the log sink writes, so the
    store consumes exactly the emission format a reader would; persistence is
    itself fail-open, so an unavailable or disabled store never affects the log
    line or the delivery.
    """

    def _sink(line: str) -> bool:
        _log_observation(line)
        _slo_store.persist_line(env, line)
        return True

    return _sink


def emit_delivery_observation(
    sealed: Any,
    *,
    request_id: str,
    client_type: str,
    sink: Callable[[str], Any] | None = None,
    latency_ms: Any = None,
    env: Any = None,
) -> bool:
    """Emit the contract SLO observation for one sealed runtime delivery.

    The seal is re-verified here, so ``integrityFailureRate`` reports a real
    re-verification result instead of an assumed success; a delivery whose seal
    cannot be re-verified is never reported as a healthy success. The default
    sink is the module logger's structured line, and a caller may supply another
    one.

    Emission is fail-open: telemetry is secondary to the delivery it measures,
    so every failure path returns ``False`` and nothing is raised into the
    delivery. An unreadable lifecycle means there is no identity to aggregate
    under, so nothing is emitted rather than something guessed.
    """
    try:
        meta = sealed.get("meta") if isinstance(sealed, dict) else None
        lifecycle = meta.get("lifecycle") if isinstance(meta, dict) else None
        integrity_ok, _reason = verify_unified_page_contract_integrity(sealed)
        observation = build_observation(
            integrity_ok=integrity_ok,
            lifecycle=lifecycle,
            latency_ms=latency_ms,
            client_type=client_type,
            request_id=request_id,
        )
        if sink is None:
            sink = _default_delivery_sink(env) if env is not None else _log_observation
        return emit_observation_line(observation, sink=sink)
    except Exception:
        return False


def _delivered_view_type(contract: dict[str, Any], source_payload: dict[str, Any]) -> str:
    """Resolve the view type the sealed delivery is addressed at."""
    page_info = contract.get("pageInfo") if isinstance(contract.get("pageInfo"), dict) else {}
    body = source_payload if isinstance(source_payload, dict) else {}
    return str(
        page_info.get("viewType")
        or body.get("view_type")
        or body.get("viewType")
        or ""
    ).strip()


def _published_version_ref(contract: dict[str, Any], source_payload: dict[str, Any]) -> str:
    """Name the published business-config versions that governed this delivery.

    The source payload is the authority the view orchestrator wrote the applied
    contracts onto; the assembled contract mirrors the same summary, so it is
    only consulted when the source declares none. Both are read through the
    declared carrier helper, never by guessing a field path here.
    """
    view_type = _delivered_view_type(contract, source_payload)
    return resolve_published_version_ref(source_payload, view_type) or resolve_published_version_ref(
        contract, view_type
    )


def project_runtime_print_actions(
    owner,
    contract: dict[str, Any],
    *,
    action_id: int | None = None,
) -> None:
    """Project runtime print actions into the R2 action/button boundary."""
    if (contract.get("pageInfo") or {}).get("viewType") not in ("form", "tree", "list"):
        return
    action_contract = contract.get("actionContract")
    status_contract = contract.get("statusContract")
    if not isinstance(action_contract, dict) or not isinstance(status_contract, dict):
        return
    from ..core.unified_page_contract_v2_assembler import project_print_actions

    reports = ()
    if contract.get("sceneEnvelope") and action_id:
        from .file_download import FileDownloadHandler
        contract_snapshot = deepcopy(contract)
        reports = FileDownloadHandler(
            owner.env,
            context=getattr(owner, "context", None),
        ).native_print_actions(contract_snapshot)
    projection_action = deepcopy(contract.get("actionContract") or {})
    projection_action.setdefault("actionRuleList", [])
    projection_action.setdefault("dependencyGraph", {})
    projection_status = deepcopy(contract.get("statusContract") or {})
    projection_status.setdefault("buttonStatus", [])
    projection = {
        "pageInfo": deepcopy(contract.get("pageInfo") or {}),
        "actionContract": projection_action,
        "statusContract": projection_status,
    }
    project_print_actions(projection, reports)
    action_contract.clear()
    action_contract.update(projection["actionContract"])
    status_contract["buttonStatus"] = projection["statusContract"]["buttonStatus"]


def project_runtime_saved_search(
    owner,
    contract: dict[str, Any],
    source_payload: dict[str, Any],
    source_type: str,
    *,
    action_id: int | None = None,
) -> None:
    """Project current-user saved searches into the R3 search boundary."""
    search = contract.get("searchContract")
    model = str(source_payload.get("model") or "").strip()
    if source_type != "scene_contract" and isinstance(search, dict) and model:
        search_snapshot = deepcopy(search)
        refreshed = owner.env["app.search.config"].refresh_saved_search_runtime(
            search_snapshot,
            model,
            action_id=action_id,
        )
        contract["searchContract"] = (
            refreshed if isinstance(refreshed, dict) else search_snapshot
        )


def project_runtime_contract_state(
    owner,
    contract: dict[str, Any],
    source_payload: dict[str, Any],
    source_type: str,
    *,
    action_id: int | None = None,
) -> dict[str, Any]:
    """Run request-scoped R2/R3 projections before the V1 seal boundary."""
    project_runtime_print_actions(owner, contract, action_id=action_id)
    project_runtime_saved_search(
        owner,
        contract,
        source_payload,
        source_type,
        action_id=action_id,
    )
    return contract


def seal_runtime_contract(
    owner,
    contract: dict[str, Any],
    source_payload: dict[str, Any],
    source_type: str,
    request_id: str,
    trace_id: str,
    client_type: str,
    action_id: int | None = None,
    sink: Callable[[str], Any] | None = None,
    reuse_digests: dict[str, Any] | None = None,
) -> dict[str, Any]:
    # Structural decoding cannot prove that cross-field producer obligations
    # are complete.  Every fresh, cached and scene delivery crosses this single
    # runtime boundary, so reject an incomplete final contract here instead of
    # waiting for the first user click to discover the missing declaration.
    validate_contract_v2_delivery_requirements(contract)
    sealed = seal_unified_page_contract(
        contract,
        source_payload=source_payload,
        source_type=source_type,
        request_id=request_id,
        trace_id=trace_id,
        client_type=client_type,
        stage="runtime_delivery",
        generator=owner.SOURCE_KIND,
        generator_version=owner.VERSION,
        source_authority=owner.source_authority_contract(),
        published_version_ref=_published_version_ref(contract, source_payload),
        reuse_digests=reuse_digests,
    )
    # Every runtime delivery passes through here, so this is the one place that
    # observes the sealed result. The call is fail-open and returns a bool the
    # delivery never depends on.
    emit_delivery_observation(
        sealed,
        request_id=request_id,
        client_type=client_type,
        sink=sink,
        env=getattr(owner, "env", None),
    )
    return sealed
