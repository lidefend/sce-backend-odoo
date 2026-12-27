from datetime import datetime, timedelta
import hashlib
import json
import os
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import tagged

from odoo.addons.smart_core.security import data_space_provisioning

from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "first_authorization")
class TestFirstAuthorization(BusinessTransactionCase):
    @classmethod
    def register_business_company(cls, company, *, tenant_key="synthetic_first_authorization"):
        return super().register_business_company(company, tenant_key=tenant_key)

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.internal = cls.env.ref("base.group_user")
        cls.importer = cls.env.ref(
            "smart_core.group_smart_core_tenant_payload_importer"
        )
        cls.registration = cls.env["sc.tenant.company.registration"].sudo().search([
            ("company_id", "=", cls.company.id),
        ], limit=1)
        cls.tenant_key = cls.registration.tenant_key
        cls.executor = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Managed signed import executor",
            "login": "first_auth_signed_import",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "groups_id": [Command.set([cls.internal.id, cls.importer.id])],
        })
        cls.executor_key = "smart_core.svc_first_auth_signed_import"
        cls.env["ir.model.data"].sudo().create({
            "module": "smart_core",
            "name": "svc_first_auth_signed_import",
            "model": "res.users",
            "res_id": cls.executor.id,
            "noupdate": True,
        })
        cls.beneficiary = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Named first enterprise administrator",
            "login": "first_auth_named_admin",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "groups_id": [Command.set([cls.internal.id])],
        })
        cls.other = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Another enterprise user",
            "login": "first_auth_other_user",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "groups_id": [Command.set([cls.internal.id])],
        })
        cls.admin = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create({
            "name": "Existing enterprise configuration administrator",
            "login": "first_auth_existing_config_admin",
            "company_id": cls.company.id,
            "company_ids": [Command.set([cls.company.id])],
            "groups_id": [Command.set([
                cls.internal.id,
                cls.env.ref(
                    "smart_construction_core.group_sc_cap_business_config_admin"
                ).id,
            ])],
        })
        data_space_provisioning.declare_environment_role(
            cls.env,
            "customer_production",
        )
        params = cls.env["ir.config_parameter"].sudo()
        cls.database_uuid = "00000000-0000-4000-8000-000000000101"
        cls.instance_generation = "first-auth-generation-1"
        params.set_param("sc.tenant.bound_tenant_key", cls.tenant_key)
        params.set_param("database.uuid", cls.database_uuid)
        params.set_param(
            data_space_provisioning.OPENING_INSTANCE_PARAM,
            cls.instance_generation,
        )
        cls.role = cls.env["sc.business.role"].sudo().import_product_default_roles(
            company_ids=[cls.company.id],
        )
        cls.role = cls.env["sc.business.role"].sudo().search([
            ("company_id", "=", cls.company.id),
            ("code", "=", "business_config_admin"),
            ("source_kind", "=", "product_default"),
        ])
        if len(cls.role) != 1:
            raise AssertionError("business_config_admin product role was not materialized")

    def _declaration(self, *, role_code="business_config_admin", valid_until=None):
        issued = datetime.utcnow().replace(microsecond=0) - timedelta(minutes=1)
        if valid_until is None:
            valid_until = issued + timedelta(hours=2)
        return {
            "role_code": role_code,
            "role_source_digest": self.role.current_version_id.source_digest,
            "instance_generation": self.instance_generation,
            "database_uuid": self.database_uuid,
            "executor_identity_key": self.executor_key,
            "issued_at_utc": issued.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "valid_until_utc": valid_until.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    def _executor_env(self):
        return self.env(
            user=self.executor.id,
            su=False,
            context={
                **self.env.context,
                "allowed_company_ids": [self.company.id],
                "sc_tenant_payload_import": True,
                "sc_tenant_payload_maintenance_capability": "a" * 64,
            },
        )

    def _create(
        self,
        *,
        task_id=41,
        beneficiary=None,
        role_code="business_config_admin",
        declaration=None,
    ):
        beneficiary = beneficiary or self.beneficiary
        declaration = declaration or self._declaration(role_code=role_code)
        digest = hashlib.sha256(
            json.dumps(
                declaration,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        with patch.dict(
            os.environ,
            {"SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY": "a" * 64},
        ):
            return self._executor_env()[
                "sc.business.role.change"
            ]._create_first_authorization(
                declaration=declaration,
                declaration_sha256=digest,
                opening_task_id=task_id,
                instance_generation=self.instance_generation,
                database_uuid=self.database_uuid,
                company_id=self.company.id,
                beneficiary_id=beneficiary.id,
                executor_identity_key=self.executor_key,
            )

    def _approval_policy(self, suffix=""):
        reviewer = self.other
        reviewer.write({
            "groups_id": [
                Command.link(
                    self.env.ref(
                        "smart_construction_core.group_sc_cap_finance_manager"
                    ).id
                )
            ]
        })
        policy = self.env["sc.approval.policy"].search([
            ("target_model", "=", "sc.business.role.change"),
            ("company_id", "=", self.company.id),
        ], limit=1)
        if not policy:
            policy = self.env["sc.approval.policy"].create({
                "name": "First authorization approval",
                "code": "first_auth_approval_%s_%s" % (self.company.id, suffix),
                "target_model": "sc.business.role.change",
                "company_id": self.company.id,
                "approval_required": True,
                "mode": "single",
                "step_ids": [Command.create({
                    "name": "Independent enterprise reviewer",
                    "sequence": 1,
                    "approval_scope_key": "finance_manager",
                })],
            })
        return policy, reviewer

    def test_verified_opening_uses_the_existing_role_chain_and_makes_the_role_effective(self):
        change = self._create()
        self.assertEqual(change.state, "done", change.result_text)
        assignment = change.assignment_ids
        self.assertTrue(assignment)
        self.assertEqual(assignment.state, "active")
        self.assertEqual(assignment.user_id, self.beneficiary)
        self.assertEqual(assignment.version_id, change.target_version_id)
        self.assertTrue(
            self.beneficiary.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
        )
        self.assertEqual(change.role_id, self.role)

    def test_declared_role_is_the_only_first_authorization_target(self):
        with self.assertRaisesRegex(AccessError, "ROLE_CODE_REQUIRED"):
            self._create(role_code="pm")
        self.assertFalse(
            self.env["sc.business.role.change"].search([
                ("authority_source", "=", "verified_opening"),
                ("first_authorization_task_id", "=", 41),
            ])
        )

    def test_created_task_cannot_retarget_another_user(self):
        self._approval_policy()
        declaration = self._declaration()
        change = self._create(task_id=42, declaration=declaration)
        self.assertEqual(change.state, "preview")
        with self.assertRaisesRegex(AccessError, "FIRST_AUTHORIZATION_BINDING_CONFLICT"):
            self._create(task_id=42, beneficiary=self.other, declaration=declaration)
        replacement = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Unrelated target",
            "login": "first_auth_unrelated_target",
            "company_id": self.company.id,
            "company_ids": [Command.set([self.company.id])],
            "groups_id": [Command.set([self.internal.id])],
        })
        unrelated = self.env["sc.user.role.assignment"].with_user(self.admin).create({
            "role_id": self.role.id,
            "version_id": change.target_version_id.id,
            "user_id": replacement.id,
        })
        with self.assertRaises(AccessError):
            change.with_user(self.executor).write({
                "assignment_ids": [Command.set(unrelated.ids)]
            })
        self.assertEqual(change.assignment_ids.user_id, self.beneficiary)

    def test_verified_opening_cannot_edit_or_publish_the_enterprise_role(self):
        self._approval_policy()
        change = self._create(task_id=43)
        self.assertEqual(change.state, "preview")
        with self.assertRaises(AccessError):
            self.role.with_user(self.executor).write({"name": "Widened"})
        with self.assertRaises(AccessError):
            self.role.with_user(self.executor).action_publish_draft()

    def test_approval_callback_reloads_and_revalidates_the_persisted_task(self):
        policy, reviewer = self._approval_policy()
        change = self._create(task_id=44)
        self.assertEqual(change.state, "preview")
        self.assertTrue(change.review_ids)
        self.env.cr.execute(
            "UPDATE sc_business_role_change "
            "SET first_authorization_instance_generation = %s WHERE id = %s",
            ("another-instance-generation", change.id),
        )
        change.invalidate_recordset()
        change.with_user(reviewer).validate_tier()
        change.invalidate_recordset()
        self.assertEqual(change.state, "failed")
        self.assertEqual(change.assignment_ids.state, "draft")
        self.assertFalse(
            self.beneficiary.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
        )

    def test_rejected_and_cancelled_tasks_cannot_grant_later(self):
        for task_id, operation in ((45, "reject"), (46, "cancel")):
            with self.subTest(operation=operation):
                policy, reviewer = self._approval_policy(str(task_id))
                policy.sequence = task_id
                beneficiary = self.beneficiary if operation == "reject" else self.other
                declaration = self._declaration()
                change = self._create(
                    task_id=task_id,
                    beneficiary=beneficiary,
                    declaration=declaration,
                )
                if operation == "reject":
                    change.with_user(reviewer).reject_tier()
                    self.assertEqual(change.validation_status, "rejected")
                else:
                    change.with_user(self.executor).action_cancel()
                    self.assertEqual(change.state, "cancelled")
                replay = self._create(
                    task_id=task_id,
                    beneficiary=beneficiary,
                    declaration=declaration,
                )
                self.assertEqual(replay, change)
                self.assertNotEqual(change.assignment_ids.state, "active")

    def test_same_task_replay_is_idempotent(self):
        declaration = self._declaration()
        first = self._create(task_id=47, declaration=declaration)
        second = self._create(task_id=47, declaration=declaration)
        self.assertEqual(second, first)
        self.assertEqual(
            self.env["sc.business.role.change"].sudo().search_count([
                ("first_authorization_task_id", "=", 47),
                ("authority_source", "=", "verified_opening"),
            ]),
            1,
        )
        self.assertEqual(
            self.env["sc.user.role.assignment"].sudo().search_count([
                ("role_id", "=", self.role.id),
                ("user_id", "=", self.beneficiary.id),
            ]),
            1,
        )

    def test_revocation_is_terminal_for_opening_replay(self):
        declaration = self._declaration()
        change = self._create(task_id=48, declaration=declaration)
        assignment = change.assignment_ids
        assignment.with_user(self.admin).action_revoke()
        assignment.invalidate_recordset()
        self.assertEqual(assignment.state, "revoked")
        replay = self._create(task_id=48, declaration=declaration)
        self.assertEqual(replay, change)
        self.assertEqual(assignment.state, "revoked")
        self.assertFalse(
            self.beneficiary.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
        )
        ordinary = assignment.with_user(self.admin).action_activate()
        new_change = self.env["sc.business.role.change"].browse(ordinary["res_id"])
        self.assertEqual(new_change.authority_source, "enterprise_admin")
        self.assertEqual(assignment.state, "active")


    def test_expired_qualification_cannot_complete_through_approval(self):
        policy, reviewer = self._approval_policy()
        change = self._create(
            task_id=49,
            declaration=self._declaration(
                valid_until=datetime.utcnow() + timedelta(hours=1)
            ),
        )
        self.assertEqual(change.state, "preview")
        self.env.cr.execute(
            "UPDATE sc_business_role_change "
            "SET first_authorization_valid_until = %s WHERE id = %s",
            (
                datetime.utcnow() - timedelta(seconds=1),
                change.id,
            ),
        )
        change.invalidate_recordset()
        change.with_user(reviewer).validate_tier()
        change.invalidate_recordset()
        self.assertEqual(change.state, "failed")
        self.assertEqual(change.assignment_ids.state, "draft")

    def _supplement_fixture(self):
        role = self.env["sc.business.role"].search([
            ("company_id", "=", self.company.id), ("code", "=", "executive"),
        ]).ensure_one()
        assignment = self.env["sc.user.role.assignment"].with_user(self.admin).create({
            "role_id": role.id, "user_id": self.beneficiary.id,
        }).sudo()
        generation = "00000000-0000-4000-8000-000000000102"
        self.env["ir.config_parameter"].sudo().set_param(data_space_provisioning.OPENING_INSTANCE_PARAM, generation)
        self.env.cr.execute("SELECT oid FROM pg_database WHERE datname = current_database()")
        database_oid = str(self.env.cr.fetchone()[0])
        declaration = dict(
            self._declaration(role_code=role.code),
            schema_version="tenant_role_supplement.v1",
            authorization_id="00000000-0000-4000-8000-000000000103",
            tenant_key=self.tenant_key,
            namespace_id="ns_000000000001",
            instance_generation=generation,
            database_oid=database_oid,
            company_id=self.company.id,
            registration_id=self.registration.id,
            assignment_id=assignment.id,
            beneficiary_id=self.beneficiary.id,
            role_version_id=assignment.version_id.id,
            role_source_digest=assignment.version_id.source_digest,
            evidence_ref="isolated/role-supplement/review",
        )
        return assignment, declaration

    def _submit_supplement(self, declaration, *, approvals=(20,), key_digest="b" * 64):
        with patch.dict(os.environ, {"SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY": "a" * 64}):
            return self._executor_env()["sc.business.role.change"]._create_role_supplement(
                declaration, key_digest=key_digest, active_approval_ids=approvals,
            )

    def _finalize_supplement(self, declaration, consumption):
        with patch.dict(os.environ, {"SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY": "a" * 64}):
            return self._executor_env()["sc.business.role.change"]._finalize_role_supplement(
                declaration, key_digest="b" * 64, consumption=consumption,
            )

    def test_supplement_uses_existing_draft_and_cannot_replay_after_revocation(self):
        assignment, declaration = self._supplement_fixture()
        change, writes = self._submit_supplement(declaration)
        self.assertTrue(writes)
        self.assertEqual(assignment.state, "draft")
        readiness = change._supplement_readiness()
        self.assertEqual(readiness["review_state"], "not_required")
        receipt = {"status": "consumed", "operation_id": 1, "readiness": readiness}
        self.assertEqual(self._finalize_supplement(declaration, receipt), (change, True))
        self.assertEqual(self._finalize_supplement(declaration, receipt), (change, False))
        self.assertEqual(change.state, "done", change.result_text)
        self.assertEqual(change.assignment_ids, assignment)
        self.assertEqual(change.authority_source, "verified_supplement")
        self.assertEqual(assignment.state, "active")
        self.assertEqual(self._submit_supplement(declaration), (change, False))
        assignment.with_user(self.admin).action_revoke()
        self.assertEqual(assignment.state, "revoked")
        self.assertEqual(self._submit_supplement(declaration), (change, False))
        self.assertEqual(assignment.state, "revoked")
        assignment.with_user(self.admin).action_activate()
        self.assertEqual(assignment.state, "active")
        authority = self._submit_supplement(declaration)[0]._supplement_effectiveness()
        self.assertFalse(authority["supplement_effective"])
        self.assertEqual(authority["current_authority_source"], "enterprise_admin")
        self.assertNotEqual(authority["current_authority_event_id"], authority["historical_activation_event_id"])
        self.assertEqual(self.env["sc.business.role.event"].sudo().search_count([
            ("assignment_id", "=", assignment.id), ("action", "=", "activate"),
        ]), 2)

    def test_supplement_checks_persisted_facts_after_native_approval(self):
        _policy, reviewer = self._approval_policy()
        assignment, declaration = self._supplement_fixture()
        change, writes = self._submit_supplement(declaration)
        self.assertTrue(writes)
        self.assertEqual(change.state, "preview")
        self.assertEqual(assignment.state, "draft")
        self.assertEqual(self._submit_supplement(declaration), (change, False))
        action = assignment.with_user(self.admin).action_activate()
        self.assertEqual(action["res_id"], change.id)
        with self.assertRaises(AccessError):
            change.with_user(self.executor).write({"assignment_ids": [Command.clear()]})
        self.assertIsNone(change._supplement_readiness())
        change.with_user(reviewer).validate_tier()
        self.assertEqual(change.validation_status, "validated")
        self.assertEqual(assignment.state, "draft")
        self.assertEqual(self._submit_supplement(declaration, approvals=()), (change, False))
        self.assertEqual(self._submit_supplement(declaration, approvals=(21,)), (change, False))
        self.assertEqual(change.supplement_platform_approval["approval_id"], 20)
        self.assertEqual(assignment.state, "draft")
        self.assertEqual(self._submit_supplement(declaration, approvals=(21, 20)), (change, False))
        readiness = change._supplement_readiness()
        self.assertEqual(readiness["review_state"], "validated")
        receipt = {"status": "consumed", "operation_id": 1, "readiness": readiness}
        with self.assertRaisesRegex(AccessError, "PLATFORM_CONSUMPTION_REQUIRED"):
            self._finalize_supplement(declaration, {**receipt, "readiness": {**readiness, "review_sha256": "0" * 64}})
        self.assertEqual(assignment.state, "draft")
        self.assertEqual(self._finalize_supplement(declaration, receipt), (change, True))
        self.assertEqual(change.state, "done", change.result_text)
        self.assertEqual(assignment.state, "active")
        self.assertEqual(self._submit_supplement(declaration, approvals=(21,)), (change, False))
        self.assertEqual(change.supplement_platform_approval["approval_id"], 20)
        with self.assertRaisesRegex(AccessError, "PLATFORM_APPROVAL_BINDING_MISMATCH"):
            self._submit_supplement(declaration, key_digest="c" * 64)

    def test_supplement_rejects_wrong_target_and_callback_after_generation_drift(self):
        _policy, reviewer = self._approval_policy()
        assignment, declaration = self._supplement_fixture()
        with self.assertRaisesRegex(AccessError, "ROLE_SUPPLEMENT_TARGET_MISMATCH"):
            self._submit_supplement(dict(declaration, beneficiary_id=self.other.id))
        change, _writes = self._submit_supplement(declaration)
        self.env["ir.config_parameter"].sudo().set_param(data_space_provisioning.OPENING_INSTANCE_PARAM, "other")
        change.with_user(reviewer).validate_tier()
        self.assertEqual(change.state, "failed")
        self.assertEqual(assignment.state, "draft")
        with self.assertRaisesRegex(AccessError, "ROLE_SUPPLEMENT_INSTANCE_MISMATCH"):
            self._submit_supplement(declaration)


    def test_supplement_cannot_replace_an_ordinary_pending_grant(self):
        self._approval_policy()
        assignment, declaration = self._supplement_fixture()
        action = assignment.with_user(self.admin).action_activate()
        change = self.env["sc.business.role.change"].browse(action["res_id"])
        self.assertIn(change.validation_status, ("pending", "waiting"))
        with self.assertRaisesRegex(UserError, "ROLE_SUPPLEMENT_DRAFT_UNAVAILABLE"):
            self._submit_supplement(declaration)
        self.assertEqual(assignment._submitted_grant_changes().ids, [change.id])
