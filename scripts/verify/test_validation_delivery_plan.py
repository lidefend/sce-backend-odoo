from __future__ import annotations
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.ops import validation_delivery_plan as delivery


class EvidencePlanTests(unittest.TestCase):
    def setUp(self):
        self.registry = {'suites': {key: {'entrypoints': ['make verify.' + key]} for key in ('one', 'two')}}
        self.plan = {'required_evidence_suites': ['one', 'two'], 'head_sha': 'a' * 40}

    def test_all_missing_suites_reported_together(self):
        states = delivery.evidence_states(self.registry, self.plan, {}, [])
        self.assertEqual([state['status'] for state in states.values()], ['missing', 'missing'])

    def test_reuse_uses_original_identity_and_authoritative_validator(self):
        manifest = {'head_sha': 'b' * 40, 'suites': {'one': {'status': 'pass'}}}
        with patch.object(delivery.binding, 'suite_owns_path', side_effect=lambda registry, suite, path: path.startswith('source/')), \
             patch.object(delivery.binding, 'validate_suite_record') as validate:
            states = delivery.evidence_states(self.registry, self.plan, manifest, ['docs/change.md'])
        self.assertEqual(states['one']['status'], 'reusable')
        self.assertEqual(validate.call_args.args[2]['bound_head'], 'b' * 40)
        self.assertEqual(states['two']['status'], 'missing')

    def test_dirty_input_invalidates_without_validating_stale_proof(self):
        with patch.object(delivery.binding, 'suite_owns_path', side_effect=lambda registry, suite, path: path.startswith('source/')), \
             patch.object(delivery.binding, 'validate_suite_record') as validate:
            states = delivery.evidence_states(self.registry, self.plan,
                                              {'suites': {'one': {'status': 'pass'}}}, ['source/new.py'])
        self.assertEqual(states['one']['status'], 'affected')
        validate.assert_not_called()

    def test_tampered_evidence_is_not_reusable(self):
        with patch.object(delivery.binding, 'suite_owns_path', return_value=False), \
             patch.object(delivery.binding, 'validate_suite_record', side_effect=delivery.binding.BindingError('tampered')):
            states = delivery.evidence_states(self.registry, self.plan, {'suites': {'one': {}}}, [])
        self.assertEqual(states['one']['status'], 'invalid')
        self.assertEqual(states['two']['status'], 'missing')


class DeliveryStageTests(unittest.TestCase):
    def report(self, stage):
        registry = {'suites': {
            'server': {'stages': ['deployment'], 'entrypoints': ['server']},
            'browser': {'stages': ['merge', 'deployment'], 'entrypoints': ['browser']}}}
        plan = {'required_evidence_suites': ['server', 'browser'], 'head_sha': 'a'*40, 'unclassified': []}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(delivery.binding, 'load_registry', return_value=registry), \
             patch.object(delivery.binding, 'build_plan', return_value=plan), \
             patch.object(delivery.runs, 'delta_paths', return_value=[]), \
             patch.object(delivery.runs, 'summary', return_value={}):
            return delivery.build_report('b'*40, 'a'*40, Path(tmp)/'absent.json', stage=stage)

    def test_merge_preserves_browser_requirement_and_defers_server_without_pass(self):
        report = self.report('merge')
        self.assertEqual(list(report['runtime_evidence']), ['browser'])
        self.assertEqual(report['status'], 'blocked')
        self.assertEqual(report['deferred_evidence']['server']['status'], 'not_run')
        self.assertEqual(len(report['blockers']), 1)

    def test_deployment_and_default_still_require_both(self):
        for stage in ('deployment', 'all'):
            report = self.report(stage)
            self.assertEqual(len(report['blockers']), 2)
            self.assertEqual(report['deferred_evidence'], {})

    def test_registry_rejects_invalid_stage_declarations(self):
        original = json.loads(delivery.binding.DEFAULT_REGISTRY.read_text())
        for stages in ([], ['skip'], ['merge', 'merge'], 'merge', [None]):
            original['suites']['daily_runtime_entry']['stages'] = stages
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/'registry.json'
                path.write_text(json.dumps(original))
                with self.assertRaises(delivery.binding.BindingError): delivery.binding.load_registry(path)

    def test_unknown_stage_fails_closed(self):
        with self.assertRaises(delivery.binding.BindingError): self.report('skip')

    def test_pr_cannot_select_deployment_to_skip_merge_suites(self):
        with patch.object(delivery, 'pr_identity') as identity:
            self.assertNotEqual(delivery.main(['--pr', '7', '--expected-head', 'a'*40,
                                              '--stage', 'deployment']), 0)
        identity.assert_not_called()


class PrIdentityTests(unittest.TestCase):
    def test_prepare_plan_only_composes_existing_readonly_gates(self):
        environment = {k: v for k, v in os.environ.items()
                       if k not in {'MAKEFLAGS', 'MFLAGS', 'MAKEOVERRIDES', 'MAKEFILES', 'PROD_DANGER'}}
        environment['ENV'] = 'dev'
        result = subprocess.run(
            ['make', '--no-print-directory', '-n', 'pr.merge.prepare', 'PR=7',
             'EXPECTED_HEAD=' + 'a' * 40], cwd=delivery.ROOT, env=environment,
            text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = [line for line in result.stdout.splitlines() if line.startswith('python3 ')]
        self.assertEqual(len(commands), 3, result.stdout)
        self.assertIn('validation_delivery_plan.py --pr "7"', commands[0])
        self.assertIn('--require-ready', commands[0])
        self.assertIn('backend_iteration_lanes.py verify-merge --pr "7"', commands[1])
        self.assertIn('integration_cycle.py merge-readiness --pr "7"', commands[2])
        for forbidden in ('gh api', 'gh pr merge', 'pr.merge.prep', '--allow-no-quick', '--apply'):
            self.assertNotIn(forbidden, result.stdout)

    def test_governance_suite_executes_delivery_tests(self):
        text = (delivery.ROOT / 'make/ci.mk').read_text()
        start = text.index('verify.contract.architecture.suite:')
        dependencies = text[start:].split('\n\n', 1)[0]
        self.assertIn('verify.validation.delivery.unit', dependencies)

    def test_local_iteration_and_freeze_use_merge_stage_plan(self):
        text = (delivery.ROOT / 'make/ci.mk').read_text()
        self.assertIn('ci.delivery.plan.merge', text)
        self.assertNotIn('@$(MAKE) --no-print-directory ci.delivery.plan\n', text)

    def identity(self):
        return {'number': 7, 'state': 'OPEN', 'isCrossRepository': False, 'headRefOid': 'a' * 40,
                'baseRefOid': 'b' * 40, 'baseRefName': 'main', 'url': 'https://example.invalid/7'}

    def test_foreign_closed_or_wrong_base_is_rejected(self):
        for key, value in [('isCrossRepository', True), ('state', 'CLOSED'), ('baseRefName', 'other'),
                           ('headRefOid', 'c' * 40), ('baseRefOid', 'short')]:
            data = self.identity(); data[key] = value
            with self.subTest(key=key), patch.object(delivery.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(data))):
                with self.assertRaises(delivery.binding.BindingError): delivery.pr_identity('7', 'a' * 40)

    def test_stale_pr_base_rejected_against_live_main(self):
        for live in ('', 'short'):
            with self.subTest(live=live), patch.object(delivery.subprocess, 'run', side_effect=[
                    subprocess.CompletedProcess([], 0, json.dumps(self.identity())),
                    subprocess.CompletedProcess([], 0, live)]):
                with self.assertRaisesRegex(delivery.binding.BindingError, 'live target is invalid'):
                    delivery.pr_identity('7', 'a' * 40)

    def test_stale_pr_base_requires_live_main_to_advance_it(self):
        with patch.object(delivery.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(self.identity())),
                subprocess.CompletedProcess([], 0, 'c' * 40 + '\n'),
                subprocess.CompletedProcess([], 1, '')]):
            with self.assertRaisesRegex(delivery.binding.BindingError, 'not an advancement'):
                delivery.pr_identity('7', 'a' * 40)

    def test_stale_pr_base_requires_candidate_to_contain_live_main(self):
        with patch.object(delivery.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(self.identity())),
                subprocess.CompletedProcess([], 0, 'c' * 40 + '\n'),
                subprocess.CompletedProcess([], 0, ''),
                subprocess.CompletedProcess([], 1, '')]):
            with self.assertRaisesRegex(delivery.binding.BindingError, 'does not contain'):
                delivery.pr_identity('7', 'a' * 40)

    def test_stale_pr_base_uses_proven_live_main_for_merge_scope(self):
        with patch.object(delivery.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(self.identity())),
                subprocess.CompletedProcess([], 0, 'c' * 40 + '\n'),
                subprocess.CompletedProcess([], 0, ''),
                subprocess.CompletedProcess([], 0, '')]), \
             patch.object(delivery.runs, 'git', return_value='a' * 40):
            identity = delivery.pr_identity('7', 'a' * 40)
        self.assertEqual(identity['submittedBaseRefOid'], 'b' * 40)
        self.assertEqual(identity['baseRefOid'], 'c' * 40)

    def test_current_pr_base_and_live_main_are_accepted(self):
        with patch.object(delivery.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(self.identity())),
                subprocess.CompletedProcess([], 0, 'b' * 40 + '\n')]) as run, \
             patch.object(delivery.runs, 'git', return_value='a' * 40):
            self.assertEqual(delivery.pr_identity('7', 'a' * 40), self.identity())
            self.assertIn('repos/{owner}/{repo}/git/ref/heads/main', run.call_args.args[0])

    def test_explicit_stack_base_is_accepted_without_weakening_main_default(self):
        stack = self.identity()
        stack['baseRefName'] = 'fix/fe-consumption-closeout-20261126'
        with patch.object(delivery.subprocess, 'run', side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(stack)),
                subprocess.CompletedProcess([], 0, 'b' * 40 + '\n')]) as run, \
             patch.object(delivery.runs, 'git', return_value='a' * 40):
            self.assertEqual(
                delivery.pr_identity('7', 'a' * 40, stack['baseRefName']),
                stack,
            )
            self.assertIn('heads/fix%2Ffe-consumption-closeout-20261126', ' '.join(run.call_args.args[0]))
        with patch.object(delivery.subprocess, 'run', return_value=subprocess.CompletedProcess(
                [], 0, json.dumps(stack), '')):
            with self.assertRaises(delivery.binding.BindingError):
                delivery.pr_identity('7', 'a' * 40)

    def test_injected_environment_cannot_override_pr_baseline(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(delivery, 'pr_identity', return_value=self.identity()), \
             patch.object(delivery.runs, 'git', return_value='a' * 40), \
             patch.object(delivery.binding, 'resolve_head'), \
             patch.object(delivery, 'build_report', return_value={'blockers': [], 'status': 'ready_for_existing_gates', 'head': 'a'*40, 'base': 'b'*40, 'candidate_evidence': False, 'limits': []}) as build, \
             patch.dict(os.environ, {'BASE_SHA': 'a' * 40, 'HEAD_SHA': 'c' * 40}):
            result = delivery.main(['--pr', '7', '--expected-head', 'a' * 40, '--base', 'a' * 40,
                                    '--output', str(Path(tmp) / 'plan.json'), '--require-ready'])
        self.assertEqual(result, 0)
        self.assertEqual(build.call_args.args[:2], ('b' * 40, 'a' * 40))

    def test_base_drift_after_quick_blocks_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'plan.json'
            before = self.identity(); before['baseRefOid'] = 'c' * 40
            report.write_text(json.dumps({'pr_identity': before}))
            with patch.object(delivery, 'pr_identity', return_value=self.identity()):
                result = delivery.main(['--pr', '7', '--expected-head', 'a' * 40,
                                        '--output', str(report), '--verify-pr-identity'])
            self.assertNotEqual(result, 0)

    def test_parallel_make_never_starts_quick_after_failed_preflight(self):
        # Use the actual target dependency declaration and ordered recipe prefix.
        text = (delivery.ROOT / 'make/codex.mk').read_text()
        start = text.index('pr.merge: guard.prod.forbid pr.merge.preflight')
        block = text[start:text.index("\t@bash -c", start)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'Makefile').write_text(block + '\nguard.prod.forbid:\n\t@true\n'
                + 'pr.merge.preflight:\n\t@exit 1\n'
                + 'pr.merge.local_quick_gate:\n\t@touch quick-ran\n')
            result = subprocess.run(['make', '-j8', 'pr.merge'], cwd=root, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'quick-ran').exists())


class WorkingTreePlanTests(unittest.TestCase):
    def test_dirty_and_untracked_inputs_are_visible_before_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()
            git('init', '-q'); git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.invalid')
            (root / 'source.py').write_text('initial')
            git('add', '.'); git('commit', '-qm', 'baseline')
            head = git('rev-parse', 'HEAD')
            (root / 'source.py').write_text('modified')
            (root / 'new.py').write_text('untracked')
            registry = {'schema': delivery.binding.REGISTRY_SCHEMA, 'suites': {
                'runtime': {'entrypoints': ['make verify.example'], 'evidence': {'adapter': 'entry_verify'}}},
                'rules': [{'id': 'code', 'paths': ['*.py'], 'suites': ['runtime']}]}
            with patch.object(delivery, 'ROOT', root), patch.object(delivery.binding, 'ROOT', root), \
                 patch.object(delivery.binding, 'load_registry', return_value=registry):
                report = delivery.build_report(head, head, root / 'absent.json')
            self.assertEqual(report['dirty_paths'], ['new.py', 'source.py'])
            self.assertEqual(report['runtime_evidence']['runtime']['status'], 'affected')
            self.assertFalse(report['candidate_evidence'])


if __name__ == '__main__':
    unittest.main()
