# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Any, Dict, List

def coerce_positive_id(raw: Any) -> int:
    try:
        value = int(raw or 0)
    except Exception:
        return 0
    return value if value > 0 else 0


def resolve_project_id(
    params: Dict[str, Any] | None,
    ctx: Dict[str, Any] | None,
    *,
    payload: Dict[str, Any] | None = None,
    include_param_record_id: bool = True,
    include_project_context: bool = True,
    include_ctx_record_id: bool = True,
    ctx_record_model_only: str = "",
) -> int:
    params = params or {}
    ctx = ctx or {}
    payload = payload or {}
    candidates: List[Any] = [params.get("project_id")]
    if payload:
        candidates.append(payload.get("project_id"))
    if include_param_record_id:
        candidates.append(params.get("record_id"))
    if include_project_context:
        project_context = params.get("project_context")
        if isinstance(project_context, dict):
            candidates.append(project_context.get("project_id"))
    candidates.append(ctx.get("project_id"))
    if include_ctx_record_id:
        if not ctx_record_model_only or str(ctx.get("model") or "").strip() == ctx_record_model_only:
            candidates.append(ctx.get("record_id"))
    for item in candidates:
        project_id = coerce_positive_id(item)
        if project_id > 0:
            return project_id
    return 0


def resolve_company_id(params: Dict[str, Any] | None, ctx: Dict[str, Any] | None) -> int:
    params = params or {}
    ctx = ctx or {}
    for raw in (params.get("company_id"), params.get("current_company_id"), ctx.get("company_id")):
        company_id = coerce_positive_id(raw)
        if company_id > 0:
            return company_id
    return 0


def resolve_company_scope_input(
    params: Dict[str, Any] | None,
    ctx: Dict[str, Any] | None,
):
    """Preserve whether the client omitted or explicitly supplied company_id."""

    from odoo.addons.smart_construction_core.services.project_authorization_service import (
        COMPANY_SCOPE_NOT_PROVIDED,
    )

    params = params or {}
    ctx = ctx or {}
    for source, key in (
        (params, "company_id"),
        (params, "current_company_id"),
        (ctx, "company_id"),
    ):
        if key in source:
            return source.get(key)
    return COMPANY_SCOPE_NOT_PROVIDED


def resolve_operation_strategy(params: Dict[str, Any] | None, ctx: Dict[str, Any] | None) -> str:
    for source in (params or {}, ctx or {}):
        value = str(source.get("operation_strategy") or source.get("operationStrategy") or "").strip()
        if value in {"direct", "joint"}:
            return value
    return ""


class ProjectContextResolverMixin:
    PROJECT_ID_PARAM_RECORD_ID = True
    PROJECT_ID_PROJECT_CONTEXT = True
    PROJECT_ID_CTX_RECORD_ID = True
    PROJECT_ID_CTX_RECORD_MODEL_ONLY = ""
    PROJECT_ID_INCLUDE_HANDLER_PAYLOAD = False

    @staticmethod
    def _coerce_project_id(raw: Any) -> int:
        return coerce_positive_id(raw)

    def _resolve_project_id(self, params: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        from odoo.addons.smart_core.core.project_context import (
            selected_project_id_from_context,
        )

        payload = getattr(self, "payload", None)
        requested_project_id = resolve_project_id(
            params,
            ctx,
            payload=payload if self.PROJECT_ID_INCLUDE_HANDLER_PAYLOAD and isinstance(payload, dict) else None,
            include_param_record_id=bool(self.PROJECT_ID_PARAM_RECORD_ID),
            include_project_context=bool(self.PROJECT_ID_PROJECT_CONTEXT),
            include_ctx_record_id=bool(self.PROJECT_ID_CTX_RECORD_ID),
            ctx_record_model_only=str(self.PROJECT_ID_CTX_RECORD_MODEL_ONLY or ""),
        )
        selected_project_id = selected_project_id_from_context(params, ctx)
        if selected_project_id:
            if requested_project_id and requested_project_id != selected_project_id:
                return 0
            return selected_project_id
        return requested_project_id

    def _resolve_company_id(self, params: Dict[str, Any], ctx: Dict[str, Any]) -> int:
        return resolve_company_id(params, ctx)

    def _resolve_company_scope_input(self, params: Dict[str, Any], ctx: Dict[str, Any]):
        return resolve_company_scope_input(params, ctx)

    def _resolve_project_scope(self, params: Dict[str, Any], ctx: Dict[str, Any]):
        """Resolve under server-owned company scope before any payload work."""

        from odoo.addons.smart_construction_core.services.project_authorization_service import (
            ProjectAuthorizationService,
        )

        return ProjectAuthorizationService(self.env).resolve(
            project_id=self._resolve_project_id(params, ctx),
            company_id=self._resolve_company_scope_input(params, ctx),
        )

    @staticmethod
    def _resolve_operation_strategy(params: Dict[str, Any], ctx: Dict[str, Any]) -> str:
        return resolve_operation_strategy(params, ctx)
