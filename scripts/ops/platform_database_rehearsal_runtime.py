"""In-container execution for the fixed isolated P4 database rehearsal."""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
import uuid

import psycopg2
from psycopg2 import sql

from scripts.ops import platform_database_lifecycle_apply as lifecycle
from scripts.ops import platform_database_register as registration
from scripts.ops import platform_namespace_register as namespace_registration
from scripts.ops.platform_database_receipt import validate_success

SPEC = Path("/workspace/config/platform_database_rehearsal.json")
AUTHORITY = Path("/authority")
EVIDENCE = Path("/evidence")


def spec():
    declared = json.loads(SPEC.read_text())
    if declared != json.loads((AUTHORITY / "identity.json").read_text()):
        raise ValueError("REHEARSAL_DECLARATION_DRIFT")
    return declared


def validate_maintenance_identity(declared, passwords, maintenance):
    expected = {"host": "db", "port": 5432, "user": declared["maintenance_role"],
                "password": passwords["maintenance"]}
    if {key: value for key, value in maintenance.items() if key != "cluster_system_identifier"} != expected:
        raise ValueError("REHEARSAL_MAINTENANCE_CREDENTIAL_DRIFT")


def connect(which, database=None):
    declared = spec()
    passwords = json.loads((AUTHORITY / "credentials.json").read_text())
    validate_maintenance_identity(declared, passwords, json.loads((AUTHORITY / "maintenance.json").read_text()))
    db = database or ("postgres" if which == "maintenance" else declared[which + "_database"])
    connection = psycopg2.connect(host="db", port=5432, dbname=db,
                                  user=declared[which + "_role"], password=passwords[which], connect_timeout=5)
    connection.autocommit = True
    return connection


def scalar(connection, query, args=()):
    with connection.cursor() as cursor:
        cursor.execute(query, args)
        return cursor.fetchone()[0]


def catalog_identity(connection):
    declared = spec()
    return {
        "project": declared["project"],
        "cluster_system_identifier": str(scalar(connection, "SELECT system_identifier FROM pg_control_system()")),
        "control_database": declared["control_database"], "target_database": declared["target_database"],
    }


def verify_binding(connection):
    observed = catalog_identity(connection)
    if observed != json.loads((EVIDENCE / "cluster.json").read_text()):
        raise ValueError("REHEARSAL_CLUSTER_BINDING_MISMATCH")
    declared = spec()
    for which in ("control", "target"):
        owner = scalar(connection, "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s",
                       (declared[which + "_database"],))
        if owner != declared[which + "_role"]:
            raise ValueError("REHEARSAL_DATABASE_OWNER_MISMATCH")
    return observed


def bootstrap():
    declared = spec()
    passwords = json.loads((AUTHORITY / "credentials.json").read_text())
    with closing(connect("maintenance")) as connection:
        connection.autocommit = True
        marker = EVIDENCE / "cluster.json"
        if marker.exists():
            verify_binding(connection)
            return
        for which in ("control", "target"):
            if scalar(connection, "SELECT count(*) FROM pg_database WHERE datname=%s", (declared[which + "_database"],)):
                raise ValueError("REHEARSAL_UNBOUND_EXISTING_DATABASE")
            if scalar(connection, "SELECT count(*) FROM pg_roles WHERE rolname=%s", (declared[which + "_role"],)):
                raise ValueError("REHEARSAL_UNBOUND_EXISTING_ROLE")
        with connection.cursor() as cursor:
            for which in ("control", "target"):
                role, database = declared[which + "_role"], declared[which + "_database"]
                cursor.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %s").format(sql.Identifier(role)), (passwords[which],))
                cursor.execute(sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(database), sql.Identifier(role)))
                cursor.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database)))
        marker.write_text(json.dumps(catalog_identity(connection), indent=2) + "\n")
        verify_binding(connection)
    print("[platform.database.rehearsal] bootstrap PASS isolated owners and cluster bound")


def install():
    with closing(connect("maintenance")) as connection:
        verify_binding(connection)
    with closing(connect("control")) as connection:
        exists = scalar(connection, "SELECT to_regclass('public.ir_module_module') IS NOT NULL")
        if exists and scalar(connection, "SELECT count(*) FROM ir_module_module WHERE name='smart_core' AND state='installed'") == 1:
            print("[platform.database.rehearsal] platform installation already present")
            return
    subprocess.run(["odoo", "-c", "/authority/control.conf", "-i", "smart_core", "--without-demo=all",
                    "--stop-after-init", "--no-http"], check=True)


def expected_request(declared, operation, reason):
    if operation == "register":
        return {
            registration.TARGET_ENV: declared["target_database"],
            registration.ROLE_ENV: declared["target_environment_role"],
            registration.PURPOSE_ENV: declared["target_data_purpose"],
            registration.TENANT_ENV: declared["tenant"],
            registration.DBFILTER_ENV: "^" + declared["target_database"] + "$",
            registration.REASON_ENV: reason,
        }
    return {lifecycle.TARGET_ENV: declared["target_database"], lifecycle.OPERATION_ENV: operation,
            lifecycle.REASON_ENV: reason}


def namespace_expected_request(declared, operation, reason):
    namespace = declared["namespace"]
    return {
        namespace_registration.OPERATION_ENV: operation,
        namespace_registration.NAMESPACE_ID_ENV: namespace["namespace_id"],
        namespace_registration.ALIAS_ENV: namespace["alias"],
        namespace_registration.DISPLAY_NAME_ENV: namespace["display_name"],
        namespace_registration.DUTY_KEY_ENV: namespace["duty_key"],
        namespace_registration.AUDIENCE_ENV: namespace["audience"],
        namespace_registration.DATABASE_ENV: declared["target_database"],
        namespace_registration.TENANT_KEY_ENV: declared["tenant"],
        namespace_registration.REASON_ENV: reason,
    }


def verify_audit_receipt(audit, receipt, declared):
    identity = audit.result["operation_request"]
    module = registration if audit.operation == "register" else lifecycle
    if (receipt.get("operation_id") != audit.id or receipt.get("registration_readback") != audit.result
            or receipt.get("entry") != module.ENTRY or receipt.get("db_name") != declared["target_database"]
            or receipt.get("operation", "register") != audit.operation):
        raise ValueError("REHEARSAL_RECEIPT_AUDIT_MISMATCH")
    validate_success(receipt, identity["execution_id"],
                     expected_request(declared, audit.operation, identity["reason"]))


def run_operation(env, operation):
    declared = spec()
    execution_id = uuid.uuid4().hex
    if operation == "register":
        module = registration
        request = {
            module.CONFIRM_ENV: module.CONFIRM_VALUE, module.TARGET_ENV: declared["target_database"],
            module.ROLE_ENV: declared["target_environment_role"], module.PURPOSE_ENV: declared["target_data_purpose"],
            module.TENANT_ENV: declared["tenant"], module.DBFILTER_ENV: "^" + declared["target_database"] + "$",
            module.REASON_ENV: "Owner-authorized isolated physical lifecycle rehearsal",
        }
    else:
        module = lifecycle
        request = {module.CONFIRM_ENV: module.CONFIRM_VALUE, module.TARGET_ENV: declared["target_database"],
                   module.OPERATION_ENV: operation, module.REASON_ENV: "Owner-authorized isolated " + operation}
    request.update(PLATFORM_DATABASE_EXECUTION_ID=execution_id)
    request[module.OUTPUT_ENV] = str(EVIDENCE / (execution_id + ".json"))
    result = module.run(env, request)
    bound = {key: value for key, value in request.items()
             if key.startswith("PLATFORM_DATABASE_") and key not in ("PLATFORM_DATABASE_EXECUTION_ID", module.OUTPUT_ENV)}
    validate_success(json.loads(Path(request[module.OUTPUT_ENV]).read_text()), execution_id, bound)
    return result


def run_namespace_operation(env, operation):
    declared = spec()
    namespace = declared["namespace"]
    execution_id = uuid.uuid4().hex
    reason = "Owner-authorized isolated namespace " + operation
    request = {
        namespace_registration.CONFIRM_ENV: namespace_registration.CONFIRM_VALUE,
        namespace_registration.CONTROL_DB_ENV: declared["control_database"],
        namespace_registration.EXECUTION_ID_ENV: execution_id,
        namespace_registration.OUTPUT_ENV: str(EVIDENCE / ("namespace-" + execution_id + ".json")),
        **namespace_expected_request(declared, operation, reason),
    }
    result = namespace_registration.run(env, request)
    bound = {
        key: value
        for key, value in request.items()
        if key in {
            namespace_registration.OPERATION_ENV,
            namespace_registration.NAMESPACE_ID_ENV,
            namespace_registration.ALIAS_ENV,
            namespace_registration.DISPLAY_NAME_ENV,
            namespace_registration.DUTY_KEY_ENV,
            namespace_registration.AUDIENCE_ENV,
            namespace_registration.DATABASE_ENV,
            namespace_registration.TENANT_KEY_ENV,
            namespace_registration.REASON_ENV,
        }
    }
    validate_success(
        json.loads(Path(request[namespace_registration.OUTPUT_ENV]).read_text()),
        execution_id,
        bound,
    )
    return result


def assert_target_connectable():
    with closing(connect("target")) as connection:
        if scalar(connection, "SELECT 1") != 1:
            raise ValueError("TARGET_CONNECTION_FAILED")


def _restore_admission_after_audit():
    """Emergency recovery restores admission only, never invents native success."""
    with closing(connect("maintenance")) as connection:
        binding = verify_binding(connection)
        with closing(connect("maintenance", spec()["control_database"])) as audit_connection, audit_connection.cursor() as cursor:
            cursor.execute("SELECT lifecycle_state FROM sc_platform_database_registration WHERE db_name=%s", (spec()["target_database"],))
            row = cursor.fetchone()
        if row and row[0] not in ("declared", "provisioned", "active"):
            raise ValueError("RECOVERY_REQUIRES_NATIVE_RESUME")
        before = lifecycle.database_facts(connection, spec()["target_database"])
        lifecycle.apply_connection_effect(connection, spec()["target_database"], "allow_connections")
        after = lifecycle.database_facts(connection, spec()["target_database"])
        lifecycle.assert_effect_reached("allow_connections", after)
    assert_target_connectable()
    (EVIDENCE / ("recovery-" + uuid.uuid4().hex + ".json")).write_text(json.dumps({
        "binding": binding, "before": before, "after": after,
        "scope": "connection_admission_only", "native_audit_reconciliation_required": True,
        "terminated_transactions_restored": False,
    }, indent=2) + "\n")


def recover(env):
    """Reconcile the committed native state before choosing a recovery action."""
    if env.cr.dbname != spec()["control_database"]:
        raise ValueError("RECOVERY_CONTROL_IDENTITY_MISMATCH")
    with closing(connect("maintenance")) as connection:
        verify_binding(connection)
    with closing(connect("maintenance", spec()["control_database"])) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT lifecycle_state FROM sc_platform_database_registration WHERE db_name=%s",
                       (spec()["target_database"],))
        row = cursor.fetchone()
    env.invalidate_all()
    if row and row[0] == "suspended":
        run_operation(env, "resume")
    elif row and row[0] == "retired":
        raise ValueError("RECOVERY_RETIRED_TARGET_REFUSED")
    else:
        _restore_admission_after_audit()
    assert_target_connectable()


def exercise(env, resume=False):
    declared = spec()
    if env.cr.dbname != declared["control_database"]:
        raise ValueError("REHEARSAL_CONTROL_DATABASE_MISMATCH")
    with closing(connect("maintenance")) as connection:
        binding = verify_binding(connection)
    Registry = env["sc.platform.database.registration"]
    existing = Registry.search([("db_name", "=", declared["target_database"])])
    previous = []
    if existing:
        if not resume or len(existing) != 1 or existing.lifecycle_state != "active":
            raise ValueError("REHEARSAL_ALREADY_EXECUTED_RECONCILE_EXISTING_EVIDENCE")
        if (existing.tenant_key != declared["tenant"] or existing.data_purpose != declared["target_data_purpose"]
                or existing.environment_role != declared["target_environment_role"]):
            raise ValueError("REHEARSAL_EXISTING_REGISTRATION_IDENTITY_MISMATCH")
        audits = existing.operation_ids.sorted("id")
        if audits.mapped("operation") != ["register", "provision", "activate"]:
            raise ValueError("REHEARSAL_RESUME_PREFIX_MISMATCH")
        for audit in audits:
            execution_id = audit.result["operation_request"]["execution_id"]
            receipt = json.loads((EVIDENCE / (execution_id + ".json")).read_text())
            verify_audit_receipt(audit, receipt, declared)
            previous.append(receipt)
        assert_target_connectable()
    elif resume:
        raise ValueError("REHEARSAL_RESUME_REQUIRES_REGISTERED_PREFIX")
    if env["ir.module.module"].search_count([("name", "like", "smart_construction%"), ("state", "=", "installed")]):
        raise ValueError("REHEARSAL_CONTROL_CONTAINS_INDUSTRY_MODULE")
    attempt_id = uuid.uuid4().hex
    report_path = EVIDENCE / ("acceptance-" + attempt_id + ".json")
    report_path.write_text(json.dumps({"ok": False, "status": "pending", "execution_id": attempt_id, "binding": binding}))
    results = previous
    target_session = None
    try:
        if not resume:
            results.append(run_operation(env, "register"))
            results.append(run_operation(env, "provision"))
            results.append(run_operation(env, "activate"))
        target_session = connect("target")
        pid = scalar(target_session, "SELECT pg_backend_pid()")
        results.append(run_operation(env, "suspend"))
        try:
            unexpected = connect("target")
        except psycopg2.OperationalError as error:
            if "not currently accepting connections" not in str(error):
                raise
        else:
            unexpected.close()
            raise ValueError("SUSPENDED_TARGET_ACCEPTED_CONNECTION")
        with closing(connect("maintenance")) as connection:
            if scalar(connection, "SELECT count(*) FROM pg_stat_activity WHERE pid=%s", (pid,)):
                raise ValueError("TARGET_SESSION_NOT_TERMINATED")
        with closing(connect("control")) as connection:
            if scalar(connection, "SELECT 1") != 1:
                raise ValueError("CONTROL_PLANE_NOT_AVAILABLE")
        results.append(run_operation(env, "resume"))
        assert_target_connectable()
        try:
            lifecycle.assert_control_plane_is_not_cut_off({"connection_effect": "deny_connections", "db_name": env.cr.dbname}, env.cr.dbname)
        except lifecycle.LifecycleApplyError:
            control_cutoff_refused = True
        else:
            raise ValueError("CONTROL_CUTOFF_NOT_REFUSED")
        # Fault injection after actual PostgreSQL cutoff: rollback must restore
        # admission, retain the failed receipt, and not append a native success.
        original = lifecycle.apply_connection_effect
        count = len(Registry._resolve_entry(declared["target_database"]).operation_ids)
        def fail_after_cutoff(connection, database, effect):
            result = original(connection, database, effect)
            if effect == "deny_connections":
                raise RuntimeError("REHEARSAL_INJECTED_AFTER_PHYSICAL_CUTOFF")
            return result
        lifecycle.apply_connection_effect = fail_after_cutoff
        try:
            try:
                run_operation(env, "suspend")
            except RuntimeError as error:
                if str(error) != "REHEARSAL_INJECTED_AFTER_PHYSICAL_CUTOFF":
                    raise
            else:
                raise ValueError("EXPECTED_INJECTED_FAILURE")
        finally:
            lifecycle.apply_connection_effect = original
        env.invalidate_all()
        record = Registry._resolve_entry(declared["target_database"])
        if record.lifecycle_state != "active" or len(record.operation_ids) != count:
            raise ValueError("FAILED_OPERATION_CHANGED_NATIVE_AUDIT")
        assert_target_connectable()
        namespace_results = [
            run_namespace_operation(env, "register"),
            run_namespace_operation(env, "activate"),
        ]
        report = {"ok": True, "execution_id": attempt_id, "binding": binding, "operations": results,
                  "namespace_operations": namespace_results,
                  "control_cutoff_refused": control_cutoff_refused,
                  "terminated_target_pid": pid, "fault_injection_admission_recovery": True,
                  "scope": "isolated PostgreSQL lifecycle; not tenant application/user acceptance"}
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        print("[platform.database.rehearsal] PASS suspend/resume/session termination/control availability/compensation receipt=" + str(report_path))
    except BaseException:
        # Do not compensate an unknown or committed operation here. Preserve
        # evidence; the separate recover entry first reads committed native
        # state and chooses a public resume or bounded admission recovery.
        env.cr.rollback()
        raise
    finally:
        if target_session is not None:
            target_session.close()


def exercise_customer_opening_queue(env):
    """Exercise two synthetic control-plane requests inside one rollback-only transaction."""
    from odoo.exceptions import ValidationError

    declared = spec()
    if env.cr.dbname != declared["control_database"]:
        raise ValueError("REHEARSAL_CONTROL_DATABASE_MISMATCH")
    Namespace = env["sc.platform.namespace"].sudo()
    Registry = env["sc.platform.database.registration"].sudo()
    database_names = [f"sc_tenant_opening{suffix}_dev" for suffix in ("a", "b", "demo")]
    with closing(connect("maintenance")) as connection:
        verify_binding(connection)
        if scalar(connection, "SELECT COUNT(*) FROM pg_database WHERE datname = ANY(%s)", (database_names,)):
            raise ValueError("REHEARSAL_OPENING_TARGET_DATABASE_ALREADY_EXISTS")

    proof = {
        "company_id": 1,
        "registration_id": 2,
        "admin_id": 3,
        "first_authorization_change_id": 4,
        "first_authorization_assignment_id": 5,
        "first_authorization_role_id": 6,
        "first_authorization_role_version_id": 7,
        "first_authorization_state": "completed",
        "enterprise_initialization_allowed": True,
    }
    outcomes = []
    try:
        control = Namespace.create({
            "namespace_id": "ns_" + uuid.uuid4().hex[:12],
            "display_name": "Isolated opening rehearsal control",
            "database_name": declared["control_database"],
            "duty_key": "platform_control",
            "lifecycle_state": "active",
            "audience": "platform-admin",
        })
        control.alias_ids.create({
            "namespace_id": control.id, "alias": "opening-control-rehearsal",
            "alias_kind": "path", "is_primary": True,
        })
        env["ir.config_parameter"].sudo().set_param("sc.platform.control_db", declared["control_database"])
        platform_admin = env["res.users"].with_context(no_reset_password=True).create({
            "name": "Isolated opening rehearsal administrator",
            "login": "opening-rehearsal-platform-admin",
            "groups_id": [(6, 0, [
                env.ref("base.group_user").id,
                env.ref("smart_core.group_smart_core_admin").id,
            ])],
        })
        attempts = []
        for suffix, database in zip(("a", "b"), database_names[:2]):
            tenant = f"opening{suffix}"
            duty = f"customer_tenant_{tenant}"
            wizard = env["sc.platform.tenant.onboard.wizard"].with_user(platform_admin).create({
                "tenant_name": f"Opening rehearsal {suffix.upper()}",
                "tenant_key": tenant, "alias": tenant, "database_name": database, "duty_key": duty,
                "data_purpose": "customer", "reason": "Isolated control-plane opening rehearsal",
            })
            action = wizard.action_create_tenant()
            record = Namespace.browse(action["res_id"])
            target = {"database": database, "tenant_key": tenant, "duty_key": duty}
            if record.duty_key != duty or Namespace._claim_business_opening(**target) != {"state": "idle"}:
                raise ValueError("REHEARSAL_OPENING_DUTY_OR_IDLE_MISMATCH")
            Registry._apply_operation(database, "provision")
            instance = Namespace._begin_database_instance(
                **target, operation="provision", evidence_ref="opening-rehearsal:" + suffix,
                previous_generation=None,
            )
            Namespace._bind_database_instance(
                **target, instance_generation=instance["generation"], database_uuid=instance["generation"],
            )
            job_id = record.with_user(platform_admin).action_open_business_opening()["res_id"]
            claim = Namespace._claim_business_opening(**target)
            if claim.get("job_id") != job_id or Namespace._claim_business_opening(**target) != {"state": "busy"}:
                raise ValueError("REHEARSAL_OPENING_CLAIM_MISMATCH")
            attempts.append((record, target, claim))

        first, first_target, first_claim = attempts[0]
        second, second_target, second_claim = attempts[1]
        if Namespace._fail_business_opening(**second_target, claim=first_claim, stage="tenant") != {"state": "unchanged"}:
            raise ValueError("REHEARSAL_OPENING_CROSS_CUSTOMER_WRITE")
        if Namespace._fail_business_opening(**first_target, claim=first_claim, stage="receipt") != {"state": "failed"}:
            raise ValueError("REHEARSAL_OPENING_FAILURE_NOT_RECORDED")
        retry = first.with_user(platform_admin).action_open_business_opening()["res_id"]
        retry_claim = Namespace._claim_business_opening(**first_target)
        if retry_claim.get("job_id") != retry or retry == first_claim["job_id"] or not retry_claim["resume_receipt"]:
            raise ValueError("REHEARSAL_OPENING_RECEIPT_RETRY_MISMATCH")
        try:
            Namespace._record_business_opening(
                **first_target, claim=first_claim, proof={
                    **proof, "instance_generation": first_claim["instance_generation"], "database_uuid": first_claim["database_uuid"],
                    "first_authorization_instance_generation": first_claim["instance_generation"],
                    "first_authorization_task_id": first_claim["job_id"],
                },
            )
        except ValidationError as error:
            if str(error) != "PLATFORM_BUSINESS_OPENING_CLAIM_MISMATCH":
                raise
        else:
            raise ValueError("REHEARSAL_OPENING_STALE_RECEIPT_ACCEPTED")
        for record, target, claim in (
            (second, second_target, second_claim), (first, first_target, retry_claim),
        ):
            if Namespace._record_business_opening(
                **target, claim=claim, proof={
                    **proof, "instance_generation": claim["instance_generation"], "database_uuid": claim["database_uuid"],
                    "first_authorization_instance_generation": claim["instance_generation"],
                    "first_authorization_task_id": claim["receipt_source_task_id"],
                },
            ) != record.namespace_id:
                raise ValueError("REHEARSAL_OPENING_RECEIPT_IDENTITY_MISMATCH")
            if record._business_opening_job().status != "done":
                raise ValueError("REHEARSAL_OPENING_JOB_DID_NOT_COMPLETE")
            outcomes.append({
                "tenant_key": target["tenant_key"],
                "duty_key": target["duty_key"],
                "job_status": "done",
                "receipt_retry": claim["resume_receipt"],
            })
        demo_database = database_names[-1]
        demo_action = env["sc.platform.tenant.onboard.wizard"].with_user(platform_admin).create({
            "tenant_name": "Opening rehearsal Demo",
            "tenant_key": "openingdemo", "alias": "openingdemo",
            "database_name": demo_database, "duty_key": "tenant_openingdemo",
            "data_purpose": "demo", "reason": "Isolated Demo lifecycle rehearsal",
        }).action_create_tenant()
        demo = Namespace.browse(demo_action["res_id"])
        if demo.tenant_data_purpose != "demo" or demo.can_request_business_opening:
            raise ValueError("REHEARSAL_DEMO_TENANT_PURPOSE_MISMATCH")
        # Reproduce a legacy Demo that was already published before its
        # database registration was brought under management.
        demo.write({"lifecycle_state": "active"})
        if demo.can_provision_database:
            raise ValueError("REHEARSAL_SERVING_DEMO_OFFERS_DATABASE_CREATE")
        Registry._apply_operation(demo_database, "provision")
        if demo.lifecycle_state != "active" or demo.database_lifecycle_state != "provisioned":
            raise ValueError("REHEARSAL_DEMO_ADOPTION_INTERRUPTED_EXISTING_ENTRY")
        demo_states = [{"operation": "provision", "state": "provisioned"}]
        for operation, expected in (
            ("activate", "active"), ("suspend", "suspended"), ("resume", "active"),
        ):
            Registry._apply_operation(demo_database, operation)
            if demo.lifecycle_state != expected or demo.database_lifecycle_state != expected:
                raise ValueError("REHEARSAL_DEMO_LIFECYCLE_MISMATCH")
            demo_states.append({"operation": operation, "state": expected})
    finally:
        env.cr.rollback()
        env.invalidate_all()
    if Registry.search_count([("db_name", "in", database_names)]):
        raise ValueError("REHEARSAL_OPENING_TRANSACTION_NOT_ROLLED_BACK")
    return {
        "scope": "isolated control database; synthetic receipt; no tenant application login",
        "customers": outcomes,
        "demo_tenant": {"purpose": "demo", "transitions": demo_states, "entry_preserved_during_adoption": True},
        "cross_customer_write_refused": True,
        "duplicate_claim_refused": True,
        "stale_receipt_refused": True,
        "rolled_back": True,
    }


def readback(env, opening_queue=False):
    declared = spec()
    if env.cr.dbname != declared["control_database"]:
        raise ValueError("READBACK_CONTROL_IDENTITY_MISMATCH")
    with closing(connect("maintenance")) as connection:
        binding = verify_binding(connection)
        facts = lifecycle.database_facts(connection, declared["target_database"])
        lifecycle.assert_effect_reached("allow_connections", facts)
        with connection.cursor() as cursor:
            cursor.execute("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname IN (%s,%s)",
                           (declared["control_role"], declared["target_role"]))
            roles = cursor.fetchall()
        if len(roles) != 2 or any(any(row[1:]) for row in roles):
            raise ValueError("REHEARSAL_APPLICATION_ROLE_PRIVILEGE_DRIFT")
    record = env["sc.platform.database.registration"]._resolve_entry(declared["target_database"])
    audits = record.operation_ids.sorted("id")
    if record.lifecycle_state != "active" or audits.mapped("operation") != ["register", "provision", "activate", "suspend", "resume"]:
        raise ValueError("REHEARSAL_FINAL_NATIVE_STATE_MISMATCH")
    for audit in audits:
        identity = audit.result["operation_request"]["execution_id"]
        verify_audit_receipt(audit, json.loads((EVIDENCE / (identity + ".json")).read_text()), declared)
    for actor, database in (("control", declared["target_database"]), ("target", declared["control_database"])):
        try:
            unexpected = connect(actor, database)
        except psycopg2.OperationalError as error:
            if "permission denied for database" not in str(error):
                raise
        else:
            unexpected.close()
            raise ValueError("REHEARSAL_CROSS_DATABASE_ACCESS_ALLOWED")
    with closing(connect("target")) as connection:
        if scalar(connection, "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')"):
            raise ValueError("REHEARSAL_TARGET_NOT_EMPTY")
    if env["ir.module.module"].search_count([("name", "like", "smart_construction%"), ("state", "=", "installed")]):
        raise ValueError("REHEARSAL_INDUSTRY_MODULE_IN_CONTROL")
    namespace = declared["namespace"]
    namespace_record = env["sc.platform.namespace"].sudo().search([
        ("namespace_id", "=", namespace["namespace_id"]),
    ], limit=1)
    if not namespace_record:
        raise ValueError("REHEARSAL_NAMESPACE_NOT_REGISTERED")
    projection = namespace_record.deployment_projection()
    if (
        projection["alias"] != namespace["alias"]
        or projection["audience"] != namespace["audience"]
        or projection["lifecycle_state"] != "active"
        or projection["duty_key"] != namespace["duty_key"]
        or projection["tenant_key"] != declared["tenant"]
    ):
        raise ValueError("REHEARSAL_NAMESPACE_IDENTITY_MISMATCH")
    namespace_readback = {
        "ok": True,
        "namespace": projection,
        "database_bound": namespace_record.database_name == declared["target_database"],
        "customer_business_data_allowed": False,
    }
    (EVIDENCE / "platform-namespace-readback.json").write_text(
        json.dumps(namespace_readback, indent=2, sort_keys=True) + "\n"
    )
    result = {"ok": True, "binding": binding, "native_audit_count": len(audits),
              "state": record.lifecycle_state, "catalog": facts, "cross_database_denied": True,
              "target_empty": True, "application_roles_unprivileged": True,
              "namespace": projection,
              "readback_scope": "request/audit/cluster identity and database isolation; no physical replay"}
    if opening_queue:
        result["customer_opening_queue"] = exercise_customer_opening_queue(env)
    (EVIDENCE / ("readback-" + uuid.uuid4().hex + ".json")).write_text(json.dumps(result, indent=2) + "\n")
    print("[platform.database.rehearsal] readback PASS audit=5 state=active cross_database_denied=true")


def export_evidence():
    # Receipts contain no credentials. Make originals readable to the host
    # evidence archiver; the authority directory is never traversed.
    for path in EVIDENCE.glob("*.json"):
        if path.is_symlink():
            raise ValueError("REHEARSAL_EVIDENCE_SYMLINK_REFUSED")
        path.chmod(0o644)


def cleanup_check():
    with closing(connect("maintenance")) as connection:
        verify_binding(connection)
        lifecycle.assert_effect_reached("allow_connections", lifecycle.database_facts(connection, spec()["target_database"]))
    assert_target_connectable()
    with closing(connect("control")) as connection:
        scalar(connection, "SELECT 1")


if __name__ == "__main__":
    {"bootstrap": bootstrap, "install": install, "cleanup_check": cleanup_check, "export_evidence": export_evidence}[sys.argv[1]]()
