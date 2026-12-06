from __future__ import annotations

import unittest
from unittest import mock

from scripts.ci import owned_logic_validation_plan as planner


HEAD = "a" * 40
BASE = "b" * 40


class OwnedLogicValidationPlanTests(unittest.TestCase):
    def test_plan_binds_exact_head_and_semantic_targets(self) -> None:
        completed = mock.Mock(stdout=HEAD + "\n")
        with mock.patch.object(planner.subprocess, "run", return_value=completed):
            plan = planner.build_plan(
                base=BASE,
                head=HEAD,
                channel="backend",
            )
        self.assertEqual(plan["baseline_id"], "OWNED-LOGIC-CONTRACT-V1")
        self.assertEqual(plan["channel"], "backend")
        self.assertTrue(plan["targets"])
        self.assertRegex(plan["plan_sha256"], r"^[0-9a-f]{64}$")

    def test_head_drift_is_rejected(self) -> None:
        completed = mock.Mock(stdout="c" * 40 + "\n")
        with mock.patch.object(planner.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "differs"):
                planner.build_plan(base=BASE, head=HEAD, channel="frontend")


if __name__ == "__main__":
    unittest.main()
