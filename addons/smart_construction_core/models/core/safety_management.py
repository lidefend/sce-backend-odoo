# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from ..support.state_guard import require_draft_creation


_SAFETY_APPROVAL_STATE_TOKEN = object()


class ScSafetyPlan(models.Model):
    _name = "sc.safety.plan"
    _description = "安全施工方案"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "plan_date desc, id desc"

    name = fields.Char(string="方案名称", required=True, tracking=True)
    plan_type = fields.Selection(
        [("general", "分部分项"), ("civilized", "安全文明"), ("dangerous", "危大工程"), ("environment", "环保"), ("epidemic", "防疫")],
        string="方案类型",
        required=True,
        default="general",
        index=True,
    )
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    owner_id = fields.Many2one("res.users", string="负责人", default=lambda self: self.env.user, index=True)
    plan_date = fields.Date(string="编制日期", default=fields.Date.context_today, index=True)
    approval_deadline = fields.Date(string="审批时限", index=True)
    copied_user_ids = fields.Many2many(
        "res.users",
        "sc_safety_plan_copied_user_rel",
        "plan_id",
        "user_id",
        string="抄送人",
    )
    attachment_ids = fields.Many2many("ir.attachment", "sc_safety_plan_attachment_rel", "plan_id", "attachment_id", string="方案附件")
    state = fields.Selection([("draft", "草稿"), ("submitted", "已提交"), ("approved", "已审批"), ("cancel", "已取消")], default="draft", string="状态", index=True, tracking=True)
    description = fields.Text(string="方案说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("状态必须通过办理动作产生。"))
        return super().create(vals_list)

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_safety_approval_state_token") is not _SAFETY_APPROVAL_STATE_TOKEN:
            raise UserError(_("状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_approval_state(self, vals):
        return self.with_context(sc_safety_approval_state_token=_SAFETY_APPROVAL_STATE_TOKEN).write(vals)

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

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的安全施工方案可以提交。"))
            record._check_business_anchor()
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return True

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或已提交状态的安全施工方案可以取消。"))
        self._write_approval_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的安全施工方案可以重置为草稿。"))
        self._write_approval_state({"state": "draft"})
        return True

    def _check_business_anchor(self):
        for plan in self:
            if not plan.description and not plan.attachment_ids:
                raise UserError(_("安全施工方案提交前必须维护方案说明或方案附件。"))


class ScSafetyDisclosure(models.Model):
    _name = "sc.safety.disclosure"
    _description = "安全交底"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "disclosure_date desc, id desc"

    name = fields.Char(string="交底主题", required=True, tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    safety_plan_id = fields.Many2one("sc.safety.plan", string="关联方案", index=True)
    disclosure_date = fields.Date(string="交底日期", default=fields.Date.context_today, index=True)
    approval_deadline = fields.Date(string="确认时限", index=True)
    owner_id = fields.Many2one("res.users", string="交底人", default=lambda self: self.env.user, index=True)
    copied_user_ids = fields.Many2many(
        "res.users",
        "sc_safety_disclosure_copied_user_rel",
        "disclosure_id",
        "user_id",
        string="抄送人",
    )
    participant_note = fields.Text(string="交底对象")
    content = fields.Text(string="交底内容")
    attachment_ids = fields.Many2many("ir.attachment", "sc_safety_disclosure_attachment_rel", "disclosure_id", "attachment_id", string="交底附件")
    state = fields.Selection([("draft", "草稿"), ("submitted", "已提交"), ("approved", "已确认"), ("cancel", "已取消")], default="draft", string="状态", index=True)
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("状态必须通过办理动作产生。"))
        with self.env.cr.savepoint():
            disclosures = super().create(vals_list)
            disclosures._check_business_anchor()
        return disclosures

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_safety_approval_state_token") is not _SAFETY_APPROVAL_STATE_TOKEN:
            raise UserError(_("状态必须通过办理动作产生。"))
        if not {"project_id", "safety_plan_id"}.intersection(vals):
            return super().write(vals)
        with self.env.cr.savepoint():
            result = super().write(vals)
            self._check_business_anchor()
        return result

    def _write_approval_state(self, vals):
        return self.with_context(sc_safety_approval_state_token=_SAFETY_APPROVAL_STATE_TOKEN).write(vals)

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

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_submit(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或待重新提交的安全交底可以提交。"))
            record._check_business_anchor()
            if not record.participant_note or not record.content:
                raise UserError(_("安全交底提交前必须维护交底对象和交底内容。"))
            if record.safety_plan_id and record.safety_plan_id.state != "approved":
                raise UserError(_("关联安全施工方案审批通过后才能提交安全交底。"))
        self.with_context(skip_validation_check=True)._write_approval_state({"state": "submitted"})
        for record in self:
            if not self.env["sc.approval.policy"]._start_submission_review(record):
                record._write_approval_state({"state": "approved", "reject_reason": False})
        return True

    def action_cancel(self):
        for record in self:
            if record.state not in ("draft", "submitted"):
                raise UserError(_("只有草稿或已提交状态的安全交底可以取消。"))
        self._write_approval_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for record in self:
            if record.state != "cancel":
                raise UserError(_("只有已取消状态的安全交底可以重置为草稿。"))
        self._write_approval_state({"state": "draft"})
        return True

    def _check_business_anchor(self):
        for disclosure in self.filtered("safety_plan_id"):
            if disclosure.safety_plan_id.project_id != disclosure.project_id:
                raise ValidationError(_("关联安全方案必须属于安全交底的项目。请清除原方案或重新选择本项目的安全方案。"))


class ScRiskLibrary(models.Model):
    _name = "sc.risk.library"
    _description = "风险库"
    _order = "name"

    name = fields.Char(string="风险库名称", required=True)
    company_id = fields.Many2one("res.company", string="公司", default=lambda self: self.env.company, index=True)
    library_level = fields.Selection([("group", "集团"), ("company", "公司"), ("project", "项目")], string="风险库层级", default="company", index=True)
    version_no = fields.Char(string="版本号")
    active = fields.Boolean("启用", default=True)
    item_ids = fields.One2many("sc.risk.item", "library_id", string="风险项")


class ScRiskItem(models.Model):
    _name = "sc.risk.item"
    _description = "风险项"
    _order = "library_id, risk_level, id"

    library_id = fields.Many2one("sc.risk.library", string="风险库", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="风险名称", required=True)
    category = fields.Char(string="风险分类", index=True)
    subcategory = fields.Char(string="风险子类", index=True)
    risk_level = fields.Selection([("low", "低"), ("medium", "中"), ("high", "高"), ("critical", "重大")], string="风险等级", default="medium", index=True)
    control_measure = fields.Text(string="管控措施")
    group_attention = fields.Boolean(string="集团重点关注")
    qualification_required = fields.Char(string="所需资质")
    bottom_line = fields.Boolean(string="底线风险")


_HAZARD_TRANSITION = object()


class ScHazardSource(models.Model):
    _name = "sc.hazard.source"
    _description = "危险源"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "valid_to desc, id desc"

    name = fields.Char(string="危险源名称", required=True, tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    risk_item_id = fields.Many2one("sc.risk.item", string="风险项", index=True)
    location = fields.Char(string="位置", index=True)
    coordinate = fields.Char(string="坐标")
    valid_from = fields.Date(string="有效期开始")
    valid_to = fields.Date(string="有效期结束", index=True)
    owner_id = fields.Many2one("res.users", string="责任人", default=lambda self: self.env.user, index=True)
    reporter_id = fields.Many2one("res.users", string="上报人", default=lambda self: self.env.user, index=True)
    control_status = fields.Selection([("uncontrolled", "未管控"), ("controlled", "已管控"), ("expired", "已过期")], string="管控状态", default="uncontrolled", index=True)
    attachment_ids = fields.Many2many("ir.attachment", "sc_hazard_source_attachment_rel", "hazard_id", "attachment_id", string="现场附件")
    state = fields.Selection([("draft", "草稿"), ("reported", "已上报"), ("controlled", "已管控"), ("closed", "已关闭")], default="draft", string="状态", index=True)
    description = fields.Text(string="说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        require_draft_creation(self, vals_list, legacy_identity=("legacy_fact_model", "legacy_fact_id"))
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state != "closed"

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get("sc_hazard_transition") is not _HAZARD_TRANSITION
            and any(record.state != vals["state"] for record in self)
        ):
            raise UserError(_("危险源状态必须通过正式办理动作变更。"))
        business_fields = {
            "name", "project_id", "risk_item_id", "location", "coordinate", "valid_from",
            "valid_to", "owner_id", "reporter_id", "control_status", "attachment_ids",
            "description", "legacy_fact_model", "legacy_fact_id", "legacy_fact_type",
        }
        if business_fields.intersection(vals) and any(not record._sc_can_save_form() for record in self):
            raise UserError(_("单据已结束，不能修改业务内容。"))
        return super().write(vals)

    def _write_lifecycle_state(self, vals):
        return self.with_context(sc_hazard_transition=_HAZARD_TRANSITION).write(vals)

    def action_report(self):
        for hazard in self:
            if hazard.state != "draft":
                raise UserError(_("只有草稿状态的危险源可以上报。"))
            hazard._check_business_anchor(require_period=True)
        self._write_lifecycle_state({"state": "reported"})
        return True

    def action_control(self):
        for hazard in self:
            if hazard.state != "reported":
                raise UserError(_("只有已上报状态的危险源可以标记管控。"))
            hazard._check_business_anchor(require_period=True)
        self._write_lifecycle_state({"state": "controlled", "control_status": "controlled"})
        return True

    def action_close(self):
        for hazard in self:
            if hazard.state != "controlled":
                raise UserError(_("只有已管控状态的危险源可以关闭。"))
        self._write_lifecycle_state({"state": "closed", "control_status": "controlled"})
        return True

    def _check_business_anchor(self, require_period=False):
        for hazard in self:
            if not hazard.location and not hazard.description:
                raise UserError(_("危险源上报前必须维护位置或说明。"))
            if require_period and hazard.valid_from and hazard.valid_to and hazard.valid_from > hazard.valid_to:
                raise UserError(_("危险源有效期开始日期不能晚于结束日期。"))


_SAFETY_ISSUE_STATE_TRANSITION = object()


class ScSafetyIssue(models.Model):
    _name = "sc.safety.issue"
    _description = "安全问题"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "issue_date desc, id desc"

    name = fields.Char(string="问题标题", required=True, tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    hazard_source_id = fields.Many2one("sc.hazard.source", string="关联危险源", index=True)
    issue_date = fields.Date(string="发现日期", default=fields.Date.context_today, index=True)
    source_channel = fields.Selection([("pc", "PC"), ("app", "APP"), ("import", "导入"), ("system", "系统")], string="来源端", default="pc", index=True)
    issue_category = fields.Selection(
        [("check", "安全检查"), ("patrol", "安全巡检"), ("disclosure", "交底问题"), ("photo", "随手拍"), ("emergency", "应急管理")],
        string="问题来源场景",
        default="check",
        index=True,
    )
    location = fields.Char(string="问题位置", index=True)
    coordinate = fields.Char(string="坐标")
    issue_level = fields.Selection([("normal", "一般"), ("important", "重要"), ("critical", "重大")], string="问题等级", default="normal", index=True)
    responsible_party_id = fields.Many2one("res.partner", string="责任单位", index=True)
    owner_id = fields.Many2one("res.users", string="责任人", default=lambda self: self.env.user, index=True)
    rechecker_id = fields.Many2one("res.users", string="复验人", index=True)
    cc_user_ids = fields.Many2many("res.users", "sc_safety_issue_cc_user_rel", "issue_id", "user_id", string="抄送人")
    rectification_deadline = fields.Date(string="整改期限", index=True)
    reminder_before_days = fields.Integer(string="提前提醒天数")
    overdue_notice_sent = fields.Boolean(string="逾期提醒已发送")
    closed_date = fields.Date(string="闭环日期", index=True)
    overdue_days = fields.Integer(string="逾期天数", compute="_compute_overdue_days", store=True)
    is_overdue = fields.Boolean(string="是否逾期", compute="_compute_overdue_days", store=True, index=True)
    description = fields.Text(string="问题描述")
    voice_text = fields.Text(string="语音转文字")
    attachment_ids = fields.Many2many("ir.attachment", "sc_safety_issue_attachment_rel", "issue_id", "attachment_id", string="问题附件")
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "已提交"), ("rectifying", "整改中"), ("rechecking", "待复验"), ("closed", "已闭环"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    rectification_ids = fields.One2many("sc.safety.rectification", "issue_id", string="整改记录")
    has_rectification = fields.Boolean(compute="_compute_has_rectification")
    recheck_ids = fields.One2many("sc.safety.recheck", "issue_id", string="复验记录")
    photo_batch_ids = fields.One2many("sc.site.photo.batch", "safety_issue_id", string="照片批次")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.depends("state", "rectification_deadline", "closed_date")
    def _compute_overdue_days(self):
        today = fields.Date.context_today(self)
        for issue in self:
            end_date = issue.closed_date or today
            if issue.rectification_deadline and issue.state != "cancel" and end_date > issue.rectification_deadline:
                issue.overdue_days = (end_date - issue.rectification_deadline).days
                issue.is_overdue = issue.state != "closed" or bool(issue.closed_date and issue.closed_date > issue.rectification_deadline)
            else:
                issue.overdue_days = 0
                issue.is_overdue = False

    @api.depends("rectification_ids")
    def _compute_has_rectification(self):
        for issue in self:
            issue.has_rectification = bool(issue.rectification_ids)

    @api.model_create_multi
    def create(self, vals_list):
        require_draft_creation(self, vals_list, legacy_identity=("legacy_fact_model", "legacy_fact_id"))
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state not in ("rechecking", "closed", "cancel")

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get("sc_issue_state_transition") is not _SAFETY_ISSUE_STATE_TRANSITION
            and any(issue.state != vals["state"] for issue in self)
        ):
            raise UserError(_("安全问题状态必须通过正式办理动作变更。"))
        business_fields = {
            "name", "project_id", "hazard_source_id", "issue_date", "source_channel",
            "issue_category", "location", "coordinate", "issue_level", "responsible_party_id",
            "owner_id", "rechecker_id", "cc_user_ids", "rectification_deadline",
            "reminder_before_days", "closed_date", "description", "voice_text", "attachment_ids",
            "rectification_ids", "recheck_ids", "photo_batch_ids", "legacy_fact_model",
            "legacy_fact_id", "legacy_fact_type",
        }
        if self.env.context.get("sc_issue_state_transition") is _SAFETY_ISSUE_STATE_TRANSITION:
            business_fields.remove("closed_date")
        if business_fields.intersection(vals) and any(not issue._sc_can_save_form() for issue in self):
            raise UserError(_("待复验、已关闭或已取消的问题不能修改业务内容。"))
        return super().write(vals)

    def _write_issue_state(self, vals):
        return self.with_context(sc_issue_state_transition=_SAFETY_ISSUE_STATE_TRANSITION).write(vals)

    def action_submit(self):
        for issue in self:
            if issue.state != "draft":
                raise UserError(_("只有草稿状态的安全问题可以提交。"))
            issue._check_business_anchor()
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in self}
        self._write_issue_state({"state": "submitted"})
        for issue in self:
            issue._audit_transition("safety_issue_submitted", snapshots[issue.id], issue._snapshot_audit_payload(), "action_submit")
        return True

    def action_start_rectification(self):
        for issue in self:
            if issue.state != "submitted":
                raise UserError(_("只有已提交状态的安全问题可以开始整改。"))
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in self}
        self._write_issue_state({"state": "rectifying"})
        for issue in self:
            issue._audit_transition("safety_rectification_started", snapshots[issue.id], issue._snapshot_audit_payload(), "action_start_rectification")
        return True

    def action_request_recheck(self):
        for issue in self:
            if issue.state != "rectifying":
                raise UserError(_("只有整改中的安全问题可以申请复验。"))
            if not issue.has_rectification:
                raise UserError(_("申请复验前必须登记整改记录。"))
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in self}
        self._write_issue_state({"state": "rechecking"})
        for issue in self:
            issue._audit_transition("safety_recheck_requested", snapshots[issue.id], issue._snapshot_audit_payload(), "action_request_recheck")
        return True

    def action_close(self):
        for issue in self:
            if issue.state != "rechecking":
                raise UserError(_("只有待复验状态的安全问题可以闭环。"))
            if not issue.recheck_ids.filtered(lambda recheck: recheck.result == "passed"):
                raise UserError(_("安全问题闭环前必须有通过的复验记录。"))
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in self}
        self._write_issue_state({"state": "closed", "closed_date": fields.Date.context_today(self)})
        for issue in self:
            issue._audit_transition("safety_issue_closed", snapshots[issue.id], issue._snapshot_audit_payload(), "action_close")
        return True

    def action_cancel(self):
        for issue in self:
            if issue.state not in ("draft", "submitted", "rectifying", "rechecking"):
                raise UserError(_("只有未闭环的安全问题可以取消。"))
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in self}
        self._write_issue_state({"state": "cancel"})
        for issue in self:
            issue._audit_transition("safety_issue_cancelled", snapshots[issue.id], issue._snapshot_audit_payload(), "action_cancel")
        return True

    def _check_business_anchor(self):
        for issue in self:
            if not issue.location and not issue.description:
                raise UserError(_("安全问题提交前必须维护问题位置或问题描述。"))

    def _snapshot_audit_payload(self):
        self.ensure_one()
        return {
            "state": self.state,
            "project_id": self.project_id.id,
            "name": self.name,
            "issue_level": self.issue_level,
            "location": self.location,
            "rectification_count": len(self.rectification_ids),
            "recheck_count": len(self.recheck_ids),
            "closed_date": fields.Date.to_string(self.closed_date) if self.closed_date else False,
        }

    def _audit_transition(self, event_code, before, after, action_name):
        self.ensure_one()
        return self.env["sc.audit.log"].write_event(
            event_code=event_code,
            model=self._name,
            res_id=self.id,
            action=action_name,
            before=before,
            after=after,
            project_id=self.project_id,
            company_id=self.project_id.company_id,
        )


class ScSafetyRectification(models.Model):
    _name = "sc.safety.rectification"
    _description = "安全整改"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "rectification_date desc, id desc"

    issue_id = fields.Many2one("sc.safety.issue", string="安全问题", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="整改标题", related="issue_id.name", store=True)
    project_id = fields.Many2one("project.project", string="项目", related="issue_id.project_id", store=True, index=True)
    issue_level = fields.Selection(related="issue_id.issue_level", string="问题等级", store=True, index=True)
    issue_state = fields.Selection(related="issue_id.state", string="问题状态", store=True, index=True)
    responsible_party_id = fields.Many2one("res.partner", string="责任单位", related="issue_id.responsible_party_id", store=True, index=True)
    rectification_deadline = fields.Date(string="整改期限", related="issue_id.rectification_deadline", store=True, index=True)
    rectification_date = fields.Date(string="整改日期", default=fields.Date.context_today, index=True)
    source_channel = fields.Selection([("pc", "PC"), ("app", "APP"), ("import", "导入")], string="来源端", default="pc", index=True)
    handler_id = fields.Many2one("res.users", string="整改人", default=lambda self: self.env.user, index=True)
    result = fields.Text(string="整改结果", required=True)
    attachment_ids = fields.Many2many("ir.attachment", "sc_safety_rectification_attachment_rel", "rectification_id", "attachment_id", string="整改附件")
    photo_batch_ids = fields.One2many("sc.site.photo.batch", "safety_rectification_id", string="照片批次")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        invalid_issues = records.mapped("issue_id").filtered(lambda issue: issue.state not in ("submitted", "rectifying"))
        if invalid_issues:
            raise UserError(_("只有已提交或整改中的安全问题可以登记整改。"))
        submitted_issues = records.mapped("issue_id").filtered(lambda issue: issue.state == "submitted")
        snapshots = {issue.id: issue._snapshot_audit_payload() for issue in submitted_issues}
        submitted_issues._write_issue_state({"state": "rectifying"})
        for issue in submitted_issues:
            issue._audit_transition(
                "safety_rectification_started",
                snapshots[issue.id],
                issue._snapshot_audit_payload(),
                "safety_rectification_create",
            )
        for record in records:
            issue = record.issue_id
            self.env["sc.audit.log"].write_event(
                event_code="safety_rectification_registered",
                model=record._name,
                res_id=record.id,
                action="create",
                after={"issue_id": issue.id, "issue_state": issue.state, "project_id": issue.project_id.id},
                project_id=issue.project_id,
                company_id=issue.project_id.company_id,
            )
        return records


class ScSafetyRecheck(models.Model):
    _name = "sc.safety.recheck"
    _description = "安全复验"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "recheck_date desc, id desc"

    issue_id = fields.Many2one("sc.safety.issue", string="安全问题", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="复验标题", related="issue_id.name", store=True)
    project_id = fields.Many2one("project.project", string="项目", related="issue_id.project_id", store=True, index=True)
    issue_level = fields.Selection(related="issue_id.issue_level", string="问题等级", store=True, index=True)
    issue_state = fields.Selection(related="issue_id.state", string="问题状态", store=True, index=True)
    responsible_party_id = fields.Many2one("res.partner", string="责任单位", related="issue_id.responsible_party_id", store=True, index=True)
    recheck_date = fields.Date(string="复验日期", default=fields.Date.context_today, index=True)
    source_channel = fields.Selection([("pc", "PC"), ("app", "APP"), ("import", "导入")], string="来源端", default="pc", index=True)
    recheck_user_id = fields.Many2one("res.users", string="复验人", default=lambda self: self.env.user, index=True)
    result = fields.Selection([("passed", "通过"), ("failed", "不通过")], string="复验结果", required=True, index=True)
    comment = fields.Text(string="复验意见")
    attachment_ids = fields.Many2many("ir.attachment", "sc_safety_recheck_attachment_rel", "recheck_id", "attachment_id", string="复验附件")
    photo_batch_ids = fields.One2many("sc.site.photo.batch", "safety_recheck_id", string="照片批次")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            if record.issue_id.state != "rechecking":
                raise UserError(_("只有待复验的安全问题可以登记复验。"))
            before = record.issue_id._snapshot_audit_payload()
            if record.result == "passed":
                record.issue_id._write_issue_state({"state": "closed", "closed_date": fields.Date.context_today(record)})
                event_code = "safety_issue_closed"
            elif record.result == "failed":
                record.issue_id._write_issue_state({"state": "rectifying"})
                event_code = "safety_recheck_failed"
            else:
                event_code = "safety_recheck_registered"
            after = record.issue_id._snapshot_audit_payload()
            self.env["sc.audit.log"].write_event(
                event_code="safety_recheck_registered",
                model=record._name,
                res_id=record.id,
                action="create",
                after={"issue_id": record.issue_id.id, "result": record.result, "issue_state": record.issue_id.state},
                project_id=record.issue_id.project_id,
                company_id=record.issue_id.project_id.company_id,
            )
            record.issue_id._audit_transition(event_code, before, after, "safety_recheck_create")
        return records


_PATROL_TRANSITION = object()


class ScSafetyPatrolTask(models.Model):
    _name = "sc.safety.patrol.task"
    _description = "安全巡检任务"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "planned_date desc, id desc"

    name = fields.Char(string="巡检任务", required=True, tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True)
    planned_date = fields.Date(string="计划巡检日期", index=True)
    patrol_type = fields.Selection([("routine", "常规巡检"), ("third_party", "第三方评估"), ("special", "专项巡检")], string="巡检类型", default="routine", index=True)
    check_standard_id = fields.Many2one("sc.check.standard", string="检查模板", index=True)
    owner_id = fields.Many2one("res.users", string="巡检人", default=lambda self: self.env.user, index=True)
    member_ids = fields.Many2many("res.users", "sc_safety_patrol_member_rel", "task_id", "user_id", string="巡检成员")
    planned_scope = fields.Char(string="巡检范围")
    score = fields.Float(string="得分")
    pass_rate = fields.Float(string="合格率(%)")
    state = fields.Selection([("draft", "草稿"), ("planned", "已计划"), ("done", "已完成"), ("cancel", "已取消")], string="状态", default="draft", index=True)
    note = fields.Text(string="说明")

    @api.model_create_multi
    def create(self, vals_list):
        require_draft_creation(self, vals_list)
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state not in ("done", "cancel")

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get("sc_patrol_transition") is not _PATROL_TRANSITION
            and any(record.state != vals["state"] for record in self)
        ):
            raise UserError(_("巡检任务状态必须通过正式办理动作变更。"))
        business_fields = {
            "name", "project_id", "planned_date", "patrol_type", "check_standard_id", "owner_id",
            "member_ids", "planned_scope", "score", "pass_rate", "note",
        }
        if business_fields.intersection(vals) and any(not record._sc_can_save_form() for record in self):
            raise UserError(_("单据已结束，不能修改业务内容。"))
        return super().write(vals)

    def _write_lifecycle_state(self, vals):
        return self.with_context(sc_patrol_transition=_PATROL_TRANSITION).write(vals)

    def action_plan(self):
        for task in self:
            if task.state != "draft":
                raise UserError(_("只有草稿状态的安全巡检任务可以计划。"))
            if not task.planned_date:
                raise UserError(_("安全巡检任务计划前必须维护计划巡检日期。"))
        self._write_lifecycle_state({"state": "planned"})
        return True

    def action_done(self):
        for task in self:
            if task.state != "planned":
                raise UserError(_("只有已计划状态的安全巡检任务可以完成。"))
            if task.pass_rate < 0 or task.pass_rate > 100:
                raise UserError(_("安全巡检任务合格率必须在 0 到 100 之间。"))
        self._write_lifecycle_state({"state": "done"})
        return True

    def action_cancel(self):
        for task in self:
            if task.state not in ("draft", "planned"):
                raise UserError(_("只有草稿或已计划状态的安全巡检任务可以取消。"))
        self._write_lifecycle_state({"state": "cancel"})
        return True

    def action_reset_draft(self):
        for task in self:
            if task.state != "cancel":
                raise UserError(_("只有已取消状态的安全巡检任务可以重置为草稿。"))
        self._write_lifecycle_state({"state": "draft"})
        return True
