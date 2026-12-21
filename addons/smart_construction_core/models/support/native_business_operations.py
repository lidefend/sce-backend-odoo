"""Model-owned operations exposed only through the native action executor."""
from odoo import models
from odoo.exceptions import AccessError, UserError

from ...services.payment_settlement_operations import (
    SettlementSearch, SettlementPreview, IntroduceSettlementLines,
)
from ...services.boq_quantity_operation import BoqQuantityOperation


def _apply(record, operation, params, *, mode="write"):
    record.ensure_one()
    record.check_access_rights(mode)
    record.check_access_rule(mode)
    # A rejected business result must roll back any intermediate writes too.
    with record.env.cr.savepoint():
        result = operation(record.env, payload=params, context=record.env.context).handle()
        if not isinstance(result, dict) or result.get("ok") is not True:
            error = result.get("error", {}) if isinstance(result, dict) else {}
            code = str(error.get("reason_code") or error.get("code") or "BUSINESS_RULE_FAILED")
            message = str(error.get("message") or "Business operation failed")
            exception = AccessError if code == "PERMISSION_DENIED" else UserError
            failure = exception(message)
            failure.reason_code = code
            raise failure
        return result.get("data") or {}


class PaymentRequest(models.Model):
    _inherit = "payment.request"

    _sc_native_business_actions = (
        ("action_search_settlement_sources", "query", "read", "business_data",
         "settlement_search", "搜索结算单", "query"),
        ("action_preview_settlement_source", "preview", "read", "business_data",
         "settlement_preview", "预览结算明细", "settlement_id"),
        ("action_introduce_settlement_lines", "document_helper", "write", "business_data",
         "settlement_introduce", "引入结算明细", "selection"),
    )

    def action_search_settlement_sources(self, query):
        return _apply(self, SettlementSearch, {
            "payment_request_id": self.id, "keyword": query.get("keyword", ""),
        }, mode="read")

    def action_preview_settlement_source(self, settlement_id):
        # Source records are resolved under this caller's native ACL/rules.
        return _apply(self, SettlementPreview, {"settlement_id": settlement_id}, mode="read")

    def action_introduce_settlement_lines(self, selection):
        return _apply(self, IntroduceSettlementLines, {**selection, "payment_request_id": self.id})


class BoqLine(models.Model):
    _inherit = "project.boq.line"

    _sc_native_business_actions = (
        ("action_patch_quantity", "document_helper", "write", "business_data",
         "boq_quantity", "修改工程量", "patch"),
    )

    def action_patch_quantity(self, patch):
        return _apply(self, BoqQuantityOperation, {**patch, "line_id": self.id})
