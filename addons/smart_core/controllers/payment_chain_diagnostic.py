"""Disposable payment fixture profiler. Reports no record values or SQL text."""
import base64
import json
import re
import sys
import time
import zlib
from contextlib import contextmanager
from contextvars import ContextVar


SCENE = "entry.smart_construction_core.menu_sc_user_payment_apply"
FIELD_NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.]{0,95}\Z")
# Exact Python code ownership is used even when Odoo wraps a decorated method.
STAGES = {
    "ui_contract_v2.py": {
        "handle", "_create_defaults_fingerprint", "_resolve_scene_delivery_envelope",
        "_resolve_scene_native_request", "_client_contract_etag",
        "_project_action_group_entitlements", "_project_v2_source_policies",
        "_project_native_form_view", "_refresh_native_form_projection",
        "project_onchange_authorization", "_capture_onchange_authorization",
        "_dispatch_native_surface_source", "_project_form_relation_actions",
    },
    "api_onchange.py": {
        "handle", "_read_onchange_authorization", "_with_v2_patch_if_requested",
        "_normalize_values", "_normalize_patch", "_normalize_domain_patch",
        "_normalize_modifiers_patch", "_normalize_warning_list", "_normalize_line_patches",
    },
    "runtime_route_authority.py": {"published_route_authority", "published_native_scene_rows"},
    "action_dispatcher.py": {"dispatch", "_dispatch_resolved"},
    "page_assembler.py": {
        "assemble_page_contract", "_inject_create_defaults", "ensure_native_view_identity", "_to_fields_map",
        "_resolve_search_view_projection", "_resolve_action_from_payload",
        "_canonicalize_page_action", "_validate_requested_action_view",
    },
    "app_view_config.py": {"_generate_from_fields_view_get", "_safe_get_view_data", "_runtime_filter", "_fallback_parse"},
    "contract_Parser.py": {"parse_odoo_view", "_get_and_parse_view"},
    "base.py": {"_lossless_parse_xml"},
    "app_model_config.py": {"_generate_from_ir_model", "get_model_contract"},
    "contract_governance_filter.py": {"apply_runtime_filter"},
    "native_onchange_spec.py": {"build_native_onchange_spec"},
    "load_contract_response_cache.py": {"build_projection_source_token", "get", "get_assembled"},
    "ui_base_contract_asset_repository.py": {"get_runtime_source_asset"},
    "native_view_parsed_cache.py": {"fetch"},
    "unified_page_contract_v2_assembler.py": {
        "assemble_unified_page_contract_v2", "_assemble_unified_page_contract_v2",
        "_assemble_ui_contract", "_assemble_native_form_projection",
        "project_runtime_business_actions", "hydrate_final_layout_modifier_status",
    },
    "native_relation_search.py": {"project_relation_search"},
    "relation_action_authority.py": {"project_relation_origins"},
    "action_guidance.py": {"project_native_action_guidance"},
    "unified_page_contract_v2_modifier_dependencies.py": {"hydrate_final_modifier_dependencies"},
    "ui_contract_v2_projection.py": {
        "project_onchange_widget_status", "apply_field_policies_to_v2_status",
        "project_v2_collaboration_policies",
    },
    "node_component_validation.py": {"validate_final_nodes", "validate_delivered_references"},
    "node_component_capabilities.py": {"validate_component_capabilities"},
    "unified_page_contract_v2_delivery_requirements.py": {"validate_contract_v2_delivery_requirements"},
    "contract_lifecycle.py": {"seal_unified_page_contract"},
    "unified_page_contract_v2_client.py": {"trim_unified_page_contract_v2"},
    "ui_contract_v2_authority.py": {
        "seal_runtime_contract", "resolve_scene_delivery_envelope", "resolve_scene_native_request",
    },
}
_ACTIVE_TRACE = ContextVar("active_payment_chain_trace", default=None)
NATIVE = {"default_get", "fields_get", "get_view", "_get_view", "_get_view_cache", "onchange"}


def is_payment_chain_request(intent, params):
    if params.get("record_id") or params.get("res_id"):
        return False
    if intent == "ui.contract.v2":
        return params.get("scene_key") == SCENE and params.get("render_profile") == "create"
    if params.get("model") != "payment.request":
        return False
    if intent == "api.onchange":
        return True
    return intent == "api.data" and params.get("op") == "default_get"


def query_count(cursor):
    value = getattr(cursor, "sql_log_count", getattr(cursor, "query_count", None))
    return value if type(value) is int else None


class PaymentChainTrace:
    def __init__(self, cursor):
        self.cursor = cursor
        self._stack = []
        self.stages = {}
        self.defaults = []
        self.total_ms = 0
        self.sql = None
        self._code_labels = {}

    def _label(self, code):
        if code not in self._code_labels:
            filename = code.co_filename
            file = filename.rsplit("/", 1)[-1]
            name = code.co_name
            label = None
            if name in NATIVE and any(
                root in filename for root in ("/odoo/", "/smart_core/", "/smart_construction_core/")
            ):
                label = f"odoo.{name}"
            elif "/smart_core/" in filename and name in STAGES.get(file, ()):
                label = f"{file[:-3]}.{name}"
            self._code_labels[code] = label
        return self._code_labels[code]

    def _observe(self, frame, event, _arg):
        if _ACTIVE_TRACE.get() is not self:
            return
        if event == "call":
            label = self._label(frame.f_code)
            if label is None:
                return
            model = None
            if label == "odoo.default_get":
                variables = frame.f_locals
                model = getattr(variables.get("self"), "_name", None)
                # Native override/super calls belong to one logical call.
                if any(item[1] == label and item[6] == model for item in self._stack):
                    return
                fields = variables.get("fields_list", variables.get("fields"))
                if len(self.defaults) < 32 and isinstance(model, str) and FIELD_NAME.fullmatch(model):
                    self.defaults.append({
                        "parent": self._stack[-1][1] if self._stack else None,
                        "model": model,
                        "fields": [
                            name for name in fields
                            if isinstance(name, str) and FIELD_NAME.fullmatch(name)
                        ] if isinstance(fields, (list, tuple)) else None,
                    })
            self._stack.append([
                frame, label, time.perf_counter(), query_count(self.cursor), 0.0, 0, model,
            ])
        elif event == "return" and self._stack and self._stack[-1][0] is frame:
            _, label, started, query_start, child_ms, child_sql, _ = self._stack.pop()
            duration = (time.perf_counter() - started) * 1000
            query_end = query_count(self.cursor)
            queries = query_end - query_start if query_end is not None and query_start is not None else None
            if self._stack:
                self._stack[-1][4] += duration
                self._stack[-1][5] += queries or 0
            row = self.stages.setdefault(label, {
                "calls": 0, "total_ms": 0.0, "self_ms": 0.0, "sql": 0 if queries is not None else None,
                "sql_self": 0 if queries is not None else None,
            })
            row["calls"] += 1
            row["total_ms"] += duration
            row["self_ms"] += max(0.0, duration - child_ms)
            if row["sql"] is not None and queries is not None:
                row["sql"] += queries
                row["sql_self"] += max(0, queries - child_sql)

    @contextmanager
    def observe(self):
        if sys.getprofile() is not None:
            raise RuntimeError("payment diagnostics cannot replace an active profiler")
        started = time.perf_counter()
        query_start = query_count(self.cursor)
        token = _ACTIVE_TRACE.set(self)
        sys.setprofile(self._observe)
        try:
            yield
        finally:
            sys.setprofile(None)
            _ACTIVE_TRACE.reset(token)
            self.total_ms = (time.perf_counter() - started) * 1000
            query_end = query_count(self.cursor)
            if query_end is not None and query_start is not None:
                self.sql = query_end - query_start
            self._stack.clear()

    def encode(self, phases, phase_queries, dispatch):
        for row in self.stages.values():
            for key in ("total_ms", "self_ms"):
                row[key] = round(row[key], 3)
        payload = {
            "total_ms": round(self.total_ms, 3),
            "sql": self.sql,
            "stages": self.stages,
            "default_get": self.defaults,
            "transport": {
                "phases": [
                    {"name": name, "ms": round(ms, 3), "sql": queries}
                    for (name, ms), queries in zip(phases, phase_queries)
                ],
                "dispatch": {name: round(ms, 3) for name, ms in dispatch},
            },
        }
        return base64.urlsafe_b64encode(zlib.compress(json.dumps(payload, separators=(",", ":")).encode())).decode()
