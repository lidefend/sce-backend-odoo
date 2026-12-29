# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..support.role_scope import check_role_scope_after_write


class PurchaseOrder(models.Model):
    _name = "purchase.order"
    _inherit = ["sc.role.scoped.fields.mixin", "purchase.order", "tier.validation"]

    _state_from = ["draft", "sent"]
    _state_to = ["purchase"]
    _cancel_state = "cancel"
    _check_company_auto = True

    project_id = fields.Many2one(
        "project.project",
        string="关联项目",
        check_company=True,
        help="该采购订单关联的施工项目，默认同步到订单行。",
    )
    plan_id = fields.Many2one(
        "project.material.plan",
        string="物资计划",
        help="来源物资计划，便于追溯生成关系。",
    )
    source_material_rfq_id = fields.Many2one(
        "sc.material.rfq",
        string="来源询比价",
        index=True,
        help="由材料询比价生成时记录来源询价单。",
    )
    source_material_purchase_request_id = fields.Many2one(
        "sc.material.purchase.request",
        string="来源采购申请",
        index=True,
        help="由材料采购申请生成时记录来源申请单。",
    )
    reject_reason = fields.Char(string="驳回原因", readonly=True, copy=False, tracking=True)

    def _filter_access_rules_python(self, operation):
        # The purchase scope contains an unevaluated relation subquery.
        if self.env.user._sc_has_enforced_role_scope():
            return self._filter_access_rules(operation)
        return super()._filter_access_rules_python(operation)

    def button_confirm(self):
        to_confirm = self.browse()
        requested = False
        policy = self.env["sc.approval.policy"]
        for order in self:
            if order.state not in ("draft", "sent"):
                continue
            if order.project_id:
                order.project_id._ensure_operation_allowed(
                    operation_label="确认采购订单",
                    blocked_states=("paused", "closed"),
                )
            if order.review_ids and order.validation_status == "validated":
                to_confirm |= order
                continue
            if policy._start_submission_review(order):
                requested = True
                order.with_context(skip_validation_check=True).write({"reject_reason": False})
                continue
            to_confirm |= order
        if not to_confirm:
            if not requested:
                return True
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("采购订单已提交审批"),
                    "message": _("请等待采购审批能力组完成统一审批。"),
                    "type": "success",
                    "sticky": False,
                },
            }
        res = super(PurchaseOrder, to_confirm).button_confirm()
        to_confirm._create_enabled_cost_ledger_entries()
        return res

    def action_sc_preview_receipt_reminder(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        preview = self.send_reminder_preview()
        if not preview:
            return False
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"message": preview["toast_message"], "type": "success"},
        }

    def _check_state_from_condition(self):
        self.ensure_one()
        parent = getattr(super(), "_check_state_from_condition", None)
        base_ok = parent() if parent else False
        return base_ok or self.state in ("draft", "sent")

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("OCA审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        orders_to_confirm = self.browse()
        for order in self:
            if order.state not in ("draft", "sent"):
                continue
            if not order.review_ids or order.validation_status != "validated":
                continue
            order.with_context(skip_validation_check=True).write({"reject_reason": False})
            orders_to_confirm |= order
        if orders_to_confirm:
            return orders_to_confirm.with_context(skip_validation_check=True).button_confirm()
        return True

    def action_on_tier_rejected(self, reason=None):
        for order in self:
            if order.state not in ("draft", "sent") or not order.review_ids or order.validation_status != "rejected":
                continue
            order.with_context(skip_validation_check=True).write(
                {"reject_reason": reason or order._get_tier_reject_reason()}
            )

    def _is_cost_enabled(self, param_key, company=None):
        return self.env["project.cost.ledger"]._automatic_source_enabled(
            param_key, company=company
        )

    def _create_cost_ledger_entries(self):
        ledger_obj = self.env["project.cost.ledger"]
        values = []
        for order in self:
            for line in order.order_line:
                vals = line._prepare_cost_ledger_vals()
                if vals:
                    values.append(vals)
        return ledger_obj._upsert_generated_cost_rows(values)

    def _create_enabled_cost_ledger_entries(self):
        result = self.env["project.cost.ledger"].browse()
        for company in self.mapped("company_id"):
            company_orders = self.filtered(lambda order: order.company_id == company)
            if company_orders._is_cost_enabled(
                "smart_construction_core.sc_cost_from_purchase", company=company
            ):
                result |= company_orders._create_cost_ledger_entries()
        return result

    def button_cancel(self):
        """Withdraw commitments while preserving their immutable source evidence."""
        result = super().button_cancel()
        self.env["project.cost.ledger"]._withdraw_generated_cost_rows(
            "purchase.order.line", self.ids
        )
        return result

    @check_role_scope_after_write("project_id", "company_id")
    def write(self, vals):
        if not {"project_id", "partner_id", "company_id"}.intersection(vals):
            return super().write(vals)

        self.check_access_rights("write")
        self.check_access_rule("write")
        with self.env.cr.savepoint():
            # Read the complete inverse relation, including rows outside the buyer's ACL.
            scopes = self.sudo().order_line.material_settlement_purchase_scope_ids
            result = super().write(vals)
            scopes |= self.sudo().order_line.material_settlement_purchase_scope_ids
            scopes.exists().settlement_id._sc_validate_purchase_authority(write_as_caller=not self.env.su)
        return result

    def unlink(self):
        self.check_access_rights("unlink")
        self.check_access_rule("unlink")
        if self.sudo().order_line.material_settlement_purchase_scope_ids:
            raise UserError(_("已有材料结算采购范围的采购订单不能删除，请保留审计关系。"))
        return super().unlink()


class PurchaseOrderLine(models.Model):
    _name = "purchase.order.line"
    _inherit = ["purchase.order.line", "sc.role.scoped.fields.mixin"]
    _check_company_auto = True

    project_id = fields.Many2one(
        "project.project",
        string="项目",
        default=lambda self: self.order_id.project_id,
        check_company=True,
        help="可单独指定采购行对应的项目，默认继承订单。",
    )
    plan_id = fields.Many2one(
        related="order_id.plan_id",
        string="物资计划",
        store=True,
        readonly=True,
    )
    plan_line_id = fields.Many2one(
        "project.material.plan.line",
        string="计划明细",
        help="记录采购行对应的物资计划行，便于追溯。",
    )
    source_material_rfq_line_id = fields.Many2one(
        "sc.material.rfq.line",
        string="来源询价明细",
        index=True,
        help="由材料询比价生成时记录来源报价明细。",
    )
    source_material_purchase_request_line_id = fields.Many2one(
        "sc.material.purchase.request.line",
        string="来源申请明细",
        index=True,
        help="由材料采购申请生成或经询比价传递时记录来源申请明细。",
    )
    wbs_id = fields.Many2one(
        "construction.work.breakdown",
        string="工程结构",
        domain="[('project_id', '=', project_id)]",
    )
    cost_code_id = fields.Many2one(
        "project.cost.code",
        string="成本科目",
        help="填写后可自动写入成本台账。",
    )
    material_settlement_purchase_scope_ids = fields.One2many(
        "sc.material.settlement.purchase.scope",
        "purchase_order_line_id",
        string="材料结算采购范围",
        copy=False,
    )

    @api.constrains("product_id")
    def _check_real_purchase_product(self):
        for line in self:
            if line.product_id.default_code == "SC-SYSTEM-DEFAULT-MATERIAL":
                raise UserError(_("系统默认材料不能作为采购品项，请选择真实外购品项。"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("project_id") and vals.get("order_id"):
                order = self.env["purchase.order"].browse(vals["order_id"])
                vals["project_id"] = order.project_id.id
        return super().create(vals_list)

    def _filter_access_rules_python(self, operation):
        if self.env.user._sc_has_enforced_role_scope():
            return self._filter_access_rules(operation)
        return super()._filter_access_rules_python(operation)

    @check_role_scope_after_write("order_id", "project_id", enforce_native=True)
    def write(self, vals):
        if not {"project_id", "order_id"}.intersection(vals):
            return super().write(vals)

        self.check_access_rights("write")
        self.check_access_rule("write")
        with self.env.cr.savepoint():
            scopes = self.sudo().material_settlement_purchase_scope_ids
            result = super().write(vals)
            if "project_id" in vals and not vals["project_id"]:
                for line in self:
                    if line.order_id.project_id:
                        super(PurchaseOrderLine, line).write({"project_id": line.order_id.project_id.id})
            scopes |= self.sudo().material_settlement_purchase_scope_ids
            scopes.exists().settlement_id._sc_validate_purchase_authority(write_as_caller=not self.env.su)
        return result

    def unlink(self):
        self.check_access_rights("unlink")
        self.check_access_rule("unlink")
        if self.sudo().material_settlement_purchase_scope_ids:
            raise UserError(_("已有材料结算采购范围的采购明细不能删除，请保留审计关系。"))
        return super().unlink()

    def _prepare_cost_ledger_vals(self):
        self.ensure_one()
        project = self.project_id or self.order_id.project_id
        if not project or not self.cost_code_id:
            return False
        amount = self.price_subtotal
        return {
            "project_id": project.id,
            "wbs_id": self.wbs_id.id,
            "cost_code_id": self.cost_code_id.id,
            "date": self.order_id.date_approve or fields.Date.context_today(self),
            "qty": self.product_qty,
            "uom_id": self.product_uom.id,
            "source_amount": amount,
            "source_currency_id": self.order_id.currency_id.id,
            "partner_id": self.order_id.partner_id.id,
            "source_model": "purchase.order.line",
            "source_id": self.order_id.id,
            "source_line_id": self.id,
            "note": f"{self.order_id.name} - {self.name or self.product_id.display_name}",
        }
