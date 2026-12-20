# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import UserError

from .report_identity import dimension_key, install_dimension_source


class ScFundDailySummary(models.Model):
    _name = "sc.fund.daily.summary"
    _inherit = "sc.optional.product.projection"
    _description = "企业资金日报汇总"
    _auto = False
    _rec_name = "document_date"
    _order = "document_date desc, project_id, currency_id"
    _sc_readonly_navigation_button_methods = {"action_open_snapshot_facts"}

    display_name = fields.Char(string="汇总项", readonly=True)
    document_date = fields.Date(string="日期", readonly=True, index=True)
    company_id = fields.Many2one("res.company", string="隔离公司", readonly=True, index=True)
    business_entity_id = fields.Many2one("sc.business.entity", string="业务核算主体", readonly=True, index=True)
    business_entity_name = fields.Char(string="业务核算主体名称", readonly=True)
    project_id = fields.Many2one("project.project", string="来源项目", readonly=True, index=True)
    project_name = fields.Char(string="来源项目名称", readonly=True)
    account_name = fields.Char(string="账户名称", readonly=True, index=True)
    bank_account_no = fields.Char(string="银行账号", readonly=True)
    line_count = fields.Integer(string="明细数", readonly=True)
    currency_id = fields.Many2one("res.currency", string="币种", readonly=True)
    daily_income = fields.Float(string="当日收入", readonly=True)
    daily_expense = fields.Float(string="当日支出", readonly=True)
    net_amount = fields.Float(string="收支净额", readonly=True)
    account_balance = fields.Float(string="账面余额", readonly=True)
    current_account_balance = fields.Float(string="当前账面余额", readonly=True)
    current_bank_balance = fields.Float(string="当前银行余额", readonly=True)
    bank_system_difference = fields.Float(string="账实差异", readonly=True)

    def _raise_readonly_projection(self):
        raise UserError("项目资金收支报表由已入账的资金台账生成。")

    @api.model_create_multi
    def create(self, vals_list):
        self._raise_readonly_projection()

    def write(self, vals):
        self._raise_readonly_projection()

    def unlink(self):
        self._raise_readonly_projection()

    def action_open_snapshot_facts(self):
        self.ensure_one()
        action = self.env.ref("smart_construction_core.action_sc_treasury_ledger").sudo().read()[0]
        action.update(
            name="资金流水",
            domain=[
                ("project_id", "=", self.project_id.id),
                ("company_id", "=", self.company_id.id),
                ("date", "=", self.document_date),
                ("currency_id", "=", self.currency_id.id),
                ("state", "=", "posted"),
                ("normalization_state", "=", "normalized"),
            ],
            context={"create": False, "edit": False, "delete": False},
            target="current",
        )
        return action

    def init(self):
        key = dimension_key("ledger.date::date - DATE '2000-01-01'", "ledger.project_id", "ledger.company_id", "ledger.currency_id")
        install_dimension_source(
            self.env.cr, "fund_daily", "sc_treasury_ledger", ("date", "project_id", "company_id", "currency_id"),
            f"SELECT ledger.id AS source_id, {key} AS dimensions FROM sc_treasury_ledger ledger",
        )
        self._create_product_projection_view(f"""
            SELECT identity.id,
                   date AS document_date, project_id, company_id, currency_id,
                   COUNT(*) AS line_count,
                   COALESCE(SUM(amount) FILTER (WHERE direction = 'in'), 0) AS daily_income,
                   COALESCE(SUM(amount) FILTER (WHERE direction = 'out'), 0) AS daily_expense,
                   SUM(CASE direction WHEN 'in' THEN amount ELSE -amount END) AS net_amount
            FROM sc_treasury_ledger ledger
            JOIN sc_product_report_dimension identity
                ON identity.report = 'fund_daily' AND identity.dimensions = {key}
            WHERE state = 'posted' AND normalization_state = 'normalized'
            GROUP BY identity.id, date, project_id, company_id, currency_id
        """, (
            "document_date", "project_id", "company_id", "currency_id",
            "line_count", "daily_income", "daily_expense", "net_amount",
        ))
