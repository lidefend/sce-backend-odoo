# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests.common import tagged

from odoo.addons.smart_construction_core.tests.business_case import BusinessTransactionCase

from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

@tagged("post_install", "-at_install", "workflow_contract_backend")
class TestWorkflowContractBackend(BusinessTransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.user = self.env.user
        self.project = self.env["project.project"].create({
            "name": "Workflow Contract Project",
            "company_id": self.company.id,
            "user_id": self.user.id,
            "manager_id": self.user.id,
        })
        self.partner = self.env["res.partner"].create({
            "name": "Workflow Contract Partner",
            "company_id": self.company.id,
        })
        self.tax_group = self.env["account.tax.group"].create({
            "name": "Workflow Contract Tax Group",
            "company_id": self.company.id,
        })
        self.tax = self.env["account.tax"].create(
            {
                "name": "Workflow Contract VAT 9%",
                "amount": 9.0,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include": False,
                "country_id": self.env.ref("base.cn").id,
                "tax_group_id": self.tax_group.id,
                "company_id": self.company.id,
            }
        )
        self.contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Contract",
                "type": "in",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "tax_id": self.tax.id,
                "company_id": self.company.id,
            }
        )

    def _set_record_state(self, record, state, **values):
        payload = {"state": state, **values}
        assignments = ", ".join(f"{name} = %s" for name in payload)
        self.env.cr.execute(
            f'UPDATE "{record._table}" SET {assignments} WHERE id = %s',
            [*payload.values(), record.id],
        )
        record.invalidate_recordset(list(payload))
        return record

    def test_general_contract_signed_declares_no_transition(self):
        """A signed 一般合同（公司）must not advertise a transition it refuses.

        The profile published `cancel` on `signed`, but `action_cancel` accepts
        only `draft` / `confirmed` and
        `test_p0_state_closure.test_general_contract_blocks_invalid_anchor_or_terminal_cancel`
        locks that refusal, so the declared button's only outcome was a
        UserError. The terminal record is materialised the same way its
        `legacy_confirmed` sibling is, so the declaration is compared with the
        model's own precondition on one record and the check does not depend on
        whether the deployment carries an approval policy for the model; the P0
        test already owns proving the declared ladder reaches `signed`.
        """
        contract_record = self.env["sc.general.contract"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_name": "Workflow Contract Signed",
                "contract_type": "材料采购",
                "amount_total": 100.0,
                "state": "signed",
            }
        )
        self.assertEqual(contract_record.state, "signed")

        view = self.env.ref("smart_construction_core.view_sc_general_contract_form")
        self.assertFalse(ProductCapabilityContractFacts._native_buttons(view, record=contract_record))
        with self.assertRaises(UserError):
            contract_record.action_cancel()

    def test_settlement_missing_lines_disables_submit(self):
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
            }
        )

        guidance = settlement.submit_action_guidance
        self.assertEqual(settlement.state, "draft")
        self.assertEqual(guidance["method"], "action_submit")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "SETTLEMENT_MISSING_LINES")
        with self.assertRaises(UserError):
            settlement.action_submit()

    def test_settlement_invalid_line_gate_matches_backend_submit_guard(self):
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "line_ids": [
                    (0, 0, {"name": "valid-line", "contract_id": self.contract.id, "qty": 1.0, "price_unit": 100.0}),
                    (0, 0, {"name": "invalid-line", "contract_id": self.contract.id, "qty": 0.0, "price_unit": 1.0}),
                ],
            }
        )

        guidance = settlement.submit_action_guidance
        self.assertEqual(settlement.state, "draft")
        self.assertEqual(guidance["method"], "action_submit")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "SETTLEMENT_INVALID_LINE_QTY")
        with self.assertRaises(UserError):
            settlement.action_submit()

    def test_payment_form_editability_is_a_model_fact(self):
        payment = self.env["payment.request"]
        for state, can_save in (("draft", True), ("rejected", True), ("approved", False)):
            with self.subTest(state=state):
                self.assertEqual(payment.new({"state": state})._sc_can_save_form(), can_save)

    def test_construction_contract_cancel_does_not_depend_on_user_email(self):
        user = self.env["res.users"].create(
            {
                "name": "Workflow Contract User Without Email",
                "login": "workflow_contract_no_email",
                "company_id": self.company.id,
                "company_ids": [(6, 0, [self.company.id])],
                "groups_id": [
                    (6, 0, [
                        self.env.ref("base.group_user").id,
                        self.env.ref("smart_construction_core.group_sc_cap_business_initiator").id,
                        self.env.ref("smart_construction_core.group_sc_cap_contract_user").id,
                        self.env.ref("smart_construction_core.group_sc_cap_finance_read").id,
                    ])
                ],
            }
        )
        self.assertFalse(user.email)
        self.project.write({"user_id": user.id})

        self.contract.with_user(user).action_cancel()

        self.assertEqual(self.contract.state, "cancel")

    def test_payment_execution_missing_request_disables_submit_and_backend_blocks_confirm(self):
        execution = self.env["sc.payment.execution"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "paid_amount": 100.0,
                "payment_account_no": "payer-001",
                "receipt_account_no": "payee-001",
            }
        )

        guidance = execution.submit_action_guidance
        self.assertEqual(execution.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "PAYMENT_EXECUTION_MISSING_REQUEST")
        with self.assertRaises(UserError):
            execution.action_confirm()

    def test_paid_payment_execution_keeps_field_scoped_reversal_editability(self):
        execution = self._set_record_state(self.env["sc.payment.execution"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "paid_amount": 100.0,
                "payment_account_no": "payer-001",
                "receipt_account_no": "payee-001",
            }
        ), "paid")

        self.assertEqual(execution.state, "paid")
        self.assertTrue(execution._sc_can_save_form())
        view = self.env.ref("smart_construction_core.view_sc_payment_execution_form")
        buttons = ProductCapabilityContractFacts._native_buttons(view, record=execution)
        self.assertIn("action_reverse_payment", {button["name"] for button in buttons})

    def test_receipt_income_missing_request_disables_submit_and_backend_blocks_confirm(self):
        receipt_contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Receipt Contract",
                "type": "out",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "company_id": self.company.id,
            }
        )
        receipt = self.env["sc.receipt.income"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": receipt_contract.id,
                "amount": 100.0,
                "receiving_account_no": "receive-001",
            }
        )

        guidance = receipt.submit_action_guidance
        self.assertEqual(receipt.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "RECEIPT_INCOME_MISSING_REQUEST")
        with self.assertRaises(UserError):
            receipt.action_confirm()

    def test_invoice_registration_missing_invoice_no_disables_submit_and_backend_blocks_confirm(self):
        invoice = self.env["sc.invoice.registration"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "amount_total": 100.0,
            }
        )

        guidance = invoice.submit_action_guidance
        self.assertEqual(invoice.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "INVOICE_REGISTRATION_MISSING_INVOICE_NO")
        with self.assertRaises(UserError):
            invoice.action_confirm()

    def test_self_funding_missing_attachment_disables_submit_and_backend_blocks_confirm(self):
        funding = self.env["sc.self.funding.registration"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 100.0,
                "payment_account_name": "Company Account",
                "partner_account_name": "Contractor Account",
            }
        )

        guidance = funding.submit_action_guidance
        self.assertEqual(funding.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "SELF_FUNDING_ATTACHMENT_REQUIRED")
        with self.assertRaises(UserError):
            funding.action_confirm()

    def test_financing_loan_missing_partner_disables_submit_and_backend_blocks_confirm(self):
        loan = self.env["sc.financing.loan"].create(
            {
                "project_id": self.project.id,
                "amount": 100.0,
            }
        )

        guidance = loan.submit_action_guidance
        self.assertEqual(loan.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "FINANCING_LOAN_MISSING_PARTNER")
        with self.assertRaises(UserError):
            loan.action_confirm()

    def test_treasury_reconciliation_missing_ledger_disables_submit_and_backend_blocks_confirm(self):
        reconciliation = self.env["sc.treasury.reconciliation"].create(
            {
                "project_id": self.project.id,
                "system_difference": 0.0,
            }
        )

        guidance = reconciliation.submit_action_guidance
        self.assertEqual(reconciliation.state, "draft")
        self.assertEqual(guidance["method"], "action_confirm")
        self.assertTrue(guidance["blocking"])
        self.assertEqual(guidance["reason_code"], "TREASURY_RECONCILIATION_MISSING_LEDGER")
        with self.assertRaises(UserError):
            reconciliation.action_confirm()
