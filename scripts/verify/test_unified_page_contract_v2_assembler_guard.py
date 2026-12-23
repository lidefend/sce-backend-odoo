from __future__ import annotations

import copy
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
GUARD_PATH = ROOT / "scripts/verify/unified_page_contract_v2_assembler_guard.py"
ASSEMBLER_PATH = ROOT / "addons/smart_core/core/unified_page_contract_v2_assembler.py"
NATIVE_WIDGET_BRIDGE = "addons/smart_core/core/contract_runtime/native_widget_contract.py"


def load_guard():
    spec = importlib.util.spec_from_file_location("assembler_guard_review_target", GUARD_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load assembler guard")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AssembledCacheInputClosureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guard = load_guard()

    def test_native_widget_bridge_is_declared_as_a_cache_input(self) -> None:
        self.assertIn(NATIVE_WIDGET_BRIDGE, self.guard.ASSEMBLED_CACHE_INPUTS)
        self.assertIn(
            "from .contract_runtime.native_widget_contract import",
            ASSEMBLER_PATH.read_text(encoding="utf-8"),
        )

    def test_changing_an_included_input_changes_the_cache_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_path = root / "bridge.py"
            input_path.write_text("SEMANTIC = 'date'\n", encoding="utf-8")
            with (
                patch.object(self.guard, "ROOT", root),
                patch.object(self.guard, "ASSEMBLED_CACHE_VERSION", "test-v1"),
                patch.object(self.guard, "ASSEMBLED_CACHE_INPUTS", ("bridge.py",)),
            ):
                before = self.guard._assembled_cache_digest()
                input_path.write_text("SEMANTIC = 'readable_value'\n", encoding="utf-8")
                after = self.guard._assembled_cache_digest()
        self.assertNotEqual(before, after)


class CollectionContextProjectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = load_guard().load_assembler()

    def test_redundant_literals_use_the_structured_context(self) -> None:
        context = {"active_test": False, "delete": False, "runtime_mode": True}
        source = {
            "context": context,
            "context_raw": "{'active_test': False, 'delete': False, 'runtime_mode': True}",
        }
        params = self.assembler._ui_contract_data_source(
            model="example.record", view_type="tree", fields=[], source=source,
        )["params"]
        self.assertEqual(params["context"], context)
        self.assertEqual(params["context_raw"], "")
        self.assertNotIn("contextRaw", self.assembler._ui_source_context(source, {}))

    def test_unresolved_inputs_keep_the_raw_guard(self) -> None:
        for raw in (
            "{'active_test': user.active}", "{'active_test': True}",
            "{'active_test': 0}", "{'missing': False}", "[]",
        ):
            with self.subTest(raw=raw):
                source = {"context": {"active_test": False}, "native_action_context_raw": raw}
                self.assertEqual(self.assembler._ui_data_source_extra_params(source, {})["context_raw"], raw)

    def test_native_expression_and_route_defaults_share_the_primary_request(self) -> None:
        native = "{'active_test': user.active, 'default_user_id': uid}"
        source = {
            "context": {"default_user_id": 15, "delete": False},
            "native_action_context_raw": native,
            "context_raw": '{"default_user_id": 15}',
        }
        params = self.assembler._ui_contract_data_source(
            model="example.record", view_type="tree", fields=[], source=source,
        )["params"]
        self.assertEqual(params["context"], {"default_user_id": 15, "delete": False})
        self.assertEqual(params["context_raw"], "{**(" + native + "), **({'default_user_id': 15})}")


class FrontendContractCacheBoundaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.guard = load_guard()
        cls.client_text = (
            Path(__file__).resolve().parents[2]
            / "frontend/apps/web/src/app/contracts/v2/client.ts"
        ).read_text(encoding="utf-8")

    def check(self, text: str) -> list[str]:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = root / self.guard.FRONTEND_CONTRACT_CLIENT
            client.parent.mkdir(parents=True)
            client.write_text(text, encoding="utf-8")
            errors: list[str] = []
            with patch.object(self.guard, "ROOT", root):
                self.guard.check_frontend_contract_cache_boundary(errors)
        return errors

    def test_current_create_and_collection_paths_pass(self) -> None:
        self.assertEqual(self.check(self.client_text), [])

    def test_missing_online_revalidation_admission_fails(self) -> None:
        broken = self.client_text.replace(
            "!admits(candidate.result.snapshot)",
            "true",
            1,
        )
        self.assertTrue(any("online ETag revalidation" in error for error in self.check(broken)))

    def test_comment_only_online_revalidation_admission_fails(self) -> None:
        marker = "!admits(candidate.result.snapshot)"
        broken = self.client_text.replace(marker, f"/* {marker} */", 1)
        self.assertTrue(any("online ETag revalidation" in error for error in self.check(broken)))

    def test_comment_only_collection_policy_does_not_supply_etag_evidence(self) -> None:
        marker = (
            "        policy: 'etag',\n"
            "        etag: String(result.snapshot.meta.etag || '').trim(),"
        )
        replacement = (
            "        /* policy: 'etag', */\n"
            "        etag: String(result.snapshot.meta.etag || '').trim(),"
        )
        broken = self.client_text.replace(marker, replacement, 1)
        self.assertTrue(
            any("collection candidate must be ETag revalidation-only" in error for error in self.check(broken))
        )

    def test_scene_identity_cannot_be_omitted_from_revalidation(self) -> None:
        marker = "envelope?.admission.mode !== 'scene' || envelope.identity.key !== key"
        self.assertIn(marker, self.client_text)
        broken = self.client_text.replace(marker, "false", 1)
        self.assertTrue(any("online ETag revalidation" in error for error in self.check(broken)))

    def test_list_ttl_reuse_fails(self) -> None:
        broken = self.client_text.replace(
            "policy: 'etag',\n        etag: String(result.snapshot.meta.etag || '').trim(),",
            "policy: 'etag',\n        expiresAt: Date.now() + 30_000,\n"
            "        etag: String(result.snapshot.meta.etag || '').trim(),",
            1,
        )
        self.assertNotEqual(broken, self.client_text)
        self.assertTrue(any("local TTL" in error for error in self.check(broken)))

    def test_inline_raw_cache_policy_check_fails(self) -> None:
        broken = self.client_text.replace(
            "export function loadActionContractV2",
            "const forbidden = snapshot.runtimeContract.cachePolicy === 'etag';\n"
            "export function loadActionContractV2",
            1,
        )
        self.assertTrue(any("shared runtime policy helper" in error for error in self.check(broken)))

    def test_cache_key_scope_regressions_fail(self) -> None:
        for marker, message in (
            ("    session.sessionDb,\n", "session database"),
            ("    session.token || '',\n", "token"),
            ("    currentContextEpoch(),\n", "context epoch"),
            ("    JSON.stringify(params),\n", "complete params"),
        ):
            broken = self.client_text.replace(marker, "", 1)
            with self.subTest(marker=marker):
                errors = self.check(broken)
                self.assertTrue(any(message in error for error in errors), errors)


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


class CollaborationAssemblerProjectionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.assembler = load_guard().load_assembler()

    def test_every_accepted_collaboration_key_is_projected(self) -> None:
        contract = {"runtimeContract": {}}
        self.assembler._inject_collaboration_runtime_contract(
            contract,
            copy.deepcopy(VALID_COLLABORATION),
        )
        self.assertEqual(contract["runtimeContract"]["collaboration"], VALID_COLLABORATION)

    def test_unknown_collaboration_keys_fail_closed(self) -> None:
        contract = {"runtimeContract": {}}
        invalid_root = copy.deepcopy(VALID_COLLABORATION)
        invalid_root["enabled"] = True
        with self.assertRaisesRegex(ValueError, "unknown keys.*enabled"):
            self.assembler._inject_collaboration_runtime_contract(contract, invalid_root)

        invalid_nested = copy.deepcopy(VALID_COLLABORATION)
        invalid_nested["chatter"]["features"]["email"] = True
        with self.assertRaisesRegex(ValueError, "features contains unknown keys.*email"):
            self.assembler._inject_collaboration_runtime_contract(contract, invalid_nested)

        invalid_disabled_nested = copy.deepcopy(VALID_COLLABORATION)
        invalid_disabled_nested["chatter"]["enabled"] = False
        invalid_disabled_nested["chatter"]["actions"][0]["payload"]["execute_intent"] = "file.download"
        with self.assertRaisesRegex(ValueError, "execute_intent must equal chatter.post"):
            self.assembler._inject_collaboration_runtime_contract(
                contract,
                invalid_disabled_nested,
            )

        invalid_disabled_labels = copy.deepcopy(VALID_COLLABORATION)
        invalid_disabled_labels["attachments"]["enabled"] = False
        invalid_disabled_labels["attachments"]["ui_labels"]["label"] = ""
        with self.assertRaisesRegex(ValueError, "ui_labels must map non-empty strings"):
            self.assembler._inject_collaboration_runtime_contract(
                contract,
                invalid_disabled_labels,
            )

    def test_collaboration_cross_field_contract_fails_closed(self) -> None:
        invalid = copy.deepcopy(VALID_COLLABORATION)
        invalid["attachments"]["enabled"] = False
        invalid["attachments"]["upload"]["intent"] = "file.download"
        with self.assertRaisesRegex(ValueError, "upload.intent must equal file.upload"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                invalid,
            )

        missing_search = copy.deepcopy(VALID_COLLABORATION)
        missing_search.pop("user_search_intent")
        with self.assertRaisesRegex(ValueError, "user_search_intent is required"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                missing_search,
            )

        disabled_followers = copy.deepcopy(VALID_COLLABORATION)
        disabled_followers["followers"]["enabled"] = False
        disabled_followers["followers"]["list_intent"] = "chatter.feed"
        with self.assertRaisesRegex(ValueError, "list_intent must equal chatter.followers.list"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                disabled_followers,
            )

        undeclared_default_scope = copy.deepcopy(VALID_COLLABORATION)
        undeclared_default_scope["timeline"]["default_scope"] = "audit"
        undeclared_default_scope["timeline"]["scopes"] = ["activity"]
        with self.assertRaisesRegex(ValueError, "default_scope must be included in scopes"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                undeclared_default_scope,
            )

        wrong_events_mode = copy.deepcopy(VALID_COLLABORATION)
        wrong_events_mode["events"]["mode"] = "websocket"
        with self.assertRaisesRegex(ValueError, "mode must equal poll"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                wrong_events_mode,
            )

        disabled_event_invalidation = copy.deepcopy(VALID_COLLABORATION)
        disabled_event_invalidation["events"]["enabled"] = False
        with self.assertRaisesRegex(ValueError, "events must be enabled when timeline is enabled"):
            self.assembler._inject_collaboration_runtime_contract(
                {"runtimeContract": {}},
                disabled_event_invalidation,
            )


if __name__ == "__main__":
    unittest.main()
