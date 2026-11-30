# -*- coding: utf-8 -*-

import base64

from odoo.exceptions import AccessError
from odoo.tests.common import tagged
from .business_case import BusinessTransactionCase

from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler


@tagged("sc_smoke", "payment_request_permission")
class TestPaymentRequestPermission(BusinessTransactionCase):
    approval_models = ("payment.request",)
    def _create_user(self, *, login: str, group_xmlids: list[str]):
        groups = []
        for xmlid in group_xmlids:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                groups.append(group.id)
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": f"{login}@example.com",
                "groups_id": [(6, 0, groups)],
            }
        )

    def test_submit_denied_for_non_approver(self):
        user = self._create_user(
            login="u_non_approver",
            group_xmlids=["base.group_user"],
        )
        handler = ExecuteButtonHandler(self.env(user=user.id), payload={})
        with self.assertRaises(AccessError):
            handler.run()

    def test_submit_allowed_for_finance_approver(self):
        user = self._create_user(
            login="u_fin_approver",
            group_xmlids=["base.group_user", "smart_core.group_smart_core_finance_approver"],
        )
        handler = ExecuteButtonHandler(self.env(user=user.id), payload={})
        result = handler.run(payload={"params": {}})
        self.assertIsInstance(result, dict)
        self.assertFalse(result.get("ok"))
        self.assertEqual(int(result.get("code") or 0), 400)

    def test_model_approval_access_matches_handler_roles(self):
        executive = self._create_user(
            login="u_payment_executive",
            group_xmlids=["base.group_user", "smart_construction_core.group_sc_role_executive"],
        )
        finance_approver = self._create_user(
            login="u_payment_finance_approver",
            group_xmlids=["base.group_user", "smart_core.group_smart_core_finance_approver"],
        )
        ordinary_user = self._create_user(
            login="u_payment_ordinary",
            group_xmlids=["base.group_user"],
        )
        requests = self.env["payment.request"]

        self.assertTrue(requests.with_user(executive)._has_finance_approve_access())
        self.assertTrue(requests.with_user(finance_approver)._has_finance_approve_access())
        self.assertFalse(requests.with_user(ordinary_user)._has_finance_approve_access())

    def test_current_tier_reviewer_is_not_blocked_by_static_handler_groups(self):
        reviewer = self._create_user(
            login="u_payment_configured_reviewer",
            group_xmlids=["base.group_user"],
        )
        # Configured reviewer authority belongs to the model, not an intent role gate.
        from unittest.mock import patch
        from odoo.exceptions import ValidationError
        requests = self.env(user=reviewer.id)["payment.request"]
        with patch.object(type(requests), "mapped", return_value=[True]):
            requests._assert_finance_approve_access()
        with patch.object(type(requests), "mapped", return_value=[False]):
            with self.assertRaises(ValidationError):
                requests._assert_finance_approve_access()

    def test_business_initiator_can_submit_without_funding_baseline_acl(self):
        user = self._create_user(
            login="u_payment_initiator",
            group_xmlids=[
                "base.group_user",
                "smart_construction_core.group_sc_cap_business_initiator",
            ],
        )
        partner = self.env["res.partner"].create({"name": "Permission Vendor"})
        project = self.env["project.project"].sudo().create(
            {
                "name": "Permission Project",
                "code": "PERM-PAY",
                "funding_enabled": True,
                "user_id": user.id,
                "company_id": self.env.company.id,
            }
        )
        project.message_subscribe(partner_ids=[user.partner_id.id])
        baseline = self.env["project.funding.baseline"].sudo().create({
            "project_id": project.id, "total_amount": 1000.0,
            "period_start": "2020-01-01", "period_end": "2099-12-31",
            "line_ids": [(0, 0, {"name": "综合资金计划", "planned_amount": 1000.0})],
        })
        baseline.action_activate()
        contract = self.env["construction.contract"].sudo().create(
            {
                "subject": "Permission Contract",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner.id,
            }
        )
        request = self.env["payment.request"].sudo().create(
            {
                "name": "PERM-PAY-001",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 100.0,
                "state": "draft",
            }
        )
        self.env["ir.attachment"].sudo().create(
            {
                "name": "permission-payment.txt",
                "type": "binary",
                "datas": base64.b64encode(b"permission payment").decode("ascii"),
                "res_model": request._name,
                "res_id": request.id,
                "mimetype": "text/plain",
            }
        )

        request.with_user(user).action_submit()

        self.assertEqual(request.state, "submit")
