#!/usr/bin/env python3
"""Bootstrap the first business company and administrator in a customer dev tenant."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import daily_runtime_duty_payload as duty_runtime


MARKER = "DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP="
CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP"
CONFIRM_VALUE = "CREATE_FIRST_BUSINESS_ADMIN_IN_CUSTOMER_DEV_TENANT"
LEGACY_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_LEGACY_RECONCILIATION"
LEGACY_CONFIRM_VALUE = "BIND_VERIFIED_LEGACY_CUSTOMER_INSTANCE"
LEGACY_OPERATIONS = ("reconcile-legacy-plan", "reconcile-legacy")
SUPPLEMENT_OPERATIONS = ("supplement-role-plan", "supplement-role")
SUPPLEMENT_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_ROLE_SUPPLEMENT"
SUPPLEMENT_CONFIRM_VALUE = "SUBMIT_VERIFIED_EXISTING_ROLE_DRAFT"
TENANT_OWNER_OPERATIONS = ("tenant-owner-grant", "tenant-owner-revoke")
TENANT_OWNER_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_OWNER"
TENANT_OWNER_CONFIRM_VALUE = "EXECUTE_VERIFIED_TENANT_OWNER_ACTION"
RESET_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET"
RESET_CONFIRM_VALUE = "RESET_CUSTOMER_TENANT_TO_SIGNED_BOOTSTRAP"
RESET_SKIP_RECOVERY_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET_WITHOUT_RECOVERY"
RESET_SKIP_RECOVERY_CONFIRM_VALUE = "RESET_SYNTHETIC_CUSTOMER_TENANT_WITHOUT_RECOVERY_POINT"
SCHEMA_VERSION = "tenant_customer_bootstrap.v2"
SCHEMA_VERSION_V1 = "tenant_customer_bootstrap.v1"
SUPPORTED_SCHEMA_VERSIONS = (SCHEMA_VERSION_V1, SCHEMA_VERSION)
FIRST_AUTHORIZATION_ROLE_CODE = "business_config_admin"
FIRST_AUTHORIZATION_POLICY = ROOT / "addons/smart_core/security/first_authorization.py"
TENANT_KEY = re.compile(r"^[a-z][a-z0-9_]{2,62}$")
LOGIN = re.compile(r"^[A-Za-z0-9_.@+-]{1,128}$")
XMLID = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
SOURCE_MODULE = re.compile(r"^[a-z][a-z0-9_]{2,62}$")
EXTERNAL_KEY = re.compile(r"^[a-z0-9][a-z0-9_.:-]{2,127}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")
MODEL = re.compile(r"^[a-z][a-z0-9_.]*[a-z0-9_]$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMPOSE_PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
CARRIER_MANIFEST = "manifest.json"
CARRIER_SIGNATURE = "signature"
CARRIER_PUBLIC_KEY = "public.pem"
CARRIER_RUNTIME_ENTRY = "runtime-entry.generated.json"


class BootstrapError(RuntimeError):
    pass


class BatchBootstrapError(BootstrapError):
    def __init__(self, message: str, report: dict):
        super().__init__(message)
        self.report = report


def first_authorization_policy():
    if not FIRST_AUTHORIZATION_POLICY.is_file():
        raise BootstrapError("first-authorization policy is unavailable")
    spec = importlib.util.spec_from_file_location(
        "addons.smart_core.security.customer_bootstrap_first_authorization_policy",
        FIRST_AUTHORIZATION_POLICY,
    )
    if spec is None or spec.loader is None:
        raise BootstrapError("first-authorization policy cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".incomplete")
    staged.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    staged.replace(path)


def _text(value, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BootstrapError("%s must be a non-empty string" % name)
    return value.strip()


def load_manifest(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise BootstrapError("bootstrap manifest is unreadable") from exc
    if not isinstance(payload, dict):
        raise BootstrapError("bootstrap manifest must be an object")
    common = {
        "schema_version",
        "tenant_key",
        "source_module",
        "source_external_key",
        "company",
        "admin",
        "password_sha256",
        "protected_models",
    }
    schema_version = payload.get("schema_version")
    expected = set(common)
    if schema_version == SCHEMA_VERSION:
        expected.add("first_authorization")
        if "restore" in payload:
            expected.add("restore")
    if set(payload) != expected:
        raise BootstrapError("bootstrap manifest has an invalid field set")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise BootstrapError("bootstrap manifest schema is invalid")
    if not TENANT_KEY.fullmatch(_text(payload.get("tenant_key"), "tenant_key")):
        raise BootstrapError("tenant_key is invalid")
    if not SOURCE_MODULE.fullmatch(_text(payload.get("source_module"), "source_module")):
        raise BootstrapError("source_module is invalid")
    if str(payload["source_module"]).startswith(("sc_", "smart_")):
        raise BootstrapError("source_module cannot impersonate a product module")
    if not EXTERNAL_KEY.fullmatch(
        _text(payload.get("source_external_key"), "source_external_key")
    ):
        raise BootstrapError("source_external_key is invalid")
    if not SHA256.fullmatch(_text(payload.get("password_sha256"), "password_sha256")):
        raise BootstrapError("password_sha256 is invalid")
    company = payload.get("company")
    if not isinstance(company, dict) or set(company) != {"name"}:
        raise BootstrapError("company declaration is invalid")
    _text(company.get("name"), "company.name")
    admin = payload.get("admin")
    admin_expected = {"login", "name", "email", "forbidden_group_xmlids"}
    if schema_version == SCHEMA_VERSION_V1:
        admin_expected.add("group_xmlids")
    if not isinstance(admin, dict) or set(admin) != admin_expected:
        raise BootstrapError("admin declaration is invalid")
    if not LOGIN.fullmatch(_text(admin.get("login"), "admin.login")):
        raise BootstrapError("admin.login is invalid")
    _text(admin.get("name"), "admin.name")
    if not EMAIL.fullmatch(_text(admin.get("email"), "admin.email")):
        raise BootstrapError("admin.email is invalid")
    list_fields = ["forbidden_group_xmlids"]
    if schema_version == SCHEMA_VERSION_V1:
        list_fields.append("group_xmlids")
    for key in list_fields:
        values = admin.get(key)
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(value, str) or not XMLID.fullmatch(value) for value in values)
            or len(values) != len(set(values))
        ):
            raise BootstrapError("%s is invalid" % key)
    if schema_version == SCHEMA_VERSION:
        try:
            authorization = first_authorization_policy().validate_declaration(
                payload.get("first_authorization"),
                check_window=False,
            )
        except ValueError as exc:
            raise BootstrapError("first_authorization declaration is invalid: %s" % exc) from exc
        if authorization["role_code"] != FIRST_AUTHORIZATION_ROLE_CODE:
            raise BootstrapError("first_authorization role must be business_config_admin")
    if "restore" in payload:
        restore = payload["restore"]
        if (
            not isinstance(restore, dict)
            or set(restore) != {"evidence_ref", "previous_instance_generation", "role_state"}
            or restore.get("role_state") not in ("active", "revoked")
            or any(not isinstance(value, str) or not value.strip() or len(value) > 250 for value in restore.values())
        ):
            raise BootstrapError("restore authorization binding is invalid")
    models = payload.get("protected_models")
    if (
        not isinstance(models, list)
        or not models
        or any(not isinstance(model, str) or not MODEL.fullmatch(model) for model in models)
        or len(models) != len(set(models))
    ):
        raise BootstrapError("protected_models is invalid")
    return payload


def canonical_manifest(manifest: dict) -> bytes:
    return json.dumps(
        manifest,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def verify_signature(manifest: dict, signature_path: Path, public_key_path: Path) -> None:
    if (
        signature_path.is_symlink()
        or not signature_path.is_file()
        or public_key_path.is_symlink()
        or not public_key_path.is_file()
    ):
        raise BootstrapError("bootstrap signature or public key is unavailable")
    with tempfile.TemporaryDirectory(prefix="tenant-customer-bootstrap-") as directory:
        message = Path(directory) / "manifest.canonical"
        message.write_bytes(canonical_manifest(manifest))
        result = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                str(public_key_path),
                "-rawin",
                "-in",
                str(message),
                "-sigfile",
                str(signature_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    if result.returncode:
        raise BootstrapError("bootstrap manifest signature is invalid")


def resolve_duty(declaration: dict, duty_name: str) -> dict:
    duty = next(
        (
            row for row in declaration.get("duties") or []
            if isinstance(row, dict) and row.get("duty") == duty_name
        ),
        None,
    )
    if not isinstance(duty, dict):
        raise BootstrapError("duty is not declared: %s" % duty_name)
    if duty.get("data_purpose") != "customer":
        raise BootstrapError("first business onboarding only accepts a customer duty")
    database = str(duty.get("database") or "")
    environment_id = str(duty.get("environment_id") or "")
    if not database.endswith("_dev") or "-dev" not in environment_id:
        raise BootstrapError("first business onboarding is limited to a development tenant")
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    services = (duty.get("stack") or {}).get("services") or []
    if not COMPOSE_PROJECT.fullmatch(project) or "odoo" not in services:
        raise BootstrapError("customer duty has no valid Odoo compose project")
    return duty


def select_customer_dev_duties(declaration: dict, duty_names: list[str] | None = None) -> list[dict]:
    """Resolve every requested customer dev duty, or the complete declared set.

    Selection is declaration-driven: no tenant name, count or ordering is
    embedded in the entry. An explicit list remains available for a reviewed
    subset, while the all mode always derives the current complete set.
    """
    declared = [
        row
        for row in declaration.get("duties") or []
        if isinstance(row, dict) and row.get("data_purpose") == "customer"
    ]
    available = {str(row.get("duty") or ""): row for row in declared}
    if duty_names is None:
        names = sorted(available)
    else:
        names = [str(name or "").strip() for name in duty_names]
        if not names or any(not name for name in names):
            raise BootstrapError("customer batch selection must name at least one duty")
        if len(names) != len(set(names)):
            raise BootstrapError("customer batch selection contains a duplicate duty")
        names = sorted(names)
    missing = [name for name in names if name not in available]
    if missing:
        raise BootstrapError(
            "customer batch selection names undeclared customer duty: %s" % ",".join(missing)
        )
    if not names:
        raise BootstrapError("declaration contains no customer duty")
    return [resolve_duty(declaration, name) for name in names]


def carrier_paths(carrier_root: Path, duty: dict) -> dict[str, Path]:
    """Return one tenant's signed carrier paths below the batch carrier root.

    The directory is named by the declaration's tenant key, not by the duty or
    database name. This keeps the secure carrier free of environment-specific
    database layout and makes a swapped tenant binding fail closed.
    """
    if not carrier_root.is_absolute():
        raise BootstrapError("customer batch carrier root must be absolute")
    if carrier_root.is_symlink() or not carrier_root.is_dir():
        raise BootstrapError("customer batch carrier root is unavailable")
    tenant_key = _text(duty.get("tenant_key"), "tenant_key")
    directory = carrier_root / tenant_key
    if directory.is_symlink() or not directory.is_dir():
        raise BootstrapError(
            "customer batch carrier directory is unavailable: %s" % tenant_key
        )
    paths = {
        "directory": directory,
        "manifest": directory / CARRIER_MANIFEST,
        "signature": directory / CARRIER_SIGNATURE,
        "public_key": directory / CARRIER_PUBLIC_KEY,
        "runtime_entry": directory / CARRIER_RUNTIME_ENTRY,
    }
    for label in ("manifest", "signature", "public_key"):
        path = paths[label]
        if path.is_symlink() or not path.is_file():
            raise BootstrapError(
                "customer batch carrier %s is unavailable for %s" % (label, tenant_key)
            )
    return paths


def preflight_carrier(
    carrier_root: Path, duty: dict, *, require_runtime_entry: bool = False
) -> dict:
    """Verify one tenant's signed manifest without writing runtime state."""
    paths = carrier_paths(carrier_root, duty)
    manifest = load_manifest(paths["manifest"])
    verify_signature(manifest, paths["signature"], paths["public_key"])
    if manifest["tenant_key"] != str(duty.get("tenant_key") or ""):
        raise BootstrapError(
            "bootstrap tenant key disagrees with duty %s" % duty.get("duty")
        )
    if require_runtime_entry:
        runtime_entry = paths["runtime_entry"]
        if runtime_entry.is_symlink() or not runtime_entry.is_file():
            raise BootstrapError(
                "customer reset carrier runtime entry is unavailable for %s"
                % duty.get("duty")
            )
    return {**paths, "manifest_payload": manifest}


def _ssh(host: str, command: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            host,
            command,
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def _read_remote_file(host: str, path: Path) -> str:
    quoted = shlex.quote(str(path))
    result = _ssh(
        host,
        "test -f %s && test ! -L %s && stat -c '%%u %%a' %s && cat %s"
        % (quoted, quoted, quoted, quoted),
    )
    if result.returncode:
        return ""
    lines = result.stdout.splitlines()
    if not lines or lines[0].strip() != "0 600":
        raise BootstrapError("duty environment must be root-owned mode 0600")
    return "\n".join(lines[1:]) + ("\n" if len(lines) > 1 else "")


def parse_env(text: str) -> dict:
    values = {}
    for row in text.splitlines():
        if not row or row.startswith("#") or "=" not in row:
            continue
        key, value = row.split("=", 1)
        values[key] = value
    return values


def read_duty_env(host: str, declaration: dict, duty: dict) -> tuple[Path, dict]:
    ops_root = Path(str(declaration.get("ops_root") or ""))
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    candidates = [
        ops_root / ("%s.env" % project),
        ops_root / ("%s.env" % duty["duty"]),
    ]
    owner_error = ""
    for path in candidates:
        text = _read_remote_file(host, path)
        if not text:
            continue
        values = parse_env(text)
        owner = values.get("COMPOSE_PROJECT_NAME", "")
        if owner == project:
            return path, values
        owner_error = "%s belongs to %s" % (path, owner or "<undeclared>")
    if owner_error:
        raise BootstrapError("duty environment carrier mismatch: %s" % owner_error)
    raise BootstrapError("duty environment is unavailable")


def verified_bootstrap_password(manifest: dict, env_values: dict) -> str:
    password = env_values.get("ADMIN_PASSWD", "")
    if not password:
        raise BootstrapError("duty environment has no ADMIN_PASSWD")
    if hashlib.sha256(password.encode("utf-8")).hexdigest() != manifest["password_sha256"]:
        raise BootstrapError("ADMIN_PASSWD does not match signed password_sha256")
    bootstrap_login = env_values.get("SC_BOOTSTRAP_LOGIN", "admin")
    if manifest["admin"]["login"] != bootstrap_login:
        raise BootstrapError("admin.login disagrees with SC_BOOTSTRAP_LOGIN")
    return password


def runtime_contract(manifest: dict, env_values: dict, capability: str) -> dict:
    if not SHA256.fullmatch(capability or ""):
        raise BootstrapError("maintenance capability must be 64 lowercase hex")
    password = verified_bootstrap_password(manifest, env_values)
    contract = {
        "manifest_schema_version": manifest["schema_version"],
        "tenant_key": manifest["tenant_key"],
        "source_module": manifest["source_module"],
        "source_external_key": manifest["source_external_key"],
        "company_name": manifest["company"]["name"],
        "admin_login": manifest["admin"]["login"],
        "admin_name": manifest["admin"]["name"],
        "admin_email": manifest["admin"]["email"],
        "admin_password": password,
        "forbidden_group_xmlids": list(manifest["admin"]["forbidden_group_xmlids"]),
        "protected_models": list(manifest["protected_models"]),
        "maintenance_capability": capability,
    }
    if manifest["schema_version"] == SCHEMA_VERSION_V1:
        contract["group_xmlids"] = list(manifest["admin"]["group_xmlids"])
    else:
        contract["first_authorization"] = dict(manifest["first_authorization"])
    return contract


def remote_script(operation: str, contract: dict) -> str:
    return r'''
import json
from odoo import fields
from odoo.exceptions import AccessDenied
from odoo.addons.smart_core.security import data_space_provisioning as provisioning
from odoo.addons.smart_core.security import first_authorization as first_policy
from odoo.addons.smart_core.security.group_assignment import verified_sources
from odoo.addons.smart_construction_core.services.product_default_roles import (
    load_product_default_roles,
)

contract = json.loads(__CONTRACT__)
operation = __OPERATION__
requested_operation = operation
password = contract["admin_password"]
database = env.cr.dbname
expected_database = contract["database"]
manifest_schema = contract["manifest_schema_version"]
restore = contract.get("opening_restore")
predecessor = restore["previous_opening"] if restore else None
if database != expected_database:
    raise RuntimeError("TCB_DATABASE_TARGET_MISMATCH")
if provisioning.environment_role(env) != "customer_production":
    raise RuntimeError("TCB_CUSTOMER_PRODUCTION_ROLE_REQUIRED")
if env["ir.config_parameter"].sudo().get_param("sc.tenant.bound_tenant_key", "") != contract["tenant_key"]:
    raise RuntimeError("TCB_TENANT_KEY_MISMATCH")
if operation == "apply" and not (contract.get("instance_generation") and contract.get("database_uuid")):
    raise RuntimeError("TCB_DATABASE_INSTANCE_REQUIRED")
if operation == "apply" or contract.get("instance_generation"):
    provisioning.lock_customer_opening(env)
params = env["ir.config_parameter"].sudo()
database_uuid = params.get_param("database.uuid")
instance_generation = params.get_param(provisioning.OPENING_INSTANCE_PARAM) or None
if contract.get("instance_generation") and (
    database_uuid != contract["database_uuid"]
    or instance_generation != contract["instance_generation"]
):
    raise RuntimeError("TCB_DATABASE_INSTANCE_CHANGED")

Company = env["res.company"].sudo().with_context(active_test=False)
Users = env["res.users"].sudo().with_context(active_test=False)
Registration = env["sc.tenant.company.registration"].sudo().with_context(active_test=False)
BusinessRole = env["sc.business.role"].sudo().with_context(active_test=False)
BusinessRoleChange = env["sc.business.role.change"].sudo().with_context(active_test=False)
importer = env.ref("smart_core.group_smart_core_tenant_payload_importer", raise_if_not_found=False)
if not importer:
    raise RuntimeError("TCB_IMPORTER_GROUP_MISSING")

def groups(xmlids):
    result = {}
    for xmlid in xmlids:
        group = env.ref(xmlid, raise_if_not_found=False)
        if not group or group._name != "res.groups":
            raise RuntimeError("TCB_GROUP_MISSING:%s" % xmlid)
        result[xmlid] = group
    return result

forbidden_groups = groups(contract["forbidden_group_xmlids"])
desired_groups = (
    groups(contract["group_xmlids"])
    if manifest_schema == "tenant_customer_bootstrap.v1"
    else {}
)
admins = Users.search([("login", "=", contract["admin_login"])])
if len(admins) != 1 or not admins.active:
    raise RuntimeError("TCB_ADMIN_IDENTITY_NOT_UNIQUE")
admin = admins
executor = None
executor_env = None
if manifest_schema == "tenant_customer_bootstrap.v2" and contract.get("instance_generation"):
    claim_scope = contract["first_authorization"]
    if any(claim_scope[field] != contract[field] for field in (
        "instance_generation", "database_uuid", "executor_identity_key"
    )):
        raise RuntimeError("TCB_FIRST_AUTHORIZATION_DECLARED_SCOPE_MISMATCH")
if restore and (
    operation != "readback"
    or database_uuid != contract["first_authorization"]["database_uuid"]
    or instance_generation not in (restore["binding"]["previous_generation"], restore["binding"]["generation"])
):
    raise RuntimeError("TCB_FIRST_AUTHORIZATION_RESTORE_INSTANCE_MISMATCH")
if manifest_schema == "tenant_customer_bootstrap.v2":
    executor = env.ref(contract["executor_identity_key"], raise_if_not_found=False)
    if not executor or executor._name != "res.users" or executor.id == admin.id:
        raise RuntimeError("TCB_FIRST_AUTHORIZATION_EXECUTOR_UNAVAILABLE")

tenant_registration_domain = [
    ("tenant_key", "=", contract["tenant_key"]),
    ("data_purpose", "=", "customer"),
]
if Registration.search_count([
    ("tenant_key", "!=", contract["tenant_key"]),
    ("data_purpose", "=", "customer"),
    ("active", "=", True),
]):
    raise RuntimeError("TCB_REGISTRATION_TENANT_MISMATCH")
registrations = Registration.search(tenant_registration_domain + [
    ("source_module", "=", contract["source_module"]),
    ("source_external_key", "=", contract["source_external_key"]),
], limit=2)
if len(registrations) > 1:
    raise RuntimeError("TCB_REGISTRATION_NOT_UNIQUE")
if not registrations and Registration.search_count(tenant_registration_domain):
    raise RuntimeError("TCB_INITIAL_REGISTRATION_MISMATCH")
if registrations and not registrations.active:
    raise RuntimeError("TCB_INITIAL_REGISTRATION_INACTIVE")

if operation == "readback" and contract.get("managed_opening") and not registrations:
    print(__MARKER__ + json.dumps({
        "status": "pending",
        "operation": "readback",
        "database": database,
        "tenant_key": contract["tenant_key"],
    }))
    raise SystemExit(0)

if registrations:
    if operation == "apply" and contract.get("managed_opening"):
        operation = "readback"
    registration = registrations
    company = registration.company_id
    if company.is_platform_bootstrap_company:
        raise RuntimeError("TCB_REGISTRATION_BINDS_BOOTSTRAP_COMPANY")
    if company.name != contract["company_name"]:
        raise RuntimeError("TCB_COMPANY_NAME_MISMATCH")
else:
    if operation != "apply" or contract.get("existing_admin_password"):
        raise RuntimeError("TCB_REGISTRATION_NOT_PROVISIONED")
    companies = Company.search([("is_platform_bootstrap_company", "=", False)], limit=2)
    if len(companies) > 1:
        raise RuntimeError("TCB_BUSINESS_COMPANY_NOT_UNIQUE")
    if companies:
        company = companies
        if company.name != contract["company_name"]:
            raise RuntimeError("TCB_COMPANY_NAME_MISMATCH")
    else:
        company = Company.create({
            "name": contract["company_name"],
            "is_platform_bootstrap_company": False,
        })
    registration = None

before_counts = {
    model: env[model].sudo().with_context(active_test=False).search_count([])
    if model in env else None
    for model in contract["protected_models"]
}
if operation == "apply" and any(value not in (0, None) for value in before_counts.values()):
    raise RuntimeError("TCB_BUSINESS_DATA_NOT_EMPTY")

role_import = None
if operation == "apply":
    role_import = BusinessRole.import_product_default_roles(company_ids=[company.id])
expected_role_codes = sorted(
    str(row["role_code"])
    for row in load_product_default_roles(env)["roles"]
    if row.get("enterprise_role") is True
)
role_rows = BusinessRole.search([
    ("company_id", "=", company.id),
    ("source_kind", "=", "product_default"),
])
role_codes = sorted(role_rows.mapped("code"))
if role_codes != expected_role_codes:
    raise RuntimeError("TCB_DEFAULT_ROLE_CATALOG_MISMATCH")

changed = False
registration_created = False
if operation == "apply":
    if not registration:
        if manifest_schema != "tenant_customer_bootstrap.v2":
            raise RuntimeError("TCB_V1_CANNOT_AUTHORIZE_NEW_OPENING")
        executor_env = env(
            user=executor.id,
            su=False,
            context={
                **env.context,
                "sc_tenant_payload_import": True,
                "sc_tenant_payload_maintenance_capability": contract["maintenance_capability"],
            },
        )
        first_policy.assert_signed_import_executor(
            executor_env,
            contract["executor_identity_key"],
        )
        registration = executor_env["sc.tenant.company.registration"].create({
            "tenant_key": contract["tenant_key"],
            "data_purpose": "customer",
            "company_id": company.id,
            "source_module": contract["source_module"],
            "source_external_key": contract["source_external_key"],
            "active": True,
        })
        registration = Registration.browse(registration.id)
        registration_created = True
        changed = True
        admin.sudo().write({
            "name": contract["admin_name"],
            "email": contract["admin_email"],
            "password": password,
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [env.ref("base.group_user").id])],
            "active": True,
        })
        changed = True

admin.invalidate_recordset()
if not registration:
    raise RuntimeError("TCB_REGISTRATION_NOT_PROVISIONED")
registration.invalidate_recordset()
company.invalidate_recordset()

first_change = None
if manifest_schema == "tenant_customer_bootstrap.v2":
    first_change_domain = [
        ("authority_source", "=", "verified_opening"),
        ("first_authorization_instance_generation", "=", (
            predecessor["first_authorization_instance_generation"] if predecessor else instance_generation
        )),
        ("company_id", "=", company.id),
        ("first_authorization_executor_id", "=", executor.id),
        ("assignment_ids.user_id", "=", admin.id),
    ]
    if predecessor:
        first_change_domain.append(("id", "=", predecessor["first_authorization_change_id"]))
    else:
        first_change_domain.append(("first_authorization_database_uuid", "=", database_uuid))
    first_change = BusinessRoleChange.search(first_change_domain, limit=2)
    if len(first_change) > 1:
        raise RuntimeError("TCB_FIRST_AUTHORIZATION_TASK_NOT_UNIQUE")
    if not first_change:
        if (
            not registration_created or not contract["opening_task_id"]
            or contract["authorization_task_id"] != contract["opening_task_id"]
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_NEW_MANAGED_OPENING_REQUIRED")
        executor_env = env(
            user=executor.id,
            su=False,
            context={
                **env.context,
                "sc_tenant_payload_import": True,
                "sc_tenant_payload_maintenance_capability": contract["maintenance_capability"],
            },
        )
        first_change = executor_env["sc.business.role.change"]._create_first_authorization(
            declaration=contract["first_authorization"],
            declaration_sha256=contract["canonical_manifest_sha256"],
            opening_task_id=contract["opening_task_id"],
            instance_generation=contract["instance_generation"],
            database_uuid=contract["database_uuid"],
            company_id=company.id,
            beneficiary_id=admin.id,
            executor_identity_key=contract["executor_identity_key"],
        )
        changed = True
        first_change.invalidate_recordset()
    else:
        first_change = first_change.sudo()
    assignment = first_change.assignment_ids.ensure_one()
    if predecessor:
        if (
            first_change.state != "done"
            or first_change.first_authorization_task_id != predecessor["first_authorization_task_id"]
            or first_change.role_id.id != predecessor["first_authorization_role_id"]
            or first_change.target_version_id.id != predecessor["first_authorization_role_version_id"]
            or assignment.id != predecessor["first_authorization_assignment_id"]
            or assignment.first_authorization_change_id != first_change
            or registration.id != predecessor["registration_id"]
            or company.id != predecessor["company_id"]
            or admin.id != predecessor["admin_id"]
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_RESTORE_LINEAGE_MISMATCH")
        if assignment.state != restore["verified_role_state"]:
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_RESTORE_STATE_MISMATCH")
        version = assignment.version_id
        if (
            first_change.role_id.code != "business_config_admin"
            or (version.source_digest or (version.authority_snapshot or {}).get("native_authority_digest"))
            != contract["first_authorization"]["role_source_digest"]
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_RESTORE_VERSION_MISMATCH")
    else:
        if (
            contract["opening_task_id"]
            and first_change.first_authorization_task_id != contract["authorization_task_id"]
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_TASK_MISMATCH")
        if (
            first_change.first_authorization_schema != "tenant_customer_bootstrap.v2"
            or first_change.first_authorization_declaration_sha256 != contract["canonical_manifest_sha256"]
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_DECLARATION_CONFLICT")
        version = first_change.target_version_id
    if first_change.state in ("failed", "cancelled") or first_change.validation_status == "rejected":
        raise RuntimeError(
            "TCB_FIRST_AUTHORIZATION_TERMINAL:%s:%s"
            % (first_change.state, first_change.validation_status or "none")
        )
    if first_change.state != "done":
        if first_change.first_authorization_valid_until <= fields.Datetime.now():
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_EXPIRED")
        if changed or requested_operation == "apply":
            env.cr.commit()
            env.registry.signal_changes()
        print(__MARKER__ + json.dumps({
            "ok": True,
            "status": "pending_approval",
            "operation": operation,
            "database": database,
            "database_uuid": database_uuid,
            "instance_generation": instance_generation,
            "tenant_key": contract["tenant_key"],
            "first_authorization": {
                "change_id": first_change.id,
                "task_id": first_change.first_authorization_task_id,
                "assignment_id": assignment.id,
                "beneficiary_id": admin.id,
                "role_id": first_change.role_id.id,
                "role_version_id": first_change.target_version_id.id,
                "role_code": first_change.role_id.code,
                "state": "pending_approval",
                "effective": False,
            },
        }, ensure_ascii=False, sort_keys=True))
        raise SystemExit(0)
    revoked_restore = bool(predecessor and assignment.state == "revoked")
    if not revoked_restore and (assignment.state != "active" or assignment.version_id != version):
        raise RuntimeError("TCB_FIRST_AUTHORIZATION_ASSIGNMENT_NOT_EFFECTIVE")
else:
    revoked_restore = False

direct_groups = admin.groups_id
pending = list(direct_groups.mapped("implied_ids"))
effective = set(direct_groups.ids)
while pending:
    group = pending.pop()
    if group.id in effective:
        continue
    effective.add(group.id)
    pending.extend(group.implied_ids)
effective_rows = env["ir.model.data"].sudo().search([
    ("model", "=", "res.groups"),
    ("res_id", "in", sorted(effective)),
])
effective_xmlids = sorted("%s.%s" % (row.module, row.name) for row in effective_rows)
if any(xmlid in effective_xmlids for xmlid in forbidden_groups):
    raise RuntimeError("TCB_FORBIDDEN_ADMIN_GROUP_EFFECTIVE")
if any(xmlid not in effective_xmlids for xmlid in desired_groups):
    raise RuntimeError("TCB_DESIRED_ADMIN_GROUP_NOT_EFFECTIVE")
if manifest_schema == "tenant_customer_bootstrap.v2":
    sources = verified_sources(admin.sc_group_authority_state)
    assignment_prefix = "business_role_assignment:%s:version:" % assignment.id
    if revoked_restore:
        if any(source.startswith(assignment_prefix) for source in sources):
            raise RuntimeError("TCB_REVOKED_AUTHORIZATION_SOURCE_PRESENT")
    else:
        version._sc_enterprise_assignment_groups()
        granted = set(version._grant_roots())
        if (
            set(sources.get(assignment._source(), ())) != granted
            or (not predecessor and set(sources.get("native", ())) != {env.ref("base.group_user").id})
            or not granted <= effective
        ):
            raise RuntimeError("TCB_FIRST_AUTHORIZATION_ROLE_NOT_EFFECTIVE")
try:
    admin.with_user(admin)._check_credentials(
        contract.get("existing_admin_password") or password, {"interactive": False},
    )
except AccessDenied:
    raise RuntimeError("TCB_ADMIN_PASSWORD_READBACK_FAILED")
if admin.company_id != company or set(admin.company_ids.ids) != {company.id}:
    raise RuntimeError("TCB_ADMIN_COMPANY_SCOPE_MISMATCH")
if registration.company_id != company or not registration.active:
    raise RuntimeError("TCB_REGISTRATION_READBACK_FAILED")
tenant_companies = Registration.search(
    tenant_registration_domain + [("active", "=", True)], order="company_id",
)
if registration not in tenant_companies or any(
    item.company_id.is_platform_bootstrap_company for item in tenant_companies
):
    raise RuntimeError("TCB_TENANT_COMPANY_READBACK_FAILED")

after_counts = {
    model: env[model].sudo().with_context(active_test=False).search_count([])
    if model in env else None
    for model in contract["protected_models"]
}
if after_counts != before_counts:
    raise RuntimeError("TCB_PROTECTED_COUNTS_CHANGED")
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    menu_publication_decision,
    published_route_authority,
)

menu = env.ref("smart_construction_core.menu_sc_enterprise_initialization", raise_if_not_found=False)
admin_env = env(
    user=admin.id,
    su=False,
    context={**env.context, "allowed_company_ids": [company.id]},
)
enterprise_initialization_allowed = bool(
    not revoked_restore and menu and menu.action and menu_publication_decision(
        published_route_authority(admin_env), menu.id, menu.action.id,
    )
)
if contract.get("require_enterprise_initialization") and not (enterprise_initialization_allowed or revoked_restore):
    raise RuntimeError("TCB_ENTERPRISE_INITIALIZATION_NOT_PUBLISHED")
if operation == "apply":
    env.cr.commit()
    env.registry.signal_changes()

print(__MARKER__ + json.dumps({
    "ok": True,
    "status": "passed",
    "operation": operation,
    "database": database,
    "database_uuid": database_uuid,
    "instance_generation": instance_generation,
    "tenant_key": contract["tenant_key"],
    "changed": changed,
    "company": {
        "id": company.id,
        "name": company.name,
        "is_platform_bootstrap_company": company.is_platform_bootstrap_company,
    },
    "registration": {
        "id": registration.id,
        "tenant_key": registration.tenant_key,
        "data_purpose": registration.data_purpose,
        "source_module": registration.source_module,
        "source_external_key": registration.source_external_key,
        "active": registration.active,
    },
    "tenant_companies": [
        {"company_id": item.company_id.id, "registration_id": item.id, "tenant_key": item.tenant_key}
        for item in tenant_companies
    ],
    "admin": {
        "id": admin.id,
        "login": admin.login,
        "name": admin.name,
        "email": admin.email,
        "company_id": admin.company_id.id,
        "company_ids": admin.company_ids.ids,
        "password_verified": True,
        "effective_group_xmlids": effective_xmlids,
    },
    "default_roles": {
        "count": len(role_codes),
        "codes": role_codes,
        "import_result": role_import,
    },
    "first_authorization": ({
        "change_id": first_change.id,
        "task_id": first_change.first_authorization_task_id,
        "origin_generation": first_change.first_authorization_instance_generation,
        "assignment_id": assignment.id,
        "beneficiary_id": admin.id,
        "role_id": first_change.role_id.id,
        "role_version_id": first_change.target_version_id.id,
        "role_code": first_change.role_id.code,
        "state": "revoked" if revoked_restore else "completed",
        "effective": not revoked_restore,
        "effective_role_version_id": None if revoked_restore else version.id,
    } if manifest_schema == "tenant_customer_bootstrap.v2" else None),
    "enterprise_initialization_allowed": enterprise_initialization_allowed,
    "before_counts": before_counts,
    "after_counts": after_counts,
}, ensure_ascii=False, sort_keys=True))
'''.replace(
        "__CONTRACT__", repr(json.dumps(contract, ensure_ascii=False, sort_keys=True))
    ).replace(
        "__OPERATION__", repr(operation)
    ).replace(
        "__MARKER__", repr(MARKER)
    )


def remote_command(duty: dict, contract: dict) -> str:
    project = str((duty.get("cluster") or {}).get("compose_project") or "")
    container = "%s-odoo-1" % project
    database = str(duty["database"])
    args = [
        "docker", "exec", "-i",
        "-e", "SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY=%s"
        % contract["maintenance_capability"],
        container,
        duty_runtime.APPLICATION_ENTRY,
        "shell",
        "-c", duty_runtime.ODOO_CONF,
        "-d", database,
        "--no-http", "--workers=0", "--max-cron-threads=0", "--log-level=error",
    ]
    return " ".join(shlex.quote(value) for value in args)


def validate_receipt(payload: dict, contract: dict, operation: str, duty: dict) -> None:
    if not isinstance(payload, dict):
        raise BootstrapError("customer bootstrap emitted no receipt")
    if payload.get("ok") is not True or payload.get("status") != "passed":
        raise BootstrapError("customer bootstrap did not pass")
    if payload.get("operation") != operation:
        raise BootstrapError("receipt names another operation")
    if payload.get("database") != str(duty["database"]):
        raise BootstrapError("receipt names another database")
    if payload.get("tenant_key") != contract["tenant_key"]:
        raise BootstrapError("receipt names another tenant")
    if contract.get("instance_generation") and any(
        payload.get(key) != contract[key] for key in ("instance_generation", "database_uuid")
    ):
        raise BootstrapError("receipt names another database instance")
    company = payload.get("company")
    registration = payload.get("registration")
    admin = payload.get("admin")
    if (
        not isinstance(company, dict)
        or company.get("name") != contract["company_name"]
        or company.get("is_platform_bootstrap_company") is not False
    ):
        raise BootstrapError("company readback is invalid")
    if (
        not isinstance(registration, dict)
        or registration.get("tenant_key") != contract["tenant_key"]
        or registration.get("data_purpose") != "customer"
        or registration.get("source_module") != contract["source_module"]
        or registration.get("source_external_key") != contract["source_external_key"]
        or registration.get("active") is not True
    ):
        raise BootstrapError("registration readback is invalid")
    tenant_companies = payload.get("tenant_companies")
    if not isinstance(tenant_companies, list) or any(
        not isinstance(item, dict)
        or item.get("tenant_key") != contract["tenant_key"]
        or type(item.get("company_id")) is not int or item["company_id"] <= 0
        or type(item.get("registration_id")) is not int or item["registration_id"] <= 0
        for item in tenant_companies
    ):
        raise BootstrapError("tenant company readback is invalid")
    company_ids = {item["company_id"] for item in tenant_companies}
    registration_ids = {item["registration_id"] for item in tenant_companies}
    if (
        len(company_ids) != len(tenant_companies)
        or len(registration_ids) != len(tenant_companies)
        or not any(item["company_id"] == company.get("id") and item["registration_id"] == registration.get("id")
                   for item in tenant_companies)
    ):
        raise BootstrapError("initial registration is missing or duplicated in tenant company readback")
    if (
        not isinstance(admin, dict)
        or admin.get("login") != contract["admin_login"]
        or admin.get("password_verified") is not True
        or admin.get("company_ids") != [company.get("id")]
        or set(contract["forbidden_group_xmlids"]).intersection(set(admin.get("effective_group_xmlids") or []))
    ):
        raise BootstrapError("administrator readback is invalid")
    if contract.get("manifest_schema_version") == SCHEMA_VERSION_V1:
        if not set(contract["group_xmlids"]).issubset(
            set(admin.get("effective_group_xmlids") or [])
        ):
            raise BootstrapError("administrator readback is invalid")
    else:
        first_authorization = payload.get("first_authorization")
        revoked_restore = bool(
            contract.get("opening_restore") and isinstance(first_authorization, dict)
            and first_authorization.get("state") == "revoked"
        )
        if (
            not isinstance(first_authorization, dict)
            or first_authorization.get("role_code")
            != FIRST_AUTHORIZATION_ROLE_CODE
            or first_authorization.get("state") != ("revoked" if revoked_restore else "completed")
            or first_authorization.get("effective") is not (not revoked_restore)
            or type(first_authorization.get("task_id")) is not int
            or first_authorization["task_id"] <= 0
            or not first_authorization.get("origin_generation")
            or first_authorization.get("beneficiary_id")
            != (admin.get("id") if isinstance(admin, dict) else None)
            or not isinstance(first_authorization.get("change_id"), int)
            or first_authorization.get("change_id", 0) <= 0
            or not isinstance(first_authorization.get("assignment_id"), int)
            or first_authorization.get("assignment_id", 0) <= 0
            or not isinstance(first_authorization.get("role_id"), int)
            or first_authorization.get("role_id", 0) <= 0
            or not isinstance(first_authorization.get("role_version_id"), int)
            or first_authorization.get("role_version_id", 0) <= 0
        ):
            raise BootstrapError("first-authorization readback is invalid")
    roles = payload.get("default_roles")
    if (
        not isinstance(roles, dict)
        or not isinstance(roles.get("count"), int)
        or roles["count"] <= 0
        or not isinstance(roles.get("codes"), list)
        or "pm" not in roles["codes"]
        or "project_member" not in roles["codes"]
        or len(roles["codes"]) != len(set(roles["codes"]))
    ):
        raise BootstrapError("default role readback is invalid")
    if payload.get("before_counts") != payload.get("after_counts"):
        raise BootstrapError("protected business counts changed")


def _run_make(target: str, *, variables: dict[str, str], environment: dict[str, str]) -> subprocess.CompletedProcess:
    command = ["make", "--no-print-directory", target]
    command.extend("%s=%s" % (key, value) for key, value in sorted(variables.items()))
    result = subprocess.run(
        command,
        cwd=ROOT,
        env={**os.environ, **environment},
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise BootstrapError(
            "%s failed: %s" % (
                target,
                ((result.stderr or result.stdout or "").strip()[-1600:],),
            )
        )
    return result


def database_reset(
    *,
    ssh_host: str,
    declaration_path: Path,
    entry_path: Path,
    manifest_path: Path,
    signature_path: Path,
    public_key_path: Path,
    manifest_sha256: str,
    duty_name: str,
    expected_sha: str,
    evidence: Path,
    skip_recovery_point: bool,
    reset_reason: str,
) -> dict:
    """Run the generic customer reset through the governed Make entries.

    The read-only plan derives the exact declaration/entry digests before any
    destructive command. The reset rebuilds only the selected customer dev duty
    or reads back its already-bound replacement. The caller then checks whether
    the signed business opening is still pending.
    """
    if not FULL_SHA.fullmatch(expected_sha or ""):
        raise BootstrapError("customer reset requires a full expected SHA")
    if not entry_path.is_file():
        raise BootstrapError("customer reset requires the generated runtime entry")
    if not SHA256.fullmatch(manifest_sha256):
        raise BootstrapError("customer reset requires the verified bootstrap declaration digest")
    if skip_recovery_point and not reset_reason.strip():
        raise BootstrapError("no-backup customer reset requires an explicit reason")

    evidence.parent.mkdir(parents=True, exist_ok=True)
    plan_report = evidence.with_name(evidence.name + ".plan.json")
    reset_report = evidence.with_name(evidence.name + ".reset.json")
    common = {
        "DAILY_RUNTIME_SSH_HOST": ssh_host,
        "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": duty_name,
        "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION": str(declaration_path),
        "DAILY_RUNTIME_EXPECTED_SHA": expected_sha,
        "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
        "DAILY_RUNTIME_TENANT_BOOTSTRAP_MANIFEST": str(manifest_path),
        "DAILY_RUNTIME_TENANT_BOOTSTRAP_SIGNATURE": str(signature_path),
        "DAILY_RUNTIME_TENANT_BOOTSTRAP_PUBLIC_KEY": str(public_key_path),
        "DAILY_RUNTIME_DUTY_EXPECT_RESET_MANIFEST_SHA256": manifest_sha256,
    }
    _run_make(
        "daily.runtime.database.duty.plan",
        variables={**common, "DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT": str(plan_report),
                   "DAILY_RUNTIME_DATABASE_DUTY_RESET_PLAN_FOR": str(reset_report)},
        environment={},
    )
    try:
        plan = json.loads(plan_report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BootstrapError("customer reset plan is unreadable") from exc
    declaration_digest = str(plan.get("declaration_digest") or "")
    entry_digest = str(plan.get("entry_digest") or "")
    if not SHA256.fullmatch(declaration_digest) or not SHA256.fullmatch(entry_digest):
        raise BootstrapError("customer reset plan lacks reviewed declaration digests")

    variables = {
        **common,
        "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST": declaration_digest,
        "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST": entry_digest,
        "DAILY_RUNTIME_DATABASE_DUTY_RESET_REPORT": str(reset_report),
        "DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT": "1" if skip_recovery_point else "0",
        "DAILY_RUNTIME_DUTY_SKIP_RECOVERY_POINT_REASON": reset_reason,
    }
    _run_make(
        "daily.runtime.database.duty.reset",
        variables=variables,
        environment={
            "SC_CONFIRM_DAILY_RUNTIME_DUTY_RESET":
                "RESET_DAILY_RUNTIME_CUSTOMER_TENANT_FROM_SIGNED_BOOTSTRAP",
        },
    )
    try:
        report = json.loads(reset_report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BootstrapError("customer reset receipt is unreadable") from exc
    if report.get("status") != "PASS":
        raise BootstrapError("customer reset receipt did not pass")
    instances = [
        row.get("instance_binding") or {} for row in (report.get("observation") or {}).get("duties", [])
        if row.get("duty") == duty_name
    ]
    if len(instances) != 1 or not instances[0].get("generation") or not instances[0].get("database_uuid"):
        raise BootstrapError("customer reset receipt lacks the replacement database identity")
    return {
        "status": "PASS",
        "plan_report": str(plan_report),
        "reset_report": str(reset_report),
        "declaration_digest": declaration_digest,
        "entry_digest": entry_digest,
        "expected_sha": expected_sha,
        "skip_recovery_point": skip_recovery_point,
        "reason": reset_reason,
        "receipt": report,
        "instance_binding": instances[0],
    }


def _run_tenant_opening(ssh_host, duty, contract, script, *, timeout=None):
    result = subprocess.run(
        [
            "ssh",
            "-o", "BatchMode=yes",
            "-o", "ConnectTimeout=10",
            ssh_host,
            remote_command(duty, contract),
        ],
        input=script,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=timeout,
    )
    if result.returncode:
        raise BootstrapError(
            "customer bootstrap failed: %s"
            % ((result.stderr or result.stdout or "").strip()[-1200:],)
        )
    payload = None
    for line in reversed((result.stdout or "").splitlines()):
        if line.startswith(MARKER):
            payload = json.loads(line[len(MARKER):])
            break
    return payload


def load_legacy_reconciliation(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise BootstrapError("legacy reconciliation declaration is unreadable") from error
    if not isinstance(payload, dict) or set(payload) != {
        "schema_version", "tenant_key", "namespace_id", "database_uuid", "database_oid",
        "company_id", "registration_id", "admin_id", "admin_login",
        "historical_receipt_sha256", "evidence_ref", "issued_at_utc", "valid_until_utc",
    } or payload["schema_version"] != "tenant_legacy_reconciliation.v1":
        raise BootstrapError("legacy reconciliation declaration has an invalid field set")
    for name, pattern in (
        ("tenant_key", TENANT_KEY), ("namespace_id", re.compile(r"ns_[0-9a-f]{12}")),
        ("admin_login", LOGIN), ("historical_receipt_sha256", SHA256),
        ("database_oid", re.compile(r"[1-9][0-9]*")),
    ):
        if not isinstance(payload[name], str) or not pattern.fullmatch(payload[name]):
            raise BootstrapError("legacy reconciliation declaration has an invalid " + name)
    if any(type(payload[key]) is not int or payload[key] <= 0
           for key in ("company_id", "registration_id", "admin_id")):
        raise BootstrapError("legacy reconciliation declaration has an invalid customer identity")
    if not isinstance(payload["evidence_ref"], str) or not 0 < len(payload["evidence_ref"].strip()) <= 250:
        raise BootstrapError("legacy reconciliation declaration requires an evidence reference")
    try:
        if str(UUID(payload["database_uuid"])) != payload["database_uuid"]:
            raise ValueError()
        issued = datetime.strptime(payload["issued_at_utc"], "%Y-%m-%dT%H:%M:%SZ")
        expires = datetime.strptime(payload["valid_until_utc"], "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, AttributeError) as error:
        raise BootstrapError("legacy reconciliation declaration has an invalid UUID or validity window") from error
    if not issued <= datetime.utcnow() < expires or expires - issued > timedelta(hours=72):
        raise BootstrapError("legacy reconciliation declaration is outside the authorized window")
    return payload


def observe_legacy_customer(host, duty, signed, *, generation=None):
    script = r'''
import json
from odoo.addons.smart_core.security import data_space_provisioning as provisioning
scope = __SCOPE__
database = __DATABASE__
generation = __GENERATION__
if not generation:
    env.cr.rollback()
    env.cr.execute("SET TRANSACTION READ ONLY")
if env.cr.dbname != database or provisioning.environment_role(env) != "customer_production":
    raise RuntimeError("legacy reconciliation target mismatch")
if generation:
    provisioning.lock_customer_opening(env)
params = env["ir.config_parameter"].sudo()
instance_generation = params.get_param(provisioning.OPENING_INSTANCE_PARAM) or None
env.cr.execute("SELECT oid FROM pg_database WHERE datname = current_database()")
database_oid = str(env.cr.fetchone()[0])
registration = env["sc.tenant.company.registration"].sudo().search([
    ("tenant_key", "=", scope["tenant_key"]), ("data_purpose", "=", "customer"), ("active", "=", True),
]).ensure_one()
admin = env["res.users"].sudo().browse(scope["admin_id"]).exists().ensure_one()
if (
    params.get_param("sc.tenant.bound_tenant_key") != scope["tenant_key"]
    or params.get_param("database.uuid") != scope["database_uuid"]
    or database_oid != scope["database_oid"]
    or registration.id != scope["registration_id"]
    or registration.company_id.id != scope["company_id"]
    or registration.company_id.is_platform_bootstrap_company
    or not admin.active or admin.share or admin.login != scope["admin_login"]
    or admin.company_id != registration.company_id
):
    raise RuntimeError("legacy reconciliation customer facts mismatch")
if generation:
    if instance_generation not in (None, generation):
        raise RuntimeError("legacy reconciliation customer generation mismatch")
    provisioning.project_opening_instance(
        env, tenant_key=scope["tenant_key"], database_uuid=scope["database_uuid"],
        generation=generation, expected_generation=None,
    )
    env.cr.commit()
    instance_generation = generation
print(__MARKER__ + json.dumps({"instance_generation": instance_generation}))
'''.replace("__SCOPE__", repr(signed)).replace("__DATABASE__", repr(duty["database"])).replace(
        "__GENERATION__", repr(generation)
    ).replace("__MARKER__", repr(MARKER))
    result = _run_tenant_opening(host, duty, {"maintenance_capability": ""}, script, timeout=90)
    if not isinstance(result, dict) or set(result) != {"instance_generation"}:
        raise BootstrapError("legacy reconciliation customer returned no identity observation")
    return result["instance_generation"]


def assert_exact_deployed_duties(host, declaration, duty, expected_sha):
    if not FULL_SHA.fullmatch(expected_sha or ""):
        raise BootstrapError("tenant operation requires the exact deployed revision")
    controls = [row for row in declaration["duties"] if row.get("duty") == "platform_control"]
    if len(controls) != 1:
        raise BootstrapError("platform control duty is not uniquely declared")
    for target in (*controls, duty):
        project = str((target.get("cluster") or {}).get("compose_project") or "")
        if not COMPOSE_PROJECT.fullmatch(project):
            raise BootstrapError("tenant operation has an invalid application container")
        observed = _ssh(host, shlex.join(["docker", "exec", project + "-odoo-1", "printenv", "DB_NAME", "SC_SOURCE_REVISION"]))
        if observed.returncode or observed.stdout.splitlines() != [target["database"], expected_sha]:
            raise BootstrapError("tenant operation deployed revision or database mismatch")

def reconcile_legacy_instance(host, declaration, duty, signed, *, plan, expected_sha):
    if signed["tenant_key"] != duty["tenant_key"]:
        raise BootstrapError("legacy reconciliation declaration belongs to another tenant")
    assert_exact_deployed_duties(host, declaration, duty, expected_sha)
    scope = opening_control(host, declaration, duty, "legacy_reconciliation")
    if any(scope.get(key) != signed[key] for key in ("namespace_id", "historical_receipt_sha256")):
        raise BootstrapError("legacy reconciliation historical proof or namespace mismatch")
    witness = {key: signed[key] for key in (
        "namespace_id", "historical_receipt_sha256", "database_uuid", "database_oid",
        "company_id", "admin_id", "registration_id",
    )}
    witness["declaration_sha256"] = hashlib.sha256(canonical_manifest(signed)).hexdigest()
    binding = scope["binding"]
    if binding and (
        binding.get("operation") != "reconcile" or binding.get("evidence_ref") != signed["evidence_ref"]
        or binding.get("reconciliation") != witness
    ):
        raise BootstrapError("legacy reconciliation conflicts with the current platform instance")
    generation = observe_legacy_customer(host, duty, signed)
    reserved_generation = binding.get("generation")
    if generation not in (None, reserved_generation) or (
        binding.get("database_uuid")
        and (generation != reserved_generation or binding["database_uuid"] != signed["database_uuid"])
    ):
        raise BootstrapError("legacy reconciliation does not match the customer instance projection")
    writes = False
    if not plan and not binding.get("database_uuid"):
        reserved = opening_control(
            host, declaration, duty, "instance_begin", operation="reconcile",
            evidence_ref=signed["evidence_ref"], previous_generation=None, reconciliation=witness,
        )
        generation = reserved["generation"]
        if observe_legacy_customer(host, duty, signed, generation=generation) != generation:
            raise BootstrapError("legacy reconciliation projection could not be confirmed")
        binding = opening_control(
            host, declaration, duty, "instance_bind", instance_generation=generation,
            database_uuid=signed["database_uuid"],
        )
        if binding.get("database_uuid") != signed["database_uuid"] or binding.get("generation") != generation:
            raise BootstrapError("legacy reconciliation platform binding could not be confirmed")
        writes = True
    return {
        "status": "PASS", "operation": "reconcile-legacy-plan" if plan else "reconcile-legacy",
        "writes": writes, "database": duty["database"], "tenant_key": duty["tenant_key"],
        "namespace_id": scope["namespace_id"], "instance_binding": binding, "customer_generation": generation,
        "evidence_ref": signed["evidence_ref"], "witness": witness,
    }


def supplement_subject(signed, key_digest):
    return first_authorization_policy().supplement_subject(signed, key_digest)


def supplement_approval_facts(approvals, duty, signed, subject):
    if not isinstance(approvals, list):
        raise BootstrapError("role supplement platform approval response is invalid")
    matching = [
        row for row in approvals
        if isinstance(row, dict) and row.get("db_name") == duty["database"]
        and row.get("tenant_key") == duty["tenant_key"]
        and row.get("operator_identity_key") == signed["executor_identity_key"]
        and row.get("authorized_operations") == ["role_supplement"]
        and row.get("subject_checksum") == subject
        and row.get("evidence_reference") == signed["evidence_ref"]
        and row.get("approved_by") and row.get("requested_by") and row["approved_by"] != row["requested_by"]
        and type(row.get("access_id")) is int and row["access_id"] > 0
        and str(row.get("valid_until") or "").replace(" ", "T") + "Z" >= signed["valid_until_utc"]
    ]
    if not matching:
        raise BootstrapError("role supplement signing source has no covering independent platform approval")
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    active = [
        row["access_id"] for row in matching if row.get("state") == "approved"
        and row.get("valid_from") and row["valid_from"] <= now < row["valid_until"]
    ]
    return matching[0]["access_id"], active


def execute_role_supplement(host, declaration, duty, signed, *, key_digest, plan, expected_sha):
    if signed["tenant_key"] != duty["tenant_key"]:
        raise BootstrapError("role supplement declaration belongs to another tenant")
    executor_key = duty_runtime.operator_identity_key(duty)
    if signed["executor_identity_key"] != executor_key:
        raise BootstrapError("role supplement executor differs from the declared duty operator")
    assert_exact_deployed_duties(host, declaration, duty, expected_sha)
    scope = opening_control(host, declaration, duty, "legacy_reconciliation")
    subject = supplement_subject(signed, key_digest)
    approvals = opening_control(host, declaration, duty, "supplement_approval", subject_checksum=subject)
    query_approval_id, active_approval_ids = supplement_approval_facts(approvals, duty, signed, subject)
    binding = scope["binding"]
    witness = binding.get("reconciliation") or {}
    if (
        scope["namespace_id"] != signed["namespace_id"]
        or binding.get("operation") != "reconcile"
        or binding.get("generation") != signed["instance_generation"]
        or binding.get("database_uuid") != signed["database_uuid"]
        or witness.get("historical_receipt_sha256") != scope["historical_receipt_sha256"]
        or witness.get("database_oid") != signed["database_oid"]
        or witness.get("registration_id") != signed["registration_id"]
        or witness.get("company_id") != signed["company_id"]
        or witness.get("admin_id") != signed["beneficiary_id"]
    ):
        raise BootstrapError("role supplement does not match the verified legacy instance and administrator")
    approval_query = {"key_digest": key_digest, "subject": subject, "active_ids": active_approval_ids}
    result = run_supplement_customer(
        host, duty, signed, approval_query, expected_sha, phase="plan" if plan else "prepare",
    )
    readiness = result.get("readiness")
    consumption_id = None
    if not plan and readiness:
        consumption = opening_control(
            host, declaration, duty, "supplement_consume",
            operator_identity_key=executor_key, readiness=readiness,
        )
        if consumption == {"status": "inactive"}:
            result["original_platform_approval_active"] = False
        else:
            if (
                not isinstance(consumption, dict) or consumption.get("status") != "consumed"
                or consumption.get("readiness") != readiness
                or type(consumption.get("operation_id")) is not int or consumption["operation_id"] <= 0
            ):
                raise BootstrapError("platform role supplement consumption could not be confirmed")
            final = run_supplement_customer(
                host, duty, signed, approval_query, expected_sha, phase="finalize", consumption=consumption,
            )
            if final["batch_id"] != result["batch_id"]:
                raise BootstrapError("role supplement finalized another batch")
            final["writes"] = final["writes"] or result["writes"]
            final["original_platform_approval_active"] = True
            result = final
            consumption_id = consumption["operation_id"]
    if (
        result["batch_state"] == "preview"
        and result.get("original_platform_approval_active") is not True
    ):
        status = "PLATFORM_APPROVAL_INACTIVE"
    elif plan or result.get("supplement_effective") is True:
        status = "PASS"
    elif result["batch_state"] == "preview" and result["approval_status"] in ("waiting", "pending"):
        status = "PENDING_AUTHORIZATION"
    else:
        status = "NOT_EFFECTIVE"
    return {
        **result, "status": status, "operation": "supplement-role-plan" if plan else "supplement-role",
        "tenant_key": signed["tenant_key"], "database": duty["database"],
        "instance_generation": signed["instance_generation"],
        "manifest_sha256": hashlib.sha256(canonical_manifest(signed)).hexdigest(),
        "evidence_ref": signed["evidence_ref"], "queried_platform_approval_id": query_approval_id,
        "queried_active_approval_ids": active_approval_ids,
        "platform_consumption_id": consumption_id,
        "approved_subject_sha256": subject, "public_key_sha256": key_digest,
    }


def execute_tenant_owner(host, declaration, duty, signed, expected_sha):
    if signed["tenant_key"] != duty["tenant_key"] or signed["database"] != duty["database"]:
        raise BootstrapError("tenant owner action belongs to another tenant instance")
    assert_exact_deployed_duties(host, declaration, duty, expected_sha)
    approval = opening_control(host, declaration, duty, "tenant_owner_approval", owner_scope=signed)
    subject = first_authorization_policy().tenant_owner_subject(signed)
    if (
        not isinstance(approval, dict) or approval.get("state") != "approved"
        or approval.get("db_name") != duty["database"] or approval.get("tenant_key") != duty["tenant_key"]
        or approval.get("authorized_operations") != [signed["operation"]]
        or approval.get("subject_checksum") != subject
    ):
        raise BootstrapError("tenant owner platform approval could not be confirmed")

    result = run_tenant_owner_customer(host, duty, signed, expected_sha, approval)
    readiness = result.get("readiness")
    if readiness:
        consumption = opening_control(
            host, declaration, duty, "tenant_owner_consume", owner_scope=signed, readiness=readiness,
        )
        if consumption == {"status": "inactive"}:
            return {**result, "status": "PLATFORM_APPROVAL_INACTIVE", "operation": signed["operation"]}
        if (
            not isinstance(consumption, dict) or consumption.get("status") != "consumed"
            or consumption.get("operation") != signed["operation"]
            or consumption.get("authorization_id") != signed["authorization_id"]
            or consumption.get("subject_sha256") != subject or consumption.get("readiness") != readiness
            or type(consumption.get("operation_id")) is not int or consumption["operation_id"] <= 0
        ):
            raise BootstrapError("tenant owner platform consumption could not be confirmed")
        result = run_tenant_owner_customer(host, duty, signed, expected_sha, approval, consumption=consumption)
        if (
            result["batch_id"] != readiness["batch_id"]
            or result["assignment_id"] != readiness["assignment_id"]
            or (result["batch_state"] == "done" and result["consumption_id"] != consumption["operation_id"])
        ):
            raise BootstrapError("tenant owner confirmation belongs to another batch")

    expected_state = "revoked" if signed["operation"] == "tenant_owner_revoke" else "active"
    if result["batch_state"] == "done" and result["assignment_state"] == expected_state:
        if any(type(result.get(key)) is not int or result[key] <= 0
               for key in ("consumption_id", "authority_event_id")):
            raise BootstrapError("tenant owner final receipt is missing its platform or role audit")
        status = "PASS"
    elif result["batch_state"] == "preview" and result["approval_status"] in ("waiting", "pending"):
        status = "PENDING_AUTHORIZATION"
    else:
        status = "NOT_EFFECTIVE"
    return {
        **result, "status": status, "operation": signed["operation"], "tenant_key": signed["tenant_key"],
        "database": signed["database"], "authorization_id": signed["authorization_id"],
    }


def run_tenant_owner_customer(host, duty, signed, expected_sha, approval, *, consumption=None):
    program = (
        f"scope, revision, approval, consumption = {(signed, expected_sha, approval, consumption)!r}\n"
    ) + r"""
import json
import os

if env.cr.dbname != scope["database"] or os.environ.get("SC_SOURCE_REVISION") != revision:
    raise RuntimeError("TENANT_OWNER_DEPLOYED_TARGET_MISMATCH")
change = env["sc.business.role.change"].with_context(
    sc_tenant_payload_import=True,
    sc_tenant_payload_maintenance_capability=os.environ["SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY"],
)
if consumption is None:
    result = change._prepare_tenant_owner(scope, approval)
else:
    result = change._finalize_tenant_owner(scope, consumption)
env.cr.commit()
env.registry.signal_changes()
print(__MARKER__ + json.dumps(result))
""".replace("__MARKER__", repr(MARKER))
    result = _run_tenant_opening(
        host, duty, {"maintenance_capability": secrets.token_hex(32)}, program, timeout=90,
    )
    if (
        not isinstance(result, dict)
        or any(type(result.get(field)) is not int or result[field] <= 0 for field in ("batch_id", "assignment_id"))
        or result.get("batch_state") not in ("draft", "preview", "done", "failed", "cancelled")
    ):
        raise BootstrapError("tenant owner customer batch could not be confirmed")
    return result


def run_supplement_customer(host, duty, signed, approval_query, expected_sha, *, phase, consumption=None):
    capability = "" if phase == "plan" else secrets.token_hex(32)
    program = (
        f"scope, phase, database, revision, approval_query, consumption = "
        f"{(signed, phase, duty['database'], expected_sha, approval_query, consumption)!r}\n"
    ) + r"""
import json
import os

if env.cr.dbname != database or os.environ.get("SC_SOURCE_REVISION") != revision:
    raise RuntimeError("ROLE_SUPPLEMENT_DEPLOYED_TARGET_MISMATCH")
if phase == "plan":
    env.cr.rollback()
    env.cr.execute("SET TRANSACTION READ ONLY")
change = env["sc.business.role.change"]
executor = change._supplement_executor(scope)
operator = change.with_user(executor).with_context(
    allowed_company_ids=[scope["company_id"]],
    sc_tenant_payload_import=True,
    sc_tenant_payload_maintenance_capability=os.environ["SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY"],
)
if phase == "plan":
    batch, target = operator._read_role_supplement(scope)
    writes = False
elif phase == "prepare":
    batch, writes = operator._create_role_supplement(
        scope, key_digest=approval_query["key_digest"], active_approval_ids=approval_query["active_ids"],
    )
    target = batch.assignment_ids.ensure_one()
else:
    batch, writes = operator._finalize_role_supplement(
        scope, key_digest=approval_query["key_digest"], consumption=consumption,
    )
    target = batch.assignment_ids.ensure_one()
origin = batch._supplement_origin(approval_query["key_digest"], approval_query["subject"]) if batch else None
if not origin and not approval_query["active_ids"]:
    raise RuntimeError("ROLE_SUPPLEMENT_ACTIVE_PLATFORM_APPROVAL_REQUIRED")
authority = batch._supplement_effectiveness() if batch else {}
result = {
    "authorization_id": scope["authorization_id"], "executor_id": executor.id,
    "assignment_id": target.id, "assignment_state": target.state,
    "batch_id": batch.id or None, "batch_state": batch.state if batch else None,
    "approval_status": batch.validation_status if batch else None,
    "approval_required": env["sc.approval.policy"].sudo().is_approval_required(
        change._name, company=target.role_id.company_id,
    ),
    "writes": writes, "original_platform_approval": origin,
    "original_platform_approval_active": origin["approval_id"] in approval_query["active_ids"] if origin else None,
    "readiness": batch._supplement_readiness() if batch else None,
    **authority,
}
if phase != "plan":
    env.cr.commit()
""" + f"print({MARKER!r} + json.dumps(result))\n"
    result = _run_tenant_opening(host, duty, {"maintenance_capability": capability}, program, timeout=120)
    if (
        not isinstance(result, dict)
        or result.get("authorization_id") != signed["authorization_id"]
        or result.get("assignment_id") != signed["assignment_id"]
        or type(result.get("writes")) is not bool
        or (phase == "plan" and result["writes"])
        or (phase != "plan" and not result.get("batch_id"))
    ):
        raise BootstrapError("role supplement returned no matching receipt")
    return result


def execute(
    *,
    ssh_host: str,
    declaration_path: Path,
    duty_name: str,
    manifest_path: Path,
    signature_path: Path,
    public_key_path: Path,
    operation: str,
    entry_path: Path | None = None,
    expected_sha: str = "",
    skip_recovery_point: bool = False,
    reset_reason: str = "",
    evidence_path: Path | None = None,
    publish_platform_proof: bool = False,
    existing_admin_password: str = "",
    opening_claim: dict | None = None,
    opening_declaration: dict | None = None,
    reconcile_instance_evidence: str = "",
    previous_instance_generation: str = "",
) -> dict:
    if operation in TENANT_OWNER_OPERATIONS:
        if any((opening_claim, publish_platform_proof, reconcile_instance_evidence, previous_instance_generation,
                existing_admin_password, entry_path, skip_recovery_point, reset_reason)):
            raise BootstrapError("tenant owner execution accepts only its independently authorized action")
        if os.environ.get(TENANT_OWNER_CONFIRM_ENV) != TENANT_OWNER_CONFIRM_VALUE:
            raise BootstrapError("%s must equal %s" % (TENANT_OWNER_CONFIRM_ENV, TENANT_OWNER_CONFIRM_VALUE))
        signed = first_authorization_policy().validate_tenant_owner_authorization(
            json.loads(manifest_path.read_text(encoding="utf-8"))
        )
        if signed["operation"] != operation.replace("-", "_"):
            raise BootstrapError("tenant owner action does not match the signed declaration")
        verify_signature(signed, signature_path, public_key_path)
        declaration = opening_declaration or duty_identity.load_declaration(
            declaration_path, instances_reader=duty_identity.ssh_instances_reader(ssh_host),
        )
        return execute_tenant_owner(ssh_host, declaration, resolve_duty(declaration, duty_name), signed, expected_sha)

    if operation in SUPPLEMENT_OPERATIONS:
        if any((opening_claim, publish_platform_proof, reconcile_instance_evidence, previous_instance_generation,
                existing_admin_password, entry_path, skip_recovery_point, reset_reason)):
            raise BootstrapError("role supplement is limited to the independently authorized existing draft")
        if operation == "supplement-role" and os.environ.get(SUPPLEMENT_CONFIRM_ENV) != SUPPLEMENT_CONFIRM_VALUE:
            raise BootstrapError("%s must equal %s" % (SUPPLEMENT_CONFIRM_ENV, SUPPLEMENT_CONFIRM_VALUE))
        signed = first_authorization_policy().validate_supplement(
            json.loads(manifest_path.read_text(encoding="utf-8"))
        )
        if public_key_path.is_symlink() or not public_key_path.is_file():
            raise BootstrapError("role supplement signing key is unavailable")
        key_bytes = public_key_path.read_bytes()
        with tempfile.TemporaryDirectory(prefix="role-supplement-key-") as directory:
            verification_key = Path(directory) / "public.pem"
            verification_key.write_bytes(key_bytes)
            verify_signature(signed, signature_path, verification_key)
        declaration = opening_declaration or duty_identity.load_declaration(
            declaration_path, instances_reader=duty_identity.ssh_instances_reader(ssh_host),
        )
        return execute_role_supplement(
            ssh_host, declaration, resolve_duty(declaration, duty_name), signed,
            key_digest=hashlib.sha256(key_bytes).hexdigest(),
            plan=operation.endswith("-plan"), expected_sha=expected_sha,
        )
    if operation in LEGACY_OPERATIONS:
        if any((opening_claim, publish_platform_proof, reconcile_instance_evidence, previous_instance_generation,
                existing_admin_password, entry_path, skip_recovery_point, reset_reason)):
            raise BootstrapError("legacy reconciliation is limited to binding reviewed instance identity")
        if operation == "reconcile-legacy" and os.environ.get(LEGACY_CONFIRM_ENV) != LEGACY_CONFIRM_VALUE:
            raise BootstrapError("%s must equal %s" % (LEGACY_CONFIRM_ENV, LEGACY_CONFIRM_VALUE))
        signed = load_legacy_reconciliation(manifest_path)
        verify_signature(signed, signature_path, public_key_path)
        declaration = opening_declaration or duty_identity.load_declaration(
            declaration_path, instances_reader=duty_identity.ssh_instances_reader(ssh_host),
        )
        duty = resolve_duty(declaration, duty_name)
        return reconcile_legacy_instance(
            ssh_host, declaration, duty, signed, plan=operation.endswith("-plan"), expected_sha=expected_sha,
        )
    if reconcile_instance_evidence and operation != "reserve-restore" and (
        operation != "readback" or opening_claim or not publish_platform_proof
    ):
        raise BootstrapError("instance reconciliation requires explicit signed readback and proof publication")
    manifest = load_manifest(manifest_path)
    verify_signature(manifest, signature_path, public_key_path)
    if operation == "reserve-restore" and manifest["schema_version"] != SCHEMA_VERSION:
        raise BootstrapError("restore reservation requires a signed V2 opening declaration")
    if (
        manifest["schema_version"] == SCHEMA_VERSION_V1
        and (operation in ("apply", "reset") or publish_platform_proof)
    ):
        raise BootstrapError(
            "a V1 opening declaration is readable but cannot authorize a new opening"
        )
    if (
        manifest["schema_version"] == SCHEMA_VERSION
        and not opening_claim
        and operation == "apply"
    ):
        raise BootstrapError(
            "a V2 opening authorization requires its persisted opening task claim"
        )
    declaration = opening_declaration or duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    duty = resolve_duty(declaration, duty_name)
    if manifest["tenant_key"] != str(duty.get("tenant_key") or ""):
        raise BootstrapError("manifest tenant key disagrees with duty")
    if operation == "reserve-restore":
        if not reconcile_instance_evidence or not previous_instance_generation or publish_platform_proof:
            raise BootstrapError("reserve restore with a reviewed reference and the prior instance generation")
        binding = opening_control(
            ssh_host, declaration, duty, "instance_begin", operation="restore",
            evidence_ref=reconcile_instance_evidence, previous_generation=previous_instance_generation,
        )
        return {"status": "PASS", "operation": operation, "duty": duty_name, "instance_binding": binding}
    restore = None
    if reconcile_instance_evidence:
        signed_restore = manifest.get("restore")
        if not signed_restore or signed_restore["evidence_ref"] != reconcile_instance_evidence:
            raise BootstrapError("restore readback requires an independently signed instance transition")
        restore = opening_control(
            ssh_host, declaration, duty, "restore_read", evidence_ref=reconcile_instance_evidence,
        )
        current = restore["binding"]
        authorization = first_authorization_policy().validate_declaration(manifest["first_authorization"])
        if (
            authorization["instance_generation"] != current["generation"]
            or signed_restore["previous_instance_generation"] != current["previous_generation"]
            or (current.get("database_uuid") and authorization["database_uuid"] != current["database_uuid"])
        ):
            raise BootstrapError("signed restore does not match the reserved instance")
    elif manifest.get("restore"):
        raise BootstrapError("restore authorization requires reviewed instance readback")
    reset_report = None
    remote_operation = operation
    if operation == "reset":
        if entry_path is None or evidence_path is None:
            raise BootstrapError("customer reset requires entry and evidence paths")
        reset_report = database_reset(
            ssh_host=ssh_host,
            declaration_path=declaration_path,
            entry_path=entry_path,
            manifest_path=manifest_path,
            signature_path=signature_path,
            public_key_path=public_key_path,
            manifest_sha256=hashlib.sha256(canonical_manifest(manifest)).hexdigest(),
            duty_name=duty_name,
            expected_sha=expected_sha,
            evidence=evidence_path,
            skip_recovery_point=skip_recovery_point,
            reset_reason=reset_reason,
        )
        remote_operation = "apply"
    env_path, env_values = read_duty_env(ssh_host, declaration, duty)
    if env_values.get("DB_NAME") != str(duty.get("database")):
        raise BootstrapError("duty environment database disagrees with declaration")
    capability = secrets.token_hex(32)
    contract = runtime_contract(manifest, env_values, capability)
    contract["database"] = str(duty["database"])
    contract["require_enterprise_initialization"] = publish_platform_proof
    contract["managed_opening"] = opening_claim is not None or operation == "reset"
    if restore:
        contract["opening_restore"] = {
            **restore, "verified_role_state": manifest["restore"]["role_state"],
        }
    contract["canonical_manifest_sha256"] = hashlib.sha256(
        canonical_manifest(manifest)
    ).hexdigest()
    if manifest["schema_version"] == SCHEMA_VERSION:
        contract["executor_identity_key"] = duty_runtime.operator_identity_key(duty)
        contract["opening_task_id"] = int((opening_claim or {}).get("job_id") or 0)
        contract["authorization_task_id"] = 0
        if contract["executor_identity_key"] != manifest["first_authorization"]["executor_identity_key"]:
            raise BootstrapError("signed first-authorization executor disagrees with duty")
    if (publish_platform_proof or remote_operation == "apply" or manifest["schema_version"] == SCHEMA_VERSION) and not reconcile_instance_evidence:
        binding = opening_control(ssh_host, declaration, duty, "instance_read")
        generation = binding.get("generation")
        database_uuid = binding.get("database_uuid")
        if not generation or not database_uuid:
            raise BootstrapError("bind the current customer database instance before business opening")
        if opening_claim and (
            opening_claim.get("instance_generation") != generation
            or opening_claim.get("database_uuid") != database_uuid
        ):
            raise BootstrapError("the opening claim belongs to a different database instance")
        if reset_report and any(
            reset_report["instance_binding"][key] != binding[key] for key in ("generation", "database_uuid")
        ):
            raise BootstrapError("the reset receipt belongs to a different database instance")
        contract.update(instance_generation=generation, database_uuid=database_uuid)
        if opening_claim:
            scope = opening_control(ssh_host, declaration, duty, "claim_scope", claim=opening_claim)
            if scope.get("job_id") != contract["opening_task_id"] or not scope.get("receipt_source_task_id"):
                raise BootstrapError("the platform did not confirm the original opening task")
            contract["authorization_task_id"] = scope["receipt_source_task_id"]
        if manifest["schema_version"] == SCHEMA_VERSION and remote_operation == "apply" and not reset_report:
            signed_scope = manifest["first_authorization"]
            if (signed_scope["instance_generation"], signed_scope["database_uuid"]) != (generation, database_uuid):
                raise BootstrapError("the signed opening belongs to a different database instance")
    if existing_admin_password:
        contract["existing_admin_password"] = existing_admin_password
    payload = None
    if reset_report:
        signed_scope = manifest["first_authorization"]
        if (signed_scope["instance_generation"], signed_scope["database_uuid"]) != (
            contract["instance_generation"], contract["database_uuid"],
        ):
            reset_report.update(business_opening_state="pending_authorization", business_opening_written=False)
            return {
                "schema_version": "daily_runtime_tenant_customer_bootstrap.v1",
                "status": "PENDING_AUTHORIZATION",
                "operation": operation,
                "duty": duty_name,
                "database": duty["database"],
                "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "signature_sha256": hashlib.sha256(signature_path.read_bytes()).hexdigest(),
                "reset": reset_report,
            }
        probe = remote_script("readback", contract)
        opened = _run_tenant_opening(ssh_host, duty, contract, probe, timeout=600)
        pending = opened == {"status": "pending", "operation": "readback",
                             "database": contract["database"], "tenant_key": contract["tenant_key"]}
        if not pending:
            validate_receipt(opened, contract, "readback", duty)
        namespace_evidence = evidence_path.with_name(evidence_path.name + ".namespace.json")
        _run_make(
            "daily.runtime.namespace.projection",
            variables={
                "DAILY_RUNTIME_SSH_HOST": ssh_host,
                "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION": str(declaration_path),
                "DAILY_RUNTIME_TENANT_NAMESPACE_DUTY": duty_name,
                "DAILY_RUNTIME_NAMESPACE_ENVIRONMENT_ID": str(duty.get("environment_id") or ""),
                "DAILY_RUNTIME_TENANT_NAMESPACE_OPERATION": "apply" if pending else "readback",
                "DAILY_RUNTIME_TENANT_NAMESPACE_EVIDENCE": str(namespace_evidence),
            },
            environment={"SC_CONFIRM_DAILY_RUNTIME_TENANT_NAMESPACE": "PROJECT_ACTIVE_TENANT_NAMESPACE"} if pending else {},
        )
        try:
            namespace = json.loads(namespace_evidence.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BootstrapError("customer namespace projection receipt is unreadable") from exc
        if namespace.get("status") != "PASS":
            raise BootstrapError("customer namespace projection did not pass")
        reset_report.update(namespace_report=str(namespace_evidence), namespace_receipt=namespace,
                            business_opening_state="pending" if pending else "complete")
        if not pending:
            remote_operation = "readback"
            payload = opened
    script = remote_script(remote_operation, contract)
    if payload is None:
        payload = _run_tenant_opening(ssh_host, duty, contract, script, timeout=600 if (opening_claim or restore) else None)
    if opening_claim and remote_operation == "readback" and payload == {
        "status": "pending", "operation": "readback",
        "database": contract["database"], "tenant_key": contract["tenant_key"],
    }:
        return {"status": "PENDING"}
    if (
        manifest["schema_version"] == SCHEMA_VERSION
        and isinstance(payload, dict)
        and payload.get("status") == "pending_approval"
    ):
        authorization = payload.get("first_authorization")
        if (
            payload.get("ok") is not True
            or payload.get("tenant_key") != contract["tenant_key"]
            or payload.get("instance_generation") != contract.get("instance_generation")
            or payload.get("database_uuid") != contract.get("database_uuid")
            or not isinstance(authorization, dict)
            or authorization.get("role_code") != FIRST_AUTHORIZATION_ROLE_CODE
            or authorization.get("state") != "pending_approval"
            or authorization.get("effective") is not False
        ):
            raise BootstrapError("pending first-authorization receipt is invalid")
        return {
            "status": "PENDING_APPROVAL",
            "tenant_key": contract["tenant_key"],
            "first_authorization": authorization,
        }
    if contract["managed_opening"] and remote_operation == "apply" and isinstance(payload, dict) and payload.get("operation") == "readback":
        remote_operation = "readback"  # Registration appeared after the initial probe.
    validate_receipt(payload, contract, remote_operation, duty)
    if reset_report:
        reset_report["business_opening_state"] = "complete"
        reset_report["business_opening_written"] = remote_operation == "apply"
    if restore:
        binding = restore["binding"]
        if not binding.get("database_uuid"):
            project_opening_instance(
                ssh_host, duty, binding["generation"], payload["database_uuid"], payload["instance_generation"],
            )
            binding = opening_control(
                ssh_host, declaration, duty, "instance_bind", instance_generation=binding["generation"],
                database_uuid=payload["database_uuid"],
            )
        contract.update(instance_generation=binding["generation"], database_uuid=binding["database_uuid"])
        script = remote_script("readback", contract)
        payload = _run_tenant_opening(ssh_host, duty, contract, script, timeout=600)
        validate_receipt(payload, contract, "readback", duty)
    proof = None
    status = "PASS"
    if publish_platform_proof:
        try:
            proof = publish_opening_proof(
                ssh_host, declaration, duty, payload, claim=opening_claim,
                restore_evidence_ref=reconcile_instance_evidence,
            ) if restore else publish_opening_proof(ssh_host, declaration, duty, payload, claim=opening_claim)
        except (BootstrapError, OSError, ValueError, subprocess.TimeoutExpired) as error:
            # Tenant changes already committed. Persist the receipt so a retry
            # can complete the platform step without replaying the opening.
            status = "FAIL"
            proof = {"verified": False, "error": str(error)}
    return {
        "schema_version": "daily_runtime_tenant_customer_bootstrap.v1",
        "status": status,
        "ssh_host": ssh_host,
        "operation": operation,
        "duty": duty_name,
        "database": duty["database"],
        "environment_path": str(env_path),
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "signature_sha256": hashlib.sha256(signature_path.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "reset": reset_report,
        "platform_opening": proof,
        "receipt": payload,
    }


def project_opening_instance(host, duty, generation, database_uuid, expected_generation):
    program = (
        "from odoo.addons.smart_core.security.data_space_provisioning import project_opening_instance\n"
        "if env.cr.dbname != %r: raise RuntimeError('TCB_DATABASE_TARGET_MISMATCH')\n"
        "project_opening_instance(env, tenant_key=%r, generation=%r, database_uuid=%r, expected_generation=%r)\n"
        "env.cr.commit()\n"
    ) % (str(duty["database"]), str(duty["tenant_key"]), generation, database_uuid, expected_generation)
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, remote_command(duty, {"maintenance_capability": ""})],
        input=program, text=True, capture_output=True, check=False, timeout=90,
    )
    if result.returncode:
        raise BootstrapError("the verified customer database did not accept its instance binding")


def opening_control(host: str, declaration: dict, duty: dict, command_name: str, **values):
    """Execute one opening job operation on the declared control database."""
    platform = [row for row in declaration.get("duties", []) if row.get("duty") == "platform_control"]
    if len(platform) != 1:
        raise BootstrapError("platform control duty is not uniquely declared")
    control = platform[0]
    project = str(control["cluster"]["compose_project"])
    database = str(control["database"])
    if not COMPOSE_PROJECT.fullmatch(project) or not MODEL.fullmatch(database):
        raise BootstrapError("platform control duty has an invalid binding")
    method = {
        "claim": "_claim_business_opening",
        "claim_scope": "_inspect_business_opening_claim",
        "failure": "_fail_business_opening",
        "receipt": "_record_business_opening",
        "instance_read": "_read_database_instance",
        "restore_read": "_read_opening_restore",
        "legacy_reconciliation": "_read_legacy_reconciliation",
        "supplement_approval": "_role_supplement_approval",
        "supplement_consume": "_consume_role_supplement_approval",
        "tenant_owner_approval": "_project_tenant_owner_approval",
        "tenant_owner_consume": "_consume_tenant_owner_approval",
        "instance_begin": "_begin_database_instance",
        "instance_bind": "_bind_database_instance",
    }[command_name]
    identity = {
        "database": str(duty["database"]),
        "tenant_key": str(duty["tenant_key"]),
        "duty_key": str(duty["duty"]),
        **values,
    }
    marker = "PLATFORM_BUSINESS_OPENING="
    program = (
        "import json\n"
        "if env.cr.dbname != %r: raise RuntimeError('TCB_PLATFORM_DATABASE_MISMATCH')\n"
        "result = env['sc.platform.namespace'].%s(**json.loads(%r))\n"
        "env.cr.commit()\n"
        "print(%r + json.dumps(result))\n"
    ) % (database, method, json.dumps(identity, sort_keys=True), marker)
    if command_name == "supplement_approval":
        program = (
            "import json\n"
            "if env.cr.dbname != %r: raise RuntimeError('TCB_PLATFORM_DATABASE_MISMATCH')\n"
            "env.cr.rollback()\nenv.cr.execute('SET TRANSACTION READ ONLY')\n"
            "result = env['sc.platform.maintenance.access']._role_supplement_approval(db_name=%r, subject_checksum=%r)\n"
            "print(%r + json.dumps(result))\n"
        ) % (database, duty["database"], values["subject_checksum"], marker)
    if command_name == "supplement_consume":
        program = (
            "import json\n"
            "if env.cr.dbname != %r: raise RuntimeError('TCB_PLATFORM_DATABASE_MISMATCH')\n"
            "result = env['sc.platform.maintenance.access']._consume_role_supplement_approval(**json.loads(%r))\n"
            "env.cr.commit()\n"
            "print(%r + json.dumps(result))\n"
        ) % (database, json.dumps({"db_name": duty["database"], "tenant_key": duty["tenant_key"], **values}), marker)
    if command_name in ("tenant_owner_approval", "tenant_owner_consume"):
        owner_scope = values["owner_scope"]
        if owner_scope["tenant_key"] != duty["tenant_key"] or owner_scope["database"] != duty["database"]:
            raise BootstrapError("tenant owner control operation names another tenant")
        read_only = command_name == "tenant_owner_approval"
        arguments = {"declaration": owner_scope}
        if not read_only:
            arguments["readiness"] = values["readiness"]
        program = (
            "import json\n"
            "if env.cr.dbname != %r: raise RuntimeError('TCB_PLATFORM_DATABASE_MISMATCH')\n"
            "%s"
            "result = env['sc.platform.maintenance.access'].%s(**json.loads(%r))\n"
            "%s"
            "print(%r + json.dumps(result))\n"
        ) % (
            database, "env.cr.rollback()\nenv.cr.execute('SET TRANSACTION READ ONLY')\n" if read_only else "",
            method, json.dumps(arguments), "" if read_only else "env.cr.commit()\n", marker,
        )
    command = shlex.join([
        "docker", "exec", "-i", project + "-odoo-1", duty_runtime.APPLICATION_ENTRY,
        "shell", "-c", duty_runtime.ODOO_CONF, "-d", database, "--no-http", "--log-level=error",
    ])
    result = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, command],
        input=program, text=True, capture_output=True, check=False, timeout=90,
    )
    marked = [line[len(marker):] for line in result.stdout.splitlines() if line.startswith(marker)]
    if result.returncode or len(marked) != 1:
        raise BootstrapError("platform opening %s could not be confirmed" % command_name)
    try:
        return json.loads(marked[0])
    except ValueError as error:
        raise BootstrapError("platform opening returned invalid data") from error


def publish_opening_proof(host, declaration, duty, receipt, *, claim=None, restore_evidence_ref="") -> dict:
    """Publish verified role facts with their original task and instance evidence."""
    authorization = receipt.get("first_authorization") or {}
    revoked = bool(restore_evidence_ref and authorization.get("state") == "revoked")
    ids = ("change_id", "assignment_id", "role_id", "role_version_id", "task_id")
    if (
        receipt.get("enterprise_initialization_allowed") is not (not revoked)
        or authorization.get("state") != ("revoked" if revoked else "completed")
        or authorization.get("effective") is not (not revoked)
        or authorization.get("role_code") != FIRST_AUTHORIZATION_ROLE_CODE
        or any(type(authorization.get(key)) is not int or authorization[key] <= 0 for key in ids)
        or not authorization.get("origin_generation")
    ):
        raise BootstrapError("the signed opening did not verify the first role and enterprise initialization")
    if not receipt.get("instance_generation") or not receipt.get("database_uuid"):
        raise BootstrapError("opening receipt does not identify the customer database instance")
    proof = {
        "instance_generation": receipt["instance_generation"],
        "database_uuid": receipt["database_uuid"],
        "company_id": receipt["company"]["id"],
        "registration_id": receipt["registration"]["id"],
        "admin_id": receipt["admin"]["id"],
        **{"first_authorization_" + key: authorization[key] for key in ids},
        "first_authorization_instance_generation": authorization["origin_generation"],
        "first_authorization_state": authorization["state"],
        "enterprise_initialization_allowed": not revoked,
    }
    if restore_evidence_ref:
        proof.update(
            restore_evidence_ref=restore_evidence_ref,
            effective_role_version_id=authorization.get("effective_role_version_id") or 0,
        )
    namespace = opening_control(host, declaration, duty, "receipt", proof=proof, claim=claim)
    if not isinstance(namespace, str) or not re.fullmatch(r"ns_[0-9a-f]{12}", namespace):
        raise BootstrapError("platform opening returned an invalid namespace")
    result = {"namespace_id": namespace, "verified": True}
    if restore_evidence_ref:
        result["first_authorization_state"] = authorization["state"]
    return result


def dispatch_opening_jobs(*, ssh_host, declaration_path, duty_names, carrier_root, expected_sha):
    """Process one pass of queued jobs for the explicitly configured customer duties."""
    if not duty_names or not FULL_SHA.fullmatch(expected_sha or "") or not carrier_root.is_absolute():
        raise BootstrapError("opening dispatch requires explicit duties, a full deployed SHA and an absolute carrier root")
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    duties = select_customer_dev_duties(declaration, duty_names)
    controls = [duty for duty in declaration["duties"] if duty.get("duty") == "platform_control"]
    if len(controls) != 1:
        raise BootstrapError("platform control duty is not uniquely declared")
    targets = [*controls, *duties]
    for root in sorted({duty["stack"]["product_root"] for duty in targets}):
        revision = _ssh(ssh_host, "git -C %s rev-parse HEAD" % shlex.quote(root))
        if revision.returncode or revision.stdout.strip() != expected_sha:
            raise BootstrapError("opening dispatch deployed revision mismatch")
    running_version = None
    for duty in targets:
        project = str(duty["cluster"]["compose_project"])
        if not COMPOSE_PROJECT.fullmatch(project):
            raise BootstrapError("opening dispatch container identity is invalid")
        readback = _ssh(ssh_host, shlex.join([
            "docker", "exec", project + "-odoo-1", "printenv",
            "DB_NAME", "SC_SOURCE_REVISION", "SC_PRODUCT_VERSION",
        ]))
        identity = readback.stdout.splitlines()
        if (
            readback.returncode or len(identity) != 3
            or identity[:2] != [duty["database"], expected_sha]
            or not identity[2].strip() or (running_version and running_version != identity[2])
        ):
            raise BootstrapError("opening dispatch runtime version mismatch: %s" % duty["duty"])
        running_version = identity[2]
    results = []
    errors = (BootstrapError, duty_identity.DutyIdentityError, OSError, ValueError, subprocess.TimeoutExpired)
    for duty in duties:
        result = {"duty": duty["duty"], "tenant_key": duty["tenant_key"]}
        results.append(result)
        try:
            claim = opening_control(ssh_host, declaration, duty, "claim")
            if not isinstance(claim, dict) or claim.get("state") not in ("idle", "busy", "done", "claimed"):
                raise BootstrapError("platform returned an invalid opening claim")
        except errors:
            result.update(state="unconfirmed", stage="claim")
            continue
        result["state"] = claim["state"]
        if claim["state"] != "claimed":
            continue
        stage = "carrier"
        try:
            carrier = preflight_carrier(carrier_root, duty)
            stage = "tenant"
            opening = dict(
                ssh_host=ssh_host, declaration_path=declaration_path, duty_name=duty["duty"],
                manifest_path=carrier["manifest"], signature_path=carrier["signature"],
                public_key_path=carrier["public_key"], publish_platform_proof=True,
                opening_claim=claim, opening_declaration=declaration,
            )
            opened = execute(operation="readback", **opening)
            if opened["status"] == "PENDING":
                if claim.get("resume_receipt") is True:
                    result["error"] = "tenant registration missing during receipt recovery"
                    raise BootstrapError(result["error"])
                stage = "tenant_unknown"
                opened = execute(operation="apply", **opening)
            if opened["status"] == "PENDING_APPROVAL":
                result.update(
                    state="waiting_approval",
                    first_authorization=opened["first_authorization"],
                )
                continue
            if opened["status"] != "PASS":
                stage = "receipt"
                raise BootstrapError("opening proof could not be confirmed")
            result.update(state="done", namespace_id=opened["platform_opening"]["namespace_id"])
        except errors:
            try:
                settled = opening_control(ssh_host, declaration, duty, "failure", claim=claim, stage=stage)
                state = settled.get("state") if isinstance(settled, dict) else None
                result.update(state=state if state in ("failed", "unchanged") else "unconfirmed", stage=stage)
            except errors:
                result.update(state="unconfirmed", stage=stage)
    return {
        "schema_version": "daily_runtime_customer_opening_dispatch.v1",
        "status": "PASS" if all(
            row["state"] in ("done", "idle", "busy", "waiting_approval")
            for row in results
        ) else "FAIL",
        "source_revision": expected_sha,
        "jobs": results,
    }


def execute_all(
    *,
    ssh_host: str,
    declaration_path: Path,
    duty_names: list[str] | None,
    carrier_root: Path,
    operation: str,
    expected_sha: str = "",
    skip_recovery_point: bool = False,
    reset_reason: str = "",
    evidence_path: Path,
) -> dict:
    """Run one operation for every selected customer dev duty.

    Every carrier is loaded and signature-verified before the first remote
    operation. Tenants then run sequentially with separate evidence so one
    tenant's failure cannot be hidden by another tenant's success.
    """
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    duties = select_customer_dev_duties(declaration, duty_names)
    completed = []
    report = {
        "schema_version": "daily_runtime_tenant_customer_bootstrap.batch.v1",
        "status": "IN_PROGRESS",
        "ssh_host": ssh_host,
        "operation": operation,
        "selection": "all" if duty_names is None else "explicit",
        "carrier_root": str(carrier_root),
        "declared_duties": [str(duty["duty"]) for duty in duties],
        "completed": completed,
        "completed_count": 0,
        "failed": None,
    }
    prepared = []
    try:
        for duty in duties:
            carrier = preflight_carrier(
                carrier_root,
                duty,
                require_runtime_entry=operation == "reset",
            )
            prepared.append((duty, carrier))
    except (BootstrapError, duty_identity.DutyIdentityError, OSError, ValueError) as exc:
        report["status"] = "FAIL"
        report["failed"] = {
            "duty": duties[len(prepared)]["duty"],
            "database": duties[len(prepared)]["database"],
            "tenant_key": duties[len(prepared)]["tenant_key"],
            "phase": "preflight",
            "error": str(exc),
        }
        raise BatchBootstrapError("customer batch preflight failed: %s" % exc, report) from exc

    if operation == "reset":
        if not FULL_SHA.fullmatch(expected_sha or ""):
            raise BootstrapError("customer reset requires a full expected SHA")
        if skip_recovery_point and not reset_reason.strip():
            raise BootstrapError("no-backup customer reset requires an explicit reason")

    tenant_evidence_root = evidence_path.with_name(evidence_path.stem + ".duties")
    for duty, carrier in prepared:
        tenant_key = str(duty["tenant_key"])
        tenant_evidence = tenant_evidence_root / ("%s.json" % tenant_key)
        try:
            result = execute(
                ssh_host=ssh_host,
                declaration_path=declaration_path,
                duty_name=str(duty["duty"]),
                manifest_path=carrier["manifest"],
                signature_path=carrier["signature"],
                public_key_path=carrier["public_key"],
                operation=operation,
                entry_path=carrier["runtime_entry"],
                expected_sha=expected_sha,
                skip_recovery_point=skip_recovery_point,
                reset_reason=reset_reason,
                evidence_path=tenant_evidence,
            )
            write_report(tenant_evidence, result)
        except (BootstrapError, duty_identity.DutyIdentityError, OSError, ValueError) as exc:
            report["status"] = "FAIL"
            report["failed"] = {
                "duty": duty["duty"],
                "database": duty["database"],
                "tenant_key": tenant_key,
                "phase": "execute",
                "error": str(exc),
            }
            raise BatchBootstrapError(
                "customer batch stopped at %s: %s" % (duty["duty"], exc),
                report,
            ) from exc
        completed.append({
            "duty": duty["duty"],
            "database": duty["database"],
            "environment_id": duty["environment_id"],
            "tenant_key": tenant_key,
            "status": result["status"],
            "evidence": str(tenant_evidence),
            "manifest_sha256": result["manifest_sha256"],
            "signature_sha256": result["signature_sha256"],
        })
        report["completed_count"] = len(completed)
    report["status"] = "PASS" if all(row["status"] == "PASS" for row in completed) else "PENDING_AUTHORIZATION"
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument(
        "--duty",
        action="append",
        default=[],
        help="repeatable customer duty; one duty defaults to the explicit carrier mode",
    )
    parser.add_argument(
        "--all-customer-dev",
        action="store_true",
        help="select every declared customer development duty",
    )
    parser.add_argument("--carrier-root", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--signature", type=Path)
    parser.add_argument("--public-key", type=Path)
    parser.add_argument("--operation", choices=("readback", "apply", "reset", "dispatch", "reserve-restore", *LEGACY_OPERATIONS, *SUPPLEMENT_OPERATIONS, *TENANT_OWNER_OPERATIONS), required=True)
    parser.add_argument("--entry", type=Path)
    parser.add_argument("--publish-platform-proof", action="store_true")
    parser.add_argument("--reconcile-instance-evidence", default="",
                        help="approved reference for an instance transition or legacy reconciliation")
    parser.add_argument("--previous-instance-generation", default="")
    parser.add_argument("--existing-admin-password-stdin", action="store_true",
                        help="verify a rotated password when recording proof for an already registered tenant")
    parser.add_argument("--expected-sha", default="")
    parser.add_argument("--skip-recovery-point", action="store_true")
    parser.add_argument("--reset-reason", default="")
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        if not SSH_HOST.fullmatch(options.ssh_host):
            raise BootstrapError("ssh host is invalid")
        if options.operation == "dispatch":
            if not options.carrier_root or options.all_customer_dev or any((
                options.manifest, options.signature, options.public_key, options.entry,
                options.publish_platform_proof, options.existing_admin_password_stdin,
                options.skip_recovery_point, options.reset_reason, options.reconcile_instance_evidence,
                options.previous_instance_generation,
            )):
                raise BootstrapError("opening dispatch requires only explicit duties and a signed carrier root")
            if os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
                raise BootstrapError("%s must equal %s" % (CONFIRM_ENV, CONFIRM_VALUE))
            report = dispatch_opening_jobs(
                ssh_host=options.ssh_host, declaration_path=options.declaration,
                duty_names=options.duty, carrier_root=options.carrier_root, expected_sha=options.expected_sha,
            )
            write_report(options.evidence, report)
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            return 0 if report["status"] == "PASS" else 1
        batch_mode = options.all_customer_dev or options.carrier_root is not None
        if options.all_customer_dev and options.duty:
            raise BootstrapError("--all-customer-dev cannot be combined with --duty")
        if batch_mode:
            if options.carrier_root is None:
                raise BootstrapError("customer batch mode requires --carrier-root")
            if any((options.manifest, options.signature, options.public_key)):
                raise BootstrapError(
                    "customer batch mode uses carrier directories, not explicit carrier files"
                )
            if options.entry is not None:
                raise BootstrapError(
                    "customer batch reset uses each tenant's runtime-entry.generated.json"
                )
        else:
            if len(options.duty) != 1:
                raise BootstrapError(
                    "single-tenant mode requires exactly one --duty; use "
                    "--all-customer-dev for all tenants"
                )
            if not all((options.manifest, options.signature, options.public_key)):
                raise BootstrapError(
                    "single-tenant mode requires manifest, signature and public key"
                )
        if options.operation in (*LEGACY_OPERATIONS, *SUPPLEMENT_OPERATIONS, *TENANT_OWNER_OPERATIONS) and batch_mode:
            raise BootstrapError("legacy reconciliation and role supplement require one explicit tenant")
        if options.operation == "reserve-restore":
            if batch_mode or not options.reconcile_instance_evidence or not options.previous_instance_generation:
                raise BootstrapError("reserve one restore with an evidence reference and the prior generation")
        elif options.previous_instance_generation:
            raise BootstrapError("--previous-instance-generation is only accepted when reserving a restore")
        if options.reconcile_instance_evidence and options.operation != "reserve-restore" and (
            batch_mode or options.operation != "readback" or not options.publish_platform_proof
            or os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE
        ):
            raise BootstrapError("instance reconciliation requires one authorized readback with proof publication")
        if options.publish_platform_proof and (
            batch_mode or (options.operation != "apply" and not options.reconcile_instance_evidence)
        ):
            raise BootstrapError("platform proof requires an explicit apply or reviewed instance reconciliation")
        if options.existing_admin_password_stdin and not options.publish_platform_proof:
            raise BootstrapError("an existing admin password is only accepted for a platform opening proof")
        existing_admin_password = ""
        if options.existing_admin_password_stdin:
            existing_admin_password = sys.stdin.readline().rstrip("\r\n")
            if not existing_admin_password or len(existing_admin_password) > 1024:
                raise BootstrapError("the existing admin password is invalid")
        if options.operation in ("apply", "reset", "reserve-restore") and os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
            raise BootstrapError("%s must equal %s" % (CONFIRM_ENV, CONFIRM_VALUE))
        if options.operation == "reset":
            if os.environ.get(RESET_CONFIRM_ENV) != RESET_CONFIRM_VALUE:
                raise BootstrapError("%s must equal %s" % (RESET_CONFIRM_ENV, RESET_CONFIRM_VALUE))
            if options.skip_recovery_point and os.environ.get(RESET_SKIP_RECOVERY_CONFIRM_ENV) != RESET_SKIP_RECOVERY_CONFIRM_VALUE:
                raise BootstrapError(
                    "%s must equal %s" % (
                        RESET_SKIP_RECOVERY_CONFIRM_ENV,
                        RESET_SKIP_RECOVERY_CONFIRM_VALUE,
                    )
                )
            if not batch_mode and not options.entry:
                raise BootstrapError("--entry is required for customer reset")
            if options.skip_recovery_point and not options.reset_reason.strip():
                raise BootstrapError("--reset-reason is required when recovery is skipped")
        if batch_mode:
            report = execute_all(
                ssh_host=options.ssh_host,
                declaration_path=options.declaration,
                duty_names=None if options.all_customer_dev else options.duty,
                carrier_root=options.carrier_root,
                operation=options.operation,
                expected_sha=options.expected_sha,
                skip_recovery_point=options.skip_recovery_point,
                reset_reason=options.reset_reason,
                evidence_path=options.evidence,
            )
        else:
            report = execute(
                ssh_host=options.ssh_host,
                declaration_path=options.declaration,
                duty_name=options.duty[0],
                manifest_path=options.manifest,
                signature_path=options.signature,
                public_key_path=options.public_key,
                operation=options.operation,
                entry_path=options.entry,
                expected_sha=options.expected_sha,
                skip_recovery_point=options.skip_recovery_point,
                reset_reason=options.reset_reason,
                evidence_path=options.evidence,
                publish_platform_proof=options.publish_platform_proof,
                existing_admin_password=existing_admin_password,
                reconcile_instance_evidence=options.reconcile_instance_evidence,
                previous_instance_generation=options.previous_instance_generation,
            )
        write_report(options.evidence, report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except BatchBootstrapError as exc:
        write_report(options.evidence, exc.report)
        print("[daily.runtime.tenant.customer_bootstrap] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    except (BootstrapError, duty_identity.DutyIdentityError, OSError, ValueError) as exc:
        print("[daily.runtime.tenant.customer_bootstrap] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
