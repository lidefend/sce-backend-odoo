from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "platform_capability_scenarios_under_test",
    ROOT / "delivery" / "platform_capability_scenarios.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class PlatformCapabilityScenarioTests(unittest.TestCase):
    def test_manifest_declares_seven_platform_responsibility_scenarios(self):
        manifest = MODULE.load_platform_scenario_manifest()
        self.assertEqual(len(manifest["scenarios"]), 7)
        self.assertEqual(
            [row["key"] for row in manifest["scenarios"]],
            [
                "platform.tenant_lifecycle",
                "platform.identity_maintenance",
                "platform.capability_contract_governance",
                "platform.release_lifecycle",
                "platform.subscription_license",
                "platform.operations_health",
                "platform.audit_recovery",
            ],
        )
        menu_xmlids = [
            menu_xmlid
            for scenario in manifest["scenarios"]
            for menu_xmlid in scenario["menu_xmlids"]
        ]
        self.assertEqual(len(menu_xmlids), 57)
        self.assertEqual(len(menu_xmlids), len(set(menu_xmlids)))

    def test_platform_rows_are_bound_and_unknown_rows_remain_explicit(self):
        rows = [
            {
                "menu_id": 11,
                "menu_xmlid": "smart_core.menu_sc_subscription",
                "menu_path": ["平台内核", "公司访问", "订阅实例"],
                "menu_sequence": 20,
            },
            {
                "menu_id": 12,
                "menu_xmlid": "external.unmapped",
                "menu_path": ["外部模块"],
                "menu_sequence": 30,
            },
        ]
        result = MODULE.build_platform_scenario_contributions(
            rows,
            catalog_scope={"mode": "platform"},
        )
        binding = result["scene_bindings"]["11"][0]
        self.assertEqual(binding["scenario_key"], "platform.subscription_license")
        self.assertEqual(binding["intent"], "ui.contract.v2")
        self.assertEqual(result["unbound_menu_xmlids"], ["external.unmapped"])
        scenario = next(
            row
            for row in result["platform_scenarios"]
            if row["key"] == "platform.subscription_license"
        )
        self.assertEqual(scenario["bound_entry_count"], 1)
        self.assertEqual(scenario["contract_status"], "scenario_bound")
        self.assertEqual(
            scenario["contract_status_label"],
            "已场景化，可生成运行时契约",
        )

    def test_product_scope_never_uses_platform_scenario_bindings(self):
        result = MODULE.build_platform_scenario_contributions(
            [
                {
                    "menu_id": 11,
                    "menu_xmlid": "smart_core.menu_sc_subscription",
                }
            ],
            catalog_scope={"mode": "product"},
        )
        self.assertEqual(result["scene_bindings"], {})
        self.assertEqual(result["platform_scenarios"], [])
        self.assertFalse(result["scene_authority_available"])


if __name__ == "__main__":
    unittest.main()
