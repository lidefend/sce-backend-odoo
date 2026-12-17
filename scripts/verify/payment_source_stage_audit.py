"""Compare full delivery projection with exact semantic and authority evidence."""

from contextlib import ExitStack
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.core import unified_page_contract_v2_delivery_requirements as requirements
from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module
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


def run_sample(registry, uid, context, defaults, *, candidate):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        original_trim = handler_module.trim_unified_page_contract_v2
        original_seal = handler_module._authority.seal_runtime_contract
        validation = requirements.validate_contract_v2_delivery_requirements
        trim_ms = []
        validation_ms = []
        seal_ms = []

        def trim(contract, **options):
            started = perf_counter_ns()
            result = original_trim(contract, **{**options, "reuse_request_layout": candidate})
            trim_ms.append(round((perf_counter_ns() - started) / 1_000_000, 3))
            return result

        def validate(contract):
            started = perf_counter_ns()
            result = validation(contract)
            validation_ms.append(round((perf_counter_ns() - started) / 1_000_000, 3))
            return result

        def seal(owner, contract, source, *args, **options):
            started = perf_counter_ns()
            result = original_seal(owner, contract, source, *args, **options)
            seal_ms.append(round((perf_counter_ns() - started) / 1_000_000, 3))
            return result

        with ExitStack() as stack:
            stack.enter_context(patch.object(handler_module, "trim_unified_page_contract_v2", trim))
            stack.enter_context(patch.object(requirements, "validate_contract_v2_delivery_requirements", validate))
            stack.enter_context(patch.object(handler_module._authority, "validate_contract_v2_delivery_requirements", validate))
            stack.enter_context(patch.object(handler_module._authority, "seal_runtime_contract", seal))
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            reply = UiContractV2Handler(actor).run({"params": {**PARAMS, "context": defaults}})
            elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before

        data = reply.data or {}
        if not reply.ok or (data.get("createInitialization") or {}).get("status") != "complete":
            raise RuntimeError(f"valid create request failed, candidate={candidate}, code={reply.code}")
        if len(trim_ms) != 1 or len(seal_ms) != 1:
            raise RuntimeError("expected exactly one full delivery and seal")
        meta = data.get("meta") or {}
        source_sha = ((meta.get("lifecycle") or {}).get("generation") or {}).get("sourceSha256")
        payload = contract_semantic_payload(data)
        result = {
            "handler_ms": elapsed, "sql": sql, "trim_ms": trim_ms[0],
            "requirements_ms": validation_ms, "seal_ms": seal_ms[0],
            "stages": (reply.meta.get("projection_cache") or {}).get("stages_ms") or {},
            "semantic_sha256": digest(payload), "etag": meta.get("etag"), "source_sha256": source_sha,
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
        pair, payloads = {}, {}
        for candidate in ((True, False) if index % 2 else (False, True)):
            mode = "candidate" if candidate else "control"
            pair[mode], payloads[mode] = run_sample(registry, uid, context, defaults, candidate=candidate)
        pair["parity"] = different_paths(payloads["control"], payloads["candidate"])
        observations[name].append(pair)
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf19-full-form-delivery-pair/v1", "observations": observations,
}), flush=True)
