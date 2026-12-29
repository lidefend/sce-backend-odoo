# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


class StockMove(models.Model):
    """Extend stock moves with project/cost metadata for cost ledger writes."""

    _inherit = "stock.move"
    _check_company_auto = True

    project_id = fields.Many2one(
        "project.project",
        string="项目",
        check_company=True,
        compute="_compute_project_fields",
        store=True,
        recursive=True,
        readonly=False,
    )
    wbs_id = fields.Many2one(
        "construction.work.breakdown",
        string="工程结构",
        domain="[('project_id', '=', project_id)]",
        compute="_compute_project_fields",
        store=True,
        recursive=True,
        readonly=False,
    )
    cost_code_id = fields.Many2one(
        "project.cost.code",
        string="成本科目",
        compute="_compute_cost_code",
        store=True,
        recursive=True,
        readonly=False,
    )

    @api.depends(
        "picking_id",
        "picking_id.project_id",
        "product_id",
        "origin_returned_move_id",
        "origin_returned_move_id.project_id",
        "origin_returned_move_id.wbs_id",
    )
    def _compute_project_fields(self):
        """Propagate项目/WBS信息:优先取采购行，其次取入库单抬头。"""
        for move in self:
            project = False
            wbs = False
            purchase_line = getattr(move, "purchase_line_id", False)
            if purchase_line:
                project = purchase_line.project_id or purchase_line.order_id.project_id
                wbs = getattr(purchase_line, "wbs_id", False)
            elif move.origin_returned_move_id:
                project = move.origin_returned_move_id.project_id
                wbs = move.origin_returned_move_id.wbs_id
            elif move.picking_id and move.picking_id.project_id:
                project = move.picking_id.project_id
            move.project_id = project.id if project else False
            move.wbs_id = wbs.id if wbs else False

    @api.depends("product_id", "origin_returned_move_id", "origin_returned_move_id.cost_code_id")
    def _compute_cost_code(self):
        """Derive成本科目：采购行优先，其次读取产品默认值。"""
        for move in self:
            cost_code = False
            purchase_line = getattr(move, "purchase_line_id", False)
            if purchase_line and purchase_line.cost_code_id:
                cost_code = purchase_line.cost_code_id
            elif move.origin_returned_move_id:
                cost_code = move.origin_returned_move_id.cost_code_id
            elif move.product_id.default_cost_code_id:
                cost_code = move.product_id.default_cost_code_id
            move.cost_code_id = cost_code.id if cost_code else False


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    def _sc_lock_project_receipts(self):
        if self:
            self.env.cr.execute(
                "UPDATE purchase_order_line SET write_date = write_date "
                "WHERE id IN (SELECT id FROM purchase_order_line WHERE id = ANY(%s) ORDER BY id FOR UPDATE)",
                [self.ids],
            )

    def _sc_check_project_receipt_capacity(self, additional_qty=0):
        self.ensure_one()
        # The exact purchase line is fixed by the authorized receipt. Count
        # its direct receipts for integrity even if the operator cannot list them.
        direct_lines = self.env["sc.material.inbound.line"].sudo().search([
            ("acceptance_line_id.purchase_order_line_id", "=", self.id),
            ("inbound_id.receipt_route", "=", "project"),
            ("inbound_id.state", "=", "received"),
        ])
        if not direct_lines and not additional_qty:
            return
        direct_qty = sum(
            (line.product_uom_id or line.product_id.uom_id)._compute_quantity(
                line.qty, self.product_uom, round=False,
            )
            for line in direct_lines
        )
        if float_compare(
            self.qty_received + direct_qty + additional_qty,
            self.product_qty,
            precision_rounding=self.product_uom.rounding,
        ) > 0:
            raise ValidationError(_("仓库收货与项目直送的累计实收不能超过同一采购行数量。"))


class StockPicking(models.Model):
    """Hook incoming receipts to create project cost ledger entries."""

    _inherit = "stock.picking"
    _check_company_auto = True

    project_id = fields.Many2one(
        "project.project",
        string="项目",
        check_company=True,
        help="用于将入库成本写入项目台账。",
    )

    sc_material_inbound_ids = fields.One2many(
        "sc.material.inbound", "stock_picking_id", string="关联材料入库单", readonly=True,
    )

    def _sc_material_receipt_inbound(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        inbound = self.sc_material_inbound_ids.filtered(
            lambda item: item.receipt_route == "warehouse" and item.state in ("approved", "received")
        )
        if (
            len(inbound) != 1 or inbound.company_id != self.company_id
            or inbound.company_id != self.env.company
            or (self.project_id and self.project_id != inbound.project_id)
        ):
            raise ValidationError(_("仅可办理从材料入库单接续的本公司仓库收货。"))
        inbound.check_access_rights("read")
        inbound.check_access_rule("read")
        inbound._sc_require_material_manager(_("办理仓库收货"))
        return inbound

    def _sc_material_receipt_window_action(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id(
            "smart_construction_core.action_sc_material_warehouse_receipt"
        )
        return dict(action, res_id=self.id, entry_intent="handling")

    def action_sc_return_to_material_inbound(self):
        inbound = self._sc_material_receipt_inbound()
        action = self.env["ir.actions.actions"]._for_xml_id(
            "smart_construction_core.action_sc_material_inbound_handling"
        )
        view = self.env.ref("smart_construction_core.view_sc_material_inbound_form")
        return dict(action, view_id=view.id, views=[(view.id, "form")], res_id=inbound.id)

    def action_sc_validate_material_receipt(self):
        inbound = self._sc_material_receipt_inbound()
        if self.state == "done":
            return self.action_sc_return_to_material_inbound()
        if inbound.state != "approved" or self.state == "cancel":
            raise ValidationError(_("当前仓库收货单已不可办理。"))
        self.env["sc.approval.policy"].ensure_handling_ready(inbound, ("approved",))
        quantities = inbound._purchase_receipt_quantities(lock=True)
        if not quantities or not inbound._native_receipt_matches(self, quantities):
            raise ValidationError(_("仓库收货品项、数量及实际库位须与本批采购验收一致。"))

        result = self.with_context(
            skip_sanity_check=False, skip_backorder=False,
            button_validate_picking_ids=False, picking_ids_not_to_backorder=[],
        ).button_validate()
        if self.state == "done":
            return self.action_sc_return_to_material_inbound()
        if not isinstance(result, dict) or result.get("res_model") != "stock.backorder.confirmation":
            raise ValidationError(_("原生仓库收货未完成，也未返回部分收货确认。"))

        # The native wizard is created from trusted defaults so its next
        # request uses persisted picking links, not client context identifiers.
        confirmation = self.env["stock.backorder.confirmation"].with_context(result["context"]).create({})
        if confirmation.pick_ids != self:
            raise ValidationError(_("部分收货确认与当前收货单不一致。"))
        action = self.env["ir.actions.actions"]._for_xml_id(
            "smart_construction_core.action_sc_material_backorder"
        )
        return dict(action, res_id=confirmation.id, entry_intent="handling")

    def button_validate(self):
        """After standard validation, push成本信息至台账。"""
        for picking in self:
            if picking.project_id:
                picking.project_id._ensure_operation_allowed(
                    operation_label="确认出入库",
                    blocked_states=("paused", "closed"),
                )
        self.check_access_rights("write")
        self.check_access_rule("write")
        purchase_lines = self.filtered(
            lambda picking: picking.state != "done"
            and picking.picking_type_code == "incoming"
            and picking.location_id.usage == "supplier"
        ).move_ids.filtered(lambda move: move.project_id).purchase_line_id
        purchase_lines._sc_lock_project_receipts()
        res = super().button_validate()
        done = self.filtered(lambda picking: picking.state == "done")
        if done:
            purchase_lines.invalidate_recordset(["qty_received"])
            for line in purchase_lines:
                line._sc_check_project_receipt_capacity()
            linked = self.env["sc.material.inbound"].sudo().search([
                ("stock_picking_id", "in", done.ids),
            ])
            for inbound in linked.filtered(lambda receipt: receipt.state != "received"):
                if not inbound._native_receipt_matches(inbound.stock_picking_id, inbound._purchase_receipt_quantities()):
                    raise ValidationError(_("原生收货的材料、库位和数量必须与本批采购验收一致。"))
        for company in self.mapped("company_id"):
            company_pickings = self.filtered(lambda picking: picking.company_id == company)
            if company_pickings._is_cost_enabled(
                "smart_construction_core.sc_cost_from_stock", company=company
            ):
                company_pickings._create_cost_ledger_from_moves()
        return res

    def _is_cost_enabled(self, param_key, company=None):
        return self.env["project.cost.ledger"]._automatic_source_enabled(
            param_key, company=company
        )

    def _create_cost_ledger_from_moves(self):
        """Create ledger entries for each incoming move (材料成本自动落账)。"""
        ledger_obj = self.env["project.cost.ledger"]
        values = []
        moves = self.mapped("move_ids").filtered(
            lambda move: (
                move.project_id
                and move.cost_code_id
                and move.quantity > 0
                and (
                    move.location_id.usage == "supplier"
                    or (
                        move.origin_returned_move_id
                        and move.location_dest_id.usage == "supplier"
                    )
                )
            )
        )
        return_origin_ids = moves.mapped("origin_returned_move_id").ids
        ledger_obj._lock_generated_source_headers(
            [("stock.move", source_id) for source_id in return_origin_ids]
            + [("stock.move", move_id) for move_id in moves.ids]
        )
        scope_values = []
        for move in moves:
            ledger_date = (
                move.picking_id.date_done.date()
                if move.picking_id.date_done
                else fields.Date.context_today(self)
            )
            scope_values.append({
                "project_id": move.project_id.id,
                "period": ledger_obj._compute_period_value(ledger_date),
            })
        ledger_obj._resolve_periods(scope_values)
        scope_periods = self.env["project.cost.period"].browse(
            sorted({vals["period_id"] for vals in scope_values})
        )
        ledger_obj._lock_cost_periods(scope_periods)
        for period in scope_periods:
            ledger_obj._ensure_period_unlocked(period, "Write")
        ledger_obj._lock_existing_generated_source_rows(
            [("stock.move", source_id) for source_id in return_origin_ids]
        )
        ledger_obj.invalidate_model()
        origin_facts = ledger_obj.sudo().search([
            ("source_model", "=", "stock.move"),
            ("source_id", "in", return_origin_ids),
            ("recognition_state", "=", "active"),
        ]) if return_origin_ids else ledger_obj.browse()
        origin_fact_by_move = {fact.source_id: fact for fact in origin_facts}
        for picking in self:
            for move in picking.move_ids & moves:
                is_supplier_return = bool(
                    move.origin_returned_move_id and move.location_dest_id.usage == "supplier"
                )
                source_move = move.origin_returned_move_id if is_supplier_return else move
                purchase_line = getattr(source_move, "purchase_line_id", False)
                origin_fact = origin_fact_by_move.get(source_move.id)
                if is_supplier_return and (not origin_fact or not origin_fact.qty):
                    raise ValidationError(
                        _("供应商退货必须锚定有效的原收货成本事实，禁止按采购价或标准价猜测冲销。")
                    )
                if origin_fact and origin_fact.qty:
                    base_price = abs(origin_fact.source_amount / origin_fact.qty)
                    source_currency = origin_fact.source_currency_id
                else:
                    base_price = purchase_line.price_unit if purchase_line else move.product_id.standard_price
                    source_currency = (
                        purchase_line.order_id.currency_id
                        if purchase_line
                        else move.company_id.currency_id
                    )
                ledger_date = move.picking_id.date_done.date() if move.picking_id.date_done else fields.Date.context_today(self)
                signed_qty = -move.quantity if is_supplier_return else move.quantity
                amount = base_price * signed_qty
                vals = {
                    "project_id": move.project_id.id,
                    "wbs_id": move.wbs_id.id,
                    "cost_code_id": move.cost_code_id.id,
                    "date": ledger_date,
                    "qty": signed_qty,
                    "uom_id": move.product_uom.id,
                    "source_amount": amount,
                    "source_currency_id": source_currency.id,
                    "partner_id": picking.partner_id.id,
                    "source_model": "stock.move",
                    "source_id": move.id,
                    "source_line_id": move.id,
                    "note": (
                        f"{picking.name} - {move.product_id.display_name}"
                        + ("（供应商退货）" if is_supplier_return else "")
                    ),
                }
                values.append(vals)
        return ledger_obj._upsert_generated_cost_rows(values)


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    @api.onchange("move_id")
    def _onchange_sc_material_receipt_move(self):
        for line in self:
            move = line.move_id
            if move and move.picking_id == line.picking_id and line.picking_id.sc_material_inbound_ids:
                line.product_id = move.product_id



class StockBackorderConfirmation(models.TransientModel):
    _inherit = "stock.backorder.confirmation"

    def _sc_material_backorder_picking(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        picking = self.pick_ids
        if len(picking) != 1:
            raise ValidationError(_("部分收货确认必须对应同一张仓库收货单。"))
        picking._sc_material_receipt_inbound()
        return picking

    def _sc_finish_material_backorder(self, *, keep_backorder):
        picking = self._sc_material_backorder_picking()
        if picking.state == "done":
            return picking.action_sc_return_to_material_inbound()
        if picking.state == "cancel":
            raise ValidationError(_("该仓库收货单已取消。"))
        native = self.with_context(
            button_validate_picking_ids=picking.ids, picking_ids_not_to_backorder=[],
            skip_sanity_check=False,
        )
        if keep_backorder:
            lines = self.backorder_confirmation_line_ids
            if len(lines) != 1 or lines.picking_id != picking:
                raise ValidationError(_("部分收货确认与当前收货单不一致。"))
            lines.to_backorder = True
            native.process()
        else:
            native.process_cancel_backorder()
        if picking.state != "done":
            raise ValidationError(_("部分收货尚未完成。"))
        return picking.action_sc_return_to_material_inbound()

    def action_sc_finish_material_backorder(self):
        return self._sc_finish_material_backorder(keep_backorder=True)

    def action_sc_finish_material_without_backorder(self):
        return self._sc_finish_material_backorder(keep_backorder=False)

    def action_sc_return_to_material_warehouse_receipt(self):
        return self._sc_material_backorder_picking()._sc_material_receipt_window_action()
