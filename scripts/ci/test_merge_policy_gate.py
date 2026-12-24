#!/usr/bin/env python3
"""Static contract for the single required Fast/Full merge gate."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class MergePolicyGateContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = (ROOT / ".github/workflows/merge_policy_gate.yml").read_text(encoding="utf-8")
        self.ruleset = (ROOT / "scripts/ops/configure_github_mirror_ruleset.sh").read_text(encoding="utf-8")

    def test_fast_and_required_paths_are_disjoint_and_fail_closed(self) -> None:
        self.assertIn("needs.classify.outputs.lane == 'FAST'", self.workflow)
        self.assertIn("Resolve merge-policy lane once", self.workflow)
        self.assertIn('if [ "${{ needs.classify.outputs.lane }}" = "FAST" ]', self.workflow)
        self.assertIn('test "${{ needs.fast.result }}" = skipped', self.workflow)
        self.assertNotIn("  full:", self.workflow)
        self.assertIn("--base", self.workflow)
        self.assertIn("--head", self.workflow)

    def test_merge_gate_waits_for_authoritative_fact_workflows(self) -> None:
        merge_job = self.workflow.split("  merge_policy_gate:", 1)[1]
        wait_job = self.workflow.split("  wait_for_fact_checks:", 1)[1].split(
            "  merge_policy_gate:", 1
        )[0]
        self.assertIn("needs: [classify, fast, wait_for_fact_checks]", merge_job)
        self.assertIn('test "${{ needs.wait_for_fact_checks.result }}" = success', merge_job)
        self.assertIn("select_authoritative_workflow_run.py", wait_job)
        self.assertIn("actions/workflows/${workflow}/runs", wait_job)
        self.assertNotIn('--event "$GITHUB_EVENT_NAME"', wait_job)
        self.assertIn('--aggregate-event "$GITHUB_EVENT_NAME"', wait_job)
        self.assertIn('--head-branch "$expected_head_branch"', wait_job)
        self.assertIn('--head-repository "$GITHUB_REPOSITORY"', wait_job)
        self.assertIn("--workflow-dispatch-producer push", wait_job)
        self.assertIn("MISSING_DEPENDENCY_GRACE_ATTEMPTS", wait_job)
        self.assertIn("Missing Merge Fact Dependencies", wait_job)
        self.assertIn("public_guard.yml", wait_job)
        self.assertIn("professional_quality_gate.yml", wait_job)
        self.assertIn("frontend_release_gate.yml", wait_job)
        self.assertIn("sleep 20", wait_job)
        self.assertIn("github.event_name == 'pull_request' && needs.classify.outputs.candidate_requested != 'true' && 25 || 120", wait_job)
        self.assertIn('if [ "${GITHUB_EVENT_NAME}" = pull_request ] && [ "${CANDIDATE_REQUESTED}" != true ]; then', wait_job)
        self.assertIn("wait_seconds=1380", wait_job)
        self.assertIn("wait_seconds=6900", wait_job)
        self.assertIn('while [ "$SECONDS" -lt "$deadline" ]', wait_job)

    def test_daily_merge_is_not_bound_to_formal_candidate_lane(self) -> None:
        self.assertIn("Publish lane summary", self.workflow)
        self.assertIn("GITHUB_STEP_SUMMARY", self.workflow)
        self.assertIn("needs.classify.outputs.frontend_mode", self.workflow)
        self.assertIn("needs.classify.outputs.professional_mode", self.workflow)
        self.assertIn("needs.classify.outputs.control_plane_changed", self.workflow)
        self.assertIn("needs.classify.outputs.candidate_requested", self.workflow)
        self.assertIn("| Control-plane change | ${CONTROL_PLANE_CHANGED} |", self.workflow)
        self.assertNotIn("requires ci:candidate formal-release qualification", self.workflow)
        self.assertIn('effective_professional="governance"', self.workflow)
        self.assertIn('effective_professional="standard_backend"', self.workflow)
        self.assertIn('effective_professional="standard_frontend"', self.workflow)
        self.assertIn("this does not grant formal-release qualification", self.workflow)
        self.assertIn("Explicit candidate validation was requested for this exact head.", self.workflow)

    def test_ruleset_requires_each_authoritative_check_without_bypass(self) -> None:
        self.assertIn(
            'readonly required_checks="frontend_release_gate merge_policy_gate professional_quality_gate public_guard"',
            self.ruleset,
        )
        for check in (
            "frontend_release_gate",
            "merge_policy_gate",
            "professional_quality_gate",
            "public_guard",
        ):
            self.assertIn(f'{{context: "{check}"}}', self.ruleset)
        self.assertIn("bypass_actors: []", self.ruleset)


if __name__ == "__main__":
    unittest.main()
