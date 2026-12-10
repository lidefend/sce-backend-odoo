#!/usr/bin/env python3
from __future__ import annotations

import copy
import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts/verify/contract_v2_render_authority_matrix.py"
SPEC = importlib.util.spec_from_file_location("contract_v2_render_authority_matrix", MODULE_PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ContractV2RenderAuthorityMatrixTest(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = json.loads(MODULE.SCHEMA.read_text(encoding="utf-8"))

    def test_every_root_contract_domain_is_classified(self) -> None:
        self.assertEqual(MODULE.root_coverage_errors(self.schema), [])
        self.assertTrue(MODULE.root_definition_refs(self.schema))

    def test_new_unclassified_root_contract_domain_fails_closed(self) -> None:
        schema = copy.deepcopy(self.schema)
        schema["properties"]["newSemanticDomain"] = {"$ref": "#/$defs/newSemanticDomain"}
        schema["$defs"]["newSemanticDomain"] = {
            "type": "object",
            "properties": {"value": {"type": "string"}},
        }
        errors = MODULE.root_coverage_errors(schema)
        self.assertIn("unclassified root definition: newSemanticDomain", errors)

    def test_generated_matrix_has_no_unclassified_schema_fields(self) -> None:
        payload = MODULE.build()
        self.assertEqual(payload["summary"]["rootUnclassifiedCount"], 0)
        self.assertEqual(payload["summary"]["unclassifiedCount"], 0)
        self.assertGreater(payload["summary"]["schemaFieldCount"], 0)


if __name__ == "__main__":
    unittest.main()
