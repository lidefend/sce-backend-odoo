"""Pure decision tests for the platform database governance vocabulary.

The module under test imports nothing from odoo, so these tests drive it with
plain values. Real ORM enforcement (lifecycle entries, maintenance access,
business-scope boundary) stays with the model tests.
"""
import ast
import importlib.util
import json
import re
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from addons.smart_core.security import first_authorization

ROOT = Path(__file__).resolve().parents[2]


def load(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


governance = load(
    "addons/smart_core/security/database_governance.py", "governance_under_test"
)
governance_guard = load(
    "scripts/verify/platform_database_governance_guard.py", "governance_guard_under_test"
)
DECLARATION = ROOT / "addons/smart_core/data/tenant/database_strategy.v1.json"


class TestPlatformDatabaseGovernanceDeclaration(unittest.TestCase):
    def test_repository_declaration_is_governance_compliant(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        self.assertEqual(governance.validate_governance_declaration(declaration), [])

    def test_all_four_responsibility_layers_are_declared(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        layers = declaration["responsibility_layers"]
        for layer in governance.RESPONSIBILITY_LAYERS:
            self.assertIn(layer, layers)
            self.assertEqual(sorted(layers[layer]["owns"]), sorted(governance.LAYER_RESPONSIBILITIES[layer]))

    def test_every_layer_keeps_its_forbidden_responsibilities(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        for layer, forbidden in governance.LAYER_FORBIDDEN_RESPONSIBILITIES.items():
            declared = set(declaration["responsibility_layers"][layer]["must_not_own"])
            self.assertTrue(set(forbidden).issubset(declared), layer)

    def test_platform_management_layer_may_not_own_business_record_read(self):
        with self.assertRaises(ValueError):
            governance.validate_layer_responsibilities(
                "platform_database_management", ["business_record_read"]
            )
        with self.assertRaises(ValueError):
            governance.validate_layer_responsibilities("demo", ["guard_bypass"])
        self.assertTrue(
            governance.validate_layer_responsibilities(
                "platform_database_management", ["provisioning", "database_audit"]
            )
        )

    def test_missing_declaration_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                governance.load_declaration(Path(folder) / "absent.json")

    def test_extra_lifecycle_state_is_reported(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        declaration["database_lifecycle"]["transitions"]["active"].append("purged")
        failures = governance.validate_governance_declaration(declaration)
        self.assertTrue(any("active" in failure for failure in failures))

    def test_maintenance_access_may_not_grant_business_scope(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        declaration["maintenance_access"]["grants_business_data_scope"] = True
        failures = governance.validate_governance_declaration(declaration)
        self.assertIn("maintenance_access: grants_business_data_scope must be false", failures)

    def test_missing_responsibility_layer_is_reported(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        declaration["responsibility_layers"].pop("demo")
        failures = governance.validate_governance_declaration(declaration)
        self.assertTrue(any("demo is not declared" in failure for failure in failures))

    def test_missing_data_read_invariant_is_reported(self):
        declaration = json.loads(DECLARATION.read_text(encoding="utf-8"))
        declaration["invariants"] = [
            name
            for name in declaration["invariants"]
            if name != "platform_database_management_never_grants_business_data_read"
        ]
        failures = governance.validate_governance_declaration(declaration)
        self.assertTrue(any("platform_database_management_never" in f for f in failures))


class TestPlatformDatabaseGovernanceLifecycle(unittest.TestCase):
    def test_initial_and_terminal_states(self):
        self.assertEqual(governance.DATABASE_LIFECYCLE_INITIAL_STATE, "declared")
        self.assertEqual(governance.DATABASE_LIFECYCLE_TERMINAL_STATES, ("retired",))
        self.assertEqual(governance.DATABASE_LIFECYCLE_TRANSITIONS["retired"], ())

    def test_legal_and_illegal_transitions(self):
        self.assertEqual(
            governance.validate_lifecycle_transition("declared", "provisioned"), "provisioned"
        )
        for pair in (
            ("declared", "active"),
            ("provisioned", "suspended"),
            ("retired", "active"),
            ("active", "provisioned"),
        ):
            with self.assertRaises(ValueError):
                governance.validate_lifecycle_transition(*pair)

    def test_unknown_state_is_refused(self):
        with self.assertRaises(ValueError):
            governance.validate_lifecycle_state("migrating")

    def test_every_operation_resolves_to_a_legal_target(self):
        legal_source = {
            "provision": "declared",
            "activate": "provisioned",
            "suspend": "active",
            "resume": "suspended",
            "retire": "active",
            "abandon": "declared",
        }
        self.assertEqual(set(legal_source), set(governance.DATABASE_OPERATION_TARGET_STATE))
        self.assertEqual(set(legal_source), set(governance.DATABASE_OPERATION_SOURCE_STATES))
        for operation, sources in governance.DATABASE_OPERATION_SOURCE_STATES.items():
            self.assertIn(legal_source[operation], sources)
        for operation, target in governance.DATABASE_OPERATION_TARGET_STATE.items():
            self.assertEqual(
                governance.resolve_operation_target_state(legal_source[operation], operation), target
            )
        with self.assertRaises(ValueError):
            governance.resolve_operation_target_state("active", "explode")
        # activate is only legal from provisioned, resume only from suspended,
        # so picking the wrong entry is refused even though both land on active
        with self.assertRaises(ValueError):
            governance.resolve_operation_target_state("suspended", "activate")
        with self.assertRaises(ValueError):
            governance.resolve_operation_target_state("provisioned", "resume")
        with self.assertRaises(ValueError):
            governance.resolve_operation_target_state("active", "activate")
        with self.assertRaises(ValueError):
            governance.resolve_operation_target_state("declared", "suspend")
        self.assertEqual(
            governance.resolve_operation_target_state("declared", "abandon"), "retired"
        )
        self.assertEqual(
            governance.resolve_operation_target_state("suspended", "retire"), "retired"
        )

    def test_principal_rule_is_fail_closed(self):
        governance.validate_database_governance_principal(uid=1, superuser_id=1, su=True)
        with self.assertRaises(PermissionError):
            governance.validate_database_governance_principal(uid=1, superuser_id=1, su=False)
        with self.assertRaises(PermissionError):
            # a sudo() product administrator is not the governed principal
            governance.validate_database_governance_principal(uid=42, superuser_id=1, su=True)


class TestPlatformDatabaseGovernanceMaintenanceAccess(unittest.TestCase):
    def test_capability_vocabulary(self):
        for capability in governance.MAINTENANCE_ACCESS_CAPABILITIES:
            self.assertEqual(governance.validate_maintenance_capability(capability), capability)
        with self.assertRaises(ValueError):
            governance.validate_maintenance_capability("drop_table")

    def test_max_validity_is_bounded(self):
        self.assertGreater(governance.MAINTENANCE_ACCESS_MAX_VALIDITY_HOURS, 0)
        self.assertLessEqual(governance.MAINTENANCE_ACCESS_MAX_VALIDITY_HOURS, 168)

    def test_maintenance_access_is_never_a_business_data_grant(self):
        self.assertFalse(governance.MAINTENANCE_ACCESS_GRANTS_BUSINESS_DATA_SCOPE)
        self.assertFalse(governance.maintenance_access_grants_business_data_scope())


class TestTenantOwnerPlatformAuthority(unittest.TestCase):
    grant = governance.TENANT_OWNER_GRANT_OPERATION
    revoke = governance.TENANT_OWNER_REVOKE_OPERATION

    def declaration(self, operation):
        scope = {
            "schema_version": first_authorization.TENANT_OWNER_SCHEMA,
            "operation": operation, "role_code": "tenant_owner",
            "tenant_key": "tenant_a", "database": "sc_tenant_a", "database_oid": "101",
            "authorization_id": "00000000-0000-4000-8000-000000000001",
            "instance_generation": "00000000-0000-4000-8000-000000000002",
            "database_uuid": "00000000-0000-4000-8000-000000000003",
            "executor_identity_key": "fixture.platform_owner_operator",
            "role_source_digest": "a" * 64, "company_id": 11, "registration_id": 21,
            "beneficiary_id": 31, "role_id": 41, "role_version_id": 51,
            "issued_at_utc": "2026-12-30T00:00:00Z", "valid_until_utc": "2026-12-31T00:00:00Z",
        }
        if operation == self.revoke:
            scope.update(assignment_id=61, grant_event_id=71)
        return scope

    def test_actions_bind_the_exact_target_and_cannot_substitute_for_importer_operations(self):
        grant, revoke = self.declaration(self.grant), self.declaration(self.revoke)
        self.assertNotEqual(first_authorization.tenant_owner_subject(grant), first_authorization.tenant_owner_subject(revoke))
        for field, changed in (
            ("tenant_key", "tenant_b"), ("beneficiary_id", 32), ("role_version_id", 52),
            ("database_oid", "102"),
        ):
            self.assertNotEqual(
                first_authorization.tenant_owner_subject(grant),
                first_authorization.tenant_owner_subject(dict(grant, **{field: changed})),
            )
        for scope in (
            dict(grant, role_code="executive"), dict(grant, operation="grant"),
            dict(grant, operation=self.revoke), dict(revoke, assignment_id=True),
            dict(revoke, grant_event_id=0),
        ):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                first_authorization.validate_tenant_owner_authorization(scope, check_window=False)
        for operation in (self.grant, self.revoke):
            self.assertEqual(governance.validate_maintenance_operations([operation]), (operation,))
            with self.assertRaisesRegex(ValueError, "MUST_STAND_ALONE"):
                governance.validate_maintenance_operations(["grant", operation])
        self.assertEqual(governance.validate_maintenance_operations(["provision", "grant"]), ("provision", "grant"))

    def test_platform_consumption_rechecks_the_approval_and_appends_one_audit(self):
        class AuditRows(list):
            def filtered(self, predicate):
                return AuditRows(filter(predicate, self))

            @property
            def result(self):
                return self[0].result

            @property
            def id(self):
                return self[0].id

        registration = SimpleNamespace(
            id=81, db_name="sc_tenant_a", tenant_key="tenant_a", data_purpose="customer",
            environment_role="customer_production", lifecycle_state="active", invalidate_recordset=lambda: None,
        )
        audit_rows = AuditRows()
        lock_log = []

        def create_audit(values):
            record = SimpleNamespace(id=91, **values)
            audit_rows.append(record)
            return record

        audits = SimpleNamespace(search=lambda domain: audit_rows, create=create_audit)
        audits.sudo = lambda: audits
        env = {
            "sc.platform.database.operation": audits,
            "sc.tenant.company.registration": SimpleNamespace(_serialize_tenant_keys=lock_log.append),
        }

        class Env(dict):
            uid = 1
            su = True
            cr = SimpleNamespace(dbname="control", execute=lambda query, values: lock_log.append(values))

        actor = Env(env)
        approval = SimpleNamespace(
            id=5, registration_id=registration, capability="migrate", state="approved",
            requested_by=6, approved_by=7, valid_from=datetime(2026, 12, 30), valid_until=datetime(2026, 12, 31),
            invalidate_recordset=lambda: None,
        )
        approval.exists = lambda: approval
        control = SimpleNamespace(env=actor)
        control.sudo = lambda: SimpleNamespace(browse=lambda access_id: approval)
        path = ROOT / "addons/smart_core/models/platform_database_registry.py"
        names = {"_tenant_owner_platform_scope", "_tenant_owner_access_matches", "_consume_tenant_owner_approval"}
        nodes = [function for function in ast.walk(ast.parse(path.read_text()))
                 if isinstance(function, ast.FunctionDef) and function.name in names]
        for node in nodes:
            node.decorator_list = []
        now = datetime(2026, 12, 30, 1)
        policy = SimpleNamespace(
            tenant_owner_subject=first_authorization.tenant_owner_subject,
            validate_tenant_owner_authorization=lambda block: first_authorization.validate_tenant_owner_authorization(block, now=now),
        )
        namespace = {
            "SUPERUSER_ID": 1, "AccessError": PermissionError, "ValidationError": ValueError,
            "is_declared_platform_control_database": lambda name, env: name == "control",
            "fields": SimpleNamespace(Datetime=SimpleNamespace(now=lambda: now)),
            "first_authorization": policy, "TENANT_OWNER_OPERATIONS": governance.TENANT_OWNER_OPERATIONS,
            "re": re,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
        for name in names - {"_consume_tenant_owner_approval"}:
            setattr(control, name, lambda *args, name=name: namespace[name](control, *args))
        consume = namespace["_consume_tenant_owner_approval"]
        for index, operation in enumerate((self.grant, self.revoke)):
            declaration = self.declaration(operation)
            if index:
                declaration["authorization_id"] = "00000000-0000-4000-8000-000000000004"
            readiness = {"approval_id": 5, "batch_id": 10, "assignment_id": 61,
                         "review_state": "validated", "review_sha256": "b" * 64}
            registration.instance_binding = {
                "generation": declaration["instance_generation"], "database_uuid": declaration["database_uuid"],
            }
            approval.authorized_operations = [operation]
            approval.operator_identity_key = declaration["executor_identity_key"]
            approval.subject_checksum = first_authorization.tenant_owner_subject(declaration)
            for changed in (dict(declaration, beneficiary_id=32), dict(declaration, role_version_id=52),
                            dict(declaration, tenant_key="tenant_b"), dict(declaration, database="sc_tenant_b")):
                with self.subTest(changed=changed), self.assertRaisesRegex(PermissionError, "SCOPE_MISMATCH"):
                    consume(control, changed, readiness)
            actor.uid = 99
            with self.assertRaisesRegex(PermissionError, "PLATFORM_OPERATOR_REQUIRED"):
                consume(control, declaration, readiness)
            actor.uid = 1
            approval.state = "revoked"
            self.assertEqual(consume(control, declaration, readiness), {"status": "inactive"})
            approval.state = "approved"
            if index:
                with self.assertRaisesRegex(ValueError, "READINESS_REQUIRED"):
                    consume(control, declaration, dict(readiness, assignment_id=62))
            receipt = consume(control, declaration, readiness)
            self.assertEqual(receipt["operation"], operation)
            self.assertEqual(receipt["status"], "consumed")
            self.assertEqual(consume(control, declaration, readiness), receipt)
            self.assertEqual(len(audit_rows), index + 1)
            with self.assertRaisesRegex(PermissionError, "CONSUMPTION_CONFLICT"):
                consume(control, declaration, dict(readiness, batch_id=11))
        self.assertIn((approval.id,), lock_log)
        self.assertIn((registration.id,), lock_log)


    def test_tenant_reader_requires_the_exact_version_instance_and_original_grant(self):
        class Env(dict):
            uid = 19
            cr = SimpleNamespace(dbname="sc_tenant_a", execute=lambda query: None, fetchone=lambda: ("101",))

            def ref(self, name, raise_if_not_found=True):
                return {"owner_group": 10, "smart_construction_core.group_sc_cap_business_config_admin": 20}[name]

        class Groups(set):
            trans_implied_ids = {20}

            def __sub__(self, group):
                return self.difference((group,))

        def model(record):
            return SimpleNamespace(sudo=lambda: SimpleNamespace(
                browse=lambda value: SimpleNamespace(exists=lambda: record if value == record.id else None),
                search=lambda *args, **kwargs: record,
            ))

        scope = self.declaration(self.grant)
        company = SimpleNamespace(id=11, is_platform_bootstrap_company=False)
        registration = SimpleNamespace(
            id=21, active=True, data_purpose="customer", tenant_key="tenant_a", company_id=company,
        )
        role = SimpleNamespace(id=41, company_id=company, source_kind="product_default",
                               source_key="tenant_owner", state="enabled")
        version = SimpleNamespace(
            id=51, state="published", source_kind="product_default", role_id=role,
            company_scope_mode="authorized_companies", operation_strategy_scope="all",
            source_key="tenant_owner", source_digest=scope["role_source_digest"], _grant_roots=lambda: [10],
        )
        role.current_version_id = version
        beneficiary = SimpleNamespace(
            id=31, active=True, share=False, sc_group_authority_state={"assignment-origin": [10]},
            _sc_authorized_company_ids=lambda: [11, 12],
            _sc_tenant_owner_authorized_company_ids=lambda: [11],
        )
        assignment = SimpleNamespace(
            id=61, state="active", role_id=role, user_id=beneficiary, version_id=version,
            _source=lambda: "assignment-origin",
        )
        event = SimpleNamespace(id=71, action="activate", details={"authority_source": "verified_tenant_owner"})
        params = {"sc.tenant.bound_tenant_key": "tenant_a", "database.uuid": scope["database_uuid"],
                  "generation": scope["instance_generation"]}
        env = Env({
            "ir.config_parameter": SimpleNamespace(sudo=lambda: SimpleNamespace(get_param=params.get)),
            "sc.tenant.company.registration": model(registration), "res.users": model(beneficiary),
            "sc.business.role.version": model(version), "sc.user.role.assignment": model(assignment),
            "sc.business.role.event": model(event),
            "res.groups": SimpleNamespace(sudo=lambda: SimpleNamespace(browse=Groups)),
        })
        namespace = {
            "SUPERUSER_ID": 1, "AccessError": PermissionError,
            "first_authorization_policy": SimpleNamespace(
                tenant_owner_subject=first_authorization.tenant_owner_subject,
                validate_tenant_owner_authorization=lambda block: first_authorization.validate_tenant_owner_authorization(
                    block, check_window=False),
                assert_signed_import_executor=lambda env, identity: {"operator": {"id": 19, "company_ids": [11]}},
            ),
            "data_space_provisioning": SimpleNamespace(
                environment_role=lambda env: "customer_production", OPENING_INSTANCE_PARAM="generation",
            ),
            "PRODUCT_DEFAULT_SOURCE": "product_default",
            "TENANT_OWNER_GROUP": "owner_group",
            "AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER": "verified_tenant_owner",
            "TENANT_OWNER_REVOKE_OPERATION": self.revoke,
            "_controlled_assignment_groups": lambda env: Groups({10, 99}),
            "verified_sources": lambda state: state,
        }
        path = ROOT / "addons/smart_construction_core/models/support/business_role_change.py"
        names = {"_read_tenant_owner_authority", "_tenant_owner_target"}
        nodes = [function for function in ast.walk(ast.parse(path.read_text()))
                 if isinstance(function, ast.FunctionDef) and function.name in names]
        for node in nodes:
            node.decorator_list = []
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
        target = SimpleNamespace(env=env, _supplement_executor=lambda scope: SimpleNamespace(id=19))
        target._tenant_owner_target = lambda scope: namespace["_tenant_owner_target"](target, scope)
        read_target = namespace["_read_tenant_owner_authority"]

        def receipt(declaration):
            return {
                "status": "consumed", "operation_id": 90, "operation": declaration["operation"],
                "authorization_id": declaration["authorization_id"],
                "subject_sha256": first_authorization.tenant_owner_subject(declaration),
                "readiness": {"approval_id": 8, "batch_id": 9, "assignment_id": 61, "review_state": "validated"},
            }

        self.assertEqual(read_target(target, scope, receipt(scope)),
                         (scope, version, beneficiary, assignment))
        with patch.object(beneficiary, "_sc_tenant_owner_authorized_company_ids", return_value=[12]):
            with self.assertRaisesRegex(PermissionError, "BENEFICIARY_INVALID"):
                read_target(target, scope, receipt(scope))
        for field, value, error in (
            ("database_oid", "999", "INSTANCE_MISMATCH"),
            ("registration_id", 999, "REGISTRATION_MISMATCH"),
            ("role_version_id", 999, "ROLE_VERSION_MISMATCH"),
            ("beneficiary_id", 999, "BENEFICIARY_INVALID"),
        ):
            changed = dict(scope, **{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(PermissionError, error):
                read_target(target, changed, receipt(changed))
        with self.assertRaisesRegex(PermissionError, "PLATFORM_CONSUMPTION_REQUIRED"):
            read_target(target, scope, dict(receipt(scope), operation=self.revoke))
        revoke = self.declaration(self.revoke)
        beneficiary.active = False
        self.assertEqual(read_target(target, revoke, receipt(revoke))[-1], assignment)
        event.details = {"authority_source": "enterprise_admin"}
        with self.assertRaisesRegex(PermissionError, "GRANT_SOURCE_MISMATCH"):
            read_target(target, revoke, receipt(revoke))


    def test_native_role_execution_stops_before_writes_without_platform_receipt(self):
        path = ROOT / "addons/smart_construction_core/models/support/business_role_change.py"
        node = next(function for function in ast.walk(ast.parse(path.read_text()))
                    if isinstance(function, ast.FunctionDef) and function.name == "_execute_confirmed")
        calls = []

        def read_authority(scope, consumption):
            calls.append(consumption)
            raise PermissionError("TENANT_OWNER_PLATFORM_CONSUMPTION_REQUIRED")

        batch = SimpleNamespace(
            authority_source="verified_tenant_owner", state="preview", validation_status="validated",
            ensure_one=lambda: None, _check_execution_management=lambda: None,
            _read_tenant_owner_authority=read_authority, tenant_owner_declaration=self.declaration(self.grant),
        )
        batch.sudo = lambda: batch
        namespace = {"AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER": "verified_tenant_owner"}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), namespace)
        with self.assertRaisesRegex(PermissionError, "PLATFORM_CONSUMPTION_REQUIRED"):
            namespace[node.name](batch)
        self.assertEqual(calls, [None])
        self.assertEqual(batch.state, "preview")


class TestPlatformDatabaseGovernanceGuard(unittest.TestCase):
    def test_repository_guard_has_no_failures(self):
        self.assertEqual(governance_guard.check(), [])

    def test_rehearsal_must_keep_every_lifecycle_call_inside_rollback(self):
        path = ROOT / governance_guard.REHEARSAL_RUNTIME
        source = path.read_text(encoding="utf-8")
        self.assertTrue(governance_guard._rollback_only_rehearsal(source))
        self.assertFalse(governance_guard._rollback_only_rehearsal(
            source + '\nregistry._apply_operation("outside", "activate")\n'
        ))
        self.assertFalse(governance_guard._rollback_only_rehearsal(
            source.replace('Registry._apply_operation(database, "provision")',
                           'env.cr.commit()')
        ))
        self.assertFalse(governance_guard._rollback_only_rehearsal(
            source.replace("        env.cr.rollback()\n        env.invalidate_all()",
                           "        env.invalidate_all()")
        ))

    def test_unexpected_production_caller_is_visible(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "addons").mkdir()
            (root / "addons" / "unauthorized.py").write_text(
                "registry._register_database()\n",
                encoding="utf-8",
            )
            self.assertEqual(
                governance_guard._production_callers(
                    root, "_register_database"
                ),
                ["addons/unauthorized.py"],
            )


if __name__ == "__main__":
    unittest.main()
