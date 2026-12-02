# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_construction_core.services.scenario_product_declarations import (
    SCENARIO_ENABLEMENT_SCOPE_BY_KEY,
)

from ..tools import frontend_productization_fixture as fixture
from .test_business_scene_lifecycle import publish_scenarios


@tagged(
    "post_install",
    "-at_install",
    "sc_gate",
    "acceptance_business_scene_lifecycle",
)
class TestFixtureScenarioIdentity(TransactionCase):
    def test_current_scenario_choices_enable_on_a_fixture_owned_company(self):
        current_codes = set(self.env["sc.product.scenario"].sudo().with_context(
            active_test=False
        ).search([]).mapped("code"))
        business_codes = {
            code
            for code in current_codes
            if SCENARIO_ENABLEMENT_SCOPE_BY_KEY.get(code, "business.v1")
            == "business.v1"
        }
        self.assertEqual(
            set(fixture.FIXTURE_BUSINESS_SCENARIOS),
            business_codes,
        )
        self.assertTrue(all(
            scenario_code in current_codes
            for scenario_code, _menu_xmlid, _intent
            in fixture.ACCEPTANCE_SCENARIO_BINDINGS
        ))

        company = self.env.ref(
            fixture.MODULE + ".fe_company_a",
            raise_if_not_found=False,
        )
        if not company:
            company = self.env["res.company"].sudo().create({
                "name": "Fixture scenario identity company",
            })
            self.env["ir.model.data"].sudo().create({
                "module": fixture.MODULE,
                "name": "fe_company_a",
                "model": "res.company",
                "res_id": company.id,
                "noupdate": True,
            })
        with (
            patch.object(fixture, "_guard_acceptance_scope", return_value=None),
        ):
            publication = publish_scenarios(self.env)
            count = fixture._ensure_business_scenarios(self.env, (company,))
        self.assertEqual(count, len(business_codes))
        enablements = self.env["sc.scene.company.enablement"].sudo().search([
            ("company_id", "=", company.id),
        ])
        self.assertEqual(len(enablements), len(business_codes))
        self.assertTrue(all(enablements.mapped("enabled")))
        self.assertEqual(
            set(enablements.mapped("scene_key")),
            {
                "business.v1:" + code
                for code in fixture.FIXTURE_BUSINESS_SCENARIOS
            },
        )
        # Publication is a fixture prerequisite, not a property of a scene name.
        # Withdraw this transaction's real snapshot to exercise the deny path
        # even after the maintained product promotes the menu to released.
        self.env["sc.edition.release.snapshot"].sudo().browse(publication["id"]).write({
            "is_active": False,
        })
        unpublished = self.env["sc.scene.company.enablement"].sudo().create({
            "company_id": company.id,
            "scene_key": "finance.payment_ledger",
        })
        with self.assertRaises(UserError):
            unpublished.set_enabled(True)
        self.assertFalse(unpublished.enabled)
