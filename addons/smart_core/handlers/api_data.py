# -*- coding: utf-8 -*-
# 📄 smart_core/handlers/api_data.py
# 统一数据读取意图（P0）：list / read / count
# - list:  search + read（支持分页/排序/fields="*"）
# - read:  read(ids)
# - count: search_count

import logging
import re
from typing import Any, Dict, Tuple, List, Optional
from ast import literal_eval
import base64
import csv
import io
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from contextlib import nullcontext
from datetime import datetime, timezone
from urllib.parse import unquote

from odoo.tools.safe_eval import safe_eval
from odoo.exceptions import AccessError

try:
    from odoo.exceptions import AccessDenied, MissingError, UserError, ValidationError
except ImportError:  # pragma: no cover - lightweight boundary tests stub a minimal odoo.exceptions
    # Keep the module importable in fake-env boundary tests without pretending
    # a real business-rejection class is available: bind the missing names to a
    # private marker that no live code raises. A live Odoo runtime always takes
    # the branch above, so real classification is unaffected.
    class _OdooBusinessRejection(Exception):
        """Placeholder used only when odoo.exceptions lacks the subclass."""

    AccessDenied = MissingError = UserError = ValidationError = _OdooBusinessRejection

from odoo.http import request

from ..core.base_handler import BaseIntentHandler
from ..core.intent_operation_policy import ExecutionPolicyParameterError
from ..core.native_operation_proxy import NativeOperationProxy
from ..core.native_tax_totals import EmptyInvoiceTaxTotalsError
from ..core.collection_field_action import FIELD_ACTION_PARAM, mutation_policy, supports_field_action
from ..core.record_write_version import (
    FIELD_NOT_PROJECTED,
    FIELD_OMITTED,
    FIELD_RESULTS,
    RECORD_AVAILABLE,
    RECORD_UNAVAILABLE,
    RETURN_FIELDS_PARAM,
    TOKEN_FIELD,
    TOKEN_PREFIX,
    read_row_version,
    supports_record_version,
)
from ..core.api_data_execution_policy import (
    authoritative_context_default_fields,
    client_requested_sudo,
    merge_orm_create_defaults,
    resolve_api_data_sudo,
)
try:
    from ..core.project_context import selected_record_context_id_from_context
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from ..core.project_context import selected_project_id_from_context as selected_record_context_id_from_context
try:
    from ..core.project_context import apply_business_scope_domain
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from ..core.project_context import apply_project_scope_domain

    def apply_business_scope_domain(env_model, domain, params=None, context=None):
        return apply_project_scope_domain(env_model, domain, selected_record_context_id_from_context(params, context))
from ..core.request_params import parse_non_negative_int, parse_positive_int
from ..utils.extension_hooks import call_extension_hook_first
from ..utils.localized_display import localized_display_value
from ..core.field_presentation_usage import selection_display_values
from ..utils.reason_codes import (
    REASON_BUSINESS_RULE_FAILED,
    REASON_CONFLICT,
    REASON_CURRENCY_FIELD_MISSING,
    REASON_CURRENCY_FIELD_NOT_READABLE,
    REASON_CURRENCY_SCOPE_UNVERIFIED,
    REASON_INTERNAL_ERROR,
    REASON_MULTI_CURRENCY_AGGREGATION_PROHIBITED,
    REASON_NOT_FOUND,
    REASON_PERMISSION_DENIED,
    REASON_PROJECT_SCOPE_DENIED,
    REASON_READONLY_PROJECTION_MUTATION_DENIED,
    REASON_RECORD_VERSION_CONFLICT,
    REASON_USER_ERROR,
    failure_meta_for_reason,
)

_logger = logging.getLogger(__name__)
_NOT_NULL_COLUMN_RE = re.compile(r'null value in column "([^"]+)"', re.IGNORECASE)
_UNIQUE_VIOLATION_RE = re.compile(r"(duplicate key value|unique constraint|already exists)", re.IGNORECASE)
# Server-side diagnostics stay in the log; anything matching this must never be
# echoed back to the caller through the mutation error envelope.
_INTERNAL_LEAK_RE = re.compile(
    r"(psycopg2|Traceback|DETAIL:|HINT:|CONTEXT:|SQLSTATE|"
    r"SELECT\s|INSERT\s|UPDATE\s|DELETE\s|"
    r"/usr/|/home/|/mnt/|/var/|"
    r"\.py\", line \d+|"
    r"relation \"[^\"]+\" does not exist)",
    re.IGNORECASE,
)


def _json(o):
    return json.dumps(o, ensure_ascii=False, default=str, separators=(",", ":"))


class ApiDataHandler(BaseIntentHandler):
    ACL_MODE = 'explicit_check'
    EXECUTION_POLICIES = ('read', 'create', 'write', 'read_subject_mutation')
    EXECUTION_FAMILY = "native_crud"
    INTENT_TYPE = "api.data"
    DESCRIPTION = "通用原生数据代理：读取、创建与修改"
    VERSION = "2.1.1"
    REQUIRED_GROUPS = ["base.group_user"]
    MACHINE_ACCESS = "dynamic"
    ETAG_ENABLED = False  # 列表不缓存，避免错判
    GROUP_WINDOW_IDENTITY_VERSION = "v1"
    GROUP_WINDOW_IDENTITY_ALGO = "sha1"
    SOURCE_KIND = "odoo_orm_proxy"
    SOURCE_AUTHORITIES = ("odoo.orm", "ir.model.access", "ir.rule", "ir.model.fields")

    @classmethod
    def operation_for_params(cls, params=None):
        root = params if isinstance(params, dict) else {}
        operation = root.get("op") if "op" in root else None
        if "op" not in root:
            for key in ("payload", "params", "data", "args"):
                nested = root.get(key)
                if isinstance(nested, dict) and "op" in nested:
                    operation = nested.get("op")
                    break
        operation = str(operation or "list").strip().lower()
        if operation not in {"list", "read", "default_get", "defaults", "count", "search_count", "export_csv", "create", "write", "relation_quick_create"}:
            raise ExecutionPolicyParameterError("不支持的操作: %s" % operation)
        return operation

    @classmethod
    def execution_policy_for(cls, params=None):
        operation = cls.operation_for_params(params)
        if operation == "relation_quick_create":
            return "read_subject_mutation"
        return operation if operation in {"create", "write"} else "read"

    @classmethod
    def machine_access_for(cls, params=None):
        try:
            policy = cls.execution_policy_for(params)
        except ExecutionPolicyParameterError:
            return "deny"
        return "read" if policy == "read" else "write"

    # ----------------- 通用取参 -----------------

    def _err(self, code: int, message: str, reason_code: str = ""):
        error = {"code": code, "message": message}
        if reason_code:
            error["reason_code"] = reason_code
        return {"ok": False, "error": error}

    def _source_authority_contract(self, model: str, op: str) -> Dict[str, Any]:
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "model": str(model or ""),
            "op": str(op or ""),
            "proxy_only": True,
            "no_business_fact_authority": True,
            "field_value_passthrough_only": True,
        }

    def _read_if_none_match(self, p: Dict[str, Any]) -> str:
        if_none_match = str(self._dig(p, "if_none_match", "") or "").strip().strip('"')
        if if_none_match:
            return if_none_match
        try:
            return str((request.httprequest.headers.get("If-None-Match") or "")).strip().strip('"')
        except Exception:
            return ""

    def _build_etag(self, *, model: str, op: str, ctx: Dict[str, Any], data: Dict[str, Any], meta: Dict[str, Any]) -> str:
        src = {
            "model": model,
            "op": op,
            "uid": int(getattr(self.env, "uid", 0) or 0),
            "lang": str(ctx.get("lang") or ""),
            "allowed_company_ids": list(ctx.get("allowed_company_ids") or []),
            "meta": meta,
            "data": data,
        }
        return hashlib.sha1(_json(src).encode("utf-8")).hexdigest()

    def _collect_params(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        merged: Dict[str, Any] = {}

        def _merge(d: Any):
            if isinstance(d, dict):
                merged.update(d)

        # 1) 顶层（kwargs）
        _merge(kwargs)
        # 2) BaseIntentHandler 注入
        for attr in ("params", "payload", "_params", "_payload"):
            _merge(getattr(self, attr, None))
        # 3) 外层打包
        for key in ("payload", "params", "data", "args"):
            inner = merged.get(key)
            if isinstance(inner, dict):
                for k, v in inner.items():
                    if k not in merged:
                        merged[k] = v
        # The operation admitted by run() owns execution. Envelope metadata and
        # legacy call kwargs must not replace it after preview/scope admission.
        payload = getattr(self, "payload", None)
        params = getattr(self, "params", None)
        if isinstance(params, dict) and (params or isinstance(payload, dict) and "params" in payload):
            merged["op"] = self.operation_for_params(params)
        return merged

    def _request_context(self, p: Dict[str, Any]) -> Dict[str, Any]:
        """Merge client context over the authenticated Odoo context.

        ``with_context(dict)`` replaces the existing context in Odoo.  Keeping
        the server context preserves lang/tz/company defaults for translated
        fields while still allowing request-level overrides.  The intent
        envelope and the operation params may both carry a ``context``.  The
        operation context is the more specific authority (for example
        ``default_*`` values used by ``default_get``), so it must be merged
        last instead of being lost when the flattened parameter dictionary
        already contains the envelope context.
        """
        context = dict(getattr(self.env, "context", {}) or {})

        envelope_contexts = []
        handler_context = getattr(self, "context", None)
        if isinstance(handler_context, dict):
            envelope_contexts.append(handler_context)
        payload = getattr(self, "payload", None)
        if isinstance(payload, dict) and isinstance(payload.get("context"), dict):
            envelope_contexts.append(payload["context"])
        if isinstance(p.get("context"), dict):
            envelope_contexts.append(p["context"])

        operation_contexts = []
        handler_params = getattr(self, "params", None)
        if isinstance(handler_params, dict) and isinstance(handler_params.get("context"), dict):
            operation_contexts.append(handler_params["context"])
        for carrier_key in ("params", "data", "args"):
            carrier = p.get(carrier_key)
            if isinstance(carrier, dict) and isinstance(carrier.get("context"), dict):
                operation_contexts.append(carrier["context"])
        payload_params = payload.get("params") if isinstance(payload, dict) else None
        if isinstance(payload_params, dict) and isinstance(payload_params.get("context"), dict):
            operation_contexts.append(payload_params["context"])

        for layer in (*envelope_contexts, *operation_contexts):
            context.update(layer)
        if "active_test" not in context:
            context["active_test"] = self._get_bool(p, "active_test", True)
        company_id, company_error = parse_positive_int(self._dig(p, "company_id", None), allow_empty=True)
        if company_error:
            return context
        if company_id:
            context["allowed_company_ids"] = [company_id]
            context["company_id"] = company_id
        op = self.operation_for_params(p)
        project_scope_candidate = self._dig(p, "current_project_id", None)
        if op not in {"create", "write", "relation_quick_create"}:
            project_scope_candidate = project_scope_candidate or self._dig(p, "project_id", None)
        project_id, project_error = parse_positive_int(project_scope_candidate, allow_empty=True)
        if not project_error and project_id:
            context["current_project_id"] = project_id
            context.setdefault("default_project_id", project_id)
        operation_strategy = str(
            self._dig(p, "operation_strategy", None)
            or self._dig(p, "operationStrategy", None)
            or ""
        ).strip()
        if operation_strategy:
            context["operation_strategy"] = operation_strategy
        return context

    def _dig(self, p: Dict[str, Any], key: str, default=None):
        if not isinstance(p, dict):
            return default
        if key in p:
            return p.get(key, default)
        for nest in ("payload", "params", "data", "args"):
            v = p.get(nest) or {}
            if isinstance(v, dict) and key in v:
                return v.get(key, default)
        return default

    def _dig_in(self, obj: Any, path: str, default=None):
        try:
            cur = obj
            for seg in path.split("."):
                if not isinstance(cur, dict) or seg not in cur:
                    return default
                cur = cur[seg]
            return cur
        except Exception:
            return default

    def _get_str(self, p: Dict[str, Any], key: str, default: str = "") -> str:
        v = self._dig(p, key, None)
        if v is None:
            return default
        try:
            return str(v)
        except Exception:
            return default

    def _get_bool(self, p: Dict[str, Any], key: str, default=False) -> bool:
        v = self._dig(p, key, None)
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return bool(v)
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "y", "on")
        return default

    def _get_int(self, p: Dict[str, Any], key: str, default: int = 0) -> int:
        v = self._dig(p, key, None)
        try:
            return int(v)
        except Exception:
            return default

    def _read_positive_param(self, p: Dict[str, Any], key: str, default: int):
        value, error = parse_positive_int(self._dig(p, key, None), allow_empty=True)
        if error:
            return 0, self._err(400, f"{key} 无效")
        return value or default, None

    def _read_non_negative_param(self, p: Dict[str, Any], key: str, default: int):
        value, error = parse_non_negative_int(self._dig(p, key, None), allow_empty=True)
        if error:
            return 0, self._err(400, f"{key} 无效")
        return default if value is None else value, None

    def _get_list(self, p: Dict[str, Any], key: str, default: Optional[List] = None) -> List:
        v = self._dig(p, key, None)
        if v is None:
            return list(default or [])
        # 特判 fields="*"
        if key == "fields" and v == "*":
            return ["*"]
        if isinstance(v, list):
            return v
        if isinstance(v, str):
            s = v.strip()
            if key == "fields" and (s == "*" or ("," in s and not s.startswith("["))):
                if s == "*":
                    return ["*"]
                return [x.strip() for x in s.split(",") if x.strip()]
            if s.startswith("["):
                try:
                    arr = literal_eval(s)
                    return arr if isinstance(arr, list) else list(default or [])
                except Exception:
                    return list(default or [])
        return list(default or [])

    def _read_fields_param(self, p: Dict[str, Any], default: Optional[List] = None):
        raw = self._dig(p, "fields", None)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return list(default or []), None
        if raw == "*":
            return ["*"], None
        if isinstance(raw, list):
            fields = [str(item).strip() for item in raw if str(item).strip()]
            return fields, None
        if isinstance(raw, str):
            text = raw.strip()
            if text == "*":
                return ["*"], None
            if "," in text and not text.startswith("["):
                return [item.strip() for item in text.split(",") if item.strip()], None
            if text.startswith("["):
                try:
                    parsed = literal_eval(text)
                except Exception:
                    return [], self._err(400, "fields 无效")
                if not isinstance(parsed, list):
                    return [], self._err(400, "fields 无效")
                return [str(item).strip() for item in parsed if str(item).strip()], None
        return [], self._err(400, "fields 无效")

    def _read_domain_param(self, p: Dict[str, Any]):
        raw = self._dig(p, "domain", None)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return [], None
        if isinstance(raw, list):
            return raw, None
        if isinstance(raw, str):
            text = raw.strip()
            if not text.startswith("["):
                return [], self._err(400, "domain 无效")
            try:
                parsed = literal_eval(text)
            except Exception:
                try:
                    parsed = safe_eval(text, {})
                except Exception:
                    return [], self._err(400, "domain 无效")
            if not isinstance(parsed, list):
                return [], self._err(400, "domain 无效")
            return parsed, None
        return [], self._err(400, "domain 无效")

    def _read_group_by_param(self, p: Dict[str, Any], key: str = "group_by"):
        raw = self._dig(p, key, None)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return None, None
        if isinstance(raw, str):
            text = raw.strip()
            if "," in text:
                items = [part.strip() for part in text.split(",") if part.strip()]
                return (items or None), None
            return text, None
        if isinstance(raw, (tuple, list)):
            items = [str(part).strip() for part in raw if str(part).strip()]
            if not items:
                return None, None
            return (items if len(items) > 1 else items[0]), None
        return None, self._err(400, f"{key} 无效")

    def _read_search_term_param(self, p: Dict[str, Any]) -> str:
        for key in ("search_term", "searchTerm", "search", "keyword", "q"):
            value = self._dig(p, key, None)
            if value is None:
                continue
            try:
                term = str(value).strip()
            except Exception:
                term = ""
            if term:
                return term
        return ""

    def _read_ids_param(self, p: Dict[str, Any], key: str = "ids"):
        raw = self._dig(p, key, None)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            return [], self._err(400, f"缺少参数 {key}")
        if isinstance(raw, list):
            values = raw
        elif isinstance(raw, str):
            text = raw.strip()
            if text.startswith("["):
                try:
                    parsed = literal_eval(text)
                except Exception:
                    return [], self._err(400, f"{key} 无效")
                if not isinstance(parsed, list):
                    return [], self._err(400, f"{key} 无效")
                values = parsed
            elif "," in text:
                values = [part.strip() for part in text.split(",")]
            else:
                values = [text]
        else:
            values = [raw]
        out: List[int] = []
        for value in values:
            parsed, error = parse_positive_int(value)
            if error:
                return [], self._err(400, f"{key} 无效")
            out.append(parsed)
        if not out:
            return [], self._err(400, f"缺少参数 {key}")
        return out, None

    def _normalize_domain(self, val) -> List:
        if val is None:
            return []
        if isinstance(val, list):
            return val
        if isinstance(val, str):
            s = val.strip()
            if not s:
                return []
            if s.startswith("["):
                try:
                    return literal_eval(s)
                except Exception:
                    try:
                        res = safe_eval(s, {})
                        return res if isinstance(res, list) else []
                    except Exception:
                        return []
        return []

    def _normalize_group_by(self, val):
        if val is None:
            return None
        if isinstance(val, str):
            text = val.strip()
            if not text:
                return None
            if "," in text:
                items = [part.strip() for part in text.split(",") if part.strip()]
                return items or None
            return text
        if isinstance(val, (tuple, list)):
            items = [str(part).strip() for part in val if str(part).strip()]
            if not items:
                return None
            return items if len(items) > 1 else items[0]
        return None

    def _build_group_key(self, field_name: str, value: Any) -> str:
        field_part = str(field_name or "group").strip() or "group"
        if isinstance(value, (str, int, float, bool)):
            value_part = str(value)
        else:
            try:
                value_part = json.dumps(value, ensure_ascii=False, default=str)
            except Exception:
                value_part = str(value)
        return f"{field_part}:{value_part}"

    def _normalize_group_page_offsets(self, val):
        out: Dict[str, int] = {}
        if val in (None, ""):
            return out, None
        if isinstance(val, dict):
            for raw_key, raw_offset in val.items():
                key = str(raw_key or "").strip()
                if not key:
                    return {}, self._err(400, "group_page_offsets 无效")
                offset, offset_error = parse_non_negative_int(raw_offset)
                if offset_error:
                    return {}, self._err(400, "group_page_offsets 无效")
                out[key] = offset
            return out, None
        if isinstance(val, str):
            text = val.strip()
            if not text:
                return out, None
            # 兼容 route 风格: k1:0;k2:3（key 可能经过 encodeURIComponent）
            for pair in text.split(";"):
                if ":" not in pair:
                    return {}, self._err(400, "group_page_offsets 无效")
                raw_key, raw_offset = pair.split(":", 1)
                key = unquote(str(raw_key or "").strip())
                if not key:
                    return {}, self._err(400, "group_page_offsets 无效")
                offset, offset_error = parse_non_negative_int(raw_offset)
                if offset_error:
                    return {}, self._err(400, "group_page_offsets 无效")
                out[key] = offset
            return out, None
        return {}, self._err(400, "group_page_offsets 无效")

    def _primary_group_by_field(self, group_by) -> str:
        if isinstance(group_by, str):
            return group_by.strip()
        if isinstance(group_by, (tuple, list)) and group_by:
            return str(group_by[0] or "").strip()
        return ""

    def _selection_label(self, env_model, field_name: str, value):
        field = env_model._fields.get(field_name)
        if not field:
            return str(value)
        try:
            selection = field.selection
            if callable(selection):
                selection = selection(env_model)
            pairs = selection or []
            mapping = {str(key): str(label) for key, label in pairs if key is not None}
            return mapping.get(str(value), str(value))
        except Exception:
            return str(value)

    def _normalize_group_item(self, env_model, field_name: str, value):
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            return {
                "value": value[0],
                "label": str(self._localized_display_value(env_model, field_name, value)[1] or ""),
            }
        if value in (False, None):
            return {"value": None, "label": "未设置"}
        field = env_model._fields.get(field_name)
        ftype = str(getattr(field, "type", "") or "").strip().lower() if field else ""
        if ftype == "selection":
            return {"value": value, "label": self._selection_label(env_model, field_name, value)}
        return {
            "value": value,
            "label": str(self._localized_display_value(env_model, field_name, value) or ""),
        }

    def _build_group_summary(self, env_model, domain, group_by, limit: int = 20):
        return self._build_group_summary_with_offset(env_model, domain, group_by, limit=limit, offset=0)

    def _build_group_summary_with_offset(self, env_model, domain, group_by, limit: int = 20, offset: int = 0):
        field_name = self._primary_group_by_field(group_by)
        if not field_name:
            return []
        name = field_name.split(":", 1)[0]
        if name not in env_model._fields:
            return []
        limit = max(1, min(int(limit or 20), 50))
        offset = max(0, int(offset or 0))
        try:
            rows = env_model.read_group(domain or [], ([field_name] if name == field_name else []), [field_name], offset=offset, limit=limit, lazy=False)
        except Exception:
            _logger.exception("read_group failed model=%s group_by=%s", env_model._name, field_name)
            return []
        out = []
        count_key = f"{field_name}_count"
        for row in rows or []:
            normalized = self._normalize_group_item(env_model, field_name, row.get(field_name))
            group_key = self._build_group_key(field_name, normalized.get("value"))
            out.append(
                {
                    "group_key": group_key,
                    "field": field_name,
                    "value": normalized.get("value"),
                    "label": normalized.get("label"),
                    "count": int(row.get(count_key) or row.get("__count") or 0),
                    "domain": row.get("__domain") if isinstance(row.get("__domain"), list) else [],
                }
            )
        return out

    def _count_group_total(self, env_model, domain, group_by) -> Optional[int]:
        field_name = self._primary_group_by_field(group_by)
        if not field_name:
            return None
        name = field_name.split(":", 1)[0]
        if name not in env_model._fields:
            return None
        try:
            rows = env_model.read_group(domain or [], ([field_name] if name == field_name else []), [field_name], lazy=False)
        except Exception:
            _logger.exception("read_group total failed model=%s group_by=%s", env_model._name, field_name)
            return None
        return len(rows or [])

    def _build_numeric_aggregates(self, env_model, domain, fields_safe: List[str]) -> Dict[str, Dict[str, Any]]:
        numeric_types = {"integer", "float", "monetary"}
        is_number = lambda value: isinstance(value, (int, float)) and not isinstance(value, bool)
        aggregate_fields = []
        for field_name in fields_safe or []:
            field = env_model._fields.get(field_name)
            field_type = str(getattr(field, "type", "") or "").strip().lower() if field else ""
            if (
                field_name != "id"
                and field_type in numeric_types
                and bool(getattr(field, "store", False))
                and bool(getattr(field, "column_type", None))
            ):
                aggregate_fields.append(field_name)
        if not aggregate_fields:
            return {}
        if getattr(env_model, "_auto", True) is False:
            try:
                rows = env_model.read_group(
                    domain or [],
                    [f"{field_name}:sum" for field_name in aggregate_fields],
                    [],
                    lazy=False,
                )
            except Exception:
                _logger.exception("numeric aggregate read_group fallback failed model=%s", env_model._name)
            else:
                row = (rows or [{}])[0] or {}
                out: Dict[str, Dict[str, Any]] = {}
                for field_name in aggregate_fields:
                    value = row.get(f"{field_name}_sum")
                    if not is_number(value):
                        value = row.get(field_name)
                    if is_number(value):
                        out[field_name] = {"sum": value}
                if out:
                    return out
            try:
                total = env_model.search_count(domain or [])
            except Exception:
                total = None
            if total is not None and total <= 20000:
                try:
                    rows = env_model.search(domain or [], order=None, limit=None).read(aggregate_fields)
                except Exception:
                    _logger.exception("numeric aggregate read fallback failed model=%s", env_model._name)
                else:
                    out: Dict[str, Dict[str, Any]] = {}
                    for field_name in aggregate_fields:
                        total_value = 0.0
                        has_value = False
                        for row in rows or []:
                            value = row.get(field_name)
                            if is_number(value):
                                total_value += value
                                has_value = True
                        if has_value:
                            out[field_name] = {"sum": total_value}
                    return out
        out: Dict[str, Dict[str, Any]] = {}
        for field_name in aggregate_fields:
            try:
                rows = env_model.read_group(domain or [], [f"{field_name}:sum"], [], lazy=False)
            except Exception:
                _logger.exception("numeric aggregate failed model=%s field=%s", env_model._name, field_name)
                continue
            row = (rows or [{}])[0] or {}
            value = row.get(f"{field_name}_sum")
            if not is_number(value):
                value = row.get(field_name)
            if is_number(value):
                out[field_name] = {"sum": value}
        return out

    def _normalize_list_field_semantics(self, env_model, value, display_fields: List[str]) -> Dict[str, Dict[str, Any]]:
        rows = value if isinstance(value, list) else []
        display_set = set(display_fields or [])
        normalized: Dict[str, Dict[str, Any]] = {}
        for raw in rows:
            if not isinstance(raw, dict):
                continue
            display_field = str(raw.get("display_field") or "").strip()
            value_field = str(raw.get("value_field") or "").strip()
            if (
                not display_field
                or display_field not in display_set
                or not value_field
                or value_field not in env_model._fields
            ):
                continue
            if value_field not in self._filter_readable_fields(env_model, [value_field]):
                continue
            source = env_model._fields[value_field]
            source_type = str(getattr(source, "type", "") or "").strip().lower()
            aggregate = str(raw.get("aggregate") or "none").strip().lower()
            aggregation_field = str(raw.get("aggregation_field") or "").strip()
            if aggregate != "sum" or source_type not in {"integer", "float", "monetary"}:
                aggregate = "none"
                aggregation_field = ""
            elif aggregation_field != value_field:
                aggregate = "none"
                aggregation_field = ""
            normalized[display_field] = {
                "display_field": display_field,
                "value_field": value_field,
                "aggregation_field": aggregation_field,
                "sort_field": value_field if str(raw.get("sort_field") or "").strip() == value_field else "",
                "filter_field": value_field if str(raw.get("filter_field") or "").strip() == value_field else "",
                "export_field": value_field if str(raw.get("export_field") or "").strip() == value_field else "",
                "data_type": source_type,
                "currency_field": str(raw.get("currency_field") or "").strip(),
                "precision": raw.get("precision"),
                "aggregate": aggregate,
                "presentation": (
                    "relation_tags"
                    if source_type == "many2many"
                    and str(raw.get("widget") or "").strip().lower() != "many2many_binary"
                    else "default"
                ),
            }
        return normalized

    def _attach_relation_display_values(self, env_model, rows, field_semantics=None, *, attachment_fields=()):
        """Attach authorized per-record labels for selection and x2many values.

        ORM list reads intentionally preserve relational ids for mutations. The
        product renderer must not turn those ids into user-facing text, so the
        read contract carries a separate backend-owned display projection.
        """
        records = rows if isinstance(rows, list) else []
        if not records:
            return records
        projected = selection_display_values(env_model, records)
        if projected:
            for row in records:
                values = projected.get(row.get("id"))
                if values:
                    row.setdefault("__display_values", {}).update(values)
        relation_fields = {}
        detail_relations = set()
        for field_name in attachment_fields:
            field = env_model._fields.get(field_name)
            field_type = getattr(field, "type", None)
            comodel = getattr(field, "comodel_name", None)
            if field_type in {"many2many", "one2many"} and comodel == "ir.attachment":
                relation_fields[field_name] = comodel
            elif field_semantics is None and field_type == "many2many" and comodel:
                # Detail reads have no list-column semantics. Their readable
                # Many2many values use the same display projection as list tags.
                relation_fields[field_name] = comodel
                detail_relations.add(field_name)
        for display_field, semantic in (field_semantics or {}).items():
            if str(semantic.get("presentation") or "").strip() != "relation_tags":
                continue
            field_name = str(semantic.get("value_field") or display_field or "").strip()
            field = env_model._fields.get(field_name)
            field_type = str(getattr(field, "type", "") or "").strip().lower()
            comodel_name = str(getattr(field, "comodel_name", "") or "").strip()
            if field_type in {"many2many", "one2many"} and comodel_name:
                relation_fields[field_name] = comodel_name

        for field_name, comodel_name in relation_fields.items():
            ids = []
            for row in records:
                values = row.get(field_name) if isinstance(row, dict) else []
                if not isinstance(values, list):
                    continue
                for value in values:
                    if isinstance(value, int) and not isinstance(value, bool) and value > 0 and value not in ids:
                        ids.append(value)
            if not ids:
                continue
            labels = {}
            label_fields = []
            try:
                related_model = env_model.env[comodel_name]
                # ``display_name`` can be an ORM virtual field rather than an
                # entry in ``_fields`` (notably res.company). Read it when it
                # is materialized, but always fall back to the model's
                # authoritative record-name field instead of dropping the
                # entire x2many display projection.
                rec_name = str(getattr(related_model, "_rec_name", "") or "name").strip()
                label_fields = self._filter_readable_fields(
                    related_model,
                    list(dict.fromkeys(["display_name", rec_name, "name"])),
                )
                if not [name for name in label_fields if name != "id"]:
                    _logger.warning(
                        "relation display projection has no readable label field model=%s field=%s comodel=%s rec_name=%s",
                        env_model._name,
                        field_name,
                        comodel_name,
                        rec_name,
                    )
                    continue
                try:
                    related_records = (
                        related_model.search([("id", "in", ids)])
                        if field_name in detail_relations else related_model.browse(ids).exists()
                    )
                    related_rows = related_records.read(label_fields)
                except AccessError as batch_error:
                    if field_name in detail_relations:
                        raise
                    # Record rules can reject a batch because one related record
                    # is outside the caller's scope. Keep the same ACL and
                    # project labels only for records that are individually
                    # readable; never elevate this label lookup to sudo().
                    related_rows = []
                    for record_id in ids:
                        try:
                            related_rows.extend(
                                related_model.browse([record_id]).exists().read(label_fields)
                            )
                        except AccessError:
                            continue
                    if not related_rows:
                        raise batch_error
                labels = {
                    int(item.get("id")): str(
                        item.get("display_name")
                        or item.get(rec_name)
                        or item.get("name")
                        or ""
                    ).strip()
                    for item in related_rows or []
                    if isinstance(item, dict)
                    and item.get("id")
                    and str(
                        item.get("display_name")
                        or item.get(rec_name)
                        or item.get("name")
                        or ""
                    ).strip()
                }
            except AccessError:
                _logger.warning(
                    "relation display projection denied model=%s field=%s comodel=%s fields=%s",
                    env_model._name,
                    field_name,
                    comodel_name,
                    label_fields,
                )
                continue
            except Exception:
                _logger.exception(
                    "relation display projection failed model=%s field=%s comodel=%s",
                    env_model._name,
                    field_name,
                    comodel_name,
                )
                continue
            for row in records:
                if not isinstance(row, dict):
                    continue
                values = row.get(field_name)
                if not isinstance(values, list):
                    continue
                display_values = [
                    {"id": value, "label": labels[value]}
                    for value in values
                    if isinstance(value, int) and value in labels
                ]
                if display_values:
                    row.setdefault("__display_values", {})[field_name] = display_values
        return records

    def _translate_semantic_order(self, order: str, semantics: Dict[str, Dict[str, Any]]) -> str:
        translated = []
        for clause in str(order or "").split(","):
            parts = clause.strip().split()
            if not parts:
                continue
            field_name = parts[0]
            semantic = semantics.get(field_name) or {}
            source = str(semantic.get("sort_field") or "").strip()
            if source:
                parts[0] = source
            translated.append(" ".join(parts))
        return ", ".join(translated)

    def _build_semantic_aggregates(self, env_model, domain, page_rows, semantics) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        page_ids = [int(row.get("id")) for row in (page_rows or []) if isinstance(row, dict) and row.get("id")]
        for display_field, semantic in (semantics or {}).items():
            if semantic.get("aggregate") != "sum":
                continue
            source_field = str(semantic.get("aggregation_field") or "").strip()
            if not source_field:
                continue
            currency_field = str(semantic.get("currency_field") or "").strip()
            currency_ids = set()
            if semantic.get("data_type") == "monetary" and currency_field:
                if currency_field not in env_model._fields:
                    out[display_field] = {
                        "aggregate": "none",
                        "data_type": "monetary",
                        "reason_code": REASON_CURRENCY_FIELD_MISSING,
                    }
                    continue
                if currency_field not in self._filter_readable_fields(env_model, [currency_field]):
                    out[display_field] = {
                        "aggregate": "none",
                        "data_type": "monetary",
                        "currency_field": currency_field,
                        "reason_code": REASON_CURRENCY_FIELD_NOT_READABLE,
                    }
                    continue
                try:
                    currency_groups = env_model.read_group(
                        domain or [],
                        [currency_field],
                        [currency_field],
                        lazy=False,
                    )
                except Exception:
                    out[display_field] = {
                        "aggregate": "none",
                        "data_type": "monetary",
                        "currency_field": currency_field,
                        "reason_code": REASON_CURRENCY_SCOPE_UNVERIFIED,
                    }
                    continue
                currency_ids = {
                    int(value[0])
                    for row in currency_groups or []
                    for value in [row.get(currency_field)]
                    if isinstance(value, (list, tuple)) and value and value[0]
                }
                if len(currency_ids) > 1:
                    out[display_field] = {
                        "aggregate": "none",
                        "data_type": "monetary",
                        "currency_field": currency_field,
                        "reason_code": REASON_MULTI_CURRENCY_AGGREGATION_PROHIBITED,
                    }
                    continue
            total_rows = self._build_numeric_aggregates(env_model, domain, [source_field])
            total_value = (total_rows.get(source_field) or {}).get("sum")
            page_value = None
            if page_ids:
                page_domain = list(domain or []) + [("id", "in", page_ids)]
                page_rows_aggregated = self._build_numeric_aggregates(env_model, page_domain, [source_field])
                page_value = (page_rows_aggregated.get(source_field) or {}).get("sum")
            result = {
                "aggregate": "sum",
                "data_type": semantic.get("data_type"),
                "value_field": semantic.get("value_field"),
                "aggregation_field": source_field,
                "page_sum": page_value,
                "sum": total_value,
            }
            if currency_field:
                result["currency_field"] = currency_field
                if currency_ids:
                    result["currency_id"] = next(iter(currency_ids))
            if semantic.get("precision") is not None:
                result["precision"] = semantic.get("precision")
            out[display_field] = result
        return out

    def _build_group_query_fingerprint(self, model: str, domain, group_by, order: str, search_term: str, ctx: Dict[str, Any]) -> str:
        group_by_norm = self._normalize_group_by(group_by)
        stable_ctx_keys = {
            "active_test",
            "lang",
            "tz",
            "uid",
            "allowed_company_ids",
            "company_id",
        }
        stable_ctx = {
            key: value
            for key, value in (ctx if isinstance(ctx, dict) else {}).items()
            if key in stable_ctx_keys
        }
        payload = {
            "model": str(model or ""),
            "domain": domain if isinstance(domain, list) else [],
            "group_by": group_by_norm,
            "order": str(order or "").strip(),
            "search_term": str(search_term or "").strip(),
            "ctx": stable_ctx,
        }
        return hashlib.sha1(_json(payload).encode("utf-8")).hexdigest()

    def _build_group_window_id(self, group_field: str, group_offset: int, group_limit: int, fingerprint: str) -> str:
        field_part = str(group_field or "group").strip() or "group"
        offset_part = max(0, int(group_offset or 0))
        limit_part = max(1, int(group_limit or 1))
        fp_part = str(fingerprint or "").strip()[:12] or "nofp"
        return f"{field_part}:{offset_part}:{limit_part}:{fp_part}"

    def _build_group_window_digest(self, window_id: str, group_summary: List[Dict[str, Any]]) -> str:
        normalized = []
        for item in group_summary or []:
            if not isinstance(item, dict):
                continue
            normalized.append(
                {
                    "group_key": str(item.get("group_key") or "").strip(),
                    "count": int(item.get("count") or 0),
                }
            )
        payload = {
            "window_id": str(window_id or "").strip(),
            "groups": normalized,
        }
        return hashlib.sha1(_json(payload).encode("utf-8")).hexdigest()

    def _build_group_window_identity_key(self, window_id: str, window_digest: str) -> str:
        version = str(self.GROUP_WINDOW_IDENTITY_VERSION or "").strip() or "v1"
        algo = str(self.GROUP_WINDOW_IDENTITY_ALGO or "").strip().lower() or "sha1"
        wid = str(window_id or "").strip() or "-"
        wdg = str(window_digest or "").strip() or "-"
        return f"{version}:{algo}:{wid}:{wdg}"

    def _build_grouped_rows(
        self,
        env_model,
        domain,
        group_by,
        fields_safe: List[str],
        limit: int = 20,
        sample_limit: int = 3,
        group_page_size: Optional[int] = None,
        group_page_offsets: Optional[Dict[str, int]] = None,
        group_summary: Optional[List[Dict[str, Any]]] = None,
        order: str = "",
        field_semantics: Optional[Dict[str, Dict[str, Any]]] = None,
        need_aggregates: bool = False,
    ):
        summary = group_summary if isinstance(group_summary, list) else self._build_group_summary(env_model, domain, group_by, limit=limit)
        if not summary:
            return []
        row_fields = list(fields_safe or ["id", "name"])
        if "id" not in row_fields:
            row_fields.insert(0, "id")
        page_offsets = group_page_offsets if isinstance(group_page_offsets, dict) else {}
        out = []
        for item in summary:
            group_domain = item.get("domain") if isinstance(item.get("domain"), list) else []
            if not group_domain:
                continue
            count = int(item.get("count") or 0)
            requested_page_size = int(group_page_size or sample_limit or 3)
            page_limit = max(1, requested_page_size)
            group_key = self._build_group_key(str(item.get("field") or ""), item.get("value"))
            req_offset = int(page_offsets.get(group_key) or 0)
            max_offset = (max(0, count - 1) // page_limit) * page_limit
            requested_page_offset = (max(0, req_offset) // page_limit) * page_limit
            page_offset = min(requested_page_offset, max_offset)
            page_total = max(1, ((count + page_limit - 1) // page_limit))
            page_current = (page_offset // page_limit) + 1
            page_range_start = page_offset + 1 if count > 0 else 0
            page_range_end = min(count, page_offset + page_limit) if count > 0 else 0
            try:
                sample_rows, order_error, _python_order_applied = self._search_read_with_order(
                    env_model,
                    group_domain,
                    row_fields,
                    order,
                    page_limit,
                    page_offset,
                )
                if order_error:
                    sample_rows = []
            except AccessError:
                raise
            except Exception:
                _logger.exception("group sample query failed model=%s group=%s", env_model._name, item.get("label"))
                sample_rows = []
            self._attach_relation_display_values(env_model, sample_rows, field_semantics, attachment_fields=row_fields)
            sample_count = len(sample_rows)
            group_aggregates = (
                self._build_numeric_aggregates(env_model, group_domain, row_fields)
                if need_aggregates
                else {}
            )
            if need_aggregates and field_semantics:
                group_aggregates.update(
                    self._build_semantic_aggregates(
                        env_model,
                        group_domain,
                        sample_rows,
                        field_semantics,
                    )
                )
            out.append(
                {
                    "group_key": group_key,
                    "field": item.get("field"),
                    "value": item.get("value"),
                    "label": item.get("label"),
                    "count": item.get("count"),
                    "total_count": count,
                    "domain": group_domain,
                    "sample_rows": sample_rows,
                    "sample_count": sample_count,
                    "is_sampled": sample_count < count,
                    "page_requested_size": requested_page_size,
                    "page_applied_size": page_limit,
                    "page_requested_offset": req_offset,
                    "page_applied_offset": page_offset,
                    "page_max_offset": max_offset,
                    "page_clamped": page_offset != req_offset,
                    "page_offset": page_offset,
                    "page_limit": page_limit,
                    "page_size": page_limit,
                    "page_current": page_current,
                    "page_total": page_total,
                    "page_range_start": page_range_start,
                    "page_range_end": page_range_end,
                    "page_window": {
                        "start": page_range_start,
                        "end": page_range_end,
                    },
                    "page_has_prev": page_offset > 0,
                    "page_has_next": (page_offset + page_limit) < count,
                    "aggregates": group_aggregates,
                }
            )
        return out

    def _safe_eval_with_runtime(self, raw: str, *, search_input=None):
        if not isinstance(raw, str):
            return None
        text = raw.strip()
        if not text:
            return None
        context = getattr(self.env, "context", {}) or {}
        if not isinstance(context, dict):
            context = {}
        allowed_company_ids = self._runtime_allowed_company_ids(context)
        runtime_env = {
            "uid": int(getattr(self.env, "uid", 0) or 0),
            "user": getattr(self.env, "user", None),
            "allowed_company_ids": allowed_company_ids,
            "company_id": allowed_company_ids[0] if allowed_company_ids else False,
            "active_id": context.get("active_id"),
            "active_ids": context.get("active_ids") or [],
            "active_model": context.get("active_model"),
            "context": context,
            "context_today": lambda: datetime.now().date(),
            "datetime": datetime,
        }
        if search_input is not None:
            runtime_env["self"] = search_input
        try:
            return safe_eval(text, runtime_env)
        except Exception:
            return None

    def _runtime_allowed_company_ids(self, context: Dict[str, Any]) -> List[int]:
        raw = context.get("allowed_company_ids") if isinstance(context, dict) else None
        ids = self._normalize_runtime_ids(raw)
        if ids:
            return ids

        companies = getattr(getattr(self.env, "user", None), "company_ids", None)
        ids = self._normalize_runtime_ids(getattr(companies, "ids", None))
        if ids:
            return ids

        env_companies = getattr(self.env, "companies", None)
        ids = self._normalize_runtime_ids(getattr(env_companies, "ids", None))
        if ids:
            return ids

        company = getattr(self.env, "company", None) or getattr(getattr(self.env, "user", None), "company_id", None)
        company_id = int(getattr(company, "id", 0) or 0)
        return [company_id] if company_id > 0 else []

    @staticmethod
    def _normalize_runtime_ids(raw) -> List[int]:
        if raw is None:
            return []
        if isinstance(raw, int):
            return [raw] if raw > 0 else []
        if not isinstance(raw, (list, tuple, set)):
            return []
        ids = []
        for item in raw:
            try:
                value = int(item or 0)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in ids:
                ids.append(value)
        return ids

    def _pick_model(self, p: Dict[str, Any]) -> str:
        model = self._get_str(p, "model", "").strip()
        if model:
            return model
        res_model = self._get_str(p, "res_model", "").strip()
        if res_model:
            return res_model
        for container_key in ("payload", "params", "data", "args"):
            container = p.get(container_key, {})
            if isinstance(container, dict):
                entry_model = self._dig_in(container, "entry.model", "")
                if isinstance(entry_model, str) and entry_model.strip():
                    return entry_model.strip()
                action_res_model = self._dig_in(container, "action.res_model", "")
                if isinstance(action_res_model, str) and action_res_model.strip():
                    return action_res_model.strip()
        return ""

    # ----------------- 字段访问过滤 -----------------

    def _filter_readable_fields(self, env_model, fields: List[str]) -> List[str]:
        """按 field.groups 过滤当前用户无权访问的字段；确保含 id。"""
        safe: List[str] = []
        user = env_model.env.user

        for f in (fields or []):
            if f == "id":
                safe.append("id")
                continue
            fld = env_model._fields.get(f)
            if not fld:
                continue
            groups_spec = getattr(fld, "groups", "") or ""
            if not groups_spec:
                safe.append(f)
                continue
            # groups 是逗号分隔的 xmlid 列表；满足其一即可
            allowed = False
            for g in groups_spec.split(","):
                g = g.strip()
                if not g:
                    continue
                try:
                    if user.has_group(g):
                        allowed = True
                        break
                except Exception:
                    # has_group 解析失败就当未授权
                    allowed = False
            if allowed:
                safe.append(f)

        if "id" not in safe:
            safe.insert(0, "id")
        return safe

    def _parse_order_clauses(self, env_model, order: str):
        clauses = []
        for raw_clause in str(order or "").split(","):
            text = raw_clause.strip()
            if not text:
                continue
            parts = text.split()
            field_name = parts[0].strip()
            if not field_name or field_name not in env_model._fields:
                return [], self._err(400, "order 无效")
            direction = parts[1].strip().lower() if len(parts) > 1 else "asc"
            if direction not in {"asc", "desc"}:
                return [], self._err(400, "order 无效")
            clauses.append((field_name, direction))
        return clauses, None

    def _requires_python_order(self, env_model, clauses: List[Tuple[str, str]]) -> bool:
        for field_name, _direction in clauses or []:
            field = env_model._fields.get(field_name)
            if not field:
                return False
            if field_name == "id":
                continue
            if bool(getattr(field, "translate", False)):
                return True
            if not bool(getattr(field, "store", False)) or not bool(getattr(field, "column_type", None)):
                return True
        return False

    def _sort_key_value(self, value):
        if value in (None, False):
            return (1, 9, "")
        if isinstance(value, (list, tuple)):
            if len(value) >= 2:
                return self._sort_key_value(value[1])
            if value:
                return self._sort_key_value(value[0])
            return (1, 9, "")
        if isinstance(value, str):
            text = value.strip()
            if not text:
                return (1, 9, "")
            date_key = self._sort_key_date_text(text)
            if date_key is not None:
                return (0, 0, date_key)
            return (0, 2, text.casefold())
        if isinstance(value, (int, float)):
            return (0, 1, value)
        if isinstance(value, datetime):
            return (0, 0, (value.year, value.month, value.day, value.hour, value.minute, value.second))
        try:
            return (0, 2, str(value).casefold())
        except Exception:
            return (1, 9, "")

    def _sort_key_date_text(self, text: str):
        normalized = text.strip().replace("T", " ")
        normalized = re.sub(r"[年月/.]", "-", normalized)
        normalized = normalized.replace("日", "")
        match = re.match(
            r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?)?",
            normalized,
        )
        if not match:
            return None
        try:
            year, month, day = (int(match.group(i) or 0) for i in range(1, 4))
            hour = int(match.group(4) or 0)
            minute = int(match.group(5) or 0)
            second = int(match.group(6) or 0)
            datetime(year, month, day, hour, minute, second)
        except Exception:
            return None
        return (year, month, day, hour, minute, second)

    def _sort_rows_by_python_clause(self, rows: List[Dict[str, Any]], field_name: str, direction: str):
        blanks = []
        values = []
        for row in rows:
            key = self._sort_key_value(row.get(field_name))
            if key[0]:
                blanks.append(row)
            else:
                values.append(row)
        values.sort(
            key=lambda row, name=field_name: self._sort_key_value(row.get(name))[1:],
            reverse=direction == "desc",
        )
        return values + blanks

    def _localized_display_value(self, env_model, field_name: str, value):
        field = env_model._fields.get(field_name)
        field_type = str(getattr(field, "type", "") or "").strip().lower() if field else ""
        lang = env_model.env.context.get("lang") or env_model.env.lang
        if field_type == "many2one" and isinstance(value, (list, tuple)) and len(value) >= 2:
            return [value[0], localized_display_value(value[1], lang=lang, empty="")]
        if field_type in {"char", "text", "html"}:
            return localized_display_value(value, lang=lang, empty="")
        return value

    def _normalize_display_rows(self, env_model, rows: List[Dict[str, Any]]):
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            for field_name in list(row):
                if field_name == "id":
                    continue
                row[field_name] = self._localized_display_value(
                    env_model,
                    field_name,
                    row.get(field_name),
                )
        return rows

    def _search_read_with_order(
        self,
        env_model,
        domain,
        fields_safe: List[str],
        order: str,
        limit: int,
        offset: int = 0,
    ):
        clauses, order_error = self._parse_order_clauses(env_model, order)
        if order_error:
            return [], order_error, False
        if not clauses or not self._requires_python_order(env_model, clauses):
            recs = env_model.search(domain or [], order=order or None, limit=limit or None, offset=offset or 0)
            rows = recs.read(fields_safe or ["id", "name"])
            return self._normalize_display_rows(env_model, rows), None, False

        row_fields = list(dict.fromkeys(list(fields_safe or ["id", "name"]) + [field for field, _direction in clauses]))
        recs = env_model.search(domain or [], order="id asc")
        rows = self._normalize_display_rows(env_model, recs.read(row_fields))
        for field_name, direction in reversed(clauses):
            rows = self._sort_rows_by_python_clause(rows, field_name, direction)
        start = max(0, int(offset or 0))
        end = start + int(limit or 0) if int(limit or 0) > 0 else None
        return [{name: row[name] for name in fields_safe if name in row} for row in rows[start:end]], None, True

    def _current_project_id(self, p: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        return selected_record_context_id_from_context(p, ctx)

    def _current_record_context_id(self, p: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        return self._current_project_id(p, ctx)

    def _apply_record_scope(self, env_model, domain: List[Any], p: Dict[str, Any], ctx: Dict[str, Any]):
        return apply_business_scope_domain(env_model, domain, p, ctx)

    def _apply_project_scope(self, env_model, domain: List[Any], p: Dict[str, Any], ctx: Dict[str, Any]):
        return self._apply_record_scope(env_model, domain, p, ctx)

    def _record_scope_denied(self, message: str, scope_meta: Dict[str, Any]):
        return {
            "ok": False,
            "error": {
                "code": REASON_PROJECT_SCOPE_DENIED,
                "message": message,
                "reason_code": REASON_PROJECT_SCOPE_DENIED,
                "kind": "permission",
                "project_scope": scope_meta,
                "record_scope": scope_meta,
            },
            "code": 403,
        }

    def _project_scope_denied(self, message: str, scope_meta: Dict[str, Any]):
        return self._record_scope_denied(message, scope_meta)

    def _normalize_ids(self, ids: List[Any]) -> List[int]:
        out: List[int] = []
        for value in ids or []:
            try:
                parsed = int(value or 0)
            except Exception:
                parsed = 0
            if parsed > 0:
                out.append(parsed)
        return out

    def _ensure_records_in_record_scope(self, env_model, ids: List[Any], p: Dict[str, Any], ctx: Dict[str, Any]):
        normalized_ids = self._normalize_ids(ids)
        if not normalized_ids:
            return None
        scoped_domain, scope_meta = self._apply_record_scope(env_model, [("id", "in", normalized_ids)], p, ctx)
        if not scope_meta.get("applied"):
            return None
        allowed_count = env_model.search_count(scoped_domain)
        if int(allowed_count or 0) == len(set(normalized_ids)):
            return None
        return self._record_scope_denied("当前记录上下文不允许访问或修改其他记录的数据", scope_meta)

    def _ensure_records_in_project_scope(self, env_model, ids: List[Any], p: Dict[str, Any], ctx: Dict[str, Any]):
        return self._ensure_records_in_record_scope(env_model, ids, p, ctx)

    def _search_view_field_names(self, env_model) -> List[str]:
        model_name = str(getattr(env_model, "_name", "") or "").strip()
        if not model_name:
            return []
        cache = getattr(self, "_search_view_field_cache", None)
        if cache is None:
            cache = {}
            setattr(self, "_search_view_field_cache", cache)
        if model_name in cache:
            return list(cache.get(model_name) or [])

        names: List[str] = []
        try:
            views = env_model.env["ir.ui.view"].sudo().search([
                ("model", "=", model_name),
                ("type", "=", "search"),
            ])
        except Exception:
            cache[model_name] = []
            return []

        for view in views:
            arch = str(getattr(view, "arch_db", "") or "").strip()
            if not arch:
                continue
            try:
                root = ET.fromstring(arch.encode("utf-8"))
            except Exception:
                continue
            for node in root.iter("field"):
                field_name = str(node.attrib.get("name") or "").strip()
                if field_name and field_name not in names:
                    names.append(field_name)

        cache[model_name] = names
        return list(names)

    def _extension_search_field_names(self, env_model) -> List[str]:
        model_name = str(getattr(env_model, "_name", "") or "").strip()
        if not model_name:
            return []
        cache = getattr(self, "_extension_search_field_cache", None)
        if cache is None:
            cache = {}
            setattr(self, "_extension_search_field_cache", cache)
        if model_name in cache:
            return list(cache.get(model_name) or [])

        names: List[str] = []
        try:
            payload = call_extension_hook_first(
                env_model.env,
                "smart_core_api_data_search_fields",
                env_model.env,
                model_name,
            )
        except Exception:
            payload = None
        if isinstance(payload, dict):
            raw_fields = payload.get(model_name) or payload.get("fields") or []
        else:
            raw_fields = payload or []
        if isinstance(raw_fields, str):
            raw_fields = [raw_fields]
        if isinstance(raw_fields, (list, tuple, set)):
            for field_name in raw_fields:
                value = str(field_name or "").strip()
                if value and value not in names:
                    names.append(value)

        cache[model_name] = names
        return list(names)

    def _fallback_search_field_names(self, env_model, limit: int = 16) -> List[str]:
        fields = getattr(env_model, "_fields", {}) or {}
        preferred_names = [
            str(getattr(env_model, "_rec_name", "") or "").strip(),
            "name",
            "display_name",
            "title",
            "document_no",
            "contract_no",
            "project_name",
            "partner_name",
            "remark",
            "notes",
            "description",
        ]
        ordered_names = []
        for name in preferred_names + list(fields.keys()):
            name = str(name or "").strip()
            if name and name != "id" and name not in ordered_names:
                ordered_names.append(name)

        readable_names = self._filter_readable_fields(env_model, ordered_names)
        out: List[str] = []
        for field_name in readable_names:
            field = fields.get(field_name)
            if not field:
                continue
            field_type = str(getattr(field, "type", "") or "")
            if field_type not in ("char", "text", "html", "many2one"):
                continue
            if not bool(getattr(field, "store", False)) and not getattr(field, "search", None):
                continue
            if field_name not in out:
                out.append(field_name)
            if len(out) >= max(1, int(limit or 16)):
                break
        return out

    def _build_search_term_domain(self, env_model, search_term: str, fields_safe: List[str]) -> List[Any]:
        term = str(search_term or "").strip()
        if not term:
            return []
        try:
            search_id = int(term)
        except Exception:
            search_id = None

        candidates: List[str] = []
        related_candidates: List[str] = []
        rec_name = str(getattr(env_model, "_rec_name", "") or "").strip()
        search_view_fields_raw = self._search_view_field_names(env_model)
        search_view_fields = self._filter_readable_fields(env_model, search_view_fields_raw) if search_view_fields_raw else []
        extension_fields_raw = self._extension_search_field_names(env_model)
        extension_fields = self._filter_readable_fields(env_model, extension_fields_raw) if extension_fields_raw else []
        for field_name in [rec_name, "name"] + list(fields_safe or []) + list(search_view_fields or []) + list(extension_fields or []):
            if not field_name or field_name == "id" or field_name in candidates:
                continue
            field = env_model._fields.get(field_name)
            if not field:
                continue
            # A native search view may contain virtual filters with dedicated
            # operators or input constraints. Merely appearing in that view
            # does not opt such a filter into every free-text OR query.
            if (field_name in search_view_fields
                    and field_name not in fields_safe
                    and field_name not in extension_fields
                    and field_name != rec_name
                    and not bool(getattr(field, "store", False))):
                continue
            field_type = str(getattr(field, "type", "") or "")
            if not bool(getattr(field, "store", False)) and not getattr(field, "search", None):
                continue
            if field_type in ("char", "text", "html", "many2one"):
                candidates.append(field_name)
            if field_type == "many2one":
                relation_model_name = str(getattr(field, "comodel_name", "") or "").strip()
                relation_model = None
                if relation_model_name:
                    try:
                        relation_model = env_model.env[relation_model_name]
                    except Exception:
                        relation_model = None
                relation_fields = getattr(relation_model, "_fields", {}) if relation_model is not None else {}
                relation_rec_name = str(getattr(relation_model, "_rec_name", "") or "").strip() if relation_model is not None else ""
                relation_probe_fields = [
                    relation_rec_name,
                    "name",
                    "display_name",
                    "title",
                    "document_no",
                    "contract_no",
                    "project_name",
                    "partner_name",
                    "legacy_visible_title",
                    "legacy_visible_project_name",
                    "legacy_visible_counterparty",
                    "legacy_visible_contract_no",
                    "legacy_visible_document_no",
                ]
                for relation_field_name in relation_probe_fields:
                    relation_field_name = str(relation_field_name or "").strip()
                    if not relation_field_name:
                        continue
                    relation_field = relation_fields.get(relation_field_name)
                    relation_field_type = str(getattr(relation_field, "type", "") or "") if relation_field else ""
                    if relation_field_type not in ("char", "text", "html"):
                        continue
                    if not bool(getattr(relation_field, "store", False)) and not getattr(relation_field, "search", None):
                        continue
                    dotted = "%s.%s" % (field_name, relation_field_name)
                    if dotted not in related_candidates:
                        related_candidates.append(dotted)

        if not candidates and not related_candidates:
            for field_name in self._fallback_search_field_names(env_model):
                if field_name and field_name not in candidates:
                    candidates.append(field_name)

        search_candidates = candidates + related_candidates
        leaves: List[Any] = [(field_name, "ilike", term) for field_name in search_candidates]
        token_domain: List[Any] = []
        tokens: List[str] = []
        for token in re.split(r"[\s/|,，;；()（）]+", term):
            value = token.strip()
            if len(value) >= 2 and value not in tokens:
                tokens.append(value)
            if len(tokens) >= 5:
                break
        if len(tokens) >= 2 and search_candidates:
            token_groups: List[Any] = []
            for token in tokens:
                token_leaves = [(field_name, "ilike", token) for field_name in search_candidates]
                if len(token_leaves) == 1:
                    token_groups.append(token_leaves)
                else:
                    token_groups.append(["|"] * (len(token_leaves) - 1) + token_leaves)
            token_domain = token_groups[0]
            for group in token_groups[1:]:
                token_domain = ["&"] + token_domain + group
        if search_id is not None:
            leaves.append(("id", "=", search_id))
        exact_domain: List[Any] = []
        if len(leaves) == 1:
            exact_domain = leaves
        elif len(leaves) > 1:
            exact_domain = ["|"] * (len(leaves) - 1) + leaves
        if exact_domain and token_domain:
            return ["|"] + exact_domain + token_domain
        if token_domain:
            return token_domain
        if not exact_domain:
            return [("id", "=", 0)]
        return exact_domain

    def _apply_search_term_domain(self, env_model, domain: List[Any], p: Dict[str, Any], fields_safe: List[str]) -> Tuple[List[Any], str]:
        search_term = self._read_search_term_param(p)
        if not search_term:
            return list(domain or []), ""
        return list(domain or []) + self._build_search_term_domain(env_model, search_term, fields_safe), search_term

    def _create_default_skip_fields(self, env_model, vals: Dict[str, Any]) -> tuple:
        """Fields whose ORM default must be applied by ``create()`` itself.

        A model may confine a field to a state machine that refuses a direct
        write; materializing that field's ORM default into the create payload
        would fabricate exactly the refused write. The owning product module
        can add fields through this hook. Readonly fields not supplied by the
        caller are always skipped because their native default belongs to the
        model create transaction, not to the generic proxy payload.
        """
        payload = call_extension_hook_first(
            self.env,
            "smart_core_create_default_skip_fields",
            self.env,
            str(env_model._name or "").strip(),
        )
        extension_fields = (
            {str(name) for name in payload if str(name or "").strip()}
            if isinstance(payload, (list, tuple, set, frozenset))
            else set()
        )
        readonly_fields = {
            str(name)
            for name, field in env_model._fields.items()
            if getattr(field, "readonly", False) and name not in vals
        }
        return tuple(sorted(extension_fields | readonly_fields))

    def _prepare_create_vals(self, env_model, vals: Dict[str, Any]) -> Dict[str, Any]:
        skip_fields = self._create_default_skip_fields(env_model, vals)
        safe_vals = merge_orm_create_defaults(env_model, vals, skip_fields=skip_fields)
        self._apply_create_fallbacks(env_model, safe_vals)
        # Fallback hooks must preserve the same model-owned default boundary.
        for name in skip_fields:
            if name not in vals:
                safe_vals.pop(name, None)
        return safe_vals

    def _selection_options(self, env_model, field_name: str) -> List[str]:
        field = (env_model._fields or {}).get(field_name)
        if not field:
            return []
        try:
            raw_selection = getattr(field, "selection", [])
            if callable(raw_selection):
                raw = raw_selection(env_model.env)
            elif isinstance(raw_selection, str):
                resolver = getattr(env_model, raw_selection, None)
                raw = resolver() if callable(resolver) else []
            else:
                raw = raw_selection
        except Exception:
            raw = []
        return [str(item[0]) for item in (raw or []) if isinstance(item, (list, tuple)) and item]

    def _fill_selection_fallback(self, env_model, safe_vals: Dict[str, Any], field_name: str, preferred: str = "") -> bool:
        if field_name not in env_model._fields:
            return False
        current = safe_vals.get(field_name)
        if current not in (None, ""):
            return False
        options = self._selection_options(env_model, field_name)
        if preferred and preferred in options:
            safe_vals[field_name] = preferred
            return True
        if options:
            safe_vals[field_name] = options[0]
            return True
        return False

    def _apply_create_fallbacks(self, env_model, safe_vals: Dict[str, Any]) -> None:
        # 通用兜底：创建用户/公司/激活状态。
        if "user_id" in env_model._fields and safe_vals.get("user_id") in (None, False, ""):
            uid = int(getattr(env_model.env, "uid", 0) or 0)
            if uid > 0:
                safe_vals["user_id"] = uid
        if "company_id" in env_model._fields and safe_vals.get("company_id") in (None, False, ""):
            try:
                company = env_model.env.user.company_id
                if company and company.id:
                    safe_vals["company_id"] = company.id
            except Exception:
                pass
        if "active" in env_model._fields and safe_vals.get("active") in (None, ""):
            safe_vals["active"] = True

        # 扩展兜底：行业模块可以注入模型级 fallback，不在平台层硬编码。
        payload = call_extension_hook_first(
            env_model.env,
            "smart_core_create_field_fallbacks",
            env_model.env,
            env_model._name,
        )
        if isinstance(payload, dict):
            selection_defaults = payload.get("selection_defaults") if isinstance(payload.get("selection_defaults"), dict) else {}
            for field_name, preferred in selection_defaults.items():
                self._fill_selection_fallback(env_model, safe_vals, str(field_name), preferred=str(preferred or ""))

    def _extract_not_null_column(self, error: Exception) -> str:
        message = str(error or "")
        match = _NOT_NULL_COLUMN_RE.search(message)
        return str(match.group(1) if match else "").strip()

    def _friendly_create_error(self, error: Exception) -> str:
        return self._friendly_mutation_error(error, "create")

    # ------------------------------------------------------------------
    # Mutation failure classification + failure atomicity (WEB-FIX-02)
    # ------------------------------------------------------------------

    def _mutation_savepoint(self):
        """Open a savepoint so a rejected mutation rolls back as one operation.

        A real Odoo cursor always exposes ``savepoint``. The ``nullcontext``
        fallback exists only so the lightweight fake-env boundary tests (which
        stub ``env`` with a plain dict) stay runnable; it is never taken on a
        live runtime.
        """
        savepoint = getattr(getattr(self.env, "cr", None), "savepoint", None)
        if callable(savepoint):
            return savepoint()
        return nullcontext()

    def _friendly_mutation_error(self, error: Exception, op: str) -> str:
        fallback = "创建失败，请检查填写内容后重试。" if op == "create" else "保存失败，请检查填写内容后重试。"
        message = str(error or "").strip()
        if _UNIQUE_VIOLATION_RE.search(message):
            return "已有相同记录，请先搜索并选择已有记录；如确需新建，请使用不同名称。"
        if _INTERNAL_LEAK_RE.search(message):
            return fallback
        return message or fallback

    def _business_failure(self, code: int, message: str, reason_code: str):
        """Failure envelope carrying the reason metadata the frontend classifies on."""
        error = self._err(code, message, reason_code=reason_code)
        meta = failure_meta_for_reason(reason_code)
        if meta:
            error.setdefault("error", {}).update(meta)
        return error

    def _system_failure(self, op: str, code: int = 500):
        """Unexpected error: log server-side, return a generic, leak-free envelope."""
        fallback = "创建失败，请检查填写内容后重试。" if op == "create" else "保存失败，请检查填写内容后重试。"
        return self._business_failure(code, fallback, REASON_INTERNAL_ERROR)

    def _mutation_exception_response(self, model: str, op: str, error: Exception):
        """Map a mutation exception to a stable envelope, or ``None`` if unexpected.

        Ordering matters: ``AccessError``/``MissingError`` all subclass
        ``UserError``, so explicit denial semantics must be resolved first and
        never swallowed by the broader business-rejection branch.
        """
        if isinstance(error, (AccessError, AccessDenied)):
            _logger.warning("%s AccessError on %s: %s", op, model, error)
            message = "无创建权限" if op == "create" else "无写入权限"
            return self._business_failure(403, message, REASON_PERMISSION_DENIED)
        if isinstance(error, MissingError):
            _logger.warning("%s MissingError on %s: %s", op, model, error)
            return self._business_failure(404, "记录不存在", REASON_NOT_FOUND)
        if isinstance(error, (ValidationError, EmptyInvoiceTaxTotalsError)):
            _logger.info("%s ValidationError on %s: %s", op, model, error)
            return self._business_failure(
                422,
                self._friendly_mutation_error(error, op),
                REASON_USER_ERROR,
            )
        if isinstance(error, UserError):
            _logger.info("%s UserError on %s: %s", op, model, error)
            return self._business_failure(
                422,
                self._friendly_mutation_error(error, op),
                REASON_BUSINESS_RULE_FAILED,
            )
        return None

    def _mutation_policy(self, model: str, op: str) -> Dict[str, Any]:
        return mutation_policy(self.env, model, op)

    def _check_mutation_policy(self, model: str, op: str):
        policy = self._mutation_policy(model, op)
        if policy.get("allowed") is not False:
            return None

        reason_code = str(policy.get("reason_code") or REASON_READONLY_PROJECTION_MUTATION_DENIED).strip()
        message = str(policy.get("message") or "当前数据为只读投影，不允许通过公开数据接口创建或修改。").strip()
        error = self._err(403, message, reason_code=reason_code)
        meta = failure_meta_for_reason(reason_code)
        if meta:
            error.setdefault("error", {}).update(meta)
        error.setdefault("error", {})["policy_source"] = str(policy.get("source") or "").strip()
        return error

    def _create_execution_policy(self, model: str, vals: Dict[str, Any], ctx: Dict[str, Any], params: Dict[str, Any]) -> Dict[str, Any]:
        payload = call_extension_hook_first(
            self.env,
            "smart_core_api_data_create_execution_policy",
            self.env,
            model,
            vals,
            ctx,
            params,
        )
        if isinstance(payload, dict):
            return payload
        return {"sudo": False, "source": "smart_core_default"}

    def _fill_not_null_column_fallback(self, env_model, safe_vals: Dict[str, Any], column: str) -> bool:
        if not column or column not in env_model._fields:
            return False
        if column in self._create_default_skip_fields(env_model, safe_vals):
            return False
        field = env_model._fields.get(column)
        ttype = str(getattr(field, "type", "") or getattr(field, "ttype", "")).strip().lower()
        if ttype == "selection":
            return self._fill_selection_fallback(env_model, safe_vals, column)
        if ttype in {"char", "text", "html"}:
            safe_vals[column] = ""
            return True
        if ttype == "boolean":
            safe_vals[column] = False
            return True
        if ttype in {"float", "monetary"}:
            safe_vals[column] = 0.0
            return True
        if ttype == "integer":
            safe_vals[column] = 0
            return True
        return False

    def _record_field_value_for_child(self, parent, field_name: str):
        if not parent or field_name not in parent._fields:
            return None
        try:
            value = parent[field_name]
        except Exception:
            return None
        if hasattr(value, "id"):
            return value.id or None
        return value if value not in (None, False, "") else None

    def _prepare_one2many_create_vals(self, parent, parent_field, raw_vals: Dict[str, Any]) -> Dict[str, Any]:
        comodel_name = str(getattr(parent_field, "comodel_name", "") or "").strip()
        if not comodel_name or comodel_name not in self.env:
            return raw_vals
        inverse_name = str(getattr(parent_field, "inverse_name", "") or "").strip()
        child_model = self.env[comodel_name].with_context(
            dict(self.env.context, **({f"default_{inverse_name}": parent.id} if inverse_name and parent and parent.id else {}))
        )
        vals = dict(raw_vals or {})
        if inverse_name and inverse_name in child_model._fields and parent and parent.id and vals.get(inverse_name) in (None, False, ""):
            vals[inverse_name] = parent.id

        # Copy same-name backend-owned fields for child records when a subview
        # omits hidden required values; this preserves ORM facts and does not
        # classify partners or infer customer/supplier semantics. A readonly
        # related field derives its value from the record that owns the relation.
        for name in ("company_id", "currency_id", "partner_id"):
            field = child_model._fields.get(name)
            if field is None or (getattr(field, "related", None) and getattr(field, "readonly", False)):
                continue
            if vals.get(name) in (None, False, ""):
                parent_value = self._record_field_value_for_child(parent, name)
                if parent_value:
                    vals[name] = parent_value
        planned_date = child_model._fields.get("date_planned")
        # Leave computed schedules to the child model, such as vendor lead time.
        if (
            planned_date is not None
            and not planned_date.compute
            and vals.get("date_planned") in (None, False, "")
        ):
            parent_date = self._record_field_value_for_child(parent, "date_order")
            if parent_date:
                vals["date_planned"] = parent_date
        if "product_id" in child_model._fields and "product_uom" in child_model._fields and vals.get("product_uom") in (None, False, ""):
            product_id = vals.get("product_id")
            if isinstance(product_id, (list, tuple)) and product_id:
                product_id = product_id[0]
            try:
                product_id = int(product_id or 0)
            except Exception:
                product_id = 0
            if product_id and "product.product" in self.env:
                product = self.env["product.product"].browse(product_id).exists()
                if product:
                    uom = product.uom_po_id or product.uom_id
                    if uom:
                        vals["product_uom"] = uom.id

        return self._prepare_create_vals(child_model, vals) or vals

    def _prepare_write_vals(self, env_model, recs, vals: Dict[str, Any]) -> Dict[str, Any]:
        safe_vals = {k: v for k, v in vals.items() if k in env_model._fields}
        if not safe_vals or len(recs) != 1:
            return safe_vals
        parent = recs[0]
        prepared = dict(safe_vals)
        for name, value in list(prepared.items()):
            field = env_model._fields.get(name)
            if not field or str(getattr(field, "type", "") or "").strip().lower() != "one2many":
                continue
            if not isinstance(value, list):
                continue
            commands = []
            changed = False
            for command in value:
                if not isinstance(command, (list, tuple)) or len(command) < 3:
                    commands.append(command)
                    continue
                op = int(command[0] or 0)
                if op != 0 or not isinstance(command[2], dict):
                    commands.append(command)
                    continue
                child_vals = self._prepare_one2many_create_vals(parent, field, command[2])
                commands.append([command[0], command[1], child_vals])
                changed = True
            if changed:
                prepared[name] = commands
        return prepared

    # ----------------- 主处理 -----------------

    def handle(self, **kwargs) -> Tuple[Dict[str, Any], Dict[str, Any]] | Dict[str, Any]:
        p = self._collect_params(kwargs)

        try:
            _logger.debug("[api.data] keys=%s payload.keys=%s params.keys=%s",
                         list(p.keys()),
                         list((p.get("payload") or {}).keys()) if isinstance(p.get("payload"), dict) else None,
                         list((p.get("params") or {}).keys()) if isinstance(p.get("params"), dict) else None)
        except Exception:
            pass

        try:
            op = self.operation_for_params(p)
        except ExecutionPolicyParameterError as exc:
            return self._err(400, str(exc))
        model = self._pick_model(p)
        if not model:
            return self._err(400, "缺少参数 model")
        if model not in self.env:
            return self._err(404, f"未知模型: {model}")

        context = self._request_context(p)
        if_none_match = self._read_if_none_match(p)

        use_sudo = resolve_api_data_sudo(p)
        if client_requested_sudo(p):
            _logger.warning("api.data ignored client sudo request model=%s op=%s", model, op)

        if op == "list":
            return self._with_etag_if_match(self._op_list(model, p, context, use_sudo), model, op, context, if_none_match)
        elif op == "read":
            return self._with_etag_if_match(self._op_read(model, p, context, use_sudo), model, op, context, if_none_match)
        elif op in ("default_get", "defaults"):
            return self._with_etag_if_match(self._op_default_get(model, p, context, use_sudo), model, op, context, if_none_match)
        elif op in ("count", "search_count"):
            return self._with_etag_if_match(self._op_count(model, p, context, use_sudo), model, op, context, if_none_match)
        elif op == "relation_quick_create":
            from ..core.relation_quick_create import execute_quick_create
            return execute_quick_create(self, model, p, context)
        elif op in ("create",):
            return self._op_create(model, p, context, use_sudo)
        elif op in ("write",):
            return self._op_write(model, p, context, use_sudo)
        elif op in ("export_csv",):
            return self._op_export_csv(model, p, context, use_sudo)
        else:
            return self._err(400, f"不支持的操作: {op}")

    def _with_etag_if_match(self, result, model: str, op: str, ctx: Dict[str, Any], if_none_match: str):
        if not isinstance(result, tuple) or len(result) != 2:
            return result
        data, meta = result
        if not isinstance(data, dict) or not isinstance(meta, dict):
            return result
        etag = self._build_etag(model=model, op=op, ctx=ctx, data=data, meta=meta)
        meta_out = dict(meta)
        meta_out["etag"] = etag
        if if_none_match and if_none_match == etag:
            return {"ok": True, "data": None, "meta": {"op": op, "model": model, "etag": etag}, "code": 304}
        return data, meta_out

    # ----------------- 操作实现 -----------------

    def _is_valid_list_domain(self, domain: List[Any]) -> bool:
        from odoo.osv.expression import is_leaf, is_operator, normalize_domain

        try:
            pending = [normalize_domain(domain)]
            while pending:
                for token in pending.pop():
                    if is_operator(token):
                        continue
                    if not is_leaf(token):
                        return False
                    if token[1] in ("any", "not any"):
                        pending.append(token[2])
        except (AssertionError, TypeError, ValueError, RecursionError):
            return False
        return True

    def _resolve_native_field_filter(self, model, reference):
        from ..app_config_engine.services.assemblers.page_assembler import PageAssembler

        action = self.env["ir.actions.act_window"].sudo().browse(reference["action_id"]).exists()
        if (not action or action.res_model != model
                or (action.groups_id and not action.groups_id & self.env.user.groups_id)):
            raise ValueError("action unavailable")

        view, identity = PageAssembler(self.env)._resolve_search_view_projection(
            env=self.env, model=model,
            action={"id": action.id, "search_view_id": action.search_view_id.id},
            view_projection_sources={},
            view_context={"contract_action_id": action.id, "contract_projection_readonly": True},
        )
        if identity.get("viewId") != reference["view_id"]:
            raise ValueError("search view changed")

        search = self.env["app.search.config"]
        _, _, fields, _ = search._parse_search_view(view["arch"])
        for field in search._project_native_search_fields(model, fields):
            if (field["field"] == reference["field"]
                    and field["occurrence_key"] == reference["occurrence_key"]
                    and field["filter_domain_requires_input"]
                    and not field["context_raw"]
                    and field["attributes"].get("invisible") in (None, "", "False", "0")):
                self.env[model].check_field_access_rights("read", [field["field"]])
                return field["filter_domain_raw"], action.domain or "[]"
        raise ValueError("search field unavailable")

    def _op_list(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        fields, fields_error = self._read_fields_param(p, [])
        if fields_error:
            return fields_error
        limit, limit_error = self._read_positive_param(p, "limit", 40)
        if limit_error:
            return limit_error
        offset, offset_error = self._read_non_negative_param(p, "offset", 0)
        if offset_error:
            return offset_error
        order = self._get_str(p, "order", "")
        domain, domain_error = self._read_domain_param(p)
        if domain_error:
            return domain_error
        if domain and not self._is_valid_list_domain(domain):
            return self._err(400, "domain 无效")
        domain_raw = self._get_str(p, "domain_raw", "").strip()
        filter_domain_raw = self._dig(p, "filter_domain_raw", [])
        if not isinstance(filter_domain_raw, list):
            return self._err(400, "filter_domain_raw 无效")
        filter_domains = []
        native_field_filter = None
        for layer in filter_domain_raw:
            if isinstance(layer, str):
                if layer.strip():
                    filter_domains.append(layer.strip())
                continue
            if (native_field_filter is not None or sudo or not isinstance(layer, dict)
                    or layer.keys() != {"action_id", "view_id", "field", "occurrence_key", "value"}):
                return self._err(400, "filter_domain_raw 无效")
            value = layer["value"]
            if (
                any(type(layer[key]) is not int or layer[key] <= 0 for key in ("action_id", "view_id"))
                or any(not isinstance(layer[key], str) or not layer[key].strip()
                       for key in ("field", "occurrence_key"))
                or type(value) not in (str, bool, int, float)
                or (type(value) is float and not math.isfinite(value))
            ):
                return self._err(400, "filter_domain_raw 无效")
            native_field_filter = layer
        context_raw = self._get_str(p, "context_raw", "").strip()
        filter_context = self._dig(p, "filter_context", [])
        if not isinstance(filter_context, list):
            return self._err(400, "filter_context 无效")
        group_by, group_by_error = self._read_group_by_param(p)
        if group_by_error:
            return group_by_error
        group_page_offsets, group_page_offsets_error = self._normalize_group_page_offsets(self._dig(p, "group_page_offsets"))
        if group_page_offsets_error:
            return group_page_offsets_error
        group_offset, group_offset_error = self._read_non_negative_param(p, "group_offset", 0)
        if group_offset_error:
            return group_offset_error
        need_group_total = self._get_bool(p, "need_group_total", False)
        group_page_size, group_page_size_error = self._read_positive_param(p, "group_page_size", 0)
        if group_page_size_error:
            return group_page_size_error
        group_page_size = min(group_page_size, 8)
        default_group_limit = min(limit or 20, 30)
        group_limit, group_limit_error = self._read_positive_param(p, "group_limit", default_group_limit)
        if group_limit_error:
            return group_limit_error
        group_limit = max(1, min(group_limit, 50))
        group_sample_limit, group_sample_limit_error = self._read_positive_param(p, "group_sample_limit", 3)
        if group_sample_limit_error:
            return group_sample_limit_error
        search_term = ""

        relation_search = self._dig(p, "relation_search")
        relation_context = self._dig(p, "relation_context")
        facets = []
        draft_candidate_domain = []
        native_collection_limit = None
        if relation_search is not None:
            from odoo.osv.expression import AND
            from ..core.native_relation_context import (
                RELATION_DRAFT_CONTEXT_REQUIRED, NativeRelationContextError, NativeRelationDraftContextRequired,
            )
            from ..core.native_relation_search import RelationSearchError, prepare_relation_search

            if sudo or relation_context is not None or context_raw or filter_context or domain_raw or filter_domains or native_field_filter or group_by is not None:
                return self._err(400, "RELATION_SEARCH_CONFLICT", "RELATION_SEARCH_CONFLICT")
            try:
                target, preset_domain, group, facets = prepare_relation_search(self, model, relation_search, p, ctx)
            except NativeRelationDraftContextRequired:
                return self._err(422, "关系候选需要新建父记录的草稿字段", RELATION_DRAFT_CONTEXT_REQUIRED)
            except (AccessError, NativeRelationContextError):
                return self._err(403, "RELATION_SEARCH_SOURCE_DENIED", "RELATION_SEARCH_SOURCE_DENIED")
            except RelationSearchError as exc:
                reason = str(exc)
                return self._err(409 if reason == "RELATION_SEARCH_CHANGED" else 422, reason, reason)
            ctx = dict(target.env.context)
            domain = AND([preset_domain, domain])
            group_by = group
            order = ""
        elif relation_context is not None:
            from ..core.contract_runtime.native_widget_contract import NATIVE_NAME_SEARCH_LIMIT, selects_existing_records
            from ..core.native_relation_context import (
                RELATION_DRAFT_CONTEXT_REQUIRED, NativeRelationContextError, NativeRelationDraftContextRequired,
                candidate_source, record_context, resolve_candidate_query,
            )
            from ..core.project_context import record_in_business_scope

            if context_raw or filter_context or filter_domains or native_field_filter or sudo:
                return self._err(400, "RELATION_CONTEXT_CONFLICT")
            try:
                parent, node = candidate_source(
                    self.env, relation_context, model, p, ctx, record_in_business_scope,
                )
                if selects_existing_records(node.get("widget")):
                    if parent._fields[relation_context["field"]].type != "many2many":
                        raise NativeRelationContextError("invalid native selection field")
                    native_collection_limit = NATIVE_NAME_SEARCH_LIMIT
                field_context = record_context(parent, parent.id if parent else 0, node.get("context") or "{}")
                draft_candidate_domain = resolve_candidate_query(
                    parent, node, relation_context["field"], p, record_in_business_scope, domain,
                )
            except NativeRelationDraftContextRequired:
                return self._err(422, "关系候选需要新建父记录的草稿字段", reason_code=RELATION_DRAFT_CONTEXT_REQUIRED)
            except (AccessError, NativeRelationContextError):
                return self._err(403, "RELATION_CONTEXT_DENIED")
            ctx = {**ctx, **field_context}
            # Native model ordering can depend on field context (e.g. partner rank).
            if field_context:
                order = ""

        parsed_ctx = {}
        raw_context_applied = False
        raw_group_by = False
        layers = [("context_raw", context_raw)] if context_raw else []
        layers.extend(("filter_context", layer) for layer in filter_context)
        for key, layer in layers:
            values = layer
            if isinstance(layer, str):
                if not layer.strip():
                    continue
                try:
                    values = json.loads(layer)
                except (ValueError, RecursionError):
                    values = self._safe_eval_with_runtime(layer)
                raw_context_applied = True
                raw_group_by |= isinstance(values, dict) and "group_by" in values
            if not isinstance(values, dict):
                return self._err(400, f"{key} 无效")
            parsed_ctx.update(values)
        ctx = {**ctx, **parsed_ctx}
        if group_by is None and raw_group_by:
            group_by = self._normalize_group_by(parsed_ctx.get("group_by"))

        if group_by is not None:
            ctx = {**ctx, "group_by": group_by}

        domains = [domain]
        for key, raw in [("domain_raw", domain_raw), *(("filter_domain_raw", raw) for raw in filter_domains)]:
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
            except (ValueError, RecursionError):
                parsed = self._safe_eval_with_runtime(raw)
            if not isinstance(parsed, list) or not self._is_valid_list_domain(parsed):
                return self._err(400, f"{key} 无效")
            domains.append(parsed)
        if native_field_filter:
            try:
                expression, action_domain = self._resolve_native_field_filter(model, native_field_filter)
            except (AccessError, MissingError, ValueError):
                return self._err(422, "原生字段筛选声明不可用，请刷新列表", "NATIVE_FIELD_FILTER_UNAVAILABLE")
            bound = self._safe_eval_with_runtime(expression, search_input=native_field_filter["value"])
            fixed = self._safe_eval_with_runtime(action_domain)
            if not all(isinstance(part, list) and self._is_valid_list_domain(part) for part in (fixed, bound)):
                return self._err(422, "原生字段筛选声明不可用，请刷新列表", "NATIVE_FIELD_FILTER_UNAVAILABLE")
            domains.extend((fixed, bound))
        if draft_candidate_domain:
            domains.append(draft_candidate_domain)
        if len(domains) > 1:
            from odoo.osv.expression import AND

            domain = AND(domains)

        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()

        # fields="*" ⇒ 所有字段
        if fields == ["*"] or fields == "*":
            fields = list(env_model._fields.keys())

        fields_safe = self._read_fields_with_reference_models(env_model, fields or ["id", "name"])
        field_semantics = self._normalize_list_field_semantics(
            env_model,
            self._dig(p, "field_semantics", []),
            fields_safe,
        )
        order = self._translate_semantic_order(order, field_semantics)
        search_mode = self._dig(p, "search_mode")
        if native_collection_limit or search_mode == "native_name":
            from odoo.osv.expression import AND

            if (sudo or group_by is not None or offset
                    or self._get_bool(p, "need_total", False)
                    or self._get_bool(p, "need_aggregates", False)):
                return self._err(400, "关系名称查找参数无效")
            search_term = self._read_search_term_param(p)
            if not search_term and not native_collection_limit:
                return self._err(400, "关系名称查找需要搜索词")
            domain, project_scope_meta = self._apply_record_scope(env_model, domain, p, ctx)
            try:
                matches = env_model.name_search(
                    name=search_term, args=domain, operator="ilike", limit=min(limit, native_collection_limit or 80),
                )
            except AccessError:
                return self._err(403, "关系名称查找超出访问范围")
            domain = AND([domain, [("id", "in", [record_id for record_id, _label in matches])]])
        else:
            domain, search_term = self._apply_search_term_domain(env_model, domain, p, fields_safe)
            domain, project_scope_meta = self._apply_record_scope(env_model, domain, p, ctx)

        try:
            rows, order_error, python_order_applied = self._search_read_with_order(
                env_model,
                domain,
                fields_safe,
                order,
                limit,
                offset,
            )
            if order_error:
                return order_error
        except AccessError:
            return self._err(403, "无权读取当前记录", reason_code=REASON_PERMISSION_DENIED)

        if native_collection_limit:
            # Preserve native order and labels, never reintroduce filtered records.
            visible = {row["id"]: row for row in rows}
            rows = []
            for record_id, label in matches:
                row = visible.pop(record_id, None)
                if row is not None:
                    if "display_name" in row:
                        row["display_name"] = label
                    rows.append(row)

        self._attach_relation_display_values(env_model, rows, field_semantics, attachment_fields=fields_safe)

        need_total = self._get_bool(p, "need_total", False)
        total = env_model.search_count(domain or []) if need_total else None
        need_aggregates = self._get_bool(p, "need_aggregates", False)
        aggregates = self._build_numeric_aggregates(env_model, domain, fields_safe) if need_aggregates else {}
        if need_aggregates and field_semantics:
            aggregates.update(self._build_semantic_aggregates(env_model, domain, rows, field_semantics))
        group_summary_probe = self._build_group_summary_with_offset(
            env_model,
            domain,
            group_by,
            limit=group_limit + 1,
            offset=group_offset,
        )
        group_has_more = len(group_summary_probe) > group_limit
        group_summary = group_summary_probe[:group_limit]
        group_total = self._count_group_total(env_model, domain, group_by) if need_group_total else None
        next_group_offset = (group_offset + len(group_summary)) if group_has_more else None
        prev_group_offset = max(0, group_offset - group_limit) if group_offset > 0 else None
        group_window_start = (group_offset + 1) if group_summary else 0
        group_window_end = (group_offset + len(group_summary)) if group_summary else 0
        group_window_span = max(0, group_window_end - group_window_start + 1) if group_summary else 0
        primary_group_field = self._primary_group_by_field(group_by)
        group_query_fingerprint = self._build_group_query_fingerprint(
            model,
            domain,
            group_by,
            order,
            search_term,
            ctx,
        )
        group_window_id = self._build_group_window_id(
            primary_group_field,
            group_offset,
            group_limit,
            group_query_fingerprint,
        )
        group_window_digest = self._build_group_window_digest(group_window_id, group_summary)
        group_window_identity_key = self._build_group_window_identity_key(group_window_id, group_window_digest)
        effective_page_size = min(group_page_size, 8)
        effective_page_size = effective_page_size if effective_page_size > 0 else min(group_sample_limit, 8)
        effective_page_size = max(1, int(effective_page_size or 1))
        group_window_identity = {
            "model": model,
            "group_by_field": primary_group_field or None,
            "window_id": group_window_id,
            "query_fingerprint": group_query_fingerprint,
            "window_digest": group_window_digest,
            "version": self.GROUP_WINDOW_IDENTITY_VERSION,
            "algo": self.GROUP_WINDOW_IDENTITY_ALGO,
            "key": group_window_identity_key,
            "window_empty": len(group_summary) <= 0,
            "window_start": group_window_start,
            "window_end": group_window_end,
            "window_span": group_window_span,
            "prev_group_offset": prev_group_offset,
            "next_group_offset": next_group_offset,
            "has_more": group_has_more,
            "group_offset": group_offset,
            "group_limit": group_limit,
            "group_count": len(group_summary),
            "page_size": effective_page_size,
            "has_group_page_offsets": bool(group_page_offsets),
        }
        if group_total is not None:
            group_window_identity["group_total"] = int(group_total)
        grouped_rows = self._build_grouped_rows(
            env_model,
            domain,
            group_by,
            fields_safe,
            limit=group_limit,
            sample_limit=min(group_sample_limit, 8),
            group_page_size=group_page_size if group_page_size > 0 else None,
            group_page_offsets=group_page_offsets,
            group_summary=group_summary,
            order=order,
            field_semantics=field_semantics,
            need_aggregates=need_aggregates,
        )

        data = {
            "records": rows,
            "next_offset": offset + len(rows),
            "group_summary": group_summary,
            "grouped_rows": grouped_rows,
            "group_paging": {
                "group_by_field": primary_group_field or None,
                "group_limit": group_limit,
                "group_offset": group_offset,
                "group_count": len(group_summary),
                "has_more": group_has_more,
                "next_group_offset": next_group_offset,
                "prev_group_offset": prev_group_offset,
                "window_start": group_window_start,
                "window_end": group_window_end,
                "window_id": group_window_id,
                "query_fingerprint": group_query_fingerprint,
                "window_digest": group_window_digest,
                "window_key": group_window_identity_key,
                "window_identity": group_window_identity,
                "page_size": effective_page_size,
                "has_group_page_offsets": bool(group_page_offsets),
            },
        }
        if relation_search is not None:
            from ..core.native_relation_search import facet_results

            data["relation_facets"] = facet_results(env_model, facets, domain)
            # Group paging is requested by window and group key. The ORM domains
            # used for samples can contain nonpublic scope and policy operands.
            for group in group_summary + grouped_rows:
                group.pop("domain", None)
        if group_total is not None and isinstance(data.get("group_paging"), dict):
            data["group_paging"]["group_total"] = int(group_total)
        if need_total:
            data["total"] = int(total or 0)
        if need_aggregates:
            data["aggregates"] = aggregates

        meta = {
            "op": "list",
            "model": model,
            "source_authority": self._source_authority_contract(model, "list"),
            "limit": limit,
            "offset": offset,
            "order": order,
            "python_order_applied": bool(python_order_applied),
            "count": len(rows),
            "aggregates": bool(aggregates),
            "fields": fields_safe,
            "domain_raw_applied": bool(domain_raw or filter_domains or native_field_filter),
            "context_raw_applied": raw_context_applied,
            "group_by": group_by,
            "group_by_field": primary_group_field or None,
            "group_count": len(group_summary),
            "group_has_more": group_has_more,
            "next_group_offset": next_group_offset,
            "prev_group_offset": prev_group_offset,
            "group_window_start": group_window_start,
            "group_window_end": group_window_end,
            "group_window_id": group_window_id,
            "group_query_fingerprint": group_query_fingerprint,
            "group_window_digest": group_window_digest,
            "group_window_key": group_window_identity_key,
            "group_window_identity": group_window_identity,
            "need_group_total": need_group_total,
            "group_page_size": int(group_page_size or 0) or None,
            "group_limit": group_limit,
            "group_offset": group_offset,
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        if group_total is not None:
            meta["group_total"] = int(group_total)
        return data, meta

    def _read_fields_with_reference_models(self, env_model, fields):
        """Resolve the native read projection once for detail, list and grouped rows."""
        allowed = set(env_model.check_field_access_rights("read", None))
        selected = dict.fromkeys(name for name in fields if name == "id" or name in allowed)
        if "id" not in selected:
            selected = {"id": None, **selected}
        comodel_read_access = {}
        for name in tuple(selected):
            field = env_model._fields.get(name)
            field_type = getattr(field, "type", None)
            if field_type == "many2one_reference":
                companion = field.model_field
                if companion in allowed:
                    selected[companion] = None
            elif (field_type in ("one2many", "many2many") and field.comodel_name
                    and field.store and not field.compute and not field.related):
                comodel = field.comodel_name
                if comodel not in comodel_read_access:
                    comodel_read_access[comodel] = env_model.env[comodel].check_access_rights(
                        "read", raise_exception=False,
                    )
                if not comodel_read_access[comodel]:
                    del selected[name]
        return list(selected)

    def _op_read(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        ids, ids_error = self._read_ids_param(p)
        if ids_error:
            return ids_error
        fields, fields_error = self._read_fields_param(p, ["id", "name"])
        if fields_error:
            return fields_error

        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()

        field_action = self._dig(p, FIELD_ACTION_PARAM)
        if field_action is not None:
            if not isinstance(field_action, str) or fields != ["id", field_action, TOKEN_FIELD]:
                return self._err(400, "字段动作必须读取声明中的字段和记录版本。")
            denied = self._check_mutation_policy(model, "write")
            if denied:
                return denied
            if not supports_field_action(env_model, field_action):
                return self._err(403, "当前字段动作不可用。", reason_code=REASON_PERMISSION_DENIED)

        fields_safe = self._read_fields_with_reference_models(env_model, fields)
        if field_action is not None and field_action not in fields_safe:
            return self._err(403, "当前字段动作不可用。", reason_code=REASON_PERMISSION_DENIED)
        if TOKEN_FIELD in fields and supports_record_version(env_model):
            rows, project_scope_meta, error = self._read_versioned_rows(
                env_model, ids, fields_safe, p, ctx, write_access=field_action is not None,
            )
            if error:
                return error
            if rows:
                fields_safe = [*fields_safe, TOKEN_FIELD]
        else:
            scoped_error = self._ensure_records_in_record_scope(env_model, ids, p, ctx)
            if scoped_error:
                return scoped_error
            try:
                recs = env_model.browse(ids).exists()
                rows = recs.read(fields_safe)
            except AccessError:
                return self._err(403, "无权读取当前记录", reason_code=REASON_PERMISSION_DENIED)
            _, project_scope_meta = self._apply_record_scope(env_model, [], p, ctx)
        rows = self._normalize_display_rows(env_model, rows)
        self._attach_relation_display_values(env_model, rows, attachment_fields=fields_safe)

        data = {"records": rows}
        meta = {
            "op": "read",
            "model": model,
            "source_authority": self._source_authority_contract(model, "read"),
            "count": len(rows),
            "fields": fields_safe,
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        return data, meta

    def _read_versioned_rows(self, env_model, ids, fields, params, context, *, write_access=False):
        for attempt in range(2):
            if attempt:
                env_model.env.invalidate_all()
            try:
                scoped_error = self._ensure_records_in_record_scope(env_model, ids, params, context)
                if scoped_error:
                    return [], {}, scoped_error
                _, scope = self._apply_record_scope(env_model, [], params, context)
                recs = env_model.browse(ids).exists()
                if not recs:
                    if attempt:
                        break
                    return [], scope, None
                recs.check_access_rights("read")
                recs.check_access_rule("read")
                before = {record.id: read_row_version(record, scope) for record in recs}
                # Authorization and earlier work in this request may have cached
                # values from before the revision capture, including dependencies.
                recs.env.invalidate_all()
                scoped_error = self._ensure_records_in_record_scope(env_model, ids, params, context)
                if scoped_error:
                    return [], {}, scoped_error
                if write_access:
                    recs.check_access_rule("write")
                rows = recs.read(fields)
                after = {record.id: read_row_version(record, scope) for record in recs}
            except AccessError:
                return [], {}, self._err(403, "无权读取当前记录", reason_code=REASON_PERMISSION_DENIED)
            except MissingError:
                continue
            if before != after or not all(before.values()) or {row["id"] for row in rows} != before.keys():
                continue
            for row in rows:
                row[TOKEN_FIELD] = before[row["id"]]
            return rows, scope, None
        return [], {}, self._record_version_conflict()

    def _op_default_get(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        fields, fields_error = self._read_fields_param(p, ["id", "name"])
        if fields_error:
            return fields_error

        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()

        fields_safe = self._filter_readable_fields(env_model, fields)
        try:
            defaults = env_model.default_get([name for name in fields_safe if name != "id"]) or {}
        except AccessError as ae:
            _logger.warning("default_get() AccessError on %s, fallback. err=%s", model, ae)
            defaults = {}
        data = {"record": defaults}
        _, project_scope_meta = self._apply_record_scope(env_model, [], p, ctx)
        meta = {
            "op": "default_get",
            "model": model,
            "source_authority": self._source_authority_contract(model, "default_get"),
            "fields": fields_safe,
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        return data, meta

    def _op_count(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        domain, domain_error = self._read_domain_param(p)
        if domain_error:
            return domain_error
        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()
        fields_safe = self._filter_readable_fields(env_model, ["id", "name"])
        domain, search_term = self._apply_search_term_domain(env_model, domain, p, fields_safe)
        domain, project_scope_meta = self._apply_record_scope(env_model, domain, p, ctx)

        total = env_model.search_count(domain or [])
        data = {"total": int(total or 0)}
        meta = {
            "op": "count",
            "model": model,
            "source_authority": self._source_authority_contract(model, "count"),
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        if search_term:
            meta["search_term_applied"] = True
        return data, meta

    def _authorize_account_tax_create_scope(self, p: Dict[str, Any], ctx: Dict[str, Any]):
        caller_env_model = self.env["account.tax"].with_context(ctx)
        _, scope_meta = self._apply_record_scope(caller_env_model, [], p, ctx)
        return caller_env_model, scope_meta

    def _op_create(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        vals = self._dig(p, "vals") or self._dig(p, "values") or {}
        if not isinstance(vals, dict):
            return self._err(400, "缺少参数 vals")
        if not vals and not authoritative_context_default_fields(ctx, self.env[model]._fields):
            return self._err(400, "缺少参数 vals")

        denied = self._check_mutation_policy(model, "create")
        if denied:
            return denied

        caller_env_model = None
        preauthorized_scope_meta = None
        if model == "account.tax":
            caller_env_model, preauthorized_scope_meta = self._authorize_account_tax_create_scope(p, ctx)
            if preauthorized_scope_meta.get("project_operation_strategy_mismatch"):
                return self._record_scope_denied(
                    "当前记录上下文与经营方式不一致，禁止创建业务数据",
                    preauthorized_scope_meta,
                )

        create_policy = self._create_execution_policy(model, vals, ctx, p)
        if create_policy.get("allowed") is False:
            return self._err(
                int(create_policy.get("code") or 403),
                str(create_policy.get("message") or "当前数据不允许创建。"),
                reason_code=str(create_policy.get("reason_code") or "CREATE_POLICY_DENIED"),
            )
        if create_policy.get("sudo") and not sudo:
            sudo = True

        env_model = caller_env_model if caller_env_model is not None else self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()

        # 过滤非法字段并补齐后端默认值，避免交付表单必须暴露技术字段
        safe_vals = self._prepare_create_vals(env_model, vals)
        if not safe_vals:
            return self._err(400, "vals 中无可写字段")
        create_policy = self._create_execution_policy(model, safe_vals, ctx, p)
        if create_policy.get("allowed") is False:
            return self._err(
                int(create_policy.get("code") or 403),
                str(create_policy.get("message") or "当前数据不允许创建。"),
                reason_code=str(create_policy.get("reason_code") or "CREATE_POLICY_DENIED"),
            )
        if create_policy.get("sudo") and not sudo:
            env_model = env_model.sudo()
            safe_vals = self._prepare_create_vals(env_model, vals)
            if not safe_vals:
                return self._err(400, "vals 中无可写字段")
        project_id = self._current_project_id(p, ctx)
        if preauthorized_scope_meta is None:
            _, project_scope_meta = self._apply_record_scope(env_model, [], p, ctx)
        else:
            project_scope_meta = preauthorized_scope_meta
        if project_scope_meta.get("project_operation_strategy_mismatch"):
            return self._record_scope_denied("当前记录上下文与经营方式不一致，禁止创建业务数据", project_scope_meta)
        scope_company_id = int(project_scope_meta.get("company_id") or 0)
        company_field = env_model._fields.get("company_id")
        if scope_company_id and company_field:
            incoming_company_id = safe_vals.get("company_id")
            if incoming_company_id in (None, False, ""):
                # Related/computed company fields derive their value from the
                # owning record and are deliberately skipped as create
                # defaults. Scope enforcement must not convert that model-owned
                # relation into an explicit client write.
                if not getattr(company_field, "readonly", False):
                    safe_vals["company_id"] = scope_company_id
            else:
                try:
                    incoming_company_id = int(incoming_company_id or 0)
                except Exception:
                    incoming_company_id = 0
                if incoming_company_id != scope_company_id:
                    return self._record_scope_denied("当前公司上下文不允许创建到其他公司", project_scope_meta)
        scope_operation_strategy = str(project_scope_meta.get("operation_strategy") or "").strip()
        operation_field = env_model._fields.get("operation_strategy")
        if (
            scope_operation_strategy
            and operation_field
            and not getattr(operation_field, "related", None)
        ):
            incoming_operation_strategy = str(safe_vals.get("operation_strategy") or "").strip()
            if not incoming_operation_strategy:
                safe_vals["operation_strategy"] = scope_operation_strategy
            elif incoming_operation_strategy != scope_operation_strategy:
                return self._record_scope_denied("当前经营方式上下文不允许创建到其他经营方式", project_scope_meta)
        if project_scope_meta.get("project_id") and "project_id" in env_model._fields:
            incoming_project_id = safe_vals.get("project_id")
            if incoming_project_id in (None, False, ""):
                safe_vals["project_id"] = project_id
            else:
                try:
                    incoming_project_id = int(incoming_project_id or 0)
                except Exception:
                    incoming_project_id = 0
                if incoming_project_id != int(project_id or 0):
                    return self._record_scope_denied("当前记录上下文不允许创建到其他记录", project_scope_meta)

        # Both the original create and the existing missing-default correction
        # must classify errors only after their own savepoint has unwound.
        for attempt in range(2):
            point = None
            try:
                with self._mutation_savepoint() as point:
                    rec = NativeOperationProxy(self.env).create(env_model, safe_vals)
                break
            except (AccessError, AccessDenied, MissingError, UserError, EmptyInvoiceTaxTotalsError) as e:
                return self._mutation_exception_response(model, "create", e)
            except Exception as e:
                sqlstate = getattr(e, "pgcode", None)
                if p.get("op") == "relation_quick_create" and sqlstate in {"40001", "40P01", "55P03"}:
                    raise
                if (
                    sqlstate == "40001" and model == "res.users" and p.get("op") == "create"
                    and getattr(point, "closed", False) is True and not sudo and not self.env.su
                ):
                    from psycopg2.errors import SerializationFailure

                    if isinstance(e, SerializationFailure):
                        # A symbolic error code survives HTTP normalization.
                        return {
                            "ok": False, "code": 409,
                            "error": {
                                "code": REASON_CONFLICT, "reason_code": REASON_CONFLICT,
                                "message": "账号创建发生并发冲突，本次未保存，请重新保存。",
                                **failure_meta_for_reason(REASON_CONFLICT),
                            },
                        }
                column = self._extract_not_null_column(e) if not attempt and sqlstate != "40001" else None
                if column and safe_vals.get(column) in (None, ""):
                    retry_vals = dict(safe_vals)
                    if self._fill_not_null_column_fallback(env_model, retry_vals, column):
                        safe_vals = retry_vals
                        continue
                _logger.exception("create failed on %s (attempt=%s)", model, attempt + 1)
                return self._system_failure("create")

        data = {"id": rec.id}
        meta = {
            "op": "create",
            "model": model,
            "source_authority": self._source_authority_contract(model, "create"),
            "id": rec.id,
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        return data, meta

    def _op_write(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        ids, ids_error = self._read_ids_param(p)
        if ids_error:
            return ids_error
        vals = self._dig(p, "vals") or self._dig(p, "values") or {}
        if_match = self._dig(p, "if_match")
        return_fields = self._dig(p, RETURN_FIELDS_PARAM)
        if not isinstance(vals, dict) or not vals:
            return self._err(400, "缺少参数 vals")

        denied = self._check_mutation_policy(model, "write")
        if denied:
            return denied

        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()
        field_action = self._dig(p, FIELD_ACTION_PARAM)
        if field_action is not None:
            if (
                not isinstance(field_action, str)
                or list(vals) != [field_action]
                or type(vals[field_action]) is not bool
                or return_fields != [field_action]
            ):
                return self._err(400, "字段动作必须写入并回读声明中的布尔字段。")
            if not supports_field_action(env_model, field_action):
                return self._err(403, "当前字段动作不可用。", reason_code=REASON_PERMISSION_DENIED)
        versioned = supports_record_version(env_model)
        if versioned and len(ids) != 1:
            return self._err(400, "版本化写入仅支持单条记录")
        scoped_error = self._ensure_records_in_record_scope(env_model, ids, p, ctx)
        if scoped_error:
            return scoped_error
        project_id = self._current_project_id(p, ctx)
        _, project_scope_meta = self._apply_record_scope(env_model, [], p, ctx)
        if project_scope_meta.get("project_id") and "project_id" in env_model._fields and "project_id" in vals:
            try:
                incoming_project_id = int(vals.get("project_id") or 0)
            except Exception:
                incoming_project_id = 0
            if incoming_project_id and incoming_project_id != int(project_id or 0):
                return self._record_scope_denied("当前记录上下文不允许移动到其他记录", project_scope_meta)

        recs = env_model.browse(ids).exists()
        if not recs:
            return self._err(404, "记录不存在")

        data = {"ids": recs.ids}
        try:
            with self._mutation_savepoint():
                if versioned:
                    recs.check_access_rights("write")
                    recs.check_access_rule("write")
                    if not isinstance(if_match, str) or not if_match.startswith(TOKEN_PREFIX):
                        return self._err(400, "缺少有效的记录版本，请重新加载后再保存。")
                    if not isinstance(return_fields, list) or not return_fields or not all(
                        isinstance(field, str) and field.isidentifier() for field in return_fields
                    ):
                        return self._err(400, "return_fields 必须是非空的字段名称列表")
                    current_version = read_row_version(recs, project_scope_meta, lock=True)
                    if current_version != if_match:
                        return self._record_version_conflict()
                elif if_match is not None or return_fields is not None:
                    return self._err(400, "当前记录不支持版本化写入")

                safe_vals = self._prepare_write_vals(env_model, recs, vals)
                if not safe_vals:
                    return self._err(400, "vals 中无可写字段")
                NativeOperationProxy(self.env).write(recs, safe_vals)

                if versioned:
                    data.update(self._write_record_projection(recs, return_fields, p, ctx))
                    recs.env.flush_all()
                    version = read_row_version(recs, project_scope_meta)
                    if not version or version == if_match:
                        raise RuntimeError("Versioned write did not produce a new row revision")
                    data["record_version"] = version
        except (AccessError, AccessDenied, MissingError, UserError, EmptyInvoiceTaxTotalsError) as e:
            return self._mutation_exception_response(model, "write", e)
        except Exception as e:
            # Both an active writer and a row changed since the Odoo transaction
            # snapshot make this baseline stale. The savepoint has rolled back.
            if versioned and getattr(e, "pgcode", None) in {"55P03", "40001"}:
                return self._record_version_conflict()
            _logger.exception("write failed on %s", model)
            return self._system_failure("write")

        meta = {
            "op": "write",
            "model": model,
            "source_authority": self._source_authority_contract(model, "write"),
            "count": len(recs),
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        return data, meta

    def _record_version_conflict(self):
        return self._err(
            409,
            "数据已被其他操作更新，请重新加载后再保存。",
            reason_code=REASON_RECORD_VERSION_CONFLICT,
        )

    def _write_record_projection(self, recs, fields, params, context):
        unavailable = {"record_status": RECORD_UNAVAILABLE}
        try:
            # A write can move the record outside the caller's readable scope.
            if self._ensure_records_in_record_scope(recs, recs.ids, params, context):
                return unavailable
            readable = self._filter_readable_fields(recs, list(dict.fromkeys(fields)))
            rows = recs.read(readable)
        except (AccessError, AccessDenied, MissingError):
            return unavailable
        if len(rows) != 1 or rows[0].get("id") != recs.ids[0]:
            return unavailable

        # Even a native read override cannot return fields outside this projection.
        readable_fields = set(readable)
        row = {field: value for field, value in rows[0].items() if field in readable_fields}
        [row] = self._normalize_display_rows(recs, [row])
        results = []
        for field in fields:
            if field in row:
                results.append({"status": RECORD_AVAILABLE})
            else:
                results.append({
                    "status": FIELD_OMITTED,
                    "reason": FIELD_NOT_PROJECTED if field in readable_fields else RECORD_UNAVAILABLE,
                })
        return {"record_status": RECORD_AVAILABLE, "record": row, FIELD_RESULTS: results}

    def _format_csv_value(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            if len(value) == 2 and isinstance(value[1], str):
                return value[1]
            return ",".join(str(v) for v in value)
        if isinstance(value, dict):
            try:
                return str(value)
            except Exception:
                return ""
        return str(value)

    def _op_export_csv(self, model: str, p: Dict[str, Any], ctx: Dict[str, Any], sudo: bool):
        limit, limit_error = self._read_positive_param(p, "limit", 2000)
        if limit_error:
            return limit_error
        limit = min(limit, 10000)

        order = self._get_str(p, "order", "")
        domain, domain_error = self._read_domain_param(p)
        if domain_error:
            return domain_error
        raw_ids = self._dig(p, "ids", None)
        if raw_ids is None or raw_ids == [] or (isinstance(raw_ids, str) and not raw_ids.strip()):
            ids = []
        else:
            ids, ids_error = self._read_ids_param(p)
            if ids_error:
                return ids_error
        fields, fields_error = self._read_fields_param(p, [])
        if fields_error:
            return fields_error
        raw_column_labels = self._dig(p, "column_labels", {})
        if not isinstance(raw_column_labels, dict):
            return self._err(400, "column_labels 无效")

        env_model = self.env[model].with_context(ctx)
        if sudo:
            env_model = env_model.sudo()

        if fields == ["*"] or fields == "*":
            fields = list(env_model._fields.keys())
        if not fields:
            fallback = ["id", "name"] if "name" in env_model._fields else ["id"]
            fields = fallback
        fields_safe = self._filter_readable_fields(env_model, fields)
        field_semantics = self._normalize_list_field_semantics(
            env_model,
            self._dig(p, "field_semantics", []),
            fields_safe,
        )
        export_fields = [
            str((field_semantics.get(field_name) or {}).get("export_field") or field_name)
            for field_name in fields_safe
        ]
        export_fields = self._filter_readable_fields(env_model, list(dict.fromkeys(export_fields)))
        if export_fields:
            fields_safe = export_fields
        order = self._translate_semantic_order(order, field_semantics)

        if ids:
            scoped_error = self._ensure_records_in_record_scope(env_model, ids, p, ctx)
            if scoped_error:
                return scoped_error
            _, project_scope_meta = self._apply_record_scope(env_model, [], p, ctx)
            recs = env_model.browse(ids).exists()
        else:
            domain, _search_term = self._apply_search_term_domain(env_model, domain, p, fields_safe)
            domain, project_scope_meta = self._apply_record_scope(env_model, domain, p, ctx)
            recs = env_model.search(domain or [], order=order or None, limit=limit)
        import_compatible = self._get_bool(p, "import_compatible", False)
        if recs and import_compatible:
            # Native export owns external-ID generation and relational encoding.
            # Reuse the same scoped recordset; never rebuild an unrestricted search.
            fields_safe = list(dict.fromkeys(["id"] + fields_safe))
            try:
                native = recs.export_data(fields_safe)
            except (AccessError, UserError) as exc:
                return self._err(403, str(exc))
            csv_rows = native["datas"]
        elif recs:
            try:
                rows = recs.read(fields_safe)
            except AccessError as ae:
                _logger.warning("export_csv AccessError on %s, fallback fields. err=%s", model, ae)
                safe_min = ["id", "name"] if "name" in env_model._fields else ["id"]
                fields_safe = self._filter_readable_fields(env_model, safe_min)
                rows = recs.read(fields_safe)
            rows = self._normalize_display_rows(env_model, rows)
            csv_rows = [[self._format_csv_value(row.get(col)) for col in fields_safe] for row in rows]

        if import_compatible:
            column_labels = {field_name: field_name for field_name in fields_safe}
        else:
            default_fields = [name for name in fields_safe if not raw_column_labels.get(name)]
            field_metadata = env_model.fields_get(default_fields, attributes=["string"]) if default_fields else {}
            column_labels = {
                name: str(raw_column_labels.get(name) or field_metadata.get(name, {}).get("string") or name).strip()[:120]
                for name in fields_safe
            }

        if not recs:
            data = {
                "file_name": f"{model.replace('.', '_')}_empty.csv",
                "mime_type": "text/csv",
                "content_b64": "",
                "count": 0,
                "fields": fields_safe,
                "column_labels": column_labels,
            }
            meta = {
                "op": "export_csv",
                "model": model,
                "source_authority": self._source_authority_contract(model, "export_csv"),
                "count": 0,
                "project_scope": project_scope_meta,
                "record_scope": project_scope_meta,
            }
            return data, meta

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([column_labels.get(field_name) or field_name for field_name in fields_safe])
        writer.writerows(csv_rows)
        raw = buf.getvalue().encode("utf-8-sig")
        b64 = base64.b64encode(raw).decode("ascii")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        data = {
            "file_name": f"{model.replace('.', '_')}_{stamp}.csv",
            "mime_type": "text/csv",
            "content_b64": b64,
            "count": len(csv_rows),
            "fields": fields_safe,
            "column_labels": column_labels,
        }
        meta = {
            "op": "export_csv",
            "model": model,
            "source_authority": self._source_authority_contract(model, "export_csv"),
            "count": len(csv_rows),
            "limit": limit,
            "project_scope": project_scope_meta,
            "record_scope": project_scope_meta,
        }
        return data, meta
