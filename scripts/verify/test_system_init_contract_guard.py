from __future__ import annotations

import copy
import unittest

import yaml

from scripts.verify import system_init_contract_guard as guard


class TestSystemInitContractGuard(unittest.TestCase):
    def test_interface_field_extraction_ignores_nested_properties(self):
        source = """
export interface AppInitResponse {
  required: string;
  nested: {
    ignored: string;
  };
  optional?: number;
}
"""
        self.assertEqual(
            guard._interface_fields(source, "AppInitResponse"),
            {"required", "nested", "optional"},
        )

    def test_current_contract_is_governed(self):
        self.assertEqual(guard.collect_errors(), [])

    def schema(self):
        return yaml.safe_load(guard.SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_client_boundary_requires_a_single_lifecycle_disposition(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-lifecycle"]["startup"].remove("product_version")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("missing client lifecycle disposition" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-lifecycle"]["diagnostic"].append("product_version")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("declared in both" in error for error in errors), errors)

    def test_startup_fields_require_live_consumer_evidence(self):
        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-consumers"].pop("user")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("$.user" not in error and "user must declare" in error for error in errors), errors)

        schema = copy.deepcopy(self.schema())
        schema["x-sce-client-consumers"]["product_version"][0]["token"] = "result.removed_field"
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("consumer token is missing" in error for error in errors), errors)

    def test_on_demand_field_cannot_be_boot_required(self):
        schema = copy.deepcopy(self.schema())
        schema["required"].append("workspace_home")
        errors = guard.client_boundary_errors(schema)
        self.assertTrue(any("cannot be boot-required" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
