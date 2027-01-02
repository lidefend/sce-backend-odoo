from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.dev.local_test_inputs import fingerprint, template_installation_source_names


class LocalTestInputFingerprintTest(unittest.TestCase):
    def test_template_installation_sources_exclude_every_addon_test_package(self):
        paths = {
            "addons/example/tests/test_record.py",
            "addons/example/models/tests/helper.py",
            "addons/example/tests_extra/test_record.py",
            "addons/example/static/tests/report.js",
            "demo_addons/demo/tests/test_record.py",
            "customer_addons/customer/tests/test_record.py",
            "customer_addons/customer/models/adapter.py",
            "addons_external/oca_server_ux/approval/tests/test_record.py",
            "addons_external/vendor/tests/test_record.py",
            "config/requirements-test.txt",
            "config/ci/path_ownership_v1.json",
            "config/tenant/module_sets.v1.json",
        }
        self.assertEqual(
            template_installation_source_names(paths),
            {
                "addons/example/models/tests/helper.py",
                "addons/example/tests_extra/test_record.py",
                "addons/example/static/tests/report.js",
            },
        )

    def test_contract_catalog_invalidates_owning_matrix_but_not_unrelated_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            catalog = root / "docs/product/frontend_business_entry_acceptance_v1.csv"
            catalog.parent.mkdir(parents=True)
            catalog.write_text("menu_xmlid,action_xmlid,model\na,b,c\n")
            before = fingerprint(root, "smart_construction_core")
            unrelated = fingerprint(root, "example")
            catalog.write_text("menu_xmlid,action_xmlid,model\na,b,d\n")
            self.assertNotEqual(before, fingerprint(root, "smart_construction_core"))
            self.assertEqual(unrelated, fingerprint(root, "example"))

    def test_imported_fixture_and_nested_oca_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            files = {
                "addons/example/__manifest__.py": "{'depends':['helper','approval']}",
                "addons/example/tests/test_use.py": "from odoo.addons.helper.tests.case import Case",
                "addons/helper/__manifest__.py": "{}",
                "addons/helper/tests/case.py": "from odoo.addons.other.tests import fixture",
                "addons/other/tests/fixture.py": "flag = True",
                "addons_external/oca_server_ux/approval/__manifest__.py": "{'depends':['tier']}",
                "addons_external/oca_server_ux/tier/__manifest__.py": "{}",
                "addons_external/oca_server_ux/tier/models/review.py": "active = True",
            }
            for name, data in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data)
            initial = fingerprint(root, "example")
            for name, data in files.items():
                with self.subTest(name=name):
                    path = root / name
                    path.write_text(data + "\n# changed")
                    self.assertNotEqual(initial, fingerprint(root, "example"))
                    path.write_text(data)

    def test_only_test_runtime_inputs_invalidate_the_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            addon = root / "addons/example/__manifest__.py"
            addon.parent.mkdir(parents=True)
            addon.write_text("{'depends': ['dependency']}")
            dependency = root / "addons/dependency/__manifest__.py"
            dependency.parent.mkdir(parents=True, exist_ok=True)
            dependency.write_text("{}")
            dependency_test = root / "addons/dependency/tests/test_example.py"
            dependency_test.parent.mkdir(parents=True)
            dependency_test.write_text("class TestExample: pass")
            tool = root / "scripts/test/odoo_ordered_tests.py"
            tool.parent.mkdir(parents=True)
            tool.write_text("print('test')")
            docs = root / "docs/iteration.md"
            docs.parent.mkdir(parents=True)
            docs.write_text("documentation")
            ci_policy = root / "config/ci/path_ownership_v1.json"
            ci_policy.parent.mkdir(parents=True)
            ci_policy.write_text("{}")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            before = fingerprint(root, "example")
            docs.write_text("changed documentation")
            self.assertEqual(before, fingerprint(root, "example"))
            ci_policy.write_text('{"changed": true}')
            self.assertEqual(before, fingerprint(root, "example"))
            dependency_test.write_text("class TestExample: changed = True")
            self.assertEqual(before, fingerprint(root, "example"))
            addon.write_text("{'name': 'changed'}")
            self.assertNotEqual(before, fingerprint(root, "example"))


if __name__ == "__main__":
    unittest.main()
