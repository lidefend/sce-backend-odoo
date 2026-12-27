"""Platform database governance: real principals, real boundary, no bypass.

These cases exercise the platform capability rather than its source text: one
governed database registration, its managed lifecycle entries, and the separate
maintenance authorization. The two boundaries the owner named are asserted
directly -- database isolation never replaces record permission, and platform
database management never grants customer business data read.
"""
import os
import json

from unittest.mock import patch

from odoo import SUPERUSER_ID, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.addons.smart_core.models import platform_tenant_management
from odoo.addons.smart_core.security.platform_admin import platform_control_scope
from odoo.addons.smart_core.security.namespace_resolver import resolve_instance
from .entry_namespace_test_support import configure_test_entry_namespace


@tagged("post_install", "-at_install", "platform_database_governance")
class TestPlatformDatabaseGovernance(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A customer-purpose registration is a signed maintenance import, not a
        # plain create. Present the same capability the governed entry expects
        # (never bypass the boundary); the demo space below is created through
        # the maintenance-only non-customer entry as usual.
        cls.maintenance_secret = "g" * 64
        maintenance = patch.dict(
            os.environ,
            {"SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY": cls.maintenance_secret},
        )
        maintenance.start()
        cls.addClassCleanup(maintenance.stop)

        cls.Registry = cls.env["sc.platform.database.registration"]
        cls.Operation = cls.env["sc.platform.database.operation"]
        cls.Access = cls.env["sc.platform.maintenance.access"]

        cls.space = cls.env["sc.tenant.company.registration"].with_user(
            SUPERUSER_ID
        )._create_non_customer_space(
            tenant_key="dbgov-demo-space", purpose="demo", company_name="DBGov demo space"
        )
        cls.demo_company = cls.space.company_id

        cls.customer_company = cls.env["res.company"].create({"name": "DBGov customer tenant"})
        cls.customer_registration = cls.env["sc.tenant.company.registration"].with_user(
            SUPERUSER_ID
        ).with_context(
            sc_tenant_payload_import=True,
            sc_tenant_payload_maintenance_capability=cls.maintenance_secret,
        ).create({
            "tenant_key": "dbgov-customer-space",
            "company_id": cls.customer_company.id,
            "source_module": "platform_database_governance_unit",
            "source_external_key": "unit-customer",
        })

        cls.platform_admin = cls.env["res.users"].create({
            "name": "DBGov platform admin",
            "login": "dbgov_platform_admin",
            "company_id": cls.demo_company.id,
            "company_ids": [(6, 0, [cls.demo_company.id, cls.customer_company.id])],
            "groups_id": [(6, 0, [
                cls.env.ref("base.group_user").id,
                cls.env.ref("smart_core.group_smart_core_admin").id,
                cls.env.ref("smart_core.group_smart_core_non_customer_data_user").id,
            ])],
        })
        cls.security_admin = cls.env["res.users"].create({
            "name": "DBGov security admin",
            "login": "dbgov_security_admin",
            "company_id": cls.demo_company.id,
            "company_ids": [(6, 0, [cls.demo_company.id, cls.customer_company.id])],
            "groups_id": [(6, 0, [
                cls.env.ref("base.group_user").id,
                cls.env.ref("smart_core.group_smart_core_security_admin").id,
            ])],
        })
        # Neither the requester nor an approver: the "no authority" counter-example
        # must not also be a self-approval, or the two refusals would collapse.
        cls.bystander = cls.env["res.users"].create({
            "name": "DBGov bystander",
            "login": "dbgov_bystander",
            "company_id": cls.demo_company.id,
            "company_ids": [(6, 0, [cls.demo_company.id])],
            "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        cls.db_name = "sc_db_gov_unit"

    def setUp(self):
        super().setUp()
        # A cloned installation template can already reserve the control duty.
        control_namespace = self.env["sc.platform.namespace"].sudo().search([
            ("duty_key", "=", "platform_control"),
            ("audience", "=", "platform-admin"),
        ], limit=1)
        if control_namespace:
            control_namespace.database_name = self.env.cr.dbname
        configure_test_entry_namespace(
            self.env,
            alias="platform",
            audience="platform-admin",
            duty_key="platform_control",
            platform_control=True,
        )
        self.platform_admin = self.platform_admin.with_env(self.env)
        self.security_admin = self.security_admin.with_env(self.env)
        self.bystander = self.bystander.with_env(self.env)
        assert resolve_instance(self.env).audience == "platform-admin"

    # ------------------------------------------------------------------
    # registration + lifecycle
    # ------------------------------------------------------------------
    def test_registration_requires_the_governed_maintenance_principal(self):
        with self.assertRaises(AccessError):
            self.Registry.with_user(self.platform_admin)._register_database(
                db_name="sc_db_gov_denied",
                environment_role="platform_internal_demo",
                data_purpose="demo",
            )

    def test_unknown_role_or_purpose_is_refused(self):
        with self.assertRaises(ValidationError):
            self.Registry._register_database(
                db_name="sc_db_gov_bad_role",
                environment_role="not_a_role",
                data_purpose="demo",
            )
        with self.assertRaises(ValidationError):
            self.Registry._register_database(
                db_name="sc_db_gov_bad_purpose",
                environment_role="industry_acceptance",
                data_purpose="demo",
            )
        with self.assertRaises(ValidationError):
            self.Registry._register_database(
                db_name="sc_db_gov_bad_purpose_value",
                environment_role="platform_internal_demo",
                data_purpose="customer",
            )

    def test_lifecycle_readback_matches_persisted_audit(self):
        registered = self.Registry._register_database(
            db_name=self.db_name, environment_role="platform_internal_demo",
            data_purpose="demo", tenant_key="dbgov-demo-space",
        )
        record = self.Registry._resolve_entry(self.db_name)
        self.assertEqual(registered["last_operation"], "register")
        self.assertEqual(registered["operation_count"], 1)
        for count, (operation, prior, target) in enumerate([
            ("provision", "declared", "provisioned"),
            ("activate", "provisioned", "active"),
            ("suspend", "active", "suspended"),
        ], start=2):
            result = self.Registry._apply_operation(self.db_name, operation)
            audit = record.operation_ids.sorted("id")[-1]
            self.assertEqual((audit.from_state, audit.to_state), (prior, target))
            self.assertEqual(result["last_operation"], operation)
            self.assertEqual(result["operation_count"], count)
            self.assertEqual(result, record.readback())
            self.assertEqual(audit.result, record.last_readback)
            self.assertEqual(audit.result, result)

    def test_operation_reason_and_execution_identity_survive_in_audit(self):
        reason, execution_id = "isolated lifecycle rehearsal", "a" * 32
        result = self.Registry._register_database(
            db_name=self.db_name, environment_role="platform_internal_demo",
            data_purpose="demo", tenant_key="dbgov-demo-space",
            reason=reason, execution_id=execution_id,
        )
        record = self.Registry._resolve_entry(self.db_name)
        self.assertEqual(result["operation_request"], {"reason": reason, "execution_id": execution_id})
        self.assertEqual(record.operation_ids.sorted("id")[-1].result, result)
        result = self.Registry._apply_operation(
            self.db_name, "provision", reason="verify provision", execution_id="b" * 32,
        )
        audit = record.operation_ids.sorted("id")[-1]
        self.assertEqual(audit.result["operation_request"],
                         {"reason": "verify provision", "execution_id": "b" * 32})
        self.assertEqual(audit.result, result)

    def test_lifecycle_entries_are_governed_and_audited(self):
        readback = self.Registry._register_database(
            db_name=self.db_name,
            environment_role="platform_internal_demo",
            data_purpose="demo",
            tenant_key="dbgov-demo-space",
        )
        self.assertEqual(readback["lifecycle_state"], "declared")
        self.assertEqual(readback["strategy"], "single_db_multi_company")
        self.assertFalse(readback["grants_business_data_scope"])

        # declared -> active is not declared, so it must fail closed.
        with self.assertRaises(ValidationError):
            self.Registry._apply_operation(self.db_name, "activate")
        with self.assertRaises(ValidationError):
            self.Registry._apply_operation(self.db_name, "not_an_operation")

        self.assertEqual(
            self.Registry._apply_operation(self.db_name, "provision")["lifecycle_state"],
            "provisioned",
        )
        # suspended cannot be reached directly from provisioned
        with self.assertRaises(ValidationError):
            self.Registry._apply_operation(self.db_name, "suspend")
        self.assertEqual(
            self.Registry._apply_operation(self.db_name, "activate")["lifecycle_state"], "active"
        )
        self.assertEqual(
            self.Registry._apply_operation(self.db_name, "suspend")["lifecycle_state"], "suspended"
        )
        self.assertEqual(
            self.Registry._apply_operation(self.db_name, "resume")["lifecycle_state"], "active"
        )
        self.assertEqual(
            self.Registry._apply_operation(self.db_name, "retire")["lifecycle_state"], "retired"
        )
        with self.assertRaises(ValidationError):
            self.Registry._apply_operation(self.db_name, "activate")

        record = self.Registry._resolve_entry(self.db_name)
        self.assertEqual(record.last_operation, "retire")
        self.assertEqual(record.last_readback["lifecycle_state"], "retired")
        # register + provision + activate + suspend + resume + retire
        self.assertEqual(len(record.operation_ids), 6)
        self.assertFalse(record.operation_ids.filtered(lambda row: not row.actor_id))
        with self.assertRaises(UserError):
            record.operation_ids[0].write({"operation": "tampered"})
        with self.assertRaises(UserError):
            record.operation_ids[0].unlink()

    def test_database_registration_identity_is_immutable(self):
        self.Registry._register_database(
            db_name=self.db_name,
            environment_role="platform_internal_demo",
            data_purpose="demo",
        )
        record = self.Registry._resolve_entry(self.db_name)
        with self.assertRaises(UserError):
            record.write({"db_name": "sc_db_gov_renamed"})
        with self.assertRaises(UserError):
            record.unlink()
        with self.assertRaises(ValidationError):
            self.Registry._register_database(
                db_name=self.db_name,
                environment_role="platform_internal_demo",
                data_purpose="demo",
            )

    def _declared_namespace(
        self,
        db_name,
        namespace_id,
        *,
        data_purpose="demo",
        environment_role="platform_internal_demo",
    ):
        self.Registry._register_database(
            db_name=db_name,
            environment_role=environment_role,
            data_purpose=data_purpose,
            tenant_key="dbgov-provision-job",
            database_role="%s_app" % db_name,
        )
        return self.env["sc.platform.namespace"].sudo().with_context(
            sc_platform_namespace_managed=True
        ).create({
            "namespace_id": namespace_id,
            "display_name": "DBGov provisioning tenant",
            "database_name": db_name,
            "duty_key": db_name,
            "tenant_key": "dbgov-provision-job",
            "audience": "tenant",
        })

    def test_database_create_returns_an_observable_background_job(self):
        db_name = "sc_db_gov_provision"
        namespace = self._declared_namespace(
            db_name,
            "ns_123456789abc",
        )
        cron = self.env.ref(
            "smart_core.ir_cron_sc_platform_database_provision"
        )
        trigger_count = self.env["ir.cron.trigger"].sudo().search_count([
            ("cron_id", "=", cron.id),
        ])
        with patch.object(
            platform_tenant_management,
            "declared_tenant_product_modules",
            return_value=["smart_core"],
        ), patch.object(
            platform_tenant_management,
            "declared_tenant_admin_group_xmlids",
            return_value=["smart_core.group_smart_core_admin"],
        ), patch.object(
            platform_tenant_management.db_service,
            "exp_db_exist",
            side_effect=[False, True],
        ), patch.object(
            platform_tenant_management.db_service,
            "_create_empty_database",
        ), patch.object(
            platform_tenant_management.db_service,
            "_initialize_db",
        ), patch.object(
            platform_tenant_management.PlatformDatabaseCreateWizard,
            "_ensure_tenant_database_role",
        ):
            wizard = self.env[
                "sc.platform.database.create.wizard"
            ].with_user(self.platform_admin).create({
                "namespace_id": namespace.id,
                "company_name": "DBGov Provisioning Tenant",
                "admin_login": "admin",
                "admin_password": "test-only-password",
                "language": "zh_CN",
            })
            result = wizard.action_create_database()
            replay = wizard.action_create_database()

        job = self.env["sc.ops.job"].sudo().browse(result["res_id"])
        self.assertEqual(result["res_model"], "sc.ops.job")
        self.assertEqual(
            result.get("id"),
            self.env.ref("smart_core.action_sc_ops_job").id,
        )
        self.assertEqual(result["view_mode"], "form")
        self.assertEqual(replay["res_id"], job.id)
        self.assertEqual(job.job_type, "platform.database.provision")
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.progress, 10)
        self.assertTrue(job.current_stage)
        self.assertTrue(job.status_message)
        self.assertNotIn("admin_password", job.payload_json)
        self.assertNotIn("password", job.payload_json)
        self.assertEqual(
            job.payload_json["company_name"],
            "DBGov Provisioning Tenant",
        )
        self.assertEqual(
            self.env["ir.cron.trigger"].sudo().search_count([
                ("cron_id", "=", cron.id),
            ]),
            trigger_count + 1,
        )

    def test_customer_opening_receipt_gates_activation(self):
        historical_db = "sc_db_gov_historical_opening"
        legacy = self._declared_namespace(
            historical_db, "ns_941f22fab234",
            data_purpose="customer", environment_role="customer_production",
        )
        self.Registry._apply_operation(historical_db, "provision")
        legacy_target = {"database": historical_db, "tenant_key": legacy.tenant_key, "duty_key": legacy.duty_key}
        legacy_proof = {"company_id": 2, "registration_id": 1, "admin_id": 2}
        self.env.cr.execute(
            "UPDATE sc_platform_namespace SET business_opened_at = NOW(), business_opening_proof = %s WHERE id = %s",
            (json.dumps(legacy_proof), legacy.id),
        )
        legacy.invalidate_recordset()
        snapshot = legacy._read_legacy_reconciliation(**legacy_target)
        self.assertEqual(snapshot["binding"], {})
        witness = {
            "namespace_id": snapshot["namespace_id"], "historical_receipt_sha256": snapshot["historical_receipt_sha256"],
            "database_uuid": "00000000-0000-4000-8000-000000000009", "database_oid": "12345",
            "company_id": 1, "registration_id": 1, "admin_id": 2, "declaration_sha256": "9" * 64,
        }
        reconcile = {**legacy_target, "operation": "reconcile", "previous_generation": None, "evidence_ref": "historical-orm"}
        for invalid in (None, dict(witness, historical_receipt_sha256="0" * 64),
                        dict(witness, namespace_id="ns_000000000999")):
            with self.assertRaisesRegex(ValidationError, "RECONCILIATION_WITNESS_MISMATCH"):
                legacy._begin_database_instance(**reconcile, reconciliation=invalid)
        self.assertEqual(legacy._read_legacy_reconciliation(**legacy_target)["binding"], {})
        enrolled = legacy._begin_database_instance(**reconcile, reconciliation=witness)
        self.assertEqual(legacy._begin_database_instance(**reconcile, reconciliation=witness), enrolled)
        with self.assertRaisesRegex(ValidationError, "RECONCILIATION_WITNESS_MISMATCH"):
            legacy._begin_database_instance(**reconcile, reconciliation=dict(witness, company_id=3))
        with self.assertRaisesRegex(ValidationError, "RECONCILIATION_WITNESS_MISMATCH"):
            legacy._bind_database_instance(
                **legacy_target, instance_generation=enrolled["generation"],
                database_uuid="00000000-0000-4000-8000-000000000010",
            )
        enrolled = legacy._bind_database_instance(
            **legacy_target, instance_generation=enrolled["generation"], database_uuid=witness["database_uuid"],
        )
        self.assertEqual(legacy._begin_database_instance(**reconcile, reconciliation=witness), enrolled)
        self.assertEqual(legacy.business_opening_proof, legacy_proof)
        legacy_audits = legacy._registration().operation_ids.filtered(lambda row: row.operation == "instance_begin")
        self.assertEqual(len(legacy_audits), 1)
        self.assertEqual(legacy_audits.result["instance_evidence"]["previous_opening"], legacy_proof)
        with self.assertRaisesRegex(UserError, "业务开通"):
            legacy._assert_business_opening_before_activation(legacy._registration())

        db_name = "sc_db_gov_opening"
        namespace = self._declared_namespace(
            db_name,
            "ns_42fedcba1234",
            data_purpose="customer",
            environment_role="customer_production",
        )
        self.Registry._apply_operation(db_name, "provision")
        target = {"database": db_name, "tenant_key": namespace.tenant_key, "duty_key": namespace.duty_key}
        instance = namespace._begin_database_instance(
            **target, operation="provision", evidence_ref="platform-orm-test", previous_generation=None,
        )
        database_uuid = "00000000-0000-4000-8000-000000000001"
        namespace._bind_database_instance(
            **target, instance_generation=instance["generation"], database_uuid=database_uuid,
        )
        manager = namespace.with_user(self.platform_admin)
        proof = {
            "instance_generation": instance["generation"],
            "database_uuid": database_uuid,
            "company_id": self.customer_company.id,
            "registration_id": self.customer_registration.id,
            "admin_id": self.bystander.id,
            "first_authorization_change_id": 501,
            "first_authorization_assignment_id": 502,
            "first_authorization_role_id": 503,
            "first_authorization_role_version_id": 504,
            "first_authorization_instance_generation": instance["generation"],
            "first_authorization_state": "completed",
            "enterprise_initialization_allowed": True,
        }
        args = {"database": db_name, "tenant_key": namespace.tenant_key, "proof": proof}
        with self.assertRaisesRegex(UserError, "业务开通"):
            manager.action_activate()
        with self.assertRaises(AccessError):
            manager._record_business_opening(**args)
        with self.assertRaises(AccessError):
            namespace.write({"business_opening_proof": proof})

        registration = namespace._registration()
        original_binding = registration.instance_binding
        original_history = registration.operation_ids.ids
        restore = {**target, "operation": "restore", "evidence_ref": "platform-orm-restore",
                   "previous_generation": instance["generation"]}
        with self.assertRaisesRegex(ValidationError, "RESTORE_PREDECESSOR_REQUIRED"):
            namespace._begin_database_instance(**restore)
        self.assertEqual(registration.instance_binding, original_binding)
        self.assertFalse(namespace.business_opened_at)
        self.assertFalse(namespace.business_opening_proof)
        self.assertEqual(registration.operation_ids.ids, original_history)

        historical = {key: value for key, value in proof.items() if not key.startswith("first_authorization_")}
        self.env.cr.execute(
            "UPDATE sc_platform_namespace SET business_opened_at = NOW(), business_opening_proof = %s WHERE id = %s",
            (json.dumps(historical), namespace.id),
        )
        namespace.invalidate_recordset()
        historical_opened_at = namespace.business_opened_at
        with self.assertRaisesRegex(ValidationError, "RESTORE_PREDECESSOR_REQUIRED"):
            namespace._begin_database_instance(**restore)
        self.assertEqual(registration.instance_binding, original_binding)
        self.assertEqual(registration.operation_ids.ids, original_history)
        self.assertEqual(namespace.business_opening_proof, historical)
        self.assertEqual(namespace.business_opened_at, historical_opened_at)
        self.assertEqual(namespace.lifecycle_state, "provisioned")
        with self.assertRaisesRegex(UserError, "业务开通"):
            manager.action_activate()

        idle_target = {"database": db_name, "tenant_key": namespace.tenant_key, "duty_key": namespace.duty_key}
        self.assertEqual(namespace._claim_business_opening(**idle_target), {"state": "idle"})
        self.assertEqual(namespace._claim_business_opening(
            **dict(idle_target, database="sc_db_gov_not_registered"),
        ), {"state": "idle"})
        request = manager.action_open_business_opening()
        self.assertEqual(manager.action_open_business_opening()["res_id"], request["res_id"])
        self.assertEqual(manager.business_opening_state, "queued")
        with self.assertRaisesRegex(ValidationError, "TARGET_MISMATCH"):
            namespace._record_business_opening(**dict(args, tenant_key="wrong-tenant"))
        target = {key: args[key] for key in ("database", "tenant_key")}
        target["duty_key"] = namespace.duty_key
        claim = namespace._claim_business_opening(**target)
        self.assertEqual(claim["job_id"], request["res_id"])
        proof["first_authorization_task_id"] = claim["job_id"]
        self.assertEqual(namespace._claim_business_opening(**target), {"state": "busy"})
        namespace._business_opening_job().heartbeat_at = fields.Datetime.subtract(fields.Datetime.now(), minutes=16)
        claim = namespace._claim_business_opening(**target)
        self.assertEqual(claim["job_id"], request["res_id"])
        self.assertEqual(namespace._business_opening_job().result_json["failure_stage"], "tenant_unknown")
        for stage in ("tenant", "tenant_unknown", "carrier"):
            self.assertEqual(namespace._fail_business_opening(
                **target, claim=claim, stage=stage,
            ), {"state": "failed"})
            failed = namespace._business_opening_job()
            self.assertEqual(failed.result_json["failure_stage"], "tenant_unknown")
            self.assertEqual(manager.action_open_business_opening()["res_id"], request["res_id"])
            next_claim = namespace._claim_business_opening(**target)
            self.assertEqual(next_claim["job_id"], request["res_id"])
            self.assertEqual(next_claim["receipt_source_task_id"], request["res_id"])
            self.assertFalse(next_claim["resume_receipt"])
            self.assertNotEqual(next_claim["attempt"], claim["attempt"])
            with self.assertRaisesRegex(ValidationError, "CLAIM_MISMATCH"):
                namespace._record_business_opening(**target, claim=claim, proof=proof)
            claim = next_claim
        self.assertEqual(namespace._fail_business_opening(
            **target, claim=claim, stage="receipt",
        ), {"state": "failed"})
        retry = manager.action_open_business_opening()
        retry_claim = namespace._claim_business_opening(**target)
        self.assertNotEqual(retry["res_id"], request["res_id"])
        self.assertEqual(retry_claim["job_id"], retry["res_id"])
        self.assertTrue(retry_claim["resume_receipt"])
        self.assertEqual(retry_claim["receipt_source_task_id"], claim["job_id"])
        scope = namespace._inspect_business_opening_claim(**target, claim=retry_claim)
        self.assertEqual(scope["receipt_source_task_id"], claim["job_id"])
        with self.assertRaisesRegex(ValidationError, "TASK_MISMATCH"):
            namespace._record_business_opening(**target, claim=retry_claim, proof={
                **proof, "first_authorization_task_id": retry_claim["job_id"],
            })
        with self.assertRaisesRegex(ValidationError, "CLAIM_MISMATCH"):
            namespace._record_business_opening(**args, claim=claim, duty_key=target["duty_key"])
        self.assertEqual(namespace._record_business_opening(
            **args, claim=retry_claim, duty_key=target["duty_key"],
        ), namespace.namespace_id)
        self.assertEqual(namespace._record_business_opening(**args), namespace.namespace_id)
        self.assertEqual(namespace._record_business_opening(**args), namespace.namespace_id)
        self.assertEqual(namespace.business_opening_state, "ready")
        self.assertEqual(namespace.business_opening_job_id.status, "done")
        copied = namespace.copy_data()[0]
        self.assertNotIn("business_opened_at", copied)
        self.assertNotIn("business_opening_proof", copied)
        self.assertTrue(manager.action_activate())
        self.assertEqual(namespace.lifecycle_state, "active")

        replacement = namespace._begin_database_instance(**restore)
        self.assertEqual(namespace._begin_database_instance(**restore), replacement)
        with self.assertRaisesRegex(ValidationError, "GENERATION_MISMATCH"):
            namespace._begin_database_instance(**{**restore, "previous_generation": replacement["generation"]})
        self.assertNotEqual(replacement["generation"], instance["generation"])
        self.assertEqual(namespace.lifecycle_state, "active")
        self.assertEqual(namespace.business_opening_state, "unverified")
        self.assertEqual(namespace._claim_business_opening(**target), {"state": "idle"})
        history = namespace._registration().operation_ids.filtered(
            lambda row: row.operation == "instance_begin"
        )
        self.assertIn(proof, [row.result["instance_evidence"]["previous_opening"] for row in history])
        namespace._bind_database_instance(
            **target, instance_generation=replacement["generation"], database_uuid=database_uuid,
        )
        self.assertEqual(namespace.business_opening_state, "pending")
        with self.assertRaisesRegex(ValidationError, "INSTANCE_GENERATION_MISMATCH"):
            namespace._record_business_opening(**args, claim=retry_claim)
        with self.assertRaisesRegex(UserError, "业务开通"):
            namespace._assert_business_opening_before_activation(namespace._registration())
        with self.assertRaisesRegex(UserError, "对账"):
            manager.action_open_business_opening()
        new_proof = {
            **proof, "instance_generation": replacement["generation"],
            "restore_evidence_ref": restore["evidence_ref"],
            "effective_role_version_id": proof["first_authorization_role_version_id"],
        }
        with self.assertRaisesRegex(ValidationError, "LINEAGE_MISMATCH"):
            namespace._record_business_opening(**target, proof={
                **new_proof, "first_authorization_task_id": retry_claim["job_id"],
            })
        for _ in range(2):
            self.assertEqual(namespace._record_business_opening(**target, proof=new_proof), namespace.namespace_id)
        self.assertEqual(namespace._claim_business_opening(**target), {"state": "done"})
        with self.assertRaisesRegex(ValidationError, "OPERATION_COMPLETED"):
            namespace._begin_database_instance(**restore)
        with self.assertRaisesRegex(ValidationError, "GENERATION_MISMATCH"):
            namespace._begin_database_instance(**{**restore, "previous_generation": replacement["generation"]})
        later = namespace._begin_database_instance(
            **{**restore, "evidence_ref": "platform-orm-second-restore", "previous_generation": replacement["generation"]}
        )
        namespace._bind_database_instance(
            **target, instance_generation=later["generation"], database_uuid=database_uuid,
        )
        with self.assertRaisesRegex(ValidationError, "OPERATION_COMPLETED"):
            namespace._begin_database_instance(**{**restore, "previous_generation": later["generation"]})
        with self.assertRaisesRegex(ValidationError, "OPERATION_COMPLETED"):
            namespace._read_database_instance(**target, reset_reference=restore["evidence_ref"])
        reset = namespace._begin_database_instance(
            **target, operation="reset", evidence_ref="platform-orm-reset",
            previous_generation=later["generation"], reset_source={"database_oid": "71"},
        )
        reset_binding = {
            **target, "instance_generation": reset["generation"], "database_uuid": database_uuid,
        }
        for same_database in ({}, {"reset_database_oid": "71"}):
            with self.assertRaisesRegex(ValidationError, "RESET_REPLACEMENT_REQUIRED"):
                namespace._bind_database_instance(**reset_binding, **same_database)
        replacement = namespace._bind_database_instance(**reset_binding, reset_database_oid="72")
        self.assertEqual(replacement["reset_database_oid"], "72")

    def test_database_provision_job_tracks_progress_and_recovers(self):
        db_name = "sc_db_gov_progress"
        namespace = self._declared_namespace(
            db_name,
            "ns_abcdef123456",
            data_purpose="customer",
            environment_role="customer_production",
        )
        registration = self.env[
            "sc.platform.database.registration"
        ].sudo().search([("db_name", "=", db_name)], limit=1)
        job = self.env["sc.ops.job"].sudo().create({
            "name": "Provision progress test",
            "job_type": "platform.database.provision",
            "namespace_id": namespace.id,
            "status": "queued",
            "payload_json": {
                "namespace_id": namespace.id,
                "registration_id": registration.id,
                "db_name": db_name,
                "database_role": registration.database_role,
                "company_name": "DBGov Customer Tenant",
                "admin_login": "admin",
                "product_modules": [
                    "smart_core",
                    "smart_construction_core",
                ],
                "admin_group_xmlids": [
                    "smart_core.group_smart_core_admin",
                ],
            },
        })
        with patch.object(
            platform_tenant_management,
            "_tenant_module_states",
            side_effect=[
                {
                    "smart_core": "uninstalled",
                    "smart_construction_core": "uninstalled",
                },
                {
                    "smart_core": "installed",
                    "smart_construction_core": "installed",
                },
            ],
        ), patch.object(
            platform_tenant_management,
            "_install_tenant_module",
        ) as install_module, patch.object(
            platform_tenant_management,
            "_prepare_customer_business_company",
        ) as prepare_company, patch.object(
            platform_tenant_management,
            "_bind_tenant_environment_identity",
            return_value="00000000-0000-4000-8000-000000000001",
        ) as bind_identity, patch.object(
            platform_tenant_management,
            "_prepare_customer_admin_account",
        ) as prepare_admin, patch.object(
            platform_tenant_management.PlatformDatabaseCreateWizard,
            "_transfer_database_ownership",
        ):
            processed = (
                platform_tenant_management
                .process_platform_database_provision_jobs(
                    self.env,
                    commit=False,
                )
            )

        self.assertEqual(processed, 1)
        self.assertEqual(
            [call.args for call in install_module.call_args_list],
            [
                (db_name, "smart_core"),
                (db_name, "smart_construction_core"),
            ],
        )
        prepare_company.assert_called_once_with(
            db_name,
            company_name="DBGov Customer Tenant",
            admin_login="admin",
        )
        bind_identity.assert_called_once_with(
            db_name,
            tenant_key="dbgov-provision-job",
            environment_role="customer_production",
            instance_generation=registration.instance_binding["generation"],
        )
        prepare_admin.assert_called_once_with(
            db_name,
            "admin",
        )
        job.invalidate_recordset()
        self.assertEqual(job.status, "done")
        self.assertEqual(job.progress, 100)
        self.assertEqual(job.current_stage, "完成")
        self.assertEqual(
            registration.lifecycle_state,
            "provisioned",
        )
        self.assertEqual(namespace.lifecycle_state, "provisioned")

    def test_database_provision_failure_is_visible_and_retryable(self):
        db_name = "sc_db_gov_failure"
        namespace = self._declared_namespace(
            db_name,
            "ns_987654321abc",
        )
        registration = self.env[
            "sc.platform.database.registration"
        ].sudo().search([("db_name", "=", db_name)], limit=1)
        job = self.env["sc.ops.job"].sudo().create({
            "name": "Provision failure test",
            "job_type": "platform.database.provision",
            "namespace_id": namespace.id,
            "status": "queued",
            "payload_json": {
                "namespace_id": namespace.id,
                "registration_id": registration.id,
                "db_name": db_name,
                "database_role": registration.database_role,
                "admin_login": "admin",
                "product_modules": ["smart_core"],
                "admin_group_xmlids": [
                    "smart_core.group_smart_core_admin",
                ],
            },
        })
        with patch.object(
            platform_tenant_management,
            "_tenant_module_states",
            return_value={"smart_core": "uninstalled"},
        ), patch.object(
            platform_tenant_management,
            "_install_tenant_module",
            side_effect=ValidationError("module installation failed"),
        ):
            platform_tenant_management.process_platform_database_provision_jobs(
                self.env,
                commit=False,
            )
        job.invalidate_recordset()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.current_stage, "失败")
        self.assertIn("module installation failed", job.error_message)
        self.assertEqual(registration.lifecycle_state, "declared")

        retry_job = job.with_user(self.platform_admin)
        result = retry_job.action_retry_platform_database_provision()
        job.invalidate_recordset()
        self.assertEqual(result["res_id"], job.id)
        self.assertEqual(job.status, "queued")
        self.assertEqual(job.progress, 10)

    def test_operational_assertion_fails_closed_before_activation(self):
        self.Registry._register_database(
            db_name=self.db_name,
            environment_role="platform_internal_demo",
            data_purpose="demo",
        )
        with self.assertRaises(UserError):
            self.Registry._assert_database_operational(self.db_name)
        self.Registry._apply_operation(self.db_name, "provision")
        self.Registry._apply_operation(self.db_name, "activate")
        self.assertTrue(self.Registry._assert_database_operational(self.db_name)["db_name"])

    # ------------------------------------------------------------------
    # maintenance access: explicit + independent + audited, never a data grant
    # ------------------------------------------------------------------
    #: One declared authority reference, reused by the cases below.  It is an
    #: input fact like the operator identity and the subject digest: a request
    #: that cites nothing cannot be approved, because the approver would be
    #: signing off on a claim that names no authority.
    EVIDENCE = "owner ruling 2026-10-16 authorizes this maintenance window"

    def _activated_database(self, db_name):
        self.Registry._register_database(
            db_name=db_name, environment_role="platform_internal_demo", data_purpose="demo"
        )
        self.Registry._apply_operation(db_name, "provision")
        self.Registry._apply_operation(db_name, "activate")

    def test_maintenance_access_needs_an_independent_approver(self):
        self._activated_database(self.db_name)
        requested = self.Access._request_access(
            self.db_name,
            "backup",
            "pre-upgrade snapshot",
            requester_id=self.platform_admin.id,
            evidence_reference=self.EVIDENCE,
        )
        self.assertEqual(requested["state"], "requested")
        with self.assertRaises(AccessError):
            # the requester may not approve their own maintenance access
            self.Access.with_user(self.platform_admin)._approve_access(requested["access_id"])
        with self.assertRaises(AccessError):
            # an independent identity without the security-admin role may not approve
            self.Access.with_user(self.bystander)._approve_access(requested["access_id"])
        approved = self.Access.with_user(self.security_admin)._approve_access(
            requested["access_id"]
        )
        self.assertEqual(approved["state"], "approved")
        self.assertFalse(approved["grants_business_data_scope"])
        self.assertTrue(approved["valid_until"])

    def test_maintenance_access_is_scoped_and_time_bounded(self):
        self._activated_database(self.db_name)
        opened = self.Access._request_access(
            self.db_name,
            "restore",
            "restore rehearsal",
            requester_id=self.platform_admin.id,
            evidence_reference=self.EVIDENCE,
        )
        self.Access.with_user(self.security_admin)._approve_access(opened["access_id"])
        self.assertTrue(self.Access._assert_access_authorized(self.db_name, "restore"))
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        # an unregistered database is refused as an unknown governed object
        with self.assertRaises(ValidationError):
            self.Access._assert_access_authorized("sc_db_gov_unregistered", "restore")
        with self.assertRaises(ValidationError):
            self.Access._request_access(
                self.db_name,
                "not_a_capability",
                "nope",
                requester_id=self.platform_admin.id,
                evidence_reference=self.EVIDENCE,
            )
        with self.assertRaises(ValidationError):
            self.Access._request_access(
                self.db_name,
                "backup",
                "   ",
                requester_id=self.platform_admin.id,
                evidence_reference=self.EVIDENCE,
            )

        self.Access.with_user(self.security_admin)._revoke_access(
            opened["access_id"], "the restore rehearsal is over"
        )
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "restore")

    def test_expired_maintenance_access_does_not_authorize(self):
        self._activated_database(self.db_name)
        opened = self.Access._request_access(
            self.db_name,
            "inspect",
            "diagnose",
            requester_id=self.platform_admin.id,
            evidence_reference=self.EVIDENCE,
        )
        self.Access.with_user(self.security_admin)._approve_access(opened["access_id"])
        access = self.Access.sudo().browse(opened["access_id"])
        access._super_write({"valid_until": fields.Datetime.subtract(fields.Datetime.now(), hours=1)})
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "inspect")

    def test_maintenance_access_never_widens_business_data_scope(self):
        self._activated_database(self.db_name)
        admin = self.platform_admin
        before = admin.with_user(admin)._sc_data_company_ids()
        self.assertIn(self.demo_company.id, before)
        self.assertNotIn(self.customer_company.id, before)

        opened = self.Access._request_access(
            self.db_name,
            "backup",
            "nightly backup",
            requester_id=self.platform_admin.id,
            evidence_reference=self.EVIDENCE,
        )
        self.Access.with_user(self.security_admin)._approve_access(opened["access_id"])
        access = self.Access.sudo().browse(opened["access_id"])

        self.assertFalse(access.grants_business_data_scope)
        self.assertFalse(access.business_data_scope_companies())
        self.assertEqual(admin.with_user(admin)._sc_data_company_ids(), before)

        # the one authoritative answer for "does this identity own customer
        # business data" ignores the administrator groups entirely.
        from odoo.addons.smart_core.security.platform_admin import (
            has_customer_business_data_scope,
        )

        self.assertFalse(has_customer_business_data_scope(admin))
        self.assertFalse(has_customer_business_data_scope(self.security_admin))

    # ------------------------------------------------------------------
    # the product entries: request / approve / reject / revoke / expire / query
    # ------------------------------------------------------------------
    def _migrate_request(self, requester=None, **overrides):
        scope = platform_control_scope(self.platform_admin)
        self.assertTrue(scope["is_platform_control_admin"], scope)
        facts = {
            "db_name": self.db_name,
            "capability": "migrate",
            "reason": "signed payload import for one customer duty",
            "evidence_reference": self.EVIDENCE,
            "operator_identity_key": "smart_core.svc_tenant_payload_operator_unit",
            "subject_checksum": "c" * 64,
            "authorized_operations": ["provision", "grant"],
        }
        facts.update(overrides)
        access = self.Access.with_user(requester or self.platform_admin)
        return access.request_access(**facts)

    def test_a_request_authorizes_nothing_until_it_is_approved(self):
        self._activated_database(self.db_name)
        before = self.Operation.sudo().search_count([])
        opened = self._migrate_request()
        self.assertEqual(opened["state"], "requested")
        self.assertEqual(opened["authorized_operations"], ["provision", "grant"])
        self.assertEqual(opened["evidence_reference"], self.EVIDENCE)
        self.assertEqual(opened["valid_until"], "")
        # The requester is the verified principal, and no decider exists yet.
        record = self.Access.sudo().browse(opened["access_id"])
        self.assertEqual(record.requested_by, self.platform_admin)
        self.assertFalse(record.approved_by)
        # Nothing is authorized yet, and the row records no decider.
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        # The only write before an approval is the request itself plus its audit.
        audit = self.Operation.sudo().search([("operation", "=", "maintenance_request")])
        self.assertEqual(len(audit), 1)
        self.assertEqual(self.Operation.sudo().search_count([]), before + 1)
        self.assertEqual(audit.actor_id, self.platform_admin)
        self.assertEqual(self.Access.sudo().browse(opened["access_id"]).approved_by.id, False)

    def test_the_requester_identity_is_the_verified_principal(self):
        self._activated_database(self.db_name)
        with self.assertRaises(AccessError):
            # A principal without the platform-admin identity may not open one.
            self.Access.with_user(self.env.ref("base.public_user")).request_access(
                db_name=self.db_name,
                capability="migrate",
                reason="not this principal",
                operator_identity_key="smart_core.svc_tenant_payload_operator_unit",
                subject_checksum="c" * 64,
                authorized_operations=["provision"],
            )
        with self.assertRaises(AccessError):
            self.Access.with_user(self.security_admin).request_access(
                db_name=self.db_name,
                capability="migrate",
                reason="security administration is not the requesting identity",
                operator_identity_key="smart_core.svc_tenant_payload_operator_unit",
                subject_checksum="c" * 64,
                authorized_operations=["provision"],
            )

    def test_a_migrate_request_must_name_its_operation_set(self):
        self._activated_database(self.db_name)
        for operations, message in (
            (None, "DATABASE_GOVERNANCE_MAINTENANCE_OPERATIONS_REQUIRED"),
            ([], "DATABASE_GOVERNANCE_MAINTENANCE_OPERATIONS_REQUIRED"),
            (["import"], "DATABASE_GOVERNANCE_UNKNOWN_MAINTENANCE_OPERATION"),
        ):
            with self.subTest(operations=operations), self.assertRaisesRegex(
                ValidationError, message
            ):
                self._migrate_request(authorized_operations=operations)
        # The capability no longer stands in for the operation set: a request
        # that names only one operation is created as such.
        opened = self._migrate_request(authorized_operations=["provision"])
        self.assertEqual(opened["authorized_operations"], ["provision"])

    def test_a_maintenance_request_must_cite_the_authority_it_rests_on(self):
        self._activated_database(self.db_name)
        for evidence, message in (
            (None, "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_REQUIRED"),
            ("", "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_REQUIRED"),
            ("   ", "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_REQUIRED"),
            ("too short", "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_OUT_OF_RANGE"),
            ("x" * 201, "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_OUT_OF_RANGE"),
            (
                'owner ruling "2026-10-16" authorizes it',
                "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_INVALID_CHARACTERS",
            ),
            (
                "owner ruling 2026-10-16\nsecond line",
                "DATABASE_GOVERNANCE_MAINTENANCE_EVIDENCE_INVALID_CHARACTERS",
            ),
        ):
            with self.subTest(evidence=evidence), self.assertRaisesRegex(
                ValidationError, message
            ):
                self._migrate_request(evidence_reference=evidence)
        # The refusals are refusals: no request row was opened for any of them.
        self.assertFalse(self.Access.sudo().search_count([("capability", "=", "migrate")]))

    def test_the_evidence_reference_is_bound_to_the_row_and_its_audit(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        record = self.Access.sudo().browse(opened["access_id"])
        self.assertEqual(record.evidence_reference, self.EVIDENCE)
        request_audit = self.Operation.sudo().search([("operation", "=", "maintenance_request")])
        self.assertEqual(len(request_audit), 1)
        self.assertEqual(request_audit.result["evidence_reference"], self.EVIDENCE)

        self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        covering = self.Access._approved_access_projection(
            db_name=self.db_name, capability="migrate"
        )
        self.assertEqual(covering["evidence_reference"], self.EVIDENCE)
        approve_audit = self.Operation.sudo().search([("operation", "=", "maintenance_approve")])
        self.assertEqual(len(approve_audit), 1)
        self.assertEqual(approve_audit.result["evidence_reference"], self.EVIDENCE)

        # The reference is one of the facts the approver signed off on, so it is
        # not rewritable afterwards: the state machine is the only writer.
        with self.assertRaises(UserError):
            record.write({"evidence_reference": "a different authority entirely"})
        record.invalidate_recordset()
        self.assertEqual(record.evidence_reference, self.EVIDENCE)

    def test_a_retired_identity_can_never_file_a_request(self):
        self._activated_database(self.db_name)
        retired = self.env["res.users"].create({
            "name": "DBGov retired requester",
            "login": "dbgov_retired_requester",
            "company_id": self.demo_company.id,
            "company_ids": [(6, 0, [self.demo_company.id])],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("smart_core.group_smart_core_admin").id,
            ])],
        })
        retired.write({"active": False})
        with self.assertRaises(ValidationError):
            self.Access._request_access(
                self.db_name,
                "backup",
                "filed by an account that no longer exists",
                requester_id=retired.id,
                evidence_reference=self.EVIDENCE,
            )

    def test_the_target_database_is_bound_and_never_replaced(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        self.assertTrue(self.Access._assert_access_authorized(self.db_name, "migrate"))
        self._activated_database("sc_db_gov_unit_other")
        # The approval names one database; another governed database is not it.
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized("sc_db_gov_unit_other", "migrate")
        with self.assertRaises(ValidationError):
            self._migrate_request(db_name="sc_db_gov_unregistered")

    def test_the_decider_is_verified_on_the_server_side(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        with self.assertRaises(AccessError):
            # self-approval: the requester may never decide its own request
            self.Access.with_user(self.platform_admin).approve_access(opened["access_id"])
        with self.assertRaises(AccessError):
            # no security-admin role: a platform administrator is not an approver
            self.Access.with_user(self.platform_admin).reject_access(
                opened["access_id"], "no authority"
            )
        with self.assertRaises(AccessError):
            self.Access.with_user(self.platform_admin).expire_accesses(self.db_name)
        approved = self.Access.with_user(self.security_admin).approve_access(
            opened["access_id"]
        )
        self.assertEqual(approved["state"], "approved")

    def test_a_rejected_request_never_authorizes(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        with self.assertRaises(ValidationError):
            # a decision without a recorded reason is refused
            self.Access.with_user(self.security_admin).reject_access(opened["access_id"], "  ")
        rejected = self.Access.with_user(self.security_admin).reject_access(
            opened["access_id"], "the payload digest was not reviewed"
        )
        self.assertEqual(rejected["state"], "rejected")
        self.assertEqual(rejected["decision_note"], "the payload digest was not reviewed")
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        # A rejected request is terminal: it cannot be approved or revoked.
        with self.assertRaises(UserError):
            self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        with self.assertRaises(UserError):
            self.Access.with_user(self.security_admin).revoke_access(opened["access_id"])

    def test_role_supplement_approval_preserves_original_decisions_and_cannot_mix_operations(self):
        from odoo.addons.smart_core.security import data_space_provisioning
        self._activated_database(self.db_name)
        self.env["ir.config_parameter"].sudo().set_param("sc.platform.control_db", self.env.cr.dbname)
        self.assertIn("role_supplement", data_space_provisioning.load_declaration()["maintenance_access"]["operations"])
        scope = dict(
            requester_id=self.platform_admin.id, evidence_reference=self.EVIDENCE,
            operator_identity_key="smart_core.dbgov_test_operator", subject_checksum="b" * 64,
        )
        with self.assertRaisesRegex(ValidationError, "MUST_STAND_ALONE"):
            self.Access._request_access(
                self.db_name, "migrate", "invalid mixed approval",
                operations=["grant", "role_supplement"], **scope,
            )
        reviewer = self.Access.with_user(self.security_admin)
        first = self.Access._request_access(
            self.db_name, "migrate", "original review", operations=["role_supplement"], **scope,
        )["access_id"]
        reviewer.approve_access(first)
        reviewer.revoke_access(first, "withdraw the original decision")
        second = self.Access._request_access(
            self.db_name, "migrate", "replacement review", operations=["role_supplement"], **scope,
        )["access_id"]
        reviewer.approve_access(second)
        decisions = self.Access.with_user(SUPERUSER_ID)._role_supplement_approval(
            db_name=self.db_name, subject_checksum=scope["subject_checksum"],
        )
        self.assertEqual([(row["access_id"], row["state"]) for row in decisions], [(second, "approved"), (first, "revoked")])
        self.assertIsNone(self.Access._approved_access_projection(db_name=self.db_name, capability="migrate"))

    def test_a_revoked_approval_stops_authorizing(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        revoked = self.Access.with_user(self.security_admin).revoke_access(
            opened["access_id"], "the maintenance window closed early"
        )
        self.assertEqual(revoked["state"], "revoked")
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        # Repeating a decision is refused, never silently accepted.
        with self.assertRaises(UserError):
            self.Access.with_user(self.security_admin).revoke_access(opened["access_id"])

    def test_an_elapsed_approval_is_retired_by_an_audited_sweep(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        self.Access.with_user(self.security_admin).approve_access(
            opened["access_id"], validity_hours=1
        )
        record = self.Access.sudo().browse(opened["access_id"])
        record._super_write(
            {"valid_until": fields.Datetime.subtract(fields.Datetime.now(), hours=1)}
        )
        expired = self.Access.with_user(self.security_admin).expire_accesses(self.db_name)
        self.assertEqual([row["state"] for row in expired], ["expired"])
        record.invalidate_recordset()
        self.assertEqual(record.state, "expired")
        audit = self.Operation.sudo().search([("operation", "=", "maintenance_expire")])
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit.actor_id, self.security_admin)
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        # A second sweep is a no-op: an expired access is not expired twice.
        self.assertEqual(
            self.Access.with_user(self.security_admin).expire_accesses(self.db_name), []
        )

    def test_access_outside_the_validity_window_expires_without_a_sweep(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        record = self.Access.sudo().browse(opened["access_id"])
        record._super_write(
            {"valid_from": fields.Datetime.subtract(fields.Datetime.now(), hours=4)}
        )
        record._super_write(
            {"valid_until": fields.Datetime.subtract(fields.Datetime.now(), hours=1)}
        )
        with self.assertRaises(AccessError):
            self.Access._assert_access_authorized(self.db_name, "migrate")
        self.assertIsNone(self.Access._approved_access_projection(db_name=self.db_name, capability="migrate"))

    def test_the_authorization_ledger_is_append_only(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        record = self.Access.sudo().browse(opened["access_id"])
        with self.assertRaises(UserError):
            record.write({"capability": "backup"})
        with self.assertRaises(UserError):
            record.unlink()
        operation = self.Operation.sudo().search([], limit=1)
        with self.assertRaises(UserError):
            operation.write({"operation": "forged"})
        with self.assertRaises(UserError):
            operation.unlink()

    def test_the_projection_carries_the_operation_set_and_the_decision(self):
        self._activated_database(self.db_name)
        opened = self._migrate_request()
        self.Access.with_user(self.security_admin).approve_access(opened["access_id"])
        covering = self.Access._approved_access_projection(
            db_name=self.db_name, capability="migrate"
        )
        self.assertEqual(covering["authorized_operations"], ["provision", "grant"])
        self.assertEqual(covering["access_id"], opened["access_id"])
        rows = self.Access.with_user(self.platform_admin).access_projection(
            db_name=self.db_name, state="approved"
        )
        self.assertEqual([row["access_id"] for row in rows], [opened["access_id"]])
        self.assertEqual(rows[0]["reason"], "signed payload import for one customer duty")
        self.assertEqual(rows[0]["operator_identity_key"], "smart_core.svc_tenant_payload_operator_unit")
        self.assertEqual(rows[0]["subject_checksum"], "c" * 64)
        self.assertEqual(rows[0]["approved_by"], self.security_admin.login)
        self.assertEqual(rows[0]["requested_by"], self.platform_admin.login)
        self.assertFalse(rows[0]["grants_business_data_scope"])
        self.assertEqual(rows[0]["tenant_key"], "")
        # A state that was never reached is simply empty, not an error.
        self.assertEqual(
            self.Access.with_user(self.platform_admin).access_projection(state="expired"), []
        )

    def test_the_ledger_is_not_readable_by_an_unrelated_principal(self):
        self._activated_database(self.db_name)
        self._migrate_request()
        outsider = self.env["res.users"].create({
            "name": "DBGov outsider",
            "login": "dbgov_outsider",
            "company_id": self.demo_company.id,
            "company_ids": [(6, 0, [self.demo_company.id])],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        with self.assertRaises(AccessError):
            self.Access.with_user(outsider).access_projection()
