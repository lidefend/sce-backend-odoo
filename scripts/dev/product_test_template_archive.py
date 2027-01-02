"""Exact, optional transport of the synthetic product ORM installation template."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import time


ARCHIVE_NAME = "sce-product-fact-template"
ARCHIVE_VERSION = 2
INSTALL_IDENTITY_NAME = "sce-product-template-installation.json"
IDENTITY_RE = re.compile(r"[a-f0-9]{64}")
GIT_COMMIT_RE = re.compile(r"[a-f0-9]{40}")
LOCAL_STORE_DIRECTORY = "sce-product-template-assets-v1"


def archive_directory():
    temporary = os.environ.get("RUNNER_TEMP")
    if (
        not temporary
        or os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY") != "lidefend/sce-backend-odoo"
        or os.environ.get("SC_PRODUCT_TEMPLATE_ARCHIVE") != "1"
    ):
        return None
    root = Path(temporary).resolve()
    directory = root / ARCHIVE_NAME
    if directory.is_symlink() or not root.is_dir():
        return None
    return directory


def _digest_object(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def image_filesystem_fingerprint(stream):
    """Hash installed payloads and permissions, excluding build-only time metadata."""
    entries = {}
    volumes_and_build_logs = {"etc/hostname", "etc/hosts", "etc/resolv.conf", "var/cache/ldconfig/aux-cache"}
    bytecode = {}
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            path = member.name.removeprefix("./").lstrip("/")
            if path in volumes_and_build_logs or path.startswith("var/log/"):
                continue
            if path in entries:
                raise ValueError("duplicate image filesystem entry")
            row = [
                member.type.decode("ascii"), member.mode, member.uid, member.gid,
                member.linkname, member.devmajor, member.devminor,
                {key: value for key, value in member.pax_headers.items() if key not in {"atime", "mtime", "ctime"}},
            ]
            if member.isfile():
                with tar.extractfile(member) as payload:
                    if path.endswith(".pyc") and "/__pycache__/" in path:
                        header = payload.read(16)
                        body = payload.read()
                        row.append(hashlib.sha256(header + body).hexdigest())
                        if len(header) == 16 and header[2:8] == b"\r\n\x00\x00\x00\x00":
                            folder, filename = path.rsplit("/__pycache__/", 1)
                            source_name = filename.partition(".cpython-")[0]
                            if source_name != filename:
                                # The adjacent source and bytecode are both hashed.
                                # Only the timestamp-based bytecode header may vary.
                                bytecode[path] = (
                                    f"{folder}/{source_name}.py",
                                    hashlib.sha256(header[:8] + header[12:] + body).hexdigest(),
                                )
                    else:
                        digest = hashlib.sha256()
                        for chunk in iter(lambda: payload.read(1024 * 1024), b""):
                            digest.update(chunk)
                        row.append(digest.hexdigest())
            entries[path] = row
    for path, (source, digest) in bytecode.items():
        if source in entries:
            entries[path][-1] = digest
    return _digest_object(entries)


def odoo_runtime_fingerprint(image_id):
    config = json.loads(subprocess.check_output(["docker", "image", "inspect", image_id], timeout=30))[0]
    # Creation time, layer IDs and informational labels are outside the
    # runtime identity. Image config used by the install carrier still binds it.
    runtime_config = {key: value for key, value in config["Config"].items() if key != "Labels"}
    container = subprocess.check_output(
        ["docker", "create", "--network", "none", "--entrypoint", "/bin/true", image_id], timeout=30, text=True,
    ).strip()
    try:
        with subprocess.Popen(["docker", "export", container], stdout=subprocess.PIPE) as export:
            filesystem = image_filesystem_fingerprint(export.stdout)
            if export.wait() != 0:
                raise ValueError("could not fingerprint the installed runtime image")
    finally:
        subprocess.run(["docker", "rm", "-v", container], check=True, stdout=subprocess.DEVNULL, timeout=30)
    return _digest_object({
        "os": config["Os"], "architecture": config["Architecture"], "variant": config.get("Variant"),
        "config": runtime_config, "filesystem": filesystem,
    })


INSTALL_FILES = {
    "Dockerfile", "docker-compose.yml", "docker-compose.test-isolation.yml",
    "requirements-odoo.txt", "config/requirements-test.txt",
    "scripts/dev/local_test_runner.py", "scripts/dev/product_test_template_archive.py",
    "scripts/dev/local_test_inputs.py", "VERSION",
}
DATABASE_INSTALLATION_PREFIXES = (
    "addons/",
    "demo_addons/",
    "addons_external/",
)
DATABASE_INSTALLATION_EXCLUDED_PREFIXES = (
    # CI policy and ownership registries govern validation selection. They are
    # never read by Odoo while installing the template database.
    "config/ci/",
)


def installation_source_entries(root, paths):
    """Return the exact per-path inputs committed by the installation digest."""
    entries = {}
    for name in paths:
        if (
            name.startswith(DATABASE_INSTALLATION_EXCLUDED_PREFIXES)
            or (
                name not in INSTALL_FILES
                and not name.startswith(DATABASE_INSTALLATION_PREFIXES)
            )
        ):
            continue
        path = root / name
        if path.is_symlink():
            # Both the link declaration and the effective file bytes matter.
            target = path.resolve()
            if not target.is_relative_to(root.resolve()) or not target.is_file():
                raise ValueError(f"unsupported installation symlink: {name}")
            entries[name] = ["link", os.readlink(path), target.stat().st_mode, file_digest(target)]
        else:
            entries[name] = [path.stat().st_mode, file_digest(path)] if path.is_file() else None
    return entries


def installation_source_entries_digest(entries):
    """Digest the existing archive input mapping without changing its bytes."""
    return _digest_object(entries)


def installation_source_fingerprint(root, paths):
    """Include mounted add-ons and tools that define the synthetic install."""
    return installation_source_entries_digest(
        installation_source_entries(root, paths)
    )


def installation_witness(directory, *, odoo_image_id, postgres_image_id, base_image, source_sha256):
    manifest = directory.parent / INSTALL_IDENTITY_NAME
    try:
        if not manifest.is_file() or manifest.is_symlink() or manifest.stat().st_size > 4096:
            return None
        value = json.loads(manifest.read_text())
        expected = {
            "version": ARCHIVE_VERSION, "odoo_image_id": odoo_image_id, "postgres_image_id": postgres_image_id,
            "base_image": base_image, "source_sha256": source_sha256,
        }
        if isinstance(value, dict) and all(value.get(key) == item for key, item in expected.items()):
            digest = value.get("runtime_sha256")
            if isinstance(digest, str) and IDENTITY_RE.fullmatch(digest):
                return digest
    except (ValueError, OSError):
        pass
    return None


def scoped_pull_request_cache():
    """Owned PRs may rehearse with their isolated cache, never the shared main key."""
    if (
        os.environ.get("GITHUB_EVENT_NAME") != "pull_request"
        or os.environ.get("GITHUB_ACTOR") != "lidefend"
        or not re.fullmatch(r"refs/pull/[1-9][0-9]*/merge", os.environ.get("GITHUB_REF", ""))
    ):
        return False
    event = os.environ.get("GITHUB_EVENT_PATH")
    try:
        metadata = json.loads(Path(event).read_text()) if event else {}
        pull = metadata.get("pull_request") or {}
        return (
            os.environ.get("GITHUB_REF") == f"refs/pull/{metadata.get('number', pull.get('number'))}/merge"
            and ((pull.get("head") or {}).get("repo") or {}).get("full_name") == "lidefend/sce-backend-odoo"
        )
    except (ValueError, OSError, AttributeError):
        return False


def archive_identity(*, schema, odoo_runtime, postgres_image, base_image, profile, template_module):
    # A runner's transport credentials are rotated on every launch. The
    # template builder does not use them as product data.
    identity = {
        "version": ARCHIVE_VERSION,
        "schema": schema,
        "odoo_runtime": odoo_runtime,
        "base_image": base_image,
        "postgres_image": postgres_image,
        "profile": {key: value for key, value in profile.items()
                    if key not in {"DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET"}},
        "template_module": template_module,
    }
    return _digest_object(identity)


def _portable_profile(profile):
    return {
        key: value
        for key, value in profile.items()
        if not any(
            marker in key
            for marker in ("PASSWORD", "PASSWD", "SECRET", "TOKEN")
        )
    }


def local_asset_identity(
    *,
    template_key,
    schema,
    installation_sources,
    odoo_runtime,
    postgres_image,
    base_image,
    profile,
    template_module,
):
    """Bind all restore-critical facts for one immutable local template asset."""
    return _digest_object({
        "version": ARCHIVE_VERSION,
        "template_key": template_key,
        "schema": schema,
        "installation_sources": installation_sources,
        "odoo_runtime": odoo_runtime,
        "base_image": base_image,
        "postgres_image": postgres_image,
        "profile": _portable_profile(profile),
        "template_module": template_module,
    })


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validated_archive(directory, identity):
    manifest = directory / "identity.json"
    dump = directory / "template.dump"
    try:
        if (
            not IDENTITY_RE.fullmatch(identity)
            or not manifest.is_file()
            or not dump.is_file()
            or manifest.is_symlink()
            or dump.is_symlink()
            or manifest.stat().st_size > 4096
        ):
            return None
        evidence = json.loads(manifest.read_text())
        if (
            not isinstance(evidence, dict)
            or evidence.get("version") != ARCHIVE_VERSION
            or evidence.get("identity") != identity
            or evidence.get("dump_sha256") != file_digest(dump)
        ):
            return None
    except (OSError, ValueError):
        return None
    return dump


def validated_compatibility(directory, *, verify_dump=True):
    """Read a compact upgrade compatibility document bound by the asset manifest."""
    manifest = directory / "identity.json"
    compatibility_file = directory / "compatibility.json"
    dump = directory / "template.dump"
    try:
        if (
            not manifest.is_file()
            or not compatibility_file.is_file()
            or manifest.is_symlink()
            or compatibility_file.is_symlink()
            or not dump.is_file()
            or dump.is_symlink()
            or manifest.stat().st_size > 4096
            or compatibility_file.stat().st_size > 65536
        ):
            return None
        evidence = json.loads(manifest.read_text(encoding="utf-8"))
        identity = evidence.get("identity")
        if (
            not isinstance(evidence, dict)
            or evidence.get("version") != ARCHIVE_VERSION
            or not isinstance(identity, str)
            or not IDENTITY_RE.fullmatch(identity)
            or not IDENTITY_RE.fullmatch(
                str(evidence.get("compatibility_sha256") or "")
            )
            or evidence.get("compatibility_sha256")
            != file_digest(compatibility_file)
            or (
                verify_dump
                and evidence.get("dump_sha256") != file_digest(dump)
            )
        ):
            return None
        compatibility = json.loads(
            compatibility_file.read_text(encoding="utf-8")
        )
        if (
            not isinstance(compatibility, dict)
            or compatibility.get("schema")
            != "local-test-template-upgrade-compatibility/v1"
        ):
            return None
        return compatibility
    except (OSError, ValueError):
        return None


def restore_template(directory, identity, pg, env, database, installed, *, command):
    archive = validated_archive(directory, identity)
    if archive is None:
        return False
    command([*pg, "createdb", "-U", "sc_test_odoo", "-T", "template0", database], env)
    restored = False
    try:
        with archive.open("rb") as stream:
            subprocess.run([
                *pg, "pg_restore", "-U", "sc_test_odoo", "-d", database,
                "--single-transaction", "--exit-on-error", "--no-owner", "--no-privileges",
            ], env=env, stdin=stream, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=120, check=True)
        restored = installed()
        return restored
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if not restored:
            command([*pg, "dropdb", "-U", "sc_test_odoo", "--if-exists", database], env)


def _contains_credentials(pg, dump, env, secrets):
    size = max((len(secret) for secret in secrets), default=1)
    with dump.open("rb") as archive, subprocess.Popen(
        [*pg, "pg_restore", "--no-owner", "--no-privileges", "--file=-"],
        env=env, stdin=archive, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as decoded:
        tail = b""
        for chunk in iter(lambda: decoded.stdout.read(65536), b""):
            data = tail + chunk
            if any(secret in data for secret in secrets):
                decoded.terminate()
                return True
            tail = data[-size:]
        return decoded.wait() != 0


def _export_archive(
    directory,
    identity,
    pg,
    env,
    database,
    profile,
    compatibility=None,
):
    directory.mkdir(mode=0o700, exist_ok=True)
    dump = directory / "template.dump"
    manifest = directory / "identity.json"
    compatibility_file = directory / "compatibility.json"
    scratch = directory / "template.dump.tmp"
    if any(
        path.is_symlink()
        for path in (dump, manifest, compatibility_file, scratch)
    ):
        return False
    try:
        with scratch.open("wb") as stream:
            subprocess.run([
                *pg, "pg_dump", "-U", "sc_test_odoo", "-d", database, "--format=custom",
                "--no-owner", "--no-privileges",
            ], env=env, stdout=stream, stderr=subprocess.DEVNULL, timeout=120, check=True)
        secrets = [profile[key].encode() for key in ("DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET")]
        if _contains_credentials(pg, scratch, env, secrets):
            return False
        digest = file_digest(scratch)
        scratch.replace(dump)
        payload = {
            "version": ARCHIVE_VERSION,
            "identity": identity,
            "dump_sha256": digest,
        }
        if compatibility is not None:
            encoded = json.dumps(
                compatibility,
                sort_keys=True,
            ).encode("utf-8")
            if len(encoded) > 65536:
                return False
            _write_json_atomic(compatibility_file, compatibility)
            payload["compatibility_sha256"] = file_digest(
                compatibility_file
            )
        _write_json_atomic(manifest, payload)
        return True
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        scratch.unlink(missing_ok=True)


def export_template(
    directory,
    identity,
    pg,
    env,
    database,
    profile,
    compatibility=None,
):
    if os.environ.get("GITHUB_REF") != "refs/heads/main" and not scoped_pull_request_cache():
        return False
    return _export_archive(
        directory,
        identity,
        pg,
        env,
        database,
        profile,
        compatibility=compatibility,
    )


def _write_json_atomic(path, value, *, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("unsafe shared template identity path")
    descriptor, temporary = tempfile.mkstemp(
        prefix="." + path.name + ".",
        dir=path.parent,
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _make_immutable(path, *, include_root=True):
    for child in sorted(path.rglob("*"), reverse=True):
        if child.is_symlink():
            continue
        if child.is_dir():
            os.chmod(child, 0o500)
        elif child.is_file():
            os.chmod(child, 0o400)
    if include_root:
        os.chmod(path, 0o500)


def _remove_store_path(path):
    if path.is_symlink() or not path.is_dir():
        path.unlink(missing_ok=True)
        return
    for child in path.rglob("*"):
        if child.is_symlink():
            continue
        if child.is_dir():
            os.chmod(child, 0o700)
        elif child.is_file():
            os.chmod(child, 0o600)
    os.chmod(path, 0o700)
    shutil.rmtree(path)


def _reject_symlink_components(path):
    requested = Path(path).expanduser()
    if not requested.is_absolute():
        requested = Path.cwd() / requested
    current = Path(requested.anchor)
    for part in requested.parts[1:]:
        if part == '.':
            continue
        if part == '..':
            current = current.parent
            continue
        current = current / part
        if current.is_symlink():
            raise ValueError(
                "local template asset root must not contain symlinks"
            )
    return requested


class LocalTemplateAssetStore:
    """Content-addressed immutable template dumps shared through Git common dir."""

    def __init__(self, root):
        requested = _reject_symlink_components(root)
        self.requested_root = requested
        self.root = requested.resolve()
        self.assets = self.root / "assets"
        self.baselines = self.root / "baselines"
        self.locks = self.root / "locks"
        self.staging = self.root / "staging"
        self.trash = self.root / "trash"
        self.runtime = self.root / "runtime"

    def _ensure_layout(self):
        _reject_symlink_components(self.requested_root)
        _reject_symlink_components(self.root)
        if not self.root.exists():
            self.root.mkdir(mode=0o700, parents=True)
        if not self.root.is_dir():
            raise ValueError("local template asset root must be a directory")
        for path in (
            self.assets,
            self.baselines,
            self.locks,
            self.staging,
            self.trash,
            self.runtime,
        ):
            if path.is_symlink():
                raise ValueError("unsafe local template asset directory")
            path.mkdir(mode=0o700, exist_ok=True)

    @contextmanager
    def _lock(self, name, *, exclusive, blocking=True):
        if not re.fullmatch("[a-z0-9_-]+", name):
            raise ValueError("invalid local template asset lock")
        self._ensure_layout()
        path = self.locks / (name + ".lock")
        if path.is_symlink():
            raise ValueError("unsafe local template asset lock")
        with path.open("a+b") as handle:
            operation = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            if not blocking:
                operation |= fcntl.LOCK_NB
            try:
                fcntl.flock(handle.fileno(), operation)
            except BlockingIOError:
                yield False
                return
            try:
                yield True
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _asset_directory(self, identity):
        if not IDENTITY_RE.fullmatch(str(identity or "")):
            raise ValueError("invalid local template asset identity")
        shard = self.assets / identity[:2]
        directory = shard / identity
        if shard.is_symlink() or directory.is_symlink():
            raise ValueError("unsafe local template asset symlink")
        return directory

    def runtime_fingerprint(self, image_id):
        self._ensure_layout()
        cache_name = hashlib.sha256(image_id.encode()).hexdigest()
        cache = self.runtime / (cache_name + ".json")
        with self._lock("runtime_" + cache_name, exclusive=True):
            try:
                if cache.is_symlink():
                    raise ValueError("unsafe runtime identity cache")
                value = json.loads(cache.read_text())
                digest = value.get("runtime_sha256")
                if (
                    isinstance(value, dict)
                    and value.get("odoo_image_id") == image_id
                    and isinstance(digest, str)
                    and IDENTITY_RE.fullmatch(digest)
                ):
                    return digest
            except (OSError, ValueError, AttributeError):
                pass
            digest = odoo_runtime_fingerprint(image_id)
            if not IDENTITY_RE.fullmatch(str(digest or "")):
                raise ValueError("invalid Odoo runtime fingerprint")
            _write_json_atomic(cache, {
                "odoo_image_id": image_id,
                "runtime_sha256": digest,
            }, mode=0o400)
            return digest

    def restore_template(
        self,
        identity,
        pg,
        env,
        database,
        installed,
        *,
        command,
    ):
        directory = self._asset_directory(identity)
        with self._lock("asset_" + identity, exclusive=False):
            return restore_template(
                directory,
                identity,
                pg,
                env,
                database,
                installed,
                command=command,
            )

    def publish(
        self,
        identity,
        pg,
        env,
        database,
        profile,
        compatibility=None,
    ):
        directory = self._asset_directory(identity)
        with self._lock("asset_" + identity, exclusive=True):
            if validated_archive(directory, identity) is not None:
                return False
            if os.path.lexists(directory):
                quarantine = self._quarantine(directory, identity)
                _remove_store_path(quarantine)
            staging = Path(tempfile.mkdtemp(
                prefix=identity + "-",
                dir=self.staging,
            ))
            published = False
            try:
                export_compatibility = (
                    {"compatibility": compatibility}
                    if compatibility is not None
                    else {}
                )
                if not _export_archive(
                    staging,
                    identity,
                    pg,
                    env,
                    database,
                    profile,
                    **export_compatibility,
                ):
                    return False
                if validated_archive(staging, identity) is None:
                    return False
                for path in (
                    staging / "template.dump",
                    staging / "compatibility.json",
                    staging / "identity.json",
                ):
                    if not path.exists():
                        continue
                    with path.open("r+b") as stream:
                        os.fsync(stream.fileno())
                _make_immutable(staging, include_root=False)
                directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                os.replace(staging, directory)
                _fsync_directory(directory.parent)
                published = validated_archive(directory, identity) is not None
                if not published:
                    quarantine = self._quarantine(directory, identity)
                    _remove_store_path(quarantine)
                else:
                    os.chmod(directory, 0o500)
                return published
            finally:
                if staging.exists():
                    _remove_store_path(staging)

    def compatible_assets(self):
        """Return content-addressed assets whose compatibility metadata validates."""
        candidates = []
        if not self.assets.is_dir():
            return candidates
        for shard in sorted(self.assets.iterdir()):
            if not shard.is_dir() or shard.is_symlink():
                continue
            for directory in sorted(shard.iterdir()):
                if (
                    not directory.is_dir()
                    or directory.is_symlink()
                    or not IDENTITY_RE.fullmatch(directory.name)
                ):
                    continue
                with self._lock(
                    "asset_" + directory.name,
                    exclusive=False,
                    blocking=False,
                ) as acquired:
                    if not acquired:
                        continue
                    compatibility = validated_compatibility(
                        directory,
                        verify_dump=False,
                    )
                    if compatibility is None:
                        continue
                    candidates.append((
                        directory.stat().st_mtime_ns,
                        directory.name,
                        compatibility,
                    ))
        return [
            (identity, compatibility)
            for _mtime, identity, compatibility in sorted(
                candidates,
                reverse=True,
            )
        ]

    def register_baseline(self, main_sha, template_module, asset_identity):
        """Register an immutable asset as the baseline created from exact main."""
        if (
            not isinstance(main_sha, str)
            or not GIT_COMMIT_RE.fullmatch(main_sha)
            or not isinstance(template_module, str)
            or not re.fullmatch("[a-z][a-z0-9_]*", template_module)
            or not isinstance(asset_identity, str)
            or not IDENTITY_RE.fullmatch(asset_identity)
        ):
            raise ValueError("invalid main baseline identity")
        self._ensure_layout()
        directory = self._asset_directory(asset_identity)
        with self._lock("asset_" + asset_identity, exclusive=False):
            compatibility = validated_compatibility(
                directory,
                verify_dump=False,
            )
            if (
                compatibility is None
                or compatibility.get("template_module") != template_module
            ):
                raise ValueError("baseline asset compatibility is unavailable")
            compatibility_sha256 = file_digest(
                directory / "compatibility.json"
            )
        payload = {
            "schema": "local-test-template-baseline/v1",
            "main_sha": main_sha,
            "template_module": template_module,
            "asset_identity": asset_identity,
            "compatibility_sha256": compatibility_sha256,
        }
        parent = self.baselines / main_sha
        if parent.is_symlink():
            raise ValueError("unsafe main baseline directory")
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = parent / (template_module + ".json")
        if path.is_symlink():
            raise ValueError("unsafe main baseline path")
        with self._lock(
            "baseline_" + main_sha + "_" + template_module,
            exclusive=True,
        ):
            if path.exists():
                try:
                    current = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    current = None
                if current == payload:
                    return False
                raise ValueError("competing main baseline registration")
            _write_json_atomic(path, payload, mode=0o400)
        return True

    def baseline_assets(self):
        """Return only assets registered as baselines from exact main commits."""
        candidates = []
        if not self.baselines.is_dir():
            return candidates
        self._ensure_layout()
        for shard in sorted(self.baselines.iterdir()):
            if (
                not shard.is_dir()
                or shard.is_symlink()
                or not GIT_COMMIT_RE.fullmatch(shard.name)
            ):
                continue
            for path in sorted(shard.glob("*.json")):
                if not path.is_file() or path.is_symlink():
                    continue
                template_module = path.stem
                with self._lock(
                    "baseline_" + shard.name + "_" + template_module,
                    exclusive=False,
                ):
                    try:
                        payload = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                if (
                    not isinstance(payload, dict)
                    or payload.get("schema") != "local-test-template-baseline/v1"
                    or payload.get("main_sha") != shard.name
                    or payload.get("template_module") != template_module
                ):
                    continue
                asset_identity = payload.get("asset_identity")
                if (
                    not isinstance(asset_identity, str)
                    or not IDENTITY_RE.fullmatch(asset_identity)
                ):
                    continue
                directory = self._asset_directory(asset_identity)
                with self._lock(
                    "asset_" + asset_identity,
                    exclusive=False,
                    blocking=False,
                ) as acquired:
                    if not acquired:
                        continue
                    compatibility = validated_compatibility(
                        directory,
                        verify_dump=False,
                    )
                    if (
                        compatibility is None
                        or compatibility.get("template_module") != template_module
                        or payload.get("compatibility_sha256")
                        != file_digest(directory / "compatibility.json")
                    ):
                        continue
                    candidates.append((
                        path.stat().st_mtime_ns,
                        shard.name,
                        asset_identity,
                        compatibility,
                    ))
        return [
            (main_sha, identity, compatibility)
            for _mtime, main_sha, identity, compatibility in sorted(
                candidates,
                reverse=True,
            )
        ]

    def _quarantine(self, directory, identity):
        target = self.trash / (
            identity + "." + str(os.getpid()) + "." + str(time.time_ns())
        )
        if directory.is_dir() and not directory.is_symlink():
            os.chmod(directory, 0o700)
        os.replace(directory, target)
        return target

    def cleanup(self, *, max_age_seconds, now=None, apply=False):
        if max_age_seconds < 0:
            raise ValueError("max_age_seconds must be non-negative")
        current = time.time() if now is None else now
        result = {"planned": [], "removed": [], "busy": [], "recent": []}
        if not self.assets.is_dir():
            return result
        registered_baselines = set()
        if self.baselines.is_dir():
            for path in self.baselines.glob("*/*.json"):
                if not path.is_file() or path.is_symlink():
                    continue
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                asset_identity = (
                    payload.get("asset_identity")
                    if isinstance(payload, dict)
                    else None
                )
                if (
                    isinstance(asset_identity, str)
                    and IDENTITY_RE.fullmatch(asset_identity)
                ):
                    registered_baselines.add(asset_identity)
        for shard in sorted(self.assets.iterdir()):
            if not shard.is_dir() or shard.is_symlink():
                continue
            for directory in sorted(shard.iterdir()):
                if (
                    not directory.is_dir()
                    or directory.is_symlink()
                    or not IDENTITY_RE.fullmatch(directory.name)
                ):
                    continue
                identity = directory.name
                if identity in registered_baselines:
                    continue
                with self._lock(
                    "asset_" + identity,
                    exclusive=True,
                    blocking=False,
                ) as acquired:
                    if not acquired:
                        result["busy"].append(identity)
                        continue
                    if not os.path.lexists(directory):
                        continue
                    if current - directory.stat().st_mtime < max_age_seconds:
                        result["recent"].append(identity)
                        continue
                    result["planned"].append(identity)
                    if apply:
                        quarantine = self._quarantine(directory, identity)
                        _remove_store_path(quarantine)
                        result["removed"].append(identity)
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect or safely clean shared local template assets.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    cleanup = subcommands.add_parser("cleanup")
    cleanup.add_argument("--root", type=Path)
    cleanup.add_argument("--older-than-days", type=float, default=30.0)
    cleanup.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    root = args.root
    if root is None:
        common = subprocess.check_output(
            ["git", "rev-parse", "--git-common-dir"],
            text=True,
            timeout=30,
        ).strip()
        root = Path(common).resolve() / LOCAL_STORE_DIRECTORY
    result = LocalTemplateAssetStore(root).cleanup(
        max_age_seconds=args.older_than_days * 86400,
        apply=args.apply,
    )
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
