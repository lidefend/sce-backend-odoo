# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.addons.smart_core.core.action_guidance import blocking_action_guidance
from ..support.state_guard import readiness_blocker, raise_guard
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_compare

_SELF_FUNDING_AUTHORITY_TOKEN = object()


class ScSelfFundingRegistration(models.Model):
    _name = "sc.self.funding.registration"
    _description = "自筹垫付/退回办理"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin", "sc.company.contractor.responsibility.context.mixin"]
    _order = "document_date desc, id desc"
    submit_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")
    review_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")
    finish_action_guidance = fields.Json(compute="_compute_readiness_action_guidance", sc_ui_usage="interaction")

    @api.depends(
        "state", "project_id", "partner_id", "document_date", "amount", "finance_identity_state", "company_id", "funding_type", "source_origin", "attachment_ids", "payment_account_name", "partner_account_name"
    )
    def _compute_readiness_action_guidance(self):
        for record in self:
            blocker = None
            if record.state in ("draft", "confirmed"):
                blocker = readiness_blocker(record._check_done_ready, "SELF_FUNDING_NOT_READY")
            record.submit_action_guidance = blocking_action_guidance("action_confirm", blocker)
            record.review_action_guidance = blocking_action_guidance("validate_tier", blocker)
            record.finish_action_guidance = blocking_action_guidance("action_done", blocker)

    name = fields.Char(string="单据号", required=True, default="新建", copy=False)
    source_origin = fields.Selection(
        [("manual", "新系统办理"), ("legacy", "历史迁移")],
        string="来源",
        default="manual",
        required=True,
        index=True,
    )
    funding_type = fields.Selection(
        [("income", "自筹垫付"), ("refund", "自筹退回")],
        string="办理类型",
        default="income",
        required=True,
        index=True,
        tracking=True,
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("confirmed", "已确认"),
            ("done", "已完成"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        required=True,
        index=True,
        tracking=True,
    )
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        readonly=True,
        index=True,
    )
    finance_identity_state = fields.Selection(
        [
            ("normalized", "标准事实"),
            ("legacy_observed_identity", "历史冻结身份"),
            ("legacy_unresolved_identity", "历史身份待确认"),
        ],
        required=True,
        default="normalized",
        readonly=True,
        index=True,
        string="财务身份状态",
    )
    operation_strategy = fields.Selection(
        related="project_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
        index=True,
    )
    partner_id = fields.Many2one("res.partner", string="承包人", required=True, index=True)
    document_no = fields.Char(string="来源编号", index=True)
    legacy_source_table = fields.Char(string="历史来源表", index=True, readonly=True)
    legacy_record_id = fields.Char(string="历史记录ID", index=True, readonly=True)
    legacy_line_type = fields.Char(string="历史行类型", index=True, readonly=True)
    document_date = fields.Date(string="发生日期", default=fields.Date.context_today, required=True, index=True)
    amount = fields.Monetary(string="金额", currency_field="currency_id", required=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: (self.env.ref("base.CNY", raise_if_not_found=False) or self.env.company.currency_id).id,
    )
    payment_account_name = fields.Char(string="公司账户/户名")
    partner_account_name = fields.Char(string="承包人账户/户名")
    bank_name = fields.Char(string="开户行")
    bank_account = fields.Char(string="账号")
    summary = fields.Char(string="摘要")
    note = fields.Text(string="备注")
    source_created_by = fields.Char(string="录入人", readonly=True, index=True)
    source_created_at = fields.Datetime(string="录入时间", readonly=True, index=True)
    reject_reason = fields.Char(string="驳回原因", readonly=True, copy=False)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_self_funding_registration_attachment_rel",
        "registration_id",
        "attachment_id",
        string="附件",
    )
    active = fields.Boolean(default=True, index=True, string="有效")

    _sql_constraints = [
        ("amount_positive", "CHECK(amount > 0)", "自筹办理金额必须大于 0。"),
        (
            "finance_normalized_identity_present",
            "CHECK(finance_identity_state != 'normalized' OR (project_id IS NOT NULL AND company_id IS NOT NULL AND currency_id IS NOT NULL))",
            "标准自筹事实必须固化项目、公司与币种身份。",
        ),
        (
            "legacy_self_funding_registration_unique",
            "unique(legacy_source_table, legacy_record_id, funding_type)",
            "同一历史自筹办理记录不能重复回放。",
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        authoritative = self.env.context.get("sc_self_funding_authority_token") is _SELF_FUNDING_AUTHORITY_TOKEN
        if not authoritative:
            for values in vals_list:
                if values.get("state", self.env.context.get("default_state", "draft")) != "draft":
                    raise UserError(_("单据必须从草稿通过正式审批和业务动作流转。"))
                if values.get("source_origin", self.env.context.get("default_source_origin", "manual")) == "legacy":
                    raise UserError(_("历史财务事实只能由受治理迁移载体创建。"))
        seq = self.env["ir.sequence"]
        legacy_authority = self.env.context.get("sc_self_funding_authority_token") is _SELF_FUNDING_AUTHORITY_TOKEN
        for vals in vals_list:
            if vals.get("source_origin") == "legacy" and not legacy_authority:
                raise UserError(_("历史自筹事实只能由受治理迁移载体创建。"))
            if vals.get("state") == "done" and not legacy_authority:
                raise UserError(_("新系统自筹办理不能直接创建为已完成，必须执行正式完成动作。"))
            project = self.env["project.project"].browse(vals.get("project_id")).exists()
            if not project or not project.company_id:
                raise UserError(_("自筹办理必须关联已归属公司的有效项目。"))
            if vals.get("company_id") and vals["company_id"] != project.company_id.id:
                raise UserError(_("自筹办理公司必须与项目公司一致。"))
            vals["company_id"] = project.company_id.id
            vals["finance_identity_state"] = vals.get("finance_identity_state") if legacy_authority else "normalized"
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.self.funding.registration") or _("Self Funding")
        return super().create(vals_list)

    @api.model
    def _create_legacy_authoritative(self, vals):
        values = dict(vals, source_origin="legacy")
        project = self.env["project.project"].browse(values.get("project_id")).exists()
        evidence_complete = bool(
            project
            and values.get("company_id") == project.company_id.id
            and values.get("currency_id")
        )
        values["finance_identity_state"] = (
            "legacy_observed_identity" if evidence_complete else "legacy_unresolved_identity"
        )
        return self.with_context(sc_self_funding_authority_token=_SELF_FUNDING_AUTHORITY_TOKEN).create(values)


    def write(self, vals):
        authoritative = self.env.context.get("sc_self_funding_authority_token") is _SELF_FUNDING_AUTHORITY_TOKEN
        if not authoritative and {"state", "source_origin", "finance_identity_state"}.intersection(vals):
            raise UserError(_("自筹状态、来源与财务身份只能由正式业务动作写入。"))
        reviewed_fields = {
            "project_id", "company_id", "partner_id", "funding_type",
            "amount", "currency_id", "document_date", "document_no", "payment_account_name",
            "partner_account_name", "bank_name", "bank_account", "summary", "attachment_ids", "active",
        }
        if not authoritative and reviewed_fields.intersection(vals) and any(
            rec.state == "confirmed" or (
                rec.state == "draft" and rec.validation_status in ("waiting", "pending", "validated")
            ) for rec in self
        ):
            raise UserError(_("审批中或已批准的自筹内容不可改写；请按正式流程重新办理。"))
        if any(rec.state == "done" for rec in self) and not authoritative:
            allowed = {"note", "attachment_ids", "source_created_by", "source_created_at", "write_uid", "write_date"}
            blocked = set(vals) - allowed
            if blocked:
                raise UserError(_("已完成的自筹办理只允许补充备注或附件。"))
        if "project_id" in vals:
            project = self.env["project.project"].browse(vals.get("project_id")).exists()
            if not project or not project.company_id:
                raise UserError(_("自筹办理必须关联已归属公司的有效项目。"))
            vals = dict(vals, company_id=project.company_id.id)
        return super().write(vals)

    def _write_finance_authority(self, vals):
        result = self.with_context(sc_self_funding_authority_token=_SELF_FUNDING_AUTHORITY_TOKEN).write(vals)
        self.flush_recordset(list(vals))
        return result

    def action_confirm(self):
        policy = self.env["sc.approval.policy"]
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("只有草稿状态的自筹办理可以提交。"))
            before = rec._snapshot_audit_payload()
            rec._check_done_ready()
            if policy._start_submission_review(rec):
                event_code = "self_funding_submitted"
            else:
                rec._write_finance_authority({"state": "confirmed", "reject_reason": False})
                event_code = "self_funding_confirmed"
            rec._audit_transition(event_code, before, rec._snapshot_audit_payload(), "action_confirm")

    def action_done(self):
        policy = self.env["sc.approval.policy"]
        for rec in self:
            if rec.state not in ("draft", "confirmed"):
                raise UserError(_("只有草稿或已确认状态的自筹办理可以完成。"))
            policy._assert_submission_approved(rec, ("confirmed",))
            before = rec._snapshot_audit_payload()
            rec._check_done_ready()
            rec._write_finance_authority({"state": "done"})
            rec._ensure_self_funding_treasury_ledger()
            rec._audit_transition("self_funding_done", before, rec._snapshot_audit_payload(), "action_done")

    def action_cancel(self):
        for rec in self:
            if rec.state not in ("draft", "confirmed"):
                raise UserError(_("只有草稿或已确认状态的自筹办理可以取消。"))
            before = rec._snapshot_audit_payload()
            rec._write_finance_authority({"state": "cancel"})
            rec._audit_transition("self_funding_cancelled", before, rec._snapshot_audit_payload(), "action_cancel")

    def _check_done_ready(self):
        self.ensure_one()
        if not self.project_id:
            raise UserError(_("请先选择项目。"))
        if not self.partner_id:
            raise UserError(_("请先选择承包人。"))
        if not self.document_date:
            raise UserError(_("请先填写发生日期。"))
        if self.amount <= 0:
            raise UserError(_("自筹办理金额必须大于 0。"))
        if self.finance_identity_state != "normalized" or self.company_id != self.project_id.company_id:
            raise UserError(_("自筹办理财务身份已失配，请重建草稿或先完成历史身份认领。"))
        self._check_evidence_ready()
        if self.funding_type == "refund":
            self._check_refund_not_exceed_self_funding_balance()

    def _check_evidence_ready(self):
        self.ensure_one()
        if self.source_origin != "manual":
            return
        if not self.attachment_ids:
            raise_guard("SELF_FUNDING_ATTACHMENT_REQUIRED", self.display_name, _("办理自筹资金"), reasons=[_("请上传自筹办理附件，作为公司与承包人资金责任的办理依据。")])
        if not self.payment_account_name:
            raise UserError(_("请填写公司账户/户名。"))
        if not self.partner_account_name:
            raise UserError(_("请填写承包人账户/户名。"))

    def _check_refund_not_exceed_self_funding_balance(self):
        self.ensure_one()
        summary = self.company_contractor_responsibility_summary_id
        available = summary.self_funding_balance if summary else 0.0
        rounding = self.currency_id.rounding or 0.01
        if float_compare(self.amount, available, precision_rounding=rounding) == 1:
            raise UserError(_("自筹退回金额 %.2f 超过自筹未退余额 %.2f。") % (self.amount, available))

    def _ensure_self_funding_treasury_ledger(self):
        Ledger = self.env["sc.treasury.ledger"].sudo()
        for rec in self:
            direction = "out" if rec.funding_type == "refund" else "in"
            domain = [
                ("source_model", "=", rec._name),
                ("source_res_id", "=", rec.id),
                ("project_id", "=", rec.project_id.id),
                ("direction", "=", direction),
                ("source_kind", "=", "self_funding"),
            ]
            values = {
                "date": rec.document_date,
                "project_id": rec.project_id.id,
                "partner_id": rec.partner_id.id,
                "direction": direction,
                "amount": rec.amount,
                "currency_id": rec.currency_id.id,
                "source_kind": "self_funding",
                "source_model": rec._name,
                "source_res_id": rec.id,
                "state": "posted",
                "note": rec.summary or rec.note or _("auto:self_funding_done"),
            }
            existing = Ledger.search(domain, limit=1)
            if existing:
                existing._assert_authoritative_match(
                    dict(values, company_id=rec.company_id.id, normalization_state="normalized")
                )
            else:
                Ledger._create_authoritative(values)

    def _check_state_from_condition(self):
        self.ensure_one()
        parent = getattr(super(), "_check_state_from_condition", None)
        base_ok = parent() if parent else False
        return base_ok or self.state == "draft"

    def action_on_tier_approved(self):
        for rec in self:
            if not rec.review_ids or rec.validation_status != "validated":
                # Intermediate or forged callbacks cannot create approval facts.
                continue
            if rec.state == "draft":
                before = rec._snapshot_audit_payload()
                rec.with_context(skip_validation_check=True)._write_finance_authority({"state": "confirmed", "reject_reason": False})
                rec._audit_transition("self_funding_confirmed", before, rec._snapshot_audit_payload(), "action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for rec in self:
            if not rec.review_ids or rec.validation_status != "rejected":
                continue
            if rec.state == "draft":
                before = rec._snapshot_audit_payload()
                rec.with_context(skip_validation_check=True).write({"reject_reason": reason or _("统一审批驳回")})
                rec._audit_transition("self_funding_rejected", before, rec._snapshot_audit_payload(), "action_on_tier_rejected")

    def _snapshot_audit_payload(self):
        self.ensure_one()
        return {
            "state": self.state,
            "funding_type": self.funding_type,
            "project_id": self.project_id.id,
            "company_id": self.company_id.id,
            "partner_id": self.partner_id.id,
            "document_no": self.document_no,
            "document_date": fields.Date.to_string(self.document_date) if self.document_date else False,
            "amount": self.amount,
            "currency_id": self.currency_id.id,
            "validation_status": self.validation_status,
        }

    def _audit_transition(self, event_code, before, after, action_name):
        self.ensure_one()
        return self.env["sc.audit.log"].write_event(
            event_code,
            self._name,
            self.id,
            action=action_name,
            before=before,
            after=after,
            company_id=self.company_id,
            project_id=self.project_id,
        )
