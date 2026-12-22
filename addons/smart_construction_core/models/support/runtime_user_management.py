# -*- coding: utf-8 -*-
from datetime import timedelta
from uuid import uuid4

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.models import fix_import_export_id_paths
from odoo.tools import email_normalize
from odoo.addons.smart_core.security.group_assignment import GroupAuthorityGap, apply_commands


_USER_IMPORT = object()
_NONSTANDARD_USER_IMPORT_ROLE_FIELDS = {
    "groups_id",
    "sc_business_role_ids",
    "sc_business_role_selection_ids",
    "sc_user_permission_group_ids",
    "sc_user_role_group_ids",
}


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

    @api.model
    def get_import_templates(self):
        return [{
            "label": _("建筑企业系统用户批量导入模板"),
            "template": (
                "/smart_construction_core/static/csv/"
                "sc_user_import_template.csv"
            ),
        }]

    login = fields.Char(string="登录账号")
    name = fields.Char(string="姓名")
    phone = fields.Char(string="手机号")
    email = fields.Char(string="邮箱")
    sc_runtime_source_login = fields.Char(
        string="用户名",
        compute="_compute_sc_runtime_profile_fields",
        search="_search_sc_runtime_source_login",
    )
    sc_runtime_company_real_user = fields.Boolean(
        string="公司真实用户",
        compute="_compute_sc_runtime_company_real_user",
        search="_search_sc_runtime_company_real_user",
    )
    sc_runtime_user_managed = fields.Boolean(
        string="用户配置管理员维护",
        default=False,
        index=True,
        copy=False,
    )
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
        inverse="_inverse_sc_user_role_group_ids",
        store=False,
        readonly=True,
    )
    sc_user_permission_group_ids = fields.Many2many(
        "res.groups",
        string="用户权限组",
        compute="_compute_sc_user_role_group_ids",
        inverse="_inverse_sc_user_permission_group_ids",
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
    sc_business_role_authorization_state = fields.Selection(
        [
            ("none", "未分配"),
            ("active", "已生效"),
            ("pending", "待审批"),
            ("failed", "未生效"),
            ("mixed", "部分生效"),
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

    def _sc_business_role_company_ids(self, company_id=0, version_overrides=None):
        """Return companies where this user has an active role scope."""
        self.ensure_one()
        user_companies = set(self.company_ids.ids)
        rows = self._sc_business_role_scope_rows(version_overrides)
        if not rows:
            return sorted(user_companies)
        if any(
            version.company_scope_mode == "authorized_companies"
            for _assignment, version in rows
        ):
            return sorted(user_companies)
        assignment_companies = {
            assignment.company_id.id
            for assignment, _version in rows
            if assignment.company_id.id in user_companies
        }
        selected = int(company_id or 0)
        if selected:
            return [selected] if selected in assignment_companies else []
        return sorted(assignment_companies)

    def _sc_business_role_operation_strategies(
        self,
        company_id=0,
        version_overrides=None,
    ):
        """Return project operation strategies authorized by active role scope."""
        self.ensure_one()
        all_strategies = ["direct", "joint"]
        rows = self._sc_business_role_scope_rows(version_overrides)
        if not rows:
            return all_strategies
        selected = int(company_id or 0)
        applicable = [
            version
            for assignment, version in rows
            if (
                version.company_scope_mode
                == "authorized_companies"
                or not selected
                or assignment.company_id.id == selected
            )
        ]
        if not applicable:
            return []
        scopes = {version.operation_strategy_scope for version in applicable}
        if "all" in scopes:
            return all_strategies
        return [value for value in all_strategies if value in scopes]

    def _sc_business_role_effective_scope(self, version_overrides=None):
        self.ensure_one()
        company_ids = self._sc_business_role_company_ids(
            version_overrides=version_overrides,
        )
        return {
            "company_ids": company_ids,
            "operation_strategies": self._sc_business_role_operation_strategies(
                version_overrides=version_overrides,
            ),
            "company_operation_strategies": {
                str(company_id): self._sc_business_role_operation_strategies(
                    company_id=company_id,
                    version_overrides=version_overrides,
                )
                for company_id in company_ids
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

    def _compute_sc_runtime_profile_fields(self):
        for user in self:
            user.sc_runtime_source_login = (user.login or "").strip()

    @api.model
    def _search_sc_runtime_source_login(self, operator, value):
        if operator not in ("=", "!=", "like", "not like", "ilike", "not ilike"):
            operator = "ilike"
        return [("login", operator, value)]

    @api.model
    def _sc_runtime_company_real_user_ids(self):
        users = self.env["res.users"].sudo().with_context(active_test=False).search(
            [
                ("sc_runtime_user_managed", "=", True),
                ("share", "=", False),
                ("login", "!=", False),
            ]
        )
        return users.ids

    def _compute_sc_runtime_company_real_user(self):
        real_user_ids = set(self._sc_runtime_company_real_user_ids())
        for user in self:
            user.sc_runtime_company_real_user = user.id in real_user_ids

    def _search_sc_runtime_company_real_user(self, operator, value):
        real_user_ids = self._sc_runtime_company_real_user_ids()
        positive = operator in ("=", "==") and bool(value) or operator in ("!=", "<>") and not bool(value)
        return [("id", "in" if positive else "not in", real_user_ids)]

    @api.model
    def _sc_runtime_privileged_groups(self):
        xmlids = (
            "base.group_system",
            "smart_construction_core.group_sc_cap_config_admin",
            "smart_core.group_smart_core_admin",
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
            user.sc_user_permission_group_ids = roles

    def _inverse_assignable_user_groups(self, field_name):
        assignable = self._sc_assignable_groups()
        internal_group = self._sc_internal_group()
        for user in self:
            target_ids = user._sc_role_group_projection(
                assignable.ids, [(6, 0, user[field_name].ids)],
                internal_group.ids if internal_group and not user.share else [],
            )
            user.groups_id = [(6, 0, sorted(target_ids))]

    def _inverse_sc_user_role_group_ids(self):
        self._inverse_assignable_user_groups("sc_user_role_group_ids")

    def _inverse_sc_user_permission_group_ids(self):
        self._inverse_assignable_user_groups("sc_user_permission_group_ids")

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
            ("company_id", "=", self.company_id.id),
            ("state", "in", ["active", "draft"]),
        ], order="id")
        if not assignments:
            return []
        change_by_assignment = {}
        changes = self.env["sc.business.role.change"].sudo().search([
            ("assignment_ids", "in", assignments.ids),
            ("operation", "=", "grant"),
        ], order="id desc")
        for change in changes:
            for assignment in change.assignment_ids:
                change_by_assignment.setdefault(assignment.id, change)
        rows = []
        for assignment in assignments:
            change = change_by_assignment.get(assignment.id)
            validation_status = (
                getattr(change, "validation_status", False)
                if change else False
            )
            if assignment.state == "active":
                state = "active"
                label = _("已生效")
            elif change and (
                change.state in ("failed", "cancelled")
                or change.queue_state == "failed"
                or validation_status == "rejected"
            ):
                state = "failed"
                label = _("未生效")
            elif (
                change
                and change.state == "done"
                and assignment.state != "active"
            ):
                state = "failed"
                label = _("未生效")
            else:
                state = "pending"
                label = (
                    _("待审批")
                    if change
                    and (
                        change.review_ids
                        or change.queue_state in ("queued", "dispatched")
                    )
                    else _("待生效")
                )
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
            ])

    @api.depends("sc_group_authority_state")
    def _compute_sc_business_role_codes(self):
        for user in self:
            user.sc_business_role_codes = ",".join(sorted({
                str(role.code or "").strip()
                for role in user.sc_business_role_selection_ids
                if str(role.code or "").strip()
            }))

    @api.depends("sc_group_authority_state")
    def _compute_sc_business_role_authorization(self):
        for user in self:
            rows = user._sc_business_role_assignment_rows()
            if not rows:
                user.sc_business_role_authorization_state = "none"
                user.sc_business_role_authorization_summary = _(
                    "未分配企业角色。"
                )
                continue
            states = {row["state"] for row in rows}
            if states == {"active"}:
                overall = "active"
            elif "pending" in states and "active" not in states:
                overall = "pending"
            elif states == {"failed"}:
                overall = "failed"
            else:
                overall = "mixed"
            user.sc_business_role_authorization_state = overall
            user.sc_business_role_authorization_summary = "\n".join(
                "%s：%s" % (row["role"].name, row["state_label"])
                for row in rows
            )

    @api.model
    def _sc_parse_business_role_codes(self, value):
        if value in (None, False):
            return []
        text = str(value or "")
        for separator in (";", "|", "\n", "\r"):
            text = text.replace(separator, ",")
        return list(dict.fromkeys(
            code.strip()
            for code in text.split(",")
            if code.strip()
        ))

    def _sc_resolve_business_roles(self, role_ids=None, codes=None):
        from .business_role import PRODUCT_DEFAULT_SOURCE

        self.ensure_one()
        Role = self.env["sc.business.role"]
        company = self.company_id
        if codes is not None:
            if company != self.env.company:
                raise ValidationError(_("只能为当前企业导入标准业务角色。"))
            normalized = self._sc_parse_business_role_codes(codes)
            roles = Role.search([
                ("company_id", "=", company.id),
                ("code", "in", normalized),
                ("source_kind", "=", PRODUCT_DEFAULT_SOURCE),
            ])
            found = {str(role.code or "").strip() for role in roles}
            missing = [code for code in normalized if code not in found]
            if missing:
                raise ValidationError(
                    _("企业角色编码不存在或不属于当前企业：%s")
                    % "、".join(missing)
                )
        else:
            requested_ids = sorted({
                int(role_id)
                for role_id in (role_ids or [])
                if role_id
            })
            roles = Role.browse(requested_ids).exists()
            if len(roles) != len(requested_ids):
                raise ValidationError(_("企业业务角色引用不合法。"))
        roles._check_management()
        if any(
            role.company_id != company
            or role.state != "enabled"
            or not role.current_version_id
            or role.current_version_id.state != "published"
            for role in roles
        ):
            raise ValidationError(
                _("只能分配当前企业已启用且已发布的标准业务角色。")
            )
        if codes is not None:
            for role in roles:
                role.current_version_id._sc_enterprise_assignment_groups()
        return roles

    def _sc_extract_business_role_vals(self, vals, *, existing_user=False):
        selection = vals.pop("sc_business_role_selection_ids", None)
        codes = vals.pop("sc_business_role_codes", None)
        if selection is False:
            selection = []
        if (
            vals.get("sc_user_role_group_ids") is not None
            or vals.get("sc_user_permission_group_ids") is not None
        ) and (selection is not None or codes is not None):
            raise ValidationError(
                _("企业业务角色与底层权限组不能在同一次操作中混用。")
            )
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

    def _sc_apply_business_role_specs_for_users(self, specs_list):
        from .business_role import AUTHORITY_BATCH_LIMIT

        if len(self) != len(specs_list) or not any(specs_list):
            return
        self._sc_lock_group_authority()
        Assignment = self.env["sc.user.role.assignment"]
        pending_by_role = {}
        for user, specs in zip(self, specs_list):
            if not specs:
                continue
            roles = user._sc_resolve_business_roles(
                role_ids=specs.get("role_ids"),
                codes=specs.get("codes"),
            )
            for role in roles:
                existing = Assignment.sudo().search([
                    ("user_id", "=", user.id),
                    ("role_id", "=", role.id),
                ], limit=1)
                if existing.state == "active":
                    continue
                if existing and self._sc_pending_business_role_grant(existing):
                    continue
                if (
                    existing.state == "revoked"
                    and existing.version_id != role.current_version_id
                ):
                    raise ValidationError(
                        _("已撤销的角色版本已经变化，请通过企业角色分配重新办理。")
                    )
                assignment = existing or Assignment.create({
                    "role_id": role.id,
                    "user_id": user.id,
                })
                pending_by_role.setdefault(role, Assignment.browse())
                pending_by_role[role] |= assignment

        submission_key = uuid4().hex if len(pending_by_role) > 1 else None
        for role, assignments in pending_by_role.items():
            ordered = assignments.sorted("id")
            for offset in range(0, len(ordered), AUTHORITY_BATCH_LIMIT):
                chunk = ordered[offset:offset + AUTHORITY_BATCH_LIMIT]
                chunk._route_authority_change("grant", submission_key=submission_key)
                for assignment in chunk:
                    assignment.invalidate_recordset()
                    assignment.user_id._sc_assert_business_role_grant_outcome(
                        assignment,
                        role,
                    )
        self.invalidate_recordset([
            "sc_business_role_ids",
            "sc_business_role_selection_ids",
            "sc_business_role_codes",
            "sc_business_role_authorization_state",
            "sc_business_role_authorization_summary",
        ])

    def _sc_pending_business_role_grant(self, assignment):
        grants = self.env["sc.business.role.change"].sudo().search([
            ("assignment_ids", "in", [assignment.id]),
            ("operation", "=", "grant"),
            ("state", "=", "preview"),
        ])
        return any(
            change.queue_state == "queued"
            or (change.review_ids and change.validation_status in ("waiting", "pending", "validated"))
            for change in grants
        )

    def _sc_apply_business_role_specs(self, specs):
        self.ensure_one()
        self._sc_apply_business_role_specs_for_users([specs])

    def _sc_assert_business_role_grant_outcome(self, assignment, role):
        """Require a real active or pending result for one role assignment."""
        self.ensure_one()
        assignment.invalidate_recordset()
        if assignment.state == "active":
            return
        change = self.env["sc.business.role.change"].sudo().search([
            ("role_id", "=", role.id),
            ("operation", "=", "grant"),
            ("assignment_ids", "in", [assignment.id]),
        ], order="id desc", limit=1)
        if not change:
            raise UserError(_("未取得企业角色授权办理结果，账号创建已回滚。"))
        validation_status = getattr(change, "validation_status", False)
        if (
            change.state in ("failed", "cancelled")
            or change.queue_state == "failed"
            or validation_status == "rejected"
        ):
            raise UserError(
                change.result_text
                or _("企业角色授权办理失败，账号创建已回滚。")
            )
        if (
            change.state == "done"
            or change.state == "draft"
            or (
                change.state == "preview"
                and not change.review_ids
                and validation_status not in ("waiting", "pending")
            )
        ):
            raise UserError(
                _("企业角色授权未形成有效结果，账号创建已回滚。")
            )
        if change.state != "preview":
            raise UserError(
                _("企业角色授权结果状态不合法，账号创建已回滚。")
            )

    def _inverse_sc_business_role_selection_ids(self):
        for user in self:
            desired = user.sc_business_role_selection_ids
            current = self.env["sc.business.role"].browse([
                row["role"].id
                for row in user._sc_business_role_assignment_rows()
                if row["state"] in ("active", "pending", "failed")
            ])
            removed = current - desired
            if removed:
                raise ValidationError(
                    _("已有角色不能从用户表单移除，请通过企业角色授权办理。")
                )
            user._sc_apply_business_role_specs({
                "role_ids": desired.ids,
            })

    def _inverse_sc_business_role_codes(self):
        for user in self:
            user._sc_apply_business_role_specs({
                "codes": user.sc_business_role_codes,
            })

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
            "name": _("配置企业业务角色"),
            "res_model": "sc.user.role.assignment",
            "view_mode": "tree,form",
            "views": [(tree.id, "tree"), (form.id, "form")],
            "domain": [("user_id", "=", self.id)],
            "context": {
                **self.env.context,
                "default_user_id": self.id,
                "active_test": False,
                "sc_runtime_user_management": True,
            },
            "menu_xmlid": "smart_construction_core.menu_user_role_assignment",
            "menu_id": menu.id,
            "target": "current",
        })
        return action

    @api.model
    def _sc_runtime_user_management_allowed(self):
        return bool(
            (self.env.context.get("sc_runtime_user_management")
             or (not self.env.su and not self.env.user.has_group("base.group_system")))
            and self.env.user.has_group("smart_construction_core.group_sc_cap_business_config_admin")
        )

    @api.model
    def _sc_group_ids_from_commands(self, commands):
        ids = set()
        if not commands:
            return ids
        if isinstance(commands, (int, str)):
            try:
                return {int(commands)}
            except Exception:
                return set()
        for command in commands:
            if isinstance(command, int):
                ids.add(command)
                continue
            if not isinstance(command, (list, tuple)) or not command:
                continue
            op = int(command[0] or 0)
            if op == 6 and len(command) > 2 and isinstance(command[2], (list, tuple)):
                ids = {int(group_id) for group_id in command[2] if int(group_id or 0) > 0}
            elif op == 4 and len(command) > 1 and int(command[1] or 0) > 0:
                ids.add(int(command[1]))
            elif op == 3 and len(command) > 1:
                ids.discard(int(command[1] or 0))
            elif op == 5:
                ids.clear()
        return ids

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
    def _sc_runtime_user_safe_vals(self, vals, existing_user=False):
        allowed_fields = {
            "login",
            "name",
            "active",
            "phone",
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
        safe_vals["sc_runtime_user_managed"] = True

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
            if related.company_id and related.company_id.id != company_id:
                raise ValidationError(_("部门或岗位必须属于人员所属公司。"))

        role_commands = vals.get("sc_user_role_group_ids")
        if role_commands is None:
            role_commands = vals.get("sc_user_permission_group_ids")
        if role_commands is not None:
            assignable = self._sc_assignable_groups()
            internal_group = self._sc_internal_group()
            if existing_user:
                target_ids = existing_user._sc_role_group_projection(
                    assignable.ids, role_commands, internal_group.ids,
                )
            else:
                try:
                    requested_ids = apply_commands(set(), role_commands)
                except GroupAuthorityGap as error:
                    raise ValidationError(_("角色分配命令不合法：%s") % str(error)) from error
                if requested_ids - set(assignable.ids):
                    raise ValidationError(_("角色请求包含不可分配的权限组。"))
                target_ids = requested_ids | set(internal_group.ids)
            safe_vals["groups_id"] = [(6, 0, sorted(target_ids))]
        elif not existing_user:
            internal_group = self._sc_internal_group()
            if internal_group:
                safe_vals["groups_id"] = [(4, internal_group.id)]

        if not existing_user and self._sc_is_user_import():
            if safe_vals.get("active", True) and not email_normalize(safe_vals.get("email") or ""):
                raise ValidationError(_("启用的导入账号必须填写有效邮箱，以接收首次登录邀请。"))
        elif not existing_user and not safe_vals.get("password"):
            initial_password = self.env.context.get("sc_default_initial_password")
            if not initial_password:
                raise ValidationError(_("创建用户必须通过受控运行时提供初始密码。"))
            safe_vals["password"] = initial_password
        return safe_vals

    @api.model
    def _sc_runtime_project_assignment_vals(self, vals, target_user, existing_assignment=False):
        if not isinstance(vals, dict):
            raise ValidationError(_("项目成员授权内容不合法。"))
        allowed_fields = {"project_id", "active", "source", "note"}
        tolerated_derived_fields = {"company_id", "user_id"}
        unexpected_fields = set(vals) - allowed_fields - tolerated_derived_fields
        if unexpected_fields:
            raise ValidationError(_("项目成员授权包含不允许维护的字段。"))

        if vals.get("user_id") and int(vals["user_id"]) != target_user.id:
            raise ValidationError(_("项目成员授权必须属于当前维护人员。"))

        try:
            incoming_project_id = int(vals.get("project_id") or 0) if "project_id" in vals else 0
        except (TypeError, ValueError):
            raise ValidationError(_("项目成员授权引用的项目不合法。"))

        if existing_assignment:
            project_id = existing_assignment.project_id.id
            if "project_id" in vals and incoming_project_id != project_id:
                raise ValidationError(_("已建立的项目成员授权不得更换或清空项目；请停用旧授权后新增目标项目授权。"))
        else:
            project_id = incoming_project_id
            if project_id <= 0:
                raise ValidationError(_("新增项目成员授权必须指定有效项目。"))

        project = self.env["project.project"].browse(project_id).exists()
        if not project:
            raise ValidationError(_("项目成员授权引用的项目不存在。"))
        project.check_access_rights("read")
        project.check_access_rule("read")
        if vals.get("company_id") and int(vals["company_id"]) != project.company_id.id:
            raise ValidationError(_("项目成员授权的公司必须与项目公司一致。"))

        update_fields = allowed_fields - {"project_id"} if existing_assignment else allowed_fields
        return {field_name: vals[field_name] for field_name in update_fields if field_name in vals}

    @api.model
    def _sc_prepare_runtime_project_assignment_commands(self, target_user, commands):
        if commands is None:
            return []
        if not isinstance(commands, (list, tuple)):
            raise ValidationError(_("项目成员授权命令不合法。"))

        Assignment = self.env["sc.project.member.assignment"]
        prepared = []
        for command in commands:
            if not isinstance(command, (list, tuple)) or len(command) < 2:
                raise ValidationError(_("项目成员授权命令不合法。"))
            operation = int(command[0] or 0)
            record_id = int(command[1] or 0)
            command_vals = command[2] if len(command) > 2 else {}
            if operation == 0:
                assignment_vals = self._sc_runtime_project_assignment_vals(
                    command_vals,
                    target_user,
                )
                assignment_vals["user_id"] = target_user.id
                prepared.append(("create", Assignment, assignment_vals))
                continue
            if operation == 1 and record_id > 0:
                assignment = Assignment.with_context(active_test=False).search(
                    [("id", "=", record_id), ("user_id", "=", target_user.id)],
                    limit=1,
                )
                if not assignment:
                    raise ValidationError(_("项目成员授权不存在或不属于当前维护人员。"))
                assignment_vals = self._sc_runtime_project_assignment_vals(
                    command_vals,
                    target_user,
                    existing_assignment=assignment,
                )
                prepared.append(("write", assignment, assignment_vals))
                continue
            raise ValidationError(_("项目成员授权只能新增、修改或停用，不能删除或重新归属。"))
        return prepared

    @api.model
    def _sc_apply_prepared_runtime_project_assignment_commands(self, prepared):
        for operation, recordset, assignment_vals in prepared:
            if operation == "create":
                recordset.create(assignment_vals)
            elif assignment_vals:
                recordset.write(assignment_vals)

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
                    if internal_group and not commands:
                        commands.append((4, internal_group.id))
                    if internal_group and self.env.context.get("sc_runtime_user_management"):
                        commands.append((4, internal_group.id))
                    if commands:
                        vals["groups_id"] = commands
                    if (
                        self.env.context.get("sc_runtime_user_management")
                        and not self._sc_is_user_import()
                        and not vals.get("password")
                    ):
                        initial_password = self.env.context.get("sc_default_initial_password")
                        if not initial_password:
                            raise ValidationError(_("创建用户必须通过受控运行时提供初始密码。"))
                        vals["password"] = initial_password
                users = super().create(cleaned_vals_list).with_env(self.env)
            if has_roles:
                users._sc_apply_business_role_specs_for_users(role_specs)
            if self._sc_is_user_import() and not delegated:
                users._sc_queue_import_invitations()
            return users

    def write(self, vals):
        # Preserve native self-service, whose field set and checks are server-owned.
        if (not self.env.su and self.ids == [self.env.uid]
                and set(vals).issubset(self.SELF_WRITEABLE_FIELDS)):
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
                assignment_commands = cleaned_vals.get("sc_project_member_assignment_ids")
                if assignment_commands is not None and len(self) != 1:
                    raise ValidationError(_("项目成员授权必须逐个人员维护。"))
                for user in self:
                    if self._sc_is_user_import():
                        self._sc_check_user_import_company(cleaned_vals, user)
                    safe_vals = self._sc_runtime_user_safe_vals(
                        dict(cleaned_vals),
                        existing_user=user,
                    )
                    prepared_assignments = self._sc_prepare_runtime_project_assignment_commands(
                        user,
                        assignment_commands,
                    )
                    user.sudo().with_context(
                        self._sc_runtime_user_sudo_context()
                    ).write(safe_vals)
                    self._sc_apply_prepared_runtime_project_assignment_commands(prepared_assignments)
                result = True
            else:
                result = super().write(cleaned_vals)
            if role_spec:
                self._sc_apply_business_role_specs_for_users(
                    [role_spec for _user in self]
                )
            return result

    @api.model
    def load(self, fields, data):
        if not self._sc_runtime_user_management_allowed():
            return super().load(fields, data)
        for field_path in fields:
            if not field_path:
                continue
            field_name = fix_import_export_id_paths(field_path)[0]
            if (
                field_name in _NONSTANDARD_USER_IMPORT_ROLE_FIELDS
                or field_name.startswith(("in_group_", "sel_groups_"))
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
