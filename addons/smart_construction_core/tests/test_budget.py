# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase
from odoo.tests.common import tagged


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
    def test_budget_copy_without_alloc(self):
        budget = self.env["project.budget"].create({
            "name": "Budget",
            "project_id": self.project.id,
        })
        line = self.env["project.budget.boq.line"].create({
            "budget_id": budget.id,
            "name": "Line 1",
        })
        self.env["project.budget.cost.alloc"].create({
            "budget_boq_line_id": line.id,
            "cost_code_id": self.env["project.cost.code"].create({
                "name": "Labor",
                "code": "TEST-BUDGET-LAB",
                "type": "labor",
            }).id,
        })
        # 复制只创建可继续编辑的历史版本。
        # 不再依赖 version 字段写入，直接断言 origin/分摊未复制
        result = budget.with_context(copy_allocations=False).action_copy_version()
        copied = self.env["project.budget"].browse(result["res_id"])
        self.assertFalse(copied.line_ids.mapped("alloc_ids"))
        self.assertEqual(copied.origin_budget_id, budget)
