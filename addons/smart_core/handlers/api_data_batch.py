# -*- coding: utf-8 -*-

import logging
import re
import base64
import csv
from hashlib import sha256
import io
from datetime import datetime, timezone
from typing import Any, Dict, List
from secrets import token_hex
from uuid import uuid4

from odoo.exceptions import AccessError

from ..core.base_handler import BaseIntentHandler
from ..core.batch_result_protocol import (
    BATCH_DEFAULT_PAGE_SIZE,
    BATCH_FAILURE_MESSAGES,
    BATCH_MAX_PAGE_SIZE,
    BATCH_RESULT_MODEL,
    BATCH_RESULT_UNAVAILABLE,
    BATCH_ROW_UNAVAILABLE,
    batch_scope,
    decode_cursor,
    encode_cursor,
)
from ..core.project_context import apply_business_scope_domain
from ..core.request_params import parse_positive_int
from ..core.native_operation_proxy import NativeOperationProxy
from .reason_codes import (
    REASON_CONFLICT,
    REASON_NOT_FOUND,
    REASON_PERMISSION_DENIED,
    REASON_WRITE_FAILED,
    batch_failure_meta,
)
from ..utils.idempotency import (
    build_idempotency_conflict_response,
    build_idempotency_fingerprint,
    build_idempotency_in_flight_response,
    claim_write_idempotency,
    complete_write_idempotency,
    normalize_request_id,
)

_logger = logging.getLogger(__name__)
_BATCH_EVENT = "API_DATA_BATCH"


def _collect_batch_params(handler, payload: Dict[str, Any]) -> Dict[str, Any]:
    params = {}
    if isinstance(payload, dict):
        if isinstance(payload.get("context"), dict):
            params.setdefault("context", {}).update(payload.get("context") or {})
        params.update(payload.get("params") or {})
        params.update(payload.get("payload") or {})
    if isinstance(handler.params, dict):
        params.update(handler.params)
    return params


def _batch_request_context(params: Dict[str, Any]) -> Dict[str, Any]:
    ctx = dict(params.get("context") or {}) if isinstance(params.get("context"), dict) else {}
    company_id, company_error = parse_positive_int(params.get("company_id"), allow_empty=True)
    if not company_error and company_id:
        ctx["allowed_company_ids"] = [company_id]
        ctx["company_id"] = company_id
    project_id, project_error = parse_positive_int(
        params.get("current_project_id") or params.get("project_id"),
        allow_empty=True,
    )
    if not project_error and project_id:
        ctx["current_project_id"] = project_id
        ctx.setdefault("default_project_id", project_id)
    operation_strategy = str(params.get("operation_strategy") or params.get("operationStrategy") or "").strip()
    if operation_strategy:
        ctx["operation_strategy"] = operation_strategy
    return ctx


def _build_failed_csv(model: str, action: str, failed_rows: List[Dict[str, Any]]):
    if not failed_rows:
        return {"file_name": "", "content_b64": "", "count": 0}
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["model", "action", "id", "reason_code", "retryable", "error_category", "message"])
    for row in failed_rows:
        writer.writerow([
            model,
            action,
            row.get("id") or "",
            row.get("reason_code") or "",
            bool(row.get("retryable")),
            row.get("error_category") or "",
            row.get("message") or "",
        ])
    raw = buf.getvalue().encode("utf-8-sig")
    b64 = base64.b64encode(raw).decode("ascii")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return {
        "file_name": f"{model.replace('.', '_')}_{action}_failed_{stamp}.csv",
        "content_b64": b64,
        "count": len(failed_rows),
    }


class ApiDataBatchHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "native_crud"
    INTENT_TYPE = "api.data.batch"
    DESCRIPTION = "Batch update with a stored failure result receipt"
    VERSION = "0.1.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    MACHINE_ACCESS = "write"
    ACL_MODE = "explicit_check"
    SOURCE_KIND = "odoo_orm_batch_write_proxy"
    SOURCE_AUTHORITIES = ("odoo.orm", "ir.model.access", "ir.rule", "ir.model.fields")

    ACTION_MAP = {
        "archive": {"active": False},
        "activate": {"active": True},
    }

    def _err(self, code: int, message: str):
        return {"ok": False, "error": {"code": code, "message": message}, "code": code}

    def _record_scope_denied(self, message: str, scope_meta: Dict[str, Any]):
        return {
            "ok": False,
            "error": {
                "code": 403,
                "message": message,
                "kind": "permission",
                "project_scope": scope_meta,
                "record_scope": scope_meta,
            },
            "code": 403,
        }

    def _project_scope_denied(self, message: str, scope_meta: Dict[str, Any]):
        return self._record_scope_denied(message, scope_meta)

    def _source_authority_contract(self, model: str, action: str) -> Dict[str, Any]:
        return {
            "kind": self.SOURCE_KIND,
            "authorities": list(self.SOURCE_AUTHORITIES),
            "model": str(model or ""),
            "action": str(action or "write"),
            "proxy_only": True,
        }

    def _get_ids(self, params: Dict[str, Any]) -> List[int]:
        ids, _error = self._read_ids(params)
        return ids

    def _read_ids(self, params: Dict[str, Any]):
        ids = params.get("ids") or []
        if isinstance(ids, list):
            values = []
            for raw in ids:
                try:
                    value = int(raw)
                except Exception:
                    return [], self._err(400, "ids 无效")
                if value <= 0:
                    return [], self._err(400, "ids 无效")
                values.append(value)
            return list(dict.fromkeys(values)), None
        try:
            value = int(ids)
        except Exception:
            return [], self._err(400, "ids 无效")
        if value <= 0:
            return [], self._err(400, "ids 无效")
        return [value], None

    def _resolve_vals(self, params: Dict[str, Any]):
        action = str(params.get("action") or "").strip().lower()
        if action in self.ACTION_MAP:
            return action, dict(self.ACTION_MAP[action]), None
        if action == "assign":
            uid, uid_error = parse_positive_int(params.get("assignee_id"))
            if uid_error:
                return action, {}, self._err(400, "assignee_id 无效")
            return action, {"user_id": uid}, None
        vals = params.get("vals") or params.get("values") or {}
        if isinstance(vals, dict) and vals:
            return "write", vals, None
        return action, {}, None

    def _normalize_if_match_map(self, params: Dict[str, Any]):
        raw = params.get("if_match_map") or {}
        if not isinstance(raw, dict):
            return {}, self._err(400, "if_match_map 无效")
        normalized: Dict[int, str] = {}
        for key, value in raw.items():
            rid, rid_error = parse_positive_int(key)
            if rid_error:
                return {}, self._err(400, "if_match_map 无效")
            val = str(value or "").strip()
            if not val:
                return {}, self._err(400, "if_match_map 无效")
            normalized[rid] = val
        return normalized, None

    def _write_batch_audit(self, *, trace_id: str, model: str, action: str, ids: List[int], vals: Dict[str, Any], idem_key: str, idem_fingerprint: str, result: Dict[str, Any], company_id: int):
        Audit = self.env.get("sc.audit.log")
        if Audit is None:
            return
        try:
            with self.env.cr.savepoint():
                Audit.write_event(
                    event_code=_BATCH_EVENT,
                    model=model,
                    res_id=0,
                    action=action or "write",
                    after={
                        "ids": ids,
                        "vals": vals,
                        "idempotency_key": idem_key,
                        "idempotency_fingerprint": idem_fingerprint,
                        "result": result,
                    },
                    reason="batch update",
                    trace_id=trace_id or "",
                    company_id=company_id,
                )
        except Exception as exc:
            if getattr(exc, "pgcode", None) in {"40001", "40P01"}:
                raise
            _logger.warning("Could not record the batch audit trail", exc_info=True)

    def handle(self, payload=None, ctx=None):
        params = _collect_batch_params(self, payload or {})
        model = str(params.get("model") or "").strip()
        ids, error = self._read_ids(params)
        if error:
            return error
        action, vals, error = self._resolve_vals(params)
        if error:
            return error
        if_match, error = self._normalize_if_match_map(params)
        if error:
            return error
        if any(key in params for key in ("failed_preview_limit", "failed_limit", "failed_offset", "export_failed_csv", "cursor", "batch_id")):
            return self._err(400, "请通过批量结果查询接口读取失败明细")
        if not model or not ids:
            return self._err(400, "缺少参数 model 或 ids")
        if model not in self.env:
            return self._err(404, "模型不存在")

        context = _batch_request_context(params)
        try:
            with self.env.cr.savepoint():
                return self._execute_batch(params, model, ids, action, vals, if_match, context)
        except AccessError:
            return self._err(403, "无权执行当前批量操作")

    def _execute_batch(self, params, model, ids, action, vals, if_match, context):
        env_model = self.env[model].with_context(context)
        native = NativeOperationProxy(self.env)
        native.require_model_access(env_model, "write")
        scoped_domain, scope_meta = apply_business_scope_domain(
            env_model, [("id", "in", ids)], params, context,
        )
        scope = batch_scope(env_model, scope_meta)
        if scope_meta.get("applied") and env_model.with_context(active_test=False).search_count(scoped_domain) != len(ids):
            return self._record_scope_denied("当前记录上下文不允许批量修改其他记录的数据", scope_meta)
        safe_vals = {field: value for field, value in vals.items() if field in env_model._fields}
        if not safe_vals:
            return self._err(400, "vals 中无可写字段")
        request_id = normalize_request_id(params.get("request_id"), prefix="adb_req")
        key = str(params.get("idempotency_key") or "").strip() or request_id
        trace_id = str((self.context or {}).get("trace_id") or "") or f"adb_{uuid4().hex}"
        fingerprint = build_idempotency_fingerprint({
            "model": model, "action": action, "ids": ids, "vals": safe_vals,
            "if_match": if_match, "scope": scope,
        }, normalize_id_keys=["ids"])
        stored_key = f"{_BATCH_EVENT}:{sha256(key.encode()).hexdigest()}"
        identity = {
            "event_code": _BATCH_EVENT, "idempotency_key": stored_key, "fingerprint": fingerprint,
            "model": model, "company_id": scope["company_id"],
        }
        claim = claim_write_idempotency(self.env, **identity, trace_id=trace_id, fallback_to_audit=False)
        store = self.env[BATCH_RESULT_MODEL]
        if claim["mode"] == "replay":
            summary = store._replay_receipt(
                receipt_id=claim["replay_payload"].get("receipt_id"), model=model, scope=scope,
            )
            if not summary:
                return _result_unavailable()
            return self._receipt(summary, request_id, replayed=True)
        if claim["mode"] in {"conflict", "in_flight"}:
            error = build_idempotency_conflict_response if claim["mode"] == "conflict" else build_idempotency_in_flight_response
            return error(intent_type=self.INTENT_TYPE, request_id=request_id, idempotency_key=key, trace_id=trace_id)
        if not claim.get("record_id") or claim["mode"] not in {"claimed", "takeover"}:
            raise RuntimeError("Batch execution could not acquire a persisted idempotency claim")
        failures = self._write_rows(native, env_model, ids, safe_vals, if_match)
        receipt_id, summary = store._store_snapshot(
            batch_id=uuid4().hex, cursor_secret=token_hex(32), model=model, scope=scope,
            action=action, failures=failures, succeeded=len(ids) - len(failures), trace_id=trace_id,
        )
        completed = complete_write_idempotency(
            self.env, **identity, result={"receipt_id": receipt_id}, trace_id=trace_id,
        )
        if not completed.get("recorded") or completed.get("record_id") != claim["record_id"]:
            raise RuntimeError("Batch receipt could not be committed with the business writes")
        self._write_batch_audit(
            trace_id=trace_id, model=model, action=action, ids=ids, vals=safe_vals,
            idem_key=key, idem_fingerprint=fingerprint, result=summary, company_id=scope["company_id"],
        )
        return self._receipt(summary, request_id, replayed=False)

    def _write_rows(self, native, model, ids, vals, if_match):
        failures = []
        for record_id in ids:
            try:
                with self.env.cr.savepoint():
                    reason = self._write_row(native, model, record_id, vals, if_match.get(record_id))
            except AccessError:
                reason = REASON_PERMISSION_DENIED
            except Exception as exc:
                if getattr(exc, "pgcode", None) in {"40001", "40P01"}:
                    raise
                _logger.warning("Batch record write failed on %s/%s", model._name, record_id, exc_info=True)
                reason = REASON_WRITE_FAILED
            if reason:
                failures.append({"id": record_id, "reason_code": reason})
        return failures

    def _write_row(self, native, model, record_id, vals, expected):
        record = model.browse(record_id).exists()
        if not record:
            return REASON_NOT_FOUND
        native.require_record_access(record, "write")
        if expected and record.write_date and record.write_date.strftime("%Y-%m-%d %H:%M:%S") != expected:
            return REASON_CONFLICT
        native.write(record, vals, check_model=False)
        return None

    def _receipt(self, summary, request_id, *, replayed):
        return {
            "ok": True,
            "data": {**summary, "request_id": request_id, "idempotent_replay": replayed},
            "meta": {
                "trace_id": summary["trace_id"], "write_mode": "batch",
                "source_authority": self._source_authority_contract(summary["model"], summary["action"]),
            },
        }


class ApiDataBatchResultHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ("read",)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "batch.result.query"
    DESCRIPTION = "Read authorized failures from a completed batch"
    VERSION = "0.1.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]
    MACHINE_ACCESS = "read"
    ACL_MODE = "explicit_check"
    SOURCE_KIND = "retained_batch_failure_projection"
    SOURCE_AUTHORITIES = ("sc.api.data.batch.result", "ir.model.access", "ir.rule", "business_scope")

    def handle(self, payload=None, ctx=None):
        params = _collect_batch_params(self, payload or {})
        op = params.get("op") or "read"
        if op not in ("read", "export_csv"):
            return self._error(400, "批量结果仅支持分页读取和导出")
        model_name = str(params.get("model") or "").strip()
        batch_id = params.get("batch_id")
        if not model_name or not isinstance(batch_id, str) or not re.fullmatch(r"[0-9a-f]{32}", batch_id):
            return self._error(400, "缺少有效的 model 或 batch_id")
        cursor = params.get("cursor")
        limit, error = parse_positive_int(params.get("limit"), allow_empty=True)
        if error or (limit is not None and limit > BATCH_MAX_PAGE_SIZE) or (op == "export_csv" and (cursor is not None or limit is not None)):
            return self._error(400, "无效的批量结果分页参数")
        if model_name not in self.env:
            return _result_unavailable()
        context = {**_batch_request_context(params), "active_test": False}
        model = self.env[model_name].with_context(context)
        try:
            NativeOperationProxy(self.env).require_model_access(model, "read")
            _, scope_meta = apply_business_scope_domain(model, [], params, context)
            snapshot = self.env[BATCH_RESULT_MODEL]._open_snapshot(
                batch_id=batch_id, model=model_name, scope=batch_scope(model, scope_meta),
            )
            if not snapshot:
                return _result_unavailable()
            return self._read_snapshot(snapshot, model, params, context, op, cursor, limit or BATCH_DEFAULT_PAGE_SIZE)
        except AccessError:
            return _result_unavailable()

    def _read_snapshot(self, snapshot, model, params, context, op, cursor, limit):
        failures = snapshot.failures or []
        offset = 0
        if cursor is not None:
            offset = decode_cursor(snapshot.batch_id, snapshot.cursor_secret, cursor, limit)
            if offset is None or offset >= len(failures):
                return self._error(400, "无效的批量结果游标")
        if op == "export_csv":
            rows = self._project_failures(model, failures, params, context)
            return {"ok": True, "data": {
                "batch_id": snapshot.batch_id,
                "file": _build_failed_csv(snapshot.subject_model, snapshot.action, rows),
            }}
        rows = self._project_failures(model, failures[offset:offset + limit], params, context)
        end = offset + len(rows)
        next_cursor = encode_cursor(snapshot.batch_id, snapshot.cursor_secret, end, limit) if end < len(failures) else None
        return {"ok": True, "data": {
            "batch_id": snapshot.batch_id, "total": len(failures), "failures": rows, "next_cursor": next_cursor,
        }}

    def _project_failures(self, model, failures, params, context):
        if not failures:
            return []
        domain, _ = apply_business_scope_domain(
            model, [("id", "in", [row["id"] for row in failures])], params, context,
        )
        readable_ids = set(model.search(domain).ids)
        rows = []
        for row in failures:
            record_id = row["id"]
            if record_id not in readable_ids:
                rows.append({"id": None, "reason_code": BATCH_ROW_UNAVAILABLE, "retryable": False})
                continue
            reason = row["reason_code"]
            rows.append({
                "id": record_id, "reason_code": reason, "message": BATCH_FAILURE_MESSAGES[reason],
                **batch_failure_meta(reason),
            })
        return rows

    def _error(self, code, message, reason=None):
        error = {"code": code, "message": message}
        if reason:
            error["reason_code"] = reason
        return {"ok": False, "code": code, "error": error}

def _result_unavailable():
    return {"ok": False, "code": 404, "error": {
        "code": 404, "message": "批量结果不可用", "reason_code": BATCH_RESULT_UNAVAILABLE,
    }}
