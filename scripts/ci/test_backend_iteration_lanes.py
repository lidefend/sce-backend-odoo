import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import backend_iteration_lanes as lanes


HEAD = "a" * 40
BASE = "b" * 40
TREE = "c" * 40


def plan(*, suite="product", head=HEAD, base="", modules=None, tasks=None):
    modules = modules or [f"{suite}_module"]
    return {
        "head": head,
        "base": base,
        "suite": suite,
        "scope_mode": "full",
        "modules": modules,
        "shards": [{
            "index": 0,
            "modules": modules,
            **({"tasks": tasks} if tasks is not None else {}),
        }],
    }


class PlanTests(unittest.TestCase):
    def test_run_discovery_falls_back_without_reusing_foreign_head_or_older_success(self):
        client = lanes.GitHubClient()
        rows = [
            dict(databaseId=11, headSha=HEAD, event='pull_request', conclusion='success'),
            dict(databaseId=12, headSha=HEAD, event='pull_request', conclusion='failure'),
            dict(databaseId=13, headSha='d' * 40, event='pull_request', conclusion='success'),
            dict(databaseId=14, headSha=HEAD, event='workflow_dispatch', conclusion='success'),
        ]
        with patch.object(client, '_json', side_effect=[[], rows]) as query:
            result = client.runs(lanes.PROFESSIONAL_WORKFLOW, HEAD)
        self.assertEqual([row['databaseId'] for row in result], [11, 12, 14])
        self.assertEqual(lanes.select_latest_run(result, head=HEAD, event='pull_request')['databaseId'], 12)
        self.assertIn('--commit', query.call_args_list[0].args[0])
        self.assertNotIn('--commit', query.call_args_list[1].args[0])
        self.assertIn(lanes.PROFESSIONAL_WORKFLOW, query.call_args_list[1].args[0])
        self.assertIn('100', query.call_args_list[1].args[0])
        with patch.object(client, '_json', side_effect=[[], [rows[2]]]):
            self.assertEqual(client.runs(lanes.PROFESSIONAL_WORKFLOW, HEAD), [])
        with patch.object(client, '_json', return_value=[rows[0]]) as query:
            self.assertEqual(client.runs(lanes.PROFESSIONAL_WORKFLOW, HEAD), [rows[0]])
            self.assertEqual(query.call_count, 1)
        with patch.object(client, '_json', side_effect=lanes.LaneError('API denied')) as query:
            with self.assertRaises(lanes.LaneError):
                client.runs(lanes.PROFESSIONAL_WORKFLOW, HEAD)
            self.assertEqual(query.call_count, 1)

    def test_plan_binds_exact_head_suite_base_and_complete_membership(self):
        lanes.validate_plan(
            plan(base=BASE),
            head=HEAD,
            suite="product",
            expected_modules=["product_module"],
            allowed_bases={BASE},
        )
        for change in (
            {"head": "d" * 40},
            {"suite": "demo"},
            {"scope_mode": "focused"},
            {"base": ""},
            {"modules": ["other"]},
            {"shards": [{"modules": ["product_module", "product_module"]}]},
        ):
            with self.subTest(change=change), self.assertRaises(lanes.LaneError):
                lanes.validate_plan(
                    {**plan(base=BASE), **change},
                    head=HEAD,
                    suite="product",
                    expected_modules=["product_module"],
                    allowed_bases={BASE},
                )

    def test_plan_accepts_unique_segment_tasks_and_rejects_task_drift(self):
        modules = ["core", "portal"]
        tasks = [
            {
                "module": "core",
                "execution": f"core__part_{index}",
                "test_tags": f"*/core:Test{index}",
            }
            for index in range(4)
        ] + [{
            "module": "portal",
            "execution": "",
            "test_tags": "",
        }]
        lanes.validate_plan(
            plan(base=BASE, modules=modules, tasks=tasks),
            head=HEAD,
            suite="product",
            expected_modules=modules,
            allowed_bases={BASE},
        )
        for invalid_tasks in (
            [*tasks, dict(tasks[0])],
            [{**task, "execution": "bad execution"} for task in tasks],
            tasks[:-1],
        ):
            with self.subTest(invalid_tasks=invalid_tasks), self.assertRaises(lanes.LaneError):
                lanes.validate_plan(
                    plan(base=BASE, modules=modules, tasks=invalid_tasks),
                    head=HEAD,
                    suite="product",
                    expected_modules=modules,
                    allowed_bases={BASE},
                )

    def test_closure_surface_is_exact_and_unknown_paths_do_not_require_all_lanes(self):
        for path in (
            ".github/workflows/backend_test_suite.yml",
            ".github/workflows/professional_quality_gate.yml",
            "make/ci.mk",
            "scripts/test/test.sh",
        ):
            self.assertTrue(lanes.required_for_paths([path]), path)
        for path in (
            "addons/smart_construction_core/models/project.py",
            "docs/ops/readme.md",
            "frontend/apps/web/src/App.vue",
        ):
            self.assertFalse(lanes.required_for_paths([path]), path)

    def test_pure_p4_ci_contract_does_not_expand_to_backend_suites(self):
        for path in (
            *lanes.TOOL_ONLY_PATHS,
            "scripts/ci/backend_iteration_lanes.py",
            "scripts/ci/test_backend_iteration_lanes.py",
            "scripts/ci/test_backend_test_suite_dispatch_contract.py",
            "scripts/ci/test_backend_suite_plan.py",
            "scripts/ci/test_backend_test_receipt.py",
        ):
            with self.subTest(path=path):
                self.assertFalse(lanes.required_for_paths([path]))
        self.assertTrue(lanes.required_for_paths([
            "scripts/ci/backend_iteration_lanes.py",
            "scripts/test/dependency_baseline.py",
        ]))

    def test_make_ci_closure_exemption_requires_an_exact_p4_recipe_scope(self):
        with patch.object(lanes, "p4_make_ci_recipe_only", return_value=False):
            self.assertTrue(lanes.required_for_paths(
                ["make/ci.mk"],
                base=BASE,
                head=HEAD,
            ))
        with patch.object(lanes, "p4_make_ci_recipe_only", return_value=True):
            self.assertFalse(lanes.required_for_paths(
                ["make/ci.mk"],
                base=BASE,
                head=HEAD,
            ))
            self.assertTrue(lanes.required_for_paths(
                ["make/ci.mk", "scripts/test/dependency_baseline.py"],
                base=BASE,
                head=HEAD,
            ))
        self.assertTrue(lanes.required_for_paths(["make/ci.mk"]))

    def test_pure_planner_test_does_not_expand_to_all_database_suites(self):
        pure = "scripts/ci/test_backend_impact_plan.py"
        self.assertFalse(lanes.required_for_paths([pure]))
        for runtime in ("scripts/test/dependency_baseline.py",
                        ".github/workflows/backend_new_suite.yml", "scripts/ci/test_backend_unknown.py"):
            with self.subTest(runtime=runtime):
                self.assertTrue(lanes.required_for_paths([pure, runtime]))

    def test_direct_run_selection_requires_exact_title_head_and_event(self):
        title = lanes.direct_run_title("demo", HEAD)
        rows = [
            {"databaseId": 1, "headSha": HEAD, "event": "workflow_dispatch", "displayTitle": title},
            {"databaseId": 2, "headSha": HEAD, "event": "workflow_dispatch",
             "displayTitle": lanes.direct_run_title("acceptance", HEAD)},
            {"databaseId": 3, "headSha": "d" * 40, "event": "workflow_dispatch", "displayTitle": title},
        ]
        self.assertEqual(1, lanes.select_direct_run(rows, head=HEAD, suite="demo")["databaseId"])


class FakeArtifactClient:
    def __init__(self, *, name, run_id, raw):
        self.name = name
        self.run_id = run_id
        self.raw = raw
        self.digest = "sha256:" + lanes.hashlib.sha256(raw).hexdigest()

    def artifacts(self, run_id):
        return [{"id": 9, "name": self.name, "expired": False}]

    def artifact(self, artifact_id):
        return {
            "id": artifact_id,
            "name": self.name,
            "expired": False,
            "digest": self.digest,
            "workflow_run": {"id": self.run_id},
        }

    def artifact_zip(self, artifact_id):
        return self.raw


class ArtifactTests(unittest.TestCase):
    def test_plan_artifact_is_digest_bound_and_single_file(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("backend-plan.json", json.dumps(plan()))
        raw = archive.getvalue()
        client = FakeArtifactClient(name="backend-plan-7-product", run_id=7, raw=raw)
        result = lanes.read_plan_artifact(client, run_id=7, suite="product")
        self.assertEqual("product", result["plan"]["suite"])
        self.assertTrue(result["artifact_digest"].startswith("sha256:"))

    def test_plan_artifact_rejects_digest_or_origin_drift(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("backend-plan.json", json.dumps(plan()))
        raw = archive.getvalue()
        client = FakeArtifactClient(name="backend-plan-7-product", run_id=7, raw=raw)
        client.digest = "sha256:" + "0" * 64
        with self.assertRaises(lanes.LaneError):
            lanes.read_plan_artifact(client, run_id=7, suite="product")


class CloseEfficiencyTests(unittest.TestCase):
    @patch.object(lanes, "automatic_closure", return_value=False)
    def test_full_product_from_required_ci_reuses_and_dispatches_only_auxiliary(self, _automatic):
        class Client:
            def runs(self, workflow, head):
                return []

        product_run = {
            "databaseId": 10, "headSha": HEAD, "event": "pull_request",
            "status": "completed", "conclusion": "success",
            "displayTitle": "professional_quality_gate",
            "url": "https://example.test/10", "workflowName": "professional_quality_gate",
        }
        demo_run = {
            "databaseId": 11, "headSha": HEAD, "event": "workflow_dispatch",
            "status": "completed", "conclusion": "success",
            "displayTitle": lanes.direct_run_title("demo", HEAD),
            "url": "https://example.test/11", "workflowName": "backend_test_suite",
        }
        acceptance_run = {
            "databaseId": 12, "headSha": HEAD, "event": "workflow_dispatch",
            "status": "completed", "conclusion": "success",
            "displayTitle": lanes.direct_run_title("acceptance", HEAD),
            "url": "https://example.test/12", "workflowName": "backend_test_suite",
        }
        artifacts = {
            "product": {"artifact_id": 20, "artifact_digest": "sha256:" + "1" * 64,
                        "plan": plan()},
            "demo": {"artifact_id": 21, "artifact_digest": "sha256:" + "2" * 64,
                     "plan": plan(suite="demo")},
            "acceptance": {"artifact_id": 22, "artifact_digest": "sha256:" + "3" * 64,
                           "plan": plan(suite="acceptance")},
        }
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "receipt.json"
            with patch.object(lanes, "preflight", return_value=(
                    {"number": 99}, BASE, TREE)), patch.object(
                    lanes, "expected_suite_modules",
                    side_effect=lambda head, suite: [f"{suite}_module"]), patch.object(
                    lanes, "start_or_reuse_direct",
                    side_effect=[(demo_run, True), (acceptance_run, True)]), patch.object(
                    lanes, "resolve_product_lane",
                    return_value=(product_run, artifacts["product"], False)), patch.object(
                    lanes, "wait_for_run",
                    side_effect=[product_run, demo_run, acceptance_run]), patch.object(
                    lanes, "read_plan_artifact",
                    side_effect=[artifacts["demo"], artifacts["acceptance"]]):
                manifest = lanes.close_lanes(
                    Client(),
                    branch="fix/lane",
                    head=HEAD,
                    output=output,
                    timeout_seconds=60,
                    discovery_seconds=1,
                    professional_wait_seconds=1,
                    poll_seconds=0.1,
                )
        self.assertTrue(manifest["efficiency"]["product_full_reused_from_required_ci"])
        self.assertEqual(["acceptance", "demo"], manifest["efficiency"]["dispatched_suites"])
        self.assertEqual(
            "professional_quality_gate", manifest["suites"]["product"]["source"]
        )
        self.assertEqual("", artifacts["product"]["plan"]["base"])


class MergeGateTests(unittest.TestCase):
    def test_stale_pr_base_requires_both_proven_ancestry_edges(self):
        with patch.object(lanes, "git_is_ancestor", side_effect=[True, True]):
            self.assertEqual(BASE, lanes.proven_merge_base("d" * 40, BASE, HEAD))
        with patch.object(lanes, "git_is_ancestor", side_effect=[False]):
            with self.assertRaisesRegex(lanes.LaneError, "not an ancestor"):
                lanes.proven_merge_base("d" * 40, BASE, HEAD)
        with patch.object(lanes, "git_is_ancestor", side_effect=[True, False]):
            with self.assertRaisesRegex(lanes.LaneError, "does not contain"):
                lanes.proven_merge_base("d" * 40, BASE, HEAD)

    def test_current_pr_base_is_returned_without_ancestry_queries(self):
        with patch.object(lanes, "git_is_ancestor") as ancestry:
            self.assertEqual(BASE, lanes.proven_merge_base(BASE, BASE, HEAD))
        ancestry.assert_not_called()

    @patch.object(lanes, "automatic_closure", return_value=False)
    def test_harness_change_requires_receipt_and_unrelated_pr_does_not(self, _automatic):
        class Client:
            def __init__(self, paths):
                self.paths = paths

            def pr_files(self, number):
                return self.paths

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            lanes, "preflight",
            return_value=({"number": 99}, BASE, TREE),
        ):
            missing = Path(tmp) / "missing.json"
            with self.assertRaisesRegex(lanes.LaneError, "receipt is missing"):
                lanes.verify_manifest(
                    Client(["make/ci.mk"]),
                    pr=99,
                    head=HEAD,
                    receipt=missing,
                )
            self.assertEqual(
                "not_required",
                lanes.verify_manifest(
                    Client(["addons/smart_construction_core/models/project.py"]),
                    pr=99,
                    head=HEAD,
                    receipt=missing,
                )["status"],
            )


class AutomaticClosureTests(unittest.TestCase):
    def client(self, **updates):
        from unittest.mock import Mock
        row = dict(databaseId=10, headSha=HEAD, event="pull_request", status="completed",
                   conclusion="success", workflowName="professional_quality_gate")
        row.update(updates)
        client = Mock()
        client.runs.return_value = [row]
        client.run.return_value = row
        client.pr_files.return_value = ["make/ci.mk"]
        return client

    def artifacts(self, client, run_id, suite):
        return dict(artifact_id=1, artifact_digest="sha256:abc", plan=plan(suite=suite))

    def test_automatic_closure_requires_real_all_suite_plan_artifacts(self):
        client = self.client()
        client.artifacts.return_value = [{
            "id": 1,
            "name": f"backend-plan-10-product",
            "expired": False,
        }]
        self.assertFalse(lanes.automatic_closure(client, HEAD))
        client.artifacts.return_value = [
            {"id": index, "name": f"backend-plan-10-{suite}", "expired": False}
            for index, suite in enumerate(lanes.SUITES, start=1)
        ]
        self.assertTrue(lanes.automatic_closure(client, HEAD))
        client.runs.return_value = []
        with self.assertRaisesRegex(lanes.LaneError, 'not visible yet'):
            lanes.automatic_closure(client, HEAD)

    @patch.object(lanes, "preflight", return_value=({"number": 99}, BASE, TREE))
    def test_pending_or_failed_pr_evidence_never_dispatches_fallback(self, _preflight):
        for status, conclusion in [('missing', ''), ('in_progress', ''), ('queued', ''),
                                   ('completed', 'failure'), ('completed', 'cancelled')]:
            with self.subTest(status=status, conclusion=conclusion):
                client = self.client(status=status, conclusion=conclusion)
                if status == 'missing':
                    client.runs.return_value = []
                client.artifacts.return_value = []
                with self.assertRaises(lanes.LaneError):
                    lanes.close_lanes(client, branch='refactor/test', head=HEAD,
                                      output=Path('/unused.json'), timeout_seconds=1,
                                      discovery_seconds=1, professional_wait_seconds=1,
                                      poll_seconds=0.1)
                client.dispatch.assert_not_called()

    @patch.object(lanes, "automatic_closure", return_value=True)
    @patch.object(lanes, "preflight", return_value=({"number": 99}, BASE, TREE))
    @patch.object(lanes, "expected_suite_modules", side_effect=lambda head, suite: [f"{suite}_module"])
    def test_merge_uses_remote_all_suite_artifacts_without_local_receipt(self, *_):
        client = self.client()
        with patch.object(lanes, "read_plan_artifact", side_effect=self.artifacts) as read:
            result = lanes.verify_manifest(client, pr=99, head=HEAD, receipt=Path("/missing.json"))
        self.assertEqual(set(lanes.SUITES), set(result["suites"]))
        self.assertEqual(3, read.call_count)
        client.dispatch.assert_not_called()

    def test_green_other_head_running_or_failed_cannot_satisfy_merge(self):
        for updates in (dict(headSha="d"*40), dict(status="in_progress"),
                        dict(conclusion="failure"), dict(event="workflow_dispatch")):
            with self.subTest(updates=updates), self.assertRaises(lanes.LaneError):
                lanes.verify_automatic_closure(self.client(**updates), head=HEAD, base=BASE)

    @patch.object(lanes, "expected_suite_modules", side_effect=lambda head, suite: [f"{suite}_module"])
    def test_missing_or_incomplete_auxiliary_plan_is_rejected(self, *_):
        def missing(client, run_id, suite):
            if suite == "acceptance":
                raise lanes.LaneError("missing acceptance artifact")
            return self.artifacts(client, run_id, suite)
        with patch.object(lanes, "read_plan_artifact", side_effect=missing), self.assertRaises(lanes.LaneError):
            lanes.verify_automatic_closure(self.client(), head=HEAD, base=BASE)
        def incomplete(client, run_id, suite):
            value = self.artifacts(client, run_id, suite)
            if suite == "demo":
                value["plan"]["scope_mode"] = "focused"
            return value
        with patch.object(lanes, "read_plan_artifact", side_effect=incomplete), self.assertRaises(lanes.LaneError):
            lanes.verify_automatic_closure(self.client(), head=HEAD, base=BASE)

    @patch.object(lanes, "automatic_closure", return_value=True)
    @patch.object(lanes, "preflight", return_value=({"number": 99}, BASE, TREE))
    @patch.object(lanes, "expected_suite_modules", side_effect=lambda head, suite: [f"{suite}_module"])
    def test_explicit_close_waits_for_automatic_ci_without_dispatch(self, *_):
        client = self.client()
        with tempfile.TemporaryDirectory() as tmp, patch.object(lanes, "read_plan_artifact", side_effect=self.artifacts):
            result = lanes.close_lanes(client, branch="fix/test", head=HEAD,
                output=Path(tmp)/"receipt.json", timeout_seconds=1, discovery_seconds=1,
                professional_wait_seconds=1, poll_seconds=0.01)
        self.assertEqual("passed", result["status"])
        client.dispatch.assert_not_called()

    def test_plan_uses_same_selection_as_merge(self):
        for paths, expected in [(["make/ci.mk"], True), (["docs/a.md"], False),
                                (["scripts/ci/test_backend_impact_plan.py"], False)]:
            with tempfile.TemporaryDirectory() as tmp, patch.object(lanes, "git", return_value="\n".join(paths)):
                output = Path(tmp)/"outputs"
                self.assertEqual(0, lanes.main(["plan", "--base", BASE, "--expected-head", HEAD,
                                               "--github-output", str(output)]))
                self.assertEqual(f"required={str(expected).lower()}\n", output.read_text())


if __name__ == "__main__":
    unittest.main()
