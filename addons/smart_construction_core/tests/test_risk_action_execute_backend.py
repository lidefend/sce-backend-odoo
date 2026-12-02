# -*- coding: utf-8 -*-

from odoo.tests.common import TransactionCase, tagged, new_test_user
from odoo.exceptions import AccessError

from odoo.addons.smart_construction_core.handlers.risk_action_execute import RiskActionExecuteHandler
from odoo.addons.smart_core.handlers.reason_codes import REASON_MISSING_PARAMS, REASON_OK


@tagged("sc_smoke", "risk_action_execute_backend")
class TestRiskActionExecuteBackend(TransactionCase):
    def _create_project(self):
        return self.env["project.project"].create({"name": "Risk Exec Project"})

    def test_risk_action_execute_create_and_claim(self):
        project = self._create_project()
        handler = RiskActionExecuteHandler(self.env, payload={})
        result = handler.handle(
            {
                "action": "claim",
                "project_id": project.id,
                "name": "关键路径阻塞",
                "risk_level": "high",
                "note": "需要立即协调",
            }
        )
        self.assertTrue(result.get("ok"))
        data = result.get("data") or {}
        self.assertEqual(data.get("reason_code"), REASON_OK)
        risk_action = data.get("risk_action") or {}
        self.assertEqual(risk_action.get("state"), "claimed")
        self.assertEqual(int(risk_action.get("project_id") or 0), project.id)

    def test_risk_action_execute_missing_params(self):
        handler = RiskActionExecuteHandler(self.env, payload={})
        result = handler.handle({"action": "claim"})
        self.assertFalse(result.get("ok"))
        self.assertEqual(int(result.get("code") or 0), 400)
        error = result.get("error") or {}
        self.assertEqual(error.get("reason_code"), REASON_MISSING_PARAMS)

    def test_risk_action_execute_escalate_and_close(self):
        project = self._create_project()
        action = self.env["project.risk.action"].create(
            {
                "name": "回款超期",
                "project_id": project.id,
                "state": "open",
                "risk_level": "medium",
            }
        )
        handler = RiskActionExecuteHandler(self.env, payload={})
        escalate = handler.handle({"action": "escalate", "risk_action_id": action.id, "note": "升级财务关注"})
        self.assertTrue(escalate.get("ok"))
        action.invalidate_recordset(["state", "note"])
        self.assertEqual(action.state, "escalated")

        close = handler.handle({"action": "close", "risk_action_id": action.id, "note": "已处置"})
        self.assertTrue(close.get("ok"))
        action.invalidate_recordset(["state", "note"])
        self.assertEqual(action.state, "closed")

    def test_read_only_actor_cannot_mutate_through_handler(self):
        actor = new_test_user(
            self.env, login="risk_readonly_actor",
            groups="base.group_user,smart_core.group_smart_core_data_operator,smart_construction_core.group_sc_cap_project_read",
        )
        project = self.env["project.project"].create({"name": "Reader risk", "user_id": actor.id})
        risk = self.env["project.risk.action"].create({"name": "Protected risk", "project_id": project.id})
        actor_env = self.env(user=actor)
        self.assertFalse(actor_env["project.risk.action"].check_access_rights("write", raise_exception=False))
        with self.assertRaises(AccessError):
            RiskActionExecuteHandler(actor_env, payload={}).run({
                "intent": "risk.action.execute",
                "params": {"action": "claim", "risk_action_id": risk.id},
            })
        self.assertEqual(risk.state, "open")
        self.assertFalse(risk.owner_id)

    def test_writer_cannot_mutate_another_projects_risk(self):
        actor = new_test_user(
            self.env, login="risk_scoped_writer",
            groups="base.group_user,smart_core.group_smart_core_data_operator,smart_construction_core.group_sc_cap_project_user",
        )
        own_project = self.env["project.project"].create({"name": "Own risk scope", "user_id": actor.id})
        other_project = self._create_project()
        own = self.env["project.risk.action"].create({"name": "Own risk", "project_id": own_project.id})
        other = self.env["project.risk.action"].create({"name": "Other risk", "project_id": other_project.id})
        actor_env = self.env(user=actor)
        result = RiskActionExecuteHandler(actor_env, payload={}).run({
            "intent": "risk.action.execute", "params": {"action": "claim", "risk_action_id": own.id},
        })
        self.assertTrue(result.get("ok"), result)
        self.assertEqual(own.owner_id, actor)
        with self.assertRaises(AccessError):
            RiskActionExecuteHandler(actor_env, payload={}).run({
                "intent": "risk.action.execute", "params": {"action": "claim", "risk_action_id": other.id},
            })
        self.assertEqual(other.state, "open")
