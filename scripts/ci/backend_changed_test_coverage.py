#!/usr/bin/env python3
"""Bind changed ORM methods to selectors and actual execution log identities."""
from __future__ import annotations

import argparse
import ast
import json
import hashlib
import io
import zipfile
import re
import time
import os
from scheduled_validation import scheduled_slot
from datetime import datetime
from pathlib import Path

import backend_impact_plan as impact
import backend_test_receipt as receipts
from ci_risk_classifier import classify

MANAGED_MODULE = 'smart_construction_acceptance_fixture'
MANAGED_TARGET = 'acceptance.frontend.fixture_orm'
RESULTS_MARKER = 'SC_BACKEND_TEST_RESULTS='
RESULTS_SCHEMA = 'backend-python-test-results/v1'


def _module_level_imports(tree: ast.Module) -> list[ast.stmt]:
    """Imports that declare the runner kind, never method-local imports.

    A file may conditionally import Odoo at module scope inside a ``try``
    (``test_project_context_resolver.py`` falls back to ``unittest.TestCase``
    when Odoo is absent).  That conditional import still declares an ORM suite.
    A method-local ``from odoo...`` import inside ``def test_*`` does not.  Walk
    module-level control-flow (try/with/if) but stop at class and function
    bodies so both cases are classified from the same fact.
    """
    imports: list[ast.stmt] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(node)
            return
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    for statement in tree.body:
        visit(statement)
    return imports


def inventory(source: str, path: str) -> list[dict]:
    parts = path.split('/')
    if (len(parts) < 4 or parts[0] not in impact.ROOTS or parts[2] != 'tests'
            or not parts[-1].startswith('test') or not path.endswith('.py')):
        return []
    tree = ast.parse(source, filename=path)
    # Classify by module-level imports only.  A test method may import a sibling
    # module locally (for example `from odoo.addons... import helper`), but that
    # local import does not declare the whole file an ORM suite; a standalone
    # `unittest` file stays a pure-python runner.  A module-level conditional
    # Odoo import inside `try` still declares an ORM suite.
    imports = _module_level_imports(tree)
    pure = any((isinstance(n, ast.ImportFrom) and n.module == 'unittest') or
               (isinstance(n, ast.Import) and any(a.name == 'unittest' for a in n.names)) for n in imports)
    orm = any(isinstance(n, ast.ImportFrom) and (n.module or '').startswith('odoo') for n in imports)
    kind = 'python' if pure and not orm else 'orm'
    module = parts[1]
    logger = 'odoo.addons.' + module + '.' + '.'.join(parts[2:])[:-3]
    rows = []
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        for method in cls.body:
            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name.startswith('test_'):
                identity = f'{cls.name}.{method.name}'
                rows.append({'path': path, 'module': module, 'class': cls.name,
                             'method': method.name, 'logger': logger, 'kind': kind,
                             'selector': f'/{module}:{identity}',
                             # Odoo gives an exact selector with no explicit tag
                             # the implicit ``standard`` tag.  Wildcarding only
                             # the tag keeps the module/class/method selection
                             # exact while also executing changed tests that
                             # deliberately declare ``-standard``.
                             'execution_selector': f'*/{module}:{identity}',
                             'owner': MANAGED_TARGET if module == MANAGED_MODULE else 'backend_suite',
                             'status': 'pending'})
    return rows


def managed_tests(head: str) -> list[dict]:
    paths = impact.git('ls-tree', '-r', '--name-only', head, '--',
                       'addons/' + MANAGED_MODULE + '/tests').splitlines()
    return [row for path in paths if path.endswith('.py')
            for row in inventory(impact.git('show', head + ':' + path), path)]


def changed_tests(base: str, head: str) -> list[dict]:
    if not base:
        return []
    paths = impact.git('diff', '--no-renames', '--diff-filter=AM', '--name-only', base, head, '--').splitlines()
    if 'navigation_maintenance' in classify(paths, event_name='pull_request').orm_scopes:
        # The dedicated navigation regression belongs to the governed fixture,
        # even when this PR only changes its production inputs.
        for name in ('test_business_scene_lifecycle.py', 'test_scenario_navigation_maintenance.py'):
            path = f'addons/{MANAGED_MODULE}/tests/{name}'
            if path not in paths:
                paths.append(path)
    rows = []
    for path in paths:
        if '/tests/' in path and path.endswith('.py'):
            rows.extend(inventory(impact.git('show', head + ':' + path), path))
    return rows


def verify_logs(
    rows: list[dict],
    sources: list[dict],
    *,
    accept_direct_managed_executions: bool = False,
) -> list[dict]:
    """Match each row inside its own receipt scope, never a merged log blob.

    Each ``source`` is ``{'module', 'kind', 'execution', 'text'}`` read from one
    receipt.  Two addons may own a same-named test file; binding every row to
    its receipt's ``(module, kind, execution)`` keeps a skipped method in addon
    A from absorbing a passed method in addon B, regardless of source order.
    """
    by_scope: dict[tuple[str, str, str], str] = {}
    for source in sources:
        module = str(source.get('module') or '')
        kind = str(source.get('kind') or '')
        # ORM module segments are independent logs for one logical module.
        # Assemble their text for method-identity matching; per-file Python
        # executions retain their exact execution identity.
        execution = str(source.get('execution') or '') if kind != 'orm' else ''
        text = str(source.get('text') or '')
        key = (module, kind, execution)
        by_scope[key] = by_scope[key] + '\n' + text if key in by_scope else text

    result = []
    for row in rows:
        module = row['module']
        matched = False
        skipped = False
        if row.get('kind') == 'python':
            stem = Path(row['path']).stem
            test_id = stem + '.' + row['class'] + '.' + row['method']
            # Prefer the per-file execution scope, then the module-level python
            # scope for a pure-python module without per-file execution names.
            for scope_key in ((module, 'python', stem), (module, 'python', '')):
                text = by_scope.get(scope_key)
                if text is None:
                    continue
                outcomes = _python_outcomes(text)
                if outcomes:
                    outcome = outcomes.get(test_id)
                    if outcome is None:
                        continue
                    matched = outcome == 'passed'
                    skipped = outcome == 'skipped'
                    break
                python_identity = (
                    r'(?m)^' + re.escape(row['method']) + r' \((?:[\w.]+\.)?'
                    + re.escape(stem + '.' + row['class']) + r'(?:\.'
                    + re.escape(row['method']) + r')?\)'
                )
                if re.search(python_identity + r'[^\n]*\.\.\. ok(?:\n|$)', text):
                    matched = True
                if re.search(python_identity + r'[^\n]*\.\.\. skipped(?:[ \n]|$)', text):
                    skipped = True
                if matched or skipped:
                    break
        else:
            text = by_scope.get((module, 'orm', ''), '')
            identity = re.escape(row['logger']) + r': Starting ' + re.escape(
                row['class'] + '.' + row['method']) + r'(?:\s|\(|$)'
            matched = bool(re.search(identity, text))
            # A skip is a test-result line whose method name is immediately
            # followed by a ``skipp`` token.  The previous substring heuristic
            # also matched the ``dev test ... tags=`` selection line: it lists
            # every selector, and a sibling method name such as
            # ``test_notice_skipped_*`` supplies the ``skipp`` substring, so a
            # perfectly executed row was misclassified as skipped.
            skip_identity = (
                r'(?<!\S)' + re.escape(row['class'] + '.' + row['method']) + r'\s+skipp'
            )
            skipped = any(re.search(skip_identity, line) for line in text.splitlines())
        direct_managed = row['owner'] != MANAGED_TARGET or accept_direct_managed_executions
        result.append({**row, 'status': 'executed' if matched and not skipped and direct_managed else 'pending'})
    return result


def _python_outcomes(text: str) -> dict[str, str]:
    """Merge per-file structured results into one outcome map keyed by test.id().

    Each mixed file emits its own marker line; full test ids are unique across
    files (the module stem differs), so merging is safe and a later line never
    silently reuses another file's outcome.
    """
    outcomes: dict[str, str] = {}
    for line in text.splitlines():
        if not line.startswith(RESULTS_MARKER):
            continue
        try:
            payload = json.loads(line[len(RESULTS_MARKER):])
        except ValueError:
            continue
        if not isinstance(payload, dict) or payload.get('schema') != RESULTS_SCHEMA:
            continue
        results = payload.get('results')
        if not isinstance(results, dict):
            continue
        for test_id, outcome in results.items():
            if isinstance(test_id, str) and isinstance(outcome, str):
                outcomes[test_id] = outcome
    return outcomes


def module_execution_selectors(plan: dict, module: str) -> list[str]:
    """Return tag-independent exact selectors for changed ORM methods."""
    rows = plan.get('changed_test_coverage', [])
    selectors = []
    for row in rows:
        if row.get('module') != module or row.get('owner') != 'backend_suite' or row.get('kind') != 'orm':
            continue
        selector = row.get('execution_selector')
        expected_prefix = f'*/{module}:'
        if not isinstance(selector, str) or not selector.startswith(expected_prefix):
            raise ValueError(
                f"changed test lacks tag-independent execution selector: {row.get('selector', '<unknown>')}"
            )
        selectors.append(selector)
    return selectors


def managed_report(head: str, log: str) -> dict:
    if impact.git('rev-parse', 'HEAD').strip() != head:
        raise ValueError('managed evidence must bind the checked out candidate')
    summaries = re.findall(r'(\d+) failed, (\d+) error\(s\) of (\d+) tests', log)
    if not summaries or any(int(f) or int(e) for f, e, _ in summaries) or int(summaries[-1][2]) <= 0:
        raise ValueError('managed ORM evidence lacks a passing nonzero summary')
    rows = managed_tests(head)
    observed = verify_logs([dict(r, owner='backend_suite') for r in rows],
                           [{'module': MANAGED_MODULE, 'kind': 'orm', 'execution': '', 'text': log}])
    return {'schema': 'managed-changed-tests/v1', 'head': head, 'owner': MANAGED_TARGET,
            'log_sha256': hashlib.sha256(log.encode()).hexdigest(),
            'executed': [r['selector'] for r in observed if r['status'] == 'executed']}


def managed_attempt(run: dict) -> int:
    attempt = run.get('run_attempt')
    if type(attempt) is not int or attempt < 1:
        raise ValueError('managed run attempt must be a positive integer')
    return attempt


def authenticate_managed_report(head: str, run: dict, artifact: dict, raw: bytes, *, schedule_slot: str | None = None) -> dict:
    attempt = managed_attempt(run)
    for field in ('repository', 'head_repository'):
        if run.get(field, {}).get('full_name') != receipts.REPOSITORY or run[field].get('id') != receipts.REPOSITORY_ID:
            raise ValueError('foreign managed evidence repository')
    if (run.get('head_sha') != head or run.get('conclusion') != 'success'
            or run.get('status') != 'completed'
            or run.get('path') != '.github/workflows/frontend_release_gate.yml'):
        raise ValueError('managed run identity, attempt or outcome mismatch')
    if schedule_slot and (run.get('event') != 'schedule' or scheduled_slot(run.get('created_at', '')) != schedule_slot):
        raise ValueError('managed evidence is not from this scheduled validation slot')
    origin = artifact.get('workflow_run', {})
    if (artifact.get('name') != f"managed-orm-{run['id']}-{attempt}-{head}"
            or artifact.get('expired') is not False or origin.get('id') != run['id']
            or origin.get('head_sha') != head
            or origin.get('repository_id') != receipts.REPOSITORY_ID
            or origin.get('head_repository_id') != receipts.REPOSITORY_ID
            or artifact.get('digest') != 'sha256:' + hashlib.sha256(raw).hexdigest()):
        raise ValueError('managed artifact origin or digest mismatch')
    if len(raw) > receipts.ARCHIVE_LIMIT:
        raise ValueError('managed artifact too large')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        if any(info.file_size > 1024 * 1024 for info in archive.infolist()):
            raise ValueError('managed report too large')
        if archive.namelist() != ['managed-test-evidence.json']:
            raise ValueError('unexpected managed artifact contents')
        report = json.loads(archive.read('managed-test-evidence.json'))
    if (report.get('schema') != 'managed-changed-tests/v1' or report.get('head') != head
            or report.get('owner') != MANAGED_TARGET
            or not isinstance(report.get('executed'), list)
            or not all(isinstance(x, str) for x in report['executed'])
            or not re.fullmatch('[0-9a-f]{64}', str(report.get('log_sha256', '')))):
        raise ValueError('invalid managed test evidence')
    return {**report, 'run_id': run['id'], 'run_attempt': attempt, 'artifact_id': artifact['id'], 'artifact_digest': artifact['digest']}


def discover_managed_evidence(head: str, *, schedule_slot: str | None = None) -> dict | None:
    runs = json.loads(receipts.github_bytes(
        f'actions/workflows/frontend_release_gate.yml/runs?head_sha={head}&per_page=100'))
    for run in sorted(runs.get('workflow_runs', []), key=lambda r: r['id'], reverse=True):
        if schedule_slot and (run.get('event') != 'schedule' or scheduled_slot(run.get('created_at', '')) != schedule_slot):
            continue
        if (run.get('head_sha') != head or run.get('path') != '.github/workflows/frontend_release_gate.yml'
                or any(run.get(key, {}).get('full_name') != receipts.REPOSITORY
                       or run.get(key, {}).get('id') != receipts.REPOSITORY_ID
                       for key in ('repository', 'head_repository'))):
            continue
        event = os.environ.get('GITHUB_EVENT_NAME')
        if event in ('pull_request', 'push', 'workflow_dispatch') and run.get('event') != event:
            continue
        # The latest eligible producer is authoritative. Never wait out a known
        # failure or fall back to an older success while its replacement runs.
        if run.get('status') != 'completed':
            return None
        url = f"https://github.com/{receipts.REPOSITORY}/actions/runs/{run['id']}"
        attempt = managed_attempt(run)
        jobs = json.loads(receipts.github_bytes(f"actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100"))
        producers = [job for job in jobs.get('jobs', [])
                     if job.get('name') in ('frontend_release_gate', 'managed_orm')]
        if producers and all(job.get('conclusion') == 'skipped' for job in producers):
            # An unrelated label event selects neither producer and must not
            # shadow the current validation run for the same PR head.
            continue
        if not producers:
            raise ValueError(f"Managed ORM producer job identity missing: {url}")
        if run.get('conclusion') != 'success':
            raise ValueError(f"Managed ORM producer failed: {url} conclusion={run.get('conclusion')}")
        selected = [job for job in producers if job.get('conclusion') != 'skipped']
        if any(job.get('run_id') != run['id'] or job.get('run_attempt') != attempt
               or job.get('head_sha') != head or job.get('status') != 'completed'
               or job.get('conclusion') != 'success' for job in selected):
            raise ValueError(f"Managed ORM producer job does not bind successful attempt {attempt}: {url}")
        artifacts = json.loads(receipts.github_bytes(f"actions/runs/{run['id']}/artifacts?per_page=100"))
        for artifact in artifacts.get('artifacts', []):
            if artifact.get('name') == f"managed-orm-{run['id']}-{attempt}-{head}":
                # Resolve authoritative artifact metadata before downloading bytes.
                artifact = json.loads(receipts.github_bytes(f"actions/artifacts/{artifact['id']}"))
                return authenticate_managed_report(head, run, artifact,
                    receipts.github_bytes(f"actions/artifacts/{artifact['id']}/zip"), schedule_slot=schedule_slot)
        raise ValueError(f"Successful managed ORM producer has no required artifact: {url}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--record-managed', type=Path)
    parser.add_argument('--head')
    parser.add_argument('--discover-managed', action='store_true')
    parser.add_argument('--wait-managed-seconds', type=int, default=0)
    parser.add_argument('--accept-direct-managed-executions', action='store_true')
    parser.add_argument('--module')
    parser.add_argument('--receipts', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.record_managed:
        args.output.write_text(json.dumps(managed_report(args.head, args.record_managed.read_text()), indent=2) + '\n')
        return
    plan = json.loads(args.plan.read_text())
    rows = plan.get('changed_test_coverage', [])
    if args.module:
        print(','.join(module_execution_selectors(plan, args.module)))
        return
    if args.receipts is None or args.output is None:
        parser.error('receipt reconciliation requires --receipts and --output')
    sources = []
    for path in args.receipts.rglob('receipt.json'):
        receipt = json.loads(path.read_text())
        sources.append({
            'module': receipt['module'],
            'kind': receipt.get('kind', ''),
            'execution': receipt.get('execution', ''),
            'text': (path.parent / 'execution.log').read_text(),
        })
    rows = verify_logs(
        rows,
        sources,
        accept_direct_managed_executions=args.accept_direct_managed_executions,
    )
    managed = None
    if args.discover_managed and any(
        r['owner'] == MANAGED_TARGET and r['status'] == 'pending' for r in rows
    ):
        if not 0 <= args.wait_managed_seconds <= 7200:
            parser.error('managed evidence wait must be between 0 and 7200 seconds')
        schedule_slot = None
        wait_seconds = args.wait_managed_seconds
        if os.environ.get('GITHUB_EVENT_NAME') == 'schedule':
            run_id = os.environ['GITHUB_RUN_ID']
            if not run_id.isdigit():
                raise ValueError('invalid current scheduled run id')
            current = json.loads(receipts.github_bytes(f'actions/runs/{run_id}'))
            if current.get('head_sha') != plan['head'] or current.get('event') != 'schedule':
                raise ValueError('current scheduled run identity mismatch')
            schedule_slot = scheduled_slot(current['created_at'])
            # Bound the complete producer window, rather than adding two hours
            # after a four-hour shard. Aggregators allow 340 minutes in total.
            created = datetime.fromisoformat(current['created_at'].replace('Z', '+00:00')).timestamp()
            wait_seconds = max(0, min(wait_seconds, created + 300 * 60 - time.time()))
        deadline = time.monotonic() + wait_seconds
        while True:
            managed = discover_managed_evidence(plan['head'], schedule_slot=schedule_slot)
            if managed or time.monotonic() >= deadline:
                break
            print('Managed ORM evidence pending for exact candidate; waiting for the selected acceptance lane', flush=True)
            time.sleep(min(20, max(0, deadline - time.monotonic())))
        if managed:
            rows = [dict(r, status='executed_managed') if r['owner'] == MANAGED_TARGET and r['selector'] in managed['executed'] else r for r in rows]
    report = {'managed_evidence': managed, 'head': plan['head'], 'base': plan['base'], 'tests': rows,
              'pending': [row for row in rows if row['status'] == 'pending']}
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    if report['pending']:
        raise SystemExit('Changed tests lack execution evidence; see coverage report and owner entrypoints')


if __name__ == '__main__':
    main()
