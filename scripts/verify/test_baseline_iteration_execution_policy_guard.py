#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import baseline_iteration_execution_policy_guard as guard
import construction_core_extension_intent_handlers_split_guard as handler_guard
import frontend_page_contract_boundary_guard as page_guard
from unittest import mock
import sys


class BaselineIterationExecutionPolicyGuardTests(unittest.TestCase):
    def test_scene_route_guard_rejects_missing_error_recovery(self) -> None:
        source = (page_guard.ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue").read_text(
            encoding="utf-8",
        )
        errors = []
        page_guard._check_scene_page_recovery(source, "ContractPageRoute.vue", errors)
        self.assertEqual(errors, [])
        page_guard._check_scene_page_recovery(
            source.replace(':on-retry="reload"', ""), "ContractPageRoute.vue", errors,
        )
        self.assertEqual(errors, ['ContractPageRoute.vue: missing token: :on-retry="reload"'])

    def fixture(self, root: Path) -> None:
        template = root / ".agent/runs/template/run.json"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(json.dumps({
            "schema_version": 2,
            "verification_responsibility": {
                "local_targeted": {
                    "status": "required",
                    "entrypoint": "make ci.local.iteration",
                    "reason": "affected checks",
                },
                "remote_integration": {
                    "status": "required",
                    "entrypoint": "exact-head required PR CI",
                    "reason": "current PR head against current base",
                },
                "scheduled_release": {
                    "status": "excluded",
                    "reason": "evaluated after mainline integration",
                },
            },
        }), encoding="utf-8")
        for relative, fragments in guard.DOCUMENT_REQUIREMENTS.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join((guard.MARKER, *fragments)), encoding="utf-8")
        for relative, targets in guard.MAKE_TARGET_REQUIREMENTS.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            text = "\n".join(f"{target}:" for target in targets)
            if relative == Path("make/codex.mk"):
                text = text.replace(
                    f"{guard.PR_PUSH_TEST_TARGET}:",
                    f"{guard.PR_PUSH_TEST_TARGET}:\n\t@{guard.PR_PUSH_TEST_COMMAND}",
                    1,
                )
            if relative == Path("make/ci.mk"):
                text += "\n" + guard.ITERATION_TARGET + ": " + " ".join(
                    item for item in guard.ITERATION_REQUIRED if " " not in item
                )
                text += "\n\t@git diff --check"
                text += "".join("\n\t@" + command for command in guard.EARLY_INTEGRATION_COMMANDS)
                text += "\n\t@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree"
                text += "\n" + guard.QUICK_TARGET + ": " + " ".join(guard.QUICK_DIRECT_REQUIRED)
                text += "\n" + guard.FREEZE_PREPARE_TARGET + ":"
                for step in guard.FREEZE_PREPARE_REQUIRED_ORDER:
                    text += f"\n\t@$(MAKE) --no-print-directory {step}"
                for owner, dependency in guard.TYPECHECK_CHAIN:
                    text += f"\n{owner}: {dependency}"
                for target, channel in guard.FAST_LANE_TARGETS.items():
                    text += (
                        f"\n{target}:"
                        f"\n\t@python3 scripts/verify/frontend_dev_incremental.py "
                        f"--execute-worktree {channel}"
                    )
            path.write_text(text, encoding="utf-8")
        frontend_make = root / "make/frontend.mk"
        frontend_make.parent.mkdir(parents=True, exist_ok=True)
        frontend_make.write_text(
            f"{guard.TYPECHECK_TARGET}:\n"
            f"\t@scripts/dev/{guard.TYPECHECK_COMMAND}\n"
            f"{guard.FRONTEND_INCREMENTAL_TEST_TARGET}:\n"
            f"\t@{guard.FRONTEND_INCREMENTAL_TEST_COMMAND}\n"
            f"{guard.FRONTEND_INCREMENTAL_PLAN_TARGET}:\n"
            "\t@python3 scripts/verify/frontend_dev_incremental.py --plan-worktree\n"
            f"{guard.FRONTEND_INCREMENTAL_EXECUTE_TARGET}:\n"
            "\t@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree\n",
            encoding="utf-8",
        )

    def test_complete_policy_passes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            self.assertEqual(guard.validate(root), [])

    def test_run_template_requires_three_lane_declaration(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / ".agent/runs/template/run.json"
            template = json.loads(path.read_text())
            template["verification_responsibility"].pop("remote_integration")
            path.write_text(json.dumps(template))
            self.assertTrue(any(
                "verification_responsibility" in error
                for error in guard.validate(root)
            ))
            template["verification_responsibility"] = {
                "local_targeted": {"status": "required", "reason": "affected checks"},
                "remote_integration": {
                    "status": "required",
                    "entrypoint": "exact-head required PR CI",
                    "reason": "current PR head against current base",
                },
                "scheduled_release": {
                    "status": "excluded",
                    "reason": "evaluated after mainline integration",
                },
            }
            path.write_text(json.dumps(template))
            self.assertIn(
                ".agent/runs/template/run.json: required local_targeted needs an entrypoint",
                guard.validate(root),
            )

    def test_early_checks_cannot_be_missing_commented_ignored_or_delayed(self) -> None:
        for command in guard.EARLY_INTEGRATION_COMMANDS:
            for mutation in ("missing", "comment", "ignore", "shell_success", "duplicate", "late"):
                with self.subTest(command=command, mutation=mutation), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    self.fixture(root)
                    path = root / "make/ci.mk"
                    text = path.read_text()
                    line = "\t@" + command
                    replacement = {"missing": "", "comment": "#" + line,
                                   "ignore": "\t-@" + command, "shell_success": line + " || true",
                                   "duplicate": line + "\n" + line, "late": ""}[mutation]
                    text = text.replace(line, replacement, 1)
                    if mutation == "late":
                        marker = "\t@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree"
                        text = text.replace(marker, marker + "\n" + line, 1)
                    path.write_text(text)
                    self.assertTrue(any("early integration check" in error for error in guard.validate(root)))

    def test_lanes_reject_unconditional_frontend_toolchain(self) -> None:
        for target in (
            "ci.local.iteration",
            "ci.local.backend.iteration",
            "ci.local.frontend.iteration",
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.fixture(root)
                path = root / "make/ci.mk"
                text = path.read_text()
                text = text.replace(
                    target + ":",
                    target + ": verify.frontend.systemic.convergence.static",
                    1,
                )
                path.write_text(text)
                self.assertTrue(any(
                    target in error
                    and "verify.frontend.systemic.convergence.static" in error
                    for error in guard.validate(root)
                ))

    def test_lane_coverage_must_be_planner_routed(self) -> None:
        command = guard.PLANNER_ROUTED_COMMANDS[0]
        for target in (
            "ci.local.iteration",
            "ci.local.backend.iteration",
            "ci.local.frontend.iteration",
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.fixture(root)
                path = root / "make/ci.mk"
                text = path.read_text()
                header = re.search(
                    rf"(?m)^{re.escape(target)}:[^\n]*\n",
                    text,
                )
                self.assertIsNotNone(header)
                text = (
                    text[:header.end()]
                    + "\t@" + command + "\n"
                    + text[header.end():]
                )
                path.write_text(text)
                self.assertTrue(any(
                    target in error
                    and "through the impact planner" in error
                    for error in guard.validate(root)
                ))

    def test_handler_import_stub_drift_is_explicit(self) -> None:
        module, names = next(iter(handler_guard.HANDLER_MODULES.items()))
        self.assertEqual(handler_guard.validate_handler_stubs(f"from {module} import {names[0]}"), [])
        for source in ("from odoo.addons.smart_construction_core.handlers.unregistered import NewHandler",
                       "from .handlers.unregistered import NewHandler",
                       f"from {module} import UnregisteredHandler"):
            with self.subTest(source=source):
                errors = handler_guard.validate_handler_stubs(source)
                self.assertEqual(len(errors), 1)
                self.assertIn("standalone handler stub missing", errors[0])

    def test_page_preflight_does_not_write_reports_even_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report = root / "report.md"
            report.write_text("preserved")
            with mock.patch.object(sys, "argv", ["guard", "--check-only"]), \
                 mock.patch.object(page_guard, "REPORT_MD", report), \
                 mock.patch.object(page_guard, "REPORT_JSON", root / "absent.json"), \
                 mock.patch.object(page_guard, "_read", return_value=""), \
                 mock.patch("builtins.print"):
                self.assertEqual(page_guard.main(), 1)
            self.assertEqual(report.read_text(), "preserved")
            self.assertFalse((root / "absent.json").exists())

    def test_missing_rule_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "AGENTS.md"
            path.write_text(guard.MARKER, encoding="utf-8")
            self.assertTrue(any("missing locked rule" in error for error in guard.validate(root)))

    def test_every_locked_document_rule_is_enforced(self) -> None:
        for relative, fragments in guard.DOCUMENT_REQUIREMENTS.items():
            for fragment in fragments:
                with self.subTest(relative=str(relative), fragment=fragment):
                    with tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        self.fixture(root)
                        path = root / relative
                        text = path.read_text(encoding="utf-8")
                        path.write_text(text.replace(fragment, "", 1), encoding="utf-8")
                        errors = guard.validate(root)
                        self.assertIn(
                            f"{relative}: missing locked rule {fragment!r}",
                            errors,
                        )

    def test_missing_authoritative_target_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/runtime_ops.mk"
            path.write_text("acceptance.module.upgrade:\n", encoding="utf-8")
            self.assertTrue(any("authoritative target missing" in error for error in guard.validate(root)))

    def test_iteration_target_rejects_broad_inner_loop_gate(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    guard.ITERATION_TARGET + ":",
                    guard.ITERATION_TARGET + ": security.personal_data_scan",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.iteration includes forbidden broad gate 'security.personal_data_scan'",
                guard.validate(root),
            )

    def test_iteration_target_rejects_plan_only_execution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    "frontend_dev_incremental.py --execute-worktree",
                    "frontend_dev_incremental.py --plan-worktree",
                    1,
                ),
                encoding="utf-8",
            )
            errors = guard.validate(root)
            self.assertTrue(any("missing lightweight contract" in error for error in errors))
            self.assertTrue(any("forbidden broad gate" in error for error in errors))

    def test_iteration_target_requires_frontend_l2_execution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    "python3 scripts/verify/frontend_dev_incremental.py --execute-worktree",
                    "echo no-l2-plan",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.iteration missing lightweight contract "
                "'frontend_dev_incremental.py --execute-worktree'",
                guard.validate(root),
            )

    def test_iteration_policy_follows_telemetry_execution_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            text = path.read_text(encoding="utf-8")
            public = guard._target_block(text, guard.ITERATION_TARGET)
            execute = public.replace(
                guard.ITERATION_TARGET + ":",
                guard.ITERATION_EXECUTE_TARGET + ":",
                1,
            )
            wrapper = (
                f"{guard.ITERATION_TARGET}: guard.prod.forbid\n"
                "\t@python3 scripts/ops/local_iteration_lane.py "
                f"{guard.ITERATION_TARGET} -- $(MAKE) --no-print-directory "
                f"{guard.ITERATION_EXECUTE_TARGET}"
            )
            path.write_text(
                text.replace(public, wrapper + "\n\n" + execute),
                encoding="utf-8",
            )
            self.assertEqual(guard.validate(root), [])

            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    "\t@python3 scripts/verify/frontend_dev_incremental.py "
                    "--execute-worktree",
                    "",
                ),
                encoding="utf-8",
            )
            self.assertTrue(any(
                "missing lightweight contract" in error
                for error in guard.validate(root)
            ))

    def test_quick_target_requires_deduplicated_frontend_prerequisites(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    " " + guard.QUICK_DIRECT_REQUIRED[1],
                    "",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.quick.run missing deduplicated prerequisite "
                "'verify.frontend.lint.src'",
                guard.validate(root),
            )

    def test_quick_target_requires_incremental_planner_unit_suite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    " " + guard.FRONTEND_INCREMENTAL_TEST_TARGET,
                    "",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.quick.run missing deduplicated prerequisite "
                f"'{guard.FRONTEND_INCREMENTAL_TEST_TARGET}'",
                guard.validate(root),
            )

    def test_freeze_prepare_requires_all_steps_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            text = path.read_text(encoding="utf-8")
            first, second = guard.FREEZE_PREPARE_REQUIRED_ORDER[:2]
            text = text.replace(
                f"\t@$(MAKE) --no-print-directory {first}\n"
                f"\t@$(MAKE) --no-print-directory {second}",
                f"\t@$(MAKE) --no-print-directory {second}\n"
                f"\t@$(MAKE) --no-print-directory {first}",
                1,
            )
            path.write_text(text, encoding="utf-8")
            self.assertIn(
                "make/ci.mk: ci.delivery.freeze.prepare generated-evidence steps are out of order",
                guard.validate(root),
            )

    def test_incremental_planner_unit_target_is_registered(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/frontend.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    guard.FRONTEND_INCREMENTAL_TEST_COMMAND,
                    "echo missing-unit-suite",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/frontend.mk: verify.frontend.dev.incremental.unit must invoke its unit suite exactly once",
                guard.validate(root),
            )

    def test_incremental_plan_and_execute_targets_are_distinct_and_registered(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/frontend.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    f"{guard.FRONTEND_INCREMENTAL_EXECUTE_TARGET}:\n"
                    "\t@python3 scripts/verify/frontend_dev_incremental.py --execute-worktree",
                    f"{guard.FRONTEND_INCREMENTAL_EXECUTE_TARGET}:\n"
                    "\t@python3 scripts/verify/frontend_dev_incremental.py --plan-worktree",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                f"make/frontend.mk: {guard.FRONTEND_INCREMENTAL_EXECUTE_TARGET} "
                "must invoke --execute-worktree exactly once",
                guard.validate(root),
            )

    def test_push_self_test_target_is_registered(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/codex.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    guard.PR_PUSH_TEST_COMMAND,
                    "echo missing-push-self-test",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/codex.mk: verify.pr.push.unit must invoke its self-test exactly once",
                guard.validate(root),
            )

    def test_quick_target_rejects_direct_strict_typecheck_edge(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    guard.QUICK_TARGET + ":",
                    guard.QUICK_TARGET + ": verify.frontend.typecheck.strict",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.quick.run duplicates transitive prerequisite "
                "'verify.frontend.typecheck.strict'",
                guard.validate(root),
            )

    def test_quick_target_requires_complete_strict_typecheck_chain(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            owner, dependency = guard.TYPECHECK_CHAIN[-1]
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    f"{owner}: {dependency}",
                    f"{owner}:",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                f"make/ci.mk: strict typecheck chain broken: {owner} -> {dependency}",
                guard.validate(root),
            )

    def test_quick_target_rejects_repeated_frontend_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root)
            path = root / "make/ci.mk"
            quick_line = guard.QUICK_TARGET + ": " + " ".join(guard.QUICK_DIRECT_REQUIRED)
            path.write_text(
                path.read_text(encoding="utf-8").replace(
                    quick_line,
                    quick_line
                    + "\n\t@scripts/dev/pnpm_exec.sh -C frontend/apps/web typecheck:strict",
                    1,
                ),
                encoding="utf-8",
            )
            self.assertIn(
                "make/ci.mk: ci.local.quick.run repeats prerequisite command "
                "'pnpm_exec.sh -C frontend/apps/web typecheck:strict'",
                guard.validate(root),
            )


if __name__ == "__main__":
    unittest.main()
