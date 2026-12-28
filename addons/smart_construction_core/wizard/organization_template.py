import csv
import hashlib
import json
from collections import Counter, defaultdict

from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import file_open


_ADMIN_GROUP = "smart_construction_core.group_sc_cap_business_config_admin"


def _template_rows():
    module = "smart_construction_core/"

    def read(filename):
        with file_open(module + filename, "r") as source:
            return list(csv.DictReader(source))

    departments = {row["department_code"]: row["name"] for row in read("wizard/reference/sc_department_reference_template.csv")}
    jobs = {row["sc_job_code"]: row for row in read("data/import_templates/sc_job_reference_template.csv")}
    mapping = {row["job_code"]: row["department_code"] for row in read("wizard/reference/sc_department_job_reference_map.csv")}
    if set(mapping) != set(jobs) or set(mapping.values()) != set(departments):
        raise ValidationError(_("标准组织模板的岗位归属不完整。"))
    return departments, jobs, mapping


def _template_digest(template):
    content = json.dumps(template, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _template_line_values(template):
    departments, jobs, mapping = template
    return {
        **{
            code: {"label": label, "department_label": label, "kind": "department"}
            for code, label in departments.items()
        },
        **{
            code: {
                "label": job["name"], "department_label": departments[mapping[code]], "kind": "job",
                "responsibility": job["sc_responsibility"], "qualification": job["sc_qualification"],
            }
            for code, job in jobs.items()
        },
    }


class OrganizationTemplateDepartment(models.Model):
    _name = "sc.organization.template.department"
    _description = "标准组织模板的部门匹配"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")
    template_code = fields.Char(required=True)
    department_id = fields.Many2one("hr.department", required=True, check_company=True, ondelete="cascade")

    _sql_constraints = [
        ("company_code_unique", "unique(company_id, template_code)", "本公司已匹配此标准部门，请重新预览。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        departments, _jobs, _mapping = _template_rows()
        for values in vals_list:
            department = self.env["hr.department"].browse(values.get("department_id"))
            department.check_access_rights("read")
            department.check_access_rule("read")
            if (
                values.get("company_id") != self.env.company.id
                or department.company_id != self.env.company
                or values.get("template_code") not in departments
            ):
                raise ValidationError(_("只能匹配当前公司的标准部门。"))
        return super().create(vals_list)


class OrganizationTemplateWizard(models.TransientModel):
    _name = "sc.organization.template.wizard"
    _description = "采用标准组织模板"

    company_id = fields.Many2one("res.company", required=True, readonly=True)
    departments_only = fields.Boolean(string="只采用部门")
    line_ids = fields.One2many("sc.organization.template.line", "wizard_id", string="部门及岗位")
    state = fields.Selection(
        [("select", "选择"), ("preview", "核对"), ("done", "已完成")], required=True, readonly=True,
    )
    create_count = fields.Integer(string="新增", readonly=True)
    reuse_count = fields.Integer(string="复用", readonly=True)
    conflict_count = fields.Integer(string="冲突", readonly=True)
    skip_count = fields.Integer(string="跳过", readonly=True)
    preview = fields.Json(copy=False)
    template_digest = fields.Char(readonly=True, copy=False)

    @api.model
    def default_get(self, field_names):
        values = super().default_get(field_names)
        values.update(company_id=self.env.company.id, state="select")
        if "line_ids" in field_names:
            values["line_ids"] = [
                Command.create(dict(row, code=code, selected=True))
                for code, row in _template_line_values(_template_rows()).items()
            ]
        return values

    @api.model_create_multi
    def create(self, vals_list):
        digest = _template_digest(_template_rows())
        for values in vals_list:
            values.update(company_id=self.env.company.id, state="select", preview=False, template_digest=digest,
                          create_count=0, reuse_count=0, conflict_count=0, skip_count=0)
        return super().create(vals_list)

    def write(self, values):
        if set(values) - {"departments_only", "line_ids"}:
            raise AccessError(_("只能调整模板选择及部门匹配。"))
        if any(wizard.state == "done" for wizard in self):
            raise UserError(_("此批次已完成。"))
        return super().write(values)

    def _check_adoption_access(self):
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")
        if not self.env.user.has_group(_ADMIN_GROUP) or self.company_id != self.env.company:
            raise AccessError(_("只有当前公司的业务配置管理员可以采用标准组织模板。"))
        for model in ("hr.department", "hr.job"):
            self.env[model].check_access_rights("read")
            self.env[model].check_access_rights("create")

    def _reload_action(self):
        return {
            "type": "ir.actions.act_window",
            "name": self._description,
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("smart_construction_core.view_sc_organization_template_wizard").id, "form")],
            "target": "new",
        }

    def _department_decision(self, line, candidates, bound, needed):
        if not needed:
            return {"status": "skip"}
        if bound and bound.company_id != self.company_id:
            return {"status": "conflict", "reason": _("已匹配的部门已不属于当前公司。")}
        chosen = line.department_id
        if chosen:
            chosen.check_access_rights("read")
            chosen.check_access_rule("read")
            if chosen.company_id != self.company_id or (bound and chosen != bound):
                return {"status": "conflict", "reason": _("请使用当前公司已匹配的部门。")}
        elif not bound and len(candidates) > 1:
            return {"status": "conflict", "reason": _("存在多个同名部门，请明确选择。")}
        department = chosen or bound or candidates
        if department and not department.active and not line.allow_inactive:
            return {"status": "conflict", "reason": _("部门已停用，请确认保留停用状态后复用。")}
        if department:
            return {"status": "reuse", "id": department.id, "name": department.name,
                    "active": department.active, "bound": bool(bound)}
        if not line.selected:
            return {"status": "conflict", "reason": _("所选岗位需要对应部门，请选择采用或匹配已有部门。")}
        return {"status": "create"}

    def _job_decision(self, line, job, by_name, department):
        if not line.selected or self.departments_only:
            return {"status": "skip"}
        if job:
            if not job.active and not line.allow_inactive:
                return {"status": "conflict", "reason": _("编码对应岗位已停用，请确认保留停用状态后复用。")}
            return {"status": "reuse", "id": job.id, "name": job.name, "active": job.active,
                    "department_id": job.department_id.id or False, "department_name": job.department_id.name or ""}
        if by_name:
            return {"status": "conflict", "reason": _("已有同名不同编码岗位，请取消采用该项或先维护企业岗位。")}
        if department["status"] not in ("create", "reuse"):
            return {"status": "conflict", "reason": _("请先解决岗位的部门归属。")}
        return {"status": "create"}

    def _current_template(self):
        template = _template_rows()
        if self.template_digest != _template_digest(template):
            raise UserError(_("模板内容已变化，请重新打开采用向导。"))
        return template

    def _plan(self, template):
        self.ensure_one()
        departments, jobs, mapping = template
        expected_lines = _template_line_values(template)
        lines = {line.code: line for line in self.line_ids}
        if len(lines) != len(self.line_ids) or set(lines) != set(expected_lines):
            raise UserError(_("模板项目不完整，请重新打开采用向导。"))
        if any(
            (lines[code][field] or "") != (value or "")
            for code, row in expected_lines.items()
            for field, value in row.items()
        ):
            raise UserError(_("模板项目与当前内容不一致，请重新打开采用向导。"))
        company = [("company_id", "=", self.company_id.id)]
        department_model = self.env["hr.department"].with_context(active_test=False)
        job_model = self.env["hr.job"].with_context(active_test=False)
        department_matches = defaultdict(lambda: department_model)
        for department in department_model.search(company + [("name", "in", list(departments.values()))]):
            department_matches[department.name] |= department
        links = self.env["sc.organization.template.department"].search(company)
        bound = {link.template_code: link.department_id for link in links}
        job_matches = job_model.search(company + ["|",
            ("sc_job_code", "in", list(jobs)), ("name", "in", [job["name"] for job in jobs.values()]),
        ])
        jobs_by_code = {job.sc_job_code: job for job in job_matches}
        job_names = set(job_matches.mapped("name"))
        needed = {
            mapping[code] for code in jobs
            if lines[code].selected and not self.departments_only and code not in jobs_by_code
        }
        plan = {}
        for code, name in departments.items():
            line = lines[code]
            plan[code] = self._department_decision(
                line, department_matches[name], bound.get(code), line.selected or code in needed,
            )
        for code, job in jobs.items():
            plan[code] = self._job_decision(lines[code], jobs_by_code.get(code), job["name"] in job_names, plan[mapping[code]])
        return plan

    def _record_plan(self, plan, state):
        counts = Counter(entry["status"] for entry in plan.values())
        super().write({
            "state": state, "preview": plan, "create_count": counts["create"],
            "reuse_count": counts["reuse"], "conflict_count": counts["conflict"], "skip_count": counts["skip"],
        })
        labels = {"create": _("新增"), "reuse": _("复用"), "conflict": _("冲突"), "skip": _("跳过")}
        for line in self.line_ids:
            entry = plan[line.code]
            label = labels[entry["status"]]
            if state == "done" and entry["status"] == "create":
                label = _("已新增")
            if entry.get("name"):
                label = "%s · %s" % (label, entry["name"])
                if not entry.get("active", True):
                    label = "%s · %s" % (label, _("已停用"))
            if entry.get("department_name"):
                label = "%s · %s" % (label, _("现属部门：%s", entry["department_name"]))
            if entry.get("reason"):
                label = "%s · %s" % (label, entry["reason"])
            line.status_label = label

    def action_preview(self):
        self._check_adoption_access()
        if self.state != "done":
            self._record_plan(self._plan(self._current_template()), "preview")
        return self._reload_action()

    def _apply_plan(self, plan, template):
        departments, jobs, mapping = template
        company_id = self.company_id.id
        department_ids = {}
        links = self.env["sc.organization.template.department"]
        for code, name in departments.items():
            result = plan[code]
            if result["status"] == "create":
                department = self.env["hr.department"].create({"name": name, "company_id": company_id})
                result.update(id=department.id, name=department.name, active=department.active)
            if result["status"] in ("create", "reuse"):
                department_ids[code] = result["id"]
                if not result.get("bound"):
                    links.create({"company_id": company_id, "template_code": code, "department_id": result["id"]})
        job_codes = [code for code in jobs if plan[code]["status"] == "create"]
        created = self.env["hr.job"].create([
            dict(jobs[code], company_id=company_id, department_id=department_ids[mapping[code]])
            for code in job_codes
        ]) if job_codes else self.env["hr.job"]
        for code, job in zip(job_codes, created):
            plan[code].update(id=job.id, name=job.name, active=job.active,
                              department_id=job.department_id.id, department_name=job.department_id.name)

    def action_apply(self):
        self._check_adoption_access()
        self.env.cr.execute("SELECT id FROM sc_organization_template_wizard WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(["state", "preview"])
        if self.state == "done":
            return self._reload_action()
        template = self._current_template()
        plan = self._plan(template)
        if self.state != "preview" or self.preview != plan:
            raise UserError(_("模板选择或企业数据已变化，请重新预览。"))
        if any(result["status"] == "conflict" for result in plan.values()):
            raise UserError(_("请处理模板冲突后重新预览。"))
        with self.env.cr.savepoint():
            self._apply_plan(plan, template)
            self._record_plan(plan, "done")
        return self._reload_action()


class OrganizationTemplateLine(models.TransientModel):
    _name = "sc.organization.template.line"
    _description = "标准组织模板项目"

    wizard_id = fields.Many2one("sc.organization.template.wizard", required=True, ondelete="cascade")
    kind = fields.Selection([("department", "部门"), ("job", "岗位")], required=True, readonly=True, string="类型")
    code = fields.Char(required=True, readonly=True, string="编码")
    label = fields.Char(readonly=True, string="名称")
    department_label = fields.Char(readonly=True, string="建议部门")
    responsibility = fields.Text(readonly=True, string="岗位职责")
    qualification = fields.Text(readonly=True, string="任职要求")
    selected = fields.Boolean(default=True, string="采用")
    department_id = fields.Many2one("hr.department", string="匹配现有部门")
    allow_inactive = fields.Boolean(string="确认保留停用")
    status_label = fields.Char(readonly=True, string="处理结果")
