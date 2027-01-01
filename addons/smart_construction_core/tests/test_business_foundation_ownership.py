# -*- coding: utf-8 -*-
import importlib.util
from pathlib import Path

from odoo import Command
from odoo.exceptions import AccessError
from odoo.modules.module import get_module_path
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
        Role = cls.env["sc.business.role"].sudo()
        cls.role_a = Role.create({
            "name": "PC-05 项目经理 A",
            "code": "pc05_pm",
            "company_id": cls.company_a.id,
        })
        cls.role_b = Role.create({
            "name": "PC-05 项目经理 B",
            "code": "pc05_pm",
            "company_id": cls.company_b.id,
        })
        cls.role_a_other = Role.create({
            "name": "PC-05 质量经理 A",
            "code": "pc05_qm",
            "company_id": cls.company_a.id,
        })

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

    def test_enterprise_role_dictionary_scope_is_company_owned(self):
        Dictionary = self.env["sc.dictionary"]
        role_a = Dictionary.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).create({
            "name": "企业 A 项目经理入口",
            "code": "PC05_ROLE_SCOPE_ENTRY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": "pc05_pm",
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })
        role_b = Dictionary.with_user(self.manager_b).with_context(
            allowed_company_ids=[self.company_b.id]
        ).create({
            "name": "企业 B 项目经理入口",
            "code": "PC05_ROLE_SCOPE_ENTRY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": "pc05_pm",
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })
        same_role_other = Dictionary.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).create({
            "name": "企业 A 质量经理入口",
            "code": "PC05_ROLE_SCOPE_ENTRY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": "pc05_qm",
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })

        self.assertEqual(role_a.company_id, self.company_a)
        self.assertEqual(role_b.company_id, self.company_b)
        self.assertEqual(same_role_other.company_id, self.company_a)
        self.assertNotEqual(role_a.id, role_b.id)
        self.assertEqual(
            role_a,
            Dictionary.with_user(self.manager_a).with_context(
                allowed_company_ids=[self.company_a.id]
            ).search([
                ("code", "=", "PC05_ROLE_SCOPE_ENTRY"),
                ("company_id", "=", self.company_a.id),
                ("scope_type", "=", "role"),
                ("scope_ref", "=", "pc05_pm"),
            ]),
        )
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            role_b.with_user(self.manager_a).with_context(
                allowed_company_ids=[self.company_a.id]
            ).write({"name": "越权修改企业 B 角色入口"})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            Dictionary.with_user(self.manager_a).with_context(
                allowed_company_ids=[self.company_a.id]
            ).create({
                "name": "不存在的角色入口",
                "code": "PC05_UNKNOWN_ROLE",
                "type": "role_entry",
                "scope_type": "role",
                "scope_ref": "missing_role",
                "value_json": {"entry_type": "menu"},
            })
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            Dictionary.with_user(self.manager_a).with_context(
                allowed_company_ids=[self.company_a.id]
            ).create({
                "name": "越权归属公司角色入口",
                "code": "PC05_FOREIGN_COMPANY_ROLE",
                "type": "role_entry",
                "scope_type": "role",
                "scope_ref": "pc05_pm",
                "company_id": self.company_b.id,
                "value_json": {"entry_type": "menu"},
            })

        role_a.with_user(self.manager_a).with_context(
            allowed_company_ids=[self.company_a.id]
        ).write({"name": "企业 A 项目经理入口（更新）"})
        self.assertEqual(role_a.name, "企业 A 项目经理入口（更新）")

    def test_unowned_enterprise_dictionary_remains_product_maintenance_only(self):
        Dictionary = self.env["sc.dictionary"].sudo()
        unowned = Dictionary.create({
            "name": "归属待核实角色字典",
            "code": "PC05_UNOWNED_ENTERPRISE_DICTIONARY",
            "type": "role_entry",
            "scope_type": "role",
            "scope_ref": self.role_a.code,
            "company_id": self.company_a.id,
            "value_json": {"entry_type": "menu", "is_enabled": True},
        })
        self.env.cr.execute(
            "UPDATE sc_dictionary SET company_id = NULL WHERE id = %s",
            (unowned.id,),
        )
        unowned.invalidate_recordset(["company_id"])
        shipped_global = self.env.ref(
            "smart_construction_core.seed_dict_doc_type_drawing"
        )

        for manager, company in (
            (self.manager_a, self.company_a),
            (self.manager_b, self.company_b),
        ):
            with self.subTest(company=company.name):
                visible = self.env["sc.dictionary"].with_user(manager).with_context(
                    allowed_company_ids=[company.id]
                )
                self.assertFalse(visible.search([("id", "=", unowned.id)]))
                self.assertTrue(visible.search([("id", "=", shipped_global.id)]))
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    unowned.with_user(manager).with_context(
                        allowed_company_ids=[company.id]
                    ).write({"name": "企业尝试认领"})
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    unowned.with_user(manager).with_context(
                        allowed_company_ids=[company.id]
                    ).unlink()

        unowned.invalidate_recordset(["company_id", "name"])
        self.assertFalse(unowned.company_id)
        self.assertEqual(unowned.name, "归属待核实角色字典")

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

    def test_upgrade_inventory_matches_product_and_sequence_identities(self):
        migration_path = (
            Path(get_module_path("smart_construction_core"))
            / "migrations"
            / "17.0.0.205"
            / "post-migrate.py"
        )
        spec = importlib.util.spec_from_file_location(
            "pc05_post_migrate",
            migration_path,
        )
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)

        Identity = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "in", list(migration.PRODUCT_CONFIG_XMLIDS)),
        ])
        for model_name, expected_xmlids in migration.PRODUCT_CONFIG_XMLIDS.items():
            with self.subTest(model=model_name):
                rows = Identity.filtered(lambda row: row.model == model_name)
                self.assertEqual(set(rows.mapped("name")), set(expected_xmlids))
                self.assertTrue(
                    all(
                        self.env[model_name].sudo().browse(row.res_id).is_product_default
                        for row in rows
                    )
                )

        sequence_rows = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "ir.sequence"),
        ])
        self.assertEqual(len(migration.PRODUCT_SEQUENCE_XMLIDS), 53)
        self.assertEqual(
            set(sequence_rows.mapped("name")),
            set(migration.PRODUCT_SEQUENCE_XMLIDS),
        )
        self.assertTrue(all(sequence_rows.mapped("noupdate")))
