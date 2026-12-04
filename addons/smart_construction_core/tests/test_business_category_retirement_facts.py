# -*- coding: utf-8 -*-
"""Product-fact reconciliation for the retired business-category surface."""
from __future__ import annotations

import json

from odoo.tools.safe_eval import safe_eval
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "sc_gate")
class TestBusinessCategoryRetirementFacts(TransactionCase):
    BUSINESS_MODELS = (
        "construction.contract",
        "sc.expense.claim",
        "sc.financing.loan",
        "sc.fund.account.operation",
        "sc.invoice.registration",
        "sc.material.acceptance",
        "sc.material.inbound",
        "sc.material.outbound",
        "sc.material.rfq",
        "sc.material.settlement",
        "payment.request",
        "sc.payment.execution",
        "sc.receipt.income",
        "sc.self.funding.registration",
        "sc.settlement.order",
        "sc.tax.deduction.registration",
    )
    ACTION_DOMAINS = {
        "smart_construction_core.action_sc_expense_claim_reimbursement_request": [
            ("handling_kind", "=", "expense_reimbursement"),
        ],
        "smart_construction_core.action_sc_expense_claim_project": [
            ("handling_kind", "=", "project_expense"),
        ],
        "smart_construction_core.action_sc_expense_claim_deduction_bill": [
            ("handling_kind", "=", "deduction_bill"),
        ],
        "smart_construction_core.action_sc_expense_claim_deduction_paid": [
            ("handling_kind", "=", "deduction_paid"),
        ],
        "smart_construction_core.action_sc_expense_claim_repayment_registration": [
            ("handling_kind", "=", "repayment_registration"),
        ],
        "smart_construction_core.action_sc_receipt_income_engineering_progress": [
            ("income_category", "=", "工程进度款收入"),
        ],
        "smart_construction_core.action_sc_payment_execution_partner_payment": [
            ("source_kind", "=", "actual_outflow"),
            ("payment_family", "=", "往来单位付款"),
        ],
        "smart_construction_core.action_sc_self_funding_registration_refund": [
            ("funding_type", "=", "refund"),
        ],
        "smart_construction_core.action_construction_contract_income_execution": [
            ("type", "=", "out"),
        ],
        "smart_construction_core.action_sc_settlement_order_expense": [
            ("settlement_type", "=", "out"),
        ],
    }
    SCENARIO_ENTRY_FIELDS = {
        "scenario_id",
        "menu_id",
        "menu_xmlid",
        "intent",
        "sequence",
        "center_key",
        "center_name",
        "center_sequence",
    }

    @staticmethod
    def _domain(value):
        parsed = safe_eval(value or "[]") if isinstance(value, str) else value
        return [tuple(row) for row in (parsed or []) if isinstance(row, (list, tuple))]

    def test_category_model_menu_action_and_fields_are_absent(self):
        self.assertNotIn("sc.business.category", self.env.registry.models)
        category_data = self.env["ir.model.data"].sudo().search([
            ("model", "=", "sc.business.category"),
        ])
        self.assertFalse(category_data)
        retired_xmlids = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            "|",
            ("name", "=", "menu_sc_business_category"),
            ("name", "=", "action_sc_business_category"),
        ])
        self.assertFalse(retired_xmlids)
        for model_name in self.BUSINESS_MODELS:
            if model_name not in self.env:
                continue
            self.assertNotIn("business_category_id", self.env[model_name]._fields, model_name)
            self.assertFalse(
                self.env["ir.model.fields"].sudo().search_count([
                    ("model", "=", model_name),
                    ("name", "=", "business_category_id"),
                ]),
                model_name,
            )

    def test_handling_actions_publish_native_distinguishing_facts(self):
        for xmlid, expected in self.ACTION_DOMAINS.items():
            action = self.env.ref(xmlid, raise_if_not_found=False)
            self.assertTrue(action, xmlid)
            domain = self._domain(action.domain)
            for predicate in expected:
                self.assertIn(predicate, domain, (xmlid, domain))

    def test_scenario_entries_are_references_not_policy_sources(self):
        from odoo.addons.smart_construction_core.services.product_menu_source import (
            SOURCE_PATH,
        )

        Entry = self.env["sc.product.scenario.entry"].sudo()
        self.assertTrue(Entry.search_count([]), "fresh install must seed scenario entries")
        self.assertTrue(self.SCENARIO_ENTRY_FIELDS.issubset(Entry._fields))
        retired_or_policy_fields = {
            "business_category_id",
            "form_policy_json",
            "default_values",
            "attachment_policy",
            "approval_policy",
            "visibility_policy",
            "permission_policy",
            "route_policy",
            "action_xmlid",
            "model",
        }
        self.assertFalse(retired_or_policy_fields & set(Entry._fields))
        menu_source = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))
        declared_scene_entries = {
            str(entry.get("menu_xmlid") or "").strip()
            for entry in menu_source.get("entries") or []
            if entry.get("entry_target_policy") == "scene_entry"
            and str(entry.get("target_scene_key") or "").strip()
        }
        for menu_xmlid in declared_scene_entries:
            self.assertTrue(
                self.env.ref(menu_xmlid, raise_if_not_found=False),
                menu_xmlid,
            )
        actionless_menu_xmlids = set()
        for entry in Entry.search([]):
            self.assertTrue(entry.scenario_id)
            self.assertTrue(entry.menu_id)
            menu_xmlid = entry.menu_xmlid or next(
                iter(entry.menu_id.get_external_id().values()),
                "",
            )
            self.assertTrue(menu_xmlid, entry.display_name)
            if entry.menu_id.action:
                self.assertTrue(entry.menu_id.action.res_model, menu_xmlid)
                self.assertIn(entry.menu_id.action.res_model, self.env, menu_xmlid)
            else:
                actionless_menu_xmlids.add(menu_xmlid)
                self.assertIn(menu_xmlid, declared_scene_entries)
        self.assertEqual(
            actionless_menu_xmlids,
            {"smart_construction_core.menu_sc_workspace_home"},
        )

    def test_prepared_scenario_surface_matches_persisted_database_facts(self):
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
            load_surface,
        )

        surface = load_surface()
        Entry = self.env["sc.product.scenario.entry"].sudo()
        Scenario = self.env["sc.product.scenario"].sudo()
        for scenario in surface.get("scenarios") or []:
            code = str(scenario.get("key") or "").strip()
            record = Scenario.search([("code", "=", code)], limit=1)
            self.assertTrue(record, code)
            bindings = scenario.get("bindings")
            if isinstance(bindings, list) and bindings:
                menu_xmlids = [
                    str(row.get("menu_key") or "").strip()
                    for row in bindings
                    if isinstance(row, dict)
                ]
            else:
                menu_xmlids = [
                    str(menu_xmlid or "").strip()
                    for values in (scenario.get("intents") or {}).values()
                    for menu_xmlid in values or []
                ]
            expected_menus = {
                self.env.ref(menu_xmlid).id
                for menu_xmlid in menu_xmlids
                if menu_xmlid
            }
            self.assertEqual(
                set(Entry.search([
                    ("scenario_id", "=", record.id),
                ]).mapped("menu_id").ids),
                expected_menus,
                code,
            )

    def test_form_contracts_do_not_reintroduce_category_authority(self):
        contracts = self.env["ui.business.config.contract"].sudo().search([])
        self.assertTrue(contracts, "fresh install must carry product form contracts")
        for contract in contracts:
            payload = json.dumps(contract.contract_json or {}, ensure_ascii=False)
            for token in (
                "sc.business.category",
                "business_category_id",
                "business_category_code",
                "business_category_options",
            ):
                self.assertNotIn(token, payload, contract.display_name)
