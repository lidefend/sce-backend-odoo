"""Stable inputs that can change an Odoo test verdict."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import ast
import os
from pathlib import Path
import re
import subprocess

from scripts.dev import product_test_template_archive as template_archive


INCLUDE_PATHS = {
    "config/requirements-test.txt",
    "VERSION", "docker-compose.yml", "docker-compose.test-isolation.yml",
    "scripts/dev/local_test_runner.py", "scripts/dev/local_test_inputs.py",
    "scripts/dev/product_test_template_archive.py", "scripts/ci/orm_result_guard.sh",
    "scripts/test/odoo_ordered_tests.py",
    "scripts/test/product_fact_scope_transport.py",
    "scripts/test/payment_approval_upgrade_rehearsal.py",
    "scripts/test/approval_default_ownership_upgrade_rehearsal.py",
    "scripts/test/business_foundation_ownership_upgrade_rehearsal.py",
}


MODULE_FILE_INPUTS = {
    "smart_construction_core": {
        "docs/product/frontend_business_entry_acceptance_v1.csv",
    },
}

# Resolve the mounted OCA add-ons at the same depth as Odoo's --addons-path.
ADDON_ROOTS = ("addons", "demo_addons", "addons_external/oca_server_ux", "addons_external")
ADDON_PATH = re.compile(
    r"(?:" + "|".join(map(re.escape, ADDON_ROOTS)) + r")/([a-z][a-z0-9_]*)/(.*)"
)


def template_installation_source_names(paths):
    """Keep installed-database sources, excluding every add-on test package."""
    installation_paths = {
        name
        for name in paths
        if name.startswith(
            template_archive.DATABASE_INSTALLATION_PREFIXES
        )
    }
    result = set()
    for name in installation_paths:
        if name.startswith(
            template_archive.DATABASE_INSTALLATION_EXCLUDED_PREFIXES
        ):
            continue
        match = ADDON_PATH.fullmatch(name)
        if match is not None:
            if match.group(2).startswith("tests/"):
                continue
        elif name.startswith("customer_addons/"):
            parts = name.split("/", 2)
            if (
                len(parts) == 3
                and re.fullmatch(r"[a-z][a-z0-9_]*", parts[1])
                and parts[2].startswith("tests/")
            ):
                continue
        result.add(name)
    return result


def module_dependencies(root: Path, module: str) -> set[str]:
    seen: set[str] = set()
    pending = [module]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        if not re.fullmatch(r"[a-z][a-z0-9_]*", current):
            raise ValueError("invalid module identity")
        seen.add(current)
        manifest = next(
            (
                root / folder / current / "__manifest__.py"
                for folder in ADDON_ROOTS
                if (root / folder / current / "__manifest__.py").is_file()
            ),
            None,
        )
        if manifest is None:
            continue
        try:
            payload = ast.literal_eval(manifest.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError) as exc:
            raise ValueError("invalid module manifest: " + current) from exc
        if not isinstance(payload, dict):
            raise ValueError("module manifest must be an object: " + current)
        depends = payload.get("depends", [])
        if not isinstance(depends, (list, tuple)) or any(
            not isinstance(dep, str) for dep in depends
        ):
            raise ValueError("invalid module dependencies")
        pending.extend(depends)
    return seen


def imported_test_packages(root, module, paths):
    """Include imported fixture packages transitively, including their package initializers."""
    sources = {}
    for name in paths:
        match = ADDON_PATH.fullmatch(name)
        if match and match[2].startswith("tests/") and name.endswith(".py"):
            sources.setdefault(match[1], []).append(root / name)
    pending = [module]
    seen = set()
    while pending:
        owner = pending.pop()
        if owner in seen:
            continue
        seen.add(owner)
        for path in sources.get(owner, ()):
            if not path.is_file():
                continue
            source = path.read_bytes()
            if b"addons." not in source or b"tests" not in source:
                continue
            for node in ast.walk(ast.parse(source, filename=str(path))):
                if isinstance(node, ast.ImportFrom):
                    names = [(node.module or "") + "." + alias.name for alias in node.names]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                else:
                    continue
                for name in names:
                    match = re.match(r"(?:odoo\.)?addons\.([a-z][a-z0-9_]*)\.tests(?:\.|$)", name)
                    if match:
                        pending.append(match[1])
    return seen


def fingerprint(root: Path, module: str) -> str:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    digest = hashlib.sha256()
    paths = sorted(set(result.stdout.split(b"\0")) - {b""})
    packages = imported_test_packages(root, module, map(os.fsdecode, paths))
    modules = set()
    for owner in packages:
        modules.update(module_dependencies(root, owner))
    for raw in paths:
        name = os.fsdecode(raw)
        match = ADDON_PATH.fullmatch(name)
        include = name in INCLUDE_PATHS or name in MODULE_FILE_INPUTS.get(module, set())
        if match:
            owner, relative = match.groups()
            include = owner in packages or (owner in modules and not relative.startswith("tests/"))
        if not include:
            continue
        digest.update(owner.encode() + b"\0" if match else b"\0")
        path = root / name
        digest.update(raw + b"\0")
        if path.is_symlink():
            digest.update(b"link:" + os.readlink(path).encode())
        elif path.is_file():
            digest.update(
                str(path.stat().st_mode & 0o777).encode()
                + path.read_bytes()
            )
        else:
            digest.update(b"missing")
    return digest.hexdigest()


# Only these repository inputs are mounted in the disposable Odoo carriers.
# Never copy ignored state (.env, artifacts, caches or stale Python bytecode).
MOUNTS = {
    "addons": "/mnt/source-addons",
    "demo_addons": "/mnt/demo-addons",
    "addons_external": "/mnt/addons_external",
    "scripts": "/mnt/scripts",
    "config": "/mnt/config",
    "docs": "/mnt/docs",
    "VERSION": "/opt/sce-product/VERSION",
}


def frozen_path(name):
    return (
        name.partition("/")[0] in MOUNTS
        or name in template_archive.INSTALL_FILES
    )


def freeze_inputs(root, snapshot, names, image_id):
    """Materialize the exact bytes consumed by both carriers, not live bind mounts."""
    import shutil

    for folder in MOUNTS:
        if folder != "VERSION":
            (snapshot / folder).mkdir()
    for name in names:
        if not frozen_path(name):
            continue
        source = root / name
        if source.is_symlink() or not source.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"unsafe test source: {name}")
        if not source.exists():  # tracked deletion
            continue
        if not source.is_file() or name.endswith((".pyc", ".pyo")):
            raise ValueError(f"unsupported test input: {name}")
        dest = snapshot / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, dest)
    # Compose run -v replaces an existing source but can inherit its rw mode.
    # Override the entire mount definition, including its read_only attribute.
    mounts = [
        {"type": "bind", "source": str(snapshot / name), "target": target, "read_only": True}
        for name, target in MOUNTS.items() if (snapshot / name).exists()
    ]
    override = snapshot / "frozen-compose.json"
    override.write_text(json.dumps({"services": {"odoo": {"image": image_id, "volumes": mounts}}}))
    return override


def runtime_candidates(root):
    """Only existing regular helper files are candidates for local read evidence."""
    return {
        path.relative_to(root).as_posix()
        for folder in ("core", "handlers", "services")
        for path in (root / "addons").glob(f"*/{folder}/**/*.py")
        if path.name not in ("__init__.py", "__manifest__.py", "hooks.py")
        and not set(path.parts[len(root.parts):]).intersection({"tests", "migrations", "models", "wizard"})
        and path.is_file() and not path.is_symlink()
    }


def product_template_installation_identity(
    root: Path,
    paths,
    hidden_tests=(),
    *,
    unread=(),
):
    """Return the unchanged installation digest and its attributable manifest."""
    paths = {name for name in paths if name}
    prefixes = tuple(directory + '/' for directory in hidden_tests)
    visible = {name for name in paths if not name.startswith(prefixes)}
    installation_visible = template_installation_source_names(visible)
    # Never trust the sidecar by itself. The database comment commits to the
    # exact exclusion set, names and modes as well as every other input byte.
    excluded = set(unread)
    if excluded and not excluded <= (
        installation_visible & runtime_candidates(root)
    ):
        raise ValueError("invalid deferred input set")
    included = sorted(installation_visible - excluded)
    entries = template_archive.installation_source_entries(root, included)
    sources = template_archive.installation_source_entries_digest(entries)
    # Hidden test directories affect only how the disposable install carrier is
    # mounted. They are provenance, not installed-database inputs, and must not
    # invalidate an otherwise compatible template.
    identity = [sources, []]
    if excluded:
        identity.append([
            (name, (root / name).stat().st_mode)
            for name in sorted(excluded)
        ])
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    rendered = []
    for name, entry in entries.items():
        if entry is None:
            rendered.append({'path': name, 'state': 'missing'})
        elif entry[0] == 'link':
            rendered.append({
                'path': name,
                'state': 'symlink',
                'target': entry[1],
                'mode': entry[2],
                'target_sha256': entry[3],
            })
        else:
            rendered.append({
                'path': name,
                'state': 'file',
                'mode': entry[0],
                'content_sha256': entry[1],
            })

    excluded_inputs = [
        {
            'path': name,
            'reason': 'installation_test_package_masked',
        }
        for name in sorted(paths)
        if name.startswith(prefixes)
    ]
    excluded_inputs.extend(
        {
            'path': name,
            'reason': 'not_database_installation_input',
        }
        for name in sorted(visible - installation_visible)
    )
    excluded_inputs.extend(
        {
            'path': name,
            'reason': 'observed_unread_during_install',
            'mode': (root / name).stat().st_mode,
        }
        for name in sorted(excluded)
    )
    manifest = {
        'schema': 'local-test-template-source-manifest/v1',
        'digest': digest,
        'source_digest': sources,
        'inputs': rendered,
        'excluded_inputs': sorted(
            excluded_inputs,
            key=lambda row: (row['path'], row['reason']),
        ),
        'hidden_test_directories': list(hidden_tests),
    }
    return digest, manifest


def _canonical_digest(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            separators=(',', ':'),
        ).encode('utf-8')
    ).hexdigest()


def template_dependency_observation_digest(dependency_closure):
    """Bind non-authoritative dependency diagnostics without changing key inputs."""
    return _canonical_digest({
        'schema': 'local-test-template-observation/v1',
        'dependency_closure': sorted(dependency_closure),
    })


def template_profile_observation(values):
    """Persist profile behavior while redacting credential-bearing values."""
    sensitive = {
        key
        for key in values
        if any(
            marker in key
            for marker in ('PASSWORD', 'PASSWD', 'SECRET', 'TOKEN')
        )
    }
    return {
        'configuration': {
            key: '[redacted]' if key in sensitive else value
            for key, value in sorted(values.items())
        },
        'redacted_fields': sorted(sensitive),
    }


def template_identity_document(
    *,
    template_key,
    key_inputs,
    schema,
    installation_sources,
    runtime_image,
    postgresql_image,
    profile_sha256,
    profile_values,
    template_module,
    dependency_closure,
    source_manifest,
    portable_template=None,
):
    dependency_closure = sorted(dependency_closure)
    return {
        'schema': 'local-test-template-identity/v1',
        'template_key': template_key,
        'key_inputs': key_inputs,
        'components': {
            'schema': schema,
            'installation_sources': installation_sources,
            'runtime_image': runtime_image,
            'postgresql_image': postgresql_image,
            'profile_sha256': profile_sha256,
            'template_module': template_module,
            'portable_template': portable_template,
        },
        'profile': template_profile_observation(profile_values),
        'dependency_closure': dependency_closure,
        'observation_digest': template_dependency_observation_digest(
            dependency_closure
        ),
        'source_manifest': source_manifest,
    }


def _path_owner_module(path):
    match = re.fullmatch(
        r'(?:addons|demo_addons|addons_external(?:/oca_server_ux)?)/'
        r'([a-z][a-z0-9_]*)/.*',
        str(path),
    )
    return match.group(1) if match else None


def _input_observation(path, digest, category, dependency_closure):
    owner = _path_owner_module(path)
    return {
        'path': path,
        'digest': digest,
        'category': category,
        'module': owner,
        'in_template_dependency_closure': (
            owner in dependency_closure if owner else None
        ),
    }


def _source_manifest_entries(document):
    manifest = (document or {}).get('source_manifest') or {}
    inputs = manifest.get('inputs')
    if not isinstance(inputs, list):
        return {}
    rows = {}
    for entry in inputs:
        if (
            isinstance(entry, dict)
            and isinstance(entry.get('path'), str)
            and entry['path'] not in rows
        ):
            rows[entry['path']] = entry
    return rows


def _source_manifest_exclusions(document):
    manifest = (document or {}).get('source_manifest') or {}
    rows = manifest.get('excluded_inputs')
    if not isinstance(rows, list):
        return {}
    result = {}
    for row in rows:
        if (
            isinstance(row, dict)
            and isinstance(row.get('path'), str)
            and row['path'] not in result
        ):
            result[row['path']] = row
    return result


def template_rebuild_report(
    *,
    previous_key,
    previous_identity,
    previous_marker_action=None,
    current_identity,
    template_decision,
):
    """Explain a key change from persisted component and source manifests."""
    current_key = current_identity['template_key']
    previous_available = (
        isinstance(previous_identity, dict)
        and previous_identity.get('template_key') == previous_key
    )
    report = {
        'schema': 'local-test-template-rebuild/v1',
        'template_decision': template_decision,
        'previous_key': previous_key,
        'current_key': current_key,
        'key_changed': previous_key != current_key,
        'previous_manifest_available': previous_available,
        'previous_marker_action': previous_marker_action,
        'changed_inputs': [],
        'removed_inputs': [],
        'added_inputs': [],
        'excluded_input_changes': [],
        'incomplete_reasons': [],
        'dependency_closure_changed': False,
        'installation_closure_changed': False,
    }
    if previous_key is None:
        report['incomplete_reasons'].append('previous_template_missing')
        return report
    if not previous_available:
        report['incomplete_reasons'].append(
            'previous_identity_manifest_unavailable'
        )
        return report

    closure = set(current_identity.get('dependency_closure') or ())
    previous_closure = set(
        previous_identity.get('dependency_closure') or ()
    )
    if closure != previous_closure:
        report['dependency_closure_changed'] = True
        report['installation_closure_changed'] = True
        for name in sorted(closure - previous_closure):
            report['added_inputs'].append(
                _input_observation(
                    'dependency:' + name,
                    _canonical_digest('present'),
                    'dependency',
                    closure,
                )
            )
        for name in sorted(previous_closure - closure):
            report['removed_inputs'].append(
                _input_observation(
                    'dependency:' + name,
                    _canonical_digest('present'),
                    'dependency',
                    closure,
                )
            )

    previous_sources = _source_manifest_entries(previous_identity)
    current_sources = _source_manifest_entries(current_identity)
    for path in sorted(previous_sources.keys() & current_sources.keys()):
        previous_source = previous_sources[path]
        current_source = current_sources[path]
        if previous_source == current_source:
            continue
        category = (
            'dependency_manifest'
            if path.endswith('/__manifest__.py')
            else 'installation_source'
        )
        owner = _path_owner_module(path)
        if owner is None or owner in closure or owner in previous_closure:
            report['installation_closure_changed'] = True
        if (
            previous_source.get('state') != 'missing'
            and current_source.get('state') == 'missing'
        ):
            report['removed_inputs'].append(_input_observation(
                path,
                _canonical_digest(previous_source),
                category,
                closure,
            ))
            report['removed_inputs'][-1].update({
                'digest': None,
                'previous_digest': _canonical_digest(previous_source),
                'current_digest': None,
            })
            continue
        if (
            previous_source.get('state') == 'missing'
            and current_source.get('state') != 'missing'
        ):
            report['added_inputs'].append(_input_observation(
                path,
                _canonical_digest(current_source),
                category,
                closure,
            ))
            report['added_inputs'][-1].update({
                'digest': _canonical_digest(current_source),
                'previous_digest': None,
                'current_digest': _canonical_digest(current_source),
            })
            continue
        report['changed_inputs'].append(_input_observation(
            path,
            _canonical_digest(current_source),
            category,
            closure,
        ))
        report['changed_inputs'][-1].update({
            'previous_digest': _canonical_digest(previous_source),
            'current_digest': _canonical_digest(current_source),
        })
    for path in sorted(current_sources.keys() - previous_sources.keys()):
        owner = _path_owner_module(path)
        if owner is None or owner in closure:
            report['installation_closure_changed'] = True
        report['added_inputs'].append(_input_observation(
            path,
            _canonical_digest(current_sources[path]),
            'installation_source',
            closure,
        ))
    for path in sorted(previous_sources.keys() - current_sources.keys()):
        owner = _path_owner_module(path)
        if owner is None or owner in closure or owner in previous_closure:
            report['installation_closure_changed'] = True
        report['removed_inputs'].append(_input_observation(
            path,
            _canonical_digest(previous_sources[path]),
            'installation_source',
            closure,
        ))

    previous_excluded = _source_manifest_exclusions(previous_identity)
    current_excluded = _source_manifest_exclusions(current_identity)
    for path in sorted(previous_excluded.keys() | current_excluded.keys()):
        previous_row = previous_excluded.get(path)
        current_row = current_excluded.get(path)
        if previous_row == current_row:
            continue
        report['excluded_input_changes'].append({
            'path': path,
            'previous': previous_row,
            'current': current_row,
        })
        if (
            (previous_row or {}).get('reason')
            == 'observed_unread_during_install'
            or (current_row or {}).get('reason')
            == 'observed_unread_during_install'
        ):
            owner = _path_owner_module(path)
            if owner is None or (
                owner in closure or owner in previous_closure
            ):
                report['installation_closure_changed'] = True
            row = {
                'path': path,
                'category': 'excluded_input',
                'previous_digest': (
                    None
                    if previous_row is None
                    else _canonical_digest(previous_row)
                ),
                'current_digest': (
                    None
                    if current_row is None
                    else _canonical_digest(current_row)
                ),
            }
            if previous_row is None:
                report['added_inputs'].append(row)
            elif current_row is None:
                report['removed_inputs'].append(row)
            else:
                report['changed_inputs'].append(row)

    component_categories = {
        'schema': 'schema',
        'installation_sources': 'installation_sources',
        'runtime_image': 'runtime_image',
        'postgresql_image': 'postgresql_image',
        'profile_sha256': 'profile',
        'template_module': 'template_module',
        'portable_template': 'portable_template',
    }
    previous_components = previous_identity.get('components') or {}
    current_components = current_identity.get('components') or {}
    for name, category in component_categories.items():
        previous_value = previous_components.get(name)
        current_value = current_components.get(name)
        if previous_value == current_value:
            continue
        report['changed_inputs'].append({
            'path': 'component:' + name,
            'category': category,
            'previous_digest': (
                None
                if previous_value is None
                else _canonical_digest(previous_value)
            ),
            'current_digest': (
                None
                if current_value is None
                else _canonical_digest(current_value)
            ),
        })
    previous_hidden = set(
        (
            (previous_identity.get('source_manifest') or {})
            .get('hidden_test_directories')
            or ()
        )
    )
    current_hidden = set(
        (
            (current_identity.get('source_manifest') or {})
            .get('hidden_test_directories')
            or ()
        )
    )
    if previous_hidden != current_hidden:
        report['changed_inputs'].append({
            'path': 'component:hidden_test_directories',
            'category': 'excluded_input',
            'previous_digest': _canonical_digest(sorted(previous_hidden)),
            'current_digest': _canonical_digest(sorted(current_hidden)),
        })
    if report['key_changed'] and not (
        report['changed_inputs']
        or report['removed_inputs']
        or report['added_inputs']
    ):
        report['incomplete_reasons'].append(
            'key_changed_without_observed_component_or_file_difference'
        )
    return report


@contextmanager
def observe_install(snapshot, template_module):
    """Observe actual file opens on a private, bytecode-free Linux bind mount.

    Missing support, incomplete watches, lost events or an unread manifest mean
    no exclusions. A portable CI archive never consumes this local evidence.
    """
    import ctypes
    import struct

    candidates = runtime_candidates(snapshot)
    probe = f"addons/{template_module}/__manifest__.py"
    unread = set()
    libc = ctypes.CDLL(None)
    if not hasattr(libc, "inotify_init1") or not (snapshot / probe).is_file():
        yield unread
        return
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        yield unread
        return
    try:
        watches = {}
        for name in candidates | {probe}:
            wd = libc.inotify_add_watch(fd, os.fsencode(snapshot / name), 0x20)  # IN_OPEN
            if wd < 0 or wd in watches:
                yield unread
                return
            watches[wd] = name
        yield unread
        opened = set()
        event = struct.Struct("iIII")
        while True:
            try:
                data = os.read(fd, 65536)
            except BlockingIOError:
                break
            if not data or len(data) % event.size:
                return
            for wd, mask, _, size in event.iter_unpack(data):
                if wd not in watches or size or mask != 0x20:  # includes IN_Q_OVERFLOW
                    return
                opened.add(watches[wd])
        if probe in opened:
            unread.update(candidates - opened)
    finally:
        os.close(fd)
