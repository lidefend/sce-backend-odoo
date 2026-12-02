#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EXPORTER_PATH = ROOT / "scripts/contract/export_catalogs.py"
SPEC = importlib.util.spec_from_file_location("contract_export_catalogs", EXPORTER_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load catalog exporter: {EXPORTER_PATH}")
EXPORTER = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = EXPORTER
SPEC.loader.exec_module(EXPORTER)


class ContractCatalogPathTest(unittest.TestCase):
    def test_small_mapping_keeps_explicit_contract_keys(self):
        paths = EXPORTER.dotted_paths({"status": {"code": "ready", "label": "Ready"}})

        self.assertEqual(paths, {"status", "status.code", "status.label"})

    def test_large_dynamic_mapping_uses_stable_wildcard_shape(self):
        payload = {
            "fields": {
                f"field_{index}": {"type": "char", "required": index % 2 == 0}
                for index in range(EXPORTER.MAX_EXPLICIT_MAPPING_KEYS + 1)
            }
        }

        paths = EXPORTER.dotted_paths(payload)

        self.assertIn("fields", paths)
        self.assertIn("fields.*", paths)
        self.assertIn("fields.*.type", paths)
        self.assertIn("fields.*.required", paths)
        self.assertFalse(any("field_" in path for path in paths))

    def test_large_mapping_collects_the_union_of_value_shapes(self):
        rows = {
            f"entry_{index}": ({"allowed": True} if index % 2 else {"reason": {"code": "ok"}})
            for index in range(EXPORTER.MAX_EXPLICIT_MAPPING_KEYS + 1)
        }

        paths = EXPORTER.dotted_paths({"policies": rows})

        self.assertIn("policies.*.allowed", paths)
        self.assertIn("policies.*.reason.code", paths)

    def test_source_only_intent_does_not_invent_runtime_example(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cases = root / "cases.json"
            cases.write_text("[]")
            snapshots = root / "snapshots"
            snapshots.mkdir()
            row = EXPORTER.IntentRow("fixture.command", "fixture", "Fixture", [], False, ["value"], 0)
            result = EXPORTER.build_intent_catalog(root, [row], cases, snapshots)
            entry = result["intents"][0]
            self.assertEqual(entry["examples"], [])
            self.assertIsNone(entry["inferred_example"])
            self.assertEqual(entry["example_evidence"], "not_recorded")
            self.assertEqual(entry["behavioral_acceptance"], "not_established_by_catalog")

    def test_example_guard_distinguishes_absence_from_invalid_recorded_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            catalog = Path(folder) / "catalog.json"
            base = {"intent": "fixture.command", "examples": [],
                    "example_evidence": "not_recorded",
                    "behavioral_acceptance": "not_established_by_catalog"}
            for changes, expected in (({}, 0), ({"example_evidence": "recorded"}, 1),
                                      ({"behavioral_acceptance": "passed"}, 1),
                                      ({"example_evidence": "recorded", "examples": [{"case": "empty"}]}, 1),
                                      ({"example_evidence": "recorded", "examples": [{"response_data_keys": ["ok"]}]}, 0)):
                with self.subTest(changes=changes):
                    catalog.write_text(json.dumps({"intents": [{**base, **changes}]}))
                    result = subprocess.run([sys.executable, str(ROOT / "scripts/verify/intent_catalog_example_shape_guard.py"),
                                             "--catalog", str(catalog)], capture_output=True, text=True)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
