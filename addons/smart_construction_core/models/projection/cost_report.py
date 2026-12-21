# -*- coding: utf-8 -*-
from odoo import fields, models, tools

from .report_identity import dimension_key, install_dimension_source


class ProjectCostCompare(models.Model):
    """Readonly SQL view aggregating project budget vs actual cost."""

    _name = "project.cost.compare"
    _description = "项目成本预算与实际"
    _auto = False
    _rec_name = "project_id"
    _order = "project_id, period, wbs_id, cost_code_id"

    _sc_readonly_navigation_button_methods = {"action_open_ledger", "action_open_budget_allocations"}

    project_id = fields.Many2one("project.project", string="项目", readonly=True)
    cost_code_id = fields.Many2one("project.cost.code", string="成本科目", readonly=True)
    wbs_id = fields.Many2one("construction.work.breakdown", string="工程结构", readonly=True)
    currency_id = fields.Many2one("res.currency", string="币种", readonly=True)
    period = fields.Char("期间", readonly=True)

    budget_amount = fields.Monetary("全周期预算成本", currency_field="currency_id", readonly=True)
    actual_amount = fields.Monetary("期间实际成本", currency_field="currency_id", readonly=True)
    actual_total_amount = fields.Monetary("全周期实际成本", currency_field="currency_id", readonly=True)
    diff_amount = fields.Monetary("全周期差额（实际－预算）", currency_field="currency_id", readonly=True)
    diff_rate = fields.Float("全周期偏差率(%)", readonly=True)

    def action_open_ledger(self):
        """Open the eligible ledger facts for this comparison dimension."""
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        action = self.env.ref("smart_construction_core.action_project_cost_ledger").read()[0]
        domain = [
            ("project_id", "=", self.project_id.id),
            ("cost_code_id", "=", self.cost_code_id.id),
            ("wbs_id", "=", self.wbs_id.id),
            ("currency_id", "=", self.currency_id.id),
            ("recognition_state", "=", "active"),
            ("reporting_treatment", "in", ["financial_actual", "manual_actual"]),
        ]
        if self.period == "UNDATED":
            domain.append(("date", "=", False))
        elif self.period != "TOTAL":
            date = fields.Date.to_date(f"{self.period}-01")
            domain.extend([
                ("date", ">=", date),
                ("date", "<=", fields.Date.end_of(date, "month")),
            ])
        action["domain"] = domain
        action["context"] = dict(
            self.env.context,
            search_default_project_id=self.project_id.id,
            search_default_cost_code_id=self.cost_code_id.id if self.cost_code_id else False,
            search_default_wbs_id=self.wbs_id.id if self.wbs_id else False,
            default_project_id=self.project_id.id,
        )
        return action

    def action_open_budget_allocations(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        action = self.env.ref("smart_construction_core.action_project_budget_cost_alloc").sudo().read()[0]
        versions = self.env["project.budget"].search([
            ("project_id", "=", self.project_id.id),
            ("currency_id", "=", self.currency_id.id),
            ("is_active", "=", True),
        ])._reporting_versions()
        action["domain"] = [
            ("project_id", "=", self.project_id.id),
            ("cost_code_id", "=", self.cost_code_id.id),
            ("budget_boq_line_id.wbs_id", "=", self.wbs_id.id),
            ("budget_boq_line_id.budget_id", "in", versions.ids if self.period == "TOTAL" else []),
            ("active", "=", True),
        ]
        action["context"] = {"active_test": True}
        return action

    def init(self):
        """Keep actual months and the single full-period comparison separate."""
        period = "COALESCE(to_char(ledger.date, 'YYYY-MM'), 'UNDATED')"
        ledger_dimensions = dimension_key(
            "ledger.project_id", "ledger.cost_code_id", "ledger.wbs_id", "ledger.currency_id", period,
        )
        install_dimension_source(
            self.env.cr, "cost_compare", "project_cost_ledger", ("project_id", "cost_code_id", "wbs_id", "currency_id", "date"),
            f"SELECT ledger.id AS source_id, {ledger_dimensions} AS dimensions FROM project_cost_ledger ledger",
        )
        budget_dimensions = dimension_key(
            "line.project_id", "alloc.cost_code_id", "line.wbs_id", "line.currency_id", "'TOTAL'",
        )
        budget_sources = f"""
            FROM project_budget_cost_alloc alloc
            JOIN project_budget_boq_line line ON alloc.budget_boq_line_id = line.id
            WHERE line.project_id IS NOT NULL
        """
        install_dimension_source(
            self.env.cr, "cost_compare", "project_budget_cost_alloc", ("budget_boq_line_id", "cost_code_id"),
            f"SELECT alloc.id AS source_id, {budget_dimensions} AS dimensions {budget_sources}",
        )
        install_dimension_source(
            self.env.cr, "cost_compare", "project_budget_boq_line", ("project_id", "wbs_id", "currency_id"),
            f"SELECT line.id AS source_id, {budget_dimensions} AS dimensions {budget_sources}",
        )
        result_dimensions = dimension_key(
            "comparison.project_id", "comparison.cost_code_id", "comparison.wbs_id",
            "comparison.currency_id", "comparison.period",
        )
        tools.drop_view_if_exists(self._cr, self._table)
        self._cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS
            WITH monthly AS (
                SELECT ledger.project_id, ledger.cost_code_id, ledger.wbs_id, ledger.currency_id,
                       {period} AS period, SUM(ledger.amount) AS actual_amount
                FROM project_cost_ledger ledger
                WHERE ledger.recognition_state = 'active'
                  AND ledger.reporting_treatment IN ('financial_actual', 'manual_actual')
                GROUP BY ledger.project_id, ledger.cost_code_id, ledger.wbs_id, ledger.currency_id, {period}
            ), totals AS (
                SELECT project_id, cost_code_id, wbs_id, currency_id, SUM(actual_amount) AS actual_total_amount
                FROM monthly
                GROUP BY project_id, cost_code_id, wbs_id, currency_id
            ), budgets AS (
                SELECT line.project_id, alloc.cost_code_id, line.wbs_id, line.currency_id,
                       SUM(alloc.amount_budget) AS budget_amount
                FROM project_budget_cost_alloc alloc
                JOIN project_budget_boq_line line ON alloc.budget_boq_line_id = line.id
                JOIN project_budget_reporting_version version ON line.budget_id = version.id
                WHERE alloc.active = TRUE
                GROUP BY line.project_id, alloc.cost_code_id, line.wbs_id, line.currency_id
            ), comparison AS (
                SELECT project_id, cost_code_id, wbs_id, currency_id, period,
                       NULL::numeric AS budget_amount, actual_amount,
                       NULL::numeric AS actual_total_amount, NULL::numeric AS diff_amount, NULL::numeric AS diff_rate
                FROM monthly
                UNION ALL
                SELECT b.project_id, b.cost_code_id, b.wbs_id, b.currency_id, 'TOTAL',
                       b.budget_amount, NULL::numeric,
                       COALESCE(t.actual_total_amount, 0),
                       COALESCE(t.actual_total_amount, 0) - b.budget_amount,
                       (COALESCE(t.actual_total_amount, 0) - b.budget_amount) * 100
                           / NULLIF(b.budget_amount, 0)
                FROM budgets b
                LEFT JOIN totals t
                  ON b.project_id = t.project_id
                 AND b.cost_code_id = t.cost_code_id
                 AND b.wbs_id IS NOT DISTINCT FROM t.wbs_id
                 AND b.currency_id IS NOT DISTINCT FROM t.currency_id
            )
            SELECT identity.id, comparison.*
            FROM comparison
            JOIN sc_product_report_dimension identity
              ON identity.report = 'cost_compare' AND identity.dimensions = {result_dimensions}
        """)
