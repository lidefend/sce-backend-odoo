#!/usr/bin/env python3
"""Enforce the public/professional GitHub Actions trust boundary."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
EXPECTED_REPOSITORY = "lidefend/sce-backend-odoo"
EXPECTED_OWNER = "lidefend"
PINNED_ACTION = re.compile(r"^\s*(?:-\s*)?uses:\s*([^\s@]+)@([0-9a-f]{40})\s*$", re.MULTILINE)
ANY_ACTION = re.compile(r"^\s*(?:-\s*)?uses:\s*([^\s]+)\s*$", re.MULTILINE)


@dataclass(frozen=True, order=True)
class Finding:
    rule_id: str
    path: str
    classification: str


def authorization_allowed(
    *,
    event_name: str,
    repository: str,
    repository_owner: str,
    actor: str,
    head_repository: str = "",
    ref: str = "",
) -> bool:
    """Mirror the fail-closed professional workflow identity decision."""
    if repository != EXPECTED_REPOSITORY or repository_owner != EXPECTED_OWNER:
        return False
    if event_name == "pull_request":
        return bool(head_repository) and head_repository == repository
    if event_name == "push":
        return ref == "refs/heads/main"
    if event_name == "workflow_dispatch":
        return actor == repository_owner
    return False


def scan(root: Path) -> list[Finding]:
    workflow_dir = root / ".github/workflows"
    findings: set[Finding] = set()
    files = sorted((*workflow_dir.glob("*.yml"), *workflow_dir.glob("*.yaml")))
    if not files:
        return [Finding("GA000", ".github/workflows", "NO_WORKFLOWS")]

    for path in files:
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        lowered = text.lower()
        if not re.search(r"(?m)^permissions:\s*\n\s{2}contents:\s*read\s*$", text):
            findings.add(Finding("GA001", relative, "MISSING_READ_ONLY_PERMISSIONS"))
        if re.search(r"(?m)^\s+[a-z_-]+:\s*write\s*$", lowered):
            findings.add(Finding("GA002", relative, "WRITE_TOKEN_PERMISSION"))
        for runner in re.findall(r"(?m)^\s*runs-on:\s*(.+)$", text):
            if runner.strip() != "ubuntu-24.04":
                findings.add(Finding("GA021", relative, "CI_RUNNER_NOT_GITHUB_HOSTED"))
        if "pull_request_target:" in text:
            findings.add(Finding("GA003", relative, "PULL_REQUEST_TARGET_FORBIDDEN"))
        if re.search(r"(?m)^\s*git\s+push(?:\s|$)", text):
            findings.add(Finding("GA004", relative, "WORKFLOW_PUSH_FORBIDDEN"))

        pinned_lines = {match.group(0).strip() for match in PINNED_ACTION.finditer(text)}
        for action_match in ANY_ACTION.finditer(text):
            line = action_match.group(0).strip()
            reference = action_match.group(1)
            if reference.startswith('./.github/workflows/'):
                # Same-commit reusable workflows are immutable with the caller.
                target = root / reference
                if target.is_file():
                    continue
            if line not in pinned_lines:
                findings.add(Finding("GA005", f"{relative}:{reference}", "ACTION_NOT_PINNED_TO_SHA"))
            elif not reference.startswith(("actions/", "github/")):
                findings.add(Finding("GA006", f"{relative}:{reference}", "UNAPPROVED_ACTION_OWNER"))

        if "self-hosted" in text:
            if f"github.repository == '{EXPECTED_REPOSITORY}'" not in text:
                findings.add(Finding("GA007", relative, "SELF_HOSTED_REPOSITORY_GATE_MISSING"))
            if "github.actor == github.repository_owner" not in text:
                findings.add(Finding("GA008", relative, "SELF_HOSTED_OWNER_DISPATCH_GATE_MISSING"))
            if "pull_request:" in text and "github.event.pull_request.head.repo.full_name == github.repository" not in text:
                findings.add(Finding("GA009", relative, "SELF_HOSTED_FORK_GATE_MISSING"))

        if path.name == "public_guard.yml":
            if "runs-on: ubuntu-24.04" not in text or "self-hosted" in text:
                findings.add(Finding("GA010", relative, "PUBLIC_GUARD_NOT_GITHUB_HOSTED"))
            if "secrets." in text or "CI_REMOTE_URL" in text:
                findings.add(Finding("GA011", relative, "PUBLIC_GUARD_SECRET_OR_PRIVATE_REMOTE"))

        if path.name == "professional_quality_gate.yml":
            required = (
                "push:\n    branches: [main]",
                "professional_authorization",
                f"EXPECTED_REPOSITORY: {EXPECTED_REPOSITORY}",
                f"EXPECTED_OWNER: {EXPECTED_OWNER}",
                "REPOSITORY_OWNER: ${{ github.repository_owner }}",
                "github.event.pull_request.head.repo.full_name == github.repository",
                "github.event_name == 'push'",
                "github.ref == 'refs/heads/main'",
                "github.actor == github.repository_owner",
                "needs: professional_authorization",
                "runs-on: ubuntu-24.04",
                'git fetch --no-tags origin "${HEAD_SHA}"',
                'test "$(git rev-parse FETCH_HEAD)" = "${HEAD_SHA}"',
                "make test.candidate.contract-profiles.orm",
                "scripts/ci/self_hosted_runner_cleanup.sh",
            )
            if any(item not in text for item in required):
                findings.add(Finding("GA012", relative, "PROFESSIONAL_TRUST_BOUNDARY_INCOMPLETE"))
            prepare_marker = "- name: Prepare host-owned artifact root before container checks"
            orm_marker = "- name: Prove settlement component profile with real ORM"
            full_marker = "- name: Run full professional quality gate (serialized artifact writers)"
            mainline_marker = "- name: Run mainline integrity gate"
            prepare_position = text.find(prepare_marker)
            orm_position = text.find(orm_marker)
            full_position = text.find(full_marker)
            mainline_position = text.find(mainline_marker)
            serialized_calls = (
                "python3 scripts/verify/ci_artifact_host_write_guard.py",
                "make ci.professional.backend.shard-verify",
                "python3 scripts/verify/ci_artifact_host_write_guard.py",
                "make ci.professional.backend.shard-reports",
                "python3 scripts/verify/ci_artifact_host_write_guard.py",
                "make ci.professional.backend.shard-tests",
            )
            full_section = (
                text[full_position:mainline_position]
                if 0 <= full_position < mainline_position
                else ""
            )
            cursor = -1
            serialized = True
            for call in serialized_calls:
                cursor = full_section.find(call, cursor + 1)
                if cursor < 0:
                    serialized = False
                    break
            ownership_boundary_complete = (
                0 <= prepare_position < orm_position < full_position
                and (
                    "if: env.PROFESSIONAL_MODE == 'full' || "
                    "env.PROFESSIONAL_MODE == 'mainline_release'"
                    in text[prepare_position:orm_position]
                )
                and "python3 scripts/verify/ci_artifact_host_write_guard.py" in text[prepare_position:orm_position]
            )
            if not serialized or not ownership_boundary_complete or re.search(
                r"make ci\.professional\.backend\.shard-(?:verify|reports|tests)\s*&", text
            ):
                findings.add(Finding("GA018", relative, "PROFESSIONAL_ARTIFACT_WRITERS_NOT_SERIALIZED"))
        if path.name == "backend_test_suite.yml":
            required = (
                "CI_PROJECT_NAME: sc-suite-${{ github.run_id }}-${{ needs.plan.outputs.suite }}-${{ matrix.index }}",
                "COMPOSE_PROJECT_NAME: sc-suite-${{ github.run_id }}-${{ needs.plan.outputs.suite }}-${{ matrix.index }}",
                "if: always()",
                "bash scripts/ci/self_hosted_runner_cleanup.sh",
            )
            if any(item not in text for item in required):
                findings.add(Finding("GA016", relative, "BACKEND_SUITE_CLEANUP_SCOPE_INCOMPLETE"))
            if "bash scripts/ci/self_hosted_runner_cleanup.sh || true" in text:
                findings.add(Finding("GA017", relative, "BACKEND_SUITE_CLEANUP_FAILURE_MASKED"))
            mask_requirements = (
                'for secret_value in "${db_password}" "${admin_password}" "${jwt_secret}" "${bootstrap_secret}"; do',
                'echo "::add-mask::${secret_value}"',
                'echo "::add-mask::${demo_password}"',
            )
            if any(item not in text for item in mask_requirements):
                findings.add(Finding("GA019", relative, "BACKEND_SUITE_DYNAMIC_SECRET_MASKING_INCOMPLETE"))
            test_routing_requirements = (
                'module_test_tags="sc_smoke/${module},sc_gate/${module},/${module}"',
                'timeout --foreground --signal=TERM --kill-after=10',
                '"${BACKEND_MODULE_TIMEOUT_SECONDS:-1200}"',
                'while IFS= read -r task_json; do',
                'task_id="${execution:-${module}}"',
                'start_heartbeat "${task_id}" "${module_log}" "${module_attempt}"',
                'pipeline_status=("${PIPESTATUS[@]}")',
                'module_status="${pipeline_status[0]}"',
                'for module_attempt in 1 2; do',
                'attempt_db="${module_db}_retry1"',
                '[[ ! "${module_status}" =~ ^(137|139)$ ]]',
                'retrying once with isolated database',
                "source scripts/ci/orm_result_guard.sh",
                'orm_expect_identity="odoo.addons.${module}.tests."',
                'orm_expect_database="${attempt_db}"',
                'if ! evaluate_orm_outcome "${module_status}" "${module_log}"; then',
                '"${execution_args[@]}"',
                'done < "${ORM_TASKS_JSON}"',
            )
            if any(item not in text for item in test_routing_requirements):
                findings.add(Finding("GA020", relative, "BACKEND_SUITE_TEST_ROUTING_NOT_FAIL_CLOSED"))
        if path.name == "frontend_release_gate.yml":
            required = (
                "push:\n    branches: [main]",
                "frontend_release_gate:",
                "name: frontend_release_gate",
                "github.event.pull_request.head.repo.full_name == github.repository",
                "github.event_name == 'push'",
                "github.ref == 'refs/heads/main'",
                "github.actor == github.repository_owner",
                "cd frontend/apps/web",
                "pnpm test:release",
                "steps.release.outcome",
                "frontend_release_gate.py",
                "github.run_id",
                "github.run_attempt",
                "retention-days: 30",
                "scripts/ci/self_hosted_runner_cleanup.sh",
            )
            if any(item not in text for item in required):
                findings.add(Finding("GA013", relative, "FRONTEND_RELEASE_TRUST_BOUNDARY_INCOMPLETE"))
        if path.name == "frontend_release_evidence_bundle.yml":
            required = (
                "workflow_dispatch:",
                "contents: read",
                "actions: read",
                "checks: read",
                "github.actor == github.repository_owner",
                "github.ref == 'refs/heads/main'",
                "frontend_release_evidence_bundle.py",
                "generate_frontend_release_evidence_bundle.py",
                "retention-days: 30",
            )
            if any(item not in text for item in required):
                findings.add(Finding("GA014", relative, "RELEASE_EVIDENCE_TRUST_BOUNDARY_INCOMPLETE"))
            job_env_match = re.search(
                r"(?ms)^jobs:\n.*?^\s{4}env:\n(?P<env>(?:^\s{6}.+\n)+)",
                text,
            )
            if job_env_match and "${{ runner." in job_env_match.group("env"):
                findings.add(Finding("GA015", relative, "RUNNER_CONTEXT_FORBIDDEN_IN_JOB_ENV"))
    return sorted(findings)


def main() -> int:
    findings = scan(ROOT)
    if findings:
        print("[github_actions_security_guard] FAIL", file=sys.stderr)
        for finding in findings:
            print(
                f"- rule={finding.rule_id} path={finding.path} classification={finding.classification}",
                file=sys.stderr,
            )
        return 1
    print("[github_actions_security_guard] PASS permissions=read fork_professional=denied actions=pinned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
