"""Bounded API-boundary trace against the sealed create fixture.

The output records field names, effective context keys, timings and digests.
It does not record payment values, cookies, credentials or request bodies.
"""

from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.core.native_relation_search import _relation_fields
from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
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


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def relation_summary(data):
    fields = data.get("fields") or {}
    entries = [row["relation_entry"] for row in fields.values() if isinstance(row, dict) and row.get("relation_entry")]
    return {
        "entries": len(entries),
        "unreadable": sum(entry.get("can_read") is False for entry in entries),
        "dialog_entries": sum(bool(entry.get("search_dialog")) for entry in entries),
        "access_mode": (data.get("access_policy") or {}).get("mode"),
    }


def runtime_create(registry, uid, context, defaults, *, try_search=False):
    with registry.cursor() as cursor, ExitStack() as scope:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        model = type(actor[MODEL])
        stack = []
        events = []
        native_calls = []

        @contextmanager
        def phase(name, facts=None):
            depth = len(stack)
            event = {"name": name, "depth": depth, **(facts or {})}
            if stack:
                event["parent"] = stack[-1]
            events.append(event)
            stack.append(name)
            tick = perf_counter_ns()
            sql = cursor.sql_log_count
            try:
                yield event
            finally:
                event["inclusive_ms"] = round((perf_counter_ns() - tick) / 1_000_000, 3)
                event["inclusive_sql"] = cursor.sql_log_count - sql
                stack.pop()

        original_default = model.default_get
        original_onchange = model.onchange
        original_default_api = ApiDataHandler._op_default_get
        original_relation = PageAssembler._inject_relation_entry_contract
        original_access = PageAssembler._apply_access_policy

        def native_default(record, fields_list):
            # Ignore diagnostic trace identity but bind values and scope.
            native_context = {key: val for key, val in record.env.context.items() if key not in {"trace_id", "request_id"}}
            with phase("native.default_get", {
                "fields": list(fields_list), "context_keys": sorted(native_context),
                "context_sha256": digest(native_context),
            }) as event:
                result = original_default(record, fields_list)
                event["returned_fields"] = sorted(result)
                event["result_sha256"] = digest(result)
                return result

        def native_onchange(record, values, fields, spec):
            with phase("native.onchange", {
                "changed_fields": list(fields), "input_count": len(values), "spec_count": len(spec),
            }):
                outcome = original_onchange(record, values, fields, spec)
                native_calls.append((record.env, deepcopy(spec), deepcopy(outcome)))
                return outcome

        def api_default(handler, target_model, params, ctx, sudo):
            if target_model != MODEL:
                return original_default_api(handler, target_model, params, ctx, sudo)
            with phase("api.data/default_get"):
                return original_default_api(handler, target_model, params, ctx, sudo)

        def relations(assembler, data, model_name="", *args, **kwargs):
            if model_name != MODEL:
                return original_relation(assembler, data, model_name, *args, **kwargs)
            with phase("form.relation_projection", {"before": relation_summary(data)}) as event:
                result = original_relation(assembler, data, model_name, *args, **kwargs)
                event["after"] = relation_summary(data)
                return result

        def access(assembler, data, model_name=""):
            if model_name != MODEL:
                return original_access(assembler, data, model_name)
            with phase("form.access_policy", {"before": relation_summary(data)}) as event:
                result = original_access(assembler, data, model_name)
                event["after"] = relation_summary(data)
                return result

        for kind, original_name, wrapper in (
            (model, "default_get", native_default),
            (model, "onchange", native_onchange),
            (ApiDataHandler, "_op_default_get", api_default),
            (PageAssembler, "_inject_relation_entry_contract", relations),
            (PageAssembler, "_apply_access_policy", access),
        ):
            scope.enter_context(patch.object(kind, original_name, wrapper))

        handler = UiContractV2Handler(actor)
        with phase("ui.contract.v2/create"):
            result = handler.run({"params": {**PARAMS, "context": defaults}})
        row = {"ok": result.ok, "code": result.code, "events": events}
        if result.ok:
            result_data = result.data
            initialization = result_data.get("createInitialization") or {}
            row["initialized"] = initialization.get("status") == "complete"
            row["initialized_value_count"] = len(initialization.get("values") or {})
            row["response_bytes"] = len(json.dumps(result_data, ensure_ascii=False, default=str).encode())
            row["existing_stages_ms"] = (result.meta.get("projection_cache") or {}).get("stages_ms")
            if row["initialized"] and native_calls:
                onchange_env, spec, explicit = native_calls[0]
                with phase("native.onchange:first_call_same_spec"):
                    native_first = original_onchange(onchange_env[MODEL], {}, [], spec)
                actual = explicit.get("value") or {}
                first = native_first.get("value") or {}
                common = actual.keys() & first.keys()
                row["native_first_control"] = {
                    "compares_raw_deltas": True,
                    "same_field_spec": True,
                    "explicit_returned_fields": sorted(actual),
                    "native_first_returned_fields": sorted(first),
                    "common_keys_with_different_values": sorted(
                        key for key in common if digest(actual[key]) != digest(first[key])
                    ),
                    "warnings_equal": digest(explicit.get("warning")) == digest(native_first.get("warning")),
                }
            if try_search and row["initialized"]:
                entry = next(
                    (
                        info.get("relation_entry") or info.get("relationEntry") or {}
                        for node in _relation_fields(result_data)
                        for info in [node.get("fieldInfo") or {}]
                        if ((info.get("relation_entry") or info.get("relationEntry") or {}).get("search_dialog") or {}).get("execution", {}).get("available") is True
                    ),
                    {},
                )
                if entry:
                    dialog = entry["search_dialog"]
                    execution = dialog["execution"]
                    search = {"source": execution["source"], "view_token": execution["view_token"]}
                    query = {
                        "op": "list", "model": entry.get("relation_model") or entry.get("model"),
                        "fields": dialog.get("read_fields") or ["id", "display_name"],
                        "limit": 10, "relation_search": search,
                    }
                    with phase("api.data/list:first_relation_search"):
                        reply = handler.execute_intent("api.data", payload={"params": query}, context=context)
                    envelope = reply.to_legacy_dict() if hasattr(reply, "to_legacy_dict") else reply
                    row["first_relation_search"] = {
                        "field": execution["source"].get("field"),
                        "ok": isinstance(envelope, dict) and envelope.get("ok") is True,
                        "code": envelope.get("code") if isinstance(envelope, dict) else None,
                    }
        cursor.rollback()
        return row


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
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf13-payment-api",
}
cases = {"list_entry": {}}
for name in ("project_id", "contract_id", "settlement_id"):
    record = fixture[name]
    if record:
        cases[name] = {f"default_{name}": record.id}
env.cr.rollback()
observations = {}
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    observations[name] = runtime_create(registry, uid, context, defaults, try_search=name == "list_entry")
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf13-payment-api-boundaries/v1", "observations": observations,
}), flush=True)
