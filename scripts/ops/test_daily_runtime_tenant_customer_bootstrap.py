#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.ops import daily_runtime_tenant_customer_bootstrap as bootstrap


ROOT = Path(__file__).resolve().parents[2]


def manifest(password="practice-secret") -> dict:
    return {
        "schema_version": bootstrap.SCHEMA_VERSION,
        "tenant_key": "practice",
        "source_module": "practice_bootstrap",
        "source_external_key": "practice-first-business-admin",
        "company": {"name": "Practice 企业"},
        "admin": {
            "login": "admin",
            "name": "Practice 业务管理员",
            "email": "admin@practice.invalid",
            "group_xmlids": [
                "smart_construction_core.group_sc_cap_business_config_admin",
            ],
            "forbidden_group_xmlids": [
                "base.group_system",
                "smart_core.group_smart_core_tenant_payload_importer",
            ],
        },
        "password_sha256": hashlib.sha256(password.encode()).hexdigest(),
        "protected_models": [
            "project.project",
            "project.task",
            "construction.contract",
            "project.settlement",
            "payment.request",
        ],
    }


def declaration() -> dict:
    return {
        "ops_root": "/opt/projects/secure/daily-runtime-duties",
        "duties": [{
            "duty": "customer_tenant_practice",
            "database": "sc_tenant_practice_dev",
            "environment_id": "daily-dev-practice",
            "tenant_key": "practice",
            "data_purpose": "customer",
            "cluster": {"compose_project": "sc-tenant-practice-dev"},
            "stack": {"services": ["db", "redis", "odoo", "nginx"]},
        }],
    }


class TenantCustomerBootstrapTests(unittest.TestCase):
    def write_manifest(self, directory: str, payload: dict) -> tuple[Path, Path, Path]:
        root = Path(directory)
        manifest_path = root / "manifest.json"
        manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        private_key = root / "private.pem"
        public_key = root / "public.pem"
        signature = root / "signature"
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ED25519", "-out", str(private_key)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        subprocess.run(
            ["openssl", "pkey", "-in", str(private_key), "-pubout", "-out", str(public_key)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        message = root / "manifest.canonical"
        message.write_bytes(bootstrap.canonical_manifest(payload))
        subprocess.run(
            [
                "openssl", "pkeyutl", "-sign", "-inkey", str(private_key),
                "-rawin", "-in", str(message), "-out", str(signature),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return manifest_path, signature, public_key

    def test_signed_manifest_is_accepted_and_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, signature, public_key = self.write_manifest(directory, manifest())
            payload = bootstrap.load_manifest(manifest_path)
            bootstrap.verify_signature(payload, signature, public_key)
            payload["company"]["name"] = "Tampered"
            with self.assertRaisesRegex(bootstrap.BootstrapError, "signature"):
                bootstrap.verify_signature(payload, signature, public_key)

    def test_product_module_cannot_claim_customer_bootstrap(self):
        payload = manifest()
        payload["source_module"] = "smart_core"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(bootstrap.BootstrapError, "impersonate"):
                bootstrap.load_manifest(path)

    def test_only_customer_dev_duty_is_accepted(self):
        duties = declaration()
        duty = bootstrap.resolve_duty(duties, "customer_tenant_practice")
        self.assertEqual(duty["database"], "sc_tenant_practice_dev")
        duties["duties"][0]["environment_id"] = "daily-prod-practice"
        with self.assertRaisesRegex(bootstrap.BootstrapError, "development"):
            bootstrap.resolve_duty(duties, "customer_tenant_practice")

    def test_environment_password_must_match_signed_digest(self):
        contract = bootstrap.runtime_contract(
            manifest(),
            {"ADMIN_PASSWD": "practice-secret", "SC_BOOTSTRAP_LOGIN": "admin"},
            "c" * 64,
        )
        self.assertEqual(contract["admin_password"], "practice-secret")
        with self.assertRaisesRegex(bootstrap.BootstrapError, "password_sha256"):
            bootstrap.runtime_contract(
                manifest(),
                {"ADMIN_PASSWD": "wrong", "SC_BOOTSTRAP_LOGIN": "admin"},
                "c" * 64,
            )

    def test_remote_command_binds_target_and_capability(self):
        duty = bootstrap.resolve_duty(declaration(), "customer_tenant_practice")
        contract = bootstrap.runtime_contract(
            manifest(),
            {"ADMIN_PASSWD": "practice-secret", "SC_BOOTSTRAP_LOGIN": "admin"},
            "c" * 64,
        )
        command = bootstrap.remote_command(duty, contract)
        self.assertIn("sc-tenant-practice-dev-odoo-1", command)
        self.assertIn("sc_tenant_practice_dev", command)
        self.assertIn("SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY", command)
        self.assertNotIn("practice-secret", command)

    def test_capability_requires_the_signed_import_hex_length(self):
        with self.assertRaisesRegex(bootstrap.BootstrapError, "64 lowercase hex"):
            bootstrap.runtime_contract(
                manifest(),
                {"ADMIN_PASSWD": "practice-secret", "SC_BOOTSTRAP_LOGIN": "admin"},
                "c" * 32,
            )

    def test_embedded_program_compiles(self):
        contract = bootstrap.runtime_contract(
            manifest(),
            {"ADMIN_PASSWD": "practice-secret", "SC_BOOTSTRAP_LOGIN": "admin"},
            "c" * 64,
        )
        contract["database"] = "sc_tenant_practice_dev"
        source = bootstrap.remote_script("apply", contract)
        compile(source, "<tenant-customer-bootstrap>", "exec")
        self.assertIn("sc_tenant_payload_import", source)
        self.assertIn("sc.tenant.company.registration", source)
        self.assertIn("env(\n            user=admin,", source)
        self.assertNotIn("env(user=admin).with_context", source)
        self.assertIn("admin.with_user(admin)._check_credentials", source)
        self.assertIn('{"interactive": False}', source)
        self.assertNotIn("verify(password, admin.password)", source)
        self.assertIn("registration = Registration.browse(registration.id)", source)
        self.assertIn("env.cr.commit()\n    env.registry.signal_changes()", source)
        self.assertIn("import_product_default_roles(company_ids=[company.id])", source)
        self.assertIn("TCB_DEFAULT_ROLE_CATALOG_MISMATCH", source)
        self.assertIn("params.set_param(\"sc.tenant.bound_tenant_key\"", source)
        self.assertIn('if operation != "apply":\n        raise RuntimeError("TCB_TENANT_KEY_MISMATCH")', source)
        self.assertIn("if bound_tenant_key:\n        raise RuntimeError(\"TCB_TENANT_KEY_MISMATCH\")", source)

    def test_receipt_requires_company_registration_password_and_clean_counts(self):
        duty = bootstrap.resolve_duty(declaration(), "customer_tenant_practice")
        contract = bootstrap.runtime_contract(
            manifest(),
            {"ADMIN_PASSWD": "practice-secret", "SC_BOOTSTRAP_LOGIN": "admin"},
            "c" * 64,
        )
        contract["database"] = "sc_tenant_practice_dev"
        receipt = {
            "ok": True,
            "status": "passed",
            "operation": "apply",
            "database": "sc_tenant_practice_dev",
            "tenant_key": "practice",
            "bound_tenant_key": "practice",
            "company": {"id": 7, "name": "Practice 企业", "is_platform_bootstrap_company": False},
            "registration": {
                "tenant_key": "practice",
                "data_purpose": "customer",
                "source_module": "practice_bootstrap",
                "source_external_key": "practice-first-business-admin",
                "active": True,
            },
            "admin": {
                "login": "admin",
                "password_verified": True,
                "company_ids": [7],
                "effective_group_xmlids": [
                    "smart_construction_core.group_sc_cap_business_config_admin",
                ],
            },
            "default_roles": {
                "count": 2,
                "codes": ["pm", "project_member"],
                "import_result": {"created_roles": 2},
            },
            "before_counts": {"project.project": 0},
            "after_counts": {"project.project": 0},
        }
        bootstrap.validate_receipt(receipt, contract, "apply", duty)
        receipt["bound_tenant_key"] = "another-tenant"
        with self.assertRaisesRegex(bootstrap.BootstrapError, "bind the signed tenant"):
            bootstrap.validate_receipt(receipt, contract, "apply", duty)
        receipt["bound_tenant_key"] = "practice"
        receipt["admin"]["effective_group_xmlids"].append("base.group_system")
        with self.assertRaisesRegex(bootstrap.BootstrapError, "administrator"):
            bootstrap.validate_receipt(receipt, contract, "apply", duty)

    def test_apply_confirmation_precedes_remote_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(ROOT / "config/ops/daily_runtime_database_duties.v1.json"),
                "--duty", "customer_tenant_practice",
                "--manifest", str(Path(directory) / "manifest.json"),
                "--signature", str(Path(directory) / "signature"),
                "--public-key", str(Path(directory) / "public.pem"),
                "--operation", "apply",
                "--evidence", str(Path(directory) / "evidence.json"),
            ]
            with mock.patch.dict(os.environ, {bootstrap.CONFIRM_ENV: ""}), \
                 mock.patch.object(bootstrap, "execute") as execute, \
                 mock.patch("sys.stderr"):
                self.assertEqual(bootstrap.main(argv), 2)
                execute.assert_not_called()

    def test_reset_confirmation_precedes_remote_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "entry.json"
            entry.write_text("{}", encoding="utf-8")
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(ROOT / "config/ops/daily_runtime_database_duties.v1.json"),
                "--duty", "customer_tenant_dev",
                "--manifest", str(root / "manifest.json"),
                "--signature", str(root / "signature"),
                "--public-key", str(root / "public.pem"),
                "--operation", "reset",
                "--entry", str(entry),
                "--expected-sha", "a" * 40,
                "--evidence", str(root / "evidence.json"),
            ]
            environment = {
                bootstrap.CONFIRM_ENV: bootstrap.CONFIRM_VALUE,
                bootstrap.RESET_CONFIRM_ENV: "",
            }
            with mock.patch.dict(os.environ, environment, clear=False), \
                 mock.patch.object(bootstrap, "execute") as execute, \
                 mock.patch("sys.stderr"):
                self.assertEqual(bootstrap.main(argv), 2)
                execute.assert_not_called()

    def test_no_backup_reset_requires_its_own_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "entry.json"
            entry.write_text("{}", encoding="utf-8")
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(ROOT / "config/ops/daily_runtime_database_duties.v1.json"),
                "--duty", "customer_tenant_dev",
                "--manifest", str(root / "manifest.json"),
                "--signature", str(root / "signature"),
                "--public-key", str(root / "public.pem"),
                "--operation", "reset",
                "--entry", str(entry),
                "--expected-sha", "a" * 40,
                "--skip-recovery-point",
                "--reset-reason", "synthetic tenant",
                "--evidence", str(root / "evidence.json"),
            ]
            environment = {
                bootstrap.CONFIRM_ENV: bootstrap.CONFIRM_VALUE,
                bootstrap.RESET_CONFIRM_ENV: bootstrap.RESET_CONFIRM_VALUE,
                bootstrap.RESET_SKIP_RECOVERY_CONFIRM_ENV: "",
            }
            with mock.patch.dict(os.environ, environment, clear=False), \
                 mock.patch.object(bootstrap, "execute") as execute, \
                 mock.patch("sys.stderr"):
                self.assertEqual(bootstrap.main(argv), 2)
                execute.assert_not_called()

    def test_database_reset_derives_reviewed_digests_before_the_drop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entry = root / "entry.json"
            entry.write_text("{}", encoding="utf-8")
            evidence = root / "reset-evidence.json"
            calls = []

            def fake_make(target, *, variables, environment):
                calls.append((target, variables, environment))
                if target == "daily.runtime.database.duty.plan":
                    report = Path(variables["DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT"])
                    report.write_text(json.dumps({
                        "declaration_digest": "b" * 64,
                        "entry_digest": "c" * 64,
                    }), encoding="utf-8")
                elif target == "daily.runtime.database.duty.reset":
                    report = Path(variables["DAILY_RUNTIME_DATABASE_DUTY_RESET_REPORT"])
                    report.write_text(
                        json.dumps({"status": "PASS"}),
                        encoding="utf-8",
                    )
                return subprocess.CompletedProcess([], 0, "", "")

            with mock.patch.object(bootstrap, "_run_make", side_effect=fake_make):
                report = bootstrap.database_reset(
                    ssh_host="sc-root",
                    declaration_path=ROOT / "config/ops/daily_runtime_database_duties.v1.json",
                    entry_path=entry,
                    duty_name="customer_tenant_dev",
                    expected_sha="d" * 40,
                    evidence=evidence,
                    skip_recovery_point=True,
                    reset_reason="synthetic tenant reset",
                )
            self.assertEqual(
                [row[0] for row in calls],
                [
                    "daily.runtime.database.duty.plan",
                    "daily.runtime.database.duty.reset",
                ],
            )
            reset = calls[1]
            self.assertEqual(
                reset[1]["DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST"],
                "b" * 64,
            )
            self.assertEqual(
                reset[1]["DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST"],
                "c" * 64,
            )
            self.assertEqual(reset[1]["DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT"], "1")
            self.assertEqual(report["status"], "PASS")

    def test_real_file_can_be_executed_as_script(self):
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        process = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/ops/daily_runtime_tenant_customer_bootstrap.py"),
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
