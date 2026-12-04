#!/usr/bin/env python3
"""Invoke one governed platform namespace operation on the daily runtime."""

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
from scripts.ops import platform_namespace_register as namespace_entry


MARKER = "DAILY_RUNTIME_NAMESPACE_CONTROL="
CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_NAMESPACE_CONTROL"
CONFIRM_VALUE = "APPLY_GOVERNED_DAILY_RUNTIME_NAMESPACE_OPERATION"
OPERATIONS = ("bind_tenant_key", "register", "activate")
COMPOSE_PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class NamespaceControlError(RuntimeError):
    pass


def load_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NamespaceControlError("cannot read %s: %s" % (path, exc)) from exc
    if not isinstance(payload, dict):
        raise NamespaceControlError("%s must contain a JSON object" % path)
    return payload


def operation_request(
    declaration: dict,
    entry: dict,
    *,
    duty_name: str,
    operation: str,
    namespace_id: str,
    alias: str,
    display_name: str,
    reason: str,
    output: str,
) -> dict:
    if operation not in OPERATIONS:
        raise NamespaceControlError("operation is invalid")
    duty = next(
        (
            row for row in declaration.get("duties") or []
            if isinstance(row, dict) and row.get("duty") == duty_name
        ),
        None,
    )
    if not isinstance(duty, dict):
        raise NamespaceControlError("duty is not declared: %s" % duty_name)
    entry_row = next(
        (
            row
            for row in (entry.get("namespace_routes") or {}).get("namespaces") or []
            if isinstance(row, dict) and row.get("duty") == duty_name
        ),
        None,
    )
    namespace_id = str(namespace_id or (entry_row or {}).get("namespace_id") or "")
    alias = str(alias or (entry_row or {}).get("alias") or "")
    display_name = str(display_name or alias)
    audience = (
        "platform-admin"
        if duty.get("data_purpose") == "platform_control"
        else "tenant"
    )
    request = {
        namespace_entry.CONFIRM_ENV: namespace_entry.CONFIRM_VALUE,
        namespace_entry.OPERATION_ENV: operation,
        namespace_entry.CONTROL_DB_ENV: str(declaration.get("platform_admin_database") or ""),
        namespace_entry.NAMESPACE_ID_ENV: namespace_id,
        namespace_entry.ALIAS_ENV: alias,
        namespace_entry.DISPLAY_NAME_ENV: display_name,
        namespace_entry.DUTY_KEY_ENV: duty_name,
        namespace_entry.AUDIENCE_ENV: audience,
        namespace_entry.DATABASE_ENV: str(duty.get("database") or ""),
        namespace_entry.TENANT_KEY_ENV: str(duty.get("tenant_key") or ""),
        namespace_entry.REASON_ENV: reason,
        namespace_entry.OUTPUT_ENV: output,
    }
    return request


def command_identity(platform: dict) -> tuple[str, str]:
    cluster = platform.get("cluster") or {}
    project = str(cluster.get("compose_project") or "")
    database = str(platform.get("database") or "")
    if not COMPOSE_PROJECT.fullmatch(project):
        raise NamespaceControlError("platform compose project is invalid")
    if not database:
        raise NamespaceControlError("platform database is missing")
    return "%s-odoo-1" % project, database


def remote_script(source: str) -> str:
    return """
import json
import os
import sys
sys.path.insert(0, "/mnt")
module = {"__name__": "embedded_platform_namespace_register"}
exec(compile(%s, "platform_namespace_register.py", "exec"), module)
result = module["run"](env, os.environ)
print(%s + json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
""" % (repr(source), repr(MARKER))


def remote_command(container: str, database: str, environment: dict) -> str:
    args = [
        "docker", "exec", "-i",
    ]
    for key, value in sorted(environment.items()):
        args.extend(["-e", "%s=%s" % (key, value)])
    args.extend([
        container,
        duty_runtime.APPLICATION_ENTRY,
        "shell",
        "-c", duty_runtime.ODOO_CONF,
        "-d", database,
        "--no-http",
        "--log-level=error",
    ])
    return " ".join(shlex.quote(value) for value in args)


def receipt_request(environment: dict) -> dict:
    return {
        key: str(environment.get(key) or "")
        for key in (
            namespace_entry.OPERATION_ENV,
            namespace_entry.NAMESPACE_ID_ENV,
            namespace_entry.ALIAS_ENV,
            namespace_entry.DISPLAY_NAME_ENV,
            namespace_entry.DUTY_KEY_ENV,
            namespace_entry.AUDIENCE_ENV,
            namespace_entry.DATABASE_ENV,
            namespace_entry.TENANT_KEY_ENV,
            namespace_entry.REASON_ENV,
        )
    }


def validate_receipt(
    payload: dict,
    request: dict,
    operation: str,
    execution_id: str,
    request_identity: dict,
) -> None:
    if payload.get("ok") is not True or payload.get("status") != "passed":
        raise NamespaceControlError("operation receipt is not a committed success")
    effects = payload.get("effects")
    if not isinstance(effects, dict) or effects.get("commit_state") != "committed":
        raise NamespaceControlError("operation receipt does not confirm the commit")
    if payload.get("execution_id") != execution_id:
        raise NamespaceControlError("operation receipt names another execution")
    if payload.get("request") != request_identity:
        raise NamespaceControlError("operation receipt names another request")
    if payload.get("entry") != namespace_entry.ENTRY:
        raise NamespaceControlError("operation receipt names another entry")
    if payload.get("operation") != operation:
        raise NamespaceControlError("operation receipt names another operation")
    if payload.get("namespace_id") != request[namespace_entry.NAMESPACE_ID_ENV]:
        raise NamespaceControlError("operation receipt names another namespace")
    readback = payload.get("readback")
    if not isinstance(readback, dict):
        raise NamespaceControlError("operation receipt carries no readback")
    expected = {
        "namespace_id": request[namespace_entry.NAMESPACE_ID_ENV],
        "alias": request[namespace_entry.ALIAS_ENV],
        "alias_kind": "path",
        "audience": request[namespace_entry.AUDIENCE_ENV],
        "duty_key": request[namespace_entry.DUTY_KEY_ENV],
        "tenant_key": request[namespace_entry.TENANT_KEY_ENV],
    }
    for key, value in expected.items():
        if readback.get(key) != value:
            raise NamespaceControlError("operation readback %s mismatch" % key)
    if readback.get("database_bound") is not True:
        raise NamespaceControlError("operation readback is not database-bound")
    lifecycle = readback.get("lifecycle_state")
    if lifecycle not in {"declared", "provisioned", "active"}:
        raise NamespaceControlError("operation readback lifecycle is invalid")
    if operation in {"bind_tenant_key", "activate"} and lifecycle != "active":
        raise NamespaceControlError("operation readback is not active")


def execute(
    *,
    ssh_host: str,
    declaration_path: Path,
    entry_path: Path,
    duty_name: str,
    operation: str,
    namespace_id: str,
    alias: str,
    display_name: str,
    reason: str,
    output: str,
) -> dict:
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    entry = load_json(entry_path)
    request = operation_request(
        declaration,
        entry,
        duty_name=duty_name,
        operation=operation,
        namespace_id=namespace_id,
        alias=alias,
        display_name=display_name,
        reason=reason,
        output=output,
    )
    platform = next(
        (
            row for row in declaration.get("duties") or []
            if isinstance(row, dict) and row.get("data_purpose") == "platform_control"
        ),
        None,
    )
    if not isinstance(platform, dict):
        raise NamespaceControlError("platform control duty is not declared")
    container, database = command_identity(platform)
    source_path = ROOT / "scripts/ops/platform_namespace_register.py"
    source = source_path.read_text(encoding="utf-8")
    source_sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
    environment = dict(request)
    environment["SC_PLATFORM_CONTROL_DB"] = database
    environment[namespace_entry.EXECUTION_ID_ENV] = uuid.uuid4().hex
    request_identity = receipt_request(environment)
    command = remote_command(container, database, environment)
    result = subprocess.run(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            ssh_host,
            command,
        ],
        input=remote_script(source),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise NamespaceControlError(
            "platform namespace operation failed: %s"
            % ((result.stderr or result.stdout or "").strip()[-1200:],)
        )
    payload = None
    for line in reversed((result.stdout or "").splitlines()):
        if line.startswith(MARKER):
            try:
                payload = json.loads(line[len(MARKER):])
            except json.JSONDecodeError as exc:
                raise NamespaceControlError("operation receipt is not JSON: %s" % exc) from exc
            break
    if not isinstance(payload, dict):
        raise NamespaceControlError("operation emitted no receipt")
    validate_receipt(
        payload,
        request,
        operation,
        environment[namespace_entry.EXECUTION_ID_ENV],
        request_identity,
    )
    return {
        "schema_version": "daily_runtime_namespace_control.v1",
        "status": "PASS",
        "ssh_host": ssh_host,
        "operation": operation,
        "duty": duty_name,
        "namespace_id": request[namespace_entry.NAMESPACE_ID_ENV],
        "alias": request[namespace_entry.ALIAS_ENV],
        "database": request[namespace_entry.DATABASE_ENV],
        "tenant_key": request[namespace_entry.TENANT_KEY_ENV],
        "platform_container": container,
        "source_sha256": source_sha256,
        "execution_id": environment[namespace_entry.EXECUTION_ID_ENV],
        "receipt": payload,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument("--entry", type=Path, required=True)
    parser.add_argument("--duty", required=True)
    parser.add_argument("--operation", choices=OPERATIONS, required=True)
    parser.add_argument("--namespace-id", default="")
    parser.add_argument("--alias", default="")
    parser.add_argument("--display-name", default="")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        if os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
            raise NamespaceControlError("%s must equal %s" % (CONFIRM_ENV, CONFIRM_VALUE))
        report = execute(
            ssh_host=options.ssh_host,
            declaration_path=options.declaration,
            entry_path=options.entry,
            duty_name=options.duty,
            operation=options.operation,
            namespace_id=options.namespace_id,
            alias=options.alias,
            display_name=options.display_name,
            reason=options.reason,
            output="/tmp/daily-runtime-namespace-control.json",
        )
        options.evidence.parent.mkdir(parents=True, exist_ok=True)
        staged = options.evidence.with_name(options.evidence.name + ".incomplete")
        staged.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        staged.replace(options.evidence)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except (NamespaceControlError, duty_identity.DutyIdentityError) as exc:
        print("[daily.runtime.namespace.control] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
