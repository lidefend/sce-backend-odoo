# -*- coding: utf-8 -*-
import ast
from copy import deepcopy
import importlib.util
import json
import os
import sys
import types
import unittest
from pathlib import Path


CORE_DIR = Path(__file__).resolve().parents[1] / "core"


def _load_module(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


sys.modules.setdefault("odoo", types.ModuleType("odoo"))
sys.modules.setdefault("odoo.addons", types.ModuleType("odoo.addons"))
smart_core_pkg = sys.modules.setdefault("odoo.addons.smart_core", types.ModuleType("odoo.addons.smart_core"))
smart_core_pkg.__path__ = [str(CORE_DIR.parent)]
core_pkg = sys.modules.setdefault("odoo.addons.smart_core.core", types.ModuleType("odoo.addons.smart_core.core"))
core_pkg.__path__ = [str(CORE_DIR)]
smart_core_pkg.core = core_pkg
utils_pkg = sys.modules.setdefault("odoo.addons.smart_core.utils", types.ModuleType("odoo.addons.smart_core.utils"))
utils_pkg.__path__ = [str(CORE_DIR.parent / "utils")]
smart_core_pkg.utils = utils_pkg
extension_hooks_stub = types.ModuleType("odoo.addons.smart_core.utils.extension_hooks")
extension_hooks_stub.call_extension_hook_first = lambda *args, **kwargs: None
extension_hooks_stub.call_extension_hook_first_compatible = lambda *args, **kwargs: None
sys.modules["odoo.addons.smart_core.utils.extension_hooks"] = extension_hooks_stub

target = _load_module(
    "odoo.addons.smart_core.core.system_init_payload_builder",
    CORE_DIR / "system_init_payload_builder.py",
)

_load_module("odoo.addons.smart_core.core.source_authority", CORE_DIR / "source_authority.py")
security_pkg = sys.modules.setdefault(
    "odoo.addons.smart_core.security", types.ModuleType("odoo.addons.smart_core.security")
)
security_pkg.__path__ = [str(CORE_DIR.parent / "security")]
smart_core_pkg.security = security_pkg
_load_module(
    "odoo.addons.smart_core.security.platform_admin",
    CORE_DIR.parent / "security" / "platform_admin.py",
)
identity_payload = _load_module(
    "odoo.addons.smart_core.core.system_init_identity_payload",
    CORE_DIR / "system_init_identity_payload.py",
)


class TestExtensionFactConsumption(unittest.TestCase):
    def test_workspace_consumption_and_parameter_isolation(self):
        builder = target.SystemInitPayloadBuilder
        for mode, workspace, expected in [
            ("boot", False, False), ("boot", True, True),
            ("preload", False, True), ("debug", False, True),
        ]:
            with self.subTest(mode=mode, workspace=workspace):
                params = {"company_id": 7, "with": "nav", "include_workspace_collections": not expected}
                before = dict(params)
                context = builder.extension_fact_context(params, build_mode=mode, include_workspace_home=workspace)
                self.assertIsNot(context, params)
                self.assertEqual(params, before)
                self.assertEqual(context["company_id"], 7)
                self.assertEqual(context["with"], "nav")
                self.assertIs(context["include_workspace_collections"], expected)


class TestSystemInitIdentityPayloadDeterminism(unittest.TestCase):
    def test_groups_xmlids_are_emitted_in_stable_order(self):
        user = types.SimpleNamespace(
            id=45, name="Demo", lang="zh_CN", tz="Asia/Shanghai", company_id=None
        )
        groups = {"z.group", "a.group", "m.group"}

        payload = identity_payload.SystemInitIdentityPayload.build(user, groups)

        self.assertEqual(payload["groups_xmlids"], ["a.group", "m.group", "z.group"])
        repeated = identity_payload.SystemInitIdentityPayload.build(
            user, set(reversed(sorted(groups)))
        )
        self.assertEqual(
            json.dumps(payload, sort_keys=True),
            json.dumps(repeated, sort_keys=True),
        )


class TestSystemInitPayloadBuilderSemantics(unittest.TestCase):
    def test_product_identity_is_exposed_without_legacy_section_aliases(self):
        source_revision = "a" * 40
        original = os.environ.get("SC_SOURCE_REVISION")
        os.environ["SC_SOURCE_REVISION"] = source_revision
        try:
            payload = {"role_surface": {}}
            target.SystemInitPayloadBuilder.attach_product_identity(payload)
        finally:
            if original is None:
                os.environ.pop("SC_SOURCE_REVISION", None)
            else:
                os.environ["SC_SOURCE_REVISION"] = original

        expected_version = (Path(__file__).resolve().parents[3] / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(payload["product_version"], expected_version)
        self.assertEqual(payload["source_revision"], source_revision)
        self.assertNotIn("system_init_sections_v1", payload)
        self.assertNotIn("init_contract_v1", payload)

    def test_startup_payload_builder_declares_projection_source(self):
        source = target.SystemInitPayloadBuilder.source_authority_contract()
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {},
                "intents": [],
                "feature_flags": {},
                "role_surface": {},
            }
        )

        self.assertEqual(source.get("kind"), "system_init_startup_payload_projection")
        self.assertTrue(source.get("projection_only"))
        self.assertTrue(source.get("no_business_fact_authority"))
        self.assertEqual(((payload.get("init_meta") or {}).get("source_authority") or {}).get("kind"), source.get("kind"))

    def test_with_preload_string_false_keeps_boot_mode(self):
        mode = target.SystemInitPayloadBuilder.resolve_build_mode({"with_preload": "false"})

        self.assertEqual(mode, target.SystemInitPayloadBuilder.BUILD_MODE_BOOT)

    def test_explicit_preload_mode_keeps_workspace_home_in_startup_projection(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
                "workspace_home_ref": {
                    "intent": "ui.contract",
                    "scene_key": "workspace.home",
                    "loaded": True,
                },
                "workspace_home": {"ops": {"summary": "ready"}},
            },
            params={"build_mode": "preload"},
        )

        self.assertIn("workspace_home", payload)
        self.assertTrue((payload.get("workspace_home_ref") or {}).get("loaded"))

    def test_with_preload_string_false_does_not_embed_workspace_home(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "workspace_home": {"blocks": [{"key": "todo"}]},
            },
            params={"with_preload": "false"},
        )

        self.assertNotIn("workspace_home", payload)

    def test_build_startup_surface_keeps_product_extension_facts(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "ext_facts": {
                    "product": {
                        "bundle": {"profile": {"product_key": "construction.standard"}},
                        "license": {"level": "enterprise"},
                    },
                    "internal_noise": {"hidden": True},
                },
            },
            params={"contract_mode": "user"},
        )

        product = ((payload.get("ext_facts") or {}).get("product") or {})
        self.assertEqual((((product.get("bundle") or {}).get("profile") or {}).get("product_key")), "construction.standard")
        self.assertEqual(((product.get("license") or {}).get("level")), "enterprise")
        self.assertNotIn("internal_noise", payload.get("ext_facts") or {})

    def test_build_startup_surface_keeps_workspace_home_ref(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
                "workspace_home_ref": {
                    "intent": "ui.contract",
                    "scene_key": "workspace.home",
                    "loaded": False,
                },
            }
        )

        workspace_home_ref = payload.get("workspace_home_ref") or {}
        self.assertEqual(workspace_home_ref.get("intent"), "ui.contract")
        self.assertEqual(workspace_home_ref.get("scene_key"), "workspace.home")
        self.assertFalse(bool(workspace_home_ref.get("loaded")))

    def test_build_startup_surface_keeps_action_surface_strategy(self):
        strategy = {
            "default": {"force_primary_keys": ["open_projects"]},
            "by_role": {"pm": {"hide_keys": ["legacy_action"]}},
        }
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "scene_action_surface_strategy": strategy,
            }
        )

        self.assertEqual(payload.get("scene_action_surface_strategy"), strategy)

    def test_build_startup_surface_exposes_capabilities_by_explicit_with_token(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "capabilities": [{"key": "project.board.open"}],
                "capability_groups": [{"key": "projects", "capability_count": 1}],
            },
            params={"with": "capabilities"},
        )

        self.assertEqual(payload.get("capabilities"), [{"key": "project.board.open"}])
        self.assertEqual(payload.get("capability_groups"), [{"key": "projects", "capability_count": 1}])

    def test_build_startup_surface_exposes_product_contract_fields_by_default(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "capabilities": [{"key": "project.board.open"}],
                "capability_groups": [{"key": "projects", "capability_count": 1}],
                "scenes": [{"key": "workspace.home"}],
            },
            params={},
        )

        self.assertEqual(payload.get("capabilities"), [{"key": "project.board.open"}])
        self.assertEqual(payload.get("capability_groups"), [{"key": "projects", "capability_count": 1}])
        self.assertEqual(payload.get("scenes"), [{"key": "workspace.home"}])

    def test_user_response_compacts_capability_group_members_without_losing_counts(self):
        groups = [
            {
                "key": "project_management",
                "label": "项目管理",
                "sequence": 1,
                "capability_count": 2,
                "state_counts": {"READY": 1, "LOCKED": 1, "PREVIEW": 0},
                "capability_state_counts": {
                    "allow": 1,
                    "readonly": 0,
                    "deny": 1,
                    "pending": 0,
                    "coming_soon": 0,
                },
                "capabilities": [
                    {
                        "key": "project.list.open",
                        "label": "项目列表",
                        "state": "READY",
                        "capability_state": "allow",
                        "group_sequence": 1,
                    },
                    {
                        "key": "project.risk.list",
                        "label": "风险清单",
                        "state": "LOCKED",
                        "capability_state": "deny",
                        "group_sequence": 3,
                    },
                ],
            },
            {
                "key": "platform_control",
                "label": "平台控制",
                "sequence": 2,
                "capability_count": 1,
                "state_counts": {"READY": 1, "LOCKED": 0, "PREVIEW": 0},
                "capability_state_counts": {
                    "allow": 1,
                    "readonly": 0,
                    "deny": 0,
                    "pending": 0,
                    "coming_soon": 0,
                },
                "capabilities": [
                    {
                        "key": "platform.health.read",
                        "label": "平台健康",
                        "state": "READY",
                        "capability_state": "allow",
                        "group_sequence": 2,
                    },
                ],
            },
        ]
        original = deepcopy(groups)
        data = {
            "capability_groups": groups,
            "nav_meta": {},
            "edition_runtime": {},
            "navigation": {},
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        self.assertEqual(result["capability_groups"], [
            {
                **{key: value for key, value in groups[0].items() if key != "capabilities"},
                "capabilities": [
                    {"key": "project.list.open", "group_sequence": 1},
                    {"key": "project.risk.list", "group_sequence": 3},
                ],
            },
            {
                **{key: value for key, value in groups[1].items() if key != "capabilities"},
                "capabilities": [
                    {"key": "platform.health.read", "group_sequence": 2},
                ],
            },
        ])
        self.assertEqual(groups, original)

    def test_user_response_respects_license_filtered_member_order(self):
        license_module = _load_module(
            "odoo.addons.smart_license_core.core_extension",
            Path(__file__).resolve().parents[2] / "smart_license_core" / "core_extension.py",
        )
        capability_provider = _load_module(
            "odoo.addons.smart_core.core.capability_provider",
            CORE_DIR / "capability_provider.py",
        )

        class _ConfigParameter:
            def sudo(self):
                return self

            def get_param(self, key, default=None):
                return "community" if key == "sc.license.level" else default

        class _Env(dict):
            def __init__(self):
                super().__init__({"ir.config_parameter": _ConfigParameter()})

        data = {
            "capabilities": [
                {
                    "key": "workspace.home.open",
                    "group_key": "mixed",
                    "group_label": "混合能力",
                    "group_sequence": 1,
                    "state": "READY",
                    "capability_state": "allow",
                },
                {
                    "key": "finance.metrics.operating",
                    "group_key": "mixed",
                    "group_label": "混合能力",
                    "group_sequence": 1,
                    "state": "READY",
                    "capability_state": "allow",
                },
                {
                    "key": "workspace.my_work.open",
                    "group_key": "mixed",
                    "group_label": "混合能力",
                    "group_sequence": 1,
                    "state": "READY",
                    "capability_state": "allow",
                },
            ],
            "capability_groups": [
                {
                    "key": "mixed",
                    "label": "混合能力",
                    "sequence": 1,
                    "capabilities": [
                        {"key": "workspace.home.open", "group_sequence": 1},
                        {"key": "finance.metrics.operating", "group_sequence": 2},
                        {"key": "workspace.my_work.open", "group_sequence": 3},
                    ],
                    "capability_count": 3,
                    "state_counts": {"READY": 3, "LOCKED": 0, "PREVIEW": 0},
                    "capability_state_counts": {
                        "allow": 3,
                        "readonly": 0,
                        "deny": 0,
                        "pending": 0,
                        "coming_soon": 0,
                    },
                },
            ],
            "nav_meta": {},
            "edition_runtime": {},
            "navigation": {},
        }

        license_module.smart_core_extend_system_init(data, _Env(), None)
        data["capability_groups"] = capability_provider.build_capability_groups(
            data["capabilities"]
        )
        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        group = result["capability_groups"][0]
        self.assertEqual(group["capabilities"], [
            {"key": "workspace.home.open", "group_sequence": 1},
            {"key": "workspace.my_work.open", "group_sequence": 2},
        ])
        self.assertEqual(group["capability_count"], 2)
        self.assertEqual(group["state_counts"]["READY"], 2)
        self.assertEqual(group["capability_state_counts"]["allow"], 2)

    def test_user_response_removes_scenario_nav_mirror_and_keeps_centers(self):
        navigation = {
            "nav": [{"menu_id": 10, "action_id": 20, "route": "/s/project.ledger"}],
            "scenario_surface": {
                "nav": [{"menu_id": 10, "action_id": 20, "route": "/s/project.ledger"}],
                "tree": {"centers": []},
                "diagnostics": {"authorized_leaf_count": 0},
            },
            "meta": {},
        }
        original_navigation = deepcopy(navigation)
        data = {
            "capability_groups": [],
            "nav_meta": {},
            "edition_runtime": {},
            "navigation": navigation,
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        self.assertNotIn("nav", result["navigation"]["scenario_surface"])
        self.assertEqual(result["navigation"]["scenario_surface"]["tree"]["centers"], [])
        self.assertEqual(
            result["navigation"]["scenario_surface"]["diagnostics"],
            {"authorized_leaf_count": 0},
        )
        self.assertEqual(
            result["navigation"]["nav"],
            [{"menu_id": 10, "action_id": 20, "route": "/s/project.ledger"}],
        )
        self.assertEqual(navigation, original_navigation)

    def test_non_user_response_keeps_scenario_nav_mirror(self):
        navigation = {
            "scenario_surface": {
                "nav": [{"scene_key": "project.ledger"}],
                "tree": {"centers": []},
            },
        }
        data = {
            "capability_groups": [],
            "nav_meta": {},
            "edition_runtime": {},
            "navigation": navigation,
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="hud",
        )

        self.assertEqual(result["navigation"], navigation)

    def test_user_response_projects_release_gate_consumer_summary_and_reference(self):
        full_gate = {
            "snapshot_id": 12,
            "version": "release-v12",
            "product_key": "construction.standard",
            "page_count": 8,
            "total_page_count": 10,
            "platform_db": "sc_platform_control",
            "menu_release_states": {"menu.a": "released"},
            "product_centers": [{"key": "center.a"}],
            "entry_centers": {"menu.a": {"key": "center.a"}},
            "applied": True,
            "reason": "OK",
            "fingerprint": "f" * 64,
            "source": "released_snapshot",
            "kept_leaf_count": 7,
        }
        nav_meta_source = {
            "nav_source": "navigation",
            "platform_release_gate": full_gate,
        }
        edition_runtime_source = {
            "effective": {"product_key": "construction.standard"},
            "diagnostics": {"platform_release_gate": dict(full_gate)},
        }
        navigation_source = {"meta": {"platform_release_gate": dict(full_gate)}}
        original_nav_meta = deepcopy(nav_meta_source)
        original_edition_runtime = deepcopy(edition_runtime_source)
        original_navigation = deepcopy(navigation_source)
        data = {
            "capability_groups": [],
            "nav_meta": nav_meta_source,
            "edition_runtime": edition_runtime_source,
            "navigation": navigation_source,
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        expected_summary = {
            "source": "released_snapshot",
            "applied": True,
            "reason": "OK",
            "product_key": "construction.standard",
            "snapshot_id": 12,
            "version": "release-v12",
            "page_count": 8,
            "total_page_count": 10,
            "fingerprint": "f" * 64,
        }
        self.assertEqual(result["nav_meta"]["platform_release_gate"], expected_summary)
        self.assertEqual(
            result["navigation"]["meta"]["platform_release_gate"],
            {**expected_summary, "kept_leaf_count": 7},
        )
        self.assertEqual(result["edition_runtime"]["diagnostics"]["platform_release_gate"], {
            "source": "system_init.nav_meta.platform_release_gate",
            "product_key": "construction.standard",
            "snapshot_id": 12,
            "version": "release-v12",
        })
        for value in (
            result["nav_meta"]["platform_release_gate"],
            result["navigation"]["meta"]["platform_release_gate"],
            result["edition_runtime"]["diagnostics"]["platform_release_gate"],
        ):
            self.assertNotIn("product_centers", value)
            self.assertNotIn("entry_centers", value)
            self.assertNotIn("menu_release_states", value)
        self.assertEqual(nav_meta_source, original_nav_meta)
        self.assertEqual(edition_runtime_source, original_edition_runtime)
        self.assertEqual(navigation_source, original_navigation)

    def test_release_gate_falls_back_to_diagnostics_for_platform_minimum(self):
        diagnostic_gate = {
            "snapshot_id": 24,
            "version": "release-v24",
            "product_key": "construction.standard",
            "page_count": 12,
            "total_page_count": 12,
            "applied": True,
            "reason": "OK",
            "fingerprint": "d" * 64,
        }
        edition_runtime_source = {
            "effective": {"product_key": "construction.standard"},
            "diagnostics": {"platform_release_gate": diagnostic_gate},
        }
        original_edition_runtime = deepcopy(edition_runtime_source)
        data = {
            "capability_groups": [],
            "nav_meta": {
                "nav_source": "platform_minimum_surface",
                "platform_minimum_surface": True,
            },
            "edition_runtime": edition_runtime_source,
            "navigation": {"meta": {}},
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        expected_summary = {
            "source": "",
            "applied": True,
            "reason": "OK",
            "product_key": "construction.standard",
            "snapshot_id": 24,
            "version": "release-v24",
            "page_count": 12,
            "total_page_count": 12,
            "fingerprint": "d" * 64,
        }
        self.assertEqual(result["nav_meta"]["platform_release_gate"], expected_summary)
        self.assertEqual(
            result["edition_runtime"]["diagnostics"]["platform_release_gate"],
            {
                "source": "system_init.nav_meta.platform_release_gate",
                "product_key": "construction.standard",
                "snapshot_id": 24,
                "version": "release-v24",
            },
        )
        self.assertEqual(edition_runtime_source, original_edition_runtime)

    def test_release_gate_reference_is_not_fabricated_without_a_fact(self):
        data = {
            "capability_groups": [],
            "nav_meta": {
                "nav_source": "platform_minimum_surface",
                "platform_minimum_surface": True,
            },
            "edition_runtime": {
                "diagnostics": {"platform_release_gate": {}},
            },
            "navigation": {"meta": {}},
        }

        result = target.SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode="user",
        )

        self.assertNotIn("platform_release_gate", result["nav_meta"])
        self.assertEqual(
            result["edition_runtime"]["diagnostics"]["platform_release_gate"],
            {},
        )

    def test_build_startup_surface_exposes_scenes_by_explicit_with_token(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "scenes": [{"key": "workspace.home"}],
            },
            params={"with": "scenes"},
        )

        self.assertEqual(payload.get("scenes"), [{"key": "workspace.home"}])

    def test_build_startup_surface_exposes_role_surface_map(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"role_code": "owner", "landing_scene_key": "workspace.home"},
                "role_surface_map": {
                    "owner": {"role_code": "owner", "role_label": "普通员工"},
                    "executive": {"role_code": "executive", "role_label": "管理层"},
                },
                "role_surface_provider_meta": {"selected_provider": "smart_construction_core"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
            }
        )

        role_surface_map = payload.get("role_surface_map") or {}
        self.assertIn("owner", role_surface_map)
        self.assertIn("executive", role_surface_map)
        self.assertEqual((payload.get("role_surface_provider_meta") or {}).get("selected_provider"), "smart_construction_core")

    def test_error_declaration_survives_actual_startup_projection(self):
        from odoo.addons.smart_core.core.page_contracts_builder import build_page_contracts, build_public_auth_page_contracts
        pages = build_page_contracts({})
        projected = target.SystemInitPayloadBuilder.build_startup_surface({
            "user": {"id": 1}, "nav": [], "nav_meta": {}, "intents": [],
            "feature_flags": {}, "default_route": {"scene_key": "workspace.home"},
            "role_surface": {"landing_scene_key": "workspace.home"},
            "contract_version": "1.0.0", "schema_version": "1.0.0", "scene_version": "v1",
            "page_contracts": pages,
        })
        self.assertEqual(projected["page_contracts"]["error_states"], pages["error_states"])
        self.assertEqual(build_public_auth_page_contracts()["error_states"], pages["error_states"])
        self.assertNotIn("login", projected["page_contracts"]["pages"])
        no_pages = target.SystemInitPayloadBuilder._build_minimal_page_contracts({"page_contracts": {"pages": {}, "error_states": pages["error_states"]}})
        self.assertEqual(no_pages["error_states"], pages["error_states"])
        self.assertEqual(no_pages["pages"], {})
        self.assertTrue(build_public_auth_page_contracts()["pages"]["login"]["texts"]["session_expired_notice"])

    def test_build_startup_surface_keeps_default_page_contracts_only(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
                "page_contracts": {
                    "schema_version": "v1",
                    "contract_version": "page_contracts_v1",
                    "pages": {
                        "home": {"schema_version": "v1", "texts": {"title": "工作台"}},
                        "my_work": {"schema_version": "v1", "texts": {"title": "我的工作"}},
                        "workbench": {"schema_version": "v1", "texts": {"title": "工作台诊断"}},
                        "action": {"schema_version": "v1", "texts": {"title": "动作页"}},
                        "platform_capability_explorer": {"schema_version": "v1", "texts": {"title": "平台能力浏览器"}},
                        "business_config": {"schema_version": "v1", "texts": {"title": "业务配置工作台"}},
                        "menu_config": {"schema_version": "v1", "texts": {"title": "菜单配置"}},
                    },
                },
            }
        )

        page_contracts = payload.get("page_contracts") or {}
        pages = page_contracts.get("pages") or {}
        self.assertEqual(page_contracts.get("schema_version"), "v1")
        self.assertEqual(page_contracts.get("contract_version"), "page_contracts_v1")
        self.assertEqual(
            set(pages.keys()),
            {
                "home", "my_work", "workbench", "platform_capability_explorer",
                "business_config", "menu_config",
            },
        )
        self.assertNotIn("action", pages)
        default_route = payload.get("default_route") or {}
        self.assertEqual(default_route.get("scene_key"), "workspace.home")
        self.assertEqual(default_route.get("route"), "/")
        self.assertEqual(default_route.get("reason"), "workspace_home_default")
        self.assertEqual(((default_route.get("entry_target") or {}).get("scene_key")), "workspace.home")
        workspace_home_ref = payload.get("workspace_home_ref") or {}
        self.assertEqual(workspace_home_ref.get("scene_key"), "workspace.home")

    def test_home_page_projection_preserves_effective_business_landing(self):
        route = {"scene_key": "enterprise.setup", "route": "/s/enterprise.setup", "reason": "effective_delivery"}
        payload = target.SystemInitPayloadBuilder.build_startup_surface({
            "user": {"id": 1}, "nav": [], "nav_meta": {}, "default_route": route,
            "intents": [], "feature_flags": {},
            "role_surface": {"landing_scene_key": "enterprise.setup", "landing_path": route["route"]},
            "workspace_home_ref": {"intent": "ui.contract", "scene_key": "enterprise.setup"},
            "page_contracts": {"pages": {"home": {"schema_version": "v1"}}},
        })
        self.assertEqual(payload["default_route"]["scene_key"], "enterprise.setup")
        self.assertEqual(payload["default_route"]["route"], route["route"])
        self.assertEqual(payload["default_route"]["reason"], "effective_delivery")
        self.assertEqual(payload["workspace_home_ref"]["scene_key"], "enterprise.setup")
        self.assertIn("enterprise.setup", target.SystemInitPayloadBuilder.resolve_startup_scene_subset(payload))

    def test_effective_home_preserves_root_path_compatibility(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface({
            "user": {"id": 1}, "nav": [], "nav_meta": {},
            "default_route": {"scene_key": "workspace.home", "route": "/s/workspace.home", "reason": "effective_delivery"},
            "intents": [], "feature_flags": {}, "role_surface": {"landing_scene_key": "workspace.home"},
            "page_contracts": {"pages": {"home": {"schema_version": "v1"}}},
        })
        self.assertEqual(payload["default_route"]["route"], "/")
        self.assertEqual(payload["default_route"]["scene_key"], "workspace.home")

    def test_build_startup_surface_keeps_platform_minimum_default_route_reason(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [{"scene_key": "workspace.home"}],
                "nav_meta": {"platform_minimum_surface": True, "nav_source": "platform_minimum_surface"},
                "default_route": {
                    "scene_key": "workspace.home",
                    "route": "/",
                    "reason": "platform_minimum_surface",
                },
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "page_contracts": {
                    "pages": {
                        "home": {"schema_version": "v1", "texts": {"title": "工作台"}},
                    },
                },
            }
        )

        default_route = payload.get("default_route") or {}
        self.assertEqual(default_route.get("scene_key"), "workspace.home")
        self.assertEqual(default_route.get("reason"), "platform_minimum_surface")
        self.assertEqual(((default_route.get("entry_target") or {}).get("scene_key")), "workspace.home")

    def test_build_startup_surface_includes_workspace_home_when_requested_via_with(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [],
                "nav_meta": {},
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
                "page_contracts": {
                    "pages": {
                        "home": {"schema_version": "v1", "texts": {"title": "工作台"}},
                    },
                },
                "workspace_home_ref": {
                    "intent": "ui.contract",
                    "scene_key": "workspace.home",
                    "loaded": True,
                },
                "workspace_home": {
                    "layout": {"sections": [{"key": "scene_groups", "enabled": True}]},
                    "ops": {"summary": "ready"},
                },
            },
            params={"with": ["workspace_home"]},
        )

        self.assertIn("workspace_home", payload)
        workspace_home = payload.get("workspace_home") or {}
        self.assertEqual(((workspace_home.get("ops") or {}).get("summary")), "ready")

    def test_build_startup_surface_preserves_runtime_semantics(self):
        payload = target.SystemInitPayloadBuilder.build_startup_surface(
            {
                "user": {"id": 1},
                "nav": [
                    {
                        "key": "menu:202",
                        "menu_id": 202,
                        "label": "项目列表",
                        "children": [],
                        "meta": {
                            "scene_key": "projects.list",
                            "action_id": 502,
                            "model": "project.project",
                            "record_id": 42,
                        },
                    }
                ],
                "nav_meta": {
                    "nav_source": "scene_contract",
                    "semantic_scene_key": "workspace.home",
                    "semantic_source_view": "kanban",
                    "semantic_view_type": "kanban",
                },
                "default_route": {"scene_key": "workspace.home"},
                "intents": [],
                "feature_flags": {},
                "role_surface": {"landing_scene_key": "workspace.home", "landing_path": "/s/workspace.home"},
                "contract_version": "1.0.0",
                "schema_version": "1.0.0",
                "scene_version": "v1",
                "semantic_runtime": {
                    "scene_key": "workspace.home",
                    "view_type": "kanban",
                    "semantic_view": {"source_view": "kanban"},
                    "semantic_page": {"kanban_semantics": {"lane_count": 3}},
                    "parser_semantic_surface": {"parser_contract": {"view_type": "kanban"}},
                    "search_surface": {
                        "filters": [{"name": "mine", "string": "我的"}],
                        "searchpanel": [{"name": "stage_id", "string": "阶段"}],
                        "default_state": {
                            "filters": [{"key": "mine", "label": "我的", "kind": "filter"}],
                        },
                        "mode": "faceted",
                    },
                    "permission_surface": {
                        "visible": True,
                        "allowed": False,
                        "reason_code": "missing_capability",
                        "required_capabilities": ["project.write"],
                    },
                    "workflow_surface": {
                        "state_field": "state",
                        "states": [{"key": "draft"}],
                    },
                    "validation_surface": {
                        "required_fields": ["name"],
                        "field_rules": [{"field": "name", "rule": "required"}],
                    },
                    "debug_blob": {"drop_me": True},
                },
                "released_scene_semantic_surface": {
                    "scene_key": "workspace.home",
                    "page_surface": {"view_type": "kanban", "semantic_view": {"source_view": "kanban"}},
                    "parser_semantic_surface": {"parser_contract": {"view_type": "kanban"}},
                    "search_surface": {"mode": "faceted", "searchpanel": [{"name": "stage_id", "string": "阶段"}]},
                    "permission_surface": {"allowed": False, "reason_code": "missing_capability"},
                    "workflow_surface": {"state_field": "state"},
                    "validation_surface": {"required_fields": ["name"]},
                    "debug_blob": {"drop_me": True},
                },
                "scene_ready_contract": {
                    "contract_version": "v1",
                    "scene_channel": "portal",
                    "scenes": [
                        {
                            "scene": {"key": "workspace.home"},
                            "page": {"context": {"scene_key": "workspace.home"}},
                            "parser_semantic_surface": {"parser_contract": {"view_type": "kanban"}},
                            "semantic_view": {"source_view": "kanban"},
                            "semantic_page": {"kanban_semantics": {"lane_count": 3}},
                            "view_type": "kanban",
                            "search_surface": {
                                "filters": [{"name": "mine", "string": "我的"}],
                                "searchpanel": [{"name": "stage_id", "string": "阶段"}],
                                "default_state": {
                                    "filters": [{"key": "mine", "label": "我的", "kind": "filter"}],
                                },
                                "mode": "faceted",
                            },
                            "list_surface": {
                                "columns": [{"field": "name", "label": "项目名称"}],
                                "default_sort": {"raw": "write_date desc", "display_label": "更新时间 降序"},
                                "available_view_modes": [{"key": "tree", "label": "列表"}],
                                "default_mode": "tree",
                            },
                            "form_surface": {
                                "layout": [{"type": "sheet", "children": [{"type": "field", "name": "name"}]}],
                                "header_actions": [{"key": "save", "label": "保存"}],
                                "stat_actions": [{"key": "stat_tasks", "label": "任务"}],
                                "relation_fields": [{"field": "task_ids", "takeover_hint": "frontend"}],
                                "field_behavior_map": {"name": {"readonly": False}},
                                "flags": {"has_statusbar": True, "layout_section_count": 1}
                            },
                            "optimization_composition": {
                                "toolbar_sections": [
                                    {"key": "search", "kind": "search", "priority": 10, "visible": True}
                                ],
                                "active_conditions": {
                                    "visible": True,
                                    "include": ["route_preset", "search_term", "sort"],
                                    "merge_rules": {"route_preset_overrides_search_term": True}
                                },
                                "high_frequency_filters": [
                                    {"key": "mine"}
                                ],
                                "advanced_filters": {
                                    "visible": True,
                                    "collapsible": True,
                                    "default_open": False,
                                    "source": {
                                        "include_remaining_filters": True,
                                        "include_searchpanel": True,
                                        "include_saved_filters": False
                                    }
                                }
                            },
                            "action_surface": {
                                "primary_actions": ["open"],
                                "groups": [{"key": "list_actions", "actions": ["open"]}],
                                "selection_mode": "multi",
                                "counts": {"total": 1, "primary": 1, "groups": 1},
                                "batch_capabilities": {
                                    "can_delete": True,
                                    "can_archive": True,
                                    "can_activate": True,
                                    "selection_required": True,
                                    "native_basis": {"has_active_field": True},
                                },
                            },
                            "permission_surface": {
                                "visible": True,
                                "allowed": False,
                                "reason_code": "missing_capability",
                                "required_capabilities": ["project.write"],
                            },
                            "workflow_surface": {
                                "state_field": "state",
                                "states": [{"key": "draft"}],
                                "transitions": [{"key": "submit"}],
                            },
                            "validation_surface": {
                                "required_fields": ["name"],
                                "field_rules": [{"field": "name", "rule": "required"}],
                            },
                            "target": {"route": "/my-work"},
                        }
                    ],
                    "meta": {"generated_by": "test"},
                },
            }
        )

        self.assertEqual((payload.get("semantic_runtime") or {}).get("view_type"), "kanban")
        self.assertEqual(((payload.get("default_route") or {}).get("entry_target") or {}).get("scene_key"), "workspace.home")
        self.assertEqual(((payload.get("role_surface") or {}).get("landing_entry_target") or {}).get("scene_key"), "workspace.home")
        nav_leaf = ((payload.get("nav") or [])[0] or {})
        self.assertEqual(((nav_leaf.get("entry_target") or {}).get("scene_key")), "projects.list")
        self.assertEqual((((nav_leaf.get("entry_target") or {}).get("compatibility_refs") or {}).get("action_id")), 502)
        self.assertEqual((((nav_leaf.get("entry_target") or {}).get("record_entry") or {}).get("model")), "project.project")
        self.assertEqual((((nav_leaf.get("entry_target") or {}).get("record_entry") or {}).get("record_id")), 42)
        self.assertEqual(((payload.get("semantic_runtime") or {}).get("search_surface") or {}).get("mode"), "faceted")
        self.assertEqual(((((payload.get("semantic_runtime") or {}).get("search_surface") or {}).get("default_state") or {}).get("filters") or [])[0].get("key"), "mine")
        self.assertEqual(((payload.get("semantic_runtime") or {}).get("permission_surface") or {}).get("reason_code"), "missing_capability")
        self.assertEqual(((payload.get("semantic_runtime") or {}).get("workflow_surface") or {}).get("state_field"), "state")
        self.assertEqual((((payload.get("semantic_runtime") or {}).get("validation_surface") or {}).get("required_fields") or [])[0], "name")
        self.assertNotIn("debug_blob", payload.get("semantic_runtime") or {})
        self.assertEqual(((payload.get("nav_meta") or {}).get("semantic_source_view")), "kanban")
        self.assertEqual(((payload.get("released_scene_semantic_surface") or {}).get("search_surface") or {}).get("mode"), "faceted")
        self.assertEqual(((payload.get("released_scene_semantic_surface") or {}).get("permission_surface") or {}).get("reason_code"), "missing_capability")
        self.assertNotIn("debug_blob", payload.get("released_scene_semantic_surface") or {})
        scene = ((payload.get("scene_ready_contract") or {}).get("scenes") or [])[0]
        self.assertEqual(scene.get("view_type"), "kanban")
        self.assertIn("parser_semantic_surface", scene)
        self.assertEqual(((scene.get("search_surface") or {}).get("mode")), "faceted")
        self.assertEqual((((scene.get("search_surface") or {}).get("searchpanel") or [])[0].get("name")), "stage_id")
        self.assertEqual(((((scene.get("search_surface") or {}).get("default_state") or {}).get("filters") or [])[0].get("key")), "mine")
        self.assertEqual((((scene.get("list_surface") or {}).get("columns") or [])[0].get("field")), "name")
        self.assertEqual((((scene.get("list_surface") or {}).get("default_sort") or {}).get("display_label")), "更新时间 降序")
        self.assertEqual((((scene.get("list_surface") or {}).get("available_view_modes") or [])[0].get("key")), "tree")
        self.assertEqual((((scene.get("form_surface") or {}).get("header_actions") or [])[0].get("key")), "save")
        self.assertTrue(((scene.get("form_surface") or {}).get("flags") or {}).get("has_statusbar"))
        self.assertEqual((((scene.get("optimization_composition") or {}).get("toolbar_sections") or [])[0].get("key")), "search")
        self.assertEqual(((((scene.get("optimization_composition") or {}).get("high_frequency_filters") or [])[0]).get("key")), "mine")
        self.assertTrue((((scene.get("optimization_composition") or {}).get("advanced_filters") or {}).get("collapsible")))
        self.assertTrue((((scene.get("action_surface") or {}).get("batch_capabilities") or {}).get("can_archive")))
        self.assertTrue((((scene.get("action_surface") or {}).get("batch_capabilities") or {}).get("selection_required")))
        self.assertEqual(((scene.get("permission_surface") or {}).get("reason_code")), "missing_capability")
        self.assertEqual((((scene.get("permission_surface") or {}).get("required_capabilities") or [])[0]), "project.write")
        self.assertEqual(((scene.get("workflow_surface") or {}).get("state_field")), "state")
        self.assertEqual((((scene.get("workflow_surface") or {}).get("states") or [])[0].get("key")), "draft")
        self.assertEqual((((scene.get("validation_surface") or {}).get("required_fields") or [])[0]), "name")
        self.assertEqual((((scene.get("validation_surface") or {}).get("field_rules") or [])[0].get("field")), "name")

    def test_minimal_scene_ready_contract_preserves_delivery_handoff_surface(self):
        payload = target.SystemInitPayloadBuilder._build_minimal_scene_ready_contract(
            {
                "scenes": [
                    {
                        "scene": {"key": "contract.center", "title": "合同中心"},
                        "page": {"route": "/s/contract.center"},
                        "guidance": {"title": "合同中心", "message": "先进入合同中心场景总览。"},
                        "primary_action": {"route": "/s/contract.center", "label": "进入合同中心"},
                        "fallback_strategy": {"type": "native_menu_compat"},
                        "next_scene": "contracts.workspace",
                        "next_scene_route": "/s/contracts.workspace",
                        "delivery_handoff": {
                            "family": "contracts",
                            "final_scene": "contract.center",
                        },
                        "runtime_handoff_surface": {
                            "family": "contracts",
                            "final_scene": "contract.center",
                        },
                        "product_delivery_surface": {
                            "family": "contracts",
                            "delivery_mode": "direct_delivery",
                        },
                    }
                ]
            }
        )

        scene = ((payload.get("scenes") or [])[0] or {})
        self.assertEqual(((scene.get("guidance") or {}).get("title")), "合同中心")
        self.assertEqual(((scene.get("primary_action") or {}).get("route")), "/s/contract.center")
        self.assertEqual(((scene.get("fallback_strategy") or {}).get("type")), "native_menu_compat")
        self.assertEqual(scene.get("next_scene"), "contracts.workspace")
        self.assertEqual(((scene.get("delivery_handoff") or {}).get("family")), "contracts")
        self.assertEqual(((scene.get("runtime_handoff_surface") or {}).get("family")), "contracts")
        self.assertEqual(((scene.get("product_delivery_surface") or {}).get("delivery_mode")), "direct_delivery")

    def test_minimal_scene_ready_contract_preserves_gate_meta(self):
        payload = target.SystemInitPayloadBuilder._build_minimal_scene_ready_contract(
            {
                "scenes": [
                    {
                        "scene": {"key": "projects.list", "title": "项目列表"},
                        "page": {"route": "/s/projects.list"},
                        "scene_blocks": [
                            {
                                "key": "projects.list.toolbar",
                                "kind": "toolbar",
                                "title": "工具栏",
                            }
                        ],
                        "meta": {
                            "target": {"route": "/s/projects.list"},
                            "ui_base_contract_source": {"kind": "asset", "asset_id": 12},
                            "compile_verdict": {
                                "ok": True,
                                "grammar_ok": True,
                                "semantic_ok": True,
                                "base_contract_bound": True,
                            },
                        },
                    }
                ],
                "meta": {
                    "generated_by": "test",
                    "scene_count": 1,
                    "mode": "dual_track",
                    "base_contract_bound_scene_count": 1,
                    "compile_issue_scene_count": 0,
                },
            }
        )

        scene = ((payload.get("scenes") or [])[0] or {})
        self.assertEqual(((scene.get("scene_blocks") or [])[0] or {}).get("kind"), "toolbar")
        self.assertTrue(((scene.get("meta") or {}).get("compile_verdict") or {}).get("base_contract_bound"))
        self.assertEqual(((payload.get("meta") or {}).get("base_contract_bound_scene_count")), 1)
        self.assertEqual(((payload.get("meta") or {}).get("compile_issue_scene_count")), 0)

    def test_minimal_scene_ready_contract_preserves_scene_blocks_by_view(self):
        payload = target.SystemInitPayloadBuilder._build_minimal_scene_ready_contract(
            {
                "scenes": [
                    {
                        "scene": {"key": "projects.universal", "title": "项目通用"},
                        "page": {"route": "/s/projects.universal"},
                        "scene_blocks_by_view": {
                            "list": [
                                {"key": "projects.universal.list", "kind": "list_view", "title": "列表"},
                            ],
                            "form": [
                                {"key": "projects.universal.form", "kind": "body", "title": "表单"},
                            ],
                            "kanban": [
                                {"key": "projects.universal.kanban", "kind": "kanban_board", "title": "看板"},
                            ],
                        },
                        "view_orchestration_contract": {
                            "schema_version": "2.0.0",
                            "scene_key": "projects.universal",
                            "views": {
                                "list": {"sections": [{"key": "projects.universal.shell", "kind": "page_shell"}]},
                            },
                        },
                    }
                ]
            }
        )
        scene = ((payload.get("scenes") or [])[0] or {})
        blocks_by_view = scene.get("scene_blocks_by_view") or {}
        self.assertEqual(((((blocks_by_view.get("list") or [])[0]) or {}).get("kind")), "list_view")
        self.assertEqual(((((blocks_by_view.get("form") or [])[0]) or {}).get("kind")), "body")
        self.assertEqual(((((blocks_by_view.get("kanban") or [])[0]) or {}).get("kind")), "kanban_board")
        self.assertEqual(((scene.get("view_orchestration_contract") or {}).get("schema_version")), "2.0.0")


class TestRetiredCategoryNavigationIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the shipped projection and its shipped text normalizer without
        # importing the unrelated system.init environment/dispatch machinery.
        namespace = {}
        for relative, symbol in (
            ('delivery/effective_delivery_inputs.py', '_text'),
            ('handlers/system_init.py', '_dedupe_nav_siblings_by_identity'),
        ):
            path = CORE_DIR.parent / relative
            tree = ast.parse(path.read_text())
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == symbol)
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
        cls.project = staticmethod(namespace['_dedupe_nav_siblings_by_identity'])

    def test_retired_metadata_cannot_split_one_declared_entry_identity(self):
        entries = [
            {'menu_id': 1, 'label': 'Entry', 'model': 'x.document',
             'meta': {'entry_intent': 'open', 'default_business_category_code': 'retired-a'}},
            {'menu_id': 2, 'label': 'Entry', 'model': 'x.document',
             'meta': {'entry_intent': 'open', 'default_business_category_code': 'retired-b'}},
        ]
        original = deepcopy(entries)
        result = self.project(entries)
        self.assertEqual(1, len(result))
        self.assertEqual(original, entries)

    def test_distinct_declared_entry_intents_are_preserved(self):
        entries = [{'label': 'Entry', 'model': 'x.document', 'meta': {'entry_intent': intent}}
                   for intent in ('open', 'create')]
        self.assertEqual(entries, self.project(entries))

    def test_native_menu_identity_remains_distinct_without_semantic_override(self):
        entries = [{'menu_id': identity, 'label': 'Entry', 'model': 'x.document'}
                   for identity in (1, 2)]
        self.assertEqual(entries, self.project(entries))


if __name__ == "__main__":
    unittest.main()
