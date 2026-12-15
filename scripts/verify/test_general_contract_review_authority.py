"""Focused review authority boundaries; runtime ORM/API checks remain separate."""
import ast
import csv
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "addons/smart_construction_core"


class ReviewAuthorityTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((CORE / "services/review_work_item_service.py").read_text())
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "authorize_review_origin")
        constants = [
            n for n in tree.body
            if isinstance(n, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id in {"_REVIEW_DECISION_METHODS", "_DEFAULT_REVIEW_DECISION_METHODS"}
                for target in n.targets
            )
        ]
        self.scope = Mock(return_value=(True, {}))
        ns = {"record_in_business_scope": self.scope}
        exec(
            compile(ast.Module(body=[*constants, fn], type_ignores=[]), "review_authority", "exec"),
            ns,
        )
        self.authorize = ns[fn.name]
        self.review = NS(id=690, model="sc.general.contract", res_id=6, status="pending", reviewer_ids=NS(ids=[13]))
        self.record = NS(_fields={"company_id": True, "review_ids": True}, company_id=1,
                         review_ids=NS(ids=[690]), can_review=True,
                         _sc_tier_review_record_access_mode="read",
                         check_access_rights=Mock(), check_access_rule=Mock())
        review_model = Mock()
        review_model.sudo.return_value.browse.return_value.exists.return_value = self.review
        record_model = Mock()
        record_model.browse.return_value.exists.return_value = self.record
        class Env(dict):
            uid = 13
            company = 1
            context = {}
        self.env = Env({"tier.review": review_model, "sc.general.contract": record_model})

    def call(self, **kw):
        return self.authorize(self.env, {"source": "tier.review", "id": 690},
                              model="sc.general.contract", record_id=6, method_name=kw.get("method", "validate_tier"))

    def test_assigned_approval_requires_read_acl_and_rule(self):
        self.assertEqual(self.call(), {"allowed": True, "record_access_mode": "read"})
        self.record.check_access_rights.assert_called_once_with("read")
        self.record.check_access_rule.assert_called_once_with("read")

    def test_rejection_uses_same_boundary(self):
        self.assertEqual(self.call(method="reject_tier")["record_access_mode"], "read")

    def test_unassigned_refused(self):
        self.review.reviewer_ids.ids = [14]
        self.assertFalse(self.call())

    def test_cross_company_refused(self):
        self.record.company_id = 2
        self.assertFalse(self.call())

    def test_out_of_business_scope_refused(self):
        self.scope.return_value = (False, {})
        self.assertFalse(self.call())

    def test_completed_review_refused(self):
        self.review.status = "approved"
        self.assertFalse(self.call())

    def test_out_of_sequence_refused(self):
        self.record.can_review = False
        self.assertFalse(self.call())

    def test_other_record_refused(self):
        self.review.res_id = 7
        self.assertFalse(self.call())

    def test_other_model_refused(self):
        self.review.model = "payment.request"
        self.assertFalse(self.call())

    def test_record_does_not_own_review_refused(self):
        self.record.review_ids.ids = [691]
        self.assertFalse(self.call())

    def test_business_methods_not_granted(self):
        self.assertFalse(self.call(method="action_signed"))

    def test_payment_review_accepts_only_its_declared_decision_methods(self):
        self.review.model = "payment.request"
        self.record._fields = {"company_id": True, "review_ids": True, "project_id": True}
        self.record.project_id = NS(company_id=1)
        del self.record._sc_tier_review_record_access_mode
        self.env["payment.request"] = self.env["sc.general.contract"]
        self.assertEqual(
            self.authorize(
                self.env,
                {"source": "tier.review", "id": 690},
                model="payment.request",
                record_id=6,
                method_name="action_approval_decision",
            ),
            True,
        )
        self.assertFalse(
            self.authorize(
                self.env,
                {"source": "tier.review", "id": 690},
                model="payment.request",
                record_id=6,
                method_name="action_cancel",
            )
        )

    def test_acl_denial_not_bypassed(self):
        self.record.check_access_rights.side_effect = PermissionError("denied")
        with self.assertRaises(PermissionError):
            self.call()

    def test_other_models_keep_existing_write_mode(self):
        del self.record._sc_tier_review_record_access_mode
        self.assertIs(self.call(), True)

    def test_finance_acl_cannot_edit_create_delete(self):
        with (CORE / "security/ir.model.access.csv").open() as f:
            row, = [r for r in csv.DictReader(f) if r["id"] == "access_sc_general_contract_finance_review"]
        self.assertEqual([row[x] for x in ("perm_read", "perm_write", "perm_create", "perm_unlink")], ["1", "0", "0", "0"])
        self.assertEqual(row["group_id:id"], "smart_construction_core.group_sc_cap_finance_manager")

    def test_finance_rule_is_assignment_scoped(self):
        node = ET.parse(CORE / "security/sc_record_rules.xml").find(".//record[@id='rule_sc_general_contract_finance_assigned_review']")
        self.assertEqual(node.find("field[@name='domain_force']").text, "[('review_ids.reviewer_ids', 'in', [user.id])]")
        for op in ("write", "create", "unlink"):
            self.assertEqual(node.find(f"field[@name='perm_{op}']").get("eval"), "False")

    def test_general_contract_suggestion_is_xml_owned(self):
        root = ET.parse(
            CORE / "data/approval_policy_seed.xml"
        ).getroot()
        policy = root.find(".//record[@id='approval_policy_general_contract']")
        self.assertEqual(policy.find("field[@name='approval_required']").text, "0")
        self.assertEqual(policy.find("field[@name='mode']").text, "none")
        step = root.find(".//record[@id='approval_step_general_contract_10']")
        self.assertEqual(
            step.find("field[@name='approval_scope_key']").text,
            "contract_manager",
        )

        tree = ast.parse(
            (CORE / "models/support/approval_policy.py").read_text()
        )
        approval_class = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            and node.name == "ScApprovalPolicy"
        )
        self.assertFalse(any(
            isinstance(node, ast.FunctionDef)
            and node.name == "apply_user_visible_approval_templates"
            for node in approval_class.body
        ))
        self.assertFalse(any(
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name)
                and target.id == "USER_VISIBLE_APPROVAL_TEMPLATES"
                for target in node.targets
            )
            for node in approval_class.body
        ))


if __name__ == "__main__":
    unittest.main()
