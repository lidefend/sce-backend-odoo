from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "addons/smart_core/delivery/native_capability_graph.py"


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "smart_core_native_capability_graph_test",
        MODULE_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


graph = _load_module()


def _snapshot():
    return {
        "models": [
            {
                "model": "project.project",
                "module": "project",
                "fields": [
                    {
                        "name": "task_ids",
                        "type": "one2many",
                        "comodel_name": "project.task",
                        "inverse_name": "project_id",
                    },
                    {
                        "name": "partner_id",
                        "type": "many2one",
                        "comodel_name": "res.partner",
                    },
                    {
                        "name": "tag_ids",
                        "type": "many2many",
                        "comodel_name": "project.tags",
                        "relation": "project_project_project_tags_rel",
                    },
                ],
            },
            {
                "model": "project.task",
                "module": "project",
                "fields": [
                    {
                        "name": "project_id",
                        "type": "many2one",
                        "comodel_name": "project.project",
                    }
                ],
            },
            {"model": "res.partner", "module": "base", "fields": []},
            {"model": "project.tags", "module": "project", "fields": []},
        ],
        "actions": [
            {
                "xmlid": "project.action_view_all_task",
                "action_type": "ir.actions.act_window",
                "model": "project.task",
                "view_modes": ["list", "form"],
                "view_xmlids": [
                    "project.view_task_tree2",
                    "project.view_task_form2",
                ],
                "acl_summary": {"read_groups": 3, "write_groups": 2},
            },
            {
                "xmlid": "project.action_project_dashboard",
                "action_type": "ir.actions.client",
                "model": "project.project",
                "view_modes": [],
                "view_xmlids": [],
            },
            {
                "xmlid": "project.action_invalid_window",
                "action_type": "ir.actions.act_window",
                "model": "",
                "view_modes": ["list"],
            },
        ],
        "menus": [
            {
                "xmlid": "project.menu_project_task",
                "parent_xmlid": "project.menu_project_root",
                "action_xmlid": "project.action_view_all_task",
                "sequence": 20,
            },
            {
                "xmlid": "project.menu_project_root",
                "action_xmlid": "",
                "sequence": 10,
            },
        ],
        "views": [
            {
                "xmlid": "project.view_task_tree2",
                "model": "project.task",
                "view_type": "list",
            },
            {
                "xmlid": "project.view_task_form2",
                "model": "project.task",
                "view_type": "form",
            },
        ],
        "scene_claims": [
            {
                "scene_key": "task.center",
                "identity_owner": True,
                "action_xmlid": "project.action_view_all_task",
            },
            {
                "scene_key": "project.management",
                "identity_owner": True,
                "menu_xmlid": "project.menu_project_root",
            },
            {
                "scene_key": "project.alias",
                "identity_owner": False,
                "alias_of": "task.center",
                "action_xmlid": "project.action_view_all_task",
            },
        ],
    }


class NativeCapabilityDiscoveryTest(unittest.TestCase):
    def test_normalization_is_deterministic_and_does_not_infer_fields(self):
        first = graph.normalize_native_facts(_snapshot())
        second = graph.normalize_native_facts(json.loads(json.dumps(_snapshot())))
        self.assertEqual(first, second)
        self.assertEqual(
            graph.native_fact_fingerprint(_snapshot()),
            graph.native_fact_fingerprint(second),
        )
        project = next(row for row in first["models"] if row["model"] == "project.project")
        self.assertEqual(
            [field["name"] for field in project["fields"]],
            ["partner_id", "tag_ids", "task_ids"],
        )
        self.assertNotIn("business_domain", project["fields"][0])

    def test_atomic_capability_retains_native_family_and_evidence(self):
        result = graph.build_atomic_capabilities(_snapshot())
        by_action = {
            row["action_xmlid"]: row
            for row in result["capabilities"]
            if row["action_xmlid"]
        }
        task = by_action["project.action_view_all_task"]
        self.assertEqual(task["capability_family"], "window_action")
        self.assertEqual(task["model"], "project.task")
        self.assertEqual(task["view_modes"], ["form", "list"])
        self.assertEqual(task["menu_xmlids"], ["project.menu_project_task"])
        self.assertEqual(task["maturity"], "DISCOVERED")
        self.assertIn(
            {"source": "view", "ref": "project.view_task_tree2"},
            task["evidence"],
        )
        client = by_action["project.action_project_dashboard"]
        self.assertEqual(client["capability_family"], "client_action")
        invalid = by_action["project.action_invalid_window"]
        self.assertEqual(invalid["maturity"], "REJECTED")
        self.assertIn("MODEL_NOT_FOUND", invalid["reason_codes"])

    def test_actionless_menu_is_navigation_container_not_business_capability(self):
        result = graph.build_atomic_capabilities(_snapshot())
        capability = next(
            row
            for row in result["capabilities"]
            if row["capability_key"]
            == "native:navigation_container:project.menu_project_root"
        )
        self.assertEqual(capability["capability_family"], "navigation_container")
        self.assertEqual(capability["model"], "")


class RelationGraphTest(unittest.TestCase):
    def test_relation_graph_has_proof_and_strength_for_every_relation(self):
        result = graph.build_relation_graph(_snapshot())
        edges = result["edges"]
        many2one = next(
            row
            for row in edges
            if row["type"] == "field_targets_model"
            and row["source"] == "field:project.task.project_id"
        )
        self.assertEqual(many2one["target"], "model:project.project")
        self.assertEqual(many2one["strength"], "strong")
        self.assertEqual(many2one["proof"]["field_type"], "many2one")

        one2many_inverse = next(
            row
            for row in edges
            if row["type"] == "field_has_inverse"
            and row["source"] == "field:project.project.task_ids"
        )
        self.assertEqual(
            one2many_inverse["target"],
            "field:project.task.project_id",
        )
        self.assertEqual(one2many_inverse["strength"], "strong")

        many2many = next(
            row
            for row in edges
            if row["type"] == "field_targets_model"
            and row["source"] == "field:project.project.tag_ids"
        )
        self.assertEqual(many2many["strength"], "medium")

        menu_action = next(
            row for row in edges if row["type"] == "menu_opens_action"
        )
        self.assertEqual(menu_action["source"], "menu:project.menu_project_task")
        self.assertEqual(menu_action["target"], "action:project.action_view_all_task")

    def test_graph_fingerprint_changes_when_native_facts_change(self):
        first = graph.build_relation_graph(_snapshot())
        changed = _snapshot()
        changed["models"][1]["fields"].append({
            "name": "partner_id",
            "type": "many2one",
            "comodel_name": "res.partner",
        })
        second = graph.build_relation_graph(changed)
        self.assertNotEqual(first["fact_fingerprint"], second["fact_fingerprint"])
        self.assertNotEqual(first["graph_fingerprint"], second["graph_fingerprint"])

    def test_one2many_without_resolved_inverse_cannot_be_strong(self):
        changed = _snapshot()
        changed["models"][1]["fields"] = []
        result = graph.build_relation_graph(changed)
        edge = next(
            row
            for row in result["edges"]
            if row["type"] == "field_targets_model"
            and row["source"] == "field:project.project.task_ids"
        )
        self.assertEqual(edge["strength"], "weak")
        self.assertIn(
            {
                "reason_code": "INVERSE_FIELD_NOT_FOUND",
                "model": "project.project",
                "field": "task_ids",
                "comodel_name": "project.task",
                "inverse_name": "project_id",
            },
            result["diagnostics"],
        )


class SceneClaimResolutionTest(unittest.TestCase):
    def setUp(self):
        self.snapshot = _snapshot()
        self.capability = graph.build_atomic_capabilities(self.snapshot)["capabilities"][0]

    def test_exact_action_claim_resolves_once_and_ignores_alias(self):
        capability = next(
            row
            for row in graph.build_atomic_capabilities(self.snapshot)["capabilities"]
            if row["action_xmlid"] == "project.action_view_all_task"
        )
        result = graph.resolve_scene_claim(self.snapshot, capability)
        self.assertEqual(result["status"], "RESOLVED")
        self.assertEqual(result["scene_key"], "task.center")
        self.assertEqual(result["candidates"], ["task.center"])

    def test_ambiguous_claims_do_not_select_a_scene(self):
        self.snapshot["scene_claims"].append({
            "scene_key": "task.secondary",
            "identity_owner": True,
            "action_xmlid": "project.action_view_all_task",
        })
        capability = next(
            row
            for row in graph.build_atomic_capabilities(self.snapshot)["capabilities"]
            if row["action_xmlid"] == "project.action_view_all_task"
        )
        result = graph.resolve_scene_claim(self.snapshot, capability)
        self.assertEqual(result["status"], "AMBIGUOUS")
        self.assertEqual(result["scene_key"], "")
        self.assertEqual(result["reason_codes"], ["AMBIGUOUS_SCENE_CLAIM"])
        self.assertEqual(result["candidates"], ["task.center", "task.secondary"])

    def test_unknown_capability_does_not_fall_back_to_a_default_scene(self):
        capability = {
            "capability_key": "native:window_action:example.unknown",
            "action_xmlid": "example.unknown",
            "model": "example.model",
            "view_modes": ["list"],
            "menu_xmlids": [],
        }
        result = graph.resolve_scene_claim(self.snapshot, capability)
        self.assertEqual(result["status"], "UNRESOLVED")
        self.assertEqual(result["scene_key"], "")
        self.assertEqual(result["reason_codes"], ["NO_PROVABLE_SCENE_CLAIM"])
        self.assertNotEqual(result["scene_key"], "projects.list")


if __name__ == "__main__":
    unittest.main()
