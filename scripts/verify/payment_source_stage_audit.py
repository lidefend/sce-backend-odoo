"""Paired payment create measurements with existing governing fixture and native calls."""

from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core.contract_lifecycle import contract_semantic_payload
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

MODEL = "payment.request"
SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
PARAMS = {
    "source_type": "scene_contract", "scene_key": SCENE,
    "view_type": "form", "render_profile": "create", "create_initialization": True,
    "client_type": "web_pc", "delivery_profile": "full",
    "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def different_paths(before, after, parent="", limit=24):
    if digest(before) == digest(after):
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        paths = []
        for key in sorted(before.keys() | after.keys()):
            path = f"{parent}/{key}"
            if key not in before or key not in after:
                paths.append(path)
            else:
                paths.extend(different_paths(before[key], after[key], path, limit - len(paths)))
            if len(paths) >= limit:
                break
        return paths
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        paths = []
        for index, pair in enumerate(zip(before, after)):
            paths.extend(different_paths(*pair, f"{parent}/{index}", limit - len(paths)))
            if len(paths) >= limit:
                break
        return paths
    return [parent]


def run_sample(registry, uid, context, defaults, *, candidate, reject=False):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        original_dispatch = UiContractV2Handler._dispatch_native_surface_source
        original_relation = PageAssembler._inject_relation_entry_contract
        relation_ms = []

        def dispatch(actor_env, elevated, params, **options):
            if not candidate:
                options["defer_create_relations"] = False
            return original_dispatch(actor_env, elevated, params, **options)

        def relation(assembler, source, model_name="", *args, **options):
            started = perf_counter_ns()
            result = original_relation(assembler, source, model_name, *args, **options)
            if model_name == MODEL:
                relation_ms.append(round((perf_counter_ns() - started) / 1_000_000, 3))
            return result

        params = {**PARAMS, "context": defaults}
        if reject:
            params["record_id"] = 1
        with (
            patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(dispatch)),
            patch.object(PageAssembler, "_inject_relation_entry_contract", relation),
        ):
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            reply = UiContractV2Handler(actor).run({"params": params})
            elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before
        data = reply.data or {}
        if not reject and (not reply.ok or (data.get("createInitialization") or {}).get("status") != "complete"):
            raise RuntimeError(f"valid create request failed candidate={candidate}, code={reply.code}")
        payload = contract_semantic_payload(data)
        result = {
            "ok": reply.ok, "code": reply.code, "handler_ms": elapsed, "sql": sql,
            "relation_pass_ms": relation_ms, "semantic_sha256": digest(payload),
            "etag": (data.get("meta") or {}).get("etag"),
            "status": (data.get("statusContract") or {}).get("globalStatus", {}).get("pageAuth"),
        }
        cursor.rollback()
        return result, payload


if env.cr.dbname != "sc_frontend_acceptance":
    raise ValueError("expected disposable frontend acceptance database")
os.environ["SC_CREATE_INITIALIZATION_SCENE"] = SCENE
env.cr.rollback()
env.cr.execute("SET TRANSACTION READ ONLY")
finance = env["res.users"].search([("login", "=", "fixture_role_finance")])
finance.ensure_one()
fixture = env.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
company = finance.company_id.id
allowed = finance._sc_authorized_company_ids()
if company != fixture.company_id.id or company not in allowed:
    raise ValueError("fixture and finance company scopes do not match")
uid, registry = finance.id, env.registry
context = {
    "allowed_company_ids": [company, *[item for item in allowed if item != company]],
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf15-payment-create",
}
cases = {"list_entry": {}}
for name in ("project_id", "contract_id", "settlement_id"):
    target = fixture[name]
    if not target:
        raise ValueError(f"missing fixture default {name}")
    cases[name] = {f"default_{name}": target.id}
env.cr.rollback()
for candidate in (False, True):
    run_sample(registry, uid, context, {}, candidate=candidate)
observations = {}
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    observations[name] = []
    for index in range(5 if name == "list_entry" else 1):
        pair = {}
        payloads = {}
        for candidate in ((False, True) if index % 2 == 0 else (True, False)):
            key = "candidate" if candidate else "control"
            pair[key], payloads[key] = run_sample(registry, uid, context, defaults, candidate=candidate)
        observations[name].append({
            **pair,
            "parity": different_paths(payloads["control"], payloads["candidate"]),
        })
negative = {
    key: run_sample(registry, uid, context, {}, candidate=candidate, reject=True)[0]
    for key, candidate in (("control", False), ("candidate", True))
}
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf15-create-relations-pair/v1", "observations": observations,
    "new_request_with_record": negative,
}), flush=True)
