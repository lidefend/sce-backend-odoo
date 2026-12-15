"""Whole-scope analysis of the current published Scene and native view."""

from odoo.exceptions import AccessError, UserError
from odoo.osv.expression import AND, OR

from ..core.base_handler import BaseIntentHandler
from ..core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from ..core.intent_operation_policy import nested_params
from ..core.native_analysis_query import AnalysisQueryError, run_native_analysis
from ..core.project_context import (
    apply_business_scope_domain,
    project_scope_domain,
    selected_company_id_from_context,
    selected_operation_strategy_from_context,
    selected_project_id_from_context,
)
from ..delivery.runtime_route_authority import (
    evaluate_published_action_data_scope,
    iter_published_entries,
    published_route_authority,
)


REQUEST_KEYS = {
    "scene_key", "view_type", "query_revision", "dimensions", "measures",
    "filters", "project_id", "offset", "limit", "drilldown", "pivot_axes", "intervals",
    # The standard Intent carrier also sends the selected business context.
    "context", "current_project_id", "company_id", "current_company_id",
    "operation_strategy", "operationStrategy", "lang", "tz",
    "search_filter", "favorite_filter", "search_term",
}


def _search_scope(model, scoped, entry, contract, params):
    search = contract.get("searchContract") or {}
    domains = [scoped]
    for param, collection, identity in (
        ("search_filter", "filters", "key"),
        ("favorite_filter", "saved_filters", "id"),
    ):
        if param not in params:
            continue
        requested = params[param]
        matches = [row for row in search.get(collection) or []
                   if isinstance(row, dict) and str(row.get(identity, "")) == requested]
        if not isinstance(requested, str) or not requested or len(matches) != 1:
            raise AnalysisQueryError("ANALYSIS_FILTER_UNAVAILABLE", "当前视图无法应用所选筛选", 422)
        row = matches[0]
        _, domain, filter_context = evaluate_published_action_data_scope(model.env, {
            "model": entry["model"],
            "domain": row.get("domain_raw") or row.get("domain"),
            "context": row.get("context_raw") or row.get("context"),
        })
        if filter_context:
            raise AnalysisQueryError("ANALYSIS_FILTER_CONTEXT_UNAVAILABLE", "当前分析暂不支持该筛选上下文", 422)
        domains.append(domain)
    declared_fields = {row.get("name") or row.get("field") for row in search.get("fields") or []}
    term = params.get("search_term", "")
    if not isinstance(term, str) or len(term) > 200:
        raise AnalysisQueryError("ANALYSIS_SEARCH_INVALID", "分析搜索内容无效")
    if term.strip():
        searchable = [name for name in sorted(declared_fields - {None, ""})
                      if name in model._fields and model._fields[name].type in {"char", "text"}]
        if not searchable:
            raise AnalysisQueryError("ANALYSIS_SEARCH_UNAVAILABLE", "该分析视图缺少可用的原生文本搜索字段", 422)
        model.check_field_access_rights("read", searchable)
        domains.append(OR([[(name, "ilike", term.strip())] for name in searchable]))
    return AND(domains), declared_fields


class ApiDataAggregateHandler(BaseIntentHandler):
    INTENT_TYPE = "api.data.aggregate"
    DESCRIPTION = "Published Scene whole-scope native view analysis"
    EXECUTION_POLICIES = ("read",)
    EXECUTION_FAMILY = "native_crud"
    SOURCE_KIND = "native_analysis_execution"
    SOURCE_AUTHORITIES = ("published.scene", "ir.actions.act_window", "ir.ui.view", "odoo.orm")

    def handle(self, payload=None, ctx=None):
        params = nested_params(payload if payload is not None else self.params)
        try:
            return self._aggregate(params), {}
        except AnalysisQueryError as exc:
            return self._error(exc.status, exc.reason, str(exc))
        except AccessError:
            return self._error(403, "ANALYSIS_SCOPE_DENIED", "当前用户无权读取该分析范围")
        except (ValueError, UserError):
            return self._error(422, "ANALYSIS_QUERY_UNAVAILABLE", "当前原生分析查询无法执行")

    @staticmethod
    def _error(status, reason, message):
        return {"ok": False, "code": status, "error": {"code": reason, "reason_code": reason, "message": message}}

    def _aggregate(self, params):
        scene = params.get("scene_key")
        view_type = params.get("view_type")
        revision = params.get("query_revision")
        project = params.get("project_id")
        request_context = params.get("context", {})
        if (
            params.keys() - REQUEST_KEYS or not isinstance(scene, str) or not scene.strip()
            or view_type not in ("pivot", "graph") or not isinstance(revision, str) or not revision
            or not isinstance(request_context, dict)
            or (project is not None and (type(project) is not int or project <= 0))
        ):
            raise AnalysisQueryError("ANALYSIS_REQUEST_INVALID", "分析请求必须提供场景、视图及契约版本")
        if any(source.get(key) for source in (self.context, request_context)
               for key in ("preview_token", "business_config_preview_token")):
            raise AccessError("ANALYSIS_PREVIEW_NOT_AUTHORIZED")
        company = self.env.company.id
        if any(
            selected_company_id_from_context(source) not in (0, company)
            for source in (params, request_context, self.env.context)
        ):
            raise AccessError("ANALYSIS_COMPANY_SCOPE_MISMATCH")
        authority = published_route_authority(self.env)
        entries = [
            row for row in iter_published_entries(authority)
            if (row.get("scene_key") == scene or any(
                ref.get("scene_key") == scene for ref in row.get("scene_references") or []
                if isinstance(ref, dict)
            ))
            and row.get("allowed") is not False and row.get("allowed_operation") in {"read", "write"}
        ]
        if len(entries) != 1 or (authority.get("principal_scope") or {}).get("company_id") != company:
            raise AccessError("ANALYSIS_SCENE_NOT_AUTHORIZED")
        entry = entries[0]
        if (entry.get("action_model") != "ir.actions.act_window" or not entry.get("action_id")
                or entry.get("context_requirements") or not entry.get("model")):
            raise AccessError("ANALYSIS_SCENE_TARGET_UNAVAILABLE")

        # The page owner resolves the actual effective view and field projection.
        result = self.execute_intent("ui.contract.v2", payload={"params": {
            "source_type": "scene_contract",
            "scene_key": scene,
            "view_type": view_type,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }})
        reply = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        if not reply.get("ok") or not isinstance(reply.get("data"), dict):
            raise AccessError("ANALYSIS_VIEW_NOT_AUTHORIZED")
        contract = reply["data"]
        target = contract.get("sceneEnvelope", {}).get("nativeTarget", {})
        if (
            target.get("actionId") != entry["action_id"]
            or (target.get("menuId") or 0) != (entry.get("menu_id") or 0)
            or target.get("model") != entry["model"]
            or contract.get("pageInfo", {}).get("viewType") != view_type
        ):
            raise AccessError("ANALYSIS_VIEW_NOT_AUTHORIZED")
        profile = (contract.get("layoutContract") or {}).get(f"{view_type}Profile")
        if not profile:
            raise AnalysisQueryError("ANALYSIS_PROFILE_UNAVAILABLE", "当前视图缺少原生分析声明", 422)
        if revision != profile.get("queryRevision"):
            raise AnalysisQueryError("ANALYSIS_CONTRACT_CHANGED", "分析视图契约已更新，请重新打开页面", 409)

        env = self.env(context={
            "allowed_company_ids": [company],
            "lang": self.env.lang,
            "tz": self.env.user.tz or "UTC",
        })
        context, domain, _ = evaluate_published_action_data_scope(env, entry)
        if any(key.startswith("search_default_") and value for key, value in context.items()):
            raise AnalysisQueryError("ANALYSIS_DEFAULT_FILTER_UNAVAILABLE", "当前分析视图的默认筛选尚未接入", 422)
        model = env[entry["model"]].with_context(context).sudo(False)
        scopes = (params, request_context, self.env.context, context)
        projects = {selected_project_id_from_context(source) for source in scopes} - {0}
        if project:
            projects.add(project)
        strategies = {selected_operation_strategy_from_context(source) for source in scopes} - {""}
        if len(projects) > 1:
            raise AccessError("ANALYSIS_PROJECT_SCOPE_MISMATCH")
        if len(strategies) > 1:
            raise AccessError("ANALYSIS_OPERATION_SCOPE_MISMATCH")
        selected = next(iter(projects), 0)
        if selected and not project_scope_domain(model, selected):
            raise AnalysisQueryError("ANALYSIS_PROJECT_SCOPE_UNAVAILABLE", "当前报表未提供项目范围", 422)
        scoped, _ = apply_business_scope_domain(model, domain, {
            "company_id": company,
            "current_project_id": selected,
            "operation_strategy": next(iter(strategies), ""),
        }, context)
        scoped, search_fields = _search_scope(model, scoped, entry, contract, params)
        return run_native_analysis(model, scoped, profile, params, search_fields=search_fields)
