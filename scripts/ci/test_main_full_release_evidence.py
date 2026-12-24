#!/usr/bin/env python3
"""Real operator CLI against a bounded GitHub transport fixture, no DB/writes."""
from __future__ import annotations
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ci import backend_suite_plan as plans
from scripts.ci import backend_test_receipt as receipts
from scripts.ci import main_full_release_dispatch as dispatch
from scripts.ci import owned_logic_validation_plan as owned_plan
from scripts.ci import product_fact_closure_evidence as product_fact
from scripts.ci.main_full_release_evidence import REQUIRED_JOBS
from scripts.ci.release_condition import build_condition


def encoded(value):
    return json.dumps(value, sort_keys=True).encode()


def owned_logic_plan(channel, head):
    return owned_plan.build_plan(
        base=head,
        head=head,
        channel=channel,
        root=ROOT,
    )


class Fixture:
    def __init__(self):
        self.head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
        self.tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=ROOT, text=True).strip()
        self.data, self.runs, self.jobs, self.artifacts, self.views = {}, {}, {}, {}, {}
        self.extra_runs = {}
        self.now = datetime.now(timezone.utc)
        self.start = (self.now - timedelta(minutes=2)).isoformat()
        self.end = (self.now + timedelta(minutes=2)).isoformat()
        self.manifest = dict(schema_version=dispatch.SCHEMA, repository=dispatch.REPOSITORY,
            expected_main=self.head, expected_tree=self.tree, event='workflow_dispatch', head_branch='main',
            release_condition_kind='operator_full_audit', dispatched_at=self.start, workflows=[])
        for i, name in enumerate(dispatch.WORKFLOWS, 101):
            r = dict(id=i, run_attempt=1, head_sha=self.head, head_branch='main', event='workflow_dispatch',
                     path='.github/workflows/'+name, status='completed', conclusion='success',
                     repository={'full_name':dispatch.REPOSITORY}, head_repository={'full_name':dispatch.REPOSITORY},
                     created_at=self.start)
            self.runs[name] = r
            view = dict(databaseId=i, attempt=1, headSha=self.head, headBranch='main', event='workflow_dispatch',
                        status='completed', conclusion='success', url=f'https://github.com/{dispatch.REPOSITORY}/actions/runs/{i}',
                        workflowName=name[:-4])
            self.views[str(i)] = view
            self.manifest['workflows'].append(dispatch.normalize_run(view, name, self.head))
            self.jobs[name] = []; self.artifacts[name] = []
            for job in sorted(REQUIRED_JOBS[name]):self.job(name, job)
        professional = self.runs['professional_quality_gate.yml']
        self.artifact(
            'professional_quality_gate.yml',
            f"owned-logic-backend-{professional['id']}-1-{self.head}",
            {
                'owned-logic-backend-plan.json': encoded(
                    owned_logic_plan('backend', self.head)
                ),
                'owned-logic-tooling-plan.json': encoded(
                    owned_logic_plan('tooling', self.head)
                ),
            },
        )
        fact_database = 'sc_test_0123456789ab_0123456789ab'
        fact_identity = product_fact.identity()
        fact_case = fact_identity['case']
        (
            fact_configuration_scope,
            fact_native_field_scope,
            fact_scope_sha256,
        ) = product_fact.scope_identity(None, None)
        fact_log = (
            '2026-12-06 08:00:00,000 1 INFO '
            f'{fact_database} odoo.addons.'
            'smart_construction_core.tests.'
            'test_scenario_direct_entry_initialization: '
            'Starting TestScenarioDirectInitialization.'
            'test_installed_database_facts_match_contract ...\n'
            '2026-12-06 08:00:01,000 1 INFO '
            f'{fact_database} odoo.tests.result: '
            '0 failed, 0 error(s) of 1 tests '
            f"when loading database '{fact_database}'\n"
            'CONFIG_FACT_ALIGNMENT='
            + json.dumps({
                'centers': 1,
                'database': fact_database,
                'direct_menus': 1,
                'installed_module': fact_identity['module'],
                'obligations': fact_identity['obligations'],
                'published_snapshot_checked': False,
                'release_verification': 'release',
                'result': 'matched',
                'roles': 19,
                'scenario_entries': 1,
                'scenarios': 1,
                'scope_sha256': fact_scope_sha256,
                'enterprise_settings_checks': {
                    'blocking_policy': True,
                    'default_business_scope': True,
                    'default_scene_renderability': True,
                    'enterprise_profile_maintenance': True,
                    'enterprise_settings_entries': True,
                    'no_employee_auto_create': True,
                    'project_initiation_after_role_assignment': True,
                    'request_reuse': True,
                    'system_user_role_approval': True,
                    'system_user_role_batch_limit': True,
                    'system_user_role_creation': True,
                    'system_user_role_import': True,
                },
            }, sort_keys=True)
            + '\n'
        ).encode()
        fact_receipt = {
            'attempt_database': fact_database,
            'cases': [fact_case],
            'cleanup': 'removed_exact_carrier',
            'count': 1,
            'dirty': '',
            'execution_order': [fact_case],
            'fresh_database': True,
            'head': self.head,
            'image_unchanged': True,
            'log_sha256': hashlib.sha256(fact_log).hexdigest(),
            'module': fact_identity['module'],
            'template_module': fact_identity['template_module'],
            'process_status': 0,
            'profile_unchanged': True,
            'schema': 'local-test-execution/v1',
            'scope_sha256': fact_scope_sha256,
            'source_unchanged': True,
            'status': 'passed',
            'tags': fact_identity['tag'],
            'test_surface_unchanged': True,
            'guard_status': 0,
            'configuration_fact_scope': fact_configuration_scope,
            'native_field_scope': fact_native_field_scope,
        }
        self.artifact(
            'professional_quality_gate.yml',
            f"product-fact-closure-{professional['id']}-1-{self.head}",
            {
                'receipt.json': encoded(fact_receipt),
                'execution.log': fact_log,
            },
        )
        frontend = self.runs['frontend_release_gate.yml']
        self.artifact(
            'frontend_release_gate.yml',
            f"owned-logic-frontend-{frontend['id']}-1-{self.head}",
            {
                'owned-logic-frontend-plan.json': encoded(
                    owned_logic_plan('frontend', self.head)
                ),
            },
        )
        condition=build_condition([r for n,r in self.runs.items() if n!='release_candidate_gate.yml'],repository=dispatch.REPOSITORY,
            head_sha=self.head,tree=self.tree,event='workflow_dispatch',head_branch='main',workflow_dispatch_producer='workflow_dispatch',schedule_slot=None,current_main=self.head)
        release_run = self.runs['release_candidate_gate.yml']
        self.artifact(
            'release_candidate_gate.yml',
            f"release-condition-{release_run['id']}-1-{self.head}",
            {'release-condition.json': encoded(condition)},
        )

    def job(self, workflow, name):
        run=self.runs[workflow];job=dict(id=1000+sum(len(x) for x in self.jobs.values()),name=name,run_id=run['id'],run_attempt=1,
            head_sha=self.head,status='completed',conclusion='success',started_at=self.start,completed_at=self.end)
        steps=[]
        if name=='professional_quality_checks':
            steps=[
                dict(name='Run early static quality owners', conclusion='success'),
            ]
        elif name=='owned_logic_checks':
            steps=[
                dict(name='Execute owned-logic tooling and backend baseline', conclusion='success'),
                dict(name='Execute product fact closure', conclusion='success'),
            ]
        elif name=='frontend_release_gate':
            steps=[
                dict(name='Execute owned-logic frontend baseline', conclusion='success'),
                dict(name='Run mainline frontend build', conclusion='success'),
            ]
        job['steps']=steps
        self.jobs[workflow].append(job)

    def artifact(self, workflow, name, members):
        run=self.runs[workflow];aid=2000+sum(len(x) for x in self.artifacts.values());stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
            for path,raw in members.items():z.writestr(path,raw)
        raw=stream.getvalue();self.data[f'actions/artifacts/{aid}/zip']=raw
        self.artifacts[workflow].append(dict(id=aid,name=name,expired=False,created_at=self.now.isoformat(),
            workflow_run={'id':run['id'],'head_sha':self.head},digest='sha256:'+hashlib.sha256(raw).hexdigest()))

    def change_artifact(self, workflow, starts, member, mutate):
        artifact=next(a for a in self.artifacts[workflow] if a['name'].startswith(starts))
        key=f"actions/artifacts/{artifact['id']}/zip"
        members=receipts.archive_members(self.data[key]);value=json.loads(members[member]);mutate(value)
        members[member]=encoded(value);stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
            for name,data in members.items():archive.writestr(name,data)
        self.data[key]=stream.getvalue();artifact['digest']='sha256:'+hashlib.sha256(stream.getvalue()).hexdigest()

    def change_artifact_bytes(self, workflow, starts, member, mutate):
        artifact=next(a for a in self.artifacts[workflow] if a['name'].startswith(starts))
        key=f"actions/artifacts/{artifact['id']}/zip"
        members=receipts.archive_members(self.data[key])
        members[member]=mutate(members[member])
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
            for name,data in members.items():archive.writestr(name,data)
        self.data[key]=stream.getvalue()
        artifact['digest']='sha256:'+hashlib.sha256(stream.getvalue()).hexdigest()

    def change_log(self, workflow, starts, mutate):
        artifact=next(a for a in self.artifacts[workflow] if a['name'].startswith(starts))
        key=f"actions/artifacts/{artifact['id']}/zip"
        members=receipts.archive_members(self.data[key])
        log=mutate(members['execution.log'])
        receipt=json.loads(members['receipt.json'])
        receipt['log_sha256']=hashlib.sha256(log).hexdigest()
        members['execution.log']=log
        members['receipt.json']=encoded(receipt)
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
            for name,data in members.items():archive.writestr(name,data)
        self.data[key]=stream.getvalue()
        artifact['digest']='sha256:'+hashlib.sha256(stream.getvalue()).hexdigest()

    def remove_step(self, workflow, job_name, step_name):
        job=next(row for row in self.jobs[workflow] if row['name']==job_name)
        job['steps']=[row for row in job['steps'] if row.get('name')!=step_name]

    def responses(self):
        data=dict(self.data)
        for name,run in self.runs.items():
            rid=run['id'];data[f'actions/runs/{rid}']=encoded(run)
            data[f"actions/workflows/{name}/runs?head_sha={self.head}&per_page=100&page=1"]=encoded({'total_count':1+len(self.extra_runs.get(name,[])),'workflow_runs':[run,*self.extra_runs.get(name,[])]})
            data[f'actions/runs/{rid}/attempts/1/jobs?per_page=100&page=1']=encoded({'total_count':len(self.jobs[name]),'jobs':self.jobs[name]})
            data[f'actions/runs/{rid}/artifacts?per_page=100&page=1']=encoded({'total_count':len(self.artifacts[name]),'artifacts':self.artifacts[name]})
        return data


TRANSPORT = '''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
root=Path(os.environ['QUAL_FIXTURE']);args=sys.argv[1:]
with (root/'calls').open('a') as f:f.write(json.dumps([Path(sys.argv[0]).name,*args])+'\\n')
if os.environ.get('QUAL_PROGRAM',Path(sys.argv[0]).name)=='git':
 if args==['ls-remote','origin','refs/heads/main']:
  seen=(root/'ref-seen').exists();(root/'ref-seen').touch();print((os.environ['QUAL_OTHER'] if seen and os.environ.get('QUAL_ADVANCE') else os.environ['QUAL_HEAD'])+'\\trefs/heads/main')
 else:os.execv(os.environ['QUAL_REAL_GIT'],[os.environ['QUAL_REAL_GIT'],*args])
elif args[:2]==['repo','view']:print('lidefend/sce-backend-odoo')
elif args[:2]==['run','view']:
 row=json.loads((root/('view-'+args[2])).read_text())
 if os.environ.get('QUAL_PENDING') and args[2]=='101' and not (root/'pending-seen').exists():
  (root/'pending-seen').touch();row.update(status='in_progress',conclusion='')
 print(json.dumps(row))
elif args[0]=='api':
 key=args[-1].removeprefix('repos/lidefend/sce-backend-odoo/');index=json.loads((root/'index').read_text());sys.stdout.buffer.write((root/index[key]).read_bytes())
else:raise SystemExit('unexpected transport request')
'''


class OperatorCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Qualify a real clean checkout containing the current implementation.
        # Only GitHub transport is simulated; HEAD/tree/status use real Git.
        global ROOT
        original = ROOT
        temporary = tempfile.TemporaryDirectory(prefix='qualification-source-')
        cls.addClassCleanup(temporary.cleanup)
        checkout = Path(temporary.name) / 'repo'
        subprocess.run(['git', 'clone', '--quiet', '--shared', '--no-checkout', str(original), str(checkout)], check=True)
        subprocess.run(['git', '-C', str(checkout), 'checkout', '--quiet', '--detach', 'HEAD'], check=True)
        delta = subprocess.check_output(['git', 'diff', '--binary', 'HEAD'], cwd=original)
        if delta:
            subprocess.run(['git', 'apply', '--binary'], cwd=checkout, input=delta, check=True)
        untracked = subprocess.check_output(
            ['git', 'ls-files', '--others', '--exclude-standard'],
            cwd=original,
            text=True,
        ).splitlines()
        for relative in untracked:
            source = original / relative
            target = checkout / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        if delta or untracked:
            subprocess.run(['git', 'add', '-A'], cwd=checkout, check=True)
            subprocess.run(['git', '-c', 'user.name=Qualification fixture', '-c', 'user.email=fixture@example.invalid',
                            'commit', '-qm', 'current qualification implementation'], cwd=checkout, check=True)
        old_impact_root = plans.impact.ROOT
        def restore():
            global ROOT
            ROOT = original
            plans.impact.ROOT = old_impact_root
        cls.addClassCleanup(restore)
        ROOT = checkout
        plans.impact.ROOT = checkout
        cls.fixture=Fixture()

    def execute(self, mutate=None, *, advance=False, pending=False, mode='verify'):
        fixture=copy.deepcopy(self.fixture)
        if mutate:mutate(fixture)
        with tempfile.TemporaryDirectory(prefix='qualification-cli-') as tmp:
            root=Path(tmp);bindir=root/'bin';bindir.mkdir();index={}
            calls_file = root / 'calls'
            calls_file.write_text('', encoding='utf-8')
            for i,(key,value) in enumerate(fixture.responses().items()):
                name=f'response-{i}';(root/name).write_bytes(value);index[key]=name
            (root/'index').write_bytes(encoded(index))
            for rid,row in fixture.views.items():(root/('view-'+rid)).write_bytes(encoded(row))
            for name in ('git','gh'):
                p=bindir/name;p.write_text(TRANSPORT);p.chmod(0o755)
            (root/'transport.py').write_text(TRANSPORT)
            (bindir/'git').write_text('#!/bin/sh\nif [ \"$1\" = ls-remote ]; then\n  QUAL_PROGRAM=git exec python3 \"$QUAL_FIXTURE/transport.py\" \"$@\"\nfi\nexec \"$QUAL_REAL_GIT\" \"$@\"\n')
            manifest=root/'manifest.json';manifest.write_bytes(encoded(fixture.manifest))
            env=dict(os.environ,PATH=str(bindir)+os.pathsep+os.environ['PATH'],QUAL_FIXTURE=str(root),QUAL_HEAD=fixture.head,
                     QUAL_OTHER='f'*40,QUAL_REAL_GIT=shutil.which('git'),QUAL_ADVANCE='1' if advance else '',QUAL_PENDING='1' if pending else '')
            p=subprocess.run([sys.executable,str(ROOT/'scripts/ci/main_full_release_dispatch.py'),mode,'--expected-main',fixture.head,
                              '--manifest',str(manifest),*(['--wait-seconds','2' if pending else '0'] if mode=='verify' else []),'--poll-seconds','0.01'],cwd=ROOT,env=env,text=True,capture_output=True,timeout=120)
            print(p.stdout, end='')
            if p.stderr:
                print(p.stderr, end='', file=sys.stderr)
            return p.returncode,p.stdout,json.loads(manifest.read_bytes()),calls_file.read_text()

    def test_local_checkout_identity_and_cleanliness_guard_both_entrypoints(self):
        original = self.fixture.head
        # A distinct real clean commit, retaining the same tree, must be refused.
        other = subprocess.check_output(['git', '-c', 'user.name=Qualification fixture',
            '-c', 'user.email=fixture@example.invalid', 'commit-tree', self.fixture.tree,
            '-p', original, '-m', 'different clean checkout'], cwd=ROOT, text=True).strip()
        try:
            subprocess.run(['git', 'checkout', '--quiet', '--detach', other], cwd=ROOT, check=True)
            self.assertEqual(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT), b'')
            for mode in ('verify', 'dispatch'):
                with self.subTest(mode=mode, mismatch='head'):
                    code,text,result,calls=self.execute(mode=mode)
                    self.assertNotEqual(code,0,text);self.assertIn('local HEAD does not match',text)
                    self.assertNotIn('verified_at',result);self.assertNotIn('"workflow", "run"',calls)
        finally:
            subprocess.run(['git', 'checkout', '--quiet', '--detach', original], cwd=ROOT, check=True)
        dirty = ROOT / 'qualification-untracked-negative.txt'
        try:
            dirty.write_text('uncommitted source must not qualify')
            for mode in ('verify', 'dispatch'):
                with self.subTest(mode=mode, mismatch='dirty'):
                    code,text,result,calls=self.execute(mode=mode)
                    self.assertNotEqual(code,0,text);self.assertIn('worktree must be clean',text)
                    self.assertNotIn('verified_at',result);self.assertNotIn('"workflow", "run"',calls)
        finally:
            dirty.unlink()

    def test_complete_actual_cli_evidence_passes(self):
        code,text,result,_=self.execute();self.assertEqual(code,0,text);self.assertEqual(result['qualification_evidence']['status'],'VERIFIED')
        self.assertEqual(result['qualification_evidence']['backend_suites'], [])
        owned = result['qualification_evidence']['owned_logic']
        self.assertEqual(owned['status'], 'VERIFIED')
        self.assertEqual(
            set(owned['plans']),
            {'backend', 'tooling', 'frontend'},
        )
        for channel, plan in owned['plans'].items():
            with self.subTest(channel=channel):
                self.assertEqual(plan['status'], 'VERIFIED')
                self.assertEqual(plan['baseline_id'], 'OWNED-LOGIC-CONTRACT-V1')
                self.assertEqual(plan['channel'], channel)
                self.assertTrue(plan['targets'])
        self.assertEqual(
            {
                channel: len(plan['targets'])
                for channel, plan in owned['plans'].items()
            },
            {'backend': 8, 'frontend': 6, 'tooling': 3},
        )
        product_fact = result['qualification_evidence']['product_fact_closure']
        self.assertEqual(product_fact['status'], 'VERIFIED')
        self.assertEqual(product_fact['test_count'], 1)
        self.assertEqual(product_fact['result'], 'matched')
        self.assertEqual(product_fact['obligations'], [
            'database_installation',
            'installed_facts_to_generated_contract',
        ])

    def test_missing_artifact_wrong_tree_main_advance_and_job_deny(self):
        mutations={
            'latest_failed':lambda f:f.extra_runs.update({'public_guard.yml':[dict(f.runs['public_guard.yml'],id=999,created_at=f.end,conclusion='failure')]}),
            'cross_head':lambda f:f.runs['public_guard.yml'].update(head_sha='0'*40),
            'condition':lambda f:f.artifacts['release_candidate_gate.yml'].clear(),
            'tree':lambda f:f.manifest.update(expected_tree='f'*40),
            'job':lambda f:f.jobs['professional_quality_gate.yml'].pop(
                next(
                    index
                    for index, job in enumerate(f.jobs['professional_quality_gate.yml'])
                    if job['name'] == 'professional_quality_gate'
                )
            ),
            'attempt':lambda f:f.runs['public_guard.yml'].update(run_attempt=2),
            'frontend':lambda f:f.artifacts['frontend_release_gate.yml'].clear(),
            'step':lambda f:f.remove_step(
                'professional_quality_gate.yml',
                'owned_logic_checks',
                'Execute product fact closure',
            ),
            'product_fact_missing':lambda f:f.artifacts['professional_quality_gate.yml'].__setitem__(
                slice(None),
                [a for a in f.artifacts['professional_quality_gate.yml']
                 if not a['name'].startswith('product-fact-closure-')],
            ),
            'product_fact_obligations':lambda f:f.change_log(
                'professional_quality_gate.yml',
                'product-fact-closure',
                lambda raw:raw.replace(
                    b'installed_facts_to_generated_contract',
                    b'missing_obligation',
                ),
            ),
            'product_fact_result':lambda f:f.change_log(
                'professional_quality_gate.yml',
                'product-fact-closure',
                lambda raw:raw.replace(b'"result": "matched"', b'"result": "mismatch"'),
            ),
            'product_fact_count':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(count=2),
            ),
            'product_fact_duplicate':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(
                    count=2,
                    cases=[r['cases'][0], r['cases'][0]],
                ),
            ),
            'product_fact_database':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(
                    attempt_database='sc_test_ffffffffffff_ffffffffffff'
                ),
            ),
            'product_fact_head':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(head='0'*40),
            ),
            'product_fact_method':lambda f:f.change_log(
                'professional_quality_gate.yml',
                'product-fact-closure',
                lambda raw:raw.replace(
                    b'test_installed_database_facts_match_contract',
                    b'test_wrong_method',
                ),
            ),
            'product_fact_log_digest':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(log_sha256='0'*64),
            ),
            'product_fact_marker_missing':lambda f:f.change_log(
                'professional_quality_gate.yml',
                'product-fact-closure',
                lambda raw:raw.replace(
                    b'CONFIG_FACT_ALIGNMENT=',
                    b'CONFIG_FACT_ALIGNMENT_REMOVED=',
                ),
            ),
            'product_fact_marker_duplicate':lambda f:f.change_log(
                'professional_quality_gate.yml',
                'product-fact-closure',
                lambda raw:raw + b'CONFIG_FACT_ALIGNMENT={broken\n',
            ),
            'product_fact_scope':lambda f:f.change_artifact(
                'professional_quality_gate.yml',
                'product-fact-closure',
                'receipt.json',
                lambda r:r.update(
                    configuration_fact_scope={'stale': True}
                ),
            ),
            'artifact_digest':lambda f:f.artifacts['release_candidate_gate.yml'][0].update(digest='sha256:'+'0'*64),
            'artifact_identity':lambda f:f.artifacts['release_candidate_gate.yml'][0]['workflow_run'].update(head_sha='0'*40),
            'condition_tree':lambda f:f.change_artifact('release_candidate_gate.yml','release-condition','release-condition.json',lambda r:r.update(exact_tree='0'*40)),
            'condition_run':lambda f:f.change_artifact('release_candidate_gate.yml','release-condition','release-condition.json',lambda r:r['required_workflows'][0].update(run_id=999)),
            'condition_missing_workflow':lambda f:f.change_artifact('release_candidate_gate.yml','release-condition','release-condition.json',lambda r:r['required_workflows'].pop()),
            'owned_plan_targets':lambda f:f.change_artifact('professional_quality_gate.yml','owned-logic-backend','owned-logic-backend-plan.json',lambda r:r['targets'].pop()),
            'owned_plan_sha':lambda f:f.change_artifact('professional_quality_gate.yml','owned-logic-backend','owned-logic-backend-plan.json',lambda r:r.update(plan_sha256='0'*64)),
            'tooling_plan_targets':lambda f:f.change_artifact('professional_quality_gate.yml','owned-logic-backend','owned-logic-tooling-plan.json',lambda r:r['targets'].pop()),
            'frontend_plan_channel':lambda f:f.change_artifact('frontend_release_gate.yml','owned-logic-frontend','owned-logic-frontend-plan.json',lambda r:r.update(channel='backend')),
        }
        reasons={
            'latest_failed':'latest authoritative', 'cross_head':'identity/outcome mismatch',
            'condition':'missing or ambiguous artifact: release-condition',
            'tree':'manifest tree differs', 'job':'required job missing',
            'attempt':'identity/outcome mismatch',
            'frontend':'missing or ambiguous artifact: owned-logic-frontend',
            'step':'required step missing or not successful: Execute product fact closure',
            'product_fact_missing':'missing or ambiguous artifact: product-fact-closure',
            'product_fact_obligations':'product fact closure alignment identity mismatch',
            'product_fact_result':'product fact closure alignment identity mismatch',
            'product_fact_count':'product fact closure receipt identity mismatch',
            'product_fact_duplicate':'product fact closure receipt identity mismatch',
            'product_fact_database':'product fact closure method/count evidence invalid',
            'product_fact_head':'product fact closure receipt identity mismatch',
            'product_fact_method':'product fact closure method/count mismatch',
            'product_fact_log_digest':'product fact closure log digest mismatch',
            'product_fact_marker_missing':'product fact closure alignment missing or ambiguous',
            'product_fact_marker_duplicate':'product fact closure alignment missing or ambiguous',
            'product_fact_scope':'product fact closure receipt identity mismatch',
            'artifact_digest':'artifact digest missing or mismatched',
            'artifact_identity':'artifact not attributable',
            'condition_tree':'release condition does not match',
            'condition_run':'release condition does not match',
            'condition_missing_workflow':'release condition does not match',
            'owned_plan_targets':'owned-logic validation plan mismatch',
            'owned_plan_sha':'owned-logic validation plan mismatch',
            'tooling_plan_targets':'owned-logic validation plan mismatch',
            'frontend_plan_channel':'owned-logic validation plan mismatch',
        }
        for case,mutate in mutations.items():
            with self.subTest(case=case):
                print("[qualification-negative] " + case, flush=True)
                code,text,result,_=self.execute(mutate);self.assertNotEqual(code,0,text);self.assertNotIn('verified_at',result);self.assertIn(reasons[case],text)
        code,text,_,calls=self.execute(advance=True,pending=True);self.assertNotEqual(code,0,text);self.assertEqual(calls.count('ls-remote'),2)

    def test_owned_logic_plan_identity_is_required(self):
        def mutate(fixture):
            fixture.change_artifact(
                'professional_quality_gate.yml',
                'owned-logic-backend',
                'owned-logic-backend-plan.json',
                lambda plan: plan.update(head='f' * 40),
            )

        code,text,result,_=self.execute(mutate)
        self.assertNotEqual(code,0,text)
        self.assertIn('owned-logic validation plan mismatch',text)
        self.assertNotIn('verified_at',result)

    def test_wait_queries_only_nonterminal_runs_and_rechecks_final_main(self):
        code,text,result,calls=self.execute(pending=True)
        self.assertEqual(code,0,text)
        observed=[json.loads(line) for line in calls.splitlines()]
        self.assertEqual(sum(row[1:3]==['run','view'] for row in observed),5)
        self.assertEqual(sum('ls-remote' in row for row in observed),2)

    def test_terminal_failure_wins_over_pending_and_reports_matrix(self):
        def mutate(f):
            f.views['101'].update(conclusion='failure');f.views['102'].update(status='in_progress',conclusion='')
        code,text,_,calls=self.execute(mutate);self.assertNotEqual(code,0);self.assertIn('did not succeed',text)
        self.assertIn('in_progress',text);self.assertNotIn('still pending',text);self.assertNotIn('artifacts',calls)


if __name__=='__main__':unittest.main()
