from __future__ import annotations

import ast
import csv
import unittest
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from scripts.verify.product_project_center_wave1_guard import validate


class ProductProjectCenterWave1GuardTest(unittest.TestCase):
    def test_project_wave_contract_passes(self) -> None:
        self.assertEqual(validate(), [])


class ProjectWorkPackageTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[2] / "addons/smart_construction_core"

    def test_execution_plan_internal_fields_are_statically_hidden(self):
        views = ET.parse(
            self.root / "views/support/wbs_plan_views.xml"
        ).getroot()

        def field(view_id, name):
            record = views.find(f"record[@id='{view_id}']")
            matches = record.findall(f".//field[@name='{name}']")
            self.assertEqual(len(matches), 1, (view_id, name))
            return matches[0]

        for view_id, field_name, hidden_attribute in (
            ("view_construction_wbs_plan_tree", "version_code", "column_invisible"),
            ("view_construction_wbs_plan_form", "version_code", "invisible"),
            ("view_construction_wbs_plan_search", "version_code", "invisible"),
            ("view_construction_wbs_plan_form", "source_plan_id", "invisible"),
        ):
            with self.subTest(view=view_id, field=field_name):
                node = field(view_id, field_name)
                self.assertIn(
                    node.get(hidden_attribute),
                    {"1", "True", "true"},
                )

        search = views.find(
            "record[@id='view_construction_wbs_plan_search']"
        )
        current, = search.findall("field/search/filter[@name='active_versions']")
        self.assertEqual(current.get("string"), "当前执行计划")
        self.assertEqual(
            current.get("domain"),
            "[('state', '=', 'published')]",
        )

    def test_ledger_owns_scoped_inline_work_packages(self):
        bindings = ET.parse(self.root / "actions/project_native_action_overrides.xml")
        form_id, = [
            row.find("field[@name='view_id']").get("ref").split(".")[-1]
            for row in bindings.findall("record[@model='ir.actions.act_window.view']")
            if row.findtext("field[@name='view_mode']") == "form"
            and row.find("field[@name='act_window_id']").get("ref") == "smart_construction_core.action_sc_project_list"
        ]
        overview = ET.parse(self.root / "views/core/project_overview_views.xml")
        form = overview.find(f"record[@id='{form_id}']/field/form")
        hosts = form.findall("./sheet/group/field[@name='work_ids']")
        self.assertEqual(len(hosts), 1, form_id)
        work = hosts[0]
        self.assertEqual(work.get("groups"), "smart_construction_core.group_sc_cap_project_manager")
        tree = work.find("tree")
        self.assertEqual(tree.get("editable"), "bottom")
        self.assertEqual({f.get("name") for f in tree.findall("field")}, {"name", "code", "level_type", "parent_id"})
        parent = tree.find("field[@name='parent_id']")
        self.assertTrue(ast.literal_eval(parent.attrib["options"])["no_create"])
        for node, attr, expected in (
            (work, "domain", "[('project_id', '=', id)]"),
            (work, "context", "{'default_project_id': id, 'default_level_type': 'work_package'}"),
            (parent, "domain", "[('project_id', '=', parent.id)]"),
        ):
            self.assertEqual(ast.dump(ast.parse(node.attrib[attr])), ast.dump(ast.parse(expected)))
        progress = ET.parse(self.root / "views/core/cost_domain_views.xml")
        target = progress.find("record[@id='view_project_progress_entry_form']//field[@name='wbs_id']")
        self.assertEqual(ast.dump(ast.parse(target.attrib["domain"])),
                         ast.dump(ast.parse("[('project_id', '=', project_id)]")))

    def test_native_parent_checks_keep_project_and_version_together(self):
        path = self.root / "models/support/work_breakdown.py"
        model, = [node for node in ast.parse(path.read_text()).body
                  if isinstance(node, ast.ClassDef) and node.name == "ConstructionWorkBreakdown"]
        check, = [method for method in model.body if isinstance(method, ast.FunctionDef)
                  and method.name == "_check_parent_project"]
        self.assertEqual({arg.value for arg in check.decorator_list[0].args}, {"parent_id", "project_id", "plan_id"})
        check.decorator_list = []
        namespace = {"ValidationError": ValueError}
        exec(compile(ast.Module(body=[check], type_ignores=[]), str(path), "exec"), namespace)
        validate = namespace[check.name]
        plan = SimpleNamespace(id=1, project_id=3)
        line = SimpleNamespace(project_id=3, plan_id=plan, parent_id=SimpleNamespace(project_id=3, plan_id=plan))
        validate([line])
        line.parent_id.project_id = 4
        with self.assertRaisesRegex(ValueError, "同一项目"):
            validate([line])
        line.parent_id.project_id = 3
        line.parent_id.plan_id = SimpleNamespace(id=2, project_id=3)
        with self.assertRaisesRegex(ValueError, "同一执行计划"):
            validate([line])

    def test_work_package_write_stays_with_project_management(self):
        with (self.root / "security/ir.model.access.csv").open() as stream:
            grants = [row for row in csv.reader(stream) if row[2:3] == ["model_construction_work_breakdown"]]
        self.assertEqual({row[3] for row in grants if "1" in row[5:8]},
                         {"smart_construction_core.group_sc_cap_project_manager"})
        for group in ("project_user", "project_workspace_read"):
            self.assertIn(["smart_construction_core.group_sc_cap_" + group, "1", "0", "0", "0"],
                          [row[3:8] for row in grants])


if __name__ == "__main__":
    unittest.main()
