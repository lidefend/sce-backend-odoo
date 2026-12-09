# -*- coding: utf-8 -*-
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from odoo.tests import TransactionCase, tagged

from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

from .business_case import native_contract_scene_key


CLIENT_CAPABILITIES = [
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
    "view.hierarchy.v1",
    "view.activity.v1",
    "view.dashboard.v1",
    "page_block_data.v1",
]


@tagged("post_install", "-at_install", "smart_construction_core", "native_view_frontend_closure")
class TestNativeViewFrontendClosure(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.handler_class = UiContractV2Handler

    def _product_action_modes(self):
        source_path = Path(__file__).resolve().parents[1] / "data" / "product_menu_source.json"
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        actions_by_mode = defaultdict(dict)
        for row in payload["entries"]:
            menu = self.env.ref(row["menu_xmlid"], raise_if_not_found=False)
            self.assertTrue(menu, row["menu_xmlid"])
            action = menu.action
            if not action and row.get("action_xmlid"):
                action = self.env.ref(row["action_xmlid"], raise_if_not_found=False)
            if not action or action._name != "ir.actions.act_window":
                continue
            for mode in (
                token.strip()
                for token in str(action.view_mode or "").split(",")
                if token.strip()
            ):
                actions_by_mode[mode].setdefault(
                    action.id,
                    (action, row["menu_xmlid"]),
                )
        return actions_by_mode

    def _contract(self, *, action, view_type, model):
        result = self.handler_class(
            self.env,
            su_env=self.env["ir.model"].sudo().env,
        ).handle({
            "action_id": action.id,
            "scene_key": native_contract_scene_key(action),
            "model": model or action.res_model,
            "view_type": view_type,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": CLIENT_CAPABILITIES,
        })
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok", True), envelope)
        contract = envelope["data"]
        self.assertEqual(contract["pageInfo"]["contractVersion"], "2.7.0")
        self.assertTrue(contract.get("searchContract"), view_type)
        return contract

    def test_formal_product_action_modes_have_native_contract_consumers(self):
        actions_by_mode = self._product_action_modes()
        supported_modes = {"tree", "form", "kanban", "pivot", "graph", "activity"}
        self.assertTrue(supported_modes.issubset(actions_by_mode), sorted(actions_by_mode))
        self.assertFalse(set(actions_by_mode) - supported_modes, sorted(actions_by_mode))

        for mode in sorted(supported_modes):
            action, _menu_xmlid = next(iter(actions_by_mode[mode].values()))
            with self.subTest(view_type=mode, action=action.get_external_id().get(action.id, "")):
                contract = self._contract(
                    action=action,
                    view_type=mode,
                    model=action.res_model,
                )
                expected_page_type = "list" if mode == "tree" else mode
                expected_layout_type = "table" if mode == "tree" else mode
                self.assertEqual(contract["pageInfo"]["viewType"], expected_page_type)
                self.assertEqual(contract["pageInfo"]["layoutType"], expected_layout_type)
                if mode != "form":
                    view_set = contract["nativeActionContract"]["viewSet"]
                    self.assertEqual(view_set["activeViewType"], mode)
                    ordered = {row["viewType"]: row for row in view_set["orderedViews"]}
                    self.assertEqual(ordered[mode]["rendererStatus"], "ready")
                if mode in {"pivot", "graph", "activity"}:
                    self.assertTrue(
                        contract["layoutContract"].get(f"{mode}Profile"),
                        mode,
                    )
                if mode in {"activity"}:
                    row_actions = [
                        row for row in contract["actionContract"]["actionRuleList"]
                        if row.get("sourceWidgetId") == "page.row"
                        and row.get("intent") == "open"
                    ]
                    self.assertTrue(row_actions, mode)

    def test_calendar_action_publishes_native_profile(self):
        action = self.env.ref("project.action_view_all_task")
        contract = self._contract(
            action=action,
            view_type="calendar",
            model="project.task",
        )
        profile = contract["layoutContract"].get("calendarProfile")
        self.assertTrue(profile, "calendarProfile")
        self.assertTrue(profile["dateStart"])
        self.assertTrue(profile["dateStop"])
        self.assertNotEqual(profile["dateStart"], profile["dateStop"])
        self.assertIn("task_properties", profile["fieldNames"])
        self.assertEqual(
            profile["sourceAuthority"]["runtime_carrier"],
            "ui.contract.v2.layoutContract.calendarProfile",
        )
        self.assertEqual(
            contract["nativeActionContract"]["viewSet"]["activeViewType"],
            "calendar",
        )
        row_actions = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row"
            and row.get("intent") == "open"
        ]
        self.assertTrue(row_actions)
        self.assertTrue((row_actions[0].get("target") or {}).get("record_entry"))

    def test_hierarchy_action_publishes_existing_browser_contract(self):
        action = self.env.ref("hr.hr_department_tree_action")
        parsed = self.env["app.view.parser"].parse_odoo_view("hr.department", "hierarchy")
        self.assertTrue(parsed.get("hierarchy"), parsed)
        self.assertEqual(parsed["hierarchy"].get("parent_field"), "parent_id")
        projection_env = self.env["app.view.config"].with_context(
            contract_projection_readonly=True,
        )
        hierarchy_view_data = projection_env._safe_get_view_data(
            "hr.department",
            "hierarchy",
        )
        parsed_from_config_view = self.env["app.view.parser"].parse_odoo_view(
            "hr.department",
            "hierarchy",
            view_data=hierarchy_view_data,
        )
        self.assertTrue(parsed_from_config_view.get("hierarchy"))
        self.assertTrue(
            projection_env._parsed_ok("hierarchy", parsed_from_config_view),
        )
        view_config = projection_env._generate_from_fields_view_get(
            "hr.department",
            "hierarchy",
            view_data=hierarchy_view_data,
        )
        self.assertIn("hierarchy", view_config.arch_parsed or {})
        self.assertIn("hierarchy", view_config.build_final_contract())
        contract = self._contract(
            action=action,
            view_type="hierarchy",
            model="hr.department",
        )
        list_profile = contract["layoutContract"].get("listProfile") or {}
        native_profile = list_profile.get("hierarchyProfile")
        presentation = list_profile.get("collection_presentation") or {}
        self.assertTrue(native_profile, "hierarchyProfile")
        self.assertEqual(native_profile["parent_field"], "parent_id")
        self.assertEqual(
            native_profile["sourceAuthority"]["runtime_carrier"],
            "ui.contract.v2.layoutContract.listProfile.hierarchyProfile",
        )
        self.assertEqual(presentation.get("semantic"), "hierarchy_browser")
        self.assertIs(presentation.get("enabled"), True)
        self.assertTrue((presentation.get("config") or {}).get("tree"))
        self.assertTrue((presentation.get("config") or {}).get("list"))
        self.assertEqual(
            contract["nativeActionContract"]["viewSet"]["activeViewType"],
            "hierarchy",
        )
        row_actions = [
            row for row in contract["actionContract"]["actionRuleList"]
            if row.get("sourceWidgetId") == "page.row"
            and row.get("intent") == "open"
        ]
        self.assertTrue(row_actions)
        self.assertTrue((row_actions[0].get("target") or {}).get("record_entry"))

    def test_p1_hierarchy_tree_keeps_the_existing_browser_semantic(self):
        action = self.env.ref("smart_construction_core.action_exec_structure_wbs")
        contract = self._contract(
            action=action,
            view_type="tree",
            model="construction.work.breakdown",
        )
        presentation = (
            (contract["layoutContract"].get("listProfile") or {})
            .get("collection_presentation")
            or {}
        )
        self.assertEqual(presentation.get("semantic"), "hierarchy_browser")
        self.assertIs(presentation.get("enabled"), True)
        self.assertTrue((presentation.get("config") or {}).get("tree"))
        self.assertTrue((presentation.get("config") or {}).get("list"))


if __name__ == "__main__":
    raise SystemExit("This integration test must run through the governed Odoo test entrypoint.")
