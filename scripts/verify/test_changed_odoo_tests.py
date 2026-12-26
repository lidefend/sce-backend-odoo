from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.dev import changed_odoo_tests as selection


class ChangedOdooTestSelectionTest(unittest.TestCase):
    def test_classes_are_explicit_module_qualified_test_tags(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestOne(TransactionCase):\n"
                "    pass\n"
                "class Helper:\n"
                "    pass\n"
                "class TestTwo(TransactionCase):\n"
                "    pass\n"
            )
            with mock.patch.object(selection, "ROOT", path.parent):
                self.assertEqual(
                    selection.classes(path, "smart_core"),
                    ["/smart_core:TestOne", "/smart_core:TestTwo"],
                )

    def test_changed_test_files_produce_one_nonzero_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            one = root / "addons/example/tests/test_one.py"
            one.parent.mkdir(parents=True)
            one.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestOne(TransactionCase):\n"
                "    pass\n"
            )
            with mock.patch.object(
                selection,
                "resolve_run",
                return_value=("run", {"baseline_sha": "a" * 40}),
            ), mock.patch.object(
                selection,
                "delta_paths",
                return_value=["addons/example/tests/test_one.py"],
            ):
                self.assertEqual(
                    selection.selection(root, "example"),
                    ["/example:TestOne"],
                )

    def test_deleted_changed_test_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "addons/example/tests/test_one.py"
            existing.parent.mkdir(parents=True)
            existing.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestOne(TransactionCase):\n"
                "    pass\n"
            )
            with mock.patch.object(
                selection,
                "resolve_run",
                return_value=("run", {"baseline_sha": "a" * 40}),
            ), mock.patch.object(
                selection,
                "delta_paths",
                return_value=[
                    "addons/example/tests/test_one.py",
                    "addons/example/tests/test_deleted_by_rename.py",
                ],
            ):
                self.assertEqual(
                    selection.selection(root, "example"),
                    ["/example:TestOne"],
                )

    def test_offline_unittest_file_is_not_an_odoo_test_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text(
                "import unittest\n"
                "class TestOffline(unittest.TestCase):\n"
                "    pass\n"
            )
            self.assertEqual(selection.odoo_test_classes(path), [])
            self.assertEqual(selection.classes(path, "example"), [])

    def test_only_changed_test_methods_are_selected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test_file = root / "addons/example/tests/test_methods.py"
            test_file.parent.mkdir(parents=True)
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    def test_one(self):\n"
                "        self.assertEqual(1, 1)\n"
                "    def test_two(self):\n"
                "        self.assertEqual(2, 2)\n"
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(
                ["git", "add", "."],
                cwd=root,
                check=True,
            )
            subprocess.run(
                [
                    "git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", "commit", "-qm", "base",
                ],
                cwd=root,
                check=True,
            )
            base = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
                capture_output=True,
                check=True,
            ).stdout.strip()
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    def test_one(self):\n"
                "        self.assertEqual(1, 2)\n"
                "    def test_two(self):\n"
                "        self.assertEqual(2, 2)\n"
                "    def test_three(self):\n"
                "        self.assertTrue(True)\n"
            )
            self.assertEqual(
                selection.selection(
                    root,
                    "example",
                    paths=["addons/example/tests/test_methods.py"],
                    base=base,
                ),
                [
                    "/example:TestMethods.test_one",
                    "/example:TestMethods.test_three",
                ],
            )

    def test_changed_helper_selects_only_its_calling_test(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test_file = root / "addons/example/tests/test_methods.py"
            test_file.parent.mkdir(parents=True)
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    def _helper(self):\n"
                "        return 1\n"
                "    def test_one(self):\n"
                "        self.assertEqual(self._helper(), 1)\n"
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                [
                    "git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", "commit", "-qm", "base",
                ],
                cwd=root,
                check=True,
            )
            base = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
                capture_output=True,
                check=True,
            ).stdout.strip()
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    def _helper(self):\n"
                "        return 2\n"
                "    def test_one(self):\n"
                "        self.assertEqual(self._helper(), 2)\n"
            )
            self.assertEqual(
                selection.selection(
                    root,
                    "example",
                    paths=["addons/example/tests/test_methods.py"],
                    base=base,
                ),
                ["/example:TestMethods.test_one"],
            )

    def test_changed_lifecycle_hook_keeps_the_whole_class(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            test_file = root / "addons/example/tests/test_methods.py"
            test_file.parent.mkdir(parents=True)
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n"
                "        super().setUpClass()\n"
                "        cls._setup_shared_data()\n"
                "    @classmethod\n"
                "    def _setup_shared_data(cls):\n"
                "        cls.shared = False\n"
                "    def test_one(self):\n"
                "        self.assertTrue(True)\n"
                "    def test_two(self):\n"
                "        self.assertTrue(True)\n"
            )
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                [
                    "git", "-c", "user.name=Test", "-c",
                    "user.email=test@example.invalid", "commit", "-qm", "base",
                ],
                cwd=root,
                check=True,
            )
            base = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                text=True,
                capture_output=True,
                check=True,
            ).stdout.strip()
            test_file.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestMethods(TransactionCase):\n"
                "    @classmethod\n"
                "    def setUpClass(cls):\n"
                "        super().setUpClass()\n"
                "        cls._setup_shared_data()\n"
                "    @classmethod\n"
                "    def _setup_shared_data(cls):\n"
                "        cls.shared = True\n"
                "    def test_one(self):\n"
                "        self.assertTrue(self.shared)\n"
                "    def test_two(self):\n"
                "        self.assertTrue(True)\n"
            )
            self.assertEqual(
                selection.selection(
                    root,
                    "example",
                    paths=["addons/example/tests/test_methods.py"],
                    base=base,
                ),
                ["/example:TestMethods"],
            )

    def test_odoo_classes_are_selected_by_inheritance_not_name_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_example.py"
            path.write_text(
                "from odoo.tests.common import BaseCase, HttpCase\n"
                "class SubmissionReadinessNoticeP1Tests(BaseCase):\n"
                "    pass\n"
                "class SubmissionReadinessNoticeSuppressionTests(HttpCase):\n"
                "    pass\n"
            )
            with mock.patch.object(selection, "ROOT", path.parent):
                self.assertEqual(
                    selection.classes(path, "smart_core"),
                    [
                        "/smart_core:SubmissionReadinessNoticeP1Tests",
                        "/smart_core:SubmissionReadinessNoticeSuppressionTests",
                    ],
                )

    def test_unknown_test_base_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test_unknown.py"
            path.write_text(
                "class TestUnknown(ProjectSpecificCase):\n"
                "    pass\n"
            )
            with self.assertRaisesRegex(ValueError, "cannot identify Odoo or unittest test base"):
                selection.odoo_test_classes(path)

    def test_existing_non_test_prefix_orm_classes_are_discovered(self):
        cases = {
            "addons/smart_construction_core/tests/test_submission_readiness_notice_p1.py":
                "SubmissionReadinessNoticeP1Tests",
            "addons/smart_core/tests/test_submission_readiness_notice_suppression.py":
                "SubmissionReadinessNoticeSuppressionTests",
        }
        for path, class_name in cases.items():
            with self.subTest(path=path):
                classes = selection.odoo_test_classes(selection.ROOT / path)
                self.assertEqual([node.name for node in classes], [class_name])

    def test_mixed_changed_files_keep_every_orm_test_class(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tests = root / "addons/example/tests"
            tests.mkdir(parents=True)
            first = tests / "test_localized_display.py"
            second = tests / "test_submission_readiness_notice_suppression.py"
            first.write_text(
                "from odoo.tests import TransactionCase\n"
                "class TestLocalizedDisplay(TransactionCase):\n"
                "    pass\n"
            )
            second.write_text(
                "from odoo.tests.common import TransactionCase\n"
                "class SubmissionReadinessNoticeSuppressionTests(TransactionCase):\n"
                "    pass\n"
            )
            with mock.patch.object(
                selection,
                "resolve_run",
                return_value=("run", {"baseline_sha": "a" * 40}),
            ), mock.patch.object(
                selection,
                "delta_paths",
                return_value=[
                    "addons/example/tests/test_localized_display.py",
                    "addons/example/tests/test_submission_readiness_notice_suppression.py",
                ],
            ):
                self.assertEqual(
                    selection.selection(root, "example"),
                    [
                        "/example:SubmissionReadinessNoticeSuppressionTests",
                        "/example:TestLocalizedDisplay",
                    ],
                )

    def test_missing_or_non_test_changes_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch.object(
                selection,
                "resolve_run",
                return_value=("run", {"baseline_sha": "a" * 40}),
            ), mock.patch.object(
                selection,
                "delta_paths",
                return_value=["addons/example/models/example.py"],
            ):
                with self.assertRaisesRegex(ValueError, "no changed test files"):
                    selection.selection(root, "example")


if __name__ == "__main__":
    unittest.main()
