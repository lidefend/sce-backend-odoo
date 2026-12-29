# -*- coding: utf-8 -*-
from uuid import uuid4

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


# The parent validates its complete x2many update, after intermediate child writes.
_APPROVAL_STEP_BATCH = object()


class ScApprovalPolicy(models.Model):
    _name = "sc.approval.policy"
    _description = "业务审批规则"
    _inherit = ["mail.thread", "mail.activity.mixin", "sc.delete.guard.mixin"]
    _order = "sequence, id"
    _runtime_authority = "base_tier_validation"
    BUSINESS_MODEL_SELECTION = [
        ("sc.business.role.change", "角色授权调整"),
        ("sc.project.document", "工程资料"),
        ("tender.doc.purchase", "投标文件购买申请"),
        ("tender.guarantee", "投标保证金"),
        ("sc.output.invoice.adjustment", "销项变更登记"),
        ("project.project", "项目立项"),
        ("project.task", "项目任务"),
        ("construction.contract", "项目合同"),
        ("sc.general.contract", "一般合同（公司）"),
        ("sc.contract.change", "合同变更"),
        ("sc.site.variation", "工程签证与现场变更"),
        ("sc.contract.event", "合同履约事件"),
        ("sc.plan", "计划"),
        ("sc.plan.report", "计划汇报"),
        ("sc.plan.version", "计划版本"),
        ("sc.construction.diary", "施工日志"),
        ("sc.tax.deduction.registration", "抵扣登记"),
        ("project.material.plan", "物资计划"),
        ("sc.material.outbound", "材料出库/损耗"),
        ("sc.material.inbound", "材料入库"),
        ("sc.material.acceptance", "材料验收"),
        ("sc.material.purchase.request", "材料采购申请"),
        ("sc.material.rfq", "材料询比价"),
        ("sc.equipment.plan", "设备计划"),
        ("sc.equipment.request", "设备申请"),
        ("sc.labor.plan", "劳务计划"),
        ("sc.subcontract.plan", "分包计划"),
        ("sc.subcontract.request", "分包申请"),
        ("sc.subcontract.settlement", "分包结算"),
        ("sc.safety.plan", "安全施工方案"),
        ("sc.safety.disclosure", "安全交底"),
        ("sc.material.rental.plan", "材料租赁计划"),
        ("sc.material.rental.order", "材料租赁单"),
        ("sc.material.rental.settlement", "材料租赁结算"),
        ("sc.labor.request", "劳务申请"),
        ("sc.labor.settlement", "劳务结算"),
        ("sc.labor.usage", "劳务用工"),
        ("sc.attendance.checkin", "考勤记录"),
        ("sc.equipment.usage", "机械台班登记"),
        ("sc.equipment.settlement", "设备结算"),
        ("sc.material.settlement", "材料结算"),
        ("purchase.order", "采购订单"),
        ("sc.settlement.order", "结算单"),
        ("payment.request", "付款/收款申请"),
        ("sc.expense.claim", "费用/保证金"),
        ("sc.receipt.income", "收款登记"),
        ("sc.payment.execution", "付款执行"),
        ("sc.invoice.registration", "发票登记"),
        ("sc.financing.loan", "融资借款"),
        ("sc.self.funding.registration", "自筹垫付/退回"),
        ("sc.treasury.reconciliation", "资金对账"),
        ("sc.settlement.adjustment", "结算调整"),
    ]
    APPROVAL_SCOPE_GROUP_XMLIDS = {
        "executive": "smart_construction_core.group_sc_cap_executive_approver",
        "business_admin": "smart_construction_core.group_sc_cap_configuration_approver",
        "operation_user": "smart_construction_core.group_sc_cap_contract_user",
        "partner_manager": "smart_construction_core.group_sc_cap_contact_manager",
        "project_user": "smart_construction_core.group_sc_cap_project_user",
        "project_manager": "smart_construction_core.group_sc_cap_project_manager",
        "material_manager": "smart_construction_core.group_sc_cap_material_manager",
        "purchase_manager": "smart_construction_core.group_sc_cap_purchase_manager",
        "finance_manager": "smart_construction_core.group_sc_cap_finance_manager",
        "finance_user": "smart_construction_core.group_sc_cap_finance_user",
        "temporary_finance": "smart_construction_core.group_sc_cap_finance_read",
        "contract_manager": "smart_construction_core.group_sc_cap_contract_manager",
        "contract_user": "smart_construction_core.group_sc_cap_contract_user",
        "cost_manager": "smart_construction_core.group_sc_cap_cost_manager",
        "cost_user": "smart_construction_core.group_sc_cap_cost_user",
        "settlement_manager": "smart_construction_core.group_sc_cap_settlement_manager",
        "settlement_user": "smart_construction_core.group_sc_cap_settlement_user",
    }
    APPROVAL_SCOPE_LABELS = {
        "executive": "管理层审核人",
        "business_admin": "配置审批执行人",
        "operation_user": "经营审核人",
        "partner_manager": "客商资料审核人",
        "project_user": "项目部/工程部经办",
        "project_manager": "项目经理审批资格",
        "material_manager": "物资审核人",
        "purchase_manager": "采购审核人",
        "finance_user": "财务经办人",
        "finance_manager": "财务审核人",
        "temporary_finance": "受限财务",
        "contract_user": "合同经办人",
        "contract_manager": "合同审核人",
        "cost_user": "成本经办人",
        "cost_manager": "成本审核人",
        "settlement_user": "结算经办人",
        "settlement_manager": "结算审核人",
    }

    name = fields.Char(required=True, tracking=True, string="业务名称")
    code = fields.Char(
        required=True, index=True, tracking=True, string="规则编码",
        default=lambda self: f"custom_approval_policy_{uuid4().hex}",
    )
    active = fields.Boolean(default=True, tracking=True, string="规则有效")
    sequence = fields.Integer(default=10, index=True, string="顺序")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, index=True, string="公司")

    target_model = fields.Selection(
        selection=BUSINESS_MODEL_SELECTION,
        required=True,
        index=True,
        tracking=True,
        string="业务单据",
        default=False,
    )
    model_name = fields.Char(compute="_compute_model_name", store=True, index=True, string="技术模型")
    approval_required = fields.Boolean(default=True, tracking=True, string="启用审批")
    trigger = fields.Selection(
        [("submit", "提交时"), ("confirm", "确认时"), ("sign", "签署时"), ("manual", "手动触发")],
        default="submit",
        required=True,
        tracking=True,
        string="触发时点",
    )
    mode = fields.Selection(
        [("none", "无需审核"), ("single", "单级审核"), ("linear", "多级顺序审核")],
        default="single",
        required=True,
        tracking=True,
        string="审核方式",
    )
    runtime_state = fields.Selection(
        [
            ("tier_validation", "已接入分级审批"),
            ("document_state", "按单据状态按钮执行"),
            ("policy_only", "仅配置规则"),
        ],
        default="policy_only",
        required=True,
        tracking=True,
        string="执行状态",
    )
    manager_scope_key = fields.Selection(
        selection="_selection_approval_scope",
        compute="_compute_manager_scope_key",
        inverse="_inverse_manager_scope_key",
        store=True,
        readonly=False,
        tracking=True,
        string="默认审批岗位",
    )
    manager_group_id = fields.Many2one("res.groups", tracking=True, string="默认审批执行组")
    step_ids = fields.One2many("sc.approval.step", "policy_id", string="审核步骤")
    step_count = fields.Integer(compute="_compute_step_count", string="步骤数")
    note = fields.Text(string="业务说明")

    _sql_constraints = [
        ("sc_approval_policy_code_uniq", "unique(code)", "审批规则编码不能重复。"),
        ("sc_approval_policy_model_company_uniq", "unique(target_model, company_id)", "同一公司下业务单据不能重复配置审批规则。"),
    ]

    @api.depends("target_model")
    def _compute_model_name(self):
        for rec in self:
            rec.model_name = rec.target_model or False

    @api.depends("step_ids")
    def _compute_step_count(self):
        for rec in self:
            rec.step_count = len(rec.step_ids)

    @api.model
    def _selection_approval_scope(self):
        return [(key, self.APPROVAL_SCOPE_LABELS[key]) for key in self.APPROVAL_SCOPE_GROUP_XMLIDS]

    @api.model
    def _group_for_approval_scope(self, scope_key):
        xmlid = self.APPROVAL_SCOPE_GROUP_XMLIDS.get(scope_key)
        return self.env.ref(xmlid, raise_if_not_found=False) if xmlid else False

    @api.model
    def _approval_scope_for_group(self, group):
        if not group:
            return False
        xmlids = group.get_external_id()
        group_xmlid = xmlids.get(group.id)
        for scope_key, xmlid in self.APPROVAL_SCOPE_GROUP_XMLIDS.items():
            if group_xmlid == xmlid:
                return scope_key
        return False

    @api.depends("manager_group_id")
    def _compute_manager_scope_key(self):
        for rec in self:
            rec.manager_scope_key = rec._approval_scope_for_group(rec.manager_group_id)

    def _inverse_manager_scope_key(self):
        for rec in self:
            group = rec._group_for_approval_scope(rec.manager_scope_key)
            rec.manager_group_id = group.id if group else False

    @api.model
    def _normalize_approval_toggle_vals(self, vals, current_mode=None):
        normalized = dict(vals)
        if "approval_required" in normalized:
            approval_required = bool(normalized.get("approval_required"))
            if not approval_required:
                normalized["mode"] = "none"
            elif normalized.get("mode") in (None, False, "none") and current_mode in (None, False, "none"):
                normalized["mode"] = "single"
        elif "mode" in normalized:
            if normalized.get("mode") == "none":
                normalized["approval_required"] = False
            elif normalized.get("mode") in ("single", "linear"):
                normalized["approval_required"] = True
        return normalized

    @api.onchange("approval_required")
    def _onchange_approval_required(self):
        for rec in self:
            if not rec.approval_required:
                rec.mode = "none"
            elif rec.mode == "none":
                rec.mode = "single"

    @api.onchange("mode")
    def _onchange_mode(self):
        for rec in self:
            if rec.mode == "none":
                rec.approval_required = False
            elif rec.mode in ("single", "linear"):
                rec.approval_required = True

    @api.constrains("approval_required", "mode")
    def _check_approval_mode(self):
        for rec in self:
            if not rec.approval_required and rec.mode != "none":
                raise ValidationError(_("无需审核的业务，审核方式应选择“无需审核”。"))

    @api.model
    def get_active_policy(self, model_name, company=None):
        company = company or self.env.company
        domain = [("active", "=", True), ("target_model", "=", model_name)]
        # A nullable company sort can rank shared rows first. Resolve scope
        # explicitly so a company override always wins over shared defaults.
        local = self.search(
            domain + [("company_id", "=", company.id)], order="sequence, id", limit=1
        )
        return local or self.search(
            domain + [("company_id", "=", False)], order="sequence, id", limit=1
        )

    @api.model
    def is_approval_required(self, model_name, company=None):
        policy = self.get_active_policy(model_name, company=company)
        return bool(policy and policy.approval_required and policy.mode != "none")

    @api.model
    def _start_submission_review(self, record):
        """Route a checked submission; callers retain business transitions/audits.

        Private server-side entry, called only after the document's submission
        authorization and prerequisites. An existing live instance takes priority
        over mutable policy configuration. No synthetic approval facts are created.
        """
        record.ensure_one()
        company = record.company_id or record.env.company
        record = record.with_company(company).with_context(allowed_company_ids=[company.id])
        if record.review_ids:
            if record.validation_status in ("waiting", "pending"):
                raise UserError(_("单据仍在审批中，不能重新初始化或跳过当前审批。"))
            record.restart_validation()
            if record.review_ids:
                # OCA only clears the instance while the document still reports a
                # start state, but governed callers route after entering submission.
                # A rejected instance therefore survives that reset with its sibling
                # steps still pending/waiting, so a finished instance must be cleared
                # in full before a fresh chain is built.  The guard above already
                # refused a live in-flight instance; anything else here is not a
                # finished instance and stays fail-closed.
                if record.validation_status not in ("rejected", "validated"):
                    raise UserError(_("旧审批实例未能重置，请检查单据提交状态。"))
                record.review_ids.unlink()
                record.invalidate_recordset(["review_ids"])
            if record.review_ids:
                raise UserError(_("旧审批实例未能重置，请检查单据提交状态。"))
        if not self.is_approval_required(record._name, company=company):
            return False
        if not record.request_validation():
            raise UserError(_("单据已启用审批，但没有匹配的审批规则，请检查业务审批配置。"))
        return True

    @api.model
    def _approve_submission_review(self, record, reason=None):
        """Act on the existing instance, never re-evaluate mutable configuration."""
        record.ensure_one()
        if not record.review_ids:
            raise UserError(_("单据没有审批实例，不能手工批准。"))
        if record.validation_status == "validated":
            return None
        if record.validation_status not in ("waiting", "pending"):
            raise UserError(_("当前审批实例不处于可批准状态。"))
        record._assert_current_review_configuration()
        if not record.can_review:
            raise AccessError(_("当前用户不是本审批步骤的审批人。"))
        return record.validate_tier(reason=reason) if reason is not None else record.validate_tier()

    @api.model
    def _reject_submission_review(self, record, reason=None):
        """Use the native reviewer/wizard flow and preserve explicit comments."""
        record.ensure_one()
        if not record.review_ids or record.validation_status not in ("waiting", "pending"):
            raise UserError(_("当前用户没有可驳回的审批步骤。"))
        record._assert_current_review_configuration()
        if not record.can_review:
            raise AccessError(_("当前用户不是本审批步骤的审批人。"))
        reason = str(reason or "").strip()
        if record.env.context.get("_validated_work_item_origin"):
            return record.reject_tier(reason=reason)
        if not reason:
            return record.reject_tier()
        sequences = record._get_sequences_to_approve(record.env.user)
        reviews = record.review_ids.filtered(
            lambda review: review.sequence in sequences
            and review.status in ("waiting", "pending")
            and record.env.user in review.reviewer_ids
        )
        if not reviews:
            raise AccessError(_("当前用户没有可驳回的审批步骤。"))
        reviews.write({"comment": reason})
        record._rejected_tier(reviews)
        record._update_counter({"review_deleted": True})
        return None

    @api.model
    def _assert_submission_approved(self, record, approved_states):
        """Consume the completed submission, not today's configuration."""
        record.ensure_one()
        state_field = getattr(record, "_state_field", "state")
        if getattr(record, state_field) not in approved_states:
            raise UserError(_("请先提交单据并完成审批，再执行后续办理。"))
        if record.review_ids and record.validation_status != "validated":
            raise UserError(_("单据的审批实例尚未通过，不能执行后续办理。"))
        return True

    @api.model
    def ensure_handling_ready(self, record, approved_states, submit_states=("draft",)):
        """One-step handling gate for terminal business actions.

        Handling a business document is one user action. When the business has
        no approval rule and no approval instance exists, a draft document is
        submitted inline, so the caller's single action can finish the job
        instead of forcing 提交 -> 确认. Only the phases declared for direct
        handling are submitted inline; a configured approval rule is refused
        here, the completed-submission requirement below stays fail-closed, and
        a document without a submit step keeps its previous behaviour and error
        reporting.
        """
        record.ensure_one()
        state_field = getattr(record, "_state_field", "state")
        if not record.review_ids and getattr(record, state_field) in tuple(submit_states):
            submit = getattr(record, "action_submit", None)
            if submit is not None:
                company = getattr(record, "company_id", False) or record.env.company
                if self.is_approval_required(record._name, company=company):
                    raise UserError(_("单据已启用审批，请先提交并完成审批，再执行后续办理。"))
                submit()
                record.invalidate_recordset()
        return self._assert_submission_approved(record, approved_states)

    @api.model
    def next_state_after_submit(self, model_name, submitted_state, approved_state, company=None):
        return submitted_state if self.is_approval_required(model_name, company=company) else approved_state

    def assert_user_can_approve(self):
        current_user = self.env.user
        for policy in self:
            if not policy.approval_required or policy.mode == "none":
                continue
            groups = policy.step_ids.filtered("active").mapped("approve_group_id")
            if not groups and policy.manager_group_id:
                groups = policy.manager_group_id
            if not groups:
                raise ValidationError(_("审批规则 %s 已启用审核，但未配置审批岗位。") % policy.display_name)
            allowed = False
            for group in groups:
                xmlid = group.get_external_id().get(group.id)
                if xmlid and current_user.has_group(xmlid):
                    allowed = True
                    break
            if not allowed:
                raise ValidationError(_("你不具备 %s 的审核能力。") % policy.display_name)

    def _tier_sync_supported(self):
        self.ensure_one()
        return self.target_model in {
            "sc.business.role.change",
            "sc.project.document",
            "tender.doc.purchase",
            "tender.guarantee",
            "sc.output.invoice.adjustment",
            "project.project",
            "project.task",
            "project.material.plan",
            "sc.material.outbound",
            "sc.material.inbound",
            "sc.material.acceptance",
            "sc.material.purchase.request",
            "sc.material.rfq",
            "sc.equipment.plan",
            "sc.equipment.request",
            "sc.labor.plan",
            "sc.subcontract.plan",
            "sc.subcontract.request",
            "sc.subcontract.settlement",
            "sc.safety.plan",
            "sc.safety.disclosure",
            "sc.material.rental.plan",
            "sc.material.rental.order",
            "sc.material.rental.settlement",
            "sc.labor.request",
            "sc.labor.settlement",
            "sc.labor.usage",
            "sc.attendance.checkin",
            "sc.equipment.usage",
            "sc.equipment.settlement",
            "sc.material.settlement",
            "payment.request",
            "sc.expense.claim",
            "sc.settlement.order",
            "purchase.order",
            "construction.contract",
            "sc.general.contract",
            "sc.contract.change",
            "sc.site.variation",
            "sc.contract.event",
            "sc.plan",
            "sc.plan.report",
            "sc.plan.version",
            "sc.construction.diary",
            "sc.tax.deduction.registration",
            "sc.receipt.income",
            "sc.payment.execution",
            "sc.invoice.registration",
            "sc.financing.loan",
            "sc.self.funding.registration",
            "sc.treasury.reconciliation",
            "sc.settlement.adjustment",
        }

    def runtime_authority(self):
        """审批运行时以 base_tier_validation 为准，本模型只做业务配置入口和同步器。"""
        return self._runtime_authority

    @api.model
    def _tier_server_action_xmlids(self, target_model):
        mapping = {
            "sc.labor.settlement": (
                "smart_construction_core.server_action_labor_settlement_on_approved",
                "smart_construction_core.server_action_labor_settlement_on_rejected",
            ),
            "sc.labor.usage": (
                "smart_construction_core.server_action_labor_usage_on_approved",
                "smart_construction_core.server_action_labor_usage_on_rejected",
            ),
            "sc.attendance.checkin": (
                "smart_construction_core.server_action_attendance_checkin_on_approved",
                "smart_construction_core.server_action_attendance_checkin_on_rejected",
            ),
            "sc.labor.request": (
                "smart_construction_core.server_action_labor_request_on_approved",
                "smart_construction_core.server_action_labor_request_on_rejected",
            ),
            "sc.subcontract.plan": (
                "smart_construction_core.server_action_subcontract_plan_on_approved",
                "smart_construction_core.server_action_subcontract_plan_on_rejected",
            ),
            "sc.subcontract.settlement": (
                "smart_construction_core.server_action_subcontract_settlement_on_approved",
                "smart_construction_core.server_action_subcontract_settlement_on_rejected",
            ),
            "sc.subcontract.request": (
                "smart_construction_core.server_action_subcontract_request_on_approved",
                "smart_construction_core.server_action_subcontract_request_on_rejected",
            ),
            "sc.safety.plan": (
                "smart_construction_core.server_action_safety_plan_on_approved",
                "smart_construction_core.server_action_safety_plan_on_rejected",
            ),
            "sc.safety.disclosure": (
                "smart_construction_core.server_action_safety_disclosure_on_approved",
                "smart_construction_core.server_action_safety_disclosure_on_rejected",
            ),
            "sc.labor.plan": (
                "smart_construction_core.server_action_labor_plan_on_approved",
                "smart_construction_core.server_action_labor_plan_on_rejected",
            ),
            "sc.material.rental.plan": (
                "smart_construction_core.server_action_material_rental_plan_on_approved",
                "smart_construction_core.server_action_material_rental_plan_on_rejected",
            ),
            "sc.material.rental.order": (
                "smart_construction_core.server_action_material_rental_order_on_approved",
                "smart_construction_core.server_action_material_rental_order_on_rejected",
            ),
            "sc.material.rental.settlement": (
                "smart_construction_core.server_action_material_rental_settlement_on_approved",
                "smart_construction_core.server_action_material_rental_settlement_on_rejected",
            ),
            "sc.equipment.settlement": (
                "smart_construction_core.server_action_equipment_settlement_on_approved",
                "smart_construction_core.server_action_equipment_settlement_on_rejected",
            ),
            "sc.equipment.usage": (
                "smart_construction_core.server_action_equipment_usage_on_approved",
                "smart_construction_core.server_action_equipment_usage_on_rejected",
            ),
            "sc.equipment.request": (
                "smart_construction_core.server_action_equipment_request_on_approved",
                "smart_construction_core.server_action_equipment_request_on_rejected",
            ),
            "sc.equipment.plan": (
                "smart_construction_core.server_action_equipment_plan_on_approved",
                "smart_construction_core.server_action_equipment_plan_on_rejected",
            ),
            "sc.material.settlement": (
                "smart_construction_core.server_action_material_settlement_on_approved",
                "smart_construction_core.server_action_material_settlement_on_rejected",
            ),
            "sc.material.rfq": (
                "smart_construction_core.server_action_material_rfq_on_approved",
                "smart_construction_core.server_action_material_rfq_on_rejected",
            ),
            "sc.material.purchase.request": (
                "smart_construction_core.server_action_material_purchase_request_on_approved",
                "smart_construction_core.server_action_material_purchase_request_on_rejected",
            ),
            "sc.material.acceptance": (
                "smart_construction_core.server_action_material_acceptance_on_approved",
                "smart_construction_core.server_action_material_acceptance_on_rejected",
            ),
            "sc.material.inbound": (
                "smart_construction_core.server_action_material_inbound_on_approved",
                "smart_construction_core.server_action_material_inbound_on_rejected",
            ),
            "sc.project.document": (
                "smart_construction_core.server_action_project_document_on_approved",
                "smart_construction_core.server_action_project_document_on_rejected",
            ),
            "sc.output.invoice.adjustment": (
                "smart_construction_core.server_action_output_adjustment_on_approved",
                "smart_construction_core.server_action_output_adjustment_on_rejected",
            ),
            "tender.guarantee": (
                "smart_construction_core.server_action_tender_guarantee_on_approved",
                "smart_construction_core.server_action_tender_guarantee_on_rejected",
            ),
            "tender.doc.purchase": (
                "smart_construction_core.server_action_tender_purchase_on_approved",
                "smart_construction_core.server_action_tender_purchase_on_rejected",
            ),
            "project.project": (
                "smart_construction_core.server_action_project_on_approved",
                "smart_construction_core.server_action_project_on_rejected",
            ),
            "project.task": (
                "smart_construction_core.server_action_task_on_approved",
                "smart_construction_core.server_action_task_on_rejected",
            ),
            "sc.tax.deduction.registration": (
                "smart_construction_core.server_action_tax_deduction_on_approved",
                "smart_construction_core.server_action_tax_deduction_on_rejected",
            ),
            "sc.construction.diary": (
                "smart_construction_core.server_action_diary_on_approved",
                "smart_construction_core.server_action_diary_on_rejected",
            ),
            "sc.plan.version": (
                "smart_construction_core.server_action_plan_version_on_approved",
                "smart_construction_core.server_action_plan_version_on_rejected",
            ),
            "sc.plan.report": (
                "smart_construction_core.server_action_plan_report_on_approved",
                "smart_construction_core.server_action_plan_report_on_rejected",
            ),
            "sc.plan": (
                "smart_construction_core.server_action_plan_on_approved",
                "smart_construction_core.server_action_plan_on_rejected",
            ),
            "sc.contract.event": (
                "smart_construction_core.server_action_contract_event_on_approved",
                "smart_construction_core.server_action_contract_event_on_rejected",
            ),
            "project.material.plan": (
                "smart_construction_core.server_action_material_plan_tier_approved",
                "smart_construction_core.server_action_material_plan_tier_rejected",
            ),
            "sc.material.outbound": (
                "smart_construction_core.server_action_material_outbound_on_approved",
                "smart_construction_core.server_action_material_outbound_on_rejected",
            ),
            "payment.request": (
                "smart_construction_core.server_action_payment_request_on_approved",
                "smart_construction_core.server_action_payment_request_on_rejected",
            ),
            "sc.expense.claim": (
                "smart_construction_core.server_action_expense_claim_on_approved",
                "smart_construction_core.server_action_expense_claim_on_rejected",
            ),
            "sc.settlement.order": (
                "smart_construction_core.server_action_settlement_order_on_approved",
                "smart_construction_core.server_action_settlement_order_on_rejected",
            ),
            "purchase.order": (
                "smart_construction_core.server_action_purchase_order_on_approved",
                "smart_construction_core.server_action_purchase_order_on_rejected",
            ),
            "construction.contract": (
                "smart_construction_core.server_action_construction_contract_on_approved",
                "smart_construction_core.server_action_construction_contract_on_rejected",
            ),
            "sc.general.contract": (
                "smart_construction_core.server_action_general_contract_on_approved",
                "smart_construction_core.server_action_general_contract_on_rejected",
            ),
            "sc.contract.change": (
                "smart_construction_core.server_action_contract_change_on_approved",
                "smart_construction_core.server_action_contract_change_on_rejected",
            ),
            "sc.site.variation": (
                "smart_construction_core.server_action_site_variation_on_approved",
                "smart_construction_core.server_action_site_variation_on_rejected",
            ),
            "sc.receipt.income": (
                "smart_construction_core.server_action_receipt_income_on_approved",
                "smart_construction_core.server_action_receipt_income_on_rejected",
            ),
            "sc.payment.execution": (
                "smart_construction_core.server_action_payment_execution_on_approved",
                "smart_construction_core.server_action_payment_execution_on_rejected",
            ),
            "sc.invoice.registration": (
                "smart_construction_core.server_action_invoice_registration_on_approved",
                "smart_construction_core.server_action_invoice_registration_on_rejected",
            ),
            "sc.financing.loan": (
                "smart_construction_core.server_action_financing_loan_on_approved",
                "smart_construction_core.server_action_financing_loan_on_rejected",
            ),
            "sc.self.funding.registration": (
                "smart_construction_core.server_action_self_funding_registration_on_approved",
                "smart_construction_core.server_action_self_funding_registration_on_rejected",
            ),
            "sc.treasury.reconciliation": (
                "smart_construction_core.server_action_treasury_reconciliation_on_approved",
                "smart_construction_core.server_action_treasury_reconciliation_on_rejected",
            ),
            "sc.settlement.adjustment": (
                "smart_construction_core.server_action_settlement_adjustment_on_approved",
                "smart_construction_core.server_action_settlement_adjustment_on_rejected",
            ),
        }
        return mapping.get(target_model, (None, None))

    def _tier_server_actions(self):
        self.ensure_one()
        approve_xmlid, reject_xmlid = self._tier_server_action_xmlids(self.target_model)
        approve_action = self.env.ref(approve_xmlid, raise_if_not_found=False) if approve_xmlid else False
        reject_action = self.env.ref(reject_xmlid, raise_if_not_found=False) if reject_xmlid else False
        return approve_action, reject_action

    @api.model
    def _sync_tier_server_action_groups(self, target_models):
        """Keep tier callback actions triggerable by every reviewer level.

        ``ir.actions.server.run()`` evaluates ``groups_id`` against the
        *calling* user even when the OCA server-action tier bridge wraps the
        action execution in sudo. A multi-level linear chain fires the
        callback after every approved level, so binding the action to the
        final manager group alone makes mid-level reviewers crash with an
        AccessError. The union of all reviewer groups of the model's
        approval chain is exactly the set of users who may legitimately
        fire the callback, and it keeps the "every server action stays
        group-bound" security gate satisfied.
        """
        Step = self.env["sc.approval.step"].sudo()
        for target_model in sorted(set(target_models)):
            approve_xmlid, reject_xmlid = self._tier_server_action_xmlids(target_model)
            if not approve_xmlid:
                continue
            group_ids = set(
                Step.search(
                    [
                        ("policy_id.target_model", "=", target_model),
                        ("approve_group_id", "!=", False),
                    ]
                ).mapped("approve_group_id").ids
            )
            # A configuration change affects future submissions, but must not
            # remove callback access from an already assigned pending review.
            group_ids.update(self.env["tier.review"].sudo().search([
                ("model", "=", target_model),
                ("status", "in", ["waiting", "pending"]),
                ("reviewer_group_id", "!=", False),
            ]).mapped("reviewer_group_id").ids)
            if not group_ids:
                continue
            for xmlid in (approve_xmlid, reject_xmlid):
                if not xmlid:
                    continue
                action = self.env.ref(xmlid, raise_if_not_found=False)
                if action:
                    action.sudo().write({"groups_id": [(6, 0, sorted(group_ids))]})

    @api.model
    def _amount_condition_authority(self, model):
        """The existing business amount mapping owns both editor and tier domains."""
        amount_field_by_model = {
            "tender.doc.purchase": "amount",
            "tender.guarantee": "amount",
            "sc.output.invoice.adjustment": "original_invoice_amount",
            "project.task": "boq_amount_total",
            "sc.tax.deduction.registration": "deduction_amount",
            "payment.request": "amount",
            "sc.expense.claim": "amount",
            "sc.material.outbound": "amount_total",
            "sc.material.inbound": "amount_total",
            "sc.material.purchase.request": "amount_total",
            "sc.material.settlement": "amount_total",
            "sc.labor.settlement": "amount_total",
            "sc.labor.usage": "amount_total",
            "sc.subcontract.plan": "estimated_amount",
            "sc.subcontract.request": "estimated_amount",
            "sc.subcontract.settlement": "amount_total",
            "sc.material.rental.plan": "estimated_amount",
            "sc.material.rental.order": "amount_total",
            "sc.material.rental.settlement": "amount_total",
            "sc.equipment.settlement": "amount_total",
            "sc.equipment.usage": "amount",
            "sc.settlement.order": "amount_total",
            "purchase.order": "amount_total",
            "construction.contract": "amount_total",
            "sc.general.contract": "amount_total",
            "sc.contract.event": "amount_impact",
            "sc.receipt.income": "amount",
            "sc.payment.execution": "paid_amount",
            "sc.invoice.registration": "amount_total",
            "sc.financing.loan": "amount",
            "sc.treasury.reconciliation": "confirmation_amount",
            "sc.settlement.adjustment": "amount",
        }
        amount_field = amount_field_by_model.get(model, "")
        label = ""
        if amount_field:
            label = self.env[model].fields_get([amount_field]).get(amount_field, {}).get("string") or amount_field
        return {
            "supported": bool(amount_field),
            "field": amount_field,
            "label": label,
            "reason_code": "amount_field_declared" if amount_field else "amount_field_not_declared",
            "message": (_("金额条件按%s判断。") % label) if amount_field else _("当前业务未设置审批金额依据，可按审批岗位和顺序配置。"),
        }

    @api.model
    def _tier_definition_domain_values(
        self,
        model,
        amount_min,
        amount_max,
    ):
        domain = []
        amount_field = self._amount_condition_authority(model)["field"]
        if not amount_field and (amount_min or amount_max):
            raise ValidationError(_("该类单据尚未声明审批金额字段，不能配置金额条件。"))
        if amount_field and amount_min:
            domain.append((amount_field, ">=", amount_min))
        if amount_field and amount_max:
            domain.append((amount_field, "<=", amount_max))
        return repr(domain)

    def _tier_definition_domain(self, step):
        return self._tier_definition_domain_values(
            self.target_model,
            step.amount_min,
            step.amount_max,
        )

    def _tier_definition_vals(self, step, tier_index=None):
        self.ensure_one()
        model = self.env["ir.model"].sudo()._get(self.target_model)
        approve_action, reject_action = self._tier_server_actions()
        if tier_index is None:
            tier_index = (
                self.step_ids.sorted(
                    lambda item: (item.sequence, item.id)
                ).ids.index(step.id) + 1
            )
        return {
            "name": "%s - %s" % (self.name, step.name),
            "model_id": model.id,
            "model": self.target_model,
            "company_id": self.company_id.id or self.env.company.id,
            "active": bool(self.active and self.approval_required and self.mode != "none" and step.active),
            # OCA consumes definitions in descending priority. Configuration
            # uses ascending (sequence, id). Coalesced steps form one level.
            "sequence": -tier_index,
            "review_type": "group",
            "reviewer_group_id": step.approve_group_id.id,
            "definition_type": "domain",
            "definition_domain": self._tier_definition_domain(step),
            "approve_sequence": self.mode == "linear",
            "server_action_id": approve_action.id if approve_action else False,
            "rejected_server_action_id": reject_action.id if reject_action else False,
        }

    def _tier_definition_semantics_changed(self, definition, vals):
        """Return whether a sync would alter semantics of an existing definition."""
        definition = definition.sudo()
        for field_name, expected in vals.items():
            if field_name == "active":
                continue
            actual = definition[field_name]
            if hasattr(actual, "_name"):
                actual = actual.id
            if actual != expected:
                return True
        return False

    @api.model
    def _tier_definition_has_live_reviews(self, definition):
        return bool(self.env["tier.review"].sudo().search([
            ("definition_id", "=", definition.id),
            ("status", "in", ["waiting", "pending"]),
        ], limit=1))

    @api.model
    def _coalesced_tier_step_runs_for_model(self, model, steps):
        runs = []
        current_run = []
        current_signature = None
        for step in steps:
            signature = (
                step.approve_group_id.id,
                self._tier_definition_domain_values(
                    model,
                    step.amount_min,
                    step.amount_max,
                ),
            )
            if current_run and signature == current_signature:
                current_run.append(step)
                continue
            if current_run:
                runs.append(current_run)
            current_run = [step]
            current_signature = signature
        if current_run:
            runs.append(current_run)
        return runs

    def _coalesced_tier_step_runs(self, steps):
        """Group adjacent active steps that share one runtime definition."""
        self.ensure_one()
        return self._coalesced_tier_step_runs_for_model(
            self.target_model,
            steps,
        )

    def sync_tier_definitions(self):
        if not self.env.su:
            self.check_access_rights("write")
            self.check_access_rule("write")
            self._check_rule_companies()
            self._check_payment_review_chain_after_step_change()
        TierDefinition = self.env["tier.definition"].sudo()
        Step = self.env["sc.approval.step"].sudo().with_context(
            active_test=False,
        )
        synced = TierDefinition.browse()
        for policy in self.sudo().with_context(active_test=False):
            previous_definitions = TierDefinition.browse()
            for step in Step.search([
                ("policy_id", "=", policy.id),
            ]):
                if step.tier_definition_id:
                    previous_definitions |= step.tier_definition_id
            if not policy._tier_sync_supported():
                previous_definitions.write({"active": False})
                continue
            if policy.runtime_state != "tier_validation":
                policy.with_context(skip_tier_sync=True).write({"runtime_state": "tier_validation"})
            steps = Step.search([
                ("policy_id", "=", policy.id),
            ], order="sequence, id")
            active_steps = steps.filtered(
                lambda step: step.active and step.approve_group_id
            )
            for step in steps - active_steps:
                if step.tier_definition_id:
                    step.with_context(skip_tier_sync=True).write({
                        "tier_definition_id": False,
                    })

            runs = policy._coalesced_tier_step_runs(active_steps)

            selected_definitions = TierDefinition.browse()
            for tier_index, run_steps in enumerate(runs, start=1):
                vals = policy._tier_definition_vals(
                    run_steps[0],
                    tier_index=tier_index,
                )
                candidates = TierDefinition.browse()
                for step in run_steps:
                    if (
                        step.tier_definition_id
                        and step.tier_definition_id not in candidates
                    ):
                        candidates |= step.tier_definition_id
                matching = candidates.filtered(
                    lambda definition: not policy._tier_definition_semantics_changed(
                        definition,
                        vals,
                    )
                )
                if matching:
                    tier_def = matching[:1]
                    if bool(tier_def.active) != bool(vals["active"]):
                        tier_def.write({"active": vals["active"]})
                else:
                    run_ids = {step.id for step in run_steps}
                    referencing_steps = Step.search([
                        ("tier_definition_id", "in", candidates.ids),
                    ]) if candidates else Step.browse()
                    referencing_ids = {}
                    for referencing_step in referencing_steps:
                        referencing_ids.setdefault(
                            referencing_step.tier_definition_id.id,
                            set(),
                        ).add(referencing_step.id)
                    safe_candidates = candidates.filtered(
                        lambda definition: (
                            not policy._tier_definition_has_live_reviews(
                                definition,
                            )
                            and referencing_ids.get(
                                definition.id,
                                set(),
                            ).issubset(run_ids)
                        )
                    )
                    if safe_candidates:
                        tier_def = safe_candidates[:1]
                        tier_def.write(vals)
                    else:
                        tier_def = TierDefinition.create(vals)
                for step in run_steps:
                    if step.tier_definition_id != tier_def:
                        step.with_context(skip_tier_sync=True).write({
                            "tier_definition_id": tier_def.id,
                        })
                selected_definitions |= tier_def
                synced |= tier_def

            for definition in previous_definitions - selected_definitions:
                if definition.active:
                    definition.write({"active": False})
        self._sync_tier_server_action_groups(self.sudo().mapped("target_model"))
        return synced

    @api.model
    def sync_all_tier_definitions(self):
        return self.search([]).sync_tier_definitions()

    @api.model_create_multi
    def create(self, vals_list):
        defaults = self.default_get(["target_model", "company_id"])
        for vals in vals_list:
            target = vals.get("target_model", defaults.get("target_model"))
            if not target:
                raise ValidationError(_("请先选择审批规则适用的业务单据。"))
            if not self.env.su:
                self._check_rule_company(vals.get("company_id", defaults.get("company_id")))
            vals.update(self._normalize_approval_toggle_vals(vals))
            scope_key = vals.get("manager_scope_key")
            if scope_key and not vals.get("manager_group_id"):
                group = self._group_for_approval_scope(scope_key)
                vals["manager_group_id"] = group.id if group else False
        batch = self.with_context(_sc_approval_step_batch=_APPROVAL_STEP_BATCH)
        records = super(ScApprovalPolicy, batch).create(vals_list).with_env(self.env)
        if not self.env.su:
            records._check_payment_review_chain()
        if not (self.env.su and self.env.context.get("skip_tier_sync")):
            records.sync_tier_definitions()
        return records

    @api.model
    def _check_rule_company(self, company_id):
        if not company_id or company_id not in self.env.user._sc_data_company_ids():
            raise UserError(_("请在有权限的公司中设置审批规则。"))

    def _check_rule_companies(self):
        if self.env.su:
            return
        for policy in self:
            policy._check_rule_company(policy.company_id.id)

    def _check_payment_review_chain(self):
        for policy in self:
            if policy.target_model == "payment.request" and policy.active and policy.approval_required:
                policy._require_payment_review_chain(policy.step_ids)

    def _check_payment_review_chain_after_step_change(self):
        if not self.env.su and self.env.context.get("_sc_approval_step_batch") is not _APPROVAL_STEP_BATCH:
            self._check_payment_review_chain()

    @api.model
    def _require_payment_review_chain(self, steps):
        if not any(step.active and step.approve_group_id for step in steps):
            raise UserError(_("启用付款申请审批前，请配置至少一个有审核岗位的有效步骤。"))

    def write(self, vals):
        if not self.env.su:
            for policy in self:
                if vals.get("company_id", policy.company_id.id) != policy.company_id.id:
                    raise UserError(_("审批规则建立后不能更改所属公司。"))
                if vals.get("target_model", policy.target_model) != policy.target_model:
                    raise UserError(_("审批规则建立后不能更改适用的业务单据。"))
            self._check_rule_companies()
        batch = self.with_context(_sc_approval_step_batch=_APPROVAL_STEP_BATCH)
        if "manager_scope_key" in vals and "manager_group_id" not in vals:
            group = self._group_for_approval_scope(vals.get("manager_scope_key"))
            vals = dict(vals, manager_group_id=group.id if group else False)
        if vals.get("approval_required") is True and "mode" not in vals:
            records_with_none_mode = self.filtered(lambda rec: rec.mode == "none")
            records_with_active_mode = self - records_with_none_mode
            res = True
            if records_with_none_mode:
                none_mode_vals = records_with_none_mode._normalize_approval_toggle_vals(vals, current_mode="none")
                res = super(ScApprovalPolicy, records_with_none_mode.with_env(batch.env)).write(none_mode_vals) and res
            if records_with_active_mode:
                active_mode_vals = records_with_active_mode._normalize_approval_toggle_vals(vals, current_mode="single")
                res = super(ScApprovalPolicy, records_with_active_mode.with_env(batch.env)).write(active_mode_vals) and res
            if not self.env.su:
                self._check_payment_review_chain()
            if not (self.env.su and self.env.context.get("skip_tier_sync")):
                self.sync_tier_definitions()
            return res
        vals = self._normalize_approval_toggle_vals(vals, current_mode=self[:1].mode if len(self) == 1 else None)
        res = super(ScApprovalPolicy, batch).write(vals)
        if not self.env.su:
            self._check_payment_review_chain()
        if not (self.env.su and self.env.context.get("skip_tier_sync")):
            self.sync_tier_definitions()
        return res

    def unlink(self):
        self._check_rule_companies()
        active_policies = self.filtered("active")
        if active_policies:
            raise UserError("请先停用审批规则后再删除。")
        self._sc_raise_delete_blockers(action_label="删除审批规则")
        return super().unlink()


class ScApprovalStep(models.Model):
    _name = "sc.approval.step"
    _description = "业务审批步骤"
    _inherit = ["sc.delete.guard.mixin"]
    _order = "policy_id, sequence, id"

    policy_id = fields.Many2one("sc.approval.policy", required=True, ondelete="cascade", index=True, string="审批规则")
    active = fields.Boolean(default=True, string="启用")
    sequence = fields.Integer(default=10, index=True, string="顺序")
    name = fields.Char(required=True, string="步骤名称")
    approval_scope_key = fields.Selection(
        selection="_selection_approval_scope",
        compute="_compute_approval_scope_key",
        inverse="_inverse_approval_scope_key",
        store=True,
        readonly=False,
        required=True,
        string="审批岗位",
    )
    approve_group_id = fields.Many2one("res.groups", required=True, string="审批执行组")
    tier_definition_id = fields.Many2one("tier.definition", readonly=True, copy=False, string="OCA审批定义")
    amount_min = fields.Monetary(string="金额下限")
    amount_max = fields.Monetary(string="金额上限")
    currency_id = fields.Many2one(
        "res.currency",
        related="policy_id.company_id.currency_id",
        store=True,
        readonly=True,
        string="币种",
    )
    condition_note = fields.Char(string="适用条件")
    note = fields.Text(string="说明")

    @api.constrains("amount_min", "amount_max")
    def _check_amount_range(self):
        for rec in self:
            if rec.amount_min and rec.amount_max and rec.amount_min > rec.amount_max:
                raise ValidationError(_("审核步骤的金额下限不能大于金额上限。"))

    @api.model
    def _selection_approval_scope(self):
        return self.env["sc.approval.policy"]._selection_approval_scope()

    @api.model
    def _group_for_approval_scope(self, scope_key):
        return self.env["sc.approval.policy"]._group_for_approval_scope(scope_key)

    @api.model
    def _approval_scope_for_group(self, group):
        return self.env["sc.approval.policy"]._approval_scope_for_group(group)

    @api.depends("approve_group_id")
    def _compute_approval_scope_key(self):
        for rec in self:
            rec.approval_scope_key = rec._approval_scope_for_group(rec.approve_group_id)

    def _inverse_approval_scope_key(self):
        for rec in self:
            group = rec._group_for_approval_scope(rec.approval_scope_key)
            rec.approve_group_id = group.id if group else False

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            defaults = self.default_get(["policy_id", "tier_definition_id"])
            if defaults.get("tier_definition_id") or any("tier_definition_id" in vals for vals in vals_list):
                raise UserError(_("审批定义由审批规则同步生成。"))
            default_policy = defaults.get("policy_id")
            policy_ids = {vals.get("policy_id", default_policy) for vals in vals_list} - {None, False}
            self.env["sc.approval.policy"].browse(list(policy_ids))._check_rule_companies()
        for vals in vals_list:
            scope_key = vals.get("approval_scope_key")
            if scope_key and not vals.get("approve_group_id"):
                group = self._group_for_approval_scope(scope_key)
                vals["approve_group_id"] = group.id if group else False
        records = super().create(vals_list)
        if (self.env.context.get("_sc_approval_step_batch") is not _APPROVAL_STEP_BATCH
                and not (self.env.su and self.env.context.get("skip_tier_sync"))):
            records.mapped("policy_id").sync_tier_definitions()
        return records

    def write(self, vals):
        if not self.env.su:
            if "tier_definition_id" in vals:
                raise UserError(_("审批定义由审批规则同步生成。"))
            if "policy_id" in vals and any(step.policy_id.id != vals["policy_id"] for step in self):
                raise UserError(_("审批步骤建立后不能更改所属规则。"))
            self.mapped("policy_id")._check_rule_companies()
        if "approval_scope_key" in vals and "approve_group_id" not in vals:
            group = self._group_for_approval_scope(vals.get("approval_scope_key"))
            vals = dict(vals, approve_group_id=group.id if group else False)
        res = super().write(vals)
        if (self.env.context.get("_sc_approval_step_batch") is not _APPROVAL_STEP_BATCH
                and not (self.env.su and self.env.context.get("skip_tier_sync"))):
            self.mapped("policy_id").sync_tier_definitions()
        return res

    def unlink(self):
        policies = self.mapped("policy_id")
        policies._check_rule_companies()
        if not self.env.context.get("skip_delete_guard") and self.filtered("active"):
            raise UserError("请先停用审批步骤后再删除。")
        tier_definitions = self.mapped("tier_definition_id").sudo()
        res = super().unlink()
        surviving_policies = policies.exists()
        if surviving_policies:
            surviving_policies.sync_tier_definitions()
            used_definitions = self.env[
                "sc.approval.step"
            ].sudo().with_context(active_test=False).search([
                ("tier_definition_id", "in", tier_definitions.ids),
            ]).mapped("tier_definition_id")
            (tier_definitions - used_definitions).write({"active": False})
        elif tier_definitions:
            tier_definitions.write({"active": False})
        surviving_policies._check_payment_review_chain_after_step_change()
        return res
