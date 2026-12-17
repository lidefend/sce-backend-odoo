"""Isolate relation dialog presentation from live relation search authority."""

from contextlib import ExitStack
from copy import deepcopy
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core import native_relation_search
from odoo.addons.smart_core.core.http_result_policy import normalize_result_shape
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


def preserve_execution(value):
    if isinstance(value, list):
        return [preserve_execution(item) for item in value]
    if not isinstance(value, dict):
        return value
    return {
        key: (
            {name: child[name] for name in ("execution",) if name in child}
            if key == "search_dialog" and isinstance(child, dict)
            else preserve_execution(child)
        )
        for key, child in value.items()
    }


def dialogs(contract):
    eligible = {}
    occurrences = []
    for node in native_relation_search._relation_fields(contract):
        info = node.get("fieldInfo") or {}
        entry = info.get("relation_entry") or info.get("relationEntry") or {}
        dialog = entry.get("search_dialog")
        if not isinstance(dialog, dict):
            continue
        spec = dialog.get("execution") or {}
        source = spec.get("source") or {}
        occurrences.append(dialog)
        if spec.get("available") and source.get("field"):
            eligible.setdefault(source["field"], (entry, dialog))
    return eligible, occurrences


def run_sample(registry, uid, context, defaults, *, deferred=False, search=None):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        original_dialog = PageAssembler._build_relation_search_dialog_contract
        original_source = native_relation_search._load_source
        production = []
        resolved = []
        presentation_differences = []

        def build_dialog(owner, relation, model_name=""):
            started = perf_counter_ns()
            result = (
                {"presentation": "deferred"} if deferred and search is None
                else original_dialog(owner, relation, model_name)
            )
            production.append((round((perf_counter_ns() - started) / 1_000_000, 3), bool(result)))
            return result

        def load_source(handler, source, model, params, effective_context):
            result = original_source(handler, source, model, params, effective_context)
            _, parent, _, entry, spec = result
            published = entry["search_dialog"]
            if deferred and search["params"]["relation_search"]["view_token"] == spec["view_token"]:
                # Deliberately produce the selected presentation even if the source
                # lookup hit a warm projection containing an eager presentation.
                rebuilt = build_dialog(PageAssembler(parent.env), model, model_name=parent._name)
                presentation = {**rebuilt, "execution": spec}
                if presentation["read_fields"] != search["params"]["fields"]:
                    raise RuntimeError("selected presentation changed the query field set")
                resolved.append(presentation)
                presentation_differences.append({
                    "relative_to_current_source": different_paths(published, presentation),
                    "relative_to_initial_eager_delivery": different_paths(search["eager_dialog"], presentation),
                    "display": different_paths(
                        {name: published.get(name) for name in ("columns", "read_fields", "order", "limit", "search")},
                        {name: presentation.get(name) for name in ("columns", "read_fields", "order", "limit", "search")},
                    ),
                })
            else:
                resolved.append(published)
            return result

        with ExitStack() as stack:
            stack.enter_context(patch.object(PageAssembler, "_build_relation_search_dialog_contract", build_dialog))
            if search:
                stack.enter_context(patch.object(native_relation_search, "_load_source", load_source))
            handler = UiContractV2Handler(actor)
            sql_before, started = cursor.sql_log_count, perf_counter_ns()
            if search:
                reply = handler.execute_intent("api.data", payload={"params": search["params"]}, context=context)
            else:
                reply = handler.run({"params": {**PARAMS, "context": defaults}})
            elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before

        wire = normalize_result_shape(reply)
        data = wire.get("data") or {}
        error = wire.get("error") or {}
        evidence = {
            "handler_ms": elapsed, "sql": sql,
            "dialog_production_calls": len(production),
            "dialog_production_ms": round(sum(row[0] for row in production), 3),
            "dialog_results": sum(row[1] for row in production),
            "ok": wire.get("ok"), "error_code": error.get("code") or wire.get("code"),
            "reason_code": error.get("reason_code"),
        }
        if search:
            evidence.update(
                response_sha256=digest(contract_semantic_payload(data)),
                live_dialog_sha256=[digest(item) for item in resolved],
                presentation_differences=presentation_differences,
                rows=len(data.get("records") or []),
            )
        elif wire.get("ok") and (data.get("createInitialization") or {}).get("status") == "complete":
            _, occurrences = dialogs(data)
            evidence.update(
                contract_bytes=len(json.dumps(data, default=str, ensure_ascii=False).encode()),
                executable_dialogs=sum(bool((item.get("execution") or {}).get("available")) for item in occurrences),
                detailed_dialogs=sum(bool(item.get("columns")) for item in occurrences),
                dialog_occurrences=len(occurrences),
            )
        else:
            raise RuntimeError(f"initialized create failed: {evidence}")
        cursor.rollback()
        return evidence, data


def search_sample(registry, uid, context, candidate_entry, control_dialog, *, deferred, stale=False):
    entry, dialog = candidate_entry
    spec = dialog["execution"]
    params = {
        "op": "list", "model": entry.get("relation_model") or entry.get("model"),
        "fields": control_dialog["read_fields"], "limit": control_dialog.get("limit") or 8,
        "relation_search": {
            "source": deepcopy(spec["source"]),
            "view_token": "0" * 64 if stale else spec["view_token"],
        },
    }
    return run_sample(registry, uid, context, {}, deferred=deferred, search={"params": params, "eager_dialog": control_dialog})[0]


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
for deferred in (False, True):
    run_sample(registry, uid, context, {}, deferred=deferred)

observations = {}
search_inputs = None
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    observations[name] = []
    for index in range(5 if name == "list_entry" else 1):
        pair, payloads = {}, {}
        for deferred in ((True, False) if index % 2 else (False, True)):
            mode = "deferred" if deferred else "eager"
            pair[mode], payloads[mode] = run_sample(registry, uid, context, defaults, deferred=deferred)
        left, right = (preserve_execution(contract_semantic_payload(payloads[key])) for key in ("eager", "deferred"))
        pair["parity"] = different_paths(left, right)
        if name == "list_entry":
            search_inputs = {key: dialogs(data)[0] for key, data in payloads.items()}
        observations[name].append(pair)

print("PERF10_PROGRESS=first_search", flush=True)
search_pairs = {}
fields = [
    name for name in ("partner_id", "project_id", "currency_id", "contract_id", "settlement_id")
    if all(name in descriptors for descriptors in search_inputs.values())
][:2]
for field_name in fields:
    control_dialog = search_inputs["eager"][field_name][1]
    for mode in ("eager", "deferred"):
        search_sample(registry, uid, context, search_inputs[mode][field_name], control_dialog, deferred=mode == "deferred")
    search_pairs[field_name] = []
    for index in range(5):
        pair = {}
        for mode in (("deferred", "eager") if index % 2 else ("eager", "deferred")):
            pair[mode] = search_sample(
                registry, uid, context, search_inputs[mode][field_name], control_dialog,
                deferred=mode == "deferred",
            )
        search_pairs[field_name].append(pair)
    search_pairs[field_name + "_stale"] = search_sample(
        registry, uid, context, search_inputs["deferred"][field_name], control_dialog,
        deferred=True, stale=True,
    )

print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf20-deferred-relation-dialog/v3",
    "observations": observations,
    "first_search": search_pairs,
    "eligible_fields": {key: sorted(items) for key, items in search_inputs.items()},
    "first_search_fields_origin": "paired eager dialog; live API source and token verified by native relation search",
}), flush=True)
