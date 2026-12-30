from __future__ import annotations

import json
import unittest

from scripts.verify import business_entry_matrix_universe_guard as guard


def _row(menu, action="smart_construction_core.action_demo", status="pending"):
    return {
        "menu_xmlid": menu,
        "label": menu,
        "domain": "demo",
        "model": "demo.model",
        "scope_disposition": "本轮验收",
        "batch": "F4",
        "role_authority": json.dumps({
            "semantics": "all_restricted_layers_must_match_one_group",
            "menu_chain": [{"menu_xmlid": "smart_construction_core.menu_sc_root", "groups": []}],
            "action_groups": ["base.group_user"],
        }),
        "action_xmlid": action,
        "rendering_path": "tree:table [ready]; form:form_structure [structural]",
        "query_responsibility": "list/detail",
        "write_responsibility": "pending",
        "acceptance_status": status,
        "evidence": "",
        "gap": "",
    }


class BusinessEntryAcceptanceUniverseGuardTest(unittest.TestCase):
    def _documents(self, count=5):
        menu_keys = [f"demo.menu_{index:03d}" for index in range(count - 1)]
        scenario = {
            "scenarios": [{
                "key": "demo",
                "pages": [{"menu_xmlid": menu} for menu in menu_keys] + [
                    {"menu_xmlid": "demo.scene_home"}
                ],
            }],
        }
        matrix = [_row(menu) for menu in menu_keys]
        exposure = {
            "non_action_delivery_entries": {
                "demo.scene_home": {
                    "scene_key": "workspace.home",
                    "route": "/s/workspace.home",
                    "entry_target_type": "scene",
                },
            },
        }
        policy = {
            "products": [{
                "product_key": "construction.standard",
                "menu_groups": [{"menus": [
                    *[{
                        "menu_xmlid": row["menu_xmlid"], "action_xmlid": row["action_xmlid"],
                        "label": row["label"], "group_label": row["domain"], "res_model": row["model"],
                    } for row in matrix],
                    {"menu_xmlid": "demo.scene_home", "entry_target_policy": "scene_entry",
                     "target_scene_key": "workspace.home"},
                ]}],
            }],
            "policy_strategy": {
                "effective_menu_count_per_product": count,
                "menu_count_by_product": {"construction.standard": count},
            },
        }
        return scenario, matrix, exposure, policy

    def test_identity_drift_with_unchanged_counts(self):
        for field in ("action_xmlid", "model"):
            with self.subTest(field=field):
                scenario, matrix, exposure, policy = self._documents()
                matrix[0][field] = "different"
                report = guard.validate_documents(scenario, matrix, exposure, policy)
                self.assertFalse(report["ok"])
                self.assertIn(f"demo.menu_000: {field} differs", str(report["errors"]))

    def test_release_presentation_does_not_take_its_values_from_the_matrix(self):
        scenario, matrix, exposure, policy = self._documents()
        entry = policy["products"][0]["menu_groups"][0]["menus"][0]
        entry.update(label="System accounts", group_label="Product configuration")
        self.assertTrue(guard.validate_documents(scenario, matrix, exposure, policy)["ok"])
        del matrix[0]["domain"]
        del matrix[0]["label"]
        self.assertTrue(guard.validate_documents(scenario, matrix, exposure, policy)["ok"])

    def test_scene_and_menu_identity_are_independent_of_action(self):
        scenario, matrix, exposure, policy = self._documents()
        entries = policy["products"][0]["menu_groups"][0]["menus"]
        entries[-1]["target_scene_key"] = "other"
        entries[0]["menu_xmlid"] = entries[1]["menu_xmlid"]
        report = guard.validate_documents(scenario, matrix, exposure, policy)
        self.assertIn("demo.scene_home: release scene target mismatch", report["errors"])
        self.assertIn("release has duplicate or missing menu identities", report["errors"])
        self.assertIn("acceptance menu identities differ from release", report["errors"])

    def test_current_documents_are_complete(self):
        report = guard.build_report()
        self.assertTrue(report["ok"], report["errors"])
        self.assertGreater(report["counts"]["scenario_pages"], 0)
        self.assertEqual(report["counts"]["scenario_pages"], report["counts"]["declared_units"])
        self.assertEqual(report["counts"]["declared_units"],
                         report["counts"]["matrix_action_rows"] + report["counts"]["scene_rows"])
        scenario = json.loads(guard.SCENARIO_PATH.read_text(encoding="utf-8"))
        business_scenario_count = sum(
            1
            for row in scenario["scenarios"]
            if str(row.get("enablement_scope") or "business.v1").strip()
            == "business.v1"
        )
        self.assertEqual(
            report["counts"]["fixture_scenarios"],
            business_scenario_count,
        )

    def test_complete_fixture_is_accepted(self):
        scenario, matrix, exposure, policy = self._documents()
        report = guard.validate_documents(
            scenario,
            matrix,
            exposure,
            policy,
            fixture_scenarios=[row["key"] for row in scenario["scenarios"]],
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["counts"]["declared_units"], 5)

    def test_missing_action_row_fails_closed(self):
        scenario, matrix, exposure, policy = self._documents()
        report = guard.validate_documents(
            scenario,
            matrix[:-1],
            exposure,
            policy,
            fixture_scenarios=[row["key"] for row in scenario["scenarios"]],
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["missing"], ["demo.menu_003"])

    def test_configuration_sizes_are_not_fixed_and_empty_input_fails(self):
        for count in (2, 8):
            report = guard.validate_documents(*self._documents(count))
            self.assertTrue(report['ok'], report['errors'])
            self.assertEqual(report['counts']['declared_units'], count)
        report = guard.validate_documents({'scenarios': []}, [], {}, {})
        self.assertFalse(report['ok'])
        self.assertIn('scenario declaration must be nonempty', report['errors'])

    def test_duplicate_or_actionless_row_fails_closed(self):
        scenario, matrix, exposure, policy = self._documents()
        duplicate = list(matrix)
        duplicate.append(dict(matrix[0]))
        report = guard.validate_documents(
            scenario,
            duplicate,
            exposure,
            policy,
            fixture_scenarios=[row["key"] for row in scenario["scenarios"]],
        )
        self.assertFalse(report["ok"])
        self.assertIn("duplicate matrix action row: demo.menu_000", report["errors"])

        actionless = list(matrix)
        actionless[0] = {**actionless[0], "action_xmlid": ""}
        report = guard.validate_documents(
            scenario,
            actionless,
            exposure,
            policy,
            fixture_scenarios=[row["key"] for row in scenario["scenarios"]],
        )
        self.assertFalse(report["ok"])
        self.assertIn("demo.menu_000: empty action_xmlid", report["errors"])

    def test_fixture_scenario_drift_fails_closed(self):
        scenario, matrix, exposure, policy = self._documents()
        report = guard.validate_documents(
            scenario,
            matrix,
            exposure,
            policy,
            fixture_scenarios=[],
        )
        self.assertFalse(report["ok"])
        self.assertIn(
            "acceptance fixture scenario keys drift missing=['demo'] extra=[]",
            report["errors"],
        )


if __name__ == "__main__":
    unittest.main()
