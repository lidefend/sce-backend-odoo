"""Read-only source demand ablation for an initialized payment form."""

from contextlib import ExitStack
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from types import SimpleNamespace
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


def run_sample(registry, uid, context, defaults, *, mode):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        original_dispatch = UiContractV2Handler._dispatch_native_surface_source
        original_view_scope = PageAssembler._include_configured_orchestrated_view_types
        original_defaults = PageAssembler._inject_create_defaults
        search_model = type(actor["app.search.config"])
        report_model = type(actor["app.report.config"])
        original_search = search_model._generate_from_search
        original_report = report_model._generate_from_reports
        exclusions = []
        source_stages = []

        def view_scope(assembler, view_types, *, model_name="", action_id=None):
            if model_name == MODEL and assembler.normalize_view_types(view_types) == ["form"]:
                exclusions.append("inactive_view_projection")
                return ["form"]
            return original_view_scope(assembler, view_types, model_name=model_name, action_id=action_id)

        def without_source_defaults(assembler, data, model_name="", render_profile=""):
            if model_name == MODEL and render_profile == "create":
                exclusions.append("source_defaults")
                return None
            return original_defaults(assembler, data, model_name=model_name, render_profile=render_profile)

        def search_identity_only(config, model_name, *args, **kwargs):
            if model_name == MODEL:
                exclusions.append("collection_search")
                return SimpleNamespace(
                    version=0, get_search_contract=lambda **opts: {
                        "nativeIdentity": opts["native_identity"],
                    },
                )
            return original_search(config, model_name, *args, **kwargs)

        def without_reports(config, model_name, *args, **kwargs):
            if model_name == MODEL:
                exclusions.append("report_catalogue")
                return SimpleNamespace(version=0, get_report_contract=lambda **opts: [])
            return original_report(config, model_name, *args, **kwargs)

        def dispatch(actor_env, elevated, params, **options):
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            data, meta = original_dispatch(actor_env, elevated, params, **options)
            source_stages.append({
                "ms": round((perf_counter_ns() - started) / 1_000_000, 3),
                "sql": cursor.sql_log_count - sql_before,
                "view_types": sorted(data.get("views") or {}),
            })
            return data, meta

        cuts = {
            "active_form": [(PageAssembler, "_include_configured_orchestrated_view_types", view_scope)],
            "source_defaults": [(PageAssembler, "_inject_create_defaults", without_source_defaults)],
            "collection_search": [(search_model, "_generate_from_search", search_identity_only)],
            "report_catalogue": [(report_model, "_generate_from_reports", without_reports)],
        }
        selected = [step for cut in cuts.values() for step in cut] if mode == "combined" else cuts.get(mode, [])
        with ExitStack() as stack:
            stack.enter_context(patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(dispatch)))
            for owner, method, replacement in selected:
                stack.enter_context(patch.object(owner, method, replacement))
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            reply = UiContractV2Handler(actor).run({"params": {**PARAMS, "context": defaults}})
            elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before
        data = reply.data or {}
        initialized = (data.get("createInitialization") or {}).get("status") == "complete"
        if mode == "control" and (not reply.ok or not initialized):
            raise RuntimeError(f"baseline create failed: code={reply.code}")
        payload = contract_semantic_payload(data)
        result = {
            "ok": reply.ok, "code": reply.code, "initialized": initialized,
            "handler_ms": elapsed, "sql": sql, "source": source_stages, "exclusions": exclusions,
            "semantic_sha256": digest(payload), "etag": (data.get("meta") or {}).get("etag"),
            "page_auth": (data.get("statusContract") or {}).get("globalStatus", {}).get("pageAuth"),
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
modes = ("active_form", "source_defaults", "collection_search", "report_catalogue", "combined")
for mode in ("control", *modes):
    run_sample(registry, uid, context, {}, mode=mode)
observations = {}
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    observations[name] = []
    for index in range(5 if name == "list_entry" else 1):
        order = ("control", *modes)
        if index % 2:
            order = tuple(reversed(order))
        rows, payloads = {}, {}
        for mode in order:
            rows[mode], payloads[mode] = run_sample(registry, uid, context, defaults, mode=mode)
        control = payloads["control"]
        for mode in modes:
            candidate = payloads[mode]
            rows[mode]["different_sections"] = sorted(
                key for key in control.keys() | candidate.keys()
                if key not in control or key not in candidate or digest(control[key]) != digest(candidate[key])
            )
            rows[mode]["sample_paths"] = different_paths(control, candidate)
        observations[name].append(rows)
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf17-payment-create-source-demand/v1", "observations": observations,
}), flush=True)
