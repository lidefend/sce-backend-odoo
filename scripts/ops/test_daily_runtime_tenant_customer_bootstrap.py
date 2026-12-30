#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from addons.smart_core.security import first_authorization as policy
from scripts.ops import daily_runtime_tenant_customer_bootstrap as bootstrap


ROOT = Path(__file__).resolve().parents[2]


def manifest(password="practice-secret", tenant_key="practice") -> dict:
    display = "Practice" if tenant_key == "practice" else tenant_key.title()
    issued = datetime.utcnow().replace(microsecond=0) - timedelta(minutes=1)
    valid_until = issued + timedelta(hours=24)
    return {
        "schema_version": bootstrap.SCHEMA_VERSION,
        "tenant_key": tenant_key,
        "source_module": "%s_bootstrap" % tenant_key,
        "source_external_key": "%s-first-business-admin" % tenant_key,
        "company": {"name": "%s 企业" % display},
        "admin": {
            "login": "admin",
            "name": "%s 业务管理员" % display,
            "email": "admin@%s.invalid" % tenant_key,
            "forbidden_group_xmlids": [
                "base.group_system",
                "smart_core.group_smart_core_tenant_payload_importer",
            ],
        },
        "first_authorization": {
            "role_code": "business_config_admin",
            "role_source_digest": "b" * 64,
            "instance_generation": "current",
            "database_uuid": "witnessed",
            "executor_identity_key": "smart_core.svc_tenant_payload_operator_%s" % tenant_key,
            "issued_at_utc": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_until_utc": valid_until.strftime("%Y-%m-%dT%H:%M:%SZ"),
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


def manifest_v1(password="practice-secret", tenant_key="practice") -> dict:
    payload = manifest(password, tenant_key)
    payload["schema_version"] = bootstrap.SCHEMA_VERSION_V1
    payload.pop("first_authorization")
    payload["admin"]["group_xmlids"] = [
        "smart_construction_core.group_sc_cap_business_config_admin",
    ]
    return payload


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
            "payload_operator": {
                "carrier": "unified_onboarding_service_identity",
                "identity_key": "smart_core.svc_tenant_payload_operator_practice",
                "login": "svc_payload_practice",
                "name": "Practice signed import executor",
                "company_xmlid": "base.main_company",
                "authorization_basis": "test signed opening",
                "import_capability": "migrate",
                "expected_account_groups": ["base.group_user"],
                "forbidden_account_groups": [
                    "base.group_system",
                    "base.group_erp_manager",
                    "base.group_allow_export",
                    "smart_core.group_smart_core_admin",
                    "smart_core.group_smart_core_security_admin",
                    "smart_core.group_smart_core_business_config_admin",
                    "smart_core.group_smart_core_data_operator",
                ],
            },
        }],
    }


def multi_declaration() -> dict:
    document = declaration()
    document["duties"].append({
        "duty": "customer_tenant_dev",
        "database": "sc_tenant_secondary_dev",
        "environment_id": "daily-dev-secondary",
        "tenant_key": "tenant_b",
        "data_purpose": "customer",
        "cluster": {"compose_project": "sc-tenant-secondary-dev"},
        "stack": {"services": ["db", "redis", "odoo", "nginx"]},
    })
    return document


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

    def test_v1_manifest_remains_readable_but_cannot_authorize_a_new_opening(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, signature, public_key = self.write_manifest(
                directory,
                manifest_v1(),
            )
            payload = bootstrap.load_manifest(manifest_path)
            bootstrap.verify_signature(payload, signature, public_key)
            with self.assertRaisesRegex(
                bootstrap.BootstrapError,
                "readable but cannot authorize",
            ):
                bootstrap.execute(
                    ssh_host="sc-root",
                    declaration_path=Path("duties.json"),
                    duty_name="customer_tenant_practice",
                    manifest_path=manifest_path,
                    signature_path=signature,
                    public_key_path=public_key,
                    operation="apply",
                )

    def test_signed_v1_manifest_cannot_reserve_a_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, signature, public_key = self.write_manifest(directory, manifest_v1())
            with (
                mock.patch.object(bootstrap, "opening_control") as control,
                self.assertRaisesRegex(bootstrap.BootstrapError, "requires a signed V2"),
            ):
                bootstrap.execute(
                    ssh_host="sc-root", declaration_path=Path("duties.json"),
                    duty_name="customer_tenant_practice", manifest_path=manifest_path,
                    signature_path=signature, public_key_path=public_key, operation="reserve-restore",
                    opening_declaration=declaration(), reconcile_instance_evidence="reviewed-restore",
                    previous_instance_generation="previous",
                )
            control.assert_not_called()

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

    def test_all_customer_dev_selection_is_declaration_driven(self):
        duties = bootstrap.select_customer_dev_duties(multi_declaration())
        self.assertEqual(
            [duty["duty"] for duty in duties],
            ["customer_tenant_dev", "customer_tenant_practice"],
        )
        self.assertEqual(
            [duty["tenant_key"] for duty in duties],
            ["tenant_b", "practice"],
        )
        with self.assertRaisesRegex(bootstrap.BootstrapError, "duplicate"):
            bootstrap.select_customer_dev_duties(
                multi_declaration(),
                ["customer_tenant_dev", "customer_tenant_dev"],
            )
        with self.assertRaisesRegex(bootstrap.BootstrapError, "undeclared"):
            bootstrap.select_customer_dev_duties(
                multi_declaration(),
                ["customer_tenant_unknown"],
            )

    def test_batch_carrier_paths_are_bound_to_tenant_key(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            duty = bootstrap.resolve_duty(declaration(), "customer_tenant_practice")
            carrier = root / "practice"
            carrier.mkdir()
            for name in ("manifest.json", "signature", "public.pem"):
                (carrier / name).write_text("{}", encoding="utf-8")
            paths = bootstrap.carrier_paths(root, duty)
            self.assertEqual(paths["manifest"], carrier / "manifest.json")
            self.assertEqual(paths["signature"], carrier / "signature")
            self.assertEqual(paths["public_key"], carrier / "public.pem")
            (carrier / "signature").unlink()
            with self.assertRaisesRegex(bootstrap.BootstrapError, "signature"):
                bootstrap.carrier_paths(root, duty)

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
        self.assertIn("assert_signed_import_executor", source)
        self.assertIn("_create_first_authorization", source)
        self.assertNotIn("group_sc_cap_business_config_admin", source)
        self.assertIn("admin.with_user(admin)._check_credentials", source)
        self.assertIn('{"interactive": False}', source)
        self.assertNotIn("verify(password, admin.password)", source)
        self.assertIn("registration = Registration.browse(registration.id)", source)
        self.assertIn("env.cr.commit()\n    env.registry.signal_changes()", source)
        self.assertIn("import_product_default_roles(company_ids=[company.id])", source)
        self.assertIn("TCB_DEFAULT_ROLE_CATALOG_MISMATCH", source)
        self.assertIn('row.get("enterprise_role") is True', source)

    def test_embedded_readback_distinguishes_initial_registration_from_same_tenant_companies(self):
        contract = manifest()
        source = bootstrap.remote_script("readback", contract)
        start = source.index("tenant_registration_domain = [")
        end = source.index('if operation == "readback" and contract.get("managed_opening") and not registrations:')
        select_initial = source[start:end]
        start = source.index("tenant_companies = Registration.search(")
        end = source.index("after_counts = {", start)
        select_tenant_companies = source[start:end]

        class Records(list):
            @property
            def active(self):
                return self[0].active

        class Registrations:
            def __init__(self, rows):
                self.rows = rows

            def search(self, domain, limit=None, order=None):
                def matches(row):
                    return all(
                        (getattr(row, field) == value) == (operation == "=")
                        for field, operation, value in domain
                    )

                rows = Records(row for row in self.rows if matches(row))
                if order == "company_id":
                    rows.sort(key=lambda row: row.company_id.id)
                return Records(rows[:limit])

            def search_count(self, domain):
                return len(self.search(domain))

        def record(company_id, *, initial=False, tenant_key="practice", active=True, carrier=False):
            return SimpleNamespace(
                id=company_id + 10,
                company_id=SimpleNamespace(id=company_id, is_platform_bootstrap_company=carrier),
                tenant_key=tenant_key, data_purpose="customer", active=active,
                source_module=contract["source_module"] if initial else "subsidiary",
                source_external_key=contract["source_external_key"] if initial else f"company-{company_id}",
            )

        first, second, inactive = record(1, initial=True), record(2), record(3, active=False)
        namespace = {"Registration": Registrations([second, first, inactive]), "contract": contract}
        exec(select_initial, namespace)
        self.assertEqual(namespace["registrations"], [first])
        namespace["registration"] = first
        exec(select_tenant_companies, namespace)
        self.assertEqual(namespace["tenant_companies"], [first, second])

        for rows, error in (
            ([first, record(4, initial=True)], "TCB_REGISTRATION_NOT_UNIQUE"),
            ([second], "TCB_INITIAL_REGISTRATION_MISMATCH"),
            ([record(1, initial=True, active=False), second], "TCB_INITIAL_REGISTRATION_INACTIVE"),
            ([first, second, record(4, tenant_key="foreign")], "TCB_REGISTRATION_TENANT_MISMATCH"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(RuntimeError, error):
                exec(select_initial, {"Registration": Registrations(rows), "contract": contract})

        namespace["Registration"] = Registrations([first, record(5, carrier=True)])
        with self.assertRaisesRegex(RuntimeError, "TCB_TENANT_COMPANY_READBACK_FAILED"):
            exec(select_tenant_companies, namespace)

    def test_tenant_owner_transport_waits_for_local_approval_and_spends_only_the_exact_receipt(self):
        signed = {
            "tenant_key": "practice", "database": "sc_tenant_practice_dev",
            "operation": "tenant_owner_grant", "authorization_id": "verified-task",
        }
        duty = {"tenant_key": signed["tenant_key"], "database": signed["database"]}
        approval = {
            "state": "approved", "authorized_operations": [signed["operation"]],
            "tenant_key": duty["tenant_key"], "db_name": duty["database"], "subject_checksum": "approved-subject",
        }
        pending = {"batch_id": 12, "assignment_id": 13, "batch_state": "preview", "assignment_state": "draft",
                   "approval_status": "waiting", "readiness": None}
        with (
            mock.patch.object(bootstrap, "assert_exact_deployed_duties") as assert_duties,
            mock.patch.object(bootstrap, "first_authorization_policy", return_value=SimpleNamespace(
                tenant_owner_subject=lambda scope: "approved-subject",
            )),
            mock.patch.object(bootstrap, "opening_control", return_value=approval) as platform,
            mock.patch.object(bootstrap, "run_tenant_owner_customer", return_value=pending) as customer,
        ):
            result = bootstrap.execute_tenant_owner("host", {}, duty, signed, "a" * 40)
            self.assertEqual(result["status"], "PENDING_AUTHORIZATION")
            assert_duties.assert_called_once_with("host", {}, duty, "a" * 40)
            self.assertEqual([call.args[3] for call in platform.call_args_list], ["tenant_owner_approval"])
            customer.assert_called_once()

            readiness = {"batch_id": 12, "assignment_id": 13, "approval_id": 14, "review_state": "validated"}
            consumption = {"status": "consumed", "operation": signed["operation"], "operation_id": 15,
                           "authorization_id": signed["authorization_id"], "subject_sha256": "approved-subject",
                           "readiness": readiness}
            done = dict(pending, batch_state="done", assignment_state="active", consumption_id=15, authority_event_id=16)
            platform.side_effect = [approval, consumption]
            customer.side_effect = [dict(pending, readiness=readiness), done]
            self.assertEqual(bootstrap.execute_tenant_owner("host", {}, duty, signed, "a" * 40)["status"], "PASS")
            self.assertEqual(customer.call_args.kwargs["consumption"], consumption)

            platform.side_effect = [approval, dict(consumption, subject_sha256="other-subject")]
            customer.side_effect = [dict(pending, readiness=readiness)]
            customer.reset_mock()
            with self.assertRaisesRegex(bootstrap.BootstrapError, "platform consumption"):
                bootstrap.execute_tenant_owner("host", {}, duty, signed, "a" * 40)
            customer.assert_called_once()

    def test_tenant_owner_customer_transport_uses_guarded_shell_without_account_credentials(self):
        payload = {"batch_id": 9, "assignment_id": 10, "batch_state": "preview"}
        signed = {"tenant_key": "practice", "database": "sc_tenant_practice_dev"}
        with mock.patch.object(bootstrap, "_run_tenant_opening", return_value=payload) as runner:
            self.assertEqual(bootstrap.run_tenant_owner_customer("host", {}, signed, "a" * 40, {}), payload)
            args = runner.call_args.args
            self.assertEqual(set(args[2]), {"maintenance_capability"})
            self.assertNotIn("password", args[3])
            self.assertIn("change._prepare_tenant_owner", args[3])
            self.assertIn("change._finalize_tenant_owner", args[3])
            compile(args[3], "<tenant-owner-customer>", "exec")

    def test_platform_proof_refuses_unverified_enterprise_initialization(self):
        with mock.patch.object(bootstrap.subprocess, "run") as remote:
            with self.assertRaisesRegex(bootstrap.BootstrapError, "enterprise initialization"):
                bootstrap.publish_opening_proof("sc-root", {}, {}, {})
        remote.assert_not_called()

    def test_platform_proof_writes_only_minimal_verified_tenant_binding(self):
        control = {"duty": "platform_control", "database": "sc_platform_control",
                   "cluster": {"compose_project": "sc-platform-control-dev"}}
        duty = {"duty": "customer_tenant_practice", "database": "sc_tenant_practice_dev", "tenant_key": "practice"}
        receipt = {
            "company": {"id": 11}, "registration": {"id": 12},
            "admin": {"id": 13, "password": "do-not-forward"},
            "instance_generation": "00000000-0000-4000-8000-000000000001",
            "database_uuid": "00000000-0000-4000-8000-000000000002",
            "first_authorization": {
                "change_id": 21,
                "task_id": 5,
                "origin_generation": "signed-opening-generation",
                "assignment_id": 22,
                "beneficiary_id": 13,
                "role_id": 23,
                "role_version_id": 24,
                "role_code": "business_config_admin",
                "state": "completed",
                "effective": True,
            },
            "enterprise_initialization_allowed": True,
        }
        result = mock.Mock(returncode=0, stdout='PLATFORM_BUSINESS_OPENING="ns_0123456789ab"\n')
        with mock.patch.object(bootstrap.subprocess, "run", return_value=result) as remote:
            published = bootstrap.publish_opening_proof("sc-root", {"duties": [control]}, duty, receipt)
        self.assertEqual(published, {"namespace_id": "ns_0123456789ab", "verified": True})
        args, kwargs = remote.call_args
        self.assertIn("sc-platform-control-dev-odoo-1", args[0][-1])
        self.assertIn("sc_tenant_practice_dev", kwargs["input"])
        self.assertIn(receipt["instance_generation"], kwargs["input"])
        self.assertIn(receipt["database_uuid"], kwargs["input"])
        self.assertNotIn("do-not-forward", kwargs["input"])
        compile(kwargs["input"], "<platform-opening-proof>", "exec")

    def test_different_generation_is_not_a_matching_receipt(self):
        contract = {"tenant_key": "practice", "instance_generation": "current", "database_uuid": "same-db"}
        receipt = {
            "ok": True, "status": "passed", "operation": "readback", "database": "tenant",
            "tenant_key": "practice", "instance_generation": "previous", "database_uuid": "same-db",
        }
        with self.assertRaisesRegex(bootstrap.BootstrapError, "another database instance"):
            bootstrap.validate_receipt(receipt, contract, "readback", {"database": "tenant"})

    def test_apply_without_publication_checks_the_current_instance(self):
        configured = declaration()
        duty = configured["duties"][0]
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, signature, public_key = self.write_manifest(directory, manifest())
            claim = {
                "job_id": 7,
                "attempt": "apply",
                "instance_generation": "current",
                "database_uuid": "witnessed",
            }
            options = dict(ssh_host="sc-root", declaration_path=Path("duties.json"), duty_name=duty["duty"],
                           manifest_path=manifest_path, signature_path=signature, public_key_path=public_key,
                           operation="apply", opening_declaration=configured,
                           opening_claim=claim)
            with (
                mock.patch.object(bootstrap, "read_duty_env", return_value=(
                    Path("carrier.env"), {"DB_NAME": duty["database"], "SC_DEMO_USER_PASSWORD": "practice-secret"},
                )),
                mock.patch.object(bootstrap, "runtime_contract", return_value={"tenant_key": "practice"}),
                mock.patch.object(bootstrap, "opening_control") as control,
                mock.patch.object(bootstrap, "validate_receipt"),
                mock.patch.object(bootstrap, "_run_tenant_opening", return_value={}) as opening,
                mock.patch.object(bootstrap, "publish_opening_proof") as publish,
            ):
                control.return_value = {"generation": "current"}
                with self.assertRaisesRegex(bootstrap.BootstrapError, "database instance"):
                    bootstrap.execute(**options)
                opening.assert_not_called()
                control.side_effect = [
                    {"generation": "current", "database_uuid": "witnessed"},
                    {"job_id": 7, "receipt_source_task_id": 3},
                ]
                bootstrap.execute(**options)
                self.assertEqual(opening.call_args.args[2]["authorization_task_id"], 3)
                self.assertEqual(opening.call_args.args[2]["instance_generation"], "current")
                self.assertEqual(opening.call_args.args[2]["database_uuid"], "witnessed")
                publish.assert_not_called()

    def test_reconciliation_projects_the_observed_predecessor_only_while_pending(self):
        configured = declaration()
        duty = configured["duties"][0]
        payload = {"instance_generation": "witnessed-predecessor", "database_uuid": "same-db",
                   "enterprise_initialization_allowed": True}
        pending = {"generation": "current", "operation": "restore", "evidence_ref": "restore-1",
                   "previous_generation": "witnessed-predecessor"}
        bound = {**pending, "database_uuid": "same-db"}
        with tempfile.TemporaryDirectory() as directory:
            signed = manifest()
            signed["first_authorization"]["database_uuid"] = "same-db"
            signed["restore"] = {
                "evidence_ref": "restore-1", "previous_instance_generation": "witnessed-predecessor",
                "role_state": "active",
            }
            manifest_path, signature, public_key = self.write_manifest(directory, signed)
            options = dict(ssh_host="sc-root", declaration_path=Path("duties.json"), duty_name=duty["duty"],
                           manifest_path=manifest_path, signature_path=signature, public_key_path=public_key,
                           operation="readback", publish_platform_proof=True, opening_declaration=configured,
                           reconcile_instance_evidence="restore-1")
            with (
                mock.patch.object(bootstrap, "read_duty_env", return_value=(Path("carrier.env"), {"DB_NAME": duty["database"]})),
                mock.patch.object(bootstrap, "runtime_contract", side_effect=lambda *args: {"tenant_key": "practice"}),
                mock.patch.object(bootstrap, "_run_tenant_opening", return_value=payload),
                mock.patch.object(bootstrap, "validate_receipt"),
                mock.patch.object(bootstrap, "publish_opening_proof"),
                mock.patch.object(bootstrap, "opening_control") as control,
                mock.patch.object(bootstrap, "project_opening_instance") as project,
            ):
                control.side_effect = [
                    {"binding": pending, "previous_opening": {}}, bound,
                    {"binding": bound, "previous_opening": {}},
                ]
                bootstrap.execute(**options)
                project.assert_called_once_with("sc-root", duty, "current", "same-db", "witnessed-predecessor")
                project.reset_mock()
                bootstrap.execute(**options)
                project.assert_not_called()
                control.side_effect = [{"binding": {**pending, "generation": "unrelated"}, "previous_opening": {}}]
                with self.assertRaisesRegex(bootstrap.BootstrapError, "does not match the reserved instance"):
                    bootstrap.execute(**options)
                project.assert_not_called()

    def dispatch_fixture(self, document, sha):
        control = {
            "duty": "platform_control", "database": "sc_platform_control",
            "cluster": {"compose_project": "sc-platform-control-dev"},
            "stack": {"product_root": "/opt/sce/control"},
        }
        for duty in document["duties"]:
            duty["stack"]["product_root"] = "/opt/sce/product"
        document["duties"].append(control)

        def observed_version(host, command):
            if command.startswith("git "):
                return mock.Mock(returncode=0, stdout=sha)
            selected = next(duty for duty in document["duties"]
                            if duty["cluster"]["compose_project"] + "-odoo-1" in command)
            return mock.Mock(returncode=0, stdout="\n".join([selected["database"], sha, "2.0.0-rc.16"]))
        return observed_version

    def test_signed_role_supplement_is_limited_to_the_verified_legacy_instance(self):
        configured = declaration()
        duty = configured["duties"][0]
        sha = "f" * 40
        observed_version = self.dispatch_fixture(configured, sha)
        issued = datetime.utcnow() - timedelta(minutes=1)
        signed = {
            "schema_version": "tenant_role_supplement.v1",
            "authorization_id": "00000000-0000-4000-8000-000000000001",
            "tenant_key": duty["tenant_key"], "namespace_id": "ns_0123456789ab",
            "instance_generation": "00000000-0000-4000-8000-000000000002",
            "database_uuid": "00000000-0000-4000-8000-000000000003", "database_oid": "12345",
            "company_id": 1, "registration_id": 2, "beneficiary_id": 3,
            "assignment_id": 4, "role_version_id": 5, "role_code": "executive",
            "role_source_digest": "a" * 64, "executor_identity_key": duty["payload_operator"]["identity_key"],
            "evidence_ref": "isolated/role-supplement",
            "issued_at_utc": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_until_utc": (issued + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        witness = {
            "company_id": 1, "registration_id": 2, "admin_id": 3, "database_oid": "12345",
            "historical_receipt_sha256": "b" * 64,
        }
        scope = {
            "namespace_id": signed["namespace_id"], "historical_receipt_sha256": "b" * 64,
            "binding": {"operation": "reconcile", "generation": signed["instance_generation"],
                        "database_uuid": signed["database_uuid"], "reconciliation": witness},
        }

        def revision_readback(host, command):
            result = observed_version(host, command)
            return mock.Mock(returncode=0, stdout="\n".join(result.stdout.splitlines()[:2]))

        with (
            tempfile.TemporaryDirectory() as directory,
            mock.patch.object(bootstrap, "_ssh", side_effect=revision_readback),
            mock.patch.object(bootstrap, "opening_control") as control,
            mock.patch.object(bootstrap, "_run_tenant_opening") as tenant,
            mock.patch.dict(os.environ, {bootstrap.SUPPLEMENT_CONFIRM_ENV: bootstrap.SUPPLEMENT_CONFIRM_VALUE}),
        ):
            doc, signature, public_key = self.write_manifest(directory, signed)
            subject = bootstrap.supplement_subject(signed, hashlib.sha256(public_key.read_bytes()).hexdigest())
            approval = {
                "access_id": 22, "state": "approved", "db_name": duty["database"], "tenant_key": duty["tenant_key"],
                "operator_identity_key": signed["executor_identity_key"], "authorized_operations": ["role_supplement"],
                "subject_checksum": subject, "evidence_reference": signed["evidence_ref"], "approved_by": "reviewer",
                "requested_by": "requester", "valid_from": issued.strftime("%Y-%m-%d %H:%M:%S"),
                "valid_until": (issued + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"),
            }
            control.side_effect = lambda host, declared, duty, method, **kwargs: (
                scope if method == "legacy_reconciliation" else [approval]
            )
            inputs = dict(
                ssh_host="sc-root", declaration_path=Path("duties.json"), duty_name=duty["duty"],
                manifest_path=doc, signature_path=signature, public_key_path=public_key, expected_sha=sha,
                opening_declaration=configured,
            )
            tenant.return_value = {
                "authorization_id": signed["authorization_id"], "assignment_id": 4,
                "writes": False, "batch_id": None, "batch_state": None,
            }
            self.assertEqual(bootstrap.execute(**inputs, operation="supplement-role-plan")["status"], "PASS")
            self.assertEqual(tenant.call_args.args[2], {"maintenance_capability": ""})
            tenant.reset_mock()
            duty["payload_operator"]["identity_key"] = "smart_core.another_operator"
            with self.assertRaisesRegex(bootstrap.BootstrapError, "declared duty operator"):
                bootstrap.execute(**inputs, operation="supplement-role-plan")
            duty["payload_operator"]["identity_key"] = signed["executor_identity_key"]
            approval["subject_checksum"] = "0" * 64
            with self.assertRaisesRegex(bootstrap.BootstrapError, "independent platform approval"):
                bootstrap.execute(**inputs, operation="supplement-role-plan")
            approval["subject_checksum"] = subject
            witness["admin_id"] = 99
            with self.assertRaisesRegex(bootstrap.BootstrapError, "administrator"):
                bootstrap.execute(**inputs, operation="supplement-role")
            tenant.assert_not_called()
            witness["admin_id"] = 3
            tenant.return_value.update(
                writes=True, batch_id=10, batch_state="preview", approval_status="pending",
                original_platform_approval_active=True,
            )
            receipt = bootstrap.execute(**inputs, operation="supplement-role")
            self.assertEqual(receipt["status"], "PENDING_AUTHORIZATION")
            self.assertTrue(tenant.call_args.args[2]["maintenance_capability"])
            self.assertEqual(receipt["queried_platform_approval_id"], 22)
            approval.update(access_id=23)
            tenant.return_value.update(
                writes=False, approval_status="validated", original_platform_approval_active=False,
                original_platform_approval={"approval_id": 22, "subject_sha256": subject},
            )
            receipt = bootstrap.execute(**inputs, operation="supplement-role")
            self.assertEqual(receipt["status"], "PLATFORM_APPROVAL_INACTIVE")
            self.assertEqual(receipt["queried_platform_approval_id"], 23)
            self.assertEqual(receipt["original_platform_approval"]["approval_id"], 22)
            self.assertFalse(receipt["writes"])

            # The early read still reports the original approval as active.
            # Only the post-review platform transaction decides consumption.
            approval.update(access_id=22)
            readiness = {"approval_id": 22, "review_state": "validated"}
            prepared = {**tenant.return_value, "readiness": readiness, "original_platform_approval_active": True}
            timeline = mock.Mock()
            timeline.attach_mock(control, "platform")
            timeline.attach_mock(tenant, "customer")
            timeline.reset_mock()
            tenant.return_value = prepared
            control.side_effect = lambda host, declared, duty, method, **kwargs: {
                "legacy_reconciliation": scope, "supplement_approval": [approval],
                "supplement_consume": {"status": "inactive"},
            }[method]
            receipt = bootstrap.execute(**inputs, operation="supplement-role")
            self.assertEqual([call[0] for call in timeline.mock_calls], ["platform", "platform", "customer", "platform"])
            self.assertEqual(control.call_args.args[-1], "supplement_consume")
            self.assertEqual(control.call_args.kwargs["readiness"], readiness)
            self.assertEqual(receipt["status"], "PLATFORM_APPROVAL_INACTIVE")
            self.assertIsNone(receipt["platform_consumption_id"])
            self.assertFalse(receipt["writes"])

    def test_legacy_reconciliation_requires_signed_identity_and_preserves_history(self):
        configured = declaration()
        duty = configured["duties"][0]
        sha = "f" * 40
        observed_version = self.dispatch_fixture(configured, sha)

        def revision_readback(host, command):
            result = observed_version(host, command)
            return mock.Mock(returncode=0, stdout="\n".join(result.stdout.splitlines()[:2]))

        issued = datetime.utcnow() - timedelta(minutes=1)
        signed = {
            "schema_version": "tenant_legacy_reconciliation.v1",
            "tenant_key": duty["tenant_key"], "namespace_id": "ns_0123456789ab",
            "database_uuid": "00000000-0000-4000-8000-000000000001", "database_oid": "12345",
            "company_id": 1, "registration_id": 2, "admin_id": 3, "admin_login": "owner",
            "historical_receipt_sha256": "a" * 64, "evidence_ref": "isolated-legacy-review",
            "issued_at_utc": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_until_utc": (issued + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        witnessed = {"namespace_id": signed["namespace_id"],
                     "historical_receipt_sha256": signed["historical_receipt_sha256"], "binding": {}}
        witness = {key: signed[key] for key in (
            "namespace_id", "database_uuid", "database_oid", "historical_receipt_sha256",
            "company_id", "registration_id", "admin_id",
        )}
        witness["declaration_sha256"] = hashlib.sha256(bootstrap.canonical_manifest(signed)).hexdigest()
        pending = {"operation": "reconcile", "evidence_ref": signed["evidence_ref"], "generation": "generation",
                   "reconciliation": witness}
        bound = {**pending, "database_uuid": signed["database_uuid"]}
        with tempfile.TemporaryDirectory() as directory:
            doc, signature, public_key = self.write_manifest(directory, signed)
            inputs = dict(
                ssh_host="sc-root", declaration_path=Path("duties.json"), duty_name=duty["duty"],
                manifest_path=doc, signature_path=signature, public_key_path=public_key, expected_sha=sha,
                opening_declaration=configured,
            )
            with (
                mock.patch.object(bootstrap, "_ssh", side_effect=revision_readback),
                mock.patch.object(bootstrap, "opening_control") as control,
                mock.patch.object(bootstrap, "observe_legacy_customer") as customer,
                mock.patch.dict(os.environ, {bootstrap.LEGACY_CONFIRM_ENV: bootstrap.LEGACY_CONFIRM_VALUE}),
            ):
                control.return_value = witnessed
                customer.return_value = None
                self.assertFalse(bootstrap.execute(**inputs, operation="reconcile-legacy-plan")["writes"])
                self.assertEqual([entry.args[3] for entry in control.call_args_list], ["legacy_reconciliation"])
                control.reset_mock()
                control.return_value = dict(witnessed, historical_receipt_sha256="b" * 64)
                with self.assertRaisesRegex(bootstrap.BootstrapError, "historical proof"):
                    bootstrap.execute(**inputs, operation="reconcile-legacy")
                self.assertEqual([entry.args[3] for entry in control.call_args_list], ["legacy_reconciliation"])
                control.reset_mock()
                control.side_effect = [witnessed, pending, bound]
                customer.side_effect = [None, pending["generation"]]
                report = bootstrap.execute(**inputs, operation="reconcile-legacy")
                self.assertTrue(report["writes"])
                self.assertEqual(report["instance_binding"], bound)
                self.assertEqual([entry.args[3] for entry in control.call_args_list],
                                 ["legacy_reconciliation", "instance_begin", "instance_bind"])
                self.assertEqual(control.call_args_list[1].kwargs["reconciliation"], witness)
                control.reset_mock()
                control.side_effect = [dict(witnessed, binding=pending), pending, bound]
                customer.side_effect = [pending["generation"], pending["generation"]]
                self.assertTrue(bootstrap.execute(**inputs, operation="reconcile-legacy")["writes"])
                control.reset_mock()
                customer.reset_mock()
                control.side_effect = [dict(witnessed, binding=bound)]
                customer.side_effect = [pending["generation"]]
                self.assertFalse(bootstrap.execute(**inputs, operation="reconcile-legacy")["writes"])
                self.assertEqual([entry.args[3] for entry in control.call_args_list], ["legacy_reconciliation"])
                self.assertEqual(customer.call_count, 1)
                self.assertNotIn("generation", customer.call_args.kwargs)
                control.reset_mock()
                doc.write_text(json.dumps(dict(signed, company_id=4)))
                with self.assertRaisesRegex(bootstrap.BootstrapError, "signature"):
                    bootstrap.execute(**inputs, operation="reconcile-legacy")
                control.assert_not_called()

    def test_dispatch_initial_opening_applies_after_pending_readback(self):
        configured = declaration()
        duty_names = [configured["duties"][0]["duty"]]
        sha = "a" * 40
        observed = self.dispatch_fixture(configured, sha)
        claim = {"state": "claimed", "job_id": 7, "attempt": "initial"}
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        completed = {"status": "PASS", "platform_opening": {"namespace_id": "ns_0123456789ab"}}
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", side_effect=observed),
            mock.patch.object(bootstrap, "opening_control", return_value=claim) as control,
            mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
            mock.patch.object(
                bootstrap, "execute", side_effect=[{"status": "PENDING"}, completed],
            ) as run,
        ):
            result = bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha,
            )
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["jobs"][0]["state"], "done")
        self.assertEqual(
            [call.kwargs["operation"] for call in run.call_args_list],
            ["readback", "apply"],
        )
        control.assert_called_once()

    def test_dispatch_receipt_recovery_only_reads_and_refuses_missing_registration(self):
        sha = "a" * 40
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        for label, readback in (
            ("registered", {"status": "PASS", "platform_opening": {"namespace_id": "ns_0123456789ab"}}),
            ("missing", {"status": "PENDING"}),
        ):
            with self.subTest(label=label):
                configured = declaration()
                duty_names = [configured["duties"][0]["duty"]]
                observed = self.dispatch_fixture(configured, sha)
                claim = {
                    "state": "claimed", "job_id": 8, "attempt": "recovery", "resume_receipt": True,
                }
                settled = {"state": "failed"}
                with (
                    mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
                    mock.patch.object(bootstrap, "_ssh", side_effect=observed),
                    mock.patch.object(
                        bootstrap, "opening_control",
                        side_effect=[claim, settled] if label == "missing" else None,
                        return_value=None if label == "missing" else claim,
                    ) as control,
                    mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
                    mock.patch.object(bootstrap, "execute", return_value=readback) as run,
                ):
                    result = bootstrap.dispatch_opening_jobs(
                        ssh_host="sc-root", declaration_path=Path("duties.json"),
                        duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha,
                    )
                self.assertEqual(
                    [call.kwargs["operation"] for call in run.call_args_list],
                    ["readback"],
                )
                if label == "registered":
                    self.assertEqual(result["status"], "PASS")
                    self.assertEqual(result["jobs"][0]["state"], "done")
                    self.assertEqual(control.call_count, 1)
                else:
                    self.assertEqual(result["status"], "FAIL")
                    self.assertEqual(result["jobs"][0]["state"], "failed")
                    self.assertEqual(result["jobs"][0]["stage"], "tenant")
                    self.assertEqual(
                        result["jobs"][0]["error"],
                        "tenant registration missing during receipt recovery",
                    )
                    self.assertEqual(
                        control.call_args_list[1].kwargs,
                        {"claim": claim, "stage": "tenant"},
                    )

    def test_dispatch_readback_timeout_is_not_treated_as_receipt_recovery(self):
        configured = declaration()
        duty_names = [configured["duties"][0]["duty"]]
        sha = "a" * 40
        observed = self.dispatch_fixture(configured, sha)
        claim = {"state": "claimed", "job_id": 9, "attempt": "initial"}
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", side_effect=observed),
            mock.patch.object(
                bootstrap, "opening_control", side_effect=[claim, {"state": "failed"}],
            ) as control,
            mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
            mock.patch.object(
                bootstrap, "execute", side_effect=subprocess.TimeoutExpired(["ssh"], 600),
            ) as run,
        ):
            result = bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha,
            )
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["jobs"][0]["state"], "failed")
        self.assertEqual(result["jobs"][0]["stage"], "tenant")
        self.assertEqual(run.call_count, 1)
        self.assertEqual(
            control.call_args_list[1].kwargs,
            {"claim": claim, "stage": "tenant"},
        )

    def test_dispatch_receipt_failure_stays_in_receipt_recovery(self):
        configured = declaration()
        duty_names = [configured["duties"][0]["duty"]]
        sha = "a" * 40
        observed = self.dispatch_fixture(configured, sha)
        claim = {"state": "claimed", "job_id": 10, "attempt": "initial"}
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", side_effect=observed),
            mock.patch.object(
                bootstrap, "opening_control", side_effect=[claim, {"state": "failed"}],
            ) as control,
            mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
            mock.patch.object(
                bootstrap, "execute",
                return_value={"status": "FAIL", "platform_opening": {"verified": False}},
            ),
        ):
            result = bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha,
            )
        self.assertEqual(result["jobs"][0]["state"], "failed")
        self.assertEqual(result["jobs"][0]["stage"], "receipt")
        self.assertEqual(
            control.call_args_list[1].kwargs,
            {"claim": claim, "stage": "receipt"},
        )

    def test_dispatch_continues_to_second_customer_after_first_fails(self):
        configured = multi_declaration()
        sha = "a" * 40
        duty_names = [row["duty"] for row in configured["duties"]]
        observed = self.dispatch_fixture(configured, sha)
        failed_claim = {"state": "claimed", "job_id": 40, "attempt": "first"}
        ready_claim = {"state": "claimed", "job_id": 41, "attempt": "second", "resume_receipt": True}
        response = {"status": "PASS", "platform_opening": {"namespace_id": "ns_0123456789ab"}}
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", side_effect=observed),
            mock.patch.object(bootstrap, "opening_control", side_effect=[
                failed_claim, {"state": "failed"}, ready_claim,
            ]) as control,
            mock.patch.object(bootstrap, "preflight_carrier", side_effect=[
                bootstrap.BootstrapError("invalid signed carrier"), carrier,
            ]),
            mock.patch.object(bootstrap, "execute", return_value=response) as run,
        ):
            result = bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=duty_names,
                carrier_root=Path("/carriers"), expected_sha=sha,
            )
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual([(row["tenant_key"], row["state"]) for row in result["jobs"]],
                         [("tenant_b", "failed"), ("practice", "done")])
        self.assertEqual(control.call_args_list[1].kwargs, {"claim": failed_claim, "stage": "carrier"})
        self.assertEqual(run.call_args.kwargs["opening_claim"], ready_claim)
        self.assertEqual(run.call_args.kwargs["operation"], "readback")
        self.assertIs(run.call_args.kwargs["opening_declaration"], configured)

    def test_dispatch_refuses_revision_drift_before_claiming_any_jobs(self):
        configured = declaration()
        self.dispatch_fixture(configured, "a" * 40)
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", return_value=mock.Mock(returncode=0, stdout="b" * 40)),
            mock.patch.object(bootstrap, "opening_control") as control,
            self.assertRaisesRegex(bootstrap.BootstrapError, "revision mismatch"),
        ):
            bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=[configured["duties"][0]["duty"]], carrier_root=Path("/carriers"),
                expected_sha="a" * 40,
            )
        control.assert_not_called()

    def test_dispatch_recovery_reads_before_writing_after_timeout_or_lost_receipt(self):
        for interrupt_after_write in (False, True):
            with self.subTest(interrupt_after_write=interrupt_after_write):
                configured = declaration()
                duty_names = [configured["duties"][0]["duty"]]
                sha = "a" * 40
                observed = self.dispatch_fixture(configured, sha)
                carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
                completed = {"status": "PASS", "platform_opening": {"namespace_id": "ns_0123456789ab"}}
                interrupted = subprocess.TimeoutExpired(["ssh"], 600) if interrupt_after_write else {"status": "FAIL"}
                with (
                    mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
                    mock.patch.object(bootstrap, "_ssh", side_effect=observed),
                    mock.patch.object(bootstrap, "opening_control", side_effect=[
                        {"state": "claimed", "job_id": 4, "attempt": "first"},
                        bootstrap.BootstrapError("control temporarily unavailable"),
                        {"state": "busy"},
                        {"state": "claimed", "job_id": 4, "attempt": "expired"},
                    ]),
                    mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
                    mock.patch.object(bootstrap, "execute", side_effect=[
                        {"status": "PENDING"}, interrupted, completed,
                    ]) as run,
                ):
                    inputs = dict(ssh_host="sc-root", declaration_path=Path("duties.json"),
                                  duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha)
                    reports = [bootstrap.dispatch_opening_jobs(**inputs) for _ in range(3)]
                self.assertEqual([r["jobs"][0]["state"] for r in reports], ["unconfirmed", "busy", "done"])
                self.assertEqual([call.kwargs["operation"] for call in run.call_args_list],
                                 ["readback", "apply", "readback"])

    def test_dispatch_records_apply_timeout_and_checks_customer_before_retrying(self):
        sha = "a" * 40
        carrier = {field: Path(field) for field in ("manifest", "signature", "public_key")}
        pending = {"status": "PENDING"}
        complete = {"status": "PASS", "platform_opening": {"namespace_id": "ns_0123456789ab"}}
        for committed in (True, False):
            with self.subTest(committed=committed):
                configured = declaration()
                observed = self.dispatch_fixture(configured, sha)
                claim = {"state": "claimed", "job_id": 9, "attempt": "first"}
                retry = {**claim, "attempt": "retry"}
                responses = [pending, subprocess.TimeoutExpired(["ssh"], 600)]
                responses.extend([complete] if committed else [pending, complete])
                with (
                    mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
                    mock.patch.object(bootstrap, "_ssh", side_effect=observed),
                    mock.patch.object(bootstrap, "preflight_carrier", return_value=carrier),
                    mock.patch.object(bootstrap, "opening_control",
                                      side_effect=[claim, {"state": "failed"}, retry]) as control,
                    mock.patch.object(bootstrap, "execute", side_effect=responses) as run,
                ):
                    inputs = dict(ssh_host="sc-root", declaration_path=Path("duties.json"),
                                  duty_names=[configured["duties"][0]["duty"]],
                                  carrier_root=Path("/carriers"), expected_sha=sha)
                    failed = bootstrap.dispatch_opening_jobs(**inputs)["jobs"][0]
                    self.assertEqual((failed["state"], failed["stage"]), ("failed", "tenant_unknown"))
                    self.assertEqual(control.call_args.kwargs, {"claim": claim, "stage": "tenant_unknown"})
                    resumed = bootstrap.dispatch_opening_jobs(**inputs)["jobs"][0]
                    self.assertEqual(resumed["state"], "done")
                operations = [call.kwargs["operation"] for call in run.call_args_list]
                self.assertEqual(operations, ["readback", "apply", "readback"] + ([] if committed else ["apply"]))
                self.assertEqual(run.call_args.kwargs["opening_claim"]["job_id"], claim["job_id"])

    def test_control_runtime_version_mismatch_refuses_before_any_claim(self):
        configured = declaration()
        duty_names = [configured["duties"][0]["duty"]]
        sha = "a" * 40
        observed = self.dispatch_fixture(configured, sha)
        def stale_control(host, command):
            if command.startswith("docker exec sc-platform-control-dev"):
                return mock.Mock(returncode=0, stdout="sc_platform_control\n" + "b" * 40 + "\n2.0.0-rc.16")
            return observed(host, command)
        with (
            mock.patch.object(bootstrap.duty_identity, "load_declaration", return_value=configured),
            mock.patch.object(bootstrap, "_ssh", side_effect=stale_control),
            mock.patch.object(bootstrap, "opening_control") as control,
            self.assertRaisesRegex(bootstrap.BootstrapError, "runtime version mismatch: platform_control"),
        ):
            bootstrap.dispatch_opening_jobs(
                ssh_host="sc-root", declaration_path=Path("duties.json"),
                duty_names=duty_names, carrier_root=Path("/carriers"), expected_sha=sha,
            )
        control.assert_not_called()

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
            "company": {"id": 7, "name": "Practice 企业", "is_platform_bootstrap_company": False},
            "registration": {
                "id": 12,
                "tenant_key": "practice",
                "data_purpose": "customer",
                "source_module": "practice_bootstrap",
                "source_external_key": "practice-first-business-admin",
                "active": True,
            },
            "tenant_companies": [
                {"company_id": 7, "registration_id": 12, "tenant_key": "practice"},
                {"company_id": 8, "registration_id": 13, "tenant_key": "practice"},
            ],
            "admin": {
                "id": 7,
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
            "first_authorization": {
                "change_id": 11,
                "task_id": 5,
                "origin_generation": "signed-opening-generation",
                "assignment_id": 12,
                "beneficiary_id": 7,
                "role_id": 13,
                "role_version_id": 14,
                "role_code": "business_config_admin",
                "state": "completed",
                "effective": True,
            },
            "before_counts": {"project.project": 0},
            "after_counts": {"project.project": 0},
        }
        bootstrap.validate_receipt(receipt, contract, "apply", duty)
        first, second = receipt["tenant_companies"]
        for rows in ([second], [first, first], [first, dict(second, tenant_key="foreign")]):
            with self.subTest(rows=rows), self.assertRaisesRegex(bootstrap.BootstrapError, "tenant company readback|initial registration"):
                bootstrap.validate_receipt(dict(receipt, tenant_companies=rows), contract, "apply", duty)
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

    def test_batch_main_requires_carrier_root_before_remote_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(
                    ROOT / "config/ops/daily_runtime_database_duties.v1.json"
                ),
                "--all-customer-dev",
                "--operation", "apply",
                "--evidence", str(Path(directory) / "evidence.json"),
            ]
            with mock.patch.dict(os.environ, {bootstrap.CONFIRM_ENV: ""}), \
                 mock.patch.object(bootstrap, "execute_all") as execute, \
                 mock.patch("sys.stderr"):
                self.assertEqual(bootstrap.main(argv), 2)
                execute.assert_not_called()

    def test_batch_reset_uses_tenant_runtime_entries_without_single_entry_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            argv = [
                "--ssh-host", "sc-root",
                "--declaration", str(
                    ROOT / "config/ops/daily_runtime_database_duties.v1.json"
                ),
                "--all-customer-dev",
                "--carrier-root", str(root / "carriers"),
                "--operation", "reset",
                "--expected-sha", "a" * 40,
                "--evidence", str(root / "evidence.json"),
            ]
            environment = {
                bootstrap.CONFIRM_ENV: bootstrap.CONFIRM_VALUE,
                bootstrap.RESET_CONFIRM_ENV: bootstrap.RESET_CONFIRM_VALUE,
            }
            with mock.patch.dict(os.environ, environment), \
                 mock.patch.object(
                     bootstrap,
                     "execute_all",
                     return_value={"status": "PASS"},
                 ) as execute, \
                 mock.patch("sys.stdout"), \
                 mock.patch("sys.stderr"):
                self.assertEqual(bootstrap.main(argv), 0)
                execute.assert_called_once()
                self.assertNotIn("entry_path", execute.call_args.kwargs)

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
                        json.dumps({"status": "PASS", "observation": {"duties": [{
                            "duty": "customer_tenant_dev",
                            "instance_binding": {"generation": "replacement", "database_uuid": "witnessed"},
                        }]}}),
                        encoding="utf-8",
                    )
                return subprocess.CompletedProcess([], 0, "", "")

            with mock.patch.object(bootstrap, "_run_make", side_effect=fake_make):
                report = bootstrap.database_reset(
                    ssh_host="sc-root",
                    declaration_path=ROOT / "config/ops/daily_runtime_database_duties.v1.json",
                    entry_path=entry,
                    manifest_path=root / "manifest.json",
                    signature_path=root / "signature",
                    public_key_path=root / "public.pem",
                    manifest_sha256="e" * 64,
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
            self.assertEqual(calls[0][1]["DAILY_RUNTIME_DATABASE_DUTY_RESET_PLAN_FOR"],
                             reset[1]["DAILY_RUNTIME_DATABASE_DUTY_RESET_REPORT"])
            for _, inputs, _ in calls:
                self.assertEqual(inputs["DAILY_RUNTIME_DUTY_EXPECT_RESET_MANIFEST_SHA256"], "e" * 64)
            self.assertEqual(
                reset[1]["DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST"],
                "b" * 64,
            )
            self.assertEqual(
                reset[1]["DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST"],
                "c" * 64,
            )
            self.assertEqual(reset[1]["DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT"], "1")
            self.assertEqual(reset[1]["DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST"], str(root / "manifest.json"))
            self.assertEqual(reset[1]["DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE"], str(root / "signature"))
            self.assertEqual(reset[1]["DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY"], str(root / "public.pem"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["instance_binding"]["generation"], "replacement")

    def test_completed_reset_runs_only_namespace_and_business_readbacks(self):
        configured = declaration()
        duty = configured["duties"][0]
        binding = {"generation": "replacement", "database_uuid": "current-db"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            signed = manifest()
            signed["first_authorization"].update(instance_generation=binding["generation"], database_uuid=binding["database_uuid"])
            manifest_path, signature, public_key = self.write_manifest(directory, signed)
            options = dict(ssh_host="sc-root", declaration_path=root/"duties.json", duty_name=duty["duty"],
                           manifest_path=manifest_path, signature_path=signature, public_key_path=public_key,
                           operation="reset", opening_declaration=configured, entry_path=root/"entry.json",
                           evidence_path=root/"receipt.json")

            def namespace_make(target, *, variables, environment):
                self.assertEqual(target, "daily.runtime.namespace.projection")
                self.assertEqual(variables["DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION"], "readback")
                self.assertFalse(environment)
                Path(variables["DAILY_RUNTIME_TENANT_NAMESPACE_EVIDENCE"]).write_text('{"status":"PASS"}')

            with (
                mock.patch.object(bootstrap, "database_reset", return_value={"instance_binding": binding}),
                mock.patch.object(bootstrap, "read_duty_env", return_value=(root/"carrier.env", {"DB_NAME": duty["database"]})),
                mock.patch.object(bootstrap, "runtime_contract", return_value={"tenant_key": "practice"}),
                mock.patch.object(bootstrap, "opening_control", return_value=binding),
                mock.patch.object(bootstrap, "validate_receipt") as validate,
                mock.patch.object(bootstrap, "_run_tenant_opening", return_value={"operation": "readback", "changed": False}) as opening,
                mock.patch.object(bootstrap, "_run_make", side_effect=namespace_make) as namespace,
                mock.patch.object(bootstrap, "publish_opening_proof") as publish,
            ):
                report = bootstrap.execute(**options)
                signed["first_authorization"]["instance_generation"] = "prior"
                self.write_manifest(directory, signed)
                pending = bootstrap.execute(**options)
                self.assertEqual(pending["status"], "PENDING_AUTHORIZATION")
                self.assertFalse(pending["reset"]["business_opening_written"])
            opening.assert_called_once()
            namespace.assert_called_once()
            self.assertTrue(all(call.args[2] == "readback" for call in validate.call_args_list))
            publish.assert_not_called()
            self.assertFalse(report["reset"]["business_opening_written"])

    def test_namespace_projection_target_is_the_registered_make_entry(self):
        make_source = (ROOT / "make/codex.mk").read_text(encoding="utf-8")
        self.assertIn("\ndaily.runtime.namespace.projection:", make_source)
        self.assertNotIn("\ndaily.runtime.tenant.namespace.projection:", make_source)

    def test_batch_preflights_all_tenant_carriers_then_writes_separate_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            carriers = root / "carriers"
            evidence = root / "all-tenants.json"
            carriers.mkdir()
            for tenant_key in ("tenant_b", "practice"):
                carrier = carriers / tenant_key
                carrier.mkdir()
                manifest_path, signature, public_key = self.write_manifest(
                    str(carrier), manifest(tenant_key=tenant_key)
                )
                self.assertEqual(manifest_path.name, "manifest.json")
                self.assertEqual(signature.name, "signature")
                self.assertEqual(public_key.name, "public.pem")
            calls = []

            def fake_execute(**options):
                calls.append(options["duty_name"])
                tenant_key = (
                    "tenant_b"
                    if options["duty_name"] == "customer_tenant_dev"
                    else "practice"
                )
                return {
                    "schema_version": "daily_runtime_tenant_customer_bootstrap.v1",
                    "status": "PASS",
                    "operation": "apply",
                    "duty": options["duty_name"],
                    "database": options["declaration_path"].name,
                    "manifest_sha256": "a" * 64,
                    "signature_sha256": "b" * 64,
                }

            with mock.patch.object(
                bootstrap.duty_identity,
                "load_declaration",
                return_value=multi_declaration(),
            ), mock.patch.object(bootstrap, "execute", side_effect=fake_execute):
                report = bootstrap.execute_all(
                    ssh_host="sc-root",
                    declaration_path=Path("declaration.json"),
                    duty_names=None,
                    carrier_root=carriers,
                    operation="apply",
                    evidence_path=evidence,
                )
            self.assertEqual(calls, ["customer_tenant_dev", "customer_tenant_practice"])
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["completed_count"], 2)
            self.assertEqual(len(report["completed"]), 2)
            self.assertTrue((root / "all-tenants.duties" / "tenant_b.json").is_file())
            self.assertTrue((root / "all-tenants.duties" / "practice.json").is_file())

    def test_batch_stops_on_first_failure_and_preserves_completed_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            carriers = root / "carriers"
            carriers.mkdir()
            for tenant_key in ("tenant_b", "practice"):
                carrier = carriers / tenant_key
                carrier.mkdir()
                self.write_manifest(
                    str(carrier), manifest(tenant_key=tenant_key)
                )
            calls = []

            def fake_execute(**options):
                calls.append(options["duty_name"])
                if options["duty_name"] == "customer_tenant_practice":
                    raise bootstrap.BootstrapError("practice blocked")
                return {
                    "schema_version": "daily_runtime_tenant_customer_bootstrap.v1",
                    "status": "PASS",
                    "operation": "apply",
                    "duty": options["duty_name"],
                    "database": "sc_tenant_secondary_dev",
                    "manifest_sha256": "a" * 64,
                    "signature_sha256": "b" * 64,
                }

            with mock.patch.object(
                bootstrap.duty_identity,
                "load_declaration",
                return_value=multi_declaration(),
            ), mock.patch.object(bootstrap, "execute", side_effect=fake_execute):
                with self.assertRaises(bootstrap.BatchBootstrapError) as raised:
                    bootstrap.execute_all(
                        ssh_host="sc-root",
                        declaration_path=Path("declaration.json"),
                        duty_names=None,
                        carrier_root=carriers,
                        operation="apply",
                        evidence_path=root / "all-tenants.json",
                    )
            self.assertEqual(calls, ["customer_tenant_dev", "customer_tenant_practice"])
            self.assertEqual(raised.exception.report["status"], "FAIL")
            self.assertEqual(raised.exception.report["completed_count"], 1)
            self.assertEqual(len(raised.exception.report["completed"]), 1)
            self.assertEqual(raised.exception.report["failed"]["tenant_key"], "practice")
            self.assertTrue((root / "all-tenants.duties" / "tenant_b.json").is_file())
            self.assertFalse((root / "all-tenants.duties" / "practice.json").exists())

    def test_batch_signature_failure_blocks_every_tenant_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            carriers = root / "carriers"
            carriers.mkdir()
            for tenant_key in ("tenant_b", "practice"):
                carrier = carriers / tenant_key
                carrier.mkdir()
                self.write_manifest(
                    str(carrier), manifest(tenant_key=tenant_key)
                )
            (carriers / "practice" / "signature").write_bytes(b"tampered")
            with mock.patch.object(
                bootstrap.duty_identity,
                "load_declaration",
                return_value=multi_declaration(),
            ), mock.patch.object(bootstrap, "execute") as execute:
                with self.assertRaises(bootstrap.BatchBootstrapError) as raised:
                    bootstrap.execute_all(
                        ssh_host="sc-root",
                        declaration_path=Path("declaration.json"),
                        duty_names=None,
                        carrier_root=carriers,
                        operation="apply",
                        evidence_path=root / "all-tenants.json",
                    )
            execute.assert_not_called()
            report = raised.exception.report
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["completed_count"], 0)
            self.assertEqual(report["failed"]["phase"], "preflight")
            self.assertEqual(report["failed"]["tenant_key"], "practice")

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


class FirstAuthorizationPolicyTests(unittest.TestCase):
    def declaration(self, **overrides):
        issued = datetime(2026, 12, 26, 8, 0, 0)
        valid_until = issued + timedelta(hours=24)
        values = {
            "role_code": "business_config_admin",
            "role_source_digest": "b" * 64,
            "instance_generation": "current",
            "database_uuid": "witnessed",
            "executor_identity_key": "smart_core.svc_practice_payload_import",
            "issued_at_utc": issued.strftime(policy.UTC_TIMESTAMP),
            "valid_until_utc": valid_until.strftime(policy.UTC_TIMESTAMP),
        }
        values.update(overrides)
        return values

    def binding(self, **overrides):
        values = {
            "opening_task_id": 41,
            "instance_generation": "gen-current",
            "database_uuid": "00000000-0000-4000-8000-000000000001",
            "tenant_key": "practice",
            "company_id": 7,
            "executor_id": 8,
            "beneficiary_id": 9,
            "role_id": 10,
            "role_version_id": 11,
        }
        values.update(overrides)
        return values

    def test_v2_declaration_is_bounded_and_current(self):
        result = policy.validate_declaration(
            self.declaration(),
            now=datetime(2026, 12, 26, 9, 0, 0),
        )
        self.assertEqual(result["role_code"], "business_config_admin")
        self.assertEqual(
            result["valid_until_utc"],
            "2026-12-27T08:00:00Z",
        )

    def test_shape_can_be_read_without_treating_it_as_current_authority(self):
        result = policy.validate_declaration(
            self.declaration(),
            now=datetime(2026, 12, 29, 0, 0, 0),
            check_window=False,
        )
        self.assertEqual(result["role_code"], "business_config_admin")

    def test_expired_and_future_declarations_are_rejected(self):
        for now, code in (
            (datetime(2026, 12, 27, 8, 0, 0), "EXPIRED"),
            (datetime(2026, 12, 26, 7, 59, 59), "NOT_YET_VALID"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(
                policy.FirstAuthorizationPolicyError,
                code,
            ):
                policy.validate_declaration(self.declaration(), now=now)

    def test_declaration_cannot_extend_beyond_a_bounded_window(self):
        issued = datetime(2026, 12, 26, 8, 0, 0)
        payload = self.declaration(
            valid_until_utc=(
                issued + policy.MAX_AUTHORIZATION_WINDOW + timedelta(seconds=1)
            ).strftime(policy.UTC_TIMESTAMP),
        )
        with self.assertRaisesRegex(
            policy.FirstAuthorizationPolicyError,
            "WINDOW_TOO_LONG",
        ):
            policy.validate_declaration(
                payload,
                now=datetime(2026, 12, 26, 9, 0, 0),
            )

    def test_declaration_has_exactly_one_role_target(self):
        payload = self.declaration()
        payload["group"] = "smart_construction_core.group_sc_cap_business_config_admin"
        with self.assertRaisesRegex(
            policy.FirstAuthorizationPolicyError,
            "DECLARATION_INVALID",
        ):
            policy.validate_declaration(
                payload,
                now=datetime(2026, 12, 26, 9, 0, 0),
            )

    def test_binding_requires_an_independent_executor_and_task(self):
        policy.validate_binding(**self.binding())
        with self.assertRaisesRegex(
            policy.FirstAuthorizationPolicyError,
            "INDEPENDENT_EXECUTOR",
        ):
            policy.validate_binding(**self.binding(beneficiary_id=8))
        with self.assertRaisesRegex(
            policy.FirstAuthorizationPolicyError,
            "OPENING_TASK_REQUIRED",
        ):
            policy.validate_binding(**self.binding(opening_task_id=0))

    def test_qualification_key_changes_for_every_bound_scope_fact(self):
        baseline = policy.qualification_key(self.binding())
        for name, replacement in (
            ("opening_task_id", 42),
            ("instance_generation", "gen-next"),
            ("database_uuid", "00000000-0000-4000-8000-000000000002"),
            ("tenant_key", "other"),
            ("company_id", 17),
            ("executor_id", 18),
            ("beneficiary_id", 19),
            ("role_id", 20),
            ("role_version_id", 21),
        ):
            with self.subTest(name=name):
                self.assertNotEqual(
                    baseline,
                    policy.qualification_key(self.binding(**{name: replacement})),
                )



if __name__ == "__main__":
    unittest.main()
