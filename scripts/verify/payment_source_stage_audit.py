"""Replay list-produced Form structure before current-request runtime filtering."""

from copy import deepcopy
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
MODEL = "payment.request"
PARAMS = {
    "source_type": "scene_contract", "scene_key": SCENE,
    "client_type": "web_pc", "delivery_profile": "full",
    "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def stable_wire(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))


def entry_identity(config):
    return (
        config.model, config.view_type, config.source_view_id.id,
        config.env.uid, config.env.su, config.env.company.id, config.env.companies.ids,
        dict(config.env.context),
    )


def run_request(registry, uid, context, *, list_request=False, reference=None):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        config_type = type(actor["app.view.config"])
        original_filter = config_type._runtime_filter
        original_build = config_type.build_final_contract
        captured = []
        reused = []
        scope_mismatches = []

        def capture(config, parsed, model_name, check_model_acl=False):
            if model_name == MODEL and config.view_type == "form":
                captured.append((entry_identity(config), deepcopy(parsed)))
            return original_filter(config, parsed, model_name, check_model_acl=check_model_acl)

        def replay(config, subject=None, action_id=None, menu_id=None, ctx=None, check_model_acl=False):
            if config.model == MODEL and config.view_type == "form":
                key = entry_identity(config)
                match = next((value for identity, value in reference if identity == key), None)
                if match is not None:
                    reused.append(config.source_view_id.id)
                    return capture(config, deepcopy(match), MODEL, check_model_acl=check_model_acl)
                if reference:
                    expected_context = reference[0][0][-1]
                    actual_context = key[-1]
                    scope_mismatches.append({
                        "view_matches": reference[0][0][2] == key[2],
                        "context_keys": sorted(
                            name for name in expected_context.keys() | actual_context.keys()
                            if name not in expected_context or name not in actual_context
                            or expected_context[name] != actual_context[name]
                        ),
                    })
            return original_build(
                config, subject=subject, action_id=action_id, menu_id=menu_id,
                ctx=ctx, check_model_acl=check_model_acl,
            )

        query = {"view_type": "tree"} if list_request else {
            "view_type": "form", "render_profile": "create", "create_initialization": True,
        }
        before = cursor.sql_log_count
        started = perf_counter_ns()
        with patch.object(config_type, "_runtime_filter", capture):
            if reference is None:
                result = UiContractV2Handler(actor).run({"params": {**PARAMS, **query}})
            else:
                with patch.object(config_type, "build_final_contract", replay):
                    result = UiContractV2Handler(actor).run({"params": {**PARAMS, **query}})
        elapsed = (perf_counter_ns() - started) / 1_000_000
        if not result.ok:
            raise ValueError(f"request {query['view_type']} failed with {result.code}")
        if not list_request and result.data.get("createInitialization", {}).get("status") != "complete":
            raise ValueError("initialization did not run")
        stats = {
            "handler_ms": round(elapsed, 3),
            "sql": cursor.sql_log_count - before,
            "fresh_runtime_filters": len(captured),
            "reused_views": reused,
            "scope_mismatches": scope_mismatches,
        }
        cursor.rollback()
        return result.data, stats, captured


if env.cr.dbname != "sc_frontend_acceptance":
    raise ValueError("expected disposable frontend acceptance database")
os.environ["SC_CREATE_INITIALIZATION_SCENE"] = SCENE
env.cr.rollback()
env.cr.execute("SET TRANSACTION READ ONLY")
finance = env["res.users"].search([("login", "=", "fixture_role_finance")])
finance.ensure_one()
fixture = env.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
company_id = finance.company_id.id
allowed = finance._sc_authorized_company_ids()
if company_id != fixture.company_id.id or company_id not in allowed:
    raise ValueError("fixture and finance company scopes do not match")
registry, uid = env.registry, finance.id
context = {
    "allowed_company_ids": [company_id, *[item for item in allowed if item != company_id]],
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf10-list-form-structure",
}
env.cr.rollback()
collection, _, reference = run_request(registry, uid, context, list_request=True)
run_request(registry, uid, context)
pairs = []
for index in range(5):
    cases = {}
    for name in ("baseline", "reuse") if index % 2 == 0 else ("reuse", "baseline"):
        data, stats, _ = run_request(registry, uid, context, reference=reference if name == "reuse" else None)
        cases[name] = (data, stats)
    left, baseline = cases["baseline"]
    right, reuse = cases["reuse"]
    pairs.append({
        "baseline": baseline, "reuse": reuse,
        "delivery_equivalent": stable_wire(left) == stable_wire(right),
        "differing_top_level_keys": sorted(
            key for key in left.keys() | right.keys() if stable_wire(left.get(key)) != stable_wire(right.get(key))
        ),
    })

print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf10-list-produced-form-structure/v1",
    "list_view": collection["pageInfo"]["viewType"],
    "list_form_catalogue": [
        row["viewId"] for row in collection["nativeActionContract"]["viewSet"]["orderedViews"]
        if row["viewType"] == "form"
    ],
    "list_pre_filter_form_views": sorted({identity[2] for identity, _ in reference}),
    "pairs": pairs,
}), flush=True)
