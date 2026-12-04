#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.ops import daily_runtime_duty_database_lifecycle as lifecycle_transport
from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import platform_database_lifecycle_apply as lifecycle


ROOT = Path(__file__).resolve().parents[2]
CUSTOMER_DUTY = "customer_tenant_dev"
CUSTOMER_DATABASE = "sc_tenant_sample_dev"
CONTROL_DATABASE = "sc_platform_control"
REASON = "activate declared daily practice tenant after reviewed lifecycle transport"


def setUpModule():
    support_spec = __import__("importlib.util").util.spec_from_file_location(
        "lifecycle_test_support",
        ROOT / "scripts/ops/duty_identity_test_support.py",
    )
    assert support_spec and support_spec.loader
    support = __import__("importlib.util").util.module_from_spec(support_spec)
    support_spec.loader.exec_module(support)
    override = support.synthetic_instances_override()
    override.start()
    unittest.addModuleCleanup(override.stop)


def receipt(
    *,
    operation: str = "activate",
    execution_id: str = "a" * 32,
    reason: str = REASON,
) -> dict:
    request = {
        lifecycle.TARGET_ENV: CUSTOMER_DATABASE,
        lifecycle.OPERATION_ENV: operation,
        lifecycle.REASON_ENV: reason,
    }
    return {
        "ok": True,
        "status": "passed",
        "entry": lifecycle.ENTRY,
        "execution_id": execution_id,
        "request": request,
        "effects": {"commit_state": "committed"},
        "db_name": CUSTOMER_DATABASE,
        "operation": operation,
        "reason": reason,
        "operation_id": 61,
        "registration_readback": {
            "db_name": CUSTOMER_DATABASE,
            "lifecycle_state": "active",
            "operation_request": {
                "reason": reason,
                "execution_id": execution_id,
            },
        },
        "operation_readback": {"id": 61, "to_state": "active"},
        "control_plane_db": CONTROL_DATABASE,
    }


class DeclarationTests(unittest.TestCase):
    def test_customer_duty_is_resolved_from_the_managed_declaration(self):
        duty = lifecycle_transport.resolve_duty(CUSTOMER_DUTY)
        self.assertEqual(duty["database"], CUSTOMER_DATABASE)
        self.assertEqual(duty["tenant_key"], "sample")
        self.assertNotEqual(duty["data_purpose"], "platform_control")

    def test_control_plane_is_never_a_lifecycle_target(self):
        with self.assertRaisesRegex(
            lifecycle_transport.LifecycleTransportError,
            "not a lifecycle target",
        ):
            lifecycle_transport.resolve_duty("platform_control")

    def test_maintenance_identity_uses_rendered_values_and_declared_cluster(self):
        control = duty_identity.resolve("platform_control")
        control = dict(
            control,
            cluster={"system_identifier": "7696799124996268070"},
        )
        identity = lifecycle_transport.maintenance_identity(
            {
                "DB_MAINTENANCE_USER": "sc_platform_control_maintenance",
                "DB_MAINTENANCE_PASSWORD": "test-only-secret",
                "ODOO_IMAGE": "odoo17-odoo:latest",
            },
            control,
            "7696799124996268070",
        )
        self.assertEqual(
            identity,
            {
                "host": "db",
                "port": 5432,
                "user": "sc_platform_control_maintenance",
                "password": "test-only-secret",
                "cluster_system_identifier": control["cluster"]["system_identifier"],
            },
        )


class CommandTests(unittest.TestCase):
    def test_readback_runs_in_control_and_emits_no_write_command(self):
        control = duty_identity.resolve("platform_control")
        command = lifecycle_transport.readback_command(
            control,
            ["docker", "compose", "--project-name", control["compose_project"]],
        )
        self.assertEqual(command[command.index("-d") + 1], CONTROL_DATABASE)
        self.assertIn("--no-http", command)
        self.assertIn("sc.daily-duty-database-lifecycle=true", command)
        script = lifecycle_transport.readback_script(CUSTOMER_DATABASE)
        compile(script, "<lifecycle-readback>", "exec")
        self.assertIn('"mode": "read_only"', script)
        self.assertIn('"writes": 0', script)
        self.assertIn(CUSTOMER_DATABASE, script)
        self.assertNotIn("write(", script)

    def test_apply_mounts_private_maintenance_and_evidence_paths(self):
        control = duty_identity.resolve("platform_control")
        duty = lifecycle_transport.resolve_duty(CUSTOMER_DUTY)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            maintenance = root / "maintenance.json"
            target_maintenance = root / "target-maintenance.json"
            env_file = root / "control.env"
            evidence = root / "evidence"
            evidence.mkdir()
            command = lifecycle_transport.apply_command(
                control,
                duty,
                {
                    "image": "odoo17-odoo:latest",
                    "mounts": {
                        "/mnt/scripts": {
                            "source": "/srv/scripts",
                            "rw": False,
                        },
                    },
                },
                env_file=env_file,
                maintenance_file=maintenance,
                target_maintenance_file=target_maintenance,
                evidence_dir=evidence,
                environment={"PLATFORM_DATABASE_LIFECYCLE_OPERATION": "activate"},
            )
        self.assertEqual(command[:5], ["docker", "run", "--rm", "-i", "--network"])
        self.assertIn("odoo17-odoo:latest", command)
        self.assertEqual(command[command.index("-d") + 1], CONTROL_DATABASE)
        self.assertIn("%s_default" % control["compose_project"], command)
        self.assertIn("%s_default" % duty["compose_project"], command)
        self.assertIn("/srv/scripts:/mnt/scripts:ro", command)
        self.assertIn("%s:%s:ro" % (maintenance, lifecycle_transport.MAINTENANCE_MOUNT), command)
        self.assertIn(
            "%s:%s:ro" % (
                target_maintenance,
                lifecycle_transport.TARGET_MAINTENANCE_MOUNT,
            ),
            command,
        )
        self.assertIn("%s:%s:rw" % (evidence, lifecycle_transport.EVIDENCE_MOUNT), command)
        self.assertIn(
            "PLATFORM_DATABASE_LIFECYCLE_OPERATION=activate",
            command,
        )
        self.assertIn("--no-http", command)

    def test_apply_script_embeds_source_and_requires_odoo_shell(self):
        source = (ROOT / lifecycle_transport.ENTRY_SOURCE).read_text(encoding="utf-8")
        rendered = lifecycle_transport.apply_script(source)
        compile(rendered, "<lifecycle-apply>", "exec")
        self.assertIn(lifecycle_transport.MARKER, rendered)
        self.assertIn('sys.path.insert(0, "/mnt")', rendered)
        self.assertIn('module["run"](env, os.environ)', rendered)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.duty = lifecycle_transport.resolve_duty(CUSTOMER_DUTY)
        self.control = duty_identity.resolve("platform_control")
        self.payload = receipt()

    def test_valid_receipt_and_readback_are_accepted(self):
        lifecycle_transport.validate_receipt(
            self.payload,
            duty=self.duty,
            control=self.control,
            operation="activate",
            reason=REASON,
            execution_id="a" * 32,
        )
        readback = {
            "mode": "read_only",
            "writes": 0,
            "database": CONTROL_DATABASE,
            "target_database": CUSTOMER_DATABASE,
            "registered": True,
            "registration": {
                "db_name": CUSTOMER_DATABASE,
                "dbfilter": self.duty["dbfilter"],
                "tenant_key": self.duty["tenant_key"],
                "data_purpose": self.duty["data_purpose"],
                "lifecycle_state": "active",
            },
            "operations": [{"id": 61, "operation": "activate"}],
        }
        lifecycle_transport.validate_readback(
            readback,
            self.duty,
            self.control,
            expected_state="active",
        )

    def test_receipt_identity_commit_and_audit_mismatches_fail(self):
        cases = (
            ("execution", "execution_id", "b" * 32),
            ("request", "request", {"wrong": "request"}),
            ("commit", "effects", {"commit_state": "unknown"}),
            ("database", "db_name", "sc_other"),
            ("operation", "operation", "suspend"),
            ("audit", "operation_readback", {"id": 62, "to_state": "active"}),
            ("control", "control_plane_db", "sc_other"),
        )
        for pattern, key, value in cases:
            payload = json.loads(json.dumps(self.payload))
            payload[key] = value
            with self.subTest(pattern=pattern), self.assertRaisesRegex(
                lifecycle_transport.LifecycleTransportError,
                pattern,
            ):
                lifecycle_transport.validate_receipt(
                    payload,
                    duty=self.duty,
                    control=self.control,
                    operation="activate",
                    reason=REASON,
                    execution_id="a" * 32,
                )

    def test_readback_rejects_writes_or_wrong_target(self):
        base = {
            "mode": "read_only",
            "writes": 0,
            "database": CONTROL_DATABASE,
            "target_database": CUSTOMER_DATABASE,
            "registered": True,
            "registration": {
                "db_name": CUSTOMER_DATABASE,
                "dbfilter": self.duty["dbfilter"],
                "tenant_key": self.duty["tenant_key"],
                "data_purpose": self.duty["data_purpose"],
                "lifecycle_state": "active",
            },
            "operations": [{"id": 61, "operation": "activate"}],
        }
        for pattern, key, value in (
            ("read-only", "writes", 1),
            ("target", "target_database", "sc_other"),
            ("registered", "registered", False),
        ):
            payload = json.loads(json.dumps(base))
            payload[key] = value
            with self.subTest(pattern=pattern), self.assertRaisesRegex(
                lifecycle_transport.LifecycleTransportError,
                pattern,
            ):
                lifecycle_transport.validate_readback(payload, self.duty, self.control)


class ExecutionBoundaryTests(unittest.TestCase):
    def test_make_reason_validation_parses_a_semicolon_reason(self):
        source = (ROOT / "make/daily_candidate.mk").read_text(encoding="utf-8")
        recipe = next(
            line.strip().lstrip("@")
            for line in source.splitlines()
            if "reason_pattern=" in line and "DAILY_DUTY_LIFECYCLE_REASON" in line
        )
        shell = (
            recipe
            .replace("$(DAILY_DUTY_LIFECYCLE_REASON)", REASON + "; reviewed")
            .replace("$$", "$")
        )
        process = subprocess.run(
            ["bash", "-c", shell],
            cwd=ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)

    def test_apply_requires_confirmation_before_duty_resolution(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            lifecycle_transport,
            "resolve_duty",
        ) as resolve_duty:
            with self.assertRaisesRegex(
                lifecycle_transport.LifecycleTransportError,
                "CONFIRM_DAILY_DUTY_DATABASE_LIFECYCLE",
            ):
                lifecycle_transport.execute(
                    CUSTOMER_DUTY,
                    action="apply",
                    operation="activate",
                    reason=REASON,
                )
            resolve_duty.assert_not_called()

    def test_unsupported_action_is_rejected(self):
        with self.assertRaisesRegex(lifecycle_transport.LifecycleTransportError, "unsupported"):
            lifecycle_transport.execute(CUSTOMER_DUTY, action="destroy")

    def test_real_file_can_be_executed_as_a_script(self):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/ops/daily_runtime_duty_database_lifecycle.py"),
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


if __name__ == "__main__":
    unittest.main()
