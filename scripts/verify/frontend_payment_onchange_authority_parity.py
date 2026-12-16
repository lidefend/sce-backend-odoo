"""Read-only worksheet for the isolated payment acceptance database."""

import json
from contextlib import ExitStack, contextmanager
from inspect import getattr_static
from time import monotonic
from xml.etree import ElementTree
from unittest.mock import patch

from odoo import api
from odoo.exceptions import AccessError, MissingError
from odoo.addons.smart_core.core import node_component_validation
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    published_native_scene_rows,
    published_route_authority,
)
from odoo.addons.smart_core.handlers import ui_contract_v2 as ui_v2
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_core.handlers.ui_contract_v2_projection import project_onchange_widget_status
from odoo.addons.smart_core.utils.load_contract_response_cache import CONTRACT_PROJECTION_HOT_CACHE
from odoo.addons.smart_construction_scene.handlers.scenario_activation import _catalog
from odoo.addons.smart_construction_scene.services.business_scene_enablement import menu_key
from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement

FIXTURE = "smart_construction_acceptance_fixture."
CORE = "smart_construction_core."
RESULT_PREFIX = "PAYMENT_ONCHANGE_AUTHORITY_PARITY_JSON="


def semantic_equal(reference, candidate):
    if type(reference) is not type(candidate):
        return False
    if isinstance(reference, dict):
        return reference.keys() == candidate.keys() and all(
            semantic_equal(value, candidate[key]) for key, value in reference.items()
        )
    if isinstance(reference, list):
        return len(reference) == len(candidate) and all(
            semantic_equal(left, right) for left, right in zip(reference, candidate)
        )
    return reference == candidate


def compare_maps(reference, candidate):
    return sorted(
        key for key in reference.keys() | candidate.keys()
        if key not in reference or key not in candidate or not semantic_equal(reference[key], candidate[key])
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
        "code": response.get("code", error.get("code")),
        "reason": error.get("reason_code"),
        **{
            key: data[key]
            for key in ("applied_fields", "patch", "modifiers_patch", "line_patches", "warnings")
            if key in data
        },
        **({"widgets": widget_occurrences} if "widgetStatus" in (patch.get("statusPatch") or {}) else {}),
    }


@contextmanager
def authority_stage_timings():
    stages = {}

    def wrap(operation, stage):
        def measured(*args, **kwargs):
            started = monotonic()
            try:
                return operation(*args, **kwargs)
            finally:
                observation = stages.setdefault(stage, {"calls": 0, "elapsed_ms": 0.0})
                observation["calls"] += 1
                observation["elapsed_ms"] += (monotonic() - started) * 1000
                if stage == "assembler":
                    assembly = kwargs.get("stage_timings")
                    if assembly:
                        observation["already_measured_substages_ms"] = dict(assembly)
        return measured

    # These timings may be nested. They are probe observations from one
    # execution and must not be added to derive a benchmark.
    operations = (
        (UiContractV2Handler, "_resolve_scene_native_request", "scene_native_identity"),
        (UiContractV2Handler, "_resolve_scene_delivery_envelope", "scene_delivery_envelope"),
        (UiContractV2Handler, "_dispatch_native_surface_source", "native_surface_source"),
        (ui_v2, "assemble_unified_page_contract_v2", "assembler"),
        (ui_v2, "hydrate_final_modifier_dependencies", "modifier_dependencies"),
        (ui_v2, "hydrate_final_layout_modifier_status", "layout_modifier_status"),
        (node_component_validation, "validate_final_nodes", "node_validation"),
        (UiContractV2Handler, "_capture_onchange_authorization", "capture_authority"),
    )
    with ExitStack() as stack:
        for owner, attr, stage in operations:
            replacement = wrap(getattr(owner, attr), stage)
            if isinstance(getattr_static(owner, attr), staticmethod):
                replacement = staticmethod(replacement)
            stack.enter_context(patch.object(owner, attr, replacement))
        yield stages


def execute(actor, params, *, authority_only):
    observed = []
    original = UiContractV2Handler.project_onchange_authorization

    def capture(handler, request, record):
        started = monotonic()
        try:
            with authority_stage_timings() as stages:
                form, source, writable = original(handler, request, record, authority_only=authority_only)
        except (AccessError, MissingError) as error:
            observed.append({
                "denial": str(error) if str(error) == "ONCHANGE_FORM_AUTHORITY_UNAVAILABLE" else type(error).__name__,
                "elapsed_ms": round((monotonic() - started) * 1000, 1),
                "stage_timings": stages,
            })
            raise
        elapsed_ms = round((monotonic() - started) * 1000, 1)
        raw_values = params.get("values") or {}
        values = ApiOnchangeHandler(actor)._normalize_values(record, raw_values)
        draft_widgets, admitted = project_onchange_widget_status(
            form, source, ("project_id", "partner_id", "amount", "state", "company_id"), values, writable,
        )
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
            "draft_admitted_fields": sorted(admitted),
            "draft_widget_states": draft_widgets,
            "elapsed_ms": elapsed_ms,
            "stage_timings": stages,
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
        {key: value for key, value in call.items() if key not in {"elapsed_ms", "stage_timings"}} for call in calls
    ]
    field_diffs = {
        key: compare_maps(reference[key], candidate[key])
        for key in ("patch", "modifiers_patch", "widgets")
        if isinstance(reference.get(key), dict) and isinstance(candidate.get(key), dict)
    }
    different = compare_maps(reference, candidate)
    authority_same = semantic_equal(compare_calls(before), compare_calls(after))
    identity_diffs = [
        key for key, value in expected_identity.items()
        if any(key not in call or not semantic_equal(call[key], value) for call in before + after if not call.get("denial"))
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


def compare_revoked_amount(shell, actor, params, identity):
    profile = {
        "model": identity["model"],
        "field_name": "amount",
        "action_id": identity["action_id"],
        "view_id": identity["view_id"],
        "company_id": identity["company_id"],
    }
    baseline = compare(actor, params, expect_allowed=True, expected_identity=identity)
    if baseline["result"] != "PASS" or "amount" not in baseline["reference_status"]["applied_fields"]:
        return {"result": "FAIL", "observation": "AMOUNT_BASELINE_NOT_ADMITTED"}
    try:
        with shell.cr.savepoint():
            policy = shell["ui.form.field.policy"].sudo().create({
                **profile, "active": True, "visible": False,
            })
            shell.flush_all()
            revoked = compare(actor, params, expect_allowed=True, expected_identity=identity)
            policy_id = policy.id
            raise _RollbackRevocation
    except _RollbackRevocation:
        shell.registry.clear_cache()
    restored = compare(actor, params, expect_allowed=True, expected_identity=identity)
    revoked["amount_excluded"] = all(
        "amount" not in revoked[key]["applied_fields"] for key in ("reference_status", "candidate_status")
    )
    revoked["rollback_verified"] = (
        not shell["ui.form.field.policy"].browse(policy_id).exists()
        and restored["result"] == "PASS"
        and "amount" in restored["reference_status"]["applied_fields"]
    )
    if not revoked["amount_excluded"] or not revoked["rollback_verified"]:
        revoked["result"] = "FAIL"
    return revoked


def compare_duplicate_amount(shell, actor, params, identity):
    def amount_widgets(comparison):
        return (comparison["reference_authority"] or [{}])[0].get("draft_widget_states", {}).get("amount", [])

    baseline = compare(actor, params, expect_allowed=True, expected_identity=identity)
    if baseline["result"] != "PASS":
        return baseline
    try:
        with shell.cr.savepoint():
            extension = shell["ir.ui.view"].sudo().create({
                "name": "payment.authority.comparison.duplicate.amount",
                "type": "form",
                "model": identity["model"],
                "inherit_id": identity["view_id"],
                "arch_db": """<xpath expr="//sheet" position="inside">
                    <group name="authority_comparison_container">
                        <field name="amount" readonly="1"/>
                    </group>
                </xpath>""",
            })
            shell.flush_all()
            duplicate = compare(actor, params, expect_allowed=True, expected_identity=identity)
            extension_id = extension.id
            raise _RollbackRevocation
    except _RollbackRevocation:
        shell.registry.clear_cache()
    def rollback_readback():
        view = actor[identity["model"]].get_view(view_id=identity["view_id"], view_type="form")
        arch = ElementTree.fromstring(view["arch"])
        restored = compare(actor, params, expect_allowed=True, expected_identity=identity)
        restored_widgets = amount_widgets(restored)
        return {
            "temporary_view_deleted": not shell["ir.ui.view"].browse(extension_id).exists(),
            "native_view_contains_temporary_group": (
                arch.find(".//group[@name='authority_comparison_container']") is not None
            ),
            "restored_authority_succeeded": restored["result"] == "PASS",
            "restored_widget_identity_and_state": semantic_equal(amount_widgets(baseline), restored_widgets),
            "restored_amount_occurrences": len(restored_widgets),
        }

    duplicate["rollback_without_projection_cache_clear"] = rollback_readback()
    # The disposable shell intentionally observed an uncommitted inherited
    # view. Reset its process-local projection cache for fixture isolation.
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    duplicate["rollback_after_isolated_projection_cache_clear"] = rollback_readback()
    # A test-only uncommitted view can also remain in Odoo's native templates
    # cache. Observe it separately and reset only this isolated shell.
    shell.registry.clear_cache("templates")
    CONTRACT_PROJECTION_HOT_CACHE.clear()
    isolated = rollback_readback()
    duplicate["rollback_after_isolated_native_templates_cache_clear"] = isolated
    rows = amount_widgets(duplicate)
    duplicate["baseline_amount_occurrences"] = len(amount_widgets(baseline))
    duplicate["distinct_amount_occurrences"] = len({row["widgetId"] for row in rows})
    duplicate["mixed_occurrence_readonly"] = {row.get("readonly") for row in rows} >= {False, True}
    duplicate["fixture_rollback_verified"] = not isolated["native_view_contains_temporary_group"] and all(
        isolated[key] for key in (
            "temporary_view_deleted", "restored_authority_succeeded", "restored_widget_identity_and_state",
        )
    )
    if not (
        duplicate["distinct_amount_occurrences"] > len(amount_widgets(baseline))
        and duplicate["mixed_occurrence_readonly"]
        and duplicate["fixture_rollback_verified"]
    ):
        duplicate["result"] = "FAIL"
    return duplicate


def compare_payment_draft(actor, params, identity, record, other_company):
    values = {
        **params["values"], "amount": float(record.amount or 1),
        "project_id": record.project_id.id,
    }
    initial = {**params, "values": values, "changed_fields": ["project_id", "amount"]}
    initial_result = compare(actor, initial, expect_allowed=True, expected_identity=identity)
    occurrences = (initial_result["reference_authority"] or [{}])[0].get("draft_widget_states", {})
    initial_result["duplicate_fields"] = {
        name: len(rows) for name, rows in occurrences.items() if len(rows) > 1
    }
    values = {**values, "partner_id": record.partner_id.id, "amount": values["amount"] + 1}
    followup = {**params, "values": values, "changed_fields": ["partner_id", "amount"]}
    followup_result = compare(actor, followup, expect_allowed=True, expected_identity=identity)
    forged = {**followup, "values": {**values, "company_id": other_company.id}}
    forged_result = compare(actor, forged, expect_allowed=True, expected_identity=identity)
    _, baseline_facts = execute(actor, followup, authority_only=False)
    _, forged_facts = execute(actor, forged, authority_only=False)
    differences = compare_maps(baseline_facts, forged_facts)
    forged_result["different_keys_after_readonly_company"] = differences
    forged_result["forged_company_excluded"] = all(
        obs and "company_id" not in obs[0].get("draft_admitted_fields", ())
        for obs in (forged_result["reference_authority"], forged_result["candidate_authority"])
    )
    if differences or not forged_result["forged_company_excluded"]:
        forged_result["result"] = "FAIL"
    return initial_result, followup_result, forged_result


def compare_forged_state(actor, params, identity):
    model = actor[identity["model"]].with_context(ApiOnchangeHandler(actor)._request_context(params))
    record = model.browse(params.get("res_id") or [])
    persisted_before = record.state if record else None
    default_is_draft = model.default_get(["state"]).get("state") == "draft" if not record else None
    # Use legitimate draft amount input and append the forged state as both
    # a value and an explicitly changed field, as an outdated client might.
    business_fields = [field for field in params["changed_fields"] if field != "state"]
    baseline = {
        **params,
        "values": {key: value for key, value in params["values"].items() if key != "state"},
        "changed_fields": business_fields,
    }
    forged = {
        **baseline,
        "values": {**baseline["values"], "state": "approved"},
        "changed_fields": [*business_fields, "state"],
    }
    result = compare(actor, forged, expect_allowed=True, expected_identity=identity)
    _, baseline_facts = execute(actor, baseline, authority_only=False)
    _, forged_facts = execute(actor, forged, authority_only=False)
    result["different_keys_after_forged_state"] = compare_maps(baseline_facts, forged_facts)
    authority_observations = result["reference_authority"] + result["candidate_authority"]
    result["state_occurrence_readonly"] = bool(authority_observations) and all(
        (rows := item.get("draft_widget_states", {}).get("state"))
        and all(row.get("readonly") is True for row in rows)
        for item in authority_observations
    )
    result["state_excluded"] = bool(authority_observations) and all(
        "state" not in item.get("draft_admitted_fields", ()) for item in authority_observations
    ) and all(
        "state" not in (result[key].get("applied_fields") or ())
        for key in ("reference_status", "candidate_status")
    )
    if record:
        record.invalidate_recordset(["state"])
        result["persisted_state_unchanged"] = bool(persisted_before) and semantic_equal(persisted_before, record.state)
        product_state_verified = result["persisted_state_unchanged"]
    else:
        result["authoritative_create_default_is_draft"] = default_is_draft
        product_state_verified = default_is_draft
    if (
        not product_state_verified or result["different_keys_after_forged_state"]
        or not result["state_occurrence_readonly"] or not result["state_excluded"]
    ):
        result["result"] = "FAIL"
    return result


def main(shell, browser_params):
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
    if (
        not isinstance(browser_params, dict)
        or browser_params.get("model") != identity["model"]
        or browser_params.get("view_id") != identity["view_id"]
        or browser_params.get("res_id")
        or browser_params.get("include_v2_patch") is not True
        or not browser_params.get("changed_fields")
        or not isinstance(browser_params.get("values"), dict)
    ):
        return {"schema_version": 1, "result": "ERROR", "error_type": "InvalidFirstPaymentOnchangeCapture"}
    draft_initial, draft_followup, forged_draft = compare_payment_draft(finance_env, browser_params, identity, first, other.company_id)
    results = {
        "browser_first_create": compare(finance_env, browser_params, expect_allowed=True, expected_identity=identity),
        "draft_initial": draft_initial,
        "draft_followup": draft_followup,
        "unauthorized_draft_company": forged_draft,
        "unauthorized_draft_state_create": compare_forged_state(
            finance_env, {**params, "context": browser_params["context"]}, identity,
        ),
        "unauthorized_draft_state_edit": compare_forged_state(
            finance_env, {**params, "res_id": first.id}, identity,
        ),
        "revoked_amount_policy": compare_revoked_amount(shell, finance_env, params, identity),
        "duplicate_amount_occurrence": compare_duplicate_amount(shell, finance_env, params, identity),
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
        report = main(env, PAYMENT_BROWSER_ONCHANGE)
    except Exception as error:
        report = {"schema_version": 1, "result": "ERROR", "error_type": type(error).__name__}
    finally:
        env.cr.rollback()
    print(RESULT_PREFIX + json.dumps(report, sort_keys=True, separators=(",", ":")))
