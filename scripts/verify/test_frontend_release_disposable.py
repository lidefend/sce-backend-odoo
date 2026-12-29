"""Isolation and lifecycle safety for the local full-release carrier."""
import importlib.util
import json
import os
import multiprocessing
import time
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/dev'))
import frontend_release_disposable as runner


def browser_worker(common, workspace, release, crash=False):
    runner.ROOT = common / workspace
    runner.ROOT.mkdir()
    with patch.dict(os.environ, {'SC_DISPOSABLE_WAIT_SECONDS': '20'}):
        try:
            with runner.disposable_lease(common, workspace, 'a' * 40):
                with (common / 'events').open('a') as log:
                    print('start', workspace, file=log, flush=True)
                    if crash:
                        os._exit(7)
                    if not release.wait(15):
                        raise AssertionError('test barrier timed out')
                    print('end', workspace, file=log)
        except ValueError as exc:
            if str(exc) != 'browser wait cancelled':
                raise


class DisposableQueueTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.common = Path(folder.name)
        self.ctx = multiprocessing.get_context('spawn')

    def start_worker(self, name, crash=False):
        release = self.ctx.Event()
        process = self.ctx.Process(target=browser_worker, args=(self.common, name, release, crash))
        process.start()
        self.addCleanup(process.join, 20)
        self.addCleanup(release.set)
        return process, release

    def wait_for(self, owner, waiting):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            status = runner.inspect_queue(self.common)
            if ((status['holder'] or {}).get('purpose') == owner
                    and [r['purpose'] for r in status['waiting']] == waiting):
                return status
            time.sleep(0.04)
        self.fail(str(status))

    def test_three_workspaces_enter_fifo_with_one_writer(self):
        with patch.dict(os.environ, {'SC_DISPOSABLE_WAIT_SECONDS': '0'}):
            first, a = self.start_worker('a')
            self.wait_for('a', [])
            second, b = self.start_worker('b')
            self.wait_for('a', ['b'])
            third, c = self.start_worker('c')
            snapshot = self.wait_for('a', ['b', 'c'])
            self.assertEqual([r['position'] for r in snapshot['waiting']], [1, 2])
            self.assertIn('running_seconds', snapshot['holder'])
            with self.assertRaisesRegex(ValueError, 'timed out'):
                with runner.disposable_lease(self.common, 'fourth', 'd' * 40):
                    self.fail('another writer')
            a.set()
            self.wait_for('b', ['c'])
            b.set()
            self.wait_for('c', [])
            c.set()
            for worker in (first, second, third):
                worker.join(5)
                self.assertEqual(worker.exitcode, 0)
            self.assertEqual((self.common / 'events').read_text().splitlines(),
                             ['start a', 'end a', 'start b', 'end b', 'start c', 'end c'])
            self.wait_for(None, [])

    def test_only_self_can_cancel_wait_and_crash_reclaims_private_ticket(self):
        with runner.disposable_lease(self.common, 'owner', 'a' * 40):
            waiter, _ = self.start_worker('waiting')
            snapshot = self.wait_for('owner', ['waiting'])
            token = snapshot['waiting'][0]['ticket']
            for forbidden in (token, snapshot['holder']['ticket']):
                with self.assertRaisesRegex(ValueError, 'waiting ticket'):
                    runner.inspect_queue(self.common, forbidden)
            with patch.object(runner, 'ROOT', self.common / 'waiting'):
                runner.inspect_queue(self.common, token)
            waiter.join(5)
            self.assertEqual(waiter.exitcode, 0)
            self.wait_for('owner', [])
        crashed, _ = self.start_worker('crashed', crash=True)
        crashed.join(5)
        self.assertEqual(crashed.exitcode, 7)
        with runner.disposable_lease(self.common, 'next', 'b' * 40):
            self.wait_for('next', [])
        self.wait_for(None, [])

    def test_retained_project_is_visible_and_only_its_owner_can_recover(self):
        root = self.common / 'purchase'
        folder = root / '.runtime/frontend-release-disposable'
        folder.mkdir(parents=True)
        owner = folder / 'owner.json'
        metadata = dict(root=str(root), purpose='purchase', profile={'COMPOSE_PROJECT_NAME': 'shared',
                                                                   'private': 'not-for-display'})
        owner.write_text(json.dumps(metadata))
        (self.common / 'HEAD').touch()
        listing = f'worktree {root}\0HEAD abc\0\0'
        with patch.object(runner, 'command', return_value=subprocess.CompletedProcess([], 0, listing)), \
                patch.dict(os.environ, {'SC_DISPOSABLE_WAIT_SECONDS': '0'}):
            snapshot = runner.inspect_queue(self.common)
            self.assertEqual(snapshot['retained'][0]['project'], 'shared')
            self.assertNotIn('not-for-display', json.dumps(snapshot))
            with self.assertRaisesRegex(ValueError, 'timed out'):
                with runner.disposable_lease(self.common, 'approval', 'b' * 40, 'shared'):
                    self.fail('foreign retained project')
            rows = [dict(ticket='a', project='shared', root='/approval', purpose='approval'),
                    dict(ticket='b', project='shared', root=str(root), purpose='purchase')]
            self.assertEqual(runner.first_eligible(rows, snapshot['retained']), 'b')
            self.assertEqual(runner.first_eligible(rows, []), 'a')
            with patch.object(runner, 'ROOT', root):
                with runner.disposable_lease(self.common, 'purchase', 'a' * 40, 'shared'):
                    self.assertEqual(runner.inspect_queue(self.common)['holder']['root'], str(root))
            self.assertEqual(json.loads(owner.read_text()), metadata)

    def test_revalidate_before_provision(self):
        for reason in ('candidate', 'runtime profile'):
            heads = iter(['a' * 40, ('b' if reason == 'candidate' else 'a') * 40])

            def execute(args, env, **kwargs):
                value = str(self.common) if '--git-common-dir' in args else next(heads) if 'HEAD' in args else ''
                return subprocess.CompletedProcess(args, 0, value, '')

            with self.subTest(reason=reason), patch.object(runner, 'command', execute), \
                    patch.object(runner, 'resolve', side_effect=[{}, {'new': True}]), \
                    patch.object(runner, 'require_absent') as provision, \
                    self.assertRaisesRegex(ValueError, reason + ' changed'):
                runner.main()
            provision.assert_not_called()
            self.wait_for(None, [])


class DisposableReleaseTest(unittest.TestCase):
    def test_purchase_line_readbacks(self):
        # Import the exact verifier used after both reload and navigation back to the draft.
        subprocess.run(['node', '--input-type=module'], cwd=Path(__file__).parent,
                       check=True, text=True, input=r"""
import assert from 'node:assert/strict';
import test from 'node:test';
import { readLine } from './purchase_draft_browser_readback.mjs';

const first = { product: 1, unit: 1, qty: 3, price: 17, subtotal: 51, date: '2027-01-05 00:00:00' };
const row = (id, data) => ({
  id, product_id: [data.product, 'material'], product_uom: [data.unit, 'unit'],
  product_qty: data.qty, price_unit: data.price, price_subtotal: data.subtotal, date_planned: data.date,
});
const response = records => ({ ok: () => true, json: async () => ({ ok: true, data: { records } }) });

for (const existing of [false, true]) {
  const kind = existing ? 'existing' : 'empty';
  const expected = existing
    ? { product: 2, unit: 1, qty: 5, price: 11, subtotal: 55, date: '2027-02-02 01:00:00' }
    : { ...first, product: 2, date: '2027-02-01 00:00:00' };
  const draft = { comparison: { native_form: expected, product: 2, unit: 1,
    original: existing ? { id: 8, expected: first } : undefined } };
  const records = () => existing ? [row(9, expected), row(8, first)] : [row(9, expected)];
  const verify = (rows, id) => readLine(response(rows), draft, existing, id);
  test(kind + ' checks both reads regardless of row order', async () => {
    const id = await verify(records());
    assert.equal(id, 9);
    assert.equal(await verify(records().reverse(), id), id);
    await assert.rejects(verify(records(), 19), assert.AssertionError);
  });
  for (const index of existing ? [0, 1] : [0]) {
    for (const [key, value] of Object.entries({
      price_subtotal: 999, date_planned: '2030-01-01 00:00:00', product_id: 123, product_uom: 42,
      product_qty: 8, price_unit: 77, id: 0,
    })) {
      test(kind + ' rejects wrong ' + key + ' on row ' + index + ' at either read', async () => {
        const bad = records();
        bad[index][key] = value;
        await assert.rejects(verify(bad), assert.AssertionError);
        await assert.rejects(verify(bad, 9), assert.AssertionError);
      });
    }
  }
  test(kind + ' forbids extra or missing rows', async () => {
    await assert.rejects(verify(records().slice(0, -1)), assert.AssertionError);
    await assert.rejects(verify([...records(), row(25, first)]), assert.AssertionError);
    if (existing) {
      await assert.rejects(verify([row(9, expected), row(18, first)]), assert.AssertionError);
      await assert.rejects(verify([row(8, expected), row(8, first)]), assert.AssertionError);
    }
  });
}
""")

    def test_purchase_installation_preserves_install_inputs(self):
        with patch.object(runner, 'command') as invoke:
            for path in ['addons/smart_core/models/a.py', 'addons/smart_core/views/a.xml',
                         'addons/smart_core/handlers/__init__.py', 'addons/smart_core/__manifest__.py']:
                invoke.return_value.stdout = path
                with self.assertRaises(ValueError):
                    runner.check_purchase_installation('a', 'b', {})
            for after in ['def f(): return 2', 'def f(x): return x', 'import os', '@property\ndef f(): pass']:
                invoke.side_effect = [subprocess.CompletedProcess([], 0, stdout=x)
                                      for x in ['addons/smart_core/delivery/a.py', 'def f(): return 1', after]]
                if after == 'def f(): return 2':
                    runner.check_purchase_installation('a', 'b', {})
                else:
                    with self.assertRaises(ValueError):
                        runner.check_purchase_installation('a', 'b', {})

    def test_cache_version_is_runtime_only_in_contract_handler(self):
        path = 'addons/smart_core/handlers/ui_contract_v2.py'
        before = 'ASSEMBLED_CONTRACT_CACHE_VERSION = "ui-contract-v2-demand-driven-snapshot-v1"'
        after = before.replace('v1', 'v2')
        self.assertEqual(runner.runtime_declarations(before, path), runner.runtime_declarations(after, path))
        self.assertNotEqual(runner.runtime_declarations(before, 'other'), runner.runtime_declarations(after, 'other'))
        self.assertNotEqual(runner.runtime_declarations(before, path), runner.runtime_declarations('OTHER = 1', path))

    def test_retire_only_owned_stopped_purchase_replacements(self):
        env = dict(runner.resolve('disposable', purchase=True), SC_DISPOSABLE_PURPOSE='purchase',
                   CONFIRM_ACCEPTANCE_CARRIER_DISCARD='DISCARD_MANAGED_ACCEPTANCE_CARRIER')
        cid = 'a' * 64
        facts = f"/{env['BACKEND_ACCEPTANCE_NAME']}-rollback-{cid[:12]}|exited|sc-fe-local-purchase|odoo|{ROOT}"
        with patch.object(runner, 'command') as invoke:
            with self.assertRaises(ValueError):
                runner.discard_purchase_backups(dict(env, SC_DISPOSABLE_PURPOSE='release'))
            invoke.assert_not_called()
            for invalid in [facts.replace('exited', 'running'), facts + '/other',
                            facts.replace(cid[:12], '0' * 12), facts.replace('purchase|', 'other|')]:
                invoke.side_effect = [subprocess.CompletedProcess([], 0, stdout=value) for value in [cid, invalid]]
                with self.assertRaises(ValueError):
                    runner.discard_purchase_backups(env)
                self.assertFalse(any(call.args[0][:2] == ['docker', 'rm'] for call in invoke.call_args_list))
            invoke.side_effect = [subprocess.CompletedProcess([], 0, stdout=value) for value in [cid, facts, '']]
            runner.discard_purchase_backups(env)
            invoke.assert_called_with(['docker', 'rm', cid], env)

    def test_purchase_absence_retries_only_busy_ports_with_deadline(self):
        p = {'COMPOSE_PROJECT_NAME': 'sc-fe-local-purchase'}
        busy = OSError(runner.errno.EADDRINUSE, 'busy')
        with patch.object(runner, 'require_absent') as check, patch('local_test_runner.test_network', return_value=None), \
                patch.object(runner.time, 'sleep') as sleep:
            check.side_effect = [busy, None]
            self.assertTrue(runner.wait_purchase_absent(p, {}))
            sleep.assert_called_once()
            check.side_effect = busy
            with patch.object(runner.time, 'monotonic', side_effect=[0, 76]), self.assertRaises(OSError):
                runner.wait_purchase_absent(p, {})
            check.side_effect = ValueError('volume remains')
            with self.assertRaises(ValueError):
                runner.wait_purchase_absent(p, {})
            sleep.assert_called_once()

    def test_purchase_requires_disposable_database_and_excludes_probe(self):
        with self.assertRaises(ValueError):
            runner.main(probe=True, purchase=True)
        with patch.object(runner, 'command') as invoke:
            for profile, db in [('local', 'sc_frontend_acceptance'), ('disposable', 'another')]:
                with self.assertRaises(ValueError):
                    runner.purchase_draft(dict(SC_ACCEPTANCE_RUNTIME_PROFILE=profile, DB_NAME=db))
            invoke.assert_not_called()
            invoke.return_value.returncode = 0
            invoke.return_value.stdout = 'FE_PURCHASE_DRAFT={"id":1,"name":"P1"}'
            purchase = runner.resolve('disposable', purchase=True)
            regular = runner.resolve('disposable')
            for key in ('DB_DATA', 'ODOO_DATA', 'REDIS_DATA', 'COMPOSE_PROJECT_NAME',
                        'SC_ACCEPTANCE_CREDENTIAL_CONTAINER', 'SC_ACCEPTANCE_BASE_ENV_FILE',
                        'FRONTEND_ACCEPTANCE_PORT', 'BACKEND_ACCEPTANCE_PORT', 'ODOO_PORT'):
                self.assertNotEqual(purchase[key], regular[key])
            runner.purchase_draft(dict(purchase, SC_DISPOSABLE_PURPOSE='purchase'))
            self.assertEqual(invoke.call_args.args[0], ['node', 'scripts/verify/purchase_draft_browser.mjs'])
            self.assertEqual(sum(c.args[1].get('SC_DISPOSABLE_PURCHASE') == '1'
                                 for c in invoke.call_args_list), 1)

    def test_business_failures_preserve_independent_draft_check_and_fail_closed(self):
        profile = dict(runner.resolve('disposable', purchase=True), SC_DISPOSABLE_PURPOSE='purchase',
                       SC_FE_STD_02='1')
        for failed in ('primary', 'approval', 'seeded', None):
            with self.subTest(failed=failed), patch.object(runner, 'command') as invoke, \
                    patch.object(runner, 'business_decisions', return_value=int(failed == 'approval')):
                def execute(args, env, **_):
                    if args[0] == 'node':
                        stage = 'primary' if 'business_closure' in args[1] else 'seeded'
                        return subprocess.CompletedProcess(args, int(stage == failed))
                    return subprocess.CompletedProcess(args, 0, 'FE_PURCHASE_DRAFT={"id":1}\nFE_BUSINESS={"unit":1}')
                invoke.side_effect = execute
                self.assertEqual(runner.purchase_draft(profile), int(failed is not None))
                self.assertEqual([call.args[0][1] for call in invoke.call_args_list if call.args[0][0] == 'node'],
                                 ['scripts/verify/business_closure_browser.mjs', 'scripts/verify/purchase_draft_browser.mjs'])

    def test_joint_scope_runs_only_the_paired_browser_and_propagates_failure(self):
        profile = dict(runner.resolve('disposable', purchase=True), SC_DISPOSABLE_PURPOSE='purchase',
                       SC_FE_STD_02='1', FE_JOINT_ONLY='1')
        for status in (0, 1):
            with self.subTest(status=status), patch.object(runner, 'command') as invoke, patch.object(runner, 'business_decisions') as review:
                def execute(args, env, **_):
                    if args[0] == 'node':
                        self.assertEqual(env.get('FE_JOINT_ONLY'), '1')
                        return subprocess.CompletedProcess(args, status)
                    return subprocess.CompletedProcess(args, 0, 'FE_PURCHASE_DRAFT={"id":1}\nFE_BUSINESS={"unit":1}')
                invoke.side_effect = execute
                self.assertEqual(runner.purchase_draft(profile), status)
                self.assertEqual([c.args[0][1] for c in invoke.call_args_list if c.args[0][0] == 'node'],
                                 ['scripts/verify/business_closure_browser.mjs'])
                review.assert_not_called()

    def test_display_scope_still_runs_seeded_drafts_and_propagates_failure(self):
        profile = dict(runner.resolve('disposable', purchase=True), SC_DISPOSABLE_PURPOSE='purchase',
                       SC_FE_STD_02='1', FE_DISPLAY_ONLY='1')
        with patch.object(runner, 'command') as invoke, patch.object(runner, 'business_decisions') as review:
            def execute(args, env, **_):
                if args[0] == 'node':
                    return subprocess.CompletedProcess(args, int('business_closure' in args[1]))
                return subprocess.CompletedProcess(args, 0, 'FE_PURCHASE_DRAFT={"id":1}\nFE_BUSINESS={"unit":1}')
            invoke.side_effect = execute
            self.assertEqual(runner.purchase_draft(profile), 1)
            self.assertEqual([c.args[0][1] for c in invoke.call_args_list if c.args[0][0] == 'node'],
                             ['scripts/verify/business_closure_browser.mjs', 'scripts/verify/purchase_draft_browser.mjs'])
            review.assert_not_called()

    def test_approval_requires_two_independent_owned_samples(self):
        rows = [dict(id=i, login=f'fixture_role_pending_{i}') for i in (1, 2)]
        with patch.object(runner, 'command') as invoke:
            invoke.return_value.returncode = 0
            for bad in [[], rows[:1], rows[:1] * 2, [rows[0], dict(rows[1], login='admin')]]:
                invoke.return_value.stdout = 'FE_DECISIONS=' + json.dumps(bad)
                with self.assertRaises(ValueError):
                    runner.business_decisions({})
            self.assertTrue(all(call.args[0][0] == 'make' for call in invoke.call_args_list))
            invoke.return_value.stdout = 'FE_DECISIONS=' + json.dumps(rows)
            self.assertEqual(runner.business_decisions({}), 0)
            self.assertEqual(json.loads(invoke.call_args.args[1]['FE_DECISIONS']), rows)

    def test_cpu_profile_is_bounded_to_failure_probe_and_preserves_isolation(self):
        with patch.dict(os.environ, {'DELIVERY_HARDENING_CPU_PROFILE': 'settlement_detail',
                                     'DB_PASSWORD': 'untrusted', 'FRONTEND_URL': 'untrusted'}, clear=True):
            self.assertEqual(runner.isolated_environment(True),
                             {'DELIVERY_HARDENING_CPU_PROFILE': 'settlement_detail'})
            with self.assertRaisesRegex(ValueError, 'failure-probe'):
                runner.isolated_environment(False)
            os.environ['DELIVERY_HARDENING_CPU_PROFILE'] = '../../untrusted'
            with self.assertRaises(ValueError):
                runner.isolated_environment(True)

    def test_purchase_and_approval_build_once_before_provision_and_backend(self):
        for mode in ('purchase', 'approval'):
            for scenario in ('fresh', 'retained', 'failed_build'):
                with self.subTest(mode=mode, scenario=scenario), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    profile = runner.resolve('disposable', purchase=True)
                    credential = root / 'purchase.env'
                    frontend = root / 'frontend.pid'
                    profile.update(SC_ACCEPTANCE_BASE_ENV_FILE=str(credential),
                                   FRONTEND_ACCEPTANCE_PIDFILE=str(frontend))
                    calls = []

                    def execute(args, env, **kwargs):
                        output = ''
                        if args[:3] == ['git', 'rev-parse', 'HEAD']:
                            output = 'a' * 40
                        elif '--git-common-dir' in args:
                            output = str(root)
                        elif args[0] == 'make':
                            target = args[-1]
                            calls.append(target)
                            if target == 'frontend.acceptance.release.build':
                                self.assertEqual(env['ENV_FILE'], str(credential))
                                self.assertEqual(env['DB_NAME'], 'sc_frontend_acceptance')
                                if scenario == 'failed_build':
                                    raise subprocess.CalledProcessError(1, args)
                            if target == 'acceptance.frontend.fixture':
                                output = 'FE_PURCHASE_DRAFT={}\n'
                        elif args[0] == 'node':
                            calls.append(args[1])
                        return subprocess.CompletedProcess(args, 0, output, '')

                    reuse = scenario == 'retained'

                    def network(project, env, *, create=False):
                        if create:
                            calls.append('create network')
                        return 'owned' if reuse or create else None

                    if reuse:
                        runner.write_credentials(credential, 'a' * 40)
                        owner = dict(root=str(runner.ROOT), profile=profile, purpose=mode, head='a' * 40,
                                     provisioned=True, bridge='owned',
                                     credential_sha256=runner.hashlib.sha256(credential.read_bytes()).hexdigest())
                        (root / 'owner.json').write_text(json.dumps(owner))
                        frontend.touch()
                    with patch.dict(os.environ, {'SC_FE_STD_02': ''}), \
                            patch.object(runner, 'STATE', root), patch.object(runner, 'resolve', return_value=profile), \
                            patch.object(runner, 'command', execute), patch.object(runner, 'require_absent'), \
                            patch.object(runner, 'check_purchase_installation'), \
                            patch.object(runner, 'discard_purchase_backups'), \
                            patch.object(runner, 'wait_purchase_absent', return_value=True), \
                            patch('local_test_runner.test_network', side_effect=network):
                        if scenario == 'failed_build':
                            with self.assertRaises(subprocess.CalledProcessError):
                                runner.main(**{mode: True})
                            self.assertEqual(calls, ['frontend.acceptance.release.build'])
                        else:
                            self.assertEqual(runner.main(**{mode: True}), 0)
                            expected = ['frontend.acceptance.down'] if reuse else []
                            expected.append('frontend.acceptance.release.build')
                            if not reuse:
                                expected.extend(['create network', 'acceptance.runtime.carrier.provision'])
                            expected.extend(['acceptance.runtime.preflight', 'backend.acceptance.up'])
                            if mode == 'purchase':
                                expected.append('acceptance.frontend.fixture')
                            expected.extend(['frontend.acceptance.up', 'frontend.acceptance.health'])
                            expected.append('scripts/verify/approval_workspace_browser.mjs' if mode == 'approval'
                                            else 'scripts/verify/purchase_draft_browser.mjs')
                            expected.extend(['frontend.acceptance.down', 'backend.acceptance.down',
                                             'acceptance.runtime.carrier.discard'])
                            self.assertEqual(calls, expected)
                    receipt = json.loads((root / (mode + '.json')).read_text())
                    failed = scenario == 'failed_build'
                    self.assertEqual((root / 'owner.json').exists(), failed)
                    self.assertEqual(receipt[mode + '_status'], int(failed))
                    self.assertEqual(receipt['resources_absent'], not failed)
                    self.assertEqual([item['status'] for item in receipt['cleanup']], [] if failed else [0, 0, 0])

    def test_approval_workspace_isolated_and_not_release_evidence(self):
        plan = subprocess.check_output(['make', '-n', 'verify.frontend.approval_workspace.browser'],
                                       cwd=ROOT, text=True)
        self.assertIn('frontend_release_disposable.py --approval', plan)
        self.assertNotIn('verify.frontend.release.local', plan)
        self.assertNotIn('--purchase-draft', plan)
        with patch.object(runner, 'command') as invoke:
            for profile in (runner.resolve('local'), runner.resolve('disposable'), runner.resolve('disposable', purchase=True)):
                with self.assertRaises(ValueError):
                    runner.approval_workspace(profile)
            invoke.assert_not_called()
            runner.approval_workspace(dict(runner.resolve('disposable', purchase=True), SC_DISPOSABLE_PURPOSE='purchase'))
            self.assertEqual(invoke.call_args.args[0], ['node', 'scripts/verify/approval_workspace_browser.mjs'])
            self.assertFalse(any('verify.frontend.release.local' in c.args[0] for c in invoke.call_args_list))
        subprocess.run(['node', '--check', 'scripts/verify/approval_workspace_browser.mjs'], cwd=ROOT, check=True)
        subprocess.run(['bash', '-n', 'scripts/test/frontend_productization_fixture.sh'], cwd=ROOT, check=True)
        fixture = ROOT / 'scripts/test/approval_workspace_fixture.py'
        compile(fixture.read_text(), str(fixture), 'exec')

    def test_queue_commands_never_start_a_browser_or_release(self):
        status = subprocess.check_output(["make", "-n", "verify.acceptance.disposable.status"],
                                         cwd=ROOT, text=True)
        cancel = subprocess.check_output(["make", "-n", "verify.acceptance.disposable.cancel"],
                                         cwd=ROOT, text=True)
        self.assertIn("frontend_release_disposable.py --status", status)
        self.assertIn("frontend_release_disposable.py --cancel", cancel)
        for plan in (status, cancel):
            self.assertNotIn("--purchase-draft", plan)
            self.assertNotIn("acceptance.runtime.carrier.provision", plan)
            self.assertNotIn("verify.frontend.release.local", plan)

    def test_purchase_entry_is_separate_from_full_release(self):
        plan = subprocess.check_output(["make", "-n", "verify.frontend.purchase_draft.browser"],
                                       cwd=ROOT, text=True)
        self.assertIn("frontend_release_disposable.py --purchase-draft", plan)
        self.assertNotIn("verify.frontend.release.local", plan)

    def test_make_accepts_disposable_profile_before_runtime(self):
        result = subprocess.run(["make", "-n", "acceptance.runtime.carrier.provision",
                                 "SC_ACCEPTANCE_RUNTIME_PROFILE=disposable"],
                                cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_resources_do_not_alias_registered_persistent_profiles(self):
        disposable = runner.resolve('disposable')
        for name in ('local', 'candidate'):
            other = runner.resolve(name)
            for key in ('COMPOSE_PROJECT_NAME', 'DB_DATA', 'REDIS_DATA', 'ODOO_DATA',
                        'BACKEND_ACCEPTANCE_NAME', 'SC_ACCEPTANCE_CREDENTIAL_CONTAINER',
                        'ODOO_PORT', 'BACKEND_ACCEPTANCE_PORT', 'FRONTEND_ACCEPTANCE_PORT',
                        'FRONTEND_ACCEPTANCE_PIDFILE', 'SC_ACCEPTANCE_BASE_ENV_FILE'):
                self.assertNotEqual(disposable[key], other[key], key)
        self.assertEqual(disposable['ODOO_DBFILTER'], '^sc_frontend_acceptance$')
        self.assertTrue(disposable['SC_ACCEPTANCE_BASE_ENV_FILE'].startswith(str(ROOT / '.runtime/')))

    def test_credentials_are_private_fresh_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'release.env'
            first = runner.write_credentials(path, 'a' * 40)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                runner.write_credentials(path, 'b' * 40)
            self.assertIn('SC_SOURCE_REVISION=' + 'a' * 40, path.read_text())
            second = runner.write_credentials(Path(directory) / 'other.env', 'a' * 40)
            self.assertNotEqual(first['DB_PASSWORD'], second['DB_PASSWORD'])

    def test_existing_project_is_rejected_before_resource_mutation(self):
        calls = []
        def execute(args, env, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, 'existing-container\n', '')
        with patch.object(runner, 'command', execute):
            with self.assertRaisesRegex(ValueError, 'already exists'):
                runner.require_absent(runner.resolve('disposable'), {})
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:3], ['docker', 'ps', '-aq'])

    def test_offline_checkpoint_reuses_only_matching_head_and_success(self):
        with tempfile.TemporaryDirectory() as directory:
            calls = []
            current = ['a' * 40]
            def execute(args, env, **kwargs):
                if args[:3] == ['git', 'rev-parse', 'HEAD']:
                    return subprocess.CompletedProcess(args, 0, current[0], '')
                if args[0] == 'git':
                    return subprocess.CompletedProcess(args, 0, '', '')
                calls.append(args)
                return subprocess.CompletedProcess(args, 0, '', '')
            with patch.object(runner, 'STATE', Path(directory)), patch.object(runner, 'command', execute), \
                 patch.dict(os.environ, {'SC_ACCEPTANCE_RUNTIME_PROFILE': 'disposable'}):
                self.assertEqual(runner.offline_stage('unit', ['make', 'unit']), 0)
                self.assertEqual(runner.offline_stage('unit', ['make', 'unit']), 0)
                self.assertEqual(len(calls), 1)
                current[0] = 'b' * 40
                self.assertEqual(runner.offline_stage('unit', ['make', 'unit']), 0)
                self.assertEqual(len(calls), 2)
                with self.assertRaises(ValueError):
                    runner.offline_stage('browser', ['make', 'browser'])

    def test_failure_retains_environment_and_records_failed_release(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = runner.resolve('disposable')
            profile['SC_ACCEPTANCE_BASE_ENV_FILE'] = str(root / 'release.env')
            calls = []
            release_status = [9]
            def execute(args, env, **kwargs):
                calls.append(args)
                output = ''
                if args[:3] == ['git', 'rev-parse', 'HEAD']:
                    output = 'a' * 40
                elif '--git-common-dir' in args:
                    output = str(root)
                status = release_status[0] if 'verify.frontend.release.local' in args else 0
                return subprocess.CompletedProcess(args, status, output, '')
            with patch.object(runner, 'STATE', root), patch.object(runner, 'resolve', return_value=profile), \
                 patch.object(runner, 'command', execute), patch.object(runner, 'require_absent'):
                self.assertEqual(runner.main(), 9)
            import json
            receipt = json.loads((root / 'receipt.json').read_text())
            self.assertEqual(receipt['release_status'], 9)
            self.assertFalse(receipt['resources_absent'])
            self.assertTrue((root / 'release.env').exists())
            self.assertTrue((root / 'owner.json').exists())
            self.assertEqual(receipt['cleanup'], [])
            self.assertFalse(any('acceptance.runtime.carrier.discard' in call for call in calls))
            self.assertFalse(any('acceptance.frontend.fixture_orm' in call for call in calls))
            calls.clear()
            with patch.object(runner, 'STATE', root), patch.object(runner, 'resolve', return_value=profile), \
                 patch.object(runner, 'command', execute), patch.object(runner, 'require_absent'):
                self.assertEqual(runner.main(), 9)
                self.assertFalse(any('acceptance.runtime.carrier.provision' in call for call in calls))
                release_status[0] = 0
                self.assertEqual(runner.main(), 0)
            self.assertTrue(any('acceptance.frontend.fixture_orm' in call for call in calls))
            self.assertTrue(any('acceptance.runtime.carrier.discard' in call for call in calls))
            self.assertFalse((root / 'release.env').exists())
            self.assertFalse((root / 'owner.json').exists())



if __name__ == '__main__':
    unittest.main()
