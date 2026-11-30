#!/usr/bin/env python3
"""Fail-closed contract for formal database lifecycle commands."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

SAFE_NAME = re.compile(r"^[a-z][a-z0-9_]{2,62}$")
TENANT_DATABASE = re.compile(r"^sc_tenant_[a-z][a-z0-9]*(?:_[a-z0-9]+)*_prod$")
TENANT_ID = re.compile(r"^ten_[a-z0-9][a-z0-9_-]{2,62}$")
PLATFORM_CONTROL_DATABASE = "sc_platform_control"
LEGACY_PRODUCTION_DATABASE = "sc_production"
MIGRATION_REHEARSAL_DATABASE = "sc_migration_rehearsal"
RESERVED_DATABASES = {"postgres", "template0", "template1", "sc_prod"}
MUTATING_ACTIONS = {"init", "install", "upgrade", "configure-platform", "initialize-platform-snapshot"}
PRODUCTION_CONFIRMATION = "I_ACKNOWLEDGE_SC_PRODUCTION_CHANGE"


class ContractError(ValueError):
    pass


def _truthy(value: str | None) -> bool:
    return (value or "").lower() in {"1", "true", "yes"}


def database_target_role(database: str) -> str:
    """Classify a formal target without relying on one database name."""

    value = str(database or "").strip()
    if value == MIGRATION_REHEARSAL_DATABASE:
        return "migration_rehearsal"
    if value == PLATFORM_CONTROL_DATABASE:
        return "platform_control"
    if value == LEGACY_PRODUCTION_DATABASE or TENANT_DATABASE.fullmatch(value):
        return "tenant"
    raise ContractError(
        "database is outside the formal release contract: "
        "expected sc_migration_rehearsal, sc_platform_control, sc_production, "
        "or sc_tenant_<tenant>_prod"
    )


def _validate_release_manifest(env: dict[str, str], expected_sha: str) -> None:
    manifest_value = (env.get("RELEASE_MANIFEST_PATH") or "").strip()
    checksum_value = (env.get("RELEASE_MANIFEST_CHECKSUM_PATH") or "").strip()
    expected_digest = (env.get("EXPECTED_IMAGE_DIGEST") or "").strip()
    if not manifest_value or not checksum_value:
        raise ContractError("release manifest and checksum paths are required")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_digest):
        raise ContractError("EXPECTED_IMAGE_DIGEST must be a sha256 digest")
    manifest = Path(manifest_value)
    checksum = Path(checksum_value)
    try:
        raw = manifest.read_bytes()
        locked_sha256 = checksum.read_text(encoding="utf-8").strip().split()[0]
        payload = json.loads(raw)
    except (OSError, IndexError, json.JSONDecodeError) as exc:
        raise ContractError("release manifest or checksum is missing or invalid") from exc
    if not re.fullmatch(r"[0-9a-f]{64}", locked_sha256):
        raise ContractError("release manifest checksum is invalid")
    if hashlib.sha256(raw).hexdigest() != locked_sha256:
        raise ContractError("release manifest checksum mismatch")
    if not isinstance(payload, dict):
        raise ContractError("release manifest must be a JSON object")
    schema_version = payload.get("schema_version")
    if schema_version not in {
        "product_release_manifest.v3",
        "product_release_manifest.v4",
    }:
        raise ContractError(
            "release manifest schema must be product_release_manifest.v3 or v4"
        )
    if payload.get("repository") != "lidefend/sce-backend-odoo" or payload.get("branch") != "main":
        raise ContractError("release manifest repository/branch authority mismatch")
    for field in ("source_sha", "oci_revision", "container_source_revision"):
        if payload.get(field) != expected_sha:
            raise ContractError(f"release manifest {field} must match EXPECTED_RELEASE_SHA")
    if payload.get("image_digest") != expected_digest:
        raise ContractError("release manifest image_digest must match EXPECTED_IMAGE_DIGEST")
    expected_ref = f"ghcr.io/lidefend/sce-product@{expected_digest}"
    if payload.get("registry_repository") != "ghcr.io/lidefend/sce-product":
        raise ContractError("release manifest registry repository is not approved")
    if payload.get("registry_refs") != [expected_ref, expected_ref]:
        raise ContractError("release manifest registry refs must match EXPECTED_IMAGE_DIGEST")
    for field in ("local_image_id", "archive_config_digest", "archive_reload_image_id"):
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(payload.get(field) or "")):
            raise ContractError(f"release manifest {field} is required")
    for field in ("archive_sha256", "baseline_checksum"):
        if not re.fullmatch(r"[0-9a-f]{64}", str(payload.get(field) or "")):
            raise ContractError(f"release manifest {field} is required")
    scan = payload.get("scan")
    counts = scan.get("counts") if isinstance(scan, dict) else None
    if (
        not isinstance(scan, dict)
        or scan.get("status") != "completed"
        or scan.get("source_sha") != expected_sha
        or scan.get("image_digest") != expected_digest
        or not isinstance(counts, dict)
        or set(("CRITICAL", "HIGH", "MEDIUM", "LOW", "SECRET")) - set(counts)
        or (scan.get("policy") or {}).get("result") != "pass"
    ):
        raise ContractError("release manifest scan contract is incomplete or mismatched")
    if schema_version == "product_release_manifest.v4":
        expected_frontend_digest = (
            env.get("EXPECTED_FRONTEND_IMAGE_DIGEST") or ""
        ).strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", expected_frontend_digest):
            raise ContractError(
                "EXPECTED_FRONTEND_IMAGE_DIGEST must be a sha256 digest"
            )
        if payload.get("frontend_image_digest") != expected_frontend_digest:
            raise ContractError(
                "release manifest frontend_image_digest must match "
                "EXPECTED_FRONTEND_IMAGE_DIGEST"
            )
        if payload.get("frontend_registry_repository") != "ghcr.io/lidefend/sce-frontend":
            raise ContractError(
                "release manifest frontend registry repository is not approved"
            )
        frontend_ref = (
            f"ghcr.io/lidefend/sce-frontend@{expected_frontend_digest}"
        )
        if payload.get("frontend_registry_refs") != [frontend_ref, frontend_ref]:
            raise ContractError(
                "release manifest frontend registry refs must match "
                "EXPECTED_FRONTEND_IMAGE_DIGEST"
            )
        for field in (
            "frontend_local_image_id",
            "frontend_archive_config_digest",
            "frontend_archive_reload_image_id",
        ):
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(payload.get(field) or "")):
                raise ContractError(f"release manifest {field} is required")
        for field in (
            "frontend_sha256",
            "frontend_sbom_sha256",
            "frontend_archive_sha256",
        ):
            if not re.fullmatch(r"[0-9a-f]{64}", str(payload.get(field) or "")):
                raise ContractError(f"release manifest {field} is required")
        frontend_scan = scan.get("frontend")
        frontend_counts = (
            frontend_scan.get("counts") if isinstance(frontend_scan, dict) else None
        )
        if (
            not isinstance(frontend_scan, dict)
            or frontend_scan.get("image_digest") != expected_frontend_digest
            or not isinstance(frontend_counts, dict)
            or set(("CRITICAL", "HIGH", "MEDIUM", "LOW", "SECRET"))
            - set(frontend_counts)
            or (frontend_scan.get("policy") or {}).get("result") != "pass"
        ):
            raise ContractError(
                "release manifest frontend scan contract is incomplete or mismatched"
            )


def validate(action: str, env: dict[str, str] | None = None) -> str:
    env = dict(os.environ if env is None else env)
    if action not in {"runtime", "preflight", "health", *MUTATING_ACTIONS}:
        raise ContractError(f"unsupported action: {action}")

    db = (env.get("TARGET_DB") or env.get("ODOO_DB") or env.get("DB_NAME") or "").strip()
    if not db:
        raise ContractError("TARGET_DB/ODOO_DB is required")
    if not SAFE_NAME.fullmatch(db) or db in RESERVED_DATABASES:
        raise ContractError(f"database name is forbidden: {db}")

    contract_test = (
        env.get("SC_ENVIRONMENT") == "contract_test"
        and _truthy(env.get("SC_CONTRACT_TEST_MODE"))
    )
    if not contract_test:
        target_role = database_target_role(db)
    elif db.startswith("sc_contract_hardening_test_"):
        target_role = "contract_test"
    else:
        raise ContractError("database is outside the formal release contract")

    declared_role = (env.get("SC_DEPLOYMENT_ROLE") or "").strip()
    if declared_role and declared_role != target_role:
        raise ContractError(
            "SC_DEPLOYMENT_ROLE must match the target database role: "
            f"{target_role}"
        )

    if target_role in {"tenant", "platform_control"} and env.get("SC_ENVIRONMENT") != "production":
        raise ContractError("production database requires SC_ENVIRONMENT=production")
    if target_role == "migration_rehearsal" and env.get("SC_ENVIRONMENT") != "migration_rehearsal":
        raise ContractError("rehearsal database requires SC_ENVIRONMENT=migration_rehearsal")

    effective_release_db = (env.get("TENANT_EFFECTIVE_RELEASE_DB") or "").strip()
    legacy_release_db = (env.get("PLATFORM_RELEASE_DB") or "").strip()
    if effective_release_db and legacy_release_db and effective_release_db != legacy_release_db:
        raise ContractError(
            "TENANT_EFFECTIVE_RELEASE_DB and PLATFORM_RELEASE_DB must agree"
        )
    release_db = effective_release_db or legacy_release_db
    if not release_db:
        raise ContractError(
            "TENANT_EFFECTIVE_RELEASE_DB or PLATFORM_RELEASE_DB is required"
        )
    if release_db != db:
        raise ContractError(
            "tenant-local effective release database must match the target database"
        )

    platform_control_db = (env.get("SC_PLATFORM_CONTROL_DB") or "").strip()
    if target_role == "tenant":
        if not platform_control_db:
            raise ContractError("SC_PLATFORM_CONTROL_DB is required for a tenant")
        if platform_control_db == db:
            raise ContractError(
                "platform control database must be independent from the tenant database"
            )
        if platform_control_db != PLATFORM_CONTROL_DATABASE:
            raise ContractError(
                "SC_PLATFORM_CONTROL_DB must be sc_platform_control for production tenants"
            )
    elif target_role == "platform_control" and platform_control_db not in {"", db}:
        raise ContractError(
            "SC_PLATFORM_CONTROL_DB must match the platform control target"
        )

    if TENANT_DATABASE.fullmatch(db):
        tenant_id = (env.get("SC_TENANT_ID") or "").strip()
        if not TENANT_ID.fullmatch(tenant_id):
            raise ContractError(
                "SC_TENANT_ID must look like ten_<stable identifier> for a named tenant"
            )
    elif env.get("SC_TENANT_ID"):
        if not TENANT_ID.fullmatch(str(env["SC_TENANT_ID"]).strip()):
            raise ContractError("SC_TENANT_ID must look like ten_<stable identifier>")

    allow_demo = _truthy(env.get("SC_ALLOW_DEMO_DATA"))
    if target_role in {"tenant", "platform_control"} and allow_demo:
        raise ContractError("demo/fixture data is forbidden for production targets")
    if action in {"runtime", "preflight", "health"} and allow_demo:
        raise ContractError("normal runtime and read-only checks cannot enable demo data")

    expected_scope = db
    if env.get("SC_FILESTORE_SCOPE") != expected_scope:
        raise ContractError("filestore scope must exactly match the target database")
    volume_pairs = {
        "SC_DATABASE_VOLUME": f"sce-{db}-postgres",
        "SC_REDIS_VOLUME": f"sce-{db}-redis",
        "SC_FILESTORE_VOLUME": f"sce-{db}-filestore",
        "SC_SESSION_VOLUME": f"sce-{db}-sessions",
        "SC_TMP_VOLUME": f"sce-{db}-tmp",
        "SC_LOG_VOLUME": f"sce-{db}-logs",
    }
    for key, expected in volume_pairs.items():
        if env.get(key) != expected:
            raise ContractError(f"{key} must be {expected}")

    if action in MUTATING_ACTIONS:
        expected_sha = env.get("EXPECTED_RELEASE_SHA", "")
        image_sha = env.get("SC_SOURCE_REVISION", "")
        if not re.fullmatch(r"[0-9a-f]{40}", expected_sha) or expected_sha != image_sha:
            raise ContractError("EXPECTED_RELEASE_SHA must match the immutable image revision")
        _validate_release_manifest(env, expected_sha)
        if (
            target_role in {"tenant", "platform_control"}
            and env.get("SC_PRODUCTION_CHANGE_APPROVED") != PRODUCTION_CONFIRMATION
        ):
            raise ContractError("explicit production change approval is required")
        module = env.get("TARGET_MODULE", "base" if action == "init" else "")
        if action in {"install", "upgrade"} and not re.fullmatch(r"[a-z][a-z0-9_]*", module):
            raise ContractError("TARGET_MODULE is required and invalid")
        if (
            target_role in {"tenant", "platform_control"}
            and re.search(r"(?:demo|fixture)", module)
        ):
            raise ContractError("demo/fixture modules are forbidden for production")
    return db


def main() -> None:
    action = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        db = validate(action)
    except ContractError as exc:
        raise SystemExit(f"[production-db-contract] BLOCKED: {exc}") from exc
    print(f"[production-db-contract] PASS action={action} database={db}")


if __name__ == "__main__":
    main()
