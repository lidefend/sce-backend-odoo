from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.ops.owned_logic_validation import baseline_targets, offline_targets

from scripts.ci import owned_logic_validation_plan as planner


HEAD = "a" * 40
BASE = "b" * 40


class OwnedLogicValidationPlanTests(unittest.TestCase):
    def test_non_product_plan_binds_exact_head_and_offline_targets_only(self) -> None:
        head = mock.Mock(stdout=HEAD + "\n")
        diff = mock.Mock(stdout="docs/example.md\0")
        with mock.patch.object(planner.subprocess, "run", side_effect=[head, diff]):
            plan = planner.build_plan(
                base=BASE,
                head=HEAD,
                channel="backend",
            )
        self.assertEqual(plan["baseline_id"], "OWNED-LOGIC-CONTRACT-V1")
        self.assertEqual(plan["channel"], "backend")
        baseline = planner.load_baseline()
        runtime_targets = {
            target for target, contract in baseline["target_contracts"].items()
            if contract["kind"] == "runtime"
        }
        self.assertEqual(
            runtime_targets,
            {
                "verify.p0_contract_producer.p0a.descriptor_conformance",
                "verify.ui_contract.v2.revalidation.orm",
            },
        )
        self.assertEqual(
            set(baseline_targets("backend")) - set(plan["targets"]),
            runtime_targets,
            "frontend, docs and control-plane candidates must not execute product runtime targets",
        )
        self.assertTrue(plan["targets"])
        self.assertTrue(all(
            baseline["target_contracts"][target]["kind"] != "runtime"
            for target in plan["targets"]
        ))
        self.assertEqual(
            plan["targets"],
            offline_targets("backend", payload=baseline),
        )
        self.assertNotIn("product_fact_closure", plan)
        self.assertRegex(plan["plan_sha256"], r"^[0-9a-f]{64}$")

    def test_product_diff_keeps_only_offline_owned_logic_and_binds_fact_proof(self) -> None:
        head = mock.Mock(stdout=HEAD + "\n")
        diff = mock.Mock(stdout="addons/smart_core/handlers/api_data.py\0")
        with mock.patch.object(planner.subprocess, "run", side_effect=[head, diff]):
            plan = planner.build_plan(base=BASE, head=HEAD, channel="backend")

        self.assertEqual(set(baseline_targets("backend")) - set(plan["targets"]), {
            "verify.p0_contract_producer.p0a.descriptor_conformance",
            "verify.ui_contract.v2.revalidation.orm",
        })
        closure = plan["product_fact_closure"]
        self.assertEqual(closure["target"], "verify.product.fact_closure.orm")
        self.assertEqual(closure["selectors"], [
            "*/smart_construction_core:TestScenarioDirectInitialization.test_installed_database_facts_match_contract",
        ])
        self.assertEqual(closure["evidence_obligations"], [
            "database_installation", "installed_facts_to_generated_contract",
        ])

    def test_product_diff_rejects_orm_target_misclassified_as_offline(self) -> None:
        baseline = planner.load_baseline()
        baseline["target_contracts"]["verify.ui_contract.v2.revalidation.orm"]["kind"] = "contract"
        head = mock.Mock(stdout=HEAD + "\n")
        diff = mock.Mock(stdout="addons/smart_core/handlers/api_data.py\0")
        with (
            mock.patch.object(planner, "load_baseline", return_value=baseline),
            mock.patch.object(planner.subprocess, "run", side_effect=[head, diff]),
            self.assertRaisesRegex(ValueError, "invalid owned-logic target selection"),
        ):
            planner.build_plan(base=BASE, head=HEAD, channel="backend")

    def test_pr_channels_use_the_union_of_affected_inputs(self):
        def targets(channel, *paths, incremental=True):
            head = mock.Mock(stdout=HEAD + "\n")
            diff = mock.Mock(stdout="\0".join(paths) + "\0")
            with (mock.patch.object(planner.subprocess, "run", side_effect=[head, diff]),
                  mock.patch.object(planner, "product_fact_closure_scope", return_value=None)):
                return planner.build_plan(
                    base=BASE, head=HEAD, channel=channel, incremental=incremental,
                )["targets"]

        frontend = "frontend/apps/web/src/views/Dashboard.vue"
        backend = "addons/smart_construction_core/models/core/office_admin_document.py"
        metadata = [".agent/active-runs.json", ".agent/runs/X/run.json", ".agent/goals/X.yaml",
                    "docs/engineering_convergence/complexity_budget_report.md"]
        self.assertEqual(targets("backend", frontend, *metadata), ["verify.unified_page_contract.v2.schema"])
        self.assertEqual(targets("tooling", frontend, *metadata), ["verify.owned_logic_validation.unit"])
        self.assertEqual(targets("frontend", frontend), offline_targets("frontend"))
        self.assertEqual(targets("frontend", backend), ["verify.frontend.contract_shape_projection.unit"])
        self.assertEqual(targets("backend", frontend, backend), offline_targets("backend"))
        self.assertEqual(targets("tooling", "scripts/ci/contract_mechanism_impact.py"),
                         offline_targets("tooling"))
        for channel in ("backend", "frontend", "tooling"):
            for path in ("frontend/apps/web/src/app/contracts/unifiedPageContractV2.ts",
                         "unclassified/location", ".github/workflows/professional_quality_gate.yml"):
                self.assertEqual(targets(channel, path), offline_targets(channel))
            self.assertEqual(targets(channel, frontend, incremental=False), offline_targets(channel))
            self.assertEqual(targets(channel), offline_targets(channel))

    def test_head_drift_is_rejected(self) -> None:
        completed = mock.Mock(stdout="c" * 40 + "\n")
        with mock.patch.object(planner.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "differs"):
                planner.build_plan(base=BASE, head=HEAD, channel="frontend")

    def test_cli_publishes_product_fact_closure_requirement(self) -> None:
        configuration = {"paths": ["views/a.xml"]}
        native_field = {"modules": [{"module": "smart_construction_core"}]}
        for closure, expected in (
            (None, "false"),
            (
                {
                    "target": "verify.product.fact_closure.orm",
                    "configuration_fact_scope": configuration,
                    "native_field_scope": native_field,
                    "product_fact_only": True,
                },
                "true",
            ),
        ):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                output = root / "plan.json"
                github_output = root / "github-output.txt"
                plan = {
                    "targets": ["verify.ci.workflow.contract"],
                    "plan_sha256": "a" * 64,
                }
                if closure:
                    plan["product_fact_closure"] = closure
                with (
                    mock.patch.object(
                        sys,
                        "argv",
                        [
                            "owned_logic_validation_plan.py",
                            "--head",
                            HEAD,
                            "--channel",
                            "backend",
                            "--output",
                            str(output),
                            "--github-output",
                            str(github_output),
                        ],
                    ),
                    mock.patch.object(
                        planner,
                        "build_plan",
                        return_value=plan,
                    ),
                ):
                    self.assertEqual(planner.main(), 0)
                self.assertEqual(
                    json.loads(output.read_text(encoding="utf-8")),
                    plan,
                )
                published = github_output.read_text(encoding="utf-8")
                self.assertIn(
                    f"product_fact_closure_required={expected}\n",
                    published,
                )
                self.assertIn(
                    "configuration_fact_scope_json="
                    + (
                        "null\n"
                        if closure is None
                        else json.dumps(
                            configuration,
                            separators=(",", ":"),
                        )
                        + "\n"
                    ),
                    published,
                )
                self.assertIn(
                    "native_field_scope_json="
                    + (
                        "null\n"
                        if closure is None
                        else json.dumps(
                            native_field,
                            separators=(",", ":"),
                        )
                        + "\n"
                    ),
                    published,
                )
                self.assertIn(
                    "product_fact_only="
                    + ("true" if closure else "false")
                    + "\n",
                    published,
                )


if __name__ == "__main__":
    unittest.main()
