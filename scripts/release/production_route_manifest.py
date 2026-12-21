#!/usr/bin/env python3
"""Validate and render the production multi-tenant route projection."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path


SCHEMA_VERSION = "production_route_manifest.v1"
NAMESPACE_SCHEMA_VERSION = "platform_namespace_projection.v1"
BINDING_SCHEMA_VERSION = "production_route_upstream_bindings.v1"
NAMESPACE_ID = re.compile(r"^ns_[0-9a-f]{12}$")
# Tenant keys are the platform-registration and duty-registration identity.
# They predate the route projection and are not required to carry a synthetic
# ``ten_`` prefix (the seeded demo identity is ``sc-demo-main``). Keep the
# character and length boundary shared by those registries instead of inventing
# a second tenant identity for routing.
TENANT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{2,62}$")
ALIAS = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
ENVIRONMENT = re.compile(r"^[a-z][a-z0-9_-]{1,62}$")
ROUTE_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,127}$")
UPSTREAM = re.compile(r"^[a-z0-9][a-z0-9_.-]*:[0-9]{1,5}$")
PLATFORM_PREFIX = "/platform-admin"
TENANT_PREFIX = "/t"
DB_KEYS = {"database", "database_name", "db_name", "odoo_db", "target_db", "dbfilter"}
TOP_LEVEL_KEYS = {
    "schema_version",
    "environment_id",
    "route_version",
    "entries",
    "client_database_hint",
    "unknown_namespace",
    "missing_namespace",
}
ENTRY_KEYS = {"kind", "namespace_id", "alias", "path_prefix", "audience", "upstream"}
NAMESPACE_KEYS = {
    "namespace_id",
    "alias",
    "alias_kind",
    "audience",
    "lifecycle_state",
    "duty_key",
    "tenant_key",
}
BINDING_KEYS = {"duty_key", "upstream", "tenant_id"}


class RouteManifestError(ValueError):
    pass


def _walk_for_database_keys(value, path="manifest"):
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in DB_KEYS:
                raise RouteManifestError(
                    f"physical database identity is forbidden in route manifest: {path}.{key}"
                )
            _walk_for_database_keys(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _walk_for_database_keys(child, f"{path}[{index}]")


def checksum(manifest: dict) -> str:
    payload = {
        "environment_id": manifest["environment_id"],
        "route_version": manifest["route_version"],
        "entries": sorted(
            (
                {
                    "kind": item["kind"],
                    "tenant_id": item.get("tenant_id", ""),
                    "namespace_id": item["namespace_id"],
                    "alias": item["alias"],
                    "path_prefix": item["path_prefix"],
                    "audience": item["audience"],
                    "upstream": item["upstream"],
                }
                for item in manifest["entries"]
            ),
            key=lambda item: item["alias"],
        ),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_manifest(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RouteManifestError(f"route manifest is unavailable or invalid: {exc}") from exc
    if not isinstance(payload, dict):
        raise RouteManifestError("route manifest must be a JSON object")
    return payload


# Daily control can be provisioned before its first tenant or operate while all
# tenant entries are suspended. Production release manifests still require a tenant.
DAILY_CONTROL_ENVIRONMENTS = frozenset({"daily", "daily-dev"})


def compose_manifest(
    namespace_projection: dict,
    upstream_bindings: dict,
    *,
    environment_id: str,
    route_version: str,
) -> dict:
    """Join control-plane namespace facts with runtime upstream bindings."""

    _walk_for_database_keys(namespace_projection, "namespaces")
    _walk_for_database_keys(upstream_bindings, "bindings")
    if not isinstance(namespace_projection, dict) or set(namespace_projection) != {
        "schema_version",
        "environment_id",
        "namespaces",
    }:
        raise RouteManifestError("namespace projection field set is invalid")
    if namespace_projection.get("schema_version") != NAMESPACE_SCHEMA_VERSION:
        raise RouteManifestError(f"namespace schema_version must be {NAMESPACE_SCHEMA_VERSION}")
    if namespace_projection.get("environment_id") != environment_id:
        raise RouteManifestError("namespace projection environment mismatch")
    if not isinstance(upstream_bindings, dict) or set(upstream_bindings) != {
        "schema_version",
        "environment_id",
        "bindings",
    }:
        raise RouteManifestError("upstream binding field set is invalid")
    if upstream_bindings.get("schema_version") != BINDING_SCHEMA_VERSION:
        raise RouteManifestError(f"binding schema_version must be {BINDING_SCHEMA_VERSION}")
    if upstream_bindings.get("environment_id") != environment_id:
        raise RouteManifestError("upstream binding environment mismatch")

    bindings = upstream_bindings.get("bindings")
    if not isinstance(bindings, list) or not bindings:
        raise RouteManifestError("bindings must be a non-empty list")
    by_duty: dict[str, dict] = {}
    binding_upstreams: set[str] = set()
    for index, binding in enumerate(bindings):
        if not isinstance(binding, dict) or set(binding) != BINDING_KEYS:
            raise RouteManifestError(f"bindings[{index}] field set is invalid")
        duty_key = str(binding.get("duty_key") or "")
        upstream = str(binding.get("upstream") or "")
        tenant_id = str(binding.get("tenant_id") or "")
        if not re.fullmatch(r"^[a-z][a-z0-9_]{1,62}$", duty_key):
            raise RouteManifestError(f"bindings[{index}].duty_key is invalid")
        if not UPSTREAM.fullmatch(upstream) or not 1 <= int(upstream.rsplit(":", 1)[1]) <= 65535:
            raise RouteManifestError(f"bindings[{index}].upstream is invalid")
        if duty_key in by_duty:
            raise RouteManifestError(f"duplicate duty_key binding: {duty_key}")
        if upstream in binding_upstreams:
            raise RouteManifestError(f"duplicate upstream binding: {upstream}")
        if tenant_id and not TENANT_ID.fullmatch(tenant_id):
            raise RouteManifestError(f"bindings[{index}].tenant_id is invalid")
        by_duty[duty_key] = binding
        binding_upstreams.add(upstream)

    namespaces = namespace_projection.get("namespaces")
    if not isinstance(namespaces, list) or not namespaces:
        raise RouteManifestError("namespaces must be a non-empty list")
    active: list[dict] = []
    seen_namespace_ids: set[str] = set()
    seen_aliases: set[str] = set()
    seen_duties: set[str] = set()
    for index, namespace in enumerate(namespaces):
        if not isinstance(namespace, dict) or set(namespace) != NAMESPACE_KEYS:
            raise RouteManifestError(f"namespaces[{index}] field set is invalid")
        namespace_id = str(namespace.get("namespace_id") or "")
        alias = str(namespace.get("alias") or "")
        duty_key = str(namespace.get("duty_key") or "")
        audience = str(namespace.get("audience") or "")
        tenant_key = str(namespace.get("tenant_key") or "")
        if not NAMESPACE_ID.fullmatch(namespace_id) or not ALIAS.fullmatch(alias):
            raise RouteManifestError(f"namespaces[{index}] identity is invalid")
        if not re.fullmatch(r"^[a-z][a-z0-9_]{1,62}$", duty_key):
            raise RouteManifestError(f"namespaces[{index}].duty_key is invalid")
        if namespace.get("alias_kind") != "path":
            raise RouteManifestError(f"namespaces[{index}].alias_kind must be path")
        if audience not in {"platform-admin", "tenant"}:
            raise RouteManifestError(f"namespaces[{index}].audience is invalid")
        if audience == "platform-admin" and tenant_key:
            raise RouteManifestError(
                f"namespaces[{index}].platform namespace cannot carry tenant_key"
            )
        if namespace_id in seen_namespace_ids or alias in seen_aliases or duty_key in seen_duties:
            raise RouteManifestError("namespace projection contains duplicate identity")
        seen_namespace_ids.add(namespace_id)
        seen_aliases.add(alias)
        seen_duties.add(duty_key)
        if namespace.get("lifecycle_state") not in {
            "declared",
            "provisioned",
            "active",
            "suspended",
            "retired",
        }:
            raise RouteManifestError(f"namespaces[{index}].lifecycle_state is invalid")
        if namespace.get("lifecycle_state") == "active":
            active.append(namespace)
    active_duties = {str(item["duty_key"]) for item in active}
    if active_duties != set(by_duty):
        raise RouteManifestError("upstream bindings must exactly cover active namespaces")
    platform = [
        item for item in active
        if item.get("audience") == "platform-admin"
    ]
    tenants = [
        item for item in active
        if item.get("audience") == "tenant"
    ]
    if len(platform) != 1 or len(platform) + len(tenants) != len(active):
        raise RouteManifestError("exactly one active platform namespace is required")
    if not tenants and environment_id not in DAILY_CONTROL_ENVIRONMENTS:
        raise RouteManifestError("at least one active tenant namespace is required")
    platform_binding = by_duty[str(platform[0]["duty_key"])]
    if str(platform_binding.get("tenant_id") or ""):
        raise RouteManifestError("platform upstream binding cannot carry tenant_id")

    entries = []
    for namespace in active:
        alias = str(namespace["alias"])
        binding = by_duty[str(namespace["duty_key"])]
        if namespace.get("audience") == "platform-admin":
            entries.append({
                "kind": "platform_control",
                "namespace_id": namespace["namespace_id"],
                "alias": alias,
                "path_prefix": PLATFORM_PREFIX,
                "audience": "platform-admin",
                "upstream": binding["upstream"],
            })
        else:
            tenant_id = str(binding.get("tenant_id") or "")
            if not tenant_id:
                raise RouteManifestError(f"tenant binding requires tenant_id: {namespace['duty_key']}")
            tenant_key = str(namespace.get("tenant_key") or "")
            if not tenant_key:
                raise RouteManifestError(
                    f"active tenant namespace requires tenant_key: {namespace['duty_key']}"
                )
            if tenant_key != tenant_id:
                raise RouteManifestError(
                    f"tenant identity mismatch: {namespace['duty_key']}"
                )
            entries.append({
                "kind": "tenant",
                "tenant_id": tenant_id,
                "namespace_id": namespace["namespace_id"],
                "alias": alias,
                "path_prefix": f"{TENANT_PREFIX}/{alias}",
                "audience": "tenant",
                "upstream": binding["upstream"],
            })
    return validate_manifest({
        "schema_version": SCHEMA_VERSION,
        "environment_id": environment_id,
        "route_version": route_version,
        "entries": entries,
        "client_database_hint": {
            "headers": [
                "X-Odoo-Database",
                "X-Odoo-DB",
                "X-DB",
                "X-Odoo-DB-Locked",
            ],
            "query": "db",
            "action": "reject",
            "status": 409,
        },
        "unknown_namespace": {"status": 404, "code": "NS_UNKNOWN_NAMESPACE"},
        "missing_namespace": {"status": 400, "code": "NS_NAMESPACE_REQUIRED"},
    })


def validate_manifest(manifest: dict) -> dict:
    if not isinstance(manifest, dict):
        raise RouteManifestError("route manifest must be an object")
    _walk_for_database_keys(manifest)
    if set(manifest) != TOP_LEVEL_KEYS:
        raise RouteManifestError(
            "route manifest top-level fields must be exactly: "
            + ", ".join(sorted(TOP_LEVEL_KEYS))
        )
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise RouteManifestError(f"schema_version must be {SCHEMA_VERSION}")
    environment = str(manifest.get("environment_id") or "")
    if not ENVIRONMENT.fullmatch(environment):
        raise RouteManifestError("environment_id is invalid")
    route_version = str(manifest.get("route_version") or "")
    if not ROUTE_VERSION.fullmatch(route_version):
        raise RouteManifestError("route_version is invalid")

    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RouteManifestError("entries must be a non-empty list")
    aliases: set[str] = set()
    namespace_ids: set[str] = set()
    tenant_ids: set[str] = set()
    upstreams: set[str] = set()
    platform_count = 0
    tenant_count = 0
    for index, raw in enumerate(entries):
        if not isinstance(raw, dict):
            raise RouteManifestError(f"entries[{index}] must be an object")
        kind = raw.get("kind")
        expected_keys = set(ENTRY_KEYS)
        if kind == "tenant":
            expected_keys.add("tenant_id")
        if set(raw) != expected_keys:
            raise RouteManifestError(f"entries[{index}] has an invalid field set")
        namespace_id = str(raw.get("namespace_id") or "")
        alias = str(raw.get("alias") or "")
        audience = str(raw.get("audience") or "")
        upstream = str(raw.get("upstream") or "")
        path_prefix = str(raw.get("path_prefix") or "")
        if not NAMESPACE_ID.fullmatch(namespace_id):
            raise RouteManifestError(f"entries[{index}].namespace_id is invalid")
        if not ALIAS.fullmatch(alias):
            raise RouteManifestError(f"entries[{index}].alias is invalid")
        if alias in {"platform", "admin", "api", "web", "assets"} and kind != "platform_control":
            raise RouteManifestError(f"tenant alias is reserved: {alias}")
        if not UPSTREAM.fullmatch(upstream):
            raise RouteManifestError(f"entries[{index}].upstream must be host:port")
        if not 1 <= int(upstream.rsplit(":", 1)[1]) <= 65535:
            raise RouteManifestError(f"entries[{index}].upstream port is out of range")
        if namespace_id in namespace_ids:
            raise RouteManifestError(f"duplicate namespace_id: {namespace_id}")
        if alias in aliases:
            raise RouteManifestError(f"duplicate alias: {alias}")
        if upstream in upstreams:
            raise RouteManifestError(f"duplicate upstream: {upstream}")
        namespace_ids.add(namespace_id)
        aliases.add(alias)
        upstreams.add(upstream)
        if kind == "platform_control":
            platform_count += 1
            if audience != "platform-admin" or path_prefix != PLATFORM_PREFIX:
                raise RouteManifestError("platform route audience/prefix is invalid")
            if alias != "platform":
                raise RouteManifestError("platform route alias must be platform")
        elif kind == "tenant":
            tenant_count += 1
            tenant_id = str(raw.get("tenant_id") or "")
            if not TENANT_ID.fullmatch(tenant_id):
                raise RouteManifestError(f"entries[{index}].tenant_id is invalid")
            if tenant_id in tenant_ids:
                raise RouteManifestError(f"duplicate tenant_id: {tenant_id}")
            tenant_ids.add(tenant_id)
            if audience != "tenant" or path_prefix != f"{TENANT_PREFIX}/{alias}":
                raise RouteManifestError("tenant route audience/prefix is invalid")
        else:
            raise RouteManifestError(f"entries[{index}].kind is invalid")
    if platform_count != 1:
        raise RouteManifestError("exactly one platform_control route is required")
    if tenant_count < 1 and environment not in DAILY_CONTROL_ENVIRONMENTS:
        raise RouteManifestError("at least one tenant route is required")

    hint = manifest.get("client_database_hint")
    expected_headers = {
        "X-Odoo-Database",
        "X-Odoo-DB",
        "X-DB",
        "X-Odoo-DB-Locked",
    }
    if (
        not isinstance(hint, dict)
        or set(hint) != {"headers", "query", "action", "status"}
        or set(hint.get("headers") or ()) != expected_headers
        or hint.get("query") != "db"
        or hint.get("action") != "reject"
        or hint.get("status") != 409
    ):
        raise RouteManifestError("client database hint refusal contract is invalid")
    unknown = manifest.get("unknown_namespace")
    if not isinstance(unknown, dict) or unknown != {
        "status": 404,
        "code": "NS_UNKNOWN_NAMESPACE",
    }:
        raise RouteManifestError("unknown namespace refusal contract is invalid")
    missing = manifest.get("missing_namespace")
    if not isinstance(missing, dict) or missing != {
        "status": 400,
        "code": "NS_NAMESPACE_REQUIRED",
    }:
        raise RouteManifestError("missing namespace refusal contract is invalid")
    return manifest


def render_nginx_maps(manifest: dict) -> str:
    validate_manifest(manifest)
    route_checksum = checksum(manifest)
    lines = [
        "# Generated from production_route_manifest.v1; do not edit.",
        f"# route_version={manifest['route_version']}",
        f"# route_checksum={route_checksum}",
        "",
        "map $uri $sc_path_ns {",
        "  ~^/t/([a-z0-9][a-z0-9-]*)(/|$)  $1;",
        "  ~^/platform-admin(/|$)          platform;",
        "  default                         \"\";",
        "}",
        "",
        "map $sc_path_ns $sc_declared_ns {",
        "  default \"\";",
    ]
    for entry in sorted(manifest["entries"], key=lambda item: item["alias"]):
        lines.append(f'  "{entry["alias"]}" "{entry["alias"]}";')
    lines.extend(["}", "", "map $sc_path_ns $sc_proxy_upstream {", '  default "";'])
    for entry in sorted(manifest["entries"], key=lambda item: item["alias"]):
        lines.append(f'  "{entry["alias"]}" "{entry["upstream"]}";')
    lines.extend(["}", "", "map $sc_path_ns $sc_ns_audience {", "  default tenant;"])
    for entry in sorted(manifest["entries"], key=lambda item: item["alias"]):
        lines.append(f'  "{entry["alias"]}" "{entry["audience"]}";')
    lines.extend(["}", ""])
    return "\n".join(lines)


def render_identity(manifest: dict) -> dict:
    validate_manifest(manifest)
    return {
        "schema_version": "production_route_identity.v1",
        "environment_id": manifest["environment_id"],
        "route_version": manifest["route_version"],
        "route_checksum": checksum(manifest),
        "namespace_count": len(manifest["entries"]),
        "tenant_count": sum(1 for item in manifest["entries"] if item["kind"] == "tenant"),
    }


def render_outputs(manifest: dict, output_dir: Path) -> dict:
    validate_manifest(manifest)
    output_dir.mkdir(parents=True, exist_ok=True)
    map_path = output_dir / "routes.map.conf"
    identity_path = output_dir / "route-identity.json"
    map_path.write_text(render_nginx_maps(manifest), encoding="utf-8")
    identity_path.write_text(
        json.dumps(render_identity(manifest), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {
        "map_path": str(map_path),
        "identity_path": str(identity_path),
        "route_checksum": checksum(manifest),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("validate", "render", "compose"))
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--namespaces", type=Path)
    parser.add_argument("--bindings", type=Path)
    parser.add_argument("--environment-id")
    parser.add_argument("--route-version")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "compose":
            if not args.namespaces or not args.bindings or not args.environment_id or not args.route_version:
                raise RouteManifestError(
                    "compose requires --namespaces, --bindings, --environment-id and --route-version"
                )
            manifest = compose_manifest(
                load_manifest(args.namespaces),
                load_manifest(args.bindings),
                environment_id=args.environment_id,
                route_version=args.route_version,
            )
            if args.output is None:
                raise RouteManifestError("--output is required for compose")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            result = {
                "manifest_path": str(args.output),
                "route_version": manifest["route_version"],
                "route_checksum": checksum(manifest),
            }
        else:
            if args.manifest is None:
                raise RouteManifestError(f"{args.action} requires --manifest")
            manifest = validate_manifest(load_manifest(args.manifest))
        if args.action == "render":
            if args.output_dir is None:
                raise RouteManifestError("--output-dir is required for render")
            result = render_outputs(manifest, args.output_dir)
        elif args.action == "validate":
            result = {
                "route_version": manifest["route_version"],
                "route_checksum": checksum(manifest),
            }
    except RouteManifestError as exc:
        raise SystemExit(f"[production.route.manifest] BLOCKED: {exc}") from exc
    print("[production.route.manifest] PASS " + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
