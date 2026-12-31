"""Exact, optional transport of the synthetic product ORM installation template."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile


ARCHIVE_NAME = "sce-product-fact-template"
ARCHIVE_VERSION = 2
INSTALL_IDENTITY_NAME = "sce-product-template-installation.json"
IDENTITY_RE = re.compile(r"[a-f0-9]{64}")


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


def installation_source_entries(root, paths):
    """Return the exact per-path inputs committed by the installation digest."""
    entries = {}
    for name in paths:
        if name not in INSTALL_FILES and not name.startswith(("addons/", "demo_addons/", "addons_external/")):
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


def export_template(directory, identity, pg, env, database, profile):
    if os.environ.get("GITHUB_REF") != "refs/heads/main" and not scoped_pull_request_cache():
        return False
    directory.mkdir(mode=0o700, exist_ok=True)
    dump = directory / "template.dump"
    manifest = directory / "identity.json"
    scratch = directory / "template.dump.tmp"
    if any(path.is_symlink() for path in (dump, manifest, scratch)):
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
        manifest.write_text(json.dumps({
            "version": ARCHIVE_VERSION, "identity": identity, "dump_sha256": digest,
        }) + "\n")
        return True
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        scratch.unlink(missing_ok=True)
