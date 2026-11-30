#!/usr/bin/env python3
"""Fail-closed contract for the formal deployment architecture."""

from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ARCHITECTURE_ZH = ROOT / "docs/ops/deployment_architecture_v1.md"
ARCHITECTURE_EN = ROOT / "docs/ops/deployment_architecture_v1.en.md"
TOPOLOGY_PATH = ROOT / "docs/ops/deployment_topology_v1.json"
GAPS_PATH = ROOT / "docs/ops/deployment_gap_matrix_v1.json"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SAFE_STATUSES = {"open", "partial", "planned", "closed", "not_applicable"}
PRIORITIES = ("P0", "P1", "P2")


class ContractError(ValueError):
    pass


def _fail(errors: list[str], message: str) -> None:
    errors.append(message)


def _find_item(items: list[dict], key: str, value: str) -> dict | None:
    return next((item for item in items if item.get(key) == value), None)


def _validate_file_references(
    root: Path,
    items: list[dict],
    field: str,
    errors: list[str],
) -> None:
    for item in items:
        for reference in item.get(field, []):
            if not isinstance(reference, str) or "/" not in reference:
                continue
            if reference.startswith("/"):
                continue
            if not (root / reference).is_file():
                _fail(errors, f"{item.get('id', '<unknown>')}: {field} path is missing: {reference}")


def validate_payloads(
    root: Path,
    architecture_zh: str,
    architecture_en: str,
    topology: dict,
    gaps: dict,
) -> dict:
    errors: list[str] = []

    for marker in (
        "DEPLOYMENT_MODEL=PLATFORM_CONTROL_PLANE_PLUS_TENANT_RUNTIME",
        "PLATFORM_CONTROL_DATABASE_INDEPENDENT=true",
        "ONE_FORMAL_CUSTOMER_TENANT_ONE_DATABASE=true",
        "INDUSTRY_TRANSACTION_DATABASE_FORBIDDEN=true",
        "CLIENT_DATABASE_SELECTION_FORBIDDEN=true",
        "deployment_topology_v1.json",
        "deployment_gap_matrix_v1.json",
    ):
        if marker not in architecture_zh:
            _fail(errors, f"Chinese architecture is missing marker: {marker}")
    for marker in (
        "DEPLOYMENT_MODEL=PLATFORM_CONTROL_PLANE_PLUS_TENANT_RUNTIME",
        "deployment_topology_v1.json",
        "deployment_gap_matrix_v1.json",
    ):
        if marker not in architecture_en:
            _fail(errors, f"English architecture is missing marker: {marker}")

    if topology.get("schema_version") != "deployment_topology.v1":
        _fail(errors, "topology schema_version is invalid")
    if topology.get("topology_state") != "target":
        _fail(errors, "topology_state must be target")
    if topology.get("deployment_model") != "platform_control_plane_plus_tenant_runtime":
        _fail(errors, "deployment_model is invalid")

    authorities = topology.get("authorities") or {}
    for name, reference in authorities.items():
        if not isinstance(reference, str) or not (root / reference).is_file():
            _fail(errors, f"topology authority is missing: {name}={reference}")

    for key, config in (topology.get("identity_model") or {}).items():
        if not isinstance(config, dict):
            _fail(errors, f"identity_model.{key} must be an object")
            continue
        pattern = config.get("pattern")
        if pattern:
            try:
                re.compile(pattern)
            except re.error as exc:
                _fail(errors, f"identity_model.{key} pattern is invalid: {exc}")

    artifacts = topology.get("release_artifacts") or {}
    odoo = artifacts.get("odoo_runtime_image") or {}
    if odoo.get("requires_digest") is not True:
        _fail(errors, "Odoo runtime must require an immutable digest")
    if odoo.get("production_source_mount_allowed") is not False:
        _fail(errors, "production Odoo must not allow a source mount")

    frontend = artifacts.get("frontend") or {}
    if frontend.get("database_name_in_bundle_allowed") is not False:
        _fail(errors, "frontend bundle must remain database-neutral")
    if frontend.get("shared_by_tenants") is not True:
        _fail(errors, "frontend artifact must be shareable by tenants")

    industry = artifacts.get("industry_capability") or {}
    if industry.get("database_name") is not None:
        _fail(errors, "industry capability must not declare a database")
    if industry.get("transaction_database_allowed") is not False:
        _fail(errors, "industry transaction database must be forbidden")

    runtimes = topology.get("runtimes") or []
    platform = _find_item(runtimes, "kind", "platform_control")
    tenant = _find_item(runtimes, "kind", "tenant_template")
    if not platform:
        _fail(errors, "topology must contain one platform_control runtime")
    if not tenant:
        _fail(errors, "topology must contain one tenant_template runtime")
    if any(runtime.get("kind") == "industry_database" for runtime in runtimes):
        _fail(errors, "industry_database runtime is forbidden")

    if platform:
        database = platform.get("database") or {}
        if database.get("independent") is not True:
            _fail(errors, "platform control database must be independent")
        if database.get("business_data_allowed") is not False:
            _fail(errors, "platform control database must not allow business data")
        if database.get("exact_filter") != "^sc_platform_control$":
            _fail(errors, "platform control exact filter is invalid")
        storage = platform.get("storage") or {}
        for key in ("filestore", "sessions", "tmp", "logs", "redis", "backup"):
            if (storage.get(key) or {}).get("independent") is not True:
                _fail(errors, f"platform storage {key} must be independent")

    if tenant:
        database = tenant.get("database") or {}
        if database.get("independent") is not True:
            _fail(errors, "tenant database must be independent")
        if database.get("shared_between_customers") is not False:
            _fail(errors, "tenant database cannot be shared between customers")
        if database.get("cross_tenant_reference_allowed") is not False:
            _fail(errors, "cross-tenant database references are forbidden")
        storage = tenant.get("storage") or {}
        for key in ("filestore", "sessions", "tmp", "logs", "redis", "backup"):
            if (storage.get(key) or {}).get("independent") is not True:
                _fail(errors, f"tenant storage {key} must be independent")
        if "${TENANT_ID}" not in json.dumps(tenant, sort_keys=True):
            _fail(errors, "tenant template must bind TENANT_ID")

    routes = topology.get("routes") or {}
    if routes.get("dynamic_tenant_upstreams") is not True:
        _fail(errors, "routes must support dynamic tenant upstreams")
    if routes.get("route_version_required") is not True:
        _fail(errors, "routes must require route_version")
    hint = routes.get("client_database_hint") or {}
    if hint.get("action") != "reject" or hint.get("status") != 409:
        _fail(errors, "client database hints must be rejected with 409")
    route_entries = routes.get("entries") or []
    aliases: set[str] = set()
    namespace_ids: set[str] = set()
    for entry in route_entries:
        alias = str(entry.get("alias") or "")
        namespace_id = str(entry.get("namespace_id") or "")
        if not alias:
            _fail(errors, "route entry alias is required")
        if alias in aliases:
            _fail(errors, f"route alias is duplicated: {alias}")
        aliases.add(alias)
        if not namespace_id:
            _fail(errors, "route entry namespace_id is required")
        if namespace_id in namespace_ids:
            _fail(errors, f"route namespace_id is duplicated: {namespace_id}")
        namespace_ids.add(namespace_id)
        if not entry.get("upstream"):
            _fail(errors, f"route entry {alias or '<unset>'} upstream is required")
    if not any(entry.get("namespace_id") == "ns_platform_prod" for entry in route_entries):
        _fail(errors, "platform route entry is missing")
    if not any(entry.get("namespace_id") == "${NAMESPACE_ID}" for entry in route_entries):
        _fail(errors, "tenant route template is missing")

    networks = topology.get("networks") or []
    public = _find_item(networks, "network_id", "public-entry") or {}
    if public.get("public") is not True:
        _fail(errors, "public-entry network must be public")
    if "platform-postgres" in (public.get("members") or []):
        _fail(errors, "platform PostgreSQL cannot join the public entry network")
    for network in networks:
        if network.get("network_id", "").startswith("tenant-private") and network.get("public") is not False:
            _fail(errors, "tenant private network must not be public")

    backup = topology.get("backup_model") or {}
    if backup.get("database_and_filestore_paired") is not True:
        _fail(errors, "database and filestore backups must be paired")
    if backup.get("database_only_backup_is_recovery_point") is not False:
        _fail(errors, "database-only backup cannot be a recovery point")

    protocol = topology.get("control_protocol") or {}
    if protocol.get("cross_database_orm_business_access_allowed") is not False:
        _fail(errors, "cross-database ORM business access must be forbidden")
    if protocol.get("business_payload_in_control_database_allowed") is not False:
        _fail(errors, "business payloads in the control database must be forbidden")

    invariants = {item.get("id"): item.get("value") for item in topology.get("invariants") or []}
    for invariant in (
        "platform_control_database_independent",
        "tenant_database_per_company",
        "industry_has_no_database",
        "tenant_storage_independent",
        "route_from_declared_namespace_only",
        "no_cross_database_business_read",
        "paired_recovery_point_required",
        "immutable_release_identity",
        "tenant_release_descriptor_required",
        "frontend_database_neutral",
        "lifecycle_state_matches_runtime",
        "missing_release_snapshot_fails_closed",
    ):
        if invariants.get(invariant) is not True:
            _fail(errors, f"required invariant is not true: {invariant}")

    if gaps.get("schema_version") != "deployment_gap_matrix.v1":
        _fail(errors, "gap matrix schema_version is invalid")
    if gaps.get("architecture") != "docs/ops/deployment_architecture_v1.md":
        _fail(errors, "gap matrix architecture authority is invalid")
    if gaps.get("topology") != "docs/ops/deployment_topology_v1.json":
        _fail(errors, "gap matrix topology authority is invalid")
    if tuple(gaps.get("priorities") or ()) != PRIORITIES:
        _fail(errors, "gap priorities must be P0, P1, P2")
    observed = gaps.get("observed_sources") or {}
    if not FULL_SHA.fullmatch(str(observed.get("repository_main") or "")):
        _fail(errors, "observed repository_main must be a full SHA")

    gap_items = gaps.get("gaps") or []
    ids: set[str] = set()
    priority_counts = {priority: 0 for priority in PRIORITIES}
    for gap in gap_items:
        gap_id = str(gap.get("id") or "")
        if not re.fullmatch(r"DEP-[0-9]{3}", gap_id):
            _fail(errors, f"gap id is invalid: {gap_id}")
        if gap_id in ids:
            _fail(errors, f"gap id is duplicated: {gap_id}")
        ids.add(gap_id)
        priority = gap.get("priority")
        if priority not in PRIORITIES:
            _fail(errors, f"{gap_id}: priority is invalid")
        else:
            priority_counts[priority] += 1
        if gap.get("status") not in SAFE_STATUSES:
            _fail(errors, f"{gap_id}: status is invalid")
        for field in (
            "title",
            "owner_layer",
            "current_evidence",
            "target_requirement",
            "target_invariant",
            "verification",
            "release_gate",
        ):
            if not gap.get(field):
                _fail(errors, f"{gap_id}: missing {field}")
        if gap.get("target_invariant") not in invariants:
            _fail(errors, f"{gap_id}: target_invariant is undeclared")
        if priority == "P0" and gap.get("release_gate") != "first_production_release":
            _fail(errors, f"{gap_id}: P0 must block first_production_release")
        _validate_file_references(root, [gap], "current_evidence", errors)
    if not gap_items:
        _fail(errors, "gap matrix must contain gaps")
    if priority_counts["P0"] == 0:
        _fail(errors, "gap matrix must explicitly track P0 release blockers")

    if errors:
        raise ContractError("; ".join(errors))
    return {
        "runtime_count": len(runtimes),
        "route_count": len(route_entries),
        "gap_count": len(gap_items),
        "p0_count": priority_counts["P0"],
        "p1_count": priority_counts["P1"],
        "p2_count": priority_counts["P2"],
    }


def load_and_validate(root: Path = ROOT) -> dict:
    try:
        architecture_zh = (root / "docs/ops/deployment_architecture_v1.md").read_text(encoding="utf-8")
        architecture_en = (root / "docs/ops/deployment_architecture_v1.en.md").read_text(encoding="utf-8")
        topology = json.loads((root / "docs/ops/deployment_topology_v1.json").read_text(encoding="utf-8"))
        gaps = json.loads((root / "docs/ops/deployment_gap_matrix_v1.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"deployment architecture payload is unavailable or invalid: {exc}") from exc
    if not isinstance(topology, dict) or not isinstance(gaps, dict):
        raise ContractError("deployment architecture payloads must be JSON objects")
    return validate_payloads(root, architecture_zh, architecture_en, topology, gaps)


def main() -> int:
    try:
        result = load_and_validate()
    except ContractError as exc:
        raise SystemExit(f"[deployment.architecture.contract] BLOCKED: {exc}") from exc
    print(
        "[deployment.architecture.contract] PASS "
        f"runtimes={result['runtime_count']} routes={result['route_count']} "
        f"gaps={result['gap_count']} p0={result['p0_count']} "
        f"p1={result['p1_count']} p2={result['p2_count']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
