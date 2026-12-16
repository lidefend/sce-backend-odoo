"""Attribute the existing native source path in a disposable read-only fixture."""
import ast
from collections import Counter, defaultdict
from copy import deepcopy
from functools import wraps
from inspect import getsourcelines
import json
import os
from pathlib import Path
import re
import sys
from textwrap import dedent
from time import perf_counter_ns
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import (
    PageAssembler,
    _RELATION_SEARCH_DIALOG_HOT_CACHE,
)
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
STEPS = (
    (682, "S01", ("effective_context", "action")),
    (706, "S02", ("fields",)),
    (836, "S03", ("views", "view_field_requirements", "view_ids_by_type")),
    (877, "S04", ("search",)),
    (886, "S05", ()),
    (950, "S06", ("permissions", "delete_policy")),
    (971, "S07", ("buttons", "toolbar")),
    (1009, "S08", ("reports", "workflow", "validator")),
    (1117, "S01", ("head", "action_identity", "action_view_set", "action_entry_refs")),
    (1156, "S09", ("record", "access_policy", "form_ui_labels", "business_actions")),
)
TABLE = re.compile(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+"?([a-z][a-z0-9_]*)', re.I)
SOURCE = UiContractV2Handler._dispatch_native_surface_source
ASSEMBLE = PageAssembler.assemble_page_contract
DIALOG = PageAssembler._build_relation_search_dialog_contract
PARAMS = {
    "source_type": "scene_contract", "scene_key": SCENE,
    "create_initialization": True, "view_type": "form", "render_profile": "create",
    "client_type": "web_pc", "delivery_profile": "full",
    "accepted_contract_versions": ["2.7.x"],
    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
}


def bytes_of(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str).encode())


def typed_equal(a, b):
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(typed_equal(value, b[key]) for key, value in a.items())
    if isinstance(a, list):
        return len(a) == len(b) and all(typed_equal(x, y) for x, y in zip(a, b))
    return a == b


class SourceProfile:
    def __init__(self, cursor, reference=None):
        self.cursor = cursor
        self.reference = reference
        self.source_result = None
        self.capture_requested = False
        self.active = "after_source"
        self.points = defaultdict(lambda: dict(ms=0.0, sql=0, output_bytes={}))
        self.queries = Counter()
        self.dialog_depth = 0
        self.dialog_count = 0
        self.source_count = 0
        self.last = None

    def advance(self, stage):
        now = perf_counter_ns()
        if self.last is not None:
            self.points[self.active]["ms"] += (now - self.last) / 1e6
        self.active = stage
        self.last = now

    def enter_stage(self, stage, completed, names, local_values):
        self.advance(stage)
        if completed:
            data = local_values.get("data") or {}
            keys = {
                name: bytes_of(data[name] if name in data else local_values[name])
                for name in names if name in data or name in local_values
            }
            if completed == "S03":
                keys.update({
                    f"view:{view_type}": bytes_of(view)
                    for view_type, view in data.get("views", {}).items()
                })
            if completed == "S05":
                entries = {
                    name: field["relation_entry"] for name, field in data.get("fields", {}).items()
                    if isinstance(field, dict) and isinstance(field.get("relation_entry"), dict)
                }
                keys["relation_entries"] = bytes_of(entries)
            self.points[completed]["output_bytes"].update(keys)
        self.last = perf_counter_ns()

    def bounded_assembler(self):
        # Compile the exact producer with only eleven boundary calls. This
        # avoids Python-wide tracing and leaves all routed work uninstrumented
        # except for the named source boundaries and cursor SQL attribution.
        lines, first_line = getsourcelines(ASSEMBLE)
        tree = ast.parse(dedent("".join(lines)))
        function = tree.body[0]
        scheduled = [(first_line + 7, "", "S01", ())]
        for index, (boundary, phase, keys) in enumerate(STEPS):
            next_phase = STEPS[index + 1][1] if index + 1 < len(STEPS) else "S10"
            scheduled.append((boundary, phase, next_phase, keys))
        statements = []
        for node in function.body:
            while scheduled and first_line + node.lineno - 1 >= scheduled[0][0]:
                _, previous, phase, keys = scheduled.pop(0)
                marker = ast.parse(f"__perf10_mark({phase!r}, {previous!r}, {keys!r}, locals())").body[0]
                statements.append(ast.copy_location(marker, node))
            statements.append(node)
        if scheduled:
            raise ValueError("source boundary no longer maps to the exact producer")
        function.body = statements
        tree = ast.increment_lineno(ast.fix_missing_locations(tree), first_line - 1)
        namespace = {**ASSEMBLE.__globals__, "__perf10_mark": self.enter_stage}
        exec(compile(tree, ASSEMBLE.__code__.co_filename, "exec"), namespace)
        return namespace[ASSEMBLE.__name__]

    def dispatch(self, actor, elevated, parameters, *, carrier=None):
        if parameters.get("model") != "payment.request":
            return SOURCE(actor, elevated, parameters, carrier=carrier)
        self.source_count += 1
        self.advance("S10")
        try:
            if self.reference is not None:
                expected_actor, expected_context, expected_parameters, reference = self.reference
                if (actor.uid, actor.su, actor.cr.dbname) != expected_actor:
                    raise ValueError("source replay subject changed")
                if not typed_equal(dict(actor.context), expected_context) or not typed_equal(parameters, expected_parameters):
                    raise ValueError("source replay input changed")
                return deepcopy(reference)
            result = SOURCE(actor, elevated, parameters, carrier=carrier)
            self.advance("S10")
            self.points["S10"]["output_bytes"] = {
                "source": bytes_of(result[0]),
                "native_form_projection": bytes_of(result[0].get("nativeFormProjection")),
                "source_meta": bytes_of(result[1]),
            }
            if self.capture_requested:
                self.source_result = (
                    (actor.uid, actor.su, actor.cr.dbname), deepcopy(dict(actor.context)),
                    deepcopy(parameters), deepcopy(result),
                )
            self.last = perf_counter_ns()
            return result
        finally:
            self.advance("after_source")

    def dialog(self, assembler, *args, **kwargs):
        self.dialog_count += 1
        stage = self.active
        if self.dialog_depth == 0:
            self.advance("source_dialogs" if stage == "S05" else "after_source_dialogs")
        self.dialog_depth += 1
        try:
            return DIALOG(assembler, *args, **kwargs)
        finally:
            self.dialog_depth -= 1
            if self.dialog_depth == 0:
                self.advance(stage)

    def query_wrapper(self, method):
        @wraps(method)
        def execute(cursor, query, *args, **kwargs):
            if cursor is not self.cursor:
                return method(cursor, query, *args, **kwargs)
            before = cursor.sql_log_count
            result = method(cursor, query, *args, **kwargs)
            count = cursor.sql_log_count - before
            stage = self.active
            self.points[stage]["sql"] += count
            raw = getattr(query, "code", query)
            match = TABLE.search(raw) if isinstance(raw, str) else None
            # Store only the first table and repository function. The SQL
            # string, parameters, records and business values stay in memory.
            table = match.group(1).lower() if match else "(other)"
            frame = sys._getframe(1)
            while frame and "/smart_core/" not in frame.f_code.co_filename and "/smart_construction_core/" not in frame.f_code.co_filename:
                frame = frame.f_back
            caller = f"{Path(frame.f_code.co_filename).name}:{frame.f_code.co_name}" if frame else "(odoo)"
            self.queries[(stage, table, caller)] += count
            return result
        return execute

    def run(self, actor, *, capture=False):
        cursor_type = type(actor.cr)
        dialog = self.dialog

        def dialog_wrapper(assembler, *args, **kwargs):
            return dialog(assembler, *args, **kwargs)

        self.capture_requested = capture
        bounded_assembler = self.bounded_assembler()
        with patch.dict(_RELATION_SEARCH_DIALOG_HOT_CACHE, clear=True), \
             patch.object(PageAssembler, "assemble_page_contract", bounded_assembler), \
             patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(self.dispatch)), \
             patch.object(PageAssembler, "_build_relation_search_dialog_contract", dialog_wrapper), \
             patch.object(cursor_type, "execute", self.query_wrapper(cursor_type.execute)):
            self.advance("after_source")
            measured = self.cursor.sql_log_count
            try:
                result = UiContractV2Handler(actor).run({"params": PARAMS})
            finally:
                self.advance("finished")
        data = result.data
        if self.source_count != 1 or not result.ok or data.get("createInitialization", {}).get("status") != "complete":
            raise ValueError(f"unexpected source profile result code={result.code} calls={self.source_count}")
        statement_delta = self.cursor.sql_log_count - measured
        if statement_delta != sum(row["sql"] for row in self.points.values()):
            raise ValueError("source statement attribution does not reconcile")
        return data, {
            "sql": statement_delta,
            "stages": dict(self.points),
            "sql_origins": [
                {"stage": stage, "table": table, "caller": caller, "count": count}
                for (stage, table, caller), count in self.queries.most_common() if count
            ],
            "dialog_count": self.dialog_count,
            "delivered_bytes": {key: bytes_of(value) for key, value in data.items()},
        }


def payment_scope(shell):
    user = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    user.ensure_one()
    fixture = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    company = user.company_id.id
    allowed = user._sc_authorized_company_ids()
    if company != fixture.company_id.id or company not in allowed:
        raise ValueError("fixture scope does not match finance")
    return user.id, {
        "allowed_company_ids": [company, *[item for item in allowed if item != company]],
        "lang": user.lang, "tz": user.tz, "trace_id": "perf10-native-source",
    }


def run(registry, uid, context):
    def sample(reference=None, capture=False):
        with registry.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            actor = api.Environment(cursor, uid, context, su=False)
            probe = SourceProfile(cursor, reference=reference)
            data, evidence = probe.run(actor, capture=capture)
            cursor.rollback()
            return data, evidence, probe.source_result

    print("PERF10_PROGRESS=warmup", flush=True)
    _, cold, reference = sample(capture=True)
    if reference is None:
        raise ValueError("source profile produced no replay reference")
    rows = []
    for index in range(5):
        print(f"PERF10_PROGRESS=pair:{index + 1}", flush=True)
        if index % 2:
            comparison, e3, _ = sample(reference)
            baseline, original, _ = sample()
        else:
            baseline, original, _ = sample()
            comparison, e3, _ = sample(reference)
        rows.append({
            "baseline": original, "e3": e3,
            "parity": typed_equal(baseline, comparison),
        })
    return {"protocol": "perf10-source-exclusive/v1", "cold": cold, "pairs": rows}


if env.cr.dbname != "sc_frontend_acceptance":
    raise ValueError("expected disposable frontend acceptance database")
os.environ["SC_CREATE_INITIALIZATION_SCENE"] = SCENE
env.cr.rollback()
env.cr.execute("SET TRANSACTION READ ONLY")
fixture_uid, fixture_context = payment_scope(env)
env.cr.rollback()
print("PERF10_RESULT=" + json.dumps(run(env.registry, fixture_uid, fixture_context)), flush=True)
