from __future__ import annotations

import ast
import copy
import importlib.util
import unittest
from pathlib import Path
from xml.etree import ElementTree

from scripts.verify.product_menu_contract_v1_guard import BASELINE_PATH, CONTRACT_PATH, EVOLUTION_POLICY_PATH, load_json, validate

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "addons/smart_construction_core"
PRODUCT_MENU_SOURCE = CORE / "services/product_menu_source.py"


class ProductMenuContractGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = load_json(CONTRACT_PATH)
        self.baseline = load_json(BASELINE_PATH)
        self.evolution_policy = load_json(EVOLUTION_POLICY_PATH)

    def test_repository_contract_passes(self) -> None:
        self.assertEqual(validate(self.contract, self.baseline, self.evolution_policy), [])

    def test_non_project_third_level_fails(self) -> None:
        contract = copy.deepcopy(self.contract)
        contract["centers"][2]["level_two"][0]["children"] = [{"name": "不允许", "delivery": "RELEASED_FOUNDATION"}]
        self.assertTrue(validate(contract, self.baseline, self.evolution_policy))

    def test_preview_requires_explicit_preview_state(self) -> None:
        contract = copy.deepcopy(self.contract)
        leaf = next(child for center in contract["centers"] for item in center["level_two"]
                    for child in (item.get("children") or [item]) if child.get("delivery") == "RELEASED_FOUNDATION")
        leaf["delivery"] = "PREVIEW_FOUNDATION"
        for state in (None, "released", "draft"):
            candidate = copy.deepcopy(contract)
            next(child for center in candidate["centers"] for item in center["level_two"]
                 for child in (item.get("children") or [item]) if child.get("delivery") == "PREVIEW_FOUNDATION")["release_state"] = state
            self.assertTrue(any("delivery/release_state mismatch" in error for error in validate(candidate, self.baseline)))

    def test_released_cannot_silently_become_preview(self) -> None:
        contract = copy.deepcopy(self.contract)
        leaf = next(child for center in contract["centers"] for item in center["level_two"]
                    for child in (item.get("children") or [item]) if child.get("delivery") == "RELEASED_FOUNDATION")
        leaf["release_state"] = "preview"
        self.assertTrue(any("delivery/release_state mismatch" in error for error in validate(contract, self.baseline)))

    def test_project_missing_third_level_fails(self) -> None:
        contract = copy.deepcopy(self.contract)
        contract["centers"][1]["level_two"][0].pop("children")
        self.assertTrue(validate(contract, self.baseline, self.evolution_policy))

    def test_contract_daily_names_are_locked(self) -> None:
        contract = copy.deepcopy(self.contract)
        contract["centers"][2]["level_two"][3]["name"] = "通用合同"
        self.assertTrue(validate(contract, self.baseline, self.evolution_policy))

    def test_contract_released_entries_cannot_be_removed_replaced_or_downgraded(self) -> None:
        for mutation in ("remove", "replace", "downgrade"):
            with self.subTest(mutation=mutation):
                contract = copy.deepcopy(self.contract)
                center = next(row for row in contract["centers"] if row["key"] == "contract")
                if mutation == "remove":
                    center["level_two"].pop()
                elif mutation == "replace":
                    center["level_two"][-1]["name"] = "未声明入口"
                else:
                    center["level_two"][-1].update(delivery="PREVIEW_FOUNDATION", release_state="preview")
                self.assertTrue(validate(contract, self.baseline, self.evolution_policy))

    def test_seed_customer_cannot_become_primary_goal(self) -> None:
        policy = copy.deepcopy(self.evolution_policy)
        policy["primary_goal"] = "P2_SEED_CUSTOMER_DELIVERY"
        self.assertTrue(validate(self.contract, self.baseline, policy))

    def test_cost_code_identity_and_hierarchy_projection_are_converged(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "cost_code_product_menu_source",
            PRODUCT_MENU_SOURCE,
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = module.load_source()
        leaves = [
            leaf
            for center in source["product_contract"]["centers"]
            for item in center["level_two"]
            for leaf in (item.get("children") or [item])
        ]
        cost_code = next(
            leaf
            for leaf in leaves
            if leaf["binding"]["menu_xmlid"]
            == "smart_construction_core.menu_sc_project_cost_code"
        )
        self.assertEqual(cost_code["name"], "成本科目")
        facts = module.native_facts()
        self.assertEqual(
            facts["smart_construction_core.menu_sc_project_cost_code"]["name"],
            "成本科目",
        )
        self.assertEqual(
            facts["smart_construction_core.action_project_cost_code"]["name"],
            "成本科目",
        )
        raw = module.load_raw_source()
        business_foundation = next(
            row
            for row in raw["scenario_definitions"]
            if row["key"] == "config.business_foundation"
        )
        page = next(
            row
            for row in business_foundation["pages"]
            if row["menu_xmlid"]
            == "smart_construction_core.menu_sc_project_cost_code"
        )
        self.assertEqual(page["purpose"], "维护成本科目。")

        views = ElementTree.parse(
            CORE / "views/core/cost_domain_views.xml"
        ).getroot()
        tree = next(
            row
            for row in views.findall(".//record")
            if row.get("id") == "view_project_cost_code_tree"
        )
        arch = tree.find("field[@name='arch']")[0]
        self.assertEqual(arch.get("js_class"), "smart_hierarchy_planner")
        self.assertEqual(arch.get("default_order"), "parent_path, code, id")
        fields = {
            row.get("name"): row
            for row in arch.findall("field")
        }
        for hidden in ("parent_id", "level", "note"):
            self.assertEqual(fields[hidden].get("optional"), "hide")

        audit_views = ElementTree.parse(
            CORE / "views/support/audit_list_fields_views.xml"
        ).getroot()
        audit_tree = next(
            row
            for row in audit_views.findall(".//record")
            if row.get("id")
            == "view_audit_fields_view_project_cost_code_tree"
        )
        audit_fields = {
            row.get("name"): row
            for row in audit_tree.findall(".//field")
            if row.get("name")
        }
        for hidden in ("create_uid", "create_date"):
            self.assertEqual(audit_fields[hidden].get("optional"), "hide")

        action = next(
            row
            for row in views.findall(".//record")
            if row.get("id") == "action_project_cost_code"
        )
        context = ast.literal_eval(
            action.find("field[@name='context']").text
        )
        self.assertEqual(
            context["hierarchy_levels"][0]["field"],
            "parent_id",
        )
        self.assertEqual(
            context["hierarchy_levels"][0]["self_parent_field"],
            "parent_id",
        )
        self.assertEqual(
            context["hierarchy_create"]["label"],
            "新增成本科目",
        )

        runtime_params = ElementTree.parse(
            CORE / "data/menu_config_runtime_params.xml"
        ).getroot()
        self.assertFalse(
            any(
                row.get("model") == "ir.ui.menu"
                for row in runtime_params.findall(".//function")
            )
        )
        refresh = ElementTree.parse(
            CORE / "views/menu_business_taxonomy.xml"
        ).getroot()
        refresh_write = next(
            row
            for row in refresh.findall("function")
            if row.get("model") == "ir.ui.menu"
            and row.get("name") == "write"
        )
        self.assertIsNotNone(refresh_write)
        self.assertEqual(
            ast.literal_eval(refresh_write.get("context")),
            {"lang": "en_US"},
        )
        self.assertFalse(
            any(
                row.get("model") == "ir.model.data"
                and row.get("name") == "write"
                for row in refresh.findall(".//function")
            )
        )
        self.assertNotIn(
            "{'noupdate': False}",
            [value.get("eval") for value in refresh.findall(".//value")],
        )
        refresh_search = refresh_write.find(
            "function[@model='ir.ui.menu'][@name='search']"
        )
        self.assertIsNotNone(refresh_search)
        domain = refresh_search.find("value").get("eval")
        self.assertIn("menu_sc_project_cost_code", domain)
        self.assertIn("预算类型", domain)
        search_context = refresh_search.find(
            "value[@name='context']"
        )
        self.assertIsNotNone(search_context)
        self.assertEqual(
            ast.literal_eval(search_context.get("eval")),
            {
                "active_test": False,
                "ir.ui.menu.full_list": True,
            },
        )
        self.assertIn(
            "{'name': '成本科目'}",
            [value.get("eval") for value in refresh_write.findall("value")],
        )


if __name__ == "__main__":
    unittest.main()
