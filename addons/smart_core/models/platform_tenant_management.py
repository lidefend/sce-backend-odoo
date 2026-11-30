# -*- coding: utf-8 -*-
"""Native platform tenant and maintenance request wizards."""

from __future__ import annotations

import os
import re
import secrets

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.modules.registry import Registry
from odoo.service import db as db_service
from psycopg2 import sql as pg_sql

from ..security import data_space_provisioning as provisioning
from ..security.platform_admin import user_is_platform_control_admin

SAFE_DB_NAME = re.compile(r"^sc_[a-z0-9_]+$")


def tenant_database_role_name(db_name):
    role = "%s_app" % str(db_name or "").strip()
    if not SAFE_DB_NAME.fullmatch(str(db_name or "").strip()):
        raise ValidationError("PLATFORM_TENANT_DATABASE_NAME_INVALID")
    if len(role) > 63:
        raise ValidationError("PLATFORM_TENANT_DATABASE_ROLE_TOO_LONG")
    return role


def declared_tenant_product_modules():
    raw = str(os.environ.get("SC_TENANT_PRODUCT_MODULES") or "").strip()
    modules = [
        value.strip()
        for value in raw.split(",")
        if value.strip()
    ]
    if not modules:
        raise ValidationError("PLATFORM_TENANT_PRODUCT_MODULES_REQUIRED")
    if any(not re.fullmatch(r"^[a-z][a-z0-9_]+$", value) for value in modules):
        raise ValidationError("PLATFORM_TENANT_PRODUCT_MODULES_INVALID")
    return list(dict.fromkeys(modules))


def declared_tenant_admin_group_xmlids():
    raw = str(os.environ.get("SC_TENANT_ADMIN_GROUP_XMLIDS") or "").strip()
    groups = [
        value.strip()
        for value in raw.split(",")
        if value.strip()
    ]
    if not groups:
        raise ValidationError("PLATFORM_TENANT_ADMIN_GROUPS_REQUIRED")
    if any(
        not re.fullmatch(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]+$", value)
        for value in groups
    ):
        raise ValidationError("PLATFORM_TENANT_ADMIN_GROUPS_INVALID")
    return list(dict.fromkeys(groups))


class PlatformTenantOnboardWizard(models.TransientModel):
    _name = "sc.platform.tenant.onboard.wizard"
    _description = "Platform Tenant Onboarding"

    tenant_name = fields.Char(string="租户名称", required=True)
    tenant_key = fields.Char(string="租户标识", required=True)
    alias = fields.Char(string="入口别名", required=True)
    database_name = fields.Char(string="数据库名称", required=True)
    data_purpose = fields.Selection(
        [
            ("customer", "客户业务"),
            ("demo", "演示数据"),
            ("test", "测试数据"),
        ],
        string="数据用途",
        required=True,
        default="customer",
    )
    reason = fields.Char(string="开通说明", required=True)

    def _assert_platform_manager(self):
        if not user_is_platform_control_admin(self.env.user):
            raise AccessError("PLATFORM_TENANT_MANAGER_REQUIRED")

    @api.model
    def _tenant_namespace_id(self):
        return "ns_%s" % secrets.token_hex(6)

    def action_create_tenant(self):
        self.ensure_one()
        self._assert_platform_manager()
        tenant_key = str(self.tenant_key or "").strip()
        alias = str(self.alias or "").strip()
        db_name = str(self.database_name or "").strip()
        if not tenant_key:
            raise ValidationError("PLATFORM_TENANT_KEY_REQUIRED")
        if not SAFE_DB_NAME.fullmatch(db_name):
            raise ValidationError("PLATFORM_TENANT_DATABASE_NAME_INVALID")
        try:
            strategy = provisioning.strategy_for_purpose(self.data_purpose)
        except ValueError as error:
            raise ValidationError(str(error)) from error
        Registration = self.env["sc.platform.database.registration"].with_user(
            SUPERUSER_ID
        ).sudo()
        readback = Registration._register_database(
            db_name=db_name,
            environment_role=strategy["environment_role"],
            data_purpose=self.data_purpose,
            tenant_key=tenant_key,
            database_role=tenant_database_role_name(db_name),
            reason=str(self.reason or "").strip(),
        )
        Namespace = self.env["sc.platform.namespace"].sudo()
        namespace = Namespace.create({
            "namespace_id": self._tenant_namespace_id(),
            "display_name": str(self.tenant_name or "").strip(),
            "database_name": db_name,
            "duty_key": "tenant",
            "tenant_key": tenant_key,
            "audience": "tenant",
        })
        namespace.alias_ids.create({
            "alias": alias,
            "alias_kind": "path",
            "namespace_id": namespace.id,
            "is_primary": True,
        })
        return {
            "type": "ir.actions.act_window",
            "name": "租户登记",
            "res_model": "sc.platform.namespace",
            "res_id": namespace.id,
            "view_mode": "form",
            "target": "current",
            "entry_intent": "handling",
            "context": {"platform_database_readback": readback},
        }


class PlatformMaintenanceRequestWizard(models.TransientModel):
    _name = "sc.platform.maintenance.request.wizard"
    _description = "Platform Maintenance Access Request"

    registration_id = fields.Many2one(
        "sc.platform.database.registration",
        string="数据库登记",
        required=True,
    )
    capability = fields.Selection(
        [
            ("backup", "备份"),
            ("restore", "恢复"),
            ("upgrade", "升级"),
            ("inspect", "巡检"),
            ("migrate", "迁移"),
        ],
        string="维护能力",
        required=True,
    )
    reason = fields.Char(string="事由", required=True)
    evidence_reference = fields.Char(string="授权依据", required=True)
    operator_identity_key = fields.Char(string="执行身份")
    subject_checksum = fields.Char(string="主体摘要")
    authorized_operations = fields.Json(string="授权操作")

    def action_submit(self):
        self.ensure_one()
        if not user_is_platform_control_admin(self.env.user):
            raise AccessError("PLATFORM_TENANT_MANAGER_REQUIRED")
        readback = self.env["sc.platform.maintenance.access"].request_access(
            self.registration_id.db_name,
            self.capability,
            self.reason,
            self.evidence_reference or "",
            self.operator_identity_key or "",
            self.subject_checksum or "",
            self.authorized_operations or None,
        )
        return {
            "type": "ir.actions.act_window",
            "name": "维护访问",
            "res_model": "sc.platform.maintenance.access",
            "res_id": readback["access_id"],
            "view_mode": "form",
            "target": "current",
            "entry_intent": "handling",
        }


class PlatformDatabaseCreateWizard(models.TransientModel):
    _name = "sc.platform.database.create.wizard"
    _description = "Create Tenant Database with Native Odoo Services"

    namespace_id = fields.Many2one(
        "sc.platform.namespace",
        string="租户",
        required=True,
        readonly=True,
    )
    database_name = fields.Char(
        related="namespace_id.database_name",
        readonly=True,
    )
    admin_login = fields.Char(string="初始管理员", required=True, default="admin")
    admin_password = fields.Char(string="初始密码", required=True, password=True)
    language = fields.Char(string="语言", required=True, default="zh_CN")
    product_modules = fields.Char(
        string="产品安装包",
        default=lambda self: ", ".join(declared_tenant_product_modules())
        if os.environ.get("SC_TENANT_PRODUCT_MODULES")
        else "",
        readonly=True,
    )
    admin_role_groups = fields.Char(
        string="管理员角色",
        default=lambda self: ", ".join(declared_tenant_admin_group_xmlids())
        if os.environ.get("SC_TENANT_ADMIN_GROUP_XMLIDS")
        else "",
        readonly=True,
    )

    def _ensure_tenant_database_role(self, role):
        self.env.cr.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s",
            (role,),
        )
        identifier = pg_sql.Identifier(role)
        if not self.env.cr.fetchone():
            self.env.cr.execute(
                pg_sql.SQL(
                    "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOINHERIT"
                ).format(identifier)
            )

    def _transfer_database_ownership(self, db_name, role):
        self.env.cr.execute("SELECT current_user")
        current_role = str((self.env.cr.fetchone() or [""])[0] or "").strip()
        if not current_role or current_role == role:
            return
        self.env.cr.execute(
            pg_sql.SQL("GRANT {} TO {}").format(
                pg_sql.Identifier(role),
                pg_sql.Identifier(current_role),
            )
        )
        try:
            self.env.cr.execute(
                pg_sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    pg_sql.Identifier(db_name),
                    pg_sql.Identifier(role),
                )
            )
        finally:
            self.env.cr.execute(
                pg_sql.SQL("REVOKE {} FROM {}").format(
                    pg_sql.Identifier(role),
                    pg_sql.Identifier(current_role),
                )
            )

    def action_create_database(self):
        self.ensure_one()
        namespace = self.namespace_id.sudo()
        namespace._assert_platform_manager()
        if namespace.lifecycle_state != "declared":
            raise ValidationError("PLATFORM_DATABASE_CREATE_REQUIRES_DECLARED_TENANT")
        db_name = str(namespace.database_name or "").strip()
        if not SAFE_DB_NAME.fullmatch(db_name):
            raise ValidationError("PLATFORM_TENANT_DATABASE_NAME_INVALID")
        if db_service.exp_db_exist(db_name):
            raise ValidationError("PLATFORM_TENANT_DATABASE_ALREADY_EXISTS:%s" % db_name)
        login = str(self.admin_login or "").strip()
        password = str(self.admin_password or "")
        if not login or len(login) > 64:
            raise ValidationError("PLATFORM_TENANT_ADMIN_LOGIN_INVALID")
        if len(password) < 8:
            raise ValidationError("PLATFORM_TENANT_ADMIN_PASSWORD_TOO_SHORT")
        registration = namespace._registration()
        database_role = str(registration.database_role or "").strip()
        if not database_role:
            database_role = tenant_database_role_name(db_name)
        self._ensure_tenant_database_role(database_role)
        # Reuse Odoo's native database bootstrap sequence without enabling the
        # public database-manager surface. `exp_create_database` is gated by
        # `list_db`, which must remain false on the platform-control instance.
        db_service._create_empty_database(db_name)
        db_service._initialize_db(
            None,
            db_name,
            False,
            str(self.language or "zh_CN"),
            user_password=password,
            login=login,
            country_code=None,
            phone=None,
        )
        if not db_service.exp_db_exist(db_name):
            raise ValidationError("PLATFORM_TENANT_DATABASE_CREATE_FAILED:%s" % db_name)
        product_modules = declared_tenant_product_modules()
        registry = Registry(db_name)
        with registry.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})
            module = env["ir.module.module"].search(
                [("name", "=", "smart_core")],
                limit=1,
            )
            if not module:
                raise ValidationError("PLATFORM_TENANT_SMART_CORE_MODULE_MISSING")
            if module.state != "installed":
                module.button_immediate_install()
            target_modules = env["ir.module.module"].search([
                ("name", "in", product_modules),
            ])
            found_modules = set(target_modules.mapped("name"))
            missing_modules = [
                name for name in product_modules if name not in found_modules
            ]
            if missing_modules:
                raise ValidationError(
                    "PLATFORM_TENANT_PRODUCT_MODULES_MISSING:%s"
                    % ",".join(missing_modules)
                )
            target_modules.button_immediate_install()
            target_modules.invalidate_recordset()
            installed_states = {
                row.name: row.state
                for row in env["ir.module.module"].search([
                    ("name", "in", product_modules),
                ])
            }
            failed_modules = [
                name for name in product_modules
                if installed_states.get(name) != "installed"
            ]
            if failed_modules:
                raise ValidationError(
                    "PLATFORM_TENANT_PRODUCT_MODULES_NOT_INSTALLED:%s"
                    % ",".join(failed_modules)
                )
            admin_group_xmlids = declared_tenant_admin_group_xmlids()
            admin_groups = []
            for xmlid in admin_group_xmlids:
                group = env.ref(xmlid, raise_if_not_found=False)
                if not group:
                    raise ValidationError(
                        "PLATFORM_TENANT_ADMIN_GROUP_MISSING:%s" % xmlid
                    )
                admin_groups.append(group)
            admin_user = env.ref("base.user_admin")
            admin_user.write({
                "groups_id": [(4, group.id) for group in admin_groups],
            })
            missing_groups = [
                xmlid for xmlid in admin_group_xmlids
                if not admin_user.has_group(xmlid)
            ]
            if missing_groups:
                raise ValidationError(
                    "PLATFORM_TENANT_ADMIN_GROUPS_NOT_ASSIGNED:%s"
                    % ",".join(missing_groups)
                )
        self._transfer_database_ownership(db_name, database_role)
        namespace.action_provision_database()
        return {
            "type": "ir.actions.act_window",
            "name": "租户登记",
            "res_model": "sc.platform.namespace",
            "res_id": namespace.id,
            "view_mode": "form",
            "target": "current",
            "entry_intent": "handling",
        }
