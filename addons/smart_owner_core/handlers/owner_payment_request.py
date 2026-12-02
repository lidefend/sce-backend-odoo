# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo.addons.smart_core.core.base_handler import BaseIntentHandler


class _BaseOwnerHandler(BaseIntentHandler):
    """Reserved domain surface; registration is not business implementation."""
    ETAG_ENABLED = False
    ACL_MODE = "explicit_check"
    REQUIRED_GROUPS = []
    SOURCE_KIND = "owner_domain_capability_declaration"
    SOURCE_AUTHORITIES = ("smart_owner_core",)

    def handle(self, payload=None, ctx=None):
        return {
            "ok": False,
            "code": 501,
            "error": {
                "code": "FEATURE_NOT_IMPLEMENTED",
                "message": "该业主业务能力尚未开放",
            },
            "meta": {
                "intent": self.INTENT_TYPE,
                "domain": "owner",
                "implementation_state": "planned",
                "source_authority": self.source_authority_contract(),
            },
        }


class _BaseOwnerPaymentRequestHandler(_BaseOwnerHandler):
    REQUIRED_GROUPS = ["smart_core.group_smart_core_data_operator"]


class OwnerPaymentRequestSubmitHandler(_BaseOwnerPaymentRequestHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "native_business_command"
    INTENT_TYPE = "owner.payment.request.submit"
    DESCRIPTION = "Submit owner payment request"
    VERSION = "0.1.0"



class OwnerPaymentRequestApproveHandler(_BaseOwnerPaymentRequestHandler):
    EXECUTION_POLICIES = ('write',)
    EXECUTION_FAMILY = "native_business_command"
    INTENT_TYPE = "owner.payment.request.approve"
    DESCRIPTION = "Approve owner payment request"
    VERSION = "0.1.0"
    REQUIRED_GROUPS = ["smart_core.group_smart_core_finance_approver"]



class OwnerDashboardOpenHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.dashboard.open"
    DESCRIPTION = "Open owner dashboard"
    VERSION = "0.1.0"



class OwnerProjectsListHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.projects.list"
    DESCRIPTION = "List owner projects"
    VERSION = "0.1.0"



class OwnerProjectsDetailHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.projects.detail"
    DESCRIPTION = "View owner project detail"
    VERSION = "0.1.0"



class OwnerRiskListHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.risk.list"
    DESCRIPTION = "List owner risks"
    VERSION = "0.1.0"



class OwnerReportOverviewHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.report.overview"
    DESCRIPTION = "Open owner report overview"
    VERSION = "0.1.0"



class OwnerApprovalCenterHandler(_BaseOwnerHandler):
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "owner.approval.center"
    DESCRIPTION = "Open owner approval center"
    VERSION = "0.1.0"
