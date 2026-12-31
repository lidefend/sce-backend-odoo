from __future__ import annotations

import importlib.util
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, relative_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


CENTER = _load(
    "scene_close_01_product_center_policy",
    "addons/smart_core/delivery/product_center_policy.py",
)
SOURCE = _load(
    "scene_close_01_product_menu_source",
    "addons/smart_construction_core/services/product_menu_source.py",
)
PAGE_GUARD = _load(
    "scene_close_01_frontend_page_contract_boundary_guard",
    "scripts/verify/frontend_page_contract_boundary_guard.py",
)


def legacy_resolver(group, index):
    center = SOURCE.center_identity(group.get("group_key")) or SOURCE.center_identity(
        group.get("group_label")
    )
    if not center:
        return None
    return {
        "stable_key": center["stable_key"],
        "key": center["key"],
        "name": center["name"],
        "sequence": center.get("sequence") or (index + 1) * 10,
    }


def legacy_policy():
    return {
        "product_key": "construction.test",
        "menu_groups": [
            {
                "group_key": "construction.项目中心",
                "group_label": "项目中心",
                "menus": [
                    {
                        "menu_xmlid": "smart_construction_core.menu_project",
                        "label": "项目台账",
                    }
                ],
            },
            {
                "group_key": "construction.合同中心",
                "group_label": "合同中心",
                "menus": [
                    {
                        "menu_xmlid": "smart_construction_core.menu_contract",
                        "label": "合同台账",
                    }
                ],
            },
        ],
        "capabilities": [
            {
                "menu_xmlid": "smart_construction_core.menu_project",
                "label": "项目台账",
            }
        ],
    }


class ProductCenterPolicyTest(unittest.TestCase):
    def test_nested_menu_payloads_are_detached_once_per_output(self):
        copies = []
        class CountedList(list):
            def __deepcopy__(self, memo):
                copies.append(1)
                return deepcopy(list(self), memo)
        shared = CountedList([{"value": "original"}])
        policy = legacy_policy()
        for group in policy["menu_groups"]:
            for menu in group["menus"]:
                menu["nested"] = shared
        count = sum(len(group["menus"]) for group in policy["menu_groups"])
        result = CENTER.normalize_product_policy(policy, legacy_center_resolver=legacy_resolver)
        self.assertEqual(len(copies), count)
        menus = [menu for group in result["menu_groups"] for menu in group["menus"]]
        menus[0]["nested"][0]["value"] = "changed"
        self.assertEqual(shared[0]["value"], "original")
        self.assertTrue(all(menu["nested"][0]["value"] == "original" for menu in menus[1:]))


    def test_legacy_name_keys_map_once_to_stable_identity(self):
        normalized = CENTER.normalize_product_policy(
            legacy_policy(),
            legacy_center_resolver=legacy_resolver,
        )
        self.assertEqual(
            [row["center_key"] for row in normalized["menu_groups"]],
            [
                "construction.center.project",
                "construction.center.contract",
            ],
        )
        self.assertEqual(
            normalized["menu_groups"][0]["menus"][0]["center_key"],
            "construction.center.project",
        )
        self.assertEqual(
            normalized["capabilities"][0]["center_key"],
            "construction.center.project",
        )

    def test_rename_does_not_change_center_identity(self):
        policy = legacy_policy()
        policy["menu_groups"][0].update(
            center_key="construction.center.project",
            group_key="construction.center.project",
        )
        policy["menu_groups"][1].update(
            center_key="construction.center.contract",
            group_key="construction.center.contract",
        )
        updated = CENTER.apply_product_center_updates(
            policy,
            center_updates=[
                {
                    "center_key": "construction.center.project",
                    "label": "项目交付",
                    "sequence": 5,
                }
            ],
        )
        center = next(
            row
            for row in updated["menu_groups"]
            if row["center_key"] == "construction.center.project"
        )
        self.assertEqual(center["group_label"], "项目交付")
        self.assertEqual(center["sequence"], 5)
        self.assertEqual(
            center["menus"][0]["center_key"],
            "construction.center.project",
        )

    def test_declared_zero_sequence_survives_update_and_renormalization(self):
        policy = legacy_policy()
        for index, key in enumerate(
            ["construction.center.project", "construction.center.contract"]
        ):
            policy["menu_groups"][index].update(center_key=key, group_key=key)
        updated = CENTER.apply_product_center_updates(
            policy,
            center_updates=[
                {
                    "center_key": "construction.center.contract",
                    "label": "合同中心",
                    "sequence": 0,
                }
            ],
        )
        contract = next(
            row
            for row in updated["menu_groups"]
            if row["center_key"] == "construction.center.contract"
        )
        self.assertEqual(contract["sequence"], 0)
        self.assertEqual(contract["menus"][0]["group_sequence"], 0)

    def test_entry_placement_moves_complete_entry_without_losing_fields(self):
        policy = legacy_policy()
        for index, key in enumerate(
            ["construction.center.project", "construction.center.contract"]
        ):
            policy["menu_groups"][index].update(center_key=key, group_key=key)
        updated = CENTER.apply_product_center_updates(
            policy,
            entry_placements=[
                {
                    "menu_xmlid": "smart_construction_core.menu_project",
                    "center_key": "construction.center.contract",
                }
            ],
        )
        contract = next(
            row
            for row in updated["menu_groups"]
            if row["center_key"] == "construction.center.contract"
        )
        moved = next(
            row
            for row in contract["menus"]
            if row["menu_xmlid"] == "smart_construction_core.menu_project"
        )
        self.assertEqual(moved["label"], "项目台账")
        self.assertEqual(moved["center_key"], "construction.center.contract")

    def test_same_key_with_different_definition_fails_closed(self):
        policy = legacy_policy()
        policy["menu_groups"][0]["center_key"] = "construction.center.project"
        policy["menu_groups"][1]["center_key"] = "construction.center.project"
        policy["menu_groups"][1]["sequence"] = 99
        with self.assertRaisesRegex(
            CENTER.ProductCenterPolicyError,
            "PRODUCT_CENTER_DEFINITION_CONFLICT",
        ):
            CENTER.normalize_product_policy(policy)

    def test_duplicate_menu_across_centers_fails_closed(self):
        policy = legacy_policy()
        policy["menu_groups"][1]["menus"][0]["menu_xmlid"] = (
            "smart_construction_core.menu_project"
        )
        with self.assertRaisesRegex(
            CENTER.ProductCenterPolicyError,
            "PRODUCT_CENTER_ENTRY_CONFLICT",
        ):
            CENTER.normalize_product_policy(
                policy,
                legacy_center_resolver=legacy_resolver,
            )

    def test_seed_projection_uses_stable_keys_and_locked_default_order(self):
        contract, publication = SOURCE.project(SOURCE.load_source())
        centers = contract["centers"]
        self.assertEqual(
            [row["center_key"] for row in centers],
            [
                "workspace.home.workbench",
                "construction.center.project",
                "construction.center.contract",
                "construction.center.cost",
                "construction.center.supply_chain",
                "construction.center.finance",
                "construction.center.tax",
                "construction.center.accounting",
                "construction.center.reporting",
                "construction.center.administration",
                "construction.center.product_configuration",
            ],
        )
        standard = next(
            row
            for row in publication["products"]
            if row["product_key"] == "construction.standard"
        )
        self.assertEqual(
            [row["group_key"] for row in standard["menu_groups"]],
            [row["center_key"] for row in centers],
        )
        self.assertTrue(
            all(
                group["group_key"] == group["center_key"]
                for group in standard["menu_groups"]
            )
        )

    def test_native_action_context_is_the_only_source_for_admin_surface_entry(self):
        facts = SOURCE.native_facts()
        action = facts[
            "smart_construction_core.action_sc_product_scenario_business_scope"
        ]
        expected = SOURCE.build_web_surface_entry_target(action.get("context"))
        _contract, publication = SOURCE.project(SOURCE.load_source())
        rows = [
            menu
            for product in publication["products"]
            for group in product.get("menu_groups") or []
            for menu in group.get("menus") or []
            if menu.get("menu_xmlid")
            == "smart_construction_core.menu_sc_product_scenario_business_config"
        ]
        self.assertTrue(rows, "published Business Scenarios menu must exist")
        self.assertEqual(
            {
                tuple(sorted((row.get("entry_target") or {}).items()))
                for row in rows
            },
            {tuple(sorted(expected.items()))},
        )

    def test_one_published_enterprise_scope_menu_declaration_is_enforced(self):
        original_read = PAGE_GUARD._read

        def duplicate_core_declaration(path):
            content = original_read(path)
            if path == PAGE_GUARD.PRODUCT_SCENARIO_VIEWS:
                return content.replace(
                    "</odoo>",
                    """
  <menuitem id="menu_sc_product_scenario_business_config"
            name="业务场景"
            parent="smart_construction_core.menu_sc_business_config_center"
            action="action_sc_product_scenario_business_scope"
            sequence="40"/>
</odoo>""",
                )
            return content

        errors = []
        with patch.object(
            PAGE_GUARD,
            "_read",
            side_effect=duplicate_core_declaration,
        ):
            PAGE_GUARD._check_product_scenario_menu_target(errors)
        self.assertTrue(
            any("one native declaration" in error for error in errors),
            errors,
        )

        def active_scene_compatibility_menu(path):
            content = original_read(path)
            if path == PAGE_GUARD.CONFIGURATION_FACT_FILES[1]:
                return content.replace('active="False"', 'active="True"', 1)
            return content

        errors = []
        with patch.object(
            PAGE_GUARD,
            "_read",
            side_effect=active_scene_compatibility_menu,
        ):
            PAGE_GUARD._check_product_scenario_menu_target(errors)
        self.assertTrue(
            any("must remain hidden" in error for error in errors),
            errors,
        )


if __name__ == "__main__":
    unittest.main()
