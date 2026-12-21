#!/usr/bin/env python3
"""Build a daily runtime entry from active platform namespace facts.

The tracked entry is the bootstrap/serving declaration. It never carries a
customer identity. This entry reads the platform namespace projection and the
managed daily-duty bindings, then writes an ignored runtime entry whose routes
are derived only from active namespace identities and exact duty upstreams.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import daily_runtime_duty_payload as duty_runtime
from scripts.release import production_route_manifest as route_manifest


PROJECTION_SCHEMA = route_manifest.NAMESPACE_SCHEMA_VERSION
MARKER = "DAILY_RUNTIME_NAMESPACE_PROJECTION="
PLATFORM_DUTY = "platform_control"
COMPOSE_PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class RouteEntryError(RuntimeError):
    pass


def _digest(value) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def projection_rows(projection: dict, environment_id: str) -> list[dict]:
    if not isinstance(projection, dict) or set(projection) != {
        "schema_version",
        "environment_id",
        "namespaces",
    }:
        raise RouteEntryError("namespace projection field set is invalid")
    if projection.get("schema_version") != PROJECTION_SCHEMA:
        raise RouteEntryError("namespace projection schema is invalid")
    if projection.get("environment_id") != environment_id:
        raise RouteEntryError("namespace projection environment mismatch")
    rows = projection.get("namespaces")
    if not isinstance(rows, list) or not rows:
        raise RouteEntryError("namespace projection carries no namespaces")
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {
            "namespace_id",
            "alias",
            "alias_kind",
            "audience",
            "lifecycle_state",
            "duty_key",
            "tenant_key",
        }:
            raise RouteEntryError("namespace projection row %d is invalid" % index)
    return rows


def validate_projection(projection: dict, environment_id: str) -> list[dict]:
    rows = projection_rows(projection, environment_id)
    active = [copy.deepcopy(row) for row in rows if row.get("lifecycle_state") == "active"]
    if not active:
        raise RouteEntryError("namespace projection carries no active namespace")
    return active


def runtime_upstream(duty: dict, serving_duty: str) -> str:
    if duty.get("duty") == serving_duty:
        return "odoo:8069"
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    if not project:
        raise RouteEntryError("duty %s carries no compose project" % duty.get("duty"))
    return "%s-nginx-1:80" % project


def normalize_entry(base_entry: dict, declaration: dict, projection: dict,
                    *, environment_id: str) -> tuple[dict, dict]:
    active = validate_projection(projection, environment_id)
    duties = {
        str(duty.get("duty") or ""): duty
        for duty in declaration.get("duties") or []
        if isinstance(duty, dict)
    }
    serving = str((base_entry.get("public_entry") or {}).get("serving_duty") or "")
    if serving not in duties:
        raise RouteEntryError("entry serving duty is not declared")

    namespaces = []
    bindings = []
    seen_duties = set()
    for namespace in sorted(active, key=lambda row: row["alias"]):
        duty_name = str(namespace.get("duty_key") or "")
        duty = duties.get(duty_name)
        if duty is None:
            raise RouteEntryError("active namespace names undeclared duty: %s" % duty_name)
        if duty_name in seen_duties:
            raise RouteEntryError("multiple active namespaces name one duty: %s" % duty_name)
        expected_tenant = str(duty.get("tenant_key") or "")
        if str(namespace.get("tenant_key") or "") != expected_tenant:
            raise RouteEntryError("namespace tenant key disagrees with duty: %s" % duty_name)
        if namespace.get("audience") == "platform-admin":
            if expected_tenant:
                raise RouteEntryError("platform namespace unexpectedly carries a tenant key")
        elif namespace.get("audience") != "tenant":
            raise RouteEntryError("namespace audience is invalid: %s" % duty_name)
        seen_duties.add(duty_name)
        row = copy.deepcopy(namespace)
        row["database"] = str(duty.get("database") or "")
        namespaces.append(row)
        bindings.append({
            "duty_key": duty_name,
            "upstream": runtime_upstream(duty, serving),
            "tenant_id": expected_tenant,
        })

    if PLATFORM_DUTY not in seen_duties:
        raise RouteEntryError("active platform namespace is required")
    # The gateway container can serve the platform and other tenants while the
    # tenant it is co-located with is deliberately offline.
    if serving not in seen_duties:
        candidates = [row for row in projection_rows(projection, environment_id)
                      if row["duty_key"] == serving]
        if len(candidates) != 1:
            raise RouteEntryError("serving duty must have one registered namespace")
        namespace = candidates[0]
        duty = duties[serving]
        if namespace["audience"] != "tenant" or namespace["tenant_key"] != duty.get("tenant_key"):
            raise RouteEntryError("serving namespace tenant identity does not match its duty")
        namespaces.append({**namespace, "database": str(duty["database"])})

    route_version = "daily-" + _digest({
        "environment_id": environment_id,
        "namespaces": namespaces,
        "bindings": bindings,
    })[:16]
    control_namespaces = [
        {
            key: value
            for key, value in row.items()
            if key != "database"
        }
        for row in namespaces
    ]
    public_manifest = route_manifest.compose_manifest(
        {
            "schema_version": route_manifest.NAMESPACE_SCHEMA_VERSION,
            "environment_id": environment_id,
            "namespaces": control_namespaces,
        },
        {
            "schema_version": route_manifest.BINDING_SCHEMA_VERSION,
            "environment_id": environment_id,
            "bindings": bindings,
        },
        environment_id=environment_id,
        route_version=route_version,
    )
    manifest_by_namespace = {
        row["namespace_id"]: row for row in public_manifest["entries"]
    }
    namespace_by_duty = {row["duty_key"]: row for row in namespaces}
    routes = []
    for duty_name, namespace in namespace_by_duty.items():
        duty = duties[duty_name]
        entry_row = manifest_by_namespace.get(namespace["namespace_id"])
        routes.append({
            "database": duty["database"],
            "duty": duty_name,
            "upstream": entry_row["upstream"] if entry_row else runtime_upstream(duty, serving),
            "default": duty_name == serving,
        })
    routes.sort(key=lambda row: (not row["default"], row["duty"]))

    entry = copy.deepcopy(base_entry)
    entry["routes"] = routes
    if serving not in seen_duties:
        entry["public_entry"]["root_path_redirect_location"] = "/platform-admin/"
    namespace_routes = copy.deepcopy(entry.get("namespace_routes") or {})
    namespace_routes["namespaces"] = [
        {
            "alias": row["alias"],
            "namespace_id": row["namespace_id"],
            "database": row["database"],
            "duty": row["duty_key"],
            "alias_kind": row["alias_kind"],
            "audience": row["audience"],
            "lifecycle_state": row["lifecycle_state"],
            "tenant_key": row["tenant_key"],
        }
        for row in sorted(namespaces, key=lambda item: item["alias"])
    ]
    entry["namespace_routes"] = namespace_routes
    return entry, {
        "schema_version": PROJECTION_SCHEMA,
        "environment_id": environment_id,
        "route_version": route_version,
        "route_checksum": route_manifest.checksum(public_manifest),
        "public_manifest": public_manifest,
        "upstream_bindings": bindings,
    }


def projection_script() -> str:
    return """
import json
rows = [
    row.deployment_projection()
    for row in env["sc.platform.namespace"].sudo().search([], order="namespace_id")
]
print("%s" + json.dumps(rows, ensure_ascii=False, sort_keys=True))
""" % MARKER


def projection_command(platform: dict) -> tuple[str, str, str]:
    cluster = platform.get("cluster") or {}
    project = str(cluster.get("compose_project") or "")
    database = str(platform.get("database") or "")
    if not COMPOSE_PROJECT.fullmatch(project):
        raise RouteEntryError("platform control compose project is invalid")
    if not database:
        raise RouteEntryError("platform control database is incomplete")
    container = "%s-odoo-1" % project
    remote = (
        "docker exec -i %s %s shell -c %s -d %s --no-http --log-level=error"
        % (
            shlex.quote(container),
            shlex.quote(duty_runtime.APPLICATION_ENTRY),
            shlex.quote(duty_runtime.ODOO_CONF),
            shlex.quote(database),
        )
    )
    return container, database, remote


def fetch_projection(ssh_host: str, declaration_path: Path, environment_id: str) -> dict:
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    platform = next(
        (
            duty for duty in declaration.get("duties") or []
            if duty.get("data_purpose") == PLATFORM_DUTY
        ),
        None,
    )
    if not isinstance(platform, dict):
        raise RouteEntryError("platform control duty is not declared")
    _container, _database, remote = projection_command(platform)
    result = subprocess.run(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            ssh_host,
            remote,
        ],
        input=projection_script(),
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RouteEntryError(
            "platform namespace projection failed: %s"
            % ((result.stderr or result.stdout or "").strip()[:600],)
        )
    for line in reversed((result.stdout or "").splitlines()):
        if line.startswith(MARKER):
            try:
                namespaces = json.loads(line[len(MARKER):])
            except json.JSONDecodeError as exc:
                raise RouteEntryError("namespace projection is not JSON: %s" % exc) from exc
            if not isinstance(namespaces, list):
                raise RouteEntryError("namespace projection rows are not a list")
            return {
                "schema_version": PROJECTION_SCHEMA,
                "environment_id": environment_id,
                "namespaces": namespaces,
            }
    raise RouteEntryError("platform namespace projection emitted no report")


def load_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RouteEntryError("cannot read %s: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise RouteEntryError("%s must contain a JSON object" % path)
    return payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".incomplete")
    staged.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    staged.replace(path)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument("--base-entry", type=Path, required=True)
    parser.add_argument("--environment-id", required=True)
    parser.add_argument("--projection", type=Path)
    parser.add_argument("--projection-output", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        declaration = duty_identity.load_declaration(
            options.declaration,
            instances_reader=duty_identity.ssh_instances_reader(options.ssh_host),
        )
        projection = (
            load_json(options.projection)
            if options.projection
            else fetch_projection(
                options.ssh_host,
                options.declaration,
                options.environment_id,
            )
        )
        if options.projection_output:
            write_json(options.projection_output, projection)
        base_entry = load_json(options.base_entry)
        entry, route_facts = normalize_entry(
            base_entry,
            declaration,
            projection,
            environment_id=options.environment_id,
        )
        write_json(options.output, entry)
        report = {
            "schema_version": "daily_runtime_namespace_route_entry.v1",
            "status": "PASS",
            "environment_id": options.environment_id,
            "projection_digest": _digest(projection),
            "entry_digest": _digest(entry),
            "route_version": route_facts["route_version"],
            "route_checksum": route_facts["route_checksum"],
            "output": str(options.output),
            "active_aliases": sorted(
                row["alias"] for row in route_facts["public_manifest"]["entries"]
            ),
            "upstream_bindings": route_facts["upstream_bindings"],
        }
        write_json(options.report, report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except (RouteEntryError, duty_identity.DutyIdentityError, route_manifest.RouteManifestError) as exc:
        print("[daily.runtime.namespace.route_entry] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
