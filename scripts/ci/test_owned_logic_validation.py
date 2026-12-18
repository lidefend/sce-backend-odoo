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
        self.assertEqual(len(backend), 10)
        self.assertEqual(len(frontend), 6)
        self.assertEqual(len(tooling), 3)
        self.assertFalse(set(backend) & set(frontend))
        self.assertFalse(set(backend) & set(tooling))
        self.assertFalse(set(frontend) & set(tooling))
        self.assertEqual(
            validation.baseline_targets(),
            sorted(set(backend) | set(frontend) | set(tooling)),
        )
        self.assertIn("verify.ui_contract.v2.revalidation.orm", backend)
        self.assertIn("verify.frontend.contract_v2_runtime_policy.unit", frontend)
        offline_backend = validation.offline_targets("backend", payload=payload)
        offline_frontend = validation.offline_targets("frontend", payload=payload)
        offline_tooling = validation.offline_targets("tooling", payload=payload)
        self.assertEqual(len(offline_backend), 8)
        self.assertEqual(len(offline_frontend), 6)
        self.assertEqual(len(offline_tooling), 3)
        self.assertEqual(
            set(offline_backend),
            set(backend) - {
                "verify.p0_contract_producer.p0a.descriptor_conformance",
                "verify.ui_contract.v2.revalidation.orm",
            },
        )
        validation.validate_make_targets(payload)

    def test_every_change_category_has_owned_and_impact_responsibility(self) -> None:
        payload = validation.load_responsibility_matrix()
        validation.validate_responsibility_execution(payload)
        self.assertEqual(
            set(payload["categories"]),
            {
                "contract_producer",
                "industry_business_model",
                "acl_record_rule",
                "business_workflow",
                "configuration_fact",
                "native_model_field",
                "frontend_component",
                "shared_contract_runtime",
                "ci_release_tooling",
            },
        )
        baseline = set(validation.baseline_targets())
        for name, category in payload["categories"].items():
            with self.subTest(category=name):
                self.assertLessEqual(set(category["owned_targets"]), baseline)
                self.assertTrue(category["impact_selector"])
                self.assertTrue(category["ownership_flags"])
                self.assertTrue(category["execution_entrypoints"])
                self.assertTrue(category["routing_fixture"]["path"])
                self.assertTrue(category["routing_fixture"]["ownership_flags"])
                self.assertTrue(category["obligation_target"])
                for relative in category["execution_entrypoints"]:
                    self.assertTrue((validation.ROOT / relative).is_file(), relative)
                self.assertTrue(
                    category["owned_targets"] or category.get("additional_obligation")
                )

    def test_responsibility_routing_rejects_inconsistent_fixture_scope(self) -> None:
        payload = json.loads(
            validation.RESPONSIBILITY_PATH.read_text(encoding="utf-8")
        )
        payload["categories"]["industry_business_model"]["routing_fixture"][
            "ownership_flags"
        ] = ["frontend_runtime"]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "responsibility.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(
                validation.BaselineError,
                "routing fixture flags are invalid",
            ):
                validation.load_responsibility_matrix(path)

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

    def test_missing_target_contract_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "baseline.json"
            path.write_text(json.dumps({
                "schema_version": validation.SCHEMA,
                "id": "bad",
                "channels": {
                    "backend": ["verify.core.unit"],
                    "frontend": ["verify.frontend.unit"],
                    "tooling": ["verify.tooling.unit"],
                },
            }), encoding="utf-8")
            with self.assertRaisesRegex(validation.BaselineError, "target contracts"):
                validation.load_baseline(path)


if __name__ == "__main__":
    unittest.main()
