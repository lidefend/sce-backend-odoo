# -*- coding: utf-8 -*-
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ConstructionWbsPlan(models.Model):
    _name = "construction.wbs.plan"
    _description = "项目执行计划"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "project_id, id desc"

    name = fields.Char("计划名称", required=True, tracking=True)
    version_code = fields.Char("内部计划编号", required=True, default="V1.0", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, ondelete="cascade", tracking=True)
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    state = fields.Selection(
        [("draft", "编制中"), ("validated", "检查通过"), ("published", "正在执行"), ("adjusting", "调整中"), ("archived", "历史安排")],
        string="执行状态", required=True, default="draft", tracking=True, index=True,
    )
    validation_state = fields.Selection(
        [("pending", "待检查"), ("passed", "通过"), ("failed", "未通过")],
        string="检查结果", required=True, default="pending", tracking=True,
    )
    validation_message = fields.Text("检查说明", readonly=True)
    validated_by_id = fields.Many2one("res.users", string="检查人", readonly=True)
    validated_at = fields.Datetime("检查时间", readonly=True)
    published_by_id = fields.Many2one("res.users", string="启用人", readonly=True)
    published_at = fields.Datetime("生效时间", readonly=True)
    source_plan_id = fields.Many2one("construction.wbs.plan", string="调整来源", readonly=True, ondelete="restrict")
    node_ids = fields.One2many("construction.work.breakdown", "plan_id", string="工作项")
    node_count = fields.Integer("工作项数", compute="_compute_node_count")
    status_message = fields.Char("计划状态说明", compute="_compute_status_message")
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ("project_version_unique", "unique(project_id, version_code)", "同一项目的执行计划内部编号不能重复。"),
    ]

    @api.depends("node_ids")
    def _compute_node_count(self):
        for rec in self:
            rec.node_count = len(rec.node_ids)

    @api.depends("state", "source_plan_id")
    def _compute_status_message(self):
        for rec in self:
            if rec.state == "draft":
                rec.status_message = "尚未启用执行计划，可继续编制。"
            elif rec.state == "adjusting":
                rec.status_message = "本次调整尚未生效，项目仍按原计划执行。"
            elif rec.state == "validated":
                rec.status_message = (
                    "本次调整已通过检查，尚未生效。"
                    if rec.source_plan_id
                    else "执行计划已通过检查，尚未启用。"
                )
            elif rec.state == "published":
                rec.status_message = "项目正在按当前执行计划执行。"
            else:
                rec.status_message = "这是历史执行安排。"

    @api.model
    def _ensure_initial_plan(self, project):
        plan = self.search([("project_id", "=", project.id)], order="id desc", limit=1)
        if plan:
            return plan
        return self.create({
            "name": f"{project.display_name}执行计划",
            "version_code": "V1.0",
            "project_id": project.id,
        })

    def _validation_errors(self):
        self.ensure_one()
        errors = []
        if not self.node_ids:
            errors.append("至少需要一个工作项")
        codes = [
            str(code).strip()
            for code in self.node_ids.mapped("code")
            if str(code or "").strip()
        ]
        duplicates = sorted({code for code in codes if codes.count(code) > 1})
        if duplicates:
            errors.append("存在重复的工作项编号：" + "、".join(duplicates))
        for node in self.node_ids.filtered(lambda item: not item.level_type):
            name = node.name or node.code or "未命名工作项"
            errors.append(f"{name}尚未选择工作类别")
        if self.node_ids.filtered(lambda node: node.parent_id and node.parent_id.plan_id != self):
            errors.append("存在跨执行计划的上级关系")
        return errors

    def action_validate_plan(self):
        all_passed = True
        for rec in self:
            if rec.state not in {"draft", "adjusting", "validated"}:
                raise UserError("只有编制中、调整中或待启用的执行计划可以检查。")
            errors = rec._validation_errors()
            rec.write({
                "validation_state": "failed" if errors else "passed",
                "validation_message": "；".join(errors) if errors else "检查通过，可以启用。",
                "validated_by_id": self.env.user.id,
                "validated_at": fields.Datetime.now(),
                "state": (
                    ("adjusting" if rec.source_plan_id else "draft")
                    if errors
                    else "validated"
                ),
            })
            if errors:
                all_passed = False
        return all_passed

    def action_publish_plan(self):
        for rec in self:
            if rec.state != "validated" or rec.validation_state != "passed":
                raise UserError("执行计划必须先通过检查。")
            previous = self.search([("project_id", "=", rec.project_id.id), ("state", "=", "published"), ("id", "!=", rec.id)])
            previous.write({"state": "archived", "active": False})
            rec.write({"state": "published", "published_by_id": self.env.user.id, "published_at": fields.Datetime.now(), "active": True})
        return True

    def _next_revision_code(self):
        self.ensure_one()
        match = re.fullmatch(r"V(\d+)\.(\d+)", self.version_code or "")
        return f"V{match.group(1)}.{int(match.group(2)) + 1}" if match else f"{self.version_code or 'V1.0'}.1"

    def action_start_adjustment(self):
        self.ensure_one()
        if self.state != "published":
            raise UserError("只有正在执行的计划可以调整。")
        revision = self.create({
            "name": self.name,
            "version_code": self._next_revision_code(),
            "project_id": self.project_id.id,
            "state": "adjusting",
            "validation_state": "pending",
            "source_plan_id": self.id,
        })
        mapping = {}
        for node in self.node_ids.sorted(lambda row: (row.level, row.sequence, row.id)):
            clone = node.copy({
                "plan_id": revision.id,
                "parent_id": mapping.get(node.parent_id.id, False),
                "source_key": False,
                "boq_version_id": False,
            })
            mapping[node.id] = clone.id
        return revision._form_action()

    def action_archive_plan(self):
        self.write({"state": "archived", "active": False})
        return True

    def _governance_contract(self):
        self.ensure_one()
        updated_by = self.write_uid.display_name or "-"
        updated_at = fields.Datetime.to_string(self.write_date) if self.write_date else "-"
        effective_at = (
            fields.Datetime.to_string(self.published_at)
            if self.published_at
            else "尚未生效"
        )
        return {
            "facts": [
                {"key": "state", "label": "执行状态", "value": dict(self._fields["state"].selection).get(self.state, self.state)},
                {"key": "validation", "label": "检查结果", "value": dict(self._fields["validation_state"].selection).get(self.validation_state, self.validation_state)},
                {"key": "effective", "label": "生效时间", "value": effective_at},
                {"key": "updated", "label": "最近更新", "value": f"{updated_by} / {updated_at}"},
            ]
        }

    def action_open_structure(self):
        self.ensure_one()
        action = self.project_id.action_open_wbs_planning()
        context = dict(action.get("context") or {})
        context.update({
            "default_project_id": self.project_id.id,
            "default_plan_id": self.id,
        })
        action.update({
            "name": f"项目执行计划 · {self.name}",
            "domain": [("plan_id", "=", self.id)],
            "context": context,
        })
        return action

    def _form_action(self):
        self.ensure_one()
        title = {
            "draft": "继续编制",
            "adjusting": "继续调整",
            "published": "当前执行计划",
            "archived": "调整记录",
        }.get(self.state, "项目执行计划")
        return {
            "type": "ir.actions.act_window", "name": title,
            "res_model": self._name, "res_id": self.id, "view_mode": "form", "target": "current",
        }

    def unlink(self):
        if self.filtered(lambda rec: rec.state == "published"):
            raise UserError("正在执行的计划不可删除。")
        return super().unlink()
