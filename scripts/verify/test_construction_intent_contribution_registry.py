#!/usr/bin/env python3

import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATH = ROOT / "addons/smart_construction_core/core_extension_intent_handlers.py"


class ConstructionIntentContributionRegistryTest(unittest.TestCase):
    def setUp(self):
        self.source = SOURCE_PATH.read_text(encoding="utf-8")
        ast.parse(self.source, filename=str(SOURCE_PATH))

    def test_model_bound_intents_are_retired_without_aliases(self):
        for name in ("payment.request.", "project.boq.line.patch"):
            self.assertNotIn(name, self.source)

    def test_business_operations_belong_to_native_models(self):
        source = (ROOT / "addons/smart_construction_core/models/support/native_business_operations.py").read_text()
        for method in ("action_introduce_settlement_lines", "action_patch_quantity"):
            self.assertIn("def " + method, source)
        payment = (ROOT / "addons/smart_construction_core/models/core/payment_request.py").read_text()
        self.assertIn("def action_submit", payment)


if __name__ == "__main__":
    unittest.main()
