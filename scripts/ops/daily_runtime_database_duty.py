#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Governed creation and custody check for the daily runtime database duties.

The database architecture policy makes every database duty a governed object:
a database is not an ambient convention, it has a declared role, tenant,
environment, storage namespace and exact route (`docs/governance/database_architecture_policy.md`
sections 2, 6, 7 and 11). The owner ruling of 2026-10-15 scopes this entry to
the *daily development server*: the platform control duty, the demo duty and one
customer development duty. It never touches production, and it never decides a
tenant, a purpose or a storage namespace by itself -- it consumes
``config/ops/daily_runtime_database_duties.v1.json``.

The platform model owns registration, lifecycle state, the managed operation
entry and the result readback. This entry is the *ops tool* that performs the
part the model cannot: it renders the duty's stack environment, creates the
cluster objects (application role plus database) and proves the custody facts.
It never registers a lifecycle state and never installs a module.

Three properties are fail-closed rather than best effort:

* a duty whose declaration says the database or the role does not exist yet is
  never mutated by the read-only plan, and an ``--apply`` refuses when the live
  facts contradict the declaration in either direction (a declared gap that was
  closed is as much a contradiction as a missing object);
* an application role must be able to log in yet must not be a superuser, must
  not create databases or roles, and must own its database; the declared
  ``role_compliance`` values are ``compliant``, ``declared_gap`` (with a reason
  and an owner task) and ``to_be_created``;
* a duty database is owned by exactly one cluster data volume, and one cluster
  data volume has exactly one owning container. The 2026-10-15 incident was two
  postmasters on one data directory, so the declaration may never reintroduce
  that shape.

``--report`` writes a local file only. The read-only path never writes remotely.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
import textwrap
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily_runtime_duty_identity as duty_identity  # noqa: E402
from scripts.ops import daily_runtime_tenant_customer_bootstrap as customer_bootstrap  # noqa: E402
from scripts.release import production_route_manifest as route_manifest  # noqa: E402

REMOTE_TMP = "/tmp/sc-daily-database-duty.py"
MARKER = "DAILY_RUNTIME_DATABASE_DUTY="
DEFAULT_DECLARATION = "config/ops/daily_runtime_database_duties.v1.json"
SCHEMA = "daily.runtime.database_duties.v1"
DEFAULT_ENTRY_DECLARATION = "config/ops/daily_runtime_entry.v1.json"
ENTRY_SCHEMA = "daily.runtime.entry.v1"
ENTRY_UPSTREAM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*:[0-9]{1,5}$")
ENTRY_BIND_HOST = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3}){3}$")
CONFIRMATION = "PROVISION_DAILY_RUNTIME_DATABASE_DUTY"
CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DATABASE_DUTY"
#: A mutate has to say *which* mutation it intends. Creating a duty and
#: re-rendering one that already serves are different decisions with different
#: blast radii, so the refresh phase names its own token instead of inheriting
#: the creation one and reading as a provision.
REFRESH_CONFIRMATION = "REFRESH_DAILY_RUNTIME_DUTY_STACK_AND_APPLICATION"
REFRESH_CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DUTY_REFRESH"
#: A refresh only recreates containers. Rewriting a serving duty's schema from
#: the deployed source tree is a different decision with a different blast
#: radius -- it is the only phase that runs the declared module set's
#: migrations -- so it names its own token instead of reusing the refresh one.
UPGRADE_CONFIRMATION = "UPGRADE_DAILY_RUNTIME_DUTY_DECLARED_MODULES"
UPGRADE_CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DUTY_UPGRADE"
#: Seeding a demo duty is a *data* mutation inside a duty that already serves.
#: It is narrower than an upgrade (no schema is rewritten) and wider than a
#: refresh (business rows are created), so it names its own token rather than
#: borrowing either one and reading as a provision.
SEED_CONFIRMATION = "SEED_DAILY_RUNTIME_DUTY_DEMO_DATA"
SEED_CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DUTY_SEED"
#: Rebuilding a demo duty is the widest *data* mutation this entry offers: it
#: drops the duty's own database, recreates it from the declaration, installs
#: the declared module set and runs the declared demo chain. It is legal only
#: for a duty that declares ``data_purpose=demo`` and whose carrier is not a
#: preserved historic source, because "this demo may be rebuilt" is a property
#: of that carrier -- not of a database name two carriers may share.
RECREATE_CONFIRMATION = "RECREATE_DAILY_RUNTIME_DUTY_FROM_DECLARED_SEED"
RECREATE_CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DUTY_RECREATE"
#: Resetting a customer tenant drops its database and recreates the declared
#: module face. Unlike demo recreate, it installs no demo seed and requires the
#: signed customer bootstrap to recreate the first business administrator.
RESET_CONFIRMATION = "RESET_DAILY_RUNTIME_CUSTOMER_TENANT_FROM_SIGNED_BOOTSTRAP"
RESET_CONFIRM_ENV = "SC_CONFIRM_DAILY_RUNTIME_DUTY_RESET"
PHASE_CONFIRMATIONS = {
    "refresh": (REFRESH_CONFIRM_ENV, REFRESH_CONFIRMATION),
    "upgrade": (UPGRADE_CONFIRM_ENV, UPGRADE_CONFIRMATION),
    "seed": (SEED_CONFIRM_ENV, SEED_CONFIRMATION),
    "recreate": (RECREATE_CONFIRM_ENV, RECREATE_CONFIRMATION),
    "reset": (RESET_CONFIRM_ENV, RESET_CONFIRMATION),
}
POSTGRES_DATA_DESTINATION = "/var/lib/postgresql/data"
#: ``initialize`` brings up the declared services and installs the declared
#: module set; it is the only phase that may touch a duty that already exists
#: before it serves. ``refresh`` is the narrower mutation for a duty that is
#: already serving: it re-renders the reviewed stack and recreates the declared
#: services so the running container reads the environment the reviewed
#: definition declares. It never creates a cluster object and never installs a
#: module. ``upgrade`` is narrower still: it rewrites the declared module set of
#: an already serving duty from the deployed source tree, after capturing and
#: verifying a pre-upgrade recovery point, and installs nothing that the
#: declaration does not already name.
PHASES = ("plan", "stack", "database", "initialize", "refresh", "upgrade", "seed",
          "recreate", "reset", "all")
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
#: Every value the declaration must supply before a duty stack can be rendered.
#: A missing key is a fail-closed stop, never a default: a silent fallback is
#: exactly how one database ends up served by another duty's environment.
STACK_KEYS = (
    "compose_file", "env_template", "runtime_env", "odoo_image", "postgres_image",
    "product_root", "frontend_dist_dir", "demo_addons_root", "customer_addons_root",
    "services", "modules",
)
#: Secret material generated once per duty and kept only on the governed host.
SECRET_KEYS = (
    "DB_PASSWORD", "DB_MAINTENANCE_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET",
    "SC_BOOTSTRAP_SECRET",
)
#: The declared data purpose that may carry demo data, and the one secret only
#: that purpose mints. The demo users the product's own seed creates need a
#: password, and it is duty secret material rather than an operator argument, so
#: it is minted once per demo duty and never rendered into a non-demo stack.
DEMO_PURPOSE = "demo"
DEMO_SECRET_KEYS = ("SC_DEMO_USER_PASSWORD",)
#: The platform control duty is the only duty whose administrator credential is
#: declared rather than minted: an administrator that cannot sign in after a
#: rebuild is a platform mechanism gap, not a forgotten password.  The login and
#: the credential key are declared beside that duty; the value itself lives only
#: in the duty's 0600 environment file and is never committed or printed.
PLATFORM_CONTROL_PURPOSE = "platform_control"
ADMIN_CREDENTIAL_KEY = "admin_credential"
ADMIN_CREDENTIAL_FIELDS = ("login", "password_env", "purpose")
ADMIN_LOGIN_PATTERN = re.compile(r"^[A-Za-z0-9_.@+-]{1,128}$")
ADMIN_ENV_KEY_PATTERN = re.compile(r"^SC_[A-Z0-9_]{1,64}$")
#: The product module that owns demo data. A duty's ``demo_seed`` section names
#: it, and the seed phase refuses any other carrier: a second demo-data lane
#: would be the "substitute fixture" the owner ruling of 2026-10-16 forbids.
DEMO_SEED_CARRIER = "smart_construction_demo"
#: The stages of the product's own demo chain, in the only order that produces a
#: complete carrier. The release scenario set runs first because the
#: ``demo_full`` profile's payment step resolves an S69 contract xmlid that only
#: that set creates; running the profile alone is the defect that made a duty
#: seeding itself report a raised chain as an unexecuted one.
DEMO_SEED_STAGES = ("release_seed", "profile")
#: The stage that runs the profile the declaration names. A stage list without
#: it would seed scenarios and never the business chain the duty names, so the
#: declaration is refused rather than run as a partial carrier.
DEMO_SEED_PROFILE_STAGE = "profile"
#: What ``SC_ALLOW_DEMO_DATA`` renders to per duty. It is a *derived* value, not
#: an operator preference: the declaration's ``data_purpose`` is the single
#: authority for whether this duty may carry demo data.
DEMO_ALLOWED_LITERAL = "1"
DEMO_FORBIDDEN_LITERAL = "0"
#: A non-demo duty still has to resolve the template placeholders, and the only
#: honest value for a password it does not have is the empty string. The demo
#: module's own guard refuses an empty value, so this renders a stack that cannot
#: accidentally seed demo data, rather than a stack that carries a made-up one.
DEMO_PASSWORD_ABSENT_LITERAL = ""
#: A duty that adopts a cluster it did not create cannot mint its own
#: application credential: the role already exists inside the cluster's data
#: volume and its password is not recoverable from the cluster. Such a duty
#: names the file that owns that credential instead, and the entry adopts the
#: declared key from it rather than generating a second secret the existing
#: role would never accept.
CREDENTIAL_SOURCE_KEYS = ("env_file", "key", "reason", "owning_task")
DEFAULT_CREDENTIAL_SOURCE_KEY = "DB_PASSWORD"
#: The duty env keys whose readback proves the rendered file describes *this*
#: duty; a mismatch means the file on the host is not the reviewed declaration.
ENV_READBACK_KEYS = (
    "DUTY_NAME", "COMPOSE_PROJECT_NAME", "DB_NAME", "DB_USER", "DB_MAINTENANCE_USER",
    "DB_DATA", "REDIS_DATA", "ODOO_DATA", "ODOO_DBFILTER", "ODOO_PORT", "NGINX_PORT",
    "LIST_DB", "SC_ALLOW_DEMO_DATA", "FRONTEND_BUILD_SHA256",
)
#: The environment keys the *application process* itself reads. ``ENV`` decides
#: whether ``render_odoo_conf`` may drop an unavailable optional addon root, and
#: ``SC_ENVIRONMENT`` is read by the platform database contract and by system
#: initialization. A duty whose container cannot see them serves a different
#: runtime than the one its declaration names (2026-10-16).
APPLICATION_ENVIRONMENT_KEYS = ("ENV", "SC_ENVIRONMENT")
#: The build identity the *application process* publishes for what it serves.
#: ``SC_SOURCE_REVISION`` is the deployed source revision and
#: ``FRONTEND_BUILD_SHA256`` is the frontend artifact behind the same route.
#: They are not the same fact: a merge that changes no frontend source moves the
#: revision while the served bundle stays at its previous generation, and the
#: acceptance lanes key evidence reuse on the artifact. Both are read by product
#: code (``product_release``) and published by ``/api/runtime-version``, so a
#: stack that forwards neither serves a runtime nothing can identify.
APPLICATION_IDENTITY_KEYS = ("SC_SOURCE_REVISION", "FRONTEND_BUILD_SHA256")
#: The shape of a frontend artifact fingerprint. It is the value the governed
#: build entry writes into the artifact's own ``.build-sha256``.
FRONTEND_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDER = re.compile(r"@[A-Z0-9_]+@")
#: The cluster readback is one argument vector on purpose. A combined short
#: option cluster such as ``-Atc`` makes psql take the *next* argv as the value
#: of ``-c``, so a following ``-F`` and the statement become extra arguments:
#: psql then prints the query as a warning and reports an empty row, which is
#: indistinguishable from "the object is absent". Separate long options keep the
#: readback honest.
PSQL_READBACK = ("psql", "--no-align", "--tuples-only", "--field-separator=|")
DUTY_KEYS = (
    "duty", "database", "database_role", "dbfilter", "environment_id", "tenant_key",
    "data_purpose", "cluster", "custody", "storage", "routing", "section_11",
)
SECTION_11_KEYS = (
    "TARGET_DATABASE_ROLE", "TARGET_TENANT_ID", "TARGET_ENVIRONMENT_ID",
    "IS_PLATFORM_CONTROL_DATABASE", "IS_INDUSTRY_CATALOG_DATABASE",
    "IS_CUSTOMER_TENANT_DATABASE", "IS_ISOLATED_REHEARSAL_DATABASE",
    "CUSTOMER_BUSINESS_DATA_ALLOWED", "FIXTURE_ALLOWED",
    "EXACT_DATABASE_FILTER_CONFIRMED", "FILESTORE_IDENTITY_CONFIRMED",
)
DATABASE_ROLES = ("platform_control", "industry_catalog", "customer_tenant", "isolated_rehearsal")
CUSTODY_COMPLIANCE = ("compliant", "declared_gap", "to_be_created")
#: The services one duty stack may declare.
SERVICE_NAMES = ("db", "redis", "odoo", "nginx")
#: The face the declaration says a duty's stack is meant to expose.
#:
#: ``cluster_only`` means the duty owns its cluster and nothing else, and the
#: application face belongs to a later governed step; ``to_be_initialized`` is
#: the only face ``--phase initialize`` may mutate; ``initialized`` is what the
#: observed facts are written back as. A duty that is served must say so, or the
#: plan would have no way to tell "not built yet" from "silently stopped".
SERVICE_FACES = ("to_be_initialized", "initialized", "cluster_only")
MODULE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
#: The platform control plane installs the kernel and never the industry product
#: line: policy section 2 keeps customer and industry content out of it, and the
#: tenant topology inventory already reads a kernel-only database as the control
#: candidate. Declaring the minimum set here is what makes that provable.
CONTROL_MINIMUM_MODULE = "smart_core"
INDUSTRY_MODULE_PREFIX = "smart_construction_"
#: How long the entry waits for the application's own base bootstrap, and how
#: often it re-reads the fact. Both are payload values so the wait can be
#: exercised for real; the default is the value the host runs with.
BASE_BOOTSTRAP_TIMEOUT = 1800
BASE_BOOTSTRAP_POLL = 15


class DutyError(RuntimeError):
    """Any fail-closed refusal or unverifiable outcome of this entry."""


# ----------------------------------------------------------------------
# declaration
# ----------------------------------------------------------------------
def load_declaration(path):
    declaration_path = Path(path)
    if not declaration_path.is_file():
        raise DutyError("DAILY_DUTY_DECLARATION_MISSING:%s" % (declaration_path,))
    try:
        declaration = json.loads(declaration_path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise DutyError("DAILY_DUTY_DECLARATION_INVALID_JSON:%s" % (error,)) from error
    if declaration.get("schema") != SCHEMA:
        raise DutyError("DAILY_DUTY_DECLARATION_SCHEMA_UNEXPECTED:%s" % (declaration.get("schema"),))
    if not isinstance(declaration.get("duties"), list) or not declaration["duties"]:
        raise DutyError("DAILY_DUTY_DECLARATION_EMPTY")
    return declaration


def load_managed_declaration(path, ssh_host):
    """Read the template and its managed binding exactly once, or stop.

    The tracked declaration names the generic duties and the shape of a customer
    duty; the concrete binding lives under ``ops_root`` outside the git checkout,
    so this entry reads that document through ssh and merges it here.  One read
    yields both the merged declaration and the description the payload carries,
    so the revision that was validated is the revision that is materialised: a
    second read could return a different one.

    ``SC_DAILY_RUNTIME_DUTY_INSTANCES`` names an explicit staged path for the
    first materialisation.  It is an override, never a fallback.
    """
    declaration = load_declaration(path)
    try:
        document = duty_identity.read_instances_document(
            declaration, instances_reader=duty_identity.ssh_instances_reader(ssh_host)
        )
        merged = duty_identity.merge_instances(declaration, document["duties"])
    except duty_identity.DutyIdentityError as error:
        raise DutyError("DAILY_DUTY_MANAGED_INSTANCES_REFUSED:%s" % (error,)) from error
    return merged, document


def managed_instances_readback(document):
    """Describe the managed document this entry is about to carry to the host."""
    return {
        "file": document["file"],
        "path": document["path"],
        "read_from": document["read_from"],
        "source": document["source"],
        "sha256": document["sha256"],
        "duties": [duty.get("duty") for duty in document["duties"]],
    }


def declaration_digest(declaration):
    payload = json.dumps(declaration, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def load_entry_declaration(path):
    """Read the single-public-entry declaration exactly once."""
    entry_path = Path(path)
    if not entry_path.is_file():
        raise DutyError("DAILY_ENTRY_DECLARATION_MISSING:%s" % (entry_path,))
    try:
        entry = json.loads(entry_path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise DutyError("DAILY_ENTRY_DECLARATION_INVALID_JSON:%s" % (error,)) from error
    if entry.get("schema") != ENTRY_SCHEMA:
        raise DutyError("DAILY_ENTRY_DECLARATION_SCHEMA_UNEXPECTED:%s" % (entry.get("schema"),))
    return entry


def entry_digest(entry):
    payload = json.dumps(entry, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_entry(entry, declaration):
    """Every reason the entry declaration cannot be the one public face.

    The duty declaration owns the databases, clusters, networks and ports.  The
    entry declaration owns *which of those faces is public* and *which upstream
    answers a database hint*.  The two documents are separate because one entry
    spans two duties, but they may never disagree: a public port that the
    serving duty does not publish, or an upstream that names a container the
    platform duty does not run, is the fork this declaration exists to prevent.
    """
    failures = []
    declared_duties = [
        duty for duty in declaration.get("duties") or [] if isinstance(duty, dict)
    ]
    duty_names = [str(duty.get("duty") or "") for duty in declared_duties]
    for name in sorted({value for value in duty_names if duty_names.count(value) > 1}):
        failures.append("duty %s is declared more than once" % (name or "<unset>",))
    duties = {str(duty.get("duty") or ""): duty for duty in declared_duties}
    if str(entry.get("host") or "") != str(declaration.get("host") or ""):
        failures.append("entry.host must equal the duty declaration host")

    public = entry.get("public_entry") or {}
    serving_name = str(public.get("serving_duty") or "")
    serving = duties.get(serving_name)
    if not ENTRY_BIND_HOST.fullmatch(str(public.get("bind_host") or "")):
        failures.append("entry.public_entry.bind_host must be an IPv4 bind address")
    if not isinstance(public.get("port"), int) or not 1 <= int(public.get("port") or 0) <= 65535:
        failures.append("entry.public_entry.port must be a TCP port")
    if serving is None:
        failures.append("entry.public_entry.serving_duty %s is not a declared duty" % (serving_name or "<unset>",))
    else:
        routing = serving.get("routing") or {}
        port = public.get("port")
        if not isinstance(port, int) or port != routing.get("nginx_host_port"):
            failures.append("entry.public_entry.port must equal the serving duty's nginx_host_port")
        if str(public.get("bind_host") or "") != str(routing.get("nginx_bind_host") or ""):
            failures.append("entry.public_entry.bind_host must equal the serving duty's nginx_bind_host")
        if str(public.get("bind_host") or "") != "0.0.0.0":
            failures.append("the single public entry must bind 0.0.0.0")

    https = entry.get("https_entry") or {}
    public_url_match = re.fullmatch(
        r"http://([0-9]{1,3}(?:\.[0-9]{1,3}){3}):([0-9]{1,5})",
        str(public.get("url") or ""),
    )
    public_host = public_url_match.group(1) if public_url_match else ""
    if not public_url_match:
        failures.append("entry.public_entry.url must declare the direct HTTP IP entry")
    elif int(public_url_match.group(2)) != public.get("port"):
        failures.append("entry.public_entry.url port must equal public_entry.port")
    if str(https.get("canonical_url") or "") != (
        "https://%s" % public_host if public_host else ""
    ):
        failures.append("entry.https_entry.canonical_url must be the HTTPS form of public_entry host")
    if str(https.get("host") or "") != public_host:
        failures.append("entry.https_entry.host must equal the public entry host")
    if https.get("port") != 443:
        failures.append("entry.https_entry.port must be 443")
    expected_upstream = "http://127.0.0.1:%s" % public.get("port")
    if str(https.get("upstream") or "") != expected_upstream:
        failures.append("entry.https_entry.upstream must target the serving face on loopback")
    certificate = https.get("certificate") or {}
    expected_certificate_name = (
        "daily-entry-%s" % public_host.replace(".", "-") if public_host else ""
    )
    if str(certificate.get("name") or "") != expected_certificate_name:
        failures.append("entry.https_entry.certificate.name must identify the public IP certificate")
    if str(certificate.get("profile") or "") != "shortlived":
        failures.append("entry.https_entry.certificate.profile must be shortlived for an IP certificate")
    webroot = str(certificate.get("webroot") or "")
    if not webroot.startswith("/") or webroot.endswith("/"):
        failures.append("entry.https_entry.certificate.webroot must be one absolute directory")

    # A bind host is deployment authority, not a stack default.  Resolve it from
    # the reviewed duty declaration here so an omitted routing field can never
    # become an unnoticed 0.0.0.0 publication in the rendered compose file.
    for duty_name, duty in duties.items():
        routing = duty.get("routing") or {}
        for label, key, expected in (
            ("nginx", "nginx_bind_host", "0.0.0.0" if duty_name == serving_name else "127.0.0.1"),
            ("odoo", "odoo_bind_host", "127.0.0.1"),
        ):
            host = str(routing.get(key) or "")
            if not ENTRY_BIND_HOST.fullmatch(host):
                failures.append(
                    "duty %s routing.%s must be an IPv4 bind address" % (duty_name, key)
                )
            elif host != expected:
                failures.append(
                    "duty %s routing.%s must be %s" % (duty_name, key, expected)
                )

    network = entry.get("network") or {}
    name = str(network.get("name") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        failures.append("entry.network.name must be a Docker network name")
    if str(network.get("driver") or "") != "bridge":
        failures.append("entry.network.driver must be bridge")

    routes = entry.get("routes")
    if not isinstance(routes, list) or not routes:
        failures.append("entry.routes must be a non-empty list")
        routes = []
    seen_databases = set()
    defaults = []
    route_by_database = {}
    for route in routes:
        database = str(route.get("database") or "")
        duty_name = str(route.get("duty") or "")
        upstream = str(route.get("upstream") or "")
        duty = duties.get(duty_name)
        if duty is None:
            failures.append("entry route %s names undeclared duty %s" % (database or "<unset>", duty_name or "<unset>"))
            continue
        if database != str(duty.get("database") or ""):
            failures.append("entry route %s contradicts duty %s database" % (database or "<unset>", duty_name))
        if database in seen_databases:
            failures.append("entry route database %s is duplicated" % (database,))
        seen_databases.add(database)
        route_by_database[database] = route
        if route.get("default") is True:
            defaults.append(duty_name)
        if not ENTRY_UPSTREAM.fullmatch(upstream):
            failures.append("entry route %s upstream is not host:port" % (database or "<unset>",))
    if len(defaults) != 1:
        failures.append("entry.routes must declare exactly one default route")
    elif defaults[0] != serving_name:
        failures.append("entry.routes default must be the serving duty")
    # The entry unifies the platform control face and the serving duty.  A
    # customer tenant duty is a separate public face of its own (the user module
    # is paused and keeps its declared ports), so this entry does not have to
    # name it -- but every route it *does* name must belong to a declared duty.
    serving_database = str((serving or {}).get("database") or "")
    if serving_database and serving_database not in seen_databases:
        failures.append("entry.routes must name the serving duty database")

    platform_database = str(declaration.get("platform_admin_database") or "")
    platform_route = route_by_database.get(platform_database)
    if platform_route is None:
        failures.append("entry.routes must carry the platform-admin database %s" % (platform_database,))
    else:
        platform_duty = duties.get(str(platform_route.get("duty") or ""))
        if platform_duty is not None:
            expected = "%s-nginx-1:80" % (platform_duty["cluster"]["compose_project"],)
            if str(platform_route.get("upstream") or "") != expected:
                failures.append(
                    "entry platform route upstream must be %s (the platform duty's own nginx)"
                    % (expected,)
                )
    serving_route = route_by_database.get(str((serving or {}).get("database") or ""))
    if serving_route is not None and str(serving_route.get("upstream") or "") != "odoo:8069":
        failures.append("the serving duty route must point at its own odoo:8069")

    exposure = entry.get("exposure")
    if not isinstance(exposure, list) or not exposure:
        failures.append("entry.exposure must be a non-empty list")
        exposure = []
    public_faces = [row for row in exposure if row.get("public") is True]
    if len(public_faces) != 1:
        failures.append("entry.exposure must declare exactly one public face")
    for row in exposure:
        duty_name = str(row.get("duty") or "")
        duty = duties.get(duty_name)
        if duty is None:
            failures.append("entry exposure names undeclared duty %s" % (duty_name or "<unset>",))
            continue
        service = str(row.get("service") or "")
        if service not in ("nginx", "odoo"):
            failures.append("entry exposure %s names unknown service %s" % (duty_name, service or "<unset>"))
            continue
        routing = duty.get("routing") or {}
        expected_port = routing.get("nginx_host_port") if service == "nginx" else routing.get("odoo_loopback_port")
        expected_bind = routing.get("nginx_bind_host") if service == "nginx" else routing.get("odoo_bind_host")
        if not ENTRY_BIND_HOST.fullmatch(str(row.get("bind_host") or "")):
            failures.append("entry exposure %s/%s bind host must be an IPv4 bind address" % (duty_name, service))
        if not isinstance(row.get("host_port"), int) or not 1 <= int(row.get("host_port") or 0) <= 65535:
            failures.append("entry exposure %s/%s port must be a TCP port" % (duty_name, service))
        if row.get("host_port") != expected_port:
            failures.append("entry exposure %s/%s port contradicts the duty declaration" % (duty_name, service))
        if str(row.get("bind_host") or "") != str(expected_bind or ""):
            failures.append("entry exposure %s/%s bind host contradicts the duty declaration" % (duty_name, service))
        if row.get("public") is True:
            if duty_name != serving_name or service != "nginx":
                failures.append("only the serving duty's nginx face may be public")
        elif str(row.get("bind_host") or "") != "127.0.0.1":
            failures.append("every non-public face must bind the loopback interface")

    namespace_routes = entry.get("namespace_routes")
    if not isinstance(namespace_routes, dict):
        failures.append("entry.namespace_routes must declare the path namespace contract")
        namespace_routes = {}
    if str(namespace_routes.get("kind") or "") != "path":
        failures.append("entry.namespace_routes.kind must be path")
    if str(namespace_routes.get("platform_prefix") or "") != "/platform-admin":
        failures.append("entry.namespace_routes.platform_prefix must be /platform-admin")
    if str(namespace_routes.get("tenant_prefix") or "") != "/t":
        failures.append("entry.namespace_routes.tenant_prefix must be /t")
    declared_namespaces = namespace_routes.get("namespaces")
    if not isinstance(declared_namespaces, list) or not declared_namespaces:
        failures.append("entry.namespace_routes.namespaces must be a non-empty list")
        declared_namespaces = []
    by_database = {
        str(row.get("database") or ""): row
        for row in declared_namespaces
        if isinstance(row, dict)
    }
    if set(by_database) != seen_databases:
        failures.append("entry.namespace_routes.namespaces must cover exactly the declared routes")
    seen_aliases = set()
    for database, row in by_database.items():
        route = route_by_database.get(database) or {}
        if str(row.get("duty") or "") != str(route.get("duty") or ""):
            failures.append("entry.namespace_routes namespace %s duty contradicts the route" % (database,))
        if not re.fullmatch(r"ns_[0-9a-f]{12}", str(row.get("namespace_id") or "")):
            failures.append(
                "entry.namespace_routes namespace %s namespace_id must be ns_<12 lowercase hex>" % (database,)
            )
        alias = str(row.get("alias") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", alias):
            failures.append("entry.namespace_routes namespace %s alias is invalid" % (database,))
        if alias in seen_aliases:
            failures.append("entry.namespace_routes alias %s is duplicated" % (alias,))
        seen_aliases.add(alias)
    platform_namespaces = [
        row for row in by_database.values() if str(row.get("duty") or "") == "platform_control"
    ]
    if platform_database and len(platform_namespaces) != 1:
        failures.append(
            "entry.namespace_routes must declare exactly one platform administration namespace"
        )
    elif platform_database and str(platform_namespaces[0].get("database") or "") != platform_database:
        failures.append(
            "entry.namespace_routes platform namespace must bind the platform administration database"
        )

    hint = namespace_routes.get("client_database_hint")
    if not isinstance(hint, dict):
        failures.append("entry.namespace_routes.client_database_hint must declare the refusal contract")
        hint = {}
    if hint.get("headers") != [
        "X-Odoo-Database", "X-Odoo-DB", "X-DB", "X-Odoo-DB-Locked",
    ]:
        failures.append("entry.namespace_routes.client_database_hint.headers must name every client hint")
    if str(hint.get("query") or "") != "db":
        failures.append("entry.namespace_routes.client_database_hint.query must be db")
    if str(hint.get("action") or "") != "reject":
        failures.append("entry.namespace_routes.client_database_hint.action must be reject")
    if hint.get("status") != 409:
        failures.append("entry.namespace_routes.client_database_hint.status must be 409")
    if str(hint.get("code") or "") != "NS_DATABASE_HINT_CONFLICT":
        failures.append(
            "entry.namespace_routes.client_database_hint.code must be NS_DATABASE_HINT_CONFLICT"
        )
    unknown = namespace_routes.get("unknown_namespace")
    if not isinstance(unknown, dict):
        failures.append("entry.namespace_routes.unknown_namespace must declare the refusal contract")
        unknown = {}
    if unknown.get("status") != 404:
        failures.append("entry.namespace_routes.unknown_namespace.status must be 404")
    if str(unknown.get("code") or "") != "NS_UNKNOWN_NAMESPACE":
        failures.append("entry.namespace_routes.unknown_namespace.code must be NS_UNKNOWN_NAMESPACE")
    if str(unknown.get("content_type") or "") != "application/json":
        failures.append("entry.namespace_routes.unknown_namespace.content_type must be application/json")
    missing = namespace_routes.get("missing_namespace")
    if not isinstance(missing, dict):
        failures.append("entry.namespace_routes.missing_namespace must declare the refusal contract")
        missing = {}
    if missing.get("status") != 400:
        failures.append("entry.namespace_routes.missing_namespace.status must be 400")
    if str(missing.get("code") or "") != "NS_NAMESPACE_REQUIRED":
        failures.append("entry.namespace_routes.missing_namespace.code must be NS_NAMESPACE_REQUIRED")

    assertions = entry.get("assertions") or {}
    for key in ("one_public_entry", "no_second_public_route",
                "namespace_is_the_only_database_selector",
                "client_database_hints_are_refused",
                "unknown_namespace_is_rejected",
                "never_route_to_an_undeclared_database"):
        if assertions.get(key) is not True:
            failures.append("entry.assertions.%s must be true" % (key,))
    return failures


def declared_duties(declaration, wanted):
    """Return the selected duties; ``all`` selects every declared duty."""
    duties = declaration["duties"]
    names = [duty.get("duty") for duty in duties]
    if len(set(names)) != len(names):
        raise DutyError("DAILY_DUTY_NAME_DUPLICATED")
    if not wanted or wanted == ["all"]:
        return duties
    unknown = sorted(set(wanted) - set(names))
    if unknown:
        raise DutyError("DAILY_DUTY_UNDECLARED:%s" % (",".join(unknown),))
    return [duty for duty in duties if duty["duty"] in wanted]


def validate_declaration(declaration):
    """Every reason the declaration cannot govern a daily database duty."""
    failures = []
    naming = declaration.get("naming") or {}
    database_pattern = naming.get("database") or ""
    role_pattern = naming.get("database_role") or ""
    project_pattern = naming.get("compose_project") or ""
    for label, pattern in (
        ("database", database_pattern), ("database_role", role_pattern),
        ("compose_project", project_pattern),
    ):
        if not pattern:
            failures.append("naming.%s is not declared" % (label,))
        else:
            try:
                re.compile(pattern)
            except re.error as error:
                failures.append("naming.%s is not a regular expression: %s" % (label, error))
    if failures:
        return failures

    admin_database = str(declaration.get("platform_admin_database") or "")
    if not re.fullmatch(database_pattern, admin_database):
        failures.append(
            "declaration platform_admin_database %s breaks the naming convention" % (admin_database,)
        )
    ops_root = str(declaration.get("ops_root") or "")
    if not ops_root.startswith("/") or ops_root.endswith("/"):
        failures.append("declaration ops_root must be one absolute directory path")
    build_env_file = str(declaration.get("frontend_build_env_file") or "")
    if not build_env_file.startswith("/") or build_env_file.endswith("/"):
        failures.append(
            "declaration frontend_build_env_file must be one absolute file path"
        )

    seen = {key: {} for key in (
        "duty", "database", "database_role", "dbfilter", "compose_project",
        "nginx_host_port", "odoo_loopback_port", "cluster_container", "data_volume",
        "backup_namespace", "environment_id",
    )}
    volume_owners = {}
    for duty in declaration["duties"]:
        name = str(duty.get("duty") or "")
        missing = [key for key in DUTY_KEYS if key not in duty]
        if missing:
            failures.append("duty %s: missing keys %s" % (name or "<unnamed>", ",".join(missing)))
            continue
        database = str(duty.get("database") or "")
        role = str(duty.get("database_role") or "")
        cluster = duty.get("cluster") or {}
        custody = duty.get("custody") or {}
        storage = duty.get("storage") or {}
        routing = duty.get("routing") or {}
        stack = duty.get("stack") or {}
        maintenance_role = str(cluster.get("maintenance_role") or "")

        if not re.fullmatch(database_pattern, database):
            failures.append("duty %s: database %s breaks the naming convention" % (name, database))
        compliance = custody.get("role_compliance")
        if compliance == "declared_gap":
            # A declared gap is a historical fact that must be described exactly,
            # not a target name that may be normalised away: the only gap this
            # entry accepts is an application role that is still the cluster
            # bootstrap role, which is what policy section 6 forbids.
            if custody.get("gap_kind") != "shared_bootstrap_role":
                failures.append(
                    "duty %s: a declared role gap must say gap_kind=shared_bootstrap_role" % (name,)
                )
        elif not re.fullmatch(role_pattern, role):
            failures.append("duty %s: database_role %s breaks the naming convention" % (name, role))
        if compliance not in CUSTODY_COMPLIANCE:
            failures.append("duty %s: custody.role_compliance %s is not declared" % (name, compliance))
        elif compliance == "compliant" and role != database + naming.get("database_role_must_be_database_name_suffixed", ""):
            failures.append(
                "duty %s: a compliant application role must be the database name plus %s"
                % (name, naming.get("database_role_must_be_database_name_suffixed", ""))
            )
        if compliance == "declared_gap":
            for key in ("gap_reason", "gap_owner_task"):
                if not str(custody.get(key) or "").strip():
                    failures.append("duty %s: a declared gap needs %s" % (name, key))
        failures.extend(_validate_stack(name, duty, stack, naming, ops_root))
        if not maintenance_role:
            failures.append("duty %s: cluster.maintenance_role is required" % (name,))
        elif compliance == "declared_gap":
            if maintenance_role != role:
                failures.append(
                    "duty %s: gap_kind=shared_bootstrap_role requires the declared application "
                    "role to still be the cluster bootstrap role, otherwise the gap is closed "
                    "and the declaration is stale" % (name,)
                )
        elif maintenance_role == role:
            failures.append(
                "duty %s: the cluster bootstrap role and the application role must differ; "
                "one role cannot both bootstrap the cluster and obey least privilege" % (name,)
            )
        elif not re.fullmatch(naming.get("database_maintenance_role") or "", maintenance_role):
            failures.append(
                "duty %s: cluster.maintenance_role %s breaks the naming convention"
                % (name, maintenance_role)
            )
        if duty.get("dbfilter") != "^%s$" % (database,):
            failures.append("duty %s: dbfilter must be the exact anchored filter of its database" % (name,))
        project = str(cluster.get("compose_project") or "")
        if not re.fullmatch(project_pattern, project):
            failures.append("duty %s: cluster.compose_project %s breaks the naming convention" % (name, project))
        if str(storage.get("compose_project") or "") != project:
            failures.append("duty %s: storage.compose_project must equal cluster.compose_project" % (name,))
        if not str(cluster.get("data_volume") or ""):
            failures.append("duty %s: cluster.data_volume is required" % (name,))
        for key in ("odoo_data_volume", "redis_data_volume", "filestore_scope",
                    "session_namespace", "backup_namespace"):
            if not str(storage.get(key) or ""):
                failures.append("duty %s: storage.%s is required" % (name, key))
        if str(storage.get("filestore_scope") or "") != database:
            failures.append(
                "duty %s: storage.filestore_scope must equal the database so one database has one filestore"
                % (name,)
            )
        if routing.get("list_db") is not False:
            failures.append("duty %s: routing.list_db must be false (database enumeration closed)" % (name,))
        for key in ("nginx_host_port", "odoo_loopback_port"):
            port = routing.get(key)
            if not isinstance(port, int) or not (1 < port < 65536):
                failures.append("duty %s: routing.%s must be a port number" % (name, key))

        failures.extend(_validate_section_11(name, duty))
        failures.extend(_validate_service_face(name, duty))
        failures.extend(_validate_scope(name, duty, compliance))
        failures.extend(_validate_credential_source(name, duty, ops_root))
        failures.extend(_validate_admin_credential(name, duty))

        for key, value in (
            ("duty", name), ("database", database), ("database_role", role),
            ("dbfilter", duty.get("dbfilter")), ("compose_project", project),
            ("nginx_host_port", routing.get("nginx_host_port")),
            ("odoo_loopback_port", routing.get("odoo_loopback_port")),
            ("cluster_container", cluster.get("container")),
            ("data_volume", cluster.get("data_volume")),
            ("backup_namespace", storage.get("backup_namespace")),
            ("environment_id", duty.get("environment_id")),
        ):
            owner = seen[key].get(value)
            if owner is not None and owner != name:
                failures.append(
                    "duties %s and %s share %s=%s" % (owner, name, key, value)
                )
            seen[key][value] = name
        container = str(cluster.get("container") or "")
        volume = str(cluster.get("data_volume") or "")
        if volume and container:
            volume_owners.setdefault(volume, set()).add(container)
    for volume, owners in sorted(volume_owners.items()):
        if len(owners) > 1:
            failures.append(
                "cluster data volume %s is declared by %s; one data directory has one writer"
                % (volume, ",".join(sorted(owners)))
            )
    return failures


def validate_stack_surface(compose_text, env_template):
    """Every compose variable must be resolved by the duty env, or fail closed.

    A compose reference without a default and without an env key is a stack that
    would render an empty value -- the exact shape that lets one instance come up
    against another duty's database or volume.

    The converse is checked too: an env key that neither the stack hands to a
    container nor the host entry reads back is a declared value nothing consumes.
    That is how the 2026-10-16 incident happened -- the env file announced the
    runtime environment, the compose file never forwarded it, and the omission
    surfaced only as a route that answered 500.
    """
    failures = []
    referenced = re.findall(r"\$\{([A-Z0-9_]+)(:?-[^}]*)?\}", compose_text)
    required = {name for name, default in referenced if not default}
    defined = set(re.findall(r"^([A-Z0-9_]+)=", env_template, re.MULTILINE))
    defined |= set(re.findall(r"@([A-Z0-9_]+)@", env_template))
    unresolved = sorted(required - defined)
    if unresolved:
        failures.append("compose variables without a duty env key: %s" % (",".join(unresolved),))
    unused = sorted(defined - {name for name, _ in referenced})
    unconsumed = sorted(set(unused) - set(ENV_READBACK_KEYS))
    if unconsumed:
        failures.append(
            "duty env keys neither the stack nor the host entry reads: %s"
            % (",".join(unconsumed),)
        )
    return failures, unused


def _validate_stack(name, duty, stack, naming, ops_root):
    """The duty stack is a declaration, so an incomplete one never renders."""
    failures = []
    # A missing key is a stop, but an intentionally empty list is not missing:
    # "this duty installs no module" and "this duty forgot to say" must not
    # collapse into the same shape, or an omission would read as a decision.
    missing = []
    for key in STACK_KEYS:
        if key not in stack:
            missing.append(key)
        elif not isinstance(stack[key], list) and not str(stack[key] or "").strip():
            missing.append(key)
    if missing:
        failures.append("duty %s: stack is incomplete, missing %s" % (name, ",".join(missing)))
        return failures
    for key in ("compose_file", "env_template"):
        value = str(stack[key])
        if value.startswith("/") or ".." in Path(value).parts:
            failures.append("duty %s: stack.%s must be a repository-relative path" % (name, key))
    for key in ("product_root", "frontend_dist_dir", "demo_addons_root", "customer_addons_root"):
        if not str(stack[key]).startswith("/"):
            failures.append("duty %s: stack.%s must be an absolute host path" % (name, key))
    if stack["product_root"].rstrip("/") != str(ops_root).rstrip("/") and not str(
        stack["product_root"]
    ).startswith("/opt/projects/"):
        failures.append("duty %s: stack.product_root is outside the governed /opt/projects root" % (name,))
    if str(stack["frontend_dist_dir"]).startswith(str(stack["product_root"]) + "/") is False:
        failures.append("duty %s: stack.frontend_dist_dir must live under stack.product_root" % (name,))
    # ``demo`` is the one extra runtime environment this entry accepts, and only
    # for a duty that *declares* the demo data purpose. It is not a relaxation of
    # the non-production rule: the demo module's own guard reads
    # ``SC_ENVIRONMENT`` and only seeds when it says demo, so a duty that
    # declared its purpose as demo and its environment as dev could not run the
    # formal demo chain at all. A non-demo duty stays refused.
    runtime_env = str(stack["runtime_env"])
    allowed_runtime_envs = ("dev", "test")
    if duty.get("data_purpose") == DEMO_PURPOSE:
        allowed_runtime_envs += (DEMO_PURPOSE,)
    if runtime_env not in allowed_runtime_envs:
        failures.append("duty %s: stack.runtime_env must be a non-production runtime env%s" % (
            name,
            " (demo is accepted only for a duty that declares data_purpose=demo)"
            if runtime_env == DEMO_PURPOSE else "",
        ))
    services = stack.get("services")
    if not isinstance(services, list) or not services:
        failures.append("duty %s: stack.services must be a non-empty list of service names" % (name,))
    else:
        unknown = [item for item in services if item not in SERVICE_NAMES]
        if unknown:
            failures.append(
                "duty %s: stack.services names undeclared services %s" % (name, ",".join(map(str, unknown)))
            )
        if len(set(map(str, services))) != len(services):
            failures.append("duty %s: stack.services must be unique" % (name,))
        if "db" not in services:
            failures.append("duty %s: stack.services must include the duty cluster 'db'" % (name,))
    modules = stack.get("modules")
    if not isinstance(modules, list):
        failures.append("duty %s: stack.modules must be a list of module names" % (name,))
    else:
        malformed = [item for item in modules if not MODULE_NAME.fullmatch(str(item))]
        if malformed:
            failures.append(
                "duty %s: stack.modules names invalid modules %s" % (name, ",".join(map(str, malformed)))
            )
        if len(set(map(str, modules))) != len(modules):
            failures.append("duty %s: stack.modules must be unique" % (name,))
    return failures


def _validate_service_face(name, duty):
    """The declared service face must be a shape this entry can prove.

    ``service_face`` is not a rendering preference: it is the difference between
    "this duty is not built yet", "this duty is served exactly as declared" and
    "this duty deliberately owns only its cluster". Leaving it out would let a
    stopped application read as a finished build, and would let the entry bring
    up an application nobody declared.
    """
    failures = []
    custody = duty.get("custody") or {}
    stack = duty.get("stack") or {}
    face = custody.get("service_face")
    services = stack.get("services") if isinstance(stack.get("services"), list) else []
    modules = stack.get("modules") if isinstance(stack.get("modules"), list) else []
    reason = str(custody.get("service_face_reason") or "").strip()
    if face not in SERVICE_FACES:
        failures.append(
            "duty %s: custody.service_face must be one of %s" % (name, ",".join(SERVICE_FACES))
        )
        return failures
    if face == "cluster_only":
        if services != ["db"] or modules:
            failures.append(
                "duty %s: a cluster_only face declares exactly ['db'] and no module; the "
                "application face belongs to its own governed step" % (name,)
            )
        if not reason:
            failures.append(
                "duty %s: a cluster_only face must say why in service_face_reason" % (name,)
            )
    else:
        if "odoo" not in services:
            failures.append("duty %s: a %s face must declare the odoo service" % (name, face))
        if reason:
            failures.append(
                "duty %s: service_face_reason describes a cluster_only face and is not declared here"
                % (name,)
            )
        if (face in ("to_be_initialized", "initialized")
                and not custody.get("database_present")
                and custody.get("role_compliance") != "to_be_created"):
            # A duty that is still ``to_be_created`` is by definition not present
            # yet: its database does not exist, and the face it declares is the
            # face it will become once the entry creates it. Declaring
            # ``database_present: true`` to satisfy this check would make the
            # declaration state a fact that is false at review time.
            failures.append(
                "duty %s: a %s face needs its database present first, otherwise the declaration "
                "promises a face its cluster cannot carry" % (name, face)
            )
    if duty.get("data_purpose") == "platform_control" and face != "cluster_only":
        if CONTROL_MINIMUM_MODULE not in modules:
            failures.append(
                "duty %s: the platform control face installs the kernel, so stack.modules must "
                "declare %s" % (name, CONTROL_MINIMUM_MODULE)
            )
        industry = [item for item in modules if str(item).startswith(INDUSTRY_MODULE_PREFIX)]
        if industry:
            failures.append(
                "duty %s: the platform control face may not install the industry product line (%s)"
                % (name, ",".join(map(str, industry)))
            )
    return failures


def _validate_section_11(name, duty):
    failures = []
    table = duty.get("section_11") or {}
    missing = [key for key in SECTION_11_KEYS if key not in table]
    if missing:
        failures.append("duty %s: section 11 is incomplete, missing %s" % (name, ",".join(missing)))
        return failures
    if table["TARGET_DATABASE_ROLE"] not in DATABASE_ROLES:
        failures.append("duty %s: section 11 TARGET_DATABASE_ROLE %s is unknown" % (name, table["TARGET_DATABASE_ROLE"]))
    if table["TARGET_ENVIRONMENT_ID"] != duty.get("environment_id"):
        failures.append("duty %s: section 11 TARGET_ENVIRONMENT_ID must equal environment_id" % (name,))
    tenant = table["TARGET_TENANT_ID"]
    if tenant is not None and tenant != (duty.get("tenant_key") or None):
        failures.append("duty %s: section 11 TARGET_TENANT_ID must equal tenant_key" % (name,))
    for key in ("EXACT_DATABASE_FILTER_CONFIRMED", "FILESTORE_IDENTITY_CONFIRMED"):
        if table[key] is not True:
            failures.append("duty %s: section 11 %s must be confirmed true before a write" % (name, key))
    if table["IS_INDUSTRY_CATALOG_DATABASE"]:
        failures.append("duty %s: no industry catalog duty is authorized on this host" % (name,))
    if table["IS_ISOLATED_REHEARSAL_DATABASE"]:
        failures.append("duty %s: a rehearsal database is not a duty of this host" % (name,))
    expected_control = duty.get("data_purpose") == "platform_control"
    if table["IS_PLATFORM_CONTROL_DATABASE"] is not expected_control:
        failures.append("duty %s: section 11 platform-control flag contradicts data_purpose" % (name,))
    expected_tenant = duty.get("data_purpose") == "customer"
    if table["IS_CUSTOMER_TENANT_DATABASE"] is not expected_tenant:
        failures.append("duty %s: section 11 customer-tenant flag contradicts data_purpose" % (name,))
    if table["CUSTOMER_BUSINESS_DATA_ALLOWED"] is not expected_tenant:
        failures.append("duty %s: section 11 customer business data must follow the customer duty" % (name,))
    if table["IS_PLATFORM_CONTROL_DATABASE"] and table["FIXTURE_ALLOWED"]:
        failures.append("duty %s: the platform control duty never carries fixture data" % (name,))
    if table["IS_PLATFORM_CONTROL_DATABASE"] and duty.get("tenant_key"):
        failures.append("duty %s: the platform control duty is not a tenant data space" % (name,))
    return failures


def _validate_scope(name, duty, compliance):
    """The owner ruling covers the daily host; nothing here may claim production."""
    failures = []
    purpose = duty.get("data_purpose")
    if purpose not in ("platform_control", "demo", "test", "customer"):
        failures.append("duty %s: data_purpose %s is not declared" % (name, purpose))
    failures.extend(validate_demo_seed(name, duty))
    failures.extend(validate_acceptance_fixture(name, duty))
    table = duty.get("section_11") or {}
    if purpose == "platform_control" and not table.get("IS_PLATFORM_CONTROL_DATABASE"):
        failures.append("duty %s: a platform control duty must say so in section 11" % (name,))
    if duty.get("environment_id", "").startswith("production"):
        failures.append("duty %s: this entry is not authorized to build a production environment" % (name,))
    if compliance == "to_be_created" and table.get("CUSTOMER_BUSINESS_DATA_ALLOWED"):
        # Creating an empty customer database is authorized; loading customer
        # data into it belongs to the user module, not to this entry.
        pass
    return failures


def validate_demo_seed(name, duty):
    """Failures of a duty's declared demo-seed carrier, as one list."""
    failures = []
    purpose = duty.get("data_purpose")
    seed = duty.get("demo_seed")
    if isinstance(seed, dict) and seed and purpose != DEMO_PURPOSE:
        failures.append(
            "duty %s: only a duty that declares data_purpose=demo may declare demo_seed" % (name,)
        )
        return failures
    if purpose != DEMO_PURPOSE:
        return failures
    if not isinstance(seed, dict) or not seed:
        failures.append(
            "duty %s: a demo duty must name its demo-seed carrier and profile; the entry never "
            "defaults a demo step list of its own" % (name,)
        )
        return failures
    carrier = str(seed.get("carrier") or "")
    if carrier != DEMO_SEED_CARRIER:
        failures.append(
            "duty %s: demo_seed.carrier %s is not the product's own demo-data carrier (%s)"
            % (name, carrier or "<unset>", DEMO_SEED_CARRIER)
        )
    profile = str(seed.get("profile") or "")
    if not re.fullmatch(r"[a-z][a-z0-9_]*", profile):
        failures.append("duty %s: demo_seed.profile %s is not a safe profile name" % (name, profile or "<unset>"))
    stages = seed.get("stages")
    if (not isinstance(stages, list) or not stages
            or any(not isinstance(item, str) for item in stages)):
        failures.append(
            "duty %s: demo_seed.stages must name the product chain stages, in order; the entry "
            "never runs a chain the declaration does not name" % (name,)
        )
    else:
        unknown = [item for item in stages if item not in DEMO_SEED_STAGES]
        if unknown:
            failures.append(
                "duty %s: demo_seed.stages names unknown stage(s) %s; known stages are %s"
                % (name, ", ".join(unknown), ", ".join(DEMO_SEED_STAGES))
            )
        if len(set(stages)) != len(stages):
            failures.append("duty %s: demo_seed.stages repeats a stage" % (name,))
        if DEMO_SEED_PROFILE_STAGE not in stages:
            failures.append(
                "duty %s: demo_seed.stages never runs the declared profile %s; a stage list "
                "without %s would seed a partial carrier"
                % (name, profile or "<unset>", DEMO_SEED_PROFILE_STAGE)
            )
    for key in ("authority", "reason"):
        if not str(seed.get(key) or "").strip():
            failures.append("duty %s: demo_seed.%s is required" % (name, key))
    return failures


def validate_acceptance_fixture(name, duty):
    """Failures of a duty's declared acceptance carrier, as one list.

    The acceptance carrier is deliberately *not* the demo seed carrier.  Demo
    data is produced by the product's demo chain; the acceptance fixture only
    materialises the deterministic identities the readonly contract probe
    measures.  Declaring it here keeps a rebuild from silently losing the
    module, while keeping the two data purposes separate.
    """

    failures = []
    fixture = duty.get("acceptance_fixture")
    if fixture is None:
        return failures
    if not isinstance(fixture, dict) or not fixture:
        failures.append("duty %s: acceptance_fixture must be a non-empty object" % (name,))
        return failures
    carrier = str(fixture.get("carrier") or "")
    modules = [str(item) for item in ((duty.get("stack") or {}).get("modules") or [])]
    if not MODULE_NAME.fullmatch(carrier):
        failures.append(
            "duty %s: acceptance_fixture.carrier %s is not a module name" % (name, carrier or "<unset>")
        )
    elif carrier not in modules:
        failures.append(
            "duty %s: acceptance_fixture.carrier %s must be declared in stack.modules so a "
            "rebuild installs it" % (name, carrier)
        )
    for key in ("scope", "purpose", "password_env", "ensure_entrypoint"):
        if not str(fixture.get(key) or "").strip():
            failures.append("duty %s: acceptance_fixture.%s is required" % (name, key))
    required = fixture.get("required_xmlids")
    if not isinstance(required, list) or not required:
        failures.append("duty %s: acceptance_fixture.required_xmlids must be a non-empty list" % (name,))
    else:
        malformed = [
            item
            for item in required
            if not isinstance(item, str) or not item.startswith(carrier + ".")
        ]
        if malformed:
            failures.append(
                "duty %s: acceptance_fixture.required_xmlids must belong to %s: %s"
                % (name, carrier, ",".join(map(str, malformed)))
            )
        if len(set(required)) != len(required):
            failures.append("duty %s: acceptance_fixture.required_xmlids repeats an identity" % (name,))
    return failures


def _validate_credential_source(name, duty, ops_root):
    """A duty that adopts an existing cluster must name who owns its credential.

    The 2026-10-16 demo failure was not a wrong stack definition: the declaration
    named a cluster that already existed, and the entry minted a *fresh*
    application secret for the role already living inside that cluster's data
    volume. The rendered environment then asked the application to authenticate
    with a password its own database rejects, and every readback but the
    application reported the duty healthy. Two rules make that shape
    unreachable: an existing shared-bootstrap role can only be adopted, and an
    adopted credential is named by the declaration rather than generated.
    """
    failures = []
    custody = duty.get("custody") or {}
    shared_bootstrap = (
        custody.get("role_compliance") == "declared_gap"
        and custody.get("gap_kind") == "shared_bootstrap_role"
    )
    source = duty.get("credential_source")
    if source is None:
        if shared_bootstrap:
            failures.append(
                "duty %s: an application role that is still the cluster bootstrap role already "
                "exists inside the data volume, so this entry can only adopt its credential; "
                "declare credential_source instead of letting a generated secret be rendered"
                % (name,)
            )
        return failures
    if custody.get("role_compliance") == "to_be_created":
        failures.append(
            "duty %s: a duty that is still to be created owns the credential it creates; "
            "credential_source only describes a cluster that already exists" % (name,)
        )
    if not isinstance(source, dict):
        failures.append("duty %s: credential_source must be an object" % (name,))
        return failures
    unknown = sorted(set(source) - set(CREDENTIAL_SOURCE_KEYS))
    if unknown:
        failures.append(
            "duty %s: credential_source names unknown keys %s" % (name, ",".join(unknown))
        )
    env_file = str(source.get("env_file") or "")
    if not env_file.startswith("/") or env_file.endswith("/"):
        failures.append(
            "duty %s: credential_source.env_file must be one absolute file path" % (name,)
        )
    else:
        resolved = os.path.normpath(env_file)
        for boundary, label in (
            (os.path.normpath(str(ops_root)), "the governed duty namespace"),
            (str(ROOT), "this repository checkout"),
        ):
            if resolved == boundary or resolved.startswith(boundary + os.sep):
                failures.append(
                    "duty %s: credential_source.env_file must live outside %s, so the credential "
                    "this duty adopts is not one a duty render or this checkout writes"
                    % (name, label)
                )
    key = str(source.get("key") or "")
    if not key:
        failures.append("duty %s: credential_source.key is required" % (name,))
    elif key not in SECRET_KEYS:
        failures.append(
            "duty %s: credential_source.key %s is not duty secret material" % (name, key)
        )
    for field in ("reason", "owning_task"):
        if not str(source.get(field) or "").strip():
            failures.append("duty %s: credential_source needs %s" % (name, field))
    return failures


def _validate_admin_credential(name, duty):
    """A declared platform administrator credential is a platform mechanism.

    Only the platform control duty may carry one: a business duty's users are
    tenant data, so a credential declared on it would be a second, competing
    authentication authority.  The login and the credential key are validated
    here with the same shape the reconcile entry enforces, so a declaration that
    validates at plan time cannot fail only at the first write.
    """
    failures = []
    declaration = duty.get(ADMIN_CREDENTIAL_KEY)
    if declaration is None:
        return failures
    if not isinstance(declaration, dict) or not declaration:
        return ["duty %s: %s must be a non-empty object" % (name, ADMIN_CREDENTIAL_KEY)]
    missing = [field for field in ADMIN_CREDENTIAL_FIELDS
               if not str(declaration.get(field) or "").strip()]
    if missing:
        failures.append("duty %s: %s.%s is required"
                        % (name, ADMIN_CREDENTIAL_KEY, ",".join(missing)))
    login = str(declaration.get("login") or "")
    if login and not ADMIN_LOGIN_PATTERN.fullmatch(login):
        failures.append("duty %s: %s.login is not a plain login"
                        % (name, ADMIN_CREDENTIAL_KEY))
    key = str(declaration.get("password_env") or "")
    if key and not ADMIN_ENV_KEY_PATTERN.fullmatch(key):
        failures.append("duty %s: %s.password_env is not a governed environment key"
                        % (name, ADMIN_CREDENTIAL_KEY))
    elif key and key in SECRET_KEYS + DEMO_SECRET_KEYS:
        failures.append(
            "duty %s: %s.password_env %s is generated duty secret material and cannot also "
            "carry the declared administrator credential"
            % (name, ADMIN_CREDENTIAL_KEY, key)
        )
    if duty.get("data_purpose") != PLATFORM_CONTROL_PURPOSE:
        failures.append(
            "duty %s: %s belongs to the %s duty only; a %s duty cannot declare a platform "
            "administrator credential"
            % (name, ADMIN_CREDENTIAL_KEY, PLATFORM_CONTROL_PURPOSE,
               duty.get("data_purpose") or "<unset>")
        )
    return failures


# ----------------------------------------------------------------------
# remote carrier
# ----------------------------------------------------------------------
def run(command, *, input_bytes=None):
    return subprocess.run(
        command, cwd=ROOT, input=input_bytes,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )


def ssh(ssh_host, remote_command, *, input_bytes=None):
    return run(
        [
            "ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4",
            ssh_host, remote_command,
        ],
        input_bytes=input_bytes,
    )


def decode(result):
    return (result.stdout + result.stderr).decode("utf-8", "replace")


def marker_payload(output):
    for line in reversed(output.splitlines()):
        if line.startswith(MARKER):
            try:
                return json.loads(line[len(MARKER):])
            except ValueError:
                return None
    return None


def entry_namespace_alias_pattern(entry):
    """Return the rendered nginx whitelist for declared path aliases.

    ``map $sc_path_ns`` only extracts the shape of a tenant prefix.  The second
    map must consult this list before any route is served, otherwise a
    well-formed but undeclared alias falls through to the SPA shell.  Aliases
    are escaped because they are interpolated into an nginx regex.
    """

    namespace_routes = (entry or {}).get("namespace_routes") or {}
    aliases = []
    for row in namespace_routes.get("namespaces") or []:
        alias = str((row or {}).get("alias") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", alias):
            raise RuntimeError("DAILY_ENTRY_NAMESPACE_ALIAS_INVALID:%s" % (alias or "<empty>",))
        aliases.append(re.escape(alias))
    if not aliases:
        raise RuntimeError("DAILY_ENTRY_NAMESPACE_ALIASES_EMPTY")
    return "|".join(sorted(set(aliases)))


def local_route_map(alias, audience):
    """Render one private duty's fail-closed map.

    A customer duty must never forward a tenant prefix back to the serving
    entry. It knows exactly its own active alias and sends that alias to its
    own Odoo process. The serving duty consumes the complete generated map
    instead.
    """

    rendered_alias = json.dumps(alias, ensure_ascii=True)
    lines = [
        "# Generated private duty route map; do not edit.",
        "map $uri $sc_path_ns {",
        "  ~^/t/([a-z0-9][a-z0-9-]*)(/|$)  $1;",
        "  ~^/platform-admin(/|$)          platform;",
        '  default                         "";',
        "}",
        "",
        "map $sc_path_ns $sc_declared_ns {",
        '  default "";',
        f"  {rendered_alias} {rendered_alias};",
        "}",
        "",
        "map $sc_path_ns $sc_proxy_upstream {",
        '  default "";',
        f'  {rendered_alias} "odoo:8069";',
        "}",
        "",
        "map $sc_path_ns $sc_ns_audience {",
        "  default tenant;",
        f"  {rendered_alias} {json.dumps(audience)};",
        "}",
        "",
    ]
    return "\n".join(lines)


def route_version_for_entry(entry):
    return "daily-" + hashlib.sha256(
        json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]


def runtime_route_maps(entry, declaration):
    """Build one public map and one private map per duty from the entry routes."""

    duties = {
        str(duty.get("duty") or ""): duty
        for duty in declaration.get("duties") or []
        if isinstance(duty, dict)
    }
    route_by_database = {
        str(route.get("database") or ""): route
        for route in entry.get("routes") or []
        if isinstance(route, dict)
    }
    serving = str((entry.get("public_entry") or {}).get("serving_duty") or "")
    control_namespaces = []
    bindings = []
    namespace_by_duty = {}
    for row in (entry.get("namespace_routes") or {}).get("namespaces") or []:
        duty_name = str(row.get("duty") or "")
        duty = duties.get(duty_name)
        if duty is None:
            raise RuntimeError("DAILY_ROUTE_NAMESPACE_UNDECLARED_DUTY:%s" % duty_name)
        database = str(row.get("database") or duty.get("database") or "")
        route = route_by_database.get(database)
        if route is None:
            raise RuntimeError("DAILY_ROUTE_NAMESPACE_WITHOUT_ROUTE:%s" % duty_name)
        audience = str(
            row.get("audience")
            or ("platform-admin" if duty.get("data_purpose") == PLATFORM_CONTROL_PURPOSE else "tenant")
        )
        tenant_key = str(row.get("tenant_key") or duty.get("tenant_key") or "")
        namespace = {
            "namespace_id": str(row.get("namespace_id") or ""),
            "alias": str(row.get("alias") or ""),
            "alias_kind": str(row.get("alias_kind") or "path"),
            "audience": audience,
            "lifecycle_state": str(row.get("lifecycle_state") or "active"),
            "duty_key": duty_name,
            "tenant_key": tenant_key,
        }
        control_namespaces.append(namespace)
        if namespace["lifecycle_state"] != "active":
            continue
        bindings.append({
            "duty_key": duty_name,
            "upstream": str(route.get("upstream") or ""),
            "tenant_id": tenant_key,
        })
        namespace_by_duty[duty_name] = namespace
    environment_id = "daily"
    route_version = route_version_for_entry(entry)
    manifest = route_manifest.compose_manifest(
        {
            "schema_version": route_manifest.NAMESPACE_SCHEMA_VERSION,
            "environment_id": environment_id,
            "namespaces": control_namespaces,
        },
        {
            "schema_version": route_manifest.BINDING_SCHEMA_VERSION,
            "environment_id": environment_id,
            "bindings": bindings,
        },
        environment_id=environment_id,
        route_version=route_version,
    )
    public_map = route_manifest.render_nginx_maps(manifest)
    maps = {}
    for duty_name, duty in duties.items():
        if duty_name == serving:
            maps[duty_name] = public_map
            continue
        namespace = namespace_by_duty.get(duty_name)
        if namespace is None:
            maps[duty_name] = (
                "# Generated private duty route map; no active namespace.\n"
                "map $uri $sc_path_ns {\n"
                "  ~^/t/([a-z0-9][a-z0-9-]*)(/|$)  $1;\n"
                "  ~^/platform-admin(/|$)          platform;\n"
                '  default                         "";\n'
                "}\n"
                "map $sc_path_ns $sc_declared_ns { default \"\"; }\n"
                "map $sc_path_ns $sc_proxy_upstream { default \"\"; }\n"
                "map $sc_path_ns $sc_ns_audience { default tenant; }\n"
            )
        else:
            maps[duty_name] = local_route_map(
                namespace["alias"],
                namespace["audience"],
            )
    return {
        "environment_id": environment_id,
        "route_version": route_version,
        "route_checksum": route_manifest.checksum(manifest),
        "public_aliases": sorted(entry["alias"] for entry in manifest["entries"]),
        "maps": maps,
    }


def declared_bind_host(duty, service, serving_duty):
    """Resolve one bind host and fail closed on a non-loopback internal face."""

    routing = duty.get("routing") or {}
    key = "nginx_bind_host" if service == "nginx" else "odoo_bind_host"
    host = str(routing.get(key) or "")
    if not ENTRY_BIND_HOST.fullmatch(host):
        raise RuntimeError(
            "DAILY_DUTY_BIND_HOST_INVALID:%s:%s" % (duty.get("duty") or "<unset>", key)
        )
    public = service == "nginx" and duty.get("duty") == serving_duty
    if public and host != "0.0.0.0":
        raise RuntimeError(
            "DAILY_DUTY_PUBLIC_BIND_HOST_INVALID:%s:%s" % (duty.get("duty"), host)
        )
    if not public and host != "127.0.0.1":
        raise RuntimeError(
            "DAILY_DUTY_INTERNAL_BIND_HOST_INVALID:%s:%s" % (duty.get("duty"), host)
        )
    return host


REMOTE_PROGRAM = r'''
import fcntl
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time

MARKER = __MARKER__
PAYLOAD = json.loads(__PAYLOAD_JSON__)
MODE = PAYLOAD["mode"]
PHASE = PAYLOAD["phase"]
OPS_ROOT = PAYLOAD["ops_root"]
STACK = PAYLOAD["stack"]
ENV_TEMPLATE = PAYLOAD["env_template"]
DATA_DESTINATION = PAYLOAD["data_destination"]
PSQL_READBACK = __PSQL_READBACK__
BASE_MODULE = "base"
#: Each entrypoint run opens with the render line, so the *current* startup's
#: statements are whatever follows its last occurrence in the log.
ENTRYPOINT_RENDER_MARKER = "[entrypoint] render odoo.conf"
ENTRYPOINT_SERVER_MARKER = "[entrypoint] start odoo"
ENTRYPOINT_BOOTSTRAP_FAILURE_MARKER = "base bootstrap returned non-zero"
PLACEHOLDER = re.compile(r"@[A-Z0-9_]+@")
ENTRY_BIND_HOST = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3}){3}$")
SECRET_KEYS = (
    "DB_PASSWORD", "DB_MAINTENANCE_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET",
    "SC_BOOTSTRAP_SECRET",
)
PLATFORM_CONTROL_PURPOSE = "platform_control"
ADMIN_CREDENTIAL_KEY = "admin_credential"
ADMIN_CREDENTIAL_FIELDS = ("login", "password_env", "purpose")
ADMIN_LOGIN_PATTERN = re.compile(r"^[A-Za-z0-9_.@+-]{1,128}$")
ADMIN_ENV_KEY_PATTERN = re.compile(r"^SC_[A-Z0-9_]{1,64}$")
ENV_READBACK_KEYS = (
    "DUTY_NAME", "COMPOSE_PROJECT_NAME", "DB_NAME", "DB_USER", "DB_MAINTENANCE_USER",
    "DB_DATA", "REDIS_DATA", "ODOO_DATA", "ODOO_DBFILTER", "ODOO_PORT", "NGINX_PORT",
    "LIST_DB", "SC_ALLOW_DEMO_DATA", "FRONTEND_BUILD_SHA256",
)
APPLICATION_ENVIRONMENT_KEYS = ("ENV", "SC_ENVIRONMENT")
#: Mirrored from the host entry: the identity the application publishes for what
#: it serves, and the shape of the artifact fingerprint it is judged against.
APPLICATION_IDENTITY_KEYS = ("SC_SOURCE_REVISION", "FRONTEND_BUILD_SHA256")
FRONTEND_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
INDUSTRY_MODULE_PREFIX = "smart_construction_"
#: The demo-data switches, mirrored from the host entry so the rendered stack
#: and the readback that proves it cannot drift apart.
DEMO_PURPOSE = "demo"
DEMO_SECRET_KEYS = ("SC_DEMO_USER_PASSWORD",)
DEMO_ALLOWED_LITERAL = "1"
DEMO_FORBIDDEN_LITERAL = "0"
DEMO_PASSWORD_ABSENT_LITERAL = ""
#: The product module that owns demo data, mirrored from the host entry. A duty
#: whose ``demo_seed`` names another carrier is refused rather than seeded by an
#: entry that picked a lane of its own.
DEMO_SEED_CARRIER = "smart_construction_demo"
#: The declared chain's stage vocabulary, mirrored from the host entry so a
#: declaration the host accepted runs here as the same chain or not at all.
DEMO_SEED_STAGES = ("release_seed", "profile")
DEMO_SEED_PROFILE_STAGE = "profile"
#: A demo seed creates business rows through the product's own chain, so it is
#: bounded like the module installs above rather than like a status readback.
SEED_TIMEOUT = 7200

__BASE_BOOTSTRAP_PLAN__
__DEMO_SEED_PROGRAM__
__REFRESH_REFUSAL__
__UPGRADE_REFUSAL__
__RECREATE_REFUSAL__
__RESET_REFUSAL__
def recreate_database(duty, *, source_present=True):
    """Drop and recreate one demo duty's database from the declaration.

    The drop is the only operation no other phase performs, so it is bound to a
    verified recovery point by the caller and to the declared carrier here. The
    database is recreated through the same ``create_database`` path the
    ``database`` phase uses, which reproduces the owner, the application role
    and the public-schema privilege from the declaration instead of leaving a
    database nobody declared. Restarting the application afterwards hands the
    fresh database's base bootstrap back to the container entrypoint, exactly as
    a first initialization does.
    """
    container = duty["cluster"]["container"]
    password = read_env_file(credentials_path(duty)).get("DB_PASSWORD", "")
    if not password:
        return {"error": "the governed credential material is missing; run the stack phase"}
    quoted = '"' + duty["database"].replace('"', '""') + '"'
    entry = {
        "container": container,
        "database": duty["database"],
    }
    if source_present:
        dropped = run(
            ["docker", "exec", "-i", container, "psql", "-U",
             duty["cluster"]["maintenance_role"], "-d", "postgres",
             "-v", "ON_ERROR_STOP=1", "-Atc",
             "DROP DATABASE IF EXISTS %s WITH (FORCE)" % (quoted,)],
            timeout=300,
        )
        entry["drop_returncode"] = dropped.returncode
        entry["drop_error"] = (dropped.stderr or dropped.stdout or "").strip()[:300]
        if dropped.returncode:
            return entry
    entry["create"] = create_database(container, duty, password)
    failed = [step for step in entry["create"] if step.get("returncode")]
    if failed:
        entry["error"] = "the recreated database could not be prepared: %s" % (
            failed[0].get("error") or failed[0].get("statement") or "unknown",)
    return entry


__PRUNE_SUPERSEDED_STACKS__

report = {"mode": MODE, "phase": PHASE, "writes": False, "duties": []}


def run(command, **kwargs):
    kwargs.setdefault("timeout", 300)
    return subprocess.run(command, capture_output=True, text=True, check=False, **kwargs)


def inspect(names):
    if not names:
        return []
    result = run(["docker", "inspect", *names])
    if result.returncode:
        return []
    return json.loads(result.stdout or "[]")


def cluster_facts(container, duty):
    facts = {"present": False, "running": False, "system_identifier": "",
             "data_volume_owner": "", "project": "", "config_files": "", "error": ""}
    entries = inspect([container])
    if not entries:
        return facts
    entry = entries[0]
    facts["present"] = True
    facts["running"] = bool((entry.get("State") or {}).get("Running"))
    labels = (entry.get("Config") or {}).get("Labels") or {}
    facts["project"] = labels.get("com.docker.compose.project") or ""
    facts["config_files"] = labels.get("com.docker.compose.project.config_files") or ""
    for mount in entry.get("Mounts") or []:
        if mount.get("Destination") == DATA_DESTINATION and mount.get("Name"):
            facts["data_volume_owner"] = mount["Name"]
    if not facts["running"]:
        return facts
    role = duty["cluster"]["maintenance_role"]
    query = run(["docker", "exec", container, "psql", "-U", role, "-d", "postgres",
                 *PSQL_READBACK, "--command",
                 "SELECT system_identifier FROM pg_control_system()"])
    if query.returncode:
        facts["error"] = (query.stderr or query.stdout or "").strip()[:300]
    else:
        facts["system_identifier"] = query.stdout.strip()
    return facts


def database_facts(container, duty):
    facts = {"database_present": False, "database_owner": "", "allow_connections": None,
             "role_present": False, "role_superuser": None, "role_createdb": None,
             "role_createrole": None, "role_canlogin": None, "public_connects": None,
             "database_role_connects": None, "public_schema_create": None,
             "public_schema_create_error": "", "error": ""}
    name = duty["database"]
    role = duty["database_role"]
    maintenance_role = duty["cluster"]["maintenance_role"]
    statement = (
        "SELECT coalesce((SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = %(name)s), ''),"
        " coalesce((SELECT datallowconn::text FROM pg_database WHERE datname = %(name)s), ''),"
        " coalesce((SELECT rolsuper::text FROM pg_roles WHERE rolname = %(role)s), ''),"
        " coalesce((SELECT rolcreatedb::text FROM pg_roles WHERE rolname = %(role)s), ''),"
        " coalesce((SELECT rolcreaterole::text FROM pg_roles WHERE rolname = %(role)s), ''),"
        " coalesce((SELECT rolcanlogin::text FROM pg_roles WHERE rolname = %(role)s), ''),"
        " coalesce((SELECT has_database_privilege('public', oid, 'CONNECT')::text"
        " FROM pg_database WHERE datname = %(name)s), ''),"
        " coalesce((SELECT has_database_privilege(roles.oid, databases.oid, 'CONNECT')::text"
        " FROM pg_database databases, pg_roles roles WHERE databases.datname = %(name)s"
        " AND roles.rolname = %(role)s), '')"
    ) % {"name": "'" + name.replace("'", "''") + "'", "role": "'" + role.replace("'", "''") + "'"}
    query = run(["docker", "exec", container, "psql", "-U", maintenance_role, "-d", "postgres",
                 *PSQL_READBACK, "--command", statement])
    if query.returncode:
        facts["error"] = (query.stderr or query.stdout or "").strip()[:300]
        return facts
    row = (query.stdout.strip().splitlines() or [""])[0].split("|")
    if len(row) != 8:
        facts["error"] = "unexpected catalog readback shape"
        return facts
    (owner, allow, superuser, createdb, createrole, canlogin, public_connects, role_connects) = row
    facts.update({
        "database_owner": owner,
        "allow_connections": None if allow == "" else allow == "true",
        "role_present": superuser != "",
        "role_superuser": None if superuser == "" else superuser == "true",
        "role_createdb": None if createdb == "" else createdb == "true",
        "role_createrole": None if createrole == "" else createrole == "true",
        "role_canlogin": None if canlogin == "" else canlogin == "true",
        "public_connects": None if public_connects == "" else public_connects == "true",
        "database_role_connects": None if role_connects == "" else role_connects == "true",
    })
    facts["database_present"] = bool(owner) or allow != ""
    if facts["database_present"] and facts.get("allow_connections") and facts.get("role_present"):
        # ``public`` belongs to a database, not to the cluster, so this fact only
        # exists while connected to the duty's own database. A database whose
        # owner cannot create inside its own schema cannot be initialized at
        # all, and nothing else in the custody readback would say so: the same
        # readback reports such a database as present, connectable and owned by
        # the declared role.
        schema = run(["docker", "exec", container, "psql", "-U", maintenance_role,
                      "-d", name, *PSQL_READBACK, "--command",
                      "SELECT has_schema_privilege(%s, 'public', 'CREATE')::text"
                      % ("'" + role.replace("'", "''") + "'",)])
        if schema.returncode:
            facts["public_schema_create_error"] = (schema.stderr or schema.stdout or "").strip()[:300]
        else:
            observed = (schema.stdout.strip().splitlines() or [""])[0].strip()
            facts["public_schema_create"] = None if observed == "" else observed == "true"
    return facts


# ----------------------------------------------------------------------
# governed write material
# ----------------------------------------------------------------------
def ensure_ops_root():
    if not os.path.isdir(OPS_ROOT):
        os.makedirs(OPS_ROOT, mode=0o700, exist_ok=True)
    os.chmod(OPS_ROOT, 0o700)


def assert_managed_instance_scope(declared, previous):
    """Allow changes only to the reviewed instance records selected for this operation."""
    if not declared.get("text"):
        raise RuntimeError("the reviewed instance document is missing")
    candidate = json.loads(declared["text"])
    prior = json.loads(previous) if previous else {}
    selected = {duty["duty"] for duty in PAYLOAD.get("duties", [])}
    previous_rows = {row["duty"]: row for row in prior.get("duties", [])}
    candidate_rows = {row["duty"]: row for row in candidate.get("duties", [])}
    changed = {name for name in previous_rows.keys() | candidate_rows.keys()
               if previous_rows.get(name) != candidate_rows.get(name)}
    if changed - selected:
        raise RuntimeError("managed instance changes outside selected duties: %s"
                           % ", ".join(sorted(changed - selected)))
    if previous_rows.keys() - selected:
        if ({k: v for k, v in candidate.items() if k != "duties"}
                != {k: v for k, v in prior.items() if k != "duties"}):
            raise RuntimeError("managed instance document authority or metadata changed outside selected duties")
        if PAYLOAD.get("compose_sha256") and not os.path.isfile(stack_compose_path()):
            raise RuntimeError("shared stack definition changed outside selected duties")
        if PAYLOAD.get("compose_sha256") and any(
            name.startswith("duty-stack-") and name.endswith(".yml")
            and os.path.join(OPS_ROOT, name) != stack_compose_path()
            for name in os.listdir(OPS_ROOT)
        ):
            raise RuntimeError("shared stack cleanup would affect duties outside the selection")


def materialise_managed_instances(*, read_only=False):
    """Write the reviewed customer binding into the governed directory.

    The concrete binding of a customer duty is the one fact the product tree may
    not carry, so it lives here -- outside the git checkout, 0600, owned by the
    governed directory.  An apply writes the exact bytes the entry validated, keeps
    the previous revision beside it, replaces the file atomically and reads the
    digest back, so "the host holds the reviewed binding" is a measurement.  A
    plan writes nothing and reports only what it observed.  Repeating an apply
    over the same revision rewrites nothing.
    """
    declared = PAYLOAD.get("managed_instances") or {}
    path = str(declared.get("path") or "")
    text = declared.get("text") or ""
    expected = str(declared.get("sha256") or "")
    entry = {
        "file": str(declared.get("file") or ""),
        "path": path,
        "expected_sha256": expected,
        "previous_sha256": "",
        "observed_sha256": "",
        "wrote": False,
        "error": "",
    }
    if not path or not expected or not text:
        entry["error"] = "the entry carries no managed duty binding to materialise"
        return entry
    previous = b""
    if os.path.exists(path):
        with open(path, "rb") as stream:
            previous = stream.read()
        entry["previous_sha256"] = hashlib.sha256(previous).hexdigest()
    if MODE != "apply" or read_only:
        entry["observed_sha256"] = entry["previous_sha256"]
        return entry
    if entry["previous_sha256"] == expected:
        entry["observed_sha256"] = expected
        return entry
    assert_managed_instance_scope(declared, previous)
    ensure_ops_root()
    if entry["previous_sha256"]:
        with open(path + ".previous", "wb") as stream:
            stream.write(previous)
        os.chmod(path + ".previous", 0o600)
    staged = path + ".incomplete"
    with open(staged, "w", encoding="utf-8") as stream:
        stream.write(text)
    os.chmod(staged, 0o600)
    os.replace(staged, path)
    with open(path, "rb") as stream:
        entry["observed_sha256"] = hashlib.sha256(stream.read()).hexdigest()
    entry["wrote"] = True
    if entry["observed_sha256"] != expected:
        entry["error"] = ("the managed duty binding on disk is not the reviewed revision: "
                          "%s" % (entry["observed_sha256"],))
    return entry


def duty_product_version(credentials, served):
    # The shared build environment is the release version authority for this
    # revision. Duty credentials may predate the registered public tenant.
    if (not served.get("error") and served.get("deployment_sha") == PAYLOAD["source_revision"]
            and served.get("product_version")):
        return served["product_version"]
    return credentials.get("SC_PRODUCT_VERSION") or PAYLOAD["product_version"]


def frontend_build_facts(duty=None):
    """Read the deployed frontend build environment back.

    ``VITE_PLATFORM_ADMIN_DB`` is a *build-time* variable: the duty nginx and
    odoo never read it, and neither does the browser. Rendering it into a duty
    env file would therefore be a decorative binding that can silently disagree
    with the bundle users actually load. The honest check is to read the file the
    frontend build consumed and refuse when it names another database.

    ``FRONTEND_BUILD_SHA256`` is the opposite case and is bound the other way
    round. The application process *does* read it and publishes it, and every
    acceptance lane keys the reuse of its observations on it, so a duty stack
    that never forwards it serves an unidentified bundle: the served revision
    still moves, reuse silently degrades from the artifact to the deployment, and
    nothing in the running system answers which frontend is behind the route. The
    artifact owns that fact -- ``.build-sha256`` inside the duty's declared
    output directory is written by the same governed fingerprint entry that
    produced the build -- so it is read from there and reconciled against the
    deployed build environment's own declaration instead of being pinned here or
    re-derived by a second hash rule.
    """
    path = PAYLOAD["frontend_build_env_file"]
    declared = PAYLOAD["platform_admin_database"]
    present = os.path.exists(path)
    digest = ""
    if present:
        with open(path, "rb") as stream:
            digest = hashlib.sha256(stream.read()).hexdigest()
    declared_values = read_env_file(path)
    observed = declared_values.get("VITE_PLATFORM_ADMIN_DB", "")
    error = ""
    if not present:
        error = "the declared frontend build environment file is missing"
    elif observed != declared:
        error = "the deployed frontend build names %s, not the declared %s" % (
            observed or "<unset>", declared,
        )
    output_dir = str(((duty or {}).get("stack") or {}).get("frontend_dist_dir") or "")
    artifact_path = os.path.join(output_dir, ".build-sha256") if output_dir else ""
    artifact = ""
    if artifact_path and os.path.exists(artifact_path):
        with open(artifact_path) as stream:
            artifact = stream.read().strip().lower()
    build_env_sha256 = str(declared_values.get("FRONTEND_BUILD_SHA256", "")).strip().lower()
    fingerprint_error = ""
    if duty is not None:
        if not artifact_path:
            fingerprint_error = "the duty declares no frontend output directory"
        elif not os.path.exists(artifact_path):
            fingerprint_error = ("the served frontend artifact declares no fingerprint (%s)"
                                 % (artifact_path,))
        elif not FRONTEND_FINGERPRINT.fullmatch(artifact):
            fingerprint_error = ("the served frontend artifact fingerprint is not a sha256: %s"
                                 % (artifact or "<empty>",))
        elif build_env_sha256 and build_env_sha256 != artifact:
            fingerprint_error = ("the deployed frontend build environment declares %s while the "
                                 "served artifact is %s" % (build_env_sha256, artifact))
    return {
        "path": path,
        "present": present,
        "sha256": digest,
        "platform_admin_db": observed,
        "error": error,
        "product_version": str(declared_values.get("SC_PRODUCT_VERSION") or "").strip(),
        "deployment_sha": str(declared_values.get("SC_DEPLOYMENT_SHA") or "").strip(),
        "served_build_sha256": artifact,
        "build_env_build_sha256": build_env_sha256,
        "artifact_path": artifact_path,
        "fingerprint_error": fingerprint_error,
    }


def read_env_file(path):
    values = {}
    if not os.path.exists(path):
        return values
    with open(path) as stream:
        for line in stream:
            line = line.rstrip("\n")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key] = value
    return values


def credentials_path(duty):
    """The one governed environment/credential file of one duty.

    A duty's file is normally named after the duty, but the *carrier* decides
    whether an existing file may be adopted. On 2026-10-16 the rebuilt demo duty
    and the pre-governance demo carrier were both called ``demo``: the legacy
    file ``demo.env`` still declares ``COMPOSE_PROJECT_NAME=sc-backend-odoo-dev``
    and still owns the surviving cluster's role password. Rendering the rebuilt
    duty into that name would destroy a credential the historic source needs and
    would hand one duty the route of a cluster it does not own, so a file that
    declares another carrier is never read, adopted or written; the rebuilt duty
    uses the carrier-qualified name instead. A file without a carrier marker is
    still this duty's own file, and a drift in its identity keys still refuses.

    This program is uploaded and run on its own, so it cannot import the
    identity resolver; the same rule therefore lives here in this program's own
    idiom and in ``daily_runtime_duty_identity.duty_env_path`` for the entries
    that run from the checkout.  ``test_daily_runtime_duty_identity`` asserts the
    two agree on the same directory, because an entry-local copy of the rule is
    exactly how the edition-release entry came to read ``demo.env`` while a
    correct ``sc-demo-dev.env`` sat next to it.
    """
    declared = str((duty.get("cluster") or {}).get("compose_project") or "")
    canonical = os.path.join(OPS_ROOT, duty["duty"] + ".env")
    if not declared:
        return canonical
    qualified = os.path.join(OPS_ROOT, declared + ".env")
    if os.path.exists(qualified):
        return qualified
    owner = read_env_file(canonical).get("COMPOSE_PROJECT_NAME", "")
    if owner and owner != declared:
        return qualified
    return canonical


def credential_source(duty):
    """The declared owner of an adopted application credential, if any."""
    source = duty.get("credential_source")
    if not isinstance(source, dict) or not source:
        return {}
    return {
        "env_file": str(source.get("env_file") or ""),
        "key": str(source.get("key") or DEFAULT_CREDENTIAL_SOURCE_KEY),
        "reason": str(source.get("reason") or ""),
        "owning_task": str(source.get("owning_task") or ""),
    }


def declared_application_credentials(duty):
    """The application credential the declaration designates, and where it came from.

    One resolution point for "which password will this duty's application
    authenticate with": a duty that adopts a cluster it did not create names the
    file that owns that cluster's existing role credential, and both the
    credential readback and the plan-time authentication probe resolve the same
    value through here. Rendering a *second* secret for a role that already
    exists inside a data volume is what recreated the demo application against a
    password its own database rejects (2026-10-16): every service reported
    healthy while the application restarted forever.
    """
    source = credential_source(duty)
    if source:
        values = read_env_file(source["env_file"])
        password = values.get(source["key"], "")
        resolved = {"source": source["env_file"], "source_key": source["key"],
                    "from_source": True, "error": ""}
        if not password:
            resolved["error"] = (
                "the declared credential source %s carries no %s"
                % (source["env_file"], source["key"])
            )
        resolved["DB_PASSWORD"] = password
        resolved["DB_MAINTENANCE_PASSWORD"] = password
        return resolved
    path = credentials_path(duty)
    values = read_env_file(path)
    password = values.get("DB_PASSWORD", "")
    maintenance = values.get("DB_MAINTENANCE_PASSWORD", "") or password
    if duty["cluster"]["maintenance_role"] == duty["database_role"]:
        # The only accepted declared gap is "the bootstrap role is still the
        # application role", and one role has one password: two duty keys can
        # never carry different values for the same login.
        maintenance = password
    return {"source": path, "source_key": "DB_PASSWORD", "from_source": False,
            "error": "", "DB_PASSWORD": password, "DB_MAINTENANCE_PASSWORD": maintenance}


def duty_credentials(duty):
    """Read or create the governed identity and secret material of one duty."""
    ensure_ops_root()
    path = credentials_path(duty)
    values = read_env_file(path)
    created = False
    source = credential_source(duty)
    if source:
        adopted = declared_application_credentials(duty)
        if adopted.get("error"):
            raise RuntimeError("DAILY_DUTY_CREDENTIAL_SOURCE:%s" % (adopted["error"],))
        for key in ("DB_PASSWORD", "DB_MAINTENANCE_PASSWORD"):
            if values.get(key) != adopted[key]:
                # The declared source is the authority for a cluster this duty
                # did not create. A duty environment that disagrees with it is
                # the 2026-10-16 shape, so it is converged rather than kept.
                values[key] = adopted[key]
                created = True
    for key in SECRET_KEYS:
        if not values.get(key):
            values[key] = secrets.token_hex(32)
            created = True
    demo_keys = DEMO_SECRET_KEYS if duty.get("data_purpose") == DEMO_PURPOSE else ()
    for key in demo_keys:
        if not values.get(key):
            values[key] = secrets.token_hex(32)
            created = True
    if duty["cluster"]["maintenance_role"] == duty["database_role"] and (
            values.get("DB_MAINTENANCE_PASSWORD") != values.get("DB_PASSWORD")):
        values["DB_MAINTENANCE_PASSWORD"] = values["DB_PASSWORD"]
        created = True
    for key, value in (("DB_NAME", duty["database"]),
                       ("DB_USER", duty["database_role"]),
                       ("DB_MAINTENANCE_USER", duty["cluster"]["maintenance_role"])):
        if values.get(key) and values[key] != value:
            raise RuntimeError("DAILY_DUTY_CREDENTIAL_IDENTITY_DRIFT:%s:%s" % (key, duty["duty"]))
        values[key] = value
    # A declared administrator credential is operator-owned material: it is
    # neither minted nor rotated here, but it *is* part of this duty's file.
    # Re-writing the file for any other reason must not drop it, or the next
    # render would report the declaration as unsatisfied and the platform
    # administrator would become unusable after an unrelated refresh.
    declared = []
    declaration = duty.get(ADMIN_CREDENTIAL_KEY)
    if isinstance(declaration, dict):
        key = str(declaration.get("password_env") or "")
        if key and values.get(key):
            declared.append(key)
    if created or not os.path.exists(path):
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write("# governed credential and identity material for the %s duty\n"
                         % (duty["duty"],))
            stream.write("# written by scripts/ops/daily_runtime_database_duty.py; never committed\n")
            keys = ("DB_NAME", "DB_USER", "DB_MAINTENANCE_USER") + SECRET_KEYS + demo_keys + tuple(declared)
            for key in dict.fromkeys(keys):
                stream.write("%s=%s\n" % (key, values[key]))
    return values, path, created


def admin_credential_env_text(duty, credentials):
    """The rendered credential line of a duty that declares an administrator.

    The template deliberately carries no placeholder for this value: every
    placeholder is published in the reviewed stack files, while this key is the
    one piece of operator-owned secret material.  It is therefore appended to
    the rendered file (mode 0600) and read back from there, never from argv,
    never from a report.  An absent value is a fail-closed stop: rendering a
    platform duty whose declared administrator cannot authenticate would only
    move the failure to the login page.
    """
    declaration = duty.get(ADMIN_CREDENTIAL_KEY)
    if declaration is None:
        return ""
    if not isinstance(declaration, dict) or not declaration:
        raise RuntimeError("DAILY_DUTY_PLATFORM_ADMIN_CREDENTIAL_INVALID:%s" % (duty["duty"],))
    key = str(declaration.get("password_env") or "")
    if not key:
        raise RuntimeError("DAILY_DUTY_PLATFORM_ADMIN_CREDENTIAL_INVALID:%s" % (duty["duty"],))
    value = str(credentials.get(key) or "")
    if not value:
        raise RuntimeError(
            "DAILY_DUTY_PLATFORM_ADMIN_CREDENTIAL_MISSING:%s:%s" % (duty["duty"], key)
        )
    return ("# The declared platform administrator credential. Owner-managed, never committed.\n"
            "%s=%s\n" % (key, value))


def entry_shared_secret():
    """One entry, one secret: every face of the entry reads the same value.

    The value is deployment credential material: it is minted into the ops root
    with mode 0600, never committed and never printed in evidence.  A duty whose
    env file disagreed with the others would make Odoo refuse every stamped
    request, so the value lives once for the whole entry rather than per duty.
    """

    ensure_ops_root()
    path = os.path.join(OPS_ROOT, "entry-shared-secret")
    try:
        value = read_text(path).strip()
    except OSError:
        value = ""
    if value:
        return value
    value = secrets.token_hex(32)
    write_file(path, value + "\n", 0o600)
    return value


__ENTRY_NAMESPACE_ALIAS_PATTERN__

__ROUTE_VERSION_FOR_ENTRY__


__DECLARED_BIND_HOST__


def render_env(duty, credentials):
    is_demo = duty.get("data_purpose") == DEMO_PURPOSE
    served = frontend_build_facts(duty)
    if served["fingerprint_error"] or not served["served_build_sha256"]:
        # A duty stack that serves a frontend has to say which build it serves.
        # An empty or unverifiable value would start a runtime whose published
        # identity is anonymous -- the 2026-10-16 gap -- so the render refuses
        # and the reviewed declaration is what has to change, not the confidence.
        raise RuntimeError("DAILY_DUTY_FRONTEND_BUILD_IDENTITY:%s:%s" % (
            duty["duty"],
            served["fingerprint_error"] or "the served frontend fingerprint is absent",
        ))
    entry = PAYLOAD.get("entry") or {}
    serving = str((entry.get("public_entry") or {}).get("serving_duty") or "")
    default_namespaces = [row for row in
                          (entry.get("namespace_routes") or {}).get("namespaces", [])
                          if row.get("duty") == serving]
    if len(default_namespaces) != 1:
        raise RuntimeError("serving duty must resolve exactly one declared default namespace")
    default_namespace = default_namespaces[0]
    default_alias = default_namespace["alias"] if default_namespace.get("lifecycle_state", "active") == "active" else "platform"
    platform_upstream = "odoo:8069"
    platform_duty = ""
    for route in entry.get("routes") or []:
        if route.get("database") == PAYLOAD["platform_admin_database"]:
            platform_duty = str(route.get("duty") or "")
            if serving == duty.get("duty"):
                platform_upstream = str(route.get("upstream") or "odoo:8069")
            break
    entry_network = str((entry.get("network") or {}).get("name") or "sc-daily-entry")
    # Batch C: the entry is the only selector, so no database name is rendered
    # into the proxy.  The platform namespace is a declared two-layer hop: the
    # serving entry face forwards the prefix unchanged (0) and the platform duty
    # face strips it for its own Odoo (1).
    platform_strip = "1" if duty.get("duty") and duty.get("duty") == platform_duty else "0"
    cookie_scope = "0" if duty.get("duty") == serving else "1"
    route_version = route_version_for_entry(entry)
    values = {
        "DUTY_NAME": duty["duty"],
        "COMPOSE_PROJECT_NAME": duty["cluster"]["compose_project"],
        "ENV": duty["stack"]["runtime_env"],
        "SC_ENVIRONMENT": duty["stack"]["runtime_env"],
        "SC_ALLOW_DEMO_DATA": DEMO_ALLOWED_LITERAL if is_demo else DEMO_FORBIDDEN_LITERAL,
        "SC_DEMO_USER_PASSWORD": (
            credentials.get("SC_DEMO_USER_PASSWORD", DEMO_PASSWORD_ABSENT_LITERAL)
            if is_demo else DEMO_PASSWORD_ABSENT_LITERAL
        ),
        "SC_PRODUCT_ROOT": duty["stack"]["product_root"],
        "SC_PRODUCT_VERSION": duty_product_version(credentials, served),
        "SC_SOURCE_REVISION": PAYLOAD["source_revision"],
        "FRONTEND_BUILD_SHA256": served["served_build_sha256"],
        "POSTGRES_IMAGE": duty["stack"]["postgres_image"],
        "DB_NAME": duty["database"],
        "DB_USER": duty["database_role"],
        "DB_PASSWORD": credentials["DB_PASSWORD"],
        "DB_MAINTENANCE_USER": duty["cluster"]["maintenance_role"],
        "DB_MAINTENANCE_PASSWORD": credentials["DB_MAINTENANCE_PASSWORD"],
        "ODOO_DBFILTER": duty["dbfilter"],
        "DB_DATA": duty["cluster"]["data_volume"],
        "REDIS_DATA": duty["storage"]["redis_data_volume"],
        "ODOO_DATA": duty["storage"]["odoo_data_volume"],
        "ODOO_IMAGE": duty["stack"]["odoo_image"],
        "ODOO_PORT": str(duty["routing"]["odoo_loopback_port"]),
        "ODOO_BIND_HOST": declared_bind_host(duty, "odoo", serving),
        "NGINX_PORT": str(duty["routing"]["nginx_host_port"]),
        "NGINX_BIND_HOST": declared_bind_host(duty, "nginx", serving),
        "SC_PROXY_DEFAULT_NAMESPACE": default_alias,
        "SC_PROXY_DEFAULT_UPSTREAM": "odoo:8069",
        "SC_PROXY_PLATFORM_UPSTREAM": platform_upstream,
        "SC_DECLARED_NAMESPACE_ALIASES": entry_namespace_alias_pattern(entry),
        "ROUTE_MAP_FILE": os.path.join(
            PAYLOAD["ops_root"], "route-maps", duty["duty"], "routes.map.conf"
        ),
        "SC_ENTRY_SHARED_SECRET": entry_shared_secret(),
        "SC_ENTRY_ROUTE_VERSION": route_version,
        "SC_ENTRY_PLATFORM_STRIP": platform_strip,
        "SC_ENTRY_COOKIE_SCOPE": cookie_scope,
        "SC_DAILY_ENTRY_NETWORK": entry_network,
        "FRONTEND_DIST_DIR": duty["stack"]["frontend_dist_dir"],
        "DEMO_ADDONS_ROOT": duty["stack"]["demo_addons_root"],
        "CUSTOMER_ADDONS_ROOT": duty["stack"]["customer_addons_root"],
        "ADMIN_PASSWD": credentials["ADMIN_PASSWD"],
        "JWT_SECRET": credentials["JWT_SECRET"],
        "SC_BOOTSTRAP_SECRET": credentials["SC_BOOTSTRAP_SECRET"],
    }
    rendered = ENV_TEMPLATE
    for key, value in values.items():
        rendered = rendered.replace("@" + key + "@", str(value))
    rendered = rendered.rstrip("\n") + "\n"
    rendered += admin_credential_env_text(duty, credentials)
    return rendered


def stack_compose_path():
    return os.path.join(OPS_ROOT, "duty-stack-%s.yml" % PAYLOAD["compose_sha256"][:12])


def write_file(path, text, mode=0o600):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(text)


def ensure_entry_network():
    """Create the declared cross-duty network once, before any stack uses it."""
    entry = PAYLOAD.get("entry") or {}
    network = entry.get("network") or {}
    name = str(network.get("name") or "")
    if not name:
        return {"skipped": "the entry declaration names no network"}
    inspected = run(["docker", "network", "inspect", name])
    if inspected.returncode == 0:
        return {"name": name, "present": True, "created": False}
    created = run([
        "docker", "network", "create",
        "--driver", str(network.get("driver") or "bridge"),
        name,
    ])
    if created.returncode:
        raise RuntimeError(
            "ENTRY_NETWORK_CREATE_FAILED:%s"
            % ((created.stderr or created.stdout or "").strip()[:600],)
        )
    readback = run(["docker", "network", "inspect", name])
    if readback.returncode:
        raise RuntimeError("ENTRY_NETWORK_READBACK_FAILED:%s" % (name,))
    return {"name": name, "present": True, "created": True}


def materialise_route_maps():
    """Write one generated Nginx map per selected duty and read it back."""
    ensure_ops_root()
    maps = PAYLOAD.get("route_maps") or {}
    root = os.path.join(OPS_ROOT, "route-maps")
    reports = []
    for duty in PAYLOAD["duties"]:
        name = str(duty.get("duty") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise RuntimeError("DAILY_ROUTE_MAP_DUTY_INVALID:%s" % (name or "<empty>",))
        text = maps.get(name)
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError("DAILY_ROUTE_MAP_MISSING:%s" % name)
        directory = os.path.join(root, name)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)
        path = os.path.join(directory, "routes.map.conf")
        changed = read_text(path) != text
        if changed:
            write_file(path + ".incomplete", text, 0o644)
            os.replace(path + ".incomplete", path)
        os.chmod(path, 0o644)
        observed = read_text(path)
        reports.append({
            "duty": name,
            "path": path,
            "changed": changed,
            "sha256": hashlib.sha256(observed.encode("utf-8")).hexdigest(),
            "matches": observed == text,
        })
    return reports


def materialise_stack_files(duty):
    """Write the reviewed definition and its environment, then read them back."""
    ensure_ops_root()
    route_maps = materialise_route_maps()
    compose_text = STACK["compose_text"]
    digest = hashlib.sha256(compose_text.encode("utf-8")).hexdigest()
    if digest != PAYLOAD["compose_sha256"]:
        raise RuntimeError("DAILY_DUTY_COMPOSE_DIGEST_UNSTABLE")
    compose_path = stack_compose_path()
    if read_text(compose_path) != compose_text:
        write_file(compose_path, compose_text)
    superseded = prune_superseded_stack_files(OPS_ROOT, compose_path)
    credentials, credential_path, created = duty_credentials(duty)
    # One file, one name: the rendered environment and the governed credential
    # material are the same file, so it is resolved once by carrier identity
    # instead of being derived a second time from the duty name.
    env_path = credential_path
    rendered = render_env(duty, credentials)
    if read_text(env_path) != rendered:
        write_file(env_path, rendered)
    observed = read_env_file(env_path)
    source = credential_source(duty)
    return {
        "compose_path": compose_path,
        "compose_sha256": digest,
        "entry_network": ensure_entry_network(),
        "superseded_stacks_removed": superseded,
        "route_maps": route_maps,
        "env_path": env_path,
        "env_sha256": hashlib.sha256(read_text(env_path).encode("utf-8")).hexdigest(),
        "credentials_path": credential_path,
        "credentials_created": created,
        "credential_adopted_from": source.get("env_file", ""),
        "credential_adopted_key": source.get("key", ""),
        "credentials_mode": oct(os.stat(credential_path).st_mode & 0o777),
        "env_mode": oct(os.stat(env_path).st_mode & 0o777),
        "env_keys": {key: observed.get(key, "") for key in ENV_READBACK_KEYS},
        "unresolved_placeholders": sorted(set(PLACEHOLDER.findall(read_text(env_path)))),
    }


def read_text(path):
    if not os.path.exists(path):
        return ""
    with open(path) as stream:
        return stream.read()


def compose_base(duty):
    return [
        "docker", "compose",
        "-f", stack_compose_path(),
        "--project-name", duty["cluster"]["compose_project"],
        "--env-file", credentials_path(duty),
    ]


def start_cluster(duty):
    command = compose_base(duty) + ["up", "-d", "--wait", "db"]
    result = run(command, cwd=OPS_ROOT)
    return {"command": " ".join(command), "returncode": result.returncode,
            "error": (result.stderr or result.stdout or "").strip()[:600]}


def start_services(duty):
    """Bring up this duty's declared services in the order its own facts allow.

    ``odoo``'s health means "the route answers", and a duty's route can only
    answer once its database carries the declared module set. Waiting for the
    application's health *before* installing into it therefore waits for a
    consequence of a step that has not run yet: the first boot of an
    uninitialized duty stays unhealthy on purpose. The cluster services are
    waited for, the application is only started, and the services above it are
    started after the declared modules exist.
    """
    declared = [str(item) for item in duty["stack"]["services"]]
    waited = [name for name in declared if name in ("db", "redis")]
    started = [name for name in declared if name not in ("db", "redis", "nginx")]
    steps = []
    for stage, names, wait in (("cluster", waited, True), ("application", started, False)):
        if not names:
            continue
        command = compose_base(duty) + ["up", "-d"] + (["--wait"] if wait else []) + names
        result = run(command, cwd=OPS_ROOT, timeout=900)
        steps.append({"stage": stage, "command": " ".join(command), "services": names,
                      "returncode": result.returncode,
                      "error": (result.stderr or result.stdout or "").strip()[-600:]})
    return {"declared": declared, "steps": steps}


def start_route(duty, *, wait_for_application=True):
    """Bring up the declared services that sit above the application.

    Those services are declared to wait for the application's health, and that
    health is only true once the duty is initialized, so this runs after the
    declared module set is installed rather than before it. Refresh is the one
    exception: it must re-render the route before the separately governed
    upgrade can make the application healthy, so it starts the route without
    inheriting the application dependency and waits only for the route's own
    health.
    """
    route = [str(item) for item in duty["stack"]["services"] if item not in ("db", "redis", "odoo")]
    if not route:
        return {"skipped": "the declaration has no service above the application"}
    # The nginx template is rendered by the container entrypoint at start, not
    # read per request.  `up -d` alone leaves an unchanged container untouched,
    # so a reviewed template change would keep serving the previously rendered
    # config while every declaration looked correct.  The route services are
    # stateless; recreating them is what applies the rendered contract.
    dependency_flags = [] if wait_for_application else ["--no-deps"]
    command = compose_base(duty) + [
        "up", "-d", "--wait", "--force-recreate", *dependency_flags, *route
    ]
    result = run(command, cwd=OPS_ROOT, timeout=900)
    return {"command": " ".join(command), "services": route,
            "wait_for_application": bool(wait_for_application),
            "returncode": result.returncode,
            "error": (result.stderr or result.stdout or "").strip()[-600:]}


def service_container(duty, service):
    """The one container of this duty's project that carries ``service``."""
    listing = run(["docker", "ps", "-a", "--filter",
                   "label=com.docker.compose.project=%s" % duty["cluster"]["compose_project"],
                   "--filter", "label=com.docker.compose.service=%s" % service,
                   "--format", "{{.Names}}"])
    names = [line.strip() for line in (listing.stdout or "").splitlines() if line.strip()]
    return names[0] if len(names) == 1 else ""


def application_config_facts(duty):
    """Whether the serving application reads what the declaration says it reads.

    This readback exists because of the 2026-10-16 defect. The declaration and
    the rendered env file both named ``runtime_env=dev``, but the compose file
    never forwarded that value into the container, so ``render_odoo_conf`` could
    not tell this stack from a production one and kept an ``addons_path`` entry
    for a directory the duty does not mount. Odoo raised ``FileNotFoundError``
    while building its static-file map, and *every* ``/api/*`` route answered
    500 before dispatch. Reading the container back is what makes a declaration
    that says "serving" disagree out loud with a container that cannot serve.

    The same readback carries the identity the application *publishes*. A stack
    that forwards the source revision but not the served frontend artifact
    answers ``/api/runtime-version`` with an anonymous bundle, and every
    acceptance lane silently degrades its reuse key from the artifact to the
    deployment; so both are read from the container and judged against the
    declared revision and the fingerprint of the artifact behind the route.
    """
    facts = {"container": "", "environment": {}, "addons_path": [],
             "missing_addons_roots": [], "error": ""}
    container = service_container(duty, "odoo")
    if not container:
        facts["error"] = "the declared odoo service is not running"
        return facts
    facts["container"] = container
    # One round trip for the whole vector: each ``docker exec`` costs a
    # container namespace entry, and the duty entry walks every declared duty on
    # every run, so a per-key probe would multiply that cost by the number of
    # identity keys for facts that are read in the same instant anyway. The
    # values travel NUL-separated in a fixed key order, which keeps a value that
    # ever contains a newline from shifting the mapping onto its neighbour.
    keys = APPLICATION_ENVIRONMENT_KEYS + APPLICATION_IDENTITY_KEYS
    # The addon-root scan is the same kind of fact read at the same moment, so it
    # travels in the same round trip after the NUL-terminated vector instead of
    # paying a second container entry for it.
    probe = run(["docker", "exec", container, "sh", "-lc",
                 "printf '%s\\0' " + " ".join('"$%s"' % (key,) for key in keys) + "; "
                 "sed -n 's/^addons_path *= *//p' /var/lib/odoo/odoo.conf | tr ',' '\\n' "
                 "| while read -r entry; do [ -n \"$entry\" ] || continue; "
                 "if [ -d \"$entry\" ]; then echo \"present=$entry\"; "
                 "else echo \"missing=$entry\"; fi; done"])
    fields = (probe.stdout or "").split("\0", len(keys))
    facts["environment"] = {
        key: (fields[index].strip() if index < len(fields) else "")
        for index, key in enumerate(keys)
    }
    if probe.returncode:
        facts["error"] = (probe.stderr or probe.stdout or "").strip()[:300]
        return facts
    for line in (fields[len(keys)] if len(fields) > len(keys) else "").splitlines():
        marker, _, path = line.strip().partition("=")
        if not path:
            continue
        facts["addons_path"].append(path)
        if marker == "missing":
            facts["missing_addons_roots"].append(path)
    return facts


def container_network_address(container):
    """The cluster address the application itself connects to.

    The probe has to leave the container and come back in over the network the
    application uses: ``pg_hba`` grants ``trust`` on the local socket and on
    ``127.0.0.1``, so a probe that stays inside the database container succeeds
    with *any* password and proves nothing about the credential the application
    is rendered with.
    """
    result = run(["docker", "inspect", "--format",
                  "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", container])
    if result.returncode:
        return ""
    addresses = [item for item in (result.stdout or "").split() if item]
    return addresses[0] if addresses else ""


def application_credential_facts(duty):
    """Whether the credential the declaration designates reaches the cluster.

    A duty that adopts a cluster it did not create cannot mint its own
    application credential: the role already exists inside the data volume, its
    password is only recoverable from the file the declaration names, and a
    generated replacement is not "a new secret" -- it is an application that can
    never connect. Probing the designated credential over the application's own
    network path turns that from a restart loop discovered after a refresh into
    a plan-time fact.
    """
    facts = {"designated": False, "authenticated": None, "role": duty["database_role"],
             "database": duty["database"], "source": "", "from_source": False, "error": ""}
    designated = declared_application_credentials(duty)
    facts["source"] = designated.get("source", "")
    facts["from_source"] = bool(designated.get("from_source"))
    password = designated.get("DB_PASSWORD", "")
    if not password:
        facts["error"] = designated.get("error") or (
            "the declaration designates no application credential")
        return facts
    facts["designated"] = True
    container = duty["cluster"]["container"]
    address = container_network_address(container)
    if not address:
        facts["error"] = "the declared cluster container has no network address"
        return facts
    probe = run(
        ["docker", "exec", "-e", "PGPASSWORD", container,
         "psql", "--no-align", "--tuples-only", "-U", duty["database_role"],
         "-h", address, "-d", duty["database"], "--command", "SELECT 1"],
        env=dict(os.environ, PGPASSWORD=password),
    )
    facts["authenticated"] = probe.returncode == 0 and (probe.stdout or "").strip() == "1"
    if not facts["authenticated"]:
        facts["error"] = (probe.stderr or probe.stdout or "").strip()[:300]
    return facts


def base_readback(duty):
    """Whether the duty's own cluster reports Odoo's ``base`` module installed.

    Read through the cluster rather than the application, so the fact survives
    an application that cannot start: a duty whose base install never finished
    is exactly the duty whose application is unhealthy.
    """
    facts = {"module_table": False, "state": "", "installed": False, "error": ""}
    container = duty["cluster"]["container"]
    present = run(["docker", "exec", container, "psql",
                   "-U", duty["cluster"]["maintenance_role"], "-d", duty["database"],
                   *PSQL_READBACK, "--command",
                   "SELECT to_regclass('public.ir_module_module') IS NOT NULL"])
    if present.returncode:
        facts["error"] = (present.stderr or present.stdout or "").strip()[:300]
        return facts
    if present.stdout.strip() != "t":
        return facts
    facts["module_table"] = True
    query = run(["docker", "exec", container, "psql",
                 "-U", duty["cluster"]["maintenance_role"], "-d", duty["database"],
                 *PSQL_READBACK, "--command",
                 "SELECT state FROM ir_module_module WHERE name = '%s' LIMIT 1" % (BASE_MODULE,)
                 ])
    if query.returncode:
        facts["error"] = (query.stderr or query.stdout or "").strip()[:300]
        return facts
    facts["state"] = query.stdout.strip()
    facts["installed"] = facts["state"] == "installed"
    return facts


def published_face_principal_readback(duty, login):
    """Verify the configured user in the exact duty database without credentials or writes."""
    result = run([
        "docker", "exec", "-e", "PGOPTIONS=-c default_transaction_read_only=on",
        duty["cluster"]["container"], *PSQL_READBACK,
        "-U", duty["cluster"]["maintenance_role"], "-d", duty["database"],
        "--set", "ON_ERROR_STOP=1", "--command",
        "SELECT count(*) FROM res_users WHERE active IS TRUE AND share IS FALSE "
        "AND login = '%s'" % (login.replace("'", "''"),),
    ])
    return {"login": login, "verified": result.returncode == 0 and result.stdout.strip() == "1"}


def entrypoint_startup_facts(duty, container):
    """What the application container's *current* startup has done so far.

    ``docker logs`` keeps every startup of one container, so a bare search for
    the server line would report a restart as already finished and turn a safe
    retry into a give-up. Only the statements after the last entrypoint render
    line belong to the startup being judged.
    """
    log = run(["docker", "logs", "--tail", "400", container])
    text = (log.stdout or "") + (log.stderr or "")
    marker = text.rfind(ENTRYPOINT_RENDER_MARKER)
    if marker >= 0:
        text = text[marker:]
    return {"finished": ENTRYPOINT_SERVER_MARKER in text,
            "attempt_failed": ENTRYPOINT_BOOTSTRAP_FAILURE_MARKER in text,
            "error": "" if text.strip() else "the container log could not be read"}


def instance_shell(container, database, body):
    marker = "DAILY_INSTANCE_BINDING="
    program = (
        "import json\n"
        "if env.cr.dbname != %r: raise RuntimeError('INSTANCE_DATABASE_MISMATCH')\n"
        % database
        + body
        + "\nprint(%r + json.dumps(result))\n" % marker
    )
    response = run([
        "docker", "exec", "-i", container, "odoo", "shell", "-c", "/var/lib/odoo/odoo.conf",
        "-d", database, "--no-http", "--max-cron-threads=0", "--log-level=error",
    ], input=program, timeout=90)
    rows = [line[len(marker):] for line in response.stdout.splitlines() if line.startswith(marker)]
    if response.returncode or len(rows) != 1:
        raise RuntimeError("customer instance operation failed on the declared carrier")
    return json.loads(rows[0])


def begin_customer_instance(duty, operation=None, evidence_ref=None, reset_source=None, previous_generation=None):
    control = PAYLOAD["platform_instance_control"]
    return instance_shell(
        service_container(control, "odoo"), control["database"],
        "Namespace = env['sc.platform.namespace']\n"
        "target = %r\n"
        "result = (Namespace._begin_database_instance(**target, operation=%r, evidence_ref=%r,"
        " previous_generation=%r, reset_source=%r) if %r else Namespace._read_database_instance(**target, reset_reference=%r))\n"
        "env.cr.commit()"
        % ({"database": duty["database"], "tenant_key": duty["tenant_key"], "duty_key": duty["duty"]},
           operation, evidence_ref, previous_generation, reset_source, operation, PAYLOAD.get("reset_reference")),
    )


def bind_customer_instance(duty, binding, reset_database_oid=None):
    if binding.get("database_uuid"):
        return binding
    database_uuid = instance_shell(
        service_container(duty, "odoo"), duty["database"],
        "from odoo.addons.smart_core.models.platform_tenant_management import _bind_tenant_environment_identity\n"
        "if %r is not None:\n"
        "    env.cr.execute('SELECT oid::text FROM pg_database WHERE datname = current_database()')\n"
        "    if env.cr.fetchone()[0] != %r: raise RuntimeError('INSTANCE_PHYSICAL_DATABASE_CHANGED')\n"
        "result = _bind_tenant_environment_identity(env.cr.dbname, tenant_key=%r, "
        "environment_role=%r, instance_generation=%r)"
        % (reset_database_oid, reset_database_oid, duty["tenant_key"], duty["environment_role"], binding["generation"]),
    )
    control = PAYLOAD["platform_instance_control"]
    return instance_shell(
        service_container(control, "odoo"), control["database"],
        "result = env['sc.platform.namespace']._bind_database_instance(**%r)\nenv.cr.commit()"
        % {"database": duty["database"], "tenant_key": duty["tenant_key"], "duty_key": duty["duty"],
           "instance_generation": binding["generation"], "database_uuid": database_uuid,
           "reset_database_oid": reset_database_oid},
    )


def observe_customer_reset(duty):
    """Correlate the signed reset request with the platform and PostgreSQL catalog."""
    container = duty["cluster"]["container"]
    statement = (
        "SELECT system_identifier::text, coalesce((SELECT oid::text FROM pg_database "
        "WHERE datname = %s), '') FROM pg_control_system()"
        % ("'" + duty["database"].replace("'", "''") + "'",)
    )
    observed = run(["docker", "exec", container, "psql", "-U", duty["cluster"]["maintenance_role"],
                    "-d", "postgres", *PSQL_READBACK, "--command", statement])
    system_id, separator, database_oid = observed.stdout.strip().partition("|")
    if observed.returncode or not separator or not system_id.isdecimal() or (database_oid and not database_oid.isdecimal()):
        raise RuntimeError("the reset carrier's PostgreSQL identity could not be read")

    identity = PAYLOAD["customer_reset_identity"]
    inputs = hashlib.sha256(json.dumps([identity, duty["stack"]["modules"]], sort_keys=True).encode()).hexdigest()
    reference = PAYLOAD["reset_reference"]
    current = begin_customer_instance(duty)
    if current and (not current.get("database_uuid") or current.get("evidence_ref") == reference):
        source = current.get("reset_source") or {}
        if (
            current["operation"] != "reset" or current.get("evidence_ref") != reference
            or source.get("system_id") != system_id or source.get("inputs") != inputs
        ):
            raise RuntimeError("the pending reset does not match the declared carrier or customer input")
        state = "physical_complete" if current.get("database_uuid") else "pending"
        if state == "physical_complete" and database_oid != current.get("reset_database_oid"):
            raise RuntimeError("the completed reset does not match the replacement PostgreSQL database")
    else:
        state = "new"
    return {"state": state, "binding": current, "system_id": system_id, "database_oid": database_oid,
            "inputs": inputs}


def reset_customer_database(duty, entry, observation):
    """Complete a reset or read back an already-bound replacement."""
    container = duty["cluster"]["container"]
    reference = PAYLOAD["reset_reference"]
    identity = PAYLOAD["customer_reset_identity"]
    current = observation["binding"]
    database_oid = observation["database_oid"]
    if observation["state"] != "new":
        binding = current
        source = binding["reset_source"]
        entry["recovery_point"] = {**source["recovery_point"], "resumed_reference": binding["evidence_ref"]}
    else:
        if not database_oid:
            entry["recreate"] = {"error": "a new reset requires an existing source database"}
            return
        skip = bool(PAYLOAD.get("skip_recovery_point"))
        reason = str(PAYLOAD.get("skip_recovery_point_reason") or "").strip()
        if skip and not reason:
            entry["recreate"] = {"error": "recovery-point skip requires an explicit recorded reason"}
            return
        point = {"skipped": True, "reason": reason} if skip else capture_duty_recovery_point(duty)
        entry["recovery_point"] = point
        if not (skip or point.get("verified") is True):
            entry["recreate"] = {"error": "no verified recovery point precedes the customer reset"}
            return
        source = {"system_id": observation["system_id"], "database_oid": database_oid, "inputs": observation["inputs"],
                  "recovery_point": point}
        binding = begin_customer_instance(duty, "reset", reference, source, current.get("generation"))

    entry["instance_binding"] = binding
    read_only = observation["state"] == "physical_complete"
    if not read_only and (not database_oid or database_oid == source["database_oid"]):
        entry["recreate"] = recreate_database(duty, source_present=bool(database_oid))
        if entry["recreate"].get("error") or entry["recreate"].get("drop_returncode"):
            return
    else:
        custody = database_facts(container, duty)
        if custody["error"] or custody["database_owner"] != duty["database_role"]:
            entry["recreate"] = {"error": "the replacement database does not have the declared custody"}
            return
        entry["recreate"] = {"database": duty["database"], "resumed_database_oid": database_oid}

    application = service_container(duty, "odoo")
    if read_only:
        witnessed = instance_shell(
            application, duty["database"],
            "from odoo.addons.smart_core.security.data_space_provisioning import OPENING_INSTANCE_PARAM\n"
            "params = env['ir.config_parameter'].sudo()\n"
            "result = [params.get_param(OPENING_INSTANCE_PARAM), params.get_param('database.uuid')]",
        )
        if witnessed != [binding["generation"], binding["database_uuid"]]:
            entry["recreate"]["error"] = "the completed reset does not match the replacement identity"
            return
        entry["reset_readback"] = True
    else:
        entry["stack"] = materialise_stack_files(duty)
        entry["stack"]["start"] = start_services(duty)
        if any(step["returncode"] for step in entry["stack"]["start"]["steps"]):
            entry["recreate"]["error"] = "replacement database services did not start"
            return
        application = service_container(duty, "odoo")
        if entry["recreate"].get("create"):
            restarted = run(["docker", "restart", application], cwd=OPS_ROOT, timeout=300)
            entry["recreate"]["restart"] = {"returncode": restarted.returncode}
            if restarted.returncode:
                entry["recreate"]["error"] = "replacement database application did not restart"
                return
        entry["bootstrap"] = await_base_bootstrap(duty)
        if not entry["bootstrap"]["ready"]:
            return
        entry["privileges"] = ensure_privileges(duty)
        if any(step["returncode"] for step in entry["privileges"]["steps"]):
            entry["recreate"]["error"] = "replacement database privileges could not be established"
            return
    modules = module_facts(duty)
    if modules.get("error"):
        entry["recreate"]["error"] = "replacement database module state could not be read"
        return
    module_states = modules["module_states"]
    if not read_only and module_states.get("smart_core") == "installed":
        projection = instance_shell(
            application, duty["database"],
            "from odoo.addons.smart_core.security.data_space_provisioning import OPENING_INSTANCE_PARAM\n"
            "result = env['ir.config_parameter'].sudo().get_param(OPENING_INSTANCE_PARAM)",
        )
        if projection and projection != binding["generation"]:
            entry["recreate"]["error"] = "the replacement carries another customer's instance generation"
            return
    if all(module_states.get(name) == "installed" for name in duty["stack"]["modules"]):
        company_prepared = instance_shell(
            application, duty["database"],
            "company = env.ref('base.main_company')\n"
            "admin = env['res.users'].search([('login', '=', %r)], limit=1)\n"
            "result = bool(not company.is_platform_bootstrap_company and company.name == %r "
            "and admin and admin.company_id == company and admin.company_ids == company)"
            % (identity["admin_login"], identity["company_name"]),
        )
        entry["initialize"] = {"resumed": True, "company_prepared": company_prepared,
                               "returncode": 0 if company_prepared else 1}
        if not company_prepared:
            return
    else:
        if read_only:
            entry["recreate"]["error"] = "the bound replacement is missing declared modules"
            return
        entry["initialize"] = install_customer_modules(duty, identity)
        if entry["initialize"].get("returncode") != 0:
            return
    if not read_only:
        entry["route"] = start_route(duty)
        if entry["route"].get("returncode"):
            entry["recreate"]["error"] = "replacement database route did not start"
            return
        replacement = observe_customer_reset(duty)
        if (
            replacement["state"] != "pending" or replacement["binding"]["generation"] != binding["generation"]
            or not replacement["database_oid"] or replacement["database_oid"] == source["database_oid"]
        ):
            entry["recreate"]["error"] = "the platform reset changed before binding the replacement"
            return
        entry["instance_binding"] = bind_customer_instance(duty, binding, replacement["database_oid"])


def await_base_bootstrap(duty, timeout=__BOOTSTRAP_TIMEOUT__, poll=__BOOTSTRAP_POLL__):
    """Wait for one finished base bootstrap before installing anything.

    A second initializer in the same fresh database is the 2026-10-15 defect
    (two attempts on ``ir_actions``), so this waits for the container's own
    attempt to be over and retries it at most once by restart, which is only
    safe once the previous attempt has finished.
    """
    container = service_container(duty, "odoo")
    facts = {"container": container, "attempts": [], "restarts": 0, "ready": False,
             "timeout": timeout, "error": ""}
    if not container:
        facts["error"] = "the declared odoo service has no container; the duty stack is not up"
        return facts
    restarts = 0
    deadline = time.time() + timeout
    while True:
        state = base_readback(duty)
        if state["installed"]:
            facts["ready"] = True
            facts["state"] = state
            return facts
        started = entrypoint_startup_facts(duty, container)
        decision = base_bootstrap_plan(state["installed"], started["finished"], restarts)
        facts["attempts"].append({"base_state": state["state"],
                                  "module_table": state["module_table"],
                                  "entrypoint_finished": started["finished"],
                                  "attempt_failed": started["attempt_failed"],
                                  "decision": decision,
                                  "error": state["error"] or started["error"]})
        if decision == "give_up":
            facts["error"] = ("the application's own base bootstrap finished without installing "
                              "base; refusing to start a second initializer in the same database")
            return facts
        if decision == "restart":
            restarted = run(["docker", "restart", container], timeout=300)
            restarts += 1
            facts["restarts"] = restarts
            facts["restart"] = {"command": "docker restart %s" % container,
                                "returncode": restarted.returncode}
            if restarted.returncode:
                facts["error"] = "the application container did not restart: %s" % (
                    (restarted.stderr or restarted.stdout or "").strip()[:300],)
                return facts
            deadline = time.time() + timeout
            continue
        if time.time() >= deadline:
            facts["error"] = ("base was still not installed after %ss; refusing to install while "
                              "another initializer is in flight" % (timeout,))
            return facts
        time.sleep(poll)


def install_modules(duty, modules=None, *, restart_serving=True):
    """Install the declared module set into the duty, without demo data.

    The declared set is a *minimum* the entry must prove present, not a claim
    that nothing else may be installed: a kernel-only duty is enforced by the
    separate "no industry module" fact, and a business duty legitimately carries
    more than the modules an ops entry names.
    """
    modules = list(duty["stack"]["modules"] if modules is None else modules)
    if not modules:
        return {"skipped": "the declaration installs no module on this duty"}
    container = service_container(duty, "odoo")
    if not container:
        return {"error": "the declared odoo service is not running; start the duty stack first"}
    base = base_readback(duty)
    if not base["installed"]:
        # Fail closed rather than become the second initializer: installing a
        # module set into a database whose own base install is unfinished is
        # how the 2026-10-15 duty was left half built, and a half built duty is
        # reported by nothing except the missing module states read back below.
        return {"container": container, "modules": modules, "base_state": base,
                "error": "the duty's base module is not installed (state %r); refusing to install "
                         "while the application's own bootstrap owns this database"
                         % (base["state"],)}
    command = ["docker", "exec", container, "odoo",
               "-c", "/var/lib/odoo/odoo.conf", "-d", duty["database"],
               "-i", ",".join(modules),
               "--without-demo=all", "--stop-after-init", "--no-http",
               "--workers=0", "--max-cron-threads=0", "--logfile=/dev/stdout"]
    result = run(command, cwd=OPS_ROOT, timeout=3600)
    entry = {"container": container, "modules": modules, "returncode": result.returncode,
             "tail": ((result.stdout or "") + (result.stderr or "")).strip()[-1200:]}
    if result.returncode == 0 and restart_serving:
        # The serving process holds its own registry, so it is restarted before
        # the module facts are read back: reporting an installed module from a
        # process that has not loaded it would be a claim, not an observation.
        restart = run(["docker", "restart", container], cwd=OPS_ROOT, timeout=300)
        entry["restart"] = {"command": "docker restart %s" % container,
                            "returncode": restart.returncode}
        waited = run(compose_base(duty) + ["up", "-d", "--wait", "odoo"], cwd=OPS_ROOT, timeout=900)
        entry["wait"] = {"returncode": waited.returncode,
                         "error": (waited.stderr or waited.stdout or "").strip()[-400:]}
    return entry


def install_customer_modules(duty, identity):
    """Use the platform's company preparation step before any industry data loads."""
    kernel = install_modules(duty, ["smart_core"], restart_serving=False)
    if kernel.get("returncode") != 0:
        return {"error": "customer kernel install failed", "kernel": kernel}

    container = kernel["container"]
    program = "\n".join([
        "from odoo.addons.smart_core.models.platform_tenant_management import _prepare_customer_business_company",
        "assert env.cr.dbname == %r, 'CUSTOMER_INSTALL_DATABASE_MISMATCH'" % duty["database"],
        "_prepare_customer_business_company(env.cr.dbname, company_name=%r, admin_login=%r)"
        % (identity["company_name"], identity["admin_login"]),
        "print('DAILY_CUSTOMER_COMPANY_PREPARED')",
    ])
    command = ["docker", "exec", "-i", container, "odoo", "shell",
               "-c", "/var/lib/odoo/odoo.conf", "-d", duty["database"],
               "--no-http", "--workers=0", "--max-cron-threads=0"]
    result = run(command, input=program, cwd=OPS_ROOT, timeout=300)
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode or "DAILY_CUSTOMER_COMPANY_PREPARED" not in output.splitlines():
        return {"error": "customer company preparation failed", "kernel": kernel,
                "company": {"returncode": result.returncode, "tail": output.strip()[-1200:]}}

    remaining = [name for name in duty["stack"]["modules"] if name != "smart_core"]
    installation = install_modules(duty, remaining)
    return dict(installation, kernel=kernel, company_prepared=True)


def demo_seed_scope(duty):
    """The demo-data switch as the *running container* carries it.

    The seed chain's own guard refuses a database, an environment or a switch it
    cannot see. Reading the same three facts back from the container is what
    keeps a declaration that says "this duty may carry demo data" from being
    satisfied by an env file the container never received -- the 2026-10-16
    defect shape, one layer down.
    """
    container = service_container(duty, "odoo")
    facts = {"container": container, "environment": "", "allow_demo_data": "",
             "password_present": False, "error": ""}
    if not container:
        facts["error"] = "the declared odoo service is not running; start the duty stack first"
        return facts
    for key in ("SC_ENVIRONMENT", "SC_ALLOW_DEMO_DATA"):
        facts[{"SC_ENVIRONMENT": "environment", "SC_ALLOW_DEMO_DATA": "allow_demo_data"}[key]] = (
            run(["docker", "exec", container, "printenv", key]).stdout or "").strip()
    presence = run(["docker", "exec", container, "sh", "-lc",
                    "if [ -n \"${SC_DEMO_USER_PASSWORD:-}\" ]; then echo present; else echo absent; fi"])
    # The value is never read back, let alone recorded: only whether the
    # container holds one, because the seed's guard needs it and the report must
    # not carry the secret it guards.
    facts["password_present"] = (presence.stdout or "").strip() == "present"
    return facts


def seed_demo(duty):
    """Run the *declared* demo-seed chain through the product's own stages.

    No step list of this entry's own, no fixture lane, and no direct write to a
    terminal state: the entry names the stages the declaration names and the
    product module decides what each stage does. The chain has two stages because
    the product's own full-demo loader has two -- the release scenario set, then
    the declared profile -- and the profile assumes the scenarios. Running the
    profile alone was the defect: the S69 payment step resolves a contract xmlid
    that only the scenario set creates, so the chain raised, nothing committed,
    and the declaration was left reading as seeded. The demo module's guard then
    re-checks the database, the environment and the explicit demo-data switch
    from inside the container, so a declaration that says "demo" and a container
    that cannot prove it disagree here rather than mid-seed.
    """
    seed = duty.get("demo_seed") or {}
    profile = str(seed.get("profile") or "")
    stages = [str(item) for item in (seed.get("stages") or [])]
    if duty.get("data_purpose") != DEMO_PURPOSE:
        return {"error": "this duty does not declare data_purpose=demo; it is never seeded"}
    if str(seed.get("carrier") or "") != DEMO_SEED_CARRIER:
        return {"error": "the declaration names no %s demo-seed carrier" % (DEMO_SEED_CARRIER,)}
    unknown = [item for item in stages if item not in DEMO_SEED_STAGES]
    if (not stages or unknown or len(set(stages)) != len(stages)
            or DEMO_SEED_PROFILE_STAGE not in stages):
        return {"error": "the declaration does not name a runnable %s stage list"
                         % (DEMO_SEED_CARRIER,),
                "stages": stages, "unknown": unknown, "known": list(DEMO_SEED_STAGES)}
    scope = demo_seed_scope(duty)
    if scope.get("error"):
        return {"error": scope["error"], "scope": scope}
    if scope.get("environment") != DEMO_PURPOSE or scope.get("allow_demo_data") != DEMO_ALLOWED_LITERAL:
        return {"error": "the running container does not carry the declared demo-data switch",
                "scope": scope}
    if not scope.get("password_present"):
        return {"error": "the running container carries no demo user password", "scope": scope}
    container = scope["container"]
    program = demo_seed_program(DEMO_SEED_CARRIER, stages)
    command = ["docker", "exec", "-i",
               "-e", "SC_DEMO_SEED_PROFILE=" + profile,
               "-e", "SC_DEMO_SEED_STAGES=" + ",".join(stages),
               container, "odoo", "shell", "-c", "/var/lib/odoo/odoo.conf",
               "-d", duty["database"], "--no-http", "--workers=0", "--max-cron-threads=0"]
    result = run(command, input=program, timeout=SEED_TIMEOUT)
    tail = ((result.stdout or "") + (result.stderr or "")).strip()
    executed = []
    for line in tail.splitlines():
        marker = "[demo.seed] executed="
        if marker in line:
            executed = [name for name in line.split(marker, 1)[1].strip().split(",") if name]
    entry = {"container": container, "carrier": DEMO_SEED_CARRIER, "profile": profile,
             "stages": stages, "returncode": result.returncode, "executed": executed,
             "tail": tail[-1200:], "scope": scope}
    if result.returncode or not executed:
        entry["error"] = "the declared demo-seed profile did not report an executed chain"
        return entry
    # The serving process holds its own registry and its own ACL/menu caches, so
    # it is restarted before anything claims the seeded rows are visible.
    restart = run(["docker", "restart", container], timeout=300)
    entry["restart"] = {"command": "docker restart %s" % container,
                        "returncode": restart.returncode}
    waited = run(compose_base(duty) + ["up", "-d", "--wait", "odoo"], timeout=900)
    entry["wait"] = {"returncode": waited.returncode,
                     "error": (waited.stderr or waited.stdout or "").strip()[-400:]}
    return entry


def module_facts(duty):
    """The declared modules' state, read from the duty's own cluster catalog.

    Read through the cluster rather than the application so the fact survives a
    stopped application, and read the industry modules unconditionally so a
    kernel-only duty cannot pass by having never installed anything at all.
    """
    facts = {"module_states": {}, "installed_industry_modules": [], "error": ""}
    container = duty["cluster"]["container"]
    declared = [str(item) for item in duty["stack"]["modules"]]
    present = run(["docker", "exec", container, "psql",
                   "-U", duty["cluster"]["maintenance_role"], "-d", duty["database"],
                   *PSQL_READBACK, "--command",
                   "SELECT to_regclass('public.ir_module_module') IS NOT NULL"])
    if present.returncode:
        facts["error"] = (present.stderr or present.stdout or "").strip()[:300]
        return facts
    if present.stdout.strip() != "t":
        return facts
    quoted = ",".join("'" + item.replace("'", "''") + "'" for item in declared) or "NULL"
    statement = (
        "SELECT name, state FROM ir_module_module WHERE name IN (%s) OR name LIKE '%s%%'"
        % (quoted, INDUSTRY_MODULE_PREFIX)
    )
    query = run(["docker", "exec", container, "psql",
                 "-U", duty["cluster"]["maintenance_role"], "-d", duty["database"],
                 *PSQL_READBACK, "--command", statement])
    if query.returncode:
        facts["error"] = (query.stderr or query.stdout or "").strip()[:300]
        return facts
    for line in (query.stdout or "").splitlines():
        name, _, state = line.partition("|")
        name = name.strip()
        if name in declared:
            facts["module_states"][name] = state.strip()
        if name.startswith(INDUSTRY_MODULE_PREFIX) and state.strip() == "installed":
            facts["installed_industry_modules"].append(name)
    facts["installed_industry_modules"].sort()
    return facts


def service_facts(duty):
    """Which of this duty's own compose services are running, by project label."""
    facts = {"project": duty["cluster"]["compose_project"], "running_services": [],
             "containers": {}, "module_states": {}, "installed_industry_modules": [],
             "error": ""}
    listing = run(["docker", "ps", "-a", "--filter",
                   "label=com.docker.compose.project=%s" % facts["project"],
                   "--format", "{{.Names}}|{{.Label \"com.docker.compose.service\"}}|{{.State}}"])
    if listing.returncode:
        facts["error"] = (listing.stderr or listing.stdout or "").strip()[:300]
        return facts
    for line in (listing.stdout or "").splitlines():
        parts = line.split("|")
        if len(parts) != 3:
            continue
        name, service, state = parts
        facts["containers"][service] = {"name": name, "state": state}
        if state == "running" and service not in facts["running_services"]:
            facts["running_services"].append(service)
    facts["running_services"].sort()
    facts.update(module_facts(duty))
    return facts


def privilege_statements(duty):
    """The declared application's access to its own database, as one list.

    Owning a database is not the same as being able to initialize it. Since
    PostgreSQL 15 the ``public`` schema is owned by ``pg_database_owner``, and
    on this cluster that implicit privilege does not reach the application role
    -- measured, not assumed: the declared owner of ``sc_platform_control`` was
    refused ``CREATE TABLE public.…``. The entry therefore states the access
    explicitly instead of relying on a mechanism it cannot observe, exactly as
    it already states CONNECT explicitly.
    """
    name = duty["database"]
    role = duty["database_role"]
    quoted_role = '"' + role.replace('"', '""') + '"'
    quoted_name = '"' + name.replace('"', '""') + '"'
    return [
        (name, "REVOKE CONNECT ON DATABASE %s FROM PUBLIC" % (quoted_name,)),
        (name, "GRANT CONNECT ON DATABASE %s TO %s" % (quoted_name, quoted_role)),
        (name, "GRANT USAGE, CREATE ON SCHEMA public TO %s" % (quoted_role,)),
    ]


def create_database(container, duty, password):
    name = duty["database"]
    role = duty["database_role"]
    maintenance_role = duty["cluster"]["maintenance_role"]
    quoted_role = '"' + role.replace('"', '""') + '"'
    quoted_name = '"' + name.replace('"', '""') + '"'
    statements = [
        ("postgres",
         "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '%s') THEN"
         " EXECUTE format('CREATE ROLE %%I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD %%L', '%s', '%s');"
         " END IF; END $$;" % (role, role, password.replace("'", "''"))),
        ("postgres",
         "CREATE DATABASE %s OWNER %s ENCODING 'UTF8' TEMPLATE template0" % (quoted_name, quoted_role)),
    ] + privilege_statements(duty)
    steps = []
    for database, statement in statements:
        result = run(["docker", "exec", "-i", container, "psql", "-U", maintenance_role,
                      "-d", database, "-v", "ON_ERROR_STOP=1", "-Atc", statement])
        steps.append({"statement": statement.split(" ")[0], "database": database,
                      "returncode": result.returncode,
                      "error": (result.stderr or "").strip()[:200]})
        if result.returncode:
            return steps
    return steps


def ensure_privileges(duty):
    """Re-assert the declared access before an application is asked to work.

    The statements are additive and idempotent, and they are re-asserted here
    because initialization is the first moment the duty's application has to
    succeed: a duty created before this statement existed must still reach the
    custody its declaration describes, and the alternative -- weakening the
    plan's assertion instead -- would hide the defect rather than close it.
    """
    container = duty["cluster"]["container"]
    steps = []
    for database, statement in privilege_statements(duty):
        result = run(["docker", "exec", "-i", container, "psql", "-U",
                      duty["cluster"]["maintenance_role"], "-d", database,
                      "-v", "ON_ERROR_STOP=1", "-Atc", statement])
        steps.append({"statement": statement.split(" ")[0], "database": database,
                      "returncode": result.returncode,
                      "error": (result.stderr or "").strip()[:200]})
        if result.returncode:
            break
    return {"steps": steps}


def capture_duty_recovery_point(duty):
    """Capture and *verify* a pre-upgrade point inside the duty's own namespace.

    An upgrade rewrites the duty's schema from the deployed source tree, so the
    entry may not start that write without a point it could return to -- and the
    point has to be verified rather than assumed. The dump is written into the
    duty's declared backup namespace, hashed, and then listed through the duty's
    own cluster with ``pg_restore --list`` so a truncated or unreadable artifact
    is reported here instead of discovered during a restore.
    """
    namespace = str((duty.get("storage") or {}).get("backup_namespace") or "").rstrip("/")
    if not namespace.startswith("/") or namespace == "/":
        return {"error": "the duty declares no absolute backup namespace"}
    container = duty["cluster"]["container"]
    database = duty["database"]
    role = duty["cluster"]["maintenance_role"]
    try:
        os.makedirs(namespace, mode=0o700, exist_ok=True)
    except OSError as error:
        return {"error": "the declared backup namespace is not writable: %s" % (error,)}
    identifier = "%s-%s-%s" % (
        database, time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()), secrets.token_hex(4))
    directory = os.path.join(namespace, identifier)
    if os.path.exists(directory):
        return {"error": "the intended recovery-point directory already exists"}
    os.makedirs(directory, mode=0o700)
    path = os.path.join(directory, "database.dump")
    dump = subprocess.run(
        ["docker", "exec", container, "pg_dump", "-U", role, "-Fc", "--no-owner", database],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=3600,
    )
    entry = {"namespace": namespace, "directory": directory, "path": path,
             "database": database, "bytes": len(dump.stdout or b""),
             "returncode": dump.returncode, "verified": False,
             "error": (dump.stderr or b"").decode(errors="replace").strip()[:300]}
    if dump.returncode or not dump.stdout:
        entry["error"] = entry["error"] or "pg_dump produced no artifact"
        return entry
    with open(path, "wb") as stream:
        stream.write(dump.stdout)
    os.chmod(path, 0o600)
    entry["sha256"] = hashlib.sha256(dump.stdout).hexdigest()
    listing = subprocess.run(
        ["docker", "exec", "-i", container, "pg_restore", "--list"],
        input=dump.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
        timeout=900,
    )
    entries = [
        line for line in (listing.stdout or b"").decode(errors="replace").splitlines()
        if line.strip() and not line.startswith(";")
    ]
    entry["restore_entries"] = len(entries)
    entry["verified"] = listing.returncode == 0 and bool(entries)
    if not entry["verified"]:
        entry["error"] = (listing.stderr or b"").decode(errors="replace").strip()[:300] or (
            "the captured artifact does not list as a restorable archive")
    return entry


def upgrade_declared_modules(duty):
    """Upgrade exactly the module set the declaration names, then read it back.

    ``-u`` on a name that is not installed would install it, so the entry takes
    no module argument of its own: the set comes from the reviewed declaration,
    which is the same set ``--phase initialize`` installs and the plan asserts is
    present. The serving process holds its own registry, so it is restarted
    before the module versions are read back -- reporting an upgrade from a
    process that has not loaded it would be a claim, not an observation.
    """
    modules = [str(item) for item in duty["stack"]["modules"]]
    if not modules:
        return {"error": "the declaration names no module to upgrade on this duty"}
    container = service_container(duty, "odoo")
    if not container:
        return {"error": "the declared odoo service is not running; start the duty stack first"}
    command = ["docker", "exec", container, "odoo",
               "-c", "/var/lib/odoo/odoo.conf", "-d", duty["database"],
               "-u", ",".join(modules), "--without-demo=all", "--stop-after-init",
               "--no-http", "--workers=0", "--max-cron-threads=0", "--logfile=/dev/stdout"]
    result = run(command, timeout=3600)
    output = ((result.stdout or "") + (result.stderr or "")).strip()
    entry = {"container": container, "modules": modules, "returncode": result.returncode,
             "upgraded": result.returncode == 0,
             "tail": failure_tail(output)}
    if result.returncode == 0:
        restart = run(["docker", "restart", container], timeout=300)
        entry["restart"] = {"command": "docker restart %s" % container,
                            "returncode": restart.returncode}
        waited = run(compose_base(duty) + ["up", "-d", "--wait", "odoo"], timeout=900)
        entry["wait"] = {"returncode": waited.returncode,
                         "error": (waited.stderr or waited.stdout or "").strip()[-400:]}
        entry["module_states"] = module_facts(duty).get("module_states", {})
    return entry


def failure_tail(output, limit=50000):
    """Keep the complete failure tail, including an exception chain."""
    text = str(output or "").strip()
    return text[-limit:]


def duty_entry(duty):
    """Observe one duty, mutating it only in the phase that declares a mutation."""
    wants_creation = duty["custody"]["role_compliance"] == "to_be_created"
    wants_initialization = duty["custody"].get("service_face") == "to_be_initialized"
    entry = {"duty": duty["duty"], "cluster": None, "custody": None, "stack": None,
             "create": None, "bootstrap": None, "privileges": None, "initialize": None,
             "refresh": None, "upgrade": None, "seed": None, "recreate": None,
             "recovery_point": None, "route": None,
             "service": None, "application_config": None,
             "application_credential": None, "error": ""}
    if MODE == "apply" and PHASE == "recreate":
        # A rebuild is the one phase that removes rows no other phase can
        # restore, so it is judged before it starts: the duty's purpose and
        # carrier must allow it, and a *verified* recovery point must exist
        # before the drop. Every later step is the same governed sequence a
        # fresh initialization uses -- declared stack, container base
        # bootstrap, declared modules, declared demo chain -- so a rebuild can
        # never produce a duty that a first build could not.
        reason = recreate_refusal(duty, PAYLOAD.get("protected_historic_sources") or [])
        if reason:
            entry["recreate"] = {"error": reason}
        else:
            entry["recovery_point"] = capture_duty_recovery_point(duty)
            if entry["recovery_point"].get("verified") is not True:
                entry["recreate"] = {
                    "error": "no verified recovery point precedes the rebuild",
                    "recovery_point": entry["recovery_point"],
                }
            else:
                entry["recreate"] = recreate_database(duty)
                if not entry["recreate"].get("error"):
                    entry["stack"] = materialise_stack_files(duty)
                    entry["stack"]["start"] = start_services(duty)
                    container = service_container(duty, "odoo")
                    restarted = run(["docker", "restart", container], cwd=OPS_ROOT, timeout=300)
                    entry["recreate"]["restart"] = {
                        "command": "docker restart %s" % (container,),
                        "returncode": restarted.returncode,
                    }
                    entry["bootstrap"] = await_base_bootstrap(duty)
                    entry["privileges"] = ensure_privileges(duty)
                    entry["initialize"] = install_modules(duty)
                    entry["seed"] = seed_demo(duty)
                    entry["route"] = start_route(duty)
    if PHASE == "reset":
        # Customer reset owns only the database/application face. The signed
        # first-business bootstrap is applied by the caller after this entry
        # returns; this phase must never invent a demo seed or business data.
        reason = reset_refusal(duty, PAYLOAD.get("protected_historic_sources") or [])
        if reason:
            entry["recreate"] = {"error": reason}
        else:
            observation = observe_customer_reset(duty)
            entry["reset_observation"] = observation
            if MODE == "apply":
                if observation["state"] == "physical_complete":
                    reset_customer_database(duty, entry, observation)
                else:
                    report["writes"] = True
                    ensure_ops_root()
                    lock_name = duty["cluster"]["container"] + "/" + duty["database"]
                    lock_path = os.path.join(OPS_ROOT, "reset-" + hashlib.sha256(lock_name.encode()).hexdigest() + ".lock")
                    with open(lock_path, "a") as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX)
                        reset_customer_database(duty, entry, observe_customer_reset(duty))
    if MODE == "apply" and PHASE in ("stack", "all"):
        if wants_creation:
            entry["stack"] = materialise_stack_files(duty)
            entry["stack"]["start"] = start_cluster(duty)
        else:
            entry["stack"] = {"skipped": "custody is not to_be_created; an existing duty stack is "
                                         "never restarted or re-rendered by this entry"}
    if MODE == "apply" and PHASE == "initialize":
        identity = PAYLOAD.get("customer_initialize_identity")
        is_customer = duty["data_purpose"] == "customer"
        if not wants_initialization:
            entry["initialize"] = {
                "error": "the declaration does not say service_face=to_be_initialized; this entry "
                         "never brings up or installs into a duty nobody declared as uninitialized"}
        elif is_customer and not identity:
            entry["initialize"] = {"error": "customer initialization requires a verified company identity"}
        else:
            entry["stack"] = materialise_stack_files(duty)
            entry["stack"]["start"] = start_services(duty)
            # One initializer at a time: the container installs base itself, and
            # this wait is what keeps the entry from installing the declared set
            # while that attempt is still running.
            entry["bootstrap"] = await_base_bootstrap(duty)
            entry["privileges"] = ensure_privileges(duty)
            if is_customer:
                binding = begin_customer_instance(
                    duty, "provision", "initialize:" + PAYLOAD["source_revision"],
                )
                entry["instance_binding"] = binding
                entry["initialize"] = install_customer_modules(duty, identity)
            else:
                entry["initialize"] = install_modules(duty)
            if entry["initialize"].get("returncode") == 0 or entry["initialize"].get("skipped"):
                if is_customer:
                    entry["instance_binding"] = bind_customer_instance(duty, binding)
                entry["route"] = start_route(duty)
    entry["cluster"] = cluster_facts(duty["cluster"]["container"], duty)
    if entry["cluster"].get("present") and entry["cluster"].get("running"):
        entry["custody"] = database_facts(duty["cluster"]["container"], duty)
    else:
        entry["custody"] = {"database_present": False, "database_owner": "",
                            "allow_connections": None, "role_present": False,
                            "role_superuser": None, "role_createdb": None,
                            "role_createrole": None, "role_canlogin": None,
                            "public_connects": None, "database_role_connects": None,
                            "error": "cluster container is not running"}
    if MODE == "apply" and PHASE in ("database", "all"):
        if not (entry["cluster"].get("present") and entry["cluster"].get("running")):
            entry["create"] = {"error": "cluster container is not running; start the duty stack first"}
        elif not wants_creation:
            entry["create"] = {"skipped": "custody is not to_be_created; no role or database is created"}
        elif entry["custody"].get("database_present"):
            entry["create"] = {"error": "the declared to-be-created database is already present; "
                                         "refusing to mutate an existing duty"}
        elif entry["custody"].get("role_present") and (
                not entry["custody"].get("role_canlogin")
                or entry["custody"].get("role_superuser")
                or entry["custody"].get("role_createdb")
                or entry["custody"].get("role_createrole")):
            entry["create"] = {"error": "the declared application role already exists with attributes "
                                         "that violate least privilege; refusing to reuse it implicitly"}
        else:
            password = read_env_file(credentials_path(duty)).get("DB_PASSWORD", "")
            if not password:
                entry["create"] = {"error": "the governed credential material is missing; run the stack phase"}
            else:
                entry["create"] = {"steps": create_database(duty["cluster"]["container"], duty, password)}
                entry["custody"] = database_facts(duty["cluster"]["container"], duty)
    if MODE == "apply" and PHASE == "refresh":
        # A refresh re-renders the *reviewed* stack into a duty that already
        # serves, so that the running container reads the environment the
        # declaration names. It creates no cluster object and installs no
        # module, which is why it is its own phase instead of a flag on
        # ``initialize``.
        reason = refresh_refusal(
            duty,
            cluster_running=bool(entry["cluster"].get("present") and entry["cluster"].get("running")),
        )
        if reason:
            entry["refresh"] = {"error": reason}
        else:
            entry["stack"] = materialise_stack_files(duty)
            entry["stack"]["start"] = start_services(duty)
            entry["route"] = start_route(duty, wait_for_application=False)
            entry["refresh"] = {"stack_sha256": entry["stack"]["compose_sha256"],
                                "services": [str(item) for item in duty["stack"]["services"]]}
    if MODE == "apply" and PHASE == "upgrade":
        # An upgrade is the only phase that rewrites a serving duty's schema
        # from the deployed source tree, so it is guarded twice: the refusal
        # table decides whether this duty may be rewritten at all, and a
        # verified recovery point has to exist before the rewrite starts.
        reason = upgrade_refusal(
            duty,
            cluster_running=bool(entry["cluster"].get("present") and entry["cluster"].get("running")),
            base_installed=bool(base_readback(duty).get("installed")),
        )
        if reason:
            entry["upgrade"] = {"error": reason}
        else:
            entry["recovery_point"] = capture_duty_recovery_point(duty)
            if entry["recovery_point"].get("error") or not entry["recovery_point"].get("verified"):
                entry["upgrade"] = {
                    "error": "the pre-upgrade recovery point was not captured and verified: %s"
                             % (entry["recovery_point"].get("error") or "unverified",)}
            else:
                entry["upgrade"] = upgrade_declared_modules(duty)
    if MODE == "apply" and PHASE == "seed":
        # Seeding writes business rows, so it only runs against a duty that
        # already carries the declared module set: the chain lives inside that
        # module, and the guard below refuses rather than seeding a duty whose
        # declaration has not been installed yet.
        declared_modules = [str(item) for item in duty["stack"]["modules"]]
        observed_modules = module_facts(duty).get("module_states") or {}
        missing = [name for name in declared_modules if observed_modules.get(name) != "installed"]
        if not (entry["cluster"].get("present") and entry["cluster"].get("running")):
            entry["seed"] = {"error": "the duty cluster is not running; seeding needs a serving duty"}
        elif not base_readback(duty).get("installed"):
            entry["seed"] = {"error": "the duty's base module is not installed; refusing to seed "
                                       "an uninitialized duty"}
        elif missing:
            entry["seed"] = {"error": "the declared module set is not installed on this duty",
                             "missing_modules": missing, "observed": observed_modules}
        else:
            entry["seed"] = seed_demo(duty)
    entry["service"] = service_facts(duty)
    if "odoo" in [str(item) for item in duty["stack"]["services"]]:
        entry["application_config"] = application_config_facts(duty)
    entry["runtime_identity"] = duty_runtime_identity(duty)
    if (entry["cluster"].get("present") and entry["cluster"].get("running")
            and entry["custody"].get("database_present")
            and entry["custody"].get("role_present")):
        entry["application_credential"] = application_credential_facts(duty)
        login = (PAYLOAD.get("published_face_principals") or {}).get(duty["duty"])
        if login:
            entry["published_face_principal"] = published_face_principal_readback(duty, login)
    return entry


def duty_runtime_identity(duty):
    """The identity one duty's route must publish, and the artifact behind it.

    ``SC_SOURCE_REVISION`` and ``FRONTEND_BUILD_SHA256`` are the two facts
    ``/api/runtime-version`` answers with, and they move independently: a merge
    that changes no frontend source advances the revision while the served
    artifact keeps its generation. The revision is the payload's own review
    input; the artifact fingerprint is read from the duty's declared output
    directory, where the governed build entry writes it. Recording both beside
    the container's own environment is what lets the verdict compare a
    *published* identity with the declared one instead of trusting the render.
    """
    served = frontend_build_facts(duty)
    product_version = duty_product_version(read_env_file(credentials_path(duty)), served)
    return {
        "declared": {
            "SC_PRODUCT_VERSION": str(product_version),
            "SC_SOURCE_REVISION": str(PAYLOAD["source_revision"]),
            "FRONTEND_BUILD_SHA256": served.get("served_build_sha256") or "",
        },
        "served_build_sha256": served.get("served_build_sha256") or "",
        "build_env_build_sha256": served.get("build_env_build_sha256") or "",
        "artifact_path": served.get("artifact_path") or "",
        "fingerprint_error": served.get("fingerprint_error") or "",
        "pointer": served.get("path") or "",
    }


def salvage_entry(duty, error):
    """Read a failed duty back instead of losing the whole payload to a traceback.

    An entry that raised is not an entry that did nothing: the mutation may have
    partly happened. Reporting the failure together with the facts observed
    after it is what keeps "the outcome is unknown" from becoming "the outcome
    is unrecorded".
    """
    entry = {"duty": duty["duty"], "cluster": None, "custody": None, "stack": None,
             "create": None, "bootstrap": None, "privileges": None, "initialize": None,
             "refresh": None, "upgrade": None, "seed": None, "recreate": None,
             "recovery_point": None, "route": None,
             "service": None, "application_config": None,
             "application_credential": None, "error": "%s: %s" % (type(error).__name__, error)}
    try:
        entry["cluster"] = cluster_facts(duty["cluster"]["container"], duty)
        entry["service"] = service_facts(duty)
        if "odoo" in [str(item) for item in duty["stack"]["services"]]:
            entry["application_config"] = application_config_facts(duty)
        entry["application_credential"] = application_credential_facts(duty)
    except Exception as readback:
        entry["readback_error"] = "%s: %s" % (type(readback).__name__, readback)
    return entry


binding_error = ""
if MODE == "apply" and "managed_instances" in PAYLOAD:
    reviewed_instances = PAYLOAD["managed_instances"]
    try:
        previous_instances = b""
        if os.path.exists(reviewed_instances["path"]):
            with open(reviewed_instances["path"], "rb") as source:
                previous_instances = source.read()
        assert_managed_instance_scope(reviewed_instances, previous_instances)
        if PHASE == "reset" and hashlib.sha256(previous_instances).hexdigest() != reviewed_instances["sha256"]:
            raise RuntimeError("customer reset requires its reviewed duty binding to already be present")
    except (OSError, ValueError, RuntimeError) as error:
        binding_error = str(error)

if binding_error:
    report["managed_instances"] = {"wrote": False, "error": binding_error}
else:
    for duty in PAYLOAD["duties"]:
        try:
            report["duties"].append(duty_entry(duty))
        except Exception as error:
            report["duties"].append(salvage_entry(duty, error))

    report["frontend_build"] = frontend_build_facts()
    report["managed_instances"] = materialise_managed_instances(read_only=PHASE == "reset")
    if PHASE != "reset":
        report["writes"] = MODE == "apply"
print(MARKER + json.dumps(report, ensure_ascii=False, sort_keys=True))
'''


def demo_seed_program(carrier, stages):
    """The declared demo chain, as the product's own functions, in declared order.

    The entry names no step of its own: every stage is a call into the carrier
    the declaration names. An unknown stage raises inside the container instead
    of being skipped, so a declaration that drifted from the product cannot
    report a shorter chain as a completed one. It is defined here, outside the
    embedded program, and injected by ``render_remote_program`` so that the
    chain text is unit tested rather than only assembled.
    """
    lines = [
        "import os",
        "from odoo.addons.%s.tools.scenario_loader import load_release_seed" % (carrier,),
        "from odoo.addons.%s.seed import run_steps" % (carrier,),
        "profile = 'profile:' + os.environ['SC_DEMO_SEED_PROFILE']",
        "executed = []",
        "for stage in os.environ['SC_DEMO_SEED_STAGES'].split(','):",
        "    if stage == 'release_seed':",
        "        load_release_seed(env, mode='update')",
        "        executed.append('release_seed')",
        "    elif stage == 'profile':",
        "        executed.extend(run_steps(env, profile))",
        "    else:",
        "        raise RuntimeError('unknown declared demo-seed stage: ' + stage)",
        "env.cr.commit()",
        "print('[demo.seed] executed=%s' % ','.join(executed))",
    ]
    return "\n".join(lines) + "\n"


def base_bootstrap_plan(base_installed, entrypoint_finished, restarts):
    """How the entry reaches base installed with exactly one initializer.

    The container is its own initializer: its entrypoint installs ``base`` and
    only then execs the server. The entry may therefore never install into a
    duty while that attempt is still in flight -- the 2026-10-15 defect was two
    initializers colliding on ``ir_actions`` inside one fresh database, which
    left the duty half built.

    ``entrypoint_finished`` is read from *this* startup's own log, so it says
    that an attempt is over rather than merely that one once happened. A
    finished attempt that did not install base is retried once by restarting
    the container, because a restart must never interrupt a live attempt; a
    second finished failure is reported instead of looped.
    """
    if base_installed:
        return "ready"
    if not entrypoint_finished:
        return "wait"
    if restarts < 1:
        return "restart"
    return "give_up"


def refresh_refusal(duty, *, cluster_running):
    """Why ``--phase refresh`` must not touch this duty, or an empty string.

    Refresh re-renders a reviewed stack definition into a duty that already
    serves, so that the running container reads the environment that definition
    declares. It is neither a creation nor an initialization, and it therefore
    refuses every duty whose declaration has not already reached the serving
    face: an uninitialized duty belongs to ``initialize``, and refreshing around
    a duty that is still declared ``to_be_created`` would recreate a stack for a
    database nobody has made yet.
    """
    if duty["custody"].get("role_compliance") == "to_be_created":
        return ("the declaration still says the duty is to be created; create it through the "
                "stack phase first")
    declared_face = str(duty["custody"].get("service_face") or "")
    if declared_face != "initialized":
        return ("the declaration says service_face=%r; refresh only re-renders a duty that "
                "already serves, and the initialize phase owns the uninitialized face"
                % (declared_face,))
    if not cluster_running:
        return ("the duty cluster is not running; refusing to re-render a stack whose cluster "
                "cannot be observed")
    return ""


def upgrade_refusal(duty, *, cluster_running, base_installed):
    """Why ``--phase upgrade`` must not touch this duty, or an empty string.

    ``upgrade`` rewrites the declared module set of a duty that already serves
    from the deployed source tree. That is a schema write, not a re-render, so it
    refuses everything a refresh refuses and additionally refuses a duty whose
    own bootstrap never finished installing ``base``: running migrations against
    a half-built database is how a duty becomes unreadable by everything,
    including the entry that broke it.
    """
    if duty["custody"].get("role_compliance") == "to_be_created":
        return ("the declaration still says the duty is to be created; create it through the "
                "stack phase first")
    declared_face = str(duty["custody"].get("service_face") or "")
    if declared_face != "initialized":
        return ("the declaration says service_face=%r; upgrade only rewrites a duty that already "
                "serves, and the initialize phase owns the uninitialized face" % (declared_face,))
    if not cluster_running:
        return ("the duty cluster is not running; refusing to upgrade a duty whose cluster cannot "
                "be observed")
    if not base_installed:
        return ("the duty's own base module is not installed; refusing to run migrations against "
                "a database whose bootstrap never finished")
    if not [str(item) for item in duty["stack"]["modules"]]:
        return "the declaration names no module to upgrade on this duty"
    return ""


def recreate_refusal(duty, protected_sources):
    """Why ``--phase recreate`` must not rebuild this duty, or an empty string.

    A rebuild drops business rows and cannot be undone from the entry itself,
    so it is narrowed twice. First by purpose: only a duty the declaration calls
    ``data_purpose=demo`` may be rebuilt from demo seed, because a customer or
    platform duty's rows are not reproducible from the product's demo chain.
    Second by *carrier*: the declaration's preserved historic sources are
    matched on their compose project, container and data volume, never on the
    database name -- the pre-governance source and the rebuilt demo duty are both
    called ``sc_demo``, and that shared name is exactly why a name alone must
    never identify a target.
    """
    if str(duty.get("data_purpose") or "") != DEMO_PURPOSE:
        return ("the duty declares data_purpose=%r; only a demo duty may be rebuilt from "
                "the product's demo chain" % (duty.get("data_purpose") or "",))
    carrier = duty.get("cluster") or {}
    for source in protected_sources or []:
        if not isinstance(source, dict):
            continue
        cluster = source.get("cluster") or {}
        if (
            (cluster.get("compose_project")
             and cluster.get("compose_project") == carrier.get("compose_project"))
            or (cluster.get("container")
                and cluster.get("container") == carrier.get("container"))
            or (cluster.get("data_volume")
                and cluster.get("data_volume") == carrier.get("data_volume"))
        ):
            return ("the duty's carrier is a preserved historic source (%s); it is never "
                    "rebuilt" % (source.get("source_id") or source.get("database") or "unnamed",))
    seed = duty.get("demo_seed") or {}
    if str(seed.get("carrier") or "") != DEMO_SEED_CARRIER:
        return "the declaration names no %s demo-seed carrier" % (DEMO_SEED_CARRIER,)
    if not [str(item) for item in duty["stack"]["modules"]]:
        return "the declaration names no module to install on the rebuilt duty"
    return ""


def reset_refusal(duty, protected_sources):
    """Why a customer tenant reset must not run, or an empty string.

    A reset is narrower than a generic customer-data operation: it is allowed
    only for a declared, serving development customer duty and must be followed
    by the signed first-business bootstrap. The carrier check is the same one
    used by demo rebuild so a preserved source can never be selected by name.
    """
    if str(duty.get("data_purpose") or "") != "customer":
        return (
            "the duty declares data_purpose=%r; customer reset accepts only a "
            "customer dev duty" % (duty.get("data_purpose") or "",)
        )
    if not str(duty.get("database") or "").endswith("_dev"):
        return "customer reset is limited to a *_dev development tenant database"
    if "-dev" not in str(duty.get("environment_id") or ""):
        return "customer reset requires a declared development environment_id"
    if str((duty.get("custody") or {}).get("service_face") or "") != "initialized":
        return "customer reset requires an initialized serving duty"
    if not [str(item) for item in ((duty.get("stack") or {}).get("modules") or [])]:
        return "the declaration names no module to install on the reset duty"
    carrier = duty.get("cluster") or {}
    for source in protected_sources or []:
        if not isinstance(source, dict):
            continue
        cluster = source.get("cluster") or {}
        if (
            (cluster.get("compose_project")
             and cluster.get("compose_project") == carrier.get("compose_project"))
            or (cluster.get("container")
                and cluster.get("container") == carrier.get("container"))
            or (cluster.get("data_volume")
                and cluster.get("data_volume") == carrier.get("data_volume"))
        ):
            return (
                "the duty's carrier is a preserved historic source (%s); it is "
                "never reset" % (source.get("source_id") or source.get("database") or "unnamed")
            )
    return ""


def prune_superseded_stack_files(ops_root, current_path):
    """Delete rendered duty stacks the reviewed definition has replaced.

    The rendered file name carries the digest of the definition it was rendered
    from, so a changed definition renders a *second* file. Every consumer
    resolves the stack by shape and refuses to proceed when more than one is
    present, so a re-render that leaves the superseded file behind would turn a
    successful refresh into a duty whose stack cannot be resolved at all.
    """
    removed = []
    for name in sorted(os.listdir(ops_root)):
        if not (name.startswith("duty-stack-") and name.endswith(".yml")):
            continue
        path = os.path.join(ops_root, name)
        if path == current_path:
            continue
        os.unlink(path)
        removed.append(path)
    return removed


def _bootstrap_wait(payload, key, default):
    """The declared wait, with an explicit ``0`` kept as ``0``.

    A test that exercises the bound must be able to ask for no waiting at all;
    treating ``0`` as "unset" would silently restore the production wait and
    make the bound untested.
    """
    value = payload.get(key)
    return default if value is None else int(value)


def render_remote_program(payload):
    """Render the reviewed remote carrier for one payload.

    The payload carries booleans and a whole compose document, so it is embedded
    as a JSON *string literal* and decoded on the host: substituting the bare
    object would leave Python ``True``/``False``/``None`` out of reach, and a
    compose line could break the program text. Rendering is a separate function
    so the embedding itself can be unit tested instead of only the decision
    layer.
    """
    return REMOTE_PROGRAM.replace("__MARKER__", json.dumps(MARKER)).replace(
        "__PSQL_READBACK__", json.dumps(list(PSQL_READBACK)),
    ).replace(
        "__ENTRY_NAMESPACE_ALIAS_PATTERN__",
        textwrap.dedent(inspect.getsource(entry_namespace_alias_pattern)),
    ).replace(
        "__ROUTE_VERSION_FOR_ENTRY__",
        textwrap.dedent(inspect.getsource(route_version_for_entry)),
    ).replace(
        "__DECLARED_BIND_HOST__",
        textwrap.dedent(inspect.getsource(declared_bind_host)),
    ).replace(
        "__BASE_BOOTSTRAP_PLAN__", textwrap.dedent(inspect.getsource(base_bootstrap_plan)),
    ).replace(
        "__DEMO_SEED_PROGRAM__", textwrap.dedent(inspect.getsource(demo_seed_program)),
    ).replace(
        "__REFRESH_REFUSAL__", textwrap.dedent(inspect.getsource(refresh_refusal)),
    ).replace(
        "__UPGRADE_REFUSAL__", textwrap.dedent(inspect.getsource(upgrade_refusal)),
    ).replace(
        "__RECREATE_REFUSAL__", textwrap.dedent(inspect.getsource(recreate_refusal)),
    ).replace(
        "__RESET_REFUSAL__", textwrap.dedent(inspect.getsource(reset_refusal)),
    ).replace(
        "__PRUNE_SUPERSEDED_STACKS__",
        textwrap.dedent(inspect.getsource(prune_superseded_stack_files)),
    ).replace(
        "__BOOTSTRAP_TIMEOUT__", str(_bootstrap_wait(payload, "bootstrap_timeout",
                                                       BASE_BOOTSTRAP_TIMEOUT)),
    ).replace(
        "__BOOTSTRAP_POLL__", str(_bootstrap_wait(payload, "bootstrap_poll", BASE_BOOTSTRAP_POLL)),
    ).replace(
        "__PAYLOAD_JSON__",
        json.dumps(json.dumps(payload, ensure_ascii=False, sort_keys=True)),
    )


def remote_duties(ssh_host, payload, *, remote_head=None):
    program = render_remote_program(payload)
    upload = ssh(ssh_host, "cat > %s" % (shlex.quote(REMOTE_TMP),), input_bytes=program.encode("utf-8"))
    if upload.returncode:
        raise DutyError("remote program upload failed: %s" % (decode(upload)[:400],))
    executed = ssh(
        ssh_host,
        "python3 %s; rc=$?; rm -f %s; exit $rc" % (shlex.quote(REMOTE_TMP), shlex.quote(REMOTE_TMP)),
    )
    if executed.returncode:
        raise DutyError("remote duty %s failed: %s" % (payload["mode"], decode(executed)[:800]))
    result = marker_payload(decode(executed))
    if result is None:
        raise DutyError("no readback payload: %s" % (decode(executed)[-600:],))
    return result


# ----------------------------------------------------------------------
# evaluation
# ----------------------------------------------------------------------
def start_reached_every_declared_service(start):
    """Whether a start entry actually brought up what it was asked to start.

    The stack is brought up through two different shapes. ``stack``/``all`` start
    the cluster only, with :func:`start_cluster`, which returns one command and
    one return code. ``initialize``/``refresh`` start the declared services, with
    :func:`start_services`, which returns one step per stage because the cluster
    services have to be waited for before the first boot can be installed into.
    Reading only ``returncode`` made the initialize phase judge a step list it
    never produced, so a duty whose services did start was reported as "not
    created from the reviewed definition" for ever. The shape is resolved here,
    and an entry that reports no successful step is not a passed start: an empty
    step list means nothing was started, which is not the same as success.
    """
    steps = start.get("steps")
    if steps is not None:
        return bool(steps) and all(step.get("returncode") == 0 for step in steps)
    return start.get("returncode") == 0


def evaluate(duty, observation, declaration, *, phase="plan", initialize=False, upgrade=False,
             seed=False, recreate=False, reset=False, reset_plan=False):
    """Return the per-duty assertions that decide the verdict.

    The two phases ask different questions about the same observation. A plan
    asks whether the world still matches the declaration as written. An apply
    asks whether the duty now exists in its *target* shape, because the
    declaration legitimately still says ``to_be_created`` until the observed
    facts are written back into it; judging a freshly created duty against its
    own pre-write declaration would report a successful creation as a failure.
    """
    cluster = observation.get("cluster") or {}
    custody = observation.get("custody") or {}
    declared_cluster = duty["cluster"]
    declared_custody = duty["custody"]
    assertions = []

    def add(identifier, passed, detail):
        assertions.append({"id": identifier, "passed": bool(passed), "detail": detail})

    if str(observation.get("error") or "").strip():
        # An entry that raised is not an entry whose outcome is "as declared".
        # The 2026-10-16 rebuild proved the shape: the carrier refused the
        # credential identity, wrote nothing, and the verdict still said PASS
        # because the only remaining assertion ("the custody is absent as
        # declared") was true of the very fact that nothing had been created.
        # A salvaged error is therefore its own failing assertion, and the rest
        # of the duty is not judged against facts a failed entry never reached.
        add("duty_entry_completed_without_an_error", False,
            {"error": observation.get("error"),
             "readback_error": observation.get("readback_error", "")})
        return assertions

    if reset_plan:
        transition = observation.get("reset_observation") or {}
        add("the_reset_request_matches_the_registered_operation", bool(transition),
            {"state": transition.get("state"), "error": (observation.get("recreate") or {}).get("error")})
        if transition.get("state") == "pending":
            source = transition["binding"]["reset_source"]
            # A resumable reset owns an absent or incomplete replacement.
            # Keep the carrier and ownership checks in force while its face is rebuilt.
            add("the_pending_reset_matches_the_declared_postgresql_carrier",
                cluster.get("present") and cluster.get("running") and not cluster.get("error")
                and cluster.get("project") == declared_cluster["compose_project"]
                and cluster.get("data_volume_owner") == declared_cluster["data_volume"]
                and cluster.get("system_identifier") == source["system_id"]
                and (not declared_cluster.get("system_identifier")
                     or declared_cluster["system_identifier"] == source["system_id"])
                and not custody.get("error")
                and bool(custody.get("database_present")) == bool(transition["database_oid"])
                and custody.get("role_present") and custody.get("role_canlogin")
                and not custody.get("role_superuser") and not custody.get("role_createdb")
                and not custody.get("role_createrole")
                and (not transition["database_oid"] or custody.get("database_owner") == duty["database_role"]),
                {"database_oid": transition["database_oid"], "source_oid": source["database_oid"],
                 "cluster": cluster, "custody": custody})
            return assertions

    declared_compliance = declared_custody.get("role_compliance")
    wants_creation = declared_compliance == "to_be_created"
    creation_expected = wants_creation and phase == "apply"
    add("cluster_container_state_matches_declaration",
        (not wants_creation) or phase == "apply" or not cluster.get("present"),
        {"declared_to_be_created": wants_creation, "container_present": cluster.get("present"),
         "phase": phase})
    if cluster.get("present"):
        add("cluster_compose_project_matches_declaration",
            cluster.get("project") == declared_cluster.get("compose_project"),
            {"observed": cluster.get("project"), "declared": declared_cluster.get("compose_project")})
        add("cluster_data_volume_matches_declaration",
            cluster.get("data_volume_owner") == declared_cluster.get("data_volume"),
            {"observed": cluster.get("data_volume_owner"), "declared": declared_cluster.get("data_volume")})
        declared_identifier = str(declared_cluster.get("system_identifier") or "")
        if declared_identifier and cluster.get("system_identifier"):
            add("cluster_system_identifier_matches_declaration",
                cluster["system_identifier"] == declared_identifier,
                {"observed": cluster["system_identifier"], "declared": declared_identifier})
        if cluster.get("running"):
            add("cluster_catalog_is_readable_by_the_declared_maintenance_role",
                not cluster.get("error"),
                {"maintenance_role": declared_cluster.get("maintenance_role"),
                 "error": cluster.get("error")})

    stack = observation.get("stack")
    if wants_creation and stack is not None:
        if stack.get("skipped"):
            add("stack_definition_is_the_reviewed_one", False,
                {"skipped": stack.get("skipped"),
                 "note": "a to-be-created duty must be rendered and started by this entry"})
        else:
            observed_keys = stack.get("env_keys") or {}
            expected_keys = {
                "DUTY_NAME": duty["duty"],
                "COMPOSE_PROJECT_NAME": declared_cluster.get("compose_project"),
                "DB_NAME": duty["database"],
                "DB_USER": duty["database_role"],
                "DB_MAINTENANCE_USER": declared_cluster.get("maintenance_role"),
                "DB_DATA": declared_cluster.get("data_volume"),
                "REDIS_DATA": duty["storage"]["redis_data_volume"],
                "ODOO_DATA": duty["storage"]["odoo_data_volume"],
                "ODOO_DBFILTER": duty["dbfilter"],
                "ODOO_PORT": str(duty["routing"]["odoo_loopback_port"]),
                "NGINX_PORT": str(duty["routing"]["nginx_host_port"]),
                "LIST_DB": "false",
                "SC_ALLOW_DEMO_DATA": (
                    DEMO_ALLOWED_LITERAL if duty.get("data_purpose") == DEMO_PURPOSE
                    else DEMO_FORBIDDEN_LITERAL
                ),
            }
            add("stack_environment_matches_declaration",
                all(observed_keys.get(key) == value for key, value in expected_keys.items()),
                {"observed": observed_keys, "declared": expected_keys})
            add("stack_environment_has_no_unresolved_placeholder",
                not stack.get("unresolved_placeholders"),
                {"unresolved": stack.get("unresolved_placeholders")})
            add("stack_secret_material_is_not_world_readable",
                stack.get("env_mode") == "0o600" and stack.get("credentials_mode") == "0o600",
                {"env_mode": stack.get("env_mode"),
                 "credentials_mode": stack.get("credentials_mode")})
            start = stack.get("start") or {}
            add("stack_was_created_from_the_reviewed_definition",
                start_reached_every_declared_service(start)
                and stack.get("compose_path", "") in (cluster.get("config_files") or ""),
                {"start_returncode": start.get("returncode"),
                 "start_steps": [step.get("returncode") for step in (start.get("steps") or [])],
                 "start_error": start.get("error"),
                 "compose_path": stack.get("compose_path"),
                 "container_config_files": cluster.get("config_files")})
    if not (cluster.get("present") and cluster.get("running")):
        if creation_expected:
            # A creating phase that reports the duty still absent did not do what
            # it was asked to do. "Absent" only matches a to-be-created
            # declaration while nothing was supposed to create it.
            add("created_duty_landed_the_declared_custody", False,
                {"present": cluster.get("present"), "running": cluster.get("running"),
                 "error": cluster.get("error"), "phase": phase})
        else:
            add("custody_absent_as_declared", not declared_custody.get("database_present"),
                {"declared_database_present": declared_custody.get("database_present"), "phase": phase})
        return assertions

    if creation_expected:
        add("created_database_is_present", custody.get("database_present"),
            {"observed": custody.get("database_present")})
        add("created_role_is_present", custody.get("role_present"),
            {"observed": custody.get("role_present")})
    else:
        add("custody_database_presence_matches_declaration",
            bool(custody.get("database_present")) == bool(declared_custody.get("database_present")),
            {"observed": custody.get("database_present"), "declared": declared_custody.get("database_present")})
        add("custody_role_presence_matches_declaration",
            bool(custody.get("role_present")) == bool(declared_custody.get("database_role_present")),
            {"observed": custody.get("role_present"), "declared": declared_custody.get("database_role_present")})
    if not custody.get("database_present"):
        return assertions

    if declared_compliance == "compliant" or creation_expected:
        add("application_role_is_least_privilege",
            custody.get("role_present") and custody.get("role_canlogin")
            and not custody.get("role_superuser") and not custody.get("role_createdb")
            and not custody.get("role_createrole"),
            {"superuser": custody.get("role_superuser"), "createdb": custody.get("role_createdb"),
             "createrole": custody.get("role_createrole"), "canlogin": custody.get("role_canlogin")})
        add("application_role_owns_its_database",
            custody.get("database_owner") == duty["database_role"],
            {"observed": custody.get("database_owner"), "declared": duty["database_role"]})
        add("public_cannot_connect",
            custody.get("public_connects") is False,
            {"public_connects": custody.get("public_connects")})
        add("application_role_can_connect",
            custody.get("database_role_connects") is True,
            {"database_role_connects": custody.get("database_role_connects")})
    else:
        # A declared gap must still be a *real* gap, otherwise the declaration
        # is stale and the plan would report a closed gap as open.
        add("declared_gap_is_still_open",
            bool(custody.get("role_superuser") or custody.get("role_createdb")),
            {"superuser": custody.get("role_superuser"), "createdb": custody.get("role_createdb"),
             "reason": declared_custody.get("gap_reason", "")})
    add("database_accepts_the_declared_duty",
        custody.get("allow_connections") is True,
        {"allow_connections": custody.get("allow_connections")})

    # The service face is the second half of "this duty is what it says it is":
    # a duty that declares an application must show the declared services running
    # and the declared minimum module set installed, and a duty that declares
    # only its cluster must not smuggle in an application nobody declared.
    declared_face = str(declared_custody.get("service_face") or "")
    service = observation.get("service") or {}
    running_services = sorted(str(item) for item in (service.get("running_services") or []))
    module_states = service.get("module_states") or {}
    declared_services = [str(item) for item in duty["stack"]["services"]]
    declared_modules = [str(item) for item in duty["stack"]["modules"]]
    initialization_expected = declared_face == "to_be_initialized" and phase == "apply" and initialize
    missing_services = [name for name in declared_services if name not in running_services]
    missing_modules = [name for name in declared_modules if module_states.get(name) != "installed"]
    face_reached = not missing_services and not missing_modules
    if declared_face == "initialized" or initialization_expected:
        add("declared_services_are_running", not missing_services,
            {"declared": declared_services, "running": running_services,
             "missing": missing_services})
        add("declared_modules_are_installed", not missing_modules,
            {"declared": declared_modules, "observed": module_states,
             "missing": missing_modules})
        add("no_undeclared_service_is_running",
            set(running_services) <= set(declared_services),
            {"declared": declared_services, "running": running_services})
    elif declared_face == "cluster_only":
        add("cluster_only_face_declares_only_the_cluster", running_services == ["db"],
            {"declared": declared_services, "running": running_services})
    else:
        # ``to_be_initialized`` read-only: the world must still look
        # uninitialized, or the declaration is stale in the direction that
        # matters -- the next initialize would bring up a face that is already
        # up, on a declaration nobody had written back.
        add("service_face_is_not_initialized_before_the_write_back", not face_reached,
            {"declared_face": declared_face, "running": running_services,
             "module_states": module_states})
    if declared_face in ("to_be_initialized", "initialized"):
        # Fail closed *before* anything is installed: a duty that declares an
        # application but whose application role cannot create in its own
        # ``public`` schema is a duty no initialization can finish, and the rest
        # of the custody readback reports it as perfectly healthy.
        add("application_role_can_create_in_its_public_schema",
            custody.get("public_schema_create") is True,
            {"database": duty["database"], "role": duty["database_role"],
             "public_schema_create": custody.get("public_schema_create"),
             "error": custody.get("public_schema_create_error", "")})
    designated = observation.get("application_credential") or {}
    if designated and custody.get("database_present") and custody.get("role_present"):
        # A duty whose application role already exists inside the cluster can
        # only be served by the credential that role already accepts. The
        # 2026-10-16 demo refresh rendered a second secret, recreated the
        # application, and left it restarting against a database that rejected
        # it while every other assertion still passed. Reading the designated
        # credential back over the application's own network path is what makes
        # "the stack is rendered" and "the application can authenticate" two
        # separate facts instead of one assumption.
        add("declared_application_credential_authenticates_the_cluster",
            designated.get("authenticated") is True,
            {"database": designated.get("database"), "role": designated.get("role"),
             "source": designated.get("source"), "from_declared_source": designated.get("from_source"),
             "error": designated.get("error", "")})
    if upgrade:
        # ``upgrade`` is the only phase that rewrites a serving duty's schema
        # from the deployed tree. Two facts have to hold for that rewrite to be
        # reportable as done: a verified point to return to existed first, and
        # the declared module set is present in the registry the serving process
        # actually loaded after the restart.
        point = observation.get("recovery_point") or {}
        rewritten = observation.get("upgrade") or {}
        add("a_verified_recovery_point_precedes_the_upgrade",
            bool(point.get("path")) and point.get("verified") is True,
            {"path": point.get("path"), "sha256": point.get("sha256"),
             "bytes": point.get("bytes"), "restore_entries": point.get("restore_entries"),
             "error": point.get("error", "")})
        declared_upgrade_modules = [str(item) for item in duty["stack"]["modules"]]
        observed_upgrade_modules = rewritten.get("module_states") or {}
        add("the_declared_module_upgrade_completed",
            rewritten.get("upgraded") is True
            and not [name for name in declared_upgrade_modules
                     if observed_upgrade_modules.get(name) != "installed"],
            {"modules": rewritten.get("modules"), "returncode": rewritten.get("returncode"),
             "observed": observed_upgrade_modules, "error": rewritten.get("error", "")})
    if seed:
        # ``seed`` creates business rows through the product's own chain inside a
        # duty that already serves. Three facts make that reportable as done: the
        # declaration named a demo carrier and profile, the *running container*
        # carries the demo-data switch that chain's own guard re-checks, and the
        # chain reported a non-empty executed step list instead of a silent no-op.
        written = observation.get("seed") or {}
        declared_seed = duty.get("demo_seed") or {}
        add("demo_seed_names_the_product_carrier_and_profile",
            duty.get("data_purpose") == DEMO_PURPOSE
            and str(declared_seed.get("carrier") or "") == DEMO_SEED_CARRIER
            and bool(str(declared_seed.get("profile") or "")),
            {"data_purpose": duty.get("data_purpose"), "declared": declared_seed})
        observed_scope = written.get("scope") or {}
        add("seeded_container_carries_the_declared_demo_data_switch",
            observed_scope.get("environment") == DEMO_PURPOSE
            and observed_scope.get("allow_demo_data") == DEMO_ALLOWED_LITERAL
            and observed_scope.get("password_present") is True,
            {"observed": {key: observed_scope.get(key)
                          for key in ("container", "environment", "allow_demo_data",
                                      "password_present")},
             "error": observed_scope.get("error", "")})
        add("the_declared_demo_seed_profile_reported_an_executed_chain",
            written.get("returncode") == 0 and bool(written.get("executed"))
            and written.get("profile") == str(declared_seed.get("profile") or ""),
            {"profile": written.get("profile"), "declared": declared_seed.get("profile"),
             "executed": written.get("executed") or [], "returncode": written.get("returncode"),
             "error": written.get("error", "")})
    if recreate:
        # A rebuild is only reportable as done when the way back existed before
        # the way forward: a verified point inside the duty's own namespace, and
        # a drop/create that reproduced the declared custody rather than an
        # incidental owner or role.
        point = observation.get("recovery_point") or {}
        rebuilt = observation.get("recreate") or {}
        add("a_verified_recovery_point_precedes_the_rebuild",
            bool(point.get("path")) and point.get("verified") is True,
            {"path": point.get("path"), "sha256": point.get("sha256"),
             "bytes": point.get("bytes"), "restore_entries": point.get("restore_entries"),
             "error": point.get("error", "")})
        add("the_rebuilt_database_was_recreated_from_the_declared_custody",
            rebuilt.get("drop_returncode") == 0
            and bool(rebuilt.get("create"))
            and not rebuilt.get("error"),
            {"database": rebuilt.get("database"), "drop_returncode": rebuilt.get("drop_returncode"),
             "create_steps": [step.get("returncode") for step in (rebuilt.get("create") or [])],
             "restart": rebuilt.get("restart"), "error": rebuilt.get("error", "")})
    if reset or (initialize and phase == "apply" and duty["data_purpose"] == "customer"):
        installation = observation.get("initialize") or {}
        add("the_customer_company_was_prepared_before_industry_installation",
            installation.get("company_prepared") is True and installation.get("returncode") == 0,
            {"company_prepared": installation.get("company_prepared"),
             "returncode": installation.get("returncode"), "error": installation.get("error", "")})
    if reset:
        point = observation.get("recovery_point") or {}
        rebuilt = observation.get("recreate") or {}
        skipped = point.get("skipped") is True and bool(str(point.get("reason") or "").strip())
        add("a_verified_recovery_point_or_explicit_authorized_skip_precedes_the_reset",
            skipped or (bool(point.get("path")) and point.get("verified") is True),
            {"path": point.get("path"), "sha256": point.get("sha256"),
             "bytes": point.get("bytes"), "restore_entries": point.get("restore_entries"),
             "skipped": point.get("skipped"), "reason": point.get("reason"),
             "error": point.get("error", "")})
        add("the_customer_database_was_recreated_from_the_declared_custody",
            not rebuilt.get("error")
            and bool(rebuilt.get("resumed_database_oid") or (
                rebuilt.get("drop_returncode", 0) == 0 and rebuilt.get("create")
                and all(step.get("returncode") == 0 for step in rebuilt["create"])
            ))
            and bool((observation.get("instance_binding") or {}).get("database_uuid")),
            {"database": rebuilt.get("database"), "drop_returncode": rebuilt.get("drop_returncode"),
             "create_steps": [step.get("returncode") for step in (rebuilt.get("create") or [])],
             "restart": rebuilt.get("restart"), "error": rebuilt.get("error", "")})
    application = observation.get("application_config") or {}
    declared_runtime_env = str(duty["stack"]["runtime_env"])
    if "odoo" in declared_services and application.get("container"):
        # A duty whose declaration says it serves must prove the *container*
        # reads the environment the declaration names, and that the addon roots
        # it was rendered with all exist. Without this, a stack that declares a
        # runtime environment and never forwards it reports a healthy serving
        # duty while every `/api/*` route answers 500 before dispatch.
        environment = application.get("environment") or {}
        add("application_container_reads_the_declared_runtime_environment",
            all(environment.get(key) == declared_runtime_env
                for key in APPLICATION_ENVIRONMENT_KEYS),
            {"declared": declared_runtime_env, "observed": environment,
             "keys": list(APPLICATION_ENVIRONMENT_KEYS),
             "container": application.get("container")})
        # The revision is not the bundle. ``SC_SOURCE_REVISION`` moves with the
        # deployed commit while ``FRONTEND_BUILD_SHA256`` names the artifact the
        # route actually serves, and the acceptance lanes key the reuse of their
        # observations on the artifact. A stack that forwards the revision alone
        # answers ``/api/runtime-version`` with an anonymous bundle, so this is
        # read back from the container and compared with the identity the duty
        # declared instead of being assumed from the render (2026-10-16).
        identity = observation.get("runtime_identity") or {}
        declared_identity = identity.get("declared") or {}
        add("served_container_publishes_the_declared_runtime_identity",
            bool(declared_identity.get("FRONTEND_BUILD_SHA256"))
            and all(environment.get(key) == declared_identity.get(key)
                    for key in APPLICATION_IDENTITY_KEYS),
            {"declared": declared_identity,
             "observed": {key: environment.get(key) for key in APPLICATION_IDENTITY_KEYS},
             "artifact_path": identity.get("artifact_path") or "",
             "build_env_build_sha256": identity.get("build_env_build_sha256") or "",
             "fingerprint_error": identity.get("fingerprint_error") or "",
             "container": application.get("container")})
        add("served_addons_path_has_no_unmounted_root",
            not application.get("missing_addons_roots"),
            {"missing": application.get("missing_addons_roots") or [],
             "addons_path": application.get("addons_path") or []})
    if duty.get("data_purpose") == "platform_control" and declared_face != "cluster_only":
        industry = list(service.get("installed_industry_modules") or [])
        add("platform_control_face_carries_no_industry_module", not industry,
            {"installed_industry_modules": industry})
    return assertions


def deployment_binding(declaration, frontend_build):
    """Judge the deployed frontend build environment against the declaration.

    ``VITE_PLATFORM_ADMIN_DB`` is baked into the served bundle at build time,
    so this is one fact about the whole deployment rather than a property of a
    single duty: every duty on this host is served by the same bundle. Keeping
    it out of the per-duty custody verdict also keeps one receipt honest -- a
    duty that was created exactly as declared must not be reported as a failed
    creation because an explicitly sequenced binding switch is still pending.
    """
    fact = frontend_build or {}
    declared = declaration.get("platform_admin_database")
    observed = fact.get("platform_admin_db")
    return {
        "id": "frontend_build_env_names_the_declared_platform_admin_database",
        "passed": bool(fact.get("present")) and not fact.get("error"),
        "detail": {
            "path": fact.get("path") or declaration.get("frontend_build_env_file"),
            "observed": observed,
            "declared": declared,
            "error": fact.get("error") or "",
        },
    }


def plan_verdict(declaration, selected, observations, *, phase="plan", initialize=False,
                 upgrade=False, seed=False, recreate=False, reset=False, reset_plan=False):
    failures = validate_declaration(declaration)
    rows = []
    for duty in selected:
        observation = observations.get(duty["duty"]) or {}
        assertions = evaluate(duty, observation, declaration, phase=phase, initialize=initialize,
                              upgrade=upgrade, seed=seed, recreate=recreate, reset=reset, reset_plan=reset_plan)
        rows.append({
            "duty": duty["duty"],
            "database": duty["database"],
            "database_role": duty["database_role"],
            "dbfilter": duty["dbfilter"],
            "declared_custody": duty["custody"].get("role_compliance"),
            "assertions": assertions,
            "passed": all(row["passed"] for row in assertions),
        })
    return failures, rows


def plan_payload(declaration, selected, rows, failures, remote_head, binding):
    return {
        "schema": "daily.runtime.database_duty.plan.v1",
        "declaration_sha256": declaration_digest(declaration),
        "remote_head": remote_head or "",
        "declaration_failures": failures,
        "deployment_binding": binding,
        "duties": [
            {"duty": row["duty"], "database": row["database"],
             "database_role": row["database_role"], "dbfilter": row["dbfilter"],
             "declared_custody": row["declared_custody"],
             "failed_assertions": [a["id"] for a in row["assertions"] if not a["passed"]]}
            for row in rows
        ],
        "selected": [duty["duty"] for duty in selected],
    }


def published_face_principals(selected, names):
    """Read the configured principals only from the selected edition carriers."""
    duties = {duty["duty"]: duty for duty in selected}
    principals = {}
    for name in names:
        duty = duties.get(name) or {}
        edition = duty.get("edition")
        login = edition.get("acceptance_login") if isinstance(edition, dict) else None
        if (
            name == "platform_control"
            or duty.get("data_purpose") not in ("demo", "customer")
            or not isinstance(edition, dict)
            or edition.get("carrier") != "effective_release_snapshot"
            or not isinstance(login, str)
            or not re.fullmatch(r"[A-Za-z0-9@._-]+", login)
        ):
            raise DutyError(f"published-face duty {name!r} lacks a usable edition.acceptance_login")
        principals[name] = login
    return principals


def payload_digest(payload):
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def customer_reset_identity(options, declaration, selected):
    if len(selected) != 1:
        raise DutyError("customer reset requires one signed customer duty")
    duty = selected[0]
    reason = reset_refusal(duty, declaration.get("protected_historic_sources") or [])
    if reason:
        raise DutyError(reason)
    return verified_customer_install_identity(options, declaration, duty, phase="reset")


def verified_customer_install_identity(options, declaration, duty, *, phase):
    if not any(name != "smart_core" for name in duty["stack"]["modules"]):
        raise DutyError("customer %s requires declared industry modules" % phase)
    if not all((options.customer_bootstrap_manifest, options.customer_bootstrap_signature,
                options.customer_bootstrap_public_key)):
        raise DutyError("customer %s requires the signed bootstrap carrier" % phase)
    try:
        manifest = customer_bootstrap.load_manifest(Path(options.customer_bootstrap_manifest))
        customer_bootstrap.verify_signature(
            manifest, Path(options.customer_bootstrap_signature), Path(options.customer_bootstrap_public_key),
        )
        if manifest["tenant_key"] != duty["tenant_key"]:
            raise DutyError("signed bootstrap tenant key disagrees with the selected duty")
        _, values = customer_bootstrap.read_duty_env(options.ssh_host, declaration, duty)
        if values.get("DB_NAME") != duty["database"]:
            raise DutyError("duty environment database disagrees with declaration")
        customer_bootstrap.verified_bootstrap_password(manifest, values)
        identity = {"company_name": manifest["company"]["name"], "admin_login": manifest["admin"]["login"]}
        if phase == "reset":
            identity["manifest_sha256"] = hashlib.sha256(customer_bootstrap.canonical_manifest(manifest)).hexdigest()
        return identity
    except customer_bootstrap.BootstrapError as error:
        raise DutyError("customer %s bootstrap validation failed: %s" % (phase, error)) from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--declaration", default=DEFAULT_DECLARATION)
    parser.add_argument("--entry", default=DEFAULT_ENTRY_DECLARATION)
    parser.add_argument("--duty", action="append", default=[], help="repeatable; default all")
    parser.add_argument("--published-face-duty", action="append", default=[])
    parser.add_argument("--expected-sha", default="")
    parser.add_argument("--phase", choices=PHASES, default="plan")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expect-declaration-digest", default="")
    parser.add_argument("--expect-entry-digest", default="")
    parser.add_argument("--skip-recovery-point", action="store_true")
    parser.add_argument("--skip-recovery-point-reason", default="")
    parser.add_argument("--customer-bootstrap-manifest", default="")
    parser.add_argument("--customer-bootstrap-signature", default="")
    parser.add_argument("--customer-bootstrap-public-key", default="")
    parser.add_argument("--reset-plan-for", default="")
    parser.add_argument("--expect-reset-manifest-sha256", default="")
    parser.add_argument("--report", required=True)
    options = parser.parse_args(argv)

    try:
        if not SSH_HOST.fullmatch(options.ssh_host or ""):
            raise DutyError("SSH host must be a configured host alias")
        if options.expected_sha and not FULL_SHA.fullmatch(options.expected_sha):
            raise DutyError("expected SHA must be a full lowercase commit identity")
        if options.reset_plan_for and (options.apply or options.phase != "reset"):
            raise DutyError("reset plan requires the read-only reset phase")
        reset_intent = options.phase == "reset" and (options.apply or options.reset_plan_for)
        if reset_intent and not options.expected_sha:
            raise DutyError("customer reset requires the exact deployed SHA")
        declaration, document = load_managed_declaration(options.declaration, options.ssh_host)
        entry = load_entry_declaration(options.entry)
        entry_failures = validate_entry(entry, declaration)
        if entry_failures:
            raise DutyError("DAILY_ENTRY_DECLARATION_INVALID:%s" % ("; ".join(entry_failures),))
        reviewed_entry_digest = entry_digest(entry)
        try:
            route_facts = runtime_route_maps(entry, declaration)
        except route_manifest.RouteManifestError as error:
            raise DutyError("DAILY_RUNTIME_ROUTE_MAP_INVALID:%s" % (error,)) from error
        managed = managed_instances_readback(document)
        selected = declared_duties(declaration, options.duty)
        if options.published_face_duty and (options.apply or options.phase != "plan"):
            raise DutyError("published-face identity readback requires the read-only duty plan")
        face_principals = published_face_principals(selected, options.published_face_duty)
        if options.apply:
            confirm_env, confirm_value = PHASE_CONFIRMATIONS.get(
                options.phase, (CONFIRM_ENV, CONFIRMATION)
            )
            confirmation = os.environ.get(confirm_env, "").strip()
            if confirmation != confirm_value:
                raise DutyError("DAILY_DUTY_CONFIRMATION_REQUIRED:%s" % (confirm_env,))
            if not options.expect_declaration_digest:
                raise DutyError("DAILY_DUTY_REVIEWED_DECLARATION_DIGEST_REQUIRED")
            if options.expect_declaration_digest != declaration_digest(declaration):
                raise DutyError("DAILY_DUTY_DECLARATION_DIGEST_MISMATCH")
            if not options.expect_entry_digest:
                raise DutyError("DAILY_ENTRY_REVIEWED_DECLARATION_DIGEST_REQUIRED")
            if options.expect_entry_digest != reviewed_entry_digest:
                raise DutyError("DAILY_ENTRY_DECLARATION_DIGEST_MISMATCH")
        initialize_identity = None
        if options.apply and options.phase == "initialize":
            customers = [duty for duty in selected if duty["data_purpose"] == "customer"]
            if customers:
                if len(customers) != 1 or len(selected) != 1 or options.duty != [customers[0]["duty"]]:
                    raise DutyError("customer initialization requires explicitly selecting exactly one customer duty")
                initialize_identity = verified_customer_install_identity(
                    options, declaration, customers[0], phase="initialize",
                )
        product_roots = sorted({duty["stack"]["product_root"] for duty in selected})
        compose_files = sorted({duty["stack"]["compose_file"] for duty in selected})
        env_templates = sorted({duty["stack"]["env_template"] for duty in selected})
        if len(product_roots) != 1 or len(compose_files) != 1 or len(env_templates) != 1:
            raise DutyError(
                "DAILY_DUTY_STACK_NOT_SHARED: one invocation runs one duty stack definition"
            )
        product_root = product_roots[0]
        compose_path = ROOT / compose_files[0]
        env_template_path = ROOT / env_templates[0]
        for path in (compose_path, env_template_path):
            if not path.is_file():
                raise DutyError("DAILY_DUTY_STACK_FILE_MISSING:%s" % (path,))
        compose_text = compose_path.read_text(encoding="utf-8")
        env_template_text = env_template_path.read_text(encoding="utf-8")
        surface_failures, unused_env_keys = validate_stack_surface(compose_text, env_template_text)
        if surface_failures:
            raise DutyError("DAILY_DUTY_STACK_SURFACE:%s" % ("; ".join(surface_failures),))
        head = ssh(options.ssh_host, "cd %s && git rev-parse HEAD" % (product_root,))
        if head.returncode:
            raise DutyError("remote revision read failed: %s" % (decode(head)[:300],))
        remote_head = head.stdout.decode().strip()
        if not FULL_SHA.fullmatch(remote_head or ""):
            raise DutyError("remote HEAD is not a commit identity: %s" % (remote_head or "<unknown>",))
        if options.expected_sha and remote_head != options.expected_sha:
            raise DutyError(
                "remote HEAD %s != expected %s" % (remote_head or "<unknown>", options.expected_sha)
            )
        reset_identity = customer_reset_identity(options, declaration, selected) if reset_intent else None
        if options.expect_reset_manifest_sha256 and (
            not reset_identity or options.expect_reset_manifest_sha256 != reset_identity["manifest_sha256"]
        ):
            raise DutyError("DAILY_DUTY_RESET_MANIFEST_DIGEST_MISMATCH")
        compose_sha256 = hashlib.sha256(compose_text.encode("utf-8")).hexdigest()
        payload = {
            "mode": "apply" if options.apply else "plan",
            "customer_reset_identity": reset_identity,
            "customer_initialize_identity": initialize_identity,
            "phase": options.phase if options.apply or reset_intent else "plan",
            "product_root": product_root,
            "ops_root": declaration["ops_root"],
            "platform_admin_database": declaration["platform_admin_database"],
            "platform_instance_control": next(
                duty for duty in declaration["duties"] if duty["duty"] == "platform_control"
            ),
            "frontend_build_env_file": declaration["frontend_build_env_file"],
            "entry": entry,
            "entry_sha256": reviewed_entry_digest,
            "route_maps": route_facts["maps"],
            "product_version": (
                os.environ.get("SC_PRODUCT_VERSION", "").strip()
                or (ROOT / "VERSION").read_text(encoding="utf-8").strip()
            ),
            "source_revision": remote_head,
            "compose_sha256": compose_sha256,
            "stack": {"compose_text": compose_text},
            "env_template": env_template_text,
            "data_destination": POSTGRES_DATA_DESTINATION,
            "bootstrap_timeout": BASE_BOOTSTRAP_TIMEOUT,
            "bootstrap_poll": BASE_BOOTSTRAP_POLL,
            "protected_historic_sources": declaration.get("protected_historic_sources") or [],
            "skip_recovery_point": bool(options.skip_recovery_point),
            "skip_recovery_point_reason": str(options.skip_recovery_point_reason or "").strip(),
            "reset_reference": "reset:" + hashlib.sha256(
                str(Path(options.reset_plan_for or options.report).resolve()).encode()
            ).hexdigest(),
            "duties": selected,
            "published_face_principals": face_principals,
            "managed_instances": dict(managed, text=document["text"]),
        }
        result = remote_duties(options.ssh_host, payload)
        materialised = result.get("managed_instances") or {}
        if materialised.get("error"):
            raise DutyError("DAILY_DUTY_MANAGED_INSTANCES:%s" % (materialised["error"],))
        if options.apply and materialised.get("observed_sha256") != document["sha256"]:
            raise DutyError(
                "DAILY_DUTY_MANAGED_INSTANCES_READBACK:the reviewed binding %s is not on the "
                "host as %s" % (document["sha256"], materialised.get("observed_sha256") or "<absent>")
            )
        writes = result.get("writes")
        if type(writes) is not bool or (writes and not options.apply) or (materialised.get("wrote") and not writes):
            raise DutyError("DAILY_DUTY_INVALID_WRITE_OBSERVATION")
        observations = {row["duty"]: row for row in result.get("duties") or []}
        failures, rows = plan_verdict(
            declaration, selected, observations,
            phase="apply" if options.apply else "plan",
            initialize=bool(options.apply) and options.phase == "initialize",
            upgrade=bool(options.apply) and options.phase == "upgrade",
            seed=bool(options.apply) and options.phase in ("seed", "recreate"),
            recreate=bool(options.apply) and options.phase == "recreate",
            reset=bool(options.apply) and options.phase == "reset",
            reset_plan=bool(options.reset_plan_for),
        )
    except DutyError as error:
        print("[daily.runtime.database.duty] BLOCKED %s" % (error,), file=sys.stderr)
        return 2

    binding = deployment_binding(declaration, result.get("frontend_build") or {})
    summary = plan_payload(declaration, selected, rows, failures, remote_head, binding)
    if face_principals:
        verified_faces = {}
        for name, login in face_principals.items():
            readback = observations[name].get("published_face_principal") if name in observations else None
            if readback == {"login": login, "verified": True}:
                verified_faces[name] = login
            else:
                failures.append(f"published-face duty {name!r} lacks exactly one active internal acceptance principal")
        summary["published_face_principals"] = verified_faces
    # One name, one value: the digest an ``--apply`` must echo is the digest of
    # the reviewed declaration, and the plan's own digest is reported separately.
    # Printing a plan digest under the declaration's name would send an operator
    # to a mismatch on the one field that guards an unreviewed edit.
    summary["potential_write_scope"] = {
        "ops_root": payload["ops_root"],
        "instance_document": managed["path"],
        "shared_stack": f"{payload['ops_root']}/duty-stack-{compose_sha256[:12]}.yml",
        "entry_network": (entry.get("network") or {}).get("name"),
        "duties": [
            {
                "duty": duty["duty"],
                "compose_project": duty["cluster"]["compose_project"],
                "database": duty["database"],
                "database_role": duty["database_role"],
                "database_volume": duty["cluster"]["data_volume"],
                "application_volumes": [duty["storage"]["odoo_data_volume"], duty["storage"]["redis_data_volume"]],
                "route_map": f"{payload['ops_root']}/route-maps/{duty['duty']}/routes.map.conf",
                "environment_files": [
                    f"{payload['ops_root']}/{duty['duty']}.env",
                    f"{payload['ops_root']}/{duty['cluster']['compose_project']}.env",
                ],
                "routing": duty["routing"],
            }
            for duty in selected
        ],
    }
    summary["plan_sha256"] = payload_digest(summary)
    report = {
        "schema": "daily.runtime.database_duty.v1",
        "expected_sha": options.expected_sha,
        "remote_head": remote_head,
        "ssh_host": options.ssh_host,
        "declaration": options.declaration,
        "declaration_digest": summary["declaration_sha256"],
        "plan_digest": summary["plan_sha256"],
        "stack": {
            "compose_file": compose_files[0],
            "compose_sha256": payload["compose_sha256"],
            "env_template": env_templates[0],
            "unused_env_keys": unused_env_keys,
            "ops_root": payload["ops_root"],
        },
        "platform_admin_database": payload["platform_admin_database"],
        "frontend_build_env_file": payload["frontend_build_env_file"],
        "entry": options.entry,
        "entry_digest": reviewed_entry_digest,
        "routes": {
            "environment_id": route_facts["environment_id"],
            "route_version": route_facts["route_version"],
            "route_checksum": route_facts["route_checksum"],
            "public_aliases": route_facts["public_aliases"],
        },
        "frontend_build": result.get("frontend_build") or {},
        "managed_instances": dict(managed, observed=materialised),
        "deployment_binding": binding,
        "phase": payload["phase"],
        "applied": bool(options.apply),
        "writes": writes,
        "provenance": {
            "live_account_query": [
                "docker inspect: compose project, mounts and running state of each declared cluster container",
                "cluster catalog through the declared cluster container: system_identifier, database owner, ALLOW_CONNECTIONS, role attributes, CONNECT privileges",
            ],
            "read_scope": "container metadata and the cluster catalog only; no business row is read",
        },
        "observation": result,
        "plan": summary,
    }
    if face_principals:
        report["provenance"]["read_scope"] += (
            "; additionally checks the declared active internal acceptance users"
            " in the selected duty databases"
        )
    status = (
        "PASS"
        if not failures and all(row["passed"] for row in rows) and binding["passed"]
        else "FAIL"
    )
    report["status"] = status
    report_path = Path(options.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    print(json.dumps({
        "schema": report["schema"],
        "status": status,
        "phase": payload["phase"],
        "applied": bool(options.apply),
        "writes": writes,
        "remote_head": remote_head,
        "declaration_digest": summary["declaration_sha256"],
        "plan_digest": summary["plan_sha256"],
        "compose_sha256": payload["compose_sha256"],
        "platform_admin_database": payload["platform_admin_database"],
        "entry_digest": reviewed_entry_digest,
        "route_checksum": route_facts["route_checksum"],
        "deployment_binding": binding,
        "report": str(report_path),
        "duties": [
            {"duty": row["duty"], "passed": row["passed"],
             "failed_assertions": [a["id"] for a in row["assertions"] if not a["passed"]]}
            for row in rows
        ],
        "declaration_failures": failures,
    }, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
