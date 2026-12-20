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
        self.env["project.budget.cost.alloc"].create({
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
        self.assertEqual(sum(records.mapped("diff_amount")), 150)
        february = records.filtered(lambda record: record.period == "2025-02")
        ledger = self.env["project.cost.ledger"].search(february.action_open_ledger()["domain"])
        self.assertEqual(ledger.mapped("amount"), [350])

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
