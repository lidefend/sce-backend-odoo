#!/usr/bin/env python3
"""Apply one declared daily-duty database lifecycle operation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import daily_runtime_duty_payload as duty_runtime
from scripts.ops import platform_database_lifecycle_apply as lifecycle
from scripts.ops import platform_database_receipt as database_receipt


MARKER = "DAILY_DUTY_DATABASE_LIFECYCLE="
READBACK_MARKER = "DAILY_DUTY_DATABASE_LIFECYCLE_READBACK="
ENTRY_SOURCE = "scripts/ops/platform_database_lifecycle_apply.py"
PLATFORM_CONTROL_DUTY = "platform_control"
MAINTENANCE_MOUNT = "/run/daily-duty-maintenance.json"
TARGET_MAINTENANCE_MOUNT = "/run/daily-duty-target-maintenance.json"
EVIDENCE_MOUNT = "/run/daily-duty-evidence"
EVIDENCE_OUTPUT = EVIDENCE_MOUNT + "/receipt.json"
VALID_ACTIONS = ("readback", "apply")
CONFIRM_ENV = "CONFIRM_DAILY_DUTY_DATABASE_LIFECYCLE"
CONFIRM_VALUE = "APPLY_DECLARED_DAILY_DUTY_DATABASE_LIFECYCLE"


class LifecycleTransportError(RuntimeError):
    pass


def _fail(message: str) -> None:
    raise LifecycleTransportError(message)


def _text(value) -> str:
    return str(value or "").strip()


def _parse_marked(output: str, marker: str, label: str) -> dict:
    for line in reversed(output.splitlines()):
        if line.startswith(marker):
            try:
                payload = json.loads(line[len(marker):])
            except json.JSONDecodeError as exc:
                _fail("%s is not JSON: %s" % (label, exc))
            if isinstance(payload, dict):
                return payload
    _fail("%s emitted no report" % label)


def readback_script(database: str) -> str:
    return """
import json

_Registry = env["sc.platform.database.registration"].sudo()  # noqa: F821
_row = _Registry.search([("db_name", "=", %r)], limit=1)
_report = {
    "mode": "read_only",
    "writes": 0,
    "database": env.cr.dbname,  # noqa: F821
    "target_database": %r,
    "registered": bool(_row),
    "registration": _row.readback() if _row else None,
    "operations": [
        {
            "id": _operation.id,
            "operation": _operation.operation,
            "from_state": _operation.from_state or "",
            "to_state": _operation.to_state or "",
        }
        for _operation in (_row.operation_ids.sorted("id") if _row else [])
    ],
}
print(%r + json.dumps(_report, ensure_ascii=False, sort_keys=True, default=str))
""" % (database, database, READBACK_MARKER)


def apply_script(source: str) -> str:
    return """
import json
import os
import sys
sys.path.insert(0, "/mnt")
module = {"__name__": "embedded_platform_database_lifecycle_apply"}
exec(compile(%r, "platform_database_lifecycle_apply.py", "exec"), module)
result = module["run"](env, os.environ)
print(%r + json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
""" % (source, MARKER)


def resolve_duty(duty_name: str, declaration: Path | None = None) -> dict:
    try:
        duty = duty_identity.resolve(duty_name, declaration)
    except duty_identity.DutyIdentityError as exc:
        _fail(str(exc))
    if duty["data_purpose"] == "platform_control":
        _fail("the platform control plane is not a lifecycle target duty")
    return duty


def maintenance_identity(
    values: dict,
    control: dict,
    system_identifier: str = "",
    host: str = "db",
) -> dict:
    required = (
        "DB_MAINTENANCE_USER",
        "DB_MAINTENANCE_PASSWORD",
        "ODOO_IMAGE",
    )
    missing = [key for key in required if not values.get(key)]
    if missing:
        _fail("duty environment lacks %s" % ",".join(missing))
    cluster = control.get("cluster") or {}
    system_identifier = _text(system_identifier or cluster.get("system_identifier"))
    if not system_identifier:
        _fail("control duty declares no cluster system identifier")
    return {
        "host": host,
        "port": 5432,
        "user": values["DB_MAINTENANCE_USER"],
        "password": values["DB_MAINTENANCE_PASSWORD"],
        "cluster_system_identifier": system_identifier,
    }


def readback_command(control: dict, base: list[str]) -> list[str]:
    return base + [
        "run", "--rm", "--no-deps", "-T",
        "--label", "sc.daily-duty-database-lifecycle=true",
        "--label", "sc.daily-duty=%s" % control["duty"],
        "--entrypoint", duty_runtime.APPLICATION_ENTRY,
        "odoo", "shell", "-c", duty_runtime.ODOO_CONF,
        "-d", control["database"],
        "--no-http", "--log-level=error",
    ]


def apply_command(
    control: dict,
    duty: dict,
    application: dict,
    *,
    env_file: Path,
    maintenance_file: Path,
    target_maintenance_file: Path,
    evidence_dir: Path,
    environment: dict,
) -> list[str]:
    args = [
        "docker", "run", "--rm", "-i",
        "--network", "%s_default" % control["compose_project"],
        "--network", "%s_default" % duty["compose_project"],
    ]
    for destination, mount in sorted((application.get("mounts") or {}).items()):
        source = str((mount or {}).get("source") or "")
        if source:
            mode = "rw" if (mount or {}).get("rw") else "ro"
            args.extend(["--volume", "%s:%s:%s" % (source, destination, mode)])
    args.extend([
        "--label", "sc.daily-duty-database-lifecycle=true",
        "--label", "sc.daily-duty=%s" % control["duty"],
        "--volume", "%s:%s:ro" % (maintenance_file, MAINTENANCE_MOUNT),
        "--volume", "%s:%s:ro" % (
            target_maintenance_file,
            TARGET_MAINTENANCE_MOUNT,
        ),
        "--volume", "%s:%s:rw" % (evidence_dir, EVIDENCE_MOUNT),
        "--env-file", str(env_file),
    ])
    for key, value in sorted(environment.items()):
        args.extend(["-e", "%s=%s" % (key, value)])
    args.extend([
        "--entrypoint", duty_runtime.APPLICATION_ENTRY,
        application["image"], "shell", "-c", duty_runtime.ODOO_CONF,
        "-d", control["database"],
        "--no-http", "--log-level=error",
    ])
    return args


def validate_readback(
    report: dict,
    duty: dict,
    control: dict,
    *,
    expected_state: str = "",
) -> None:
    if report.get("mode") != "read_only" or report.get("writes") != 0:
        _fail("lifecycle readback did not remain read-only")
    if _text(report.get("database")) != control["database"]:
        _fail("lifecycle readback ran against another control database")
    if _text(report.get("target_database")) != duty["database"]:
        _fail("lifecycle readback names another target database")
    if report.get("registered") is not True:
        _fail("lifecycle target is not registered")
    registration = report.get("registration")
    if not isinstance(registration, dict):
        _fail("lifecycle readback carries no registration")
    expected = {
        "db_name": duty["database"],
        "dbfilter": duty["dbfilter"],
        "tenant_key": duty["tenant_key"],
        "data_purpose": duty["data_purpose"],
    }
    for key, value in expected.items():
        if _text(registration.get(key)) != value:
            _fail("lifecycle readback %s mismatch" % key)
    state = _text(registration.get("lifecycle_state"))
    if not state:
        _fail("lifecycle readback carries no state")
    if expected_state and state != expected_state:
        _fail("lifecycle readback state %s != %s" % (state, expected_state))
    operations = report.get("operations")
    if not isinstance(operations, list) or not operations:
        _fail("lifecycle readback carries no operation history")


def validate_receipt(
    payload: dict,
    *,
    duty: dict,
    control: dict,
    operation: str,
    reason: str,
    execution_id: str,
) -> None:
    request = {
        lifecycle.TARGET_ENV: duty["database"],
        lifecycle.OPERATION_ENV: operation,
        lifecycle.REASON_ENV: reason,
    }
    if payload.get("execution_id") != execution_id:
        _fail("lifecycle receipt names another execution")
    if payload.get("request") != request:
        _fail("lifecycle receipt names another request")
    try:
        database_receipt.validate_success(payload, execution_id, request)
    except ValueError as exc:
        _fail(str(exc))
    effects = payload.get("effects")
    if not isinstance(effects, dict) or effects.get("commit_state") != "committed":
        _fail("lifecycle receipt does not confirm the commit")
    if _text(payload.get("entry")) != lifecycle.ENTRY:
        _fail("lifecycle receipt names another entry")
    if _text(payload.get("db_name")) != duty["database"]:
        _fail("lifecycle receipt names another database")
    if _text(payload.get("operation")) != operation:
        _fail("lifecycle receipt names another operation")
    if _text(payload.get("reason")) != reason:
        _fail("lifecycle receipt names another reason")
    operation_id = int(payload.get("operation_id") or 0)
    if operation_id <= 0:
        _fail("lifecycle receipt carries no audited operation id")
    registration = payload.get("registration_readback")
    audit = payload.get("operation_readback")
    if not isinstance(registration, dict) or not isinstance(audit, dict):
        _fail("lifecycle receipt carries no authoritative readback")
    if _text(registration.get("db_name")) != duty["database"]:
        _fail("lifecycle registration readback names another database")
    if registration.get("operation_request") != {
        "reason": reason,
        "execution_id": execution_id,
    }:
        _fail("lifecycle registration readback names another request")
    if int(audit.get("id") or 0) != operation_id:
        _fail("lifecycle audit id differs from the receipt")
    if _text(audit.get("to_state")) != _text(registration.get("lifecycle_state")):
        _fail("lifecycle audit and registration state differ")
    if _text(payload.get("control_plane_db")) != control["database"]:
        _fail("lifecycle receipt names another control database")


def _run_script(command: list[str], script: str, ops_root: Path) -> str:
    return duty_runtime.run(command, input=script, cwd=str(ops_root))


def readback(
    duty: dict,
    control: dict,
    *,
    values: dict,
    ops_root: Path,
    env_path: Path,
    stack: Path,
) -> dict:
    base = duty_runtime.compose_base(control, ops_root, env_path, stack)
    report = _parse_marked(
        _run_script(
            readback_command(control, base),
            readback_script(duty["database"]),
            ops_root,
        ),
        READBACK_MARKER,
        "lifecycle readback",
    )
    validate_readback(report, duty, control)
    return report


def execute(
    duty_name: str,
    *,
    action: str,
    operation: str = "",
    reason: str = "",
    declaration: Path | None = None,
    tool_root: Path | None = None,
) -> dict:
    if action not in VALID_ACTIONS:
        _fail("unsupported lifecycle action: %s" % action)
    if action == "apply":
        if os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
            _fail("%s must equal %s" % (CONFIRM_ENV, CONFIRM_VALUE))
        if not operation:
            _fail("apply requires an explicit lifecycle operation")
        if not reason:
            _fail("apply requires a reason")
    duty = resolve_duty(duty_name, declaration)
    declaration_payload = duty_identity.load_declaration(declaration)
    control_row = next(
        (
            row for row in declaration_payload.get("duties") or []
            if isinstance(row, dict) and row.get("duty") == PLATFORM_CONTROL_DUTY
        ),
        None,
    )
    if not isinstance(control_row, dict):
        _fail("platform control duty is not declared")
    target_row = next(
        (
            row for row in declaration_payload.get("duties") or []
            if isinstance(row, dict) and row.get("duty") == duty_name
        ),
        None,
    )
    if not isinstance(target_row, dict):
        _fail("target duty is not declared: %s" % duty_name)
    control = duty_identity.duty_identity(
        control_row,
        declaration_payload.get("naming") or {},
    )
    ops_root = Path(declaration_payload.get("ops_root") or "")
    if not ops_root.is_absolute():
        _fail("the declaration must name an absolute ops root")
    env_path = duty_identity.duty_env_path(control, ops_root, reading=True)
    values = duty_runtime.read_duty_env(env_path, control)
    target_env_path = duty_identity.duty_env_path(duty, ops_root, reading=True)
    target_values = duty_runtime.read_duty_env(target_env_path, duty)
    stack = duty_runtime.stack_compose_path(ops_root)
    application = duty_runtime.inspect_odoo_container(control, values)
    root = tool_root or ROOT
    source_path = root / ENTRY_SOURCE
    if not source_path.is_file():
        _fail("the immutable lifecycle source is unavailable")
    source = source_path.read_text(encoding="utf-8")
    source_sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
    before = readback(
        duty,
        control,
        values=values,
        ops_root=ops_root,
        env_path=env_path,
        stack=stack,
    )
    if action == "readback":
        after = readback(
            duty,
            control,
            values=values,
            ops_root=ops_root,
            env_path=env_path,
            stack=stack,
        )
        if before != after:
            _fail("lifecycle readback changed the registration")
        return {
            "schema_version": "daily_runtime_duty_database_lifecycle.v1",
            "status": "PASS",
            "action": action,
            "duty": duty["duty"],
            "database": duty["database"],
            "control_database": control["database"],
            "registration_before": before,
            "registration_after": after,
            "source_sha256": source_sha256,
            "application": application,
            "tool_sha": duty_runtime_tool_sha(root),
        }

    identity = maintenance_identity(
        values,
        control,
        str((control_row.get("cluster") or {}).get("system_identifier") or ""),
        control["database_container"],
    )
    target_identity = maintenance_identity(
        target_values,
        duty,
        str((target_row.get("cluster") or {}).get("system_identifier") or ""),
        duty["database_container"],
    )
    execution_id = uuid.uuid4().hex
    request = {
        lifecycle.CONFIRM_ENV: lifecycle.CONFIRM_VALUE,
        lifecycle.TARGET_ENV: duty["database"],
        lifecycle.OPERATION_ENV: operation,
        lifecycle.REASON_ENV: reason,
        lifecycle.OUTPUT_ENV: EVIDENCE_OUTPUT,
        database_receipt_execution_env(): execution_id,
        "PLATFORM_DATABASE_MAINTENANCE_CONFIG": MAINTENANCE_MOUNT,
        lifecycle.TARGET_MAINTENANCE_CONFIG_ENV: TARGET_MAINTENANCE_MOUNT,
    }
    with tempfile.TemporaryDirectory(prefix="daily-duty-lifecycle-") as temporary:
        stage = Path(temporary)
        maintenance_file = stage / "maintenance.json"
        target_maintenance_file = stage / "target-maintenance.json"
        evidence_dir = stage / "evidence"
        evidence_dir.mkdir(mode=0o700)
        uid = int(duty_runtime.run(
            ["docker", "exec", application["container"], "id", "-u"]
        ).strip())
        maintenance_file.write_text(
            json.dumps(identity, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        target_maintenance_file.write_text(
            json.dumps(target_identity, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        maintenance_file.chmod(0o600)
        target_maintenance_file.chmod(0o600)
        for path in (
            stage,
            evidence_dir,
            maintenance_file,
            target_maintenance_file,
        ):
            os.chown(path, uid, uid)
        command = apply_command(
            control,
            duty,
            application,
            env_file=env_path,
            maintenance_file=maintenance_file,
            target_maintenance_file=target_maintenance_file,
            evidence_dir=evidence_dir,
            environment=request,
        )
        receipt_path = evidence_dir / "receipt.json"
        try:
            output = _run_script(command, apply_script(source), ops_root)
        except duty_runtime.PayloadEntryError as exc:
            if receipt_path.is_file():
                payload = json.loads(receipt_path.read_text(encoding="utf-8"))
                if payload.get("status") == "passed":
                    _fail(
                        "lifecycle committed but command receipt failed; do not replay: %s"
                        % exc
                    )
            raise
        if not receipt_path.is_file():
            if MARKER in output:
                _fail("lifecycle operation returned success without its persisted receipt")
            _fail("lifecycle operation emitted no persisted receipt")
        persisted = json.loads(receipt_path.read_text(encoding="utf-8"))
        try:
            reported = _parse_marked(output, MARKER, "lifecycle operation")
        except LifecycleTransportError as exc:
            if persisted.get("status") == "passed":
                _fail("lifecycle committed but its command report is unavailable; do not replay")
            raise exc
        if reported != persisted:
            _fail("lifecycle command output and persisted receipt differ")
        validate_receipt(
            persisted,
            duty=duty,
            control=control,
            operation=operation,
            reason=reason,
            execution_id=execution_id,
        )
    expected_state = _text(persisted.get("to_state"))
    after = readback(
        duty,
        control,
        values=values,
        ops_root=ops_root,
        env_path=env_path,
        stack=stack,
    )
    validate_readback(after, duty, control, expected_state=expected_state)
    evidence = {
        "schema_version": "daily_runtime_duty_database_lifecycle.v1",
        "status": "PASS",
        "action": action,
        "duty": duty["duty"],
        "database": duty["database"],
        "database_role": duty["database_role"],
        "control_database": control["database"],
        "operation": operation,
        "reason": reason,
        "execution_id": execution_id,
        "registration_before": before,
        "registration_after": after,
        "receipt": persisted,
        "maintenance_identity": {
            key: value for key, value in identity.items() if key != "password"
        },
        "target_maintenance_identity": {
            key: value for key, value in target_identity.items() if key != "password"
        },
        "source_sha256": source_sha256,
        "application": application,
        "tool_sha": duty_runtime_tool_sha(root),
    }
    return evidence


def database_receipt_execution_env() -> str:
    return "PLATFORM_DATABASE_EXECUTION_ID"


def duty_runtime_tool_sha(root: Path) -> str:
    marker = root / "DEPLOYMENT_TOOL_SHA"
    if not marker.is_file():
        return ""
    value = marker.read_text(encoding="utf-8").strip()
    if value != root.name:
        _fail("the immutable deployment tool identity differs")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=VALID_ACTIONS)
    parser.add_argument("--duty", required=True)
    parser.add_argument("--operation", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--declaration", default="")
    parser.add_argument("--evidence", default="")
    args = parser.parse_args(argv)
    try:
        evidence = execute(
            args.duty,
            action=args.action,
            operation=args.operation,
            reason=args.reason,
            declaration=Path(args.declaration) if args.declaration else None,
        )
    except (
        LifecycleTransportError,
        duty_identity.DutyIdentityError,
        duty_runtime.PayloadEntryError,
        OSError,
        ValueError,
    ) as exc:
        print(MARKER + json.dumps(
            {"status": "BLOCKED", "rule": str(exc)},
            ensure_ascii=False,
            sort_keys=True,
        ))
        return 2
    if args.evidence:
        Path(args.evidence).write_text(
            json.dumps(evidence, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
    print(MARKER + json.dumps(evidence, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
