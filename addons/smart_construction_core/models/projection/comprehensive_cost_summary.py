# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError

from .report_identity import dimension_key, install_dimension_source


class ScComprehensiveCostSummary(models.Model):
    _name = "sc.comprehensive.cost.summary"
    _inherit = "sc.optional.product.projection"
    _description = "成本统计表（综合）"
    _auto = False
    _rec_name = "project_id"
    _order = "project_id"
    _sc_readonly_navigation_button_methods = {
        "action_open_actual_costs",
        "action_open_cost_comparison",
        "action_open_income_contracts",
        "action_open_receipts",
        "action_open_output_invoices",
        "action_open_payable_contracts",
        "action_open_supplier_contracts",
        "action_open_material_costs",
        "action_open_labor_costs",
        "action_open_lease_costs",
        "action_open_expenses",
        "action_open_salary",
        "action_open_input_invoices",
        "action_open_payments",
    }

    display_name = fields.Char(string="汇总项", readonly=True)
    company_id = fields.Many2one("res.company", string="公司", readonly=True, index=True)
    project_id = fields.Many2one("project.project", string="项目", readonly=True, index=True)
    project_name = fields.Char(string="项目名称", readonly=True, index=True)
    currency_id = fields.Many2one("res.currency", string="币种", readonly=True)

    income_contract_amount = fields.Monetary(string="收入合同金额", currency_field="currency_id", readonly=True)
    receipt_amount = fields.Monetary(string="已收款", currency_field="currency_id", readonly=True)
    output_invoice_amount = fields.Monetary(string="已开票", currency_field="currency_id", readonly=True)
    receivable_unpaid_amount = fields.Monetary(string="未收款", currency_field="currency_id", readonly=True)

    payable_contract_amount = fields.Monetary(string="应付合同金额", currency_field="currency_id", readonly=True)
    supplier_contract_amount = fields.Monetary(string="供应商合同金额", currency_field="currency_id", readonly=True)
    material_cost_amount = fields.Monetary(string="材料成本", currency_field="currency_id", readonly=True)
    labor_cost_amount = fields.Monetary(string="劳务/分包成本", currency_field="currency_id", readonly=True)
    lease_cost_amount = fields.Monetary(string="租赁/机械成本", currency_field="currency_id", readonly=True)
    expense_cost_amount = fields.Monetary(string="费用成本", currency_field="currency_id", readonly=True)
    salary_cost_amount = fields.Monetary(string="工资成本", currency_field="currency_id", readonly=True)
    input_invoice_amount = fields.Monetary(string="成本发票金额", currency_field="currency_id", readonly=True)
    paid_amount = fields.Monetary(string="已付款", currency_field="currency_id", readonly=True)
    payable_unpaid_amount = fields.Monetary(string="未付款", currency_field="currency_id", readonly=True)

    total_cost_amount = fields.Monetary(string="成本合计（已承载）", currency_field="currency_id", readonly=True)
    profit_amount = fields.Monetary(string="利润额（已承载）", currency_field="currency_id", readonly=True)
    profit_rate = fields.Float(string="利润率(%)", readonly=True)

    source_line_count = fields.Integer(string="来源明细数", readonly=True)
    material_line_count = fields.Integer(string="材料明细数", readonly=True)
    expense_line_count = fields.Integer(string="费用单数", readonly=True)
    salary_line_count = fields.Integer(string="工资单数", readonly=True)
    coverage_note = fields.Char(string="承载说明", readonly=True)

    def _raise_readonly_projection(self):
        raise UserError("实际成本报表由成本台账生成。")

    @api.model_create_multi
    def create(self, vals_list):
        self._raise_readonly_projection()

    def write(self, vals):
        self._raise_readonly_projection()

    def unlink(self):
        self._raise_readonly_projection()

    def _project_domain(self):
        self.ensure_one()
        if self.project_id:
            return [("project_id", "=", self.project_id.id)]
        return [("project_id", "=", False)]

    def _project_context(self):
        self.ensure_one()
        return {
            "default_project_id": self.project_id.id if self.project_id else False,
            "current_project_id": self.project_id.id if self.project_id else False,
            "search_default_group_project": 1,
        }

    def _open_action(self, action_xmlid, name, domain, context=None):
        self.ensure_one()
        action = self.env.ref(action_xmlid, raise_if_not_found=False)
        result = action.sudo().read()[0] if action else {"type": "ir.actions.act_window", "view_mode": "tree,form"}
        result.update(
            {
                "name": "%s / %s" % (self.project_id.display_name or "项目", name),
                "domain": domain,
                "context": context or self._project_context(),
                "target": "current",
            }
        )
        return result

    def action_open_income_contracts(self):
        return self._open_action(
            "smart_construction_core.action_construction_contract_income",
            "收入合同",
            self._project_domain() + [("type", "=", "out"), ("archived", "=", False), ("state", "!=", "cancel")],
        )

    def action_open_receipts(self):
        return self._open_action(
            "smart_construction_core.action_sc_receipt_income",
            "收款登记",
            self._project_domain() + [("active", "=", True), ("state", "!=", "cancel")],
        )

    def action_open_output_invoices(self):
        return self._open_action(
            "smart_construction_core.action_sc_invoice_registration",
            "销项发票",
            self._project_domain() + [("active", "=", True), ("state", "!=", "cancel"), ("direction", "=", "output")],
            dict(self._project_context(), default_direction="output"),
        )

    def action_open_payable_contracts(self):
        return self._open_action(
            "smart_construction_core.action_construction_contract_expense",
            "应付合同",
            self._project_domain() + [("type", "=", "in"), ("archived", "=", False), ("state", "!=", "cancel")],
        )

    def action_open_supplier_contracts(self):
        return self._open_action(
            "smart_construction_core.action_sc_customer_projection_unavailable",
            "供应商合同",
            self._project_domain() + [("active", "=", True), ("deleted_flag", "in", ["0", False, ""])],
        )

    def action_open_material_costs(self):
        return self._open_action(
            "smart_construction_core.action_sc_customer_projection_unavailable",
            "材料成本",
            self._project_domain()
            + [
                ("active", "=", True),
                ("state", "!=", "cancel"),
                ("fact_type", "in", ["stock_in", "stock_in_line", "legacy_source_stock_in", "material_lease_settlement"]),
            ],
        )

    def action_open_labor_costs(self):
        return self._open_action(
            "smart_construction_core.action_sc_customer_projection_unavailable",
            "劳务/分包成本",
            self._project_domain()
            + [
                ("active", "=", True),
                ("state", "!=", "cancel"),
                ("fact_type", "in", ["labor_settlement", "subcontract_settlement", "labor_contract", "subcontract_contract"]),
            ],
        )

    def action_open_lease_costs(self):
        return self._open_action(
            "smart_construction_core.action_sc_customer_projection_unavailable",
            "租赁/机械成本",
            self._project_domain()
            + [
                ("active", "=", True),
                ("state", "!=", "cancel"),
                ("fact_type", "in", ["lease_settlement", "lease_summary", "equipment_shift", "lease_contract_line", "lease_contract"]),
            ],
        )

    def action_open_expenses(self):
        return self._open_action(
            "smart_construction_core.action_sc_expense_claim",
            "费用报销",
            self._project_domain() + [("active", "=", True), ("state", "!=", "cancel"), ("claim_type", "=", "expense")],
            dict(self._project_context(), default_claim_type="expense"),
        )

    def action_open_salary(self):
        return self._open_action(
            "smart_construction_core.action_sc_salary_registration",
            "工资登记",
            self._project_domain() + [("state", "=", "done"), ("fact_type", "=", "salary_registration")],
            dict(self._project_context(), default_fact_type="salary_registration"),
        )

    def action_open_input_invoices(self):
        return self._open_action(
            "smart_construction_core.action_sc_invoice_registration",
            "进项发票",
            self._project_domain() + [("active", "=", True), ("state", "!=", "cancel"), ("direction", "=", "input")],
            dict(self._project_context(), default_direction="input"),
        )

    def action_open_payments(self):
        return self._open_action(
            "smart_construction_core.action_sc_payment_execution",
            "付款执行",
            self._project_domain() + [("active", "=", True), ("state", "!=", "cancel")],
        )

    def action_open_actual_costs(self):
        self.ensure_one()
        return self._open_action(
            "smart_construction_core.action_project_cost_ledger",
            "实际成本台账",
            self._project_domain() + [
                ("currency_id", "=", self.currency_id.id),
                ("recognition_state", "=", "active"),
                ("reporting_treatment", "in", ["financial_actual", "manual_actual"]),
            ],
        )

    def action_open_cost_comparison(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        return self._open_action(
            "smart_construction_core.action_project_cost_compare",
            "成本预算与实际",
            self._project_domain() + [("currency_id", "=", self.currency_id.id)],
        )

    def init(self):
        key = dimension_key("l.project_id", "l.company_id", "l.currency_id")
        install_dimension_source(
            self.env.cr, "cost_summary", "project_cost_ledger", ("project_id", "company_id", "currency_id"),
            f"SELECT l.id AS source_id, {key} AS dimensions FROM project_cost_ledger l",
        )
        self._create_product_projection_view(f"""
            SELECT identity.id,
                   l.project_id, l.company_id, l.currency_id,
                   SUM(l.amount) AS total_cost_amount,
                   COALESCE(SUM(l.amount) FILTER (WHERE c.type = 'material'), 0) AS material_cost_amount,
                   COALESCE(SUM(l.amount) FILTER (WHERE c.type IN ('labor', 'subcontract')), 0) AS labor_cost_amount,
                   COALESCE(SUM(l.amount) FILTER (WHERE c.type = 'machine'), 0) AS lease_cost_amount,
                   COUNT(*) AS source_line_count
            FROM project_cost_ledger l
            LEFT JOIN project_cost_code c ON l.cost_code_id = c.id
            JOIN sc_product_report_dimension identity
                ON identity.report = 'cost_summary' AND identity.dimensions = {key}
            WHERE l.recognition_state = 'active'
              AND l.reporting_treatment IN ('financial_actual', 'manual_actual')
              AND l.currency_id IS NOT NULL AND l.company_id IS NOT NULL
            GROUP BY identity.id, l.project_id, l.company_id, l.currency_id
        """, (
            "project_id", "company_id", "currency_id",
            "total_cost_amount", "material_cost_amount", "labor_cost_amount",
            "lease_cost_amount", "source_line_count",
        ))
