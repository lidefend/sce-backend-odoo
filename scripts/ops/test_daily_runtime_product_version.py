import importlib.util
import json
import sys
import tempfile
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


class DailyStablePublicationTest(unittest.TestCase):
    """Read the existing publisher's manifest and release notes with offline remotes."""

    def setUp(self):
        with mock.patch.object(sys, "path", [str(MODULE.ROOT / "scripts/release"), *sys.path]):
            import release_publication as pub
        self.pub = pub
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.sha, self.tree = "a" * 40, "b" * 40
        self.version = "9.8.7"
        attempt = self.root / "artifacts/release/candidates" / self.version / "publications" / pub.publication_id()
        attempt.mkdir(parents=True)
        self.report = attempt / "publication-report.json"
        self.manifest = attempt / "publication-manifest.json"
        candidate = pub.publication_id()
        tag = "v" + self.version
        release = {"tag": tag, "url": "https://example.invalid/releases/" + tag}
        identity = {
            "version": self.version, "candidate_source_sha": self.sha, "candidate_source_tree": self.tree,
            "candidate_attempt_id": candidate, "publication_tool_source_sha": "d" * 40,
            "expected_live_main_sha": "e" * 40, "candidate_frontend_image_content_id": "sha256:" + "f" * 64,
        }
        for key in ("manifest", "report", "archive", "sbom", "frontend_archive", "frontend_sbom"):
            identity["candidate_" + key + "_sha256"] = "c" * 64
        external = {"release": release, "tags": {"github": self.sha, "gitee": self.sha}}
        for group, registry, letter in (("registry", pub.REGISTRY_REPOSITORY, "a"),
                                        ("frontend_registry", pub.FRONTEND_REGISTRY_REPOSITORY, "b")):
            external[group] = {"digest": "sha256:" + letter * 64,
                               "tags": [f"{registry}:{self.version}", f"{registry}:sha-{self.sha[:12]}"]}
        report = {
            "schema_version": "release_publication_report.v1", "state": "PUBLICATION_COMPLETE",
            "publication_attempt_id": attempt.name, "PUBLICATION_COMPLETE": True,
            "identity": identity, "external": external,
        }
        writer = mock.Mock(attempt_dir=attempt, state=report, version=self.version,
                           candidate_attempt_id=candidate, expected_source_sha=self.sha)
        writer.read_frontend_registry.return_value = external["frontend_registry"]
        report["publication_manifest"] = pub.Publication.write_publication_manifest(writer, report)
        self.report.write_text(json.dumps(report))
        body = pub.Publication.release_notes(
            writer, report, external["registry"]["digest"], external["frontend_registry"]["digest"]
        ).read_text()
        self.release = {"tagName": tag, "isDraft": False, "isPrerelease": False, "url": release["url"], "body": body}
        backend = mock.patch.object(pub, "ExternalBackend", autospec=True)
        self.backend = backend.start().return_value
        self.addCleanup(backend.stop)
        self.backend.release.return_value = self.release
        self.backend.tag_commit.return_value = self.sha

    def read(self, sha=None, tree=None):
        with mock.patch.object(MODULE.subprocess, "check_output", side_effect=[self.version, tree or self.tree]):
            return MODULE.source_version(self.root, sha or self.sha)

    def test_publication_proves_the_exact_source_even_when_tool_and_main_differ(self):
        self.assertEqual(self.read(), self.version)
        self.assertEqual(self.backend.tag_commit.call_args_list, [
            mock.call("origin", "v9.8.7"), mock.call("gitee-mirror", "v9.8.7"),
        ])

    def test_unpublished_child_or_wrong_tree_cannot_inherit_a_stable_version(self):
        for kwargs in ({"sha": "e" * 40}, {"tree": "d" * 40}):
            with self.assertRaisesRegex(MODULE.ProductVersionError, "IDENTITY_MISMATCH"):
                self.read(**kwargs)
        self.report.unlink()
        with self.assertRaisesRegex(MODULE.ProductVersionError, "COMPLETE_REQUIRED"):
            self.read()
        self.backend.tag_commit.assert_not_called()

    def test_mismatched_manifest_and_artifacts_fail_closed(self):
        self.manifest.write_text(self.manifest.read_text() + " ")
        with self.assertRaisesRegex(MODULE.ProductVersionError, "IDENTITY_MISMATCH"):
            self.read()
        report = json.loads(self.report.read_text())
        report["publication_manifest"]["sha256"] = self.pub.sha256_file(self.manifest)
        report["external"]["frontend_registry"]["digest"] = "sha256:" + "e" * 64
        self.report.write_text(json.dumps(report))
        with self.assertRaisesRegex(MODULE.ProductVersionError, "ARTIFACT_MISMATCH"):
            self.read()

    def test_one_stale_tag_or_prerelease_or_wrong_release_body_fails_closed(self):
        self.backend.tag_commit.side_effect = [self.sha, "d" * 40]
        with self.assertRaisesRegex(MODULE.ProductVersionError, "TAG_MISMATCH"):
            self.read()
        self.backend.tag_commit.side_effect = None
        for change in ({"isDraft": True}, {"isPrerelease": True}, {"body": self.sha}, {"tagName": "v9.8.8"}):
            self.backend.release.return_value = {**self.release, **change}
            with self.assertRaisesRegex(MODULE.ProductVersionError, "RELEASE_MISMATCH"):
                self.read()


if __name__ == "__main__":
    unittest.main()
