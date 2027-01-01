# -*- coding: utf-8 -*-

import base64
from unittest.mock import patch
from types import SimpleNamespace

from odoo.tests.common import tagged
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.delivery.runtime_route_authority import index_published_scene_targets
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from .business_case import BusinessTransactionCase

from odoo.addons.smart_construction_core.services.payment_request_work_item_service import (
    PaymentRequestWorkItemService,
)
from odoo.addons.smart_construction_core.handlers.my_work_summary import MyWorkSummaryHandler
from odoo.addons.smart_construction_core.services.review_work_item_service import CurrentWorkItemService


class _ReadyPaymentRecord:
    """Ready prerequisite fixture; advisory-cache tests instrument advisories separately."""
    _name = "payment.request"

    def _check_submission_prerequisites(self):
        return None

    def with_context(self, **context):
        return self

    def _enforce_batch_funding_submit_gate(self, evaluation_cache=None):
        return None


@tagged("sc_smoke", "payment_request_work_item_service")
class TestPaymentRequestWorkItemService(BusinessTransactionCase):
    approval_models = ("payment.request",)
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env["res.partner"].create({"name": "Work Item Vendor"})
        cls.project = cls.env["project.project"].create(
            {
                "name": "Work Item Project",
                "code": "WORK-ITEM",
                "company_id": cls.company.id,
                "funding_enabled": True,
            }
        )
        baseline = cls.env["project.funding.baseline"].create({
            "project_id": cls.project.id, "total_amount": 1000.0,
            "period_start": "2020-01-01", "period_end": "2099-12-31",
            "line_ids": [(0, 0, {"name": "综合资金计划", "planned_amount": 1000.0})],
        })
        baseline.action_activate()
        cls.contract = cls.env["construction.contract"].create(
            {
                "subject": "Work Item Contract",
                "type": "in",
                "project_id": cls.project.id,
                "partner_id": cls.partner.id,
            }
        )
        cls.finance = cls._user(
            "work_item_finance",
            ["smart_construction_core.group_sc_cap_finance_manager"],
        )
        cls.executive = cls._user(
            "work_item_executive",
            ["smart_construction_core.group_sc_role_executive"],
        )
        cls.member = cls._user(
            "work_item_member",
            ["smart_construction_core.group_sc_cap_project_read"],
        )
        cls.project.message_subscribe(partner_ids=[cls.member.partner_id.id])
        cls.draft = cls.env["payment.request"].create(
            {
                "name": "WORK-ITEM-DRAFT-001",
                "type": "pay",
                "project_id": cls.project.id,
                "partner_id": cls.partner.id,
                "amount": 100.0,
                "state": "draft",
            }
        )
        cls.submitted = cls.env["payment.request"].create(
            {
                "name": "WORK-ITEM-SUBMIT-001",
                "type": "pay",
                "project_id": cls.project.id,
                "partner_id": cls.partner.id,
                "amount": 80.0,
                # The work-item projection is the unit under test.  Establish
                # the submitted starting state below without coupling this
                # fixture to the independent funding-gate workflow.
                "state": "draft",
            }
        )
        cls.rejected = cls.env["payment.request"].create(
            {
                "name": "WORK-ITEM-REJECTED-001",
                "type": "pay",
                "project_id": cls.project.id,
                "partner_id": cls.partner.id,
                "amount": 60.0,
                "state": "draft",
            }
        )
        for index, request in enumerate((cls.draft, cls.submitted, cls.rejected), start=1):
            cls.env["payment.request.line"].create(
                {
                    "request_id": request.id,
                    "legacy_line_id": "WORK-ITEM-LINE-%s" % index,
                    "legacy_parent_id": "WORK-ITEM-PARENT-%s" % index,
                    "contract_id": cls.contract.id,
                    "amount": request.amount,
                    "current_pay_amount": request.amount,
                }
            )
            request.write({"contract_id": cls.contract.id})
        cls.env["ir.attachment"].create(
            {
                "name": "work-item.txt",
                "type": "binary",
                "datas": base64.b64encode(b"work item").decode("ascii"),
                "res_model": "payment.request",
                "res_id": cls.draft.id,
            }
        )
        cls.env.cr.execute(
            """UPDATE payment_request
                  SET create_uid=%s,
                      state=CASE
                          WHEN id=%s THEN 'submit'
                          WHEN id=%s THEN 'rejected'
                          ELSE state
                      END,
                      reject_reason=CASE WHEN id=%s THEN '请补充签章页' ELSE reject_reason END
                WHERE id IN %s""",
            (
                cls.finance.id,
                cls.submitted.id,
                cls.rejected.id,
                cls.rejected.id,
                tuple([cls.draft.id, cls.submitted.id, cls.rejected.id]),
            ),
        )
        (cls.draft | cls.submitted | cls.rejected).invalidate_recordset(
            ["create_uid", "state", "reject_reason"]
        )
        cls.submitted.request_validation()
        # The projection under test only offers approve/reject to the reviewer of
        # the live instance, so bind both actors the assertions exercise as
        # current reviewers instead of relying on role-only authorization.
        cls.submitted.review_ids.sudo().write(
            {"reviewer_ids": [(4, cls.executive.id), (4, cls.finance.id)]}
        )
        cls.submitted.invalidate_recordset(
            ["review_ids", "validation_status", "can_review"]
        )

    @classmethod
    def _user(cls, login, group_xmlids):
        group_ids = [cls.env.ref("base.group_user").id]
        group_ids.extend(cls.env.ref(xmlid).id for xmlid in group_xmlids)
        return cls.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": "%s@example.com" % login,
                "company_id": cls.company.id,
                "company_ids": [(6, 0, [cls.company.id])],
                "groups_id": [(6, 0, group_ids)],
            }
        )

    def _workspace(self, user):
        service = PaymentRequestWorkItemService(
            self.env(user=user.id),
            params={},
            context={},
        )
        return service.build()

    def test_finance_sees_submit_and_own_items_with_matching_counts(self):
        workspace = self._workspace(self.finance)
        by_key = {row["key"]: row for row in workspace["sections"]}
        todo_names = {item["record"]["label"] for item in by_key["todo"]["items"]}
        initiated_names = {item["record"]["label"] for item in by_key["initiated"]["items"]}
        self.assertTrue(any("WORK-ITEM-DRAFT-001" in name for name in todo_names))
        self.assertTrue(any("WORK-ITEM-REJECTED-001" in name for name in todo_names))
        self.assertTrue(any("WORK-ITEM-SUBMIT-001" in name for name in todo_names))
        self.assertTrue(any("WORK-ITEM-DRAFT-001" in name for name in initiated_names))
        self.assertTrue(any("WORK-ITEM-SUBMIT-001" in name for name in initiated_names))
        self.assertEqual(workspace["counts"]["todo"], len(by_key["todo"]["items"]))
        self.assertEqual(workspace["counts"]["initiated"], len(by_key["initiated"]["items"]))
        draft = next(item for item in by_key["todo"]["items"] if "WORK-ITEM-DRAFT-001" in item["record"]["label"])
        rejected = next(
            item
            for item in by_key["todo"]["items"]
            if "WORK-ITEM-REJECTED-001" in item["record"]["label"]
        )
        self.assertEqual([row["key"] for row in draft["actions"]], ["submit"])
        self.assertEqual([row["key"] for row in rejected["actions"]], ["submit"])
        submitted = next(
            item
            for item in by_key["todo"]["items"]
            if "WORK-ITEM-SUBMIT-001" in item["record"]["label"]
        )
        self.assertEqual([row["key"] for row in submitted["actions"]], ["approve", "reject"])
        self.assertEqual(rejected["actions"][0]["label"], "重新提交审批")
        self.assertEqual(
            rejected["facts"][0],
            {
                "key": "reject_reason",
                "label": "驳回原因",
                "field_group": "business",
                "value": "请补充签章页",
            },
        )
        self.assertEqual(draft["actions"][0]["presentation"]["tier"], "primary")
        self.assertEqual(draft["amount"]["value"], 100.0)
        self.assertEqual(
            [row["label"] for row in draft["facts"]],
            [
                "项目",
                "公司",
                "往来方",
                "金额",
                "创建人",
                "创建时间",
                "最后更新人",
                "最后更新时间",
            ],
        )
        self.assertIn("WORK-ITEM-DRAFT-001", draft["search_text"])
        self.assertEqual(workspace["presentation"]["default_sort"], "updated_desc")
        expected_link = PaymentRequestWorkItemService(self.env(user=self.finance))._list_target()
        self.assertEqual(workspace["presentation"]["quick_links"], [expected_link] if expected_link else [])
        action = self.env.ref("smart_construction_core.action_payment_request_user_payment_apply")
        menu = self.env.ref("smart_construction_core.menu_sc_user_payment_apply")
        self.assertEqual(draft["target"]["action_ref"], action.get_external_id()[action.id])
        self.assertEqual(draft["target"]["action_id"], action.id)
        self.assertEqual(draft["target"]["menu_id"], menu.id)
        self.assertEqual(
            draft["target"]["scene_key"], "entry.smart_construction_core.menu_sc_user_payment_apply",
        )
        self.assertEqual(
            draft["target"]["route"],
            "/s/entry.smart_construction_core.menu_sc_user_payment_apply?record_id=%s" % self.draft.id,
        )
        self.assertNotIn("model", draft["record"])

    def test_payment_detail_requires_one_published_readable_form_for_the_native_pair(self):
        env = self.env(user=self.finance)
        service = PaymentRequestWorkItemService(env)
        native = service._record_target_context()
        scene = "entry.smart_construction_core.menu_sc_user_payment_apply"
        row = {
            **native, "model": service.MODEL, "scene_key": scene, "view_modes": ["list", "form"],
            "allowed_operation": "read", "route": "/a/123?menu_id=456",
        }
        authority_path = "odoo.addons.smart_construction_core.services.payment_request_work_item_service.build_runtime_route_authority"
        cases = (
            ("published", [row], scene),
            ("unpublished", [], ""),
            ("denied", [{**row, "allowed": False}], ""),
            ("write only", [{**row, "allowed_operation": "write"}], ""),
            ("list only", [{**row, "view_modes": ["list"]}], ""),
            ("missing scene", [{**row, "scene_key": ""}], ""),
            ("unresolved required query", [{**row, "context_requirements": {"required_query": ["project_id"]}}], ""),
            ("wrong carrier", [{**row, "menu_id": native["menu_id"] + 1}], ""),
            ("wrong action", [{**row, "action_id": native["action_id"] + 1}], ""),
            ("two published scenes", [row, {**row, "scene_key": "entry.payment.alternative"}], ""),
            ("scene shared by a different native pair", [row, {**row, "action_id": native["action_id"] + 1}], ""),
        )
        for description, rows, expected in cases:
            with self.subTest(description=description), patch(
                authority_path, return_value={"primary_actions": rows},
            ) as authority:
                service = PaymentRequestWorkItemService(env)
                target = service.detail_target(self.draft)
                self.assertEqual(target["scene_key"], expected)
                expected_route = f"/s/{expected}?record_id={self.draft.id}" if expected else ""
                self.assertEqual(target["route"], expected_route)
                self.assertEqual(target["action_id"], native["action_id"])
                self.assertEqual(target["menu_id"], native["menu_id"])
                self.assertEqual(target["record_id"], self.draft.id)
                authority.assert_called_once_with(env)

    def test_current_work_keeps_published_payment_detail_and_independent_review_origin(self):
        service = PaymentRequestWorkItemService(self.env(user=self.finance))
        scene = "entry.smart_construction_core.menu_sc_user_payment_apply"
        published = {
            **service._record_target_context(),
            "model": service.MODEL, "scene_key": scene, "view_modes": ["tree", "form"],
            "allowed_operation": "read", "route": f"/s/{scene}",
        }
        policy_type = type(self.env["sc.product.policy"])

        def published_snapshot(rows):
            authority = {"primary_actions": rows, "principal_scope": {"company_id": self.company.id}}
            return patch.object(policy_type, "_published_route_snapshot",
                                return_value=(authority, index_published_scene_targets(authority)))

        def todo_item(env, record):
            workspace = CurrentWorkItemService(env).build()
            section = next(section for section in workspace["sections"] if section["key"] == "todo")
            items = [item for item in section["items"] if item["key"] == f"payment.request:{record.id}"]
            self.assertEqual(len(items), 1)
            return items[0]

        with published_snapshot([published]):
            ordinary = todo_item(self.env(user=self.finance), self.draft)["target"]
            self.assertEqual(ordinary["scene_key"], scene)
            self.assertEqual(ordinary["route"], f"/s/{scene}?record_id={self.draft.id}")
            self.assertNotIn("work_item_origin", ordinary)

        reviewer_env = self.env(user=self.executive)
        review = self.submitted.review_ids.filtered(
            lambda row: self.executive in row.reviewer_ids and row.status in ("waiting", "pending")
        )
        self.assertEqual(len(review), 1)
        origin = {"source": "tier.review", "id": review.id}
        with published_snapshot([published]):
            overlaid = todo_item(reviewer_env, self.submitted)
            self.assertEqual(overlaid["target"]["scene_key"], scene)
            self.assertEqual(
                overlaid["target"]["route"],
                f"/s/{scene}?record_id={self.submitted.id}&work_item_source=tier.review&work_item_id={review.id}",
            )
            self.assertEqual(overlaid["target"]["work_item_origin"], origin)
            self.assertTrue(overlaid["actions"], "the payment card must carry its existing approval actions")
            for action in overlaid["actions"]:
                self.assertEqual(action["params"]["meta"], {"work_item_origin": origin})

            with patch.object(PaymentRequestWorkItemService, "_allowed_actions", return_value=[]):
                independent = todo_item(reviewer_env, self.submitted)
                self.assertFalse(independent["actions"])
                self.assertEqual(independent["target"], overlaid["target"])

            request = {
                "source_type": "scene_contract", "scene_key": scene, "record_id": self.submitted.id,
                "view_type": "form", "render_profile": "readonly", "work_item_origin": origin,
                "delivery_profile": "full", "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            }
            handler = UiContractV2Handler(reviewer_env, su_env=reviewer_env["ir.model"].sudo().env)
            result = handler.handle(request)
            self.assertTrue(result.ok, result.to_legacy_dict())
            self.assertEqual(result.data["dataContract"]["mainData"]["id"], self.submitted.id)
            self.assertTrue(any(
                row.get("sourceChannel") == "assigned_work_item_action"
                for row in result.data["actionContract"]["actionRuleList"]
            ))

        with published_snapshot([{**published, "allowed": False}]):
            for ordinary_actions in (True, False):
                with self.subTest(ordinary_actions=ordinary_actions):
                    if ordinary_actions:
                        denied = todo_item(reviewer_env, self.submitted)
                    else:
                        with patch.object(PaymentRequestWorkItemService, "_allowed_actions", return_value=[]):
                            denied = todo_item(reviewer_env, self.submitted)
                    self.assertEqual(denied["target"]["work_item_origin"], origin)
                    self.assertEqual(denied["target"]["scene_key"], "")
                    self.assertEqual(denied["target"]["route"], "")

    def test_current_work_projects_one_origin_from_native_approval_sequences(self):
        reviewer_env = self.env(user=self.executive)
        payment = self.submitted.with_env(reviewer_env)
        later = payment.review_ids.sudo()
        self.assertEqual(len(later), 1)
        later.definition_id.write({"approve_sequence": True})
        later.write({"sequence": 20, "status": "waiting"})
        current = later.copy({
            "sequence": 10, "status": "pending", "reviewer_ids": [(6, 0, later.reviewer_ids.ids)],
        })
        self.assertGreater(current.id, later.id)
        self.assertEqual(payment._get_sequences_to_approve(reviewer_env.user), [10])

        service = PaymentRequestWorkItemService(reviewer_env)
        scene = "entry.smart_construction_core.menu_sc_user_payment_apply"
        authority = {
            "principal_scope": {"company_id": self.company.id},
            "primary_actions": [{
                **service._record_target_context(),
                "model": service.MODEL, "scene_key": scene, "view_modes": ["tree", "form"],
                "allowed_operation": "read", "route": f"/s/{scene}",
            }],
        }
        origin = {"source": "tier.review", "id": current.id}

        def assert_single_origin():
            workspace = CurrentWorkItemService(reviewer_env).build()
            todo = next(section for section in workspace["sections"] if section["key"] == "todo")
            items = [item for item in todo["items"] if item["key"] == f"payment.request:{payment.id}"]
            self.assertEqual(len(items), 1)
            item = items[0]
            self.assertEqual(item["target"]["work_item_origin"], origin)
            self.assertEqual(
                item["target"]["route"],
                f"/s/{scene}?record_id={payment.id}&work_item_source=tier.review&work_item_id={current.id}",
            )
            for action in item["actions"]:
                self.assertEqual(action["params"]["meta"], {"work_item_origin": origin})
            return item

        with patch.object(
            type(self.env["sc.product.policy"]), "_published_route_snapshot",
            return_value=(authority, index_published_scene_targets(authority)),
        ):
            self.assertTrue(assert_single_origin()["actions"])
            with patch.object(PaymentRequestWorkItemService, "_allowed_actions", return_value=[]):
                self.assertFalse(assert_single_origin()["actions"])

            later.definition_id.write({"approve_sequence": False})
            self.assertEqual(sorted(payment._get_sequences_to_approve(reviewer_env.user)), [10, 20])
            self.assertTrue(assert_single_origin()["actions"])

    def test_work_item_actions_do_not_resolve_handoff_roles(self):
        service = PaymentRequestWorkItemService(self.env(user=self.finance))
        handler = service._action_handler
        legacy_projection = handler._action_entry

        def with_handoff(record, spec, *, include_handoff):
            return legacy_projection(record, spec)

        for fixture, expected_keys in (
            (self.draft, ["submit"]),
            (self.submitted, ["approve", "reject"]),
        ):
            record = fixture.with_env(service.env)
            with patch.object(handler, "_action_entry", side_effect=with_handoff):
                expected = service._allowed_actions(record)
            service._allowed_actions_cache.clear()
            with patch.object(handler, "_role_fact_for_action", side_effect=AssertionError("card requested handoff")):
                self.assertEqual(service._allowed_actions(record), expected)
                self.assertEqual([row["key"] for row in expected], expected_keys)

    def test_payment_shortcut_uses_only_published_unscoped_read_route(self):
        service = PaymentRequestWorkItemService(self.env(user=self.executive))
        authority_path = "odoo.addons.smart_construction_core.services.payment_request_work_item_service.build_runtime_route_authority"
        with patch(authority_path, return_value={"primary_actions": []}):
            self.assertIsNone(service._list_target())
        candidate = {"model": "payment.request", "allowed_operation": "read",
                     "route": "/a/123?menu_id=456", "context_requirements": {}}
        with patch(authority_path, return_value={"primary_actions": [candidate]}):
            self.assertEqual(service._list_target()["route"], candidate["route"])
        for denied in (
            dict(candidate, allowed_operation="none"),
            dict(candidate, model="construction.contract"),
            dict(candidate, context_requirements={"required_query": ["project_id"]}),
        ):
            with patch(authority_path, return_value={"primary_actions": [denied]}):
                self.assertIsNone(service._list_target())

    def test_executive_only_gets_submitted_approval_item(self):
        workspace = self._workspace(self.executive)
        todo = next(row for row in workspace["sections"] if row["key"] == "todo")
        submitted = next(item for item in todo["items"] if "WORK-ITEM-SUBMIT-001" in item["record"]["label"])
        self.assertEqual({row["key"] for row in submitted["actions"]}, {"approve", "reject"})
        by_action = {row["key"]: row for row in submitted["actions"]}
        self.assertEqual(by_action["approve"]["presentation"]["tier"], "primary")
        self.assertEqual(by_action["reject"]["presentation"]["semantic"], "destructive")
        self.assertFalse(any("WORK-ITEM-DRAFT-001" in item["record"]["label"] for item in todo["items"]))

    def test_project_member_has_no_payment_work_item_or_sensitive_facts(self):
        workspace = self._workspace(self.member)
        self.assertEqual(workspace["counts"].get("todo"), 0)
        self.assertEqual(workspace["counts"].get("initiated"), 0)
        serialized = str(workspace)
        self.assertNotIn("WORK-ITEM-DRAFT-001", serialized)
        self.assertNotIn("100.0", serialized)
        self.assertEqual(workspace["presentation"]["quick_links"], [])

    def test_company_scope_is_part_of_query_contract(self):
        workspace = self._workspace(self.finance)
        self.assertEqual(workspace["query_scope"]["company_ids"], [self.company.id])
        for section in workspace["sections"]:
            self.assertEqual(section["count"], len(section["items"]))

    def test_service_source_contains_no_sudo(self):
        import inspect

        source = inspect.getsource(PaymentRequestWorkItemService)
        self.assertNotIn(".sudo(", source)

    def test_action_projection_reuses_record_result_and_skips_impossible_states(self):
        service = PaymentRequestWorkItemService(
            self.env(user=self.finance.id),
            params={},
            context={},
        )
        calls = []
        original = service._action_handler._action_entry

        def counted(record, spec, **kwargs):
            calls.append(str(spec.get("key") or ""))
            return original(record, spec, **kwargs)

        service._action_handler._action_entry = counted
        first = service._allowed_actions(self.draft)
        second = service._allowed_actions(self.draft)

        self.assertEqual(first, second)
        self.assertEqual(calls, ["submit"])

    def test_action_entry_collects_expensive_advisories_once(self):
        handler = PaymentRequestWorkItemService(
            self.env(user=self.finance.id),
            params={},
            context={},
        )._action_handler
        calls = []
        observed_caches = []

        class Contract:
            state = "active"

        class Record(_ReadyPaymentRecord):
            id = 987
            state = "draft"
            contract_id = Contract()

            def action_submit(self):
                return True

            def _collect_payment_advisories(self, action_key, evaluation_cache=None):
                observed_caches.append(evaluation_cache)
                calls.append(action_key)
                return []

        submit = next(spec for spec in handler._ACTION_SPECS if spec["key"] == "submit")
        handler._action_entry(Record(), submit)

        self.assertEqual(calls, ["submit"])
        self.assertEqual(len(observed_caches), 1)
        self.assertIsInstance(observed_caches[0], dict)

    def test_action_projection_does_not_evaluate_inapplicable_state_prerequisites(self):
        handler = PaymentRequestWorkItemService(
            self.env(user=self.finance.id),
            params={},
            context={},
        )._action_handler
        advisory_calls = []

        class Contract:
            state = "active"

        class Record(_ReadyPaymentRecord):
            id = 988
            state = "draft"
            contract_id = Contract()
            review_ids = self.env["tier.review"]
            validation_status = "draft"

            def action_submit(self):
                return True

            def action_approve(self):
                return True

            def action_on_tier_rejected(self):
                return True

            def action_done(self):
                return True

            def _collect_payment_advisories(self, action_key, evaluation_cache=None):
                advisory_calls.append(action_key)
                return []

        actions = [handler._action_entry(Record(), spec) for spec in handler._ACTION_SPECS]

        self.assertEqual(advisory_calls, ["submit"])
        self.assertTrue(actions[0]["allowed_by_precheck"])
        self.assertTrue(all(not action["allowed_by_precheck"] for action in actions[1:]))

    def test_action_projection_reuses_one_advisory_cache_across_records(self):
        handler = PaymentRequestWorkItemService(
            self.env(user=self.finance.id),
            params={},
            context={},
        )._action_handler
        observed_caches = []

        class Contract:
            state = "active"

        class Record(_ReadyPaymentRecord):
            state = "draft"
            contract_id = Contract()

            def __init__(self, record_id):
                self.id = record_id

            def action_submit(self):
                return True

            def _collect_payment_advisories(self, action_key, evaluation_cache=None):
                observed_caches.append(evaluation_cache)
                return []

        submit = next(spec for spec in handler._ACTION_SPECS if spec["key"] == "submit")
        handler._action_entry(Record(991), submit)
        handler._action_entry(Record(992), submit)

        self.assertEqual(len(observed_caches), 2)
        self.assertIs(observed_caches[0], observed_caches[1])

    def test_funding_advisory_cache_reuses_project_facts_and_preserves_exclusion(self):
        cache = {}
        baseline_draft = self.draft._get_active_funding_baseline(
            self.project,
            evaluation_cache=cache,
        )
        queries_after_first_baseline = self.env.cr.sql_log_count
        baseline_submitted = self.submitted._get_active_funding_baseline(
            self.project,
            evaluation_cache=cache,
        )
        self.assertEqual(baseline_draft, baseline_submitted)
        self.assertEqual(self.env.cr.sql_log_count, queries_after_first_baseline)
        self.assertIn(("active_funding_baseline", self.project.id), cache)

        (self.draft | self.submitted).read(["project_id", "type", "state", "amount"])
        without_draft = self.draft._get_reserved_amount(
            self.project,
            exclude_ids=self.draft.ids,
            evaluation_cache=cache,
        )
        queries_after_first_reservation = self.env.cr.sql_log_count
        without_submitted = self.submitted._get_reserved_amount(
            self.project,
            exclude_ids=self.submitted.ids,
            evaluation_cache=cache,
        )
        self.assertEqual(without_draft, self.submitted.amount)
        self.assertEqual(without_submitted, 0.0)
        self.assertEqual(self.env.cr.sql_log_count, queries_after_first_reservation)
        self.assertIn(("reserved_amount", self.project.id), cache)

    def test_completed_projection_batches_payment_request_resolution(self):
        service = PaymentRequestWorkItemService(
            self.env(user=self.finance.id),
            params={},
            context={},
        )
        draft_id = self.draft.id
        submitted_id = self.submitted.id

        class AuditModel:
            def check_access_rights(self, operation, raise_exception=False):
                return operation == "read"

            def search(self, domain, order=None, limit=None):
                del domain, order, limit
                return [
                    SimpleNamespace(
                        res_id=draft_id,
                        event_code="PAYMENT_REQUEST_SUBMIT_INTENT",
                        action="submit",
                        ts="2026-08-15 10:00:00",
                    ),
                    SimpleNamespace(
                        res_id=submitted_id,
                        event_code="PAYMENT_REQUEST_APPROVE_INTENT",
                        action="approve",
                        ts="2026-08-15 09:00:00",
                    ),
                ]

        class EnvProxy:
            def __init__(self, env, audit_model):
                self._env = env
                self._audit_model = audit_model

            def get(self, model_name):
                if model_name == "sc.audit.log":
                    return self._audit_model
                return self._env.get(model_name)

            def __getattr__(self, name):
                return getattr(self._env, name)

        service.env = EnvProxy(service.env, AuditModel())
        resolved_batches = []
        original = service._payment_requests_by_id

        def counted(record_ids):
            ids = list(record_ids)
            resolved_batches.append(ids)
            return original(ids)

        service._payment_requests_by_id = counted
        rows, unavailable_reason = service._completed()

        self.assertEqual(unavailable_reason, "")
        self.assertEqual(len(resolved_batches), 1)
        self.assertTrue({self.draft.id, self.submitted.id}.issubset(set(resolved_batches[0])))
        self.assertTrue({self.draft.id, self.submitted.id}.issubset({row["target"]["record_id"] for row in rows}))

    def test_global_assignments_include_company_activity_and_project_task(self):
        from ..services.review_work_item_service import CurrentWorkItemService

        actor = self.env(user=self.member.id, context={"allowed_company_ids": [self.company.id]})
        task = self.env["project.task"].create({
            "name": "本人现场检查", "project_id": self.project.id,
            "user_ids": [(6, 0, self.member.ids)],
        })
        other = self.env["res.company"].create({"name": "Independent company for work scope"})
        own_contact, other_contact = self.env["res.partner"].create([
            {"name": "公司年审", "company_id": self.company.id},
            {"name": "异公司年审", "company_id": other.id},
        ])
        for contact in own_contact | other_contact:
            contact.activity_schedule("mail.mail_activity_data_todo", user_id=self.member.id, summary=contact.name)
        service = CurrentWorkItemService(actor, params={"product_workspace": "global"},
                                         context={"company_id": self.company.id})
        identities = {(record._name, record.id) for record, *_ in service._assigned_records(actor)}
        self.assertIn((task._name, task.id), identities)
        self.assertIn((own_contact._name, own_contact.id), identities)
        self.assertNotIn((other_contact._name, other_contact.id), identities)

    def test_product_handler_does_not_execute_legacy_sudo_aggregation(self):
        handler = MyWorkSummaryHandler(self.env(user=self.finance.id), payload={})
        handler._safe_count = lambda *args, **kwargs: self.fail("legacy aggregation executed")
        result = handler.handle({"product_workspace": True})
        self.assertTrue(result.get("ok"))
        data = result.get("data") or {}
        self.assertEqual(data.get("items"), [])
        self.assertTrue((data.get("product_workspace") or {}).get("version"))
