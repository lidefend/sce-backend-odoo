# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "sc_gate", "product_system_settings")
class TestProductSystemSettings(TransactionCase):
    def _create_group_user(self, login, group_xmlid):
        company = self.env.company
        return self.env["res.users"].sudo().with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": "%s@example.test" % login,
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [self.env.ref(group_xmlid).id])],
        })

    def test_entry_uses_standard_group_and_keeps_historical_compatibility(self):
        action = self.env.ref(
            "smart_construction_core.action_sc_product_system_parameter_v1"
        )
        menu = self.env.ref(
            "smart_construction_core.menu_sc_product_system_parameter_v1"
        )
        business_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        historical_group = self.env.ref(
            "smart_construction_core.group_sc_cap_config_admin"
        )
        self.assertIn(business_group, action.groups_id)
        self.assertNotIn(historical_group, action.groups_id)
        self.assertIn(business_group, menu.groups_id)
        self.assertNotIn(historical_group, menu.groups_id)
        self.assertIn(business_group, historical_group.trans_implied_ids)

    def test_standard_and_historical_admins_can_apply_current_company_parameter(self):
        company = self.env.company
        for index, group_xmlid in enumerate((
            "smart_construction_core.group_sc_cap_business_config_admin",
            "smart_construction_core.group_sc_cap_config_admin",
        ), start=1):
            user = self._create_group_user(
                "settings_config_admin_%s" % index,
                group_xmlid,
            )
            settings = self.env["sc.product.system.settings"].with_user(
                user
            ).with_company(company).create({
                "cost_ledger_source": "purchase_order",
            })
            settings.action_apply()
            self.assertFalse(company.sc_cost_from_account_move)
            self.assertTrue(company.sc_cost_from_purchase)
            self.assertFalse(company.sc_cost_from_stock)

    def test_action_uses_allowlisted_transient_facade(self):
        action = self.env.ref("smart_construction_core.action_sc_product_system_parameter_v1")
        self.assertEqual(action.res_model, "sc.product.system.settings")
        self.assertEqual(action.view_mode, "form")
        self.assertEqual(action.view_id, self.env.ref("smart_construction_core.view_sc_product_system_settings_form_v1"))
        contract = self.env.ref("smart_construction_core.business_config_contract_product_system_settings_form_v1")
        self.assertEqual(contract.action_id, action)
        context = contract.contract_json["view_orchestration"]["context"]
        self.assertEqual(context["secret_policy"], "deployment_only")

    def test_apply_maps_one_choice_to_company_authority(self):
        settings = self.env["sc.product.system.settings"].create({"cost_ledger_source": "purchase_order"})
        settings.action_apply()
        self.assertFalse(self.env.company.sc_cost_from_account_move)
        self.assertTrue(self.env.company.sc_cost_from_purchase)
        self.assertFalse(self.env.company.sc_cost_from_stock)
        loaded = self.env["sc.product.system.settings"].default_get(["cost_ledger_source"])
        self.assertEqual(loaded["cost_ledger_source"], "purchase_order")

    def test_each_company_has_independent_cost_authority(self):
        first_company = self.env.company
        second_company = self.env["res.company"].create(
            {"name": "独立成本来源公司", "currency_id": first_company.currency_id.id}
        )
        first_company.write({
            "sc_cost_from_account_move": False,
            "sc_cost_from_purchase": True,
            "sc_cost_from_stock": False,
        })
        second_settings = self.env["sc.product.system.settings"].with_company(
            second_company
        ).create({"cost_ledger_source": "stock_move"})
        second_settings.action_apply()
        self.assertTrue(first_company.sc_cost_from_purchase)
        self.assertFalse(first_company.sc_cost_from_stock)
        self.assertTrue(second_company.sc_cost_from_stock)
        self.assertFalse(second_company.sc_cost_from_purchase)
