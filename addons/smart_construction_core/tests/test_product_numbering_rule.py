# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "sc_gate", "product_numbering_rule")
class TestProductNumberingRule(TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.business_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        self.historical_group = self.env.ref(
            "smart_construction_core.group_sc_cap_config_admin"
        )
        self.business_admin = self._create_group_user(
            "numbering_business_config_admin", self.business_group
        )
        self.historical_admin = self._create_group_user(
            "numbering_historical_config_admin", self.historical_group
        )
        self.product_sequence = self.env["ir.sequence"].sudo().create({
            "name": "测试业务编号",
            "code": "sc.test.numbering",
            "prefix": "TEST-",
            "padding": 4,
            "company_id": self.company.id,
        })
        self.second_product_sequence = self.env["ir.sequence"].sudo().create({
            "name": "测试业务编号二",
            "code": "project.test.numbering",
            "prefix": "SECOND-",
            "padding": 3,
            "company_id": self.company.id,
        })
        self.technical_sequence = self.env["ir.sequence"].sudo().create({
            "name": "测试技术编号",
            "code": "technical.test.numbering",
            "company_id": self.company.id,
        })
        self.other_company = self.env["res.company"].sudo().create({
            "name": "Numbering other company",
        })
        self.other_company_sequence = self.env["ir.sequence"].sudo().create({
            "name": "其他公司业务编号",
            "code": "sc.test.other.company",
            "prefix": "OTHER-",
            "company_id": self.other_company.id,
        })

    def _create_group_user(self, login, group):
        return self.env["res.users"].sudo().with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": "%s@example.test" % login,
            "company_id": self.company.id,
            "company_ids": [(6, 0, [self.company.id])],
            "groups_id": [(6, 0, [group.id])],
        })

    def test_entry_uses_standard_group_and_keeps_historical_compatibility(self):
        action = self.env.ref(
            "smart_construction_core.action_sc_product_numbering_rule_v1"
        )
        menu = self.env.ref(
            "smart_construction_core.menu_sc_product_numbering_rule_v1"
        )
        self.assertIn(self.business_group, action.groups_id)
        self.assertNotIn(self.historical_group, action.groups_id)
        self.assertIn(self.business_group, menu.groups_id)
        self.assertNotIn(self.historical_group, menu.groups_id)
        self.assertIn(
            self.business_group, self.historical_group.trans_implied_ids
        )

    def test_standard_and_historical_admins_read_only_product_sequences(self):
        Sequence = self.env["ir.sequence"]
        for user in (self.business_admin, self.historical_admin):
            with self.subTest(user=user.login):
                visible = Sequence.with_user(user).search([
                    ("id", "in", [
                        self.product_sequence.id,
                        self.technical_sequence.id,
                        self.other_company_sequence.id,
                    ]),
                ])
                self.assertEqual(visible, self.product_sequence)

    def test_standard_and_historical_admins_can_configure_permitted_fields(self):
        for index, user in enumerate(
            (self.business_admin, self.historical_admin), start=1
        ):
            with self.subTest(user=user.login):
                self.product_sequence.with_user(user).write({
                    "prefix": "USER-%s-" % index,
                    "suffix": "-%s" % index,
                    "padding": 5,
                    "number_increment": 2,
                    "number_next_actual": 7 + index,
                })
                self.assertEqual(self.product_sequence.prefix, "USER-%s-" % index)
                self.assertEqual(self.product_sequence.suffix, "-%s" % index)
                self.assertEqual(self.product_sequence.padding, 5)
                self.assertEqual(self.product_sequence.number_increment, 2)
                self.assertEqual(
                    self.product_sequence.number_next_actual, 7 + index
                )

    def test_direct_rpc_rejects_protected_fields_and_non_product_sequences(self):
        Sequence = self.env["ir.sequence"]
        for user in (self.business_admin, self.historical_admin):
            with self.subTest(user=user.login):
                for field_name, value in (
                    ("name", "越权修改名称"),
                    ("code", "sc.forbidden.numbering"),
                    ("company_id", self.company.id),
                ):
                    with self.assertRaises(AccessError), self.env.cr.savepoint():
                        self.product_sequence.with_user(user).write({
                            field_name: value,
                        })
                self.assertEqual(self.product_sequence.code, "sc.test.numbering")

                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    self.technical_sequence.with_user(user).write({
                        "prefix": "FORBIDDEN-",
                    })
                self.assertFalse(self.technical_sequence.prefix)

                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    Sequence.with_user(user).create({
                        "name": "直接创建编码规则",
                        "code": "sc.direct.create",
                    })
                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    self.product_sequence.with_user(user).unlink()
                self.assertTrue(self.product_sequence.exists())

    def test_batch_and_cross_company_writes_cannot_escape_boundaries(self):
        Sequence = self.env["ir.sequence"]
        for user in (self.business_admin, self.historical_admin):
            with self.subTest(user=user.login):
                sequences = Sequence.with_user(user).browse([
                    self.product_sequence.id,
                    self.second_product_sequence.id,
                ])
                sequences.write({"suffix": "-BATCH"})
                self.assertEqual(self.product_sequence.suffix, "-BATCH")
                self.assertEqual(self.second_product_sequence.suffix, "-BATCH")

                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    Sequence.with_user(user).browse([
                        self.product_sequence.id,
                        self.technical_sequence.id,
                    ]).write({"prefix": "MIXED-"})
                self.assertEqual(self.product_sequence.prefix, "TEST-")

                with self.assertRaises(AccessError), self.env.cr.savepoint():
                    self.other_company_sequence.with_user(user).write({
                        "prefix": "CROSS-",
                    })
                self.assertEqual(self.other_company_sequence.prefix, "OTHER-")

    def test_action_and_contract_keep_the_numbering_route(self):
        action = self.env.ref(
            "smart_construction_core.action_sc_product_numbering_rule_v1"
        )
        self.assertEqual(action.res_model, "ir.sequence")
        self.assertIn("sc_product_configurable", action.domain)
        contract = self.env.ref(
            "smart_construction_core.business_config_contract_product_numbering_rule_form_v1"
        )
        self.assertEqual(contract.action_id, action)
