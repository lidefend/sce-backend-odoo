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

from scripts.dev.product_test_template_archive import INSTALL_FILES


INCLUDE_PATHS = {
    "config/requirements-test.txt",
    "VERSION", "docker-compose.yml", "docker-compose.test-isolation.yml",
    "scripts/dev/local_test_runner.py", "scripts/dev/local_test_inputs.py",
    "scripts/dev/product_test_template_archive.py", "scripts/ci/orm_result_guard.sh",
    "scripts/test/odoo_ordered_tests.py",
    "scripts/test/product_fact_scope_transport.py",
    "scripts/test/payment_approval_upgrade_rehearsal.py",
}


MODULE_FILE_INPUTS = {
    "smart_construction_core": {
        "docs/product/frontend_business_entry_acceptance_v1.csv",
    },
}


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
                for folder in ("addons", "demo_addons", "addons_external")
                if (root / folder / current / "__manifest__.py").is_file()
            ),
            None,
        )
        if manifest is None:
            continue
        payload = ast.literal_eval(manifest.read_text(encoding="utf-8"))
        depends = payload.get("depends", [])
        if not isinstance(depends, (list, tuple)) or any(
            not isinstance(dep, str) for dep in depends
        ):
            raise ValueError("invalid module dependencies")
        pending.extend(depends)
    return seen


def fingerprint(root: Path, module: str) -> str:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    digest = hashlib.sha256()
    modules = module_dependencies(root, module)
    for raw in sorted(set(result.stdout.split(b"\0")) - {b""}):
        name = raw.decode("utf-8", errors="surrogateescape")
        match = re.match(
            r"(addons|demo_addons|addons_external)/([a-z][a-z0-9_]*)/(.*)$",
            name,
        )
        include = name in INCLUDE_PATHS or name in MODULE_FILE_INPUTS.get(module, set())
        if match:
            folder, owner, relative = match.groups()
            if owner == module:
                include = True
            elif owner in modules and not relative.startswith("tests/"):
                include = True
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
    return name.partition("/")[0] in MOUNTS or name in INSTALL_FILES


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
