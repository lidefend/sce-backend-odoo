#!/usr/bin/env python3
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path


SMART_CORE = Path(__file__).resolve().parents[1]
if str(SMART_CORE) not in sys.path:
    sys.path.insert(0, str(SMART_CORE))

from core.form_configuration_compiler import FormConfigurationError  # noqa: E402
from core.unified_page_contract_v2_delivery_requirements import (  # noqa: E402
    contract_v2_delivery_requirement_errors,
    validate_contract_v2_delivery_requirements,
)


def _field_widget(field_name: str) -> dict:
    return {
        "widgetId": f"field.{field_name}",
        "widgetType": "text",
        "fieldCode": field_name,
        "label": field_name,
        "span": 12,
        "semanticType": "text",
        "componentConfig": {},
        "ownerContainerId": f"container.{field_name}",
        "fieldDescriptor": {
            "fieldCode": field_name,
            "fieldType": "char",
        },
    }


def _contract() -> dict:
    return {
        "pageInfo": {
            "model": "project.project",
            "viewType": "kanban",
        },
        "layoutContract": {
            "listProfile": {
                "columns": ["name", "stage_id"],
                "primary_field": "name",
            },
            "containerTree": [{
                "containerId": "container.name",
                "children": [],
                "widgetList": [_field_widget("name")],
            }],
        },
        "actionContract": {
            "actionRuleList": [{
                "actionId": "action.open_form",
                "actionKey": "open_form",
                "sourceWidgetId": "page.row",
                "intent": "open",
                "target": {
                    "model": "project.project",
                    "view_type": "form",
                    "record_entry": {
                        "model": "project.project",
                        "record_id": "${id}",
                        "entry_intent": "open",
                        "model_write_authority": True,
                        "action_id": 676,
                        "menu_id": 473,
                    },
                },
            }],
        },
    }


class DeliveryRequirementsTest(unittest.TestCase):
    def test_complete_kanban_and_row_entry_pass(self):
        self.assertEqual(contract_v2_delivery_requirement_errors(_contract()), [])
        validate_contract_v2_delivery_requirements(_contract())

    def test_kanban_title_is_a_cross_field_delivery_requirement(self):
        missing = _contract()
        missing["layoutContract"]["listProfile"].pop("primary_field")
        self.assertEqual(
            contract_v2_delivery_requirement_errors(missing),
            [(
                "CONTRACT_V2_KANBAN_PRIMARY_FIELD_MISSING",
                "layoutContract.listProfile.primary_field",
            )],
        )

        undeclared = _contract()
        undeclared["layoutContract"]["listProfile"]["primary_field"] = "private_field"
        self.assertEqual(
            contract_v2_delivery_requirement_errors(undeclared)[0][0],
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_NOT_DECLARED",
        )

        no_descriptor = copy.deepcopy(_contract())
        no_descriptor["layoutContract"]["containerTree"][0]["widgetList"][0].pop("fieldDescriptor")
        self.assertEqual(
            contract_v2_delivery_requirement_errors(no_descriptor)[0][0],
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_DESCRIPTOR_MISSING",
        )

    def test_native_form_row_open_requires_a_record_entry(self):
        contract = _contract()
        contract["actionContract"]["actionRuleList"][0]["target"].pop("record_entry")
        self.assertEqual(
            contract_v2_delivery_requirement_errors(contract),
            [(
                "CONTRACT_V2_ROW_FORM_RECORD_ENTRY_MISSING",
                "actionContract.actionRuleList[0].target.record_entry",
            )],
        )

        contract["actionContract"]["actionRuleList"][0]["target"]["record_entry"] = None
        self.assertEqual(
            contract_v2_delivery_requirement_errors(contract)[0][0],
            "CONTRACT_V2_ROW_RECORD_ENTRY_INVALID",
        )

    def test_record_entry_write_authority_and_row_identity_are_mandatory(self):
        missing_authority = _contract()
        missing_authority["actionContract"]["actionRuleList"][0]["target"]["record_entry"].pop(
            "model_write_authority"
        )
        self.assertEqual(
            contract_v2_delivery_requirement_errors(missing_authority)[0],
            (
                "CONTRACT_V2_ROW_RECORD_ENTRY_WRITE_AUTHORITY_MISSING",
                "actionContract.actionRuleList[0].target.record_entry.model_write_authority",
            ),
        )

        wrong_identity = _contract()
        wrong_identity["actionContract"]["actionRuleList"][0]["target"]["record_entry"][
            "record_id"
        ] = 42
        self.assertEqual(
            contract_v2_delivery_requirement_errors(wrong_identity)[0][0],
            "CONTRACT_V2_ROW_RECORD_ENTRY_IDENTITY_INVALID",
        )

    def test_explicit_scene_or_route_does_not_require_a_form_record_entry(self):
        for key, value in (
            ("route", "/s/project.management"),
            ("scene_key", "project.management"),
            ("entry_target", {"type": "scene"}),
            ("url", "https://example.invalid/"),
        ):
            contract = _contract()
            target = contract["actionContract"]["actionRuleList"][0]["target"]
            target.pop("record_entry")
            target[key] = value
            with self.subTest(key=key):
                self.assertEqual(contract_v2_delivery_requirement_errors(contract), [])

    def test_enabled_relation_create_requires_the_complete_navigation_target(self):
        contract = _contract()
        widget = contract["layoutContract"]["containerTree"][0]["widgetList"][0]
        entry = {
            "can_create": True, "create_mode": "dialog",
            "action_id": 5, "menu_id": 6, "scene_key": "entry.product.related",
        }
        widget["fieldDescriptor"]["relationEntry"] = entry
        validate_contract_v2_delivery_requirements(contract)
        for key, reason in (
            ("scene_key", "CONTRACT_V2_RELATION_CREATE_SCENE_MISSING"),
            ("action_id", "CONTRACT_V2_RELATION_CREATE_ACTION_MISSING"),
            ("menu_id", "CONTRACT_V2_RELATION_CREATE_MENU_MISSING"),
        ):
            with self.subTest(key=key):
                value = entry.pop(key)
                with self.assertRaises(FormConfigurationError) as raised:
                    validate_contract_v2_delivery_requirements(contract)
                self.assertEqual(raised.exception.code, reason)
                entry[key] = value

    def test_relation_create_validation_respects_execution_mode_and_denial(self):
        contract = _contract()
        node = contract["layoutContract"]["containerTree"][0]
        entry = {"can_create": True, "create_mode": "page", "action_id": 5,
                 "entry_target": {"scene_key": "entry.product.related"}}
        node["fieldInfo"] = {"relation_entry": entry}
        validate_contract_v2_delivery_requirements(contract)
        for mode, allowed in (("dialog", False), ("quick", True), ("disabled", False)):
            with self.subTest(mode=mode, allowed=allowed):
                entry.clear()
                entry.update(create_mode=mode, can_create=allowed)
                validate_contract_v2_delivery_requirements(contract)

    def test_validator_raises_the_handler_facing_configuration_error(self):
        contract = _contract()
        contract["layoutContract"]["listProfile"].pop("primary_field")
        with self.assertRaises(FormConfigurationError) as raised:
            validate_contract_v2_delivery_requirements(contract)
        self.assertEqual(raised.exception.code, "CONTRACT_V2_KANBAN_PRIMARY_FIELD_MISSING")

if __name__ == "__main__":
    unittest.main()
