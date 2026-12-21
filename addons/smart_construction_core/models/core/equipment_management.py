# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from ..support.state_guard import require_draft_creation


_COST_SOURCE_STATE_CONTEXT_KEY = "sc_cost_source_state_transition"
_COST_SOURCE_STATE_TOKEN = object()
_EQUIPMENT_APPROVAL_STATE_TOKEN = object()


class ScEquipmentPlan(models.Model):
    _name = "sc.equipment.plan"
    _description = "设备计划"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "plan_date desc, id desc"

    name = fields.Char(string="计划单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    plan_date = fields.Date(string="计划日期", required=True, default=fields.Date.context_today, index=True)
    start_date = fields.Date(string="计划开始日期", index=True)
    end_date = fields.Date(string="计划结束日期", index=True)
    usage_location = fields.Char(string="计划使用地点", index=True)
    owner_id = fields.Many2one("res.users", string="负责人", default=lambda self: self.env.user, index=True)
    supplier_id = fields.Many2one("res.partner", string="建议供应单位", index=True)
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "已提交"), ("approved", "已确认"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.equipment.plan.line", "plan_id", string="计划明细")
    note = fields.Text(string="计划说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_equipment_plan_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用设备计划已迁移为专业设备计划。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.equipment.plan") or _("设备计划")
        return super().create(vals_list)

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_equipment_approval_state_token") is not _EQUIPMENT_APPROVAL_STATE_TOKEN:
            raise UserError(_("状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_approval_state(self, vals):
        return self.with_context(sc_equipment_approval_state_token=_EQUIPMENT_APPROVAL_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._write_approval_state({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                record.with_context(skip_validation_check=True)._write_approval_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的设备计划可以提交。"))
            if not record.line_ids:
                raise ValidationError(_("提交设备计划前必须维护计划明细。"))
            record.line_ids._check_values()
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return True

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或已提交状态的设备计划可以取消。"))
        self._write_approval_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的设备计划可以重置为草稿。"))
        self._write_approval_state({"state": "draft"})
        return True

    @api.constrains("start_date", "end_date")
    def _check_date_order(self):
        for record in self:
            if record.start_date and record.end_date and record.start_date > record.end_date:
                raise ValidationError(_("计划开始日期不能晚于计划结束日期。"))


class ScEquipmentPlanLine(models.Model):
    _name = "sc.equipment.plan.line"
    _description = "设备计划明细"
    _order = "plan_id, sequence, id"

    plan_id = fields.Many2one("sc.equipment.plan", string="计划单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="plan_id.project_id", store=True, index=True)
    equipment_name = fields.Char(string="设备名称", required=True)
    equipment_code = fields.Char(string="设备编号")
    planned_qty = fields.Float(string="计划台数", required=True, default=1)
    planned_hours = fields.Float(string="计划台时")
    usage_location = fields.Char(string="使用地点")
    operator_requirement = fields.Char(string="操作要求")
    note = fields.Char(string="备注")

    @api.constrains("planned_qty", "planned_hours")
    def _check_values(self):
        for record in self:
            if record.planned_qty <= 0:
                raise ValidationError(_("计划台数必须大于0。"))
            if record.planned_hours < 0:
                raise ValidationError(_("计划台时不能为负数。"))


class ScEquipmentRequest(models.Model):
    _name = "sc.equipment.request"
    _description = "设备申请"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "request_date desc, id desc"

    name = fields.Char(string="申请单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    plan_id = fields.Many2one("sc.equipment.plan", string="来源设备计划", index=True)
    request_date = fields.Date(string="申请日期", required=True, default=fields.Date.context_today, index=True)
    required_date = fields.Date(string="需用日期", index=True)
    usage_location = fields.Char(string="使用地点", index=True)
    requester_id = fields.Many2one("res.users", string="申请人", default=lambda self: self.env.user, index=True)
    supplier_id = fields.Many2one("res.partner", string="建议供应单位", index=True)
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    quantity_total = fields.Float(
        string="总数量",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    amount_total = fields.Monetary(
        string="总金额",
        currency_field="currency_id",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    invoice_amount = fields.Monetary(
        string="已开票金额",
        currency_field="currency_id",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    paid_amount = fields.Monetary(
        string="已付款金额",
        currency_field="currency_id",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    unpaid_amount = fields.Monetary(
        string="未付款金额",
        currency_field="currency_id",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    uninvoiced_amount = fields.Monetary(
        string="未开票金额",
        currency_field="currency_id",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    tax_rate_text = fields.Char(
        string="税率",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    vat_type_text = fields.Char(
        string="增值税类型",
        compute="_compute_request_boundary_fields",
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "已提交"), ("approved", "已确认"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.equipment.request.line", "request_id", string="申请明细")
    note = fields.Text(string="申请说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_equipment_request_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用设备申请已迁移为专业设备申请。"),
    ]

    @api.depends("line_ids.requested_qty")
    def _compute_request_boundary_fields(self):
        for record in self:
            record.quantity_total = sum(record.line_ids.mapped("requested_qty"))
            record.amount_total = 0.0
            record.invoice_amount = 0.0
            record.paid_amount = 0.0
            record.unpaid_amount = 0.0
            record.uninvoiced_amount = 0.0
            record.tax_rate_text = False
            record.vat_type_text = False

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.equipment.request") or _("设备申请")
        return super().create(vals_list)

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_equipment_approval_state_token") is not _EQUIPMENT_APPROVAL_STATE_TOKEN:
            raise UserError(_("状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_approval_state(self, vals):
        return self.with_context(sc_equipment_approval_state_token=_EQUIPMENT_APPROVAL_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._write_approval_state({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                record.with_context(skip_validation_check=True)._write_approval_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的设备申请可以提交。"))
            if not record.line_ids:
                raise ValidationError(_("提交设备申请前必须维护申请明细。"))
            record.line_ids._check_values()
            record._check_business_anchor()
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return True

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或已提交状态的设备申请可以取消。"))
        self._write_approval_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的设备申请可以重置为草稿。"))
        self._write_approval_state({"state": "draft"})
        return True

    def _check_business_anchor(self):
        for record in self:
            if not record.plan_id:
                continue
            if record.plan_id.project_id != record.project_id:
                raise UserError(_("设备申请的项目必须与来源设备计划一致。"))
            if record.plan_id.state != "approved":
                raise UserError(_("设备申请只能引用已确认的设备计划。"))
            if record.supplier_id and record.plan_id.supplier_id and record.supplier_id != record.plan_id.supplier_id:
                raise UserError(_("设备申请的供应单位必须与来源设备计划一致。"))


class ScEquipmentRequestLine(models.Model):
    _name = "sc.equipment.request.line"
    _description = "设备申请明细"
    _order = "request_id, sequence, id"

    request_id = fields.Many2one("sc.equipment.request", string="申请单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="request_id.project_id", store=True, index=True)
    equipment_name = fields.Char(string="设备名称", required=True)
    equipment_code = fields.Char(string="设备编号")
    requested_qty = fields.Float(string="申请台数", required=True, default=1)
    planned_hours = fields.Float(string="预计台时")
    usage_location = fields.Char(string="使用地点")
    operator_requirement = fields.Char(string="操作要求")
    note = fields.Char(string="备注")

    @api.constrains("requested_qty", "planned_hours")
    def _check_values(self):
        for record in self:
            if record.requested_qty <= 0:
                raise ValidationError(_("申请台数必须大于0。"))
            if record.planned_hours < 0:
                raise ValidationError(_("预计台时不能为负数。"))


class ScEquipmentUsage(models.Model):
    _name = "sc.equipment.usage"
    _description = "机械台班登记"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "usage_date desc, id desc"
    _FACT_IMMUTABLE_FIELDS = {
        "project_id", "request_id", "usage_date", "equipment_name", "equipment_code",
        "specification", "uom_text", "usage_location", "operator_name",
        "usage_qty", "usage_hours", "supplier_id", "currency_id", "price_unit",
    }

    name = fields.Char(string="登记单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    company_id = fields.Many2one(
        related="project_id.company_id", store=True, readonly=True, string="所属公司"
    )
    request_id = fields.Many2one("sc.equipment.request", string="来源设备申请", index=True, help='建议关联来源设备申请', default=False)
    usage_date = fields.Date(string="使用日期", required=True, default=fields.Date.context_today, index=True, tracking=True)
    equipment_name = fields.Char(string="设备名称", required=True, index=True, tracking=True)
    equipment_code = fields.Char(string="设备编号", index=True, help='建议补充设备编号', default=False)
    specification = fields.Char(string="规格型号", help='建议补充规格型号', default=False)
    uom_text = fields.Char(string="计量单位", default="台时")
    usage_location = fields.Char(string="使用地点", required=True, index=True)
    operator_name = fields.Char(string="操作人员", required=True, index=True)
    usage_qty = fields.Float(string="使用台数", required=True, default=1)
    usage_hours = fields.Float(string="使用台时", required=True)
    supplier_id = fields.Many2one("res.partner", string="供应单位", index=True, help='建议补充供应单位', default=False)
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    price_unit = fields.Monetary(string="台时单价", currency_field="currency_id")
    amount = fields.Monetary(
        string="使用金额",
        currency_field="currency_id",
        compute="_compute_amount",
        store=True,
        readonly=True,
    )
    recorder_id = fields.Many2one("res.users", string="记录人", default=lambda self: self.env.user, index=True)
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "审批中"), ("approved", "已审批待确认"), ("confirmed", "已确认"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_equipment_usage_attachment_rel",
        "usage_id",
        "attachment_id",
        string="附件",
        help='建议上传台班依据',
        default=False,
    )
    note = fields.Text(string="使用说明")
    processing_advisory = fields.Char(
        "办理建议", compute="_compute_processing_advisory", sc_ui_usage="interaction",
        sc_feedback_usage={
            "purpose": "advisory",
            "occurrences": [{
                "view_xmlid": "smart_construction_core.view_sc_equipment_usage_form",
                "native_locator": "/form[1]/sheet[1]/div[1]/field[1]",
                "occurrence_index": 1,
            }],
        },
    )
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_equipment_usage_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用设备使用登记已迁移为专业设备使用登记。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        if (
            self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
            and any(vals.get("state", "draft") != "draft" for vals in vals_list)
        ):
            raise UserError(_("机械台班状态只能通过受控业务动作推进。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.equipment.usage") or _("机械台班登记")
        return super().create(vals_list)

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
        ):
            raise UserError(_("机械台班状态只能通过受控业务动作推进。"))
        if self._FACT_IMMUTABLE_FIELDS & set(vals):
            if self.filtered(lambda record: record.state != "draft"):
                raise UserError(_("非草稿状态的机械台班事实不可修改；请通过受控状态流程处理。"))
        return super().write(vals)

    def _write_cost_source_state(self, vals):
        return self.with_context(
            **{_COST_SOURCE_STATE_CONTEXT_KEY: _COST_SOURCE_STATE_TOKEN}
        ).write(vals)

    def unlink(self):
        if self.filtered(lambda record: record.state != "draft"):
            raise UserError(_("非草稿状态的机械台班事实不可删除。"))
        return super().unlink()

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._write_cost_source_state({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                record.with_context(skip_validation_check=True)._write_cost_source_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})

    def action_submit(self):
        self._check_project_operator()
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的设备使用登记可以提交。"))
            record._check_business_anchor()
        self._check_values()
        self.with_context(skip_validation_check=True)._write_cost_source_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_cost_source_state({"state": "approved", "reject_reason": False})
        return True

    def action_confirm(self):
        self._check_project_manager()
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            if record.state != "approved":
                raise UserError(_("只有已审批状态的设备使用登记可以确认。"))
            record._check_business_anchor()
        self._check_values()
        self._write_cost_source_state({"state": "confirmed"})
        self._sync_project_cost_ledger()
        return True

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted", "approved"):
                raise UserError(_("只有草稿、已提交或已审批状态的设备使用登记可以取消。"))
            if record.state in ("submitted", "approved"):
                record._check_project_manager()
            else:
                record._check_project_operator()
        self._write_cost_source_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        self._check_project_manager()
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的设备使用登记可以重置为草稿。"))
        self._write_cost_source_state({"state": "draft"})
        return True

    def _check_project_operator(self):
        if self.env.su or self.env.user.has_group(
            "smart_construction_core.group_sc_cap_equipment_user"
        ) or self.env.user.has_group("smart_construction_core.group_sc_super_admin"):
            return
        raise UserError(_("你没有权限办理机械台班登记。"))

    def _check_project_manager(self):
        if self.env.su or self.env.user.has_group(
            "smart_construction_core.group_sc_cap_equipment_manager"
        ) or self.env.user.has_group("smart_construction_core.group_sc_super_admin"):
            return
        raise UserError(_("只有项目审批人员可以确认机械台班。"))

    @api.depends("request_id", "supplier_id", "equipment_code", "specification", "attachment_ids")
    def _compute_processing_advisory(self):
        for record in self:
            suggestions = []
            if not record.request_id:
                suggestions.append("建议关联来源设备申请")
            if not record.supplier_id:
                suggestions.append("建议补充供应单位")
            if not record.equipment_code:
                suggestions.append("建议补充设备编号")
            if not record.specification:
                suggestions.append("建议补充规格型号")
            if not record.attachment_ids:
                suggestions.append("建议上传台班依据")
            record.processing_advisory = (
                "；".join(suggestions) if suggestions else ""
            )

    _compute_processing_advisory._sc_feedback_evaluation_review = {
        "purpose": "advisory",
        "inputs": [
            {"field": "request_id", "type": "many2one_presence"},
            {"field": "supplier_id", "type": "many2one_presence"},
            {"field": "equipment_code", "type": "char"},
            {"field": "specification", "type": "char"},
            {"field": "attachment_ids", "type": "many2many_presence"},
        ],
    }

    def _equipment_cost_code(self):
        return self.env["project.cost.code"]._get_or_create_standard_code(
            "MACH",
            "机械成本",
            "machine",
            "机械台班确认时自动归集的成本科目。",
        )

    def _sync_project_cost_ledger(self):
        Ledger = self.env["project.cost.ledger"].sudo()
        cost_code = self._equipment_cost_code()
        values = []
        for record in self:
            values.append({
                "project_id": record.project_id.id,
                "cost_code_id": cost_code.id,
                "date": record.usage_date or fields.Date.context_today(record),
                "qty": (record.usage_qty or 0.0) * (record.usage_hours or 0.0),
                "source_amount": record.amount,
                "source_currency_id": record.currency_id.id,
                "partner_id": record.supplier_id.id,
                "source_model": record._name,
                "source_id": record.id,
                "source_line_id": 0,
                "note": "%s - %s" % (record.name, record.equipment_name),
            })
        return Ledger._upsert_generated_cost_rows(values)

    def _check_business_anchor(self):
        for record in self:
            if not record.request_id:
                continue
            if record.request_id.project_id != record.project_id:
                raise UserError(_("设备使用登记的项目必须与来源设备申请一致。"))
            if record.request_id.state != "approved":
                raise UserError(_("设备使用登记只能引用已确认的设备申请。"))
            if record.supplier_id and record.request_id.supplier_id and record.supplier_id != record.request_id.supplier_id:
                raise UserError(_("设备使用登记的供应单位必须与来源设备申请一致。"))

    @api.depends("usage_qty", "usage_hours", "price_unit")
    def _compute_amount(self):
        for record in self:
            record.amount = (record.usage_qty or 0.0) * (record.usage_hours or 0.0) * (record.price_unit or 0.0)

    @api.constrains("usage_qty", "usage_hours")
    def _check_values(self):
        for record in self:
            if record.usage_qty <= 0:
                raise ValidationError(_("使用台数必须大于0。"))
            if record.usage_hours <= 0:
                raise ValidationError(_("使用台时必须大于0。"))


class ScEquipmentSettlement(models.Model):
    _name = "sc.equipment.settlement"
    _description = "设备结算"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    _order = "settlement_date desc, id desc"

    name = fields.Char(string="结算单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    supplier_id = fields.Many2one("res.partner", string="供应单位", required=True, index=True, tracking=True)
    settlement_date = fields.Date(string="结算日期", required=True, default=fields.Date.context_today, index=True)
    owner_id = fields.Many2one("res.users", string="经办人", default=lambda self: self.env.user, index=True)
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    amount_untaxed = fields.Monetary(string="未税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    tax_amount = fields.Monetary(string="税额", currency_field="currency_id", compute="_compute_amounts", store=True)
    amount_total = fields.Monetary(string="结算金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    settlement_content = fields.Char(
        string="结算内容",
        compute="_compute_settlement_content",
        store=True,
        readonly=True,
    )
    payment_paid_amount = fields.Monetary(
        string="已付款金额",
        currency_field="currency_id",
        compute="_compute_payment_boundary_amounts",
        store=True,
        readonly=True,
    )
    payment_unpaid_amount = fields.Monetary(
        string="未付款金额",
        currency_field="currency_id",
        compute="_compute_payment_boundary_amounts",
        store=True,
        readonly=True,
    )
    payment_requested_amount = fields.Monetary(
        string="已申请金额",
        currency_field="currency_id",
        compute="_compute_payment_boundary_amounts",
        store=True,
        readonly=True,
    )
    payment_unrequested_amount = fields.Monetary(
        string="未申请金额",
        currency_field="currency_id",
        compute="_compute_payment_boundary_amounts",
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "审批中"), ("approved", "已审批待确认"), ("confirmed", "已确认"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.equipment.settlement.line", "settlement_id", string="结算明细")
    note = fields.Text(string="结算说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_equipment_settlement_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用设备结算已迁移为专业设备结算。"),
    ]

    @api.depends("line_ids.amount_untaxed", "line_ids.tax_amount", "line_ids.amount_total")
    def _compute_amounts(self):
        for record in self:
            record.amount_untaxed = sum(record.line_ids.mapped("amount_untaxed"))
            record.tax_amount = sum(record.line_ids.mapped("tax_amount"))
            record.amount_total = sum(record.line_ids.mapped("amount_total"))

    @api.depends("line_ids.equipment_name", "note")
    def _compute_settlement_content(self):
        for record in self:
            names = [name for name in record.line_ids.mapped("equipment_name") if name]
            record.settlement_content = "、".join(names[:3]) or record.note or False

    @api.depends("amount_total")
    def _compute_payment_boundary_amounts(self):
        for record in self:
            amount = record.amount_total or 0.0
            record.payment_paid_amount = 0.0
            record.payment_unpaid_amount = amount
            record.payment_requested_amount = 0.0
            record.payment_unrequested_amount = amount

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.equipment.settlement") or _("设备结算")
        return super().create(vals_list)

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_equipment_approval_state_token") is not _EQUIPMENT_APPROVAL_STATE_TOKEN:
            raise UserError(_("状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_approval_state(self, vals):
        return self.with_context(sc_equipment_approval_state_token=_EQUIPMENT_APPROVAL_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "validated":
                record._write_approval_state({"state": "approved", "reject_reason": False})

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state == "submitted" and record.review_ids and record.validation_status == "rejected":
                record.with_context(skip_validation_check=True)._write_approval_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的设备结算可以提交。"))
            if not record.line_ids:
                raise ValidationError(_("提交设备结算前必须维护结算明细。"))
            record.line_ids._check_values()
            record._check_business_anchor()
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return True

    def action_confirm(self):
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            if record.state != "approved":
                raise UserError(_("只有已审批状态的设备结算可以确认。"))
            record.line_ids._check_values()
            record._check_business_anchor()
        self._write_approval_state({"state": "confirmed"})
        return True

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted", "approved"):
                raise UserError(_("只有草稿、已提交或已审批状态的设备结算可以取消。"))
        self._write_approval_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的设备结算可以重置为草稿。"))
        self._write_approval_state({"state": "draft"})
        return True

    def _check_business_anchor(self):
        for record in self:
            for line in record.line_ids.filtered("usage_id"):
                if line.usage_id.project_id != record.project_id:
                    raise UserError(_("设备结算明细引用的使用登记必须属于同一项目。"))
                if line.usage_id.state != "confirmed":
                    raise UserError(_("设备结算只能引用已确认的设备使用登记。"))
                if line.usage_id.supplier_id and line.usage_id.supplier_id != record.supplier_id:
                    raise UserError(_("设备结算明细引用的使用登记供应单位必须与结算单一致。"))


class ScEquipmentSettlementLine(models.Model):
    _name = "sc.equipment.settlement.line"
    _description = "设备结算明细"
    _order = "settlement_id, sequence, id"

    settlement_id = fields.Many2one("sc.equipment.settlement", string="结算单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="settlement_id.project_id", store=True, index=True)
    usage_id = fields.Many2one("sc.equipment.usage", string="使用登记", index=True)
    equipment_name = fields.Char(string="设备名称", required=True)
    equipment_code = fields.Char(string="设备编号")
    qty = fields.Float(string="结算台时", required=True, default=1)
    unit_name = fields.Char(string="单位", default="台时")
    currency_id = fields.Many2one("res.currency", string="币种", related="settlement_id.currency_id", store=True)
    unit_price = fields.Monetary(string="结算单价", currency_field="currency_id", required=True)
    tax_rate = fields.Float(string="税率%")
    amount_untaxed = fields.Monetary(string="未税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    tax_amount = fields.Monetary(string="税额", currency_field="currency_id", compute="_compute_amounts", store=True)
    amount_total = fields.Monetary(string="含税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    note = fields.Char(string="备注")

    @api.depends("qty", "unit_price", "tax_rate")
    def _compute_amounts(self):
        for record in self:
            amount_untaxed = record.qty * record.unit_price
            tax_amount = amount_untaxed * record.tax_rate / 100
            record.amount_untaxed = amount_untaxed
            record.tax_amount = tax_amount
            record.amount_total = amount_untaxed + tax_amount

    @api.constrains("qty", "unit_price", "tax_rate")
    def _check_values(self):
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("结算台时必须大于0。"))
            if record.unit_price < 0:
                raise ValidationError(_("结算单价不能为负数。"))
            if record.tax_rate < 0:
                raise ValidationError(_("税率不能为负数。"))


_EQUIPMENT_PRICE_TRANSITION = object()


class ScEquipmentPrice(models.Model):
    _name = "sc.equipment.price"
    _description = "设备价格库"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "effective_date desc, id desc"

    name = fields.Char(string="价格编号", required=True, default="新建", tracking=True)
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True, index=True)
    project_id = fields.Many2one("project.project", string="适用项目", index=True, tracking=True)
    supplier_id = fields.Many2one("res.partner", string="供应单位", index=True)
    equipment_name = fields.Char(string="设备名称", required=True, index=True, tracking=True)
    equipment_code = fields.Char(string="设备编号", index=True)
    unit_name = fields.Char(string="计价单位", required=True, default="台时")
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    unit_price = fields.Monetary(string="单价", currency_field="currency_id", required=True, tracking=True)
    tax_rate = fields.Float(string="税率%")
    effective_date = fields.Date(string="生效日期", required=True, default=fields.Date.context_today, index=True)
    expire_date = fields.Date(string="失效日期", index=True)
    state = fields.Selection(
        [("draft", "草稿"), ("active", "生效"), ("inactive", "停用")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    note = fields.Text(string="价格说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_equipment_price_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用设备价格已迁移为专业设备价格。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        require_draft_creation(self, vals_list, legacy_identity=("legacy_fact_model", "legacy_fact_id"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.equipment.price") or _("设备价格")
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state != "inactive"

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get("sc_equipment_price_transition") is not _EQUIPMENT_PRICE_TRANSITION
            and any(record.state != vals["state"] for record in self)
        ):
            raise UserError(_("设备价格状态必须通过正式办理动作变更。"))
        business_fields = {
            "name", "company_id", "project_id", "supplier_id", "equipment_name", "equipment_code",
            "unit_name", "currency_id", "unit_price", "tax_rate", "effective_date", "expire_date",
            "note", "legacy_fact_model", "legacy_fact_id", "legacy_fact_type",
        }
        if business_fields.intersection(vals) and any(not record._sc_can_save_form() for record in self):
            raise UserError(_("单据已结束，不能修改业务内容。"))
        return super().write(vals)

    def _write_lifecycle_state(self, vals):
        return self.with_context(sc_equipment_price_transition=_EQUIPMENT_PRICE_TRANSITION).write(vals)

    def action_activate(self):
        for record in self:
            if record.state != "draft":
                raise UserError(_("只有草稿状态的设备价格可以生效。"))
        self._check_values()
        self._write_lifecycle_state({"state": "active"})
        return True

    def action_deactivate(self):
        for record in self:
            if record.state != "active":
                raise UserError(_("只有生效状态的设备价格可以停用。"))
        self._write_lifecycle_state({"state": "inactive"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "inactive":
                raise UserError(_("只有停用状态的设备价格可以重置为草稿。"))
        self._write_lifecycle_state({"state": "draft"})
        return True

    @api.constrains("unit_price", "tax_rate", "effective_date", "expire_date")
    def _check_values(self):
        for record in self:
            if record.unit_price < 0:
                raise ValidationError(_("设备单价不能为负数。"))
            if record.tax_rate < 0:
                raise ValidationError(_("税率不能为负数。"))
            if record.effective_date and record.expire_date and record.effective_date > record.expire_date:
                raise ValidationError(_("生效日期不能晚于失效日期。"))
