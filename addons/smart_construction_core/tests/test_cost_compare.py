# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase
from odoo.tests.common import tagged


@tagged("post_install", "-at_install", "sc_regression", "cost", "cost_fact_projection_v2")
class TestProjectCostCompare(TransactionCase):

    def setUp(self):
        super().setUp()
        self.project = self.env["project.project"].create(
            {"name": "Compare Project", "company_id": self.env.company.id}
        )
        self.cost_code = self.env["project.cost.code"].create({
            "name": "材料费",
            "code": "CF-COMPARE-MAT",
            "type": "material",
        })
        self.wbs = self.env["construction.work.breakdown"].create({
            "name": "桥梁结构",
            "code": "WBS-001",
            "project_id": self.project.id,
        })
        budget = self.env["project.budget"].create({
            "name": "Budget",
            "project_id": self.project.id,
        })
        line = self.env["project.budget.boq.line"].create({
            "budget_id": budget.id,
            "name": "Line",
            "wbs_id": self.wbs.id,
            "qty_bidded": 10,
            "price_bidded": 100,
        })
        self.allocation = self.env["project.budget.cost.alloc"].create({
            "project_id": self.project.id,
            "budget_boq_line_id": line.id,
            "cost_code_id": self.cost_code.id,
            "currency_id": budget.currency_id.id,
            "amount_budget": 1000,
        })
        ledger = self.env["project.cost.ledger"].create({
            "project_id": self.project.id,
            "cost_code_id": self.cost_code.id,
            "wbs_id": self.wbs.id,
            "currency_id": budget.currency_id.id,
            "date": "2025-01-15",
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
        self.env.flush_all()

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_compare_view_records(self):
        records = self.env["project.cost.compare"].search([
            ("project_id", "=", self.project.id),
            ("cost_code_id", "=", self.cost_code.id),
            ("wbs_id", "=", self.wbs.id),
        ])
        actual_by_period = {record.period: record.actual_amount for record in records}
        self.assertEqual(actual_by_period, {"2025-01": 800, "2025-02": 350, "TOTAL": 0})
        self.assertEqual(sum(records.mapped("budget_amount")), 1000)
        total = records.filtered(lambda record: record.period == "TOTAL")
        self.assertEqual(total.actual_total_amount, 1150)
        self.assertEqual(total.diff_amount, 150)
        self.env.cr.execute("""
            SELECT diff_amount FROM project_cost_compare WHERE id IN %s AND period != 'TOTAL'
        """, (tuple(records.ids),))
        self.assertEqual(self.env.cr.fetchall(), [(None,), (None,)])
        full_period_costs = self.env["project.cost.ledger"].search(total.action_open_ledger()["domain"])
        self.assertEqual(sum(full_period_costs.mapped("amount")), 1150)
        february = records.filtered(lambda record: record.period == "2025-02")
        ledger = self.env["project.cost.ledger"].search(february.action_open_ledger()["domain"])
        self.assertEqual(ledger.mapped("amount"), [350])

    def test_identity_survives_backfill_and_archive_restore(self):
        cost = self.env["project.cost.compare"]
        profit = self.env["project.profit.compare"]
        scope = [("project_id", "=", self.project.id), ("wbs_id", "=", self.wbs.id)]
        total_scope = scope + [("period", "=", "TOTAL")]
        period_scope = scope + [("period", "=", "2025-02")]
        total_id = cost.search(total_scope).id
        cost_id = cost.search(period_scope).id
        profit_id = profit.search(period_scope).id
        other = self.env["project.project"].create({"name": "Backfill project", "company_id": self.project.company_id.id})
        other_currency = self.env["res.currency"].with_context(active_test=False).search(
            [("id", "!=", self.project.company_id.currency_id.id)], limit=1,
        )
        self.env["project.cost.ledger"].create([
            {"project_id": self.project.id, "wbs_id": self.wbs.id, "cost_code_id": self.cost_code.id,
             "date": "2024-12-01", "amount": 20},
            {"project_id": other.id, "cost_code_id": self.cost_code.id,
             "date": "2024-12-01", "amount": 30},
        ])
        self.env["project.budget"].create({
            "name": "Other currency", "project_id": self.project.id, "budget_kind": "material",
            "currency_id": other_currency.id,
            "line_ids": [(0, 0, {"name": "Other currency BOQ", "wbs_id": self.wbs.id,
                                 "qty_bidded": 1, "price_bidded": 90})],
        })
        self.env.flush_all()
        self.assertEqual(cost.search(period_scope).id, cost_id)
        self.assertEqual(profit.search(period_scope).id, profit_id)
        profit_scope = total_scope + [("currency_id", "=", self.project.company_id.currency_id.id)]
        self.assertEqual(profit.search(profit_scope).cost_budget_amount, 1000)
        self.allocation.action_archive()
        self.env.flush_all()
        self.env.invalidate_all()
        self.assertFalse(cost.browse(total_id).exists())
        self.assertEqual(profit.search(profit_scope).cost_budget_amount, 0)
        self.allocation.action_unarchive()
        self.env.flush_all()
        self.env.invalidate_all()
        restored = cost.search(total_scope)
        self.assertEqual(restored.id, total_id)
        self.assertEqual(restored.budget_amount, 1000)
        self.assertEqual(self.env["project.budget.cost.alloc"].search(
            restored.action_open_budget_allocations()["domain"]
        ), self.allocation)
        self.assertEqual(profit.search(profit_scope).cost_budget_amount, 1000)

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_cost_ledger_flow_label_readable(self):
        ledger = self.env["project.cost.ledger"]._upsert_generated_cost_rows([{
            "project_id": self.project.id,
            "cost_code_id": self.cost_code.id,
            "wbs_id": self.wbs.id,
            "date": "2025-01-20",
            "source_amount": 10,
            "source_currency_id": self.project.company_id.currency_id.id,
            "source_model": "stock.move",
            "source_id": 1001,
            "source_line_id": 1001,
        }])

        self.assertEqual(ledger.read(["cost_flow_label"])[0]["cost_flow_label"], "入库成本")
