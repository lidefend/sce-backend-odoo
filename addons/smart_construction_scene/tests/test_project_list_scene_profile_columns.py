# -*- coding: utf-8 -*-

import unittest
from pathlib import Path


class TestSceneBusinessFactBoundary(unittest.TestCase):
    def test_projects_list_is_not_maintained_as_a_scene_composition(self):
        root = Path(__file__).resolve().parents[3]
        self.assertFalse((root / "addons/smart_construction_scene/data/sc_scene_list_profile.xml").exists())
        self.assertFalse((root / "config/product_scene_entry_bindings_v1.json").exists())
        orchestration = (
            root / "addons/smart_construction_scene/data/sc_scene_orchestration.xml"
        ).read_text()
        self.assertNotIn(">projects.list<", orchestration)
        self.assertNotIn(">finance.payment_requests<", orchestration)
