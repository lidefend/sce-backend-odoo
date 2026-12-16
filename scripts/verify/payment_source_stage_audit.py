"""Measure layout copy scheduling and a read-only replay ceiling in the same fixture."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.core import unified_page_contract_v2_assembler as assembly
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


def run_sample(registry, uid, context, defaults, *, mode, reference=None):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        original_native_form = assembly._assemble_native_form_projection
        original_normalize = assembly._normalize_native_layout_nodes
        original_copy = assembly._copy_native_layout_node
        captures = []
        layouts = []
        native_form_calls = []
        compiled_form = None
        copy_count = 0

        def copy_node(row, node_type):
            nonlocal copy_count
            copy_count += 1
            if mode == "control":
                return deepcopy(row)
            return original_copy(row, node_type)

        def normalize(rows, fields, **opts):
            if not opts.get("root_level", True) or opts.get("model") != MODEL:
                return original_normalize(rows, fields, **opts)
            started = perf_counter_ns()
            status_lists = (opts["container_status"], opts["widget_status"])
            starts = [len(status) for status in status_lists]
            hit = False
            if mode in {"capture", "replay"}:
                identity = digest({
                    "rows": rows, "fields": fields,
                    "inputs": {k: v for k, v in opts.items() if k not in {"container_status", "widget_status"}},
                })
                if mode == "replay":
                    if reference and identity == reference["layout"][0]:
                        result, statuses = deepcopy(reference["layout"][1])
                        for target, values in zip(status_lists, statuses):
                            target.extend(values)
                        hit = True
            if not hit:
                result = original_normalize(rows, fields, **opts)
            if mode == "capture":
                # The saved fixture value includes live status. It is a read-only
                # lower-work experiment, not a production structure cache.
                deltas = [status[start:] for status, start in zip(status_lists, starts)]
                captures.append((identity, deepcopy((result, deltas))))
            layouts.append({
                "ms": round((perf_counter_ns() - started) / 1_000_000, 3),
                "replayed": hit,
            })
            return result

        def native_form(source, *, client_type, request_id, fact_env=None):
            nonlocal compiled_form
            started = perf_counter_ns()
            replayed = False
            if mode in {"capture", "replay_v2_source"}:
                identity = digest({
                    "source": source, "client_type": client_type, "request_id": request_id,
                    "actor": [fact_env.uid, fact_env.su, fact_env.company.id, fact_env.companies.ids],
                })
                if mode == "replay_v2_source" and identity == reference["assembled"][0]:
                    result = deepcopy(reference["assembled"][1])
                    replayed = True
            if not replayed:
                result = original_native_form(source, client_type=client_type, request_id=request_id, fact_env=fact_env)
            if mode == "capture":
                compiled_form = (identity, deepcopy(result))
            native_form_calls.append({
                "ms": round((perf_counter_ns() - started) / 1_000_000, 3), "replayed": replayed,
            })
            return result

        with (
            patch.object(assembly, "_copy_native_layout_node", copy_node),
            patch.object(assembly, "_assemble_native_form_projection", native_form),
            patch.object(assembly, "_normalize_native_layout_nodes", normalize),
        ):
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            reply = UiContractV2Handler(actor).run({"params": {**PARAMS, "context": defaults}})
            elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before
        data = reply.data or {}
        if not reply.ok or (data.get("createInitialization") or {}).get("status") != "complete":
            raise RuntimeError(f"valid create request failed in {mode}, code={reply.code}")
        if len(native_form_calls) != 1 or len(layouts) != (0 if native_form_calls[0]["replayed"] else 1):
            raise RuntimeError(f"unexpected native V2 form or layout execution count in {mode}")
        payload = contract_semantic_payload(data)
        result = {
            "handler_ms": elapsed, "sql": sql, "layout": layouts[0] if layouts else None,
            "native_form": native_form_calls[0], "copied_nodes": copy_count,
            "stages": (reply.meta.get("projection_cache") or {}).get("stages_ms") or {},
            "semantic_sha256": digest(payload), "etag": (data.get("meta") or {}).get("etag"),
        }
        cursor.rollback()
        return result, payload, {"layout": captures[0], "assembled": compiled_form} if captures else None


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
observations = {}
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    _, _, reference = run_sample(registry, uid, context, defaults, mode="capture")
    if not reference:
        raise RuntimeError("layout capture was not produced")
    observations[name] = []
    for index in range(5 if name == "list_entry" else 1):
        pair, payloads = {}, {}
        order = ("control", "candidate", "replay", "replay_v2_source")
        order = order[index % len(order):] + order[:index % len(order)]
        if index % 2:
            order = tuple(reversed(order))
        for mode in order:
            pair[mode], payloads[mode], _ = run_sample(registry, uid, context, defaults, mode=mode, reference=reference)
        for mode in ("candidate", "replay", "replay_v2_source"):
            pair[mode]["parity"] = different_paths(payloads["control"], payloads[mode])
        observations[name].append(pair)
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf18-native-form-layout-pair/v1", "observations": observations,
}), flush=True)
