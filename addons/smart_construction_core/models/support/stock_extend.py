# -*- coding: utf-8 -*-
from collections import defaultdict

from psycopg2.errors import InsufficientPrivilege

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.modules.registry import Registry
from odoo.tools.float_utils import float_compare


_MATERIAL_ISSUE_STOCK_TOKEN = object()
_MATERIAL_ISSUE_STOCK_CONTEXT = "_sc_material_issue_stock_token"
_MATERIAL_RESERVATION_BUCKETS = "_sc_material_reservation_buckets"
_MATERIAL_STORAGE_CONFIG = object()
_MATERIAL_STORAGE_CONFIG_CONTEXT = "_sc_material_storage_config"
_MATERIAL_STOCK_WRITE = object()
_MATERIAL_STOCK_WRITE_CONTEXT = "_sc_material_physical_write"
_MATERIAL_STOCK_LOCATIONS = "_sc_material_physical_locations"
_MATERIAL_INVENTORY = object()
_MATERIAL_INVENTORY_CONTEXT = "_sc_material_inventory"
_MATERIAL_COUNT_SCOPE_TOKEN = object()
_MATERIAL_COUNT_SCOPE_CONTEXT = "_sc_material_count_scope"


class StockLocation(models.Model):
    _inherit = "stock.location"

    sc_consumption_project_id = fields.Many2one(
        "project.project", string="项目材料消耗归属", readonly=True, copy=False,
        index=True, ondelete="restrict", check_company=True,
    )
    sc_material_storage_state = fields.Selection(
        [("ordinary", "普通储位"), ("pending", "核对存量"), ("protected", "项目材料保护")],
        string="储位用途", required=True, default="ordinary", readonly=True, copy=False,
    )
    _sql_constraints = [
        ("sc_consumption_project_unique", "unique(sc_consumption_project_id)",
         "每个项目只能有一个专用材料消耗库位。"),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        storage = "sc_material_storage_state"
        defaults = self.env.context.get("default_" + storage, "ordinary")
        protected = [vals for vals in vals_list if vals.get(storage, defaults) != "ordinary"]
        if protected:
            self._sc_require_stock_storage_manager()
            if any(
                vals.get(storage, defaults) != "protected" or vals.get("usage") != "internal"
                or vals.get("company_id") != self.env.company.id
                for vals in protected
            ):
                raise ValidationError(_("只能为本公司新建的空实际内部储位预设项目材料保护。"))
        if self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN and any(
            vals.get("sc_consumption_project_id", self.env.context.get("default_sc_consumption_project_id"))
            for vals in vals_list
        ):
            raise AccessError(_("项目专用消耗库位只能由材料领用办理创建。"))
        locations = super().create(vals_list)
        for location in locations.filtered(lambda item: item.sc_material_storage_state == "protected"):
            location._sc_check_actual_storage()
            if location.quant_ids.filtered("quantity"):
                raise ValidationError(_("有存量的储位须先准备保护并核对原生入库来源。"))
        return locations

    def write(self, vals):
        if self.env.context.get(_MATERIAL_STORAGE_CONFIG_CONTEXT) is not _MATERIAL_STORAGE_CONFIG and (
            "sc_material_storage_state" in vals
            or ({"usage", "company_id", "location_id", "active"}.intersection(vals)
                and self.filtered(lambda item: item.sc_material_storage_state != "ordinary"))
        ):
            raise AccessError(_("请从储位用途操作启用或解除保护；保护期间不能变更储位归属或类型。"))
        if "sc_consumption_project_id" in vals or (
            {"active", "company_id", "location_id", "usage"}.intersection(vals)
            and self.filtered("sc_consumption_project_id")
        ):
            raise AccessError(_("不能更改项目专用消耗库位的归属或用途。"))
        return super().write(vals)

    def _sc_require_stock_storage_manager(self):
        if not self.env.su and not self.env.user.has_group("stock.group_stock_manager"):
            raise AccessError(_("只有本公司的库存管理人员可配置储位用途。"))

    def _sc_check_actual_storage(self):
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")
        self._sc_require_stock_storage_manager()
        if not (
            self.active and self.usage == "internal" and self.company_id == self.env.company
            and self.warehouse_id.company_id == self.company_id and not self.sc_consumption_project_id
        ):
            raise ValidationError(_("只能配置当前公司仓库的实际内部储位。"))

    def action_sc_prepare_material_storage(self):
        self._sc_check_actual_storage()
        if self.sc_material_storage_state != "ordinary":
            raise ValidationError(_("当前储位已经在核对或已启用保护。"))
        self._sc_lock_physical_stock()
        return self.with_context(**{_MATERIAL_STORAGE_CONFIG_CONTEXT: _MATERIAL_STORAGE_CONFIG}).write({
            "sc_material_storage_state": "pending",
        })

    def action_sc_activate_material_storage(self):
        self._sc_check_actual_storage()
        if self.sc_material_storage_state != "pending":
            raise ValidationError(_("请先准备储位保护，再核对现有库存。"))
        # The pending flag prevents new physical writes. Drain snapshots that
        # could still have read the previous ordinary state before checking stock.
        self.env.cr.execute("SELECT xmin::text FROM stock_location WHERE id = %s", [self.id])
        pending_xid = self.env.cr.fetchone()[0]
        self._sc_lock_physical_stock()
        try:
            with Registry(self.env.cr.dbname).cursor() as reader:
                reader.execute("SET TRANSACTION READ ONLY")
                reader.execute(
                    """SELECT EXISTS (
                        SELECT 1 FROM pg_stat_activity
                        WHERE datid = (SELECT oid FROM pg_database WHERE datname = current_database())
                        AND pid <> ALL(%s)
                        AND (
                            state IS NULL OR state = 'disabled'
                            OR (backend_xmin IS NOT NULL AND age(backend_xmin) >= age(%s::xid))
                        )
                    ) OR EXISTS (
                        SELECT 1 FROM pg_prepared_xacts WHERE database = current_database()
                    )""",
                    [[self.env.cr.connection.get_backend_pid(), reader.connection.get_backend_pid()], pending_xid],
                )
                if reader.fetchone()[0]:
                    raise ValidationError(_(
                        "仍有较早、未可核对或预备中的数据库事务。储位保持核对状态，请在相关办理结束后重试。"
                    ))
                checked = api.Environment(reader, self.env.uid, self.env.context)["stock.location"].browse(self.id)
                if checked.sc_material_storage_state != "pending":
                    raise ValidationError(_("准备保护须先保存。请重新打开储位后核对存量。"))
                checked._sc_verify_material_storage_stock()
        except InsufficientPrivilege:
            raise ValidationError(_(
                "当前服务不能核对所有旧事务，储位保持核对状态。请在有权限的受管服务中重试。"
            )) from None
        return self.with_context(**{_MATERIAL_STORAGE_CONFIG_CONTEXT: _MATERIAL_STORAGE_CONFIG}).write({
            "sc_material_storage_state": "protected",
        })

    def _sc_verify_material_storage_stock(self):
        self.ensure_one()
        quants = self.env["stock.quant"].sudo().search([
            ("location_id", "=", self.id), "|", ("quantity", "!=", 0), ("reserved_quantity", "!=", 0),
        ])
        if quants.filtered("reserved_quantity"):
            raise ValidationError(_("储位还有原生预留，请先完成或解除在途办理再启用保护。"))
        stock = self.env["stock.quant"]
        to_prove = set()
        for quant in quants:
            bucket = quant._sc_material_bucket()
            if quant.quantity:
                to_prove.add(bucket)
        if not to_prove:
            return
        for project in stock._sc_storage_projects(self, quants.product_id.ids):
            admitted, _blocked = stock._sc_project_material_buckets(project, self, quants.product_id.ids)
            to_prove.difference_update(admitted)
        if to_prove:
            raise ValidationError(_("该储位有存量无法对账到合格项目采购、验收、入库或原生转入，请先理清来源或分隔实物。"))

    def action_sc_disable_material_storage(self):
        self._sc_check_actual_storage()
        if self.sc_material_storage_state == "ordinary":
            return True
        self._sc_lock_physical_stock()
        if self.sc_material_storage_state == "protected" and self.sudo().quant_ids.filtered(
            lambda quant: quant.quantity or quant.reserved_quantity
        ):
            raise ValidationError(_("仍有受保护库存或预留，请先按原单调拨、领用或退料再停用保护。"))
        return self.with_context(**{_MATERIAL_STORAGE_CONFIG_CONTEXT: _MATERIAL_STORAGE_CONFIG}).write({
            "sc_material_storage_state": "ordinary",
        })

    def action_sc_material_storage_inventory(self):
        self._sc_check_actual_storage()
        if self.sc_material_storage_state != "protected":
            raise ValidationError(_("只能从已启用项目材料保护的实际储位办理此盘点。"))
        action = self.env["ir.actions.actions"]._for_xml_id(
            "smart_construction_core.action_sc_material_storage_inventory",
        )
        return dict(
            action, entry_intent="handling",
            domain=[
                ("company_id", "=", self.company_id.id), ("location_id", "=", self.id),
                ("sc_material_storage_state", "=", "protected"),
            ],
            context={
                "inventory_mode": True, "no_at_date": True, "default_location_id": self.id,
                "search_default_location_id": self.id, "sc_material_storage_count": True,
            },
        )

    def _sc_material_consumption_location(self, project):
        project.check_access_rights("read")
        project.check_access_rule("read")
        if project.company_id != self.env.company:
            raise ValidationError(_("只能使用当前公司项目的材料消耗库位。"))
        self.env.cr.execute("SELECT id FROM project_project WHERE id = %s FOR UPDATE", [project.id])
        parent = self.env.ref("stock.stock_location_locations_virtual")
        location = self.with_context(active_test=False).search([
            ("sc_consumption_project_id", "=", project.id),
        ], limit=1)
        if location:
            if not location.active or location.company_id != project.company_id or location.usage != "production" or location.location_id != parent:
                raise ValidationError(_("项目专用材料消耗库位的归属或用途无效。"))
            return location
        return self.with_context(**{_MATERIAL_ISSUE_STOCK_CONTEXT: _MATERIAL_ISSUE_STOCK_TOKEN}).create({
            "name": _("项目材料消耗：%s") % project.display_name,
            "company_id": project.company_id.id,
            "location_id": parent.id,
            "usage": "production",
            "sc_consumption_project_id": project.id,
        })


    def _sc_lock_physical_stock(self):
        locations = self.filtered(lambda location: location.usage == "internal")
        if locations:
            # Serialize this workflow across documents that use the same
            # physical bins, including transfers whose destination is empty.
            self.env.cr.execute(
                "UPDATE stock_location SET write_date = write_date "
                "WHERE id IN (SELECT id FROM stock_location WHERE id = ANY(%s) ORDER BY id FOR NO KEY UPDATE)",
                [locations.ids],
            )


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    def action_sc_material_locations(self):
        self.ensure_one()
        self.check_access_rights("read")
        self.check_access_rule("read")
        self.env["stock.location"]._sc_require_stock_storage_manager()
        if self.company_id != self.env.company:
            raise AccessError(_("只能配置当前公司的仓库储位。"))
        action = self.env["ir.actions.actions"]._for_xml_id("stock.action_location_form")
        action.update(
            entry_intent="handling",
            domain=[
                ("company_id", "=", self.company_id.id), ("usage", "=", "internal"),
                ("id", "child_of", self.view_location_id.id),
            ],
            context={"default_location_id": self.lot_stock_id.id, "default_company_id": self.company_id.id},
        )
        return action


class StockQuant(models.Model):
    _inherit = "stock.quant"

    sc_material_inventory_origin_id = fields.Many2one(
        "stock.move.line", string="工程材料盘点来源", copy=False, ondelete="restrict",
        groups="stock.group_stock_manager",
    )
    sc_material_storage_state = fields.Selection(related="location_id.sc_material_storage_state")

    @api.model
    def _get_inventory_fields_write(self):
        return super()._get_inventory_fields_write() + ["sc_material_inventory_origin_id"]

    def action_clear_inventory_quantity(self):
        result = super().action_clear_inventory_quantity()
        protected = self.filtered(lambda quant: quant.sc_material_storage_state != "ordinary")
        with_basis = protected.sudo().filtered("sc_material_inventory_origin_id")
        if with_basis:
            # Native Clear already authorized this recordset. Keep native
            # write behavior without reapplying the browser's draft context.
            super(StockQuant, with_basis).write({"sc_material_inventory_origin_id": False})
        return result

    def action_apply_inventory(self):
        protected = self.filtered(lambda quant: quant.sc_material_storage_state != "ordinary")
        for quant in protected:
            if quant.is_outdated:
                raise ValidationError(_("储位库存已变化。请按最新实际数量重新登记盘点，再填写差异原因。"))
            if quant.inventory_diff_quantity and quant.tracking != "none" and not quant.lot_id:
                raise ValidationError(_("请按实际批次或序列号重新登记该储位的库存盘点。"))
        return super().action_apply_inventory()

    def _apply_inventory(self):
        protected = self.filtered(lambda quant: quant.sc_material_storage_state != "ordinary")
        if not protected:
            return super()._apply_inventory()
        self.env["stock.location"]._sc_require_stock_storage_manager()
        locations = protected.location_id
        for location in locations:
            location._sc_check_actual_storage()
        locations._sc_lock_physical_stock()
        if locations.filtered(lambda location: location.sc_material_storage_state != "protected"):
            raise ValidationError(_("储位正在核对存量，暂不可登记库存差异。"))
        for quant in protected:
            difference = quant.inventory_diff_quantity
            if float_compare(difference, 0, precision_rounding=quant.product_uom_id.rounding) == 0:
                continue
            origin = quant.sc_material_inventory_origin_id
            reason = self.env.context.get("inventory_name")
            if not isinstance(reason, str) or not reason.strip():
                raise ValidationError(_("工程材料盘盈、盘亏和实物损耗须在原生库存盘点填写差异原因。"))
            if difference < 0 and float_compare(
                quant.available_quantity, -difference, precision_rounding=quant.product_uom_id.rounding,
            ) < 0:
                raise ValidationError(_("库存盘点不能冲减其他单据已预留的实物；请先核对并处理原生预留。"))
            if origin:
                origin.check_access_rights("read")
                origin.check_access_rule("read")
                bucket = quant._sc_material_bucket()
                project = origin._sc_material_correction_source(quant.location_id, bucket)
                project.check_access_rights("read")
                project.check_access_rule("read")
                quant._sc_check_material_storage_bucket(project, quant.location_id, bucket, quantity=max(0, -difference))
        return super(StockQuant, self.with_context(**{
            _MATERIAL_INVENTORY_CONTEXT: _MATERIAL_INVENTORY,
            _MATERIAL_STOCK_LOCATIONS: (_MATERIAL_STOCK_WRITE, frozenset(locations.ids)),
        }))._apply_inventory()

    def _get_inventory_move_values(self, qty, location_id, location_dest_id, package_id=False, package_dest_id=False):
        values = super()._get_inventory_move_values(qty, location_id, location_dest_id, package_id, package_dest_id)
        if (
            self.env.context.get(_MATERIAL_INVENTORY_CONTEXT) is _MATERIAL_INVENTORY
            and self.sc_material_storage_state == "protected" and self.sc_material_inventory_origin_id
        ):
            values["sc_material_inventory_origin_id"] = self.sc_material_inventory_origin_id.id
        return values

    @api.model_create_multi
    def create(self, vals_list):
        count_scope = None
        for vals in vals_list:
            location = self.env["stock.location"].browse(
                vals.get("location_id", self.env.context.get("default_location_id"))
            )
            if self.env.context.get("sc_material_storage_count") and self.env.context.get("inventory_mode"):
                self._sc_check_material_count_location(location)
                self._sc_check_material_count_values(vals)
                vals.setdefault("location_id", location.id)
                count_scope = (_MATERIAL_COUNT_SCOPE_TOKEN, location.id, location.company_id.id)
            if location and location.sc_material_storage_state != "ordinary" and vals.get("quantity"):
                self._sc_check_protected_quantity_writer()
            if (vals.get("reserved_quantity") or 0) > 0 and location.sc_material_storage_state == "pending":
                self._sc_deny_pending_reservation()
        if not count_scope:
            return super().create(vals_list)
        # Native inventory creation reenters in su mode, which deliberately
        # drops default_* context. Carry only the already-authorized location.
        native = self.with_context(**{_MATERIAL_COUNT_SCOPE_CONTEXT: count_scope})
        return super(StockQuant, native).create(vals_list).with_env(self.env)

    def write(self, vals):
        if (
            self.env.context.get("sc_material_storage_count") and self.env.context.get("inventory_mode")
            and {"inventory_quantity", "inventory_quantity_auto_apply", "sc_material_inventory_origin_id"}.intersection(vals)
        ):
            self._sc_check_material_count_values(vals)
            for location in self.location_id:
                self._sc_check_material_count_location(location)
        if (vals.get("reserved_quantity") or 0) > 0 and self.filtered(
            lambda quant: quant.sc_material_storage_state == "pending"
            and vals["reserved_quantity"] > quant.reserved_quantity
        ):
            self._sc_deny_pending_reservation()
        if {"quantity", "product_id", "location_id", "lot_id", "package_id", "owner_id"}.intersection(vals):
            destination = self.env["stock.location"].browse(vals.get("location_id"))
            if (
                (destination and destination.sc_material_storage_state != "ordinary")
                or self.location_id.filtered(lambda location: location.sc_material_storage_state != "ordinary")
            ):
                self._sc_check_protected_quantity_writer()
        return super().write(vals)

    @api.model
    def _sc_check_material_count_location(self, location):
        if location and self.env.su and self.env.context.get(_MATERIAL_COUNT_SCOPE_CONTEXT) == (
            _MATERIAL_COUNT_SCOPE_TOKEN, location.id, location.company_id.id,
        ):
            return
        if (
            not location or location.id != self.env.context.get("default_location_id")
            or location.sc_material_storage_state != "protected"
        ):
            raise ValidationError(_("请在已选的项目材料保护储位办理盘点。"))
        location._sc_check_actual_storage()

    @api.model
    def _sc_check_material_count_values(self, vals):
        if "inventory_quantity_auto_apply" in vals:
            raise ValidationError(_("请先保存实盘数量，再填写原因并应用；盘点保存不会直接更改库存。"))

    @api.model
    def _sc_deny_pending_reservation(self):
        raise ValidationError(_(
            "该储位正在核对存量，暂不可新增预留。可取消待办或释放已有预留；"
            "如需从原单办理库存移动，请先由仓管取消核对，完成后重新核对。"
        ))

    @api.ondelete(at_uninstall=False)
    def _sc_prevent_protected_stock_deletion(self):
        if self.filtered(lambda quant: quant.sc_material_storage_state != "ordinary" and quant.quantity):
            raise ValidationError(_("受保护储位的实物不可直接删除，请在原生库存盘点登记真实差异。"))

    @api.model
    def _sc_check_protected_quantity_writer(self):
        trusted = self.env.context.get(_MATERIAL_STOCK_WRITE_CONTEXT)
        if not trusted or trusted[0] is not _MATERIAL_STOCK_WRITE:
            raise ValidationError(_("受保护储位数量须由经过验证的原生移动或库存盘点更新。"))

    def _sc_material_bucket(self):
        self.ensure_one()
        return self.product_id.id, self.lot_id.id, self.package_id.id, self.owner_id.id

    @api.model
    def _sc_storage_projects(self, location, product_ids):
        incoming = self.env["stock.move"].sudo().search([
            ("company_id", "=", location.company_id.id), ("state", "=", "done"),
            ("location_dest_id", "=", location.id), ("product_id", "in", product_ids),
            ("project_id", "!=", False),
        ])
        return incoming.project_id

    @api.model
    def _sc_check_material_storage_bucket(self, project, location, bucket, *, quantity=0):
        buckets, blocked = self._sc_project_material_buckets(project, location, [bucket[0]])
        if bucket in blocked or (quantity > 0 and bucket not in buckets):
            raise ValidationError(_("该实际储位的品项、批次、实物包或货主未能对应本项目原生库存。"))
        if quantity > 0 and float_compare(
            buckets[bucket], quantity, precision_rounding=project.env["product.product"].browse(bucket[0]).uom_id.rounding,
        ) < 0:
            raise ValidationError(_("项目材料当前实际可用量不足；请从原单核对预留和库存。"))

    @api.model
    def _sc_project_material_buckets(self, project, location, product_ids=None):
        """Return the exact native inventory buckets and their provable project origin."""
        company = project.company_id
        receipt_model = self.env["sc.material.inbound"].sudo()
        receipt_scope = [
            ("receipt_route", "=", "warehouse"), ("state", "=", "received"),
            ("project_id", "=", project.id), ("company_id", "=", company.id),
            ("dest_location_id", "=", location.id),
        ]
        if product_ids is None:
            received = receipt_model.search(receipt_scope).line_ids.product_id
            carried = self.env["stock.move"].sudo().search([
                ("company_id", "=", company.id), ("project_id", "=", project.id),
                ("location_dest_id", "=", location.id), ("state", "=", "done"),
                ("sc_project_material_verified", "=", True),
            ]).product_id
            product_ids = (received | carried).ids
        if not product_ids:
            return {}, set()

        # Inspect physical integrity even when a user cannot list the
        # unrelated receipts that would make a bucket ambiguous.
        quants = self.sudo().search([
            ("company_id", "=", company.id), ("location_id", "=", location.id),
            ("product_id", "in", product_ids), ("quantity", "!=", 0),
        ])
        quants_by_bucket = defaultdict(lambda: self.sudo().browse())
        for quant in quants:
            quants_by_bucket[quant._sc_material_bucket()] |= quant

        products = self.env["product.product"].sudo().browse(product_ids)
        detail_model = self.env["stock.move.line"].sudo()
        scope = [("company_id", "=", company.id), ("product_id", "in", product_ids), ("state", "=", "done")]
        incoming = detail_model.search(scope + [("location_dest_id", "=", location.id)])
        outgoing = detail_model.search(scope + [("location_id", "=", location.id)])
        inbound = receipt_model.search(receipt_scope + [("stock_picking_id", "in", incoming.picking_id.ids)])
        qualified_receipts = {}
        for receipt in inbound:
            picking = receipt.stock_picking_id
            if picking.state != "done":
                continue
            try:
                quantities = receipt._purchase_receipt_quantities()
            except ValidationError:
                continue
            if quantities and receipt._native_receipt_matches(picking, quantities):
                qualified_receipts[picking.id] = {line.id for line in quantities}

        net = defaultdict(float)
        unknown = set()
        for detail in incoming:
            bucket = detail._sc_material_bucket(receiving=True)
            quantity = detail.quantity_product_uom
            net[bucket] += quantity
            move = detail.move_id
            outbound = move.sc_material_outbound_line_id.outbound_id
            genuine_receipt = (
                detail.location_id.usage == "supplier"
                and move.purchase_line_id.id in qualified_receipts.get(detail.picking_id.id, ())
            )
            verified_transfer_or_return = (
                move.sc_project_material_verified and outbound.state == "issued"
                and outbound.stock_picking_id == move.picking_id
                and outbound.project_id == project and outbound.company_id == company
                and outbound.outbound_type in ("transfer", "return")
            )
            verified_inventory = bool(
                move.sc_material_inventory_origin_id and move.is_inventory
                and move.project_id == project and detail.location_id.usage == "inventory"
            )
            if quantity > 0 and not (genuine_receipt or verified_transfer_or_return or verified_inventory):
                unknown.add(bucket)
        for detail in outgoing:
            net[detail._sc_material_bucket()] -= detail.quantity_product_uom

        admitted = {}
        blocked = set(unknown)
        for bucket in quants_by_bucket.keys() | net.keys():
            values = quants_by_bucket[bucket]
            product = products.browse(bucket[0])
            rounding = product.uom_id.rounding
            quantity = sum(values.mapped("quantity"))
            if float_compare(quantity, net[bucket], precision_rounding=rounding) != 0 or quantity < 0:
                blocked.add(bucket)
            if bucket[3] and bucket[3] != company.partner_id.id:
                blocked.add(bucket)
            if bucket not in blocked and float_compare(quantity, 0, precision_rounding=rounding) > 0:
                admitted[bucket] = quantity - sum(values.mapped("reserved_quantity"))
        return admitted, blocked

    @api.model
    def _gather(self, product_id, location_id, lot_id=None, package_id=None, owner_id=None, strict=False, qty=0):
        quants = super()._gather(product_id, location_id, lot_id, package_id, owner_id, strict, qty)
        allowed = self.env.context.get(_MATERIAL_RESERVATION_BUCKETS)
        if allowed is None or self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN:
            return quants
        return quants.filtered(lambda quant: quant.location_id == location_id and quant._sc_material_bucket() in allowed)



    @api.model
    def _update_available_quantity(
        self, product_id, location_id, quantity=False, reserved_quantity=False,
        lot_id=None, package_id=None, owner_id=None, in_date=None,
    ):
        if reserved_quantity and reserved_quantity > 0 and location_id.sc_material_storage_state == "pending":
            self._sc_deny_pending_reservation()
        if quantity and location_id.sc_material_storage_state != "ordinary":
            expected = (
                _MATERIAL_STOCK_WRITE, location_id.company_id.id, location_id.id, product_id.id,
                lot_id.id if lot_id else False, package_id.id if package_id else False,
                owner_id.id if owner_id else False, quantity,
            )
            if self.env.context.get(_MATERIAL_STOCK_WRITE_CONTEXT) != expected:
                raise ValidationError(_(
                    "该储位受项目材料保护，本次库存变化缺少已验证的实际来源。"
                    "请从原项目采购入库、调拨、领退料或有来源的库存盘点办理。"
                ))
        return super()._update_available_quantity(
            product_id, location_id, quantity, reserved_quantity, lot_id, package_id, owner_id, in_date,
        )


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

    sc_material_outbound_line_id = fields.Many2one(
        "sc.material.outbound.line", string="来源材料出库明细", readonly=True,
        copy=False, index=True, ondelete="restrict",
    )

    sc_material_inventory_origin_id = fields.Many2one(
        "stock.move.line", string="工程材料盘点原生来源", readonly=True, copy=False, ondelete="restrict",
    )

    sc_project_material_verified = fields.Boolean(
        string="项目材料来源已校验", readonly=True, copy=False,
    )

    @api.model_create_multi
    def create(self, vals_list):
        managed = self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is _MATERIAL_ISSUE_STOCK_TOKEN
        if not managed and any(
            (vals.get("sc_material_outbound_line_id", self.env.context.get("default_sc_material_outbound_line_id"))
             or vals.get("sc_project_material_verified", self.env.context.get("default_sc_project_material_verified")))
            for vals in vals_list
        ):
            raise AccessError(_("库存移动的材料出库来源只能由受控办理写入。"))
        if self.env.context.get(_MATERIAL_INVENTORY_CONTEXT) is not _MATERIAL_INVENTORY and any(
            vals.get("sc_material_inventory_origin_id", self.env.context.get("default_sc_material_inventory_origin_id"))
            for vals in vals_list
        ):
            raise AccessError(_("工程材料盘点来源只能由已核对的原生库存盘点写入。"))
        moves = super().create(vals_list)
        if not managed and moves.filtered(lambda move: (
            move.location_id.sc_consumption_project_id or move.location_dest_id.sc_consumption_project_id
            or move.origin_returned_move_id.sc_material_outbound_line_id
            or (move.picking_id.move_ids - move).sc_material_outbound_line_id
        )):
            raise AccessError(_("项目领用和退料必须通过正式材料出库办理。"))
        return moves

    def write(self, vals):
        if "sc_material_inventory_origin_id" in vals:
            raise AccessError(_("已记录的工程材料盘点来源不可修改。"))
        if "sc_material_outbound_line_id" in vals:
            raise AccessError(_("不能更改库存移动的材料出库来源。"))
        if self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN:
            if "sc_project_material_verified" in vals:
                raise AccessError(_("项目材料来源标记只能由受控库存办理写入。"))
            if (
                {"company_id", "project_id", "product_id", "product_uom", "product_uom_qty", "quantity",
                 "picked", "picking_id", "location_id", "location_dest_id", "origin_returned_move_id", "state", "move_line_ids"}
                .intersection(vals) and self.filtered("sc_material_outbound_line_id")
            ):
                raise AccessError(_("已关联项目材料出库的移动必须通过受控办理。"))
            location = self.env["stock.location"].browse([vals[key] for key in ("location_id", "location_dest_id") if vals.get(key)])
            picking = self.env["stock.picking"].browse(vals.get("picking_id"))
            if (
                location.sc_consumption_project_id
                or self.browse(vals.get("origin_returned_move_id")).sc_material_outbound_line_id
                or picking.move_ids.sc_material_outbound_line_id
            ):
                raise AccessError(_("项目领用和退料必须通过正式材料出库办理。"))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _sc_prevent_material_outbound_move_deletion(self):
        if self.filtered("sc_material_outbound_line_id"):
            raise AccessError(_("不能删除项目材料出库库存移动。"))

    def _sc_check_material_outbound_locations(self):
        self.ensure_one()
        source, destination = self.picking_id.location_id, self.picking_id.location_dest_id
        if self.location_id != source or self.location_dest_id != destination:
            raise ValidationError(_("原生移动的源或目的库位与本次出库单的执行范围不一致。"))
        for detail in self.move_line_ids:
            actual_source, actual_destination = detail.location_id, detail.location_dest_id
            if (
                detail.company_id != self.company_id or detail.product_id != self.product_id
                or actual_source.company_id != self.company_id or actual_destination.company_id != self.company_id
                or not actual_source.parent_path.startswith(source.parent_path)
                or not actual_destination.parent_path.startswith(destination.parent_path)
                or (source.sc_consumption_project_id and actual_source != source)
                or (destination.sc_consumption_project_id and actual_destination != destination)
            ):
                raise ValidationError(_("实际库存明细的品项或库位超出本次出库授权范围。"))

    @api.model
    def _prepare_merge_moves_distinct_fields(self):
        return super()._prepare_merge_moves_distinct_fields() + ["sc_material_outbound_line_id"]

    @api.depends(
        "picking_id",
        "picking_id.project_id",
        "product_id",
        "origin_returned_move_id",
        "origin_returned_move_id.project_id",
        "origin_returned_move_id.wbs_id",
        "sc_material_inventory_origin_id.move_id.project_id",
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
            elif move.sc_material_inventory_origin_id:
                project = move.sc_material_inventory_origin_id.move_id.project_id
                wbs = move.sc_material_inventory_origin_id.move_id.wbs_id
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

    def _sc_create_done_material_outbound(self, values):
        source = self.env["stock.location"].browse(values["location_id"])
        destination = self.env["stock.location"].browse(values["location_dest_id"])
        project = self.env["project.project"].browse(values["project_id"])
        product_ids = {command[2]["product_id"] for command in values["move_ids"]}
        locations = (source | destination).filtered(lambda location: location.sc_material_storage_state == "protected")
        buckets = None
        if source.usage == "internal":
            buckets, _blocked_at_source = self.env["stock.quant"]._sc_project_material_buckets(
                project, source, sorted(product_ids),
            )
            if product_ids - {bucket[0] for bucket in buckets}:
                raise ValidationError(_("来源库位没有可辨明的本项目合格材料库存，不能领用或调拨。"))
        destination_blocked = set()
        if destination.usage == "internal":
            _destination_stock, destination_blocked = self.env["stock.quant"]._sc_project_material_buckets(
                project, destination, sorted(product_ids),
            )

        # The authorized outbound batch already holds these actual locations.
        picking = self.with_context(**{
            _MATERIAL_ISSUE_STOCK_CONTEXT: _MATERIAL_ISSUE_STOCK_TOKEN,
            _MATERIAL_STOCK_LOCATIONS: (_MATERIAL_STOCK_WRITE, frozenset(locations.ids)),
            "skip_sanity_check": False, "skip_backorder": False,
            "button_validate_picking_ids": False, "picking_ids_not_to_backorder": [],
        }).create(values)
        reservation = picking.with_context(**{
            _MATERIAL_RESERVATION_BUCKETS: frozenset(buckets) if buckets is not None else None,
        })
        reservation.action_confirm()
        reservation.action_assign()
        if not picking.move_ids or picking.location_id.id != values["location_id"] or picking.location_dest_id.id != values["location_dest_id"]:
            raise ValidationError(_("原生库存凭证未保持本次出库的源库与目的库位。"))
        for move in picking.move_ids:
            line = move.sc_material_outbound_line_id
            rounding = move.product_uom.rounding
            if not line or move.state != "assigned" or float_compare(
                move.quantity, move.product_uom_qty, precision_rounding=rounding,
            ) != 0:
                raise ValidationError(_("源库位可用库存不足，无法完成全部出库数量。"))
            move._sc_check_material_outbound_locations()
            if move.move_line_ids.filtered(lambda detail: detail.owner_id and detail.owner_id != move.company_id.partner_id):
                raise ValidationError(_("不能领用不属于当前公司的代管库存。"))
            if move.origin_returned_move_id:
                if not move.origin_returned_move_id.sc_project_material_verified:
                    raise ValidationError(_("原领用缺少已校验的项目材料来源，不能确认退料。"))
                if move.product_id.tracking != "none":
                    lot = line._sc_return_stock_lot(move.origin_returned_move_id)
                    move.move_line_ids.lot_id = lot
        picking._sc_check_project_material_move_buckets(buckets, destination_blocked)
        picking.move_ids.sc_project_material_verified = True
        picking.move_ids.picked = True
        picking.button_validate()
        if picking.state != "done" or any(move.state != "done" for move in picking.move_ids):
            raise ValidationError(_("原生库存移动未全部完成，材料出库未确认。"))
        for move in picking.move_ids:
            move._sc_check_material_outbound_locations()
            if float_compare(move.quantity, move.product_uom_qty, precision_rounding=move.product_uom.rounding) != 0:
                raise ValidationError(_("实际库存移动数量必须与本次材料出库数量相同。"))
        picking._sc_check_project_material_move_buckets(buckets, destination_blocked)
        return picking.with_env(self.env)

    def _sc_check_project_material_move_buckets(self, source_buckets, destination_blocked):
        for detail in self.move_ids.move_line_ids.filtered("quantity"):
            if source_buckets is not None and (
                detail.location_id != self.location_id or detail._sc_material_bucket() not in source_buckets
            ):
                raise ValidationError(_("原生预留包含来源不明或不属于本项目的实物库存。"))
            if self.location_dest_id.usage == "internal" and (
                detail.location_dest_id != self.location_dest_id
                or detail._sc_material_bucket(receiving=True) in destination_blocked
            ):
                raise ValidationError(_("实际接收库位存在来源不可区分的库存，请选择可区分的实物库位。"))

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

    def _sc_material_bucket(self, *, receiving=False):
        self.ensure_one()
        package = self.result_package_id if receiving else self.package_id
        return self.product_id.id, self.lot_id.id, package.id, self.owner_id.id

    def _action_done(self):
        locations = (self.location_id | self.location_dest_id).filtered(
            lambda location: location.sc_material_storage_state != "ordinary"
        )
        if not locations:
            return super()._action_done()
        if locations.filtered(lambda location: location.sc_material_storage_state != "protected"):
            raise ValidationError(_("储位正在核对存量。请选择其他实际库位，或由仓管完成储位用途确认。"))
        anchored = self.env.context.get(_MATERIAL_STOCK_LOCATIONS)
        if anchored and anchored[0] is _MATERIAL_STOCK_WRITE:
            if not set(locations.ids).issubset(anchored[1]):
                raise ValidationError(_("原生库存操作改变了已核对的保护储位，请核对实际去向后重试。"))
            return super()._action_done()
        locations._sc_lock_physical_stock()
        return super(StockMoveLine, self.with_context(**{
            _MATERIAL_STOCK_LOCATIONS: (_MATERIAL_STOCK_WRITE, frozenset(locations.ids)),
        }))._action_done()

    def _synchronize_quant(self, quantity, location, action="available", in_date=False, **quants_value):
        if action != "available" or not quantity or location.sc_material_storage_state == "ordinary":
            return super()._synchronize_quant(quantity, location, action, in_date, **quants_value)
        anchored = self.env.context.get(_MATERIAL_STOCK_LOCATIONS)
        if not anchored or anchored[0] is not _MATERIAL_STOCK_WRITE or location.id not in anchored[1]:
            raise ValidationError(_(
                "项目材料储位的实际库存不能通过修改已完成的库存明细来纠正。"
                "请使用原单退回，或通过原生库存盘点按工程来源登记差异。"
            ))
        lot = quants_value.get("lot", self.lot_id)
        package = quants_value.get("package", self.package_id)
        owner = quants_value.get("owner", self.owner_id)
        bucket = (self.product_id.id, lot.id if lot else False, package.id if package else False,
                  owner.id if owner else False)
        self._sc_check_protected_material_movement(location, bucket, quantity)
        trusted = (_MATERIAL_STOCK_WRITE, location.company_id.id, location.id, *bucket, quantity)
        return super(StockMoveLine, self.with_context(**{
            _MATERIAL_STOCK_WRITE_CONTEXT: trusted,
        }))._synchronize_quant(quantity, location, action, in_date, **quants_value)

    def _sc_proven_material_receipt(self):
        self.ensure_one()
        move = self.move_id
        if (
            not move.purchase_line_id or self.location_id.usage != "supplier"
            or not self.env["sc.material.inbound"].check_access_rights("read", raise_exception=False)
        ):
            return self.env["project.project"]
        receipt = move.picking_id.sc_material_inbound_ids.filtered(lambda item: (
            item.receipt_route == "warehouse" and item.state in ("approved", "received")
            and item.company_id == self.company_id and item.project_id == move.project_id
        ))
        if len(receipt) != 1:
            return self.env["project.project"]
        quantities = receipt._purchase_receipt_quantities()
        if move.purchase_line_id in quantities and receipt._native_receipt_matches(move.picking_id, quantities):
            return receipt.project_id
        return self.env["project.project"]

    def _sc_material_correction_source(self, location, bucket):
        self.ensure_one()
        if (
            self.state != "done" or self.quantity_product_uom <= 0 or self.location_dest_id != location
            or self.company_id != location.company_id or self._sc_material_bucket(receiving=True) != bucket
        ):
            raise ValidationError(_("工程材料盘点来源须是同公司、库位、品项、批次、实物包及货主的已完成原生入库明细。"))
        move = self.move_id
        outbound = move.sc_material_outbound_line_id.outbound_id
        if (
            move.sc_project_material_verified and outbound.state == "issued"
            and outbound.outbound_type in ("transfer", "return") and outbound.stock_picking_id == move.picking_id
        ):
            return outbound.project_id
        project = self._sc_proven_material_receipt()
        if not project:
            raise ValidationError(_("请选择可追溯至合格验收入库的真实原生材料明细。"))
        return project

    def _sc_check_protected_material_movement(self, location, bucket, quantity):
        self.ensure_one()
        move = self.move_id
        stock = self.env["stock.quant"]
        outbound = move.sc_material_outbound_line_id.outbound_id
        if (
            outbound and move.sc_project_material_verified
            and self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is _MATERIAL_ISSUE_STOCK_TOKEN
        ):
            return
        if move.is_inventory and self.env.context.get(_MATERIAL_INVENTORY_CONTEXT) is _MATERIAL_INVENTORY:
            return
        if quantity > 0:
            project = self._sc_proven_material_receipt()
            if project and move.picking_id._sc_material_receipt_inbound().project_id == project:
                stock._sc_check_material_storage_bucket(project, location, bucket)
                return
        if quantity < 0 and self.location_dest_id.usage == "supplier" and move.origin_returned_move_id:
            origin = move.origin_returned_move_id.move_line_ids.filtered(
                lambda line: line.location_dest_id == location and line._sc_material_bucket(receiving=True) == bucket
            )
            if len(origin) == 1:
                project = origin._sc_material_correction_source(location, bucket)
                stock._sc_check_material_storage_bucket(project, location, bucket, quantity=-quantity)
                return
        raise ValidationError(_(
            "该实际储位用于已核实的项目材料，本次库存移动缺少同项目实物来源。"
            "普通库存请选择其他实际储位；工程材料请从合格采购入库、原单领退或有来源的库存盘点办理。"
        ))

    @api.model_create_multi
    def create(self, vals_list):
        if self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN:
            moves = self.env["stock.move"].browse({
                vals.get("move_id") or self.env.context.get("default_move_id") for vals in vals_list
            } - {False, None})
            pickings = self.env["stock.picking"].browse({
                vals.get("picking_id") or self.env.context.get("default_picking_id") for vals in vals_list
            } - {False, None})
            if (moves | pickings.move_ids).sc_material_outbound_line_id:
                raise AccessError(_("项目材料出库的库存明细只能由原生办理生成。"))
        return super().create(vals_list)

    def write(self, vals):
        if self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN and {
            "move_id", "picking_id", "company_id", "product_id", "product_uom_id", "quantity", "picked",
            "location_id", "location_dest_id", "lot_id", "lot_name", "package_id", "owner_id", "result_package_id",
        }.intersection(vals):
            moves = self.move_id | self.env["stock.move"].browse(vals.get("move_id"))
            picking = self.env["stock.picking"].browse(vals.get("picking_id"))
            if (moves | picking.move_ids).sc_material_outbound_line_id:
                raise AccessError(_("不能独立更改已关联项目材料出库的库存明细。"))
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _sc_prevent_material_outbound_line_deletion(self):
        if self.env.context.get(_MATERIAL_ISSUE_STOCK_CONTEXT) is not _MATERIAL_ISSUE_STOCK_TOKEN and self.move_id.sc_material_outbound_line_id:
            raise AccessError(_("不能删除项目材料出库库存明细。"))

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
