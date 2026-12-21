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

    def test_native_action_submission_requirements_are_wire_facts(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("workflowContract", schema["properties"])
        validator = Draft202012Validator({
            "$ref": "#/$defs/actionPresentation",
            "$defs": schema["$defs"],
        })
        presentation = {
            "tier": "primary",
            "submission_requirements": [{
                "kind": "relation_required",
                "field": "attachment_ids",
                "requiredWhen": {"field": "submission_attachment_policy", "equals": "required"},
                "pendingSource": "native_attachment",
                "reasonCode": "EXPENSE_ATTACHMENT_REQUIRED",
                "message": "请上传附件。",
            }],
        }
        self.assertEqual(list(validator.iter_errors(presentation)), [])
        self.assertFalse(validator.is_valid({**presentation, "action_guidance": {"field": "guidance"}}))
        presentation["submission_requirements"][0].pop("requiredWhen")
        self.assertFalse(validator.is_valid(presentation))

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
