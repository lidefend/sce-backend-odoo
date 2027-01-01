import importlib.util
import unittest
from unittest import mock
from pathlib import Path


TARGET = Path(__file__).with_name("daily_runtime_product_version.py")
SPEC = importlib.util.spec_from_file_location("daily_runtime_product_version", TARGET)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def row(version="", sha=""):
    return {"product_version": version, "deployment_sha": sha}


class DailyRuntimeProductVersionTest(unittest.TestCase):
    def test_new_revision_uses_frozen_version_even_after_a_higher_daily_rc(self):
        plan = MODULE.version_plan(
            [row("1.2.3-rc.40", "a" * 40), row("1.2.3-rc.40", "a" * 40)],
            base_version="1.2.3-rc.20",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "align")
        self.assertEqual(plan["product_version"], "1.2.3-rc.20")

    def test_same_revision_reuses_its_rc(self):
        plan = MODULE.version_plan(
            [row("1.2.3-rc.41", "b" * 40), row("1.2.3-rc.41", "b" * 40)],
            base_version="1.2.3-rc.41",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "reuse")
        self.assertEqual(plan["product_version"], "1.2.3-rc.41")

    def test_same_revision_reuses_after_duty_refresh_drops_the_secondary_sha(self):
        plan = MODULE.version_plan(
            [row("1.2.3-rc.41", "b" * 40), row("1.2.3-rc.41"), row("1.2.3-rc.41")],
            base_version="1.2.3-rc.41",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "reuse")
        self.assertEqual(plan["product_version"], "1.2.3-rc.41")

    def test_partial_prepare_repairs_without_double_increment(self):
        plan = MODULE.version_plan(
            [row("1.2.3-rc.41", "b" * 40), row("1.2.3-rc.40", "a" * 40)],
            base_version="1.2.3-rc.41",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "repair")
        self.assertEqual(plan["product_version"], "1.2.3-rc.41")

    def test_new_release_line_uses_the_declared_rc(self):
        plan = MODULE.version_plan(
            [row("1.7.2-rc.20", "a" * 40), row("1.7.2-rc.20", "a" * 40)],
            base_version="2.4.0-rc.1",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "align")
        self.assertEqual(plan["product_version"], "2.4.0-rc.1")

    def test_new_release_line_partial_write_repairs(self):
        plan = MODULE.version_plan(
            [row("2.4.0-rc.2", "b" * 40), row("1.7.2-rc.20", "a" * 40)],
            base_version="2.4.0-rc.2",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "repair")
        self.assertEqual(plan["product_version"], "2.4.0-rc.2")

    def test_new_release_line_retry_reuses(self):
        plan = MODULE.version_plan(
            [row("2.4.0-rc.2", "b" * 40), row("2.4.0-rc.2", "b" * 40)],
            base_version="2.4.0-rc.2",
            expected_sha="b" * 40,
        )
        self.assertEqual(plan["action"], "reuse")
        self.assertEqual(plan["product_version"], "2.4.0-rc.2")

    def test_base_drift_and_target_ambiguity_fail_closed(self):
        with self.assertRaisesRegex(MODULE.ProductVersionError, "BASE_DRIFT"):
            MODULE.version_plan(
                [row("2.0.0-rc.40", "a" * 40)],
                base_version="1.2.3-rc.41",
                expected_sha="b" * 40,
            )
        with self.assertRaisesRegex(MODULE.ProductVersionError, "TARGET_DRIFT"):
            MODULE.version_plan(
                [row("1.2.3-rc.41", "b" * 40), row("1.2.3-rc.42", "b" * 40)],
                base_version="1.2.3-rc.41",
                expected_sha="b" * 40,
            )

    def test_same_sha_does_not_perpetuate_a_server_allocated_number(self):
        plan = MODULE.version_plan([row("9.8.7-rc.31", "a" * 40)],
                                   base_version="9.8.7-rc.2", expected_sha="a" * 40)
        self.assertEqual(plan, {"action": "repair", "product_version": "9.8.7-rc.2", "rc_number": 2})

    def test_stable_and_next_candidate_never_invent_a_number(self):
        for before, version, rc in (
            ("9.8.7-rc.31", "9.8.7", None), ("9.8.7", "9.8.8-rc.1", 1),
        ):
            plan = MODULE.version_plan([row(before)], base_version=version, expected_sha="a" * 40)
            self.assertEqual((plan["product_version"], plan["rc_number"]), (version, rc))
        with self.assertRaisesRegex(MODULE.ProductVersionError, "BASE_DRIFT"):
            MODULE.version_plan([row("9.8.7")], base_version="9.8.7-rc.3", expected_sha="a" * 40)

    def test_override_cannot_change_source_or_cause_remote_writes(self):
        with mock.patch.dict(MODULE.os.environ, {"CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION": MODULE.CONFIRMATION}), \
                mock.patch.object(MODULE.subprocess, "check_output", return_value="9.8.7-rc.2") as git, \
                mock.patch.object(MODULE, "run_remote") as remote:
            with self.assertRaisesRegex(MODULE.ProductVersionError, "SOURCE_DRIFT"):
                MODULE.main(["--expected-sha", "a" * 40, "--base-version", "9.8.7", "--report", "unused"])
            self.assertEqual(git.call_args.args[0], ["git", "show", "a" * 40 + ":VERSION"])
            remote.assert_not_called()

    def test_embedded_remote_plan_matches_local_authority(self):
        program = MODULE.remote_program()
        compile(program, "<remote>", "exec")
        scope = {"re": MODULE.re}
        exec(MODULE.VERSION_PLAN_SOURCE, scope)
        for version in ("9.8.7-rc.2", "9.8.7"):
            args = dict(records=[row("9.8.7-rc.30")], expected_sha="a" * 40, base_version=version)
            self.assertEqual(scope["version_plan"](**args), MODULE.version_plan(**args))

    def test_remote_program_binds_together_duty_envs_and_build_env(self):
        program = MODULE.remote_program()
        for token in (
            "SC_PRODUCT_VERSION",
            "SC_DEPLOYMENT_SHA",
            "daily_runtime_duty_identity",
            "sc_daily-runtime-product-version.lock",
            "DAILY_PRODUCT_VERSION_READBACK_FAILED",
            'if plan["action"] != "reuse":',
        ):
            self.assertIn(token, program)

    def test_remote_program_is_one_quoted_shell_argument(self):
        result = type("Result", (), {
            "returncode": 0,
            "stdout": '{"status":"PASS"}',
            "stderr": "",
        })()
        with mock.patch.object(MODULE.subprocess, "run", return_value=result) as run:
            MODULE.run_remote(
                "sc-root",
                "a" * 40,
                ["demo", "platform_control"],
                "1.2.3-rc.20",
                "/opt/projects/repos/sce-product-odoo/.env.dev",
            )
        command = run.call_args.args[0]
        self.assertEqual(command[-2], "sc-root")
        self.assertTrue(command[-1].startswith("python3 -c "))
        self.assertIn("1.2.3-rc.20", command[-1])
        self.assertIn("demo platform_control", command[-1])


class DailySourceVersionTest(unittest.TestCase):
    def test_stable_source_revision_does_not_require_formal_publication(self):
        for expected_sha in ("a" * 40, "b" * 40):
            with self.subTest(expected_sha=expected_sha), \
                    mock.patch.object(MODULE.subprocess, "check_output", return_value="2.0.1\n") as git:
                self.assertEqual(MODULE.source_version(Path("/source"), expected_sha), "2.0.1")
                git.assert_called_once_with(
                    ["git", "show", expected_sha + ":VERSION"],
                    cwd=Path("/source"),
                    text=True,
                )

    def test_source_version_still_requires_the_exact_declared_version(self):
        with mock.patch.object(MODULE.subprocess, "check_output", return_value="not-a-version"):
            with self.assertRaisesRegex(MODULE.ProductVersionError, "DAILY_PRODUCT_VERSION_INVALID"):
                MODULE.source_version(Path("/source"), "a" * 40)

    def test_unavailable_source_revision_still_fails_closed(self):
        error = MODULE.subprocess.CalledProcessError(1, ["git", "show"])
        with mock.patch.object(MODULE.subprocess, "check_output", side_effect=error):
            with self.assertRaisesRegex(MODULE.ProductVersionError, "SOURCE_UNAVAILABLE"):
                MODULE.source_version(Path("/source"), "a" * 40)


if __name__ == "__main__":
    unittest.main()
