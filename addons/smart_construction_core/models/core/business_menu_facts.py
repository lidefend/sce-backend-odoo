# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_core.core.published_record_navigation import published_form_record_target


class ScBusinessFactMixin(models.AbstractModel):
    _name = "sc.business.fact.mixin"
    _description = "业务事实通用字段"
    _order = "business_date desc, id desc"
    _sc_scope_fact_type_changes = False
    _sc_native_fact_lifecycle = False
    _sc_require_draft_creation = False

    name = fields.Char(string="名称", required=True, default="新建", tracking=True)
    document_no = fields.Char(string="业务编号", copy=False, readonly=True, index=True)
    fact_type = fields.Selection(selection="_selection_fact_type", string="业务类型", required=True, index=True)
    project_id = fields.Many2one("project.project", string="项目", index=True)
    partner_id = fields.Many2one("res.partner", string="往来单位", index=True)
    requester_id = fields.Many2one(
        "res.users",
        string="申请人",
        default=lambda self: self.env.user,
        index=True,
        tracking=True,
    )
    handler_id = fields.Many2one("res.users", string="经办人", index=True, tracking=True)
    department_id = fields.Many2one("hr.department", string="部门", index=True)
    business_date = fields.Date(string="业务日期", default=fields.Date.context_today, index=True)
    planned_date = fields.Date(string="计划日期", index=True)
    due_date = fields.Date(string="截止日期", index=True)
    quantity = fields.Float(string="数量")
    uom_id = fields.Many2one("uom.uom", string="单位")
    unit_price = fields.Monetary(string="单价", currency_field="currency_id")
    amount = fields.Monetary(string="金额", currency_field="currency_id")
    tax_amount = fields.Monetary(string="税额", currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("in_progress", "办理中"),
            ("done", "已完成"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        required=True,
        index=True,
        tracking=True,
    )
    description = fields.Text(string="说明")
    result_note = fields.Text(string="办理结果")
    active = fields.Boolean(string="有效", default=True, index=True)

    def _selection_fact_type(self):
        return []

    def _business_specific_fields(self):
        return []

    def _require_fields(self, field_names):
        missing = []
        for field_name in field_names:
            field = self._fields[field_name]
            if not self[field_name]:
                missing.append(field.string)
        if missing:
            raise ValidationError(_("请补齐以下字段后再办理：%s") % "、".join(missing))

    def _check_submit_requirements(self):
        for record in self:
            record._require_fields(["name", "fact_type"])

    def _check_done_requirements(self):
        self._check_submit_requirements()

    @api.constrains("quantity", "unit_price", "amount", "tax_amount")
    def _check_non_negative_amounts(self):
        for record in self:
            for field_name in ("quantity", "unit_price", "amount", "tax_amount"):
                if record[field_name] < 0:
                    raise ValidationError(_("%s不能为负数。") % record._fields[field_name].string)

    @api.constrains("planned_date", "due_date")
    def _check_plan_due_order(self):
        for record in self:
            if record.planned_date and record.due_date and record.planned_date > record.due_date:
                raise ValidationError(_("计划日期不能晚于截止日期。"))

    @api.model_create_multi
    def create(self, vals_list):
        if self._sc_native_fact_lifecycle or self._sc_require_draft_creation:
            default_state = self.default_get(["state"]).get("state", "draft")
            for vals in vals_list:
                if vals.get("state", default_state) == "draft":
                    continue
                managed_import = (
                    self.env.su and self.env.uid == SUPERUSER_ID
                    and bool(vals.get("legacy_source_table") and vals.get("legacy_source_id"))
                    and {"legacy_source_table", "legacy_source_id"}.issubset(self._fields)
                )
                if not managed_import:
                    raise UserError(_("新建单据必须从草稿开始。"))
        type_labels = dict(self._selection_fact_type())
        for vals in vals_list:
            fact_type = vals.get("fact_type") or self.env.context.get("default_fact_type")
            vals.setdefault("fact_type", fact_type)
            if vals.get("name", "新建") == "新建" and fact_type:
                vals["name"] = type_labels.get(fact_type) or self.env.context.get("default_name") or "新建"
            vals.setdefault("document_no", self._next_document_no(fact_type))
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return not self._sc_native_fact_lifecycle or self.state not in ("done", "cancel")

    def write(self, vals):
        if not self._sc_native_fact_lifecycle or not vals:
            return self._write_business_fact(vals)
        self.check_access_rights("write")
        self.check_access_rule("write")
        target = vals.get("state")
        if "state" in vals:
            self._check_fact_lifecycle_transition(target)
        if vals.keys() - {"state"} and vals.keys() != {"active"} and any(
            not record._sc_can_save_form() for record in self
        ):
            raise UserError(_("已取消或已完成的单据不能修改内容。"))
        if target not in ("in_progress", "done"):
            return self._write_business_fact(vals)
        with self.env.cr.savepoint():
            result = self._write_business_fact(vals)
            if target == "done":
                self._check_done_requirements()
            else:
                self._check_submit_requirements()
        return result

    def _write_business_fact(self, vals):
        if self._sc_scope_fact_type_changes and not self.env.su and "fact_type" in vals:
            reclassified = self.filtered(lambda record: record.fact_type != vals["fact_type"])
            if reclassified:
                # Native write checks the source fact. The destination must
                # also remain within the caller's native record rules.
                with self.env.cr.savepoint():
                    result = super().write(vals)
                    reclassified.check_access_rule("write")
                return result
        return super().write(vals)

    def _check_fact_lifecycle_transition(self, target):
        for current in set(self.mapped("state")):
            if (
                (current == "draft" and target in ("in_progress", "done", "cancel"))
                or (current == "in_progress" and target in ("draft", "done", "cancel"))
                or (current == "cancel" and target == "draft")
            ):
                continue
            raise UserError(_("当前状态不允许此操作。"))

    def _next_document_no(self, fact_type):
        token = (fact_type or self._name).upper().replace(".", "_").replace("-", "_")
        return "%s-%s" % (token[:24], self.env["ir.sequence"].sudo().next_by_code("sc.business.fact") or "NEW")

    def action_submit(self):
        if not self._sc_native_fact_lifecycle:
            self._check_submit_requirements()
        self.write({"state": "in_progress"})
        return True

    def action_confirm(self):
        return self.action_submit()

    def action_done(self):
        if not self._sc_native_fact_lifecycle:
            self._check_done_requirements()
        self.write({"state": "done"})
        return True

    def action_cancel(self):
        self.write({"state": "cancel"})
        return True

    def action_reset_draft(self):
        self.write({"state": "draft"})
        return True


class ScDashboardCockpitFact(models.Model):
    _name = "sc.dashboard.cockpit.fact"
    _description = "驾驶舱业务事实"
    _sc_native_fact_lifecycle = True
    _inherit = ["sc.business.fact.mixin", "mail.thread", "mail.activity.mixin"]

    def _selection_fact_type(self):
        return [("fund_cockpit", "资金驾驶舱"), ("cost_cockpit", "成本驾驶舱")]

    cockpit_scope = fields.Selection(
        [("company", "公司"), ("project", "项目"), ("department", "部门")],
        string="驾驶舱范围",
        default="project",
    )
    metric_period = fields.Selection(
        [("day", "日"), ("week", "周"), ("month", "月"), ("quarter", "季"), ("year", "年")],
        string="统计周期",
        default="month",
    )
    metric_value = fields.Float(string="指标值")
    source_model = fields.Char(string="来源模型")
    source_res_id = fields.Integer(string="来源记录ID")

    _sql_constraints = [
        (
            "dashboard_cockpit_source_unique",
            "unique(fact_type, source_model, source_res_id)",
            "同一来源指标已经进入驾驶舱。",
        ),
    ]

    def _business_specific_fields(self):
        return ["cockpit_scope", "metric_period", "metric_value", "source_model", "source_res_id"]


class ScWorkbenchItem(models.Model):
    _name = "sc.workbench.item"
    _sc_require_draft_creation = True
    _description = "工作台事项"
    _inherit = ["sc.business.fact.mixin", "mail.thread", "mail.activity.mixin"]
    _sc_readonly_navigation_button_methods = {"action_open_source"}

    def _selection_fact_type(self):
        return [("my_todo", "我的待办"), ("my_approval", "我的审批"), ("recent_visit", "最近访问")]

    source_model = fields.Char(string="来源模型")
    source_res_id = fields.Integer(string="来源记录ID")
    source_display = fields.Char("来源单据", compute="_compute_source_display", compute_sudo=False)

    @api.depends_context("uid", "company")
    @api.depends("source_model", "source_res_id")
    def _compute_source_display(self):
        for item in self:
            item.source_display = False
            if not item.source_model or item.source_model not in self.env or not item.source_res_id:
                continue
            try:
                source = self.env[item.source_model].search([("id", "=", item.source_res_id)], limit=1)
                if source:
                    item.source_display = source.display_name
            except AccessError:
                continue

    priority = fields.Selection(
        [("low", "低"), ("normal", "普通"), ("high", "高"), ("urgent", "紧急")],
        string="优先级",
        default="normal",
    )
    todo_deadline = fields.Date(string="待办期限")

    _sql_constraints = [
        (
            "workbench_item_source_unique",
            "unique(fact_type, source_model, source_res_id)",
            "同一来源事项已经进入工作台。",
        ),
    ]

    def _business_specific_fields(self):
        return ["source_model", "source_res_id", "priority", "todo_deadline"]

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state not in ("done", "cancel")

    def _completed_items(self):
        return self.filtered(lambda item: item.state == "done")

    def check_access_rule(self, operation):
        super().check_access_rule(operation)
        if operation == "write" and self._completed_items():
            raise AccessError(_("已完成的工作台事项不能修改。"))

    def _filter_access_rules(self, operation):
        records = super()._filter_access_rules(operation)
        return records - records._completed_items() if operation == "write" else records

    def write(self, vals):
        if vals:
            self.check_access_rights("write")
            self.check_access_rule("write")
        if "state" in vals:
            self._check_fact_lifecycle_transition(vals["state"])
        if vals.keys() - {"state"} and any(not item._sc_can_save_form() for item in self):
            raise UserError(_("已取消的工作台事项须重置为草稿后才能修改内容。"))
        return super().write(vals)

    def action_open_source(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        if not self.source_model or self.source_res_id <= 0 or self.source_model not in self.env:
            raise UserError(_("待办事项没有可打开的来源单据。"))
        source = self.env[self.source_model].search([("id", "=", self.source_res_id)], limit=1)
        if not source:
            raise UserError(_("来源单据不可读取。"))
        target = published_form_record_target(source)
        if not target:
            raise AccessError(_("当前角色没有可以打开来源单据的发布入口。"))
        return {
            "type": "ir.actions.act_window",
            "name": _("来源单据"),
            "res_model": source._name,
            "res_id": source.id,
            "view_mode": "form",
            "target": "current",
            "entry_target": target,
        }
