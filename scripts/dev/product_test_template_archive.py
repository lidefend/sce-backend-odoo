"""Exact, optional transport of the synthetic product ORM installation template."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


ARCHIVE_NAME = "sce-product-fact-template"
ARCHIVE_VERSION = 1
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


def archive_identity(*, schema, odoo_image, postgres_image, profile, template_module):
    # A runner's transport credentials are rotated on every launch. The
    # template builder does not use them as product data.
    identity = {
        "version": ARCHIVE_VERSION,
        "schema": schema,
        "odoo_image": odoo_image,
        "postgres_image": postgres_image,
        "profile": {key: value for key, value in profile.items()
                    if key not in {"DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET"}},
        "template_module": template_module,
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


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
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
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
