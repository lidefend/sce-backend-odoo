# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


class ScMaterialSupplierReturn(models.Model):
    _name = "sc.material.supplier.return"
    _description = "材料退货单"
    _inherit = ["mail.thread", "mail.activity.mixin", "sc.material.system.default.mixin"]
    _order = "return_date desc, id desc"

    name = fields.Char("退货单号", required=True, default="新建", copy=False, tracking=True)
    project_id = fields.Many2one(
        "project.project", string="项目", required=True, index=True, tracking=True
    )
    company_id = fields.Many2one(
        related="project_id.company_id", store=True, readonly=True, string="所属公司"
    )
    source_inbound_id = fields.Many2one(
        "sc.material.inbound",
        string="来源入库单",
        index=True,
        domain="[('project_id', '=', project_id), ('state', '=', 'received')]",
        tracking=True,
        help='建议关联来源入库单，便于核对可退数量',
    )
    supplier_id = fields.Many2one(
        "res.partner", string="退货供应商", domain=[("supplier_rank", ">", 0)], index=True
,
        help='建议补充退货供应商',
    )
    warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="退货仓库",
        required=True,
        index=True,
        default=lambda self: self._sc_default_warehouse_id(),
    )
    source_location_id = fields.Many2one(
        "stock.location",
        string="退货库位",
        required=True,
        index=True,
        default=lambda self: self._sc_default_location_id(),
    )
    return_date = fields.Date("退货日期", default=fields.Date.context_today, index=True, help='建议补充退货日期')
    reason = fields.Text("退货原因", help='建议补充退货原因')
    responsible_id = fields.Many2one(
        "res.users", string="经办人", default=lambda self: self.env.user, index=True
    )
    currency_id = fields.Many2one(
        related="project_id.company_id.currency_id", store=True, readonly=True
    )
    amount_total = fields.Monetary(
        "退货金额", currency_field="currency_id", compute="_compute_amount_total", store=True
    )
    line_ids = fields.One2many(
        "sc.material.supplier.return.line", "return_id", string="退货明细"
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        "sc_material_supplier_return_attachment_rel",
        "return_id",
        "attachment_id",
        string="退货依据",
        help='建议上传退货依据',
    )
    stock_picking_id = fields.Many2one(
        "stock.picking", string="库存退货单", readonly=True, copy=False, index=True
    )
    state = fields.Selection(
        [
            ("draft", "草稿"),
            ("submitted", "待确认"),
            ("returned", "已退货"),
            ("cancel", "已取消"),
        ],
        string="状态",
        default="draft",
        required=True,
        tracking=True,
        index=True,
    )
    processing_advisory = fields.Char("办理建议", compute="_compute_processing_advisory", sc_ui_usage="interaction")

    @api.model_create_multi
    def create(self, vals_list):
        sequence = self.env["ir.sequence"]
        for values in vals_list:
            self._sc_apply_system_defaults(
                values,
                {
                    "project_id": "_sc_default_project_id",
                    "warehouse_id": "_sc_default_warehouse_id",
                },
            )
            if not values.get("source_location_id"):
                values["source_location_id"] = self._sc_default_location_id(
                    values.get("warehouse_id")
                )
                self._sc_mark_system_defaults(values, ["source_location_id"])
            if values.get("name", "新建") == "新建":
                values["name"] = sequence.next_by_code("sc.material.supplier.return") or _(
                    "材料退货单"
                )
        return super().create(vals_list)

    @api.depends("line_ids.amount")
    def _compute_amount_total(self):
        for record in self:
            record.amount_total = sum(record.line_ids.mapped("amount"))

    @api.depends(
        "source_inbound_id",
        "supplier_id",
        "return_date",
        "reason",
        "attachment_ids",
    )
    def _compute_processing_advisory(self):
        for record in self:
            suggestions = []
            if not record.source_inbound_id:
                suggestions.append("建议关联来源入库单，便于核对可退数量")
            if not record.supplier_id:
                suggestions.append("建议补充退货供应商")
            if not record.return_date:
                suggestions.append("建议补充退货日期")
            if not record.reason:
                suggestions.append("建议补充退货原因")
            if not record.attachment_ids:
                suggestions.append("建议上传退货依据")
            record.processing_advisory = (
                "；".join(suggestions) if suggestions else ""
            )

    @api.onchange("source_inbound_id")
    def _onchange_source_inbound_id(self):
        for record in self:
            inbound = record.source_inbound_id
            if not inbound:
                continue
            record.project_id = inbound.project_id
            record.supplier_id = inbound.supplier_id
            record.warehouse_id = inbound.warehouse_id
            record.source_location_id = inbound.dest_location_id

    def action_load_inbound_lines(self):
        for record in self:
            inbound = record.source_inbound_id
            if not inbound:
                raise ValidationError(_("请先选择来源入库单。"))
            record.line_ids = [(5, 0, 0)] + [
                (
                    0,
                    0,
                    {
                        "source_inbound_line_id": line.id,
                        "product_id": line.product_id.id,
                        "material_catalog_id": line.material_catalog_id.id,
                        "material_spec": line.material_spec,
                        "product_uom_id": line.product_uom_id.id,
                        "qty": line.qty,
                        "note": line.note,
                    },
                )
                for line in inbound.line_ids
            ]
        return True

    def _check_returnable_quantities(self):
        ReturnLine = self.env["sc.material.supplier.return.line"]
        current_by_source = {}
        for record in self:
            for line in record.line_ids:
                if line.qty <= 0:
                    raise ValidationError(_("退货数量必须大于 0。"))
                line._sc_validate_material_uom()
                source = line.source_inbound_line_id
                if not source:
                    continue
                if record.source_inbound_id and source.inbound_id != record.source_inbound_id:
                    raise ValidationError(_("退货明细与来源入库单不一致。"))
                if line.product_id != source.product_id:
                    raise ValidationError(_("退货材料必须与来源入库产品一致。"))
                if (
                    source.material_catalog_id
                    and line.material_catalog_id != source.material_catalog_id
                ):
                    raise ValidationError(_("退货材料档案必须与来源入库材料档案一致。"))
                source_uom = source.product_uom_id or source.product_id.uom_id
                return_uom = line.product_uom_id or source_uom
                if source_uom.category_id != return_uom.category_id:
                    raise ValidationError(_("退货单位必须与来源入库单位同类别。"))
                current_by_source[source] = current_by_source.get(source, 0.0) + return_uom._compute_quantity(
                    line.qty,
                    source_uom,
                    round=False,
                )
        for source, current_qty in current_by_source.items():
            source_uom = source.product_uom_id or source.product_id.uom_id
            previous_lines = ReturnLine.search(
                [
                    ("source_inbound_line_id", "=", source.id),
                    ("return_id.state", "=", "returned"),
                    ("return_id", "not in", self.ids),
                ]
            )
            already_returned = sum(
                (line.product_uom_id or source_uom)._compute_quantity(
                    line.qty,
                    source_uom,
                    round=False,
                )
                for line in previous_lines
            )
            if float_compare(
                already_returned + current_qty,
                source.qty,
                precision_rounding=source_uom.rounding,
            ) > 0:
                raise ValidationError(
                    _(
                        "材料 %(material)s 的累计退货数量不能超过来源入库数量 %(qty)s。"
                    )
                    % {
                        "material": source.material_catalog_id.display_name
                        or source.product_id.display_name,
                        "qty": source.qty,
                    }
                )

    def action_submit(self):
        self._sc_require_material_user(_("提交材料退货"))
        self._sc_require_state({"draft"}, _("提交材料退货"))
        for record in self:
            if not record.line_ids:
                raise ValidationError(_("提交退货前必须维护退货明细。"))
        self._check_returnable_quantities()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("提交材料退货"))
        self.write({"state": "submitted"})
        for record in self:
            record._sc_audit_material_transition(
                "material_supplier_return_submitted",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_submit",
            )
        return True

    def action_confirm_return(self):
        self._sc_require_material_manager(_("确认材料退货"))
        self._sc_require_state({"submitted"}, _("确认材料退货"))
        self._check_returnable_quantities()
        snapshots = {record.id: record._sc_material_audit_payload() for record in self}
        self._sc_warn_system_defaults_on_action(_("确认材料退货"))
        self.write({"state": "returned"})
        for record in self:
            record._sc_audit_material_transition(
                "material_supplier_return_confirmed",
                snapshots[record.id],
                record._sc_material_audit_payload(),
                action_name="action_confirm_return",
            )
        return True

    def action_cancel(self):
        self._sc_require_material_manager(_("取消材料退货"))
        self._sc_require_state({"draft", "submitted"}, _("取消材料退货"))
        self.write({"state": "cancel"})
        return True

    def action_reset_draft(self):
        self._sc_require_material_manager(_("退回材料退货草稿"))
        self._sc_require_state({"submitted", "cancel"}, _("退回材料退货草稿"))
        self.write({"state": "draft"})
        return True


class ScMaterialSupplierReturnLine(models.Model):
    _name = "sc.material.supplier.return.line"
    _description = "材料退货明细"
    _inherit = "sc.material.system.default.mixin"
    _order = "return_id, sequence, id"

    return_id = fields.Many2one(
        "sc.material.supplier.return",
        string="退货单",
        required=True,
        ondelete="cascade",
        index=True,
    )
    sequence = fields.Integer(default=10)
    project_id = fields.Many2one(
        related="return_id.project_id", store=True, readonly=True, string="项目"
    )
    source_inbound_line_id = fields.Many2one(
        "sc.material.inbound.line", string="来源入库明细", index=True
    )
    product_id = fields.Many2one("product.product", string="材料", required=True, index=True)
    material_catalog_id = fields.Many2one("sc.material.catalog", string="材料档案", index=True)
    material_spec = fields.Char("规格型号")
    product_uom_id = fields.Many2one("uom.uom", string="单位")
    qty = fields.Float("退货数量", required=True)
    currency_id = fields.Many2one(related="return_id.currency_id", store=True, readonly=True)
    unit_price = fields.Float(
        "退货单价",
        digits=(16, 8),
        help="按当前退货明细单位记录；金额在数量乘算后按币种精度入账。",
    )
    price_auto_generated = fields.Boolean(
        string="单价由来源自动生成",
        default=False,
        copy=False,
        readonly=True,
    )
    amount = fields.Monetary(
        "退货金额", currency_field="currency_id", compute="_compute_amount", store=True
    )
    note = fields.Char("备注")

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            explicit_price = "unit_price" in values
            self._sc_apply_line_defaults(values)
            source = self.env["sc.material.inbound.line"].browse(
                values.get("source_inbound_line_id")
            ) if values.get("source_inbound_line_id") else False
            if source:
                target_uom = self.env["uom.uom"].browse(
                    values.get("product_uom_id")
                ) if values.get("product_uom_id") else source.product_uom_id
                source_price = self._source_price_for_source_uom(
                    source,
                    target_uom,
                )
                if not explicit_price:
                    values["unit_price"] = source_price
                    values["price_auto_generated"] = True
                elif (
                    self._prices_equal(values.get("unit_price"), source_price)
                    or self._prices_equal(
                        values.get("unit_price"),
                        source.unit_price,
                    )
                ):
                    values["unit_price"] = source_price
                    values["price_auto_generated"] = True
                else:
                    values["price_auto_generated"] = False
        return super().create(vals_list)

    def write(self, vals):
        result = True
        for record in self:
            line_vals = dict(vals)
            source = self.env["sc.material.inbound.line"].browse(
                vals.get("source_inbound_line_id")
            ) if vals.get("source_inbound_line_id") else record.source_inbound_line_id
            target_uom = self.env["uom.uom"].browse(
                vals.get("product_uom_id")
            ) if vals.get("product_uom_id") else record.product_uom_id
            source_changed = "source_inbound_line_id" in vals
            uom_changed = "product_uom_id" in vals
            price_supplied = "unit_price" in vals
            incoming_price = vals.get("unit_price")
            auto_source_price = (
                self._source_price_for_source_uom(
                    source,
                    target_uom or source.product_uom_id,
                )
                if source
                else 0.0
            )
            unchanged_auto_price = bool(
                record.price_auto_generated
                and source
                and (
                    not price_supplied
                    or self._prices_equal(incoming_price, record.unit_price)
                    or self._prices_equal(incoming_price, source.unit_price)
                    or self._prices_equal(incoming_price, auto_source_price)
                )
            )
            if unchanged_auto_price:
                line_vals["unit_price"] = auto_source_price
                line_vals["price_auto_generated"] = True
            elif (
                not record.price_auto_generated
                and uom_changed
                and record.product_uom_id
                and target_uom
                and (
                    not price_supplied
                    or self._prices_equal(incoming_price, record.unit_price)
                )
            ):
                line_vals["unit_price"] = record.product_uom_id._compute_price(
                    record.unit_price,
                    target_uom,
                )
                line_vals["price_auto_generated"] = False
            elif price_supplied:
                line_vals["price_auto_generated"] = False
            result = (
                super(ScMaterialSupplierReturnLine, record).write(line_vals)
                and result
            )
        return result

    @api.depends("qty", "unit_price")
    def _compute_amount(self):
        for record in self:
            currency = (
                record.currency_id
                or record.return_id.project_id.company_id.currency_id
                or record.env.company.currency_id
            )
            record.amount = currency.round(record.qty * record.unit_price)

    @api.model
    def _source_price_for_source_uom(self, source, target_uom):
        if not source or not target_uom:
            return 0.0
        source_uom = source.product_uom_id
        if not source_uom or source_uom.category_id != target_uom.category_id:
            raise ValidationError(_("退货单位必须与来源入库单位同类别。"))
        if source_uom == target_uom:
            return source.unit_price
        return source_uom._compute_price(source.unit_price, target_uom)

    @api.model
    def _prices_equal(self, first, second):
        return float_compare(
            first or 0.0,
            second or 0.0,
            precision_digits=8,
        ) == 0

    def _source_price_for_uom(self, target_uom):
        self.ensure_one()
        if not self.source_inbound_line_id or not target_uom:
            return self.unit_price
        return self._source_price_for_source_uom(
            self.source_inbound_line_id,
            target_uom,
        )

    @api.constrains("qty", "material_catalog_id", "product_id", "product_uom_id")
    def _check_qty(self):
        self._sc_validate_material_uom()
        for record in self:
            if record.qty <= 0:
                raise ValidationError(_("退货数量必须大于 0。"))

    @api.onchange("source_inbound_line_id")
    def _onchange_source_inbound_line_id(self):
        for record in self:
            line = record.source_inbound_line_id
            if not line:
                continue
            record.product_id = line.product_id
            record.material_catalog_id = line.material_catalog_id
            record.material_spec = line.material_spec
            record.product_uom_id = line.product_uom_id
            record.unit_price = record._source_price_for_source_uom(
                line,
                line.product_uom_id,
            )
            record.price_auto_generated = True

    @api.onchange("product_uom_id")
    def _onchange_product_uom_id(self):
        for record in self:
            source = record.source_inbound_line_id
            if (
                not source
                or not record.product_uom_id
                or not record.price_auto_generated
            ):
                continue
            record.unit_price = record._source_price_for_uom(
                record.product_uom_id
            )
