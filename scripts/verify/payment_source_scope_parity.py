"""Compare request-only subscription selection on a read-only acceptance fixture."""
from contextlib import ExitStack, nullcontext
from copy import deepcopy
import json
import os
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
    _RELATION_SEARCH_DIALOG_HOT_CACHE,
)
from odoo.addons.smart_core.core import subscription_plan_scope as plan_scope
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
PARAMS = {
    "source_type": "scene_contract", "scene_key": SCENE, "view_type": "form",
    "client_type": "web_pc", "delivery_profile": "full",
    "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def differences(left, right, path=()):
    if type(left) is not type(right):
        yield path
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys(), key=str):
            if key in left and key in right:
                yield from differences(left[key], right[key], path + (str(key),))
            else:
                yield path + (str(key),)
    elif isinstance(left, list):
        if len(left) != len(right):
            yield path
        for index, values in enumerate(zip(left, right)):
            yield from differences(*values, path + (str(index),))
    elif left != right:
        yield path


def result_facts(result):
    if isinstance(result, dict):
        if result.get("ok") is not True:
            reason = (result.get("error") or {}).get("reason_code") or "UNSPECIFIED"
            print(f"PERF10_ERROR=onchange:{reason}", flush=True)
            raise ValueError("expected successful legacy fixture operation")
        return result
    if not result.ok:
        raise ValueError(f"expected successful fixture operation; code={result.code}")
    return {"code": result.code, "data": result.data}


def exercise(registry, uid, context, record_id, baseline):
    with registry.cursor() as cursor, ExitStack() as stack:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        if baseline:
            stack.enter_context(patch.object(plan_scope, "subscription_plan_projection_scope", nullcontext))
        stack.enter_context(patch.dict(_RELATION_SEARCH_DIALOG_HOT_CACHE, clear=True))
        cases = {}
        queries = {}
        plan_queries = {}
        plan_finder = type(actor["sc.entitlement"])
        find_plan = plan_finder._find_subscription_plan
        selections = []

        def record_selection(entitlement, company, today):
            before = cursor.sql_log_count
            plan = find_plan(entitlement, company, today)
            selections.append(cursor.sql_log_count - before)
            return plan

        stack.enter_context(patch.object(plan_finder, "_find_subscription_plan", record_selection))

        def form(name, **params):
            before = cursor.sql_log_count
            selections.clear()
            result = UiContractV2Handler(actor).run({"params": {**PARAMS, **params}})
            cases[name] = result_facts(result)
            queries[name] = cursor.sql_log_count - before
            plan_queries[name] = {"calls": len(selections), "sql": sum(selections)}
            return result.data

        form("legacy_create", render_profile="create")
        created = form("initialized_create", render_profile="create", create_initialization=True)
        if created.get("createInitialization", {}).get("status") != "complete":
            raise ValueError("create initialization did not complete")
        active = created["sceneEnvelope"]["nativeTarget"]
        view_id = created["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
        form("existing_readonly", render_profile="readonly", record_id=record_id)
        form("existing_edit", render_profile="edit", record_id=record_id)
        cursor.rollback()

    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        result = ApiOnchangeHandler(actor).run({"params": {
            "model": "payment.request",
            "view_id": view_id,
            "values": {"amount": 17.5},
            "changed_fields": ["amount"],
            "include_v2_patch": True,
            "scene_key": SCENE,
            "context": {
                **context, "active_action_id": active["actionId"], "active_menu_id": active["menuId"],
            },
        }})
        cases["amount_onchange"] = result_facts(result)
        cursor.rollback()
    return cases, queries, plan_queries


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
uid, record_id = finance.id, fixture.id
context = {
    "allowed_company_ids": [company_id, *[item for item in allowed if item != company_id]],
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf10-scope-parity",
}
env.cr.rollback()
exercise(env.registry, uid, context, record_id, True)
baseline, original_sql, baseline_plans = exercise(env.registry, uid, context, record_id, True)
candidate, candidate_sql, candidate_plans = exercise(env.registry, uid, context, record_id, False)
wire_paths = [".".join(path) for path in differences(baseline, candidate)]
proof = {
    "differences": wire_paths,
    "cases": list(baseline),
    "baseline_sql": original_sql, "candidate_sql": candidate_sql,
    "baseline_plan_queries": baseline_plans, "candidate_plan_queries": candidate_plans,
    "delivery_equivalent": not wire_paths
        and candidate_plans["initialized_create"]["calls"] < baseline_plans["initialized_create"]["calls"],
}
print("PERF10_SCOPE_RESULT=" + json.dumps(proof), flush=True)
