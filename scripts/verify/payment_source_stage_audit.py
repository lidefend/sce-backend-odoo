"""Verify the installed product create and relation-search paths without replacing any product code."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.osv.expression import AND
from odoo.addons.smart_core.handlers import ui_contract_v2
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


def draft_search_observations(registry, uid, context, first_project, search_inputs):
    candidates = search_inputs["deferred"]
    observations = {}
    for field_name in ("contract_id", "settlement_id"):
        if field_name not in candidates:
            observations[field_name] = {"status": "source_unavailable"}
            continue
        entry, dialog = candidates[field_name]
        spec = dialog["execution"]
        target_model = entry.get("relation_model") or entry.get("model")
        with registry.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            actor = api.Environment(cursor, uid, context, su=False)
            Target = actor[target_model]
            child = Target.search([("project_id", "!=", first_project), ("project_id", "!=", False)], limit=1)
            second_project = child.project_id.id if child else 0
            cursor.rollback()
        if not second_project:
            observations[field_name] = {"status": "second_project_unavailable"}
            continue
        samples = []
        for project_id in (first_project, second_project, first_project):
            shared = {
                "op": "list", "model": target_model, "fields": ["id", "project_id"], "limit": 25, "need_total": True,
            }
            native = {key: value for key, value in spec["source"].items() if key != "entry"}
            ordinary = {**shared, "relation_context": native, "domain": [["project_id", "=", project_id]]}
            search = {**shared, "relation_search": {
                "source": spec["source"], "view_token": spec["view_token"], "draft_value": project_id,
            }}
            standard, standard_data = run_sample(registry, uid, context, {}, search=ordinary)
            popup, popup_data = run_sample(registry, uid, context, {}, search=search)
            with (
                patch.object(native_relation_search, "compile_relation_search",
                             wraps=native_relation_search.compile_relation_search) as compile_view,
                patch.object(ui_contract_v2, "trim_unified_page_contract_v2",
                             wraps=ui_contract_v2.trim_unified_page_contract_v2) as parent_delivery,
            ):
                run_sample(registry, uid, context, {}, search=search)

            native_comparisons = {}
            with registry.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                actor = api.Environment(cursor, uid, context, su=False)
                Target = actor[target_model]
                for payment_type in ("pay", "receive"):
                    contracts = actor[MODEL]._fields["contract_id"].comodel_name
                    linked = actor[contracts].search([
                        ("project_id", "=", project_id),
                        ("type", "=", "in" if payment_type == "pay" else "out"),
                    ], limit=1) if field_name == "settlement_id" else None
                    values = {"project_id": project_id, "type": payment_type}
                    if linked:
                        values["contract_id"] = linked.id
                    draft = actor[MODEL].new(values)
                    domain = draft._onchange_type_set_contract_domain()["domain"][field_name]
                    approved_ids = set(Target.search(AND([domain, entry.get("domain") or []])).ids)
                    popup_ids = {row["id"] for row in popup_data.get("records", [])}
                    scoped_popup = {**search, "domain": domain}
                    _, scoped_payload = run_sample(registry, uid, context, {}, search=scoped_popup)
                    scoped_rows = {row["id"] for row in scoped_payload.get("records", [])}
                    native_comparisons[payment_type] = {
                        "native_count": len(approved_ids),
                        "popup_rows_outside_native_domain": len(popup_ids - approved_ids),
                        "popup_with_current_form_domain_ids_match": scoped_rows == approved_ids,
                        "contract_dependency_exercised": bool(linked),
                    }
                cursor.rollback()

            def project_value(record):
                value = record.get("project_id")
                return value[0] if isinstance(value, (tuple, list)) and value else value

            samples.append({
                "candidate": standard, "popup": popup, "compiled_search_views": compile_view.call_count,
                "parent_page_delivery_count": parent_delivery.call_count,
                "same_record_ids": {row["id"] for row in standard_data.get("records", [])}
                == {row["id"] for row in popup_data.get("records", [])},
                "native_business_domain": native_comparisons,
                "equal_total": standard_data.get("total") == popup_data.get("total"),
                "all_rows_use_selected_project": all(
                    project_value(row) == project_id for row in popup_data.get("records", [])
                ),
            })
        observations[field_name] = {"status": "measured", "samples": samples}
    return observations


def run_sample(registry, uid, context, defaults, *, deferred=False, search=None):
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        handler = UiContractV2Handler(actor)
        sql_before, started = cursor.sql_log_count, perf_counter_ns()
        if search is not None:
            reply = handler.execute_intent("api.data", payload={"params": search}, context=context)
        else:
            reply = handler.run({"params": {**PARAMS, "context": defaults, "defer_relation_search_presentation": deferred}})
        elapsed = round((perf_counter_ns() - started) / 1_000_000, 3)
        sql = cursor.sql_log_count - sql_before
        wire = normalize_result_shape(reply)
        data = wire.get("data") or {}
        error = wire.get("error") or {}
        evidence = {
            "handler_ms": elapsed, "sql": sql, "ok": wire.get("ok"),
            "error_code": error.get("code") or wire.get("code"), "reason_code": error.get("reason_code"),
        }
        if search is not None:
            response = contract_semantic_payload(data)
            response.pop("relation_presentation", None)
            evidence.update(response_sha256=digest(response), rows=len(data.get("records") or []))
        elif wire.get("ok") and (data.get("createInitialization") or {}).get("status") == "complete":
            _, occurrences = dialogs(data)
            evidence.update(
                deferred_dialogs=sum(item.get("presentation") == "deferred" for item in occurrences),
                detailed_dialogs=sum(bool(item.get("columns")) for item in occurrences),
                executable_dialogs=sum(bool((item.get("execution") or {}).get("available")) for item in occurrences),
            )
        else:
            raise RuntimeError(f"initialized create failed: {evidence}")
        cursor.rollback()
        return evidence, data


def search_sample(registry, uid, context, candidate_entry, eager_dialog, *, deferred, stale=False, wrong_field=False):
    entry, dialog = candidate_entry
    spec = dialog["execution"]
    source = deepcopy(spec["source"])
    if wrong_field:
        source["locator"] += "/field[999]"
    params = {
        "op": "list", "model": entry.get("relation_model") or entry.get("model"),
        "relation_search": {
            "source": source,
            "view_token": "0" * 64 if stale else spec["view_token"],
            **({"include_presentation": True} if deferred else {}),
        },
    }
    if not deferred:
        params.update(fields=eager_dialog["read_fields"], limit=eager_dialog["limit"])
    evidence, data = run_sample(registry, uid, context, {}, search=params)
    if deferred and evidence["ok"]:
        presentation = data.get("relation_presentation") or {}
        evidence["presentation_diff"] = different_paths(eager_dialog, presentation)
        evidence["display_diff"] = different_paths(
            {key: eager_dialog.get(key) for key in ("columns", "read_fields", "limit", "order")},
            {key: presentation.get(key) for key in ("columns", "read_fields", "limit", "order")},
        )
    return evidence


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
first_project = fixture.project_id.id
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
    and search_inputs["deferred"][name][1].get("presentation") == "deferred"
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
    search_pairs[field_name + "_wrong_field"] = search_sample(
        registry, uid, context, search_inputs["deferred"][field_name], control_dialog,
        deferred=True, wrong_field=True,
    )

print("PERF10_PROGRESS=draft_switch", flush=True)
draft_search = draft_search_observations(registry, uid, context, first_project, search_inputs)
print("PERF10_RESULT=" + json.dumps({
    "protocol": "perf22-installed-relation-draft/v1",
    "draft_search": draft_search,
    "observations": observations,
    "first_search": search_pairs,
    "eligible_fields": {key: sorted(items) for key, items in search_inputs.items()},
}), flush=True)
