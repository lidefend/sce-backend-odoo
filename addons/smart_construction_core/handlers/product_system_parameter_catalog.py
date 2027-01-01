# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler

from ..services.product_system_parameter_catalog import (
    build_catalog,
    impact_preview,
    load_manifest,
)
from ..services.role_catalog_contract import load_database_role_contract
from ..services.locked_menu_policy_contract import role_catalog
from ..services.product_system_parameter_change import read_parameter_value


MODULE_MANIFEST = (
    Path(__file__).resolve().parents[1]
    / "data/product_system_parameter_catalog_v1.json"
)

CONFIG_ADMIN_GROUPS = [
    "smart_construction_core.group_sc_cap_business_config_admin",
    "smart_construction_core.group_sc_super_admin",
]


class ProductSystemParameterCatalogHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = "sc.product.system_parameter.catalog"
    DESCRIPTION = "Project the controlled product system parameter catalog"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = CONFIG_ADMIN_GROUPS
    TENANT_CONFIG_ADMIN_ALLOWED = True

    def _trace_id(self) -> str:
        if isinstance(self.context, dict):
            value = str(self.context.get("trace_id") or "").strip()
            if value:
                return value
        return "param_cat_%s" % uuid4().hex[:12]

    @staticmethod
    def source_authority_contract() -> dict:
        return {
            "kind": "product_system_parameter_catalog_projection",
            "authorities": [
                "config/product_system_parameter_catalog_v1.json",
                "res.company",
                "res.groups",
            ],
            "projection_only": True,
            "runtime_carrier": "smart_construction_core.handlers.product_system_parameter_catalog",
        }

    def handle(self, payload=None, ctx=None):
        trace_id = self._trace_id()
        try:
            manifest = load_manifest(MODULE_MANIFEST)
        except Exception as exc:
            reason = "PRODUCT_SYSTEM_PARAMETER_MANIFEST_MISSING"
            message = str(exc) or "product system parameter catalog is unavailable"
            return {
                "ok": False,
                "data": {"success": False, "reason_code": reason, "message": message},
                "error": {"code": reason, "reason_code": reason, "message": message},
                "code": 500,
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "trace_id": trace_id,
                    "source_authority": self.source_authority_contract(),
                },
            }
        data = build_catalog(manifest)
        catalog = role_catalog(load_database_role_contract(self.env))
        role_labels = {r["role_code"]: r["label"] for r in catalog.get("default_roles", [])}
        for row in data["parameters"]:
            row["scope_label"] = "当前公司" if row["scope"] == "company" else ""
            row["maintainer_role_label"] = role_labels.get(row["maintainer_role"], "")
            if not row["available"]:
                continue
            try:
                current_value = read_parameter_value(self.env, row["key"])
            except Exception:
                current_value = None
            if current_value is not None:
                row["current_value"] = current_value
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


class ProductSystemParameterPreviewHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "configuration_lifecycle"
    INTENT_TYPE = "sc.product.system_parameter.preview"
    DESCRIPTION = "Preview the impact of a proposed system parameter change"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    REQUIRED_GROUPS = CONFIG_ADMIN_GROUPS
    TENANT_CONFIG_ADMIN_ALLOWED = True

    def _trace_id(self) -> str:
        if isinstance(self.context, dict):
            value = str(self.context.get("trace_id") or "").strip()
            if value:
                return value
        return "param_preview_%s" % uuid4().hex[:12]

    @staticmethod
    def source_authority_contract() -> dict:
        return {
            "kind": "product_system_parameter_preview",
            "authorities": [
                "config/product_system_parameter_catalog_v1.json",
                "res.groups",
            ],
            "projection_only": True,
            "runtime_carrier": "smart_construction_core.handlers.product_system_parameter_catalog",
        }

    def handle(self, params=None, ctx=None):
        trace_id = self._trace_id()
        try:
            manifest = load_manifest(MODULE_MANIFEST)
        except Exception as exc:
            reason = "PRODUCT_SYSTEM_PARAMETER_MANIFEST_MISSING"
            message = str(exc) or "product system parameter catalog is unavailable"
            return {
                "ok": False,
                "data": {"success": False, "reason_code": reason, "message": message},
                "error": {"code": reason, "reason_code": reason, "message": message},
                "code": 500,
                "meta": {
                    "intent": self.INTENT_TYPE,
                    "trace_id": trace_id,
                    "source_authority": self.source_authority_contract(),
                },
            }
        params = params if isinstance(params, dict) else {}
        result = impact_preview(
            manifest,
            params.get("parameter_key"),
            params.get("proposed_value"),
        )
        result["success"] = bool(result.get("ok"))
        result["reason_code"] = "OK" if result.get("ok") else str(result.get("reason") or "REJECTED").upper()
        return {
            "ok": True,
            "data": result,
            "meta": {
                "intent": self.INTENT_TYPE,
                "trace_id": trace_id,
                "source_authority": self.source_authority_contract(),
            },
        }
