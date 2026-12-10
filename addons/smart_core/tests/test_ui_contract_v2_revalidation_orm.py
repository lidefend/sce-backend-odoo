# -*- coding: utf-8 -*-
"""Real ORM freshness proof for collection contract ETag revalidation."""

import json
import time
import types
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.contract_lifecycle import (
    verify_unified_page_contract_integrity,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler


@tagged("post_install", "-at_install", "smart_core", "ui_contract_v2_revalidation")
class TestUiContractV2RevalidationOrm(TransactionCase):
    def _action(self, name):
        return self.env["ir.actions.act_window"].sudo().create({
            "name": name,
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })

    def _native_delegate_entry(self, name, xmlid_name):
        from odoo.addons.smart_core.delivery.scene_shell_compiler import native_delegate_scene_key

        action = self._action(name)
        menu = self.env["ir.ui.menu"].sudo().create({
            "name": name,
            "action": f"ir.actions.act_window,{action.id}",
        })
        xmlid = f"smart_core.{xmlid_name}"
        self.env["ir.model.data"].sudo().create({
            "module": "smart_core",
            "name": xmlid_name,
            "model": "ir.ui.menu",
            "res_id": menu.id,
        })
        return action, menu, native_delegate_scene_key(
            menu_id=menu.id,
            action_id=action.id,
            menu_xmlid=xmlid,
        )

    def _filter(self, action, name, **values):
        return self.env["ir.filters"].sudo().create({
            "name": name,
            "model_id": "res.partner",
            "action_id": action.id,
            "user_id": self.env.user.id,
            "domain": "[]",
            "context": "{}",
            **values,
        })

    def _payload(self, action):
        return {
            "model": "res.partner",
            "view_type": "tree",
            "action_id": action.id,
            "scene_key": f"entry.runtime.menu_0_action_{action.id}",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": [
                "view.tree.v1",
                "container_tree.v2",
                "data_source.v2",
                "action_rule.v2",
                "search.contract.v2",
            ],
        }

    def _scene_payload(self, scene_key):
        return {
            "intent": "ui.contract.v2",
            "params": {
                "source_type": "scene_contract",
                "scene_key": scene_key,
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": [
                    "view.tree.v1",
                    "container_tree.v2",
                    "data_source.v2",
                    "action_rule.v2",
                    "search.contract.v2",
                ],
            },
        }

    def _handler(self, if_none_match="", env=None):
        headers = {"If-None-Match": if_none_match} if if_none_match else {}
        handler_env = env or self.env
        return UiContractV2Handler(
            handler_env,
            su_env=self.env["ir.model"].sudo().env,
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers=headers),
            ),
        )

    def _envelope(self, result):
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok", True), envelope)
        return envelope

    def _favorite_ids(self, contract):
        return {
            int(row["id"])
            for row in (contract.get("searchContract") or {}).get("saved_filters") or []
        }

    def test_hot_cache_delete_returns_fresh_contract_before_a_new_etag_can_304(self):
        action = self._action("Partner revalidation delete")
        older = self._filter(action, "Older favorite")
        newer = self._filter(action, "Newer favorite")

        first_started = time.perf_counter()
        first = self._envelope(self._handler().handle(self._payload(action)))
        first_elapsed_ms = (time.perf_counter() - first_started) * 1000
        first_contract = first["data"]
        self.assertEqual(
            first_contract["sceneEnvelope"]["nativeTarget"]["actionId"],
            action.id,
        )
        self.assertEqual(
            first_contract["sceneEnvelope"]["identity"]["key"],
            f"entry.runtime.menu_0_action_{action.id}",
        )
        first_bytes = len(json.dumps(first_contract, ensure_ascii=False, default=str).encode("utf-8"))
        first_etag = first_contract["meta"]["etag"]
        self.assertEqual(self._favorite_ids(first_contract), {older.id, newer.id})

        older.unlink()
        refreshed_started = time.perf_counter()
        refreshed = self._envelope(
            self._handler(first_etag).handle(self._payload(action))
        )
        refreshed_elapsed_ms = (time.perf_counter() - refreshed_started) * 1000
        self.assertNotEqual(refreshed.get("code"), 304)
        refreshed_contract = refreshed["data"]
        refreshed_bytes = len(
            json.dumps(refreshed_contract, ensure_ascii=False, default=str).encode("utf-8")
        )
        self.assertEqual(self._favorite_ids(refreshed_contract), {newer.id})
        self.assertEqual(
            refreshed["meta"]["projection_cache"]["reason"],
            "assembled_v2_hot_cache_hit",
        )
        self.assertEqual(
            verify_unified_page_contract_integrity(refreshed_contract),
            (True, "ok"),
        )
        refreshed_etag = refreshed_contract["meta"]["etag"]
        self.assertNotEqual(refreshed_etag, first_etag)

        unchanged_started = time.perf_counter()
        unchanged = self._handler(refreshed_etag).handle(self._payload(action))
        unchanged_elapsed_ms = (time.perf_counter() - unchanged_started) * 1000
        unchanged_envelope = self._envelope(unchanged)
        self.assertEqual(unchanged_envelope.get("code"), 304)
        self.assertIsNone(unchanged_envelope.get("data"))
        print(
            "UI_CONTRACT_REVALIDATION_METRICS "
            + json.dumps(
                {
                    "action_id": action.id,
                    "first_full_bytes": first_bytes,
                    "refreshed_full_bytes": refreshed_bytes,
                    "first_ms": round(first_elapsed_ms, 3),
                    "refreshed_ms": round(refreshed_elapsed_ms, 3),
                    "unchanged_304_ms": round(unchanged_elapsed_ms, 3),
                    "unchanged_304_body_bytes": 0,
                },
                sort_keys=True,
            )
        )

    def test_hot_cache_modification_changes_contract_identity(self):
        action = self._action("Partner revalidation modify")
        favorite = self._filter(
            action,
            "Favorite before edit",
            domain="[('active', '=', True)]",
            is_default=False,
        )

        first = self._envelope(self._handler().handle(self._payload(action)))
        first_contract = first["data"]
        first_etag = first_contract["meta"]["etag"]

        favorite.write({
            "name": "Favorite after edit",
            "domain": "[('active', '=', False)]",
            "is_default": True,
        })
        refreshed = self._envelope(
            self._handler(first_etag).handle(self._payload(action))
        )
        self.assertNotEqual(refreshed.get("code"), 304)
        refreshed_contract = refreshed["data"]
        row = next(
            row
            for row in refreshed_contract["searchContract"]["saved_filters"]
            if int(row["id"]) == favorite.id
        )
        self.assertEqual(row["name"], "Favorite after edit")
        self.assertTrue(row["is_default"])
        self.assertEqual(
            verify_unified_page_contract_integrity(refreshed_contract),
            (True, "ok"),
        )
        refreshed_etag = refreshed_contract["meta"]["etag"]
        self.assertNotEqual(refreshed_etag, first_etag)
        self.assertEqual(
            self._envelope(self._handler(refreshed_etag).handle(self._payload(action))).get("code"),
            304,
        )

    def test_scene_only_native_delegate_resolves_published_route_authority(self):
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        action, menu, scene_key = self._native_delegate_entry(
            "Partner scene-only entry",
            "test_scene_only_native_delegate",
        )
        authority = {
            "primary_actions": [{
                "menu_id": menu.id,
                "action_id": action.id,
                "menu_xmlid": "smart_core.test_scene_only_native_delegate",
                "scene_key": scene_key,
                "model": "res.partner",
                "allowed_operation": "read",
            }],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
        }
        with patch.object(handler_module, "published_route_authority", return_value=authority):
            result = self._handler().handle(self._scene_payload(scene_key))
        envelope = self._envelope(result)
        contract = envelope["data"]
        self.assertEqual(contract["sceneEnvelope"]["identity"]["key"], scene_key)
        self.assertEqual(
            contract["sceneEnvelope"]["nativeTarget"]["actionId"],
            action.id,
        )
        self.assertEqual(
            contract["sceneEnvelope"]["nativeTarget"]["menuId"],
            menu.id,
        )

    def test_scene_only_native_delegate_rejects_ambiguous_route_authority(self):
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        action, menu, scene_key = self._native_delegate_entry(
            "Partner ambiguous scene entry",
            "test_scene_only_native_delegate_ambiguous",
        )
        other_action = self._action("Partner ambiguous second action")
        other_menu = self.env["ir.ui.menu"].sudo().create({
            "name": "Partner ambiguous second menu",
            "action": f"ir.actions.act_window,{other_action.id}",
        })
        authority = {
            "primary_actions": [
                {
                    "menu_id": menu.id,
                    "action_id": action.id,
                    "scene_key": scene_key,
                    "model": "res.partner",
                    "allowed_operation": "read",
                },
                {
                    "menu_id": other_menu.id,
                    "action_id": other_action.id,
                    "scene_key": scene_key,
                    "model": "res.partner",
                    "allowed_operation": "read",
                },
            ],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
        }
        with patch.object(handler_module, "published_route_authority", return_value=authority):
            result = self._handler().handle(self._scene_payload(scene_key))
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_NATIVE_TARGET_INVALID", result.error["message"])

    def test_scene_only_native_action_without_menu_resolves_exact_xmlid(self):
        from odoo.addons.smart_core.delivery.scene_identity import (
            native_delegate_scene_key,
        )
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        action = self._action("Partner exact action Scene")
        action_xmlid = "smart_core.test_exact_action_scene"
        self.env["ir.model.data"].sudo().create({
            "module": "smart_core",
            "name": "test_exact_action_scene",
            "model": "ir.actions.act_window",
            "res_id": action.id,
        })
        scene_key = native_delegate_scene_key(
            action_id=action.id,
            action_xmlid=action_xmlid,
        )
        with patch.object(
            handler_module,
            "published_route_authority",
            return_value={
                "primary_actions": [],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        ):
            result = self._handler().handle(self._scene_payload(scene_key))
        contract = self._envelope(result)["data"]
        self.assertEqual(contract["sceneEnvelope"]["identity"]["key"], scene_key)
        self.assertEqual(
            contract["sceneEnvelope"]["nativeTarget"]["actionId"],
            action.id,
        )
        self.assertEqual(
            contract["sceneEnvelope"]["nativeTarget"]["model"],
            "res.partner",
        )

    def test_scene_only_runtime_action_identity_resolves_without_route_authority(self):
        from odoo.addons.smart_core.delivery.scene_identity import (
            native_delegate_scene_key,
        )
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        action = self._action("Partner runtime action Scene")
        scene_key = native_delegate_scene_key(action_id=action.id)
        with patch.object(
            handler_module,
            "published_route_authority",
            return_value={
                "primary_actions": [],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        ):
            result = self._handler().handle(self._scene_payload(scene_key))
        contract = self._envelope(result)["data"]
        self.assertEqual(contract["sceneEnvelope"]["identity"]["key"], scene_key)
        self.assertEqual(
            contract["sceneEnvelope"]["nativeTarget"]["actionId"],
            action.id,
        )

    def test_scene_only_native_action_identity_rejects_missing_xmlid(self):
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        with patch.object(
            handler_module,
            "published_route_authority",
            return_value={
                "primary_actions": [],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        ):
            result = self._handler().handle(
                self._scene_payload("entry.smart_core.missing_action_scene")
            )
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_NATIVE_TARGET_INVALID", result.error["message"])

    def test_scene_only_action_identity_rejects_ambiguous_route_authority(self):
        from odoo.addons.smart_core.delivery.scene_identity import (
            native_delegate_scene_key,
        )
        from odoo.addons.smart_core.handlers import ui_contract_v2 as handler_module

        action = self._action("Partner exact action Scene ambiguous authority")
        action_xmlid = "smart_core.test_exact_action_scene_ambiguous"
        self.env["ir.model.data"].sudo().create({
            "module": "smart_core",
            "name": "test_exact_action_scene_ambiguous",
            "model": "ir.actions.act_window",
            "res_id": action.id,
        })
        scene_key = native_delegate_scene_key(
            action_id=action.id,
            action_xmlid=action_xmlid,
        )
        with patch.object(
            handler_module,
            "published_route_authority",
            return_value={
                "primary_actions": [
                    {"scene_key": scene_key, "menu_id": 0, "action_id": action.id},
                    {"scene_key": scene_key, "menu_id": 0, "action_id": action.id + 1},
                ],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
            },
        ):
            result = self._handler().handle(self._scene_payload(scene_key))
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_NATIVE_TARGET_INVALID", result.error["message"])
