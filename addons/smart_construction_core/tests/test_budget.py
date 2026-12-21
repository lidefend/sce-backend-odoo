# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase
from odoo.tests.common import tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install", "sc_regression", "cost")
class TestProjectBudget(TransactionCase):

    def setUp(self):
        super().setUp()
        self.project = self.env["project.project"].create({
            "name": "Test Project",
            "company_id": self.env.company.id,
        })

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_budget_unique_version(self):
        budget = self.env["project.budget"].create({
            "name": "Budget V1",
            "project_id": self.project.id,
        })
        # 创建另一条预算不指定版本，交由约束自动生成
        another = self.env["project.budget"].create({
            "name": "Budget V2",
            "project_id": self.project.id,
        })
        self.assertNotEqual(budget.id, another.id)
        self.assertNotEqual(budget.version, another.version)
        self.assertTrue(budget.is_active)
        self.assertFalse(another.is_active)
        material = self.env["project.budget"].create({
            "name": "Material",
            "project_id": self.project.id,
            "budget_kind": "material",
            "amount_cost_target": 300,
        })
        self.assertTrue(material.is_active)
        another.write({"amount_cost_target": 800})
        another.action_set_active()
        self.assertFalse(budget.is_active)
        self.assertTrue(another.is_active)
        self.assertTrue(material.is_active)
        self.assertEqual(self.project.budget_active_ids, another)
        self.assertEqual(self.project.budget_active_cost_target, 800)
        another.action_archive_version()
        self.assertEqual(self.project.budget_active_ids, material)
        self.assertEqual(self.project.budget_active_cost_target, 300)
        drawing = self.env["project.budget"].create({
            "name": "Drawing",
            "project_id": self.project.id,
            "target_type": "drawing_budget",
            "amount_cost_target": 900,
        })
        self.assertTrue(material.is_active)
        self.assertTrue(drawing.is_active)
        self.assertEqual(self.project.budget_active_ids, drawing)
        self.assertEqual(self.project.budget_active_cost_target, 900)

    @tagged("post_install", "-at_install", "sc_regression", "cost")
    def test_budget_copy_buttons_keep_independent_lines(self):
        Budget = self.env["project.budget"]
        budget = Budget.create({"name": "Budget", "project_id": self.project.id})
        line = self.env["project.budget.boq.line"].create({
            "budget_id": budget.id, "name": "Line 1", "qty_bidded": 2, "price_bidded": 100,
        })
        code = self.env["project.cost.code"].create({
            "name": "Labor", "code": "TEST-BUDGET-LAB", "type": "labor",
        })
        allocations = self.env["project.budget.cost.alloc"].create([
            {"budget_boq_line_id": line.id, "cost_code_id": code.id, "amount_budget": 120},
            {"budget_boq_line_id": line.id, "cost_code_id": code.id, "amount_budget": 27},
        ])
        allocations[1].action_archive()

        with_allocations = Budget.browse(budget.action_copy_version()["res_id"])
        without_allocations = Budget.browse(budget.action_copy_version_without_allocations()["res_id"])
        for revision in (with_allocations, without_allocations):
            self.assertEqual(revision.origin_budget_id, budget)
            self.assertFalse(revision.is_active)
            self.assertEqual(revision.line_ids.mapped("amount_bidded"), [200])
            self.assertNotEqual(revision.line_ids, line)
        new_allocation = with_allocations.line_ids.alloc_ids
        self.assertEqual(new_allocation.mapped("amount_budget"), [120])
        self.assertNotIn(new_allocation.id, allocations.ids)
        self.assertFalse(without_allocations.line_ids.alloc_ids)
        with_allocations.line_ids.price_bidded = 85
        new_allocation.amount_budget = 95
        self.assertEqual(line.amount_bidded, 200)
        self.assertEqual(allocations[0].amount_budget, 120)
        self.assertTrue(budget.is_active)

    def test_project_budget_entry_recovers_drafts_and_historical_versions(self):
        Budget = self.env["project.budget"].with_context(default_project_id=self.project.id)
        initial = Budget.create({"name": "Current"})
        draft = Budget.create(dict(Budget.default_get(["is_active"]), name="New draft"))
        previous = Budget.create({"name": "Previously active", "is_active": True})
        other_project = self.env["project.project"].create({
            "name": "Other project", "company_id": self.env.company.id,
        })
        outside = Budget.create({"name": "Other budget", "project_id": other_project.id})

        action = self.env.ref("smart_construction_core.action_project_budget_quick")
        context = {**Budget.env.context, **safe_eval(action.context)}
        domain = safe_eval(action.domain, {"context": context})
        visible = Budget.with_context(context).search(domain)
        self.assertEqual(set(visible.ids), {initial.id, draft.id, previous.id})
        self.assertNotIn(outside, visible)
        self.assertFalse(draft.is_active)
        self.assertFalse(initial.is_active)
        self.assertTrue(previous.is_active)
