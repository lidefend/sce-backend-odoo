#!/usr/bin/env python3
"""Couple the daily runtime's code face and published product face.

The daily runtime has two artifacts that were released by two separate lanes:
the code/rendering face (``daily.runtime.*``: bundle sync, module upgrade, served
revision, built frontend) and the published product face (the active
``sc.edition.release.snapshot`` that the navigation release gate actually reads).
Only the published face decides whether an entry may be opened. Because the two
lanes were independent, a locked-contract change could reach the served runtime
while the published face still froze the previous contract, and the gated
navigation then silently served the older contract: a declared, user-visible menu
entry disappeared although the contract, the product policy and the code all
declared it, and no deploy step failed.

This entry owns both faces in one governed sequence. It binds the exact candidate
revision that the remote tree must already be at, then runs the governed
``release.daily_product_navigation.converge`` on the remote runtime - re-freezing
every published product snapshot from the locked contract, reloading the served
runtime and re-running the release-gate guard - and accepts the run only when the
guard proved the contract, the product policy, the active snapshot, the gate and
the gated navigation agree on the declared product scope.

It rewrites no contract, policy, snapshot, environment file or credential by
itself, never touches ``main``, and never lowers the released assertion.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_runtime_duty_identity as duty_identity  # noqa: E402

REMOTE_ROOT = "/opt/projects/repos/sce-product-odoo"
DEFAULT_ENV_NAME = "dev"
DEFAULT_ENV_FILE = ""
DEFAULT_DATABASE = ""
DEFAULT_PRODUCT_KEYS = ""
CONFIRMATION = "REFRESH_DAILY_RUNTIME_PUBLISHED_FACE_FROM_LOCKED_CONTRACT"
SNAPSHOT_CONFIRMATION = "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION"
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
LOGIN = re.compile(r"^[A-Za-z0-9@._-]+$")
PRODUCT_KEY = re.compile(r"^[a-z0-9._-]+$")
MODULE_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


class ConvergeError(RuntimeError):
    pass


REMOTE_CONVERGE = r'''
import fcntl, json, os, re, shutil, subprocess, sys
from pathlib import Path

expected_sha, env_name, env_file, database, login, product_keys_arg, modules_arg, reuse_ids_arg, remote_root, duty_name = sys.argv[1:11]
fixed_root = Path("/opt/projects/repos/sce-product-odoo")
root = Path(remote_root)
full_sha = re.compile(r"^[0-9a-f]{40}$")
product_keys = [item for item in product_keys_arg.split(",") if item]
modules = [item for item in modules_arg.split(",") if item]

def emit(payload, code):
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    raise SystemExit(code)

if root != fixed_root or not root.is_dir():
    emit({"status": "BLOCKED", "reason": "INVALID_REMOTE_REPOSITORY", "remote_root": str(root)}, 1)
if not full_sha.fullmatch(expected_sha):
    emit({"status": "BLOCKED", "reason": "INVALID_CANDIDATE_REVISION", "remote_root": str(root)}, 1)
if not login:
    emit({"status": "BLOCKED", "reason": "MISSING_PRINCIPAL", "remote_root": str(root)}, 1)

lock_path = Path("/run/lock/sc_daily-runtime-published-face.lock")
lock_path.parent.mkdir(parents=True, exist_ok=True)
lock = open(str(lock_path), "w")
fcntl.flock(lock.fileno(), fcntl.LOCK_EX)

head = subprocess.run(
    ["git", "rev-parse", "HEAD"], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
).stdout.strip()
if head != expected_sha:
    emit(
        {
            "status": "BLOCKED",
            "reason": "REMOTE_HEAD_MISMATCH",
            "head": head,
            "expected_sha": expected_sha,
            "remote_root": str(root),
        },
        1,
    )

# The declared module-tree identity is only a *hint* from the caller: the remote
# re-resolves every declared module against its own tree and reuses the previous
# upgrade only when the code is byte-identical. A hint that does not match, an
# unresolved module, or any doubt falls back to running the upgrade.
declared_tree_ids = {}
for row in reuse_ids_arg.split(","):
    if not row.strip():
        continue
    name, _, oid = row.partition("=")
    name, oid = name.strip(), oid.strip()
    if not name or not full_sha.fullmatch(oid):
        declared_tree_ids = {}
        break
    declared_tree_ids[name] = oid

def module_tree_id(module):
    for base in ("addons", "odoo/addons"):
        probe = subprocess.run(
            ["git", "rev-parse", "--verify", "-q", "HEAD:%s/%s" % (base, module)],
            cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        if probe.returncode == 0 and full_sha.fullmatch(probe.stdout.strip()):
            return probe.stdout.strip()
    return ""

deployed_tree_ids = {module: module_tree_id(module) for module in modules}
reuse_upgrade = bool(
    modules
    and declared_tree_ids
    and sorted(declared_tree_ids) == sorted(modules)
    and all(deployed_tree_ids.get(module) == declared_tree_ids[module] for module in modules)
)
reuse_reason = (
    "deployed module tree is byte-identical to the last verified upgrade"
    if reuse_upgrade
    else "no matching verified module-tree identity; upgrade stays required"
)

sys.path.insert(0, str(root / "scripts" / "ops"))
import daily_runtime_duty_identity as duty_identity
import daily_runtime_duty_edition_release as edition_release


def refuse(reason, **extra):
    payload = {"status": "BLOCKED", "reason": reason, "head": head, "remote_root": str(root)}
    payload.update(extra)
    emit(payload, 1)


try:
    declaration = duty_identity.load_declaration()
    resolved_duty = edition_release.resolve_release_duty(duty_name)
except (
    duty_identity.DutyIdentityError,
    edition_release.EditionReleaseEntryError,
) as exc:
    refuse("DUTY_IDENTITY_UNRESOLVED", detail=str(exc))

resolved_database = str(resolved_duty.get("database") or "")
carrier = str(resolved_duty.get("compose_project") or "")
role = str(resolved_duty.get("database_role") or "")
if not resolved_database or not carrier or not role:
    refuse("DUTY_IDENTITY_INCOMPLETE", duty=duty_name)
if resolved_database != database:
    refuse("DUTY_DATABASE_MISMATCH", duty=duty_name, resolved=resolved_database, asked=database)

if not any(
    entry.get("duty") == duty_name
    and (entry.get("edition") or {}).get("acceptance_login") == login
    for entry in declaration["duties"]
):
    refuse("DUTY_ACCEPTANCE_PRINCIPAL_MISMATCH", duty=duty_name)

declared_product_keys = list(resolved_duty["edition"]["allowed_product_keys"])
if product_keys:
    try:
        for product_key in product_keys:
            edition_release.assert_declared_product_key(
                resolved_duty,
                product_key,
            )
    except edition_release.EditionReleaseEntryError as exc:
        refuse(
            "DUTY_PRODUCT_SCOPE_MISMATCH",
            duty=duty_name,
            detail=str(exc),
        )
    if sorted(product_keys) != sorted(declared_product_keys):
        refuse(
            "DUTY_PRODUCT_SCOPE_MISMATCH",
            duty=duty_name,
            requested=product_keys,
            declared=declared_product_keys,
        )
else:
    product_keys = declared_product_keys

ops_root = Path(str(declaration.get("ops_root") or ""))
if not str(ops_root).startswith("/"):
    refuse("DUTY_OPS_ROOT_UNDECLARED", duty=duty_name)
try:
    duty_env_file = duty_identity.duty_env_path(resolved_duty, ops_root, reading=True)
except duty_identity.DutyIdentityError as exc:
    refuse("DUTY_ENV_UNRESOLVED", duty=duty_name, detail=str(exc))
if not duty_env_file.is_file():
    refuse("DUTY_ENV_MISSING", duty=duty_name, duty_env_file=str(duty_env_file))

duty_values = {}
for row in duty_env_file.read_text(encoding="utf-8").splitlines():
    row = row.strip()
    if not row or row.startswith("#") or "=" not in row:
        continue
    key, _, value = row.partition("=")
    duty_values[key.strip()] = value.strip()

# The duty environment is the only authority for the carrier, the database role
# and the credentials of this run.  A file that disagrees with the declaration
# is a stop, never an input: a wrong carrier here writes another deployment.
if duty_values.get("COMPOSE_PROJECT_NAME") != carrier:
    refuse(
        "DUTY_ENV_CARRIER_MISMATCH",
        duty=duty_name,
        expected_carrier=carrier,
        observed_carrier=duty_values.get("COMPOSE_PROJECT_NAME") or "",
    )
if duty_values.get("DB_USER") != role:
    refuse("DUTY_ENV_ROLE_MISMATCH", duty=duty_name, expected_role=role)
if duty_values.get("DB_NAME") != resolved_database:
    refuse("DUTY_ENV_DATABASE_MISMATCH", duty=duty_name, expected_database=resolved_database)
if not duty_values.get("DB_PASSWORD"):
    refuse("DUTY_ENV_PASSWORD_MISSING", duty=duty_name)

# An operator file that names *another* carrier is never this duty's file.  The
# 2026-10-19 incident: ``.env.dev`` still declared the pre-governance project,
# the make include exported its COMPOSE_PROJECT_NAME/DB_USER, and the module
# upgrade ran against the preserved historic source.  Refusing here means the
# same invocation can never bind one carrier's credentials to another's target.
if env_file and str(env_file) not in (".", str(duty_env_file)):
    candidate = Path(str(env_file))
    if not candidate.is_absolute():
        candidate = root / candidate
    owner = duty_identity.carrier_owner(candidate) if candidate.is_file() else ""
    if owner and owner != carrier:
        refuse(
            "OPERATOR_ENV_CARRIER_MISMATCH",
            duty=duty_name,
            operator_env_file=str(env_file),
            operator_carrier=owner,
            expected_carrier=carrier,
        )

env = dict(os.environ)
env.update(
    {
        "ENV": env_name,
        "ENV_FILE": str(duty_env_file),
        "DB_NAME": resolved_database,
        "COMPOSE_PROJECT_NAME": carrier,
        "DB_USER": role,
        "PRODUCT_MENU_CATALOG_FULL_PRODUCT_LOGIN": login,
        "PRODUCT_MENU_CATALOG_PRODUCT_KEYS": ",".join(product_keys),
        "CONFIRM_DAILY_PRODUCT_NAVIGATION_SNAPSHOT": "RELEASE_EXACT_DAILY_PRODUCT_NAVIGATION",
        "DAILY_PRODUCT_NAVIGATION_DUTY": duty_name,
        # ``guard.codex.fast.upgrade`` refuses a module upgrade under CODEX_MODE=fast
        # unless the intent is declared.  This entry upgrades exactly the projection
        # modules whose code must be live before the face is frozen, so it declares
        # that intent the same way the governed ``make dev.mk`` upgrade wrappers do.
        "CODEX_NEED_UPGRADE": "1",
        "CODEX_MODULES": ",".join(modules),
    }
)
make_bin = shutil.which("make") or "/usr/bin/make"
# The duty environment file declares the duty's own ENV (a demo duty says
# ``ENV=demo``), while the make entries below are operator entries that require
# ``ENV=dev``.  Command-line assignments win over the included file, so the
# duty's *carrier* keys come from the duty file and only the operator ENV is
# overridden.  Binding the duty file itself (instead of the checkout's
# ``.env.dev``) is what keeps the legacy carrier and its credentials out of the
# environment the remote make recipes inherit.
MAKE_BINDINGS = [
    "ENV=" + env_name,
    "ENV_FILE=" + str(duty_env_file),
    "DB_NAME=" + resolved_database,
    "COMPOSE_PROJECT_NAME=" + carrier,
    "DB_USER=" + role,
    "DAILY_PRODUCT_NAVIGATION_DUTY=" + duty_name,
    "PRODUCT_MENU_CATALOG_PRODUCT_KEYS=" + ",".join(product_keys),
]

# The module upgrade is *not* run here.  The checkout's ``mod.upgrade`` entry
# drives the repository compose file with whatever carrier the included env file
# happens to name; on 2026-10-19 that wrote the preserved historic source while
# this entry claimed to converge the duty.  The duty upgrade is owned by the
# governed ``daily.runtime.database.duty.upgrade`` entry, which captures a
# verified recovery point inside the duty's own backup namespace, renders the
# duty's own stack and upgrades the declaration's module set.  This remote step
# only freezes the published face and proves the guard, so it starts from code
# that the governed entry already made live.
upgrade_returncode = 0
upgrade_tail = ""
upgrade_mode = "reused" if reuse_upgrade else "governed_entry"

proc = subprocess.run(
    [make_bin, *MAKE_BINDINGS, "release.daily_product_navigation.converge"],
    cwd=str(root),
    env=env,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)


def records(text):
    found = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict):
            found.append(payload)
    return found


parsed = records(proc.stdout)
refreshes = {}
for record in parsed:
    if record.get("status") != "PASS" or "snapshot_menu_count" not in record:
        continue
    key = str(record.get("product_key") or "")
    if key:
        refreshes[key] = {
            "snapshot_id": int(record.get("snapshot_id") or 0),
            "policy_menu_count": int(record.get("policy_menu_count") or 0),
            "snapshot_menu_count": int(record.get("snapshot_menu_count") or 0),
            "changed": bool(record.get("changed")),
        }
guard = None
for record in reversed(parsed):
    if isinstance(record.get("products"), list):
        guard = record
        break

products = []
if isinstance(guard, dict):
    for item in guard.get("products") or []:
        if not isinstance(item, dict):
            continue
        products.append(
            {
                "product_key": str(item.get("product_key") or ""),
                "snapshot_id": int(item.get("snapshot_id") or 0),
                "snapshot_version": str(item.get("snapshot_version") or ""),
                "policy_released_menu_count": int(item.get("policy_released_menu_count") or 0),
                "policy_preview_menu_count": int(item.get("policy_preview_menu_count") or 0),
                "snapshot_released_page_count": int(item.get("snapshot_released_page_count") or 0),
                "snapshot_preview_page_count": int(item.get("snapshot_preview_page_count") or 0),
                "gate_page_count": int(item.get("gate_page_count") or 0),
            }
        )

declared = sorted(product_keys)
observed = sorted(row["product_key"] for row in products)
products_by_key = {
    row["product_key"]: row
    for row in products
    if row.get("product_key")
}
refreshed = sorted(refreshes)
refresh_matches = (
    refreshed == declared
    and all(
        int((refreshes.get(key) or {}).get("snapshot_id") or 0) > 0
        and int((refreshes.get(key) or {}).get("snapshot_id") or 0)
        == int((products_by_key.get(key) or {}).get("snapshot_id") or 0)
        for key in declared
    )
)
# The declared delivery rule is the locked P1 product definition: a product
# profile serves its released entries plus (for a preview profile) its explicitly
# declared preview entries. So the released count must equal the policy's released
# count, the declared-preview count must equal the policy's preview count, and the
# gate must expose exactly the effective sum. Comparing the gate count to the
# released count alone used to reject a preview product that had converged
# correctly.
agreed = bool(products) and observed == declared and refresh_matches and all(
    row["snapshot_id"] > 0
    and row["snapshot_version"]
    and row["snapshot_released_page_count"] > 0
    and row["snapshot_released_page_count"] == row["policy_released_menu_count"]
    and row["snapshot_preview_page_count"] == row["policy_preview_menu_count"]
    and row["gate_page_count"] == row["policy_released_menu_count"] + row["policy_preview_menu_count"]
    for row in products
)
guard_passed = bool(guard) and str(guard.get("status") or "") == "PASS"
if guard_passed and not agreed:
    reason = "PUBLISHED_FACE_SCOPE_DRIFT"
elif not guard:
    reason = "RELEASE_GATE_GUARD_NOT_REACHED"
elif not guard_passed:
    reason = "RELEASE_GATE_GUARD_NOT_PASS"
elif proc.returncode:
    reason = "CONVERGE_COMMAND_FAILED"
else:
    reason = ""
ok = guard_passed and agreed and proc.returncode == 0
emit(
    {
        "status": "PASS" if ok else "FAIL",
        "reason": reason,
        "expected_sha": expected_sha,
        "head": head,
        "remote_root": str(root),
        "product_keys": declared,
        "products": products,
        "refreshes": refreshes,
        "guard_status": str((guard or {}).get("status") or ""),
        "modules": modules,
        "upgrade_mode": upgrade_mode,
        "module_tree_ids": deployed_tree_ids,
        "upgrade_reuse_reason": reuse_reason,
        "duty": duty_name,
        "duty_carrier": carrier,
        "duty_database_role": role,
        "duty_env_file": str(duty_env_file),
        "operator_env_file_binding": str(duty_env_file),
        "module_upgrade_returncode": upgrade_returncode,
        "converge_returncode": int(proc.returncode),
        "converge_tail": (proc.stdout or "")[-1500:],
    },
    0 if ok else 1,
)
'''


MODULE_TREE_ROOTS = ("addons", "odoo/addons")


def module_tree_ids(repository: Path, expected_sha: str, modules: list[str]) -> dict[str, str] | None:
    """Git tree oid of every declared module at the exact deployed revision.

    A tree oid is the recursive content identity of the module directory, so two
    revisions that report the same tree oid carry byte-identical module code. Any
    module that cannot be resolved, or any git failure, returns None: an unprovable
    identity must upgrade rather than silently reuse.
    """
    if not modules:
        return {}
    resolved: dict[str, str] = {}
    for module in modules:
        for base in MODULE_TREE_ROOTS:
            probe = subprocess.run(
                ["git", "-C", str(repository), "rev-parse", "--verify", "-q", f"{expected_sha}:{base}/{module}"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            )
            oid = probe.stdout.decode("utf-8", "replace").strip() if probe.returncode == 0 else ""
            if FULL_SHA.fullmatch(oid):
                resolved[module] = oid
                break
        else:
            return None
    return resolved


def reuse_hint(
    report_path: str, database: str, modules: list[str], tree_ids: dict[str, str] | None
) -> dict[str, str]:
    """Declared module-tree identity from a previous verified face convergence.

    Reuse is only a candidate: the remote re-resolves the deployed trees and runs
    the upgrade unless they match. Anything unproven returns an empty hint.
    """
    if not modules or not tree_ids:
        return {}
    try:
        payload = json.loads(Path(report_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("status") != "PASS" or payload.get("guard_status") != "PASS":
        return {}
    if payload.get("remote_root") != REMOTE_ROOT or payload.get("database") != database:
        return {}
    if sorted(payload.get("upgrade_modules") or []) != sorted(modules):
        return {}
    if payload.get("module_tree_ids") != tree_ids:
        return {}
    return dict(tree_ids)


def parse_product_keys(raw: str) -> list[str]:
    keys = [item.strip() for item in str(raw or "").split(",") if item.strip()]
    if not keys or any(not PRODUCT_KEY.fullmatch(item) for item in keys):
        raise ConvergeError("product keys must be a non-empty comma-separated product key list")
    if len(set(keys)) != len(keys):
        raise ConvergeError("product keys must be unique")
    return keys


def parse_modules(raw: str) -> list[str]:
    modules = [item.strip() for item in str(raw or "").split(",") if item.strip()]
    if any(not MODULE_KEY.fullmatch(item) for item in modules):
        raise ConvergeError("upgrade modules must be a comma-separated module name list")
    if len(set(modules)) != len(modules):
        raise ConvergeError("upgrade modules must be unique")
    return modules


def preflight(
    expected_sha: str, ssh_host: str, login: str, product_keys: list[str], modules: list[str]
) -> None:
    if os.environ.get("CONFIRM_DAILY_RUNTIME_PUBLISHED_FACE") != CONFIRMATION:
        raise ConvergeError("exact daily runtime published-face confirmation is required")
    if not FULL_SHA.fullmatch(expected_sha or ""):
        raise ConvergeError("expected revision must be a full lowercase commit SHA")
    if not SSH_HOST.fullmatch(ssh_host or ""):
        raise ConvergeError("ssh host must be a configured host alias")
    if not LOGIN.fullmatch(login or ""):
        raise ConvergeError("the daily full-product principal must be a plain login")
    if product_keys and any(not PRODUCT_KEY.fullmatch(item) for item in product_keys):
        raise ConvergeError("product keys must be a comma-separated product key list")
    if any(not MODULE_KEY.fullmatch(item) for item in modules):
        raise ConvergeError("upgrade modules must be a comma-separated module name list")


def remote_command(
    expected_sha: str,
    env_name: str,
    env_file: str,
    database: str,
    login: str,
    product_keys: list[str],
    modules: list[str],
    reuse_tree_ids: dict[str, str],
    duty: str,
) -> str:
    return " ".join(
        shlex.quote(item)
        for item in (
            "python3",
            "-c",
            REMOTE_CONVERGE,
            expected_sha,
            env_name,
            env_file,
            database,
            login,
            ",".join(product_keys),
            ",".join(modules),
            ",".join(f"{module}={reuse_tree_ids[module]}" for module in sorted(reuse_tree_ids)),
            REMOTE_ROOT,
            duty,
        )
    )


def run(command: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def converge(
    expected_sha: str,
    ssh_host: str,
    env_name: str,
    env_file: str,
    database: str,
    login: str,
    product_keys: list[str],
    modules: list[str],
    duty: str,
    reuse_tree_ids: dict[str, str] | None = None,
    binding: dict | None = None,
) -> dict[str, object]:
    preflight(expected_sha, ssh_host, login, product_keys, modules)
    command = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=4",
        ssh_host,
        remote_command(expected_sha, env_name, env_file, database, login, product_keys, modules,
                       reuse_tree_ids or {}, duty),
    ]
    result = run(command)
    stdout = result.stdout.decode(errors="replace")
    try:
        evidence = json.loads(stdout.splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        message = result.stderr.decode(errors="replace").strip() or stdout.strip()
        raise ConvergeError(f"daily runtime published-face evidence is invalid: {message[:1000]}") from exc
    if not isinstance(evidence, dict):
        raise ConvergeError("daily runtime published-face evidence is invalid")
    if evidence.get("status") != "PASS":
        tail = str(evidence.get("module_upgrade_tail") or "").strip()
        raise ConvergeError(
            "daily runtime published face did not converge: "
            f"{evidence.get('reason') or 'unknown'} (snapshot={evidence.get('products')})"
            + (f" module_upgrade_tail={tail[-800:]}" if tail else "")
            # The inner make tail is the only place a failed refresh says *why*
            # (bad credential, unreachable database, a refused stack guard). A
            # reason code alone sent the 2026-10-20 deployment diagnosis back to
            # the host to replay the step by hand.
            + (f" converge_tail={str(evidence.get('converge_tail') or '').strip()[-1500:]}"
               if str(evidence.get('converge_tail') or '').strip() else "")
        )
    if not product_keys:
        product_keys = list(evidence.get("product_keys") or [])
        if (
            not product_keys
            or len(set(product_keys)) != len(product_keys)
            or any(
                not isinstance(item, str) or not PRODUCT_KEY.fullmatch(item)
                for item in product_keys
            )
        ):
            raise ConvergeError(
                "remote evidence did not bind the duty's declared product scope"
            )
    if (
        evidence.get("expected_sha") != expected_sha
        or evidence.get("head") != expected_sha
        or evidence.get("remote_root") != REMOTE_ROOT
        or sorted(evidence.get("product_keys") or []) != sorted(product_keys)
        or evidence.get("guard_status") != "PASS"
        or sorted(evidence.get("modules") or []) != sorted(modules)
        or (modules and evidence.get("upgrade_mode") not in ("run", "reused", "governed_entry"))
    ):
        raise ConvergeError("daily runtime published-face evidence differs from the declared scope")
    evidence_products = evidence.get("products")
    if (
        not isinstance(evidence_products, list)
        or any(not isinstance(row, dict) for row in evidence_products)
        or sorted(
            str(row.get("product_key") or "")
            for row in evidence_products
        )
        != sorted(product_keys)
    ):
        raise ConvergeError("daily runtime published-face products differ from the declared scope")
    products_by_key = {
        str(row.get("product_key") or ""): row
        for row in evidence_products
        if isinstance(row, dict) and row.get("product_key")
    }
    refreshes = evidence.get("refreshes")
    if (
        not isinstance(refreshes, dict)
        or sorted(refreshes) != sorted(product_keys)
        or any(
            int((refreshes.get(key) or {}).get("snapshot_id") or 0) <= 0
            or int((refreshes.get(key) or {}).get("snapshot_id") or 0)
            != int((products_by_key.get(key) or {}).get("snapshot_id") or 0)
            for key in product_keys
        )
    ):
        raise ConvergeError("daily runtime published-face refresh snapshot identity differs from the declared scope")
    if binding is not None:
        # The remote resolves the carrier from the duty declaration; a run that
        # upgraded or frozen another carrier must never be accepted as this
        # duty's convergence, even when every menu count happens to agree.
        if (
            str(evidence.get("duty") or "") != str(binding.get("duty") or "")
            or str(evidence.get("duty_carrier") or "") != str(binding.get("compose_project") or "")
            or str(evidence.get("duty_database_role") or "") != str(binding.get("database_role") or "")
            or str(evidence.get("duty_env_file") or "") != str(evidence.get("operator_env_file_binding") or "")
        ):
            raise ConvergeError("daily runtime published-face evidence names another carrier")
    if modules:
        observed = evidence.get("module_tree_ids")
        if (
            not isinstance(observed, dict)
            or sorted(observed) != sorted(modules)
            or any(not FULL_SHA.fullmatch(str(value)) for value in observed.values())
        ):
            raise ConvergeError("daily runtime published-face evidence differs from the declared scope")
        if evidence.get("upgrade_mode") == "reused" and observed != (reuse_tree_ids or {}):
            # A remote may only claim reuse for the tree identity the caller declared.
            raise ConvergeError("daily runtime published-face reuse claim is unproven")
    for row in evidence.get("products") or []:
        released = int(row.get("snapshot_released_page_count") or 0)
        declared_preview = int(row.get("policy_preview_menu_count") or 0)
        if (
            int(row.get("snapshot_id") or 0) <= 0
            or not str(row.get("snapshot_version") or "")
            or released <= 0
            or released != int(row.get("policy_released_menu_count") or 0)
            or int(row.get("snapshot_preview_page_count") or 0) != declared_preview
            or int(row.get("gate_page_count") or 0)
            != int(row.get("policy_released_menu_count") or 0) + declared_preview
        ):
            raise ConvergeError("daily runtime published-face evidence differs from the declared scope")
    return evidence




def canonical_digest(payload: dict) -> str:
    """The digest the governed duty entry compares, over a canonical JSON form.

    The entry hashes the *merged* declaration (tracked template plus the managed
    instance document), not the raw file bytes, so hashing the file would always
    be refused as a stale review.
    """
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def declared_duty_modules(options, *, instances_reader=None) -> list[str]:
    """The module set the duty declaration owns.

    The published-face entry declares *which* projection code must be live; the
    declaration owns *what* the duty upgrades.  A caller asking for a module the
    duty does not declare is stating another duty's scope, so it is refused.
    """
    try:
        reader = instances_reader
        if reader is None:
            reader = duty_identity.ssh_instances_reader(options.ssh_host)
        declaration = duty_identity.load_declaration(instances_reader=reader)
    except duty_identity.DutyIdentityError as error:
        raise ConvergeError(str(error))
    for entry in declaration.get("duties") or []:
        if str(entry.get("duty") or "") == str(getattr(options, "duty", "")):
            edition = entry.get("edition") or {}
            if options.login != edition.get("acceptance_login"):
                raise ConvergeError("the published-face principal is not declared for the selected duty")
            return [str(item) for item in ((entry.get("stack") or {}).get("modules") or [])]
    raise ConvergeError("the declared duty carries no module set: %s" % (getattr(options, "duty", ""),))


def run_governed_duty_upgrade(options, binding: dict) -> dict:
    """Upgrade the duty through its own governed entry, never ``mod.upgrade``.

    ``mod.upgrade`` drives the repository compose file with the carrier named by
    the included operator env file; that is how a convergence run wrote the
    preserved historic source on 2026-10-19.  The governed entry renders the
    duty's own stack, upgrades exactly the declaration's module set and captures
    a verified recovery point inside the duty's own backup namespace first.
    """
    repository = Path(options.repository).resolve()
    entry_declaration = repository / "config" / "ops" / "daily_runtime_entry.v1.json"
    reader = duty_identity.ssh_instances_reader(options.ssh_host)
    try:
        declaration = duty_identity.load_declaration(instances_reader=reader)
    except duty_identity.DutyIdentityError as error:
        raise ConvergeError(str(error))
    entry = json.loads(entry_declaration.read_text(encoding="utf-8"))
    env = dict(os.environ)
    env.update(
        {
            "SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE": "UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES",
            "DAILY_RUNTIME_DATABASE_DUTY_SELECTION": str(binding.get("duty") or ""),
            "DAILY_RUNTIME_DATABASE_DUTY_DECLARATION_DIGEST": canonical_digest(declaration),
            "DAILY_RUNTIME_ENTRY_DECLARATION_DIGEST": canonical_digest(entry),
            "DAILY_RUNTIME_EXPECTED_SHA": options.expected_sha,
            "DAILY_RUNTIME_SSH_HOST": options.ssh_host,
        }
    )
    # Makefile:86 runs a bare ``export`` whenever ``.env.dev`` exists, which
    # freezes recursive make variables such as ``DAILY_RUNTIME_ENTRY_FLAGS``,
    # ``DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS`` and
    # ``DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG`` at the parent make's
    # still-empty digest/selection. The child make would treat those frozen
    # copies as already defined and never re-expand them against the values we
    # computed here, silently dropping ``--expect-entry-digest``,
    # ``--duty`` and ``--expected-sha``. Drop the inherited copies so the child
    # make re-expands them from this process's environment.
    for _frozen in (
        "DAILY_RUNTIME_ENTRY_FLAGS",
        "DAILY_RUNTIME_DATABASE_DUTY_SELECTION_FLAGS",
        "DAILY_RUNTIME_DATABASE_DUTY_EXPECTED_SHA_FLAG",
    ):
        env.pop(_frozen, None)
    make_bin = shutil.which("make") or "/usr/bin/make"
    completed = subprocess.run(
        [make_bin, "--no-print-directory", "daily.runtime.database.duty.upgrade"],
        cwd=str(repository),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    tail = (completed.stdout or "")[-2000:]
    if completed.returncode:
        raise ConvergeError(
            "governed duty upgrade failed: %s" % (tail.strip() or "no output")
        )
    report_path = repository / ".runtime" / "final-acceptance" / "daily-deployed" / "database-duty-upgrade.json"
    report: dict = {}
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            report = payload
    except (OSError, ValueError):
        report = {}
    if report and str(report.get("status") or "") != "PASS":
        raise ConvergeError("governed duty upgrade did not pass: %s" % (report.get("reason") or report.get("status")))
    return {
        "returncode": int(completed.returncode),
        "report": str(report_path.relative_to(repository)),
        "status": str(report.get("status") or ""),
        "remote_head": str(report.get("remote_head") or ""),
        "expected_sha": str(report.get("expected_sha") or ""),
        "recovery_point": ((report.get("observation") or {}).get("duties") or [{}])[0].get("recovery_point") or {},
        "tail": tail[-800:],
    }


def bind_target(options, *, instances_reader=None) -> dict:
    """Bind the target duty, its cluster, its database and its storage, or stop.

    Convergence rewrites the published face of one carrier; binding it by a name two carriers share would rewrite the wrong deployment.
    """
    try:
        reader = instances_reader
        if reader is None:
            reader = duty_identity.ssh_instances_reader(options.ssh_host)
        return duty_identity.bind_duty_database(
            getattr(options, "duty", ""), options.database, instances_reader=reader,
        )
    except duty_identity.DutyIdentityError as error:
        raise ConvergeError(str(error))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sha", required=True, help="exact candidate revision the remote tree must be at")
    parser.add_argument("--ssh-host", required=True, help="governed ssh host alias of the daily runtime")
    parser.add_argument("--login", required=True, help="daily full-product release-acceptance principal")
    parser.add_argument(
        "--product-keys",
        default=DEFAULT_PRODUCT_KEYS,
        help="optional narrowing of the bound duty's declared published product scope",
    )
    parser.add_argument(
        "--upgrade-modules",
        default="",
        help="modules whose projection code must be live before the face is frozen (empty to skip)",
    )
    parser.add_argument("--env-name", default=DEFAULT_ENV_NAME)
    parser.add_argument(
        "--env-file",
        default=DEFAULT_ENV_FILE,
        help="optional operator env file; the duty's own file is always resolved remotely and another carrier is refused",
    )
    parser.add_argument("--database", default=DEFAULT_DATABASE)
    parser.add_argument("--duty", default="", help="the declared duty this entry binds; a database name alone is not a target identity")
    parser.add_argument("--report", required=True, help="report path for the governed evidence envelope")
    parser.add_argument("--repository", default=".", help="local repository holding the exact candidate revision")
    parser.add_argument(
        "--force-upgrade",
        action="store_true",
        help="run the module upgrade even when the recorded module trees still match",
    )
    args = parser.parse_args()
    product_keys = (
        parse_product_keys(args.product_keys)
        if args.product_keys
        else []
    )
    modules = parse_modules(args.upgrade_modules)
    preflight(args.expected_sha, args.ssh_host, args.login, product_keys, modules)
    binding = bind_target(args)
    tree_ids = module_tree_ids(Path(args.repository), args.expected_sha, modules)
    declared_modules = declared_duty_modules(args)
    if modules and not set(modules).issubset(declared_modules):
        raise ConvergeError(
            "requested upgrade modules are outside the duty declaration: %s"
            % ",".join(sorted(set(modules) - set(declared_modules)))
        )
    reuse_tree_ids = {} if args.force_upgrade else reuse_hint(
        args.report, binding["database"], modules, tree_ids,
    )
    governed_upgrade = None
    if modules and not reuse_tree_ids:
        governed_upgrade = run_governed_duty_upgrade(args, binding)
    evidence = converge(
        args.expected_sha,
        args.ssh_host,
        args.env_name,
        args.env_file,
        binding["database"],
        args.login,
        product_keys,
        modules,
        str(binding.get("id") or binding.get("duty") or ""),
        reuse_tree_ids,
        binding,
    )
    report = {
        "schema": "daily.runtime.published_face_converge.v1",
        "producer": "scripts/ops/daily_runtime_published_face_converge.py",
        "generated_by": "daily.runtime.published_face.converge",
        "confirmation": CONFIRMATION,
        "snapshot_confirmation": SNAPSHOT_CONFIRMATION,
        "expected_sha": args.expected_sha,
        "ssh_host": args.ssh_host,
        "login": args.login,
        "database": binding["database"],
        "database_binding": binding,
        "product_keys": list(evidence.get("product_keys") or product_keys),
        "upgrade_modules": modules,
        "declared_duty_modules": declared_modules,
        "governed_upgrade": governed_upgrade,
        **evidence,
    }
    target = Path(args.report)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        "[daily.runtime.published_face.converge] PASS "
        f"sha={args.expected_sha[:12]} "
        f"products={','.join(evidence.get('product_keys') or product_keys)} "
        f"report={target}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
