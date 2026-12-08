# -*- coding: utf-8 -*-
from pathlib import Path
import unittest


class TestSystemInitFinalRouteAuthorityStatic(unittest.TestCase):
    def test_configuration_actions_declare_web_surface_entry_targets(self):
        root = Path(__file__).resolve().parents[3]
        business = (
            root
            / "addons"
            / "smart_construction_core"
            / "views"
            / "support"
            / "business_config_workbench_views.xml"
        ).read_text(encoding="utf-8")
        self.assertIn("'sc_web_surface': 'business_config'", business)
        self.assertNotIn("sc_web_route", business)
        menu = (
            root / "addons" / "smart_core" / "views" / "ui_menu_config_policy_views.xml"
        ).read_text(encoding="utf-8")
        self.assertIn("'sc_web_surface': 'menu_config'", menu)
        self.assertNotIn("sc_web_route", menu)

    def test_single_navigation_contract_owns_tree_and_route_authority(self):
        system_init = (
            Path(__file__).resolve().parents[1] / "handlers" / "system_init.py"
        ).read_text(encoding="utf-8")
        compiler = (
            Path(__file__).resolve().parents[1]
            / "delivery"
            / "navigation_contract_compiler.py"
        ).read_text(encoding="utf-8")
        delivery = (
            Path(__file__).resolve().parents[1]
            / "delivery"
            / "delivery_engine.py"
        ).read_text(encoding="utf-8")
        published_scene_surface = (
            Path(__file__).resolve().parents[1]
            / "delivery"
            / "published_scene_surface_service.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("NavigationContractCompiler(", system_init)
        self.assertNotIn("NavigationContractCompiler(", delivery)
        self.assertIn("from .navigation_contract_compiler import NavigationContractCompiler", published_scene_surface)
        self.assertIn("NavigationContractCompiler(", published_scene_surface)
        self.assertIn("from odoo.addons.smart_core.delivery.scene_shell_compiler import SceneShellCompiler", system_init)
        self.assertIn("SceneShellCompiler.merge_scene_ready_contract(", system_init)
        self.assertIn("designed_scene_keys=designed_scene_keys", published_scene_surface)
        self.assertIn(").compile(", published_scene_surface)
        self.assertIn('"navigation": compilation.navigation', published_scene_surface)
        self.assertIn('"scene_shells": compilation.scene_shells', published_scene_surface)
        self.assertIn('delivery_payload.get("navigation")', system_init)
        self.assertIn('delivery_payload.get("scene_shells")', system_init)
        self.assertIn('data["nav"] = _compiled_nav', system_init)
        self.assertIn('data["navigation"] = _compiled_navigation', system_init)
        self.assertNotIn("filter_nav_by_route_authority(", system_init)
        self.assertNotIn("project_final_navigation_routes(", system_init)
        self.assertNotIn("project_navigation_product_policy(", system_init)

        shared = (Path(__file__).resolve().parents[1] / "delivery" / "effective_delivery_service.py").read_text()
        self.assertIn("EffectiveDeliveryService(env).resolve(", system_init)
        self.assertIn("request_context=request_context", system_init)
        self.assertNotIn("effective_authority=effective_delivery.route_authority", system_init)
        self.assertEqual(system_init.count("EffectiveDeliveryService(env).resolve("), 1)
        delivery_position = system_init.index(
            "effective_delivery = EffectiveDeliveryService(env).resolve("
        )
        capability_position = system_init.index(
            "capabilities_raw, capability_load_timings_ms = _load_capabilities_for_user_with_timings("
        )
        self.assertLess(delivery_position, capability_position)
        self.assertIn("published_authority=effective_delivery.route_authority", system_init)
        self.assertIn('effective_nav = effective_delivery.payload.get("nav")', system_init)
        self.assertLess(
            system_init.index('effective_nav = effective_delivery.payload.get("nav")'),
            system_init.index("nav_tree_raw = nav_data.get(\"nav\") or []"),
        )
        self.assertNotIn("NavDispatcher(", system_init)
        self.assertNotIn("SystemInitNavRequestBuilder", system_init)
        self.assertIn(
            "if not isinstance(effective_nav, list):",
            system_init,
        )
        self.assertIn(
            'raise RuntimeError("effective_delivery_navigation_required")',
            system_init,
        )
        self.assertIn("smart_core_navigation_authority_filter", shared)
        self.assertNotIn("handlers.system_init", shared)
        self.assertNotIn("build_route_authority(", compiler)
        self.assertNotIn("filter_route_authority_by_publication(", compiler)
        self.assertNotIn("_delivery_authoritative_nav", system_init)
        self.assertEqual(
            compiler.count("filter_nav_by_route_authority("),
            1,
        )
        self.assertIn("self.menu_service.project_canonical_navigation(", compiler)
        self.assertIn("project_final_navigation_routes(", compiler)
        self.assertIn("project_navigation_product_policy(", compiler)
        self.assertIn('navigation["product_policy"]', compiler)
        self.assertIn("canonical navigation contains unauthorized", compiler)
        self.assertIn("scenario navigation contains unauthorized", compiler)
        self.assertIn("self.scene_shell_compiler.compile(", compiler)
        self.assertLess(
            compiler.index("scenario_surface = self.scenario_surface_provider(nav, authority)"),
            compiler.index("self.scene_shell_compiler.compile("),
        )
        self.assertLess(
            compiler.index("self.scene_shell_compiler.compile("),
            compiler.index("self.menu_service.project_final_navigation_routes("),
        )
        self.assertIn('"route_authority": authority,', compiler)
        self.assertIn('"missing_authority_count": 0,', compiler)

        self.assertLess(compiler.index("deepcopy(effective_authority)"), compiler.index("self.menu_service.filter_nav_by_route_authority("))
        tail = system_init.split('_compiled_navigation = (', 1)[1]
        self.assertIn(
            "for _removed_navigation_carrier in (",
            tail,
        )
        for removed in (
            '"nav",',
            '"release_navigation_v1",',
            '"delivery_engine",',
            '"route_authority",',
        ):
            self.assertIn(removed, tail)
        self.assertIn(
            "SystemInitPayloadBuilder.project_user_response_surface(",
            tail,
        )
        self.assertLess(
            tail.index("data[\"navigation\"][\"nav\"] = _consumer_nav"),
            tail.index("SystemInitPayloadBuilder.project_user_response_surface("),
        )

    def test_frontend_consumes_only_navigation(self):
        source = (
            Path(__file__).resolve().parents[3]
            / "frontend"
            / "apps"
            / "web"
            / "src"
            / "stores"
            / "session.ts"
        ).read_text(encoding="utf-8")
        startup = source.split("const { navigation } = result;", 1)[1].split("this.menuTree =", 1)[0]
        self.assertIn("navigation", startup)
        self.assertIn("navigation?.route_authority", startup)
        self.assertIn("Array.isArray(navigation?.nav)", startup)
        self.assertIn("navigation integrity check failed", startup)
        self.assertNotIn("release_navigation_v1", startup)
        self.assertNotIn("delivery_engine", startup)
        self.assertNotIn("result.nav", startup)

        audit = (
            Path(__file__).resolve().parents[3]
            / "frontend"
            / "apps"
            / "web"
            / "scripts"
            / "frontend_product_maturity_audit.mjs"
        ).read_text(encoding="utf-8")
        self.assertIn("value?.navigation", audit)
        self.assertIn("navigationReady", audit)
        self.assertNotIn("value?.release_navigation_v1", audit)
        self.assertNotIn("value?.delivery_engine", audit)

    def test_runtime_scene_consumers_receive_the_same_route_authority(self):
        core = Path(__file__).resolve().parents[1] / "core"
        system_init = (core.parent / "handlers" / "system_init.py").read_text(encoding="utf-8")
        runtime_context = (core / "system_init_runtime_context.py").read_text(encoding="utf-8")
        orchestrator = (core / "scene_runtime_orchestrator.py").read_text(encoding="utf-8")
        registry_provider = (core / "scene_registry_provider.py").read_text(encoding="utf-8")

        self.assertIn("published_authority: dict | None = None", runtime_context)
        self.assertIn(
            "published_authority=effective_delivery.route_authority",
            system_init,
        )
        self.assertEqual(
            orchestrator.count("published_authority=runtime_ctx.published_authority"),
            2,
        )
        self.assertIn("call_extension_hook_first_compatible(", registry_provider)
        self.assertIn('"published_authority": published_authority', registry_provider)


if __name__ == "__main__":
    unittest.main()
