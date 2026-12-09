from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
MODULE_NAME = "odoo.addons.smart_core.core.system_init_contract_schema"
MODULE_PATH = ROOT / "addons" / "smart_core" / "core" / "system_init_contract_schema.py"


def _load_module():
    for package_name, package_path in (
        ("odoo", ROOT),
        ("odoo.addons", ROOT / "addons"),
        ("odoo.addons.smart_core", ROOT / "addons" / "smart_core"),
        ("odoo.addons.smart_core.core", ROOT / "addons" / "smart_core" / "core"),
    ):
        if package_name not in sys.modules:
            package = types.ModuleType(package_name)
            package.__path__ = [str(package_path)]  # type: ignore[attr-defined]
            sys.modules[package_name] = package
    spec = __import__("importlib.util").util.spec_from_file_location(MODULE_NAME, MODULE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"module spec unavailable: {MODULE_PATH}")
    module = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


target = _load_module()


def base_payload():
    return {
        "product_version": "17.0.0",
        "source_revision": "a" * 40,
        "capabilities": [{
            "key": "system.init",
            "state": "READY",
            "capability_state": "allow",
        }],
        "capability_groups": [],
        "contract_mode": "user",
        "default_route": {"scene_key": "workspace.home", "route": "/"},
        "dictionary_data_meta": {},
        "edition_runtime": {},
        "ext_facts": {},
        "feature_flags": {},
        "init_meta": {},
        "intents": ["system.init"],
        "nav_meta": {},
        "navigation": {
            "contract_version": "2.0.0",
            "schema_version": "2.0.0",
            "source": "system_init.navigation",
            "nav": [],
            "route_authority": {
                "contract_version": "2.0.0",
                "schema_version": "2.0.0",
                "source": "delivery_engine.route_authority",
                "principal_scope": {"user_id": 1, "company_id": 1, "role_code": "system_admin"},
                "primary_actions": [],
                "role_home_actions": [],
                "contextual_actions": [],
                "admin_actions": [],
                "denied_actions": [],
                "menu_containers": [],
            },
            "scenario_surface": {"ok": True, "tree": {"centers": []}},
            "integrity": {
                "visible_action_count": 0,
                "authorized_action_count": 0,
                "missing_authority_count": 0,
            },
        },
        "page_contracts": {},
        "record_context": {},
        "role_surface": {"role_code": "system_admin"},
        "role_surface_map": {},
        "role_surface_provider_meta": {},
        "scene_action_surface_strategy": {},
        "scene_channel": "stable",
        "scene_contract_ref": "stable/LATEST.json",
        "scene_ready_contract": {},
        "scenes": [],
        "user": {"id": 1, "name": "Administrator"},
        "version": {
            "contract_version": "2.0.0",
            "schema_version": "1.0.0",
            "scene_version": "v1",
        },
        "workspace_home_ref": {"loaded": False},
    }


class TestSystemInitContractSchema(unittest.TestCase):
    def validate(self, payload, *, contract_mode="user", build_mode="boot", include_workspace_home=False):
        return target.validate_system_init_data(
            payload,
            contract_mode=contract_mode,
            build_mode=build_mode,
            include_workspace_home=include_workspace_home,
        )

    def test_user_boot_fixture_is_valid(self):
        self.assertEqual(self.validate(base_payload()), [])

    def test_capability_string_carrier_is_rejected(self):
        payload = base_payload()
        payload["capabilities"] = ["system.init"]
        errors = self.validate(payload)
        self.assertTrue(any("$.capabilities[0]" in error for error in errors), errors)

    def test_route_authority_source_is_fixed(self):
        payload = base_payload()
        payload["navigation"]["route_authority"]["source"] = "other"
        errors = self.validate(payload)
        self.assertTrue(any("delivery_engine.route_authority" in error for error in errors), errors)

    def test_scenario_surface_requires_a_successful_tree_contract(self):
        for scenario_surface in (
            {"ok": True},
            {"ok": False, "tree": {"centers": []}},
            {"ok": True, "tree": {"centers": None}},
        ):
            payload = base_payload()
            payload["navigation"]["scenario_surface"] = scenario_surface
            errors = self.validate(payload)
            self.assertTrue(
                any("scenario_surface" in error for error in errors),
                (scenario_surface, errors),
            )

        payload = base_payload()
        payload["navigation"]["scenario_surface"] = {"ok": True, "tree": {"centers": []}}
        self.assertEqual(self.validate(payload), [])

    def test_unknown_top_level_field_fails_closed(self):
        payload = base_payload()
        payload["legacy_scene_version"] = "v1"
        errors = self.validate(payload)
        self.assertTrue(any("Additional properties are not allowed" in error for error in errors), errors)

    def test_user_mode_forbids_hud_fields(self):
        payload = base_payload()
        payload["hud"] = {"trace_id": "trace"}
        errors = self.validate(payload)
        self.assertTrue(any("forbidden in contract_mode=user" in error for error in errors), errors)

    def test_hud_mode_requires_hud_contract(self):
        payload = base_payload()
        payload["contract_mode"] = "hud"
        errors = self.validate(payload, contract_mode="hud")
        self.assertTrue(any("$.hud" in error for error in errors), errors)

    def test_hud_mode_fixture_is_valid(self):
        payload = base_payload()
        payload["navigation"]["scenario_surface"]["nav"] = [{"scene_key": "workspace.home"}]
        payload.update({
            "contract_mode": "hud",
            "hud": {"trace_id": "trace"},
            "scene_diagnostics": {},
            "scene_channel_selector": "env",
            "scene_channel_source_ref": "SCENE_CHANNEL",
        })
        self.assertEqual(self.validate(payload, contract_mode="hud"), [])

    def test_debug_mode_requires_startup_inspect_scene_governance(self):
        payload = base_payload()
        payload["startup_inspect"] = {}
        errors = self.validate(payload, build_mode="debug")
        self.assertTrue(any("$.startup_inspect" in error for error in errors), errors)

    def test_debug_mode_fixture_is_valid(self):
        payload = base_payload()
        payload["startup_inspect"] = {"scene_governance": {}}
        self.assertEqual(self.validate(payload, build_mode="debug"), [])

    def test_debug_and_hud_mode_fixture_is_valid(self):
        payload = base_payload()
        payload.update({
            "contract_mode": "hud",
            "hud": {"trace_id": "trace"},
            "scene_diagnostics": {},
            "scene_channel_selector": "env",
            "scene_channel_source_ref": "SCENE_CHANNEL",
            "startup_inspect": {"scene_governance": {}},
        })
        self.assertEqual(
            self.validate(payload, contract_mode="hud", build_mode="debug"),
            [],
        )

    def test_debug_and_hud_mode_still_requires_hud_carriers(self):
        payload = base_payload()
        payload.update({
            "contract_mode": "hud",
            "startup_inspect": {"scene_governance": {}},
        })
        errors = self.validate(payload, contract_mode="hud", build_mode="debug")
        self.assertTrue(any("$.hud" in error for error in errors), errors)

    def test_preload_requires_workspace_home(self):
        errors = self.validate(base_payload(), build_mode="preload", include_workspace_home=True)
        self.assertTrue(any("workspace_home is required" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
