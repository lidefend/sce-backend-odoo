# -*- coding: utf-8 -*-
"""P0 bridge tests: parsed native widget -> platform contract meaning."""

from __future__ import annotations

from copy import deepcopy
import sys
import unittest
from pathlib import Path

ADDON_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ADDON_ROOT))

from core.contract_runtime.native_widget_contract import (  # noqa: E402
    project_native_embedded_widget_contract,
    project_native_field_widget_contract,
)
from core.unified_page_contract_v2_assembler import (  # noqa: E402
    _field_status,
    _field_widget,
    _view_column_schema_by_name,
    _strict_field_descriptor,
    hydrate_final_layout_modifier_status,
    _assert_no_frontend_implementation_identity,
    _upgrade_contract_v2_field_descriptors,
    assemble_unified_page_patch_v2,
)
from utils.native_field_descriptor import project_native_field_descriptor  # noqa: E402


class NativeWidgetContractBridgeTest(unittest.TestCase):
    def test_native_temporal_descriptor_keeps_declared_authority(self) -> None:
        for field_type, expected in (
            ("date", {"kind": "date", "timezoneAuthority": "not_applicable"}),
            ("datetime", {"kind": "datetime", "timezoneAuthority": "user"}),
        ):
            with self.subTest(field_type=field_type):
                descriptor = project_native_field_descriptor(
                    "declared_date",
                    {"type": field_type, "string": "Date"},
                )
                self.assertEqual(descriptor["type"], field_type)
                self.assertEqual(descriptor["temporal"], expected)

    def test_daterange_preserves_native_expression_and_projects_date_semantics(self) -> None:
        projection = project_native_field_widget_contract(
            field_type="date",
            native_widget_type="daterange",
            fallback_widget_type="display",
            legacy_descriptor={"type": "date"},
        )
        self.assertEqual(projection["widgetType"], "daterange")
        self.assertEqual(projection["nativeWidgetType"], "daterange")
        self.assertEqual(projection["canonicalWidgetType"], "date")
        self.assertEqual(projection["semanticType"], "date")
        self.assertNotIn("componentKey", projection)

    def test_fixed_field_semantics_cannot_be_downgraded_by_native_display(self) -> None:
        for field_type, semantic in (
            ("date", "date"),
            ("datetime", "datetime"),
            ("monetary", "money"),
            ("boolean", "boolean"),
        ):
            with self.subTest(field_type=field_type):
                projection = project_native_field_widget_contract(
                    field_type=field_type,
                    native_widget_type="display",
                    legacy_descriptor={"type": field_type},
                )
                self.assertEqual(projection["widgetType"], "display")
                self.assertEqual(projection["semanticType"], semantic)
                self.assertNotIn("componentKey", projection)

    def test_explicit_native_widget_rules_keep_their_declared_meaning(self) -> None:
        status = project_native_field_widget_contract(
            field_type="selection",
            native_widget_type="statusbar",
            legacy_descriptor={"type": "selection"},
        )
        self.assertEqual(status["semanticType"], "status")
        self.assertEqual(status["semanticType"], "status")
        self.assertNotIn("componentKey", status)

        stage_status = project_native_field_widget_contract(
            field_type="many2one",
            native_widget_type="statusbar",
            legacy_descriptor={"type": "many2one"},
        )
        self.assertEqual(stage_status["semanticType"], "status")
        self.assertNotIn("componentKey", stage_status)

        relation = project_native_field_widget_contract(
            field_type="many2one",
            legacy_descriptor={"type": "many2one"},
        )
        self.assertEqual(relation["semanticType"], "relation")

        properties = project_native_field_widget_contract(
            field_type="properties",
            fallback_widget_type="input",
            legacy_descriptor={"type": "properties", "widget": "input"},
        )
        self.assertEqual(properties["widgetType"], "display")
        self.assertEqual(properties["semanticType"], "readable_value")

        activity = project_native_field_widget_contract(
            field_type="one2many",
            native_widget_type="list_activity",
            legacy_descriptor={"type": "one2many"},
        )
        self.assertEqual(activity["semanticType"], "activity_collection")
        self.assertEqual(activity["semanticType"], "activity_collection")
        self.assertNotIn("componentKey", activity)

    def test_list_column_preserves_matching_native_occurrence_authority(self) -> None:
        schema = {"name": "files", "type": "many2many", "widget": "many2many_binary", "relation": "ir.attachment"}
        native = {"name": "files", "widget": "many2many_binary", "widget_source": "native_explicit"}
        tree = {"columns_schema": [schema], "column_occurrences": [native]}
        ui = {"views": {"tree": tree}}
        rendered = _field_widget(_view_column_schema_by_name(ui, "tree")["files"], layout_type="table")
        self.assertEqual(rendered["componentConfig"]["widgetProvenance"]["widgetSource"], "native_explicit")
        for columns in ([native, dict(native)], [{**native, "widget": "many2many_tags"}]):
            with self.subTest(columns=columns):
                tree["column_occurrences"] = columns
                projected = _view_column_schema_by_name(ui, "tree")["files"]
                self.assertNotIn("widget_source", projected)

    def test_native_color_picker_projects_the_integral_field_without_coercion(self) -> None:
        projection = project_native_field_widget_contract(
            field_type="integer",
            native_widget_type="color_picker",
            legacy_descriptor={"type": "integer"},
        )
        self.assertEqual(projection["widgetType"], "color_picker")
        self.assertEqual(projection["semanticType"], "number")
        rendered = _field_widget(
            {"name": "color", "type": "integer", "widget": "color_picker", "widget_source": "native_explicit"},
            layout_type="form",
        )
        self.assertEqual(rendered["componentConfig"]["widgetProvenance"]["resolutionStatus"], "ready")

    def test_readonly_many2many_color_tree_requires_read_and_exact_native_columns(self) -> None:
        columns = [
            {"name": "display_name", "widget_source": "model_metadata_derived", "attributes": {"string": "名称"}},
            {"name": "color", "widget_source": "native_explicit", "widget": "color_picker",
             "field_type": "integer", "native_locator": "/form[1]/field[1]/tree[1]/field[2]",
             "attributes": {"string": "颜色"}},
        ]
        entry = {"can_read": True}
        subview = {"policies": {"inline_edit": False}, "tree": {"column_occurrences": columns}}
        field = {"fieldCode": "tags", "label": "分类", "componentConfig": {"fieldType": "many2many"},
                 "fieldDescriptor": {"relationEntry": entry, "subview": subview}}
        valid = _strict_field_descriptor(field)["subview"]["readonlyColorTree"]
        self.assertEqual(valid["colorField"], "color")
        self.assertEqual(valid["colorLocator"], columns[1]["native_locator"])
        self.assertEqual(valid["nameLabel"], "名称")
        for owner, key, value in (
            (entry, "can_read", False),
            (subview["policies"], "inline_edit", True),
            (subview["tree"], "column_occurrences", columns + [{"name": "sequence"}]),
        ):
            with self.subTest(key=key):
                original = owner[key]
                owner[key] = value
                self.assertNotIn("readonlyColorTree", _strict_field_descriptor(field)["subview"])
                owner[key] = original

    def test_unknown_editor_keeps_identity_and_cannot_become_an_input(self) -> None:
        descriptor = _strict_field_descriptor({
            "fieldCode": "deadline",
            "componentConfig": {"nativeWidget": "future_editor", "fieldType": "date"},
            "fieldDescriptor": {"type": "date", "readonly": False},
        })
        self.assertEqual(descriptor["widgetType"], "date")
        self.assertEqual(descriptor["semanticType"], "unsupported_native_widget")
        self.assertTrue(descriptor["readonly"])

    def test_native_activity_exception_keeps_readonly_status_and_icon_dependency(self) -> None:
        descriptor = _strict_field_descriptor({
            "fieldCode": "activity_exception_decoration",
            "componentConfig": {"nativeWidget": "activity_exception", "fieldType": "selection"},
            "fieldDescriptor": {"type": "selection", "readonly": False},
        })
        self.assertEqual(descriptor["widgetType"], "activity_exception")
        self.assertEqual(descriptor["semanticType"], "status")
        self.assertTrue(descriptor["readonly"])
        self.assertEqual(descriptor["widgetOptions"]["activityExceptionIconField"], "activity_exception_icon")

    def test_presentation_variant_uses_canonical_control_when_no_rule_matches(self) -> None:
        phone = project_native_field_widget_contract(
            field_type="char",
            native_widget_type="phone",
            legacy_descriptor={"type": "char"},
        )
        self.assertEqual(phone["widgetType"], "phone")
        self.assertEqual(phone["canonicalWidgetType"], "input")
        self.assertEqual(phone["semanticType"], "text")
        self.assertNotIn("componentKey", phone)

    def test_declared_semantic_is_consumed_for_non_fixed_field_types(self) -> None:
        projection = project_native_field_widget_contract(
            field_type="float",
            native_widget_type="number",
            declared_semantic="percentage",
            legacy_descriptor={"type": "float"},
        )
        self.assertEqual(projection["widgetType"], "number")
        self.assertEqual(projection["semanticType"], "percentage")
        self.assertEqual(projection["semanticType"], "percentage")
        self.assertNotIn("componentKey", projection)

    def test_properties_descriptor_is_read_only_display(self) -> None:
        contract = {
            "pageInfo": {"model": "project.task", "contractVersion": "2.7.0"},
            "layoutContract": {
                "containerTree": [{
                    "type": "field",
                    "name": "task_properties",
                    "widgetList": [{
                        "widgetId": "field.task_properties.occ.1",
                        "fieldCode": "task_properties",
                        "label": "权益",
                        "widgetType": "display",
                        "componentConfig": {
                            "fieldType": "properties",
                            "semanticType": "readable_value",
                            "nativeWidget": "",
                        },
                        "fieldDescriptor": {
                            "name": "task_properties",
                            "type": "properties",
                            "string": "权益",
                            "readonly": False,
                        },
                    }],
                }],
            },
        }
        upgraded = _upgrade_contract_v2_field_descriptors(contract)
        descriptor = upgraded["layoutContract"]["containerTree"][0]["widgetList"][0]["fieldDescriptor"]
        self.assertEqual(descriptor["fieldType"], "properties")
        self.assertEqual(descriptor["semanticType"], "readable_value")
        self.assertTrue(descriptor["readonly"])
        self.assertTrue(descriptor["technical"])
        status = _field_status(
            {"name": "task_properties", "type": "properties"},
            "field.task_properties.occ.1",
        )
        self.assertTrue(status["readonly"])
        self.assertEqual(status["auth"], "read")
        nested_status = _field_status(
            {"name": "task_properties", "fieldInfo": {"type": "properties"}},
            "field.task_properties.occ.1",
        )
        self.assertTrue(nested_status["readonly"])
        final_contract = {
            "dataContract": {"mainData": {}, "dataMeta": {}},
            "layoutContract": {
                "containerTree": [{
                    "type": "group",
                    "children": [{
                        "type": "field",
                        "name": "task_properties",
                        "widgetId": "field.task_properties.occ.1",
                        "invisible": False,
                        "readonly": False,
                        "required": False,
                        "widgetList": [],
                    }],
                    "widgetList": [{
                        "widgetId": "field.task_properties.occ.1",
                        "fieldDescriptor": {"fieldType": "properties"},
                    }],
                }],
            },
            "statusContract": {
                "widgetStatus": [{
                    "widgetId": "field.task_properties.occ.1",
                    "visible": True,
                    "readonly": False,
                    "required": False,
                    "disabled": False,
                    "auth": "edit",
                }],
            },
        }
        hydrate_final_layout_modifier_status(final_contract)
        final_status = final_contract["statusContract"]["widgetStatus"][0]
        self.assertTrue(final_status["readonly"])
        self.assertEqual(final_status["auth"], "read")

    def test_embedded_widget_node_uses_the_same_contract_bridge(self) -> None:
        ribbon = project_native_embedded_widget_contract("web_ribbon")
        self.assertEqual(ribbon["nativeWidget"], "web_ribbon")
        self.assertEqual(ribbon["widgetStatus"], "ready")
        self.assertEqual(ribbon["semanticType"], "display_ribbon")
        self.assertNotIn("componentKey", ribbon)
        self.assertFalse(ribbon["payloadRequired"])
        self.assertEqual(ribbon["payloadSchema"], "")

        insight = project_native_embedded_widget_contract("sc_insight_banner")
        self.assertEqual(insight["widgetStatus"], "ready")
        self.assertEqual(insight["semanticType"], "insight_summary")
        self.assertTrue(insight["payloadRequired"])
        self.assertEqual(insight["payloadSchema"], "insight_summary.v1")

        actions = project_native_embedded_widget_contract("sc_next_actions")
        self.assertTrue(actions["payloadRequired"])
        self.assertEqual(actions["payloadSchema"], "action_list.v1")

        unsupported = project_native_embedded_widget_contract("unknown_embedded_widget")
        self.assertEqual(unsupported["widgetStatus"], "unsupported")
        self.assertEqual(unsupported["semanticType"], "unsupported_native_node")
        self.assertEqual(unsupported["reasonCode"], "NATIVE_VIEW_WIDGET_UNSUPPORTED")
        self.assertFalse(unsupported["payloadRequired"])
        self.assertEqual(unsupported["payloadSchema"], "")

    def test_backend_rejects_frontend_component_identity(self) -> None:
        contract = {
            "pageInfo": {
                "model": "project.project",
                "contractVersion": "2.6.0",
            },
            "dataContract": {"mainData": {"id": 4}},
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "group",
                        "containerId": "sc_project_information_description",
                        "widgetList": [],
                        "children": [
                            {
                                "type": "field",
                                "name": "description",
                                "semanticType": "readable_value",
                                "widgetList": [
                                    {
                                        "widgetId": "field.description.occ.1",
                                        "fieldCode": "description",
                                        "label": "Description",
                                        "widgetType": "textarea",
                                        "componentConfig": {
                                            "fieldType": "html",
                                            "semanticType": "readable_value",
                                            "nativeWidget": "",
                                        },
                                        "fieldDescriptor": {
                                            "name": "description",
                                            "type": "html",
                                            "string": "Description",
                                        },
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
        }

        upgraded = _upgrade_contract_v2_field_descriptors(contract)
        widget = upgraded["layoutContract"]["containerTree"][0]["children"][0]["widgetList"][0]
        self.assertEqual(widget["fieldDescriptor"]["semanticType"], "readable_value")
        self.assertEqual(widget["fieldDescriptor"]["semanticType"], "readable_value")
        self.assertNotIn("componentKey", widget)
        self.assertNotIn("componentRegistry", upgraded["layoutContract"])

        upgraded["layoutContract"]["componentRegistry"] = {
            "sc.display.text": {"version": "1.0"},
        }
        with self.assertRaisesRegex(
            ValueError,
            "CONTRACT_V27_FRONTEND_IMPLEMENTATION_IDENTITY",
        ):
            _assert_no_frontend_implementation_identity(upgraded)

        business_value = deepcopy(upgraded)
        business_value["layoutContract"].pop("componentRegistry", None)
        business_value["dataContract"]["mainData"]["value_json"] = {
            "componentKey": "ordinary business data",
            "componentRegistry": {"business": "value"},
        }
        business_value["layoutContract"]["containerTree"][0]["children"][0]["widgetList"][0][
            "fieldDescriptor"
        ]["relationEntry"] = {
            "default_vals": {
                "metadata": {
                    "componentKey": "ordinary business default",
                    "componentRegistry": {"business": "default"},
                },
            },
        }
        _assert_no_frontend_implementation_identity(business_value)

        business_patch = assemble_unified_page_patch_v2({
            "patch": {
                "value_json": {
                    "componentKey": "ordinary business data",
                    "componentRegistry": {"business": "value"},
                },
            },
        })
        self.assertEqual(
            business_patch["dataPatch"]["mainData"]["value_json"]["componentKey"],
            "ordinary business data",
        )

        with self.assertRaisesRegex(
            ValueError,
            "CONTRACT_V27_FRONTEND_IMPLEMENTATION_IDENTITY",
        ):
            _assert_no_frontend_implementation_identity({
                "layoutPatch": {
                    "containerTree": [{"containerId": "node", "componentKey": "sc.input.date"}],
                },
            })


if __name__ == "__main__":
    unittest.main()
