# -*- coding: utf-8 -*-
from odoo import fields, models

from ..projection.report_identity import dimension_key, install_dimension_source


class ScOperatingMetricsProject(models.Model):
    """Read-only operating totals by project, company and currency."""

    _name = "sc.operating.metrics.project"
    _inherit = "sc.optional.product.projection"
    _description = "经营指标（项目）"
    _rec_name = "project_id"
    _order = "project_id desc"
    _auto = False

    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, readonly=True)
    company_id = fields.Many2one("res.company", string="公司", readonly=True, index=True)
    currency_id = fields.Many2one("res.currency", string="币种", readonly=True)

    receipt_amount = fields.Monetary(string="本期收款", currency_field="currency_id", readonly=True)
    output_invoice_amount = fields.Monetary(string="销项开票金额", currency_field="currency_id", readonly=True)
    output_tax_amount = fields.Monetary(string="销项税额", currency_field="currency_id", readonly=True)
    input_invoice_amount = fields.Monetary(string="进项发票金额", currency_field="currency_id", readonly=True)
    input_tax_amount = fields.Monetary(string="进项税额", currency_field="currency_id", readonly=True)
    prepaid_tax_amount = fields.Monetary(string="预缴税额", currency_field="currency_id", readonly=True)
    deduction_amount = fields.Monetary(string="抵扣金额", currency_field="currency_id", readonly=True)
    deduction_tax_amount = fields.Monetary(string="抵扣税额", currency_field="currency_id", readonly=True)
    deduction_surcharge_amount = fields.Monetary(string="抵扣附加税", currency_field="currency_id", readonly=True)
    company_finance_income_amount = fields.Monetary(string="公司财务收入", currency_field="currency_id", readonly=True)
    company_finance_expense_amount = fields.Monetary(string="公司财务支出", currency_field="currency_id", readonly=True)
    deduction_paid_amount = fields.Monetary(string="扣款实缴", currency_field="currency_id", readonly=True)
    deduction_refund_amount = fields.Monetary(string="扣款退回", currency_field="currency_id", readonly=True)
    expense_amount = fields.Monetary(string="费用/保证金支出", currency_field="currency_id", readonly=True)
    net_cash_amount = fields.Monetary(string="经营现金净额", currency_field="currency_id", readonly=True)
    tax_balance_amount = fields.Monetary(string="税额净额", currency_field="currency_id", readonly=True)
    settlement_amount_total = fields.Monetary(string="结算总额", currency_field="currency_id", readonly=True)
    settlement_amount_paid = fields.Monetary(string="已付金额", currency_field="currency_id", readonly=True)
    settlement_amount_payable = fields.Monetary(string="可付余额", currency_field="currency_id", readonly=True)

    receipt_count = fields.Integer(string="收款单数", readonly=True)
    invoice_count = fields.Integer(string="发票数", readonly=True)
    tax_deduction_count = fields.Integer(string="抵扣登记数", readonly=True)
    source_line_count = fields.Integer(string="来源明细数", readonly=True)
    overpay_risk_count = fields.Integer(string="超付风险单数", readonly=True)
    three_way_missing_count = fields.Integer(string="三单缺失项", readonly=True)
    coverage_note = fields.Char(string="承载说明", readonly=True)

    def init(self):
        key = dimension_key("project_id", "company_id", "currency_id")
        for table in ("sc_treasury_ledger", "sc_receipt_income", "sc_invoice_registration", "sc_settlement_order"):
            install_dimension_source(
                self.env.cr, "operating", table, ("project_id", "company_id", "currency_id"),
                f"SELECT id AS source_id, {key} AS dimensions FROM {table} "
                "WHERE project_id IS NOT NULL AND company_id IS NOT NULL AND currency_id IS NOT NULL",
            )
        self._create_product_projection_view(f"""
            WITH movements AS (
                SELECT project_id, company_id, currency_id,
                       SUM(CASE direction WHEN 'in' THEN amount ELSE -amount END) AS net_cash_amount
                FROM sc_treasury_ledger
                WHERE state = 'posted' AND normalization_state = 'normalized'
                GROUP BY project_id, company_id, currency_id
            ), receipts AS (
                SELECT project_id, company_id, currency_id,
                       SUM(amount) AS receipt_amount, COUNT(*) AS receipt_count
                FROM sc_receipt_income
                WHERE active AND state = 'received'
                GROUP BY project_id, company_id, currency_id
            ), invoices AS (
                SELECT project_id, company_id, currency_id,
                       SUM(amount_total) FILTER (WHERE direction = 'output') AS output_invoice_amount,
                       SUM(tax_amount) FILTER (WHERE direction = 'output') AS output_tax_amount,
                       SUM(amount_total) FILTER (WHERE direction = 'input') AS input_invoice_amount,
                       SUM(tax_amount) FILTER (WHERE direction = 'input') AS input_tax_amount,
                       COUNT(*) AS invoice_count
                FROM sc_invoice_registration
                WHERE active AND state = 'registered' AND direction IN ('input', 'output')
                GROUP BY project_id, company_id, currency_id
            ), settlements AS (
                SELECT project_id, company_id, currency_id,
                       SUM(amount_after_adjustment) AS settlement_amount_total,
                       SUM(amount_paid) AS settlement_amount_paid,
                       SUM(amount_payable) AS settlement_amount_payable
                FROM sc_settlement_order
                WHERE state IN ('approve', 'done') AND settlement_type = 'out'
                GROUP BY project_id, company_id, currency_id
            ), dimensions AS (
                SELECT project_id, company_id, currency_id FROM movements
                UNION SELECT project_id, company_id, currency_id FROM receipts
                UNION SELECT project_id, company_id, currency_id FROM invoices
                UNION SELECT project_id, company_id, currency_id FROM settlements
            )
            SELECT identity.id,
                   project_id, company_id, currency_id,
                   COALESCE(net_cash_amount, 0) AS net_cash_amount,
                   COALESCE(receipt_amount, 0) AS receipt_amount,
                   COALESCE(receipt_count, 0) AS receipt_count,
                   COALESCE(invoice_count, 0) AS invoice_count,
                   COALESCE(output_invoice_amount, 0) AS output_invoice_amount,
                   COALESCE(output_tax_amount, 0) AS output_tax_amount,
                   COALESCE(input_invoice_amount, 0) AS input_invoice_amount,
                   COALESCE(input_tax_amount, 0) AS input_tax_amount,
                   COALESCE(settlement_amount_total, 0) AS settlement_amount_total,
                   COALESCE(settlement_amount_paid, 0) AS settlement_amount_paid,
                   COALESCE(settlement_amount_payable, 0) AS settlement_amount_payable
            FROM dimensions
            LEFT JOIN movements USING (project_id, company_id, currency_id)
            LEFT JOIN receipts USING (project_id, company_id, currency_id)
            LEFT JOIN invoices USING (project_id, company_id, currency_id)
            LEFT JOIN settlements USING (project_id, company_id, currency_id)
            JOIN sc_product_report_dimension identity
                ON identity.report = 'operating' AND identity.dimensions = {key}
            WHERE currency_id IS NOT NULL
              AND EXISTS (
                  SELECT 1 FROM project_project project
                  WHERE project.id = dimensions.project_id AND project.company_id = dimensions.company_id
              )
        """, (
            "project_id", "company_id", "currency_id", "net_cash_amount", "receipt_amount",
            "receipt_count", "invoice_count", "output_invoice_amount", "output_tax_amount",
            "input_invoice_amount", "input_tax_amount", "settlement_amount_total",
            "settlement_amount_paid", "settlement_amount_payable",
        ))
