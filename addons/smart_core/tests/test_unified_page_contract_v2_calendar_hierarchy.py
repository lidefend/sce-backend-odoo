# -*- coding: utf-8 -*-
from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


CORE_DIR = Path(__file__).resolve().parents[1] / "core"
sys.path.insert(0, str(CORE_DIR.parent))
from core.contract_runtime import semantic_resolver  # noqa: E402,F401


def _load_assembler():
    sys.modules.setdefault("odoo", types.ModuleType("odoo"))
    sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
    smart_core_pkg = sys.modules.setdefault(
        "odoo.addons.smart_core",
        types.ModuleType("odoo.addons.smart_core"),
    )
    smart_core_pkg.__path__ = [str(CORE_DIR.parent)]
    core_pkg = sys.modules.setdefault(
        "odoo.addons.smart_core.core",
        types.ModuleType("odoo.addons.smart_core.core"),
    )
    core_pkg.__path__ = [str(CORE_DIR)]
    contract_runtime_pkg = sys.modules.setdefault(
        "odoo.addons.smart_core.core.contract_runtime",
        types.ModuleType("odoo.addons.smart_core.core.contract_runtime"),
    )
    contract_runtime_pkg.__path__ = [str(CORE_DIR / "contract_runtime")]
    for module_name in (
        "odoo.addons.smart_core.core.source_authority",
        "odoo.addons.smart_core.core.unified_page_contract_v2_assembler",
    ):
        sys.modules.pop(module_name, None)
    source_spec = importlib.util.spec_from_file_location(
        "odoo.addons.smart_core.core.source_authority",
        CORE_DIR / "source_authority.py",
    )
    source_module = importlib.util.module_from_spec(source_spec)
    assert source_spec and source_spec.loader
    sys.modules["odoo.addons.smart_core.core.source_authority"] = source_module
    source_spec.loader.exec_module(source_module)
    spec = importlib.util.spec_from_file_location(
        "odoo.addons.smart_core.core.unified_page_contract_v2_assembler",
        CORE_DIR / "unified_page_contract_v2_assembler.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules["odoo.addons.smart_core.core.unified_page_contract_v2_assembler"] = module
    spec.loader.exec_module(module)
    return module


def _calendar_projection():
    return {
        "date_slots": {"start": "date_start", "stop": "date_stop"},
        "color_slots": {"color": "user_id"},
        "fields": [
            {"name": "name"},
            {"name": "date_start"},
            {"name": "date_stop"},
            {"name": "user_id"},
            {"name": "task_properties"},
        ],
        "native_attrs": {
            "date_start": "date_start",
            "date_stop": "date_stop",
            "color": "user_id",
            "default_scale": "month",
            "event_open_popup": True,
        },
    }


def _hierarchy_projection():
    return {
        "parent_field": "parent_id",
        "child_field": "child_ids",
        "label_field": "name",
        "order": "name asc",
        "fields": [
            {
                "name": "name",
                "label": "Name",
                "field_type": "char",
                "fieldDescriptor": {"type": "char", "label": "Name"},
            },
            {
                "name": "parent_id",
                "label": "Manager",
                "field_type": "many2one",
                "fieldDescriptor": {"type": "many2one", "label": "Manager"},
            },
        ],
        "node_occurrences": [],
        "template_names": ["hierarchy-box"],
        "actions": [],
        "native_attrs": {},
    }


class UnifiedPageContractV2CalendarHierarchyTests(unittest.TestCase):
    def setUp(self):
        self.assembler = _load_assembler()

    def _assemble(self, *, model, view_type, views, fields):
        return self.assembler.assemble_unified_page_contract_v2(
            {
                "model": model,
                "view_type": view_type,
                "fields": fields,
                "views": views,
            },
            source_type="ui.contract",
            client_type="web_pc",
            request_id=f"test.{view_type}.contract",
        )

    def test_kanban_qweb_semantics_project_to_existing_contract_columns(self):
        contract = self._assemble(
            model="project.task",
            view_type="kanban",
            fields={
                "name": {"name": "name", "type": "char", "string": "Name"},
                "amount": {"name": "amount", "type": "monetary", "string": "Amount"},
            },
            views={
                "kanban": {
                    "kanban": {
                        "fields": ["name", "amount"],
                        "template_semantics": {
                            "fieldNames": ["amount", "name"],
                            "displayFieldNames": ["name", "amount"],
                            "execution": {
                                "rawTemplateExecution": False,
                                "contractSemanticExecution": True,
                            },
                        },
                    },
                    "collection_presentation": {"semantic": "card"},
                },
            },
        )

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["columns"][:2], ["name", "amount"])
        self.assertNotIn("qwebSemantics", profile)

    def test_kanban_dependency_fields_are_loaded_without_overriding_display_order(self):
        contract = self._assemble(
            model="project.project",
            view_type="kanban",
            fields={
                "name": {"name": "name", "type": "char", "string": "项目名称"},
                "dashboard_revenue_actual": {
                    "name": "dashboard_revenue_actual",
                    "type": "monetary",
                    "string": "实际收入",
                },
                "progress_entry_count": {
                    "name": "progress_entry_count",
                    "type": "integer",
                    "string": "进度填报数",
                },
            },
            views={
                "kanban": {
                    "kanban": {
                        "fields": [
                            "dashboard_revenue_actual",
                            "name",
                            "progress_entry_count",
                        ],
                        "template_semantics": {
                            "fieldNames": [
                                "name",
                                "dashboard_revenue_actual",
                                "progress_entry_count",
                            ],
                            "displayFieldNames": ["name", "dashboard_revenue_actual"],
                        },
                    },
                    "collection_presentation": {
                        "semantic": "workflow_board",
                        "group_field": "lifecycle_state",
                    },
                },
            },
        )

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["columns"], ["name", "dashboard_revenue_actual"])
        field_widgets = contract["layoutContract"]["containerTree"][0]["widgetList"]
        self.assertEqual(
            [widget["fieldCode"] for widget in field_widgets],
            ["dashboard_revenue_actual", "name", "progress_entry_count"],
        )

    def test_calendar_native_profile_is_published_for_frontend_consumption(self):
        contract = self._assemble(
            model="project.task",
            view_type="calendar",
            fields={
                "name": {"name": "name", "type": "char"},
                "date_start": {"name": "date_start", "type": "datetime"},
                "date_stop": {"name": "date_stop", "type": "datetime"},
                "user_id": {"name": "user_id", "type": "many2one"},
                "task_properties": {
                    "name": "task_properties",
                    "type": "properties",
                },
            },
            views={"calendar": _calendar_projection()},
        )

        profile = contract["layoutContract"]["calendarProfile"]
        self.assertEqual(contract["pageInfo"]["viewType"], "calendar")
        self.assertEqual(profile["dateStart"], "date_start")
        self.assertEqual(profile["dateStop"], "date_stop")
        self.assertEqual(profile["color"], "user_id")
        self.assertEqual(profile["defaultScale"], "month")
        self.assertIs(profile["eventOpenPopup"], True)
        self.assertEqual(
            profile["fieldNames"],
            ["name", "date_start", "date_stop", "user_id", "task_properties"],
        )
        self.assertEqual(
            profile["sourceAuthority"],
            {
                "kind": "native_calendar_view_projection",
                "authorities": [
                    "ir.ui.view",
                    "ir.model.fields",
                    "ir.actions.act_window",
                ],
                "projection_only": True,
                "no_business_fact_authority": True,
                "runtime_carrier": "ui.contract.v2.layoutContract.calendarProfile",
            },
        )
        self.assertEqual(
            contract["dataContract"]["dataSource"]["primary"]["query"],
            "api.data",
        )

    def test_calendar_profile_requires_two_distinct_date_slots(self):
        for projection in (
            {"date_slots": {"start": "", "stop": ""}},
            {"date_slots": {"start": "same_day", "stop": "same_day"}},
        ):
            with self.subTest(projection=projection):
                with self.assertRaisesRegex(
                    ValueError,
                    "native Calendar date_start/date_stop must be distinct",
                ):
                    self._assemble(
                        model="project.task",
                        view_type="calendar",
                        fields={},
                        views={"calendar": projection},
                    )

    def test_calendar_profile_normalizes_native_mode_and_optional_color(self):
        projection = _calendar_projection()
        projection["date_slots"] = {"start": "date_start", "stop": "date_stop"}
        projection["color_slots"] = {}
        projection["native_attrs"] = {
            "date_start": "date_start",
            "date_stop": "date_stop",
            "mode": "week",
        }
        contract = self._assemble(
            model="project.task",
            view_type="calendar",
            fields={
                "name": {"name": "name", "type": "char"},
                "date_start": {"name": "date_start", "type": "datetime"},
                "date_stop": {"name": "date_stop", "type": "datetime"},
                "user_id": {"name": "user_id", "type": "many2one"},
                "task_properties": {"name": "task_properties", "type": "properties"},
            },
            views={"calendar": projection},
        )

        profile = contract["layoutContract"]["calendarProfile"]
        self.assertEqual(profile["defaultScale"], "week")
        self.assertEqual(profile["color"], "")

    def test_hierarchy_native_profile_is_published_as_existing_browser_contract(self):
        contract = self._assemble(
            model="hr.employee",
            view_type="hierarchy",
            fields={
                "name": {"name": "name", "type": "char"},
                "parent_id": {"name": "parent_id", "type": "many2one"},
            },
            views={"hierarchy": _hierarchy_projection()},
        )

        list_profile = contract["layoutContract"]["listProfile"]
        profile = list_profile["hierarchyProfile"]
        presentation = list_profile["collection_presentation"]
        self.assertEqual(contract["pageInfo"]["viewType"], "hierarchy")
        self.assertEqual(profile["parent_field"], "parent_id")
        self.assertEqual(
            profile["sourceAuthority"]["runtime_carrier"],
            "ui.contract.v2.layoutContract.listProfile.hierarchyProfile",
        )
        self.assertEqual(presentation["semantic"], "hierarchy_browser")
        self.assertEqual(presentation["source"], "native_hierarchy_view")
        self.assertIs(presentation["enabled"], True)
        self.assertEqual(
            presentation["config"]["tree"]["levels"],
            [{
                "key": "native",
                "model": "hr.employee",
                "fields": ["id", "name", "parent_id"],
                "label_field": "name",
                "code_field": "",
                "self_parent_field": "parent_id",
                "order": "name asc",
            }],
        )
        self.assertEqual(
            presentation["config"]["list"]["bindings"],
            {"native": {"field": "parent_id", "operator": "="}},
        )
        self.assertEqual(
            contract["dataContract"]["dataSource"]["primary"]["query"],
            "api.data",
        )

    def test_hierarchy_profile_requires_parent_and_owning_label_fields(self):
        with self.assertRaisesRegex(
            ValueError,
            "native Hierarchy parent_field is required",
        ):
            self._assemble(
                model="hr.employee",
                view_type="hierarchy",
                fields={},
                views={"hierarchy": {
                    **_hierarchy_projection(),
                    "parent_field": "",
                }},
            )
        with self.assertRaisesRegex(
            ValueError,
            "native Hierarchy label_field must reference an owning field",
        ):
            self._assemble(
                model="hr.employee",
                view_type="hierarchy",
                fields={},
                views={"hierarchy": {
                    **_hierarchy_projection(),
                    "label_field": "not_rendered",
                }},
            )


if __name__ == "__main__":
    unittest.main()
