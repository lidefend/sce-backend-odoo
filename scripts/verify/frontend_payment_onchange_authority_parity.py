"""Read-only worksheet for the isolated payment acceptance database."""

import json
from time import monotonic
from unittest.mock import patch

from odoo import api
from odoo.exceptions import AccessError, MissingError
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    published_native_scene_rows,
    published_route_authority,
)
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_construction_scene.handlers.scenario_activation import _catalog
from odoo.addons.smart_construction_scene.services.business_scene_enablement import menu_key
from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement

FIXTURE = "smart_construction_acceptance_fixture."
CORE = "smart_construction_core."
RESULT_PREFIX = "PAYMENT_ONCHANGE_AUTHORITY_PARITY_JSON="


def compare_maps(reference, candidate):
    return sorted(
        key for key in reference.keys() | candidate.keys()
        if key not in reference or key not in candidate or reference[key] != candidate[key]
    )


def response_facts(response):
    error = response.get("error") or {}
    patch = response.get("unified_page_patch_v2") or {}
    widget_occurrences = {}
    for row in (patch.get("statusPatch") or {}).get("widgetStatus") or []:
        widget_occurrences.setdefault(row["widgetId"], []).append(row)
    data = response.get("data") or {}
    return {
        "ok": response.get("ok") is True,
        "code": response.get("code") or error.get("code"),
        "reason": error.get("reason_code"),
        "applied_fields": data.get("applied_fields") or [],
        "patch": data.get("patch") or {},
        "modifiers_patch": data.get("modifiers_patch") or {},
        "line_patches": data.get("line_patches") or [],
        "warnings": data.get("warnings") or [],
        "widgets": widget_occurrences,
    }


def execute(actor, params, *, authority_only):
    observed = []
    original = UiContractV2Handler.project_onchange_authorization

    def capture(handler, request, record):
        started = monotonic()
        try:
            form, source, writable = original(handler, request, record, authority_only=authority_only)
        except (AccessError, MissingError) as error:
            observed.append({
                "denial": str(error) if str(error) == "ONCHANGE_FORM_AUTHORITY_UNAVAILABLE" else type(error).__name__,
                "elapsed_ms": round((monotonic() - started) * 1000, 1),
            })
            raise
        page = form.get("pageInfo") or {}
        status = (form.get("statusContract") or {}).get("globalStatus") or {}
        context = ((form.get("dataContract") or {}).get("dataMeta") or {}).get("sourceContext") or {}
        envelope = form.get("sceneEnvelope") or {}
        native_target = envelope.get("nativeTarget") or {}
        observed.append({
            "scene": (envelope.get("identity") or {}).get("key"),
            "requested_scene": request.get("scene_key"),
            "admission_mode": (envelope.get("admission") or {}).get("mode"),
            "action_id": native_target.get("actionId"),
            "menu_id": native_target.get("menuId"),
            "view_id": context.get("formViewId"),
            "uid": handler.env.uid,
            "company_id": handler.env.company.id,
            "model": page.get("model"),
            "page_visible": status.get("pageVisible"),
            "page_auth": status.get("pageAuth"),
            "write_fields": sorted(writable),
            "elapsed_ms": round((monotonic() - started) * 1000, 1),
        })
        return form, source, writable

    with patch.object(UiContractV2Handler, "project_onchange_authorization", capture):
        try:
            result = ApiOnchangeHandler(actor).run(payload={"params": params})
        except (AccessError, MissingError) as error:
            return observed, {"ok": False, "reason": type(error).__name__}
    return observed, response_facts(result)


def compare(actor, params, *, expect_allowed, expected_identity):
    before, reference = execute(actor, params, authority_only=False)
    after, candidate = execute(actor, params, authority_only=True)
    compare_calls = lambda calls: [
        {key: value for key, value in call.items() if key != "elapsed_ms"} for call in calls
    ]
    field_diffs = {
        key: compare_maps(reference.get(key, {}), candidate.get(key, {}))
        for key in ("patch", "modifiers_patch", "widgets")
    }
    different = compare_maps(reference, candidate)
    authority_same = compare_calls(before) == compare_calls(after)
    identity_diffs = [
        key for key, value in expected_identity.items()
        if any(call.get(key) != value for call in before + after if not call.get("denial"))
    ]
    if reference["ok"] != expect_allowed:
        observation = "UNEXPECTED_REFERENCE_STATUS"
    elif not expect_allowed and reference.get("code") != 403:
        observation = "REFERENCE_DID_NOT_REJECT_WITH_403"
    elif expect_allowed and not before:
        observation = "REFERENCE_AUTHORITY_NOT_EXERCISED"
    elif expect_allowed and not before[0].get("write_fields"):
        observation = "REFERENCE_NO_WRITABLE_FIELDS"
    elif identity_diffs:
        observation = "UNEXPECTED_ADMISSION_IDENTITY"
    else:
        observation = "EXPECTED_REFERENCE_STATUS"
    return {
        "result": "PASS" if authority_same and not different and observation == "EXPECTED_REFERENCE_STATUS" else "FAIL",
        "authority_same": authority_same,
        "expected_allowed": expect_allowed,
        "observation": observation,
        "different_identity_keys": identity_diffs,
        "reference_authority": before,
        "candidate_authority": after,
        "reference_status": {key: reference.get(key) for key in ("ok", "code", "reason", "applied_fields")},
        "candidate_status": {key: candidate.get(key) for key in ("ok", "code", "reason", "applied_fields")},
        "different_result_keys": different,
        "different_fields": field_diffs,
    }


class _RollbackRevocation(Exception):
    """Roll back the temporary tenant decision before proceeding."""


def compare_revoked_scene(shell, actor, params, identity, menu_xmlid):
    company_id = identity["company_id"]
    pair = identity["menu_id"], identity["action_id"]
    keys = sorted({
        menu_key(row["scene_key"], menu_xmlid)
        for row in _catalog(actor, company_id)["business_scenarios"]
        if any(menu["menu_xmlid"] == menu_xmlid for menu in row["menus"])
    })
    if not keys:
        return {"result": "FAIL", "observation": "PAYMENT_SCENE_PLACEMENT_NOT_FOUND"}

    def scene_is_published():
        authority = published_route_authority(actor)
        return pair in published_native_scene_rows(authority, identity["scene"])

    try:
        with shell.cr.savepoint():
            for key in keys:
                write_tenant_enablement(shell, company_id, key, False)
            revoked = not scene_is_published()
            comparison = compare(actor, params, expect_allowed=False, expected_identity=identity)
            raise _RollbackRevocation
    except _RollbackRevocation:
        shell.registry.clear_cache()
    restored = scene_is_published()
    comparison.update(revocation_observed=revoked, rollback_verified=restored,
                      placement_count=len(keys))
    if not revoked or not restored:
        comparison["result"] = "FAIL"
    return comparison


def main(shell):
    if shell.cr.dbname != "sc_frontend_acceptance":
        raise ValueError("expected the disposable frontend acceptance database")
    menu_xmlid = CORE + "menu_sc_user_payment_apply"
    menu = shell.ref(menu_xmlid)
    action = shell.ref(CORE + "action_payment_request_user_payment_apply")
    first = shell.ref(FIXTURE + "fe_delivery_hardening_payment_request_a")
    other = shell.ref(FIXTURE + "fe_request_c_001")
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    finance_env = api.Environment(shell.cr, finance.id, {"allowed_company_ids": [first.company_id.id], "lang": "zh_CN"})
    if finance_env.su or menu.action != action or action.res_model != first._name or first.company_id == other.company_id:
        raise ValueError("fixture route, actor or company identity differs")

    scene_key = "entry." + menu_xmlid
    published = published_route_authority(finance_env)
    released = published_native_scene_rows(published, scene_key).get((menu.id, action.id))
    if not released or released.get("model") != action.res_model:
        return {"schema_version": 1, "result": "ERROR", "error_type": "PaymentSceneNotReleased"}

    model = finance_env[action.res_model].with_context(active_action_id=action.id, active_menu_id=menu.id)
    declared_view = next(view for view, kind in action.views if kind == "form")
    form_id = model.get_view(view_id=declared_view or False, view_type="form")["id"]
    params = {
        "model": action.res_model,
        "view_id": form_id,
        "values": {"amount": float(first.amount or 1.0)},
        "changed_fields": ["amount"],
        "include_v2_patch": True,
        "scene_key": scene_key,
        "context": {"active_action_id": action.id, "active_menu_id": menu.id,
                    "allowed_company_ids": [first.company_id.id], "lang": "zh_CN"},
    }
    identity = {
        "scene": scene_key,
        "requested_scene": scene_key,
        "admission_mode": "scene",
        "action_id": action.id,
        "menu_id": menu.id,
        "view_id": form_id,
        "uid": finance.id,
        "company_id": first.company_id.id,
        "model": action.res_model,
    }
    results = {
        "create": compare(finance_env, params, expect_allowed=True, expected_identity=identity),
        "edit": compare(finance_env, {**params, "res_id": first.id}, expect_allowed=True, expected_identity=identity),
        "different_company": compare(
            finance_env, {**params, "res_id": other.id}, expect_allowed=False, expected_identity=identity,
        ),
    }
    wrong_view = shell.ref(CORE + "view_payment_request_form").id
    wrong_menu_xmlid = CORE + "menu_sc_user_payment_apply_acceptance"
    wrong_menu = shell.ref(wrong_menu_xmlid).id
    if wrong_view == form_id or wrong_menu == menu.id:
        raise ValueError("the wrong-view and wrong-menu fixtures must differ")
    results["wrong_view"] = compare(
        finance_env, {**params, "view_id": wrong_view}, expect_allowed=False, expected_identity=identity,
    )
    results["wrong_menu"] = compare(
        finance_env, {**params, "scene_key": "entry." + wrong_menu_xmlid,
                      "context": {**params["context"], "active_menu_id": wrong_menu}},
        expect_allowed=False, expected_identity=identity,
    )
    results["revoked_payment_scene"] = compare_revoked_scene(shell, finance_env, params, identity, menu_xmlid)
    return {
        "schema_version": 1,
        "result": "PASS" if all(row["result"] == "PASS" for row in results.values()) else "FAIL",
        "identity": identity,
        "cases": results,
    }


if "env" in globals():
    try:
        report = main(env)
    except Exception as error:
        report = {"schema_version": 1, "result": "ERROR", "error_type": type(error).__name__}
    finally:
        env.cr.rollback()
    print(RESULT_PREFIX + json.dumps(report, sort_keys=True, separators=(",", ":")))
