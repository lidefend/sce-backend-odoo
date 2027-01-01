# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests.common import tagged

from odoo.addons.smart_core.tests.platform_company_test_support import license_multi_company

from .business_case import BusinessTransactionCase


@tagged(
    "post_install",
    "-at_install",
    "sc_gate",
    "business_foundation_ownership",
)
class TestBusinessFoundationOwnership(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({
            "name": "PC-05 Business Foundation Company B",
        })
        cls.register_business_company(
            cls.company_b,
            tenant_key="pc05-business-foundation-tests",
        )
        license_multi_company(cls.env, cls.company_a | cls.company_b)
        group = (
            cls.env.ref("base.group_user")
            | cls.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
        )
        cls.manager_a = cls._create_manager(
            "pc05_foundation_manager_a",
            cls.company_a,
            group,
        )
        cls.manager_b = cls._create_manager(
            "pc05_foundation_manager_b",
            cls.company_b,
            group,
        )

    @classmethod
    def _create_manager(cls, login, company, group):
        return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": login + "@example.test",
            "company_id": company.id,
            "company_ids": [Command.set([company.id])],
            "groups_id": [Command.set(group.ids)],
        })

    def _manager_record(self, model, record, manager, company):
        return self.env[model].with_user(manager).with_context(
            allowed_company_ids=[company.id]
        ).browse(record.id)

    def test_shipped_foundation_rows_are_marked_and_read_only(self):
        cases = (
            (
                "sc.dictionary",
                "smart_construction_core.seed_dict_doc_type_drawing",
                {"name": "企业不能改产品字典"},
            ),
            (
                "project.cost.code",
                "smart_construction_core.cost_code_mat",
                {"name": "企业不能改产品成本科目"},
            ),
            (
                "sc.project.stage.requirement.item",
                "smart_construction_core.sc_stage_req_draft_owner",
                {"required": False},
            ),
        )
        for model_name, xmlid, values in cases:
            with self.subTest(model=model_name):
                record = self.env.ref(xmlid)
                self.assertTrue(record.is_product_default)
                if model_name == "sc.dictionary":
                    self.assertEqual(record.scope_type, "global")
                    self.assertFalse(record.company_id)
                managed = self._manager_record(
                    model_name,
                    record,
                    self.manager_a,
                    self.company_a,
                )
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    managed.write(values)
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    managed.unlink()

    def test_enterprise_dictionary_extensions_are_company_scoped(self):
        Dictionary = self.env["sc.dictionary"]
        values_a = {
            "name": "企业 A 项目类型",
            "code": "PC05_ENTERPRISE_PROJECT_TYPE",
            "type": "project_type",
            "scope_type": "company",
            "scope_ref": str(self.company_a.id),
        }
        values_b = dict(
            values_a,
            name="企业 B 项目类型",
            scope_ref=str(self.company_b.id),
        )
        record_a = Dictionary.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).create(values_a)
        defaulted = Dictionary.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).create({
            "name": "企业 A 默认公司范围",
            "code": "PC05_DEFAULT_COMPANY_SCOPE",
            "type": "project_type",
        })
        record_b = Dictionary.with_user(self.manager_b).with_context(
            allowed_company_ids=[self.company_b.id]
        ).create(values_b)

        self.assertFalse(record_a.is_product_default)
        self.assertFalse(record_b.is_product_default)
        self.assertEqual(defaulted.scope_type, "company")
        self.assertEqual(defaulted.scope_ref, str(self.company_a.id))
        self.assertEqual(defaulted.company_id, self.company_a)
        self.assertEqual(record_a.company_id, self.company_a)
        self.assertEqual(record_b.company_id, self.company_b)
        self.assertNotEqual(record_a.id, record_b.id)

        visible_a = Dictionary.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).search([("code", "=", values_a["code"])])
        visible_b = Dictionary.with_user(self.manager_b).with_context(
            allowed_company_ids=[self.company_b.id]
        ).search([("code", "=", values_a["code"])])
        self.assertEqual(visible_a, record_a)
        self.assertEqual(visible_b, record_b)

        with self.assertRaises(AccessError), self.env.cr.savepoint():
            record_b.with_user(self.manager_a).with_context(
                allowed_company_ids=[self.company_a.id]
            ).write({"name": "越权修改企业 B"})

        record_a.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).write({"name": "企业 A 可维护扩展"})
        self.assertEqual(record_a.name, "企业 A 可维护扩展")
        record_a.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).unlink()
        self.assertFalse(record_a.exists())

    def test_enterprise_cost_and_stage_extensions_remain_maintainable(self):
        CostCode = self.env["project.cost.code"]
        cost_code = CostCode.with_user(self.manager_a).create({
            "name": "企业自定义成本科目",
            "code": "PC05_CUSTOM_COST",
            "type": "other",
        })
        self.assertFalse(cost_code.is_product_default)
        cost_code.with_user(self.manager_a).write({"name": "企业自定义成本科目（更新）"})
        self.assertEqual(cost_code.name, "企业自定义成本科目（更新）")
        cost_code.with_user(self.manager_a).unlink()
        self.assertFalse(cost_code.exists())

        StageRequirement = self.env["sc.project.stage.requirement.item"]
        requirement = StageRequirement.with_user(self.manager_a).create({
            "name": "企业补充阶段要求",
            "lifecycle_state": "draft",
            "required": False,
        })
        self.assertFalse(requirement.is_product_default)
        requirement.with_user(self.manager_a).write({"active": False})
        requirement.with_user(self.manager_a).unlink()
        self.assertFalse(requirement.exists())

        with self.assertRaises(AccessError), self.env.cr.savepoint():
            CostCode.with_user(self.manager_a).create({
                "name": "伪造产品科目",
                "code": "PC05_FAKE_PRODUCT",
                "type": "other",
                "is_product_default": True,
            })
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            StageRequirement.with_user(self.manager_a).create({
                "name": "伪造产品阶段要求",
                "lifecycle_state": "draft",
                "is_product_default": True,
            })

    def test_stage_requirement_consumers_see_product_and_enterprise_items(self):
        requirement = self.env["sc.project.stage.requirement.item"].with_user(
            self.manager_a
        ).create({
            "name": "企业补充办理要求",
            "lifecycle_state": "draft",
            "required": False,
        })
        visible = self.env["sc.project.stage.requirement.item"].with_user(
            self.manager_a
        ).search([
            ("active", "=", True),
            ("lifecycle_state", "=", "draft"),
        ])
        self.assertIn(requirement, visible)
        self.assertIn(
            self.env.ref(
                "smart_construction_core.sc_stage_req_draft_owner"
            ),
            visible,
        )

    def test_sequence_seeds_are_protected_from_upgrade_overwrite(self):
        sequence = self.env.ref("smart_construction_core.seq_sc_settlement_order")
        data = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "ir.sequence"),
            ("res_id", "=", sequence.id),
        ], limit=1)
        self.assertTrue(data)
        self.assertTrue(data.noupdate)
