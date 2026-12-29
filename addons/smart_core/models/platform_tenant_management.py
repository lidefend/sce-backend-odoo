# -*- coding: utf-8 -*-
"""Native platform tenant and maintenance request wizards."""

from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
from pathlib import Path

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.modules.registry import Registry
from odoo.service import db as db_service
from psycopg2 import sql as pg_sql

from ..security import data_space_provisioning as provisioning
from ..security.database_governance import (
    PLATFORM_DATABASE_PROVISION_JOB_TYPE,
)
from ..security.platform_admin import user_is_platform_control_admin

SAFE_DB_NAME = re.compile(r"^sc_[a-z0-9_]+$")
_logger = logging.getLogger(__name__)


def _provision_job_action(job, title="数据库创建进度"):
    return job._platform_database_provision_action(title)


def _official_record_action(
    env,
    action_xmlid,
    *,
    title,
    record_id,
    context=None,
):
    action = env.ref(action_xmlid, raise_if_not_found=False)
    if not action:
        raise UserError("PLATFORM_ACTION_MISSING:%s" % action_xmlid)
    result = action.sudo().read()[0]
    result.update({
        "name": title,
        "res_id": record_id,
        "view_mode": "form",
        "target": "current",
        "entry_intent": "handling",
        "context": dict(context or {}),
    })
    return result


def _update_provision_job(env, job, *, commit, **values):
    if values.get("status") in {"queued", "running"}:
        values.setdefault("heartbeat_at", fields.Datetime.now())
    job.sudo().write(values)
    if commit:
        env.cr.commit()
        job.invalidate_recordset()


def start_platform_database_provision_worker(platform_db, job_id):
    """Start a separate Odoo process so module loading never blocks the platform."""
    worker_script = (
        Path(__file__).resolve().parents[1]
        / "tools"
        / "platform_tenant_provision_worker.py"
    )
    if not worker_script.is_file():
        raise UserError("PLATFORM_DATABASE_PROVISION_WORKER_MISSING")
    config_path = os.environ.get("ODOO_CONF_OUT", "/var/lib/odoo/odoo.conf")
    log_path = "/var/lib/odoo/platform-database-provision-%s.log" % int(job_id)
    worker_env = os.environ.copy()
    worker_env["SC_PLATFORM_PROVISION_JOB_ID"] = str(int(job_id))
    command = [
        "odoo",
        "shell",
        "-c",
        config_path,
        "-d",
        str(platform_db),
        "--no-http",
        "--log-level=info",
    ]
    with worker_script.open("rb") as script_handle, open(log_path, "ab") as log_handle:
        process = subprocess.Popen(
            command,
            stdin=script_handle,
            stdout=log_handle,
            stderr=log_handle,
            env=worker_env,
            close_fds=True,
            start_new_session=True,
        )
    _logger.info(
        "Started platform database provisioning worker pid=%s job=%s",
        process.pid,
        job_id,
    )
    return process.pid


def schedule_platform_database_provision_worker(platform_db, job_id):
    """Best-effort post-commit wakeup; the cron dispatcher remains the fallback."""
    try:
        return start_platform_database_provision_worker(platform_db, job_id)
    except Exception:
        _logger.exception(
            "Could not start platform database provisioning worker for job %s",
            job_id,
        )
        return None


def _tenant_module_states(db_name, module_names):
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        modules = tenant_env["ir.module.module"].search([
            ("name", "in", list(module_names)),
        ])
        return {row.name: row.state for row in modules}


def _install_tenant_module(db_name, module_name):
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        target_modules = tenant_env["ir.module.module"].search([
            ("name", "in", [module_name]),
        ], limit=1)
        if not target_modules:
            raise ValidationError(
                "PLATFORM_TENANT_PRODUCT_MODULE_MISSING:%s" % module_name
            )
        if target_modules.state == "installed":
            return
        target_modules.button_immediate_install()
        cr.commit()


def _assign_tenant_admin_groups(db_name, admin_login, admin_group_xmlids):
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        admin_user = tenant_env["res.users"].sudo().with_context(
            active_test=False
        ).search([("login", "=", admin_login)], limit=1)
        if not admin_user.active:
            raise ValidationError(
                "PLATFORM_TENANT_ADMIN_USER_MISSING:%s" % admin_login
            )
        groups = []
        for xmlid in admin_group_xmlids:
            group = tenant_env.ref(xmlid, raise_if_not_found=False)
            if not group:
                raise ValidationError(
                    "PLATFORM_TENANT_ADMIN_GROUP_MISSING:%s" % xmlid
                )
            groups.append(group)
        admin_user.write({
            "groups_id": [(4, group.id) for group in groups],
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
        cr.commit()


def _prepare_customer_admin_account(db_name, admin_login):
    """Prepare the customer first-admin account without assigning a role.

    A customer's business_config_admin authority is obtained only through the
    verified V2 opening declaration and the product's role assignment,
    approval, execution and receipt chain.  Database provisioning may prepare
    the native internal-user account but must not pre-grant a business role.
    """
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        admin_user = tenant_env["res.users"].sudo().with_context(
            active_test=False
        ).search([("login", "=", admin_login)], limit=1)
        if not admin_user.active:
            raise ValidationError(
                "PLATFORM_TENANT_ADMIN_USER_MISSING:%s" % admin_login
            )
        internal = tenant_env.ref("base.group_user", raise_if_not_found=False)
        if not internal:
            raise ValidationError("PLATFORM_TENANT_INTERNAL_GROUP_MISSING")
        admin_user.write({"groups_id": [(6, 0, [internal.id])]})
        if not admin_user.has_group("base.group_user"):
            raise ValidationError("PLATFORM_TENANT_ADMIN_ACCOUNT_NOT_PREPARED")
        cr.commit()


def _bind_tenant_environment_identity(
    db_name,
    *,
    tenant_key,
    environment_role,
    instance_generation=None,
):
    """Bind the provisioned database to the platform tenant registration."""
    tenant_key = str(tenant_key or "").strip()
    environment_role = str(environment_role or "").strip()
    if not tenant_key or not environment_role:
        raise ValidationError("PLATFORM_TENANT_ENVIRONMENT_IDENTITY_REQUIRED")
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        params = tenant_env["ir.config_parameter"].sudo()
        current_key = str(
            params.get_param("sc.tenant.bound_tenant_key", "") or ""
        ).strip()
        if current_key and current_key != tenant_key:
            raise ValidationError("PLATFORM_TENANT_KEY_BINDING_CONFLICT")
        current_role = str(
            params.get_param(provisioning.ENVIRONMENT_ROLE_PARAM, "") or ""
        ).strip()
        if current_role and current_role != environment_role:
            raise ValidationError(
                "PLATFORM_TENANT_ENVIRONMENT_ROLE_BINDING_CONFLICT"
            )
        provisioning.declare_environment_role(tenant_env, environment_role)
        params.set_param("sc.tenant.bound_tenant_key", tenant_key)
        if (
            provisioning.environment_role(tenant_env) != environment_role
            or params.get_param("sc.tenant.bound_tenant_key", "") != tenant_key
        ):
            raise ValidationError(
                "PLATFORM_TENANT_ENVIRONMENT_IDENTITY_READBACK_FAILED"
            )
        database_uuid = params.get_param("database.uuid")
        if instance_generation:
            provisioning.project_opening_instance(
                tenant_env, tenant_key=tenant_key, generation=instance_generation, database_uuid=database_uuid,
            )
        cr.commit()
        return database_uuid


def _prepare_customer_business_company(
    db_name,
    *,
    company_name,
    admin_login,
):
    """Adopt the main company as the customer company before industry install."""
    company_name = str(company_name or "").strip()
    admin_login = str(admin_login or "").strip()
    if not company_name or not admin_login:
        raise ValidationError("PLATFORM_CUSTOMER_COMPANY_IDENTITY_REQUIRED")
    registry = Registry(db_name)
    with registry.cursor() as cr:
        tenant_env = api.Environment(cr, SUPERUSER_ID, {})
        company = tenant_env.ref("base.main_company", raise_if_not_found=False)
        if not company:
            raise ValidationError("PLATFORM_CUSTOMER_MAIN_COMPANY_MISSING")
        if (
            not company.is_platform_bootstrap_company
            and company.name != company_name
        ):
            raise ValidationError("PLATFORM_CUSTOMER_COMPANY_NAME_CONFLICT")
        company.sudo().write({
            "name": company_name,
            "is_platform_bootstrap_company": False,
        })
        admin_user = tenant_env["res.users"].sudo().with_context(
            active_test=False
        ).search([("login", "=", admin_login)], limit=1)
        if not admin_user or not admin_user.active:
            raise ValidationError(
                "PLATFORM_TENANT_ADMIN_USER_MISSING:%s" % admin_login
            )
        admin_user.write({
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
        })
        if (
            company.is_platform_bootstrap_company
            or admin_user.company_id != company
            or set(admin_user.company_ids.ids) != {company.id}
        ):
            raise ValidationError(
                "PLATFORM_CUSTOMER_COMPANY_IDENTITY_READBACK_FAILED"
            )
        cr.commit()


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


def dependency_ordered_product_modules(env, module_names):
    """Install declared product modules after their declared dependencies."""
    names = list(dict.fromkeys(str(name or "").strip() for name in module_names))
    if not names:
        return []
    Module = env["ir.module.module"].sudo()
    smart_core = Module.search([("name", "=", "smart_core")], limit=1)
    records = Module.search([("name", "in", names)])
    by_name = {record.name: record for record in records}
    missing = [name for name in names if name not in by_name]
    if missing:
        raise ValidationError(
            "PLATFORM_TENANT_PRODUCT_MODULES_MISSING:%s"
            % ",".join(missing)
        )
    target = set(names)
    ordered = []
    visiting = set()
    visited = set()

    def visit(name):
        if name in visited:
            return
        if name in visiting:
            raise ValidationError(
                "PLATFORM_TENANT_PRODUCT_MODULE_DEPENDENCY_CYCLE:%s" % name
            )
        visiting.add(name)
        record = by_name[name]
        for dependency in sorted(
            set(record.dependencies_id.mapped("name")) & target
        ):
            visit(dependency)
        visiting.remove(name)
        visited.add(name)
        ordered.append(name)

    for name in names:
        visit(name)
    if smart_core and smart_core.name in target:
        ordered.sort(key=lambda name: 0 if name == smart_core.name else 1)
    return ordered


class PlatformTenantOnboardWizard(models.TransientModel):
    _name = "sc.platform.tenant.onboard.wizard"
    _description = "Platform Tenant Onboarding"

    tenant_name = fields.Char(string="租户名称", required=True)
    tenant_key = fields.Char(string="租户标识", required=True)
    alias = fields.Char(string="入口别名", required=True)
    duty_key = fields.Char(string="部署职责标识", required=True,
                           help="填写部署声明中与此租户对应的唯一职责标识。")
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
        duty_key = str(self.duty_key or "").strip()
        Namespace = self.env["sc.platform.namespace"].sudo()
        Namespace._validate_duty_assignment(duty_key)
        if Namespace.search_count([("duty_key", "=", duty_key)]):
            raise ValidationError(_("此部署职责已绑定命名空间。"))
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
        Registration._register_database(
            db_name=db_name,
            environment_role=strategy["environment_role"],
            data_purpose=self.data_purpose,
            tenant_key=tenant_key,
            database_role=tenant_database_role_name(db_name),
            reason=str(self.reason or "").strip(),
        )
        namespace = Namespace.create({
            "namespace_id": self._tenant_namespace_id(),
            "display_name": str(self.tenant_name or "").strip(),
            "database_name": db_name,
            "duty_key": duty_key,
            "tenant_key": tenant_key,
            "audience": "tenant",
        })
        namespace.alias_ids.create({
            "alias": alias,
            "alias_kind": "path",
            "namespace_id": namespace.id,
            "is_primary": True,
        })
        return _official_record_action(
            self.env,
            "smart_core.action_sc_platform_namespace",
            title="租户登记",
            record_id=namespace.id,
        )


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
        return _official_record_action(
            self.env,
            "smart_core.action_sc_platform_maintenance_access",
            title="维护访问",
            record_id=readback["access_id"],
        )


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
    company_name = fields.Char(
        string="客户公司名称",
        required=True,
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
        Job = self.env["sc.ops.job"].sudo()
        active_job = Job.search([
            ("namespace_id", "=", namespace.id),
            ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
            ("status", "in", ["queued", "running"]),
        ], order="id desc", limit=1)
        if active_job:
            return _provision_job_action(active_job)
        if db_service.exp_db_exist(db_name):
            latest_job = Job.search([
                ("namespace_id", "=", namespace.id),
                ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
            ], order="id desc", limit=1)
            if latest_job:
                return _provision_job_action(latest_job)
            raise ValidationError("PLATFORM_TENANT_DATABASE_ALREADY_EXISTS:%s" % db_name)
        login = str(self.admin_login or "").strip()
        password = str(self.admin_password or "")
        company_name = str(self.company_name or "").strip()
        if not login or len(login) > 64:
            raise ValidationError("PLATFORM_TENANT_ADMIN_LOGIN_INVALID")
        if len(password) < 8:
            raise ValidationError("PLATFORM_TENANT_ADMIN_PASSWORD_TOO_SHORT")
        if not company_name or len(company_name) > 120:
            raise ValidationError("PLATFORM_TENANT_COMPANY_NAME_INVALID")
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
        product_modules = dependency_ordered_product_modules(
            self.env,
            declared_tenant_product_modules(),
        )
        admin_group_xmlids = declared_tenant_admin_group_xmlids()
        job = Job.create({
            "name": "创建租户数据库：%s" % namespace.display_name,
            "job_type": PLATFORM_DATABASE_PROVISION_JOB_TYPE,
            "namespace_id": namespace.id,
            "status": "queued",
            "progress": 10,
            "current_stage": "数据库已初始化",
            "status_message": "正在等待后台安装标准产品模块。",
            "started_at": fields.Datetime.now(),
            "payload_json": {
                "namespace_id": namespace.id,
                "registration_id": registration.id,
                "db_name": db_name,
                "database_role": database_role,
                "company_name": company_name,
                "admin_login": login,
                "language": str(self.language or "zh_CN"),
                "product_modules": product_modules,
                "admin_group_xmlids": admin_group_xmlids,
            },
            "result_json": {
                "namespace_id": namespace.id,
                "database_name": db_name,
                "product_modules": product_modules,
            },
        })
        cron = self.env.ref(
            "smart_core.ir_cron_sc_platform_database_provision",
            raise_if_not_found=False,
        )
        if not cron:
            raise UserError("PLATFORM_DATABASE_PROVISION_CRON_MISSING")
        cron.sudo()._trigger()
        platform_db = self.env.cr.dbname
        job_id = job.id
        self.env.cr.postcommit.add(
            lambda: schedule_platform_database_provision_worker(
                platform_db,
                job_id,
            )
        )
        return _provision_job_action(job)


def _provision_job_payload(job):
    payload = dict(job.payload_json or {})
    required = (
        "namespace_id",
        "registration_id",
        "db_name",
        "database_role",
        "admin_login",
        "product_modules",
        "admin_group_xmlids",
    )
    missing = [key for key in required if not payload.get(key)]
    if missing:
        raise ValidationError(
            "PLATFORM_DATABASE_PROVISION_PAYLOAD_INVALID:%s"
            % ",".join(missing)
        )
    return payload


def _provision_database_job(env, job, *, commit):
    payload = _provision_job_payload(job)
    db_name = str(payload["db_name"])
    modules = list(dict.fromkeys(payload["product_modules"]))
    if not modules:
        raise ValidationError("PLATFORM_TENANT_PRODUCT_MODULES_REQUIRED")
    if "smart_core" not in modules:
        raise ValidationError("PLATFORM_TENANT_CORE_MODULE_REQUIRED")
    modules = ["smart_core"] + [
        module_name
        for module_name in modules
        if module_name != "smart_core"
    ]
    registration = env["sc.platform.database.registration"].sudo().browse(
        int(payload["registration_id"])
    ).exists()
    namespace = env["sc.platform.namespace"].sudo().browse(
        int(payload["namespace_id"])
    ).exists()
    if not registration or registration.db_name != db_name:
        raise ValidationError("PLATFORM_DATABASE_PROVISION_REGISTRATION_INVALID")
    if not namespace or namespace.database_name != db_name:
        raise ValidationError("PLATFORM_DATABASE_PROVISION_NAMESPACE_INVALID")
    company_name = str(
        payload.get("company_name") or namespace.display_name or ""
    ).strip()
    if registration.data_purpose == "customer" and not company_name:
        raise ValidationError("PLATFORM_TENANT_COMPANY_NAME_INVALID")

    _update_provision_job(
        env,
        job,
        commit=commit,
        status="running",
        current_stage="检查产品模块",
        status_message="正在检查数据库与产品模块安装状态。",
    )
    def bind_identity():
        binding = None
        if registration.data_purpose == "customer":
            target = {
                "database": db_name,
                "tenant_key": registration.tenant_key,
                "duty_key": namespace.duty_key,
            }
            Namespaces = namespace.with_user(SUPERUSER_ID).sudo()
            binding = Namespaces._begin_database_instance(
                **target, operation="provision", evidence_ref="job:%s" % job.id,
                previous_generation=None,
            )
        database_uuid = _bind_tenant_environment_identity(
            db_name,
            tenant_key=registration.tenant_key,
            environment_role=registration.environment_role,
            instance_generation=binding["generation"] if binding else None,
        )
        if binding:
            Namespaces._bind_database_instance(
                **target, instance_generation=binding["generation"], database_uuid=database_uuid,
            )

    if registration.lifecycle_state == "provisioned":
        bind_identity()
        _update_provision_job(
            env,
            job,
            commit=commit,
            status="done",
            progress=100,
            current_stage="完成",
            status_message="租户数据库已创建并完成标准产品安装。",
            finished_at=fields.Datetime.now(),
        )
        return

    states = _tenant_module_states(db_name, modules)
    missing_modules = [name for name in modules if name not in states]
    if missing_modules:
        raise ValidationError(
            "PLATFORM_TENANT_PRODUCT_MODULES_MISSING:%s"
            % ",".join(missing_modules)
        )
    total = len(modules)
    for index, module_name in enumerate(modules, start=1):
        progress = 15 + int(65 * (index - 1) / total)
        _update_provision_job(
            env,
            job,
            commit=commit,
            status="running",
            progress=progress,
            current_stage="安装产品模块",
            status_message=(
                "正在安装标准产品模块 %s/%s：%s"
                % (index, total, module_name)
            ),
        )
        _install_tenant_module(db_name, module_name)
        if (
            module_name == "smart_core"
            and registration.data_purpose == "customer"
        ):
            _update_provision_job(
                env,
                job,
                commit=commit,
                progress=15 + int(65 * index / total),
                current_stage="建立客户公司",
                status_message="平台内核已安装，正在准备客户业务公司和标准数据承载范围。",
            )
            _prepare_customer_business_company(
                db_name,
                company_name=company_name,
                admin_login=str(payload["admin_login"]),
            )
        _update_provision_job(
            env,
            job,
            commit=commit,
            progress=15 + int(65 * index / total),
            status_message=(
                "已完成标准产品模块 %s/%s：%s"
                % (index, total, module_name)
            ),
        )

    installed = _tenant_module_states(db_name, modules)
    failed_modules = [
        name for name in modules if installed.get(name) != "installed"
    ]
    if failed_modules:
        raise ValidationError(
            "PLATFORM_TENANT_PRODUCT_MODULES_NOT_INSTALLED:%s"
            % ",".join(failed_modules)
        )

    _update_provision_job(
        env,
        job,
        commit=commit,
        progress=83,
        current_stage="绑定租户身份",
        status_message="标准产品模块已安装，正在绑定平台登记的租户身份。",
    )
    bind_identity()

    _update_provision_job(
        env,
        job,
        commit=commit,
        progress=88,
        current_stage="配置初始管理员",
        status_message=(
            "标准产品模块已安装，正在准备初始管理员账号。"
            if registration.data_purpose == "customer"
            else "标准产品模块已安装，正在配置初始管理员角色。"
        ),
    )
    if registration.data_purpose == "customer":
        _prepare_customer_admin_account(
            db_name,
            str(payload["admin_login"]),
        )
    else:
        _assign_tenant_admin_groups(
            db_name,
            str(payload["admin_login"]),
            list(payload["admin_group_xmlids"]),
        )

    _update_provision_job(
        env,
        job,
        commit=commit,
        progress=95,
        current_stage="完成租户登记",
        status_message="正在回读并登记租户数据库为已就绪。",
    )
    registration = registration.with_user(SUPERUSER_ID).sudo()
    readback = registration._apply_operation(
        db_name,
        "provision",
        reason="platform tenant database provisioning",
        execution_id="job:%s" % job.id,
    )
    ownership = env["sc.platform.database.create.wizard"].sudo()
    database_role = payload["database_role"]
    ownership._transfer_database_ownership(db_name, database_role)
    result = dict(job.result_json or {})
    result.update({
        "database_name": db_name,
        "lifecycle_state": readback["lifecycle_state"],
        "company_name": company_name,
        "product_modules": modules,
        "admin_login": payload["admin_login"],
    })
    _update_provision_job(
        env,
        job,
        commit=commit,
        status="done",
        progress=100,
        current_stage="完成",
        status_message="租户数据库已创建并完成标准产品安装。",
        result_json=result,
        error_message=False,
        finished_at=fields.Datetime.now(),
    )


_PROVISION_LOCK_NS = "smart_core.platform.database.provision"


def _try_provision_lock(env, job_id):
    env.cr.execute(
        "SELECT pg_try_advisory_lock(hashtext(%s), %s)",
        (_PROVISION_LOCK_NS, int(job_id)),
    )
    return bool(env.cr.fetchone()[0])


def _release_provision_lock(env, job_id):
    env.cr.execute(
        "SELECT pg_advisory_unlock(hashtext(%s), %s)",
        (_PROVISION_LOCK_NS, int(job_id)),
    )


def process_platform_database_provision_job(env, job_id, *, commit=True):
    """Run one claimed tenant build in the dedicated worker process."""
    Job = env["sc.ops.job"].sudo()
    job = Job.browse(int(job_id)).exists()
    if (
        not job
        or job.job_type != PLATFORM_DATABASE_PROVISION_JOB_TYPE
        or job.status not in {"queued", "running"}
    ):
        return False
    if not _try_provision_lock(env, job.id):
        return False
    try:
        _provision_database_job(env, job, commit=commit)
    except Exception as exc:  # pragma: no cover - exercised via mocked failures
        _logger.exception("Platform database provisioning failed for job %s", job.id)
        if commit:
            env.cr.rollback()
        Job.invalidate_model()
        failed = Job.browse(int(job_id)).exists()
        if failed:
            failed.write({
                "status": "failed",
                "current_stage": "失败",
                "status_message": "建库未完成，可重试并从未完成的模块继续。",
                "error_message": str(exc)[:1000],
                "finished_at": fields.Datetime.now(),
            })
            if commit:
                env.cr.commit()
    finally:
        _release_provision_lock(env, int(job_id))
    return True


def process_platform_database_provision_jobs(env, *, commit=True):
    """Process a snapshot of pending jobs; used by tests and explicit reruns."""
    Job = env["sc.ops.job"].sudo()
    job_ids = Job.search([
        ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
        ("status", "in", ["queued", "running"]),
    ], order="id").ids
    return sum(
        int(bool(process_platform_database_provision_job(
            env,
            job_id,
            commit=commit,
        )))
        for job_id in job_ids
    )


def dispatch_platform_database_provision_workers(env):
    """Resume queued/stale jobs without loading tenant modules in the web process."""
    Job = env["sc.ops.job"].sudo()
    now = fields.Datetime.now()
    queued_cutoff = fields.Datetime.subtract(now, seconds=30)
    running_cutoff = fields.Datetime.subtract(now, minutes=10)
    jobs = Job.search([
        ("job_type", "=", PLATFORM_DATABASE_PROVISION_JOB_TYPE),
        ("status", "in", ["queued", "running"]),
    ], order="id", limit=20)
    started = []
    for job in jobs:
        if job.status == "queued" and job.write_date > queued_cutoff:
            continue
        if (
            job.status == "running"
            and job.heartbeat_at
            and job.heartbeat_at > running_cutoff
        ):
            continue
        try:
            start_platform_database_provision_worker(env.cr.dbname, job.id)
            started.append(job.id)
        except Exception as exc:
            _logger.exception(
                "Failed to start platform database provisioning worker for job %s",
                job.id,
            )
            job.write({
                "status_message": "后台工作进程启动失败，将自动重试：%s" % str(exc)[:300],
            })
    return started
