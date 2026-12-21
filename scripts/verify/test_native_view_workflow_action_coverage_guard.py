#!/usr/bin/env python3
"""Verify native action ownership together with existing workflow projections."""
from __future__ import annotations

import ast
import copy
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import Mock, patch
from types import SimpleNamespace
from pathlib import Path

from native_view_workflow_action_coverage_guard import (
    NativeButtonFact, _protocol, adopted_models, audit, model_declarations, validate,
)
from workflow_contract_profile_loader import DEFAULT_SERVICE, load_profiles


class NativeViewActionCoverageGuardTest(unittest.TestCase):
    def test_native_quality_action_emits_only_real_nonempty_advisories(self):
        path = Path("addons/smart_construction_core/models/support/quality_acceptance.py")
        tree = ast.parse(path.read_text())
        owner = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        method = copy.deepcopy(next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == "action_confirm"))
        method.decorator_list = []
        namespace = {"UserError": RuntimeError, "_": lambda value: value}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(path), "exec"), namespace)
        class Record:
            def __init__(self, advisory): self.advisory = advisory; self.state = "draft"
            def _check_operator(self): pass
            def filtered(self, predicate): return []
            def write(self, values): self.state = values["state"]
            def mapped(self, field): return [self.advisory]
        for empty in (False, ""):
            record = Record(empty)
            self.assertIs(namespace["action_confirm"](record), True)
            self.assertEqual(record.state, "confirmed")
        record = Record("建议补充验收附件")
        result = namespace["action_confirm"](record)
        self.assertEqual(result["tag"], "display_notification")
        self.assertEqual(result["params"]["message"], record.advisory)


    def _assert_material_state_projection(self, class_name, model, method_name):
        # Compare the real projection against the business method's state guard,
        # so changes to business authority cannot leave copied expectations green.
        path = DEFAULT_SERVICE.parents[1] / "core/material_acceptance.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owner = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
        method = next(n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == method_name)
        guard = next(n for n in ast.walk(method) if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "_sc_require_state")
        allowed = ast.literal_eval(guard.args[0])
        profile = load_profiles()[model]
        action_key = next(
            key for key, method in profile.get("method_by_action", {}).items()
            if method == method_name
        )
        for state in list(profile["state_phase"]) + ["unknown"]:
            with self.subTest(model=model, method=method_name, state=state):
                projected = self._general_contract_actions(state, model=model)
                expected = state in allowed
                if action_key not in {"submit", "cancel", "reopen", "approve", "reject"}:
                    expected = expected and profile["state_phase"].get(state) not in {
                        "draft", "under_review", "rejected", "cancelled",
                    }
                self.assertEqual(method_name in [a["method"] for a in projected], expected)
    def test_submit_is_the_uniform_draft_action_regardless_of_approval_policy(self):
        profiles = load_profiles()
        checked = 0
        for model, profile in profiles.items():
            submit_method = profile.get("method_by_action", {}).get("submit")
            if not submit_method:
                continue
            self.assertNotIn("direct_handling", profile)
            draft_states = [
                state for state, phase in profile.get("state_phase", {}).items()
                if phase == "draft" and "submit" in (profile.get("state_actions", {}).get(state) or [])
            ]
            self.assertTrue(draft_states, model)
            for state in draft_states:
                for approval_required in (False, True):
                    with self.subTest(model=model, state=state, approval=approval_required):
                        rows = {
                            row["method"] for row in self._general_contract_actions(
                                state, model=model, approval_required=approval_required,
                            )
                        }
                        self.assertIn(submit_method, rows)
            checked += 1
        self.assertGreater(checked, 0)

    def test_resubmission_profiles_require_actual_review_facts_for_review_actions(self):
        sources = {
            "subcontract_management.py": ("sc.subcontract.plan", "sc.subcontract.request"),
            "safety_management.py": ("sc.safety.plan", "sc.safety.disclosure"),
            "material_acceptance.py": ("sc.material.purchase.request",),
            "equipment_management.py": ("sc.equipment.plan", "sc.equipment.request"),
            "labor_management.py": ("sc.labor.plan", "sc.labor.request"),
            "material_rental.py": ("sc.material.rental.plan",),
        }
        for filename, models in sources.items():
            tree = ast.parse((DEFAULT_SERVICE.parents[1] / "core" / filename).read_text())
            for model in models:
                owner = next(node for node in tree.body if isinstance(node, ast.ClassDef)
                             and any(isinstance(row, ast.Assign) and any(getattr(t, "id", "") == "_name" for t in row.targets)
                                     and isinstance(row.value, ast.Constant) and row.value.value == model for row in node.body))
                submit = next(node for node in owner.body if isinstance(node, ast.FunctionDef) and node.name == "action_submit")
                guards = [ast.literal_eval(node.args[0]) for node in ast.walk(submit)
                          if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "_sc_require_state"]
                guards += [ast.literal_eval(node.comparators[0]) for node in ast.walk(submit)
                           if isinstance(node, ast.Compare) and getattr(node.left, "attr", "") == "state"
                           and isinstance(node.ops[0], ast.NotIn)]
                self.assertIn("submitted", guards[0], model)
                for phase, status, reviewer, expected in (
                    ("none", "no", False, {"action_submit", "action_cancel"}),
                    ("none", "no", True, {"action_submit", "action_cancel"}),
                    ("pending", "pending", False, {"action_cancel"}),
                    ("pending", "pending", True, {"validate_tier", "reject_tier", "action_cancel"}),
                    ("waiting", "waiting", False, {"action_cancel"}),
                    ("approved", "validated", False, {"action_cancel"}),
                ):
                    with self.subTest(model=model, phase=phase, reviewer=reviewer):
                        actions = self._general_contract_actions("submitted", model=model,
                            approval_phase=phase, can_review=reviewer,
                            record_fields={"validation_status": status})
                        self.assertEqual({row["method"] for row in actions}, expected)
                        self.assertTrue(all(row["enabled"] for row in actions))

    def test_purchase_request_actions_follow_review_facts_and_business_sources(self):
        model = 'sc.material.purchase.request'
        for method in ('action_cancel', 'action_reset_draft'):
            self._assert_material_state_projection('ScMaterialPurchaseRequest', model, method)
        historical = self._general_contract_actions('submitted', model=model, record_fields={'validation_status': 'no'})
        self.assertEqual({row['method'] for row in historical}, {'action_submit', 'action_cancel'})
        for reviewer in (False, True):
            rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=reviewer, record_fields={'validation_status': 'pending'})
            expected = {'action_cancel'} | ({'validate_tier', 'reject_tier'} if reviewer else set())
            self.assertEqual({row['method'] for row in rows}, expected)
            for row in rows:
                self.assertEqual(row['target']['model'], model)
                self.assertEqual(row['target']['method'], row['method'])
        self.assertEqual(self._general_contract_actions('approved', model=model), [])

    def test_rfq_projection_separates_review_quote_selection_and_reset(self):
        model = 'sc.material.rfq'
        for method in ('action_cancel', 'action_reset_draft', 'action_select'):
            self._assert_material_state_projection('ScMaterialRfq', model, method)
        for reviewer in (False, True):
            rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=reviewer, record_fields={'validation_status': 'pending'})
            self.assertEqual({row['method'] for row in rows}, {'action_cancel'} | ({'validate_tier', 'reject_tier'} if reviewer else set()))
        approved = self._general_contract_actions('approved', model=model)
        self.assertEqual({row['method'] for row in approved}, {'action_select', 'action_cancel'})

    def test_material_settlement_confirmation_is_separate_from_approval(self):
        model = 'sc.material.settlement'
        for method in ('action_confirm', 'action_cancel', 'action_reset_draft'):
            self._assert_material_state_projection('ScMaterialSettlement', model, method)
        rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=True, record_fields={'validation_status': 'pending'})
        self.assertEqual({row['method'] for row in rows}, {'validate_tier', 'reject_tier', 'action_cancel'})
        approved = self._general_contract_actions('approved', model=model)
        confirm = next(row for row in approved if row['method'] == 'action_confirm')
        self.assertEqual(confirm['action_semantics']['purpose'], 'complete')

    def test_equipment_plan_request_project_actual_review_actions(self):
        for model in ('sc.equipment.plan', 'sc.equipment.request'):
            for reviewer in (False, True):
                rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=reviewer, record_fields={'validation_status': 'pending'})
                self.assertEqual({row['method'] for row in rows}, {'action_cancel'} | ({'validate_tier', 'reject_tier'} if reviewer else set()))
            rows = self._general_contract_actions('submitted', model=model, record_fields={'validation_status': 'no'})
            self.assertEqual({row['method'] for row in rows}, {'action_submit', 'action_cancel'})
            self.assertEqual(self._general_contract_actions('approved', model=model), [])

    def test_equipment_usage_settlement_confirmation_projection(self):
        for model in ('sc.equipment.usage', 'sc.equipment.settlement'):
            rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=True, record_fields={'validation_status': 'pending'})
            self.assertEqual({row['method'] for row in rows}, {'validate_tier', 'reject_tier', 'action_cancel'})
            approved = self._general_contract_actions('approved', model=model)
            self.assertEqual({row['method'] for row in approved}, {'action_confirm', 'action_cancel'})
            self.assertEqual(next(row for row in approved if row['method'] == 'action_confirm')['action_semantics']['purpose'], 'complete')
            self.assertEqual(self._general_contract_actions('confirmed', model=model), [])

    def test_labor_plan_request_actions_follow_review_facts(self):
        for model in ('sc.labor.plan', 'sc.labor.request', 'sc.material.rental.plan'):
            for reviewer in (False, True):
                rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=reviewer, record_fields={'validation_status': 'pending'})
                self.assertEqual({row['method'] for row in rows}, {'action_cancel'} | ({'validate_tier', 'reject_tier'} if reviewer else set()))
            self.assertEqual(self._general_contract_actions('approved', model=model), [])
            self.assertEqual({row['method'] for row in self._general_contract_actions('cancel', model=model)}, {'action_reset_draft'})

    def test_rental_approval_modifiers_declare_their_view_fields(self):
        path = DEFAULT_SERVICE.parents[2] / 'views/core/material_rental_views.xml'
        root = ET.parse(path)
        for kind in ('plan', 'order', 'settlement'):
            form = root.find(".//record[@id='view_sc_material_rental_%s_form']//form" % kind)
            declared = {field.get('name') for field in form.iter('field')} | {'id'}
            for button in form.findall('./header/button'):
                expression = button.get('invisible')
                if expression:
                    dependencies = {node.id for node in ast.walk(ast.parse(expression, mode='eval')) if isinstance(node, ast.Name)}
                    self.assertFalse(dependencies - declared, (kind, button.get('name'), dependencies - declared))

    def test_rental_order_review_and_execution_have_distinct_purposes(self):
        model = 'sc.material.rental.order'
        pending = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=True, record_fields={'validation_status': 'pending'})
        self.assertEqual({row['method'] for row in pending}, {'validate_tier', 'reject_tier', 'action_cancel'})
        for state, method, purpose in [('approved', 'action_activate', 'start_execution'), ('active', 'action_return', 'complete'), ('returned', 'action_settle', 'complete')]:
            rows = self._general_contract_actions(state, model=model)
            row = next(row for row in rows if row['method'] == method)
            self.assertEqual(row['action_semantics']['purpose'], purpose)
            self.assertFalse(any(row['method'] == 'validate_tier' for row in rows))
        self.assertEqual({row['method'] for row in self._general_contract_actions('returned', model=model)}, {'action_settle'})

    def test_rental_payment_gap_is_visible_and_blocks_only_payment(self):
        tree = ast.parse(DEFAULT_SERVICE.read_text())
        methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in {'_evidence_gate', '_gate'}]
        for method in methods:
            method.decorator_list = []
        ns = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), str(DEFAULT_SERVICE), 'exec'), ns)
        path = DEFAULT_SERVICE.parents[1] / 'core/material_rental.py'
        method = next(n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.FunctionDef) and n.name == '_payment_confirmation_blocker')
        ns['_'] = lambda text: text
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), ns)
        record = SimpleNamespace(_name='sc.material.rental.settlement', state='confirmed')
        record.ensure_one = lambda: None
        record.sudo = lambda: record
        record.with_context = lambda **values: record
        record.payment_request_ids = []
        record._payment_cancellation_blocker = lambda: None
        record._payment_confirmation_blocker = lambda: ns['_payment_confirmation_blocker'](record)
        service = SimpleNamespace()
        service._gate = lambda *args, **kw: ns['_gate'](service, *args, **kw)
        gates = ns['_evidence_gate'](service, record)
        rows = self._general_contract_actions('confirmed', model=record._name, evidence_gate=gates)
        payment = next(row for row in rows if row['method'] == 'action_paid')
        self.assertFalse(payment['enabled'])
        self.assertEqual(payment['reason_code'], 'RENTAL_PAYMENT_ATTRIBUTION_MISSING')
        self.assertTrue(payment['blocked_message'])
        self.assertTrue(next(row for row in rows if row['method'] == 'action_cancel')['enabled'])
        record.state = 'approved'
        self.assertEqual(ns['_evidence_gate'](service, record), [])

    def test_rental_cancellation_contract_uses_the_execution_predicate(self):
        tree = ast.parse(DEFAULT_SERVICE.read_text())
        methods = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in {'_evidence_gate', '_gate'}]
        path = DEFAULT_SERVICE.parents[1] / 'core/material_rental.py'
        methods.append(next(n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.FunctionDef) and n.name == '_payment_cancellation_blocker'))
        for method in methods: method.decorator_list = []
        ns = {'_': lambda text: text}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), str(path), 'exec'), ns)
        class Rows(list):
            def filtered(self, predicate): return Rows(filter(predicate, self))
            def mapped(self, name): return Rows(child for row in self for child in getattr(row, name))
        record = SimpleNamespace(_name='sc.material.rental.settlement', state='confirmed', ensure_one=lambda: None, _payment_confirmation_blocker=lambda: None)
        record.sudo = lambda: record
        record.with_context = lambda **values: record
        record._payment_cancellation_blocker = lambda: ns['_payment_cancellation_blocker'](record)
        service = SimpleNamespace()
        service._gate = lambda *args, **kw: ns['_gate'](service, *args, **kw)
        for state, ledger_state, reason in [('approved', None, 'RENTAL_PAYMENT_OBLIGATIONS_ACTIVE'), ('cancel', 'posted', 'RENTAL_PAYMENT_FACTS_ACTIVE'), ('cancel', 'reversed', ''), ('draft', None, '')]:
            record.payment_request_ids = Rows([SimpleNamespace(state=state, ledger_line_ids=Rows([SimpleNamespace(state=ledger_state)]) if ledger_state else Rows())])
            blocker = record._payment_cancellation_blocker()
            if reason:
                self.assertEqual(blocker['reason_code'], reason)
            else:
                self.assertIsNone(blocker)
            gates = ns['_evidence_gate'](service, record)
            self.assertEqual(bool([gate for gate in gates if gate['blocking'] and 'cancel' in gate['actionKeys']]), bool(reason))
            rows = self._general_contract_actions('confirmed', model=record._name, evidence_gate=gates)
            cancel = next(row for row in rows if row['method'] == 'action_cancel')
            self.assertEqual(cancel['enabled'], not bool(reason))
            self.assertEqual(cancel['reason_code'], reason or 'OK')
            self.assertEqual(bool(cancel['blocked_message']), bool(reason))
            self.assertTrue(next(row for row in rows if row['method'] == 'action_paid')['enabled'])

    def test_rental_settlement_review_and_confirmation_are_distinct(self):
        model = 'sc.material.rental.settlement'
        for reviewer in (False, True):
            rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=reviewer, record_fields={'validation_status': 'pending'})
            self.assertEqual({row['method'] for row in rows}, {'validate_tier', 'reject_tier', 'action_cancel'} if reviewer else {'action_cancel'})
        rows = self._general_contract_actions('approved', model=model)
        self.assertEqual({row['method'] for row in rows}, {'action_confirm', 'action_cancel'})
        self.assertEqual(next(row for row in rows if row['method'] == 'action_confirm')['action_semantics']['purpose'], 'complete')
        self.assertFalse(any(row['method'] == 'action_paid' for row in rows))

    def test_labor_execution_family_confirmation_projection(self):
        for model in ('sc.attendance.checkin', 'sc.labor.usage', 'sc.labor.settlement'):
            rows = self._general_contract_actions('submitted', model=model, approval_phase='pending', can_review=True, record_fields={'validation_status': 'pending'})
            self.assertEqual({row['method'] for row in rows}, {'validate_tier', 'reject_tier', 'action_cancel'})
            approved = self._general_contract_actions('approved', model=model)
            self.assertEqual({row['method'] for row in approved}, {'action_confirm', 'action_cancel'})
            self.assertEqual(next(row for row in approved if row['method'] == 'action_confirm')['action_semantics']['purpose'], 'complete')
            self.assertEqual({row['method'] for row in self._general_contract_actions('cancel', model=model)}, {'action_reset_draft'})

    def test_material_inbound_reset_matches_business_sources(self):
        self._assert_material_state_projection("ScMaterialInbound", "sc.material.inbound", "action_reset_draft")

    def test_material_inbound_cancel_matches_business_sources(self):
        self._assert_material_state_projection("ScMaterialInbound", "sc.material.inbound", "action_cancel")

    def test_material_acceptance_reset_matches_business_sources(self):
        self._assert_material_state_projection("ScMaterialAcceptance", "sc.material.acceptance", "action_reset_draft")

    def test_acceptance_quality_actions_are_separate_from_tier_decisions(self):
        rows = self._general_contract_actions('approved', model='sc.material.acceptance')
        by_method = {row['method']: row for row in rows}
        for method in ('action_accept', 'action_reject'):
            self.assertEqual(by_method[method]['action_semantics']['purpose'], 'complete')
        self.assertNotIn('validate_tier', by_method)
        self.assertNotIn('reject_tier', by_method)
        pending = self._general_contract_actions('submitted', model='sc.material.acceptance', approval_phase='pending', can_review=True, record_fields={'validation_status': 'pending'})
        self.assertEqual({row['method'] for row in pending}, {'validate_tier', 'reject_tier', 'action_cancel'})

    def test_material_acceptance_cancel_matches_business_sources(self):
        self._assert_material_state_projection("ScMaterialAcceptance", "sc.material.acceptance", "action_cancel")

    def test_unavailable_actions_keep_meaning_without_becoming_execution_grants(self):
        tree = ast.parse(DEFAULT_SERVICE.read_text(encoding="utf-8"))
        methods = [
            next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
            for name in ("_declared_actions", "_action_input_contract")
        ]
        for method in methods:
            method.decorator_list = []
        assignment = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "ACTIONS" for t in n.targets))
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[assignment, *methods], type_ignores=[])), str(DEFAULT_SERVICE), "exec"), namespace)
        service = SimpleNamespace(ACTIONS=namespace["ACTIONS"])
        service._action_input_contract = lambda current_profile, key: namespace["_action_input_contract"](service, current_profile, key)
        profile = load_profiles()["project.project"]
        declarations = namespace["_declared_actions"](service, profile)
        meanings = {row["method"]: row["action_semantics"]["purpose"] for row in declarations}
        self.assertEqual(meanings["action_sc_start"], "start_execution")
        self.assertEqual(meanings["validate_tier"], "approve")
        self.assertEqual(meanings["reject_tier"], "reject")
        self.assertTrue(all("enabled" not in row and "target" not in row for row in declarations))
        available = self._general_contract_actions("draft", model="project.project", record_fields={"sc_approval_state": "draft", "validation_status": "no"})
        self.assertNotIn("action_sc_start", [row["method"] for row in available if row["enabled"]])
        start = next(row for row in available if row["method"] == "action_sc_start")
        self.assertFalse(start["enabled"])
        self.assertEqual(start["reason_code"], "PROJECT_NOT_APPROVED_FOR_START")
        self.assertTrue(start["blocked_message"])
        self.assertEqual(start["action_semantics"]["purpose"], "start_execution")
        self.assertNotIn("validate_tier", [row["method"] for row in available])
        self.assertEqual(namespace["_declared_actions"](service, {"method_by_action": {"undeclared": "action_guess"}}), [])

    def test_pay_entry_retires_conditional_body_guidance_and_old_anchors(self):
        root = Path(__file__).resolve().parents[2]
        views = ET.parse(root / "addons/smart_construction_core/views/core/payment_request_views.xml")
        pay = views.find(".//record[@id='view_payment_request_pay_form']/field[@name='arch']")
        base = views.find(".//record[@id='view_payment_request_form']/field[@name='arch']/form")
        self.assertIsNotNone(base)
        self.assertFalse([node for node in base.iter() if "alert" in node.get("class", "").split()])
        for name in ("legal_next_action_display", "payment_blocking_reason_display", "settlement_compliance_message"):
            self.assertIsNone(base.find(".//field[@name='%s']" % name))
        self.assertFalse([node for node in pay.findall("xpath") if "alert" in node.get("expr", "")])
        self.assertTrue(base.findall(".//field[@name='amount']"))
        self.assertIn("action_guidance", base.find("header/button[@name='action_submit']").get("options", ""))
        config = ET.parse(root / "addons/smart_construction_core/data/payment_request_form_productization_contract.xml")
        carrier = config.find(".//record[@id='business_config_contract_payment_request_pay_productized_form_v1']/field[@name='contract_json']")
        form = ast.literal_eval(carrier.get("eval"))["view_orchestration"]["views"]["form"]
        self.assertTrue(form["semantic_anchors"])
        self.assertFalse({"task", "risk"}.intersection(row["role"] for row in form["semantic_anchors"]))
        # The shared base and sibling receipt retain their separate responsibilities.
        self.assertIsNotNone(views.find(".//record[@id='view_payment_request_form']"))

    def test_native_partner_decision_guard_and_payment_override_share_fact(self):
        root = Path(__file__).resolve().parents[2]
        partner_path = root / "addons/smart_construction_core/models/support/partner_business.py"
        payment_path = root / "addons/smart_construction_core/models/core/payment_request.py"
        names = {"_sc_transaction_guidance", "_sc_assert_transaction_eligible", "_native_submit_action_guidance", "_payment_advisory", "_payment_force_block_enabled"}
        methods = []
        for path in (partner_path, payment_path):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.FunctionDef) and node.name in names:
                    node.decorator_list = []
                    methods.append(node)
        class UserError(Exception):
            pass
        ns = {"UserError": UserError, "_": lambda text, **values: text % values if values else text}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), "native-guidance", "exec"), ns)
        for state, active in (("eligible", True), ("review_required", True), ("blocked", True), ("blocked", False)):
            partner = SimpleNamespace(ensure_one=lambda: None, active=active, sc_transaction_eligibility=state,
                                      sc_transaction_eligibility_reason="Native reason", display_name="Party")
            partner._sc_transaction_guidance = lambda label=None: ns["_sc_transaction_guidance"](partner, label)
            decision = partner._sc_transaction_guidance()
            if state == "blocked":
                with self.assertRaises(UserError):
                    ns["_sc_assert_transaction_eligible"]([partner])
            else:
                self.assertTrue(ns["_sc_assert_transaction_eligible"]([partner]))
            for force in (False, True):
                record = SimpleNamespace(ensure_one=lambda: None, partner_id=partner, type="pay", _get_bool_param=lambda key, default=False: force)
                record._payment_force_block_enabled = lambda code: ns["_payment_force_block_enabled"](record, code)
                record._payment_advisory = lambda *args, **kwargs: ns["_payment_advisory"](record, *args, **kwargs)
                record._payment_amount_feedback_message = lambda code, message: message
                record._payment_amount_feedback_items = lambda code, items: list(items or [])
                fact = ns["_native_submit_action_guidance"](record)
                expected_block = not active or (state != "eligible" and force)
                self.assertEqual(fact["blocking"], expected_block)
                self.assertEqual(fact["requires_confirmation"], active and state != "eligible" and not force)
                self.assertEqual(fact["method"], "action_submit")
                if state != "eligible":
                    self.assertIn("Native reason", fact["message"])

    def test_payment_readiness_displays_shared_funding_guidance_once(self):
        root = Path(__file__).resolve().parents[2]
        source = root / "addons/smart_construction_core/services/baseline_readiness.py"
        function = next(
            node for node in ast.parse(source.read_text()).body
            if isinstance(node, ast.FunctionDef) and node.name == "readiness_display"
        )
        reason = "项目未满足资金承载条件"
        first_hint = "先完成资金承载设置"
        second_hint = "核对生效期间"
        message = f"{reason}；{first_hint}"
        result = {
            "status": "blocked", "message": message,
            "next_step": {"label": "处理阻塞原因"},
            "checks": [
                {"status": "blocked", "message": message, "next_step": f"{first_hint}；{second_hint}"},
            ],
        }
        namespace = {"build_readiness": lambda *args: result}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
        model = SimpleNamespace(id=1, env=None, _name="payment.request")
        rendered = namespace["readiness_display"](model)
        for detail in (reason, first_hint, second_hint):
            self.assertEqual(rendered.count(detail), 1, rendered)

    def test_risk_exception_allowlist_and_ledger_policy_share_native_resolver(self):
        import re
        root = Path(__file__).resolve().parents[2]
        paths = [root / "addons/smart_construction_core/models/core" / name for name in ("payment_request.py", "payment_ledger.py")]
        paths.append(root / "addons/smart_construction_core/models/support/state_guard.py")
        names = {"_payment_advisory_from_exception", "_payment_force_block_enabled", "_payment_advisory", "_check_request_state", "raise_guard"}
        methods = [n for p in paths for n in ast.walk(ast.parse(p.read_text())) if isinstance(n, ast.FunctionDef) and n.name in names]
        class UserError(Exception): pass
        class AccessError(UserError): pass
        class ValidationError(UserError): pass
        ns = {"re": re, "UserError": UserError, "AccessError": AccessError, "ValidationError": ValidationError, "_": lambda value: value}
        exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), "payment-policy", "exec"), ns)
        for global_force, code_force in ((False, False), (True, False), (False, True)):
            record = SimpleNamespace(state="approved", payment_basis_type="standard_settlement", settlement_id=SimpleNamespace(state="draft"))
            record._get_bool_param = lambda key, default=False: global_force if key == "sc.payment.force_block_all" else code_force
            record._payment_force_block_enabled = lambda code: ns["_payment_force_block_enabled"](record, code)
            record._payment_advisory = lambda *a, **kw: ns["_payment_advisory"](record, *a, **kw)
            record._payment_amount_feedback_message = lambda code, message: message
            record._payment_amount_feedback_items = lambda code, items: list(items or [])
            for code in ("P0_PAYMENT_OVER_BALANCE", "P0_MATERIAL_PAYMENT_OVER_BALANCE"):
                result = ns["_payment_advisory_from_exception"](record, UserError("[SC_GUARD:%s] risk" % code))
                self.assertEqual(result["force_block_enabled"], global_force or code_force)
            with self.assertRaises(UserError) as funding_error:
                ns["raise_guard"](
                    "P0_PAYMENT_FUNDING_NOT_READY", "项目", "提交付款申请",
                    reasons=["项目未满足资金承载条件"], hints=["请先完成项目资金承载设置"],
                )
            funding = ns["_payment_advisory_from_exception"](record, funding_error.exception)
            self.assertEqual(funding["force_block_enabled"], global_force or code_force)
            self.assertEqual(funding["suggested_action"], "setup_project_funding")
            self.assertEqual(funding["reasons"], ["项目未满足资金承载条件"])
            self.assertEqual(funding["hints"], ["请先完成项目资金承载设置"])
            if global_force or code_force:
                self.assertEqual(funding["message"], str(funding_error.exception))
            else:
                self.assertEqual(funding["message"], "风险提示：项目未满足资金承载条件；请先完成项目资金承载设置")
            ledger = SimpleNamespace(env=SimpleNamespace(context={"payment_soft_gate": True}))
            if global_force or code_force:
                with self.assertRaises(UserError): ns["_check_request_state"](ledger, record)
            else:
                ns["_check_request_state"](ledger, record)
            ledger.env.context = {}
            with self.assertRaises(UserError): ns["_check_request_state"](ledger, record)
            for error in (AccessError("[SC_GUARD:P0_PAYMENT_OVER_BALANCE] denied"), ValidationError("invalid"), UserError("[SC_GUARD:UNKNOWN] unknown"), UserError("[SC_GUARD:P0_PAYMENT_FUNDING_BASELINE_INVALID] invariant"), RuntimeError("unexpected")):
                with self.assertRaises(type(error)) as caught: ns["_payment_advisory_from_exception"](record, error)
                self.assertIs(caught.exception, error)

    def _general_contract_actions(self, state, *, approval_phase="none", can_review=False, model="sc.general.contract", record_fields=None, evidence_gate=None, approval_required=False):
        # Execute the shipped projection method, not a duplicate of its algorithm.
        tree = ast.parse(DEFAULT_SERVICE.read_text(encoding="utf-8"))
        methods = [
            next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
            for name in ("_available_actions", "_action_input_contract", "_gate")
        ]
        for method in methods:
            method.decorator_list = []
        assignment = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "ACTIONS" for t in n.targets))
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[assignment, *methods], type_ignores=[])), str(DEFAULT_SERVICE), "exec"), namespace)
        values = dict(record_fields or {})
        def matches(domain):
            return all(values.get(field) == value if operator == '=' else values.get(field) not in value
                       for field, operator, value in domain)
        record = SimpleNamespace(_name=model, id=23, can_review=can_review, filtered_domain=matches)
        # The projection reads one fact about the business to decide whether a
        # submission step still exists: the active approval rule.
        class PolicyEnv(dict):
            company = SimpleNamespace(id=8)
        service = SimpleNamespace(
            ACTIONS=namespace["ACTIONS"],
            env=PolicyEnv({"sc.approval.policy": SimpleNamespace(
                is_approval_required=lambda model, company: approval_required,
            )}),
        )
        service._gate = lambda *args, **kwargs: namespace["_gate"](service, *args, **kwargs)
        service._action_input_contract = lambda current_profile, key: namespace["_action_input_contract"](service, current_profile, key)
        return namespace["_available_actions"](service, record, load_profiles()[record._name], state, "", approval_phase, evidence_gate or [])

    def test_general_contract_signing_binds_the_existing_business_method(self):
        for state in ("draft", "confirmed"):
            with self.subTest(state=state):
                action = next(a for a in self._general_contract_actions(state) if a["key"] == "complete")
                self.assertEqual(action["method"], "action_signed")
                self.assertEqual(action["label"], "已签署")
                self.assertEqual(action["target"], {"model": "sc.general.contract", "id": 23, "method": "action_signed"})
                self.assertEqual(action["action_semantics"]["executor"], "contract.action")
                self.assertEqual(action["action_semantics"]["purpose"], "complete")

    def test_general_contract_signing_is_not_declared_in_terminal_or_unknown_states(self):
        for state in ("signed", "cancel", "legacy_confirmed", "unknown"):
            with self.subTest(state=state):
                self.assertNotIn("action_signed", [a["method"] for a in self._general_contract_actions(state)])

    def test_signing_does_not_replace_approval_or_grant_reviewer_actions(self):
        actions = self._general_contract_actions("draft", approval_phase="pending", can_review=False)
        self.assertIn("action_confirm", [a["method"] for a in actions])
        self.assertIn("action_signed", [a["method"] for a in actions])
        self.assertNotIn("validate_tier", [a["method"] for a in actions])
        self.assertNotIn("reject_tier", [a["method"] for a in actions])
        reviewer = self._general_contract_actions("draft", approval_phase="pending", can_review=True)
        self.assertIn("validate_tier", [a["method"] for a in reviewer])

    def _sign_record(self, state, *, approval_completes=True, anchor_valid=True):
        path = DEFAULT_SERVICE.parents[1] / "core/general_contract.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        method = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "action_signed")
        namespace = {"UserError": ValueError, "_": lambda text: text}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(path), "exec"), namespace)
        record = SimpleNamespace(state=state, approval_calls=0, contexts=[])
        def confirm():
            record.approval_calls += 1
            if approval_completes:
                record.state = "confirmed"
        def check_anchor():
            if not anchor_valid:
                raise ValueError("missing business anchor")
        def with_context(**kwargs):
            record.contexts.append(kwargs)
            return record
        def write(values):
            record.__dict__.update(values)
        record.action_confirm = confirm
        record._check_business_anchor = check_anchor
        record.with_context = with_context
        record.write = write
        return record, lambda: namespace["action_signed"]([record])

    def test_signing_executes_the_existing_confirmation_before_draft_transition(self):
        record, execute = self._sign_record("draft")
        execute()
        self.assertEqual(record.approval_calls, 1)
        self.assertEqual(record.state, "signed")
        self.assertIn({"allow_transition": True}, record.contexts)

    def test_pending_approval_does_not_become_signed(self):
        record, execute = self._sign_record("draft", approval_completes=False)
        execute()
        self.assertEqual(record.approval_calls, 1)
        self.assertEqual(record.state, "draft")

    def test_signing_preserves_business_anchor_validation(self):
        record, execute = self._sign_record("confirmed", anchor_valid=False)
        with self.assertRaises(ValueError):
            execute()
        self.assertEqual(record.state, "confirmed")

    def test_signing_rejects_states_outside_the_declared_sources(self):
        for state in ("signed", "cancel", "legacy_confirmed"):
            record, execute = self._sign_record(state)
            with self.assertRaises(ValueError):
                execute()
            self.assertEqual(record.state, state)

    def test_plan_start_is_published_only_after_confirmation(self):
        for state in ("draft", "confirmed", "in_progress", "done", "cancel"):
            actions = self._general_contract_actions(state, model="sc.plan")
            starts = [a for a in actions if a["method"] == "action_start"]
            self.assertEqual(bool(starts), state == "confirmed")
            if starts:
                self.assertEqual(starts[0]["action_semantics"]["purpose"], "start_execution")

    def test_red_flush_confirmation_requires_approved_state(self):
        profile = load_profiles()["sc.output.invoice.adjustment"]
        submit_states = {
            state for state, keys in profile["state_actions"].items() if "submit" in keys
        }
        for state in ("draft", "submitted", "approved", "rejected", "confirmed", "cancel", "unknown"):
            actions = self._general_contract_actions(state, model="sc.output.invoice.adjustment")
            methods = {action["method"] for action in actions}
            # 提交是统一入口；办理动作只在审批通过后开放。
            self.assertEqual("action_submit" in methods, state in submit_states)
            self.assertEqual("action_confirm" in methods, state == "approved")
            self.assertEqual("action_cancel" in methods, state in ("draft", "rejected", "approved"))
            for action in actions:
                if action["method"] == "action_confirm":
                    self.assertEqual(action["action_semantics"]["purpose"], "complete")

    def test_tender_guarantee_confirmed_cash_has_no_cancel_or_reset(self):
        profile = load_profiles()["tender.guarantee"]
        submit_states = {
            state for state, keys in profile["state_actions"].items() if "submit" in keys
        }
        for state in ("draft", "submitted", "approved", "rejected", "confirmed", "cancel", "unknown"):
            actions = self._general_contract_actions(state, model="tender.guarantee")
            methods = {action["method"] for action in actions}
            self.assertEqual("action_submit" in methods, state in submit_states)
            self.assertEqual("action_confirm" in methods, state == "approved")
            self.assertEqual("action_cancel" in methods, state in ("draft", "rejected"))
            self.assertEqual("action_reset_draft" in methods, state in ("cancel", "rejected"))
            for action in actions:
                if action["method"] == "action_confirm":
                    self.assertEqual(action["action_semantics"]["purpose"], "complete")

    def test_plan_completion_and_reopening_follow_model_preconditions(self):
        for state in ("draft", "confirmed", "in_progress", "done", "cancel"):
            methods = [a["method"] for a in self._general_contract_actions(state, model="sc.plan")]
            self.assertEqual("action_done" in methods, state == "in_progress")
            self.assertEqual("action_reset_draft" in methods, state == "cancel")

    def test_document_archival_and_reset_follow_approval_boundaries(self):
        for state in ("draft", "review", "approved", "done", "cancel", "unknown"):
            actions = self._general_contract_actions(state, model="sc.project.document")
            resets = [a for a in actions if a["method"] == "action_reset_to_draft"]
            self.assertEqual(bool(resets), state in ("done", "cancel"))
            if resets:
                self.assertEqual(resets[0]["action_semantics"]["purpose"], "reopen")
            archives = [a for a in actions if a["method"] == "action_archive"]
            self.assertEqual(bool(archives), state == "approved")
            if archives:
                self.assertEqual(archives[0]["action_semantics"]["purpose"], "complete")

    def test_plan_fix_does_not_add_start_to_other_shared_profile_consumers(self):
        profile = load_profiles()["sc.fund.account.operation"]
        self.assertNotIn("action_start", profile["method_by_action"].values())

    def test_same_named_method_on_another_model_does_not_cover_a_button(self):
        with patch("native_view_workflow_action_coverage_guard.adopted_models", return_value={"first", "second"}), patch(
            "native_view_workflow_action_coverage_guard.declared_methods", return_value={("first", "action_approve")}
        ), patch("native_view_workflow_action_coverage_guard.native_object_buttons", return_value={("second", "action_approve"): 1}):
            errors = validate()
            self.assertEqual(len(errors), 1)
            self.assertIn("second: native button 'action_approve'", errors[0])

    def test_expense_and_settlement_native_approval_match_contract_without_second_confirmation(self):
        root = DEFAULT_SERVICE.parents[2]
        profiles = load_profiles()
        for filename, model, expected_forms in (
            ('expense_claim_views.xml', 'sc.expense.claim', 2),
            ('settlement_views.xml', 'sc.settlement.order', 1),
        ):
            tree = ET.parse(root / 'views/core' / filename)
            forms = [record for record in tree.findall('.//record')
                     if record.findtext("field[@name='model']") == model and record.find('.//form') is not None]
            self.assertEqual(len(forms), expected_forms)
            for form in forms:
                buttons = {button.get('name'): button for button in form.findall('.//header/button')}
                self.assertNotIn('action_approve', buttons)
                for action in ('approve', 'reject'):
                    method = profiles[model]['method_by_action'][action]
                    self.assertIn(method, buttons)
                    self.assertIn('can_review', buttons[method].get('invisible', ''))
                    self.assertIn('validation_status', buttons[method].get('invisible', ''))
                self.assertIn('action_done', buttons)

    def test_finance_execution_is_available_only_after_submission_confirmation(self):
        for filename, model, method in (
            ('receipt_income', 'sc.receipt.income', 'action_received'),
            ('self_funding_registration', 'sc.self.funding.registration', 'action_done'),
            ('financing_loan', 'sc.financing.loan', 'action_done'),
            ('treasury_reconciliation', 'sc.treasury.reconciliation', 'action_reconcile'),
        ):
            for state in ('draft', 'confirmed'):
                actions = self._general_contract_actions(state, model=model)
                self.assertEqual(method in [action['method'] for action in actions], state == 'confirmed')
            tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core' / (filename + '_views.xml'))
            buttons = tree.findall(".//button[@name='%s']" % method)
            self.assertTrue(buttons)
            for button in buttons:
                self.assertEqual(button.get('invisible'), "state != 'confirmed'")

    def test_contract_execution_native_and_projection_require_confirmation(self):
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/contract_views.xml')
        buttons = tree.findall(".//button[@name='action_set_running']")
        self.assertEqual(len(buttons), 3)
        for button in buttons:
            self.assertEqual(button.get('invisible'), "state != 'confirmed'")
        for model in ('construction.contract', 'construction.contract.income', 'construction.contract.expense'):
            for state in ('draft', 'confirmed', 'running', 'closed'):
                actions = self._general_contract_actions(state, model=model)
                self.assertEqual('action_set_running' in [action['method'] for action in actions], state == 'confirmed')

    def test_payment_execution_actions_match_domain_and_native_state_boundaries(self):
        expected = {
            'draft': {'action_confirm', 'action_cancel'},
            'confirmed': {'action_paid', 'action_cancel'},
            'paid': {'action_reverse_payment'},
            'cancel': set(), 'legacy_confirmed': set(), 'unknown': set(),
        }
        for state, methods in expected.items():
            with self.subTest(state=state):
                actions = self._general_contract_actions(state, model='sc.payment.execution')
                self.assertEqual({action['method'] for action in actions}, methods)
                if state == 'paid':
                    self.assertEqual(actions[0]['label'], '撤销付款')
                    self.assertEqual(actions[0]['target'], {'model': 'sc.payment.execution', 'id': 23, 'method': 'action_reverse_payment'})
                    self.assertEqual(actions[0]['action_semantics']['purpose'], 'cancel_record')
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/payment_execution_views.xml')
        for method, state in [('action_paid', 'confirmed'), ('action_reverse_payment', 'paid')]:
            buttons = tree.findall(".//button[@name='%s']" % method)
            self.assertTrue(buttons)
            for button in buttons:
                self.assertEqual(button.get('invisible'), "state != '%s'" % state)
                self.assertEqual(button.get('groups'), 'smart_construction_core.group_sc_cap_finance_manager')

    def test_payment_reversal_native_confirmation_projects_without_method_guessing(self):
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/payment_execution_views.xml')
        button = tree.find(".//button[@name='action_reverse_payment']")
        self.assertIsNotNone(button)
        message = button.get('confirm')
        self.assertTrue(message)
        self.assertIn('付款台账', message)
        self.assertIn('已批准', message)
        parser = DEFAULT_SERVICE.parents[3] / 'smart_core/app_config_engine/services/view_Parser/parsers Tree Form.py'
        method = next(n for n in ast.walk(ast.parse(parser.read_text())) if isinstance(n, ast.FunctionDef) and n.name == '_button_action_safety')
        namespace = {'_': lambda text: text}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(parser), 'exec'), namespace)
        safety = namespace['_button_action_safety'](None, btn_node=button, btype='object',
            method=button.get('name'), label=button.get('string'), classes=['btn-secondary'], confirm=message, level='header')
        self.assertEqual(safety['classification'], 'danger')
        self.assertTrue(safety['requires_confirm'])
        self.assertEqual(safety['confirm_message'], message)

    def test_contract_event_uses_real_reviewer_actions_and_resubmission(self):
        self.assertEqual({a['method'] for a in self._general_contract_actions('draft', model='sc.contract.event')}, {'action_submit', 'action_cancel'})
        self.assertEqual({a['method'] for a in self._general_contract_actions('rejected', model='sc.contract.event')}, {'action_submit', 'action_cancel'})
        for can_review in (True, False):
            actions = self._general_contract_actions('submitted', model='sc.contract.event', approval_phase='pending', can_review=can_review)
            self.assertEqual({a['method'] for a in actions}, {'action_cancel', 'validate_tier', 'reject_tier'} if can_review else {'action_cancel'})
        self.assertEqual({a['method'] for a in self._general_contract_actions('approved', model='sc.contract.event')}, {'action_done'})
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/contract_event_views.xml')
        buttons = {b.get('name'): b for b in tree.findall('.//header/button')}
        self.assertNotIn('action_approve', buttons)
        self.assertNotIn('action_reject', buttons)
        for method in ('validate_tier', 'reject_tier'):
            self.assertIn('can_review', buttons[method].get('invisible'))

    def test_plan_native_and_contract_actions_match_executable_model_states(self):
        model = DEFAULT_SERVICE.parents[1] / 'core/plan_management.py'
        names = {'action_confirm', 'action_start', 'action_done', 'action_cancel', 'action_reset_draft'}
        methods = [node for node in ast.walk(ast.parse(model.read_text())) if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {'UserError': ValueError, '_': lambda text: text,
                     'fields': SimpleNamespace(Date=SimpleNamespace(context_today=lambda record: '2026-09-30'))}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(model), 'exec'), namespace)
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/plan_management_views.xml')
        buttons = {button.get('name'): button for button in tree.findall('.//header/button') if button.get('name') in names}
        self.assertEqual(set(buttons), names)
        class Plan:
            def __init__(self, state):
                self.state = state
                self.env = {'sc.approval.policy': SimpleNamespace(_start_submission_review=lambda rec: False, _assert_submission_approved=lambda rec, states: None)}
            def with_context(self, **kwargs): return self
            def __iter__(self): return iter([self])
            def _check_business_anchor(self, **kwargs): pass
            def write(self, values): self.__dict__.update(values)
            def _write_document_state(self, values): self.write(values)
        for state in ('draft', 'confirmed', 'in_progress', 'done', 'cancel', 'unknown'):
            with self.subTest(state=state):
                executable = set()
                for method in names:
                    try: namespace[method](Plan(state))
                    except ValueError: continue
                    executable.add(method)
                visible = {method for method, button in buttons.items()
                           if not eval(button.get('invisible'), {'__builtins__': {}}, {'state': state, 'validation_status': 'no'})}
                projected = {action['method'] for action in self._general_contract_actions(state, model='sc.plan')}
                self.assertEqual(visible, executable)
                self.assertEqual(projected, executable)

    def test_diary_completion_and_reviewer_actions_match_native_contract(self):
        for state in ('draft', 'confirmed', 'done', 'cancel', 'legacy_confirmed'):
            actions = self._general_contract_actions(state, model='sc.construction.diary')
            self.assertEqual('action_done' in {a['method'] for a in actions}, state == 'confirmed')
        for reviewer in (False, True):
            actions = self._general_contract_actions('draft', model='sc.construction.diary', approval_phase='pending', can_review=reviewer)
            self.assertEqual('validate_tier' in {a['method'] for a in actions}, reviewer)
            self.assertEqual('reject_tier' in {a['method'] for a in actions}, reviewer)
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/construction_diary_views.xml')
        buttons = {b.get('name'): b for b in tree.findall('.//header/button')}
        self.assertEqual(buttons['action_done'].get('invisible'), "state != 'confirmed'")
        self.assertEqual(buttons['action_cancel'].get('invisible'), "state not in ('draft', 'confirmed')")
        for name in ('validate_tier', 'reject_tier'):
            self.assertIn('can_review', buttons[name].get('invisible'))

    def test_diary_content_provider_cannot_accept_or_return_contract_structure(self):
        path = DEFAULT_SERVICE.parents[2] / 'core_extension.py'
        names = {'smart_core_contract_content', '_sc_plan_delete_denial'}
        methods = [n for n in ast.parse(path.read_text()).body
                   if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual({node.name for node in methods}, names)
        provider = next(node for node in methods if node.name == 'smart_core_contract_content')
        self.assertEqual([arg.arg for arg in provider.args.args], ['env', 'source', 'context'])
        namespace = {'deepcopy': copy.deepcopy, '_sc_text': lambda value: str(value or ''),
                     '_sc_positive_int': lambda value, default: int(value or default),
                     '_contract_normalizers': SimpleNamespace(FIELD_SEMANTIC_DECLARATIONS={},
                         SEMANTIC_PRESENTATION_VOCABULARY={}, ATTACHMENT_ROLE_DECLARATIONS={})}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), 'exec'), namespace)
        source = {'model': 'sc.construction.diary', 'view_type': 'form'}
        before = copy.deepcopy(source)
        result = namespace['smart_core_contract_content'](None, source, {})
        self.assertEqual(source, before)
        self.assertEqual(set(result), {'schema', 'authority', 'field_presentation'})
        self.assertEqual(result['schema'], 'contract-content/v1')
        self.assertEqual(result['field_presentation']['semantics'], {})

    def test_project_actions_keep_approval_and_lifecycle_separate(self):
        for approved, pending, reviewer, expected in (
            (False, False, False, {'action_sc_submit', 'action_sc_close'}),
            (True, False, False, {'action_sc_start', 'action_sc_pause', 'action_sc_close'}),
            (False, True, False, {'action_sc_close'}),
            (False, True, True, {'validate_tier', 'reject_tier', 'action_sc_close'}),
        ):
            # This fixture invokes the action projection directly. Supply the
            # native lifecycle blocker that describe_record normally collects.
            pause_blocker = {
                'blocking': True,
                'actionKeys': ['pause'],
                'reasonCode': 'PROJECT_INITIATION_NOT_APPROVED',
                'message': '项目立项尚未审批通过',
            }
            actions = self._general_contract_actions('draft', model='project.project',
                evidence_gate=[] if approved else [pause_blocker],
                approval_phase='pending' if pending else 'none', can_review=reviewer,
                record_fields={'sc_approval_state': 'approved' if approved else 'draft', 'validation_status': 'pending' if pending else 'no'})
            self.assertEqual({a['method'] for a in actions if a['enabled']}, expected)
            disabled = {row['key']: row for row in actions if not row['enabled']}
            expected_disabled = ({'activate', 'pause'} if not approved else set()) | ({'submit'} if approved or pending else set())
            self.assertEqual(set(disabled), expected_disabled)
            for key, row in disabled.items():
                denial = (pause_blocker if key == 'pause' else
                          load_profiles()['project.project']['action_domain_denials'][key])
                self.assertEqual(row['reason_code'], denial['reasonCode'])
                self.assertEqual(row['blocked_message'], denial['message'])
                self.assertEqual(row['action_semantics']['executor'], 'contract.action')
        for state, expected in (
            ('in_progress', {'action_sc_pause', 'action_sc_mark_done', 'action_sc_begin_closing', 'action_sc_close'}),
            ('paused', {'action_sc_resume', 'action_sc_close'}),
            ('done', {'action_sc_begin_closing', 'action_sc_start_warranty', 'action_sc_close'}),
            ('closing', {'action_sc_start_warranty', 'action_sc_close'}),
            ('warranty', {'action_sc_close'}), ('closed', set()),
        ):
            actions = self._general_contract_actions(state, model='project.project')
            self.assertEqual({a['method'] for a in actions}, expected)
            for action in actions:
                self.assertEqual(action['action_semantics']['executor'], 'contract.action')
                self.assertNotEqual(action['action_semantics']['purpose'], 'cancel_record')

    def test_task_actions_follow_construction_state_and_real_reviewer(self):
        for state, expected in (('draft', 'action_prepare_task'), ('ready', 'action_start_task'), ('in_progress', 'action_mark_done'), ('done', None), ('cancelled', None)):
            actions = self._general_contract_actions(state, model='project.task')
            methods = {a['method'] for a in actions}
            self.assertEqual(methods, {expected} if expected else set())
        for can_review in (False, True):
            methods = {a['method'] for a in self._general_contract_actions('draft', model='project.task', approval_phase='pending', can_review=can_review)}
            self.assertEqual('validate_tier' in methods, can_review)
            self.assertEqual('reject_tier' in methods, can_review)
        self.assertEqual(load_profiles()['project.task']['state_field'], 'sc_state')

    def test_tax_deduction_requires_confirmation_and_keeps_finance_checks(self):
        path = DEFAULT_SERVICE.parents[1] / 'core/tax_deduction_registration.py'
        method = next(n for n in ast.walk(ast.parse(path.read_text())) if isinstance(n, ast.FunctionDef) and n.name == 'action_deduct')
        namespace = {'UserError': ValueError, '_': lambda text: text}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), 'exec'), namespace)
        class Record:
            deduction_confirm_date = '2026-09-30'
            deduction_amount = 100
            deduction_tax_amount = 10
            def __init__(self, state):
                self.state, self.calls = state, []
                self.env = {'sc.approval.policy': SimpleNamespace(
                    _assert_submission_approved=lambda rec, states: self.calls.append('approval'))}
            def __iter__(self): return iter([self])
            def _assert_finance_deduct_access(self): self.calls.append('finance')
            def _snapshot_audit_payload(self): return {'state': self.state}
            def _check_deduct_ready(self): self.calls.append('ready')
            def _check_company_contractor_deduction_responsibility_or_raise(self): self.calls.append('responsibility')
            def _write_finance_authority(self, values):
                self.calls.append('authority')
                self.state = values['state']
            def _audit_transition(self, *args, **kwargs): self.calls.append('audit')
        for state in ('draft', 'confirmed', 'deducted', 'legacy_confirmed', 'cancel'):
            record = Record(state)
            if state == 'confirmed':
                namespace['action_deduct'](record)
                self.assertEqual(record.calls, ['finance', 'approval', 'ready', 'responsibility', 'authority', 'audit'])
                self.assertEqual(record.state, 'deducted')
            else:
                with self.assertRaises(ValueError): namespace['action_deduct'](record)
                self.assertEqual(record.calls, ['finance'])
                self.assertEqual(record.state, state)
            actions = self._general_contract_actions(state, model='sc.tax.deduction.registration')
            self.assertEqual('action_deduct' in {a['method'] for a in actions}, state == 'confirmed')
        tree = ET.parse(DEFAULT_SERVICE.parents[2] / 'views/core/tax_deduction_registration_views.xml')
        self.assertEqual(tree.find(".//button[@name='action_deduct']").get('invisible'), "state != 'confirmed'")

    def test_shipped_buttons_are_accounted_for_by_actual_model_and_view_facts(self):
        coverage, errors = audit()
        self.assertEqual(errors, [])
        self.assertTrue(coverage)
        by_key = {(row["model"], row["method"]): row for row in coverage}
        self.assertEqual(len(by_key), len(coverage))
        for model, method in (
            ("sc.workbench.item", "action_open_source"),
            ("tender.guarantee", "action_open_treasury_ledger"),
        ):
            row = by_key[model, method]
            self.assertEqual((row["purpose"], row["access_mode"]), ("navigation", "read"))
        for method in ("action_view_tasks", "project_update_all_action"):
            row = by_key["project.project", method]
            self.assertEqual((row["purpose"], row["access_mode"], row["implementation"]),
                             ("navigation", "write", "odoo"))
        occurrences = by_key["project.project", "action_open_project_contracts"]["occurrences"]
        self.assertEqual(len({location["view"] for location in occurrences}), 2)
        self.assertEqual(by_key["sc.material.acceptance", "action_load_purchase_order_lines"]["purpose"],
                         "document_helper")

    def test_missing_or_conflicting_declaration_fails(self):
        for key in (("sc.material.settlement", "action_create_remaining_payment_request"),
                    ("sc.workbench.item", "action_open_source")):
            with self.subTest(key=key):
                facts, errors = model_declarations()
                facts.pop(key)
                with patch("native_view_workflow_action_coverage_guard.model_declarations",
                           return_value=(facts, errors)):
                    self.assertTrue(any(key[1] in error for error in validate()))
                facts[("payment.request", "action_submit")] = NativeButtonFact("navigation", "write"), "fixture"
                with patch("native_view_workflow_action_coverage_guard.model_declarations",
                           return_value=(facts, errors)):
                    self.assertTrue(any("workflow and model declarations conflict" in error for error in validate()))

    def test_model_extensions_bind_mixin_methods_to_the_exact_model(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "addons/test_module/models/test_models.py"
            source.parent.mkdir(parents=True)
            source.write_text("""
class Related:
    _name = "test.mixin"
    def inspect(self):
        pass

class Document:
    _name = "test.document"
    _inherit = ["test.mixin"]

class Extension:
    _inherit = ["test.document"]
    _sc_native_button_actions = (("inspect", "navigation", "write"),)

class SceneConfig:
    _name = "test.scene"
    _sc_read_scoped_button_methods = ("action_open_scope",)
    def action_open_scope(self):
        pass
""")
            facts, errors = model_declarations(root)
            self.assertEqual(errors, [])
            self.assertEqual(list(facts), [("test.document", "inspect")])
            self.assertEqual(facts["test.document", "inspect"][0], NativeButtonFact("navigation", "write"))
            original = source.read_text()
            source.write_text(original + """
class ConflictingExtension:
    _inherit = "test.document"
    _sc_readonly_navigation_button_methods = ("inspect",)
""")
            self.assertRegex(str(model_declarations(root)[1]), "duplicate declaration")
            source.write_text(original.replace('("inspect", "navigation", "write")',
                                               '("unknown", "navigation", "write")'))
            self.assertRegex(str(model_declarations(root)[1]), "method is unavailable")

    def test_runtime_projection_and_execution_share_access_without_inferring_purpose(self):
        class Base:
            _name = "test.document"

            def open_related(self):
                return {"type": "ir.actions.act_window", "domain": [("owner_id", "=", 7)]}

            def action_open_scope(self):
                return True

        class Extension(Base):
            _inherit = "test.document"
            _sc_native_button_actions = (("open_related", "navigation", "write"),)
            _sc_read_scoped_button_methods = ("action_open_scope",)

            def check_access_rights(self, operation, raise_exception=False):
                return operation == "read"

        model = Extension()
        row = {"button": {"type": "object", "name": "open_related"}, "target": {"method": "open_related"}}
        contract = {"actionContract": {"actionRuleList": [row]}}
        _protocol["apply_native_action_permission_verdicts"]({"test.document": model}, contract,
                                                             model="test.document")
        self.assertEqual(row["sourceTrace"], [{"source": "model_native_button",
                                               "purpose": "navigation", "accessMode": "write"}])
        self.assertFalse(row["authorizationAllowed"])
        self.assertEqual(_protocol["button_access_mode"](model, "open_related"), "write")
        self.assertEqual(model.open_related()["domain"], [("owner_id", "=", 7)])
        self.assertIsNone(_protocol["model_button_fact"](model, "action_open_scope"))
        self.assertEqual(_protocol["button_access_mode"](model, "action_open_scope"), "read")

        class OtherModel(Extension):
            _name = "test.unrelated"

        self.assertIsNone(_protocol["model_button_fact"](OtherModel(), "open_related"))

        class Conflict(Extension):
            _inherit = "test.document"
            _sc_native_button_actions = (("open_related", "navigation", "read"),)

        with self.assertRaises(_protocol["AccessError"]):
            _protocol["button_access_mode"](Conflict(), "open_related")

    def test_same_model_readonly_extensions_and_cross_model_owner_match_runtime(self):
        fixture = """
class Base:
    _name = "test.base"
    _sc_readonly_navigation_button_methods = ("open_a",)
    _sc_read_scoped_button_methods = ("apply_scope",)
    def open_a(self): pass
    def apply_scope(self): pass

class Extension(Base):
    _inherit = "test.base"
    _sc_readonly_navigation_button_methods = ("open_b",)
    def open_b(self): pass

class Child(Extension):
    _name = "test.child"
    _inherit = "test.base"
    _sc_native_button_actions = (("open_a", "navigation", "write"),)
"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "addons/test_module/models/test_models.py"
            source.parent.mkdir(parents=True)
            source.write_text(fixture)
            facts, errors = model_declarations(root)
            runtime = {}
            exec(fixture, runtime)
            self.assertEqual(errors, [])
            self.assertEqual({identity: fact for identity, (fact, _) in facts.items()}, {
                ("test.base", "open_a"): NativeButtonFact("navigation", "read"),
                ("test.base", "open_b"): NativeButtonFact("navigation", "read"),
                ("test.child", "open_a"): NativeButtonFact("navigation", "write"),
            })
            access = _protocol["button_access_mode"]
            for class_name in ("Extension", "Child"):
                model = runtime[class_name]()
                for method in ("open_a", "open_b", "apply_scope"):
                    with self.subTest(model=model._name, method=method):
                        expected = facts.get((model._name, method))
                        self.assertEqual(_protocol["model_button_fact"](model, method),
                                         expected[0] if expected else None)
                        mode = expected[0].access_mode if expected else (
                            "read" if (model._name, method) == ("test.base", "apply_scope") else "write"
                        )
                        self.assertEqual(access(model, method), mode)
            duplicate = fixture + """
class Duplicate(Extension):
    _inherit = "test.base"
    _sc_readonly_navigation_button_methods = ("open_a",)
"""
            source.write_text(duplicate)
            exec(duplicate, runtime)
            self.assertRegex(str(model_declarations(root)[1]), "test.base.open_a: duplicate declaration")
            with self.assertRaises(_protocol["AccessError"]):
                access(runtime["Duplicate"](), "open_a")

    def test_payment_business_operations_classify_data_without_changing_access_or_delivery(self):
        owners = Path("addons/smart_construction_core/models/support/native_business_operations.py")
        provider = Path("addons/smart_construction_core/services/native_business_action_contract.py")
        namespace = {
            "models": SimpleNamespace(Model=object),
            "model_action_authority": _protocol["model_action_authority"],
            "AccessError": _protocol["AccessError"],
            "SettlementPreview": lambda env: SimpleNamespace(_assert_access=lambda: None),
            "IntroduceSettlementLines": lambda env: SimpleNamespace(_assert_access=lambda: None),
        }
        for path in (owners, provider):
            tree = ast.parse(path.read_text())
            tree.body = [node for node in tree.body if not isinstance(node, (ast.Import, ast.ImportFrom))]
            exec(compile(tree, str(path), "exec"), namespace)

        class Payment(namespace["PaymentRequest"]):
            _name = "payment.request"
            state = "draft"

            def browse(self, record_id):
                return self

            def exists(self):
                return self

            def check_access_rights(self, mode):
                if mode != "read":
                    raise namespace["AccessError"]("denied")

            def check_access_rule(self, mode):
                pass

        payment = Payment()
        facts, errors = model_declarations()
        self.assertEqual(errors, [])
        expectations = {
            "action_search_settlement_sources": ("query", "read", "settlement_search", "query"),
            "action_preview_settlement_source": ("preview", "read", "settlement_preview", "settlement_id"),
            "action_introduce_settlement_lines": ("document_helper", "write", "settlement_introduce", "selection"),
        }
        rows = namespace["native_business_action_rows"]({"payment.request": payment}, "payment.request", 5)
        self.assertEqual(len(rows), len(expectations))
        for row in rows:
            method = row["method"]
            purpose, mode, key, parameter = expectations[method]
            fact = NativeButtonFact(purpose, mode, result="business_data", surface="business_operation")
            self.assertEqual(facts["payment.request", method][0], fact)
            self.assertEqual(_protocol["model_button_fact"](payment, method), fact)
            self.assertEqual(_protocol["button_access_mode"](payment, method), mode)
            self.assertEqual((row["key"], row["required_params"], row["allowed"]), (key, [parameter], mode == "read"))
            self.assertEqual((row["kind"], row["intent"]), ("object", "execute_button"))

    def test_workflow_conflicts_are_detected_without_xml_occurrences(self):
        conflict = ("project.project", "action_open_project_budgets")
        business = ("payment.request", "action_preview_settlement_source")
        with patch("native_view_workflow_action_coverage_guard.native_object_buttons", return_value={}), patch(
            "native_view_workflow_action_coverage_guard.declared_methods", return_value={conflict, business}
        ):
            self.assertEqual(audit(), ([], [
                "no native object button was found on an adopted model",
                "payment.request.action_preview_settlement_source: workflow and model declarations conflict",
                "project.project.action_open_project_budgets: workflow and model declarations conflict",
            ]))

    def test_helper_built_profiles_are_scanned_too(self) -> None:
        # Regression for the coverage hole that hid seven buttons: a regex over
        # the source text only sees inline literals, so every model adopted
        # through a **_helper(...) call was silently left unscanned.
        models = adopted_models()
        for helper_built in (
            "sc.fund.account.operation",
            "sc.equipment.plan",
            "sc.quality.issue",
            "sc.material.settlement",
        ):
            self.assertIn(helper_built, models, "helper-built profile is missing from the scan")

if __name__ == "__main__":
    unittest.main()
