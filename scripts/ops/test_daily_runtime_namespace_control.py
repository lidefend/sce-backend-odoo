#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from scripts.ops import daily_runtime_namespace_control as control
from scripts.ops import platform_namespace_register as namespace_entry


ROOT = Path(__file__).resolve().parents[2]


def declaration() -> dict:
    return json.loads(
        (ROOT / "config/ops/daily_runtime_database_duties.v1.json").read_text()
    )


def entry() -> dict:
    payload = json.loads((ROOT / "config/ops/daily_runtime_entry.v1.json").read_text())
    return payload


def request_for(operation: str = "activate") -> dict:
    return control.operation_request(
        declaration(),
        entry(),
        duty_name="demo",
        operation=operation,
        namespace_id="ns_000000000002",
        alias="demo",
        display_name="Demo Tenant",
        reason="test the governed namespace operation",
        output="/tmp/result.json",
    )


def success_receipt(
    request: dict,
    operation: str = "activate",
    execution_id: str = "a" * 32,
) -> dict:
    return {
        "ok": True,
        "status": "passed",
        "execution_id": execution_id,
        "request": control.receipt_request(request),
        "effects": {"commit_state": "committed"},
        "entry": namespace_entry.ENTRY,
        "operation": operation,
        "namespace_id": request[namespace_entry.NAMESPACE_ID_ENV],
        "changed": True,
        "readback": {
            "namespace_id": request[namespace_entry.NAMESPACE_ID_ENV],
            "alias": request[namespace_entry.ALIAS_ENV],
            "alias_kind": "path",
            "audience": request[namespace_entry.AUDIENCE_ENV],
            "lifecycle_state": "active",
            "duty_key": request[namespace_entry.DUTY_KEY_ENV],
            "tenant_key": request[namespace_entry.TENANT_KEY_ENV],
            "database_bound": True,
        },
    }


class DailyRuntimeNamespaceControlTests(unittest.TestCase):
    def test_bind_request_uses_the_declared_demo_identity(self):
        request = control.operation_request(
            declaration(),
            entry(),
            duty_name="demo",
            operation="bind_tenant_key",
            namespace_id="",
            alias="",
            display_name="Demo Tenant",
            reason="bind the legacy tenant key",
            output="/tmp/result.json",
        )
        self.assertEqual(
            request[namespace_entry.NAMESPACE_ID_ENV],
            "ns_000000000002",
        )
        self.assertEqual(request[namespace_entry.ALIAS_ENV], "demo")
        self.assertEqual(request[namespace_entry.DATABASE_ENV], "sc_demo")
        self.assertEqual(request[namespace_entry.TENANT_KEY_ENV], "sc-demo-main")

    def test_register_can_supply_namespace_identity_not_in_the_base_entry(self):
        request = control.operation_request(
            declaration(),
            entry(),
            duty_name="demo",
            operation="register",
            namespace_id="ns_000000000099",
            alias="alpha",
            display_name="Alpha",
            reason="register a declared namespace",
            output="/tmp/result.json",
        )
        self.assertEqual(request[namespace_entry.NAMESPACE_ID_ENV], "ns_000000000099")
        self.assertEqual(request[namespace_entry.ALIAS_ENV], "alpha")

    def test_platform_command_uses_the_odoo_container(self):
        platform = next(
            row for row in declaration()["duties"]
            if row["data_purpose"] == "platform_control"
        )
        container, database = control.command_identity(platform)
        self.assertEqual(container, "sc-platform-control-dev-odoo-1")
        self.assertEqual(database, "sc_platform_control")
        command = control.remote_command(
            container,
            database,
            {namespace_entry.OPERATION_ENV: "bind_tenant_key"},
        )
        self.assertIn("docker exec -i", command)
        self.assertIn(container, command)
        self.assertNotIn("sc-platform-control-dev-db-1", command)

    def test_embedded_source_is_the_current_reviewed_entry(self):
        source_path = ROOT / "scripts/ops/platform_namespace_register.py"
        rendered = control.remote_script(source_path.read_text())
        self.assertIn("bind_tenant_key", rendered)
        self.assertIn(control.MARKER, rendered)
        self.assertIn('sys.path.insert(0, "/mnt")', rendered)

    def test_execute_accepts_only_a_readback_for_the_requested_identity(self):
        payload = success_receipt(request_for())
        execution_id = "b" * 32
        payload["execution_id"] = execution_id
        completed = types.SimpleNamespace(
            returncode=0,
            stdout=control.MARKER + json.dumps(payload),
            stderr="",
        )
        with mock.patch.object(
            control.duty_identity,
            "load_declaration",
            return_value=declaration(),
        ), mock.patch.object(
            control,
            "load_json",
            return_value=entry(),
        ), mock.patch.object(
            control.uuid,
            "uuid4",
            return_value=types.SimpleNamespace(hex=execution_id),
        ), mock.patch.object(
            control.subprocess,
            "run",
            return_value=completed,
        ):
            report = control.execute(
                ssh_host="sc-root",
                declaration_path=ROOT / "config/ops/daily_runtime_database_duties.v1.json",
                entry_path=ROOT / "config/ops/daily_runtime_entry.v1.json",
                duty_name="demo",
                operation="activate",
                namespace_id="",
                alias="",
                display_name="Demo Tenant",
                reason="test the governed namespace operation",
                output="/tmp/result.json",
            )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["receipt"]["readback"]["duty_key"], "demo")
        self.assertEqual(report["execution_id"], execution_id)
        self.assertEqual(len(report["source_sha256"]), 64)

    def test_readback_identity_or_lifecycle_mismatch_fails_closed(self):
        request = request_for()
        for mutate, pattern in (
            (lambda value: value["effects"].update(commit_state="unknown"), "commit"),
            (lambda value: value.update(execution_id="c" * 32), "execution"),
            (lambda value: value["request"].update(alias="other"), "request"),
            (lambda value: value["readback"].update(duty_key="other"), "duty_key"),
            (lambda value: value["readback"].update(database_bound=False), "database-bound"),
            (lambda value: value["readback"].update(lifecycle_state="declared"), "not active"),
        ):
            payload = success_receipt(request)
            mutate(payload)
            with self.subTest(pattern=pattern), self.assertRaisesRegex(
                control.NamespaceControlError,
                pattern,
            ):
                control.validate_receipt(
                    payload,
                    request,
                    "activate",
                    "a" * 32,
                    control.receipt_request(request),
                )

    def test_the_real_file_can_be_executed_as_a_script(self):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/ops/daily_runtime_namespace_control.py"),
                "--help",
            ],
            cwd=ROOT,
            env=environment,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertIn("usage:", process.stdout)

    def test_confirmation_is_required_before_remote_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(ROOT / "config/ops/daily_runtime_database_duties.v1.json"),
                "--entry", str(ROOT / "config/ops/daily_runtime_entry.v1.json"),
                "--duty", "demo",
                "--operation", "bind_tenant_key",
                "--display-name", "Demo Tenant",
                "--reason", "bind the legacy tenant key",
                "--evidence", str(Path(directory) / "evidence.json"),
            ]
            with mock.patch.dict(os.environ, {control.CONFIRM_ENV: ""}), \
                 mock.patch.object(control.subprocess, "run") as run, \
                 mock.patch("sys.stderr"):
                self.assertEqual(control.main(argv), 2)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
