from __future__ import annotations

import unittest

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


if __name__ == "__main__":
    unittest.main()
