#!/usr/bin/env python3
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.verify import web_contract_v2_frontend_architecture_guard as guard


class WebContractV2FrontendArchitectureGuardTests(unittest.TestCase):
    def test_current_product_sources_use_the_single_scene_page_route(self) -> None:
        self.assertEqual(guard.validate_router(), [])

    def test_legacy_product_routes_and_router_ingress_are_rejected(self) -> None:
        legacy_tokens = (
            "path: '/a/:actionId'",
            "name: 'action'",
            "path: '/f/:model/:id'",
            "name: 'model-form'",
            "path: '/r/:model/:id'",
            "name: 'record'",
            "path: '/s/:sceneKey'",
            "import('../pages/ContractFormRoute.vue')",
        )
        router = guard.read(guard.ROUTER) + "\n" + "\n".join(legacy_tokens)
        errors = guard.validate_router(router_text=router)
        for token in legacy_tokens:
            with self.subTest(token=token):
                self.assertTrue(any(token in error for error in errors), errors)

    def test_missing_scene_page_route_is_rejected(self) -> None:
        router = guard.read(guard.ROUTER).replace(
            "path: '/p/:sceneKey'",
            "path: '/legacy/:sceneKey'",
        )
        errors = guard.validate_router(router_text=router)
        self.assertIn(
            "router missing required Contract V2 page-route token: path: '/p/:sceneKey'",
            errors,
        )

    def test_page_route_must_keep_both_contract_render_kinds(self) -> None:
        page_route = guard.read(guard.CONTRACT_PAGE_ROUTE).replace("<ActionView ", "<LegacyActionView ")
        errors = guard.validate_router(contract_page_route_text=page_route)
        self.assertIn(
            "ContractPageRoute missing formal page assembly token: <ActionView ",
            errors,
        )

    def test_page_route_rejects_legacy_ingress(self) -> None:
        page_route = guard.read(guard.CONTRACT_PAGE_ROUTE) + (
            "\n{ path: '/r/:model/:id', name: 'record' }"
        )
        errors = guard.validate_router(contract_page_route_text=page_route)
        self.assertTrue(any("path: '/r/:model/:id'" in error for error in errors))
        self.assertTrue(any("name: 'record'" in error for error in errors))

    def test_retired_legacy_view_renderers_stay_absent(self) -> None:
        self.assertEqual(guard.validate_retired_legacy_view_renderers(), [])

    def test_retired_legacy_view_renderer_cannot_return(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source_root = Path(directory)
            active = source_root / "pages/ActivePage.vue"
            active.parent.mkdir(parents=True)
            active.write_text("<ViewFieldRenderer />", encoding="utf-8")
            errors = guard.validate_retired_legacy_view_renderers(source_root)
            self.assertTrue(any("ViewFieldRenderer" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
