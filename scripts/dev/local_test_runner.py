#!/usr/bin/env python3
"""Single governed owner of worktree-scoped, attempt-isolated Odoo tests.

Credentials come only from the existing private profile. No shell sourcing,
recursive Make overrides, persistent application server, or retry-to-green.
Each worktree gets a separate Compose project, database volume and local lock;
each attempt receives a distinct PostgreSQL database cloned from the reusable
template for that worktree. The template never records a test verdict.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack, nullcontext
import fcntl
from contextvars import ContextVar
import hashlib
from ipaddress import IPv4Network
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.dev.local_test_inputs import (
    ADDON_PATH,
    fingerprint as test_surface_fingerprint,
    freeze_inputs,
    frozen_path,
    module_dependencies,
    observe_install,
    product_template_installation_identity as build_product_template_installation_identity,
    runtime_candidates,
    template_dependency_observation_digest,
    template_installation_source_names,
    template_identity_document,
    template_rebuild_report,
)
from scripts.dev import product_test_template_archive as template_archive
from scripts.test.product_fact_scope_transport import decode_scope, encode_scope

ORDER_DRIVER = ROOT / 'scripts/test/odoo_ordered_tests.py'
SCOPE_TRANSPORT = ROOT / 'scripts/test/product_fact_scope_transport.py'
PROFILE = Path('/home/lidefend/workspace/sce-backend-odoo/.env.local.test')
# Local-only pool with room for independent worktrees and short-lived carriers.
LOCAL_TEST_NETWORK_POOL = IPv4Network('10.250.0.0/16')
LOCAL_TEST_NETWORK_PREFIX = 28
TEMPLATE_DATABASE_PREFIX = 'sc_test_template__'
TEMPLATE_MARKER = ROOT / '.runtime/test-baseline/sc-test-template.json'
PROFILE_IDENTITY = dict(ENV='dev', COMPOSE_PROJECT_NAME='sc-local-test', DB_NAME='sc_test',
    DB_USER='sc_test_odoo', ODOO_DBFILTER='^sc_test$', DB_DATA='sc_local_test_db_data',
    REDIS_DATA='sc_local_test_redis_data', ODOO_DATA='sc_local_test_odoo_data',
    NGINX_PORT='18084', ODOO_PORT='8073', SC_ALLOW_DEMO_DATA='0', ISOLATED_REHEARSAL_DATABASE='1')
START = re.compile(r' INFO ([\w]+) odoo\.addons\.([\w.]+): Starting ([\w.]+) \.\.\.')
ATTEMPT_DATABASE_RE = re.compile(r'^sc_test_[a-f0-9]{12}_[a-f0-9]{12}$')
BASELINE_UPGRADE_SNAPSHOT_SQL = r"""
SELECT json_build_object(
  'modules', (
    SELECT COALESCE(json_agg(json_build_object(
      'name', name,
      'state', state,
      'version', COALESCE(latest_version, '')
    ) ORDER BY name), '[]'::json)
    FROM ir_module_module
  ),
  'dependencies', (
    SELECT COALESCE(json_agg(json_build_object(
      'module', m.name,
      'dependency', d.name,
      'auto_install_required', d.auto_install_required
    ) ORDER BY m.name, d.name), '[]'::json)
    FROM ir_module_module_dependency d
    JOIN ir_module_module m ON m.id = d.module_id
  ),
  'fields', (
    SELECT COALESCE(json_agg(json_build_object(
      'model', f.model,
      'name', f.name,
      'ttype', f.ttype,
      'relation', COALESCE(f.relation, ''),
      'relation_field', COALESCE(f.relation_field, ''),
      'store', f.store,
      'required', f.required,
      'readonly', f.readonly,
      'state', f.state,
      'modules', COALESCE((
        SELECT string_agg(DISTINCT data.module, ',' ORDER BY data.module)
        FROM ir_model_data data
        WHERE data.model = 'ir.model.fields'
          AND data.res_id = f.id
      ), '__manual__')
    ) ORDER BY f.model, f.name), '[]'::json)
    FROM ir_model_fields f
  ),
  'records', (
    SELECT COALESCE(json_agg(json_build_object(
      'module', module,
      'name', name,
      'model', model,
      'res_id', res_id,
      'noupdate', noupdate
    ) ORDER BY module, name, model, res_id), '[]'::json)
    FROM ir_model_data
  )
)::text
""".strip()


def worktree_key(root: Path = ROOT) -> str:
    return hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:12]


def test_identity(root: Path = ROOT) -> dict:
    key = worktree_key(root)
    project = "sc-local-test-" + key
    return dict(
        ENV="dev",
        COMPOSE_PROJECT_NAME=project,
        DB_NAME="sc_test",
        DB_USER="sc_test_odoo",
        ODOO_DBFILTER="^sc_test$",
        DB_DATA="sc_local_test_" + key + "_db_data",
        REDIS_DATA="sc_local_test_" + key + "_redis_data",
        ODOO_DATA="sc_local_test_" + key + "_odoo_data",
        NGINX_PORT="18084",
        ODOO_PORT="8073",
        SC_ALLOW_DEMO_DATA="0",
        ISOLATED_REHEARSAL_DATABASE="1",
        WORKTREE_ROOT=str(root.resolve()),
    )


def attempt_database_name(attempt: str, root: Path = ROOT) -> str:
    if not re.fullmatch(r'[0-9]{1,24}', str(attempt or '')):
        raise ValueError('invalid test attempt identity')
    digest = hashlib.sha256(
        f'{root.resolve()}:{attempt}'.encode('utf-8')
    ).hexdigest()[:12]
    name = f'sc_test_{worktree_key(root)}_{digest}'
    if not ATTEMPT_DATABASE_RE.fullmatch(name):
        raise ValueError('invalid attempt database identity')
    return name


def attempt_identity(database: str, root: Path = ROOT) -> dict:
    if not ATTEMPT_DATABASE_RE.fullmatch(str(database or '')):
        raise ValueError('invalid attempt database identity')
    return dict(
        test_identity(root),
        DB_NAME=database,
        ODOO_DBFILTER='^' + database + '$',
    )


def product_fact_release_mode():
    mode = os.environ.get('SC_PRODUCT_FACT_RELEASE_MODE', 'iteration')
    if mode not in {'iteration', 'release'}:
        raise ValueError('invalid product fact release verification mode')
    return mode


def selected_test_scope_environment():
    """Return only exact, JSON-scoped environment inputs passed to the carrier."""
    return [
        'SC_CONFIGURATION_FACT_SCOPE=' + encode_scope(os.environ.get('SC_CONFIGURATION_FACT_SCOPE', '')),
        'SC_NATIVE_FIELD_SCOPE=' + encode_scope(os.environ.get('SC_NATIVE_FIELD_SCOPE', '')),
        'SC_PRODUCT_FACT_RELEASE_MODE=' + product_fact_release_mode(),
    ]


def normalized_test_scope(env_name: str, label: str):
    raw = os.environ.get(env_name, '')
    if not raw.strip() or raw.strip() == 'null':
        return None
    try:
        value = json.loads(decode_scope(raw))
    except json.JSONDecodeError as exc:
        raise ValueError(label + ' is invalid JSON') from exc
    if value is not None and not isinstance(value, dict):
        raise ValueError(label + ' must be an object or null')
    return value


def check_static_fact_errors(configuration, native_field):
    """Consume the classifier verdict without attempting installed-result inference."""
    fields = native_field or {}
    # Only file:field verdicts and syntax errors are conclusive. A missing
    # dependency graph alone does not establish a bad field declaration.
    details = [reason for reason in fields.get('blocked_reasons') or []
               if isinstance(reason, str) and ('SyntaxError:' in reason or
                   (re.match(r'^.+\.py:\w+: ', reason) and not reason.endswith('model identity is not static')))]
    if fields.get('mapping_status') == 'blocked' and details:
        raise ValueError('native field scope is not executable: ' + ' | '.join(map(str, details))
                         + '. Supply an explicit native field mapping or a statically declared argument.')
    scope = configuration or {}
    reason = str(scope.get('unresolved_fact_scope') or '')
    if reason:
        paths = ', '.join(scope.get('paths') or [])
        raise ValueError(f'configuration result mapping required: {paths}: {reason}. '
                         'Supply an explicit static mapping before starting a test database.')


def test_scope_receipt_values():
    configuration = normalized_test_scope(
        'SC_CONFIGURATION_FACT_SCOPE',
        'configuration fact scope',
    )
    native_field = normalized_test_scope(
        'SC_NATIVE_FIELD_SCOPE',
        'native field scope',
    )
    identity = json.dumps(
        {
            'configuration_fact_scope': configuration,
            'native_field_scope': native_field,
        },
        ensure_ascii=True,
        sort_keys=True,
        separators=(',', ':'),
    ).encode('utf-8')
    return configuration, native_field, hashlib.sha256(identity).hexdigest()


IDENTITY = test_identity(ROOT)


def approved_profile_path(path: Path) -> bool:
    if path == PROFILE and not path.is_symlink():
        return True
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY") != "lidefend/sce-backend-odoo"
    ):
        return False
    runner_temp = os.environ.get("RUNNER_TEMP", "")
    if not runner_temp:
        return False
    candidate = Path(path)
    expected = Path(runner_temp).resolve() / "local-test-profile.env"
    return (
        candidate.name == "local-test-profile.env"
        and not candidate.is_symlink()
        and candidate.resolve() == expected
    )


def profile(path: Path) -> dict:
    if not approved_profile_path(path) or not path.is_file():
        raise ValueError('registered local.test credential file required')
    if path.stat().st_mode & 0o077:
        raise ValueError('private credential file must have mode600')
    values = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, sep, raw = line.partition('=')
        if not sep or not re.fullmatch('[A-Z][A-Z0-9_]*', key) or key in values:
            raise ValueError('invalid or duplicate profile entry')
        parts = shlex.split(raw, comments=False)
        if len(parts) != 1 or any(c in parts[0] for c in ('`', '\n', '\r')) or '$(' in raw:
            raise ValueError('profile must contain literal values')
        values[key] = parts[0]
    for key, expected in PROFILE_IDENTITY.items():
        if values.get(key) != expected:
            raise ValueError('foreign local.test identity: ' + key)
    # Older registered credentials use dev. Every test carrier is forced to test
    # explicitly; never rewrite credentials or source the profile as shell code.
    if values.get('SC_ENVIRONMENT') not in ('dev', 'test'):
        raise ValueError('invalid test purpose')
    for key in ('DB_PASSWORD', 'ADMIN_PASSWD', 'JWT_SECRET'):
        if not values.get(key):
            raise ValueError('missing registered secret')
    return values


def selection(module: str, tags: str) -> tuple[str, str]:
    if not re.fullmatch('[a-z][a-z0-9_]*', module):
        raise ValueError('one explicit MODULE is required before any runtime write')
    if not any((ROOT / folder / module / '__manifest__.py').is_file() for folder in ('addons', 'demo_addons')):
        raise ValueError('unknown repository module')
    tags = tags or '/' + module
    if not re.fullmatch(r'[a-zA-Z0-9_.,/+:@-]+', tags):
        raise ValueError('invalid TEST_TAGS')
    return module, tags


# Count only statements the runner submits itself. Archive internals, server
# bookkeeping and Odoo queries belong to different measurement domains.
_CONTROL_SQL = ContextVar('local_test_control_sql', default=None)


def command(argv, env, *, capture=True):
    result = subprocess.run(argv, cwd=ROOT, env=env, text=True, capture_output=capture, check=True)
    counters = _CONTROL_SQL.get()
    if counters is not None and 'exec' in argv and 'db' in argv:
        db = argv.index('db')
        tool = argv[db + 1] if db + 1 < len(argv) else None
        if tool in ('createdb', 'dropdb') or (tool == 'psql' and '-Atc' in argv):
            counters[tool] = counters.get(tool, 0) + 1
    return result


def test_network(project, env, *, create=False):
    """Find the exact project bridge or provision it with explicit IPAM."""
    name = project + '_default'
    labels = {'com.docker.compose.project': project, 'com.docker.compose.network': 'default'}
    network_ids = command(['docker', 'network', 'ls', '-q'], env).stdout.split()
    networks = json.loads(command(['docker', 'network', 'inspect', *network_ids], env).stdout)
    matching = [network for network in networks if network['Name'] == name]
    if matching:
        network = matching[0]
        if (len(matching) != 1 or network['Driver'] != 'bridge' or network['Scope'] != 'local'
                or any((network.get('Labels') or {}).get(key) != value for key, value in labels.items())):
            raise ValueError(f'unowned test network: {name}')
        return name
    if not create:
        return None

    routes = json.loads(command(['ip', '-j', '-4', 'route', 'show', 'table', 'all'], env).stdout)
    occupied = [IPv4Network(route['dst'], strict=False) for route in routes if route.get('dst', 'default') != 'default']
    occupied.extend(
        IPv4Network(config['Subnet']) for network in networks for config in (network.get('IPAM') or {}).get('Config') or ()
        if config.get('Subnet') and ':' not in config['Subnet']
    )
    for subnet in LOCAL_TEST_NETWORK_POOL.subnets(new_prefix=LOCAL_TEST_NETWORK_PREFIX):
        if any(subnet.overlaps(used) for used in occupied):
            continue
        try:
            command([
                'docker', 'network', 'create', '--driver', 'bridge', '--subnet', str(subnet),
                '--label', f'com.docker.compose.project={project}',
                '--label', 'com.docker.compose.network=default', name,
            ], env)
        except subprocess.CalledProcessError as error:
            if 'Pool overlaps with other one on this address space' not in (error.stderr or ''):
                raise
            # Another worktree acquired the subnet after discovery.
            continue
        print(f'[local.test] network={name} subnet={subnet}')
        return name
    raise ValueError(f'no free /{LOCAL_TEST_NETWORK_PREFIX} in local test network pool {LOCAL_TEST_NETWORK_POOL}')


def compose_config(config: dict, identity: dict | None = None) -> None:
    identity = identity or IDENTITY
    if config.get('name') != identity['COMPOSE_PROJECT_NAME']:
        raise ValueError('foreign compose project')
    for key, name in [
        ('db_data', identity['DB_DATA']),
        ('redis_data', identity['REDIS_DATA']),
        ('odoo_data', identity['ODOO_DATA']),
    ]:
        item = config['volumes'][key]
        if item.get('name') != name or item.get('external'):
            raise ValueError('foreign or external volume')
    db = config['services']['db']
    if (
        db['environment'].get('POSTGRES_DB') != identity['DB_NAME']
        or db['environment'].get('POSTGRES_USER') != identity['DB_USER']
    ):
        raise ValueError('foreign database config')
    data_mounts = [x for x in db['volumes'] if x['target'] == '/var/lib/postgresql/data']
    if len(data_mounts) != 1 or data_mounts[0].get('type') != 'volume' or data_mounts[0].get('source') != 'db_data':
        raise ValueError('foreign database mount')
    mounts = {x['target']: x for x in config['services']['odoo']['volumes']}
    for target, source in [('/mnt/source-addons', ROOT / 'addons'), ('/mnt/scripts', ROOT / 'scripts'),
                           ('/mnt/demo-addons', ROOT / 'demo_addons'),
                           ('/mnt/addons_external', ROOT / 'addons_external')]:
        if Path(mounts[target]['source']).resolve() != source.resolve():
            raise ValueError('stale candidate bind mount')


def execution_order(log: str, database: str) -> list[str]:
    return [f"{m}:{case}" for db, m, case in START.findall(log) if db == database]


def outcome(log: str, module: str, database: str) -> list[str]:
    rows = START.findall(log)
    databases = {row[0] for row in rows}
    if databases != {database}:
        raise ValueError('missing, foreign or ambiguous executed database identity')
    starts = [f'{m}:{case}' for _, m, case in rows]
    if not starts or len(starts) != len(set(starts)):
        raise ValueError('missing or duplicate executed test identities')
    if not any(x.startswith(module + '.tests.') for x in starts):
        raise ValueError('requested module executed no tests')
    return sorted(starts)


def fact_stage_metrics(log):
    """Keep P4's exclusive work totals intact. Details are drill-downs, never additional cost."""
    stages = {}
    for name, sql, seconds in re.findall(
            r'^FACT_WORK_BEGIN=(\w+)\r?\n.*?^FACT_WORK_END=\1 sql=(\d+) seconds=(\d+\.\d+)\s*$', log, re.M | re.S):
        stages[name] = dict(sql=int(sql), seconds=float(seconds))
    details = {}
    for name, sql, seconds in re.findall(
            r'^FACT_DETAIL=(\w+) sql=(\d+) seconds=(\d+\.\d+)\s*$', log, re.M):
        row = details.setdefault(name, dict(calls=0, sql=0, seconds=0.0))
        row['calls'] += 1
        row['sql'] += int(sql)
        row['seconds'] = round(row['seconds'] + float(seconds), 6)
    result = {}
    if stages:
        result['fact_work'] = stages
    if details:
        result['fact_detail'] = details
    return result


def preparation_metrics(
    output,
    database,
    clone_seconds,
    timings=None,
):
    """Odoo module-load counters and administrative SQL have different scopes."""
    metrics = {}
    if clone_seconds is not None:
        metrics['clone_seconds'] = round(clone_seconds, 3)
    if timings is not None:
        for name in (
            'lock_acquisition_seconds',
            'runtime_startup_seconds',
            'template_restore_seconds',
            'template_rebuild_seconds',
            'template_upgrade_seconds',
            'template_asset_publish_seconds',
        ):
            value = timings.get(name)
            metrics[name] = (
                round(value, 3)
                if isinstance(value, (int, float))
                and not isinstance(value, bool)
                else None
            )
    prepare = output / 'prepare.log'
    if prepare.exists():
        loads = re.findall(
            rf'INFO {re.escape(database)} odoo\.modules\.loading: '
            r'(\d+) modules loaded in ([\d.]+)s, (\d+) queries \(\+(\d+) extra\)',
            prepare.read_text(),
        )
        if loads:
            metrics['template_module_loads'] = [
                dict(modules=int(n), seconds=float(duration), sql=int(sql), extra_sql=int(extra))
                for n, duration, sql, extra in loads
            ]
    return metrics


def orm_execution_metrics(log, database):
    """Read Odoo's own post-test counters for the exact execution database."""
    summary = re.findall(
        rf"INFO {re.escape(database)} odoo\.service\.server: "
        r"(\d+) post-tests in (\d+(?:\.\d+)?)s, (\d+) queries",
        log,
    )
    metrics = {"contract_generations": log.count("contractSlo {")}
    if len(summary) == 1:
        count, seconds, queries = summary[0]
        metrics.update(post_test_count=int(count), post_test_seconds=float(seconds), post_test_sql_queries=int(queries))
    return metrics


def source_fingerprint(env, snapshot=None):
    paths = command(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], env).stdout.split('\0')
    digest = hashlib.sha256()
    for name in sorted(set(paths) - {''}):
        base = snapshot if snapshot and frozen_path(name) else ROOT
        path = base / name
        digest.update(name.encode() + b'\0')
        if path.is_symlink():
            digest.update(b'link:' + os.readlink(path).encode())
        elif path.is_file():
            digest.update(str(path.stat().st_mode & 0o777).encode() + path.read_bytes())
        else:
            digest.update(b'missing')
    return digest.hexdigest()


def schema_fingerprint(env, *, include_migrations=False):
    """Fingerprint install inputs, optionally including upgrade-only migrations."""
    paths = command(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], env).stdout.split('\0')
    digest = hashlib.sha256()
    for name in sorted(set(paths) - {''}):
        in_addon = name.startswith(('addons/', 'demo_addons/', 'addons_external/'))
        if not (name == 'config/requirements-test.txt' or in_addon):
            continue
        if (
            '/tests/' in name
            or '/static/' in name
            or name.endswith(('.pyc', '.md', '.pot', '.po', '.js', '.ts', '.vue', '.scss', '.css'))
        ):
            continue
        migration_input = '/migrations/' in name
        install_python = (
            name.endswith(('__manifest__.py', '__init__.py', '/hooks.py'))
            or '/models/' in name
            or '/wizard/' in name
            or migration_input
        )
        if migration_input and not include_migrations:
            continue
        install_data = name.endswith(('.xml', '.csv', '.json', '.yaml', '.yml'))
        if not (name == 'config/requirements-test.txt' or install_python or install_data):
            continue
        path = ROOT / name
        digest.update(name.encode() + b'\0')
        digest.update(path.read_bytes() if path.is_file() else b'missing')
    return digest.hexdigest()


def installation_test_directories():
    """Only exclude first-party test packages we can hide from the installer."""
    return tuple(sorted(
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / 'addons').glob('*/tests')
        if path.is_dir() and not path.is_symlink() and not path.parent.is_symlink()
        and re.fullmatch('[a-z][a-z0-9_]*', path.parent.name)
    ))


def installation_test_mounts(output, directories):
    empty = output / 'empty-tests'
    empty.mkdir()
    return [
        arg for directory in directories
        for arg in ('-v', f"{empty}:/mnt/source-addons/{directory.removeprefix('addons/')}:ro")
    ]


def product_template_installation_identity(
    env,
    hidden_tests=(),
    *,
    snapshot=None,
    unread=(),
    paths=None,
):
    """Resolve repository paths, then build the existing digest and manifest."""
    if paths is None:
        paths = command(
            ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
            env,
        ).stdout.split('\0')
    return build_product_template_installation_identity(
        snapshot or ROOT,
        paths,
        hidden_tests,
        unread=unread,
    )


def product_template_installation_sources(env, hidden_tests=(), *, snapshot=None, unread=()):
    return product_template_installation_identity(
        env,
        hidden_tests,
        snapshot=snapshot,
        unread=unread,
    )[0]


def _is_sha256(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)


def template_identity_document_valid(document, expected_key):
    """Validate derived identity structure without consulting repository state."""
    if (
        not isinstance(document, dict)
        or document.get('schema') != 'local-test-template-identity/v1'
        or document.get('template_key') != expected_key
        or not _is_sha256(expected_key)
    ):
        return False
    dependency_closure = document.get('dependency_closure')
    observation_digest = document.get('observation_digest')
    if (
        not isinstance(dependency_closure, list)
        or any(
            not isinstance(module, str)
            or not re.fullmatch('[a-z][a-z0-9_]*', module)
            for module in dependency_closure
        )
        or dependency_closure != sorted(set(dependency_closure))
        or observation_digest
        != template_dependency_observation_digest(dependency_closure)
    ):
        return False
    key_inputs = document.get('key_inputs')
    components = document.get('components')
    manifest = document.get('source_manifest')
    if not all(isinstance(value, dict) for value in (
        key_inputs,
        components,
        manifest,
    )):
        return False
    expected_components = {
        'schema',
        'installation_sources',
        'runtime_image',
        'postgresql_image',
        'profile_sha256',
        'template_module',
        'portable_template',
    }
    if set(components) != expected_components:
        return False
    expected_key_inputs = {
        'schema': components['schema'],
        'installation_sources': components['installation_sources'],
        'profile': components['profile_sha256'],
        'image': components['runtime_image'],
        'template_module': components['template_module'],
    }
    if components['portable_template'] is not None:
        expected_key_inputs['portable_template'] = (
            components['portable_template']
        )
    if key_inputs != expected_key_inputs:
        return False
    computed_key = hashlib.sha256(
        json.dumps(key_inputs, sort_keys=True).encode()
    ).hexdigest()
    if computed_key != expected_key:
        return False
    if (
        manifest.get('schema') != 'local-test-template-source-manifest/v1'
        or manifest.get('digest') != components['installation_sources']
        or manifest.get('digest') != key_inputs['installation_sources']
        or not _is_sha256(manifest.get('source_digest'))
    ):
        return False

    inputs = manifest.get('inputs')
    hidden = manifest.get('hidden_test_directories')
    excluded_inputs = manifest.get('excluded_inputs')
    if (
        not isinstance(inputs, list)
        or not isinstance(hidden, list)
        or not all(isinstance(item, str) for item in hidden)
        or not isinstance(excluded_inputs, list)
    ):
        return False
    entries = {}
    for row in inputs:
        if not isinstance(row, dict):
            return False
        path = row.get('path')
        state = row.get('state')
        if not isinstance(path, str) or path in entries:
            return False
        if state == 'file':
            if (
                set(row) != {'path', 'state', 'mode', 'content_sha256'}
                or type(row['mode']) is not int
                or not _is_sha256(row['content_sha256'])
            ):
                return False
            entries[path] = [row['mode'], row['content_sha256']]
        elif state == 'symlink':
            if (
                set(row) != {
                    'path',
                    'state',
                    'target',
                    'mode',
                    'target_sha256',
                }
                or not isinstance(row['target'], str)
                or type(row['mode']) is not int
                or not _is_sha256(row['target_sha256'])
            ):
                return False
            entries[path] = [
                'link',
                row['target'],
                row['mode'],
                row['target_sha256'],
            ]
        elif state == 'missing':
            if set(row) != {'path', 'state'}:
                return False
            entries[path] = None
        else:
            return False
    source_digest = (
        template_archive.installation_source_entries_digest(entries)
    )
    if source_digest != manifest['source_digest']:
        return False

    unread = []
    for row in excluded_inputs:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get('path'), str)
            or not isinstance(row.get('reason'), str)
        ):
            return False
        if row['reason'] == 'installation_test_package_masked':
            if set(row) != {'path', 'reason'}:
                return False
        elif row['reason'] == 'not_database_installation_input':
            if set(row) != {'path', 'reason'}:
                return False
        elif row['reason'] == 'observed_unread_during_install':
            if (
                set(row) != {'path', 'reason', 'mode'}
                or type(row['mode']) is not int
            ):
                return False
            unread.append((row['path'], row['mode']))
        else:
            return False
    installation_identities = [
        [source_digest, []],
        [source_digest, hidden],
    ]
    if unread:
        installation_identities = [
            [*identity, sorted(unread)]
            for identity in installation_identities
        ]
    recomputed_installation_sources = {
        hashlib.sha256(
            json.dumps(identity).encode()
        ).hexdigest()
        for identity in installation_identities
    }
    return (
        manifest['digest'] in recomputed_installation_sources
        and manifest['digest'] == components['installation_sources']
    )


def inspect_template_identity_marker(marker, expected_key):
    """Read the sidecar once and classify it against the database key."""
    try:
        if marker.is_symlink():
            return 'replace_invalid', None
        if not marker.exists():
            return 'backfill_missing', None
        if not marker.is_file():
            return 'replace_invalid', None
        data = json.loads(marker.read_text())
        if not isinstance(data, dict):
            return 'replace_invalid', None
        if data.get('key') != expected_key:
            return 'replace_database_identity_mismatch', None
        identity = data.get('identity')
        if template_identity_document_valid(identity, expected_key):
            return 'verified_existing', identity
    except (OSError, ValueError, AttributeError):
        pass
    return 'replace_invalid', None


def prior_template_identity(marker, expected_key):
    return inspect_template_identity_marker(marker, expected_key)[1]


def template_identity_marker_action(marker, expected_key):
    return inspect_template_identity_marker(marker, expected_key)[0]


def write_template_identity(path, value):
    if path.is_symlink():
        raise ValueError('unsafe template identity output')
    temporary = path.with_name(path.name + '.tmp')
    if temporary.is_symlink():
        raise ValueError('unsafe template identity output')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def persist_template_identity_observation(
    output,
    marker,
    identity,
    rebuild,
    *,
    publish_marker,
    unread_helpers,
    upgrade_schema_fingerprint,
):
    identity_path = output / 'template-identity.json'
    report_path = output / 'template-rebuild.json'
    write_template_identity(identity_path, identity)
    write_template_identity(report_path, rebuild)
    if publish_marker:
        marker.parent.mkdir(parents=True, exist_ok=True)
        write_template_identity(marker, {
            'key': identity['template_key'],
            'unread_helpers': unread_helpers,
            'schema_fingerprint': identity['components']['schema'],
            'upgrade_schema_fingerprint': upgrade_schema_fingerprint,
            'profile_sha256': identity['components']['profile_sha256'],
            'image_id': identity['components']['runtime_image'],
            'template_module': identity['components']['template_module'],
            'template_database': template_database_name(
                identity['components']['template_module']
            ),
            'identity': identity,
        })
    return identity_path, report_path


def prior_unread_inputs(marker, snapshot):
    try:
        if marker.is_symlink():
            return ()
        data = json.loads(marker.read_text())
        names = data.get("unread_helpers") if isinstance(data, dict) else None
        if isinstance(names, list) and all(isinstance(n, str) for n in names):
            if set(names) <= runtime_candidates(snapshot):
                return tuple(sorted(set(names)))
    except (OSError, ValueError):
        pass
    return ()


def formal_candidate():
    return os.environ.get("GITHUB_ACTIONS") == "true" or "LOCAL_TEST_EXPECTED_HEAD" in os.environ


def candidate_head(env):
    head = command(["git", "rev-parse", "HEAD"], env).stdout.strip()
    if formal_candidate():
        if os.environ.get("LOCAL_TEST_EXPECTED_HEAD", head) != head:
            raise ValueError("formal candidate HEAD mismatch")
        if command(["git", "status", "--porcelain", "--untracked-files=normal"], env).stdout:
            raise ValueError("formal candidate requires a clean worktree")
    return head


def main_baseline_commit(env):
    """Return exact main HEAD only in a clean main worktree synchronized with origin."""
    try:
        branch = command(
            ['git', 'symbolic-ref', '--quiet', '--short', 'HEAD'],
            env,
        ).stdout.strip()
        if branch != 'main':
            return None
        head = command(['git', 'rev-parse', 'HEAD'], env).stdout.strip()
        origin_main = command(
            ['git', 'rev-parse', 'refs/remotes/origin/main'],
            env,
        ).stdout.strip()
        if (
            head != origin_main
            or command(
                [
                    'git', 'status', '--porcelain=v2',
                    '--untracked-files=all',
                ],
                env,
            ).stdout.strip()
        ):
            return None
        return head
    except (subprocess.CalledProcessError, OSError):
        return None


def check_frozen(env, head, source, snapshot=None):
    if (candidate_head(env) != head
            or source_fingerprint(env, snapshot) != source):
        raise ValueError("test candidate changed before execution; freeze inputs and retry")


def upgrade_schema_fingerprint(env):
    return schema_fingerprint(env, include_migrations=True)


def template_database_name(template_module):
    if not re.fullmatch('[a-z][a-z0-9_]*', str(template_module or '')):
        raise ValueError('invalid template module')
    name = TEMPLATE_DATABASE_PREFIX + template_module
    if len(name) > 63:
        raise ValueError('template database name exceeds PostgreSQL limit')
    return name


def swap_restored_template(pg, env, template, attempt, key):
    """Publish the restored template and its database identity in one transaction."""
    if not ATTEMPT_DATABASE_RE.fullmatch(attempt):
        raise ValueError('invalid template swap identity')
    comment = template_database_comment_sql(template, key)
    spare = attempt + '_old'
    command(pg + ['psql', '-U', 'sc_test_odoo', '-d', 'postgres', '-Atc',
                  f'BEGIN; ALTER DATABASE {template} RENAME TO {spare}; '
                  f'ALTER DATABASE {attempt} RENAME TO {template}; '
                  f'ALTER DATABASE {spare} RENAME TO {attempt}; {comment}; COMMIT'], env)


def template_marker(template_module):
    template_database_name(template_module)
    return TEMPLATE_MARKER.parent / ('sc-test-template__' + template_module + '.json')


def module_dependency_closure(template_module):
    """Return in-repository dependencies of a module using its manifest."""
    return frozenset(module_dependencies(ROOT, template_module))


def require_template_coverage(template_module, requested_module):
    if requested_module not in module_dependency_closure(template_module):
        raise ValueError(
            'template module does not include requested test module: '
            f'{template_module} -> {requested_module}'
        )


def database_exists(dc, env, name, *, template_database):
    allowed = name == template_database or ATTEMPT_DATABASE_RE.fullmatch(str(name))
    if not allowed or not re.fullmatch(r'sc_test_template__[a-z][a-z0-9_]*', template_database):
        raise ValueError('unregistered database name')
    return bool(command(
        dc + ['exec', '-T', 'db', 'psql', '-U', 'sc_test_odoo', '-d', 'postgres', '-Atc',
              "SELECT 1 FROM pg_database WHERE datname='" + name + "'"],
        env,
    ).stdout.strip())


def module_is_installed(dc, env, module, template_database):
    return command(
        dc + ['exec', '-T', 'db', 'psql', '-U', 'sc_test_odoo', '-d', template_database, '-Atc',
              "SELECT state FROM ir_module_module WHERE name='" + module + "'"],
        env,
    ).stdout.strip() == 'installed'


def baseline_upgrade_snapshot(dc, env, database):
    """Read deterministic module ownership facts from one exact attempt database."""
    if not ATTEMPT_DATABASE_RE.fullmatch(str(database or '')):
        raise ValueError('baseline upgrade snapshot requires an exact attempt database')
    raw = command(
        dc + [
            'exec', '-T', 'db', 'psql', '-X',
            '-U', 'sc_test_odoo', '-d', database,
            '-At', '-v', 'ON_ERROR_STOP=1',
            '-c', BASELINE_UPGRADE_SNAPSHOT_SQL,
        ],
        env,
    ).stdout.strip()
    payload = json.loads(raw)
    if (
        not isinstance(payload, dict)
        or set(payload) != {'modules', 'dependencies', 'fields', 'records'}
        or any(not isinstance(payload[key], list) for key in payload)
    ):
        raise ValueError('baseline upgrade snapshot is invalid')
    return payload


def baseline_upgrade_allowlist(snapshot, upgrade_modules):
    """Allow declared modules and every installed reverse dependency they upgrade."""
    declared = {
        module
        for module in upgrade_modules
        if isinstance(module, str)
        and re.fullmatch('[a-z][a-z0-9_]*', module)
    }
    dependencies = snapshot.get('dependencies')
    modules = snapshot.get('modules')
    if (
        len(declared) != len(tuple(upgrade_modules))
        or not isinstance(dependencies, list)
        or not isinstance(modules, list)
    ):
        raise ValueError('invalid baseline upgrade allowlist inputs')
    installed = {
        row.get('name')
        for row in modules
        if (
            isinstance(row, dict)
            and isinstance(row.get('name'), str)
            and row.get('state') == 'installed'
        )
    }
    if not declared <= installed:
        raise ValueError('baseline upgrade requires installed modules')
    dependents = {}
    for row in dependencies:
        if not isinstance(row, dict):
            raise ValueError('invalid baseline module dependency')
        module = row.get('module')
        dependency = row.get('dependency')
        if not isinstance(module, str) or not isinstance(dependency, str):
            raise ValueError('invalid baseline module dependency')
        if module in installed:
            dependents.setdefault(dependency, set()).add(module)
    allowed = set(declared)
    pending = list(declared)
    while pending:
        dependency = pending.pop()
        for module in dependents.get(dependency, ()):
            if module not in allowed:
                allowed.add(module)
                pending.append(module)
    return tuple(sorted(allowed))


def _module_metadata(snapshot):
    modules = {}
    dependencies = {}
    records = {}
    for row in snapshot['modules']:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str):
            raise ValueError('invalid baseline module metadata')
        modules[row['name']] = (
            row.get('state'),
            row.get('version'),
        )
    for row in snapshot['dependencies']:
        if not isinstance(row, dict):
            raise ValueError('invalid baseline module dependency')
        module = row.get('module')
        dependency = row.get('dependency')
        if not isinstance(module, str) or not isinstance(dependency, str):
            raise ValueError('invalid baseline module dependency')
        dependencies.setdefault(module, []).append((
            dependency,
            bool(row.get('auto_install_required')),
        ))
    for row in snapshot['records']:
        if not isinstance(row, dict):
            raise ValueError('invalid baseline XML identity')
        module = row.get('module')
        name = row.get('name')
        model = row.get('model')
        res_id = row.get('res_id')
        if (
            not isinstance(module, str)
            or not isinstance(name, str)
            or not isinstance(model, str)
            or not isinstance(res_id, int)
        ):
            raise ValueError('invalid baseline XML identity')
        records.setdefault(module, []).append((
            name,
            model,
            res_id,
            bool(row.get('noupdate')),
        ))
    return {
        'modules': modules,
        'dependencies': {
            module: tuple(sorted(values))
            for module, values in dependencies.items()
        },
        'records': {
            module: tuple(sorted(values))
            for module, values in records.items()
        },
    }


def _field_metadata(snapshot):
    fields = {}
    for row in snapshot['fields']:
        if not isinstance(row, dict):
            raise ValueError('invalid baseline field metadata')
        model = row.get('model')
        name = row.get('name')
        modules = row.get('modules')
        if (
            not isinstance(model, str)
            or not isinstance(name, str)
            or not isinstance(modules, str)
        ):
            raise ValueError('invalid baseline field metadata')
        owners = frozenset(
            module for module in modules.split(',') if module
        )
        key = (model, name)
        if key in fields:
            raise ValueError('duplicate baseline field metadata')
        fields[key] = (
            (
                row.get('ttype'),
                row.get('relation'),
                row.get('relation_field'),
                bool(row.get('store')),
                bool(row.get('required')),
                bool(row.get('readonly')),
                row.get('state'),
            ),
            owners,
        )
    return fields


def validate_baseline_upgrade(before, after, upgrade_modules):
    """Fail only when an upgrade changes module ownership outside its declared closure."""
    allowed = baseline_upgrade_allowlist(before, upgrade_modules)
    allowed_set = set(allowed)
    before_metadata = _module_metadata(before)
    after_metadata = _module_metadata(after)
    before_fields = _field_metadata(before)
    after_fields = _field_metadata(after)
    violations = []
    changed = set(upgrade_modules)
    inventory_changed = (
        set(before_metadata['modules']) ^ set(after_metadata['modules'])
    )
    changed.update(inventory_changed)
    if inventory_changed:
        violations.append(
            'module inventory changed: '
            + ','.join(sorted(inventory_changed))
        )
    for module in set(before_metadata['modules']) & set(after_metadata['modules']):
        before_module = before_metadata['modules'][module]
        after_module = after_metadata['modules'][module]
        if before_module != after_module:
            changed.add(module)
            if module not in allowed_set:
                violations.append(
                    f'{module}: module state/version changed'
                )
        if before_module[0] == 'installed' and after_module[0] != 'installed':
            violations.append(
                f'{module}: installed module left installed state'
            )
    for category in ('dependencies', 'records'):
        for module in (
            set(before_metadata[category])
            | set(after_metadata[category])
        ):
            if (
                before_metadata[category].get(module, ())
                != after_metadata[category].get(module, ())
            ):
                changed.add(module)
                if module not in allowed_set:
                    violations.append(
                        f'{module}: {category} changed outside upgrade closure'
                    )
    for field in set(before_fields) | set(after_fields):
        before_field = before_fields.get(field)
        after_field = after_fields.get(field)
        if before_field == after_field:
            continue
        owners = set()
        if before_field is not None:
            owners.update(before_field[1])
        if after_field is not None:
            owners.update(after_field[1])
        changed.update(owner for owner in owners if owner in allowed_set)
        if owners.isdisjoint(allowed_set):
            violations.append(
                f'{field[0]}.{field[1]}: field metadata changed outside upgrade closure'
            )
    if violations:
        raise ValueError(
            'baseline upgrade escaped declared module closure: '
            + '; '.join(sorted(set(violations)))
        )
    return {
        'status': 'passed',
        'allowed_modules': list(allowed),
        'changed_modules': sorted(changed),
    }


def template_database_comment(dc, env, template_database):
    return command(
        dc + ['exec', '-T', 'db', 'psql', '-U', 'sc_test_odoo', '-d', 'postgres', '-Atc',
              "SELECT COALESCE(shobj_description(oid, 'pg_database'), '') "
              "FROM pg_database WHERE datname='" + template_database + "'"],
        env,
    ).stdout.strip()


def template_database_comment_sql(template_database, key):
    if (
        not re.fullmatch(r'sc_test_template__[a-z][a-z0-9_]*', template_database)
        or not re.fullmatch('[a-f0-9]{64}', str(key or ''))
    ):
        raise ValueError('invalid template identity')
    return f"COMMENT ON DATABASE {template_database} IS '{key}'"


def set_template_database_comment(dc, env, template_database, key):
    command(
        dc + ['exec', '-T', 'db', 'psql', '-U', 'sc_test_odoo', '-d', 'postgres', '-Atc',
              template_database_comment_sql(template_database, key)],
        env,
    )


def template_is_ready(
    *,
    database_comment,
    template_key,
    exists,
    requested_module_installed,
):
    return template_reuse_decision(
        database_comment=database_comment,
        template_key=template_key,
        exists=exists,
        requested_module_installed=requested_module_installed,
    ) == "reuse"


def template_reuse_decision(
    *,
    database_comment,
    template_key,
    exists,
    requested_module_installed,
):
    if not exists:
        return "rebuild:template_missing"
    if database_comment != template_key:
        return "rebuild:template_identity_changed"
    if not requested_module_installed:
        return "rebuild:requested_module_missing"
    return "reuse"


def module_lifecycle_cli(template_module, upgrade_modules=()):
    modules = tuple(sorted(set(upgrade_modules)))
    if modules:
        if any(
            not isinstance(module, str)
            or not re.fullmatch('[a-z][a-z0-9_]*', module)
            for module in modules
        ):
            raise ValueError('invalid upgrade module identity')
        return '-u ' + ','.join(modules)
    if not isinstance(template_module, str) or not re.fullmatch(
        '[a-z][a-z0-9_]*',
        template_module,
    ):
        raise ValueError('invalid template module identity')
    return '-i "$SC_TEST_MODULE"'


def _source_rows_digest(rows):
    return hashlib.sha256(
        json.dumps(
            sorted(rows, key=lambda row: row['path']),
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
    ).hexdigest()


def template_upgrade_compatibility(identity):
    """Build a compact, content-bound description of a reusable template baseline."""
    if not isinstance(identity, dict):
        return None
    components = identity.get('components')
    closure = identity.get('dependency_closure')
    manifest = identity.get('source_manifest')
    template_key = identity.get('template_key')
    if (
        identity.get('schema') != 'local-test-template-identity/v1'
        or not isinstance(components, dict)
        or not isinstance(closure, list)
        or closure != sorted(set(closure))
        or not isinstance(manifest, dict)
        or manifest.get('schema') != 'local-test-template-source-manifest/v1'
        or not isinstance(manifest.get('inputs'), list)
        or not isinstance(template_key, str)
        or not re.fullmatch('[a-f0-9]{64}', template_key)
    ):
        return None
    hidden_tests = manifest.get('hidden_test_directories')
    if (
        not isinstance(hidden_tests, list)
        or any(not isinstance(item, str) for item in hidden_tests)
    ):
        return None
    closure_set = set(closure)
    module_controls = {module: [] for module in closure}
    module_sources = {module: [] for module in closure}
    outside_module_sources = []
    other_sources = []
    for row in manifest['inputs']:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            return None
        if not template_installation_source_names((row['path'],)):
            continue
        match = ADDON_PATH.fullmatch(row['path'])
        if match is None:
            other_sources.append(row)
            continue
        module, relative = match.groups()
        if module not in closure_set:
            if not relative.startswith('tests/'):
                outside_module_sources.append(row)
            continue
        if relative.startswith('tests/'):
            continue
        if relative == '__manifest__.py' or relative == 'hooks.py':
            module_controls[module].append(row)
        else:
            module_sources[module].append(row)
    return {
        'schema': 'local-test-template-upgrade-compatibility/v1',
        'template_key': template_key,
        'runtime_image': components.get('runtime_image'),
        'postgresql_image': components.get('postgresql_image'),
        'profile_sha256': components.get('profile_sha256'),
        'template_module': components.get('template_module'),
        'portable_template': components.get('portable_template'),
        'dependency_closure': list(closure),
        'hidden_test_directories': list(hidden_tests),
        'module_controls': {
            module: _source_rows_digest(rows)
            for module, rows in module_controls.items()
        },
        'module_sources': {
            module: _source_rows_digest(rows)
            for module, rows in module_sources.items()
        },
        'outside_module_sources': _source_rows_digest(
            outside_module_sources
        ),
        'other_sources': _source_rows_digest(other_sources),
    }


def template_upgrade_candidates_from_compatibility(
    previous_compatibility,
    current_compatibility,
):
    """Return changed modules, or None when template reuse is incompatible."""
    if (
        not isinstance(previous_compatibility, dict)
        or not isinstance(current_compatibility, dict)
        or previous_compatibility.get('schema')
        != 'local-test-template-upgrade-compatibility/v1'
        or current_compatibility.get('schema')
        != 'local-test-template-upgrade-compatibility/v1'
    ):
        return None
    for key in (
        'runtime_image',
        'postgresql_image',
        'profile_sha256',
        'template_module',
        'portable_template',
        'dependency_closure',
        'other_sources',
    ):
        if previous_compatibility.get(key) != current_compatibility.get(key):
            return None
    legacy_controls = (
        previous_compatibility.get('outside_module_sources') is None
    )
    if (
        not legacy_controls
        and previous_compatibility.get('module_controls')
        != current_compatibility.get('module_controls')
    ):
        return None
    previous_modules = previous_compatibility.get('module_sources')
    current_modules = current_compatibility.get('module_sources')
    if (
        not isinstance(previous_modules, dict)
        or not isinstance(current_modules, dict)
        or set(previous_modules) != set(current_modules)
    ):
        return None
    changed = tuple(sorted(
        module
        for module in current_modules
        if previous_modules.get(module) != current_modules.get(module)
    ))
    return changed


def template_upgrade_candidates(previous_identity, current_identity):
    """Return installed modules that may be upgraded from the prior template."""
    return template_upgrade_candidates_from_compatibility(
        template_upgrade_compatibility(previous_identity),
        template_upgrade_compatibility(current_identity),
    )


def environment_plan(
    *,
    environment,
    template_module,
    requested_module,
    template_database,
    template_key,
    decision,
    upgrade_modules=(),
):
    result = {
        "decision": decision,
        "environment": environment,
        "requested_module": requested_module,
        "template_database": template_database,
        "template_key": template_key,
        "template_module": template_module,
    }
    if upgrade_modules:
        result["upgrade_modules"] = list(upgrade_modules)
    return result


def emit_environment_plan(**kwargs):
    print(
        "[local.test] environment_plan="
        + json.dumps(environment_plan(**kwargs), sort_keys=True),
        flush=True,
    )


def cleanup_carrier(name, env, *, project_name=None):
    project_name = project_name or IDENTITY['COMPOSE_PROJECT_NAME']
    found = command(['docker', 'ps', '-aq', '--filter', 'name=^/' + name + '$'], env).stdout.strip()
    if not found:
        return 'absent'
    rows = json.loads(command(['docker', 'inspect', found], env).stdout)
    if len(rows) != 1 or rows[0].get('Name') != '/' + name:
        raise ValueError('carrier cleanup identity mismatch')
    labels = rows[0]['Config'].get('Labels') or {}
    if (
        labels.get('com.docker.compose.project') != project_name
        or labels.get('com.docker.compose.service') != 'odoo'
    ):
        raise ValueError('carrier cleanup owner mismatch')
    command(['docker', 'rm', '-f', rows[0]['Id']], env)
    if command(['docker', 'ps', '-aq', '--filter', 'name=^/' + name + '$'], env).stdout.strip():
        raise ValueError('carrier remains after cleanup')
    return 'removed_exact_carrier'


UPGRADE_REHEARSAL_DEFINITIONS = {
    'payment_approval_order': {
        'script': '/mnt/scripts/test/payment_approval_upgrade_rehearsal.py',
        'phase_env': 'SC_APPROVAL_UPGRADE_PHASE',
        'evidence_prefix': 'APPROVAL_UPGRADE_EVIDENCE=',
    },
    'approval_default_ownership': {
        'script': '/mnt/scripts/test/approval_default_ownership_upgrade_rehearsal.py',
        'phase_env': 'SC_APPROVAL_OWNERSHIP_UPGRADE_PHASE',
        'evidence_prefix': 'APPROVAL_OWNERSHIP_UPGRADE_EVIDENCE=',
    },
    'business_foundation_ownership': {
        'script': '/mnt/scripts/test/business_foundation_ownership_upgrade_rehearsal.py',
        'phase_env': 'SC_BUSINESS_FOUNDATION_UPGRADE_PHASE',
        'evidence_prefix': 'BUSINESS_FOUNDATION_UPGRADE_EVIDENCE=',
    },
}


def validate_upgrade_rehearsal(scenario, module):
    if not scenario:
        return ''
    if scenario not in UPGRADE_REHEARSAL_DEFINITIONS or module != 'smart_construction_core':
        raise ValueError('upgrade rehearsal requires an explicit registered construction module scenario')


def upgrade_rehearsal_script(scenario, module, database):
    validate_upgrade_rehearsal(scenario, module)
    if not scenario:
        return ''
    if not ATTEMPT_DATABASE_RE.fullmatch(str(database or '')):
        raise ValueError('upgrade rehearsal requires an exact attempt database')
    definition = UPGRADE_REHEARSAL_DEFINITIONS[scenario]
    return r"""
common=(--db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" -d __ATTEMPT_DATABASE__ --db-filter='^__ATTEMPT_DATABASE__$' --data-dir=/tmp/sc-test-data --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux --without-demo=all --no-http --workers=0 --max-cron-threads=0)
export SC_TEST_UPGRADE_REHEARSAL=__SCENARIO__
for phase in prepare after_upgrade_1 after_upgrade_2; do
  if [ "$phase" != prepare ]; then
    echo "LOCAL_TEST_REAL_UPGRADE=$phase"
    python3 /usr/bin/odoo "${common[@]}" -u smart_construction_core --stop-after-init
  fi
  export __PHASE_ENV__="$phase"
  python3 /usr/bin/odoo shell "${common[@]}" --shell-interface=python < __SCRIPT__
done
""".replace('__ATTEMPT_DATABASE__', database).replace(
        '__SCENARIO__', scenario
    ).replace('__PHASE_ENV__', definition['phase_env']).replace(
        '__SCRIPT__', definition['script']
    )


def upgrade_rehearsal_outcome(log, scenario, database):
    if not scenario:
        return []
    definition = UPGRADE_REHEARSAL_DEFINITIONS.get(scenario)
    if not definition:
        raise ValueError('unsupported upgrade rehearsal scenario')
    prefix = re.escape(definition['evidence_prefix'])
    rows = [
        json.loads(row)
        for row in re.findall(r'^' + prefix + r'(.+)$', log, re.M)
    ]
    phases = ['prepare', 'after_upgrade_1', 'after_upgrade_2']
    if ([row.get('phase') for row in rows] != phases
            or any(row.get('status') != 'passed' or row.get('database') != database for row in rows)
            or re.findall(r'^LOCAL_TEST_REAL_UPGRADE=(.+)$', log, re.M) != phases[1:]):
        raise ValueError('missing/duplicate/failed real upgrade rehearsal phases')
    return rows


def managed_runtime(path):
    values = profile(path)
    identity = test_identity(ROOT)
    profile_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    env = {k: os.environ[k] for k in ('PATH', 'HOME', 'DOCKER_HOST', 'DOCKER_CONFIG') if k in os.environ}
    env.update(values)
    env.update(identity)
    env.update(ENV_FILE=str(path), SC_ENVIRONMENT='test', SC_ALLOW_DEMO_DATA='0')
    dc = [
        'docker', 'compose', '--env-file', str(path),
        '-p', identity['COMPOSE_PROJECT_NAME'],
        '-f', str(ROOT / 'docker-compose.yml'),
        '-f', str(ROOT / 'docker-compose.test-isolation.yml'),
    ]
    config = json.loads(command(dc + ['config', '--format', 'json'], env).stdout)
    compose_config(config, identity)
    return values, identity, profile_sha, env, dc, config


def image_identity(config, env):
    return command(['docker', 'image', 'inspect', config['services']['odoo']['image'],
                    '--format', '{{.Id}}'], env).stdout.strip()


def main(argv=None):
    counters = {}
    token = _CONTROL_SQL.set(counters)
    try:
        return run_local(argv, counters)
    finally:
        _CONTROL_SQL.reset(token)


def run_local(argv, counters):
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=['prepare', 'up', 'down', 'test'])
    ap.add_argument('--env-file', type=Path, default=PROFILE)
    ap.add_argument('--module', default='')
    ap.add_argument('--tags', default='')
    ap.add_argument('--upgrade-scenario',
                    choices=[''] + sorted(UPGRADE_REHEARSAL_DEFINITIONS),
                    default=os.environ.get('LOCAL_TEST_UPGRADE_SCENARIO', ''))
    ap.add_argument('--order', choices=['forward','reverse','random'], default='forward')
    ap.add_argument('--reuse-database', action='store_true')
    ap.add_argument(
        '--template-upgrade',
        action='store_true',
        default=os.environ.get('LOCAL_TEST_TEMPLATE_UPGRADE') == '1',
    )
    args = ap.parse_args(argv)
    started = time.monotonic()
    try:
        if not ORDER_DRIVER.is_file() or ORDER_DRIVER.is_symlink():
            raise ValueError('ordered test driver missing or unsafe')
        module, tags = selection(args.module, args.tags) if args.action == 'test' else ('', '')
        template_module = module
        template_database = ''
        template_upgrade_modules = ()
        template_upgrade_source_asset = None
        template_upgrade_source_main_sha = None
        template_upgrade_seconds = None
        restored_compatible_asset = None
        baseline_main_commit = None
        baseline_registered = False
        if args.action == 'test':
            (
                configuration_fact_scope,
                native_field_scope,
                scope_sha256,
            ) = test_scope_receipt_values()
            check_static_fact_errors(configuration_fact_scope, native_field_scope)
            release_mode = product_fact_release_mode()
            template_module = str(
                os.environ.get("LOCAL_TEST_TEMPLATE_MODULE") or module
            ).strip()
            selection(template_module, "/" + template_module)
            require_template_coverage(template_module, module)
            template_database = template_database_name(template_module)
        validate_upgrade_rehearsal(args.upgrade_scenario, module)
        if args.upgrade_scenario and args.action != 'test':
            raise ValueError('upgrade rehearsal is only a fresh test attempt')
        values, identity, profile_sha, env, dc, config = managed_runtime(args.env_file)
        if args.action == "test":
            head_before = candidate_head(env)
            baseline_main_commit = main_baseline_commit(env)
        # The lock is worktree-scoped. Different worktrees use different Compose
        # projects and volumes, so they cannot contend for the same database.
        common = Path(command(['git', 'rev-parse', '--git-common-dir'], env).stdout.strip()).resolve()
        lock_requested = time.monotonic()
        with (common / ('local-test-' + worktree_key(ROOT) + '.lock')).open('w') as lock, ExitStack() as teardown:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock_acquired = time.monotonic()
            lock_acquisition_seconds = lock_acquired - lock_requested
            # Existing named resources must be owned by this exact project.
            for name in (
                identity['DB_DATA'],
                identity['REDIS_DATA'],
                identity['ODOO_DATA'],
            ):
                found = command(['docker', 'volume', 'ls', '--filter', 'name=^' + name + '$', '--format', '{{.Name}}'], env).stdout.strip()
                if found:
                    rows = json.loads(command(['docker', 'volume', 'inspect', name], env).stdout)
                    if (
                        len(rows) != 1
                        or (rows[0].get('Labels') or {}).get('com.docker.compose.project')
                        != identity['COMPOSE_PROJECT_NAME']
                    ):
                        raise ValueError('unowned test volume')
            running = command([
                'docker', 'ps',
                '--filter',
                'label=com.docker.compose.project=' + identity['COMPOSE_PROJECT_NAME'],
                '--format', '{{.Label "com.docker.compose.service"}}',
            ], env).stdout.splitlines()
            if set(running) - {'db', 'redis'}:
                raise ValueError('concurrent application/test carrier; no database mutation allowed')
            if args.action == 'prepare':
                print('[local.test] validated registered identity; no runtime writes')
                return 0
            test_network(identity['COMPOSE_PROJECT_NAME'], env, create=args.action != 'down')
            if args.action == 'down':
                command(dc + ['down'], env)
                return 0
            if args.action == 'test' and not running:
                # Preserve explicitly running test services. Fresh attempts own
                # their containers and network, while named volumes keep the template.
                teardown.callback(command, dc + ['down'], env)
            command(dc + ['up', '-d', '--wait', 'db', 'redis'], env)
            prerequisites_ready = time.monotonic()
            counters.clear()
            if args.action == 'up':
                return 0
            # Exact disposable target only. DB and volume names cannot be overridden.
            actual = command(dc + ['exec', '-T', 'db', 'psql', '-U', 'sc_test_odoo', '-d', 'postgres', '-Atc', 'SELECT current_user'], env).stdout.strip()
            if actual != 'sc_test_odoo':
                raise ValueError('database role readback mismatch')
            output = ROOT / '.runtime/test-baseline' / str(time.time_ns())
            output.mkdir(parents=True)
            print('[local.test] attempt=' + output.name, flush=True)
            database = attempt_database_name(output.name)
            runtime_identity = attempt_identity(database)
            runtime_env = dict(env, **runtime_identity)
            environment_name = identity['COMPOSE_PROJECT_NAME'] + '/' + database
            rehearsal_script = upgrade_rehearsal_script(
                args.upgrade_scenario,
                module,
                database,
            )
            if args.reuse_database and rehearsal_script:
                raise ValueError('upgrade rehearsal requires a fresh database attempt')
            log = output / 'odoo.log'
            image_id = image_identity(config, env)
            postgresql_image = None
            if args.reuse_database:
                postgresql_container = command(
                    dc + ['ps', '-q', 'db'],
                    env,
                ).stdout.strip()
                if not postgresql_container:
                    raise ValueError('test PostgreSQL carrier is unavailable')
                postgresql_image = command(
                    [
                        'docker',
                        'inspect',
                        postgresql_container,
                        '--format',
                        '{{.Image}}',
                    ],
                    env,
                ).stdout.strip()
            if candidate_head(env) != head_before:
                raise ValueError('candidate changed during prerequisites')
            source_before = source_fingerprint(env)
            test_surface_before = test_surface_fingerprint(ROOT, module)
            names = command(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], env).stdout.split('\0')
            snapshot = Path(teardown.enter_context(tempfile.TemporaryDirectory(dir=output)))
            override = freeze_inputs(ROOT, snapshot, set(names) - {""}, image_id)
            frozen_dc = dc + ["-f", str(override)]
            check_frozen(env, head_before, source_before, snapshot)
            schema_sha = schema_fingerprint(env)
            upgrade_schema_sha = upgrade_schema_fingerprint(env)
            shared_archive = (
                template_archive.archive_directory()
                if args.reuse_database and (module, template_module) == (
                    'smart_construction_core', 'smart_construction_scene'
                )
                else None
            )
            hidden_tests = installation_test_directories() if args.reuse_database else ()
            for directory in hidden_tests:
                (snapshot / directory).mkdir(parents=True, exist_ok=True)
            marker = template_marker(template_module)
            local_enabled = (
                args.reuse_database
                and os.environ.get("GITHUB_ACTIONS") != "true"
            )
            local_observation = local_enabled
            unread = prior_unread_inputs(marker, snapshot) if local_observation else ()
            if args.reuse_database:
                installation_sources, source_manifest = (
                    product_template_installation_identity(
                        env,
                        hidden_tests,
                        snapshot=snapshot,
                        unread=unread,
                        paths=names,
                    )
                )
            else:
                installation_sources, source_manifest = None, None
            shared_identity = None
            local_store = (
                template_archive.LocalTemplateAssetStore(
                    common / template_archive.LOCAL_STORE_DIRECTORY
                )
                if local_enabled
                else None
            )
            local_asset_identity = None
            archive_origin = None
            pg = dc + ['exec', '-T', 'db']
            base_image = config['services']['odoo']['build']['args'][
                'ODOO_BASE_IMAGE'
            ]
            if shared_archive is not None:
                odoo_runtime = template_archive.installation_witness(
                    shared_archive, odoo_image_id=image_id,
                    postgres_image_id=postgresql_image,
                    base_image=base_image, source_sha256=installation_sources,
                )
                if odoo_runtime is None:
                    shared_archive = None
                else:
                    shared_identity = template_archive.archive_identity(
                        schema=installation_sources, odoo_runtime=odoo_runtime,
                        postgres_image=postgresql_image, base_image=base_image,
                        profile=values, template_module=template_module,
                    )
            portable_manifest = None
            if local_store is not None:
                portable_sources, portable_manifest = (
                    product_template_installation_identity(
                        env,
                        hidden_tests,
                        snapshot=snapshot,
                        unread=(),
                        paths=names,
                    )
                )
                portable_key_inputs = {
                    'schema': schema_sha,
                    'installation_sources': portable_sources,
                    'profile': profile_sha,
                    'image': image_id,
                    'template_module': template_module,
                }
                portable_template_key = hashlib.sha256(
                    json.dumps(
                        portable_key_inputs,
                        sort_keys=True,
                    ).encode()
                ).hexdigest()
                local_asset_identity = (
                    template_archive.local_asset_identity(
                        template_key=portable_template_key,
                        schema=schema_sha,
                        installation_sources=portable_sources,
                        odoo_runtime=local_store.runtime_fingerprint(
                            image_id
                        ),
                        postgres_image=postgresql_image,
                        base_image=base_image,
                        profile=values,
                        template_module=template_module,
                    )
                )
            template_key_inputs = {
                'schema': schema_sha, 'installation_sources': installation_sources,
                'profile': profile_sha, 'image': image_id, 'template_module': template_module,
            }
            if shared_identity is not None:
                template_key_inputs['portable_template'] = shared_identity
            template_key = hashlib.sha256(json.dumps(template_key_inputs, sort_keys=True).encode()).hexdigest()
            check_frozen(env, head_before, source_before)
            archive_restored = False
            archive_exported = False
            template_reused = False
            template_decision = "rebuild:template_reuse_disabled"
            current_template_identity = None
            rebuild_report = None
            identity_path = None
            rebuild_report_path = None
            marker_action = None
            clone_seconds = None
            template_restore_seconds = None
            template_rebuild_seconds = None
            template_upgrade_seconds = None
            template_asset_publish_seconds = None
            template_ready = False
            template_exists = False
            database_comment = ""
            previous_key = None
            previous_marker_action = None
            previous_identity = None
            template_upgrade_modules = ()
            template_upgrade_source_asset = None
            template_baseline_guard = None
            template_baseline_snapshot = None
            compatible_asset_compatibility = None
            requested_module_installed = False
            if args.reuse_database:
                def build_current_template_identity():
                    return template_identity_document(
                        template_key=template_key,
                        key_inputs=template_key_inputs,
                        schema=schema_sha,
                        installation_sources=installation_sources,
                        runtime_image=image_id,
                        postgresql_image=postgresql_image,
                        profile_sha256=profile_sha,
                        profile_values=values,
                        template_module=template_module,
                        dependency_closure=module_dependency_closure(
                            template_module
                        ),
                        source_manifest=source_manifest,
                        portable_template=shared_identity,
                    )

                template_exists = database_exists(
                    dc,
                    runtime_env,
                    template_database,
                    template_database=template_database,
                )
                if template_exists:
                    previous_key = template_database_comment(
                        dc,
                        runtime_env,
                        template_database,
                    ) or None

                restore_database = template_database

                def restored_template_is_installed():
                    return (
                        module_is_installed(
                            dc,
                            runtime_env,
                            template_module,
                            restore_database,
                        )
                        and module_is_installed(
                            dc,
                            runtime_env,
                            module,
                            restore_database,
                        )
                    )

                if not template_exists and shared_archive is not None:
                    restore_started = time.monotonic()
                    archive_restored = template_archive.restore_template(
                        shared_archive, shared_identity, pg, runtime_env, template_database,
                        restored_template_is_installed,
                        command=command,
                    )
                    template_restore_seconds = (
                        time.monotonic() - restore_started
                    )
                    if archive_restored:
                        archive_origin = 'ci'
                elif (
                    local_store is not None
                    and local_asset_identity is not None
                    and (not template_exists or previous_key != template_key)
                ):
                    # Restore into the isolated attempt while the old slot is live.
                    if template_exists:
                        restore_database = database
                    restore_started = time.monotonic()
                    archive_restored = local_store.restore_template(
                        local_asset_identity,
                        pg,
                        runtime_env,
                        restore_database,
                        restored_template_is_installed,
                        command=command,
                    )
                    if archive_restored and unread:
                        # The displaced slot's read observations do not describe
                        # the restored installation. Bind all portable inputs.
                        unread = ()
                        installation_sources = portable_sources
                        source_manifest = portable_manifest
                        template_key_inputs['installation_sources'] = portable_sources
                        template_key = hashlib.sha256(
                            json.dumps(template_key_inputs, sort_keys=True).encode()
                        ).hexdigest()
                    if archive_restored and template_exists:
                        try:
                            check_frozen(env, head_before, source_before)
                            if (image_identity(config, env) != image_id
                                    or hashlib.sha256(args.env_file.read_bytes()).hexdigest() != profile_sha):
                                raise ValueError('test environment changed before publishing the template')
                            swap_restored_template(pg, runtime_env, template_database, database, template_key)
                        finally:
                            # On commit this name holds the old slot; on rollback it holds the staging copy.
                            command(pg + ['dropdb', '-U', 'sc_test_odoo', '--if-exists', database], runtime_env)
                    template_restore_seconds = (
                        time.monotonic() - restore_started
                    )
                    if archive_restored:
                        archive_origin = 'local'
                if (
                    not template_exists
                    and not archive_restored
                    and args.template_upgrade
                    and local_store is not None
                ):
                    current_compatibility = (
                        template_upgrade_compatibility(
                            {
                                **build_current_template_identity(),
                                'source_manifest': (
                                    portable_manifest
                                    if portable_manifest is not None
                                    else source_manifest
                                ),
                            }
                        )
                    )
                    if current_compatibility is not None:
                        for (
                            source_main_sha,
                            asset_identity,
                            asset_compatibility,
                        ) in local_store.baseline_assets():
                            upgrade_candidates = (
                                template_upgrade_candidates_from_compatibility(
                                    asset_compatibility,
                                    current_compatibility,
                                )
                            )
                            old_key = asset_compatibility.get('template_key')
                            if (
                                upgrade_candidates is None
                                or not isinstance(old_key, str)
                                or not re.fullmatch('[a-f0-9]{64}', old_key)
                            ):
                                continue
                            restore_started = time.monotonic()
                            restored = local_store.restore_template(
                                asset_identity,
                                pg,
                                runtime_env,
                                template_database,
                                restored_template_is_installed,
                                command=command,
                            )
                            template_restore_seconds = (
                                time.monotonic() - restore_started
                            )
                            if not restored:
                                continue
                            compatible_asset_compatibility = (
                                asset_compatibility
                            )
                            restored_compatible_asset = asset_identity
                            template_upgrade_source_main_sha = (
                                source_main_sha
                            )
                            previous_key = old_key
                            template_exists = True
                            set_template_database_comment(
                                dc,
                                runtime_env,
                                template_database,
                                old_key,
                            )
                            break
                if archive_restored and not template_exists:
                    set_template_database_comment(
                        dc,
                        runtime_env,
                        template_database,
                        template_key,
                    )
                    template_exists = True
                database_comment = (
                    template_database_comment(dc, runtime_env, template_database)
                    if template_exists
                    else ""
                )
                requested_module_installed = (
                    module_is_installed(dc, runtime_env, module, template_database)
                    if template_exists
                    else False
                )

                current_template_identity = (
                    build_current_template_identity()
                )
                current_compatibility_identity = {
                    **current_template_identity,
                    'source_manifest': (
                        portable_manifest
                        if portable_manifest is not None
                        else source_manifest
                    ),
                }
                current_upgrade_compatibility = (
                    template_upgrade_compatibility(
                        current_compatibility_identity
                    )
                )
                template_decision = template_reuse_decision(
                    database_comment=database_comment,
                    template_key=template_key,
                    exists=template_exists,
                    requested_module_installed=requested_module_installed,
                )
                template_ready = template_decision == "reuse"
                if previous_key:
                    previous_marker_action, previous_identity = (
                        inspect_template_identity_marker(marker, previous_key)
                    )
                # A full template marker can be reclassified with the current
                # compatibility rules. Prefer it over compact legacy asset
                # metadata whose control digests mixed test files with runtime
                # controls and can no longer be separated safely.
                previous_upgrade_compatibility = None
                if previous_identity is not None:
                    previous_upgrade_compatibility = (
                        template_upgrade_compatibility(previous_identity)
                    )
                if previous_upgrade_compatibility is None:
                    previous_upgrade_compatibility = (
                        compatible_asset_compatibility
                    )
                matched_previous_asset = None
                if (
                    previous_upgrade_compatibility is None
                    and previous_key
                    and local_store is not None
                ):
                    for asset_identity, asset_compatibility in (
                        local_store.compatible_assets()
                    ):
                        if asset_compatibility.get('template_key') == previous_key:
                            previous_upgrade_compatibility = (
                                asset_compatibility
                            )
                            matched_previous_asset = asset_identity
                            break
                if (
                    args.template_upgrade
                    and template_decision == "rebuild:template_identity_changed"
                    and template_exists
                ):
                    upgrade_candidates = ()
                    if previous_upgrade_compatibility is not None:
                        upgrade_candidates = (
                            template_upgrade_candidates_from_compatibility(
                                previous_upgrade_compatibility,
                                current_upgrade_compatibility,
                            )
                        )
                    elif previous_identity is not None:
                        upgrade_candidates = template_upgrade_candidates(
                            previous_identity,
                            current_template_identity,
                        )
                    if upgrade_candidates is not None:
                        template_upgrade_source_asset = (
                            restored_compatible_asset
                            or matched_previous_asset
                        )
                        if upgrade_candidates:
                            template_upgrade_modules = tuple(sorted(
                                set(upgrade_candidates) | {template_module}
                            ))
                            template_decision = "reuse:upgrade"
                            template_ready = False
                        else:
                            # Only excluded host controls or modules outside the
                            # installed closure changed. The database content is
                            # unchanged; migrate its identity without running Odoo.
                            template_upgrade_modules = ()
                            template_decision = "reuse:identity_migrated"
                            template_ready = True
                            set_template_database_comment(
                                dc,
                                runtime_env,
                                template_database,
                                template_key,
                            )
                            database_comment = template_key
            if archive_restored:
                template_decision = (
                    "reuse:verified_local_archive"
                    if archive_origin == 'local'
                    else "reuse:verified_ci_archive"
                )
            emit_environment_plan(
                environment=environment_name,
                template_module=template_module,
                requested_module=module,
                template_database=template_database,
                template_key=template_key,
                decision=template_decision,
                upgrade_modules=template_upgrade_modules,
            )
            if args.reuse_database:
                current_template_identity = (
                    build_current_template_identity()
                )
                rebuild_report = template_rebuild_report(
                    previous_key=previous_key,
                    previous_identity=previous_identity,
                    previous_marker_action=previous_marker_action,
                    current_identity=current_template_identity,
                    template_decision=template_decision,
                )
                identity_path, rebuild_report_path = (
                    persist_template_identity_observation(
                        output,
                        marker,
                        current_template_identity,
                        rebuild_report,
                        publish_marker=False,
                        unread_helpers=unread,
                        upgrade_schema_fingerprint=upgrade_schema_sha,
                    )
                )
            command(dc + ['exec', '-T', 'db', 'dropdb', '-U', 'sc_test_odoo', '--if-exists', database], runtime_env)
            if args.reuse_database:
                if not template_ready:
                    template_rebuild_started = time.monotonic()
                    if template_upgrade_modules:
                        command(
                            dc + [
                                'exec', '-T', 'db',
                                'createdb', '-U', 'sc_test_odoo',
                                '-T', template_database, database,
                            ],
                            runtime_env,
                        )
                        template_baseline_snapshot = (
                            baseline_upgrade_snapshot(
                                dc,
                                runtime_env,
                                database,
                            )
                        )
                    prepare_carrier = (
                        identity['COMPOSE_PROJECT_NAME'] + '-prepare-' + output.name
                    )
                    prepare_script = '''set -euo pipefail
for root in /mnt/source-addons /mnt/demo-addons /mnt/addons_external /mnt/scripts /mnt/config /mnt/docs; do
    grep -q " $root [^ ]* ro," /proc/self/mounts || { echo "expected read-only snapshot: $root"; exit 2; }
done
python3 -m pip install -q -r /mnt/config/requirements-test.txt
python3 -c 'import os; assert os.environ["DB_NAME"]=="__ATTEMPT_DATABASE__" and os.environ["SC_ENVIRONMENT"]=="test" and os.environ["SC_ALLOW_DEMO_DATA"]=="0"'
exec python3 /usr/bin/odoo --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" -d __ATTEMPT_DATABASE__ --db-filter='^__ATTEMPT_DATABASE__$' --data-dir=/tmp/sc-test-data --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux -i "$SC_TEST_MODULE" --without-demo=all --no-http --workers=0 --max-cron-threads=0 --stop-after-init --log-level=test
'''
                    prepare_script = prepare_script.replace(
                        '-i "$SC_TEST_MODULE"',
                        module_lifecycle_cli(
                            template_module,
                            template_upgrade_modules,
                        ),
                    )
                    if shared_archive is not None:
                        # The archive identity binds the immutable runtime image;
                        # test-only pip dependencies belong to the test carrier.
                        prepare_script = prepare_script.replace(
                            'python3 -m pip install -q -r /mnt/config/requirements-test.txt\n', '',
                        )
                    prepare_script = prepare_script.replace(
                        '__ATTEMPT_DATABASE__',
                        database,
                    )
                    prepare_run = frozen_dc + [
                        'run', '--name', prepare_carrier, '--rm', '--no-deps', '-T',
                        '-e', 'SC_ENVIRONMENT=test', '-e', 'SC_ALLOW_DEMO_DATA=0',
                        '-e', 'DB_NAME=' + database,
                        '-e', 'ODOO_DBFILTER=^' + database + '$',
                        '-e', 'SC_TEST_DB_NAME=' + database,
                        *installation_test_mounts(output, hidden_tests),
                        '-e', 'SC_TEST_MODULE=' + template_module,
                        '--entrypoint', 'bash', 'odoo', '-ec', prepare_script,
                    ]
                    try:
                        observer = (
                            observe_install(snapshot, template_module)
                            if local_observation and not template_upgrade_modules
                            else nullcontext(())
                        )
                        with (output / 'prepare.log').open('w') as stream, observer as observed:
                            prepare_result = subprocess.run(
                                prepare_run,
                                cwd=ROOT,
                                env=runtime_env,
                                stdout=stream,
                                stderr=subprocess.STDOUT,
                                timeout=1800,
                            )
                        if prepare_result.returncode:
                            raise ValueError('test database template preparation failed')
                    finally:
                        cleanup_carrier(
                            prepare_carrier,
                            env,
                            project_name=identity['COMPOSE_PROJECT_NAME'],
                        )
                    check_frozen(env, head_before, source_before)
                    if template_upgrade_modules:
                        template_baseline_guard = validate_baseline_upgrade(
                            template_baseline_snapshot,
                            baseline_upgrade_snapshot(
                                dc,
                                runtime_env,
                                database,
                            ),
                            template_upgrade_modules,
                        )
                        unread = ()
                        installation_sources, source_manifest = (
                            product_template_installation_identity(
                                env,
                                hidden_tests,
                                snapshot=snapshot,
                                unread=(),
                                paths=names,
                            )
                        )
                        template_key_inputs[
                            'installation_sources'
                        ] = installation_sources
                        template_key = hashlib.sha256(json.dumps(template_key_inputs, sort_keys=True).encode()).hexdigest()
                        missing_upgrades = [
                            upgraded
                            for upgraded in template_upgrade_modules
                            if not module_is_installed(
                                dc,
                                runtime_env,
                                upgraded,
                                database,
                            )
                        ]
                        if missing_upgrades:
                            raise ValueError(
                                'template upgrade did not retain installed modules: '
                                + ','.join(missing_upgrades)
                            )
                    elif local_observation:
                        unread = sorted(observed)
                        installation_sources, source_manifest = (
                            product_template_installation_identity(
                                env,
                                hidden_tests,
                                snapshot=snapshot,
                                unread=unread,
                                paths=names,
                            )
                        )
                        template_key_inputs[
                            'installation_sources'
                        ] = installation_sources
                        template_key = hashlib.sha256(json.dumps(template_key_inputs, sort_keys=True).encode()).hexdigest()
                    # Never evict a validated template on failed install or candidate drift.
                    if (image_identity(config, env) != image_id
                            or hashlib.sha256(args.env_file.read_bytes()).hexdigest() != profile_sha):
                        raise ValueError("test environment changed before publishing the template")
                    command(dc + ['exec', '-T', 'db', 'dropdb', '-U', 'sc_test_odoo', '--if-exists', template_database], runtime_env)
                    command(dc + ['exec', '-T', 'db', 'createdb', '-U', 'sc_test_odoo', '-T', database, template_database], runtime_env)
                    command(dc + ['exec', '-T', 'db', 'dropdb', '-U', 'sc_test_odoo', '--if-exists', database], runtime_env)
                    if not module_is_installed(dc, runtime_env, module, template_database):
                        raise ValueError(
                            'prepared template does not include requested test module: '
                            f'{template_module} -> {module}'
                        )
                    set_template_database_comment(dc, runtime_env, template_database, template_key)
                    prepare_seconds = (
                        time.monotonic() - template_rebuild_started
                    )
                    if template_upgrade_modules:
                        template_upgrade_seconds = prepare_seconds
                    else:
                        template_rebuild_seconds = prepare_seconds
                current_template_identity = (
                    build_current_template_identity()
                )
                current_upgrade_compatibility = (
                    template_upgrade_compatibility(
                        {
                            **current_template_identity,
                            'source_manifest': (
                                portable_manifest
                                if portable_manifest is not None
                                else source_manifest
                            ),
                        }
                    )
                )
                rebuild_report = template_rebuild_report(
                    previous_key=previous_key,
                    previous_identity=previous_identity,
                    previous_marker_action=previous_marker_action,
                    current_identity=current_template_identity,
                    template_decision=template_decision,
                )
                if template_ready:
                    marker_action = (
                        template_identity_marker_action(marker, template_key)
                    )
                    publish_template_marker = (
                        marker_action != 'verified_existing'
                    )
                else:
                    marker_action = 'published_new_identity'
                    publish_template_marker = True
                identity_path, rebuild_report_path = (
                    persist_template_identity_observation(
                        output,
                        marker,
                        current_template_identity,
                        rebuild_report,
                        publish_marker=publish_template_marker,
                        unread_helpers=unread,
                        upgrade_schema_fingerprint=upgrade_schema_sha,
                    )
                )
                if template_ready:
                    check_frozen(env, head_before, source_before)
                if shared_archive is not None and not archive_restored:
                    publish_started = time.monotonic()
                    archive_exported = template_archive.export_template(
                        shared_archive, shared_identity, pg, runtime_env, template_database, values,
                        compatibility=current_upgrade_compatibility,
                    )
                    template_asset_publish_seconds = (
                        time.monotonic() - publish_started
                    )
                elif (
                    local_store is not None
                    and local_asset_identity is not None
                    and not archive_restored
                ):
                    publish_started = time.monotonic()
                    archive_exported = local_store.publish(
                        local_asset_identity,
                        pg,
                        runtime_env,
                        template_database,
                        values,
                        compatibility=current_upgrade_compatibility,
                    )
                    template_asset_publish_seconds = (
                        time.monotonic() - publish_started
                    )
                if (
                    local_store is not None
                    and local_asset_identity is not None
                    and baseline_main_commit is not None
                ):
                    baseline_registered = local_store.register_baseline(
                        baseline_main_commit,
                        template_module,
                        local_asset_identity,
                    )
                clone_started = time.monotonic()
                command(dc + ['exec', '-T', 'db', 'createdb', '-U', 'sc_test_odoo', '-T', template_database, database], runtime_env)
                clone_seconds = time.monotonic() - clone_started
                template_reused = True
            carrier = identity['COMPOSE_PROJECT_NAME'] + '-attempt-' + output.name
            # Transient data-dir prevents prior filestore/sessions/config leakage.
            script = '''set -euo pipefail
for root in /mnt/source-addons /mnt/demo-addons /mnt/addons_external /mnt/scripts /mnt/config /mnt/docs; do
    grep -q " $root [^ ]* ro," /proc/self/mounts || { echo "expected read-only snapshot: $root"; exit 2; }
done
python3 -m pip install -q -r /mnt/config/requirements-test.txt
python3 -c 'import importlib.metadata as m,hashlib; print("LOCAL_TEST_PACKAGES="+hashlib.sha256("\\n".join(sorted(d.metadata["Name"]+"=="+d.version for d in m.distributions())).encode()).hexdigest())'
python3 -c 'import os; assert os.environ["DB_NAME"]=="__ATTEMPT_DATABASE__" and os.environ["SC_ENVIRONMENT"]=="test" and os.environ["SC_ALLOW_DEMO_DATA"]=="0"; print("LOCAL_TEST_IDENTITY=__ENVIRONMENT__")'
echo "LOCAL_TEST_RELEASE_MODE=$SC_PRODUCT_FACT_RELEASE_MODE"
exec python3 /tmp/odoo_ordered_tests.py --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" -d __ATTEMPT_DATABASE__ --db-filter='^__ATTEMPT_DATABASE__$' --data-dir=/tmp/sc-test-data --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux -i "$SC_TEST_MODULE" --without-demo=all --no-http --workers=0 --max-cron-threads=0 --test-enable --test-tags="$SC_TEST_TAGS" --stop-after-init --log-level=test
'''
            script = script.replace('__ATTEMPT_DATABASE__', database)
            script = script.replace('__ENVIRONMENT__', environment_name)
            if template_reused:
                script = script.replace(' -i "$SC_TEST_MODULE"', '')
            if rehearsal_script:
                script = script.replace('exec python3 /tmp/odoo_ordered_tests.py', 'python3 /tmp/odoo_ordered_tests.py') + rehearsal_script
            selected_scope_env = [
                part
                for value in selected_test_scope_environment()
                for part in ('-e', value)
            ]
            check_frozen(env, head_before, source_before)
            run = frozen_dc + ['run', '--name', carrier, '--rm', '--no-deps', '-T', '-v', str(snapshot / ORDER_DRIVER.relative_to(ROOT)) + ':/tmp/odoo_ordered_tests.py:ro', '-v', str(snapshot / SCOPE_TRANSPORT.relative_to(ROOT)) + ':/tmp/product_fact_scope_transport.py:ro', '-e', 'SC_ENVIRONMENT=test', '-e', 'SC_ALLOW_DEMO_DATA=0', '-e', 'DB_NAME=' + database, '-e', 'ODOO_DBFILTER=^' + database + '$', '-e', 'SC_TEST_DB_NAME=' + database, '-e', 'SC_TEST_ORDER=' + args.order, '-e', 'SC_TEST_ORDER_SEED=20261026', *selected_scope_env, '-e', 'SC_TEST_MODULE=' + module, '-e', 'SC_TEST_TAGS=' + tags, '-e', 'SC_EXTENSION_TEMPLATE_DB=' + template_database, '-e', 'SC_EXTENSION_LIFECYCLE_MATRIX=' + os.environ.get('SC_EXTENSION_LIFECYCLE_MATRIX', '0'), '--entrypoint', 'bash', 'odoo', '-ec', script]
            template_ready_at = time.monotonic()
            template_control_sql = counters.copy()
            counters.clear()
            process_status = 1
            cleanup = 'not_run'
            try:
                with log.open('w') as stream:
                    result = subprocess.run(run, cwd=ROOT, env=runtime_env, stdout=stream, stderr=subprocess.STDOUT, timeout=7200)
                    process_status = result.returncode
            except subprocess.TimeoutExpired:
                process_status = 124
            except OSError:
                process_status = 127
            finally:
                execution_finished = time.monotonic()
                counters.clear()
                try:
                    cleanup = cleanup_carrier(
                        carrier,
                        env,
                        project_name=identity['COMPOSE_PROJECT_NAME'],
                    )
                except (ValueError, OSError, subprocess.SubprocessError):
                    cleanup = 'failed'
                    process_status = 1
            text = log.read_text()
            for key in ('DB_PASSWORD', 'ADMIN_PASSWD', 'JWT_SECRET', 'SC_BOOTSTRAP_SECRET'):
                if values.get(key): text = text.replace(values[key], '[REDACTED]')
            log.write_text(text)
            guard_env = dict(runtime_env, orm_expect_database=database, orm_expect_identity=module + '.tests.')
            guard = subprocess.run(['bash', '-c', 'source scripts/ci/orm_result_guard.sh; evaluate_orm_outcome "$1" "$2"', 'guard', str(process_status), str(log)], cwd=snapshot, env=guard_env, capture_output=True, text=True)
            dirty = command(["git", "status", "--porcelain", "--untracked-files=normal"], env).stdout
            head_after = command(['git', 'rev-parse', 'HEAD'], env).stdout.strip()
            source_after = source_fingerprint(env)
            test_surface_after = test_surface_fingerprint(ROOT, module)
            profile_unchanged = (
                profile_sha
                == hashlib.sha256(args.env_file.read_bytes()).hexdigest()
            )
            image_after = image_identity(config, env)
            rehearsal = []
            try:
                rehearsal = upgrade_rehearsal_outcome(text, args.upgrade_scenario, database)
                stable = (head_before == head_after and source_before == source_after
                          and test_surface_before == test_surface_after and image_id == image_after
                          and profile_unchanged and not (formal_candidate() and dirty))
                cases = outcome(text, module, database) if guard.returncode == 0 and stable else []
            except ValueError:
                cases = []
            receipt = dict(schema='local-test-execution/v1', head=head_before, head_unchanged=head_before == head_after, frozen_inputs=True, source_fingerprint=source_before, source_unchanged=source_before == source_after, cleanup=cleanup,
                dirty=dirty, formal_candidate=formal_candidate(), profile=identity, purpose='test',
                attempt_database=database,
                configuration_fact_scope=configuration_fact_scope,
                native_field_scope=native_field_scope,
                scope_sha256=scope_sha256, product_fact_release_mode=release_mode,
                test_surface_fingerprint=test_surface_before,
                test_surface_unchanged=test_surface_before == test_surface_after,
                profile_sha256=profile_sha, profile_unchanged=profile_unchanged, image_id=image_id, image_unchanged=image_id == image_after, module=module, tags=tags, order=args.order, seed=20261026, execution_order=execution_order(text, database), packages_sha256=(re.findall(r'^LOCAL_TEST_PACKAGES=([a-f0-9]{64})$',text,re.M) or ['missing'])[0], fresh_database=True, transient_application_state=True,
                database_template_reused=template_reused, schema_fingerprint=schema_sha,
                upgrade_schema_fingerprint=upgrade_schema_sha,
                template_module=template_module, template_database=template_database,
                extension_matrix=os.environ.get('SC_EXTENSION_LIFECYCLE_MATRIX', '0'),
                template_decision=template_decision, template_key=template_key, unread_helper_count=len(unread),
                template_upgrade_modules=list(template_upgrade_modules),
                template_upgrade_source_asset=template_upgrade_source_asset,
                template_upgrade_source_main_sha=(
                    template_upgrade_source_main_sha
                ),
                template_upgrade_source_key=(
                    previous_key if template_upgrade_modules else None
                ),
                template_baseline_guard=template_baseline_guard,
                template_baseline_main_sha=baseline_main_commit,
                template_baseline_registered=baseline_registered,
                template_identity_file=(
                    str(identity_path.relative_to(ROOT))
                    if identity_path is not None
                    else None
                ),
                template_identity_sha256=(
                    hashlib.sha256(identity_path.read_bytes()).hexdigest()
                    if identity_path is not None
                    else None
                ),
                template_identity_components=(
                    current_template_identity['components']
                    if current_template_identity is not None
                    else None
                ),
                template_observation_digest=(
                    current_template_identity['observation_digest']
                    if current_template_identity is not None
                    else None
                ),
                template_rebuild_file=(
                    str(rebuild_report_path.relative_to(ROOT))
                    if rebuild_report_path is not None
                    else None
                ),
                template_rebuild_sha256=(
                    hashlib.sha256(rebuild_report_path.read_bytes()).hexdigest()
                    if rebuild_report_path is not None
                    else None
                ),
                template_rebuild=rebuild_report,
                template_identity_marker_action=marker_action,
                template_asset_store=(
                    'local'
                    if local_store is not None
                    else 'ci'
                    if shared_archive is not None
                    else None
                ),
                template_asset_identity=(
                    local_asset_identity or shared_identity
                ),
                template_archive_identity=(shared_identity or local_asset_identity),
                template_archive_restored=archive_restored,
                template_archive_exported=archive_exported,
                orm_metrics={
                    **orm_execution_metrics(text, database),
                    **fact_stage_metrics(text),
                    **preparation_metrics(
                        output,
                        database,
                        clone_seconds,
                        timings={
                            'lock_acquisition_seconds': lock_acquisition_seconds,
                            'runtime_startup_seconds': (
                                prerequisites_ready - lock_acquired
                            ),
                            'template_restore_seconds': template_restore_seconds,
                            'template_rebuild_seconds': template_rebuild_seconds,
                            'template_upgrade_seconds': template_upgrade_seconds,
                            'template_asset_publish_seconds': (
                                template_asset_publish_seconds
                            ),
                        },
                    ),
                    'template_and_clone_control_sql': template_control_sql,
                    'cleanup_control_sql': sum(counters.values()),
                    'prerequisite_seconds': round(prerequisites_ready - started, 3),
                    'template_and_clone_seconds': round(template_ready_at - prerequisites_ready, 3),
                    'odoo_carrier_seconds': round(execution_finished - template_ready_at, 3),
                    'cleanup_and_evidence_seconds': round(time.monotonic() - execution_finished, 3),
                },
                upgrade_rehearsal=rehearsal, cases=cases, count=len(cases), status='passed' if cases else 'failed', log=str(log.relative_to(ROOT)),
                log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(), process_status=process_status, guard_status=guard.returncode)
            (output / 'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
            print(guard.stdout, guard.stderr, '[local.test] receipt=' + str(output / 'receipt.json'), sep='\n')
            return 0 if cases else 1
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
        # Never echo subprocess argv, env or stderr: they can contain credentials.
        print('[local.test] BLOCKED ' + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
