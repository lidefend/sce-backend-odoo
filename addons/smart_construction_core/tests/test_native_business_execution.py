"""Retired public operations execute through fresh native action contracts."""
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_core.core.extension_loader import handlers_for_env
from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler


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

    def _execute(self, record, method, params, *, forge=False):
        action_xmlid, menu_xmlid = (
            ("action_payment_request_user_payment_apply", "menu_sc_user_payment_apply")
            if record._name == "payment.request" else ("action_project_boq_line", "menu_sc_project_boq_root")
        )
        action = self.env.ref("smart_construction_core." + action_xmlid)
        menu = self.env.ref("smart_construction_core." + menu_xmlid)
        payload = {"params": {"model": record._name, "op": "model", "view_type": "form",
            "record_id": record.id, "action_id": action.id, "menu_id": menu.id,
            "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"], "render_profile": "edit"}}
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
        return ExecuteButtonHandler(self.env, payload={"intent": "execute_button",
            "params": {"model": record._name, "res_id": record.id, "button": button, "action_params": params},
            "meta": {"action_id": action.id, "menu_id": menu.id}}).run()

    def test_all_twelve_public_intents_are_absent(self):
        registry = handlers_for_env(self.env)
        self.assertFalse([name for name in registry if name.startswith("payment.request.")])
        self.assertNotIn("project.boq.line.patch", registry)

    def test_payment_source_search_uses_real_contract_and_native_executor(self):
        result = self._execute(self._payment(), "action_search_settlement_sources", {"query": {}})
        self.assertTrue(result["ok"], result)
        self.assertIsInstance(result["data"]["result"]["raw_action"]["settlements"], list)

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
