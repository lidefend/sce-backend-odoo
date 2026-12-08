# -*- coding: utf-8 -*-
import json
import threading
import time

from odoo.tests.common import HttpCase, tagged
from .entry_namespace_test_support import configure_test_entry_namespace


def setup_test_entry_namespace(env, entry_namespace="suite-entry"):
    # Batch C: /api traffic is only served through an entry namespace.
    # The suite binds its own database to a dedicated namespace so the
    # test exercises the real guard instead of bypassing it.
    configure_test_entry_namespace(
        env,
        alias=entry_namespace,
        audience="tenant",
        duty_key="ci_suite",
    )
    return entry_namespace


@tagged("post_install", "-at_install", "smoke", "sc_smoke", "smart_core")
class TestIntentSmoke(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.test_login = "smart_core_tester"
        cls.test_password = "pass1234"
        cls.entry_secret = "suite-entry-secret"
        cls.entry_route_version = "suite-route-v1"
        cls.entry_namespace = "suite-entry"
        cls.test_user = cls.env["res.users"].sudo().create({
            "name": "Smart Core Tester",
            "login": cls.test_login,
            "password": cls.test_password,
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        setup_test_entry_namespace(cls.env, cls.entry_namespace)
        cls.env["ir.config_parameter"].sudo().set_param(
            "sc.entry.shared_secret", cls.entry_secret
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "sc.entry.route_version", cls.entry_route_version
        )

    def _json_response(self, response):
        body = response
        for _index in range(3):
            if isinstance(body, (bytes, str)):
                break
            if callable(getattr(body, "json", None)):
                parsed = body.json()
                if isinstance(parsed, dict):
                    return parsed
                body = parsed
            elif hasattr(body, "get_data"):
                body = body.get_data(as_text=True)
            elif hasattr(body, "content"):
                body = body.content
            elif hasattr(body, "text"):
                body = body.text
            elif hasattr(body, "data"):
                body = body.data
            elif hasattr(body, "read"):
                body = body.read()
            else:
                break
        if isinstance(body, bytes):
            body = body.decode("utf-8")
        if isinstance(body, dict):
            return body
        return json.loads(body or "{}")

    def _entry_headers(self):
        return {
            "X-SC-Namespace": self.entry_namespace,
            "X-SC-Audience": "tenant",
            "X-SC-Entry-Secret": self.entry_secret,
            "X-SC-Route-Version": self.entry_route_version,
        }

    def _post_intent(self, payload, headers=None):
        req_headers = {"Content-Type": "application/json"}
        req_headers.update(self._entry_headers())
        if headers:
            req_headers.update(headers)
        # API-contract tests inspect the intent endpoint itself. Following a
        # compatibility redirect into /web/login would replace the API response
        # and cross Odoo test cursors, producing a false HTTP failure.
        resp = self.url_open(
            "/api/v1/intent",
            data=json.dumps(payload),
            headers=req_headers,
            allow_redirects=False,
        )
        return self._json_response(resp)

    def test_anon_login_intent(self):
        payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password, "contract_mode": "compat"},
        }
        data = self._post_intent(
            payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        self.assertTrue(data.get("ok"), data)
        self.assertTrue(data.get("data", {}).get("token"), data)

    def test_anon_login_intent_default_contract_mode(self):
        payload = {
            "intent": "login",
            "params": {
                "login": self.test_login,
                "password": self.test_password,
                "contract_mode": "default",
            },
        }
        data = self._post_intent(
            payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        session = row.get("session") or {}
        self.assertTrue(session.get("token"), data)
        contract = row.get("contract") or {}
        self.assertEqual(contract.get("response_mode"), "default")
        self.assertEqual(contract.get("mode"), "default")
        self.assertEqual(contract.get("contract_version"), "1.0.0")
        self.assertEqual(contract.get("schema_version"), "1.0.0")
        self.assertFalse(bool(contract.get("compat_requested")))
        self.assertTrue(bool(contract.get("compat_enabled")))
        self.assertTrue(bool(contract.get("compat_deprecated")))
        self.assertIn("bootstrap", row)
        bootstrap = row.get("bootstrap") or {}
        allowed_exception_intents = bootstrap.get("allowed_exception_intents") or []
        self.assertIn("session.bootstrap", allowed_exception_intents)
        self.assertIn("scene.health", allowed_exception_intents)
        self.assertIn("entitlement", row)
        self.assertNotIn("token", row)
        self.assertNotIn("system", row)
        self.assertNotIn("groups", (row.get("user") or {}))

    def test_explicit_database_hint_is_refused(self):
        payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password, "contract_mode": "compat"},
        }
        headers = {"Content-Type": "application/json", "X-Anonymous-Intent": "true"}
        headers.update(self._entry_headers())
        resp = self.url_open(
            f"/api/v1/intent?db={self.env.cr.dbname}",
            data=json.dumps(payload),
            headers=headers,
            allow_redirects=False,
        )
        self.assertEqual(resp.status_code, 409)
        data = self._json_response(resp)
        self.assertEqual((data.get("error") or {}).get("code"), "NS_DATABASE_HINT_CONFLICT", data)

    def test_anon_login_intent_compat_disabled_fallbacks_to_default(self):
        self.env["ir.config_parameter"].sudo().set_param("smart_core.login.compat_enabled", "0")
        payload = {
            "intent": "login",
            "params": {
                "login": self.test_login,
                "password": self.test_password,
                "contract_mode": "compat",
            },
        }
        data = self._post_intent(
            payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        contract = row.get("contract") or {}
        self.assertEqual(contract.get("response_mode"), "default")
        self.assertEqual(contract.get("mode"), "default")
        self.assertTrue(bool(contract.get("compat_requested")))
        self.assertFalse(bool(contract.get("compat_enabled")))
        self.assertEqual(contract.get("deprecation_notice"), "compat_mode_disabled_fallback_to_default")
        self.assertNotIn("token", row)
        self.env["ir.config_parameter"].sudo().set_param("smart_core.login.compat_enabled", "1")

    def test_anon_login_intent_debug_contract_mode(self):
        payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password, "contract_mode": "debug"},
        }
        data = self._post_intent(
            payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        self.assertTrue((row.get("session") or {}).get("token"), data)
        self.assertTrue(row.get("token"), data)
        self.assertIn("debug", row)
        self.assertIn("groups", row.get("debug") or {})
        self.assertIn("intents", row.get("debug") or {})
        self.assertNotIn("system", row)

    def test_anon_login_intent_default_without_contract_mode(self):
        payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password},
        }
        data = self._post_intent(
            payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        session = row.get("session") or {}
        self.assertTrue(session.get("token"), data)
        self.assertNotIn("token", row)
        self.assertNotIn("debug", row)

    def test_system_init_intent(self):
        login_payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password},
        }
        login_data = self._post_intent(
            login_payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        login_row = login_data.get("data", {}) or {}
        token = (login_row.get("session") or {}).get("token") or login_row.get("token")
        self.assertTrue(token, login_data)

        payload = {
            "intent": "system.init",
            "params": {
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
            },
        }
        data = self._post_intent(payload, headers={"Authorization": f"Bearer {token}"})
        self.assertTrue(data.get("ok"), data)
        response_meta = data.get("meta") or {}
        self.assertEqual(response_meta.get("contract_version"), "2.0.0")
        self.assertEqual(response_meta.get("schema_version"), "2.0.0")
        self.assertIn("user", data.get("data", {}))
        self.assertNotIn("nav", data.get("data", {}))
        self.assertIn("navigation", data.get("data", {}))
        self.assertIn("intents", data.get("data", {}))
        self.assertNotIn("intents_meta", data.get("data", {}))
        intents = data.get("data", {}).get("intents") or []
        self.assertIsInstance(intents, list)
        self.assertIn("meta.intent_catalog", intents)

        self.assertNotIn("intent_catalog_ref", data.get("data", {}))
        self.assertNotIn("api.data", intents)
        self.assertIn("capabilities", data.get("data", {}))
        self.assertIn("capability_groups", data.get("data", {}))
        self.assertNotIn("init_contract_v1", data.get("data", {}))
        self.assertNotIn("system_init_sections_v1", data.get("data", {}))
        self.assertNotIn("navigation_v1", data.get("data", {}))
        self.assertNotIn("scene_ready_contract_v1", data.get("data", {}))
        navigation = data.get("data", {}).get("navigation") or {}
        self.assertEqual(navigation.get("contract_version"), "2.0.0")
        self.assertEqual(navigation.get("schema_version"), "2.0.0")
        executable_leaves = []

        def collect_executable_leaves(nodes):
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                children = [child for child in node.get("children") or [] if isinstance(child, dict)]
                meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
                if not children and (
                    int(node.get("action_id") or meta.get("action_id") or 0) > 0
                    or isinstance(node.get("entry_target"), dict)
                ):
                    executable_leaves.append(node)
                collect_executable_leaves(children)

        collect_executable_leaves(navigation.get("nav"))
        self.assertIsInstance(navigation.get("nav"), list)
        for node in executable_leaves:
            self.assertTrue(
                str(node.get("route") or "").startswith("/s/"),
                node,
            )
            self.assertIn(
                str(node.get("content_kind") or ""),
                {"designed_scene", "native_delegate"},
                node,
            )
        self.assertNotIn("route_authority_v1", navigation)
        route_authority = navigation.get("route_authority") or {}
        self.assertEqual(route_authority.get("contract_version"), "2.0.0")
        self.assertEqual(route_authority.get("schema_version"), "2.0.0")
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_pairs, published_route_authority
        from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
        # HttpCase requests share the test transaction.  A timed-out background
        # request may still own its cursor after the intent response is received.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and any(
            thread.name.startswith("odoo.service.http.request.")
            for thread in threading.enumerate()
        ):
            time.sleep(0.05)
        self.assertFalse([
            thread.name for thread in threading.enumerate()
            if thread.name.startswith("odoo.service.http.request.")
        ], "HTTP requests must finish before direct ORM authority comparison")
        direct_env = self.test_user.with_user(self.test_user).env
        fresh = EffectiveDeliveryService(direct_env).resolve().route_authority
        direct = published_route_authority(direct_env)
        self.assertEqual(published_pairs(fresh), published_pairs(direct), {"fresh": fresh, "cached": direct})
        self.assertEqual(published_pairs(route_authority), published_pairs(direct))
        if executable_leaves:
            self.assertTrue(any(
                (node.get("entry_target") or {}).get("scene_key") == "workspace.home"
                for node in executable_leaves
            ))
        scene_ready_contract = data.get("data", {}).get("scene_ready_contract") or {}
        self.assertEqual(scene_ready_contract.get("contract_version"), "2.0.0")
        self.assertEqual(scene_ready_contract.get("schema_version"), "2.0.0")
        self.assertTrue(any((row.get("scene") or {}).get("key") == "workspace.home"
                            or row.get("code") == "workspace.home" or row.get("key") == "workspace.home"
                            for row in scene_ready_contract.get("scenes") or []))
        self.assertIn("page_contracts", data.get("data", {}))
        self.assertIn("workspace_home_ref", data.get("data", {}))
        self.assertNotIn("workspace_home", data.get("data", {}))
        workspace_home_ref = data.get("data", {}).get("workspace_home_ref") or {}
        self.assertEqual(str(workspace_home_ref.get("scene_key") or "").strip(), "workspace.home")
        self.assertFalse(bool(workspace_home_ref.get("loaded")))
        page_contracts = data.get("data", {}).get("page_contracts") if isinstance(data.get("data", {}).get("page_contracts"), dict) else {}
        pages = page_contracts.get("pages") if isinstance(page_contracts.get("pages"), dict) else {}
        self.assertIn("home", pages)
        self.assertIn("my_work", pages)
        self.assertIn("workbench", pages)
        default_route = data.get("data", {}).get("default_route") or {}
        if isinstance(default_route, dict):
            self.assertIn("reason", default_route)
            self.assertIn("route", default_route)
            self.assertIn("scene_key", default_route)
            self.assertEqual(str(default_route.get("scene_key") or "").strip(), "workspace.home")
            self.assertEqual(str(default_route.get("route") or "").strip(), "/")
        scene_governance = data.get("data", {}).get("scene_governance") or {}
        self.assertNotIn("scene_governance_v1", data.get("data", {}))
        if scene_governance:
            self.assertIn("surface_mapping", scene_governance)
            mapping = scene_governance.get("surface_mapping") or {}
            self.assertIn("before", mapping)
            self.assertIn("after", mapping)
            self.assertIn("removed", mapping)
            scene_metrics = scene_governance.get("scene_metrics") or {}
            self.assertIn("scene_registry_count", scene_metrics)
            self.assertIn("scene_deliverable_count", scene_metrics)
            self.assertIn("scene_navigable_count", scene_metrics)
            self.assertIn("scene_excluded_count", scene_metrics)
        row = data.get("data", {}) or {}
        role_surface = row.get("role_surface") or {}
        role_surface_code = str(role_surface.get("role_code") or "").strip().lower()
        if role_surface_code:
            page_contracts = row.get("page_contracts") if isinstance(row.get("page_contracts"), dict) else {}
            pages = page_contracts.get("pages") if isinstance(page_contracts.get("pages"), dict) else {}
            home_page = pages.get("home") if isinstance(pages.get("home"), dict) else {}
            home_orchestration = home_page.get("page_orchestration") if isinstance(home_page.get("page_orchestration"), dict) else {}
            home_page_payload = home_orchestration.get("page") if isinstance(home_orchestration.get("page"), dict) else {}
            home_context = home_page_payload.get("context") if isinstance(home_page_payload.get("context"), dict) else {}
            self.assertEqual(str(home_context.get("role_code") or "").strip().lower(), role_surface_code)

            workspace_home = row.get("workspace_home") or {}
            workspace_record = workspace_home.get("record") if isinstance(workspace_home.get("record"), dict) else {}
            hero = workspace_record.get("hero") if isinstance(workspace_record.get("hero"), dict) else {}
            hero_role_code = str(hero.get("role_code") or "").strip().lower()
            if hero_role_code:
                self.assertEqual(hero_role_code, role_surface_code)

            page_orchestration = workspace_home.get("page_orchestration") or {}
            page = page_orchestration.get("page") if isinstance(page_orchestration.get("page"), dict) else {}
            context = page.get("context") if isinstance(page.get("context"), dict) else {}
            context_role_code = str(context.get("role_code") or "").strip().lower()
            if context_role_code:
                self.assertEqual(context_role_code, role_surface_code)

    def _system_init(self, params):
        login_data = self._post_intent(
            {
                "intent": "login",
                "params": {"login": self.test_login, "password": self.test_password},
            },
            headers={"X-Anonymous-Intent": "true"},
        )
        login_row = login_data.get("data", {}) or {}
        token = (login_row.get("session") or {}).get("token") or login_row.get("token")
        self.assertTrue(token, login_data)
        data = self._post_intent(
            {
                "intent": "system.init",
                "params": {
                    "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    **params,
                },
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertTrue(data.get("ok"), data)
        return data.get("data", {}) or {}

    def test_system_init_debug_contract_uses_startup_inspect(self):
        data = self._system_init({"build_mode": "debug"})
        self.assertNotIn("scene_governance", data)
        inspect = data.get("startup_inspect") or {}
        self.assertIsInstance(inspect.get("scene_governance"), dict)

    def test_system_init_hud_contract_keeps_hud_carriers(self):
        data = self._system_init({"contract_mode": "hud"})
        self.assertEqual(data.get("contract_mode"), "hud")
        self.assertIsInstance(data.get("hud"), dict)
        self.assertIsInstance(data.get("scene_diagnostics"), dict)
        self.assertIn("scene_channel_selector", data)
        self.assertIn("scene_channel_source_ref", data)

    def test_system_init_preload_uses_workspace_home_not_legacy_preload(self):
        data = self._system_init({"with_preload": True, "with": ["workspace_home"]})
        self.assertIn("workspace_home", data)
        self.assertNotIn("preload", data)
        self.assertTrue((data.get("workspace_home_ref") or {}).get("loaded"))

    def test_system_init_explicit_preload_mode_loads_workspace_home(self):
        data = self._system_init({"build_mode": "preload"})
        self.assertIn("workspace_home", data)
        self.assertNotIn("preload", data)
        self.assertTrue((data.get("workspace_home_ref") or {}).get("loaded"))

    def test_system_init_with_workspace_home(self):
        login_payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password},
        }
        login_data = self._post_intent(
            login_payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        login_row = login_data.get("data", {}) or {}
        token = (login_row.get("session") or {}).get("token") or login_row.get("token")
        self.assertTrue(token, login_data)

        payload = {
            "intent": "system.init",
            "params": {
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "with": ["workspace_home"],
            },
        }
        data = self._post_intent(payload, headers={"Authorization": f"Bearer {token}"})
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        self.assertNotIn("init_contract_v1", row)
        self.assertNotIn("system_init_sections_v1", row)
        self.assertIn("workspace_home", row)
        self.assertIn("workspace_home_ref", row)
        ref = row.get("workspace_home_ref") or {}
        self.assertTrue(bool(ref.get("loaded")))
        role_surface = row.get("role_surface") if isinstance(row.get("role_surface"), dict) else {}
        role_surface_code = str(role_surface.get("role_code") or "").strip().lower()
        workspace_home = row.get("workspace_home") if isinstance(row.get("workspace_home"), dict) else {}
        workspace_record = workspace_home.get("record") if isinstance(workspace_home.get("record"), dict) else {}
        hero = workspace_record.get("hero") if isinstance(workspace_record.get("hero"), dict) else {}
        self.assertEqual(str(hero.get("role_code") or "").strip().lower(), role_surface_code)
        orchestration = workspace_home.get("page_orchestration") if isinstance(workspace_home.get("page_orchestration"), dict) else {}
        page = orchestration.get("page") if isinstance(orchestration.get("page"), dict) else {}
        page_context = page.get("context") if isinstance(page.get("context"), dict) else {}
        self.assertEqual(str(page_context.get("role_code") or "").strip().lower(), role_surface_code)
        blocks = workspace_home.get("blocks") if isinstance(workspace_home.get("blocks"), list) else []
        self.assertTrue(bool(blocks))
        first_block = blocks[0] if blocks else {}
        self.assertIn("type", first_block)
        self.assertIn("data", first_block)
        self.assertIn("actions", first_block)

        self.assertIsInstance(data.get("data", {}).get("capability_groups"), list)
        capabilities = data.get("data", {}).get("capabilities") or []
        self.assertIsInstance(capabilities, list)
        if capabilities:
            first_cap = capabilities[0]
            self.assertIn("capability_state", first_cap)
            self.assertIn("capability_state_reason", first_cap)
            self.assertIn("delivery_level", first_cap)
            self.assertIn("target_scene_key", first_cap)
            self.assertIn("entry_kind", first_cap)
            self.assertIn(first_cap.get("capability_state"), {"allow", "readonly", "deny", "pending", "coming_soon"})
            self.assertIn(first_cap.get("delivery_level"), {"exclusive", "shared", "placeholder"})
            self.assertIn(first_cap.get("entry_kind"), {"exclusive", "alias"})
        capability_groups = data.get("data", {}).get("capability_groups") or []
        if capability_groups:
            first_group = capability_groups[0]
            self.assertIn("key", first_group)
            self.assertIn("label", first_group)
            self.assertIn("icon", first_group)
            self.assertIn("sequence", first_group)
            self.assertIn("capabilities", first_group)
            self.assertIn("capability_count", first_group)
            self.assertIn("state_counts", first_group)
            self.assertIn("capability_state_counts", first_group)
            self.assertIsInstance(first_group.get("capabilities"), list)
            self.assertIsInstance(first_group.get("state_counts"), dict)
            self.assertIsInstance(first_group.get("capability_state_counts"), dict)
            self.assertEqual(
                int(first_group.get("capability_count") or 0),
                len(first_group.get("capabilities") or []),
            )
        scenes = data.get("data", {}).get("scenes") or []
        self.assertIsInstance(scenes, list)
        if scenes:
            first_scene = scenes[0]
            self.assertIn("scene_meta", first_scene)
            self.assertIn("list_profile", first_scene)
            scene_meta = first_scene.get("scene_meta") or {}
            self.assertIn("purpose", scene_meta)
            self.assertIn("core_action", scene_meta)
            self.assertIn("priority_actions", scene_meta)
            self.assertIn("role_relevance_score", scene_meta)
            list_profile = first_scene.get("list_profile") or {}
            self.assertIn("primary_field", list_profile)
            self.assertIn("status_field", list_profile)
            self.assertIn("urgency_score", list_profile)
            self.assertIn("highlight_rule", list_profile)

    def test_ui_contract_meta_semver_schema(self):
        login_payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password},
        }
        login_data = self._post_intent(
            login_payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        login_row = login_data.get("data", {}) or {}
        token = (login_row.get("session") or {}).get("token") or login_row.get("token")
        self.assertTrue(token, login_data)

        payload = {"intent": "ui.contract", "params": {"op": "nav"}}
        data = self._post_intent(payload, headers={"Authorization": f"Bearer {token}"})
        self.assertTrue(data.get("ok"), data)
        meta = data.get("meta") or {}
        self.assertEqual(meta.get("contract_version"), "1.0.0")
        self.assertEqual(meta.get("schema_version"), "1.0.0")
        self.assertTrue(bool(meta.get("payload_schema_version")))

    def test_meta_intent_catalog_intent(self):
        login_payload = {
            "intent": "login",
            "params": {"login": self.test_login, "password": self.test_password},
        }
        login_data = self._post_intent(
            login_payload,
            headers={"X-Anonymous-Intent": "true"},
        )
        login_row = login_data.get("data", {}) or {}
        token = (login_row.get("session") or {}).get("token") or login_row.get("token")
        self.assertTrue(token, login_data)

        payload = {"intent": "meta.intent_catalog", "params": {}}
        data = self._post_intent(payload, headers={"Authorization": f"Bearer {token}"})
        self.assertTrue(data.get("ok"), data)
        row = data.get("data", {}) or {}
        intents = row.get("intents") or []
        intents_meta = row.get("intents_meta") or {}
        intent_catalog = row.get("intent_catalog") or []
        self.assertIsInstance(intents, list)
        self.assertIsInstance(intents_meta, dict)
        self.assertIsInstance(intent_catalog, list)
        self.assertIn("system.init", intents)
        self.assertIn("ui.contract", intents)
        self.assertIn("api.data", intents)
        self.assertIn("meta.intent_catalog", intents)
        self.assertIn("meta.intent_catalog", intents_meta)
        self.assertEqual((intents_meta.get("system.init") or {}).get("status"), "canonical")
        self.assertEqual((intents_meta.get("system.init") or {}).get("canonical"), "system.init")

        app_init_alias = None
        for item in intent_catalog:
            if isinstance(item, dict) and str(item.get("name") or "") == "app.init":
                app_init_alias = item
                break
        self.assertIsNotNone(app_init_alias)
        self.assertEqual(str((app_init_alias or {}).get("status") or ""), "alias")
        self.assertEqual(str((app_init_alias or {}).get("canonical") or ""), "system.init")
