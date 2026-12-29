#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
# The remote gate invokes this file directly, without PYTHONPATH.
sys.path.insert(0, str(ROOT))


class CIRiskWorkflowContractTests(unittest.TestCase):
    def text(self, name: str) -> str:
        return (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")

    def test_candidate_publication_boundary_precedes_label_dispatch(self):
        makefile = (ROOT / "make/codex.mk").read_text(encoding="utf-8")
        dispatch = makefile.split("candidate.required_checks.dispatch:", 1)[1].split(
            "candidate.mirror.gitee:", 1
        )[0]
        boundary = dispatch.index(
            "scripts/ci/candidate_publication_boundary.py"
        )
        create_label = dispatch.index("gh label create ci:candidate")
        remove_label = dispatch.index("--remove-label ci:candidate")
        add_label = dispatch.index("--add-label ci:candidate")
        self.assertLess(boundary, create_label)
        self.assertLess(create_label, remove_label)
        self.assertLess(remove_label, add_label)
        self.assertIn('--head-ref "$$head_ref"', dispatch)
        self.assertIn("--candidate-requested true", dispatch)

    def test_every_candidate_workflow_enforces_the_publication_boundary(self):
        for workflow in (
            "public_guard.yml",
            "professional_quality_gate.yml",
            "frontend_release_gate.yml",
            "merge_policy_gate.yml",
        ):
            with self.subTest(workflow=workflow):
                text = self.text(workflow)
                self.assertIn(
                    '--candidate-requested "${CANDIDATE_REQUESTED}"',
                    text,
                )
                self.assertIn(
                    "steps.risk.outputs.candidate_publication_blocked",
                    text,
                )
                self.assertIn(
                    "CANDIDATE_PUBLICATION_RELEASE_BRANCH_REQUIRED",
                    text,
                )

    def test_standard_checks_precede_expensive_contract_diagnostic(self):
        workflow = yaml.safe_load(self.text("frontend_release_gate.yml"))
        steps = workflow["jobs"]["frontend_release_gate"]["steps"]
        names = [step.get("name") for step in steps]
        self.assertLess(names.index("Run standard frontend checks in parallel"),
                        names.index("Run focused payment-request diagnostic"))
        diagnostic = next(step for step in steps if step.get("id") == "payment_request_diagnostic")
        self.assertNotIn("always()", diagnostic.get("if", ""))

    def test_merge_policy_gate_is_the_single_required_aggregation_job(self) -> None:
        contracts = {
            "public_guard.yml": ("  public_guard:", "    name: public_guard"),
            "professional_quality_gate.yml": (
                "  professional_authorization:",
                "    name: professional_authorization",
                "  professional_quality_gate:",
                "    name: professional_quality_gate",
            ),
            "frontend_release_gate.yml": (
                "  frontend_release_gate:",
                "    name: frontend_release_gate",
            ),
            "release_candidate_gate.yml": (
                "  release_candidate_gate:",
                "    name: release_candidate_gate",
            ),
        }
        for workflow, required in contracts.items():
            text = self.text(workflow)
            self.assertNotIn("\n    paths:", text)
            self.assertNotIn("\n    paths-ignore:", text)
            self.assertIn("cancel-in-progress: true", text)
            for item in required:
                self.assertIn(item, text)
        aggregate = self.text("merge_policy_gate.yml")
        self.assertIn("name: merge_policy_gate", aggregate)
        self.assertIn("name: merge_policy_gate", aggregate)
        self.assertIn("needs: [classify, fast, wait_for_fact_checks]", aggregate)
        self.assertIn("Resolve merge-policy lane once", aggregate)
        merge_job = aggregate.split("  merge_policy_gate:", 1)[1]
        wait_job = aggregate.split("  wait_for_fact_checks:", 1)[1].split(
            "  merge_policy_gate:", 1
        )[0]
        self.assertIn("select_authoritative_workflow_run.py", wait_job)
        self.assertIn("actions/workflows/${workflow}/runs", wait_job)
        self.assertIn('--aggregate-event "$GITHUB_EVENT_NAME"', wait_job)
        self.assertIn('--head-branch "$expected_head_branch"', wait_job)
        self.assertIn('--head-repository "$GITHUB_REPOSITORY"', wait_job)
        self.assertIn("--workflow-dispatch-producer push", wait_job)
        self.assertIn("MISSING_DEPENDENCY_GRACE_ATTEMPTS", wait_job)
        self.assertIn("wait_seconds=1380", wait_job)
        self.assertIn("wait_seconds=6900", wait_job)
        self.assertNotIn("1020", wait_job)
        self.assertNotIn('test "$count" = 1', aggregate)
        self.assertNotIn("continue-on-error:", aggregate)

    def test_candidate_checks_run_once_per_explicit_candidate_head(self) -> None:
        workflows = (
            "merge_policy_gate.yml",
            "public_guard.yml",
            "professional_quality_gate.yml",
            "frontend_release_gate.yml",
            "release_candidate_gate.yml",
        )
        for workflow in workflows:
            text = self.text(workflow)
            expected_types = (
                "types: [labeled]"
                if workflow == "release_candidate_gate.yml"
                else "types: [opened, reopened, synchronize, labeled]"
            )
            self.assertIn(expected_types, text)
            self.assertIn("workflow_dispatch:", text)
            self.assertIn("github.event.label.name == 'ci:candidate'", text)
            self.assertNotIn("inputs.expected_head", text)
            self.assertNotIn("inputs.expected_base", text)
        candidate_gate = self.text("release_candidate_gate.yml")
        self.assertIn('Candidate validation: not applicable (not executed)', candidate_gate)
        self.assertIn('exit 1', candidate_gate)

        makefile = (ROOT / "make/codex.mk").read_text(encoding="utf-8")
        dispatch = makefile.split("candidate.required_checks.dispatch:", 1)[1].split(
            "candidate.mirror.gitee:", 1
        )[0]
        self.assertIn("exactly_one_open_pr_required", dispatch)
        self.assertIn("pr_head_mismatch", dispatch)
        self.assertIn("invalid_pr_base", dispatch)
        self.assertIn("pr_head_changed_before_dispatch", dispatch)
        self.assertIn("gh label create ci:candidate", dispatch)
        self.assertIn("--force", dispatch)
        self.assertIn("--remove-label ci:candidate", dispatch)
        self.assertIn("--add-label ci:candidate", dispatch)

    def test_frontend_lane_commands_are_explicit(self) -> None:
        text = self.text("frontend_release_gate.yml")
        self.assertIn("CANDIDATE_REQUESTED:", text)
        self.assertIn("Resolve effective frontend lane", text)
        self.assertIn("steps.effective_lane.outputs.frontend_mode", text)
        self.assertIn("steps.effective_lane.outputs.run_contract_diagnostic", text)
        self.assertIn("Plan owned-logic frontend validation", text)
        self.assertIn("OWNED_LOGIC_TARGETS_JSON", text)
        self.assertIn(
            "name: owned-logic-frontend-${{ github.run_id }}-"
            "${{ github.run_attempt }}-${{ env.CHECKOUT_SHA }}",
            text,
        )
        self.assertIn("owned-logic-frontend-plan.json", text)
        self.assertIn("frontend_mode == 'full'", text)
        self.assertIn("frontend_mode == 'standard'", text)
        self.assertIn("frontend_mode != 'full'", text)
        self.assertIn("pnpm test:release", text)
        self.assertIn("pnpm -C frontend/apps/web lint:src", text)
        self.assertIn("make verify.frontend.lint.scripts", text)
        frontend_make = (ROOT / "make/frontend.mk").read_text(encoding="utf-8")
        self.assertIn("verify.frontend.pr.unit: verify.frontend.professional_relation_lifecycle.unit", frontend_make)
        self.assertIn("pnpm -C frontend/apps/web typecheck:strict", text)
        self.assertIn("pnpm -C frontend/apps/web build", text)
        self.assertIn("pnpm -C frontend/apps/web test", text)
        self.assertIn("python3 scripts/ci/frontend_professional_extension_guard.py", text)
        self.assertNotIn("continue-on-error:", text)
        self.assertNotIn("|| true", text)

        package = json.loads((ROOT / "frontend/apps/web/package.json").read_text(encoding="utf-8"))
        self.assertIn("verify.frontend.pr.unit", package["scripts"]["test"])
        self.assertIn("verify.frontend.release.audit", package["scripts"]["test:release"])
        target = "verify.frontend.pr.unit:"
        merge_units = {
            prerequisite
            for line in frontend_make.splitlines()
            if line.startswith(target)
            for prerequisite in line.removeprefix(target).split()
        }
        self.assertIn("verify.frontend.component_driver_takeover.unit", merge_units)
        self.assertIn("verify.frontend.primitive_adapter.unit", merge_units)
        self.assertIn("verify.frontend.navigation_shell.unit", merge_units)
        self.assertIn("verify.frontend.state_dashboard.unit", merge_units)
        self.assertIn("verify.frontend.collection_field_action.unit", merge_units)
        self.assertIn("verify.frontend.action_view_batch_result.unit", merge_units)
        self.assertNotIn("verify.frontend.professional_audit.unit", merge_units)

    def test_frontend_lane_keeps_sync_standard_and_candidate_full(self) -> None:
        workflow = yaml.safe_load(self.text("frontend_release_gate.yml"))
        step = next(
            step
            for step in workflow["jobs"]["frontend_release_gate"]["steps"]
            if step.get("name") == "Resolve effective frontend lane"
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "github-output"
            output.write_text("")
            script = (
                step["run"]
                .replace("${{ steps.risk.outputs.frontend_mode }}", "standard")
                .replace(
                    "${{ steps.risk.outputs.frontend_contract_diagnostic_required }}",
                    "false",
                )
            )
            result = subprocess.run(
                ["bash", "-c", script],
                env={
                    **os.environ,
                    "GITHUB_EVENT_NAME": "pull_request",
                    "CANDIDATE_REQUESTED": "false",
                    "MAINLINE_RELEASE": "false",
                    "PAYMENT_REQUEST_DIAGNOSTIC": "0",
                    "GITHUB_OUTPUT": str(output),
                },
                capture_output=True,
                text=True,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(
                "frontend_mode=standard\nrun_contract_diagnostic=false\n",
                output.read_text(),
            )

    def test_explicit_payment_diagnostic_prepares_only_its_isolated_lane(self):
        workflow = yaml.safe_load(self.text('frontend_release_gate.yml'))
        steps = workflow['jobs']['frontend_release_gate']['steps']
        step = next(s for s in steps if s.get('id') == 'effective_lane')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'github-output'
            output.write_text('')
            result = subprocess.run(['bash', '-c', step['run']], capture_output=True, text=True,
                env={**os.environ, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
                     'CANDIDATE_REQUESTED': 'false', 'PAYMENT_REQUEST_DIAGNOSTIC': '1',
                     'GITHUB_OUTPUT': str(output)})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_text(), 'frontend_mode=skip\nrun_contract_diagnostic=true\n')
        setup = next(s for s in steps if s.get('name') == 'Generate isolated acceptance environment')
        self.assertIn("run_contract_diagnostic == 'true'", setup['if'])

    def test_manual_performance_diagnostic_is_branch_only_and_never_runs_full_release(self):
        workflow = yaml.safe_load(self.text("frontend_release_gate.yml"))
        steps = {step.get("name"): step for step in workflow["jobs"]["frontend_release_gate"]["steps"]}
        lane = steps["Resolve effective frontend lane"]["run"]
        for required in ('test "${GITHUB_EVENT_NAME}" = workflow_dispatch',
                         'test "${GITHUB_REF}" != refs/heads/main',
                         'test "${PAYMENT_REQUEST_DIAGNOSTIC:-0}" != 1'):
            self.assertIn(required, lane)
        control = steps["Measure same-environment performance control"]["run"]
        self.assertIn('test "${control_sha}" = "${PERFORMANCE_DIAGNOSTIC_CONTROL_SHA}"', control)
        guard = steps["Verify payment amount readiness guard for performance diagnostic"]
        self.assertEqual(guard["if"], "env.PERFORMANCE_DIAGNOSTIC_CONTROL_SHA != ''")
        self.assertIn("PaymentCreateFailureEvidenceTest", guard["run"])
        for name in ("Execute owned-logic frontend baseline", "Run the single authoritative frontend release command",
                     "Execute governed managed ORM regressions", "Upload managed ORM execution identities",
                     "Fail closed on command or evidence identity"):
            self.assertIn("env.PERFORMANCE_DIAGNOSTIC_CONTROL_SHA == ''", steps[name]["if"])
        artifact = steps["Upload current-run non-sensitive release evidence"]["with"]["name"]
        self.assertIn("'frontend-performance-diagnostic' || 'frontend-release-evidence'", artifact)

    def test_frontend_performance_retry_is_isolated_before_release(self) -> None:
        workflow = yaml.safe_load(self.text("frontend_release_gate.yml"))
        steps = workflow["jobs"]["frontend_release_gate"]["steps"]
        names = [step.get("name") for step in steps]
        artifact_preparation_name = "Prepare host-owned frontend artifact roots"
        preparation_name = "Prepare isolated frontend performance environment"
        control_name = "Measure same-environment performance control"
        performance_name = "Run bounded frontend performance gate"
        release_name = "Run the single authoritative frontend release command"
        self.assertLess(names.index(artifact_preparation_name), names.index(preparation_name))
        self.assertLess(names.index(preparation_name), names.index(performance_name))
        self.assertLess(names.index(performance_name), names.index(release_name))
        artifact_preparation = steps[names.index(artifact_preparation_name)]
        self.assertEqual(
            artifact_preparation["if"],
            "steps.effective_lane.outputs.frontend_mode == 'full' && "
            "env.PAYMENT_REQUEST_DIAGNOSTIC != '1'",
        )
        self.assertIn("artifacts/frontend-delivery-hardening", artifact_preparation["run"])
        self.assertIn("artifacts/frontend-release-audit", artifact_preparation["run"])
        self.assertIn("ci_artifact_host_write_guard.py", artifact_preparation["run"])
        preparation = steps[names.index(preparation_name)]
        self.assertEqual(
            preparation["if"],
            "steps.effective_lane.outputs.frontend_mode == 'full' && "
            "env.PAYMENT_REQUEST_DIAGNOSTIC != '1'",
        )
        preparation_script = preparation["run"]
        self.assertLess(
            preparation_script.index(
                "mkdir -p artifacts/frontend-delivery-hardening artifacts/frontend-release-audit"
            ),
            preparation_script.index("docker compose build odoo"),
        )
        self.assertLess(
            preparation_script.index("docker compose build odoo"),
            preparation_script.index("make db.frontend.acceptance.ensure"),
        )
        self.assertIn("SC_ACCEPTANCE_FIXTURE_PASSWORD=%s", preparation_script)
        self.assertIn(">> \"${GITHUB_ENV}\"", preparation_script)
        self.assertIn("::add-mask::${fixture_password}", preparation_script)
        reload_command = "docker compose up -d --no-deps --force-recreate --wait odoo"
        control_commands = [line.strip() for line in steps[names.index(control_name)]["run"].splitlines()
                            if line.strip() and not line.lstrip().startswith("#")]
        reload_index = control_commands.index(reload_command)
        self.assertTrue(control_commands[reload_index - 1].endswith('prepare "${CHECKOUT_SHA}" "${control_sha}"'))
        self.assertEqual(control_commands[reload_index + 1], "set +e")
        performance = steps[names.index(performance_name)]
        commands = [line.strip() for line in performance["run"].splitlines()
                    if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(commands, [
            "set -euo pipefail",
            reload_command,
            "performance_status=0",
            "make --no-print-directory verify.frontend.delivery_hardening.release.performance_gate || performance_status=$?",
            'if [ "${performance_status}" -ne 0 ]; then',
            'test -z "${PERFORMANCE_DIAGNOSTIC_CONTROL_SHA:-}"',
            'python3 scripts/verify/frontend_release_audit.py --verify-known-performance-failure --sha "${CHECKOUT_SHA}"',
            "fi",
        ])
        self.assertNotIn("always()", performance["if"])
        self.assertNotIn("continue-on-error", performance)
        release = steps[names.index(release_name)]
        self.assertNotIn("always()", release["if"])
        self.assertNotIn("continue-on-error", release)
        self.assertEqual(release["env"]["SC_REUSE_RELEASE_PERFORMANCE"], "1")
        fail_closed = next(
            step for step in steps
            if step.get("name") == "Fail closed on command or evidence identity"
        )
        self.assertEqual(
            fail_closed["env"]["PERFORMANCE_COMMAND_OUTCOME"],
            "${{ steps.performance.outcome }}",
        )
        upload = next(
            step for step in steps
            if step.get("name") == "Upload current-run non-sensitive release evidence"
        )
        self.assertIn(
            "artifacts/frontend-delivery-hardening/attempts/**/performance.json",
            upload["with"]["path"],
        )
        upload_condition = " ".join(upload["if"].split())
        self.assertIn("steps.performance.outcome != 'skipped'", upload_condition)
        self.assertIn(
            "artifacts/frontend-delivery-hardening/attempts/**/attempt-execution.json",
            upload["with"]["path"],
        )

    def test_professional_gate_pins_the_node_runtime_of_the_syntax_sweep(self) -> None:
        """The sweep behind ``test.unit``/``test.contract`` parses ``.js`` files.

        Those targets check ``.js`` through ``node --input-type``, so the job
        that runs them must pin the runtime instead of inheriting whatever the
        runner image ships. The step is read from the parsed workflow, so a
        changed version, an unpinned ``@v4`` action, a commented-out version or
        an ``if: false`` guard cannot satisfy it by matching text.
        """
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        steps = workflow["jobs"]["professional_quality_checks"]["steps"]
        names = [step.get("name") for step in steps]
        pin_name = "Install pinned Node.js runtime for the syntax sweep"
        self.assertEqual(names.count(pin_name), 1, "the sweep job must pin the node runtime once")
        pin = steps[names.index(pin_name)]
        self.assertEqual(pin.get("uses"), "actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020")
        self.assertEqual(pin.get("with"), {"node-version": "22.17.0"})
        self.assertNotIn("if", pin)
        for gate in (
            "Run full professional quality gate (serialized artifact writers)",
            "Run standard backend quality gate",
        ):
            self.assertIn(gate, names)
            self.assertLess(names.index(pin_name), names.index(gate), f"{gate} must run after the pin")

    def test_full_backend_closure_is_not_an_automatic_product_step(self):
        jobs = yaml.safe_load(self.text("professional_quality_gate.yml"))["jobs"]
        auth = jobs["professional_authorization"]
        self.assertNotIn("backend_closure_required", auth["outputs"])
        self.assertFalse(
            any(step.get("id") == "backend_closure" for step in auth["steps"])
        )
        self.assertNotIn("backend_impact_suite", jobs)
        self.assertNotIn("backend_demo_suite", jobs)
        self.assertNotIn("backend_acceptance_suite", jobs)
        self.assertNotIn(
            "backend_iteration_lanes.py plan",
            self.text("professional_quality_gate.yml"),
        )
        self.assertFalse(
            any(
                step.get("name") == "Enforce complete backend closure"
                for step in jobs["professional_quality_gate"]["steps"]
            )
        )

    def test_professional_owned_logic_executes_every_shared_pr_channel(self) -> None:
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        authorization = workflow["jobs"]["professional_authorization"]
        steps = authorization["steps"]
        backend = next(
            step
            for step in steps
            if step.get("name") == "Plan owned-logic backend validation"
        )
        tooling = next(
            step
            for step in steps
            if step.get("name") == "Plan owned-logic tooling validation"
        )
        self.assertIn("--channel backend", backend["run"])
        self.assertIn("--channel tooling", tooling["run"])
        self.assertEqual(
            "${{ steps.owned_logic_backend.outputs.owned_logic_targets_json }}",
            authorization["outputs"]["owned_logic_backend_targets_json"],
        )
        self.assertEqual(
            "${{ steps.owned_logic_tooling.outputs.owned_logic_targets_json }}",
            authorization["outputs"]["owned_logic_tooling_targets_json"],
        )
        owned = workflow["jobs"]["owned_logic_checks"]
        self.assertIn(
            "OWNED_LOGIC_TOOLING_TARGETS_JSON",
            owned["env"],
        )
        self.assertNotIn("configuration_fact_scope_json", authorization["outputs"])
        self.assertNotIn("native_field_scope_json", authorization["outputs"])
        self.assertNotIn("CONFIGURATION_FACT_SCOPE_JSON", owned["env"])
        self.assertNotIn("NATIVE_FIELD_SCOPE_JSON", owned["env"])
        execute = next(
            step
            for step in owned["steps"]
            if step.get("name") == "Execute owned-logic tooling and backend baseline"
        )
        self.assertIn(
            'run_channel tooling "${OWNED_LOGIC_TOOLING_TARGETS_JSON}"',
            execute["run"],
        )
        upload = next(
            step
            for step in owned["steps"]
            if step.get("name")
            == "Upload owned-logic backend and tooling plan identities"
        )
        materialize = next(
            step
            for step in owned["steps"]
            if step.get("name") == "Materialize owned-logic plan identities"
        )
        self.assertIn("owned-logic-backend-plan.json", materialize["run"])
        self.assertIn("owned-logic-tooling-plan.json", materialize["run"])
        self.assertIn("${OWNED_LOGIC_BACKEND_PLAN_SHA256}", materialize["run"])
        self.assertIn("${OWNED_LOGIC_TOOLING_PLAN_SHA256}", materialize["run"])
        self.assertIn('${PRODUCT_FACT_CLOSURE_REQUIRED}', materialize["run"])
        self.assertLess(
            owned["steps"].index(materialize),
            owned["steps"].index(upload),
        )
        self.assertIn("owned-logic-backend-plan.json", upload["with"]["path"])
        self.assertIn("owned-logic-tooling-plan.json", upload["with"]["path"])
        closure = next(
            step
            for step in owned["steps"]
            if step.get("name") == "Execute product fact closure"
        )
        self.assertIn("verify.product.fact_closure.orm", closure["run"])
        self.assertIn("owned-logic-backend-plan.json", closure["run"])
        self.assertIn("SC_CONFIGURATION_FACT_SCOPE", closure["run"])
        self.assertIn("SC_NATIVE_FIELD_SCOPE", closure["run"])
        self.assertLess(
            owned["steps"].index(materialize),
            owned["steps"].index(closure),
        )
        self.assertNotIn("--configuration-test", closure["run"])
        self.assertNotIn("--field-test", closure["run"])
        self.assertEqual(
            "${{ needs.professional_authorization.outputs.product_fact_closure_required }}",
            owned["env"]["PRODUCT_FACT_CLOSURE_REQUIRED"],
        )
        business = next(
            step
            for step in owned["steps"]
            if step.get("name") == "Execute Release L3 business completion"
        )
        self.assertIn("verify.release.business_completion.orm", business["run"])
        self.assertIn(
            "needs.professional_authorization.outputs.candidate_requested",
            owned["env"]["CANDIDATE_REQUESTED"],
        )

    def test_additional_tool_checks_exclude_the_owned_logic_baseline(self):
        workflow = yaml.safe_load(
            self.text("professional_quality_gate.yml")
        )
        auth = workflow["jobs"]["professional_authorization"]
        self.assertEqual(
            "${{ steps.partition_tool_checks.outputs.tool_checks }}",
            auth["outputs"]["tool_checks"],
        )
        step = next(
            item for item in auth["steps"]
            if item.get("id") == "partition_tool_checks"
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-output"
            output.write_text("", encoding="utf-8")
            result = subprocess.run(
                ["bash", "-c", step["run"]],
                capture_output=True,
                text=True,
                env={
                    **os.environ,
                    "GITHUB_OUTPUT": str(output),
                    "RAW_TOOL_CHECKS": (
                        "verify.ci.workflow.contract "
                        "verify.ci.scheduled_gates"
                    ),
                    "OWNED_LOGIC_TOOLING_TARGETS_JSON": json.dumps([
                        "verify.ci.workflow.contract",
                        "verify.frontend.dev.incremental.unit",
                        "verify.owned_logic_validation.unit",
                    ]),
                },
            )
            output_text = output.read_text(encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            "tool_checks=verify.ci.scheduled_gates\n",
            output_text,
        )

    def test_product_fact_closure_uploads_one_receipt_and_its_execution_log(self):
        owned = yaml.safe_load(self.text("professional_quality_gate.yml"))["jobs"][
            "owned_logic_checks"
        ]
        steps = owned["steps"]
        execute = next(
            item for item in steps
            if item.get("name") == "Execute product fact closure"
        )
        upload = next(
            item for item in steps
            if item.get("name") == "Upload product-fact closure evidence"
        )
        self.assertIn("configuration-scope.json", execute["run"])
        self.assertIn("native-field-scope.json", execute["run"])
        self.assertIn("receipt.json", execute["run"])
        self.assertIn("execution.log", execute["run"])
        self.assertIn("product-fact-closure-", upload["with"]["name"])
        self.assertIn("receipt.json", upload["with"]["path"])
        self.assertIn("execution.log", upload["with"]["path"])
        self.assertEqual(
            upload["if"],
            "steps.product_fact_closure.outcome == 'success'",
        )

    def test_product_fact_closure_archives_only_the_current_failed_attempt(self):
        steps = yaml.safe_load(self.text("professional_quality_gate.yml"))[
            "jobs"
        ]["owned_logic_checks"]["steps"]
        execute = next(step for step in steps if step.get("id") == "product_fact_closure")
        diagnostics = next(
            step for step in steps
            if step.get("name") == "Upload product-fact closure failure diagnostics"
        )
        self.assertEqual(
            diagnostics["if"], "failure() && steps.product_fact_closure.outcome == 'failure'"
        )
        self.assertIn(
            "${{ github.run_id }}-${{ github.run_attempt }}-${{ env.HEAD_SHA }}",
            diagnostics["with"]["name"],
        )
        for failed_stage in ("prerequisites", "prepare", "execute"):
            with self.subTest(stage=failed_stage), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                old = root / ".runtime/test-baseline/11"
                old.mkdir(parents=True)
                (old / "receipt.json").write_text("previous attempt")
                (root / "owned-logic-backend-plan.json").write_text("{}")
                make = root / "make"
                make.write_text(
                    "#!/bin/bash\n"
                    "set -eu\n"
                    "if [ \"$FAILED_STAGE\" != prerequisites ]; then\n"
                    "  attempt=.runtime/test-baseline/22\n"
                    "  mkdir -p \"$attempt\"\n"
                    "  echo '[local.test] attempt=22'\n"
                    "  echo 'current preparation' > \"$attempt/prepare.log\"\n"
                    "  if [ \"$FAILED_STAGE\" = execute ]; then\n"
                    "    echo 'current execution' > \"$attempt/odoo.log\"\n"
                    "    echo 'current receipt' > \"$attempt/receipt.json\"\n"
                    "  fi\n"
                    "fi\n"
                    "exit 2\n",
                    encoding="utf-8",
                )
                make.chmod(0o755)
                result = subprocess.run(
                    ["bash", "-c", execute["run"]], cwd=root, capture_output=True, text=True,
                    env={
                        **os.environ, "PATH": f"{root}:{os.environ['PATH']}",
                        "PYTHONPATH": str(ROOT), "RUNNER_TEMP": work,
                        "FAILED_STAGE": failed_stage, "MAINLINE_RELEASE": "false",
                        "CANDIDATE_REQUESTED": "false",
                    },
                )
                self.assertNotEqual(result.returncode, 0)
                evidence = root / "product-fact-closure"
                self.assertIn("exit status 2", (evidence / "make.log").read_text())
                expected = {"make.log"}
                if failed_stage != "prerequisites":
                    expected.add("prepare.log")
                if failed_stage == "execute":
                    expected.update({"odoo.log", "receipt.json"})
                    self.assertEqual((evidence / "receipt.json").read_text(), "current receipt\n")
                self.assertEqual({path.name for path in evidence.iterdir()}, expected)

    def test_professional_tool_and_full_baseline_prepare_locked_decoder_dependencies(self) -> None:
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        steps = workflow["jobs"]["professional_quality_checks"]["steps"]
        names = [step.get("name") for step in steps]
        pin = names.index("Install pinned Node.js runtime for the syntax sweep")
        install = names.index("Install locked frontend verification dependencies")
        prep = steps[install]
        self.assertEqual(
            prep.get("if"),
            "env.TOOL_CHECKS != '' || (needs.professional_authorization.outputs.candidate_requested == 'true' && env.MAINLINE_RELEASE != 'true')",
        )
        self.assertLess(pin, install)
        self.assertIn("corepack prepare pnpm@9.12.3 --activate", prep["run"])
        self.assertIn("pnpm -C frontend install --frozen-lockfile", prep["run"])
        self.assertIn("test -x frontend/apps/web/node_modules/.bin/esbuild", prep["run"])
        for consumer in (
            "Run owning tool checks for changed control plane",
            "Run complete registered offline baseline for formal release",
        ):
            self.assertLess(install, names.index(consumer))

    def test_mainline_product_fact_closure_uses_the_prepared_runtime_job(self) -> None:
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        owned_steps = workflow["jobs"]["owned_logic_checks"]["steps"]
        names = [step.get("name") for step in owned_steps]
        prepared = names.index("Prepare installed-runtime prerequisite")
        baseline = names.index("Execute owned-logic tooling and backend baseline")
        closure = names.index("Execute product fact closure")
        upload = names.index("Upload product-fact closure evidence")
        cleanup = names.index("Cleanup")
        self.assertLess(prepared, baseline)
        self.assertLess(baseline, closure)
        self.assertLess(closure, upload)
        self.assertLess(upload, cleanup)
        closure_step = owned_steps[closure]
        self.assertEqual(closure_step["if"], "env.RUN_PRODUCT_FACT_CLOSURE == 'true'")
        identify = next(step for step in owned_steps if step.get("name") == "Identify exact product template archive")
        self.assertEqual(identify["if"], closure_step["if"])
        self.assertIn(
            '["make", "--no-print-directory", "verify.product.fact_closure.orm"]',
            closure_step["run"],
        )
        self.assertIn("receipt.json", closure_step["run"])
        self.assertIn("execution.log", closure_step["run"])
        self.assertIn("ci.generated_reports.guard", closure_step["run"])
        uploaded = owned_steps[upload]
        self.assertIn("product-fact-closure-", uploaded["with"]["name"])
        quality_names = [
            step.get("name")
            for step in workflow["jobs"]["professional_quality_checks"]["steps"]
        ]
        self.assertNotIn("Execute product fact closure", quality_names)

    def test_only_orm_builds_the_isolated_image_with_the_installers_exclusions(self):
        from scripts.dev.local_test_runner import installation_test_directories
        steps = yaml.safe_load(self.text("professional_quality_gate.yml"))["jobs"]["owned_logic_checks"]["steps"]
        recipe = next(step["run"] for step in steps if step["name"] == "Prepare installed-runtime prerequisite")
        build = recipe[recipe.index('if [ "${RUN_PRODUCT_FACT_CLOSURE}"'):]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = ".env\n**/__pycache__\n"
            (root / ".dockerignore").write_text(original)
            for enabled in ("false", "true"):
                with self.subTest(enabled=enabled):
                    subprocess.run(
                        ["bash", "-ec", 'docker() { cat Dockerfile.dockerignore > effective; }\n' + build],
                        cwd=root, check=True,
                        env={**os.environ, "PYTHONPATH": str(ROOT), "RUN_PRODUCT_FACT_CLOSURE": enabled},
                    )
                    self.assertFalse((root / "Dockerfile.dockerignore").exists())
                    self.assertEqual((root / ".dockerignore").read_text(), original)
                    self.assertEqual((root / "effective").exists(), enabled == "true")
            effective = (root / "effective").read_text()
            self.assertTrue(effective.startswith(original))
            self.assertEqual(effective.splitlines()[3:], [d + "/" for d in installation_test_directories()])

    def test_formal_candidate_requires_full_orm_even_without_backend_impact(self) -> None:
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        owned = workflow["jobs"]["owned_logic_checks"]
        admission = owned["env"]["RUN_PRODUCT_FACT_CLOSURE"]
        conditions = admission.removeprefix("${{ ").removesuffix(" }}").split(" || ")
        self.assertCountEqual(conditions, [
            f"needs.professional_authorization.outputs.{name} == 'true'"
            for name in ("mainline_release", "candidate_requested", "product_fact_closure_required")
        ])
        producer = next(step["run"] for step in owned["steps"] if step.get("name") == "Execute product fact closure")
        python = producer.split("<<'PY' | tee", 1)[1].split("\n", 1)[1].split("\nPY\n", 1)[0]
        from scripts.ci.ci_risk_classifier import classify
        from scripts.ci.contract_mechanism_impact import product_fact_closure_scope
        from scripts.ci.owned_logic_validation_plan import build_plan

        current = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        no_diff_plan = build_plan(base=current, head=current, channel="backend", root=ROOT)
        self.assertNotIn("product_fact_closure", no_diff_plan)
        candidate_cases = (
            ("release branch workflow_dispatch", [], {}, "workflow_dispatch"),
            ("frontend-only candidate", ["frontend/apps/web/src/App.vue"], {}, "pull_request"),
            ("identical BASE and HEAD", [], no_diff_plan.get("product_fact_closure") or {}, "workflow_dispatch"),
            ("candidate with a scoped native field change", [], {"native_field_scope": {"fields": []}}, "pull_request"),
        )
        for scenario, paths, closure, event in candidate_cases:
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                classification = classify(
                    paths,
                    event_name=event,
                    ref="refs/heads/release/test-orm-admission",
                    head_ref="release/test-orm-admission",
                    candidate_requested=True,
                )
                self.assertFalse(classification.candidate_publication_blocked)
                planned = bool(closure or product_fact_closure_scope(paths))
                evidence = Path(directory)
                plan = evidence / "plan.json"
                plan.write_text(json.dumps({"product_fact_closure": closure}))
                authorization = {
                    "mainline_release": "false",
                    "candidate_requested": "true",
                    "product_fact_closure_required": str(planned).lower(),
                }
                self.assertTrue(any(
                    authorization[condition.split(".")[-1].split(" ")[0]] == "true"
                    for condition in conditions
                ))
                environment = {key.upper(): value for key, value in authorization.items()}
                environment["GITHUB_EVENT_NAME"] = event
                with patch.dict(os.environ, environment, clear=True), patch.object(
                    sys, "argv", ["-", str(plan), str(evidence)],
                ), patch.object(subprocess, "run") as execute:
                    exec(compile(python, "professional_quality_gate.yml", "exec"), {})
                execute.assert_called_once()
                self.assertEqual(execute.call_args.kwargs["env"]["SC_PRODUCT_FACT_RELEASE_MODE"], "release")
                self.assertFalse((evidence / "native-field-scope.json").exists())

    def test_professional_gate_prepares_bubblewrap_for_real_sandbox_contract(self) -> None:
        """The workflow contract executes the formal executor's real bwrap tests."""
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        steps = workflow["jobs"]["professional_quality_checks"]["steps"]
        names = [step.get("name") for step in steps]
        prep_name = "Prepare governed verification dependencies"
        tool_name = "Run owning tool checks for changed control plane"
        prep = steps[names.index(prep_name)]
        self.assertNotIn("if", prep)
        self.assertIn("sudo apt-get install -y ripgrep bubblewrap", prep["run"])
        self.assertIn("command -v bwrap", prep["run"])
        self.assertIn("bwrap --version", prep["run"])
        self.assertIn("bwrap --unshare-all --die-with-parent --new-session", prep["run"])
        self.assertIn("deploy/gitee-ci/bwrap-userns-restrict", prep["run"])
        self.assertIn("apparmor_parser -r", prep["run"])
        self.assertEqual(prep["run"].count("bwrap_smoke"), 3)
        self.assertLess(names.index(prep_name), names.index(tool_name))

    def test_public_guard_skips_history_scan_only_for_fast_lane(self) -> None:
        text = self.text("public_guard.yml")
        self.assertIn("name: public_guard_classify", text)
        self.assertIn("steps.risk.outputs.lane", text)
        self.assertIn("if: needs.classify.outputs.lane != 'FAST'", text)
        self.assertIn("Scan governed product history", text)
        self.assertIn('case "${GITHUB_EVENT_NAME}" in', text)
        self.assertIn("schedule|workflow_dispatch)", text)
        self.assertIn("pull_request|push)", text)
        candidate_scan = text.split("            pull_request|push)", 1)[1].split(";;", 1)[0]
        self.assertIn('repository_clean_history_guard.py --candidate-head "${CHECKOUT_SHA}"', candidate_scan)
        self.assertNotIn("--trusted-base", text)
        public_job = text.split("  public_guard:", 1)[1]
        self.assertIn("ref: ${{ env.CHECKOUT_SHA }}", public_job)
        self.assertIn("fetch-depth: 0", public_job)
        self.assertIn("make verify.repository.clean_history", text)

    def test_public_history_actual_shell_routes_events_and_propagates_failure(self) -> None:
        """Execute the shipped shell, intercept only the scanner command boundary."""
        workflow = yaml.safe_load(self.text("public_guard.yml"))
        steps = workflow["jobs"]["public_guard"]["steps"]
        script = next(step["run"] for step in steps if step.get("name") == "Scan governed product history")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for command in ("python3", "make"):
                stub = root / command
                stub.write_text('#!/bin/bash\nprintf "%s\\n" "$(basename "$0") $*" >> "$CALL_LOG"\nexit "$SCAN_EXIT"\n')
                stub.chmod(0o755)
            for event in ("pull_request", "push", "schedule", "workflow_dispatch", "unknown_event"):
                for scanner_exit in (0, 9):
                    with self.subTest(event=event, scanner_exit=scanner_exit):
                        log = root / "calls"
                        log.write_text("")
                        head = "a" * 40
                        env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                                   CALL_LOG=str(log), SCAN_EXIT=str(scanner_exit),
                                   GITHUB_EVENT_NAME=event, CHECKOUT_SHA=head, BASE_SHA="b" * 40)
                        result = subprocess.run(["bash", "-c", script], env=env, text=True, capture_output=True)
                        self.assertEqual(result.returncode, scanner_exit, result.stderr)
                        expected = (f"python3 scripts/verify/repository_clean_history_guard.py --candidate-head {head}"
                                    if event in ("pull_request", "push") else "make verify.repository.clean_history")
                        self.assertEqual(log.read_text().splitlines(), [expected])

    def test_professional_history_scan_fetches_public_refs_before_checks(self) -> None:
        workflow = yaml.safe_load(self.text("professional_quality_gate.yml"))
        steps = workflow["jobs"]["professional_quality_checks"]["steps"]
        names = [step.get("name") for step in steps]
        fetch_index = names.index("Fetch public refs for repository history verification")
        fetch = steps[fetch_index]
        self.assertIn("env.PROFESSIONAL_MODE == 'full'", fetch["if"])
        self.assertIn("' verify.repository.clean_history '", fetch["if"])
        self.assertIn("refs/heads/*:refs/remotes/origin/*", fetch["run"])
        self.assertIn("refs/tags/*:refs/tags/*", fetch["run"])
        for later in (
            "Re-prove checkout identity after base fetch",
            "Run owning tool checks for changed control plane",
            "Run full professional quality gate (serialized artifact writers)",
        ):
            self.assertLess(fetch_index, names.index(later))

    def test_professional_lane_commands_are_explicit(self) -> None:
        text = self.text("professional_quality_gate.yml")
        self.assertIn("frontend_changed: ${{ steps.risk.outputs.frontend_changed }}", text)
        self.assertIn(
            "frontend_runtime_changed: ${{ steps.risk.outputs.frontend_runtime_changed }}",
            text,
        )
        self.assertIn("backend_changed: ${{ steps.risk.outputs.backend_changed }}", text)
        self.assertIn("backend_runtime_changed: ${{ steps.risk.outputs.backend_runtime_changed }}", text)
        self.assertIn("control_plane_changed: ${{ steps.risk.outputs.control_plane_changed }}", text)
        self.assertIn("candidate_requested:", text)
        self.assertIn("CANDIDATE_REQUESTED:", text)
        self.assertIn("PROFESSIONAL_MODE == 'governance'", text)
        self.assertIn("github.event.action == 'labeled' && github.event.label.name == 'ci:candidate'", text)
        self.assertIn(
            "FRONTEND_CHANGED: ${{ github.event_name == 'schedule' && 'true' || needs.professional_authorization.outputs.frontend_changed }}",
            text,
        )
        self.assertIn(
            "FRONTEND_RUNTIME_CHANGED: ${{ github.event_name == 'schedule' && 'true' || needs.professional_authorization.outputs.frontend_runtime_changed }}",
            text,
        )
        self.assertIn(
            "BACKEND_CHANGED: ${{ github.event_name == 'schedule' && 'true' || needs.professional_authorization.outputs.backend_changed }}",
            text,
        )
        self.assertIn(
            "BACKEND_RUNTIME_CHANGED: ${{ github.event_name == 'schedule' && 'true' || needs.professional_authorization.outputs.backend_runtime_changed }}",
            text,
        )
        self.assertIn(
            "CONTROL_PLANE_CHANGED: ${{ github.event_name == 'schedule' && 'true' || needs.professional_authorization.outputs.control_plane_changed }}",
            text,
        )
        self.assertIn(
            "github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main')",
            text,
        )
        self.assertIn("'mainline_release'", text)
        self.assertIn(
            "- name: Execute product fact closure",
            text,
        )
        self.assertIn(
            '["make", "--no-print-directory", "verify.product.fact_closure.orm"]',
            text,
        )
        professional_mode = next(
            line for line in text.splitlines() if line.strip().startswith("PROFESSIONAL_MODE:")
        )
        self.assertIn(
            "needs.professional_authorization.outputs.candidate_requested == 'true' && 'full'",
            professional_mode,
        )
        self.assertIn("needs.professional_authorization.outputs.professional_mode", professional_mode)
        self.assertIn("outputs.backend_runtime_changed == 'true'", professional_mode)
        self.assertIn("outputs.frontend_runtime_changed == 'true'", professional_mode)
        self.assertNotIn("outputs.frontend_changed == 'true'", professional_mode)
        self.assertNotIn("outputs.backend_changed == 'true'", professional_mode)
        self.assertIn("PROFESSIONAL_MODE == 'full'", text)
        self.assertIn("PROFESSIONAL_MODE == 'standard_backend'", text)
        self.assertIn("PROFESSIONAL_MODE == 'fast'", text)
        self.assertIn("PROFESSIONAL_MODE == 'mainline'", text)
        self.assertIn(
            "MAINLINE_RELEASE: ${{ needs.professional_authorization.outputs.mainline_release }}",
            text,
        )
        self.assertIn("github.event_name != 'push'", text)
        self.assertIn("github.ref == 'refs/heads/main'", text)
        self.assertIn("make ci.professional.backend", text)
        self.assertNotIn("run: make ci\n", text)
        self.assertIn("env.PAYMENT_ORM_REQUIRED == 'true'", text)
        authorization_section = text.split("  professional_authorization:", 1)[1].split(
            "  python310_runtime_compatibility:", 1
        )[0]
        self.assertNotIn("test.chatter-timeline.authorization.orm", authorization_section)
        self.assertIn("make test.candidate.contract-profiles.orm", text)
        self.assertIn('"${CANDIDATE_REQUESTED}" = true', text)
        preparation = text.split(
            "- name: Prepare host-owned artifact root before container checks", 1
        )[1].split("- name: Report ORM verification selection", 1)[0]
        self.assertIn("if: env.PROFESSIONAL_MODE == 'full'", preparation)
        self.assertIn("python3 scripts/verify/ci_artifact_host_write_guard.py", preparation)
        full_section = text.split(
            "- name: Run full professional quality gate (serialized artifact writers)", 1
        )[1].split("- name: Run mainline integrity gate", 1)[0]
        expected_order = (
            "python3 scripts/verify/ci_artifact_host_write_guard.py",
            "make ci.professional.backend.shard-verify",
            "python3 scripts/verify/ci_artifact_host_write_guard.py",
            "make ci.professional.backend.shard-reports",
            "python3 scripts/verify/ci_artifact_host_write_guard.py",
            "make ci.professional.backend.shard-tests",
        )
        cursor = -1
        for command in expected_order:
            cursor = full_section.find(command, cursor + 1)
            self.assertGreaterEqual(cursor, 0, command)
        # Decoder tool dependencies are required; frontend build/browser work stays in its own lane.
        self.assertNotIn("pnpm -C frontend/apps/web build", text)
        self.assertNotIn("playwright install", text)
        self.assertIn("make test.unit test.contract test.e2e.preflight", text)
        self.assertIn("make verify.product.release.version", text)
        governance_section = text.split("- name: Run governance-only quality gate", 1)[1].split(
            "- name: Run Fast lightweight quality gate", 1
        )[0]
        self.assertIn("if: env.PROFESSIONAL_MODE == 'governance'", governance_section)
        self.assertIn("test_ci_risk_workflow_contract.py", governance_section)
        self.assertIn("ci.generated_reports.guard", governance_section)
        self.assertNotIn("make ci.professional.backend", governance_section)

        fast_section = text.split("- name: Run Fast lightweight quality gate", 1)[1].split(
            "- name: Run standard frontend quality gate", 1
        )[0]
        self.assertIn("if: env.PROFESSIONAL_MODE == 'fast'", fast_section)
        self.assertNotIn("verify.contract.lint", fast_section)
        self.assertNotIn("verify.guard.registry", fast_section)
        standard_frontend_section = text.split(
            "- name: Run standard frontend quality gate", 1
        )[1].split("- name: Clean isolated runner state", 1)[0]
        self.assertIn("if: env.PROFESSIONAL_MODE == 'standard_frontend'", standard_frontend_section)
        self.assertNotIn("verify.contract.lint", standard_frontend_section)
        self.assertNotIn("verify.guard.registry", standard_frontend_section)
        self.assertIn("python3 scripts/ci/frontend_professional_extension_guard.py", standard_frontend_section)
        self.assertNotIn("continue-on-error:", text)
        self.assertNotIn("|| true", text)
        full_section = text.split(
            "- name: Run full professional quality gate (serialized artifact writers)", 1
        )[1].split("- name: Run mainline integrity gate", 1)[0]
        self.assertIn('[ "${BACKEND_RUNTIME_CHANGED}" = "false" ]', full_section)
        self.assertNotIn('[ "${BACKEND_CHANGED}" = "false" ]', full_section)
        mainline_section = text.split("- name: Run mainline integrity gate", 1)[1].split(
            "- name: Run standard backend quality gate", 1
        )[0]
        self.assertIn("test_ci_risk_workflow_contract.py", mainline_section)
        self.assertIn("github_actions_security_guard.py", mainline_section)
        self.assertIn("ci.generated_reports.guard", mainline_section)
        self.assertNotIn("ci.professional.backend", mainline_section)

    def test_orm_selection_is_distinct_from_broad_backend_static_paths(self) -> None:
        text = self.text('professional_quality_gate.yml')
        self.assertIn('orm_required: ${{ steps.risk.outputs.orm_required }}', text)
        self.assertIn("ORM_REQUIRED: ${{ github.event_name == 'schedule' || needs.professional_authorization.outputs.orm_required != 'false' }}", text)
        block = text.split('- name: Prove settlement component profile with real ORM', 1)[1].split('- name:', 1)[0]
        self.assertIn(
            "env.MAINLINE_RELEASE != 'true'",
            block,
        )
        self.assertIn("env.PAYMENT_ORM_REQUIRED == 'true'", block)
        self.assertNotIn('env.BACKEND_CHANGED', block)
        self.assertIn('make test.payment-settlement.component-profile.orm', block)
        self.assertIn('Report ORM verification selection', text)

    def test_settlement_component_profile_orm_gate_stays_wired(self) -> None:
        """Keep the settlement ORM lane wired, and record where it can run.

        The Gitee formal executor runs static lanes inside a docker-less
        bubblewrap sandbox, so it cannot execute a container-backed Odoo
        TransactionCase. This contract is therefore only a *wiring* check that
        the merge path can enforce: it fails when the runtime lane, the make
        target, the fixed tag whitelist, the zero-test rejection or the timeout
        guard is removed. Coverage of the settlement assertions comes solely
        from the isolated ORM execution, never from these names.
        """
        workflow = self.text("professional_quality_gate.yml")
        self.assertIn("- name: Prove settlement component profile with real ORM", workflow)
        self.assertIn("make test.payment-settlement.component-profile.orm", workflow)

        makefile = (ROOT / "make/dev_test.mk").read_text(encoding="utf-8")
        self.assertIn(
            "test.payment-settlement.component-profile.orm: guard.prod.forbid", makefile
        )
        self.assertIn(
            "SC_AUTHORIZATION_ORM_TEST_TAGS=payment_settlement_component_profile", makefile
        )

        runner = (ROOT / "scripts/test/admin_vis_p3_project_record_rule_orm.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn("payment_settlement_component_profile)", runner)
        self.assertIn("timeout --signal=TERM --kill-after=30", runner)
        self.assertIn('source "$ROOT_DIR/scripts/ci/orm_result_guard.sh"', runner)
        self.assertIn("evaluate_orm_outcome", runner)
        # A 0 timeout would disable the watchdog and an unbounded one would let a
        # wedged run outlive every gate, so the runner validates the budget and
        # pins the identity/count of the fixed tag it launches.
        self.assertIn('validate_orm_timeout "$orm_timeout_seconds" || exit 2', runner)
        self.assertIn("orm_expect_count=7", runner)
        self.assertIn('orm_expect_identity="test_payment_settlement_component_profile"', runner)
        self.assertIn("validate_orm_expect_count", runner)
        self.assertIn("ADMIN_VIS_P3_CLEANUP_OK=", runner)

        # The rejection rules are container-free on purpose: this is the part of
        # the settlement ORM lane the docker-less Gitee executor can execute.
        guard = (ROOT / "scripts/ci/orm_result_guard.sh").read_text(encoding="utf-8")
        self.assertIn("validate_orm_timeout", guard)
        self.assertIn("validate_orm_expect_count", guard)
        self.assertIn("orm_expect_identity", guard)
        # Collection is proven from module-qualified test start lines only. A
        # bare `Starting ` count also matches Odoo lifecycle lines such as
        # `odoo.service.server: Starting post tests`, so it would both inflate
        # the count and satisfy the identity pin without the test running.
        self.assertIn("odoo\\.addons\\.[[:alnum:]_.]+: Starting ", guard)
        self.assertNotIn("grep -c 'Starting '", guard)
        self.assertIn('grep -F -- "${token}" >/dev/null', guard)
        self.assertNotIn('grep -qF -- "${token}"', guard)
        self.assertIn("odoo.service.server: Starting post tests", guard)
        self.assertIn("return 4", guard)
        self.assertIn("return 5", guard)
        self.assertIn("return 6", guard)
        self.assertIn("return 7", guard)
        self.assertIn("return 8", guard)
        self.assertIn('"${1:-}" == "--self-test"', guard)

        executor = (ROOT / "scripts/ci/gitee_formal_executor.py").read_text(encoding="utf-8")
        self.assertIn("unsupported_lane_requires_runtime_preparation", executor)
        self.assertIn('static("bash", "scripts/ci/orm_result_guard.sh", "--self-test")', executor)

        # Candidate PRs on Gitee resolve to public_guard/required, so the guard
        # self-test must be part of that lane's argv, not only of the
        # professional lanes that are not reachable without a runtime host.
        from scripts.ci.gitee_formal_executor import recipes

        public_guard_argv = [
            argv
            for argv, _ in recipes("public_guard", "required", "39a90e6da4f25c6942fdddb7aa07032dd02da7cc")
            if "orm_result_guard" in " ".join(argv)
        ]
        self.assertEqual(
            public_guard_argv,
            [["bash", "scripts/ci/orm_result_guard.sh", "--self-test"]],
        )

        module = (
            ROOT / "addons/smart_construction_core/tests/test_payment_settlement_component_profile.py"
        ).read_text(encoding="utf-8")
        self.assertIn('@tagged("payment_settlement_component_profile"', module)

    def test_shared_orm_installation_preserves_independent_verdicts(self) -> None:
        runner = (ROOT / "scripts/test/admin_vis_p3_project_record_rule_orm.sh").read_text()
        expectation = runner.split('set_suite_expectation() {', 1)[1].split('\ncase "${ENV:-dev}"', 1)[0]
        loop = runner.split('# Share only installation:', 1)[1]
        loop = loop[loop.index('base_test_log='):]
        # Execute the actual shell loop with a fake Odoo process, retaining the
        # real result guard. A clean first suite must never mask a bad second.
        fake = r"""
        timeout() {
          local tag= arg count=5 i
          while [ "$#" -gt 0 ]; do
            arg="$1"; shift
            if [ "$arg" = --test-tags ]; then tag="$1"; shift; fi
          done
          echo "$tag" >> "$CALLS"
          [ "$tag" != payment_settlement_component_profile ] || count=7
          if [ "$tag" = "$BAD_SUITE" ]; then
            case "$BAD_KIND" in
              exit) return 1 ;;
              zero) count=0 ;;
              truncated) count=6 ;;
              foreign) tag=wrong_suite ;;
            esac
          fi
          for ((i=0; i<count; i++)); do
            echo "INFO db odoo.addons.smart_core.tests.test_${tag}: Starting TestSuite.test_${i} ..."
          done
          echo "0 failed, 0 error(s) of $count tests"
        }
        """
        for bad_suite, kind in [('', ''), ('chatter_timeline_authorization_orm', 'zero'),
                                ('payment_settlement_component_profile', 'zero'),
                                ('payment_settlement_component_profile', 'truncated'),
                                ('payment_settlement_component_profile', 'foreign'),
                                ('payment_settlement_component_profile', 'exit')]:
            with self.subTest(suite=bad_suite, kind=kind), tempfile.TemporaryDirectory() as directory:
                script = ('set -euo pipefail\nsource scripts/ci/orm_result_guard.sh\n'
                          + 'set_suite_expectation() {' + expectation + '\n' + fake
                          + '\nsuite_tags=(chatter_timeline_authorization_orm payment_settlement_component_profile)\n'
                          + 'compose=(fake); odoo_common=(odoo); orm_timeout_seconds=30\n'
                          + 'test_log="$TEST_ROOT/test.log"; test_logs=()\n' + loop)
                result = subprocess.run(['bash', '-c', script], cwd=ROOT, text=True,
                                        capture_output=True, env={**os.environ, 'TEST_ROOT': directory,
                                        'CALLS': directory + '/calls', 'BAD_SUITE': bad_suite, 'BAD_KIND': kind})
                calls = Path(directory, 'calls').read_text().splitlines()
                self.assertEqual(result.returncode == 0, not bad_suite, result.stdout + result.stderr)
                self.assertEqual(len(calls), 1 if bad_suite.startswith('chatter') else 2)
                if not bad_suite:
                    self.assertEqual(result.stdout.count('suite='), 2)

    def test_nightly_candidate_is_separate_from_main_push(self) -> None:
        for workflow in (
            "frontend_release_gate.yml",
            "professional_quality_gate.yml",
            "public_guard.yml",
            "release_candidate_gate.yml",
        ):
            text = self.text(workflow)
            self.assertIn("cron: '0 18 * * *'", text)
        frontend = self.text("frontend_release_gate.yml")
        self.assertIn("github.event_name == 'schedule'", frontend)
        self.assertIn("mainline_release", frontend)
        # The nightly schedule must not be cancelled by a concurrent main push,
        # while every pull_request action for one PR/source identity collapses
        # into the same group. A candidate label therefore supersedes the
        # preceding synchronize run instead of creating two authoritative suites.
        for workflow in (
            "frontend_release_gate.yml",
            "merge_policy_gate.yml",
            "professional_quality_gate.yml",
            "public_guard.yml",
            "release_candidate_gate.yml",
        ):
            group_lines = [
                line.strip()
                for line in self.text(workflow).splitlines()
                if line.strip().startswith("group:")
            ]
            self.assertEqual(len(group_lines), 1, workflow)
            self.assertIn("github.event_name", group_lines[0], workflow)
            self.assertIn(
                "github.event_name == 'pull_request' && 'pull_request' || github.event_name",
                group_lines[0],
                workflow,
            )
            self.assertIn(
                "github.event.action == 'labeled' && github.event.label.name != 'ci:candidate'",
                group_lines[0],
                workflow,
            )
        self.assertNotIn("github.event_name != 'pull_request' || github.event.action", frontend)
        professional = self.text("professional_quality_gate.yml")
        self.assertNotIn(
            "if: github.event_name == 'schedule' || steps.risk.outputs.professional_mode == 'full'",
            professional,
        )
        self.assertIn("outputs.python310_tools != ''", professional)
        release = self.text("release_candidate_gate.yml")
        self.assertNotIn("  push:\n    branches: [main]", release)

        makefile = (ROOT / "make/ci.mk").read_text(encoding="utf-8")
        professional_target = makefile.split("ci.professional.backend:", 1)[1].split("\n", 1)[0]
        self.assertIn("verify.unified_page_contract.v2.professional_backend", professional_target)
        self.assertNotIn("verify.unified_page_contract.v2.frontend_static", professional_target)

    def test_validation_lane_boundaries_keep_scheduled_release_full_and_distinct(self) -> None:
        scheduled = (
            "public_guard.yml",
            "professional_quality_gate.yml",
            "frontend_release_gate.yml",
            "release_candidate_gate.yml",
        )
        for name in scheduled:
            self.assertIn("cron: '0 18 * * *'", self.text(name))

        professional = yaml.safe_load(self.text("professional_quality_gate.yml"))
        authorization = professional["jobs"]["professional_authorization"]
        quality = professional["jobs"]["professional_quality_checks"]
        self.assertNotIn(
            "github.event_name == 'schedule'",
            authorization["outputs"]["candidate_requested"],
        )
        self.assertIn(
            "github.event_name == 'schedule'",
            authorization["outputs"]["mainline_release"],
        )
        self.assertNotIn("backend_impact_suite", professional["jobs"])
        owned_steps = professional["jobs"]["owned_logic_checks"]["steps"]
        closure = next(
            step for step in owned_steps
            if step.get("name") == "Execute product fact closure"
        )
        self.assertIn(
            '["make", "--no-print-directory", "verify.product.fact_closure.orm"]',
            closure["run"],
        )
        self.assertEqual(
            "${{ steps.risk.outputs.backend_tooling_changed }}",
            authorization["outputs"]["backend_tooling_changed"],
        )
        self.assertIn("'mainline_release'", quality["env"]["PROFESSIONAL_MODE"])
        self.assertEqual(
            quality["env"]["ORM_REQUIRED"],
            "${{ github.event_name == 'schedule' || needs.professional_authorization.outputs.orm_required != 'false' }}",
        )
        baseline = next(
            step for step in quality["steps"]
            if step.get("run") == "make verify.test.baseline"
        )
        self.assertEqual(
            baseline["if"],
            "env.CANDIDATE_REQUESTED == 'true' && env.MAINLINE_RELEASE != 'true'",
        )

        frontend = yaml.safe_load(self.text("frontend_release_gate.yml"))
        frontend_job = frontend["jobs"]["frontend_release_gate"]
        self.assertNotIn("github.event_name == 'schedule'", frontend_job["env"]["CANDIDATE_REQUESTED"])
        self.assertIn("github.event_name == 'schedule'", frontend_job["env"]["MAINLINE_RELEASE"])
        effective = next(
            step for step in frontend_job["steps"]
            if step.get("name") == "Resolve effective frontend lane"
        )
        self.assertIn("mode='mainline_release'", effective["run"])
        self.assertIn(
            "Plan owned-logic frontend validation",
            str(frontend_job["steps"]),
        )

        public = self.text("public_guard.yml")
        self.assertIn("schedule|workflow_dispatch)", public)
        self.assertIn("make verify.repository.clean_history", public)

        backend = self.text("backend_test_suite.yml")
        self.assertNotIn("\n  schedule:", backend)
        self.assertIn("workflow_call:", backend)

        from scripts.ci.release_condition import (
            MAINLINE_REQUIRED_WORKFLOWS,
            REQUIRED_WORKFLOWS,
        )

        self.assertEqual(
            REQUIRED_WORKFLOWS,
            {
                ".github/workflows/public_guard.yml",
                ".github/workflows/professional_quality_gate.yml",
                ".github/workflows/frontend_release_gate.yml",
                ".github/workflows/merge_policy_gate.yml",
            },
        )
        self.assertNotIn(
            ".github/workflows/merge_policy_gate.yml",
            MAINLINE_REQUIRED_WORKFLOWS,
        )
        self.assertNotIn(
            "  push:\n    branches: [main]",
            self.text("release_candidate_gate.yml"),
        )

    def test_cache_keys_bind_lockfile_and_runtime(self) -> None:
        text = self.text("frontend_release_gate.yml")
        self.assertIn("actions/cache@0057852bfaa89a56745cba8c7296529d2fc39830", text)
        self.assertIn("actions/setup-node@49933ea5288caeca8642d1e84afbd3f7d6820020", text)
        self.assertIn("node-version: 22.17.0", text)
        self.assertIn("hashFiles('frontend/pnpm-lock.yaml')", text)
        self.assertIn("node22.17.0", text)

    def test_frontend_full_policy_is_surface_specific(self) -> None:
        policy = json.loads(
            (ROOT / "config/ci/risk_tiering_v1.json").read_text(encoding="utf-8")
        )
        patterns = set(policy["frontend_full_paths"])
        self.assertIn("frontend/pnpm-lock.yaml", patterns)
        self.assertIn(".github/workflows/frontend_release_gate.yml", patterns)
        self.assertNotIn("scripts/release/**", patterns)

    def test_professional_frontend_extension_surface_is_narrow_and_standard(self) -> None:
        policy = json.loads(
            (ROOT / "config/ci/risk_tiering_v1.json").read_text(encoding="utf-8")
        )
        owned = set(policy["standard_frontend_owned_paths"])
        self.assertEqual(
            owned,
            {
                "make/frontend_professional_extensions.mk",
                "scripts/verify/frontend_professional_*",
                "scripts/verify/test_frontend_professional_*",
            },
        )
        overrides = set(policy["high_risk_override_paths"])
        self.assertEqual(
            overrides,
            {
                "make/frontend_professional_extensions.mk",
                "scripts/ops/tooling_maintenance.py",
                "scripts/ops/test_tooling_maintenance.py",
            },
        )
        self.assertNotIn("make/frontend.mk", owned)
        self.assertNotIn("make/**", overrides)

    def test_ordinary_managed_orm_has_independent_producer_without_browser(self):
        workflow = yaml.safe_load(self.text('frontend_release_gate.yml'))
        job = workflow['jobs']['managed_orm']
        self.assertIn("github.event.action == 'labeled' && github.event.label.name != 'ci:candidate'", workflow['concurrency']['group'])
        self.assertIn("'ignored-label' || 'validation'", workflow['concurrency']['group'])
        self.assertNotIn('needs', job)
        self.assertIs(job['if'], False)
        steps = job['steps']
        setup = next(s for s in steps if s.get('name') == 'Prepare isolated ORM fixture without frontend build')
        self.assertEqual(setup['if'], "steps.risk.outputs.managed_orm_required == 'true'")
        script = setup['run']
        previous = -1
        for command in ('docker compose build odoo', 'make db.frontend.acceptance.ensure',
                        'make acceptance.frontend.fixture'):
            at = script.index(command)
            self.assertGreater(at, previous)
            previous = at
        self.assertIn('export SC_ACCEPTANCE_FIXTURE_PASSWORD=', script)
        self.assertIn('::add-mask::', script)
        self.assertNotIn('pnpm', str(job))
        self.assertNotIn('playwright', str(job))
        self.assertNotIn('make acceptance.frontend.release_snapshot', str(job))
        execute = next(s for s in steps if s.get('name') == 'Execute governed managed ORM regressions')
        upload = next(s for s in steps if s.get('name') == 'Upload managed ORM execution identities')
        for step in (execute, upload):
            self.assertEqual(step['if'], setup['if'])
        self.assertIn('--head "${CHECKOUT_SHA}"', execute['run'])
        self.assertIn('env.CHECKOUT_SHA', upload['with']['name'])
        backend = yaml.safe_load(self.text('backend_test_suite.yml'))
        verify = next(s for s in backend['jobs']['verify_coverage']['steps']
                      if s.get('name') == 'Verify changed test execution identities')
        self.assertEqual(verify['env']['MANAGED_WAIT_SECONDS'], "${{ '7200' }}")

    def test_browser_install_matches_selected_test_dependencies(self):
        workflow = yaml.safe_load(self.text('frontend_release_gate.yml'))
        steps = next(iter(workflow['jobs'].values()))['steps']
        install = next(s for s in steps if s.get('name') == 'Install locked frontend toolchain')['run']
        cache = next(s for s in steps if s.get('id') == 'playwright-cache')
        self.assertIn("run_contract_diagnostic == 'true'", cache['if'])
        for mode, diagnostic, expected in [
            ('skip', 'false', False),
            ('skip', 'true', True),
            ('owned_logic', 'false', False),
            ('standard', 'false', True),
            ('standard', 'true', True),
            ('full', 'false', True),
        ]:
            script = (
                install
                .replace("${{ steps.effective_lane.outputs.frontend_mode }}", mode)
                .replace(
                    "${{ steps.effective_lane.outputs.run_contract_diagnostic }}",
                    diagnostic,
                )
                .replace("${{ steps.playwright-cache.outputs.cache-hit }}", 'false')
            )
            stubs = 'python3() { :; }; corepack() { :; }; pnpm() { printf "%s\\n" "$*"; };\n'
            result = subprocess.run(['bash', '-c', stubs + script], text=True, capture_output=True)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(expected, 'playwright install --with-deps chromium' in result.stdout)

    def test_contract_runtime_diagnostic_uses_the_isolated_acceptance_runtime(self):
        workflow = yaml.safe_load(self.text('frontend_release_gate.yml'))
        steps = next(iter(workflow['jobs'].values()))['steps']
        for name in (
            'Generate isolated acceptance environment',
            'Freeze isolated frontend release identity',
        ):
            step = next(s for s in steps if s.get('name') == name)
            self.assertIn("run_contract_diagnostic == 'true'", step['if'])
        diagnostic = next(
            s for s in steps if s.get('name') == 'Run focused payment-request diagnostic'
        )
        self.assertIn('PAYMENT_REQUEST_DIAGNOSTIC', diagnostic['if'])
        self.assertIn("run_contract_diagnostic == 'true'", diagnostic['if'])
        self.assertEqual(
            'make --no-print-directory verify.frontend.payment_request.diagnostic',
            diagnostic['run'],
        )
        record = next(
            s for s in steps if s.get('name') == 'Record explicit non-release lane result'
        )
        self.assertIn('PAYMENT_REQUEST_DIAGNOSTIC_OUTCOME', record['env'])
        self.assertIn('RUN_CONTRACT_DIAGNOSTIC', record['env'])
        self.assertIn('STANDARD_OUTCOME', record['run'])
        cleanup = (ROOT / "scripts/ci/self_hosted_runner_cleanup.sh").read_text(encoding="utf-8")
        self.assertIn('"$contract_diagnostic_required" == "true"', cleanup)

    def test_standard_lane_without_diagnostic_records_success(self):
        workflow = yaml.safe_load(self.text("frontend_release_gate.yml"))
        steps = next(iter(workflow["jobs"].values()))["steps"]
        record = next(
            step
            for step in steps
            if step.get("name") == "Record explicit non-release lane result"
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["bash", "-c", record["run"]],
                cwd=tmp,
                env={
                    **os.environ,
                    "FRONTEND_MODE": "standard",
                    "RUN_CONTRACT_DIAGNOSTIC": "false",
                    "PAYMENT_REQUEST_DIAGNOSTIC": "0",
                    "STANDARD_OUTCOME": "success",
                    "OWNED_LOGIC_OUTCOME": "success",
                    "PAYMENT_REQUEST_DIAGNOSTIC_OUTCOME": "skipped",
                    "RISK_LANE": "STANDARD",
                    "CHECKOUT_SHA": "a" * 40,
                },
                text=True,
                capture_output=True,
            )
            self.assertEqual(0, result.returncode, result.stderr)
            payload = json.loads(
                Path(tmp, "artifacts/ci-risk-tiering/frontend-release-gate.json").read_text()
            )
            self.assertEqual("standard", payload["mode"])
            self.assertEqual("PASS", payload["result"])

    def test_merge_summary_matches_backend_and_mainline_execution(self):
        workflow = yaml.safe_load(self.text('merge_policy_gate.yml'))
        step = next(s for job in workflow['jobs'].values() for s in job.get('steps', [])
                    if s.get('name') == 'Publish lane summary')
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / 'summary'
            env = {**os.environ, 'GITHUB_STEP_SUMMARY': str(summary), 'RISK_LANE': 'HIGH_RISK',
                   'FRONTEND_MODE': 'skip', 'PROFESSIONAL_MODE': 'full',
                   'BACKEND_CHANGED': 'true', 'BACKEND_RUNTIME_CHANGED': 'true',
                   'FRONTEND_CHANGED': 'false', 'CONTROL_PLANE_CHANGED': 'false',
                   'MANAGED_ORM_REQUIRED': 'false', 'FRONTEND_FULL_REQUIRED': 'false',
                   'CANDIDATE_REQUESTED': 'false', 'FAST_RESULT': 'skipped', 'FACT_RESULT': 'success',
                   'EVENT_NAME': 'pull_request', 'REF': 'refs/pull/1/merge'}
            for event, expected in [
                ('pull_request', 'standard_backend'),
                ('push', 'mainline'),
                ('schedule', 'full'),
            ]:
                summary.write_text('')
                result = subprocess.run(['bash', '-c', step['run']], env={**env, 'EVENT_NAME': event,
                    'REF': 'refs/heads/main' if event == 'push' else env['REF']}, capture_output=True, text=True)
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertIn('| Effective professional lane | ' + expected + ' |', summary.read_text())

    def test_merge_summary_preserves_risk_derived_standard_lanes(self):
        workflow = yaml.safe_load(self.text('merge_policy_gate.yml'))
        step = next(s for job in workflow['jobs'].values() for s in job.get('steps', [])
                    if s.get('name') == 'Publish lane summary')
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / 'summary'
            scenarios = (
                ('pure_ci', 'true', 'false', 'false', 'governance'),
                ('mixed_frontend_backend', 'true', 'true', 'true', 'standard_backend'),
                ('frontend_only', 'false', 'false', 'true', 'standard_frontend'),
                ('backend_quality_tool', 'true', 'false', 'false', 'governance'),
                ('governance_only', 'false', 'false', 'false', 'governance'),
            )
            for name, backend, runtime, frontend, expected in scenarios:
                with self.subTest(scenario=name):
                    summary.write_text('')
                    env = {**os.environ, 'GITHUB_STEP_SUMMARY': str(summary),
                           'RISK_LANE': 'HIGH_RISK', 'FRONTEND_MODE': 'standard',
                           'PROFESSIONAL_MODE': 'full', 'BACKEND_CHANGED': backend,
                           'BACKEND_RUNTIME_CHANGED': runtime, 'FRONTEND_CHANGED': frontend,
                           'CONTROL_PLANE_CHANGED': 'true', 'MANAGED_ORM_REQUIRED': 'false',
                           'FRONTEND_FULL_REQUIRED': 'false',
                           'CANDIDATE_REQUESTED': 'false', 'FAST_RESULT': 'skipped',
                           'FACT_RESULT': 'success', 'EVENT_NAME': 'pull_request',
                           'REF': 'refs/pull/1/merge'}
                    result = subprocess.run(['bash', '-c', step['run']], env=env,
                                            capture_output=True, text=True)
                    self.assertEqual(0, result.returncode, result.stderr)
                    self.assertIn('| Effective professional lane | ' + expected + ' |',
                                  summary.read_text())

    def test_candidate_merge_summary_keeps_full_required_frontend(self):
        workflow = yaml.safe_load(self.text('merge_policy_gate.yml'))
        step = next(s for job in workflow['jobs'].values() for s in job.get('steps', [])
                    if s.get('name') == 'Publish lane summary')
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / 'summary'
            env = {**os.environ, 'GITHUB_STEP_SUMMARY': str(summary),
                   'RISK_LANE': 'HIGH_RISK', 'FRONTEND_MODE': 'full',
                   'PROFESSIONAL_MODE': 'full', 'BACKEND_CHANGED': 'false',
                   'BACKEND_RUNTIME_CHANGED': 'false', 'FRONTEND_CHANGED': 'true',
                   'CONTROL_PLANE_CHANGED': 'false', 'MANAGED_ORM_REQUIRED': 'false',
                   'FRONTEND_FULL_REQUIRED': 'true', 'CANDIDATE_REQUESTED': 'true',
                   'FAST_RESULT': 'skipped', 'FACT_RESULT': 'success',
                   'EVENT_NAME': 'pull_request', 'REF': 'refs/pull/1/merge'}
            result = subprocess.run(['bash', '-c', step['run']], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertIn('| Effective frontend lane | full |', summary.read_text())
            self.assertIn('| Effective professional lane | full |', summary.read_text())

    def test_merge_policy_accepts_daily_non_fast_heads_without_candidate(self):
        workflow = yaml.safe_load(self.text('merge_policy_gate.yml'))
        step = next(
            step
            for step in workflow['jobs']['merge_policy_gate']['steps']
            if step.get('name') == 'Resolve merge-policy lane once'
        )
        script = (
            step['run']
            .replace('${{ needs.wait_for_fact_checks.result }}', 'success')
            .replace('${{ needs.classify.outputs.lane }}', 'HIGH_RISK')
            .replace('${{ needs.fast.result }}', 'skipped')
        )
        accepted = subprocess.run(
            ['bash', '-c', script],
            env={**os.environ, 'EVENT_NAME': 'pull_request', 'RISK_LANE': 'HIGH_RISK',
                 'CANDIDATE_REQUESTED': 'true'},
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, accepted.returncode, accepted.stderr)
        daily = subprocess.run(
            ['bash', '-c', script],
            env={**os.environ, 'EVENT_NAME': 'pull_request', 'RISK_LANE': 'HIGH_RISK',
                 'CANDIDATE_REQUESTED': 'false'},
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, daily.returncode, daily.stderr)
        push = subprocess.run(
            ['bash', '-c', script],
            env={**os.environ, 'EVENT_NAME': 'push', 'RISK_LANE': 'RELEASE',
                 'CANDIDATE_REQUESTED': 'false'},
            capture_output=True,
            text=True,
        )
        self.assertEqual(0, push.returncode, push.stderr)

    def test_candidate_summary_distinguishes_skip_from_pass_and_rejects_failure(self):
        workflow = yaml.safe_load(self.text('release_candidate_gate.yml'))
        script = workflow['jobs']['release_candidate_gate']['steps'][0]['run']
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp) / 'summary'
            for result, code, expected in [('success', 0, 'executed and passed'),
                                           ('skipped', 0, 'not applicable (not executed)'),
                                           ('failure', 1, 'pending or failed'),
                                           ('cancelled', 1, 'pending or failed')]:
                summary.write_text('')
                rendered = (
                    script
                    .replace('${{ needs.wait_for_candidate_checks.result }}', result)
                    .replace('${{ github.event_name }}', 'pull_request')
                )
                run = subprocess.run(['bash', '-c', rendered],
                    env={**os.environ, 'GITHUB_STEP_SUMMARY': str(summary)}, capture_output=True)
                self.assertEqual(code, run.returncode)
                self.assertIn(expected, summary.read_text())
            summary.write_text('')
            scheduled = (
                script
                .replace('${{ needs.wait_for_candidate_checks.result }}', 'success')
                .replace('${{ github.event_name }}', 'schedule')
            )
            run = subprocess.run(['bash', '-c', scheduled],
                env={**os.environ, 'GITHUB_STEP_SUMMARY': str(summary)}, capture_output=True)
            self.assertEqual(0, run.returncode, run.stderr)
            output = summary.read_text()
            self.assertIn('Formal mainline release condition: satisfied', output)
            self.assertIn('deployment not authorized', output)

    def test_high_risk_policy_contains_mandatory_surfaces(self) -> None:
        policy = json.loads(
            (ROOT / "config/ci/risk_tiering_v1.json").read_text(encoding="utf-8")
        )
        patterns = set(policy["high_risk_paths"])
        required = {
            ".github/workflows/**",
            "**/security/**",
            "**/ir.model.access.csv",
            "**/*tenant*payload*",
            "migrations/**",
            "deployment/**",
            "release/**",
            "Dockerfile*",
            "docker-compose*",
            "**/*identity*lock*",
            "**/pnpm-lock.yaml",
        }
        self.assertEqual(policy["default_lane"], "HIGH_RISK")
        self.assertFalse(required - patterns)

    def test_github_is_the_only_automatic_heavy_validator(self) -> None:
        duplicated = [
            path
            for path in ROOT.glob(".gitee/**/*")
            if path.is_file() and path.suffix in {".yml", ".yaml"}
        ]
        self.assertEqual(duplicated, [])


class ParallelQualityExecutionTest(unittest.TestCase):
    def jobs(self):
        return yaml.safe_load((ROOT / '.github/workflows/professional_quality_gate.yml').read_text())['jobs']

    def test_every_risk_classifier_invocation_receives_the_pr_head_ref(self):
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            marker = "python3 scripts/ci/ci_risk_classifier.py"
            offset = 0
            invocations = 0
            while True:
                index = text.find(marker, offset)
                if index < 0:
                    break
                invocations += 1
                body = text[index:index + 700]
                head_ref_expression = "${{ github.event.pull_request.head.ref || '' }}"
                if path.name == "professional_quality_gate.yml" and invocations == 1:
                    self.assertIn('--head-ref "${PR_HEAD_REF}"', body)
                    steps = self.jobs()["professional_authorization"]["steps"]
                    classifier = next(step for step in steps if step.get("id") == "risk")
                    self.assertEqual(classifier["env"]["PR_HEAD_REF"], head_ref_expression)
                else:
                    self.assertIn(
                        f'--head-ref "{head_ref_expression}"',
                        body, f"{path.name} classifier invocation {invocations}",
                    )
                offset = index + len(marker)

    def test_native_reuse_evidence_blocks_the_existing_pr_authorization(self):
        steps = self.jobs()["professional_authorization"]["steps"]
        index = next(i for i, step in enumerate(steps) if step.get("id") == "risk")
        gate = steps[index + 1]
        self.assertEqual(gate["if"], "github.event_name == 'pull_request'")
        self.assertEqual(
            gate["env"]["NATIVE_REUSE_STATUS"], "${{ steps.risk.outputs.native_reuse_review_status }}"
        )
        self.assertIn("not_required|ready_for_review", gate["run"])
        self.assertIn("exit 1", gate["run"])

    def test_new_remediation_logic_blocks_the_existing_pr_authorization(self):
        steps = self.jobs()["professional_authorization"]["steps"]
        gate = next(
            step
            for step in steps
            if step.get("name") == "Block new logic in remediation candidates"
        )
        self.assertEqual(gate["if"], "github.event_name == 'pull_request'")
        self.assertEqual(
            gate["env"]["REMEDIATION_LOGIC_STATUS"],
            "${{ steps.risk.outputs.remediation_logic_review_status }}",
        )
        self.assertIn("not_required|convergence_only", gate["run"])
        self.assertIn("REMEDIATION_CONVERGENCE_REQUIRED", gate["run"])
        self.assertIn("exit 1", gate["run"])

    def test_independent_work_is_parallel_and_protected_name_is_unique(self):
        jobs = self.jobs()
        self.assertEqual(jobs['professional_quality_checks']['needs'], 'professional_authorization')
        self.assertNotIn('backend_impact_suite', jobs)
        self.assertEqual(set(jobs['professional_quality_gate']['needs']), {
            'professional_authorization', 'owned_logic_checks', 'contract_checks',
            'professional_quality_checks', 'python310_runtime_compatibility'})
        self.assertEqual(
            jobs['contract_checks']['needs'],
            'professional_authorization',
        )
        self.assertIn(
            "needs.professional_authorization.outputs.contract_only_scope != ''",
            jobs['contract_checks']['if'],
        )
        authorization = jobs['professional_authorization']
        self.assertEqual(
            authorization['outputs']['backend_impact_required'],
            "${{ steps.risk.outputs.contract_only_scope != '' && 'false' || steps.backend_impact.outputs.required }}",
        )
        self.assertEqual(
            authorization['outputs']['tool_checks'],
            '${{ steps.partition_tool_checks.outputs.tool_checks }}',
        )
        self.assertEqual(sum(job.get('name') == 'professional_quality_gate' for job in jobs.values()), 1)
        self.assertIn('!cancelled()', jobs['professional_quality_checks']['if'])
        self.assertIn("needs.professional_authorization.result == 'success'", jobs['professional_quality_checks']['if'])
        self.assertIn('always() && !cancelled()', jobs['professional_quality_gate']['if'])
        self.assertNotIn('always()', jobs['professional_quality_checks']['if'])
        self.assertTrue(all('checkout' not in step.get('name', '').lower()
                            for step in jobs['professional_quality_gate']['steps']))

    def test_owned_logic_replaces_full_backend_without_hiding_product_acceptance(self):
        jobs = self.jobs()
        self.assertNotIn('backend_impact_suite', jobs)
        self.assertFalse(
            any(
                step.get('name') == 'Enforce affected backend execution'
                for step in jobs['professional_quality_gate']['steps']
            )
        )
        closure = next(
            step
            for step in jobs['owned_logic_checks']['steps']
            if step.get('name') == 'Execute product fact closure'
        )
        self.assertIn('verify.product.fact_closure.orm', closure['run'])
        quality = self.jobs()['professional_quality_checks']
        baseline = next(s for s in quality['steps'] if s.get('run') == 'make verify.test.baseline')
        self.assertEqual(
            "env.CANDIDATE_REQUESTED == 'true' && env.MAINLINE_RELEASE != 'true'",
            baseline['if'],
        )
        evidence = next(s for s in quality['steps'] if s.get('name') == 'Preserve formal-release offline baseline evidence')
        self.assertEqual('.runtime/test-baseline/offline/', evidence['with']['path'])
        self.assertIn('always()', evidence['if'])
        full_gate = next(
            step for step in quality['steps']
            if step.get('name') == 'Run full professional quality gate (serialized artifact writers)'
        )
        self.assertIn(
            '[ "${CANDIDATE_REQUESTED}" != true ]',
            full_gate['run'],
        )
        self.assertIn(
            '[ "${FRONTEND_RUNTIME_CHANGED}" = "false" ]',
            full_gate['run'],
        )
        for name in ('professional_quality_gate', 'frontend_release_gate', 'public_guard',
                     'release_candidate_gate'):
            text = (ROOT / '.github/workflows' / (name + '.yml')).read_text()
            self.assertIn("cron: '0 18 * * *'", text)
            self.assertIn('python3 scripts/ci/scheduled_validation.py', text)
        backend = (ROOT / '.github/workflows/backend_test_suite.yml').read_text()
        self.assertNotIn('  schedule:', backend)
        self.assertIn('if [ "${GITHUB_EVENT_NAME}" = "pull_request" ]; then', backend)

    def test_static_quality_owners_run_before_expensive_orm_preparation(self):
        steps = self.jobs()['professional_quality_checks']['steps']
        static = next(step for step in steps if step['name'] == 'Run early static quality owners')
        static_run = static['run']
        for guard in (
            'make architecture.complexity_baseline_lock',
            'make verify.guard.registry',
            'make verify.test.coverage.registry',
            'make verify.ci.backend_impact_plan.unit',
            'scripts/verify/frontend_product_page_header_guard.py',
            'scripts/verify/frontend_delivery_hardening_guard.py',
        ):
            self.assertIn(guard, static_run)
        self.assertIn('make verify.unified_page_contract.v2.assembler', static_run)
        positions = {step['name']: index for index, step in enumerate(steps)}
        self.assertLess(
            positions['Run early static quality owners'],
            positions['Prove settlement component profile with real ORM'],
        )
        self.assertLess(
            positions['Run early static quality owners'],
            positions['Report ORM verification selection'],
        )

    def test_configuration_verdict_requires_installed_fact_contract_success(self):
        jobs = self.jobs()
        self.assertIn(
            "product_fact_only != 'true'",
            jobs['professional_quality_checks']['if'],
        )
        self.assertIn("python310_tools != ''", jobs['python310_runtime_compatibility']['if'])
        step = next(step for step in jobs['professional_quality_gate']['steps']
                    if step['name'] == 'Enforce quality and compatibility execution')
        for quality in ('success', 'skipped'):
            result = subprocess.run(['bash', '-c', step['run']], env={**os.environ,
                'EVENT_NAME': 'pull_request', 'PRODUCT_FACT_ONLY': 'true', 'TOOL_CHECKS': '',
                'QUALITY_RESULT': quality, 'PYTHON_RESULT': 'skipped', 'PYTHON_REQUIRED': 'false'},
                capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, quality == 'skipped')

    def test_mixed_fact_and_tool_checks_must_both_succeed(self):
        step = next(s for s in self.jobs()['professional_quality_gate']['steps']
                    if s['name'] == 'Enforce quality and compatibility execution')
        for tools in ('success', 'failure', 'skipped'):
            result = subprocess.run(['bash', '-c', step['run']], env={**os.environ,
                'EVENT_NAME': 'pull_request', 'PRODUCT_FACT_ONLY': 'true',
                'TOOL_CHECKS': 'verify.ci.precise_selection.unit',
                'QUALITY_RESULT': tools, 'PYTHON_RESULT': 'skipped', 'PYTHON_REQUIRED': 'false'},
                capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, tools == 'success')

    def test_unselected_python_compatibility_must_be_skipped(self):
        jobs = self.jobs()
        job = jobs['python310_runtime_compatibility']
        self.assertNotIn('professional_mode', str(job))
        self.assertIn("python310_tools != ''", job['if'])
        step = next(s for s in jobs['professional_quality_gate']['steps']
                    if s['name'] == 'Enforce quality and compatibility execution')
        for required in ('true', 'false'):
            for result in ('success', 'skipped', 'failure', 'cancelled', ''):
                outcome = subprocess.run(['bash', '-c', step['run']], env={**os.environ,
                    'EVENT_NAME': 'pull_request', 'PRODUCT_FACT_ONLY': 'false',
                    'QUALITY_RESULT': 'success', 'PYTHON_REQUIRED': required,
                    'PYTHON_RESULT': result}, capture_output=True, text=True)
                self.assertEqual(outcome.returncode == 0,
                                 result == ('success' if required == 'true' else 'skipped'))

    def test_actual_aggregate_script_rejects_missing_failed_cancelled_and_skipped(self):
        steps = self.jobs()['professional_quality_gate']['steps']
        step = next(s for s in steps if s['name'] == 'Enforce quality and compatibility execution')
        self.assertEqual(step['env']['QUALITY_RESULT'], '${{ needs.professional_quality_checks.result }}')
        self.assertEqual(step['env']['PYTHON_RESULT'], '${{ needs.python310_runtime_compatibility.result }}')
        for event in ('pull_request', 'schedule', 'workflow_dispatch', 'push'):
            for quality in ('success', 'failure', 'cancelled', 'skipped', ''):
                for python in ('success', 'failure', 'cancelled', 'skipped', ''):
                    with self.subTest(event=event, quality=quality, python=python):
                        expected = quality == 'success' and python == ('skipped' if event == 'push' else 'success')
                        result = subprocess.run(['bash', '-c', step['run']],
                            env={**os.environ, 'EVENT_NAME': event, 'QUALITY_RESULT': quality, 'PYTHON_RESULT': python, 'PRODUCT_FACT_ONLY': 'false', 'PYTHON_REQUIRED': str(event != 'push').lower()},
                            capture_output=True, text=True)
                        self.assertEqual(result.returncode == 0, expected)


if __name__ == "__main__":
    unittest.main()
