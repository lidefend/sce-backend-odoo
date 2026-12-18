#!/usr/bin/env python3
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import github_actions_security_guard as guard


PIN = "11bd71901bbe5b1630ceea73d27597364c9af683"
ROOT = Path(__file__).resolve().parents[2]


class GitHubActionsSecurityGuardTests(unittest.TestCase):
    def write(self, root: Path, name: str, content: str) -> None:
        target = root / ".github/workflows" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def test_same_commit_reusable_workflow_exception_is_exact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(root, 'backend_test_suite.yml', (ROOT / '.github/workflows/backend_test_suite.yml').read_text())
            source = (
                'name: reusable-caller\n'
                'on: workflow_dispatch\n'
                'permissions:\n'
                '  contents: read\n'
                'jobs:\n'
                '  call:\n'
                '    uses: ./.github/workflows/backend_test_suite.yml\n'
            )
            self.write(root, 'professional_quality_gate.yml', source)
            self.assertNotIn('ACTION_NOT_PINNED_TO_SHA', {x.classification for x in guard.scan(root)})
            for replacement in ('./.github/workflows/other.yml',
                                './.github/workflows/backend_test_suite.yml@main'):
                self.write(root, 'professional_quality_gate.yml', source.replace(
                    './.github/workflows/backend_test_suite.yml', replacement))
                self.assertIn('ACTION_NOT_PINNED_TO_SHA', {x.classification for x in guard.scan(root)})

    def test_ci_runner_cannot_return_to_self_hosted_or_dynamic_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for runner in ('[self-hosted, huawei, ubuntu22]', '${{ inputs.runner }}'):
                self.write(root, 'fixture.yml', 'permissions:\n  contents: read\njobs:\n  check:\n    runs-on: ' + runner + '\n')
                self.assertIn('CI_RUNNER_NOT_GITHUB_HOSTED', {x.classification for x in guard.scan(root)})
            self.write(
                root,
                'fixture.yml',
                'permissions:\n  contents: read\njobs:\n  check:\n    runs-on: ubuntu-24.04\n',
            )
            self.assertEqual(guard.scan(root), [])
            self.write(
                root,
                'fixture.yml',
                'permissions:\n  contents: read\njobs:\n  check:\n    runs-on: ubuntu-latest\n',
            )
            self.assertIn(
                'CI_RUNNER_NOT_GITHUB_HOSTED',
                {x.classification for x in guard.scan(root)},
            )

    def test_safe_public_guard_passes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(
                root,
                "public_guard.yml",
                f"""name: public_guard
on:
  pull_request:
permissions:
  contents: read
jobs:
  public_guard:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@{PIN}
""",
            )
            self.assertEqual(guard.scan(root), [])

    def test_pull_request_target_and_floating_action_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(
                root,
                "public_guard.yml",
                """name: unsafe
on:
  pull_request_target:
permissions:
  contents: write
jobs:
  public_guard:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v4
""",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("PULL_REQUEST_TARGET_FORBIDDEN", classes)
            self.assertIn("ACTION_NOT_PINNED_TO_SHA", classes)
            self.assertIn("MISSING_READ_ONLY_PERMISSIONS", classes)

    def test_self_hosted_fork_boundary_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(
                root,
                "professional_quality_gate.yml",
                """name: unsafe professional
on:
  pull_request:
permissions:
  contents: read
jobs:
  professional_quality_gate:
    runs-on: [self-hosted]
    steps:
      - run: make ci
""",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("SELF_HOSTED_REPOSITORY_GATE_MISSING", classes)
            self.assertIn("SELF_HOSTED_OWNER_DISPATCH_GATE_MISSING", classes)
            self.assertIn("SELF_HOSTED_FORK_GATE_MISSING", classes)
            self.assertIn("PROFESSIONAL_TRUST_BOUNDARY_INCOMPLETE", classes)

    def test_authorization_accepts_same_repository_pull_request(self) -> None:
        self.assertTrue(
            guard.authorization_allowed(
                event_name="pull_request",
                repository="lidefend/sce-backend-odoo",
                repository_owner="lidefend",
                actor="contributor",
                head_repository="lidefend/sce-backend-odoo",
            )
        )

    def test_authorization_rejects_legacy_and_unexpected_repositories(self) -> None:
        for repository, owner in (
            ("Leedefend/sce-product-odoo", "Leedefend"),
            ("unexpected/example", "unexpected"),
        ):
            with self.subTest(repository=repository):
                self.assertFalse(
                    guard.authorization_allowed(
                        event_name="pull_request",
                        repository=repository,
                        repository_owner=owner,
                        actor=owner,
                        head_repository=repository,
                    )
                )

    def test_authorization_rejects_fork_and_unsupported_system_actor(self) -> None:
        self.assertFalse(
            guard.authorization_allowed(
                event_name="pull_request",
                repository="lidefend/sce-backend-odoo",
                repository_owner="lidefend",
                actor="dependabot[bot]",
                head_repository="dependabot-fork/sce-backend-odoo",
            )
        )
        self.assertFalse(
            guard.authorization_allowed(
                event_name="schedule",
                repository="lidefend/sce-backend-odoo",
                repository_owner="lidefend",
                actor="github-actions[bot]",
            )
        )

    def test_dispatch_requires_current_repository_owner(self) -> None:
        common = {
            "event_name": "workflow_dispatch",
            "repository": "lidefend/sce-backend-odoo",
            "repository_owner": "lidefend",
        }
        self.assertTrue(guard.authorization_allowed(actor="lidefend", **common))
        self.assertFalse(guard.authorization_allowed(actor="collaborator", **common))

    def test_push_requires_exact_main_ref(self) -> None:
        common = {
            "event_name": "push",
            "repository": "lidefend/sce-backend-odoo",
            "repository_owner": "lidefend",
            "actor": "lidefend",
        }
        self.assertTrue(
            guard.authorization_allowed(ref="refs/heads/main", **common)
        )
        self.assertFalse(
            guard.authorization_allowed(
                ref="refs/heads/fix/not-main",
                **common,
            )
        )

    def test_frontend_release_workflow_contract_is_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write(
                root,
                "frontend_release_gate.yml",
                f"""name: frontend_release_gate
on:
  pull_request:
permissions:
  contents: read
jobs:
  frontend_release_gate:
    name: frontend_release_gate
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@{PIN}
""",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("FRONTEND_RELEASE_TRUST_BOUNDARY_INCOMPLETE", classes)

    def test_backend_suite_cleanup_identity_and_failure_visibility_are_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github/workflows/backend_test_suite.yml"
            workflow.parent.mkdir(parents=True)
            source = (ROOT / ".github/workflows/backend_test_suite.yml").read_text(encoding="utf-8")
            workflow.write_text(
                source.replace(
                    "      CI_PROJECT_NAME: sc-suite-${{ github.run_id }}-${{ needs.plan.outputs.suite }}-${{ matrix.index }}\n",
                    "",
                    1,
                ),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_CLEANUP_SCOPE_INCOMPLETE", classes)

            workflow.write_text(
                source.replace(
                    "bash scripts/ci/self_hosted_runner_cleanup.sh\n",
                    "bash scripts/ci/self_hosted_runner_cleanup.sh || true\n",
                    1,
                ),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_CLEANUP_FAILURE_MASKED", classes)

    def test_professional_artifact_writers_must_remain_serialized(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github/workflows/professional_quality_gate.yml"
            workflow.parent.mkdir(parents=True)
            source = (ROOT / workflow.relative_to(root)).read_text(encoding="utf-8")
            workflow.write_text(
                source.replace(
                    "make ci.professional.backend.shard-verify\n",
                    "make ci.professional.backend.shard-verify &\n",
                    1,
                ),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("PROFESSIONAL_ARTIFACT_WRITERS_NOT_SERIALIZED", classes)

    def test_professional_artifact_root_must_be_host_owned_before_orm(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github/workflows/professional_quality_gate.yml"
            workflow.parent.mkdir(parents=True)
            source = (ROOT / workflow.relative_to(root)).read_text(encoding="utf-8")
            preparation = """      - name: Prepare host-owned artifact root before container checks
        if: env.PROFESSIONAL_MODE == 'full'
        run: python3 scripts/verify/ci_artifact_host_write_guard.py

"""
            self.assertIn(preparation, source)
            workflow.write_text(source.replace(preparation, "", 1), encoding="utf-8")
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("PROFESSIONAL_ARTIFACT_WRITERS_NOT_SERIALIZED", classes)

    def test_backend_suite_dynamic_secrets_must_remain_masked(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github/workflows/backend_test_suite.yml"
            workflow.parent.mkdir(parents=True)
            source = (ROOT / workflow.relative_to(root)).read_text(encoding="utf-8")
            workflow.write_text(
                source.replace('echo "::add-mask::${demo_password}"\n', "", 1),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_DYNAMIC_SECRET_MASKING_INCOMPLETE", classes)

    def test_backend_suite_module_routing_and_nonzero_tests_are_required(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow = root / ".github/workflows/backend_test_suite.yml"
            workflow.parent.mkdir(parents=True)
            source = (ROOT / ".github/workflows/backend_test_suite.yml").read_text(encoding="utf-8")
            workflow.write_text(
                source.replace(
                    'module_test_tags="sc_smoke/${module},sc_gate/${module},/${module}"\n',
                    'module_test_tags="sc_smoke,sc_gate"\n',
                    1,
                ),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_TEST_ROUTING_NOT_FAIL_CLOSED", classes)

            workflow.write_text(
                source.replace('for module_attempt in 1 2; do\n', 'for module_attempt in 1; do\n', 1),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_TEST_ROUTING_NOT_FAIL_CLOSED", classes)

            workflow.write_text(
                source.replace('execution_args', 'removed_execution_args'),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_TEST_ROUTING_NOT_FAIL_CLOSED", classes)

            workflow.write_text(
                source.replace(
                     'if ! evaluate_orm_outcome "${module_status}" "${module_log}"; then\n' ,
                    "if false; then\n",
                    1,
                ),
                encoding="utf-8",
            )
            classes = {item.classification for item in guard.scan(root)}
            self.assertIn("BACKEND_SUITE_TEST_ROUTING_NOT_FAIL_CLOSED", classes)

    def run_cleanup_fixture(
        self, project: str, shard: str = '', suite: str = ''
    ) -> tuple[subprocess.CompletedProcess[str], str]:
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            root = fixture / "repo"
            runner_temp = fixture / "_temp"
            fake_bin = fixture / "bin"
            script_dir = root / "scripts/ci"
            script_dir.mkdir(parents=True)
            runner_temp.mkdir()
            fake_bin.mkdir()
            shutil.copy(ROOT / "scripts/ci/self_hosted_runner_cleanup.sh", script_dir)

            docker_log = fixture / "docker.log"
            fake_docker = fake_bin / "docker"
            fake_docker.write_text(
                "#!/usr/bin/env bash\n"
                "printf '%s\\n' \"$*\" >> \"$DOCKER_CALL_LOG\"\n",
                encoding="utf-8",
            )
            fake_docker.chmod(0o755)
            environment = os.environ.copy()
            environment.update(
                {
                    "PATH": f"{fake_bin}:{environment['PATH']}",
                    "DOCKER_CALL_LOG": str(docker_log),
                    "GITHUB_ACTIONS": "true",
                    "GITHUB_REPOSITORY": "lidefend/sce-backend-odoo",
                    "GITHUB_RUN_ID": "12345",
                    "GITHUB_RUN_ATTEMPT": "1",
                    "GITHUB_WORKSPACE": str(root),
                    "RUNNER_TEMP": str(runner_temp),
                    "CI_PROJECT_NAME": project,
                    "SHARD_INDEX": shard,
                    "SUITE_NAME": suite,
                }
            )
            result = subprocess.run(
                ["bash", str(script_dir / "self_hosted_runner_cleanup.sh")],
                cwd=root,
                env=environment,
                text=True,
                capture_output=True,
                check=False,
            )
            calls = docker_log.read_text(encoding="utf-8") if docker_log.exists() else ""
            return result, calls

    def test_backend_suite_cleanup_accepts_only_exact_suite_run_project(self) -> None:
        for project in (
            "sc-suite-12345",
            "sc-suite-1234",
            "sc-suite-12345-extra",
            "sc-suite-${GITHUB_RUN_ID}",
        ):
            with self.subTest(project=project):
                result, calls = self.run_cleanup_fixture(project)
                self.assertEqual(result.returncode, 2)
                self.assertIn("invalid project scope", result.stderr)
                self.assertEqual(calls, "")

    def test_cleanup_shards_bind_exact_suite_run_and_bounded_index(self) -> None:
        for suite in ('product', 'demo', 'acceptance'):
            for index in range(4):
                project = f'sc-suite-12345-{suite}-{index}'
                result, calls = self.run_cleanup_fixture(project, str(index), suite)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f'compose -p {project} down', calls)
        for project, shard, suite in [
            ('sc-suite-12345-0', '', ''),
            ('sc-suite-12345-0', '0', ''),
            ('sc-suite-12345-product-0', '0', 'demo'),
            ('sc-suite-12345-product-0', '0', 'unknown'),
            ('sc-suite-12345-product-0', '4', 'product'),
            ('sc-suite-1234-product-0', '0', 'product'),
        ]:
            result, calls = self.run_cleanup_fixture(project, shard, suite)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(calls, '')


if __name__ == "__main__":
    unittest.main()
