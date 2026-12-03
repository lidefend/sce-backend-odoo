"""Industry configuration entry authority; no Odoo registry or database."""
import importlib.util
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

MODULE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("category_role_policy", MODULE / "core_extension_policy_maps.py")
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
spec = importlib.util.spec_from_file_location("category_hook_facts", MODULE / "core_extension_hook_facts.py")
hook_facts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook_facts)
CATEGORY = "smart_construction_core.menu_sc_business_category"
ROLE_VERSION_ACTION = "smart_construction_core.action_business_role_version"
ROLE_VERSION_MENU = "smart_construction_core.menu_business_role_version_config"


class CategoryEntryPolicyTest(unittest.TestCase):
    def test_configuration_role_declares_existing_native_entry(self):
        role = policy.ROLE_SURFACE_OVERRIDES["business_config_admin"]
        self.assertEqual(role["admin_menu_xmlids"].count(CATEGORY), 1)
        tree = ET.parse(MODULE / "views/support/business_category_views.xml")
        menu = tree.find(".//menuitem[@id='menu_sc_business_category']")
        self.assertEqual(menu.get("action"), "action_sc_business_category")
        self.assertEqual(menu.get("groups"), "smart_construction_core.group_sc_cap_business_config_admin")
        action = tree.find(".//record[@id='action_sc_business_category']")
        self.assertEqual(action.find("field[@name='res_model']").text, "sc.business.category")
        self.assertEqual(action.find("field[@name='name']").text, "业务能力目录")
        self.assertIn("'create': False", action.find("field[@name='context']").text)
        form = tree.find(".//record[@id='view_sc_business_category_form']/field[@name='arch']/form")
        self.assertEqual(form.get("create"), "0")
        self.assertEqual(form.get("edit"), "0")
        self.assertEqual(form.get("delete"), "0")
        tree_view = tree.find(".//record[@id='view_sc_business_category_tree']/field[@name='arch']/tree")
        self.assertEqual(tree_view.get("create"), "0")
        self.assertEqual(tree_view.get("edit"), "0")
        self.assertEqual(tree_view.get("delete"), "0")

    def test_business_config_admin_has_read_only_capability_catalog_access(self):
        import csv

        with (MODULE / "security/ir.model.access.csv").open() as stream:
            access = next(
                row for row in csv.DictReader(stream)
                if row["id"] == "access_sc_business_category_business_config"
            )
        self.assertEqual(
            [access[key] for key in ("perm_read", "perm_write", "perm_create", "perm_unlink")],
            ["1", "0", "0", "0"],
        )

    def test_enterprise_initialization_marks_capability_catalog_read_only(self):
        tree = ET.parse(MODULE / "views/support/enterprise_initialization_views.xml")
        button = tree.find(".//button[@name='%(action_sc_business_category)d']")
        self.assertEqual(button.get("string"), "业务能力目录")
        group = tree.find(".//group[@name='enterprise_business_foundation']")
        self.assertIn("企业只读查看", "".join(group.itertext()))

    def test_configuration_role_exposes_every_formal_product_configuration_menu(self):
        contract = json.loads(
            (MODULE / "data/formal_business_product_menu_policy_v1.json").read_text(encoding="utf-8")
        )
        product = next(
            row for row in contract["products"]
            if row["product_key"] == "construction.standard"
        )
        group = next(
            row for row in product["menu_groups"]
            if row["group_label"] == "产品配置"
        )
        expected = {
            row["menu_xmlid"]
            for row in group["menus"]
            if row.get("enabled") is not False
            and row.get("release_state") in {"", "released"}
        }
        actual = set(policy.ROLE_SURFACE_OVERRIDES["business_config_admin"]["admin_menu_xmlids"])
        self.assertFalse(expected - actual, sorted(expected - actual))

    def test_menu_configuration_recovery_catalog_covers_formal_product_configuration(self):
        contract = json.loads(
            (MODULE / "data/formal_business_product_menu_policy_v1.json").read_text(encoding="utf-8")
        )
        product = next(
            row for row in contract["products"]
            if row["product_key"] == "construction.standard"
        )
        group = next(
            row for row in product["menu_groups"]
            if row["group_label"] == "产品配置"
        )
        expected = {
            row["menu_xmlid"]
            for row in group["menus"]
            if row.get("enabled") is not False
            and row.get("release_state") in {"", "released"}
        }
        actual = set(hook_facts.menu_config_recovery_menu_xmlids())
        self.assertFalse(expected - actual, sorted(expected - actual))

    def test_business_roles_do_not_gain_configuration_entry(self):
        for name in ("finance", "pm", "owner", "executive"):
            role = policy.ROLE_SURFACE_OVERRIDES[name]
            for key in ("admin_menu_xmlids", "primary_menu_xmlids", "role_home_menu_xmlids", "contextual_menu_xmlids"):
                self.assertNotIn(CATEGORY, role.get(key, []), (name, key))

    def test_role_version_editor_uses_a_hidden_declared_route_carrier(self):
        role = policy.ROLE_SURFACE_OVERRIDES["business_config_admin"]
        bindings = [
            row for row in role["admin_action_authorities"]
            if row.get("action_xmlid") == ROLE_VERSION_ACTION
        ]
        self.assertEqual(len(bindings), 1)
        self.assertEqual(bindings[0]["menu_xmlid"], ROLE_VERSION_MENU)
        self.assertEqual(bindings[0]["allowed_operation"], "write")

        tree = ET.parse(MODULE / "views/support/business_role_views.xml")
        menu = tree.find(".//menuitem[@id='menu_business_role_version_config']")
        self.assertIsNotNone(menu)
        self.assertEqual(menu.get("active"), "False")
        self.assertEqual(menu.get("action"), "action_business_role_version")
        action = tree.find(".//record[@id='action_business_role_version']")
        self.assertEqual(action.find("field[@name='res_model']").text, "sc.business.role.version")
        self.assertEqual(action.find("field[@name='view_mode']").text, "tree,form")

    def test_contract_operator_event_entry_keeps_native_capability_boundary(self):
        import csv
        event = 'smart_construction_core.menu_sc_contract_event'
        self.assertEqual(policy.ROLE_SURFACE_OVERRIDES['project_member']['contextual_menu_xmlids'].count(event), 1)
        tree = ET.parse(MODULE / 'views/menu_business_taxonomy.xml')
        menu = tree.find(".//menuitem[@id='menu_sc_contract_event']")
        self.assertEqual(menu.get('action'), 'smart_construction_core.action_sc_contract_event')
        groups = set(menu.get('groups').split(','))
        self.assertEqual(groups, {'smart_construction_core.group_sc_cap_contract_read',
                                 'smart_construction_core.group_sc_cap_contract_user',
                                 'smart_construction_core.group_sc_cap_contract_manager'})
        with (MODULE / 'security/ir.model.access.csv').open() as stream:
            access = next(row for row in csv.DictReader(stream) if row['id'] == 'access_sc_contract_event_user')
        self.assertEqual([access[k] for k in ('perm_read', 'perm_write', 'perm_create', 'perm_unlink')], ['1', '1', '1', '0'])
        roles = ET.parse(MODULE / 'security/sc_role_groups.xml')
        implied = roles.find(".//record[@id='group_sc_role_operation_user']/field[@name='implied_ids']").get('eval')
        self.assertIn('group_sc_cap_contract_user', implied)

    def test_operation_role_selects_contract_entry_capability(self):
        roles = ET.parse(MODULE / 'security/sc_role_groups.xml')
        implied = roles.find(
            ".//record[@id='group_sc_role_operation_user']/field[@name='implied_ids']"
        ).get('eval')
        self.assertIn('smart_construction_core.group_sc_cap_entry_scope_p06', implied)
        self.assertNotIn("(4, ref('smart_construction_core.group_sc_entry_p06'))", implied)



if __name__ == "__main__":
    unittest.main()
