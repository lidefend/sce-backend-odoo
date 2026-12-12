# -*- coding: utf-8 -*-
from __future__ import annotations

import logging
from pathlib import Path
from uuid import uuid4

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.core.project_context import selected_company_id_from_context

from ..services.industry_product_configuration_capability import (
    build_catalog,
    build_user_capabilities,
    load_manifest,
    resolve_audiences,
)


_logger = logging.getLogger(__name__)


MODULE_MANIFEST = (
    Path(__file__).resolve().parents[1]
    / "data/industry_product_configuration_capability_v1.json"
)


class ProductConfigurationCapabilityCatalogHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "product.configuration.capability.catalog"
    DESCRIPTION = "Project the P1 industry product capability catalog for the current user"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = ["base.group_user"]

    def _trace_id(self) -> str:
        if isinstance(self.context, dict):
            value = str(self.context.get("trace_id") or "").strip()
            if value:
                return value
        return "product_cap_%s" % uuid4().hex[:12]

    @staticmethod
    def source_authority_contract() -> dict:
        return {
            "kind": "industry_product_configuration_capability_projection",
            "authorities": [
                "config/industry_product_configuration_capability_v1.json",
                "smart_core.delivery.effective_delivery_service",
                "native menus/actions with ACL and record rules",
                "published product release and current-company scene enablement",
            ],
            "projection_only": True,
            "formal_product_layer": "P1",
            "excluded_audiences": ["platform_admin", "support"],
            "runtime_carrier": "smart_construction_core.handlers.industry_product_configuration_capability",
        }

    def handle(self, payload=None, ctx=None):
        trace_id = self._trace_id()
        try:
            manifest = load_manifest(MODULE_MANIFEST)
        except Exception as exc:
            reason = "PRODUCT_CAPABILITY_MANIFEST_MISSING"
            message = str(exc) or "product capability manifest is unavailable"
            return {
                "ok": False,
                "data": {
                    "success": False,
                    "reason_code": reason,
                    "message": message,
                },
                "error": {
                    "code": reason,
                    "reason_code": reason,
                    "message": message,
                },
                "code": 500,
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "trace_id": trace_id,
                    "source_authority": self.source_authority_contract(),
                },
            }
        request_context = payload.get("context") if isinstance(payload, dict) else None
        params = self.params if payload is None else payload
        if isinstance(params, dict) and isinstance(params.get("params"), dict):
            params = params["params"]
        data = build_catalog(manifest, resolve_audiences(self.env.user))
        if isinstance(params, dict) and params.get("projection") == "login_home":
            data = {"schema_version": data["schema_version"], "login_home": data["login_home"]}
        else:
            env = self.env
            company_id = selected_company_id_from_context(params, request_context or ctx or self.context)
            if company_id:
                authorized = set(env.user._sc_authorized_company_ids())
                allowed = list(env.context.get("allowed_company_ids") or sorted(authorized))
                if company_id not in authorized or company_id not in allowed:
                    return {"ok": False, "code": 403, "error": {
                        "code": 403, "reason_code": "PLATFORM_COMPANY_NOT_AUTHORIZED",
                        "message": "当前账号无权使用所选公司。",
                    }}
                env = env(context={**env.context, "allowed_company_ids": [
                    company_id, *(other for other in allowed if other != company_id),
                ]})
            try:
                data["user_capabilities"] = build_user_capabilities(env)
            except Exception:
                _logger.exception("Personal capability scenario projection failed")
                reason = "NATIVE_CAPABILITY_PROJECTION_UNAVAILABLE"
                message = "当前公司的场景入口暂时无法读取。"
                return {
                    "ok": False,
                    "data": {
                        "success": False,
                        "reason_code": reason,
                        "message": message,
                    },
                    "error": {
                        "code": reason,
                        "reason_code": reason,
                        "message": message,
                    },
                    "code": 500,
                    "meta": {
                        "intent": self.INTENT_TYPE,
                        "trace_id": trace_id,
                        "source_authority": self.source_authority_contract(),
                    },
                }
        data["success"] = True
        data["reason_code"] = "OK"
        return {
            "ok": True,
            "data": data,
            "meta": {
                "intent": self.INTENT_TYPE,
                "trace_id": trace_id,
                "source_authority": self.source_authority_contract(),
            },
        }
