# -*- coding: utf-8 -*-
import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_TENDER_PURCHASE_APPROVAL_TOKEN = object()
_TENDER_GUARANTEE_AUTHORITY_TOKEN = object()
_TENDER_AWARD_AUTHORITY_TOKEN = object()

_TENDER_AWARD_CONFIRMATION_OWNED_FIELDS = frozenset(
    {
        "award_amount",
        "award_currency_id",
        "award_confirmed_by_id",
        "award_confirmed_at",
    }
)
_TENDER_AWARD_SNAPSHOT_FIELDS = frozenset(
    {
        "award_opening_id",
        "award_amount",
        "award_currency_id",
        "award_tax_basis",
        "award_source_kind",
        "award_source_reference",
        "award_source_attachment_id",
        "award_confirmed_by_id",
        "award_confirmed_at",
    }
)


class TenderBid(models.Model):
    _name = "tender.bid"
    _description = "投标管理"
    _inherit = ["mail.thread", "mail.activity.mixin", "sc.business.scope.mixin"]
    _order = "project_id, id desc"

    name = fields.Char("投标编号", default="新建", copy=False)
    tender_name = fields.Char("投标名称", required=True, tracking=True)
    project_id = fields.Many2one(
        "project.project",
        string="项目",
        required=True,
        index=True,
        tracking=True,
    )
    operation_strategy = fields.Selection(
        related="project_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
    )
    tender_round = fields.Integer("投标轮次", default=1)
    owner_id = fields.Many2one("res.partner", string="招标人/业主")
    legacy_owner_name = fields.Char("历史招标人/业主文本", index=True)
    bid_amount = fields.Monetary("投标报价", currency_field="currency_id", tracking=True)
    applicant_name = fields.Char("申请人", index=True, tracking=True)
    apply_date = fields.Date("申请日期", index=True, tracking=True)
    note = fields.Text("备注", tracking=True)
    created_time = fields.Datetime("录入时间", index=True, tracking=True)
    deadline = fields.Datetime("投标截止时间")
    open_date = fields.Datetime("开标时间")
    state = fields.Selection(
        [
            ("prepare", "准备投标"),
            ("estimating", "造价测算"),
            ("submitted", "已提交"),
            ("waiting", "等待开标"),
            ("won", "中标"),
            ("lost", "未中标"),
        ],
        string="状态",
        default="prepare",
        required=True,
        tracking=True,
    )

    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        related="project_id.company_id.currency_id",
        store=True,
        readonly=True,
    )

    tech_attachment_ids = fields.Many2many(
        "ir.attachment",
        "tender_bid_tech_attachment_rel",
        "bid_id",
        "attachment_id",
        string="技术标附件",
    )
    biz_attachment_ids = fields.Many2many(
        "ir.attachment",
        "tender_bid_biz_attachment_rel",
        "bid_id",
        "attachment_id",
        string="商务标附件",
    )

    line_ids = fields.One2many("tender.bid.line", "bid_id", string="清单明细")
    amount_total = fields.Monetary(
        "清单合计", currency_field="currency_id", compute="_compute_amounts", store=True
    )

    # 子表单：投标文件购买 / 勘察 / 审查 / 开标 / 保证金
    doc_purchase_ids = fields.One2many("tender.doc.purchase", "bid_id", string="标书购买")
    survey_ids = fields.One2many("tender.survey", "bid_id", string="现场踏勘")
    review_ids = fields.One2many("tender.doc.review", "bid_id", string="文件审查")
    opening_ids = fields.One2many("tender.opening", "bid_id", string="开标登记")
    guarantee_ids = fields.One2many("tender.guarantee", "bid_id", string="保证金")

    award_opening_id = fields.Many2one(
        "tender.opening",
        string="本次采用开标记录",
        copy=False,
        tracking=True,
    )
    award_amount = fields.Monetary(
        "正式中标金额",
        currency_field="award_currency_id",
        copy=False,
        readonly=True,
        tracking=True,
    )
    award_currency_id = fields.Many2one(
        "res.currency",
        string="中标币种",
        copy=False,
        readonly=True,
    )
    award_tax_basis = fields.Selection(
        [
            ("tax_included", "含税"),
            ("tax_excluded", "未税"),
            ("unknown", "未知"),
        ],
        string="中标金额税口径",
        default="unknown",
        copy=False,
        tracking=True,
        help="仅依据中标通知、最终报价等正式资料选择；资料未明确时保留“未知”。",
    )
    award_source_kind = fields.Selection(
        [
            ("award_notice", "中标通知"),
            ("final_quote", "最终报价资料"),
            ("other", "其他正式资料"),
        ],
        string="中标资料类型",
        copy=False,
        tracking=True,
    )
    award_source_reference = fields.Char(
        "中标资料引用",
        copy=False,
        tracking=True,
        help="填写中标通知、最终报价文件等权威资料的编号或可识别名称。",
    )
    award_source_attachment_id = fields.Many2one(
        "ir.attachment",
        string="中标资料附件",
        copy=False,
        tracking=True,
    )
    award_confirmed_by_id = fields.Many2one(
        "res.users",
        string="中标确认人",
        copy=False,
        readonly=True,
    )
    award_confirmed_at = fields.Datetime(
        "中标确认时间",
        copy=False,
        readonly=True,
    )
    award_confirmation_state = fields.Selection(
        [
            ("pending", "中标事实待确认"),
            ("confirmed", "中标事实已确认"),
            ("legacy_unverified", "来源待核实"),
        ],
        string="中标事实状态",
        compute="_compute_award_confirmation_feedback",
        readonly=True,
    )
    award_contract_handoff_message = fields.Char(
        "合同承接说明",
        compute="_compute_award_confirmation_feedback",
        readonly=True,
    )

    guarantee_total = fields.Monetary(
        "保证金总额", currency_field="currency_id", compute="_compute_guarantee_stats", store=True
    )
    guarantee_outstanding = fields.Monetary(
        "在外保证金", currency_field="currency_id", compute="_compute_guarantee_stats", store=True
    )

    contract_id = fields.Many2one("construction.contract", string="关联合同", readonly=True)
    legacy_fact_model = fields.Char("来源通用模型", index=True)
    legacy_fact_id = fields.Integer("来源通用记录ID", index=True)
    legacy_fact_type = fields.Char("来源业务类型", index=True)
    legacy_note = fields.Text("历史来源说明")
    legacy_visible_document_state = fields.Char("历史单据状态", readonly=True)
    legacy_visible_opening_time = fields.Datetime("历史开标时间", readonly=True)
    legacy_visible_project_name = fields.Char("历史项目名称", readonly=True)
    legacy_visible_registration_time = fields.Datetime("历史登记时间", readonly=True)
    legacy_visible_creator_name = fields.Char("历史录入人", readonly=True)
    legacy_attachment_ref = fields.Char("历史附件引用", readonly=True, index=True)
    tender_bid_status_display = fields.Char(
        "单据状态",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )
    tender_bid_document_no = fields.Char(
        "单据编号",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )
    tender_bid_project_name = fields.Char(
        "项目名称",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )
    tender_bid_registration_time = fields.Datetime(
        "登记时间",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )
    tender_bid_push_result = fields.Char(
        "推送结果",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )
    tender_bid_source_created_by = fields.Char(
        "录入人",
        compute="_compute_tender_bid_formal_visible_fields",
        store=True,
        readonly=True,
    )

    _sql_constraints = [
        ("legacy_tender_bid_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用投标事实已迁移为投标记录。"),
    ]

    @api.depends("name", "tender_name", "project_id")
    def _compute_display_name(self):
        for record in self:
            bid_no = (record.name or "").strip()
            project_name = record.project_id.display_name if record.project_id else ""
            title = (record.tender_name or project_name or "").strip()
            parts = [
                title,
                bid_no if bid_no and bid_no != "新建" else "",
                project_name if project_name and project_name != title else "",
            ]
            record.display_name = " / ".join(part for part in parts if part) or bid_no or "投标记录"

    def _state_label(self, state):
        return dict(self._fields["state"].selection).get(state, state or "")

    @api.model
    def _legacy_document_state_label(self, state):
        return {
            "-1": "已作废",
            "0": "未审核",
            "1": "审核中",
            "2": "审核通过",
            "3": "已驳回",
            "4": "已作废",
        }.get(state, state or "")

    @api.depends(
        "name",
        "state",
        "project_id.display_name",
        "legacy_visible_document_state",
        "legacy_visible_project_name",
        "legacy_visible_registration_time",
        "legacy_visible_creator_name",
        "source_created_by",
        "source_created_at",
        "create_date",
        "create_uid.name",
    )
    def _compute_tender_bid_formal_visible_fields(self):
        for record in self:
            record.tender_bid_status_display = record._state_label(record.state)
            record.tender_bid_document_no = record.name or ""
            record.tender_bid_project_name = (
                (record.project_id.display_name if record.project_id else "")
                or ""
            )
            record.tender_bid_registration_time = (
                record.source_created_at
                or record.create_date
            )
            record.tender_bid_push_result = record._state_label(record.state)
            record.tender_bid_source_created_by = (
                record.source_created_by
                or (record.create_uid.name if record.create_uid else "")
                or ""
            )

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
        # ORM create fills missing values after our explicit-vals guard. Neither
        # context defaults nor saved user defaults may manufacture a snapshot.
        for field_name in _TENDER_AWARD_CONFIRMATION_OWNED_FIELDS:
            res.pop(field_name, None)
        project_id = res.get("project_id") or self._context_project_id()
        if project_id and "project_id" in fields_list:
            res["project_id"] = project_id
        if project_id and "owner_id" in fields_list and not res.get("owner_id"):
            project = self.env["project.project"].browse(project_id).exists()
            if project and project.owner_id:
                res["owner_id"] = project.owner_id.id
        if project_id and "operation_strategy" in fields_list and not res.get("operation_strategy"):
            project = self.env["project.project"].browse(project_id).exists()
            if project:
                res["operation_strategy"] = project.operation_strategy
        return res

    @api.onchange("project_id")
    def _onchange_project_id_owner(self):
        if self.project_id and not self.owner_id and self.project_id.owner_id:
            self.owner_id = self.project_id.owner_id

    @api.model
    def _normalize_line_commands(self, commands):
        normalized = []
        for command in commands or []:
            if not isinstance(command, (list, tuple)) or len(command) < 3 or command[0] != 0:
                normalized.append(command)
                continue
            line_vals = dict(command[2] or {})
            has_payload = any(
                line_vals.get(field_name)
                for field_name in ("code", "name", "spec", "uom_id", "quantity", "price")
            )
            if not has_payload:
                continue
            if not line_vals.get("name"):
                line_vals["name"] = line_vals.get("code") or line_vals.get("spec") or "未命名清单"
            normalized.append((command[0], command[1], line_vals))
        return normalized

    @api.depends("line_ids.amount")
    def _compute_amounts(self):
        for bid in self:
            bid.amount_total = sum(bid.line_ids.mapped("amount"))

    @api.depends("guarantee_ids.amount", "guarantee_ids.type")
    def _compute_guarantee_stats(self):
        for bid in self:
            total = 0.0
            out = 0.0
            for rec in bid.guarantee_ids:
                if rec.type == "out":
                    total += rec.amount or 0.0
                    out += rec.amount or 0.0
                elif rec.type == "return":
                    out -= rec.amount or 0.0
            bid.guarantee_total = total
            bid.guarantee_outstanding = out

    @api.depends("state", "award_confirmed_at", "contract_id")
    def _compute_award_confirmation_feedback(self):
        for bid in self:
            if bid.award_confirmed_at:
                bid.award_confirmation_state = "confirmed"
                if bid.contract_id:
                    bid.award_contract_handoff_message = _(
                        "已关联历史合同；本次中标确认不会改写合同金额。"
                    )
                else:
                    bid.award_contract_handoff_message = _(
                        "中标事实已确认，合同尚未生成；请在后续合同承接办理中核对计价依据。"
                    )
            elif bid.state == "won":
                bid.award_confirmation_state = "legacy_unverified"
                bid.award_contract_handoff_message = _(
                    "历史中标记录缺少事实快照，来源待核实；系统不会自动回填。"
                )
            else:
                bid.award_confirmation_state = "pending"
                bid.award_contract_handoff_message = False

    # ===== 状态流转 =====
    def _reload(self):
        return {"type": "ir.actions.client", "tag": "reload"}

    def action_open_project_wbs(self):
        self.ensure_one()
        if not self.project_id:
            raise UserError(_("请先选择投标项目。"))
        return self.project_id._action_open_related("smart_construction_core.action_project_wbs")

    def action_to_prepare(self):
        return self._set_state("prepare")

    def action_to_estimating(self):
        return self._set_state("estimating")

    def action_to_submitted(self):
        return self._set_state("submitted")

    def action_to_waiting(self):
        return self._set_state("waiting")

    def action_mark_won(self):
        self.check_access_rights("write")
        self.check_access_rule("write")
        for bid in self.sorted("id"):
            self.env.cr.execute(
                "SELECT id FROM tender_bid WHERE id = %s FOR UPDATE",
                [bid.id],
            )
            bid.invalidate_recordset(
                list(_TENDER_AWARD_SNAPSHOT_FIELDS) + ["state", "contract_id"]
            )
            if bid.award_confirmed_at:
                continue
            if bid.state not in ("submitted", "waiting", "won"):
                raise UserError(_("只有已提交、等待开标或待核实的历史中标记录可以确认中标事实。"))

            opening = bid.award_opening_id.exists()
            if not opening:
                raise UserError(_("请明确选择本次采用的中标开标记录。"))
            if opening.bid_id != bid:
                raise UserError(_("所选开标记录不属于当前投标。"))
            if opening.result != "won":
                raise UserError(_("所选开标记录的结果不是中标。"))
            currency = opening.currency_id
            if not currency or currency.round(opening.win_price or 0.0) <= 0:
                raise UserError(_("所选开标记录必须包含大于零的正式中标金额。"))
            if not bid.award_source_kind:
                raise UserError(_("请选择中标金额所依据的正式资料类型。"))
            source_reference = (bid.award_source_reference or "").strip()
            if not source_reference:
                raise UserError(_("请填写中标通知或最终报价资料的编号或名称。"))
            if bid.award_source_attachment_id:
                allowed_attachments = (
                    opening.attachment_ids | bid.tech_attachment_ids | bid.biz_attachment_ids
                )
                if bid.award_source_attachment_id not in allowed_attachments:
                    raise UserError(_("中标资料附件必须来自所选开标记录或当前投标资料。"))

            bid.with_context(
                tender_award_authority=_TENDER_AWARD_AUTHORITY_TOKEN
            ).write(
                {
                    "state": "won",
                    "award_amount": opening.win_price,
                    "award_currency_id": currency.id,
                    "award_tax_basis": bid.award_tax_basis or "unknown",
                    "award_source_reference": source_reference,
                    "award_confirmed_by_id": self.env.user.id,
                    "award_confirmed_at": fields.Datetime.now(),
                }
            )
        return self._reload()

    def action_mark_lost(self):
        return self._set_state("lost")

    def _set_state(self, target_state):
        if target_state == "won":
            raise UserError(_("请使用“确认中标事实”动作并明确选择中标开标记录。"))
        if any(bid.award_confirmed_at for bid in self):
            raise UserError(_("中标事实已确认，不能通过普通状态动作改写。"))
        res = self.write({"state": target_state})
        return self._reload() if res else res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if _TENDER_AWARD_CONFIRMATION_OWNED_FIELDS.intersection(vals):
                raise UserError(_("中标事实系统快照只能由“确认中标事实”动作生成。"))
            project_id = vals.get("project_id") or self._context_project_id()
            if project_id:
                vals.setdefault("project_id", project_id)
                if not vals.get("owner_id"):
                    project = self.env["project.project"].browse(project_id).exists()
                    if project and project.owner_id:
                        vals["owner_id"] = project.owner_id.id
            if "line_ids" in vals:
                vals["line_ids"] = self._normalize_line_commands(vals.get("line_ids"))
        return super().create(vals_list)

    def write(self, vals):
        award_authorized = (
            self.env.context.get("tender_award_authority")
            is _TENDER_AWARD_AUTHORITY_TOKEN
        )
        if not award_authorized:
            if vals.get("state") == "won" and any(bid.state != "won" for bid in self):
                raise UserError(_("请使用“确认中标事实”动作登记正式中标结果。"))
            if _TENDER_AWARD_SNAPSHOT_FIELDS.intersection(vals) and any(
                bid.award_confirmed_at for bid in self
            ):
                raise UserError(_("中标事实快照已确认，不能直接改写。"))
            if _TENDER_AWARD_CONFIRMATION_OWNED_FIELDS.intersection(vals):
                raise UserError(_("中标事实系统快照只能由“确认中标事实”动作生成。"))
            if "state" in vals and vals.get("state") != "won" and any(
                bid.award_confirmed_at for bid in self
            ):
                raise UserError(_("中标事实已确认，不能直接更改状态。"))
        if "line_ids" in vals:
            vals = dict(vals)
            vals["line_ids"] = self._normalize_line_commands(vals.get("line_ids"))
        return super().write(vals)


class TenderBidLine(models.Model):
    _name = "tender.bid.line"
    _description = "投标清单行"
    _order = "bid_id, sequence, id"

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="cascade")
    project_id = fields.Many2one(related="bid_id.project_id", store=True, readonly=True)
    sequence = fields.Integer("序号", default=10)
    code = fields.Char("清单编码")
    name = fields.Char("清单名称", required=True)
    spec = fields.Char("项目特征")
    uom_id = fields.Many2one("uom.uom", string="单位")
    quantity = fields.Float("工程量", default=0.0)
    price = fields.Monetary("单价", currency_field="currency_id")
    amount = fields.Monetary(
        "合价", currency_field="currency_id", compute="_compute_amount", store=True
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        related="bid_id.currency_id",
        store=True,
        readonly=True,
    )

    @api.depends("quantity", "price")
    def _compute_amount(self):
        for line in self:
            line.amount = (line.quantity or 0.0) * (line.price or 0.0)


class TenderDocPurchase(models.Model):
    _name = "tender.doc.purchase"
    _description = "投标文件购买申请"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["submitted"]
    _state_to = ["approved"]

    company_id = fields.Many2one(related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text("驳回原因", readonly=True, copy=False)

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="cascade", tracking=True)
    project_id = fields.Many2one(related="bid_id.project_id", store=True, readonly=True)
    applicant_id = fields.Many2one("res.users", string="申请人", default=lambda self: self.env.user)
    apply_date = fields.Date("申请日期", default=fields.Date.context_today)
    amount = fields.Monetary("金额", currency_field="currency_id")
    invoice_no = fields.Char("发票号/凭证号")
    payment_method = fields.Char("缴费方式", index=True)
    receipt_partner_id = fields.Many2one(
        "res.partner",
        string="收款单位",
        domain=["|", ("supplier_rank", ">", 0), ("customer_rank", ">", 0)],
        index=True,
        tracking=True,
    )
    receipt_partner_name = fields.Char("历史/快照收款单位", index=True)
    receipt_payee_name = fields.Char("收款人", index=True)
    receipt_bank_name = fields.Char("开户银行", index=True)
    receipt_bank_account = fields.Char("收款账户", index=True)
    remark = fields.Text("备注")
    legacy_visible_applicant_name = fields.Char("历史申请人", readonly=True)
    legacy_visible_document_state = fields.Char("历史单据状态", readonly=True)
    legacy_source_created_by = fields.Char("录入人", index=True)
    legacy_source_created_at = fields.Datetime("录入时间", index=True)
    legacy_record_id = fields.Char("历史记录ID", index=True)
    legacy_source_table = fields.Char("来源表", index=True)
    legacy_attachment_ref = fields.Char("历史附件引用", readonly=True, index=True)
    attachment_ids = fields.Many2many("ir.attachment", string="附件")
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "审批中"), ("approved", "已通过"), ("rejected", "已驳回")],
        string="状态",
        default="draft",
        tracking=True,
    )
    processing_advisory = fields.Char(
        "办理建议",
        compute="_compute_processing_advisory",
        help="资料完整性只形成办理建议，不阻断提交或审核节奏。",
        sc_ui_usage="interaction",
    )
    currency_id = fields.Many2one(
        "res.currency", related="bid_id.currency_id", store=True, readonly=True
    )

    @api.depends(
        "apply_date",
        "amount",
        "payment_method",
        "receipt_partner_id",
        "receipt_partner_name",
        "receipt_bank_account",
    )
    def _compute_processing_advisory(self):
        for record in self:
            suggestions = []
            if not record.apply_date:
                suggestions.append("建议补充申请日期")
            if not record.amount or record.amount <= 0:
                suggestions.append("建议补充有效金额")
            if not record.payment_method:
                suggestions.append("建议补充缴费方式")
            if not record.receipt_partner_id and not record.receipt_partner_name:
                suggestions.append("建议补充收款单位")
            if not record.receipt_bank_account:
                suggestions.append("建议补充收款账户")
            record.processing_advisory = (
                "；".join(suggestions) if suggestions else ""
            )

    def _processing_notification(self, title):
        suggestions = [
            advisory
            for advisory in self.mapped("processing_advisory")
            if advisory and advisory != "当前办理资料已完善"
        ]
        if not suggestions:
            return True
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": "；".join(dict.fromkeys(suggestions)),
                "type": "warning",
                "sticky": False,
            },
        }

    def _receipt_partner_snapshot_values(self, partner):
        if not partner:
            return {}
        return {
            "receipt_partner_name": partner.display_name or partner.name,
            "receipt_payee_name": partner.sc_account_name or partner.name,
            "receipt_bank_name": partner.sc_bank_name or "",
            "receipt_bank_account": partner.sc_bank_account or "",
        }

    @api.onchange("receipt_partner_id")
    def _onchange_receipt_partner_id(self):
        result_values = {}
        for record in self:
            if record.receipt_partner_id:
                values = record._receipt_partner_snapshot_values(record.receipt_partner_id)
                record.receipt_partner_name = values.get("receipt_partner_name")
                record.receipt_payee_name = values.get("receipt_payee_name")
                record.receipt_bank_name = values.get("receipt_bank_name")
                record.receipt_bank_account = values.get("receipt_bank_account")
                result_values.update(values)
        if result_values:
            return {"value": result_values}
        return {}

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get("state", self.env.context.get("default_state", "draft")) != "draft" for vals in vals_list):
            raise UserError("状态必须通过提交和审批动作产生。")
        for vals in vals_list:
            partner_id = vals.get("receipt_partner_id")
            if partner_id:
                partner = self.env["res.partner"].browse(partner_id).exists()
                for key, value in self._receipt_partner_snapshot_values(partner).items():
                    if not vals.get(key):
                        vals[key] = value
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state in ("draft", "rejected") and self.validation_status not in ("waiting", "pending", "validated")

    def write(self, vals):
        vals = dict(vals or {})
        if "state" in vals and self.env.context.get("sc_tender_purchase_approval_token") is not _TENDER_PURCHASE_APPROVAL_TOKEN:
            raise UserError("状态必须通过提交和审批动作产生。")
        if {"bid_id", "amount"}.intersection(vals) and any(record.state not in ("draft", "rejected") for record in self):
            raise UserError("在审或已通过的申请不能修改投标来源或审批金额。")
        if "receipt_partner_id" in vals and vals.get("receipt_partner_id"):
            partner = self.env["res.partner"].browse(vals["receipt_partner_id"]).exists()
            for key, value in self._receipt_partner_snapshot_values(partner).items():
                if not vals.get(key):
                    vals[key] = value
        return super().write(vals)

    def _write_approval_state(self, values):
        return self.with_context(sc_tender_purchase_approval_token=_TENDER_PURCHASE_APPROVAL_TOKEN).write(values)

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted", "rejected"):
                raise UserError("只有草稿、驳回或待重新提交的申请可以提交。")
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return self._processing_notification("已提交，建议继续完善资料")

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._write_approval_state({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                reviews = record.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
                reason = reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[:1].comment if reviews else "统一审批驳回（未填写原因）"
                record.with_context(skip_validation_check=True)._write_approval_state({"state": "rejected", "reject_reason": reason})

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_reject(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._reject_submission_review(self)

    def action_reset_draft(self):
        if any(record.state != "rejected" for record in self):
            raise UserError("只有已驳回申请可以重置草稿。")
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "draft"})
        return True


class TenderSurvey(models.Model):
    _name = "tender.survey"
    _description = "投标项目勘察"

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="cascade")
    project_id = fields.Many2one(related="bid_id.project_id", store=True, readonly=True)
    survey_date = fields.Date("踏勘日期", default=fields.Date.context_today)
    location = fields.Char("踏勘地点")
    member_ids = fields.Many2many("res.users", string="踏勘人员")
    issue_notes = fields.Text("现场问题与风险")
    attachment_ids = fields.Many2many("ir.attachment", string="现场照片/文件")


class TenderDocReview(models.Model):
    _name = "tender.doc.review"
    _description = "投标文件审查"

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="cascade")
    project_id = fields.Many2one(related="bid_id.project_id", store=True, readonly=True)
    version = fields.Char("版本/批次")
    reviewer_ids = fields.Many2many("res.users", string="审查人")
    comment = fields.Text("审查意见")
    attachment_ids = fields.Many2many("ir.attachment", string="文件版本")
    state = fields.Selection(
        [("draft", "草稿"), ("reviewing", "审查中"), ("approved", "已通过"), ("rejected", "已驳回")],
        default="draft",
    )


class TenderOpening(models.Model):
    _name = "tender.opening"
    _description = "开标登记"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="cascade", tracking=True)
    project_id = fields.Many2one(related="bid_id.project_id", store=True, readonly=True)
    open_time = fields.Datetime("开标时间")
    result = fields.Selection(
        [("pending", "未决"), ("won", "中标"), ("lost", "未中标"), ("backup", "候补")],
        default="pending",
        tracking=True,
    )
    win_price = fields.Monetary("中标价", currency_field="currency_id")
    competitor_ids = fields.One2many(
        "tender.opening.competitor", "opening_id", string="竞争对手"
    )
    remark = fields.Text("备注")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "tender_opening_attachment_rel",
        "opening_id",
        "attachment_id",
        string="附件",
    )
    currency_id = fields.Many2one(
        "res.currency", related="bid_id.currency_id", store=True, readonly=True
    )

    @api.depends("open_time", "result", "win_price", "currency_id")
    def _compute_display_name(self):
        result_labels = dict(self._fields["result"].selection)
        for opening in self:
            parts = []
            if opening.open_time:
                parts.append(fields.Datetime.to_string(opening.open_time))
            parts.append(result_labels.get(opening.result, opening.result or "开标记录"))
            if opening.win_price:
                currency_name = opening.currency_id.name if opening.currency_id else ""
                parts.append(f"{opening.win_price:.2f} {currency_name}".strip())
            opening.display_name = " / ".join(parts)


class TenderOpeningCompetitor(models.Model):
    _name = "tender.opening.competitor"
    _description = "竞争对手报价"

    opening_id = fields.Many2one("tender.opening", string="开标记录", required=True, ondelete="cascade")
    name = fields.Char("竞争对手", required=True)
    quote = fields.Monetary("报价", currency_field="currency_id")
    rank = fields.Integer("名次")
    remark = fields.Char("备注")
    currency_id = fields.Many2one(
        "res.currency", related="opening_id.currency_id", store=True, readonly=True
    )


class TenderGuarantee(models.Model):
    _name = "tender.guarantee"
    _description = "投标保证金"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _sc_readonly_navigation_button_methods = {"action_open_treasury_ledger"}
    _state_from = ["submitted"]
    _state_to = ["approved"]

    reject_reason = fields.Text("驳回原因", readonly=True, copy=False)

    bid_id = fields.Many2one("tender.bid", string="投标", required=True, ondelete="restrict", tracking=True)
    legacy_fact_id = fields.Integer(related="bid_id.legacy_fact_id", string="历史投标事实ID", readonly=True)
    legacy_visible_document_state = fields.Char("历史可见状态", readonly=True)
    legacy_visible_document_no = fields.Char("历史可见单据编号", readonly=True)
    legacy_visible_project_name = fields.Char("历史可见项目名称", readonly=True)
    legacy_visible_creator_name = fields.Char("历史可见录入人", readonly=True)
    legacy_visible_created_time = fields.Datetime("历史可见录入时间", readonly=True)
    legacy_visible_attachment = fields.Char("历史可见附件", readonly=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, readonly=True, index=True)
    company_id = fields.Many2one("res.company", string="公司", readonly=True, index=True)
    partner_id = fields.Many2one("res.partner", string="往来单位", readonly=True, index=True)
    type = fields.Selection([("out", "支出"), ("return", "退回")], string="类型", required=True, default="out")
    date = fields.Date("单据日期", default=fields.Date.context_today)
    amount = fields.Monetary("金额", currency_field="currency_id", tracking=True)
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "待审批"),
            ("approved", "已通过"),
            ("rejected", "已驳回"),
            ("confirmed", "已确认"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    receipt_bank_account_id = fields.Many2one("res.partner.bank", string="收款账户")
    bank_account_id = fields.Many2one("res.partner.bank", string="付款账户")
    remark = fields.Char("备注")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "tender_guarantee_attachment_rel",
        "guarantee_id",
        "attachment_id",
        string="附件",
    )
    currency_id = fields.Many2one("res.currency", string="币种", required=True, readonly=True)
    treasury_ledger_id = fields.Many2one(
        "sc.treasury.ledger", string="资金台账", readonly=True, index=True, ondelete="restrict"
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
    _sql_constraints = [
        (
            "finance_normalized_identity_present",
            "CHECK(finance_identity_state != 'normalized' OR (project_id IS NOT NULL AND company_id IS NOT NULL AND currency_id IS NOT NULL))",
            "标准保证金事实必须固化项目、公司与币种身份。",
        ),
    ]
    deposit_status_display = fields.Char("状态（展示）", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_push_result = fields.Char("推送结果", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_kingdee_document_no = fields.Char("金蝶单据编号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_document_no = fields.Char("单据编号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_bid_project_title = fields.Char("投标项目名称", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_bid_project_name = fields.Char("投标项目", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_engineering_project_name = fields.Char("工程项目", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_type_display = fields.Char("保证金类型", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_company_name = fields.Char("所属公司", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_amount_display = fields.Char("保证金金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_return_date = fields.Char("退回日期", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_return_amount = fields.Char("退回金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_return_project = fields.Char("退回项目", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_return_document_no = fields.Char("退回单编号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_return_account = fields.Char("退回账户", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_project_name = fields.Char("项目名称", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_transfer_unit = fields.Char("转款单位", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_remittance_method = fields.Char("汇款方式", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_receipt_account_name = fields.Char("收款账户名称", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_received_amount_display = fields.Char("已退保证金金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_receipt_document_no = fields.Char("收保证金单号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_unit_name = fields.Char("单位", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_refund_amount = fields.Char("退还金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_receipt_account_no = fields.Char("收款账号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_receipt_bank_name = fields.Char("收款开户行", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_refund_account_no = fields.Char("退还账号", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_refund_bank_name = fields.Char("退还开户行", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_returned_amount_display = fields.Char("已退金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_unreturned_amount_display = fields.Char("未退金额", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_need_return_text = fields.Char("是否需要退回", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_payee_unit = fields.Char("收款单位", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_payment_account = fields.Char("支付账户", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_note_display = fields.Char("备注（展示）", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_attachment_text = fields.Char("附件（展示）", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_source_created_by = fields.Char("录入人", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)
    deposit_source_created_at = fields.Char("录入时间", compute="_compute_deposit_return_visible_fields", store=True, readonly=True)

    def _deposit_return_payload_by_id(self):
        payload_by_id = {}
        ids = [record.id for record in self if record.id]
        if not ids:
            return payload_by_id
        try:
            self.env.cr.execute("SELECT to_regclass('public.sc_p1_legacy_visible_alias_payload')")
            exists = self.env.cr.fetchone()
            if not exists or not exists[0]:
                return payload_by_id
            self.env.cr.execute(
                """
                SELECT res_id, payload
                  FROM sc_p1_legacy_visible_alias_payload
                 WHERE model = %s AND res_id = ANY(%s)
                """,
                [self._name, ids],
            )
            for res_id, payload in self.env.cr.fetchall():
                if isinstance(payload, str):
                    try:
                        payload = json.loads(payload)
                    except ValueError:
                        payload = {}
                payload_by_id[int(res_id)] = payload if isinstance(payload, dict) else {}
        except Exception:
            return payload_by_id
        return payload_by_id

    @staticmethod
    def _deposit_return_payload_value(payload, label):
        value = payload.get(label) if isinstance(payload, dict) else ""
        return "" if value is None else str(value)

    @staticmethod
    def _deposit_return_state_label(value):
        labels = {
            "-1": "已作废",
            "0": "未审核",
            "1": "审核中",
            "2": "审核通过",
            "3": "已驳回",
            "4": "已作废",
            "draft": "草稿",
            "confirmed": "已确认",
            "cancel": "已取消",
        }
        return labels.get(str(value or ""), str(value or ""))

    @staticmethod
    def _deposit_return_amount_text(value):
        if value in (False, None, ""):
            return ""
        if float(value).is_integer():
            return str(int(value))
        return str(value)

    @staticmethod
    def _deposit_return_clean_note(value):
        note = str(value or "").strip()
        if not note:
            return ""
        if note.startswith("历史投标保证金"):
            return ""
        if "old_id=" in note and "; " in note:
            suffix = note.rsplit("; ", 1)[-1].strip()
            return suffix if suffix and "old_id=" not in suffix else note
        return note

    def _deposit_return_attachment_text(self, payload_value):
        value = str(payload_value or "").strip()
        if value:
            compact = value.replace("-", "").replace("_", "")
            if len(compact) == 32 and compact.isalnum():
                return "附件(1)"
            return value
        count = len(self.attachment_ids)
        return "附件(%s)" % count if count else ""

    @api.depends(
        "legacy_visible_document_state",
        "legacy_visible_document_no",
        "legacy_visible_project_name",
        "legacy_visible_creator_name",
        "legacy_visible_created_time",
        "legacy_visible_attachment",
        "project_id",
        "type",
        "amount",
        "state", "validation_status",
        "receipt_bank_account_id",
        "receipt_bank_account_id.partner_id",
        "bank_account_id",
        "remark",
        "attachment_ids",
    )
    def _compute_deposit_return_visible_fields(self):
        payload_by_id = self._deposit_return_payload_by_id()
        type_labels = dict(self._fields["type"].selection)
        for record in self:
            payload = payload_by_id.get(record.id, {})
            value = lambda label: record._deposit_return_payload_value(payload, label)
            project_name = record.project_id.display_name or ""
            status = value("状态") or record._sc_approval_state_label() or record._deposit_return_state_label(record.state)
            payment_account = value("支付账户") or record.bank_account_id.acc_number or ""
            payee_unit = value("收款单位") or record.receipt_bank_account_id.partner_id.display_name or ""
            created_at = value("录入时间")
            if not created_at and record.legacy_visible_created_time:
                created_at = fields.Datetime.to_string(record.legacy_visible_created_time)
            record.deposit_status_display = status
            record.deposit_push_result = value("推送结果")
            record.deposit_kingdee_document_no = value("金蝶单据编号")
            record.deposit_document_no = (
                value("单据编号")
                or record.bid_id.name
                or ""
            )
            record.deposit_bid_project_title = value("投标项目名称") or project_name
            record.deposit_bid_project_name = value("投标项目") or project_name
            record.deposit_engineering_project_name = value("工程项目") or project_name
            record.deposit_type_display = value("保证金类型") or type_labels.get(record.type, "") or ""
            record.deposit_company_name = value("所属公司")
            record.deposit_amount_display = value("保证金金额") or record._deposit_return_amount_text(record.amount)
            record.deposit_return_date = value("退回日期")
            record.deposit_return_amount = value("退回金额")
            record.deposit_return_project = value("退回项目")
            record.deposit_return_document_no = value("退回单编号")
            record.deposit_return_account = value("退回账户")
            record.deposit_project_name = value("项目名称") or project_name
            record.deposit_transfer_unit = value("转款单位")
            record.deposit_remittance_method = value("汇款方式")
            record.deposit_receipt_account_name = value("收款账户名称")
            record.deposit_received_amount_display = value("已退保证金金额")
            record.deposit_receipt_document_no = value("收保证金单号")
            record.deposit_unit_name = value("单位")
            record.deposit_refund_amount = value("退还金额")
            record.deposit_receipt_account_no = value("收款账号")
            record.deposit_receipt_bank_name = value("收款开户行")
            record.deposit_refund_account_no = value("退还账号")
            record.deposit_refund_bank_name = value("退还开户行")
            record.deposit_returned_amount_display = value("已退金额")
            record.deposit_unreturned_amount_display = value("未退金额")
            record.deposit_need_return_text = value("是否需要退回")
            record.deposit_payee_unit = payee_unit
            record.deposit_payment_account = payment_account
            record.deposit_note_display = value("备注") or record._deposit_return_clean_note(record.remark)
            record.deposit_attachment_text = record._deposit_return_attachment_text(value("附件"))
            record.deposit_source_created_by = value("录入人") or ""
            record.deposit_source_created_at = created_at

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if "bid_id" in fields_list and not res.get("bid_id"):
            project_id = self.env.context.get("default_project_id") or self.env.context.get("current_project_id")
            try:
                project_id = int(project_id) if project_id else False
            except (TypeError, ValueError):
                project_id = False
            if project_id:
                bid = self.env["tender.bid"].search([("project_id", "=", project_id)], order="id desc", limit=1)
                if bid:
                    res["bid_id"] = bid.id
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("state", self.env.context.get("default_state", "draft")) != "draft":
                raise UserError(_("投标保证金必须从草稿提交审批，不能直接创建为后续状态。"))
            bid = self.env["tender.bid"].browse(vals.get("bid_id")).exists()
            if not bid or not bid.project_id or not bid.project_id.company_id or not bid.currency_id:
                raise ValidationError(_("投标保证金必须关联公司与币种身份完整的有效投标。"))
            vals["project_id"] = bid.project_id.id
            vals["company_id"] = bid.project_id.company_id.id
            vals["partner_id"] = bid.owner_id.id or False
            vals["currency_id"] = bid.currency_id.id
            vals["finance_identity_state"] = "normalized"
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state in ("draft", "rejected") and self.validation_status not in ("waiting", "pending", "validated")

    def write(self, vals):
        authoritative = self.env.context.get("sc_tender_guarantee_authority_token") is _TENDER_GUARANTEE_AUTHORITY_TOKEN
        if not authoritative and ("state" in vals or "finance_identity_state" in vals):
            raise UserError(_("保证金确认终态与财务身份只能由正式业务动作写入。"))
        if any(record.state == "confirmed" for record in self) and not authoritative:
            allowed = {"remark", "attachment_ids", "write_uid", "write_date"}
            if set(vals) - allowed:
                raise UserError(_("已确认保证金事实只允许补充备注或附件。"))
        reviewed_fields = {"bid_id", "project_id", "company_id", "partner_id", "currency_id", "type", "date", "amount", "receipt_bank_account_id", "bank_account_id", "treasury_ledger_id"}
        if reviewed_fields.intersection(vals) and any(record.state not in ("draft", "rejected") for record in self) and not authoritative:
            raise UserError(_("在审或已通过保证金不能修改审批内容与财务身份。"))
        if "bid_id" in vals:
            bid = self.env["tender.bid"].browse(vals.get("bid_id")).exists()
            if not bid or not bid.project_id or not bid.project_id.company_id or not bid.currency_id:
                raise ValidationError(_("投标保证金必须关联公司与币种身份完整的有效投标。"))
            vals = dict(
                vals,
                project_id=bid.project_id.id,
                company_id=bid.project_id.company_id.id,
                partner_id=bid.owner_id.id or False,
                currency_id=bid.currency_id.id,
            )
        return super().write(vals)

    def _write_finance_authority(self, vals):
        result = self.with_context(sc_tender_guarantee_authority_token=_TENDER_GUARANTEE_AUTHORITY_TOKEN).write(vals)
        self.flush_recordset(list(vals))
        return result

    def _ensure_treasury_ledger(self):
        self.ensure_one()
        direction = "in" if self.type == "return" else "out"
        ledger = self.env["sc.treasury.ledger"].sudo()._create_authoritative(
            {
                "date": self.date or fields.Date.context_today(self),
                "project_id": self.project_id.id,
                "partner_id": self.partner_id.id or False,
                "direction": direction,
                "amount": self.amount,
                "currency_id": self.currency_id.id,
                "source_kind": "runtime",
                "source_model": self._name,
                "source_res_id": self.id,
                "state": "posted",
                "note": self.remark or _("auto:tender_guarantee_confirmed"),
            }
        )
        self._write_finance_authority({"treasury_ledger_id": ledger.id})
        return ledger

    def action_open_treasury_ledger(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        direction = "in" if self.type == "return" else "out"
        domain = [
            ("id", "=", self.treasury_ledger_id.id),
            ("source_model", "=", self._name),
            ("source_res_id", "=", self.id),
            ("project_id", "=", self.project_id.id),
            ("company_id", "=", self.company_id.id),
            ("currency_id", "=", self.currency_id.id),
            ("direction", "=", direction),
            ("state", "=", "posted"),
        ]
        ledger = self.env["sc.treasury.ledger"].search(domain, limit=1)
        if not ledger:
            raise UserError(_("该保证金没有当前角色可读取的入账流水。"))
        action = self.env.ref("smart_construction_core.action_sc_treasury_ledger").sudo().read()[0]
        action.update(name=_("投标保证金资金流水"), domain=domain, context={"create": False})
        return action

    def _check_submission_identity(self):
        for record in self:
            if not record.date or not record.amount or record.amount <= 0:
                raise ValidationError(_("提交保证金前必须填写有效日期和正金额。"))
            if (
                record.finance_identity_state != "normalized"
                or record.company_id != record.project_id.company_id
                or record.project_id != record.bid_id.project_id
                or record.currency_id != record.bid_id.currency_id
            ):
                raise ValidationError(_("保证金财务身份已与投标或项目失配，请重建草稿后再提交。"))

    def action_submit(self):
        if any(record.state not in ("draft", "submitted", "rejected") for record in self):
            raise UserError(_("只有草稿、驳回或待重新提交的保证金可以提交。"))
        self._check_submission_identity()
        self.with_context(skip_validation_check=True)._write_finance_authority({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_finance_authority({"state": "approved", "reject_reason": False})
        return True

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._check_submission_identity()
                record._write_finance_authority({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                reviews = record.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
                reason = reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[:1].comment if reviews else "统一审批驳回（未填写原因）"
                record.with_context(skip_validation_check=True)._write_finance_authority({"state": "rejected", "reject_reason": reason})

    def action_confirm(self):
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._check_submission_identity()
            record._write_finance_authority({"state": "confirmed"})
            record._ensure_treasury_ledger()
        return True

    def action_cancel(self):
        if any(record.state not in ("draft", "rejected") for record in self):
            raise UserError(_("只有草稿或驳回保证金可以取消。"))
        self.with_context(skip_validation_check=True)._write_finance_authority({"state": "cancel"})
        return True

    def action_reset_draft(self):
        if any(record.state not in ("cancel", "rejected") for record in self):
            raise UserError(_("只有取消或驳回保证金可以重置；已确认事实必须走冲销流程。"))
        self.restart_validation()
        self.with_context(skip_validation_check=True)._write_finance_authority({"state": "draft"})
        return True
