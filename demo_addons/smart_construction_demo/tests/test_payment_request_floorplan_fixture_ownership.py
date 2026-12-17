# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from ..seed.steps import step_payment_request_floorplan_demo as fixture_step
from ..tools.scenario_loader import load_scenario


@tagged("post_install", "-at_install", "payment_request_fixture_ownership")
class TestPaymentRequestFloorplanFixtureOwnership(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env.ref(
            "smart_construction_demo.sc_demo_contract_in_069_payment",
            raise_if_not_found=False,
        ):
            load_scenario(
                cls.env,
                "s69_payment_ledger_surface",
                ensure_base=False,
                apply_passwords=False,
                commit=False,
            )

    def _values(self, name):
        contract = self.env.ref("smart_construction_demo.sc_demo_contract_in_069_payment")
        return {
            "name": name,
            "type": "pay",
            "project_id": contract.project_id.id,
            "contract_id": contract.id,
            "partner_id": contract.partner_id.id,
            "amount": 1.0,
            "date_request": "2025-08-22",
        }

    def test_reset_refuses_unowned_same_name_record(self):
        name = "TEST-DEMO-PR-UNOWNED"
        xmlid = "smart_construction_demo.test_payment_request_floorplan_unowned"
        attachment_xmlid = "%s_attachment" % xmlid
        unowned = self.env["payment.request"].sudo().create(self._values(name))

        with patch.object(fixture_step, "FIXTURE_NAME", name), patch.object(
            fixture_step, "FIXTURE_XMLID", xmlid
        ), patch.object(fixture_step, "FIXTURE_ATTACHMENT_XMLID", attachment_xmlid):
            with self.assertRaisesRegex(RuntimeError, "refuses to delete or adopt unowned"):
                fixture_step.run(self.env)

        self.assertTrue(unowned.exists())
        self.assertFalse(self.env.ref(xmlid, raise_if_not_found=False))

    def test_reset_replaces_only_xmlid_owned_record_and_rebinds_owner(self):
        name = "TEST-DEMO-PR-OWNED"
        xmlid = "smart_construction_demo.test_payment_request_floorplan_owned"
        attachment_xmlid = "%s_attachment" % xmlid
        unrelated = self.env["payment.request"].sudo().create(self._values("TEST-DEMO-PR-UNRELATED"))

        with patch.object(fixture_step, "FIXTURE_NAME", name), patch.object(
            fixture_step, "FIXTURE_XMLID", xmlid
        ), patch.object(fixture_step, "FIXTURE_ATTACHMENT_XMLID", attachment_xmlid):
            first = fixture_step.run(self.env)
            first_record = self.env.ref(xmlid)
            first_attachment = self.env.ref(attachment_xmlid)
            self.assertEqual(first_record.id, first["payment_request_id"])
            self.assertEqual(first_record.attachment_ids, first_attachment)

            second = fixture_step.run(self.env)
            second_record = self.env.ref(xmlid)
            second_attachment = self.env.ref(attachment_xmlid)

        self.assertFalse(first_record.exists())
        self.assertFalse(first_attachment.exists())
        self.assertNotEqual(first["payment_request_id"], second["payment_request_id"])
        self.assertNotEqual(first["attachment_id"], second["attachment_id"])
        self.assertEqual(second_record.attachment_ids, second_attachment)
        self.assertEqual(second_record.id, second["payment_request_id"])
        self.assertEqual(second_record.name, name)
        funding_baseline = self.env["project.funding.baseline"].sudo().search(
            [
                ("project_id", "=", second_record.project_id.id),
                ("state", "=", "active"),
                ("normalization_state", "=", "normalized"),
            ],
            limit=2,
        )
        self.assertEqual(len(funding_baseline), 1)
        self.assertEqual(second_record.date_request, funding_baseline.period_start)
        self.assertEqual(second_record.payee_account_completeness, "complete")
        self.assertEqual(second_record.payer_unit, "德阳建科建材有限公司基本户")
        approval_policy = self.env["sc.approval.policy"].sudo().get_active_policy(
            "payment.request",
            company=second_record.company_id,
        )
        approval_enabled = bool(
            approval_policy
            and approval_policy.approval_required
            and approval_policy.mode != "none"
        )
        self.assertEqual(bool(second["approval_actor_ids"]), approval_enabled)
        if approval_enabled:
            follower_partners = second_record.project_id.message_follower_ids.mapped(
                "partner_id"
            )
            approval_partners = self.env["res.users"].browse(
                second["approval_actor_ids"]
            ).mapped("partner_id")
            self.assertFalse(approval_partners - follower_partners)
        self.assertTrue(unrelated.exists())

    def test_completed_financial_history_is_preserved_and_xmlid_moves_to_next_fixture(self):
        name = "TEST-DEMO-PR-HISTORY-001"
        xmlid = "smart_construction_demo.test_payment_request_floorplan_history"
        attachment_xmlid = "%s_attachment" % xmlid

        with patch.object(fixture_step, "FIXTURE_NAME", name), patch.object(
            fixture_step, "FIXTURE_XMLID", xmlid
        ), patch.object(
            fixture_step, "FIXTURE_ATTACHMENT_XMLID", attachment_xmlid
        ):
            first = fixture_step.run(self.env)
            first_record = self.env.ref(xmlid)
            first_attachment = self.env.ref(attachment_xmlid)
            ledger_model = type(self.env["payment.ledger"])
            with patch.object(ledger_model, "search_count", return_value=1):
                second = fixture_step.run(self.env)
            module, xmlid_name = xmlid.split(".", 1)
            mapping = self.env["ir.model.data"].search(
                [("module", "=", module), ("name", "=", xmlid_name)], limit=1
            )
            second_record = self.env["payment.request"].browse(mapping.res_id)
            attachment_module, attachment_name = attachment_xmlid.split(".", 1)
            attachment_mapping = self.env["ir.model.data"].search(
                [
                    ("module", "=", attachment_module),
                    ("name", "=", attachment_name),
                ],
                limit=1,
            )
            second_attachment = self.env["ir.attachment"].browse(
                attachment_mapping.res_id
            )

        self.assertTrue(first_record.exists())
        self.assertTrue(first_attachment.exists())
        self.assertIn(first_attachment, first_record.attachment_ids)
        self.assertEqual(second["preserved_history_id"], first["payment_request_id"])
        self.assertNotEqual(first_record.id, second_record.id)
        self.assertEqual(second_record.name, "TEST-DEMO-PR-HISTORY-002")
        self.assertNotEqual(first_attachment, second_attachment)
        self.assertEqual(second_record.attachment_ids, second_attachment)
