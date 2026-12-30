# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from ..support.role_scope import check_role_scope_after_write

from ..support.state_guard import raise_guard, require_draft_creation


_PROGRESS_TRANSITION = object()


class ProjectProgressEntry(models.Model):
    _name = "project.progress.entry"
    _description = "项目进度计量记录"
    _inherit = ["sc.role.scoped.fields.mixin", "mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "已提交"),
        ],
        string="状态",
        default="draft",
        readonly=True,
        required=True,
        index=True,
        tracking=True,
    )

    project_id = fields.Many2one(
        "project.project",
        string="项目",
        required=True,
        index=True,
    )
    wbs_id = fields.Many2one(
        "construction.work.breakdown",
        string="工程结构",
        required=True,
        index=True,
    )

    date = fields.Date("计量日期", default=fields.Date.context_today, index=True)

    qty_done = fields.Float("本期完成工程量")
    qty_cum = fields.Float("累计完成工程量", help="可通过定时任务自动更新")

    progress_rate = fields.Float("累计完成比例(%)")
    note = fields.Char("备注")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "project_progress_entry_attachment_rel",
        "progress_entry_id",
        "attachment_id",
        string="附件",
    )

    @api.constrains("project_id", "wbs_id")
    def _check_wbs_project(self):
        for rec in self:
            if rec.wbs_id and rec.wbs_id.project_id != rec.project_id:
                raise ValidationError(_("进度计量的工程结构必须属于当前项目。"))

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state == "draft"

    def _ensure_manager_role(self):
        if not self.env.user.has_group("smart_construction_core.group_sc_cap_project_manager"):
            raise_guard(
                "PROGRESS_GUARD_ROLE_REQUIRED",
                "Progress Entry",
                "Revert",
                reasons=["manager role required"],
            )

    def _ensure_immutable(self, operation_label="Write"):
        for rec in self:
            if rec.state == "submitted" and self.env.context.get("sc_progress_transition") is not _PROGRESS_TRANSITION:
                raise_guard(
                    "PROGRESS_GUARD_IMMUTABLE",
                    rec.display_name or "Progress Entry",
                    operation_label,
                    reasons=["submitted record is immutable"],
                )

    def _ensure_no_direct_state_write(self, vals):
        if "state" in vals and self.env.context.get("sc_progress_transition") is not _PROGRESS_TRANSITION:
            raise_guard(
                "PROGRESS_GUARD_DIRECT_STATE_WRITE",
                "Progress Entry",
                "Write",
                reasons=["state change must use transition methods"],
            )

    def _audit_transition(self, event_code, action, before_state, after_state, reason=None, require_reason=False):
        Audit = self.env["sc.audit.log"]
        for rec in self:
            Audit.write_event(
                event_code=event_code,
                model=rec._name,
                res_id=rec.id,
                action=action,
                before={
                    "state": before_state,
                    "progress_rate": rec.progress_rate,
                    "qty_done": rec.qty_done,
                    "qty_cum": rec.qty_cum,
                },
                after={
                    "state": after_state,
                    "progress_rate": rec.progress_rate,
                    "qty_done": rec.qty_done,
                    "qty_cum": rec.qty_cum,
                },
                reason=reason,
                require_reason=require_reason,
                project_id=rec.project_id.id if rec.project_id else False,
                company_id=rec.project_id.company_id.id if rec.project_id else False,
            )

    @api.model_create_multi
    def create(self, vals_list):
        require_draft_creation(self, vals_list)
        for vals in vals_list:
            self._ensure_no_direct_state_write(vals)
        project_ids = {vals.get("project_id") for vals in vals_list if vals.get("project_id")}
        if project_ids:
            projects = self.env["project.project"].browse(project_ids)
            projects._ensure_operation_allowed(
                operation_label="新增进度计量",
                blocked_states=("paused", "closed", "closing"),
            )
        return super().create(vals_list)

    @check_role_scope_after_write("project_id")
    def write(self, vals):
        self._ensure_no_direct_state_write(vals)
        self._ensure_immutable("Write")
        return super().write(vals)

    def unlink(self):
        self._ensure_immutable("Delete")
        return super().unlink()

    def action_submit_progress(self):
        for rec in self:
            if rec.state != "draft":
                raise_guard(
                    "PROGRESS_GUARD_INVALID_TRANSITION",
                    rec.display_name or "Progress Entry",
                    "Submit",
                    reasons=["only draft record can be submitted"],
                )
            if rec.project_id:
                rec.project_id._ensure_operation_allowed(
                    operation_label="提交进度计量",
                    blocked_states=("paused", "closed", "closing"),
                )
            rec._ensure_business_anchor()
            rec._ensure_immutable("Submit")
            before_state = rec.state
            rec.with_context(sc_progress_transition=_PROGRESS_TRANSITION).write(
                {"state": "submitted"}
            )
            rec._audit_transition("progress_submitted", "action_submit_progress", before_state, "submitted")
        return True

    def action_revert_progress(self, reason=None):
        self._ensure_manager_role()
        for rec in self:
            if rec.state != "submitted":
                raise_guard(
                    "PROGRESS_GUARD_INVALID_TRANSITION",
                    rec.display_name or "Progress Entry",
                    "Revert",
                    reasons=["only submitted record can be reverted"],
                )
            before_state = rec.state
            rec.with_context(sc_progress_transition=_PROGRESS_TRANSITION).write(
                {"state": "draft"}
            )
            rec._audit_transition(
                "progress_reverted",
                "action_revert_progress",
                before_state,
                "draft",
                reason=reason,
                require_reason=True,
            )
        return True

    def _ensure_business_anchor(self):
        for rec in self:
            if rec.qty_done <= 0 and rec.qty_cum <= 0:
                raise_guard(
                    "PROGRESS_GUARD_MISSING_QUANTITY",
                    rec.display_name or "Progress Entry",
                    "Submit",
                    reasons=["qty_done or qty_cum must be positive"],
                )
            if rec.progress_rate < 0 or rec.progress_rate > 100:
                raise_guard(
                    "PROGRESS_GUARD_INVALID_RATE",
                    rec.display_name or "Progress Entry",
                    "Submit",
                    reasons=["progress_rate must be between 0 and 100"],
                )
