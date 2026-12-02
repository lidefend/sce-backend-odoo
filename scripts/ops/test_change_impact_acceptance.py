"""Acceptance is decided by live assertions, never report-byte equality."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.ops import change_impact_acceptance as acceptance


class ChangeImpactAcceptanceTest(unittest.TestCase):
    def aggregate(self, **overrides):
        case = {"id": "fixture", "expected_obligation_ids": ["L1.producer"]}
        evaluated = {
            "id": "fixture", "false_negative": False, "evidence_reuse_error": False,
            "unexpected_product_layers": [], "missing_obligations": [],
            "unknowns": [], "status": "pass", "dual_run_observation": {},
        }
        evaluated.update(overrides)
        with patch.object(acceptance, "impact_analysis_acceptance_matrix", return_value={"cases": [case]}), \
                patch.object(acceptance, "evaluate_case", return_value=evaluated):
            return acceptance.run_matrix()

    def test_nonzero_conforming_aggregation(self):
        # The Make acceptance target executes the real matrix once after unit tests.
        result = self.aggregate()
        self.assertGreater(result["metrics"]["cases"], 0)
        self.assertTrue(result["matrix_conformance_complete"], result["metrics"])
        self.assertFalse(result["cutover_eligible"])

    def test_empty_matrix_is_not_success(self):
        with patch.object(acceptance, "impact_analysis_acceptance_matrix", return_value={"cases": []}):
            self.assertFalse(acceptance.run_matrix()["matrix_conformance_complete"])

    def test_missing_obligations_and_bad_reuse_still_fail(self):
        for field, value in (("false_negative", True), ("evidence_reuse_error", True),
                             ("unexpected_product_layers", ["L3"]),
                             ("missing_obligations", ["L1.producer"])):
            with self.subTest(field=field):
                result = self.aggregate(**{field: value})
                self.assertFalse(result["matrix_conformance_complete"])
                with patch.object(acceptance, "run_matrix", return_value=result), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(acceptance.main([]), 1)

    def test_observation_drift_writes_current_evidence_without_changing_verdict(self):
        result = self.aggregate()
        result["input_fingerprint"] = "new-observed-input"
        result["cases"][0]["dual_run_observation"]["current_path_router_targets"] = ["verify.new.consumer.unit"]
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "current.json"
            output.write_text('{"historical": true}')
            with patch.object(acceptance, "run_matrix", return_value=result), contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(acceptance.main(["--output", str(output)]), 0)
            self.assertEqual(json.loads(output.read_text()), result)
            self.assertIn("PASS", stdout.getvalue())
            self.assertLess(len(stdout.getvalue()), 500)
