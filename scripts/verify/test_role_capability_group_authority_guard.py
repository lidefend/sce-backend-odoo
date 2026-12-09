from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.verify.role_capability_group_authority_guard import (
    capability_metadata_violations,
    group_graph,
    manifest_menu_parity_violations,
    manifest_group_xml_paths,
    python_permission_directory_violations,
    reference_order_violations,
    replay_drift_violations,
    retired_authorization_violations,
    role_permission_carrier_violations,
    violations,
)


VALID = """<?xml version="1.0"?>
<odoo><data>
  <record id="group_sc_cap_project_read" model="res.groups">
    <field name="implied_ids" eval="[(4, ref('base.group_user'))]"/>
  </record>
  <record id="group_sc_role_example" model="res.groups">
    <field name="implied_ids" eval="[(4, ref('group_sc_cap_project_read'))]"/>
  </record>
</data></odoo>
"""


def _graph(text: str):
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / "groups.xml"
        path.write_text(text, encoding="utf-8")
        return group_graph([path])


def _with_record(record: str) -> str:
    return VALID.replace("</data>", record + "</data>")


class RoleCapabilityGroupAuthorityGuardTest(unittest.TestCase):
    def test_installed_group_declarations_replay_without_intermediate_changes(self):
        self.assertEqual(replay_drift_violations(manifest_group_xml_paths()), [])

    def test_role_identity_composition_is_not_a_permission_edge(self):
        graph = _graph(_with_record("""
        <record id="group_sc_role_composite" model="res.groups">
          <field name="implied_ids" eval="[(4, ref('group_sc_role_example'))]"/>
        </record>
        """))
        self.assertNotIn(
            "ROLE_DIRECT_PERMISSION_EDGE",
            {row["code"] for row in violations(graph)},
        )

    def test_role_to_capability_group_is_the_only_role_permission_edge(self):
        graph = _graph(VALID)
        self.assertEqual(
            graph["smart_construction_core.group_sc_role_example"],
            {"smart_construction_core.group_sc_cap_project_read"},
        )
        self.assertEqual(violations(graph), [])

    def test_direct_role_to_native_group_is_rejected(self):
        graph = _graph(VALID.replace(
            "ref('group_sc_cap_project_read')",
            "ref('project.group_project_user')",
        ))
        codes = {row["code"] for row in violations(graph)}
        self.assertIn("ROLE_DIRECT_PERMISSION_EDGE", codes)

    def test_capability_to_role_reverse_edge_is_rejected(self):
        graph = _graph(_with_record("""
        <record id="group_sc_cap_example" model="res.groups">
          <field name="implied_ids" eval="[(4, ref('group_sc_role_example'))]"/>
        </record>
        """))
        codes = {row["code"] for row in violations(graph)}
        self.assertIn("CAPABILITY_TO_ROLE_EDGE", codes)

    def test_retired_entry_visibility_groups_are_rejected(self):
        graph = _graph(_with_record("""
        <record id="group_sc_entry_p11" model="res.groups"/>
        <record id="group_sc_cap_entry_scope_p11" model="res.groups">
          <field name="implied_ids" eval="[(4, ref('group_sc_entry_p11'))]"/>
        </record>
        """))
        codes = {row["code"] for row in violations(graph)}
        self.assertIn("RETIRED_ENTRY_VISIBILITY_GROUP", codes)
        self.assertIn("RETIRED_ENTRY_VISIBILITY_EDGE", codes)

    def test_repository_authorization_has_no_retired_entry_visibility_reference(self):
        self.assertEqual(retired_authorization_violations(), [])

    def test_repository_has_no_python_capability_permission_directory(self):
        self.assertEqual(python_permission_directory_violations(), [])

    def test_repository_business_capability_metadata_is_complete(self):
        self.assertEqual(capability_metadata_violations(), [])

    def test_repository_permission_carriers_do_not_use_role_groups(self):
        self.assertEqual(role_permission_carrier_violations(), [])

    def test_repository_group_references_respect_data_load_order(self):
        self.assertEqual(reference_order_violations(manifest_group_xml_paths()), [])

    def test_menu_action_parity_loads_after_final_action_groups(self):
        self.assertEqual(manifest_menu_parity_violations(), [])

    def test_menu_action_parity_before_action_patch_is_rejected(self):
        import ast

        from scripts.verify.role_capability_group_authority_guard import MANIFEST

        body = ast.literal_eval(MANIFEST.read_text(encoding="utf-8"))
        data = [str(item) for item in body.get("data") or []]
        data.remove("security/action_groups_patch.xml")
        data.insert(
            data.index("data/menu_action_group_parity.xml") + 1,
            "security/action_groups_patch.xml",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            manifest = Path(temp_dir) / "__manifest__.py"
            body["data"] = data
            manifest.write_text(repr(body), encoding="utf-8")
            codes = {
                row["code"]
                for row in manifest_menu_parity_violations(manifest)
            }
        self.assertIn("MENU_ACTION_PARITY_BEFORE_ACTION_GROUPS", codes)


if __name__ == "__main__":
    unittest.main()
