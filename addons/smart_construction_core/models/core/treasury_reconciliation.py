# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.addons.smart_core.core.action_guidance import blocking_action_guidance
from ..support.state_guard import readiness_blocker
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_is_zero


_DOCUMENT_STATE_TOKEN = object()


class ScTreasuryReconciliation(models.Model):
    _name = "sc.treasury.reconciliation"
    _description = "资金对账"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _order = "date_document desc, id desc"
    submit_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")
    review_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")
    finish_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")

    @api.depends(
        "state", "project_id", "treasury_ledger_id", "treasury_ledger_id.state", "company_id", "currency_id", "system_difference"
    )
    def _compute_readiness_action_guidance(self):
        for record in self:
            blocker = None
            if record.state in ("draft", "confirmed"):
                blocker = record._reconcile_readiness_blocker()
            record.submit_action_guidance = blocking_action_guidance("action_confirm", blocker)
            record.review_action_guidance = blocking_action_guidance("validate_tier", blocker)
            record.finish_action_guidance = blocking_action_guidance("action_reconcile", blocker)

    name = fields.Char(string="单据号", required=True, default="新建", copy=False)
    source_origin = fields.Selection(
        [("manual", "新系统登记"), ("legacy", "历史迁移")],
        string="来源",
        default="manual",
        required=True,
        index=True,
    )
    source_kind = fields.Selection(
        [
            ("daily_line", "资金日报"),
            ("fund_confirmation", "资金确认"),
        ],
        string="业务类型",
        default="daily_line",
        required=True,
        index=True,
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("confirmed", "已确认"),
            ("reconciled", "已对账"),
            ("legacy_confirmed", "历史已确认"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        required=True,
        index=True,
    )
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        related="project_id.company_id",
        store=True,
        readonly=True,
        index=True,
    )
    operation_strategy = fields.Selection(
        related="project_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
        index=True,
    )
    date_document = fields.Date(string="单据日期", default=fields.Date.context_today, required=True, index=True)
    document_no = fields.Char(string="来源单号", index=True)
    account_name = fields.Char(string="账户名称", index=True)
    bank_account_no = fields.Char(string="银行账号", index=True)
    confirmation_item_name = fields.Char(string="确认事项", index=True)
    account_balance = fields.Monetary(string="账面余额", currency_field="currency_id")
    bank_balance = fields.Monetary(string="银行余额", currency_field="currency_id")
    system_difference = fields.Monetary(string="银企差额", currency_field="currency_id")
    daily_income = fields.Monetary(string="本日收入", currency_field="currency_id")
    daily_expense = fields.Monetary(string="本日支出", currency_field="currency_id")
    confirmation_amount = fields.Monetary(string="确认金额", currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    treasury_ledger_id = fields.Many2one("sc.treasury.ledger", string="资金台账", index=True, ondelete="set null")
    legacy_source_model = fields.Char(string="历史来源模型", index=True, readonly=True)
    legacy_source_table = fields.Char(string="历史来源表", index=True, readonly=True)
    legacy_record_id = fields.Char(string="历史记录ID", index=True, readonly=True)
    legacy_document_state = fields.Char(string="历史状态", index=True, readonly=True)
    reject_reason = fields.Char(string="驳回原因", readonly=True, copy=False)
    note = fields.Text(string="备注")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_treasury_reconciliation_attachment_rel",
        "reconciliation_id",
        "attachment_id",
        string="附件",
    )
    active = fields.Boolean("有效", default=True, index=True)

    _sql_constraints = [
        (
            "legacy_source_unique",
            "unique(legacy_source_model, legacy_record_id)",
            "历史资金对账来源记录必须唯一。",
        ),
    ]

    @api.model
    def _context_project_id(self):
        project_id = self.env.context.get("default_project_id") or self.env.context.get("current_project_id")
        try:
            return int(project_id) if project_id else False
        except (TypeError, ValueError):
            return False

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        project_id = res.get("project_id") or self._context_project_id()
        if project_id and "project_id" in fields_list:
            res["project_id"] = project_id
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            state = values.get("state", self.env.context.get("default_state", "draft"))
            origin = values.get("source_origin", self.env.context.get("default_source_origin", "manual"))
            historical_import = self.env.su and origin == "legacy" and state == "legacy_confirmed"
            if origin == "legacy" and not self.env.su:
                raise UserError(_("历史单据只能由受管迁移导入。"))
            if state != "draft" and not historical_import:
                raise UserError(_("单据必须从草稿通过正式审批和业务动作流转。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            project_id = self._context_project_id()
            if project_id:
                vals.setdefault("project_id", project_id)
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.treasury.reconciliation") or _("Treasury Reconciliation")
        return super().create(vals_list)

    def write(self, vals):
        authoritative = self.env.context.get("sc_document_state_token") is _DOCUMENT_STATE_TOKEN
        if not authoritative and {"state", "source_origin"}.intersection(vals):
            raise UserError(_("单据状态与来源只能由正式业务动作写入。"))
        reviewed_fields = {
            "project_id", "company_id", "currency_id", "source_kind", "date_document",
            "document_no", "account_name", "bank_account_no", "confirmation_item_name",
            "account_balance", "bank_balance", "system_difference", "daily_income",
            "daily_expense", "confirmation_amount", "treasury_ledger_id", "attachment_ids", "active",
        }
        if not authoritative and reviewed_fields.intersection(vals) and any(
            rec.source_origin != "legacy" and (
                rec.state in ("confirmed", "reconciled") or (
                    rec.state == "draft" and rec.validation_status in ("waiting", "pending", "validated")
                )
            ) for rec in self
        ):
            raise UserError(_("审批中、已确认或已对账的经济内容不可改写；请按正式流程重新办理。"))
        if any(rec.source_origin == "legacy" and rec.state == "legacy_confirmed" for rec in self):
            allowed = {"treasury_ledger_id", "note", "active", "write_uid", "write_date"}
            if set(vals) - allowed:
                raise UserError(_("历史迁移资金对账单已确认，只允许补充资金台账关联和备注。"))
        return super().write(vals)

    def _write_document_state(self, values):
        return self.with_context(sc_document_state_token=_DOCUMENT_STATE_TOKEN).write(values)

    def action_confirm(self):
        policy = self.env["sc.approval.policy"]
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("只有草稿状态的资金对账单可以确认。"))
            rec._check_reconcile_ready()
            if not policy._start_submission_review(rec):
                rec._write_document_state({"state": "confirmed", "reject_reason": False})

    def action_reconcile(self):
        policy = self.env["sc.approval.policy"]
        for rec in self:
            if rec.state not in ("draft", "confirmed"):
                raise UserError(_("只有草稿或已确认状态的资金对账单可以完成对账。"))
            policy._assert_submission_approved(rec, ("confirmed",))
            rec._check_reconcile_ready()
            rec._write_document_state({"state": "reconciled"})

    def _reconcile_readiness_errors(self):
        self.ensure_one()
        errors = []
        if not self.project_id:
            errors.append(("TREASURY_RECONCILIATION_MISSING_PROJECT", _("资金对账必须关联项目。")))
        ledger = self.treasury_ledger_id
        if not ledger:
            errors.append(("TREASURY_RECONCILIATION_MISSING_LEDGER", _("请先关联资金台账后再完成对账。")))
        else:
            if ledger.state != "posted":
                errors.append(("TREASURY_RECONCILIATION_LEDGER_NOT_POSTED", _("只能对已入账的资金台账完成对账。")))
            if ledger.project_id != self.project_id:
                errors.append(("TREASURY_RECONCILIATION_LEDGER_PROJECT_MISMATCH", _("资金台账项目与对账单项目不一致，不能完成对账。")))
            if ledger.company_id != self.company_id:
                errors.append(("TREASURY_RECONCILIATION_LEDGER_COMPANY_MISMATCH", _("资金台账公司与对账单公司不一致，不能完成对账。")))
            if ledger.currency_id != self.currency_id:
                errors.append(("TREASURY_RECONCILIATION_LEDGER_CURRENCY_MISMATCH", _("资金台账币种与对账单币种不一致，不能完成对账。")))
        rounding = self.currency_id.rounding if self.currency_id else 0.01
        if not float_is_zero(self.system_difference or 0.0, precision_rounding=rounding):
            errors.append(("TREASURY_RECONCILIATION_DIFFERENCE_NOT_ZERO", _("银企差额未归零，不能完成资金对账。")))
        return errors

    def _reconcile_readiness_blocker(self):
        errors = self._reconcile_readiness_errors()
        if errors:
            code, message = errors[0]
            return {"reason_code": code, "message": message}
        return None

    def _check_reconcile_ready(self):
        errors = self._reconcile_readiness_errors()
        if errors:
            raise UserError(errors[0][1])

    def action_cancel(self):
        for rec in self:
            if rec.source_origin == "legacy":
                raise UserError(_("历史迁移资金对账单不能在新系统取消。"))
            if rec.state not in ("draft", "confirmed"):
                raise UserError(_("只有草稿或已确认状态的资金对账单可以取消。"))
            rec._write_document_state({"state": "cancel"})

    def _check_state_from_condition(self):
        self.ensure_one()
        parent = getattr(super(), "_check_state_from_condition", None)
        base_ok = parent() if parent else False
        return base_ok or self.state == "draft"

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("OCA审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for rec in self:
            if not rec.review_ids or rec.validation_status != "validated":
                # Intermediate or forged callbacks cannot create approval facts.
                continue
            if rec.state == "draft":
                rec._check_reconcile_ready()
                rec.with_context(skip_validation_check=True)._write_document_state({"state": "confirmed", "reject_reason": False})

    def action_on_tier_rejected(self, reason=None):
        for rec in self:
            if not rec.review_ids or rec.validation_status != "rejected":
                continue
            if rec.state == "draft":
                rec.with_context(skip_validation_check=True).write(
                    {"reject_reason": reason or rec._get_tier_reject_reason()}
                )
