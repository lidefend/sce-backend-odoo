#!/usr/bin/env python3
"""Bind a registered customer namespace into its declared daily tenant."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import daily_runtime_duty_payload as duty_runtime
from scripts.ops import daily_runtime_namespace_route_entry as projection_entry


MARKER = "DAILY_RUNTIME_TENANT_NAMESPACE="
CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_TENANT_NAMESPACE"
CONFIRM_VALUE = "PROJECT_ACTIVE_TENANT_NAMESPACE"
ENVIRONMENT_ROLE = "customer_production"
COMPOSE_PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
NAMESPACE_ID = re.compile(r"^ns_[0-9a-f]{12}$")


class TenantNamespaceProjectionError(RuntimeError):
    pass


def resolve_duty(declaration: dict, duty_name: str) -> dict:
    duty = next(
        (
            row for row in declaration.get("duties") or []
            if isinstance(row, dict) and row.get("duty") == duty_name
        ),
        None,
    )
    if not isinstance(duty, dict):
        raise TenantNamespaceProjectionError("duty is not declared: %s" % duty_name)
    if duty.get("data_purpose") != "customer":
        raise TenantNamespaceProjectionError("only a customer duty can be projected")
    if not str(duty.get("database") or "").strip():
        raise TenantNamespaceProjectionError("customer duty has no database")
    if not str(duty.get("tenant_key") or "").strip():
        raise TenantNamespaceProjectionError("customer duty has no tenant key")
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    services = (duty.get("stack") or {}).get("services") or []
    if not COMPOSE_PROJECT.fullmatch(project) or "odoo" not in services:
        raise TenantNamespaceProjectionError(
            "customer duty has no valid Odoo compose project"
        )
    return duty


def selected_namespace(projection: dict, duty: dict) -> dict:
    projected = projection_entry.projection_rows(
        projection,
        str(projection.get("environment_id") or ""),
    )
    duty_name = str(duty.get("duty") or "")
    rows = [row for row in projected if row.get("duty_key") == duty_name]
    if len(rows) != 1:
        raise TenantNamespaceProjectionError(
            "customer duty must have exactly one namespace: %s" % duty_name
        )
    namespace = rows[0]
    if namespace.get("lifecycle_state") not in ("declared", "provisioned", "active"):
        raise TenantNamespaceProjectionError(
            "customer namespace is outside the opening and active lifecycle: %s" % duty_name
        )
    expected_tenant = str(duty.get("tenant_key") or "")
    if namespace.get("tenant_key") != expected_tenant:
        raise TenantNamespaceProjectionError("namespace tenant key disagrees with duty")
    if namespace.get("audience") != "tenant":
        raise TenantNamespaceProjectionError("customer namespace audience is not tenant")
    if namespace.get("alias_kind") != "path":
        raise TenantNamespaceProjectionError("customer namespace alias kind is not path")
    if not NAMESPACE_ID.fullmatch(str(namespace.get("namespace_id") or "")):
        raise TenantNamespaceProjectionError("customer namespace identity is invalid")
    return dict(namespace)


def contract_for(duty: dict, namespace: dict) -> dict:
    return {
        "database": str(duty["database"]),
        "duty": str(duty["duty"]),
        "tenant_key": str(duty["tenant_key"]),
        "environment_role": ENVIRONMENT_ROLE,
        "namespace": {
            key: namespace[key]
            for key in (
                "namespace_id",
                "alias",
                "alias_kind",
                "audience",
                "lifecycle_state",
                "duty_key",
                "tenant_key",
            )
        },
    }


def remote_script(operation: str, contract: dict) -> str:
    return """
import json
import os
from odoo.addons.smart_core.security import data_space_provisioning as provisioning

contract = json.loads(%s)
operation = %s
expected = contract["namespace"]
database = env.cr.dbname
if database != contract["database"]:
    raise RuntimeError("TPNP_DATABASE_TARGET_MISMATCH")

Namespace = env["sc.platform.namespace"].sudo().with_context(
    sc_platform_namespace_managed=True
)
Alias = env["sc.platform.namespace.alias"].sudo()
params = env["ir.config_parameter"].sudo()

def fail(code):
    raise RuntimeError(code)

def state():
    rows = Namespace.with_context(active_test=False).search(
        [("namespace_id", "=", expected["namespace_id"])]
    )
    by_database = Namespace.with_context(active_test=False).search(
        [("database_name", "=", database)]
    )
    aliases = Alias.with_context(active_test=False).search(
        [
            ("alias", "=", expected["alias"]),
            ("alias_kind", "=", "path"),
            ("retired_at", "=", False),
        ]
    )
    return rows, by_database, aliases

rows, by_database, aliases = state()
if len(rows) > 1 or len(by_database) > 1:
    fail("TPNP_NAMESPACE_NOT_UNIQUE")
if rows and by_database and rows != by_database:
    fail("TPNP_DATABASE_BINDS_ANOTHER_NAMESPACE")
if len(aliases) > 1:
    fail("TPNP_ALIAS_NOT_UNIQUE")
if aliases and aliases.namespace_id.namespace_id != expected["namespace_id"]:
    fail("TPNP_ALIAS_BINDS_ANOTHER_NAMESPACE")

changed = False
if operation == "apply":
    values = {
        "namespace_id": expected["namespace_id"],
        "display_name": expected["alias"],
        "lifecycle_state": expected["lifecycle_state"],
        "database_name": database,
        "duty_key": expected["duty_key"],
        "tenant_key": expected["tenant_key"],
        "audience": expected["audience"],
    }
    namespace = rows or by_database
    if namespace:
        previous_stages = {
            "declared": {"declared"},
            "provisioned": {"declared", "provisioned"},
        }
        permitted = previous_stages.get(expected["lifecycle_state"])
        if permitted is not None and namespace.lifecycle_state not in permitted:
            fail("TPNP_STALE_PREOPENING_PROJECTION")
        immutable = {
            "namespace_id": namespace.namespace_id,
            "database_name": namespace.database_name,
            "duty_key": namespace.duty_key,
            "tenant_key": namespace.tenant_key,
            "audience": namespace.audience,
        }
        for key, observed in immutable.items():
            if observed != values[key]:
                fail("TPNP_LOCAL_NAMESPACE_IDENTITY_MISMATCH:%%s" %% key)
        write_values = {
            key: values[key]
            for key in ("display_name", "lifecycle_state")
            if getattr(namespace, key) != values[key]
        }
        if write_values:
            namespace.write(write_values)
            changed = True
    else:
        namespace = Namespace.create(values)
        changed = True
    if not aliases:
        Alias.create({
            "alias": expected["alias"],
            "alias_kind": "path",
            "namespace_id": namespace.id,
            "is_primary": True,
        })
        changed = True
    elif not aliases.is_primary:
        aliases.write({"is_primary": True})
        changed = True
    if provisioning.environment_role(env) != contract["environment_role"]:
        provisioning.declare_environment_role(env, contract["environment_role"])
        changed = True
    if params.get_param("sc.tenant.bound_tenant_key", "") != contract["tenant_key"]:
        params.set_param("sc.tenant.bound_tenant_key", contract["tenant_key"])
        changed = True
    if changed:
        env.cr.commit()

rows, by_database, aliases = state()
if len(rows) != 1 or rows != by_database:
    fail("TPNP_NAMESPACE_READBACK_MISMATCH")
namespace = rows
if len(aliases) != 1 or aliases.namespace_id != namespace or not aliases.is_primary:
    fail("TPNP_ALIAS_READBACK_MISMATCH")
observed = {
    "namespace_id": namespace.namespace_id,
    "alias": aliases.alias,
    "alias_kind": aliases.alias_kind,
    "audience": namespace.audience,
    "lifecycle_state": namespace.lifecycle_state,
    "duty_key": namespace.duty_key,
    "tenant_key": namespace.tenant_key,
}
for key, value in expected.items():
    if observed.get(key) != value:
        fail("TPNP_NAMESPACE_READBACK_FIELD:%%s" %% key)
if provisioning.environment_role(env) != contract["environment_role"]:
    fail("TPNP_ENVIRONMENT_ROLE_READBACK_MISMATCH")
if params.get_param("sc.tenant.bound_tenant_key", "") != contract["tenant_key"]:
    fail("TPNP_TENANT_KEY_READBACK_MISMATCH")
print(%s + json.dumps({
    "ok": True,
    "status": "passed",
    "operation": operation,
    "database": database,
    "changed": changed,
    "namespace": observed,
    "environment_role": provisioning.environment_role(env),
    "bound_tenant_key": params.get_param("sc.tenant.bound_tenant_key", ""),
}, ensure_ascii=False, sort_keys=True))
""" % (
        repr(json.dumps(contract, ensure_ascii=False, sort_keys=True)),
        repr(operation),
        repr(MARKER),
    )


def target_identity(duty: dict) -> tuple[str, str]:
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    database = str(duty.get("database") or "")
    if not COMPOSE_PROJECT.fullmatch(project) or not database:
        raise TenantNamespaceProjectionError("customer duty target identity is invalid")
    return "%s-odoo-1" % project, database


def remote_command(container: str, database: str) -> str:
    args = [
        "docker",
        "exec",
        "-i",
        container,
        duty_runtime.APPLICATION_ENTRY,
        "shell",
        "-c",
        duty_runtime.ODOO_CONF,
        "-d",
        database,
        "--no-http",
        "--workers=0",
        "--max-cron-threads=0",
        "--log-level=error",
    ]
    return " ".join(shlex.quote(value) for value in args)


def validate_receipt(payload: dict, contract: dict, operation: str) -> None:
    if not isinstance(payload, dict):
        raise TenantNamespaceProjectionError("namespace projection emitted no receipt")
    if payload.get("ok") is not True or payload.get("status") != "passed":
        raise TenantNamespaceProjectionError("namespace projection was not successful")
    if payload.get("operation") != operation:
        raise TenantNamespaceProjectionError("receipt names another operation")
    if payload.get("database") != contract["database"]:
        raise TenantNamespaceProjectionError("receipt names another database")
    if payload.get("namespace") != contract["namespace"]:
        raise TenantNamespaceProjectionError("receipt namespace disagrees with the request")
    if payload.get("environment_role") != contract["environment_role"]:
        raise TenantNamespaceProjectionError("receipt environment role is invalid")
    if payload.get("bound_tenant_key") != contract["tenant_key"]:
        raise TenantNamespaceProjectionError("receipt tenant key is invalid")


def execute(
    *,
    ssh_host: str,
    declaration_path: Path,
    duty_name: str,
    environment_id: str,
    operation: str,
) -> dict:
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    duty = resolve_duty(declaration, duty_name)
    projection = projection_entry.fetch_projection(
        ssh_host,
        declaration_path,
        environment_id,
    )
    namespace = selected_namespace(projection, duty)
    contract = contract_for(duty, namespace)
    container, database = target_identity(duty)
    command = remote_command(container, database)
    script = remote_script(operation, contract)
    result = subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            ssh_host,
            command,
        ],
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise TenantNamespaceProjectionError(
            "tenant namespace projection failed: %s"
            % ((result.stderr or result.stdout or "").strip()[-1200:],)
        )
    payload = None
    for line in reversed((result.stdout or "").splitlines()):
        if line.startswith(MARKER):
            try:
                payload = json.loads(line[len(MARKER):])
            except json.JSONDecodeError as exc:
                raise TenantNamespaceProjectionError(
                    "tenant namespace projection receipt is not JSON: %s" % exc
                ) from exc
            break
    validate_receipt(payload, contract, operation)
    return {
        "schema_version": "daily_runtime_tenant_namespace_projection.v1",
        "status": "PASS",
        "ssh_host": ssh_host,
        "operation": operation,
        "duty": duty_name,
        "database": database,
        "target_container": container,
        "environment_id": environment_id,
        "execution_id": uuid.uuid4().hex,
        "projection_digest": hashlib.sha256(
            json.dumps(projection, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "source_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "receipt": payload,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument("--duty", required=True)
    parser.add_argument("--environment-id", required=True)
    parser.add_argument("--operation", choices=("readback", "apply"), required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        if options.operation == "apply":
            if os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
                raise TenantNamespaceProjectionError(
                    "%s must equal %s" % (CONFIRM_ENV, CONFIRM_VALUE)
                )
        report = execute(
            ssh_host=options.ssh_host,
            declaration_path=options.declaration,
            duty_name=options.duty,
            environment_id=options.environment_id,
            operation=options.operation,
        )
        options.evidence.parent.mkdir(parents=True, exist_ok=True)
        staged = options.evidence.with_name(options.evidence.name + ".incomplete")
        staged.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staged.replace(options.evidence)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except (
        TenantNamespaceProjectionError,
        duty_identity.DutyIdentityError,
        projection_entry.RouteEntryError,
    ) as exc:
        print("[daily.runtime.namespace.projection] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
