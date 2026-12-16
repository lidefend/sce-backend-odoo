"""Run only in the disposable frontend acceptance shell."""

import json
from unittest.mock import patch

from odoo import api
from odoo.tools import date_utils
from odoo.addons.smart_core.core import unified_page_contract_v2_assembler as assembler
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    published_native_scene_rows,
    published_route_authority,
)
from odoo.addons.smart_core.handlers import ui_contract_v2 as handler
from odoo.addons.smart_construction_scene.handlers.scenario_activation import _catalog
from odoo.addons.smart_construction_scene.services.business_scene_enablement import menu_key
from odoo.addons.smart_construction_scene.services.tenant_scene_activation import write_tenant_enablement


RESULT = "PAYMENT_CREATE_STRUCTURE_JSON="
MENU = "smart_construction_core.menu_sc_user_payment_apply"



class RollbackCase(Exception):
    """Roll back each fixture mutation independently."""


def difference_paths(left, right, path="$"):
    if type(left) is not type(right):
        return [path]
    if isinstance(left, dict):
        return [
            difference
            for key in sorted(left.keys() | right.keys())
            for difference in (
                [f"{path}.{key}"] if key not in left or key not in right
                else difference_paths(left[key], right[key], f"{path}.{key}")
            )
        ]
    if isinstance(left, list):
        if len(left) != len(right):
            return [path]
        return [difference for i, pair in enumerate(zip(left, right))
                for difference in difference_paths(pair[0], pair[1], f"{path}[{i}]")]
    return [] if left == right else [path]


def values_at(node, key):
    if isinstance(node, dict):
        for name, value in node.items():
            if name == key:
                yield value
            yield from values_at(value, key)
    elif isinstance(node, list):
        for value in node:
            yield from values_at(value, key)


def contract_payload(result):
    payload = {key: value for key, value in (result.data or {}).items() if key != "meta"}
    # Compare what the HTTP serializer delivers. Dates and tuple domain terms
    # become JSON strings and arrays; boolean, number, null and absence remain distinct.
    return json.loads(json.dumps(payload, default=date_utils.json_default))


def etag(result):
    return (result.data or {}).get("meta", {}).get("etag") or result.meta.get("etag")


def read_contract(actor, params, current_etag=""):
    request = handler.UiContractV2Handler(actor)
    with patch.object(request, "_headers", return_value={"If-None-Match": current_etag}):
        return request.handle({"params": params})


def compare_live(actor, params, baseline, reads, check_live):
    # Hold the pre-mutation ETag. A meaningful fixture change must return 200.
    compared_start = len(reads)
    observed = read_contract(actor, params, etag(baseline) or "")
    repeat = read_contract(actor, params)
    warm_probe = reads[compared_start:] or None
    assemble = handler.assemble_unified_page_contract_v2

    def recompile_structure(source, **kwargs):
        plan = kwargs.get("native_layout_structure")
        if plan is not None:
            plan["previous"] = {}
        return assemble(source, **kwargs)

    with patch.object(handler, "assemble_unified_page_contract_v2", recompile_structure):
        structure_only = read_contract(actor, params)
    structure_differences = difference_paths(contract_payload(repeat), contract_payload(structure_only))
    equal_structure = (
        repeat.ok == structure_only.ok and repeat.code == structure_only.code
        and repeat.error == structure_only.error and not structure_differences
        and etag(repeat) == etag(structure_only)
    )
    handler.CONTRACT_PROJECTION_HOT_CACHE.clear()
    with patch.object(handler, "get_runtime_source_asset", return_value=None):
        forced = read_contract(actor, params)
    differences = difference_paths(contract_payload(observed), contract_payload(forced))
    warm_differences = difference_paths(contract_payload(repeat), contract_payload(forced))
    live = check_live(observed, forced)
    etag_fresh = bool(observed.ok and etag(observed) and etag(observed) != etag(baseline))
    equal_result = (
        observed.ok == forced.ok and observed.code == forced.code
        and observed.error == forced.error and not differences
        and repeat.ok == forced.ok and repeat.code == forced.code
        and repeat.error == forced.error and not warm_differences
        and etag(observed) == etag(repeat) == etag(forced)
    )
    return {
        "result": "PASS" if live and equal_structure and equal_result and (not observed.ok or etag_fresh) else "FAIL",
        "live_fact_observed": live, "status": observed.code or 200, "equal_result": equal_result,
        "forced_status": forced.code or 200, "etag_changed": etag_fresh,
        "difference_count": len(differences), "first_difference_paths": differences[:20],
        "warm_difference_count": len(warm_differences), "warm_difference_paths": warm_differences[:20],
        "structure_only_equal": equal_structure, "structure_only_difference_paths": structure_differences[:20],
        "observed_structure": warm_probe,
    }


def runtime_differential(shell, actor, params, reads, payment, action):
    def compare(target=actor, **changes):
        return read_contract(target, {**params, **changes})

    def in_savepoint(operation):
        try:
            with shell.cr.savepoint():
                result = operation()
                raise RollbackCase
        except RollbackCase:
            return result
        except Exception as error:
            return {"result": "ERROR", "error_type": type(error).__name__}
        finally:
            shell.registry.clear_cache()
            shell.registry.clear_cache("templates")
            handler.CONTRACT_PROJECTION_HOT_CACHE.clear()

    baseline = compare()
    base_payload = contract_payload(baseline)
    if not baseline.ok or not etag(baseline):
        raise ValueError("payment create baseline unavailable")
    source = base_payload["dataContract"]["dataMeta"]["sourceContext"]
    form_view = shell["ir.ui.view"].browse(source["formViewId"]).exists()
    cases = {}

    change_defaults = {**params, "context": {"default_amount": 73.25, "search_default_type_pay": 1}}
    cases["request_defaults_and_context"] = compare_live(
        actor, change_defaults, baseline, reads,
        lambda observed, _: observed.ok
        and observed.data["dataContract"]["mainData"].get("amount") == 73.25
        and observed.data["dataContract"]["dataMeta"]["sourceContext"]["context"].get("default_amount") == 73.25,
    )

    def revoke_field():
        original = compare()
        shell["ui.form.field.policy"].sudo().create({
            "model": payment._name, "field_name": "amount", "action_id": action.id,
            "view_id": form_view.id, "company_id": actor.company.id, "active": True, "visible": False,
        })
        shell.flush_all()

        def observe(result, _reference):
            def statuses(contract):
                layout = contract["layoutContract"]["containerTree"]
                widget_ids = {
                    widget.get("widgetId")
                    for widgets in values_at(layout, "widgetList") if isinstance(widgets, list)
                    for widget in widgets if isinstance(widget, dict)
                    and (widget.get("fieldCode") == "amount"
                         or (widget.get("fieldDescriptor") or {}).get("name") == "amount")
                }
                return [row for row in contract["statusContract"]["widgetStatus"]
                        if row.get("widgetId") in widget_ids]
            before = statuses(original.data)
            after = statuses(result.data) if result.ok else []
            return bool(result.ok and before and any(row.get("visible") is not False for row in before)
                        and (not after or all(row.get("visible") is False for row in after)))

        return compare_live(actor, params, original, reads, observe)

    cases["live_field_policy"] = in_savepoint(revoke_field)

    def extend_view(view, body):
        shell["ir.ui.view"].sudo().create({
            "name": "perf03.dynamic-validation", "model": view.model, "type": view.type,
            "inherit_id": view.id, "priority": 99, "arch_db": body,
        })
        shell.flush_all()

    def change_form_structure():
        original = compare()
        extend_view(
            form_view, '<xpath expr="//sheet" position="inside">'
            '<group name="perf03_dynamic_group" string="PERF03 Dynamic Group">'
            '<field name="amount" invisible="1"/></group>'
            '</xpath>',
        )
        return compare_live(actor, params, original, reads, lambda observed, _: observed.ok and
                            "PERF03 Dynamic Group" in set(values_at(observed.data, "label")))

    cases["original_form_view"] = in_savepoint(change_form_structure)

    def change_relation_search():
        original = compare()
        tokens = {
            row["view_id"]: row["view_token"]
            for row in values_at(original.data or {}, "execution")
            if isinstance(row, dict) and row.get("available") and row.get("view_token") and row.get("view_id")
        }
        if not tokens:
            return {"result": "FAIL", "observation": "NO_LIVE_TARGET_SEARCH_VIEW"}
        view = shell["ir.ui.view"].browse(next(iter(tokens)))
        extend_view(
            view, '<xpath expr="//search" position="inside"><filter name="perf03_dynamic_search" '
            'string="PERF03 Dynamic Search" domain="[]"/></xpath>',
        )
        return compare_live(actor, params, original, reads, lambda observed, _: observed.ok and any(
            isinstance(row, dict) and row.get("view_id") == view.id
            and bool(row.get("view_token")) and row.get("view_token") != tokens[view.id]
            and "PERF03 Dynamic Search" in set(values_at(row, "label"))
            for row in values_at(observed.data, "execution")
        ))

    cases["target_search_view"] = in_savepoint(change_relation_search)

    def revoke_scene():
        original = compare()
        actor_company = actor.company.id
        keys = {
            menu_key(row["scene_key"], MENU)
            for row in _catalog(actor, actor_company)["business_scenarios"]
            if any(menu["menu_xmlid"] == MENU for menu in row["menus"])
        }
        if not keys:
            return {"result": "FAIL", "observation": "NO_TARGET_SCENE_PLACEMENT"}
        for key in keys:
            write_tenant_enablement(shell, actor_company, key, False)
        return compare_live(actor, params, original, reads, lambda observed, reference: (
            not observed.ok and observed.code == 409 and not reference.ok and reference.code == 409
            and "SCENE_NATIVE_TARGET_INVALID" in str((observed.error or {}).get("message") or "")
        ))

    cases["live_scene_revocation"] = in_savepoint(revoke_scene)

    other_company = (actor.user.company_ids - actor.company)[:1]
    if other_company:
        other = api.Environment(shell.cr, actor.uid, {**actor.context, "allowed_company_ids": [other_company.id]})
        cases["company_switch"] = compare_live(
            other, params, compare(), reads, lambda observed, _: (
                (not observed.ok and observed.code == 403)
                or observed.ok and (observed.data.get("sceneEnvelope") or {}).get("identity", {}).get("key") == params["scene_key"]
            ),
        )
    else:
        cases["company_switch"] = {"result": "FAIL", "observation": "NO_OTHER_AUTHORIZED_COMPANY"}
    return cases

def main(shell):
    if shell.cr.dbname != "sc_frontend_acceptance":
        raise ValueError("not the disposable frontend acceptance database")
    payment = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    menu = shell.ref(MENU)
    action = menu.action
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    actor = api.Environment(shell.cr, finance.id, {"allowed_company_ids": [payment.company_id.id], "lang": "zh_CN"})
    scene_key = "entry." + MENU
    admitted = published_native_scene_rows(published_route_authority(actor), scene_key).get((menu.id, action.id))
    if actor.su or not admitted or admitted.get("model") != payment._name:
        raise ValueError("published payment fixture unavailable")

    params = {
        "source_type": "scene_contract", "scene_key": scene_key, "view_type": "form",
        "render_profile": "create", "delivery_profile": "full", "client_type": "web_pc",
        "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    assembly = handler.assemble_unified_page_contract_v2
    reads = []

    def observe(source, **kwargs):
        plan = kwargs.get("native_layout_structure")
        with patch.object(assembler, "_native_container_identity", wraps=assembler._native_container_identity) as compile_identity:
            result = assembly(source, **kwargs)
        previous, current = (plan["previous"], plan["current"]) if plan else ({}, {})
        reads.append({
            "previous_nodes": len(previous), "produced_nodes": len(current),
            "matched_nodes": sum(previous.get(path) == node for path, node in current.items()),
            "compiled_nodes": compile_identity.call_count,
        })
        return result

    handler.CONTRACT_PROJECTION_HOT_CACHE.clear()
    samples = []
    baseline_etag = ""
    with patch.object(handler, "assemble_unified_page_contract_v2", observe):
        for _ in range(3):
            request = handler.UiContractV2Handler(actor)
            with patch.object(request, "_headers", return_value={"If-None-Match": baseline_etag}):
                result = request.handle({"params": params})
            if not result.ok:
                return {"result": "FAIL", "observation": "PAYMENT_REQUEST_REJECTED", "status": result.code}
            etag = (result.data or {}).get("meta", {}).get("etag") or result.meta.get("etag")
            if not baseline_etag:
                baseline_etag = etag
            samples.append({
                "status": result.code or 200, "same_etag": bool(etag and etag == baseline_etag),
                "assembly": reads.pop(0) if reads else None,
                "handler_elapsed_ms": result.meta.get("elapsed_ms"),
                "handler_stages_ms": (result.meta.get("projection_cache") or {}).get("stages_ms"),
            })
    cold = samples[0]["assembly"] or {}
    warm = [row["assembly"] or {} for row in samples[1:]]
    success = (
        [row["status"] for row in samples] == [200, 304, 304]
        and all(row["same_etag"] for row in samples)
        and cold.get("previous_nodes") == 0 and cold.get("compiled_nodes", 0) > 0
        and all(row.get("previous_nodes") == row.get("produced_nodes") == row.get("matched_nodes") == cold.get("produced_nodes")
                and row.get("compiled_nodes") == 0 for row in warm)
    )
    with patch.object(handler, "assemble_unified_page_contract_v2", observe):
        differential = runtime_differential(shell, actor, params, reads, payment, action)
    success = success and all(row["result"] == "PASS" for row in differential.values())
    return {"result": "PASS" if success else "FAIL", "samples": samples, "differential": differential,
            "scene": scene_key, "action_id": action.id, "menu_id": menu.id, "company_id": actor.company.id}


if "env" in globals():
    try:
        report = main(env)
    except Exception as error:
        report = {"result": "ERROR", "error_type": type(error).__name__}
    finally:
        env.cr.rollback()
    print(RESULT + json.dumps(report, sort_keys=True))
