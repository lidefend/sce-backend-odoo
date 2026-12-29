# -*- coding: utf-8 -*-
import logging
import re
from decimal import Decimal, ROUND_HALF_UP

from odoo import _, SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError, UserError
from odoo.tools.float_utils import float_compare

from ..support.role_scope import check_role_scope_after_write
from ..support import operating_metrics as opm
from ..support.state_guard import raise_guard
from ..support.state_machine import ScStateMachine

_logger = logging.getLogger(__name__)
_FUNDING_BINDING_TOKEN = object()
_TERMINAL_CASH_SOURCE_CLAIM_TOKEN = object()
_DETAIL_AMOUNT_SYNC_TOKEN = object()
_AUTOMATIC_APPROVAL_TOKEN = object()
_PAYMENT_AMOUNT_REDACTED_MESSAGES = {
    "PAYMENT_DETAIL_AMOUNT_INCONSISTENT": (
        "申请金额与付款申请明细合计不一致，请核对后再提交。"
    ),
    "P0_PAYMENT_FUNDING_CAP_EXCEEDED": (
        "本次申请将超过项目资金基准上限，请核对申请金额或项目资金安排。"
    ),
    "P0_PAYMENT_OVER_BALANCE": (
        "付款申请金额超过当前可用额度，请核对申请依据或申请金额。"
    ),
    "P0_MATERIAL_PAYMENT_OVER_BALANCE": (
        "本次申请超过材料结算剩余可申请金额，请核对申请金额或结算余额。"
    ),
}

PAYMENT_REQUEST_DOCUMENT_STATE_LABELS = {
    "-1": "已作废",
    "0": "未审核",
    "1": "审批中",
    "2": "审核通过",
}

PAYMENT_APPLY_ACCEPTANCE_VISIBLE_INDEXES = {
    "单据状态": 1,
    "单据编号": 2,
    "申请日期": 3,
    "项目名称": 4,
    "收款单位": 5,
    "实际收款单位": 6,
    "付款单位": 7,
    "申请付款金额": 8,
    "实际付款金额": 9,
    "类型（成本）": 11,
    "备注": 12,
    "是否关联单据": 13,
    "付款账号": 14,
    "金额大写": 15,
    "户名": 16,
    "开户行": 17,
    "账号": 18,
    "录入人": 20,
    "录入时间": 21,
}


def _amount_to_chinese_upper(value):
    amount = Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount == 0:
        return "零元整"
    prefix = "负" if amount < 0 else ""
    cents = int(abs(amount) * 100)
    integer = cents // 100
    jiao = cents // 10 % 10
    fen = cents % 10
    digits = "零壹贰叁肆伍陆柒捌玖"
    units = ["", "拾", "佰", "仟"]
    section_units = ["", "万", "亿", "兆"]

    def section_to_text(section):
        text = ""
        zero = False
        for index, char in enumerate(f"{section:04d}"):
            digit = int(char)
            if digit:
                if zero:
                    text += digits[0]
                    zero = False
                text += digits[digit] + units[3 - index]
            elif text:
                zero = True
        return text

    parts = []
    section_index = 0
    need_zero = False
    while integer:
        section = integer % 10000
        if section:
            text = section_to_text(section) + section_units[section_index]
            if need_zero:
                parts.insert(0, digits[0])
            parts.insert(0, text)
            need_zero = section < 1000
        elif parts:
            need_zero = True
        integer //= 10000
        section_index += 1

    result = prefix + "".join(parts).rstrip(digits[0]) + "元"
    if jiao:
        result += digits[jiao] + "角"
    if fen:
        result += digits[fen] + "分"
    if not jiao and not fen:
        result += "整"
    return result


class PaymentRequest(models.Model):
    _name = "payment.request"
    _description = "付款/收款申请"
    _inherit = [
        "sc.role.scoped.fields.mixin",
        "mail.thread",
        "mail.activity.mixin",
        "tier.validation",
        "sc.delete.guard.mixin",
        "sc.company.contractor.responsibility.context.mixin",
    ]
    _order = "id desc"
    _rec_names_search = [
        "name",
        "project_id.name",
        "partner_id.name",
        "actual_payee_unit",
        "payer_unit",
        "payment_account_name",
        "contract_id.subject",
        "contract_id.name",
    ]
    _sc_delete_guard_blocker_models = (
        "sc.material.rental.order",
    )

    name = fields.Char(string="申请单号", required=True, default="New", copy=False, tracking=True)
    type = fields.Selection(
        [("pay", "付款"), ("receive", "收款")],
        string="类型",
        default="pay",
        required=True,
        tracking=True,
    )
    terminal_cash_source_model = fields.Selection(
        [
            ("sc.receipt.income", "收款收入登记"),
            ("sc.expense.claim", "费用/扣款登记"),
        ],
        string="终态现金来源模型",
        readonly=True,
        copy=False,
        index=True,
    )
    terminal_cash_source_res_id = fields.Integer(
        string="终态现金来源记录",
        readonly=True,
        copy=False,
        index=True,
    )
    payment_flow_label = fields.Char(string="办理事项", compute="_compute_payment_flow_label")
    receipt_type = fields.Char(
        string="登记类型",
        index=True,
        tracking=True,
        help="收款申请的产品登记类型。",
    )
    # 兼容部分搜索条件（有时被带入 account.move 的 move_type 过滤）
    move_type = fields.Selection(
        [("pay", "付款"), ("receive", "收款")],
        string="单据类型",
        compute="_compute_move_type",
        store=False,
    )
    project_id = fields.Many2one(
        "project.project",
        string="项目",
        required=True,
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        related="project_id.company_id",
        store=True,
        readonly=True,
        index=True,
    )
    operation_strategy = fields.Selection(
        related="project_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
        index=True,
    )
    contract_id = fields.Many2one(
        "construction.contract",
        string="合同",
        domain="[('project_id', '=', project_id)]",
        tracking=True,
    )
    contract_currency_id = fields.Many2one(
        "res.currency",
        string="合同币种",
        related="contract_id.currency_id",
        readonly=True,
    )
    contract_payment_terms = fields.Text(
        string="合同付款条件",
        related="contract_id.contract_payment_method_text",
        readonly=True,
    )
    contract_change_amount = fields.Monetary(
        string="合同累计变更",
        currency_field="contract_currency_id",
        related="contract_id.amount_change",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    contract_final_amount = fields.Monetary(
        string="最终合同价",
        currency_field="contract_currency_id",
        related="contract_id.amount_final",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    contract_settlement_amount = fields.Monetary(
        string="合同累计结算",
        currency_field="contract_currency_id",
        related="contract_id.settlement_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    contract_invoice_amount = fields.Monetary(
        string="合同累计开票",
        currency_field="contract_currency_id",
        related="contract_id.invoice_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    contract_paid_amount = fields.Monetary(
        string="合同累计付款",
        currency_field="contract_currency_id",
        related="contract_id.paid_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    contract_unpaid_amount = fields.Monetary(
        string="合同未付余额",
        currency_field="contract_currency_id",
        related="contract_id.unpaid_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    settlement_id = fields.Many2one(
        "sc.settlement.order",
        string="结算单",
        domain="[('project_id', '=', project_id), ('state', '=', 'approve')]",
        tracking=True,
    )
    material_settlement_id = fields.Many2one(
        "sc.material.settlement",
        string="材料结算单",
        domain="[('project_id', '=', project_id), ('state', '=', 'confirmed')]",
        index=True,
        tracking=True,
        ondelete="set null",
    )
    rental_settlement_id = fields.Many2one(
        "sc.material.rental.settlement",
        string="租赁结算单",
        domain="[('project_id', '=', project_id), ('state', '=', 'confirmed')]",
        index=True,
        tracking=True,
        ondelete="restrict",
        copy=False,
    )
    subcontract_settlement_id = fields.Many2one(
        "sc.subcontract.settlement",
        string="分包结算单",
        domain="[('project_id', '=', project_id), ('state', '=', 'confirmed')]",
        index=True,
        tracking=True,
        ondelete="restrict",
        copy=False,
    )
    settlement_currency_id = fields.Many2one(
        "res.currency",
        string="结算币种",
        related="settlement_id.currency_id",
        store=True,
        readonly=True,
    )
    settlement_amount_total = fields.Monetary(
        string="结算总额",
        currency_field="settlement_currency_id",
        related="settlement_id.amount_total",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    settlement_period_start = fields.Date(
        string="结算期间开始",
        related="settlement_id.settlement_period_start",
        readonly=True,
    )
    settlement_period_end = fields.Date(
        string="结算期间结束",
        related="settlement_id.settlement_period_end",
        readonly=True,
    )
    settlement_submitted_amount = fields.Monetary(
        string="结算送审金额",
        currency_field="settlement_currency_id",
        related="settlement_id.submitted_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    settlement_approved_amount = fields.Monetary(
        string="结算审定金额",
        currency_field="settlement_currency_id",
        related="settlement_id.approved_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    settlement_deduction_amount = fields.Monetary(
        string="结算扣款金额",
        currency_field="settlement_currency_id",
        related="settlement_id.deduction_amount",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_operation_read",
    )
    settlement_paid_amount = fields.Monetary(
        string="结算已付款",
        currency_field="settlement_currency_id",
        related="settlement_id.paid_amount",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    settlement_remaining_amount = fields.Monetary(
        string="剩余额度",
        currency_field="settlement_currency_id",
        related="settlement_id.remaining_amount",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    settlement_amount_payable = fields.Monetary(
        string="可付余额",
        currency_field="settlement_currency_id",
        related="settlement_id.amount_payable",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    is_overpay_risk = fields.Boolean(
        string="超付风险",
        compute="_compute_is_overpay_risk",
        store=False,
        help="用于列表高亮：当申请金额超过结算可付余额时为 True。",
    )
    line_settlement_count = fields.Integer(
        string="明细结算单数",
        compute="_compute_line_settlement_summary",
        store=True,
        compute_sudo=True,
    )
    line_settlement_summary = fields.Char(
        string="明细结算依据",
        compute="_compute_line_settlement_summary",
        store=True,
        compute_sudo=True,
    )
    legacy_relation_count = fields.Integer(
        string="历史关联依据数",
        compute="_compute_legacy_relation_summary",
        store=True,
        compute_sudo=True,
    )
    legacy_relation_summary = fields.Char(
        string="历史关联依据",
        compute="_compute_legacy_relation_summary",
        store=True,
        compute_sudo=True,
    )
    payment_basis_type = fields.Selection(
        [
            ("standard_settlement", "标准结算单"),
            ("line_settlement", "明细结算单"),
            ("material_settlement", "材料结算单"),
            ("rental_settlement", "租赁结算单"),
            ("subcontract_settlement", "分包结算单"),
            ("contract", "合同依据"),
            ("legacy_relation", "历史关联依据"),
            ("none", "无可解释依据"),
        ],
        string="依据口径",
        compute="_compute_payment_basis_type",
        store=True,
        compute_sudo=True,
        index=True,
    )
    settlement_compliance_state = fields.Selection(
        related="settlement_id.compliance_state",
        string="匹配状态",
        readonly=True,
        store=True,
    )
    settlement_compliance_message = fields.Text(
        related="settlement_id.compliance_message",
        string="匹配提示",
        readonly=True,
        store=True,
        sc_ui_usage="interaction",
    )
    settlement_match_blocked = fields.Boolean(
        string="匹配阻断",
        compute="_compute_settlement_match_flags",
        store=False,
    )
    settlement_match_warn = fields.Boolean(
        string="匹配警告",
        compute="_compute_settlement_match_flags",
        store=False,
    )
    settlement_amount_insufficient = fields.Boolean(
        string="结算额度不足",
        compute="_compute_settlement_amount_insufficient",
        store=False,
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="往来单位",
        required=True,
        tracking=True,
    )
    partner_transaction_eligibility = fields.Selection(
        related="partner_id.sc_transaction_eligibility",
        string="往来单位交易状态",
        readonly=True,
    )
    partner_transaction_eligibility_reason = fields.Char(
        related="partner_id.sc_transaction_eligibility_reason",
        string="往来单位办理提示",
        readonly=True,
        sc_ui_usage="interaction",
    )
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.ref("base.CNY", raise_if_not_found=False) or self.env.company.currency_id,
    )
    amount = fields.Monetary(
        string="申请金额",
        currency_field="currency_id",
        required=True,
        tracking=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    amount_uppercase = fields.Char(
        string="金额大写",
        compute="_compute_amount_uppercase",
        store=True,
        readonly=True,
        index=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    accepted_amount_uppercase = fields.Char(
        string="用户确认金额大写",
        index=True,
        tracking=True,
        help="用户确认验收口径的金额大写；用于历史数据延续和后续业务办理。",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    document_status_display = fields.Char(
        string="单据状态",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    project_name_display = fields.Char(
        string="项目名称",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    payee_unit_display = fields.Char(
        string="收款单位",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    actual_payee_unit_display = fields.Char(
        string="实际收款单位（展示）",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    payer_unit_display = fields.Char(
        string="付款单位（展示）",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    request_amount_display = fields.Monetary(
        string="申请付款金额",
        currency_field="currency_id",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    actual_paid_amount_display = fields.Monetary(
        string="实际付款金额",
        currency_field="currency_id",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    cost_type_display = fields.Char(
        string="类型（成本）",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    note_display = fields.Char(
        string="备注（展示）",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    related_document_text = fields.Char(
        string="是否关联单据",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    payment_account_no_display = fields.Char(
        string="付款账号",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    amount_uppercase_display = fields.Char(
        string="金额大写（展示）",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    payee_account_name_display = fields.Char(
        string="户名",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    payee_bank_name_display = fields.Char(
        string="开户行",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    payee_account_no_display = fields.Char(
        string="账号",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    source_created_by = fields.Char(
        string="录入人",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    source_created_at = fields.Datetime(
        string="录入时间",
        compute="_compute_payment_apply_formal_visible_fields",
        store=True,
        readonly=True,
    )
    cost_category_name = fields.Char(
        string="成本分类名称",
        compute="_compute_reconciliation_summary",
        store=True,
        readonly=True,
        index=True,
    )
    legacy_payment_account_name = fields.Char(
        string="历史付款户名",
        readonly=True,
        index=True,
    )
    legacy_payment_account_no = fields.Char(
        string="历史付款账号",
        readonly=True,
        index=True,
    )
    legacy_payee_account_name = fields.Char(
        string="历史收款户名",
        readonly=True,
        index=True,
    )
    legacy_payee_bank_name = fields.Char(
        string="历史收款开户行",
        readonly=True,
        index=True,
    )
    legacy_payee_account_no = fields.Char(
        string="历史收款账号",
        readonly=True,
        index=True,
    )
    actual_payee_unit = fields.Char(
        string="实际收款单位",
        index=True,
        tracking=True,
        help="付款申请自身确认的实际收款单位；历史迁移数据来自用户验收面。",
    )
    payer_unit = fields.Char(
        string="付款单位",
        index=True,
        tracking=True,
        help="付款申请自身确认的付款单位；历史迁移数据来自用户验收面。",
    )
    payment_account_name = fields.Char(
        string="收款户名",
        index=True,
        tracking=True,
        help="付款申请自身确认的收款户名；不覆盖往来单位主数据。",
    )
    payment_bank_name = fields.Char(
        string="收款开户行",
        index=True,
        tracking=True,
        help="付款申请自身确认的收款开户行；不覆盖往来单位主数据。",
    )
    payment_account_no = fields.Char(
        string="收款账号",
        index=True,
        tracking=True,
        help="付款申请自身确认的收款账号；不覆盖往来单位主数据。",
    )
    partner_account_name = fields.Char(
        string="往来单位默认户名",
        related="partner_id.sc_account_name",
        store=True,
        readonly=True,
        index=True,
    )
    partner_bank_name = fields.Char(
        string="往来单位默认开户行",
        related="partner_id.sc_bank_name",
        store=True,
        readonly=True,
        index=True,
    )
    partner_bank_account = fields.Char(
        string="往来单位默认账号",
        related="partner_id.sc_bank_account",
        store=True,
        readonly=True,
        index=True,
    )
    payee_account_completeness = fields.Selection(
        [("complete", "账户信息完整"), ("incomplete", "账户信息待补充")],
        string="收款账户完整度",
        compute="_compute_payee_account_completeness",
        store=True,
    )
    payee_account_source_display = fields.Char(
        string="收款账户来源",
        compute="_compute_payment_handling_summary",
    )
    payment_execution_ids = fields.One2many(
        "sc.payment.execution",
        "payment_request_id",
        string="付款登记",
        readonly=True,
    )
    has_active_payment_execution = fields.Boolean(
        string="已有有效付款登记",
        compute="_compute_payment_handling_summary",
        readonly=True,
    )
    payment_execution_status_display = fields.Char(
        string="付款执行状态",
        compute="_compute_payment_handling_summary",
    )
    legal_next_action_display = fields.Char(
        string="下一步办理",
        compute="_compute_legal_next_action_display",
        sc_ui_usage="interaction",
    )
    payment_blocking_reason_display = fields.Char(
        string="办理阻断与修复",
        compute="_compute_payment_blocking_reason_display",
        store=True,
        sc_ui_usage="interaction",
    )
    reject_reason = fields.Text(
        string="当前驳回原因",
        readonly=True,
        copy=False,
        tracking=True,
        help="仅保留当前待修正的驳回原因；历次原因以不可变审计记录为准。",
    )
    date_request = fields.Date(
        string="单据日期",
        default=fields.Date.context_today,
    )
    funding_baseline_id = fields.Many2one(
        "project.funding.baseline",
        string="资金基线版本",
        readonly=True,
        copy=False,
        index=True,
        ondelete="restrict",
        help="付款申请首次提交时快照绑定，后续不随项目当前生效版本漂移。",
    )
    legacy_source_table = fields.Char(string="历史来源表", index=True, readonly=True)
    legacy_record_id = fields.Char(string="历史记录ID", index=True, readonly=True)
    legacy_document_state = fields.Char(string="历史单据状态", index=True, readonly=True)
    creator_name = fields.Char(string="历史录入人", index=True, readonly=True)
    created_time = fields.Datetime(string="历史录入时间", index=True, readonly=True)
    note = fields.Text(string="备注")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "payment_request_attachment_rel",
        "request_id",
        "attachment_id",
        string="附件",
    )
    ledger_line_ids = fields.One2many(
        "payment.ledger",
        "payment_request_id",
        string="付款记录",
    )
    outflow_line_ids = fields.One2many(
        "payment.request.line",
        "request_id",
        string="付款申请明细",
    )
    detail_amount_total = fields.Monetary(
        string="明细申请合计",
        currency_field="currency_id",
        compute="_compute_detail_amount_consistency",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    amount_uses_details = fields.Boolean(
        string="按明细填写",
        compute="_compute_amount_uses_details",
        readonly=True,
    )
    detail_amount_consistency_message = fields.Char(
        string="明细金额一致性提示",
        compute="_compute_detail_amount_consistency",
        readonly=True,
        sc_ui_usage="interaction",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    receipt_invoice_line_ids = fields.One2many(
        "sc.receipt.invoice.line",
        "request_id",
        string="收款发票明细",
    )
    paid_amount_total = fields.Monetary(
        string="已付款合计",
        currency_field="currency_id",
        compute="_compute_payment_totals",
        store=False,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )

    unpaid_amount = fields.Monetary(
        string="未付款金额",
        currency_field="currency_id",
        compute="_compute_payment_totals",
        store=False,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    is_fully_paid = fields.Boolean(
        string="已结清",
        compute="_compute_payment_totals",
        store=False,
    )

    state = fields.Selection(
        ScStateMachine.selection(ScStateMachine.PAYMENT_REQUEST),
        string="状态",
        default="draft",
        tracking=True,
    )

    _business_fact_fields = frozenset(
        {
            "type",
            "project_id",
            "contract_id",
            "settlement_id",
            "material_settlement_id",
            "rental_settlement_id",
            "subcontract_settlement_id",
            "partner_id",
            "currency_id",
            "amount",
            "date_request",
            "actual_payee_unit",
            "payer_unit",
            "payment_account_name",
            "payment_bank_name",
            "payment_account_no",
            "note",
            "attachment_ids",
            "outflow_line_ids",
            "receipt_invoice_line_ids",
        }
    )

    @api.depends("type", "receipt_type", "cost_category_name", "material_settlement_id")
    def _compute_payment_flow_label(self):
        for record in self:
            if record.type == "receive":
                record.payment_flow_label = record.receipt_type or _("收款申请")
            elif record.material_settlement_id:
                record.payment_flow_label = _("材料结算付款申请")
            elif record.cost_category_name:
                record.payment_flow_label = _("付款申请：%s") % record.cost_category_name
            else:
                record.payment_flow_label = _("付款申请")

    @api.depends(
        "name",
        "type",
        "project_id.display_name",
        "partner_id.display_name",
        "actual_payee_unit",
        "payer_unit",
    )
    def _compute_display_name(self):
        for record in self:
            flow = _("收款申请") if record.type == "receive" else _("付款申请")
            project_name = (
                record.project_id.display_name
                or ""
            ).strip()
            partner_name = (
                record.actual_payee_unit
                or record.payer_unit
                or record.partner_id.display_name
                or ""
            ).strip()
            document_no = (
                record.name
                or ""
            ).strip()
            parts = [part for part in (flow, project_name, partner_name, document_no) if part]
            record.display_name = " / ".join(parts) or flow

    @api.depends("outflow_line_ids.source_line_type")
    def _compute_reconciliation_summary(self):
        for record in self:
            line_types = [
                line_type
                for line_type in record.outflow_line_ids.mapped("source_line_type")
                if line_type
            ]
            unique_types = sorted(set(line_types))
            record.cost_category_name = " / ".join(unique_types[:5])

    @api.depends("amount")
    def _compute_amount_uppercase(self):
        for record in self:
            record.amount_uppercase = _amount_to_chinese_upper(record.amount)

    @api.model
    def get_views(self, views, options=None):
        result = super().get_views(views, options=options)
        # Receipts and payments share the model, but only payment windows own this form.
        if (options or {}).get("toolbar") and self.env.context.get("default_type") != "pay":
            report = self.env.ref(
                "smart_construction_core.action_report_payment_request", raise_if_not_found=False
            )
            if report:
                for view in result["views"].values():
                    toolbar = view.get("toolbar") or {}
                    if toolbar.get("print"):
                        toolbar["print"] = [item for item in toolbar["print"] if item["id"] != report.id]
        return result

    def _payment_print_documents(self):
        self.check_access_rights("read")
        self.check_access_rule("read")
        self.check_field_access_rights("read", ["amount", "amount_uppercase", "detail_amount_total"])
        if any(record.type != "pay" for record in self):
            raise UserError(_("付款申请单只能打印付款申请。"))
        return self

    def _active_payment_detail_lines(self):
        self.ensure_one()
        return self.with_context(active_test=False).outflow_line_ids.filtered("active")

    def _payment_detail_amount_total(self):
        self.ensure_one()
        total = sum(self._active_payment_detail_lines().mapped("current_pay_amount"))
        currency = self.currency_id or self.env.company.currency_id
        return currency.round(total) if currency else total

    def _invalid_payment_detail_lines(self):
        self.ensure_one()
        currency = self.currency_id or self.env.company.currency_id
        rounding = currency.rounding if currency else 0.01
        return self._active_payment_detail_lines().filtered(
            lambda line: float_compare(
                line.current_pay_amount or 0.0,
                0.0,
                precision_rounding=rounding,
            )
            <= 0
        )

    def _check_payment_detail_lines_valid(self):
        for record in self.filtered(lambda row: row.type == "pay"):
            invalid_lines = record._invalid_payment_detail_lines()
            if not invalid_lines:
                continue
            labels = [
                line.source_document_no
                or _("第 %(sequence)s 行") % {"sequence": line.sequence or 0}
                for line in invalid_lines[:3]
            ]
            raise ValidationError(
                _(
                    "付款申请明细的本次申请金额必须大于 0；"
                    "请补全或删除无效明细：%(lines)s"
                )
                % {"lines": "、".join(labels)}
            )

    def _format_detail_amount(self, amount):
        self.ensure_one()
        currency = self.currency_id or self.env.company.currency_id
        decimals = int(currency.decimal_places if currency else 2)
        symbol = (currency.symbol or "").strip() if currency else ""
        return "%s%s" % (symbol, ("{:,.%df}" % decimals).format(amount or 0.0))

    @api.depends("outflow_line_ids.active")
    def _compute_amount_uses_details(self):
        for record in self:
            record.amount_uses_details = bool(record._active_payment_detail_lines())

    @api.depends(
        "amount",
        "currency_id.rounding",
        "outflow_line_ids.active",
        "outflow_line_ids.current_pay_amount",
    )
    def _compute_detail_amount_consistency(self):
        for record in self:
            lines = record._active_payment_detail_lines()
            total = record._payment_detail_amount_total() if lines else 0.0
            record.detail_amount_total = total
            currency = record.currency_id or record.env.company.currency_id
            rounding = currency.rounding if currency else 0.01
            mismatch = bool(lines) and float_compare(
                record.amount or 0.0,
                total,
                precision_rounding=rounding,
            ) != 0
            record.detail_amount_consistency_message = (
                _(
                    "申请金额 %(amount)s 与付款申请明细合计 %(detail)s 不一致；"
                    "历史记录不会自动改数，请核对后再提交。"
                )
                % {
                    "amount": record._format_detail_amount(record.amount),
                    "detail": record._format_detail_amount(total),
                }
                if mismatch
                else False
            )

    @api.onchange("outflow_line_ids")
    def _onchange_outflow_line_amount(self):
        warning = False
        for record in self.filtered(lambda row: row.type == "pay"):
            lines = record._active_payment_detail_lines()
            origin = record._origin if record._origin and record._origin.id else self.env[record._name]
            origin_lines = origin._active_payment_detail_lines() if origin else self.env["payment.request.line"]
            total = record._payment_detail_amount_total() if lines else 0.0
            origin_total = origin._payment_detail_amount_total() if origin_lines else 0.0
            currency = record.currency_id or record.env.company.currency_id
            rounding = currency.rounding if currency else 0.01
            authority_changed = (
                len(lines) != len(origin_lines)
                or float_compare(total, origin_total, precision_rounding=rounding) != 0
            )
            if not authority_changed:
                continue
            if lines:
                record.amount = total
                continue
            warning = {
                "title": _("已切回直接填写"),
                "message": _(
                    "已取消全部付款申请明细；最后一次明细合计保留为申请金额，"
                    "请确认金额后再继续。"
                ),
            }
        return {"warning": warning} if warning else None

    def _check_detail_amount_consistency(self):
        for record in self.filtered(lambda row: row.type == "pay"):
            business_record = record.sudo()
            lines = business_record._active_payment_detail_lines()
            if not lines:
                continue
            business_record._check_payment_detail_lines_valid()
            total = business_record._payment_detail_amount_total()
            currency = (
                business_record.currency_id
                or business_record.env.company.currency_id
            )
            rounding = currency.rounding if currency else 0.01
            if float_compare(
                business_record.amount or 0.0,
                total,
                precision_rounding=rounding,
            ) != 0:
                detailed_message = _(
                    "申请金额 %(amount)s 必须与付款申请明细合计 %(detail)s 一致；"
                    "请调整明细后再继续。"
                ) % {
                    "amount": business_record._format_detail_amount(
                        business_record.amount
                    ),
                    "detail": business_record._format_detail_amount(total),
                }
                raise ValidationError(
                    record._payment_amount_feedback_message(
                        "PAYMENT_DETAIL_AMOUNT_INCONSISTENT",
                        detailed_message,
                    )
                )

    def _check_proposed_detail_amount(self, amount):
        for record in self.filtered(lambda row: row.type == "pay"):
            if not record._active_payment_detail_lines():
                continue
            total = record._payment_detail_amount_total()
            currency = record.currency_id or record.env.company.currency_id
            rounding = currency.rounding if currency else 0.01
            if float_compare(amount or 0.0, total, precision_rounding=rounding) != 0:
                raise ValidationError(
                    _(
                        "存在付款申请明细时，申请金额由明细合计生成，"
                        "不能独立改为 %(amount)s。"
                    )
                    % {"amount": record._format_detail_amount(amount)}
                )

    def _sync_amount_from_detail_lines(self, fallback_totals=None):
        fallback_totals = fallback_totals or {}
        for record in self.filtered(lambda row: row.type == "pay"):
            lines = record._active_payment_detail_lines()
            if lines:
                total = record._payment_detail_amount_total()
            elif record.id in fallback_totals:
                total = fallback_totals[record.id]
            else:
                continue
            currency = record.currency_id or record.env.company.currency_id
            rounding = currency.rounding if currency else 0.01
            if float_compare(record.amount or 0.0, total, precision_rounding=rounding) == 0:
                continue
            record.with_context(
                _sc_detail_amount_sync_token=_DETAIL_AMOUNT_SYNC_TOKEN,
            ).write({"amount": total})

    @api.depends(
        "legacy_document_state",
        "state",
        "project_id",
        "partner_id",
        "actual_payee_unit",
        "payer_unit",
        "amount",
        "cost_category_name",
        "note",
        "settlement_id",
        "line_settlement_summary",
        "legacy_relation_summary",
        "material_settlement_id",
        "rental_settlement_id",
        "subcontract_settlement_id",
        "contract_id",
        "payment_account_no",
        "legacy_payment_account_no",
        "partner_bank_account",
        "accepted_amount_uppercase",
        "amount_uppercase",
        "payment_account_name",
        "legacy_payee_account_name",
        "partner_account_name",
        "payment_bank_name",
        "legacy_payee_bank_name",
        "partner_bank_name",
        "legacy_payee_account_no",
        "creator_name",
        "created_time",
        "name",
    )
    def _compute_payment_apply_formal_visible_fields(self):
        state_labels = dict(self._fields["state"].selection)
        for record in self:
            state_text = ""
            has_related = any(
                (
                    record.settlement_id,
                    record.line_settlement_summary,
                    record.material_settlement_id,
                    record.rental_settlement_id,
                    record.subcontract_settlement_id,
                    record.contract_id,
                )
            )
            record.document_status_display = state_text or state_labels.get(record.state) or ""
            record.project_name_display = record.project_id.display_name or ""
            record.payee_unit_display = record.partner_id.display_name or ""
            record.actual_payee_unit_display = record.actual_payee_unit or record.partner_id.display_name or ""
            record.payer_unit_display = record.payer_unit or ""
            record.request_amount_display = record.amount or 0.0
            record.actual_paid_amount_display = record.paid_amount_total
            record.cost_type_display = record.cost_category_name or ""
            record.note_display = record.note or ""
            record.related_document_text = "是" if has_related else "否"
            record.payment_account_no_display = record.payment_account_no or record.partner_bank_account or ""
            record.amount_uppercase_display = record.accepted_amount_uppercase or record.amount_uppercase or ""
            record.payee_account_name_display = record.payment_account_name or record.partner_account_name or ""
            record.payee_bank_name_display = record.payment_bank_name or record.partner_bank_name or ""
            record.payee_account_no_display = record.payment_account_no or record.partner_bank_account or ""
            record.source_created_by = record.creator_name or ""
            record.source_created_at = record.created_time or False

    @api.model
    def _parse_legacy_amount(self, value):
        text = str(value or "").replace(",", "").replace("￥", "").replace("¥", "").strip()
        if not text:
            return None
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            return None
        try:
            return float(match.group(0))
        except ValueError:
            return None

    @api.model
    def _strip_legacy_file_suffix(self, value):
        text = str(value or "").strip()
        if " | legacy-file-id://" in text:
            return text.split(" | legacy-file-id://", 1)[0].strip()
        return text

    @api.model
    def _context_project_id(self):
        project_id = self.env.context.get("default_project_id") or self.env.context.get("current_project_id")
        try:
            return int(project_id) if project_id else False
        except (TypeError, ValueError):
            return False

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        project_id = res.get("project_id") or self._context_project_id()
        if project_id and "project_id" in fields_list:
            res["project_id"] = project_id
        if project_id and "operation_strategy" in fields_list and not res.get("operation_strategy"):
            project = self.env["project.project"].browse(project_id).exists()
            if project:
                res["operation_strategy"] = project.operation_strategy

        # A payment request opened from an authoritative contract or
        # settlement must present the carried business facts before the first
        # save.  Related fields are computed automatically for persisted
        # records, but Odoo's default_get does not materialize them for a new
        # virtual form.  Derive the preview from the same authoritative
        # records used by create/onchange; do not duplicate values in the
        # route or ask the client to infer financial facts.
        seed = dict(res)
        for field_name in (
            "type",
            "settlement_id",
            "material_settlement_id",
            "rental_settlement_id",
            "subcontract_settlement_id",
            "contract_id",
            "partner_id",
        ):
            seed.setdefault(field_name, self.env.context.get("default_%s" % field_name))
        basis_values = self._basis_payment_request_values(seed)
        for field_name, value in basis_values.items():
            if field_name in fields_list and not res.get(field_name):
                res[field_name] = value

        settlement_id = res.get("settlement_id") or seed.get("settlement_id")
        settlement = self.env["sc.settlement.order"].browse(settlement_id).exists() if settlement_id else False
        contract_id = res.get("contract_id") or basis_values.get("contract_id") or seed.get("contract_id")
        contract = self.env["construction.contract"].browse(contract_id).exists() if contract_id else False
        # The effective view has already selected its readable fields. Access
        # each related source only when its payment-form field was requested.
        preview_fields = (
            "contract_currency_id",
            "contract_payment_terms",
            "contract_change_amount",
            "contract_final_amount",
            "contract_settlement_amount",
            "contract_invoice_amount",
            "contract_paid_amount",
            "contract_unpaid_amount",
            "settlement_currency_id",
            "settlement_amount_total",
            "settlement_period_start",
            "settlement_period_end",
            "settlement_submitted_amount",
            "settlement_approved_amount",
            "settlement_deduction_amount",
            "settlement_paid_amount",
            "settlement_remaining_amount",
            "settlement_amount_payable",
        )
        sources = {"contract_id": contract, "settlement_id": settlement}
        requested = set(fields_list)
        for name in preview_fields:
            if name not in requested:
                continue
            field = self._fields[name]
            relation, source_field = field.related.split(".")
            source = sources[relation]
            if source:
                value = source[source_field]
                res[name] = value.id if field.type == "many2one" else value
        return res

    def _message_post_non_blocking(self, body):
        for rec in self:
            try:
                rec.message_post(body=body)
            except Exception as exc:
                _logger.warning(
                    "Skip payment.request chatter message for %s: %s",
                    rec.display_name,
                    exc,
                )

    @api.model
    def _partner_payment_defaults(self, partner, request_type="pay"):
        if not partner:
            return {}
        vals = {}
        if request_type == "pay":
            vals.update(
                {
                    "actual_payee_unit": partner.display_name or partner.name or "",
                    "payment_account_name": partner.sc_account_name or "",
                    "payment_bank_name": partner.sc_bank_name or "",
                    "payment_account_no": partner.sc_bank_account or "",
                }
            )
        elif request_type == "receive":
            vals["payer_unit"] = partner.display_name or partner.name or ""
        return {key: value for key, value in vals.items() if value}

    @api.depends(
        "type",
        "payment_account_name",
        "payment_bank_name",
        "payment_account_no",
        "partner_account_name",
        "partner_bank_name",
        "partner_bank_account",
    )
    def _compute_payee_account_completeness(self):
        for record in self:
            if record.type != "pay":
                record.payee_account_completeness = "complete"
                continue
            values = (
                record.payment_account_name or record.partner_account_name,
                record.payment_bank_name or record.partner_bank_name,
                record.payment_account_no or record.partner_bank_account,
            )
            record.payee_account_completeness = "complete" if all(values) else "incomplete"

    @api.depends(
        "type",
        "state",
        "contract_id",
        "settlement_id",
        "material_settlement_id",
        "rental_settlement_id",
        "subcontract_settlement_id",
        "outflow_line_ids.settlement_id",
        "payment_account_name",
        "payment_bank_name",
        "payment_account_no",
        "partner_account_name",
        "partner_bank_name",
        "partner_bank_account",
        "payee_account_completeness",
        "reject_reason",
    )
    def _compute_payment_blocking_reason_display(self):
        labels = (("户名", "payment_account_name", "partner_account_name"),
                  ("开户行", "payment_bank_name", "partner_bank_name"),
                  ("账号", "payment_account_no", "partner_bank_account"))
        for record in self:
            if record.state == "rejected":
                record.payment_blocking_reason_display = _(
                    "审批已驳回：%s。请修正业务事实后重新提交审批。"
                ) % (record.reject_reason or _("未提供原因"))
                continue
            if record.type != "pay":
                record.payment_blocking_reason_display = _("无业务阻断")
                continue
            blockers = []
            if not record._has_payment_basis():
                blockers.append(_("缺少合同或结算依据"))
            missing = [
                label
                for label, snapshot_field, partner_field in labels
                if not (record[snapshot_field] or record[partner_field])
            ]
            if missing:
                blockers.append(_("缺少%s") % "、".join(missing))
            if not blockers:
                record.payment_blocking_reason_display = _("无业务阻断")
                continue
            repair_hint = (
                _("请补充关联合同或已审批结算单，并维护完整收款账户后再办理付款登记。")
                if len(blockers) > 1
                else (
                    _("请补充关联合同或已审批结算单后再办理付款登记。")
                    if not record._has_payment_basis()
                    else _("请维护往来单位默认结算账户，或在草稿申请中补全。")
                )
            )
            record.payment_blocking_reason_display = _("阻断付款执行：%s。%s") % (
                "；".join(blockers),
                repair_hint,
            )

    @api.depends(
        "state",
        "type",
        "payment_account_name",
        "payment_bank_name",
        "payment_account_no",
        "partner_account_name",
        "partner_bank_name",
        "partner_bank_account",
        "payment_execution_ids.state",
        "payment_execution_ids.active",
        "is_fully_paid",
    )
    def _compute_payment_handling_summary(self):
        execution_state_labels = dict(self.env["sc.payment.execution"]._fields["state"].selection)
        for record in self:
            snapshot_values = (
                record.payment_account_name,
                record.payment_bank_name,
                record.payment_account_no,
            )
            partner_values = (
                record.partner_account_name,
                record.partner_bank_name,
                record.partner_bank_account,
            )
            uses_snapshot = any(snapshot_values)
            uses_partner_fallback = any(
                not snapshot_value and partner_value
                for snapshot_value, partner_value in zip(snapshot_values, partner_values)
            )
            if uses_snapshot and uses_partner_fallback:
                record.payee_account_source_display = _(
                    "本次申请快照（部分沿用往来单位默认账户）"
                )
            elif uses_snapshot:
                record.payee_account_source_display = _("本次申请账户快照")
            elif any(partner_values):
                record.payee_account_source_display = _("往来单位默认结算账户")
            else:
                record.payee_account_source_display = False

            execution_history = record.payment_execution_ids.filtered(
                lambda execution: execution.active and execution.state != "cancel"
            ).sorted(
                key=lambda row: row.id,
                reverse=True,
            )
            open_executions = execution_history.filtered(
                lambda execution: execution.state in ("draft", "confirmed")
            )
            record.has_active_payment_execution = bool(open_executions)
            if open_executions:
                latest = open_executions[0]
                record.payment_execution_status_display = _("办理中：%s") % execution_state_labels.get(
                    latest.state,
                    latest.state,
                )
            elif execution_history:
                latest = execution_history[0]
                latest_state = execution_state_labels.get(latest.state, latest.state)
                record.payment_execution_status_display = (
                    _("已足额付款；最近登记：%s") % latest_state
                    if record.is_fully_paid
                    else _("历史登记：%s；当前无办理中付款登记") % latest_state
                )
            else:
                cancelled = record.payment_execution_ids.filtered(
                    lambda execution: execution.active and execution.state == "cancel"
                )
                record.payment_execution_status_display = (
                    _("最近付款登记已取消或冲销，尚无有效付款登记")
                    if cancelled
                    else _("尚未生成")
                )

    @api.depends(
        "state",
        "type",
        "contract_id",
        "settlement_id",
        "material_settlement_id",
        "rental_settlement_id",
        "subcontract_settlement_id",
        "outflow_line_ids.settlement_id",
        "payee_account_completeness",
        "payment_execution_ids.state",
        "payment_execution_ids.active",
        "is_fully_paid",
    )
    def _compute_legal_next_action_display(self):
        user = self.env.user
        can_submit = user.has_group("smart_construction_core.group_sc_cap_finance_user") or user.has_group(
            "smart_construction_core.group_sc_cap_business_initiator"
        )
        can_manage = user.has_group("smart_construction_core.group_sc_cap_finance_manager")
        has_generic_approval = can_manage or user.has_group(
            "smart_construction_core.group_sc_cap_executive_approver"
        )
        for record in self:
            can_approve = has_generic_approval or bool(record.can_review)
            executions = record.payment_execution_ids.filtered(
                lambda execution: execution.active and execution.state in ("draft", "confirmed")
            ).sorted(
                key=lambda row: row.id,
                reverse=True,
            )
            if record.state == "draft":
                record.legal_next_action_display = _("提交审批") if can_submit else _("等待有提交能力的人员办理")
            elif record.state == "rejected":
                record.legal_next_action_display = _("重新提交审批") if can_submit else _("等待经办人修正后重新提交")
            elif record.state == "submit":
                record.legal_next_action_display = _("审批处理") if can_approve else _("等待审批")
            elif record.state == "approved" and executions:
                record.legal_next_action_display = _("查看付款登记")
            elif record.state == "approved" and record.type == "pay" and record.is_fully_paid:
                record.legal_next_action_display = _("已足额付款")
            elif record.state == "approved" and record.type == "pay" and not record._has_payment_basis():
                record.legal_next_action_display = _("补充合同或结算依据")
            elif record.state == "approved" and record.type == "pay" and record.payee_account_completeness != "complete":
                record.legal_next_action_display = _("补全收款账户")
            elif record.state == "approved" and record.type == "pay":
                record.legal_next_action_display = _("生成付款登记") if user.has_group("smart_construction_core.group_sc_cap_finance_user") else _("等待财务办理")
            elif record.state == "approved":
                record.legal_next_action_display = _("确认办结") if can_manage else _("等待财务确认")
            elif record.state == "done":
                record.legal_next_action_display = _("已办结")
            elif record.state == "cancel":
                record.legal_next_action_display = _("已取消")
            else:
                record.legal_next_action_display = _("等待办理")

    @api.model
    def _basis_payment_request_values(self, vals):
        values = {}
        request_type = vals.get("type") or self.env.context.get("default_type") or "pay"
        settlement = self.env["sc.settlement.order"].browse(vals.get("settlement_id")).exists() if vals.get("settlement_id") else False
        material_settlement = (
            self.env["sc.material.settlement"].browse(vals.get("material_settlement_id")).exists()
            if vals.get("material_settlement_id")
            else False
        )
        rental_settlement = (
            self.env["sc.material.rental.settlement"].browse(vals.get("rental_settlement_id")).exists()
            if vals.get("rental_settlement_id") else False
        )
        subcontract_settlement = (
            self.env["sc.subcontract.settlement"].browse(vals.get("subcontract_settlement_id")).exists()
            if vals.get("subcontract_settlement_id") else False
        )
        contract = self.env["construction.contract"].browse(vals.get("contract_id")).exists() if vals.get("contract_id") else False
        partner = self.env["res.partner"].browse(vals.get("partner_id")).exists() if vals.get("partner_id") else False

        if settlement:
            values.update(
                {
                    "project_id": settlement.project_id.id,
                    "contract_id": settlement.contract_id.id,
                    "partner_id": (settlement.settlement_unit_id or settlement.partner_id).id,
                    "amount": settlement.amount_payable or settlement.remaining_amount or settlement.settlement_amount or settlement.amount_total,
                    "currency_id": settlement.currency_id.id,
                }
            )
            partner = settlement.settlement_unit_id or settlement.partner_id or partner
        elif material_settlement:
            values.update(
                {
                    "project_id": material_settlement.project_id.id,
                    "partner_id": material_settlement.supplier_id.id,
                    "amount": material_settlement.payment_remaining_amount or material_settlement.amount_total,
                    "currency_id": material_settlement.currency_id.id,
                }
            )
            partner = material_settlement.supplier_id or partner
        elif rental_settlement:
            values.update({
                "project_id": rental_settlement.project_id.id,
                "contract_id": rental_settlement.contract_id.id,
                "partner_id": rental_settlement.supplier_id.id,
                "currency_id": rental_settlement.currency_id.id,
                "amount": rental_settlement._payment_unreserved_amount(),
            })
            partner = rental_settlement.supplier_id
        elif subcontract_settlement:
            values.update({
                "project_id": subcontract_settlement.project_id.id,
                "contract_id": subcontract_settlement.contract_id.id,
                "partner_id": subcontract_settlement.subcontractor_id.id,
                "currency_id": subcontract_settlement.currency_id.id,
                "amount": subcontract_settlement._payment_unreserved_amount(),
            })
            partner = subcontract_settlement.subcontractor_id
        elif contract:
            values.update(
                {
                    "project_id": contract.project_id.id,
                    "partner_id": contract.partner_id.id,
                    "currency_id": contract.currency_id.id,
                }
            )
            partner = contract.partner_id or partner

        if partner:
            values.update(self._partner_payment_defaults(partner, request_type=request_type))
        return {key: value for key, value in values.items() if value not in (False, None, "") or ((rental_settlement or subcontract_settlement) and key == "amount")}

    def _apply_payment_request_basis_values(self, values, *, only_empty=False):
        for field_name, value in values.items():
            if field_name not in self._fields:
                continue
            if only_empty and self[field_name]:
                continue
            setattr(self, field_name, value)

    @api.onchange("settlement_id", "material_settlement_id", "rental_settlement_id", "subcontract_settlement_id", "contract_id", "partner_id", "type")
    def _onchange_payment_request_basis(self):
        for record in self:
            vals = {
                "type": record.type,
                "settlement_id": record.settlement_id.id,
                "material_settlement_id": record.material_settlement_id.id,
                "rental_settlement_id": record.rental_settlement_id.id,
                "subcontract_settlement_id": record.subcontract_settlement_id.id,
                "contract_id": record.contract_id.id,
                "partner_id": record.partner_id.id,
            }
            record._apply_payment_request_basis_values(
                record._basis_payment_request_values(vals),
                only_empty=True,
            )

    def action_create_payment_execution(self):
        self.ensure_one()
        # R10-v2: overpay UX guard lives on the action layer only. The shared
        # readiness helper must stay usable for authorised ledger/execution
        # writes (e.g. reversal anchors on fully paid requests).
        for record in self:
            if record.is_fully_paid:
                raise UserError(_("付款申请已足额付款，不能继续生成付款登记。"))
        self._assert_payment_execution_ready(require_authorized_actor=True)
        action = self.env.ref(
            "smart_construction_core.action_sc_payment_execution_actual_outflow"
        ).read()[0]
        menu_xmlid = "smart_construction_core.menu_sc_payment_execution"
        action["menu_id"] = self.env.ref(menu_xmlid).id
        action["menu_xmlid"] = menu_xmlid
        action["name"] = _("新建付款登记")
        action["view_mode"] = "form"
        action["views"] = [(False, "form")]
        # This is a continuation of the approved request, not a detour to the
        # payment execution ledger.  Make the create-form destination explicit
        # so every client consumes the same authoritative handling step.
        action["target"] = "new"
        continuation_context = dict(self.env.context or {})
        action["context"] = {
            **continuation_context,
            "default_payment_request_id": self.id,
            "default_payment_request_id_label": self.display_name,
            "default_source_kind": "actual_outflow",
            "default_payment_family": "往来单位付款",
            "default_project_id": self.project_id.id,
            "default_project_id_label": self.project_id.display_name,
            "default_partner_id": self.partner_id.id,
            "default_partner_id_label": self.partner_id.display_name,
            "default_contract_id": self.contract_id.id,
            "default_contract_id_label": self.contract_id.display_name,
            "default_document_no": self.name,
            "default_planned_amount": self.amount or 0.0,
            "default_paid_amount": self.unpaid_amount or self.amount or 0.0,
            "default_currency_id": self.currency_id.id,
            "default_receipt_account_name": self.payment_account_name or self.partner_account_name,
            "default_receipt_bank_name": self.payment_bank_name or self.partner_bank_name,
            "default_receipt_account_no": self.payment_account_no or self.partner_bank_account,
            "default_payment_account_name": self.payer_unit or self.legacy_payment_account_name,
            "default_payment_account_no": self.legacy_payment_account_no,
            "default_note": self.note,
        }
        return action

    def action_view_payment_execution(self):
        """Open the existing execution continuation for this request."""
        self.ensure_one()
        if not self.env.user.has_group(
            "smart_construction_core.group_sc_cap_finance_user"
        ):
            raise UserError(_("你没有查看付款登记续接页的财务办理权限。"))
        executions = self.payment_execution_ids.filtered(
            lambda execution: execution.active and execution.state != "cancel"
        ).sorted(key=lambda execution: execution.id, reverse=True)
        if not executions:
            raise UserError(_("该付款申请尚未生成有效的付款登记。"))
        action = self.env.ref(
            "smart_construction_core.action_sc_payment_execution_actual_outflow"
        ).read()[0]
        menu_xmlid = "smart_construction_core.menu_sc_payment_execution"
        action.update(
            {
                "menu_id": self.env.ref(menu_xmlid).id,
                "menu_xmlid": menu_xmlid,
                "name": _("查看付款登记"),
                "view_mode": "form",
                "views": [(False, "form")],
                "res_id": executions[0].id,
                "target": "current",
            }
        )
        return action

    def _assert_payment_execution_ready(self, *, require_authorized_actor=False):
        """Fail closed before a payment request can anchor an execution record."""
        self._assert_unambiguous_posted_payment_history()
        self._check_rental_settlement_remaining_amount()
        self._check_subcontract_settlement_remaining_amount()
        for record in self:
            if record.type != "pay":
                raise UserError(_("只有付款申请可以生成付款登记。"))
            if record.state != "approved":
                raise UserError(_("付款申请必须处于已批准状态才能生成付款登记。"))
            if not record._has_payment_basis():
                raise UserError(_("请先补充关联合同或已审批结算单后再生成付款登记。"))
            if record.payee_account_completeness != "complete":
                raise UserError(_("收款户名、开户行和账号必须完整后才能生成付款登记。"))
            if require_authorized_actor and not self.env.user.has_group(
                "smart_construction_core.group_sc_cap_finance_user"
            ):
                raise UserError(_("你没有生成付款登记的财务办理权限。"))
        return True

    def unlink(self):
        locked = self.filtered(lambda rec: rec.state not in ("draft", "cancel"))
        if locked:
            raise UserError("仅草稿或已取消的付款申请允许删除。")
        ledger_count = self.env["payment.ledger"].sudo().search_count(
            [("payment_request_id", "in", self.ids)]
        )
        if ledger_count:
            raise UserError(_("存在有效或已冲销付款台账的申请不得删除，必须保留财务追溯链。"))
        self._sc_raise_delete_blockers(action_label="删除付款申请")
        return super().unlink()

    def _get_active_funding_baseline(self, project, evaluation_cache=None):
        cache = evaluation_cache if isinstance(evaluation_cache, dict) else None
        cache_key = ("active_funding_baseline", int(project.id or 0))
        baseline = cache.get(cache_key) if cache is not None else None
        if baseline is None:
            baseline = self.env["project.funding.baseline"].sudo().search(
                [
                    ("project_id", "=", project.id),
                    ("state", "=", "active"),
                    ("normalization_state", "=", "normalized"),
                ],
                limit=2,
            )
            if cache is not None:
                cache[cache_key] = baseline
        if len(baseline) != 1:
            raise_guard(
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                f"项目[{project.display_name}]",
                "提交付款申请",
                reasons=["项目必须且只能有一个生效中的资金基准"],
                hints=["请先修正项目资金基准后再提交付款申请"],
            )
        return baseline

    def _resolve_funding_baseline_binding(self, evaluation_cache=None):
        self.ensure_one()
        if self.type != "pay":
            return self.env["project.funding.baseline"]
        baseline = self.funding_baseline_id or self._get_active_funding_baseline(
            self.project_id, evaluation_cache=evaluation_cache
        )
        if baseline.normalization_state != "normalized":
            raise_guard(
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                f"项目[{self.project_id.display_name}]",
                "提交付款申请",
                reasons=["资金基线版本或控制期尚未标准化"],
                hints=["请由财务经理创建并生效标准化修订版本"],
            )
        request_date = self.date_request or fields.Date.context_today(self)
        if not baseline.period_start or not baseline.period_end or not (
            baseline.period_start <= request_date <= baseline.period_end
        ):
            raise_guard(
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                f"项目[{self.project_id.display_name}]",
                "提交付款申请",
                reasons=["付款申请日期不在资金基线控制期内"],
                hints=["请核对申请日期或创建正确控制期的资金基线版本"],
            )
        mismatches = []
        if baseline.project_id.id != self.project_id.id:
            mismatches.append("项目不一致")
        if baseline.company_id.id != self.project_id.company_id.id:
            mismatches.append("公司不一致")
        if baseline.currency_id.id != self.currency_id.id:
            mismatches.append("币种不一致")
        if mismatches:
            raise_guard(
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                f"项目[{self.project_id.display_name}]",
                "提交付款申请",
                reasons=mismatches,
            )
        return baseline

    def _optional_funding_baseline_binding(self):
        """Bind when an authority exists; preserve the governed advisory-only mode."""
        self.ensure_one()
        candidates = self.env["project.funding.baseline"].sudo().search([
            ("project_id", "=", self.project_id.id),
            ("state", "=", "active"),
            ("normalization_state", "=", "normalized"),
        ], limit=2)
        force_binding = any(
            self._payment_force_block_enabled(code)
            for code in (
                "P0_PAYMENT_FUNDING_NOT_READY",
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                "P0_PAYMENT_FUNDING_CAP_EXCEEDED",
            )
        )
        if not candidates and not force_binding:
            return self.env["project.funding.baseline"]
        return self._resolve_funding_baseline_binding()

    def _get_reserved_amount(
        self, project, exclude_ids=None, evaluation_cache=None, baseline=None
    ):
        if baseline and baseline.normalization_state == "normalized":
            excluded = sorted(
                {int(item) for item in (exclude_ids or []) if int(item or 0) > 0}
            )
            cache = evaluation_cache if isinstance(evaluation_cache, dict) else None
            cache_excluded = tuple(excluded)
            if (
                excluded == self.ids
                and all(record.state in ("draft", "rejected", "cancel") for record in self)
            ):
                cache_excluded = ()
            cache_key = (
                "baseline_reserved_amount",
                baseline.id,
                cache_excluded,
            )
            if cache is not None and cache_key in cache:
                return cache[cache_key]
            self.env.cr.execute(
                """
                WITH scoped_requests AS (
                    SELECT id, state, amount
                      FROM payment_request
                     WHERE type = 'pay'
                       AND funding_baseline_id = %s
                       AND NOT (id = ANY(%s))
                ), posted AS (
                    SELECT ledger.payment_request_id, SUM(ledger.amount) AS amount
                      FROM payment_ledger AS ledger
                      JOIN scoped_requests AS request
                        ON request.id = ledger.payment_request_id
                      JOIN payment_request AS authority_request
                        ON authority_request.id = ledger.payment_request_id
                      JOIN project_project AS authority_project
                        ON authority_project.id = authority_request.project_id
                     WHERE ledger.state = 'posted'
                       AND ledger.normalization_state IN ('normalized', 'legacy_observed_identity')
                       AND ledger.project_id = authority_request.project_id
                       AND ledger.company_id = authority_project.company_id
                       AND ledger.partner_id = authority_request.partner_id
                       AND ledger.currency_id = authority_request.currency_id
                       AND ledger.operation_strategy = authority_project.operation_strategy
                     GROUP BY ledger.payment_request_id
                )
                SELECT COALESCE(SUM(COALESCE(posted.amount, 0)), 0)
                     + COALESCE(SUM(
                           CASE WHEN request.state IN ('submit', 'approve', 'approved')
                                THEN GREATEST(request.amount - COALESCE(posted.amount, 0), 0)
                                ELSE 0 END
                       ), 0)
                  FROM scoped_requests AS request
                  LEFT JOIN posted ON posted.payment_request_id = request.id
                """,
                [baseline.id, excluded],
            )
            reserved = self.env.cr.fetchone()[0] or 0.0
            if cache is not None:
                cache[cache_key] = reserved
            return reserved
        domain = [
            ("project_id", "=", project.id),
            ("type", "=", "pay"),
            ("state", "in", ["submit", "approve", "approved"]),
        ]
        cache = evaluation_cache if isinstance(evaluation_cache, dict) else None
        excluded = {int(item) for item in (exclude_ids or []) if int(item or 0) > 0}
        current_ids = {int(item) for item in self.ids if int(item or 0) > 0}
        can_subtract_current = bool(cache is not None and len(self) == 1 and excluded == current_ids)
        if can_subtract_current:
            cache_key = ("reserved_amount", int(project.id or 0))
            if cache_key not in cache:
                data = self.sudo().read_group(domain, ["amount:sum"], [])
                cache[cache_key] = data[0].get("amount_sum", data[0].get("amount", 0.0)) if data else 0.0
            reserved = cache[cache_key]
            current_is_reserved = (
                self.project_id.id == project.id
                and self.type == "pay"
                and self.state in ("submit", "approve", "approved")
            )
            excluded_amount = (self.amount or 0.0) if current_is_reserved else 0.0
            return max(0.0, (reserved or 0.0) - excluded_amount)
        if exclude_ids:
            domain.append(("id", "not in", exclude_ids))
        data = self.sudo().read_group(domain, ["amount:sum"], [])
        return data[0].get("amount_sum", data[0].get("amount", 0.0)) if data else 0.0

    def _check_project_funding_gate(self, project, amount, exclude_ids=None, evaluation_cache=None):
        if not project or not project.is_funding_ready():
            raise_guard(
                "P0_PAYMENT_FUNDING_NOT_READY",
                f"项目[{project.display_name if project else '-'}]",
                "提交付款申请",
                reasons=["项目未满足资金承载条件"],
                hints=["请先完成项目资金承载设置后再提交付款申请"],
            )
        baseline = (
            self.funding_baseline_id
            if len(self) == 1 and self.funding_baseline_id
            else self._get_active_funding_baseline(project, evaluation_cache=evaluation_cache)
        )
        cap = baseline.total_amount or 0.0
        if cap <= 0.0:
            raise_guard(
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                f"项目[{project.display_name}]",
                "提交付款申请",
                reasons=["项目资金基准上限必须大于 0"],
                hints=["请先修正项目资金基准后再提交付款申请"],
            )
        if (amount or 0.0) <= 0.0:
            raise UserError("申请金额必须大于 0。")
        used = self._get_reserved_amount(
            project,
            exclude_ids=exclude_ids,
            evaluation_cache=evaluation_cache,
            baseline=baseline,
        )
        rounding = project.company_currency_id.rounding if project.company_currency_id else 0.01
        if float_compare((used or 0.0) + (amount or 0.0), cap, precision_rounding=rounding) == 1:
            raise_guard(
                "P0_PAYMENT_FUNDING_CAP_EXCEEDED",
                f"项目[{project.display_name}]",
                "提交付款申请",
                reasons=self._payment_amount_feedback_items(
                    "P0_PAYMENT_FUNDING_CAP_EXCEEDED",
                    [
                        _("付款申请金额累计超出资金基准上限"),
                        _("已提交/审批金额：%(used)s") % {"used": used},
                        _("本次申请：%(amount)s") % {"amount": amount},
                        _("资金上限：%(cap)s") % {"cap": cap},
                    ],
                ),
                hints=["请调整付款金额或项目资金基准后再提交付款申请"],
            )

    def _enforce_funding_gate(self, vals=None):
        if self.env.context.get("payment_soft_gate") and not (
            self._payment_force_block_enabled("P0_PAYMENT_FUNDING_NOT_READY")
            or self._payment_force_block_enabled("P0_PAYMENT_FUNDING_BASELINE_INVALID")
            or self._payment_force_block_enabled("P0_PAYMENT_FUNDING_CAP_EXCEEDED")
        ):
            return
        vals = vals or {}
        for rec in self:
            req_type = vals.get("type", rec.type)
            project_id = vals.get("project_id", rec.project_id.id)
            project = self.env["project.project"].browse(project_id) if project_id else rec.project_id
            amount = vals.get("amount", rec.amount)
            state = vals.get("state", rec.state)
            if req_type == "pay" and state in ("submit", "approve", "approved"):
                self._check_project_funding_gate(project, amount, exclude_ids=rec.ids)

    def _lock_funding_submission_scope(self):
        """Serialize funding reservation and authority selection per project."""
        request_ids = sorted(set(self.ids))
        if request_ids:
            self.env.cr.execute(
                "SELECT id FROM payment_request WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                [request_ids],
            )
        self.invalidate_recordset([
            "state", "type", "project_id", "amount", "date_request",
            "currency_id", "funding_baseline_id",
        ])
        project_ids = sorted(set(
            self.filtered(lambda row: row.type == "pay").mapped("project_id").ids
        ))
        if project_ids:
            self.env.cr.execute(
                "SELECT id FROM project_project WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                [project_ids],
            )
            self.env.cr.execute(
                "UPDATE project_project "
                "SET funding_reservation_revision = "
                "COALESCE(funding_reservation_revision, 0) + 1 "
                "WHERE id = ANY(%s)",
                [project_ids],
            )

    def _lock_settlement_submission_scope(self):
        """Serialize payment submission with settlement cancellation."""
        settlement_ids = sorted(set(
            self.mapped("settlement_id").ids
            + self.mapped("outflow_line_ids.settlement_id").ids
            + self.mapped("outflow_line_ids.settlement_line_id.settlement_id").ids
        ))
        if not settlement_ids:
            return self.env["sc.settlement.order"]
        self.env.cr.execute(
            "SELECT id FROM sc_settlement_order "
            "WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
            [settlement_ids],
        )
        settlements = self.env["sc.settlement.order"].browse(settlement_ids)
        settlements.invalidate_recordset(["state"])
        return settlements

    def _enforce_batch_funding_submit_gate(self, evaluation_cache=None):
        if self.env.context.get("payment_soft_gate") and not any(
            self._payment_force_block_enabled(code)
            for code in (
                "P0_PAYMENT_FUNDING_NOT_READY",
                "P0_PAYMENT_FUNDING_BASELINE_INVALID",
                "P0_PAYMENT_FUNDING_CAP_EXCEEDED",
            )
        ):
            return
        business_self = self.sudo()
        payments = business_self.filtered(lambda record: record.type == "pay")
        groups = {}
        evaluation_cache = (
            evaluation_cache if isinstance(evaluation_cache, dict) else {}
        )
        for record in payments:
            baseline = record._resolve_funding_baseline_binding(
                evaluation_cache=evaluation_cache
            )
            key = (record.project_id.id, baseline.id)
            groups[key] = groups.get(key, self.env["payment.request"]) | record
        for records in groups.values():
            project = records[:1].project_id
            total = sum(records.mapped("amount"))
            records[:1]._check_project_funding_gate(
                project,
                total,
                exclude_ids=records.ids,
                evaluation_cache=evaluation_cache,
            )

    def _check_project_lifecycle(self, project, target_state):
        if not project:
            return
        if target_state in ("submit", "approve", "approved", "done"):
            if project.lifecycle_state in ("warranty", "closed"):
                raise_guard(
                    "P0_PROJECT_TERMINAL_BLOCKED",
                    f"项目[{project.display_name}]",
                    "提交/审批付款申请",
                    reasons=[f"当前项目状态为 {project.lifecycle_state}"],
                    hints=["请先调整项目状态或完成保修/关闭流程"],
                )

    def _check_settlement_state(self, settlement):
        if not settlement:
            return
        if settlement.state not in ("approve", "done"):
            raise_guard(
                "P0_PAYMENT_SETTLEMENT_NOT_READY",
                f"结算单[{settlement.display_name}]",
                "提交/审批付款申请",
                reasons=[f"结算单状态为 {settlement.state}"],
                hints=["请先完成结算单审批后再提交付款申请"],
            )

    @api.model_create_multi
    def create(self, vals_list):
        claim_fields = {"terminal_cash_source_model", "terminal_cash_source_res_id"}
        claim_authority = (
            self.env.context.get("_sc_terminal_cash_source_claim_token")
            is _TERMINAL_CASH_SOURCE_CLAIM_TOKEN
        )
        if not claim_authority and any(claim_fields.intersection(vals) for vals in vals_list):
            raise AccessError(_("付款/收款申请的终态现金来源只能由事实权威服务绑定。"))
        # 与同族财务单据一致：终态只能由正式审批与办理动作产生，受管历史导入除外。
        if not self.env.context.get("sc_tenant_payload_import"):
            for values in vals_list:
                if values.get("state", self.env.context.get("default_state", "draft")) != "draft":
                    raise UserError(_("单据必须从草稿通过正式审批和业务动作流转。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            project_id = self._context_project_id()
            if project_id:
                vals.setdefault("project_id", project_id)
            resolved_project_id = vals.get("project_id")
            if resolved_project_id and not vals.get("currency_id"):
                project = self.env["project.project"].browse(resolved_project_id)
                vals["currency_id"] = (
                    project.company_id.currency_id or self.env.company.currency_id
                ).id
            for field_name, value in self._basis_payment_request_values(vals).items():
                vals.setdefault(field_name, value)
            if not vals.get("name") or vals.get("name") == "New":
                vals["name"] = seq.next_by_code("payment.request") or _("Payment Request")
        records = super().create(vals_list)
        audited_history_import = bool(
            self.env.context.get("sc_tenant_payload_import")
        )
        if audited_history_import:
            self.env["sc.tenant.payload.adapter"].assert_import_operator()
        if not audited_history_import:
            records.filtered(
                lambda r: r.type == "pay" and r.state in ("submit", "approve", "approved")
            )._enforce_funding_gate()
        records._check_detail_amount_consistency()
        return records

    def _assert_rental_attribution_unchanged(self, vals):
        if "rental_settlement_id" not in vals:
            return
        # Financial history, including cancelled executions and reversed
        # ledgers, keeps its original obligation identity permanently.
        for request in self.sudo().with_context(active_test=False):
            current_id = request.rental_settlement_id.id or False
            if (vals["rental_settlement_id"] or False) == current_id:
                continue
            if request.ledger_line_ids or request.payment_execution_ids:
                raise UserError(_("付款申请已产生付款登记或台账历史，不可新增、更换或清除租赁结算归属。"))

    def _assert_subcontract_attribution_unchanged(self, vals):
        if "subcontract_settlement_id" not in vals:
            return
        # Financial history, including cancelled executions and reversed
        # ledgers, keeps its original obligation identity permanently.
        for request in self.sudo().with_context(active_test=False):
            current_id = request.subcontract_settlement_id.id or False
            if (vals["subcontract_settlement_id"] or False) == current_id:
                continue
            if request.ledger_line_ids or request.payment_execution_ids:
                raise UserError(_("付款申请已产生付款登记或台账历史，不可新增、更换或清除分包结算归属。"))

    def _payment_business_facts_editable(self):
        return all(record.state in ("draft", "rejected", "cancel") for record in self)

    def _sc_attachment_parent_write_allowed(self, fields):
        return not self._business_fact_fields.intersection(fields) or self._payment_business_facts_editable()

    @check_role_scope_after_write("company_id", "project_id")
    def write(self, vals):
        self._assert_rental_attribution_unchanged(vals)
        self._assert_subcontract_attribution_unchanged(vals)
        claim_fields = {"terminal_cash_source_model", "terminal_cash_source_res_id"}
        claim_authority = (
            self.env.context.get("_sc_terminal_cash_source_claim_token")
            is _TERMINAL_CASH_SOURCE_CLAIM_TOKEN
        )
        if claim_fields.intersection(vals) and not claim_authority:
            raise AccessError(_("付款/收款申请的终态现金来源只能由事实权威服务绑定。"))
        if claim_authority:
            for rec in self:
                claimed_model = rec.terminal_cash_source_model
                claimed_res_id = rec.terminal_cash_source_res_id or 0
                target_model = vals.get("terminal_cash_source_model", claimed_model)
                target_res_id = vals.get("terminal_cash_source_res_id", claimed_res_id) or 0
                if claimed_model and target_model != claimed_model:
                    raise AccessError(_("终态现金来源模型一经认领不可变更。"))
                if claimed_res_id > 0 and target_res_id != claimed_res_id:
                    raise AccessError(_("终态现金来源记录一经绑定不可变更。"))
        changed_business_facts = self._business_fact_fields.intersection(vals)
        if "funding_baseline_id" in vals and self.env.context.get(
            "_sc_funding_baseline_binding_token"
        ) is not _FUNDING_BINDING_TOKEN:
            raise AccessError(_("付款申请的资金基线快照只能在首次提交时绑定。"))
        if "funding_baseline_id" in vals and self.filtered("funding_baseline_id"):
            raise AccessError(_("付款申请的资金基线快照一经绑定不可变更。"))
        detail_sync_authorized = (
            self.env.context.get("_sc_detail_amount_sync_token") is _DETAIL_AMOUNT_SYNC_TOKEN
        )
        if "amount" in vals and "outflow_line_ids" not in vals and not detail_sync_authorized:
            self._check_proposed_detail_amount(vals.get("amount"))
        if vals.get("state") in ("submit", "approve", "approved", "done"):
            self._check_detail_amount_consistency()
        if (changed_business_facts and not self._payment_business_facts_editable()
                and not self.env.context.get("allow_payment_business_fact_write")):
            raise UserError(
                _("付款/收款申请进入审批后，项目、依据、对象、金额和账户等业务事实不可直接修改；请取消后重新发起。")
            )
        if "state" in vals and not self.env.context.get("allow_transition"):
            sample = self[:1]
            raise_guard(
                "PAYMENT_GUARD_DIRECT_STATE_WRITE",
                f"付款申请[{sample.display_name if sample else ''}]",
                "状态变更",
                reasons=["state change must use transition methods"],
            )
        if vals.get("state") == "done":
            self._check_can_done()
        if "state" in vals:
            self._check_approval_state_transition(vals["state"])
        res = super().write(vals)
        if {"type", "project_id", "company_id"}.intersection(vals) and self.env.user.has_group(
            "smart_construction_core.group_sc_cap_project_manager"
        ):
            self.check_access_rule("write")
        if (
            "amount" in vals
            and not detail_sync_authorized
        ):
            self._check_detail_amount_consistency()
        if any(key in vals for key in ("state", "type", "project_id", "amount")):
            self._enforce_funding_gate(vals)
        return res

    def _check_approval_state_transition(self, target_state):
        for rec in self:
            ScStateMachine.assert_transition(self._name, rec.state, target_state, rec.display_name)
        automatic_approval = self.env.context.get("_sc_automatic_approval_token") is _AUTOMATIC_APPROVAL_TOKEN
        if target_state in ("approved", "done"):
            for rec in self:
                # Existing approved/done states already carry the approval outcome.
                # A later policy edit cannot invalidate that outcome or approve an
                # in-flight request. A boolean callback context is not authority.
                if (rec.state not in ("approved", "done")
                        and not automatic_approval
                        and not (rec.review_ids and rec.validation_status == "validated")):
                    raise_guard(
                        "P0_PAYMENT_STATE_BYPASS_BLOCKED",
                        f"付款申请[{rec.display_name}]",
                        "状态变更",
                        reasons=["未完成审批流程"],
                        hints=["请先完成审批后再进入已批准/已完成状态"],
                    )

    def _get_attachment_count(self):
        self.ensure_one()
        if "message_attachment_count" in self._fields:
            return self.message_attachment_count or 0
        if "attachment_ids" in self._fields:
            return len(self.attachment_ids)
        return self.env["ir.attachment"].search_count(
            [("res_model", "=", self._name), ("res_id", "=", self.id)]
        )

    def _snapshot_audit_payload(self):
        self.ensure_one()
        return {
            "state": self.state,
            "amount": self.amount,
            "partner_id": self.partner_id.id if self.partner_id else False,
            "attachment_count": self._get_attachment_count(),
            "validation_status": self.validation_status,
        }

    def _audit_transition(self, event_code, before, after, reason=None, require_reason=False, action_name=None):
        self.ensure_one()
        return self.env["sc.audit.log"].write_event(
            event_code=event_code,
            model=self._name,
            res_id=self.id,
            action=action_name or event_code,
            before=before,
            after=after,
            reason=reason,
            require_reason=require_reason,
            company_id=self.company_id,
            project_id=self.project_id,
        )


    def _has_submit_access(self):
        return (
            self.env.user.has_group("smart_construction_core.group_sc_cap_business_initiator")
            or self.env.user.has_group("smart_construction_core.group_sc_cap_finance_user")
            or (
                self.env.user.has_group("smart_construction_core.group_sc_cap_project_manager")
                and bool(self)
                and all(request.type == "pay" and request.project_id.user_id == self.env.user for request in self)
            )
        )

    def _has_finance_approve_access(self):
        return any(
            self.env.user.has_group(xmlid)
            for xmlid in (
                "smart_construction_core.group_sc_cap_finance_manager",
                "smart_core.group_smart_core_finance_approver",
                "smart_construction_core.group_sc_cap_executive_approver",
            )
        )

    @api.model
    def _payment_action_source_states(self, action):
        if action in ("approve", "reject"):
            return ("approve", "submit")
        return tuple(sorted(
            source for source, targets in ScStateMachine.transitions("payment.request").items()
            if action in targets
        ))

    def _payment_review_status(self, action):
        self.ensure_one()
        if self.state not in self._payment_action_source_states(action) or not self.review_ids:
            return ""
        if self.validation_status in ("waiting", "pending"):
            return "pending"
        if action == "approve" and self.validation_status == "validated":
            return "validated"
        return ""

    def _has_payment_review_action_access(self, action):
        self.ensure_one()
        if self._payment_review_status(action) == "pending":
            return bool(self.can_review)
        return self._has_finance_approve_access()

    def _has_payment_done_access(self):
        return self.env.user.has_group("smart_construction_core.group_sc_cap_finance_manager")

    def _assert_finance_approve_access(self):
        if not self._has_finance_approve_access() and not any(self.mapped("can_review")):
            raise ValidationError(_("你没有审批付款/收款申请的权限。"))

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state in ("draft", "rejected") and self.validation_status not in ("waiting", "pending", "validated")

    @api.depends("settlement_id", "settlement_remaining_amount", "amount")
    def _compute_settlement_amount_insufficient(self):
        for rec in self:
            if not rec.settlement_id:
                rec.settlement_amount_insufficient = False
                continue
            remaining = rec.settlement_remaining_amount or 0.0
            request_amount = rec.amount or 0.0
            rec.settlement_amount_insufficient = remaining <= 0 or request_amount > remaining

    @api.depends("settlement_id", "settlement_id.compliance_state")
    def _compute_settlement_match_flags(self):
        for rec in self:
            state = rec.settlement_compliance_state if rec.settlement_id else False
            rec.settlement_match_blocked = state == "block"
            rec.settlement_match_warn = state == "warn"

    @api.depends("outflow_line_ids.settlement_id", "outflow_line_ids.settlement_id.name")
    def _compute_line_settlement_summary(self):
        for rec in self:
            settlements = rec.outflow_line_ids.mapped("settlement_id").exists()
            rec.line_settlement_count = len(settlements)
            names = settlements.mapped("name")
            if len(names) > 3:
                rec.line_settlement_summary = "%s 等%s张" % ("、".join(names[:3]), len(names))
            else:
                rec.line_settlement_summary = "、".join(names)

    @api.depends(
        "outflow_line_ids.import_batch",
        "outflow_line_ids.source_line_type",
        "outflow_line_ids.source_document_no",
    )
    def _compute_legacy_relation_summary(self):
        for rec in self:
            lines = rec.outflow_line_ids.filtered(lambda line: line.import_batch and (line.source_document_no or line.source_line_type))
            rec.legacy_relation_count = len(lines)
            labels = []
            seen = set()
            for line in lines:
                line_type = (line.source_line_type or "历史关联").strip() or "历史关联"
                document_no = (line.source_document_no or "").strip()
                label = "%s:%s" % (line_type, document_no) if document_no else line_type
                if label in seen:
                    continue
                seen.add(label)
                labels.append(label)
            if len(labels) > 3:
                rec.legacy_relation_summary = "%s 等%s项" % ("、".join(labels[:3]), len(labels))
            else:
                rec.legacy_relation_summary = "、".join(labels)

    @api.depends(
        "settlement_id",
        "line_settlement_count",
        "material_settlement_id",
        "rental_settlement_id",
        "subcontract_settlement_id",
        "contract_id",
        "legacy_relation_count",
    )
    def _compute_payment_basis_type(self):
        for rec in self:
            if rec.settlement_id:
                rec.payment_basis_type = "standard_settlement"
            elif rec.line_settlement_count:
                rec.payment_basis_type = "line_settlement"
            elif rec.material_settlement_id:
                rec.payment_basis_type = "material_settlement"
            elif rec.rental_settlement_id:
                rec.payment_basis_type = "rental_settlement"
            elif rec.subcontract_settlement_id:
                rec.payment_basis_type = "subcontract_settlement"
            elif rec.contract_id:
                rec.payment_basis_type = "contract"
            elif rec.legacy_relation_count:
                rec.payment_basis_type = "legacy_relation"
            else:
                rec.payment_basis_type = "none"

    def _get_bool_param(self, key, default=True):
        val = self.env["ir.config_parameter"].sudo().get_param(key)
        if val is None:
            return default
        return str(val).strip().lower() in ("1", "true", "yes", "y", "on")

    def _payment_force_block_enabled(self, reason_code):
        code = str(reason_code or "").strip().upper()
        if not code:
            return False
        if self._get_bool_param("sc.payment.force_block_all", False):
            return True
        return self._get_bool_param("sc.payment.force_block.%s" % code.lower(), False)

    def _can_view_payment_amount_details(self):
        if self.env.uid == SUPERUSER_ID:
            return True
        if not self.env.user.has_group("smart_construction_core.group_sc_cap_project_funding_read"):
            return False
        protected = self._sc_amount_field_groups(("amount",))
        policy = self._sc_amount_policy(protected)
        if policy is None:
            return True
        return bool(self) and self._origin == self and not (
            self - self._sc_amount_rows(policy, next(iter(protected)))
        )

    def _payment_amount_feedback_message(self, reason_code, detailed_message):
        code = str(reason_code or "").strip().upper()
        if (
            self._can_view_payment_amount_details()
            or code not in _PAYMENT_AMOUNT_REDACTED_MESSAGES
        ):
            return detailed_message
        return _(_PAYMENT_AMOUNT_REDACTED_MESSAGES[code])

    def _payment_amount_feedback_items(self, reason_code, detailed_items):
        items = [str(item) for item in (detailed_items or []) if str(item or "").strip()]
        code = str(reason_code or "").strip().upper()
        if (
            self._can_view_payment_amount_details()
            or code not in _PAYMENT_AMOUNT_REDACTED_MESSAGES
        ):
            return items
        return [_(_PAYMENT_AMOUNT_REDACTED_MESSAGES[code])] if items else []

    def _payment_advisory(self, reason_code, message, suggested_action="", reasons=None, hints=None):
        code = str(reason_code or "BUSINESS_RULE_FAILED").strip().upper()
        return {
            "reason_code": code,
            "message": str(
                self._payment_amount_feedback_message(
                    code,
                    str(message or code),
                )
            ),
            "suggested_action": str(suggested_action or ""),
            "reasons": self._payment_amount_feedback_items(code, reasons),
            "hints": [str(item) for item in (hints or []) if str(item or "").strip()],
            "force_block_enabled": code in {
                "P0_MATERIAL_SETTLEMENT_NOT_CONFIRMED",
                "P0_MATERIAL_SETTLEMENT_NOT_READABLE",
            } or self._payment_force_block_enabled(code),
        }

    def _payment_advisory_from_exception(self, exc):
        # Only named native risk signals may enter the soft-policy channel.
        # ACL, malformed declarations and unclassified business failures propagate.
        text = str(exc or "").strip()
        match = re.search(r"\[SC_GUARD:([A-Z0-9_]+)\]", text)
        code = str(match.group(1) if match else "").strip().upper()
        supported = {
            "P0_PAYMENT_OVER_BALANCE", "P0_MATERIAL_PAYMENT_OVER_BALANCE",
            "P0_PAYMENT_SETTLEMENT_NOT_READY", "P0_PAYMENT_FUNDING_NOT_READY",
            "P0_PAYMENT_FUNDING_CAP_EXCEEDED",
            "P0_MATERIAL_SETTLEMENT_NOT_CONFIRMED",
            "P0_MATERIAL_SETTLEMENT_NOT_READABLE",
        }
        if isinstance(exc, (AccessError, ValidationError)) or not isinstance(exc, UserError) or code not in supported:
            raise exc
        suggested = {
            "PAYMENT_ATTACHMENTS_REQUIRED": "upload_attachment",
            "P0_PAYMENT_SETTLEMENT_NOT_READY": "complete_settlement_approval",
            "P0_PAYMENT_FUNDING_NOT_READY": "setup_project_funding",
            "P0_PAYMENT_FUNDING_BASELINE_INVALID": "fix_project_funding_baseline",
            "P0_PAYMENT_FUNDING_CAP_EXCEEDED": "adjust_payment_amount_or_funding",
            "P0_PAYMENT_NOT_FULLY_PAID": "complete_payment_execution",
            "P0_MATERIAL_SETTLEMENT_NOT_READABLE": "request_material_settlement_read_access",
        }.get(code, "")
        details = getattr(exc, "sc_guard_details", None) or {}
        advisory = self._payment_advisory(
            code, text or code, suggested_action=suggested,
            reasons=details.get("reasons"), hints=details.get("hints"),
        )
        if not advisory["force_block_enabled"] and advisory["reasons"]:
            advisory["message"] = _("风险提示：%s") % "；".join(advisory["reasons"] + advisory["hints"])
        return advisory

    submission_readiness_display = fields.Text(
        string="办理前检查", compute="_compute_submission_readiness_display", compute_sudo=False,
        default=lambda self: self._default_submission_readiness_display(),
    )

    @api.model
    def _default_submission_readiness_display(self):
        from ...services.baseline_readiness import readiness_display
        return readiness_display(self.browse())

    @api.depends_context("uid", "company")
    @api.depends("state", "amount", "contract_id", "settlement_id", "partner_id", "project_id", "payment_account_name", "payment_bank_name", "payment_account_no")
    def _compute_submission_readiness_display(self):
        from ...services.baseline_readiness import readiness_display
        for record in self:
            record.submission_readiness_display = readiness_display(record)

    submit_action_guidance = fields.Json(
        string="提交办理提示", compute="_compute_submit_action_guidance", readonly=True,
        sc_ui_usage="interaction",
    )

    def _native_submit_action_guidance(self):
        self.ensure_one()
        decision = (self.partner_id._sc_transaction_guidance(_("付款申请") if self.type == "pay" else _("收款申请"))
                    if self.partner_id else {"blocking": False, "requires_confirmation": False,
                                            "message": "", "reason_code": "", "severity": "none"})
        if decision.get("policy_kind") == "risk":
            advisory = self._payment_advisory(decision["reason_code"], decision["risk_message"])
            decision.update(blocking=advisory["force_block_enabled"],
                            requires_confirmation=not advisory["force_block_enabled"],
                            severity="error" if advisory["force_block_enabled"] else "warning",
                            message=advisory["message"])
        return {"method": "action_submit", **{key: decision[key] for key in
                ("blocking", "requires_confirmation", "message", "reason_code", "severity")}}

    @api.depends("partner_id", "partner_id.sc_transaction_eligibility", "partner_id.sc_transaction_eligibility_reason", "type")
    def _compute_submit_action_guidance(self):
        for record in self:
            record.submit_action_guidance = record._native_submit_action_guidance()

    def _collect_payment_advisories(self, action_name, evaluation_cache=None):
        self.ensure_one()
        business_record = self.sudo()
        action_key = str(action_name or "").strip().lower()
        advisories = []
        if action_key == "submit":
            guidance = self._native_submit_action_guidance()
            if guidance["requires_confirmation"] or guidance["blocking"]:
                advisory = self._payment_advisory(guidance["reason_code"], guidance["message"])
                advisory["force_block_enabled"] = guidance["blocking"]
                advisories.append(advisory)
        if action_key in ("submit", "approve") and self.type == "pay" and self.payee_account_completeness == "incomplete":
            advisories.append(
                self._payment_advisory(
                    "PAYEE_ACCOUNT_INCOMPLETE",
                    _("收款户名、开户行或账号尚未补充完整，付款执行前必须补齐。"),
                    suggested_action="complete_payee_account",
                    reasons=["payee account snapshot is incomplete"],
                    hints=[_("请从往来单位默认账户带入，或核对付款依据后填写本次收款账户快照。")],
                )
            )
        if (
            action_key in ("submit", "approve")
            and self.type == "pay"
            and self.actual_payee_unit
            and self.partner_id
            and self.actual_payee_unit.strip() not in {self.partner_id.name or "", self.partner_id.display_name or ""}
            and self._get_attachment_count() <= 0
        ):
            advisories.append(
                self._payment_advisory(
                    "THIRD_PARTY_PAYEE_EVIDENCE_REQUIRED",
                    _("实际收款单位与合同往来单位不同，需补充委托付款等授权依据。"),
                    suggested_action="upload_third_party_authorization",
                    reasons=["actual payee differs from contractual counterparty"],
                    hints=[_("请上传委托付款书或其他可追溯的第三方收款授权。")],
                )
            )
        if action_key == "submit" and self._get_attachment_count() <= 0:
            advisories.append(
                self._payment_advisory(
                    "PAYMENT_ATTACHMENTS_REQUIRED",
                    _("付款申请未上传附件，建议补充附件后再提交。"),
                    suggested_action="upload_attachment",
                    reasons=["attachments are missing"],
                    hints=["请补充合同、结算或付款依据附件"],
                )
            )
        if action_key == "done" and not self.is_fully_paid:
            advisories.append(
                self._payment_advisory(
                    "P0_PAYMENT_NOT_FULLY_PAID",
                    _("付款申请尚未足额付款；请先完成付款登记，登记付款后系统将自动生成付款台账。"),
                    suggested_action="complete_payment_execution",
                    reasons=["payment ledger is not fully paid"],
                    hints=["请由财务人员核对实付金额和付款账户后完成付款登记"],
                )
            )
        for check in (
            lambda: business_record._check_project_lifecycle(
                business_record.project_id, action_key
            ),
            lambda: business_record._check_settlement_state(
                business_record.settlement_id
            ),
            lambda: business_record._check_project_funding_gate(
                business_record.project_id,
                business_record.amount,
                exclude_ids=self.ids,
                evaluation_cache=evaluation_cache,
            ),
            lambda: business_record._check_settlement_remaining_amount(
                evaluation_cache=evaluation_cache
            ),
            business_record._check_material_settlement_remaining_amount,
            business_record._check_material_settlement_balance_risk,
            lambda: business_record._check_not_overpay_settlement(
                evaluation_cache=evaluation_cache
            ),
            business_record._check_settlement_consistency,
            lambda: business_record._check_settlement_compliance_or_raise(
                strict=False
            ),
        ):
            try:
                check()
            except UserError as exc:
                advisory = self._payment_advisory_from_exception(exc)
                if not any(
                    item.get("reason_code") == advisory.get("reason_code")
                    for item in advisories
                ):
                    advisories.append(advisory)
        return advisories

    def _handle_payment_advisories(self, action_name, advisories):
        blocking = [item for item in (advisories or []) if item.get("force_block_enabled")]
        if blocking:
            first = blocking[0]
            raise_guard(
                first.get("reason_code") or "BUSINESS_RULE_FAILED",
                f"付款申请[{self.display_name}]",
                str(action_name or "办理付款申请"),
                reasons=first.get("reasons") or [first.get("message") or ""],
                hints=first.get("hints") or [],
            )
        if advisories:
            lines = [
                "- %s" % str(item.get("message") or item.get("reason_code") or "").strip()
                for item in advisories
                if str(item.get("message") or item.get("reason_code") or "").strip()
            ]
            if lines:
                self._message_post_non_blocking(_("付款申请风险提示：\n%s") % "\n".join(lines))
        return advisories

    def _compute_move_type(self):
        for rec in self:
            rec.move_type = rec.type

    def _canonical_payment_paid_amount_map(self):
        """Return posted payment amounts only for the request's exact identity."""
        request_ids = list(dict.fromkeys(self.ids))
        if not request_ids:
            return {}
        self.env["payment.ledger"].flush_model(
            [
                "payment_request_id", "project_id", "company_id", "partner_id",
                "currency_id", "operation_strategy", "normalization_state", "state", "amount",
            ]
        )
        self.flush_model(["project_id", "partner_id", "currency_id"])
        self.env["project.project"].flush_model(["company_id", "operation_strategy"])
        self.env.cr.execute(
            """
            SELECT request.id, SUM(ledger.amount)
              FROM payment_request request
              JOIN project_project project ON project.id = request.project_id
              JOIN payment_ledger ledger ON ledger.payment_request_id = request.id
             WHERE request.id IN %s
               AND ledger.state = 'posted'
               AND ledger.normalization_state IN ('normalized', 'legacy_observed_identity')
               AND ledger.project_id = request.project_id
               AND ledger.company_id = project.company_id
               AND ledger.partner_id = request.partner_id
               AND ledger.currency_id = request.currency_id
               AND ledger.operation_strategy = project.operation_strategy
             GROUP BY request.id
            """,
            [tuple(request_ids)],
        )
        return {request_id: amount or 0.0 for request_id, amount in self.env.cr.fetchall()}

    def _ambiguous_posted_payment_request_ids(self):
        """Identify posted history that cannot safely authorize more payment."""
        request_ids = list(dict.fromkeys(self.ids))
        if not request_ids:
            return set()
        self.env["payment.ledger"].flush_model(
            [
                "payment_request_id", "project_id", "company_id", "partner_id",
                "currency_id", "operation_strategy", "normalization_state", "state",
            ]
        )
        self.flush_model(["project_id", "partner_id", "currency_id"])
        self.env["project.project"].flush_model(["company_id", "operation_strategy"])
        self.env.cr.execute(
            """
            SELECT DISTINCT request.id
              FROM payment_request request
              LEFT JOIN project_project project ON project.id = request.project_id
              JOIN payment_ledger ledger ON ledger.payment_request_id = request.id
             WHERE request.id IN %s
               AND ledger.state = 'posted'
               AND (
                    ledger.normalization_state NOT IN ('normalized', 'legacy_observed_identity')
                 OR ledger.normalization_state IS NULL
                 OR ledger.project_id IS DISTINCT FROM request.project_id
                 OR ledger.company_id IS DISTINCT FROM project.company_id
                 OR ledger.partner_id IS DISTINCT FROM request.partner_id
                 OR ledger.currency_id IS DISTINCT FROM request.currency_id
                 OR ledger.operation_strategy IS DISTINCT FROM project.operation_strategy
               )
            """,
            [tuple(request_ids)],
        )
        return {request_id for (request_id,) in self.env.cr.fetchall()}

    def _assert_unambiguous_posted_payment_history(self):
        ambiguous = self._ambiguous_posted_payment_request_ids()
        if ambiguous:
            names = ", ".join(self.browse(sorted(ambiguous)).mapped("display_name"))
            raise UserError(
                _("付款申请存在身份待确认或身份冲突的历史台账，必须先审计处置，禁止继续付款或结清：%s")
                % names
            )
        return True

    def _receive_cash_authority_state_map(self):
        """Return exact received cash and ambiguous posted history per request."""
        request_ids = list(dict.fromkeys(self.ids))
        if not request_ids:
            return {}
        self.env["sc.treasury.ledger"].flush_model(
            [
                "payment_request_id", "state", "direction", "normalization_state",
                "source_model", "source_res_id", "project_id", "company_id",
                "partner_id", "currency_id", "amount",
            ]
        )
        self.flush_model(
            [
                "type", "project_id", "company_id", "partner_id", "currency_id",
                "contract_id", "terminal_cash_source_model", "terminal_cash_source_res_id",
            ]
        )
        self.env["sc.receipt.income"].flush_model(
            [
                "payment_request_id", "treasury_ledger_id", "state",
                "finance_identity_state", "project_id", "company_id", "partner_id",
                "currency_id", "contract_id",
            ]
        )
        self.env["sc.expense.claim"].flush_model(
            [
                "payment_request_id", "state", "finance_identity_state", "financial_flow",
                "project_id", "company_id", "partner_id", "currency_id",
            ]
        )
        self.env.cr.execute(
            """
            WITH evaluated AS (
                SELECT request.id AS request_id,
                       ledger.amount,
                       ledger.state = 'posted' AS is_posted,
                       COALESCE(
                           ledger.state = 'posted'
                           AND ledger.direction = 'in'
                           AND ledger.normalization_state IN (
                               'normalized', 'legacy_observed_identity'
                           )
                           AND ledger.source_model = 'payment.request'
                           AND ledger.source_res_id = request.id
                           AND ledger.project_id = request.project_id
                           AND ledger.company_id = request.company_id
                           AND ledger.partner_id = request.partner_id
                           AND ledger.currency_id = request.currency_id
                           AND (
                               (
                                   request.terminal_cash_source_model = 'sc.receipt.income'
                                   AND EXISTS (
                                       SELECT 1
                                         FROM sc_receipt_income receipt
                                        WHERE receipt.id = request.terminal_cash_source_res_id
                                          AND receipt.payment_request_id = request.id
                                          AND receipt.treasury_ledger_id = ledger.id
                                          AND receipt.state IN ('received', 'legacy_confirmed')
                                          AND receipt.finance_identity_state IN (
                                              'normalized', 'legacy_observed_identity'
                                          )
                                          AND receipt.project_id = request.project_id
                                          AND receipt.company_id = request.company_id
                                          AND receipt.partner_id = request.partner_id
                                          AND receipt.currency_id = request.currency_id
                                          AND receipt.contract_id IS NOT DISTINCT FROM request.contract_id
                                   )
                               )
                               OR (
                                   request.terminal_cash_source_model = 'sc.expense.claim'
                                   AND EXISTS (
                                       SELECT 1
                                         FROM sc_expense_claim expense
                                        WHERE expense.id = request.terminal_cash_source_res_id
                                          AND expense.payment_request_id = request.id
                                          AND expense.state IN ('done', 'legacy_confirmed')
                                          AND expense.finance_identity_state IN (
                                              'normalized', 'legacy_observed_identity'
                                          )
                                          AND expense.financial_flow = 'cash_in'
                                          AND expense.project_id = request.project_id
                                          AND expense.company_id = request.company_id
                                          AND expense.partner_id = request.partner_id
                                          AND expense.currency_id = request.currency_id
                                   )
                               )
                           ),
                           FALSE
                       ) AS is_canonical
                  FROM payment_request request
                  JOIN sc_treasury_ledger ledger
                    ON ledger.payment_request_id = request.id
                 WHERE request.id IN %s
                   AND request.type = 'receive'
            )
            SELECT request_id,
                   COALESCE(SUM(amount) FILTER (WHERE is_canonical), 0),
                   COALESCE(BOOL_OR(is_posted AND NOT is_canonical), FALSE)
              FROM evaluated
             GROUP BY request_id
            """,
            [tuple(request_ids)],
        )
        return {
            request_id: {
                "amount": amount or 0.0,
                "has_ambiguous_posted_history": bool(has_ambiguous_posted_history),
            }
            for request_id, amount, has_ambiguous_posted_history in self.env.cr.fetchall()
        }

    @api.depends(
        "ledger_line_ids.amount",
        "ledger_line_ids.currency_id",
        "ledger_line_ids.state",
        "ledger_line_ids.normalization_state",
        "amount",
        "currency_id",
    )
    def _compute_payment_totals(self):
        paid_map = self._canonical_payment_paid_amount_map()
        for req in self:
            paid_total = paid_map.get(req.id, 0.0)
            req.paid_amount_total = paid_total
            unpaid = (req.amount or 0.0) - paid_total
            req.unpaid_amount = unpaid
            rounding = req.currency_id.rounding if req.currency_id else 0.01
            req.is_fully_paid = float_compare(unpaid, 0.0, precision_rounding=rounding) <= 0

    def _check_can_done(self):
        pay_requests = self.filtered(lambda request: request.type == "pay")
        pay_requests._assert_unambiguous_posted_payment_history()
        pay_amounts = pay_requests._canonical_payment_paid_amount_map()
        receive_requests = self - pay_requests
        receive_cash_state = receive_requests._receive_cash_authority_state_map()
        ambiguous_receive_requests = receive_requests.filtered(
            lambda request: receive_cash_state.get(request.id, {}).get(
                "has_ambiguous_posted_history"
            )
        )
        if ambiguous_receive_requests:
            raise UserError(
                _("收款申请存在身份待确认或身份冲突的已入账资金事实，必须先审计处置，禁止结清：%s")
                % ", ".join(ambiguous_receive_requests.mapped("display_name"))
            )
        for rec in self:
            if rec.state != "approved":
                raise ValidationError(_("仅已批准的付款申请可以完成。"))
            rounding = rec.currency_id.rounding if rec.currency_id else 0.01
            paid_total = (
                pay_amounts.get(rec.id, 0.0)
                if rec.type == "pay"
                else receive_cash_state.get(rec.id, {}).get("amount", 0.0)
            )
            unpaid = (rec.amount or 0.0) - paid_total
            if float_compare(unpaid, 0.0, precision_rounding=rounding) == 1:
                raise ValidationError(_("付款/收款未结清，无法完成。"))

    def _contract_domain_for_payment_request(self):
        self.ensure_one()
        expected_type = "in" if self.type == "pay" else "out"
        domain = [("type", "=", expected_type)]
        if self.project_id:
            domain.append(("project_id", "=", self.project_id.id))
        return domain

    def _relation_query_dependencies(self, field_name):
        return {
            "contract_id": ("type", "project_id"),
            "settlement_id": ("type", "project_id", "contract_id"),
        }.get(field_name, ())

    def _relation_query_business_domain(self, field_name):
        if field_name == "contract_id":
            return self._contract_domain_for_payment_request()
        if field_name == "settlement_id":
            return self._settlement_domain_for_payment_request()
        return []

    def _settlement_domain_for_payment_request(self):
        self.ensure_one()
        settlement_type = "in" if self.type == "receive" else "out"
        domain = [
            ("state", "=", "approve"),
            ("settlement_type", "=", settlement_type),
        ]
        if self.project_id:
            domain.append(("project_id", "=", self.project_id.id))
        if self.contract_id:
            domain.append(("contract_id", "=", self.contract_id.id))
        return domain

    def _material_settlement_domain_for_payment_request(self):
        self.ensure_one()
        domain = [("state", "=", "confirmed")]
        if self.project_id:
            domain.append(("project_id", "=", self.project_id.id))
        if self.partner_id:
            domain.append(("supplier_id", "=", self.partner_id.id))
        return domain

    def _settlement_matches_payment_context(self, settlement):
        self.ensure_one()
        if not settlement:
            return True
        settlement_partner = settlement.settlement_unit_id or settlement.partner_id
        expected_type = "in" if self.type == "receive" else "out"
        if settlement.state != "approve" or settlement.settlement_type != expected_type:
            return False
        if self.project_id and settlement.project_id and settlement.project_id != self.project_id:
            return False
        if self.contract_id and settlement.contract_id and settlement.contract_id != self.contract_id:
            return False
        if self.partner_id and settlement_partner and settlement_partner != self.partner_id:
            return False
        return True

    def _material_settlement_matches_payment_context(self, settlement):
        self.ensure_one()
        if not settlement:
            return True
        if settlement.state != "confirmed":
            return False
        if self.project_id and settlement.project_id and settlement.project_id != self.project_id:
            return False
        if self.partner_id and settlement.supplier_id and settlement.supplier_id != self.partner_id:
            return False
        return True

    @api.onchange("type", "project_id", "contract_id", "partner_id")
    def _onchange_type_set_contract_domain(self):
        domain = {}
        expected_contract_type = "in" if self.type == "pay" else "out"
        domain["contract_id"] = self._contract_domain_for_payment_request()
        for record in self:
            if record.contract_id and record.contract_id.type != expected_contract_type:
                record.contract_id = False
            if record.settlement_id and not record._settlement_matches_payment_context(record.settlement_id):
                record.settlement_id = False
            if (
                record.material_settlement_id
                and not record._material_settlement_matches_payment_context(record.material_settlement_id)
            ):
                record.material_settlement_id = False
            domain["settlement_id"] = record._settlement_domain_for_payment_request()
            domain["material_settlement_id"] = record._material_settlement_domain_for_payment_request()
        return {"domain": domain}

    def _check_settlement_compliance_or_raise(self, strict=True):
        self.ensure_one()
        if not self.settlement_id:
            return
        block_on_block = self._get_bool_param("sc.payment.block_on_settlement_block", True)
        block_on_warn = self._get_bool_param("sc.payment.block_on_settlement_warn", False)
        state = self.settlement_compliance_state
        msg = self.settlement_compliance_message or ""
        if state == "block" and block_on_block:
            raise ValidationError(_("结算单来源匹配未通过，禁止继续：\n%s") % msg)
        if state == "warn" and strict and block_on_warn:
            raise ValidationError(_("结算单来源匹配存在缺失/提示，按策略禁止继续：\n%s") % msg)

    def _linked_settlement_orders(self):
        """Return settlement orders linked either on the request or legacy detail lines."""
        self.ensure_one()
        settlements = self.settlement_id
        if self.outflow_line_ids:
            settlements |= self.outflow_line_ids.mapped("settlement_id")
            settlements |= self.outflow_line_ids.mapped(
                "settlement_line_id.settlement_id"
            )
        return settlements.exists()

    def _has_payment_basis(self):
        self.ensure_one()
        return bool(
            self.contract_id
            or self.settlement_id
            or self.material_settlement_id
            or self.rental_settlement_id
            or self.subcontract_settlement_id
            or self.outflow_line_ids.filtered("settlement_id")
            or self.outflow_line_ids.filtered("settlement_line_id")
        )

    def _has_legacy_relation_basis(self):
        return False

    @api.constrains("settlement_id", "type", "project_id", "partner_id", "contract_id", "currency_id")
    def _check_settlement_consistency(self):
        for rec in self:
            settle = rec.settlement_id
            if not settle:
                continue
            if settle.settlement_type == "out" and rec.type != "pay":
                raise ValidationError(_("结算单类型必须与付款申请类型一致。"))
            if settle.settlement_type == "in" and rec.type != "receive":
                raise ValidationError(_("结算单类型必须与付款申请类型一致。"))
            if settle.project_id and rec.project_id and settle.project_id != rec.project_id:
                raise ValidationError(_("结算单项目必须与付款申请项目一致。"))
            settlement_partner = settle.settlement_unit_id or settle.partner_id
            if settlement_partner and rec.partner_id and settlement_partner != rec.partner_id:
                raise ValidationError(_("结算单往来单位必须与付款申请一致。"))
            if settle.contract_id and rec.contract_id and settle.contract_id != rec.contract_id:
                raise ValidationError(_("结算单合同必须与付款申请一致。"))
            opm.ensure_payment_settlement_currency_consistency(rec, settle)
            # 已进入流程的记录在字段更改时仍要守住额度
            # R10: overpay handled as advisory via _handle_payment_advisories
            # (previously a hard _check_settlement_remaining_amount call here)

    @api.constrains("currency_id")
    def _check_detail_settlement_currency_consistency(self):
        for rec in self:
            all_detail_lines = rec.with_context(active_test=False).outflow_line_ids
            for settlement in all_detail_lines.mapped(
                "settlement_line_id.settlement_id"
            ) | all_detail_lines.mapped("settlement_id"):
                opm.ensure_payment_settlement_currency_consistency(rec, settlement)

    @api.constrains("material_settlement_id", "type", "project_id", "partner_id", "amount", "state")
    def _check_material_settlement_consistency(self):
        for rec in self:
            settlement = rec.material_settlement_id
            if not settlement:
                continue
            if rec.type != "pay":
                raise ValidationError(_("材料结算只能生成付款申请。"))
            if settlement.project_id and rec.project_id and settlement.project_id != rec.project_id:
                raise ValidationError(_("材料结算项目必须与付款申请项目一致。"))
            if settlement.supplier_id and rec.partner_id and settlement.supplier_id != rec.partner_id:
                raise ValidationError(_("材料结算供应商必须与付款申请往来单位一致。"))
            if rec.state in ("submit", "approve", "approved", "done"):
                rec._check_material_settlement_remaining_amount()

    @api.constrains(
        "rental_settlement_id",
        "subcontract_settlement_id", "type", "project_id", "company_id",
        "partner_id", "currency_id", "contract_id", "settlement_id",
        "material_settlement_id", "outflow_line_ids",
    )
    def _check_rental_settlement_consistency(self):
        for request in self:
            settlement = request.rental_settlement_id
            if not settlement:
                continue
            if request.type != "pay":
                raise ValidationError(_("租赁结算只能作为付款申请依据。"))
            if settlement.state not in ("confirmed", "paid"):
                raise ValidationError(_("租赁结算必须先完成审批及确认才能作为付款依据。"))
            if (not settlement.project_id or request.project_id != settlement.project_id
                    or not settlement.company_id or request.company_id != settlement.company_id):
                raise ValidationError(_("租赁结算与付款申请的项目及公司必须一致。"))
            if not settlement.supplier_id or request.partner_id != settlement.supplier_id:
                raise ValidationError(_("租赁结算供应商必须与付款申请收款方一致。"))
            if not settlement.currency_id or request.currency_id != settlement.currency_id:
                raise ValidationError(_("租赁结算与付款申请的币种必须一致。"))
            if request.contract_id != settlement.contract_id:
                raise ValidationError(_("付款申请合同必须与租赁结算的合同依据一致。"))
            if request.settlement_id or request.material_settlement_id or request.subcontract_settlement_id:
                raise ValidationError(_("租赁结算付款不能同时认领其他头部结算依据。"))
            if request.outflow_line_ids.filtered(
                lambda line: line.settlement_id or line.settlement_line_id
                or (line.contract_id and line.contract_id != settlement.contract_id)
            ):
                raise ValidationError(_("租赁结算付款不能混入其他结算或合同的明细依据。"))

    @api.constrains(
        "rental_settlement_id",
        "subcontract_settlement_id", "type", "project_id", "company_id",
        "partner_id", "currency_id", "contract_id", "settlement_id",
        "material_settlement_id", "outflow_line_ids",
    )
    def _check_subcontract_settlement_consistency(self):
        for request in self:
            settlement = request.subcontract_settlement_id
            if not settlement:
                continue
            if request.type != "pay":
                raise ValidationError(_("分包结算只能作为付款申请依据。"))
            if settlement.state not in ("confirmed",):
                raise ValidationError(_("分包结算必须先完成审批及确认才能作为付款依据。"))
            if (not settlement.project_id or request.project_id != settlement.project_id
                    or not settlement.company_id or request.company_id != settlement.company_id):
                raise ValidationError(_("分包结算与付款申请的项目及公司必须一致。"))
            if not settlement.subcontractor_id or request.partner_id != settlement.subcontractor_id:
                raise ValidationError(_("分包结算供应商必须与付款申请收款方一致。"))
            if not settlement.currency_id or request.currency_id != settlement.currency_id:
                raise ValidationError(_("分包结算与付款申请的币种必须一致。"))
            if request.contract_id != settlement.contract_id:
                raise ValidationError(_("付款申请合同必须与分包结算的合同依据一致。"))
            if request.settlement_id or request.material_settlement_id or request.rental_settlement_id:
                raise ValidationError(_("分包结算付款不能同时认领其他头部结算依据。"))
            if request.outflow_line_ids.filtered(
                lambda line: line.settlement_id or line.settlement_line_id
                or (line.contract_id and line.contract_id != settlement.contract_id)
            ):
                raise ValidationError(_("分包结算付款不能混入其他结算或合同的明细依据。"))

    @api.constrains("rental_settlement_id", "amount", "state")
    def _check_rental_settlement_remaining_amount(self):
        requests = self.filtered(
            lambda request: request.rental_settlement_id
            and request.state not in ("draft", "rejected", "cancel")
        )
        if not requests:
            return
        requests.mapped("rental_settlement_id")._serialize_payment_reservation()
        # Recheck identity under the source lock, including direct child-line
        # mutations that do not trigger a parent @api.constrains call.
        requests._check_rental_settlement_consistency()
        for request in requests:
            source = request.rental_settlement_id
            reserved = source._payment_reserved_amount(exclude_request_id=request.id)
            rounding = source.currency_id.rounding or 0.01
            if float_compare(request.amount, 0.0, precision_rounding=rounding) <= 0:
                raise ValidationError(_("租赁结算付款申请金额必须大于零。"))
            available = source.amount_total - reserved
            if float_compare(request.amount, available, precision_rounding=rounding) > 0:
                raise ValidationError(_("租赁结算付款申请金额超过未占用额度。"))

    @api.constrains("subcontract_settlement_id", "amount", "state")
    def _check_subcontract_settlement_remaining_amount(self):
        requests = self.filtered(
            lambda request: request.subcontract_settlement_id
            and request.state not in ("draft", "rejected", "cancel")
        )
        if not requests:
            return
        requests.mapped("subcontract_settlement_id")._serialize_payment_reservation()
        # Recheck identity under the source lock, including direct child-line
        # mutations that do not trigger a parent @api.constrains call.
        requests._check_subcontract_settlement_consistency()
        for request in requests:
            source = request.subcontract_settlement_id
            reserved = source._payment_reserved_amount(exclude_request_id=request.id)
            rounding = source.currency_id.rounding or 0.01
            if float_compare(request.amount, 0.0, precision_rounding=rounding) <= 0:
                raise ValidationError(_("分包结算付款申请金额必须大于零。"))
            available = source.amount_total - reserved
            if float_compare(request.amount, available, precision_rounding=rounding) > 0:
                raise ValidationError(_("分包结算付款申请金额超过未占用额度。"))

    @api.constrains("contract_id", "type")
    def _check_contract_direction(self):
        for rec in self:
            if not rec.contract_id:
                continue
            expected = "in" if rec.type == "pay" else "out"
            if rec.contract_id.type != expected:
                raise ValidationError(_("合同类型必须与申请类型一致。"))

    @api.constrains("contract_id", "project_id", "partner_id", "currency_id", "type")
    def _check_contract_business_identity(self):
        for rec in self:
            contract = rec.contract_id
            if not contract:
                continue
            if contract.project_id and rec.project_id and contract.project_id != rec.project_id:
                raise ValidationError(_("合同项目必须与付款/收款申请项目一致。"))
            settlement_partner = (
                rec.settlement_id.settlement_unit_id or rec.settlement_id.partner_id
                if rec.settlement_id
                else self.env["res.partner"]
            )
            if (
                contract.partner_id
                and rec.partner_id
                and contract.partner_id != rec.partner_id
                and settlement_partner != rec.partner_id
            ):
                raise ValidationError(_("合同往来单位必须与付款/收款申请往来单位一致；结算单明确指定结算单位的除外。"))
            if contract.currency_id and rec.currency_id and contract.currency_id != rec.currency_id:
                raise ValidationError(_("合同币种必须与付款/收款申请币种一致。"))

    @api.constrains(
        "contract_id",
        "settlement_id",
        "material_settlement_id",
        "rental_settlement_id",
        "subcontract_settlement_id",
        "project_id",
        "outflow_line_ids",
    )
    def _check_payment_execution_basis_contract(self):
        execution_model = self.env["sc.payment.execution"]
        for request in self.filtered(lambda rec: rec.type == "pay"):
            execution_model._payment_basis_contracts(request)
            executions = execution_model.search(
                [("payment_request_id", "=", request.id)]
            )
            for execution in executions:
                execution._normalize_payment_relation_values({}, current=execution)

    def _check_settlement_remaining_amount(self, evaluation_cache=None):
        """防超付额度硬校验：提交/审批前必须满足结算额度（排除本申请）。"""
        for rec in self:
            settle = rec.settlement_id
            if rec.type != "pay" or not settle:
                continue
            metrics = opm.compute_payment_payable_excluding_self(rec, evaluation_cache=evaluation_cache)
            payable = metrics["payable"]
            precision = metrics["precision"]
            amount = rec.amount or 0.0
            if float_compare(payable, 0.0, precision_rounding=precision) <= 0:
                raise_guard(
                    "P0_PAYMENT_OVER_BALANCE",
                    f"付款申请[{rec.display_name}]",
                    "提交/审批付款申请",
                    reasons=self._payment_amount_feedback_items(
                        "P0_PAYMENT_OVER_BALANCE",
                        [f"结算单剩余额度不足（剩余额度：{payable}）"],
                    ),
                    hints=["请先调整结算金额或降低付款金额"],
                )
            if float_compare(amount, payable, precision_rounding=precision) == 1:
                raise_guard(
                    "P0_PAYMENT_OVER_BALANCE",
                    f"付款申请[{rec.display_name}]",
                    "提交/审批付款申请",
                    reasons=self._payment_amount_feedback_items(
                        "P0_PAYMENT_OVER_BALANCE",
                        [f"申请金额 {amount} 超过结算单剩余额度 {payable}"],
                    ),
                    hints=["请降低付款金额或拆分付款申请"],
                )

    def _check_not_overpay_settlement(self, evaluation_cache=None):
        """
        防超付硬校验：付款金额不得超过结算单可付余额。
        """
        for rec in self:
            if rec.type != "pay":
                continue
            if rec.settlement_id:
                metrics = opm.compute_payment_payable_excluding_self(rec, evaluation_cache=evaluation_cache)
                payable = metrics["payable"]
                precision = metrics["precision"]
                amount = rec.amount or 0.0
                if float_compare(amount, payable, precision_rounding=precision) == 1:
                    raise_guard(
                        "P0_PAYMENT_OVER_BALANCE",
                        f"付款申请[{rec.display_name}]",
                        "提交/审批付款申请",
                        reasons=self._payment_amount_feedback_items(
                            "P0_PAYMENT_OVER_BALANCE",
                            [f"付款金额 {amount} 超出结算单可付余额 {payable}"],
                        ),
                        hints=["请降低付款金额或先调整结算单余额"],
                    )
                continue
            settlement_amounts = {}
            for line in rec.outflow_line_ids.filtered("settlement_id"):
                settlement_amounts[line.settlement_id.id] = (
                    settlement_amounts.get(line.settlement_id.id, 0.0) + (line.current_pay_amount or 0.0)
                )
            if not settlement_amounts:
                continue
            for settlement in rec.env["sc.settlement.order"].browse(settlement_amounts.keys()):
                amount = settlement_amounts.get(settlement.id, 0.0)
                metrics = opm.compute_settlement_reservable_excluding_request(rec, settlement, amount)
                payable = metrics["payable"]
                precision = metrics["precision"]
                if float_compare(amount, payable, precision_rounding=precision) == 1:
                    raise_guard(
                        "P0_PAYMENT_OVER_BALANCE",
                        f"付款申请[{rec.display_name}]",
                        "提交/审批付款申请",
                        reasons=self._payment_amount_feedback_items(
                            "P0_PAYMENT_OVER_BALANCE",
                            [
                                f"明细结算单[{settlement.display_name}]付款金额 "
                                f"{amount} 超出可付余额 {payable}"
                            ],
                        ),
                        hints=["请降低付款金额或先调整结算单余额"],
                    )

    def _material_settlement_requested_amount_excluding_self(self):
        self.ensure_one()
        settlement = self.material_settlement_id
        if not settlement:
            return 0.0
        domain = [
            ("material_settlement_id", "=", settlement.id),
            ("type", "=", "pay"),
            ("state", "not in", ("draft", "rejected", "cancel")),
            ("id", "!=", self.id),
        ]
        data = self.sudo().read_group(domain, ["amount:sum"], [])
        return data[0].get("amount_sum", data[0].get("amount", 0.0)) if data else 0.0

    def _ensure_material_settlement_readable(self, rec, settlement):
        try:
            settlement.check_access_rights("read")
            settlement.check_access_rule("read")
        except AccessError:
            raise_guard(
                "P0_MATERIAL_SETTLEMENT_NOT_READABLE",
                f"付款申请[{rec.display_name}]",
                "提交/审批材料付款申请",
                reasons=[_("当前账号无权核验关联材料结算")],
                hints=[_("请联系材料负责人补充项目范围，或由有权限的财务人员办理")],
            )

    def _check_material_settlement_remaining_amount(self):
        for rec in self:
            settlement = rec.material_settlement_id
            if rec.type != "pay" or not settlement:
                continue
            self._ensure_material_settlement_readable(rec, settlement)
            if settlement.state != "confirmed":
                raise_guard(
                    "P0_MATERIAL_SETTLEMENT_NOT_CONFIRMED",
                    f"付款申请[{rec.display_name}]",
                    "提交/审批材料付款申请",
                    reasons=[_("材料结算单未确认")],
                    hints=[_("请先确认材料结算单")],
                )
            if rec._payment_force_block_enabled("P0_MATERIAL_PAYMENT_OVER_BALANCE"):
                rec._check_material_settlement_balance_risk()

    def _check_material_settlement_balance_risk(self):
        for rec in self:
            settlement = rec.material_settlement_id
            if rec.type != "pay" or not settlement:
                continue
            self._ensure_material_settlement_readable(rec, settlement)
            precision = rec.currency_id.rounding if rec.currency_id else 0.01
            requested = rec._material_settlement_requested_amount_excluding_self()
            payable = (settlement.amount_total or 0.0) - (requested or 0.0)
            amount = rec.amount or 0.0
            if float_compare(payable, 0.0, precision_rounding=precision) <= 0:
                raise_guard(
                    "P0_MATERIAL_PAYMENT_OVER_BALANCE",
                    f"付款申请[{rec.display_name}]",
                    "提交/审批材料付款申请",
                    reasons=self._payment_amount_feedback_items(
                        "P0_MATERIAL_PAYMENT_OVER_BALANCE",
                        [f"材料结算剩余可申请金额不足（剩余：{payable}）"],
                    ),
                    hints=[_("请先撤销多余付款申请或调整本次申请金额")],
                )
            if float_compare(amount, payable, precision_rounding=precision) == 1:
                raise_guard(
                    "P0_MATERIAL_PAYMENT_OVER_BALANCE",
                    f"付款申请[{rec.display_name}]",
                    "提交/审批材料付款申请",
                    reasons=self._payment_amount_feedback_items(
                        "P0_MATERIAL_PAYMENT_OVER_BALANCE",
                        [
                            f"本次申请金额 {amount} 超过材料结算剩余可申请金额 "
                            f"{payable}"
                        ],
                    ),
                    hints=[_("请降低付款金额或拆分到后续付款申请")],
                )

    def _compute_is_overpay_risk(self):
        """用于 UI 高亮：金额 > 可付余额 时标记风险。"""
        for rec in self:
            if rec.type != "pay":
                rec.is_overpay_risk = False
                continue
            if rec.material_settlement_id:
                precision = rec.currency_id.rounding if rec.currency_id else 0.01
                payable = (rec.material_settlement_id.amount_total or 0.0) - (
                    rec._material_settlement_requested_amount_excluding_self() or 0.0
                )
                rec.is_overpay_risk = float_compare(rec.amount or 0.0, payable, precision_rounding=precision) == 1
                continue
            if not rec.settlement_id:
                settlement_amounts = {}
                for line in rec.outflow_line_ids.filtered("settlement_id"):
                    settlement_amounts[line.settlement_id.id] = (
                        settlement_amounts.get(line.settlement_id.id, 0.0) + (line.current_pay_amount or 0.0)
                    )
                if not settlement_amounts:
                    rec.is_overpay_risk = False
                    continue
                risk = False
                for settlement in rec.env["sc.settlement.order"].browse(settlement_amounts.keys()):
                    amount = settlement_amounts.get(settlement.id, 0.0)
                    try:
                        metrics = opm.compute_settlement_reservable_excluding_request(rec, settlement, amount)
                    except ValidationError:
                        risk = True
                        break
                    payable = metrics["payable"]
                    precision = metrics["precision"]
                    if float_compare(amount, payable, precision_rounding=precision) == 1:
                        risk = True
                        break
                rec.is_overpay_risk = risk
                continue
            try:
                metrics = opm.compute_payment_payable_excluding_self(rec)
            except ValidationError:
                rec.is_overpay_risk = True
                continue
            payable = metrics["payable"]
            precision = metrics["precision"]
            rec.is_overpay_risk = float_compare(rec.amount or 0.0, payable, precision_rounding=precision) == 1

    def _check_submission_prerequisites(self):
        """Read-only prerequisites shared by preview and the locked submit action."""
        for rec in self:
            business_record = rec.sudo()
            # Native detail validation owns its exception class and message.
            business_record._check_detail_amount_consistency()
            blocking = [
                row for row in business_record._workflow_business_blockers(
                    {"submit"}, include_advisories=False, include_detail=False
                )
                if row.get("blocking") is True
            ]
            if blocking:
                raise UserError(blocking[0]["message"])
            # R10: Overpay is handled as a soft advisory via _collect_payment_advisories,
            # not as a hard guard at submit. The advisory system allows override when
            # force_block_enabled is False (default).
            continue

    def _workflow_business_blockers(
        self,
        action_keys=None,
        *,
        include_advisories=True,
        include_detail=True,
    ):
        """Model-owned availability facts shared by contract and execution."""
        self.ensure_one()
        business_record = self.sudo()
        keys = {str(key or "").strip() for key in (action_keys or {"submit", "approve", "done"})}
        gates = []

        def add(code, message, keys_for_gate, *, blocking=True, severity="block"):
            action_keys = sorted(str(key) for key in keys_for_gate if key in keys)
            if not action_keys:
                return
            gates.append({
                "reasonCode": str(code or "").strip() or "PAYMENT_BUSINESS_RULE_FAILED",
                "message": str(
                    self._payment_amount_feedback_message(
                        code,
                        str(message or "").strip() or "付款申请当前不可执行。",
                    )
                ),
                "actionKeys": action_keys,
                "blocking": bool(blocking),
                "severity": severity,
            })

        if keys & {"submit", "approve"}:
            if include_detail:
                try:
                    business_record._check_detail_amount_consistency()
                except (UserError, ValidationError) as exc:
                    add("PAYMENT_DETAIL_AMOUNT_INCONSISTENT", str(exc), {"submit", "approve"})
        if "submit" in keys:
            if not business_record.project_id:
                add("PAYMENT_MISSING_PROJECT", "付款/收款申请必须关联项目。", {"submit"})
            if (business_record.amount or 0.0) <= 0:
                add("PAYMENT_INVALID_AMOUNT", "申请金额必须大于 0。", {"submit"})
            if not business_record._has_payment_basis():
                add(
                    "PAYMENT_MISSING_BASIS",
                    "请先选择关联合同或结算单后再提交付款/收款申请。",
                    {"submit"},
                )
            if business_record.state not in self._payment_action_source_states("submit"):
                add(
                    "PAYMENT_SUBMIT_STATE_INVALID",
                    "只有草稿或已驳回的付款/收款申请可以提交审批。",
                    {"submit"},
                )
            guidance = business_record._native_submit_action_guidance()
            if guidance.get("blocking"):
                add(
                    guidance.get("reason_code") or "PAYMENT_SUBMIT_BLOCKED",
                    guidance.get("message"),
                    {"submit"},
                )
            canceled_settlements = business_record._linked_settlement_orders().filtered(
                lambda settlement: settlement.state == "cancel"
            )
            if canceled_settlements:
                add(
                    "PAYMENT_SETTLEMENT_CANCELLED",
                    "已作废结算单不能作为付款申请依据：%s" % ", ".join(
                        canceled_settlements.mapped("display_name")
                    ),
                    {"submit"},
                )
            if (
                business_record.contract_id
                and business_record.contract_id.state == "cancel"
            ):
                add("PAYMENT_CONTRACT_CANCELLED", "关联合同已取消，不能提交付款/收款申请。", {"submit"})
        if keys & {"submit", "approve"}:
            try:
                business_record._check_material_settlement_remaining_amount()
            except (UserError, ValidationError) as exc:
                text = str(exc)
                matched = re.search(r"\[SC_GUARD:([A-Z0-9_]+)\]", text)
                add(
                    matched.group(1) if matched else "PAYMENT_MATERIAL_SETTLEMENT_BLOCKED",
                    text,
                    {"submit", "approve"},
                )

        if include_advisories and keys & {"submit", "approve"} and self.type == "pay":
            for action_key in sorted(keys & {"submit", "approve"}):
                for advisory in business_record._collect_payment_advisories(action_key):
                    add(
                        advisory.get("reason_code"),
                        advisory.get("message"),
                        {action_key},
                        blocking=advisory.get("force_block_enabled") is True,
                        severity="block" if advisory.get("force_block_enabled") is True else "warn",
                    )

        if "done" in keys:
            if self.type == "pay":
                add(
                    "PAYMENT_EXECUTION_REQUIRED",
                    "付款申请必须通过专业付款登记完成实付；请生成付款登记，完成审批、付款账户确认和已付款登记。",
                    {"done"},
                )
            elif self.type == "receive":
                add(
                    "RECEIPT_EXECUTION_REQUIRED",
                    "收款申请必须通过专业收款登记完成入账；请生成收款登记并由财务执行“登记收款”。",
                    {"done"},
                )
            elif self.state != "approved":
                add(
                    "PAYMENT_GUARD_NOT_READY",
                    "当前状态为 %s，不能完成付款申请。" % self.state,
                    {"done"},
                )

        return gates

    def action_submit(self):
        if not self._has_submit_access():
            raise ValidationError(_("你没有提交付款/收款申请的权限。"))
        self._lock_funding_submission_scope()
        self._lock_settlement_submission_scope()
        advisory_result = {}
        funding_evaluation_cache = {}
        for rec in self:
            rec._check_submission_prerequisites()
            advisory_result[rec.id] = rec._handle_payment_advisories(
                "提交付款申请",
                rec._collect_payment_advisories(
                    "submit", evaluation_cache=funding_evaluation_cache
                ),
            )
        self.with_context(payment_soft_gate=True)._enforce_batch_funding_submit_gate(
            evaluation_cache=funding_evaluation_cache
        )
        for rec in self:
            submitted = rec.sudo()
            before = submitted._snapshot_audit_payload()
            # The action has already enforced submit capability, record readability,
            # business scope and all business guards.  Keep the authoritative state
            # change, audit and tier initialization in one elevated service segment;
            # sudo mode preserves the initiating uid while avoiding a post-transition
            # record-rule intersection from breaking the approved workflow action.
            transition_values = {"state": "submit", "reject_reason": False}
            if rec.type == "pay" and not rec.funding_baseline_id:
                binding = rec._optional_funding_baseline_binding()
                if binding:
                    transition_values["funding_baseline_id"] = binding.id
            submitted.with_context(
                allow_transition=True,
                payment_soft_gate=True,
                _sc_funding_baseline_binding_token=_FUNDING_BINDING_TOKEN,
            ).write(transition_values)
            after = submitted._snapshot_audit_payload()
            submitted._audit_transition("payment_submitted", before, after, action_name="action_submit")
        submitted_records = self.sudo()
        submitted_records.invalidate_recordset()
        for rec in submitted_records:
            rec._route_submitted_approval()
        return {"warnings": advisory_result}

    def _route_submitted_approval(self):
        """Called only by submission after its access, scope and business checks."""
        self.ensure_one()
        if self.state != "submit":
            raise UserError(_("只有已提交的付款/收款申请可以初始化审批。"))
        company = self.company_id or self.env.company
        record = self.with_company(company).with_context(allowed_company_ids=[company.id])
        policy = self.env["sc.approval.policy"]
        if policy._start_submission_review(record):
            record._message_post_non_blocking(_("付款/收款申请已提交，进入审批流程。"))
        else:
            record.with_context(
                _sc_automatic_approval_token=_AUTOMATIC_APPROVAL_TOKEN,
            )._complete_payment_approval(automatic=True)

    def action_approve(self):
        """Compatibility entry; no independent state-changing approval path."""
        return self.action_approval_decision()

    def action_approval_decision(self):
        """Approve the existing review chain; absent reviews never grant approval."""
        self._assert_finance_approve_access()
        result = None
        for rec in self:
            if rec.state not in rec._payment_action_source_states("approve"):
                continue
            rec._check_detail_amount_consistency()
            review_status = rec._payment_review_status("approve")
            if not review_status:
                raise UserError(_("当前申请没有有效审批实例，请检查审批配置并重新提交。"))
            if review_status == "pending":
                if not rec._has_payment_review_action_access("approve"):
                    raise AccessError(_("当前用户不是本审批步骤的审批人。"))
                rec._check_material_settlement_remaining_amount()
                rec._handle_payment_advisories("审批付款申请", rec._collect_payment_advisories("approve"))
            action = self.env["sc.approval.policy"]._approve_submission_review(rec)
            if action:
                result = action
            # OCA may finish through its callback; this is also safe if that
            # callback already advanced the record. Partial approval stays put.
            if rec.validation_status == "validated":
                rec._complete_payment_approval()
            elif rec.validation_status not in ("waiting", "pending"):
                raise_guard("PAYMENT_TIER_INCOMPLETE", f"付款申请[{rec.display_name}]",
                            "审批付款申请", reasons=[f"validation_status={rec.validation_status}"])
        return result or {}

    def action_set_approved(self):
        """Historical callers use the same approval decision as the product UI."""
        return self.action_approval_decision()

    def action_done(self):
        if not self._has_payment_done_access():
            raise ValidationError(_("你没有完成付款/收款申请的权限。"))
        advisory_result = {}
        for rec in self:
            blocking = [
                row for row in rec._workflow_business_blockers({"done"})
                if row.get("blocking") is True
            ]
            if blocking:
                raise UserError(blocking[0]["message"])
            # R10: overpay handled as advisory via _handle_payment_advisories
            rec._check_material_settlement_remaining_amount()
            advisory_result[rec.id] = rec._handle_payment_advisories(
                "完成付款申请",
                rec._collect_payment_advisories("done"),
            )
        for rec in self:
            before = rec._snapshot_audit_payload()
            rec.with_context(allow_transition=True, payment_soft_gate=True).write({"state": "done"})
            after = rec._snapshot_audit_payload()
            rec._audit_transition("payment_paid", before, after, action_name="action_done")
        return {"warnings": advisory_result}

    def _ensure_payment_ledger(self, amount=None, paid_at=None, ref=None, note=None, execution=None):
        self.ensure_one()
        if not self.env.su and not (
            self.env.user.has_group("smart_construction_core.group_sc_cap_finance_user")
            or self.env.user.has_group("smart_construction_core.group_sc_cap_finance_manager")
        ):
            raise AccessError(_("你没有通过付款执行生成付款台账的能力。"))
        Ledger = self.env["payment.ledger"].with_context(
            payment_soft_gate=bool(self.env.context.get("payment_soft_gate")),
        )
        self.env.cr.execute("SELECT id FROM payment_request WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset()
        self._assert_unambiguous_posted_payment_history()
        existing_domain = [("payment_request_id", "=", self.id), ("state", "=", "posted")]
        if execution:
            if execution.payment_request_id != self:
                raise UserError(_("付款登记与付款申请不一致，不能生成台账。"))
            existing_domain.append(("payment_execution_id", "=", execution.id))
        else:
            existing_domain.append(("payment_execution_id", "=", False))
        existing = Ledger.search(existing_domain, limit=1)
        if existing:
            return existing
        vals = {
            "payment_request_id": self.id,
            "amount": amount if amount is not None else (self.amount or 0.0),
            "paid_at": paid_at or fields.Datetime.now(),
            "payment_execution_id": execution.id if execution else False,
        }
        if ref:
            vals["ref"] = ref
        if note:
            vals["note"] = note
        return Ledger._create_authoritative(vals)

    def _claim_terminal_cash_source(self, source):
        """Serialize and reserve one request for exactly one terminal cash source."""
        self.ensure_one()
        source.ensure_one()
        self.env.cr.execute("SELECT id FROM payment_request WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(
            [
                "state",
                "company_id",
                "currency_id",
                "project_id",
                "partner_id",
                "terminal_cash_source_model",
                "terminal_cash_source_res_id",
            ]
        )
        identity_errors = self._terminal_cash_source_identity_errors(source)
        if identity_errors:
            raise UserError(_("现金来源不能认领付款/收款申请：%s") % "；".join(identity_errors))
        source_res_id = source.id if isinstance(source.id, int) else 0
        if self.terminal_cash_source_model:
            same_bound_source = (
                self.terminal_cash_source_model == source._name
                and source_res_id > 0
                and self.terminal_cash_source_res_id == source_res_id
            )
            if same_bound_source:
                return True
            raise UserError(_("同一付款/收款申请只能归属于一张终态现金来源单据。"))
        terminal_sources = (
            (
                "sc.receipt.income",
                [("state", "in", ("received", "legacy_confirmed"))],
            ),
            (
                "sc.expense.claim",
                [
                    ("state", "in", ("done", "legacy_confirmed")),
                    ("financial_flow", "in", ("cash_in", "cash_out")),
                ],
            ),
        )
        for model_name, terminal_domain in terminal_sources:
            domain = [("payment_request_id", "=", self.id)] + terminal_domain
            if source._name == model_name and isinstance(source.id, int):
                domain.append(("id", "!=", source.id))
            if self.env[model_name].sudo().search_count(domain):
                raise UserError(_("同一付款/收款申请只能归属于一张终态现金来源单据。"))
        if self.state == "done" and source.source_origin != "legacy":
            raise UserError(_("付款/收款申请已由其他办理链完成，不能再次认领现金事实。"))
        self.with_context(
            _sc_terminal_cash_source_claim_token=_TERMINAL_CASH_SOURCE_CLAIM_TOKEN
        ).write(
            {
                "terminal_cash_source_model": source._name,
                "terminal_cash_source_res_id": source_res_id,
            }
        )
        self.flush_recordset(
            ["terminal_cash_source_model", "terminal_cash_source_res_id"]
        )
        return True

    def _terminal_cash_source_identity_errors(self, source):
        """Return exact semantic-identity gaps for a terminal cash-source claim.

        This predicate is deliberately stricter than the source document's
        general validity checks.  Claiming a request creates an immutable cash
        ownership relation, so missing identity is quarantined instead of
        inferred from whichever side happens to be populated.
        """
        self.ensure_one()
        source.ensure_one()
        errors = []
        supported_models = {"sc.receipt.income", "sc.expense.claim"}
        if source._name not in supported_models:
            return [_('不支持的现金来源模型“%s”') % source._name]
        if not source.project_id or source.project_id != self.project_id:
            errors.append(_("项目不一致或缺失"))
        if not source.company_id or source.company_id != self.company_id:
            errors.append(_("公司不一致或缺失"))
        if not source.currency_id or source.currency_id != self.currency_id:
            errors.append(_("币种不一致或缺失"))
        if not source.partner_id or not self.partner_id or source.partner_id != self.partner_id:
            errors.append(_("往来单位不一致或缺失"))
        if source._name == "sc.receipt.income":
            if self.type != "receive":
                errors.append(_("收款登记只能认领收款申请"))
            if not source.contract_id or not self.contract_id or source.contract_id != self.contract_id:
                errors.append(_("收款合同不一致或缺失"))
        else:
            expected_type = source._expected_payment_request_type()
            if source.financial_flow not in {"cash_in", "cash_out"}:
                errors.append(_("费用来源不是受支持的现金流入或流出事实"))
            if expected_type not in {"receive", "pay"} or expected_type != self.type:
                errors.append(_("费用资金方向与申请类型不一致"))
        return errors

    def _bind_terminal_cash_source(self, source):
        """Replace an in-transaction reservation with its immutable source id."""
        self.ensure_one()
        source.ensure_one()
        if not isinstance(source.id, int):
            raise UserError(_("终态现金来源必须先持久化后才能完成绑定。"))
        self.env.cr.execute("SELECT id FROM payment_request WHERE id = %s FOR UPDATE", [self.id])
        self.invalidate_recordset(
            ["terminal_cash_source_model", "terminal_cash_source_res_id"]
        )
        if self.terminal_cash_source_model != source._name:
            raise UserError(_("终态现金来源模型与申请认领记录不一致。"))
        if self.terminal_cash_source_res_id not in (0, source.id):
            raise UserError(_("同一付款/收款申请只能绑定一张终态现金来源单据。"))
        if self.terminal_cash_source_res_id == source.id:
            return True
        self.with_context(
            _sc_terminal_cash_source_claim_token=_TERMINAL_CASH_SOURCE_CLAIM_TOKEN
        ).write({"terminal_cash_source_res_id": source.id})
        self.flush_recordset(["terminal_cash_source_res_id"])
        return True

    def _ensure_treasury_ledger(self, amount=None, date=None, note=None):
        self.ensure_one()
        if self.type != "receive":
            raise UserError(_("只有收款申请可以生成收入资金台账。"))
        Ledger = self.env["sc.treasury.ledger"]
        existing = Ledger.search([("payment_request_id", "=", self.id)], limit=1)
        if existing:
            return existing._assert_authoritative_match(
                {
                    "date": date or existing.date or fields.Date.context_today(self),
                    "project_id": self.project_id.id,
                    "company_id": self.company_id.id,
                    "partner_id": self.partner_id.id,
                    "settlement_id": self.settlement_id.id or False,
                    "payment_request_id": self.id,
                    "direction": "in",
                    "amount": amount if amount is not None else (self.amount or 0.0),
                    "currency_id": self.currency_id.id,
                    "normalization_state": "normalized",
                    "state": "posted",
                    "source_model": self._name,
                    "source_res_id": self.id,
                }
            )
        partner = self.partner_id
        if not partner:
            raise UserError(_("收款申请未选择往来单位，不能生成资金台账。"))
        vals = {
            "date": date or fields.Date.context_today(self),
            "project_id": self.project_id.id,
            "partner_id": partner.id,
            "settlement_id": self.settlement_id.id or False,
            "payment_request_id": self.id,
            "source_model": self._name,
            "source_res_id": self.id,
            "direction": "in",
            "amount": amount if amount is not None else (self.amount or 0.0),
            "currency_id": self.currency_id.id,
            "note": note,
        }
        return Ledger._create_authoritative(vals)

    def action_cancel(self):
        has_finance_cancel_access = self.env.user.has_group("smart_construction_core.group_sc_cap_finance_manager")
        if not has_finance_cancel_access:
            raise ValidationError(_("你没有取消付款/收款申请的权限。"))
        for rec in self:
            if rec.state in ("done", "cancel"):
                raise_guard(
                    "PAYMENT_CANCEL_INVALID_STATE",
                    f"付款/收款申请[{rec.display_name}]",
                    _("取消付款/收款申请"),
                    reasons=[_("已完成或已取消的付款/收款申请不能直接取消。")],
                    hints=[_("已付款执行请先从付款执行单撤销；已收款入账需走后续冲销/红冲流程。")],
                )
            payment_ledger_count = self.env["payment.ledger"].sudo().search_count(
                [("payment_request_id", "=", rec.id), ("state", "=", "posted")]
            )
            treasury_ledger_count = self.env["sc.treasury.ledger"].sudo().search_count(
                [("payment_request_id", "=", rec.id), ("state", "!=", "void")]
            )
            if payment_ledger_count or treasury_ledger_count:
                raise_guard(
                    "PAYMENT_CANCEL_LEDGER_EXISTS",
                    f"付款/收款申请[{rec.display_name}]",
                    _("取消付款/收款申请"),
                    reasons=[_("当前申请已生成付款或资金台账，不能直接取消。")],
                    hints=[_("请先按对应业务链路撤销付款执行或办理收款冲销，保持台账可追溯。")],
                )
            before = rec._snapshot_audit_payload()
            rec.with_context(allow_transition=True).write({"state": "cancel"})
            after = rec._snapshot_audit_payload()
            rec._audit_transition("payment_cancelled", before, after, action_name="action_cancel")

    def _check_state_from_condition(self):
        self.ensure_one()
        parent = getattr(super(), "_check_state_from_condition", None)
        base_ok = parent() if parent else False
        return base_ok or self.state == "submit"

    def action_on_tier_approved(self):
        return self._complete_payment_approval()

    def _complete_payment_approval(self, automatic=False):
        for rec in self:
            if rec.state not in ("submit", "approve"):
                continue
            rec._check_detail_amount_consistency()
            if automatic:
                if self.env.context.get("_sc_automatic_approval_token") is not _AUTOMATIC_APPROVAL_TOKEN:
                    raise AccessError(_("自动批准只能由已校验的提交状态转换执行。"))
            elif not rec.review_ids or rec.validation_status != "validated":
                # A callback can run after an intermediate tier. Only the full
                # existing chain, never the current configuration, can finish it.
                continue
            # R10: overpay handled as advisory via _handle_payment_advisories
            rec._check_material_settlement_remaining_amount()
            advisories = rec._collect_payment_advisories("approve")
            if advisories:
                lines = [
                    "- %s" % str(item.get("message") or item.get("reason_code") or "").strip()
                    for item in advisories
                    if str(item.get("message") or item.get("reason_code") or "").strip()
                ]
                if lines:
                    rec._message_post_non_blocking(_("付款申请审批风险提示：\n%s") % "\n".join(lines))
            before = rec._snapshot_audit_payload()
            rec.with_context(
                allow_transition=True,
                payment_soft_gate=True,
                tier_validation_callback=True,
            ).write({"state": "approved"})
            after = rec._snapshot_audit_payload()
            rec._audit_transition("payment_approved", before, after, action_name="action_submit" if automatic else "action_on_tier_approved")
            rec._message_post_non_blocking(_("付款/收款申请提交自动通过（未配置审批）。") if automatic else _("付款/收款申请审批通过。"))

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return False

    def action_approval_reject(self, reason=None):
        """Record a real reviewer decision before advancing the business state."""
        self._assert_finance_approve_access()
        self.ensure_one()
        reason = str(reason or "").strip()
        if not reason:
            raise UserError(_("审批驳回必须填写原因。"))
        if self._payment_review_status("reject") != "pending":
            raise UserError(_("只有审批中的付款/收款申请可以驳回。"))
        if not self._has_payment_review_action_access("reject"):
            raise AccessError(_("当前用户不是本审批步骤的审批人。"))
        self.env["sc.approval.policy"]._reject_submission_review(self, reason=reason)
        self.action_on_tier_rejected()
        return {}

    def action_on_tier_rejected(self, reason=None):
        for rec in self:
            if rec.state not in ("submit", "approve"):
                continue
            if not rec.review_ids or rec.validation_status != "rejected":
                # A public callback is not permission to fabricate rejection.
                continue
            reason = reason or rec._get_tier_reject_reason()
            if not reason:
                raise_guard(
                    "AUDIT_REASON_REQUIRED",
                    f"付款申请[{rec.display_name}]",
                    "审批驳回",
                    reasons=["reason is required"],
                )
            before = rec._snapshot_audit_payload()
            rec.with_context(allow_transition=True).write(
                {"state": "rejected", "reject_reason": reason}
            )
            after = rec._snapshot_audit_payload()
            rec._audit_transition(
                "payment_rejected",
                before,
                after,
                reason=reason,
                require_reason=True,
                action_name="action_on_tier_rejected",
            )
            rec._message_post_non_blocking(_("付款/收款申请审批驳回：%s") % reason)
