# -*- coding: utf-8 -*-
import base64

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import tagged
from .business_case import BusinessTransactionCase
from .material_stock_fixtures import protected_material_storage, receive_project_material
from .safety_disclosure_project_scope import assert_safety_disclosure_project_scope

from odoo.addons.smart_construction_core.models.support.state_machine import ScStateMachine


@tagged("post_install", "-at_install", "sc_gate", "p0_state")
class TestP0StateClosure(BusinessTransactionCase):
    approval_models = ("sc.general.contract", "project.material.plan", "construction.contract", "payment.request", "sc.settlement.order", "purchase.order", "sc.expense.claim")

    def setUp(self):
        super().setUp()
        self.env.user.groups_id = [(4, self.env.ref("smart_construction_core.group_sc_cap_project_manager").id)]
        self.company = self.env.company
        self.uom_unit = self.env.ref("uom.product_uom_unit")

    def _approved_payment_fixture(self, values):
        """Prepare the preceding request through its real submission/approval path."""
        values = dict(values, state="draft")
        project = self.env["project.project"].browse(values["project_id"])
        partner = self.env["res.partner"].browse(values["partner_id"])
        if not values.get("contract_id") and not values.get("settlement_id"):
            contract = self._create_income_contract(project, partner) if values["type"] == "receive" else self._create_contract(project, partner)
            values["contract_id"] = contract.id
        request = self.env["payment.request"].create(values)
        reviewer = self._create_finance_user("synthetic_request_reviewer_%s" % request.id)
        self.env.ref("smart_construction_core.group_sc_cap_executive_approver").write({"users": [(4, reviewer.id)]})
        request.action_submit()
        if request.state == "submit":
            self._complete_tier_validation(request, reviewer)
        self.assertEqual(request.state, "approved")
        return request

    def _complete_tier_validation(self, record, user):
        reviewer_groups = record.review_ids.mapped("reviewer_group_id")
        reviewer_groups.sudo().write({"users": [(4, user.id)]})
        for _step in range(8):
            candidate = record.with_user(user)
            candidate.invalidate_recordset()
            if candidate.validation_status == "validated":
                break
            self.assertTrue(candidate.can_review, "test approver must own the next tier")
            candidate.validate_tier()
        record.invalidate_recordset()
        self.assertEqual(record.validation_status, "validated")

    def _create_project(self, name, with_boq=False):
        owner = self._create_partner(f"{name} Owner")
        project = self.env["project.project"].create(
            {
                "name": name,
                "company_id": self.company.id,
                "owner_id": owner.id,
                "manager_id": self.env.user.id,
                "location": "Test Location",
            }
        )
        if with_boq:
            version = self.env["project.boq.version"].create(
                {
                    "name": f"{name} BOQ V1",
                    "code": "V1",
                    "project_id": project.id,
                    "source_type": "contract",
                }
            )
            self.env["project.boq.line"].create(
                {
                    "project_id": project.id,
                    "version_id": version.id,
                    "code": "BOQ-001",
                    "name": "BOQ Item",
                    "uom_id": self.uom_unit.id,
                    "quantity": 10.0,
                    "price": 1.0,
                }
            )
            version.action_validate()
            version.action_publish()
        return project

    def _create_partner(self, name="P0 Partner"):
        return self.env["res.partner"].create({"name": name})

    def _create_tax(self, name="P0 VAT 9%", tax_use="purchase"):
        group = self.env["account.tax.group"].create({"name": "Synthetic VAT", "company_id": self.company.id, "country_id": self.env.ref("base.cn").id})
        return self.env["account.tax"].create(
            {
                "name": name,
                "amount": 9.0,
                "amount_type": "percent",
                "type_tax_use": tax_use,
                "price_include": False,
                "tax_group_id": group.id,
                "country_id": self.env.ref("base.cn").id,
                "company_id": self.company.id,
            }
        )

    def _create_contract(self, project, partner):
        tax = self._create_tax()
        return self.env["construction.contract"].create(
            {
                "subject": "P0 Contract",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner.id,
                "tax_id": tax.id,
            }
        )

    def _create_income_contract(self, project, partner):
        tax = self._create_tax("P0 Output VAT 9%", tax_use="sale")
        return self.env["construction.contract"].create(
            {
                "subject": "P0 Income Contract",
                "type": "out",
                "project_id": project.id,
                "partner_id": partner.id,
                "tax_id": tax.id,
            }
        )

    def _create_finance_user(self, login="p0_finance_user_state_closure"):
        finance_group = self.env.ref("smart_construction_core.group_sc_cap_finance_user")
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": "P0 Finance User",
                "login": login,
                "company_id": self.company.id,
                "company_ids": [(6, 0, [self.company.id])],
                "groups_id": [(6, 0, [finance_group.id])],
                "email": f"{login}@test.local",
            }
        )

    def _create_finance_manager(self, login="p0_finance_manager_state_closure"):
        finance_group = self.env.ref("smart_construction_core.group_sc_cap_finance_manager")
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": "P0 Finance Manager",
                "login": login,
                "company_id": self.company.id,
                "company_ids": [(6, 0, [self.company.id])],
                "groups_id": [(6, 0, [finance_group.id])],
                "email": f"{login}@test.local",
            }
        )

    def _create_material_manager(self, login="p0_material_manager_state_closure"):
        material_group = self.env.ref("smart_construction_core.group_sc_cap_material_manager")
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": "P0 Material Manager",
                "login": login,
                "company_id": self.company.id,
                "company_ids": [(6, 0, [self.company.id])],
                "groups_id": [(6, 0, [material_group.id])],
                "email": f"{login}@test.local",
            }
        )

    def _create_material_catalog(self, name="P0 Material Catalog"):
        return self.env["sc.material.catalog"].create(
            {
                "name": name,
                "code": name.replace(" ", "-").upper(),
                "company_id": self.company.id,
                "spec_model": "P0-SPEC",
                "uom_id": self.uom_unit.id,
            }
        )

    def _create_purchase_order(self, partner):
        product = self.env["product.product"].create(
            {
                "name": "P0 PO Product",
                "type": "service",
                "uom_id": self.uom_unit.id,
                "uom_po_id": self.uom_unit.id,
            }
        )
        po = self.env["purchase.order"].create(
            {
                "partner_id": partner.id,
                "state": "purchase",
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "name": product.name,
                            "product_id": product.id,
                            "product_qty": 1.0,
                            "product_uom": self.uom_unit.id,
                            "price_unit": 1.0,
                            "date_planned": fields.Datetime.now(),
                        },
                    )
                ],
            }
        )
        return po

    def _enable_funding(self, project, cap=1000.0):
        project.write({"funding_enabled": True})
        baseline = self.env["project.funding.baseline"].create({
            "project_id": project.id, "total_amount": cap,
            "period_start": "2020-01-01", "period_end": "2099-12-31",
            "line_ids": [(0, 0, {"name": "综合资金计划", "planned_amount": cap})],
        })
        baseline.action_activate()

    def _create_settlement_order(
        self, project, partner, contract, amount=100.0, state="approve", purchase_orders=None
    ):
        vals = {
            "project_id": project.id,
            "partner_id": partner.id,
            "contract_id": contract.id,
            "settlement_type": "out",
            "line_ids": [(0, 0, {"name": "P0 Line", "qty": 1.0, "price_unit": amount})],
        }
        purchase_orders = purchase_orders or self.env["purchase.order"]
        if purchase_orders:
            vals["purchase_order_ids"] = [(6, 0, purchase_orders.ids)]
        settlement = self.env["sc.settlement.order"].create(vals)
        if state != "draft":
            settlement._write_lifecycle(state)
        return settlement

    def _attach_dummy(self, record, name="test.pdf"):
        attachment = self.env["ir.attachment"].create(
            {
                "name": name,
                "type": "binary",
                "datas": base64.b64encode(b"test").decode("ascii"),
                "res_model": record._name,
                "res_id": record.id,
                "mimetype": "application/pdf",
            }
        )
        field = record._fields.get("attachment_ids")
        if field is not None and field.type == "many2many":
            record.write({"attachment_ids": [(4, attachment.id)]})
        return attachment

    def _create_settlement(self, project, partner, state="confirmed"):
        return self.env["project.settlement"].with_context(
            allow_legacy_settlement_write=True
        ).create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "amount": 100.0,
                "state": state,
            }
        )

    def test_project_lifecycle_without_boq_is_advisory(self):
        project = self._create_project("P0 Project No BOQ")
        project.action_sc_submit()
        project.action_set_lifecycle_state("in_progress")
        self.assertEqual(project.lifecycle_state, "in_progress")
        self.assertIn("建议后续导入工程量清单", project.lifecycle_advisory)

    def test_project_lifecycle_blocked_by_settlement(self):
        project = self._create_project("P0 Project Settlement", with_boq=True)
        partner = self._create_partner()
        self._create_settlement(project, partner, state="confirmed")
        with self.assertRaises(UserError):
            project.action_set_lifecycle_state("warranty")

    def test_project_lifecycle_blocked_by_payment(self):
        project = self._create_project("P0 Project Payment", with_boq=True)
        partner = self._create_partner("P0 Payee")
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        purchase_order = self._create_purchase_order(partner)
        settlement = self._create_settlement_order(
            project,
            partner,
            contract,
            amount=100.0,
            state="approve",
            purchase_orders=purchase_order,
        )

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "draft",
            }
        )
        self._attach_dummy(pr)
        finance_user = self._create_finance_user()
        project.sudo().message_subscribe(partner_ids=[finance_user.partner_id.id])
        pr.with_user(finance_user).action_submit()
        self.assertEqual(pr.state, "submit")
        with self.assertRaises(UserError):
            project.action_set_lifecycle_state("warranty")

    def test_payment_settlement_not_approved_can_be_approved_with_advisory(self):
        project = self._create_project("P0 Project Settle State", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="draft")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Draft Settle",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "draft",
            }
        )
        finance_user = self._create_finance_user("p0_finance_user_settle_state")
        finance_manager = self._create_finance_manager("p0_finance_manager_settle_state")
        project.message_subscribe(partner_ids=finance_user.partner_id.ids)
        pr.with_user(finance_user).action_submit()
        self._complete_tier_validation(pr, finance_manager)
        pr.invalidate_recordset()
        self.assertEqual(pr.state, "approved")

    def test_payment_overpay_can_be_approved_with_advisory(self):
        project = self._create_project("P0 Project Overpay", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Overpay",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 200.0,
                "state": "draft",
            }
        )
        finance_user = self._create_finance_user("p0_finance_user_overpay")
        finance_manager = self._create_finance_manager("p0_finance_manager_overpay")
        project.message_subscribe(partner_ids=finance_user.partner_id.ids)
        pr.with_user(finance_user).action_submit()
        self._complete_tier_validation(pr, finance_manager)
        pr.invalidate_recordset()
        self.assertEqual(pr.state, "approved")

    def test_payment_action_set_approved_closes_validated_approval(self):
        project = self._create_project("P0 Project Set Approved", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Set Approved",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "draft",
            }
        )
        finance_user = self._create_finance_user("p0_finance_user_set_approved")
        finance_manager = self._create_finance_manager("p0_finance_manager_set_approved")
        project.message_subscribe(partner_ids=finance_user.partner_id.ids)
        pr.with_user(finance_user).action_submit()
        self._complete_tier_validation(pr, finance_manager)
        pr.invalidate_recordset()
        # A real validated review chain, not a manually assembled state, is the
        # precondition the historical delegate now requires.
        self.assertTrue(pr.review_ids)
        self.assertEqual(pr.validation_status, "validated")
        self.assertEqual(pr.state, "approved")
        pr.action_set_approved()
        pr.invalidate_recordset()
        self.assertEqual(pr.state, "approved")

    def test_payment_execution_paid_closes_payment_request(self):
        project = self._create_project("P0 Project Payment Execution", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")
        finance_manager = self._create_finance_manager("p0_finance_manager_payment_execution")

        pr = self._approved_payment_fixture(
            {
                "name": "P0 PR Payment Execution",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "approved",
                "payment_account_name": "收款户名",
                "payment_bank_name": "收款开户行",
                "payment_account_no": "R-001",
                "legacy_payment_account_name": "付款户名",
                "legacy_payment_account_no": "P-001",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s, validation_status=%s WHERE id=%s",
            ("approved", "validated", pr.id),
        )
        execution = self.env["sc.payment.execution"].sudo().create(
            {
                "payment_request_id": pr.id,
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "planned_amount": 10.0,
                "paid_amount": 10.0,
            }
        )
        self.env.cr.execute(
            "UPDATE sc_payment_execution SET state=%s, validation_status=%s WHERE id=%s",
            ("confirmed", "validated", execution.id),
        )
        pr.invalidate_recordset()
        execution.invalidate_recordset()

        execution.with_user(finance_manager).action_paid()
        pr.invalidate_recordset()
        execution.invalidate_recordset()
        ledger = self.env["payment.ledger"].search([("payment_request_id", "=", pr.id)])

        self.assertEqual(execution.state, "paid")
        self.assertEqual(pr.state, "done")
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger.amount, 10.0)

    def test_payment_execution_values_from_payment_request(self):
        project = self._create_project("P0 Project Payment Execution Values", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Payment Execution Values",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 88.0,
                "payment_account_name": "收款户名A",
                "payment_bank_name": "收款开户行A",
                "payment_account_no": "R-001",
                "legacy_payment_account_name": "付款户名A",
                "legacy_payment_account_no": "P-001",
                "note": "付款申请备注",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s WHERE id=%s",
            ("approved", pr.id),
        )
        pr.invalidate_recordset(["state"])

        values = self.env["sc.payment.execution"].sudo()._payment_request_values(pr)
        self.assertEqual(values["source_kind"], "actual_outflow")
        self.assertEqual(values["payment_family"], "往来单位付款")
        self.assertEqual(values["project_id"], project.id)
        self.assertEqual(values["partner_id"], partner.id)
        self.assertEqual(values["contract_id"], contract.id)
        self.assertEqual(values["payment_request_id"], pr.id)
        self.assertEqual(values["planned_amount"], 88.0)
        self.assertEqual(values["paid_amount"], 88.0)
        self.assertEqual(values["receipt_account_name"], "收款户名A")
        self.assertEqual(values["receipt_bank_name"], "收款开户行A")
        self.assertEqual(values["receipt_account_no"], "R-001")
        self.assertEqual(values["payment_account_name"], "付款户名A")
        self.assertEqual(values["payment_account_no"], "P-001")
        self.assertEqual(values["note"], "付款申请备注")

        action = pr.action_create_payment_execution()
        context = action["context"]
        self.assertEqual(context["default_source_kind"], "actual_outflow")
        self.assertEqual(context["default_payment_family"], "往来单位付款")
        self.assertEqual(context["default_receipt_account_name"], "收款户名A")
        self.assertEqual(context["default_receipt_account_no"], "R-001")
        self.assertEqual(context["default_payment_account_name"], "付款户名A")
        self.assertEqual(context["default_payment_account_no"], "P-001")

    def test_payment_request_display_name_is_business_friendly(self):
        project = self._create_project("P0 Project Payment Request Display", with_boq=True)
        partner = self._create_partner("P0 Payee Display")
        contract = self._create_contract(project, partner)

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "PR-DISPLAY-001",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 12345.67,
                "actual_payee_unit": "实际收款单位A",
            }
        )

        self.assertIn("付款申请", pr.display_name)
        self.assertIn(project.name, pr.display_name)
        self.assertIn("实际收款单位A", pr.display_name)
        self.assertNotIn("12,345.67", pr.display_name)
        self.assertIn("PR-DISPLAY-001", pr.display_name)

    def test_settlement_order_display_name_is_business_friendly(self):
        project = self._create_project("P0 Project Settlement Display", with_boq=True)
        partner = self._create_partner("P0 Settlement Partner Display")
        contract = self._create_contract(project, partner)
        settlement = self._create_settlement_order(project, partner, contract, amount=188.0, state="approve")

        self.assertIn("结算", settlement.display_name)
        self.assertIn(project.name, settlement.display_name)
        self.assertIn(partner.name, settlement.display_name)
        self.assertIn("P0 Contract", settlement.display_name)
        self.assertNotIn("188.00", settlement.display_name)
        self.assertIn(settlement.name, settlement.display_name)

        search_result = self.env["sc.settlement.order"].name_search(project.name, [], "ilike", 5)
        self.assertIn((settlement.id, settlement.display_name), search_result)

    def test_payment_request_defaults_from_partner_and_settlement(self):
        project = self._create_project("P0 Project Payment Request Defaults", with_boq=True)
        partner = self._create_partner("P0 Payee Defaults")
        partner.write(
            {
                "sc_account_name": "默认收款户名",
                "sc_bank_name": "默认收款开户行",
                "sc_bank_account": "R-DEFAULT-001",
            }
        )
        contract = self._create_contract(project, partner)
        settlement = self._create_settlement_order(project, partner, contract, amount=188.0, state="approve")

        values = self.env["payment.request"].sudo()._basis_payment_request_values(
            {"type": "pay", "settlement_id": settlement.id}
        )
        self.assertEqual(values["project_id"], project.id)
        self.assertEqual(values["partner_id"], partner.id)
        self.assertEqual(values["contract_id"], contract.id)
        self.assertEqual(values["amount"], 188.0)
        self.assertEqual(values["actual_payee_unit"], "P0 Payee Defaults")
        self.assertEqual(values["payment_account_name"], "默认收款户名")
        self.assertEqual(values["payment_bank_name"], "默认收款开户行")
        self.assertEqual(values["payment_account_no"], "R-DEFAULT-001")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Defaults",
                "type": "pay",
                "settlement_id": settlement.id,
            }
        )
        self.assertEqual(pr.project_id, project)
        self.assertEqual(pr.partner_id, partner)
        self.assertEqual(pr.contract_id, contract)
        self.assertEqual(pr.amount, 188.0)
        self.assertEqual(pr.payment_account_no, "R-DEFAULT-001")

    def test_payment_request_settlement_uses_settlement_unit_as_effective_partner(self):
        project = self._create_project("P0 Project Payment Settlement Unit", with_boq=True)
        contract_partner = self._create_partner("P0 Contract Partner")
        settlement_unit = self._create_partner("P0 Settlement Unit")
        other_partner = self._create_partner("P0 Other Partner")
        contract = self._create_contract(project, contract_partner)
        settlement = self._create_settlement_order(
            project, contract_partner, contract, amount=188.0, state="draft"
        )
        settlement.write({"settlement_unit_id": settlement_unit.id})
        settlement._write_lifecycle("approve")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Settlement Unit",
                "type": "pay",
                "settlement_id": settlement.id,
            }
        )

        self.assertEqual(pr.project_id, project)
        self.assertEqual(pr.contract_id, contract)
        self.assertEqual(pr.partner_id, settlement_unit)

        draft = self.env["payment.request"].new(
            {
                "type": "pay",
                "project_id": project.id,
                "partner_id": other_partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
            }
        )
        draft._onchange_type_set_contract_domain()
        self.assertFalse(draft.settlement_id)

    def test_payment_request_settlement_domain_follows_project_and_contract(self):
        project = self._create_project("P0 Project Payment Settlement Domain", with_boq=True)
        partner_a = self._create_partner("P0 Settlement Domain Partner A")
        partner_b = self._create_partner("P0 Settlement Domain Partner B")
        tax = self._create_tax("P0 VAT Settlement Domain")
        contract_a = self.env["construction.contract"].create(
            {
                "subject": "P0 Contract Settlement Domain A",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner_a.id,
                "tax_id": tax.id,
            }
        )
        contract_b = self.env["construction.contract"].create(
            {
                "subject": "P0 Contract Settlement Domain B",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner_b.id,
                "tax_id": tax.id,
            }
        )
        settlement_a = self._create_settlement_order(project, partner_a, contract_a, amount=100.0, state="approve")
        settlement_b = self._create_settlement_order(project, partner_b, contract_b, amount=200.0, state="approve")

        draft = self.env["payment.request"].new(
            {
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner_a.id,
                "contract_id": contract_a.id,
                "settlement_id": settlement_b.id,
            }
        )
        result = draft._onchange_type_set_contract_domain()

        self.assertFalse(draft.settlement_id)
        settlement_domain = result["domain"]["settlement_id"]
        self.assertIn(("project_id", "=", project.id), settlement_domain)
        self.assertIn(("contract_id", "=", contract_a.id), settlement_domain)
        candidates = self.env["sc.settlement.order"].search(settlement_domain)
        self.assertIn(settlement_a, candidates)
        self.assertNotIn(settlement_b, candidates)

    def test_receipt_income_received_closes_receive_request(self):
        project = self._create_project("P0 Project Receipt Income", with_boq=True)
        partner = self._create_partner()
        contract = self._create_income_contract(project, partner)

        pr = self._approved_payment_fixture(
            {
                "name": "P0 Receive Request",
                "type": "receive",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 10.0,
                "state": "approved",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s, validation_status=%s WHERE id=%s",
            ("approved", "validated", pr.id),
        )
        receipt = self.env["sc.receipt.income"].sudo().create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "payment_request_id": pr.id,
                "amount": 10.0,
                "currency_id": pr.currency_id.id,
            }
        )
        pr.invalidate_recordset()

        receipt.action_confirm()
        receipt.action_received()
        pr.invalidate_recordset()
        receipt.invalidate_recordset()
        treasury_ledger = self.env["sc.treasury.ledger"].search([("payment_request_id", "=", pr.id)])

        self.assertEqual(receipt.state, "received")
        self.assertEqual(pr.state, "done")
        self.assertEqual(len(treasury_ledger), 1)
        self.assertEqual(treasury_ledger.direction, "in")
        self.assertEqual(treasury_ledger.amount, 10.0)
        self.assertEqual(receipt.treasury_ledger_id, treasury_ledger)

    def test_payment_execution_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Project Payment Execution Block", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")
        finance_manager = self._create_finance_manager("p0_finance_manager_payment_execution_block")

        pr = self._approved_payment_fixture(
            {
                "name": "P0 PR Payment Execution Block",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "approved",
                "payment_account_name": "收款户名",
                "payment_bank_name": "收款开户行",
                "payment_account_no": "R-002",
                "legacy_payment_account_name": "付款户名",
                "legacy_payment_account_no": "P-002",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s, validation_status=%s WHERE id=%s",
            ("approved", "validated", pr.id),
        )
        execution = self.env["sc.payment.execution"].sudo().create(
            {
                "payment_request_id": pr.id,
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "planned_amount": 10.0,
                "paid_amount": 0.0,
            }
        )
        with self.assertRaises(UserError):
            execution.action_confirm()
        execution.write({"paid_amount": 10.0, "partner_id": False})
        with self.assertRaises(UserError):
            execution.action_paid()
        execution.write({"partner_id": partner.id})
        execution.action_confirm()
        with self.assertRaises(UserError):
            execution.action_confirm()
        execution.with_user(finance_manager).action_paid()
        with self.assertRaises(UserError):
            execution.action_cancel()

    def test_receipt_income_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Project Receipt Income Block", with_boq=True)
        partner = self._create_partner()
        contract = self._create_income_contract(project, partner)

        pr = self._approved_payment_fixture(
            {
                "name": "P0 Receive Request Block",
                "type": "receive",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 10.0,
                "state": "approved",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s, validation_status=%s WHERE id=%s",
            ("approved", "validated", pr.id),
        )
        receipt = self.env["sc.receipt.income"].sudo().create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "payment_request_id": pr.id,
                "amount": 0.0,
                "currency_id": pr.currency_id.id,
            }
        )
        with self.assertRaises(UserError):
            receipt.action_confirm()
        receipt.write({"amount": 10.0, "partner_id": False})
        with self.assertRaises(UserError):
            receipt.action_received()
        receipt.write({"partner_id": partner.id})
        receipt.action_confirm()
        with self.assertRaises(UserError):
            receipt.action_confirm()
        receipt.action_received()
        with self.assertRaises(UserError):
            receipt.action_cancel()

    def test_expense_claim_done_closes_payment_request(self):
        project = self._create_project("P0 Project Expense Claim", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")

        pr = self._approved_payment_fixture(
            {
                "name": "P0 Expense Payment Request",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "approved",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state=%s, validation_status=%s WHERE id=%s",
            ("approved", "validated", pr.id),
        )
        claim = self.env["sc.expense.claim"].sudo().create(
            {
                "claim_type": "expense",
                "project_id": project.id,
                "partner_id": partner.id,
                "payment_request_id": pr.id,
                "amount": 10.0,
                "approved_amount": 10.0,
                "currency_id": pr.currency_id.id,
                "payee_account": "R-EXPENSE-DONE-001",
                "payer_account": "P-EXPENSE-DONE-001",
            }
        )
        self._attach_dummy(claim)
        claim._write_finance_authority({"state": "approved", "reject_reason": False})
        pr.invalidate_recordset()

        claim.action_done()
        pr.invalidate_recordset()
        claim.invalidate_recordset()
        ledger = self.env["payment.ledger"].search([("payment_request_id", "=", pr.id)])

        self.assertEqual(claim.state, "done")
        self.assertEqual(pr.state, "done")
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger.amount, 10.0)

    def test_expense_claim_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Expense Claim State Block", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(
            project, partner, contract, amount=100.0, state="approve"
        )
        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 Expense State PR",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "draft",
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state='approved', validation_status='validated' WHERE id=%s",
            (pr.id,),
        )
        pr.invalidate_recordset()
        claim = self.env["sc.expense.claim"].sudo().create(
            {
                "claim_type": "expense",
                "project_id": project.id,
                "partner_id": partner.id,
                "payment_request_id": pr.id,
                "amount": 10.0,
                "approved_amount": 10.0,
                "currency_id": pr.currency_id.id,
                "payee_account": "R-EXPENSE-STATE-001",
                "payer_account": "P-EXPENSE-STATE-001",
            }
        )
        self._attach_dummy(claim)

        with self.assertRaises(UserError):
            claim.action_done()
        claim.action_submit()
        claim.invalidate_recordset()
        self.assertEqual(claim.state, "submit")
        self.assertTrue(claim.review_ids)
        with self.assertRaises(UserError):
            claim.action_submit()
        finance_manager = self._create_finance_manager("p0_finance_manager_expense_state_block")
        self._complete_tier_validation(claim, finance_manager)
        claim.invalidate_recordset()
        self.assertEqual(claim.state, "approved")
        claim.action_done()
        claim.invalidate_recordset()
        self.assertEqual(claim.state, "done")
        with self.assertRaises(UserError):
            claim.action_done()
        with self.assertRaises(UserError):
            claim.action_cancel()

    def test_tax_deduction_action_deduct_defaults_and_closes(self):
        project = self._create_project("P0 Project Tax Deduction", with_boq=True)
        partner = self._create_partner()

        deduction = self.env["sc.tax.deduction.registration"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "invoice_no": "P0-TAX-001",
                "invoice_amount_untaxed": 100.0,
                "invoice_tax_amount": 9.0,
                "invoice_amount_total": 109.0,
            }
        )

        deduction.action_confirm()
        deduction.action_deduct()
        deduction.invalidate_recordset()

        self.assertEqual(deduction.state, "deducted")
        self.assertTrue(deduction.deduction_confirm_date)
        self.assertEqual(deduction.deduction_amount, 100.0)
        self.assertEqual(deduction.deduction_tax_amount, 9.0)

    def test_tax_deduction_action_deduct_blocks_over_deduction(self):
        project = self._create_project("P0 Project Tax Deduction Block", with_boq=True)
        partner = self._create_partner()

        deduction = self.env["sc.tax.deduction.registration"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "invoice_no": "P0-TAX-OVER",
                "invoice_amount_untaxed": 100.0,
                "invoice_tax_amount": 9.0,
                "invoice_amount_total": 109.0,
                "deduction_tax_amount": 10.0,
            }
        )

        with self.assertRaises(UserError):
            deduction.action_deduct()
        deduction.invalidate_recordset()
        self.assertEqual(deduction.state, "draft")

    def test_tax_deduction_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Tax Deduction State Block", with_boq=True)
        partner = self._create_partner()

        deduction = self.env["sc.tax.deduction.registration"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "invoice_no": "P0-TAX-STATE",
                "invoice_amount_untaxed": 100.0,
                "invoice_tax_amount": 9.0,
                "invoice_amount_total": 109.0,
            }
        )

        deduction.action_confirm()
        deduction.invalidate_recordset()
        self.assertEqual(deduction.state, "confirmed")
        with self.assertRaises(UserError):
            deduction.action_confirm()
        deduction.action_deduct()
        deduction.invalidate_recordset()
        self.assertEqual(deduction.state, "deducted")
        with self.assertRaises(UserError):
            deduction.action_deduct()
        with self.assertRaises(UserError):
            deduction.action_cancel()

    def test_treasury_reconciliation_requires_zero_difference_and_ledger(self):
        project = self._create_project("P0 Project Treasury Reconcile", with_boq=True)
        partner = self._create_partner()
        request = self._approved_payment_fixture(
            {
                "name": "P0 Treasury Receive",
                "type": "receive",
                "project_id": project.id,
                "partner_id": partner.id,
                "amount": 20.0,
                "state": "approved",
            }
        )
        ledger = (
            self.env["sc.treasury.ledger"]
            ._create_authoritative(
                {
                    "project_id": project.id,
                    "partner_id": partner.id,
                    "payment_request_id": request.id,
                    "direction": "in",
                    "amount": 20.0,
                }
            )
        )
        reconciliation = self.env["sc.treasury.reconciliation"].create(
            {
                "project_id": project.id,
                "treasury_ledger_id": ledger.id,
                "account_balance": 20.0,
                "bank_balance": 20.0,
                "system_difference": 0.0,
            }
        )

        reconciliation.action_confirm()
        reconciliation.action_reconcile()
        reconciliation.invalidate_recordset()
        self.assertEqual(reconciliation.state, "reconciled")

    def test_treasury_reconciliation_blocks_unbalanced_difference(self):
        project = self._create_project("P0 Project Treasury Reconcile Block", with_boq=True)
        partner = self._create_partner()
        request = self._approved_payment_fixture(
            {
                "name": "P0 Treasury Receive Block",
                "type": "receive",
                "project_id": project.id,
                "partner_id": partner.id,
                "amount": 20.0,
                "state": "approved",
            }
        )
        ledger = (
            self.env["sc.treasury.ledger"]
            ._create_authoritative(
                {
                    "project_id": project.id,
                    "partner_id": partner.id,
                    "payment_request_id": request.id,
                    "direction": "in",
                    "amount": 20.0,
                }
            )
        )
        reconciliation = self.env["sc.treasury.reconciliation"].create(
            {
                "project_id": project.id,
                "treasury_ledger_id": ledger.id,
                "account_balance": 20.0,
                "bank_balance": 19.0,
                "system_difference": 1.0,
            }
        )

        with self.assertRaises(UserError):
            reconciliation.action_reconcile()
        reconciliation.invalidate_recordset()
        self.assertEqual(reconciliation.state, "draft")

    def test_treasury_reconciliation_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Treasury Reconcile State Block", with_boq=True)
        partner = self._create_partner()
        request = self._approved_payment_fixture(
            {
                "name": "P0 Treasury Receive State Block",
                "type": "receive",
                "project_id": project.id,
                "partner_id": partner.id,
                "amount": 20.0,
                "state": "approved",
            }
        )
        ledger = (
            self.env["sc.treasury.ledger"]
            ._create_authoritative(
                {
                    "project_id": project.id,
                    "partner_id": partner.id,
                    "payment_request_id": request.id,
                    "direction": "in",
                    "amount": 20.0,
                }
            )
        )
        reconciliation = self.env["sc.treasury.reconciliation"].create(
            {
                "project_id": project.id,
                "treasury_ledger_id": ledger.id,
                "account_balance": 20.0,
                "bank_balance": 20.0,
                "system_difference": 0.0,
            }
        )

        reconciliation.action_confirm()
        reconciliation.invalidate_recordset()
        self.assertEqual(reconciliation.state, "confirmed")
        with self.assertRaises(UserError):
            reconciliation.action_confirm()
        reconciliation.action_reconcile()
        reconciliation.invalidate_recordset()
        self.assertEqual(reconciliation.state, "reconciled")
        with self.assertRaises(UserError):
            reconciliation.action_reconcile()
        with self.assertRaises(UserError):
            reconciliation.action_cancel()

    def test_financing_loan_done_requires_business_anchor(self):
        project = self._create_project("P0 Project Financing Loan", with_boq=True)
        partner = self._create_partner()
        loan = self.env["sc.financing.loan"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "loan_type": "loan_registration",
                "direction": "financing_in",
                "amount": 100.0,
            }
        )

        loan.action_confirm()
        loan.action_done()
        loan.invalidate_recordset()
        self.assertEqual(loan.state, "done")

    def test_financing_loan_done_blocks_missing_anchor_or_amount(self):
        project = self._create_project("P0 Project Financing Loan Block", with_boq=True)
        loan = self.env["sc.financing.loan"].create(
            {
                "project_id": project.id,
                "loan_type": "borrowing_request",
                "direction": "borrowed_fund",
                "amount": 0.0,
            }
        )

        with self.assertRaises(UserError):
            loan.action_done()
        loan.invalidate_recordset()
        self.assertEqual(loan.state, "draft")

    def test_financing_loan_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Financing Loan State Block", with_boq=True)
        partner = self._create_partner()
        loan = self.env["sc.financing.loan"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "loan_type": "borrowing_request",
                "direction": "borrowed_fund",
                "amount": 100.0,
            }
        )

        loan.action_confirm()
        loan.invalidate_recordset()
        self.assertEqual(loan.state, "confirmed")
        with self.assertRaises(UserError):
            loan.action_confirm()
        loan.action_done()
        loan.invalidate_recordset()
        self.assertEqual(loan.state, "done")
        with self.assertRaises(UserError):
            loan.action_done()
        with self.assertRaises(UserError):
            loan.action_cancel()

    def test_construction_diary_done_requires_business_content(self):
        project = self._create_project("P0 Project Construction Diary", with_boq=True)
        diary = self.env["sc.construction.diary"].create(
            {
                "project_id": project.id,
                "title": "P0 Daily Site Log",
                "diary_type": "日报表",
                "manpower_count": 8,
                "description": "Site work completed as planned.",
            }
        )

        diary.action_confirm()
        diary.action_done()
        diary.invalidate_recordset()
        self.assertEqual(diary.state, "done")

    def test_construction_diary_confirm_blocks_empty_content(self):
        project = self._create_project("P0 Project Construction Diary Block", with_boq=True)
        diary = self.env["sc.construction.diary"].create(
            {
                "project_id": project.id,
                "title": "P0 Empty Site Log",
                "diary_type": "日报表",
                "manpower_count": -1,
            }
        )

        with self.assertRaises(UserError):
            diary.action_confirm()
        diary.invalidate_recordset()
        self.assertEqual(diary.state, "draft")

    def test_construction_diary_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Construction Diary State Block", with_boq=True)
        diary = self.env["sc.construction.diary"].create(
            {
                "project_id": project.id,
                "title": "P0 Daily Site Log State Block",
                "diary_type": "日报表",
                "manpower_count": 8,
                "description": "Site work completed as planned.",
            }
        )

        diary.action_confirm()
        diary.invalidate_recordset()
        self.assertEqual(diary.state, "confirmed")
        with self.assertRaises(UserError):
            diary.action_confirm()
        diary.action_done()
        diary.invalidate_recordset()
        self.assertEqual(diary.state, "done")
        with self.assertRaises(UserError):
            diary.action_done()
        with self.assertRaises(UserError):
            diary.action_cancel()

    def test_fund_account_operation_confirm_done_requires_active_accounts(self):
        project = self._create_project("P0 Project Fund Account Operation", with_boq=True)
        source = self.env["sc.fund.account"].create(
            {"name": "P0 Source Account", "account_no": "FA-SRC", "project_id": project.id}
        )
        target = self.env["sc.fund.account"].create(
            {"name": "P0 Target Account", "account_no": "FA-TGT", "project_id": project.id}
        )
        operation = self.env["sc.fund.account.operation"].create(
            {
                "operation_type": "transfer_between",
                "source_account_id": source.id,
                "target_account_id": target.id,
                "project_id": project.id,
                "amount": 30.0,
                "operation_reason": "P0 transfer",
            }
        )

        operation.action_confirm()
        operation.invalidate_recordset()
        self.assertEqual(operation.state, "confirmed")
        operation.action_done()
        operation.invalidate_recordset()
        self.assertEqual(operation.state, "done")

    def test_fund_account_operation_blocks_inactive_or_unconfirmed_done(self):
        project = self._create_project("P0 Project Fund Account Operation Block", with_boq=True)
        source = self.env["sc.fund.account"].create(
            {"name": "P0 Inactive Source Account", "account_no": "FA-ISRC", "project_id": project.id}
        )
        target = self.env["sc.fund.account"].create(
            {"name": "P0 Active Target Account", "account_no": "FA-ATGT", "project_id": project.id}
        )
        operation = self.env["sc.fund.account.operation"].create(
            {
                "operation_type": "transfer_between",
                "source_account_id": source.id,
                "target_account_id": target.id,
                "project_id": project.id,
                "amount": 30.0,
                "operation_reason": "P0 blocked transfer",
            }
        )

        with self.assertRaises(UserError):
            operation.action_done()
        source.state = "inactive"
        with self.assertRaises(UserError):
            operation.action_confirm()
        operation.invalidate_recordset()
        self.assertEqual(operation.state, "draft")

    def test_fund_account_operation_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Fund Account Operation State Block", with_boq=True)
        source = self.env["sc.fund.account"].create(
            {"name": "P0 Source Account State", "account_no": "FA-SSRC", "project_id": project.id}
        )
        target = self.env["sc.fund.account"].create(
            {"name": "P0 Target Account State", "account_no": "FA-STGT", "project_id": project.id}
        )
        operation = self.env["sc.fund.account.operation"].create(
            {
                "operation_type": "transfer_between",
                "source_account_id": source.id,
                "target_account_id": target.id,
                "project_id": project.id,
                "amount": 30.0,
                "operation_reason": "P0 state blocked transfer",
            }
        )

        with self.assertRaises(UserError):
            operation.action_reset_draft()
        operation.action_confirm()
        operation.invalidate_recordset()
        self.assertEqual(operation.state, "confirmed")
        with self.assertRaises(UserError):
            operation.action_confirm()
        operation.action_done()
        operation.invalidate_recordset()
        self.assertEqual(operation.state, "done")
        with self.assertRaises(UserError):
            operation.action_cancel()
        with self.assertRaises(UserError):
            operation.action_reset_draft()

    def test_contract_event_submit_approve_done_requires_business_anchor(self):
        project = self._create_project("P0 Project Contract Event", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        event = self.env["sc.contract.event"].create(
            {
                "name": "P0 Contract Event",
                "event_type": "site_instruction",
                "project_id": project.id,
                "contract_id": contract.id,
                "partner_id": partner.id,
                "event_date": fields.Date.today(),
            }
        )

        event.action_submit()
        event.invalidate_recordset()
        # sc.contract.event has no configured approval policy: submission advances
        # 草稿 -> 已审批 in one transaction and must not fabricate a tier review.
        self.assertEqual(event.state, "approved")
        self.assertFalse(event.review_ids)
        event.action_done()
        event.invalidate_recordset()
        self.assertEqual(event.state, "done")

    def test_contract_event_blocks_wrong_project_or_state_jump(self):
        project = self._create_project("P0 Project Contract Event Block", with_boq=True)
        other_project = self._create_project("P0 Project Contract Event Other", with_boq=True)
        partner = self._create_partner()
        other_contract = self._create_contract(other_project, partner)
        event = self.env["sc.contract.event"].create(
            {
                "name": "P0 Contract Event Block",
                "event_type": "claim",
                "project_id": project.id,
                "contract_id": other_contract.id,
                "partner_id": partner.id,
                "event_date": fields.Date.today(),
            }
        )

        with self.assertRaises(UserError):
            event.action_submit()
        with self.assertRaises(UserError):
            event.action_done()
        event.invalidate_recordset()
        self.assertEqual(event.state, "draft")

    def test_contract_event_blocks_invalid_state_jump_or_late_cancel(self):
        project = self._create_project("P0 Project Contract Event State Block", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        event = self.env["sc.contract.event"].create(
            {
                "name": "P0 Contract Event State Block",
                "event_type": "site_instruction",
                "project_id": project.id,
                "contract_id": contract.id,
                "partner_id": partner.id,
                "event_date": fields.Date.today(),
            }
        )

        cancel_event = event.copy({"name": "P0 Contract Event Cancel"})
        cancel_event.action_cancel()
        cancel_event.invalidate_recordset()
        self.assertEqual(cancel_event.state, "cancel")
        with self.assertRaises(UserError):
            cancel_event.action_cancel()

        event.action_submit()
        event.invalidate_recordset()
        self.assertEqual(event.state, "approved")
        # With no configured approval there is no review instance, so a manual
        # approval callback is refused instead of fabricating approval facts.
        with self.assertRaises(UserError):
            event.action_approve()
        event.invalidate_recordset()
        self.assertEqual(event.state, "approved")
        with self.assertRaises(UserError):
            event.action_cancel()
        event.action_done()
        event.invalidate_recordset()
        self.assertEqual(event.state, "done")
        with self.assertRaises(UserError):
            event.action_cancel()

    def test_general_contract_confirm_signed_business_flow(self):
        project = self._create_project("P0 General Contract", with_boq=True)
        partner = self._create_partner("P0 General Contract Partner")
        contract = self.env["sc.general.contract"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_name": "P0 材料采购合同",
                "contract_type": "材料采购",
                "amount_total": 100.0,
            }
        )

        contract.action_confirm()
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "under_review")
        self.assertTrue(contract.review_ids)
        self.env.cr.execute(
            "UPDATE sc_general_contract SET validation_status=%s WHERE id=%s",
            ("validated", contract.id),
        )
        contract.invalidate_recordset()
        contract.action_on_tier_approved()
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "confirmed")
        contract.action_signed()
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "signed")

    def test_general_contract_blocks_invalid_anchor_or_terminal_cancel(self):
        project = self._create_project("P0 General Contract Block", with_boq=True)
        partner = self._create_partner("P0 General Contract Block Partner")
        contract = self.env["sc.general.contract"].create(
            {
                "project_id": project.id,
                "contract_name": "P0 无合同方合同",
                "contract_type": "材料采购",
                "amount_total": 100.0,
            }
        )

        with self.assertRaises(UserError):
            contract.action_confirm()
        contract.write({"partner_id": partner.id, "amount_total": 0.0})
        with self.assertRaises(UserError):
            contract.action_confirm()
        contract.write({"amount_total": 100.0, "contract_direction": "unknown"})
        with self.assertRaises(UserError):
            contract.action_confirm()
        contract.write({"contract_direction": "income"})
        contract.action_confirm()
        with self.assertRaises(UserError):
            contract.action_confirm()
        self.env.cr.execute(
            "UPDATE sc_general_contract SET validation_status=%s WHERE id=%s",
            ("validated", contract.id),
        )
        contract.invalidate_recordset()
        contract.action_on_tier_approved()
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "confirmed")
        contract.action_signed()
        contract.invalidate_recordset()
        self.assertEqual(contract.state, "signed")
        with self.assertRaises(UserError):
            contract.action_cancel()

    def test_settlement_order_submit_approve_done_business_flow(self):
        project = self._create_project("P0 Settlement Order Flow", with_boq=True)
        partner = self._create_partner("P0 Settlement Order Partner")
        contract = self._create_contract(project, partner)
        purchase_order = self._create_purchase_order(partner)
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_type": "out",
                "purchase_order_ids": [(6, 0, purchase_order.ids)],
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "P0 Settlement Order Line",
                            "contract_id": contract.id,
                            "qty": 1.0,
                            "price_unit": 100.0,
                        },
                    )
                ],
            }
        )

        settlement.action_submit()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "submit")
        self.assertTrue(settlement.review_ids)
        self.env.cr.execute(
            "UPDATE sc_settlement_order SET validation_status=%s WHERE id=%s",
            ("validated", settlement.id),
        )
        settlement.invalidate_recordset()
        settlement.action_on_tier_approved()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "approve")
        settlement.with_context(tier_validation_callback=True).action_on_tier_approved()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "approve")
        settlement.action_done()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "done")

    def test_settlement_order_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Settlement Order Block", with_boq=True)
        partner = self._create_partner("P0 Settlement Order Block Partner")
        contract = self._create_contract(project, partner)
        purchase_order = self._create_purchase_order(partner)
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_type": "out",
                "purchase_order_ids": [(6, 0, purchase_order.ids)],
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "P0 Settlement Order Block Line",
                            "contract_id": contract.id,
                            "qty": 0.0,
                            "price_unit": 100.0,
                        },
                    )
                ],
            }
        )

        with self.assertRaises(UserError):
            settlement.action_submit()
        settlement.line_ids.write({"qty": 1.0, "price_unit": -1.0})
        with self.assertRaises(UserError):
            settlement.action_submit()
        settlement.line_ids.write({"price_unit": 100.0})
        with self.assertRaises(UserError):
            settlement.action_done()
        settlement.action_submit()
        with self.assertRaises(UserError):
            settlement.action_submit()
        with self.assertRaises(UserError):
            settlement.action_on_tier_approved()
        self.env.cr.execute(
            "UPDATE sc_settlement_order SET validation_status=%s WHERE id=%s",
            ("validated", settlement.id),
        )
        settlement.invalidate_recordset()
        settlement.action_on_tier_approved()
        settlement.action_done()
        with self.assertRaises(UserError):
            settlement.action_cancel()

    def test_project_settlement_confirm_done_requires_business_anchor(self):
        project = self._create_project("P0 Project Settlement Closure", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        settlement = self.env["project.settlement"].with_context(
            allow_legacy_settlement_write=True
        ).create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 100.0,
                "date_settle": fields.Date.today(),
            }
        )

        settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")
        settlement.action_done()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "done")

    def test_project_settlement_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Project Settlement Closure Block", with_boq=True)
        other_project = self._create_project("P0 Project Settlement Closure Other", with_boq=True)
        partner = self._create_partner()
        other_contract = self._create_contract(other_project, partner)
        settlement = self.env["project.settlement"].with_context(
            allow_legacy_settlement_write=True
        ).create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": other_contract.id,
                "amount": 0.0,
                "date_settle": fields.Date.today(),
            }
        )

        with self.assertRaises(UserError):
            settlement.action_done()
        with self.assertRaises(UserError):
            settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "draft")

    def test_invoice_registration_confirm_register_requires_business_anchor(self):
        project = self._create_project("P0 Project Invoice Registration", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        invoice = self.env["sc.invoice.registration"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "direction": "input",
                "source_kind": "invoice_registration",
                "invoice_no": "P0-INV-001",
                "invoice_date": fields.Date.today(),
                "amount_total": 109.0,
                "tax_amount": 9.0,
            }
        )

        invoice.action_confirm()
        invoice.invalidate_recordset()
        self.assertEqual(invoice.state, "confirmed")
        invoice.action_register()
        invoice.invalidate_recordset()
        self.assertEqual(invoice.state, "registered")
        with self.assertRaises(UserError):
            invoice.action_register()
        with self.assertRaises(UserError):
            invoice.action_cancel()

    def test_invoice_registration_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Project Invoice Registration Block", with_boq=True)
        other_project = self._create_project("P0 Project Invoice Registration Other", with_boq=True)
        partner = self._create_partner()
        other_contract = self._create_contract(other_project, partner)
        invoice = self.env["sc.invoice.registration"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": other_contract.id,
                "direction": "input",
                "source_kind": "invoice_registration",
                "invoice_date": fields.Date.today(),
                "amount_total": 0.0,
            }
        )

        with self.assertRaises(UserError):
            invoice.action_register()
        with self.assertRaises(UserError):
            invoice.action_confirm()
        invoice.invalidate_recordset()
        self.assertEqual(invoice.state, "draft")

        invoice.write(
            {
                "contract_id": False,
                "invoice_no": "P0-INV-BLOCK-001",
                "amount_total": 109.0,
                "tax_amount": 9.0,
            }
        )
        invoice.action_cancel()
        invoice.invalidate_recordset()
        self.assertEqual(invoice.state, "cancel")
        with self.assertRaises(UserError):
            invoice.action_confirm()
        with self.assertRaises(UserError):
            invoice.action_cancel()

    def test_material_rental_order_and_settlement_close_business_flow(self):
        project = self._create_project("P0 Project Material Rental", with_boq=True)
        supplier = self._create_partner("P0 Rental Supplier")
        contract = self._create_contract(project, supplier)
        plan = self.env["sc.material.rental.plan"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe",
                            "planned_qty": 10.0,
                            "planned_days": 5.0,
                            "daily_price": 2.0,
                        },
                    )
                ],
            }
        )
        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.review_ids)
        order = self.env["sc.material.rental.order"].create(
            {
                "project_id": project.id,
                "plan_id": plan.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe",
                            "qty": 10.0,
                            "rental_days": 5.0,
                            "daily_price": 2.0,
                        },
                    )
                ],
            }
        )

        order.action_submit()
        order.action_activate()
        order.invalidate_recordset()
        self.assertEqual(order.state, "active")
        order.action_return()
        order.invalidate_recordset()
        self.assertEqual(order.state, "returned")

        payment_request = self.env["payment.request"].sudo().create(
            {
                "name": "P0 Rental Payment",
                "type": "pay",
                "project_id": project.id,
                "partner_id": supplier.id,
                "contract_id": contract.id,
                "amount": 108.0,
            }
        )
        settlement = self.env["sc.material.rental.settlement"].create(
            {
                "project_id": project.id,
                "rental_order_id": order.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe",
                            "qty": 10.0,
                            "rental_days": 5.0,
                            "daily_price": 2.0,
                            "damage_amount": 8.0,
                        },
                    )
                ],
            }
        )

        # A rental settlement is a valid payment basis only after its own
        # approval and confirmation, so settle that first, then attribute the
        # request and register the authoritative ledger.
        settlement.action_submit()
        settlement.invalidate_recordset()
        # sc.material.rental.settlement has no configured approval policy, so
        # submission advances straight to approved and creates no review chain.
        self.assertEqual(settlement.state, "approved")
        self.assertFalse(settlement.review_ids)
        settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

        payment_request.write({"rental_settlement_id": settlement.id})
        self.env.cr.execute(
            "UPDATE payment_request SET state='approved' WHERE id=%s",
            (payment_request.id,),
        )
        payment_request.invalidate_recordset(["state", "rental_settlement_id"])
        payment_request._ensure_payment_ledger(amount=108.0)
        settlement.invalidate_recordset(
            [
                "payment_request_ids",
                "amount_total",
                "payment_paid_amount",
                "payment_remaining_amount",
            ]
        )

        settlement.action_paid()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "paid")

    def test_material_rental_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Project Material Rental Block", with_boq=True)
        supplier = self._create_partner("P0 Rental Supplier Block")
        contract = self._create_contract(project, supplier)
        plan = self.env["sc.material.rental.plan"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "state": "draft",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe Block",
                            "planned_qty": 10.0,
                            "planned_days": 5.0,
                            "daily_price": 2.0,
                        },
                    )
                ],
            }
        )
        order = self.env["sc.material.rental.order"].create(
            {
                "project_id": project.id,
                "plan_id": plan.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe Block",
                            "qty": 0.0,
                            "rental_days": 5.0,
                            "daily_price": 2.0,
                        },
                    )
                ],
            }
        )

        with self.assertRaises(UserError):
            order.action_settle()
        with self.assertRaises(UserError):
            order.action_activate()
        order.invalidate_recordset()
        self.assertEqual(order.state, "draft")

        plan.line_ids.write({"planned_qty": 0.0})
        with self.assertRaises(UserError):
            plan.action_submit()
        plan.line_ids.write({"planned_qty": 10.0})
        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        with self.assertRaises(UserError):
            plan.action_submit()
        # The plan carries no approval policy, so a genuine in-flight state is
        # only reachable through the governed state entry.
        plan._write_approval_state({"state": "submitted"})
        plan.action_cancel()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "cancel")
        with self.assertRaises(UserError):
            plan.action_approve()
        plan.action_reset_draft()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "draft")
        with self.assertRaises(UserError):
            plan.action_reset_draft()

        settlement = self.env["sc.material.rental.settlement"].create(
            {
                "project_id": project.id,
                "rental_order_id": order.id,
                "supplier_id": supplier.id,
                "contract_id": contract.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_name": "P0 Steel Pipe Block",
                            "qty": 1.0,
                            "rental_days": 1.0,
                            "daily_price": -1.0,
                        },
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            settlement.action_paid()
        with self.assertRaises(UserError):
            settlement.action_submit()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "draft")

    def test_labor_usage_and_settlement_submit_confirm_business_flow(self):
        project = self._create_project("P0 Project Labor Flow", with_boq=True)
        contractor = self._create_partner("P0 Labor Contractor")
        usage = self.env["sc.labor.usage"].create(
            {
                "project_id": project.id,
                "contractor_id": contractor.id,
                "labor_team": "P0 Team",
                "work_content": "P0 masonry",
                "worker_qty": 3.0,
                "work_hours": 8.0,
            }
        )

        usage.action_submit()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "approved")
        usage.action_confirm()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "confirmed")

        settlement = self.env["sc.labor.settlement"].create(
            {
                "project_id": project.id,
                "contractor_id": contractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "labor_team": "P0 Team",
                            "work_content": "P0 masonry",
                            "qty": 3.0,
                            "unit_name": "工日",
                            "unit_price": 100.0,
                            "tax_rate": 3.0,
                        },
                    )
                ],
            }
        )

        settlement.action_submit()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "approved")
        settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

    def test_labor_usage_and_settlement_block_state_jump_or_late_cancel(self):
        # 未配置审批规则时，终端办理动作从 draft 一步完成；本用例验证该路径下的终态与守卫。
        project = self._create_project("P0 Project Labor Flow Block", with_boq=True)
        contractor = self._create_partner("P0 Labor Contractor Block")
        usage = self.env["sc.labor.usage"].create(
            {
                "project_id": project.id,
                "contractor_id": contractor.id,
                "labor_team": "P0 Team Block",
                "work_content": "P0 carpentry",
                "worker_qty": 2.0,
                "work_hours": 8.0,
            }
        )

        usage.action_confirm()
        with self.assertRaises(UserError):
            usage.action_cancel()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "confirmed")

        settlement = self.env["sc.labor.settlement"].create(
            {
                "project_id": project.id,
                "contractor_id": contractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "labor_team": "P0 Team Block",
                            "work_content": "P0 carpentry",
                            "qty": 2.0,
                            "unit_name": "工日",
                            "unit_price": 100.0,
                        },
                    )
                ],
            }
        )
        settlement.action_confirm()
        with self.assertRaises(UserError):
            settlement.action_cancel()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

    def test_equipment_usage_and_settlement_submit_confirm_business_flow(self):
        project = self._create_project("P0 Project Equipment Flow", with_boq=True)
        supplier = self._create_partner("P0 Equipment Supplier")
        usage = self.env["sc.equipment.usage"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "equipment_name": "P0 Tower Crane",
                "usage_location": "P0 Zone A",
                "operator_name": "P0 Operator",
                "usage_qty": 1.0,
                "usage_hours": 8.0,
            }
        )

        usage.action_submit()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "approved")
        usage.action_confirm()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "confirmed")

        settlement = self.env["sc.equipment.settlement"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "usage_id": usage.id,
                            "equipment_name": "P0 Tower Crane",
                            "qty": 8.0,
                            "unit_price": 100.0,
                            "tax_rate": 3.0,
                        },
                    )
                ],
            }
        )

        settlement.action_submit()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "approved")
        settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

    def test_equipment_usage_and_settlement_block_state_jump_or_late_cancel(self):
        # 未配置审批规则时，终端办理动作从 draft 一步完成；本用例验证该路径下的终态与守卫。
        project = self._create_project("P0 Project Equipment Flow Block", with_boq=True)
        supplier = self._create_partner("P0 Equipment Supplier Block")
        usage = self.env["sc.equipment.usage"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "equipment_name": "P0 Excavator",
                "usage_location": "P0 Zone B",
                "operator_name": "P0 Operator Block",
                "usage_qty": 1.0,
                "usage_hours": 8.0,
            }
        )

        usage.action_confirm()
        with self.assertRaises(UserError):
            usage.action_cancel()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "confirmed")

        settlement = self.env["sc.equipment.settlement"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "usage_id": usage.id,
                            "equipment_name": "P0 Excavator",
                            "qty": 8.0,
                            "unit_price": 100.0,
                        },
                    )
                ],
            }
        )
        settlement.action_confirm()
        with self.assertRaises(UserError):
            settlement.action_cancel()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

    def test_equipment_plan_and_request_submit_approve_business_flow(self):
        project = self._create_project("P0 Project Equipment Plan Request", with_boq=True)
        supplier = self._create_partner("P0 Equipment Plan Supplier")
        plan = self.env["sc.equipment.plan"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "usage_location": "P0 Zone C",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "equipment_name": "P0 Concrete Pump",
                            "planned_qty": 1.0,
                            "planned_hours": 8.0,
                            "usage_location": "P0 Zone C",
                        },
                    )
                ],
            }
        )

        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.review_ids)

        request = self.env["sc.equipment.request"].create(
            {
                "project_id": project.id,
                "plan_id": plan.id,
                "supplier_id": supplier.id,
                "usage_location": "P0 Zone C",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "equipment_name": "P0 Concrete Pump",
                            "requested_qty": 1.0,
                            "planned_hours": 8.0,
                            "usage_location": "P0 Zone C",
                        },
                    )
                ],
            }
        )

        request.action_submit()
        request.invalidate_recordset()
        self.assertEqual(request.state, "approved")
        self.assertFalse(request.review_ids)

    def test_equipment_plan_and_request_block_state_jump_or_invalid_anchor(self):
        project = self._create_project("P0 Project Equipment Plan Request Block", with_boq=True)
        supplier = self._create_partner("P0 Equipment Plan Supplier Block")
        plan = self.env["sc.equipment.plan"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "equipment_name": "P0 Loader",
                            "planned_qty": 1.0,
                            "planned_hours": 8.0,
                        },
                    )
                ],
            }
        )

        with self.assertRaises(UserError):
            plan.action_approve()
        plan.action_submit()
        self.assertEqual(plan.state, "approved")
        with self.assertRaisesRegex(UserError, "没有审批实例"):
            plan.action_approve()
        with self.assertRaises(UserError):
            plan.action_cancel()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")

        draft_plan = self.env["sc.equipment.plan"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "equipment_name": "P0 Loader Draft",
                            "planned_qty": 1.0,
                            "planned_hours": 8.0,
                        },
                    )
                ],
            }
        )
        request = self.env["sc.equipment.request"].create(
            {
                "project_id": project.id,
                "plan_id": draft_plan.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "equipment_name": "P0 Loader Draft",
                            "requested_qty": 1.0,
                            "planned_hours": 8.0,
                        },
                    )
                ],
            }
        )

        with self.assertRaises(UserError):
            request.action_approve()
        with self.assertRaises(UserError):
            request.action_submit()
        request.invalidate_recordset()
        self.assertEqual(request.state, "draft")

    def test_subcontract_plan_request_register_settlement_business_flow(self):
        project = self._create_project("P0 Project Subcontract Flow", with_boq=True)
        subcontractor = self._create_partner("P0 Subcontractor")
        contract = self._create_contract(project, subcontractor)
        plan = self.env["sc.subcontract.plan"].create(
            {
                "project_id": project.id,
                "contract_id": contract.id,
                "subcontract_scope": "P0 concrete structure",
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 concrete structure",
                            "planned_qty": 1.0,
                            "unit_name": "项",
                            "estimated_amount": 1000.0,
                        },
                    )
                ],
            }
        )

        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.review_ids)

        request = self.env["sc.subcontract.request"].create(
            {
                "project_id": project.id,
                "plan_id": plan.id,
                "contract_id": contract.id,
                "subcontract_scope": "P0 concrete structure",
                "suggested_subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 concrete structure",
                            "required_qty": 1.0,
                            "unit_name": "项",
                            "estimated_amount": 1000.0,
                        },
                    )
                ],
            }
        )
        request.action_submit()
        request.invalidate_recordset()
        self.assertEqual(request.state, "approved")
        self.assertFalse(request.review_ids)

        register = self.env["sc.subcontract.register"].create(
            {
                "project_id": project.id,
                "request_id": request.id,
                "contract_id": contract.id,
                "subcontract_scope": "P0 concrete structure",
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 concrete structure",
                            "contract_qty": 1.0,
                            "unit_name": "项",
                            "registered_amount": 1000.0,
                        },
                    )
                ],
            }
        )
        register.action_register()
        register.invalidate_recordset()
        self.assertEqual(register.state, "active")

        settlement = self.env["sc.subcontract.settlement"].create(
            {
                "project_id": project.id,
                "register_id": register.id,
                "contract_id": contract.id,
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 concrete structure",
                            "register_line_id": register.line_ids[0].id,
                            "qty": 1.0,
                            "unit_name": "项",
                            "unit_price": 1000.0,
                            "tax_rate": 3.0,
                        },
                    )
                ],
            }
        )
        settlement.action_submit()
        settlement.invalidate_recordset()
        # sc.subcontract.settlement has no configured approval policy: submission
        # advances straight to approved without a review chain.
        self.assertEqual(settlement.state, "approved")
        self.assertFalse(settlement.review_ids)
        settlement.action_confirm()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "confirmed")

    def test_subcontract_flow_blocks_state_jump_or_invalid_anchor(self):
        project = self._create_project("P0 Project Subcontract Flow Block", with_boq=True)
        subcontractor = self._create_partner("P0 Subcontractor Block")
        contract = self._create_contract(project, subcontractor)
        plan = self.env["sc.subcontract.plan"].create(
            {
                "project_id": project.id,
                "contract_id": contract.id,
                "subcontract_scope": "P0 masonry",
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 masonry",
                            "planned_qty": 1.0,
                            "estimated_amount": 1000.0,
                        },
                    )
                ],
            }
        )

        with self.assertRaises(UserError):
            plan.action_approve()
        plan.action_submit()
        self.assertEqual(plan.state, "approved")
        with self.assertRaisesRegex(UserError, "没有审批实例"):
            plan.action_approve()
        with self.assertRaises(UserError):
            plan.action_cancel()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")

        draft_plan = self.env["sc.subcontract.plan"].create(
            {
                "project_id": project.id,
                "subcontract_scope": "P0 masonry draft",
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 masonry draft",
                            "planned_qty": 1.0,
                            "estimated_amount": 1000.0,
                        },
                    )
                ],
            }
        )
        request = self.env["sc.subcontract.request"].create(
            {
                "project_id": project.id,
                "plan_id": draft_plan.id,
                "subcontract_scope": "P0 masonry draft",
                "suggested_subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 masonry draft",
                            "required_qty": 1.0,
                            "estimated_amount": 1000.0,
                        },
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            request.action_approve()
        with self.assertRaises(UserError):
            request.action_submit()
        request.invalidate_recordset()
        self.assertEqual(request.state, "draft")

        register = self.env["sc.subcontract.register"].create(
            {
                "project_id": project.id,
                "request_id": request.id,
                "contract_id": contract.id,
                "subcontract_scope": "P0 masonry draft",
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 masonry draft",
                            "contract_qty": 1.0,
                            "registered_amount": 1000.0,
                        },
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            register.action_close()
        with self.assertRaises(UserError):
            register.action_register()
        register.invalidate_recordset()
        self.assertEqual(register.state, "draft")

        settlement = self.env["sc.subcontract.settlement"].create(
            {
                "project_id": project.id,
                "register_id": register.id,
                "subcontractor_id": subcontractor.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "work_scope": "P0 masonry draft",
                            "register_line_id": register.line_ids[0].id,
                            "qty": 1.0,
                            "unit_price": 1000.0,
                        },
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            settlement.action_confirm()
        with self.assertRaises(UserError):
            settlement.action_submit()
        settlement.invalidate_recordset()
        self.assertEqual(settlement.state, "draft")

    def test_labor_equipment_subcontract_price_lifecycle(self):
        project = self._create_project("P0 Project Price Lifecycle", with_boq=True)
        partner = self._create_partner("P0 Price Partner")
        price_specs = [
            (
                "sc.labor.price",
                {
                    "project_id": project.id,
                    "contractor_id": partner.id,
                    "work_content": "P0 masonry",
                    "unit_price": 100.0,
                    "tax_rate": 3.0,
                },
            ),
            (
                "sc.equipment.price",
                {
                    "project_id": project.id,
                    "supplier_id": partner.id,
                    "equipment_name": "P0 excavator",
                    "unit_price": 120.0,
                    "tax_rate": 3.0,
                },
            ),
            (
                "sc.subcontract.price",
                {
                    "project_id": project.id,
                    "subcontractor_id": partner.id,
                    "work_scope": "P0 concrete",
                    "unit_price": 1000.0,
                    "tax_rate": 3.0,
                },
            ),
        ]

        for model_name, vals in price_specs:
            price = self.env[model_name].create(vals)
            price.action_activate()
            price.invalidate_recordset()
            self.assertEqual(price.state, "active")
            price.action_deactivate()
            price.invalidate_recordset()
            self.assertEqual(price.state, "inactive")
            price.action_reset_draft()
            price.invalidate_recordset()
            self.assertEqual(price.state, "draft")

    def test_labor_equipment_subcontract_price_blocks_invalid_state_or_value(self):
        project = self._create_project("P0 Project Price Lifecycle Block", with_boq=True)
        partner = self._create_partner("P0 Price Partner Block")
        price_specs = [
            (
                "sc.labor.price",
                {
                    "project_id": project.id,
                    "contractor_id": partner.id,
                    "work_content": "P0 labor price block",
                    "unit_price": 100.0,
                },
                {"unit_price": -1.0},
            ),
            (
                "sc.equipment.price",
                {
                    "project_id": project.id,
                    "supplier_id": partner.id,
                    "equipment_name": "P0 equipment price block",
                    "unit_price": 120.0,
                },
                {"tax_rate": -1.0},
            ),
            (
                "sc.subcontract.price",
                {
                    "project_id": project.id,
                    "subcontractor_id": partner.id,
                    "work_scope": "P0 subcontract price block",
                    "unit_price": 1000.0,
                },
                {"unit_price": -1.0},
            ),
        ]

        for model_name, vals, invalid_vals in price_specs:
            price = self.env[model_name].create(vals)
            with self.assertRaises(UserError):
                price.action_deactivate()
            with self.assertRaises(UserError):
                price.action_reset_draft()
            with self.assertRaises(ValidationError):
                self.env[model_name].create({**vals, **invalid_vals})

    def test_plan_confirm_start_done_business_flow(self):
        project = self._create_project("P0 Project Plan Flow", with_boq=True)
        plan = self.env["sc.plan"].create(
            {
                "name": "P0 Plan Flow",
                "project_id": project.id,
                "planned_start": fields.Date.today(),
                "planned_finish": fields.Date.today(),
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "P0 Plan Node",
                            "planned_start": fields.Date.today(),
                            "planned_finish": fields.Date.today(),
                        },
                    )
                ],
            }
        )

        plan.action_confirm()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "confirmed")
        plan.action_start()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "in_progress")
        self.assertTrue(plan.actual_start)
        # Node execution facts are action-owned; they may only be recorded once
        # the owning plan is executing.
        plan.line_ids.write(
            {
                "state": "done",
                "progress_rate": 100.0,
                "actual_start": fields.Date.today(),
                "actual_finish": fields.Date.today(),
            }
        )
        plan.action_done()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "done")
        self.assertTrue(plan.actual_finish)

    def test_plan_blocks_state_jump_or_missing_anchor(self):
        project = self._create_project("P0 Project Plan Flow Block", with_boq=True)
        empty_plan = self.env["sc.plan"].create({"name": "P0 Empty Plan", "project_id": project.id})

        with self.assertRaises(UserError):
            empty_plan.action_start()
        with self.assertRaises(UserError):
            empty_plan.action_confirm()
        empty_plan.invalidate_recordset()
        self.assertEqual(empty_plan.state, "draft")

        plan = self.env["sc.plan"].create(
            {
                "name": "P0 Blocked Plan",
                "project_id": project.id,
                "planned_start": fields.Date.today(),
                "planned_finish": fields.Date.today(),
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "P0 Unfinished Node",
                            "planned_start": fields.Date.today(),
                            "planned_finish": fields.Date.today(),
                        },
                    )
                ],
            }
        )
        plan.action_confirm()
        plan.action_start()
        plan.line_ids.write({"state": "in_progress", "progress_rate": 50.0})
        with self.assertRaises(UserError):
            plan.action_done()
        with self.assertRaises(UserError):
            plan.action_reset_draft()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "in_progress")

    def test_quality_issue_rectification_recheck_business_flow(self):
        project = self._create_project("P0 Project Quality Issue Flow", with_boq=True)
        issue = self.env["sc.quality.issue"].create(
            {
                "name": "P0 Quality Issue Flow",
                "project_id": project.id,
                "location": "A1",
                "description": "Concrete surface defect",
            }
        )

        issue.action_submit()
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "submitted")
        self.env["sc.quality.rectification"].create(
            {
                "issue_id": issue.id,
                "result": "Polished and repaired",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rectifying")
        issue.action_request_recheck()
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rechecking")
        self.env["sc.quality.recheck"].create(
            {
                "issue_id": issue.id,
                "result": "failed",
                "comment": "Need second repair",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rectifying")
        issue.action_request_recheck()
        self.env["sc.quality.recheck"].create(
            {
                "issue_id": issue.id,
                "result": "passed",
                "comment": "Accepted",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "closed")
        self.assertTrue(issue.closed_date)

    def test_quality_issue_blocks_invalid_state_or_missing_anchor(self):
        project = self._create_project("P0 Project Quality Issue Block", with_boq=True)
        empty_issue = self.env["sc.quality.issue"].create(
            {
                "name": "P0 Empty Quality Issue",
                "project_id": project.id,
            }
        )

        with self.assertRaises(UserError):
            empty_issue.action_submit()
        with self.assertRaises(UserError):
            empty_issue.action_start_rectification()
        with self.assertRaises(UserError):
            self.env["sc.quality.rectification"].create(
                {
                    "issue_id": empty_issue.id,
                    "result": "Invalid rectification",
                }
            )
        with self.assertRaises(UserError):
            self.env["sc.quality.recheck"].create(
                {
                    "issue_id": empty_issue.id,
                    "result": "passed",
                }
            )
        empty_issue.invalidate_recordset()
        self.assertEqual(empty_issue.state, "draft")

    def test_safety_issue_rectification_recheck_business_flow(self):
        project = self._create_project("P0 Project Safety Issue Flow", with_boq=True)
        issue = self.env["sc.safety.issue"].create(
            {
                "name": "P0 Safety Issue Flow",
                "project_id": project.id,
                "location": "B2",
                "description": "Missing edge protection",
            }
        )

        issue.action_submit()
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "submitted")
        self.env["sc.safety.rectification"].create(
            {
                "issue_id": issue.id,
                "result": "Installed guardrail",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rectifying")
        issue.action_request_recheck()
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rechecking")
        self.env["sc.safety.recheck"].create(
            {
                "issue_id": issue.id,
                "result": "failed",
                "comment": "Guardrail needs reinforcement",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "rectifying")
        issue.action_request_recheck()
        self.env["sc.safety.recheck"].create(
            {
                "issue_id": issue.id,
                "result": "passed",
                "comment": "Accepted",
            }
        )
        issue.invalidate_recordset()
        self.assertEqual(issue.state, "closed")
        self.assertTrue(issue.closed_date)

    def test_safety_issue_blocks_invalid_state_or_missing_anchor(self):
        project = self._create_project("P0 Project Safety Issue Block", with_boq=True)
        empty_issue = self.env["sc.safety.issue"].create(
            {
                "name": "P0 Empty Safety Issue",
                "project_id": project.id,
            }
        )

        with self.assertRaises(UserError):
            empty_issue.action_submit()
        with self.assertRaises(UserError):
            empty_issue.action_start_rectification()
        with self.assertRaises(UserError):
            self.env["sc.safety.rectification"].create(
                {
                    "issue_id": empty_issue.id,
                    "result": "Invalid rectification",
                }
            )
        with self.assertRaises(UserError):
            self.env["sc.safety.recheck"].create(
                {
                    "issue_id": empty_issue.id,
                    "result": "passed",
                }
            )
        empty_issue.invalidate_recordset()
        self.assertEqual(empty_issue.state, "draft")

    def test_safety_plan_and_disclosure_business_flow(self):
        project = self._create_project("P0 Project Safety Plan Flow", with_boq=True)
        plan = self.env["sc.safety.plan"].create(
            {
                "name": "P0 Safety Plan Flow",
                "project_id": project.id,
                "description": "Safety plan content",
            }
        )

        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.review_ids)

        disclosure = self.env["sc.safety.disclosure"].create(
            {
                "name": "P0 Safety Disclosure Flow",
                "project_id": project.id,
                "safety_plan_id": plan.id,
                "participant_note": "Foreman and crew",
                "content": "Edge protection and daily inspection",
            }
        )
        disclosure.action_submit()
        disclosure.invalidate_recordset()
        self.assertEqual(disclosure.state, "approved")
        self.assertFalse(disclosure.review_ids)

    def test_safety_plan_and_disclosure_block_invalid_anchor_or_state(self):
        project = self._create_project("P0 Project Safety Plan Block", with_boq=True)
        empty_plan = self.env["sc.safety.plan"].create(
            {
                "name": "P0 Empty Safety Plan",
                "project_id": project.id,
            }
        )

        with self.assertRaises(UserError):
            empty_plan.action_submit()
        with self.assertRaises(UserError):
            empty_plan.action_approve()
        empty_plan.invalidate_recordset()
        self.assertEqual(empty_plan.state, "draft")

        unapproved_plan = self.env["sc.safety.plan"].create(
            {
                "name": "P0 Unapproved Safety Plan",
                "project_id": project.id,
                "description": "Safety plan content",
            }
        )
        disclosure = self.env["sc.safety.disclosure"].create(
            {
                "name": "P0 Blocked Safety Disclosure",
                "project_id": project.id,
                "safety_plan_id": unapproved_plan.id,
                "participant_note": "Crew",
                "content": "Safety briefing",
            }
        )
        with self.assertRaises(UserError):
            disclosure.action_submit()
        disclosure.write({"safety_plan_id": False, "content": False})
        with self.assertRaises(UserError):
            disclosure.action_submit()
        disclosure.invalidate_recordset()
        self.assertEqual(disclosure.state, "draft")

    def test_safety_disclosure_rejects_cross_project_plan_for_ordinary_actor(self):
        home = self._create_project("Safety disclosure source project")
        other = self._create_project("Safety disclosure alternate project")
        groups = self.env.ref("base.group_user") | self.env.ref(
            "smart_construction_core.group_sc_role_safety_quality_manager"
        )
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Safety disclosure author",
            "login": "safety-disclosure-author-1470",
            "notification_type": "inbox",
            "company_id": self.company.id,
            "company_ids": [(6, 0, self.company.ids)],
            "groups_id": [(6, 0, groups.ids)],
        })
        home.write({"user_id": actor.id})
        other.write({"user_id": actor.id})
        assert_safety_disclosure_project_scope(self, self.env(user=actor.id, su=False), home, other)

    def test_project_risk_action_claim_escalate_close_business_flow(self):
        project = self._create_project("P0 Project Risk Action Flow", with_boq=True)
        action = self.env["project.risk.action"].create(
            {
                "name": "P0 Risk Action Flow",
                "project_id": project.id,
                "risk_level": "high",
            }
        )

        action.action_claim()
        action.invalidate_recordset()
        self.assertEqual(action.state, "claimed")
        self.assertEqual(action.owner_id, self.env.user)
        action.action_escalate(note="Escalate to project manager")
        action.invalidate_recordset()
        self.assertEqual(action.state, "escalated")
        self.assertIn("Escalate to project manager", action.note)
        action.action_close(note="Handled")
        action.invalidate_recordset()
        self.assertEqual(action.state, "closed")
        self.assertIn("Handled", action.note)

    def test_project_risk_action_blocks_invalid_state_or_missing_owner(self):
        project = self._create_project("P0 Project Risk Action Block", with_boq=True)
        action = self.env["project.risk.action"].create(
            {
                "name": "P0 Risk Action Block",
                "project_id": project.id,
                "risk_level": "critical",
            }
        )

        with self.assertRaises(UserError):
            action.action_close()
        action.action_escalate(note="Urgent")
        action.invalidate_recordset()
        self.assertEqual(action.state, "escalated")
        with self.assertRaises(UserError):
            action.action_claim()
        with self.assertRaises(UserError):
            action.action_close()
        action.write({"owner_id": self.env.user.id})
        action.action_close(note="Closed")
        with self.assertRaises(UserError):
            action.action_escalate(note="Invalid after close")
        action.invalidate_recordset()
        self.assertEqual(action.state, "closed")

    def test_hazard_source_and_safety_patrol_business_flow(self):
        project = self._create_project("P0 Project Hazard Patrol Flow", with_boq=True)
        hazard = self.env["sc.hazard.source"].create(
            {
                "name": "P0 Hazard Flow",
                "project_id": project.id,
                "location": "Tower crane area",
                "valid_from": fields.Date.today(),
                "valid_to": fields.Date.today(),
            }
        )

        hazard.action_report()
        hazard.invalidate_recordset()
        self.assertEqual(hazard.state, "reported")
        hazard.action_control()
        hazard.invalidate_recordset()
        self.assertEqual(hazard.state, "controlled")
        self.assertEqual(hazard.control_status, "controlled")
        hazard.action_close()
        hazard.invalidate_recordset()
        self.assertEqual(hazard.state, "closed")

        task = self.env["sc.safety.patrol.task"].create(
            {
                "name": "P0 Safety Patrol Flow",
                "project_id": project.id,
                "planned_date": fields.Date.today(),
                "score": 90.0,
                "pass_rate": 95.0,
            }
        )
        task.action_plan()
        task.invalidate_recordset()
        self.assertEqual(task.state, "planned")
        task.action_done()
        task.invalidate_recordset()
        self.assertEqual(task.state, "done")

    def test_hazard_source_and_safety_patrol_block_invalid_anchor_or_state(self):
        project = self._create_project("P0 Project Hazard Patrol Block", with_boq=True)
        hazard = self.env["sc.hazard.source"].create(
            {
                "name": "P0 Empty Hazard",
                "project_id": project.id,
                "valid_from": fields.Date.today(),
                "valid_to": fields.Date.today(),
            }
        )

        with self.assertRaises(UserError):
            hazard.action_report()
        hazard.write({"location": "Lift entrance", "valid_from": fields.Date.today(), "valid_to": fields.Date.today()})
        hazard.action_report()
        with self.assertRaises(UserError):
            hazard.action_report()
        with self.assertRaises(UserError):
            hazard.action_close()
        hazard.invalidate_recordset()
        self.assertEqual(hazard.state, "reported")

        task = self.env["sc.safety.patrol.task"].create(
            {
                "name": "P0 Empty Safety Patrol",
                "project_id": project.id,
            }
        )
        with self.assertRaises(UserError):
            task.action_plan()
        task.write({"planned_date": fields.Date.today(), "pass_rate": 120.0})
        task.action_plan()
        with self.assertRaises(UserError):
            task.action_done()
        task.invalidate_recordset()
        self.assertEqual(task.state, "planned")

    def test_settlement_adjustment_confirm_cancel_business_flow(self):
        project = self._create_project("P0 Project Settlement Adjustment Flow", with_boq=True)
        partner = self._create_partner("P0 Settlement Adjustment Partner")
        contract = self._create_contract(project, partner)
        purchase_order = self._create_purchase_order(partner)
        settlement = self._create_settlement_order(
            project,
            partner,
            contract,
            amount=100.0,
            state="approve",
            purchase_orders=purchase_order,
        )
        adjustment = self.env["sc.settlement.adjustment"].create(
            {
                "settlement_id": settlement.id,
                "adjustment_type": "deduction",
                "item_name": "P0 Deduction",
                "amount": 10.0,
            }
        )

        adjustment.action_confirm()
        adjustment.invalidate_recordset()
        settlement.invalidate_recordset()
        self.assertEqual(adjustment.state, "confirmed")
        self.assertEqual(adjustment.signed_amount, -10.0)
        self.assertEqual(settlement.adjustment_total, -10.0)
        self.assertEqual(settlement.amount_after_adjustment, 90.0)
        adjustment.action_cancel()
        adjustment.invalidate_recordset()
        self.assertEqual(adjustment.state, "cancel")

    def test_settlement_adjustment_blocks_invalid_anchor_or_state(self):
        project = self._create_project("P0 Project Settlement Adjustment Block", with_boq=True)
        partner = self._create_partner("P0 Settlement Adjustment Block Partner")
        contract = self._create_contract(project, partner)
        adjustment = self.env["sc.settlement.adjustment"].create(
            {
                "project_id": project.id,
                "partner_id": partner.id,
                "adjustment_type": "addition",
                "amount": 10.0,
            }
        )

        with self.assertRaises(UserError):
            adjustment.action_confirm()
        adjustment.write({"item_name": "P0 Addition"})
        with self.assertRaises(UserError):
            adjustment.action_confirm()
        adjustment.write({"contract_id": contract.id, "amount": 0.0})
        with self.assertRaises(UserError):
            adjustment.action_confirm()
        adjustment.write({"amount": 20.0})
        adjustment.action_cancel()
        with self.assertRaises(UserError):
            adjustment.action_confirm()
        adjustment.invalidate_recordset()
        self.assertEqual(adjustment.state, "cancel")

    def test_project_progress_entry_submit_business_flow(self):
        project = self._create_project("P0 Project Progress Entry Flow", with_boq=True)
        wbs = self.env["construction.work.breakdown"].create(
            {
                "name": "P0 Progress WBS",
                "code": "P0-WBS",
                "project_id": project.id,
                "level_type": "work_package",
            }
        )
        entry = self.env["project.progress.entry"].create(
            {
                "project_id": project.id,
                "wbs_id": wbs.id,
                "qty_done": 5.0,
                "qty_cum": 5.0,
                "progress_rate": 50.0,
            }
        )

        entry.action_submit_progress()
        entry.invalidate_recordset()
        self.assertEqual(entry.state, "submitted")
        with self.assertRaises(UserError):
            entry.write({"qty_done": 6.0})

    def test_project_progress_entry_blocks_invalid_anchor_or_state(self):
        project = self._create_project("P0 Project Progress Entry Block", with_boq=True)
        wbs = self.env["construction.work.breakdown"].create(
            {
                "name": "P0 Progress Block WBS",
                "code": "P0-WBS-BLOCK",
                "project_id": project.id,
                "level_type": "work_package",
            }
        )
        entry = self.env["project.progress.entry"].create(
            {
                "project_id": project.id,
                "wbs_id": wbs.id,
                "progress_rate": 10.0,
            }
        )

        with self.assertRaises(UserError):
            entry.action_submit_progress()
        entry.write({"qty_done": 1.0, "progress_rate": 120.0})
        with self.assertRaises(UserError):
            entry.action_submit_progress()
        entry.write({"progress_rate": 10.0})
        entry.action_submit_progress()
        with self.assertRaises(UserError):
            entry.action_submit_progress()
        entry.invalidate_recordset()
        self.assertEqual(entry.state, "submitted")

    def test_material_plan_submit_approve_done_business_flow(self):
        project = self._create_project("P0 Material Plan Flow", with_boq=True)
        manager = self._create_material_manager()
        catalog = self._create_material_catalog("P0 Material Plan Catalog")
        plan = self.env["project.material.plan"].create(
            {
                "project_id": project.id,
                "date_plan": fields.Date.today(),
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "material_catalog_id": catalog.id,
                            "quantity": 5.0,
                        },
                    )
                ],
            }
        )

        plan.with_user(manager).action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "submit")
        self.assertTrue(plan.review_ids)
        self.env.cr.execute(
            "UPDATE project_material_plan SET validation_status=%s WHERE id=%s",
            ("validated", plan.id),
        )
        plan.invalidate_recordset()
        plan.with_user(manager).action_on_tier_approved()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        plan.with_user(manager).action_done()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "done")

    def test_material_plan_blocks_invalid_anchor_or_state_jump(self):
        project = self._create_project("P0 Material Plan Block", with_boq=True)
        manager = self._create_material_manager("p0_material_manager_state_closure_block")
        catalog = self._create_material_catalog("P0 Material Plan Block Catalog")
        plan = self.env["project.material.plan"].create(
            {
                "project_id": project.id,
                "date_plan": fields.Date.today(),
                "line_ids": [(0, 0, {"quantity": 5.0})],
            }
        )

        with self.assertRaises(UserError):
            plan.with_user(manager).action_submit()
        plan.line_ids.write({"material_catalog_id": catalog.id, "quantity": 0.0})
        with self.assertRaises(UserError):
            plan.with_user(manager).action_submit()
        plan.line_ids.write({"quantity": 5.0})
        with self.assertRaises(UserError):
            plan.with_user(manager).action_done()
        plan.with_user(manager).action_submit()
        with self.assertRaises(UserError):
            plan.with_user(manager).action_submit()
        with self.assertRaises(UserError):
            plan.with_user(manager).action_on_tier_approved()
        self.env.cr.execute(
            "UPDATE project_material_plan SET validation_status=%s WHERE id=%s",
            ("validated", plan.id),
        )
        plan.invalidate_recordset()
        plan.with_user(manager).action_on_tier_approved()
        plan.with_user(manager).action_done()
        with self.assertRaises(UserError):
            plan.with_user(manager).action_cancel()

    def test_material_purchase_stock_and_settlement_business_flow(self):
        project = self._create_project("P0 Material Flow", with_boq=True)
        supplier = self._create_partner("P0 Material Supplier")
        product = self.env["product.product"].create(
            {
                "name": "P0 Material Product",
                "type": "product",
                "uom_id": self.uom_unit.id,
                "uom_po_id": self.uom_unit.id,
            }
        )

        request = self.env["sc.material.purchase.request"].create(
            {
                "project_id": project.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "product_uom_id": self.uom_unit.id,
                            "qty": 10.0,
                            "estimated_unit_price": 5.0,
                        },
                    )
                ],
            }
        )
        request.action_submit()
        self.assertEqual(request.state, "approved")
        self.assertFalse(request.review_ids)

        acceptance = self.env["sc.material.acceptance"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "purchase_request_id": request.id,
            }
        )
        acceptance.line_ids.write({"received_qty": 10, "accepted_qty": 10, "result": "accepted"})
        acceptance.action_submit()
        acceptance.action_accept()
        self.assertEqual(acceptance.state, "accepted")

        inbound = self.env["sc.material.inbound"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "acceptance_id": acceptance.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "acceptance_line_id": acceptance.line_ids.id,
                            "product_id": product.id,
                            "product_uom_id": self.uom_unit.id,
                            "qty": 10.0,
                            "unit_price": 5.0,
                        },
                    )
                ],
            }
        )
        inbound.action_submit()
        inbound.action_receive()
        self.assertEqual(inbound.state, "received")

        warehouse = self.env["stock.warehouse"].search([("company_id", "=", project.company_id.id)], limit=1)
        location = protected_material_storage(self.env, warehouse)
        receive_project_material(self.env, project, warehouse, product, 10, supplier=supplier, location=location)
        outbound = self.env["sc.material.outbound"].create(
            {
                "project_id": project.id, "warehouse_id": warehouse.id, "source_location_id": location.id,
                "receiver_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "product_uom_id": self.uom_unit.id,
                            "qty": 3.0,
                        },
                    )
                ],
            }
        )
        outbound.action_submit()
        outbound.action_issue()
        self.assertEqual(outbound.state, "issued")

        rfq = self.env["sc.material.rfq"].create(
            {
                "project_id": project.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "supplier_id": supplier.id,
                            "product_id": product.id,
                            "product_uom_id": self.uom_unit.id,
                            "qty": 10.0,
                            "unit_price": 5.0,
                            "selected": True,
                        },
                    )
                ],
            }
        )
        rfq.action_submit()
        rfq.action_select()
        self.assertEqual(rfq.state, "selected")

        settlement = self.env["sc.material.settlement"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "product_uom_id": self.uom_unit.id,
                            "qty": 10.0,
                            "unit_price": 5.0,
                        },
                    )
                ],
            }
        )
        settlement.action_submit()
        settlement.action_confirm()
        self.assertEqual(settlement.state, "confirmed")

    def test_material_flow_blocks_invalid_state_jump_or_late_cancel(self):
        # 未配置审批规则时，终端办理动作从 draft 一步完成；本用例验证该路径下的终态与守卫。
        project = self._create_project("P0 Material Block", with_boq=True)
        supplier = self._create_partner("P0 Material Block Supplier")
        product = self.env["product.product"].create(
            {
                "name": "P0 Material Block Product",
                "type": "product",
                "uom_id": self.uom_unit.id,
                "uom_po_id": self.uom_unit.id,
            }
        )
        line_vals = {
            "product_id": product.id,
            "product_uom_id": self.uom_unit.id,
            "qty": 1.0,
        }

        request = self.env["sc.material.purchase.request"].create(
            {"project_id": project.id, "line_ids": [(0, 0, line_vals)]}
        )
        with self.assertRaisesRegex(UserError, "没有审批实例"):
            request.action_approve()
        request.action_submit()
        self.assertEqual(request.state, "approved")
        with self.assertRaisesRegex(UserError, "没有审批实例"):
            request.action_approve()
        with self.assertRaises(ValidationError):
            request.action_cancel()

        acceptance = self.env["sc.material.acceptance"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [(0, 0, {"product_id": product.id, "received_qty": 1.0, "accepted_qty": 1.0, "result": "accepted"})],
            }
        )
        acceptance.action_accept()
        with self.assertRaises(ValidationError):
            acceptance.action_cancel()

        inbound = self.env["sc.material.inbound"].create(
            {"project_id": project.id, "line_ids": [(0, 0, line_vals)]}
        )
        inbound.action_receive()
        with self.assertRaises(ValidationError):
            inbound.action_cancel()

        warehouse = self.env["stock.warehouse"].search([("company_id", "=", project.company_id.id)], limit=1)
        location = protected_material_storage(self.env, warehouse)
        receive_project_material(self.env, project, warehouse, product, 1, supplier=supplier, location=location)
        outbound = self.env["sc.material.outbound"].create(
            {"project_id": project.id, "warehouse_id": warehouse.id, "source_location_id": location.id, "line_ids": [(0, 0, line_vals)]}
        )
        outbound.action_issue()
        with self.assertRaises(ValidationError):
            outbound.action_cancel()

        rfq = self.env["sc.material.rfq"].create(
            {
                "project_id": project.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "supplier_id": supplier.id,
                            "product_id": product.id,
                            "qty": 1.0,
                            "unit_price": 1.0,
                            "selected": True,
                        },
                    )
                ],
            }
        )
        rfq.action_select()
        with self.assertRaises(ValidationError):
            rfq.action_cancel()

        settlement = self.env["sc.material.settlement"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "qty": 1.0,
                            "unit_price": 1.0,
                        },
                    )
                ],
            }
        )
        settlement.action_confirm()
        with self.assertRaises(ValidationError):
            settlement.action_cancel()

    def test_direct_handling_refuses_when_approval_rule_configured(self):
        """在册审批规则下，一步办理必须 fail-closed，不得绕过提交与审批。"""
        service = self.env["sc.approval.policy"]
        company = self.env.company
        project = self._create_project("P0 Direct Handling Gate", with_boq=True)
        supplier = self._create_partner("P0 Direct Handling Supplier")
        product = self.env["product.product"].create(
            {
                "name": "P0 Direct Handling Product",
                "type": "product",
                "uom_id": self.uom_unit.id,
                "uom_po_id": self.uom_unit.id,
            }
        )
        usage = self.env["sc.labor.usage"].create(
            {
                "project_id": project.id,
                "contractor_id": supplier.id,
                "labor_team": "P0 Gate Team",
                "work_content": "P0 gate work",
                "worker_qty": 2.0,
                "work_hours": 8.0,
            }
        )
        acceptance = self.env["sc.material.acceptance"].create(
            {
                "project_id": project.id,
                "supplier_id": supplier.id,
                "line_ids": [(0, 0, {"product_id": product.id, "received_qty": 1.0, "accepted_qty": 1.0, "result": "accepted"})],
            }
        )
        policies = service.create(
            [
                {
                    "name": "P0 办理门禁-用工审批规则",
                    "code": "test.p0.gate.labor.usage",
                    "target_model": "sc.labor.usage",
                    "approval_required": True,
                    "mode": "single",
                    "company_id": company.id,
                },
                {
                    "name": "P0 办理门禁-验收审批规则",
                    "code": "test.p0.gate.material.acceptance",
                    "target_model": "sc.material.acceptance",
                    "approval_required": True,
                    "mode": "single",
                    "company_id": company.id,
                },
            ]
        )
        self.assertTrue(service.is_approval_required("sc.labor.usage", company=company))
        self.assertTrue(service.is_approval_required("sc.material.acceptance", company=company))
        with self.assertRaises(UserError):
            usage.action_confirm()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "draft")
        with self.assertRaises(UserError):
            acceptance.action_accept()
        acceptance.invalidate_recordset()
        self.assertEqual(acceptance.state, "draft")

        # 停用审批规则后，同一终端动作一步完成。
        policies.write({"active": False})
        self.assertFalse(service.is_approval_required("sc.labor.usage", company=company))
        self.assertFalse(service.is_approval_required("sc.material.acceptance", company=company))
        usage.action_confirm()
        usage.invalidate_recordset()
        self.assertEqual(usage.state, "confirmed")
        acceptance.action_accept()
        acceptance.invalidate_recordset()
        self.assertEqual(acceptance.state, "accepted")

    def test_payment_write_approved_requires_tier(self):
        project = self._create_project("P0 Project Tier", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")

        pr = self.env["payment.request"].sudo().create(
            {
                "name": "P0 PR Tier",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "draft",
            }
        )
        with self.assertRaises(UserError):
            pr.write({"state": "approved"})

    def test_settlement_cancel_blocked_when_payments_exist(self):
        project = self._create_project("P0 Project Cancel", with_boq=True)
        partner = self._create_partner()
        contract = self._create_contract(project, partner)
        self._enable_funding(project, cap=1000.0)
        settlement = self._create_settlement_order(project, partner, contract, amount=100.0, state="approve")

        self._approved_payment_fixture(
            {
                "name": "P0 PR Linked",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_id": settlement.id,
                "amount": 10.0,
                "state": "approve",
            }
        )
        with self.assertRaises(UserError):
            settlement.action_cancel()


@tagged("post_install", "-at_install", "sc_gate", "p0_state")
class TestDeclaredStateTableIsTheOnlyStateWriter(BusinessTransactionCase):
    """The declared table must be the only writer of a record lifecycle.

    Before this guard the legal edges lived in the per-action
    ``if state not in (...)`` checks, so a bare ``write({"state": ...})`` could
    jump anywhere that list happened not to cover - and ``closed``/``cancel``
    were only terminal by accident. The table is now consulted on every write
    and only a declared writer may lift the direct-write guard.
    """

    def setUp(self):
        super().setUp()
        self.env.user.groups_id = [
            (4, self.env.ref("smart_construction_core.group_sc_cap_project_manager").id)
        ]
        self.company = self.env.company
        owner = self.env["res.partner"].create({"name": "State Fact Owner"})
        self.project = self.env["project.project"].create(
            {
                "name": "State Fact Project",
                "company_id": self.company.id,
                "owner_id": owner.id,
                "manager_id": self.env.user.id,
            }
        )
        self.partner = self.env["res.partner"].create({"name": "State Fact Partner"})
        tax_group = self.env["account.tax.group"].create({
            "name": "State Fact VAT", "company_id": self.company.id,
            "country_id": self.env.ref("base.cn").id,
        })
        self.tax = self.env["account.tax"].create(
            {
                "name": "State Fact VAT 9%",
                "tax_group_id": tax_group.id,
                "country_id": self.env.ref("base.cn").id,
                "amount": 9.0,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include": False,
                "company_id": self.company.id,
            }
        )

    def _contract(self, **overrides):
        vals = {
            "subject": "State Fact Contract",
            "type": "in",
            "project_id": self.project.id,
            "partner_id": self.partner.id,
            "tax_id": self.tax.id,
        }
        vals.update(overrides)
        return self.env["construction.contract"].create(vals)

    def _general_contract(self):
        return self.env["sc.general.contract"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_name": "State Fact 一般合同",
                "contract_type": "材料采购",
                "amount_total": 100.0,
            }
        )

    def _settlement(self, state="draft"):
        vals = {
            "project_id": self.project.id,
            "partner_id": self.partner.id,
            "amount": 100.0,
            "date_settle": fields.Date.today(),
        }
        if state != "draft":
            vals["state"] = state
        return self.env["project.settlement"].with_context(
            allow_legacy_settlement_write=True
        ).create(vals)

    def test_contract_rejects_a_bare_state_write(self):
        contract = self._contract()
        with self.assertRaises(UserError) as caught:
            contract.write({"state": "closed"})
        self.assertIn("CONTRACT_GUARD_DIRECT_STATE_WRITE", str(caught.exception))
        self.assertEqual(contract.state, "draft")

    def test_contract_rejects_an_undeclared_edge_from_a_declared_writer(self):
        contract = self._contract()
        with self.assertRaises(UserError) as caught:
            contract.with_context(allow_transition=True).write({"state": "closed"})
        self.assertIn("P0_STATE_ILLEGAL_TRANSITION", str(caught.exception))
        self.assertEqual(contract.state, "draft")

    def test_contract_declares_closed_and_cancel_as_terminal(self):
        # The demo database carries live tier definitions for 项目合同, so the
        # draft -> confirmed write is gated by base_tier_validation. The declared
        # table is therefore asserted directly and the record-level proof uses the
        # edges that do not cross that approval gate.
        transitions = ScStateMachine.transitions(ScStateMachine.CONTRACT)
        self.assertEqual(transitions["closed"], set(), "已关闭 must declare no edge at all")
        self.assertEqual(
            transitions["cancel"], {"draft"},
            "已取消 declares only the controlled reopen, never an approval jump",
        )
        contract = self._contract()
        contract.action_cancel()
        self.assertEqual(contract.state, "cancel")
        with self.assertRaises(UserError) as caught:
            contract.with_context(allow_transition=True).write({"state": "closed"})
        self.assertIn("P0_STATE_ILLEGAL_TRANSITION", str(caught.exception))
        with self.assertRaises(UserError):
            contract.with_context(allow_transition=True).write({"state": "confirmed"})
        self.assertEqual(contract.state, "cancel")

    def test_contract_reopen_is_the_declared_cancel_edge(self):
        contract = self._contract()
        contract.action_cancel()
        self.assertEqual(contract.state, "cancel")
        contract.action_reset_draft()
        self.assertEqual(contract.state, "draft")

    def test_settlement_rejects_a_bare_state_write(self):
        settlement = self._settlement()
        with self.assertRaises(UserError) as caught:
            settlement.write({"state": "confirmed"})
        self.assertIn("SETTLEMENT_GUARD_DIRECT_STATE_WRITE", str(caught.exception))
        self.assertEqual(settlement.state, "draft")

    def test_settlement_walks_only_the_declared_ladder(self):
        settlement = self._settlement()
        settlement.action_confirm()
        self.assertEqual(settlement.state, "confirmed")
        settlement.action_done()
        self.assertEqual(settlement.state, "done")
        with self.assertRaises(UserError):
            settlement.with_context(allow_transition=True).write({"state": "draft"})

    def test_general_contract_declares_no_draft_to_signed_edge(self):
        transitions = ScStateMachine.transitions(ScStateMachine.GENERAL_CONTRACT)
        self.assertEqual(transitions["draft"], {"under_review", "confirmed", "cancel"})
        self.assertEqual(transitions["under_review"], {"draft", "confirmed", "cancel"})
        self.assertNotIn("signed", transitions["draft"])
        self.assertEqual(transitions["signed"], set(), "已签署 is the published terminal state")
        self.assertEqual(transitions["legacy_confirmed"], set())

        contract = self._general_contract()
        with self.assertRaises(UserError) as caught:
            contract.with_context(allow_transition=True).write({"state": "signed"})
        self.assertIn("P0_STATE_ILLEGAL_TRANSITION", str(caught.exception))
        contract.with_context(allow_transition=True).write({"state": "cancel"})
        self.assertEqual(contract.state, "cancel")
        with self.assertRaises(UserError):
            contract.with_context(allow_transition=True).write({"state": "confirmed"})

    def test_settlement_order_enforces_the_declared_table(self):
        transitions = ScStateMachine.transitions(ScStateMachine.SETTLEMENT_ORDER)
        self.assertIn("approve", transitions["draft"])
        self.assertNotIn("done", transitions["draft"])
        self.assertFalse(
            hasattr(type(self.env["sc.settlement.order"]), "_LIFECYCLE_TRANSITIONS"),
            "the model must not keep a private copy of the declared table",
        )
        contract = self._contract()
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": contract.id,
                "settlement_type": "out",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "State Fact Line",
                            "contract_id": contract.id,
                            "qty": 1.0,
                            "price_unit": 10.0,
                        },
                    )
                ],
            }
        )
        settlement._write_lifecycle("submit")
        self.assertEqual(settlement.state, "submit")
        settlement._write_lifecycle("draft")
        self.assertEqual(settlement.state, "draft")
        with self.assertRaises(AccessError):
            settlement._write_lifecycle("done")
        with self.assertRaises(AccessError):
            settlement.write({"state": "approve"})
