# -*- coding: utf-8 -*-
import logging
import time
from dataclasses import replace
from typing import Dict, Any

from odoo import SUPERUSER_ID, api
from odoo.http import request
from odoo.modules.registry import Registry
from ..core.base_handler import BaseIntentHandler
from ..security.auth import authenticate_user, generate_token, get_token_exp_seconds, get_user_from_token
from ..security.namespace_errors import NamespaceError, NamespaceRequired
from ..core.handler_registry import HANDLER_REGISTRY  # platform aliases
from ..core.extension_loader import handlers_for_env

_logger = logging.getLogger(__name__)

DATABASE_HINT_HEADERS = (
    "X-Odoo-Database",
    "X-Odoo-DB",
    "X-DB",
    "X-Odoo-DB-Locked",
)


def _request_database_hint_headers() -> list[str]:
    """Client database hint headers present on the current request.

    The entry refuses these before proxying.  Checking here as well keeps a
    direct loopback call from turning a hint into an authentication input, and
    an unavailable test stub simply reports no hint instead of raising.
    """

    try:
        headers = request.httprequest.headers
    except Exception as exc:
        _logger.warning("[login] intent catalog unavailable: %s", exc)
        return []
    names = []
    for name in DATABASE_HINT_HEADERS:
        try:
            value = headers.get(name)
        except Exception:
            value = None
        if str(value or "").strip():
            names.append(name)
    return names


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        return text in {"1", "true", "yes", "y", "on", "debug"}
    return False


def _resolve_contract_mode(params: Dict[str, Any]) -> str:
    raw = str(params.get("contract_mode") or "").strip().lower()
    if raw in {"default", "compat", "debug"}:
        return raw
    if _to_bool(params.get("debug")):
        return "debug"
    # New contract is the default surface.
    return "default"


def _resolve_compat_enabled(env, params: Dict[str, Any]) -> bool:
    if "compat_enabled" in params:
        return _to_bool(params.get("compat_enabled"))
    try:
        raw = env["ir.config_parameter"].sudo().get_param("smart_core.login.compat_enabled", "1")
    except Exception:
        raw = "1"
    return _to_bool(raw)


def _user_groups_xmlids(user) -> list[str]:
    """把用户所属组转成外部ID列表（module.xmlid），无外部ID的过滤掉。"""
    try:
        mapping = user.groups_id.get_external_id() or {}
        return [mapping[g.id] for g in user.groups_id if mapping.get(g.id)]
    except Exception:
        return []


def _company_ids(user) -> Dict[str, Any]:
    """提取公司信息，尽量不触发额外查询。"""
    try:
        allowed = user._sc_authorized_company_ids()
        current_company = user.company_id
        current = current_company.id if current_company else None
        current_name = (current_company.name or "").strip() if current_company else ""
        return {
            "company_id": current,
            "company_name": current_name,
            "company": {
                "id": current,
                "name": current_name,
                "display_name": current_name,
            } if current else None,
            "allowed_company_ids": allowed,
        }
    except Exception:
        return {"company_id": None, "company_name": "", "company": None, "allowed_company_ids": []}


def _load_user_profile(db_name: str, user_id: int) -> Dict[str, Any]:
    """Read user profile from the authenticated DB to avoid cross-db env drift."""
    registry = Registry(db_name)
    with registry.cursor() as cr:
        env = api.Environment(cr, SUPERUSER_ID, {})
        user = env["res.users"].sudo().browse(int(user_id))
        if not user.exists():
            raise RuntimeError(f"user not found in db={db_name}: {user_id}")
        return {
            "id": user.id,
            "name": user.name,
            "login": user.login,
            "groups": _user_groups_xmlids(user),
            "lang": user.lang,
            "tz": user.tz or "Asia/Shanghai",
            **_company_ids(user),
            "token_version": int(getattr(user, "token_version", 0) or 0),
        }


def _is_internal_user(profile: Dict[str, Any]) -> bool:
    groups = set(profile.get("groups") or [])
    return "base.group_user" in groups


def _resolve_requested_company_id(raw_value, allowed_company_ids):
    if raw_value in (None, False, ""):
        return None, None
    try:
        company_id = int(raw_value)
    except Exception:
        return None, (400, "company_id 无效")
    if company_id <= 0:
        return None, (400, "company_id 无效")
    if company_id not in (allowed_company_ids or []):
        return None, (403, "公司不在当前用户允许范围内")
    return company_id, None


def _current_db_name(env) -> str:
    try:
        return str(env.cr.dbname or "").strip()
    except Exception:
        return ""


def _config_param(env, key: str, default: str = "") -> str:
    try:
        return str(env["ir.config_parameter"].sudo().get_param(key, default) or "").strip()
    except Exception:
        return default


def _route_record_for_login(env, login: str):
    try:
        route = env["sc.login.route"].sudo().search([("login", "=", login), ("active", "=", True)], limit=1)
        return route.to_runtime_dict(current_db=_current_db_name(env)) if route else None
    except Exception:
        return None


def _route_payload_from_db(db_name: str, login: str) -> dict[str, Any] | None:
    if not db_name:
        return None
    try:
        registry = Registry(db_name)
        with registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            route = env["sc.login.route"].sudo().search([("login", "=", login), ("active", "=", True)], limit=1)
            return route.to_runtime_dict(current_db=db_name) if route else None
    except Exception:
        return None


def _resolve_login_route(env, *, login: str, namespace) -> dict[str, Any]:
    """Resolve the login entry from the entry namespace (batch C).

    There is no explicit ``db`` request path and no default-tenant fallback:
    the entry decides the namespace and the namespace binds the database.
    """

    if namespace is None:
        raise NamespaceRequired("no namespace was resolved for this entry")
    audience = str(getattr(namespace, "audience", "") or "")
    return {
        "contract_version": "1.1.0",
        "mode": "namespace",
        "resolved": True,
        "target_db": str(getattr(namespace, "database_name", "") or ""),
        "entry_kind": "platform_admin" if audience == "platform-admin" else "tenant",
        "product_key": "",
        "label": "",
        "source": "entry_namespace",
        "db_authority": "entry_namespace",
        "namespace_id": str(getattr(namespace, "namespace_id", "") or ""),
        "identity_audience": audience,
        "login": str(login or ""),
    }


def _entry_headers() -> dict:
    from odoo.http import request

    httprequest = getattr(request, "httprequest", None)
    return dict(getattr(httprequest, "headers", None) or {})


def _resolve_request_namespace(env):
    from ..security.namespace_resolver import resolve_entry

    return resolve_entry(env, _entry_headers())


class LoginHandler(BaseIntentHandler):
    """
    用户登录处理器
    - INTENT_TYPE 保持 'login' 兼容；若你的前端已统一用 'auth.login'，可改为 'auth.login'
    - 登录为写语义，不参与 ETag/304
    """
    EXECUTION_POLICIES = ('read_subject_mutation',)
    # Credential verification remains mandatory for every native user type.
    REQUIRED_GROUPS = ['base.group_public', 'base.group_portal', 'base.group_user']
    EXECUTION_FAMILY = "authentication"
    INTENT_TYPE  = "login"   # 兼容历史；亦可注册别名见文末
    ALIASES = ["auth.login"]
    DESCRIPTION  = "用户登录处理器"
    VERSION      = "2.2.0"
    ETAG_ENABLED = False
    SOURCE_KIND = "odoo_auth_session_proxy"
    SOURCE_AUTHORITIES = ("res.users", "res.groups", "res.company")
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls):
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "write_proxy": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def handle(self):
        # 1) 取参（支持 db / database / company_id 可选）
        params: Dict[str, Any] = self.params or {}
        credential = params.get("credential")
        explicit_credential = credential is not None
        if explicit_credential and not isinstance(credential, dict):
            return self.err(400, "credential 无效")
        credential = credential if isinstance(credential, dict) else {}
        if explicit_credential and credential.get("type") != "password":
            return self.err(400, "交互登录仅接受 credential.type=password")
        credential_login = credential.get("login") if explicit_credential else None
        credential_secret = credential.get("secret") if explicit_credential else None
        effective_params = {
            **params,
            "login": credential_login if credential_login is not None else params.get("login"),
            "password": credential_secret if explicit_credential else params.get("password"),
        }
        login, login_error = self._text_param(effective_params, "login")
        if login_error:
            return login_error
        password, password_error = self._text_param(effective_params, "password")
        if password_error:
            return password_error
        # Batch C: a client database hint is a conflict, not a routing input.
        if "db" in params or "database" in params or _request_database_hint_headers():
            return self.err(409, "NS_DATABASE_HINT_CONFLICT database hints are not accepted")
        want_company_id = params.get("company_id")
        contract_mode = _resolve_contract_mode(params)
        compat_requested = contract_mode == "compat"
        compat_enabled = _resolve_compat_enabled(self.env, params)
        if compat_requested and not compat_enabled:
            contract_mode = "default"

        if not login or not password:
            return self.err(400, "缺少登录信息")

        try:
            namespace = _resolve_request_namespace(self.env)
        except NamespaceError as exc:
            return self.err(exc.http_status, "%s %s" % (exc.code, exc.message))
        route_contract = _resolve_login_route(self.env, login=login, namespace=namespace)
        target_db = (route_contract.get("target_db") or "").strip()

        # 2) 鉴权（自定义逻辑，建议内部做 active 检查 / 锁定策略 / 审计）
        try:
            # authenticate_user 可自行支持 db 选择（若你有多库登录）
            user_dict = authenticate_user(login, password, db=target_db)
        except Exception as e:
            # 避免回显敏感信息
            _logger.info("Login failed for %s: %s", login, e)
            return self.err(401, "用户名或密码错误")

        user_id = int(user_dict["id"])
        auth_db = (user_dict.get("db") or target_db or "").strip()
        if not auth_db:
            return self.err(400, "缺少数据库参数")
        try:
            profile = _load_user_profile(auth_db, user_id)
        except Exception as e:
            _logger.info("Login profile load failed for %s on %s: %s", login, auth_db, e)
            return self.err(401, "用户名或密码错误")

        want_company_id, company_error = _resolve_requested_company_id(want_company_id, profile.get("allowed_company_ids") or [])
        if company_error:
            status_code, message = company_error
            return self.err(status_code, message)

        # 4) Sign the explicit password/human principal. Credential type is
        # never inferred from the secret value and API keys cannot enter here.
        principal = user_dict.get("principal")
        if principal is None:
            return self.err(401, "用户名或密码错误")
        if want_company_id:
            principal = replace(principal, company_id=int(want_company_id))
        token = generate_token(principal=principal)
        token_type = "Bearer"
        expires_at = int(time.time()) + get_token_exp_seconds()

        user_data = {
            "id": profile["id"],
            "name": profile["name"],
            "login": profile["login"],
            "lang": profile["lang"],
            "tz": profile["tz"],
            "company_id": want_company_id or profile["company_id"],
            "company_name": profile.get("company_name") or "",
            "company": profile.get("company"),
            "allowed_company_ids": profile["allowed_company_ids"],
        }

        can_switch_company = len(profile.get("allowed_company_ids") or []) > 1
        is_internal_user = _is_internal_user(profile)
        role_code = "internal_user" if is_internal_user else "external_user"

        data = {
            "session": {
                "token": token,
                "token_type": token_type,
                "expires_at": expires_at,
                "db": auth_db,
                "entry_kind": route_contract.get("entry_kind") or "",
            },
            "user": user_data,
            "entitlement": {
                "role_code": role_code,
                "is_internal_user": is_internal_user,
                "can_switch_company": can_switch_company,
            },
            "principal": {
                "type": principal.principal_type,
                "auth_method": principal.auth_method,
                "credential_id": principal.credential_id,
                "scope": list(principal.scopes),
                "company_id": principal.company_id,
                "allowed_company_ids": list(principal.allowed_company_ids),
                "role_xmlids": list(principal.role_xmlids),
            },
            "bootstrap": {
                "next_intent": "system.init",
                "mode": "full",
                "allowed_exception_intents": ["session.bootstrap", "scene.health"],
            },
            "contract": {
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "response_mode": contract_mode,
                "mode": contract_mode,
                "compat_requested": compat_requested,
                "compat_enabled": compat_enabled,
                "compat_deprecated": True,
                "compat_sunset_phase": "next_iteration",
                # Batch B: the login entry is either resolved against a
                # declared route, or explicitly unresolved.  It is never
                # silently promoted to platform_admin.
                "entry_resolution": "resolved" if route_contract.get("resolved") else "unresolved",
                "explicit_db_deprecated": False,
                "namespace_id": route_contract.get("namespace_id") or "",
                "credential_input": "explicit" if explicit_credential else "legacy_password_params",
            },
            "login_route": {
                **route_contract,
                "target_db": auth_db,
            },
        }

        if compat_requested and not compat_enabled:
            data["contract"]["deprecation_notice"] = "compat_mode_disabled_fallback_to_default"
        elif compat_requested:
            data["contract"]["deprecation_notice"] = "compat_mode_deprecated_use_default"

        if contract_mode in {"compat", "debug"}:
            data.update({
                "token": token,
                "token_type": token_type,
                "expires_at": expires_at,
            })

        if contract_mode == "debug":
            data["debug"] = {
                "groups": profile["groups"],
                "intents": _list_available_intents(self.env),
            }
        return data, {
            "source_kind": self.SOURCE_KIND,
            "source_authorities": list(self.SOURCE_AUTHORITIES),
            "source_authority": self.source_authority_contract(),
        }

    def _text_param(self, params: Dict[str, Any], key: str, *, allow_empty: bool = False):
        raw = params.get(key)
        if raw is None or raw == "":
            return "", None
        if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
            return "", self.err(400, f"{key} 无效")
        text = str(raw).strip()
        if not text and not allow_empty:
            return "", None
        return text, None


class LogoutHandler(BaseIntentHandler):
    """
    注销处理器
    - 递增服务端令牌版本，使既有 JWT 失效
    - 若同域下曾登录过 /web，这里顺手清 Odoo session
    """
    EXECUTION_POLICIES = ('read_subject_mutation',)
    REQUIRED_GROUPS = ['base.group_portal', 'base.group_user']
    EXECUTION_FAMILY = "authentication"
    INTENT_TYPE  = "auth.logout"
    DESCRIPTION  = "用户登出处理器（幂等）"
    VERSION      = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_KIND = "odoo_auth_session_proxy"
    SOURCE_AUTHORITIES = ("res.users",)
    NO_BUSINESS_FACT_AUTHORITY = True

    @classmethod
    def source_authority_contract(cls):
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "write_proxy": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": cls.INTENT_TYPE,
        }

    def handle(self):
        try:
            # 有 Cookie session 时清掉（即使你前端不用 Cookie，也可防误带）
            if getattr(request, "session", None):
                request.session.logout()
        except Exception as e:
            _logger.debug("auth.logout: session.logout ignored: %s", e)

        # 撤销当前 token（若存在且有效）
        try:
            user = get_user_from_token()
            if user and user.exists():
                user._sc_bump_token_epoch()
        except Exception:
            # 无 token 或 token 已无效时保持幂等
            pass

        # 如需“拉黑 token”（有 jti/redis 黑名单机制），可在此记录
        return {"message": "logged out"}, {
            "source_kind": self.SOURCE_KIND,
            "source_authorities": list(self.SOURCE_AUTHORITIES),
            "source_authority": self.source_authority_contract(),
        }


def _list_available_intents(env=None) -> list[Dict[str, str]]:
    """从当前 Registry 的扩展运行时导出意图清单。"""
    out = []
    try:
        handlers = handlers_for_env(env) if env is not None else HANDLER_REGISTRY
        for name in sorted((handlers or {}).keys()):
            handler_cls = (handlers or {})[name]
            desc = getattr(handler_cls, "DESCRIPTION", None) or getattr(handler_cls, "__doc__", "") or ""
            out.append({"name": name, "description": desc})
    except Exception:
        return []
    return out


# Handler discovery may import this module while handler_registry itself is
# still being initialized. Register the primary identities explicitly so they
# do not depend on whether the package scanner resumes after these classes are
# defined.
try:
    HANDLER_REGISTRY.setdefault(LoginHandler.INTENT_TYPE, LoginHandler)
    HANDLER_REGISTRY.setdefault(LogoutHandler.INTENT_TYPE, LogoutHandler)
    HANDLER_REGISTRY.setdefault("auth.login", LoginHandler)
except Exception:
    pass
