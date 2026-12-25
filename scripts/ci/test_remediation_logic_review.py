from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.ci import remediation_logic_review as review


class Repository:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n    return value\n",
        )
        self.write(
            "Makefile",
            "verify.existing:\n\t@true\n",
        )
        self.write(
            "config/ops/example.json",
            '{"existing": true}\n',
        )
        self.write(
            "scripts/ops/empty.py",
            "",
        )
        self.write(
            "frontend/apps/web/src/runtime.ts",
            "export const existing = value => value;\n",
        )
        self.git("add", ".")
        self.git("commit", "-q", "-m", "base")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.git("switch", "-q", "-c", "fix/example")

    def git(self, *arguments: str) -> str:
        return subprocess.check_output(
            ["git", *arguments],
            cwd=self.root,
            text=True,
        )

    def write(self, path: str, value: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value, encoding="utf-8")

    def commit(self, message: str = "fix: example") -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def commit_files(
        self,
        files: dict[str, str | None],
        message: str,
    ) -> str:
        for path, value in files.items():
            if value is None:
                (self.root / path).unlink()
            else:
                self.write(path, value)
        return self.commit(message)

    def merge_main(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "merge", "--no-edit", "main"],
            cwd=self.root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

    def assess(self, head: str, head_ref: str = "fix/example") -> dict:
        return review.assess(
            self.root,
            self.base,
            head,
            head_ref,
        )


class RemediationLogicReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.repo = Repository(Path(self.temporary.name))

    def test_feature_branch_is_not_a_remediation_candidate(self) -> None:
        self.repo.write(
            "scripts/ops/new_runtime.py",
            "def added():\n    return True\n",
        )
        head = self.repo.commit()
        result = self.repo.assess(head, "feature/new-runtime")
        self.assertEqual(result["status"], "not_required")

    def test_changing_only_the_existing_body_is_allowed(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n    return value if value is not None else 0\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "convergence_only")
        self.assertEqual(result["violations"], [])

    def test_new_runtime_function_is_blocked(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n    return value\n\n"
            "def added():\n    return True\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_definition_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_review_uses_the_merge_base_when_the_target_branch_advanced(self) -> None:
        value = (
            "def existing(value):\n    return value\n\n"
            "def added():\n    return True\n"
        )
        self.repo.write("scripts/ops/runtime.py", value)
        fix_head = self.repo.commit()
        self.repo.git("switch", "-q", "main")
        self.repo.write("scripts/ops/runtime.py", value)
        target_head = self.repo.commit("target advanced")
        result = self.repo.assess(
            fix_head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(
            review.assess(
                self.repo.root,
                target_head,
                fix_head,
                "fix/example",
            )["status"],
            "blocked",
        )

    def test_public_parameter_expansion_is_blocked(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value, extra=None):\n    return value\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "callable_api_expanded",
            {item["kind"] for item in result["violations"]},
        )

    def test_renamed_parameter_plus_new_parameter_is_blocked(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(renamed, extra=None):\n    return renamed\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "callable_api_expanded",
            {item["kind"] for item in result["violations"]},
        )

    def test_function_added_to_an_empty_module_is_blocked(self) -> None:
        self.repo.write(
            "scripts/ops/empty.py",
            "def added():\n    return True\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_definition_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_unparenthesized_single_parameter_arrow_is_blocked(self) -> None:
        self.repo.write(
            "frontend/apps/web/src/runtime.ts",
            "export const existing = value => value;\n"
            "export const added = value => value;\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_function_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_new_runtime_file_is_blocked(self) -> None:
        self.repo.write(
            "addons/smart_core/handlers/new_adapter.py",
            "class NewAdapter:\n    pass\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(
            result["violations"][0]["kind"],
            "runtime_file_added",
        )

    def test_new_make_target_is_blocked(self) -> None:
        self.repo.write(
            "Makefile",
            "verify.existing:\n\t@true\n\n"
            "verify.added:\n\t@true\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "make_target_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_new_config_key_is_blocked(self) -> None:
        self.repo.write(
            "config/ops/example.json",
            '{"existing": true, "new_policy": "parallel"}\n',
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "config_key_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_test_only_change_is_allowed(self) -> None:
        self.repo.write(
            "scripts/ops/test_runtime.py",
            "def test_existing():\n"
            "    helper = lambda: True\n"
            "    assert helper()\n",
        )
        result = self.repo.assess(self.repo.commit())
        self.assertEqual(result["status"], "convergence_only")

    def test_governance_commit_can_add_governance_logic_only(self) -> None:
        self.repo.write(
            "scripts/ci/new_guard.py",
            "def guard():\n    return True\n",
        )
        head = self.repo.commit("governance: add review gate")
        result = self.repo.assess(head)
        self.assertEqual(result["status"], "convergence_only")
        self.assertEqual(
            result["governance_paths"],
            ["scripts/ci/new_guard.py"],
        )

    def test_later_fix_commit_cannot_reuse_governance_exemption(self) -> None:
        self.repo.write(
            "scripts/ci/new_guard.py",
            "def guard():\n    return True\n",
        )
        self.repo.commit("governance: add review gate")
        self.repo.write(
            "scripts/ci/new_guard.py",
            "def guard():\n    return True\n\n"
            "def later_addition():\n    return True\n",
        )
        head = self.repo.commit("fix: extend the governance file")
        result = self.repo.assess(head)
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_definition_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_worktree_cannot_reuse_committed_governance_exemption(self) -> None:
        self.repo.write(
            "scripts/ci/new_guard.py",
            "def guard():\n    return True\n",
        )
        self.repo.commit("governance: add review gate")
        self.repo.write(
            "scripts/ci/new_guard.py",
            "def guard():\n    return True\n\n"
            "def uncommitted_addition():\n    return True\n",
        )
        result = review.assess_worktree(
            self.repo.root,
            self.repo.base,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_definition_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_governance_label_cannot_exempt_product_logic(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n    return value\n\n"
            "def product_addition():\n    return True\n",
        )
        head = self.repo.commit("governance: misleadingly add product logic")
        result = self.repo.assess(head)
        self.assertEqual(result["status"], "blocked")

    def test_merge_resolution_addition_is_blocked(self) -> None:
        self.repo.git("switch", "-q", "main")
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n"
            "    return value if value is not None else 0\n",
        )
        main_head = self.repo.commit("main: converge runtime value")
        self.repo.git("switch", "-q", "fix/example")
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n"
            "    return value if value else 0\n",
        )
        self.repo.commit("fix: converge runtime value")
        merge = subprocess.run(
            ["git", "merge", "--no-edit", "main"],
            cwd=self.repo.root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertNotEqual(merge.returncode, 0)
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n"
            "    return value if value is not None else 0\n\n"
            "def conflict_addition():\n"
            "    return True\n",
        )
        self.repo.git("add", "scripts/ops/runtime.py")
        self.repo.git(
            "commit",
            "-q",
            "-m",
            "governance: merge with an added runtime resolver",
        )
        head = self.repo.git("rev-parse", "HEAD").strip()
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_definition_added",
            {item["kind"] for item in result["violations"]},
        )
        self.assertEqual(result["governance_paths"], [])

    def test_merge_from_mainline_does_not_claim_its_existing_runtime_logic(self) -> None:
        self.repo.write(
            "scripts/ops/runtime.py",
            "def existing(value):\n"
            "    return value if value is not None else value\n",
        )
        self.repo.commit("fix: preserve existing value")
        self.repo.git("switch", "-q", "main")
        mainline = (
            "def existing(value):\n"
            "    return value\n\n"
            "def mainline_addition():\n"
            "    return True\n"
        )
        self.repo.write("scripts/ops/runtime.py", mainline)
        main_head = self.repo.commit("main: add released runtime logic")
        self.repo.git("switch", "-q", "fix/example")
        merge = subprocess.run(
            ["git", "merge", "--no-edit", "main"],
            cwd=self.repo.root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertNotEqual(merge.returncode, 0)
        self.repo.write("scripts/ops/runtime.py", mainline)
        self.repo.git("add", "scripts/ops/runtime.py")
        self.repo.git("commit", "-q", "-m", "Merge main into fix/example")
        head = self.repo.git("rev-parse", "HEAD").strip()
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "convergence_only")
        self.assertEqual(result["violations"], [])

    def test_clean_conflict_resolution_without_new_structure_is_allowed(self) -> None:
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n"
                ),
            },
            "main: converge existing body",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value or 0\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "convergence_only")
        self.assertEqual(result["violations"], [])

    def test_multiple_merge_resolution_definitions_are_all_blocked(self) -> None:
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n"
                ),
            },
            "main: converge existing body",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value\n\n"
                    "def first_addition():\n"
                    "    return True\n\n"
                    "def second_addition():\n"
                    "    return True\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        details = {
            item["detail"]: item["kind"]
            for item in result["violations"]
        }
        self.assertEqual(
            details.get("function:first_addition"),
            "runtime_definition_added",
        )
        self.assertEqual(
            details.get("function:second_addition"),
            "runtime_definition_added",
        )

    def test_merge_resolution_parameter_rename_and_addition_is_blocked(self) -> None:
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n"
                ),
            },
            "main: converge existing body",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(renamed, extra=None):\n"
                    "    return renamed\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "callable_api_expanded",
            {item["kind"] for item in result["violations"]},
        )

    def test_merge_resolution_addition_in_mainline_new_file_is_blocked(self) -> None:
        runtime = "def existing(value):\n    return value\n"
        mainline_module = "def mainline_existing():\n    return True\n"
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n"
                ),
                "scripts/ops/mainline.py": mainline_module,
            },
            "main: add released module",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": runtime,
                "scripts/ops/mainline.py": (
                    mainline_module
                    + "\ndef conflict_addition():\n    return True\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "function:conflict_addition",
            {item["detail"] for item in result["violations"]},
        )

    def test_merge_resolution_addition_after_delete_modify_conflict_is_blocked(self) -> None:
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {"scripts/ops/runtime.py": None},
            "main: retire runtime module",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value is not None else 0\n\n"
                    "def conflict_addition():\n"
                    "    return True\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "function:conflict_addition",
            {item["detail"] for item in result["violations"]},
        )

    def test_merge_resolution_cannot_expand_mainline_function_signature(self) -> None:
        self.repo.git("switch", "-q", "main")
        main_head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value\n\n"
                    "def mainline_addition():\n"
                    "    return True\n"
                ),
            },
            "main: add released runtime logic",
        )
        self.repo.git("switch", "-q", "fix/example")
        self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value if value else 0\n"
                ),
            },
            "fix: converge existing body",
        )
        self.assertNotEqual(self.repo.merge_main().returncode, 0)
        head = self.repo.commit_files(
            {
                "scripts/ops/runtime.py": (
                    "def existing(value):\n"
                    "    return value\n\n"
                    "def mainline_addition(extra=None):\n"
                    "    return extra\n"
                ),
            },
            "Merge main into fix/example",
        )
        result = review.assess(
            self.repo.root,
            main_head,
            head,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "callable_api_expanded",
            {item["kind"] for item in result["violations"]},
        )

    def test_uncommitted_runtime_file_is_blocked(self) -> None:
        self.repo.write(
            "addons/smart_core/handlers/new_adapter.py",
            "class NewAdapter:\n    pass\n",
        )
        result = review.assess_worktree(
            self.repo.root,
            self.repo.base,
            "fix/example",
        )
        self.assertEqual(result["status"], "blocked")
        self.assertIn(
            "runtime_file_added",
            {item["kind"] for item in result["violations"]},
        )

    def test_binary_acceptance_evidence_under_docs_is_allowed(self) -> None:
        target = self.repo.root / "docs" / "acceptance.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
        result = review.assess_worktree(
            self.repo.root,
            self.repo.base,
            "fix/example",
        )
        self.assertEqual(result["status"], "convergence_only")


if __name__ == "__main__":
    unittest.main()
