# smart_core/core/base_handler.py
# -*- coding: utf-8 -*-
import logging
from typing import Any, Dict, Optional
from odoo import api, SUPERUSER_ID
from odoo.exceptions import AccessError
from ..security.intent_authorization import authorize_handler
import  inspect
from .execution_family import handler_execution_contract
from .intent_operation_policy import (is_write_intent, preview_write_error,
    policy_for_handler, ExecutionPolicyParameterError)

_logger = logging.getLogger(__name__)
SOURCE_KIND = "intent_handler_runtime_base"
SOURCE_AUTHORITIES = ("handler_payload", "odoo.env", "ir.model.access", "res.groups")
NO_BUSINESS_FACT_AUTHORITY = True


def source_authority_contract() -> Dict[str, Any]:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "write_proxy": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "runtime_carrier": "base_intent_handler",
    }

class BaseIntentHandler:
    SOURCE_KIND = SOURCE_KIND
    SOURCE_AUTHORITIES = SOURCE_AUTHORITIES
    NO_BUSINESS_FACT_AUTHORITY = NO_BUSINESS_FACT_AUTHORITY

    @classmethod
    def source_authority_contract(cls) -> Dict[str, Any]:
        declared = getattr(cls, "SOURCE_AUTHORITY", {})
        contract = dict(declared) if isinstance(declared, dict) else {}
        contract.update({
            "kind": contract.get("kind", cls.SOURCE_KIND),
            "authorities": contract.get("authorities", list(cls.SOURCE_AUTHORITIES)),
            "no_business_fact_authority": bool(cls.NO_BUSINESS_FACT_AUTHORITY),
            "runtime_carrier": "base_intent_handler",
        })
        if getattr(cls, "EXECUTION_FAMILY", "") == "projection_read":
            contract.setdefault("projection_only", True)
        return contract

    """
    统一的意图处理基类
    - 通过 __init__ 注入 env/su_env/request/context/payload
    - run() 统一把 payload/ctx 传给 handle()
    - 子类只需要实现 handle(self, payload=None, ctx=None)
    """

    # 元信息（子类可覆盖）
    INTENT_TYPE: str = "base.intent"
    DESCRIPTION: str = ""
    VERSION: str = "1.0.0"
    ETAG_ENABLED: bool = False
    ALIASES = []              # 兼容别名
    REQUIRED_GROUPS = []      # 权限（可选）
    # Configuration administrators keep configuration duty only. Known
    # configuration intents opt in centrally; a handler may opt in explicitly,
    # while generic business commands remain group-checked.
    TENANT_CONFIG_ADMIN_ALLOWED = False
    # Machine callers are denied unless a concrete handler explicitly opts in.
    # Supported values are read, write, dynamic and deny. Dynamic handlers must
    # implement machine_access_for(params) from their own authoritative operation
    # contract; the central scope gate never guesses from intent names.
    MACHINE_ACCESS = "deny"
    # Mutation handlers cannot obtain a superuser environment. The one explicit
    # contract below exposes a read-only metadata projection for execute_button;
    # the ordinary su_env property remains unavailable to every mutation-capable handler.
    READ_ONLY_METADATA_ENV_ALLOWED = False

    @classmethod
    def execution_contract(cls) -> Dict[str, Any]:
        return handler_execution_contract(cls)

    @classmethod
    def execution_family(cls) -> str:
        return str(cls.execution_contract()["family"])

    @classmethod
    def machine_access_for(cls, params=None) -> str:
        return str(getattr(cls, "MACHINE_ACCESS", "deny") or "deny").strip().lower()

    def __init__(
        self,
        env,
        su_env=None,
        request=None,
        context: Optional[Dict[str, Any]] = None,
        payload: Optional[Dict[str, Any]] = None,
    ):
        # ---- 必要上下文（缺 env 直接报错，早失败）----
        if env is None:
            raise RuntimeError(f"{self.__class__.__name__} requires a valid env")

        self.env = env
        # 显式构造超级环境（不要调用 env.sudo()）。Property access below
        # enforces the execution-family boundary; mutation handlers cannot use it.
        self._su_env = su_env or api.Environment(env.cr, SUPERUSER_ID, dict(env.context or {}))
        self.request = request
        self.context = (env.context or {}).copy()
        if context:
            self.context.update(context)

        
               # 让 handler 既能用 self.payload 也能用 self.params（兼容旧代码）
        self.payload = payload or {}
        if isinstance(self.payload, dict) and "params" in self.payload:
            self.params = self.payload.get("params") or {}
        else:
            self.params = self.payload or {}
        # 路径参数（增强路由可用）
        if isinstance(self.context, dict) and "path_params" in self.context:
            self.path_params = self.context.get("path_params") or {}
        else:
            self.path_params = {}

    @property
    def su_env(self):
        if self.execution_contract()["mutation_capable"]:
            raise AccessError("SUPERUSER_ENV_NOT_AUTHORIZED_FOR_MUTATION")
        return self._su_env

    @su_env.setter
    def su_env(self, value):
        if self.execution_contract()["mutation_capable"]:
            raise AccessError("SUPERUSER_ENV_NOT_AUTHORIZED_FOR_MUTATION")
        self._su_env = value

    @property
    def metadata_env(self):
        if not bool(self.READ_ONLY_METADATA_ENV_ALLOWED):
            raise AccessError("READ_ONLY_METADATA_ENV_NOT_DECLARED")
        return self._su_env
    # ---- 权限校验（按需覆盖/增强）----
    def _check_permissions(self):
        # Handler-specific checks only; REQUIRED_GROUPS belongs to run().
        return True

    def is_write(self) -> bool:
        return is_write_intent(self.INTENT_TYPE, self.params, handler_cls=type(self))

    def enforce_required_groups(self):
        return authorize_handler(self.env, type(self), require_declaration=self.is_write())

    def execute_intent(self, intent, *, payload=None, context=None):
        """Compose through the installed registry with this actor and transaction."""
        from .intent_router import execute_nested_intent
        return execute_nested_intent(self, intent, payload=payload, context=context)

    # ---- 统一执行入口 ----
    def run(self, payload: Optional[Dict[str, Any]] = None, ctx: Optional[Dict[str, Any]] = None):
        """
        统一执行入口（向下兼容）：
        - 支持新签名：handle(self, payload=None, ctx=None)
        - 也兼容旧签名：handle(self)、handle(self, params, context)、handle(self, p, ctx) 等
        """
        if not hasattr(self, "handle"):
            raise NotImplementedError(f"{self.__class__.__name__} must implement handle(...)")

        # 覆盖/同步 payload 与 params
        if payload is not None:
            self.payload = payload
            if isinstance(payload, dict) and "params" in payload:
                self.params = payload.get("params") or {}
            else:
                self.params = payload or {}

        # Payload identity is a claim, never execution authority. The selected
        # class owns the operation; declared aliases normalize to that identity.
        claimed_intent = self.payload.get("intent") if isinstance(self.payload, dict) else None
        if claimed_intent and claimed_intent not in (self.INTENT_TYPE, *self.ALIASES):
            return {"ok": False, "error": {
                "code": "INTENT_IDENTITY_MISMATCH",
                "message": "Payload intent does not match the selected handler",
            }}
        if isinstance(self.payload, dict):
            self.payload = dict(self.payload, intent=self.INTENT_TYPE)
        try:
            policy_for_handler(type(self), self.params)
        except ExecutionPolicyParameterError as exc:
            return {"ok": False, "code": exc.http_status,
                    "error": {"code": exc.code, "message": str(exc)}}
        payload_context = self.payload.get("context") if isinstance(self.payload, dict) else None
        for preview_context in (self.context, ctx, payload_context):
            denied = preview_write_error(
                self.INTENT_TYPE, self.params, preview_context,
                handler_cls=type(self))
            if denied:
                return denied
        execution_contract = self.execution_contract()
        # Single intent-group gate for both routed and direct execution.
        # Re-evaluate every execution; payload/context cannot supply a decision.
        self.enforce_required_groups()
        self._check_permissions()

        # ---- 智能适配调用 ----
        try:
            sig = inspect.signature(self.handle)
        except (TypeError, ValueError):
            # 极端情况下拿不到签名，退化为最常见的两种尝试
            try:
                return self.handle(self.params, ctx)
            except TypeError:
                return self.handle()

        # 统一映射表（命名别名全部支持）
        mapped_payload = self.payload
        mapped_params  = self.params
        mapped_ctx     = ctx or self.context
        mapping = {
            "payload": mapped_payload,
            "p": mapped_payload,                 # 某些老代码用 p 表示 payload
            "params": mapped_params,             # 老代码常用
            "ctx": mapped_ctx,
            "context": mapped_ctx,
            "env": self.env,
            "request": self.request,
        }
        parameter_names = {
            param.name for param in sig.parameters.values()
            if param.name != "self"
        }
        accepts_kwargs = any(
            param.kind == inspect.Parameter.VAR_KEYWORD
            for param in sig.parameters.values()
        )
        mutation_capable = bool(execution_contract.get("mutation_capable"))
        if "su_env" in parameter_names and mutation_capable:
            raise AccessError("SUPERUSER_ENV_NOT_AUTHORIZED_FOR_MUTATION")
        if "su_env" in parameter_names or (accepts_kwargs and not mutation_capable):
            mapping["su_env"] = self.su_env
        if (
            "metadata_env" in parameter_names or accepts_kwargs
        ) and bool(getattr(self, "READ_ONLY_METADATA_ENV_ALLOWED", False)):
            mapping["metadata_env"] = self.metadata_env

        # 仅传入对方签名里声明的参数；若 handler 接收 **kwargs，则显式提供完整运行上下文。
        kwargs = {}
        for param in sig.parameters.values():
            if param.name == "self":
                continue
            if param.kind == inspect.Parameter.VAR_KEYWORD:
                kwargs.update(mapping)
                continue
            if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.VAR_POSITIONAL):
                continue
            if param.name in mapping:
                kwargs[param.name] = mapping[param.name]

        return self.handle(**kwargs)

    # ---- 轻量工具方法（供测试/增强 handler 使用）----
    def err(self, code: int, message: str):
        return {"ok": False, "error": {"code": code, "message": message}, "code": code}

    def get_str(self, key: str, default: Optional[str] = None) -> Optional[str]:
        val = self.params.get(key) if isinstance(self.params, dict) else None
        if val is None:
            return default
        return str(val)

    def get_int(self, key: str, default: int = 0) -> int:
        val = self.params.get(key) if isinstance(self.params, dict) else None
        try:
            return int(val)
        except Exception:
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        val = self.params.get(key) if isinstance(self.params, dict) else None
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        if isinstance(val, str):
            return val.strip().lower() in ("1", "true", "yes", "y", "on")
        return default

    def get_enum(self, key: str, allowed: list, default: Optional[str] = None) -> Optional[str]:
        val = self.get_str(key, default)
        if val in allowed:
            return val
        return default

    def get_path_param(self, name: str, default: Any = None) -> Any:
        if isinstance(self.path_params, dict) and name in self.path_params:
            return self.path_params.get(name, default)
        if isinstance(self.context, dict):
            ctx_pp = self.context.get("path_params")
            if isinstance(ctx_pp, dict) and name in ctx_pp:
                return ctx_pp.get(name, default)
        if isinstance(self.params, dict) and name in self.params:
            return self.params.get(name, default)
        return default
