# -*- coding: utf-8 -*-
"""Immutable namespace identity (ADR-007 batch C).

A namespace is a governed fact: an immutable ``namespace_id`` binds one
database and one duty, and every path alias is only a renameable pointer to it.
The registry never infers a namespace from whichever database a request reached.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from uuid import UUID, uuid4

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..security.namespace_errors import (
    NamespaceAmbiguous,
    NamespaceConflict,
    NamespaceSuspended,
    UnknownNamespace,
)
from ..security.platform_admin import (
    is_declared_platform_control_database,
    user_is_platform_control_admin,
    user_is_security_admin,
)
from ..security.database_governance import (
    PLATFORM_DATABASE_PROVISION_JOB_TYPE,
)

NAMESPACE_ID_PATTERN = re.compile(r"^ns_[0-9a-f]{12}$")
DUTY_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
ALIAS_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")

AUDIENCE_PLATFORM = "platform-admin"
AUDIENCE_TENANT = "tenant"
BUSINESS_OPENING_JOB_TYPE = "customer_business_opening"
BUSINESS_OPENING_LEASE_MINUTES = 15
BUSINESS_OPENING_PROOF_FIELDS = frozenset({"business_opened_at", "business_opening_proof"})
OPENING_AUTHORIZATION_IDS = (
    "company_id", "registration_id", "admin_id",
    "first_authorization_change_id", "first_authorization_assignment_id",
    "first_authorization_role_id", "first_authorization_role_version_id",
    "first_authorization_task_id",
)
OPENING_RECEIPT_FIELDS = {
    *OPENING_AUTHORIZATION_IDS, "instance_generation", "database_uuid",
    "enterprise_initialization_allowed", "first_authorization_state",
    "first_authorization_instance_generation",
}
RESTORE_RECEIPT_FIELDS = {"restore_evidence_ref", "effective_role_version_id"}
LEGACY_RECONCILIATION_IDS = ("company_id", "registration_id", "admin_id")
LEGACY_RECONCILIATION_FIELDS = {
    *LEGACY_RECONCILIATION_IDS, "database_uuid", "database_oid", "namespace_id", "historical_receipt_sha256",
    "declaration_sha256",
}


LIFECYCLE_STATES = (
    ("declared", "已声明"),
    ("provisioned", "已分配"),
    ("active", "运行中"),
    ("suspended", "已暂停"),
    ("retired", "已退役"),
)


class ScPlatformNamespace(models.Model):
    _name = "sc.platform.namespace"
    _description = "Platform Namespace Identity"
    _order = "namespace_id"

    namespace_id = fields.Char(
        string="命名空间",
        required=True,
        index=True,
        readonly=True,
        copy=False,
    )
    display_name = fields.Char(string="租户名称", required=True)
    lifecycle_state = fields.Selection(
        list(LIFECYCLE_STATES),
        string="生命周期",
        default="declared",
        required=True,
        index=True,
    )
    # The physical database is an internal binding fact.  It is deliberately
    # kept out of every list/form projection: the platform administrator works
    # with the logical namespace identity, not the storage name behind it.
    database_name = fields.Char(
        string="物理库（内部）",
        required=True,
        index=True,
    )
    duty_key = fields.Char(string="职责标识", required=True, index=True)
    tenant_key = fields.Char(
        string="租户标识",
        readonly=True,
        index=True,
        help="Stable enterprise tenant identity; empty only for the platform-control namespace.",
    )
    audience = fields.Selection(
        [(AUDIENCE_PLATFORM, "平台管理"), (AUDIENCE_TENANT, "租户")],
        string="职责域",
        default=AUDIENCE_TENANT,
        required=True,
    )
    primary_alias = fields.Char(
        string="入口别名",
        compute="_compute_primary_alias",
    )
    alias_ids = fields.One2many(
        "sc.platform.namespace.alias",
        "namespace_id",
        string="路径别名",
        readonly=True,
    )
    tenant_data_purpose = fields.Selection(
        [("customer", "客户业务"), ("demo", "演示数据"), ("test", "测试数据")],
        string="租户用途",
        compute="_compute_database_facts",
        readonly=True,
    )
    database_lifecycle_state = fields.Selection(
        list(LIFECYCLE_STATES),
        string="数据库状态",
        compute="_compute_database_facts",
        readonly=True,
    )
    database_last_operation = fields.Char(
        string="最近数据库操作",
        compute="_compute_database_facts",
        readonly=True,
    )
    database_last_operation_at = fields.Datetime(
        string="最近数据库操作时间",
        compute="_compute_database_facts",
        readonly=True,
    )
    provisioning_job_id = fields.Many2one(
        "sc.ops.job",
        string="建库任务",
        compute="_compute_database_facts",
        readonly=True,
    )
    provisioning_status = fields.Selection(
        [
            ("queued", "排队中"),
            ("running", "执行中"),
            ("done", "已完成"),
            ("failed", "失败"),
            ("canceled", "已取消"),
        ],
        string="建库状态",
        compute="_compute_database_facts",
        readonly=True,
    )
    provisioning_progress = fields.Integer(
        string="建库进度",
        compute="_compute_database_facts",
        readonly=True,
    )
    provisioning_stage = fields.Char(
        string="建库阶段",
        compute="_compute_database_facts",
        readonly=True,
    )
    provisioning_message = fields.Char(
        string="进度说明",
        compute="_compute_database_facts",
        readonly=True,
    )
    business_opening_state = fields.Selection(
        [
            ("pending", "待完成开通"),
            ("unverified", "待核验数据库实例"),
            ("queued", "等待受管开通"),
            ("running", "正在开通"),
            ("failed", "开通失败"),
            ("ready", "业务已开通"),
        ],
        string="业务开通状态",
        compute="_compute_database_facts",
    )
    business_opening_job_id = fields.Many2one(
        "sc.ops.job", string="业务开通任务", compute="_compute_database_facts",
    )
    business_opened_at = fields.Datetime(string="业务开通验证时间", readonly=True)
    business_opening_proof = fields.Json(readonly=True, groups="base.group_no_one")
    can_request_business_opening = fields.Boolean(compute="_compute_database_facts")

    can_provision_database = fields.Boolean(compute="_compute_database_facts")
    can_activate = fields.Boolean(compute="_compute_database_facts")
    can_suspend = fields.Boolean(compute="_compute_database_facts")
    can_resume = fields.Boolean(compute="_compute_database_facts")
    can_retire = fields.Boolean(compute="_compute_database_facts")

    @api.depends(
        "alias_ids.alias",
        "alias_ids.alias_kind",
        "alias_ids.is_primary",
        "alias_ids.retired_at",
    )
    def _compute_primary_alias(self):
        for record in self:
            aliases = record.alias_ids.filtered(
                lambda row: row.alias_kind == "path" and not row.retired_at
            )
            primary = aliases.filtered("is_primary")[:1] or aliases[:1]
            record.primary_alias = primary.alias or ""

    @api.depends("database_name", "lifecycle_state", "business_opened_at")
    def _compute_database_facts(self):
        Registration = self.env["sc.platform.database.registration"].sudo()
        Job = self.env["sc.ops.job"].sudo()
        for record in self:
            registration = Registration.search(
                [("db_name", "=", record.database_name)],
                limit=1,
            )
            job = Job.search([
                ("namespace_id", "=", record.id),
                ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
            ], order="id desc", limit=1)
            purpose = registration.data_purpose if record.audience == AUDIENCE_TENANT and registration else False
            record.tenant_data_purpose = purpose
            state = registration.lifecycle_state if registration else ""
            record.database_lifecycle_state = state or False
            record.database_last_operation = registration.last_operation if registration else ""
            record.database_last_operation_at = (
                registration.last_operation_at if registration else False
            )
            record.provisioning_job_id = job
            record.provisioning_status = job.status if job else False
            record.provisioning_progress = job.progress if job else 0
            record.provisioning_stage = job.current_stage if job else ""
            record.provisioning_message = job.status_message if job else ""
            customer = purpose == "customer"
            opening_job = record._business_opening_job() if customer else Job.browse()
            record.business_opening_job_id = opening_job
            opening_state = False
            if customer:
                opening_state = "pending"
                if record._has_current_opening_proof(registration):
                    opening_state = "ready"
                elif not (registration.instance_binding or {}).get("database_uuid"):
                    opening_state = "unverified"
                elif opening_job.status in ("queued", "running"):
                    opening_state = opening_job.status
                elif opening_job.status == "failed":
                    opening_state = "failed"
            record.business_opening_state = opening_state
            record.can_request_business_opening = (
                customer and state in ("provisioned", "active", "suspended")
                and opening_state in ("pending", "failed")
            )
            ready = not customer or opening_state == "ready"
            record.can_provision_database = (
                state == "declared" and record.lifecycle_state == "declared" and not job
            )
            record.can_activate = state == "provisioned" and ready
            record.can_suspend = state == "active"
            record.can_resume = state == "suspended" and ready
            record.can_retire = state in {"provisioned", "active", "suspended"}

    _sql_constraints = [
        (
            "platform_namespace_id_uniq",
            "unique(namespace_id)",
            "A namespace identity is registered exactly once.",
        ),
        (
            "platform_namespace_database_uniq",
            "unique(database_name)",
            "A governed database carries exactly one namespace.",
        ),
    ]

    def init(self):
        # Historical placeholder bindings are repaired through managed
        # enrollment. They cannot be created again or claim a real duty.
        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS sc_platform_namespace_bound_duty_uniq
            ON sc_platform_namespace (duty_key) WHERE duty_key <> 'tenant'
        """)

    @api.model
    def _validate_duty_assignment(self, duty_key):
        if duty_key == "tenant" or not DUTY_KEY_PATTERN.fullmatch(str(duty_key or "")):
            raise ValidationError(_("请选择租户专属的部署职责标识。"))

    @api.constrains("namespace_id")
    def _check_namespace_id(self):
        for record in self:
            value = str(record.namespace_id or "")
            if not NAMESPACE_ID_PATTERN.match(value):
                raise ValidationError("namespace_id must look like ns_<12 lowercase hex>")

    @api.constrains("database_name", "duty_key")
    def _check_database_declaration(self):
        for record in self:
            database = str(record.database_name or "").strip()
            duty_key = str(record.duty_key or "").strip()
            if not database or not duty_key:
                raise ValidationError("namespace requires a database and a duty")
            registration = self.env["sc.platform.database.registration"].sudo().search(
                [("db_name", "=", database)], limit=1
            )
            if registration and registration.lifecycle_state == "retired":
                raise ValidationError("namespace cannot bind a retired database registration")

    def copy_data(self, default=None):
        values = super().copy_data(default)
        for row in values:
            for name in BUSINESS_OPENING_PROOF_FIELDS:
                row.pop(name, None)
        return values

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._validate_duty_assignment(vals.get("duty_key", self.env.context.get("default_duty_key")))
        if any(BUSINESS_OPENING_PROOF_FIELDS.intersection(vals) for vals in vals_list):
            raise AccessError("PLATFORM_BUSINESS_OPENING_PROOF_MANAGED")
        if any(f"default_{name}" in self.env.context for name in BUSINESS_OPENING_PROOF_FIELDS):
            raise AccessError("PLATFORM_BUSINESS_OPENING_PROOF_MANAGED")
        return super().create(vals_list)

    def write(self, vals):
        if "duty_key" in vals:
            self._validate_duty_assignment(vals["duty_key"])
        if BUSINESS_OPENING_PROOF_FIELDS.intersection(vals):
            raise AccessError("PLATFORM_BUSINESS_OPENING_PROOF_MANAGED")
        if (
            not self.env.su
            and not user_is_security_admin(self.env.user)
            and not self.env.context.get("sc_platform_namespace_managed")
        ):
            raise AccessError("PLATFORM_NAMESPACE_MANAGED_WRITE_REQUIRED")
        if "namespace_id" in vals:
            for record in self:
                if str(vals.get("namespace_id") or "") != str(record.namespace_id or ""):
                    raise ValidationError("namespace_id is immutable once created")
        binding_fields = {"database_name", "tenant_key", "audience", "duty_key"}.intersection(vals)
        if binding_fields and any(
            row.business_opened_at and any(row[name] != vals[name] for name in binding_fields)
            for row in self
        ):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_BINDING_IMMUTABLE")
        return super().write(vals)

    def _assert_platform_manager(self):
        if not user_is_platform_control_admin(self.env.user):
            raise AccessError("PLATFORM_TENANT_MANAGER_REQUIRED")

    def _registration(self):
        self.ensure_one()
        registration = self.env["sc.platform.database.registration"].sudo().search(
            [("db_name", "=", self.database_name)],
            limit=1,
        )
        if not registration:
            raise UserError("DBGOV1_DATABASE_NOT_REGISTERED:%s" % (self.database_name,))
        return registration

    @api.model
    def _is_formal_opening_receipt(self, proof):
        if not isinstance(proof, dict) or not OPENING_RECEIPT_FIELDS <= proof.keys():
            return False
        if not all(type(proof[key]) is int and proof[key] > 0 for key in OPENING_AUTHORIZATION_IDS):
            return False
        if not proof["first_authorization_instance_generation"]:
            return False
        if proof["first_authorization_state"] == "completed":
            return proof["enterprise_initialization_allowed"] is True
        return (
            proof["first_authorization_state"] == "revoked"
            and proof["enterprise_initialization_allowed"] is False
            and bool(proof.get("restore_evidence_ref"))
        )

    def _has_current_opening_receipt(self, registration):
        self.ensure_one()
        binding = registration.sudo().instance_binding or {}
        proof = self.sudo().business_opening_proof or {}
        return bool(
            self.business_opened_at and binding.get("database_uuid")
            and proof.get("instance_generation") == binding.get("generation")
            and proof.get("database_uuid") == binding["database_uuid"]
            and self._is_formal_opening_receipt(proof)
        )

    def _has_current_opening_proof(self, registration):
        return (
            self._has_current_opening_receipt(registration)
            and self.sudo().business_opening_proof["enterprise_initialization_allowed"] is True
        )

    @api.model
    def _read_opening_restore(self, *, database, tenant_key, duty_key, evidence_ref):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        registration = namespace._registration()
        binding = registration.sudo().instance_binding or {}
        if binding.get("operation") != "restore" or binding.get("evidence_ref") != evidence_ref:
            raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_MISMATCH")
        witnesses = registration.sudo().operation_ids.filtered(
            lambda audit: audit.operation == "instance_begin"
            and (audit.result or {}).get("instance_evidence", {}).get("current", {}).get("generation")
            == binding["generation"]
        )
        if len(witnesses) != 1:
            raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_EVIDENCE_REQUIRED")
        evidence = witnesses.result["instance_evidence"]
        previous = evidence.get("previous_opening")
        if (
            not namespace._is_formal_opening_receipt(previous)
            or previous["instance_generation"] != binding["previous_generation"]
            or previous["database_uuid"] != (evidence.get("previous") or {}).get("database_uuid")
        ):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_PREDECESSOR_REQUIRED")
        return {"binding": binding, "previous_opening": previous}

    def _legacy_opening_receipt_digest(self):
        self.ensure_one()
        proof = self.sudo().business_opening_proof or {}
        if (
            not self.business_opened_at or self._is_formal_opening_receipt(proof)
            or any(type(proof.get(key)) is not int or proof[key] <= 0 for key in LEGACY_RECONCILIATION_IDS)
        ):
            raise ValidationError("PLATFORM_LEGACY_OPENING_RECEIPT_REQUIRED")
        canonical = json.dumps(proof, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @api.model
    def _read_legacy_reconciliation(self, *, database, tenant_key, duty_key):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        namespace._assert_business_opening_registration()
        return {
            "namespace_id": namespace.namespace_id,
            "historical_receipt_sha256": namespace._legacy_opening_receipt_digest(),
            "binding": namespace._registration().sudo().instance_binding or {},
        }

    def _assert_unused_database_instance_reference(self, registration, evidence_ref):
        if registration.sudo().operation_ids.filtered(
            lambda row: row.operation == "instance_begin"
            and (row.result or {}).get("instance_evidence", {}).get("current", {}).get("evidence_ref") == evidence_ref
        ):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_OPERATION_COMPLETED")

    @api.model
    def _begin_database_instance(self, *, database, tenant_key, duty_key=None,
                                 operation, evidence_ref, previous_generation, reset_source=None, reconciliation=None):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        registration = namespace._registration()
        if registration.data_purpose != "customer" or registration.tenant_key != tenant_key:
            raise ValidationError("PLATFORM_BUSINESS_OPENING_TARGET_MISMATCH")
        if registration.lifecycle_state == "retired":
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_RETIRED")
        if operation not in ("provision", "reset", "restore", "reconcile") or not isinstance(
            evidence_ref, str
        ) or not evidence_ref.strip() or len(evidence_ref) > 250:
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_EVIDENCE_REQUIRED")
        current = registration.sudo().instance_binding or {}
        if operation == "reconcile":
            namespace._assert_business_opening_registration()
            if (
                not isinstance(reconciliation, dict) or set(reconciliation) != LEGACY_RECONCILIATION_FIELDS
                or reconciliation["namespace_id"] != namespace.namespace_id
                or reconciliation["historical_receipt_sha256"] != namespace._legacy_opening_receipt_digest()
                or not re.fullmatch(r"[0-9a-f]{64}", str(reconciliation["declaration_sha256"]))
                or not re.fullmatch(r"[1-9][0-9]*", str(reconciliation["database_oid"]))
                or any(type(reconciliation[key]) is not int or reconciliation[key] <= 0
                       for key in LEGACY_RECONCILIATION_IDS)
            ):
                raise ValidationError("PLATFORM_LEGACY_RECONCILIATION_WITNESS_MISMATCH")
            try:
                if str(UUID(reconciliation["database_uuid"])) != reconciliation["database_uuid"]:
                    raise ValueError()
            except (ValueError, TypeError, AttributeError) as error:
                raise ValidationError("PLATFORM_DATABASE_INSTANCE_UUID_REQUIRED") from error
        elif reconciliation is not None:
            raise ValidationError("PLATFORM_LEGACY_RECONCILIATION_WITNESS_MISMATCH")
        if current.get("operation") == operation and current.get("evidence_ref") == evidence_ref:
            if current.get("reconciliation") != reconciliation:
                raise ValidationError("PLATFORM_LEGACY_RECONCILIATION_WITNESS_MISMATCH")
            if current.get("previous_generation") != previous_generation:
                raise ValidationError("PLATFORM_DATABASE_INSTANCE_GENERATION_MISMATCH")
            if (current.get("reset_source") or None) != reset_source:
                raise ValidationError("PLATFORM_DATABASE_INSTANCE_RESET_SOURCE_MISMATCH")
            if current.get("database_uuid") and operation in ("reset", "restore"):
                raise ValidationError("PLATFORM_DATABASE_INSTANCE_OPERATION_COMPLETED")
            if operation == "restore":
                namespace._read_opening_restore(
                    database=database, tenant_key=tenant_key, duty_key=duty_key, evidence_ref=evidence_ref,
                )
            return current
        if (current.get("generation") or None) != previous_generation:
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_GENERATION_MISMATCH")
        if current and operation in ("provision", "reconcile"):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_ALREADY_GOVERNED")
        if current and not current.get("database_uuid"):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_TRANSITION_PENDING")
        if operation in ("reset", "restore"):
            namespace._assert_unused_database_instance_reference(registration, evidence_ref)
        if operation == "reset" and not reset_source:
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_RESET_SOURCE_REQUIRED")
        if operation == "restore" and not namespace._has_current_opening_receipt(registration):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_PREDECESSOR_REQUIRED")
        binding = {
            "generation": str(uuid4()), "operation": operation, "evidence_ref": evidence_ref,
            "previous_generation": previous_generation,
        }
        if reset_source:
            binding["reset_source"] = reset_source
        if reconciliation:
            binding["reconciliation"] = reconciliation
        previous_opening = namespace.sudo().business_opening_proof or {}
        if previous_opening.get("instance_generation") != current.get("generation"):
            previous_opening = {}
        registration._store_instance_binding(binding)
        registration._write_readback("instance_begin", instance_evidence={
            "previous": current, "current": binding,
            "previous_opening": previous_opening or None,
            "previous_opened_at": fields.Datetime.to_string(namespace.business_opened_at) if previous_opening else None,
        })
        namespace.invalidate_recordset()
        return binding

    @api.model
    def _bind_database_instance(self, *, database, tenant_key, duty_key=None,
                                instance_generation, database_uuid, reset_database_oid=None):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        registration = namespace._registration()
        try:
            valid_uuid = str(UUID(database_uuid)) == database_uuid
        except (TypeError, ValueError, AttributeError):
            valid_uuid = False
        if not valid_uuid:
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_UUID_REQUIRED")
        binding = registration.sudo().instance_binding or {}
        if not instance_generation or instance_generation != binding.get("generation"):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_GENERATION_MISMATCH")
        if binding.get("operation") == "reconcile" and database_uuid != (
            binding.get("reconciliation") or {}
        ).get("database_uuid"):
            raise ValidationError("PLATFORM_LEGACY_RECONCILIATION_WITNESS_MISMATCH")
        if binding.get("database_uuid"):
            if database_uuid != binding["database_uuid"]:
                raise ValidationError("PLATFORM_DATABASE_INSTANCE_UUID_MISMATCH")
            return binding
        if binding.get("operation") == "reset" and (
            not isinstance(reset_database_oid, str) or not reset_database_oid.isdecimal()
            or reset_database_oid == (binding.get("reset_source") or {}).get("database_oid")
        ):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_RESET_REPLACEMENT_REQUIRED")
        binding = {**binding, "database_uuid": database_uuid}
        if binding.get("operation") == "reset":
            binding["reset_database_oid"] = reset_database_oid
        registration._store_instance_binding(binding)
        registration._write_readback("instance_bind", instance_evidence=binding)
        namespace.invalidate_recordset()
        return binding

    @api.model
    def _read_database_instance(self, *, database, tenant_key, duty_key=None, reset_reference=None):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        registration = namespace._registration()
        current = registration.sudo().instance_binding or {}
        if reset_reference and current.get("evidence_ref") != reset_reference:
            namespace._assert_unused_database_instance_reference(registration, reset_reference)
        return current

    def _assert_business_opening_before_activation(self, registration):
        self.ensure_one()
        if (
            self.audience == AUDIENCE_TENANT
            and registration.data_purpose == "customer"
            and not self._has_current_opening_proof(registration)
        ):
            raise UserError(_("请先完成业务开通并验证企业管理员入口。"))

    def _apply_database_operation(self, operation):
        self.ensure_one()
        self._assert_platform_manager()
        registration = self._registration().with_user(SUPERUSER_ID).sudo()
        if operation == "provision":
            from odoo.service import db as db_service

            if self.database_name not in set(db_service.list_dbs(force=True)):
                raise UserError("DBGOV1_DATABASE_NOT_CREATED:%s" % (self.database_name,))
        readback = registration._apply_operation(
            registration.db_name,
            operation,
            reason="platform tenant management",
        )
        if self.audience != AUDIENCE_TENANT:
            self.sudo().with_context(sc_platform_namespace_managed=True).write(
                {"lifecycle_state": readback["lifecycle_state"]}
            )
        return readback

    def _business_opening_job(self):
        job = self.env["sc.ops.job"].sudo().search([
            ("namespace_id", "=", self.id),
            ("job_type", "=", BUSINESS_OPENING_JOB_TYPE),
        ], order="id desc", limit=1)
        generation = (self._registration().sudo().instance_binding or {}).get("generation")
        return job.filtered(lambda row: generation and (row.payload_json or {}).get("instance_generation") == generation)

    def _lock_business_opening(self):
        self.ensure_one()
        registration = self._registration()
        self.env.cr.execute(
            "SELECT id FROM sc_platform_database_registration WHERE id = %s FOR UPDATE",
            (registration.id,),
        )
        registration.invalidate_recordset()
        self.env.cr.execute(
            "SELECT id FROM sc_platform_namespace WHERE id = %s FOR UPDATE",
            (self.id,),
        )
        self.invalidate_recordset(["business_opened_at", "business_opening_proof", "lifecycle_state", "duty_key", "tenant_key", "audience"])

    def _create_business_opening_job(self, *, receipt_source=None):
        binding = self._registration().sudo().instance_binding or {}
        if not binding.get("database_uuid"):
            raise UserError(_("请先核验并登记当前数据库实例。"))
        if binding.get("operation") == "restore":
            raise UserError(_("请先完成已恢复数据库的授权事实对账。"))
        payload = {"instance_generation": binding["generation"]}
        if receipt_source:
            source_payload = receipt_source.payload_json or {}
            if (
                receipt_source.namespace_id != self or receipt_source.job_type != BUSINESS_OPENING_JOB_TYPE
                or receipt_source.status not in ("failed", "canceled")
                or source_payload.get("instance_generation") != binding["generation"]
                or not ((receipt_source.result_json or {}).get("failure_stage") == "receipt"
                        or source_payload.get("resume_receipt") is True)
            ):
                raise ValidationError("PLATFORM_BUSINESS_OPENING_RECEIPT_SOURCE_INVALID")
            payload.update(
                resume_receipt=True,
                receipt_source_task_id=source_payload.get("receipt_source_task_id") or receipt_source.id,
                receipt_retry_of_job_id=receipt_source.id,
            )
        return self.env["sc.ops.job"].sudo().create({
            "name": _("完成租户业务开通：%s") % self.display_name,
            "job_type": BUSINESS_OPENING_JOB_TYPE,
            "namespace_id": self.id,
            "status": "queued",
            "current_stage": _("等待受管开通"),
            "payload_json": payload,
            "status_message": _("等待企业登记、首位管理员及企业初始化入口验证。"),
            "started_at": fields.Datetime.now(),
        })

    def action_open_business_opening(self):
        self.ensure_one()
        self._assert_platform_manager()
        self._lock_business_opening()
        if self.audience != AUDIENCE_TENANT:
            raise AccessError("PLATFORM_CUSTOMER_TENANT_REQUIRED")
        registration = self._registration()
        if registration.data_purpose != "customer" or registration.lifecycle_state not in (
            "provisioned", "active", "suspended",
        ):
            raise UserError(_("请先完成客户租户建库。"))
        job = self._business_opening_job()
        if not self._has_current_opening_proof(registration) and (not job or job.status in ("failed", "canceled")):
            failure_stage = (job.result_json or {}).get("failure_stage") if job else None
            if failure_stage == "tenant_unknown":
                # The customer might already have committed against this job ID.
                job.write({
                    "status": "queued",
                    "current_stage": _("等待受管开通"),
                    "status_message": _("等待核对上一次企业开通结果。"),
                    "error_message": False,
                    "finished_at": False,
                })
            else:
                resume_receipt = failure_stage == "receipt" or (
                    job and (job.payload_json or {}).get("resume_receipt") is True
                )
                job = self._create_business_opening_job(receipt_source=job if resume_receipt else None)
        if not job:
            raise UserError(_("当前租户没有业务开通记录。"))
        return job._platform_database_provision_action(title=_("租户业务开通"))

    @api.model
    def _business_opening_execution_target(self, *, database, tenant_key, duty_key=None, allow_missing=False):
        if self.env.uid != SUPERUSER_ID or not self.env.su or not is_declared_platform_control_database(
            self.env.cr.dbname, self.env,
        ):
            raise AccessError("PLATFORM_BUSINESS_OPENING_RECEIPT_OPERATOR_REQUIRED")
        namespace = self.search([("database_name", "=", database)])
        if not namespace and allow_missing:
            return namespace
        if len(namespace) != 1:
            raise ValidationError("PLATFORM_BUSINESS_OPENING_TARGET_MISMATCH")
        namespace._lock_business_opening()
        if (
            namespace.audience != AUDIENCE_TENANT or namespace.tenant_key != tenant_key
            or (duty_key is not None and namespace.duty_key != duty_key)
        ):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_TARGET_MISMATCH")
        return namespace

    def _assert_business_opening_registration(self):
        registration = self._registration()
        if registration.tenant_key != self.tenant_key or registration.data_purpose != "customer":
            raise ValidationError("PLATFORM_BUSINESS_OPENING_TARGET_MISMATCH")
        if registration.lifecycle_state not in ("provisioned", "active", "suspended"):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_DATABASE_NOT_READY")

    @api.model
    def _claim_business_opening(self, *, database, tenant_key, duty_key):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key, allow_missing=True,
        )
        if not namespace:
            return {"state": "idle"}
        registration = namespace._registration()
        binding = registration.sudo().instance_binding or {}
        if namespace._has_current_opening_receipt(registration):
            return {"state": "done"}
        if not binding.get("database_uuid"):
            return {"state": "idle"}
        job = namespace._business_opening_job()
        if not job or job.status not in ("queued", "running"):
            return {"state": "idle"}
        namespace._assert_business_opening_registration()
        now = fields.Datetime.now()
        cutoff = fields.Datetime.subtract(now, minutes=BUSINESS_OPENING_LEASE_MINUTES)
        if job.status == "running" and job.heartbeat_at and job.heartbeat_at > cutoff:
            return {"state": "busy"}
        payload = job.payload_json or {}
        resume_receipt = payload.get("resume_receipt") is True
        attempt = secrets.token_hex(16)
        attempt_result = {"opening_attempt": attempt}
        if (
            (job.status == "running" and not resume_receipt)
            or (job.result_json or {}).get("failure_stage") == "tenant_unknown"
        ):
            # A lease can expire between the customer commit and platform acknowledgement.
            attempt_result["failure_stage"] = "tenant_unknown"
        job.write({
            "status": "running",
            "progress": 10,
            "heartbeat_at": now,
            "current_stage": _("验证企业开通"),
            "status_message": _("受管执行器正在验证企业登记、首位管理员和初始化入口。"),
            "result_json": attempt_result,
            "error_message": False,
        })
        return {
            "state": "claimed", "job_id": job.id, "attempt": attempt,
            "instance_generation": binding["generation"],
            "database_uuid": binding["database_uuid"],
            "resume_receipt": resume_receipt,
            "receipt_source_task_id": payload.get("receipt_source_task_id") or job.id,
        }

    def _business_opening_claim_matches(self, job, claim):
        return bool(
            job and job.status == "running" and isinstance(claim, dict)
            and claim.get("instance_generation") == (job.payload_json or {}).get("instance_generation")
            and claim.get("job_id") == job.id
            and claim.get("attempt")
            and claim["attempt"] == (job.result_json or {}).get("opening_attempt")
        )

    @api.model
    def _inspect_business_opening_claim(self, *, database, tenant_key, duty_key, claim):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        registration = namespace._registration()
        binding = registration.sudo().instance_binding or {}
        job = namespace._business_opening_job()
        completed_retry = (
            job and job.status == "done" and namespace._has_current_opening_receipt(registration)
            and claim.get("job_id") == job.id and claim.get("attempt")
            and claim["attempt"] == (job.result_json or {}).get("opening_attempt")
        )
        if (
            not (namespace._business_opening_claim_matches(job, claim) or completed_retry)
            or claim.get("instance_generation") != binding.get("generation")
            or claim.get("database_uuid") != binding.get("database_uuid")
        ):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_CLAIM_MISMATCH")
        return {
            "job_id": job.id,
            "receipt_source_task_id": (job.payload_json or {}).get("receipt_source_task_id") or job.id,
            "resume_receipt": (job.payload_json or {}).get("resume_receipt") is True,
        }

    @api.model
    def _fail_business_opening(self, *, database, tenant_key, duty_key, claim, stage):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        job = namespace._business_opening_job()
        if namespace._has_current_opening_proof(namespace._registration()) or not namespace._business_opening_claim_matches(job, claim):
            return {"state": "unchanged"}
        messages = {
            "carrier": _("签名开通资料验证失败。"),
            "tenant": _("企业开通回读失败。"),
            "tenant_unknown": _("客户库办理结果未确认，须沿原任务核对。"),
            "receipt": _("租户已写入结果，平台回执未能确认。"),
        }
        if stage not in messages:
            raise ValidationError("PLATFORM_BUSINESS_OPENING_INVALID_FAILURE_STAGE")
        failure_stage = stage
        if stage != "receipt" and (job.result_json or {}).get("failure_stage") == "tenant_unknown":
            failure_stage = "tenant_unknown"
        job.write({
            "status": "failed",
            "current_stage": _("开通失败"),
            "status_message": messages[stage],
            "error_message": messages[stage],
            "result_json": {"failure_stage": failure_stage},
            "finished_at": fields.Datetime.now(),
        })
        return {"state": "failed"}

    @api.model
    def _record_business_opening(self, *, database, tenant_key, proof, duty_key=None, claim=None):
        namespace = self._business_opening_execution_target(
            database=database, tenant_key=tenant_key, duty_key=duty_key,
        )
        namespace._assert_business_opening_registration()
        if not self._is_formal_opening_receipt(proof) or set(proof) not in (
            OPENING_RECEIPT_FIELDS, OPENING_RECEIPT_FIELDS | RESTORE_RECEIPT_FIELDS,
        ):
            raise ValidationError("PLATFORM_BUSINESS_OPENING_INVALID_RECEIPT")
        registration = namespace._registration()
        binding = registration.sudo().instance_binding or {}
        if not binding.get("database_uuid") or any(
            proof[key] != binding.get(field)
            for key, field in (("instance_generation", "generation"), ("database_uuid", "database_uuid"))
        ):
            raise ValidationError("PLATFORM_DATABASE_INSTANCE_GENERATION_MISMATCH")
        if namespace._has_current_opening_receipt(registration):
            if claim is not None:
                namespace._inspect_business_opening_claim(
                    database=database, tenant_key=tenant_key, duty_key=namespace.duty_key, claim=claim,
                )
            if namespace.sudo().business_opening_proof != proof:
                raise ValidationError("PLATFORM_BUSINESS_OPENING_RECEIPT_CONFLICT")
            return namespace.namespace_id
        job = self.env["sc.ops.job"]
        if binding.get("operation") == "restore":
            if claim is not None:
                raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_MISMATCH")
            predecessor = namespace._read_opening_restore(
                database=database, tenant_key=tenant_key, duty_key=namespace.duty_key,
                evidence_ref=proof.get("restore_evidence_ref"),
            )["previous_opening"]
            if any(proof[key] != predecessor[key] for key in (
                *OPENING_AUTHORIZATION_IDS, "first_authorization_instance_generation",
            )):
                raise ValidationError("PLATFORM_BUSINESS_OPENING_RESTORE_LINEAGE_MISMATCH")
            if (
                type(proof.get("effective_role_version_id")) is not int
                or proof["effective_role_version_id"] < 0
                or (proof["first_authorization_state"] == "completed") != (proof["effective_role_version_id"] > 0)
            ):
                raise ValidationError("PLATFORM_BUSINESS_OPENING_INVALID_RECEIPT")
        else:
            if set(proof) != OPENING_RECEIPT_FIELDS or proof["first_authorization_instance_generation"] != binding["generation"]:
                raise ValidationError("PLATFORM_BUSINESS_OPENING_INVALID_RECEIPT")
            job = namespace._business_opening_job()
            if not namespace._business_opening_claim_matches(job, claim):
                raise ValidationError("PLATFORM_BUSINESS_OPENING_CLAIM_MISMATCH")
            source_task_id = (job.payload_json or {}).get("receipt_source_task_id") or job.id
            if proof["first_authorization_task_id"] != source_task_id:
                raise ValidationError("PLATFORM_BUSINESS_OPENING_TASK_MISMATCH")
        super(ScPlatformNamespace, namespace).write({
            "business_opened_at": fields.Datetime.now(),
            "business_opening_proof": proof,
        })
        if job:
            job.write({
                "status": "done", "progress": 100, "finished_at": fields.Datetime.now(),
                "current_stage": _("已验证"),
                "result_json": {
                    "opening_attempt": (job.result_json or {}).get("opening_attempt"),
                    "enterprise_initialization_allowed": proof["enterprise_initialization_allowed"],
                    "first_authorization_task_id": proof["first_authorization_task_id"],
                },
                "status_message": _("企业登记、首位管理员业务角色及企业初始化入口均已验证。"),
            })
        return namespace.namespace_id

    def action_open_create_database(self):
        self.ensure_one()
        self._assert_platform_manager()
        action = self.env.ref(
            "smart_core.action_sc_platform_database_create_wizard",
            raise_if_not_found=False,
        )
        if not action:
            raise UserError("PLATFORM_DATABASE_CREATE_ACTION_MISSING")
        result = action.read()[0]
        result["context"] = {"default_namespace_id": self.id}
        return result

    def action_open_provisioning_job(self):
        self.ensure_one()
        job = self.env["sc.ops.job"].sudo().search([
            ("namespace_id", "=", self.id),
            ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
        ], order="id desc", limit=1)
        if not job:
            raise UserError("当前租户尚未提交建库任务。")
        return job.action_refresh_platform_database_provision()

    def action_provision_database(self):
        self._apply_database_operation("provision")
        return True

    def action_activate(self):
        self._apply_database_operation("activate")
        return True

    def action_suspend(self):
        self._apply_database_operation("suspend")
        return True

    def action_resume(self):
        self._apply_database_operation("resume")
        return True

    def action_retire(self):
        self._apply_database_operation("retire")
        return True

    def assert_active(self):
        self.ensure_one()
        if self.lifecycle_state != "active":
            raise NamespaceSuspended(
                "namespace %s is %s" % (self.namespace_id, self.lifecycle_state)
            )
        return True

    def deployment_projection(self):
        """Return control-plane facts consumable by the route projection.

        The physical database name is deliberately excluded; upstream placement
        belongs to the deployment binding, not to a public route artifact.
        """

        self.ensure_one()
        aliases = self.alias_ids.filtered(
            lambda row: row.alias_kind == "path" and not row.retired_at
        )
        primary = aliases.filtered("is_primary")[:1] or aliases[:1]
        if not primary:
            raise ValidationError("namespace has no active path alias")
        return {
            "namespace_id": self.namespace_id,
            "alias": primary.alias,
            "alias_kind": primary.alias_kind,
            "audience": self.audience,
            "lifecycle_state": self.lifecycle_state,
            "duty_key": self.duty_key,
            "tenant_key": self.tenant_key or "",
        }

    @api.model
    def resolve_alias(self, alias, kind="path"):
        """Resolve one alias to its namespace record, or fail closed."""

        token = str(alias or "").strip()
        if not token:
            raise UnknownNamespace("empty namespace alias")
        rows = self.sudo().search(
            [
                ("alias_ids.alias", "=", token),
                ("alias_ids.alias_kind", "=", kind),
                ("alias_ids.retired_at", "=", False),
            ]
        )
        if len(rows) > 1:
            raise NamespaceConflict("alias %s resolves to %s namespaces" % (token, len(rows)))
        if not rows:
            raise UnknownNamespace("unknown namespace alias: %s" % token)
        rows.assert_active()
        return rows

    @api.model
    def resolve_for_database(self, database):
        """Resolve the namespace an instance is bound to (internal callers)."""

        name = str(database or "").strip()
        if not name:
            raise UnknownNamespace("empty database")
        rows = self.sudo().search([("database_name", "=", name)])
        if len(rows) > 1:
            raise NamespaceAmbiguous(
                "database %s declares %s namespaces" % (name, len(rows))
            )
        if not rows:
            raise UnknownNamespace("database %s declares no namespace" % name)
        rows.assert_active()
        return rows


class ScPlatformNamespaceAlias(models.Model):
    _name = "sc.platform.namespace.alias"
    _description = "Platform Namespace Alias"
    _order = "alias"

    alias = fields.Char(string="别名", required=True, index=True)
    alias_kind = fields.Selection(
        [("path", "路径前缀"), ("subdomain", "子域")],
        string="别名类型",
        default="path",
        required=True,
        index=True,
    )
    namespace_id = fields.Many2one(
        "sc.platform.namespace",
        string="命名空间",
        required=True,
        ondelete="cascade",
        index=True,
    )
    is_primary = fields.Boolean(string="主别名", default=False)
    retired_at = fields.Datetime(string="退役时间", readonly=True)

    _sql_constraints = [
        (
            "platform_namespace_alias_kind_uniq",
            "unique(alias, alias_kind)",
            "An alias is assigned to exactly one namespace per kind.",
        ),
    ]

    @api.constrains("alias")
    def _check_alias(self):
        for record in self:
            if not ALIAS_PATTERN.match(str(record.alias or "")):
                raise ValidationError("alias must match ^[a-z0-9][a-z0-9-]{0,62}$")
