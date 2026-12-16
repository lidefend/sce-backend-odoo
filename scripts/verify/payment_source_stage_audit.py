"""Compare real create-handler output under two isolated scheduling changes.

The evidence records timings, counts, digests and paths without fixture values.
The native-first arms deliberately retain the rest of the existing handler:
a mismatch requires investigation before changing product initialization.
"""

from copy import deepcopy
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core.contract_lifecycle import strip_request_transport_identity
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler


MODEL = "payment.request"
SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
FORM = {"view_type": "form", "render_profile": "create", "create_initialization": True}
COMMON = {
    "source_type": "scene_contract", "scene_key": SCENE, "client_type": "web_pc",
    "delivery_profile": "full", "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def diff_paths(control, candidate, path=""):
    if digest(control) == digest(candidate):
        return []
    if isinstance(control, dict) and isinstance(candidate, dict):
        paths = []
        for key in sorted(control.keys() | candidate.keys()):
            item = f"{path}/{key}"
            if key not in control or key not in candidate:
                paths.append(item)
            else:
                paths.extend(diff_paths(control[key], candidate[key], item))
        return paths
    if isinstance(control, list) and isinstance(candidate, list) and len(control) == len(candidate):
        return [item for index, pair in enumerate(zip(control, candidate))
                for item in diff_paths(*pair, f"{path}/{index}")]
    return [path or "/"]


def observe(registry, uid, context, defaults, *, mode, form=True):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        model = type(actor[MODEL])
        original_onchange = model.onchange
        original_scope = PageAssembler._include_configured_orchestrated_view_types
        original_dispatch = UiContractV2Handler._dispatch_native_surface_source
        native_calls = []
        sources = []
        scope_calls = []

        def native_onchange(record, values, changed, spec):
            # Modify the call only after the current handler has admitted inputs.
            sent = {} if mode == "native_empty" and not native_calls else values
            names = [] if mode in {"native_empty", "native_seeded"} and not native_calls else changed
            sql_before, started_at = cursor.sql_log_count, perf_counter_ns()
            reply = original_onchange(record, sent, names, spec)
            native_calls.append({
                "sent_fields": sorted(sent), "changed_fields": list(names),
                "returned_fields": sorted(reply.get("value") or {}),
                "ms": round((perf_counter_ns() - started_at) / 1_000_000, 3),
                "sql": cursor.sql_log_count - sql_before,
            })
            return reply

        def view_scope(assembler, view_types, *, model_name="", action_id=None):
            normalized = assembler.normalize_view_types(view_types)
            if mode == "only_form" and model_name == MODEL and normalized == ["form"]:
                result = normalized
            else:
                result = original_scope(assembler, view_types, model_name=model_name, action_id=action_id)
            if model_name == MODEL:
                scope_calls.append({"requested": normalized, "produced": result})
            return result

        def source_dispatch(actor_env, elevated, params, **options):
            data, meta = original_dispatch(actor_env, elevated, params, **options)
            views = data.get("views") or {}
            form_layout = (views.get("form") or {}).get("layout")
            sources.append({
                "view": data.get("view_type"), "view_id": data.get("view_id"),
                "view_types": sorted(views), "form_layout_nodes": len(form_layout or []),
                "form_layout_sha256": digest(form_layout),
            })
            return data, meta

        params = {**COMMON, **(FORM if form else {"view_type": "tree"}), "context": defaults}
        with (
            patch.object(model, "onchange", native_onchange),
            patch.object(PageAssembler, "_include_configured_orchestrated_view_types", view_scope),
            patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(source_dispatch)),
        ):
            sql_before, started_at = cursor.sql_log_count, perf_counter_ns()
            reply = UiContractV2Handler(actor).run({"params": params})
            ms = round((perf_counter_ns() - started_at) / 1_000_000, 3)
            sql = cursor.sql_log_count - sql_before
        if not reply.ok:
            raise RuntimeError(f"create source audit failed for {mode}: status={reply.code}")
        data = deepcopy(reply.data)
        layout = data.get("layoutContract") or {}
        init = data.get("createInitialization") or {}
        if form and init.get("status") != "complete":
            raise RuntimeError(f"initialization not exercised for {mode}")
        facts = {
            "ms": ms, "sql": sql, "scope_calls": scope_calls, "sources": sources,
            "layout_keys": sorted(layout), "layout_bytes": len(json.dumps(layout, default=str).encode()),
            "native_calls": native_calls,
            "delivered_views": [
                {key: view.get(key) for key in ("viewType", "viewId", "projectionStatus", "selectable")}
                for view in ((data.get("nativeActionContract") or {}).get("viewSet") or {}).get("orderedViews", [])
            ],
            "delivered_form_structure": bool(data.get("formStructureContract")),
        }
        cursor.rollback()
        return data, facts


def semantic(data):
    initialization = data.get("createInitialization") or {}
    onchange = initialization.get("onchange") or {}
    patch = onchange.get("data") or {}
    # Track the hydrated values and the initial presence set independently:
    # Vue also uses the initially present fields when preparing feedback.
    initial_values = initialization.get("values") or {}
    return strip_request_transport_identity({
        "hydrated_values_before_widget_coercion": {**initial_values, **(patch.get("patch") or {})},
        "initial_presence": sorted(initial_values),
        "status": (onchange.get("unified_page_patch_v2") or {}).get("statusPatch"),
        "modifiers": patch.get("modifiers_patch"),
        "warnings": patch.get("warnings"),
        "line_patches": patch.get("line_patches"),
        "action_contract": data.get("actionContract"),
        "status_contract": data.get("statusContract"),
        "layout_contract": data.get("layoutContract"),
        "data_contract": data.get("dataContract"),
        "action_view_set": (data.get("nativeActionContract") or {}).get("viewSet"),
    })


def compare(control, candidate):
    before, after = semantic(control), semantic(candidate)
    return {
        name: {"equal": digest(before[name]) == digest(after[name]),
               "difference_count": len(paths), "sample_paths": paths[:30]}
        for name in before
        for paths in [diff_paths(before[name], after[name])]
    }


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
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf14-payment-api",
}
cases = {"list_entry": {}}
for name in ("project_id", "contract_id", "settlement_id"):
    record = fixture[name]
    if not record:
        raise ValueError(f"missing required fixture default {name}")
    cases[name] = {f"default_{name}": record.id}
env.cr.rollback()
_, list_observation = observe(registry, uid, context, {}, mode="control", form=False)
observations = {}
for name, defaults in cases.items():
    print(f"PERF10_PROGRESS={name}", flush=True)
    control, facts = observe(registry, uid, context, defaults, mode="control")
    observations[name] = {"control": facts}
    for mode in ("only_form", "native_empty", "native_seeded"):
        candidate, facts = observe(registry, uid, context, defaults, mode=mode)
        observations[name][mode] = {**facts, "parity": compare(control, candidate)}
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf14-create-native-first/v1", "list": list_observation,
    "observations": observations,
}), flush=True)
