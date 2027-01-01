import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import publish_qualified_release as publication
from qualified_version_pr import next_version, write_version
from release_candidate import required_check_results, REQUIRED_CHECKS


class QualifiedReleaseTests(unittest.TestCase):
    head = "a" * 40
    tree = "b" * 40

    def condition(self):
        return dict(schema_version="sce.release_condition.v1", status="SATISFIED",
                    repository=publication.REPOSITORY, head_branch="main", exact_head=self.head,
                    exact_tree=self.tree, current_main=self.head, current_main_verified=True,
                    event="schedule", producer_event="schedule", candidate_build_eligible=True)

    def test_only_a_matching_successful_main_condition_qualifies(self):
        data = self.condition()
        publication.require_condition(data, self.head, self.tree, "schedule")
        for key, bad in dict(repository="another/repo", exact_head="1"*40, exact_tree="2"*40,
                             status="PENDING", event="pull_request", head_branch="feature/x",
                             candidate_build_eligible=1, current_main_verified=False).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                publication.require_condition(dict(data, **{key: bad}), self.head, self.tree, "schedule")

    def test_existing_release_branches_on_actual_published_source(self):
        for tag_head in (self.head, "c"*40):
            with self.subTest(tag_head=tag_head), patch.object(publication, "ExternalBackend") as cls, \
                    patch.object(publication, "prepare_version_pr") as bump, \
                    patch.object(publication.subprocess, "run") as run:
                backend = cls.return_value
                backend.publication_tool_identity.return_value = (self.head, self.tree)
                backend.remote_main.return_value = (self.head, self.tree)
                backend.tag_commit.return_value = tag_head
                version = Path("VERSION").read_text().strip()
                backend.release.return_value = dict(isDraft=False, isPrerelease=publication.publication_is_prerelease(version),
                                                    tagName=f"v{version}", body=f"Candidate source SHA: `{tag_head}`")
                publication.publish(self.condition(), self.head, "schedule")
                self.assertEqual(bump.called, tag_head != self.head)
                run.assert_not_called()

    def test_nightly_dispatch_requires_its_own_successful_gate(self):
        path = Path(__file__).resolve().parents[2] / "scripts/release/qualified-release/consume.py"
        spec = importlib.util.spec_from_file_location("release_consumer", path)
        consumer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(consumer)
        row = dict(workflow=consumer.WORKFLOW, run_id=12, attempt=1, conclusion="success")
        manifest = dict(expected_main=self.head, repository=consumer.REPOSITORY,
                        event="workflow_dispatch", head_branch="main", workflows=[row])
        self.assertEqual(consumer.gate_attempt(manifest, self.head), row)
        for bad in (dict(manifest, event="pull_request"), dict(manifest, expected_main=self.tree),
                    dict(manifest, workflows=[dict(row, conclusion="failure")])):
            with self.assertRaises(ValueError):
                consumer.gate_attempt(bad, self.head)

    def test_ready_candidate_passes_exact_identities_to_the_publication_transaction(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(publication, "ExternalBackend") as cls, \
                patch.object(publication, "artifact_directory", return_value=Path(tmp)), \
                patch.object(publication.subprocess, "run") as run:
            version = Path("VERSION").read_text().strip()
            backend = cls.return_value
            backend.publication_tool_identity.return_value = (self.head, self.tree)
            backend.remote_main.return_value = (self.head, self.tree)
            backend.release.return_value = None
            attempt = "20270101T000000Z-" + "f"*32
            directory = Path(tmp) / "attempts" / attempt
            directory.mkdir(parents=True)
            report = dict(attempt_id=attempt, attempt_number=1, status="ready", CANDIDATE_READY=True,
                          source=dict(product_version=version, commit_sha=self.head, tree_sha=self.tree,
                                      required_checks_head_sha=self.head))
            (directory / "release-report.json").write_text(json.dumps(report))
            publication.publish(self.condition(), self.head, "schedule")
            self.assertEqual(run.call_args.args[0], [
                "make", "release.publish", "ENV=dev", f"VERSION={version}",
                f"CANDIDATE_ATTEMPT_ID={attempt}", f"EXPECTED_SOURCE_SHA={self.head}",
                f"EXPECTED_LIVE_MAIN_SHA={self.head}", f"EXPECTED_PUBLICATION_TOOL_SHA={self.head}"])
            run.reset_mock()
            report["source"]["commit_sha"] = "f" * 40
            (directory / "release-report.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "identities differ"):
                publication.publish(self.condition(), self.head, "schedule")
            self.assertFalse(any("release.publish" in call.args[0] for call in run.call_args_list))

    def test_next_patch_and_rc(self):
        self.assertEqual(next_version("2.0.19"), "2.0.20")
        self.assertEqual(next_version("3.1.0-rc.9"), "3.1.0-rc.10")

    def test_version_projection_changes_only_registered_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snapshot = root / "docs/contract/snapshots/system_init_intent_admin.json"
            snapshot.parent.mkdir(parents=True)
            snapshot.write_text('{"ui_contract_raw":{"product_version":"98.7.1","schema_version":"98.7.1"}}')
            (root / "VERSION").write_text("98.7.1\n")
            write_version(root, "98.7.1", "98.7.2")
            self.assertEqual(json.loads(snapshot.read_text())["ui_contract_raw"],
                             {"product_version": "98.7.2", "schema_version": "98.7.1"})

    def test_qualified_merge_commit_uses_its_own_checks(self):
        rows = [dict(name=name, conclusion="success", status="completed", head_sha=self.head)
                for name in REQUIRED_CHECKS]
        with patch.dict("os.environ", RELEASE_CANDIDATE_QUALIFIED_MAIN=self.head), \
                patch("release_candidate.command_output", side_effect=["1 2", json.dumps({"check_runs":rows})]):
            self.assertEqual(required_check_results(self.head)[0], self.head)


if __name__ == "__main__":
    unittest.main()
