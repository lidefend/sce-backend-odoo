"""Compare scoped source production with the old demand on the same fixture."""
from contextlib import ExitStack
from copy import deepcopy
import json
import os
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
    _RELATION_SEARCH_DIALOG_HOT_CACHE,
)
from odoo.addons.smart_core.core import unified_page_contract_v2_assembler as assembler
from odoo.addons.smart_core.core.contract_lifecycle import payload_sha256, strip_request_transport_identity
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
PARAMS = {
    "source_type": "scene_contract", "scene_key": SCENE, "view_type": "form",
    "client_type": "web_pc", "delivery_profile": "full",
    "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def differences(left, right, path=()):
    if type(left) is not type(right):
        yield path
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys(), key=str):
            if key in left and key in right:
                yield from differences(left[key], right[key], path + (str(key),))
            else:
                yield path + (str(key),)
    elif isinstance(left, list):
        if len(left) != len(right):
            yield path
        for index, values in enumerate(zip(left, right)):
            yield from differences(*values, path + (str(index),))
    elif left != right:
        yield path


def result_facts(result):
    if isinstance(result, dict):
        if result.get("ok") is not True:
            reason = (result.get("error") or {}).get("reason_code") or "UNSPECIFIED"
            print(f"PERF10_ERROR=onchange:{reason}", flush=True)
            raise ValueError("expected successful legacy fixture operation")
        return result
    if not result.ok:
        raise ValueError(f"expected successful fixture operation; code={result.code}")
    return {"code": result.code, "data": result.data}


def exercise(registry, uid, context, record_id, baseline):
    with registry.cursor() as cursor, ExitStack() as stack:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        activation = type(actor["app.action.config"])
        validation = type(actor["app.validator.config"])
        generate_actions = activation._generate_from_ir_actions
        generate_validators = validation._generate_from_validators

        def old_actions(record, model, *, render_profile=""):
            return generate_actions(record, model)

        def old_validators(record, model, fields_get_snapshot=None, *, include_defaults_sample=True):
            return generate_validators(record, model, fields_get_snapshot)

        if baseline:
            stack.enter_context(patch.object(activation, "_generate_from_ir_actions", old_actions))
            stack.enter_context(patch.object(validation, "_generate_from_validators", old_validators))
        stack.enter_context(patch.dict(_RELATION_SEARCH_DIALOG_HOT_CACHE, clear=True))
        cases = {}
        queries = {}
        assembly_source = []
        original_seal = assembler.seal_unified_page_contract

        def capture_source(contract, **kwargs):
            if kwargs.get("source_type") == "native_form_projection":
                assembly_source.append(deepcopy(kwargs["source_payload"]))
            return original_seal(contract, **kwargs)

        stack.enter_context(patch.object(assembler, "seal_unified_page_contract", capture_source))

        def form(name, **params):
            before = cursor.sql_log_count
            result = UiContractV2Handler(actor).run({"params": {**PARAMS, **params}})
            cases[name] = result_facts(result)
            queries[name] = cursor.sql_log_count - before
            return result.data

        form("legacy_create", render_profile="create")
        created = form("initialized_create", render_profile="create", create_initialization=True)
        if created.get("createInitialization", {}).get("status") != "complete":
            raise ValueError("create initialization did not complete")
        if len(assembly_source) != 2:
            raise ValueError("could not identify the initialized source")
        source = assembly_source[-1]
        active = created["sceneEnvelope"]["nativeTarget"]
        view_id = created["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
        form("existing_readonly", render_profile="readonly", record_id=record_id)
        form("existing_edit", render_profile="edit", record_id=record_id)
        cursor.rollback()

    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        actor = api.Environment(cursor, uid, context, su=False)
        result = ApiOnchangeHandler(actor).run({"params": {
            "model": "payment.request",
            "view_id": view_id,
            "values": {"amount": 17.5},
            "changed_fields": ["amount"],
            "include_v2_patch": True,
            "scene_key": SCENE,
            "context": {
                **context, "active_action_id": active["actionId"], "active_menu_id": active["menuId"],
            },
        }})
        cases["amount_onchange"] = result_facts(result)
        cursor.rollback()
    return cases, queries, source


if env.cr.dbname != "sc_frontend_acceptance":
    raise ValueError("expected disposable frontend acceptance database")
os.environ["SC_CREATE_INITIALIZATION_SCENE"] = SCENE
env.cr.rollback()
env.cr.execute("SET TRANSACTION READ ONLY")
finance = env["res.users"].search([("login", "=", "fixture_role_finance")])
finance.ensure_one()
fixture = env.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
company_id = finance.company_id.id
allowed = finance._sc_authorized_company_ids()
if company_id != fixture.company_id.id or company_id not in allowed:
    raise ValueError("fixture and finance company scopes do not match")
uid, record_id = finance.id, fixture.id
context = {
    "allowed_company_ids": [company_id, *[item for item in allowed if item != company_id]],
    "lang": finance.lang, "tz": finance.tz, "trace_id": "perf10-scope-parity",
}
env.cr.rollback()
exercise(env.registry, uid, context, record_id, True)
baseline, original_sql, baseline_source = exercise(env.registry, uid, context, record_id, True)
candidate, candidate_sql, candidate_source = exercise(env.registry, uid, context, record_id, False)
wire_paths = [".".join(path) for path in differences(baseline, candidate)]
source_paths = list(differences(baseline_source, candidate_source))

def source_digest_matches(cases, source):
    meta = cases["initialized_create"]["data"]["meta"]["lifecycle"]["generation"]
    return meta["sourceSha256"] == payload_sha256(strip_request_transport_identity(source))

provenance_verified = bool(
    source_paths and all(path[:2] == ("validator", "defaults_sample") for path in source_paths)
    and baseline_source["validator"]["defaults_sample"]
    and candidate_source["validator"]["defaults_sample"] == {}
    and source_digest_matches(baseline, baseline_source)
    and source_digest_matches(candidate, candidate_source)
)
proof = {
    "differences": wire_paths,
    "cases": list(baseline),
    "baseline_sql": original_sql, "candidate_sql": candidate_sql,
    "source_diff_paths": [".".join(path) for path in source_paths],
    "source_provenance_verified": provenance_verified,
    "delivery_equivalent": wire_paths == [] or (
        provenance_verified and wire_paths == ["initialized_create.data.meta.lifecycle.generation.sourceSha256"]
    ),
}
print("PERF10_SCOPE_RESULT=" + json.dumps(proof), flush=True)
