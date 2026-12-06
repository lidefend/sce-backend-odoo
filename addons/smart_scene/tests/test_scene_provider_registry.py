# -*- coding: utf-8 -*-
from pathlib import Path

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_scene.core.scene_provider_registry import (
    build_scene_provider_registry,
)


@tagged(
    "post_install",
    "-at_install",
    "sc_gate",
    "smart_scene",
    "scene_provider_registry",
)
class TestSceneProviderRegistry(TransactionCase):
    def test_removed_project_dashboard_provider_is_not_registered(self):
        addons_root = Path(__file__).resolve().parents[2]

        registry = build_scene_provider_registry(addons_root)

        self.assertIsNone(registry.get_provider("project.dashboard"))
        self.assertFalse(
            any(
                row.provider_key.startswith("construction.project_dashboard.")
                for row in registry.list_providers()
            )
        )
        scene_registry = registry.get_provider("scene.registry")
        self.assertTrue(scene_registry)
        self.assertEqual(scene_registry.module_name, "smart_construction_scene")
        self.assertTrue(
            scene_registry.provider_path.as_posix().endswith(
                "smart_construction_scene/profiles/scene_registry_content.py"
            )
        )
