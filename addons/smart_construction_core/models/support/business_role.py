"""Enterprise role identity, immutable editions and explicit native authority sources."""
from copy import deepcopy
from uuid import uuid4

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_core.security.first_authorization import TENANT_OWNER_ROLE_CODE
from odoo.addons.smart_core.security.group_assignment import GroupAuthorityGap, apply_commands, verified_sources
from ...services import capability_registry
from ...services.handling_capability_catalog import (
    resolve_handling_capabilities,
)
from ...services.product_default_roles import (
    AUTHORITY_SNAPSHOT_SCHEMA_VERSION,
    PROJECT_AMOUNT_CAPABILITY_GROUPS,
    SOURCE_KIND as PRODUCT_DEFAULT_SOURCE,
    load_product_default_roles,
    is_install_reconcilable_authority,
    is_purchase_read_acl_completion,
    product_default_role,
    product_default_authority_snapshot,
)

AUTHORITY_BATCH_LIMIT = 50
ENTERPRISE_SOURCE = "enterprise"
ENTERPRISE_ROLE_BASE_GROUPS = ["base.group_user"]
AUTHORITY_SOURCE_ENTERPRISE_ADMIN = "enterprise_admin"
AUTHORITY_SOURCE_VERIFIED_OPENING = "verified_opening"
AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT = "verified_supplement"
AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER = "verified_tenant_owner"
TENANT_OWNER_GROUP = "smart_construction_core.group_sc_role_tenant_owner"
MANAGED_GRANT_SOURCES = (
    AUTHORITY_SOURCE_VERIFIED_OPENING, AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT, AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER,
)
SUPPLEMENT_ROLE_CODE = "executive"
FIRST_AUTHORIZATION_ROLE_CODE = "business_config_admin"
ROLE_SETUP_VERSION_FIELDS = {
    'draft_company_scope_mode': 'company_scope_mode',
    'draft_operation_strategy_scope': 'operation_strategy_scope',
    'draft_amount_operating': 'amount_operating',
    'draft_amount_funding': 'amount_funding',
}
AMOUNT_ACCESS_LABELS = {
    'operating': '经营金额',
    'funding': '资金金额',
    'cost_profit': '成本利润',
}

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
CONTROLLED_PRODUCT_ROLE_CODES = frozenset({
    "system_admin",
    "experience",
    "business_full",
    TENANT_OWNER_ROLE_CODE,
})
CONTROLLED_ASSIGNMENT_GROUP_XMLIDS = (
    "base.group_erp_manager",
    "base.group_system",
    "smart_core.group_smart_core_admin",
    "smart_core.group_smart_core_security_admin",
    "smart_core.group_smart_core_scene_admin",
    "smart_core.group_smart_core_user_activation_admin",
    "smart_construction_core.group_sc_cap_config_admin",
    "smart_construction_core.group_sc_super_admin",
    "smart_construction_core.group_sc_role_experience",
    "smart_construction_core.group_sc_role_temporary_finance",
    TENANT_OWNER_GROUP,
)


def _published_capability_summary(snapshot):
    if not snapshot:
        return ""
    lines = [snapshot["description"]] if snapshot.get("description") else []
    for key, caption, choices in (
        ("company_scope_mode", "企业范围", COMPANY_SCOPE_MODES),
        ("operation_strategy_scope", "经营方式", OPERATION_STRATEGY_SCOPES),
    ):
        label = dict(choices).get(snapshot.get(key))
        if label:
            lines.append(f"{caption}：{label}")
    if "project_amount_access" in snapshot:
        amounts = [label for key, label in AMOUNT_ACCESS_LABELS.items() if key in snapshot["project_amount_access"]]
        lines.append("可见金额：" + ("、".join(amounts) or "无"))
    if snapshot.get("approval_handling") == "enterprise_rules":
        lines.append("审批按企业审批规则确定。")
    business = snapshot.get("business_capability_facts") or {}
    groups = snapshot.get("capability_group_facts") or {}
    business_by_group = {fact["group_xmlid"]: fact for fact in business.values() if fact.get("group_xmlid")}
    for group, fact in groups.items():
        label = (business_by_group.get(group) or fact).get("label")
        if label:
            lines.append(label)
    lines.extend(fact["label"] for fact in (snapshot.get("handling_capability_facts") or {}).values()
                 if fact.get("label"))
    return "\n".join(dict.fromkeys(lines))


def _editable_capabilities(env, snapshot):
    """Keep explicitly chosen duties separate from implied read dependencies."""
    selected = set(snapshot.get('capability_group_xmlids') or ())
    if snapshot.get('source_kind') != PRODUCT_DEFAULT_SOURCE or not snapshot.get('group_xmlids'):
        return selected
    # Product defaults store a flattened closure. Use the *frozen* role edges,
    # not today's graph, when comparing an earlier version with an edited one.
    edges = dict(snapshot.get('graph') or ())
    roots = {env.ref(key).id for key in snapshot['group_xmlids']}
    direct = roots | {child for root in roots for child in edges.get(root, ())}
    for key in tuple(selected):
        group = env.ref(key).sudo()
        code = group.sc_business_capability_code or ''
        if group.id not in direct and code.startswith((
            'contract.', 'settlement.', 'general_contract.', 'contract_change.',
            'site_variation.', 'subcontract_variation.',
        )):
            selected.remove(key)
    return selected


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


def _controlled_assignment_groups(env):
    return env['res.groups'].sudo().browse([
        group.id
        for xmlid in CONTROLLED_ASSIGNMENT_GROUP_XMLIDS
        if (group := env.ref(xmlid, raise_if_not_found=False))
    ])


def _capability_group_choices(self):
    return [
        (
            row["xmlid"],
            row["label"],
        )
        for row in capability_registry.selectable_capability_groups(self.env)
    ]


def _handling_capability_choices(self):
    from ...services.handling_capability_catalog import (
        handling_capability_catalog,
    )

    return [
        (row["key"], "%s · %s" % (row["label"], row["key"]))
        for row in handling_capability_catalog(self.env)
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
    pending_initial_user_count = fields.Integer(
        '未生效人员', compute='_compute_role_workflow_summary',
    )
    initial_capability_group_ids = fields.Many2many(
        'res.groups', string='业务权限',
        compute='_compute_initial_selection', readonly=False,
    )
    initial_user_ids = fields.Many2many(
        'res.users', string='授权人员（可选）',
        compute='_compute_initial_selection', readonly=False,
    )
    draft_uses_group_permissions = fields.Boolean(
        compute='_compute_draft_uses_group_permissions',
    )
    draft_version_id = fields.Many2one(
        'sc.business.role.version',
        readonly=True,
        copy=False,
        ondelete='set null',
    )
    draft_capability_group_line_ids = fields.One2many(
        related='draft_version_id.capability_group_line_ids',
        readonly=False,
    )
    draft_capability_line_ids = fields.One2many(
        related='draft_version_id.capability_line_ids',
        readonly=False,
        string='产品办理能力',
    )
    draft_company_scope_mode = fields.Selection(
        COMPANY_SCOPE_MODES,
        related='draft_version_id.company_scope_mode',
        readonly=False,
    )
    draft_operation_strategy_scope = fields.Selection(
        OPERATION_STRATEGY_SCOPES,
        related='draft_version_id.operation_strategy_scope',
        readonly=False,
    )
    draft_amount_operating = fields.Boolean(related='draft_version_id.amount_operating', readonly=False)
    draft_amount_funding = fields.Boolean(related='draft_version_id.amount_funding', readonly=False)
    current_amount_access_text = fields.Char('当前金额权限', compute='_compute_role_workflow_summary')
    _sql_constraints = [('company_code_unique', 'unique(company_id,code)', '角色编码在公司内必须唯一。')]

    def _compute_initial_selection(self):
        for role in self:
            role.initial_capability_group_ids = self.env['res.groups']
            role.initial_user_ids = self.env['res.users']

    @api.depends('source_kind', 'draft_version_id.capability_group_line_ids')
    def _compute_draft_uses_group_permissions(self):
        for role in self:
            role.draft_uses_group_permissions = (
                role.source_kind == PRODUCT_DEFAULT_SOURCE
                or bool(role.draft_version_id.capability_group_line_ids)
            )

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
        'current_version_id.capability_group_line_ids.group_xmlid',
        'assignment_ids.state',
        'assignment_ids.version_id',
    )
    def _compute_role_workflow_summary(self):
        for role in self:
            snapshot = (
                role.current_version_id.sudo().authority_snapshot
                if role.current_version_id else {}
            ) or {}
            role.current_capabilities_text = _published_capability_summary(snapshot)
            role.current_amount_access_text = '、'.join(
                _(label) for key, label in AMOUNT_ACCESS_LABELS.items()
                if key in (snapshot.get('project_amount_access') or ())
            ) or _('无')
            active = role.assignment_ids.filtered(lambda assignment: assignment.state == 'active')
            role.active_user_count = len(active)
            role.pending_initial_user_count = len(role.assignment_ids.filtered(lambda row: row.state == 'draft'))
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
            if role.code == TENANT_OWNER_ROLE_CODE:
                raise AccessError(_("租户所有者仅可通过平台受控授权维护。"))

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'code' in fields_list and 'code' not in values:
            values['code'] = 'role_' + uuid4().hex
        return values

    @api.model_create_multi
    def create(self, vals_list):
        identity_fields = {'name', 'code', 'company_id', 'description'}
        _reject_context_defaults(self, identity_fields | {'draft_amount_operating', 'draft_amount_funding'})
        _admin(self.env)
        product_codes = {
            row['role_code']
            for row in load_product_default_roles(self.env)['roles']
        }
        prepared = []
        setups = []
        for incoming in vals_list:
            vals = dict(incoming)
            selected_groups = vals.pop('initial_capability_group_ids', None)
            selected_people = vals.pop('initial_user_ids', None)
            settings = {
                target: vals.pop(field)
                for field, target in ROLE_SETUP_VERSION_FIELDS.items()
                if field in vals
            }
            if set(vals) - identity_fields:
                raise AccessError(_('角色版本、状态和分配由受控操作维护。'))
            if str(vals.get('code') or '').strip() in product_codes | {TENANT_OWNER_ROLE_CODE}:
                raise ValidationError(_('该角色编码由产品默认角色保留。'))
            company = self.env['res.company'].browse(vals.get('company_id') or self.env.company.id)
            _company(self.env, company)
            setups.append((settings, selected_groups, selected_people))
            prepared.append(vals)
        roles = super().create(prepared)
        for role, (settings, selected_groups, selected_people) in zip(roles, setups):
            if settings or selected_groups is not None or selected_people is not None:
                role._configure_at_creation(settings, selected_groups, selected_people)
        return roles

    def _configure_at_creation(self, settings, selected_groups, selected_people):
        self.ensure_one()
        try:
            group_ids = apply_commands(set(), selected_groups or [])
            user_ids = apply_commands(set(), selected_people or [])
        except GroupAuthorityGap as error:
            raise ValidationError(_('请选择现有业务权限和系统用户。')) from error
        if not group_ids:
            raise ValidationError(_('请至少选择一项业务权限。'))
        groups = self.env['res.groups'].browse(sorted(group_ids)).exists()
        group_xmlids = groups.get_external_id()
        allowed = capability_registry.selectable_capability_group_xmlids(self.env)
        if set(groups.ids) != group_ids or any(group_xmlids[group.id] not in allowed for group in groups):
            raise ValidationError(_('存在不可分配或已失效的业务权限。'))
        settings['capability_group_line_ids'] = [
            fields.Command.create({'group_xmlid': group_xmlids[group.id]})
            for group in groups
        ]
        users = self.env['res.users'].browse(sorted(user_ids)).exists()
        if set(users.ids) != user_ids:
            raise ValidationError(_('选中的系统用户已不存在。'))
        if users:
            users._sc_check_runtime_user_management_targets()
        version = self.env['sc.business.role.version'].create({'role_id': self.id, **settings})
        version._publish_authority()
        if users:
            self._grant_initial_users(users)

    def _grant_initial_users(self, users):
        assignments = self.env['sc.user.role.assignment'].create([
            {'role_id': self.id, 'user_id': user.id} for user in users
        ])
        if len(assignments) <= AUTHORITY_BATCH_LIMIT:
            action = assignments.action_activate()
            batch = self.env[action['res_model']].browse(action['res_id'])
            if batch.state == 'failed':
                raise UserError(batch.result_text)
            return
        batches = assignments._create_change_batches('grant')
        batches.action_preview()
        batches.action_schedule()

    def write(self, vals):
        self._check_management()
        draft_fields = {
            'draft_capability_group_line_ids',
            'draft_capability_line_ids',
            *ROLE_SETUP_VERSION_FIELDS,
        }
        if set(vals) - {'name', 'description'} - draft_fields:
            raise AccessError(_('角色身份建立后只能修改名称和职责说明。'))
        if set(vals) & draft_fields:
            for role in self:
                draft = role.draft_version_id
                if (
                    not draft
                    or draft.state != 'draft'
                    or draft.role_id != role
                ):
                    raise UserError(_('请先打开角色职责调整并保持未发布状态。'))
        return super().write(vals)

    def unlink(self):
        self._check_management()
        if any(role.version_ids or role.assignment_ids for role in self):
            raise UserError(_('已有版本或授权历史的角色不可删除。'))
        return super().unlink()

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
        snapshot = current.sudo().authority_snapshot or {}
        draft = self.version_ids.filtered(
            lambda version: version.state == 'draft'
        ).sorted('number', reverse=True)[:1]
        version = draft
        if not version:
            version_values = {
                'role_id': self.id,
                'company_scope_mode': (
                    current.company_scope_mode if current else 'role_company'
                ),
                'operation_strategy_scope': (
                    current.operation_strategy_scope if current else 'all'
                ),
                'amount_operating': 'operating' in (snapshot.get('project_amount_access') or ()),
                'amount_funding': 'funding' in (snapshot.get('project_amount_access') or ()),
            }
            if self.source_kind == PRODUCT_DEFAULT_SOURCE:
                if current:
                    current._grant_roots()
                group_xmlids = _editable_capabilities(self.env, snapshot)
                allowed = capability_registry.selectable_capability_group_xmlids(self.env)
                version_values['capability_group_line_ids'] = [
                    (0, 0, {'group_xmlid': xmlid})
                    for xmlid in sorted(set(group_xmlids) & allowed)
                ]
            else:
                handling_keys = snapshot.get('handling_capability_keys') or []
                if handling_keys:
                    version_values['capability_line_ids'] = [
                        (0, 0, {'capability_key': key}) for key in handling_keys
                    ]
                elif current:
                    version_values['capability_group_line_ids'] = [
                        (0, 0, {'group_xmlid': xmlid})
                        for xmlid in current.capability_group_line_ids.mapped('group_xmlid')
                    ]
            version = self.env['sc.business.role.version'].create(version_values)
        version._prepare_default_role_draft()
        super(BusinessRole, self).write({'draft_version_id': version.id})
        return self._workflow_action(_('%s：配置业务职责') % self.name)

    def action_review_draft(self):
        self.ensure_one()
        self._check_management()
        version = self.draft_version_id.exists()
        if not version:
            raise UserError(_('当前没有待保存的角色业务权限。'))
        version._check_edit()
        Change = self.env['sc.business.role.change']
        change = Change.search([
            ('publication_version_id', '=', version.id),
            ('state', 'in', ['draft', 'preview']),
            ('create_uid', '=', self.env.uid),
        ], limit=1)
        if not change:
            change = Change.create({
                'name': _('%s：业务权限变更') % self.name,
                'role_id': self.id, 'operation': 'migrate',
            })
            change._bind_publication(version)
        return self.env['sc.user.role.assignment']._role_change_action(change, single=True)

    def action_publish_draft(self):
        return self.action_review_draft()

    def _publish_confirmed_draft(self):
        self.ensure_one()
        self._check_management()
        draft = self.draft_version_id.exists()
        if not draft or draft.state != 'draft':
            raise UserError(_('当前没有待保存的角色职责调整。'))
        draft._publish_authority()
        super(BusinessRole, self).write({'draft_version_id': False})
        return self._workflow_action(_('%s：业务职责已生效') % self.name)

    def action_discard_draft(self):
        """Discard an unsaved duty adjustment without touching live authority."""
        self.ensure_one()
        self._check_management()
        draft = self.draft_version_id.exists()
        if not draft:
            return self._workflow_action(self.name)
        if draft.state != 'draft':
            raise UserError(_('当前调整已经生效，不能作为未保存调整取消。'))
        changes = self.env['sc.business.role.change'].sudo().search([
            ('publication_version_id', '=', draft.id),
        ])
        if any(change.state == 'preview' for change in changes):
            raise UserError(_('请先取消待确认或审批中的权限变更。'))
        super(BusinessRole, self).write({'draft_version_id': False})
        if changes:
            super(BusinessRoleVersion, draft.sudo()).write({'state': 'discarded'})
        else:
            draft.unlink()
        return self._workflow_action(_('%s：已取消未保存的职责调整') % self.name)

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
                'uid': self.env.uid,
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

    def action_open_role_changes(self):
        self.ensure_one()
        self._check_management()
        batches = self.env['sc.business.role.change'].search([
            ('role_id', '=', self.id),
            ('state', 'in', ['draft', 'preview', 'failed']),
        ])
        return self.env['sc.user.role.assignment']._role_change_action(
            batches, single=len(batches) == 1,
        )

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
        return candidates._prepare_change_batches('migrate')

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
            if row.get("enterprise_role") is True
            and (not selected_codes or row["role_code"] in selected_codes)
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
                description = (
                    definition.get("description")
                    or _("产品默认角色，来源：%s") % catalog["authority"]
                )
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

    def _reconcile_product_default_authority_for_assignment(self):
        """Complete default-role installation facts before their first use.

        Optional product modules can install native ACL rows after the core
        module materializes its default roles. A role with no assignment
        history has not bound an enterprise user to the partial installation
        snapshot, so its current default may point to a newly materialized
        immutable version. Any existing assignment history remains untouched.
        """
        for role in self:
            if (
                role.source_kind != PRODUCT_DEFAULT_SOURCE
                or not role.source_key
                or role.assignment_ids
            ):
                continue
            current = role.current_version_id
            if current and current.source_kind != PRODUCT_DEFAULT_SOURCE:
                continue
            catalog = load_product_default_roles(self.env)
            definition = next(
                (
                    row
                    for row in catalog["roles"]
                    if row["role_code"] == role.source_key
                ),
                None,
            )
            if not definition:
                raise UserError(
                    _('产品默认角色目录缺少当前角色：%s') % role.source_key
                )
            installed_snapshot = product_default_authority_snapshot(
                self.env,
                definition,
            )
            current_snapshot = (
                current.sudo().authority_snapshot
                if current
                else {}
            )
            if (
                current
                and current_snapshot.get("native_authority_digest")
                == definition["native_authority_digest"]
            ):
                continue
            if current and not is_install_reconcilable_authority(
                self.env,
                current_snapshot,
                installed_snapshot,
            ):
                continue
            version, _created = self.env[
                'sc.business.role.version'
            ].sudo()._ensure_product_default_version(role, definition)
            if role.current_version_id != version:
                super(BusinessRole, role).write({
                    'current_version_id': version.id,
                })
                role.invalidate_recordset(['current_version_id'])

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
            'capability_keys': version.capability_group_line_ids.mapped('group_xmlid'),
            'details': {'role_name': self.name, 'actor_name': self.env.user.name,
                        'user_name': assignment.user_id.name if assignment else False,
                        'capability_group_facts': version.sudo().authority_snapshot.get(
                            'capability_group_facts', {}
                        ),
                        'project_amount_access': version.sudo().authority_snapshot.get(
                            'project_amount_access', []
                        ),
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
    state = fields.Selection([('draft', '草稿'), ('published', '已发布'), ('discarded', '已取消')], default='draft', required=True, readonly=True, copy=False)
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
    amount_operating = fields.Boolean('经营金额')
    amount_funding = fields.Boolean('资金金额')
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
        capability_group_xmlids = [
            xmlid
            for xmlid in definition.get("capability_group_xmlids") or []
            if xmlid in capability_registry.selectable_capability_group_xmlids(
                self.env
            )
        ]
        handling_capability_keys = list(
            definition.get("handling_capability_keys") or []
        )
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
                for key in handling_capability_keys
            ],
        })
        snapshot = product_default_authority_snapshot(self.env, definition)
        if handling_capability_keys:
            handling_resolution = resolve_handling_capabilities(
                self.env,
                handling_capability_keys,
            )
            snapshot.update({
                "handling_capability_keys": handling_resolution[
                    "handling_capability_keys"
                ],
                "handling_capability_facts": handling_resolution[
                    "handling_capability_facts"
                ],
                "industry_capabilities": handling_resolution[
                    "industry_capabilities"
                ],
            })
        else:
            snapshot.update({
                "handling_capability_keys": [],
                "handling_capability_facts": {},
                "industry_capabilities": [],
            })
        super(BusinessRoleVersion, version).write({
            "state": "published",
            "authority_snapshot": snapshot,
            "published_at": fields.Datetime.now(),
            "published_by": self.env.uid,
            "published_role_name": role.name,
            "published_capabilities_text": _published_capability_summary(snapshot)
                or (_("产品默认角色：%s") % definition["label"]),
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
            'amount_operating',
            'amount_funding',
            'capability_line_ids',
            'capability_group_line_ids',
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
                'amount_operating',
                'amount_funding',
                'capability_line_ids',
                'capability_group_line_ids',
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
            'amount_operating',
            'amount_funding',
            'capability_line_ids',
            'capability_group_line_ids',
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
        handling_keys = sorted(set(
            self.capability_line_ids.mapped('capability_key')
        ))
        handling_resolution = (
            resolve_handling_capabilities(self.env, handling_keys)
            if handling_keys else None
        )
        selected = (
            list(handling_resolution["native_capability_group_xmlids"])
            if handling_resolution
            else sorted(set(
                self.capability_group_line_ids.mapped('group_xmlid')
            ))
        )
        base_group_xmlids = list(self.sudo().base_group_xmlids or [])
        if not selected and not base_group_xmlids:
            raise ValidationError(_('请至少选择一项可办理业务。'))
        capability_labels = {
            row['xmlid']: row['label']
            for row in capability_registry.selectable_capability_groups(self.env)
        }
        unknown = sorted(set(selected) - capability_labels.keys())
        if unknown:
            raise ValidationError(
                _('存在不可分配或已失效的能力组：%s') % '、'.join(unknown)
            )
        roots = self.env['res.groups'].sudo().browse()
        if base_group_xmlids:
            if self.role_id.source_kind != PRODUCT_DEFAULT_SOURCE:
                raise ValidationError(
                    _('企业自定义角色的权限必须通过产品能力组配置。')
                )
            else:
                definition = product_default_role(
                    self.role_id.source_key or self.role_id.code,
                    self.env,
                )
                declared_identity_groups = set(
                    definition.get('identity_group_xmlids') or []
                )
                allowed_base = declared_identity_groups | set(ENTERPRISE_ROLE_BASE_GROUPS)
                if 'cost_profit' in definition.get('project_amount_access', ()):
                    allowed_base.add(PROJECT_AMOUNT_CAPABILITY_GROUPS['cost_profit'])
                invalid_base = sorted(set(base_group_xmlids) - allowed_base)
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
        for xmlid in selected:
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if not group or str(getattr(group, '_name', '')) != 'res.groups':
                raise ValidationError(_('能力组不存在：%s') % xmlid)
            roots |= group
        amount_ids = {
            kind: self.env.ref(xmlid).id
            for kind, xmlid in PROJECT_AMOUNT_CAPABILITY_GROUPS.items()
        }
        roots |= self.env['res.groups'].sudo().browse([
            amount_ids[kind] for kind in ('operating', 'funding') if self['amount_' + kind]
        ])
        closure = roots | roots.trans_implied_ids
        amount_access = [kind for kind, group_id in amount_ids.items() if group_id in closure.ids]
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
            raise ValidationError(_('企业业务角色不能授予平台管理员特权。'))
        access = self.env['ir.model.access'].sudo().with_context(active_test=False).search([
            ('active', '=', True),
            ('group_id', 'in', closure.ids),
        ])
        return {
            'company_scope_mode': self.company_scope_mode,
            'operation_strategy_scope': self.operation_strategy_scope,
            **({'project_amount_access': amount_access} if amount_access else {}),
            'capability_group_xmlids': sorted(selected),
            'base_group_xmlids': base_group_xmlids,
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
            'capability_group_facts': {
                xmlid: {'label': capability_labels[xmlid] or xmlid}
                for xmlid in selected
            },
            'handling_capability_keys': (
                handling_resolution["handling_capability_keys"]
                if handling_resolution else []
            ),
            'handling_capability_facts': (
                handling_resolution["handling_capability_facts"]
                if handling_resolution else {}
            ),
            'industry_capabilities': (
                handling_resolution["industry_capabilities"]
                if handling_resolution else []
            ),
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

        recovery = _(
            '请由企业配置管理员在角色详情选择「恢复产品默认权限」后重试。'
            '已有人员仍需通过授权调整流程更新。'
        )
        if sorted(roots.ids) != sorted(snapshot.get('roots') or []):
            raise ValidationError(_('产品默认角色版本的原生权限来源发生漂移。') + recovery)
        schema_version = int(snapshot.get('authority_snapshot_schema_version') or 0)
        if schema_version >= AUTHORITY_SNAPSHOT_SCHEMA_VERSION:
            closure = roots | roots.trans_implied_ids
            current_graph = [
                [group.id, sorted(group.implied_ids.ids)]
                for group in closure.sorted('id')
            ]
            if current_graph != snapshot.get('graph'):
                raise ValidationError(_('产品默认角色版本的权限继承图发生漂移。') + recovery)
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
            if current_acl != snapshot.get('acl') and not is_purchase_read_acl_completion(
                self.env, snapshot.get('acl'), current_acl,
            ):
                raise ValidationError(_('产品默认角色的已发布 ACL 与当前产品配置不一致。') + recovery)
        return deepcopy(snapshot)

    def _resolve_authority(self):
        self.ensure_one()
        return self._resolve_capability_group_authority()

    def _grant_roots(self):
        self.ensure_one()
        if self.state != 'published':
            raise UserError(_('只能授权已发布版本。'))
        current = self._resolve_authority()
        snapshot = self.sudo().authority_snapshot
        current_cmp = {
            k: v for k, v in current.items() if k != 'capability_group_facts'
        }
        snapshot_cmp = {
            k: v for k, v in snapshot.items() if k != 'capability_group_facts'
        }
        for field in ('company_scope_mode', 'operation_strategy_scope'):
            if field not in snapshot_cmp:
                current_cmp.pop(field, None)
        if 'project_amount_access' not in snapshot_cmp and not (self.amount_operating or self.amount_funding):
            current_cmp.pop('project_amount_access', None)
        if 'base_group_xmlids' not in snapshot_cmp:
            current_cmp.pop('base_group_xmlids', None)
        if (
            'acl' in snapshot_cmp
            and current_cmp.get('acl') != snapshot_cmp['acl']
            and is_purchase_read_acl_completion(self.env, snapshot_cmp['acl'], current_cmp.get('acl'))
        ):
            current_cmp['acl'] = snapshot_cmp['acl']
        if current_cmp != snapshot_cmp:
            raise UserError(_('能力映射与发布快照不一致，禁止静默改变历史版本授权。'))
        return current['roots']

    def _sc_enterprise_assignment_groups(self, *, preview_roots=None):
        """Return groups an enterprise role assignment is allowed to grant."""
        self.ensure_one()
        role = self.role_id
        if (
            role.source_kind == PRODUCT_DEFAULT_SOURCE
            and (role.source_key or role.code) in CONTROLLED_PRODUCT_ROLE_CODES
        ):
            raise AccessError(_('受控产品身份不能通过普通企业角色分配授予。'))
        group_ids = self._grant_roots() if preview_roots is None else preview_roots
        roots = self.env['res.groups'].sudo().browse(group_ids).exists()
        groups = roots | roots.trans_implied_ids
        controlled = _controlled_assignment_groups(self.env)
        if groups & controlled:
            raise AccessError(_('企业角色分配不能授予平台、技术或受控体验身份。'))
        return groups

    def _prepare_default_role_draft(self):
        self.ensure_one()
        retained_cost_group = PROJECT_AMOUNT_CAPABILITY_GROUPS['cost_profit']
        if (
            self.role_id.source_kind != PRODUCT_DEFAULT_SOURCE
            or self.source_kind == PRODUCT_DEFAULT_SOURCE
            or self.sudo().base_group_xmlids in (
                ENTERPRISE_ROLE_BASE_GROUPS, [*ENTERPRISE_ROLE_BASE_GROUPS, retained_cost_group],
            )
        ):
            return
        handling_keys = self.capability_line_ids.mapped('capability_key')
        previous = self.role_id.current_version_id.sudo().authority_snapshot or {}
        values = {'base_group_xmlids': [
            *ENTERPRISE_ROLE_BASE_GROUPS,
            *([retained_cost_group] if 'cost_profit' in (previous.get('project_amount_access') or ()) else []),
        ]}
        if handling_keys:
            selected = resolve_handling_capabilities(
                self.env, handling_keys,
            )['native_capability_group_xmlids']
            values.update(
                capability_line_ids=[(5, 0, 0)],
                capability_group_line_ids=[
                    (5, 0, 0),
                    *[(0, 0, {'group_xmlid': xmlid}) for xmlid in sorted(set(selected))],
                ],
            )
        super(BusinessRoleVersion, self.sudo()).write(values)

    def action_publish(self):
        if any(version == version.role_id.draft_version_id for version in self):
            self.ensure_one()
            return self.role_id.action_review_draft()
        return self._publish_authority()

    def _publish_authority(self):
        self._check_edit()
        # Atomic even when invoked by another server action which catches errors.
        with self.env.cr.savepoint():
            for version in self:
                role = version.role_id
                if role.state != 'enabled':
                    raise UserError(_('停用角色不能发布版本。'))
                version._prepare_default_role_draft()
                if (
                    role.source_kind == PRODUCT_DEFAULT_SOURCE
                    and version.capability_line_ids
                ):
                    raise ValidationError(_('默认角色请直接选择业务权限。'))
                snapshot = version._resolve_authority()
                super(BusinessRoleVersion, version.sudo()).write({
                    'state': 'published', 'authority_snapshot': snapshot,
                    'published_at': fields.Datetime.now(), 'published_by': self.env.uid,
                    'published_role_name': role.name,
                    'published_capabilities_text': _published_capability_summary(snapshot),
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
    _description = '企业角色产品办理能力'
    _rec_name = 'capability_key'

    version_id = fields.Many2one('sc.business.role.version', required=True, ondelete='cascade', string='授权依据')
    company_id = fields.Many2one(related='version_id.company_id', store=True, readonly=True)
    capability_key = fields.Selection(
        _handling_capability_choices,
        required=True,
        string='产品办理能力',
    )
    business_surface = fields.Char(
        '业务办理面',
        compute='_compute_business_surface',
    )
    capability_description = fields.Text(
        '办理说明',
        compute='_compute_business_surface',
    )
    industry_capabilities = fields.Text(
        '包含行业能力',
        compute='_compute_business_surface',
    )
    _sql_constraints = [('version_capability_unique', 'unique(version_id,capability_key)', '同一业务能力无需重复添加。')]

    @api.depends('capability_key')
    def _compute_business_surface(self):
        from ...services.handling_capability_catalog import (
            handling_capability_index,
        )

        index = handling_capability_index(self.env)
        for row in self:
            capability = index.get(row.capability_key) or {}
            row.business_surface = str(
                capability.get("owner_center") or ""
            ).strip()
            row.capability_description = str(
                capability.get("description") or ""
            ).strip()
            row.industry_capabilities = "、".join(
                capability.get("industry_capabilities") or []
            )

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'version_id', 'capability_key'})
        if any(set(vals) - {'version_id', 'capability_key'} for vals in vals_list):
            raise AccessError(_('只能维护角色版本及产品办理能力。'))
        from ...services.handling_capability_catalog import (
            selectable_handling_capability_keys,
        )

        allowed = selectable_handling_capability_keys(self.env)
        unknown = sorted({
            str(vals.get('capability_key') or '').strip()
            for vals in vals_list
        } - allowed)
        if unknown:
            raise AccessError(
                _('产品办理能力不存在或没有可授权行业能力：%s')
                % '、'.join(unknown)
            )
        return super().create(vals_list)

    def write(self, vals):
        extra = set(vals) - {'capability_key', 'version_id'}
        if extra:
            raise AccessError(_('产品办理能力行只能调整能力身份。'))
        if 'version_id' in vals:
            target_version_id = int(vals.get('version_id') or 0)
            if any(int(row.version_id.id or 0) != target_version_id for row in self):
                raise AccessError(_('产品办理能力行不能改绑到其他角色版本。'))
        self.version_id._check_edit()
        from ...services.handling_capability_catalog import (
            selectable_handling_capability_keys,
        )

        if vals.get('capability_key') not in selectable_handling_capability_keys(
            self.env
        ):
            raise AccessError(_('产品办理能力不存在或不可授权。'))
        return super().write(vals)

    def unlink(self):
        self.version_id._check_edit()
        return super().unlink()


class BusinessRoleCapabilityGroup(models.Model):
    _name = 'sc.business.role.capability.group'
    _description = '企业角色业务能力'
    _rec_name = 'group_xmlid'

    version_id = fields.Many2one('sc.business.role.version', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='version_id.company_id', store=True, readonly=True)
    group_xmlid = fields.Selection(
        _capability_group_choices,
        required=True,
        string='业务能力',
    )
    business_surface = fields.Char(
        '业务办理面',
        compute='_compute_business_capability_metadata',
    )
    capability_description = fields.Text(
        '办理说明',
        compute='_compute_business_capability_metadata',
    )
    _sql_constraints = [
        (
            'version_capability_group_unique',
            'unique(version_id,group_xmlid)',
            '同一能力组无需重复添加。',
        )
    ]

    @api.depends('group_xmlid')
    def _compute_business_capability_metadata(self):
        for line in self:
            group = (
                self.env.ref(line.group_xmlid, raise_if_not_found=False)
                if line.group_xmlid else self.env['res.groups']
            )
            line.business_surface = (
                group.sc_business_capability_surface if group else ''
            )
            line.capability_description = (
                group.sc_business_capability_description if group else ''
            )

    @api.model_create_multi
    def create(self, vals_list):
        _reject_context_defaults(self, {'version_id', 'group_xmlid'})
        if any(set(vals) - {'version_id', 'group_xmlid'} for vals in vals_list):
            raise AccessError(_('只能维护版本及能力组。'))
        allowed = capability_registry.selectable_capability_group_xmlids(self.env)
        invalid = sorted({
            str(vals.get('group_xmlid') or '')
            for vals in vals_list
            if vals.get('group_xmlid') not in allowed
        })
        if invalid:
            raise ValidationError(
                _('存在不可分配或已失效的业务能力：%s') % '、'.join(invalid)
            )
        versions = self.env['sc.business.role.version'].browse(
            [vals.get('version_id') for vals in vals_list]
        ).exists()
        versions._check_edit()
        return super().create(vals_list)

    def write(self, vals):
        self.version_id._check_edit()
        allowed = {'group_xmlid'}
        if 'version_id' in vals:
            target_version_id = vals['version_id']
            if (
                type(target_version_id) is not int
                or any(line.version_id.id != target_version_id for line in self)
            ):
                raise AccessError(_('业务能力不能转移到其他版本或公司。'))
            self.env['sc.business.role.version'].browse(
                target_version_id
            )._check_edit()
            allowed.add('version_id')
        if set(vals) - allowed:
            raise AccessError(_('能力组不能转移到其他版本或公司。'))
        if (
            'group_xmlid' in vals
            and vals['group_xmlid']
            not in capability_registry.selectable_capability_group_xmlids(self.env)
        ):
            raise ValidationError(_('存在不可分配或已失效的业务能力。'))
        return super().write(vals)

    def unlink(self):
        self.version_id._check_edit()
        return super().unlink()


class UserRoleAssignment(models.Model):
    _name = 'sc.user.role.assignment'
    _description = '用户企业角色分配'
    _rec_name = 'user_id'

    role_id = fields.Many2one('sc.business.role', string='企业角色', required=True, ondelete='restrict')
    version_id = fields.Many2one('sc.business.role.version', string='授权依据', required=True, ondelete='restrict')
    user_id = fields.Many2one('res.users', string='用户', required=True, ondelete='restrict')
    company_id = fields.Many2one(related='role_id.company_id', store=True, readonly=True, string='所属公司')
    role_configuration_state = fields.Char(
        string='当前状态',
        compute='_sc_has_pending_grant',
        readonly=True,
    )
    state = fields.Selection([('draft', '未生效'), ('active', '已生效'), ('revoked', '已撤销')], default='draft', readonly=True, required=True, copy=False)
    first_authorization_change_id = fields.Many2one(
        "sc.business.role.change",
        string="首次授权任务",
        readonly=True,
        copy=False,
        ondelete="restrict",
    )
    note = fields.Text('授权说明')
    _sql_constraints = [
        ('role_user_unique', 'unique(role_id,user_id)', '该用户已有此角色的分配记录。'),
        (
            'role_first_authorization_change_unique',
            'unique(first_authorization_change_id)',
            'A first-authorization change may own only one role assignment.',
        ),
    ]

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

    @api.model
    def _sc_resolve_business_roles(self, user, role_ids=None, codes=None):
        user.ensure_one()
        Role = self.env["sc.business.role"]
        company = user.company_id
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

    @api.model
    def _sc_submit_user_role_specs(self, users, specs_list):
        if len(users) != len(specs_list) or not any(specs_list):
            return
        users._sc_lock_group_authority()
        pending_by_role = {}
        for user, specs in zip(users, specs_list):
            if not specs:
                continue
            roles = self._sc_resolve_business_roles(
                user,
                role_ids=specs.get("role_ids"),
                codes=specs.get("codes"),
            )
            for role in roles:
                existing = self.sudo().search([
                    ("user_id", "=", user.id),
                    ("role_id", "=", role.id),
                ], limit=1)
                if existing.state == "active":
                    continue
                if existing:
                    grants = self.env["sc.business.role.change"].sudo().search([
                        ("assignment_ids", "in", [existing.id]),
                        ("operation", "=", "grant"),
                        ("state", "=", "preview"),
                        ("target_version_id", "=", role.current_version_id.id),
                    ])
                    if any(
                        change.queue_state == "queued"
                        or (
                            change.review_ids
                            and change.validation_status in (
                                "waiting", "pending", "validated",
                            )
                        )
                        for change in grants
                    ):
                        continue
                assignment = existing or self.create({
                    "role_id": role.id,
                    "user_id": user.id,
                })
                pending_by_role.setdefault(role, self.browse())
                pending_by_role[role] |= assignment

        submission_key = uuid4().hex if len(pending_by_role) > 1 else None
        for role, assignments in pending_by_role.items():
            ordered = assignments.sorted("id")
            for offset in range(0, len(ordered), AUTHORITY_BATCH_LIMIT):
                chunk = ordered[offset:offset + AUTHORITY_BATCH_LIMIT]
                chunk._route_authority_change("grant", submission_key=submission_key)
                for assignment in chunk:
                    assignment._sc_assert_business_role_grant_outcome()
        users.invalidate_recordset([
            "sc_business_role_ids",
            "sc_business_role_selection_ids",
            "sc_business_role_codes",
            "sc_business_role_authorization_state",
            "sc_business_role_authorization_summary",
        ])

    @api.depends("state", "user_id", "role_id")
    @api.depends_context("uid")
    def _sc_has_pending_grant(self):
        for assignment in self:
            row = None
            if assignment.user_id and assignment.company_id:
                user = assignment.user_id.with_company(assignment.company_id)
                row = next(
                    (
                        candidate
                        for candidate in user._sc_business_role_assignment_rows()
                        if candidate["assignment"].id == assignment.id
                    ),
                    None,
                )
            if row:
                assignment.role_configuration_state = row["state_label"]
            elif assignment.state == "active":
                assignment.role_configuration_state = _("已生效")
            elif assignment.state == "revoked":
                assignment.role_configuration_state = _("已撤销")
            elif assignment.user_id == self.env.user:
                assignment.role_configuration_state = _(
                    "未提交，需其他授权管理员办理"
                )
            else:
                assignment.role_configuration_state = _("未提交")

    def _sc_assert_business_role_grant_outcome(self):
        """Require a real active or pending result for one role assignment."""
        self.ensure_one()
        self.invalidate_recordset()
        if self.state == "active":
            return
        change = self.env["sc.business.role.change"].sudo().search([
            ("role_id", "=", self.role_id.id),
            ("operation", "=", "grant"),
            ("assignment_ids", "in", [self.id]),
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
        if not self.env.su and any(vals.get('user_id') == self.env.uid for vals in vals_list):
            raise AccessError(
                _('不能通过普通企业角色分配向本人新增业务授权；请由其他授权管理员办理。')
            )
        roles = self.env['sc.business.role'].browse(list(dict.fromkeys(v.get('role_id') for v in vals_list))).exists()
        roles._check_management()
        roles.filtered(
            lambda role: (
                role.source_kind == PRODUCT_DEFAULT_SOURCE
                and not role.assignment_ids
            )
        )._reconcile_product_default_authority_for_assignment()
        roles.invalidate_recordset(['current_version_id'])
        prepared = []
        for vals in vals_list:
            if set(vals) - {'role_id', 'version_id', 'user_id', 'note'}:
                raise AccessError(_('导入只能指定角色、版本、用户和说明；生效必须通过授权操作。'))
            role = roles.filtered(lambda r: r.id == vals.get('role_id'))
            role.ensure_one()
            version = self.env['sc.business.role.version'].browse(vals.get('version_id') or role.current_version_id.id).exists()
            if not version or version.role_id != role or version.state != 'published':
                raise ValidationError(_('请选择本角色的已发布版本。'))
            version._sc_enterprise_assignment_groups()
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
        supplement = self.env['sc.business.role.change'].sudo().search_count([
            ('authority_source', '=', AUTHORITY_SOURCE_VERIFIED_SUPPLEMENT),
            ('assignment_ids', 'in', self.ids),
        ])
        if supplement or any(a.state != 'draft' or a.first_authorization_change_id for a in self):
            raise UserError(_('授权历史必须保留审计记录。'))
        return super().unlink()

    def _source(self, version=None):
        self.ensure_one()
        version = self.version_id if version is None else version
        return 'business_role_assignment:%s:version:%s' % (self.id, version.id)

    def _check_target(self, version=None):
        self.ensure_one()
        version = self.version_id if version is None else version
        self.user_id._sc_check_runtime_user_management_targets()
        if self.role_id.state != 'enabled':
            raise UserError(_('停用角色不能授权。'))
        if version.role_id != self.role_id or version.state != 'published':
            raise UserError(_('角色授权版本无效或尚未发布。'))
        version._sc_enterprise_assignment_groups()
        if self.company_id.id not in self.user_id._sc_authorized_company_ids():
            raise AccessError(_('用户没有该公司的平台许可及原生成员授权。'))

    def action_prepare_adjustment(self):
        return self._prepare_change_batches('migrate')

    def _role_change_action(self, batches, *, single):
        action = self.env['ir.actions.act_window']._for_xml_id(
            'smart_construction_core.action_business_role_change'
        )
        form_view = self.env.ref(
            'smart_construction_core.view_business_role_change_form'
        )
        tree_view = self.env.ref(
            'smart_construction_core.view_business_role_change_tree'
        )
        action.update({
            'res_model': batches._name,
            'res_id': batches.id if single else False,
            'domain': [('id', 'in', batches.ids)],
            'view_mode': 'form' if single else 'tree,form',
            'views': (
                [(form_view.id, 'form')]
                if single
                else [(tree_view.id, 'tree'), (form_view.id, 'form')]
            ),
            'target': 'current',
        })
        return action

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
        batches = ordered._create_change_batches(operation)
        return self._role_change_action(batches, single=len(batches) == 1)

    def _create_change_batches(self, operation):
        ordered = self.sorted('id')
        return self.env['sc.business.role.change'].create([
            {'name': _('%s：用户授权调整（第 %s 批）') % (self.role_id.name, offset // AUTHORITY_BATCH_LIMIT + 1),
             'role_id': self.role_id.id, 'operation': operation,
             'assignment_ids': [(6, 0, ordered[offset:offset + AUTHORITY_BATCH_LIMIT].ids)]}
            for offset in range(0, len(ordered), AUTHORITY_BATCH_LIMIT)
        ])

    def _submitted_grant_changes(self, *, excluding=None):
        domain = [
            ("operation", "=", "grant"), ("assignment_ids", "in", self.ids),
            ("state", "=", "preview"),
        ]
        if excluding:
            domain.append(("id", "!=", excluding.id))
        return self.env["sc.business.role.change"].sudo().search(domain).filtered(
            lambda change: change.queue_state == "queued"
            or (change.review_ids and change.validation_status in ("waiting", "pending", "validated"))
        )

    def _route_authority_change(self, operation, *, submission_key=None):
        self._check_management()
        if len(self.role_id) != 1:
            raise UserError(_('请选择同一角色下需要调整的用户。'))
        if (
            operation == 'grant'
            and not self.env.su
            and self.env.user in self.user_id
        ):
            raise AccessError(
                _('不能通过普通企业角色分配向本人新增业务授权；请由其他授权管理员办理。')
            )
        pending = self.filtered(lambda a: a.state != 'active' if operation == 'grant' else a.state == 'active')
        if not pending:
            return True
        if operation == 'grant' and pending.role_id.code == SUPPLEMENT_ROLE_CODE:
            submitted = pending._submitted_grant_changes()
            if submitted:
                if len(submitted) == 1 and set(submitted.assignment_ids.ids) == set(pending.ids):
                    existing = submitted.with_env(self.env)
                    existing.check_access_rights('read')
                    existing.check_access_rule('read')
                    return self._role_change_action(existing, single=True)
                raise UserError(_("部分人员已提交授权，请查看原办理批次。"))
        if len(pending) > AUTHORITY_BATCH_LIMIT:
            return pending._prepare_change_batches(operation)
        domain = [
            ('role_id', '=', self.role_id.id), ('operation', '=', operation),
            ('state', '=', 'preview'), ('preview_by', '=', self.env.uid),
        ]
        if operation == 'grant':
            domain.append(('target_version_id', '=', self.role_id.current_version_id.id))
        existing = self.env['sc.business.role.change'].search(domain).filtered(
            lambda batch: batch.validation_status != 'rejected' and set(batch.assignment_ids.ids) == set(pending.ids)
        )[:1]
        if existing:
            return self._role_change_action(existing, single=True)
        batch = self.env['sc.business.role.change'].create({
            'name': _('%s：用户授权办理') % self.role_id.name,
            'role_id': self.role_id.id, 'operation': operation,
            'assignment_ids': [(6, 0, pending.ids)],
        })
        if submission_key:
            batch._bind_grant_submission(submission_key)
        batch.action_preview()
        batch.action_execute()
        return self._role_change_action(batch, single=True)

    def action_activate(self):
        return self._route_authority_change('grant')

    def action_revoke(self):
        return self._route_authority_change('revoke')

    def _apply_activation(self, *, managed_grant=None, batch=None):
        if len(self) > AUTHORITY_BATCH_LIMIT:
            raise UserError(_("每次最多处理 %s 人，请分批办理。") % AUTHORITY_BATCH_LIMIT)
        if managed_grant:
            managed_grant._assert_managed_grant(assignment=self)
        else:
            self._check_management()
        self.user_id._sc_lock_group_authority()
        with self.env.cr.savepoint():
            for assignment in self:
                if assignment.state == 'active':
                    continue
                version = (
                    managed_grant.target_version_id
                    if managed_grant
                    else assignment.role_id.current_version_id
                )
                tenant_owner = managed_grant and managed_grant.authority_source == AUTHORITY_SOURCE_VERIFIED_TENANT_OWNER
                if tenant_owner:
                    managed_grant._assert_tenant_owner(assignment=assignment)
                else:
                    assignment._check_target(version)
                source = assignment._source(version)
                assignment.user_id._sc_replace_group_authority_source(source, version._grant_roots())
                if tenant_owner:
                    assignment.user_id._sc_update_tenant_owner_company_source(
                        source, managed_grant.tenant_owner_declaration["tenant_key"],
                    )
                assignment.user_id._sc_explicit_group_roots()
                super(UserRoleAssignment, assignment).write({'version_id': version.id, 'state': 'active'})
                details = {
                    'batch_id': batch.id, 'authority_source': batch.authority_source,
                } if batch else None
                if tenant_owner:
                    details["company_memberships_after"] = sorted(assignment.user_id.sudo().company_ids.ids)
                assignment.role_id._event('activate', version, assignment, details)
        self.env.registry.clear_cache()
        return True

    def _apply_revocation(self, *, tenant_owner_change=None):
        if len(self) > AUTHORITY_BATCH_LIMIT:
            raise UserError(_("每次最多处理 %s 人，请分批办理。") % AUTHORITY_BATCH_LIMIT)
        if tenant_owner_change:
            tenant_owner_change._assert_tenant_owner(assignment=self)
        else:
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
                source = assignment._source()
                user._sc_replace_group_authority_source(source, [])
                if tenant_owner_change:
                    user._sc_update_tenant_owner_company_source(
                        source, tenant_owner_change.tenant_owner_declaration["tenant_key"], remove=True,
                    )
                user._sc_explicit_group_roots()
                super(UserRoleAssignment, assignment).write({'state': 'revoked'})
                details = {
                    'batch_id': tenant_owner_change.id, 'authority_source': tenant_owner_change.authority_source,
                } if tenant_owner_change else None
                if tenant_owner_change:
                    details["company_memberships_after"] = sorted(user.sudo().company_ids.ids)
                assignment.role_id._event('revoke', assignment.version_id, assignment, details)
        self.env.registry.clear_cache()
        return True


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
            # Assignment creation reconciles any unassigned product default
            # before selecting its current published version.
            pending |= Assignment.create([
                {
                    'role_id': self.role_id.id,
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
