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
from types import SimpleNamespace
from unittest.mock import patch

from odoo import api
from odoo.exceptions import AccessError
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.core.http_result_policy import normalize_result_shape
from odoo.addons.smart_core.core.native_operation_proxy import NativeOperationProxy
from odoo.addons.smart_core.core.contract_lifecycle import strip_request_transport_identity
from odoo.addons.smart_core.core import native_relation_search_scope
from odoo.addons.smart_core.core.native_relation_search import _relation_fields
from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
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


def intent_facts(result):
    envelope = normalize_result_shape(result)
    if not isinstance(envelope, dict):
        return {"ok": False}
    error = envelope.get("error") or {}
    return {"ok": envelope.get("ok") is True, "code": envelope.get("code"), "reason_code": error.get("reason_code")}


def runtime_create(registry, uid, context, defaults, *, followup=None):
    with registry.cursor() as cursor, ExitStack() as scope:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        model = type(actor[MODEL])
        stack = []
        events = []
        native_calls = []
        initialization_input = {}
        dry_write = {}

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
        original_api_onchange = ApiOnchangeHandler.handle
        original_authority = UiContractV2Handler.project_onchange_authorization
        original_create = NativeOperationProxy.create

        def api_onchange(handler, payload=None, ctx=None):
            if getattr(handler, "_create_initialization_authority", None) is not None:
                initialization_input.update(deepcopy(handler._collect_params(payload or {})))
            with phase("api.onchange"):
                return original_api_onchange(handler, payload, ctx)

        def authorize(owner, params, record):
            with phase("ui.contract.v2/onchange_authority"):
                return original_authority(owner, params, record)

        def dry_create(proxy, recordset, values, *, dry_run=False, check_model=True):
            if recordset._name != MODEL:
                raise ValueError("audit does not perform ORM writes")
            original_create(proxy, recordset, values, dry_run=True, check_model=check_model)
            dry_write.update({"fields": sorted(values), "orm_create_executed": False})
            return SimpleNamespace(id=followup["fixture_id"])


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
            (ApiOnchangeHandler, "handle", api_onchange),
            (UiContractV2Handler, "project_onchange_authorization", authorize),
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
            if followup and row["initialized"]:
                if initialization_input:
                    followup_params = deepcopy(initialization_input)
                    followup_params["values"]["amount"] = 17.5
                    followup_params["changed_fields"] = ["amount"]
                    with phase("api.onchange:after_create_form_initialized"):
                        reply = handler.execute_intent("api.onchange", payload={"params": followup_params}, context=context)
                    row["subsequent_onchange"] = intent_facts(reply)
                try:
                    with phase("api.data/create:nested_effect_boundary"), patch.object(NativeOperationProxy, "create", dry_create):
                        save = handler.execute_intent(
                            "api.data", payload={"params": {"op": "create", "model": MODEL, "vals": followup["vals"]}},
                            context=context,
                        )
                except AccessError as exc:
                    if str(exc) != "NESTED_INTENT_EFFECT_ESCALATION_DENIED":
                        raise
                    row["save_preflight"] = {"nested_mutation_denied": True, "orm_create_executed": False}
                else:
                    row["save_preflight"] = {**intent_facts(save), "proxy": dry_write}

                entries = {}
                for node in _relation_fields(result_data):
                    info = node.get("fieldInfo") or {}
                    relation = info.get("relation_entry") or info.get("relationEntry") or {}
                    execution = (relation.get("search_dialog") or {}).get("execution") or {}
                    if execution.get("available") is True:
                        entries[execution["source"]["field"]] = relation
                entry = next((entries[field] for field in ("partner_id", "project_id", "currency_id") if field in entries), None)
                if not entry:
                    raise ValueError(f"no expected many2one search fields in {sorted(entries)}")
                if entry:
                    dialog = entry["search_dialog"]
                    execution = dialog["execution"]
                    search = {"source": execution["source"], "view_token": execution["view_token"]}
                    query = {
                        "op": "list", "model": entry.get("relation_model") or entry.get("model"),
                        "fields": dialog.get("read_fields") or ["id", "display_name"],
                        "limit": 10, "relation_search": search,
                    }
                    def run_search(params, candidate):
                        name = "api.data/list:scoped_search" if candidate else "api.data/list:full_replay"
                        with phase(name) as observed, ExitStack() as search_scope:
                            if not candidate:
                                search_scope.enter_context(patch.object(
                                    native_relation_search_scope, "is_relation_search_replay", return_value=False,
                                ))
                            reply = handler.execute_intent("api.data", payload={"params": params}, context=context)
                        envelope = normalize_result_shape(reply)
                        data = envelope.get("data") if isinstance(envelope, dict) else None
                        return {
                            **intent_facts(envelope), "ms": observed["inclusive_ms"], "sql": observed["inclusive_sql"],
                            "records": len((data or {}).get("records") or []),
                            "semantic_sha256": digest(strip_request_transport_identity(data or {})),
                        }

                    pairs = []
                    for index in range(5):
                        pair = {}
                        for candidate in ((False, True) if index % 2 == 0 else (True, False)):
                            pair["candidate" if candidate else "control"] = run_search(query, candidate)
                        pairs.append(pair)
                    if not all(
                        pair["control"]["ok"] and pair["candidate"]["ok"]
                        and pair["control"]["semantic_sha256"] == pair["candidate"]["semantic_sha256"]
                        and pair["control"]["records"] > 0
                        for pair in pairs
                    ):
                        print(f"relation search parity diagnostic: {pairs}", flush=True)
                    stale = {**query, "relation_search": {**search, "view_token": "0" * 64}}
                    row["first_relation_search"] = {
                        "field": execution["source"].get("field"),
                        "pairs": pairs,
                        "stale_token": {key: run_search(stale, candidate)
                                        for key, candidate in (("control", False), ("candidate", True))},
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
followup = {"fixture_id": fixture.id, "vals": {"type": "pay", "amount": 17.5}}
for name in ("project_id", "contract_id", "settlement_id", "partner_id"):
    if fixture[name]:
        followup["vals"][name] = fixture[name].id
env.cr.rollback()
observations = {}
for name, defaults in (("list_entry", {}),):
    print(f"PERF10_PROGRESS={name}", flush=True)
    observations[name] = runtime_create(registry, uid, context, defaults, followup=followup if name == "list_entry" else None)
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf13-native-relation-search-pair/v1", "observations": observations,
}), flush=True)
