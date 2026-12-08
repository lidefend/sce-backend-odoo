"""Enterprise role identity, immutable editions and explicit native authority sources."""
from copy import deepcopy

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_core.security.group_assignment import GroupAuthorityGap, verified_sources
from ...services import capability_registry
from ...services import business_capability_catalog
from ...services.business_capability_authorization import CapabilityCompositionError
from ...services.product_default_roles import (
    AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
    SOURCE_KIND as PRODUCT_DEFAULT_SOURCE,
    load_product_default_roles,
    product_default_role,
    product_default_authority_snapshot,
)

AUTHORITY_BATCH_LIMIT = 50
ENTERPRISE_SOURCE = "enterprise"
ROLE_SOURCES = [
    (ENTERPRISE_SOURCE, "企业自定义"),
    (PRODUCT_DEFAULT_SOURCE, "产品默认"),
]
COMPANY_SCOPE_MODES = [
    ("role_company", "仅角色所属公司"),
    ("authorized_companies", "用户获授权的公司范围"),
]
OPERATION_STRATEGY_SCOPES = [
    ("all", "公司直营与联营项目"),
    ("direct", "仅公司直营"),
    ("joint", "仅联营项目"),
]


def _admin(env):
    if not env.su and not env.user.has_group('smart_construction_core.group_sc_cap_business_config_admin'):
        raise AccessError(_('只有业务配置管理员可以管理企业角色。'))


def _reject_context_defaults(record, allowed):
    if any(key.startswith('default_') and key[8:] in record._fields and key[8:] not in allowed
           for key in record.env.context):
        raise AccessError(_('不能通过上下文默认值指定系统维护的授权事实。'))


def _company(env, company):
    company.ensure_one()
    if company.id not in env.user._sc_authorized_company_ids() and not env.su:
        raise AccessError(_('目标公司不在平台许可及当前管理员的授权范围内。'))


def _capability_choices(self):
    return business_capability_catalog.capability_choices()


def _capability_package_choices(self):
    return [
        (row["key"], "%s · %s" % (row["label"], row["description"]))
        for row in capability_registry.capability_packages()
    ]


def _capability_group_choices(self):
    return [
        (row["xmlid"], row["label"])
        for row in capability_registry.selectable_capability_groups(self.env)
    ]


class BusinessRole(models.Model):
    _name = 'sc.business.role'
    _description = '企业业务角色'
    _check_company_auto = True
    _order = 'company_id, sequence, name, id'

    name = fields.Char('角色名称', required=True)
    code = fields.Char('角色编码', required=True, index=True, copy=False)
    company_id = fields.Many2one('res.company', string='所属公司', required=True, default=lambda self: self.env.company)
    sequence = fields.Integer(default=10, readonly=True, copy=False)
    source_kind = fields.Selection(
        ROLE_SOURCES,
        string='角色来源',
        default=ENTERPRISE_SOURCE,
        required=True,
        readonly=True,
        copy=False,
    )
    source_key = fields.Char(readonly=True, copy=False)
    description = fields.Text('业务职责说明')
    state = fields.Selection([('enabled', '启用'), ('disabled', '停用')], default='enabled', required=True, readonly=True, copy=False)
    configuration_state = fields.Selection(
        [
            ('unconfigured', '权限配置未完成'),
            ('pending', '权限配置待发布'),
            ('effective', '当前权限配置已生效'),
        ],
        compute='_compute_configuration_state',
        string='权限配置状态',
    )
    version_ids = fields.One2many('sc.business.role.version', 'role_id', string='授权依据', readonly=True, copy=False)
    current_version_id = fields.Many2one('sc.business.role.version', string='当前发布方案', readonly=True, copy=False, ondelete='restrict')
    assignment_ids = fields.One2many('sc.user.role.assignment', 'role_id', string='用户分配', readonly=True, copy=False)
    current_capabilities_text = fields.Text(
        '当前可办理业务',
        compute='_compute_role_workflow_summary',
    )
    active_user_count = fields.Integer(
        '已授权人员',
        compute='_compute_role_workflow_summary',
    )
    pending_user_count = fields.Integer(
        '待更新人员',
        compute='_compute_role_workflow_summary',
    )
    draft_version_id = fields.Many2one(
        'sc.business.role.version',
        readonly=True,
        copy=False,
        ondelete='set null',
    )
    _sql_constraints = [('company_code_unique', 'unique(company_id,code)', '角色编码在公司内必须唯一。')]

    @api.depends('current_version_id', 'version_ids.state')
    def _compute_configuration_state(self):
        for role in self:
            if not role.current_version_id:
                role.configuration_state = 'unconfigured'
            elif role.version_ids.filtered(lambda version: version.state == 'draft'):
                role.configuration_state = 'pending'
            else:
                role.configuration_state = 'effective'

    @api.depends(
        'current_version_id',
        'current_version_id.authority_snapshot',
        'assignment_ids.state',
        'assignment_ids.version_id',
    )
    def _compute_role_workflow_summary(self):
        for role in self:
            snapshot = (
                role.current_version_id.sudo().authority_snapshot
                if role.current_version_id else {}
            ) or {}
            capability_facts = snapshot.get('capability_facts') or {}
            labels = [
                str(row.get('label') or '').strip()
                for row in capability_facts.values()
                if isinstance(row, dict) and str(row.get('label') or '').strip()
            ]
            role.current_capabilities_text = '\n'.join(dict.fromkeys(labels))
            active = role.assignment_ids.filtered(lambda assignment: assignment.state == 'active')
            role.active_user_count = len(active)
            role.pending_user_count = len(active.filtered(
                lambda assignment: assignment.version_id != role.current_version_id
            )) if role.current_version_id else 0

    def _lock(self):
        if self.ids:
            self.env.cr.execute('SELECT id FROM sc_business_role WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (self.ids,))
            self.invalidate_recordset()

    def _check_management(self):
        _admin(self.env)
        self.check_access_rights('write')
        self.check_access_rule('write')
        self._lock()
        for role in self:
            _company(self.env, role.company_id)

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'name', 'code', 'company_id', 'description'})
        _admin(self.env)
        product_codes = {
            row["role_code"]
            for row in load_product_default_roles(self.env)["roles"]
        }
        for vals in vals_list:
            if set(vals) - {'name', 'code', 'company_id', 'description'}:
                raise AccessError(_('角色版本、状态和分配由受控操作维护。'))
            if str(vals.get('code') or '').strip() in product_codes:
                raise ValidationError(_('该角色编码由产品默认角色保留。'))
            _company(self.env, self.env['res.company'].browse(vals.get('company_id') or self.env.company.id))
        return super().create(vals_list)

    def write(self, vals):
        self._check_management()
        if set(vals) - {'name', 'description'}:
            raise AccessError(_('角色身份建立后只能修改名称和职责说明。'))
        return super().write(vals)

    def unlink(self):
        self._check_management()
        if any(role.version_ids or role.assignment_ids for role in self):
            raise UserError(_('已有版本或授权历史的角色不可删除。'))
        return super().unlink()

    @api.model
    def _catalog_capability_keys_for_groups(self, group_xmlids):
        granted = set(group_xmlids or [])
        keys = []
        for row in business_capability_catalog.capability_rows():
            fact = business_capability_catalog.business_fact(row['key'])
            groups = set((fact or {}).get('group_xmlids') or [])
            if groups and groups.issubset(granted):
                keys.append(row['key'])
        return sorted(keys)

    def _workflow_action(self, name=None):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'smart_construction_core.action_business_role'
        )
        action.update({
            'name': name or self.name,
            'res_model': self._name,
            'res_id': self.id,
            'menu_id': self.env.ref(
                'smart_construction_core.menu_business_role'
            ).id,
            'view_mode': 'form',
            'views': [
                (self.env.ref(
                    'smart_construction_core.view_business_role_form'
                ).id, 'form'),
            ],
            'target': 'current',
        })
        return action

    def action_new_version(self):
        self.ensure_one()
        self._check_management()
        current = self.current_version_id
        capability_keys = list(
            current.capability_line_ids.mapped('capability_key')
        ) if current else []
        base_group_xmlids = list(current.sudo().base_group_xmlids or []) if current else []
        if self.source_kind == PRODUCT_DEFAULT_SOURCE and not base_group_xmlids:
            definition = product_default_role(
                current.source_key or self.source_key or self.code,
                self.env,
            )
            granted_groups = set(
                (definition.get('identity_group_xmlids') or [])
                + (definition.get('capability_group_xmlids') or [])
            )
            catalog_groups = set()
            for row in business_capability_catalog.capability_rows():
                fact = business_capability_catalog.business_fact(row['key'])
                catalog_groups.update((fact or {}).get('group_xmlids') or [])
            capability_keys = self._catalog_capability_keys_for_groups(
                granted_groups
            )
            base_group_xmlids = sorted(granted_groups - catalog_groups)
        draft = self.version_ids.filtered(
            lambda version: version.state == 'draft'
        ).sorted('number', reverse=True)[:1]
        if draft:
            version = draft
            if (
                self.source_kind == PRODUCT_DEFAULT_SOURCE
                and not version.capability_line_ids
                and not version.sudo().base_group_xmlids
            ):
                super(BusinessRoleVersion, version.sudo()).write({
                    'capability_line_ids': [
                        (0, 0, {'capability_key': key})
                        for key in capability_keys
                    ],
                    'base_group_xmlids': base_group_xmlids,
                })
        else:
            version = self.env['sc.business.role.version'].create({
                'role_id': self.id,
                'company_scope_mode': (
                    current.company_scope_mode if current else 'role_company'
                ),
                'operation_strategy_scope': (
                    current.operation_strategy_scope if current else 'all'
                ),
                'capability_line_ids': [
                    (0, 0, {'capability_key': key})
                    for key in capability_keys
                    if business_capability_catalog.capability_definition(key)
                ],
            })
            if base_group_xmlids:
                super(BusinessRoleVersion, version.sudo()).write({
                    'base_group_xmlids': base_group_xmlids,
                })
        super(BusinessRole, self).write({'draft_version_id': version.id})
        wizard = self.env['sc.business.role.duty.wizard'].with_user(
            self.env.user
        ).create({
            'role_id': self.id,
            'company_scope_mode': version.company_scope_mode,
            'operation_strategy_scope': version.operation_strategy_scope,
            'capability_line_ids': [
                (0, 0, {'capability_key': key})
                for key in version.capability_line_ids.mapped('capability_key')
            ],
        })
        action = self.env['ir.actions.act_window']._for_xml_id(
            'smart_construction_core.action_business_role_duty_wizard'
        )
        action.update({
            'name': _('%s：配置业务职责') % self.name,
            'res_id': wizard.id,
            'context': {**self.env.context, 'default_role_id': self.id},
        })
        return action

    def action_publish_draft(self):
        self.ensure_one()
        self._check_management()
        draft = self.draft_version_id.exists()
        if not draft or draft.state != 'draft':
            raise UserError(_('当前没有待保存的角色职责调整。'))
        draft.action_publish()
        super(BusinessRole, self).write({'draft_version_id': False})
        return self._workflow_action(_('%s：业务职责已生效') % self.name)

    def action_assign_users(self):
        """Open the operator-facing multi-user assignment dialog."""
        self.ensure_one()
        self._check_management()
        if not self.current_version_id:
            raise UserError(_('请先配置并保存角色业务职责。'))
        action = self.env['ir.actions.act_window']._for_xml_id(
            'smart_construction_core.action_business_role_assignment_wizard'
        )
        action.update({
            'name': _('%s：分配人员') % self.name,
            'res_id': False,
            'context': {
                **self.env.context,
                'default_role_id': self.id,
            },
        })
        return action

    def action_open_role_assignments(self):
        self.ensure_one()
        self._check_management()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'smart_construction_core.action_user_role_assignment'
        )
        action.update({
            'name': _('%s：人员授权') % self.name,
            'domain': [('role_id', '=', self.id)],
            'context': {
                **self.env.context,
                'default_role_id': self.id,
            },
        })
        return action

    def action_update_assigned_users(self):
        """Apply the current role duties to active assignments on an older plan."""
        self.ensure_one()
        self._check_management()
        if not self.current_version_id:
            raise UserError(_('请先配置并保存角色业务职责。'))
        candidates = self.assignment_ids.filtered(
            lambda assignment: (
                assignment.state == 'active'
                and assignment.version_id != self.current_version_id
            )
        ).sorted('id')
        if not candidates:
            raise UserError(_('所有已授权人员都在使用当前角色职责，无需更新。'))
        return candidates._route_authority_change('migrate')

    @api.model
    def import_product_default_roles(self, company_ids=None, role_codes=None, reset=False):
        """Materialize missing product default roles into tenant-owned copies."""
        catalog = load_product_default_roles(self.env)
        selected_codes = {
            str(code or "").strip()
            for code in role_codes or []
            if str(code or "").strip()
        }
        definitions = [
            row for row in catalog["roles"]
            if not selected_codes or row["role_code"] in selected_codes
        ]
        Company = self.env["res.company"].sudo().with_context(active_test=False)
        companies = (
            Company.browse([int(company_id) for company_id in company_ids or [] if int(company_id or 0) > 0])
            if company_ids
            else Company.search([])
        )
        Version = self.env["sc.business.role.version"].sudo().with_context(active_test=False)
        created_roles = 0
        reset_roles = 0
        created_versions = 0
        for company in companies:
            for definition in definitions:
                role = self.sudo().with_context(active_test=False).search([
                    ("company_id", "=", company.id),
                    ("code", "=", definition["role_code"]),
                ], limit=1)
                description = _("产品默认角色，来源：%s") % catalog["authority"]
                if not role:
                    role = super(BusinessRole, self.sudo().with_context(active_test=False)).create({
                        "name": definition["label"],
                        "code": definition["role_code"],
                        "company_id": company.id,
                        "sequence": definition["precedence"],
                        "source_kind": PRODUCT_DEFAULT_SOURCE,
                        "source_key": definition["role_code"],
                        "description": description,
                    })
                    created_roles += 1
                elif role.source_kind != PRODUCT_DEFAULT_SOURCE:
                    raise ValidationError(
                        _("产品默认角色编码 %s 已属于企业自定义角色，必须先处理编码冲突。")
                        % definition["role_code"]
                    )
                if reset:
                    super(BusinessRole, role).write({
                        "name": definition["label"],
                        "sequence": definition["precedence"],
                        "source_key": definition["role_code"],
                        "description": description,
                        "state": "enabled",
                    })
                    reset_roles += 1
                version, version_created = Version._ensure_product_default_version(role, definition)
                if version and (reset or not role.current_version_id):
                    super(BusinessRole, role).write({"current_version_id": version.id})
                created_versions += int(version_created)
        self.env.registry.clear_cache()
        return {
            "created_roles": created_roles,
            "reset_roles": reset_roles,
            "product_versions_created": created_versions,
            "company_count": len(companies),
            "role_count": len(definitions),
        }

    def action_reset_product_default(self):
        self.ensure_one()
        self._check_management()
        if self.source_kind != PRODUCT_DEFAULT_SOURCE or not self.source_key:
            raise UserError(_('只有产品默认角色可以恢复产品默认。'))
        self.import_product_default_roles(
            company_ids=self.company_id.ids,
            role_codes=[self.source_key],
            reset=True,
        )
        return True

    def action_disable(self):
        self._check_management()
        if self.assignment_ids.filtered(lambda a: a.state == 'active'):
            raise UserError(_('请先通过分批撤权处理有效分配；停用不能隐式批量修改用户。'))
        super().write({'state': 'disabled'})
        return True

    def action_enable(self):
        self._check_management()
        super().write({'state': 'enabled'})
        return True

    def _event(self, action, version, assignment=None, details=None):
        self.ensure_one()
        return self.env['sc.business.role.event']._append({
            'role_id': self.id, 'company_id': self.company_id.id, 'action': action,
            'assignment_id': assignment.id if assignment else False,
            'actor_id': self.env.uid, 'version_id': version.id,
            'capability_keys': version.capability_line_ids.mapped('capability_key'),
            'details': {'role_name': self.name, 'actor_name': self.env.user.name,
                        'user_name': assignment.user_id.name if assignment else False,
                        'capability_facts': version.sudo().authority_snapshot.get('capability_facts', {}),
                        **(details or {})},
            'summary': '%s\n%s\n%s' % (self.name, assignment.user_id.name if assignment else self.env.user.name,
                                         version.published_capabilities_text or ''),
        })


class BusinessRoleVersion(models.Model):
    _name = 'sc.business.role.version'
    _description = '企业角色版本'
    _order = 'role_id, number desc'
    _rec_name = 'name'

    name = fields.Char('版本名称', compute='_compute_name', store=True)
    role_id = fields.Many2one('sc.business.role', string='企业角色', required=True, ondelete='restrict')
    company_id = fields.Many2one(related='role_id.company_id', store=True, readonly=True)
    source_kind = fields.Selection(
        ROLE_SOURCES,
        string='方案来源',
        default=ENTERPRISE_SOURCE,
        required=True,
        readonly=True,
        copy=False,
    )
    source_key = fields.Char(readonly=True, copy=False)
    source_digest = fields.Char(readonly=True, copy=False, index=True)
    number = fields.Integer('版本号', required=True, readonly=True, copy=False)
    state = fields.Selection([('draft', '草稿'), ('published', '已发布')], default='draft', required=True, readonly=True, copy=False)
    description = fields.Text('变更说明')
    company_scope_mode = fields.Selection(
        COMPANY_SCOPE_MODES,
        string='公司隔离范围',
        required=True,
        default='role_company',
    )
    operation_strategy_scope = fields.Selection(
        OPERATION_STRATEGY_SCOPES,
        string='经营方式范围',
        required=True,
        default='all',
    )
    capability_line_ids = fields.One2many(
        'sc.business.role.capability',
        'version_id',
        string='可办理业务',
    )
    capability_group_line_ids = fields.One2many(
        'sc.business.role.capability.group',
        'version_id',
        string='能力组组合',
    )
    published_role_name = fields.Char('发布时角色名称', readonly=True, copy=False)
    published_capabilities_text = fields.Text('发布时业务职责', readonly=True, copy=False)
    published_at = fields.Datetime('发布时间', readonly=True, copy=False)
    published_by = fields.Many2one('res.users', string='发布人', readonly=True, copy=False)
    authority_snapshot = fields.Json('已验证授权快照', readonly=True, copy=False, groups='base.group_system')
    base_group_xmlids = fields.Json('内部基础组', readonly=True, copy=False, groups='base.group_system')
    role_pending_user_count = fields.Integer(
        related='role_id.pending_user_count',
        readonly=True,
    )
    _sql_constraints = [('role_number_unique', 'unique(role_id,number)', '角色版本号不能重复。')]

    @api.depends('role_id.name', 'description', 'published_at')
    def _compute_name(self):
        for version in self:
            version.name = '%s · %s' % (version.role_id.name, version.description or (str(version.published_at) if version.published_at else _('待发布调整')))

    def _check_edit(self):
        self.check_access_rights('write')
        self.check_access_rule('write')
        self.role_id._check_management()
        self.invalidate_recordset()
        if any(v.state != 'draft' for v in self):
            raise UserError(_('已发布的业务授权方案不可覆盖，请另建调整草稿。'))

    @api.model
    def _ensure_product_default_version(self, role, definition):
        version = self.sudo().with_context(active_test=False).search([
            ("role_id", "=", role.id),
            ("source_kind", "=", PRODUCT_DEFAULT_SOURCE),
            ("source_digest", "=", definition["source_digest"]),
        ], limit=1)
        if version:
            return version, False
        number = max(role.version_ids.mapped("number") or [0]) + 1
        version = super(BusinessRoleVersion, self.sudo()).create({
            "role_id": role.id,
            "number": number,
            "description": _("产品默认 · %s") % definition["source_digest"][:12],
            "source_kind": PRODUCT_DEFAULT_SOURCE,
            "source_key": definition["role_code"],
            "source_digest": definition["source_digest"],
            "company_scope_mode": definition.get("company_scope_mode", "authorized_companies"),
            "operation_strategy_scope": definition.get("operation_strategy_scope", "all"),
            "capability_line_ids": [
                (0, 0, {"capability_key": key})
                for key in definition.get("business_capabilities") or []
            ],
            "capability_group_line_ids": [
                (0, 0, {"group_xmlid": xmlid})
                for xmlid in definition.get("capability_group_xmlids") or []
                if xmlid in capability_registry.selectable_capability_group_xmlids(self.env)
            ],
        })
        snapshot = product_default_authority_snapshot(self.env, definition)
        super(BusinessRoleVersion, version).write({
            "state": "published",
            "authority_snapshot": snapshot,
            "published_at": fields.Datetime.now(),
            "published_by": self.env.uid,
            "published_role_name": role.name,
            "published_capabilities_text": "\n".join(
                business_capability_catalog.business_fact(key)["label"]
                for key in definition.get("business_capabilities") or []
                if business_capability_catalog.business_fact(key)
            ) or (_("产品默认角色：%s") % definition["label"]),
        })
        self.env.registry.clear_cache()
        return version, True

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {
            'role_id',
            'description',
            'company_scope_mode',
            'operation_strategy_scope',
            'capability_line_ids',
        })
        _admin(self.env)
        roles = self.env['sc.business.role'].browse(list(dict.fromkeys(v.get('role_id') for v in vals_list))).exists()
        roles._check_management()
        prepared = []
        next_numbers = {}
        for vals in vals_list:
            if set(vals) - {
                'role_id',
                'description',
                'company_scope_mode',
                'operation_strategy_scope',
                'capability_line_ids',
            }:
                raise AccessError(_('版本号、发布状态及授权快照由系统维护。'))
            role = roles.filtered(lambda r: r.id == vals.get('role_id'))
            role.ensure_one()
            if role.state != 'enabled':
                raise UserError(_('停用角色不能创建新版本。'))
            number = next_numbers.get(role.id, max(role.version_ids.mapped('number') or [0])) + 1
            next_numbers[role.id] = number
            prepared.append(dict({
                'company_scope_mode': 'role_company',
                'operation_strategy_scope': 'all',
            }, **vals, number=number))
        return super().create(prepared)

    def write(self, vals):
        self._check_edit()
        if set(vals) - {
            'description',
            'company_scope_mode',
            'operation_strategy_scope',
            'capability_line_ids',
        }:
            raise AccessError(_('版本身份、发布状态和授权快照不可直接修改。'))
        return super().write(vals)

    def unlink(self):
        self._check_edit()
        return super().unlink()

    def action_apply_capability_package(self):
        raise UserError(_('企业角色版本通过选择可办理业务维护授权，不再使用能力包入口。'))

    def _resolve_capability_group_authority(self):
        if self.source_kind == PRODUCT_DEFAULT_SOURCE:
            return self._resolve_product_default_capability_group_authority()
        business_keys = self.capability_line_ids.mapped('capability_key')
        try:
            selected = business_capability_catalog.group_xmlids(business_keys)
        except ValueError as error:
            raise ValidationError(_('存在不可办理或已失效的业务：%s') % error) from error
        base_group_xmlids = list(self.sudo().base_group_xmlids or [])
        if not selected and not base_group_xmlids:
            raise ValidationError(_('请至少选择一项可办理业务。'))
        allowed = capability_registry.selectable_capability_group_xmlids(self.env)
        unknown = sorted(set(selected) - allowed)
        if unknown:
            raise ValidationError(
                _('存在不可分配或已失效的能力组：%s') % '、'.join(unknown)
            )
        roots = self.env['res.groups'].sudo().browse()
        if base_group_xmlids:
            if self.role_id.source_kind != PRODUCT_DEFAULT_SOURCE:
                raise ValidationError(_('只有产品默认角色可以保留内部基础组。'))
            definition = product_default_role(
                self.role_id.source_key or self.role_id.code,
                self.env,
            )
            all_product_groups = set(
                (definition.get('identity_group_xmlids') or [])
                + (definition.get('capability_group_xmlids') or [])
            )
            catalog_groups = set()
            for row in business_capability_catalog.capability_rows():
                fact = business_capability_catalog.business_fact(row['key'])
                catalog_groups.update((fact or {}).get('group_xmlids') or [])
            invalid_base = sorted(
                set(base_group_xmlids) - (all_product_groups - catalog_groups)
            )
            if invalid_base:
                raise ValidationError(
                    _('产品默认角色的内部基础组发生漂移：%s')
                    % '、'.join(invalid_base)
                )
            for xmlid in base_group_xmlids:
                group = self.env.ref(xmlid, raise_if_not_found=False)
                if not group or str(getattr(group, '_name', '')) != 'res.groups':
                    raise ValidationError(_('内部基础组不存在：%s') % xmlid)
                roots |= group
        facts = {}
        business_keys = sorted(set(business_keys))
        for key in business_keys:
            facts[key] = business_capability_catalog.business_fact(key)
        for xmlid in selected:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if not group or str(getattr(group, '_name', '')) != 'res.groups':
                raise ValidationError(_('能力组不存在：%s') % xmlid)
            roots |= group
        closure = roots | roots.trans_implied_ids
        selected_roots = self.env['res.groups'].sudo().browse([
            self.env.ref(xmlid).id for xmlid in selected
        ])
        selected_closure = selected_roots | selected_roots.trans_implied_ids
        privileged = self.env['res.groups'].sudo().browse([
            group.id
            for xmlid in (
                'base.group_erp_manager',
                'base.group_system',
                'smart_core.group_smart_core_admin',
                'smart_construction_core.group_sc_cap_config_admin',
                'smart_construction_core.group_sc_cap_business_config_admin',
            )
            if (group := self.env.ref(xmlid, raise_if_not_found=False))
        ])
        if privileged & selected_closure:
            raise ValidationError(_('企业业务角色不能授予平台管理员特权。'))
        access = self.env['ir.model.access'].sudo().with_context(active_test=False).search([
            ('active', '=', True),
            ('group_id', 'in', closure.ids),
        ])
        return {
            'keys': business_keys,
            'company_scope_mode': self.company_scope_mode,
            'operation_strategy_scope': self.operation_strategy_scope,
            'capability_group_xmlids': sorted(selected),
            'base_group_xmlids': base_group_xmlids,
            'capability_facts': facts,
            'roots': sorted(roots.ids),
            'graph': [
                [group.id, sorted(group.implied_ids.ids)]
                for group in closure.sorted('id')
            ],
            'acl': [
                [
                    row.id,
                    row.model_id.model,
                    row.group_id.id,
                    row.perm_read,
                    row.perm_write,
                    row.perm_create,
                    row.perm_unlink,
                ]
                for row in access.sorted('id')
            ],
        }

    def _resolve_product_default_capability_group_authority(self):
        """Validate a product-default version against its frozen authority.

        Product-default versions are not enterprise-authored compositions. They
        may intentionally include internal or administrative capability groups,
        so the enterprise-selectable list does not apply. The immutable published
        snapshot is authoritative; current native group resolution must match it.
        """
        snapshot = self.sudo().authority_snapshot
        if not isinstance(snapshot, dict) or not snapshot:
            raise ValidationError(_('产品默认角色版本缺少授权快照。'))

        identity_xmlids = list(snapshot.get('identity_group_xmlids') or [])
        capability_xmlids = list(snapshot.get('capability_group_xmlids') or [])
        if identity_xmlids or capability_xmlids:
            roots = self.env['res.groups'].sudo().browse()
            for xmlid in sorted(set(identity_xmlids + capability_xmlids)):
                group = self.env.ref(xmlid, raise_if_not_found=False)
                if not group or str(getattr(group, '_name', '')) != 'res.groups':
                    raise ValidationError(_('产品默认角色原生权限组不存在：%s') % xmlid)
                roots |= group
            current_line_xmlids = set(self.capability_group_line_ids.mapped('group_xmlid'))
            unknown_lines = sorted(current_line_xmlids - set(capability_xmlids))
            if unknown_lines:
                raise ValidationError(
                    _('产品默认角色能力组行已被篡改：%s') % '、'.join(unknown_lines)
                )
        else:
            # Published versions created before explicit capability-group facts
            # retain their original frozen group_xmlids authority.
            roots = self.env['res.groups'].sudo().browse()
            for xmlid in snapshot.get('group_xmlids') or []:
                group = self.env.ref(xmlid, raise_if_not_found=False)
                if not group or str(getattr(group, '_name', '')) != 'res.groups':
                    raise ValidationError(_('产品默认角色原生权限组不存在：%s') % xmlid)
                roots |= group

        current_business = set(self.capability_line_ids.mapped('capability_key'))
        snapshot_business = set(snapshot.get('business_capabilities') or [])
        if current_business != snapshot_business:
            raise ValidationError(_('产品默认角色业务办理面已被篡改。'))

        if sorted(roots.ids) != sorted(snapshot.get('roots') or []):
            raise ValidationError(_('产品默认角色版本的原生权限来源发生漂移。'))
        schema_version = int(snapshot.get('authority_snapshot_schema_version') or 0)
        if schema_version >= AUTHORITY_SNAPSHOT_SCHEMA_VERSION:
            closure = roots | roots.trans_implied_ids
            current_graph = [
                [group.id, sorted(group.implied_ids.ids)]
                for group in closure.sorted('id')
            ]
            if current_graph != snapshot.get('graph'):
                raise ValidationError(_('产品默认角色版本的权限继承图发生漂移。'))
            access = self.env['ir.model.access'].sudo().with_context(
                active_test=False
            ).search([
                ('active', '=', True),
                ('group_id', 'in', closure.ids),
            ])
            current_acl = [
                [
                    row.id,
                    row.model_id.model,
                    row.group_id.id,
                    row.perm_read,
                    row.perm_write,
                    row.perm_create,
                    row.perm_unlink,
                ]
                for row in access.sorted('id')
            ]
            if current_acl != snapshot.get('acl'):
                raise ValidationError(_('产品默认角色版本的 ACL 事实发生漂移。'))
        return deepcopy(snapshot)

    def _resolve_authority(self):
        self.ensure_one()
        if self.source_kind == PRODUCT_DEFAULT_SOURCE:
            return self._resolve_capability_group_authority()
        keys = self.capability_line_ids.mapped('capability_key')
        if not keys:
            raise ValidationError(_('请至少选择一项可办理业务。'))
        if all(
            business_capability_catalog.capability_definition(key)
            for key in keys
        ):
            return self._resolve_capability_group_authority()
        if self.state != 'published':
            raise ValidationError(_('新企业角色版本只能选择产品提供的可办理业务。'))
        try:
            resolved = capability_registry.resolve_role_capabilities(keys)
        except CapabilityCompositionError as error:
            raise ValidationError(_('能力组合不可发布：%s') % error) from error
        definitions = {row['key']: row for row in capability_registry.capability_definitions()}
        mappings = {key: deepcopy(definitions[key]['authorization']) for key in resolved}
        roots = self.env['res.groups'].sudo().browse()
        identity = self.env.ref('base.group_user')
        base_groups = identity | identity.trans_implied_ids
        for mapping in mappings.values():
            capability_roots = self.env['res.groups'].sudo().browse()
            for xmlid in mapping['native_groups']:
                capability_roots |= self.env.ref(xmlid)
            capability_closure = capability_roots | capability_roots.trans_implied_ids
            if isinstance(mapping.get('native_group_edges'), dict):
                declared = self.env['res.groups'].sudo().browse()
                for xmlid, edges in mapping['native_group_edges'].items():
                    group = self.env.ref(xmlid)
                    declared |= group
                    if set(group.implied_ids.ids) != {self.env.ref(edge).id for edge in edges}:
                        raise ValidationError(_('能力的原生组继承与平台验证声明不一致。'))
                if capability_closure - base_groups != declared - base_groups:
                    raise ValidationError(_('能力包含平台未验证的原生组。'))
            if isinstance(mapping.get('native_model_access'), dict):
                access = self.env['ir.model.access'].sudo().search([
                    ('active', '=', True), ('group_id', 'in', (capability_closure - base_groups).ids),
                ])
                actual = {}
                for row in access:
                    operations = {op for op in ('read', 'write', 'create', 'unlink') if row['perm_' + op]}
                    if operations:
                        actual.setdefault(row.model_id.model, set()).update(operations)
                expected = {model: set(ops) for model, ops in mapping['native_model_access'].items()}
                if actual != expected:
                    raise ValidationError(_('能力的模型权限与平台验证声明不一致。'))
            roots |= capability_roots
        closure = roots | roots.trans_implied_ids
        privileged = self.env['res.groups'].sudo().browse([
            group.id
            for xmlid in (
                'base.group_erp_manager',
                'base.group_system',
                'smart_core.group_smart_core_admin',
                'smart_construction_core.group_sc_cap_config_admin',
                'smart_construction_core.group_sc_cap_business_config_admin',
            )
            if (group := self.env.ref(xmlid, raise_if_not_found=False))
        ])
        if privileged & closure:
            raise ValidationError(_('业务能力不能授予平台或系统配置特权。'))
        acl = self.env['ir.model.access'].sudo().search([('active', '=', True), ('group_id', 'in', (closure - base_groups).ids)])
        return {'keys': resolved, 'mappings': mappings, 'roots': sorted(roots.ids),
                'company_scope_mode': self.company_scope_mode,
                'operation_strategy_scope': self.operation_strategy_scope,
                'capability_facts': {key: {'label': definitions[key]['label'],
                                          'operations': mappings[key]['operations']} for key in resolved},
                'graph': [[g.id, sorted(g.implied_ids.ids)] for g in closure.sorted('id')],
                'acl': [[a.id, a.model_id.model, a.group_id.id, a.perm_read, a.perm_write,
                         a.perm_create, a.perm_unlink] for a in acl.sorted('id')]}

    def _grant_roots(self):
        self.ensure_one()
        if self.state != 'published':
            raise UserError(_('只能授权已发布版本。'))
        current = self._resolve_authority()
        snapshot = self.sudo().authority_snapshot
        current_cmp = {
            k: v for k, v in current.items() if k != 'capability_facts'
        }
        snapshot_cmp = {
            k: v for k, v in snapshot.items() if k != 'capability_facts'
        }
        for field in ('company_scope_mode', 'operation_strategy_scope'):
            if field not in snapshot_cmp:
                current_cmp.pop(field, None)
        if 'base_group_xmlids' not in snapshot_cmp:
            current_cmp.pop('base_group_xmlids', None)
        if current_cmp != snapshot_cmp:
            raise UserError(_('能力映射与发布快照不一致，禁止静默改变历史版本授权。'))
        return current['roots']

    def action_publish(self):
        self._check_edit()
        # Atomic even when invoked by another server action which catches errors.
        with self.env.cr.savepoint():
            for version in self:
                role = version.role_id
                if role.state != 'enabled':
                    raise UserError(_('停用角色不能发布版本。'))
                snapshot = version._resolve_authority()
                super(BusinessRoleVersion, version.sudo()).write({
                    'state': 'published', 'authority_snapshot': snapshot,
                    'published_at': fields.Datetime.now(), 'published_by': self.env.uid,
                    'published_role_name': role.name,
                    'published_capabilities_text': '\n'.join(row['label'] for row in snapshot['capability_facts'].values()),
                })
                if version.number > role.current_version_id.number:
                    super(BusinessRole, role).write({'current_version_id': version.id})
                role._event('publish', version)
        return True

    def action_update_role_users(self):
        self.ensure_one()
        return self.role_id.action_update_assigned_users()


class BusinessRoleCapability(models.Model):
    _name = 'sc.business.role.capability'
    _description = '企业角色版本能力'
    _rec_name = 'capability_key'

    version_id = fields.Many2one('sc.business.role.version', required=True, ondelete='cascade', string='授权依据')
    company_id = fields.Many2one(related='version_id.company_id', store=True, readonly=True)
    capability_key = fields.Selection(
        _capability_choices,
        required=True,
        string='可办理业务',
    )
    business_surface = fields.Char(
        '业务办理面',
        compute='_compute_business_surface',
    )
    _sql_constraints = [('version_capability_unique', 'unique(version_id,capability_key)', '同一业务能力无需重复添加。')]

    @api.depends('capability_key')
    def _compute_business_surface(self):
        for row in self:
            fact = business_capability_catalog.business_fact(row.capability_key)
            row.business_surface = (
                str(fact.get("surface_label") or "")
                if fact else ""
            )

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'version_id', 'capability_key'})
        if any(set(vals) - {'version_id', 'capability_key'} for vals in vals_list):
            raise AccessError(_('只能维护版本及业务办理事项。'))
        invalid = [
            str(vals.get('capability_key') or '')
            for vals in vals_list
            if not business_capability_catalog.capability_definition(
                vals.get('capability_key')
            )
        ]
        if invalid:
            raise ValidationError(
                _('存在不可办理或已失效的业务：%s') % '、'.join(sorted(set(invalid)))
            )
        versions = self.env['sc.business.role.version'].browse([v.get('version_id') for v in vals_list]).exists()
        versions._check_edit()
        return super().create(vals_list)

    def write(self, vals):
        self.version_id._check_edit()
        if set(vals) - {'capability_key'}:
            raise AccessError(_('业务事项不能转移到其他版本或公司。'))
        if 'capability_key' in vals and not business_capability_catalog.capability_definition(
            vals.get('capability_key')
        ):
            raise ValidationError(_('存在不可办理或已失效的业务：%s') % vals.get('capability_key'))
        return super().write(vals)

    def unlink(self):
        self.version_id._check_edit()
        return super().unlink()


class BusinessRoleCapabilityGroup(models.Model):
    _name = 'sc.business.role.capability.group'
    _description = '企业角色能力组'
    _rec_name = 'group_xmlid'

    version_id = fields.Many2one('sc.business.role.version', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='version_id.company_id', store=True, readonly=True)
    group_xmlid = fields.Selection(_capability_group_choices, required=True, string='能力组')
    _sql_constraints = [
        (
            'version_capability_group_unique',
            'unique(version_id,group_xmlid)',
            '同一能力组无需重复添加。',
        )
    ]

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'version_id', 'group_xmlid'})
        if any(set(vals) - {'version_id', 'group_xmlid'} for vals in vals_list):
            raise AccessError(_('只能维护版本及能力组。'))
        versions = self.env['sc.business.role.version'].browse(
            [vals.get('version_id') for vals in vals_list]
        ).exists()
        versions._check_edit()
        return super().create(vals_list)

    def write(self, vals):
        self.version_id._check_edit()
        if set(vals) - {'group_xmlid'}:
            raise AccessError(_('能力组不能转移到其他版本或公司。'))
        return super().write(vals)

    def unlink(self):
        self.version_id._check_edit()
        return super().unlink()


class UserRoleAssignment(models.Model):
    _name = 'sc.user.role.assignment'
    _description = '用户企业角色分配'
    _rec_name = 'role_id'

    role_id = fields.Many2one('sc.business.role', string='企业角色', required=True, ondelete='restrict')
    version_id = fields.Many2one('sc.business.role.version', string='授权依据', required=True, ondelete='restrict')
    user_id = fields.Many2one('res.users', string='用户', required=True, ondelete='restrict')
    company_id = fields.Many2one(related='role_id.company_id', store=True, readonly=True, string='所属公司')
    role_configuration_state = fields.Selection(
        related='role_id.configuration_state',
        string='角色权限状态',
        readonly=True,
    )
    state = fields.Selection([('draft', '待生效'), ('active', '已生效'), ('revoked', '已撤销')], default='draft', readonly=True, required=True, copy=False)
    note = fields.Text('授权说明')
    _sql_constraints = [('role_user_unique', 'unique(role_id,user_id)', '该用户已有此角色的分配记录。')]

    @api.onchange('role_id')
    def _onchange_role_id(self):
        for assignment in self:
            if not assignment._origin.id:
                assignment.version_id = assignment.role_id.current_version_id

    def _check_management(self):
        _admin(self.env)
        self.check_access_rights('write')
        self.check_access_rule('write')
        self.role_id._check_management()
        if self.ids:
            self.env.cr.execute('SELECT id FROM sc_user_role_assignment WHERE id = ANY(%s) ORDER BY id FOR UPDATE', (self.ids,))
            self.invalidate_recordset()

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'role_id', 'version_id', 'user_id', 'note'})
        _admin(self.env)
        roles = self.env['sc.business.role'].browse(list(dict.fromkeys(v.get('role_id') for v in vals_list))).exists()
        roles._check_management()
        prepared = []
        for vals in vals_list:
            if set(vals) - {'role_id', 'version_id', 'user_id', 'note'}:
                raise AccessError(_('导入只能指定角色、版本、用户和说明；生效必须通过授权操作。'))
            role = roles.filtered(lambda r: r.id == vals.get('role_id'))
            role.ensure_one()
            version = self.env['sc.business.role.version'].browse(vals.get('version_id') or role.current_version_id.id).exists()
            if not version or version.role_id != role or version.state != 'published':
                raise ValidationError(_('请选择本角色的已发布版本。'))
            version.check_access_rights('read')
            version.check_access_rule('read')
            self.env['res.users'].browse(vals.get('user_id'))._sc_check_runtime_user_management_targets()
            prepared.append(dict(vals, version_id=version.id))
        return super().create(prepared)

    def write(self, vals):
        self._check_management()
        if set(vals) - {'note'}:
            raise AccessError(_('版本和用户不能直接修改，请使用受控迁移或撤销操作。'))
        return super().write(vals)

    def unlink(self):
        self._check_management()
        if any(a.state != 'draft' for a in self):
            raise UserError(_('授权历史必须保留审计记录。'))
        return super().unlink()

    def _source(self):
        self.ensure_one()
        return 'business_role_assignment:%s:version:%s' % (self.id, self.version_id.id)

    def _check_target(self):
        self.ensure_one()
        self.user_id._sc_check_runtime_user_management_targets()
        if self.role_id.state != 'enabled':
            raise UserError(_('停用角色不能授权。'))
        if self.company_id.id not in self.user_id._sc_authorized_company_ids():
            raise AccessError(_('用户没有该公司的平台许可及原生成员授权。'))

    def action_prepare_adjustment(self):
        return self._prepare_change_batches('migrate')

    def _prepare_change_batches(self, operation):
        self._check_management()
        if not self or len(self.role_id) != 1:
            raise UserError(_('请选择同一角色下需要调整的用户。'))
        ordered = self.sorted('id')
        if operation == 'migrate':
            current = self.role_id.current_version_id
            if not current:
                raise UserError(_('当前角色还没有可应用的业务职责。'))
            ordered = ordered.filtered(
                lambda assignment: (
                    assignment.state == 'active'
                    and assignment.version_id != current
                )
            )
            if not ordered:
                raise UserError(_('所选人员已在使用当前角色职责。'))
        batches = self.env['sc.business.role.change'].create([
            {'name': _('%s：用户授权调整（第 %s 批）') % (self.role_id.name, offset // AUTHORITY_BATCH_LIMIT + 1),
             'role_id': self.role_id.id, 'operation': operation,
             'assignment_ids': [(6, 0, ordered[offset:offset + AUTHORITY_BATCH_LIMIT].ids)]}
            for offset in range(0, len(ordered), AUTHORITY_BATCH_LIMIT)
        ])
        return {'type': 'ir.actions.act_window', 'res_model': batches._name,
                'res_id': batches.id if len(batches) == 1 else False,
                'domain': [('id', 'in', batches.ids)],
                'view_mode': 'form' if len(batches) == 1 else 'tree,form', 'target': 'current'}

    def _route_authority_change(self, operation):
        self._check_management()
        if len(self.role_id) != 1:
            raise UserError(_('请选择同一角色下需要调整的用户。'))
        pending = self.filtered(lambda a: a.state != 'active' if operation == 'grant' else a.state == 'active')
        if not pending:
            return True
        if len(pending) > AUTHORITY_BATCH_LIMIT:
            return pending._prepare_change_batches(operation)
        existing = self.env['sc.business.role.change'].search([
            ('role_id', '=', self.role_id.id), ('operation', '=', operation),
            ('state', '=', 'preview'), ('preview_by', '=', self.env.uid),
        ]).filtered(lambda batch: set(batch.assignment_ids.ids) == set(pending.ids))[:1]
        if existing:
            return {'type': 'ir.actions.act_window', 'res_model': existing._name,
                    'res_id': existing.id, 'view_mode': 'form', 'target': 'current'}
        batch = self.env['sc.business.role.change'].create({
            'name': _('%s：用户授权办理') % self.role_id.name,
            'role_id': self.role_id.id, 'operation': operation,
            'assignment_ids': [(6, 0, pending.ids)],
        })
        batch.action_preview()
        batch.action_execute()
        return {'type': 'ir.actions.act_window', 'res_model': batch._name,
                'res_id': batch.id, 'view_mode': 'form', 'target': 'current'}

    def action_activate(self):
        return self._route_authority_change('grant')

    def action_revoke(self):
        return self._route_authority_change('revoke')

    def _apply_activation(self):
        if len(self) > AUTHORITY_BATCH_LIMIT:
            raise UserError(_("每次最多处理 %s 人，请分批办理。") % AUTHORITY_BATCH_LIMIT)
        self._check_management()
        self.user_id._sc_lock_group_authority()
        with self.env.cr.savepoint():
            for assignment in self:
                if assignment.state == 'active':
                    continue
                assignment._check_target()
                assignment.user_id._sc_replace_group_authority_source(assignment._source(), assignment.version_id._grant_roots())
                assignment.user_id._sc_explicit_group_roots()
                super(UserRoleAssignment, assignment).write({'state': 'active'})
                assignment.role_id._event('activate', assignment.version_id, assignment)
        self.env.registry.clear_cache()
        return True

    def _apply_revocation(self):
        if len(self) > AUTHORITY_BATCH_LIMIT:
            raise UserError(_("每次最多处理 %s 人，请分批办理。") % AUTHORITY_BATCH_LIMIT)
        self._check_management()
        self.user_id._sc_lock_group_authority()
        with self.env.cr.savepoint():
            for assignment in self:
                if assignment.state != 'active':
                    continue
                try:
                    user = assignment.user_id
                    user._sc_explicit_group_roots()
                    if assignment._source() not in verified_sources(user.sudo().sc_group_authority_state):
                        raise GroupAuthorityGap('GROUP_AUTHORITY_ASSIGNMENT_SOURCE_MISSING')
                except GroupAuthorityGap as error:
                    raise UserError(_('授权来源不一致，撤销未执行：%s') % error) from error
                user._sc_replace_group_authority_source(assignment._source(), [])
                user._sc_explicit_group_roots()
                super(UserRoleAssignment, assignment).write({'state': 'revoked'})
                assignment.role_id._event('revoke', assignment.version_id, assignment)
        self.env.registry.clear_cache()
        return True


class BusinessRoleDutyWizardLine(models.TransientModel):
    _name = 'sc.business.role.duty.wizard.line'
    _description = '企业角色职责配置行'
    _order = 'id'

    wizard_id = fields.Many2one(
        'sc.business.role.duty.wizard',
        required=True,
        ondelete='cascade',
    )
    capability_key = fields.Selection(
        _capability_choices,
        required=True,
        string='业务办理事项',
    )
    business_surface = fields.Char(
        '业务办理面',
        compute='_compute_business_surface',
    )

    @api.depends('capability_key')
    def _compute_business_surface(self):
        for line in self:
            fact = business_capability_catalog.business_fact(line.capability_key)
            line.business_surface = str((fact or {}).get('surface_label') or '')


class BusinessRoleDutyWizard(models.TransientModel):
    _name = 'sc.business.role.duty.wizard'
    _description = '企业角色业务职责配置'

    role_id = fields.Many2one(
        'sc.business.role',
        required=True,
        readonly=True,
        ondelete='cascade',
    )
    capability_line_ids = fields.One2many(
        'sc.business.role.duty.wizard.line',
        'wizard_id',
        string='可办理业务',
        required=True,
    )
    company_scope_mode = fields.Selection(
        COMPANY_SCOPE_MODES,
        required=True,
        default='role_company',
    )
    operation_strategy_scope = fields.Selection(
        OPERATION_STRATEGY_SCOPES,
        required=True,
        default='all',
    )
    current_capabilities_text = fields.Text(
        related='role_id.current_capabilities_text',
        string='当前已生效业务职责',
        readonly=True,
    )
    active_user_count = fields.Integer(
        related='role_id.active_user_count',
        string='已授权人员',
        readonly=True,
    )

    def action_apply(self):
        self.ensure_one()
        role = self.role_id
        role._check_management()
        draft = role.draft_version_id.exists()
        if not draft or draft.state != 'draft':
            raise UserError(_('当前没有可保存的角色职责调整，请重新打开配置。'))
        keys = list(dict.fromkeys(
            self.capability_line_ids.mapped('capability_key')
        ))
        if not keys:
            raise UserError(_('请至少选择一项可办理业务。'))
        draft.write({
            'capability_line_ids': [
                (5, 0, 0),
                *[(0, 0, {'capability_key': key}) for key in keys],
            ],
            'company_scope_mode': self.company_scope_mode,
            'operation_strategy_scope': self.operation_strategy_scope,
        })
        role.action_publish_draft()
        if role.pending_user_count:
            return role.action_update_assigned_users()
        return role._workflow_action(_('%s：业务职责已生效') % role.name)


class BusinessRoleAssignmentWizard(models.TransientModel):
    _name = 'sc.business.role.assignment.wizard'
    _description = '企业角色分配人员'

    role_id = fields.Many2one(
        'sc.business.role',
        string='企业角色',
        required=True,
        ondelete='cascade',
        domain=[('state', '=', 'enabled')],
    )
    user_ids = fields.Many2many(
        'res.users',
        string='授权人员',
        required=True,
        domain=[('share', '=', False), ('active', '=', True),
                ('sc_runtime_company_maintainable', '=', True)],
    )
    current_capabilities_text = fields.Text(
        related='role_id.current_capabilities_text',
        string='本次授予的业务职责',
        readonly=True,
    )
    active_user_count = fields.Integer(
        related='role_id.active_user_count',
        string='已授权人员',
        readonly=True,
    )
    pending_user_count = fields.Integer(
        related='role_id.pending_user_count',
        string='待更新人员',
        readonly=True,
    )

    def action_confirm(self):
        self.ensure_one()
        self.role_id._check_management()
        if not self.role_id.current_version_id:
            raise UserError(_('请先配置并保存角色业务职责。'))
        users = self.user_ids.sorted('id')
        if not users:
            raise UserError(_('请选择需要授权的人员。'))
        users._sc_check_runtime_user_management_targets()
        Assignment = self.env['sc.user.role.assignment']
        existing = Assignment.search([
            ('role_id', '=', self.role_id.id),
            ('user_id', 'in', users.ids),
        ])
        active_users = existing.filtered(lambda row: row.state == 'active').mapped('user_id')
        pending = existing.filtered(lambda row: row.state != 'active')
        missing_users = users - active_users - pending.mapped('user_id')
        if missing_users:
            pending |= Assignment.create([
                {
                    'role_id': self.role_id.id,
                    'version_id': self.role_id.current_version_id.id,
                    'user_id': user.id,
                }
                for user in missing_users
            ])
        if not pending:
            raise UserError(_('所选人员已获得该角色授权。'))
        return pending._route_authority_change('grant')


class BusinessRoleEvent(models.Model):
    _name = 'sc.business.role.event'
    _description = '企业角色授权审计'
    _order = 'id desc'

    role_id = fields.Many2one('sc.business.role', ondelete='restrict', string='企业角色')
    version_id = fields.Many2one('sc.business.role.version', ondelete='restrict', string='授权依据')
    assignment_id = fields.Many2one('sc.user.role.assignment', ondelete='restrict', string='分配记录')
    company_id = fields.Many2one('res.company', required=True)
    actor_id = fields.Many2one('res.users', required=True, string='操作人')
    action = fields.Selection([('publish', '发布'), ('activate', '授权生效'), ('revoke', '移除角色职责'), ('migrate', '调整角色职责')], required=True, string='操作')
    capability_keys = fields.Json('能力快照')
    details = fields.Json('变更详情', readonly=True)
    summary = fields.Text('当时授权事实', readonly=True)

    @api.model
    def _append(self, vals):
        return super(BusinessRoleEvent, self.sudo()).create(vals)

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_('审计记录由授权操作生成。'))

    def write(self, vals):
        raise AccessError(_('审计记录不可修改。'))

    def unlink(self):
        raise AccessError(_('审计记录不可删除。'))
