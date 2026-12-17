# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo import _
from odoo.exceptions import AccessError

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler

from ..services.enterprise_initialization_diagnosis import (
    CONTRACT_VERSION,
    enterprise_initialization_catalog,
    evaluate_enterprise_initialization_domain,
)


BUSINESS_CONFIG_GROUP = (
    "smart_construction_core.group_sc_cap_business_config_admin"
)


def _company_error(env, params):
    company = env.company
    if not company:
        return None, {
            "ok": False,
            "error": {
                "code": 409,
                "reason_code": "CURRENT_COMPANY_REQUIRED",
                "message": _("当前上下文没有有效公司。"),
            },
        }
    if company not in env.user.company_ids:
        return None, {
            "ok": False,
            "error": {
                "code": 403,
                "reason_code": "COMPANY_ACCESS_DENIED",
                "message": _("当前用户无权查看该公司。"),
            },
        }
    if not isinstance(params, dict):
        return None, {
            "ok": False,
            "error": {
                "code": 400,
                "reason_code": "ENTERPRISE_INITIALIZATION_PARAMS_INVALID",
                "message": _("企业初始化读取参数无效。"),
            },
        }
    raw_company_id = params.get("company_id")
    if raw_company_id not in (None, "", False):
        if isinstance(raw_company_id, bool):
            return None, {
                "ok": False,
                "error": {
                    "code": 400,
                    "reason_code": "COMPANY_IDENTITY_INVALID",
                    "message": _("公司标识无效。"),
                },
            }
        try:
            requested_company_id = int(raw_company_id)
        except (TypeError, ValueError):
            requested_company_id = 0
        if (
            requested_company_id <= 0
            or requested_company_id != company.id
        ):
            return None, {
                "ok": False,
                "error": {
                    "code": 409,
                    "reason_code": "COMPANY_CONTEXT_MISMATCH",
                    "message": _("请求公司与当前有效公司不一致，请刷新后重试。"),
                },
            }
    return company, None


class EnterpriseInitializationCatalogGetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ("read",)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "enterprise.initialization.catalog.get"
    DESCRIPTION = "企业初始化轻量领域目录（只读）"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "enterprise_initialization_catalog_projection",
        "projection_only": True,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        del ctx
        params = params if params is not None else self.params or {}
        company, error = _company_error(self.env, params)
        if error:
            return error
        if not self.env.user.has_group(BUSINESS_CONFIG_GROUP):
            return {
                "ok": False,
                "error": {
                    "code": 403,
                    "reason_code": "ENTERPRISE_INITIALIZATION_FORBIDDEN",
                    "message": _("企业配置管理员权限不足。"),
                },
            }
        return {
            "ok": True,
            "data": enterprise_initialization_catalog(self.env, company),
            "meta": {"contract_version": CONTRACT_VERSION},
        }


class EnterpriseInitializationDomainGetHandler(BaseIntentHandler):
    EXECUTION_POLICIES = ("read",)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "enterprise.initialization.domain.get"
    DESCRIPTION = "企业初始化单领域事实诊断（只读）"
    VERSION = "1.0.0"
    ETAG_ENABLED = False
    SOURCE_AUTHORITY = {
        "kind": "enterprise_initialization_domain_projection",
        "authorities": [
            "res.company",
            "hr.department",
            "hr.job",
            "hr.employee",
            "res.users",
            "sc.business.role",
            "sc.user.role.assignment",
            "sc.approval.policy",
            "sc.approval.configuration.diagnostic",
        ],
        "projection_only": True,
        "no_business_fact_authority": True,
    }

    def handle(self, params=None, ctx=None):
        del ctx
        params = params if params is not None else self.params or {}
        company, error = _company_error(self.env, params)
        if error:
            return error
        domain_id = str(
            params.get("domain_id")
            or params.get("domainId")
            or ""
        ).strip()
        if not domain_id:
            return {
                "ok": False,
                "error": {
                    "code": 400,
                    "reason_code": "ENTERPRISE_INITIALIZATION_DOMAIN_REQUIRED",
                    "message": _("请选择需要读取的企业初始化领域。"),
                },
            }
        try:
            data = evaluate_enterprise_initialization_domain(
                self.env,
                domain_id,
                company,
                allowed=self.env.user.has_group(BUSINESS_CONFIG_GROUP),
            )
        except ValueError as exc:
            if str(exc) == "ENTERPRISE_INITIALIZATION_DOMAIN_UNKNOWN":
                return {
                    "ok": False,
                    "error": {
                        "code": 404,
                        "reason_code": "ENTERPRISE_INITIALIZATION_DOMAIN_UNKNOWN",
                        "message": _("企业初始化领域不存在。"),
                    },
                }
            raise
        except AccessError:
            data = evaluate_enterprise_initialization_domain(
                self.env,
                domain_id,
                company,
                allowed=False,
            )
        return {
            "ok": True,
            "data": data,
            "meta": {
                "contract_version": CONTRACT_VERSION,
                "retryable": False,
            },
        }
