# -*- coding: utf-8 -*-
from __future__ import annotations

import time
from typing import Any, Dict

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.core.scene_contract_builder import attach_release_surface_scene_contract
from odoo.addons.smart_core.orchestration.project_plan_bootstrap_scene_orchestrator import (
    ProjectPlanBootstrapSceneOrchestrator,
)
from odoo.addons.smart_construction_core.handlers.reason_codes import (
    REASON_PROJECT_CONTEXT_MISSING,
    REASON_PROJECT_NOT_FOUND,
)
from odoo.addons.smart_construction_core.handlers.project_context_resolver import (
    ProjectContextResolverMixin,
)
from odoo.addons.smart_construction_scene.services.project_management_entry_target import (
    resolve_project_management_entry_target,
)


class ProjectPlanBootstrapEnterHandler(ProjectContextResolverMixin, BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "project.plan_bootstrap.enter"
    DESCRIPTION = "返回项目计划编排最小 scene-ready contract"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["base.group_user"]

    @staticmethod
    def _missing_project_lifecycle_hints() -> Dict[str, Any]:
        return {
            "stage": "no_project_context",
            "first_action": "create_project",
            "primary_action_label": "创建项目",
            "suggested_action_intent": "project.initiation.enter",
            "suggested_action_title": "创建项目",
        }

    def handle(self, payload=None, ctx=None):
        ts0 = time.time()
        params = payload or self.params or {}
        if isinstance(params, dict) and isinstance(params.get("params"), dict):
            params = params.get("params") or {}
        ctx = ctx or {}
        project_id = self._resolve_project_id(params, ctx)
        if project_id <= 0:
            source_authority = ProjectPlanBootstrapSceneOrchestrator(
                self.env
            ).source_authority_contract()
            return {
                "ok": False,
                "code": 400,
                "error": {
                    "code": "PROJECT_CONTEXT_MISSING",
                    "message": "缺少 project_id，无法进入计划编排场景",
                    "suggested_action": "fix_input",
                },
                "data": {
                    "lifecycle_hints": self._missing_project_lifecycle_hints(),
                    "suggested_action_payload": {
                        "intent": "project.initiation.enter",
                        "reason_code": REASON_PROJECT_CONTEXT_MISSING,
                        "params": {
                            "reason_code": REASON_PROJECT_CONTEXT_MISSING,
                        },
                    },
                },
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "elapsed_ms": int((time.time() - ts0) * 1000),
                    "trace_id": str((self.context or {}).get("trace_id") or ""),
                    "source_authority": source_authority,
                },
            }
        resolution = self._resolve_project_scope(params, ctx)
        orchestrator = ProjectPlanBootstrapSceneOrchestrator(resolution.env)
        source_authority = orchestrator.source_authority_contract()
        if not resolution.available:
            return {
                "ok": False,
                "code": 404,
                "error": {
                    "code": "PROJECT_NOT_FOUND",
                    "message": "项目不存在或当前账号不可访问",
                    "suggested_action": "fix_input",
                },
                "data": {
                    "lifecycle_hints": self._missing_project_lifecycle_hints(),
                    "suggested_action_payload": {
                        "intent": "project.initiation.enter",
                        "reason_code": REASON_PROJECT_NOT_FOUND,
                        "params": {
                            "reason_code": REASON_PROJECT_NOT_FOUND,
                        },
                    },
                },
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "elapsed_ms": int((time.time() - ts0) * 1000),
                    "trace_id": str((self.context or {}).get("trace_id") or ""),
                    "source_authority": source_authority,
                },
            }

        project_id = int(resolution.project.id)
        orchestrator._service.bind_authorized_resolution(resolution)
        data = orchestrator.build_entry(project_id=project_id, context=ctx)
        target = resolve_project_management_entry_target(resolution.env)
        data = attach_release_surface_scene_contract(
            data,
            product_key="fr2",
            capability="delivery.fr2.project_flow",
            route=str(target.get("route") or ""),
            diagnostics_ref=self.INTENT_TYPE,
            trace_id=str((self.context or {}).get("trace_id") or ""),
        )
        return {
            "ok": True,
            "data": data,
            "meta": {
                "intent": self.INTENT_TYPE,
                "elapsed_ms": int((time.time() - ts0) * 1000),
                "trace_id": str((self.context or {}).get("trace_id") or ""),
                "source_authority": source_authority,
            },
        }
