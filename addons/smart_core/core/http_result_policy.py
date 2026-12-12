# -*- coding: utf-8 -*-
from typing import Any, Dict


SYMBOLIC_ERROR_STATUS = {
    "BAD_REQUEST": 400,
    "MISSING_PARAMS": 400,
    "AUTH_REQUIRED": 401,
    "PERMISSION_DENIED": 403,
    "FEATURE_DISABLED": 403,
    "INTENT_NOT_FOUND": 404,
    "VALIDATION_ERROR": 422,
    "LIMIT_EXCEEDED": 429,
    "INTERNAL_ERROR": 500,
}


def result_is_success(result: Dict[str, Any] | None) -> bool:
    if not isinstance(result, dict):
        return True
    ok = result.get("ok", True)
    if isinstance(ok, bool):
        return ok
    if isinstance(ok, (int, float)):
        return bool(ok)
    if isinstance(ok, str):
        return ok.strip().lower() not in {"0", "false", "no", "off"}
    return bool(ok)


def normalize_result_ok(result: Dict[str, Any] | None) -> Dict[str, Any] | None:
    if isinstance(result, dict) and "ok" in result:
        result["ok"] = result_is_success(result)
    return result


def _coerce_http_status(raw: Any, *, success: bool, default: int = 200) -> int:
    if isinstance(raw, str) and raw.strip().upper() in SYMBOLIC_ERROR_STATUS:
        return SYMBOLIC_ERROR_STATUS[raw.strip().upper()]
    try:
        status = int(raw)
    except Exception:
        return 500 if not success else default
    if status < 100 or status > 599:
        return 500 if not success else default
    return status


def response_requires_rollback(result: Dict[str, Any] | None, status: int) -> bool:
    """Failure responses discard writes; Odoo owns successful request commit."""
    return not 200 <= int(status or 0) < 400 or not result_is_success(result)


def normalize_error_result(
    result: Dict[str, Any],
    status: int,
    *,
    status_code_mapper,
    error_envelope_builder,
    trace_id: str | None,
    api_version: str,
    contract_version: str,
) -> Dict[str, Any]:
    if result_is_success(result):
        return result
    err = result.get("error") if isinstance(result.get("error"), dict) else {}
    if "code" not in err or "message" not in err:
        return error_envelope_builder(
            code=status_code_mapper(status),
            message=str(err or "请求失败"),
            trace_id=trace_id,
            api_version=api_version,
            contract_version=contract_version,
        )
    if isinstance(err.get("code"), int):
        next_result = dict(result)
        next_error = dict(err)
        next_error["code"] = status_code_mapper(status)
        next_result["error"] = next_error
        return next_result
    return result


def result_http_status(result: Dict[str, Any] | None, default: int = 200) -> int:
    payload = result if isinstance(result, dict) else {}
    success = result_is_success(payload)
    raw = payload.get("code", None)
    if raw is None:
        error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
        error_code = error.get("code") if "code" in error else None
        if isinstance(error_code, int):
            raw = error_code
        elif isinstance(error_code, str) and error_code.strip().upper() in SYMBOLIC_ERROR_STATUS:
            raw = SYMBOLIC_ERROR_STATUS[error_code.strip().upper()]
        else:
            raw = 500 if not success else default
    return _coerce_http_status(raw, success=success, default=default)


def is_response(obj: Any) -> bool:
    """鸭子类型判断是否为 Response 对象"""
    return hasattr(obj, "headers") and hasattr(obj, "status_code") and hasattr(obj, "get_data")

def normalize_result_shape(res: Any) -> Dict[str, Any]:
    """
    归一化 handler 返回：
    - (data, meta|code)：
        * 若第二项为 int → 视为 HTTP code
        * 若第二项为 dict → 视为 meta（其中的 code 会被提取到顶层）
    - 仅 data 且包含 token/user/system → {"ok": True, "data": res, "meta": {}}
    - dict 但未含 ok/data/meta → 自动补齐
    - 其他类型 → {"ok": True, "data": {"raw": res}, "meta": {}}
    - 若是 Response 对象 → {"__response__": res}（上层直接透传并补 CORS）
    """
    if is_response(res):
        return {"__response__": res}

    # Support dataclass-like wrappers such as IntentExecutionResult.
    to_legacy = getattr(res, "to_legacy_dict", None)
    if callable(to_legacy):
        legacy = to_legacy()
        if not isinstance(legacy, dict):
            raise TypeError("Handler result conversion must return an intent envelope")
        out = dict(legacy)
        out.setdefault("ok", True)
        out.setdefault("data", {})
        out.setdefault("meta", {})
        return out

    if hasattr(res, "ok") and hasattr(res, "data"):
        out = {
            "ok": getattr(res, "ok", True),
            "data": getattr(res, "data", {}) or {},
            "meta": getattr(res, "meta", {}) or {},
        }
        err = getattr(res, "error", None)
        if err is not None:
            out["error"] = err if isinstance(err, dict) else {"raw": str(err)}
        code = getattr(res, "code", None)
        if isinstance(code, int):
            out["code"] = code
        status = getattr(res, "status", None)
        if status is not None:
            out["status"] = str(status)
        return out

    if isinstance(res, (list, tuple)):
        if len(res) == 2 and isinstance(res[0], dict):
            data, second = res
            code = None
            meta = {}
            if isinstance(second, int):
                code = second
            elif isinstance(second, dict):
                meta = second or {}
                if isinstance(meta.get("code"), int):
                    code = meta["code"]
            out = {"ok": True, "data": data or {}, "meta": meta}
            if code is not None:
                out["code"] = code
            return out
        return {"ok": True, "data": {"raw": res}, "meta": {}}

    if isinstance(res, dict):
        # 某些 Handler 会直接返回 {"token":...,"user":...}
        if not any(key in res for key in ("data", "ok", "error", "code")) and ("token" in res or "user" in res or "system" in res):
            return {"ok": True, "data": res, "meta": {}}
        out = dict(res)
        out.setdefault("ok", True)
        out.setdefault("data", {})
        out.setdefault("meta", {})
        return out

    return {"ok": True, "data": {"raw": res}, "meta": {}}

def execution_result_succeeded(result: Any) -> bool:
    """One outcome interpretation for HTTP and explicitly owned cursors."""
    if is_response(result):
        return not response_requires_rollback(None, result.status_code)
    payload = normalize_result_shape(result)
    return not response_requires_rollback(payload, result_http_status(payload))
