# -*- coding: utf-8 -*-
import json
import math

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools.float_utils import float_compare, float_round

from .equipment_management import (
    _COST_SOURCE_STATE_CONTEXT_KEY,
    _COST_SOURCE_STATE_TOKEN,
)


_INBOUND_STATE_TOKEN = object()
_ACCEPTANCE_STATE_TOKEN = object()
_PURCHASE_REQUEST_STATE_TOKEN = object()
_RFQ_STATE_TOKEN = object()
_DEMAND_ORIGIN_TOKEN = object()


SYSTEM_DEFAULT_PROJECT_NAME = "系统默认项目"
LEGACY_SYSTEM_DEFAULT_PROJECT_NAME = "系统默认项目（待完善）"
LEGACY_TECHNICAL_DEFAULT_PROJECT_NAME = "系统默认项目（技术兜底）"
SYSTEM_DEFAULT_SUPPLIER_NAME = "系统默认供应商"
LEGACY_SYSTEM_DEFAULT_SUPPLIER_NAME = "系统默认供应商（待完善）"
LEGACY_TECHNICAL_DEFAULT_SUPPLIER_NAME = "系统默认供应商（技术兜底）"
SYSTEM_DEFAULT_MATERIAL_NAME = "系统默认材料"
SYSTEM_DEFAULT_WAREHOUSE_NAME = "系统默认仓库"


class ScMaterialSystemDefaultMixin(models.AbstractModel):
    _name = "sc.material.system.default.mixin"
    _inherit = "sc.system.default.mixin"
    _description = "物资模型系统默认兜底"

    @api.model
    def _sc_default_project_id(self):
        project = self.env["project.project"].search(
            [
                (
                    "name",
                    "in",
                    [
                        SYSTEM_DEFAULT_PROJECT_NAME,
                        LEGACY_SYSTEM_DEFAULT_PROJECT_NAME,
                        LEGACY_TECHNICAL_DEFAULT_PROJECT_NAME,
                    ],
                )
            ],
            limit=1,
        )
        if not project:
            project = self.env["project.project"].sudo().create(
                {
                    "name": SYSTEM_DEFAULT_PROJECT_NAME,
                    "company_id": self.env.company.id,
                }
            )
        elif project.name in (LEGACY_SYSTEM_DEFAULT_PROJECT_NAME, LEGACY_TECHNICAL_DEFAULT_PROJECT_NAME):
            project.sudo().write({"name": SYSTEM_DEFAULT_PROJECT_NAME})
        return project.id

    @api.model
    def _sc_default_supplier_id(self):
        partner = self.env["res.partner"].search(
            [
                (
                    "name",
                    "in",
                    [
                        SYSTEM_DEFAULT_SUPPLIER_NAME,
                        LEGACY_SYSTEM_DEFAULT_SUPPLIER_NAME,
                        LEGACY_TECHNICAL_DEFAULT_SUPPLIER_NAME,
                    ],
                )
            ],
            limit=1,
        )
        if not partner:
            partner = self.env["res.partner"].sudo().create(
                {
                    "name": SYSTEM_DEFAULT_SUPPLIER_NAME,
                    "supplier_rank": 1,
                }
            )
        elif partner.name in (LEGACY_SYSTEM_DEFAULT_SUPPLIER_NAME, LEGACY_TECHNICAL_DEFAULT_SUPPLIER_NAME):
            partner.sudo().write({"name": SYSTEM_DEFAULT_SUPPLIER_NAME})
        return partner.id

    @api.model
    def _sc_default_product_id(self):
        product = self.env["product.product"].search([("default_code", "=", "SC-SYSTEM-DEFAULT-MATERIAL")], limit=1)
        if not product:
            product = self.env["product.product"].sudo().create(
                {
                    "name": SYSTEM_DEFAULT_MATERIAL_NAME,
                    "default_code": "SC-SYSTEM-DEFAULT-MATERIAL",
                    "purchase_ok": False,
                    "sale_ok": False,
                    "type": "product",
                }
            )
        elif product.name != SYSTEM_DEFAULT_MATERIAL_NAME:
            product.sudo().write({"name": SYSTEM_DEFAULT_MATERIAL_NAME})
        return product.id

    @api.model
    def _sc_default_warehouse_id(self):
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "in", [self.env.company.id, False])],
            limit=1,
        )
        if not warehouse:
            warehouse = self.env["stock.warehouse"].sudo().create(
                {
                    "name": SYSTEM_DEFAULT_WAREHOUSE_NAME,
                    "code": "SDF",
                    "company_id": self.env.company.id,
                }
            )
        return warehouse.id

    @api.model
    def _sc_default_location_id(self, warehouse_id=False):
        warehouse = self.env["stock.warehouse"].browse(warehouse_id or self._sc_default_warehouse_id())
        return warehouse.lot_stock_id.id if warehouse and warehouse.lot_stock_id else False

    def _sc_get_or_create_material_cost_code(self):
        return self.env["project.cost.code"]._get_or_create_standard_code(
            "MAT",
            "材料成本",
            "material",
            "材料办理确认时自动归集的默认成本科目。",
        )

    @api.model
    def _sc_apply_system_defaults(self, vals, default_getters):
        defaulted_fields = []
        for field_name, getter_name in default_getters.items():
            if vals.get(field_name):
                continue
            value = getattr(self, getter_name)()
            if value is not False and value is not None:
                vals[field_name] = value
                defaulted_fields.append(field_name)
        self._sc_mark_system_defaults(vals, defaulted_fields)

    @api.model
    def _sc_apply_receipt_source_product(self, vals, product):
        if not product or (vals.get("product_id") and vals["product_id"] != product.id):
            raise ValidationError(_("明细品项必须与来源单据的实际采购品项一致。"))
        vals["product_id"] = product.id

    def _sc_apply_line_defaults(self, vals, *, require_supplier=False, require_unit_price=False, default_qty=True):
        defaulted_fields = []
        if require_supplier and not vals.get("supplier_id"):
            vals["supplier_id"] = self._sc_default_supplier_id()
            defaulted_fields.append("supplier_id")
        catalog = self.env["sc.material.catalog"].browse(vals.get("material_catalog_id")) if vals.get("material_catalog_id") else False
        catalog_product = catalog._get_native_product() if catalog else False
        if catalog:
            if not vals.get("material_spec"):
                vals["material_spec"] = catalog.spec_model or ""
                defaulted_fields.append("material_spec")
            vals["product_id"] = catalog_product.id
        elif not vals.get("product_id") and not vals.get("source_material_plan_line_id"):
            vals["product_id"] = self._sc_default_product_id()
            defaulted_fields.append("product_id")
        if default_qty and not vals.get("qty"):
            vals["qty"] = 1.0
            defaulted_fields.append("qty")
        if require_unit_price and vals.get("unit_price") is None:
            vals["unit_price"] = 0.0
            defaulted_fields.append("unit_price")
        product = self.env["product.product"].browse(vals.get("product_id"))
        if product:
            if not vals.get("product_uom_id"):
                vals["product_uom_id"] = (
                    catalog.uom_id.id if catalog else product.uom_id.id
                )
                defaulted_fields.append("product_uom_id")
            if not vals.get("material_spec") and not catalog:
                vals["material_spec"] = product.default_code or product.display_name
                defaulted_fields.append("material_spec")
        if catalog and vals.get("product_uom_id"):
            uom = self.env["uom.uom"].browse(vals["product_uom_id"])
            if uom.category_id != catalog.uom_id.category_id:
                raise ValidationError(_("材料单位必须与材料档案单位同类别。"))
        self._sc_mark_system_defaults(vals, defaulted_fields)

    def _sc_apply_catalog_to_record(self, record, catalog):
        if not catalog:
            return
        record.product_id = catalog._get_native_product()
        record.product_uom_id = catalog.uom_id
        record.material_spec = catalog.spec_model or record.material_spec

    def _sc_validate_material_uom(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            if record.product_id != catalog.product_id:
                raise ValidationError(_("材料明细必须使用材料档案对应的原生产品。"))
            if (
                record.product_uom_id
                and record.product_uom_id.category_id
                != catalog.uom_id.category_id
            ):
                raise ValidationError(_("材料单位必须与材料档案单位同类别。"))

    def _sc_warn_system_defaults_on_action(self, action_label):
        for record in self:
            default_hints = []
            if record.sc_has_system_default:
                default_hints.append(record.sc_system_default_fields or _("主单字段"))
            line_model = record._fields.get("line_ids")
            if line_model:
                line_defaults = record.line_ids.filtered("sc_has_system_default")
                if line_defaults:
                    line_fields = [value for value in line_defaults.mapped("sc_system_default_fields") if value]
                    default_hints.append(_("明细字段：%s") % ", ".join(line_fields or [_("未标明字段")]))
            if not default_hints or not hasattr(record, "message_post"):
                continue
            body = _(
                "%(action)s时发现本单含系统默认兜底值：%(fields)s。"
                "系统不阻断业务推进，请经办人或审批人在真实业务办理前补充完善。"
            ) % {
                "action": action_label,
                "fields": "；".join(default_hints),
            }
            try:
                author = self.env.ref("base.partner_root", raise_if_not_found=False)
                record.sudo().message_post(
                    body=body,
                    author_id=author.id if author else False,
                    subtype_xmlid="mail.mt_note",
                )
            except Exception:
                # 提醒不能反过来阻断业务动作；页面字段标识仍保留兜底痕迹。
                continue

    def _sc_require_state(self, allowed_states, action_label):
        allowed_states = set(allowed_states)
        for record in self:
            if record.state not in allowed_states:
                raise ValidationError(
                    _("%(action)s只能处理状态为%(states)s的单据。")
                    % {
                        "action": action_label,
                        "states": "、".join(sorted(allowed_states)),
                    }
                )

    def _sc_require_any_group(self, group_xmlids, action_label):
        if any(self.env.user.has_group(xmlid) for xmlid in group_xmlids):
            return
        raise ValidationError(_("你没有%(action)s的权限。") % {"action": action_label})

    def _sc_require_material_user(self, action_label):
        self._sc_require_any_group(
            [
                "smart_construction_core.group_sc_cap_business_initiator",
                "smart_construction_core.group_sc_cap_material_user",
                "smart_construction_core.group_sc_cap_material_manager",
            ],
            action_label,
        )

    def _sc_require_material_manager(self, action_label):
        self._sc_require_any_group(
            ["smart_construction_core.group_sc_cap_material_manager"],
            action_label,
        )

    def _sc_require_purchase_user(self, action_label):
        self._sc_require_any_group(
            [
                "smart_construction_core.group_sc_cap_purchase_user",
                "smart_construction_core.group_sc_cap_purchase_manager",
                "smart_construction_core.group_sc_cap_material_manager",
            ],
            action_label,
        )

    def _sc_require_purchase_manager(self, action_label):
        self._sc_require_any_group(
            [
                "smart_construction_core.group_sc_cap_purchase_manager",
                "smart_construction_core.group_sc_cap_material_manager",
            ],
            action_label,
        )

    @api.model
    def _sc_create_from_demand(self, values):
        # Only the server-side generators supply the plan and its lines.
        return self.with_context(sc_demand_origin=_DEMAND_ORIGIN_TOKEN).create(values).with_env(self.env)

    def _sc_check_origin_create(self, values, field):
        if self.env.context.get("sc_demand_origin") is not _DEMAND_ORIGIN_TOKEN:
            if values.get(field) or self.env.context.get("default_" + field):
                raise ValidationError(_("来源材料计划及明细只能由上游单据生成。"))
        # Never let an implicit context or user default supply a source.
        values.setdefault(field, False)

    def _sc_check_origin_write(self, vals, source_field, *anchors):
        if not set(vals).intersection((source_field, *anchors)):
            return
        for record in self:
            source = record[source_field]
            if source_field in vals and source.id != vals[source_field]:
                raise ValidationError(_("不可改写来源材料计划及明细。"))
            if source and any(key in vals and record[key].id != vals[key] for key in anchors):
                raise ValidationError(_("来源单据的项目、归属和材料档案不可变更。"))

    def _sc_pending_purchase_item(self, lines):
        """Use the source line's native form; never create a product during conversion."""
        self.ensure_one()
        for line in lines:
            if line.product_id:
                continue
            self.check_access_rights("read")
            self.check_access_rule("read")
            if self.company_id not in self.env.companies or line not in self.line_ids:
                raise AccessError(_("只能确认当前公司范围内来源单据的明细。"))
            line.check_access_rights("write")
            line.check_access_rule("write")
            action = self.env["ir.actions.actions"]._for_xml_id(
                "smart_construction_core.action_" + line._name.replace(".", "_") + "_item"
            )
            if action.get("res_model") != line._name:
                raise ValidationError(_("采购品项确认窗口与来源明细不匹配。"))
            return dict(action, res_id=line.id, entry_intent="handling")
        return False

    def _sc_purchase_line_values(self, line):
        self.ensure_one()
        product = line.product_id
        company = self.company_id
        if not product or not product.active or not product.purchase_ok or product.default_code == "SC-SYSTEM-DEFAULT-MATERIAL":
            raise ValidationError(_("请确认有效的外购品项，不能使用系统默认材料。"))
        if company not in self.env.companies or (product.company_id and product.company_id != company):
            raise ValidationError(_("采购品项与业务公司不一致。"))
        line._sc_validate_material_uom()
        unit = line.product_uom_id or product.uom_po_id
        if unit.category_id != product.uom_po_id.category_id:
            raise ValidationError(_("采购品项与需求单位必须属于同一类别。"))
        source = line.source_material_plan_line_id
        if source:
            # Procurement can verify this generated link, not browse the upstream plan.
            for record in (self, line):
                record.check_access_rights("read")
                record.check_access_rule("read")
            if line not in self.line_ids or not self.source_material_plan_id:
                raise ValidationError(_("采购需求与来源单据不一致。"))
            if not self.env["project.material.plan.line"].sudo().search_count([
                ("id", "=", source.id),
                ("plan_id", "=", self.source_material_plan_id.id),
                ("plan_id.state", "=", "approved"),
                ("plan_id.project_id", "=", self.project_id.id),
                ("plan_id.company_id", "=", company.id),
                ("material_catalog_id", "=", line.material_catalog_id.id),
                ("uom_id.category_id", "=", unit.category_id.id),
            ], limit=1):
                raise ValidationError(_("请核对来源计划、项目、公司、材料档案及计量单位。"))
        name = line.material_catalog_id.display_name if line.material_catalog_id else product.display_name
        if line.material_spec:
            name = "%s / %s" % (name, line.material_spec)
        if line.note:
            name = "%s\n%s" % (name, line.note)
        # Odoo computes date_planned from the chosen seller and order date.
        return {
            "product_id": product.id, "name": name, "product_qty": line.qty,
            "product_uom": unit.id, "project_id": self.project_id.id, "plan_line_id": source.id,
        }

    def _sc_material_audit_payload(self):
        self.ensure_one()
        payload = {
            "name": getattr(self, "name", False),
            "state": getattr(self, "state", False),
            "project_id": self.project_id.id if getattr(self, "project_id", False) else False,
            "line_count": len(self.line_ids) if "line_ids" in self._fields else 0,
        }
        for field_name in (
            "supplier_id",
            "warehouse_id",
            "purchase_request_id",
            "purchase_order_id",
            "acceptance_id",
            "selected_supplier_id",
        ):
            if field_name in self._fields:
                value = self[field_name]
                payload[field_name] = value.id if value else False
        for field_name in ("amount_total", "amount_untaxed", "tax_amount", "total_qty"):
            if field_name in self._fields:
                payload[field_name] = float(self[field_name] or 0.0)
        return payload

    def _sc_audit_material_transition(self, event_code, before, after, action_name=None, reason=None):
        self.ensure_one()
        project = self.project_id if "project_id" in self._fields else False
        company = project.company_id if project else self.env.company
        return self.env["sc.audit.log"].write_event(
            event_code=event_code,
            model=self._name,
            res_id=self.id,
            action=action_name or event_code,
            before=before,
            after=after,
            reason=reason,
            company_id=company.id if company else False,
            project_id=project.id if project else False,
        )


class ScMaterialPurchaseRequest(models.Model):
    _name = "sc.material.purchase.request"
    _description = "材料采购申请"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.material.system.default.mixin", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)

    _order = "request_date desc, id desc"

    name = fields.Char(string="申请单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    request_date = fields.Date(string="申请日期", default=fields.Date.context_today, index=True, tracking=True)
    required_date = fields.Date(string="期望到货日期", index=True)
    requester_id = fields.Many2one("res.users", string="申请人", default=lambda self: self.env.user, index=True)
    department_id = fields.Many2one("hr.department", string="申请部门", index=True)
    supplier_id = fields.Many2one("res.partner", string="拟采购供应商", domain=[("supplier_rank", ">", 0)], index=True)
    purpose = fields.Char(string="采购用途")
    source_material_plan_id = fields.Many2one("project.material.plan", string="来源材料计划", index=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    amount_total = fields.Monetary(
        string="总金额",
        currency_field="currency_id",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    invoice_amount = fields.Monetary(
        string="已开票金额",
        currency_field="currency_id",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    payment_paid_amount = fields.Monetary(
        string="已付款金额",
        currency_field="currency_id",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    payment_unpaid_amount = fields.Monetary(
        string="未付款金额",
        currency_field="currency_id",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    uninvoiced_amount = fields.Monetary(
        string="未开票金额",
        currency_field="currency_id",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    tax_rate_text = fields.Char(
        string="税率",
        compute="_compute_purchase_request_boundary_fields",
        store=True,
        readonly=True,
    )
    rfq_count = fields.Integer("询价单", compute="_compute_downstream_counts")
    purchase_order_count = fields.Integer("采购订单", compute="_compute_downstream_counts")
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "已提交"),
            ("approved", "已确认"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.material.purchase.request.line", "request_id", string="申请明细")
    note = fields.Text(string="申请说明")
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_purchase_request_attachment_rel",
        "request_id",
        "attachment_id",
        string="申请附件",
    )
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        (
            "legacy_material_purchase_request_unique",
            "unique(legacy_fact_model, legacy_fact_id)",
            "来源通用材料采购申请已迁移为专业采购申请。",
        ),
    ]

    @api.constrains("request_date", "required_date")
    def _check_required_date(self):
        for record in self:
            if record.request_date and record.required_date and record.required_date < record.request_date:
                raise ValidationError(_("期望到货日期不能早于申请日期。"))

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("采购申请状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._sc_check_origin_create(vals, "source_material_plan_id")
            self._sc_apply_system_defaults(vals, {"project_id": "_sc_default_project_id"})
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.purchase.request") or _("材料采购申请")
        return super().create(vals_list)

    def write(self, vals):
        self._sc_check_origin_write(vals, "source_material_plan_id", "project_id")
        if "state" in vals and self.env.context.get("sc_purchase_request_state_token") is not _PURCHASE_REQUEST_STATE_TOKEN:
            raise UserError(_("采购申请状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_purchase_request_state(self, vals):
        return self.with_context(sc_purchase_request_state_token=_PURCHASE_REQUEST_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_purchase_request_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition("material_purchase_request_approved", before, record._sc_material_audit_payload(), action_name="action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_purchase_request_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})
            record._sc_audit_material_transition("material_purchase_request_rejected", before, record._sc_material_audit_payload(), action_name="action_on_tier_rejected")


    @api.depends("line_ids.estimated_amount")
    def _compute_purchase_request_boundary_fields(self):
        for record in self:
            amount = sum(record.line_ids.mapped("estimated_amount"))
            record.amount_total = amount
            record.invoice_amount = 0.0
            record.payment_paid_amount = 0.0
            record.payment_unpaid_amount = amount
            record.uninvoiced_amount = amount
            record.tax_rate_text = False

    def action_submit(self):
        self._sc_require_material_user(_("提交采购申请"))
        for record in self:
            record._sc_require_state({"draft", "submitted"}, _("提交采购申请"))
            if not record.line_ids:
                raise ValidationError(_("提交采购申请前必须维护申请明细。"))
            record.line_ids._check_qty()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交采购申请"))
        self.with_context(skip_validation_check=True)._write_purchase_request_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_purchase_request_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_purchase_request_submitted" if required else "material_purchase_request_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_approve(self):
        self.ensure_one()
        return self.env["sc.approval.policy"]._approve_submission_review(self)

    def action_cancel(self):
        self._sc_require_material_manager(_("取消采购申请"))
        self._sc_require_state({"draft", "submitted"}, _("取消采购申请"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_purchase_request_state({"state": "cancel"})
        for record in self:
            record._sc_audit_material_transition(
                "material_purchase_request_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("重置采购申请为草稿"))
        self._sc_require_state({"cancel"}, _("重置采购申请为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_purchase_request_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_purchase_request_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True

    def _compute_downstream_counts(self):
        Rfq = self.env["sc.material.rfq"].sudo()
        Order = self.env["purchase.order"].sudo()
        for record in self:
            record.rfq_count = Rfq.search_count(
                [("purchase_request_id", "=", record.id), ("state", "!=", "cancel")]
            )
            if "source_material_purchase_request_id" in Order._fields:
                record.purchase_order_count = Order.search_count(
                    [("source_material_purchase_request_id", "=", record.id), ("state", "!=", "cancel")]
                )
            else:
                record.purchase_order_count = 0

    def _require_approved_for_downstream(self, action_label):
        self.ensure_one()
        self._sc_require_state({"approved"}, action_label)
        self.env["sc.approval.policy"]._assert_submission_approved(self, ("approved",))
        if not self.line_ids:
            raise ValidationError(_("%s前必须维护申请明细。") % action_label)
        self.line_ids._check_qty()

    def _require_supplier_for_downstream(self, action_label):
        self.ensure_one()
        if not self.supplier_id:
            raise ValidationError(_("%s前必须维护拟采购供应商。") % action_label)

    def _prepare_rfq_line_vals(self, line):
        return {
            "source_material_plan_line_id": line.source_material_plan_line_id.id,
            "source_material_purchase_request_line_id": line.id,
            "supplier_id": self.supplier_id.id,
            "product_id": line.product_id.id,
            "material_catalog_id": line.material_catalog_id.id,
            "material_spec": line.material_spec,
            "product_uom_id": line.product_uom_id.id or line.product_id.uom_id.id,
            "qty": line.qty or 1.0,
            "unit_price": line.estimated_unit_price or 0.0,
            "note": line.note,
        }

    def _prepare_rfq_vals(self):
        self.ensure_one()
        return {
            "project_id": self.project_id.id,
            "purchase_request_id": self.id,
            "source_material_plan_id": self.source_material_plan_id.id,
            "due_date": self.required_date,
            "note": _("来源采购申请：%s") % (self.name or self.display_name),
            "line_ids": [
                (0, 0, self._prepare_rfq_line_vals(line))
                for line in self.line_ids
            ],
        }

    def action_create_rfq(self):
        self.ensure_one()
        self._sc_require_purchase_user(_("生成询价单"))
        self._require_approved_for_downstream(_("生成询价单"))
        self._require_supplier_for_downstream(_("生成询价单"))
        Rfq = self.env["sc.material.rfq"].sudo()
        rfq = Rfq.search(
            [("purchase_request_id", "=", self.id), ("state", "!=", "cancel")],
            order="id desc",
            limit=1,
        )
        if not rfq:
            before = self._sc_material_audit_payload()
            rfq = Rfq._sc_create_from_demand(self._prepare_rfq_vals())
            self._sc_audit_material_transition(
                "material_purchase_request_rfq_generated",
                before,
                self._sc_material_audit_payload(),
                action_name="action_create_rfq",
                reason=rfq.display_name,
            )
        return self._action_open_rfq(rfq)

    def _prepare_purchase_order_line_vals(self, line):
        vals = self._sc_purchase_line_values(line)
        vals["source_material_purchase_request_line_id"] = line.id
        seller = line.product_id.with_company(self.company_id)._select_seller(
            partner_id=self.supplier_id, quantity=line.qty, uom_id=line.product_uom_id,
        )
        if not seller:
            vals["price_unit"] = line.estimated_unit_price
        return vals

    def _prepare_purchase_order_vals(self):
        self.ensure_one()
        return {
            "partner_id": self.supplier_id.id,
            "project_id": self.project_id.id,
            "plan_id": self.source_material_plan_id.id,
            "source_material_purchase_request_id": self.id,
            "origin": self.name,
            "order_line": [
                (0, 0, self._prepare_purchase_order_line_vals(line))
                for line in self.line_ids
            ],
        }

    def action_create_purchase_order(self):
        self.ensure_one()
        self._sc_require_purchase_manager(_("生成采购订单"))
        self._require_approved_for_downstream(_("生成采购订单"))
        self._require_supplier_for_downstream(_("生成采购订单"))
        Order = self.env["purchase.order"].sudo()
        order = Order.search(
            [("source_material_purchase_request_id", "=", self.id), ("state", "!=", "cancel")],
            order="id desc",
            limit=1,
        )
        if not order:
            before = self._sc_material_audit_payload()
            pending = self._sc_pending_purchase_item(self.line_ids)
            if pending:
                return pending
            order = Order.create(self._prepare_purchase_order_vals())
            self._sc_audit_material_transition(
                "material_purchase_request_purchase_order_generated",
                before,
                self._sc_material_audit_payload(),
                action_name="action_create_purchase_order",
                reason=order.display_name,
            )
        return self._action_open_purchase_order(order)

    def _action_open_rfq(self, rfq):
        action = self.env.ref("smart_construction_core.action_sc_material_rfq").sudo().read()[0]
        action.update(
            {
                "views": [(self.env.ref("smart_construction_core.view_sc_material_rfq_form").id, "form")],
                "res_id": rfq.id,
                "domain": [("id", "=", rfq.id)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_purchase_request_id": self.id,
                },
            }
        )
        return action

    def _action_open_purchase_order(self, order):
        action = self.env.ref("smart_construction_core.action_sc_purchase_order").sudo().read()[0]
        action.update(
            {
                "views": [(self.env.ref("purchase.purchase_order_form").id, "form")],
                "res_id": order.id,
                "domain": [("id", "=", order.id)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_source_material_purchase_request_id": self.id,
                },
            }
        )
        return action

    def action_view_rfqs(self):
        self.ensure_one()
        action = self.env.ref("smart_construction_core.action_sc_material_rfq").sudo().read()[0]
        action.update(
            {
                "domain": [("purchase_request_id", "=", self.id)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_purchase_request_id": self.id,
                },
            }
        )
        return action

    def action_view_purchase_orders(self):
        self.ensure_one()
        action = self.env.ref("smart_construction_core.action_sc_purchase_order").sudo().read()[0]
        action.update(
            {
                "domain": [("source_material_purchase_request_id", "=", self.id)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_source_material_purchase_request_id": self.id,
                },
            }
        )
        return action

    def _prepare_acceptance_line_vals(self, line):
        return {
            "purchase_request_line_id": line.id,
            "product_id": line.product_id.id,
            "material_catalog_id": line.material_catalog_id.id,
            "material_spec": line.material_spec,
            "product_uom_id": line.product_uom_id.id,
            "planned_qty": line.qty,
            "received_qty": 0.0,
            "accepted_qty": 0.0,
            "issue_note": line.note,
        }


class ScMaterialPurchaseRequestLine(models.Model):
    _name = "sc.material.purchase.request.line"
    _description = "材料采购申请明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "request_id, sequence, id"

    request_id = fields.Many2one("sc.material.purchase.request", string="采购申请", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    source_material_plan_line_id = fields.Many2one("project.material.plan.line", string="来源计划明细", index=True)
    project_id = fields.Many2one("project.project", string="项目", related="request_id.project_id", store=True, index=True)
    source_company_id = fields.Many2one("res.company", string="来源公司", related="request_id.company_id", readonly=True)
    demand_name = fields.Char(string="需求材料", related="source_material_plan_line_id.material_name")
    demand_date = fields.Date(string="需用日期", related="source_material_plan_line_id.plan_id.date_plan")
    product_id = fields.Many2one("product.product", string="采购品项", index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float(string="申请数量", required=True)
    estimated_unit_price = fields.Monetary(string="预计单价", currency_field="currency_id")
    estimated_amount = fields.Monetary(string="预计金额", currency_field="currency_id", compute="_compute_estimated_amount", store=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="币种",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    note = fields.Char(string="备注")

    def write(self, vals):
        self._sc_check_origin_write(vals, "source_material_plan_line_id", "request_id", "material_catalog_id")
        if "product_id" in vals:
            for line in self:
                if line.source_material_plan_line_id and line.product_id.id != vals["product_id"]:
                    document = line.request_id
                    document._sc_require_purchase_manager(_("确认采购品项"))
                    document._sc_require_state({"approved"}, _("确认采购品项"))
                    if line.product_id or not vals["product_id"]:
                        raise ValidationError(_("仅可为尚未确认的需求指定采购品项。"))
        result = super().write(vals)
        if "product_id" in vals:
            for line in self.filtered("source_material_plan_line_id"):
                line.request_id._sc_purchase_line_values(line)
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._sc_check_origin_create(vals, "source_material_plan_line_id")
            self._sc_apply_line_defaults(vals)
        return super().create(vals_list)

    @api.depends("qty", "estimated_unit_price")
    def _compute_estimated_amount(self):
        for record in self:
            record.estimated_amount = record.qty * record.estimated_unit_price

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id and not record.source_material_plan_line_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.constrains(
        "qty",
        "estimated_unit_price",
        "material_catalog_id",
        "product_id",
        "product_uom_id",
    )
    def _check_qty(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("申请数量必须大于0。"))
            if record.estimated_unit_price < 0:
                raise ValidationError(_("预计单价不能为负数。"))


class ScMaterialAcceptance(models.Model):
    _name = "sc.material.acceptance"
    _description = "材料进场验收"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin", "sc.material.system.default.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)

    _order = "acceptance_date desc, id desc"

    name = fields.Char(string="验收单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    acceptance_date = fields.Date(string="验收日期", default=fields.Date.context_today, index=True, tracking=True)
    supplier_id = fields.Many2one("res.partner", string="供应商", index=True)
    purchase_order_id = fields.Many2one("purchase.order", string="采购订单", index=True)
    purchase_request_id = fields.Many2one("sc.material.purchase.request", string="采购申请", index=True)
    warehouse_id = fields.Many2one("stock.warehouse", string="仓库", index=True)
    dest_location_id = fields.Many2one("stock.location", string="入库库位", index=True)
    inspector_id = fields.Many2one("res.users", string="验收人", default=lambda self: self.env.user, index=True)
    supervisor_inspector_id = fields.Many2one("res.users", string="监理验收人", index=True)
    owner_inspector_id = fields.Many2one("res.users", string="甲方验收人", index=True)
    source_channel = fields.Selection([("pc", "PC"), ("app", "APP"), ("import", "导入")], string="来源端", default="pc", index=True)
    acceptance_flow = fields.Selection(
        [
            ("epc", "EPC验收"),
            ("supervisor", "监理验收"),
            ("owner", "甲方验收"),
            ("sampling", "送检"),
            ("return", "退场验收"),
            ("combined", "组合流程"),
        ],
        string="验收流程",
        default="combined",
        index=True,
    )
    sampling_required = fields.Boolean(string="需要送检")
    sampling_report_ref = fields.Char(string="送检报告编号", index=True)
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "待审批"),
            ("approved", "已审批待验收"),
            ("accepted", "验收通过"),
            ("rejected", "验收不通过"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.material.acceptance.line", "acceptance_id", string="验收明细")
    attachment_ids = fields.Many2many("ir.attachment", string="验收附件")
    note = fields.Text(string="验收说明")
    rejection_reason = fields.Text(string="不通过原因")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        (
            "legacy_material_acceptance_unique",
            "unique(legacy_fact_model, legacy_fact_id)",
            "来源通用材料记录已迁移为材料验收单。",
        ),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("验收状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._apply_purchase_request_defaults(vals)
            self._apply_purchase_order_defaults(vals)
            self._sc_apply_system_defaults(vals, {"project_id": "_sc_default_project_id"})
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.acceptance") or _("材料进场验收")
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state == "approved" or super()._sc_can_save_form()

    def write(self, vals):
        if "state" in vals and self.env.context.get("sc_acceptance_state_token") is not _ACCEPTANCE_STATE_TOKEN:
            raise UserError(_("验收状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_acceptance_state(self, vals):
        return self.with_context(sc_acceptance_state_token=_ACCEPTANCE_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_acceptance_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition("material_acceptance_approved", before, record._sc_material_audit_payload(), action_name="action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_acceptance_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})
            record._sc_audit_material_transition("material_acceptance_approval_rejected", before, record._sc_material_audit_payload(), action_name="action_on_tier_rejected")


    @api.model
    def _apply_purchase_request_defaults(self, vals):
        request_id = vals.get("purchase_request_id")
        if not request_id:
            return vals
        request = self.env["sc.material.purchase.request"].browse(request_id)
        if request.exists():
            vals.setdefault("project_id", request.project_id.id)
            vals.setdefault("note", request.note)
            if not vals.get("line_ids") and request.line_ids:
                vals["line_ids"] = [
                    (0, 0, request._prepare_acceptance_line_vals(line))
                    for line in request.line_ids
                ]
        return vals

    @api.model
    def _apply_purchase_order_defaults(self, vals):
        order_id = vals.get("purchase_order_id")
        if not order_id:
            return vals
        order = self.env["purchase.order"].browse(order_id)
        if order.exists():
            if order.project_id:
                vals.setdefault("project_id", order.project_id.id)
            vals.setdefault("supplier_id", order.partner_id.id)
            if not vals.get("line_ids") and order.order_line:
                vals["line_ids"] = [
                    (0, 0, self._prepare_purchase_order_acceptance_line_vals(line))
                    for line in order.order_line
                ]
        return vals

    @api.model
    def _prepare_purchase_order_acceptance_line_vals(self, line):
        rfq_line = line.source_material_rfq_line_id
        request_line = line.source_material_purchase_request_line_id
        material_catalog = rfq_line.material_catalog_id if rfq_line else request_line.material_catalog_id
        material_spec = rfq_line.material_spec if rfq_line else request_line.material_spec
        return {
            "purchase_order_line_id": line.id,
            "product_id": line.product_id.id,
            "material_catalog_id": material_catalog.id if material_catalog else False,
            "material_spec": material_spec or "",
            "product_uom_id": line.product_uom.id,
            "planned_qty": line.product_qty,
            "received_qty": 0.0,
            "accepted_qty": 0.0,
            "issue_note": line.name,
        }

    @api.onchange("purchase_request_id")
    def _onchange_purchase_request_id(self):
        for record in self:
            request = record.purchase_request_id
            if not request:
                continue
            record.project_id = request.project_id
            if not record.note:
                record.note = request.note
            record.line_ids = [(5, 0, 0)] + [
                (0, 0, request._prepare_acceptance_line_vals(line))
                for line in request.line_ids
            ]

    def action_load_purchase_request_lines(self):
        for record in self:
            record._onchange_purchase_request_id()
        return True

    @api.onchange("purchase_order_id")
    def _onchange_purchase_order_id(self):
        for record in self:
            order = record.purchase_order_id
            if not order:
                continue
            if order.project_id:
                record.project_id = order.project_id
            record.supplier_id = order.partner_id
            record.line_ids = [(5, 0, 0)] + [
                (0, 0, self._prepare_purchase_order_acceptance_line_vals(line))
                for line in order.order_line
            ]

    def action_load_purchase_order_lines(self):
        for record in self:
            record._onchange_purchase_order_id()
        return True

    def action_submit(self):
        self._sc_require_material_user(_("提交材料验收"))
        for record in self:
            record._sc_require_state({"draft", "submitted"}, _("提交材料验收"))
            record.line_ids._check_actual_quantities()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料验收"))
        self.with_context(skip_validation_check=True)._write_acceptance_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_acceptance_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_acceptance_submitted" if required else "material_acceptance_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_accept(self):
        self._sc_require_material_manager(_("验收通过"))
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._sc_require_state({"draft", "approved"}, _("验收通过"))
            record.line_ids._check_actual_quantities()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("验收通过"))
        self._write_acceptance_state({"state": "accepted", "rejection_reason": False})
        for record in self:
            record._sc_audit_material_transition(
                "material_acceptance_accepted",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_accept",
            )
        return True

    def action_reject(self):
        self._sc_require_material_manager(_("验收不通过"))
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._sc_require_state({"draft", "approved"}, _("验收不通过"))
            if not record.rejection_reason:
                raise ValidationError(_("验收不通过前必须填写不通过原因。"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_acceptance_state({"state": "rejected"})
        for record in self:
            record._sc_audit_material_transition(
                "material_acceptance_rejected",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reject",
                reason=record.rejection_reason,
            )
        return True

    def action_cancel(self):
        self._sc_require_material_manager(_("取消材料验收"))
        self._sc_require_state({"draft", "submitted", "approved"}, _("取消材料验收"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_acceptance_state({"state": "cancel"})
        for record in self:
            record._sc_audit_material_transition(
                "material_acceptance_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("重置材料验收为草稿"))
        self._sc_require_state({"cancel", "rejected"}, _("重置材料验收为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_acceptance_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_acceptance_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True


class ScMaterialAcceptanceLine(models.Model):
    _name = "sc.material.acceptance.line"
    _description = "材料进场验收明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "acceptance_id, sequence, id"

    acceptance_id = fields.Many2one("sc.material.acceptance", string="验收单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="acceptance_id.project_id", store=True, index=True)
    purchase_request_line_id = fields.Many2one("sc.material.purchase.request.line", string="来源申请明细", index=True)
    purchase_order_line_id = fields.Many2one("purchase.order.line", string="来源采购明细", index=True)
    product_id = fields.Many2one("product.product", string="材料", required=True, index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    planned_qty = fields.Float(string="计划数量")
    received_qty = fields.Float(string="到场数量", required=True)
    accepted_qty = fields.Float(string="合格数量")
    rejected_qty = fields.Float(string="不合格数量")
    sampled_qty = fields.Float(string="送检数量")
    returned_qty = fields.Float(string="退场数量")
    result = fields.Selection([("accepted", "合格"), ("partial", "部分合格"), ("rejected", "不合格")], string="验收结果", index=True)
    quality_status = fields.Selection([("unknown", "未判定"), ("qualified", "合格"), ("unqualified", "不合格")], string="质量状态", default="unknown", index=True)
    issue_note = fields.Text(string="问题说明")

    @api.depends(
        "acceptance_id.name",
        "material_catalog_id.display_name",
        "product_id.display_name",
        "material_spec",
    )
    def _compute_display_name(self):
        for record in self:
            document_name = record.acceptance_id.name or _("验收单")
            material_name = record.material_catalog_id.display_name or record.product_id.display_name or _("材料")
            parts = [document_name, material_name]
            if record.material_spec and record.material_spec not in material_name:
                parts.append(record.material_spec)
            record.display_name = " / ".join(parts)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            source = self.env["purchase.order.line"].browse(vals.get("purchase_order_line_id"))
            if source:
                source.check_access_rights("read")
                source.check_access_rule("read")
                acceptance = self.env["sc.material.acceptance"].browse(vals.get("acceptance_id"))
                acceptance.check_access_rights("read")
                acceptance.check_access_rule("read")
                order = source.order_id
                if (
                    order != acceptance.purchase_order_id or order.company_id != acceptance.company_id
                    or (source.project_id or order.project_id) != acceptance.project_id
                ):
                    raise ValidationError(_("验收明细必须来自本单同公司、同项目的采购订单行。"))
                self._sc_apply_receipt_source_product(vals, source.product_id)
            self._sc_apply_line_defaults(vals, default_qty=False)
            if source:
                self._sc_apply_receipt_source_product(vals, source.product_id)
            # Odoo Float treats an unset value as zero. Never infer one observation from another.
            vals.setdefault("received_qty", 0.0)
            vals.setdefault("accepted_qty", 0.0)
        return super().create(vals_list)

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.constrains(
        "received_qty",
        "accepted_qty",
        "rejected_qty",
        "sampled_qty",
        "returned_qty",
        "material_catalog_id",
        "product_id",
        "product_uom_id",
    )
    def _check_quantities(self):
        self._sc_validate_material_uom()
        for record in self:
            rounding = record._actual_qty_rounding()
            digits = record.env["decimal.precision"].precision_get("Product Unit of Measure")
            for qty in (record.received_qty, record.accepted_qty, record.rejected_qty, record.returned_qty):
                if not math.isfinite(qty) or qty < 0:
                    raise ValidationError(_("材料验收数量必须是非负数。"))
                # A balanced total can still contain fractions outside the UoM step.
                # Allow binary float noise only, never round entered quantities into balance.
                rounded = float_round(qty, precision_rounding=rounding)
                product_qty = float_round(qty, precision_digits=digits)
                if (qty and not rounded) or max(abs(qty - rounded), abs(qty - product_qty)) > 2 * math.ulp(qty):
                    raise ValidationError(_("到场、合格、不合格和退场数量必须符合材料单位的舍入精度。"))
            if record.sampled_qty < 0:
                raise ValidationError(_("送检数量不能为负数。"))
            if record._compare_actual_quantities() < 0:
                raise ValidationError(_("合格数量与不合格数量之和不能大于到场数量。"))
            if float_compare(record.returned_qty, record.rejected_qty, precision_rounding=rounding) > 0:
                raise ValidationError(_("退场数量不能大于不合格数量。"))

    def _actual_qty_rounding(self):
        rounding = (self.product_uom_id or self.product_id.uom_id).rounding
        if not rounding or not math.isfinite(rounding) or rounding <= 0:
            raise ValidationError(_("请检查材料单位的舍入精度。"))
        return rounding

    def _compare_actual_quantities(self):
        return float_compare(
            self.received_qty, self.accepted_qty + self.rejected_qty,
            precision_rounding=self._actual_qty_rounding(),
        )

    def _check_actual_quantities(self):
        if not self:
            raise ValidationError(_("请先维护验收明细。"))
        self._check_quantities()
        for line in self:
            if line.received_qty <= 0:
                raise ValidationError(_("请填写本次实际到场数量。"))
            if line._compare_actual_quantities() != 0:
                raise ValidationError(_("合格数量与不合格数量之和必须等于本次到场数量。"))
            expected = "rejected" if not line.accepted_qty else "partial" if line.rejected_qty else "accepted"
            if line.result != expected:
                raise ValidationError(_("请选择与合格、不合格数量一致的验收结果。"))


class ScMaterialInbound(models.Model):
    _name = "sc.material.inbound"
    _description = "材料入库单"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.material.system.default.mixin", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)

    _order = "inbound_date desc, id desc"

    name = fields.Char(string="入库单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    inbound_date = fields.Date(string="入库日期", default=fields.Date.context_today, index=True, tracking=True)
    acceptance_id = fields.Many2one(
        "sc.material.acceptance",
        string="来源验收单",
        domain="[('state', '=', 'accepted')]",
        index=True,
    )
    supplier_id = fields.Many2one("res.partner", string="供应商", index=True)
    receipt_route = fields.Selection(
        [("warehouse", "仓库收货"), ("project", "供应商直送项目")],
        string="收货方式", required=True, default="warehouse",
    )
    warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="入库仓库",
        index=True,
    )
    dest_location_id = fields.Many2one(
        "stock.location",
        string="入库库位",
        index=True,
    )
    keeper_id = fields.Many2one("res.users", string="仓管员", default=lambda self: self.env.user, index=True)
    stock_picking_id = fields.Many2one("stock.picking", string="原生仓库收货单", readonly=True, copy=False, index=True)
    currency_id = fields.Many2one("res.currency", string="币种", related="project_id.company_id.currency_id", store=True)
    operation_strategy = fields.Selection(
        related="project_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
        index=True,
    )
    document_status = fields.Char(
        string="单据状态",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    project_name_display = fields.Char(
        string="项目名称",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    amount_total = fields.Monetary(string="金额合计", currency_field="currency_id", compute="_compute_amount_total", store=True)
    tax_included_amount = fields.Monetary(
        string="含税金额",
        currency_field="currency_id",
        compute="_compute_tax_included_amount",
        store=True,
        readonly=True,
    )
    tax_rate_text = fields.Char(
        string="税率",
        compute="_compute_inbound_boundary_fields",
        store=True,
        readonly=True,
    )
    payment_paid_amount = fields.Monetary(
        string="已付款金额",
        currency_field="currency_id",
        compute="_compute_inbound_boundary_fields",
        store=True,
        readonly=True,
    )
    payment_unpaid_amount = fields.Monetary(
        string="未付款金额",
        currency_field="currency_id",
        compute="_compute_inbound_boundary_fields",
        store=True,
        readonly=True,
    )
    settlement_settled_amount = fields.Monetary(
        string="已结算金额",
        currency_field="currency_id",
        compute="_compute_inbound_boundary_fields",
        store=True,
        readonly=True,
    )
    material_name_summary = fields.Char(string="材料名称", compute="_compute_inbound_line_summaries", store=True)
    material_spec_summary = fields.Char(string="规格型号", compute="_compute_inbound_line_summaries", store=True)
    material_uom_summary = fields.Char(string="单位", compute="_compute_inbound_line_summaries", store=True)
    quantity_summary = fields.Char(string="数量", compute="_compute_inbound_line_summaries", store=True)
    total_qty = fields.Float(string="入库数量合计", compute="_compute_inbound_line_summaries", store=True)
    unit_price_summary = fields.Char(string="单价", compute="_compute_inbound_line_summaries", store=True)
    line_note_summary = fields.Char(string="备注", compute="_compute_inbound_line_summaries", store=True)
    payment_status_text = fields.Char(
        string="付款状态",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    settlement_status_text = fields.Char(
        string="结算状态",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    source_created_by = fields.Char(
        string="录入人",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    source_created_at = fields.Datetime(
        string="录入时间",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    buyer_name = fields.Char(
        string="采购人",
        compute="_compute_inbound_formal_visible_fields",
        store=True,
        readonly=True,
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "待审批"),
            ("approved", "已审批"),
            ("received", "已入库"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_inbound_attachment_rel",
        "inbound_id",
        "attachment_id",
        string="附件",
    )
    line_ids = fields.One2many("sc.material.inbound.line", "inbound_id", string="入库明细")
    note = fields.Text(string="入库说明")
    source_transfer_outbound_id = fields.Many2one(
        "sc.material.outbound",
        string="来源调拨出库单",
        readonly=True,
        copy=False,
        index=True,
    )
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        (
            "material_inbound_receipt_picking_unique", "unique(stock_picking_id)",
            "原生仓库收货单已关联其他材料入库单。",
        ),
        (
            "legacy_material_inbound_unique",
            "unique(legacy_fact_model, legacy_fact_id)",
            "来源通用材料入库记录已迁移为入库单。",
        ),
        (
            "source_transfer_outbound_unique",
            "unique(source_transfer_outbound_id)",
            "同一调拨出库单只能生成一张调入入库单。",
        ),
    ]

    @api.model
    def _default_warehouse_id(self):
        return self._sc_default_warehouse_id()

    @api.model
    def _default_dest_location_id(self):
        return self._sc_default_location_id(self._default_warehouse_id())

    @api.depends("line_ids.amount")
    def _compute_amount_total(self):
        for record in self:
            record.amount_total = sum(record.line_ids.mapped("amount"))

    @api.depends("amount_total")
    def _compute_tax_included_amount(self):
        for record in self:
            record.tax_included_amount = record.amount_total

    @api.depends("amount_total")
    def _compute_inbound_boundary_fields(self):
        for record in self:
            amount = record.amount_total or 0.0
            record.tax_rate_text = False
            record.payment_paid_amount = 0.0
            record.payment_unpaid_amount = amount
            record.settlement_settled_amount = 0.0

    @api.depends(
        "project_id",
        "create_uid",
        "create_date",
        "state", "validation_status",
    )
    def _compute_inbound_formal_visible_fields(self):
        state_labels = dict(self._fields["state"].selection)
        for record in self:
            record.document_status = record._sc_approval_state_label() or state_labels.get(record.state) or False
            record.project_name_display = record.project_id.display_name if record.project_id else False
            record.payment_status_text = False
            record.settlement_status_text = False
            record.source_created_by = record.create_uid.name if record.create_uid else False
            record.source_created_at = record.create_date or False
            record.buyer_name = False

    @api.depends(
        "line_ids.product_id",
        "line_ids.material_catalog_id",
        "line_ids.material_spec",
        "line_ids.product_uom_id",
        "line_ids.qty",
        "line_ids.unit_price",
        "line_ids.note",
    )
    def _compute_inbound_line_summaries(self):
        for record in self:
            record.material_name_summary = record._summarize_inbound_line_text(
                line.material_catalog_id.display_name or line.product_id.display_name
                for line in record.line_ids
            )
            record.material_spec_summary = record._summarize_inbound_line_text(
                record.line_ids.mapped("material_spec")
            )
            record.material_uom_summary = record._summarize_inbound_line_text(
                record.line_ids.mapped("product_uom_id.name")
            )
            record.quantity_summary = record._summarize_inbound_line_text(
                record._format_summary_number(line.qty) for line in record.line_ids
            )
            record.total_qty = sum(record.line_ids.mapped("qty"))
            record.unit_price_summary = record._summarize_inbound_line_text(
                record._format_summary_number(line.unit_price) for line in record.line_ids
            )
            record.line_note_summary = record._summarize_inbound_line_text(record.line_ids.mapped("note"))

    @api.model
    def _format_summary_number(self, value):
        value = value or 0.0
        return ("%s" % value).rstrip("0").rstrip(".")

    @api.model
    def _summarize_inbound_line_text(self, values, limit=3):
        values = list(values)
        texts = []
        for value in values:
            if value in (False, None, "") or value in texts:
                continue
            texts.append(value)
            if len(texts) >= limit:
                break
        suffix = "等" if len([value for value in values if value not in (False, None, "")]) > len(texts) else ""
        return "、".join(texts) + suffix if texts else False

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("入库状态必须通过办理动作产生。"))
        if any(vals.get("stock_picking_id", self.env.context.get("default_stock_picking_id")) for vals in vals_list):
            raise ValidationError(_("原生仓库收货单必须通过办理动作关联。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._sc_apply_system_defaults(vals, {"project_id": "_sc_default_project_id"})
            acceptance = self.env["sc.material.acceptance"].browse(
                vals.get("acceptance_id", self.env.context.get("default_acceptance_id"))
            )
            route = vals.get("receipt_route", self.env.context.get("default_receipt_route", "warehouse"))
            if route == "warehouse" and not acceptance.purchase_order_id:
                self._sc_apply_system_defaults(vals, {"warehouse_id": "_sc_default_warehouse_id"})
                if not vals.get("dest_location_id"):
                    vals["dest_location_id"] = self._sc_default_location_id(vals.get("warehouse_id"))
                    self._sc_mark_system_defaults(vals, ["dest_location_id"])
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.inbound") or _("材料入库单")
        return super().create(vals_list)

    def write(self, vals):
        managed = self.env.context.get("sc_inbound_state_token") is _INBOUND_STATE_TOKEN
        if not managed and {"state", "stock_picking_id"}.intersection(vals):
            raise UserError(_("入库状态及原生收货单必须通过办理动作产生。"))
        if not managed and {
            "receipt_route", "acceptance_id", "project_id", "supplier_id",
            "warehouse_id", "dest_location_id", "line_ids",
        }.intersection(vals):
            self._check_receipt_editable()
        return super().write(vals)

    def unlink(self):
        self._check_receipt_editable()
        return super().unlink()

    def _check_receipt_editable(self):
        if any(rec.stock_picking_id or (rec.acceptance_id.purchase_order_id and rec.state == "received") for rec in self):
            raise ValidationError(_("已确认或已接续原生收货的采购入库来源及收货明细不得修改。"))

    def _write_inbound_state(self, vals):
        return self.with_context(sc_inbound_state_token=_INBOUND_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_inbound_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition("material_inbound_approved", before, record._sc_material_audit_payload(), action_name="action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_inbound_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})
            record._sc_audit_material_transition("material_inbound_rejected", before, record._sc_material_audit_payload(), action_name="action_on_tier_rejected")


    @api.onchange("receipt_route")
    def _onchange_receipt_route(self):
        if self.receipt_route == "project":
            self.warehouse_id = False
            self.dest_location_id = False

    @api.onchange("warehouse_id")
    def _onchange_warehouse_id(self):
        for record in self:
            if record.warehouse_id and not record.dest_location_id and not record.acceptance_id.purchase_order_id:
                record.dest_location_id = record.warehouse_id.lot_stock_id

    @api.onchange("acceptance_id")
    def _onchange_acceptance_id(self):
        for record in self:
            acceptance = record.acceptance_id
            if not acceptance:
                continue
            record.project_id = acceptance.project_id
            record.supplier_id = acceptance.supplier_id
            record.line_ids = [(5, 0, 0)] + [
                (0, 0, record._prepare_acceptance_inbound_line_vals(line))
                for line in acceptance.line_ids
                if line.result in ("accepted", "partial") and line.accepted_qty > 0
            ]

    def _prepare_acceptance_inbound_line_vals(self, line):
        self.ensure_one()
        line._sc_validate_material_uom()
        product = line.product_id
        target_uom = line.product_uom_id or product.uom_id
        source_uom = target_uom
        source_price = 0.0
        if line.purchase_order_line_id:
            source = line.purchase_order_line_id
            if source.product_id != product:
                raise ValidationError(_("验收明细与来源采购订单的产品身份不一致。"))
            source_uom = source.product_uom
            source_price = source.price_unit
        elif line.purchase_request_line_id:
            source = line.purchase_request_line_id
            if source.product_id != product:
                raise ValidationError(_("验收明细与来源采购申请的产品身份不一致。"))
            source_uom = source.product_uom_id
            source_price = source.estimated_unit_price
        if (
            source_uom
            and target_uom
            and source_uom.category_id != target_uom.category_id
        ):
            raise ValidationError(_("采购来源单位与入库单位必须同类别。"))
        if source_uom and target_uom and source_uom != target_uom:
            source_price = source_uom._compute_price(source_price, target_uom)
        return {
            "acceptance_line_id": line.id,
            "product_id": product.id,
            "material_catalog_id": line.material_catalog_id.id,
            "material_spec": line.material_spec,
            "product_uom_id": target_uom.id,
            "qty": line.accepted_qty,
            "unit_price": source_price,
            "note": line.issue_note,
        }

    def action_load_acceptance_lines(self):
        for record in self:
            record._onchange_acceptance_id()
        return True

    def action_submit(self):
        self._sc_require_material_user(_("提交材料入库"))
        for record in self:
            record._sc_require_state({"draft", "submitted"}, _("提交材料入库"))
            if not record.line_ids:
                raise ValidationError(_("提交入库前必须维护入库明细。"))
            record.line_ids._check_qty()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料入库"))
        # A rejected attempt still owns tier rows until the shared submission
        # router restarts it. Only this token-protected transition may cross
        # the old tier write lock; callers still cannot write state directly.
        self.with_context(skip_validation_check=True)._write_inbound_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_inbound_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_inbound_submitted" if required else "material_inbound_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def _purchase_receipt_quantities(self, *, lock=False):
        self.ensure_one()
        acceptance = self.acceptance_id
        order = acceptance.purchase_order_id
        if not order:
            if self.receipt_route == "project":
                raise ValidationError(_("供应商直送必须关联采购验收。"))
            return {}
        if order.state not in ("purchase", "done"):
            raise ValidationError(_("采购订单须已确认且未取消，才能确认实收。"))
        if (
            acceptance.state != "accepted" or acceptance.project_id != self.project_id
            or order.company_id != self.company_id or acceptance.supplier_id != self.supplier_id
            or self.supplier_id != order.partner_id
        ):
            raise ValidationError(_("采购入库须与已通过的验收同项目、公司及供应商。"))
        if self.receipt_route == "project" and (self.warehouse_id or self.dest_location_id or self.stock_picking_id):
            raise ValidationError(_("供应商直送项目不得指定中央仓库、仓库库位或原生仓库收货单。"))
        if not self.line_ids:
            raise ValidationError(_("采购入库必须包含已接受的验收明细。"))
        by_source = {}
        by_order_line = {}
        for line in self.line_ids:
            source = line.acceptance_line_id
            purchase_line = source.purchase_order_line_id
            if (
                not source or source.acceptance_id != acceptance
                or source.result not in ("accepted", "partial")
                or not purchase_line or purchase_line.order_id != order
                or (purchase_line.project_id or order.project_id) != self.project_id
                or source.product_id != line.product_id or purchase_line.product_id != line.product_id
            ):
                raise ValidationError(_("入库明细必须来自本单已接受的采购验收行。"))
            source_uom = source.product_uom_id or source.product_id.uom_id
            line_uom = line.product_uom_id or line.product_id.uom_id
            by_source[source] = by_source.get(source, 0) + line_uom._compute_quantity(
                line.qty, source_uom, round=False,
            )
            by_order_line[purchase_line] = by_order_line.get(purchase_line, 0) + line_uom._compute_quantity(
                line.qty, purchase_line.product_uom, round=False,
            )
        source_lines = self.line_ids.acceptance_line_id
        order_lines = source_lines.purchase_order_line_id
        if lock:
            # Odoo uses repeatable read. Updating the shared source rows forces
            # a competing confirmation with an older snapshot to retry.
            self.env.cr.execute(
                "UPDATE sc_material_acceptance_line SET write_date = write_date "
                "WHERE id IN (SELECT id FROM sc_material_acceptance_line WHERE id = ANY(%s) ORDER BY id FOR UPDATE)",
                [source_lines.ids],
            )
            order_lines._sc_lock_project_receipts()
        # Only the exact, authorized sources above may be counted across record rules.
        consumed = self.env["sc.material.inbound.line"].sudo().search([
            ("acceptance_line_id", "in", source_lines.ids),
            ("inbound_id", "!=", self.id),
            "|", ("inbound_id.state", "=", "received"),
            "&", ("inbound_id.state", "=", "approved"),
            "&", ("inbound_id.stock_picking_id", "!=", False),
            ("inbound_id.stock_picking_id.state", "!=", "cancel"),
        ])
        for source, qty in by_source.items():
            source_uom = source.product_uom_id or source.product_id.uom_id
            used = sum(
                (line.product_uom_id or line.product_id.uom_id)._compute_quantity(line.qty, source_uom, round=False)
                for line in consumed if line.acceptance_line_id == source
            )
            if float_compare(used + qty, source.accepted_qty, precision_rounding=source_uom.rounding) > 0:
                raise ValidationError(_("累计实收数量不能超过来源验收的接受数量。"))
        return by_order_line

    def _native_receipt_moves(self, picking):
        self.ensure_one()
        if (
            picking.company_id != self.company_id or picking.partner_id != self.supplier_id
            or picking.picking_type_code != "incoming" or picking.location_id.usage != "supplier"
            or picking.location_dest_id.usage != "internal"
            or picking.location_dest_id.company_id != self.company_id
            or (self.warehouse_id and picking.picking_type_id.warehouse_id != self.warehouse_id)
            or (self.dest_location_id and picking.location_dest_id != self.dest_location_id)
        ):
            return self.env["stock.move"]
        moves = picking.move_ids.filtered(lambda move: move.state != "cancel")
        if any(
            move.purchase_line_id.order_id != self.acceptance_id.purchase_order_id
            or move.product_id != move.purchase_line_id.product_id
            or move.project_id != self.project_id
            or move.location_dest_id != picking.location_dest_id
            or any(
                line.quantity and (
                    line.product_id != move.product_id or line.location_dest_id != picking.location_dest_id
                )
                for line in move.move_line_ids
            )
            for move in moves
        ):
            return self.env["stock.move"]
        return moves

    def _native_receipt_matches(self, picking, quantities):
        by_line = dict.fromkeys(quantities, 0)
        moves = self._native_receipt_moves(picking)
        if not moves:
            return False
        for move in moves:
            purchase_line = move.purchase_line_id
            actual = move.product_uom._compute_quantity(move.quantity, purchase_line.product_uom, round=False)
            if purchase_line not in quantities and actual:
                return False
            if purchase_line in quantities:
                by_line[purchase_line] += actual
        return all(
            float_compare(actual, quantities[line], precision_rounding=line.product_uom.rounding) == 0
            for line, actual in by_line.items()
        )

    def _get_completed_purchase_receipt(self, quantities):
        self.ensure_one()
        picking = self.stock_picking_id
        candidates = picking or self.acceptance_id.purchase_order_id.picking_ids
        done = candidates.filtered(lambda item: item.state == "done" and self._native_receipt_matches(item, quantities))
        if len(done) > 1:
            raise ValidationError(_("多份已完成的仓库收货单与本批接收数量相同，无法确定唯一来源。"))
        return done

    def action_open_purchase_receipt(self):
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")
        self._sc_require_material_manager(_("办理仓库收货"))
        self.env["sc.approval.policy"].ensure_handling_ready(self, ("approved",))
        self._sc_require_state({"approved"}, _("办理仓库收货"))
        if self.receipt_route != "warehouse" or not self.acceptance_id.purchase_order_id:
            raise ValidationError(_("仅关联采购验收的仓库收货可接续原生收货。"))
        self.line_ids._check_qty()
        quantities = self._purchase_receipt_quantities(lock=True)
        order = self.acceptance_id.purchase_order_id
        picking = self._get_completed_purchase_receipt(quantities)
        if not picking:
            candidates = self.stock_picking_id or order.picking_ids
            pending = {}
            for candidate in candidates.filtered(lambda item: item.state in ("confirmed", "assigned", "partially_available")):
                moves = self._native_receipt_moves(candidate)
                if len(moves) != len(moves.purchase_line_id) or not set(quantities).issubset(set(moves.purchase_line_id)):
                    continue
                if any(
                    float_compare(
                        quantities.get(move.purchase_line_id, 0),
                        move.product_uom._compute_quantity(move.product_uom_qty, move.purchase_line_id.product_uom, round=False),
                        precision_rounding=move.purchase_line_id.product_uom.rounding,
                    ) > 0
                    for move in moves
                ):
                    continue
                pending[candidate] = moves
            if len(pending) != 1:
                raise ValidationError(_("未找到唯一符合项目、库位及接受数量的待收货单。"))
            picking, moves = next(iter(pending.items()))
            if not self.stock_picking_id:
                if any(move.picked or any(line.lot_id or line.lot_name for line in move.move_line_ids) for move in moves):
                    raise ValidationError(_("原生收货已有实际数量或批次，请完成原生办理后再关联。"))
                for move in moves:
                    purchase_line = move.purchase_line_id
                    move.quantity = purchase_line.product_uom._compute_quantity(
                        quantities.get(purchase_line, 0), move.product_uom, round=False,
                    )
        if not self.stock_picking_id:
            self._write_inbound_state({"stock_picking_id": picking.id})
        return picking._sc_material_receipt_window_action()

    def action_receive(self):
        self._sc_require_material_manager(_("确认材料入库"))
        self.check_access_rights("write")
        self.check_access_rule("write")
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._sc_require_state({"draft", "approved"}, _("确认材料入库"))
            if not record.line_ids:
                raise ValidationError(_("确认入库前必须维护入库明细。"))
            record.line_ids._check_qty()
            if record.acceptance_id and record.acceptance_id.state != "accepted":
                raise ValidationError(_("只有验收通过的材料才能办理入库。"))
            quantities = record._purchase_receipt_quantities(lock=True)
            before = record._sc_material_audit_payload()
            if quantities and record.receipt_route == "warehouse":
                picking = record._get_completed_purchase_receipt(quantities)
                if not picking:
                    raise ValidationError(_("请先办理本批次仓库收货，完成原生收货后再确认入库。"))
                record._write_inbound_state({
                    "stock_picking_id": picking.id,
                    "warehouse_id": picking.picking_type_id.warehouse_id.id,
                    "dest_location_id": picking.location_dest_id.id,
                })
            if record.receipt_route == "project":
                for line, qty in quantities.items():
                    line._sc_check_project_receipt_capacity(qty)
            record._sc_warn_system_defaults_on_action(_("确认材料入库"))
            record._write_inbound_state({"state": "received"})
            record._sc_audit_material_transition(
                "material_inbound_received",
                before,
                record._sc_material_audit_payload(),
                action_name="action_receive",
            )
        return True

    def action_cancel(self):
        self._sc_require_material_manager(_("取消材料入库"))
        self._sc_require_state({"draft", "submitted", "approved"}, _("取消材料入库"))
        if any(rec.stock_picking_id and rec.stock_picking_id.state != "cancel" for rec in self):
            raise ValidationError(_("已接续原生收货。请继续办理，或在完成收货前先取消原生收货单。"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_inbound_state({"state": "cancel", "stock_picking_id": False})
        for record in self:
            record._sc_audit_material_transition(
                "material_inbound_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("重置材料入库为草稿"))
        self._sc_require_state({"cancel"}, _("重置材料入库为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_inbound_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_inbound_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True

class ScMaterialInboundLine(models.Model):
    _name = "sc.material.inbound.line"
    _description = "材料入库明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "inbound_id, sequence, id"

    inbound_id = fields.Many2one("sc.material.inbound", string="入库单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="inbound_id.project_id", store=True, index=True)
    operation_strategy = fields.Selection(
        related="inbound_id.operation_strategy",
        string="经营方式",
        store=True,
        readonly=True,
        index=True,
    )
    acceptance_line_id = fields.Many2one("sc.material.acceptance.line", string="来源验收明细", index=True)
    product_id = fields.Many2one("product.product", string="材料", required=True, index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float(string="入库数量", required=True)
    currency_id = fields.Many2one("res.currency", string="币种", related="inbound_id.project_id.company_id.currency_id", store=True)
    unit_price = fields.Float(
        string="单价",
        digits=(16, 8),
        help="按当前明细单位记录；金额在数量乘算后按币种精度入账。",
    )
    amount = fields.Monetary(string="金额", currency_field="currency_id", compute="_compute_amount", store=True)
    note = fields.Char(string="备注")

    @api.depends(
        "inbound_id.name",
        "material_catalog_id.display_name",
        "product_id.display_name",
        "material_spec",
    )
    def _compute_display_name(self):
        for record in self:
            document_name = record.inbound_id.name or _("入库单")
            material_name = record.material_catalog_id.display_name or record.product_id.display_name or _("材料")
            parts = [document_name, material_name]
            if record.material_spec and record.material_spec not in material_name:
                parts.append(record.material_spec)
            record.display_name = " / ".join(parts)

    @api.model_create_multi
    def create(self, vals_list):
        self.env["sc.material.inbound"].browse([
            vals["inbound_id"] for vals in vals_list if vals.get("inbound_id")
        ])._check_receipt_editable()
        for vals in vals_list:
            source = self.env["sc.material.acceptance.line"].browse(vals.get("acceptance_line_id"))
            if source and source.purchase_order_line_id:
                source.check_access_rights("read")
                source.check_access_rule("read")
                inbound = self.env["sc.material.inbound"].browse(vals.get("inbound_id"))
                inbound.check_access_rights("read")
                inbound.check_access_rule("read")
                purchase_line = source.purchase_order_line_id
                purchase_line.check_access_rights("read")
                purchase_line.check_access_rule("read")
                if (
                    source.acceptance_id != inbound.acceptance_id
                    or source.project_id != inbound.project_id
                    or purchase_line.order_id.company_id != inbound.company_id
                    or source.product_id != purchase_line.product_id
                ):
                    raise ValidationError(_("采购入库明细必须来自本单同公司、同项目的验收明细。"))
                self._sc_apply_receipt_source_product(vals, source.product_id)
            self._sc_apply_line_defaults(vals, default_qty=not source)
            if source and source.purchase_order_line_id:
                self._sc_apply_receipt_source_product(vals, source.product_id)
        return super().create(vals_list)

    def write(self, vals):
        if {"inbound_id", "acceptance_line_id", "product_id", "material_catalog_id", "product_uom_id", "qty"}.intersection(vals):
            (self.inbound_id | self.env["sc.material.inbound"].browse(vals.get("inbound_id")))._check_receipt_editable()
        return super().write(vals)

    def unlink(self):
        self.inbound_id._check_receipt_editable()
        return super().unlink()

    @api.depends("qty", "unit_price")
    def _compute_amount(self):
        for record in self:
            currency = (
                record.currency_id
                or record.inbound_id.project_id.company_id.currency_id
                or record.env.company.currency_id
            )
            record.amount = currency.round(record.qty * record.unit_price)

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.constrains("qty", "material_catalog_id", "product_id", "product_uom_id", "acceptance_line_id", "inbound_id")
    def _check_qty(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("入库数量必须大于0。"))
            source = record.acceptance_line_id
            acceptance = record.inbound_id.acceptance_id
            if acceptance or source:
                if not source or source.acceptance_id != acceptance or source.product_id != record.product_id:
                    raise ValidationError(_("入库明细必须对应本单的验收明细和品项。"))
                if source.result not in ("accepted", "partial") or source.accepted_qty <= 0:
                    raise ValidationError(_("只能将验收合格的数量办理入库。"))


class ScMaterialOutbound(models.Model):
    _name = "sc.material.outbound"
    _description = "材料出库单"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.material.system.default.mixin", "sc.approval.draft.form.mixin"]
    _order = "outbound_date desc, id desc"
    _sc_readonly_navigation_button_methods = {"action_open_transfer_inbound"}
    _FACT_IMMUTABLE_FIELDS = {
        "outbound_type", "project_id", "outbound_date", "currency_id",
        "receiver_id", "receiver_user_id", "keeper_id", "purpose", "line_ids",
        "warehouse_id", "source_location_id", "dest_warehouse_id", "dest_location_id",
    }

    name = fields.Char(string="出库单号", required=True, default="新建", tracking=True)
    outbound_type = fields.Selection(
        [
            ("issue", "领用出库"),
            ("return", "退库"),
            ("transfer", "调拨"),
            ("loss", "损耗"),
        ],
        string="出库类型",
        default=lambda self: self.env.context.get("default_outbound_type") or "issue",
        required=True,
        index=True,
        tracking=True,
    )
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        related="project_id.company_id",
        store=True,
        readonly=True,
        index=True,
    )
    outbound_date = fields.Date(string="出库日期", default=fields.Date.context_today, index=True, tracking=True)
    warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="出库仓库",
        required=True,
        index=True,
        default=lambda self: self._sc_default_warehouse_id(),
    )
    source_location_id = fields.Many2one(
        "stock.location",
        string="出库库位",
        required=True,
        index=True,
        default=lambda self: self._sc_default_location_id(),
    )
    receiver_id = fields.Many2one("res.partner", string="领用单位", index=True)
    receiver_user_id = fields.Many2one("res.users", string="领料人", index=True)
    keeper_id = fields.Many2one("res.users", string="仓管员", default=lambda self: self.env.user, index=True)
    dest_warehouse_id = fields.Many2one("stock.warehouse", string="调入仓库", index=True)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_outbound_attachment_rel",
        "outbound_id",
        "attachment_id",
        string="出库附件",
    )
    dest_location_id = fields.Many2one("stock.location", string="调入库位", index=True)
    transfer_inbound_id = fields.Many2one(
        "sc.material.inbound",
        string="调入入库单",
        readonly=True,
        copy=False,
        index=True,
    )
    stock_picking_id = fields.Many2one("stock.picking", string="库存出库单", readonly=True, copy=False, index=True)
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "审批中"),
            ("approved", "已批准"),
            ("issued", "已出库"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.material.outbound.line", "outbound_id", string="出库明细")
    project_material_product_ids = fields.Many2many(
        "product.product", compute="_compute_project_material_products", compute_sudo=False,
    )
    purpose = fields.Char(string="领用用途")
    reject_reason = fields.Char(string="审批驳回原因", readonly=True, copy=False)
    note = fields.Text(string="出库说明")
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    amount_total = fields.Monetary(string="出库金额", currency_field="currency_id", compute="_compute_amount_total", store=True)
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("material_outbound_picking_unique", "unique(stock_picking_id)",
         "原生库存移动已关联其他材料出库单。"),
        (
            "legacy_material_outbound_unique",
            "unique(legacy_fact_model, legacy_fact_id)",
            "来源通用材料出库记录已迁移为出库单。",
        ),
    ]

    @api.depends("outbound_type", "project_id", "warehouse_id", "source_location_id")
    @api.depends_context("uid", "company")
    def _compute_project_material_products(self):
        product_model = self.env["product.product"]
        for record in self:
            record.project_material_product_ids = product_model.browse()
            if record.outbound_type in ("issue", "transfer"):
                buckets = record._sc_project_material_source()
                if buckets:
                    record.project_material_product_ids = product_model.search([
                        ("id", "in", sorted({bucket[0] for bucket, available in buckets.items() if available > 0})),
                        ("type", "=", "product"), ("default_code", "!=", "SC-SYSTEM-DEFAULT-MATERIAL"),
                        ("company_id", "in", [False, record.project_id.company_id.id]),
                    ])

    def _sc_project_material_source(self, product_ids=None, *, require_scope=False):
        self.ensure_one()
        project, warehouse, location = self.project_id, self.warehouse_id, self.source_location_id
        if not project or not warehouse or not location or project.company_id != self.env.company:
            if require_scope:
                raise ValidationError(_("请先选择当前公司已获授权的项目、仓库和实际出库库位。"))
            return {}
        try:
            project.check_access_rights("read")
            project.check_access_rule("read")
            self._check_stock_warehouse_location(warehouse, location)
        except (AccessError, ValidationError):
            if require_scope:
                raise
            return {}
        if location.sc_material_storage_state != "protected":
            if require_scope:
                raise ValidationError(_("请使用已核对启用项目材料保护的实际仓储库位办理项目领用或调拨。"))
            return {}
        buckets, _blocked = self.env["stock.quant"]._sc_project_material_buckets(project, location, product_ids)
        return buckets

    @api.depends("line_ids.amount")
    def _compute_amount_total(self):
        for record in self:
            record.amount_total = sum(record.line_ids.mapped("amount"))

    @api.model_create_multi
    def create(self, vals_list):
        if (
            self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
            and any(
                vals.get("state", self.env.context.get("default_state", "draft")) != "draft"
                or vals.get("stock_picking_id", self.env.context.get("default_stock_picking_id"))
                for vals in vals_list
            )
        ):
            raise UserError(_("材料出库状态及库存凭证只能通过受控业务动作维护。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._sc_apply_system_defaults(
                vals,
                {
                    "project_id": "_sc_default_project_id",
                    "warehouse_id": "_sc_default_warehouse_id",
                },
            )
            if not vals.get("source_location_id"):
                vals["source_location_id"] = self._sc_default_location_id(vals.get("warehouse_id"))
                self._sc_mark_system_defaults(vals, ["source_location_id"])
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.outbound") or _("材料出库单")
        return super().create(vals_list)

    def write(self, vals):
        if (
            {"state", "stock_picking_id"}.intersection(vals)
            and self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
        ):
            raise UserError(_("材料出库状态及库存凭证只能通过受控业务动作维护。"))
        if self._FACT_IMMUTABLE_FIELDS & set(vals):
            locked = self.filtered(lambda record: record.state in ("submitted", "approved", "issued"))
            if locked:
                raise UserError(_("已提交或已出库的材料出库事实不可修改；请先通过受控流程退回草稿。"))
        result = super().write(vals)
        if {"outbound_type", "project_id", "warehouse_id", "source_location_id"} & set(vals):
            self.filtered(lambda record: record.outbound_type in ("issue", "transfer")).line_ids._check_qty()
        return result

    def _write_cost_source_state(self, vals):
        return self.with_context(
            **{_COST_SOURCE_STATE_CONTEXT_KEY: _COST_SOURCE_STATE_TOKEN}
        ).write(vals)

    def unlink(self):
        if self.filtered(lambda record: record.state in ("submitted", "approved", "issued")):
            raise UserError(_("已提交或已出库的材料出库事实不可删除。"))
        return super().unlink()


    def action_submit(self):
        self._sc_require_material_user(_("提交材料出库"))
        for record in self:
            record._sc_require_state({"draft"}, _("提交材料出库"))
            if not record.line_ids:
                raise ValidationError(_("提交出库前必须维护出库明细。"))
            if record.outbound_type == "transfer" and not record.dest_warehouse_id:
                raise ValidationError(_("材料调拨必须维护调入仓库。"))
            if record.outbound_type == "loss" and not record.purpose:
                raise ValidationError(_("材料损耗必须填写损耗原因。"))
            record.line_ids._check_qty()
            record._validate_return_authority(lock=False)
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料出库"))
        self._write_cost_source_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_cost_source_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_outbound_submitted" if required else "material_outbound_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_issue(self):
        self._sc_require_material_manager(_("确认材料出库"))
        self.check_access_rights("write")
        self.check_access_rule("write")
        if not self:
            return True
        with self.env.cr.savepoint():
            self.env.cr.execute(
                "SELECT id FROM sc_material_outbound WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                [self.ids],
            )
            self.invalidate_recordset(["state", "stock_picking_id"])
            pending = self.sorted("id").filtered(
                lambda record: record.state != "issued" or record.stock_picking_id.state != "done",
            )
            locations = self.env["stock.location"]
            for record in pending:
                self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
                record._sc_require_state({"draft", "approved"}, _("确认材料出库"))
                if not record.line_ids:
                    raise ValidationError(_("确认出库前必须维护出库明细。"))
                if record.outbound_type in ("issue", "return", "transfer"):
                    if record.company_id != record.env.company:
                        raise ValidationError(_("材料出库必须在项目所属公司办理。"))
                    record.project_id.check_access_rights("read")
                    record.project_id.check_access_rule("read")
                    record._check_stock_warehouse_location(record.warehouse_id, record.source_location_id)
                    locations |= record.source_location_id
                if record.outbound_type == "transfer":
                    destination = record.dest_location_id or record.dest_warehouse_id.lot_stock_id
                    record._check_stock_warehouse_location(record.dest_warehouse_id, destination)
                    locations |= destination
            locations.filtered(lambda location: location.sc_material_storage_state == "protected")._sc_lock_physical_stock()
            for record in pending:
                record.line_ids._check_qty()
                if record.outbound_type in ("issue", "return", "loss"):
                    self.env["project.cost.ledger"]._lock_generated_source_headers([(record._name, record.id)])
                record._complete_issue()
        return True

    def _complete_issue(self):
        self.ensure_one()
        if self.outbound_type == "loss" and self.source_location_id.sc_material_storage_state != "ordinary":
            raise ValidationError(_(
                "受保护储位的实物损耗须在原生库存盘点登记实际数量、工程来源和差异原因。"
            ))
        before = self._sc_material_audit_payload()
        self._sc_warn_system_defaults_on_action(_("确认材料出库"))
        self._validate_return_authority(lock=True)
        values = {"state": "issued", "reject_reason": False}
        if self.outbound_type in ("issue", "return", "transfer"):
            values["stock_picking_id"] = self._execute_stock_issue().id
        self.with_context(skip_validation_check=True)._write_cost_source_state(values)
        if self.outbound_type in ("issue", "return", "loss"):
            self._sync_cost_ledger_after_issue()
        self._sc_audit_material_transition(
            "material_outbound_issued", before, self._sc_material_audit_payload(), action_name="action_issue",
        )
        return True

    def _check_stock_warehouse_location(self, warehouse, location):
        warehouse.check_access_rights("read")
        warehouse.check_access_rule("read")
        location.check_access_rights("read")
        location.check_access_rule("read")
        if (
            warehouse.company_id != self.company_id or location.company_id != self.company_id
            or not location.active or location.usage != "internal"
            or not location.parent_path.startswith(warehouse.view_location_id.parent_path)
        ):
            raise ValidationError(_("所选库位必须属于当前公司和办理仓库的实际内部库位。"))

    def _execute_stock_issue(self):
        self.ensure_one()
        if self.company_id != self.env.company or self.currency_id != self.company_id.currency_id:
            raise ValidationError(_("材料出库必须在项目所属公司以公司本位币办理。"))
        self.project_id.check_access_rights("read")
        self.project_id.check_access_rule("read")
        self._check_stock_warehouse_location(self.warehouse_id, self.source_location_id)
        source = self.source_location_id
        picking_type = self.warehouse_id.int_type_id
        if not picking_type or picking_type.code != "internal" or picking_type.company_id != self.company_id:
            raise ValidationError(_("办理仓库缺少本公司的原生内部库存移动类型。"))
        origin_moves = self.env["stock.move"]
        if self.outbound_type == "return":
            origins = self.line_ids.origin_issue_line_id.outbound_id
            origin_moves = origins.stock_picking_id.move_ids
            destination = source
            source = origins.stock_picking_id.location_dest_id
            if (
                len(source) != 1 or source.sc_consumption_project_id != self.project_id
                or source.company_id != self.company_id or source.usage != "production"
            ):
                raise ValidationError(_("项目退库必须来自原领用库存凭证的项目专用消耗库位。"))
        elif self.outbound_type == "transfer":
            destination = self.dest_location_id or self.dest_warehouse_id.lot_stock_id
            self._check_stock_warehouse_location(self.dest_warehouse_id, destination)
            if source == destination or destination.parent_path.startswith(source.parent_path):
                raise ValidationError(_("调入库位不得与调出库位相同或位于其下。"))
        else:
            destination = self.env["stock.location"]._sc_material_consumption_location(self.project_id)
        if (source | destination).filtered(
            lambda location: location.usage == "internal" and location.sc_material_storage_state != "protected"
        ):
            raise ValidationError(_("项目材料调拨和领退料必须使用已核对启用保护的实际仓储库位。"))
        moves = []
        for line in self.line_ids:
            line._sc_check_stock_issue_product(check_source=False)
            origin = origin_moves.filtered(lambda move: move.sc_material_outbound_line_id == line.origin_issue_line_id)
            if self.outbound_type == "return" and (
                len(origin) != 1 or origin.state != "done"
                or not origin.sudo().stock_valuation_layer_ids.filtered("quantity")
            ):
                raise ValidationError(_("原领用明细缺少唯一已完成的原生库存移动或原始估值，不能退料。"))
            moves.append((0, 0, {
                "name": line.product_id.display_name,
                "product_id": line.product_id.id,
                "product_uom": (line.product_uom_id or line.product_id.uom_id).id,
                "product_uom_qty": line.qty,
                "company_id": self.company_id.id,
                "location_id": source.id,
                "location_dest_id": destination.id,
                "sc_material_outbound_line_id": line.id,
                "origin_returned_move_id": origin.id,
            }))
        return self.env["stock.picking"]._sc_create_done_material_outbound({
            "origin": self.name,
            "company_id": self.company_id.id,
            "project_id": self.project_id.id,
            "picking_type_id": picking_type.id,
            "location_id": source.id,
            "location_dest_id": destination.id,
            "move_ids": moves,
        })

    def _check_state_from_condition(self):
        self.ensure_one()
        parent = getattr(super(), "_check_state_from_condition", None)
        base_ok = parent() if parent else False
        return base_ok or self.state == "submitted"

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_cost_source_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_outbound_approved", before, record._sc_material_audit_payload(),
                action_name="action_on_tier_approved",
            )

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_cost_source_state(
                {"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()}
            )
            record._sc_audit_material_transition(
                "material_outbound_rejected", before, record._sc_material_audit_payload(),
                action_name="action_on_tier_rejected",
            )

    def action_open_transfer_inbound(self):
        self.ensure_one()
        inbound = self.env["sc.material.inbound"].search([("source_transfer_outbound_id", "=", self.id)], limit=1)
        if not inbound:
            raise ValidationError(_("当前调拨出库单尚未生成调入入库单。"))
        action = self.env.ref("smart_construction_core.action_sc_material_inbound_handling").sudo().read()[0]
        action.update(
            {
                "views": [(self.env.ref("smart_construction_core.view_sc_material_inbound_form").id, "form")],
                "res_id": inbound.id,
                "domain": [("id", "=", inbound.id)],
                "context": {"default_source_transfer_outbound_id": self.id},
            }
        )
        return action

    def _prepare_cost_ledger_vals(self, line, cost_code, *, source_amount=None):
        material_name = line.material_catalog_id.display_name or line.product_id.display_name or self.name
        sign = -1 if self.outbound_type == "return" else 1
        authority_line = line.origin_issue_line_id if sign < 0 else line
        unit_price = authority_line.unit_price
        source_currency = authority_line.outbound_id.currency_id if sign < 0 else self.currency_id
        return {
            "project_id": self.project_id.id,
            "cost_code_id": cost_code.id,
            "date": self.outbound_date or fields.Date.context_today(self),
            "qty": sign * line.qty,
            "uom_id": line.product_uom_id.id or line.product_id.uom_id.id,
            "source_amount": sign * line.qty * unit_price if source_amount is None else source_amount,
            "source_currency_id": source_currency.id,
            "partner_id": self.receiver_id.id,
            "source_model": self._name,
            "source_id": self.id,
            "source_line_id": line.id,
            "note": "%s - %s%s" % (
                self.name,
                material_name,
                "（项目退库冲减）" if sign < 0 else "",
            ),
        }

    def _validate_return_authority(self, lock=False):
        """Require every project return to reverse a locked issued line."""
        returns = self.filtered(lambda outbound: outbound.outbound_type == "return")
        if not returns:
            return True
        return_lines = returns.mapped("line_ids")
        missing = return_lines.filtered(lambda line: not line.origin_issue_line_id)
        if missing:
            raise ValidationError(_("项目退库明细必须选择原领用出库明细。"))
        origins = return_lines.mapped("origin_issue_line_id")
        origins.check_access_rights("read")
        origins.check_access_rule("read")
        for line in return_lines:
            original = line.origin_issue_line_id.outbound_id
            if original.project_id != line.outbound_id.project_id or original.company_id != line.outbound_id.company_id:
                raise ValidationError(_("项目退库与原领用明细必须属于同一公司和项目。"))
        origin_ids = sorted(origins.ids)
        if lock and origin_ids:
            self.env.cr.execute(
                "SELECT id FROM sc_material_outbound_line WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
                [origin_ids],
            )
            return_lines.invalidate_recordset()
            return_lines.mapped("origin_issue_line_id").invalidate_recordset(["returned_qty"])
        current_qty = {}
        for line in return_lines:
            origin_id = line.origin_issue_line_id.id
            current_qty[origin_id] = current_qty.get(origin_id, 0.0) + line.qty
        for line in return_lines:
            origin = line.origin_issue_line_id
            original = origin.outbound_id
            if original.outbound_type != "issue" or original.state != "issued" or original.stock_picking_id.state != "done":
                raise ValidationError(_("项目退库只能冲销已确认的领用出库明细。"))
            if origin.product_id != line.product_id or origin.product_uom_id != line.product_uom_id:
                raise ValidationError(_("项目退库的材料和单位必须与原领用明细一致。"))
            if origin.outbound_id.currency_id != line.outbound_id.currency_id:
                raise ValidationError(_("项目退库币种必须与原领用明细一致。"))
            if float_compare(
                origin.returned_qty + current_qty[origin.id],
                origin.qty,
                precision_rounding=origin.product_uom_id.rounding,
            ) > 0:
                raise ValidationError(_("项目退库累计数量不能超过原领用数量。"))
        if lock and current_qty:
            for origin_id in sorted(current_qty):
                origin = self.env["sc.material.outbound.line"].browse(origin_id)
                self.env.cr.execute(
                    "UPDATE sc_material_outbound_line SET returned_qty = %s WHERE id = %s",
                    [origin.returned_qty + current_qty[origin_id], origin_id],
                )
            self.env["sc.material.outbound.line"].browse(origin_ids).invalidate_recordset(
                ["returned_qty"], flush=False
            )
        return True

    def _sync_cost_ledger_after_issue(self):
        self.ensure_one()
        cost_code = self._sc_get_or_create_material_cost_code()
        ledger = self.env["project.cost.ledger"].sudo()
        if self.outbound_type == "loss":
            return ledger._upsert_generated_cost_rows([
                self._prepare_cost_ledger_vals(line, cost_code) for line in self.line_ids
            ])
        currency = self.currency_id
        moves = {move.sc_material_outbound_line_id: move for move in self.stock_picking_id.move_ids}
        previous_returns = {}
        values = []
        for line in self.line_ids.sorted("id"):
            if self.outbound_type == "return":
                if not moves[line].sudo().stock_valuation_layer_ids.filtered("quantity"):
                    raise ValidationError(_("原生退料没有生成反向库存估值，不能确认项目退库。"))
                origin = line.origin_issue_line_id
                original_cost = origin.consumption_cost_id.sudo()
                if (
                    not original_cost or original_cost.recognition_state != "active"
                    or original_cost.source_model != self._name
                    or original_cost.source_id != origin.outbound_id.id
                    or original_cost.source_line_id != origin.id
                    or original_cost.source_currency_id != currency or original_cost.source_amount < 0
                ):
                    raise ValidationError(_("原领用明细缺少有效的原项目消耗成本，不能冲减。"))
                previous = previous_returns.get(origin)
                if previous is None:
                    previous = origin.returned_qty - sum(
                        self.line_ids.filtered(lambda item: item.origin_issue_line_id == origin).mapped("qty")
                    )
                cumulative = previous + line.qty
                source_amount = currency.round(original_cost.source_amount * previous / origin.qty) - currency.round(
                    original_cost.source_amount * cumulative / origin.qty
                )
                previous_returns[origin] = cumulative
            else:
                layers = moves[line].sudo().stock_valuation_layer_ids
                if not layers:
                    raise ValidationError(_("原生领用没有生成库存估值，不能确认项目材料消耗。"))
                source_amount = -sum(layers.mapped("value"))
                if currency.compare_amounts(source_amount, 0) < 0:
                    raise ValidationError(_("原生领用库存估值方向不正确。"))
            values.append(self._prepare_cost_ledger_vals(line, cost_code, source_amount=source_amount))
        rows = ledger._upsert_generated_cost_rows(values)
        for row in rows:
            self.line_ids.browse(row.source_line_id).with_context(**{
                _COST_SOURCE_STATE_CONTEXT_KEY: _COST_SOURCE_STATE_TOKEN,
            }).write({"consumption_cost_id": row.id, "unit_price": abs(row.source_amount / row.qty)})
        return rows

    def action_cancel(self):
        self._sc_require_material_manager(_("取消材料出库"))
        self._sc_require_state({"draft", "submitted", "approved"}, _("取消材料出库"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_cost_source_state({"state": "cancel"})
        for record in self:
            record._sc_audit_material_transition(
                "material_outbound_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("重置材料出库为草稿"))
        self._sc_require_state({"cancel"}, _("重置材料出库为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_cost_source_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_outbound_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True


class ScMaterialOutboundLine(models.Model):
    _name = "sc.material.outbound.line"
    _description = "材料出库明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "outbound_id, sequence, id"
    _FACT_IMMUTABLE_FIELDS = {
        "outbound_id", "product_id", "material_catalog_id", "material_spec",
        "product_uom_id", "qty", "unit_price", "origin_issue_line_id", "return_lot_id",
    }

    outbound_id = fields.Many2one("sc.material.outbound", string="出库单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="outbound_id.project_id", store=True, index=True)
    product_id = fields.Many2one("product.product", string="材料", required=True, index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float(string="出库数量", required=True)
    currency_id = fields.Many2one("res.currency", string="币种", related="outbound_id.currency_id", store=True, readonly=True)
    unit_price = fields.Monetary(string="出库单价", currency_field="currency_id")
    origin_issue_line_id = fields.Many2one(
        "sc.material.outbound.line",
        string="原领用明细",
        ondelete="restrict",
        index=True,
        copy=False,
        domain="[('outbound_id.outbound_type', '=', 'issue'), ('outbound_id.state', '=', 'issued'), ('project_id', '=', project_id)]",
        help="退库必须引用已确认的原领用行；数量和计价均以该行作为冲销权威。",
    )
    returned_qty = fields.Float(
        string="累计已退数量",
        readonly=True,
        copy=False,
        help="已确认退库对本领用行的累计冲销数量，由确认服务在原行锁内维护。",
    )
    return_lot_id = fields.Many2one("stock.lot", string="退回批次/序列号", index=True, copy=False)
    consumption_cost_id = fields.Many2one(
        "project.cost.ledger", string="项目材料消耗成本", readonly=True, index=True, copy=False,
    )
    amount = fields.Monetary(string="出库金额", currency_field="currency_id", compute="_compute_amount", store=True)
    note = fields.Char(string="备注")

    @api.model_create_multi
    def create(self, vals_list):
        if any(
            vals.get("returned_qty", self.env.context.get("default_returned_qty"))
            or vals.get("consumption_cost_id", self.env.context.get("default_consumption_cost_id"))
            for vals in vals_list
        ):
            raise UserError(_("累计已退数量和消耗成本来源只能由受控办理维护。"))
        outbound_ids = {
            int(vals["outbound_id"])
            for vals in vals_list
            if vals.get("outbound_id")
        }
        if self.env["sc.material.outbound"].browse(outbound_ids).filtered(
            lambda outbound: outbound.state in ("submitted", "approved", "issued")
        ):
            raise UserError(_("已提交或已出库的材料出库单不能新增明细。"))
        for vals in vals_list:
            outbound = self.env["sc.material.outbound"].browse(vals.get("outbound_id"))
            origin = self.browse(vals.get("origin_issue_line_id"))
            if outbound.outbound_type == "return" and origin:
                origin.check_access_rights("read")
                origin.check_access_rule("read")
                self._sc_apply_receipt_source_product(vals, origin.product_id)
                vals.setdefault("product_uom_id", origin.product_uom_id.id)
            if outbound.outbound_type in ("issue", "return", "transfer"):
                catalog = self.env["sc.material.catalog"].browse(vals.get("material_catalog_id"))
                if catalog:
                    catalog.check_access_rights("read")
                    catalog.check_access_rule("read")
                    catalog_product = catalog._get_native_product()
                    if vals.get("product_id") and vals["product_id"] != catalog_product.id:
                        raise ValidationError(_("材料档案与实际库存品项不一致。"))
                    vals["product_id"] = catalog_product.id
                if not vals.get("product_id"):
                    raise ValidationError(_("出库明细必须明确选择实际库存品项。"))
                if not vals.get("qty") or vals["qty"] <= 0:
                    raise ValidationError(_("出库明细必须填写实际办理数量。"))
                vals["unit_price"] = origin.unit_price if outbound.outbound_type == "return" and origin else 0
            self._sc_apply_line_defaults(vals)
        return super().create(vals_list)

    def write(self, vals):
        managed_cost = self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is _COST_SOURCE_STATE_TOKEN
        if "returned_qty" in vals or ("consumption_cost_id" in vals and not managed_cost):
            raise UserError(_("累计已退数量和消耗成本来源只能由受控办理维护。"))
        if not managed_cost and vals.get("unit_price") and self.filtered(lambda line: line.outbound_id.outbound_type != "loss"):
            raise UserError(_("项目材料领用和退库单价由原生库存及原消耗成本确定。"))
        if self._FACT_IMMUTABLE_FIELDS & set(vals) and not (managed_cost and set(vals) <= {"unit_price", "consumption_cost_id"}):
            if self.filtered(lambda line: line.outbound_id.state in ("submitted", "approved", "issued")):
                raise UserError(_("已提交或已出库的材料出库明细不可修改。"))
        return super().write(vals)

    def unlink(self):
        if self.filtered(lambda line: line.outbound_id.state in ("submitted", "approved", "issued")):
            raise UserError(_("已提交或已出库的材料出库明细不可删除。"))
        return super().unlink()

    @api.depends("qty", "unit_price", "consumption_cost_id.source_amount")
    def _compute_amount(self):
        for record in self:
            record.amount = abs(record.consumption_cost_id.source_amount) if record.consumption_cost_id else record.qty * record.unit_price

    def _sc_check_stock_issue_product(self, *, check_source=True):
        self.ensure_one()
        product = self.product_id
        product.check_access_rights("read")
        product.check_access_rule("read")
        catalog = self.material_catalog_id
        if catalog:
            catalog.check_access_rights("read")
            catalog.check_access_rule("read")
        if (
            not product or not product.active or product.type != "product"
            or product.default_code == "SC-SYSTEM-DEFAULT-MATERIAL"
            or (product.company_id and product.company_id != self.outbound_id.company_id)
            or (catalog and catalog._get_native_product() != product)
            or (self.product_uom_id and self.product_uom_id.category_id != product.uom_id.category_id)
        ):
            raise ValidationError(_("材料出库必须使用当前公司可用的真实库存品项，材料档案须与品项一致。"))

        outbound = self.outbound_id
        if check_source and outbound.outbound_type in ("issue", "transfer"):
            buckets = outbound._sc_project_material_source([product.id], require_scope=True)
            if not any(available > 0 for available in buckets.values()):
                raise ValidationError(_("来源库位没有可辨明的本项目合格材料库存，不能领用或调拨。"))

    def _sc_return_stock_lot(self, original_move):
        self.ensure_one()
        original_lines = original_move.move_line_ids
        original_lots = original_lines.lot_id
        lot = self.return_lot_id or (original_lots if len(original_lots) == 1 else self.env["stock.lot"])
        if not lot or lot not in original_lots:
            raise ValidationError(_("请从原领用库存移动选择实际退回的批次或序列号。"))
        done_returns = original_move.returned_move_ids.filtered(lambda move: move.state == "done").move_line_ids
        outbound_qty = sum(original_lines.filtered(lambda detail: detail.lot_id == lot).mapped("quantity_product_uom"))
        returned_qty = sum(done_returns.filtered(lambda detail: detail.lot_id == lot).mapped("quantity_product_uom"))
        batch_lines = self.outbound_id.line_ids.filtered(lambda line: (
            line.origin_issue_line_id == self.origin_issue_line_id
            and (line.return_lot_id == lot or not line.return_lot_id and len(original_lots) == 1)
        ))
        requested_qty = sum((line.product_uom_id or line.product_id.uom_id)._compute_quantity(
            line.qty, self.product_id.uom_id, round=False,
        ) for line in batch_lines)
        if float_compare(returned_qty + requested_qty, outbound_qty, precision_rounding=self.product_id.uom_id.rounding) > 0:
            raise ValidationError(_("该批次或序列号的累计退料数量超过原领用数量。"))
        return lot

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("origin_issue_line_id")
    def _onchange_origin_issue_line_id(self):
        for record in self.filtered("origin_issue_line_id"):
            origin = record.origin_issue_line_id
            record.product_id = origin.product_id
            record.material_catalog_id = origin.material_catalog_id
            record.material_spec = origin.material_spec
            record.product_uom_id = origin.product_uom_id
            record.unit_price = origin.unit_price

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.constrains("qty", "material_catalog_id", "product_id", "product_uom_id", "outbound_id")
    def _check_qty(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("出库数量必须大于0。"))
            if record.outbound_id.outbound_type in ("issue", "return", "transfer"):
                record._sc_check_stock_issue_product()


class ScMaterialRfq(models.Model):
    _name = "sc.material.rfq"
    _description = "材料询比价"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.approval.draft.form.mixin", "sc.material.system.default.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "rfq_date desc, id desc"

    name = fields.Char(string="询价单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    purchase_request_id = fields.Many2one("sc.material.purchase.request", string="来源采购申请", index=True)
    source_material_plan_id = fields.Many2one("project.material.plan", string="来源材料计划", index=True)
    rfq_date = fields.Date(string="询价日期", default=fields.Date.context_today, index=True)
    due_date = fields.Date(string="报价截止日期", index=True)
    owner_id = fields.Many2one("res.users", string="经办人", default=lambda self: self.env.user, index=True)
    contact_name = fields.Char(string="联系人")
    contact_phone = fields.Char(string="联系电话")
    supplier_ids = fields.Many2many("res.partner", string="参与供应商", compute="_compute_supplier_ids")
    selected_supplier_id = fields.Many2one("res.partner", string="选定供应商", index=True, tracking=True)
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "审批中"), ("approved", "已审批待定价"), ("selected", "已定价"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_rfq_attachment_rel",
        "rfq_id",
        "attachment_id",
        string="附件",
    )
    line_ids = fields.One2many("sc.material.rfq.line", "rfq_id", string="报价明细")
    note = fields.Text(string="询价说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_material_rfq_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用询比价已迁移为专业询比价。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        if any(values.get("state", self.env.context.get("default_state", "draft")) != "draft" for values in vals_list):
            raise UserError(_("询比价状态必须通过办理动作产生。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._sc_check_origin_create(vals, "source_material_plan_id")
            self._sc_apply_system_defaults(vals, {"project_id": "_sc_default_project_id"})
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.rfq") or _("材料询比价")
        return super().create(vals_list)

    def _sc_can_save_form(self):
        self.ensure_one()
        return self.state == "approved" or super()._sc_can_save_form()

    def write(self, vals):
        self._sc_check_origin_write(vals, "source_material_plan_id", "project_id")
        if "state" in vals and self.env.context.get("sc_rfq_state_token") is not _RFQ_STATE_TOKEN:
            raise UserError(_("询比价状态必须通过办理动作产生。"))
        return super().write(vals)

    def _write_rfq_state(self, vals):
        return self.with_context(sc_rfq_state_token=_RFQ_STATE_TOKEN).write(vals)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_rfq_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition("material_rfq_approved", before, record._sc_material_audit_payload(), action_name="action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_rfq_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})
            record._sc_audit_material_transition("material_rfq_rejected", before, record._sc_material_audit_payload(), action_name="action_on_tier_rejected")


    @api.depends("line_ids.supplier_id")
    def _compute_supplier_ids(self):
        for record in self:
            record.supplier_ids = record.line_ids.mapped("supplier_id")

    def action_submit(self):
        self._sc_require_purchase_user(_("提交材料询比价"))
        for record in self:
            record._sc_require_state({"draft", "submitted"}, _("提交材料询比价"))
            if not record.line_ids:
                raise ValidationError(_("发起询价前必须维护报价明细。"))
            record.line_ids._check_values()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料询比价"))
        self.with_context(skip_validation_check=True)._write_rfq_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_rfq_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_rfq_submitted" if required else "material_rfq_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_select(self):
        self._sc_require_purchase_manager(_("选定材料报价"))
        selected_suppliers = {}
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._sc_require_state({"draft", "approved"}, _("选定材料报价"))
            record.line_ids._check_values()
            selected = record.line_ids.filtered("selected")
            if not selected:
                raise ValidationError(_("定价前必须选择至少一条报价。"))
            selected_suppliers[record.id] = selected[0].supplier_id.id
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("选定材料报价"))
        for record in self:
            record._write_rfq_state(
                {
                    "selected_supplier_id": selected_suppliers[record.id],
                    "state": "selected",
                }
            )
        for record in self:
            record._sc_audit_material_transition(
                "material_rfq_selected",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_select",
            )
        return True

    def action_cancel(self):
        self._sc_require_purchase_manager(_("取消材料询比价"))
        self._sc_require_state({"draft", "submitted", "approved"}, _("取消材料询比价"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_rfq_state({"state": "cancel"})
        for record in self:
            record._sc_audit_material_transition(
                "material_rfq_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_purchase_manager(_("重置材料询比价为草稿"))
        self._sc_require_state({"cancel"}, _("重置材料询比价为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_rfq_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_rfq_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True

    def _get_purchase_order_lines(self):
        self.ensure_one()
        selected = self.line_ids.filtered("selected")
        if selected:
            return selected
        if self.selected_supplier_id:
            supplier_lines = self.line_ids.filtered(lambda line: line.supplier_id == self.selected_supplier_id)
            if supplier_lines:
                return supplier_lines
        return self.line_ids.filtered(lambda line: line.quote_status != "abandoned")

    def _prepare_purchase_order_line_vals(self, line):
        return {
            **self._sc_purchase_line_values(line),
            "price_unit": line.unit_price,
            "source_material_rfq_line_id": line.id,
            "source_material_purchase_request_line_id": line.source_material_purchase_request_line_id.id,
        }

    def action_create_purchase_order(self):
        self._sc_require_purchase_manager(_("生成采购订单"))
        purchase_orders = self.env["purchase.order"]
        for record in self:
            record._sc_require_state({"selected"}, _("生成采购订单"))
            self.env["sc.approval.policy"]._assert_submission_approved(record, ("selected",))
            lines = record._get_purchase_order_lines()
            if not lines:
                raise ValidationError(_("生成采购订单前必须维护有效报价明细。"))
            pending = record._sc_pending_purchase_item(lines)
            if pending:
                return pending
            suppliers = lines.mapped("supplier_id")
            if not suppliers:
                raise ValidationError(_("生成采购订单前报价明细必须有供应商。"))
            for supplier in suppliers:
                grouped_lines = lines.filtered(lambda line: line.supplier_id == supplier)
                purchase_orders |= self.env["purchase.order"].create(
                    {
                        "partner_id": supplier.id,
                        "project_id": record.project_id.id,
                        "plan_id": record.source_material_plan_id.id,
                        "source_material_rfq_id": record.id,
                        "origin": record.name,
                        "order_line": [
                            (0, 0, record._prepare_purchase_order_line_vals(line))
                            for line in grouped_lines
                        ],
                    }
                )
        action = self.env.ref("smart_construction_core.action_sc_purchase_order").sudo().read()[0]
        action["domain"] = [("id", "in", purchase_orders.ids)]
        if len(purchase_orders) == 1:
            action.update(
                {
                    "views": [(self.env.ref("purchase.purchase_order_form").id, "form")],
                    "res_id": purchase_orders.id,
                }
            )
        return action


class ScMaterialRfqLine(models.Model):
    _name = "sc.material.rfq.line"
    _description = "材料询比价明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "rfq_id, sequence, id"

    rfq_id = fields.Many2one("sc.material.rfq", string="询价单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="rfq_id.project_id", store=True, index=True)
    source_company_id = fields.Many2one("res.company", string="来源公司", related="rfq_id.company_id", readonly=True)
    source_material_plan_line_id = fields.Many2one("project.material.plan.line", string="来源计划明细", index=True)
    source_material_purchase_request_line_id = fields.Many2one(
        "sc.material.purchase.request.line",
        string="来源申请明细",
        index=True,
    )
    supplier_id = fields.Many2one("res.partner", string="供应商", required=True, index=True)
    supplier_contact_name = fields.Char(string="供应商联系人")
    supplier_contact_phone = fields.Char(string="供应商联系电话")
    quote_status = fields.Selection(
        [
            ("pending", "待报价"),
            ("quoted", "已报价"),
            ("abandoned", "放弃报价"),
        ],
        string="报价状态",
        default="pending",
        required=True,
        index=True,
    )
    demand_name = fields.Char(string="需求材料", related="source_material_plan_line_id.material_name")
    demand_date = fields.Date(string="需用日期", related="source_material_plan_line_id.plan_id.date_plan")
    product_id = fields.Many2one("product.product", string="采购品项", index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float(string="询价数量", required=True)
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    unit_price = fields.Monetary(string="报价单价", currency_field="currency_id", required=True)
    amount = fields.Monetary(string="报价金额", currency_field="currency_id", compute="_compute_amount", store=True)
    tax_rate = fields.Float(string="税率%")
    selected = fields.Boolean(string="选中")
    note = fields.Char(string="备注")

    def write(self, vals):
        self._sc_check_origin_write(vals, "source_material_plan_line_id", "rfq_id", "material_catalog_id")
        if "product_id" in vals:
            for line in self:
                if line.source_material_plan_line_id and line.product_id.id != vals["product_id"]:
                    document = line.rfq_id
                    document._sc_require_purchase_manager(_("确认采购品项"))
                    document._sc_require_state({"selected"}, _("确认采购品项"))
                    if line.product_id or not vals["product_id"]:
                        raise ValidationError(_("仅可为尚未确认的需求指定采购品项。"))
        result = super().write(vals)
        if "product_id" in vals:
            for line in self.filtered("source_material_plan_line_id"):
                line.rfq_id._sc_purchase_line_values(line)
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._sc_check_origin_create(vals, "source_material_plan_line_id")
            self._sc_apply_line_defaults(vals, require_supplier=True, require_unit_price=True)
            self._fill_supplier_contact_defaults(vals)
        return super().create(vals_list)

    @api.model
    def _fill_supplier_contact_defaults(self, vals):
        supplier_id = vals.get("supplier_id")
        if not supplier_id:
            return vals
        supplier = self.env["res.partner"].browse(supplier_id)
        if not vals.get("supplier_contact_name"):
            vals["supplier_contact_name"] = supplier.name
        if not vals.get("supplier_contact_phone"):
            vals["supplier_contact_phone"] = supplier.mobile or supplier.phone
        return vals

    @api.depends("qty", "unit_price")
    def _compute_amount(self):
        for record in self:
            record.amount = record.qty * record.unit_price

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id and not record.source_material_plan_line_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.onchange("supplier_id")
    def _onchange_supplier_id(self):
        for record in self:
            if record.supplier_id:
                if not record.supplier_contact_name:
                    record.supplier_contact_name = record.supplier_id.name
                if not record.supplier_contact_phone:
                    record.supplier_contact_phone = record.supplier_id.mobile or record.supplier_id.phone

    @api.constrains(
        "qty",
        "unit_price",
        "tax_rate",
        "material_catalog_id",
        "product_id",
        "product_uom_id",
    )
    def _check_values(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("询价数量必须大于0。"))
            if record.unit_price < 0:
                raise ValidationError(_("报价单价不能为负数。"))
            if record.tax_rate < 0:
                raise ValidationError(_("税率不能为负数。"))


class ScMaterialSettlement(models.Model):
    _name = "sc.material.settlement"
    _description = "材料结算"
    _inherit = ["mail.thread", "mail.activity.mixin", "tier.validation", "sc.material.system.default.mixin", "sc.approval.draft.form.mixin"]
    _state_from = ["draft", "submitted"]
    _state_to = ["approved"]
    company_id = fields.Many2one("res.company", related="project_id.company_id", store=True, readonly=True)
    reject_reason = fields.Text(string="审批驳回原因", readonly=True, copy=False)
    _order = "settlement_date desc, id desc"
    _FACT_IMMUTABLE_FIELDS = {
        "project_id", "supplier_id", "purchase_order_id", "purchase_scope_ids",
        "settlement_date", "currency_id", "line_ids",
    }

    name = fields.Char(string="结算单号", required=True, default="新建", tracking=True)
    project_id = fields.Many2one("project.project", string="项目", required=True, index=True, tracking=True)
    supplier_id = fields.Many2one("res.partner", string="供应商", required=True, index=True, tracking=True)
    purchase_order_id = fields.Many2one("purchase.order", string="采购订单", index=True)
    purchase_scope_ids = fields.One2many(
        "sc.material.settlement.purchase.scope",
        "settlement_id",
        string="采购范围",
        copy=False,
    )
    settlement_date = fields.Date(string="结算日期", default=fields.Date.context_today, index=True)
    owner_id = fields.Many2one("res.users", string="经办人", default=lambda self: self.env.user, index=True)
    currency_id = fields.Many2one("res.currency", string="币种", required=True, default=lambda self: self.env.company.currency_id.id)
    amount_untaxed = fields.Monetary(string="未税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    tax_amount = fields.Monetary(string="税额", currency_field="currency_id", compute="_compute_amounts", store=True)
    amount_total = fields.Monetary(string="结算金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    payment_request_id = fields.Many2one(
        "payment.request",
        string="付款申请",
        readonly=True,
        copy=False,
        index=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    payment_request_ids = fields.One2many(
        "payment.request",
        "material_settlement_id",
        string="关联付款申请",
        readonly=True,
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    payment_request_count = fields.Integer(
        string="付款申请数",
        compute="_compute_payment_summary",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    payment_requested_amount = fields.Monetary(
        string="已申请付款",
        currency_field="currency_id",
        compute="_compute_payment_summary",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_settlement_attachment_rel",
        "settlement_id",
        "attachment_id",
        string="结算附件",
    )
    payment_paid_amount = fields.Monetary(
        string="已付款",
        currency_field="currency_id",
        compute="_compute_payment_summary",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    payment_remaining_amount = fields.Monetary(
        string="未付款",
        currency_field="currency_id",
        compute="_compute_payment_summary",
        groups="smart_construction_core.group_sc_cap_project_funding_read",
    )
    state = fields.Selection(
        [("draft", "草稿"), ("submitted", "审批中"), ("approved", "已审批待确认"), ("confirmed", "已确认"), ("cancel", "已取消")],
        string="状态",
        default="draft",
        index=True,
        tracking=True,
    )
    line_ids = fields.One2many("sc.material.settlement.line", "settlement_id", string="结算明细")
    note = fields.Text(string="结算说明")
    legacy_fact_model = fields.Char(string="来源通用模型", index=True)
    legacy_fact_id = fields.Integer(string="来源通用记录ID", index=True)
    legacy_fact_type = fields.Char(string="来源业务类型", index=True)

    _sql_constraints = [
        ("legacy_material_settlement_unique", "unique(legacy_fact_model, legacy_fact_id)", "来源通用材料结算已迁移为专业结算。"),
    ]

    @api.depends("line_ids.amount_untaxed", "line_ids.tax_amount", "line_ids.amount_total")
    def _compute_amounts(self):
        for record in self:
            record.amount_untaxed = sum(record.line_ids.mapped("amount_untaxed"))
            record.tax_amount = sum(record.line_ids.mapped("tax_amount"))
            record.amount_total = sum(record.line_ids.mapped("amount_total"))

    @api.depends(
        "amount_total",
        "payment_request_ids.amount",
        "payment_request_ids.state",
        "payment_request_ids.ledger_line_ids.amount",
        "payment_request_ids.ledger_line_ids.normalization_state",
        "payment_request_ids.ledger_line_ids.state",
    )
    def _compute_payment_summary(self):
        secure_records = self.sudo()
        all_requests = secure_records.mapped("payment_request_ids").filtered(
            lambda request: request.state != "cancel"
        )
        paid_map = all_requests._canonical_payment_paid_amount_map()
        for record, secure_record in zip(self, secure_records):
            requests = secure_record.payment_request_ids.filtered(
                lambda request: request.state != "cancel"
            )
            requested_amount = sum(requests.mapped("amount"))
            paid_amount = sum(paid_map.get(request.id, 0.0) for request in requests)
            remaining = (record.amount_total or 0.0) - (paid_amount or 0.0)
            record.payment_request_count = len(requests)
            record.payment_requested_amount = requested_amount
            record.payment_paid_amount = paid_amount
            record.payment_remaining_amount = max(remaining, 0.0)

    @api.model_create_multi
    def create(self, vals_list):
        if (
            self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
            and any(vals.get("state", "draft") != "draft" for vals in vals_list)
        ):
            raise UserError(_("材料结算状态只能通过受控业务动作推进。"))
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            self._sc_apply_system_defaults(
                vals,
                {
                    "project_id": "_sc_default_project_id",
                    "supplier_id": "_sc_default_supplier_id",
                },
            )
            if vals.get("name", "新建") == "新建":
                vals["name"] = seq.next_by_code("sc.material.settlement") or _("材料结算")
        records = super().create(vals_list)
        for record, vals in zip(records, vals_list):
            record._sc_validate_purchase_authority(
                explicit_fields={
                    name
                    for name in ("project_id", "supplier_id", "purchase_order_id")
                    if name in vals
                }
            )
        return records

    def write(self, vals):
        if (
            "state" in vals
            and self.env.context.get(_COST_SOURCE_STATE_CONTEXT_KEY) is not _COST_SOURCE_STATE_TOKEN
        ):
            raise UserError(_("材料结算状态只能通过受控业务动作推进。"))
        if self._FACT_IMMUTABLE_FIELDS & set(vals):
            if self.filtered(lambda record: record.state in ("submitted", "approved", "confirmed")):
                raise UserError(_("已提交、已审批或已确认的材料结算事实不可修改；请通过受控状态流程处理。"))
        if self.env.context.get("sc_skip_material_purchase_authority"):
            return super().write(vals)
        explicit_fields = {
            name
            for name in ("project_id", "supplier_id", "purchase_order_id")
            if name in vals
        }
        batched = self.with_context(sc_material_purchase_authority_batch=True)
        result = super(ScMaterialSettlement, batched).write(vals)
        self._sc_validate_purchase_authority(explicit_fields=explicit_fields)
        return result

    def _write_cost_source_state(self, vals):
        return self.with_context(
            **{_COST_SOURCE_STATE_CONTEXT_KEY: _COST_SOURCE_STATE_TOKEN}
        ).write(vals)

    def unlink(self):
        if self.filtered(lambda record: record.state in ("submitted", "approved", "confirmed")):
            raise UserError(_("已提交、已审批或已确认的材料结算事实不可删除。"))
        if self.purchase_scope_ids:
            raise UserError(_("已有正式采购范围的材料结算不能删除，请先保留或解除审计关系。"))
        return super().unlink()

    def _sc_validate_purchase_authority(self, explicit_fields=None, *, write_as_caller=False):
        explicit_fields = set(explicit_fields or ())
        for settlement in self:
            # Purchase callers may inspect the complete set for validation only.
            writer = settlement.sudo(False) if write_as_caller else settlement
            scopes = settlement.purchase_scope_ids
            if not scopes:
                if (
                    "purchase_order_id" in explicit_fields
                    and settlement.purchase_order_id
                ):
                    raise ValidationError(
                        _("材料结算头部采购订单只能投影自正式采购范围。")
                    )
                if settlement.purchase_order_id and "purchase_order_id" not in explicit_fields:
                    writer.with_context(
                        sc_skip_material_purchase_authority=True
                    ).write({"purchase_order_id": False})
                continue
            scopes._sc_validate_relation_state()
            purchase_lines = scopes.mapped("purchase_order_line_id")
            purchase_orders = purchase_lines.mapped("order_id")
            projects = purchase_lines.mapped("project_id")
            projects |= purchase_lines.filtered(
                lambda line: not line.project_id
            ).mapped("order_id.project_id")
            suppliers = purchase_orders.mapped("partner_id")
            companies = purchase_orders.mapped("company_id")
            if len(projects) != 1:
                raise ValidationError(_("材料结算的完整采购范围必须属于唯一项目。"))
            if len(suppliers) != 1:
                raise ValidationError(_("材料结算的完整采购范围必须属于唯一供应商。"))
            if len(companies) != 1:
                raise ValidationError(_("材料结算的完整采购范围必须属于唯一公司。"))
            project = projects[0]
            supplier = suppliers[0]
            company = companies[0]
            if project.company_id != company:
                raise ValidationError(_("采购范围的项目与采购订单必须属于同一公司。"))
            target_purchase_order = purchase_orders if len(purchase_orders) == 1 else purchase_orders.browse()
            if "project_id" in explicit_fields and settlement.project_id != project:
                raise ValidationError(_("材料结算显式项目与完整采购范围冲突。"))
            if "supplier_id" in explicit_fields and settlement.supplier_id != supplier:
                raise ValidationError(_("材料结算显式供应商与完整采购范围冲突。"))
            if (
                "purchase_order_id" in explicit_fields
                and settlement.purchase_order_id != target_purchase_order
            ):
                raise ValidationError(_("材料结算显式采购订单与完整采购范围冲突。"))
            updates = {}
            if settlement.project_id != project:
                updates["project_id"] = project.id
            if settlement.supplier_id != supplier:
                updates["supplier_id"] = supplier.id
            if settlement.purchase_order_id != target_purchase_order:
                updates["purchase_order_id"] = (
                    target_purchase_order.id if target_purchase_order else False
                )
            if updates:
                writer.with_context(sc_skip_material_purchase_authority=True).write(updates)

    def _get_tier_reject_reason(self):
        self.ensure_one()
        reviews = self.review_ids.filtered(lambda review: review.status == "rejected" and review.comment)
        if reviews:
            return reviews.sorted(lambda review: review.write_date or review.create_date, reverse=True)[0].comment
        return _("统一审批驳回（未填写原因）")

    def action_on_tier_approved(self):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "validated":
                continue
            before = record._sc_material_audit_payload()
            record._write_cost_source_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition("material_settlement_approved", before, record._sc_material_audit_payload(), action_name="action_on_tier_approved")

    def action_on_tier_rejected(self, reason=None):
        for record in self:
            if record.state != "submitted" or not record.review_ids or record.validation_status != "rejected":
                continue
            before = record._sc_material_audit_payload()
            record.with_context(skip_validation_check=True)._write_cost_source_state({"state": "draft", "reject_reason": reason or record._get_tier_reject_reason()})
            record._sc_audit_material_transition("material_settlement_rejected", before, record._sc_material_audit_payload(), action_name="action_on_tier_rejected")


    def action_submit(self):
        self._sc_require_material_user(_("提交材料结算"))
        for record in self:
            record._sc_require_state({"draft", "submitted"}, _("提交材料结算"))
            if not record.line_ids:
                raise ValidationError(_("提交结算前必须维护结算明细。"))
            record.line_ids._check_values()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料结算"))
        self.with_context(skip_validation_check=True)._write_cost_source_state({"state": "submitted"})
        for record in self:
            required = self.env["sc.approval.policy"]._start_submission_review(record)
            if not required:
                record._write_cost_source_state({"state": "approved", "reject_reason": False})
            record._sc_audit_material_transition(
                "material_settlement_submitted" if required else "material_settlement_approved",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_confirm(self):
        self._sc_require_material_manager(_("确认材料结算"))
        for record in self:
            self.env["sc.approval.policy"].ensure_handling_ready(record, ("approved",))
            record._sc_require_state({"draft", "approved"}, _("确认材料结算"))
            record.line_ids._check_values()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("确认材料结算"))
        self._write_cost_source_state({"state": "confirmed"})
        for record in self:
            record._sync_downstream_after_confirm()
            record._sc_audit_material_transition(
                "material_settlement_confirmed",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_confirm",
            )
        return True

    def _get_or_create_material_cost_code(self):
        return self._sc_get_or_create_material_cost_code()

    def _prepare_cost_ledger_vals(self, line, cost_code):
        material_name = line.material_catalog_id.display_name or line.product_id.display_name or self.name
        return {
            "project_id": self.project_id.id,
            "cost_code_id": cost_code.id,
            "date": self.settlement_date or fields.Date.context_today(self),
            "qty": line.qty,
            "uom_id": line.product_uom_id.id or line.product_id.uom_id.id,
            "source_amount": line.amount_untaxed,
            "source_currency_id": self.currency_id.id,
            "partner_id": self.supplier_id.id,
            "source_model": self._name,
            "source_id": self.id,
            "source_line_id": line.id,
            "note": "%s - %s" % (self.name, material_name),
        }

    def _sync_cost_ledger_after_confirm(self):
        self.ensure_one()
        cost_code = self._get_or_create_material_cost_code()
        Ledger = self.env["project.cost.ledger"].sudo()
        return Ledger._upsert_generated_cost_rows(
            [self._prepare_cost_ledger_vals(line, cost_code) for line in self.line_ids]
        )

    def _sync_payment_request_after_confirm(self):
        self.ensure_one()
        secure_record = self.sudo()
        PaymentRequest = self.env["payment.request"].sudo()
        vals = {
            "type": "pay",
            "project_id": self.project_id.id,
            "partner_id": self.supplier_id.id,
            "amount": self.amount_total,
            "currency_id": self.currency_id.id,
            "date_request": self.settlement_date or fields.Date.context_today(self),
            "material_settlement_id": self.id,
            "note": _("由材料结算 %(name)s 确认后自动生成。") % {"name": self.name},
        }
        request = secure_record.payment_request_id if secure_record.payment_request_id else PaymentRequest.search(
            [("material_settlement_id", "=", self.id)],
            limit=1,
        )
        if request:
            if request.state in ("draft", "cancel"):
                request.write(vals)
        else:
            request = PaymentRequest.create(vals)
        if request and secure_record.payment_request_id != request:
            secure_record.write({"payment_request_id": request.id})
        return request

    def _material_payment_requested_amount(self, exclude_request=False):
        self.ensure_one()
        domain = [
            ("material_settlement_id", "=", self.id),
            ("type", "=", "pay"),
            ("state", "!=", "cancel"),
        ]
        if exclude_request:
            domain.append(("id", "!=", exclude_request.id))
        data = self.env["payment.request"].sudo().read_group(domain, ["amount:sum"], [])
        return data[0].get("amount_sum", data[0].get("amount", 0.0)) if data else 0.0

    def _material_payment_remaining_amount(self, exclude_request=False):
        self.ensure_one()
        return (self.amount_total or 0.0) - self._material_payment_requested_amount(exclude_request=exclude_request)

    def _prepare_material_payment_request_vals(self, amount):
        self.ensure_one()
        return {
            "type": "pay",
            "project_id": self.project_id.id,
            "partner_id": self.supplier_id.id,
            "amount": amount,
            "currency_id": self.currency_id.id,
            "date_request": fields.Date.context_today(self),
            "material_settlement_id": self.id,
            "note": _("由材料结算 %(name)s 生成剩余付款申请。") % {"name": self.name},
        }

    def action_create_remaining_payment_request(self):
        self.ensure_one()
        self._sc_require_material_manager(_("生成剩余付款申请"))
        self._sc_require_state({"confirmed"}, _("生成剩余付款申请"))
        self.env["sc.approval.policy"]._assert_submission_approved(self, ("confirmed",))
        secure_record = self.sudo()
        draft_request = secure_record.payment_request_ids.filtered(
            lambda request: request.state == "draft"
        )[:1]
        if draft_request:
            secure_record.payment_request_id = draft_request.id
            return self._action_open_payment_request(draft_request)
        remaining = self._material_payment_remaining_amount()
        rounding = self.currency_id.rounding if self.currency_id else 0.01
        if float_compare(remaining, 0.0, precision_rounding=rounding) <= 0:
            raise ValidationError(_("材料结算已无剩余可申请付款金额。"))
        request = self.env["payment.request"].sudo().create(
            self._prepare_material_payment_request_vals(remaining)
        )
        secure_record.payment_request_id = request.id
        return self._action_open_payment_request(request)

    def _sync_downstream_after_confirm(self):
        for record in self:
            record._sync_cost_ledger_after_confirm()
            record._sync_payment_request_after_confirm()

    def _sc_user_readable_payment_requests(self, requests):
        """Return related payment requests readable by the current user."""
        self.ensure_one()
        PaymentRequest = self.env["payment.request"].with_user(self.env.user)
        if not PaymentRequest.check_access_rights("read", raise_exception=False):
            return PaymentRequest.browse()
        candidate_ids = sorted(set(requests.ids))
        if not candidate_ids:
            return PaymentRequest.browse()
        return PaymentRequest.search([
            ("id", "in", candidate_ids),
            ("state", "!=", "cancel"),
        ], order="id")

    def _sc_payment_request_unavailable_action(self):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("付款申请"),
                "message": _("付款申请已生成，由财务人员继续办理。"),
                "type": "info",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }

    def action_open_payment_request(self):
        self.ensure_one()
        secure_requests = self.sudo().payment_request_ids.filtered(
            lambda request: request.state != "cancel"
        )
        if not secure_requests:
            raise ValidationError(_("当前材料结算尚未生成付款申请。"))
        requests = self._sc_user_readable_payment_requests(secure_requests)
        if not requests:
            return self._sc_payment_request_unavailable_action()
        if len(requests) == 1:
            return self._action_open_payment_request(requests[0])
        action = self.env.ref("smart_construction_core.action_payment_request").sudo().read()[0]
        action.update(
            {
                "domain": [("id", "in", requests.ids)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_partner_id": self.supplier_id.id,
                    "default_material_settlement_id": self.id,
                    "default_type": "pay",
                },
            }
        )
        return action

    def _action_open_payment_request(self, request):
        self.ensure_one()
        request = self._sc_user_readable_payment_requests(request)[:1]
        if not request:
            return self._sc_payment_request_unavailable_action()
        action = self.env.ref("smart_construction_core.action_payment_request").sudo().read()[0]
        action.update(
            {
                "views": [(self.env.ref("smart_construction_core.view_payment_request_form").id, "form")],
                "res_id": request.id,
                "domain": [("id", "=", request.id)],
                "context": {
                    "default_project_id": self.project_id.id,
                    "default_partner_id": self.supplier_id.id,
                    "default_material_settlement_id": self.id,
                    "default_type": "pay",
                },
            }
        )
        return action

    def action_cancel(self):
        self._sc_require_material_manager(_("取消材料结算"))
        self._sc_require_state({"draft", "submitted", "approved"}, _("取消材料结算"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_cost_source_state({"state": "cancel"})
        for record in self:
            record._sc_audit_material_transition(
                "material_settlement_cancelled",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_cancel",
            )
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("重置材料结算为草稿"))
        self._sc_require_state({"cancel"}, _("重置材料结算为草稿"))
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._write_cost_source_state({"state": "draft"})
        for record in self:
            record._sc_audit_material_transition(
                "material_settlement_reset",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_reset_draft",
            )
        return True


class ScMaterialSettlementLine(models.Model):
    _name = "sc.material.settlement.line"
    _description = "材料结算明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "settlement_id, sequence, id"
    _FACT_IMMUTABLE_FIELDS = {
        "settlement_id", "product_id", "material_catalog_id", "material_spec",
        "product_uom_id", "qty", "unit_price", "tax_rate",
    }

    settlement_id = fields.Many2one("sc.material.settlement", string="结算单", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("project.project", string="项目", related="settlement_id.project_id", store=True, index=True)
    product_id = fields.Many2one("product.product", string="材料", required=True, index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char(string="规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float(string="结算数量", required=True)
    currency_id = fields.Many2one("res.currency", string="币种", related="settlement_id.currency_id", store=True)
    unit_price = fields.Monetary(string="结算单价", currency_field="currency_id", required=True)
    tax_rate = fields.Float(string="税率%")
    amount_untaxed = fields.Monetary(string="未税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    tax_amount = fields.Monetary(string="税额", currency_field="currency_id", compute="_compute_amounts", store=True)
    amount_total = fields.Monetary(string="含税金额", currency_field="currency_id", compute="_compute_amounts", store=True)
    note = fields.Char(string="备注")
    purchase_scope_ids = fields.One2many(
        "sc.material.settlement.purchase.scope",
        "settlement_line_id",
        string="采购明细范围",
        copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        settlement_ids = {
            int(vals["settlement_id"])
            for vals in vals_list
            if vals.get("settlement_id")
        }
        if self.env["sc.material.settlement"].browse(settlement_ids).filtered(
            lambda settlement: settlement.state in ("submitted", "approved", "confirmed")
        ):
            raise UserError(_("已提交、已审批或已确认的材料结算不能新增明细。"))
        for vals in vals_list:
            self._sc_apply_line_defaults(vals, require_unit_price=True)
        return super().create(vals_list)

    def write(self, vals):
        if self._FACT_IMMUTABLE_FIELDS & set(vals):
            if self.filtered(
                lambda line: line.settlement_id.state in ("submitted", "approved", "confirmed")
            ):
                raise UserError(_("已提交、已审批或已确认的材料结算明细不可修改。"))
        return super().write(vals)

    def unlink(self):
        if self.filtered(lambda line: line.settlement_id.state in ("submitted", "approved", "confirmed")):
            raise UserError(_("已提交、已审批或已确认的材料结算明细不可删除。"))
        if self.purchase_scope_ids:
            raise UserError(_("已有正式采购范围的材料结算明细不能删除，请保留审计关系。"))
        return super().unlink()

    @api.depends("qty", "unit_price", "tax_rate")
    def _compute_amounts(self):
        for record in self:
            amount_untaxed = record.qty * record.unit_price
            tax_amount = amount_untaxed * record.tax_rate / 100
            record.amount_untaxed = amount_untaxed
            record.tax_amount = tax_amount
            record.amount_total = amount_untaxed + tax_amount

    @api.onchange("product_id")
    def _onchange_product_id(self):
        for record in self:
            if record.product_id and not record.material_catalog_id:
                record.product_uom_id = record.product_id.uom_id
                if not record.material_spec:
                    record.material_spec = record.product_id.default_code or ""

    @api.onchange("material_catalog_id")
    def _onchange_material_catalog_id(self):
        for record in self:
            catalog = record.material_catalog_id
            if not catalog:
                continue
            record._sc_apply_catalog_to_record(record, catalog)

    @api.constrains(
        "qty",
        "unit_price",
        "tax_rate",
        "material_catalog_id",
        "product_id",
        "product_uom_id",
    )
    def _check_values(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("结算数量必须大于0。"))
            if record.unit_price < 0:
                raise ValidationError(_("结算单价不能为负数。"))
            if record.tax_rate < 0:
                raise ValidationError(_("税率不能为负数。"))


class ScMaterialSettlementPurchaseScope(models.Model):
    _name = "sc.material.settlement.purchase.scope"
    _description = "Material Settlement Purchase Scope"
    _order = "settlement_id, settlement_line_id, id"

    settlement_id = fields.Many2one(
        "sc.material.settlement",
        string="材料结算",
        required=True,
        index=True,
        ondelete="restrict",
    )
    settlement_line_id = fields.Many2one(
        "sc.material.settlement.line",
        string="材料结算明细",
        required=True,
        index=True,
        ondelete="restrict",
    )
    purchase_order_line_id = fields.Many2one(
        "purchase.order.line",
        string="采购订单明细",
        required=True,
        index=True,
        ondelete="restrict",
    )
    purchase_order_id = fields.Many2one(
        "purchase.order",
        string="采购订单",
        related="purchase_order_line_id.order_id",
        store=True,
        readonly=True,
        index=True,
    )
    project_id = fields.Many2one(
        "project.project",
        string="项目",
        related="settlement_id.project_id",
        store=True,
        readonly=True,
        index=True,
    )
    supplier_id = fields.Many2one(
        "res.partner",
        string="供应商",
        related="purchase_order_line_id.order_id.partner_id",
        store=True,
        readonly=True,
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="公司",
        related="settlement_id.project_id.company_id",
        store=True,
        readonly=True,
        index=True,
    )

    _sql_constraints = [
        (
            "settlement_purchase_line_unique",
            "unique(settlement_id, settlement_line_id, purchase_order_line_id)",
            "同一材料结算明细不能重复关联同一采购明细。",
        ),
    ]

    @api.model
    def _sc_caller_visible_relation(self, model_name, record_id):
        try:
            relation_id = int(record_id)
        except (TypeError, ValueError):
            relation_id = 0
        record = self.env[model_name].search([("id", "=", relation_id)], limit=1)
        if not record:
            raise AccessError(_("采购范围记录不存在或当前用户无权访问。"))
        return record

    @api.model
    def _sc_resolve_relations(self, vals, current=None):
        settlement = self._sc_caller_visible_relation(
            "sc.material.settlement",
            vals.get(
                "settlement_id",
                current.settlement_id.id if current else False,
            ),
        )
        settlement_line = self._sc_caller_visible_relation(
            "sc.material.settlement.line",
            vals.get(
                "settlement_line_id",
                current.settlement_line_id.id if current else False,
            ),
        )
        purchase_line = self._sc_caller_visible_relation(
            "purchase.order.line",
            vals.get(
                "purchase_order_line_id",
                current.purchase_order_line_id.id if current else False,
            ),
        )
        return settlement, settlement_line, purchase_line

    @api.model
    def _sc_validate_pair(self, settlement, settlement_line, purchase_line):
        if settlement_line.settlement_id != settlement:
            raise ValidationError(_("采购范围的结算明细必须属于同一材料结算。"))
        purchase_project = purchase_line.project_id or purchase_line.order_id.project_id
        if not purchase_project:
            raise ValidationError(_("采购明细必须具有正式项目后才能关联材料结算。"))
        if purchase_project.company_id != purchase_line.order_id.company_id:
            raise ValidationError(_("采购明细项目与采购订单必须属于同一公司。"))

    def _sc_validate_relation_state(self):
        for scope in self:
            self._sc_validate_pair(
                scope.settlement_id,
                scope.settlement_line_id,
                scope.purchase_order_line_id,
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            relations = self._sc_resolve_relations(vals)
            self._sc_validate_pair(*relations)
        records = super().create(vals_list)
        records._sc_validate_relation_state()
        if not self.env.context.get("sc_material_purchase_authority_batch"):
            records.mapped("settlement_id")._sc_validate_purchase_authority()
        return records

    def write(self, vals):
        settlements = self.mapped("settlement_id")
        for scope in self:
            relations = self._sc_resolve_relations(vals, current=scope)
            self._sc_validate_pair(*relations)
        result = super().write(vals)
        self._sc_validate_relation_state()
        settlements |= self.mapped("settlement_id")
        if not self.env.context.get("sc_material_purchase_authority_batch"):
            settlements._sc_validate_purchase_authority()
        return result

    def unlink(self):
        settlements = self.mapped("settlement_id")
        result = super().unlink()
        if not self.env.context.get("sc_material_purchase_authority_batch"):
            settlements._sc_validate_purchase_authority()
        return result
