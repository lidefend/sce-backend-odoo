# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class ScDocumentAdminDocument(models.Model):
    _name = "sc.document.admin.document"
    _description = "资料证照办理单"
    _inherit = ["sc.business.fact.mixin", "mail.thread", "mail.activity.mixin", "sc.delete.guard.mixin"]
    _order = "business_date desc, id desc"
    _check_company_auto = True
    _sc_scope_fact_type_changes = True
    _sc_require_draft_creation = True

    company_id = fields.Many2one(
        "res.company", string="所属公司", readonly=True, index=True, ondelete="restrict",
        default=lambda self: self.env.company,
    )
    project_id = fields.Many2one(check_company=True)
    department_id = fields.Many2one(check_company=True)

    @api.model_create_multi
    def create(self, vals_list):
        default_project_id = self.default_get(["project_id"]).get("project_id")
        for values in vals_list:
            project_id = values.get("project_id", default_project_id)
            declared_company = values.get("company_id", self.env.context.get("default_company_id"))
            company_id = declared_company or self.env.company.id
            if project_id:
                project = self.env["project.project"].browse(project_id)
                project.check_access_rights("read")
                project.check_access_rule("read")
                if not project.exists() or not project.company_id:
                    raise ValidationError(_("资料关联的项目必须具有明确公司归属。"))
                company_id = project.company_id.id
                if declared_company and declared_company != company_id:
                    raise ValidationError(_("资料公司必须与项目公司一致。"))
            if not self.env.su and company_id not in self.env.companies.ids:
                raise AccessError(_("无权在该公司建立资料。"))
            values["company_id"] = company_id
            if "currency_id" not in values:
                values["currency_id"] = self.env["res.company"].browse(company_id).currency_id.id
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state not in ("done", "cancel")

    def write(self, vals):
        if vals:
            self.check_access_rights("write")
            self.check_access_rule("write")
        if self.filtered(lambda record: not record.company_id):
            raise ValidationError(_("资料公司归属未核实，禁止继续办理。"))
        if "company_id" in vals and any(record.company_id.id != vals["company_id"] for record in self):
            raise ValidationError(_("资料公司归属不能直接修改。"))
        if "state" in vals:
            self._check_fact_lifecycle_transition(vals["state"])
        if vals.keys() - {"state"} and vals.keys() != {"active"} and any(
            not record._sc_can_save_form() for record in self
        ):
            raise UserError(_("已取消或已完成的资料证照办理单不能修改内容。"))
        target_state = vals.get("state")
        if target_state not in ("in_progress", "done"):
            return super().write(vals)

        # Check the values written together with the state and roll back both on failure.
        with self.env.cr.savepoint():
            result = super().write(vals)
            if target_state == "done":
                self._check_done_requirements()
            else:
                self._check_submit_requirements()
        return result

    def action_submit(self):
        return self.write({"state": "in_progress"})

    def action_done(self):
        return self.write({"state": "done"})

    @api.constrains("project_id", "company_id")
    def _check_document_project_company(self):
        if self.filtered(lambda record: record.project_id and record.project_id.company_id != record.company_id):
            raise ValidationError(_("资料公司必须与项目公司一致。"))

    def _selection_fact_type(self):
        return [
            ("company_document_archive", "公司资料存档"),
            ("certificate_registration", "证照登记"),
            ("document_borrow", "借阅申请"),
            ("policy_document", "制度文件"),
        ]

    certificate_name = fields.Char(string="证照名称", index=True, tracking=True)
    certificate_no = fields.Char(string="证照编号", index=True, tracking=True)
    holder_name = fields.Char(string="持有人/所属单位", index=True)
    issue_authority = fields.Char(string="发证机构")
    issue_date = fields.Date(string="发证日期")
    valid_until = fields.Date(string="有效期至", index=True)
    document_title = fields.Char(string="资料名称", index=True, tracking=True)
    policy_category = fields.Selection(
        [
            ("management_policy", "管理制度"),
            ("operating_procedure", "操作规程"),
            ("work_standard", "工作标准"),
            ("notice_decision", "通知决定"),
            ("other", "其他"),
        ],
        string="制度类别",
        index=True,
        tracking=True,
    )
    policy_version = fields.Char(string="版本号", index=True, tracking=True)
    issuing_department = fields.Char(string="发布部门", index=True)
    policy_issue_date = fields.Date(string="发布日期", index=True)
    policy_effective_date = fields.Date(string="生效日期", index=True)
    policy_expiry_date = fields.Date(string="失效日期", index=True)
    confidentiality_level = fields.Selection(
        [("internal", "内部"), ("restricted", "受限"), ("public", "公开")],
        string="密级",
        default="internal",
        index=True,
    )
    borrow_user_id = fields.Many2one("res.users", string="借阅人", default=lambda self: self.env.user, index=True)
    borrow_project_name = fields.Char(string="借阅项目名称", index=True)
    borrow_department_name = fields.Char(string="借阅部门或项目部名称", index=True)
    borrower_name = fields.Char(string="借阅人姓名", index=True)
    borrower_contact = fields.Char(string="联系方式")
    borrow_form = fields.Char(string="借阅形式")
    borrow_date = fields.Date(string="借阅日期", default=fields.Date.context_today, index=True)
    application_date = fields.Date(string="申请日期", index=True)
    responsible_person = fields.Char(string="负责人", index=True)
    return_request_date = fields.Date(string="归还申请日期", index=True)
    return_apply_time = fields.Datetime(string="申请归还时间", index=True)
    returned_flag = fields.Char(string="是否归还", index=True)
    return_confirm_time = fields.Datetime(string="确认归还时间", index=True)
    expected_return_date = fields.Date(string="预计归还日期", index=True)
    actual_return_date = fields.Date(string="实际归还日期", index=True)
    modifier_name = fields.Char(string="修改人", index=True)
    modified_at = fields.Datetime(string="修改日期", index=True)
    modify_note = fields.Text(string="修改备注")
    reviewer_name = fields.Char(string="审定人", index=True)
    review_time = fields.Datetime(string="审定时间", index=True)
    review_opinion = fields.Text(string="审定意见")
    legacy_document_no = fields.Char(string="历史单号", index=True, readonly=True)
    legacy_document_state = fields.Char(string="历史状态", index=True, readonly=True)
    legacy_source_table = fields.Char(string="历史来源表", index=True, readonly=True)
    legacy_source_id = fields.Char(string="历史来源ID", index=True, readonly=True)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_document_admin_document_attachment_rel",
        "document_id",
        "attachment_id",
        string="附件",
    )
    document_admin_status_display = fields.Char(string="单据状态", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_project_name = fields.Char(string="项目名称", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_type_display = fields.Char(string="资料类型", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_description_display = fields.Char(string="资料说明", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_note_display = fields.Char(string="备注", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_source_created_by = fields.Char(string="录入人", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)
    document_admin_source_created_at = fields.Char(string="录入时间", compute="_compute_document_admin_formal_visible_fields", store=True, readonly=True)

    _sql_constraints = [
        (
            "document_admin_legacy_source_unique",
            "unique(legacy_source_table, legacy_source_id)",
            "同一历史资料证照单据只能投影一次。",
        ),
    ]

    def _business_specific_fields(self):
        return [
            "document_title",
            "policy_category",
            "policy_version",
            "issuing_department",
            "policy_issue_date",
            "policy_effective_date",
            "policy_expiry_date",
            "confidentiality_level",
            "certificate_name",
            "certificate_no",
            "holder_name",
            "issue_authority",
            "issue_date",
            "valid_until",
            "borrow_user_id",
            "borrow_project_name",
            "borrow_department_name",
            "borrower_name",
            "borrower_contact",
            "borrow_form",
            "borrow_date",
            "application_date",
            "responsible_person",
            "return_request_date",
            "return_apply_time",
            "returned_flag",
            "return_confirm_time",
            "expected_return_date",
            "actual_return_date",
            "modifier_name",
            "modified_at",
            "modify_note",
            "reviewer_name",
            "review_time",
            "review_opinion",
            "legacy_document_no",
            "legacy_document_state",
            "legacy_source_table",
            "legacy_source_id",
        ]

    @staticmethod
    def _document_admin_state_label(value):
        return {
            "-1": "已作废",
            "0": "未审核",
            "1": "审批中",
            "2": "审核通过",
            "draft": "草稿",
            "in_progress": "办理中",
            "done": "已完成",
            "cancel": "已取消",
        }.get(str(value or ""), str(value or ""))

    def _document_admin_visible_value(self, suffix):
        return False

    @api.depends(
        "legacy_document_state",
        "state",
        "project_id",
        "fact_type",
        "description",
        "result_note",
        "document_title",
        "certificate_name",
        "source_created_by",
        "source_created_at",
        "create_uid",
        "create_date",
    )
    def _compute_document_admin_formal_visible_fields(self):
        fact_type_labels = dict(self._selection_fact_type())
        for record in self:
            status_value = record.state
            record.document_admin_status_display = record._document_admin_state_label(status_value)
            record.document_admin_project_name = (
                record._document_admin_visible_value("project_name") or record.project_id.display_name or ""
            )
            record.document_admin_type_display = (
                record._document_admin_visible_value("document_type") or fact_type_labels.get(record.fact_type, "") or ""
            )
            record.document_admin_description_display = (
                record._document_admin_visible_value("description")
                or record.description
                or record.document_title
                or record.certificate_name
                or ""
            )
            record.document_admin_note_display = (
                record._document_admin_visible_value("note") or record.result_note or ""
            )
            record.document_admin_source_created_by = (
                record._document_admin_visible_value("creator_name")
                or record.source_created_by
                or record.create_uid.name
                or ""
            )
            source_created_at = (
                record._document_admin_visible_value("created_time")
                or record.source_created_at
                or record.create_date
            )
            record.document_admin_source_created_at = (
                fields.Datetime.to_string(source_created_at) if source_created_at else ""
            )

    def _check_submit_requirements(self):
        super()._check_submit_requirements()
        for record in self:
            if record.fact_type == "company_document_archive":
                record._require_fields(["document_title", "requester_id", "business_date"])
            elif record.fact_type == "certificate_registration":
                record._require_fields(["certificate_name", "certificate_no", "holder_name"])
                if record.issue_date and record.valid_until and record.issue_date > record.valid_until:
                    raise ValidationError(_("发证日期不能晚于有效期。"))
            elif record.fact_type == "document_borrow":
                record._require_fields(["document_title", "borrow_user_id", "borrow_date", "expected_return_date"])
                if record.borrow_date and record.expected_return_date and record.borrow_date > record.expected_return_date:
                    raise ValidationError(_("借阅日期不能晚于预计归还日期。"))
            elif record.fact_type == "policy_document":
                if (
                    record.policy_effective_date
                    and record.policy_expiry_date
                    and record.policy_effective_date > record.policy_expiry_date
                ):
                    raise ValidationError(_("制度生效日期不能晚于失效日期。"))

    def unlink(self):
        locked = self.filtered(lambda rec: rec.state not in ("draft", "cancel"))
        if locked:
            raise UserError("仅草稿或已取消的资料证照办理单允许删除。")
        self._sc_raise_delete_blockers(action_label="删除资料证照办理单")
        return super().unlink()
