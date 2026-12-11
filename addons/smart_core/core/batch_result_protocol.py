"""Shared declaration and cursor protocol for retained batch failure results."""

import hashlib
import hmac
import re

from ..utils.reason_codes import REASON_CONFLICT, REASON_NOT_FOUND, REASON_PERMISSION_DENIED, REASON_WRITE_FAILED

BATCH_WRITE_INTENT = "api.data.batch"
BATCH_RESULT_INTENT = "batch.result.query"
BATCH_RESULT_MODEL = "sc.api.data.batch.result"
BATCH_RETENTION_SECONDS = 86400
BATCH_DEFAULT_PAGE_SIZE = 40
BATCH_MAX_PAGE_SIZE = 200
BATCH_RESULT_UNAVAILABLE = "BATCH_RESULT_UNAVAILABLE"
BATCH_ROW_UNAVAILABLE = "BATCH_ROW_UNAVAILABLE"
BATCH_FAILURE_MESSAGES = {
    REASON_CONFLICT: "记录已变更",
    REASON_NOT_FOUND: "记录不可用",
    REASON_PERMISSION_DENIED: "无写入权限",
    REASON_WRITE_FAILED: "写入失败",
}


def batch_result_policy():
    return {
        "execution_intent": BATCH_WRITE_INTENT,
        "batch_id_field": "batch_id",
        "summary_fields": ["succeeded", "failed"],
        "expires_at_field": "expires_at",
        "retention_seconds": BATCH_RETENTION_SECONDS,
        "authorization": "owner_company_business_scope_and_current_record_read",
        "unavailable_reason": BATCH_RESULT_UNAVAILABLE,
        "query": {
            "intent": BATCH_RESULT_INTENT,
            "operation": "read",
            "model_param": "model",
            "batch_id_param": "batch_id",
            "cursor_param": "cursor",
            "limit_param": "limit",
            "page_size_default": BATCH_DEFAULT_PAGE_SIZE,
            "page_size_max": BATCH_MAX_PAGE_SIZE,
            "ordering": "snapshot_request_order",
            "rows_field": "failures",
            "total_field": "total",
            "next_cursor_field": "next_cursor",
            "row": {
                "id_field": "id",
                "reason_field": "reason_code",
                "retryable_field": "retryable",
                "message_field": "message",
                "reason_codes": [*BATCH_FAILURE_MESSAGES, BATCH_ROW_UNAVAILABLE],
                "unavailable_reason": BATCH_ROW_UNAVAILABLE,
                "unavailable_id": None,
            },
        },
        "export": {"operation": "export_csv", "file_field": "file"},
    }


def batch_scope(model, meta):
    return {
        "company_id": model.env.company.id,
        "allowed_company_ids": sorted(model.env.companies.ids),
        "scope_company_id": meta.get("company_id"),
        "project_id": meta.get("project_id"),
        "operation_strategy": meta.get("operation_strategy") or "",
    }


def encode_cursor(batch_id, secret, offset, limit):
    payload = f"{batch_id}:{offset}:{limit}".encode()
    signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return f"{offset}.{signature}"


def decode_cursor(batch_id, secret, token, limit):
    match = re.fullmatch(r"([1-9][0-9]{0,9})\.[a-f0-9]{64}", token) if isinstance(token, str) else None
    if not match:
        return None
    offset = int(match[1])
    return offset if hmac.compare_digest(token, encode_cursor(batch_id, secret, offset, limit)) else None
