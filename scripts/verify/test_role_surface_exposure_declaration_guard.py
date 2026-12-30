from __future__ import annotations

import csv
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from scripts.verify.role_surface_exposure_declaration_guard import (
    DECLARATIONS_PATH,
    SCHEMA_VERSION,
    build_declarations,
    generated_declarations,
    group_closure,
    load_entry_universe,
    load_group_graph,
    load_role_policy,
    validate,
)


def _fixture():
    graph = {
        "t.role_a": ["t.cap_x"],
        "t.cap_x": [],
        "t.role_b": ["t.cap_y"],
        "t.cap_y": [],
    }
    closures = {group: group_closure(group, graph) for group in graph}
    entries = [
        {
            "menu": "t.menu_delivered",
            "chain": [{"menu_xmlid": "t.menu_delivered", "groups": ["t.cap_x"]}],
            "actions": [],
        },
        {
            "menu": "t.menu_narrowed",
            "chain": [{"menu_xmlid": "t.menu_narrowed", "groups": ["t.cap_x"]}],
            "actions": [],
        },
        {
            "menu": "t.menu_other",
            "chain": [{"menu_xmlid": "t.menu_other", "groups": ["t.cap_z"]}],
            "actions": [],
        },
    ]
    policy = {
        "role_a": {
            "primary_menu_xmlids": ["t.menu_delivered"],
            "role_home_menu_xmlids": [],
            "denied_menu_xmlids": [],
        },
        "role_b": {
            "primary_menu_xmlids": [],
            "role_home_menu_xmlids": [],
            "denied_menu_xmlids": [],
        },
    }
    declarations = {
        "schema_version": SCHEMA_VERSION,
        "excluded_roles": {},
        "roles": {
            "role_a": {
                "delivery_mode": "declared_whitelist",
                "identity_groups": ["t.role_a"],
                "rationale": "declared narrowing",
                "capability_reachable_not_delivered": ["t.menu_narrowed"],
                "delivered_without_declared_capability": [],
            },
            "role_b": {
                "delivery_mode": "declared_whitelist",
                "identity_groups": ["t.role_b"],
                "rationale": "no published surface",
                "capability_reachable_not_delivered": [],
                "delivered_without_declared_capability": [],
            },
        },
        "capability_reachable_by_no_role": ["t.menu_other"],
        "authority_pending_entries": {},
    }
    return declarations, policy, entries, closures


class RoleSurfaceExposureDeclarationGuardTest(unittest.TestCase):
    def test_fully_declared_divergence_passes(self):
        declarations, policy, entries, closures = _fixture()
        self.assertEqual(validate(declarations, policy, entries, {}, closures), [])

    def test_unregistered_reachable_entry_fails_closed(self):
        declarations, policy, entries, closures = _fixture()
        declarations["roles"]["role_a"]["capability_reachable_not_delivered"] = []
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("capability_reachable_not_delivered drift" in row for row in errors))
        self.assertTrue(any("t.menu_narrowed" in row for row in errors))

    def test_stale_declaration_fails_closed(self):
        declarations, policy, entries, closures = _fixture()
        declarations["roles"]["role_a"]["capability_reachable_not_delivered"].append("t.menu_delivered")
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("narrowed/delivered overlap" in row for row in errors))

    def test_delivered_without_capability_must_be_declared(self):
        declarations, policy, entries, closures = _fixture()
        declarations["roles"]["role_b"]["capability_reachable_not_delivered"] = []
        policy["role_b"]["primary_menu_xmlids"] = ["t.menu_delivered"]
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("delivered_without_declared_capability drift" in row for row in errors))

    def test_missing_role_coverage_fails_closed(self):
        declarations, policy, entries, closures = _fixture()
        del declarations["roles"]["role_b"]
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("policy roles missing from declarations" in row for row in errors))

    def test_no_role_set_is_locked(self):
        declarations, policy, entries, closures = _fixture()
        declarations["capability_reachable_by_no_role"] = []
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("capability_reachable_by_no_role drift" in row for row in errors))

    def test_pending_entries_are_declared_not_dropped(self):
        declarations, policy, entries, closures = _fixture()
        errors = validate(declarations, policy, entries, {"t.menu_pending": "label"}, closures)
        self.assertTrue(any("authority_pending_entries drift" in row for row in errors))
        declarations["authority_pending_entries"] = {"t.menu_pending": "label"}
        self.assertEqual(validate(declarations, policy, entries, {"t.menu_pending": "label"}, closures), [])

    def test_delivery_mode_must_match_policy_flags(self):
        declarations, policy, entries, closures = _fixture()
        declarations["roles"]["role_b"]["delivery_mode"] = "capability_discover"
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("discover_installed_capabilities is false" in row for row in errors))
        declarations["roles"]["role_a"]["delivery_mode"] = "denied"
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("deny_all_navigation is false" in row for row in errors))

    def test_unresolvable_identity_group_fails_closed(self):
        declarations, policy, entries, closures = _fixture()
        declarations["roles"]["role_a"]["identity_groups"] = ["t.role_missing"]
        errors = validate(declarations, policy, entries, {}, closures)
        self.assertTrue(any("identity groups unresolvable" in row for row in errors))

    def test_group_replay_preserves_edges_on_metadata_only_updates(self):
        with TemporaryDirectory() as directory:
            paths = [Path(directory) / name for name in ('roles.xml', 'bridge.xml')]
            paths[0].write_text("""<odoo><record id="role" model="res.groups">
                <field name="implied_ids" eval="[(6, 0, [ref('cap')])]"/>
                </record><record id="cap" model="res.groups"/></odoo>""")
            paths[1].write_text("""<odoo><record id="role" model="res.groups"><field name="name">Role</field></record>
                <record id="cap" model="res.groups"><field name="implied_ids" eval="[(4, ref('entry'))]"/></record></odoo>""")
            graph = load_group_graph(paths)
            self.assertEqual(group_closure('smart_construction_core.role', graph), {
                'smart_construction_core.role', 'smart_construction_core.cap', 'smart_construction_core.entry'})

    def test_csv_authority_cannot_override_native_declarations(self):
        with TemporaryDirectory() as directory:
            matrix = Path(directory) / "matrix.csv"
            with matrix.open("w", newline="") as handle:
                rows = csv.DictWriter(handle, fieldnames=("menu_xmlid", "action_xmlid", "role_authority"))
                rows.writeheader()
                rows.writerow({
                    "menu_xmlid": "t.menu", "action_xmlid": "t.action",
                    "role_authority": json.dumps({"action_groups": ["t.forged"]}),
                })
            installed_source = ({
                "t.menu": {"groups": {"t.leaf"}, "parent": "t.parent"},
                "t.parent": {"groups": {"t.parent_group"}, "parent": ""},
            }, {"t.action": {"groups": {"t.action_group"}}})
            rows, pending = load_entry_universe(matrix, facts=installed_source)
            self.assertEqual(pending, {})
            self.assertEqual(rows, [{
                "menu": "t.menu",
                "chain": [
                    {"menu_xmlid": "t.parent", "groups": ["t.parent_group"]},
                    {"menu_xmlid": "t.menu", "groups": ["t.leaf"]},
                ],
                "actions": ["t.action_group"],
            }])
            rows, pending = load_entry_universe(matrix, facts=(installed_source[0], {}))
            self.assertEqual(rows, [])
            self.assertIn("t.menu", pending)

    def test_repository_declarations_match_the_acceptance_universe(self):
        declarations = json.loads(Path(DECLARATIONS_PATH).read_text(encoding="utf-8"))
        policy = load_role_policy()
        entries, pending = load_entry_universe()
        graph = load_group_graph()
        closures = {group: group_closure(group, graph) for group in graph}
        self.assertEqual(validate(declarations, policy, entries, pending, closures), [])

    def test_generated_projection_adds_policy_roles_without_a_second_role_list(self):
        _, policy, entries, closures = _fixture()
        policy["role_new"] = {
            "label": "新角色",
            "discover_installed_capabilities": True,
            "role_home_menu_xmlids": [],
            "denied_menu_xmlids": [],
        }
        closures["t.role_new"] = set()
        generated = build_declarations(
            policy,
            {
                "role_a": ["t.role_a"],
                "role_b": ["t.role_b"],
                "role_new": ["t.role_new"],
            },
            entries,
            {},
            closures,
            {},
        )
        self.assertIn("role_new", generated["roles"])
        self.assertEqual(
            generated["roles"]["role_new"]["delivery_mode"],
            "capability_discover",
        )
        self.assertEqual(
            generated["roles"]["role_new"]["capability_reachable_not_delivered"],
            [],
        )

    def test_generated_projection_derives_narrowing_and_scene_carriers(self):
        _, policy, entries, closures = _fixture()
        generated = build_declarations(
            policy,
            {
                "role_a": ["t.role_a"],
                "role_b": ["t.role_b"],
            },
            entries,
            {},
            closures,
            {
                "t.menu_scene": {
                    "scene_key": "workspace.home",
                    "route": "/s/workspace.home",
                },
            },
        )
        self.assertEqual(
            generated["roles"]["role_a"]["capability_reachable_not_delivered"],
            ["t.menu_narrowed"],
        )
        self.assertEqual(
            generated["non_action_delivery_entries"]["t.menu_scene"]["scene_key"],
            "workspace.home",
        )

    def test_repository_projection_is_exactly_generated_from_source_facts(self):
        declarations = json.loads(Path(DECLARATIONS_PATH).read_text(encoding="utf-8"))
        self.assertEqual(declarations, generated_declarations())


if __name__ == "__main__":
    unittest.main()
