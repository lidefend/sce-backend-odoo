# -*- coding: utf-8 -*-
"""Export the approved product policy from the local demo database."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path


EXPECTED_DATABASE = "sc_dev_demo"
EXPECTED_PLATFORM_CONTROL_DATABASE = "sc_platform_control"
EXPECTED_ENVIRONMENT = "dev"
PRODUCT_KEY = "construction.standard"
ARTIFACT_SCHEMA = "sce.local_platform_release_source.v1"


def validate_identity(*, database, environment, source_revision):
    database = str(database or "").strip()
    environment = str(environment or "").strip()
    source_revision = str(source_revision or "").strip().lower()
    if database != EXPECTED_DATABASE:
        raise RuntimeError(f"LOCAL_DEV_PRODUCT_RELEASE_DATABASE_DENIED:{database}")
    if environment != EXPECTED_ENVIRONMENT:
        raise RuntimeError(
            f"LOCAL_DEV_PRODUCT_RELEASE_ENVIRONMENT_DENIED:{environment}"
        )
    if not re.fullmatch(r"[0-9a-f]{40}", source_revision):
        raise RuntimeError("LOCAL_DEV_PRODUCT_RELEASE_SOURCE_REVISION_REQUIRED")
    return {
        "database": database,
        "environment": environment,
        "source_revision": source_revision,
    }


def release_version(source_revision):
    revision = str(source_revision or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise RuntimeError("LOCAL_DEV_PRODUCT_RELEASE_SOURCE_REVISION_REQUIRED")
    return f"local-dev-{revision[:12]}"


def validate_release_databases(*, catalog_source_db, platform_release_db):
    catalog_source_db = str(catalog_source_db or "").strip()
    platform_release_db = str(platform_release_db or "").strip()
    if catalog_source_db != EXPECTED_DATABASE:
        raise RuntimeError(
            f"LOCAL_DEV_PRODUCT_RELEASE_CATALOG_SOURCE_DENIED:{catalog_source_db}"
        )
    if platform_release_db != EXPECTED_PLATFORM_CONTROL_DATABASE:
        raise RuntimeError(
            f"LOCAL_DEV_PRODUCT_RELEASE_PLATFORM_DATABASE_DENIED:{platform_release_db}"
        )
    if catalog_source_db == platform_release_db:
        raise RuntimeError("LOCAL_DEV_PRODUCT_RELEASE_DATABASE_SEPARATION_REQUIRED")
    return {
        "catalog_source_db": catalog_source_db,
        "platform_release_db": platform_release_db,
    }


def activate_runtime_release(env, *, source_revision):
    """Use the same maintained-policy draft and promotion as a formal release."""
    from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
        EditionReleaseSnapshotService,
    )

    if env.cr.dbname != EXPECTED_DATABASE:
        raise RuntimeError(f"LOCAL_DEV_RUNTIME_RELEASE_DATABASE_DENIED:{env.cr.dbname}")
    version = release_version(source_revision)
    service = EditionReleaseSnapshotService(env)
    result = service.freeze_release_surface(
        product_key=PRODUCT_KEY,
        version=version,
        note="local.dev tenant runtime projection of the approved product release",
        replace_active=True,
    )
    snapshot = env["sc.edition.release.snapshot"].sudo().browse(int(result["id"]))
    if not snapshot.exists():
        raise RuntimeError("LOCAL_DEV_RUNTIME_RELEASE_SNAPSHOT_NOT_FOUND")
    if (snapshot.state != "released" or not snapshot.is_active or not snapshot.active
            or snapshot.product_key != PRODUCT_KEY or snapshot.version != version):
        raise RuntimeError("LOCAL_DEV_RUNTIME_RELEASE_SNAPSHOT_NOT_EFFECTIVE")
    integrity = service.assert_frozen_release_integrity(snapshot)
    return snapshot, integrity


def prepare_product_release(env, *, source_revision, environment, artifact_path):
    from odoo.addons.smart_core.utils.product_release import runtime_product_identity

    database = env.cr.dbname
    identity = validate_identity(
        database=database,
        environment=environment,
        source_revision=source_revision,
    )
    runtime_revision = runtime_product_identity()["source_revision"]
    if runtime_revision != identity["source_revision"]:
        raise RuntimeError(
            "LOCAL_DEV_PRODUCT_RELEASE_RUNTIME_REVISION_MISMATCH:"
            f"expected={identity['source_revision']},runtime={runtime_revision}"
        )
    identity["runtime_source_revision"] = runtime_revision
    release_databases = validate_release_databases(
        catalog_source_db=database,
        platform_release_db=EXPECTED_PLATFORM_CONTROL_DATABASE,
    )
    snapshot, integrity = activate_runtime_release(env, source_revision=identity["source_revision"])
    frozen = snapshot.snapshot_json
    draft = snapshot.meta_json["release_draft"]
    summary = frozen["release_draft"]
    if (summary["fingerprint"] != draft["fingerprint"]
            or summary["policy_sha256"] != draft["policy_sha256"]):
        raise RuntimeError("LOCAL_DEV_RUNTIME_RELEASE_SNAPSHOT_DRAFT_MISMATCH")
    source_policy = frozen["policy"]
    scenarios = (source_policy.get("business_scene_composition") or {}).get("scenarios")
    if not isinstance(scenarios, list):
        raise RuntimeError("LOCAL_DEV_PRODUCT_RELEASE_SCENE_COMPOSITION_MISSING")
    artifact = {
        "schema": ARTIFACT_SCHEMA,
        "source_revision": identity["source_revision"],
        **release_databases,
        "product_key": PRODUCT_KEY,
        "release_version": snapshot.version,
        "source_policy": source_policy,
        "source_policy_sha256": frozen["policy_sha256"],
        "source_draft": {
            **summary,
            "scenario_count": len(scenarios),
        },
    }
    path = Path(artifact_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
    runtime_release = {
        "database": database,
        "snapshot_id": snapshot.id,
        "version": snapshot.version,
        "state": snapshot.state,
        "is_active": snapshot.is_active,
        "active": snapshot.active,
        "effective_page_count": integrity["effective_count"],
        "released_page_count": integrity["released_count"],
        "policy_source_sha256": frozen["policy_sha256"],
        "diff_from_active": draft["diff_from_active"],
    }
    env.cr.commit()
    return {
        "status": "PASS",
        "identity": identity,
        "release_databases": release_databases,
        "artifact": str(path),
        "artifact_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source_policy_sha256": artifact["source_policy_sha256"],
        "source_draft": artifact["source_draft"],
        "runtime_release": runtime_release,
    }


def main():
    artifact_path = os.environ.get("PRODUCT_RELEASE_ARTIFACT", "").strip()
    if not artifact_path:
        raise RuntimeError("PRODUCT_RELEASE_ARTIFACT_REQUIRED")
    result = prepare_product_release(
        env,  # noqa: F821 - Odoo shell supplies the execution environment.
        source_revision=os.environ.get(
            "PRODUCT_RELEASE_SOURCE_REVISION", ""
        ),
        environment=os.environ.get("SC_ENVIRONMENT", ""),
        artifact_path=artifact_path,
    )
    print(
        "LOCAL_DEV_PRODUCT_RELEASE="
        + json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)
    )


if "env" in globals():
    main()
