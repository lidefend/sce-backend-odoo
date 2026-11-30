from __future__ import annotations
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from scripts.ops.agent_run_context import (RunError, begin, record, resolve_run, summary,
                                           resume_prompt, delta_paths, dependency_state,
                                           declared_check_targets, registration_missing_targets,
                                           DELIVERY_STAGES, DELIVERY_GATE_FIELDS)
from scripts.ops.agent_execution_pitfalls import write_receipt


class RunContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git('init', '-q', '-b', 'fix/test')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.write('Makefile', 'include make/guards.mk\n')
        self.write(
            'make/guards.mk',
            'include make/shared.mk\n'
            'verify.test: verify.shared\n'
            '\t@true\n'
            'verify.other:\n'
            '\t@echo other\n',
        )
        self.write(
            'make/shared.mk',
            'TEST_MODE ?= one\n'
            'verify.shared:\n'
            '\t@echo $(TEST_MODE)\n',
        )
        self.write('source/a.py', 'one')
        self.write('tools/test.py', 'tool')
        self.write(
            '.agent/EXECUTION_PITFALLS.md',
            '# Pitfalls\n\n'
            '- Schema: `sce.agent.execution_pitfalls.v1`\n'
            '- Reading entry: `make agent.pitfalls.read`\n\n'
            '### PIT-001 — Test pitfall\n\n'
            '- 现象：symptom\n'
            '- 根因：root cause\n'
            '- 必须：rule\n'
            '- 验证：verify\n'
            '- 来源：`source/a.py`\n',
        )
        self.git('add', '.')
        self.git('commit', '-qm', 'baseline')
        self.base = self.git('rev-parse', 'HEAD')
        self.write('.gitignore', '.runtime/\n')
        write_receipt(self.root, 'fix/test', action='test')
        self.write('.agent/goal.yaml', 'goal: test')
        self.write('record.md', 'record')
        self.run = {'schema_version': 1, 'id': 'TEST', 'branch': 'fix/test',
                    'baseline_sha': self.base, 'status': 'active', 'goal': '.agent/goal.yaml',
                    'record': 'record.md',
                    'scope': ['source/', 'tools/', '.agent/', '.gitignore', 'record.md',
                              'Makefile', 'make/'],
                    'environment': {'kind': 'offline'}, 'blockers': [],
                    'next_exact_step': 'run focused check',
                    'checks': {'unit': {'target': 'verify.test',
                                        'inputs': ['source/', 'tools/test.py', 'make/guards.mk'],
                                        'kind': 'offline'}}}
        self.save()
        self.write('.agent/active-runs.json', json.dumps({'schema_version': 1, 'branches': {'fix/test': '.agent/runs/TEST/run.json'}}))
        self.git('add', '.')
        self.git('commit', '-qm', 'register')
        self.write('.runtime/check.log', 'Ran 2 tests\nOK\n')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True).strip()

    def write(self, path, text):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)

    def save(self):
        self.write('.agent/runs/TEST/run.json', json.dumps(self.run))

    def receipt(self, status='passed', count=2):
        begin(self.root, 'unit')
        record(self.root, 'unit', status, count, '.runtime/check.log')

    def check(self):
        return summary(self.root)['checks']['unit']

    def test_undeclared_kind_is_rejected(self):
        del self.run['checks']['unit']['kind']; self.save()
        with self.assertRaises(RunError): resolve_run(self.root)

    def test_declaration_level_verdict_is_rejected(self):
        for verdict in ('status', 'detail'):
            self.run['checks']['unit'][verdict] = 'PASS'; self.save()
            with self.assertRaises(RunError): resolve_run(self.root)
            del self.run['checks']['unit'][verdict]

    def test_unknown_make_target_is_rejected(self):
        self.run['checks']['unit']['target'] = 'verify.does.not.exist'; self.save()
        with self.assertRaises(RunError): resolve_run(self.root)

    def test_registered_targets_are_derived_from_checks(self):
        self.assertEqual(declared_check_targets(self.run), {'verify.test'})
        self.assertEqual(
            registration_missing_targets(
                self.run,
                {'verify.test', 'verify.frontend.lint.src'},
            ),
            ['verify.frontend.lint.src'],
        )
        self.assertEqual(
            summary(self.root)['registered_check_targets'],
            ['verify.test'],
        )

    def test_schema_v2_requires_all_verification_lanes(self):
        self.run['schema_version'] = 2
        self.save()
        with self.assertRaisesRegex(RunError, 'verification_responsibility'):
            resolve_run(self.root)
        self.run['verification_responsibility'] = {
            'local_targeted': {
                'status': 'required',
                'entrypoint': 'ci.local.iteration',
                'reason': 'the current diff needs affected checks',
            },
            'remote_integration': {
                'status': 'required',
                'entrypoint': 'exact-head required PR CI',
                'reason': 'merge requires the current PR head against the current base',
            },
            'scheduled_release': {
                'status': 'excluded',
                'entrypoint': 'scheduled mainline CI',
                'reason': 'release qualification is evaluated after mainline integration',
            },
        }
        self.save()
        payload = summary(self.root)
        self.assertEqual(payload['verification_responsibility'], self.run['verification_responsibility'])

    def test_schema_v2_rejects_substitution_incomplete_or_unexplained_lanes(self):
        self.run['schema_version'] = 2
        self.run['verification_responsibility'] = {
            'local_targeted': {
                'status': 'required',
                'entrypoint': 'ci.local.iteration',
                'reason': 'affected checks',
            },
            'remote_integration': {
                'status': 'excluded',
                'reason': 'local checks are sufficient',
            },
            'scheduled_release': {
                'status': 'not_run',
                'reason': 'not evaluated in this stage',
            },
        }
        self.save()
        self.assertEqual(resolve_run(self.root)[1]['schema_version'], 2)
        self.run['verification_responsibility']['local_targeted'].pop('entrypoint')
        self.save()
        with self.assertRaisesRegex(RunError, 'requires an entrypoint'):
            resolve_run(self.root)
        self.run['verification_responsibility']['local_targeted']['entrypoint'] = 'ci.local.iteration'
        self.run['verification_responsibility']['remote_integration']['reason'] = ''
        self.save()
        with self.assertRaisesRegex(RunError, 'requires a reason'):
            resolve_run(self.root)
        self.run['verification_responsibility'] = {
            key: value for key, value in self.run['verification_responsibility'].items()
            if key != 'scheduled_release'
        }
        self.save()
        with self.assertRaisesRegex(RunError, 'lane order'):
            resolve_run(self.root)

    def test_channel_handoff_is_optional_but_strict_when_declared(self):
        self.run['channel_handoff'] = {
            'backend_to_frontend': {
                'mode': 'same_run_backend_receipt',
                'require_for_shared_contract_targets': True,
                'reason': 'frontend shared contract checks consume backend proof',
            },
        }
        self.save()
        self.assertEqual(
            summary(self.root)['channel_handoff'],
            self.run['channel_handoff'],
        )
        for mutation, message in (
            (lambda value: value.update(mode='other'), 'same_run_backend_receipt'),
            (
                lambda value: value.update(
                    require_for_shared_contract_targets=False
                ),
                'require_for_shared_contract_targets',
            ),
            (lambda value: value.pop('reason'), 'requires a reason'),
        ):
            with self.subTest(message=message):
                value = {
                    'mode': 'same_run_backend_receipt',
                    'require_for_shared_contract_targets': True,
                    'reason': 'frontend shared contract checks consume backend proof',
                }
                mutation(value)
                self.run['channel_handoff'] = {'backend_to_frontend': value}
                self.save()
                with self.assertRaisesRegex(RunError, message):
                    resolve_run(self.root)

    def test_reuse_summary_reports_unreusable_checks(self):
        self.assertEqual(summary(self.root)['check_reuse_summary'], {'not_run': 1})

    def test_direct_branch_resolution(self):
        self.assertEqual(resolve_run(self.root)[1]['id'], 'TEST')
        self.assertEqual(summary(self.root)['status'], 'resolved')

    def test_pending_merge_decision_is_resolvable(self):
        self.run['status'] = 'pending_merge_decision'
        self.save()
        self.assertEqual(resolve_run(self.root)[1]['status'], 'pending_merge_decision')

    def test_missing_registration_is_not_pass(self):
        (self.root / '.agent/active-runs.json').unlink()
        self.assertEqual(summary(self.root)['status'], 'unregistered')

    def test_branch_mismatch_rejected(self):
        self.run['branch'] = 'fix/other'; self.save()
        with self.assertRaises(RunError): resolve_run(self.root)

    def test_bad_baseline_rejected(self):
        self.run['baseline_sha'] = '0' * 40; self.save()
        with self.assertRaises(RunError): resolve_run(self.root)

    def test_malformed_index_fails_closed(self):
        self.write('.agent/active-runs.json', '{')
        self.assertIn('reconcile', resume_prompt(self.root))

    def test_completed_or_superseded_run_cannot_begin_or_record(self):
        for status in ('completed', 'superseded'):
            self.run['status'] = status; self.save()
            self.assertEqual(summary(self.root)['status'], 'closed')
            with self.assertRaises(RunError): begin(self.root, 'unit')
            with self.assertRaises(RunError): record(self.root, 'unit', 'passed', 2, '.runtime/check.log')

    def test_malformed_environment_is_reconciliation_not_controller_crash(self):
        self.run['environment'] = 'offline'; self.save()
        self.assertIn('reconcile', resume_prompt(self.root))
        with self.assertRaises(RunError): self.receipt()

    def delivery_lifecycle(self, passed=(), active='stage_0_scope_frozen'):
        stages = {
            stage: ('passed' if stage in passed else 'not_started')
            for stage in DELIVERY_STAGES
        }
        if active != 'complete':
            stages[active] = 'in_progress'
        gates = {field: None for field in DELIVERY_GATE_FIELDS}
        gates.update(commit_approved=False, owner_merge_approved=False, deployment_approved=False)
        return {'schema_version': 1, 'current_stage': active, 'stages': stages, 'gates': gates}

    def test_candidate_evidence_requires_delivery_lifecycle(self):
        self.run['candidate_evidence'] = True; self.save()
        with self.assertRaisesRegex(RunError, 'candidate evidence requires delivery_lifecycle'):
            resolve_run(self.root)

    def test_summary_reports_only_a_declared_lifecycle_candidate(self):
        lifecycle = self.delivery_lifecycle(
            passed=('stage_0_scope_frozen', 'stage_1_baseline_gates',
                    'stage_2_candidate_manifest'),
            active='stage_3_candidate_commit',
        )
        lifecycle['stages']['stage_3_candidate_commit'] = 'blocked'
        self.run['candidate_evidence'] = True
        self.run['delivery_lifecycle'] = lifecycle
        self.save()
        self.assertTrue(summary(self.root)['candidate_evidence'])

    def test_delivery_lifecycle_validates_order_and_exact_stage_set(self):
        self.run['delivery_lifecycle'] = self.delivery_lifecycle(
            passed=('stage_0_scope_frozen', 'stage_1_baseline_gates'),
            active='stage_2_candidate_manifest',
        )
        self.save()
        self.assertEqual(resolve_run(self.root)[1]['status'], 'active')
        lifecycle = self.run['delivery_lifecycle']
        lifecycle['stages']['stage_4_pr_validation'] = 'passed'
        self.save()
        with self.assertRaisesRegex(RunError, 'cannot be passed after'):
            resolve_run(self.root)
        lifecycle['stages']['stage_4_pr_validation'] = 'not_started'
        del lifecycle['stages']['stage_9_deploy_r7']
        self.save()
        with self.assertRaisesRegex(RunError, 'complete ordered stage ladder'):
            resolve_run(self.root)

    def test_delivery_lifecycle_cannot_have_two_active_stages(self):
        self.run['delivery_lifecycle'] = self.delivery_lifecycle()
        self.run['delivery_lifecycle']['stages']['stage_1_baseline_gates'] = 'blocked'
        self.save()
        with self.assertRaisesRegex(RunError, 'at most one'):
            resolve_run(self.root)

    def test_candidate_commit_requires_owner_approval_and_exact_ancestor(self):
        lifecycle = self.delivery_lifecycle(
            passed=('stage_0_scope_frozen', 'stage_1_baseline_gates',
                    'stage_2_candidate_manifest', 'stage_3_candidate_commit'),
            active='stage_4_pr_validation',
        )
        self.run['delivery_lifecycle'] = lifecycle
        self.save()
        with self.assertRaisesRegex(RunError, 'explicit commit approval'):
            resolve_run(self.root)
        lifecycle['gates']['commit_approved'] = True
        lifecycle['gates']['candidate_commit'] = self.base
        self.save()
        self.assertEqual(resolve_run(self.root)[1]['status'], 'active')

    def test_formal_build_must_bind_the_candidate_commit(self):
        lifecycle = self.delivery_lifecycle(
            passed=('stage_0_scope_frozen', 'stage_1_baseline_gates',
                    'stage_2_candidate_manifest', 'stage_3_candidate_commit',
                    'stage_4_pr_validation'),
            active='stage_5_formal_build',
        )
        lifecycle['gates'].update(
            commit_approved=True,
            candidate_commit=self.base,
            pr_head_sha=self.base,
            build_source_sha='f' * 40,
            candidate_frontend_sha256='e' * 64,
        )
        self.run['delivery_lifecycle'] = lifecycle
        self.save()
        with self.assertRaisesRegex(RunError, 'formal build source'):
            resolve_run(self.root)
        lifecycle['gates']['build_source_sha'] = self.base
        lifecycle['stages']['stage_5_formal_build'] = 'passed'
        lifecycle['stages']['stage_6_rollback_rehearsal'] = 'in_progress'
        lifecycle['current_stage'] = 'stage_6_rollback_rehearsal'
        self.save()
        self.assertEqual(resolve_run(self.root)[1]['status'], 'active')

    def test_rollback_pair_and_merge_approval_are_recorded_explicitly(self):
        lifecycle = self.delivery_lifecycle(
            passed=DELIVERY_STAGES[:7],
            active='stage_7_merge_approval',
        )
        lifecycle['gates'].update(
            commit_approved=True,
            candidate_commit=self.base,
            pr_head_sha=self.base,
            build_source_sha=self.base,
            candidate_frontend_sha256='9' * 64,
        )
        self.run['delivery_lifecycle'] = lifecycle
        self.save()
        with self.assertRaisesRegex(RunError, 'rollback_source_sha'):
            resolve_run(self.root)
        lifecycle['gates'].update(
            rollback_source_sha='8' * 40,
            rollback_artifact_sha256='7' * 64,
        )
        lifecycle['stages']['stage_7_merge_approval'] = 'passed'
        lifecycle['stages']['stage_8_post_merge_validation'] = 'in_progress'
        lifecycle['current_stage'] = 'stage_8_post_merge_validation'
        self.save()
        with self.assertRaisesRegex(RunError, 'explicit Owner approval'):
            resolve_run(self.root)

    def test_missing_declared_dependency_cannot_issue_reusable_pass(self):
        self.run['checks']['unit']['inputs'].append('missing.py'); self.save()
        with self.assertRaises(RunError): self.receipt()

    def test_whole_repo_and_internal_dependencies_are_rejected_before_scanning(self):
        for path in ('.', './', '.git', '.runtime', '.runtime/agent-runs'):
            self.run['checks']['unit']['inputs'] = [path]; self.save()
            with self.assertRaises(RunError): resolve_run(self.root)

    def test_non_path_input_is_reconciliation_not_crash(self):
        self.run['checks']['unit']['inputs'] = [None]; self.save()
        self.assertIn('reconcile', resume_prompt(self.root))

    def test_no_receipt_is_not_run(self):
        self.assertEqual(self.check()['status'], 'not_run')

    def test_unchanged_pass_reusable_after_doc_commit(self):
        self.receipt()
        self.write('record.md', 'documentation only')
        self.git('add', 'record.md'); self.git('commit', '-qm', 'docs')
        self.assertEqual(self.check()['status'], 'reusable')

    def test_dirty_source_invalidates(self):
        self.receipt(); self.write('source/a.py', 'two')
        self.assertEqual(self.check()['status'], 'stale')

    def test_test_tool_change_invalidates(self):
        self.receipt(); self.write('tools/test.py', 'changed')
        self.assertEqual(self.check()['status'], 'stale')

    def test_unrelated_make_target_change_preserves_selected_target_material(self):
        self.receipt()
        self.write(
            'make/guards.mk',
            'include make/shared.mk\n'
            'verify.test: verify.shared\n'
            '\t@true\n'
            'verify.other:\n'
            '\t@echo changed unrelated target\n',
        )
        self.assertEqual(self.check()['status'], 'reusable')

    def test_selected_make_target_recipe_change_invalidates(self):
        self.receipt()
        self.write(
            'make/shared.mk',
            'TEST_MODE ?= one\n'
            'verify.shared:\n'
            '\t@echo changed selected target\n',
        )
        self.assertEqual(self.check()['status'], 'stale')

    def test_selected_target_referenced_variable_change_invalidates(self):
        self.receipt()
        self.write(
            'make/shared.mk',
            'TEST_MODE ?= two\n'
            'verify.shared:\n'
            '\t@echo $(TEST_MODE)\n',
        )
        self.assertEqual(self.check()['status'], 'stale')

    def test_include_that_overrides_selected_target_invalidates(self):
        self.receipt()
        self.write('make/override.mk', 'verify.shared:\n\t@echo override\n')
        self.write(
            'make/guards.mk',
            'include make/shared.mk\n'
            'include make/override.mk\n'
            'verify.test: verify.shared\n'
            '\t@true\n'
            'verify.other:\n'
            '\t@echo other\n',
        )
        self.assertEqual(self.check()['status'], 'stale')

    def test_clean_legacy_whole_file_receipt_projects_when_target_material_matches(self):
        self.receipt()
        receipt_path = self.root / '.runtime/agent-runs/TEST/unit.json'
        receipt = json.loads(receipt_path.read_text())
        target_key = 'make-target:verify.test#closure'
        self.assertIn(target_key, receipt['inputs'])
        receipt['inputs'].pop(target_key)
        make_path = self.root / 'make/guards.mk'
        receipt['inputs']['make/guards.mk'] = [
            hashlib.sha256(make_path.read_bytes()).hexdigest(),
            make_path.stat().st_mode & 0o777,
        ]
        receipt['inputs']['make/guards.mk/'] = 'file'
        receipt_path.write_text(json.dumps(receipt))
        self.write(
            'make/guards.mk',
            'include make/shared.mk\n'
            'verify.test: verify.shared\n'
            '\t@true\n'
            'verify.other:\n'
            '\t@echo changed after receipt\n',
        )
        self.git('add', 'make/guards.mk')
        self.git('commit', '-qm', 'unrelated make target change')
        self.assertEqual(self.check()['status'], 'reusable')

    def test_legacy_make_projection_does_not_hide_a_source_change(self):
        self.receipt()
        receipt_path = self.root / '.runtime/agent-runs/TEST/unit.json'
        receipt = json.loads(receipt_path.read_text())
        receipt['inputs'].pop('make-target:verify.test#closure')
        make_path = self.root / 'make/guards.mk'
        receipt['inputs']['make/guards.mk'] = [
            hashlib.sha256(make_path.read_bytes()).hexdigest(),
            make_path.stat().st_mode & 0o777,
        ]
        receipt['inputs']['make/guards.mk/'] = 'file'
        receipt_path.write_text(json.dumps(receipt))
        self.write('source/a.py', 'changed after receipt')
        self.assertEqual(self.check()['status'], 'stale')

    def test_new_dependency_child_invalidates(self):
        self.receipt(); self.write('source/b.py', 'new')
        self.assertEqual(self.check()['status'], 'stale')

    def test_deleted_dependency_invalidates(self):
        self.receipt(); (self.root / 'source/a.py').unlink()
        self.assertEqual(self.check()['status'], 'stale')

    def test_derived_bytecode_is_not_a_declared_input(self):
        self.write('source/__pycache__/a.cpython-312.pyc', 'first')
        self.receipt()
        self.write('source/__pycache__/a.cpython-312.pyc', 'recompiled')
        self.assertEqual(self.check()['status'], 'reusable')

    def test_legacy_receipt_carrying_bytecode_keys_stays_comparable(self):
        self.receipt()
        path = self.root / '.runtime/agent-runs/TEST/unit.json'
        receipt = json.loads(path.read_text())
        receipt['inputs']['source/__pycache__/a.cpython-312.pyc'] = ['deadbeef', 0o644]
        path.write_text(json.dumps(receipt))
        self.assertEqual(self.check()['status'], 'reusable')

    def test_derived_bytecode_exemption_still_reports_a_source_change(self):
        self.write('source/__pycache__/a.cpython-312.pyc', 'first')
        self.receipt()
        self.write('source/a.py', 'two')
        self.assertEqual(self.check()['status'], 'stale')

    def test_missing_log_invalidates(self):
        self.receipt(); (self.root / '.runtime/check.log').unlink()
        self.assertEqual(self.check()['status'], 'stale')

    def test_changed_log_invalidates(self):
        self.receipt(); self.write('.runtime/check.log', 'fake')
        self.assertEqual(self.check()['status'], 'stale')

    def test_failure_cannot_be_reused_as_pass(self):
        self.receipt('failed', 2)
        self.assertEqual(self.check()['status'], 'failed')

    def test_zero_test_rejected(self):
        with self.assertRaises(RunError): self.receipt(count=0)

    def test_environment_change_invalidates(self):
        self.receipt(); self.run['environment']['profile'] = 'different'; self.save()
        self.assertEqual(self.check()['status'], 'stale')

    def test_runtime_receipt_never_auto_reused(self):
        self.run['environment']['kind'] = 'runtime'; self.save(); self.receipt()
        self.assertEqual(self.check()['status'], 'stale')

    def test_runtime_check_without_declared_readback_is_never_reused(self):
        # A runtime *check* with no declared authoritative readback must never be
        # reused, even in an offline environment: nothing proves the environment.
        self.run['checks']['unit']['kind'] = 'runtime'; self.save()
        self.receipt()
        result = self.check()
        self.assertEqual(result['status'], 'stale', result)
        self.assertIn('authoritative environment readback', result['reason'])

    def test_runtime_check_reuses_through_an_unchanged_readback(self):
        self.write('.runtime/probe.json', '{"served_sha": "aaaa"}')
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        self.receipt()
        result = self.check()
        self.assertEqual(result['status'], 'reusable', result)
        self.assertEqual(result['test_count'], 2)
        self.assertEqual(
            result['source_receipt'],
            '.runtime/agent-runs/TEST/unit.json',
        )
        self.assertEqual(result['source_log'], '.runtime/check.log')
        self.assertEqual(
            result['source_log_sha256'],
            hashlib.sha256((self.root / '.runtime/check.log').read_bytes()).hexdigest(),
        )

    def test_runtime_check_readback_change_invalidates(self):
        # A regenerated readback for a changed environment is a changed input, so
        # the runtime receipt is invalidated exactly like any other input.
        self.write('.runtime/probe.json', '{"served_sha": "aaaa"}')
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        self.receipt()
        self.write('.runtime/probe.json', '{"served_sha": "bbbb"}')
        self.assertEqual(self.check()['status'], 'stale')

    def test_runtime_readback_may_be_generated_during_execution(self):
        # begin freezes source/tool/upstream identity, not the runtime output that
        # the check is expected to create or refresh.
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        begin(self.root, 'unit')
        self.write('.runtime/probe.json', '{"served_sha": "after"}')
        record(self.root, 'unit', 'passed', 2, '.runtime/check.log')
        receipt = json.loads(
            (self.root / '.runtime/agent-runs/TEST/unit.json').read_text()
        )
        self.assertEqual(
            receipt['inputs']['.runtime/probe.json'][0],
            hashlib.sha256(b'{"served_sha": "after"}').hexdigest(),
        )
        self.assertEqual(self.check()['status'], 'reusable')

    def test_runtime_passed_receipt_requires_generated_readback(self):
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        begin(self.root, 'unit')
        with self.assertRaisesRegex(RunError, 'readback was not produced'):
            record(self.root, 'unit', 'passed', 2, '.runtime/check.log')
        self.write('.runtime/probe.json', '{"served_sha": "after"}')
        record(self.root, 'unit', 'passed', 2, '.runtime/check.log')
        self.assertEqual(self.check()['status'], 'reusable')

    def test_runtime_failure_can_be_recorded_without_a_readback(self):
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        begin(self.root, 'unit')
        record(self.root, 'unit', 'failed', 0, '.runtime/check.log')
        self.assertEqual(self.check()['status'], 'failed')

    def test_runtime_readback_update_cannot_hide_a_source_change(self):
        self.write('.runtime/probe.json', '{"served_sha": "before"}')
        self.run['checks']['unit']['kind'] = 'runtime'
        self.run['checks']['unit']['readback'] = {'artifact': '.runtime/probe.json'}
        self.save()
        begin(self.root, 'unit')
        self.write('.runtime/probe.json', '{"served_sha": "after"}')
        self.write('source/a.py', 'changed during test')
        with self.assertRaises(RunError):
            record(self.root, 'unit', 'passed', 2, '.runtime/check.log')

    def test_readback_outside_the_runtime_evidence_area_is_rejected(self):
        for artifact in ('source/a.py', '.git/config', 'probe.json'):
            self.run['checks']['unit']['readback'] = {'artifact': artifact}; self.save()
            with self.assertRaises(RunError):
                resolve_run(self.root)

    def test_readback_declaration_shape_is_validated(self):
        for bad in ({}, {'artifact': '.runtime/probe.json', 'extra': 1}, {'artifact': 7}, 'probe.json'):
            self.run['checks']['unit']['readback'] = bad; self.save()
            with self.assertRaises(RunError):
                resolve_run(self.root)

    def test_input_declaration_change_invalidates(self):
        self.receipt(); self.run['checks']['unit']['inputs'].append('record.md'); self.save()
        self.assertEqual(self.check()['status'], 'stale')

    def test_scope_violation_does_not_authorize_write(self):
        self.write('unowned.txt', 'other')
        result = summary(self.root)
        self.assertEqual(result['status'], 'reconcile')
        self.assertEqual(result['outside_scope'], ['unowned.txt'])
        self.assertFalse(result['write_replay_authorized'])
        with self.assertRaises(RunError): self.receipt()

    def test_generated_evidence_is_derived_scope_without_manual_declaration(self):
        generated = 'docs/engineering_convergence/module_dependency_map.md'
        self.write(generated, 'generated')
        result = summary(self.root)
        self.assertEqual(result['status'], 'resolved')
        self.assertEqual(result['outside_scope'], [])
        self.assertEqual(result['derived_scope'], [generated])
        self.assertNotIn(generated, self.run['scope'])

    def test_path_traversal_rejected(self):
        self.run['record'] = '../other'; self.save()
        with self.assertRaises(RunError): resolve_run(self.root)

    def test_symlink_dependency_rejected(self):
        (self.root / 'source/link').symlink_to('/etc/passwd')
        with self.assertRaises(RunError): dependency_state(self.root, self.run['checks']['unit'])

    def test_intervening_change_cannot_be_recorded(self):
        begin(self.root, 'unit'); self.write('source/a.py', 'changed during test')
        with self.assertRaises(RunError): record(self.root, 'unit', 'passed', 2, '.runtime/check.log')

    def test_record_requires_begin(self):
        with self.assertRaises(RunError): record(self.root, 'unit', 'passed', 2, '.runtime/check.log')

    def test_delta_includes_committed_staged_dirty_untracked_and_rename_both_sides(self):
        self.write('source/committed.py', 'new')
        self.git('add', 'source/committed.py'); self.git('commit', '-qm', 'commit')
        self.git('mv', 'source/a.py', 'source/renamed.py')
        self.write('source/new.py', 'new')
        self.write('tools/test.py', 'dirty')
        changes = delta_paths(self.root, self.base)
        for path in ['source/a.py', 'source/renamed.py', 'source/committed.py', 'source/new.py', 'tools/test.py']:
            self.assertIn(path, changes)

    def test_prompt_is_advisory_and_preserves_next_step(self):
        prompt = resume_prompt(self.root)
        self.assertIn('run focused check', prompt)
        self.assertIn('never authorizes replaying a write', prompt)

    def second_check(self):
        self.run['checks']['second'] = {'target': 'verify.test', 'kind': 'offline',
                                       'inputs': ['tools/test.py'], 'depends_on': ['unit']}
        self.save()

    def test_unchanged_failure_cannot_restart(self):
        self.receipt('failed')
        with self.assertRaises(RunError): begin(self.root, 'unit', 'try again')
        self.write('source/a.py', 'fixed')
        begin(self.root, 'unit')

    def test_unchanged_pass_requires_reverify_reason(self):
        self.receipt()
        with self.assertRaises(RunError): begin(self.root, 'unit')
        begin(self.root, 'unit', 'owner requested fresh verification')
        record(self.root, 'unit', 'passed', 2, '.runtime/check.log')
        receipt = json.loads((self.root / '.runtime/agent-runs/TEST/unit.json').read_text())
        self.assertIn('owner', receipt['reverify_reason'])

    def test_dependency_blocks_until_passed(self):
        self.second_check()
        with self.assertRaises(RunError): begin(self.root, 'second')
        self.receipt()
        begin(self.root, 'second')
        record(self.root, 'second', 'passed', 2, '.runtime/check.log')
        self.write('source/a.py', 'changed upstream only')
        self.assertEqual(summary(self.root)['checks']['second']['status'], 'blocked')
        self.receipt()
        self.assertEqual(summary(self.root)['checks']['second']['status'], 'stale')

    def test_upstream_changed_while_running_cannot_record(self):
        self.second_check(); self.receipt(); begin(self.root, 'second')
        self.write('source/a.py', 'changed')
        with self.assertRaises(RunError): record(self.root, 'second', 'passed', 2, '.runtime/check.log')

    def test_cycle_and_unknown_dependency_rejected(self):
        self.second_check()
        for dependencies in (['second'], ['unknown']):
            self.run['checks']['unit']['depends_on'] = dependencies; self.save()
            with self.assertRaises(RunError): resolve_run(self.root)


if __name__ == '__main__':
    unittest.main()
