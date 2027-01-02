from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from scripts.dev import run_changed_odoo_tests as runner


class RunChangedOdooTestsTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, GITHUB_ACTIONS="false")
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LOCAL_TEST_EXPECTED_HEAD", None)

    def test_tagged_selector_maps_back_to_executed_class_identity(self):
        self.assertEqual(
            runner.class_identity(
                "p0_probe/smart_construction_acceptance_fixture:TestProbe",
                "smart_construction_acceptance_fixture",
            ),
            "/smart_construction_acceptance_fixture:TestProbe",
        )

    def test_verified_iteration_scope_reaches_actual_class_selection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('Prior', 'Current'):
                path = root / f'addons/example/tests/test_{name.lower()}.py'
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(f'from odoo.tests.common import TransactionCase\nclass Test{name}(TransactionCase):\n    pass\n')
            current = ['addons/example/tests/test_current.py']
            with mock.patch.object(runner, 'resolve_run', return_value=('run', {'baseline_sha': 'a' * 40})), \
                    mock.patch.object(runner, 'iteration_scope', return_value=('b' * 40, 'verified_incremental_receipt', current)) as scope, \
                    mock.patch.object(runner.changed_odoo_tests, 'delta_paths', side_effect=AssertionError('must not widen to original run')):
                self.assertEqual(runner.plan(root), {'example': ['/example:TestCurrent']})
                scope.assert_called_once_with(root, {'baseline_sha': 'a' * 40}, replay_closed_delta=True)

    def test_plan_keeps_changed_tests_even_when_production_code_changed(self):
        paths = [
            "addons/smart_construction_core/tests/test_one.py",
            "addons/smart_construction_acceptance_fixture/tests/test_fixture.py",
            "addons/smart_construction_acceptance_fixture/tools/fixture_tools.py",
            "addons/smart_core/handlers/handler.py",
            "addons/smart_core/tests/test_two.py",
        ]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in paths:
                if relative.endswith(".py"):
                    path = root / relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("", encoding="utf-8")
            with mock.patch.object(
                    runner,
                    "resolve_run",
                    return_value=("run", {"baseline_sha": "a" * 40}),
                ), \
                mock.patch.object(runner, "iteration_scope", return_value=("b" * 40, "verified_incremental_receipt", paths)), \
                mock.patch.object(
                    runner.changed_odoo_tests,
                    "odoo_test_classes",
                    return_value=[object()],
                ), \
                mock.patch.object(
                    runner.changed_odoo_tests,
                    "selection",
                    return_value=["/module:TestOne"],
                ) as selection:
                result = runner.plan(root)
        self.assertEqual(
            result,
            {
                "smart_construction_acceptance_fixture": ["/module:TestOne"],
                "smart_construction_core": ["/module:TestOne"],
                "smart_core": ["/module:TestOne"],
            },
        )
        self.assertEqual(selection.call_count, 3)
        for call in selection.call_args_list:
            self.assertEqual(call.kwargs["paths"], paths)

    def test_plan_ignores_offline_unittest_files(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(
                    runner,
                    "resolve_run",
                    return_value=("run", {"baseline_sha": "a" * 40}),
                ), \
                mock.patch.object(
                    runner,
                    "iteration_scope",
                    return_value=("b" * 40, "verified_incremental_receipt", ["addons/smart_core/tests/test_offline.py"]),
                ), \
                mock.patch.object(
                    runner.changed_odoo_tests,
                    "odoo_test_classes",
                    return_value=[],
                ):
            self.assertEqual(runner.plan(Path(directory)), {})

    def test_empty_plan_and_first_failure_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(runner.run(root, {}), 2)
            failed = mock.Mock(returncode=7)
            with mock.patch.object(
                runner,
                "test_surface_fingerprint",
                return_value="b" * 64,
            ), mock.patch.object(
                runner,
                "complete_template_module",
                return_value="smart_construction_scene",
            ), mock.patch.dict(
                os.environ,
                {"LOCAL_TEST_TEMPLATE_UPGRADE": "0"},
            ), mock.patch.object(
                runner.subprocess,
                "run",
                side_effect=[
                    mock.Mock(stdout="a" * 40 + "\n"),
                    failed,
                ],
            ) as execute:
                self.assertEqual(
                    runner.run(
                        root,
                        {
                            "smart_core": ["/smart_core:TestOne"],
                            "smart_construction_core": ["/smart_construction_core:TestTwo"],
                        },
                    ),
                    7,
                )
            self.assertEqual(execute.call_count, 2)
            env = execute.call_args.kwargs["env"]
            self.assertEqual(
                env["LOCAL_TEST_TEMPLATE_MODULE"],
                "smart_construction_scene",
            )
            self.assertEqual(env["LOCAL_TEST_REUSE_DATABASE"], "1")
            self.assertEqual(env["LOCAL_TEST_TEMPLATE_UPGRADE"], "1")

    def test_runtime_distinguishes_product_fact_modes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = root / "profile"
            profile.touch()
            identity = runner.local.test_identity(root)
            with mock.patch.dict(os.environ, LOCAL_TEST_ENV_FILE=str(profile)), mock.patch.object(
                runner.local, "managed_runtime", return_value=({}, identity, "profile", {}, [], {}),
            ), mock.patch.object(runner.local, "image_identity", return_value="image"):
                for mode in ("iteration", "release"):
                    with mock.patch.dict(os.environ, SC_PRODUCT_FACT_RELEASE_MODE=mode):
                        self.assertEqual(
                            runner.current_runtime(
                                root,
                                "example",
                                "smart_construction_scene",
                            )["product_fact_release_mode"],
                            mode,
                        )

    @staticmethod
    def valid_execution():
        return dict(
            head_unchanged=True, frozen_inputs=True, fresh_database=True, transient_application_state=True,
            process_status=0, guard_status=0, cleanup="absent", upgrade_rehearsal=[],
            order="forward", seed=20261026, product_fact_release_mode="iteration",
            cases=["smart_core.tests.test_one:TestOne.test_a", "smart_core.tests.test_one:TestOne.test_b"],
            execution_order=["smart_core.tests.test_one:TestOne.test_a", "smart_core.tests.test_one:TestOne.test_b"],
            attempt_database="attempt",
            packages_sha256="1" * 64, profile_sha256="2" * 64, image_id="test-image",
        )

    @mock.patch.object(runner, "current_runtime", return_value={"profile_sha256": "2" * 64, "image_id": "test-image"})
    def test_receipt_reuse_requires_exact_selection_source_and_log_bytes(self, runtime):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / ".runtime/test-baseline/1/odoo.log"
            log.parent.mkdir(parents=True)
            log.write_text(
                "LOCAL_TEST_PACKAGES=" + "1" * 64 + "\nLOCAL_TEST_RELEASE_MODE=iteration\n"
                "LOCAL_TEST_ORDER=forward seed=20261026\n"
                " INFO attempt odoo.addons.smart_core.tests.test_one: Starting TestOne.test_a ...\n"
                " INFO attempt odoo.addons.smart_core.tests.test_one: Starting TestOne.test_b ...\n"
            )
            receipt = root / ".runtime/test-baseline/1/receipt.json"
            payload = {
                **self.valid_execution(),
                "status": "passed",
                "head": "a" * 40,
                "source_fingerprint": "b" * 64,
                "test_surface_fingerprint": "b" * 64,
                "test_surface_unchanged": True,
                "source_unchanged": True,
                "profile_unchanged": True,
                "image_unchanged": True,
                "module": "smart_core",
                "tags": "/smart_core:TestOne",
                "count": 2,
                "log": ".runtime/test-baseline/1/odoo.log",
                "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            }
            receipt.write_text(json.dumps(payload))
            self.assertEqual(
                runner.reusable_receipt(
                    root,
                    "smart_core",
                    ["/smart_core:TestOne"],
                    head="a" * 40,
                    test_surface_fingerprint="b" * 64,
                    template_module="smart_construction_scene",
                ),
                ".runtime/test-baseline/1/receipt.json",
            )
            with mock.patch.dict(os.environ, GITHUB_ACTIONS="true"), mock.patch.object(
                runner.local, "candidate_head", return_value="a" * 40,
            ):
                for fields, allowed in (({}, False), ({"formal_candidate": True, "dirty": "modified"}, False),
                                        ({"formal_candidate": True, "dirty": ""}, True)):
                    receipt.write_text(json.dumps({**payload, **fields}))
                    self.assertEqual(bool(runner.reusable_receipt(
                        root, "smart_core", ["/smart_core:TestOne"], head="a" * 40,
                        test_surface_fingerprint="b" * 64,
                        template_module="smart_construction_scene",
                    )), allowed)
            # A rewritten receipt may match the requested runtime but must also match the log.
            for fields in ({"order": "reverse"}, {"seed": 1234}, {"product_fact_release_mode": "release"},
                           {"execution_order": list(reversed(payload["execution_order"]))}):
                with self.subTest(fields=fields):
                    runtime.return_value = fields
                    receipt.write_text(json.dumps({**payload, **fields}))
                    self.assertFalse(runner.reusable_receipt(
                        root, "smart_core", ["/smart_core:TestOne"], head="a" * 40,
                        test_surface_fingerprint="b" * 64,
                        template_module="smart_construction_scene",
                    ))
            runtime.return_value = {"profile_sha256": "2" * 64, "image_id": "test-image",
                                    "product_fact_release_mode": "release"}
            receipt.write_text(json.dumps(payload))
            self.assertFalse(runner.reusable_receipt(
                root, "smart_core", ["/smart_core:TestOne"], head="a" * 40,
                test_surface_fingerprint="b" * 64,
                template_module="smart_construction_scene",
            ))
            runtime.return_value["product_fact_release_mode"] = "iteration"
            for key, changed in (("test_surface_fingerprint", "f" * 64), ("head_unchanged", False), ("source_unchanged", False),
                                 ("image_id", "other"), ("profile_sha256", "3" * 64),
                                 ("frozen_inputs", False), ("count", True), ("count", 1),
                                 ("packages_sha256", "missing"), ("attempt_database", "other"),
                                 ("test_surface_unchanged", False), ("tags", "/smart_core:TestTwo"),
                                 ("cleanup", "failed"), ("guard_status", 1), ("log", "../other")):
                with self.subTest(key=key, changed=changed):
                    receipt.write_text(json.dumps({**payload, key: changed}))
                    self.assertEqual(runner.reusable_receipt(
                        root, "smart_core", ["/smart_core:TestOne"], head="a" * 40,
                        test_surface_fingerprint="b" * 64,
                        template_module="smart_construction_scene",
                    ), "")
            receipt.write_text(json.dumps(payload))
            log.write_text("changed\n")
            self.assertEqual(
                runner.reusable_receipt(
                    root,
                    "smart_core",
                    ["/smart_core:TestOne"],
                    head="a" * 40,
                    test_surface_fingerprint="b" * 64,
                    template_module="smart_construction_scene",
                ),
                "",
            )

    @mock.patch.object(runner, "current_runtime", return_value={"profile_sha256": "2" * 64, "image_id": "test-image"})
    def test_receipt_can_survive_a_descendant_commit_with_the_same_test_surface(self, runtime):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / ".runtime/test-baseline/1/odoo.log"
            log.parent.mkdir(parents=True)
            log.write_text(
                "LOCAL_TEST_PACKAGES=" + "1" * 64 + "\nLOCAL_TEST_RELEASE_MODE=iteration\n"
                "LOCAL_TEST_ORDER=forward seed=20261026\n"
                " INFO attempt odoo.addons.smart_core.tests.test_one: Starting TestOne.test_a ...\n"
                " INFO attempt odoo.addons.smart_core.tests.test_one: Starting TestOne.test_b ...\n"
            )
            receipt = root / ".runtime/test-baseline/1/receipt.json"
            receipt.write_text(json.dumps({
                **self.valid_execution(),
                "status": "passed",
                "head": "a" * 40,
                "source_fingerprint": "c" * 64,
                "test_surface_fingerprint": "b" * 64,
                "test_surface_unchanged": True,
                "source_unchanged": True,
                "profile_unchanged": True,
                "image_unchanged": True,
                "module": "smart_core",
                "tags": "/smart_core:TestOne",
                "count": 2,
                "log": ".runtime/test-baseline/1/odoo.log",
                "log_sha256": hashlib.sha256(log.read_bytes()).hexdigest(),
            }))
            with mock.patch.object(
                runner.subprocess,
                "run",
                return_value=mock.Mock(returncode=0),
            ) as execute:
                self.assertEqual(
                    runner.reusable_receipt(
                        root,
                        "smart_core",
                        ["/smart_core:TestOne"],
                        head="d" * 40,
                        test_surface_fingerprint="b" * 64,
                        template_module="smart_construction_scene",
                    ),
                    ".runtime/test-baseline/1/receipt.json",
                )
            self.assertEqual(
                execute.call_args.args[0],
                ["git", "merge-base", "--is-ancestor", "a" * 40, "d" * 40],
            )

    def test_aggregate_summary_reports_reused_and_executed_test_counts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            head = mock.Mock(stdout="a" * 40 + "\n", returncode=0)
            executed = mock.Mock(returncode=0)
            stdout = io.StringIO()
            with mock.patch.object(
                runner,
                "test_surface_fingerprint",
                return_value="b" * 64,
            ), mock.patch.object(
                runner,
                "complete_template_module",
                return_value="smart_construction_scene",
            ), mock.patch.object(
                runner,
                "reusable_receipt",
                side_effect=[
                    ".runtime/test-baseline/reused/receipt.json",
                    "",
                    ".runtime/test-baseline/executed/receipt.json",
                ],
            ), mock.patch.object(
                runner,
                "receipt_count",
                side_effect=[5, 7],
            ), mock.patch.object(
                runner.subprocess,
                "run",
                side_effect=[head, executed],
            ), redirect_stdout(stdout):
                code = runner.run(
                    root,
                    {
                        "smart_core": ["/smart_core:TestOne"],
                        "smart_construction_core": ["/smart_construction_core:TestTwo"],
                    },
                )
            self.assertEqual(0, code)
            self.assertIn(
                "[changed-tests] PASS tests=12 modules=2 reused=1 executed=1",
                stdout.getvalue(),
            )


if __name__ == "__main__":
    unittest.main()
