# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase
from odoo.tests.common import tagged


@tagged("post_install", "-at_install", "sc_regression", "cost", "cost_fact_projection_v2")
class TestProjectProfitCompare(TransactionCase):

    def setUp(self):
        super().setUp()
        self.project = self.env["project.project"].create(
            {"name": "Profit Project", "company_id": self.env.company.id}
        )
        self.wbs = self.env["construction.work.breakdown"].create({
            "name": "主体结构",
            "code": "WBS-100",
            "project_id": self.project.id,
        })
        self.cost_code = self.env["project.cost.code"].create({
            "name": "材料费",
            "code": "PF-COMPARE-MAT",
            "type": "material",
        })
        budget = self.env["project.budget"].create({
            "name": "Budget",
            "project_id": self.project.id,
        })
        line = self.env["project.budget.boq.line"].create({
            "budget_id": budget.id,
            "name": "桩基工程",
            "wbs_id": self.wbs.id,
            "qty_bidded": 10,
            "price_bidded": 200,
        })
        self.env["project.budget.cost.alloc"].create({
            "project_id": self.project.id,
            "budget_boq_line_id": line.id,
            "cost_code_id": self.cost_code.id,
            "currency_id": budget.currency_id.id,
            "amount_budget": 1200,
        })
        ledger = self.env["project.cost.ledger"].create({
            "project_id": self.project.id,
            "wbs_id": self.wbs.id,
            "cost_code_id": self.cost_code.id,
            "currency_id": budget.currency_id.id,
            "date": "2025-01-05",
            "amount": 800,
        })
        self.assertEqual(ledger.recognition_state, "active")
        self.assertEqual(ledger.reporting_treatment, "manual_actual")
        self.env["project.cost.ledger"].create({
            "project_id": self.project.id,
            "cost_code_id": self.cost_code.id,
            "wbs_id": self.wbs.id,
            "currency_id": budget.currency_id.id,
            "date": "2025-02-15",
            "amount": 350,
        })
        income_account = self.env["account.account"].create({
            "name": "Income",
            "code": "INCOME",
            "account_type": "income",
        })
        asset_account = self.env["account.account"].create({
            "name": "Receivable",
            "code": "ARTEST",
            "account_type": "asset_receivable",
            "reconcile": True,
        })
        sale_journal = self.env["account.journal"].create({
            "name": "Test Sale Journal",
            "code": "TSA",
            "type": "sale",
            "default_account_id": income_account.id,
        })
        partner = self.env["res.partner"].create({"name": "Customer"})
        move = self.env["account.move"].create({
            "move_type": "entry",
            "partner_id": partner.id,
            "invoice_date": "2025-01-10",
            "project_id": self.project.id,
            "journal_id": sale_journal.id,
            "line_ids": [
                (0, 0, {
                    "name": "收入行",
                    "account_id": income_account.id,
                    "credit": 1500,
                    "debit": 0,
                    "project_id": self.project.id,
                    "wbs_id": self.wbs.id,
                }),
                (0, 0, {
                    "name": "应收",
                    "account_id": asset_account.id,
                    "credit": 0,
                    "debit": 1500,
                }),
            ]
        })
        move.action_post()
        self.env.flush_all()

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_profit_view_records(self):
        records = self.env["project.profit.compare"].search([
            ("project_id", "=", self.project.id),
            ("wbs_id", "=", self.wbs.id),
        ])
        actual_by_period = {record.period: record.cost_actual_amount for record in records}
        self.assertEqual(actual_by_period, {"2025-01": 800, "2025-02": 350, "TOTAL": 0})
        self.assertEqual(sum(records.mapped("revenue_budget_amount")), 2000)
        self.assertEqual(sum(records.mapped("cost_budget_amount")), 1200)
        self.assertEqual(sum(records.mapped("gross_profit_budget")), 800)

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_profit_source_actions_keep_project_dimension(self):
        rec = self.env["project.profit.compare"].search([
            ("project_id", "=", self.project.id),
            ("wbs_id", "=", self.wbs.id),
            ("period", "=", "2025-01"),
        ], limit=1)
        self.assertTrue(rec)

        actual_cost_action = rec.action_open_actual_cost_ledger()
        self.assertEqual(actual_cost_action["res_model"], "project.cost.ledger")
        self.assertIn(("project_id", "=", self.project.id), actual_cost_action["domain"])
        self.assertIn(("wbs_id", "=", self.wbs.id), actual_cost_action["domain"])

        budget_rec = self.env["project.profit.compare"].search([
            ("project_id", "=", self.project.id),
            ("wbs_id", "=", self.wbs.id),
            ("period", "=", "TOTAL"),
        ], limit=1)
        self.assertTrue(budget_rec)
        budget_cost_action = budget_rec.action_open_budget_cost_allocations()
        self.assertEqual(budget_cost_action["res_model"], "project.budget.cost.alloc")
        self.assertIn(("project_id", "=", self.project.id), budget_cost_action["domain"])
        self.assertIn(("budget_boq_line_id.wbs_id", "=", self.wbs.id), budget_cost_action["domain"])

        actual_revenue_action = rec.action_open_actual_revenue_lines()
        self.assertEqual(actual_revenue_action["res_model"], "account.move.line")
        self.assertIn(("project_id", "=", self.project.id), actual_revenue_action["domain"])
        self.assertIn(("account_id.internal_group", "=", "income"), actual_revenue_action["domain"])

        self.assertIn(("active", "=", True), budget_cost_action["domain"])
        allocations = self.env["project.budget.cost.alloc"].search(budget_cost_action["domain"])
        self.assertEqual(sum(allocations.mapped("amount_budget")), budget_rec.cost_budget_amount)
        original_budget = allocations.budget_boq_line_id.budget_id
        copied = original_budget.action_copy_version()
        revision = self.env["project.budget"].browse(copied["res_id"])
        revision_line = revision.line_ids
        revision_line.write({"qty_bidded": 8, "price_bidded": 150})
        revision_line.alloc_ids.amount_budget = 800
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertEqual(budget_rec.cost_budget_amount, 1200)
        self.assertEqual(budget_rec.revenue_budget_amount, 2000)
        cost = self.env["project.cost.compare"].search([
            ("project_id", "=", self.project.id), ("wbs_id", "=", self.wbs.id), ("period", "=", "TOTAL"),
        ])
        self.assertEqual(sum(cost.mapped("budget_amount")), 1200)
        revision.action_set_active()
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertFalse(original_budget.is_active)
        self.assertEqual(allocations.amount_budget, 1200)
        self.assertEqual(budget_rec.cost_budget_amount, 800)
        self.assertEqual(budget_rec.revenue_budget_amount, 1200)
        self.assertEqual(sum(cost.mapped("budget_amount")), 800)
        new_action = budget_rec.action_open_budget_cost_allocations()
        self.assertEqual(self.env["project.budget.cost.alloc"].search(
            new_action["domain"]
        ).budget_boq_line_id.budget_id, revision)
        budget_revenue_action = budget_rec.action_open_budget_revenue_lines()
        self.assertEqual(budget_revenue_action["res_model"], "project.budget.boq.line")
        self.assertIn(("project_id", "=", self.project.id), budget_revenue_action["domain"])
        reached_lines = self.env["project.budget.boq.line"].search(budget_revenue_action["domain"])
        self.assertEqual(reached_lines, revision_line)
        self.assertEqual(sum(reached_lines.mapped("amount_bidded")), budget_rec.revenue_budget_amount)
