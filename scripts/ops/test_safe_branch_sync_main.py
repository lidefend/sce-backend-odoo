#!/usr/bin/env python3
from __future__ import annotations

import json
import io
from contextlib import redirect_stdout
from dataclasses import replace
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import safe_branch_sync_main as syncer


def git(root: Path, *args: str, check: bool = True, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=root, check=check, text=True, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


class SafeBranchSyncMainTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.remote = base / "origin.git"
        self.root = base / "repo"
        git(base, "init", "--bare", str(self.remote))
        git(base, "clone", str(self.remote), str(self.root))
        git(self.root, "config", "user.email", "test@example.invalid")
        git(self.root, "config", "user.name", "Test")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.delivery_log = self.root / syncer.APPEND_ONLY_CONFLICT_PATH
        self.delivery_log.parent.mkdir(parents=True, exist_ok=True)
        self.delivery_log.write_text("base-log\n", encoding="utf-8")
        self.generated_evidence = self.root / syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0]
        self.generated_evidence.parent.mkdir(parents=True, exist_ok=True)
        self.generated_evidence.write_text("base-generated\n", encoding="utf-8")
        self.active_runs = self.root / syncer.ACTIVE_RUNS_INDEX_PATH
        self.active_runs.parent.mkdir(parents=True, exist_ok=True)
        self.active_runs.write_text(
            json.dumps({"schema_version": 1, "branches": {}}, indent=2) + "\n",
            encoding="utf-8",
        )
        git(
            self.root,
            "add",
            "base.txt",
            syncer.APPEND_ONLY_CONFLICT_PATH,
            syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0],
            syncer.ACTIVE_RUNS_INDEX_PATH,
        )
        git(self.root, "commit", "-m", "base")
        git(self.root, "push", "--force", "origin", "HEAD:main")
        git(self.root, "branch", "-M", "main")
        git(self.root, "fetch", "origin", "main")
        self.old_base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "-c", "feature/local-sync")
        (self.root / "feature.txt").write_text("feature\n", encoding="utf-8")
        git(self.root, "add", "feature.txt")
        git(self.root, "commit", "-m", "feature")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        (self.root / "main.txt").write_text("main\n", encoding="utf-8")
        git(self.root, "add", "main.txt")
        git(self.root, "commit", "-m", "main")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        self.new_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def plan(self, **overrides: object) -> syncer.SyncPlan:
        values: dict[str, object] = dict(root=self.root, expected_root=self.root, governance_root=self.root, expected_branch="feature/local-sync", expected_head=self.head, expected_old_base=self.old_base, expected_main=self.new_main, pr_checker=lambda _: False, origin_checker=lambda _: True)
        values.update(overrides)
        return syncer.validate(**values)  # type: ignore[arg-type]

    def published_plan(self):
        git(self.root, "push", "origin", "HEAD:feature/local-sync")
        return self.plan(published_remote_head=self.head, pr_checker=lambda _: True)

    def finish_published(self, **overrides):
        values = dict(root=self.root, expected_branch="feature/local-sync", expected_head=self.head,
                      expected_main=self.new_main, expected_remote_head=self.head, origin_checker=lambda _: True)
        values.update(overrides)
        return syncer.finish_published_merge(**values)

    def test_published_merge_preserves_parents_and_never_pushes(self):
        plan = self.published_plan()
        with self.assertRaisesRegex(syncer.SyncError, "never rebase"):
            syncer.sync(plan)
        self.assertEqual(syncer.start_published_merge(plan)["status"], "prepared")
        head = self.finish_published()
        self.assertEqual(git(self.root, "rev-list", "--parents", "-n", "1", head).stdout.split(),
                         [head, self.head, self.new_main])
        self.assertTrue(plan.recovery_bundle.is_file())
        self.assertEqual(git(self.root, "ls-remote", "origin", "refs/heads/feature/local-sync").stdout.split()[0], self.head)

    def test_published_merge_preserves_existing_merge_history(self):
        git(self.root, "switch", "-c", "feature/side", self.old_base)
        (self.root / "side.txt").write_text("side\n")
        git(self.root, "add", "side.txt")
        git(self.root, "commit", "-m", "side")
        git(self.root, "switch", "feature/local-sync")
        git(self.root, "merge", "--no-ff", "feature/side", "-m", "existing topic merge")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        plan = self.published_plan()
        syncer.start_published_merge(plan)
        merged = self.finish_published()
        self.assertEqual(git(self.root, "rev-parse", f"{merged}^1").stdout.strip(), self.head)

    def test_published_merge_rejects_wrong_remote_head(self):
        self.published_plan()
        with self.assertRaisesRegex(syncer.SyncError, "EXPECTED_REMOTE_HEAD"):
            self.plan(published_remote_head=self.old_base, pr_checker=lambda _: True)

    def test_published_merge_requires_open_pr(self):
        self.published_plan()
        with self.assertRaisesRegex(syncer.SyncError, "existing open PR"):
            self.plan(published_remote_head=self.head)

    def test_published_merge_accepts_exact_short_history_with_extended_flag(self):
        self.published_plan()
        plan = self.plan(
            published_remote_head=self.head,
            pr_checker=lambda _: True,
            allow_extended_history=True,
            expected_commit_count=1,
        )
        self.assertEqual(plan.commit_count, 1)

    def test_non_published_extended_rewrite_keeps_lower_bound(self):
        with self.assertRaisesRegex(syncer.SyncError, r"within 13\.\.64"):
            self.plan(
                allow_extended_history=True,
                expected_commit_count=1,
            )

    def test_published_merge_finish_rejects_unrelated_staged_write(self):
        syncer.start_published_merge(self.published_plan())
        (self.root / "base.txt").write_text("unrelated\n")
        git(self.root, "add", "base.txt")
        with self.assertRaisesRegex(syncer.SyncError, "unrelated paths"):
            self.finish_published()
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), self.head)

    def test_published_merge_finish_rejects_remote_drift(self):
        syncer.start_published_merge(self.published_plan())
        git(self.remote, "update-ref", "refs/heads/main", self.old_base, self.new_main)
        with self.assertRaisesRegex(syncer.SyncError, "remote identity moved"):
            self.finish_published()

    def test_published_conflict_requires_explicit_resolution(self):
        self.prepare_generated_conflict()
        plan = self.published_plan()
        result = syncer.start_published_merge(plan)
        self.assertEqual(result["status"], "resolution_required")
        with self.assertRaisesRegex(syncer.SyncError, "unresolved conflicts"):
            self.finish_published()
        self.generated_evidence.write_text("reviewed union\n")
        git(self.root, "add", str(self.generated_evidence))
        self.finish_published()

    def prepare_generated_conflict(self, *, failed=False, rogue=False, check_failed=False):
        self.generated_evidence.write_text("topic-generated\n")
        git(self.root, "add", str(self.generated_evidence))
        git(self.root, "commit", "-m", "topic derived report")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        self.generated_evidence.write_text("main-generated\n")
        target = syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0]
        recipe = f"\t@printf 'derived:' > {target}\n\t@cat feature.txt >> {target}\n"
        if rogue:
            recipe += "\t@printf unexpected > stray.tmp\n"
        if failed:
            recipe += "\t@false\n"
        (self.root / 'Makefile').write_text(
            'refresh.generated_evidence:\n' + recipe +
            'ci.generated_evidence.preflight:\n' + ('\t@false\n' if check_failed else
            '\t@test "$$(cat ' + target + ')" = derived:feature\n'))
        git(self.root, "add", "Makefile", target)
        git(self.root, "commit", "-m", "main producer and report")
        self.new_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "feature/local-sync")

    def prepare_conflict_free_replay_drift(self, path=None):
        relative = path or syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0]
        target = self.root / relative
        original = target.read_text()
        # Topic changes and restores a file: no net responsibility diff there.
        target.write_text('main\n')
        git(self.root, 'add', relative)
        git(self.root, 'commit', '-m', 'intermediate derived value')
        target.write_text(original)
        git(self.root, 'add', relative)
        git(self.root, 'commit', '-m', 'restore prior derived value')
        self.head = git(self.root, 'rev-parse', 'HEAD').stdout.strip()
        git(self.root, 'switch', 'main')
        target.write_text('main\n')
        report = syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0]
        (self.root / 'Makefile').write_text(
            f'refresh.generated_evidence:\n\t@cat main.txt > {report}\n'
            f'ci.generated_evidence.preflight:\n\t@cmp main.txt {report}\n')
        git(self.root, 'add', relative, 'Makefile')
        git(self.root, 'commit', '-m', 'main already contains intermediate value')
        self.new_main = git(self.root, 'rev-parse', 'HEAD').stdout.strip()
        git(self.root, 'push', 'origin', 'HEAD:main')
        git(self.root, 'switch', 'feature/local-sync')
        return relative

    def test_net_unchanged_report_replay_drift_is_rebuilt_without_conflict(self):
        report = self.prepare_conflict_free_replay_drift()
        plan = self.plan(regenerate_evidence=True)
        self.assertNotIn(report, plan.paths)
        regenerate = syncer.regenerate_reports

        def observe_then_regenerate(current):
            self.assertIn(report, syncer.commit_paths(self.root, self.new_main,
                                                     git(self.root, 'rev-parse', 'HEAD').stdout.strip()))
            self.assertEqual('base-generated\n', self.generated_evidence.read_text())
            return regenerate(current)

        with mock.patch.object(syncer, 'regenerate_reports', side_effect=observe_then_regenerate) as runner:
            result = syncer.sync(plan)
        runner.assert_called_once()
        self.assertEqual((), result.generated_evidence_conflicts)
        self.assertEqual((report,), result.generated_evidence_replay_paths)
        self.assertEqual('main\n', self.generated_evidence.read_text())
        self.assertEqual(('feature.txt',), syncer.commit_paths(self.root, self.new_main, result.head))
        self.assertEqual(result.head, result.generated_commit)
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_same_conflict_free_drift_in_unknown_path_is_not_exempted(self):
        relative = self.prepare_conflict_free_replay_drift('base.txt')
        plan = self.plan(regenerate_evidence=True)
        self.assertNotIn(relative, plan.paths)
        with mock.patch.object(syncer, 'regenerate_reports') as runner:
            with self.assertRaisesRegex(syncer.SyncError, 'responsibility path set changed'):
                syncer.sync(plan)
        runner.assert_not_called()
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertEqual('base\n', (self.root / relative).read_text())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_conflict_free_metadata_replay_drift_keeps_responsibility_checks(self):
        relative = syncer.ACTIVE_RUNS_INDEX_PATH
        original = self.active_runs.read_text()
        self.prepare_conflict_free_replay_drift(relative)
        plan = self.plan(regenerate_evidence=True)
        self.assertNotIn(relative, plan.paths)
        with mock.patch.object(syncer, 'regenerate_reports') as runner:
            with self.assertRaisesRegex(syncer.SyncError, r'responsibility path set changed.*active-runs'):
                syncer.sync(plan)
        runner.assert_not_called()
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertEqual(original, self.active_runs.read_text())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_report_replay_drift_without_explicit_regeneration_stays_denied(self):
        self.prepare_conflict_free_replay_drift()
        with self.assertRaisesRegex(syncer.SyncError, 'responsibility path set changed'):
            syncer.sync(self.plan())
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())

    def test_small_branch_rebuilds_from_combined_inputs_without_old_quick(self):
        self.prepare_generated_conflict()
        hook = self.root / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\nprintf invoked > .git/generator-hook-ran\n')
        hook.chmod(0o755)
        plan = self.plan(regenerate_evidence=True)
        self.assertEqual(2, plan.commit_count)
        with mock.patch.dict(os.environ, {'MAKEFLAGS': 'n', 'MAKEFILES': '/no/injected/makefile'}):
            result = syncer.sync(plan)
        self.assertEqual('derived:feature\n', self.generated_evidence.read_text())
        self.assertEqual(result.head, result.generated_commit)
        self.assertTrue((self.root / '.git/generator-hook-ran').exists())
        self.assertEqual('feature\n', (self.root / 'feature.txt').read_text())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())
        self.assertTrue(plan.recovery_bundle.with_suffix('.generation.log').exists())

    def test_generation_failure_or_unexpected_write_restores_every_owned_change(self):
        self.prepare_generated_conflict(failed=True)
        (self.root / '.git/info/exclude').write_text('/.runtime/\n')
        ignored = self.root / '.runtime/preexisting-evidence'
        ignored.parent.mkdir()
        ignored.write_text('retain')
        plan = self.plan(regenerate_evidence=True)
        with self.assertRaisesRegex(syncer.SyncError, 'original HEAD restored'):
            syncer.sync(plan)
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertEqual('topic-generated\n', self.generated_evidence.read_text())
        self.assertFalse((self.root / 'stray.tmp').exists())
        self.assertFalse((self.root / 'Makefile').exists())
        self.assertEqual('retain', ignored.read_text())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_successful_generator_cannot_write_unregistered_files(self):
        self.prepare_generated_conflict(rogue=True)
        with self.assertRaisesRegex(syncer.SyncError, 'non-generated paths: stray.tmp'):
            syncer.sync(self.plan(regenerate_evidence=True))
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertFalse((self.root / 'stray.tmp').exists())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_commit_hook_failure_is_not_bypassed_and_restores_generated_state(self):
        self.prepare_generated_conflict()
        hook = self.root / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\nprintf unexpected > hook-new.tmp\ngit add hook-new.tmp\nexit 1\n')
        hook.chmod(0o755)
        with self.assertRaisesRegex(syncer.SyncError, 'original HEAD restored'):
            syncer.sync(self.plan(regenerate_evidence=True))
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertFalse((self.root / 'hook-new.tmp').exists())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_preflight_failure_restores_candidate_after_successful_generation(self):
        self.prepare_generated_conflict(check_failed=True)
        with self.assertRaisesRegex(syncer.SyncError, 'ci.generated_evidence.preflight'):
            syncer.sync(self.plan(regenerate_evidence=True))
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        self.assertEqual('topic-generated\n', self.generated_evidence.read_text())
        self.assertEqual('', git(self.root, 'status', '--porcelain').stdout.strip())

    def test_rebuild_requires_its_own_explicit_confirmation(self):
        with mock.patch.object(sys, 'argv', ['sync', '--expected-root', str(self.root),
                '--governance-root', str(self.root), '--expected-branch', 'feature/local-sync',
                '--expected-head', self.head, '--expected-old-base', self.old_base,
                '--expected-main', self.new_main, '--regenerate-evidence',
                '--confirm', syncer.CONFIRMATION]), mock.patch.object(syncer, 'validate') as validate:
            self.assertEqual(2, syncer.main())
        validate.assert_not_called()

    def test_candidate_cannot_replace_the_original_generator_recipe(self):
        self.prepare_generated_conflict()
        (self.root / 'Makefile').write_text('refresh.generated_evidence:\n\t@touch forbidden\n')
        git(self.root, 'add', 'Makefile')
        git(self.root, 'commit', '-m', 'replace generator')
        self.head = git(self.root, 'rev-parse', 'HEAD').stdout.strip()
        # An add/add recipe conflict is already denied before any generator runs.
        with self.assertRaisesRegex(syncer.SyncError, 'Makefile'):
            syncer.sync(self.plan(regenerate_evidence=True))
        self.assertFalse((self.root / 'forbidden').exists())
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())

    def test_generated_outputs_exclude_maintained_governance_authority(self):
        for path in ('scripts/audit/verification_lane_dispositions.json',
                     'scripts/audit/verification_lane_baseline.json',
                     'scripts/verify/test_coverage_registry.yaml',
                     'docs/planning/custom-frontend-integration/G1_BASELINE_EVIDENCE.json'):
            self.assertNotIn(path, syncer.GENERATED_EVIDENCE_CONFLICT_PATHS)
        makefile = (Path(__file__).resolve().parents[2] / 'make/codex.mk').read_text()
        for target in ('workspace.branch.sync-main:', 'workspace.branch.sync-main.extended:'):
            block = makefile.split(target, 1)[1].split('\n\n', 1)[0]
            self.assertIn('$(filter 1,$(REGENERATE_GENERATED_EVIDENCE)),--regenerate-evidence', block)

    def test_governance_authority_conflict_remains_denied_with_rebuild(self):
        path = 'scripts/audit/verification_lane_dispositions.json'
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('topic authority\n')
        git(self.root, 'add', path)
        git(self.root, 'commit', '-m', 'topic authority')
        self.head = git(self.root, 'rev-parse', 'HEAD').stdout.strip()
        git(self.root, 'switch', 'main')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('main authority\n')
        git(self.root, 'add', path)
        git(self.root, 'commit', '-m', 'main authority')
        self.new_main = git(self.root, 'rev-parse', 'HEAD').stdout.strip()
        git(self.root, 'push', 'origin', 'HEAD:main')
        git(self.root, 'switch', 'feature/local-sync')
        plan = self.plan(regenerate_evidence=True)
        with self.assertRaisesRegex(syncer.SyncError, path):
            syncer.sync(plan)
        self.assertEqual('topic authority\n', target.read_text())
        self.assertEqual(self.head, git(self.root, 'rev-parse', 'HEAD').stdout.strip())
        diagnostic = json.loads(plan.recovery_bundle.with_suffix('.conflict.json').read_text())
        self.assertEqual([path], diagnostic['conflicts'])
        self.assertIn('CONFLICT', diagnostic['git_output'])

    def test_generated_conflict_cannot_follow_report_symlink(self):
        plan = self.plan()
        outside = self.root.parent / 'outside.txt'
        outside.write_text('retain outside')
        self.generated_evidence.unlink()
        self.generated_evidence.symlink_to(outside)
        with self.assertRaisesRegex(syncer.SyncError, 'symlink'):
            syncer.resolve_generated_evidence_conflicts(
                plan, (syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0],))
        self.assertEqual('retain outside', outside.read_text())

    def test_generated_rebuild_cannot_traverse_parent_symlink(self):
        outside = self.root.parent / 'outside-dir'
        outside.mkdir()
        target = self.root / 'linked-reports'
        target.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(syncer.SyncError, 'symlink'):
            syncer.generated_output_path(self.root, 'linked-reports/report.json')
        self.assertEqual([], list(outside.iterdir()))

    def test_success_guidance_keeps_ordinary_validation_incremental(self):
        for extended in (False, True):
            plan = replace(self.plan(), extended_history=extended, regenerate_evidence=True)
            args = ['sync', '--expected-root', str(self.root), '--governance-root', str(self.root),
                    '--expected-branch', plan.branch, '--expected-head', self.head,
                    '--expected-old-base', self.old_base, '--expected-main', self.new_main,
                    '--regenerate-evidence', '--confirm',
                    syncer.EXTENDED_CONFIRMATION if extended else syncer.GENERATED_CONFIRMATION]
            if extended:
                args += ['--allow-extended-history', '--expected-commit-count', '1']
            output = io.StringIO()
            with self.subTest(extended=extended), mock.patch.object(sys, 'argv', args), \
                    mock.patch.object(syncer, 'validate', return_value=plan), \
                    mock.patch.object(syncer, 'sync', return_value=syncer.SyncResult(self.head)), \
                    redirect_stdout(output):
                self.assertEqual(0, syncer.main())
            self.assertIn('candidate_evidence=false', output.getvalue())
            self.assertNotIn('Quick', output.getvalue())
            if extended:
                self.assertIn('exact-new-head-affected-validation', output.getvalue())
            else:
                self.assertIn('current-head-risk-selected-validation', output.getvalue())

    def test_clean_unpublished_branch_syncs_and_preserves_patch(self) -> None:
        plan = self.plan()
        result = syncer.sync(plan)
        self.assertNotEqual(result.head, self.head)
        self.assertEqual(git(self.root, "merge-base", "HEAD", "origin/main").stdout.strip(), self.new_main)
        self.assertTrue(plan.recovery_bundle.is_file())
        self.assertEqual(git(self.root, "bundle", "verify", str(plan.recovery_bundle)).returncode, 0)
        self.assertEqual(git(self.root, "diff", "--name-only", f"{self.new_main}..{result.head}").stdout.splitlines(), ["feature.txt"])
        self.assertEqual(len(git(self.root, "rev-list", f"{self.new_main}..{result.head}").stdout.splitlines()), 1)
        self.assertEqual(result.generated_evidence_conflicts, ())

    def test_active_runs_index_is_three_way_merged(self) -> None:
        index = {"schema_version": 1, "branches": {"feature/local-sync": "run.json"}}
        self.active_runs.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
        git(self.root, "add", syncer.ACTIVE_RUNS_INDEX_PATH)
        git(self.root, "commit", "-m", "feature run index")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        main_index = {"schema_version": 1, "branches": {"maintenance/example": "other.json"}}
        self.active_runs.write_text(json.dumps(main_index, indent=2) + "\n", encoding="utf-8")
        git(self.root, "add", syncer.ACTIVE_RUNS_INDEX_PATH)
        git(self.root, "commit", "-m", "main run index")
        self.new_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        git(self.root, "switch", "feature/local-sync")
        result = syncer.sync(self.plan())
        merged = json.loads(self.active_runs.read_text(encoding="utf-8"))
        self.assertEqual(
            merged["branches"],
            {
                "feature/local-sync": "run.json",
                "maintenance/example": "other.json",
            },
        )
        self.assertEqual(result.metadata_conflicts, (syncer.ACTIVE_RUNS_INDEX_PATH,))
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_nonconflicting_active_runs_main_addition_is_a_verified_union(self) -> None:
        base_index = {
            "schema_version": 1,
            "branches": {
                key: f"{key}.json"
                for key in ("a", "c", "d", "e", "f", "g", "h", "i", "j", "z")
            },
        }
        self.active_runs.write_text(json.dumps(base_index, indent=2) + "\n", encoding="utf-8")
        git(self.root, "add", syncer.ACTIVE_RUNS_INDEX_PATH)
        git(self.root, "commit", "-m", "baseline run index")
        git(self.root, "branch", "-f", "main", "HEAD")
        git(self.root, "push", "--force", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        self.old_base = git(self.root, "rev-parse", "HEAD").stdout.strip()

        topic_index = {
            "schema_version": 1,
            "branches": {
                **base_index["branches"],
                "m": "topic.json",
            },
        }
        self.active_runs.write_text(json.dumps(topic_index, indent=2) + "\n", encoding="utf-8")
        git(self.root, "add", syncer.ACTIVE_RUNS_INDEX_PATH)
        git(self.root, "commit", "-m", "topic run index")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()

        git(self.root, "switch", "main")
        main_index = {
            "schema_version": 1,
            "branches": {
                **base_index["branches"],
                "b": "maintenance.json",
            },
        }
        self.active_runs.write_text(json.dumps(main_index, indent=2) + "\n", encoding="utf-8")
        git(self.root, "add", syncer.ACTIVE_RUNS_INDEX_PATH)
        git(self.root, "commit", "-m", "main run index")
        self.new_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        git(self.root, "switch", "feature/local-sync")

        result = syncer.sync(self.plan())
        merged = json.loads(self.active_runs.read_text(encoding="utf-8"))
        self.assertEqual(merged["branches"]["b"], "maintenance.json")
        self.assertEqual(merged["branches"]["m"], "topic.json")
        self.assertEqual(result.metadata_conflicts, (syncer.ACTIVE_RUNS_INDEX_PATH,))
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_extended_sync_preserves_reviewed_semantic_union_path(self) -> None:
        path = syncer.SEMANTIC_UNION_CONFLICT_PATH
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        base_text = "const approval = 'base';\n"
        upstream_text = "\n".join([
            "const approvedForm = 'approved';",
            "const approvedAmountField = 'amount';",
            "const cross_page_readout = 'cross-page';",
            "const approvedDetailBody = 'detail';",
            "",
        ])
        union_text = "\n".join([
            "const approvedForm = 'approved';",
            "const approvedAmountField = 'amount';",
            "const cross_page_readout = 'cross-page';",
            "const approvedDetailBody = 'detail';",
            "const rejectSafetyDialog = 'safety';",
            "const action_approval_reject = 'reject';",
            "check(action_params?.reason === 'reason');",
            "",
        ])

        git(self.root, "switch", "main")
        target.write_text(base_text, encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "add semantic union subject")
        semantic_base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "-c", "feature/semantic-union", semantic_base)
        target.write_text(union_text, encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "prepare reviewed semantic union")
        semantic_head = git(self.root, "rev-parse", "HEAD").stdout.strip()

        git(self.root, "switch", "main")
        target.write_text(upstream_text, encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "advance upstream readback assertions")
        semantic_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "feature/semantic-union")

        plan = syncer.SyncPlan(
            root=self.root,
            branch="feature/semantic-union",
            head=semantic_head,
            old_base=semantic_base,
            new_main=semantic_main,
            commit_count=1,
            paths=syncer.commit_paths(self.root, semantic_base, semantic_head),
            recovery_bundle=self.temp_path("semantic-recovery.bundle"),
            extended_history=True,
        )
        result = syncer.sync(plan)

        self.assertEqual(result.semantic_conflicts, (path,))
        self.assertEqual(target.read_text(encoding="utf-8"), union_text)
        self.assertEqual(
            git(self.root, "diff", "--name-only", f"{semantic_main}..{result.head}")
            .stdout.splitlines(),
            [path],
        )
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")
        without_detail = union_text.replace(
            "const approvedDetailBody = 'detail';\n",
            "",
        )
        with self.assertRaisesRegex(
            syncer.SyncError, "does not preserve main delta"
        ):
            syncer.verify_semantic_union_preserves_main(
                plan, path, without_detail
            )
        retained_deletion = union_text + base_text
        with self.assertRaisesRegex(syncer.SyncError, "retained-main-deletion"):
            syncer.verify_semantic_union_preserves_main(
                plan, path, retained_deletion
            )

    def test_semantic_union_markers_fail_closed(self) -> None:
        path = syncer.SEMANTIC_UNION_CONFLICT_PATH
        with self.assertRaisesRegex(syncer.SyncError, "missing upstream"):
            syncer.verify_semantic_union_text(
                path,
                "const rejectSafetyDialog = 1;\n"
                "const action_approval_reject = 2;\n"
                "check(action_params?.reason);\n",
            )
        with self.assertRaisesRegex(syncer.SyncError, "conflict markers"):
            syncer.verify_semantic_union_text(path, "<<<<<<< HEAD\n>>>>>>> topic\n")

    def test_native_route_semantic_union_markers_fail_closed(self) -> None:
        path = (
            "scripts/verify/test_construction_core_extension_policy_maps_split_guard.py"
        )
        self.assertIn(path, syncer.SEMANTIC_UNION_CONFLICT_PATHS)
        with self.assertRaisesRegex(syncer.SyncError, "business-config-admin"):
            syncer.verify_semantic_union_text(
                path,
                "test_hardcoded_runtime_route_is_rejected\n"
                "derive the scene route\n",
            )
        guard_path = (
            "scripts/verify/construction_core_extension_policy_maps_split_guard.py"
        )
        self.assertIn(guard_path, syncer.SEMANTIC_UNION_CONFLICT_PATHS)
        with self.assertRaisesRegex(syncer.SyncError, "business-config-admin"):
            syncer.verify_semantic_union_text(
                guard_path,
                '"business_full",\n            "executive",\n'
                '"operation_user",\n',
            )

    def test_extended_sync_unions_exact_personal_data_exemptions(self) -> None:
        path = syncer.PERSONAL_DATA_FALSE_POSITIVES_PATH
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        base_entry = {
            "rule_id": "PD003",
            "path": "tests/base.py",
            "blob_id": "1" * 40,
            "classification": "BANK_ACCOUNT_PATTERN",
            "reason": "base",
        }
        topic_entry = {
            "rule_id": "PD003",
            "path": "tests/topic.py",
            "blob_id": "2" * 40,
            "classification": "BANK_ACCOUNT_PATTERN",
            "reason": "topic",
        }
        main_entry = {
            "rule_id": "PD003",
            "path": "tests/main.py",
            "blob_id": "3" * 40,
            "classification": "BANK_ACCOUNT_PATTERN",
            "reason": "main",
        }
        duplicate_reason = {**main_entry, "reason": "topic duplicate wording"}

        def registry(entries):
            return json.dumps(
                {"schema_version": 1, "entries": entries},
                indent=2,
            ) + "\n"

        git(self.root, "switch", "main")
        target.write_text(registry([base_entry]), encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "add personal data registry")
        registry_base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "-c", "feature/personal-data-union", registry_base)
        target.write_text(
            registry([base_entry, duplicate_reason, topic_entry]),
            encoding="utf-8",
        )
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "register topic exemption")
        registry_head = git(self.root, "rev-parse", "HEAD").stdout.strip()

        git(self.root, "switch", "main")
        target.write_text(registry([base_entry, main_entry]), encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "register main exemption")
        registry_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "feature/personal-data-union")

        plan = syncer.SyncPlan(
            root=self.root,
            branch="feature/personal-data-union",
            head=registry_head,
            old_base=registry_base,
            new_main=registry_main,
            commit_count=1,
            paths=(path,),
            recovery_bundle=self.temp_path("personal-data-recovery.bundle"),
            extended_history=True,
        )
        result = syncer.sync(plan)

        merged = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(result.metadata_conflicts, (path,))
        self.assertEqual(
            [entry["blob_id"] for entry in merged["entries"]],
            ["1" * 40, "3" * 40, "2" * 40],
        )
        self.assertEqual(
            next(
                entry["reason"]
                for entry in merged["entries"]
                if entry["blob_id"] == "3" * 40
            ),
            "main",
        )
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_additive_merge_equivalence_requires_identical_added_lines(self) -> None:
        path = syncer.ADDITIVE_MERGE_EQUIVALENCE_PATHS[0]
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        git(self.root, "switch", "main")
        target.write_text("base\n", encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "add additive subject")
        additive_base = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "-c", "feature/additive-topic", additive_base)
        target.write_text("base\nlocal-one\nlocal-two\n", encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "add local rules")
        additive_head = git(self.root, "rev-parse", "HEAD").stdout.strip()

        git(self.root, "switch", "main")
        target.write_text("base\nmain-one\n", encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "add main rule")
        additive_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "-c", "feature/additive-merged", additive_main)
        target.write_text("base\nmain-one\nlocal-one\nlocal-two\n", encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "merged additive rules")
        additive_merged = git(self.root, "rev-parse", "HEAD").stdout.strip()

        self.assertTrue(
            syncer.additive_merge_equivalent(
                self.root,
                additive_base,
                additive_head,
                additive_main,
                additive_merged,
                path,
            )
        )
        target.write_text("base\nmain-one\nlocal-one\nchanged-local-two\n", encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-m", "change local rule")
        changed_merged = git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.assertFalse(
            syncer.additive_merge_equivalent(
                self.root,
                additive_base,
                additive_head,
                additive_main,
                changed_merged,
                path,
            )
        )

    def test_main_equivalent_path_becomes_empty_without_losing_responsibility(self) -> None:
        (self.root / "equivalent.txt").write_text("same\n", encoding="utf-8")
        git(self.root, "add", "equivalent.txt")
        git(self.root, "commit", "-m", "feature equivalent change")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        (self.root / "equivalent.txt").write_text("same\n", encoding="utf-8")
        git(self.root, "add", "equivalent.txt")
        git(self.root, "commit", "-m", "main equivalent change")
        self.new_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        git(self.root, "switch", "feature/local-sync")
        result = syncer.sync(self.plan())
        self.assertEqual(result.main_equivalent_paths, ("equivalent.txt",))
        self.assertNotIn(
            "equivalent.txt",
            git(self.root, "diff", "--name-only", f"{self.new_main}..{result.head}").stdout.splitlines(),
        )
        self.assertTrue((self.root / "feature.txt").is_file())

    def squash_dependency(self) -> dict:
        dependency = self.head
        (self.root / "topic.txt").write_text("topic\n", encoding="utf-8")
        git(self.root, "add", "topic.txt")
        git(self.root, "commit", "-m", "topic after dependency")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        git(self.root, "reset", "--hard", self.old_base)
        git(self.root, "merge", "--squash", dependency)
        git(self.root, "commit", "-m", "squash dependency")
        git(self.root, "push", "--force", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        self.new_main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        return dict(dependency_pr=123, dependency_head=dependency,
                    dependency_merge=self.new_main, dependency_reader=lambda _: dict(
                        number=123, state="MERGED", baseRefName="main", headRefOid=dependency,
                        mergeCommit={"oid": self.new_main}))

    def test_squash_dependency_replays_only_topic_and_preserves_tree(self) -> None:
        args = self.squash_dependency()
        plan = self.plan(**args)
        self.assertEqual(plan.commit_count, 1)
        self.assertEqual(plan.paths, ("topic.txt",))
        result = syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", f"{result.head}^{{tree}}").stdout,
                         git(self.root, "rev-parse", f"{self.head}^{{tree}}").stdout)
        self.assertEqual(len(git(self.root, "rev-list", f"{self.new_main}..HEAD").stdout.splitlines()), 1)
        self.assertEqual(git(self.root, "bundle", "verify", str(plan.recovery_bundle)).returncode, 0)

    def covered_prefix(self) -> dict:
        covered_prefix = self.head
        (self.root / "prefix.txt").write_text("prefix\n", encoding="utf-8")
        git(self.root, "add", "prefix.txt")
        git(self.root, "commit", "-m", "prefix second commit")
        covered_prefix = git(self.root, "rev-parse", "HEAD").stdout.strip()
        (self.root / "tail.txt").write_text("tail\n", encoding="utf-8")
        git(self.root, "add", "tail.txt")
        git(self.root, "commit", "-m", "unintegrated tail")
        self.head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        git(self.root, "merge", "--squash", covered_prefix)
        git(self.root, "commit", "-m", "squash integrated prefix")
        integrated = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        self.new_main = integrated
        git(self.root, "switch", "feature/local-sync")
        return {
            "covered_prefix": covered_prefix,
            "covered_merge": integrated,
            "allow_extended_history": True,
            "expected_commit_count": 1,
        }

    def test_covered_squash_prefix_replays_only_unintegrated_tail(self) -> None:
        args = self.covered_prefix()
        plan = self.plan(**args)
        self.assertEqual(plan.replay_base, args["covered_prefix"])
        self.assertEqual(plan.commit_count, 1)
        self.assertEqual(plan.paths, ("tail.txt",))
        result = syncer.sync(plan)
        self.assertEqual(
            git(self.root, "diff", "--name-only", f"{self.new_main}..{result.head}").stdout.splitlines(),
            ["tail.txt"],
        )
        self.assertEqual(git(self.root, "merge-base", "HEAD", "origin/main").stdout.strip(), self.new_main)
        self.assertEqual(git(self.root, "bundle", "verify", str(plan.recovery_bundle)).returncode, 0)

    def test_covered_squash_prefix_requires_pair_extended_and_file_coverage(self) -> None:
        args = self.covered_prefix()
        with self.assertRaisesRegex(syncer.SyncError, "supplied together"):
            self.plan(covered_prefix=args["covered_prefix"])
        with self.assertRaisesRegex(syncer.SyncError, "extended frozen sync"):
            self.plan(
                covered_prefix=args["covered_prefix"],
                covered_merge=args["covered_merge"],
            )
        with self.assertRaisesRegex(syncer.SyncError, "single-parent"):
            self.plan(**{**args, "covered_merge": self.old_base})
        git(self.root, "switch", "main")
        git(self.root, "reset", "--hard", self.old_base)
        (self.root / "unrelated.txt").write_text("unrelated\n", encoding="utf-8")
        git(self.root, "add", "unrelated.txt")
        git(self.root, "commit", "-m", "unrelated merge")
        unrelated = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "--force", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        git(self.root, "switch", "feature/local-sync")
        with self.assertRaisesRegex(syncer.SyncError, "every prefix path"):
            self.plan(
                **{
                    **args,
                    "expected_main": unrelated,
                    "covered_merge": unrelated,
                }
            )

    def test_squash_dependency_rejects_incomplete_and_incorrect_pr_identity(self) -> None:
        args = self.squash_dependency()
        with self.assertRaisesRegex(syncer.SyncError, "supplied together"):
            self.plan(dependency_pr=123)
        record = args["dependency_reader"](123)
        for key, value in (("number", 124), ("state", "OPEN"), ("baseRefName", "release"),
                           ("headRefOid", self.head), ("mergeCommit", None),
                           ("mergeCommit", {"oid": self.old_base})):
            with self.subTest(key=key, value=value):
                changed = {**record, key: value}
                with self.assertRaisesRegex(syncer.SyncError, "identity mismatch"):
                    self.plan(**{**args, "dependency_reader": lambda _: changed})

    def test_squash_dependency_rejects_tree_mismatch_and_nonancestor(self) -> None:
        args = self.squash_dependency()
        record = args["dependency_reader"](123)
        with self.assertRaisesRegex(syncer.SyncError, "single-parent"):
            self.plan(**{**args, "dependency_merge": self.old_base,
                         "dependency_reader": lambda _: {**record, "mergeCommit": {"oid": self.old_base}}})
        git(self.root, "switch", "main")
        (self.root / "unexpected.txt").write_text("different tree\n", encoding="utf-8")
        git(self.root, "add", "unexpected.txt")
        git(self.root, "commit", "-m", "different squash tree")
        git(self.root, "push", "origin", "HEAD:main")
        different = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        with self.assertRaisesRegex(syncer.SyncError, "trees differ"):
            self.plan(**{**args, "expected_main": different, "dependency_merge": different,
                         "dependency_reader": lambda _: {**record, "mergeCommit": {"oid": different}}})
        with self.assertRaisesRegex(syncer.SyncError, "ancestry mismatch"):
            self.plan(**{**args, "expected_main": different, "dependency_head": self.new_main,
                         "dependency_reader": lambda _: {**record, "headRefOid": self.new_main}})

    def test_squash_dependency_does_not_bypass_publication_guards(self) -> None:
        args = self.squash_dependency()
        with self.assertRaisesRegex(syncer.SyncError, "open PR"):
            self.plan(**args, pr_checker=lambda _: True)
        git(self.root, "push", "origin", "HEAD:feature/local-sync")
        with self.assertRaisesRegex(syncer.SyncError, "published"):
            self.plan(**args)

    def test_squash_dependency_patch_drift_restores_original_head(self) -> None:
        args = self.squash_dependency()
        plan = self.plan(**args)
        with mock.patch.object(syncer, "path_patch_id", side_effect=["before", "after"]):
            with self.assertRaisesRegex(syncer.SyncError, "patch identity changed.*restored"):
                syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), self.head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_dependency_lookup_fails_closed_and_pins_repository(self) -> None:
        for code, output in ((1, "unavailable"), (0, "not json"), (0, "[]")):
            with self.subTest(code=code, output=output):
                with mock.patch.object(syncer.subprocess, "run", return_value=
                                       subprocess.CompletedProcess([], code, output, "")) as call:
                    with self.assertRaises(syncer.SyncError):
                        syncer.merged_dependency(123)
                    self.assertIn("lidefend/sce-backend-odoo", call.call_args.args[0])

    def test_squash_dependency_conflict_restores_candidate(self) -> None:
        args = self.squash_dependency()
        git(self.root, "switch", "main")
        (self.root / "topic.txt").write_text("conflicting main addition\n", encoding="utf-8")
        git(self.root, "add", "topic.txt")
        git(self.root, "commit", "-m", "main after squash")
        main = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "switch", "feature/local-sync")
        plan = self.plan(**args, expected_main=main)
        with self.assertRaisesRegex(syncer.SyncError, "conflict.*restored"):
            syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), self.head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_main_and_dirty_worktrees_are_denied(self) -> None:
        git(self.root, "switch", "main")
        with self.assertRaisesRegex(syncer.SyncError, "write-eligible"):
            self.plan(expected_branch="main", expected_head=self.new_main)
        git(self.root, "switch", "feature/local-sync")
        (self.root / "dirty").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(syncer.SyncError, "clean"):
            self.plan()
        (self.root / "dirty").unlink()

    def test_head_old_base_and_main_identity_are_denied(self) -> None:
        with self.assertRaisesRegex(syncer.SyncError, "EXPECTED_HEAD"):
            self.plan(expected_head="f" * 40)
        with self.assertRaisesRegex(syncer.SyncError, "EXPECTED_OLD_BASE"):
            self.plan(expected_old_base="f" * 40)
        with self.assertRaisesRegex(syncer.SyncError, "EXPECTED_MAIN"):
            self.plan(expected_main="f" * 40)
        with self.assertRaisesRegex(syncer.SyncError, "origin/main does not match"):
            self.plan(expected_main=self.old_base)

    def test_remote_publication_is_denied(self) -> None:
        git(self.root, "push", "origin", "HEAD:feature/local-sync")
        with self.assertRaisesRegex(syncer.SyncError, "published"):
            self.plan()

    def test_open_pr_merge_commit_path_and_writer_are_denied(self) -> None:
        with self.assertRaisesRegex(syncer.SyncError, "open PR"):
            self.plan(pr_checker=lambda _: True)
        common = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip())
        (common / "index.lock").write_text("writer", encoding="utf-8")
        with self.assertRaisesRegex(syncer.SyncError, "writer"):
            self.plan()
        (common / "index.lock").unlink()
        git(self.root, "switch", "-c", "feature/other", self.old_base)
        (self.root / "other.txt").write_text("other\n", encoding="utf-8")
        git(self.root, "add", "other.txt")
        git(self.root, "commit", "-m", "other")
        git(self.root, "switch", "feature/local-sync")
        git(self.root, "commit", "--allow-empty", "-m", "second")
        git(self.root, "merge", "--no-ff", "feature/other", "-m", "merge")
        merge_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        with self.assertRaisesRegex(syncer.SyncError, "merge commits"):
            self.plan(expected_head=merge_head)

    def temp_path(self, name: str) -> Path:
        return Path(self.temp.name) / name

    def test_conflict_aborts_restores_head_and_environment_is_sanitized(self) -> None:
        git(self.root, "reset", "--hard", self.head)
        (self.root / "base.txt").write_text("feature-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "conflict feature")
        conflict_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        (self.root / "base.txt").write_text("main-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "conflict main")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        conflict_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        plan = self.plan(expected_head=conflict_head, expected_main=conflict_main)
        with self.assertRaisesRegex(syncer.SyncError, "aborted"):
            syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), conflict_head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")
        original = os.environ.get("GIT_DIR")
        try:
            os.environ["GIT_DIR"] = "/tmp/injected"
            self.assertNotIn("GIT_DIR", syncer.sanitized_environment())
        finally:
            if original is None:
                os.environ.pop("GIT_DIR", None)
            else:
                os.environ["GIT_DIR"] = original

    def test_append_only_delivery_log_conflict_is_merged_deterministically(self) -> None:
        self.delivery_log.write_text("base-log\nfeature-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append feature delivery log")
        feature_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        self.delivery_log.write_text("base-log\nmain-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append main delivery log")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        conflict_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        plan = self.plan(expected_head=feature_head, expected_main=conflict_main)
        syncer.sync(plan)
        self.assertEqual(
            self.delivery_log.read_text(encoding="utf-8"),
            "base-log\nmain-entry\nfeature-entry\n",
        )

    def test_append_only_log_is_valid_without_other_responsibility_paths(self) -> None:
        git(self.root, "switch", "main")
        git(self.root, "switch", "-c", "feature/log-only", self.old_base)
        self.delivery_log.write_text("base-log\nfeature-only-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append feature-only delivery log")
        log_only_head = git(self.root, "rev-parse", "HEAD").stdout.strip()

        git(self.root, "switch", "main")
        self.delivery_log.write_text("base-log\nmain-only-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append main-only delivery log")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        log_only_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/log-only")

        plan = self.plan(
            expected_branch="feature/log-only",
            expected_head=log_only_head,
            expected_main=log_only_main,
        )
        result = syncer.sync(plan)
        self.assertNotEqual(result.head, log_only_head)
        self.assertEqual(
            self.delivery_log.read_text(encoding="utf-8"),
            "base-log\nmain-only-entry\nfeature-only-entry\n",
        )

    def test_extended_sync_requires_exact_commit_count_and_regenerable_conflicts(self) -> None:
        self.generated_evidence.write_text("feature-generated\n", encoding="utf-8")
        (self.root / "generated-side.txt").write_text("feature-side\n", encoding="utf-8")
        git(
            self.root,
            "add",
            syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0],
            "generated-side.txt",
        )
        git(self.root, "commit", "-m", "feature generated evidence")
        for index in range(syncer.MAX_RESPONSIBILITY_COMMITS - 1):
            git(self.root, "commit", "--allow-empty", "-m", f"feature checkpoint {index}")
        extended_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        commit_count = len(
            git(self.root, "rev-list", f"{self.old_base}..{extended_head}").stdout.splitlines()
        )
        self.assertGreater(commit_count, syncer.MAX_RESPONSIBILITY_COMMITS)

        git(self.root, "switch", "main")
        self.generated_evidence.write_text("main-generated\n", encoding="utf-8")
        git(self.root, "add", syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0])
        git(self.root, "commit", "-m", "main generated evidence")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        extended_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")

        with self.assertRaisesRegex(syncer.SyncError, "within 1"):
            self.plan(expected_head=extended_head, expected_main=extended_main)
        with self.assertRaisesRegex(syncer.SyncError, "exact matching"):
            self.plan(
                expected_head=extended_head,
                expected_main=extended_main,
                allow_extended_history=True,
                expected_commit_count=commit_count - 1,
            )
        plan = self.plan(
            expected_head=extended_head,
            expected_main=extended_main,
            allow_extended_history=True,
            expected_commit_count=commit_count,
        )
        result = syncer.sync(plan)
        self.assertEqual(
            result.generated_evidence_conflicts,
            (syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0],),
        )
        self.assertEqual(self.generated_evidence.read_text(encoding="utf-8"), "main-generated\n")
        self.assertEqual((self.root / "generated-side.txt").read_text(encoding="utf-8"), "feature-side\n")

    def test_extended_sync_allows_generated_only_commit_to_become_empty(self) -> None:
        self.generated_evidence.write_text("feature-generated-only\n", encoding="utf-8")
        git(self.root, "add", syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0])
        git(self.root, "commit", "-m", "refresh generated evidence")
        for index in range(syncer.MAX_RESPONSIBILITY_COMMITS - 1):
            git(self.root, "commit", "--allow-empty", "-m", f"feature checkpoint {index}")
        extended_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        commit_count = len(
            git(self.root, "rev-list", f"{self.old_base}..{extended_head}").stdout.splitlines()
        )

        git(self.root, "switch", "main")
        self.generated_evidence.write_text("main-generated-authority\n", encoding="utf-8")
        git(self.root, "add", syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0])
        git(self.root, "commit", "-m", "main generated evidence")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        extended_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")

        plan = self.plan(
            expected_head=extended_head,
            expected_main=extended_main,
            allow_extended_history=True,
            expected_commit_count=commit_count,
        )
        result = syncer.sync(plan)
        replayed_count = len(
            git(self.root, "rev-list", f"{extended_main}..{result.head}").stdout.splitlines()
        )
        self.assertEqual(replayed_count, commit_count - 1)
        self.assertEqual(
            result.generated_evidence_conflicts,
            (syncer.GENERATED_EVIDENCE_CONFLICT_PATHS[0],),
        )
        self.assertEqual(
            self.generated_evidence.read_text(encoding="utf-8"),
            "main-generated-authority\n",
        )
        self.assertTrue((self.root / "feature.txt").is_file())

    def test_extended_confirmation_is_distinct(self) -> None:
        with mock.patch.object(
            sys,
            "argv",
            [
                "safe_branch_sync_main.py",
                "--expected-root",
                str(self.root),
                "--governance-root",
                str(self.root),
                "--expected-branch",
                "feature/local-sync",
                "--expected-head",
                self.head,
                "--expected-old-base",
                self.old_base,
                "--expected-main",
                self.new_main,
                "--expected-commit-count",
                "13",
                "--allow-extended-history",
                "--confirm",
                syncer.CONFIRMATION,
            ],
        ):
            self.assertEqual(syncer.main(), 2)

    def test_extended_sync_still_aborts_on_product_conflict(self) -> None:
        (self.root / "base.txt").write_text("feature-product-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "feature product conflict")
        for index in range(syncer.MAX_RESPONSIBILITY_COMMITS - 1):
            git(self.root, "commit", "--allow-empty", "-m", f"feature checkpoint {index}")
        extended_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        commit_count = len(
            git(self.root, "rev-list", f"{self.old_base}..{extended_head}").stdout.splitlines()
        )

        git(self.root, "switch", "main")
        (self.root / "base.txt").write_text("main-product-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "main product conflict")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        extended_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")

        plan = self.plan(
            expected_head=extended_head,
            expected_main=extended_main,
            allow_extended_history=True,
            expected_commit_count=commit_count,
        )
        with self.assertRaisesRegex(syncer.SyncError, "aborted"):
            syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), extended_head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_post_sync_verification_failure_restores_original_head(self) -> None:
        plan = self.plan()
        with mock.patch.object(syncer, "path_patch_id", side_effect=("before", "after")):
            with self.assertRaisesRegex(syncer.SyncError, "original HEAD restored"):
                syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), self.head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_conflict_resolver_exception_aborts_and_restores_original_head(self) -> None:
        self.delivery_log.write_text("base-log\nfeature-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append feature delivery log")
        conflict_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        self.delivery_log.write_text("base-log\nmain-entry\n", encoding="utf-8")
        git(self.root, "add", syncer.APPEND_ONLY_CONFLICT_PATH)
        git(self.root, "commit", "-m", "append main delivery log")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        conflict_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        plan = self.plan(expected_head=conflict_head, expected_main=conflict_main)
        with mock.patch.object(
            syncer,
            "resolve_append_only_log_conflict",
            side_effect=RuntimeError("resolver failed"),
        ):
            with self.assertRaisesRegex(syncer.SyncError, "original HEAD was restored"):
                syncer.sync(plan)
        self.assertEqual(git(self.root, "rev-parse", "HEAD").stdout.strip(), conflict_head)
        self.assertEqual(git(self.root, "status", "--porcelain").stdout.strip(), "")

    def test_rebase_outcome_distinguishes_success_from_unresolved_conflict(self) -> None:
        self.assertEqual(syncer.run_rebase(self.plan()), (False, (), (), ()))
        git(self.root, "reset", "--hard", self.head)
        (self.root / "base.txt").write_text("feature-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "unresolved feature conflict")
        conflict_head = git(self.root, "rev-parse", "HEAD").stdout.strip()
        git(self.root, "switch", "main")
        (self.root / "base.txt").write_text("main-change\n", encoding="utf-8")
        git(self.root, "add", "base.txt")
        git(self.root, "commit", "-m", "unresolved main conflict")
        git(self.root, "push", "origin", "HEAD:main")
        git(self.root, "fetch", "origin", "main")
        conflict_main = git(self.root, "rev-parse", "origin/main").stdout.strip()
        git(self.root, "switch", "feature/local-sync")
        plan = self.plan(expected_head=conflict_head, expected_main=conflict_main)
        with self.assertRaisesRegex(syncer.SyncError, "unsupported rebase conflict paths"):
            syncer.run_rebase(plan)
        git(self.root, "rebase", "--abort")

    def test_root_mismatch_and_no_push_or_force_push_in_implementation(self) -> None:
        with self.assertRaisesRegex(syncer.SyncError, "repository root"):
            self.plan(expected_root=self.temp_path("other-root"))
        source = Path(syncer.__file__).read_text(encoding="utf-8")
        self.assertNotIn('["git", "push"', source)
        self.assertNotIn('["git", "push", "--force"', source)

    def test_governance_root_must_share_common_git_directory(self) -> None:
        foreign = self.temp_path("foreign")
        git(foreign.parent, "init", str(foreign))
        with self.assertRaisesRegex(syncer.SyncError, "governance repository identity"):
            self.plan(root=foreign, expected_root=foreign)

    def test_make_entry_executes_in_the_target_worktree(self) -> None:
        makefile = (Path(__file__).resolve().parents[2] / "make/codex.mk").read_text(
            encoding="utf-8"
        )
        target = makefile.split("workspace.branch.sync-main:", 1)[1].split(
            "verify.workspace.worktree.guard:", 1
        )[0]
        self.assertIn('cd "$(WORKSPACE_BRANCH_SYNC_ROOT)"', target)
        self.assertIn('--governance-root "$(ROOT_DIR)"', target)
        extended_target = makefile.split("workspace.branch.sync-main.extended:", 1)[1].split(
            "verify.workspace.worktree.guard:", 1
        )[0]
        self.assertIn('--expected-commit-count "$(EXPECTED_COMMIT_COUNT)"', extended_target)
        self.assertIn("--allow-extended-history", extended_target)
        merge_target = makefile.split("workspace.branch.merge-main:", 1)[1].split(
            "workspace.branch.sync-main:", 1
        )[0]
        self.assertIn('cd "$(WORKSPACE_BRANCH_SYNC_ROOT)"', merge_target)
        self.assertIn('"$(ROOT_DIR)/scripts/ops/safe_branch_sync_main.py"', merge_target)
        self.assertIn('--expected-root "$(WORKSPACE_BRANCH_SYNC_ROOT)"', merge_target)
        self.assertIn('--governance-root "$(ROOT_DIR)"', merge_target)

    def test_repository_origin_identity_is_denied(self) -> None:
        with self.assertRaisesRegex(syncer.SyncError, "repository identity"):
            self.plan(origin_checker=lambda _: False)


if __name__ == "__main__":
    unittest.main()
