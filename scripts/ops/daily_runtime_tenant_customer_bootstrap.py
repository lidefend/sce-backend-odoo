#!/usr/bin/env python3
"""Bootstrap the first business company and administrator in a customer dev tenant."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ops import daily_runtime_duty_identity as duty_identity
from scripts.ops import daily_runtime_duty_payload as duty_runtime


MARKER = "DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP="
CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_BOOTSTRAP"
CONFIRM_VALUE = "CREATE_FIRST_BUSINESS_ADMIN_IN_CUSTOMER_DEV_TENANT"
RESET_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET"
RESET_CONFIRM_VALUE = "RESET_CUSTOMER_TENANT_TO_SIGNED_BOOTSTRAP"
RESET_SKIP_RECOVERY_CONFIRM_ENV = "CONFIRM_DAILY_RUNTIME_TENANT_CUSTOMER_RESET_WITHOUT_RECOVERY"
RESET_SKIP_RECOVERY_CONFIRM_VALUE = "RESET_SYNTHETIC_CUSTOMER_TENANT_WITHOUT_RECOVERY_POINT"
SCHEMA_VERSION = "tenant_customer_bootstrap.v1"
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


class BootstrapError(RuntimeError):
    pass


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
    expected = {
        "schema_version",
        "tenant_key",
        "source_module",
        "source_external_key",
        "company",
        "admin",
        "password_sha256",
        "protected_models",
    }
    if set(payload) != expected:
        raise BootstrapError("bootstrap manifest has an invalid field set")
    if payload.get("schema_version") != SCHEMA_VERSION:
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
    if not isinstance(admin, dict) or set(admin) != {
        "login",
        "name",
        "email",
        "group_xmlids",
        "forbidden_group_xmlids",
    }:
        raise BootstrapError("admin declaration is invalid")
    if not LOGIN.fullmatch(_text(admin.get("login"), "admin.login")):
        raise BootstrapError("admin.login is invalid")
    _text(admin.get("name"), "admin.name")
    if not EMAIL.fullmatch(_text(admin.get("email"), "admin.email")):
        raise BootstrapError("admin.email is invalid")
    for key in ("group_xmlids", "forbidden_group_xmlids"):
        values = admin.get(key)
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(value, str) or not XMLID.fullmatch(value) for value in values)
            or len(values) != len(set(values))
        ):
            raise BootstrapError("%s is invalid" % key)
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


def runtime_contract(manifest: dict, env_values: dict, capability: str) -> dict:
    if not SHA256.fullmatch(capability or ""):
        raise BootstrapError("maintenance capability must be 64 lowercase hex")
    password = env_values.get("ADMIN_PASSWD", "")
    if not password:
        raise BootstrapError("duty environment has no ADMIN_PASSWD")
    if hashlib.sha256(password.encode("utf-8")).hexdigest() != manifest["password_sha256"]:
        raise BootstrapError("ADMIN_PASSWD does not match signed password_sha256")
    bootstrap_login = env_values.get("SC_BOOTSTRAP_LOGIN", "admin")
    if manifest["admin"]["login"] != bootstrap_login:
        raise BootstrapError("admin.login disagrees with SC_BOOTSTRAP_LOGIN")
    return {
        "tenant_key": manifest["tenant_key"],
        "source_module": manifest["source_module"],
        "source_external_key": manifest["source_external_key"],
        "company_name": manifest["company"]["name"],
        "admin_login": manifest["admin"]["login"],
        "admin_name": manifest["admin"]["name"],
        "admin_email": manifest["admin"]["email"],
        "admin_password": password,
        "group_xmlids": list(manifest["admin"]["group_xmlids"]),
        "forbidden_group_xmlids": list(manifest["admin"]["forbidden_group_xmlids"]),
        "protected_models": list(manifest["protected_models"]),
        "maintenance_capability": capability,
    }


def remote_script(operation: str, contract: dict) -> str:
    return r'''
import json
from odoo.exceptions import AccessDenied
from odoo.addons.smart_core.security import data_space_provisioning as provisioning
from odoo.addons.smart_construction_core.services.product_default_roles import (
    load_product_default_roles,
)

contract = json.loads(__CONTRACT__)
operation = __OPERATION__
password = contract["admin_password"]
database = env.cr.dbname
expected_database = contract["database"]
if database != expected_database:
    raise RuntimeError("TCB_DATABASE_TARGET_MISMATCH")
if provisioning.environment_role(env) != "customer_production":
    raise RuntimeError("TCB_CUSTOMER_PRODUCTION_ROLE_REQUIRED")
params = env["ir.config_parameter"].sudo()
bound_tenant_key = str(params.get_param("sc.tenant.bound_tenant_key", "") or "").strip()
if bound_tenant_key != contract["tenant_key"]:
    if operation != "apply":
        raise RuntimeError("TCB_TENANT_KEY_MISMATCH")
    if bound_tenant_key:
        raise RuntimeError("TCB_TENANT_KEY_MISMATCH")
    params.set_param("sc.tenant.bound_tenant_key", contract["tenant_key"])
    bound_tenant_key = str(params.get_param("sc.tenant.bound_tenant_key", "") or "").strip()
    if bound_tenant_key != contract["tenant_key"]:
        raise RuntimeError("TCB_TENANT_KEY_BIND_FAILED")

Company = env["res.company"].sudo().with_context(active_test=False)
Users = env["res.users"].sudo().with_context(active_test=False)
Registration = env["sc.tenant.company.registration"].sudo().with_context(active_test=False)
BusinessRole = env["sc.business.role"].sudo().with_context(active_test=False)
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

desired_groups = groups(contract["group_xmlids"])
forbidden_groups = groups(contract["forbidden_group_xmlids"])
admins = Users.search([("login", "=", contract["admin_login"])])
if len(admins) != 1 or not admins.active:
    raise RuntimeError("TCB_ADMIN_IDENTITY_NOT_UNIQUE")
admin = admins

registrations = Registration.search([
    ("tenant_key", "=", contract["tenant_key"]),
    ("data_purpose", "=", "customer"),
])
if len(registrations) > 1:
    raise RuntimeError("TCB_REGISTRATION_NOT_UNIQUE")

if registrations:
    registration = registrations
    company = registration.company_id
    if company.is_platform_bootstrap_company:
        raise RuntimeError("TCB_REGISTRATION_BINDS_BOOTSTRAP_COMPANY")
    if registration.source_module != contract["source_module"]:
        raise RuntimeError("TCB_REGISTRATION_SOURCE_MODULE_MISMATCH")
    if registration.source_external_key != contract["source_external_key"]:
        raise RuntimeError("TCB_REGISTRATION_EXTERNAL_KEY_MISMATCH")
    if company.name != contract["company_name"]:
        raise RuntimeError("TCB_COMPANY_NAME_MISMATCH")
else:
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
if any(value not in (0, None) for value in before_counts.values()):
    raise RuntimeError("TCB_BUSINESS_DATA_NOT_EMPTY")

role_import = None
if operation == "apply":
    role_import = BusinessRole.import_product_default_roles(company_ids=[company.id])
expected_role_codes = sorted(
    str(row["role_code"]) for row in load_product_default_roles(env)["roles"]
)
role_rows = BusinessRole.search([
    ("company_id", "=", company.id),
    ("source_kind", "=", "product_default"),
])
role_codes = sorted(role_rows.mapped("code"))
if role_codes != expected_role_codes:
    raise RuntimeError("TCB_DEFAULT_ROLE_CATALOG_MISMATCH")

changed = False
if operation == "apply":
    if not registration:
        admin.sudo().write({
            "groups_id": [(4, importer.id)],
            "company_ids": [(4, company.id)],
        })
        admin.invalidate_recordset()
        imported_env = env(
            user=admin,
            context={
                **env.context,
                "sc_tenant_payload_import": True,
                "sc_tenant_payload_maintenance_capability": contract["maintenance_capability"],
            },
        )
        registration = imported_env["sc.tenant.company.registration"].create({
            "tenant_key": contract["tenant_key"],
            "data_purpose": "customer",
            "company_id": company.id,
            "source_module": contract["source_module"],
            "source_external_key": contract["source_external_key"],
            "active": True,
        })
        registration = Registration.browse(registration.id)
        changed = True
    admin.sudo().write({
        "name": contract["admin_name"],
        "email": contract["admin_email"],
        "password": password,
        "company_id": company.id,
        "company_ids": [(6, 0, [company.id])],
        "groups_id": [(6, 0, [group.id for group in desired_groups.values()])],
        "active": True,
    })
    changed = True

admin.invalidate_recordset()
if not registration:
    raise RuntimeError("TCB_REGISTRATION_NOT_PROVISIONED")
registration.invalidate_recordset()
company.invalidate_recordset()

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
try:
    admin.with_user(admin)._check_credentials(password, {"interactive": False})
except AccessDenied:
    raise RuntimeError("TCB_ADMIN_PASSWORD_READBACK_FAILED")
if admin.company_id != company or set(admin.company_ids.ids) != {company.id}:
    raise RuntimeError("TCB_ADMIN_COMPANY_SCOPE_MISMATCH")
if registration.company_id != company or not registration.active:
    raise RuntimeError("TCB_REGISTRATION_READBACK_FAILED")

after_counts = {
    model: env[model].sudo().with_context(active_test=False).search_count([])
    if model in env else None
    for model in contract["protected_models"]
}
if after_counts != before_counts:
    raise RuntimeError("TCB_PROTECTED_COUNTS_CHANGED")
if operation == "apply":
    env.cr.commit()
    env.registry.signal_changes()

print(__MARKER__ + json.dumps({
    "ok": True,
    "status": "passed",
    "operation": operation,
    "database": database,
    "tenant_key": contract["tenant_key"],
    "bound_tenant_key": bound_tenant_key,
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
    if payload.get("bound_tenant_key") != contract["tenant_key"]:
        raise BootstrapError("receipt did not bind the signed tenant key")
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
    if (
        not isinstance(admin, dict)
        or admin.get("login") != contract["admin_login"]
        or admin.get("password_verified") is not True
        or admin.get("company_ids") != [company.get("id")]
        or not set(contract["group_xmlids"]).issubset(set(admin.get("effective_group_xmlids") or []))
        or set(contract["forbidden_group_xmlids"]).intersection(set(admin.get("effective_group_xmlids") or []))
    ):
        raise BootstrapError("administrator readback is invalid")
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
    duty_name: str,
    expected_sha: str,
    evidence: Path,
    skip_recovery_point: bool,
    reset_reason: str,
) -> dict:
    """Run the generic customer reset through the governed Make entries.

    The read-only plan derives the exact declaration/entry digests before any
    destructive command. The reset itself then drops and rebuilds only the
    selected customer dev duty; the caller applies the already-verified signed
    bootstrap after this function returns.
    """
    if not FULL_SHA.fullmatch(expected_sha or ""):
        raise BootstrapError("customer reset requires a full expected SHA")
    if not entry_path.is_file():
        raise BootstrapError("customer reset requires the generated runtime entry")
    if skip_recovery_point and not reset_reason.strip():
        raise BootstrapError("no-backup customer reset requires an explicit reason")

    evidence.parent.mkdir(parents=True, exist_ok=True)
    plan_report = evidence.with_name(evidence.name + ".plan.json")
    reset_report = evidence.with_name(evidence.name + ".reset.json")
    common = {
        "DAILY_RUNTIME_SSH_HOST": ssh_host,
        "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": duty_name,
        "DAILY_RUNTIME_EXPECTED_SHA": expected_sha,
        "DAILY_RUNTIME_ENTRY_DECLARATION": str(entry_path),
    }
    _run_make(
        "daily.runtime.database.duty.plan",
        variables={**common, "DAILY_RUNTIME_DATABASE_DUTY_PLAN_REPORT": str(plan_report)},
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
        "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION": str(declaration_path),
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
    }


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
) -> dict:
    manifest = load_manifest(manifest_path)
    verify_signature(manifest, signature_path, public_key_path)
    declaration = duty_identity.load_declaration(
        declaration_path,
        instances_reader=duty_identity.ssh_instances_reader(ssh_host),
    )
    duty = resolve_duty(declaration, duty_name)
    if manifest["tenant_key"] != str(duty.get("tenant_key") or ""):
        raise BootstrapError("manifest tenant key disagrees with duty")
    reset_report = None
    remote_operation = operation
    if operation == "reset":
        if entry_path is None or evidence_path is None:
            raise BootstrapError("customer reset requires entry and evidence paths")
        reset_report = database_reset(
            ssh_host=ssh_host,
            declaration_path=declaration_path,
            entry_path=entry_path,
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
    script = remote_script(remote_operation, contract)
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
    validate_receipt(payload, contract, remote_operation, duty)
    return {
        "schema_version": "daily_runtime_tenant_customer_bootstrap.v1",
        "status": "PASS",
        "ssh_host": ssh_host,
        "operation": operation,
        "duty": duty_name,
        "database": duty["database"],
        "environment_path": str(env_path),
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "signature_sha256": hashlib.sha256(signature_path.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
        "reset": reset_report,
        "receipt": payload,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", type=Path, required=True)
    parser.add_argument("--duty", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--signature", type=Path, required=True)
    parser.add_argument("--public-key", type=Path, required=True)
    parser.add_argument("--operation", choices=("readback", "apply", "reset"), required=True)
    parser.add_argument("--entry", type=Path)
    parser.add_argument("--expected-sha", default="")
    parser.add_argument("--skip-recovery-point", action="store_true")
    parser.add_argument("--reset-reason", default="")
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args(argv)
    try:
        if not SSH_HOST.fullmatch(options.ssh_host):
            raise BootstrapError("ssh host is invalid")
        if options.operation in ("apply", "reset") and os.environ.get(CONFIRM_ENV) != CONFIRM_VALUE:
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
            if not options.entry:
                raise BootstrapError("--entry is required for customer reset")
            if options.skip_recovery_point and not options.reset_reason.strip():
                raise BootstrapError("--reset-reason is required when recovery is skipped")
        report = execute(
            ssh_host=options.ssh_host,
            declaration_path=options.declaration,
            duty_name=options.duty,
            manifest_path=options.manifest,
            signature_path=options.signature,
            public_key_path=options.public_key,
            operation=options.operation,
            entry_path=options.entry,
            expected_sha=options.expected_sha,
            skip_recovery_point=options.skip_recovery_point,
            reset_reason=options.reset_reason,
            evidence_path=options.evidence,
        )
        options.evidence.parent.mkdir(parents=True, exist_ok=True)
        staged = options.evidence.with_name(options.evidence.name + ".incomplete")
        staged.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        staged.replace(options.evidence)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    except (BootstrapError, duty_identity.DutyIdentityError, OSError, ValueError) as exc:
        print("[daily.runtime.tenant.customer_bootstrap] BLOCKED %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
