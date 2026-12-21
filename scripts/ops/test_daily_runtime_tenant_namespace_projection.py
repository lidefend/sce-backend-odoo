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

from scripts.ops import daily_runtime_tenant_namespace_projection as projection


ROOT = Path(__file__).resolve().parents[2]


def declaration() -> dict:
    payload = json.loads(
        (ROOT / "config/ops/daily_runtime_database_duties.v1.json").read_text()
    )
    payload["duties"].append({
        "duty": "customer_tenant_practice",
        "database": "sc_tenant_practice_dev",
        "database_role": "sc_tenant_practice_dev_app",
        "dbfilter": "^sc_tenant_practice_dev$",
        "environment_id": "daily-dev-practice",
        "tenant_key": "practice",
        "data_purpose": "customer",
        "cluster": {"compose_project": "sc-tenant-practice-dev"},
        "stack": {"services": ["db", "redis", "odoo", "nginx"]},
    })
    return payload


def platform_projection() -> dict:
    return {
        "schema_version": "platform_namespace_projection.v1",
        "environment_id": "daily-dev",
        "namespaces": [
            {
                "namespace_id": "ns_000000000001",
                "alias": "platform",
                "alias_kind": "path",
                "audience": "platform-admin",
                "lifecycle_state": "active",
                "duty_key": "platform_control",
                "tenant_key": "",
            },
            {
                "namespace_id": "ns_000000000002",
                "alias": "demo",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "active",
                "duty_key": "demo",
                "tenant_key": "sc-demo-main",
            },
            {
                "namespace_id": "ns_000000000003",
                "alias": "practice",
                "alias_kind": "path",
                "audience": "tenant",
                "lifecycle_state": "active",
                "duty_key": "customer_tenant_practice",
                "tenant_key": "practice",
            },
        ],
    }


def selected_contract() -> dict:
    duties = declaration()
    duty = projection.resolve_duty(duties, "customer_tenant_practice")
    namespace = projection.selected_namespace(platform_projection(), duty)
    return projection.contract_for(duty, namespace)


def success_receipt(contract: dict, operation: str) -> dict:
    return {
        "ok": True,
        "status": "passed",
        "operation": operation,
        "database": contract["database"],
        "changed": operation == "apply",
        "namespace": dict(contract["namespace"]),
        "environment_role": contract["environment_role"],
        "bound_tenant_key": contract["tenant_key"],
    }


class TenantNamespaceProjectionTests(unittest.TestCase):
    def test_only_one_active_namespace_for_the_customer_duty_is_selected(self):
        duty = projection.resolve_duty(declaration(), "customer_tenant_practice")
        namespace = projection.selected_namespace(platform_projection(), duty)
        self.assertEqual(namespace["namespace_id"], "ns_000000000003")
        self.assertEqual(namespace["alias"], "practice")
        self.assertEqual(namespace["tenant_key"], "practice")

    def test_preopening_namespace_binds_identity_before_public_entry(self):
        duty = projection.resolve_duty(declaration(), "customer_tenant_practice")
        control_projection = platform_projection()
        for state in ("declared", "provisioned"):
            with self.subTest(state=state):
                control_projection["namespaces"][2]["lifecycle_state"] = state
                selected = projection.selected_namespace(control_projection, duty)
                self.assertEqual(selected["lifecycle_state"], state)
                public = projection.projection_entry.validate_projection(control_projection, "daily-dev")
                self.assertNotIn("practice", {row["alias"] for row in public})

    def test_inactive_or_ambiguous_customer_namespace_fails_closed(self):
        duty = projection.resolve_duty(declaration(), "customer_tenant_practice")
        inactive = platform_projection()
        inactive["namespaces"][2]["lifecycle_state"] = "suspended"
        with self.assertRaisesRegex(
            projection.TenantNamespaceProjectionError,
            "outside the opening and active lifecycle",
        ):
            projection.selected_namespace(inactive, duty)
        duplicate = platform_projection()
        duplicate["namespaces"].append(dict(duplicate["namespaces"][2]))
        with self.assertRaisesRegex(
            projection.TenantNamespaceProjectionError,
            "exactly one namespace",
        ):
            projection.selected_namespace(duplicate, duty)

    def test_non_customer_or_missing_tenant_identity_is_rejected(self):
        with self.assertRaisesRegex(
            projection.TenantNamespaceProjectionError,
            "only a customer",
        ):
            projection.resolve_duty(declaration(), "demo")
        duties = declaration()
        practice = next(
            row for row in duties["duties"]
            if row["duty"] == "customer_tenant_practice"
        )
        practice["tenant_key"] = ""
        with self.assertRaisesRegex(
            projection.TenantNamespaceProjectionError,
            "tenant key",
        ):
            projection.resolve_duty(duties, "customer_tenant_practice")

    def test_tenant_key_audience_alias_kind_and_namespace_id_are_exact(self):
        duty = projection.resolve_duty(declaration(), "customer_tenant_practice")
        for key, value, pattern in (
            ("tenant_key", "other", "tenant key"),
            ("audience", "platform-admin", "audience"),
            ("alias_kind", "subdomain", "alias kind"),
            ("namespace_id", "not-a-namespace", "identity"),
        ):
            payload = platform_projection()
            payload["namespaces"][2][key] = value
            with self.subTest(key=key), self.assertRaisesRegex(
                projection.TenantNamespaceProjectionError,
                pattern,
            ):
                projection.selected_namespace(payload, duty)

    def test_remote_command_uses_the_customer_odoo_container(self):
        duty = projection.resolve_duty(declaration(), "customer_tenant_practice")
        container, database = projection.target_identity(duty)
        command = projection.remote_command(container, database)
        self.assertEqual(container, "sc-tenant-practice-dev-odoo-1")
        self.assertEqual(database, "sc_tenant_practice_dev")
        self.assertIn("docker exec -i", command)
        self.assertIn(container, command)
        self.assertNotIn("sc-tenant-practice-dev-db-1", command)
        self.assertNotIn("sc-platform-control-dev-odoo-1", command)

    def test_embedded_apply_program_is_python_source(self):
        contract = selected_contract()
        source = projection.remote_script("apply", contract)
        compile(source, "<tenant-namespace-projection>", "exec")
        self.assertIn("sc.tenant.bound_tenant_key", source)
        self.assertIn("declare_environment_role", source)
        self.assertIn(projection.MARKER, source)

    def test_execute_binds_platform_projection_to_the_exact_tenant_receipt(self):
        contract = selected_contract()
        stdout = projection.MARKER + json.dumps(success_receipt(contract, "apply"))
        completed = types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")
        with mock.patch.object(
            projection.duty_identity,
            "load_declaration",
            return_value=declaration(),
        ), mock.patch.object(
            projection.projection_entry,
            "fetch_projection",
            return_value=platform_projection(),
        ), mock.patch.object(
            projection.subprocess,
            "run",
            return_value=completed,
        ) as run:
            report = projection.execute(
                ssh_host="sc-root",
                declaration_path=ROOT / "config/ops/daily_runtime_database_duties.v1.json",
                duty_name="customer_tenant_practice",
                environment_id="daily-dev",
                operation="apply",
            )
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["receipt"]["namespace"]["alias"], "practice")
        self.assertEqual(len(report["source_sha256"]), 64)
        command = run.call_args.args[0][-1]
        self.assertIn("sc-tenant-practice-dev-odoo-1", command)

    def test_receipt_mismatch_fails_closed(self):
        contract = selected_contract()
        cases = (
            (
                lambda value: value.update(status="failed"),
                "not successful",
            ),
            (
                lambda value: value.update(database="sc_demo"),
                "another database",
            ),
            (
                lambda value: value["namespace"].update(alias="demo"),
                "namespace disagrees",
            ),
            (
                lambda value: value.update(environment_role="demo"),
                "environment role",
            ),
            (
                lambda value: value.update(bound_tenant_key="other"),
                "tenant key",
            ),
        )
        for mutate, pattern in cases:
            payload = success_receipt(contract, "apply")
            mutate(payload)
            with self.subTest(pattern=pattern), self.assertRaisesRegex(
                projection.TenantNamespaceProjectionError,
                pattern,
            ):
                projection.validate_receipt(payload, contract, "apply")

    def test_apply_confirmation_is_required_before_projection(self):
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "--ssh-host",
                "sc-root",
                "--declaration",
                str(ROOT / "config/ops/daily_runtime_database_duties.v1.json"),
                "--duty",
                "customer_tenant_practice",
                "--environment-id",
                "daily-dev",
                "--operation",
                "apply",
                "--evidence",
                str(Path(directory) / "evidence.json"),
            ]
            with mock.patch.dict(os.environ, {projection.CONFIRM_ENV: ""}), \
                 mock.patch.object(projection, "execute") as execute, \
                 mock.patch("sys.stderr"):
                self.assertEqual(projection.main(argv), 2)
                execute.assert_not_called()

    def test_real_file_can_be_executed_as_a_script(self):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/ops/daily_runtime_tenant_namespace_projection.py"),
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
