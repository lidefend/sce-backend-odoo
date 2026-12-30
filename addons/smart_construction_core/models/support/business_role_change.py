"""Explicit, bounded authorization changes over native group source projections."""
import hashlib
import json
from copy import deepcopy
from datetime import datetime

from odoo import SUPERUSER_ID, api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_core.security import first_authorization as first_authorization_policy
from odoo.addons.smart_core.security import data_space_provisioning
from odoo.addons.smart_core.security.database_governance import TENANT_OWNER_REVOKE_OPERATION
from odoo.addons.smart_core.security import tenant_payload_operator, tenant_payload_operator_policy
from odoo.addons.smart_core.security.group_assignment import (
    GroupAuthorityGap, verified_sources, replace_source, source_union,
)
from .business_role import (
    _admin, _controlled_assignment_groups, _editable_capabilities, _reject_context_defaults,
    AUTHORITY_BATCH_LIMIT, AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER, TENANT_OWNER_GROUP,
    AUTHORITY_SOURCE_ENTERPRISE_ADMIN,
    AUTHORITY_SOURCE_VERIFIED_OPENING, AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT,
    MANAGED_GRANT_SOURCES, SUPPLEMENT_ROLE_CODE, COMPANY_SCOPE_MODES,
    FIRST_AUTHORIZATION_ROLE_CODE, OPERATION_STRATEGY_SCOPES,
    AMOUNT_ACCESS_LABELS, PRODUCT_DEFAULT_SOURCE, UserRoleAssignment,
)

# Product execution bound: a confirmed request is one independently atomic batch.
CHANGE_BATCH_LIMIT = AUTHORITY_BATCH_LIMIT


class BusinessRoleChange(models.Model):
    _name = 'sc.business.role.change'
    _description = '企业角色授权调整批次'
    _order = 'id desc'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'tier.validation']
    _state_from = ['preview']
    _state_to = ['done']
    _cancel_state = 'cancelled'

    name = fields.Char('调整说明', required=True)
    role_id = fields.Many2one('sc.business.role', string='企业角色', required=True, ondelete='restrict')
    company_id = fields.Many2one(related='role_id.company_id', store=True, readonly=True)
    operation = fields.Selection([('grant', '授予角色职责'), ('migrate', '采用当前角色职责'), ('revoke', '移除角色职责')], required=True, default='migrate', string='办理事项')
    assignment_ids = fields.Many2many('sc.user.role.assignment', string='本批涉及的用户授权')
    target_version_id = fields.Many2one('sc.business.role.version', string='目标授权依据', readonly=True, copy=False, ondelete='restrict')
    publication_version_id = fields.Many2one(
        'sc.business.role.version', string='待保存的业务权限',
        readonly=True, copy=False, ondelete='restrict',
    )
    authority_source = fields.Selection(
        [
            ("enterprise_admin", "企业配置管理员"),
            ("verified_opening", "验证企业开通"),
            ("verified_supplement", "受管历史授权补办"),
            ("verified_tenant_owner", "平台租户所有者授权"),
        ],
        string='授权来源',
        readonly=True,
        copy=False,
    )
    supplement_authorization_id = fields.Char(readonly=True, copy=False, index=True)
    supplement_declaration = fields.Json(readonly=True, copy=False)
    supplement_platform_approval = fields.Json(readonly=True, copy=False)
    tenant_owner_declaration = fields.Json(readonly=True, copy=False)
    tenant_owner_approval_id = fields.Integer(readonly=True, copy=False)
    tenant_owner_consumption_id = fields.Integer(readonly=True, copy=False)
    first_authorization_key = fields.Char(
        readonly=True,
        copy=False,
        index=True,
    )
    first_authorization_schema = fields.Char(readonly=True, copy=False)
    first_authorization_declaration_sha256 = fields.Char(
        readonly=True,
        copy=False,
    )
    first_authorization_role_digest = fields.Char(readonly=True, copy=False)
    first_authorization_task_id = fields.Integer(readonly=True, copy=False)
    first_authorization_instance_generation = fields.Char(
        readonly=True,
        copy=False,
    )
    first_authorization_database_uuid = fields.Char(readonly=True, copy=False)
    first_authorization_executor_id = fields.Many2one(
        'res.users',
        string='受管授权执行人',
        readonly=True,
        copy=False,
        ondelete='restrict',
    )
    first_authorization_executor_key = fields.Char(
        readonly=True,
        copy=False,
    )
    first_authorization_valid_until = fields.Datetime(
        readonly=True,
        copy=False,
    )
    publication_scope = fields.Selection([
        ('all', '全部已授权人员及以后新增人员'),
        ('selected', '仅指定人员及以后新增人员'),
        ('future', '仅以后新增人员'),
    ], string='生效范围', copy=False)
    state = fields.Selection([('draft', '待预览'), ('preview', '待确认'), ('done', '已完成'), ('failed', '未执行成功'), ('cancelled', '已取消，未生效')], default='draft', required=True, readonly=True, copy=False)
    preview_by = fields.Many2one('res.users', string='预览人', readonly=True, copy=False)
    confirmed_by = fields.Many2one('res.users', string='确认人', readonly=True, copy=False)
    preview_at = fields.Datetime('预览时间', readonly=True, copy=False)
    completed_at = fields.Datetime('处理时间', readonly=True, copy=False)
    affected_count = fields.Integer('本批用户数', readonly=True, copy=False)
    retained_count = fields.Integer('保持原授权用户数', readonly=True, copy=False)
    executed_count = fields.Integer('已执行数', readonly=True, copy=False)
    failed_count = fields.Integer('失败数', readonly=True, copy=False)
    batch_limit = fields.Integer('每批上限', compute='_compute_batch_limit')
    impact_text = fields.Text('有效权限变化预览', readonly=True, copy=False)
    approval_progress_text = fields.Char('审批进度', compute='_compute_approval_progress_text')
    next_step_text = fields.Char('操作提示', compute='_compute_next_step_text')


    result_text = fields.Text('执行及回读结果', readonly=True, copy=False)
    preview_snapshot = fields.Json('受控预览依据', readonly=True, copy=False, groups='base.group_system')
    submission_key = fields.Char(readonly=True, copy=False, index=True, groups='base.group_system')
    execution_snapshot = fields.Json(readonly=True, copy=False, groups='base.group_system')
    completed_review_snapshot = fields.Json('生效时审批依据', readonly=True, copy=False, groups='base.group_system')
    completed_review_text = fields.Text('生效时审批事实', readonly=True, copy=False)
    cancelled_by = fields.Many2one('res.users', string='取消人', readonly=True, copy=False)
    cancelled_at = fields.Datetime('取消时间', readonly=True, copy=False)
    cancelled_review_text = fields.Text('取消前审批事实', readonly=True, copy=False)
    cancelled_review_snapshot = fields.Json('取消前审批依据', readonly=True, copy=False, groups='base.group_system')
    readback_snapshot = fields.Json('执行回读依据', readonly=True, copy=False, groups='base.group_system')
    scheduled_job_id = fields.Many2one('ir.cron', readonly=True, copy=False, ondelete='restrict', groups='base.group_system')
    scheduled_by = fields.Many2one('res.users', string='批量提交人', readonly=True, copy=False)
    scheduled_at = fields.Datetime('批量提交时间', readonly=True, copy=False)
    queue_state = fields.Selection([('none', '未提交后台'), ('queued', '等待办理'), ('dispatched', '已办理或进入审批'),
                                    ('failed', '办理失败'), ('cancelled', '已取消')],
                                   string='后台办理状态', default='none', required=True, readonly=True, copy=False)

    _sql_constraints = [
        ("supplement_authorization_unique", "unique(supplement_authorization_id)",
         "A verified supplement declaration may be consumed only once."),
        (
            "business_role_change_first_authorization_key_unique",
            "unique(first_authorization_key)",
            "A verified opening task may create only one first-authorization change.",
        ),
        ("first_authorization_task_unique",
         "unique(first_authorization_instance_generation, first_authorization_task_id)",
         "A verified opening task may be consumed only once."),
    ]

    @api.depends('state', 'validation_status', 'role_id', 'assignment_ids', 'publication_scope', 'publication_version_id')
    def _compute_next_step_text(self):
        for change in self:
            text = False
            if change.state == 'draft':
                if not change.role_id:
                    text = _('请先选择角色。编辑业务权限请进入企业业务角色。')
                elif not change.assignment_ids and (
                    not change.publication_version_id or change.publication_scope == 'selected'
                ):
                    text = _('请选择人员，再预览权限变化。')
                else:
                    text = _('预览权限变化后，再确认生效范围。')
            elif change.state == 'preview' and change.validation_status in ('waiting', 'pending'):
                text = _('等待审批人办理。审批通过后，请在企业业务角色的「授权人员」中核对授权结果。')
            elif change.state == 'preview' and change.validation_status == 'rejected':
                text = _('本批授权调整未生效，原有权限保持不变。')
            change.next_step_text = text

    def action_open_role(self):
        self.ensure_one()
        self.role_id._check_management()
        return self.role_id._workflow_action()

    @api.depends('state', 'validation_status', 'review_ids', 'queue_state')
    def _compute_approval_progress_text(self):
        labels = {status: self._sc_approval_progress_label(status) for status in ('waiting', 'pending', 'validated')}
        labels['rejected'] = _('已驳回')
        for change in self:
            if change.state == 'cancelled':
                progress = _('已取消')
            elif change.state == 'failed' or change.queue_state == 'failed':
                progress = _('办理失败')
            elif change.queue_state == 'queued':
                progress = _('办理中')
            else:
                progress = labels.get(change.validation_status) if change.review_ids else False
            change.approval_progress_text = progress

    def _compute_batch_limit(self):
        for batch in self:
            batch.batch_limit = CHANGE_BATCH_LIMIT

    def _assert_first_authorization(self, *, assignment=None):
        self = self.sudo()
        self.ensure_one()
        if self.authority_source != AUTHORITY_SOURCE_VERIFIED_OPENING:
            raise AccessError("FIRST_AUTHORIZATION_SOURCE_REQUIRED")
        if self.operation != "grant" or self.publication_version_id:
            raise AccessError("FIRST_AUTHORIZATION_GRANT_ONLY")
        rows = self.assignment_ids
        if len(rows) != 1:
            raise UserError(_("首次授权任务必须且只能绑定一位首位管理员。"))
        if assignment is not None:
            assignment.ensure_one()
            if rows != assignment.sudo():
                raise AccessError("FIRST_AUTHORIZATION_ASSIGNMENT_MISMATCH")
        assignment = rows[0].sudo()
        if assignment.first_authorization_change_id != self:
            raise AccessError("FIRST_AUTHORIZATION_ASSIGNMENT_MISMATCH")
        executor = self.first_authorization_executor_id.sudo()
        if (
            not executor
            or not executor.active
            or executor.share
            or self.env.user.id != executor.id
        ):
            raise AccessError("FIRST_AUTHORIZATION_EXECUTOR_MISMATCH")
        if self.preview_by and self.preview_by.id != executor.id:
            raise AccessError("FIRST_AUTHORIZATION_EXECUTOR_MISMATCH")
        report = tenant_payload_operator.assert_import_operator(
            self.env,
            identity_xmlid=self.first_authorization_executor_key,
        )
        operator = report.get("operator") or {}
        if (
            operator.get("id") != executor.id
            or not operator.get("is_importer")
            or operator.get("has_native_api_keys")
            or set(executor.company_ids.ids) != {self.company_id.id}
            or self.company_id.id not in executor._sc_authorized_company_ids()
            or executor.has_group("smart_construction_core.group_sc_cap_business_config_admin")
        ):
            raise AccessError("FIRST_AUTHORIZATION_EXECUTOR_MISMATCH")
        if (
            assignment.role_id != self.role_id
            or not assignment.user_id.active
            or assignment.user_id.share
            or assignment.user_id.company_id != self.company_id
            or set(assignment.user_id.company_ids.ids) != {self.company_id.id}
        ):
            raise AccessError("FIRST_AUTHORIZATION_BENEFICIARY_INVALID")
        tenant_key = str(
            self.env["ir.config_parameter"].sudo().get_param(
                "sc.tenant.bound_tenant_key", ""
            )
            or ""
        )
        if (
            self.first_authorization_schema
            != first_authorization_policy.SCHEMA_VERSION_V2
            or not isinstance(self.first_authorization_declaration_sha256, str)
            or len(self.first_authorization_declaration_sha256) != 64
            or any(
                character not in "0123456789abcdef"
                for character in self.first_authorization_declaration_sha256
            )
        ):
            raise AccessError("FIRST_AUTHORIZATION_DECLARATION_INVALID")
        binding = first_authorization_policy.validate_binding(
            opening_task_id=self.first_authorization_task_id,
            instance_generation=self.first_authorization_instance_generation,
            database_uuid=self.first_authorization_database_uuid,
            tenant_key=tenant_key,
            company_id=self.role_id.company_id.id,
            executor_id=executor.id,
            beneficiary_id=assignment.user_id.id,
            role_id=self.role_id.id,
            role_version_id=self.target_version_id.id,
        )
        if self.first_authorization_key != first_authorization_policy.qualification_key(binding):
            raise AccessError("FIRST_AUTHORIZATION_BINDING_MISMATCH")
        registration = self.env["sc.tenant.company.registration"].sudo().search([
            ("tenant_key", "=", tenant_key),
            ("company_id", "=", self.company_id.id),
            ("data_purpose", "=", "customer"),
            ("active", "=", True),
        ], limit=1)
        if not registration:
            raise AccessError("FIRST_AUTHORIZATION_CUSTOMER_REGISTRATION_REQUIRED")
        if (
            not self.first_authorization_valid_until
            or self.first_authorization_valid_until <= fields.Datetime.now()
        ):
            raise UserError("FIRST_AUTHORIZATION_EXPIRED")
        if (
            self.state not in ("draft", "preview")
            or self.validation_status == "rejected"
            or self.queue_state in ("failed", "cancelled")
        ):
            raise UserError("FIRST_AUTHORIZATION_TASK_NOT_ACTIVE")
        if assignment.state != "draft":
            raise UserError("FIRST_AUTHORIZATION_ASSIGNMENT_NOT_DRAFT")
        version = self.target_version_id.sudo()
        role = self.role_id.sudo()
        role._lock()
        if (
            self.role_id.code != FIRST_AUTHORIZATION_ROLE_CODE
            or self.role_id.source_kind != PRODUCT_DEFAULT_SOURCE
            or not self.target_version_id
            or self.target_version_id.role_id != self.role_id
            or self.target_version_id.state != "published"
            or role.current_version_id != version
            or version.source_digest != self.first_authorization_role_digest
            or assignment.version_id != version
        ):
            raise UserError("FIRST_AUTHORIZATION_ROLE_VERSION_CHANGED")
        params = self.env["ir.config_parameter"].sudo()
        if (
            params.get_param(data_space_provisioning.OPENING_INSTANCE_PARAM) or None
        ) != self.first_authorization_instance_generation or (
            params.get_param("database.uuid") or None
        ) != self.first_authorization_database_uuid:
            raise AccessError("FIRST_AUTHORIZATION_DATABASE_INSTANCE_MISMATCH")
        version._sc_enterprise_assignment_groups()
        return binding

    @api.model
    def _create_first_authorization(
        self,
        *,
        declaration: dict,
        declaration_sha256: str,
        opening_task_id: int,
        instance_generation: str,
        database_uuid: str,
        company_id: int,
        beneficiary_id: int,
        executor_identity_key: str,
    ):
        """Create and start the one allow-listed grant from a V2 opening.

        This private entry is only reachable from the signed-import execution
        transaction.  It reuses the ordinary preview, approval and activation
        engine; later approval callbacks rely only on the persisted binding on
        this record.
        """
        first_authorization_policy.assert_signed_import_executor(
            self.env,
            executor_identity_key,
        )
        try:
            authorization = first_authorization_policy.validate_declaration(
                declaration,
                now=datetime.utcnow(),
            )
        except first_authorization_policy.FirstAuthorizationPolicyError as error:
            raise ValidationError(str(error)) from error
        if any(authorization[field] != value for field, value in (
            ("instance_generation", instance_generation),
            ("database_uuid", database_uuid),
            ("executor_identity_key", executor_identity_key),
        )):
            raise AccessError("FIRST_AUTHORIZATION_DECLARED_SCOPE_MISMATCH")
        if authorization["role_code"] != FIRST_AUTHORIZATION_ROLE_CODE:
            raise AccessError("FIRST_AUTHORIZATION_ROLE_CODE_REQUIRED")
        if (
            not isinstance(declaration_sha256, str)
            or len(declaration_sha256) != 64
            or any(character not in "0123456789abcdef" for character in declaration_sha256)
        ):
            raise ValidationError("FIRST_AUTHORIZATION_DECLARATION_DIGEST_INVALID")
        executor = self.env.ref(executor_identity_key, raise_if_not_found=False)
        beneficiary = self.env["res.users"].sudo().with_context(
            active_test=False
        ).browse(int(beneficiary_id or 0)).exists()
        company = self.env["res.company"].sudo().browse(int(company_id or 0)).exists()
        if not executor or not beneficiary or not company:
            raise ValidationError("FIRST_AUTHORIZATION_TARGET_INVALID")
        if (
            not beneficiary.active
            or beneficiary.share
            or beneficiary.id == executor.id
            or beneficiary.company_id != company
            or set(beneficiary.company_ids.ids) != {company.id}
        ):
            raise AccessError("FIRST_AUTHORIZATION_BENEFICIARY_INVALID")
        if (
            company.id not in beneficiary.company_ids.ids
            or set(executor.sudo().company_ids.ids) != {company.id}
        ):
            raise AccessError("FIRST_AUTHORIZATION_EXECUTOR_COMPANY_MISMATCH")
        data_space_provisioning.lock_customer_opening(self.env)
        params = self.env["ir.config_parameter"].sudo()
        if (
            params.get_param(data_space_provisioning.OPENING_INSTANCE_PARAM) or None
        ) != instance_generation or (params.get_param("database.uuid") or None) != database_uuid:
            raise AccessError("FIRST_AUTHORIZATION_DATABASE_INSTANCE_MISMATCH")
        roles = self.env["sc.business.role"].sudo().search([
            ("company_id", "=", company.id),
            ("code", "=", FIRST_AUTHORIZATION_ROLE_CODE),
            ("source_kind", "=", PRODUCT_DEFAULT_SOURCE),
        ])
        if len(roles) != 1:
            raise ValidationError("FIRST_AUTHORIZATION_DEFAULT_ROLE_NOT_UNIQUE")
        role = roles
        role._lock()
        role._reconcile_product_default_authority_for_assignment()
        role.invalidate_recordset(["current_version_id"])
        version = role.current_version_id
        if not version or version.state != "published" or version.source_digest != authorization["role_source_digest"]:
            raise ValidationError("FIRST_AUTHORIZATION_PUBLISHED_VERSION_REQUIRED")
        version._sc_enterprise_assignment_groups()
        binding = first_authorization_policy.validate_binding(
            opening_task_id=opening_task_id,
            instance_generation=instance_generation,
            database_uuid=database_uuid,
            tenant_key=str(
                params.get_param("sc.tenant.bound_tenant_key", "") or ""
            ),
            company_id=company.id,
            executor_id=executor.id,
            beneficiary_id=beneficiary.id,
            role_id=role.id,
            role_version_id=version.id,
        )
        key = first_authorization_policy.qualification_key(binding)
        existing = self.sudo().search([
            ("first_authorization_instance_generation", "=", instance_generation),
            ("first_authorization_task_id", "=", opening_task_id),
        ], limit=1)
        if existing:
            if (
                existing.first_authorization_key != key
                or existing.authority_source != AUTHORITY_SOURCE_VERIFIED_OPENING
                or existing.first_authorization_schema
                != first_authorization_policy.SCHEMA_VERSION_V2
                or existing.first_authorization_declaration_sha256 != declaration_sha256
                or existing.first_authorization_task_id != opening_task_id
                or existing.first_authorization_instance_generation != instance_generation
                or existing.first_authorization_database_uuid != database_uuid
                or existing.company_id != company
                or existing.first_authorization_executor_id != executor
                or existing.assignment_ids.user_id != beneficiary
                or existing.role_id != role
                or existing.target_version_id != version
            ):
                raise AccessError("FIRST_AUTHORIZATION_BINDING_CONFLICT")
            return existing
        assignment_existing = self.env["sc.user.role.assignment"].sudo().search([
            ("role_id", "=", role.id),
            ("user_id", "=", beneficiary.id),
        ], limit=1)
        if assignment_existing:
            raise UserError("FIRST_AUTHORIZATION_EXISTING_ASSIGNMENT")
        assignment = self.env["sc.user.role.assignment"].sudo().create({
            "role_id": role.id,
            "version_id": version.id,
            "user_id": beneficiary.id,
            "note": "Verified enterprise opening first authorization",
        })
        if assignment.version_id != version or role.current_version_id != version:
            raise UserError("FIRST_AUTHORIZATION_ROLE_VERSION_CHANGED")
        valid_until = datetime.strptime(
            authorization["valid_until_utc"],
            first_authorization_policy.UTC_TIMESTAMP,
        )
        change = super(BusinessRoleChange, self.sudo()).create({
            "name": _("%s：验证企业首次授权", role.name),
            "role_id": role.id,
            "operation": "grant",
            "assignment_ids": [(6, 0, [assignment.id])],
            "target_version_id": version.id,
            "authority_source": AUTHORITY_SOURCE_VERIFIED_OPENING,
            "first_authorization_key": key,
            "first_authorization_schema": first_authorization_policy.SCHEMA_VERSION_V2,
            "first_authorization_declaration_sha256": declaration_sha256,
            "first_authorization_task_id": opening_task_id,
            "first_authorization_role_digest": authorization["role_source_digest"],
            "first_authorization_instance_generation": instance_generation,
            "first_authorization_database_uuid": database_uuid,
            "first_authorization_executor_id": executor.id,
            "first_authorization_executor_key": executor_identity_key,
            "first_authorization_valid_until": valid_until,
        })
        super(UserRoleAssignment, assignment).write({
            "first_authorization_change_id": change.id,
        })
        change = change.with_env(self.env)
        change.action_preview()
        change.action_execute()
        return change.sudo()

    def _assert_managed_grant(self, *, assignment=None):
        self.ensure_one()
        if self.sudo().authority_source == AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT:
            return self._assert_supplement(assignment=assignment)
        if self.sudo().authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER:
            return self._assert_tenant_owner(assignment=assignment)
        return self._assert_first_authorization(assignment=assignment)

    @api.model
    def _read_tenant_owner_authority(self, declaration, consumption):
        """Recheck the platform proof before applying the already reviewed local batch."""
        scope = first_authorization_policy.validate_tenant_owner_authorization(declaration)
        first_authorization_policy.assert_signed_import_executor(self.env, scope["executor_identity_key"])
        if (
            not isinstance(consumption, dict)
            or consumption.get("status") != "consumed"
            or type(consumption.get("operation_id")) is not int or consumption["operation_id"] <= 0
            or consumption.get("operation") != scope["operation"]
            or consumption.get("authorization_id") != scope["authorization_id"]
            or consumption.get("subject_sha256") != first_authorization_policy.tenant_owner_subject(scope)
        ):
            raise AccessError("TENANT_OWNER_PLATFORM_CONSUMPTION_REQUIRED")
        readiness = consumption.get("readiness")
        if (
            not isinstance(readiness, dict)
            or readiness.get("review_state") not in ("validated", "not_required")
            or any(type(readiness.get(key)) is not int or readiness[key] <= 0
                   for key in ("approval_id", "batch_id", "assignment_id"))
            or (scope["operation"] == TENANT_OWNER_REVOKE_OPERATION and readiness["assignment_id"] != scope["assignment_id"])
        ):
            raise AccessError("TENANT_OWNER_PLATFORM_CONSUMPTION_REQUIRED")
        return self._tenant_owner_target(scope)

    @api.model
    def _tenant_owner_target(self, declaration):
        scope = first_authorization_policy.validate_tenant_owner_authorization(declaration)
        # A native reviewer resumes this check as the bound executor, without
        # the platform transport's transient maintenance credential.
        executor = self._supplement_executor(scope)
        if executor.id != self.env.uid:
            raise AccessError("TENANT_OWNER_EXECUTOR_MISMATCH")
        params = self.env["ir.config_parameter"].sudo()
        self.env.cr.execute("SELECT oid FROM pg_database WHERE datname = current_database()")
        if (
            self.env.cr.dbname != scope["database"]
            or str(self.env.cr.fetchone()[0]) != scope["database_oid"]
            or data_space_provisioning.environment_role(self.env) != "customer_production"
            or params.get_param("sc.tenant.bound_tenant_key") != scope["tenant_key"]
            or params.get_param("database.uuid") != scope["database_uuid"]
            or params.get_param(data_space_provisioning.OPENING_INSTANCE_PARAM) != scope["instance_generation"]
        ):
            raise AccessError("TENANT_OWNER_INSTANCE_MISMATCH")
        registration = self.env["sc.tenant.company.registration"].sudo().browse(scope["registration_id"]).exists()
        if (
            not registration or not registration.active or registration.data_purpose != "customer"
            or registration.tenant_key != scope["tenant_key"] or registration.company_id.id != scope["company_id"]
            or registration.company_id.is_platform_bootstrap_company
        ):
            raise AccessError("TENANT_OWNER_REGISTRATION_MISMATCH")
        beneficiary = self.env["res.users"].sudo().browse(scope["beneficiary_id"]).exists()
        revoking = scope["operation"] == TENANT_OWNER_REVOKE_OPERATION
        if not beneficiary or beneficiary.id == SUPERUSER_ID or beneficiary.share:
            raise AccessError("TENANT_OWNER_BENEFICIARY_INVALID")
        if not revoking and (
            not beneficiary.active
            or scope["company_id"] not in beneficiary._sc_tenant_owner_authorized_company_ids()
        ):
            raise AccessError("TENANT_OWNER_BENEFICIARY_INVALID")
        version = self.env["sc.business.role.version"].sudo().browse(scope["role_version_id"]).exists()
        if (
            not version or version.state != "published" or version.source_kind != PRODUCT_DEFAULT_SOURCE
            or version.source_key != scope["role_code"] or version.source_digest != scope["role_source_digest"]
            or version.company_scope_mode != "authorized_companies" or version.operation_strategy_scope != "all"
            or version.role_id.id != scope["role_id"] or version.role_id.company_id != registration.company_id
            or version.role_id.source_kind != PRODUCT_DEFAULT_SOURCE or version.role_id.source_key != scope["role_code"]
        ):
            raise AccessError("TENANT_OWNER_ROLE_VERSION_MISMATCH")
        role = version.role_id

        if revoking:
            assignment = self.env["sc.user.role.assignment"].sudo().browse(scope["assignment_id"]).exists()
            grant = self.env["sc.business.role.event"].sudo().search(
                [("assignment_id", "=", scope["assignment_id"]), ("action", "in", ["activate", "revoke", "migrate"])],
                order="id desc", limit=1,
            )
            if (
                not assignment or assignment.state != "active" or assignment.version_id != version
                or assignment.role_id != role or assignment.user_id != beneficiary
                or not grant or grant.action != "activate" or grant.id != scope["grant_event_id"]
                or (grant.details or {}).get("authority_source") != AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER
                or assignment._source() not in verified_sources(beneficiary.sc_group_authority_state)
            ):
                raise AccessError("TENANT_OWNER_GRANT_SOURCE_MISMATCH")
        else:
            if role.state != "enabled" or role.current_version_id != version:
                raise AccessError("TENANT_OWNER_ROLE_VERSION_MISMATCH")
            roots = self.env["res.groups"].sudo().browse(version._grant_roots())
            closure = roots | roots.trans_implied_ids
            owner_group = self.env.ref(TENANT_OWNER_GROUP, raise_if_not_found=False)
            config_group = self.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
            if (
                not owner_group or owner_group not in roots or config_group not in closure
                or closure & (_controlled_assignment_groups(self.env) - owner_group)
            ):
                raise AccessError("TENANT_OWNER_ROLE_GROUPS_MISMATCH")
            assignment = self.env["sc.user.role.assignment"].sudo().search(
                [("role_id", "=", role.id), ("user_id", "=", beneficiary.id)], limit=1,
            )
        return scope, version, beneficiary, assignment

    @api.model
    def _tenant_owner_operator(self, scope):
        # Only the governed shell may forward a platform decision. The native
        # batch itself runs as the declared, scoped operator.
        if self.env.uid != SUPERUSER_ID or not self.env.su:
            raise AccessError("TENANT_OWNER_TRANSPORT_REQUIRED")
        executor = self.env.ref(scope["executor_identity_key"], raise_if_not_found=False)
        if not executor or executor._name != "res.users":
            raise AccessError("TENANT_OWNER_EXECUTOR_MISMATCH")
        actor = self.with_user(executor).with_context(allowed_company_ids=[scope["company_id"]])
        first_authorization_policy.assert_signed_import_executor(actor.env, scope["executor_identity_key"])
        return actor

    @api.model
    def _prepare_tenant_owner(self, declaration, approval):
        scope = first_authorization_policy.validate_tenant_owner_authorization(declaration)
        actor = self._tenant_owner_operator(scope)
        if (
            not isinstance(approval, dict) or approval.get("state") != "approved"
            or type(approval.get("access_id")) is not int or approval["access_id"] <= 0
            or approval.get("tenant_key") != scope["tenant_key"] or approval.get("db_name") != scope["database"]
            or approval.get("authorized_operations") != [scope["operation"]]
            or approval.get("operator_identity_key") != scope["executor_identity_key"]
            or approval.get("subject_checksum") != first_authorization_policy.tenant_owner_subject(scope)
        ):
            raise AccessError("TENANT_OWNER_PLATFORM_APPROVAL_REQUIRED")
        data_space_provisioning.lock_customer_opening(self.env)
        key = f'tenant_owner:{scope["authorization_id"]}'
        existing = self.sudo().search([("first_authorization_key", "=", key)], limit=1)
        if existing:
            if (
                existing.tenant_owner_declaration != scope
                or existing.tenant_owner_approval_id != approval["access_id"]
            ):
                raise AccessError("TENANT_OWNER_BATCH_MISMATCH")
            if existing.state == "done":
                return existing._tenant_owner_result()
            return existing.with_env(actor.env)._tenant_owner_result()

        scope, version, beneficiary, assignment = actor._tenant_owner_target(scope)
        role = version.role_id
        revoking = scope["operation"] == TENANT_OWNER_REVOKE_OPERATION
        if not revoking and assignment.state == "active":
            raise UserError("TENANT_OWNER_ALREADY_ACTIVE")
        if not assignment:
            assignments = actor.env["sc.user.role.assignment"].sudo()
            assignment = super(UserRoleAssignment, assignments).create({
                "role_id": role.id, "user_id": beneficiary.id, "version_id": version.id,
            })
        batch = super(BusinessRoleChange, actor.sudo()).create({
            "name": _("移除老板角色") if revoking else _("授予老板角色"),
            "role_id": role.id, "target_version_id": version.id,
            "assignment_ids": [(6, 0, assignment.ids)],
            "operation": "revoke" if revoking else "grant",
            "authority_source": AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER,
            "tenant_owner_declaration": scope, "tenant_owner_approval_id": approval["access_id"],
            "first_authorization_key": key, "first_authorization_executor_id": actor.env.uid,
        }).with_env(actor.env)
        batch.action_preview()
        batch.sudo()._start_grant_review()
        return batch._tenant_owner_result()

    def _assert_tenant_owner(self, *, assignment=None):
        self = self.sudo()
        self.ensure_one()
        if (
            self.authority_source != AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER
            or self.state not in ("draft", "preview") or not self.tenant_owner_approval_id
            or self.first_authorization_executor_id.id != self.env.uid
        ):
            raise AccessError("TENANT_OWNER_BATCH_MISMATCH")
        scope, version, beneficiary, resolved = self._tenant_owner_target(self.tenant_owner_declaration)
        revoking = scope["operation"] == TENANT_OWNER_REVOKE_OPERATION
        if (
            self.operation != ("revoke" if revoking else "grant") or self.target_version_id != version
            or self.role_id != version.role_id or self.assignment_ids != resolved
            or (assignment is not None and assignment.sudo() != resolved)
            or resolved.user_id != beneficiary or resolved.state not in (("active",) if revoking else ("draft", "revoked"))
        ):
            raise AccessError("TENANT_OWNER_BATCH_MISMATCH")

    def _tenant_owner_readiness(self):
        self.ensure_one()
        self._assert_tenant_owner()
        if self.state != "preview":
            return None
        if self.review_ids:
            if self.validation_status != "validated":
                return None
        elif self.env["sc.approval.policy"].is_approval_required(self._name, company=self.company_id):
            return None
        reviews, _text = self._review_facts()
        return {
            "approval_id": self.tenant_owner_approval_id, "batch_id": self.id,
            "assignment_id": self.assignment_ids.id,
            "review_state": "validated" if reviews else "not_required",
            "review_sha256": hashlib.sha256(json.dumps(reviews, sort_keys=True).encode()).hexdigest(),
        }

    def _tenant_owner_result(self):
        self = self.sudo()
        self.ensure_one()
        event_id = None
        if self.state == "done":
            events = self.env["sc.business.role.event"].sudo().search([
                ("assignment_id", "=", self.assignment_ids.id),
                ("version_id", "=", self.target_version_id.id),
                ("action", "=", "activate" if self.operation == "grant" else "revoke"),
            ]).filtered(lambda event: (event.details or {}).get("batch_id") == self.id
                        and (event.details or {}).get("authority_source") == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER)
            if len(events) != 1:
                raise AccessError("TENANT_OWNER_AUTHORITY_EVENT_MISMATCH")
            event_id = events.id
        return {
            "batch_id": self.id, "batch_state": self.state, "assignment_id": self.assignment_ids.id,
            "assignment_state": self.assignment_ids.state,
            "approval_status": self.validation_status,
            "consumption_id": self.tenant_owner_consumption_id or None,
            "authority_event_id": event_id,
            "readiness": self._tenant_owner_readiness() if self.state == "preview" else None,
        }

    @api.model
    def _finalize_tenant_owner(self, declaration, consumption):
        scope = first_authorization_policy.validate_tenant_owner_authorization(declaration)
        actor = self._tenant_owner_operator(scope)
        data_space_provisioning.lock_customer_opening(self.env)
        batch = self.sudo().search([("first_authorization_key", "=", f'tenant_owner:{scope["authorization_id"]}')], limit=1)
        if not batch or batch.tenant_owner_declaration != scope:
            raise AccessError("TENANT_OWNER_BATCH_MISMATCH")
        if batch.state == "done":
            if (
                not isinstance(consumption, dict)
                or consumption.get("operation_id") != batch.tenant_owner_consumption_id
                or consumption.get("subject_sha256") != first_authorization_policy.tenant_owner_subject(scope)
            ):
                raise AccessError("TENANT_OWNER_PLATFORM_CONSUMPTION_REQUIRED")
            return batch._tenant_owner_result()
        batch = batch.with_env(actor.env)
        batch._execute_confirmed(tenant_owner_consumption=consumption)
        return batch._tenant_owner_result()

    @api.model
    def _supplement_target(self, declaration, *, lock=True, historical=False):
        """Check physical identity and the exact published product assignment."""
        params = self.env["ir.config_parameter"].sudo()
        self.env.cr.execute("SELECT oid FROM pg_database WHERE datname = current_database()")
        oid = str(self.env.cr.fetchone()[0])
        if (
            data_space_provisioning.environment_role(self.env) != "customer_production"
            or params.get_param("sc.tenant.bound_tenant_key") != declaration["tenant_key"]
            or params.get_param(data_space_provisioning.OPENING_INSTANCE_PARAM) != declaration["instance_generation"]
            or params.get_param("database.uuid") != declaration["database_uuid"]
            or oid != declaration["database_oid"]
        ):
            raise AccessError("ROLE_SUPPLEMENT_INSTANCE_MISMATCH")
        company_id = declaration["company_id"]
        registration = self.env["sc.tenant.company.registration"].sudo().browse(
            declaration["registration_id"]
        ).exists()
        if (
            not registration or not registration.active or registration.data_purpose != "customer"
            or registration.tenant_key != declaration["tenant_key"] or registration.company_id.id != company_id
        ):
            raise AccessError("ROLE_SUPPLEMENT_REGISTRATION_MISMATCH")
        target = self.env["sc.user.role.assignment"].sudo().browse(declaration["assignment_id"]).exists()
        if not target:
            raise AccessError("ROLE_SUPPLEMENT_ASSIGNMENT_MISMATCH")
        role = target.role_id
        if lock:
            role._lock()
            self.env.cr.execute("SELECT id FROM sc_user_role_assignment WHERE id = %s FOR UPDATE", (target.id,))
            target.invalidate_recordset()
        if (
            role != target.role_id or role.code != SUPPLEMENT_ROLE_CODE
            or declaration["role_code"] != role.code or role.company_id.id != company_id
            or role.source_kind != PRODUCT_DEFAULT_SOURCE
            or target.user_id.id != declaration["beneficiary_id"]
            or not target.user_id.active or target.user_id.share
            or target.user_id.company_id.id != company_id or set(target.user_id.company_ids.ids) != {company_id}
        ):
            raise AccessError("ROLE_SUPPLEMENT_TARGET_MISMATCH")
        if not historical:
            if (
                target.version_id.id != declaration["role_version_id"]
                or role.current_version_id != target.version_id
                or target.version_id.source_digest != declaration["role_source_digest"]
            ):
                raise AccessError("ROLE_SUPPLEMENT_TARGET_MISMATCH")
            target._check_target(target.version_id)
        return target

    def _assert_supplement(self, *, assignment=None):
        self = self.sudo()
        self.ensure_one()
        if (
            self.authority_source != AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT or self.operation != "grant"
            or self.publication_version_id or self.state not in ("draft", "preview")
            or self.validation_status == "rejected" or self.queue_state != "none"
        ):
            raise AccessError("ROLE_SUPPLEMENT_TASK_NOT_ACTIVE")
        declaration = first_authorization_policy.validate_supplement(self.supplement_declaration)
        key_digest = (self.supplement_platform_approval or {}).get("public_key_sha256")
        self._supplement_origin(key_digest, first_authorization_policy.supplement_subject(declaration, key_digest))
        executor = self.first_authorization_executor_id
        if (
            self.supplement_authorization_id != declaration["authorization_id"]
            or executor.id != self.env.uid or (self.preview_by and self.preview_by != executor)
            or self._supplement_executor(declaration) != executor
        ):
            raise AccessError("ROLE_SUPPLEMENT_EXECUTOR_MISMATCH")
        target = self._supplement_target(declaration)
        if (
            self.assignment_ids != target or (assignment is not None and assignment.sudo() != target)
            or self.role_id != target.role_id or self.target_version_id != target.version_id
            or target.state != "draft"
        ):
            raise AccessError("ROLE_SUPPLEMENT_ASSIGNMENT_MISMATCH")

    @api.model
    def _supplement_executor(self, declaration):
        report = tenant_payload_operator.assert_import_operator(
            self.env, identity_xmlid=declaration["executor_identity_key"],
        )["operator"]
        executor = self.env["res.users"].sudo().browse(report["id"])
        if (
            executor.id == SUPERUSER_ID or not executor.active or executor.share or not report["is_importer"]
            or report["has_native_api_keys"] or report["company_ids"] != [declaration["company_id"]]
            or executor.has_group("smart_construction_core.group_sc_cap_business_config_admin")
            or declaration["company_id"] not in executor._sc_authorized_company_ids()
            or declaration["beneficiary_id"] == executor.id
        ):
            raise AccessError("ROLE_SUPPLEMENT_EXECUTOR_MISMATCH")
        return executor

    def _managed_grant_excluded_reviewers(self):
        self = self.sudo()
        reviewers = self.first_authorization_executor_id
        if self.authority_source in (AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT, AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER):
            reviewers |= self.assignment_ids.user_id
        return reviewers

    @api.model
    def _read_role_supplement(self, declaration, *, lock=False):
        executor = self._supplement_executor(declaration)
        if self.env.uid != executor.id:
            raise AccessError("ROLE_SUPPLEMENT_EXECUTOR_MISMATCH")
        existing = self.sudo().search([
            ("supplement_authorization_id", "=", declaration["authorization_id"]),
        ])
        if existing and lock:
            self.env.cr.execute("SELECT id FROM sc_business_role_change WHERE id = %s FOR UPDATE", (existing.id,))
            existing.invalidate_recordset()
        target = self._supplement_target(declaration, lock=lock, historical=bool(existing))
        if existing:
            if (
                existing.supplement_declaration != declaration
                or existing.first_authorization_executor_id != executor
                or existing.assignment_ids != target
                or existing.target_version_id.id != declaration["role_version_id"]
                or existing.target_version_id.source_digest != declaration["role_source_digest"]
            ):
                raise AccessError("ROLE_SUPPLEMENT_DECLARATION_CONFLICT")
        else:
            if target.state != "draft" or target.first_authorization_change_id or target._submitted_grant_changes():
                raise UserError("ROLE_SUPPLEMENT_DRAFT_UNAVAILABLE")
        return existing, target

    def _supplement_effectiveness(self):
        self.ensure_one()
        assignment = self.assignment_ids.ensure_one()
        events = self.env["sc.business.role.event"].sudo()
        history = events.search([
            ("assignment_id", "=", assignment.id), ("action", "in", ["activate", "revoke", "migrate"]),
        ], order="id desc")
        historical = history.filtered(
            lambda event: event.action == "activate" and (event.details or {}).get("batch_id") == self.id
        )[:1]
        current = history[:1]
        source = assignment._source()
        current_active = (
            assignment.state == "active" and current.action in ("activate", "migrate")
            and current.version_id == assignment.version_id
            and source in verified_sources(assignment.user_id.sudo().sc_group_authority_state)
        )
        return {
            "historical_activation_event_id": historical.id or None,
            "last_lifecycle_event_id": current.id or None,
            "last_lifecycle_action": current.action or None,
            "current_authority_event_id": current.id if current_active else None,
            "current_authority_batch_id": (current.details or {}).get("batch_id") if current_active else None,
            "current_authority_source": (current.details or {}).get("authority_source") if current_active else None,
            "current_assignment_source": source if current_active else None,
            "supplement_effective": bool(current_active and historical and current == historical),
        }

    @api.model
    def _create_role_supplement(self, declaration, *, key_digest, active_approval_ids):
        """Prepare the draft and native approval without applying the role."""
        declaration = first_authorization_policy.validate_supplement(declaration)
        executor = first_authorization_policy.assert_signed_import_executor(
            self.env, declaration["executor_identity_key"],
        )["operator"]
        data_space_provisioning.lock_customer_opening(self.env)
        existing, target = self._read_role_supplement(declaration, lock=True)
        subject = first_authorization_policy.supplement_subject(declaration, key_digest)
        if existing:
            origin = existing._supplement_origin(key_digest, subject)
            if (
                existing.state == "preview" and not existing.review_ids
                and origin["approval_id"] in active_approval_ids
            ):
                started = existing.with_env(self.env).sudo()._start_grant_review()
                return existing, started
            return existing, False
        if not active_approval_ids:
            raise AccessError("ROLE_SUPPLEMENT_ACTIVE_PLATFORM_APPROVAL_REQUIRED")
        origin = {
            "approval_id": active_approval_ids[0], "subject_sha256": subject, "public_key_sha256": key_digest,
        }
        batch = super(BusinessRoleChange, self.sudo()).create({
            "name": _("%s：受管历史授权补办", target.role_id.name),
            "role_id": target.role_id.id,
            "operation": "grant",
            "assignment_ids": [(6, 0, target.ids)],
            "target_version_id": target.version_id.id,
            "authority_source": AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT,
            "supplement_authorization_id": declaration["authorization_id"],
            "supplement_declaration": declaration,
            "supplement_platform_approval": origin,
            "first_authorization_executor_id": executor["id"],
        })
        batch = batch.with_env(self.env)
        batch.action_preview()
        batch.sudo()._start_grant_review()
        return batch.sudo(), True

    def _supplement_readiness(self):
        """Witness the exact native decision before requesting platform consumption."""
        self = self.sudo()
        self.ensure_one()
        if self.authority_source != AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT or self.state != "preview":
            return None
        if self.review_ids:
            if self.validation_status != "validated":
                return None
        elif self.env["sc.approval.policy"].is_approval_required(self._name, company=self.company_id):
            return None
        declaration = self.supplement_declaration
        origin = self.supplement_platform_approval
        reviews, _text = self._review_facts()
        return {
            "approval_id": origin["approval_id"], "subject_sha256": origin["subject_sha256"],
            "authorization_id": declaration["authorization_id"], "batch_id": self.id,
            "assignment_id": self.assignment_ids.id,
            "instance_generation": declaration["instance_generation"],
            "database_uuid": declaration["database_uuid"],
            "review_state": "validated" if reviews else "not_required",
            "review_sha256": hashlib.sha256(json.dumps(reviews, sort_keys=True).encode()).hexdigest(),
        }

    @api.model
    def _finalize_role_supplement(self, declaration, *, key_digest, consumption):
        first_authorization_policy.validate_supplement(declaration)
        first_authorization_policy.assert_signed_import_executor(self.env, declaration["executor_identity_key"])
        data_space_provisioning.lock_customer_opening(self.env)
        batch, _target = self._read_role_supplement(declaration, lock=True)
        if not batch:
            raise AccessError("ROLE_SUPPLEMENT_BATCH_REQUIRED")
        batch._supplement_origin(key_digest, first_authorization_policy.supplement_subject(declaration, key_digest))
        if batch.state != "preview":
            return batch, False
        batch.with_env(self.env)._execute_confirmed(supplement_consumption=consumption)
        return batch, True

    def _supplement_origin(self, key_digest, subject):
        self.ensure_one()
        origin = self.sudo().supplement_platform_approval
        if (
            not isinstance(origin, dict) or type(origin.get("approval_id")) is not int
            or origin["approval_id"] <= 0 or origin.get("subject_sha256") != subject
            or origin.get("public_key_sha256") != key_digest
        ):
            raise AccessError("ROLE_SUPPLEMENT_PLATFORM_APPROVAL_BINDING_MISMATCH")
        return origin

    def _check_execution_management(self):
        guarded = self.sudo()
        if guarded.filtered(lambda change: change.authority_source in MANAGED_GRANT_SOURCES):
            if len(guarded) != 1:
                raise AccessError("FIRST_AUTHORIZATION_CHANGE_SINGLETON_REQUIRED")
            data_space_provisioning.lock_customer_opening(self.env)
            if guarded.ids:
                guarded.env.cr.execute(
                    "SELECT id FROM sc_business_role_change WHERE id = %s FOR UPDATE",
                    (guarded.id,),
                )
                guarded.invalidate_recordset()
            guarded._assert_managed_grant()
            return
        self._check_management()

    def _check_management(self):
        _admin(self.env)
        self.check_access_rights('write')
        self.check_access_rule('write')
        if self.ids:
            self.env.cr.execute('SELECT id FROM sc_business_role_change WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (self.ids,))
            self.invalidate_recordset()
        self.role_id._check_management()

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'name', 'role_id', 'operation', 'assignment_ids'})
        _admin(self.env)
        for vals in vals_list:
            if set(vals) - {'name', 'role_id', 'operation', 'assignment_ids'}:
                raise AccessError(_('预览、确认及执行结果不能由导入或客户端指定。'))
            role = self.env['sc.business.role'].browse(vals.get('role_id')).exists()
            role.ensure_one()
            role._check_management()
        result = super().create([
            dict(values, authority_source=AUTHORITY_SOURCE_ENTERPRISE_ADMIN)
            for values in vals_list
        ])
        result._validate_selection()
        return result

    def write(self, vals):
        self._check_management()
        if any(row.authority_source in MANAGED_GRANT_SOURCES for row in self):
            raise AccessError("FIRST_AUTHORIZATION_IMMUTABLE")
        editable = {'name', 'assignment_ids', 'publication_scope'}
        if (
            any(batch.state != 'draft' for batch in self)
            or set(vals) - editable
            or ('publication_scope' in vals and any(not batch.publication_version_id for batch in self))
        ):
            raise AccessError(_('已预览的调整依据不可修改；请新建调整批次。'))
        result = super().write(vals)
        self._validate_selection()
        return result

    def unlink(self):
        self._check_management()
        if any(row.authority_source in MANAGED_GRANT_SOURCES for row in self):
            raise AccessError("FIRST_AUTHORIZATION_IMMUTABLE")
        if any(batch.state != 'draft' for batch in self):
            raise AccessError(_('已预览或执行的调整记录必须保留。'))
        return super().unlink()

    def _validate_selection(self):
        for batch in self:
            if batch.sudo().authority_source in MANAGED_GRANT_SOURCES:
                batch = batch.sudo()
            if batch.publication_version_id and not batch.publication_scope:
                raise ValidationError(_('请选择本次业务权限变更的生效范围。'))
            assignments = batch.assignment_ids
            if batch.authority_source in MANAGED_GRANT_SOURCES:
                batch._assert_managed_grant()
            else:
                assignments.check_access_rights('read')
                assignments.check_access_rule('read')
            if not batch.publication_version_id and len(assignments) > CHANGE_BATCH_LIMIT:
                raise UserError(_('每批最多处理 %s 人，请分批办理。') % CHANGE_BATCH_LIMIT)
            if any(a.role_id != batch.role_id for a in assignments):
                raise ValidationError(_('本批用户授权必须属于同一个企业角色。'))

    def _bind_publication(self, version):
        self.ensure_one()
        if self.publication_version_id or self.state != 'draft' or self.operation != 'migrate':
            raise UserError(_('业务权限变更的来源无效。'))
        if version != self.role_id.draft_version_id or version.state != 'draft':
            raise UserError(_('角色职责已变化，请重新打开保存确认。'))
        before = self.role_id.current_version_id.sudo().authority_snapshot or {}
        after = version._resolve_authority()
        super(BusinessRoleChange, self.sudo()).write({
            'publication_version_id': version.id,
            'publication_scope': 'all',
            'impact_text': '\n'.join(self._publication_differences(before, after)),
        })

    def _publication_assignments(self):
        self.ensure_one()
        Assignment = self.env['sc.user.role.assignment']
        if self.publication_scope == 'future':
            return Assignment
        if self.publication_scope == 'selected':
            return self.assignment_ids
        return Assignment.search([
            ('role_id', '=', self.role_id.id), ('state', '=', 'active'),
        ])

    def _closure(self, roots):
        groups = self.env['res.groups'].sudo().browse(sorted(roots)).exists()
        if set(groups.ids) != set(roots):
            raise UserError(_('授权引用的原生业务依据已变化，请重新核对。'))
        return set((groups | groups.trans_implied_ids).ids)

    def _model_permissions(self, groups):
        rows = self.env['ir.model.access'].sudo().search([
            ('active', '=', True), '|', ('group_id', '=', False), ('group_id', 'in', sorted(groups)),
        ])
        result = {}
        for row in rows:
            ops = result.setdefault(row.model_id.model, set())
            for name in ('read', 'create', 'write', 'unlink'):
                if row['perm_' + name]:
                    ops.add(name)
        return {key: sorted(ops) for key, ops in sorted(result.items()) if ops}

    def _plan(self, *, historical_users=None):
        self.ensure_one()
        self._validate_selection()
        is_managed_grant = self.sudo().authority_source in MANAGED_GRANT_SOURCES
        if is_managed_grant:
            self = self.sudo()
        tenant_owner = self.authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER
        publication = self.publication_version_id
        assignments = (self._publication_assignments() if publication else self.assignment_ids).sorted('user_id')
        if not assignments and (not publication or self.publication_scope == 'selected'):
            raise UserError(_('请明确选择本次需要调整的用户授权。'))
        if assignments:
            if is_managed_grant:
                self._assert_managed_grant(assignment=assignments)
            else:
                assignments._check_management()
            assignments.user_id._sc_lock_group_authority()
        if self.authority_source in MANAGED_GRANT_SOURCES:
            self._assert_managed_grant()
            target = (self.env['sc.business.role.version']
                      if tenant_owner and self.operation == 'revoke' else self.target_version_id)
        else:
            target = (
                self.role_id.current_version_id if self.operation in ('grant', 'migrate')
                else self.env['sc.business.role.version']
            )
        if publication:
            if publication != self.role_id.draft_version_id or publication.state != 'draft':
                raise UserError(_('角色职责已变化，请重新打开保存确认。'))
            publication._check_edit()
            target = publication
            mapping = target._resolve_authority()
            target._sc_enterprise_assignment_groups(preview_roots=mapping['roots'])
        else:
            if self.operation == 'migrate' and not target:
                raise UserError(_('角色尚未发布可用的业务授权方案。'))
            mapping = deepcopy(target.sudo().authority_snapshot) if target else None
        result = []
        for assignment in assignments:
            if self.operation == 'grant':
                if assignment.state == 'active':
                    raise UserError(_('该用户已获得此角色授权。'))
                if not tenant_owner:
                    assignment._check_target(target)
            elif assignment.state != 'active':
                raise UserError(_('预览只接受当前有效的用户授权。'))
            user = assignment.user_id
            if self.operation == 'migrate':
                assignment._check_target()
                if assignment.version_id == target:
                    raise UserError(_('所选用户已采用当前角色职责，无需重复调整。'))
            target_roots = []
            if publication:
                target_roots = mapping['roots']
            elif target:
                if not tenant_owner:
                    target._sc_enterprise_assignment_groups()
                target_roots = target._grant_roots()
            try:
                user._sc_recover_exact_recorded_sources(lock=False)
                roots = user._sc_explicit_group_roots()
                sources = verified_sources(user.sudo().sc_group_authority_state)
                present = assignment._source() in sources
                if present == (self.operation == 'grant'):
                    raise GroupAuthorityGap('GROUP_AUTHORITY_ASSIGNMENT_SOURCE_MISMATCH')
            except GroupAuthorityGap as error:
                raise UserError(_('授权来源未确认，不能预览或执行：%s') % error) from error
            before_snapshot = user._sc_authority_review_snapshot()
            if tenant_owner:
                before_snapshot["tenant_owner_company_authority"] = (
                    user.sudo().sc_tenant_owner_company_authority or None
                )
            prior_versions = {}
            enforced_before_scope = None
            if historical_users and user.id in historical_users:
                before_snapshot, prior_versions = historical_users[user.id]
                enforced_before_scope = user._sc_has_enforced_role_scope(
                    excluded_assignment_ids=prior_versions,
                    group_ids=before_snapshot['groups'],
                )
                sources = verified_sources(before_snapshot['state'])
                roots = source_union(sources)
                before_groups = self.env['res.groups'].sudo().browse(sorted(self._closure(roots)))
                if (
                    sorted(before_groups.ids) != before_snapshot['groups']
                    or [[group.id, sorted(group.implied_ids.ids)] for group in before_groups] != before_snapshot['graph']
                ):
                    raise UserError(_('预览后权限组关系发生变化，请新建预览。'))
            new_sources = replace_source(sources, assignment._source(), [])
            if target:
                new_key = assignment._source(target)
                new_sources = replace_source(new_sources, new_key, target_roots)
            after_groups = self._closure(source_union(new_sources))
            after_company_ids = (
                user._sc_company_ids_after_tenant_owner_change(
                    after_groups, tenant_key=self.tenant_owner_declaration["tenant_key"],
                )
                if tenant_owner else None
            )
            scope_overrides = {**prior_versions, assignment.id: target}
            before_scope = user._sc_business_role_effective_scope(
                prior_versions, enforced=enforced_before_scope,
            )
            after_scope = user._sc_business_role_effective_scope(
                scope_overrides, licensed_company_ids=after_company_ids,
            )
            before_company_strategies = before_scope['company_operation_strategies']
            after_company_strategies = after_scope['company_operation_strategies']
            def model_scope_pairs(scope):
                return {
                    (model, mode, company, strategy)
                    for model, modes in scope['model_operation_scopes'].items()
                    for mode, pairs in modes.items()
                    for company, strategy in pairs
                }

            before_pairs = model_scope_pairs(before_scope)
            after_pairs = model_scope_pairs(after_scope)
            scope_delta = {
                'model_operation_scopes_added': [list(pair) for pair in sorted(after_pairs - before_pairs)],
                'model_operation_scopes_removed': [list(pair) for pair in sorted(before_pairs - after_pairs)],
                'company_ids_added': sorted(
                    set(after_scope['company_ids'])
                    - set(before_scope['company_ids'])
                ),
                'company_ids_removed': sorted(
                    set(before_scope['company_ids'])
                    - set(after_scope['company_ids'])
                ),
                'operation_strategies_added': sorted(
                    set(after_scope['operation_strategies'])
                    - set(before_scope['operation_strategies'])
                ),
                'operation_strategies_removed': sorted(
                    set(before_scope['operation_strategies'])
                    - set(after_scope['operation_strategies'])
                ),
                'company_operation_strategies_added': {
                    company_id: sorted(
                        set(after_company_strategies.get(company_id, []))
                        - set(before_company_strategies.get(company_id, []))
                    )
                    for company_id in sorted(
                        set(before_company_strategies)
                        | set(after_company_strategies),
                        key=int,
                    )
                    if (
                        set(after_company_strategies.get(company_id, []))
                        - set(before_company_strategies.get(company_id, []))
                    )
                },
            }
            target_snapshot = mapping or {}
            before_version_snapshot = (
                assignment.version_id.sudo().authority_snapshot or {}
                if self.operation != 'grant'
                else {}
            )
            added_capabilities, removed_capabilities = self._capability_delta(
                before_version_snapshot, target_snapshot,
            )
            amount_delta = self._amount_access_delta(before_version_snapshot, target_snapshot)
            before = self._model_permissions(self._closure(roots))
            after = self._model_permissions(after_groups)
            delta = []
            for model in sorted(set(before) | set(after)):
                added = sorted(set(after.get(model, [])) - set(before.get(model, [])))
                removed = sorted(set(before.get(model, [])) - set(after.get(model, [])))
                if added or removed:
                    delta.append({'model': model, 'added': added, 'removed': removed})
            result.append({
                'assignment_id': assignment.id, 'user_id': user.id,
                'from_version': assignment.version_id.id, 'to_version': target.id or False,
                'before': before_snapshot,
                'after_sources': {key: sorted(values) for key, values in new_sources.items()},
                'target_mapping': mapping,
                'before_model_permissions': before, 'after_model_permissions': after,
                'model_permission_delta': delta,
                'before_data_scope': before_scope,
                'after_data_scope': after_scope,
                'data_scope_delta': scope_delta,
                'before_business_facts': before_version_snapshot.get('capability_group_facts') or {},
                'after_business_facts': target_snapshot.get('capability_group_facts') or {},
                'removed_capabilities': removed_capabilities,
                'added_capabilities': added_capabilities,
                **({'amount_access_delta': amount_delta} if any(amount_delta.values()) else {}),
            })
            if user == self.env.user:
                if self.operation == 'grant':
                    raise AccessError(
                        _('不能通过普通企业角色分配向本人增加业务授权。')
                    )
                added_permissions = any(
                    delta_row.get('added')
                    for delta_row in delta
                )
                scope_added = (
                    scope_delta['company_ids_added']
                    or scope_delta['operation_strategies_added']
                    or scope_delta['company_operation_strategies_added']
                    or scope_delta['model_operation_scopes_added']
                )
                if (
                    added_permissions
                    or result[-1]['added_capabilities']
                    or amount_delta['added']
                    or scope_added
                ):
                    raise AccessError(
                        _('角色调整会使本人获得新增权限或数据范围，必须由其他授权人独立办理。')
                    )
        plan = {'role_id': self.role_id.id, 'operation': self.operation, 'target': target.id or False,
                'mapping': mapping, 'users': result}
        if publication:
            plan.update(publication_scope=self.publication_scope, role_previous_version=self.role_id.current_version_id.id or False)
        return plan

    def _retained_capability_sources(self, row):
        sources = {}
        assignment_prefix = 'business_role_assignment:%s:' % row['assignment_id']
        for source, roots in row['after_sources'].items():
            if source.startswith(assignment_prefix):
                label = _('本角色的其他业务权限')
            elif source.startswith('business_role_assignment:'):
                label = _('其他企业角色')
            else:
                label = _('独立授权')
            sources.setdefault(label, set()).update(self._closure(roots))
        for xmlid in row['removed_capabilities']:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                retained_by = [label for label, groups in sources.items() if group.id in groups]
                if retained_by:
                    yield _('%(permission)s（来源：%(sources)s）',
                            permission=row['before_business_facts'][xmlid]['label'],
                            sources='、'.join(sorted(retained_by)))

    def _capability_delta(self, before, after):
        # Handling entries describe where work is done. The same business
        # permission can be represented by those entries or by explicit groups.
        previous = _editable_capabilities(self.env, before)
        proposed = _editable_capabilities(self.env, after)
        return sorted(proposed - previous), sorted(previous - proposed)

    def _capability_change_lines(self, before, after, added, removed):
        return [
            _('角色职责新增：%s') % ('、'.join(after.get(key, {}).get('label') or key for key in added) or _('无')),
            _('角色职责移除：%s') % ('、'.join(before.get(key, {}).get('label') or key for key in removed) or _('无')),
        ]

    @staticmethod
    def _amount_access_delta(before, after):
        previous = set(before.get('project_amount_access') or ())
        proposed = set(after.get('project_amount_access') or ())
        return {'added': sorted(proposed - previous), 'removed': sorted(previous - proposed)}

    @staticmethod
    def _amount_access_change_lines(delta):
        return [
            text % '、'.join(_(AMOUNT_ACCESS_LABELS[key]) for key in delta.get(direction, ())
                             if key in AMOUNT_ACCESS_LABELS)
            for direction, text in (
                ('added', _('角色金额权限新增：%s')),
                ('removed', _('角色金额权限移除：%s')),
            )
            if delta.get(direction)
        ]

    def _publication_differences(self, before, after):
        scope_labels = dict(COMPANY_SCOPE_MODES)
        strategy_labels = dict(OPERATION_STRATEGY_SCOPES)
        added, removed = self._capability_delta(before, after)
        lines = self._capability_change_lines(
            before.get('capability_group_facts') or {}, after.get('capability_group_facts') or {}, added, removed,
        )
        lines.extend(self._amount_access_change_lines(self._amount_access_delta(before, after)))
        scope_values = {
            'role_company': {_('角色所属公司')},
            'authorized_companies': {_('角色所属公司'), _('其他已授权公司')},
        }
        strategy_values = {
            'direct': {_('公司直营')},
            'joint': {_('联营项目')},
            'all': {_('公司直营'), _('联营项目')},
        }
        return lines + [
            self._scope_transition(_('角色公司范围'), 'company_scope_mode', before, after, scope_labels, scope_values),
            self._scope_transition(_('角色经营方式范围'), 'operation_strategy_scope', before, after, strategy_labels, strategy_values),
        ]

    def _scope_transition(self, label, key, before, after, labels, values):
        previous, proposed = before.get(key), after.get(key)
        before_values = values.get(previous, set())
        after_values = values.get(proposed, set())
        return _('%(label)s：%(previous)s → %(proposed)s（新增：%(added)s，移除：%(removed)s）',
                 label=label, previous=_(labels[previous]) if previous in labels else _('未配置'),
                 proposed=_(labels[proposed]) if proposed in labels else _('未配置'),
                 added='、'.join(sorted(after_values - before_values)) or _('无'),
                 removed='、'.join(sorted(before_values - after_values)) or _('无'))

    def _impact_text(self, plan):
        labels = {'read': _('查看'), 'create': _('新建'), 'write': _('修改'), 'unlink': _('删除')}
        strategy_labels = {
            'direct': _('仅公司直营'), 'joint': _('仅联营项目'), 'all': _('直营与联营'),
            'company_without_project': _('无项目的公司级记录'),
        }
        model_labels = {m.model: m.name for m in self.env['ir.model'].sudo().search([])}
        company_labels = {
            company.id: company.name
            for company in self.env['res.company'].sudo().search([])
        }
        lines = []
        if self.publication_version_id:
            previous = self.env['sc.business.role.version'].sudo().browse(plan['role_previous_version'])
            lines.extend(self._publication_differences(previous.authority_snapshot or {}, plan['mapping']))
            scope_label = dict(self._fields['publication_scope']._description_selection(self.env))[plan['publication_scope']]
            lines.append(_('生效范围：%s') % scope_label)
        lines.append(_('受影响的现有人员：%s 人') % len(plan['users']))
        if plan['users']:
            lines.extend([_('以下变化已合并该用户的其他角色及独立授权。'),
                          _('可办理范围仍以公司、项目及业务约束为准。')])
        for row in plan['users']:
            user = self.env['res.users'].browse(row['user_id'])
            lines.append(user.name)
            changes = self._capability_change_lines(
                row['before_business_facts'], row['after_business_facts'],
                row['added_capabilities'], row['removed_capabilities'],
            )
            lines.extend('  ' + line for line in changes)
            lines.extend('  ' + line for line in self._amount_access_change_lines(row.get('amount_access_delta', {})))
            retained = list(self._retained_capability_sources(row))
            if retained:
                lines.append(_('  仍然有效的业务权限：%s') % '；'.join(retained))
            lines.extend(self._user_scope_differences(row, company_labels, strategy_labels))
            if not row['model_permission_delta'] and not row.get('amount_access_delta'):
                lines.append(_('  最终业务数据操作权限无增减；仅变更授权依据。'))
            for delta in row['model_permission_delta']:
                lines.append('  %s: %s %s; %s %s' % (
                    model_labels.get(delta['model'], delta['model']), _('新增'),
                    '、'.join(labels[x] for x in delta['added']) or _('无'), _('撤销'),
                    '、'.join(labels[x] for x in delta['removed']) or _('无')))
        return '\n'.join(lines)

    def _user_scope_differences(self, row, company_labels, strategy_labels):
        scope_delta = row['data_scope_delta']
        before = row['before_data_scope']['company_operation_strategies']
        after = row['after_data_scope']['company_operation_strategies']
        removed_by_company = {
            company: sorted(set(strategies) - set(after.get(company, [])))
            for company, strategies in before.items()
        }
        changes = (
            (_('公司数据范围新增'), scope_delta['company_ids_added'], company_labels),
            (_('公司数据范围移除'), scope_delta['company_ids_removed'], company_labels),
            (_('经营方式范围新增'), scope_delta['operation_strategies_added'], strategy_labels),
            (_('经营方式范围移除'), scope_delta['operation_strategies_removed'], strategy_labels),
        )
        lines = [
            _('  %(label)s：%(values)s', label=label,
              values='、'.join(labels.get(value, str(value)) for value in values) or _('无'))
            for label, values, labels in changes
        ]
        for label, scopes in (
            (_('公司经营方式范围新增'), scope_delta['company_operation_strategies_added']),
            (_('公司经营方式范围移除'), removed_by_company),
        ):
            companies = [
                '%s（%s）' % (
                    company_labels.get(int(company), company),
                    '、'.join(strategy_labels.get(strategy, strategy) for strategy in strategies),
                )
                for company, strategies in scopes.items() if strategies
            ]
            lines.append(_('  %(label)s：%(values)s', label=label, values='；'.join(companies) or _('无')))
        model_names = {
            'project.project': _('项目'),
            'construction.contract': _('合同'),
            'project.cost.ledger': _('成本台账'),
            'payment.request': _('付款单'),
        }
        mode_labels = {'read': _('查看'), 'write': _('修改'), 'create': _('新增'), 'unlink': _('删除')}
        for label, key in (
            (_('按业务操作新增范围'), 'model_operation_scopes_added'),
            (_('按业务操作移除范围'), 'model_operation_scopes_removed'),
        ):
            pairs = scope_delta.get(key, [])
            if pairs:
                lines.append(_('  %(label)s：%(values)s', label=label, values='；'.join(
                    '%s / %s / %s / %s' % (
                        model_names.get(model, self.env[model]._description if model in self.env else model),
                        mode_labels[mode], company_labels.get(company, str(company)),
                        strategy_labels.get(strategy, strategy),
                    )
                    for model, mode, company, strategy in pairs
                )))
        return lines

    def action_preview(self):
        if len(self) > 1:
            with self.env.cr.savepoint():
                for batch in self.sorted('id'):
                    batch.action_preview()
            return True
        self.ensure_one()
        self._check_execution_management()
        if self.sudo().authority_source in MANAGED_GRANT_SOURCES:
            self = self.sudo()
        if self.state != 'draft':
            raise UserError(_('本批已有固定预览，请新建调整批次。'))
        plan = self._plan()
        active_count = self.env['sc.user.role.assignment'].search_count([('role_id', '=', self.role_id.id), ('state', '=', 'active')])
        values = {'state': 'preview', 'preview_by': self.env.uid, 'preview_at': fields.Datetime.now(),
                  'target_version_id': plan['target'], 'preview_snapshot': plan,
                  'affected_count': len(plan['users']), 'retained_count': active_count if self.operation == 'grant' else active_count - len(plan['users']),
                  'impact_text': self._impact_text(plan)}
        if self.authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER:
            values['target_version_id'] = self.target_version_id.id
        if self.publication_version_id:
            values['assignment_ids'] = [(6, 0, [row['assignment_id'] for row in plan['users']])]
        super(BusinessRoleChange, self.sudo()).write(values)
        return True

    def _serialize_grant_submission(self):
        self.ensure_one()
        if self.operation != "grant" or self.role_id.code != SUPPLEMENT_ROLE_CODE:
            return
        registration_model = self.env["sc.tenant.company.registration"]
        registration = registration_model.sudo().search([
            ("company_id", "=", self.company_id.id), ("data_purpose", "=", "customer"), ("active", "=", True),
        ], limit=1)
        if not registration:
            return
        # The shared row write fences older REPEATABLE READ snapshots in
        # both the ordinary and the managed approval/queue entry points.
        registration_model._serialize_tenant_keys([registration.tenant_key])
        if self.sudo().assignment_ids._submitted_grant_changes(excluding=self):
            raise UserError(_("此授权已有在办审批或后台任务，请查看原办理批次。"))

    def action_schedule(self):
        """Native cron supplies one transaction per batch; no manual commits."""
        self._check_management()
        with self.env.cr.savepoint():
            for batch in self.sorted('id'):
                if batch.state != 'preview' or batch.preview_by != self.env.user:
                    raise UserError(_('请先预览所选批次，并由预览人确认提交。'))
                if batch.queue_state == 'queued':
                    continue
                if batch.queue_state != 'none' or batch.review_ids:
                    raise UserError(_('本批已经办理或提交审批，请查看处理记录。'))
                if batch._plan() != batch.sudo().preview_snapshot:
                    raise UserError(_('授权事实已变化，请新建调整预览。'))
                batch._serialize_grant_submission()
                # The system dispatcher owns scheduling/failure metadata.
                # _run_scheduled MUST drop sudo before any business execution;
                # otherwise a revoked actor would also prevent failure auditing.
                job = self.env['ir.cron'].sudo().create({
                    'name': _('角色授权调整 #%s') % batch.id,
                    'model_id': self.env['ir.model']._get_id(self._name),
                    'state': 'code', 'code': 'model.browse(%d)._run_scheduled()' % batch.id,
                    'user_id': SUPERUSER_ID, 'active': True, 'numbercall': 1,
                    'interval_number': 1, 'interval_type': 'minutes', 'nextcall': fields.Datetime.now(),
                })
                super(BusinessRoleChange, batch.sudo()).write({
                    'scheduled_job_id': job.id, 'scheduled_by': self.env.uid,
                    'scheduled_at': fields.Datetime.now(), 'queue_state': 'queued',
                })
        return True

    def _run_scheduled(self):
        self.ensure_one()
        # Read dispatch metadata and retain a failure audit even if the actor
        # lost access. Business actions below always drop sudo with with_user.
        self = self.sudo()
        self.env.cr.execute('SELECT id FROM sc_business_role_change WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.queue_state != 'queued' or self.state != 'preview':
            return True
        actor = self.sudo().scheduled_by
        try:
            with self.env.cr.savepoint():
                if not actor.active or actor != self.sudo().preview_by:
                    raise AccessError(_('批量提交人已停用或与预览人不一致。'))
                super(BusinessRoleChange, self.sudo()).write({'queue_state': 'dispatched'})
                batch = self.with_user(actor).with_context(allowed_company_ids=self.company_id.ids)
                batch.action_execute()
                if batch.state == 'failed':
                    super(BusinessRoleChange, self.sudo()).write({'queue_state': 'failed'})
        except (UserError, AccessError, GroupAuthorityGap) as error:
            super(BusinessRoleChange, self.sudo().with_context(skip_validation_check=True)).write({
                'state': 'failed', 'queue_state': 'failed', 'executed_count': 0,
                'failed_count': self.affected_count, 'completed_at': fields.Datetime.now(),
                'result_text': str(error),
            })
        return True

    def request_validation(self):
        self.ensure_one()
        self._check_execution_management()
        if self.sudo().authority_source in MANAGED_GRANT_SOURCES:
            self = self.sudo()
        if self.state != 'preview' or self.preview_by != self.env.user:
            raise UserError(_('请先预览本批调整，再由发起人提交审批。'))
        if self._plan() != self.sudo().preview_snapshot:
            raise UserError(_('授权事实已变化，请新建调整预览。'))
        self._serialize_grant_submission()
        return super().request_validation()

    def restart_validation(self):
        # A fresh business batch is the retry boundary; retain the original review.
        raise UserError(_('本批审批记录必须保留；请新建调整批次重新预览。'))

    def validate_tier(self, reason=None):
        self.ensure_one()
        self.check_access_rights('read')
        self.check_access_rule('read')
        if self.state != 'preview' or not self.can_review:
            raise AccessError(_('当前用户不是本步骤审批人。'))
        return super().validate_tier(reason=reason)

    def reject_tier(self, reason=None):
        self.ensure_one()
        opening = self.sudo()
        if (opening.authority_source in MANAGED_GRANT_SOURCES
                and self.env.user in opening._managed_grant_excluded_reviewers()):
            raise AccessError("FIRST_AUTHORIZATION_INDEPENDENT_REVIEWER_REQUIRED")
        self.check_access_rights('read')
        self.check_access_rule('read')
        if self.state != 'preview' or not self.can_review:
            raise AccessError(_('当前用户不是本步骤审批人。'))
        return super().reject_tier(reason=reason)

    def _review_facts(self):
        self.ensure_one()
        reviews = [{
            'id': review.id, 'name': review.name, 'status': review.status,
            'status_label': review.display_status,
            'reviewer_ids': review.reviewer_ids.ids, 'reviewer_names': review.reviewer_ids.mapped('name'),
            'done_by': review.done_by.id or False, 'done_by_name': review.done_by.name or False,
            'reviewed_at': str(review.reviewed_date) if review.reviewed_date else False,
            'comment': review.comment or '',
        } for review in self.review_ids.sorted('sequence')]
        text = '\n'.join('%s · %s · %s' % (row['name'], row['status_label'], '、'.join(row['reviewer_names'])) for row in reviews)
        return reviews, text

    def action_cancel(self):
        self.ensure_one()
        opening = self.sudo()
        if (opening.authority_source in MANAGED_GRANT_SOURCES
                and opening.first_authorization_executor_id.id == self.env.uid):
            self._check_execution_management()
            self = opening
        else:
            self._check_management()
        if self.state == 'cancelled':
            return True
        if self.state not in ('draft', 'preview'):
            raise UserError(_('已经生效的授权不能取消待办，请另行办理撤销授权。'))
        # Native tier cancellation removes live tasks. Preserve their facts first.
        reviews, text = self._review_facts()
        # No user write, source projection, assignment update or token invalidation.
        super(BusinessRoleChange, self.sudo()).write({
            'state': 'cancelled', 'cancelled_by': self.env.uid, 'cancelled_at': fields.Datetime.now(),
            'queue_state': 'cancelled' if self.queue_state == 'queued' else self.queue_state,
            'cancelled_review_snapshot': reviews, 'cancelled_review_text': text,
            'result_text': _('本次未生效的调整已取消；用户现有授权保持不变。'),
        })
        self._update_counter({'review_deleted': True})
        return True

    def action_execute(self):
        # A single request executes exactly one bounded batch; no internal commits.
        self.ensure_one()
        self._check_execution_management()
        if self.sudo().authority_source in MANAGED_GRANT_SOURCES:
            self = self.sudo()
        if self.state == 'done':
            return True
        if self.queue_state == 'queued':
            raise UserError(_('本批已提交后台办理，请勿重复执行；尚未生效时可取消。'))
        if self.state != 'preview' or self.preview_by != self.env.user:
            raise UserError(_('请由预览本批的管理员明确确认；其他人需要重新预览。'))
        if (
            self.publication_version_id and self.affected_count > CHANGE_BATCH_LIMIT
            and self.queue_state == 'none' and not self.review_ids
        ):
            return self.action_schedule()
        # Existing instances win over later edits to company/default policy.
        if self.review_ids:
            if self.validation_status != 'validated':
                raise UserError(_('本批审批尚未通过，授权保持不变。'))
        elif self._start_grant_review():
            return True
        return self._execute_confirmed()

    def _start_grant_review(self):
        if not self.env['sc.approval.policy']._start_submission_review(self):
            return False
        if self.sudo().authority_source in MANAGED_GRANT_SOURCES and any(
            not (review.reviewer_ids - self._managed_grant_excluded_reviewers())
            for review in self.sudo().review_ids
        ):
            raise UserError("FIRST_AUTHORIZATION_INDEPENDENT_REVIEWER_REQUIRED")
        return True

    def _validate_tier(self, tiers=False):
        self.ensure_one()
        opening = self.sudo()
        if opening.authority_source in MANAGED_GRANT_SOURCES:
            if self.env.user in opening._managed_grant_excluded_reviewers():
                raise AccessError("FIRST_AUTHORIZATION_INDEPENDENT_REVIEWER_REQUIRED")
            data_space_provisioning.lock_customer_opening(self.env)
        # Approval, cancellation and application serialize on the same batch
        # before native review rows are written, avoiding opposite lock orders.
        self.env.cr.execute('SELECT id FROM sc_business_role_change WHERE id = %s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        if self.state != 'preview':
            raise UserError(_('本次待办已结束，不能继续审批。'))
        result = super()._validate_tier(tiers)
        if self.state == 'preview' and self.review_ids and self.validation_status == 'validated':
            try:
                with self.env.cr.savepoint():
                    if not self.preview_by.active:
                        raise AccessError(_('发起人已停用，已批准的调整尚未生效。'))
                    actor = self.with_user(self.preview_by).with_context(
                        allowed_company_ids=self.company_id.ids,
                    )
                    if opening.authority_source == AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT:
                        # The native reviewer finishes the business approval.
                        # Only the governed entry can recheck the remote platform approval.
                        actor._assert_supplement()
                    elif opening.authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER:
                        actor._assert_tenant_owner()
                    else:
                        actor._execute_confirmed()
            except (UserError, AccessError, first_authorization_policy.FirstAuthorizationPolicyError,
                    tenant_payload_operator_policy.OperatorPolicyError) as error:
                super(BusinessRoleChange, self.sudo().with_context(skip_validation_check=True)).write({
                    'state': 'failed', 'executed_count': 0, 'failed_count': self.affected_count,
                    'completed_at': fields.Datetime.now(), 'result_text': str(error),
                })
        return result

    def _bind_grant_submission(self, submission_key):
        self.ensure_one()
        self._check_management()
        if self.state != 'draft' or self.operation != 'grant' or self.sudo().submission_key:
            raise UserError(_('只能关联尚未预览的新建授权批次。'))
        super(BusinessRoleChange, self.sudo()).write({'submission_key': submission_key})

    def _grant_submission_history(self, expected, current):
        """Rebuild the original baseline through exact, completed sibling grants."""
        key = self.sudo().submission_key
        if self.operation != 'grant' or not key:
            return {}
        peers = self.sudo().search([
            ('submission_key', '=', key), ('id', '!=', self.id),
            ('company_id', '=', self.company_id.id), ('operation', '=', 'grant'),
            ('state', '=', 'done'), ('preview_by', '=', self.preview_by.id),
        ])
        history_by_user = {}
        for peer in peers:
            after_by_user = {row['user_id']: row for row in peer.readback_snapshot or []}
            for row in (peer.execution_snapshot or {}).get('users', []):
                after = after_by_user.get(row['user_id'])
                if after:
                    history_by_user.setdefault(row['user_id'], []).append((row, after))

        historical_users = {}
        for original, live in zip(expected['users'], current['users']):
            baseline = original['before']
            cursor = baseline
            prior_versions = {}
            history = history_by_user.get(original['user_id'], [])
            for row, after in sorted(history, key=lambda entry: entry[1]['state']['revision']):
                if after['state']['revision'] <= baseline['state']['revision']:
                    continue
                assignment = self.env['sc.user.role.assignment'].sudo().browse(row['assignment_id']).exists()
                if (
                    row['before'] != cursor
                    or not assignment
                    or assignment.user_id.id != original['user_id']
                    or assignment.state != 'active'
                    or assignment.version_id.id != row['to_version']
                ):
                    return {}
                assignment.version_id._sc_enterprise_assignment_groups()
                prior_versions[assignment.id] = False
                cursor = after
            if cursor != live['before']:
                return {}
            if prior_versions:
                historical_users[original['user_id']] = (baseline, prior_versions)
        return historical_users

    def _execute_confirmed(self, *, supplement_consumption=None, tenant_owner_consumption=None):
        self.ensure_one()
        self._check_execution_management()
        tenant_owner = self.sudo().authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER
        if tenant_owner:
            scope, version, _beneficiary, assignment = self._read_tenant_owner_authority(
                self.sudo().tenant_owner_declaration, tenant_owner_consumption,
            )
            readiness = self.sudo()._tenant_owner_readiness()
            if (
                not readiness or tenant_owner_consumption.get("readiness") != readiness
                or version != self.sudo().target_version_id or assignment != self.sudo().assignment_ids
            ):
                raise AccessError("TENANT_OWNER_PLATFORM_CONSUMPTION_REQUIRED")
            self.env["sc.tenant.company.registration"]._serialize_tenant_keys([scope["tenant_key"]])
        if self.sudo().authority_source == AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT:
            readiness = self._supplement_readiness()
            if (
                not readiness or not isinstance(supplement_consumption, dict)
                or supplement_consumption.get("status") != "consumed"
                or type(supplement_consumption.get("operation_id")) is not int
                or supplement_consumption["operation_id"] <= 0
                or supplement_consumption.get("readiness") != readiness
            ):
                raise AccessError("ROLE_SUPPLEMENT_PLATFORM_CONSUMPTION_REQUIRED")
            first_authorization_policy.assert_signed_import_executor(
                self.env, self.sudo().supplement_declaration["executor_identity_key"],
            )
        if self.sudo().authority_source in MANAGED_GRANT_SOURCES:
            self = self.sudo()
        if self.state != 'preview' or self.preview_by != self.env.user:
            raise UserError(_('本批不处于可生效状态。'))
        if self.review_ids and self.validation_status != 'validated':
            raise UserError(_('审批未通过，不能应用授权。'))
        self._serialize_grant_submission()
        expected = deepcopy(self.sudo().preview_snapshot)
        if self.operation == 'migrate' and not self.publication_version_id:
            self.target_version_id._sc_enterprise_assignment_groups()
        try:
            with self.env.cr.savepoint():
                current = self._plan()
                if current != expected:
                    historical_users = self._grant_submission_history(expected, current)
                    if not historical_users or self._plan(historical_users=historical_users) != expected:
                        raise UserError(_('预览后授权来源、角色方案或用户范围发生变化，请新建预览，未覆盖新的授权事实。'))
                if self.publication_version_id:
                    self.role_id._publish_confirmed_draft()
                    self.target_version_id._sc_enterprise_assignment_groups()
                readback = []
                scope_changes = 0
                for row in current['users']:
                    assignment = self.env['sc.user.role.assignment'].browse(row['assignment_id'])
                    if self.operation == 'revoke':
                        assignment._apply_revocation(tenant_owner_change=self if tenant_owner else None)
                    elif self.operation == 'grant':
                        if self.authority_source in MANAGED_GRANT_SOURCES:
                            assignment._apply_activation(managed_grant=self, batch=self)
                        else:
                            assignment._apply_activation(batch=self)
                    else:
                        old_version = assignment.version_id
                        user = assignment.user_id
                        user._sc_replace_group_authority_source(assignment._source(), [])
                        super(UserRoleAssignment, assignment).write({'version_id': self.target_version_id.id})
                        user._sc_replace_group_authority_source(assignment._source(), self.target_version_id._grant_roots())
                        assignment.role_id._event('migrate', self.target_version_id, assignment,
                                                  {'from_version': old_version.id, 'batch_id': self.id})
                    user = assignment.user_id
                    user._sc_explicit_group_roots()
                    sources = {key: sorted(values) for key, values in verified_sources(user.sudo().sc_group_authority_state).items()}
                    data_scope = user._sc_business_role_effective_scope()
                    if (
                        sources != row['after_sources']
                        or self._model_permissions(set(user.sudo().groups_id.ids)) != row['after_model_permissions']
                        or data_scope != row['after_data_scope']
                    ):
                        raise UserError(_('授权回读与预览不一致，本批全部回滚。'))
                    scope_changes += data_scope != row['before_data_scope']
                    readback.append(user._sc_authority_review_snapshot())
                review_facts, review_text = self._review_facts()
                result_text = _(
                    '本批已执行并回读 %(users)s 人，其中 %(scoped)s 人的数据范围发生变化。',
                    users=len(readback), scoped=scope_changes,
                )
                if self.publication_version_id:
                    result_text = _('角色职责已发布。') + result_text
                super(BusinessRoleChange, self.sudo()).write({'state': 'done', 'confirmed_by': self.env.uid, 'completed_at': fields.Datetime.now(),
                               **({'tenant_owner_consumption_id': tenant_owner_consumption['operation_id']} if tenant_owner else {}),
                               'executed_count': len(readback), 'failed_count': 0, 'readback_snapshot': readback, 'execution_snapshot': current,
                               'completed_review_snapshot': review_facts,
                               'completed_review_text': review_text or _('按企业审批默认机制生效。'),
                               'result_text': result_text})
        except (UserError, GroupAuthorityGap) as error:
            # The savepoint rolls back every user's binding, projection, token and audit.
            super(BusinessRoleChange, self.sudo().with_context(skip_validation_check=True)).write({'state': 'failed', 'confirmed_by': self.env.uid, 'completed_at': fields.Datetime.now(),
                           'executed_count': 0, 'failed_count': len(expected['users']),
                           'result_text': str(error)})
        return True
