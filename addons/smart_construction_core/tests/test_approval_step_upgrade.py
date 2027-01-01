"""XML-owned default approval policies and enterprise-maintained step stability."""
from pathlib import Path
from xml.etree import ElementTree

from odoo.tests.common import Form, tagged

from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "sc_smoke", "approval_step_upgrade")
class TestApprovalStepUpgrade(BusinessTransactionCase):
    def setUp(self):
        super().setUp()
        self.policy_model = self.env["sc.approval.policy"]
        self.policy = self.env.ref(
            "smart_construction_core.approval_policy_payment_request"
        )
        self.policy.write({"company_id": self.env.company.id})

    @staticmethod
    def _xml_policy_records():
        path = (
            Path(__file__).resolve().parents[1]
            / "data"
            / "approval_policy_seed.xml"
        )
        root = ElementTree.parse(path).getroot()
        return [
            node
            for node in root.findall(".//record")
            if node.get("model") in {"sc.approval.policy", "sc.approval.step"}
        ]

    def test_clean_install_keeps_xml_policy_and_one_suggested_step(self):
        records = self._xml_policy_records()
        policy_records = [
            row for row in records if row.get("model") == "sc.approval.policy"
        ]
        step_records = [
            row for row in records if row.get("model") == "sc.approval.step"
        ]
        self.assertEqual(len(policy_records), 15)
        self.assertEqual(len(step_records), 15)

        policies = [
            self.env.ref("smart_construction_core.%s" % node.get("id"))
            for node in policy_records
        ]
        for policy in policies:
            with self.subTest(policy=policy.code):
                if policy != self.policy:
                    self.assertFalse(policy.company_id)
                self.assertFalse(policy.approval_required)
                self.assertEqual(policy.mode, "none")
                self.assertEqual(len(policy.step_ids), 1)

        expected_step_xmlids = {
            "smart_construction_core.%s" % node.get("id")
            for node in step_records
        }
        actual_step_xmlids = {
            policy.step_ids.get_external_id().get(policy.step_ids.id)
            for policy in policies
        }
        self.assertEqual(actual_step_xmlids, expected_step_xmlids)

    def test_native_form_edits_survive_repeated_tier_sync(self):
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Step maintenance test",
            "login": "step.maintenance.test",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref(
                    "smart_construction_core.group_sc_cap_business_config_admin"
                ).id,
            ])],
        })
        record = self.policy.with_user(actor)
        self.assertFalse(record.env.su)
        with Form(
            record,
            view="smart_construction_core.view_sc_approval_policy_form",
        ) as form:
            form.name = "企业自有付款审批"
            with form.step_ids.edit(0) as step:
                step.name = "企业财务复核"
                step.sequence = 25
                step.amount_min = 1000.0

        fields = [
            "id",
            "name",
            "sequence",
            "approve_group_id",
            "amount_min",
            "tier_definition_id",
        ]
        before_policy = record.read(["name", "approval_required", "mode"])
        before_steps = record.step_ids.read(fields)
        self.policy_model.sync_all_tier_definitions()
        self.policy_model.sync_all_tier_definitions()
        self.assertEqual(
            record.read(["name", "approval_required", "mode"]),
            before_policy,
        )
        self.assertEqual(record.step_ids.read(fields), before_steps)

    def test_deleted_step_is_not_reseeded_by_tier_sync(self):
        self.policy.step_ids.with_context(skip_delete_guard=True).unlink()
        self.assertFalse(self.policy.step_ids)
        self.policy_model.sync_all_tier_definitions()
        self.policy_model.sync_all_tier_definitions()
        self.assertFalse(self.policy.step_ids)

    def test_python_template_initializer_is_absent(self):
        policy_class = type(self.policy)
        self.assertFalse(hasattr(policy_class, "USER_VISIBLE_APPROVAL_TEMPLATES"))
        self.assertFalse(hasattr(policy_class, "USER_VISIBLE_TEMPLATE_MARKER"))
        self.assertFalse(
            hasattr(policy_class, "apply_user_visible_approval_templates")
        )
