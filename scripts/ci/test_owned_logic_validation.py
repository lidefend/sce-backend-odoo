"""Unit tests for the shared owned-logic validation baseline."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.ops import owned_logic_validation as validation


class OwnedLogicValidationTests(unittest.TestCase):
    def test_baseline_is_closed_and_channel_scoped(self) -> None:
        payload = validation.load_baseline()
        self.assertEqual(payload["id"], "OWNED-LOGIC-CONTRACT-V1")
        backend = validation.baseline_targets("backend")
        frontend = validation.baseline_targets("frontend")
        tooling = validation.baseline_targets("tooling")
        self.assertEqual(len(backend), 11)
        self.assertEqual(len(frontend), 6)
        self.assertEqual(len(tooling), 3)
        self.assertFalse(set(backend) & set(frontend))
        self.assertFalse(set(backend) & set(tooling))
        self.assertFalse(set(frontend) & set(tooling))
        self.assertEqual(
            validation.baseline_targets(),
            sorted(set(backend) | set(frontend) | set(tooling)),
        )
        self.assertIn("verify.scene_contract.v2.atomic_native.orm", backend)
        self.assertIn("verify.frontend.contract_v2_runtime_policy.unit", frontend)

    def test_duplicate_or_invalid_targets_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "baseline.json"
            path.write_text(json.dumps({
                "schema_version": validation.SCHEMA,
                "id": "bad",
                "channels": {
                    "backend": ["verify.core.unit", "verify.core.unit"],
                    "frontend": ["verify.frontend.unit"],
                    "tooling": ["verify.tooling.unit"],
                },
            }), encoding="utf-8")
            with self.assertRaisesRegex(validation.BaselineError, "duplicate"):
                validation.load_baseline(path)


if __name__ == "__main__":
    unittest.main()
