# -*- coding: utf-8 -*-
# smart_core/app_config_engine/services/assemblers/page_assembler.py
# 【职责】页面契约装配：
#   - 聚合：fields/views/search/permissions/actions/reports/workflow/validator
#   - with_data=True 时返回首屏数据（严格遵循 views.tree.columns 顺序）
#   - ★ 集成 P0 修复：从原始 <tree> 严格提取 columns，禁用“脏覆盖”，保证可渲染与顺序稳定
import json
import logging
import re
import time
from copy import deepcopy
from odoo.addons.smart_core.core.form_configuration_compiler import FormConfigurationError, NativeCapabilityGap
from odoo.addons.smart_core.core.native_subview_descriptors import DeferredNativeContext, owner_field_nodes, project_embedded_descriptors
from odoo.addons.smart_core.core.native_action_view_set import (
    ACTION_VIEW_RENDERER_CAPABILITIES,
    canonical_view_type,
    has_authorized_action_view_override,
    resolve_requested_action_view,
)
from odoo.addons.smart_core.core.native_action_search_view import (
    ACTION_SEARCH_VIEW_AUTHORITY,
    MODEL_SEARCH_VIEW_AUTHORITY,
    build_search_native_identity,
)
from odoo.addons.smart_core.core.native_view_occurrence import build_native_view_identity
from odoo import _
from odoo.exceptions import AccessError
from odoo.http import request
from odoo.addons.smart_core.utils.delete_policy import resolve_unlink_policy
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
from odoo.addons.smart_core.utils.contract_governance_field_semantics import project_declared_field_temporal
from odoo.addons.smart_core.core.unified_page_contract_v2_modifier_dependencies import collect_modifier_dependency_fields
from odoo.addons.smart_core.utils.backend_contract_boundaries import (
    BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_ADD_CUSTOM_FIELD,
    BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_CONFIGURATION,
    BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_ORDER_SAVE,
    BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_SETTINGS,
    BUSINESS_CONFIG_AUTHORITIES,
    BUSINESS_CONFIG_INTENTS,
    BUSINESS_CONFIG_MODES,
    BUSINESS_CONFIG_OWNER_LAYER,
    FORM_FIELD_CONFIG_INTENTS,
    business_category_policy_authority,
    is_business_config_runtime_model,
    is_product_definition_model,
)

_RELATION_SEARCH_DIALOG_HOT_CACHE = {}
_RELATION_SEARCH_DIALOG_HOT_CACHE_MAX = 256

# P0 声明：主从关系（one2many/many2many 明细集合）每页展示的记录数。
# 此前由前端在 X2ManyRelationRenderer 里硬编码为 20，等于前端替声明层
# 决定了「实际可见记录集合」这一业务事实。声明层在此给出该事实，前端只
# 原样消费（缺失或非法即 ContractGapError 停机），不得再自造第二套参数来源。
RELATION_ENTRY_PAGE_SIZE = 20


def _static_modifier_is_true(value):
    if value is True:
        return True
    if isinstance(value, str):
        token = value.strip().lower()
        if token in {"1", "true"}:
            return True
        if token.startswith("{"):
            try:
                value = json.loads(token)
            except (TypeError, ValueError):
                return False
    if isinstance(value, dict):
        return value.get("kind") == "static" and value.get("value") is True
    return False


# P0 声明：关系目标的需求阶段。四类消费必须分开声明、分开物化，不得再由
# 「源模型存在关系字段」统一触发完整搜索弹窗装配。
#   permission     关系目标的 ACL / 记录规则 / 删除策略 / 写权限事实（导航与
#                  权限消费；总是需要，不随视图可见性变化）
#   navigation     声明的打开入口（action/menu/create_mode/can_open）
#   hierarchy_fact 层级策略事实（弹窗 read_fields 与 order）
#   search_dialog  搜索弹窗展示内容（columns/search/governance），只服务
#                  在已解析原生视图或显式声明里被渲染出来的关系字段
RELATION_DEMAND_STAGES = ("permission", "navigation", "hierarchy_fact", "search_dialog")
from ...utils.misc import safe_eval
from ...utils.view_utils import normalize_cols_safely

_logger = logging.getLogger(__name__)


def _relation_action_is_record_open_form(action) -> bool:
    """A declared web-surface action is a configuration workspace, not a
    record-open form; it must never hijack a relation field's record
    navigation."""
    return "sc_web_surface" not in str(getattr(action, "context", "") or "")


class PageAssembler:
    SOURCE_KIND = "app_config_page_contract_projection"
    SOURCE_AUTHORITIES = (
        "app.model.config",
        "app.view.config",
        "app.search.config",
        "app.permission.config",
        "app.action.config",
        "app.report.config",
        "app.workflow.config",
        "app.validator.config",
        "odoo.orm",
    )
    NO_BUSINESS_FACT_AUTHORITY = True

    _ENTRY_CAPABILITY_KEYS = {
        "read": (("read",), ("no_read",)),
        "write": (("edit", "write"), ("no_edit", "no_write")),
        "create": (("create",), ("no_create",)),
        "unlink": (("delete", "unlink"), ("no_delete", "no_unlink")),
        "duplicate": (("duplicate",), ("no_duplicate",)),
    }

    @staticmethod
    def _context_flag(value, fallback=False):
        if isinstance(value, bool):
            return value
        if value is None:
            return fallback
        token = str(value).strip().lower()
        if token in {"1", "true", "yes", "y", "on"}:
            return True
        if token in {"0", "false", "no", "n", "off"}:
            return False
        return fallback

    @classmethod
    def _entry_context_allows(cls, context, positive_keys, negative_keys):
        context = context if isinstance(context, dict) else {}
        if any(cls._context_flag(context.get(key), False) for key in negative_keys if key in context):
            return False
        if any(not cls._context_flag(context.get(key), True) for key in positive_keys if key in context):
            return False
        return True

    @classmethod
    def _merge_entry_context(cls, action_context, request_context):
        action_context = dict(action_context or {})
        request_context = dict(request_context or {})
        merged = dict(action_context)
        merged.update(request_context)
        for _operation, (positive_keys, negative_keys) in cls._ENTRY_CAPABILITY_KEYS.items():
            allowed = cls._entry_context_allows(action_context, positive_keys, negative_keys)
            allowed = allowed and cls._entry_context_allows(request_context, positive_keys, negative_keys)
            if allowed:
                continue
            for key in positive_keys:
                merged[key] = False
            for key in negative_keys:
                merged[key] = True
        return merged

    @staticmethod
    def _record_rule_rights(env, model_name, record_id):
        rights = {"read": True, "write": False, "create": True, "unlink": False, "duplicate": False}
        if not record_id or int(record_id or 0) <= 0:
            return rights
        record = env[model_name].browse(int(record_id)).exists()
        if not record:
            return rights
        for operation in ("read", "write", "unlink"):
            try:
                record.check_access_rule(operation)
                rights[operation] = True
            except AccessError:
                rights[operation] = False
        rights["duplicate"] = rights["read"]
        return rights

    # A denied record operation must name the layer that denied it.  A bare
    # boolean forces the terminal to explain a disabled control out of nothing,
    # which is how a terminal ends up inventing a business reason.  These codes
    # are facts the producer observed, never a parsed exception message.
    _RECORD_DENIAL_MODEL_ACCESS = "MODEL_ACCESS_DENIED"
    _RECORD_DENIAL_RECORD_RULE = "RECORD_RULE_DENIED"
    _RECORD_DENIAL_RECORD_MISSING = "RECORD_NOT_FOUND"
    _RECORD_DENIAL_AUTHORITY_UNRESOLVED = "RECORD_AUTHORITY_UNRESOLVED"

    @staticmethod
    def _model_access_allows(env, model_name, operation):
        try:
            return bool(env[model_name].check_access_rights(operation, raise_exception=False))
        except Exception:
            return False

    @staticmethod
    def _record_rule_allows(env, model_name, record_id, operation):
        """Ask Odoo's own record-rule filter, never the error message text."""
        try:
            return bool(env[model_name].browse(int(record_id))._filter_access_rules(operation))
        except Exception:
            return False

    @classmethod
    def _record_rule_denied_reasons(cls, env, model_name, record_id, rights):
        """Name the authoritative layer observed for every denied operation."""
        reasons = {}
        try:
            resolved_record_id = int(record_id or 0)
        except (TypeError, ValueError):
            return reasons
        if resolved_record_id <= 0 or not rights:
            return reasons
        denied = [op for op in ("read", "write", "unlink") if rights.get(op) is False]
        if rights.get("duplicate") is False and "duplicate" not in denied:
            denied.append("duplicate")
        if not denied:
            return reasons
        try:
            record_exists = bool(env[model_name].browse(resolved_record_id).exists())
        except Exception:
            record_exists = False
        if not record_exists:
            return {operation: cls._RECORD_DENIAL_RECORD_MISSING for operation in denied}
        for operation in denied:
            if operation == "duplicate":
                # Duplicate is read + create; name the layer this record shows.
                if not cls._model_access_allows(env, model_name, "create") or not cls._model_access_allows(
                    env, model_name, "read"
                ):
                    reasons[operation] = cls._RECORD_DENIAL_MODEL_ACCESS
                elif rights.get("read") is False:
                    reasons[operation] = reasons.get("read") or cls._RECORD_DENIAL_RECORD_RULE
                else:
                    reasons[operation] = cls._RECORD_DENIAL_AUTHORITY_UNRESOLVED
                continue
            if not cls._model_access_allows(env, model_name, operation):
                reasons[operation] = cls._RECORD_DENIAL_MODEL_ACCESS
            elif not cls._record_rule_allows(env, model_name, resolved_record_id, operation):
                reasons[operation] = cls._RECORD_DENIAL_RECORD_RULE
            else:
                reasons[operation] = cls._RECORD_DENIAL_AUTHORITY_UNRESOLVED
        return reasons

    @classmethod
    def _record_capability_block(cls, env, model_name, record_id):
        """Record-scoped capability plus the layer that denied each denial."""
        rights = cls._record_rule_rights(env, model_name, record_id)
        return {
            "rights": rights,
            "record_id": record_id,
            "denied_reason": cls._record_rule_denied_reasons(env, model_name, record_id, rights),
        }

    @classmethod
    def source_authority_contract(cls):
        return {
            "kind": cls.SOURCE_KIND,
            "authorities": list(cls.SOURCE_AUTHORITIES),
            "projection_only": True,
            "rebuildable": True,
            "no_business_fact_authority": cls.NO_BUSINESS_FACT_AUTHORITY,
            "runtime_carrier": "app_config_engine.page_assembler",
        }

    _SYSTEM_RELATION_DEGRADE_MODELS = {
        "ir.ui.view",
        "ir.model",
        "ir.model.fields",
        "ir.model.access",
        "ir.rule",
        "ir.actions.actions",
        "ir.actions.act_window",
        "ir.ui.menu",
        "ir.config_parameter",
        "res.users",
        "res.groups",
    }

    def __init__(self, env, su_env=None, *, include_relation_search_dialogs=True):
        """
        env:  运行态环境（必须带当前用户，用于 ORM 自动应用记录规则、用户筛选等）
        su_env: 提权环境（默认 env.sudo()），用于收集模型/视图/权限等“元数据”，避免被权限阻塞
        """
        self.include_relation_search_dialogs = include_relation_search_dialogs
        self.env = env
        # 旧：self.su_env = su_env or env.sudo()  # 会报错：Environment 没有 sudo()
        # 新：优先使用传入的 su_env；否则用 request.env.sudo()；再不行用任意模型 sudo 后取其 env
        if su_env is not None:
            self.su_env = su_env
        else:
            try:
                self.su_env = request.env.sudo()
            except Exception:
                self.su_env = env['ir.model'].sudo().env
    @staticmethod
    def normalize_view_types(vt):
        """字符串/数组 → 统一成 ['tree','form'] 形式"""
        if not vt:
            return ['tree', 'form']
        if isinstance(vt, str):
            return [x.strip() for x in vt.split(',') if x.strip()]
        if isinstance(vt, (list, tuple)):
            return [str(x).strip() for x in vt if str(x).strip()]
        return ['tree', 'form']

    @staticmethod
    def _normalize_action_domain(action, eval_context=None):
        if not isinstance(action, dict):
            return [], ""
        raw = action.get("domain")
        if raw in (None, False, ""):
            return [], ""
        raw_text = raw if isinstance(raw, str) else ""
        parsed = safe_eval(raw, eval_context or {}) if isinstance(raw, str) else raw
        if isinstance(parsed, tuple):
            parsed = list(parsed)
        if not isinstance(parsed, list):
            return [], raw_text
        return parsed, raw_text

    @staticmethod
    def _normalize_action_context(action, eval_context=None):
        if not isinstance(action, dict):
            return {}, ""
        raw = action.get("context")
        if raw in (None, False, ""):
            return {}, ""
        raw_text = raw if isinstance(raw, str) else ""
        parsed = safe_eval(raw, eval_context or {}) if isinstance(raw, str) else raw
        if not isinstance(parsed, dict):
            return {}, raw_text
        return parsed, raw_text

    @staticmethod
    def _normalize_business_category_codes(value):
        if value in (None, False, ""):
            return []
        raw_items = value if isinstance(value, (list, tuple, set)) else [value]
        codes = []
        seen = set()
        for item in raw_items:
            code = str(item or "").strip()
            if not code or code in seen:
                continue
            seen.add(code)
            codes.append(code)
        return codes

    @classmethod
    def _extract_allowed_business_category_codes_from_domain(cls, domain):
        codes = []
        seen = set()

        def add(value):
            for code in cls._normalize_business_category_codes(value):
                if code in seen:
                    continue
                seen.add(code)
                codes.append(code)

        def visit(node):
            if not isinstance(node, (list, tuple)):
                return
            if len(node) >= 3 and str(node[0] or "").strip() == "business_category_id.code":
                operator = str(node[1] or "").strip()
                if operator in ("=", "==", "in"):
                    add(node[2])
                return
            for child in node:
                visit(child)

        visit(domain)
        return codes

    @staticmethod
    def _resolve_active_view_id(requested_view_type, canonical_view_types, resolved_view_ids_by_type):
        """Publish the projection's active view identity.

        A published view-scoped orchestration contract binds a ``view_id``, so a
        projection that drops the active view identity silently detaches that
        contract from the page.  The active view is the surface the caller
        opened: a record-detail load declares ``view_type=form`` while the same
        action still assembles its tree/search family, and keying on "exactly
        one assembled view type" then dropped it.  An explicitly requested view
        type therefore wins; only when none was requested does a single
        assembled view type stand in.
        """
        if requested_view_type and requested_view_type in resolved_view_ids_by_type:
            active_view_type = requested_view_type
        elif len(canonical_view_types) == 1:
            active_view_type = canonical_view_types[0]
        else:
            active_view_type = ""
        if not active_view_type:
            return 0
        try:
            return int(resolved_view_ids_by_type.get(active_view_type) or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _validate_requested_action_view(
        action,
        *,
        requested_view_id=0,
        requested_view_type="",
        authorized_override=False,
    ):
        action_bound = (
            isinstance(action, dict)
            and bool(action.get("id") or action.get("xml_id"))
        )
        action_view_set = action.get("view_set") if isinstance(action, dict) else {}
        if not requested_view_id or not action_bound:
            return
        if not isinstance(action_view_set, dict) or not action_view_set.get("complete"):
            raise ValueError(
                "ACTION_VIEW_SET_UNRESOLVED: view_id=%s cannot be validated for action_id=%s"
                % (requested_view_id, action.get("id"))
            )
        requested_view = resolve_requested_action_view(
            action_view_set,
            requested_view_id=requested_view_id,
            requested_view_type=requested_view_type,
            authorized_override=authorized_override,
        )
        if not requested_view.get("allowed"):
            raise ValueError(
                "%s: view_id=%s is not bound to action_id=%s"
                % (
                    requested_view.get("reasonCode") or "ACTION_VIEW_REQUEST_DENIED",
                    requested_view_id,
                    action.get("id"),
                )
            )

    @staticmethod
    def _view_xmlid(env, view_id):
        try:
            view = env["ir.ui.view"].sudo().browse(int(view_id or 0))
            if view.exists():
                return str((view.get_external_id() or {}).get(view.id) or "").strip()
        except Exception:
            return ""
        return ""

    def ensure_native_view_identity(
        self,
        contract,
        *,
        model,
        view_type,
        view_id,
        view_data=None,
        carrier=None,
    ):
        """Attach the one effective native View identity when it is absent."""
        key = "tree" if str(view_type or "").lower() in {"tree", "list"} else str(view_type or "").lower()
        views = contract.get("views") if isinstance(contract, dict) else None
        view = views.get(key) if isinstance(views, dict) else None
        if not isinstance(view, dict):
            return {}
        existing = view.get("viewIdentity") or view.get("view_identity")
        required_identity_keys = {
            "model",
            "viewType",
            "viewContentHash",
            "viewStructureKey",
            "crossEnvironmentStable",
        }
        if (
            isinstance(existing, dict)
            and required_identity_keys.issubset(existing)
            and str(existing.get("model") or "") == str(model or "")
            and str(existing.get("viewType") or "").lower() == key
        ):
            return existing
        view.pop("viewIdentity", None)
        view.pop("view_identity", None)
        resolved_view_id = int(
            view_id
            or (existing.get("viewId") if isinstance(existing, dict) else 0)
            or 0
        )
        if not model or not key or not resolved_view_id:
            return {}
        if view_data is None and carrier is not None:
            view_data = carrier.fetch(self.env, model, key, resolved_view_id)
        if not isinstance(view_data, dict) or not str(view_data.get("arch") or ""):
            view_data = self.env[model].get_view(
                view_id=resolved_view_id,
                view_type=key,
            )
        arch = str((view_data or {}).get("arch") or "")
        if not arch:
            return {}
        identity = build_native_view_identity(
            model=model,
            view_type=key,
            view_id=resolved_view_id,
            view_xmlid=self._view_xmlid(self.env, resolved_view_id),
            arch=arch,
            root=(view_data or {}).get("_arch_root"),
        )
        view["viewIdentity"] = identity
        return identity

    def _resolve_search_view_projection(
        self,
        *,
        env,
        model,
        action,
        view_projection_sources,
        view_context,
        carrier=None,
    ):
        action_info = action if isinstance(action, dict) else {}
        action_id = int(action_info.get("id") or 0)
        action_search_view_id = int(action_info.get("search_view_id") or 0)
        search_view_data = view_projection_sources.get("search")
        if not isinstance(search_view_data, dict) or not search_view_data.get("arch"):
            scoped_view_context = dict(view_context)
            scoped_view_context["contract_view_id"] = action_search_view_id or False
            scoped_view_context["requested_view_id"] = False
            search_view_config = env["app.view.config"].with_context(**scoped_view_context)
            search_view_data = search_view_config._safe_get_view_data(
                model,
                "search",
                carrier=carrier,
            )
        if not isinstance(search_view_data, dict) or not search_view_data.get("arch"):
            raise ValueError(
                "ACTION_SEARCH_VIEW_UNRESOLVED: action_id=%s model=%s"
                % (action_id or None, model)
                if action_search_view_id
                else "MODEL_SEARCH_VIEW_UNRESOLVED: model=%s" % model
            )
        try:
            resolved_search_view_id = int(search_view_data.get("_source_view_id") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError("resolved Search View id is invalid") from exc
        if not resolved_search_view_id:
            if action_search_view_id:
                raise ValueError(
                    "ACTION_SEARCH_VIEW_UNRESOLVED: action_id=%s model=%s"
                    % (action_id, model)
                )
            # Some native models only expose a generated search arch without a
            # persisted ir.ui.view identity. Keep the Search profile, but do not
            # invent a native identity that Odoo did not resolve.
            return search_view_data, {}
        if action_search_view_id and resolved_search_view_id != action_search_view_id:
            raise ValueError(
                "ACTION_SEARCH_VIEW_IDENTITY_MISMATCH: action_id=%s declared=%s resolved=%s"
                % (action_id, action_search_view_id, resolved_search_view_id)
            )
        authority = (
            ACTION_SEARCH_VIEW_AUTHORITY
            if action_search_view_id
            else MODEL_SEARCH_VIEW_AUTHORITY
        )
        view_xmlid = (
            str(action_info.get("search_view_xmlid") or "").strip()
            if action_search_view_id
            else ""
        )
        if not view_xmlid:
            view_xmlid = self._view_xmlid(env, resolved_search_view_id)
        native_identity = build_search_native_identity(
            model=model,
            action_id=action_id,
            view_id=resolved_search_view_id,
            view_xmlid=view_xmlid,
            authority=authority,
        )
        return search_view_data, native_identity

    def assemble_page_contract(self, p, action=None, *, request_context=None):
        """
        页面契约主装配：
        - 确保 views.tree.columns 存在（必要时用严格提取填充）
        - 禁用“使用原始视图字段覆盖生成列”的脏逻辑，防止隐字段/one2many 混入
        - ★ 权限：使用 su_env 生成权限聚合，并返回“已按当前用户裁剪”的权限契约（effective）
        """
        request_context = (
            request_context
            if callable(getattr(request_context, "fact", None))
            and callable(getattr(request_context, "resolve", None))
            else None
        )
        model = p.get("model")
        if not model:
            # 如动作没有模型，退回诊断契约
            from .client_url_report import ClientUrlReportAssembler
            _logger.warning("Action %s has no res_model, returning diagnostic contract", action.get('id') if action else 'unknown')
            return ClientUrlReportAssembler(self.env).assemble_diagnostic_contract(p, action, issue="动作未配置模型 (res_model)")

        # Page assembly is a runtime read path.  Every metadata generator must
        # return a transient projection here; otherwise concurrent page loads
        # can update the same app.*.config rows and make unrelated user writes
        # fail at transaction commit with a serialization error.
        projection_context = dict(self.env.context or {})
        projection_context["contract_projection_readonly"] = True
        env = self.env(context=projection_context)
        su_context = dict(self.su_env.context or {})
        su_context["contract_projection_readonly"] = True
        su = self.su_env(context=su_context)
        action = (
            self._canonicalize_page_action(action, p, model)
            if action
            else self._resolve_action_from_payload(p, model)
        )
        view_types = self._include_configured_orchestrated_view_types(
            p.get("view_types"),
            model_name=model,
            action_id=action.get("id") if isinstance(action, dict) else p.get("action_id") or p.get("actionId"),
        )
        p["view_types"] = view_types
        action_eval_context = {
            "uid": env.uid,
            "user": env.user,
            "active_id": p.get("record_id") or p.get("recordId") or p.get("res_id") or p.get("resId"),
            "active_ids": [p.get("record_id") or p.get("recordId") or p.get("res_id") or p.get("resId")]
            if (p.get("record_id") or p.get("recordId") or p.get("res_id") or p.get("resId"))
            else [],
            "active_model": model,
        }
        action_domain, action_domain_raw = self._normalize_action_domain(action, action_eval_context)
        action_context, action_context_raw = self._normalize_action_context(action, action_eval_context)
        request_context = p.get("context") if isinstance(p.get("context"), dict) else {}
        effective_context = self._merge_entry_context(action_context, request_context)
        env_context = self.env.context if isinstance(self.env.context, dict) else {}
        for key in ("current_project_id", "default_project_id", "allowed_company_ids", "lang", "tz"):
            if env_context.get(key) and key not in effective_context:
                effective_context[key] = env_context.get(key)
        allowed_codes = self._normalize_business_category_codes(
            effective_context.get("allowed_business_category_codes")
        )
        if not allowed_codes:
            allowed_codes = self._extract_allowed_business_category_codes_from_domain(action_domain)
        if allowed_codes:
            effective_context["allowed_business_category_codes"] = allowed_codes
        current_project_id = p.get("current_project_id") or effective_context.get("current_project_id")
        if current_project_id:
            try:
                project_id_int = int(current_project_id)
                effective_context["current_project_id"] = project_id_int
                effective_context.setdefault("default_project_id", project_id_int)
            except Exception:
                pass
        if action_domain and not p.get("domain"):
            p["domain"] = action_domain

        required_models = {
            "app.model.config": True,
            "app.view.config": True,
            "app.search.config": False,
            "app.permission.config": False,
            "app.action.config": False,
            "app.report.config": False,
            "app.workflow.config": False,
            "app.validator.config": False,
        }
        missing_models = []
        warnings = []

        def mark_missing(model_name):
            if model_name not in missing_models:
                missing_models.append(model_name)
            if required_models.get(model_name, False):
                warnings.append(f"required_missing:{model_name}")
            else:
                warnings.append(f"optional_missing:{model_name}")

        data = {
            "head": {},
            "views": {},
            "fields": {},
            "search": {},
            "permissions": {},
            "buttons": [],
            "toolbar": {"header": [], "sidebar": [], "footer": []},
            "workflow": {},
            "reports": [],
            "degraded": False,
            "missing_models": [],
            "warnings": [],
            "access_policy": {
                "mode": "allow",
                "reason_code": "",
                "message": "",
                "policy_source": "none",
                "blocked_fields": [],
                "degraded_fields": [],
            },
        }
        raw_record_id = p.get("record_id") or p.get("recordId") or p.get("res_id") or p.get("resId")
        try:
            requested_record_id = int(raw_record_id) if raw_record_id not in (None, "", False) else None
        except Exception:
            requested_record_id = None
        requested_render_profile = str(
            p.get("render_profile") or p.get("renderProfile") or p.get("profile") or ""
        ).strip().lower()
        if requested_render_profile in {"read", "view"}:
            requested_render_profile = "readonly"
        if requested_render_profile not in {"create", "edit", "readonly"}:
            requested_render_profile = ""
        if requested_record_id and requested_record_id > 0:
            data["record_id"] = requested_record_id
            data["res_id"] = requested_record_id
        if requested_render_profile:
            data["render_profile"] = requested_render_profile
        versions = {}
        model_fields_snapshot = su[model].fields_get()
        view_projection_sources = {}
        view_projection_contracts = {}
        view_field_requirements = {}

        # 1) 字段：从模型配置生成；再归一化到 {name: {...}} 形式
        #    - 使用 su_env 读模型元数据，避免被权限限制
        try:
            mcfg = su['app.model.config']._generate_from_ir_model(
                model,
                fields_get_snapshot=model_fields_snapshot,
            )
            data["fields"] = self._to_fields_map(mcfg.get_model_contract().get("fields", []), env=env, model=mcfg.model)
            versions["model"] = mcfg.version
        except KeyError:
            mark_missing("app.model.config")
            _logger.warning("app.model.config missing; fallback to ORM fields for model=%s", model)
            data["fields"] = self._to_fields_map(list(env[model]._fields.keys()), env=env, model=model)
            versions["model"] = 0

        # 2) 视图契约（多视图）——单次 get_view/解析后复用统一投影结果
        v_versions = []
        view_context = {}
        resolved_view_ids_by_type = {}
        if isinstance(action, dict) and action.get("id"):
            view_context["contract_action_id"] = action.get("id")
        requested_view_raw = (
            p.get("view_id")
            or p.get("viewId")
            or request_context.get("contract_view_id")
            or request_context.get("requested_view_id")
            or env_context.get("contract_view_id")
            or env_context.get("requested_view_id")
        )
        requested_view_explicit = requested_view_raw not in (None, False, "")
        try:
            requested_view_id = int(requested_view_raw or 0)
        except Exception as exc:
            raise ValueError("explicit view id is invalid") from exc
        if requested_view_explicit and requested_view_id <= 0:
            raise ValueError("explicit view id must be a positive integer")
        requested_view_type = str(
            p.get("view_type")
            or p.get("viewType")
            or request_context.get("view_type")
            or request_context.get("viewType")
            or env_context.get("view_type")
            or env_context.get("viewType")
            or ""
        ).strip().lower()
        if requested_view_type == "list":
            requested_view_type = "tree"
        if requested_view_explicit:
            self._validate_requested_action_view(
                action,
                requested_view_id=requested_view_id,
                requested_view_type=requested_view_type,
                authorized_override=has_authorized_action_view_override(env_context),
            )
        canonical_view_types = [
            "tree" if str(value or "").strip().lower() == "list" else str(value or "").strip().lower()
            for value in view_types
        ]
        if requested_view_explicit and canonical_view_types.count(requested_view_type) != 1:
            raise ValueError("explicit view id requires exactly one matching requested view type")
        view_context["contract_projection_readonly"] = True
        for vt in view_types:
            canonical_vt = "tree" if str(vt or "").strip().lower() == "list" else str(vt or "").strip().lower()
            explicit_target_view = requested_view_explicit and canonical_vt == requested_view_type
            try:
                scoped_view_context = dict(view_context)
                scoped_view_context["contract_view_id"] = False
                scoped_view_context["requested_view_id"] = False
                if explicit_target_view:
                    scoped_view_context["contract_view_id"] = requested_view_id
                view_config_model = env['app.view.config'].with_context(**scoped_view_context) if scoped_view_context else env['app.view.config']
                view_data = view_config_model._safe_get_view_data(model, vt, carrier=p.get("_request_carrier"))
                if isinstance(view_data, dict):
                    view_data['_fields_snapshot'] = model_fields_snapshot
                    view_projection_sources[vt] = view_data
                    view_field_requirements[canonical_vt] = deepcopy(
                        view_data.get('field_requirements')
                        if isinstance(view_data.get('field_requirements'), dict)
                        else {}
                    )
                    try:
                        resolved_view_id = int(view_data.get('_source_view_id') or 0)
                    except (TypeError, ValueError):
                        resolved_view_id = 0
                    if resolved_view_id > 0:
                        resolved_view_ids_by_type[canonical_vt] = resolved_view_id
                vcfg = view_config_model._generate_from_fields_view_get(model, vt, view_data=view_data)
                try:
                    resolved_view_id = int(vcfg.source_view_id.id or 0)
                except (AttributeError, TypeError, ValueError):
                    resolved_view_id = 0
                if resolved_view_id > 0:
                    resolved_view_ids_by_type[canonical_vt] = resolved_view_id
                # app.view.config is platform metadata and ordinary business
                # users do not read it directly. Keep metadata access elevated,
                # but bind the environment user to the real requester so
                # runtime group/ACL filtering still matches native Odoo.
                vcfg_runtime = vcfg.with_user(env.user).sudo().with_context(**scoped_view_context)
                v_contract = vcfg_runtime.get_contract_api(filter_runtime=True, check_model_acl=True)
                view_projection_contracts[vt] = v_contract
                v_versions.append(str(v_contract.get("effective_version") or vcfg.version))
            except KeyError:
                if explicit_target_view:
                    raise
                mark_missing("app.view.config")
                _logger.warning("app.view.config missing; fallback view contract for model=%s vt=%s", model, vt)
                v_contract = {"type": vt}
            except FormConfigurationError:
                # Rejected configuration is not an unavailable native view.
                raise
            except Exception as e:
                if explicit_target_view:
                    raise
                data["degraded"] = True
                reason = f"view_contract_fallback:{vt}:{type(e).__name__}"
                if reason not in warnings:
                    warnings.append(reason)
                _logger.warning(
                    "view contract assemble failed; fallback minimal contract model=%s vt=%s err=%s",
                    model,
                    vt,
                    e,
                )
                v_contract = {"type": vt}

            v_contract = self._coerce_view_contract_semantics(vt, v_contract)
            data["views"][vt] = v_contract
            self.ensure_native_view_identity(
                data,
                model=model,
                view_type=vt,
                view_id=resolved_view_id,
                view_data=view_data,
                carrier=p.get("_request_carrier"),
            )
        data["view_field_requirements"] = view_field_requirements
        if resolved_view_ids_by_type:
            data["view_ids_by_type"] = resolved_view_ids_by_type
            active_view_id = self._resolve_active_view_id(
                requested_view_type, canonical_view_types, resolved_view_ids_by_type,
            )
            if active_view_id:
                data["view_id"] = active_view_id
        versions["view"] = ",".join(v_versions) if v_versions else "1"

        # 3) 搜索条件（运行时需要当前用户上下文，因此用 env）
        search_view_data, search_native_identity = self._resolve_search_view_projection(
            env=env,
            model=model,
            action=action,
            view_projection_sources=view_projection_sources,
            view_context=view_context,
            carrier=p.get("_request_carrier"),
        )
        try:
            scfg = env['app.search.config']._generate_from_search(
                model,
                fields_get_snapshot=model_fields_snapshot,
                search_view_data=search_view_data,
                native_identity=search_native_identity,
            )
            data["search"] = scfg.get_search_contract(
                filter_runtime=True,
                include_user_filters=True,
                action_id=action.get("id") if isinstance(action, dict) else p.get("action_id") or p.get("actionId"),
                native_identity=search_native_identity,
            )
            versions["search"] = scfg.version
        except KeyError:
            mark_missing("app.search.config")
            _logger.warning("app.search.config missing; fallback search contract for model=%s", model)
            data["search"] = {}
            versions["search"] = 0
        self._inject_search_view_orchestration(
            data,
            env=env,
            model=model,
            view_context=view_context,
            versions=versions,
            search_contract=view_projection_contracts.get("search"),
        )
        self._apply_action_search_defaults(data, effective_context)
        self._inject_view_orchestration_summary(data)
        data["context"] = effective_context
        data["context_raw"] = action_context_raw

        # 4.x) 关系字段维护入口（many2one/many2many/one2many）
        # 由后端契约提供 relation_entry，前端禁止自行猜测 action/menu。
        self._inject_relation_entry_contract(
            data,
            model,
            request_context=request_context,
        )

        # 5) 权限契约（★ 关键改造点）
        #    - 用 su_env 生成完整权限聚合
        #    - 返回时开启 filter_runtime=True，按“当前用户组”裁剪出 effective.rights/rules
        try:
            pcfg = su['app.permission.config']._generate_from_access_rights(model)
            data["permissions"] = pcfg.get_permission_contract(filter_runtime=True, uid=env.uid)
            versions["perm"] = pcfg.version
        except KeyError:
            mark_missing("app.permission.config")
            _logger.warning("app.permission.config missing; fallback permissions for model=%s", model)
            data["permissions"] = {}
            versions["perm"] = 0
        permissions_root = data["permissions"] if isinstance(data.get("permissions"), dict) else {}
        effective_permissions = permissions_root.get("effective") if isinstance(permissions_root.get("effective"), dict) else {}
        effective_rights = effective_permissions.get("rights") if isinstance(effective_permissions.get("rights"), dict) else {}
        operation_context = effective_context if isinstance(effective_context, dict) else {}
        active_head = data.get("head") if isinstance(data.get("head"), dict) else {}
        active_view_type = str(
            data.get("view_type")
            or active_head.get("view_type")
            or ""
        ).split(",")[0].strip()
        if active_view_type == "list":
            active_view_type = "tree"
        active_views = data.get("views") if isinstance(data.get("views"), dict) else {}
        active_view = (
            active_views.get(active_view_type)
            if isinstance(active_views.get(active_view_type), dict)
            else {}
        )
        active_view_caps = (
            active_view.get("capabilities")
            if isinstance(active_view.get("capabilities"), dict)
            else {}
        )
        operation_capability_keys = {
            "create": "can_create",
            "write": "can_write",
            "unlink": "can_delete",
        }
        runtime_rights = {
            operation: bool(
                env[model].check_access_rights(operation, raise_exception=False)
                and self._entry_context_allows(
                    operation_context,
                    *self._ENTRY_CAPABILITY_KEYS[operation],
                )
                and (
                    operation not in operation_capability_keys
                    or active_view_caps.get(operation_capability_keys[operation])
                    is not False
                )
            )
            for operation in ("read", "write", "create", "unlink")
        }
        effective_rights.update(runtime_rights)
        effective_permissions["rights"] = effective_rights
        permissions_root["effective"] = effective_permissions
        record_capability = self._record_capability_block(env, model, requested_record_id)
        record_capability["record_id"] = requested_record_id or None
        permissions_root["record"] = record_capability
        data["permissions"] = permissions_root
        data["delete_policy"] = resolve_unlink_policy(env, model)

        # 6) 动作按钮 + 工具栏（元数据可 su_env，最终显隐由前端结合 groups/permissions 再次裁剪）
        try:
            acfg = su['app.action.config']._generate_from_ir_actions(model)
            buttons_data = acfg.with_env(env).get_action_contract(
                filter_runtime=True,
                check_model_acl=True,
            )
            versions["actions"] = acfg.version if getattr(acfg, 'version', None) else 1
        except KeyError:
            mark_missing("app.action.config")
            _logger.warning("app.action.config missing; fallback empty actions for model=%s", model)
            buttons_data = []
            versions["actions"] = 0
        data["buttons"] = buttons_data
        toolbar = {
            "header": [a for a in buttons_data if a.get('level') == 'toolbar'],
            "sidebar": [a for a in buttons_data if a.get('level') == 'sidebar'],
            "footer": [a for a in buttons_data if a.get('level') == 'footer']
        }
        data["toolbar"] = toolbar if any(toolbar.values()) else {"header": [], "sidebar": [], "footer": []}

        # 7) 报表/流程/校验器（报表/流程元信息可 su_env；校验器通常也用 su_env 生成）
        try:
            rcfg = su['app.report.config']._generate_from_reports(model)
            data["reports"] = rcfg.get_report_contract(filter_runtime=True)
            versions["reports"] = rcfg.version
        except KeyError:
            mark_missing("app.report.config")
            _logger.warning("app.report.config missing; fallback empty reports for model=%s", model)
            data["reports"] = []
            versions["reports"] = 0

        try:
            wcfg = su['app.workflow.config']._generate_from_workflow(
                model,
                fields_get_snapshot=model_fields_snapshot,
                form_view_data=view_projection_sources.get('form'),
            )
            data["workflow"] = wcfg.get_workflow_contract(filter_runtime=True)
            versions["workflow"] = wcfg.version
        except KeyError:
            mark_missing("app.workflow.config")
            _logger.warning("app.workflow.config missing; fallback empty workflow for model=%s", model)
            data["workflow"] = {}
            versions["workflow"] = 0

        try:
            vcfg2 = su['app.validator.config']._generate_from_validators(
                model,
                fields_get_snapshot=model_fields_snapshot,
            )
            data["validator"] = vcfg2.get_validator_contract()
            versions["validator"] = vcfg2.version
        except KeyError:
            mark_missing("app.validator.config")
            _logger.warning("app.validator.config missing; fallback empty validator for model=%s", model)
            data["validator"] = {}
            versions["validator"] = 0

        # 8) head（标题/ACL 概览/上下文）
        #    - ACL 概览继续用 check_access_rights（仅四权），与 permissions.effective.rights 一致
        can_create = runtime_rights.get('create', False)
        data["head"] = {
            "title": self._resolve_page_title(model, action),
            "model": model,
            "view_type": ",".join(view_types),
            "action_id": action.get('id') if isinstance(action, dict) else None,
            "action_target": action.get('target') if isinstance(action, dict) else None,
            "interaction_mode": (
                "wizard"
                if isinstance(action, dict)
                and action.get('target') == 'new'
                and bool(getattr(env[model], '_transient', False))
                else "page"
            ),
            "domain": action_domain,
            "domain_raw": action_domain_raw,
            "context": effective_context,
            "context_raw": action_context_raw,
            "permissions": {
                "read": runtime_rights.get('read', False),
                "write": runtime_rights.get('write', False),
                "create": can_create,
                "unlink": runtime_rights.get('unlink', False),
            }
        }
        if requested_record_id and requested_record_id > 0:
            data["head"]["record_id"] = requested_record_id
            data["head"]["res_id"] = requested_record_id
        if requested_render_profile:
            data["head"]["render_profile"] = requested_render_profile
        data["domain"] = action_domain
        data["domain_raw"] = action_domain_raw
        data["context"] = effective_context
        data["context_raw"] = action_context_raw
        if isinstance(action, dict) and isinstance(action.get("view_set"), dict):
            data["action_identity"] = {
                "action_id": action.get("id"),
                "action_xmlid": action.get("xml_id"),
                "model": action.get("res_model") or model,
                "view_id": action.get("view_id"),
                "view_type": action.get("view_type"),
                "view_mode": action.get("view_mode"),
                "search_view_id": action.get("search_view_id"),
                "search_view_xmlid": action.get("search_view_xmlid"),
            }
            action_view_set = deepcopy(action["view_set"])
            supplied_capabilities = p.get("client_contract_capabilities")
            client_capabilities = (
                {
                    str(item).strip()
                    for item in supplied_capabilities
                    if isinstance(item, str) and str(item).strip()
                }
                if isinstance(supplied_capabilities, list)
                else None
            )
            for row in action_view_set.get("orderedViews") or []:
                if not isinstance(row, dict):
                    continue
                row_view_type = canonical_view_type(
                    row.get("viewType") or row.get("view_type")
                )
                row_view_id = int(row.get("viewId") or row.get("view_id") or 0)
                if not row_view_id:
                    row_view_id = int(
                        resolved_view_ids_by_type.get(row_view_type) or 0
                    )
                    if row_view_id:
                        row["viewId"] = row_view_id
                if row_view_id:
                    row["viewXmlId"] = self._view_xmlid(env, row_view_id)
                row["projectionStatus"] = (
                    "ready"
                    if row_view_id and row_view_type in view_projection_contracts
                    else "unresolved"
                )
                if client_capabilities is None:
                    row["rendererStatus"] = "unknown"
                else:
                    renderer_capability = ACTION_VIEW_RENDERER_CAPABILITIES.get(row_view_type)
                    row["rendererStatus"] = (
                        "ready"
                        if renderer_capability and renderer_capability in client_capabilities
                        else "unsupported"
                    )
                    if row["rendererStatus"] == "unsupported":
                        row["selectable"] = False
                row["reasonCode"] = (
                    "ACTION_VIEW_PROJECTION_UNRESOLVED"
                    if row["projectionStatus"] != "ready"
                    else "CLIENT_VIEW_CAPABILITY_MISSING"
                    if row["rendererStatus"] == "unsupported"
                    else ""
                )
            data["action_view_set"] = action_view_set
            menu_id = int(p.get("menu_id") or p.get("menuId") or 0)
            if menu_id:
                menu = env["ir.ui.menu"].sudo().browse(menu_id)
                menu_xmlid = ""
                if menu.exists():
                    menu_xmlid = str((menu.get_external_id() or {}).get(menu.id) or "")
                data["action_entry_refs"] = [{
                    "kind": "menu",
                    "menuId": menu_id,
                    "menuXmlId": menu_xmlid,
                }]
        self._inject_native_collection_presentation(data, effective_context)
        self._inject_create_defaults(
            data,
            model_name=model,
            render_profile=requested_render_profile,
        )
        self._inject_record_version_contract(
            data,
            model_name=model,
            record_id=requested_record_id,
            render_profile=requested_render_profile,
        )
        self._inject_form_ui_labels(data)
        self._inject_form_business_actions(
            data,
            model_name=model,
            record_id=requested_record_id,
            render_profile=requested_render_profile,
        )
        self._inject_current_form_settings_action(
            data,
            model_name=model,
            action_id=action.get("id") if isinstance(action, dict) else None,
            view_id=requested_view_id,
            render_profile=requested_render_profile,
        )
        self._inject_business_category_form_policy(
            data,
            model_name=model,
            render_profile=requested_render_profile,
        )
        self._normalize_model_specific_form_contract(data, model_name=model)
        self._apply_render_profile_action_visibility(
            data,
            render_profile=requested_render_profile,
            record_id=requested_record_id,
        )
        self._sync_visible_form_required_markers(data)

        # 8.x) 访问策略（后端唯一决策点）：allow/degrade/block
        self._apply_access_policy(data, model_name=model)
        if isinstance(data.get("head"), dict) and isinstance(data.get("access_policy"), dict):
            data["head"]["access_policy"] = dict(data.get("access_policy") or {})

        # 9) with_data：首屏数据（列表/表单）——必须用“当前用户 env”以自动应用记录规则
        if p.get("with_data"):
            data["data"] = self._fetch_initial_data(env, model, view_types, p, data)

        if missing_models:
            data["degraded"] = True
            data["missing_models"] = missing_models
        if warnings:
            data["warnings"] = warnings
        data["source_authority"] = self.source_authority_contract()
        return data, versions

    @staticmethod
    def _native_form_detail_sections(form_contract: dict, fields_map: dict) -> list[dict]:
        """Project native form groups into read-only detail sections.

        The method preserves group labels and field order from the parsed form
        layout. It never introduces model-specific labels or field mappings.
        """
        layout = form_contract.get("layout") if isinstance(form_contract, dict) else []
        sections: list[dict] = []
        seen: set[str] = set()

        def collect_fields(node) -> list[dict]:
            out: list[dict] = []
            if isinstance(node, list):
                for child in node:
                    out.extend(collect_fields(child))
                return out
            if not isinstance(node, dict):
                return out
            if str(node.get("type") or "").strip() == "field":
                name = str(node.get("name") or "").strip()
                if not name or name in seen or name not in fields_map:
                    return out
                info = node.get("fieldInfo") if isinstance(node.get("fieldInfo"), dict) else {}
                descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
                seen.add(name)
                field_contract = {
                    "field": name,
                    "label": str(info.get("label") or descriptor.get("string") or name).strip(),
                    "type": str(descriptor.get("type") or descriptor.get("ttype") or "").strip(),
                }
                if isinstance(descriptor.get("selection"), (list, tuple)):
                    field_contract["selection"] = descriptor["selection"]
                return [field_contract]
            for child in node.get("children") or []:
                out.extend(collect_fields(child))
            return out

        roots = layout if isinstance(layout, list) else []
        sheet_children = roots
        if len(roots) == 1 and isinstance(roots[0], dict) and roots[0].get("type") == "sheet":
            sheet_children = roots[0].get("children") or []
        unlabeled: list[dict] = []
        for node in sheet_children:
            if not isinstance(node, dict):
                continue
            fields = collect_fields(node)
            if not fields:
                continue
            title = str(node.get("label") or (node.get("attributes") or {}).get("string") or "").strip()
            if title:
                if unlabeled:
                    sections.append({"title": "", "fields": unlabeled})
                    unlabeled = []
                sections.append({"title": title, "fields": fields})
            else:
                unlabeled.extend(fields)
        if unlabeled:
            sections.insert(0, {"title": "", "fields": unlabeled})
        return sections

    def _hierarchy_relation_fields_available(
        self,
        relation_model: str,
        required_fields: list[str],
        dialog_read_fields: set[str],
    ) -> bool:
        """Validate hierarchy fields against the relation model contract.

        A relation search dialog intentionally exposes only its own native tree
        columns.  Hierarchy levels may need additional structural fields (for
        example ``parent_id``) which are not dialog columns.  Treat the dialog
        contract as the first source, then resolve only the explicitly declared
        missing fields through ``fields_get`` so the backend remains the field
        and access authority.
        """
        missing = [
            name
            for name in required_fields
            if name != "id" and name not in dialog_read_fields
        ]
        if not missing:
            return True
        try:
            relation = self.env[relation_model]
            if not relation.check_access_rights("read", raise_exception=False):
                return False
            available = relation.fields_get(missing)
        except Exception:
            return False
        return all(name in available for name in missing)

    def _inject_native_collection_presentation(self, data: dict, effective_context: dict) -> None:
        """Complete a native-view-declared collection presentation.

        The native tree supplies the adapter marker, columns and toolbar; the
        native form supplies detail sections. Action context may only bind
        hierarchy relation fields. This keeps the product frontend independent
        of action tags, model names and business copy.
        """
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        tree = views.get("tree") if isinstance(views.get("tree"), dict) else {}
        presentation = tree.get("collection_presentation") if isinstance(tree.get("collection_presentation"), dict) else {}
        if str(presentation.get("semantic") or "").strip() == "hierarchical_worksheet":
            self._inject_native_hierarchical_worksheet(data, effective_context)
            return
        semantic = str(presentation.get("semantic") or "").strip()
        if semantic not in {"hierarchy_browser", "hierarchy_planner"}:
            return
        raw_levels = effective_context.get("hierarchy_levels") if isinstance(effective_context, dict) else []
        if not isinstance(raw_levels, list) or not raw_levels:
            tree["collection_presentation"] = {
                **presentation,
                "enabled": False,
                "reason_code": "HIERARCHY_LEVELS_MISSING",
            }
            return
        fields_map = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        head = data.get("head") if isinstance(data.get("head"), dict) else {}
        action_domain = data.get("domain") if isinstance(data.get("domain"), list) else []
        context_domain = effective_context.get("hierarchy_domain") if isinstance(effective_context, dict) else []
        collection_domain = context_domain if isinstance(context_domain, list) and context_domain else action_domain
        raw_scope = effective_context.get("hierarchy_scope") if isinstance(effective_context, dict) else {}
        raw_scope = raw_scope if isinstance(raw_scope, dict) else {}
        scope_field = str(raw_scope.get("field") or "").strip()
        scope_context_field = str(raw_scope.get("context_field") or "").strip()
        scope_descriptor = fields_map.get(scope_field) if isinstance(fields_map.get(scope_field), dict) else {}
        scope_value = effective_context.get(scope_context_field) if scope_context_field.startswith("default_") else None
        if scope_field and scope_descriptor and scope_value not in (None, False, ""):
            collection_domain = [(scope_field, "=", scope_value)]
        levels: list[dict] = []
        bindings: dict[str, str] = {}
        hierarchy_titles: list[str] = []
        for index, raw in enumerate(raw_levels):
            spec = raw if isinstance(raw, dict) else {}
            field_name = str(spec.get("field") or "").strip()
            descriptor = fields_map.get(field_name) if isinstance(fields_map.get(field_name), dict) else {}
            relation_model = str(descriptor.get("relation") or "").strip()
            if not field_name or descriptor.get("type") != "many2one" or not relation_model:
                continue
            relation_entry = descriptor.get("relation_entry") if isinstance(descriptor.get("relation_entry"), dict) else {}
            if relation_entry.get("can_read") is False:
                continue
            dialog = relation_entry.get("search_dialog") if isinstance(relation_entry.get("search_dialog"), dict) else {}
            readable = {str(value).strip() for value in dialog.get("read_fields") or [] if str(value).strip()}
            code_field = str(spec.get("code_field") or "").strip()
            label_field = str(spec.get("label_field") or "display_name").strip() or "display_name"
            parent_field = str(spec.get("parent_field") or "").strip()
            self_parent_field = str(spec.get("self_parent_field") or "").strip()
            domain_operator = str(spec.get("domain_operator") or "=").strip()
            requested_order = str(spec.get("order") or "").strip()
            safe_order = requested_order if re.fullmatch(
                r"[A-Za-z_][A-Za-z0-9_]*(?:\s+(?:asc|desc))?(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*(?:\s+(?:asc|desc))?)*",
                requested_order,
                flags=re.IGNORECASE,
            ) else ""
            if domain_operator not in {"=", "child_of"}:
                continue
            required_fields = ["id", label_field]
            if code_field:
                required_fields.append(code_field)
            if parent_field:
                required_fields.append(parent_field)
            if self_parent_field:
                required_fields.append(self_parent_field)
            if not self._hierarchy_relation_fields_available(
                relation_model,
                required_fields,
                readable,
            ):
                continue
            key = field_name
            level = {
                "key": key,
                "model": relation_model,
                "fields": list(dict.fromkeys(required_fields)),
                "label_field": label_field,
                "code_field": code_field,
                "order": safe_order or str(dialog.get("order") or "id asc").strip(),
            }
            if relation_model == str(head.get("model") or "").strip() and collection_domain:
                level["domain"] = collection_domain
            if levels:
                level["parent_key"] = levels[-1]["key"]
                level["parent_field"] = parent_field
            if self_parent_field:
                level["self_parent_field"] = self_parent_field
            levels.append(level)
            bindings[key] = (
                field_name
                if domain_operator == "="
                else {"field": field_name, "operator": domain_operator}
            )
            hierarchy_titles.append(str(descriptor.get("string") or field_name).strip())
        if len(levels) != len(raw_levels):
            tree["collection_presentation"] = {
                **presentation,
                "enabled": False,
                "reason_code": "HIERARCHY_LEVEL_CONTRACT_INVALID",
            }
            return

        columns_schema = tree.get("columns_schema") if isinstance(tree.get("columns_schema"), list) else []
        columns = []
        for row in columns_schema:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if not name:
                continue
            if semantic == "hierarchy_planner" and str(row.get("optional") or "").strip() == "hide":
                continue
            descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
            column = {
                "field": name,
                "label": str(row.get("label") or row.get("string") or name).strip(),
                "type": str(descriptor.get("type") or descriptor.get("ttype") or "").strip(),
            }
            if isinstance(descriptor.get("selection"), (list, tuple)):
                column["selection"] = descriptor["selection"]
            columns.append(column)
        if semantic == "hierarchy_planner":
            structural_fields = {
                str(value.get("field") or "").strip()
                if isinstance(value, dict)
                else str(value or "").strip()
                for value in bindings.values()
            }
            columns = [column for column in columns if column["field"] not in structural_fields]
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        sections = self._native_form_detail_sections(form, fields_map)
        read_fields = ["id"]
        binding_fields = [
            str(value.get("field") or "").strip()
            if isinstance(value, dict)
            else str(value or "").strip()
            for value in bindings.values()
        ]
        for name in [
            *(column["field"] for column in columns),
            *binding_fields,
            *(field["field"] for section in sections for field in section.get("fields") or []),
        ]:
            if name in fields_map and name not in read_fields:
                read_fields.append(name)
        native_toolbar = tree.get("toolbar") if isinstance(tree.get("toolbar"), dict) else {}
        actions = [dict(row) for row in native_toolbar.get("header") or [] if isinstance(row, dict)]
        raw_create = effective_context.get("hierarchy_create") if isinstance(effective_context, dict) else {}
        raw_create = raw_create if isinstance(raw_create, dict) else {}
        create_label = str(raw_create.get("label") or "").strip()
        raw_commands = effective_context.get("hierarchy_commands") if isinstance(effective_context, dict) else []
        allowed_command_kinds = {"object"}
        commands = []
        for raw_command in raw_commands if isinstance(raw_commands, list) else []:
            command = raw_command if isinstance(raw_command, dict) else {}
            key = str(command.get("key") or "").strip()
            label = str(command.get("label") or "").strip()
            kind = str(command.get("kind") or "").strip()
            method = str(command.get("method") or "").strip()
            placement = str(command.get("placement") or "toolbar").strip()
            group = str(command.get("group") or "structure").strip()
            availability_field = str(command.get("availability_field") or "").strip()
            if not key or not label or kind not in allowed_command_kinds:
                continue
            if placement not in {"toolbar", "overflow"}:
                continue
            if not re.fullmatch(r"[a-z][a-z0-9_]*", group):
                continue
            if availability_field:
                availability_descriptor = fields_map.get(availability_field)
                if not isinstance(availability_descriptor, dict) or availability_descriptor.get("type") != "boolean":
                    continue
            if kind == "object" and not method:
                continue
            commands.append({
                "key": key,
                "label": label,
                "kind": kind,
                "method": method,
                "placement": placement,
                "group": group,
                "availability_field": availability_field,
            })
            if availability_field not in read_fields:
                read_fields.append(availability_field)
        try:
            visible_menu_ids = {int(value) for value in self.env["ir.ui.menu"]._visible_menu_ids()}
        except Exception:
            visible_menu_ids = set()
        for action_row in actions:
            try:
                target_action_id = int(action_row.get("action_id") or 0)
            except (TypeError, ValueError):
                target_action_id = 0
            if target_action_id <= 0 or not visible_menu_ids:
                continue
            target_menu = self.env["ir.ui.menu"].search(
                [
                    ("id", "in", sorted(visible_menu_ids)),
                    ("action", "=", "ir.actions.act_window,%s" % target_action_id),
                ],
                order="sequence,id",
                limit=1,
            )
            if target_menu:
                action_row["menu_id"] = int(target_menu.id)
                action_row["route"] = "/a/%s?menu_id=%s" % (target_action_id, int(target_menu.id))
        native_toolbar["header"] = actions
        tree["toolbar"] = native_toolbar
        try:
            hierarchy_page_size = int(effective_context.get("hierarchy_page_size") or tree.get("page_size") or 50)
        except (TypeError, ValueError):
            hierarchy_page_size = 50
        hierarchy_page_size = max(1, min(20000, hierarchy_page_size))
        raw_expand_depth = effective_context.get("hierarchy_default_expand_depth")
        try:
            default_expand_depth = max(0, min(20, int(raw_expand_depth))) if raw_expand_depth is not None else None
        except (TypeError, ValueError):
            default_expand_depth = None
        surface_labels = {
            "surface_aria": "层级计划编制" if semantic == "hierarchy_planner" else "层级数据浏览",
            "subtitle": "",
            "search_label": "搜索",
            "search_placeholder": "请输入关键词",
            "all": "全部",
            "empty_children": "暂无下级数据",
            "total_prefix": "共",
            "total_suffix": "条",
            "loading": "正在加载…",
            "refresh": "刷新",
            "previous": "上一页",
            "next": "下一页",
            "page_prefix": "第",
            "page_suffix": "页",
            "load_error": "数据加载失败",
            "open": "打开",
            "select_hint": "请选择一条记录",
            "expand_all": "全部展开",
            "collapse_all": "全部折叠",
            "more": "更多",
            "view": "视图",
            "details": "节点详情",
            "selected_prefix": "已选择",
            "operation_success": "操作完成",
        }
        tree["collection_presentation"] = {
            **presentation,
            "enabled": True,
            "config": {
                "title": str(head.get("title") or "").strip(),
                "tree_title": " / ".join(hierarchy_titles),
                "create": {
                    "enabled": bool((head.get("permissions") or {}).get("create")) and bool(create_label),
                    "label": create_label,
                },
                "commands": commands,
                "actions": actions,
                "tree": {"levels": levels},
                "planner": {
                    "node_level_key": levels[-1]["key"],
                    "outline_field": levels[-1]["label_field"],
                    "code_field": levels[-1]["code_field"],
                    "default_expand_depth": default_expand_depth,
                } if semantic == "hierarchy_planner" else {},
                "governance": {"facts": []},
                "list": {
                    "model": str(head.get("model") or "").strip(),
                    "fields": read_fields,
                    "columns": columns,
                    "bindings": bindings,
                    "order": str(tree.get("order") or tree.get("default_order") or "id asc").strip(),
                    "page_size": hierarchy_page_size,
                    "domain": collection_domain,
                },
                "detail": {"title": "", "sections": sections},
                "labels": surface_labels,
            },
        }

    def _inject_native_hierarchical_worksheet(self, data: dict, effective_context: dict) -> None:
        """Assemble a generic hierarchy-backed worksheet from native facts."""
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        tree = views.get("tree") if isinstance(views.get("tree"), dict) else {}
        presentation = tree.get("collection_presentation") if isinstance(tree.get("collection_presentation"), dict) else {}
        raw = effective_context.get("hierarchical_worksheet") if isinstance(effective_context, dict) else {}
        raw = raw if isinstance(raw, dict) else {}
        # Contract-declared presentation page size for this surface. It flows from the
        # same governed channel as the collection surface -- explicit profile
        # declaration, then the context override, then the native tree page size, then
        # the platform default -- so the frontend consumes a declaration instead of
        # inventing its own paging constant.
        try:
            worksheet_page_size = int(
                raw.get("page_size") or effective_context.get("hierarchy_page_size") or tree.get("page_size") or 50
            )
        except (TypeError, ValueError):
            worksheet_page_size = 50
        worksheet_page_size = max(1, min(20000, worksheet_page_size))
        fields_map = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        navigation_mode = str(raw.get("navigation_mode") or "relation").strip()
        binding_field = str(raw.get("binding_field") or "").strip()
        binding_descriptor = fields_map.get(binding_field) if isinstance(fields_map.get(binding_field), dict) else {}
        hierarchy_model = str(binding_descriptor.get("relation") or "").strip()
        if navigation_mode != "sheet_groups" and (binding_descriptor.get("type") != "many2one" or not hierarchy_model):
            tree["collection_presentation"] = {
                **presentation,
                "enabled": False,
                "reason_code": "WORKSHEET_HIERARCHY_BINDING_INVALID",
            }
            return

        hierarchy_field_keys = {
            key: str(raw.get(key) or "").strip()
            for key in ("parent_field", "project_field", "code_field", "label_field", "type_field")
        }
        if not hierarchy_field_keys["label_field"]:
            hierarchy_field_keys["label_field"] = "display_name"
        group_field_map = {
            str(target or "").strip(): str(source or "").strip()
            for target, source in (raw.get("group_field_map") or {}).items()
            if str(target or "").strip() and str(source or "").strip()
        } if isinstance(raw.get("group_field_map"), dict) else {}
        hierarchy_fields = list(dict.fromkeys([
            "id",
            *hierarchy_field_keys.values(),
            *group_field_map.values(),
        ]))
        hierarchy_fields = [name for name in hierarchy_fields if name]
        hierarchy_meta = {}
        if navigation_mode != "sheet_groups":
            try:
                hierarchy = self.env[hierarchy_model]
                can_read = hierarchy.check_access_rights("read", raise_exception=False)
                hierarchy_meta = hierarchy.fields_get(hierarchy_fields) if can_read else {}
            except Exception:
                hierarchy_meta = {}
        if navigation_mode != "sheet_groups" and any(name != "id" and name not in hierarchy_meta for name in hierarchy_fields):
            tree["collection_presentation"] = {
                **presentation,
                "enabled": False,
                "reason_code": "WORKSHEET_HIERARCHY_FIELDS_INVALID",
            }
            return

        columns_schema = tree.get("columns_schema") if isinstance(tree.get("columns_schema"), list) else []
        excluded_fields = {
            str(value or "").strip()
            for value in raw.get("exclude_fields") or []
            if str(value or "").strip()
        }
        column_widths = raw.get("column_widths") if isinstance(raw.get("column_widths"), dict) else {}
        column_precisions = raw.get("column_precisions") if isinstance(raw.get("column_precisions"), dict) else {}
        def worksheet_precision(name):
            value = column_precisions.get(name)
            try:
                return max(0, min(8, int(value))) if value is not None else None
            except (TypeError, ValueError):
                return None
        columns = []
        for row in columns_schema:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
            if not name or name in excluded_fields:
                continue
            try:
                width = int(column_widths.get(name) or 120)
            except (TypeError, ValueError):
                width = 120
            precision = worksheet_precision(name)
            digits = descriptor.get("digits")
            if not isinstance(digits, (list, tuple)) or len(digits) != 2:
                digits = None
            currency_field = str(descriptor.get("currency_field") or "").strip()
            temporal = descriptor.get("temporal")
            columns.append({
                "field": name,
                "label": str(row.get("label") or row.get("string") or descriptor.get("string") or name).strip(),
                "type": str(descriptor.get("type") or "").strip(),
                "selection": descriptor.get("selection") if isinstance(descriptor.get("selection"), list) else [],
                "align": "right" if descriptor.get("type") in {"integer", "float", "monetary"} else "left",
                "width": max(44, min(480, width)),
                **({"precision": precision} if precision is not None else {}),
                **({"digits": list(digits)} if digits else {}),
                **({"currency_field": currency_field} if currency_field else {}),
                **({"temporal": temporal} if isinstance(temporal, dict) else {}),
            })

        raw_tabs = raw.get("tabs") if isinstance(raw.get("tabs"), list) else []
        tabs = []
        tab_fields = []
        for index, raw_tab in enumerate(raw_tabs):
            tab = raw_tab if isinstance(raw_tab, dict) else {}
            rows = []
            for field_name in tab.get("fields") or []:
                name = str(field_name or "").strip()
                descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
                if not name or not descriptor:
                    continue
                precision = worksheet_precision(name)
                temporal = descriptor.get("temporal")
                rows.append({
                    "field": name,
                    "label": str(descriptor.get("string") or name).strip(),
                    "type": str(descriptor.get("type") or "").strip(),
                    "selection": descriptor.get("selection") if isinstance(descriptor.get("selection"), list) else [],
                    **({"precision": precision} if precision is not None else {}),
                    **({"digits": list(descriptor.get("digits"))} if isinstance(descriptor.get("digits"), (list, tuple)) and len(descriptor.get("digits")) == 2 else {}),
                    **({"currency_field": str(descriptor.get("currency_field") or "").strip()} if str(descriptor.get("currency_field") or "").strip() else {}),
                    **({"temporal": temporal} if isinstance(temporal, dict) else {}),
                })
                tab_fields.append(name)
            if rows:
                tabs.append({
                    "key": str(tab.get("key") or "tab_%s" % index).strip(),
                    "label": str(tab.get("label") or "").strip(),
                    "fields": rows,
                })

        navigation_groups = []
        for index, value in enumerate(raw.get("navigation_groups") or []):
            group = value if isinstance(value, dict) else {}
            field_name = str(group.get("field") or "").strip()
            if not field_name or field_name not in fields_map:
                continue
            navigation_groups.append({
                "field": field_name,
                "label": str(group.get("label") or fields_map[field_name].get("string") or field_name).strip(),
                "empty_label": str(group.get("empty_label") or _("未分类")).strip(),
            })
        if navigation_mode == "sheet_groups" and not navigation_groups:
            tree["collection_presentation"] = {
                **presentation,
                "enabled": False,
                "reason_code": "WORKSHEET_NAVIGATION_GROUPS_INVALID",
            }
            return

        read_fields = ["id"]
        if binding_field and binding_field in fields_map:
            read_fields.append(binding_field)
        for name in [*(column["field"] for column in columns), *tab_fields, *(row["field"] for row in navigation_groups)]:
            if name in fields_map and name not in read_fields:
                read_fields.append(name)
        for field in [*columns, *(field for tab in tabs for field in tab["fields"])]:
            currency_field = str(field.get("currency_field") or "").strip()
            if currency_field in fields_map and currency_field not in read_fields:
                read_fields.append(currency_field)
        row_kind_field = str(raw.get("row_kind_field") or "").strip()
        if row_kind_field and row_kind_field in fields_map and row_kind_field not in read_fields:
            read_fields.append(row_kind_field)

        native_toolbar = tree.get("toolbar") if isinstance(tree.get("toolbar"), dict) else {}
        actions = [dict(row) for row in native_toolbar.get("header") or [] if isinstance(row, dict)]
        try:
            visible_menu_ids = {int(value) for value in self.env["ir.ui.menu"]._visible_menu_ids()}
        except Exception:
            visible_menu_ids = set()
        for action_row in actions:
            try:
                target_action_id = int(action_row.get("action_id") or 0)
            except (TypeError, ValueError):
                target_action_id = 0
            if target_action_id <= 0 or not visible_menu_ids:
                continue
            target_menu = self.env["ir.ui.menu"].search(
                [
                    ("id", "in", sorted(visible_menu_ids)),
                    ("action", "=", "ir.actions.act_window,%s" % target_action_id),
                ],
                order="sequence,id",
                limit=1,
            )
            if target_menu:
                action_row["menu_id"] = int(target_menu.id)
                action_row["route"] = "/a/%s?menu_id=%s" % (target_action_id, int(target_menu.id))

        head = data.get("head") if isinstance(data.get("head"), dict) else {}
        # The default worksheet query keeps its action scope; adjacent Odoo domain
        # expressions are implicitly ANDed by normalize_domain.
        action_domain = data.get("domain") if isinstance(data.get("domain"), list) else []
        query_context = deepcopy(effective_context)
        labels = raw.get("labels") if isinstance(raw.get("labels"), dict) else {}
        try:
            variance_tolerance = max(0.0, float(raw.get("variance_tolerance") or 0.0))
        except (TypeError, ValueError):
            variance_tolerance = 0.0
        tree["collection_presentation"] = {
            **presentation,
            "enabled": True,
            "config": {
                "title": str(head.get("title") or "").strip(),
                "actions": actions,
                "hierarchy": {
                    "navigation_mode": navigation_mode,
                    "navigation_groups": navigation_groups,
                    "model": hierarchy_model,
                    "fields": hierarchy_fields,
                    **hierarchy_field_keys,
                    "tree_column": str(raw.get("tree_column") or "").strip(),
                    "navigation_title": str(raw.get("navigation_title") or "").strip(),
                    "leaf_values": [str(value) for value in raw.get("leaf_values") or []],
                    "group_field_map": group_field_map,
                    "domain": raw.get("hierarchy_domain") if isinstance(raw.get("hierarchy_domain"), list) else [],
                    "order": str(raw.get("hierarchy_order") or "id asc").strip(),
                    "navigation_depth": max(1, int(raw.get("navigation_depth") or 4)),
                },
                "sheet": {
                    "model": str(head.get("model") or "").strip(),
                    "fields": read_fields,
                    "columns": columns,
                    "page_size": worksheet_page_size,
                    "binding_field": binding_field,
                    "ordinal_field": str(raw.get("ordinal_field") or "").strip(),
                    "presentation_mode": str(raw.get("presentation_mode") or "hierarchy").strip(),
                    "row_kind_field": row_kind_field,
                    "item_values": [str(value) for value in raw.get("item_values") or []],
                    "heading_values": [str(value) for value in raw.get("heading_values") or []],
                    "summary_values": [str(value) for value in raw.get("summary_values") or []],
                    "variance_field": str(raw.get("variance_field") or "").strip(),
                    "variance_tolerance": variance_tolerance,
                    "blank_fields_by_kind": {
                        str(kind): [str(field) for field in fields or []]
                        for kind, fields in (raw.get("blank_fields_by_kind") or {}).items()
                        if isinstance(fields, (list, tuple))
                    } if isinstance(raw.get("blank_fields_by_kind"), dict) else {},
                    "domain": deepcopy(action_domain + (raw.get("sheet_domain") if isinstance(raw.get("sheet_domain"), list) else [])),
                    "context": query_context,
                    # A domain tab is an authored, complete alternative scope, not an
                    # amendment to the default one: the frontend replaces sheet.domain
                    # with the tab domain.  Concatenating the action scope here would
                    # contradict tabs that deliberately step outside it, such as the
                    # BOQ "编制中版本" tab whose domain excludes published versions.
                    "domain_tabs": [
                        {
                            "key": str(tab.get("key") or "").strip(),
                            "label": str(tab.get("label") or tab.get("key") or "").strip(),
                            "domain": deepcopy(tab.get("domain") if isinstance(tab.get("domain"), list) else []),
                        }
                        for tab in (raw.get("sheet_domain_tabs") or [])
                        if isinstance(tab, dict) and str(tab.get("key") or "").strip()
                    ],
                    "order": str(raw.get("sheet_order") or tree.get("order") or tree.get("default_order") or "id asc").strip(),
                },
                "detail": {"tabs": tabs},
                "labels": {
                    "surface_aria": str(labels.get("surface_aria") or head.get("title") or "worksheet").strip(),
                    "search_placeholder": str(labels.get("search_placeholder") or _("请输入关键词")).strip(),
                    "search": str(labels.get("search") or _("搜索")).strip(),
                    "all": str(labels.get("all") or _("全部")).strip(),
                    "empty": str(labels.get("empty") or _("暂无数据")).strip(),
                    "loading": str(labels.get("loading") or _("正在加载…")).strip(),
                    "total_prefix": str(labels.get("total_prefix") or _("共")).strip(),
                    "total_suffix": str(labels.get("total_suffix") or _("条")).strip(),
                    "select_hint": str(labels.get("select_hint") or _("请选择一行查看属性")).strip(),
                    "expand_all": str(labels.get("expand_all") or _("全部展开")).strip(),
                    "collapse_all": str(labels.get("collapse_all") or _("全部折叠")).strip(),
                    "resize_navigation": str(labels.get("resize_navigation") or _("调整导航宽度")).strip(),
                    "resize_detail": str(labels.get("resize_detail") or _("调整属性区高度")).strip(),
                },
            },
        }

    @staticmethod
    def _action_visible_in_render_profile(action: dict, profile: str) -> bool:
        """Consume parser/config scope; never infer scope from action kind or name."""
        if not isinstance(action, dict):
            return False
        normalized = str(profile or "").strip().lower()
        if normalized in {"read", "view"}:
            normalized = "readonly"
        raw_profiles = action.get("visible_profiles")
        if not isinstance(raw_profiles, list) or not raw_profiles:
            # Existing records may carry old projections.  Create is the only
            # profile where displaying an unscoped record action can execute
            # against a non-existent record, so it fails closed.
            return normalized != "create"
        profiles = {
            str(value or "").strip().lower()
            for value in raw_profiles
            if str(value or "").strip()
        }
        return normalized in profiles

    def _filter_render_profile_actions(self, rows, *, profile: str, record_id=None):
        if not isinstance(rows, list):
            return []
        if not profile:
            return rows
        return [
            row for row in rows
            if isinstance(row, dict) and self._action_visible_in_render_profile(row, profile)
        ]

    def _filter_render_profile_layout_nodes(self, nodes, *, profile: str, record_id=None):
        if not isinstance(nodes, list):
            return []
        if not profile:
            return nodes
        child_keys = ("children", "pages", "tabs", "nodes", "items")
        out = []
        for node in nodes:
            if not isinstance(node, dict):
                out.append(node)
                continue
            node_type = str(node.get("type") or node.get("containerType") or "").strip().lower()
            action = node.get("action") if isinstance(node.get("action"), dict) else {}
            button_payload = dict(action)
            if node.get("buttonType"):
                button_payload["buttonType"] = node.get("buttonType")
            if node.get("name") and "name" not in button_payload:
                button_payload["name"] = node.get("name")
            if node_type == "button" and not self._action_visible_in_render_profile(button_payload, profile):
                continue
            copied = dict(node)
            for key in child_keys:
                children = copied.get(key)
                if isinstance(children, list):
                    copied[key] = self._filter_render_profile_layout_nodes(
                        children,
                        profile=profile,
                        record_id=record_id,
                    )
            out.append(copied)
        return out

    def _apply_render_profile_action_visibility(self, data: dict, *, render_profile: str = "", record_id=None) -> None:
        if not isinstance(data, dict):
            return
        profile = str(render_profile or data.get("render_profile") or "").strip().lower()
        if profile in {"read", "view"}:
            profile = "readonly"
        if profile not in {"create", "edit", "readonly"}:
            return
        data["buttons"] = self._filter_render_profile_actions(data.get("buttons"), profile=profile, record_id=record_id)
        toolbar = data.get("toolbar") if isinstance(data.get("toolbar"), dict) else {}
        for key in ("header", "sidebar", "footer"):
            toolbar[key] = self._filter_render_profile_actions(toolbar.get(key), profile=profile, record_id=record_id)
        data["toolbar"] = toolbar if isinstance(toolbar, dict) else {"header": [], "sidebar": [], "footer": []}
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        for key in ("header_buttons", "button_box", "stat_buttons", "business_actions"):
            form[key] = self._filter_render_profile_actions(form.get(key), profile=profile, record_id=record_id)
        form["layout"] = self._filter_render_profile_layout_nodes(form.get("layout"), profile=profile, record_id=record_id)
        views["form"] = form
        data["views"] = views

    def _remove_layout_field(self, raw, field_name: str):
        if isinstance(raw, list):
            return [
                item
                for item in (self._remove_layout_field(item, field_name) for item in raw)
                if item is not None
            ]
        if not isinstance(raw, dict):
            return raw
        node_name = str(raw.get("name") or "").strip()
        node_type = str(raw.get("type") or raw.get("kind") or "").strip().lower()
        if node_name == field_name and (node_type == "field" or raw.get("fieldInfo") or raw.get("field_info")):
            return None
        copied = dict(raw)
        for key in ("children", "pages", "tabs", "nodes", "items", "layout"):
            if key in copied:
                copied[key] = self._remove_layout_field(copied.get(key), field_name)
        return copied

    def _remove_field_from_groups(self, rows, field_name: str):
        if not isinstance(rows, list):
            return rows
        out = []
        for row in rows:
            if not isinstance(row, dict):
                out.append(row)
                continue
            copied = dict(row)
            fields = copied.get("fields")
            if isinstance(fields, list):
                copied["fields"] = [item for item in fields if str(item or "").strip() != field_name]
            out.append(copied)
        return out

    def _normalize_model_specific_form_contract(self, data: dict, *, model_name: str = "") -> None:
        if not isinstance(data, dict):
            return
        model = str(model_name or "").strip()
        fields_map = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        payload = call_extension_hook_first(
            self.env,
            "smart_core_model_specific_form_contract_policy",
            self.env,
            {"model": model, "fields": fields_map, "data": data},
        )
        if not isinstance(payload, dict):
            return
        remove_fields = [
            str(item or "").strip()
            for item in (payload.get("remove_fields") if isinstance(payload.get("remove_fields"), list) else [])
            if str(item or "").strip()
        ]
        if not remove_fields:
            return
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        for field_name in remove_fields:
            form["layout"] = self._remove_layout_field(form.get("layout"), field_name)
        views["form"] = form
        data["views"] = views
        for field_name in remove_fields:
            data["field_groups"] = self._remove_field_from_groups(data.get("field_groups"), field_name)
        policy = data.get("business_form_policy") if isinstance(data.get("business_form_policy"), dict) else {}
        if policy:
            policy["layout_fields"] = [
                item for item in (policy.get("layout_fields") or []) if str(item or "").strip() not in remove_fields
            ]
            policy["fields"] = [
                item
                for item in (policy.get("fields") or [])
                if not isinstance(item, dict) or str(item.get("name") or item.get("field") or "").strip() not in remove_fields
            ]
            data["business_form_policy"] = policy

    def _json_value(self, raw, default):
        if isinstance(raw, type(default)):
            return raw
        if not isinstance(raw, str) or not raw.strip():
            return default
        try:
            parsed = json.loads(raw)
        except Exception:
            return default
        return parsed if isinstance(parsed, type(default)) else default

    def _business_category_from_context(self, data: dict, model_name: str):
        if "sc.business.category" not in self.env:
            return None
        context = data.get("context") if isinstance(data.get("context"), dict) else {}
        code = str(
            context.get("default_business_category_code")
            or context.get("current_business_category_code")
            or ""
        ).strip()
        if not code:
            return None
        try:
            category_model = self.env["sc.business.category"].sudo()
            direct_category = category_model.search(
                [("code", "=", code), ("target_model", "=", model_name)],
                limit=1,
            )
            if direct_category:
                return direct_category

            payload = call_extension_hook_first(
                self.env,
                "smart_core_business_category_policy_bindings",
                self.env,
                {"entry_model": model_name, "category_code": code},
            )
            bindings = payload.get("bindings") if isinstance(payload, dict) else None
            if not isinstance(bindings, list):
                return None
            target_models = {
                str(row.get("policy_target_model") or "").strip()
                for row in bindings
                if isinstance(row, dict)
                and str(row.get("entry_model") or "").strip() == model_name
                and str(row.get("category_code") or "").strip() == code
                and str(row.get("policy_target_model") or "").strip()
            }
            if len(target_models) != 1:
                if target_models:
                    _logger.warning(
                        "ambiguous business category policy binding model=%s code=%s targets=%s",
                        model_name,
                        code,
                        sorted(target_models),
                    )
                return None
            bound_categories = category_model.search(
                [
                    ("code", "=", code),
                    ("target_model", "=", next(iter(target_models))),
                ],
                limit=2,
            )
            if len(bound_categories) != 1:
                _logger.warning(
                    "business category policy binding did not resolve uniquely model=%s code=%s count=%s",
                    model_name,
                    code,
                    len(bound_categories),
                )
                return None
            return bound_categories
        except Exception:
            _logger.exception("business category form policy lookup failed model=%s code=%s", model_name, code)
            return None

    def _form_policy_field_policies(self, form_policy: dict, fields_map: dict) -> dict:
        policies = {}
        for row in form_policy.get("fields") if isinstance(form_policy.get("fields"), list) else []:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            if not name or name not in fields_map:
                continue
            policies[name] = row
        return policies

    def _form_policy_field_labels(self, form_policy: dict, fields_map: dict) -> dict:
        labels = {}
        for name, row in self._form_policy_field_policies(form_policy, fields_map).items():
            label = str(row.get("label") or row.get("string") or "").strip()
            if label:
                labels[name] = label
        return labels

    @staticmethod
    def _normalize_render_profile(profile: str) -> str:
        normalized = str(profile or "").strip().lower()
        if normalized in {"read", "view"}:
            return "readonly"
        return normalized if normalized in {"create", "edit", "readonly"} else ""

    @classmethod
    def _form_policy_profiles_match(cls, profiles, render_profile: str) -> bool:
        if not isinstance(profiles, list) or not profiles:
            return False
        normalized_profiles = {
            cls._normalize_render_profile(str(item or "").strip())
            for item in profiles
            if str(item or "").strip()
        }
        normalized_profiles.discard("")
        profile = cls._normalize_render_profile(render_profile)
        if profile:
            return profile in normalized_profiles
        return bool(normalized_profiles & {"create", "edit"})

    @classmethod
    def _form_policy_required_names_for_profile(cls, form_policy: dict, fields_map: dict, render_profile: str) -> list[str]:
        required = []
        for name in form_policy.get("required_fields") if isinstance(form_policy.get("required_fields"), list) else []:
            field_name = str(name or "").strip()
            if field_name and field_name in fields_map and field_name not in required:
                required.append(field_name)
        for row in form_policy.get("fields") if isinstance(form_policy.get("fields"), list) else []:
            if not isinstance(row, dict):
                continue
            field_name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            if (
                field_name
                and field_name in fields_map
                and field_name not in required
                and cls._form_policy_profiles_match(row.get("required_profiles"), render_profile)
            ):
                required.append(field_name)
        return required

    @classmethod
    def _apply_form_policy_required_marker(
        cls,
        descriptor: dict,
        field_policy: dict,
        render_profile: str,
        *,
        required_field_names: set[str] | None = None,
        field_name: str = "",
    ) -> None:
        if not isinstance(descriptor, dict):
            return
        required_by_list = field_name and required_field_names is not None and field_name in required_field_names
        required_by_profile = cls._form_policy_profiles_match(field_policy.get("required_profiles"), render_profile)
        if required_by_list or required_by_profile:
            descriptor["required"] = True
            descriptor["source_required"] = True

    def _form_policy_one2many_subview(self, name: str, descriptor: dict, field_policy: dict | None = None) -> dict:
        field_policy = field_policy if isinstance(field_policy, dict) else {}
        columns_raw = (
            field_policy.get("one2many_columns")
            or field_policy.get("columns")
            or field_policy.get("subview_columns")
            or []
        )
        columns = [
            str(column or "").strip()
            for column in columns_raw
            if str(column or "").strip()
        ] if isinstance(columns_raw, list) else []
        if not columns:
            return {}
        relation = str((descriptor or {}).get("relation") or "").strip()
        if not relation or relation not in self.env:
            return {}
        try:
            relation_fields = self.env[relation].sudo().fields_get(columns)
        except Exception:
            _logger.debug("business category one2many subview metadata skipped field=%s relation=%s", name, relation, exc_info=True)
            relation_fields = {}
        column_nodes = []
        for column in columns:
            meta = relation_fields.get(column) if isinstance(relation_fields.get(column), dict) else {}
            if not meta:
                continue
            temporal = project_declared_field_temporal(meta.get("type"))
            column_nodes.append({
                "name": column,
                "label": str(meta.get("string") or column).strip() or column,
                "string": str(meta.get("string") or column).strip() or column,
                "ttype": str(meta.get("type") or "char").strip() or "char",
                "required": bool(meta.get("required")),
                "readonly": bool(meta.get("readonly")),
                **({"selection": meta.get("selection")} if isinstance(meta.get("selection"), list) else {}),
                **({"temporal": temporal} if temporal else {}),
            })
        if not column_nodes:
            return {}
        return {
            "tree": {
                "columns": column_nodes,
            },
            "policies": {
                "can_create": True,
                "can_write": True,
                "can_delete": True,
                "ui_labels": {
                    "add_row": "添加行",
                },
            },
        }

    def _make_form_policy_field_node(
        self,
        name: str,
        fields_map: dict,
        field_labels: dict | None = None,
        field_policies: dict | None = None,
        render_profile: str = "",
        required_field_names: set[str] | None = None,
    ) -> dict:
        descriptor = dict(fields_map.get(name) if isinstance(fields_map.get(name), dict) else {})
        field_policy = (field_policies or {}).get(name) if isinstance((field_policies or {}).get(name), dict) else {}
        self._apply_form_policy_required_marker(
            descriptor,
            field_policy,
            render_profile,
            required_field_names=required_field_names,
            field_name=name,
        )
        labels = field_labels if isinstance(field_labels, dict) else {}
        label = str(labels.get(name) or (descriptor or {}).get("string") or (descriptor or {}).get("label") or name).strip()
        node = {"type": "field", "name": name}
        from odoo.addons.smart_core.utils.native_field_descriptor import project_native_field_descriptor
        field_info = project_native_field_descriptor(
            name,
            descriptor,
            label=label,
            widget=str(descriptor.get("widget") or ""),
        )
        if label:
            node["string"] = label
            node["label"] = label
            field_info["label"] = label
        subview = self._form_policy_one2many_subview(name, descriptor, field_policy)
        if subview:
            field_info["subview"] = subview
        if len(field_info) > 1 or subview:
            node["fieldInfo"] = field_info
        return node

    @staticmethod
    def _has_explicit_user_form_layout(data: dict) -> bool:
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        layout = form.get("layout")
        user_layout_names = {
            "sc_custom_partner_flat_fields",
            "sc_custom_user_flat_fields",
        }

        def visit(node):
            if isinstance(node, dict):
                if str(node.get("name") or "").strip() in user_layout_names:
                    return True
                return any(visit(value) for value in node.values())
            if isinstance(node, list):
                return any(visit(item) for item in node)
            return False

        return visit(layout)

    @staticmethod
    def _has_authoritative_native_form_layout(data: dict) -> bool:
        """Return whether the form already carries parsed native occurrences.

        Business-category policy is semantic metadata.  It may describe fields
        and groups, but it must not replace an Odoo-native layout or manufacture
        field nodes without native occurrence identity.
        """
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        layout = form.get("layout")

        def visit(node):
            if isinstance(node, dict):
                if str(node.get("type") or "").strip().lower() == "field":
                    locator = str(
                        node.get("native_locator")
                        or node.get("nativeLocator")
                        or ""
                    ).strip()
                    occurrence = node.get("occurrence_index")
                    if occurrence is None:
                        occurrence = node.get("occurrenceIndex")
                    if locator and isinstance(occurrence, int) and not isinstance(occurrence, bool) and occurrence > 0:
                        return True
                return any(visit(value) for value in node.values())
            if isinstance(node, list):
                return any(visit(item) for item in node)
            return False

        return visit(layout)

    def _inject_business_category_form_policy(self, data: dict, *, model_name: str, render_profile: str = "") -> None:
        if not isinstance(data, dict) or not model_name:
            return
        category = self._business_category_from_context(data, model_name)
        if not category:
            return
        form_policy = self._json_value(getattr(category, "form_policy_json", "{}") or "{}", {})
        required_fields = self._json_value(getattr(category, "required_fields_json", "[]") or "[]", [])
        if not form_policy and not required_fields:
            return
        fields_map = dict(data.get("fields") if isinstance(data.get("fields"), dict) else {})
        if not fields_map:
            return
        normalized_required = [
            str(name or "").strip()
            for name in required_fields
            if str(name or "").strip() in fields_map
        ]
        if normalized_required:
            form_policy = dict(form_policy or {})
            existing_required = form_policy.get("required_fields")
            merged = []
            for name in (existing_required if isinstance(existing_required, list) else []) + normalized_required:
                field_name = str(name or "").strip()
                if field_name and field_name in fields_map and field_name not in merged:
                    merged.append(field_name)
            form_policy["required_fields"] = merged
        sections = form_policy.get("sections") if isinstance(form_policy.get("sections"), list) else []
        layout_children = []
        field_groups = []
        seen_fields = set()
        one2many_subviews = {}
        policy_field_policies = self._form_policy_field_policies(form_policy, fields_map)
        policy_field_labels = self._form_policy_field_labels(form_policy, fields_map)
        profile = self._normalize_render_profile(render_profile)
        profile_required_names = self._form_policy_required_names_for_profile(form_policy, fields_map, profile)
        profile_required_set = set(profile_required_names)
        for name in profile_required_names:
            descriptor = dict(fields_map.get(name) if isinstance(fields_map.get(name), dict) else {})
            self._apply_form_policy_required_marker(
                descriptor,
                policy_field_policies.get(name) if isinstance(policy_field_policies.get(name), dict) else {},
                profile,
                required_field_names=profile_required_set,
                field_name=name,
            )
            if descriptor:
                fields_map[name] = descriptor
        field_policies = data.get("field_policies") if isinstance(data.get("field_policies"), dict) else {}
        field_policies = dict(field_policies or {})
        for name, field_policy in policy_field_policies.items():
            policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
            policy = dict(policy or {})
            for key in ("visible_profiles", "readonly_profiles", "required_profiles"):
                if isinstance(field_policy.get(key), list):
                    policy[key] = list(field_policy.get(key) or [])
            if name in profile_required_set:
                policy["source_required"] = True
            if policy:
                field_policies[name] = policy
        for name in profile_required_names:
            policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
            policy = dict(policy or {})
            policy["source_required"] = True
            field_policies[name] = policy
        if field_policies:
            data["field_policies"] = field_policies

        validation_rules = data.get("validation_rules") if isinstance(data.get("validation_rules"), list) else []
        existing_required_rules = {
            str(row.get("field") or "").strip()
            for row in validation_rules
            if isinstance(row, dict) and str(row.get("code") or "").strip().upper() == "REQUIRED"
        }
        for name in profile_required_names:
            if name in existing_required_rules:
                continue
            validation_rules.append({
                "code": "REQUIRED",
                "field": name,
                "source": "sc.business.category.form_policy_json",
                "when_profiles": ["create", "edit"],
            })
            existing_required_rules.add(name)
        if validation_rules:
            data["validation_rules"] = validation_rules
        for index, section in enumerate(sections):
            if not isinstance(section, dict):
                continue
            visible_profiles = section.get("visible_profiles")
            if isinstance(visible_profiles, list) and visible_profiles:
                allowed_profiles = {str(item).strip().lower() for item in visible_profiles if str(item).strip()}
                if profile and profile not in allowed_profiles:
                    continue
            title = str(section.get("title") or section.get("label") or section.get("name") or "").strip()
            names = []
            for raw_name in section.get("fields") if isinstance(section.get("fields"), list) else []:
                name = str(raw_name or "").strip()
                if name and name in fields_map and name not in names:
                    names.append(name)
            if not names:
                continue
            seen_fields.update(names)
            group_name = str(section.get("name") or f"business_category_section_{index + 1}").strip()
            field_nodes = [
                self._make_form_policy_field_node(
                    name,
                    fields_map,
                    policy_field_labels,
                    policy_field_policies,
                    render_profile=profile,
                    required_field_names=profile_required_set,
                )
                for name in names
            ]
            for field_node in field_nodes:
                field_name = str(field_node.get("name") or "").strip()
                field_info = field_node.get("fieldInfo") if isinstance(field_node.get("fieldInfo"), dict) else {}
                if not field_name or not field_info:
                    continue
                descriptor = dict(fields_map.get(field_name) if isinstance(fields_map.get(field_name), dict) else {})
                self._apply_form_policy_required_marker(
                    descriptor,
                    policy_field_policies.get(field_name) if isinstance(policy_field_policies.get(field_name), dict) else {},
                    profile,
                    required_field_names=profile_required_set,
                    field_name=field_name,
                )
                for key in ("type", "relation", "relation_field", "selection", "required", "readonly"):
                    if key in field_info:
                        descriptor[key] = field_info[key]
                        if key == "type":
                            descriptor.setdefault("ttype", field_info[key])
                if field_info.get("label"):
                    descriptor.setdefault("string", field_info["label"])
                    descriptor.setdefault("label", field_info["label"])
                if field_info.get("subview"):
                    one2many_subviews[field_name] = field_info["subview"]
                if descriptor:
                    fields_map[field_name] = descriptor
            layout_children.append({
                "type": "group",
                "name": group_name,
                "string": title or group_name,
                "children": field_nodes,
            })
            field_groups.append({
                "name": group_name,
                "label": title or group_name,
                "priority": int(section.get("sequence") or (index + 1) * 10),
                "collapsible": bool(section.get("collapsible", False)),
                "collapsed_by_default": bool(section.get("collapsed_by_default", False)),
                "visible_profiles": [str(item).strip() for item in visible_profiles if str(item).strip()]
                if isinstance(visible_profiles, list) else [],
                "fields": names,
            })
        if layout_children:
            views = data.get("views") if isinstance(data.get("views"), dict) else {}
            form = views.get("form") if isinstance(views.get("form"), dict) else {}
            if not (
                self._has_explicit_user_form_layout(data)
                or self._has_authoritative_native_form_layout(data)
            ):
                form["layout"] = [{
                    "type": "sheet",
                    "name": "business_category_form_sheet",
                    "children": layout_children,
                }]
            if one2many_subviews:
                subviews = form.get("subviews") if isinstance(form.get("subviews"), dict) else {}
                form["subviews"] = {**subviews, **one2many_subviews}
            views["form"] = form
            data["views"] = views
        data["fields"] = fields_map
        if field_groups:
            data["field_groups"] = field_groups
        policy_fields = form_policy.get("fields") if isinstance(form_policy.get("fields"), list) else []
        authority = business_category_policy_authority()
        data["business_form_policy"] = {
            "source": authority["source"],
            "source_status": authority["source_status"],
            "authority_layer": authority["authority_layer"],
            "authority": authority,
            "category_id": category.id,
            "category_code": str(category.code or "").strip(),
            "category_name": str(category.name or "").strip(),
            "target_model": model_name,
            "render_profile": str(render_profile or "").strip(),
            "required_fields": profile_required_names,
            "fields": policy_fields,
            "field_labels": policy_field_labels,
            # The layout field surface is a membership fact, so it must not carry
            # a set's iteration order: ``list(set(...))`` varies with the process
            # string hash seed, which made the source payload (and therefore the
            # sealed ``sourceSha256``) differ between two processes serving the
            # identical contract. Consumers read this list for membership only.
            "layout_fields": sorted(seen_fields),
        }

    def _include_configured_orchestrated_view_types(self, view_types, *, model_name="", action_id=None):
        normalized = self.normalize_view_types(view_types)
        model = str(model_name or "").strip()
        if not model:
            return normalized
        try:
            action_id_int = int(action_id or 0)
        except Exception:
            action_id_int = 0
        # The act_window is the native authority for the view family.  A list
        # request may choose tree as its active view while the same action's
        # form view still supplies generic record-detail structure.
        allowed = {"tree", "form", "kanban", "search", "pivot", "graph", "calendar", "gantt", "activity", "dashboard"}
        if action_id_int > 0 and "ir.actions.act_window" in self.env:
            try:
                native_action = self.su_env["ir.actions.act_window"].browse(action_id_int)
                if native_action.exists() and str(native_action.res_model or "").strip() == model:
                    native_types = [
                        str(spec[1] or "").strip()
                        for spec in (native_action.views or [])
                        if spec and len(spec) >= 2
                    ]
                    native_types.extend(str(native_action.view_mode or "").split(","))
                    for view_type in native_types:
                        view_type = "tree" if view_type == "list" else view_type
                        if view_type in allowed and view_type not in normalized:
                            normalized.append(view_type)
            except Exception:
                _logger.exception("include native action view types failed for model=%s action_id=%s", model, action_id_int)
        if "ui.business.config.contract" not in self.env:
            return normalized
        domain = [("model", "=", model), ("status", "=", "published")]
        if action_id_int > 0:
            domain.append(("action_id", "in", [False, action_id_int]))
        else:
            domain.append(("action_id", "=", False))
        try:
            rows = self.env["ui.business.config.contract"].sudo().search(domain)
        except Exception:
            _logger.exception("include configured orchestrated view types failed for model=%s action_id=%s", model, action_id_int)
            return normalized
        out = list(normalized)
        for row in rows:
            view_type = str(getattr(row, "view_type", "") or "").strip()
            if view_type == "list":
                view_type = "tree"
            if view_type in allowed and view_type not in out:
                out.append(view_type)
        return out

    def _inject_create_defaults(self, data, model_name="", render_profile=""):
        if str(render_profile or "").strip().lower() != "create":
            return
        model = str(model_name or "").strip()
        if not model or model not in self.env:
            return
        try:
            Model = self.env[model].with_context(**(data.get("context") or {}))
            fields_map = Model.fields_get()
            field_names = [name for name in fields_map.keys() if name not in {"id", "display_name"}]
            defaults = Model.default_get(field_names) if field_names else {}
        except Exception:
            _logger.exception("inject create defaults failed for model=%s", model)
            return
        if not isinstance(defaults, dict) or not defaults:
            return
        normalized = {}
        for name, value in defaults.items():
            meta = fields_map.get(name) or {}
            if meta.get("type") == "many2one" and value:
                try:
                    relation = str(meta.get("relation") or "").strip()
                    record = self.env[relation].browse(int(value)).exists() if relation and relation in self.env else None
                    normalized[name] = [int(value), record.display_name if record else "#%s" % value]
                except Exception:
                    normalized[name] = value
            else:
                normalized[name] = value
        data["record"] = {**(data.get("record") or {}), **normalized}

    def _resolve_action_from_payload(self, p, model):
        raw_action_id = p.get("action_id") or p.get("actionId")
        raw_action_xmlid = p.get("action_xmlid") or p.get("action_xml_id")
        if raw_action_id in (None, "", False) and not raw_action_xmlid:
            return None
        try:
            action_id = int(raw_action_id) if raw_action_id not in (None, "", False) else None
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "ACTION_IDENTITY_UNRESOLVED: invalid action_id=%r" % (raw_action_id,)
            ) from exc
        if action_id is not None and action_id <= 0:
            raise ValueError(
                "ACTION_IDENTITY_UNRESOLVED: action_id must be a positive integer"
            )

        from ..resolvers.action_resolver import ActionResolver

        resolver = ActionResolver(self.env)
        action = resolver.resolve_action(
            action_id=action_id,
            action_xmlid=raw_action_xmlid,
        )
        if not action:
            raise ValueError(
                "ACTION_IDENTITY_UNRESOLVED: action_id=%r action_xmlid=%r"
                % (raw_action_id, raw_action_xmlid)
            )
        info = resolver.as_action_info(action)
        action_type = str(info.get("type") or info.get("_name") or "").strip()
        if action_type != "ir.actions.act_window":
            raise ValueError(
                "ACTION_IDENTITY_NOT_WINDOW: action_id=%r type=%r"
                % (raw_action_id, action_type)
            )
        action_model = str(info.get("res_model") or "").strip()
        if action_model != str(model or "").strip():
            raise ValueError(
                "ACTION_IDENTITY_MODEL_MISMATCH: action_model=%r request_model=%r"
                % (action_model, model)
            )
        view_set = info.get("view_set") if isinstance(info.get("view_set"), dict) else {}
        if not view_set.get("complete"):
            raise ValueError(
                "ACTION_VIEW_SET_UNRESOLVED: action_id=%s model=%s"
                % (info.get("id"), action_model)
            )
        return info

    def _canonicalize_page_action(self, action, p, model):
        """Resolve any provided Action carrier to the authoritative identity.

        ``PageAssembler`` historically accepted both normalized dictionaries
        from ``ActionResolver`` and raw ``record.read()[0]`` dictionaries. Raw
        many2one fields are ``(id, display_name)`` tuples and are not a stable
        contract carrier. Normalize through the existing resolver and reuse a
        complete View Set; only re-read the Action when its identity is
        incomplete.
        """
        from ..resolvers.action_resolver import ActionResolver

        info = ActionResolver(self.env).as_action_info(action)
        action_type = str(info.get("type") or info.get("_name") or "").strip()
        if not info.get("exists") or action_type != "ir.actions.act_window":
            raise ValueError(
                "ACTION_IDENTITY_UNRESOLVED: provided action is not a Window Action"
            )
        action_model = str(info.get("res_model") or "").strip()
        if action_model != str(model or "").strip():
            raise ValueError(
                "ACTION_IDENTITY_MODEL_MISMATCH: action_model=%r request_model=%r"
                % (action_model, model)
            )
        view_set = info.get("view_set") if isinstance(info.get("view_set"), dict) else {}
        if view_set.get("complete"):
            return info

        identity_payload = dict(p)
        if info.get("id"):
            identity_payload["action_id"] = info.get("id")
        if info.get("xml_id"):
            identity_payload["action_xmlid"] = info.get("xml_id")
        if not (identity_payload.get("action_id") or identity_payload.get("action_xmlid")):
            raise ValueError(
                "ACTION_VIEW_SET_UNRESOLVED: provided action has no resolvable identity"
            )
        return self._resolve_action_from_payload(identity_payload, model)

    def _resolve_page_title(self, model, action=None):
        if isinstance(action, dict):
            title = str(action.get("name") or "").strip()
            if title:
                return title
        model_row = self.su_env["ir.model"].search([("model", "=", model)], limit=1)
        title = str(getattr(model_row, "name", "") or "").strip()
        return title or model

    def _inject_record_version_contract(self, data, model_name="", record_id=None, render_profile=""):
        if not isinstance(data, dict):
            return
        model = str(model_name or "").strip()
        profile = str(render_profile or data.get("render_profile") or "").strip().lower()
        if profile != "edit" or not record_id or int(record_id or 0) <= 0:
            return
        policy = {
            "enabled": True,
            "strategy": "write_date_if_match",
            "token_field": "write_date",
            "request_param": "if_match",
            "write_intent": "api.data",
            "write_operation": "write",
            "conflict_reason_code": "RECORD_VERSION_CONFLICT",
            "conflict_message": "数据已被其他操作更新，请重新加载后再保存。",
            "reload_action": "reload_record",
        }
        data["record_version"] = policy
        head = data.get("head") if isinstance(data.get("head"), dict) else {}
        head["record_version"] = dict(policy)
        data["head"] = head

    def _inject_form_ui_labels(self, data):
        if not isinstance(data, dict):
            return
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        if not form:
            return
        labels = form.get("ui_labels") if isinstance(form.get("ui_labels"), dict) else {}
        labels.setdefault("save", _("保存"))
        labels.setdefault("saving", _("保存中..."))
        labels.setdefault("discard", _("放弃"))
        labels.setdefault("reload", _("重新加载"))
        labels.setdefault("save_success", _("保存成功，已同步最新表单内容。"))
        form["ui_labels"] = labels
        attachments = form.get("attachments") if isinstance(form.get("attachments"), dict) else {}
        if attachments.get("enabled") is True:
            attachment_labels = attachments.get("ui_labels") if isinstance(attachments.get("ui_labels"), dict) else {}
            attachment_labels.setdefault("delete", _("删除"))
            attachment_labels.setdefault("delete_denied", _("当前不允许删除附件"))
            attachment_labels.setdefault("delete_failed", _("附件删除失败"))
            delete_policy = resolve_unlink_policy(self.env, "ir.attachment")
            attachments["delete"] = {
                "intent": "api.data.unlink",
                "model": "ir.attachment",
                "enabled": bool(delete_policy.get("allowed")) and str(delete_policy.get("delete_mode") or "") == "unlink",
                "delete_policy": delete_policy,
            }
            attachments["ui_labels"] = attachment_labels
            form["attachments"] = attachments
        views["form"] = form
        data["views"] = views

    def _inject_form_business_actions(self, data, model_name="", record_id=None, render_profile=""):
        if not isinstance(data, dict):
            return
        model = str(model_name or "").strip()
        profile = str(render_profile or data.get("render_profile") or "").strip().lower()
        if not model or profile not in {"", "edit", "readonly"} or not record_id or int(record_id or 0) <= 0:
            return
        payload = call_extension_hook_first(
            self.env,
            "smart_core_form_business_actions",
            self.env,
            model,
            int(record_id or 0),
            data,
        )
        if not isinstance(payload, dict):
            return
        actions = payload.get("actions") if isinstance(payload.get("actions"), list) else []
        business_workspace = payload.get("business_workspace") if isinstance(payload.get("business_workspace"), dict) else {}
        if not actions and not business_workspace:
            return
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        header_buttons = form.get("header_buttons") if isinstance(form.get("header_buttons"), list) else []
        by_method = {
            str(row.get("method") or "").strip(): row
            for row in actions
            if isinstance(row, dict) and str(row.get("method") or "").strip()
        }
        for button in header_buttons:
            if not isinstance(button, dict):
                continue
            method = str(button.get("name") or "").strip()
            action = by_method.get(method)
            if not action:
                payload_obj = button.get("payload") if isinstance(button.get("payload"), dict) else {}
                method = str(payload_obj.get("method") or "").strip()
                action = by_method.get(method)
            if not action:
                continue
            authorization_verdict = action.get("authorization_allowed")
            entitlement_evaluated = isinstance(authorization_verdict, bool)
            business_available = bool(action.get("business_available"))
            executable = bool(
                entitlement_evaluated
                and authorization_verdict
                and action.get("allowed") is True
                and action.get("enabled") is True
                and action.get("disabled") is not True
            )
            button["key"] = str(action.get("key") or button.get("key") or button.get("name") or "").strip()
            button["business_action"] = dict(action)
            button["business_available"] = business_available
            button["authorization_allowed"] = bool(authorization_verdict) if entitlement_evaluated else False
            button["entitlement_evaluated"] = entitlement_evaluated
            button["allowed"] = executable
            button["enabled"] = executable
            button["disabled"] = not executable
            source_reason = str(action.get("reason_code") or "").strip()
            button["reason_code"] = (
                source_reason
                if executable or source_reason not in {"", "OK"}
                else "ACTION_PERMISSION_UNRESOLVED"
                if not entitlement_evaluated
                else "ACTION_NOT_ALLOWED"
            )
            button["blocked_message"] = str(action.get("blocked_message") or "")
            button["warning_message"] = str(action.get("warning_message") or "")
            button["advisory_warnings"] = action.get("advisory_warnings") if isinstance(action.get("advisory_warnings"), list) else []
            button["advisory_reason_codes"] = action.get("advisory_reason_codes") if isinstance(action.get("advisory_reason_codes"), list) else []
            button["force_block_available"] = bool(action.get("force_block_available"))
            button["suggested_action"] = str(action.get("suggested_action") or "")
            button["required_role_key"] = str(action.get("required_role_key") or "")
            button["required_role_label"] = str(action.get("required_role_label") or "")
            button["handoff_required"] = bool(action.get("handoff_required"))
            button["handoff_hint"] = str(action.get("handoff_hint") or "")
            button["mutation"] = action.get("mutation") if isinstance(action.get("mutation"), dict) else {}
            button["refresh_policy"] = action.get("refresh_policy") if isinstance(action.get("refresh_policy"), dict) else {}
            if "semantic" not in button:
                button["semantic"] = "primary_action" if bool(action.get("primary")) else "secondary_action"
        form["header_buttons"] = header_buttons
        form["business_actions"] = actions
        if business_workspace:
            form["business_workspace"] = business_workspace
        attachments = payload.get("attachments") if isinstance(payload.get("attachments"), dict) else {}
        if attachments:
            current_attachments = form.get("attachments") if isinstance(form.get("attachments"), dict) else {}
            merged_attachments = dict(current_attachments)
            merged_attachments.update(attachments)
            form["attachments"] = merged_attachments
        views["form"] = form
        data["views"] = views

    def _business_config_admin_group_xmlids(self):
        hook_groups = call_extension_hook_first(
            self.env,
            "smart_core_business_config_admin_group_xmlids",
            self.env,
        )
        if isinstance(hook_groups, (list, tuple, set)):
            groups = [str(item or "").strip() for item in hook_groups if str(item or "").strip()]
            if groups:
                return groups
        try:
            raw = self.env["ir.config_parameter"].sudo().get_param(
                "smart_core.business_config_admin_group_xmlids",
                "",
            )
        except Exception:
            raw = ""
        groups = [item.strip() for item in str(raw or "").split(",") if item.strip()]
        return groups or ["smart_core.group_smart_core_business_config_admin"]

    def _business_config_form_settings_refs(self):
        refs = call_extension_hook_first(
            self.env,
            "smart_core_business_config_form_settings_refs",
            self.env,
        )
        if isinstance(refs, dict):
            action_xmlid = str(refs.get("action_xmlid") or "").strip()
            menu_xmlid = str(refs.get("menu_xmlid") or "").strip()
            if action_xmlid and menu_xmlid:
                return action_xmlid, menu_xmlid
        try:
            Config = self.env["ir.config_parameter"].sudo()
            action_xmlid = str(Config.get_param("smart_core.business_config.form_settings_action_xmlid", "") or "").strip()
            menu_xmlid = str(Config.get_param("smart_core.business_config.form_settings_menu_xmlid", "") or "").strip()
        except Exception:
            action_xmlid = ""
            menu_xmlid = ""
        return action_xmlid, menu_xmlid

    def _is_business_config_admin(self):
        for group_xmlid in self._business_config_admin_group_xmlids():
            try:
                if self.env.user.has_group(group_xmlid):
                    return True
            except Exception:
                continue
        return False

    def _ref_or_empty(self, xmlid):
        try:
            return self.env.ref(xmlid, raise_if_not_found=False)
        except Exception:
            return self.env["ir.model"].browse()

    def _inject_current_form_settings_action(self, data, model_name="", action_id=None, view_id=None, render_profile=""):
        if not isinstance(data, dict):
            return
        model = str(model_name or "").strip()
        if not model or model not in self.env:
            return
        if is_business_config_runtime_model(model) or is_product_definition_model(model):
            return
        if str(render_profile or data.get("render_profile") or "").strip().lower() not in {"create", "edit", "readonly"}:
            return
        current_action_id = int(action_id or 0)
        if current_action_id <= 0:
            return
        if not self._is_business_config_admin():
            return
        try:
            if not self.env["ui.form.field.policy"].check_access_rights("create", raise_exception=False):
                return
        except Exception:
            return
        model_rec = self.su_env["ir.model"].search([("model", "=", model)], limit=1)
        if not model_rec or model_rec.transient:
            return
        settings_action_xmlid, settings_menu_xmlid = self._business_config_form_settings_refs()
        if not settings_action_xmlid or not settings_menu_xmlid:
            return
        settings_action = self._ref_or_empty(settings_action_xmlid)
        settings_menu = self._ref_or_empty(settings_menu_xmlid)
        if not settings_action or not settings_action.exists() or not settings_menu or not settings_menu.exists():
            return
        current_view_id = int(view_id or 0)
        action = {
            "key": BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_SETTINGS,
            "label": "表单设置",
            "kind": "client",
            "level": "header",
            "selection": "none",
            "allowed": True,
            "enabled": True,
            "disabled": False,
            # This local-mode entry is emitted only after administrator and
            # configuration ACL checks above. Preserve that verdict in V2.
            "entitlement_evaluated": True,
            "authorization_allowed": True,
            "business_available": True,
            "semantic": "secondary_action",
            "intent": "ui.local_mode",
            "trigger": "click",
            "sourceWidgetId": "page.header",
            "target_scope": "page",
            "visible_profiles": ["create", "edit", "readonly"],
            "payload": {
                "mode": BUSINESS_CONFIG_MODES["form_field"],
                "toggle": True,
            },
            "target": {
                "mode": BUSINESS_CONFIG_MODES["form_field"],
                "toggle": True,
            },
            "target_model": BUSINESS_CONFIG_AUTHORITIES["form_field_policy"],
            "context": {
                "source": "current_form_contract",
                "source_model": model,
                "source_action_id": current_action_id,
            },
            "source_authority": {
                "kind": self.SOURCE_KIND,
                "authorities": [
                    BUSINESS_CONFIG_AUTHORITIES["contract"],
                    BUSINESS_CONFIG_AUTHORITIES["contract_version"],
                    BUSINESS_CONFIG_AUTHORITIES["form_field_policy"],
                    "ir.actions.act_window",
                    "ir.ui.menu",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "owner_layer": BUSINESS_CONFIG_OWNER_LAYER,
            },
        }
        buttons = data.get("buttons") if isinstance(data.get("buttons"), list) else []
        buttons = [row for row in buttons if not (isinstance(row, dict) and row.get("key") == action["key"])]
        buttons.append(action)
        data["buttons"] = buttons
        toolbar = data.get("toolbar") if isinstance(data.get("toolbar"), dict) else {}
        header = toolbar.get("header") if isinstance(toolbar.get("header"), list) else []
        header = [row for row in header if not (isinstance(row, dict) and row.get("key") == action["key"])]
        header.append(action)
        toolbar["header"] = header
        toolbar.setdefault("sidebar", [])
        toolbar.setdefault("footer", [])
        data["toolbar"] = toolbar
        self._inject_current_form_settings_action_rules(
            data,
            model=model,
            model_rec=model_rec,
            action_id=current_action_id,
            view_id=current_view_id,
        )
        governance = data.get("governance") if isinstance(data.get("governance"), dict) else {}
        governance[BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_SETTINGS] = {
            "enabled": True,
            "model": model,
            "model_label": model_rec.name,
            "model_id": int(model_rec.id),
            "action_id": current_action_id,
            "view_id": current_view_id if current_view_id > 0 else False,
            "settings_action_id": int(settings_action.id),
            "settings_menu_id": int(settings_menu.id),
            "config_source": BUSINESS_CONFIG_AUTHORITIES["contract"],
            "owner_layer": BUSINESS_CONFIG_OWNER_LAYER,
        }
        data["governance"] = governance

    def _inject_current_form_settings_action_rules(self, data, *, model, model_rec, action_id, view_id):
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        if not fields:
            return
        mode = BUSINESS_CONFIG_MODES["form_field"]
        low_code_mode = BUSINESS_CONFIG_MODES["lowcode"]
        config_summary = self._current_view_orchestration_config_summary(
            model=model,
            view_type="form",
            action_id=action_id,
            view_id=view_id,
        )
        action_rows = [
            {
                "key": BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_ADD_CUSTOM_FIELD,
                "label": "添加字段",
                "kind": "intent",
                "intent": FORM_FIELD_CONFIG_INTENTS["custom_field_create"],
                "trigger": "click",
                "sourceWidgetId": "mode.%s" % mode,
                "target_scope": "mode",
                "target": {
                    "mode": mode,
                    "success_message": "字段已添加",
                    "params": {
                        "model": model,
                        "action_id": int(action_id or 0),
                        "view_id": int(view_id or 0),
                        "view_type": "form",
                    },
                    "prompt_schema": {
                        "fields": [
                            {"name": "label", "label": "字段标题", "type": "char", "required": True},
                            {
                                "name": "ttype",
                                "label": "字段类型",
                                "type": "selection",
                                "required": True,
                                "default": "char",
                                "options": [
                                    {"value": "char", "label": "单行文本"},
                                    {"value": "text", "label": "多行文本"},
                                    {"value": "integer", "label": "整数"},
                                    {"value": "float", "label": "小数"},
                                    {"value": "boolean", "label": "是/否"},
                                    {"value": "date", "label": "日期"},
                                    {"value": "datetime", "label": "日期时间"},
                                    {"value": "html", "label": "富文本"},
                                ],
                            },
                        ],
                    },
                },
            },
            {
                "key": BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_ORDER_SAVE,
                "label": "保存表单设置",
                "kind": "intent",
                "intent": BUSINESS_CONFIG_INTENTS["lowcode_apply"],
                "trigger": "submit",
                "sourceWidgetId": "mode.%s" % mode,
                "target_scope": "mode",
                "target": {
                    "mode": mode,
                    "low_code_mode": low_code_mode,
                    "success_message": "字段顺序已更新",
                    "params": {
                        "model": model,
                        "action_id": int(action_id or 0),
                        "view_id": int(view_id or 0),
                        "view_type": "form",
                    },
                },
            },
        ]
        policy_rows = self.su_env["ui.form.field.policy"]._effective_policies(
            model,
            action_id=int(action_id or 0),
            view_id=int(view_id or 0),
            user=self.env.user,
        )
        policy_by_field = {
            str(policy.field_name or "").strip(): policy
            for policy in policy_rows
            if str(policy.field_name or "").strip()
        }
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form_view = views.get("form") if isinstance(views.get("form"), dict) else {}
        layout_field_names = set()
        layout_field_names.update(self._collect_layout_field_names(data.get("layout")))
        layout_field_names.update(self._collect_layout_field_names(form_view.get("layout")))
        layout_field_names.update(str(name or "").strip() for name in fields.keys() if str(name or "").strip())
        eligible_names = sorted(set(layout_field_names) | set(policy_by_field.keys()))
        if not eligible_names:
            return
        field_rows = self.su_env["ir.model.fields"].search([
            ("model", "=", model),
            ("name", "in", sorted(eligible_names)),
            ("ttype", "!=", "binary"),
        ])
        field_by_name = {field.name: field for field in field_rows}
        ordered_names = sorted(
            eligible_names,
            key=lambda name: (
                int((policy_by_field.get(name).sequence if policy_by_field.get(name) else 100) or 100),
                name,
            ),
        )
        for field_name in ordered_names:
            meta = fields.get(field_name) if isinstance(fields.get(field_name), dict) else {}
            field = field_by_name.get(field_name)
            if not field:
                continue
            label = str((meta or {}).get("string") or (meta or {}).get("label") or field.field_description or field_name).strip()
            policy = policy_by_field.get(field_name)
            current_visible = bool(policy.visible) if policy else True
            base_params = {
                "model": model,
                "model_id": int(model_rec.id),
                "field_name": field_name,
                "label": label,
                "action_id": int(action_id or 0),
                "view_id": int(view_id or 0),
                "view_type": "form",
            }
            for visible, value, label_text in ((True, "show", "显示"), (False, "hide", "隐藏")):
                action_rows.append({
                    "key": "current_form_field_%s_%s" % (field_name, value),
                    "label": "%s%s" % (label_text, label),
                    "kind": "intent",
                    "intent": FORM_FIELD_CONFIG_INTENTS["policy_set"],
                    "trigger": "change",
                    "sourceWidgetId": "field.%s" % field_name,
                    "target_scope": "widget",
                    "target": {
                        "mode": mode,
                        "success_message": "字段配置已更新",
                        "control": {
                            "type": "radio",
                            "name": "field_visibility",
                            "value": value,
                            "label": label_text,
                            "checked": bool(visible) == current_visible,
                        },
                        "params": {
                            **base_params,
                            "visible": bool(visible),
                        },
                    },
                })
        groups = data.get("action_groups") if isinstance(data.get("action_groups"), list) else []
        group_key = BUSINESS_CONFIG_ACTION_KEY_CURRENT_FORM_FIELD_CONFIGURATION
        groups = [row for row in groups if not (isinstance(row, dict) and row.get("key") == group_key)]
        groups.append({
            "key": group_key,
            "label": "业务配置（低代码）",
            "sourceWidgetId": "mode.%s" % mode,
            "mode_aliases": [mode, low_code_mode],
            "low_code_config": {
                "enabled": True,
                "scope": "current_form",
                "capabilities": ["field_order", "field_visibility", "custom_field_create"],
                "config_source": BUSINESS_CONFIG_AUTHORITIES["contract"],
                "config_contract": config_summary,
                "legacy_overlay": BUSINESS_CONFIG_AUTHORITIES["form_field_policy"],
            },
            "actions": action_rows,
            "source_authority": {
                "kind": self.SOURCE_KIND,
                "authorities": [
                    BUSINESS_CONFIG_AUTHORITIES["contract"],
                    BUSINESS_CONFIG_AUTHORITIES["contract_version"],
                    BUSINESS_CONFIG_AUTHORITIES["form_field_policy"],
                    BUSINESS_CONFIG_AUTHORITIES["custom_field_wizard"],
                    "ir.model.fields",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "owner_layer": BUSINESS_CONFIG_OWNER_LAYER,
            },
        })
        data["action_groups"] = groups

    def _current_view_orchestration_config_summary(self, *, model, view_type, action_id, view_id):
        if "ui.business.config.contract" not in self.su_env:
            return {"available": False, "reason": "model_missing"}
        try:
            contracts = self.su_env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                model,
                view_type=view_type,
                action_id=int(action_id or 0),
                view_id=int(view_id or 0),
            )
        except Exception:
            _logger.exception("Failed to resolve view orchestration config summary for model=%s view_type=%s", model, view_type)
            return {"available": False, "reason": "resolve_failed"}
        items = []
        for rec in contracts[:5]:
            items.append({
                "id": int(rec.id),
                "name": str(rec.name or ""),
                "status": str(rec.status or ""),
                "version_no": int(rec.version_no or 1),
                "view_type": str(rec.view_type or ""),
                "action_id": int(rec.action_id or 0),
                "view_id": int(rec.view_id or 0),
                "role_key": str(rec.role_key or ""),
            })
        return {
            "available": True,
            "config_source": "ui.business.config.contract",
            "source_model": BUSINESS_CONFIG_AUTHORITIES["contract"],
            "owner_layer": "business_view_orchestration",
            "items": items,
        }

    def _collect_layout_field_names(self, raw):
        names = set()

        def visit(node):
            if isinstance(node, list):
                for item in node:
                    visit(item)
                return
            if not isinstance(node, dict):
                return
            node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
            field_name = str(node.get("name") or "").strip()
            if field_name and (node_type == "field" or node.get("fieldInfo") or node.get("field_info")):
                names.add(field_name)
            for child_key in ("children", "pages", "tabs", "nodes", "items", "layout"):
                visit(node.get(child_key))

        visit(raw)
        return names

    def _collect_layout_required_field_names(self, raw):
        names = set()

        def visit(node):
            if isinstance(node, list):
                for item in node:
                    visit(item)
                return
            if not isinstance(node, dict):
                return
            node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
            field_name = str(node.get("name") or "").strip()
            field_info = node.get("fieldInfo") if isinstance(node.get("fieldInfo"), dict) else {}
            field_info = field_info or (node.get("field_info") if isinstance(node.get("field_info"), dict) else {})
            if field_name and (node_type == "field" or field_info):
                if node.get("required") is True or field_info.get("required") is True:
                    names.add(field_name)
            for child_key in ("children", "pages", "tabs", "nodes", "items", "layout"):
                visit(node.get(child_key))

        visit(raw)
        return names

    def _mark_layout_required_field_nodes(self, raw, required_names):
        names = {
            str(name or "").strip()
            for name in (required_names or [])
            if str(name or "").strip()
        }
        if not names:
            return

        def visit(node):
            if isinstance(node, list):
                for item in node:
                    visit(item)
                return
            if not isinstance(node, dict):
                return
            node_type = str(node.get("type") or node.get("kind") or "").strip().lower()
            field_name = str(node.get("name") or "").strip()
            if field_name in names and (node_type == "field" or node.get("fieldInfo") or node.get("field_info")):
                node["required"] = True
                field_info = node.get("fieldInfo") if isinstance(node.get("fieldInfo"), dict) else {}
                field_info = dict(field_info or {})
                field_info["required"] = True
                node["fieldInfo"] = field_info
            for child_key in ("children", "pages", "tabs", "nodes", "items", "layout"):
                visit(node.get(child_key))

        visit(raw)

    @staticmethod
    def _contract_validation_required_field_names(data):
        names = set()
        validation_rules = data.get("validation_rules") if isinstance(data.get("validation_rules"), list) else []
        for row in validation_rules:
            if not isinstance(row, dict):
                continue
            if str(row.get("code") or "").strip().upper() != "REQUIRED":
                continue
            field_name = str(row.get("field") or "").strip()
            if field_name:
                names.add(field_name)
        return names

    @staticmethod
    def _contract_policy_required_field_names(data):
        names = set()
        field_policies = data.get("field_policies") if isinstance(data.get("field_policies"), dict) else {}
        for name, policy in field_policies.items():
            if not isinstance(policy, dict):
                continue
            field_name = str(name or "").strip()
            if not field_name:
                continue
            if (
                policy.get("source_required") is True
                or policy.get("required") is True
                or bool(policy.get("required_profiles") if isinstance(policy.get("required_profiles"), list) else [])
            ):
                names.add(field_name)
        return names

    def _sync_visible_form_required_markers(self, data):
        if not isinstance(data, dict):
            return
        views = data.get("views") if isinstance(data.get("views"), dict) else {}
        form = views.get("form") if isinstance(views.get("form"), dict) else {}
        if not form:
            return
        layout = form.get("layout")
        visible_fields = self._collect_layout_field_names(layout)
        if not visible_fields:
            return
        fields_map = data.get("fields") if isinstance(data.get("fields"), dict) else {}
        if not fields_map:
            return
        explicit_required = self._collect_layout_required_field_names(layout)
        validation_required = self._contract_validation_required_field_names(data)
        policy_required = self._contract_policy_required_field_names(data)
        required_names = []
        for name in sorted(visible_fields):
            descriptor = fields_map.get(name) if isinstance(fields_map.get(name), dict) else {}
            if not descriptor:
                continue
            if descriptor.get("readonly") is True:
                continue
            if (
                descriptor.get("required") is True
                or name in explicit_required
                or name in validation_required
                or name in policy_required
            ):
                required_names.append(name)
        if not required_names:
            return

        for name in required_names:
            descriptor = dict(fields_map.get(name) if isinstance(fields_map.get(name), dict) else {})
            descriptor["required"] = True
            descriptor["source_required"] = True
            fields_map[name] = descriptor
        data["fields"] = fields_map

        field_policies = data.get("field_policies") if isinstance(data.get("field_policies"), dict) else {}
        field_policies = dict(field_policies or {})
        for name in required_names:
            policy = field_policies.get(name) if isinstance(field_policies.get(name), dict) else {}
            policy = dict(policy or {})
            policy["source_required"] = True
            field_policies[name] = policy
        data["field_policies"] = field_policies

        validation_rules = data.get("validation_rules") if isinstance(data.get("validation_rules"), list) else []
        existing = {
            str(row.get("field") or "").strip()
            for row in validation_rules
            if isinstance(row, dict) and str(row.get("code") or "").strip().upper() == "REQUIRED"
        }
        for name in required_names:
            if name in existing:
                continue
            validation_rules.append({
                "code": "REQUIRED",
                "field": name,
                "source": "visible_form_required_marker",
                "when_profiles": ["create", "edit"],
            })
            existing.add(name)
        data["validation_rules"] = validation_rules
        self._mark_layout_required_field_nodes(layout, required_names)

    def _safe_model_can_read(self, model_name):
        name = str(model_name or "").strip()
        if not name:
            return True
        try:
            return bool(self.env[name].check_access_rights("read", raise_exception=False))
        except Exception:
            return True

    @staticmethod
    def _normalize_field_list(values):
        out = []
        for item in values or []:
            name = str(item or "").strip()
            if name and name not in out:
                out.append(name)
        return out

    def _extract_core_field_names(self, data):
        if not isinstance(data, dict):
            return []
        fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}

        # Priority 1: explicit field_groups.core
        groups = data.get("field_groups")
        if isinstance(groups, list):
            for item in groups:
                if not isinstance(item, dict):
                    continue
                if str(item.get("name") or "").strip().lower() != "core":
                    continue
                rows = self._normalize_field_list(item.get("fields") if isinstance(item.get("fields"), list) else [])
                if rows:
                    return rows

        # Priority 2: form profile core_fields
        form_view = (data.get("views") or {}).get("form") if isinstance(data.get("views"), dict) else {}
        form_profile = form_view.get("form_profile") if isinstance(form_view, dict) else {}
        if not isinstance(form_profile, dict):
            form_profile = data.get("form_profile") if isinstance(data.get("form_profile"), dict) else {}
        if isinstance(form_profile, dict):
            rows = self._normalize_field_list(
                form_profile.get("core_fields") if isinstance(form_profile.get("core_fields"), list) else []
            )
            if rows:
                return rows

        # Priority 3: semantic surface_role=core
        semantic_core = []
        for name, desc in fields.items():
            if not isinstance(desc, dict):
                continue
            role = str(desc.get("surface_role") or "").strip().lower()
            if role == "core":
                semantic_core.append(str(name or "").strip())
        semantic_core = self._normalize_field_list(semantic_core)
        if semantic_core:
            return semantic_core

        # Priority 4: fallback to required relation fields
        required_relation = []
        for name, desc in fields.items():
            if not isinstance(desc, dict):
                continue
            ttype = str(desc.get("type") or desc.get("ttype") or "").strip().lower()
            relation = str(desc.get("relation") or "").strip()
            if ttype in {"many2one", "many2many", "one2many"} and relation and bool(desc.get("required")):
                required_relation.append(str(name or "").strip())
        return self._normalize_field_list(required_relation)

    def _apply_access_policy(self, data, model_name=""):
        if not isinstance(data, dict):
            return
        fields = data.get("fields")
        if not isinstance(fields, dict):
            fields = {}

        blocked_fields = []
        degraded_fields = []
        policy_source = "none"

        model = str(model_name or "").strip()
        if model and not self._safe_model_can_read(model):
            blocked_fields.append(
                {
                    "field": "__model__",
                    "model": model,
                    "reason_code": "MODEL_READ_FORBIDDEN",
                }
            )
            policy_source = "model_acl"
        else:
            core_fields = set(self._extract_core_field_names(data))
            if core_fields:
                policy_source = "core_fields"
            for field_name, desc in fields.items():
                if not isinstance(desc, dict):
                    continue
                relation_entry = desc.get("relation_entry")
                if not isinstance(relation_entry, dict):
                    continue
                can_read = relation_entry.get("can_read")
                if can_read is not False:
                    continue
                relation = str(desc.get("relation") or relation_entry.get("model") or "").strip()
                row = {
                    "field": str(field_name or "").strip(),
                    "model": relation,
                    "reason_code": str(relation_entry.get("reason_code") or "RELATION_READ_FORBIDDEN"),
                }
                relation_model = str(relation or "").strip().lower()
                if (
                    str(field_name or "").strip() in core_fields
                    and relation_model not in self._SYSTEM_RELATION_DEGRADE_MODELS
                ):
                    blocked_fields.append(row)
                else:
                    degraded_fields.append(row)

        mode = "allow"
        reason_code = ""
        message = ""
        if blocked_fields:
            mode = "block"
            first = blocked_fields[0]
            reason_code = str(first.get("reason_code") or "RELATION_READ_FORBIDDEN_CORE")
            if reason_code == "RELATION_READ_FORBIDDEN":
                reason_code = "RELATION_READ_FORBIDDEN_CORE"
            label = str(first.get("field") or first.get("model") or "unknown")
            message = f"core field access blocked: {label}"
        elif degraded_fields:
            mode = "degrade"
            first = degraded_fields[0]
            reason_code = str(first.get("reason_code") or "RELATION_READ_FORBIDDEN")
            label = str(first.get("field") or first.get("model") or "unknown")
            message = f"relation access degraded: {label}"

        data["access_policy"] = {
            "mode": mode,
            "reason_code": reason_code,
            "message": message,
            "policy_source": policy_source,
            "blocked_fields": blocked_fields,
            "degraded_fields": degraded_fields,
        }

        if mode in {"block", "degrade"}:
            warnings = data.get("warnings") if isinstance(data.get("warnings"), list) else []
            marker = f"access_policy:{mode}:{reason_code or 'UNKNOWN'}"
            if marker not in warnings:
                warnings.append(marker)
            data["warnings"] = warnings

    def _coerce_view_contract_semantics(self, view_type, contract):
        """标准化高级视图关键语义键，避免前端消费时出现结构漂移。"""
        vt = str(view_type or "").strip().lower()
        cfg = dict(contract or {})
        nested = cfg.get(vt)
        nested = nested if isinstance(nested, dict) else {}

        if vt == "pivot":
            measures = cfg.get("measures", nested.get("measures", []))
            dimensions = cfg.get("dimensions", nested.get("dimensions", []))
            cfg["measures"] = measures if isinstance(measures, list) else []
            cfg["dimensions"] = dimensions if isinstance(dimensions, list) else []
            defaults = cfg.get("defaults", nested.get("defaults", {}))
            if isinstance(defaults, dict):
                cfg["defaults"] = defaults
            return cfg
        if vt == "graph":
            gtype = cfg.get("type", nested.get("type", nested.get("type_default", "bar")))
            cfg["type"] = str(gtype or "bar")
            cfg["measure"] = str(cfg.get("measure", nested.get("measure", "")) or "")
            cfg["dimension"] = str(cfg.get("dimension", nested.get("dimension", "")) or "")
            for key in ("measures", "dimensions", "chart_policy"):
                value = cfg.get(key, nested.get(key))
                if isinstance(value, (list, dict)):
                    cfg[key] = value
            return cfg
        if vt in ("calendar", "gantt"):
            date_start = cfg.get("date_start", nested.get("date_start", "date_start"))
            date_stop = cfg.get("date_stop", nested.get("date_stop", "date_end"))
            cfg["date_start"] = str(date_start or "date_start")
            cfg["date_stop"] = str(date_stop or "date_end")
            for key in ("date_slots", "resource_slots", "color_slots", "dependency_slots", "fields", "native_attrs"):
                value = cfg.get(key, nested.get(key))
                if isinstance(value, (list, dict)):
                    cfg[key] = value
            return cfg
        if vt == "activity":
            field = cfg.get("field", nested.get("field", "res_id"))
            cfg["field"] = str(field or "res_id")
            for key in ("activity_type_slots", "deadline_slots", "assignee_slots", "fields", "native_attrs"):
                value = cfg.get(key, nested.get(key))
                if isinstance(value, (list, dict)):
                    cfg[key] = value
            return cfg
        if vt == "dashboard":
            cards = cfg.get("cards", nested.get("cards", []))
            kpis = cfg.get("kpis", nested.get("kpis", []))
            cfg["cards"] = cards if isinstance(cards, list) else []
            cfg["kpis"] = kpis if isinstance(kpis, list) else []
            for key in ("metric_slots", "chart_slots", "navigation_slots"):
                value = cfg.get(key, nested.get(key))
                if isinstance(value, dict):
                    cfg[key] = value
            return cfg
        if vt == "kanban":
            for key in ("fields", "slots", "kanban_profile", "row_actions", "quick_actions", "actions", "collection_presentation"):
                value = cfg.get(key, nested.get(key))
                if isinstance(value, (list, dict)):
                    cfg[key] = value
            return cfg
        return cfg

    def _inject_view_orchestration_summary(self, data):
        views = data.get("views") if isinstance(data, dict) else {}
        if not isinstance(views, dict) or not views:
            return
        view_rows = {}
        any_applied = False
        for view_type, contract in views.items():
            if not isinstance(contract, dict):
                continue
            governance = contract.get("governance") if isinstance(contract.get("governance"), dict) else {}
            orchestration = governance.get("view_orchestration") if isinstance(governance.get("view_orchestration"), dict) else {}
            source_trace = contract.get("source_trace") if isinstance(contract.get("source_trace"), dict) else {}
            trace = source_trace.get("view_orchestration") if isinstance(source_trace.get("view_orchestration"), dict) else {}
            business_contracts = trace.get("business_config_contracts") or orchestration.get("business_config_contracts") or []
            legacy_overlay = bool(trace.get("legacy_field_policy_overlay") or orchestration.get("legacy_field_policy_overlay"))
            business_config_form_fields = trace.get("business_config_form_fields") or orchestration.get("business_config_form_fields") or []
            form_field_policy = governance.get("form_field_policy") if isinstance(governance.get("form_field_policy"), dict) else {}
            skipped_policy_fields = form_field_policy.get("skipped_by_business_config_fields") or []
            applied = bool(orchestration.get("applied") or business_contracts or legacy_overlay)
            if applied:
                any_applied = True
            view_rows[str(view_type or "")] = {
                "applied": applied,
                "owner_layer": str(trace.get("owner_layer") or orchestration.get("owner_layer") or BUSINESS_CONFIG_OWNER_LAYER),
                "business_config_contracts": business_contracts if isinstance(business_contracts, list) else [],
                "legacy_field_policy_overlay": legacy_overlay,
                "business_config_form_fields": business_config_form_fields if isinstance(business_config_form_fields, list) else [],
                "skipped_legacy_policy_fields": skipped_policy_fields if isinstance(skipped_policy_fields, list) else [],
            }
        if not view_rows:
            return
        governance = data.get("governance") if isinstance(data.get("governance"), dict) else {}
        governance["view_orchestration"] = {
            "applied": any_applied,
            "owner_layer": BUSINESS_CONFIG_OWNER_LAYER,
            "views": view_rows,
        }
        data["governance"] = governance

    def _append_view_version_token(self, versions, token):
        if not isinstance(versions, dict):
            return
        value = str(token or "").strip()
        if not value:
            return
        current = str(versions.get("view") or "").strip()
        parts = [part for part in current.split(",") if part]
        if value not in parts:
            parts.append(value)
        versions["view"] = ",".join(parts) if parts else value

    def _inject_search_view_orchestration(self, data, *, env, model, view_context, versions=None, search_contract=None):
        if not model or "app.view.config" not in env:
            return
        context = dict(view_context or {})
        context["contract_projection_readonly"] = True
        context["contract_view_id"] = False
        context["requested_view_id"] = False
        try:
            if not isinstance(search_contract, dict):
                view_config = env["app.view.config"].with_context(**context)._generate_from_fields_view_get(model, "search")
                runtime_view_config = view_config.with_user(env.user).sudo().with_context(**context)
                search_contract = runtime_view_config.get_contract_api(filter_runtime=True, check_model_acl=True)
        except Exception:
            _logger.exception("Failed to apply search view orchestration for model=%s", model)
            raise
        if not isinstance(search_contract, dict):
            return
        self._append_view_version_token(versions, search_contract.get("effective_version"))
        data["views"]["search"] = self._coerce_view_contract_semantics("search", search_contract)
        orchestrated_search = search_contract.get("search") if isinstance(search_contract.get("search"), dict) else {}
        if not orchestrated_search:
            return
        base_search = data.get("search") if isinstance(data.get("search"), dict) else {}
        merged = dict(base_search)
        native_projection = {
            "filters": orchestrated_search.get("filters"),
            "group_by": orchestrated_search.get("group_by_fields") or orchestrated_search.get("group_by"),
            "fields": orchestrated_search.get("search_fields"),
            "search_panel": orchestrated_search.get("search_panel"),
            "facets": orchestrated_search.get("facets"),
        }
        for key, value in native_projection.items():
            merged[key] = value
        data["search"] = merged

    def _apply_action_search_defaults(self, data, action_context):
        search = data.get("search") if isinstance(data, dict) else {}
        if not isinstance(search, dict):
            return
        context = action_context if isinstance(action_context, dict) else {}
        if not context:
            return
        default_tokens = [
            str(key).strip()
            for key, value in context.items()
            if str(key).strip().startswith("search_default_") and value
        ]
        if not default_tokens:
            return

        group_rows = search.get("group_by") if isinstance(search.get("group_by"), list) else []
        matched_row = None
        for token in default_tokens:
            for row in group_rows:
                if not isinstance(row, dict):
                    continue
                field = str(row.get("field") or row.get("group_by") or row.get("key") or "").strip()
                key = str(row.get("key") or row.get("name") or field).strip()
                base_field = field.split(":", 1)[0]
                semantic_field = base_field[:-3] if base_field.endswith("_id") else base_field
                candidates = {
                    f"search_default_{key}",
                    f"search_default_group_{field}",
                    f"search_default_group_{base_field}",
                    f"search_default_group_{semantic_field}",
                    f"search_default_group_by_{field}",
                    f"search_default_group_by_{base_field}",
                    f"search_default_group_by_{semantic_field}",
                }
                if token in candidates:
                    matched_row = row
                    break
            if matched_row is not None:
                break
        if matched_row is None:
            return
        for row in group_rows:
            if not isinstance(row, dict):
                continue
            row["default"] = row is matched_row

    @staticmethod
    def _collect_view_field_names(views):
        """已解析原生/发布视图节点里渲染出的字段名（不含模型特判）。"""
        names = set()

        def visit(value):
            if isinstance(value, dict):
                if str(value.get("type") or "").strip().lower() == "field":
                    name = str(value.get("name") or "").strip()
                    if name:
                        names.add(name)
                for nested in value.values():
                    visit(nested)
            elif isinstance(value, list):
                for nested in value:
                    visit(nested)

        visit(views)
        return names

    def _relation_demand_declaration(self, data, model_name="", layout_relation_overrides=None):
        """P0 唯一的关系需求声明：来源 -> 目标 -> 所需能力 -> 使用阶段。

        来源只取已解析事实，不做模型特判：
          - 视图来源 ``view_fields``：已解析原生视图/已发布配置渲染出的字段节点；
          - 显式声明 ``explicit_override_fields``：视图显式给出 relation_entry 覆盖；
          - 策略来源 ``hierarchy_fields``：层级策略要求的事实字段。

        阶段含义（见 ``RELATION_DEMAND_STAGES``）：
          - ``permission`` 关系目标 ACL/记录规则/删除策略/写权限事实，始终需要；
          - ``navigation`` 声明的 action/menu/create_mode/can_open 打开能力，始终需要；
          - ``hierarchy_fact`` 层级策略消费的弹窗 read_fields/order 事实；
          - ``search_dialog`` 搜索弹窗展示内容，只服务被渲染出来的关系字段。

        只由「源模型字段表扩张」带来、未被任何视图或策略引用的关系字段（审计与动态
        字段）不再要求搜索弹窗；其权限与导航事实仍然保留，不得据此削弱 ACL 或
        返回假空弹窗。
        """
        fields = data.get("fields") if isinstance(data, dict) and isinstance(data.get("fields"), dict) else {}
        views = data.get("views") if isinstance(data, dict) and isinstance(data.get("views"), dict) else {}
        view_fields = self._collect_view_field_names(views)
        override_fields = {
            str(name).strip()
            for name in (layout_relation_overrides or {})
            if str(name).strip()
        }
        context = data.get("context") if isinstance(data, dict) and isinstance(data.get("context"), dict) else {}
        hierarchy_fields = {
            str(level.get("field") or "").strip()
            for level in (context.get("hierarchy_levels") or [])
            if isinstance(level, dict) and str(level.get("field") or "").strip()
        }
        declaration = {
            "model": str(model_name or "").strip(),
            "sources": {
                "view_fields": sorted(view_fields),
                "explicit_override_fields": sorted(override_fields),
                "hierarchy_fields": sorted(hierarchy_fields),
                "view_sources": {
                    str(view_type): str(
                        view.get("source")
                        or view.get("sourceAuthority")
                        or view.get("source_authority")
                        or ""
                    )
                    for view_type, view in sorted(views.items())
                    if isinstance(view, dict)
                },
            },
            "targets": {},
            "dialog_required_fields": set(),
        }
        for name, desc in fields.items():
            if not isinstance(desc, dict):
                continue
            field_type = str(desc.get("type") or "").strip().lower()
            relation = str(desc.get("relation") or "").strip()
            if field_type not in {"many2one", "many2many", "one2many"} or not relation:
                continue
            field_name = str(name or "").strip()
            stages = ["permission", "navigation"]
            sources = ["model_field_expansion"]
            if field_name in view_fields:
                sources.append("resolved_view_field")
            if field_name in override_fields:
                sources.append("explicit_view_override")
            if field_name in hierarchy_fields:
                sources.append("hierarchy_policy")
                stages.append("hierarchy_fact")
            if field_name in view_fields or field_name in override_fields or field_name in hierarchy_fields:
                stages.append("search_dialog")
                declaration["dialog_required_fields"].add(field_name)
            declaration["targets"][field_name] = {
                "relation": relation,
                "type": field_type,
                "sources": sources,
                "stages": stages,
            }
        return declaration

    def _inject_relation_entry_contract(
        self,
        data,
        model_name="",
        stage_timings=None,
        relation_cache_key="",
        request_context=None,
    ):
        fields = data.get("fields") if isinstance(data, dict) else None
        if not isinstance(fields, dict) or not fields:
            return
        model_name = str(model_name or "").strip()
        contract_context = data.get("context") if isinstance(data.get("context"), dict) else {}
        # Hierarchy policy consumes dialog read_fields/order before profile
        # finalization. Keep those dependencies even in a preference projection.
        hierarchy_levels = contract_context.get("hierarchy_levels")
        hierarchy_dialog_fields = {
            str(level.get("field") or "").strip()
            for level in (hierarchy_levels if isinstance(hierarchy_levels, list) else [])
            if isinstance(level, dict)
        }
        record_defaults = data.get("record") if isinstance(data.get("record"), dict) else {}
        if record_defaults:
            contract_context = {**record_defaults, **contract_context}
        started_at = time.monotonic()
        relation_models = set()
        for desc in fields.values():
            if not isinstance(desc, dict):
                continue
            ftype = str(desc.get("type") or "").strip().lower()
            relation = str(desc.get("relation") or "").strip()
            if ftype in {"many2one", "many2many", "one2many"} and relation:
                relation_models.add(relation)
        if not relation_models:
            return
        relation_models_ready_at = time.monotonic()
        layout_relation_overrides, layout_relation_override_errors = self._relation_entry_overrides_from_views(
            data.get("views")
        )
        relation_overrides_ready_at = time.monotonic()
        # P0 需求声明先于物化：只有被来源（已解析视图/显式覆盖/层级策略）引用的关系
        # 字段才需要搜索弹窗展示内容；其余关系字段只保留权限与导航事实。
        demand_declaration = self._relation_demand_declaration(
            data,
            model_name=model_name,
            layout_relation_overrides=layout_relation_overrides,
        )
        dialog_required_fields = demand_declaration["dialog_required_fields"]
        relation_demand_ready_at = time.monotonic()
        if request_context is None:
            relation_entry_map = self._build_relation_entry_map(relation_models)
        else:
            relation_entry_map = self._build_relation_entry_map(
                relation_models,
                request_context=request_context,
            )
        relation_map_ready_at = time.monotonic()
        relation_projection_cache = {}
        projected_relation_entries = {}
        relation_cache_key = str(relation_cache_key or "").strip()
        if relation_cache_key:
            for relation in relation_models:
                shared_key = (relation_cache_key, relation, model_name)
                cached_dialog = _RELATION_SEARCH_DIALOG_HOT_CACHE.get(shared_key)
                if isinstance(cached_dialog, dict):
                    relation_projection_cache[("search_dialog", relation, model_name)] = deepcopy(cached_dialog)
        for field_name, desc in fields.items():
            if not isinstance(desc, dict):
                continue
            relation = str(desc.get("relation") or "").strip()
            if relation and relation in relation_entry_map:
                # Field authority is model-scoped. View occurrences and child
                # subview fields may reuse the same field name for another model;
                # they must narrow their own occurrence, never the parent field.
                effective_desc = dict(desc)
                layout_override = layout_relation_overrides.get(str(field_name or "").strip())
                if isinstance(layout_override, dict):
                    options = effective_desc.get("widget_options")
                    options = dict(options) if isinstance(options, dict) else {}
                    options["relation_entry"] = dict(layout_override)
                    effective_desc["widget_options"] = options
                relation_entry = self._build_relation_entry_for_field(
                    field_name,
                    effective_desc,
                    relation_entry_map[relation],
                    model_name=model_name,
                    contract_context=contract_context,
                    relation_projection_cache=relation_projection_cache,
                    relation_cache_key=relation_cache_key,
                    include_search_dialog=(
                        str(field_name) in hierarchy_dialog_fields
                        or (
                            self.include_relation_search_dialogs
                            and str(field_name) in dialog_required_fields
                        )
                    ),
                )
                override_error = layout_relation_override_errors.get(
                    str(field_name or "").strip()
                )
                if override_error:
                    relation_entry.update({
                        "action_id": None,
                        "menu_id": None,
                        "create_mode": "disabled",
                        "can_open": False,
                        "reason_code": override_error,
                    })
                desc["relation_entry"] = relation_entry
                projected_relation_entries[str(field_name or "").strip()] = deepcopy(relation_entry)
        self._project_relation_entries_into_views(
            data.get("views"),
            projected_relation_entries,
        )
        project_embedded_descriptors(
            data, model=model_name,
            fields_get=lambda name: self.env[name].fields_get(),
            project_child=self._project_embedded_child,
            resolve_context=self._resolve_embedded_context,
            fields_get_in_context=lambda name, context: self.env[name].with_context(**context).fields_get(),
        )
        if relation_cache_key:
            for relation in relation_models:
                local_key = ("search_dialog", relation, model_name)
                dialog = relation_projection_cache.get(local_key)
                if not isinstance(dialog, dict):
                    continue
                shared_key = (relation_cache_key, relation, model_name)
                if len(_RELATION_SEARCH_DIALOG_HOT_CACHE) >= _RELATION_SEARCH_DIALOG_HOT_CACHE_MAX:
                    _RELATION_SEARCH_DIALOG_HOT_CACHE.pop(next(iter(_RELATION_SEARCH_DIALOG_HOT_CACHE)))
                _RELATION_SEARCH_DIALOG_HOT_CACHE[shared_key] = deepcopy(dialog)
        if stage_timings is not None:
            stage_timings.update({
                "relation_models_collect": int((relation_models_ready_at - started_at) * 1000),
                "relation_entry_overrides": int(
                    (relation_overrides_ready_at - relation_models_ready_at) * 1000
                ),
                "relation_demand_declaration": int(
                    (relation_demand_ready_at - relation_overrides_ready_at) * 1000
                ),
                "relation_base_map": int((relation_map_ready_at - relation_demand_ready_at) * 1000),
                "relation_field_projection": int((time.monotonic() - relation_map_ready_at) * 1000),
            })

    def _resolve_embedded_context(self, raw, owner):
        if isinstance(raw, dict):
            return deepcopy(raw)
        from odoo.tools.safe_eval import safe_eval as native_safe_eval
        record = owner.get("record") or {}
        context = owner.get("context") or {}
        namespace = {**record, "uid": self.env.uid, "user": self.env.user,
                     "context": context, "active_model": owner.get("model"),
                     "active_id": record.get("id"),
                     "active_ids": [record["id"]] if record.get("id") else []}
        import ast
        from odoo.addons.smart_core.core.native_relation_domain import compile_native_context
        try:
            syntax = ast.parse(raw, mode="eval")
        except (SyntaxError, TypeError) as exc:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", str(owner.get("model") or "")) from exc
        names = {node.id for node in ast.walk(syntax) if isinstance(node, ast.Name)}
        record_dependencies = names - {"uid", "user", "context", "active_model", "active_id", "active_ids"}
        if owner.get("deferred_parent_context") and "context" in names:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_CHAIN_GAP", str(owner.get("model") or ""))
        expression = compile_native_context(raw, namespace)
        if isinstance(expression, dict) and (expression.get("tree") or {}).get("kind") == "mapping" and expression.get("dependencies"):
            return DeferredNativeContext(expression)
        if record_dependencies:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", str(owner.get("model") or ""))
        try:
            result = native_safe_eval(raw, namespace)
        except Exception as exc:
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", str(owner.get("model") or "")) from exc
        if not isinstance(result, dict):
            raise NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", str(owner.get("model") or ""))
        return result

    def _project_embedded_child(self, child, model_name):
        # Route authority reads env.context, while field policy reads data.context.
        # Keep both aligned and do not reuse a parent request's resolved facts.
        context = dict(self.env.context)
        context.update(child.get("context") or {})
        child["context"] = context
        scoped_env = self.env(context=context)
        assembler = type(self)(scoped_env,
                              include_relation_search_dialogs=self.include_relation_search_dialogs)
        assembler._inject_relation_entry_contract(child, model_name=model_name)

    def _project_relation_entries_into_views(self, views, entries):
        """Keep every native field occurrence aligned with field-level authority."""
        if not isinstance(entries, dict) or not entries:
            return

        for view in views.values() if isinstance(views, dict) else []:
            for node in owner_field_nodes(view):
                entry = entries.get(str(node.get("name") or "").strip())
                if not isinstance(entry, dict):
                    continue
                node["relation_entry"] = deepcopy(entry)
                info = node.get("fieldInfo")
                if not isinstance(info, dict):
                    info = node.get("field_info")
                if isinstance(info, dict):
                    info["relation_entry"] = deepcopy(entry)

    def _relation_entry_overrides_from_views(self, views):
        """Project consistent native field relation-entry options into fields."""
        if isinstance(views, dict) and isinstance(views.get("form"), dict):
            views = views.get("form")
        candidates = {}

        for value in owner_field_nodes(views):
            field_name = str(value.get("name") or "").strip()
            field_info = value.get("fieldInfo")
            field_info = field_info if isinstance(field_info, dict) else {}
            options = field_info.get("widget_options")
            options = options if isinstance(options, dict) else {}
            if field_name:
                has_override = "relation_entry" in options
                override = options.get("relation_entry")
                candidates.setdefault(field_name, []).append(
                    dict(override) if isinstance(override, dict)
                    else "__invalid__" if has_override
                    else None
                )
        resolved = {}
        errors = {}
        for field_name, rows in candidates.items():
            if not any(row is not None for row in rows):
                continue
            if any(row == "__invalid__" for row in rows):
                errors[field_name] = "RELATION_ENTRY_OVERRIDE_INVALID"
                continue
            if any(row is None for row in rows):
                errors[field_name] = "RELATION_ENTRY_OVERRIDE_OCCURRENCE_CONFLICT"
                continue
            normalized = {
                json.dumps(row, sort_keys=True, separators=(",", ":"), default=str)
                for row in rows
            }
            if len(normalized) != 1:
                errors[field_name] = "RELATION_ENTRY_OVERRIDE_OCCURRENCE_CONFLICT"
                continue
            override = rows[0]
            has_action = bool(override.get("action_id") or override.get("action_xmlid"))
            has_menu = bool(override.get("menu_id") or override.get("menu_xmlid"))
            if has_action != has_menu:
                errors[field_name] = "RELATION_ENTRY_OVERRIDE_AUTHORITY_PAIR_INCOMPLETE"
                continue
            resolved[field_name] = override
        return resolved, errors

    def _extract_dictionary_type_from_domain(self, domain_raw):
        if not domain_raw:
            return ""
        domain = domain_raw
        if isinstance(domain_raw, str):
            try:
                domain = safe_eval(domain_raw) if domain_raw.strip().startswith("[") else domain_raw
            except Exception:
                domain = domain_raw
        if isinstance(domain, (list, tuple)):
            for node in domain:
                if not isinstance(node, (list, tuple)) or len(node) < 3:
                    continue
                left = str(node[0] or "").strip()
                op = str(node[1] or "").strip()
                right = node[2]
                if left == "type" and op == "=" and isinstance(right, str):
                    return right.strip()
        if isinstance(domain_raw, str):
            # fallback for non-evaluable domain strings
            match = re.search(r"[('\" ]type[)'\" ]\s*,\s*['\"]=['\"]\s*,\s*['\"]([a-zA-Z0-9_]+)['\"]", domain_raw)
            if match:
                return str(match.group(1) or "").strip()
        return ""

    def _extract_field_domain_hint(self, model_name, field_name):
        model = str(model_name or "").strip()
        field = str(field_name or "").strip()
        if not model or not field:
            return None
        try:
            f = self.env[model]._fields.get(field)
        except Exception:
            return None
        if not f:
            return None
        domain = getattr(f, "domain", None)
        if isinstance(domain, (list, tuple, str)):
            return domain
        return None

    def _relation_create_disabled_by_options(self, descriptor):
        if not isinstance(descriptor, dict):
            return False
        options = descriptor.get("widget_options")
        if not isinstance(options, dict):
            options = descriptor.get("options")
        if not isinstance(options, dict):
            return False
        return any(
            options.get(key) is True
            for key in ("no_create", "no_create_edit", "no_quick_create")
        )

    def _relation_entry_override_from_options(self, descriptor):
        if not isinstance(descriptor, dict):
            return {}
        options = descriptor.get("widget_options")
        if not isinstance(options, dict):
            options = descriptor.get("options")
        if not isinstance(options, dict):
            return {}
        override = options.get("relation_entry")
        return dict(override) if isinstance(override, dict) else {}

    def _resolve_relation_entry_ref_id(self, xmlid):
        xmlid = str(xmlid or "").strip()
        if not xmlid:
            return None
        try:
            record = self.env.ref(xmlid, raise_if_not_found=False)
            return int(record.id) if record else None
        except Exception:
            return None

    def _build_relation_entry_for_field(
        self,
        field_name,
        descriptor,
        base_entry,
        model_name="",
        contract_context=None,
        relation_projection_cache=None,
        relation_cache_key="",
        include_search_dialog=True,
    ):
        entry = dict(base_entry or {})
        relation = str(descriptor.get("relation") or "").strip()
        native_relation = self._native_relation_field_authority(
            model_name,
            field_name,
            relation,
        )
        if native_relation:
            relation = native_relation["relation_model"] or relation
        can_read = bool(entry.get("can_read", True))
        can_create = bool(entry.get("can_create"))
        native_model_field = (
            self.env[model_name]._fields.get(field_name)
            if model_name and model_name in self.env
            else None
        )
        modifiers = (
            descriptor.get("modifiers")
            if isinstance(descriptor.get("modifiers"), dict)
            else {}
        )
        descriptor_readonly = (
            _static_modifier_is_true(descriptor.get("readonly"))
            or _static_modifier_is_true(modifiers.get("readonly"))
        )
        if (
            descriptor_readonly
            or bool(getattr(native_model_field, "readonly", False))
        ):
            can_create = False
        has_page = bool(entry.get("action_id"))
        default_vals = {}
        create_mode = "disabled"
        reason_code = str(entry.get("reason_code") or "").strip()
        dict_type = ""
        if relation == "sc.dictionary":
            dict_type = self._extract_dictionary_type_from_domain(descriptor.get("domain"))
            if not dict_type:
                domain_hint = self._extract_field_domain_hint(model_name, field_name)
                dict_type = self._extract_dictionary_type_from_domain(domain_hint)
            if dict_type:
                default_vals = {"type": dict_type}
        relation_domain = []
        display_field = str((native_relation or {}).get("display_field") or "")
        relation_order = ""
        can_open = bool(entry.get("can_open", True))
        if native_relation:
            authority_error = str(native_relation.get("reason_code") or "").strip()
            if authority_error:
                can_read = False
                can_create = False
                can_open = False
                reason_code = authority_error
            else:
                can_read = can_read and native_relation["can_read"]
                can_create = can_create and native_relation["can_create"]
                can_open = can_open and can_read
        switch_context = {}
        ui_labels_extra = {}
        is_contract_tax_field = False
        create_disabled_by_options = self._relation_create_disabled_by_options(descriptor)
        if create_disabled_by_options:
            can_create = False
            has_page = False
        options_override = self._relation_entry_override_from_options(descriptor)
        override_authority_error = ""
        override_create_mode = ""
        if relation == "sc.business.category" and str(field_name or "").strip() == "business_category_id":
            display_field = "name"
            relation_order = "sequence asc, id asc"
            can_create = False
            has_page = False
            can_open = False
            switch_context = {
                "enabled": True,
                "code_field": "code",
                "label_field": "name",
                "default_values_field": "default_values_json",
            }
            context = contract_context if isinstance(contract_context, dict) else {}
            raw_codes = context.get("allowed_business_category_codes")
            if not isinstance(raw_codes, list) or not raw_codes:
                raw_codes = [
                    context.get("default_business_category_code")
                    or context.get("current_business_category_code")
                ]
            codes = [
                str(code or "").strip()
                for code in raw_codes
                if str(code or "").strip()
            ]
            default_clear_fields = set()
            if codes and "sc.business.category" in self.env:
                try:
                    rows = self.env["sc.business.category"].sudo().search([("code", "in", codes)])
                    for row in rows:
                        defaults = self._json_value(getattr(row, "default_values_json", "{}") or "{}", {})
                        if isinstance(defaults, dict):
                            default_clear_fields.update(str(key or "").strip() for key in defaults.keys() if str(key or "").strip())
                except Exception:
                    default_clear_fields = set()
            if codes:
                relation_domain.append(["code", "in", codes])
            if model_name:
                relation_domain.append(["target_model", "=", model_name])
            switch_context["default_clear_fields"] = sorted(default_clear_fields)
        relation_policy = call_extension_hook_first(
            self.env,
            "smart_core_relation_entry_policy",
            self.env,
            {
                "model": model_name,
                "field_name": field_name,
                "relation": relation,
                "descriptor": descriptor if isinstance(descriptor, dict) else {},
                "context": contract_context if isinstance(contract_context, dict) else {},
            },
        )
        if isinstance(relation_policy, dict):
            if "has_page" in relation_policy:
                has_page = bool(relation_policy.get("has_page"))
            if "can_open" in relation_policy:
                can_open = bool(relation_policy.get("can_open"))
            if "can_create" in relation_policy:
                can_create = bool(relation_policy.get("can_create"))
            if relation_policy.get("quick_create"):
                is_contract_tax_field = True
            if isinstance(relation_policy.get("default_vals"), dict):
                default_vals.update(relation_policy.get("default_vals") or {})
            if isinstance(relation_policy.get("domain"), list):
                relation_domain.extend(relation_policy.get("domain") or [])
            if str(relation_policy.get("display_field") or "").strip():
                display_field = str(relation_policy.get("display_field") or "").strip()
            if str(relation_policy.get("order") or "").strip():
                relation_order = str(relation_policy.get("order") or "").strip()
            if isinstance(relation_policy.get("ui_labels"), dict):
                ui_labels_extra.update(relation_policy.get("ui_labels") or {})
        if options_override:
            override_create_mode = str(options_override.get("create_mode") or "").strip().lower()
            if override_create_mode and override_create_mode not in ("page", "dialog"):
                override_authority_error = "RELATION_ENTRY_OVERRIDE_CREATE_MODE_INVALID"
            action_id = options_override.get("action_id") or self._resolve_relation_entry_ref_id(options_override.get("action_xmlid"))
            menu_id = options_override.get("menu_id") or self._resolve_relation_entry_ref_id(options_override.get("menu_xmlid"))
            has_action_authority = bool(options_override.get("action_id") or options_override.get("action_xmlid"))
            has_menu_authority = bool(options_override.get("menu_id") or options_override.get("menu_xmlid"))
            if not override_authority_error and override_create_mode in ("page", "dialog") and not (has_action_authority and has_menu_authority):
                override_authority_error = "RELATION_ENTRY_OVERRIDE_CREATE_MODE_AUTHORITY_REQUIRED"
            elif not override_authority_error and has_action_authority != has_menu_authority:
                override_authority_error = "RELATION_ENTRY_OVERRIDE_AUTHORITY_PAIR_INCOMPLETE"
            elif not override_authority_error and has_action_authority and (not action_id or not menu_id):
                override_authority_error = "RELATION_ENTRY_OVERRIDE_AUTHORITY_INVALID"
            elif not override_authority_error and action_id and menu_id:
                override_authority_error = self._relation_entry_authority_pair_error(
                    action_id,
                    menu_id,
                    relation,
                )
            if action_id and not override_authority_error:
                entry["action_id"] = int(action_id)
                has_page = True
            if menu_id and not override_authority_error:
                entry["menu_id"] = int(menu_id)
            if "can_create" in options_override:
                can_create = can_create and bool(options_override.get("can_create"))
            if isinstance(options_override.get("default_vals"), dict):
                default_vals.update(options_override.get("default_vals") or {})
            if isinstance(options_override.get("default_from_fields"), dict):
                entry["default_from_fields"] = dict(options_override.get("default_from_fields") or {})
            if isinstance(options_override.get("domain"), list):
                relation_domain.extend(options_override.get("domain") or [])
            if str(options_override.get("display_field") or "").strip():
                display_field = str(options_override.get("display_field") or "").strip()
            if str(options_override.get("order") or "").strip():
                relation_order = str(options_override.get("order") or "").strip()
            if isinstance(options_override.get("ui_labels"), dict):
                ui_labels_extra.update(options_override.get("ui_labels") or {})
        # 只读字段不可编辑，不得对外声明"可新建关联记录"的能力，否则与同一
        # payload 中的 readonly 事实自相矛盾（例：payment.request.funding_baseline_id
        # 视图 readonly="1" 且模型 readonly=True，却曾发布 can_create=true）。
        # 查看/搜索入口（has_page/can_open）保留，只收敛新建能力。
        if (
            descriptor_readonly
            or bool(getattr(native_model_field, "readonly", False))
        ):
            can_create = False
        projection_cache = relation_projection_cache if isinstance(relation_projection_cache, dict) else {}
        inline_cache_key = (
            "inline_create",
            relation,
            can_read,
            can_create,
            json.dumps(default_vals, sort_keys=True, separators=(",", ":"), default=str),
        )
        inline_create = projection_cache.get(inline_cache_key)
        shared_inline_key = ("inline_create", str(relation_cache_key or "").strip(), *inline_cache_key[1:])
        if not isinstance(inline_create, dict) and relation_cache_key:
            shared_inline = _RELATION_SEARCH_DIALOG_HOT_CACHE.get(shared_inline_key)
            if isinstance(shared_inline, dict):
                inline_create = deepcopy(shared_inline)
        if not isinstance(inline_create, dict):
            inline_create = self._build_relation_inline_create_contract(
                relation,
                can_read=can_read,
                can_create=can_create,
                default_vals=default_vals,
            )
            projection_cache[inline_cache_key] = deepcopy(inline_create)
            if relation_cache_key:
                if len(_RELATION_SEARCH_DIALOG_HOT_CACHE) >= _RELATION_SEARCH_DIALOG_HOT_CACHE_MAX:
                    _RELATION_SEARCH_DIALOG_HOT_CACHE.pop(next(iter(_RELATION_SEARCH_DIALOG_HOT_CACHE)))
                _RELATION_SEARCH_DIALOG_HOT_CACHE[shared_inline_key] = deepcopy(inline_create)
        else:
            inline_create = deepcopy(inline_create)

        # 不可读的关系目标没有可消费的搜索弹窗：前端在打开弹窗前先判 can_read，
        # 层级策略也在 can_read 为假时直接跳过；依旧不下发空结构蒙混通过。
        search_dialog = None
        if include_search_dialog and can_read:
            search_dialog_cache_key = ("search_dialog", relation, model_name)
            search_dialog = projection_cache.get(search_dialog_cache_key)
            if not isinstance(search_dialog, dict):
                search_dialog = self._build_relation_search_dialog_contract(relation, model_name=model_name)
                projection_cache[search_dialog_cache_key] = deepcopy(search_dialog)
            else:
                search_dialog = deepcopy(search_dialog)

        if override_authority_error:
            entry["action_id"] = None
            entry["menu_id"] = None
            has_page = False
            can_open = False
            create_mode = "disabled"
            reason_code = override_authority_error
        elif not can_read:
            create_mode = "disabled"
            reason_code = reason_code or "RELATION_READ_FORBIDDEN"
        elif has_page:
            create_mode = "dialog" if override_create_mode == "dialog" else "page"
            if can_create:
                reason_code = reason_code or ("DIALOG_ENTRY_READY" if create_mode == "dialog" else "PAGE_ENTRY_READY")
            else:
                reason_code = reason_code or ("DIALOG_ENTRY_READONLY" if create_mode == "dialog" else "PAGE_ENTRY_READONLY")
        elif can_create and (relation == "sc.dictionary" or is_contract_tax_field):
            if dict_type or is_contract_tax_field:
                create_mode = "quick"
                reason_code = "QUICK_CREATE_READY"
            else:
                reason_code = reason_code or "DICT_TYPE_UNRESOLVED"
        elif create_disabled_by_options:
            reason_code = reason_code or "FIELD_CREATE_DISABLED"
        else:
            reason_code = reason_code or "NO_CREATE_ENTRY"

        entry.update(
            {
                "field": str(field_name or "").strip(),
                "create_mode": create_mode,
                "default_vals": default_vals,
                "default_from_fields": entry.get("default_from_fields") if isinstance(entry.get("default_from_fields"), dict) else {},
                "domain": relation_domain,
                "display_field": display_field,
                "order": relation_order,
                "can_open": can_open,
                "switch_context": switch_context,
                "can_read": can_read,
                "can_create": can_create,
                "relation_model": relation,
                **({"source_authority": native_relation["source_authority"]} if native_relation.get("source_authority") else {}),
                "reason_code": reason_code,
                "inline_create": inline_create,
                # P0 声明：关系字段候选取数规模（空关键字 / 有关键字）。
                # 前端只消费，不再自行选择 relation option 的取数条数。
                "options_limit": 80,
                "options_search_limit": 40,
                # P0 声明：主从关系明细集合每页记录数。前端 X2ManyRelationRenderer
                # 只按此值切片分页；缺失或非法即停机回声明层。
                "page_size": RELATION_ENTRY_PAGE_SIZE,
                "ui_labels": {
                    "search_more": _("搜索更多..."),
                    "quick_create": _("快速新建..."),
                    "create_and_edit": _("新建并维护..."),
                    "dialog_title": _("%s：搜索更多") % (descriptor.get("string") or field_name),
                    "search_placeholder": _("输入名称搜索"),
                    "search": _("搜索"),
                    "select": _("选择"),
                    "create": _("新建"),
                    "cancel": _("取消"),
                    "close": _("关闭"),
                    "empty": _("未找到匹配记录"),
                    "record_count": _("%s 条记录"),
                    "missing_name": _("请输入要新建的名称。"),
                    "search_failed": _("搜索失败，请稍后重试"),
                    "quick_create_prompt": _("当前未配置维护页面，请输入新选项名称（快速新建）"),
                    "page_unavailable_prompt": _("维护页面暂不可用，请输入新选项名称（快速新建）"),
                    "missing_create_entry": _("未找到新建入口，请联系管理员配置菜单动作"),
                    "missing_page_entry": _("未找到维护页面入口，请联系管理员配置 action/menu"),
                    "create_page_failed": _("跳转新建页面失败"),
                    "quick_create_failed": _("快速新建失败"),
                    "inline_searching": _("正在搜索..."),
                    "inline_create": _("保存时创建“%s”"),
                    "inline_create_failed": _("保存时创建失败"),
                    **ui_labels_extra,
                },
            }
        )
        if include_search_dialog and can_read:
            entry["search_dialog"] = search_dialog
        return entry

    def _native_relation_field_authority(self, model_name, field_name, declared_relation):
        """Project relation authority from ORM/model/view facts.

        The returned verdict can only reduce an already-declared capability. It
        never invents create/open access and never treats a descriptor relation
        spelling as a second model registry.
        """
        model_name = str(model_name or "").strip()
        field_name = str(field_name or "").strip()
        declared_relation = str(declared_relation or "").strip()
        if not model_name or not field_name:
            return {}
        try:
            source_model = self.env[model_name]
        except Exception:
            return {}
        field = getattr(source_model, "_fields", {}).get(field_name)
        if not field:
            return {
                "relation_model": declared_relation,
                "can_read": False,
                "can_create": False,
                "reason_code": "RELATION_FIELD_NOT_FOUND",
            }
        relation_model = str(getattr(field, "comodel_name", "") or "").strip()
        if str(getattr(field, "type", "") or "").strip() not in {
            "many2one", "one2many", "many2many",
        } or not relation_model:
            return {
                "relation_model": relation_model or declared_relation,
                "can_read": False,
                "can_create": False,
                "reason_code": "RELATION_FIELD_TYPE_INVALID",
            }
        if declared_relation and declared_relation != relation_model:
            return {
                "relation_model": relation_model,
                "can_read": False,
                "can_create": False,
                "reason_code": "RELATION_FIELD_MODEL_MISMATCH",
            }
        try:
            field_readable = source_model.check_field_access_rights(
                "read", [field_name]
            ) is not False
        except Exception:
            field_readable = False
        try:
            target_model = self.env[relation_model]
            target_rights = {
                operation: bool(
                    target_model.check_access_rights(operation, raise_exception=False)
                )
                for operation in ("read", "create", "write", "unlink")
            }
            display_field = str(getattr(target_model, "_rec_name", "") or "").strip()
        except Exception:
            target_model = None
            target_rights = {
                "read": False,
                "create": False,
                "write": False,
                "unlink": False,
            }
            display_field = ""
        return {
            "relation_model": relation_model,
            "display_field": display_field,
            "can_read": bool(field_readable and target_model is not None and target_rights["read"]),
            "can_create": bool(
                field_readable
                and target_model is not None
                and target_rights["create"]
            ),
            "reason_code": (
                ""
                if field_readable and target_model is not None and target_rights["read"]
                else "RELATION_FIELD_READ_FORBIDDEN"
                if not field_readable
                else "RELATION_TARGET_READ_FORBIDDEN"
            ),
            "source_authority": {
                "kind": "odoo_native_relation",
                "authorities": [
                    "ir.model.fields",
                    "get_view",
                    "ir.model.access",
                    "ir.rule",
                    "ir.ui.menu",
                    "ir.actions.act_window",
                ],
                "model": model_name,
                "field": field_name,
                "relation_model": relation_model,
                "display_field": display_field,
                "field_readable": field_readable,
                "target_access": target_rights,
                "record_rule_policy": "runtime_orm",
            },
        }

    def _relation_entry_authority_pair_error(self, action_id, menu_id, relation):
        try:
            action = self.env["ir.actions.act_window"].browse(int(action_id)).exists()
            menu = self.env["ir.ui.menu"].browse(int(menu_id)).exists()
        except Exception:
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_INVALID"
        if not action or not menu:
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_INVALID"
        if str(action.res_model or "").strip() != str(relation or "").strip():
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_TARGET_MISMATCH"
        if not menu.action or menu.action.id != action.id:
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_PAIR_MISMATCH"
        try:
            visible_menu_ids = set(self.env["ir.ui.menu"]._visible_menu_ids())
        except Exception:
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_DENIED"
        if not self._relation_menu_chain_is_visible(menu, visible_menu_ids):
            return "RELATION_ENTRY_OVERRIDE_AUTHORITY_DENIED"
        user = self.env.user
        if not user._is_admin():
            if action.groups_id and not (action.groups_id & user.groups_id):
                return "RELATION_ENTRY_OVERRIDE_AUTHORITY_DENIED"
            if menu.groups_id and not (menu.groups_id & user.groups_id):
                return "RELATION_ENTRY_OVERRIDE_AUTHORITY_DENIED"
        return ""

    @staticmethod
    def _relation_menu_chain_is_visible(menu, visible_menu_ids):
        current = menu
        visited = set()
        while current:
            current_id = int(getattr(current, "id", 0) or 0)
            if not current_id or current_id in visited or current_id not in visible_menu_ids:
                return False
            visited.add(current_id)
            current = getattr(current, "parent_id", None)
        return True

    def _build_relation_search_dialog_contract(self, relation, model_name=""):
        relation = str(relation or "").strip()
        model_name = str(model_name or "").strip()
        if relation == "sc.business.category":
            return {
                "columns": [
                    {
                        "name": "name",
                        "label": _("业务类别"),
                        "type": "char",
                        "widget": "char",
                        "optional": "",
                    }
                ],
                "read_fields": ["id", "display_name", "name", "code", "default_values_json"],
                "order": "sequence asc, id asc",
                "limit": 120,
                "search": {"filters": [], "group_by": [], "facets": {"enabled": True}},
                "governance": {},
                "source_trace": {},
                "source": "business_category_relation_contract",
            }
        columns = []
        read_fields = ["id", "display_name", "name"]
        order = "id desc"
        search = {"filters": [], "group_by": [], "facets": {"enabled": True}}
        governance = {}
        source_trace = {}
        if relation and relation == model_name:
            # Avoid recursively compiling the same view, but still publish a
            # usable selection surface from the model's authorized field metadata.
            Model = self.env[relation]
            rec_name = str(getattr(Model, "_rec_name", "") or "display_name").strip()
            fields_map = Model.fields_get([rec_name, "display_name"])
            name = rec_name if rec_name in fields_map else "display_name"
            descriptor = fields_map.get(name) or {}
            if descriptor.get("string") and descriptor.get("type"):
                temporal = project_declared_field_temporal(descriptor.get("type"))
                columns = [{
                    "name": name,
                    "label": descriptor["string"],
                    "type": descriptor["type"],
                    "widget": descriptor["type"],
                    "optional": "",
                    **({"temporal": temporal} if temporal else {}),
                }]
            read_fields = list(dict.fromkeys(["id", "display_name", name]))
        if not relation or (model_name and relation == model_name):
            return {
                "columns": columns,
                "read_fields": read_fields,
                "order": order,
                "limit": 120,
                "search": search,
                "governance": governance,
                "source_trace": source_trace,
                "source": "self_relation_minimal_view" if relation else "relation_target_native_view",
            }
        try:
            view_config_model = self.env["app.view.config"].with_context(contract_projection_readonly=True)
            view_config = view_config_model._generate_from_fields_view_get(relation, "tree")
            view_contract = view_config.get_contract_api(filter_runtime=True, check_model_acl=True)
            schema_rows = view_contract.get("columns_schema") if isinstance(view_contract, dict) else []
            for row in schema_rows if isinstance(schema_rows, list) else []:
                if not isinstance(row, dict):
                    continue
                name = str(row.get("name") or row.get("field") or "").strip()
                label = str(row.get("label") or row.get("string") or name).strip()
                if not name or name == "id":
                    continue
                temporal = (
                    row.get("temporal")
                    if isinstance(row.get("temporal"), dict)
                    else project_declared_field_temporal(row.get("type"))
                )
                columns.append({
                    "name": name,
                    "label": label or name,
                    "type": row.get("type") or "",
                    "widget": row.get("widget") or "",
                    "optional": row.get("optional") or "",
                    **({"temporal": temporal} if temporal else {}),
                })
                if name not in read_fields:
                    read_fields.append(name)
                if len(columns) >= 8:
                    break
            order = str(
                view_contract.get("default_order")
                or view_contract.get("order")
                or order
            ).strip() or order
            parsed_search = view_contract.get("search") if isinstance(view_contract.get("search"), dict) else {}
            if parsed_search:
                search = parsed_search
            governance = view_contract.get("governance") if isinstance(view_contract.get("governance"), dict) else {}
            source_trace = view_contract.get("source_trace") if isinstance(view_contract.get("source_trace"), dict) else {}
        except Exception:
            _logger.debug("relation search dialog native parse failed relation=%s", relation, exc_info=True)
        return {
            "columns": columns,
            "read_fields": read_fields,
            "order": order,
            "limit": 120,
            "search": search,
            "governance": governance,
            "source_trace": source_trace,
            "source": "relation_target_native_view",
        }

    def _build_relation_inline_create_contract(self, relation, *, can_read, can_create, default_vals=None):
        relation = str(relation or "").strip()
        defaults = default_vals if isinstance(default_vals, dict) else {}
        if not relation or not can_read or not can_create:
            return {
                "enabled": False,
                "create_on_no_match": False,
                "match": "single_contains_or_exact",
                "name_field": "",
                "reason_code": "RELATION_CREATE_FORBIDDEN",
            }
        try:
            Model = self.env[relation]
            fields_map = Model.fields_get()
            rec_name = str(getattr(Model, "_rec_name", "") or "name").strip() or "name"
        except Exception:
            fields_map = {}
            rec_name = "name"
        if rec_name not in fields_map and "name" in fields_map:
            rec_name = "name"
        descriptor = fields_map.get(rec_name) if isinstance(fields_map, dict) else {}
        required_fields = [
            str(name or "").strip()
            for name, meta in (fields_map or {}).items()
            if isinstance(meta, dict) and bool(meta.get("required"))
        ]
        try:
            default_get_vals = Model.default_get([
                name
                for name in required_fields
                if name not in {rec_name, "display_name"} and name not in defaults
            ])
        except Exception:
            default_get_vals = {}
        unresolved_required = [
            name
            for name in required_fields
            if name not in {rec_name, "display_name"} and name not in defaults and name not in default_get_vals
        ]
        if not rec_name or not isinstance(descriptor, dict) or unresolved_required:
            return {
                "enabled": False,
                "create_on_no_match": False,
                "match": "single_contains_or_exact",
                "name_field": rec_name,
                "reason_code": "RELATION_REQUIRED_FIELDS_UNRESOLVED",
                "required_fields": unresolved_required,
            }
        return {
            "enabled": True,
            "create_on_no_match": True,
            "match": "single_contains_or_exact",
            "name_field": rec_name,
            "value_source": "typed_keyword",
            "reason_code": "INLINE_CREATE_READY",
        }

    def _relation_open_authority(self, relation_models, *, request_context=None):
        """Published relation open entries for the current principal.

        A relation open declaration is the same publication decision as a
        navigation entry: ``navigation.route_authority`` owns whether the
        principal may open a published ``(menu_id, action_id)`` pair, and native
        ``ir.ui.menu`` visibility is not a publication answer
        (``.agent/decisions/contract-first.yaml``). Returns the published pair
        set plus, per relation model, the first published page entry in
        authority bucket order so a caller never has to guess.
        """
        published_pairs = set()
        published_open_by_model = {}
        wanted = {str(model or "").strip() for model in relation_models if str(model or "").strip()}
        if not wanted:
            return published_pairs, published_open_by_model
        try:
            from odoo.addons.smart_core.delivery.runtime_route_authority import (
                build_runtime_route_authority,
                iter_published_pairs,
            )
        except Exception:
            return published_pairs, published_open_by_model
        authority = (
            build_runtime_route_authority(
                self.env,
                request_context=request_context,
            )
            if request_context is not None
            else build_runtime_route_authority(self.env)
        )
        ordered_pairs = [
            (menu_id, action_id)
            for menu_id, action_id in iter_published_pairs(authority)
            if menu_id and action_id
        ]
        published_pairs = set(ordered_pairs)
        if not ordered_pairs:
            return published_pairs, published_open_by_model
        action_ids = sorted({action_id for _menu_id, action_id in ordered_pairs})
        actions = self.env["ir.actions.act_window"].sudo().browse(action_ids).exists()
        action_by_id = {int(action.id): action for action in actions}
        for menu_id, action_id in ordered_pairs:
            action = action_by_id.get(int(action_id))
            if not action:
                continue
            model_name = str(action.res_model or "").strip()
            if model_name not in wanted or model_name in published_open_by_model:
                continue
            published_open_by_model[model_name] = (int(menu_id), action)
        return published_pairs, published_open_by_model

    def _build_relation_entry_map(self, relation_models, *, request_context=None):
        relation_models = sorted(str(m).strip() for m in (relation_models or []) if str(m).strip())
        if not relation_models:
            return {}
        user_group_ids = set(self.env.user.groups_id.ids)

        def _allowed_by_groups(record):
            group_ids = set(record.groups_id.ids)
            return not group_ids or bool(group_ids & user_group_ids)

        def _safe_can_create(model_name):
            try:
                return bool(self.env[model_name].check_access_rights("create", raise_exception=False))
            except Exception:
                return False
        def _safe_can_read(model_name):
            try:
                return bool(self.env[model_name].check_access_rights("read", raise_exception=False))
            except Exception:
                return False
        def _safe_can_write(model_name):
            try:
                return bool(self.env[model_name].check_access_rights("write", raise_exception=False))
            except Exception:
                return False
        def _safe_delete_policy(model_name):
            try:
                return resolve_unlink_policy(self.env, model_name)
            except Exception:
                return {
                    "model": model_name,
                    "allowed": False,
                    "delete_mode": "none",
                    "reason_code": "DELETE_POLICY_DENIED",
                    "message": _("当前模型未开放删除"),
                    "source": "delete_policy_error",
                    "requires_acl": True,
                    "requires_record_rule": True,
                    "dry_run_supported": True,
                }

        if request_context is None:
            published_pairs, published_open_by_model = self._relation_open_authority(
                relation_models,
            )
        else:
            published_pairs, published_open_by_model = self._relation_open_authority(
                relation_models,
                request_context=request_context,
            )
        entry_map = {}
        try:
            visible_menu_ids = set(self.env["ir.ui.menu"]._visible_menu_ids())
        except Exception:
            visible_menu_ids = set()
        action_by_model = {}
        menu_by_action = {}
        # 只为目标关系模型解析候选菜单，而不是浏览并扫描全部可见菜单。
        # ``_visible_menu_ids()`` 仍作为权限事实参与（候选菜单的祖先链必须可见），
        # 但候选集被缩小到 action.res_model 命中的菜单；选择顺序与原有
        # (sequence, id) 排序完全一致。
        candidate_menus = []
        if visible_menu_ids:
            candidate_action_ids = set(
                self.env["ir.actions.act_window"].sudo().search(
                    [("res_model", "in", sorted(relation_models))]
                ).ids
            )
            if candidate_action_ids:
                candidate_menu_ids = set(
                    self.env["ir.ui.menu"].sudo().search([
                        ("id", "in", sorted(visible_menu_ids)),
                        ("action", "in", [
                            "ir.actions.act_window,%d" % action_id
                            for action_id in sorted(candidate_action_ids)
                        ]),
                    ]).ids
                )
                candidate_menus = self.env["ir.ui.menu"].browse(
                    sorted(candidate_menu_ids)
                ).exists().sorted(key=lambda row: (row.sequence, row.id))
        for menu in candidate_menus:
            if not self._relation_menu_chain_is_visible(menu, visible_menu_ids):
                continue
            act = menu.action
            if not act or act._name != "ir.actions.act_window":
                continue
            if not _allowed_by_groups(menu) or not _allowed_by_groups(act):
                continue
            model_name = str(act.res_model or "").strip()
            if model_name not in relation_models or model_name in action_by_model:
                continue
            # A declared web-surface action is a configuration workspace, not a
            # record-open form; it must never hijack a relation field's record
            # navigation.
            if not _relation_action_is_record_open_form(act):
                continue
            action_by_model[model_name] = act
            menu_by_action[act.id] = menu.id

        def _open_entry(relation, action=None, menu_id=0, can_open=True, reason_code=""):
            entry = {
                "model": relation,
                "action_id": int(action.id) if action else None,
                "menu_id": int(menu_id) or None,
                "view_type": "form",
                "view_mode": str(action.view_mode or "form") if action else "form",
                "entry_intent": "open",
                "can_open": bool(can_open),
                "model_write_authority": _safe_can_write(relation),
                "can_read": _safe_can_read(relation),
                "can_create": _safe_can_create(relation),
                "delete_policy": _safe_delete_policy(relation),
                "source": "backend_contract",
            }
            if reason_code:
                entry["reason_code"] = reason_code
            return entry

        for relation in relation_models:
            act = action_by_model.get(relation)
            if not act:
                entry_map[relation] = _open_entry(
                    relation,
                    can_open=False,
                    reason_code="NO_VISIBLE_ACTION",
                )
                continue
            candidate_menu_id = int(menu_by_action.get(act.id) or 0)
            if (candidate_menu_id, int(act.id)) in published_pairs:
                entry_map[relation] = _open_entry(relation, action=act, menu_id=candidate_menu_id)
                continue
            published = published_open_by_model.get(relation)
            if published:
                menu_id, published_action = published
                entry_map[relation] = _open_entry(relation, action=published_action, menu_id=menu_id)
                continue
            # A native menu existed but the principal's published authority does
            # not carry it: never declare an opener the route guard would deny.
            entry_map[relation] = _open_entry(
                relation,
                can_open=False,
                reason_code="RELATION_ENTRY_NOT_PUBLISHED",
            )
        return entry_map

    # ---------------- 首屏数据 ----------------

    def apply_runtime_record_overlay(
        self,
        data,
        *,
        model_name,
        record_id,
        render_profile="",
    ):
        """Apply record-bound facts to a reusable page-contract base.

        The input may originate from a persisted static projection. This method
        is therefore the only bridge allowed to add record identity, record-rule
        rights and record-dependent action/access verdicts before terminal V2
        projection.
        """
        if not isinstance(data, dict) or not model_name:
            return data
        try:
            record_id = int(record_id or 0)
        except Exception:
            record_id = 0
        if record_id <= 0:
            return data
        profile = str(render_profile or "").strip().lower()
        if profile in {"read", "view"}:
            profile = "readonly"
        if profile not in {"create", "edit", "readonly"}:
            profile = "edit"

        data["record_id"] = record_id
        data["res_id"] = record_id
        data["render_profile"] = profile
        head = data.get("head") if isinstance(data.get("head"), dict) else {}
        head = dict(head)
        head["record_id"] = record_id
        head["res_id"] = record_id
        head["render_profile"] = profile
        data["head"] = head

        permissions = data.get("permissions") if isinstance(data.get("permissions"), dict) else {}
        permissions = dict(permissions)
        permissions["record"] = self._record_capability_block(self.env, model_name, record_id)
        data["permissions"] = permissions

        self._inject_record_version_contract(
            data,
            model_name=model_name,
            record_id=record_id,
            render_profile=profile,
        )
        self._inject_form_business_actions(
            data,
            model_name=model_name,
            record_id=record_id,
            render_profile=profile,
        )
        self._apply_render_profile_action_visibility(
            data,
            render_profile=profile,
            record_id=record_id,
        )
        self._sync_visible_form_required_markers(data)
        self._apply_access_policy(data, model_name=model_name)
        if isinstance(data.get("head"), dict) and isinstance(data.get("access_policy"), dict):
            data["head"]["access_policy"] = dict(data.get("access_policy") or {})
        return data

    def _fetch_initial_data(self, env, model, view_types, p, assembled):
        """
        拉取列表/表单首屏数据：
        - 列表：严格遵循 views.tree.columns 的顺序（如缺列，用 P0 严格列兜底）；
        - 自动继承 default_order/page_size；
        - 采用当前用户 env，确保 ORM 自动应用 ir.rule；
        """
        Model = env[model]
        fields_map = Model.fields_get()

        # 基础分页/排序/过滤
        domain = p.get("domain") or []
        limit = int(p.get("limit") or 50)
        offset = int(p.get("offset") or 0)
        order = p.get("order") or getattr(Model, "_order", "id") or "id"

        out = {}
        # 决定用于列表数据的视图类型（优先用户指定）
        preferred = p.get("view_type")
        vt_candidates = [preferred] if preferred in ("tree", "kanban") else []
        vt_candidates += [vt for vt in (view_types or []) if vt in ("tree", "kanban")]
        list_vt = vt_candidates[0] if vt_candidates else "tree"

        # 列表数据：tree/kanban 任一存在即返回 list
        if any(vt in ("tree", "kanban") for vt in (view_types or ["tree"])):
            view_cols_cfg = []
            view_order_cfg = None
            view_page_size = None

            try:
                # 从 assembled 中优先读取 view 契约里的 columns/default_order/page_size
                assembled_views = assembled.get("views") if isinstance(assembled, dict) else None
                arch = assembled_views.get(list_vt) if isinstance(assembled_views, dict) else None
                arch = arch if isinstance(arch, dict) else {}
                view_cols_cfg = list(arch.get("columns") or [])
                view_order_cfg = arch.get("default_order") or arch.get("order")
                view_page_size = arch.get("page_size")
            except Exception:
                pass

            # ★ P0：基于严格列/契约列做安全规范化，过滤隐字段/one2many
            cols = normalize_cols_safely(view_cols_cfg, fields_map)
            order = p.get("order") or view_order_cfg or order
            limit = int(p.get("limit") or view_page_size or limit)

            # 调试日志：记录列顺序来源与最终列
            _logger.debug("COLUMN_ORDER_DEBUG: model=%s list_vt=%s", model, list_vt)
            _logger.debug("COLUMN_ORDER_DEBUG: XML解析列顺序 view_cols=%s", view_cols_cfg)
            _logger.debug("COLUMN_ORDER_DEBUG: 最终输出列顺序 cols=%s", cols)
            _logger.debug("LIST etl: vt=%s model=%s cols=%s limit=%s order=%s", list_vt, model, cols, limit, order)

            # 搜索 & 读取：只读所需列，减少 IO/序列化负担（自动应用记录规则）
            recs = Model.search(domain, order=order, limit=limit, offset=offset)
            rows = recs.read(cols)
            total = Model.search_count(domain)
            next_offset = (offset + len(rows)) if offset + len(rows) < total else None
            out["list"] = {"records": rows, "total": total, "next_offset": next_offset}

        # 表单数据：表单视图且传了 record_id 才读取，避免列表请求混入记录事实。
        requested_view_type = str(p.get("view_type") or p.get("viewType") or "").strip().lower()
        wants_form_record = (
            p.get("record_id")
            and str(p["record_id"]).strip().lower() != "new"
            and (
                requested_view_type in {"form", ""}
                or "form" in (view_types or [])
            )
        )
        if wants_form_record:
            rec = Model.browse(int(p["record_id"]))
            if rec.exists():
                form_fields = []
                form_layout = {}
                form_view = assembled.get("views", {}).get("form", {}) if isinstance(assembled.get("views"), dict) else {}
                try:
                    form_layout = form_view.get("layout") if isinstance(form_view, dict) else {}
                    form_fields = self._collect_form_fields(form_layout, fields_map=fields_map)
                    modifier_fields = self._collect_modifier_dependency_fields(
                        form_view,
                        assembled.get("buttons"),
                        assembled.get("toolbar"),
                        fields_map=fields_map,
                    )
                    form_fields.extend(
                        name for name in modifier_fields if name not in form_fields
                    )
                    if not form_fields:
                        vcfg = self.su_env["app.view.config"].sudo().search([("model", "=", model), ("view_type", "=", "form")], limit=1)
                        form_layout = (vcfg.arch_parsed or {}).get("layout") or {}
                        form_fields = self._collect_form_fields(form_layout, fields_map=fields_map)
                    if not form_fields:
                        form_fields = list(fields_map.keys())[:20]
                except Exception:
                    # 兜底：取前 20 个字段，避免一次性 read 全量大字段
                    form_fields = list(fields_map.keys())[:20]
                form_fields = [name for name in form_fields if name in fields_map]
                out["record"] = rec.read(form_fields)[0] if form_fields else {"id": rec.id, "display_name": rec.display_name}
                out["form_layout"] = form_layout
        return out

    def _collect_form_fields(self, layout, fields_map=None):
        """
        从 form 布局树中递归收集字段名，用于决定 read() 的字段集合。
        """
        fields_map = fields_map if isinstance(fields_map, dict) else {}
        names = []

        def walk(node):
            if isinstance(node, list):
                for child in node:
                    walk(child)
                return
            if not node or not isinstance(node, dict):
                return
            if node.get('type') == 'field':
                n = node.get('name')
                if n and (not fields_map or n in fields_map) and n not in names:
                    names.append(n)
                descriptor = fields_map.get(n) if isinstance(fields_map.get(n), dict) else {}
                if descriptor.get("type") in {"one2many", "many2many"}:
                    return
            for ch in node.get('children', []) or []:
                walk(ch)

        walk(layout or {})
        return names

    @staticmethod
    def _collect_modifier_dependency_fields(*sources, fields_map=None):
        """Collect fields required to evaluate normalized modifier ASTs."""
        known_fields = fields_map.keys() if isinstance(fields_map, dict) and fields_map else None
        return collect_modifier_dependency_fields(*sources, known_fields=known_fields)

    def _to_fields_map(self, fields, env=None, model=None):
        """
        将多种字段描述格式统一为 {name:{name,string,type,relation,...}}：
        - 支持完整 dict、(name,label) 元组、"name" 简写；
        - 若提供 env+model，则从模型元数据补齐类型/显示名/关联模型。
        """
        res = {}
        meta = {}
        if env is not None and model:
            try:
                m = env[model]
                translated_fields = m.fields_get()
                def _resolve_selection(field_obj):
                    raw = getattr(field_obj, "selection", None)
                    if isinstance(raw, (list, tuple)):
                        return list(raw)
                    if isinstance(raw, str):
                        method = getattr(m, raw, None)
                        if callable(method):
                            try:
                                resolved = method()
                                if isinstance(resolved, (list, tuple)):
                                    return list(resolved)
                            except Exception:
                                return []
                    if callable(raw):
                        try:
                            resolved = raw(m)
                            if isinstance(resolved, (list, tuple)):
                                return list(resolved)
                        except Exception:
                            return []
                    return []

                def _resolve_domain(field_obj):
                    raw = getattr(field_obj, "domain", None)
                    if isinstance(raw, (list, tuple, str)):
                        return raw
                    return None

                meta = {}
                for k, f in m._fields.items():
                    translated = translated_fields.get(k, {}) if isinstance(translated_fields, dict) else {}
                    meta[k] = {
                        "type": translated.get("type") or getattr(f, "type", None),
                        "string": translated.get("string") or getattr(f, "string", None) or k,
                        "relation": translated.get("relation") or getattr(f, "comodel_name", None),
                        "relation_field": getattr(f, "inverse_name", None),
                        "model_field": getattr(f, "model_field", None),
                        "readonly": bool(translated.get("readonly", getattr(f, "readonly", False))),
                        "required": bool(translated.get("required", getattr(f, "required", False))),
                        "help": translated.get("help") or getattr(f, "help", None) or "",
                        "domain": translated.get("domain") or _resolve_domain(f),
                        "selection": translated.get("selection") or _resolve_selection(f),
                        "digits": translated.get("digits") or getattr(f, "digits", None),
                        "currency_field": translated.get("currency_field") or getattr(f, "currency_field", None),
                    }
                temporal = project_declared_field_temporal(meta[k]["type"])
                if temporal:
                    meta[k]["temporal"] = temporal
            except Exception:
                meta = {}

        def add_field(name, string=None, ftype=None, extra=None):
            if not name:
                return
            meta_info = meta.get(name, {}) or {}
            localized_selection = meta_info.get("selection") or []
            field_type = str(ftype or meta_info.get("type") or "char").strip()
            info = {
                "name": name,
                "string": meta_info.get("string") or string or name,
                "type": field_type,
                "readonly": bool(meta_info.get("readonly", False)),
                "required": bool(meta_info.get("required", False)),
            }
            temporal = project_declared_field_temporal(field_type)
            if temporal:
                info["temporal"] = temporal
            if meta_info.get("help"):
                info["help"] = meta_info["help"]
            if meta_info.get("relation"):
                info["relation"] = meta_info["relation"]
            if meta_info.get("relation_field"):
                info["relation_field"] = meta_info["relation_field"]
            if meta_info.get("model_field"):
                info["model_field"] = meta_info["model_field"]
            domain = meta_info.get("domain")
            if domain not in (None, ""):
                info["domain"] = domain
            if localized_selection:
                info["selection"] = localized_selection
            digits = meta_info.get("digits")
            if isinstance(digits, (list, tuple)) and len(digits) == 2:
                info["digits"] = list(digits)
            currency_field = str(meta_info.get("currency_field") or "").strip()
            if currency_field:
                info["currency_field"] = currency_field
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if v is None:
                        continue
                    if k == "selection" and localized_selection:
                        continue
                    info[k] = v
            temporal = project_declared_field_temporal(info.get("type"))
            if temporal:
                info["temporal"] = temporal
            else:
                info.pop("temporal", None)
            res[name] = info

        for f in (fields or []):
            if isinstance(f, dict):
                name = f.get("name") or f.get("field") or f.get("id")
                if not name:
                    continue
                extra = {}
                if "readonly" in f:
                    extra["readonly"] = bool(f.get("readonly"))
                if "required" in f:
                    extra["required"] = bool(f.get("required"))
                if "domain" in f:
                    extra["domain"] = f.get("domain")
                if "context" in f:
                    extra["context"] = f.get("context") or {}
                if "selection" in f:
                    extra["selection"] = f.get("selection") or []
                elif "options" in f:
                    extra["selection"] = f.get("options") or []
                if "invisible" in f:
                    extra["invisible"] = f.get("invisible")
                for key in (
                    "relation",
                    "relation_field",
                    "model_field",
                    "digits",
                    "currency_field",
                    "widget",
                    "componentKey",
                ):
                    if key in f:
                        extra[key] = f.get(key)
                add_field(
                    name,
                    f.get("label") or f.get("string"),
                    f.get("type"),
                    extra,
                )
            elif isinstance(f, (list, tuple)) and len(f) >= 1:
                name = str(f[0]).strip()
                label = str(f[1]).strip() if len(f) > 1 and f[1] is not None else None
                add_field(name, label)
            elif isinstance(f, str):
                name = f.strip()
                if name:
                    add_field(name)
        return res
