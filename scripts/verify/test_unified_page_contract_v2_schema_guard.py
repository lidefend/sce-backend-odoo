#!/usr/bin/env python3
"""Pin the Web business-purpose derivation check to an exact predicate.

`DECLARED_BUSINESS_PURPOSES` must be the complement of `NON_BUSINESS_PURPOSES`.
Matching only the `ACTION_PURPOSES.filter(` shape would accept a widened
predicate that silently drops a purpose from the derived set while the two
literal lists still compare equal -- the drift this guard exists to catch.
"""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from unified_page_contract_v2_schema_guard import (
    OPTIONAL_TOP_LEVEL_KEYS,
    TOP_LEVEL_PROPERTIES,
    ts_derives_business_list,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json"

VALID_ACTION_SEMANTICS = {
    "kind": "business",
    "purpose": "complete",
    "executor": "contract.action",
    "origin": "workflow.contract.service",
}
VALID_CREATE_CATALOG = {
    "source": {
        "kind": "sc_backend_workflow_action_catalog",
        "projection_only": True,
    },
    "model": "payment.request",
    "availabilityScope": "declaration_only",
    "actions": [
        {
            "key": "done",
            "method": "action_done",
            "intent": "server.object",
            "kind": "transition",
            "action_semantics": VALID_ACTION_SEMANTICS,
        },
        {
            "key": "save_draft",
            "method": None,
            "intent": "data.write",
            "kind": "save",
        },
    ],
    "submissionRequirements": [],
}
VALID_RECORD_CONTRACT = {
    "source": {
        "kind": "sc_backend_workflow_contract",
        "authorities": ["odoo_model_state", "business_model_methods"],
        "projection_only": True,
        "rebuildable": True,
        "runtime_carrier": "sc.workflow.contract.service",
    },
    "model": "payment.request",
    "record_id": 101,
    "availabilityScope": "record",
    "stateField": "state",
    "rawState": "approved",
    "businessPhase": "approved",
    "approvalPhase": "approved",
    "editability": "readonly",
    "statusbar": {
        "field": "state",
        "current": "approved",
        "states": [
            {"value": "approved", "label": "已批准"},
            {"value": "done", "label": "已完成"},
        ],
        "readonly": True,
        "source": "workflowContract",
    },
    "evidenceGate": [
        {
            "reasonCode": "PAYMENT_EXECUTION_REQUIRED",
            "message": "付款申请必须通过专业付款登记完成实付。",
            "actionKeys": ["done"],
            "blocking": True,
            "severity": "block",
        }
    ],
    "submissionRequirements": [],
    "actions": VALID_CREATE_CATALOG["actions"],
    "availableActions": [
        {
            "key": "done",
            "label": "完成",
            "intent": "server.object",
            "kind": "transition",
            "action_semantics": VALID_ACTION_SEMANTICS,
            "method": "action_done",
            "enabled": False,
            "reason_code": "PAYMENT_EXECUTION_REQUIRED",
            "blocked_message": "付款申请必须通过专业付款登记完成实付。",
            "target": {
                "model": "payment.request",
                "id": 101,
                "method": "action_done",
            },
        }
    ],
}

VALID_COLLABORATION = {
    "user_search_intent": "collaboration.users.search",
    "chatter": {
        "enabled": True,
        "label": "协作日志",
        "fields": ["message_follower_ids", "activity_ids", "message_ids"],
        "features": {
            "message": True,
            "note": True,
            "activity": True,
            "follower": True,
        },
        "actions": [
            {
                "key": "chatter_log_note",
                "label": "记录备注",
                "kind": "chatter",
                "level": "chatter",
                "selection": "none",
                "intent": "note",
                "payload": {
                    "mode": "note",
                    "execute_intent": "chatter.post",
                },
            }
        ],
    },
    "attachments": {
        "enabled": True,
        "label": "附件",
        "field": "attachment_ids",
        "upload": {
            "intent": "file.upload",
            "enabled": True,
            "max_bytes": 5242880,
            "accepted_types": [],
        },
        "download": {
            "intent": "file.download",
            "enabled": True,
        },
        "ui_labels": {
            "label": "附件",
            "upload": "上传附件",
            "download": "下载",
        },
    },
    "followers": {
        "enabled": True,
        "label": "关注者",
        "list_intent": "chatter.followers.list",
        "update_intent": "chatter.followers.update",
        "actions": {
            "follow": {"label": "关注", "enabled": True},
            "unfollow": {"label": "取消关注", "enabled": True},
        },
    },
    "timeline": {
        "enabled": True,
        "intent": "chatter.timeline",
        "include_audit": True,
        "page_size": 40,
        "scopes": ["activity", "todo", "attachments", "audit"],
        "default_scope": "activity",
    },
    "events": {
        "enabled": True,
        "mode": "poll",
        "intent": "chatter.events.poll",
        "interval_ms": 15000,
        "initial_cursor": 0,
        "pause_when_hidden": True,
        "signal_kind": "timeline_refresh",
    },
    "sourceAuthority": {
        "kind": "ui_contract_v2_collaboration_projection",
        "authorities": [
            "mail.thread",
            "mail.followers",
            "mail.activity",
            "ir.attachment",
            "ir.rule",
            "bus.bus",
            "extension_hook",
        ],
        "projection_only": True,
        "rebuildable": True,
        "no_business_fact_authority": True,
        "runtime_carrier": "ui.contract.v2.collaboration",
    },
}


def workflow_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator({
        "$ref": "#/properties/workflowContract",
        "properties": schema["properties"],
        "$defs": schema["$defs"],
    })

def collaboration_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator({
        "$ref": "#/$defs/collaborationContract",
        "$defs": schema["$defs"],
    })

def layout_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator({
        "$ref": "#/$defs/layoutContract",
        "$defs": schema["$defs"],
    })

def action_rule_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator({
        "$ref": "#/$defs/actionRule",
        "$defs": schema["$defs"],
    })


CONTROLLED = (
    "export const ACTION_PURPOSES = Object.freeze(['save_draft', 'submit', 'return'] as const);\n"
    "export const NON_BUSINESS_PURPOSES = Object.freeze(['save_draft', 'return'] as const);\n"
    "export const DECLARED_BUSINESS_PURPOSES = Object.freeze(\n"
    "  ACTION_PURPOSES.filter((purpose) => !(NON_BUSINESS_PURPOSES as readonly string[]).includes(purpose)),\n"
    ");\n"
)

WIDENED_PREDICATE = CONTROLLED.replace(
    ".includes(purpose)),",
    ".includes(purpose) && purpose !== 'submit'),",
)
RESTATED_LIST = (
    "export const DECLARED_BUSINESS_PURPOSES = Object.freeze(['submit'] as const);\n"
)


class BusinessPurposeDerivationTest(unittest.TestCase):
    def test_the_controlled_predicate_is_accepted(self) -> None:
        self.assertTrue(ts_derives_business_list(CONTROLLED))

    def test_an_extra_predicate_is_rejected(self) -> None:
        self.assertNotEqual(WIDENED_PREDICATE, CONTROLLED)
        self.assertFalse(ts_derives_business_list(WIDENED_PREDICATE))

    def test_a_restated_list_is_rejected(self) -> None:
        self.assertFalse(ts_derives_business_list(RESTATED_LIST))

    def test_notice_contract_remains_a_declared_optional_surface(self) -> None:
        self.assertIn("noticeContract", OPTIONAL_TOP_LEVEL_KEYS)
        self.assertIn("noticeContract", TOP_LEVEL_PROPERTIES)

    def test_create_initialization_requires_complete_native_onchange(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        validator = Draft202012Validator({"$defs": schema["$defs"], "$ref": "#/$defs/createInitialization"})
        complete = {
            "status": "complete",
            "values": {"empty_text": "", "state": False, "count": 0, "relation": None},
            "changedFields": ["count"],
            "onchange": {
                "ok": True,
                "data": {
                    "schema_version": "v1",
                    "patch": {},
                    "modifiers_patch": {},
                    "line_patches": [],
                    "warnings": [],
                    "applied_fields": [],
                },
                "unified_page_patch_v2": {"statusPatch": {"widgetStatus": []}},
            },
        }
        self.assertTrue(validator.is_valid(complete))
        for section, key in (((), "changedFields"), (("onchange", "data"), "warnings"),
                             (("onchange", "unified_page_patch_v2", "statusPatch"), "widgetStatus")):
            with self.subTest(key=key):
                invalid = copy.deepcopy(complete)
                target = invalid
                for segment in section:
                    target = target[segment]
                del target[key]
                self.assertFalse(validator.is_valid(invalid))

    def test_create_and_record_contract_shapes_are_schema_valid(self) -> None:
        validator = workflow_validator()
        for label, payload in (
            ("create", VALID_CREATE_CATALOG),
            ("record", VALID_RECORD_CONTRACT),
        ):
            with self.subTest(shape=label):
                self.assertEqual(list(validator.iter_errors(payload)), [])

    def test_create_catalog_cannot_claim_record_execution_authority(self) -> None:
        validator = workflow_validator()
        invalid = copy.deepcopy(VALID_CREATE_CATALOG)
        invalid["record_id"] = 101
        invalid["availableActions"] = []
        self.assertTrue(list(validator.iter_errors(invalid)))

    def test_disabled_action_requires_reason_and_message(self) -> None:
        validator = workflow_validator()
        invalid = copy.deepcopy(VALID_RECORD_CONTRACT)
        invalid["availableActions"][0]["reason_code"] = ""
        invalid["availableActions"][0]["blocked_message"] = ""
        self.assertTrue(list(validator.iter_errors(invalid)))

    def test_collaboration_contract_is_closed_and_valid(self) -> None:
        validator = collaboration_validator()
        self.assertEqual(list(validator.iter_errors(VALID_COLLABORATION)), [])

        unknown_root = copy.deepcopy(VALID_COLLABORATION)
        unknown_root["enabled"] = True
        self.assertTrue(list(validator.iter_errors(unknown_root)))

        unknown_nested = copy.deepcopy(VALID_COLLABORATION)
        unknown_nested["chatter"]["features"]["email"] = True
        self.assertTrue(list(validator.iter_errors(unknown_nested)))

    def test_collaboration_cross_field_requirements_are_enforced(self) -> None:
        validator = collaboration_validator()
        missing_search = copy.deepcopy(VALID_COLLABORATION)
        missing_search.pop("user_search_intent")
        self.assertTrue(list(validator.iter_errors(missing_search)))

        wrong_upload_intent = copy.deepcopy(VALID_COLLABORATION)
        wrong_upload_intent["attachments"]["upload"]["intent"] = "file.download"
        self.assertTrue(list(validator.iter_errors(wrong_upload_intent)))

        disabled_wrong_upload_intent = copy.deepcopy(VALID_COLLABORATION)
        disabled_wrong_upload_intent["attachments"]["enabled"] = False
        disabled_wrong_upload_intent["attachments"]["upload"]["intent"] = "file.download"
        self.assertTrue(list(validator.iter_errors(disabled_wrong_upload_intent)))

        disabled_wrong_follower_intent = copy.deepcopy(VALID_COLLABORATION)
        disabled_wrong_follower_intent["followers"]["enabled"] = False
        disabled_wrong_follower_intent["followers"]["list_intent"] = "chatter.feed"
        self.assertTrue(list(validator.iter_errors(disabled_wrong_follower_intent)))

        disabled_empty_label = copy.deepcopy(VALID_COLLABORATION)
        disabled_empty_label["attachments"]["enabled"] = False
        disabled_empty_label["attachments"]["ui_labels"] = {"": "附件"}
        self.assertTrue(list(validator.iter_errors(disabled_empty_label)))

        wrong_timeline_intent = copy.deepcopy(VALID_COLLABORATION)
        wrong_timeline_intent["timeline"]["intent"] = "chatter.feed"
        self.assertTrue(list(validator.iter_errors(wrong_timeline_intent)))

        wrong_events_mode = copy.deepcopy(VALID_COLLABORATION)
        wrong_events_mode["events"]["mode"] = "websocket"
        self.assertTrue(list(validator.iter_errors(wrong_events_mode)))

        invalid_poll_interval = copy.deepcopy(VALID_COLLABORATION)
        invalid_poll_interval["events"]["interval_ms"] = 999
        self.assertTrue(list(validator.iter_errors(invalid_poll_interval)))

        disabled_events_with_timeline = copy.deepcopy(VALID_COLLABORATION)
        disabled_events_with_timeline["events"]["enabled"] = False
        self.assertTrue(list(validator.iter_errors(disabled_events_with_timeline)))

        undeclared_default_scope = copy.deepcopy(VALID_COLLABORATION)
        undeclared_default_scope["timeline"]["default_scope"] = "audit"
        undeclared_default_scope["timeline"]["scopes"] = ["activity"]
        self.assertTrue(list(validator.iter_errors(undeclared_default_scope)))

    def test_kanban_layout_requires_a_declared_primary_field(self) -> None:
        validator = layout_validator()
        base = {
            "pageId": "page.project.kanban",
            "layoutType": "kanban",
            "adaptMode": "pc",
            "containerTree": [],
            "layoutHints": {},
            "listProfile": {
                "columns": ["name", "stage_id"],
                "primary_field": "name",
            },
        }
        self.assertEqual(list(validator.iter_errors(base)), [])

        missing_profile = copy.deepcopy(base)
        missing_profile.pop("listProfile")
        self.assertTrue(list(validator.iter_errors(missing_profile)))

        missing_title = copy.deepcopy(base)
        missing_title["listProfile"].pop("primary_field")
        self.assertTrue(list(validator.iter_errors(missing_title)))

        empty_title = copy.deepcopy(base)
        empty_title["listProfile"]["primary_field"] = ""
        self.assertTrue(list(validator.iter_errors(empty_title)))

    def test_native_form_row_action_requires_a_complete_record_entry(self) -> None:
        validator = action_rule_validator()
        base = {
            "actionId": "action.open_form",
            "actionKey": "open_form",
            "sourceWidgetId": "page.row",
            "triggerType": "click",
            "targetIds": [],
            "dispatchMode": "server",
            "targetScope": "page",
            "refreshMode": "partial",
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
        }
        self.assertEqual(list(validator.iter_errors(base)), [])

        missing_entry = copy.deepcopy(base)
        missing_entry["target"].pop("record_entry")
        self.assertTrue(list(validator.iter_errors(missing_entry)))

        null_entry = copy.deepcopy(base)
        null_entry["target"]["record_entry"] = None
        self.assertTrue(list(validator.iter_errors(null_entry)))

        missing_write_authority = copy.deepcopy(base)
        missing_write_authority["target"]["record_entry"].pop("model_write_authority")
        self.assertTrue(list(validator.iter_errors(missing_write_authority)))

        explicit_scene = copy.deepcopy(missing_entry)
        explicit_scene["target"]["scene_key"] = "project.management"
        self.assertEqual(list(validator.iter_errors(explicit_scene)), [])


if __name__ == "__main__":
    unittest.main()
