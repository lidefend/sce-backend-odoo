"""Retired public operations execute through fresh native action contracts."""
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_core.core.extension_loader import handlers_for_env
from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from .business_case import native_contract_scene_key


@tagged("post_install", "-at_install", "native_business_execution")
class TestNativeBusinessExecution(TransactionCase):
    def _payment(self):
        project = self.env["project.project"].create({"name": "Native payment project"})
        partner = self.env["res.partner"].create({"name": "Native payment partner"})
        return self.env["payment.request"].create({"name": "NATIVE-TEST", "type": "pay",
            "project_id": project.id, "partner_id": partner.id, "amount": 100})

    def _boq_line(self):
        project = self.env["project.project"].create({"name": "Native BOQ project"})
        version = self.env["project.boq.version"].create({"name": "Native BOQ", "code": "NATIVE-V1",
            "project_id": project.id, "source_type": "contract"})
        return self.env["project.boq.line"].create({"project_id": project.id, "version_id": version.id,
            "code": "010101001001", "name": "Native line", "quantity": 2, "price": 10,
            "line_type": "item", "uom_id": self.env.ref("uom.product_uom_unit").id})

    def _execute(
        self,
        record,
        method,
        params,
        *,
        forge=False,
        published=True,
        include_menu=True,
    ):
        action_xmlid, menu_xmlid = (
            ("action_payment_request_user_payment_apply", "menu_sc_user_payment_apply")
            if record._name == "payment.request" else ("action_project_boq_line", "menu_sc_project_boq_root")
        )
        action = self.env.ref("smart_construction_core." + action_xmlid)
        menu = self.env.ref("smart_construction_core." + menu_xmlid)
        scene_key = native_contract_scene_key(
            action, menu if include_menu else None
        )
        payload = {"params": {"model": record._name, "op": "model", "view_type": "form",
            "record_id": record.id, "action_id": action.id,
            "scene_key": scene_key,
            "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"], "render_profile": "edit"}}
        if include_menu:
            payload["params"]["menu_id"] = menu.id
        result = UiContractV2Handler(self.env, payload=payload).handle(payload)
        result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(result.get("ok", True), result)
        rules = result["data"]["actionContract"]["actionRuleList"]
        matches = [r for r in rules if r.get("button", {}).get("name") == method]
        self.assertEqual(len(matches), 1, (method, rules))
        rule = matches[0]
        button = {"name": method, "type": "object", "action_id": rule["actionId"],
                  "backend_identity": "forged" if forge else rule["backendIdentity"],
                  "source_widget_id": rule["sourceWidgetId"]}
        # This suite proves native mutations, not product-release publication.
        # Supply only the exact entry under test; the real target gate consumes
        # it, and the negative case below proves unpublished entries still deny.
        authority = {"primary_actions": ([{"menu_id": menu.id, "action_id": action.id}]
                                          if published else [])}
        with patch("odoo.addons.smart_core.delivery.runtime_route_authority.build_runtime_route_authority",
                   return_value=authority):
            meta = {
                "action_id": action.id,
                "scene_key": scene_key,
            }
            if include_menu:
                meta["menu_id"] = menu.id
            return ExecuteButtonHandler(self.env, payload={"intent": "execute_button",
            "params": {"model": record._name, "res_id": record.id, "button": button, "action_params": params},
            "meta": meta}).run()

    def test_all_twelve_public_intents_are_absent(self):
        registry = handlers_for_env(self.env)
        self.assertFalse([name for name in registry if name.startswith("payment.request.")])
        self.assertNotIn("project.boq.line.patch", registry)

    def test_action_only_payment_source_search_uses_its_own_contract_identity(self):
        result = self._execute(
            self._payment(),
            "action_search_settlement_sources",
            {"query": {}},
            include_menu=False,
        )
        self.assertTrue(result["ok"], result)
        self.assertIsInstance(result["data"]["result"]["raw_action"]["settlements"], list)

    def test_unpublished_native_entry_is_rejected_without_mutation(self):
        line = self._boq_line()
        result = self._execute(line, "action_patch_quantity", {"patch": {
            "expected_quantity": 2, "new_quantity": 3, "idempotency_key": "unpublished-boq"}},
            published=False)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"]["reason_code"], "PERMISSION_DENIED", result)
        self.assertEqual(line.quantity, 2)

    def test_forged_contract_identity_is_rejected(self):
        result = self._execute(self._payment(), "action_search_settlement_sources", {"query": {}}, forge=True)
        self.assertFalse(result["ok"], result)

    def test_settlement_preview_and_introduction_preserve_amounts(self):
        self.env.user.write({"groups_id": [(4, self.env.ref(
            "smart_construction_core.group_sc_cap_finance_manager").id)]})
        payment = self._payment()
        contract = self.env["construction.contract"].create({"subject": "Native settlement contract",
            "type": "in", "project_id": payment.project_id.id, "partner_id": payment.partner_id.id})
        payment.contract_id = contract
        settlement = self.env["sc.settlement.order"].create({"title": "Native settlement",
            "project_id": payment.project_id.id, "partner_id": payment.partner_id.id,
            "contract_id": contract.id, "settlement_type": "out",
            "line_ids": [(0, 0, {"name": "Native detail", "qty": 1, "price_unit": 100})]})
        preview = self._execute(payment, "action_preview_settlement_source", {"settlement_id": settlement.id})
        self.assertTrue(preview["ok"], preview)
        self.assertEqual(preview["data"]["result"]["raw_action"]["lines"][0]["remaining"], 100)
        result = self._execute(payment, "action_introduce_settlement_lines", {"selection": {
            "settlement_id": settlement.id, "settlement_line_ids": settlement.line_ids.ids,
            "apply_mode": "ratio", "ratio": 50,
        }})
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(payment.outflow_line_ids), 1)
        self.assertEqual(payment.outflow_line_ids.current_pay_amount, 50)
        self.assertEqual(payment.outflow_line_ids.settlement_line_id, settlement.line_ids)

    def test_undeclared_parameters_are_rejected(self):
        result = self._execute(self._payment(), "action_search_settlement_sources", {"query": {}, "sudo": True})
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"]["reason_code"], "MISSING_PARAMS", result)

    def test_boq_native_execution_recalculates_and_replays(self):
        line = self._boq_line()
        patch = {"expected_quantity": 2, "new_quantity": 3, "idempotency_key": "native-boq-replay"}
        result = self._execute(line, "action_patch_quantity", {"patch": patch})
        self.assertTrue(result["ok"], result)
        self.assertEqual(line.quantity, 3)
        self.assertEqual(line.amount, 30)
        replay = self._execute(line, "action_patch_quantity", {"patch": patch})
        self.assertTrue(replay["ok"], replay)
        self.assertTrue(replay["data"]["result"]["raw_action"].get("idempotent_replay"), replay)
        self.assertEqual(line.quantity, 3)

    def test_boq_stale_baseline_is_rejected_without_mutation(self):
        line = self._boq_line()
        result = self._execute(line, "action_patch_quantity", {"patch": {
            "expected_quantity": 1, "new_quantity": 3, "idempotency_key": "native-boq-stale"}})
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["error"]["reason_code"], "BASELINE_MISMATCH", result)
        self.assertEqual(line.quantity, 2)


@tagged("post_install", "-at_install", "native_business_execution")
class TestProjectTransitionAuthority(TransactionCase):
    """Project transition callbacks cannot run before native actor admission."""

    def setUp(self):
        super().setUp()
        groups = self.env.ref("base.group_user") | self.env["res.groups"].browse([
            self.env.ref(group_xmlid).id
            for group_xmlid in (
                "smart_construction_core.group_sc_cap_project_user",
            )
        ])
        self.actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Project transition actor",
            "login": "project.transition.actor",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, groups.ids)],
        })
        self.actor_env = self.env(user=self.actor.id, su=False)
        self.project = self.env["project.project"].create({
            "name": "Transition authority",
            "company_id": self.env.company.id,
            "user_id": self.actor.id,
            "privacy_visibility": "employees",
        })
        self.env.flush_all()
        self.actor.invalidate_recordset(["company_id", "company_ids"])
        self.env["sc.project.member.assignment"].create({
            "project_id": self.project.id,
            "user_id": self.actor.id,
        })
        self.project.message_subscribe(partner_ids=[self.actor.partner_id.id])
        self.env.flush_all()
        self.assertTrue(
            self.actor.has_group(
                "smart_construction_core.group_sc_cap_project_user"
            )
        )
        self.project.with_user(self.actor).check_access_rights("write")
        self.project.with_user(self.actor).check_access_rule("write")

    def _advance(self, runner, aligned=True):
        from types import SimpleNamespace
        from odoo.addons.smart_construction_core.services.project_execution_transition_service import ProjectExecutionTransitionService
        return ProjectExecutionTransitionService.apply_transition_atomically(
            env=self.actor_env, project=self.project.sudo(), from_state="ready", to_state="in_progress",
            consistency_guard=SimpleNamespace(validate_state_alignment=lambda project: (aligned, "ALIGNMENT_DENIED", {})),
            transition_runner=runner,
        )

    def test_native_acl_denies_before_callback_even_with_sudo_input(self):
        from odoo.exceptions import AccessError
        from unittest.mock import Mock
        self.env["ir.model.access"].search([
            ("model_id.model", "=", "project.project"), ("perm_write", "=", True),
        ]).write({"perm_write": False})
        runner = Mock()
        with self.assertRaises(AccessError):
            self._advance(runner)
        runner.assert_not_called()
        self.assertEqual(self.project.sc_execution_state, "ready")

    def test_record_rule_denies_before_callback_even_with_sudo_input(self):
        from odoo.exceptions import AccessError
        from unittest.mock import Mock
        self.env["ir.rule"].create({"name": "Deny transition test subject",
            "model_id": self.env["ir.model"]._get_id("project.project"),
            "domain_force": "[('id', '!=', %s)]" % self.project.id, "perm_write": True})
        runner = Mock()
        with self.assertRaises(AccessError):
            self._advance(runner)
        runner.assert_not_called()
        self.assertEqual(self.project.sc_execution_state, "ready")

    def test_allowed_transition_and_callback_use_actor_environment(self):
        def runner(*, project, **kwargs):
            self.assertEqual(project.env.uid, self.actor.id)
            self.assertFalse(project.env.su)
            return True, "TRANSITION_ALLOWED", {"count": 1}
        reason, telemetry = self._advance(runner)
        self.assertEqual(reason, "TRANSITION_ALLOWED")
        self.assertEqual(telemetry, {"count": 1})
        self.assertEqual(self.project.sc_execution_state, "in_progress")

    def test_failed_alignment_rolls_back_callback_and_project_state(self):
        from odoo.addons.smart_construction_core.services.project_execution_transition_service import ExecutionAdvanceAtomicRollback
        def runner(*, project, **kwargs):
            project.write({"name": "Must roll back"})
            return True, "TRANSITION_ALLOWED", {}
        with self.assertRaises(ExecutionAdvanceAtomicRollback):
            self._advance(runner, aligned=False)
        self.assertEqual(self.project.name, "Transition authority")
        self.assertEqual(self.project.sc_execution_state, "ready")

    def test_followup_activity_cannot_restore_sudo_after_actor_denial(self):
        from odoo.exceptions import AccessError
        from odoo.addons.smart_construction_core.services.project_execution_consistency_guard import ProjectExecutionConsistencyGuard
        self.env["ir.model.access"].search([
            ("model_id.model", "=", "project.project"), ("perm_write", "=", True),
        ]).write({"perm_write": False})
        before = self.env["mail.activity"].search_count([
            ("res_model", "=", "project.project"), ("res_id", "=", self.project.id)])
        with self.assertRaises(AccessError):
            ProjectExecutionConsistencyGuard(self.actor_env).reconcile_followup_activity(self.project.sudo())
        self.assertEqual(self.env["mail.activity"].search_count([
            ("res_model", "=", "project.project"), ("res_id", "=", self.project.id)]), before)
