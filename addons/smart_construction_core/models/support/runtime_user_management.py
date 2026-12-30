# -*- coding: utf-8 -*-
from base64 import b64encode
from datetime import timedelta
from hashlib import sha256

from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.models import fix_import_export_id_paths
from odoo.osv import expression
from odoo.tools import email_normalize, file_open
from odoo.tools.safe_eval import safe_eval
from odoo.addons.smart_core.security.data_space import CUSTOMER_PURPOSE, registration_scope_domain
from odoo.addons.smart_core.security.group_assignment import GroupAuthorityGap, apply_commands
from odoo.addons.smart_core.security import tenant_payload_operator
from odoo.addons.smart_construction_core.services.role_surface_contract import variation_handling_scope_domain

from .business_role import MANAGED_GRANT_SOURCES, TENANT_OWNER_GROUP


# Company and project anchor paths. A required parent is also an
# authorization boundary, even when its project matches the detail's project.
_ROLE_SCOPED_MODELS = {
    "project.project": ("company_id", "", None),
    **dict.fromkeys((
        "construction.contract", "project.cost.ledger", "payment.request",
        "sc.payment.execution", "sc.receipt.income", "sc.settlement.order", "sc.invoice.registration",
        "sc.general.contract", "sc.site.variation", "purchase.order",
        "sc.income.contract.ledger", "sc.expense.contract.ledger",
    ), ("company_id", "project_id.", None)),
    "payment.request.line": ("request_id.company_id", "request_id.project_id.", "request_id"),
    "sc.settlement.order.line": ("settlement_id.company_id", "settlement_id.project_id.", "settlement_id"),
    "sc.settlement.adjustment": ("company_id", "project_id.", "settlement_id"),
    "construction.contract.line": ("contract_id.company_id", "contract_id.project_id.", "contract_id"),
    "sc.contract.change": ("contract_id.company_id", "contract_id.project_id.", "contract_id"),
    "project.cost.period": ("project_id.company_id", "project_id.", None),
    "purchase.order.line": ("order_id.company_id", "order_id.project_id.", "order_id"),
    "project.task": ("project_id.company_id", "project_id.", None),
    "project.progress.entry": ("project_id.company_id", "project_id.", None),
}
_COMPANY_LEVEL_ROLE_MODELS = frozenset({
    "sc.general.contract", "purchase.order", "purchase.order.line",
    "sc.income.contract.ledger", "sc.expense.contract.ledger",
})
_ROLE_SCOPE_MODES = ("read", "write", "create", "unlink")
_OPERATION_STRATEGIES = ("direct", "joint")
_USER_IMPORT = object()
_TENANT_OWNER_COMPANY_AUTHORITY = "sc_tenant_owner_company_authority"
_BUSINESS_CONFIG_ADMIN_GROUP = "smart_construction_core.group_sc_cap_business_config_admin"
_LEGACY_GROUP_INPUT_FIELDS = {"sc_user_permission_group_ids", "sc_user_role_group_ids"}
_NONSTANDARD_USER_IMPORT_ROLE_FIELDS = _LEGACY_GROUP_INPUT_FIELDS | {
    "groups_id",
    "sc_business_role_ids",
    "sc_business_role_selection_ids",
}


def _includes_company_level_records(model_name, strategies):
    return model_name in _COMPANY_LEVEL_ROLE_MODELS and strategies == _OPERATION_STRATEGIES


class ResGroups(models.Model):
    _inherit = "res.groups"

    sc_assignable_user_permission = fields.Boolean(string="可由用户配置管理员分配的角色", default=False, index=True)
    sc_business_capability_selectable = fields.Boolean(
        string="可作为企业角色业务能力",
        default=False,
        index=True,
    )
    sc_business_capability_code = fields.Char(
        string="业务能力编码",
        copy=False,
    )
    sc_business_capability_label = fields.Char(
        string="业务能力名称",
    )
    sc_business_capability_description = fields.Text(
        string="业务能力说明",
    )
    sc_business_capability_surface = fields.Char(
        string="业务办理面",
    )
    sc_business_capability_sequence = fields.Integer(
        string="业务能力排序",
        default=100,
    )

class ResUsers(models.Model):
    _inherit = "res.users"

    sc_tenant_owner_company_authority = fields.Json(
        readonly=True, copy=False, groups="base.group_system",
    )

    def _sc_is_tenant_owner(self):
        self.ensure_one()
        group_ids = self._sc_resolved_group_ids((TENANT_OWNER_GROUP,))
        return bool(self._sc_current_group_ids(group_ids))

    def _sc_authorized_company_ids(self):
        if self._sc_is_tenant_owner():
            return self._sc_tenant_owner_authorized_company_ids()
        return super()._sc_authorized_company_ids()

    def _get_company_ids(self):
        if self._sc_is_tenant_owner():
            # The native environment must see the same live subscription and
            # registration ceiling, including calls without a company context.
            return tuple(self._sc_tenant_owner_authorized_company_ids())
        return super()._get_company_ids()

    def _sc_tenant_owner_authorized_company_ids(self):
        company_ids = super()._sc_authorized_company_ids()
        if not company_ids:
            return []
        tenant_key = self.env["ir.config_parameter"].sudo().get_param("sc.tenant.bound_tenant_key")
        if not tenant_key:
            return []
        registrations = self.env["sc.tenant.company.registration"].sudo().search(
            registration_scope_domain(company_ids, (CUSTOMER_PURPOSE,))
            + [("tenant_key", "=", tenant_key), ("company_id.active", "=", True)]
        )
        registered_ids = registrations.company_id.ids
        return sorted(registered_ids) if self.sudo().company_id.id in registered_ids else []

    @api.model
    def _sc_bound_customer_tenant(self):
        return self.env["ir.config_parameter"].sudo().get_param("sc.tenant.bound_tenant_key")

    def _sc_registered_tenant_owner_company_ids(self, tenant_key, *, include_archived=False):
        self.ensure_one()
        home = self.sudo().company_id
        if not tenant_key or tenant_key != self._sc_bound_customer_tenant() or not home:
            return []
        registration = self.env["sc.tenant.company.registration"].sudo()
        domain = [
            ("tenant_key", "=", tenant_key),
            ("data_purpose", "=", CUSTOMER_PURPOSE),
            ("active", "=", True),
            ("company_id.is_platform_bootstrap_company", "=", False),
        ]
        if not include_archived:
            domain.append(("company_id.active", "=", True))
        company_ids = registration.search(domain).company_id.ids
        return sorted(company_ids) if home.id in company_ids else []

    def _sc_license_tenant_owner_company_ids(self, company_ids):
        home = self.sudo().company_id
        if home.id not in company_ids:
            return []
        plan = self.env["sc.entitlement"].sudo()._resolve_plan(home)
        return company_ids if plan and plan.active and plan.multi_company_enabled else home.ids

    def _sc_company_ids_after_tenant_owner_change(self, projected_group_ids, *, tenant_key):
        if self._sc_resolved_group_ids((TENANT_OWNER_GROUP,)) & projected_group_ids:
            return self._sc_license_tenant_owner_company_ids(
                self._sc_registered_tenant_owner_company_ids(tenant_key),
            )
        user = self.sudo()
        state = user.sc_tenant_owner_company_authority
        if not state:
            return super()._sc_authorized_company_ids()
        return self._sc_license_tenant_owner_company_ids(state["independent"])

    def _sc_update_tenant_owner_company_source(self, source, tenant_key, *, remove=False):
        self.ensure_one()
        user = self.sudo()
        state = user.sc_tenant_owner_company_authority
        if state and state["tenant_key"] != tenant_key:
            raise AccessError("TENANT_OWNER_COMPANY_SOURCE_MISMATCH")
        if remove and (not state or source not in state["sources"]):
            raise AccessError("TENANT_OWNER_COMPANY_SOURCE_MISSING")
        if not state:
            state = {"tenant_key": tenant_key, "sources": [], "independent": sorted(user.company_ids.ids)}
        sources = set(state["sources"])
        if remove:
            sources.remove(source)
        else:
            sources.add(source)
        user._sc_project_tenant_owner_company_authority(dict(state, sources=sorted(sources)))

    def _sc_project_tenant_owner_company_authority(self, state):
        self.ensure_one()
        user = self.sudo()
        current = set(user.company_ids.ids)
        if "projected" in state and current != set(state["projected"]):
            raise AccessError("TENANT_OWNER_COMPANY_PROJECTION_DRIFT")
        active = bool(state["sources"])
        # Archiving limits live access, while active tenant registration
        # still owns the underlying membership needed after reactivation.
        desired = set(
            user._sc_registered_tenant_owner_company_ids(state["tenant_key"], include_archived=True)
            if active else state["independent"]
        )
        # Native res.users requires its home company to remain a member. An
        # invalid home is still denied by the current tenant and purpose checks.
        desired.add(user.company_id.id)
        next_state = dict(state, projected=sorted(desired)) if active else False
        values = {}
        if next_state != user.sc_tenant_owner_company_authority:
            values[_TENANT_OWNER_COMPANY_AUTHORITY] = next_state
        if current != desired:
            values["company_ids"] = [
                *(Command.unlink(company_id) for company_id in sorted(current - desired)),
                *(Command.link(company_id) for company_id in sorted(desired - current)),
            ]
        if values:
            super(ResUsers, user).write(values)

    @api.model
    def _sc_refresh_tenant_owner_company_memberships(self, tenant_key):
        if not tenant_key or tenant_key != self._sc_bound_customer_tenant():
            return
        owners = self.sudo().with_context(active_test=False).search([
            (_TENANT_OWNER_COMPANY_AUTHORITY, "!=", False),
        ], order="id")
        owners._sc_lock_group_authority()
        owners.invalidate_recordset([_TENANT_OWNER_COMPANY_AUTHORITY, "company_ids", "company_id"])
        for owner in owners:
            state = owner.sc_tenant_owner_company_authority
            if state and state["tenant_key"] == tenant_key:
                owner._sc_project_tenant_owner_company_authority(state)

    def _sc_write_independent_tenant_owner_companies(self, values):
        self.ensure_one()
        user = self.sudo()
        state = user.sc_tenant_owner_company_authority
        projected = set(state["projected"])
        independent = set(state["independent"])
        if values.get("company_id", user.company_id.id) != user.company_id.id:
            raise AccessError("TENANT_OWNER_HOME_COMPANY_MANAGED")
        for command in values["company_ids"]:
            if command[0] == Command.LINK:
                independent.add(command[1])
            elif command[0] == Command.UNLINK:
                independent.discard(command[1])
            elif command[0] == Command.SET:
                desired = set(command[2])
                # The native editor can echo projected members. Retain only
                # explicit additions and removals of independent membership.
                independent = (independent - (projected - desired)) | (desired - projected)
            else:
                raise AccessError("TENANT_OWNER_COMPANY_MEMBERSHIP_COMMAND_REQUIRED")
        if user.company_id.id not in independent:
            raise AccessError("TENANT_OWNER_HOME_COMPANY_MANAGED")
        rest = dict(values)
        rest.pop("company_ids")
        result = super(ResUsers, self).write(rest) if rest else True
        user._sc_project_tenant_owner_company_authority(dict(state, independent=sorted(independent)))
        return result

    @api.model
    def get_import_templates(self):
        file_name = "sc_user_import_template.csv"
        with file_open(f"smart_construction_core/static/csv/{file_name}", "rb") as template:
            encoded = b64encode(template.read()).decode("ascii")
        return [{
            "label": _("建筑企业系统用户批量导入模板"),
            "file_name": file_name,
            "template": f"data:text/csv;charset=utf-8;base64,{encoded}",
        }]

    phone = fields.Char(string="手机号")
    sc_runtime_company_maintainable = fields.Boolean(
        string="公司内部人员可维护",
        compute="_compute_sc_runtime_company_maintainable",
        search="_search_sc_runtime_company_maintainable",
    )

    sc_user_role_group_ids = fields.Many2many(
        "res.groups",
        "sc_runtime_user_role_group_rel",
        "user_id",
        "group_id",
        string="用户角色",
        compute="_compute_sc_user_role_group_ids",
        store=False,
        readonly=True,
    )
    sc_business_role_ids = fields.Many2many(
        "sc.business.role",
        string="企业业务角色",
        compute="_compute_sc_business_role_ids",
        store=False,
    )
    sc_business_role_selection_ids = fields.Many2many(
        "sc.business.role",
        string="选择企业角色",
        compute="_compute_sc_business_role_selection_ids",
        inverse="_inverse_sc_business_role_selection_ids",
        store=False,
    )
    sc_business_role_codes = fields.Char(
        string="企业角色编码",
        compute="_compute_sc_business_role_codes",
        inverse="_inverse_sc_business_role_codes",
        readonly=False,
    )
    sc_runtime_admin_position = fields.Selection(
        [("business_config_admin", "业务配置管理员")],
        string="管理岗位",
        compute="_compute_sc_runtime_admin_position",
        readonly=True,
    )
    sc_business_role_authorization_state = fields.Selection(
        [
            ("none", "未分配"),
            ("draft", "未提交"),
            ("processing", "办理中"),
            ("pending", "待审批"),
            ("active", "已生效"),
            ("rejected", "已驳回"),
            ("failed", "未生效"),
            ("revoked", "已撤销"),
            ("mixed", "多种状态"),
        ],
        string="角色授权状态",
        compute="_compute_sc_business_role_authorization",
        store=False,
    )
    sc_business_role_authorization_summary = fields.Text(
        string="角色授权结果",
        compute="_compute_sc_business_role_authorization",
        store=False,
    )

    def _sc_active_business_role_assignments(self):
        self.ensure_one()
        return self.env["sc.user.role.assignment"].sudo().search([
            ("user_id", "=", self.id),
            ("state", "=", "active"),
        ])

    def _sc_business_role_scope_rows(self, version_overrides=None):
        """Return active role assignments with optional version overrides."""
        self.ensure_one()
        overrides = version_overrides or {}
        rows = []
        seen_assignment_ids = set()
        for assignment in self._sc_active_business_role_assignments():
            seen_assignment_ids.add(assignment.id)
            version = (
                overrides.get(assignment.id, assignment.version_id)
                if assignment.id in overrides
                else assignment.version_id
            )
            if version:
                rows.append((assignment, version))
        Assignment = self.env["sc.user.role.assignment"].sudo()
        for assignment_id, version in overrides.items():
            if assignment_id in seen_assignment_ids or not version:
                continue
            assignment = Assignment.browse(assignment_id).exists()
            if assignment.user_id == self:
                rows.append((assignment, version))
        return rows

    def _sc_has_enforced_role_scope(self, *, excluded_assignment_ids=(), group_ids=None):
        assignments = self.env["sc.user.role.assignment"].sudo().search_count([
            ("user_id", "=", self.id),
            ("state", "in", ("active", "revoked")),
            ("id", "not in", list(excluded_assignment_ids)),
        ], limit=1)
        if assignments:
            return True
        if group_ids is None:
            return self.sudo().has_group(_BUSINESS_CONFIG_ADMIN_GROUP)
        return bool(set(group_ids) & self._sc_resolved_group_ids((_BUSINESS_CONFIG_ADMIN_GROUP,)))

    def _sc_business_role_grants(self, version_overrides=None, *, licensed_company_ids=None):
        """Pair each published ACL with that same assignment's company and strategy."""
        if licensed_company_ids is None:
            licensed_company_ids = self._sc_authorized_company_ids()
        licensed_companies = set(licensed_company_ids)
        for assignment, version in self._sc_business_role_scope_rows(version_overrides):
            if (assignment.role_id.source_key or assignment.role_id.code) == "business_config_admin":
                continue
            companies = licensed_companies
            if version.company_scope_mode != "authorized_companies":
                companies = licensed_companies & {assignment.company_id.id}
            strategies = (
                _OPERATION_STRATEGIES if version.operation_strategy_scope == "all"
                else (version.operation_strategy_scope,)
            )
            if companies:
                facts = version.sudo().authority_snapshot
                if version.state == "draft":
                    facts = version.sudo()._resolve_authority()
                yield sorted(companies), strategies, facts

    def _sc_business_role_scope_by_company(self, version_overrides=None, *, enforced=None, licensed_company_ids=None):
        if licensed_company_ids is None:
            licensed_company_ids = self._sc_authorized_company_ids()
        scopes = {}
        for companies, strategies, _facts in self._sc_business_role_grants(
            version_overrides, licensed_company_ids=licensed_company_ids,
        ):
            for company_id in companies:
                scopes.setdefault(company_id, set()).update(strategies)
        if enforced is None:
            enforced = bool(version_overrides) or self._sc_has_enforced_role_scope()
        if not scopes and not enforced:
            return {company_id: set(_OPERATION_STRATEGIES) for company_id in licensed_company_ids}
        return scopes

    def _sc_business_role_company_ids(self, company_id=0, version_overrides=None):
        scopes = self._sc_business_role_scope_by_company(version_overrides)
        return sorted(key for key in scopes if not company_id or key == int(company_id))

    def _sc_business_role_operation_strategies(self, company_id=0, version_overrides=None):
        scopes = self._sc_business_role_scope_by_company(version_overrides)
        return sorted({
            strategy
            for key, strategies in scopes.items()
            if not company_id or key == int(company_id)
            for strategy in strategies
        })

    def _sc_role_scope_native_acls(self, model_name=None):
        # Odoo's contact task ACL follows internal identity. It does not give
        # an unrelated enterprise role a construction task capability.
        internal_group = self.env.ref("base.group_user")
        return {
            (row.id, row.model_id.model, row.group_id.id): (
                row.perm_read, row.perm_write, row.perm_create, row.perm_unlink,
            )
            for row in self.env["ir.model.access"].sudo().search([
                ("active", "=", True),
                ("model_id.model", "in", [model_name] if model_name else list(_ROLE_SCOPED_MODELS)),
                ("group_id", "!=", False),
            ])
            if row.model_id.model != "project.task" or row.group_id != internal_group
        }

    def _sc_business_role_effective_scope(self, version_overrides=None, *, enforced=None, licensed_company_ids=None):
        self.ensure_one()
        if licensed_company_ids is None:
            licensed_company_ids = self._sc_authorized_company_ids()
        scopes = self._sc_business_role_scope_by_company(
            version_overrides, enforced=enforced, licensed_company_ids=licensed_company_ids,
        )
        role_operations = {}
        native_acls = self._sc_role_scope_native_acls()
        for companies, strategies, facts in self._sc_business_role_grants(
            version_overrides, licensed_company_ids=licensed_company_ids,
        ):
            acl_rows = [(model_name, permissions, native_acls[(acl_id, model_name, group_id)])
                        for acl_id, model_name, group_id, *permissions in facts.get("acl", ())
                        if (acl_id, model_name, group_id) in native_acls]
            readable_models = {model_name for model_name, published, live in acl_rows if published[0] and live[0]}
            for model_name, permissions, native_permissions in acl_rows:
                parent_path = _ROLE_SCOPED_MODELS[model_name][2]
                if parent_path:
                    relation = self.env[model_name]._fields[parent_path]
                    if relation.required and relation.comodel_name not in readable_models:
                        continue
                scopes_for_grant = strategies
                if _includes_company_level_records(model_name, strategies):
                    # This scope requires one fully qualified grant and cannot
                    # be derived from the union of project strategies.
                    scopes_for_grant += ("company_without_project",)
                for mode, published, current in zip(_ROLE_SCOPE_MODES, permissions, native_permissions):
                    if published and current:
                        role_operations.setdefault(model_name, {}).setdefault(mode, set()).update(
                            (company_id, scope) for company_id in companies for scope in scopes_for_grant
                        )
        return {
            "company_ids": sorted(scopes),
            "operation_strategies": sorted(set().union(*scopes.values())),
            "company_operation_strategies": {
                str(company_id): sorted(scopes[company_id]) for company_id in sorted(scopes)
            },
            "model_operation_scopes": {
                model_name: {mode: sorted([list(pair) for pair in modes[mode]]) for mode in sorted(modes)}
                for model_name, modes in sorted(role_operations.items())
            },
        }

    @api.model
    def _sc_initialize_account_defaults(self, defaults):
        """Seed native defaults only; never rewrite existing accounts or overrides."""
        if set(defaults) - {"lang", "tz"}:
            raise ValidationError(_("账号初始化只允许语言和时区默认值。"))
        Default = self.env["ir.default"].sudo()
        for name, value in defaults.items():
            if Default._get("res.users", name) is not None:
                continue
            if name == "lang":
                self.env["res.lang"].sudo()._activate_lang(value)
            Default.set("res.users", name, value)
        return True

    @api.model
    def _sc_internal_group(self):
        return self.env.ref("smart_construction_core.group_sc_cap_internal_identity", raise_if_not_found=False)

    @api.model
    def _sc_assignable_groups(self):
        return self.env["res.groups"].sudo().search([("sc_assignable_user_permission", "=", True)])

    @api.model
    def _sc_runtime_privileged_groups(self):
        xmlids = (
            "base.group_system",
            "smart_construction_core.group_sc_cap_config_admin",
            "smart_core.group_smart_core_admin",
            "smart_core.group_smart_core_tenant_payload_importer",
            TENANT_OWNER_GROUP,
        )
        return self.env["res.groups"].sudo().browse([
            group.id
            for xmlid in xmlids
            if (group := self.env.ref(xmlid, raise_if_not_found=False))
        ])

    @api.model
    def _sc_runtime_company_maintainable_user_ids(self):
        request_user = self.env.user
        internal_group = self.env.ref("base.group_user", raise_if_not_found=False)
        if not internal_group:
            return []
        template_user = self.env.ref("base.default_user", raise_if_not_found=False)
        domain = [
            ("share", "=", False),
            ("login", "!=", False),
            ("company_id", "in", self.env.user._sc_authorized_company_ids()),
            ("groups_id", "in", [internal_group.id]),
        ]
        if template_user:
            domain.append(("id", "!=", template_user.id))
        privileged = self._sc_runtime_privileged_groups()
        if privileged:
            domain.append(("groups_id", "not in", privileged.ids))
        user_ids = set(self.sudo().with_context(active_test=False).search(domain).ids)
        if (
            not request_user.share
            and request_user.login
            and request_user.has_group(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
            and request_user.company_id.id
            in request_user._sc_authorized_company_ids()
            and internal_group.id in request_user.groups_id.ids
            and (not template_user or request_user.id != template_user.id)
        ):
            user_ids.add(request_user.id)
        # The provisioning record and managed authorization history survive
        # withdrawal of the operator's temporary importer group.
        identities = self.env["ir.model.data"].sudo().search([
            ("model", "=", "res.users"),
            ("module", "=", tenant_payload_operator.__name__),
            ("noupdate", "=", True),
            ("res_id", "in", sorted(user_ids)),
        ])
        # Existing managed batches identify operators provisioned before the platform recorded its marker.
        managed_changes = self.env["sc.business.role.change"].sudo().search([
            ("authority_source", "in", MANAGED_GRANT_SOURCES),
            ("first_authorization_executor_id", "in", sorted(user_ids)),
        ])
        user_ids.difference_update(identities.mapped("res_id"))
        user_ids.difference_update(managed_changes.first_authorization_executor_id.ids)
        return sorted(user_ids)

    @api.depends_context("uid", "allowed_company_ids")
    def _compute_sc_runtime_company_maintainable(self):
        maintainable_ids = set(self._sc_runtime_company_maintainable_user_ids())
        for user in self:
            user.sc_runtime_company_maintainable = user.id in maintainable_ids

    @api.model
    def _search_sc_runtime_company_maintainable(self, operator, value):
        maintainable_ids = self._sc_runtime_company_maintainable_user_ids()
        positive = operator in ("=", "==") and bool(value) or operator in ("!=", "<>") and not bool(value)
        return [("id", "in" if positive else "not in", maintainable_ids)]

    def _sc_check_runtime_user_management_targets(self):
        maintainable_ids = set(self._sc_runtime_company_maintainable_user_ids())
        if any(user.id not in maintainable_ids for user in self):
            raise ValidationError(_("只能维护当前公司范围内的非特权内部用户。"))

    @api.depends("groups_id", "sc_group_authority_state")
    def _compute_sc_user_role_group_ids(self):
        assignable = self._sc_assignable_groups()
        for user in self:
            try:
                roots = user._sc_explicit_group_roots(lock=False)
                roles = assignable.browse(sorted(roots)) & assignable
            except GroupAuthorityGap:
                # Historical effective-role display only; never accepted as assignment provenance.
                roles = user.groups_id & assignable
            user.sc_user_role_group_ids = roles

    @api.depends("sc_group_authority_state")
    def _compute_sc_business_role_ids(self):
        Assignment = self.env["sc.user.role.assignment"].sudo()
        for user in self:
            user.sc_business_role_ids = Assignment.search([
                ("user_id", "=", user.id),
                ("state", "=", "active"),
            ]).role_id

    def _sc_business_role_assignment_rows(self):
        self.ensure_one()
        Assignment = self.env["sc.user.role.assignment"].sudo()
        assignments = Assignment.search([
            ("user_id", "=", self.id),
            ("company_id", "in", (self.company_id | self.env.company).ids),
            ("state", "in", ["active", "draft", "revoked"]),
        ], order="id")
        if not assignments:
            return []
        change_by_assignment = {}
        Change = self.env["sc.business.role.change"].sudo()
        changes = Change.search([
            ("assignment_ids", "in", assignments.ids),
        ], order="id desc")
        for change in changes:
            for assignment in change.assignment_ids:
                change_by_assignment.setdefault(assignment.id, []).append(change)
        rows = []
        for assignment in assignments:
            change = Change
            state = assignment.state
            operations = ("revoke", "migrate") if state == "active" else ("grant",)
            for candidate in change_by_assignment.get(assignment.id, []):
                if candidate.state == "done":
                    break
                if (
                    candidate.operation not in operations
                    or candidate.state not in ("preview", "failed")
                    or not candidate.approval_progress_text
                ):
                    continue
                if candidate.state == "failed" or candidate.queue_state == "failed":
                    status = "failed"
                elif candidate.validation_status == "rejected":
                    status = "rejected"
                elif candidate.queue_state == "queued" or candidate.validation_status == "validated":
                    status = "processing"
                else:
                    status = "pending"
                if not change or status in ("pending", "processing"):
                    change, state = candidate, status
                if status in ("pending", "processing"):
                    break
            if change:
                effect = {
                    "active": _("已生效"),
                    "revoked": _("已撤销"),
                    "draft": _("未生效"),
                }[assignment.state]
                operation = {
                    "grant": _("重新授权") if assignment.state == "revoked" else _("授权"),
                    "revoke": _("撤销"),
                    "migrate": _("职责更新"),
                }[change.operation]
                label = _(
                    "%(effect)s；%(operation)s%(progress)s",
                    effect=effect,
                    operation=operation,
                    progress=change.approval_progress_text,
                )
            else:
                label = {
                    "active": _("已生效"),
                    "revoked": _("已撤销"),
                    "draft": (
                        _("未提交，需其他授权管理员办理")
                        if self.env.uid == self.id else _("未提交")
                    ),
                }[state]
            rows.append({
                "assignment": assignment,
                "role": assignment.role_id,
                "state": state,
                "state_label": label,
                "change": change,
            })
        return rows

    @api.depends("sc_group_authority_state")
    def _compute_sc_business_role_selection_ids(self):
        Role = self.env["sc.business.role"]
        for user in self:
            user.sc_business_role_selection_ids = Role.browse([
                row["role"].id
                for row in user._sc_business_role_assignment_rows()
                if row["assignment"].company_id == user.company_id
                and row["assignment"].state in ("active", "draft")
            ])

    @api.depends("sc_group_authority_state")
    def _compute_sc_business_role_codes(self):
        for user in self:
            user.sc_business_role_codes = ",".join(sorted({
                str(role.code or "").strip()
                for role in user.sc_business_role_selection_ids
                if str(role.code or "").strip()
            }))

    @api.depends("groups_id")
    def _compute_sc_runtime_admin_position(self):
        for user in self:
            user.sc_runtime_admin_position = (
                "business_config_admin" if user.id and user.has_group(_BUSINESS_CONFIG_ADMIN_GROUP) else False
            )

    @api.depends("sc_group_authority_state")
    @api.depends_context("uid")
    def _compute_sc_business_role_authorization(self):
        for user in self:
            rows = [
                row for row in user._sc_business_role_assignment_rows()
                if row["assignment"].company_id == user.company_id
            ]
            self_grant_advisory = (
                _("本人新增企业业务角色须由其他授权管理员办理。")
                if user.id and user.id == self.env.uid
                else False
            )
            if not rows:
                user.sc_business_role_authorization_state = "none"
                user.sc_business_role_authorization_summary = "\n".join(
                    line for line in (
                        _("未分配企业角色。"),
                        self_grant_advisory,
                    ) if line
                )
                continue
            states = {row["state"] for row in rows}
            overall = next(iter(states)) if len(states) == 1 else "mixed"
            user.sc_business_role_authorization_state = overall
            user.sc_business_role_authorization_summary = "\n".join(
                [
                    "%s：%s" % (row["role"].name, row["state_label"])
                    for row in rows
                ] + ([self_grant_advisory] if self_grant_advisory else [])
            )

    def _sc_extract_business_role_vals(self, vals, *, existing_user=False):
        selection = vals.pop("sc_business_role_selection_ids", None)
        codes = vals.pop("sc_business_role_codes", None)
        if selection is False:
            selection = []
        if _LEGACY_GROUP_INPUT_FIELDS.intersection(vals):
            raise ValidationError(_("用户权限请通过企业角色授权办理。"))
        if (
            selection is not None
            and codes not in (None, False, "")
        ):
            raise ValidationError(
                _("请只使用企业业务角色选择或角色编码中的一种方式。")
            )
        spec = {}
        if selection is not None:
            try:
                role_ids = sorted(apply_commands(set(), selection))
            except GroupAuthorityGap as error:
                raise ValidationError(
                    _("企业业务角色命令不合法：%s") % str(error)
                ) from error
            if existing_user:
                if role_ids:
                    raise ValidationError(
                        _("已创建用户的企业角色调整请通过角色授权办理。")
                    )
            elif role_ids:
                spec["role_ids"] = role_ids
        elif codes is not None:
            spec["codes"] = codes
        return spec

    def _inverse_sc_business_role_selection_ids(self):
        for user in self:
            desired = user.sc_business_role_selection_ids
            current = self.env["sc.business.role"].browse([
                row["role"].id
                for row in user._sc_business_role_assignment_rows()
                if row["assignment"].company_id == user.company_id
                and row["assignment"].state in ("active", "draft")
            ])
            removed = current - desired
            if removed:
                raise ValidationError(
                    _("已有角色不能从用户表单移除，请通过企业角色授权办理。")
                )
            self.env["sc.user.role.assignment"]._sc_submit_user_role_specs(
                user, [{"role_ids": desired.ids}],
            )

    def _inverse_sc_business_role_codes(self):
        for user in self:
            self.env["sc.user.role.assignment"]._sc_submit_user_role_specs(
                user, [{"codes": user.sc_business_role_codes}],
            )

    def action_sc_manage_business_roles(self):
        self.ensure_one()
        self._sc_check_runtime_user_management_targets()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "smart_construction_core.action_user_role_assignment"
        )
        menu = self.env.ref(
            "smart_construction_core.menu_user_role_assignment"
        )
        tree = self.env.ref(
            "smart_construction_core.view_sc_user_business_role_assignment_tree"
        )
        form = self.env.ref(
            "smart_construction_core.view_sc_user_business_role_assignment_form"
        )
        action.update({
            "name": _("企业角色分配 · %s", self.display_name),
            "activity_scope": self._sc_role_assignment_activity_scope(
                self.env.company.id, self.env.companies.ids,
            ),
            "res_model": "sc.user.role.assignment",
            "view_mode": "tree,form",
            "views": [(tree.id, "tree"), (form.id, "form")],
            "domain": [("user_id", "=", self.id)],
            "context": {
                **self.env.context,
                "default_user_id": self.id,
                "uid": self.env.uid,
                "active_test": False,
                "create": self.id != self.env.uid,
                "sc_runtime_user_management": True,
            },
            "menu_xmlid": "smart_construction_core.menu_user_role_assignment",
            "menu_id": menu.id,
            "target": "current",
        })
        return action

    def _sc_role_assignment_activity_scope(self, company_id, allowed_company_ids):
        self.ensure_one()
        company_set = ".".join(map(str, sorted(set(allowed_company_ids))))
        company_identity = sha256(company_set.encode("ascii")).hexdigest()
        return f"enterprise-role-assignment:{company_id}:{self.id}:{company_identity}"

    @api.model
    def _sc_runtime_user_management_allowed(self):
        return bool(
            (self.env.context.get("sc_runtime_user_management")
             or (not self.env.su and not self.env.user.has_group("base.group_system")))
            and self.env.user.has_group(_BUSINESS_CONFIG_ADMIN_GROUP)
        )

    @api.model
    def _sc_relational_ids_after_commands(self, commands, initial_ids=None):
        if commands is None:
            return set(initial_ids or [])
        try:
            # Only membership edits: never pass related-record CRUD into sudo.
            return apply_commands(set(initial_ids or []), commands)
        except GroupAuthorityGap as error:
            raise ValidationError(_("公司访问范围只能关联或移除已有公司，关系命令不合法。")) from error

    @api.model
    def _sc_check_managed_contact_fields(self, fields):
        if "phone" in fields:
            raise ValidationError(_("旧账号手机号已停止维护，请使用手机号（mobile）。"))
        if {"work_phone", "mobile_phone", "work_email"}.intersection(fields):
            raise ValidationError(_("系统用户入口不支持写入这些联系方式。工作电话请在当前公司的员工档案中维护。"))

    @api.model
    def _sc_runtime_user_safe_vals(self, vals, existing_user=False):
        self._sc_check_managed_contact_fields(vals)
        allowed_fields = {
            "login",
            "name",
            "active",
            "mobile",
            "email",
            "company_id",
            "company_ids",
            "password",
            "image_1920",
            "lang",
            "tz",
            "sc_personnel_department_id",
            "sc_personnel_job_id",
            "sc_personnel_active",
        }
        safe_vals = {key: vals[key] for key in allowed_fields if key in vals}
        safe_vals["share"] = False

        allowed_company_ids = set(self.env.user._sc_authorized_company_ids())
        initial_company_ids = set(existing_user.company_ids.ids) if existing_user else set()
        target_company_ids = self._sc_relational_ids_after_commands(
            vals.get("company_ids"), initial_ids=initial_company_ids
        )
        if target_company_ids - allowed_company_ids:
            raise ValidationError(_("不能授予当前管理员公司范围之外的多公司权限。"))
        company_id = int(vals.get("company_id") or (existing_user.company_id.id if existing_user else self.env.company.id))
        if company_id not in allowed_company_ids:
            raise ValidationError(_("所属公司必须位于当前管理员的公司范围内。"))
        if ("company_ids" in vals or (existing_user and "company_id" in vals)) and company_id not in target_company_ids:
            raise ValidationError(_("所属公司必须包含在用户的多公司访问范围内。"))
        if not existing_user and "company_ids" not in vals:
            safe_vals["company_ids"] = [(6, 0, [company_id])]

        for field_name, model_name in (
            ("sc_personnel_department_id", "hr.department"),
            ("sc_personnel_job_id", "hr.job"),
        ):
            related_id = vals.get(field_name)
            if related_id is None or related_id is False or related_id == 0:
                continue
            if type(related_id) is not int or related_id <= 0:
                raise ValidationError(_("部门或岗位引用不合法。"))
            related = self.env[model_name].browse(related_id).exists()
            if not related:
                raise ValidationError(_("部门或岗位不存在。"))
            related.check_access_rights("read")
            related.check_access_rule("read")
            if related.company_id and related.company_id != self.env.company:
                raise ValidationError(_("部门或岗位必须属于人员所属公司。"))

        if not existing_user:
            internal_group = self._sc_internal_group()
            if internal_group:
                safe_vals["groups_id"] = [(4, internal_group.id)]

        if not existing_user and self._sc_is_user_import():
            if safe_vals.get("active", True) and not email_normalize(safe_vals.get("email") or ""):
                raise ValidationError(_("启用的导入账号必须填写有效邮箱，以接收首次登录邀请。"))
        elif not existing_user and not safe_vals.get("password"):
            safe_vals["password"] = self._sc_runtime_initial_password()
        return safe_vals

    @api.model
    def _sc_runtime_initial_password(self):
        password = self.env.context.get("sc_default_initial_password")
        if not password:
            raise ValidationError(_("创建用户必须通过受控运行时提供初始密码。"))
        return password

    @api.model
    def _sc_runtime_user_sudo_context(self):
        # Defaults are client input too: never let ORM defaults reintroduce
        # fields excluded from the validated payload at a sudo boundary.
        context = {key: value for key, value in self.env.context.items()
                   if not key.startswith("default_")}
        context.update(sc_runtime_user_management_sudo=True, no_reset_password=True)
        return context

    def _sc_is_user_import(self):
        return self.env.context.get("sc_runtime_user_import") is _USER_IMPORT

    def _sc_queue_import_invitations(self):
        users = self.sudo().filtered("active")
        if not users:
            return
        users.partner_id.signup_prepare(
            signup_type="reset",
            expiration=fields.Datetime.now() + timedelta(days=1),
        )
        template = self.env.ref("auth_signup.set_password_email").sudo()
        for user in users:
            template.send_mail(user.id, force_send=False, raise_exception=True)

    @api.model
    def _sc_check_user_import_company(self, vals, user=False):
        company = self.env.company
        company_id = int(vals.get("company_id") or (user.company_id.id if user else company.id))
        company_ids = self._sc_relational_ids_after_commands(
            vals.get("company_ids"), initial_ids=user.company_ids.ids if user else [company.id],
        )
        allowed_scope = set(user.company_ids.ids) if user else {company.id}
        if (
            company_id != company.id
            or (user and user.company_id != company)
            or company_ids != allowed_scope
        ):
            raise ValidationError(_("只能导入当前企业的系统用户，且不能通过导入修改公司范围。"))
        if vals.get("password"):
            raise ValidationError(_("导入账号通过登录邀请设置密码。"))

    @api.model_create_multi
    def create(self, vals_list):
        if any(_TENANT_OWNER_COMPANY_AUTHORITY in vals for vals in vals_list):
            raise AccessError("TENANT_OWNER_COMPANY_AUTHORITY_MANAGED")
        cleaned_vals_list = []
        role_specs = []
        for raw_vals in vals_list:
            vals = dict(raw_vals or {})
            role_specs.append(
                self._sc_extract_business_role_vals(
                    vals,
                    existing_user=False,
                )
            )
            if self._sc_is_user_import():
                self._sc_check_user_import_company(vals)
                vals.setdefault("company_id", self.env.company.id)
            cleaned_vals_list.append(vals)
        has_roles = any(role_specs)
        delegated = self.env.su and self.env.context.get("sc_runtime_user_management_sudo")
        with self.env.cr.savepoint():
            if self._sc_runtime_user_management_allowed() and not delegated:
                if any(vals.get("sc_project_member_assignment_ids") for vals in cleaned_vals_list):
                    raise ValidationError(_("请先保存人员，再维护项目成员授权。"))
                self.check_access_rights("create")
                safe_vals_list = [
                    self._sc_runtime_user_safe_vals(vals)
                    for vals in cleaned_vals_list
                ]
                # A create rule can depend on the resulting record. Keep the
                # delegated creation and role requests in one transaction.
                users = self.sudo().with_context(
                    self._sc_runtime_user_sudo_context()
                ).create(safe_vals_list).with_env(self.env)
                users.check_access_rule("create")
            else:
                internal_group = self._sc_internal_group()
                for vals in cleaned_vals_list:
                    if vals.get("share"):
                        continue
                    commands = list(vals.get("groups_id") or [])
                    if internal_group and (not commands or self.env.context.get("sc_runtime_user_management")):
                        commands.append((4, internal_group.id))
                    if commands:
                        vals["groups_id"] = commands
                    if (
                        self.env.context.get("sc_runtime_user_management")
                        and not self._sc_is_user_import()
                        and not vals.get("password")
                    ):
                        vals["password"] = self._sc_runtime_initial_password()
                users = super().create(cleaned_vals_list).with_env(self.env)
            if has_roles:
                self.env["sc.user.role.assignment"]._sc_submit_user_role_specs(users, role_specs)
            if self._sc_is_user_import() and not delegated:
                users._sc_queue_import_invitations()
            return users

    def write(self, vals):
        if _TENANT_OWNER_COMPANY_AUTHORITY in vals:
            raise AccessError("TENANT_OWNER_COMPANY_AUTHORITY_MANAGED")
        # Preserve native self-service, whose field set and checks are server-owned.
        if (not self.env.su and self.ids == [self.env.uid]
                and set(vals).issubset(self.SELF_WRITEABLE_FIELDS)):
            if self.env.context.get("sc_runtime_user_management") and self._sc_runtime_user_management_allowed():
                self._sc_check_managed_contact_fields(vals)
            return super().write(vals)
        cleaned_vals = dict(vals or {})
        role_spec = self._sc_extract_business_role_vals(
            cleaned_vals,
            existing_user=bool(self.ids),
        )
        with self.env.cr.savepoint():
            if self._sc_runtime_user_management_allowed() and not (
                self.env.su
                and self.env.context.get("sc_runtime_user_management_sudo")
            ):
                self.check_access_rights("write")
                self.check_access_rule("write")
                self._sc_check_runtime_user_management_targets()
                assignment_commands = cleaned_vals.pop("sc_project_member_assignment_ids", None)
                if assignment_commands is not None and len(self) != 1:
                    raise ValidationError(_("项目成员授权必须逐个人员维护。"))
                membership = self.env["sc.project.member.assignment"]
                for user in self:
                    if self._sc_is_user_import():
                        self._sc_check_user_import_company(cleaned_vals, user)
                    safe_vals = self._sc_runtime_user_safe_vals(
                        dict(cleaned_vals),
                        existing_user=user,
                    )
                    prepared_assignments = membership._sc_prepare_runtime_project_assignment_commands(
                        user,
                        assignment_commands,
                    )
                    user.sudo().with_context(
                        self._sc_runtime_user_sudo_context()
                    ).write(safe_vals)
                    membership._sc_apply_prepared_runtime_project_assignment_commands(prepared_assignments)
                result = True
            else:
                company_write = {"company_id", "company_ids"} & cleaned_vals.keys()
                tracked = self.sudo().filtered(_TENANT_OWNER_COMPANY_AUTHORITY) if company_write else self.browse()
                if tracked:
                    self.check_access_rights("write")
                    self.check_access_rule("write")
                    tenant_key = self._sc_bound_customer_tenant()
                    if tenant_key:
                        self.env["sc.tenant.company.registration"]._serialize_tenant_keys([tenant_key])
                    self._sc_lock_group_authority()
                    self.invalidate_recordset([_TENANT_OWNER_COMPANY_AUTHORITY, "company_ids", "company_id"])
                    for user in self:
                        if not user.sudo().sc_tenant_owner_company_authority:
                            super(ResUsers, user).write(cleaned_vals)
                            continue
                        if cleaned_vals.get("company_id", user.company_id.id) != user.company_id.id:
                            raise AccessError("TENANT_OWNER_HOME_COMPANY_MANAGED")
                        if "company_ids" in cleaned_vals:
                            user._sc_write_independent_tenant_owner_companies(cleaned_vals)
                        else:
                            super(ResUsers, user).write(cleaned_vals)
                    result = True
                else:
                    result = super().write(cleaned_vals)
            if role_spec:
                self.env["sc.user.role.assignment"]._sc_submit_user_role_specs(
                    self, [role_spec] * len(self),
                )
            return result

    @api.model
    def load(self, fields, data):
        if not self._sc_runtime_user_management_allowed():
            return super().load(fields, data)
        field_names = {fix_import_export_id_paths(path)[0] for path in fields if path}
        if "phone" in field_names:
            raise ValidationError(_("旧版导入列 phone 已停用，请下载新版系统用户导入模板并使用 mobile 列。"))
        self._sc_check_managed_contact_fields(field_names)
        if any(
            name in _NONSTANDARD_USER_IMPORT_ROLE_FIELDS
            or name.startswith(("in_group_", "sel_groups_"))
            for name in field_names
        ):
            raise ValidationError(
                _("系统用户导入只能使用企业角色编码（sc_business_role_codes）分配角色。")
            )
        if not self.env.context.get("import_file"):
            return super().load(fields, data)
        result = super(ResUsers, self.with_context(sc_runtime_user_import=_USER_IMPORT)).load(fields, data)
        ids = result.get("ids") or []
        if not ids:
            return result
        users = self.browse(ids).exists()
        messages = list(result.get("messages") or [])
        for user in users:
            messages.append({
                "type": "info",
                "message": _("%(login)s：%(state)s") % {
                    "login": user.login or "",
                    "state": (
                        user.sc_business_role_authorization_summary
                        or _("未分配企业角色。")
                    ),
                },
            })
        result["messages"] = messages
        return result


class IrRule(models.Model):
    _inherit = "ir.rule"

    @api.model
    def _compute_domain(self, model_name, mode="read"):
        native_domain, role_domains = self._sc_role_record_domains(model_name, mode)
        if role_domains is None:
            return native_domain
        return expression.AND([native_domain, expression.OR([domain for _grant, _groups, domain in role_domains])])

    def _sc_purchase_project_scope(self, model_name, company_id, strategies):
        if model_name == "purchase.order.line":
            return expression.OR([
                [("project_id", "=", False)],
                [("project_id.company_id", "=", company_id), ("project_id.operation_strategy", "in", strategies)],
            ])
        if model_name == "purchase.order":
            # A total includes every line. Evaluate all actual line projects
            # so an unreadable detail cannot silently disappear from this test.
            outside_projects = self.env["purchase.order.line"].sudo()._search([
                ("project_id", "!=", False), "|",
                ("project_id.company_id", "!=", company_id),
                ("project_id.operation_strategy", "not in", strategies),
            ])
            return [("order_line", "not in", outside_projects)]
        return []

    def _sc_contract_ledger_sources(self, model_name, grants):
        wrapper = {
            "sc.income.contract.ledger": "construction.contract.income",
            "sc.expense.contract.ledger": "construction.contract.expense",
        }[model_name]
        native_sources = []
        grant_sources = {}
        for target_name, source_name in (
            (wrapper, "construction.contract"),
            ("sc.general.contract", "sc.general.contract"),
        ):
            target = self.env[target_name].with_context(active_test=False)
            source = self.env[source_name].with_context(active_test=False)
            if not target.check_access_rights("read", False) or not source.check_access_rights("read", False):
                continue
            native, roles = self._sc_role_record_domains(source_name, grants=grants)
            source_type = [("source_model", "=", target_name)]
            for grant, _, role_domain in roles if roles is not None else [(None, (), [])]:
                ids = source._where_calc(expression.AND([native, role_domain]), active_test=False)
                if target_name != source_name:
                    ids = target._search([("contract_id", "in", ids)])
                domain = source_type + [("source_record_id", "in", ids)]
                native_sources.append(domain)
                grant_sources.setdefault(grant, []).append(domain)
        return expression.OR(native_sources), {
            grant: expression.OR(domains) for grant, domains in grant_sources.items()
        }

    @api.model
    def _sc_role_record_domains(self, model_name, mode="read", *, grants=None):
        """Pair each effective role's native groups with its native row bounds."""
        native_domain = super()._compute_domain(model_name, mode)
        scope = _ROLE_SCOPED_MODELS.get(model_name)
        if self.env.su or not scope:
            return native_domain, None

        company_path, project_path, parent_path = scope
        strategy_field = project_path + "operation_strategy"
        user = self.env.user
        enforced = grants is not None or user._sc_has_enforced_role_scope()
        grants = list(user._sc_business_role_grants()) if grants is None and enforced else grants
        ledger_sources = None
        if model_name in ("sc.income.contract.ledger", "sc.expense.contract.ledger"):
            sources, ledger_sources = self._sc_contract_ledger_sources(model_name, grants)
            native_domain = expression.AND([native_domain, sources])

        if parent_path:
            relation = self.env[model_name]._fields[parent_path]
            parent = self.env[relation.comodel_name]
            unlinked = expression.FALSE_DOMAIN if relation.required else [(parent_path, "=", False)]
            if parent.check_access_rights("read", raise_exception=False):
                parent_native, parent_roles = self._sc_role_record_domains(parent._name, grants=grants)
                native_domain = expression.AND([native_domain, expression.OR([
                    unlinked, [(parent_path, "any", parent_native)],
                ])])
            else:
                native_domain = expression.AND([native_domain, unlinked])
                parent_roles = []
            parent_domains = {grant: domain for grant, _groups, domain in parent_roles or ()}

        if not enforced:
            if model_name == "project.project":
                return expression.AND([native_domain, [
                    (company_path, "in", user._sc_authorized_company_ids()),
                    (strategy_field, "in", _OPERATION_STRATEGIES),
                ]]), None
            return native_domain, None

        native_groups = set(user.sudo().groups_id.ids)
        mode_index = _ROLE_SCOPE_MODES.index(mode)
        live_acls = {key for key, perms in user._sc_role_scope_native_acls(model_name).items() if perms[mode_index]}
        eval_context = self._eval_context()
        group_rules = [
            (set(rule.groups.ids), safe_eval(rule.domain_force, eval_context) if rule.domain_force else [])
            for rule in self._get_rules(model_name, mode=mode).sudo()
            if rule.groups
        ]
        scoped_domains = []
        for grant, (companies, strategies, facts) in enumerate(grants):
            if parent_path and relation.required and grant not in parent_domains:
                continue
            role_groups = {group_id for group_id, _implied in facts.get("graph", ())} & native_groups
            if not any(
                (acl_id, name, group_id) in live_acls and group_id in role_groups and permissions[mode_index]
                for acl_id, name, group_id, *permissions in facts.get("acl", ())
            ):
                continue
            anchors = []
            for company_id in companies:
                company_anchor = [(company_path, "=", company_id)]
                project_anchor = [(strategy_field, "in", strategies)]
                if project_path:
                    project_anchor.append((project_path + "company_id", "=", company_id))
                if _includes_company_level_records(model_name, strategies):
                    project_anchor = expression.OR([project_anchor, [(project_path.rstrip("."), "=", False)]])
                anchors.append(expression.AND([
                    company_anchor, project_anchor,
                    self._sc_purchase_project_scope(model_name, company_id, strategies),
                ]))
            applicable_rules = [domain for groups, domain in group_rules if groups & role_groups]
            scoped_domains.append((grant, role_groups, expression.AND([
                expression.OR(anchors),
                variation_handling_scope_domain(self.env, facts) if model_name == "sc.site.variation" else [],
                ledger_sources.get(grant, expression.FALSE_DOMAIN) if ledger_sources is not None else [],
                expression.OR(applicable_rules) if applicable_rules else [],
                expression.OR([
                    unlinked, [(parent_path, "any", parent_domains.get(grant, expression.FALSE_DOMAIN))],
                ]) if parent_path else [],
            ])))

        # Configuration-only users need project identities for member assignments.
        # Mixed users use the business role's narrower project rules.
        if not grants and model_name == "project.project" and mode == "read" and user.has_group(_BUSINESS_CONFIG_ADMIN_GROUP):
            scoped_domains.append((None, set(), [("company_id", "in", user._sc_data_company_ids())]))
        return native_domain, scoped_domains
