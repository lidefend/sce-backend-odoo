"""Read-only operator qualification: authenticate existing workflow evidence.

No status-only success and no caller-supplied artifact URLs. The current
attempt, its jobs, safe archive bytes and exact-source plans must agree.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
import zipfile
import sys
import subprocess
import re
from datetime import datetime
from pathlib import Path

SCRIPT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRIPT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from scripts.ci import backend_suite_plan as plans
    from scripts.ci import backend_test_receipt as receipts
    from scripts.ci.release_condition import build_condition
    from scripts.ci.select_authoritative_workflow_run import select_latest_run
    from scripts.dev import local_test_runner
    from scripts.ops.owned_logic_validation import load_baseline, offline_targets
except ModuleNotFoundError:
    import backend_suite_plan as plans
    import backend_test_receipt as receipts
    from release_condition import build_condition
    from select_authoritative_workflow_run import select_latest_run
    from scripts.dev import local_test_runner
    from scripts.ops.owned_logic_validation import load_baseline, offline_targets

REPOSITORY = receipts.REPOSITORY
REQUIRED_JOBS = {
    'public_guard.yml': {'public_guard_classify', 'public_guard'},
    'professional_quality_gate.yml': {'professional_authorization', 'owned_logic_checks',
                                     'python310_runtime_compatibility',
                                     'professional_quality_checks', 'professional_quality_gate'},
    'frontend_release_gate.yml': {'frontend_release_gate'},
    'release_candidate_gate.yml': {'classify', 'wait_for_candidate_checks', 'release_candidate_gate'},
}


def timestamp(value):
    result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('evidence timestamp has no timezone')
    return result


class EvidenceReader:
    def __init__(self, fetch=None):
        self.fetch = fetch or receipts.github_bytes
        self.evidence = []

    def json(self, endpoint):
        return json.loads(self.fetch(endpoint))

    def pages(self, endpoint, field):
        rows = []
        for page in range(1, 101):
            value = self.json(endpoint + ('&' if '?' in endpoint else '?') + f'per_page=100&page={page}')
            part = value.get(field)
            if not isinstance(part, list):
                raise ValueError('invalid paginated evidence: ' + field)
            rows.extend(part)
            if len(rows) == value.get('total_count'):
                return rows
            if len(part) < 100:
                raise ValueError('incomplete paginated evidence: ' + field)
        raise ValueError('evidence pagination exceeded limit')

    def run(self, expected):
        run_id, attempt = expected['run_id'], expected['attempt']
        actual = self.json(f'actions/runs/{run_id}')
        for key, value in {'id': run_id, 'run_attempt': attempt, 'head_sha': expected['head_sha'],
                           'head_branch': 'main', 'event': 'workflow_dispatch',
                           'path': '.github/workflows/' + expected['workflow'],
                           'status': 'completed', 'conclusion': 'success'}.items():
            if actual.get(key) != value:
                raise ValueError(f'workflow evidence identity/outcome mismatch: {key}')
        for key in ('repository', 'head_repository'):
            if actual.get(key, {}).get('full_name') != REPOSITORY:
                raise ValueError('workflow evidence repository mismatch')
        candidates = self.pages(f"actions/workflows/{expected['workflow']}/runs?head_sha={expected['head_sha']}", 'workflow_runs')
        latest = select_latest_run({'workflow_runs': candidates}, repository=REPOSITORY,
            workflow_path=actual['path'], head_sha=actual['head_sha'], event='workflow_dispatch',
            head_branch='main', head_repository=REPOSITORY)
        if latest is None or latest.get('id') != run_id or latest.get('run_attempt') != attempt:
            raise ValueError('manifest is not the latest authoritative workflow attempt')
        return actual

    def jobs(self, run):
        jobs = self.pages(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs", 'jobs')
        names = [job.get('name') for job in jobs]
        if not jobs or len(names) != len(set(names)):
            raise ValueError('missing or ambiguous attempt jobs')
        for job in jobs:
            if (job.get('run_id') != run['id'] or job.get('run_attempt') != run['run_attempt']
                    or job.get('head_sha') != run['head_sha'] or job.get('status') != 'completed'
                    or job.get('conclusion') not in ('success', 'skipped')):
                raise ValueError('invalid attempt job identity/outcome')
        return {job['name']: job for job in jobs}

    @staticmethod
    def require_jobs(jobs, names):
        for name in names:
            if jobs.get(name, {}).get('conclusion') != 'success':
                raise ValueError('required job missing or not successful: ' + name)

    @staticmethod
    def require_steps(job, names):
        steps = {
            row.get('name'): row
            for row in job.get('steps') or []
            if isinstance(row, dict) and row.get('name')
        }
        for name in names:
            if steps.get(name, {}).get('conclusion') != 'success':
                raise ValueError(
                    'required step missing or not successful: ' + name
                )

    def artifact(self, run, artifacts, name, job):
        found = [a for a in artifacts if a.get('name') == name]
        if len(found) != 1:
            raise ValueError('missing or ambiguous artifact: ' + name)
        artifact = found[0]
        bound = artifact.get('workflow_run', {})
        if (artifact.get('expired') is not False or bound.get('id') != run['id']
                or bound.get('head_sha') != run['head_sha']
                or not timestamp(job['started_at']) <= timestamp(artifact['created_at']) <= timestamp(job['completed_at'])):
            raise ValueError('artifact not attributable to exact attempt job: ' + name)
        raw = self.fetch(f"actions/artifacts/{artifact['id']}/zip")
        digest = hashlib.sha256(raw).hexdigest()
        if artifact.get('digest') != 'sha256:' + digest:
            raise ValueError('artifact digest missing or mismatched: ' + name)
        try:
            members = receipts.archive_members(raw)
        except zipfile.BadZipFile as exc:
            raise ValueError('invalid evidence archive: ' + name) from exc
        self.evidence.append({'artifact_id': artifact['id'], 'name': name, 'sha256': digest,
                              'run_id': run['id'], 'attempt': run['run_attempt'], 'job_id': job['id']})
        return members


def one_json(members, name):
    matches = [value for path, value in members.items() if Path(path).name == name]
    if len(matches) != 1:
        raise ValueError('missing or ambiguous archive document: ' + name)
    return json.loads(matches[0])


def verify_owned_logic_plan(
    reader,
    run,
    jobs,
    artifacts,
    head,
    *,
    channel,
    artifact_name,
    filename,
):
    baseline = load_baseline()
    plan = one_json(
        reader.artifact(run, artifacts, artifact_name, jobs),
        filename,
    )
    expected_targets = offline_targets(channel, payload=baseline)
    semantic = {
        'schema_version': 'owned-logic-validation-plan/v1',
        'baseline_id': baseline['id'],
        'base': head,
        'head': head,
        'channel': channel,
        'targets': expected_targets,
    }
    expected_sha = hashlib.sha256(
        json.dumps(semantic, sort_keys=True, separators=(',', ':')).encode()
    ).hexdigest()
    if plan != {**semantic, 'plan_sha256': expected_sha}:
        raise ValueError('owned-logic validation plan mismatch')
    return {
        'status': 'VERIFIED',
        'baseline_id': baseline['id'],
        'channel': channel,
        'plan_sha256': expected_sha,
        'targets': expected_targets,
    }


def load_product_fact_closure_policy():
    payload = json.loads(
        (SCRIPT_ROOT / 'config/ci/contract_mechanism_impact_v1.json').read_text(
            encoding='utf-8'
        )
    )
    closure = payload.get('product_fact_closure')
    if (
        not isinstance(closure, dict)
        or closure.get('schema') != 'product-fact-closure/v1'
        or closure.get('target') != 'verify.product.fact_closure.orm'
        or not isinstance(closure.get('module'), str)
        or not isinstance(closure.get('selector'), str)
        or not isinstance(closure.get('test_path'), str)
        or not isinstance(closure.get('evidence_obligations'), list)
    ):
        raise ValueError('invalid product fact closure policy')
    return closure


def product_fact_closure_identity():
    closure = load_product_fact_closure_policy()
    module = closure['module']
    selector = closure['selector']
    prefix = f'*/{module}:'
    if not selector.startswith(prefix):
        raise ValueError('product fact closure selector is invalid')
    class_and_method = selector[len(prefix):]
    if class_and_method.count('.') != 1:
        raise ValueError('product fact closure selector is invalid')
    class_name, method_name = class_and_method.split('.', 1)
    stem = Path(closure['test_path']).stem
    case = f'{module}.tests.{stem}:{class_name}.{method_name}'
    return {
        'module': module,
        'selector': selector,
        'tag': '/' + selector.removeprefix('*/'),
        'case': case,
        'obligations': closure['evidence_obligations'],
    }


def _unique_member(members, name, *, label):
    matches = [
        value
        for path, value in members.items()
        if Path(path).name == name
    ]
    if len(matches) != 1:
        raise ValueError(
            f'{label} missing or ambiguous: {name}'
        )
    return matches[0]


def verify_product_fact_closure(members, *, head):
    identity = product_fact_closure_identity()
    receipt_bytes = _unique_member(
        members,
        'receipt.json',
        label='product fact closure receipt',
    )
    log_bytes = _unique_member(
        members,
        'execution.log',
        label='product fact closure execution log',
    )
    try:
        receipt = json.loads(receipt_bytes)
    except (TypeError, ValueError) as exc:
        raise ValueError('product fact closure receipt is invalid') from exc
    if not isinstance(receipt, dict):
        raise ValueError('product fact closure receipt is invalid')
    required = {
        'schema': 'local-test-execution/v1',
        'status': 'passed',
        'head': head,
        'module': identity['module'],
        'tags': identity['tag'],
        'count': 1,
        'cases': [identity['case']],
        'execution_order': [identity['case']],
        'source_unchanged': True,
        'test_surface_unchanged': True,
        'profile_unchanged': True,
        'image_unchanged': True,
        'fresh_database': True,
    }
    if any(receipt.get(key) != value for key, value in required.items()):
        raise ValueError('product fact closure receipt identity mismatch')
    if receipt.get('dirty') or receipt.get('cleanup') not in {
        'removed_exact_carrier',
        'absent',
    }:
        raise ValueError('product fact closure receipt is not clean')
    database = str(receipt.get('attempt_database') or '')
    if not local_test_runner.ATTEMPT_DATABASE_RE.fullmatch(database):
        raise ValueError('product fact closure database identity mismatch')
    if receipt.get('log_sha256') != hashlib.sha256(log_bytes).hexdigest():
        raise ValueError('product fact closure log digest mismatch')
    log_text = log_bytes.decode('utf-8', errors='replace')
    try:
        cases = local_test_runner.outcome(
            log_text,
            identity['module'],
            database,
        )
    except ValueError as exc:
        raise ValueError(
            'product fact closure method/count evidence invalid: ' + str(exc)
        ) from exc
    if cases != [identity['case']]:
        raise ValueError('product fact closure method/count mismatch')
    plain_log = re.sub(r'\x1b\[[0-9;]*m', '', log_text)
    summaries = re.findall(
        r'odoo\.tests\.result:\s+(\d+) failed,\s+(\d+) error\(s\) of (\d+) tests',
        plain_log,
        re.M,
    )
    if summaries != [('0', '0', '1')]:
        raise ValueError('product fact closure test result mismatch')
    alignment_rows = re.findall(
        r'CONFIG_FACT_ALIGNMENT=(\{[^\r\n]*\})',
        plain_log,
    )
    if len(alignment_rows) != 1:
        raise ValueError('product fact closure alignment missing or ambiguous')
    try:
        alignment = json.loads(alignment_rows[0])
    except json.JSONDecodeError as exc:
        raise ValueError('product fact closure alignment is invalid JSON') from exc
    if not isinstance(alignment, dict):
        raise ValueError('product fact closure alignment is invalid')
    if (
        alignment.get('result') != 'matched'
        or alignment.get('database') != database
        or alignment.get('installed_module') != identity['module']
        or alignment.get('obligations') != identity['obligations']
    ):
        raise ValueError('product fact closure alignment identity mismatch')
    for key in (
        'scenarios',
        'scenario_entries',
        'direct_menus',
        'roles',
        'centers',
    ):
        if type(alignment.get(key)) is not int or alignment[key] <= 0:
            raise ValueError(
                'product fact closure alignment evidence missing: ' + key
            )
    if type(alignment.get('published_snapshot_checked')) is not bool:
        raise ValueError(
            'product fact closure alignment evidence missing: published_snapshot_checked'
        )
    return {
        'status': 'VERIFIED',
        'module': identity['module'],
        'selector': identity['selector'],
        'method': identity['case'],
        'test_count': 1,
        'database': database,
        'result': 'matched',
        'obligations': identity['obligations'],
        'receipt_sha256': hashlib.sha256(receipt_bytes).hexdigest(),
        'execution_log_sha256': hashlib.sha256(log_bytes).hexdigest(),
    }


def required_runner_kinds(head, modules):
    """Mirror the full-suite dispatch classifier against the exact source tree."""
    paths = [root + '/' + module + '/tests'
             for root in plans.impact.ROOTS for module in modules]
    result = subprocess.run(
        ['git', 'grep', '-l', '-E', r'(^|[[:space:]])(from|import)[[:space:]]+odoo\.tests',
         head, '--', *paths], cwd=plans.impact.ROOT, text=True, capture_output=True)
    if result.returncode not in (0, 1):
        raise ValueError('cannot determine exact-source backend runner responsibility')
    files = [line.removeprefix(head + ':') for line in result.stdout.splitlines()]
    return {module: ('orm' if any(path.startswith(root + '/' + module + '/tests/')
                                  for root in plans.impact.ROOTS for path in files) else 'python')
            for module in modules}


def verify_execution_facts(
    directory,
    receipt,
    head,
    tree,
    python_environment,
    expected_task=None,
):
    module = receipt['module']
    if receipt.get('input_binding') != {'policy': 'whole-tracked-tree/v1', 'tree': tree}:
        raise ValueError('execution input tree binding missing or changed')
    paths = [root + '/' + module + '/tests' for root in plans.impact.ROOTS]
    blobs = plans.impact.git('ls-tree', '-r', head, '--', *paths).strip().splitlines()
    if not blobs or receipt.get('test_source_blobs') != blobs:
        raise ValueError('execution test source inventory differs from exact source')
    selection = str(receipt.get('selection', ''))
    if receipt['kind'] == 'orm':
        selectors = [part.strip() for part in selection.split(',')]
        expected_execution = str((expected_task or {}).get('execution', ''))
        expected_selectors = [
            part.strip()
            for part in str((expected_task or {}).get('test_tags', '')).split(',')
            if part.strip()
        ]
        if receipt.get('execution', '') != expected_execution:
            raise ValueError('execution task identity differs from frozen plan')
        if expected_execution:
            if not expected_selectors or selectors != expected_selectors:
                raise ValueError('execution does not prove exact module segment selection')
        elif '/' + module not in selectors or any(part.startswith('-') for part in selectors):
            raise ValueError('execution does not prove full module selection')
    elif receipt['kind'] != 'python' or selection != 'test*.py':
        raise ValueError('execution does not prove full Python discovery')
    observed_python = json.loads((directory / 'python.json').read_bytes())
    log = (directory / 'execution.log').read_text()
    embedded = any(line.startswith(receipts.ENV_MARKER) for line in log.splitlines())
    # Ordinary host unittest producers capture python.json when recording the
    # result; they do not emit a marker. Never compare that host with this
    # operator's environment (parse_result's fallback belongs to the operator).
    if (not isinstance(observed_python, dict) or not observed_python.get('python')
            or not isinstance(observed_python.get('packages'), list) or not observed_python['packages']
            or (embedded and observed_python != python_environment)):
        raise ValueError('execution Python environment differs from runner observation')
    runtime = json.loads((directory / 'runtime.json').read_bytes())
    if 'isolated_python' in receipt:
        if receipt['kind'] != 'python' or module != receipts.ISOLATED_MODULE:
            raise ValueError('invalid isolated execution responsibility')
        receipts.validate_isolated_result(receipt['isolated_python'], receipt['test_count'])
        markers = [json.loads(line[len(receipts.ISOLATED_MARKER):])
                   for line in (directory / 'execution.log').read_text().splitlines()
                   if line.startswith(receipts.ISOLATED_MARKER)]
        if markers != [receipt['isolated_python']] or runtime.get('services') != {}:
            raise ValueError('isolated execution observation mismatch')
        images = [runtime.get('isolated_image_id')]
    else:
        if set(runtime.get('services', {})) != {'db', 'redis'}:
            raise ValueError('execution runtime service identity missing')
        images = [runtime.get('odoo_image_id')] + [runtime['services'][name].get('image_id')
                                                  for name in ('db', 'redis')]
    if any(not re.fullmatch('sha256:[0-9a-f]{64}', str(image)) for image in images):
        raise ValueError('execution content-bound runtime identity missing')


def verify_suite(reader, run, jobs, artifacts, suite, prefix, head, tree):
    reader.require_jobs(jobs, {prefix + ' / plan', prefix + ' / verify_coverage'})
    plan_files = reader.artifact(run, artifacts, f"backend-plan-{run['id']}-{suite}", jobs[prefix + ' / plan'])
    plan = one_json(plan_files, 'backend-plan.json')
    authority = plans.impact.git('show', head + ':' + plans.MODULE_SETS_PATH)
    if (plans.impact.ROOT / plans.MODULE_SETS_PATH).read_text() != authority:
        raise ValueError('local module-set authority differs from qualified source')
    required = plans.build_plan('', head, suite=suite)
    plans.validate_execution_plan(plan, required)
    if plan.get('mode') != 'full' or plan.get('scope_mode') != 'full':
        raise ValueError('main qualification requires full backend scope')
    expected_jobs = {f"{prefix} / backend_suite ({s['index']})" for s in plan['shards']}
    reader.require_jobs(jobs, expected_jobs)
    actual_jobs = {name for name in jobs if name.startswith(prefix + ' / backend_suite (')}
    if actual_jobs != expected_jobs:
        raise ValueError('backend shard jobs differ from frozen plan')
    kinds = required_runner_kinds(head, plan['modules'])
    observed = []
    log_sources = []
    with tempfile.TemporaryDirectory(prefix='main-qualification-') as tmp:
        root = Path(tmp)
        for shard in plan['shards']:
            index = shard['index']
            members = reader.artifact(run, artifacts, f"backend-execution-{run['id']}-{suite}-{index}",
                                      jobs[f'{prefix} / backend_suite ({index})'])
            directory = root / str(index)
            for name, data in members.items():
                path = directory / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            found = []
            for path in directory.rglob('receipt.json'):
                receipt = json.loads(path.read_bytes())
                scope_path = plans.locate_scope_plan(path)
                plans.validate_execution_plan(json.loads(scope_path.read_bytes()), required)
                receipts.verify(path.parent, expected_head=head,
                    expected_digest=hashlib.sha256(path.read_bytes()).hexdigest(), scope_plan=scope_path)
                if receipt.get('source_tree') != tree or receipt.get('module') not in shard['modules']:
                    raise ValueError('receipt tree or shard membership mismatch')
                provenance = receipt.get('provenance', {})
                if any(str(provenance.get(key)) != str(value) for key, value in {
                        'GITHUB_REPOSITORY': REPOSITORY, 'GITHUB_RUN_ID': run['id'],
                        'GITHUB_RUN_ATTEMPT': run['run_attempt']}.items()):
                    raise ValueError('receipt attempt provenance mismatch')
                count, python_environment = receipts.parse_result(receipt['kind'], receipt['module'], receipt.get('database', ''),
                                                 receipt['exit_code'], path.parent / 'execution.log')
                if count != receipt['test_count']:
                    raise ValueError('receipt count differs from actual runner log')
                expected_task = next(
                    (
                        task
                        for task in shard.get('tasks', [])
                        if task['module'] == receipt['module']
                        and task.get('execution', '') == receipt.get('execution', '')
                    ),
                    None,
                )
                verify_execution_facts(
                    path.parent,
                    receipt,
                    head,
                    tree,
                    python_environment,
                    expected_task,
                )
                log_sources.append({'module': receipt['module'], 'kind': receipt['kind'],
                    'execution': receipt.get('execution', ''), 'text': (path.parent / 'execution.log').read_text()})
                found.append(receipt)
            if {r['module'] for r in found} != set(shard['modules']):
                raise ValueError('shard execution evidence incomplete')
            observed.extend(found)
    plans.verify_execution_coverage(plan, observed)
    tasks_by_module = {}
    for task in plans.shard_task_rows(plan):
        tasks_by_module.setdefault(task['module'], []).append(task)
    for module, module_tasks in tasks_by_module.items():
        expected_executions = {task.get('execution', '') for task in module_tasks}
        observed_executions = {
            row.get('execution', '')
            for row in observed
            if row['module'] == module and row['kind'] == kinds[module]
        }
        if observed_executions != expected_executions:
            raise ValueError('required full-suite runner missing for ' + module)
    coverage = one_json(reader.artifact(run, artifacts, f"changed-test-coverage-{run['id']}-{suite}",
        jobs[prefix + ' / verify_coverage']), 'changed-test-coverage.json')
    if coverage.get('head') != head or coverage.get('base') != '' or coverage.get('pending') or not isinstance(coverage.get('tests'), list):
        raise ValueError('changed-test coverage identity or result mismatch')
    actual_coverage = plans.changed_coverage.verify_logs(plan.get('changed_test_coverage', []),
        log_sources, accept_direct_managed_executions=suite == 'acceptance')
    if any(row['status'] != 'executed' for row in actual_coverage):
        raise ValueError('required test identities absent from authenticated runner logs')
    if coverage['tests'] != actual_coverage:
        raise ValueError('coverage report differs from authenticated test identities')
    return {'suite': suite, 'modules': plan['modules'], 'shards': len(plan['shards']),
            'executions': [{'module': r['module'], 'kind': r['kind'], 'tests': r['test_count']} for r in observed]}


def verify_evidence(document, *, fetch=None):
    reader = EvidenceReader(fetch)
    head, tree = document['expected_main'], document['expected_tree']
    runs, jobs, artifacts = {}, {}, {}
    for expected in document['workflows']:
        name = expected['workflow']
        runs[name] = run = reader.run(expected)
        jobs[name] = reader.jobs(run)
        reader.require_jobs(jobs[name], REQUIRED_JOBS[name])
        artifacts[name] = reader.pages(f"actions/runs/{run['id']}/artifacts", 'artifacts')
    professional = runs['professional_quality_gate.yml']
    frontend = runs['frontend_release_gate.yml']
    reader.require_steps(
        jobs['professional_quality_gate.yml']['professional_quality_checks'],
        {'Run early static quality owners'},
    )
    reader.require_steps(
        jobs['professional_quality_gate.yml']['owned_logic_checks'],
        {
            'Execute owned-logic tooling and backend baseline',
            'Execute product fact closure',
        },
    )
    reader.require_steps(
        jobs['frontend_release_gate.yml']['frontend_release_gate'],
        {
            'Execute owned-logic frontend baseline',
            'Run mainline frontend build',
        },
    )
    owned_logic = {
        'status': 'VERIFIED',
        'plans': {
            'backend': verify_owned_logic_plan(
                reader,
                professional,
                jobs['professional_quality_gate.yml']['owned_logic_checks'],
                artifacts['professional_quality_gate.yml'],
                head,
                channel='backend',
                artifact_name=f"owned-logic-backend-{professional['id']}-{professional['run_attempt']}-{head}",
                filename='owned-logic-backend-plan.json',
            ),
            'tooling': verify_owned_logic_plan(
                reader,
                professional,
                jobs['professional_quality_gate.yml']['owned_logic_checks'],
                artifacts['professional_quality_gate.yml'],
                head,
                channel='tooling',
                artifact_name=f"owned-logic-backend-{professional['id']}-{professional['run_attempt']}-{head}",
                filename='owned-logic-tooling-plan.json',
            ),
            'frontend': verify_owned_logic_plan(
                reader,
                frontend,
                jobs['frontend_release_gate.yml']['frontend_release_gate'],
                artifacts['frontend_release_gate.yml'],
                head,
                channel='frontend',
                artifact_name=f"owned-logic-frontend-{frontend['id']}-{frontend['run_attempt']}-{head}",
                filename='owned-logic-frontend-plan.json',
            ),
        },
    }
    product_fact_closure = verify_product_fact_closure(
        reader.artifact(
            professional,
            artifacts['professional_quality_gate.yml'],
            f"product-fact-closure-{professional['id']}-{professional['run_attempt']}-{head}",
            jobs['professional_quality_gate.yml']['owned_logic_checks'],
        ),
        head=head,
    )
    run = runs['release_candidate_gate.yml']
    condition = one_json(reader.artifact(run, artifacts['release_candidate_gate.yml'],
        f"release-condition-{run['id']}-{run['run_attempt']}-{head}",
        jobs['release_candidate_gate.yml']['wait_for_candidate_checks']), 'release-condition.json')
    expected = build_condition([r for name, r in runs.items() if name != 'release_candidate_gate.yml'],
        repository=REPOSITORY, head_sha=head, tree=tree, event='workflow_dispatch', head_branch='main',
        workflow_dispatch_producer='workflow_dispatch', schedule_slot=None, current_main=head)
    if condition != expected:
        raise ValueError('release condition does not match manifest identities and qualification facts')
    suites = []
    # Reject reruns started while downloading evidence; do not mix attempts.
    for expected_run in document['workflows']:
        reader.run(expected_run)
    return {'status': 'VERIFIED', 'artifacts': reader.evidence, 'backend_suites': suites,
            'owned_logic': owned_logic,
            'product_fact_closure': product_fact_closure,
            'release_condition': condition}
