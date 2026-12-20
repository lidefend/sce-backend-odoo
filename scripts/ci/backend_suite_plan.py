#!/usr/bin/env python3
"""Partition the existing backend scope; never cache or reduce test outcomes."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import fnmatch
import hashlib
import json
import math
import os
import re
import sys
import functools
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import backend_impact_plan as impact
import backend_test_scope as test_scope
import contract_mechanism_impact as mechanism_impact
import backend_changed_test_coverage as changed_coverage
import backend_test_receipt as execution_receipt
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ops'))
import evidence_scope

SUITE_NAMES = ('product', 'demo', 'acceptance')
MODULE_SETS_PATH = 'config/tenant/module_sets.v1.json'
MODULE_WEIGHTS_PATH = 'config/ci/backend_module_runtime_weights_v1.json'


def module_runtime_weights() -> dict[str, float]:
    """Load the reviewed fallback cost baseline; historical actuals override it."""
    path = Path(__file__).resolve().parents[2] / MODULE_WEIGHTS_PATH
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('invalid backend module runtime weights') from exc
    modules = data.get('modules')
    if data.get('schema_version') != 'backend-module-runtime-weights/v1' or not isinstance(modules, dict):
        raise ValueError('invalid backend module runtime weights schema')
    result = {}
    for name, value in modules.items():
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name)
                or type(value) not in (int, float) or not math.isfinite(value) or value <= 0):
            raise ValueError('invalid backend module runtime weight')
        result[name] = float(value)
    return result


def module_segment_limits() -> dict[str, int]:
    """Load reviewed heavy-module split points from the runtime authority."""
    path = Path(__file__).resolve().parents[2] / MODULE_WEIGHTS_PATH
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('invalid backend module runtime weights') from exc
    segments = data.get('module_segments', {})
    if not isinstance(segments, dict):
        raise ValueError('invalid backend module segments')
    result = {}
    for name, count in segments.items():
        if (not isinstance(name, str)
                or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name)
                or type(count) is not int
                or count < 2
                or count > 4):
            raise ValueError('invalid backend module segment limit')
        result[name] = count
    return result


def suite_modules(suite: str, modules: list[str], graph: dict, *, allow_empty: bool = False) -> list[str]:
    """Partition runnable modules by their delivery responsibility."""
    if suite not in SUITE_NAMES:
        raise ValueError(f'unsupported backend suite: {suite}')
    try:
        config = json.loads((impact.ROOT / MODULE_SETS_PATH).read_text(encoding='utf-8'))
        forbidden = set(config.get('forbidden_implicit_modules') or [])
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('invalid module-set authority') from exc
    selected = []
    for name in modules:
        if name not in graph:
            raise ValueError(f'runnable module missing from graph: {name}')
        prefix = str(graph[name].get('prefix') or '')
        if prefix.startswith('demo_addons/'):
            responsibility = 'demo'
        elif name in forbidden:
            responsibility = 'acceptance'
        else:
            responsibility = 'product'
        if responsibility == suite:
            selected.append(name)
    if not selected and not allow_empty:
        raise ValueError(f'backend suite has no runnable modules: {suite}')
    return selected


def partition(
    modules: list[str],
    limit: int = 4,
    durations: dict[str, float] | None = None,
    groups: list[list[str]] | None = None,
) -> list[dict]:
    if not modules or len(set(modules)) != len(modules):
        raise ValueError('scope must be nonempty and unique')
    if not 1 <= limit <= 4:
        raise ValueError('parallelism must be between one and four')
    if any(not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name) for name in modules):
        raise ValueError('invalid module name')
    if durations is None:
        durations = {}
    if not isinstance(durations, dict) or any(name not in modules for name in durations):
        raise ValueError('duration weights must be keyed by selected modules')
    for duration in durations.values():
        if (type(duration) not in (int, float) or not math.isfinite(duration)
                or duration < 0):
            raise ValueError('duration weights must be finite non-negative numbers')
    ordered = sorted(modules)
    units = []
    grouped = set()
    for group in groups or []:
        if not group or len(set(group)) != len(group) or not set(group) <= set(modules) or grouped & set(group):
            raise ValueError('affinity groups must be nonempty disjoint subsets of scope')
        units.append(sorted(group))
        grouped.update(group)
    units.extend([name] for name in ordered if name not in grouped)
    count = min(limit, len(units))
    # Keep pristine dependency consumers together. Historical sums deliberately
    # overestimate the shared preparation group; never claim estimated savings
    # as measured performance. Core/demo remain independently schedulable.
    weight = lambda unit: sum(float(durations.get(name, 1)) for name in unit)
    weighted = sorted(units, key=lambda unit: (-weight(unit), unit))
    buckets = [[] for _ in range(count)]
    loads = [0.0 for _ in range(count)]
    for unit in weighted:
        index = min(range(count), key=lambda candidate: (loads[candidate], len(buckets[candidate]), candidate))
        buckets[index].extend(unit)
        loads[index] += weight(unit)
    shards = [
        {
            'index': index,
            'modules': sorted(buckets[index]),
            'estimated_duration_seconds': loads[index],
        }
        for index in range(count)
    ]
    flattened = [name for shard in shards for name in shard['modules']]
    if sorted(flattened) != ordered or len(set(flattened)) != len(ordered):
        raise ValueError('shard union differs from selected scope')
    return shards


def partition_tasks(
    tasks: list[dict],
    limit: int = 4,
    groups: list[list[str]] | None = None,
) -> list[dict]:
    """Pack exact execution tasks while preserving module installation affinity."""
    if not tasks or not 1 <= limit <= 4:
        raise ValueError('execution tasks and bounded parallelism are required')
    modules = {task.get('module') for task in tasks}
    if any(not isinstance(module, str) for module in modules):
        raise ValueError('execution task module is invalid')
    executions = set()
    for task in tasks:
        module = task['module']
        execution = task.get('execution', '')
        test_tags = task.get('test_tags', '')
        duration = task.get('estimated_duration_seconds')
        if (not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', module)
                or (execution and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', execution))
                or not isinstance(test_tags, str)
                or (type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0)):
            raise ValueError('invalid execution task')
        key = (module, execution)
        if key in executions:
            raise ValueError('duplicate execution task')
        executions.add(key)
    units = []
    grouped = set()
    for group in groups or []:
        group_set = set(group)
        if (not group or len(group_set) != len(group)
                or not group_set <= modules or grouped & group_set):
            raise ValueError('affinity groups must be nonempty disjoint subsets of tasks')
        units.append([task for task in tasks if task['module'] in group_set])
        grouped.update(group_set)
    units.extend([[task] for task in tasks if task['module'] not in grouped])
    count = min(limit, len(units))
    unit_weight = lambda unit: sum(float(task['estimated_duration_seconds']) for task in unit)
    weighted = sorted(
        units,
        key=lambda unit: (
            -unit_weight(unit),
            sorted((task['module'], task.get('execution', '')) for task in unit),
        ),
    )
    buckets = [[] for _ in range(count)]
    loads = [0.0 for _ in range(count)]
    for unit in weighted:
        index = min(
            range(count),
            key=lambda candidate: (
                loads[candidate],
                len(buckets[candidate]),
                candidate,
            ),
        )
        buckets[index].extend(unit)
        loads[index] += unit_weight(unit)
    shards = []
    flattened = []
    for index, bucket in enumerate(buckets):
        ordered_tasks = sorted(
            bucket,
            key=lambda task: (task['module'], task.get('execution', ''), task.get('test_tags', '')),
        )
        flattened.extend((task['module'], task.get('execution', '')) for task in ordered_tasks)
        shards.append({
            'index': index,
            'modules': sorted({task['module'] for task in ordered_tasks}),
            'tasks': ordered_tasks,
            'estimated_duration_seconds': loads[index],
        })
    if len(flattened) != len(set(flattened)) or set(flattened) != executions:
        raise ValueError('execution task partition differs from selected tasks')
    return shards


def _active_test_class_counts(head: str, module: str) -> dict[str, int]:
    """Return classes imported by the module test package, by direct test count."""
    init_path = f'addons/{module}/tests/__init__.py'
    tree = ast.parse(impact.git('show', f'{head}:{init_path}'), filename=init_path)
    imported = []
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or node.level != 1:
            continue
        imported.extend(alias.name for alias in node.names)
    counts: Counter[str] = Counter()
    for test_module in sorted(set(imported)):
        path = f'addons/{module}/tests/{test_module}.py'
        source = impact.git('show', f'{head}:{path}')
        for row in changed_coverage.inventory(source, path):
            counts[row['class']] += 1
    if not counts:
        raise ValueError(f'segmented module has no active test classes: {module}')
    return dict(counts)


def _test_file_kind(head: str, path: str) -> str:
    """Classify one test file through the same inventory used by execution."""
    rows = changed_coverage.inventory(impact.git('show', f'{head}:{path}'), path)
    kinds = {row.get('kind') for row in rows}
    if kinds not in ({'orm'}, {'python'}):
        raise ValueError(f'test file has ambiguous execution kind: {path}')
    return next(iter(kinds))


def segment_class_counts(
    class_counts: dict[str, int],
    *,
    module: str,
    total_duration_seconds: float,
    limit: int,
) -> list[dict]:
    """Partition active classes deterministically by direct test-method count."""
    if (not class_counts or not 2 <= limit <= 4
            or any(not isinstance(name, str) or type(count) is not int or count <= 0
                   for name, count in class_counts.items())):
        raise ValueError('invalid test-class segmentation input')
    count = min(limit, len(class_counts))
    buckets = [[] for _ in range(count)]
    loads = [0 for _ in range(count)]
    for name, method_count in sorted(class_counts.items(), key=lambda item: (-item[1], item[0])):
        index = min(range(count), key=lambda candidate: (loads[candidate], candidate))
        buckets[index].append(name)
        loads[index] += method_count
    total_methods = sum(class_counts.values())
    segments = []
    for index, classes in enumerate(buckets):
        if not classes:
            raise ValueError('segmented test class partition contains an empty segment')
        ordered = sorted(classes)
        segments.append({
            'id': f'{module}__part_{index}',
            'classes': ordered,
            'test_tags': ','.join(f'*/{module}:{name}' for name in ordered),
            'test_method_count': loads[index],
            'estimated_duration_seconds': (
                float(total_duration_seconds) * loads[index] / total_methods
            ),
        })
    return segments


def independent_audit_policy(base: str, changed_paths: list[str], modules: list[str]) -> dict:
    """Separate explicit configuration audits from ordinary mechanism coverage."""
    data = json.loads((Path(__file__).resolve().parents[2] / MODULE_WEIGHTS_PATH).read_text())
    declared = data.get('independent_audits', {})
    rows = []
    for module in sorted(set(modules) & set(declared)):
        for audit in declared[module]:
            if (not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', audit.get('class', ''))
                    or not audit.get('path', '').startswith(f'addons/{module}/tests/')
                    or not audit.get('target', '').startswith('verify.')):
                raise ValueError('invalid independent audit declaration')
            runtime_inputs = audit.get('runtime_inputs', [])
            contract_generation_inputs = audit.get('contract_generation_inputs', [])
            if (
                not isinstance(runtime_inputs, list)
                or any(
                    not isinstance(path, str)
                    or not path.startswith('addons/')
                    or '/tests/' in path
                    for path in runtime_inputs
                )
            ):
                raise ValueError('invalid independent audit runtime input')
            if (
                not isinstance(contract_generation_inputs, list)
                or any(
                    not isinstance(path, str)
                    or not path
                    or path.startswith('/')
                    or '..' in Path(path).parts
                    or '/tests/' in path
                    for path in contract_generation_inputs
                )
            ):
                raise ValueError('invalid independent audit contract generation input')
            covered_runtime_inputs = sorted(set(runtime_inputs) & set(changed_paths))
            reason = (
                'explicit_full_suite'
                if not base
                else 'audit_implementation_changed'
                if audit['path'] in changed_paths
                else 'runtime_input_covered'
                if covered_runtime_inputs
                else 'independent_full_configuration_audit'
            )
            rows.append({
                **audit,
                'module': module,
                'runtime_inputs': runtime_inputs,
                'covered_runtime_inputs': covered_runtime_inputs,
                'contract_generation_inputs': contract_generation_inputs,
                'covered_contract_generation_inputs': sorted(
                    set(contract_generation_inputs) & set(changed_paths)
                ),
                'included': reason != 'independent_full_configuration_audit',
                'reason': reason,
            })
    return {'audits': rows, 'excluded_classes': {
        module: sorted(row['class'] for row in rows if row['module'] == module and not row['included'])
        for module in sorted({row['module'] for row in rows if not row['included']})}}


def execution_tasks(
    head: str,
    modules: list[str],
    durations: dict[str, float],
    *,
    segment_limits: dict[str, int] | None = None,
    excluded_audits: dict[str, list[str]] | None = None,
) -> tuple[list[dict], dict[str, list[dict]]]:
    """Build module or exact test-class tasks and the manifest that proves coverage."""
    limits = module_segment_limits() if segment_limits is None else segment_limits
    tasks = []
    manifest = {}
    for module in sorted(modules):
        limit = limits.get(module)
        excluded = (excluded_audits or {}).get(module, [])
        if not limit:
            tasks.append({
                'module': module,
                'execution': '',
                'test_tags': ','.join([f'/{module}', *[f'-*/{module}:{name}' for name in excluded]]) if excluded else '',
                'estimated_duration_seconds': float(durations.get(module, 1)),
            })
            continue
        segments = segment_class_counts(
            {name: count for name, count in _active_test_class_counts(head, module).items() if name not in excluded},
            module=module,
            total_duration_seconds=float(durations.get(module, 1)),
            limit=limit,
        )
        manifest[module] = segments
        for segment in segments:
            tasks.append({
                'module': module,
                'execution': segment['id'],
                'test_tags': segment['test_tags'],
                'test_method_count': segment['test_method_count'],
                'estimated_duration_seconds': segment['estimated_duration_seconds'],
            })
    return tasks, manifest


def shard_task_rows(plan: dict) -> list[dict]:
    rows = []
    for shard in plan.get('shards', []):
        tasks = shard.get('tasks')
        if tasks is None:
            tasks = [{
                'module': module,
                'execution': '',
                'test_tags': '',
            } for module in shard.get('modules', [])]
        rows.extend(tasks)
    return rows


def preparation_groups(graph: dict, modules: list[str]) -> list[list[str]]:
    """Installation affinity comes only from manifests, never test imports."""
    if os.environ.get('TEST_TAGS_INPUT'):
        return []  # explicit selectors retain independent fresh installations
    consumers = []
    for module in sorted(modules):
        if module in ('smart_construction_core', 'smart_construction_demo'):
            continue
        pending, seen = [module], set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if name == 'smart_construction_core':
                consumers.append(module)
                break
            pending.extend(graph.get(name, {}).get('manifest_depends', ()))
    return [consumers] if len(consumers) > 1 else []


# Known execution dependencies supplement the existing selector; this inventory
# does not certify imports, external packages, dynamic contracts or SQL reads.
EXECUTION_INPUTS = impact.GLOBAL + ('scripts/ci/backend_suite_plan.py',
    'scripts/ci/backend_test_scope.py',
    'scripts/ci/contract_mechanism_impact.py', 'config/ci/contract_mechanism_impact_v1.json',
    'config/ci/contract_generation_mechanisms_v1.json',
    'scripts/ops/evidence_scope.py', 'scripts/ci/backend_changed_test_coverage.py', 'scripts/ci/scheduled_validation.py',
    'scripts/ci/ci_risk_classifier.py', 'config/ci/risk_tiering_v1.json',
    'scripts/ci/backend_test_receipt.py',
    'scripts/common/**', 'scripts/_lib/**',
    'scripts/render_odoo_conf.py', 'config/requirements-test.txt')


def inventory_from_tree(graph: dict, modules: list[str], entries: dict) -> dict:
    targets = {}; used = set()
    shared = {path for path in entries if any(fnmatch.fnmatchcase(path,p) for p in EXECUTION_INPUTS)}
    for name in sorted(modules):
        if name not in graph:
            raise ValueError('inventory target absent: ' + name)
        closure = set(); external = set(); pending = [name]
        while pending:
            current = pending.pop()
            if current in closure or current in external:
                continue
            if current not in graph:
                external.add(current)
                continue
            closure.add(current)
            pending.extend(graph[current]['depends'])
        prefixes = tuple(graph[m]['prefix'] for m in sorted(closure))
        reads = {path for m in closure for path in graph[m].get('file_inputs', [])}
        paths = sorted(shared | {path for path in entries if path.startswith(prefixes)} | (reads & entries.keys()))
        unresolved = sorted({site for m in closure for site in graph[m].get('unresolved_file_reads', [])})
        unresolved_imports = sorted({site for m in closure for site in graph[m].get('unresolved_imports', [])})
        unresolved_sql = sorted({site for m in closure for site in graph[m].get('unresolved_sql', [])})
        missing = sorted(reads - entries.keys())
        special = [path for path in paths if entries[path]['mode'] not in ('100644','100755') or entries[path]['kind'] != 'blob']
        external_imports = sorted({pkg for m in closure for pkg in graph[m].get('external_imports', [])})
        sql_reads = sorted({digest for m in closure for digest in graph[m].get('sql_reads', [])})
        dependency_blockers = []
        if unresolved:
            dependency_blockers.append('unresolved_file_reads')
        if unresolved_imports:
            dependency_blockers.append('unresolved_python_imports')
        if unresolved_sql:
            dependency_blockers.append('unresolved_sql_execute_sites')
        if missing:
            dependency_blockers.append('missing_file_inputs')
        if special:
            dependency_blockers.append('special_git_entries')
        closure_complete = not dependency_blockers
        identity = {'files':{path:entries[path] for path in paths}, 'declared_modules':sorted(closure),
                    'external_modules':sorted(external), 'external_imports':external_imports,
                    'sql_reads':sql_reads, 'unresolved_file_reads':unresolved,
                    'unresolved_imports':unresolved_imports, 'unresolved_sql':unresolved_sql,
                    'missing_file_inputs':missing, 'special_git_entries':special}
        targets[name] = {'target':name,'declared_module_closure':sorted(closure),
            'input_paths':paths,'direct_test_file_inputs':sorted(graph[name].get('file_inputs', [])),
            'known_inputs_sha256':hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
            'external_modules':sorted(external),'external_imports':external_imports,
            'sql_reads':sql_reads,'unresolved_file_reads':unresolved,
            'unresolved_imports':unresolved_imports,'unresolved_sql':unresolved_sql,
            'missing_file_inputs':missing,'special_git_entries':special,
            'static_inputs_resolved':closure_complete,
            'dependency_closure_complete':False,'reuse_ready':False,
            'blockers':dependency_blockers + ['dynamic_dependency_closure_not_certified']}
        used.update(paths)
    return {'schema':'backend-known-input-inventory/v1','targets':targets,
            'files':{path:entries[path] for path in sorted(used)},'reuse_authority':False}


def target_input_inventory(head: str, graph: dict, modules: list[str]) -> dict:
    entries = {}
    for item in impact.git('ls-tree','-r','-z',head).split('\0'):
        if not item:
            continue
        metadata,path = item.split('\t',1)
        mode,kind,oid = metadata.split(' ')
        if path in entries or not re.fullmatch('[0-9a-f]{40}',oid):
            raise ValueError('invalid exact tree inventory')
        entries[path] = {'mode':mode,'kind':kind,'oid':oid}
    return inventory_from_tree(graph,modules,entries)


def build_plan(
    base: str,
    head: str,
    override: str = '',
    *,
    suite: str = 'product',
    include_inputs: bool = False,
) -> dict:
    head = impact.git('rev-parse', '--verify', head + '^{commit}').strip()
    after = impact.snapshot(head)
    deleted_paths: list[str] = []
    if base:
        if suite != 'product':
            raise ValueError('impact-scoped execution only supports the product suite')
        if override:
            raise ValueError('premerge scope cannot be overridden')
        base = impact.git('rev-parse', '--verify', base + '^{commit}').strip()
        paths = impact.git('diff', '--no-renames', '--name-only', base, head, '--').splitlines()
        deleted_paths = impact.git(
            'diff', '--no-renames', '--diff-filter=D', '--name-only',
            base, head, '--',
        ).splitlines()
        selected = impact.select(paths, impact.snapshot(base), after)
        owned_modules = suite_modules(suite, selected['modules'], after, allow_empty=True)
        selected = {
            **selected,
            'modules': owned_modules,
            'responsibility_excluded_modules': sorted(set(selected['modules']) - set(owned_modules)),
        }
        if not owned_modules:
            # An incremental product partition may legitimately be empty when
            # only a separately owned fixture/demo (or no ORM module) changed.
            # Full explicit suites remain nonzero; this plan emits no shards
            # and is reported as not_applicable, never as executed tests.
            selected['reasons'] = list(selected.get('reasons') or []) + ['no_product_modules_after_partition']
    else:
        # Preserve the original nightly/dispatch discovery: a manifest and
        # tests directory, including non-installable pure-Python test modules.
        directories = set(impact.git('ls-tree', '-r', '-d', '--name-only', head,
                                     '--', 'addons', 'demo_addons').splitlines())
        runnable = sorted(name for name, data in after.items()
                          if data['prefix'] + 'tests' in directories)
        modules = suite_modules(suite, runnable, after)
        selected = {'modules': modules, 'mode': 'full', 'reasons': ['explicit_full']}
        if override:
            modules = override.replace(',', ' ').split()
            if not modules or any(name not in selected['modules'] for name in modules):
                raise ValueError('override contains a module without runnable tests')
            selected.update(modules=modules, mode='explicit_override', reasons=['owner_dispatch_override'])
    groups = preparation_groups(after, selected['modules'])
    weights = module_runtime_weights()
    durations = {
        name: weights[name]
        for name in selected['modules']
        if name in weights
    }
    audit_policy = independent_audit_policy(base, paths if base else [], selected['modules'])
    tasks, module_segments = execution_tasks(head, selected['modules'], durations,
                                             excluded_audits=audit_policy['excluded_classes'])
    shards = partition_tasks(tasks, groups=groups) if selected['modules'] else []
    plan = {**selected, 'base': base, 'head': head, 'suite': suite, 'scope_mode': 'full',
            'changed_deletions': sorted(deleted_paths),
            'independent_audits': audit_policy,
            'preparation_groups': groups,
            'module_segments': module_segments,
            'shards': shards}
    plan['shard_scheduling'] = {
        'method': 'dependency_affinity_and_test_class_segments_then_longest_processing_time',
        'estimate_policy': 'observed_module_seconds_allocated_by_active_test_methods',
        'duration_source': 'authenticated_history_then_observed_baseline',
        'weighted_modules': sorted(durations),
        'segmented_modules': sorted(module_segments),
    }
    module_scope = set(plan['modules'])
    coverage = changed_coverage.changed_tests(base, head)
    if not base and changed_coverage.MANAGED_MODULE in module_scope:
        coverage = changed_coverage.managed_tests(head)
    plan['changed_test_coverage'] = [
        row for row in coverage
        if row.get('module') in module_scope
    ]
    if include_inputs:
        plan['input_inventory'] = target_input_inventory(head,after,plan['modules'])
    return plan


def focused_scope(plan: dict, rows: list[dict]) -> tuple[list[str], dict[str, list[str]], str]:
    """Select exact changed backend tests while retaining the impact-safe module set."""
    if not isinstance(plan, dict) or not isinstance(plan.get('modules'), list):
        raise ValueError('focused scope requires a planned module set')
    by_module: dict[str, set[str]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get('owner') != 'backend_suite':
            continue
        module = row.get('module')
        selector = row.get('execution_selector')
        if module not in plan['modules']:
            raise ValueError('focused test module is outside the impact-safe module scope')
        if (
            not isinstance(selector, str)
            or not selector.startswith('*/' + str(module) + ':')
            or selector.count('.') < 1
        ):
            raise ValueError('focused backend test selector is invalid')
        selectors = by_module.setdefault(module, set())
        if row.get('kind') != 'python':
            selectors.add(selector)
    modules = sorted(by_module)
    selectors = {module: sorted(by_module[module]) for module in modules if by_module[module]}
    return modules, selectors, ('focused' if modules else 'full_fallback_no_changed_tests')


def module_changes_are_test_only(
    module: str,
    paths: list[str],
    deleted_paths: set[str] | None = None,
) -> bool:
    """Return true only for direct changed test modules under module/tests."""
    prefixes = (f'addons/{module}/', f'demo_addons/{module}/')
    relevant = [path for path in paths if path.startswith(prefixes)]
    if not relevant:
        return False
    deletions = deleted_paths or set()
    for path in relevant:
        if path in deletions:
            return False
        prefix = next(value for value in prefixes if path.startswith(value))
        relative = path[len(prefix):]
        if not re.fullmatch(r'tests/test[A-Za-z0-9_.-]*\.py', relative):
            return False
    return True



def added_test_registration_only(path: str, paths: list[str], base: str, head: str) -> bool:
    return test_scope.added_test_registration_only(path, paths, base, head, root=impact.ROOT)


def changed_test_modules(paths: list[str], deleted_paths: set[str], *,
                         base: str = '', head: str = '') -> set[str] | None:
    """Return direct changed test modules, or None when any backend input is not one."""
    modules: set[str] = set()
    for path in paths:
        parts = path.split('/')
        if not parts or parts[0] not in impact.ROOTS:
            continue
        match = re.fullmatch(
            r'(?:addons|demo_addons)/([A-Za-z_][A-Za-z0-9_]*)/'
            r'tests/test[A-Za-z0-9_.-]*\.py',
            path,
        )
        if match is None:
            if re.fullmatch(r'(?:addons|demo_addons)/[A-Za-z_][A-Za-z0-9_]*/tests/__init__\.py', path) and added_test_registration_only(path, paths, base, head):
                modules.add(parts[1])
                continue
            return None
        if path in deleted_paths:
            return None
        modules.add(match.group(1))
    return modules


def changed_runtime_modules(paths: list[str], deleted_paths: set[str]) -> set[str]:
    """Return backend modules with changed non-test runtime inputs."""
    modules: set[str] = set()
    for path in paths:
        match = re.fullmatch(
            r'(?:addons|demo_addons)/([A-Za-z_][A-Za-z0-9_]*)/(.+)',
            path,
        )
        if match is None:
            continue
        module, relative = match.groups()
        if not relative.startswith('tests/'):
            modules.add(module)
    return modules


def _changed_test_identity(row: dict) -> tuple:
    execution_selector = row.get('execution_selector')
    if execution_selector:
        return (execution_selector,)
    module = row.get('module')
    class_name = row.get('class')
    method = row.get('method')
    if module and class_name and method:
        return (f'*/{module}:{class_name}.{method}',)
    return (row.get('path'), row.get('selector'))


def _nonselected_rows(rows: list[dict], selected: list[dict]) -> list[dict]:
    selected_keys = {_changed_test_identity(row) for row in selected}
    return [
        row for row in rows
        if _changed_test_identity(row) not in selected_keys
    ]


def _product_fact_closure_row(closure: dict) -> dict:
    selector = closure['selector']
    class_name, method = selector.split(':', 1)[1].split('.', 1)
    return {
        'path': closure['test_path'],
        'module': closure['module'],
        'class': class_name,
        'method': method,
        'kind': 'orm',
        'selector': selector[1:] if selector.startswith('*') else selector,
        'execution_selector': selector,
        'owner': 'backend_suite',
        'status': 'pending',
    }


def build_focused_plan(base: str, head: str, *, include_inputs: bool = False) -> dict:
    """Select test-only changes exactly; runtime scope needs dependency proof.

    Editing a test in the same module does not prove coverage of changed runtime
    facts or their consumers. Without an exact result/dependency mapping,
    report the specific unresolved source scope; never schedule full modules.
    """
    if not base:
        raise ValueError('focused backend plan requires an integration base')
    complete = build_plan(base, head, include_inputs=include_inputs)
    closure = mechanism_impact.product_fact_closure_scope(
        complete.get('changed_paths') or [],
        root=impact.ROOT,
        base=base,
        head=head,
    )
    if closure:
        module = closure['module']
        changed_paths = set(complete.get('changed_paths') or [])
        closure_paths = set(closure.get('paths') or [])
        if not closure_paths or not closure_paths <= changed_paths:
            raise ValueError('product fact closure paths are outside backend changed inputs')
        rows = complete.get('changed_test_coverage') or []
        selected_rows = [
            row for row in rows
            if row.get('execution_selector') == closure['selector']
        ]
        mechanism_impact.assert_product_fact_closure_selectors(
            closure,
            closure['selectors'],
        )
        if not selected_rows:
            # Demo-only changes are partitioned out of the product suite while
            # still triggering the sole product-fact closure method. The
            # closure policy is the authority for that cross-module proof.
            selected_rows = [_product_fact_closure_row(closure)]
        tasks, _ = execution_tasks(head, [module], {}, segment_limits={})
        complete.update(
            scope_mode='focused',
            modules=[module],
            excluded=sorted((set(complete.get('excluded', [])) | set(complete['modules'])) - {module}),
            preparation_groups=[],
            module_segments={},
            shards=partition_tasks(tasks),
            focused_modules=[module],
            focused_selectors={module: closure['selectors']},
            focused_orm_files={module: [closure['test_path']]},
            focused_python_files={},
            focused_reason='product_fact_closure_only',
            configuration_fact_scope=None,
            generation_baseline_scope=None,
            product_fact_closure_scope=closure,
            nonselected_changed_tests=_nonselected_rows(rows, selected_rows),
            changed_test_coverage=selected_rows,
        )
        return complete
    modules, selectors, mode = focused_scope(
        complete,
        complete.get('changed_test_coverage') or [],
    )
    changed_paths = complete.get('changed_paths') or []
    configuration = mechanism_impact.native_configuration_scope(
        changed_paths, root=impact.ROOT, base=base, head=head)
    if configuration and not complete.get('reasons'):
        module = configuration['module']
        if module not in complete['modules']:
            raise ValueError('configuration owner missing from backend impact scope')
        tasks, _ = execution_tasks(head, [module], {}, segment_limits={})
        complete.update(
            scope_mode='focused', modules=[module],
            excluded=sorted((set(complete.get('excluded', [])) | set(complete['modules'])) - {module}),
            preparation_groups=[], module_segments={},
            shards=partition_tasks(tasks), focused_modules=[module],
            focused_selectors={module: configuration.get('selectors', [configuration['selector']])},
            focused_orm_files={module: [configuration['test_path']]}, focused_python_files={},
            focused_reason=configuration['reason'], configuration_fact_scope=configuration,
        )
        return complete
    baseline = mechanism_impact.reviewed_generation_baseline(root=impact.ROOT, base=base, head=head)
    if baseline:
        module = baseline['module']
        selected_rows = []
        for path, methods in baseline['tests'].items():
            rows = changed_coverage.inventory(impact.git('show', head + ':' + path), path)
            selected_rows.extend(row for row in rows if row['class'] + '.' + row['method'] in methods)
        if len(selected_rows) != len(baseline['selectors']):
            raise ValueError('reviewed generation baseline assertion missing')
        tasks, _ = execution_tasks(head, [module], {}, segment_limits={})
        complete.update(
            scope_mode='focused', modules=[module],
            excluded=sorted((set(complete.get('excluded', [])) | set(complete['modules'])) - {module}),
            preparation_groups=[], module_segments={}, shards=partition_tasks(tasks),
            focused_modules=[module], focused_selectors={module: baseline['selectors']},
            focused_orm_files={module: sorted(baseline['tests'])}, focused_python_files={},
            focused_reason='reviewed_generation_baseline', generation_baseline_scope=baseline,
            nonselected_changed_tests=_nonselected_rows(
                complete.get('changed_test_coverage', []),
                selected_rows,
            ),
            changed_test_coverage=selected_rows,
        )
        return complete
    deleted_paths = set(complete.get('changed_deletions') or [])
    direct_test_modules = changed_test_modules(changed_paths, deleted_paths, base=base, head=head)
    runtime_modules = changed_runtime_modules(changed_paths, deleted_paths)
    backend_deleted_paths = {
        path
        for path in deleted_paths
        if path.startswith(('addons/', 'demo_addons/', 'customer_addons/'))
    }
    runtime_inputs = {
        path
        for path in changed_paths
        if path.startswith(('addons/', 'demo_addons/'))
        and '/tests/' not in path
    }
    covered_runtime_inputs = {
        path
        for audit in (complete.get('independent_audits') or {}).get('audits', [])
        if audit.get('included')
        for path in audit.get('covered_runtime_inputs', [])
    }
    generation_input_modules = {
        audit['module']
        for audit in (complete.get('independent_audits') or {}).get('audits', [])
        if audit.get('included') and audit.get('covered_contract_generation_inputs')
    }
    covered_generation_inputs = {
        path
        for audit in (complete.get('independent_audits') or {}).get('audits', [])
        if audit.get('included')
        for path in audit.get('covered_contract_generation_inputs', [])
    }
    generation_only = (
        bool(runtime_inputs)
        and runtime_inputs.issubset(covered_generation_inputs)
        and bool(generation_input_modules)
    )
    if generation_only:
        modules = sorted(generation_input_modules)
        selectors = {}
    changed_test_modules_with_coverage = {
        row.get('module')
        for row in complete.get('changed_test_coverage') or []
        if row.get('owner') == 'backend_suite' and row.get('path')
    }
    covered_test_modules = (
        generation_input_modules
        if generation_only
        else changed_test_modules_with_coverage
    )
    if runtime_inputs:
        focused_coverage = (
            (
                runtime_inputs.issubset(covered_runtime_inputs)
                or generation_only
            )
            and covered_test_modules == set(modules)
            and backend_deleted_paths.issubset(covered_runtime_inputs)
        )
    else:
        focused_coverage = (
            direct_test_modules == set(modules)
            and not backend_deleted_paths
        )
    if (
        (mode == 'focused' or generation_only)
        and set(modules) <= set(complete['modules'])
        and focused_coverage
        and not complete.get('reasons')
    ):
        focused_module_set = set(modules)
        # New registrations select whole classes, including inherited methods.
        # Their source proof already rejects every class absent from inventory.
        registered_modules = {path.split('/')[1] for path in changed_paths
                              if path.endswith('/tests/__init__.py')}
        for module in registered_modules:
            if module in selectors:  # pure Python tests execute their whole files
                selectors[module] = sorted({value.split('.', 1)[0] for value in selectors[module]})
        focused_orm_files: dict[str, set[str]] = {}
        focused_python_files: dict[str, set[str]] = {}
        for row in complete.get('changed_test_coverage') or []:
            path = row.get('path')
            if row.get('module') not in focused_module_set or not isinstance(path, str):
                continue
            destination = (
                focused_python_files
                if row.get('kind') == 'python'
                else focused_orm_files
            )
            destination.setdefault(row['module'], set()).add(path)
        groups = [
            [module for module in group if module in focused_module_set]
            for group in complete.get('preparation_groups', [])
        ]
        groups = [group for group in groups if len(group) > 1]
        # An included independent audit means its whole class, even when only
        # a sibling regression or one wrapper changed in the same source file.
        for audit in (complete.get('independent_audits') or {}).get('audits', []):
            if audit['included'] and audit['module'] in focused_module_set:
                module = audit['module']
                selectors[module] = sorted(set(selectors.get(module, [])) | {f"*/{module}:{audit['class']}"})
                known_kinds = {
                    row.get('path'): row.get('kind')
                    for row in complete.get('changed_test_coverage') or []
                    if row.get('path') and row.get('kind')
                }
                file_kind = (
                    audit.get('kind')
                    or known_kinds.get(audit['path'])
                    or _test_file_kind(head, audit['path'])
                )
                destination = (
                    focused_python_files
                    if file_kind == 'python'
                    else focused_orm_files
                )
                destination.setdefault(module, set()).add(audit['path'])
        tasks, _module_segments = execution_tasks(
            head,
            modules,
            {},
            segment_limits={},
        )
        complete.update(
            scope_mode='focused',
            modules=modules,
            preparation_groups=groups,
            module_segments={},
            shards=partition_tasks(tasks, groups=groups),
            focused_modules=modules,
            focused_selectors=selectors,
            focused_orm_files={
                module: sorted(paths)
                for module, paths in sorted(focused_orm_files.items())
            },
            focused_python_files={
                module: sorted(paths)
                for module, paths in sorted(focused_python_files.items())
            },
            focused_reason=(
                'contract_generation_inputs_covered'
                if generation_only
                else 'test_only_changed_tests'
            ),
        )
    if complete.get('scope_mode') != 'focused' and complete.get('modules'):
        scope = mechanism_impact.assess(changed_paths, root=impact.ROOT, base=base, head=head)
        uncovered_runtime_inputs = sorted(runtime_inputs - covered_runtime_inputs)
        gaps = {'reason': 'precise_validation_mapping_required',
                'base': base, 'head': head,
                'contract_generation': [p for p, factors in scope['factor_hits'].items()
                                        if set(factors) & {'generation_and_resolution', 'registered_mechanisms', 'protocol_schema', 'extension_wiring', 'runtime_dependencies', 'shared_mechanism_dependencies'}],
                'runtime_dispatch': [p for p, factors in scope['factor_hits'].items()
                                     if set(factors) & {'runtime_dispatch', 'runtime_dependencies', 'shared_mechanism_dependencies'}],
                'configuration_facts': scope['configuration_facts'],
                'unmapped_runtime_inputs': uncovered_runtime_inputs,
                'unresolved_inputs': complete.get('reasons', [])}
        raise ValueError(json.dumps(gaps, sort_keys=True))
    return complete


def compare_candidate_history(plan: dict, previous_heads: list[str]) -> dict:
    """Search source-input history per target, without authorizing execution reuse.

    Candidates may come from PR/branch iterations or the same-SHA retry. Only
    exact current/ancestor commits are supported here; a rebase or unrelated
    branch needs additional provenance and is refused, never silently ignored.
    History inventories are observations, not successful test receipts.
    """
    head = plan['head']
    if not previous_heads or not all(isinstance(value, str) and re.fullmatch('[0-9a-f]{40}', value)
                                    for value in [head, *previous_heads]):
        raise ValueError('history comparison requires exact candidate commits')
    distances = {}
    for previous in sorted(set(previous_heads)):
        impact.git('merge-base', '--is-ancestor', previous, head)
        distances[previous] = int(impact.git('rev-list', '--count', previous + '..' + head).strip())
    ordered = sorted(distances, key=lambda sha: (distances[sha], sha))
    modules = plan['modules']
    after = target_input_inventory(head, impact.snapshot(head), modules)
    histories = {}
    for previous in ordered:
        graph = impact.snapshot(previous)
        histories[previous] = target_input_inventory(previous, graph,
                                 [name for name in modules if name in graph])
    check = 'backend.module.known_inputs'
    decisions = []
    for name in modules:
        new = after['targets'][name]
        available = [sha for sha in ordered if name in histories[sha]['targets']]
        matching = [sha for sha in available if histories[sha]['targets'][name]['known_inputs_sha256']
                    == new['known_inputs_sha256']]
        selected = next(iter(matching or available), None)
        before = histories[selected] if selected else {'targets': {}, 'files': {}}
        old = before['targets'].get(name)
        document = {'schema': evidence_scope.UNITS_SCHEMA, 'check': check,
                    'identity': {'scope': 'known_source_inputs_only'},
                    'units': [{'id': name, 'fingerprint': new['known_inputs_sha256'], 'required': True}]}
        ledger = {'schema': evidence_scope.LEDGER_SCHEMA, 'check': check,
                  'identity': document['identity'], 'units': {
                      name: {'fingerprint': old['known_inputs_sha256'], 'status': 'observed'}
                  } if old else {}}
        verdict = evidence_scope.plan_units(document, ledger)
        paths = set(new['input_paths']) | set(old['input_paths'] if old else [])
        changed = sorted(path for path in paths
                         if before['files'].get(path) != after['files'].get(path))
        must_run = name in verdict['affected']
        decisions.append({
            'target': name, 'decision': 'RUN' if must_run else 'BLOCK',
            'reason': ('no_previous_target' if old is None else 'known_inputs_changed') if must_run
                      else 'known_inputs_equal_but_authenticated_reuse_evidence_missing',
            'input_comparison_candidate': selected,
            'input_matching_candidates': matching,
            'same_candidate_retry': selected == head,
            'previous_input_fingerprint': old['known_inputs_sha256'] if old else None,
            'input_fingerprint': new['known_inputs_sha256'], 'changed_known_inputs': changed,
            'previous_receipt': None, 'required_evidence': new['blockers'],
            'estimated_saved_time': 0, 'actual_duration': None,
        })
    return {'schema': 'backend-candidate-comparison/v1', 'mode': 'shadow_only',
            'integration_base': plan['base'], 'head': head,
            'candidate_history': ordered, 'candidate_distance': distances,
            'history_order': 'matching_inputs_first_then_git_distance_then_sha',
            'previous_candidate_execution_verified': False,
            'integration_modules': list(modules), 'decisions': decisions,
            'counts': {key: sum(row['decision'] == key for row in decisions)
                       for key in ('RUN', 'REUSE', 'BLOCK')},
            'execution_selection_changed': False, 'reuse_authority': False,
            'evidence_engine': verdict['schema'],
            'limitations': ['source_comparison_not_receipt_selection',
                           'run_attempt_success_environment_and_scope_not_verified',
                           'non_ancestor_history_not_supported']}


def compare_previous_candidate(plan: dict, previous_head: str) -> dict:
    result = compare_candidate_history(plan, [previous_head])
    result['incremental_base'] = previous_head
    return result


def select_historical_receipts(plan: dict, locators: list[dict]) -> dict:
    """Authenticate remote target results before choosing a history reference.

    Locators are untrusted addresses, not verdicts. Source authentication does
    not certify full dependencies/environment; this stage never authorizes skip.
    """
    if not isinstance(locators, list) or len(locators) > 256:
        raise ValueError('receipt history must be a bounded list')
    fields = {'head', 'module', 'run_id', 'attempt', 'artifact_id', 'shard'}
    modules, head = plan['modules'], plan['head']
    if not isinstance(head, str) or not re.fullmatch('[0-9a-f]{40}', head):
        raise ValueError('exact current candidate required')
    for item in locators:
        if (not isinstance(item, dict) or set(item) != fields
                or not isinstance(item['head'], str) or not re.fullmatch('[0-9a-f]{40}', item['head'])
                or item['module'] not in modules
                or any(type(item[k]) is not int or item[k] <= 0 for k in ('run_id', 'attempt', 'artifact_id'))
                or type(item['shard']) is not int or item['shard'] < 0):
            raise ValueError('invalid history locator; no producer verdict fields accepted')
    unique = {json.dumps(item, sort_keys=True): item for item in locators}
    current = target_input_inventory(head, impact.snapshot(head), modules)
    accepted, rejected = {name: [] for name in modules}, []
    now = datetime.now(timezone.utc)
    # Request-local byte cache only: repeated module lookups share archive GETs.
    # Nothing is persisted or treated as a reusable test result by this cache.
    fetch = functools.lru_cache(maxsize=8)(execution_receipt.github_bytes)
    for key in sorted(unique):
        item = unique[key]
        try:
            # Reuse is decided by verifiable input equivalence, not Git ancestry.
            # A sibling branch with identical content-addressed inputs is a valid
            # reuse source; verify_github_origin binds the platform run/source
            # tree and receipt_reuse_authorized then requires independent closure
            # attestation, so ancestry adds no safety and only blocks reuse.
            verified = execution_receipt.verify_github_origin(
                run_id=item['run_id'], attempt=item['attempt'], artifact_id=item['artifact_id'],
                shard=item['shard'], expected_head=item['head'], module=item['module'], now=now, fetch=fetch)
            scope = verified.get('scope_plan') or {}
            fingerprint = scope.get('known_inputs_sha256')
            if (verified.get('integrity') != 'verified' or verified.get('platform_origin') != 'verified'
                    or verified.get('module') != item['module'] or verified.get('source_head') != item['head']
                    or scope.get('target') != item['module']
                    or not isinstance(fingerprint, str) or not re.fullmatch('[0-9a-f]{64}', fingerprint)):
                raise ValueError('authenticated target input binding missing')
            issued = datetime.fromisoformat(verified['issued_at'])
            if issued.tzinfo is None:
                raise ValueError('receipt issue time lacks timezone')
            accepted[item['module']].append((item, verified, issued))
        except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as exc:
            # A hash-authenticated archive may still contain malformed producer
            # JSON. Reject that candidate without hiding older valid results.
            rejected.append({'locator': item, 'reason': type(exc).__name__ + ': ' + str(exc)})
    decisions = []
    for name in modules:
        target = current['targets'][name]
        fingerprint = target['known_inputs_sha256']
        candidates = sorted(accepted[name], key=lambda row: (
            row[1]['scope_plan']['known_inputs_sha256'] == fingerprint, row[2],
            row[0]['run_id'], row[0]['attempt'], row[0]['artifact_id']), reverse=True)
        selected = candidates[0] if candidates else None
        document = {'schema': evidence_scope.UNITS_SCHEMA, 'check': 'backend.module.known_inputs',
                    'identity': {'scope': 'known_source_inputs_only'},
                    'units': [{'id': name, 'fingerprint': fingerprint, 'required': True}]}
        ledger = {'check': document['check'], 'identity': document['identity'], 'units': {}}
        reuse_authorized, reuse_authorized_blockers = False, []
        if selected:
            reuse_authorized, reuse_authorized_blockers = execution_receipt.receipt_reuse_authorized(selected[1])
            current_audits = sorted(
                [{'class': row['class'], 'included': row['included']}
                 for row in (plan.get('independent_audits') or {}).get('audits', []) if row['module'] == name],
                key=lambda row: row['class'])
            if current_audits != selected[1]['scope_plan'].get('independent_audits', []):
                reuse_authorized = False
                reuse_authorized_blockers = [*reuse_authorized_blockers, 'audit_scope_changed_or_unproven']
            ledger['units'][name] = {'fingerprint': selected[1]['scope_plan']['known_inputs_sha256'],
                                    'status': 'passed' if reuse_authorized else 'observed'}
        verdict = evidence_scope.plan_units(document, ledger)
        must_run = name in verdict['affected']
        reusable = name in verdict['reusable']
        failures = [row for row in rejected if row['locator']['module'] == name]
        if reusable:
            decision = 'REUSE'
        elif not selected and failures:
            decision = 'BLOCK'
        elif must_run:
            decision = 'RUN'
        else:
            decision = 'BLOCK'
        decisions.append({'target': name, 'decision': decision,
            'reason': ('history_authentication_failed' if failures else 'no_successful_history') if not selected
                      else ('authenticated_reuse_ready_inputs_match' if reusable
                            else ('known_inputs_changed' if must_run
                                  else 'authenticated_result_missing_reuse_proofs')),
            'reuse_authorized': reuse_authorized,
            'reuse_authorized_blockers': reuse_authorized_blockers,
            'input_fingerprint': fingerprint,
            'previous_receipt': {'locator': selected[0], 'sha256': selected[1]['receipt_sha256']} if selected else None,
            'verified_successful_candidates': len(candidates), 'rejected_candidates': failures,
            'required_evidence': sorted(set(target['blockers'] + (selected[1]['blockers'] if selected else []))),
            'previous_actual_duration': selected[1]['actual_duration_seconds'] if selected else None,
            'actual_duration': None,
            'estimated_saved_time': selected[1]['actual_duration_seconds'] if reusable else 0})
    return {'schema': 'backend-remote-receipt-selection/v1', 'mode': 'shadow_only',
            'head': head, 'integration_base': plan['base'], 'decisions': decisions,
            'counts': {key: sum(row['decision'] == key for row in decisions) for key in ('RUN', 'REUSE', 'BLOCK')},
            'locators_checked': len(unique), 'rejected': rejected,
            'execution_selection_changed': False,
            'reuse_authority': any(row['decision'] == 'REUSE' for row in decisions)}


def isolated_plan_reuse(plan: dict, image_id: str | None = None) -> dict | None:
    """Move the existing certified isolated reuse decision before partitioning."""
    if execution_receipt.ISOLATED_MODULE not in plan['modules']:
        return None
    if image_id is None:
        dockerfile = impact.git('show', plan['head'] + ':Dockerfile')
        match = re.search(r'^ARG ODOO_BASE_IMAGE=(odoo:[^\s]+@sha256:[0-9a-f]{64})$', dockerfile, re.M)
        if not match:
            raise ValueError('isolated runtime must be pinned')
        image = match[1]
        try:
            image_id = execution_receipt.command('docker', 'image', 'inspect', '--format', '{{.Id}}', image)
        except subprocess.CalledProcessError:
            subprocess.run(['docker', 'pull', image], check=True, timeout=300)
            image_id = execution_receipt.command('docker', 'image', 'inspect', '--format', '{{.Id}}', image)
    with tempfile.TemporaryDirectory() as tmp:
        bound = execution_receipt.isolated_snapshot(impact.ROOT, plan['head'], Path(tmp), image_id)
        previous, _ = execution_receipt.isolated_history(bound['fingerprint'], recipe=bound['recipe'])
    if previous is None:
        return None
    return {'target': execution_receipt.ISOLATED_MODULE, 'decision': 'REUSE',
            'authority': 'isolated_python', 'image_id': image_id,
            'input_fingerprint': bound['fingerprint'],
            'reason': 'matching_authenticated_isolated_inputs',
            'previous_receipt': {'locator': previous['locator'], 'sha256': previous['receipt_sha256']}}


def apply_reuse_decision(plan: dict, decisions: list[dict]) -> dict:
    """Partition only RUN targets; REUSE/BLOCK are carried, never executed.

    A scope that is entirely REUSE or BLOCK yields zero shards, so no test
    shard, Docker build or database is created. Coverage must account for every
    selected module exactly once; a partial or ambiguous decision is refused.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get('modules'), list):
        raise ValueError('plan with selected modules required')
    if not isinstance(decisions, list) or not decisions:
        raise ValueError('non-empty reuse decision list required')
    by_target: dict[str, str] = {}
    for row in decisions:
        target, decision = row.get('target'), row.get('decision')
        if (not isinstance(target, str) or target not in plan['modules']
                or decision not in ('RUN', 'REUSE', 'BLOCK') or target in by_target):
            raise ValueError('decision outside selected scope, invalid or duplicated')
        by_target[target] = decision
    if set(by_target) != set(plan['modules']):
        raise ValueError('reuse decision does not cover the selected scope')
    block = sorted(target for target, decision in by_target.items() if decision == 'BLOCK')
    if block:
        raise ValueError('blocked targets must not be passed to execution: ' + ', '.join(block))
    run = sorted(target for target, decision in by_target.items() if decision == 'RUN')
    reuse = sorted(target for target, decision in by_target.items() if decision == 'REUSE')
    result = dict(plan)
    run_set = set(run)
    historical_durations = {
        row['target']: row['previous_actual_duration']
        for row in decisions
        if row['target'] in run_set
        and type(row.get('previous_actual_duration')) in (int, float)
        and math.isfinite(row['previous_actual_duration'])
        and row['previous_actual_duration'] >= 0
    }
    durations = {
        **{name: value for name, value in module_runtime_weights().items() if name in run_set},
        **historical_durations,
    }
    groups = [sorted(set(group) & run_set) for group in plan.get('preparation_groups', [])]
    groups = [group for group in groups if group]
    segment_limits = {
        module: len(segments)
        for module, segments in (plan.get('module_segments') or {}).items()
        if segments
    }
    if plan.get('scope_mode') == 'focused':
        # Reuse only partitions an already proven scope. Rebuilding full-suite
        # tasks here injects audit exclusions and changes the frozen selectors.
        tasks = [dict(task, estimated_duration_seconds=durations.get(task['module'],
                      task.get('estimated_duration_seconds', 1.0)))
                 for task in shard_task_rows(plan) if task['module'] in run_set]
        module_segments = {module: segments for module, segments in
                           (plan.get('module_segments') or {}).items() if module in run_set}
    else:
        tasks, module_segments = execution_tasks(
            plan['head'],
            run,
            durations,
            segment_limits=segment_limits,
            excluded_audits=(plan.get('independent_audits') or {}).get('excluded_classes'),
        )
    result['module_segments'] = module_segments
    result['shards'] = partition_tasks(tasks, groups=groups) if run else []
    result['shard_scheduling'] = {
        'method': 'dependency_affinity_and_test_class_segments_then_longest_processing_time',
        'estimate_policy': 'conservative_sum_without_assumed_preparation_savings',
        'duration_source': 'historical_actual_duration_or_unit_weight',
        'weighted_modules': sorted(durations),
        'segmented_modules': sorted(module_segments),
    }
    result['reuse_decision'] = {'schema': 'backend-reuse-decision/v1',
                                'run': run, 'reuse': reuse, 'block': block,
                                'execution_required': bool(run),
                                'decisions': decisions}
    return result


def validate_execution_plan(plan: dict, required: dict) -> dict:
    """Consume the frozen partition, proving identity and disjoint coverage."""
    closure = required.get('product_fact_closure_scope')
    if closure:
        mechanism_impact.assert_product_fact_closure_selectors(
            closure,
            required.get('focused_selectors', {}).get(closure['module'], []),
        )
        if required.get('modules') != [closure['module']]:
            raise ValueError('Odoo native or unrelated modules are forbidden in product iteration')
        if plan.get('modules') != [closure['module']]:
            raise ValueError('frozen product fact closure modules differ from the sole proof')
    for key in ('base', 'head', 'modules', 'changed_test_coverage', 'preparation_groups',
                'independent_audits', 'scope_mode', 'focused_selectors', 'focused_orm_files', 'focused_python_files', 'configuration_fact_scope', 'generation_baseline_scope', 'product_fact_closure_scope', 'nonselected_changed_tests'):
        if plan.get(key) != required.get(key):
            raise ValueError('frozen plan differs from required ' + key)
    if plan.get('suite', 'product') != required.get('suite', 'product'):
        raise ValueError('frozen plan differs from required suite')
    shards = plan.get('shards', [])
    reused = plan.get('reuse_decision', {}).get('reuse', [])
    tasks = shard_task_rows(plan)
    has_tasks = any('tasks' in shard for shard in shards)
    required_has_tasks = any('tasks' in shard for shard in required.get('shards', []))
    if required_has_tasks and any('tasks' not in shard for shard in shards):
        raise ValueError('frozen task plan cannot downgrade to legacy module selection')
    task_keys = [(task.get('module'), task.get('execution', '')) for task in tasks]
    executed = [module for module, _execution in task_keys]
    if (len(reused) != len(set(reused))
            or set(executed) & set(reused)
            or set(executed) | set(reused) != set(required['modules'])
            or [s['index'] for s in shards] != list(range(len(shards)))
            or any(not s['modules'] for s in shards) or len(shards) > 4):
        raise ValueError('execution and reuse must partition required module identities')
    if has_tasks:
        if len(task_keys) != len(set(task_keys)) or any(
            not isinstance(module, str)
            or (execution and not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', execution))
            for module, execution in task_keys
        ):
            raise ValueError('execution tasks must have unique exact identities')
        required_tasks = {(task['module'], task.get('execution', '')): task
                          for task in shard_task_rows(required)}
        for task in tasks:
            expected_task = required_tasks.get((task['module'], task.get('execution', '')))
            if expected_task is None or task.get('test_tags', '') != expected_task.get('test_tags', ''):
                raise ValueError('frozen task selectors differ from exact source')
            duration = task.get('estimated_duration_seconds', 0)
            if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
                raise ValueError('invalid frozen task estimate')
        segments = plan.get('module_segments', {})
        required_segments = required.get('module_segments', {})
        for module in set(executed):
            module_tasks = [task for task in tasks if task['module'] == module]
            expected_segments = segments.get(module, [])
            if expected_segments:
                def coverage_identity(rows):
                    return [{key: row.get(key) for key in ('id', 'classes', 'test_tags', 'test_method_count')}
                            for row in rows]
                if coverage_identity(expected_segments) != coverage_identity(required_segments.get(module, [])):
                    raise ValueError('frozen module segments differ from exact source')
                for segment in expected_segments:
                    duration = segment.get('estimated_duration_seconds', 0)
                    if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
                        raise ValueError('invalid frozen segment estimate')
                expected_executions = [segment['id'] for segment in expected_segments]
                actual_executions = [task.get('execution', '') for task in module_tasks]
                if (len(actual_executions) != len(expected_executions)
                        or set(actual_executions) != set(expected_executions)):
                    raise ValueError('module segment tasks differ from exact coverage manifest')
                if sum(segment['test_method_count'] for segment in expected_segments) <= 0:
                    raise ValueError('module segments contain no test methods')
            elif len(module_tasks) != 1 or module_tasks[0].get('execution', ''):
                raise ValueError('unsegmented module must have one whole-module task')
    if reused:
        decisions = plan['reuse_decision']['decisions']
        isolated = [row for row in decisions if row.get('authority') == 'isolated_python' and row['target'] in reused]
        for row in isolated:
            if isolated_plan_reuse(required, row['image_id']) != row:
                raise ValueError('isolated frozen reuse evidence no longer matches')
        locators = [row['previous_receipt']['locator'] for row in decisions
                    if row['target'] in reused and row not in isolated]
        verified = select_historical_receipts(required, locators)
        authorized = {row['target'] for row in verified['decisions'] if row['decision'] == 'REUSE'}
        authorized.update(row['target'] for row in isolated)
        if authorized != set(reused):
            raise ValueError('frozen reuse evidence is no longer valid')
    return plan


def verify_execution_coverage(plan: dict, receipts: list[dict]) -> None:
    expected = {name for shard in plan['shards'] for name in shard['modules']}
    seen: set[tuple[str, str, str]] = set()
    for receipt in receipts:
        if (receipt.get('source_head') != plan['head']
                or receipt.get('integration_base') != plan['base']
                or receipt.get('exit_code') != 0
                or type(receipt.get('test_count')) is not int or receipt['test_count'] <= 0):
            raise ValueError('invalid execution receipt identity or outcome')
        execution = receipt.get('execution', '')
        if execution and not re.fullmatch('[A-Za-z_][A-Za-z0-9_-]*', execution):
            raise ValueError('invalid execution name in receipt')
        key = (receipt['module'], receipt.get('kind', ''), execution)
        if key in seen:
            raise ValueError(f"duplicate execution receipt for {receipt['module']}/{receipt.get('kind')}/{execution}")
        seen.add(key)
    actual = {module for module, _kind, _execution in seen}
    if actual != expected:
        raise ValueError('actual receipt modules differ from frozen execution scope')
    tasks = shard_task_rows(plan)
    if any('tasks' in shard for shard in plan.get('shards', [])):
        for module, segments in (plan.get('module_segments') or {}).items():
            if module not in expected:
                continue
            expected_executions = {
                segment['id']
                for segment in segments
            }
            actual_executions = {
                execution
                for receipt_module, kind, execution in seen
                if receipt_module == module and kind == 'orm'
            }
            if actual_executions != expected_executions:
                raise ValueError(
                    f'segmented execution receipts differ for {module}'
                )


def locate_scope_plan(receipt_path: Path) -> Path:
    """Find the frozen scope-plan.json at the receipt artifact root.

    ORM receipts live at ``<root>/<module>/orm/receipt.json`` and per-file
    Python receipts at ``<root>/<module>/python/<execution>/receipt.json``;
    the shared scope plan stays at ``<root>/scope-plan.json``.  Walk ancestors
    so the depth is derived from the receipt, never hard-coded.
    """
    for parent in receipt_path.parents:
        candidate = parent / 'scope-plan.json'
        if candidate.is_file():
            return candidate
    raise ValueError('frozen scope plan missing above receipt: ' + str(receipt_path))


def read_frozen_plan(path: Path, digest: str | None) -> dict:
    """Read a content-addressed execution plan without recomputing its scope."""
    raw = path.read_bytes()
    if not digest or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('frozen plan digest mismatch')
    plan = json.loads(raw)
    if not isinstance(plan, dict):
        raise ValueError('frozen plan must be an object')
    return plan


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--frozen-plan', type=Path)
    parser.add_argument('--plan-sha256')
    parser.add_argument('--receipts', type=Path)
    parser.add_argument('--base', default='')
    parser.add_argument('--head', required=True)
    parser.add_argument('--modules', default='')
    parser.add_argument('--suite', choices=SUITE_NAMES, default='product')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--github-output', type=Path)
    parser.add_argument('--shard', type=int)
    parser.add_argument('--input-inventory', action='store_true')
    parser.add_argument('--focused', action='store_true', help='Use exact selectors for test-only modules; retain full modules otherwise')
    parser.add_argument('--selectors', action='store_true', help='Print exact selectors for one focused module')
    parser.add_argument('--orm-files', action='store_true', help='Print changed ORM test files for one focused module')
    parser.add_argument('--python-files', action='store_true', help='Print changed pure-Python test files for one focused module')
    parser.add_argument('--module-tasks', action='store_true', help='Print exact execution tasks for one module in the selected shard')
    parser.add_argument('--module')
    parser.add_argument('--previous-candidate', action='append', help='Repeat for exact historical candidates, including same-SHA retry; source comparison only')
    parser.add_argument('--receipt-history', type=Path, help='JSON list of exact remote artifact locators; authenticate and select per target without skipping CI')
    parser.add_argument('--discover-receipts', action='store_true', help='Discover recent successful remote receipts and apply authenticated reuse before partition')
    args = parser.parse_args()
    lookup = args.selectors or args.orm_files or args.python_files or args.module_tasks
    if lookup and args.frozen_plan:
        if args.input_inventory:
            raise ValueError('frozen lookup cannot request input inventory')
        plan = read_frozen_plan(args.frozen_plan, args.plan_sha256)
    else:
        plan = (
            build_focused_plan(args.base, args.head, include_inputs=args.input_inventory)
            if args.focused
            else build_plan(
                args.base,
                args.head,
                args.modules,
                suite=args.suite,
                include_inputs=args.input_inventory,
            )
        )
        if args.frozen_plan:
            plan = validate_execution_plan(
                read_frozen_plan(args.frozen_plan, args.plan_sha256),
                plan,
            )
            if args.input_inventory:
                plan['input_inventory'] = target_input_inventory(plan['head'], impact.snapshot(plan['head']), plan['modules'])
    if args.selectors:
        if not args.module or plan.get('scope_mode') != 'focused':
            raise ValueError('selector lookup requires a focused module plan')
        values = plan.get('focused_selectors', {}).get(args.module)
        if not values:
            raise ValueError('module has no focused selectors')
        print(','.join(values))
        return
    if args.orm_files:
        if not args.module or plan.get('scope_mode') != 'focused':
            raise ValueError('ORM file lookup requires a focused module plan')
        values = plan.get('focused_orm_files', {}).get(args.module)
        if not values:
            raise ValueError('module has no focused ORM files')
        print(' '.join(values))
        return
    if args.python_files:
        if not args.module or plan.get('scope_mode') != 'focused':
            raise ValueError('python file lookup requires a focused module plan')
        values = plan.get('focused_python_files', {}).get(args.module)
        if not values:
            raise ValueError('module has no focused Python files')
        print(' '.join(values))
        return
    if args.module_tasks:
        if not args.module or args.shard is None:
            raise ValueError('module task lookup requires module and shard')
        if not 0 <= args.shard < len(plan['shards']):
            raise ValueError('shard outside selected scope')
        tasks = [
            task
            for task in shard_task_rows({'shards': [plan['shards'][args.shard]]})
            if task['module'] == args.module
        ]
        if not tasks:
            raise ValueError('module is not assigned to the selected shard')
        for task in sorted(tasks, key=lambda row: row.get('execution', '')):
            print(json.dumps(task, sort_keys=True, separators=(',', ':')))
        return
    if args.output is None:
        raise ValueError('output path is required')
    if args.receipts:
        receipts = []
        for path in args.receipts.rglob('receipt.json'):
            raw = path.read_bytes()
            shard_plan = locate_scope_plan(path)
            validate_execution_plan(json.loads(shard_plan.read_text()), plan)
            execution_receipt.verify(path.parent, expected_head=plan['head'],
                expected_digest=hashlib.sha256(raw).hexdigest(), scope_plan=shard_plan)
            receipts.append(json.loads(raw))
        verify_execution_coverage(plan, receipts)
        plan['execution_summary'] = [
            {'module': row['module'], 'status': 'executed_passed', 'tests': row['test_count']}
            for row in receipts] + [
            {'module': module, 'status': 'valid_reuse'}
            for module in plan.get('reuse_decision', {}).get('reuse', [])]
        if not plan['modules']:
            plan['execution_summary'] = [{'status': 'not_applicable'}]
    if args.previous_candidate:
        plan['candidate_comparison'] = compare_candidate_history(plan, args.previous_candidate)
    if args.discover_receipts or args.receipt_history:
        locators = (json.loads(args.receipt_history.read_text()) if args.receipt_history
                    else execution_receipt.discover_receipt_locators(head=plan['head'], modules=plan['modules']))
        result = select_historical_receipts(plan, locators)
        if args.discover_receipts:
            # Auto-discovery is an optimization, not a correctness gate: a
            # discovered but non-reusable receipt falls back to RUN (fresh
            # execution). Only an explicit caller-supplied locator that fails
            # authentication stays BLOCK as a fail-closed signal.
            decisions = [dict(row, decision='RUN') if row['decision'] == 'BLOCK' else row
                         for row in result['decisions']]
            result = {**result, 'decisions': decisions,
                      'counts': {key: sum(row['decision'] == key for row in decisions)
                                 for key in ('RUN', 'REUSE', 'BLOCK')},
                      'reuse_authority': any(row['decision'] == 'REUSE' for row in decisions)}
        if args.discover_receipts and execution_receipt.ISOLATED_MODULE in plan['modules']:
            try:
                isolated = isolated_plan_reuse(plan)
            except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
                plan['isolated_reuse_fallback'] = str(exc)
                isolated = None
            if isolated:
                result['decisions'] = [isolated if row['target'] == isolated['target'] else row
                                       for row in result['decisions']]
                result['counts'] = {key: sum(row['decision'] == key for row in result['decisions'])
                                    for key in ('RUN', 'REUSE', 'BLOCK')}
                result['reuse_authority'] = True
        if plan['modules']:
            plan = apply_reuse_decision(plan, result['decisions'])
        plan['receipt_history'] = result
    args.output.write_text(json.dumps(plan, indent=2) + '\n')
    if args.shard is not None:
        if not 0 <= args.shard < len(plan['shards']):
            raise ValueError('shard outside selected scope')
        print(' '.join(plan['shards'][args.shard]['modules']))
    else:
        print(json.dumps(plan, indent=2))
    if args.github_output:
        matrix = {'include': [{'index': shard['index']} for shard in plan['shards']]}
        with args.github_output.open('a') as output:
            output.write('matrix=' + json.dumps(matrix, separators=(',', ':')) + '\n')
            output.write('plan_sha256=' + hashlib.sha256(args.output.read_bytes()).hexdigest() + '\n')
            output.write('head=' + plan['head'] + '\n')
            output.write('suite=' + plan['suite'] + '\n')
            output.write('required=' + str(bool(plan['shards'])).lower() + '\n')
            output.write('reuse_authority=' + str(bool(plan.get('reuse_decision', {}).get('reuse'))).lower() + '\n')


if __name__ == '__main__':
    main()
