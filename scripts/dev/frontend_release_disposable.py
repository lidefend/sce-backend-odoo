#!/usr/bin/env python3
"""Run the full local release in a fresh, profile-bound acceptance carrier."""
from __future__ import annotations

import ast
from contextlib import contextmanager
import errno
import time
import fcntl
import hashlib
import re
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys

from frontend_acceptance_runtime_profile import resolve

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / '.runtime/frontend-release-disposable'


def command(args, env, *, capture=False, check=True):
    return subprocess.run(args, cwd=ROOT, env=env, text=True,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None, check=check)


def require_absent(profile, env):
    project = profile['COMPOSE_PROJECT_NAME']
    rows = command(['docker', 'ps', '-aq', '--filter',
                    f'label=com.docker.compose.project={project}'], env, capture=True)
    if rows.stdout.strip():
        raise ValueError('disposable project already exists; refusing reuse or deletion')
    for key in ('DB_DATA', 'REDIS_DATA', 'ODOO_DATA'):
        if command(['docker', 'volume', 'inspect', profile[key]], env,
                   capture=True, check=False).returncode == 0:
            raise ValueError('disposable volume already exists; refusing reuse or deletion')
    if command(['docker', 'inspect', profile['BACKEND_ACCEPTANCE_NAME']], env,
               capture=True, check=False).returncode == 0:
        raise ValueError('disposable backend already exists')
    if Path(profile['FRONTEND_ACCEPTANCE_PIDFILE']).exists():
        raise ValueError('disposable frontend pidfile already exists')
    for key in ('ODOO_PORT', 'BACKEND_ACCEPTANCE_PORT', 'FRONTEND_ACCEPTANCE_PORT'):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', int(profile[key])))


def wait_purchase_absent(profile, env):
    from local_test_runner import test_network
    deadline = time.monotonic() + 75
    while True:
        try:
            require_absent(profile, env)
            return test_network(profile['COMPOSE_PROJECT_NAME'], env) is None
        except OSError as exc:
            # Browser connections may still be in TCP TIME_WAIT after teardown.
            if exc.errno != errno.EADDRINUSE or time.monotonic() >= deadline:
                raise
            time.sleep(2)


def write_credentials(path, head):
    values = dict(ENV='dev', DB_USER='odoo', DB_PASSWORD=secrets.token_hex(32),
                  ADMIN_PASSWD=secrets.token_hex(32), JWT_SECRET=secrets.token_hex(32),
                  SC_BOOTSTRAP_SECRET=secrets.token_hex(32),
                  SC_BOOTSTRAP_LOGIN='frontend_release_local', SCENE_CHANNEL='stable',
                  SCENE_USE_PINNED='0', SCENE_ROLLBACK='0', SC_SOURCE_REVISION=head,
                  SC_ACCEPTANCE_FIXTURE_PASSWORD=secrets.token_hex(24),
                  SC_ACCEPTANCE_FIXTURE_SCOPE='acceptance')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(''.join(f'{key}={value}\n' for key, value in values.items()))
    return values



def offline_stage(stage, args):
    """Reuse only exact-head offline results; runtime assertions always execute."""
    if stage not in ('unit', 'static') or not args:
        raise ValueError('unsupported offline checkpoint')
    env = os.environ.copy()
    if env.get('SC_ACCEPTANCE_RUNTIME_PROFILE') != 'disposable':
        raise ValueError('checkpoint requires the disposable runtime')
    head = command(['git', 'rev-parse', 'HEAD'], env, capture=True).stdout.strip()
    if command(['git', 'status', '--porcelain'], env, capture=True).stdout.strip():
        raise ValueError('checkpoint requires a clean source')
    identity = dict(head=head, command=args, profile=resolve('disposable'))
    def outputs():
        if stage == 'unit':
            return {}
        paths = [ROOT / 'artifacts/frontend-release-audit/static.json']
        paths.extend(sorted((ROOT / 'frontend/apps/web/dist').rglob('*')))
        return {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in paths if path.is_file()}
    checkpoint = STATE / (stage + '.json')
    previous = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
    if previous.get('identity') == identity and previous.get('outputs') == outputs() and previous.get('passed'):
        print('[release.disposable] REUSED exact-head ' + stage, flush=True)
        return 0
    status = command(args, env, check=False).returncode
    checkpoint.write_text(json.dumps(dict(identity=identity, passed=status == 0,
                                          outputs=outputs()), indent=2) + '\n')
    return status


def isolated_environment(probe=False):
    env = {key: os.environ[key] for key in ('PATH', 'HOME', 'DOCKER_CONFIG', 'XDG_RUNTIME_DIR')
           if key in os.environ}
    cpu_profile = os.environ.get('DELIVERY_HARDENING_CPU_PROFILE', '')
    if cpu_profile:
        if not probe or cpu_profile not in ('payment_detail', 'settlement_detail', 'execution_detail'):
            raise ValueError('CPU profiling requires a registered detail scenario in failure-probe mode')
        env['DELIVERY_HARDENING_CPU_PROFILE'] = cpu_profile
    return env


def runtime_declarations(source, path):
    tree = ast.parse(source)
    for node in tree.body:
        # This process-local cache generation is refreshed with the backend.
        if (path == 'addons/smart_core/handlers/ui_contract_v2.py'
                and isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == 'ASSEMBLED_CONTRACT_CACHE_VERSION'
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                and re.fullmatch(r'ui-contract-v2-demand-driven-snapshot-v[0-9]+', node.value.value)):
            node.value.value = '<runtime-cache-version>'
        for method in node.body if isinstance(node, ast.ClassDef) else [node]:
            if isinstance(method, ast.FunctionDef):
                method.body = [ast.Pass()]
    return ast.dump(tree)


def check_purchase_installation(installed, head, env):
    # Allow only runtime bodies and the assembled contract cache generation.
    # Module imports, signatures, decorators and all installation inputs stay frozen.
    paths = command(['git', 'diff', '--no-renames', '--name-only', '-z', installed, head, '--',
                     'addons', 'addons_external', 'demo_addons', 'scripts/test/frontend_acceptance_release_snapshot.py'],
                    env, capture=True).stdout.split(chr(0))
    for path in filter(None, paths):
        if not re.fullmatch(r'addons/smart_core/(delivery|handlers)/[a-z][a-z0-9_]*[.]py', path):
            raise ValueError('installed purchase source differs from candidate')
        before, after = (runtime_declarations(command(['git', 'show', f'{rev}:{path}'],
                                                      env, capture=True).stdout, path) for rev in (installed, head))
        if before != after:
            raise ValueError('installed purchase declarations differ from candidate')


def discard_purchase_backups(env):
    """Retire stopped replacements only after successful disposable purchase acceptance."""
    if (env.get('SC_DISPOSABLE_PURPOSE') != 'purchase'
            or env.get('SC_ACCEPTANCE_RUNTIME_PROFILE') != 'disposable'
            or env.get('COMPOSE_PROJECT_NAME') != 'sc-fe-local-purchase'
            or env.get('BACKEND_ACCEPTANCE_NAME') != 'sc-backend-odoo-local-purchase'
            or env.get('ODOO_DATA') != 'sc_fe_local_purchase_odoo'
            or env.get('DB_NAME') != 'sc_frontend_acceptance'
            or env.get('CONFIRM_ACCEPTANCE_CARRIER_DISCARD') != 'DISCARD_MANAGED_ACCEPTANCE_CARRIER'):
        raise ValueError('purchase cleanup requires confirmed disposable ownership')
    ids = command(['docker', 'ps', '-aq', '--no-trunc', '--filter', 'volume=' + env['ODOO_DATA'],
                   '--filter', 'label=com.docker.compose.oneoff=True'], env, capture=True).stdout.split()
    for cid in ids:
        if not re.fullmatch('[a-f0-9]{64}', cid):
            raise ValueError('invalid purchase backup id')
        fmt = ('{{.Name}}|{{.State.Status}}|{{index .Config.Labels "com.docker.compose.project"}}|'
               '{{index .Config.Labels "com.docker.compose.service"}}|'
               '{{index .Config.Labels "com.docker.compose.project.working_dir"}}')
        facts = command(['docker', 'inspect', '--format', fmt, cid], env, capture=True).stdout.strip()
        expected = f"/{env['BACKEND_ACCEPTANCE_NAME']}-rollback-{cid[:12]}|exited|sc-fe-local-purchase|odoo|{ROOT}"
        if facts != expected:
            raise ValueError('purchase backup ownership mismatch')
    for cid in ids:
        command(['docker', 'rm', cid], env)
    print(f'[purchase.cleanup] retired={len(ids)}', flush=True)


def business_decisions(env):
    """Create approval samples only after the direct (no rule) workflow."""
    output = command(['make', '--no-print-directory', 'acceptance.frontend.fixture'],
                     dict(env, SC_DISPOSABLE_PURCHASE='1', SC_FE_STD_02='approval',
                          SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT='1'), capture=True, check=False)
    rows = [line.removeprefix('FE_DECISIONS=') for line in output.stdout.splitlines()
            if line.startswith('FE_DECISIONS=')]
    if output.returncode or len(rows) != 1:
        for line in (output.stderr or '').splitlines():
            if re.match(r'^(?:[a-zA-Z.]*Error|[a-zA-Z.]*Exception|  File )', line):
                print(line[:240])
        raise ValueError('expected owned approval fixture')
    decisions = json.loads(rows[0])
    if (not isinstance(decisions, list) or len(decisions) != 2
            or any(not isinstance(row, dict) or not isinstance(row.get('id'), int)
                   or row['id'] <= 0 or not str(row.get('login')).startswith('fixture_role_pending_')
                   for row in decisions)
            or decisions[0]['id'] == decisions[1]['id']
            or decisions[0]['login'] == decisions[1]['login']):
        raise ValueError('independent approval samples required')
    return command(['node', 'scripts/verify/business_closure_browser.mjs'],
                   dict(env, FE_DECISIONS=rows[0]), check=False).returncode


def purchase_draft(env, *, snapshot=False):
    if (env.get('SC_DISPOSABLE_PURPOSE') != 'purchase'
            or env.get('SC_ACCEPTANCE_RUNTIME_PROFILE') != 'disposable'
            or env.get('DB_NAME') != 'sc_frontend_acceptance'):
        raise ValueError('purchase requires disposable acceptance')
    for target in ('backend.acceptance.up', 'acceptance.frontend.fixture',
                   'frontend.acceptance.up', 'frontend.acceptance.health'):
        fixture = target == 'acceptance.frontend.fixture'
        output = command(['make', '--no-print-directory', target],
                         dict(env, SC_DISPOSABLE_PURCHASE='1',
                              SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT='1' if snapshot else '0') if fixture else env, capture=fixture, check=not fixture)
        if fixture and output.returncode:
            for line in (output.stderr or '').splitlines():
                if re.match(r'^(?:[a-zA-Z.]*Error|[a-zA-Z.]*Exception|  File )', line):
                    print(line[:240])
            raise ValueError('purchase fixture failed')
        if fixture:
            rows = [line.split('=', 1)[1] for line in output.stdout.splitlines()
                    if line.startswith('FE_PURCHASE_DRAFT=')]
            if len(rows) != 1:
                raise ValueError('expected one owned draft')
            env = dict(env, FE_PURCHASE_DRAFT=rows[0])
            if env.get('SC_FE_STD_02') == '1':
                facts = [line.split('=', 1)[1] for line in output.stdout.splitlines()
                         if line.startswith('FE_BUSINESS=')]
                if len(facts) != 1:
                    raise ValueError('expected isolated business fixture')
                env['FE_BUSINESS'] = facts[0]
    if env.get('SC_FE_STD_02') == '1':
        status = command(['node', 'scripts/verify/business_closure_browser.mjs'], env, check=False).returncode
        if env.get('FE_JOINT_ONLY') == '1':
            return status
        review = 0 if env.get('FE_DISPLAY_ONLY') == '1' else business_decisions(env)
        seeded = command(['node', 'scripts/verify/purchase_draft_browser.mjs'], env, check=False).returncode
        return status or review or seeded
    return command(['node', 'scripts/verify/purchase_draft_browser.mjs'], env, check=False).returncode


@contextmanager
def queue_state(common):
    """Serialize small metadata changes only. The existing writer lock remains authoritative."""
    folder = common / 'frontend-release-disposable.queue'
    folder.mkdir(mode=0o700, exist_ok=True)
    with (folder / 'guard').open('a') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        rows = []
        for path in sorted(folder.glob('*.ticket')):
            with path.open() as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    rows.append(json.load(stream))
                else:
                    # A dead process lost its private lock. Never touch its runtime.
                    path.unlink()
        yield folder, rows


def retained_environments(common):
    """A failed run can leave a project reserved after the kernel lock is free."""
    if not (common / 'HEAD').is_file():
        return []
    listing = command(['git', '--git-dir=' + str(common), 'worktree', 'list', '--porcelain', '-z'],
                      isolated_environment(), capture=True).stdout
    reservations = []
    for entry in listing.split('\0'):
        if not entry.startswith('worktree '):
            continue
        root = Path(entry.removeprefix('worktree '))
        owner = root / '.runtime/frontend-release-disposable/owner.json'
        if not owner.is_file() or owner.is_symlink():
            continue
        try:
            data = json.loads(owner.read_text())
            if data['root'] == str(root):
                reservations.append(dict(root=str(root), project=data['profile']['COMPOSE_PROJECT_NAME'],
                                         purpose=data.get('purpose', 'release'), head=data.get('head')))
        except (OSError, ValueError, TypeError, KeyError):
            # Metadata is advisory. The writer must still prove ownership or absence.
            continue
    return reservations


def first_eligible(rows, reserved):
    for row in rows:
        # Only the retaining checkout may retry its own project. Earlier
        # unrelated waiters keep their position while the owner recovers it.
        if all(item['project'] != row['project'] or
               (item['root'], item['purpose']) == (row['root'], row['purpose']) for item in reserved):
            return row['ticket']
    return None


def queue_snapshot(common, rows, reserved=None):
    now = time.monotonic()
    result = dict(holder=None, waiting=[])
    for row in rows:
        info = dict(row, elapsed_seconds=int(now - row['started']))
        if row.get('acquired') is not None:
            info['running_seconds'] = int(now - row['acquired'])
            result['holder'] = info
        else:
            result['waiting'].append(dict(info, position=len(result['waiting']) + 1))
    # An older checkout can hold the original lock without a ticket.
    if not result['holder']:
        lock = common / 'frontend-release-disposable.lock'
        if lock.exists():
            with lock.open() as stream:
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    result['holder'] = dict(purpose='legacy')
                    legacy_holder(lock, result['holder'])
    if not result['holder']:
        result['retained'] = retained_environments(common) if reserved is None else reserved
    return result


def legacy_holder(lock, holder):
    """Best-effort Linux diagnostics. Never signal a PID or expose arbitrary argv."""
    try:
        stat = lock.stat()
        key = f'{os.major(stat.st_dev):02x}:{os.minor(stat.st_dev):02x}:{stat.st_ino}'
        for line in Path('/proc/locks').read_text().splitlines():
            parts = line.split()
            if parts[1] != 'FLOCK' or parts[5] != key:
                continue
            process = Path('/proc') / parts[4]
            args = (process / 'cmdline').read_bytes().split(b'\0')
            purpose = next((arg.decode() for arg in args if arg in
                            (b'--purchase-draft', b'--approval', b'--probe')), 'legacy')
            ticks = int((process / 'stat').read_text().rsplit(')', 1)[1].split()[19])
            holder.update(pid=int(parts[4]), purpose=purpose, root=os.readlink(process / 'cwd'),
                          process_seconds=int(time.clock_gettime(time.CLOCK_BOOTTIME)
                                              - ticks / os.sysconf('SC_CLK_TCK')))
            return
    except (OSError, IndexError, ValueError, AttributeError):
        pass


def inspect_queue(common, cancel=None):
    with queue_state(common) as (folder, rows):
        if cancel is not None:
            match = next((r for r in rows if r['ticket'] == cancel and r['root'] == str(ROOT)), None)
            if not match or 'acquired' in match:
                raise ValueError('only a waiting ticket in this checkout can be cancelled')
            (folder / (cancel + '.ticket')).unlink()
            rows.remove(match)
        return queue_snapshot(common, rows)


@contextmanager
def disposable_lease(common, purpose, head, project=None):
    timeout = int(os.environ.get('SC_DISPOSABLE_WAIT_SECONDS', '1800'))
    if timeout < 0:
        raise ValueError('SC_DISPOSABLE_WAIT_SECONDS must be nonnegative')
    start = time.monotonic()
    with queue_state(common) as (folder, _):
        token = f'{time.monotonic_ns():020d}-{secrets.token_hex(6)}'
        row = dict(ticket=token, root=str(ROOT), purpose=purpose, pid=os.getpid(), head=head, started=start, project=project)
        path = folder / (token + '.ticket')
        ticket = path.open('x+')
        fcntl.flock(ticket, fcntl.LOCK_EX)
        json.dump(row, ticket)
        ticket.flush()
    try:
        with (common / 'frontend-release-disposable.lock').open('a') as writer:
            report = start
            first = True
            while True:
                with queue_state(common) as (_, rows):
                    if not path.exists():
                        raise ValueError('browser wait cancelled')
                    now = time.monotonic()
                    if not first and now >= start + timeout:
                        raise ValueError('browser lease timed out')
                    active = any('acquired' in item for item in rows)
                    reserved = [] if active else retained_environments(common)
                    if not active and first_eligible(rows, reserved) == token:
                        try:
                            fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            pass
                        else:
                            ticket.seek(0)
                            json.dump(dict(row, acquired=now), ticket)
                            ticket.truncate()
                            ticket.flush()
                            break
                    if now >= report:
                        print('[browser.queue]', json.dumps(queue_snapshot(common, rows, reserved)), flush=True)
                        report = now + 30
                    if timeout == 0:
                        raise ValueError('browser lease timed out')
                first = False
                time.sleep(min(1, max(0, start + timeout - time.monotonic())))
            yield
    finally:
        with queue_state(common):
            path.unlink(missing_ok=True)
            ticket.close()


def approval_workspace(env):
    """Run only the joint approval journey, on the registered throwaway release profile."""
    if (env.get('SC_ACCEPTANCE_RUNTIME_PROFILE') != 'disposable'
            or env.get('SC_DISPOSABLE_PURPOSE') != 'purchase'
            or env.get('COMPOSE_PROJECT_NAME') != 'sc-fe-local-purchase'
            or env.get('DB_NAME') != 'sc_frontend_acceptance'):
        raise ValueError('approval journey requires disposable release resources')
    command(['make', '--no-print-directory', 'backend.acceptance.up'], env)
    command(['make', '--no-print-directory', 'frontend.acceptance.up'], env)
    command(['make', '--no-print-directory', 'frontend.acceptance.health'], env)
    return command(['node', 'scripts/verify/approval_workspace_browser.mjs'], env, check=False).returncode


def main(probe=False, purchase=False, cleanup_only=False, approval=False):
    if approval and (probe or purchase or cleanup_only):
        raise ValueError('approval journey requires an independent disposable run')
    if cleanup_only and not purchase:
        raise ValueError('only purchase supports cleanup verification')
    if probe and purchase:
        raise ValueError('purchase is independent of release probes')
    purpose = 'approval' if approval else 'purchase' if purchase else 'release'
    receipt_path = STATE / ('purchase.json' if purchase else 'receipt.json')
    if approval:
        receipt_path = STATE / 'approval.json'
    env = isolated_environment(probe)
    if command(['git', 'status', '--porcelain'], env, capture=True).stdout.strip():
        raise ValueError('freeze a clean candidate before the disposable full release')
    head = command(['git', 'rev-parse', 'HEAD'], env, capture=True).stdout.strip()
    # FE-STD-02 and approvals share the existing disposable carrier and lease.
    purchase = purchase or approval
    profile = resolve('disposable', purchase=True) if purchase else resolve('disposable')
    if purchase:
        env['SC_DISPOSABLE_PURPOSE'] = 'purchase'
        scope = os.environ.get('SC_FE_STD_02', '')
        if scope not in ('', '1', 'display', 'joint', 'controls', 'ledger'):
            raise ValueError('unknown FE-STD-02 scope')
        if scope:
            env['SC_FE_STD_02'] = '1'
            if scope == 'ledger':
                env['FE_LEDGER_ONLY'] = '1'
            if scope in ('joint', 'controls', 'ledger'):
                env['FE_JOINT_ONLY'] = '1'
                if scope == 'controls':
                    env['FE_CONTROLS_ONLY'] = '1'
            if scope == 'display':
                env['FE_DISPLAY_ONLY'] = '1'
    common = Path(command(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                          env, capture=True).stdout.strip())
    with disposable_lease(common, purpose, head, profile.get('COMPOSE_PROJECT_NAME')):
        if (command(['git', 'status', '--porcelain'], env, capture=True).stdout.strip()
                or command(['git', 'rev-parse', 'HEAD'], env, capture=True).stdout.strip() != head):
            raise ValueError('candidate changed while waiting for browser lease')
        if profile != (resolve('disposable', purchase=True) if purchase else resolve('disposable')):
            raise ValueError('runtime profile changed while waiting for browser lease')
        owner_path = STATE / 'owner.json'
        owner = json.loads(owner_path.read_text()) if owner_path.exists() else None
        if owner is not None and (owner.get('root') != str(ROOT) or owner.get('profile') != profile):
            raise ValueError('retained environment belongs to another checkout or profile')
        if owner and owner.get('purpose', 'release') != purpose:
            raise ValueError('retained environment belongs to another purpose')
        if cleanup_only and not owner:
            raise ValueError("no retained purchase")
        if owner is None:
            require_absent(profile, env)
        # Docker creates a missing bind source as root. Prepare host evidence
        # before provisioning so the local audit can write its reports.
        artifacts = ROOT / 'artifacts'
        if artifacts.is_symlink():
            raise ValueError('artifact output must not be a symlink')
        artifacts.mkdir(exist_ok=True)
        if not os.access(artifacts, os.W_OK):
            raise ValueError('artifact output is not writable by the local runner')
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        credential_path = Path(profile['SC_ACCEPTANCE_BASE_ENV_FILE'])
        if owner is None:
            credentials = write_credentials(credential_path, head)
            owner = dict(root=str(ROOT), profile=profile, purpose=purpose, provisioned=False)
        else:
            if credential_path.is_symlink() or credential_path.stat().st_uid != os.getuid() or credential_path.stat().st_mode & 0o777 != 0o600:
                raise ValueError('retained credentials have unsafe owner or mode')
            content = credential_path.read_text()
            if hashlib.sha256(content.encode()).hexdigest() != owner.get('credential_sha256'):
                raise ValueError('retained credential authority changed')
            if cleanup_only:
                receipt = json.loads(receipt_path.read_text())
                targets = ('frontend.acceptance.down', 'backend.acceptance.down', 'acceptance.runtime.carrier.discard')
                if (receipt.get('head') != owner['head'] or receipt.get('project') != profile['COMPOSE_PROJECT_NAME']
                        or receipt.get('database') != profile['DB_NAME'] or receipt.get('purchase_status') != 0
                        or receipt.get('source_unchanged') is not True
                        or receipt.get('cleanup') != [dict(target=t, status=0) for t in targets]
                        or not wait_purchase_absent(profile, env)):
                    raise ValueError('purchase teardown is not verified')
                credential_path.unlink()
                owner_path.unlink()
                proof = dict(verified_head=owner['head'], verifier=head, resources_absent=True,
                             receipt_sha256=hashlib.sha256(receipt_path.read_bytes()).hexdigest())
                (STATE / 'purchase-cleanup.json').write_text(json.dumps(proof) + '\n')
                print('[purchase.cleanup] verified absence', proof)
                return 0
            credentials = {}
            for line in content.splitlines():
                if not re.fullmatch(r'[A-Z_]+=[a-zA-Z0-9_]+', line):
                    raise ValueError('retained credentials contain unexpected syntax')
                key, value = line.split('=', 1)
                credentials[key] = value
            credentials['SC_SOURCE_REVISION'] = head
            credential_path.write_text(''.join(f'{key}={value}\n' for key, value in credentials.items()))
        owner['credential_sha256'] = hashlib.sha256(credential_path.read_bytes()).hexdigest()
        installed = owner.get('installed_head', owner.get('head'))
        if purchase and installed and owner.get('provisioned'):
            check_purchase_installation(installed, head, env)
            owner['installed_head'] = installed
            # Only the database installation is reused. Both servers use the current candidate.
        owner['head'] = head
        owner_path.write_text(json.dumps(owner, indent=2) + '\n')
        env.update(profile)
        env.update(credentials)
        env.update(CONFIRM_FRONTEND_RELEASE_AUDIT='RUN_FROZEN_FRONTEND_RELEASE_AUDIT',
                   CONFIRM_ACCEPTANCE_CARRIER_PROVISION='PROVISION_MANAGED_ACCEPTANCE_CARRIER',
                   CONFIRM_ACCEPTANCE_CARRIER_DISCARD='DISCARD_MANAGED_ACCEPTANCE_CARRIER',
                   SC_ACCEPTANCE_PROFILE='local',
                   SC_RELEASE_STAGE_RUNNER='python3 scripts/dev/frontend_release_disposable.py --stage',
                   FRONTEND_URL=f"http://127.0.0.1:{profile['FRONTEND_ACCEPTANCE_PORT']}",
                   ODOO_URL=f"http://127.0.0.1:{profile['BACKEND_ACCEPTANCE_PORT']}",
                   SC_ACCEPTANCE_INTENT_URL=f"http://127.0.0.1:{profile['BACKEND_ACCEPTANCE_PORT']}/api/v1/intent",
                   ENV_FILE=str(credential_path))
        result = 1
        cleanup = []
        try:
            if purchase:
                from local_test_runner import test_network
                project = profile['COMPOSE_PROJECT_NAME']
                if project != 'sc-fe-local-purchase':
                    raise ValueError('purchase carrier identity mismatch')
                bridge = test_network(project, env)
                if owner.get('bridge') and bridge != owner['bridge']:
                    raise ValueError('purchase bridge missing or changed')
                if not owner.get('bridge') and bridge:
                    raise ValueError('purchase bridge already exists')
                # The backend verifies the fingerprint of this candidate's dist-release.
                if installed and Path(env['FRONTEND_ACCEPTANCE_PIDFILE']).exists():
                    command(['make', '--no-print-directory', 'frontend.acceptance.down'], env)
                command(['make', '--no-print-directory', 'frontend.acceptance.release.build'], env)
                if not owner.get('bridge'):
                    owner['bridge'] = test_network(project, env, create=True)
                    owner_path.write_text(json.dumps(owner, indent=2) + '\n')
            if not owner.get('provisioned'):
                command(['make', '--no-print-directory', 'acceptance.runtime.carrier.provision'], env)
                owner['provisioned'] = True
                owner_path.write_text(json.dumps(owner, indent=2) + '\n')
            command(['make', '--no-print-directory', 'acceptance.runtime.preflight'], env)
            if approval:
                result = approval_workspace(dict(
                    env, SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT='1' if owner.get('installed_head') else '0'))
            elif purchase:
                result = purchase_draft(env, snapshot=bool(owner.get('installed_head')))
            else:
                target = 'verify.frontend.delivery_hardening.release.browser' if probe else 'verify.frontend.release.local'
                result = command(['make', '--no-print-directory', target],
                                 env, check=False).returncode
                if result == 0 and not probe:
                    result = command(['make', '--no-print-directory', 'acceptance.frontend.fixture_orm'],
                                     env, check=False).returncode
        finally:
            unchanged = command(['git', 'rev-parse', 'HEAD'], env, capture=True).stdout.strip() == head
            unchanged &= not command(['git', 'status', '--porcelain'], env, capture=True).stdout.strip()
            if not unchanged:
                result = 1
            targets = ('frontend.acceptance.down', 'backend.acceptance.down',
                       'acceptance.runtime.carrier.discard') if result == 0 and not probe else ()
            for target in targets:
                if purchase and target == 'acceptance.runtime.carrier.discard':
                    if any(item['status'] for item in cleanup):
                        break
                    try:
                        discard_purchase_backups(env)
                    except (ValueError, OSError, subprocess.CalledProcessError):
                        cleanup.append(dict(target='purchase.backups', status=1))
                        break
                status = command(['make', '--no-print-directory', target], env, check=False).returncode
                cleanup.append(dict(target=target, status=status))
            absent = False
            if result == 0 and not probe:
                try:
                    if purchase:
                        absent = wait_purchase_absent(profile, env)
                    else:
                        require_absent(profile, env)
                        absent = True
                except (ValueError, OSError):
                    pass
            receipt = dict(head=head, project=profile['COMPOSE_PROJECT_NAME'],
                           database=profile['DB_NAME'], release_status=result, probe_only=probe,
                           cleanup=cleanup, resources_absent=absent, source_unchanged=unchanged)
            if approval:
                receipt['approval_status'] = receipt.pop('release_status')
            elif purchase:
                receipt['purchase_status'] = receipt.pop('release_status')
                receipt['purchase_scope'] = {'1': 'FE-STD-02', 'display': 'display-and-purchase', 'joint': 'FE-STD-02-joint', 'controls': 'FE-STD-02-controls', 'ledger': 'FE-03B'}.get(scope, 'seeded')
            receipt_path.write_text(json.dumps(receipt, indent=2) + '\n')
            if absent:
                credential_path.unlink()
                owner_path.unlink()
            elif result != 0 or probe:
                print('[release.disposable] RETAINED environment and credentials for retry', flush=True)
            if not unchanged or (result == 0 and not probe and (not absent or any(item['status'] for item in cleanup))):
                result = 1
            print('[release.disposable] receipt=' + str(receipt_path), flush=True)
        return result


if __name__ == '__main__':
    try:
        if sys.argv[1:] in (['--status'], ['--cancel']):
            common_dir = Path(command(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                      isolated_environment(), capture=True).stdout.strip())
            cancel = os.environ.get('SC_DISPOSABLE_TICKET', '') if sys.argv[1] == '--cancel' else None
            print(json.dumps(inspect_queue(common_dir, cancel), indent=2))
            raise SystemExit(0)
        if len(sys.argv) > 2 and sys.argv[1] == '--stage':
            raise SystemExit(offline_stage(sys.argv[2], sys.argv[3:]))
        if sys.argv[1:] not in ([], ["--approval"], ["--probe"], ["--purchase-draft"], ["--purchase-cleanup"]):
            raise ValueError("unknown disposable mode")
        raise SystemExit(main(approval=sys.argv[1:] == ["--approval"], probe=sys.argv[1:] == ["--probe"], purchase=sys.argv[1:] in (["--purchase-draft"], ["--purchase-cleanup"]),
                              cleanup_only=sys.argv[1:] == ["--purchase-cleanup"]))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        # Never print subprocess argv/environment: it can contain credentials.
        print('[release.disposable] FAIL ' + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__))
        raise SystemExit(2)
