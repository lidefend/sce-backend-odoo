"""Focused review authority boundaries; runtime ORM/API checks remain separate."""
import ast
import csv
import json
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
        grant = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_review_grant")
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
            compile(ast.Module(body=[*constants, grant, fn], type_ignores=[]), "review_authority", "exec"),
            ns,
        )
        self.authorize = ns[fn.name]
        self.review = NS(id=690, model="sc.general.contract", res_id=6, status="pending", reviewer_ids=NS(ids=[13]))
        self.review.sequence = 1
        self.review._sc_current_eligible_reviewers = Mock(return_value=NS(ids=[13]))
        self.record = NS(validation_status="pending", _get_sequences_to_approve=Mock(return_value=[1]), _fields={"company_id": True, "review_ids": True}, company_id=1,
                         review_ids=NS(ids=[690]), can_review=True,
                         _sc_tier_review_record_access_mode="read",
                         check_access_rights=Mock(), check_access_rule=Mock())
        review_model = Mock()
        review_model.sudo.return_value.browse.return_value.exists.return_value = self.review
        record_model = Mock()
        record_model.browse.return_value.exists.return_value = self.record
        class Env(dict):
            user = NS(id=13)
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

    def test_future_step_not_authorized_by_another_step(self):
        self.review.sequence = 2
        self.assertFalse(self.call())

    def test_revoked_after_assignment(self):
        self.review._sc_current_eligible_reviewers.return_value.ids = []
        self.assertFalse(self.call())

    def test_rejected_chain_has_no_actionable_siblings(self):
        self.record.validation_status = "rejected"
        self.assertFalse(self.call())

    def test_old_pending_record_survives_candidate_batches_and_filters(self):
        tree = ast.parse((CORE / "services/review_work_item_service.py").read_text())
        functions = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in {"_page", "_pending"}]
        env = self.env
        candidates = [NS(id=i, model=self.review.model, res_id=i if i > 2 else 1)
                      for i in range(260, 0, -1)]

        class Batch(list):
            def grouped(self, field):
                return {self[0].model: self}

        def search(domain, order, limit):
            ceiling = next((v for k, op, v in domain if k == "id" and op == "<"), 261)
            return Batch([r for r in candidates if r.id < ceiling][:limit])

        env["tier.review"].sudo.return_value.search.side_effect = search
        source = env[self.review.model]
        source._fields = {"review_ids": True}
        source.search.side_effect = lambda domain: [NS(id=rid) for rid in domain[-1][2] if rid != 87]
        scope = Mock(side_effect=lambda source, domain, params, context: (domain, {}))
        ns = {"apply_business_scope_domain": scope,
              "_review_grant": lambda env, model, record, review: review.id <= 90}
        exec(compile(ast.Module(body=functions, type_ignores=[]), "pending", "exec"), ns)
        pending = list(ns["_pending"](NS(params={}, context={}), env))
        self.assertEqual(len(pending), 88)
        self.assertNotIn(87, [record.id for record, _ in pending])
        self.assertEqual(source.search.call_count, 3)
        self.assertEqual(scope.call_count, 6)
        rows = [dict(key=str(r.id), target={"work_item_origin": origin},
                     submitted_day="2026-12-01" if r.id == 1 else "2026-12-02", submitted=f"2026-12-{1 if r.id == 1 else 2:02d}",
                     search_text="Old" if r.id == 1 else "Next", business_type="合同", project="甲")
                for r, origin in pending]
        page = ns["_page"]
        number, size, last, count = page(rows, {"page": 10, "page_size": 25})
        self.assertEqual((number, size, len(last), count, last[-1]["key"]), (4, 25, 13, 88, "1"))
        self.assertEqual(page(rows, {"search": "old", "until": "2026-12-01"})[3], 1)
        self.assertEqual(page(rows, {"project": "乙"})[3], 0)
        self.assertEqual(page(rows, {"focus_step": 2})[0], 4)

    def test_archived_rounds_belong_to_requester_and_actual_decider_only(self):
        tree = ast.parse((CORE / "services/review_work_item_service.py").read_text())
        history = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_history")
        ns = {"json": json}
        exec(compile(ast.Module(body=[history], type_ignores=[]), "history", "exec"), ns)
        env = self.env
        env.company = NS(id=1)
        env["tier.review"].search.return_value = []
        log = env["sc.audit.log"] = Mock()
        log._review_archive_code = "TIER_REVIEW_ARCHIVED"
        log.sudo.return_value.search.return_value = [
            NS(model=self.review.model, res_id=6, before_json=json.dumps([
                dict(id=i, requested_by=11, done_by=actor, status=status, comment=opinion)]))
            for i, actor, status, opinion in [(100, 13, "rejected", "重报"), (200, 14, "approved", "同意"),
                                             (300, False, "waiting", "")]]
        def rounds(section):
            return [steps[0]["comment"] for _, _, steps in ns["_history"](None, env, section)]
        self.assertEqual(rounds("completed"), ["重报"])
        self.assertEqual(rounds("initiated"), [])
        env.uid = 11
        self.assertEqual(rounds("initiated"), ["重报", "同意", ""])
        self.assertEqual(rounds("completed"), [])
        domain = log.sudo.return_value.search.call_args.args[0]
        self.assertEqual(domain[:2], [("event_code", "=", log._review_archive_code), ("company_id", "=", 1)])
        self.assertIn(("before_json", "like", '"done_by": 11'), domain)
        # Reject partial id matches even when the SQL prefilter returns a superset.
        env.uid = 1
        self.assertEqual(rounds("completed"), [])
        self.assertEqual(rounds("initiated"), [])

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
