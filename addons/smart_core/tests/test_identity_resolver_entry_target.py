# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path


SMART_CORE_DIR = Path(__file__).resolve().parents[1]
CONSTRUCTION_CORE_DIR = SMART_CORE_DIR.parent / "smart_construction_core"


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
smart_core_pkg.__path__ = [str(SMART_CORE_DIR)]
utils_pkg = sys.modules.setdefault("odoo.addons.smart_core.utils", types.ModuleType("odoo.addons.smart_core.utils"))
utils_pkg.__path__ = [str(SMART_CORE_DIR / "utils")]
extension_hooks = types.ModuleType("odoo.addons.smart_core.utils.extension_hooks")
extension_hooks.call_extension_hook_first = lambda *args, **kwargs: None
sys.modules["odoo.addons.smart_core.utils.extension_hooks"] = extension_hooks

target = _load_module(
    "odoo.addons.smart_core.identity.identity_resolver",
    SMART_CORE_DIR / "identity" / "identity_resolver.py",
)
construction_policy = _load_module(
    "smart_construction_core_policy_under_test",
    CONSTRUCTION_CORE_DIR / "core_extension_policy_maps.py",
)


class TestIdentityResolverEntryTarget(unittest.TestCase):
    def _construction_resolver(self):
        resolver = target.IdentityResolver()
        resolver._role_groups_explicit = construction_policy.ROLE_GROUPS_EXPLICIT
        resolver._role_groups_capability_fallback = construction_policy.ROLE_GROUPS_CAPABILITY_FALLBACK
        resolver._role_precedence = construction_policy.ROLE_PRECEDENCE
        resolver._role_surface_map = {
            **resolver._role_surface_map,
            **construction_policy.ROLE_SURFACE_OVERRIDES,
        }
        return resolver

    def test_explicit_multi_role_assignments_preserve_union_with_primary_label(self):
        resolver = self._construction_resolver()
        surface = resolver.build_role_surface(
            {
                "smart_construction_core.group_sc_role_business_admin",
                "smart_construction_core.group_sc_role_finance_manager",
            },
            [],
            {"workspace.home", "finance.payment_requests", "projects.list"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_code"], "business_config_admin")
        self.assertEqual(surface["primary_role_code"], "business_config_admin")
        self.assertEqual(surface["role_codes"], ["business_config_admin", "finance"])
        self.assertEqual(surface["role_labels"], ["业务配置管理员", "财务主管"])
        self.assertEqual(surface["role_label"], "业务配置管理员")
        self.assertTrue(surface["multi_role"])
        self.assertEqual(surface["surface_role_codes"], ["business_config_admin", "finance"])

    def test_principal_assignment_controls_identity_without_pruning_effective_roles(self):
        resolver = self._construction_resolver()
        resolver._role_groups_explicit = {
            **resolver._role_groups_explicit,
            "tenant_owner": {
                "smart_construction_core.group_sc_role_tenant_owner",
            },
        }
        resolver._role_precedence = (
            "business_config_admin",
            "tenant_owner",
            "executive",
            "project_member",
        )
        resolver._role_meta = {"tenant_owner": {"label": "老板"}}
        resolver._principal_role_codes = ("tenant_owner",)
        groups = {
            "smart_construction_core.group_sc_role_business_admin",
            "smart_construction_core.group_sc_role_tenant_owner",
            "smart_construction_core.group_sc_role_executive",
            "smart_construction_core.group_sc_role_project_user",
        }
        surface = resolver.build_role_surface(
            groups,
            [],
            {"workspace.home", "projects.list"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_code"], "tenant_owner")
        self.assertEqual(surface["primary_role_code"], "tenant_owner")
        self.assertEqual(surface["role_label"], "老板")
        self.assertEqual(surface["role_labels"], ["老板"])
        self.assertEqual(
            surface["role_codes"],
            [
                "business_config_admin",
                "tenant_owner",
                "executive",
                "project_member",
            ],
        )
        self.assertEqual(
            surface["surface_role_codes"],
            [
                "business_config_admin",
                "tenant_owner",
                "executive",
                "project_member",
            ],
        )
        self.assertTrue(surface["multi_role"])

    def test_multi_role_denials_only_apply_when_every_effective_role_denies(self):
        resolver = self._construction_resolver()
        surface = resolver.build_role_surface(
            {
                "smart_construction_core.group_sc_role_project_manager",
                "smart_construction_core.group_sc_role_finance_manager",
            },
            [],
            {"workspace.home"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_codes"], ["pm", "finance"])
        self.assertNotIn(
            "smart_construction_core.menu_sc_plan",
            surface["menu_blocklist_xmlids"],
        )
        self.assertNotIn(
            "smart_construction_core.menu_sc_project_manage",
            surface["menu_blocklist_xmlids"],
        )

    def test_multi_role_project_manager_keeps_native_project_surface(self):
        resolver = self._construction_resolver()
        surface = resolver.build_role_surface(
            {
                "smart_construction_core.group_sc_role_business_admin",
                "smart_construction_core.group_sc_role_executive",
                "smart_construction_core.group_sc_role_project_user",
            },
            [],
            {"workspace.home", "projects.list"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(
            surface["role_codes"],
            ["business_config_admin", "executive", "project_member"],
        )
        self.assertEqual(surface["surface_role_codes"], ["business_config_admin"])
        self.assertNotIn("projects.intake", surface["scene_candidates"])
        self.assertIn("projects.list", surface["scene_candidates"])

    def test_additive_technical_surface_does_not_impersonate_business_role(self):
        resolver = self._construction_resolver()
        resolver._role_precedence = ("pm", "uat_helper", "finance")
        resolver._role_groups_explicit = {
            **resolver._role_groups_explicit,
            "uat_helper": {"x.group_uat_helper"},
        }
        resolver._role_surface_map = {
            **resolver._role_surface_map,
            "uat_helper": {
                "label": "Technical UAT Helper",
                "identity_role": False,
                "menu_xmlids": ["x.menu_uat_helper"],
            },
        }
        surface = resolver.build_role_surface(
            {
                "smart_construction_core.group_sc_role_project_manager",
                "x.group_uat_helper",
            },
            [],
            {"workspace.home"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )

        self.assertEqual(surface["role_codes"], ["pm"])
        self.assertEqual(surface["surface_role_codes"], ["pm", "uat_helper"])
        self.assertEqual(surface["role_label"], "项目经理")
        self.assertIn("x.menu_uat_helper", surface["menu_xmlids"])

    def test_bootstrap_platform_admin_is_not_restricted(self):
        resolver = target.IdentityResolver()

        surface = resolver.build_role_surface(
            {"smart_core.group_smart_core_admin"},
            [],
            {"workspace.home"},
        )

        self.assertEqual(surface["role_code"], "system_admin")
        self.assertEqual((surface.get("role_evidence") or {}).get("source"), "explicit")
        self.assertTrue(surface["discover_installed_capabilities"])
        self.assertTrue(surface["system_configuration_visible"])
        self.assertFalse(surface["deny_all_navigation"])

    def test_only_smart_core_admin_uses_daily_capability_discovery_surface(self):
        resolver = target.IdentityResolver()
        resolver._role_groups_explicit = construction_policy.ROLE_GROUPS_EXPLICIT
        resolver._role_precedence = construction_policy.ROLE_PRECEDENCE

        smart_admin_surface = resolver.build_role_surface(
            {"smart_core.group_smart_core_admin"},
            [],
            {"workspace.home"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )
        self.assertEqual(smart_admin_surface["role_code"], "system_admin")
        self.assertTrue(smart_admin_surface["discover_installed_capabilities"])
        self.assertTrue(smart_admin_surface["system_configuration_visible"])
        self.assertFalse(smart_admin_surface["deny_all_navigation"])

        break_glass_surface = resolver.build_role_surface(
            {"base.group_system"},
            [],
            {"workspace.home"},
            construction_policy.ROLE_SURFACE_OVERRIDES,
        )
        self.assertEqual(break_glass_surface["role_code"], "restricted")
        self.assertFalse(break_glass_surface["discover_installed_capabilities"])
        self.assertFalse(break_glass_surface["system_configuration_visible"])
        self.assertTrue(break_glass_surface["deny_all_navigation"])

    def test_build_role_surface_exposes_landing_entry_target(self):
        resolver = target.IdentityResolver()
        role_surface = resolver.build_role_surface(set(), [], {"workspace.home"})

        self.assertEqual(role_surface.get("landing_scene_key"), "workspace.home")
        self.assertEqual(role_surface.get("role_code"), "restricted")
        self.assertEqual((role_surface.get("role_evidence") or {}).get("source"), "no_authoritative_role")
        self.assertTrue(role_surface.get("deny_all_navigation"))
        self.assertEqual(((role_surface.get("landing_entry_target") or {}).get("type")), "scene")
        self.assertEqual(((role_surface.get("landing_entry_target") or {}).get("scene_key")), "workspace.home")
        self.assertEqual(((role_surface.get("landing_entry_target") or {}).get("route")), "/s/workspace.home")

    def test_build_role_surface_merges_visible_nav_scene_candidates(self):
        resolver = target.IdentityResolver()
        role_surface = resolver.build_role_surface(
            set(),
            [
                {
                    "menu_id": 314,
                    "children": [],
                    "meta": {
                        "scene_key": "projects.ledger",
                        "route": "/s/projects.ledger?menu_id=314",
                    },
                },
                {
                    "menu_id": 317,
                    "children": [],
                    "entry_target": {
                        "type": "scene",
                        "scene_key": "cost.project_budget",
                        "route": "/s/cost.project_budget?menu_id=317",
                    },
                },
            ],
            {"workspace.home", "projects.ledger", "cost.project_budget"},
        )

        self.assertEqual(role_surface.get("landing_scene_key"), "workspace.home")
        self.assertEqual(
            role_surface.get("scene_candidates"),
            ["workspace.home", "projects.ledger", "cost.project_budget"],
        )

    def test_platform_home_candidate_does_not_require_startup_scene_preload(self):
        resolver = target.IdentityResolver()
        role_surface = resolver.build_role_surface(
            set(),
            [],
            {"projects.ledger"},
        )

        self.assertEqual(role_surface.get("landing_scene_key"), "workspace.home")
        self.assertEqual(role_surface.get("landing_path"), "/s/workspace.home")

    def test_build_role_surface_appends_available_scene_keys_when_nav_lacks_scene_identity(self):
        resolver = target.IdentityResolver()
        role_surface = resolver.build_role_surface(
            set(),
            [
                {
                    "menu_id": 317,
                    "children": [],
                    "meta": {
                        "action_id": 485,
                    },
                },
            ],
            {"workspace.home", "projects.ledger", "cost.project_budget"},
        )

        self.assertEqual(
            role_surface.get("scene_candidates"),
            ["workspace.home", "cost.project_budget", "projects.ledger"],
        )

    def test_landing_always_ends_at_the_platform_safe_surface(self):
        resolver = target.IdentityResolver()

        # A declared candidate the boot payload does not carry must never be
        # selected; the platform-safe landing is the guaranteed terminal target.
        self.assertEqual(
            resolver._pick_landing_scene(["ghost.scene"], {"portal.dashboard"}),
            "workspace.home",
        )
        self.assertEqual(
            resolver._pick_landing_scene([], set()),
            "workspace.home",
        )
        self.assertEqual(
            resolver._pick_landing_scene(["portal.dashboard"], set()),
            "workspace.home",
        )

    def test_declared_landing_order_is_respected_before_the_safe_fallback(self):
        resolver = target.IdentityResolver()

        self.assertEqual(
            resolver._pick_landing_scene(
                ["projects.list", "workspace.home"],
                {"projects.list", "workspace.home"},
            ),
            "projects.list",
        )
        # The platform-safe landing is appended, so a role policy that declares
        # only unavailable scenes still resolves to the platform-safe surface.
        self.assertEqual(
            resolver._pick_landing_scene(["projects.list", "workspace.home"], {"workspace.home"}),
            "workspace.home",
        )
        # A declared platform-safe candidate is not automatically available:
        # an earlier unavailable declaration must not hide a later available one.
        self.assertEqual(
            resolver._pick_landing_scene(
                ["workspace.home", "enterprise.setup"],
                {"enterprise.setup"},
            ),
            "enterprise.setup",
        )

    def test_role_surface_landing_path_is_consistent_with_the_picked_scene(self):
        resolver = target.IdentityResolver()
        resolver._role_surface_map = {
            **resolver._role_surface_map,
            "business_config_admin": {
                "label": "业务配置管理员",
                "landing_scene_candidates": ["projects.list", "workspace.home"],
            },
        }
        resolver._role_groups_explicit = {
            **resolver._role_groups_explicit,
            "pm": {"smart_construction_core.group_sc_cap_business_config_admin"},
        }
        surface = resolver.build_role_surface(
            {"smart_construction_core.group_sc_cap_business_config_admin"},
            [],
            {"workspace.home"},
        )
        self.assertEqual(surface["landing_scene_key"], "workspace.home")
        self.assertEqual(surface["landing_path"], "/s/workspace.home")
        self.assertEqual(
            (surface.get("landing_entry_target") or {}).get("route"),
            "/s/workspace.home",
        )

    def test_unassigned_user_navigation_fails_closed(self):
        resolver = target.IdentityResolver()
        surface = resolver.build_role_surface(set(), [], {"workspace.home"})

        self.assertEqual(
            resolver.filter_nav_for_role_surface(
                [{"xmlid": "x.sensitive", "meta": {"model": "payment.request"}, "children": []}],
                surface,
            ),
            [],
        )

    def test_infer_default_route_from_nav_prefers_scene_entry_target(self):
        resolver = target.IdentityResolver()
        default_route = resolver.infer_default_route_from_nav([
            {
                "menu_id": 202,
                "children": [],
                "meta": {"scene_key": "projects.list", "action_id": 502, "model": "project.project", "record_id": 42},
            }
        ])

        self.assertEqual(default_route.get("scene_key"), "projects.list")
        self.assertEqual(default_route.get("route"), "/s/projects.list")
        self.assertEqual(((default_route.get("entry_target") or {}).get("scene_key")), "projects.list")
        self.assertEqual(((((default_route.get("entry_target") or {}).get("compatibility_refs") or {}).get("menu_id"))), 202)
        self.assertEqual(((((default_route.get("entry_target") or {}).get("record_entry") or {}).get("model"))), "project.project")
        self.assertEqual(((((default_route.get("entry_target") or {}).get("record_entry") or {}).get("record_id"))), 42)


if __name__ == "__main__":
    unittest.main()
