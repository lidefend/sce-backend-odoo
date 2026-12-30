from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).with_name("daily_runtime_release_orchestration.py")
SPEC = importlib.util.spec_from_file_location("daily_runtime_release_orchestration", SCRIPT)
orchestration = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = orchestration
SPEC.loader.exec_module(orchestration)

HEAD = "a" * 40
OLD = "b" * 40
CANDIDATE = "c" * 40


def arguments(mode: str = "candidate", *, entry_declaration: str = "") -> argparse.Namespace:
    return argparse.Namespace(
        mode=mode,
        expected_sha=HEAD,
        expected_old_sha=OLD,
        expected_candidate_sha=CANDIDATE if mode == "main" else "",
        source_branch="fix/release-orchestration",
        ssh_host="sc-root",
        declaration_digest="d" * 64,
        entry_digest="e" * 64,
        entry_declaration=entry_declaration,
        namespace_route_report="",
        published_face_login="demo_full",
        report_root=".runtime/release-test",
    )


def identity(mode: str = "candidate") -> orchestration.Identity:
    return orchestration.Identity(
        mode=mode,
        branch="main" if mode == "main" else "fix/release-orchestration",
        head=HEAD,
        product_version="9.8.7-rc.10",
        expected_sha=HEAD,
        expected_old_sha=OLD,
        expected_candidate_sha=CANDIDATE if mode == "main" else "",
    )


def write_duty_plan(path, revision, *, faces=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema": "daily.runtime.database_duty.v1",
        "phase": "plan",
        "status": "PASS",
        "applied": False,
        "writes": False,
        "remote_head": revision,
        "declaration_digest": "a" * 64,
        "entry_digest": "b" * 64,
        "plan": {
            "selected": ["demo", "platform_control"],
            "published_face_principals": faces or {},
        },
    }))


def generated_entry(path: Path) -> Path:
    payload = json.loads((ROOT / orchestration.ENTRY_DECLARATION).read_text())
    for row in payload["namespace_routes"]["namespaces"]:
        row["alias_kind"] = "path"
        row["audience"] = (
            "platform-admin"
            if row.get("duty") == "platform_control"
            else "tenant"
        )
        row["lifecycle_state"] = "active"
    payload["routes"].append({
        "database": "sc_tenant_alpha_dev",
        "duty": "customer_tenant_alpha",
        "upstream": "sc-tenant-alpha-dev-nginx-1:80",
        "default": False,
    })
    payload["namespace_routes"]["namespaces"].append({
        "alias": "alpha",
        "namespace_id": "ns_000000000099",
        "database": "sc_tenant_alpha_dev",
        "duty": "customer_tenant_alpha",
        "alias_kind": "path",
        "audience": "tenant",
        "lifecycle_state": "active",
        "tenant_key": "alpha",
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


class DailyRuntimeReleaseOrchestrationTest(unittest.TestCase):
    def test_frontend_hotfix_sequence_excludes_release_only_operations(self):
        entry = generated_entry(ROOT / ".runtime" / "test-hotfix-runtime-entry.json")
        args = arguments("frontend_hotfix", entry_declaration=str(entry))
        steps = orchestration.plan_steps(
            ROOT,
            args,
            identity("frontend_hotfix"),
        )
        self.assertEqual(
            [step.key for step in steps],
            [
                "sync",
                "frontend-build",
                "duty-refresh",
                "align-demo",
                "align-platform_control",
                "align-customer_tenant_alpha",
                "entry-verify",
                "build-identity-record",
                "build-identity-verify",
            ],
        )
        targets = {step.target for step in steps}
        self.assertNotIn("daily.runtime.product_version.prepare", targets)
        self.assertNotIn("daily.runtime.database.duty.upgrade", targets)
        self.assertNotIn("daily.runtime.published_face.converge", targets)
        self.assertEqual(
            steps[5].variables["DAILY_RUNTIME_SOURCE_REVISION_BASE_URL"],
            "http://127.0.0.1:18081/t/alpha",
        )
        entry.unlink()

    def test_frontend_hotfix_scope_rejects_backend_contract_and_config(self):
        with mock.patch.object(
            orchestration,
            "_git",
            return_value=(
                "frontend/apps/web/src/pages/User.vue\n"
                "docs/ops/example.md\n"
                "make/codex.mk\n"
            ),
        ):
            self.assertEqual(
                ("frontend/apps/web/src/pages/User.vue",),
                orchestration.frontend_hotfix_paths(ROOT, OLD, HEAD),
            )
        for path in (
            "addons/smart_core/models/res_user.py",
            "config/ops/example.json",
            "contracts/schema/example.json",
        ):
            with self.subTest(path=path), mock.patch.object(
                orchestration,
                "_git",
                return_value=(
                    "frontend/apps/web/src/pages/User.vue\n"
                    f"{path}\n"
                ),
            ), self.assertRaisesRegex(
                orchestration.ReleaseError,
                "non-frontend product changes",
            ):
                orchestration.frontend_hotfix_paths(ROOT, OLD, HEAD)

    def test_candidate_sequence_has_the_complete_required_order(self):
        steps = orchestration.plan_steps(ROOT, arguments(), identity())
        self.assertEqual(
            [step.key for step in steps],
            [
                "sync",
                "version-prepare",
                "frontend-build",
                "duty-refresh",
                "duty-upgrade",
                "align-demo",
                "align-platform",
                "published-face",
                "entry-verify",
                "build-identity-record",
                "build-identity-verify",
            ],
        )
        self.assertEqual(steps[0].target, "daily.runtime.candidate.bundle_sync")
        self.assertEqual(steps[1].target, "daily.runtime.product_version.prepare")
        self.assertEqual(
            steps[1].environment["CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION"],
            "PREPARE_NEXT_DAILY_RUNTIME_RC",
        )
        self.assertEqual(steps[2].target, "daily.runtime.frontend.build")
        self.assertEqual(
            steps[2].variables["DAILY_RUNTIME_FRONTEND_BUILD_RECEIPT"],
            steps[2].variables["DAILY_RUNTIME_FRONTEND_BUILD_REPORT"],
        )
        self.assertTrue(
            steps[2].variables["DAILY_RUNTIME_FRONTEND_BUILD_REPORT"].endswith(
                "/frontend-build.json"
            )
        )
        self.assertEqual(steps[3].variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"],
                         "demo platform_control")
        self.assertEqual(
            steps[3].variables["DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST"],
            "d" * 64,
        )
        self.assertEqual(
            steps[3].variables["DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST"],
            "e" * 64,
        )
        self.assertEqual(
            steps[3].environment["SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH"],
            "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION",
        )
        self.assertEqual(
            steps[4].target,
            "daily.runtime.database.duty.upgrade",
        )
        self.assertEqual(
            steps[4].environment["SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE"],
            "UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES",
        )
        self.assertEqual(
            steps[4].variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"],
            "demo platform_control",
        )
        self.assertTrue(
            steps[4].variables["DAILY_RUNTIME_DATABASE_DUTY_UPGRADE_REPORT"]
            .endswith("/duty-upgrade.json")
        )
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_DUTY"] for step in steps[5:7]],
            ["demo", "platform_control"],
        )
        self.assertEqual(
            steps[5].variables["DAILY_RUNTIME_SOURCE_REVISION_BASE_URL"],
            "http://127.0.0.1:18081/t/demo",
        )
        self.assertEqual(
            steps[6].variables["DAILY_RUNTIME_SOURCE_REVISION_BASE_URL"],
            "http://127.0.0.1:18082/platform-admin",
        )
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_DEPLOY_ENV"] for step in steps[5:7]],
            ["daily", "daily"],
        )
        self.assertEqual(
            steps[9].target,
            "daily.runtime.build_identity.record",
        )
        self.assertEqual(
            steps[9].environment["CONFIRM_DAILY_RUNTIME_BUILD_IDENTITY_RECORD"],
            "RECORD_EXACT_DAILY_RUNTIME_BUILD_IDENTITY",
        )
        self.assertEqual(
            steps[10].target,
            "verify.daily.runtime.build_identity",
        )
        self.assertTrue(
            steps[10].variables["DAILY_RUNTIME_BUILD_IDENTITY_REPORT"].endswith(
                "/build-identity-verification.json"
            )
        )

    def test_main_sequence_uses_the_main_bundle_entry(self):
        entry = generated_entry(ROOT / ".runtime" / "test-main-runtime-entry.json")
        steps = orchestration.plan_steps(
            ROOT,
            arguments("main", entry_declaration=str(entry)),
            identity("main"),
            published_face_logins={"demo": "demo_full", "customer_tenant_alpha": "alpha_full"},
        )
        self.assertEqual(steps[0].target, "daily.runtime.main.bundle_sync")
        self.assertEqual(
            steps[0].variables["DAILY_RUNTIME_EXPECTED_CANDIDATE_SHA"],
            CANDIDATE,
        )
        self.assertEqual(
            steps[3].variables["DAILY_RUNTIME_ENTRY_DECLARATION"],
            str(entry),
        )
        self.assertEqual(
            steps[3].variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"],
            "demo platform_control customer_tenant_alpha",
        )
        self.assertEqual(
            steps[4].variables["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"],
            "demo platform_control customer_tenant_alpha",
        )
        aligned = [
            step
            for step in steps
            if step.target == "daily.runtime.source_revision.align"
        ]
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_DUTY"] for step in aligned],
            ["demo", "platform_control", "customer_tenant_alpha"],
        )
        self.assertEqual(
            [step.key for step in aligned],
            ["align-demo", "align-platform", "align-customer_tenant_alpha"],
        )
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_SOURCE_REVISION_BASE_URL"] for step in aligned],
            [
                "http://127.0.0.1:18081/t/demo",
                "http://127.0.0.1:18082/platform-admin",
                "http://127.0.0.1:18081/t/alpha",
            ],
        )
        entry_verify = next(step for step in steps if step.key == "entry-verify")
        self.assertEqual(
            entry_verify.variables["DAILY_RUNTIME_ENTRY_DECLARATION"],
            str(entry),
        )
        published = [
            step
            for step in steps
            if step.target == "daily.runtime.published_face.converge"
        ]
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_DUTY"] for step in published],
            ["demo", "customer_tenant_alpha"],
        )
        self.assertEqual(
            [step.key for step in published],
            ["published-face", "published-face-customer_tenant_alpha"],
        )
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_PUBLISHED_FACE_LOGIN"] for step in published],
            ["demo_full", "alpha_full"],
        )
        self.assertTrue(all("DAILY_RUNTIME_PUBLISHED_FACE_UPGRADE_MODULES=" in step.command()
                            for step in published))
        self.assertEqual(
            [step.variables["DAILY_RUNTIME_PUBLISHED_FACE_REPORT"] for step in published],
            [
                str(
                    ROOT
                    / ".runtime/release-test/main"
                    / HEAD
                    / "published-face.json"
                ),
                str(
                    ROOT
                    / ".runtime/release-test/main"
                    / HEAD
                    / "published-face-customer_tenant_alpha.json"
                ),
            ],
        )
        self.assertTrue(
            all(
                step.environment["DAILY_RUNTIME_PUBLISHED_FACE_PRODUCT_KEYS"] == ""
                for step in published
            )
        )
        entry.unlink()

    def test_execute_stops_at_the_first_failed_step_and_records_receipt(self):
        steps = orchestration.plan_steps(ROOT, arguments(), identity())
        calls = []

        def runner(command, cwd, environment):
            calls.append((list(command), environment))
            if len(calls) == 2:
                return 7, "", "product version prepare failed"
            return 0, "ok", ""

        report = ROOT / ".runtime" / "test-release-orchestration.json"
        payload = orchestration.execute(
            ROOT,
            steps,
            runner=runner,
            report=report,
        )
        self.assertEqual(payload["status"], "FAIL")
        self.assertEqual([row["key"] for row in payload["steps"]],
                         ["sync", "version-prepare"])
        self.assertEqual(len(calls), 2)
        self.assertTrue(report.is_file())
        self.assertIn(
            "PREPARE_NEXT_DAILY_RUNTIME_RC",
            calls[1][1]["CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION"],
        )

    def test_execute_releases_frozen_recursive_make_arguments(self):
        steps = orchestration.plan_steps(ROOT, arguments(), identity())
        frozen = {
            variable: "stale-parent-value"
            for variable in orchestration.FROZEN_RECURSIVE_MAKE_VARIABLES
        }
        observed = {}

        def runner(command, cwd, environment):
            observed.update(environment)
            return 0, "ok", ""

        with mock.patch.dict(os.environ, frozen):
            orchestration.execute(
                ROOT,
                [steps[3]],
                runner=runner,
                report=ROOT / ".runtime" / "test-release-environment.json",
            )

        for variable in orchestration.FROZEN_RECURSIVE_MAKE_VARIABLES:
            self.assertNotIn(variable, observed)
        self.assertEqual(
            observed["SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH"],
            "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION",
        )

    def test_every_step_is_a_defined_make_target(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        for step in orchestration.plan_steps(ROOT, arguments(), identity()):
            self.assertIn(f"{step.target}:", makefile, step.target)

    def test_release_entries_use_the_single_orchestrator(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        self.assertIn("daily.runtime.main.release:", makefile)
        self.assertIn("daily.runtime.candidate.release:", makefile)
        self.assertIn("daily.runtime.frontend.hotfix:", makefile)
        self.assertIn("daily_runtime_release_orchestration.py --mode main", makefile)
        self.assertIn("daily_runtime_release_orchestration.py --mode candidate", makefile)
        self.assertIn(
            "daily_runtime_release_orchestration.py \\\n"
            "\t\t--mode frontend_hotfix",
            makefile,
        )
        self.assertIn(
            '$(if $(DAILY_RUNTIME_RELEASE_RESUME_FROM),--resume-from "$(DAILY_RUNTIME_RELEASE_RESUME_FROM)",)',
            makefile,
        )
        ci_makefile = (ROOT / "make" / "ci.mk").read_text(encoding="utf-8")
        self.assertIn(
            "verify.daily.runtime.release_orchestration.unit",
            ci_makefile,
        )
        self.assertIn(
            '--entry-declaration "$(DAILY_RUNTIME_GENERATED_ENTRY)"',
            makefile,
        )
        self.assertIn(
            '--namespace-route-report "$(DAILY_RUNTIME_NAMESPACE_ROUTE_REPORT)"',
            makefile,
        )

    def test_namespace_route_report_is_bound_to_the_runtime_entry(self):
        entry = generated_entry(ROOT / ".runtime" / "test-route-entry.json")
        report = ROOT / ".runtime" / "test-route-report.json"
        report.write_text(json.dumps({
            "status": "PASS",
            "entry_digest": "e" * 64,
            "output": str(entry),
        }) + "\n")
        args = arguments("main", entry_declaration=str(entry))
        args.namespace_route_report = str(report)
        self.assertEqual(
            orchestration.load_namespace_route_digest(ROOT, args, entry),
            "e" * 64,
        )
        report.write_text(json.dumps({
            "status": "PASS",
            "entry_digest": "e" * 64,
            "output": str(entry) + ".other",
        }) + "\n")
        with self.assertRaisesRegex(orchestration.ReleaseError, "does not describe"):
            orchestration.load_namespace_route_digest(ROOT, args, entry)
        entry.unlink()
        report.unlink()

    def test_execution_requires_the_single_release_confirmation(self):
        argv = [
            "--mode", "candidate",
            "--expected-sha", HEAD,
            "--expected-old-sha", OLD,
            "--source-branch", "fix/release-orchestration",
            "--declaration-digest", "d" * 64,
            "--entry-digest", "e" * 64,
        ]
        with mock.patch.object(
            orchestration, "validate_identity", return_value=identity()
        ), mock.patch.object(
            orchestration, "derive_digests", return_value=("d" * 64, "e" * 64, {"demo": "demo_full"})
        ) as derive_digests, mock.patch.object(
            orchestration, "execute", return_value={"status": "PASS"}
        ) as execute, mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(orchestration.main(argv), 2)
            execute.assert_not_called()

    def test_derive_digests_reads_the_governed_plan_and_refuses_manual_mismatch(self):
        plan_report = ROOT / ".runtime" / "test-duty-plan.json"
        write_duty_plan(plan_report, OLD, faces={"demo": "demo_full"})
        run = mock.Mock(return_value=type(
            "Result", (), {"returncode": 0, "stdout": "", "stderr": ""}
        )())
        with mock.patch.object(orchestration, "DUTY_PLAN_REPORT", ".runtime/test-duty-plan.json"):
            with mock.patch.object(orchestration.subprocess, "run", run):
                declaration_digest, entry_digest, logins = orchestration.derive_digests(
                    ROOT, arguments(), identity(), published_face_duties=("demo",)
                )
        self.assertEqual("a" * 64, declaration_digest)
        self.assertEqual("b" * 64, entry_digest)
        self.assertEqual(logins, {"demo": "demo_full"})
        command = run.call_args[0][0]
        self.assertIn("daily.runtime.database.duty.plan", command)
        environment = run.call_args.kwargs["env"]
        self.assertEqual(environment["DAILY_RUNTIME_EXPECTED_SHA"], OLD)
        self.assertEqual(
            environment["DAILY_RUNTIME_DATABASE_DUTY_SELECTION"],
            "demo platform_control",
        )
        self.assertEqual(environment["DAILY_RUNTIME_DATABASE_DUTY_PUBLISHED_FACE_SELECTION"], "demo")
        self.assertEqual(
            environment["DAILY_RUNTIME_ENTRY_DECLARATION"],
            str(ROOT / orchestration.ENTRY_DECLARATION),
        )
        self.assertEqual(
            environment["DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST"],
            "e" * 64,
        )
        self.assertNotIn("MAKEFLAGS", environment)
        self.assertNotIn("MAKEOVERRIDES", environment)
        for name in orchestration.FROZEN_RECURSIVE_MAKE_VARIABLES:
            self.assertNotIn(name, environment)
        plan_report.unlink()

    def test_derive_digests_removes_parent_frozen_make_flags(self):
        plan_report = ROOT / ".runtime" / "test-duty-plan-frozen.json"
        write_duty_plan(plan_report, OLD)
        run = mock.Mock(return_value=type(
            "Result", (), {"returncode": 0, "stdout": "", "stderr": ""}
        )())
        frozen = {
            name: "empty-from-parent"
            for name in (
                *orchestration.FROZEN_RECURSIVE_MAKE_VARIABLES,
                "MAKEFLAGS",
                "MAKEOVERRIDES",
                "GNUMAKEFLAGS",
            )
        }
        with mock.patch.object(orchestration, "DUTY_PLAN_REPORT", ".runtime/test-duty-plan-frozen.json"):
            with mock.patch.dict(os.environ, frozen):
                with mock.patch.object(orchestration.subprocess, "run", run):
                    orchestration.derive_digests(ROOT, arguments(), identity())
        environment = run.call_args.kwargs["env"]
        for name in frozen:
            self.assertNotIn(name, environment)
        plan_report.unlink()

    def test_derive_digests_fails_closed_when_plan_fails(self):
        with mock.patch.object(orchestration.subprocess, "run", return_value=type(
            "Result", (), {"returncode": 2, "stdout": "", "stderr": "plan refused"}
        )()):
            with self.assertRaises(orchestration.ReleaseError):
                orchestration.derive_digests(ROOT, arguments(), identity())

    def test_empty_identity_stops_plan_and_apply_before_any_release_step(self):
        argv = [
            "--mode", "candidate", "--expected-sha", HEAD,
            "--expected-old-sha", OLD, "--source-branch", "fix/release-orchestration",
        ]
        for flags in ([], ["--plan"]):
            with self.subTest(flags=flags), contextlib.redirect_stdout(io.StringIO()) as output:
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "plan.json"
                    write_duty_plan(path, OLD)
                    with (
                        mock.patch.object(orchestration, "validate_identity", return_value=identity()),
                        mock.patch.object(orchestration, "DUTY_PLAN_REPORT", path),
                        mock.patch.object(orchestration.subprocess, "run", return_value=mock.Mock(returncode=0)),
                        mock.patch.object(orchestration, "execute") as execute,
                    ):
                        self.assertEqual(orchestration.main(argv + flags), 2)
                        execute.assert_not_called()
                self.assertIn("did not verify all declared published-face identities", output.getvalue())

    def test_release_plan_and_execution_use_the_verified_duty_identities(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = generated_entry(Path(tmp) / "entry.json")
            argv = [
                "--mode", "candidate", "--expected-sha", HEAD,
                "--expected-old-sha", OLD, "--source-branch", "fix/release-orchestration",
                "--entry-declaration", str(entry),
            ]
            logins = {"demo": "demo_full", "customer_tenant_alpha": "alpha_full"}
            confirmation = {"CONFIRM_DAILY_RUNTIME_RELEASE": orchestration.CONFIRMATION}
            with (
                mock.patch.object(orchestration, "validate_identity", return_value=identity()),
                mock.patch.object(orchestration, "derive_digests", return_value=("d" * 64, "e" * 64, logins)) as preflight,
                mock.patch.object(orchestration, "execute", return_value={"status": "PASS"}) as execute,
                mock.patch.dict(os.environ, confirmation, clear=True),
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(orchestration.main(argv + ["--plan"]), 0)
                execute.assert_not_called()
                planned = json.loads(output.getvalue())
                output.truncate(0)
                output.seek(0)
                self.assertEqual(orchestration.main(argv), 0)
                executed = execute.call_args.args[1]
                for call in preflight.call_args_list:
                    self.assertEqual(call.kwargs["published_face_duties"], list(logins))
                self.assertEqual(
                    [step["variables"] for step in planned if step["target"] == orchestration.PUBLISHED_FACE_TARGET],
                    [step.variables for step in executed if step.target == orchestration.PUBLISHED_FACE_TARGET],
                )
                execute.reset_mock()
                self.assertEqual(orchestration.main(argv + ["--published-face-login", "demo_full"]), 2)
                execute.assert_not_called()

    def test_resume_requires_skipped_faces_to_match_current_duty_principals(self):
        with tempfile.TemporaryDirectory() as tmp:
            entry = generated_entry(Path(tmp) / "entry.json")
            logins = {"demo": "demo_full", "customer_tenant_alpha": "alpha_full"}
            argv = [
                "--mode", "candidate", "--expected-sha", HEAD,
                "--expected-old-sha", OLD, "--source-branch", "fix/release-orchestration",
                "--entry-declaration", str(entry),
                "--resume-from", "published-face-customer_tenant_alpha",
            ]
            with (
                mock.patch.object(orchestration, "validate_identity", return_value=identity()),
                mock.patch.object(orchestration, "derive_digests", return_value=("d" * 64, "e" * 64, logins)) as probe,
                mock.patch.object(orchestration, "resume_revision", return_value=(HEAD, {"demo": "alpha_full"})) as resume,
                mock.patch.object(orchestration, "execute", return_value={"status": "PASS"}) as execute,
                mock.patch.dict(os.environ, {"CONFIRM_DAILY_RUNTIME_RELEASE": orchestration.CONFIRMATION}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(orchestration.main(argv), 2)
                execute.assert_not_called()
                resume.return_value = (HEAD, {"demo": "demo_full"})
                self.assertEqual(orchestration.main(argv), 0)
            self.assertEqual(probe.call_args.kwargs["published_face_duties"], list(logins))
            steps = execute.call_args.args[1]
            self.assertEqual(steps[0].key, "published-face-customer_tenant_alpha")
            self.assertEqual(steps[0].variables["DAILY_RUNTIME_PUBLISHED_FACE_LOGIN"], "alpha_full")
            self.assertTrue(all(step.key != "duty-upgrade" for step in steps))

    def test_source_version_follows_the_selected_commit_even_in_plan_mode(self):
        args = arguments()
        with mock.patch.object(orchestration.product_version, "source_version", return_value="9.8.7") as authority:
            selected = orchestration.validate_identity(ROOT, args, require_workspace=False)
        authority.assert_called_once_with(ROOT, HEAD)
        self.assertEqual(orchestration.plan_steps(ROOT, args, selected)[1].variables[
            "DAILY_RUNTIME_PRODUCT_VERSION_BASE"], "9.8.7")

    def test_stable_resume_accepts_only_the_verified_source(self):
        from dataclasses import replace
        stable = replace(identity(), product_version="9.8.7")
        with tempfile.TemporaryDirectory() as tmp:
            args = arguments()
            args.report_root = tmp
            step = orchestration.plan_steps(ROOT, args, stable)[1]
            path = Path(step.variables["DAILY_RUNTIME_PRODUCT_VERSION_REPORT"])
            path.parent.mkdir(parents=True)
            receipt = {"status": "PASS", "schema": "daily.runtime.product_version.v1",
                       "expected_sha": HEAD, "product_version": stable.product_version, "rc_number": None}
            path.write_text(json.dumps(receipt))
            self.assertEqual(orchestration.resume_revision(stable, [step]), (HEAD, {}))
            for change in ({"expected_sha": OLD}, {"rc_number": 2}, {"product_version": "9.8.7-rc.2"}):
                path.write_text(json.dumps({**receipt, **change}))
                with self.assertRaises(orchestration.ReleaseError):
                    orchestration.resume_revision(stable, [step])

    def test_resume_after_upgrade_checks_target_revision_and_recovery(self):
        args = arguments()
        with tempfile.TemporaryDirectory() as tmp:
            args.report_root = tmp
            steps = orchestration.plan_steps(ROOT, args, identity())
            pending = orchestration.resume_steps(steps, "published-face")
            prefix = steps[:len(steps) - len(pending)]
            directory = Path(tmp) / "candidate" / HEAD
            directory.mkdir(parents=True)
            (directory / "bundle-sync.json").write_text(json.dumps({
                "status": "PASS", "source_sha": HEAD, "old_sha": OLD,
            }))
            version = identity().product_version
            prepared = {
                "schema": "daily.runtime.product_version.v1", "status": "PASS",
                "expected_sha": HEAD, "rc_number": 10, "product_version": version,
            }
            build_info = {
                "schema": "frontend.build_info.v1", "sha": HEAD,
                "version": version, "environment": "daily",
            }
            build = {
                "status": "PASS", "expected_sha": HEAD, "head": HEAD,
                "deployment_environment": "daily", "rolled_back": False,
                "build_info": build_info, "served_build_info": build_info,
                "fingerprint": "f" * 64,
                "entry_asset": "index-demo.js", "served_entry_asset": "index-demo.js",
                "served": {"source_revision": OLD},
            }
            runtime_identity = {"declared": {
                "FRONTEND_BUILD_SHA256": "f" * 64,
                "SC_PRODUCT_VERSION": version,
                "SC_SOURCE_REVISION": HEAD,
            }}
            refresh = {
                "status": "PASS", "phase": "refresh", "applied": True,
                "expected_sha": HEAD, "remote_head": HEAD,
                "plan": {"selected": ["demo", "platform_control"]},
                "observation": {"duties": [
                    {"duty": name, "runtime_identity": runtime_identity}
                    for name in ("demo", "platform_control")
                ]},
            }
            early_steps = {
                "product-version.json": ("version-prepare", prepared),
                "frontend-build.json": ("frontend-build", build),
                "duty-refresh.json": ("duty-refresh", refresh),
            }
            for file, (_, receipt) in early_steps.items():
                (directory / file).write_text(json.dumps(receipt))
            upgrade = {
                "status": "PASS", "phase": "upgrade", "applied": True,
                "expected_sha": HEAD, "remote_head": HEAD,
                "plan": {"selected": ["demo", "platform_control"]},
                "observation": {"duties": [
                    {"duty": name, "runtime_identity": runtime_identity,
                     "recovery_point": {"verified": True}, "upgrade": {"returncode": 0}}
                    for name in ("demo", "platform_control")
                ]},
            }
            (directory / "duty-upgrade.json").write_text(json.dumps(upgrade))
            for path, duty in (("source-revision-demo.json", "demo"), ("source-revision-platform.json", "platform_control")):
                (directory / path).write_text(json.dumps({
                    "status": "PASS", "expected_sha": HEAD, "head": HEAD, "duty": duty,
                    "rolled_back": False, "served": {
                        "git_sha": HEAD, "source_revision": HEAD,
                        "product_version": version, "environment": "daily",
                    },
                }))
            revision, completed_faces = orchestration.resume_revision(identity(), prefix)
            self.assertEqual(revision, HEAD)
            self.assertEqual(completed_faces, {})
            self.assertNotIn("duty-upgrade", [step.key for step in pending])
            face_path = directory / "published-face.json"
            face_receipt = {
                "status": "PASS", "expected_sha": HEAD, "guard_status": "PASS",
                "database_binding": {"duty": "demo"}, "login": "demo_full",
            }
            face_path.write_text(json.dumps(face_receipt))
            self.assertEqual(
                orchestration.resume_revision(identity(), [*prefix, pending[0]]),
                (HEAD, {"demo": "demo_full"}),
            )
            face_receipt["database_binding"] = {"duty": "customer_tenant_alpha"}
            face_path.write_text(json.dumps(face_receipt))
            with self.assertRaisesRegex(orchestration.ReleaseError, "cannot prove the duty identity"):
                orchestration.resume_revision(identity(), [*prefix, pending[0]])
            path = Path(tmp) / "preflight.json"
            write_duty_plan(path, HEAD, faces={"demo": "demo_full"})
            with (
                mock.patch.object(orchestration, "DUTY_PLAN_REPORT", path),
                mock.patch.object(orchestration.subprocess, "run", return_value=mock.Mock(returncode=0)) as run,
            ):
                orchestration.derive_digests(ROOT, args, identity(), published_face_duties=["demo"],
                                             resumed_revision=revision)
            self.assertEqual(run.call_args.kwargs["env"]["DAILY_RUNTIME_EXPECTED_SHA"], HEAD)
            for file, (key, receipt) in early_steps.items():
                with self.subTest(skipped=key):
                    path = directory / file
                    path.unlink()
                    with self.assertRaisesRegex(orchestration.ReleaseError, f"requires the existing {key} receipt"):
                        orchestration.resume_revision(identity(), prefix)
                    path.write_text(json.dumps({**receipt, "expected_sha": OLD}))
                    with self.assertRaisesRegex(orchestration.ReleaseError, f"cannot prove {key}"):
                        orchestration.resume_revision(identity(), prefix)
                    path.write_text(json.dumps(receipt))
            path = directory / "duty-upgrade.json"
            stale = json.loads(path.read_text())
            stale["observation"]["duties"][1]["runtime_identity"]["declared"]["SC_PRODUCT_VERSION"] = "9.8.7-rc.31"
            path.write_text(json.dumps(stale))
            with self.assertRaisesRegex(orchestration.ReleaseError, "refreshed duty"):
                orchestration.resume_revision(identity(), prefix)
            path.write_text(json.dumps(upgrade))
            old_version = {**prepared, "rc_number": 31, "product_version": "9.8.7-rc.31"}
            path = directory / "product-version.json"
            path.write_text(json.dumps(old_version))
            with self.assertRaisesRegex(orchestration.ReleaseError, "exact source version"):
                orchestration.resume_revision(identity(), prefix)
            self.assertEqual(json.loads(path.read_text()), old_version)
            path.write_text(json.dumps(prepared))
            for name in ("demo", "platform"):
                path = directory / f"source-revision-{name}.json"
                original = path.read_text()
                stale = json.loads(original)
                stale["served"]["product_version"] = "9.8.7-rc.31"
                path.write_text(json.dumps(stale))
                with self.assertRaisesRegex(orchestration.ReleaseError, "served version"):
                    orchestration.resume_revision(identity(), prefix)
                path.write_text(original)
            wrong_build = {**build_info, "version": "1.0.0-rc.1"}
            (directory / "frontend-build.json").write_text(json.dumps({
                **build, "build_info": wrong_build, "served_build_info": wrong_build,
            }))
            with self.assertRaisesRegex(orchestration.ReleaseError, "cannot prove the published frontend build"):
                orchestration.resume_revision(identity("frontend_hotfix"), [prefix[2]])
            with self.assertRaisesRegex(orchestration.ReleaseError, "cannot prove the published frontend build"):
                orchestration.resume_revision(identity(), prefix)
            (directory / "frontend-build.json").write_text(json.dumps(build))
            runtime_identity["declared"]["FRONTEND_BUILD_SHA256"] = "e" * 64
            (directory / "duty-refresh.json").write_text(json.dumps(refresh))
            with self.assertRaisesRegex(orchestration.ReleaseError, "refreshed duty used the release build"):
                orchestration.resume_revision(identity(), prefix)
            runtime_identity["declared"]["FRONTEND_BUILD_SHA256"] = "f" * 64
            (directory / "duty-refresh.json").write_text(json.dumps(refresh))
            upgrade["observation"]["duties"][0]["recovery_point"]["verified"] = False
            (directory / "duty-upgrade.json").write_text(json.dumps(upgrade))
            with self.assertRaisesRegex(orchestration.ReleaseError, "lacks verified upgrade"):
                orchestration.resume_revision(identity(), prefix)

    def test_derive_digests_uses_detached_candidate_as_main_plan_sha(self):
        plan_report = ROOT / ".runtime" / "test-duty-plan-candidate.json"
        write_duty_plan(plan_report, CANDIDATE)
        run = mock.Mock(return_value=type(
            "Result", (), {"returncode": 0, "stdout": "", "stderr": ""}
        )())
        with mock.patch.object(orchestration, "DUTY_PLAN_REPORT", ".runtime/test-duty-plan-candidate.json"):
            with mock.patch.object(orchestration.subprocess, "run", run):
                orchestration.derive_digests(
                    ROOT,
                    arguments("main"),
                    identity("main"),
                    entry_path=ROOT / orchestration.ENTRY_DECLARATION,
                    duties=["demo", "platform_control"],
                )
        environment = run.call_args.kwargs["env"]
        self.assertEqual(environment["DAILY_RUNTIME_EXPECTED_SHA"], CANDIDATE)
        self.assertNotEqual(environment["DAILY_RUNTIME_EXPECTED_SHA"], OLD)
        plan_report.unlink()

    def test_resume_steps_skips_prefix_and_refuses_unknown_key(self):
        steps = orchestration.plan_steps(ROOT, arguments(), identity())
        resumed = orchestration.resume_steps(steps, "duty-refresh")
        self.assertEqual(
            [
                "duty-refresh",
                "duty-upgrade",
                "align-demo",
                "align-platform",
                "published-face",
                "entry-verify",
                "build-identity-record",
                "build-identity-verify",
            ],
            [step.key for step in resumed],
        )
        with self.assertRaises(orchestration.ReleaseError):
            orchestration.resume_steps(steps, "not-a-step")


if __name__ == "__main__":
    unittest.main()
