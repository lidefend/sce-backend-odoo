# smart_core/controllers/intent_dispatcher.py
# -*- coding: utf-8 -*-

from odoo import http
from odoo.http import request
import logging, time
import os
from typing import Dict, Any

from werkzeug.exceptions import Unauthorized, Forbidden, BadRequest, NotFound
from odoo.exceptions import AccessError, MissingError, AccessDenied

from ..core.intent_router import canonical_intent_name, route_intent_payload
from ..core.context import RequestContext
from ..core.http_result_policy import (
    is_response as _is_response,
    normalize_result_shape as _normalize_result_shape,
    normalize_result_ok,
    normalize_error_result,
    result_http_status,
    result_is_success,
    response_requires_rollback,
)
from ..core.intent_access_policy import ANONYMOUS_INTENTS, is_anonymous_allowed_intent
from ..core.intent_operation_policy import (nested_params, normalize_intent_operation,
    ExecutionPolicyParameterError, ExecutionPolicyDeclarationError, UnknownIntentPolicyError)
from ..core.request_transaction import rollback_request_env
from ..security.intent_permission import check_intent_permission
from ..security.namespace_errors import NamespaceError
from ..security.platform_admin import user_is_tenant_config_admin
from ..core.trace import get_trace_id
from ..core.exceptions import (
    BAD_REQUEST,
    AUTH_REQUIRED,
    PERMISSION_DENIED,
    INTENT_NOT_FOUND,
    INTERNAL_ERROR,
    map_http_status_to_code,
    build_error_envelope,
)
from ..utils.reason_codes import REASON_PERMISSION_DENIED, failure_meta_for_reason

_logger = logging.getLogger(__name__)
SOURCE_KIND = "http_intent_dispatch_controller"
SOURCE_AUTHORITIES = ("odoo.http.request", "intent_router", "intent_permission", "handler_registry")
NO_BUSINESS_FACT_AUTHORITY = True


def source_authority_contract() -> Dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "write_proxy": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "runtime_carrier": "controllers.intent_dispatcher",
    }

# ✅ 匿名白名单（仅在“匿名请求”识别为真时生效；见 _is_anon_req）
ANON_ALLOWLIST = set(ANONYMOUS_INTENTS)

API_VERSION = "v1"
CONTRACT_VERSION = "1.0.0"
SCHEMA_VERSION = "1.0.0"
INTENT_CONTRACT_VERSIONS = {
    "system.init": "2.0.0",
}
INTENT_SCHEMA_VERSIONS = {
    "system.init": "2.0.0",
}


def _contract_version_for_intent(intent_name: str | None) -> str:
    return INTENT_CONTRACT_VERSIONS.get(str(intent_name or "").strip(), CONTRACT_VERSION)


def _schema_version_for_intent(intent_name: str | None) -> str:
    return INTENT_SCHEMA_VERSIONS.get(str(intent_name or "").strip(), SCHEMA_VERSION)

def _canon_intent(name: str) -> str:
    return canonical_intent_name(name or "", request.env)

# ===================== CORS 工具 =====================

def _cors_headers() -> Dict[str, str]:
    """
    统一 CORS 响应头：
    - 有 Origin：回显 Origin，并允许凭据（Cookie/Authorization）
    - 无 Origin（同源调用）：允许 '*'
    """
    origin = request.httprequest.headers.get("Origin")
    allow_origin = origin or "*"
    headers = {
        "Access-Control-Allow-Origin": allow_origin,
        "Vary": "Origin",
        "Access-Control-Allow-Methods": "POST, OPTIONS",
        "Access-Control-Allow-Headers": (
            "Content-Type, Authorization, X-Odoo-DB, X-DB, X-Anonymous-Intent, "
            "X-Trace-Id, X-Tenant, X-SC-Client-Type, X-SC-Delivery-Profile, "
            "If-None-Match, If-Match, Accept, X-Requested-With, X-Configuration-Preview"
        ),
        "Access-Control-Expose-Headers": "ETag",
        "Access-Control-Max-Age": "86400",
    }
    # 有 Origin 才允许凭据（与 * 互斥）
    if origin:
        headers["Access-Control-Allow-Credentials"] = "true"
    return headers


def _respond_json(payload: Any, *, status: int = 200):
    """统一 JSON 返回（所有分支必须走这里保证带 CORS 头）"""
    return request.make_json_response(payload, status=status, headers=_cors_headers())


def _respond_empty(*, status: int = 204, trace_id: str | None = None):
    """统一空返回（预检/304 等）"""
    resp = request.make_response("", status=status)
    resp.headers.update(_cors_headers())
    if trace_id:
        resp.headers["X-Trace-Id"] = trace_id
    return resp


def _is_anon_req(headers) -> bool:
    """宽松识别匿名意图触发标记"""
    v = (headers.get("X-Anonymous-Intent") or "").strip().lower()
    return v in {"1", "true", "yes", "on"}

def _error_response(
    code: str,
    message: str,
    status: int,
    trace_id: str,
    details: dict | None = None,
    error_fields: dict | None = None,
    intent_name: str | None = None,
):
    contract_version = _contract_version_for_intent(intent_name)
    payload = build_error_envelope(
        code=code,
        message=message,
        trace_id=trace_id,
        details=details,
        api_version=API_VERSION,
        contract_version=contract_version,
    )
    if error_fields and isinstance(payload.get("error"), dict):
        payload["error"].update(error_fields)
    resp = _respond_json(payload, status=status)
    resp.headers["X-Trace-Id"] = trace_id
    return resp


def _rollback_request_env(intent_name: str | None, trace_id: str | None):
    rollback_request_env(_logger, reason=f"intent:{intent_name or ''}", trace_id=trace_id, request_obj=request)


_NAMESPACE_STATUS = {
    "NS_NAMESPACE_REQUIRED": 400,
    "NS_UNKNOWN_NAMESPACE": 404,
    "NS_NAMESPACE_SUSPENDED": 403,
    "NS_NAMESPACE_CONFLICT": 409,
    "NS_NAMESPACE_AMBIGUOUS": 409,
    "NS_DATABASE_HINT_CONFLICT": 409,
    "NS_NAMESPACE_SIGNATURE_INVALID": 401,
    "NS_ROUTE_VERSION_MISMATCH": 503,
    "NS_TOKEN_NAMESPACE_MISMATCH": 401,
    "NS_TOKEN_AUDIENCE_MISMATCH": 401,
    "NS_PLATFORM_ADMIN_REQUIRED": 403,
    "NS_UPSTREAM_UNAVAILABLE": 503,
}


def _namespace_error(exc):
    """Surface a stable namespace code carried by the exception message."""

    text = str(exc or "").strip()
    if text.startswith("NS_"):
        code = text.split(" ", 1)[0]
        return code, _NAMESPACE_STATUS.get(code, 401)
    return "", 0


def _permission_error_details(intent_name: str, params: Dict[str, Any], message: str, *, env=None) -> dict:
    intent = str(intent_name or "").strip().lower()
    business_params = nested_params(params)
    details: Dict[str, Any] = {
        "intent": str(intent_name or "").strip(),
        "reason_code": REASON_PERMISSION_DENIED,
    }
    if message:
        details["cause"] = str(message)
    if intent != "api.data" and not intent.startswith("api.data."):
        return details
    model = str((business_params or {}).get("model") or "").strip()
    op = str((business_params or {}).get("op") or "").strip().lower()
    if not op:
        try:
            op = normalize_intent_operation(intent, business_params, env=env if env is not None else request.env)
        except (ExecutionPolicyDeclarationError, UnknownIntentPolicyError):
            # Error details do not invent execution authority if resolution failed.
            op = ""
    if intent == "api.data.batch":
        batch_action = str((business_params or {}).get("action") or "").strip().lower()
        if batch_action:
            op = f"batch.{batch_action}"
    if intent == "api.data" or intent.startswith("api.data."):
        if model:
            details["model"] = model
        if op:
            details["op"] = op
    return details


# ===================== 结果归一化 =====================

# ===================== 控制器 =====================

class IntentDispatcher(http.Controller):
    EXECUTION_TRANSPORT = "business_intent"
    SOURCE_KIND = SOURCE_KIND
    SOURCE_AUTHORITIES = SOURCE_AUTHORITIES
    NO_BUSINESS_FACT_AUTHORITY = NO_BUSINESS_FACT_AUTHORITY

    @classmethod
    def source_authority_contract(cls) -> Dict[str, Any]:
        return source_authority_contract()

    @http.route('/api/v1/intent', type='http', auth='public', methods=['POST', 'OPTIONS'], csrf=False)
    def handle_intent(self, **kwargs):
        ts0 = time.time()
        phase_start = time.perf_counter()
        phase_times = []
        dispatch_times = []

        def mark_phase(name):
            nonlocal phase_start
            now = time.perf_counter()
            phase_times.append((name, (now - phase_start) * 1000))
            phase_start = now

        headers = request.httprequest.headers
        trace_id = get_trace_id(headers)
        intent_name = None  # 便于异常日志打印
        params: Dict[str, Any] = {}

        try:
            _logger.info(
                "[intent] controller=%s module=%s trace=%s",
                self.__class__.__name__,
                self.__class__.__module__,
                trace_id,
            )
            # ---------- 预检短路 ----------
            if request.httprequest.method == "OPTIONS":
                return _respond_empty(status=204, trace_id=trace_id)

            # ---------- 读取并归一请求体 ----------
            body = request.httprequest.get_json(force=True, silent=True) or {}
            if not isinstance(body, dict):
                body = {}

            # 统一/规范化意图名
            intent_name_in = (body.get("intent") or "").strip()
            intent_name = _canon_intent(intent_name_in)
            if not intent_name:
                return _error_response(BAD_REQUEST, "缺少 intent 参数", 400, trace_id)

            # 兼容 params/payload
            params = body.get("params")
            params = dict(params) if isinstance(params, dict) else {}
            if not params and isinstance(body.get("payload"), dict):
                params = dict(body.get("payload"))
            request_explicit_db_param = "db" in params or "database" in params

            # 仅接收 dict 的 context
            context_in: Dict[str, Any] = dict(body.get("context")) if isinstance(body.get("context"), dict) else {}

            # 兼容：旧 context 里可能混入业务字段，不覆盖 params 显式给出的
            for k in (
                "db",
                "database",
                "login",
                "username",
                "password",
                "lang",
                "tz",
                "company_id",
                "current_company_id",
                "current_project_id",
                "project_id",
                "operation_strategy",
                "operationStrategy",
            ):
                if k in context_in and k not in params:
                    params[k] = context_in[k]

            # 修复 Header 传 DB 但后端不读的问题：统一 DB 解析优先级 + 安全边界
            hdr = request.httprequest.headers
            x_db_locked_hdr = hdr.get("X-Odoo-DB-Locked")
            x_db_hdr = (
                hdr.get("X-Odoo-Database")
                or hdr.get("X-Odoo-DB")
                or hdr.get("X-DB")
            )

            def _is_local_request() -> bool:
                try:
                    remote = request.httprequest.remote_addr or ""
                    host = request.httprequest.host or ""
                except Exception:
                    return False
                if remote in {"127.0.0.1", "::1"}:
                    return True
                return "localhost" in host or "127.0.0.1" in host

            def _env_is_dev() -> bool:
                env = (os.environ.get("ENV") or "").lower()
                if env in {"dev", "test", "local"}:
                    return True
                # 未设置 ENV 时，允许本地请求作为 DEV
                if not env and _is_local_request():
                    return True
                return False

            def _user_is_admin() -> bool:
                try:
                    return user_is_tenant_config_admin(request.env.user)
                except Exception:
                    return False

            def _default_db() -> str | None:
                if request.session.db:
                    return request.session.db
                if hasattr(request.env, "cr") and request.env.cr:
                    return request.env.cr.dbname
                return None

            # Batch C: the entry resolves the namespace.  A client database
            # hint is no longer a routing input, it is a conflict.
            hinted = (
                "db" in params
                or "database" in params
                or bool(str(x_db_hdr or "").strip())
                or bool(str(x_db_locked_hdr or "").strip())
                or bool(kwargs.get("db"))
            )
            if hinted:
                _logger.warning("Rejected client database hint on intent %s", intent_name)
                return _error_response(
                    "NS_DATABASE_HINT_CONFLICT",
                    "database hints are not accepted; the entry namespace decides the database",
                    409,
                    trace_id,
                    intent_name=intent_name,
                )

            is_anon = _is_anon_req(hdr) or intent_name == "session.bootstrap"

            # 统一 payload 下发给路由
            payload = {
                "intent": intent_name,
                "params": params,
                "context": context_in,
                "meta": body.get("meta") or {}
            }

            # A preview header only narrows request capability; it never authenticates a user.
            if hdr.get("X-Configuration-Preview"):
                context_in["business_config_preview_token"] = hdr.get("X-Configuration-Preview")
            # ---------- 统一上下文 ----------
            mark_phase("request_prepare")
            ctx = RequestContext.from_payload(payload)
            setattr(ctx, "trace_id", trace_id)
            setattr(ctx, "is_anonymous", is_anon)
            setattr(ctx, "db", params.get("db"))
            # 将 trace_id 透传给 handler
            context_in["trace_id"] = trace_id

            _logger.info(
                "[intent] trace=%s intent=%s anon=%s db=%s params.keys=%s",
                trace_id, intent_name, is_anon, params.get("db"),
                ",".join(sorted(params.keys())) if params else "-"
            )

            mark_phase("context_auth")
            # ---------- 权限校验 ----------
            skip_auth = is_anon and is_anonymous_allowed_intent(intent_name)
            if intent_name == "session.bootstrap":
                skip_auth = True
            if not skip_auth:
                check_intent_permission(ctx)

            mark_phase("permission")
            # ---------- 分发（关键：传递正确的 ctx） ----------
            raw_result = route_intent_payload(
                payload, ctx=ctx,
                observe=lambda name, duration: dispatch_times.append(("dispatch_" + name, duration)),
            )
            mark_phase("dispatch")

            # Handler 若直接返回 Response：补 CORS 后原样返回
            if _is_response(raw_result):
                if response_requires_rollback(None, raw_result.status_code):
                    request.env.cr.rollback()
                resp = raw_result
                resp.headers.update(_cors_headers())
                return resp

            result = _normalize_result_shape(raw_result)
            normalize_result_ok(result)

            # Backward-compat: legacy load_view handlers may return view payload at top-level
            if intent_name == "load_view" and isinstance(result, dict):
                data = result.get("data")
                if not data and any(k in result for k in ("layout", "view_type", "model", "permissions", "fields")):
                    legacy_data = {
                        k: result.pop(k)
                        for k in list(result.keys())
                        if k not in {"ok", "data", "meta", "code", "error", "status"}
                    }
                    result["data"] = legacy_data

            # ---------- 统一响应（含 CORS/ETag/304） ----------
            status = 200
            headers = _cors_headers()
            headers["X-Trace-Id"] = trace_id

            if isinstance(result, dict):
                status = result_http_status(result)
                etag = (result.get("meta") or {}).get("etag")
                if etag:
                    headers["ETag"] = f'"{etag}"'

                meta = result.setdefault("meta", {})
                meta.setdefault("trace_id", trace_id)
                meta.setdefault("intent", intent_name)
                meta.setdefault("elapsed_ms", int((time.time() - ts0) * 1000))
                meta.setdefault("api_version", API_VERSION)
                response_contract_version = _contract_version_for_intent(intent_name)
                meta.setdefault("contract_version", response_contract_version)
                meta.setdefault("schema_version", _schema_version_for_intent(intent_name))

                # 标准化错误结构
                if not result_is_success(result):
                    result = normalize_error_result(
                        result,
                        status,
                        status_code_mapper=map_http_status_to_code,
                        error_envelope_builder=build_error_envelope,
                        trace_id=trace_id,
                        api_version=API_VERSION,
                        contract_version=response_contract_version,
                    )
                    if status < 400:
                        status = status if status and status >= 400 else 500

            # Export numeric durations for successful reads without exposing
            # cache identity, record data or request parameters.
            handler_times = []
            assembly_path = ""
            assembly_metrics = []
            if status < 400 and isinstance(result, dict):
                meta = result.get("meta") or {}
                if intent_name == "ui.contract.v2":
                    projection = meta.get("projection_cache") or {}
                    stages = projection.get("stages_ms") or {}
                    fields = (
                        "authority_and_cache_lookup", "source_projection",
                        "v2_projection_and_seal", "scene_delivery_binding",
                        "v2_source_assembly", "v2_action_merge", "v2_action_binding", "v2_seal",
                        "post_runtime_actions", "post_modifier_dependencies",
                        "post_modifier_status", "post_trim", "post_cache_store", "post_runtime_seal",
                    )
                    handler_times = [("contract_" + key, stages.get(key)) for key in fields]
                    if projection.get("reason") == "assembled_v2_hot_cache_hit":
                        assembly_path = "assembled_hit"
                    elif "post_runtime_seal" in stages:
                        assembly_path = "fresh_assembly"
                    facts = projection.get("assembled_diagnostics") or {}
                    boolean_fields = (
                        "is_create_request", "relation_search_projected", "assembled_cache_written",
                        "node_validation_snapshot_ready", "identity_matched", "source_version_matched",
                        "entry_live", "assembled_present", "read_snapshot_ready", "gate_matched",
                    )
                    for key in boolean_fields:
                        if type(facts.get(key)) is bool:
                            value = "true" if facts[key] else "false"
                            assembly_metrics.append(f'contract_cache_{key};desc="{value}"')
                    reasons = {
                        "read_reason": {
                            "cache_identity_unavailable", "source_token_unavailable", "record_bound",
                            "entry_missing", "source_version_mismatch", "entry_expired", "source_type_mismatch",
                            "assembled_missing", "validation_snapshot_missing", "gate_mismatch",
                            "scene_mismatch", "reused",
                        },
                        "write_reason": {
                            "record_bound", "cache_identity_unavailable", "source_token_unavailable",
                            "relation_search_projected", "written", "reused",
                        },
                    }
                    for key, allowed in reasons.items():
                        value = facts.get(key)
                        if isinstance(value, str) and value in allowed:
                            assembly_metrics.append(f'contract_cache_{key};desc="{value}"')
                    scene_times = meta.get("scene_entry_timing_ms") or {}
                    handler_times.extend(("scene_" + key, scene_times.get(key)) for key in (
                        "declaration_registry", "published_route_authority",
                        "native_delegate_resolution", "native_target_binding",
                    ))
            handler_times = [(key, duration) for key, duration in handler_times
                             if type(duration) in (int, float) and 0 <= duration < float("inf")]

            def server_timing_header():
                metrics = [f"{name};dur={duration:.3f}"
                           for name, duration in phase_times + dispatch_times + handler_times]
                if assembly_path:
                    metrics.append(f'contract_assembly;desc="{assembly_path}"')
                return ", ".join(metrics + assembly_metrics)

            if status == 304:
                # 304 必须空体，但要带 ETag/CORS 头
                resp = request.make_response("", status=304)
                resp.headers.update(headers)
                mark_phase("conditional_response")
                resp.headers["Server-Timing"] = server_timing_header()
                return resp

            # Successful requests commit once in Odoo service.model.retrying,
            # after serialization. Failure envelopes roll back even for reads.
            if response_requires_rollback(result, status):
                request.env.cr.rollback()

            mark_phase("response_policy_transaction")
            response = request.make_json_response(result, status=status, headers=headers)
            mark_phase("json_response")
            # This excludes Odoo ingress/worker waiting and socket transmission.
            response.headers["Server-Timing"] = server_timing_header()
            return response
        except NamespaceError as e:
            # Batch C: the entry guard raises a typed rejection.  Dispatch it by
            # the code's own status instead of guessing from the message text.
            _rollback_request_env(intent_name, trace_id)
            return _error_response(e.code, e.message, e.http_status, trace_id, intent_name=intent_name)
        except (ExecutionPolicyParameterError, UnknownIntentPolicyError) as e:
            _rollback_request_env(intent_name, trace_id)
            return _error_response(e.code, str(e), e.http_status, trace_id, intent_name=intent_name)
        except AccessDenied as e:
            _rollback_request_env(intent_name, trace_id)
            ns_code, ns_status = _namespace_error(e)
            if ns_code:
                return _error_response(ns_code, str(e), ns_status, trace_id, intent_name=intent_name)
            return _error_response(AUTH_REQUIRED, "认证失败或 token 无效", 401, trace_id, intent_name=intent_name)
        except AccessError as e:
            _rollback_request_env(intent_name, trace_id)
            msg = str(e)
            if msg.startswith("FEATURE_DISABLED"):
                return _error_response("FEATURE_DISABLED", msg, 403, trace_id, intent_name=intent_name)
            if msg.startswith("LIMIT_EXCEEDED"):
                return _error_response("LIMIT_EXCEEDED", msg, 429, trace_id, intent_name=intent_name)
            return _error_response(
                PERMISSION_DENIED,
                msg,
                403,
                trace_id,
                details=_permission_error_details(intent_name, params, msg),
                error_fields={
                    "reason_code": REASON_PERMISSION_DENIED,
                    **failure_meta_for_reason(REASON_PERMISSION_DENIED),
                },
                intent_name=intent_name,
            )
        except MissingError as e:
            _rollback_request_env(intent_name, trace_id)
            return _error_response(INTENT_NOT_FOUND, str(e), 404, trace_id, intent_name=intent_name)
        except (BadRequest, Unauthorized, Forbidden, NotFound) as e:
            _rollback_request_env(intent_name, trace_id)
            status = getattr(e, "code", 400) or 400
            code = map_http_status_to_code(status)
            return _error_response(code, str(e), status, trace_id, intent_name=intent_name)
        except Exception as e:
            if isinstance(e, AccessDenied) or e.__class__.__name__ == "AccessDenied":
                _rollback_request_env(intent_name, trace_id)
                ns_code, ns_status = _namespace_error(e)
                if ns_code:
                    return _error_response(ns_code, str(e), ns_status, trace_id, intent_name=intent_name)
                return _error_response(AUTH_REQUIRED, "认证失败或 token 无效", 401, trace_id, intent_name=intent_name)
            _rollback_request_env(intent_name, trace_id)
            _logger.exception("intent dispatcher failed: %s", e)
            return _error_response(INTERNAL_ERROR, "内部错误", 500, trace_id, intent_name=intent_name)
