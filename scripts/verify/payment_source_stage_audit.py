"""Locate eager relation display calls on the exact installed create path."""

import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core import native_relation_search
from odoo.addons.smart_core.core.http_result_policy import normalize_result_shape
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


def run_sample(registry, uid, context, *, deferred):
    original_display = PageAssembler._build_relation_search_dialog_contract
    original_restore = native_relation_search.restore_eager_relation_presentations
    display_calls, marker_outcomes = [], []
    stage = "source_assembly"

    def display(assembler, target, model_name=""):
        sql_before, started = assembler.env.cr.sql_log_count, perf_counter_ns()
        result = original_display(assembler, target, model_name)
        display_calls.append({
            "stage": stage, "model": model_name, "target": target,
            "sql": assembler.env.cr.sql_log_count - sql_before,
            "ms": round((perf_counter_ns() - started) / 1_000_000, 3),
        })
        return result

    def restore(contract, **options):
        nonlocal stage
        markers = []
        pending = [(contract, "")]
        while pending:
            value, path = pending.pop()
            if isinstance(value, list):
                pending.extend((item, f"{path}/{index}") for index, item in enumerate(value))
            elif isinstance(value, dict):
                dialog = value.get("search_dialog")
                if isinstance(dialog, dict) and dialog.get("presentation") == "deferred":
                    markers.append((value, path))
                pending.extend((item, f"{path}/{key}") for key, item in value.items())
        stage = "restore"
        try:
            original_restore(contract, **options)
        finally:
            stage = "source_assembly"
        marker_outcomes.extend({
            "path": path, "target": value.get("relation_model") or value.get("model"),
            "kept_deferred": value["search_dialog"].get("presentation") == "deferred",
        } for value, path in markers)

    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        with (
            patch.object(PageAssembler, "_build_relation_search_dialog_contract", display),
            patch.object(native_relation_search, "restore_eager_relation_presentations", restore),
        ):
            sql_before = cursor.sql_log_count
            reply = UiContractV2Handler(actor).run({"params": {
                **PARAMS, "defer_relation_search_presentation": deferred,
            }})
            sql = cursor.sql_log_count - sql_before
        wire = normalize_result_shape(reply)
        if not wire.get("ok"):
            raise RuntimeError("initialized create failed")
        cursor.rollback()
        return {"sql": sql, "display_calls": display_calls, "marker_outcomes": marker_outcomes}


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
env.cr.rollback()
print("PERF10_PROGRESS=default_list_create", flush=True)
observations = {str(deferred): run_sample(registry, uid, context, deferred=deferred) for deferred in (False, True)}
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf21-relation-fallback-sites/v1", "observations": observations,
}), flush=True)
