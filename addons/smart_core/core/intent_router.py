# -*- coding: utf-8 -*-
# smart_core/core/intent_router.py
from odoo.http import request
from odoo import api, SUPERUSER_ID
import logging
import time
from typing import Optional, Type, Dict, Any, Tuple
import odoo
from .base_handler import BaseIntentHandler
from .intent_operation_policy import policy_for_handler, UnknownIntentPolicyError
from .extension_loader import handlers_for_env
from .http_result_policy import execution_result_succeeded
from .request_identity import request_uid

_logger = logging.getLogger(__name__)
SOURCE_KIND = "intent_router_runtime_dispatch"
SOURCE_AUTHORITIES = ("handler_registry", "extension_loader", "odoo.env", "odoo.registry")
NO_BUSINESS_FACT_AUTHORITY = True


def source_authority_contract() -> Dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "write_proxy": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "runtime_carrier": "intent_router",
    }

# ---------- 工具：健壮解析 intent 名 ----------
def _normalize_intent_key(s: str) -> str:
    s = (s or "").strip()
    return s

def resolve_handler(intent: str, env=None) -> Optional[Type[BaseIntentHandler]]:
    key = _normalize_intent_key(intent)
    if not key:
        return None
    handlers = handlers_for_env(env) if env is not None else {}
    # 直接命中
    h = handlers.get(key)
    if h:
        return h
    # 宽容：小写再试一次（注册表若用小写 key）
    h = handlers.get(key.lower())
    if h:
        return h
    return None


def canonical_intent_name(intent: str, env) -> str:
    """Resolve public aliases from the same installed registry used to execute."""
    key = _normalize_intent_key(intent)
    handler = resolve_handler(key, env)
    return str(handler.INTENT_TYPE) if handler is not None else key

# ---------- 工具：按 db/context 构造 env/su_env ----------
def _build_envs(params: Dict[str, Any], add_ctx: Dict[str, Any], intent: str = "") -> Tuple[api.Environment, api.Environment, Any]:
    """
    返回 (env, su_env, extra_cursor)
    - 如果切换了 DB，会新开 cursor，调用方必须在 finally 里 cr.close()
    - 如果没切库，extra_cursor 为 None
    """
    import logging
    _logger = logging.getLogger(__name__)
    
    cur_db = request.env.cr.dbname
    requested_db = (params or {}).get("db") or (params or {}).get("_login_routing_db")
    # Machine credentials are bound to the database that routed the HTTP
    # request. Do not open a registry selected by anonymous payload data.
    target_db = cur_db if intent == "auth.machine.token" else requested_db or cur_db
    
    # 调试：打印数据库信息
    _logger.debug("[intent_router][debug] _build_envs target_db: %s", target_db)
    _logger.debug("[intent_router][debug] _build_envs cur_db: %s", cur_db)
    _logger.debug("[intent_router][debug] _build_envs request.env.cr.dbname: %s", request.env.cr.dbname)

    # 合并上下文：以传入的 add_ctx 覆盖 request.env.context
    base_ctx = dict(request.env.context or {})
    if add_ctx:
        base_ctx.update(add_ctx)
    # Enablement is database configuration, never request-supplied authority.
    base_ctx.pop("sc.core.extension_modules", None)

    if target_db == cur_db:
        env = api.Environment(
            request.env.cr,
            request_uid(request, default=getattr(request.env, "uid", None)),
            base_ctx,
        )
        su_env = api.Environment(env.cr, SUPERUSER_ID, dict(env.context))
        return env, su_env, None

    # 切库：新开 registry+cursor
    reg = odoo.registry(target_db)
    try:
        reg.check_signaling()  # ← 关键：捕捉 install/update 导致的注册表变化
    except Exception:
        # 不致命，继续
        pass

    cr = reg.cursor()
    try:
        env = api.Environment(cr, request_uid(request, default=getattr(request.env, "uid", None)), base_ctx)
        su_env = api.Environment(cr, SUPERUSER_ID, dict(env.context))
        return env, su_env, cr
    except Exception:
        cr.close()
        raise
def _dispatch(intent: str, params: dict, context: dict, meta: Optional[Dict[str, Any]] = None, observe=None, principal=None):
    """
    统一分发：显式依据 params.db 选择环境，合并 context，实例化 Handler 并调用。
    """
    import logging
    _logger = logging.getLogger(__name__)
    
    # 调试：打印参数
    _logger.debug("[intent_router][debug] _dispatch called with intent: %s", intent)
    _logger.debug(
        "[intent_router][debug] params.keys: %s",
        ",".join(sorted(str(key) for key in (params or {}))) or "-",
    )
    
    phase_start = time.perf_counter()

    def mark(name):
        nonlocal phase_start
        now = time.perf_counter()
        if observe is not None:
            observe(name, (now - phase_start) * 1000)
        phase_start = now

    # 1) 构造 env / su_env（必要时切库）
    env, su_env, extra_cr = _build_envs(params or {}, context or {}, intent=intent)
    mark("environment")
    try:
        handler_cls = resolve_handler(intent, env)
    except Exception:
        if extra_cr is not None:
            extra_cr.rollback()
            extra_cr.close()
        raise
    mark("resolve")
    if not handler_cls:
        if extra_cr is not None:
            extra_cr.close()
        return {"ok": False, "error": {"code": 404, "message": f"Unknown intent: {intent}"}}
    intent = str(handler_cls.INTENT_TYPE)
    dispatch_succeeded = False
    dispatch_result = None
    try:
        payload_envelope = {
            "intent": intent,
            "params": params or {},
            "context": context or {},
            "meta": meta or {},
        }
        # 2) 实例化 handler，注入 env/su_env/context/params
        handler = handler_cls(env=env, su_env=su_env, request=request, context=context or {}, payload=payload_envelope)
        handler._execution_principal = principal
        # 兼容旧字段
        try:
            setattr(handler, "params", params or {})
            setattr(handler, "payload", payload_envelope)
        except Exception:
            pass
        # 兼容：部分旧代码会直接访问 registry/cr/uid
        if not getattr(handler, "registry", None):
            handler.registry = env.registry
        if not getattr(handler, "cr", None):
            handler.cr = env.cr
        if not getattr(handler, "uid", None):
            handler.uid = env.uid

        # 3) 统一把参数传给 run（BaseIntentHandler.run 会转调 handle(payload, ctx)）
        mark("prepare_handler")
        result = handler.run(
            payload=payload_envelope,
            ctx=context or {},
        )
        mark("handler_run")
        dispatch_result = result
        dispatch_succeeded = execution_result_succeeded(result)
        return result
    finally:
        # 若新开了 cursor：成功请求要提交，否则关闭时会隐式回滚。
        if extra_cr is not None:
            try:
                if dispatch_succeeded:
                    _logger.info("[intent_router] commit extra cursor intent=%s db=%s", intent, env.cr.dbname)
                    try:
                        extra_cr.commit()
                    except Exception:
                        # A response is not successful unless its owned transaction
                        # commits. Preserve the failure and still close the cursor.
                        try:
                            extra_cr.rollback()
                        except Exception:
                            _logger.exception("[intent] rollback after commit failure (db=%s)", env.cr.dbname)
                        raise
                else:
                    _logger.info("[intent_router] rollback extra cursor intent=%s db=%s", intent, env.cr.dbname)
                    extra_cr.rollback()
            finally:
                extra_cr.close()

def route_intent_payload(payload: dict, ctx, observe=None) -> dict:
    """
    控制器调用的统一入口。
    payload: { "intent": "...", "params": {...}, "context": {...}, "meta": {...} }
    """
    started = time.perf_counter()
    intent = (payload or {}).get("intent") or ""
    params = (payload or {}).get("params") or {}
    context = (payload or {}).get("context") or {}
    meta = (payload or {}).get("meta") or {}
    # 小日志帮助定位 DB 实际选择
    try:
        db = params.get("db") or request.env.cr.dbname
        _logger.debug("[intent_router] intent=%s db=%s params.keys=%s",
                      intent, db, ",".join(sorted(params.keys())) if params else "-")
    except Exception:
        pass
    if observe is not None:
        observe("extension_and_envelope", (time.perf_counter() - started) * 1000)
        return _dispatch(intent, params, context, meta, observe=observe, principal=getattr(ctx, "principal", None))
    return _dispatch(intent, params, context, meta, principal=getattr(ctx, "principal", None))


class _NestedIntentRejected(Exception):
    def __init__(self, result):
        self.result = result
        super().__init__("nested intent returned failure")


def execute_nested_intent(parent, intent, *, payload=None, context=None, handler_scope=None):
    """Execute an internal command without a second transport or transaction.

    Payload cannot supply authentication, replace the actor or select a database.
    Child failure rolls back its savepoint even when the caller returns a result.
    A server-side handler scope can choose an internal consumer of admitted facts.
    """
    from contextlib import nullcontext

    from odoo.exceptions import AccessError
    from ..security.intent_permission import check_intent_target_permission
    from ..security.credential_service import assert_principal_scope

    payload = payload if isinstance(payload, dict) else {}
    params = payload.get("params", payload)
    if not isinstance(params, dict):
        raise ValueError("intent params must be an object")
    for key in ("db", "database", "_login_routing_db"):
        if params.get(key) and params[key] != parent.env.cr.dbname:
            raise AccessError("NESTED_INTENT_DATABASE_SWITCH_DENIED")
    child_context = dict(parent.context or {})
    child_context.update(context or {})
    # A child cannot erase a preview restriction inherited from its parent.
    for carrier in (parent.context, parent.params, getattr(parent, "payload", {}).get("context")):
        if isinstance(carrier, dict):
            for key in ("preview_token", "business_config_preview_token"):
                if carrier.get(key):
                    child_context[key] = carrier[key]
    child_context.pop("sc.core.extension_modules", None)
    env = parent.env(context=child_context)
    handler_cls = resolve_handler(intent, env)
    if handler_cls is None:
        raise UnknownIntentPolicyError("Unknown nested intent: %s" % intent)
    canonical = str(handler_cls.INTENT_TYPE)
    policy = policy_for_handler(handler_cls, params)
    if policy["mutates"] and not parent.is_write():
        raise AccessError("NESTED_INTENT_EFFECT_ESCALATION_DENIED")
    principal = getattr(parent, "_execution_principal", None)
    if principal:
        assert_principal_scope(principal, intent_name=canonical, params=params, env=env)
    envelope = {"intent": canonical, "params": params, "context": child_context,
                "meta": payload.get("meta", {})}
    try:
        with env.cr.savepoint():
            check_intent_target_permission(env, canonical, params, meta=envelope["meta"])
            handler = handler_cls(env=env, request=parent.request,
                                  context=child_context, payload=envelope)
            handler._execution_principal = principal
            with handler_scope(handler) if handler_scope is not None else nullcontext():
                result = handler.run(payload=envelope, ctx=child_context)
            if not execution_result_succeeded(result):
                raise _NestedIntentRejected(result)
            return result
    except _NestedIntentRejected as rejected:
        return rejected.result
