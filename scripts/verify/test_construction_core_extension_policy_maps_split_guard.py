"""Source-bound regressions for the PR #800 native workspace fact migration."""
from __future__ import annotations

import ast
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree as ET

from scripts.verify import construction_core_extension_policy_maps_split_guard as guard


class NativeWorkspaceFactGuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for relative in (
            'addons/smart_construction_core/__manifest__.py',
            'addons/smart_construction_core/data/product_policy_menu_sync.xml',
            'addons/smart_construction_core/views/support/my_work_views.xml',
            'addons/smart_construction_scene/core_extension.py',
            'addons/smart_construction_scene/profiles/scene_registry_content.py',
            'addons/smart_core/core/navigation_entry_target.py',
        ):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(guard.ROOT / relative, target)
        self.xml = self.root / 'addons/smart_construction_core/views/support/my_work_views.xml'
        self.maps = SimpleNamespace(CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES={})

    def errors(self):
        # Exercise the fixture registry with the real product projection and its dependencies.
        key = "odoo.addons.smart_construction_scene.services.product_scene_entry_projection"
        projection = guard._load(
            guard.ROOT / "addons/smart_construction_scene/services/product_scene_entry_projection.py", key
        )
        with patch.dict(sys.modules, {key: projection}):
            return guard.my_work_fact_errors(self.root, self.maps)

    def test_real_native_fact_and_both_projections_pass(self):
        self.assertEqual([], self.errors())

    def test_product_binding_must_be_present_unique_and_use_the_work_menu(self):
        path = self.root / "addons/smart_construction_core/data/product_policy_menu_sync.xml"
        tree = ET.parse(path)
        value = tree.find(".//function[@name='sync_construction_menu_product_policies']/value")
        facts = ast.literal_eval(value.get("eval"))
        entries = facts["entries"]
        work, = [entry for entry in entries if entry.get("target_scene_key") == "my_work.workspace"]
        rest = [entry for entry in entries if entry != work]
        for replacement in ([], [work, work], [dict(work, menu_xmlid="other.menu")],
                            [dict(work, target_scene_key="other.scene")]):
            with self.subTest(replacement=replacement):
                value.set("eval", repr(dict(facts, entries=rest + replacement)))
                tree.write(path, encoding="unicode")
                self.assertTrue(any("exact product menu" in error for error in self.errors()))

    def test_shadow_composition_and_incorrect_registry_routes_are_rejected(self):
        path = self.root / "addons/smart_construction_scene/profiles/scene_registry_content.py"
        original = path.read_text()
        path.write_text(original + '\nCOMPOSITION_SCENE_IDENTITIES += ({"code": "my_work.workspace"},)\n')
        self.assertTrue(any("second composition" in error for error in self.errors()))
        path.write_text(original + '\noriginal_entries = list_scene_entries\n'
                        'def list_scene_entries():\n'
                        '    return original_entries() + [{"code": "my_work.workspace", "target": {"route": "/my-work"}}]\n')
        self.assertTrue(any("exactly one route" in error for error in self.errors()))

    def test_bootstrap_role_precedence_preserves_catalog_order(self):
        module = guard._load(
            guard.POLICY_MAPS, "construction_core_policy_maps_precedence_test"
        )
        precedence = module.ROLE_PRECEDENCE
        groups = module.ROLE_GROUPS_EXPLICIT
        self.assertEqual([], guard.role_precedence_errors(precedence, groups))
        missing_manager = tuple(role for role in precedence if role != "purchase_manager")
        self.assertEqual(
            ["policy maps must preserve role precedence"],
            guard.role_precedence_errors(missing_manager, groups),
        )
        index = precedence.index("purchase_user")
        reordered = precedence[:index] + tuple(reversed(precedence[index:index + 2])) + precedence[index + 2:]
        self.assertEqual(
            ["policy maps must preserve role precedence"],
            guard.role_precedence_errors(reordered, groups),
        )

    def test_role_precedence_is_projected_from_formal_catalog(self):
        payload = json.loads(
            guard.FORMAL_ROLE_CATALOG.read_text(encoding="utf-8")
        )
        for row in payload["role_catalog"]["default_roles"]:
            if row["role_code"] == "system_admin":
                row["precedence"] = 1000
        catalog = self.root / "formal-role-catalog.json"
        catalog.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(
            "system_admin",
            guard.expected_role_precedence(catalog)[-1],
        )

    def test_catalog_only_role_does_not_require_a_second_precedence_entry(self):
        module = guard._load(
            guard.POLICY_MAPS, "construction_core_policy_maps_catalog_extension_test"
        )
        payload = json.loads(guard.FORMAL_ROLE_CATALOG.read_text(encoding="utf-8"))
        rows = payload["role_catalog"]["default_roles"]
        added_role = dict(rows[0], role_code="catalog_only_test_role", precedence=-1)
        rows.append(added_role)
        catalog = self.root / "formal-role-catalog.json"
        catalog.write_text(json.dumps(payload), encoding="utf-8")

        catalog_projection = guard._load(
            guard.ROOT / "addons/smart_construction_core/services/locked_menu_policy_contract.py",
            "construction_core_product_role_catalog_projection_test",
        )
        runtime_order = catalog_projection.role_catalog_resolution({"payload": payload})["precedence"]
        self.assertEqual(guard.expected_role_precedence(catalog), runtime_order)
        self.assertEqual(added_role["role_code"], runtime_order[0])
        self.assertEqual([], guard.role_precedence_errors(
            module.ROLE_PRECEDENCE, module.ROLE_GROUPS_EXPLICIT, catalog,
        ))
        self.assertEqual(["policy maps must preserve role precedence"], guard.role_precedence_errors(
            (added_role["role_code"], *module.ROLE_PRECEDENCE), module.ROLE_GROUPS_EXPLICIT, catalog,
        ))

    def test_finance_payment_entry_uses_active_native_menu(self):
        module = guard._load(
            guard.POLICY_MAPS, "construction_core_policy_maps_finance_payment_test"
        )
        self.assertEqual(
            [],
            guard.finance_payment_entry_errors(module.ROLE_SURFACE_OVERRIDES),
        )

    def test_retired_finance_payment_menu_is_rejected(self):
        policies = {
            "finance": {
                "menu_xmlids": [
                    "smart_construction_core.menu_payment_request",
                ]
            },
            "project_member": {
                "menu_blocklist_xmlids": [
                    "smart_construction_core.menu_sc_user_payment_apply",
                ]
            },
            "cost": {
                "menu_blocklist_xmlids": [
                    "smart_construction_core.menu_sc_user_payment_apply",
                ]
            },
        }
        errors = guard.finance_payment_entry_errors(policies)
        self.assertTrue(any("active user payment-apply menu" in error for error in errors))
        self.assertTrue(any("retired payment-request menu" in error for error in errors))

    def test_maintained_native_name_is_consumed_without_route_or_map_changes(self):
        tree = ET.parse(self.xml)
        action = tree.find(".//record[@id='action_sc_my_work']")
        context = action.find("field[@name='context']")
        facts = ast.literal_eval(context.text)
        self.assertNotIn('sc_web_route', facts)
        action.find("field[@name='name']").text = 'Configured workspace'
        tree.write(self.xml, encoding='unicode')
        self.assertEqual([], self.errors())
        self.assertNotIn(
            "my_work.workspace",
            (self.root / "addons/smart_construction_scene/profiles/scene_registry_content.py").read_text(),
        )

    def test_legacy_context_route_is_rejected(self):
        tree = ET.parse(self.xml)
        field = tree.find(".//record[@id='action_sc_my_work']/field[@name='context']")
        facts = ast.literal_eval(field.text)
        facts['sc_web_route'] = '/my-work'
        field.text = repr(facts)
        tree.write(self.xml, encoding='unicode')
        self.assertTrue(any('forbidden' in error for error in self.errors()))

    def test_unloaded_native_declaration_is_rejected(self):
        path = self.root / 'addons/smart_construction_core/__manifest__.py'
        manifest = ast.literal_eval(path.read_text())
        manifest['data'].remove('views/support/my_work_views.xml')
        path.write_text(repr(manifest))
        self.assertTrue(any('manifest' in error for error in self.errors()))

    def test_menu_action_identity_must_be_preserved(self):
        tree = ET.parse(self.xml)
        tree.find(".//menuitem[@id='menu_sc_my_work']").set('action', 'unrelated.action')
        tree.write(self.xml, encoding='unicode')
        self.assertTrue(any('bind its declared action' in error for error in self.errors()))

    def test_restored_core_route_override_is_rejected(self):
        self.maps.CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES['my_work.workspace'] = '/my-work'
        self.assertTrue(any('policy-map override' in error for error in self.errors()))

    def test_restored_scene_extension_override_is_rejected(self):
        path = self.root / 'addons/smart_construction_scene/core_extension.py'
        original = path.read_text()
        changed = original.replace('CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = {}',
                                   'CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = {"my_work.workspace": "/my-work"}')
        self.assertNotEqual(original, changed)
        path.write_text(changed)
        self.assertTrue(any('scene extension must not override' in error for error in self.errors()))

    def test_runtime_derives_scene_and_action_routes(self):
        runtime = guard._load(
            guard.ROOT / "addons/smart_core/core/navigation_entry_target.py",
            "native_workspace_runtime_route_test",
        )
        self.assertEqual("/s/my_work.workspace", runtime.derive_entry_route(scene_key="my_work.workspace"))
        self.assertEqual("/a/962?menu_id=714", runtime.derive_entry_route(action_id=962, menu_id=714))


if __name__ == '__main__':
    unittest.main()
