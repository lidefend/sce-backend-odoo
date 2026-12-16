"""Read-only PERF-09 experiments in the disposable acceptance fixture."""
from collections import Counter
from collections.abc import Mapping
from datetime import date, datetime
from contextlib import ExitStack
from copy import deepcopy
from functools import wraps
import json
import os
import re
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers import page_assembler
from odoo.addons.smart_core.app_config_engine.services.native_parse_service import NativeParseService
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.core.relation_action_authority import _relation_fields
from odoo.addons.smart_core.core.view_orchestrator import ViewOrchestrator
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler


SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
SURVEY = frozenset({
    "attachment_ids", "company_contractor_responsibility_summary_id", "company_id",
    "contract_currency_id", "ledger_line_ids", "outflow_line_ids",
    "payment_execution_ids", "receipt_invoice_line_ids",
})
ASSEMBLER = page_assembler.PageAssembler


def delta(cursor, start):
    started_ns, sql_count = start
    return {
        "ms": round((perf_counter_ns() - started_ns) / 1e6, 3),
        "sql": cursor.sql_log_count - sql_count,
    }


def start(cursor):
    return perf_counter_ns(), cursor.sql_log_count


def without_dialogs(value):
    if isinstance(value, dict):
        return {key: without_dialogs(item) for key, item in value.items() if key != "search_dialog"}
    if isinstance(value, list):
        return [without_dialogs(item) for item in value]
    return value


def changed(left, right, path=()):
    if type(left) is not type(right):
        yield path
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys(), key=str):
            if key in left and key in right:
                yield from changed(left[key], right[key], path + (str(key),))
            else:
                yield path + (str(key),)
    elif isinstance(left, list):
        if len(left) != len(right):
            yield path
        for index, (a, b) in enumerate(zip(left, right)):
            yield from changed(a, b, path + (str(index),))
    elif left != right:
        yield path


def payment_scope(shell):
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    fixture = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    company = finance.company_id.id
    allowed = finance._sc_authorized_company_ids()
    if company not in allowed or company != fixture.company_id.id:
        raise ValueError("Finance must share the fixture payment company")
    return finance.id, {
        "allowed_company_ids": [company, *[item for item in allowed if item != company]],
        "lang": finance.lang,
        "tz": finance.tz,
        "trace_id": "perf09-relation-cost",
    }


def typed_key(value):
    kind = type(value).__name__
    if value is None or type(value) in (str, int, bool, float, bytes, date, datetime):
        return kind, value
    if isinstance(value, Mapping):
        return kind, tuple(sorted(((typed_key(key), typed_key(v)) for key, v in value.items()), key=repr))
    if isinstance(value, (tuple, list)):
        return kind, tuple(map(typed_key, value))
    if isinstance(value, (set, frozenset)):
        return kind, tuple(sorted(map(typed_key, value), key=repr))
    raise TypeError(f"Unsupported lookup fact type {kind}")


def identity(env, *parts):
    return typed_key((env.cr.dbname, env.uid, env.su, dict(env.context), parts))


def read_dialogs(actor, mode, substitutions=None):
    saved = substitutions or {"e1": {}, "e2": {}, "e3": {}}
    hits = Counter()
    misses = Counter()
    collect = mode.removeprefix("seed_") if mode.startswith("seed_") else None

    cursor = actor.cr
    dialogs = []
    phase_stack = []
    current_dialog = None
    current_field = None
    suppressed = []
    originals = {}
    projections = {}
    parser_type = type(actor["app.view.parser"])
    view_config = type(actor["app.view.config"])
    assembler_dialog = ASSEMBLER._build_relation_search_dialog_contract
    assembler_field = ASSEMBLER._build_relation_entry_for_field
    parse = parser_type._get_and_parse_view
    parse_structure = NativeParseService.parse_with_primary_parser
    dispatch_source = UiContractV2Handler._dispatch_native_surface_source

    def use_fixture(stage, key_factory, compute):
        try:
            key = key_factory()
        except (TypeError, AttributeError) as error:
            misses[stage] += 1
            print(f"PERF09_ERROR=key:{stage} error_type:{type(error).__name__}", flush=True)
            return compute()
        if mode == stage:
            if key in saved[stage]:
                hits[stage] += 1
                return deepcopy(saved[stage][key])
            misses[stage] += 1
        output = compute()
        if collect == stage:
            saved[stage][key] = deepcopy(output)
        return output

    def tree_or_form(service, model, view_type, *, view_data=None, force_fallback=False):
        owner_env = service.owner.env
        # Native arch/fields and toolbar remain live. Skip only parsing an
        # already verified form with the same source inputs and subject.
        compute = lambda: parse_structure(
            service, model, view_type, view_data=view_data, force_fallback=force_fallback,
        )
        if model != "payment.request" or view_type != "form" or not (collect == "e2" or mode == "e2"):
            return compute()
        data = {key: value for key, value in (view_data or {}).items() if key != "_arch_root"}
        return use_fixture("e2", lambda: identity(owner_env, model, view_type, force_fallback, data), compute)

    def dispatch(source_env, super_env, ui_params, *, carrier=None):
        compute = lambda: dispatch_source(source_env, super_env, ui_params, carrier=carrier)
        if not (collect == "e3" or mode == "e3"):
            return compute()
        return use_fixture(
            "e3", lambda: identity(source_env, ui_params, super_env.uid, super_env.su, dict(super_env.context)), compute,
        )

    def field(assembler, name, *args, **kwargs):
        nonlocal current_field
        prior = current_field
        current_field = name
        try:
            if (mode == "omit_eight" and kwargs.get("model_name") == "payment.request"
                    and name in SURVEY and kwargs.get("include_search_dialog")):
                suppressed.append(name)
                kwargs["include_search_dialog"] = False
            return assembler_field(assembler, name, *args, **kwargs)
        finally:
            current_field = prior

    def dialog(assembler, relation, model_name=""):
        nonlocal current_dialog
        prior = current_dialog
        row = {"field": current_field, "model": relation, "phases": []}
        current_dialog = row
        measured = start(cursor)
        try:
            if collect == "e1" or mode == "e1":
                result = use_fixture("e1", lambda: identity(assembler.env, relation, model_name),
                                     lambda: assembler_dialog(assembler, relation, model_name))
            else:
                result = assembler_dialog(assembler, relation, model_name)
            row.update(delta(cursor, measured))
            row["columns"] = len(result.get("columns") or [])
            row["read_fields"] = len(result.get("read_fields") or [])
            dialogs.append(row)
            originals[relation] = (model_name, dict(assembler.env.context), result)
            return result
        finally:
            current_dialog = prior

    def without_tree_wrappers(parser, model_name, view_type, **kwargs):
        if current_dialog is None or view_type != "tree":
            return parse(parser, model_name, view_type, **kwargs)
        with patch.object(parser_type, "_lossless_parse_xml", return_value=None):
            with patch.object(parser_type, "_serialize_odoo_view", return_value=None):
                return parse(parser, model_name, view_type, **kwargs)

    def observe(owner, name, label):
        method = getattr(owner, name)

        @wraps(method)
        def counted(*args, **kwargs):
            if current_dialog is None:
                return method(*args, **kwargs)
            frame = [0, 0]
            phase_stack.append(frame)
            measured = start(cursor)
            try:
                result = method(*args, **kwargs)
                if label == "view_contract" and isinstance(result, dict):
                    target = result.get("model")
                    projections[target] = len(result.get("columns_schema") or [])
                return result
            finally:
                metric = delta(cursor, measured)
                phase_stack.pop()
                current_dialog["phases"].append({
                    "phase": label, **metric,
                    "self_ms": round(metric["ms"] - frame[0], 3),
                    "self_sql": metric["sql"] - frame[1],
                })
                if phase_stack:
                    phase_stack[-1][0] += metric["ms"]
                    phase_stack[-1][1] += metric["sql"]

        return patch.object(owner, name, counted)

    params = {
        "source_type": "scene_contract",
        "scene_key": SCENE,
        "create_initialization": True,
        "view_type": "form",
        "render_profile": "create",
        "client_type": "web_pc",
        "delivery_profile": "full",
        "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    with ExitStack() as stack:
        stack.enter_context(patch.dict(page_assembler._RELATION_SEARCH_DIALOG_HOT_CACHE, clear=True))
        for owner, name, label in (
            (view_config, "_generate_from_fields_view_get", "view_generation"),
            (view_config, "_safe_get_view_data", "native_view_and_fields"),
            (view_config, "get_contract_api", "view_contract"),
            (view_config, "_runtime_filter", "runtime_filter"),
            (type(actor["app.view.variant"]), "search", "variant_search"),
            (ViewOrchestrator, "compose", "business_compose"),
            (type(actor["ui.business.config.contract"]), "_effective_view_orchestration_contracts", "business_lookup"),
            (parser_type, "_lossless_parse_xml", "lossless_tree"),
            (parser_type, "_serialize_odoo_view", "original_view_serialize"),
        ):
            stack.enter_context(observe(owner, name, label))
        if collect == "e2" or mode == "e2":
            stack.enter_context(patch.object(NativeParseService, "parse_with_primary_parser", tree_or_form))
        if collect == "e3" or mode == "e3":
            stack.enter_context(patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(dispatch)))
        if mode == "compact_tree":
            stack.enter_context(patch.object(parser_type, "_get_and_parse_view", without_tree_wrappers))
        stack.enter_context(patch.object(ASSEMBLER, "_build_relation_entry_for_field", field))
        stack.enter_context(patch.object(ASSEMBLER, "_build_relation_search_dialog_contract", dialog))
        measured = start(cursor)
        result = UiContractV2Handler(actor).run({"params": params})
        elapsed = delta(cursor, measured)
    payload = result.data
    if not result.ok or payload.get("createInitialization", {}).get("status") != "complete":
        reason = (result.error or {}).get("reason_code") or ""
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,99}", str(reason)):
            reason = "UNSPECIFIED"
        print(f"PERF09_ERROR=mode:{mode} code:{result.code} reason:{reason}", flush=True)
        raise ValueError(f"Create initialization failed in {mode}")
    for row in dialogs:
        row["full_columns"] = projections.get(row["model"])
    return payload, {
        "handler": elapsed, "dialogs": dialogs, "suppressed_calls": dict(Counter(suppressed)),
        "replay_hits": dict(hits), "replay_misses": dict(misses),
    }, originals


def survey_contract(payload):
    snapshots = []
    visible = {id(node) for node in _relation_fields(payload)}
    statuses = {
        row.get("widgetId"): row for row in (payload.get("statusContract") or {}).get("widgetStatus") or []
    }

    def fields(nodes):
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            if node.get("type") == "field":
                yield node
            else:
                yield from fields(node.get("children"))

    for node in fields((payload.get("layoutContract") or {}).get("containerTree")):
        info = node.get("fieldInfo") or {}
        descriptor = info.get("relation_entry") or info.get("relationEntry") or {}
        context = info.get("relationContext") or {}
        field = context.get("field") or node.get("name") or info.get("name") or node.get("fieldCode")
        if field not in SURVEY:
            continue
        presentation = descriptor.get("search_dialog") or {}
        execution = presentation.get("execution") or {}
        snapshots.append({
            "field": field, "type": info.get("type"), "model": descriptor.get("relation_model"),
            "read": descriptor.get("can_read"), "dialog": bool(presentation),
            "visible_branch": id(node) in visible, "static_invisible": node.get("invisible") is True,
            "readonly": statuses.get(node.get("widgetId"), {}).get("readonly"),
            "status": statuses.get(node.get("widgetId"), {}).get("mode"),
            "execution": execution.get("available"), "reason": execution.get("reason_code"),
        })
    return snapshots


def audit(registry, uid, context):
    results = {}
    contracts = {}
    preceding = {}
    # Reverse the order on the second pass. Fresh cursors isolate ORM caches.
    for number, modes in enumerate((
        ("baseline", "compact_tree", "omit_eight"),
        ("omit_eight", "compact_tree", "baseline"),
    ), start=1):
        for mode in modes:
            with registry.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                actor = api.Environment(cursor, uid, dict(context), su=False)
                print(f"PERF09_PROGRESS=attribution:{number}:{mode}", flush=True)
                payload, measurement, originals = read_dialogs(actor, mode)
                results[f"{number}:{mode}"] = measurement
                contracts[f"{number}:{mode}"] = payload
                if mode == "baseline":
                    preceding = originals
                cursor.rollback()
    # Only the presentation is replayed on demand, using the same trusted
    # environment facts captured in the request above. No new RPC is exposed.
    lazy = []
    with registry.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        for model, (parent_model, target_context, original) in preceding.items():
            actor = api.Environment(cursor, uid, target_context, su=False)
            measured = start(cursor)
            actual = ASSEMBLER(actor)._build_relation_search_dialog_contract(model, model_name=parent_model)
            lazy.append({"model": model, **delta(cursor, measured), "identical": not list(changed(original, actual))})
        cursor.rollback()
    parity = {}
    for number in (1, 2):
        reference = contracts[f"{number}:baseline"]
        compact = contracts[f"{number}:compact_tree"]
        omitted = contracts[f"{number}:omit_eight"]
        parity[str(number)] = {
            "compact_all": [".".join(path) for path in changed(reference, compact)],
            "omit_without_dialogs": [
                ".".join(path) for path in changed(without_dialogs(reference), without_dialogs(omitted))
            ],
            "before": survey_contract(reference),
            "after": survey_contract(omitted),
        }
    substitutions = {"e1": {}, "e2": {}, "e3": {}}
    failures = []
    paired = []

    def run(mode):
        with registry.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            actor = api.Environment(cursor, uid, dict(context), su=False)
            result = read_dialogs(actor, mode, substitutions)
            cursor.rollback()
            return result

    available = []
    for mode in substitutions:
        print(f"PERF09_PROGRESS=seed:{mode}", flush=True)
        try:
            run(f"seed_{mode}")
        except (ValueError, TypeError, AttributeError) as error:
            failures.append({"mode": mode, "phase": "seed", "type": type(error).__name__})
        else:
            if substitutions[mode]:
                available.append(mode)
            else:
                failures.append({"mode": mode, "phase": "seed", "type": "MissingSourceFacts"})
    for index in range(5):
        pair = {}
        mode_order = ["baseline", *available]
        if index % 2:
            mode_order.reverse()
        for mode in mode_order:
            print(f"PERF09_PROGRESS=causal:{index + 1}:{mode}", flush=True)
            try:
                payload, cost, _ = run(mode)
                pair[mode] = payload, cost
            except (ValueError, TypeError, AttributeError) as error:
                failures.append({"mode": mode, "phase": "pair", "type": type(error).__name__})
        if "baseline" in pair:
            paired.append({
                mode: {**cost, "diff_paths": [".".join(path) for path in changed(pair["baseline"][0], payload)]}
                for mode, (payload, cost) in pair.items()
            })
    return {
        "runs": results, "parity": parity, "lazy_presentation": lazy,
        "replay_key_counts": {stage: len(values) for stage, values in substitutions.items()},
        "paired_handler_replay": paired, "replay_failures": failures,
    }


if env.cr.dbname != "sc_frontend_acceptance":
    raise ValueError("Expected disposable release fixture database")
os.environ["SC_CREATE_INITIALIZATION_SCENE"] = SCENE
env.cr.rollback()
env.cr.execute("SET TRANSACTION READ ONLY")
fixture_uid, fixture_context = payment_scope(env)
env.cr.rollback()
print("PERF09_RESULT=" + json.dumps(audit(env.registry, fixture_uid, fixture_context), ensure_ascii=False), flush=True)
