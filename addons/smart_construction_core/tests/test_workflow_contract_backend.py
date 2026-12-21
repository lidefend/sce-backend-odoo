# -*- coding: utf-8 -*-
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged
from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

from odoo.addons.smart_construction_core import core_extension
from odoo.addons.smart_construction_core.tests.business_case import BusinessTransactionCase

# The delivered `退回草稿` rule: `reopen` maps to `action_reset_draft`, and each of
# these models accepts that method only on a cancelled record.  The map carries the
# native form that renders the same action, so the contract declaration and the arch
# header can be compared instead of drifting apart.
RESET_TO_DRAFT_ENTRIES = {
    "sc.equipment.settlement": "view_sc_equipment_settlement_form",
    "sc.equipment.usage": "view_sc_equipment_usage_form",
    "sc.labor.settlement": "view_sc_labor_settlement_form",
    "sc.labor.usage": "view_sc_labor_usage_form",
    "sc.material.settlement": "view_sc_material_settlement_form",
    "sc.subcontract.register": "view_sc_subcontract_register_form",
    "sc.subcontract.settlement": "view_sc_subcontract_settlement_form",
}


from odoo.addons.smart_core.core.contract_content_extensions import (
    apply_contract_content, requested_content_slots,
)


def _compile_industry_content(env, contract, context):
    context = dict(context or {})
    source = context.pop("source_contract", {})
    context["requested_slots"] = requested_content_slots(contract)
    result = apply_contract_content(contract, core_extension.smart_core_contract_content(env, source, context))
    return result if result != contract else None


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











    def test_industry_layer_owns_no_profile_for_a_foreign_model(self):
        """A user/product module publishes its own workflow projection.

        `sc.partner.import.review` is owned by a customer module, so the
        industry layer must not declare its states, actions or methods.  The
        owning module registers the profile through the P0 registry and this
        service merges it; a model that is absent from the current registry
        keeps its actions undeclared instead of being back-filled here.
        """
        service = self.env["sc.workflow.contract.service"]
        industry_models = set(service.PROFILE_BY_MODEL)
        external = service._external_profile_by_model()
        self.assertTrue(
            industry_models.isdisjoint(set(external)),
            "the industry layer must not declare a profile for a foreign model",
        )
        effective = service.profile_by_model()
        self.assertTrue(industry_models.issubset(set(effective)))
        for model_name in sorted(external):
            with self.subTest(model=model_name):
                if model_name in self.env.registry:
                    self.assertIn(model_name, effective)
                else:
                    self.assertNotIn(model_name, effective)
                    self.assertFalse(service.is_model_supported(model_name))

    def test_an_external_profile_whose_methods_do_not_resolve_stays_undeclared(self):
        """Registration alone must not publish an action the model cannot run."""
        from odoo.addons.smart_core.utils import contract_governance
        from odoo.addons.smart_core.utils import contract_governance_registry

        registered = contract_governance.register_workflow_contract_profile(
            "res.partner",
            {
                "surface_kind": "business_document",
                "state_field": "state",
                "state_phase": {"draft": "draft"},
                "state_actions": {"draft": ["submit"]},
                "method_by_action": {"submit": "action_that_does_not_exist"},
            },
            source="unit.test",
        )
        self.assertTrue(registered)
        try:
            service = self.env["sc.workflow.contract.service"]
            self.assertNotIn("res.partner", service.profile_by_model())
            self.assertFalse(service.is_model_supported("res.partner"))
        finally:
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_REGISTRY.pop("res.partner", None)
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_SOURCES.pop("res.partner", None)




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





    def test_workflow_editability_never_elevates_readonly_page_authority(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "rejected", reject_reason="只读调用者仍不可编辑")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "read"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertEqual(projected["workflowContract"]["editability"], "editable")
        self.assertEqual(projected["statusContract"]["globalStatus"]["pageAuth"], "read")

    def test_workflow_readonly_narrows_effective_form_surface(self):
        payment = self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        )
        self._set_record_state(payment, "approved")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        projected = self._project_with_platform_workflow(
            self.env,
            {
                "statusContract": {
                    "globalStatus": {
                        "pageAuth": "edit",
                        "effectiveRecordCapabilities": {"read": True, "write": True},
                        "effectiveRenderProfile": "edit",
                    }
                },
                "runtimeContract": {},
            },
            source_contract,
        )
        global_status = projected["statusContract"]["globalStatus"]
        self.assertEqual(projected["workflowContract"]["editability"], "readonly")
        self.assertEqual(global_status["pageAuth"], "read")
        self.assertFalse(global_status["effectiveRecordCapabilities"]["write"])
        self.assertEqual(global_status["effectiveRenderProfile"], "readonly")

    def test_workflow_rejected_editability_preserves_existing_edit_authority(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "rejected", reject_reason="允许有能力经办人修正")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "edit"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertEqual(projected["workflowContract"]["editability"], "editable")
        self.assertEqual(projected["statusContract"]["globalStatus"]["pageAuth"], "edit")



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

    def test_platform_contract_injects_workflow_for_existing_form(self):
        claim = self.env["sc.expense.claim"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 50.0,
                "summary": "workflow-hook-smoke",
            }
        )
        source_contract = {
            "model": "sc.expense.claim",
            "view_type": "form",
            "record_id": claim.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "read"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertIsInstance(projected, dict)
        self.assertEqual(projected["workflowContract"]["model"], "sc.expense.claim")
        self.assertEqual(projected["workflowContract"]["businessPhase"], "draft")
        self.assertEqual(projected["workflowContract"]["rawState"], "draft")
        self.assertNotIn("workflowContract", projected["runtimeContract"])
        self.assertEqual(projected["statusContract"]["globalStatus"]["workflowPhase"], "draft")

    def _action(self, contract, key):
        for row in contract["availableActions"]:
            if row["key"] == key:
                return row
        self.fail("missing workflow action: %s" % key)

    def _project_with_platform_workflow(self, env, base_contract, source_contract):
        projected = _compile_industry_content(
            env,
            base_contract,
            {"source_contract": source_contract, "view_type": "form"},
        )
        projected = dict(projected or base_contract)
        inject_workflow_contract(
            env,
            projected,
            source_contract,
            model=source_contract["model"],
            view_type="form",
        )
        return projected

    def _assert_workflow_contract_schema(self, contract, record):
        self.assertEqual(contract["source"]["kind"], "sc_backend_workflow_contract")
        self.assertEqual(contract["model"], record._name)
        self.assertEqual(contract["record_id"], record.id)
        self.assertEqual(contract["availabilityScope"], "record")
        self.assertEqual(contract["stateField"], self.service.PROFILE_BY_MODEL[record._name]["state_field"])
        self.assertIsInstance(contract["rawState"], str)
        self.assertTrue(contract["businessPhase"])
        self.assertTrue(contract["approvalPhase"])
        self.assertIn(contract["editability"], {"editable", "readonly", "locked"})
        self.assertIsInstance(contract["statusbar"], dict)
        self.assertEqual(contract["statusbar"]["field"], contract["stateField"])
        self.assertTrue(contract["statusbar"]["current"])
        self.assertTrue(contract["statusbar"]["readonly"])
        self.assertTrue(contract["statusbar"]["states"])
        self.assertIn(contract["statusbar"]["current"], {row["value"] for row in contract["statusbar"]["states"]})
        self.assertIsInstance(contract["evidenceGate"], list)
        self.assertIsInstance(contract["availableActions"], list)
        for gate in contract["evidenceGate"]:
            self.assertTrue(gate["reasonCode"])
            self.assertTrue(gate["message"])
            self.assertIsInstance(gate["actionKeys"], list)
            self.assertIn(gate["severity"], {"block", "warn", "info"})
        for action in contract["availableActions"]:
            self.assertTrue(action["key"])
            self.assertTrue(action["label"])
            self.assertIn(action["intent"], {"data.write", "server.object"})
            self.assertIn(action["kind"], {"save", "transition", "approval"})
            self.assertIn(action["enabled"], {True, False})
            self.assertEqual(action["target"]["model"], record._name)
            self.assertEqual(action["target"]["id"], record.id)
            self.assertEqual(action["target"]["method"], action["method"])
            if action["enabled"]:
                self.assertEqual(action["reason_code"], "OK")
                self.assertEqual(action["blocked_message"], "")
            else:
                self.assertTrue(action["reason_code"])
                self.assertTrue(action["blocked_message"])


@tagged("post_install", "-at_install", "be_close_01_workflow_contract")
class TestBEClose01WorkflowContract(TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.user = self.env.user
        self.project = self.env["project.project"].create(
            {
                "name": "BE-CLOSE-01 Workflow Project",
                "company_id": self.company.id,
                "user_id": self.user.id,
                "manager_id": self.user.id,
            }
        )
        self.partner = self.env["res.partner"].create(
            {
                "name": "BE-CLOSE-01 Workflow Partner",
                "company_id": self.company.id,
            }
        )
        self.contract = self.env["construction.contract"].create(
            {
                "subject": "BE-CLOSE-01 Workflow Contract",
                "type": "in",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "company_id": self.company.id,
            }
        )

    def _action(self, contract, key):
        for row in contract["availableActions"]:
            if row["key"] == key:
                return row
        self.fail("missing workflow action: %s" % key)
