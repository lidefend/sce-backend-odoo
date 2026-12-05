# -*- coding: utf-8 -*-
"""Real ORM freshness proof for collection contract ETag revalidation."""

import json
import time
import types

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.contract_lifecycle import (
    verify_unified_page_contract_integrity,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_construction_core.services.project_authorization_service import (
    ProjectAuthorizationService,
)


@tagged("post_install", "-at_install", "smart_core", "ui_contract_v2_revalidation")
class TestUiContractV2RevalidationOrm(TransactionCase):
    def _action(self, name):
        return self.env["ir.actions.act_window"].sudo().create({
            "name": name,
            "res_model": "res.partner",
            "view_mode": "tree,form",
        })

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

    def test_composite_scene_uses_the_same_contract_v2_envelope(self):
        caller = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Composite Contract V2 caller",
            "login": "composite_contract_v2_caller",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("smart_construction_core.group_sc_cap_project_manager").id,
            ])],
        })
        project = self.env["project.project"].create({
            "name": "Composite Contract V2 project",
            "company_id": self.env.company.id,
            "manager_id": caller.id,
            "user_id": caller.id,
        })
        caller_env = self.env(user=caller)
        self.assertFalse(caller_env.su)
        self.assertTrue(caller_env["project.project"].search([("id", "=", project.id)]))
        resolution = ProjectAuthorizationService(caller_env).resolve(project_id=project.id)
        self.assertTrue(resolution.available, resolution.diagnostics)
        result = self._envelope(self._handler(env=caller_env).handle({
            "source_type": "scene_contract",
            "scene_key": "project.management",
            "project_id": project.id,
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": [
                "container_tree.v2",
                "data_source.v2",
                "action_rule.v2",
            ],
            "delivery_profile": "full",
        }))
        contract = result["data"]
        envelope = contract["sceneEnvelope"]
        self.assertEqual(envelope["schemaVersion"], "1.0.0")
        self.assertEqual(envelope["identity"]["key"], "project.management")
        self.assertEqual(envelope["identity"]["organization"], "composite")
        self.assertEqual(envelope["admission"]["mode"], "scene")
        self.assertEqual(result["meta"]["source_type"], "page_orchestration")
        self.assertNotIn("page_orchestration", contract)
        blocks = [
            widget
            for container in contract["layoutContract"]["containerTree"]
            for widget in container.get("widgetList") or []
        ]
        self.assertTrue(blocks)
        self.assertTrue(all(widget["componentConfig"].get("blockType") for widget in blocks))
        self.assertIn("progress", contract["dataContract"]["dataSource"])
