# -*- coding: utf-8 -*-
from collections import defaultdict
import logging

import uuid

from odoo import models, fields, api
from odoo.tools.float_utils import float_compare

from ..support.state_guard import raise_guard
from ..support.state_machine import ScStateMachine
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)

PROJECT_OPERATION_READ_GROUP = (
    "smart_construction_core.group_sc_cap_project_operation_read"
)
PROJECT_FUNDING_READ_GROUP = (
    "smart_construction_core.group_sc_cap_project_funding_read"
)
PROJECT_COST_PROFIT_READ_GROUP = (
    "smart_construction_core.group_sc_cap_project_cost_profit_read"
)


# =========================
# 工程结构 / 清单
# =========================
class ProjectProjectStage(models.Model):
    _inherit = "project.project.stage"
    _description = "项目阶段"
    _order = "sequence, id"

    
    is_default = fields.Boolean("默认阶段", default=False)
    description = fields.Text("说明")
    mail_template_id = fields.Many2one(
        "mail.template",
        string="阶段通知模板",
        help="当项目进入该阶段时可用于通知的邮件模板。"
    )

# =========================
# 项目扩展
# =========================
class ProjectProject(models.Model):
    _inherit = 'project.project'
    _sc_native_button_actions = (
        ("action_view_tasks", "navigation", "write", "odoo"),
        ("project_update_all_action", "navigation", "write", "odoo"),
        ("action_open_wbs", "navigation", "write"),
        ("action_open_boq_import", "navigation", "write"),
        ("action_open_cost_ledger", "navigation", "write"),
        ("action_open_progress_entries", "navigation", "write"),
        ("action_open_boq_versions", "navigation", "write"),
        ("action_open_wbs_planning", "navigation", "write"),
    )
    _description = '项目'
    _FORMAL_SETTLEMENT_PENDING_STATES = ('draft', 'submit', 'approve')
    _FORMAL_SETTLEMENT_ACCOUNTED_STATES = ('approve', 'done')
    # Empty means discover all stored project.project Many2one blockers at runtime.
    _PROJECT_UNLINK_BLOCK_MODELS = ()

    _STAGE_XMLID_BY_KEY = {
        "planning": "smart_construction_core.project_stage_planning",
        "running": "smart_construction_core.project_stage_running",
        "paused": "smart_construction_core.project_stage_paused",
        "closing": "smart_construction_core.project_stage_closing",
        "done": "smart_construction_core.project_stage_closed",
        "warranty": "smart_construction_core.project_stage_warranty",
        "archived": "smart_construction_core.project_stage_archived",
    }
    _STAGE_XMLID_BY_LIFECYCLE = {
        "draft": "smart_construction_core.project_stage_planning",
        "in_progress": "smart_construction_core.project_stage_running",
        "paused": "smart_construction_core.project_stage_paused",
        "done": "smart_construction_core.project_stage_closed",
        "closing": "smart_construction_core.project_stage_closing",
        "warranty": "smart_construction_core.project_stage_warranty",
        "closed": "smart_construction_core.project_stage_archived",
    }

    def _setup_complete(self):
        super()._setup_complete()
        labels = {
            "sequence": "序号",
            "name": "项目名称",
            "message_needaction": "待处理消息",
            "active": "有效",
            "company_id": "公司",
            "date": "截止日期",
            "last_update_color": "状态颜色",
            "last_update_status": "项目更新状态",
            "open_task_count": "任务",
            "tag_ids": "标签",
            "user_id": "项目负责人",
        }
        for field_name, label in labels.items():
            if field_name in self._fields:
                self._fields[field_name].string = label

    def _exec_structure_action(self):
        ctx = dict(self.env.context or {})
        project_id = self.id if self else False
        project_id = project_id or ctx.get("default_project_id") or ctx.get("project_id") or ctx.get("active_id")
        if not project_id:
            next_action = {
                "type": "ir.actions.act_window",
                "name": "项目列表",
                "res_model": "project.project",
                "view_mode": "kanban,tree,form",
                "views": [(False, "kanban"), (False, "tree"), (False, "form")],
                "target": "current",
                "context": ctx,
            }
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": "执行结构",
                    "message": "请先选择项目，将跳转到项目列表。",
                    "type": "warning",
                    "sticky": False,
                    "next": next_action,
                },
            }

        ctx.setdefault("default_project_id", project_id)
        ctx.setdefault("search_default_project_id", project_id)
        ctx["sc_exec_view"] = "wbs"
        ctx["hierarchy_scope"] = {
            "field": "project_id",
            "context_field": "default_project_id",
        }
        ctx["hierarchy_levels"] = [
            {
                "field": "project_id",
                "label_field": "name",
            },
            {
                "field": "parent_id",
                "code_field": "code",
                "label_field": "name",
                "parent_field": "project_id",
                "self_parent_field": "parent_id",
                "domain_operator": "child_of",
                "order": "project_id, parent_path, sequence, id",
            },
        ]
        view = self.env.ref("smart_construction_core.view_exec_structure_wbs_tree")
        search_view = self.env.ref("smart_construction_core.view_project_wbs_search")
        return {
            "type": "ir.actions.act_window",
            "name": "执行结构",
            "res_model": "construction.work.breakdown",
            "view_mode": "tree,form",
            "views": [(view.id, "tree"), (False, "form")],
            "search_view_id": search_view.id,
            "domain": [("project_id", "=", project_id)],
            "context": ctx,
            "target": "current",
        }

    # ---------- 默认阶段 ----------
    @api.model
    def _has_column(self, table, column):
        """Return True if a column exists in current DB schema."""
        self.env.cr.execute(
            """
            SELECT 1
              FROM pg_attribute a
              JOIN pg_class c ON c.oid = a.attrelid
              JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = current_schema()
               AND c.relname = %s
               AND a.attname = %s
               AND a.attnum > 0
               AND NOT a.attisdropped
             LIMIT 1
        """, (table, column))
        return bool(self.env.cr.fetchone())

    @api.model
    def _stage_has_default_column(self):
        return self._has_column("project_project_stage", "is_default")

    @api.model
    def _default_stage_id(self):
        # 关键 guard：fresh DB 装模块时，列可能还没创建
        if not self._stage_has_default_column():
            return False
        stage = self.env['project.project.stage'].search(
            [('is_default', '=', True)], limit=1
        )
        return stage.id or False

    @api.model
    def _get_stage_for_lifecycle(self, lifecycle_state):
        xmlid = self._STAGE_XMLID_BY_LIFECYCLE.get(lifecycle_state)
        if not xmlid:
            return False
        return self.env.ref(xmlid, raise_if_not_found=False)

    @api.model
    def _get_stage_by_key(self, key):
        xmlid = self._STAGE_XMLID_BY_KEY.get(key)
        if not xmlid:
            return False
        return self.env.ref(xmlid, raise_if_not_found=False)

    @api.model
    def _stage_key_rank(self, key):
        order = [
            'planning',
            'running',
            'closing',
            'done',
            'warranty',
            'archived',
        ]
        if key == 'paused':
            return -1
        return order.index(key) if key in order else -1

    def _sc_has_execution_signal(self):
        self.ensure_one()
        if (self.boq_line_count or 0) >= 1:
            return True
        Task = self.env['project.task'].sudo()
        if Task.search_count([('project_id', '=', self.id)]) >= 1:
            return True
        MaterialPlan = self.env['project.material.plan'].sudo()
        return MaterialPlan.search_count([('project_id', '=', self.id)]) >= 1

    def _sc_has_settlement_signal(self):
        self.ensure_one()
        Settlement = self.env['sc.settlement.order'].sudo()
        if Settlement.search_count([('project_id', '=', self.id)]) >= 1:
            return True
        Payment = self.env['payment.request'].sudo()
        if Payment.search_count([('project_id', '=', self.id)]) >= 1:
            return True
        Ledger = self.env['payment.ledger'].sudo()
        return Ledger.search_count([('project_id', '=', self.id)]) >= 1

    def _sc_is_settlement_complete(self):
        self.ensure_one()
        Payment = self.env['payment.request'].sudo()
        pending_settlement = self._formal_settlement_count(
            states=self._FORMAL_SETTLEMENT_PENDING_STATES
        )
        if pending_settlement:
            return False
        pending_payment = Payment.search_count(
            [('project_id', '=', self.id), ('state', 'in', ['submit', 'approve', 'approved'])]
        )
        return pending_payment == 0

    def _formal_settlement_count(self, states=None):
        self.ensure_one()
        return self.env['sc.settlement.order'].sudo().search_count(
            [
                ('project_id', '=', self.id),
                ('state', 'in', list(states or self._FORMAL_SETTLEMENT_PENDING_STATES)),
            ]
        )

    def _sc_compute_stage_key(self):
        self.ensure_one()
        reason = ''
        if self.lifecycle_state == 'paused':
            key = 'paused'
            reason = 'lifecycle paused'
        elif self.lifecycle_state == 'closed':
            key = 'archived'
            reason = 'lifecycle closed'
        elif self.lifecycle_state == 'warranty':
            key = 'warranty'
            reason = 'lifecycle warranty'
        elif self.lifecycle_state == 'done':
            key = 'done'
            reason = 'lifecycle done'
        elif self.lifecycle_state == 'closing':
            key = 'closing'
            reason = 'lifecycle closing'
        elif self._sc_has_settlement_signal():
            if self._sc_is_settlement_complete():
                key = 'done'
                reason = 'settlement signals complete'
            else:
                key = 'closing'
                reason = 'settlement signals present'
        elif self._sc_has_execution_signal():
            key = 'running'
            reason = 'execution signals present'
        else:
            key = 'planning'
            reason = 'no execution/settlement signals'

        _logger.debug(
            'sc_stage_key project=%s lifecycle=%s key=%s reason=%s',
            self.display_name,
            self.lifecycle_state,
            key,
            reason,
        )
        return key

    def _sync_stage_from_signals(self):
        for project in self:
            key = project._sc_compute_stage_key()
            stage = project._get_stage_by_key(key)
            if not stage:
                continue
            current_key = project._get_stage_key_from_stage(project.stage_id)
            if current_key == 'paused':
                _logger.debug('sc_stage_sync skip paused project=%s', project.display_name)
                continue
            # Auto-sync is monotonic: stage only moves forward to derived stage.
            if current_key and self._stage_key_rank(key) <= self._stage_key_rank(current_key):
                _logger.debug(
                    'sc_stage_sync skip non-advance project=%s current=%s target=%s',
                    project.display_name,
                    current_key,
                    key,
                )
                continue
            if project.stage_id != stage:
                project.with_context(sc_stage_sync=True).stage_id = stage.id

    def _sync_stage_from_lifecycle(self, lifecycle_state=None):
        for project in self:
            state = lifecycle_state or project.lifecycle_state
            stage = project._get_stage_for_lifecycle(state)
            if stage and project.stage_id != stage:
                project.stage_id = stage.id

    def _get_stage_key_from_stage(self, stage):
        if not stage:
            return False
        imd = self.env['ir.model.data'].sudo().search(
            [
                ('model', '=', 'project.project.stage'),
                ('res_id', '=', stage.id),
                ('module', '=', 'smart_construction_core'),
            ],
            limit=1,
        )
        if not imd:
            return False
        for key, xmlid in self._STAGE_XMLID_BY_KEY.items():
            if xmlid.split('.')[-1] == imd.name:
                return key
        return False

    def action_sc_stage_sync(self):
        self._sync_stage_from_signals()
        return True

    # ---------- 基础属性 ----------
    project_code = fields.Char(
        '项目编号',
        copy=False,
        tracking=True,
        readonly=True,
    )
    code = fields.Char(
        '项目编号(别名)',
        related='project_code',
        store=True,
        readonly=True,
        copy=False,
    )
    project_type_id = fields.Many2one(
        'sc.dictionary', string='项目类型',
        domain=[('type', '=', 'project_type')]
    )
    project_category_id = fields.Many2one(
        'sc.dictionary', string='项目类别',
        domain=[('type', '=', 'project_category')]
    )
    operation_strategy = fields.Selection(
        [
            ("direct", "公司直营"),
            ("joint", "联营项目"),
        ],
        string="经营方式",
        default="direct",
        required=True,
        tracking=True,
        index=True,
        help="公司隔离之后的项目级全局经营策略维度，用于直营/联营业务事实切换、筛选和统计。",
    )

    _PROJECT_CATEGORY_CODE_BY_OPERATION_STRATEGY = {
        "direct": "PROJECT_CATEGORY_DIRECT",
        "joint": "PROJECT_CATEGORY_JOINT",
    }

    def _project_category_for_operation_strategy(self, operation_strategy):
        code = self._PROJECT_CATEGORY_CODE_BY_OPERATION_STRATEGY.get(str(operation_strategy or "").strip())
        if not code:
            return self.env["sc.dictionary"].browse()
        return self.env["sc.dictionary"].search(
            [("type", "=", "project_category"), ("code", "=", code), ("active", "=", True)],
            limit=1,
        )

    @api.onchange("operation_strategy")
    def _onchange_operation_strategy_project_category(self):
        for project in self:
            category = project._project_category_for_operation_strategy(project.operation_strategy)
            if category:
                project.project_category_id = category
    stage_id = fields.Many2one(
        'project.project.stage',
        string='阶段',
        default=_default_stage_id,
        required=True,
        tracking=True,
    )
    owner_id = fields.Many2one('res.partner', string='业主单位')
    owner_contact = fields.Char('业主联系人')
    user_id = fields.Many2one('res.users', string='项目负责人')
    manager_id = fields.Many2one('res.users', string='项目经理')
    cost_manager_id = fields.Many2one('res.users', string='成本负责人')
    doc_manager_id = fields.Many2one('res.users', string='资料负责人')
    location = fields.Char('项目地点')
    contract_no = fields.Char('主合同编号')
    initiation_date = fields.Date('单据日期', default=fields.Date.context_today, tracking=True)
    sc_project_showcase = fields.Boolean(
        '项目样板池',
        default=False,
        help='用于标记可作为项目入口优先候选的正式样板项目。',
    )
    sc_project_showcase_ready = fields.Boolean(
        '项目样板可展示',
        default=False,
        help='用于项目入口候选硬筛选，仅展示数据补齐完成的样板项目。',
    )
    sc_demo_showcase = fields.Boolean(
        '项目样板池标记',
        related='sc_project_showcase',
        readonly=False,
        store=False,
        help='项目入口优先候选标记。',
    )
    sc_demo_showcase_ready = fields.Boolean(
        '项目样板展示状态',
        related='sc_project_showcase_ready',
        readonly=False,
        store=False,
        help='项目入口候选展示状态。',
    )

    start_date = fields.Date('计划开工日期')
    end_date = fields.Date('计划竣工日期')

    funding_enabled = fields.Boolean(
        '资金承载开关',
        default=False,
        help='用于控制项目是否具备资金承载资格的最小语义。',
    )
    funding_reservation_revision = fields.Integer(
        string="资金占用并发版本",
        default=0,
        readonly=True,
        copy=False,
        help="付款申请资金占用串行化的内部版本；不承载业务金额。",
    )

    lifecycle_state = fields.Selection(
        ScStateMachine.selection(ScStateMachine.PROJECT),
        string='项目状态',
        default='draft',
        tracking=True,
        help='驱动项目级联动控制：暂停/关闭禁止新增进度、成本等业务数据；结算中限制部分操作。'
    )
    lifecycle_advisory = fields.Char(
        string="完善提示",
        compute="_compute_lifecycle_advisory",
        help="仅提示建议完善的项目资料，不作为生命周期硬阻断条件。",
        sc_ui_usage="interaction",
    )
    sc_execution_state = fields.Selection(
        [
            ("ready", "执行就绪"),
            ("in_progress", "执行中"),
            ("blocked", "执行阻塞"),
            ("done", "执行完成"),
        ],
        string="执行推进状态",
        default="ready",
        tracking=True,
        index=True,
        help="项目执行场景的轻量状态机字段，由 project.execution.advance 统一推进。",
    )
    sc_draft_autosaved_at = fields.Datetime(
        '草稿自动保存时间',
        readonly=True,
    )
    sc_draft_autosave_uid = fields.Many2one(
        'res.users',
        string='草稿自动保存人',
        readonly=True,
    )

    def is_funding_ready(self):
        self.ensure_one()
        return bool(self.funding_enabled and self.code)

    def is_boq_frozen(self):
        """BOQ is frozen once settlement/payment reaches key milestones.

        This is a policy predicate, not a finance-data read surface.  Cost
        users must be able to evaluate it without being granted settlement or
        payment ACLs, so only the scoped existence checks are elevated.
        """
        self.ensure_one()
        Settlement = self.env["sc.settlement.order"].sudo()
        Payment = self.env["payment.request"].sudo()
        settle = Settlement.search(
            [
                ("project_id", "=", self.id),
                ("state", "in", list(self._FORMAL_SETTLEMENT_ACCOUNTED_STATES)),
            ],
            limit=1,
        )
        if settle:
            return True
        pay = Payment.search(
            [("project_id", "=", self.id), ("state", "in", ["approve", "approved", "done"])],
            limit=1,
        )
        return bool(pay)
    phase_key = fields.Selection(
        [
            ('initiation', '立项阶段'),
            ('execution', '执行阶段'),
            ('settlement', '结算阶段'),
            ('finance', '资金阶段'),
            ('archive', '资料归档'),
        ],
        string='项目阶段',
        tracking=True,
        help='用于对齐 WBS / 财务节点的阶段标识，可结合审批流与报表过滤使用。'
    )

    responsibility_ids = fields.One2many(
        'project.responsibility', 'project_id',
        string='责任矩阵'
    )
    payment_request_ids = fields.One2many(
        'payment.request',
        'project_id',
        string='付款申请',
    )
    funding_baseline_ids = fields.One2many(
        'project.funding.baseline',
        'project_id',
        string='资金基准',
    )

    # ---------- 成本与进度总控 ----------
    company_currency_id = fields.Many2one(
        'res.currency', string='公司本位币',
        related='company_id.currency_id',
        store=True, readonly=True
    )

    analytic_account_balance = fields.Monetary(
        related='analytic_account_id.balance',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute_sudo=True,
    )
    budget_total = fields.Monetary(
        '目标成本(预算)', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        help='项目立项时确定的目标成本总额。'
    )
    cost_committed = fields.Monetary(
        '已承诺成本', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        help='已通过合同/订单等形式锁定的成本。'
    )
    cost_actual = fields.Monetary(
        '已发生成本', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        help='已实际记账的成本。'
    )
    cost_variance = fields.Monetary(
        '成本差异', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_costs', store=True
    )
    settlement_ids = fields.One2many(
        'project.settlement',
        'project_id',
        string='历史结算单',
        readonly=True,
    )
    formal_settlement_ids = fields.One2many(
        'sc.settlement.order',
        'project_id',
        string='正式结算单',
        readonly=True,
    )
    pay_contract_total = fields.Monetary(
        '已付款合同额', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_pay_overview', store=True,
    )
    pay_settlement_total = fields.Monetary(
        '已结算金额', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_pay_overview', store=True,
    )
    pay_paid_total = fields.Monetary(
        '已付款金额', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_pay_overview', store=True,
    )
    pay_unpaid_total = fields.Monetary(
        '未付款金额', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_pay_overview', store=True,
    )
    funding_cap_amount = fields.Monetary(
        '资金上限', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_funding_cap_amount', store=False,
    )
    funding_reserved_amount = fields.Monetary(
        '资金已占用', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_funding_remaining_amount', store=False,
    )
    funding_remaining_amount = fields.Monetary(
        '资金可用余额', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_funding_remaining_amount', store=False,
    )

    plan_percent = fields.Float(
        '计划完成率(%)',
        help='结合工期或产值计划给出的阶段性目标完成率。'
    )
    actual_percent = fields.Float(
        '实际完成率(%)',
        help='结合工程量计量或节点验收计算出的真实进度。'
    )

    # ---------- 项目维度：预算/成本/进度/WBS/BOQ ----------
    budget_ids = fields.One2many(
        'project.budget', 'project_id',
        string='预算版本'
    )
    cost_ledger_ids = fields.One2many(
        'project.cost.ledger', 'project_id',
        string='成本台账'
    )
    tender_bid_ids = fields.One2many(
        'tender.bid', 'project_id',
        string='投标记录'
    )
    progress_entry_ids = fields.One2many(
        'project.progress.entry', 'project_id',
        string='进度计量'
    )
    work_ids = fields.One2many(
        'construction.work.breakdown', 'project_id',
        string='施工结构'
    )
    boq_line_ids = fields.One2many(
        'project.boq.line', 'project_id',
        string='工程量清单'
    )
    wbs_count = fields.Integer(
        '工程结构数', compute='_compute_wbs_count'
    )
    wbs_node_count = fields.Integer(
        '工程结构节点数', compute='_compute_wbs_count'
    )
    wbs_ready = fields.Boolean(
        '工程结构已就绪', compute='_compute_wbs_count'
    )
    boq_amount_total = fields.Monetary(
        '清单总额', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_boq_stats', store=True
    )
    boq_amount_building = fields.Monetary(
        '建筑工程额', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_boq_stats', store=True
    )
    boq_amount_installation = fields.Monetary(
        '安装工程额', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_boq_stats', store=True
    )
    boq_line_count = fields.Integer(
        '清单行数', compute='_compute_boq_status', store=True, compute_sudo=True
    )
    boq_imported = fields.Boolean(
        '清单已导入', compute='_compute_boq_status', store=True, compute_sudo=True
    )

    # ---------- 概览页统计 ----------
    sc_overview_contract_count = fields.Integer(
        '概览合同数', compute='_compute_overview_counts', store=False
    )
    sc_overview_cost_count = fields.Integer(
        '概览成本数', compute='_compute_overview_counts', store=False
    )
    sc_overview_payment_count = fields.Integer(
        '概览付款数', compute='_compute_overview_counts', store=False
    )
    sc_overview_payment_pending_count = fields.Integer(
        '概览付款待审批数', compute='_compute_overview_counts', store=False
    )
    sc_overview_task_count = fields.Integer(
        '概览任务数', compute='_compute_overview_counts', store=False
    )
    sc_overview_task_in_progress_count = fields.Integer(
        '概览进行中任务数', compute='_compute_overview_counts', store=False
    )
    sc_stage_required_total = fields.Integer(
        '阶段要求总数', compute='_compute_stage_progress', store=False
    )
    sc_stage_required_done = fields.Integer(
        '阶段要求已完成数', compute='_compute_stage_progress', store=False
    )
    boq_status = fields.Selection(
        [
            ("empty", "未导入"),
            ("imported", "已导入"),
        ],
        string="清单状态",
        compute="_compute_boq_status",
        store=True,
        compute_sudo=True,
    )
    boq_version_latest = fields.Char(
        '清单版本(最近)', compute='_compute_boq_status', store=True, compute_sudo=True
    )
    boq_amount_leaf_total = fields.Monetary(
        '清单合价(叶子)', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_boq_status', store=True, compute_sudo=True
    )

    # ---------- 成本控制衍生指标 ----------
    budget_active_id = fields.Many2one(
        'project.budget', string='当前预算',
        compute='_compute_cost_control_stats', readonly=True
    )
    budget_active_ids = fields.Many2many(
        'project.budget', string='经营报表生效预算版本',
        groups='smart_construction_core.group_sc_cap_project_cost_profit_read',
        compute='_compute_cost_control_stats', readonly=True
    )
    budget_active_cost_target = fields.Monetary(
        '生效预算头目标成本（公司本位币）', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_cost_control_stats', readonly=True
    )
    budget_active_revenue_target = fields.Monetary(
        '生效预算头目标收入（公司本位币）', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_cost_control_stats', readonly=True
    )
    budget_count = fields.Integer(
        '预算版本数', compute='_compute_cost_control_stats'
    )
    cost_ledger_amount_actual = fields.Monetary(
        '台账实际成本', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_cost_control_stats', readonly=True
    )
    cost_ledger_entry_count = fields.Integer(
        '台账记录数', compute='_compute_cost_control_stats'
    )
    cost_budget_gap = fields.Monetary(
        '预算差异(台账)', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_cost_control_stats', readonly=True,
        help='当前预算成本与台账实际成本之间的差值。'
    )
    progress_entry_count = fields.Integer(
        '进度记录数', compute='_compute_cost_control_stats'
    )
    progress_rate_latest = fields.Float(
        '最新进度(%)', compute='_compute_cost_control_stats',
        help='取项目进度计量记录中最新/最大完成率。'
    )

    # ---------- 工程资料维度 ----------
    document_ids = fields.One2many(
        'sc.project.document', 'project_id',
        string='工程资料'
    )
    wbs_ids = fields.One2many(
        'construction.work.breakdown', 'project_id',
        string='WBS结构'
    )
    tender_count = fields.Integer(
        '投标数', compute='_compute_tender_stats'
    )
    document_count = fields.Integer(
        '资料数量', compute='_compute_document_stats'
    )
    document_required_count = fields.Integer(
        '必备资料数', compute='_compute_document_stats'
    )
    document_missing_count = fields.Integer(
        '缺失必备资料', compute='_compute_document_stats'
    )
    document_completion_rate = fields.Float(
        '资料完备率（统计）', compute='_compute_document_stats', readonly=True
    )

    # ---------- 合同 & 驾驶舱指标 ----------
    contract_amount = fields.Monetary(
        '合同总额', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_contract_stats', readonly=True
    )
    subcontract_amount = fields.Monetary(
        '分包合同金额', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_contract_stats', readonly=True
    )
    dashboard_revenue_actual = fields.Monetary(
        '实际收入', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_cost_actual = fields.Monetary(
        '实际成本', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_profit_actual = fields.Monetary(
        '项目毛利', currency_field='company_currency_id',
        groups=PROJECT_COST_PROFIT_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_invoice_amount = fields.Monetary(
        '已开票金额', currency_field='company_currency_id',
        groups=PROJECT_OPERATION_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_payment_in = fields.Monetary(
        '收款申请金额', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_payment_out = fields.Monetary(
        '付款申请金额', currency_field='company_currency_id',
        groups=PROJECT_FUNDING_READ_GROUP,
        compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_document_completion = fields.Float(
        '资料完备率(%)', compute='_compute_dashboard_overview', readonly=True
    )
    dashboard_progress_rate = fields.Float(
        '驾驶舱进度(%)', compute='_compute_dashboard_overview', readonly=True
    )

    _sql_constraints = [
        ('project_code_unique', 'unique(project_code)', '项目编号不能重复。'),
    ]

    # ---------- 小工具：统一打开项目相关 action ----------
    def _action_open_related(self, xml_id, domain=None, extra_context=None):
        """统一封装打开与当前项目相关的 Action."""
        self.ensure_one()
        action = self.env.ref(xml_id).read()[0]

        # domain：默认过滤当前项目
        base_domain = [('project_id', '=', self.id)]
        if domain:
            base_domain += domain
        action['domain'] = base_domain

        # context：统一注入默认/搜索项目
        ctx = dict(self._context or {})
        ctx.setdefault('default_project_id', self.id)
        ctx.setdefault('search_default_project_id', self.id)
        if extra_context:
            ctx.update(extra_context)
        action['context'] = ctx
        return action

    # ---------- 成本差异 ----------
    @api.depends('budget_total', 'cost_actual')
    def _compute_costs(self):
        for project in self:
            project.cost_variance = (project.budget_total or 0.0) - (project.cost_actual or 0.0)

    # ---------- 合同/结算/付款经营口径 ----------
    @api.depends(
        'contract_ids.state',
        'contract_ids.amount_final',
        'contract_ids.type',
        'formal_settlement_ids.amount_total',
        'formal_settlement_ids.state',
    )
    def _compute_pay_overview(self):
        contract_map = defaultdict(float)
        settlement_map = defaultdict(float)
        payment_map = defaultdict(float)

        can_contract = self._can_read_model('construction.contract')
        can_settlement = self._can_read_model('sc.settlement.order')
        can_payment = ('payment.request' in self.env) and self._can_read_model('payment.request')

        if self.ids and can_contract:
            contract_read = self.env['construction.contract'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('type', '=', 'in'),
                    ('state', '=', 'confirmed'),
                ],
                ['amount_final:sum'],
                ['project_id'],
            )
            for rec in contract_read:
                project_id = rec['project_id'][0]
                contract_map[project_id] += rec.get('amount_final_sum', rec.get('amount_final', 0.0)) or 0.0

        if self.ids and can_settlement:
            settlement_read = self.env['sc.settlement.order'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('settlement_type', '=', 'out'),
                    ('state', 'in', list(self._FORMAL_SETTLEMENT_ACCOUNTED_STATES)),
                ],
                ['amount_total:sum'],
                ['project_id'],
            )
            for rec in settlement_read:
                project_id = rec['project_id'][0]
                settlement_map[project_id] += rec.get('amount_total_sum', 0.0) or 0.0

        if self.ids and can_payment:
            payment_read = self.env['payment.request'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('type', '=', 'pay'),
                    ('state', 'in', ['approved', 'approve', 'done']),
                ],
                ['amount:sum'],
                ['project_id'],
            )
            for rec in payment_read:
                project_id = rec['project_id'][0]
                payment_map[project_id] += rec.get('amount_sum', rec.get('amount', 0.0)) or 0.0

        for project in self:
            contract_total = contract_map.get(project.id, 0.0) if can_contract else 0.0
            settlement_total = settlement_map.get(project.id, 0.0) if can_settlement else 0.0
            paid_total = payment_map.get(project.id, 0.0) if can_payment else 0.0
            project.pay_contract_total = contract_total
            project.pay_settlement_total = settlement_total
            project.pay_paid_total = paid_total
            project.pay_unpaid_total = (settlement_total or 0.0) - (paid_total or 0.0)

    @api.depends('funding_baseline_ids.state', 'funding_baseline_ids.total_amount')
    def _compute_funding_cap_amount(self):
        amount_map = {}
        if self.ids:
            data = self.env['project.funding.baseline'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('state', '=', 'active'),
                ],
                ['total_amount:sum'],
                ['project_id'],
            )
            for rec in data:
                project_id = rec['project_id'][0]
                amount_map[project_id] = rec.get('total_amount_sum', rec.get('total_amount', 0.0)) or 0.0
        for project in self:
            project.funding_cap_amount = amount_map.get(project.id, 0.0)

    @api.depends(
        'funding_baseline_ids.state',
        'funding_baseline_ids.total_amount',
        'payment_request_ids.state',
        'payment_request_ids.amount',
    )
    def _compute_funding_remaining_amount(self):
        reserved_map = {}
        if self.ids:
            data = self.env['payment.request'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('type', '=', 'pay'),
                    ('state', 'in', ['submit', 'approve', 'approved']),
                ],
                ['amount:sum'],
                ['project_id'],
            )
            for rec in data:
                project_id = rec['project_id'][0]
                reserved_map[project_id] = rec.get('amount_sum', rec.get('amount', 0.0)) or 0.0
        for project in self:
            reserved = reserved_map.get(project.id, 0.0)
            cap = project.funding_cap_amount or 0.0
            project.funding_reserved_amount = reserved
            project.funding_remaining_amount = cap - reserved
    # ---------- 创建/初始化 ----------
    @api.model_create_multi
    def create(self, vals_list):
        sequence = self.env['ir.sequence']
        default_stage = self._default_stage_id()
        creation_service = None
        try:
            from ...services.project_creation_service import ProjectCreationService

            creation_service = ProjectCreationService(self.env)
        except Exception:
            creation_service = None
        updated_vals = []
        for vals in vals_list:
            vals = dict(vals)
            if creation_service is not None:
                vals = creation_service.normalize_create_vals(vals)
            if not vals.get("project_category_id") and vals.get("operation_strategy"):
                category = self._project_category_for_operation_strategy(vals.get("operation_strategy"))
                if category:
                    vals["project_category_id"] = category.id
            if not vals.get('project_code'):
                code = sequence.next_by_code('project.project.code')
                if not code:
                    # 确保即使未配置序列也能生成唯一编号，避免“项目编号不能重复”报错
                    code = f"PJ-{fields.Datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
                vals['project_code'] = code
            if not vals.get('lifecycle_state'):
                vals['lifecycle_state'] = 'draft'
            stage = self._get_stage_for_lifecycle(vals.get("lifecycle_state"))
            if stage:
                vals["stage_id"] = stage.id
            elif not vals.get('stage_id') and default_stage:
                vals['stage_id'] = default_stage
            updated_vals.append(vals)
        projects = super().create(updated_vals)
        if creation_service is not None:
            try:
                creation_service.post_create_bootstrap(projects)
            except Exception:
                _logger.debug("Unable to run project post-create bootstrap.", exc_info=True)
        return projects

    def init(self):
        # 确保老项目也有默认阶段
        res = super().init()
        default_stage = self._default_stage_id()
        if default_stage:
            projects = self.env['project.project'].search([('stage_id', '=', False)])
            if projects:
                projects.write({'stage_id': default_stage})
        return res

    # ---------- 工程量清单统计 ----------
    @api.depends('boq_line_ids.amount_leaf', 'boq_line_ids.section_type', 'boq_line_ids.version_id.state')
    def _compute_boq_stats(self):
        amount_map = {}
        install_map = {}
        build_map = {}
        can_boq = self._can_read_model('project.boq.line')

        if self.ids and can_boq:
            BoqLine = self.env['project.boq.line']
            data = BoqLine.read_group(
                [('project_id', 'in', self.ids), ('version_id.state', '=', 'published')],
                ['amount_leaf:sum'],
                ['project_id', 'section_type']
            )
            for rec in data:
                project_id = rec['project_id'][0]
                amount = rec.get('amount_leaf_sum', rec.get('amount_leaf', 0.0)) or 0.0
                section = rec.get('section_type') or ''
                amount_map[project_id] = amount_map.get(project_id, 0.0) + amount
                if section == 'building':
                    build_map[project_id] = build_map.get(project_id, 0.0) + amount
                if section == 'installation':
                    install_map[project_id] = install_map.get(project_id, 0.0) + amount

        for project in self:
            project.boq_amount_total = amount_map.get(project.id, 0.0) if can_boq else 0.0
            project.boq_amount_building = build_map.get(project.id, 0.0) if can_boq else 0.0
            project.boq_amount_installation = install_map.get(project.id, 0.0) if can_boq else 0.0

    # ---------- BOQ 状态卡（只读表达） ----------
    @api.depends(
        'boq_line_ids.amount_leaf',
        'boq_line_ids.version_id.state',
        'boq_line_ids.version_id.code',
        'boq_line_ids.write_date',
    )
    def _compute_boq_status(self):
        projects = self
        for project in projects:
            project.boq_line_count = 0
            project.boq_imported = False
            project.boq_status = "empty"
            project.boq_version_latest = False
            project.boq_amount_leaf_total = 0.0
        if not projects:
            return

        project_ids = projects.ids
        BoqLine = self.env['project.boq.line'].sudo()
        data = BoqLine.read_group(
            [('project_id', 'in', project_ids), ('version_id.state', '=', 'published')],
            ['project_id', 'amount_leaf:sum'],
            ['project_id'],
        )
        count_map = {row['project_id'][0]: row['project_id_count'] for row in data}
        amount_map = {}
        for row in data:
            proj_id = row['project_id'][0]
            amount = row.get('amount_leaf_sum')
            if amount is None:
                amount = row.get('amount_leaf', 0.0)
            amount_map[proj_id] = amount

        version_map = {}
        for version in self.env['project.boq.version'].sudo().search(
            [('project_id', 'in', project_ids), ('state', '=', 'published')],
            order='published_at desc, id desc',
        ):
            version_map.setdefault(version.project_id.id, version.code)

        for project in projects:
            count = count_map.get(project.id, 0) or 0
            project.boq_line_count = count
            project.boq_imported = count > 0
            project.boq_status = "imported" if count > 0 else "empty"
            project.boq_version_latest = version_map.get(project.id) or False
            project.boq_amount_leaf_total = amount_map.get(project.id, 0.0) or 0.0

    # ---------- 工程资料统计 ----------
    @api.depends('document_ids.is_mandatory', 'document_ids.state')
    def _compute_document_stats(self):
        can_document = self._can_read_model('sc.project.document')
        for project in self:
            if not can_document:
                project.document_count = 0
                project.document_required_count = 0
                project.document_missing_count = 0
                project.document_completion_rate = 0.0
                continue
            docs = project.document_ids
            project.document_count = len(docs)

            required_docs = docs.filtered(lambda d: d.is_mandatory)
            project.document_required_count = len(required_docs)

            missing = len(required_docs.filtered(lambda d: d.state != 'done'))
            project.document_missing_count = missing

            if project.document_required_count:
                done = project.document_required_count - missing
                project.document_completion_rate = done / project.document_required_count * 100.0
            else:
                project.document_completion_rate = 100.0 if project.document_count else 0.0

    # ---------- 成本控制 & 进度衍生指标 ----------
    @api.depends(
        'budget_ids.is_active',
        'budget_ids.budget_kind',
        'budget_ids.target_type',
        'budget_ids.currency_id',
        'company_currency_id',
        'budget_ids.amount_cost_target',
        'budget_ids.amount_revenue_target',
        'cost_ledger_ids.amount',
        'cost_ledger_ids.recognition_state',
        'cost_ledger_ids.reporting_treatment',
        'progress_entry_ids.progress_rate'
    )
    def _compute_cost_control_stats(self):
        ledger_amount_map = {}
        ledger_count_map = {}
        progress_rate_map = {}
        progress_count_map = {}

        can_budget = self._can_read_model('project.budget')
        can_ledger = self._can_read_model('project.cost.ledger')
        can_progress = self._can_read_model('project.progress.entry')

        if self.ids and can_ledger:
            ledger_read = self.env['project.cost.ledger'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('recognition_state', '=', 'active'),
                    ('reporting_treatment', 'in', ['financial_actual', 'manual_actual']),
                ],
                ['amount:sum'],
                ['project_id']
            )
            for rec in ledger_read:
                project_id = rec['project_id'][0]
                ledger_amount_map[project_id] = rec.get('amount_sum', rec.get('amount', 0.0)) or 0.0
                ledger_count_map[project_id] = rec.get('__count', 0)

        if self.ids and can_progress:
            progress_read = self.env['project.progress.entry'].read_group(
                [('project_id', 'in', self.ids)],
                ['progress_rate:max'],
                ['project_id']
            )
            for rec in progress_read:
                project_id = rec['project_id'][0]
                progress_rate_map[project_id] = rec.get('progress_rate_max', rec.get('progress_rate', 0.0)) or 0.0
                progress_count_map[project_id] = rec.get('__count', 0)

        projects_with_history = self.with_context(active_test=False)
        reporting = projects_with_history.mapped('budget_ids')._reporting_versions() if can_budget else False
        for project in self:
            if can_budget:
                budgets = project.with_context(active_test=False).budget_ids
                active = budgets & reporting
                company_currency_budgets = active.filtered(
                    lambda budget: budget.currency_id == project.company_currency_id
                )
                project.budget_active_ids = active
                project.budget_active_id = active[:1]
                project.budget_active_cost_target = sum(company_currency_budgets.mapped('amount_cost_target'))
                project.budget_active_revenue_target = sum(company_currency_budgets.mapped('amount_revenue_target'))
                project.budget_count = len(budgets)
            else:
                project.budget_active_id = False
                project.budget_active_ids = False
                project.budget_active_cost_target = 0.0
                project.budget_active_revenue_target = 0.0
                project.budget_count = 0

            ledger_amount = ledger_amount_map.get(project.id, 0.0) if can_ledger else 0.0
            project.cost_ledger_amount_actual = ledger_amount
            project.cost_ledger_entry_count = ledger_count_map.get(project.id, 0) if can_ledger else 0
            project.cost_budget_gap = (project.budget_active_cost_target or 0.0) - ledger_amount

            project.progress_entry_count = progress_count_map.get(project.id, 0) if can_progress else 0
            project.progress_rate_latest = progress_rate_map.get(project.id, 0.0) if can_progress else 0.0

    # ---------- 驾驶舱汇总 ----------
    @api.depends(
        'cost_ledger_ids.amount',
        'document_ids.is_mandatory',
        'document_ids.state',
        'progress_rate_latest',
    )
    def _compute_dashboard_overview(self):
        has_account_access = self.env.user.has_group('account.group_account_readonly')
        can_payment = ('payment.request' in self.env) and self._can_read_model('payment.request')
        revenue_map = defaultdict(float)
        invoice_model = self.env['account.move.line']
        move_model = self.env['account.move']

        # 收入 & 开票金额（按项目汇总收入科目 / 发票金额）
        if self.ids and has_account_access:
            # --- 行级收入汇总 ---
            invoice_domain = [
                ('project_id', 'in', self.ids),
                ('move_id.state', '=', 'posted'),
                ('move_id.move_type', 'in', ['out_invoice', 'out_refund']),
                '|',
                ('account_id.internal_group', '=', 'income'),
                ('account_id.account_type', '=', 'income'),
            ]
            invoice_read = invoice_model.read_group(
                invoice_domain,
                ['balance:sum'],
                ['project_id']
            )
            revenue_line_map = {}
            for rec in invoice_read:
                project = rec.get('project_id')
                if not project:
                    continue
                project_id = project[0]
                balance_val = rec.get('balance_sum', rec.get('balance', 0.0)) or 0.0
                # 收入科目 balance 为负数，这里转正
                revenue_line_map[project_id] = revenue_line_map.get(project_id, 0.0) - balance_val

            # --- 发票级兜底（避免行级未带 project 或科目未归类收入） ---
            move_read = move_model.read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('state', '=', 'posted'),
                    ('move_type', 'in', ['out_invoice', 'out_refund']),
                ],
                ['amount_total_signed:sum'],
                ['project_id']
            )
            revenue_move_map = {}
            for rec in move_read:
                project_id = rec['project_id'][0]
                revenue_move_map[project_id] = rec.get('amount_total_signed_sum', rec.get('amount_total_signed', 0.0)) or 0.0

            # 组合：优先行级（更精准），若为 0 则使用发票级；两者均有值则行级+发票级（通常发票级仅在行级缺失时有值）
            for pid in self.ids:
                line_val = revenue_line_map.get(pid, 0.0)
                move_val = revenue_move_map.get(pid, 0.0)
                if line_val:
                    revenue_map[pid] += line_val
                if not line_val and move_val:
                    revenue_map[pid] += move_val

        # 收/付款申请金额
        payment_in_map = defaultdict(float)
        payment_out_map = defaultdict(float)
        can_read_payment_amount = (
            can_payment
            and (
                self.env.su
                or self.env.user.has_group(PROJECT_FUNDING_READ_GROUP)
            )
        )
        if self.ids and can_read_payment_amount:
            payment_read = self.env['payment.request'].read_group(
                [
                    ('project_id', 'in', self.ids),
                    ('state', '=', 'done'),
                ],
                ['amount:sum'],
                ['project_id', 'type']
            )
            for rec in payment_read:
                project = rec.get('project_id')
                if not project:
                    continue
                project_id = project[0]
                pay_type = rec.get('type')
                if not pay_type:
                    continue
                amount = rec.get('amount_sum', rec.get('amount', 0.0)) or 0.0
                if pay_type == 'receive':
                    payment_in_map[project_id] += amount
                else:
                    payment_out_map[project_id] += amount

        for project in self:
            cost_val = project.cost_ledger_amount_actual or 0.0
            revenue_val = revenue_map.get(project.id, 0.0) if has_account_access else 0.0

            project.dashboard_cost_actual = cost_val
            project.dashboard_revenue_actual = revenue_val
            project.dashboard_invoice_amount = revenue_val
            project.dashboard_profit_actual = revenue_val - cost_val
            project.dashboard_payment_in = (
                payment_in_map.get(project.id, 0.0)
                if can_read_payment_amount
                else 0.0
            )
            project.dashboard_payment_out = (
                payment_out_map.get(project.id, 0.0)
                if can_read_payment_amount
                else 0.0
            )
            project.dashboard_document_completion = project.document_completion_rate
            project.dashboard_progress_rate = project.progress_rate_latest or 0.0

    # ---------- Drilldown actions ----------
    def action_open_cost_ledger(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "成本台账",
            "res_model": "project.cost.ledger",
            "view_mode": "tree,form,pivot,graph",
            "domain": [("project_id", "=", self.id)],
            "context": {
                "default_project_id": self.id,
                "search_default_project_id": self.id,
            },
        }

    def action_open_progress_entries(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "进度计量",
            "res_model": "project.progress.entry",
            "view_mode": "tree,form",
            "domain": [("project_id", "=", self.id)],
            "context": {
                "default_project_id": self.id,
                "search_default_project_id": self.id,
            },
        }

    # ---------- WBS / 投标统计 ----------
    @api.depends('work_ids')
    def _compute_wbs_count(self):
        can_wbs = self._can_read_model('construction.work.breakdown')
        for project in self:
            count = len(project.work_ids) if can_wbs else 0
            project.wbs_count = count
            project.wbs_node_count = count
            project.wbs_ready = count > 0

    # ---------- ACL guard ----------
    def _can_read_model(self, model_name: str) -> bool:
        """Check both access rights and record rules without raising."""
        Model = self.env[model_name]
        if not Model.check_access_rights('read', raise_exception=False):
            return False
        try:
            Model.check_access_rule('read')
        except Exception:
            return False
        return True

    @api.depends('tender_bid_ids')
    def _compute_tender_stats(self):
        can_tender = self._can_read_model('tender.bid')
        for project in self:
            project.tender_count = len(project.tender_bid_ids) if can_tender else 0

    def _compute_overview_counts(self):
        ids = self.ids
        service = self.env["sc.project.overview.service"]
        overview = service.get_overview(ids)
        for project in self:
            stats = overview.get(project.id, {})
            project.sc_overview_contract_count = stats.get("contract", {}).get("count", 0)
            project.sc_overview_cost_count = stats.get("cost", {}).get("count", 0)
            project.sc_overview_payment_count = stats.get("payment", {}).get("count", 0)
            project.sc_overview_payment_pending_count = stats.get("payment", {}).get("pending", 0)
            project.sc_overview_task_count = stats.get("task", {}).get("count", 0)
            project.sc_overview_task_in_progress_count = stats.get("task", {}).get("in_progress", 0)

    def _sc_required_stage_items(self):
        # Requirement definitions are product configuration. Only those
        # definitions are elevated; project values stay in the caller's env.
        return self.env["sc.project.stage.requirement.item"].sudo().search([
            ("active", "=", True),
            ("required", "=", True),
            ("lifecycle_state", "in", self.mapped("lifecycle_state")),
        ])

    @api.depends_context("uid", "company")
    def _compute_stage_progress(self):
        items_by_stage = defaultdict(list)
        for item in self._sc_required_stage_items():
            items_by_stage[item.lifecycle_state].append(item)
        for project in self:
            items = items_by_stage[project.lifecycle_state]
            project.sc_stage_required_total = len(items)
            project.sc_stage_required_done = sum(project._sc_is_requirement_done(item) for item in items)

    def _sc_is_requirement_done(self, item):
        target_field = (item.target_field or "").strip()
        if not target_field:
            return True
        if target_field == "manager_or_user":
            fields_to_check = ("user_id", "manager_id")
        else:
            fields_to_check = (target_field,)
        for name in fields_to_check:
            if name not in self._fields:
                continue
            try:
                self.check_field_access_rights("read", [name])
                if self[name]:
                    return True
            except AccessError:
                continue
        return False

    # ========== Action 打开各种子模块 ==========
    def action_open_project_budget(self):
        return self._action_open_related('smart_construction_core.action_project_budget')

    def action_open_project_cost_ledger(self):
        return self._action_open_related('smart_construction_core.action_project_cost_ledger')

    def action_view_my_tasks(self):
        """Open tasks for current project with a 'my tasks' filter."""
        self.ensure_one()
        action = self.env.ref("project.action_view_task").read()[0]
        action["domain"] = [
            ("project_id", "=", self.id),
            "|",
            ("user_ids", "in", [self.env.user.id]),
            ("user_id", "=", self.env.user.id),
        ]
        ctx = dict(self._context or {})
        ctx.setdefault("default_project_id", self.id)
        ctx.setdefault("search_default_project_id", self.id)
        action["context"] = ctx
        return action

    def sc_get_next_actions(self, limit=3):
        """Return next action suggestions for overview UI."""
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        service = self.env["sc.project.next_action.service"]
        actions = service.get_next_actions(self, limit=limit)
        formatted = []
        for item in actions:
            hint = item.get("hint") or "未完成"
            formatted.append({
                "title": item.get("name") or "",
                "hint": hint,
                "action_type": item.get("action_type"),
                "action_ref": item.get("action_ref"),
                "payload": {
                    "project_id": self.id,
                    "sc_return_to_overview": 1,
                    "sc_overview_action_xmlid": "smart_construction_core.action_sc_project_overview",
                },
            })
        fallback = {
            "title": "查看阶段要求",
            "action_type": "object_method",
            "action_ref": "action_view_stage_requirements",
            "payload": {"project_id": self.id},
        }
        return {
            "status": "ok",
            "project_id": self.id,
            "actions": formatted,
            "fallback": fallback,
        }

    def sc_get_stage_requirements(self, limit=3):
        """Return current stage requirements with completion info."""
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        Item = self.env["sc.project.stage.requirement.item"]
        items = Item.search([
            ("active", "=", True),
            ("lifecycle_state", "=", self.lifecycle_state),
        ], order="sequence, id")
        if limit:
            items = items[:limit]
        out = []
        for item in items:
            done = self._sc_is_requirement_done(item)
            action_ref = item.action_xmlid or "smart_construction_core.action_sc_project_manage"
            out.append({
                "title": item.name,
                "required": bool(item.required),
                "done": bool(done),
                "action_type": "act_window_xmlid",
                "action_ref": action_ref,
                "payload": {
                    "project_id": self.id,
                    "sc_return_to_overview": 1,
                    "sc_overview_action_xmlid": "smart_construction_core.action_sc_project_overview",
                },
            })
        return out

    def sc_execute_next_action(self, action_type, action_ref, payload=None):
        """Execute next action target and return action dict if needed."""
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        ctx = dict(self.env.context or {})
        if payload and isinstance(payload, dict):
            ctx.update(payload)
        ctx.setdefault("default_project_id", self.id)
        ctx.setdefault("search_default_project_id", self.id)
        if action_type == "act_window_xmlid":
            try:
                action = self.env.ref(action_ref).read()[0]
            except Exception:
                return False
            action_ctx = dict(action.get("context") or {})
            action_ctx.update(ctx)
            action["context"] = action_ctx
            return action
        if action_type == "object_method":
            method = getattr(self, action_ref, None)
            if not method:
                return False
            return method.with_context(ctx)()
        return False

    def action_open_project_progress_entry(self):
        return self._action_open_related('smart_construction_core.action_project_progress_entry')

    def action_open_cost_compare(self):
        return self._action_open_related('smart_construction_core.action_project_cost_compare')

    def action_open_profit_compare(self):
        return self._action_open_related('smart_construction_core.action_project_profit_compare')

    def action_open_wbs(self):
        return self.action_open_exec_wbs()

    def action_open_exec_wbs(self):
        self.ensure_one()
        return self._exec_structure_action()

    def action_open_boq_import(self):
        """Open BOQ import wizard with current project prefilled."""
        self.ensure_one()
        action = self.env.ref('smart_construction_core.action_project_boq_import_wizard').read()[0]
        action['context'] = {'default_project_id': self.id}
        return action

    def action_open_boq_versions(self):
        """Open the governed BOQ snapshots for this project."""
        self.ensure_one()
        action = self.env.ref('smart_construction_core.action_project_boq_version').read()[0]
        action['domain'] = [('project_id', '=', self.id)]
        action['context'] = {
            'default_project_id': self.id,
            'search_default_published': 1,
        }
        return action

    def action_open_wbs_planning(self):
        """Open the user-owned management WBS without deriving nodes from the BOQ."""
        self.ensure_one()
        plan = self.env["construction.wbs.plan"]._ensure_initial_plan(self)
        action = self.env.ref("smart_construction_core.action_work_breakdown").read()[0]
        action["menu_id"] = self.env.ref("smart_construction_core.menu_sc_project_work_breakdown").id
        action["domain"] = [("plan_id", "=", plan.id)]
        action["context"] = {
            "default_project_id": self.id,
            "default_plan_id": plan.id,
            "search_default_project_id": self.id,
            "hierarchy_levels": [
                {
                    "field": "project_id",
                    "code_field": "code",
                    "label_field": "name",
                },
                {
                    "field": "parent_id",
                    "code_field": "code",
                    "label_field": "name",
                    "parent_field": "project_id",
                    "self_parent_field": "parent_id",
                    "domain_operator": "child_of",
                    "order": "project_id, sequence, id",
                },
            ],
            "hierarchy_create": {"label": "新增顶层 WBS"},
            "hierarchy_commands": [
                {"key": "add_sibling", "label": "新增同级 WBS", "kind": "object", "method": "action_wbs_add_sibling", "placement": "toolbar", "group": "create", "availability_field": "can_add_sibling"},
                {"key": "add_child", "label": "新增下级 WBS", "kind": "object", "method": "action_wbs_add_child", "placement": "toolbar", "group": "create", "availability_field": "can_add_child"},
                {"key": "indent", "label": "缩进为下级", "kind": "object", "method": "action_wbs_indent", "placement": "toolbar", "group": "structure", "availability_field": "can_indent"},
                {"key": "outdent", "label": "提升一级", "kind": "object", "method": "action_wbs_outdent", "placement": "toolbar", "group": "structure", "availability_field": "can_outdent"},
                {"key": "move_up", "label": "上移", "kind": "object", "method": "action_wbs_move_up", "placement": "overflow", "group": "order", "availability_field": "can_move_up"},
                {"key": "move_down", "label": "下移", "kind": "object", "method": "action_wbs_move_down", "placement": "overflow", "group": "order", "availability_field": "can_move_down"},
            ],
        }
        return action

    def action_generate_wbs_from_boq(self):
        """Compatibility alias retained for installed views; no WBS generation occurs."""
        return self.action_open_wbs_planning()

    @api.model
    def _project_unlink_blocker_models(self):
        allowed = set(self._PROJECT_UNLINK_BLOCK_MODELS)
        rows = self.env["ir.model.fields"].sudo().search(
            [
                ("relation", "=", "project.project"),
                ("store", "=", True),
                ("ttype", "=", "many2one"),
            ]
        )
        models = []
        seen = set()
        for field in rows:
            on_delete = (field.on_delete or "").strip().lower()
            if on_delete in {"cascade", "set null"}:
                continue
            model_name = str(field.model or "").strip()
            if not model_name or model_name in seen:
                continue
            if allowed and model_name not in allowed:
                continue
            seen.add(model_name)
            models.append(model_name)
        return models

    @api.model
    def _project_unlink_dependency_summary(self, project_ids):
        project_ids = [int(project_id) for project_id in (project_ids or []) if int(project_id or 0) > 0]
        if not project_ids:
            return {}
        summary = defaultdict(list)
        model_names = self._project_unlink_blocker_models()
        for model_name in model_names:
            if model_name not in self.env:
                continue
            Model = self.env[model_name].sudo().with_context(active_test=False)
            if not getattr(Model, "_auto", True):
                continue
            label = str(getattr(Model, "_description", "") or model_name).strip() or model_name
            for project_id in project_ids:
                count = int(Model.search_count([("project_id", "=", project_id)]) or 0)
                if project_id <= 0 or count <= 0:
                    continue
                summary[project_id].append({
                    "model": model_name,
                    "label": label,
                    "count": count,
                })
        return summary

    def _raise_project_unlink_blockers(self):
        summary = self._project_unlink_dependency_summary(self.ids)
        if not summary:
            return
        messages = []
        for project in self:
            blockers = summary.get(project.id) or []
            if not blockers:
                continue
            blockers = sorted(blockers, key=lambda item: (-int(item.get("count") or 0), str(item.get("label") or item.get("model") or "")))
            preview = [f"{item['label']}({item['count']})" for item in blockers[:8]]
            extra = len(blockers) - len(preview)
            if extra > 0:
                preview.append(f"以及其他 {extra} 类依赖")
            messages.append(f"项目[{project.display_name}] 仍有关联业务数据：{'、'.join(preview)}")
        if messages:
            raise UserError("无法删除项目。\n" + "\n".join(messages))

    def unlink(self):
        if not self.env.su:
            self._raise_project_unlink_blockers()
        return super().unlink()

    # ---------- 项目治理 / 流程控制 ----------
    def _ensure_operation_allowed(self, operation_label="该操作", blocked_states=None):
        """在项目层面做统一的流程闸口控制。"""
        blocked_states = blocked_states or ('paused', 'closed')
        state_label = dict(self._fields['lifecycle_state'].selection)
        for project in self:
            if project.lifecycle_state in blocked_states:
                raise UserError(
                    f"项目[{project.display_name}] 当前处于“{state_label.get(project.lifecycle_state, project.lifecycle_state)}”状态，"
                    f"不允许执行{operation_label}。"
                )

    def action_set_state(self, target_state):
        """轻量状态切换入口，便于在表单按钮中调用。"""
        self.action_set_lifecycle_state(target_state)
        return True

    def _check_lifecycle_transition_permission(self, target_state):
        """Enforce lifecycle authority at the model boundary.

        XML button groups and frontend capability hints are presentation
        controls only.  Every RPC/write path must pass this same backend gate.
        """
        if not self._has_lifecycle_transition_permission(target_state):
            raise UserError("你没有权限变更项目生命周期。")

    def _has_lifecycle_transition_permission(self, target_state):
        if self.env.su:
            return True
        is_manager = (
            self.env.user.has_group("smart_construction_core.group_sc_cap_project_manager")
            or self.env.user.has_group("smart_construction_core.group_sc_super_admin")
        )
        is_operator = self.env.user.has_group(
            "smart_construction_core.group_sc_cap_project_user"
        )
        draft_start_only = bool(
            target_state == "in_progress"
            and self
            and all(project.lifecycle_state == "draft" for project in self)
        )
        if is_manager or (is_operator and draft_start_only):
            return True
        return False

    _WORKFLOW_ACTION_TARGET = {
        "activate": "in_progress",
        "pause": "paused",
        "resume": "in_progress",
        "complete": "done",
        "advance_closing": "closing",
        "advance_warranty": "warranty",
        "close": "closed",
    }

    def _workflow_action_is_authorized(self, action_key):
        """Read-only authorization projection shared with workflow contracts."""
        self.ensure_one()
        key = str(action_key or "").strip()
        if key == "submit":
            return self._has_initiation_submit_access()
        if key in ("approve", "reject"):
            return bool(self.can_review)
        target_state = self._WORKFLOW_ACTION_TARGET.get(key)
        if target_state:
            return self._has_lifecycle_transition_permission(target_state)
        return False

    def action_sc_pause(self):
        self.action_set_lifecycle_state("paused")
        return True

    def action_sc_resume(self):
        self.action_set_lifecycle_state("in_progress")
        return True

    def action_sc_mark_done(self):
        self.action_set_lifecycle_state("done")
        return True

    def action_sc_begin_closing(self):
        self.action_set_lifecycle_state("closing")
        return True

    def action_sc_start_warranty(self):
        self.action_set_lifecycle_state("warranty")
        return True

    def action_sc_close(self):
        self.action_set_lifecycle_state("closed")
        return True

    def _sc_lifecycle_advisories(self, target_state=None):
        """Return non-blocking completeness suggestions for lifecycle work."""
        suggestions = []
        for project in self:
            missing = []
            for field_name in ("owner_id", "location"):
                if not project[field_name]:
                    field = project._fields.get(field_name)
                    missing.append(field.string if field else field_name)
            if not project.manager_id and not project.user_id:
                missing.append("项目负责人/项目管理者")
            if missing:
                suggestions.append("建议完善：%s" % "、".join(missing))
            if not (project.boq_line_count or 0):
                suggestions.append("建议后续导入工程量清单，便于成本、进度和结算衔接")
        return list(dict.fromkeys(suggestions))

    def _workflow_lifecycle_blockers(self, target_state):
        """Return model-owned business blockers for one lifecycle transition.

        This is a read-only snapshot used by the workflow contract. The action
        path calls the same method again before changing state.
        """
        self.ensure_one()
        blockers = []
        if self.lifecycle_state == "draft" and target_state in ("in_progress", "paused"):
            try:
                self._assert_initiation_approved()
            except UserError as exc:
                blockers.append({
                    "reasonCode": "PROJECT_INITIATION_NOT_APPROVED",
                    "message": str(exc) or "项目立项尚未审批通过，暂不能启动项目。",
                })
        if target_state in ("warranty", "closed"):
            settlement_count = self._formal_settlement_count()
            if settlement_count:
                blockers.append({
                    "reasonCode": "P0_PROJECT_TERMINAL_BLOCKED",
                    "message": "存在未完成结算单：%s 条" % settlement_count,
                })
            payment_count = self.env["payment.request"].sudo().search_count([
                ("project_id", "=", self.id),
                ("state", "in", ["submit", "approve", "approved"]),
            ])
            if payment_count:
                blockers.append({
                    "reasonCode": "P0_PROJECT_TERMINAL_BLOCKED",
                    "message": "存在未完结付款申请：%s 条" % payment_count,
                })
        return blockers

    def _workflow_business_blockers(self, action_keys):
        """Project-owned availability projection consumed by V2 contracts."""
        keys = [action_keys] if isinstance(action_keys, str) else list(action_keys or [])
        blockers = []
        for action_key in keys:
            target_state = self._WORKFLOW_ACTION_TARGET.get(str(action_key or "").strip())
            if not target_state:
                continue
            blockers.extend({
                **blocker,
                "actionKeys": [action_key],
                "blocking": True,
                "severity": "block",
            } for blocker in self._workflow_lifecycle_blockers(target_state))
        return blockers

    @api.depends("owner_id", "location", "manager_id", "user_id", "boq_line_count")
    def _compute_lifecycle_advisory(self):
        for project in self:
            suggestions = project._sc_lifecycle_advisories(project.lifecycle_state)
            project.lifecycle_advisory = "；".join(suggestions) if suggestions else ""

    def action_view_stage_requirements(self):
        """Open stage requirements read-only; never create a transient wizard."""
        self.ensure_one()
        view = self.env.ref("smart_construction_core.view_sc_project_stage_requirement_item_tree")
        return {
            "name": "阶段要求",
            "type": "ir.actions.act_window",
            "res_model": "sc.project.stage.requirement.item",
            "view_mode": "tree",
            "view_id": view.id,
            "domain": [("active", "=", True), ("lifecycle_state", "=", self.lifecycle_state)],
            "target": "current",
            "context": {"create": False, "edit": False, "delete": False},
        }

    def _validate_lifecycle_transition(self, target_state):
        for project in self:
            ScStateMachine.assert_transition(
                ScStateMachine.PROJECT,
                project.lifecycle_state,
                target_state,
                obj_display=project.display_name,
            )
            blockers = project._workflow_lifecycle_blockers(target_state)
            if blockers:
                blocker = blockers[0]
                raise_guard(
                    blocker["reasonCode"],
                    f"项目[{project.display_name}]",
                    "状态变更",
                    reasons=[blocker["message"]],
                )
            # Completeness such as BOQ availability is advisory.  Only
            # conflicts that would strand executable settlement/payment data
            # remain hard terminal guards above.

    def action_set_lifecycle_state(self, target_state):
        """项目状态切换入口，统一接入状态机校验。"""
        self._check_lifecycle_transition_permission(target_state)
        self._validate_lifecycle_transition(target_state)
        self.write({'lifecycle_state': target_state})
        return True

    def write(self, vals):
        # Reject before any write or related-field side effect: callers may
        # catch ValidationError and continue the surrounding transaction.
        if "name" in vals and (not isinstance(vals["name"], str) or not vals["name"].strip()):
            raise ValidationError("项目名称不能为空。")
        if self.env.context.get("sc_autosave") and all(
            project.lifecycle_state == "draft" for project in self
        ):
            vals = dict(vals)
            vals.setdefault("sc_draft_autosaved_at", fields.Datetime.now())
            vals.setdefault("sc_draft_autosave_uid", self.env.user.id)
        if "operation_strategy" in vals and "project_category_id" not in vals:
            category = self._project_category_for_operation_strategy(vals.get("operation_strategy"))
            if category:
                vals = dict(vals)
                vals["project_category_id"] = category.id
        if "lifecycle_state" in vals:
            self._check_lifecycle_transition_permission(vals.get("lifecycle_state"))
            self._validate_lifecycle_transition(vals.get("lifecycle_state"))
            if "stage_id" not in vals:
                stage = self._get_stage_for_lifecycle(vals.get("lifecycle_state"))
                if stage:
                    vals = dict(vals)
                    vals["stage_id"] = stage.id
        if "stage_id" in vals and "lifecycle_state" not in vals and not self.env.context.get("sc_stage_sync"):
            stage = self.env["project.project.stage"].browse(vals.get("stage_id"))
            target_key = self._get_stage_key_from_stage(stage)
            for project in self:
                current_key = project._sc_compute_stage_key()
                if target_key and current_key:
                    # Manual stage change cannot exceed derived stage.
                    if self._stage_key_rank(target_key) > self._stage_key_rank(current_key):
                        raise_guard(
                            "P0_PROJECT_STAGE_BYPASS_BLOCKED",
                            f"项目[{project.display_name}]",
                            "阶段变更",
                            reasons=[f"当前业务进度不满足进入“{stage.display_name}”"],
                            hints=["请先补齐 BOQ/任务/结算/付款等业务数据"],
                        )
        res = super().write(vals)
        if "lifecycle_state" not in vals and "stage_id" not in vals:
            self.filtered(lambda p: not p.stage_id)._sync_stage_from_lifecycle()
        return res

    def _guard_project_close_by_settlement(self, target_state):
        # 结项守卫只统计未完成事实，不向操作者返回结算记录；跨能力域的
        # 存在性校验使用内部提权，避免把财务读权限变成项目经理的前置条件。
        blocker = next(
            (row for row in self._workflow_lifecycle_blockers(target_state) if "结算单" in row["message"]),
            None,
        )
        if blocker:
            label = ScStateMachine.label(ScStateMachine.PROJECT, target_state)
            raise_guard(
                blocker["reasonCode"],
                f"项目[{self.display_name}]",
                f"进入“{label}”",
                reasons=[blocker["message"]],
                hints=["请先完成或取消相关结算单"],
            )

    def _guard_project_close_by_payment(self, target_state):
        blocker = next(
            (row for row in self._workflow_lifecycle_blockers(target_state) if "付款申请" in row["message"]),
            None,
        )
        if blocker:
            label = ScStateMachine.label(ScStateMachine.PROJECT, target_state)
            raise_guard(
                blocker["reasonCode"],
                f"项目[{self.display_name}]",
                f"进入“{label}”",
                reasons=[blocker["message"]],
                hints=["请先完成审批或取消相关付款申请"],
            )

# =========================
# 项目责任矩阵
# =========================
class ProjectResponsibility(models.Model):
    _name = 'project.responsibility'
    _description = '项目责任矩阵'
    _order = 'project_id, role_key, id'

    project_id = fields.Many2one(
        'project.project', string='项目',
        required=True, index=True, ondelete='cascade'
    )
    company_id = fields.Many2one(
        'res.company', string='公司',
        related='project_id.company_id',
        store=True, readonly=True
    )
    role_key = fields.Selection(
        [
            ('manager', '项目经理'),
            ('cost', '成本负责人'),
            ('finance', '财务'),
            ('cashier', '出纳'),
            ('material', '材料员'),
            ('safety', '安全员'),
            ('quality', '质检员'),
            ('document', '资料员'),
        ],
        string='角色',
        required=True,
    )
    user_id = fields.Many2one(
        'res.users', string='责任人',
        required=True, index=True
    )
    note = fields.Char('说明/授权范围')

    _sql_constraints = [
        (
            'project_role_unique',
            'unique(project_id, role_key)',
            '同一项目下每个角色仅允许指派一人。'
        )
    ]
