# -*- coding: utf-8 -*-

from lxml import etree

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.smart_core.core.contract_runtime.native_widget_contract import (
    project_native_field_widget_contract,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler


@tagged("post_install", "-at_install", "sc_gate", "project_task_form_contract")
class TestProjectTaskFormContract(TransactionCase):
    def _form_contract(self):
        result = UiContractV2Handler(
            self.env,
            su_env=self.env["ir.model"].sudo().env,
        ).handle({
            "op": "model",
            "model": "project.task",
            "view_type": "form",
            "render_profile": "edit",
            "delivery_profile": "full",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": [
                "container_tree.v2",
                "data_source.v2",
                "action_rule.v2",
                "relation_entry.v2",
                "status_contract.v2",
                "form_layout.children_owner.v1",
                "form.feedback.message.v1",
                "form.feedback.draft.v1",
                "form.navigation.anchor.v1",
                "form.display.ribbon.v1",
                "view.tree.v1",
                "view.kanban.v1",
                "view.form.v1",
                "view.pivot.v1",
                "view.graph.v1",
                "view.calendar.v1",
                "view.gantt.v1",
                "view.activity.v1",
                "view.dashboard.v1",
                "page_block_data.v1",
            ],
        })
        return result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result

    def test_effective_form_declares_native_stage_and_properties_facts(self):
        model = self.env["project.task"]
        view = model.get_view(view_type="form")
        root = etree.fromstring(view["arch"])

        stage_fields = root.xpath('//field[@widget="statusbar"]')
        personal_stage = next(
            node for node in stage_fields
            if node.get("name") == "personal_stage_type_id"
        )
        stage = model._fields[personal_stage.get("name")]
        self.assertEqual(stage.type, "many2one")
        self.assertEqual(stage.comodel_name, "project.task.type")

        properties = root.xpath('//field[@name="task_properties"]')
        self.assertTrue(properties)
        self.assertEqual(model._fields["task_properties"].type, "properties")

    def test_generic_status_and_properties_projection(self):
        stage = project_native_field_widget_contract(
            field_type="many2one",
            native_widget_type="statusbar",
            legacy_descriptor={"type": "many2one"},
        )
        self.assertEqual(stage["semanticType"], "status")

        properties = project_native_field_widget_contract(
            field_type="properties",
            fallback_widget_type="input",
            legacy_descriptor={"type": "properties", "widget": "input"},
        )
        self.assertEqual(properties["widgetType"], "display")
        self.assertEqual(properties["semanticType"], "readable_value")

    def test_project_task_form_contract_returns_ok(self):
        result = self._form_contract()

        self.assertTrue(result.get("ok", True), result.get("error"))
        data = result.get("data") or {}
        self.assertEqual((data.get("pageInfo") or {}).get("model"), "project.task")
        self.assertEqual((data.get("pageInfo") or {}).get("viewType"), "form")
        self.assertTrue((data.get("layoutContract") or {}).get("containerTree"))
