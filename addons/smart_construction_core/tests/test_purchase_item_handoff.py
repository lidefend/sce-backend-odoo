"""#1460: observe native purchase sources and follow real material line identities."""
import logging
from datetime import timedelta

from odoo.fields import Date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import Form, tagged

from .business_case import BusinessTransactionCase

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestPurchaseItemHandoff(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.actors = {}
        company = cls.env.company
        for cap in ("business_config_admin", "purchase_user", "purchase_manager", "material_user", "material_manager"):
            groups = cls.env.ref("base.group_user")
            if cap == "business_config_admin":
                groups |= cls.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
            cls.actors[cap] = cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": cap, "login": "handoff_1460_" + cap, "company_id": company.id,
                "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, groups.ids)],
            })
        config = cls.actors.pop("business_config_admin")
        cls.env["sc.business.role"].import_product_default_roles(company_ids=company.ids, role_codes=list(cls.actors))
        roles = cls.env["sc.business.role"].with_user(config)
        for code, user in cls.actors.items():
            role = roles.search([("company_id", "=", company.id), ("code", "=", code)])
            role.ensure_one()
            assignment = cls.env["sc.user.role.assignment"].with_user(config).create({
                "user_id": user.id, "role_id": role.id,
            })
            assignment.action_activate()
            _logger.info("ITEM1460 role=%s assignment=%s state=%s", code, assignment.id, assignment.state)
        cls.project = cls.env["project.project"].create({
            "name": "采购交接项目", "company_id": cls.env.company.id,
            "user_id": cls.actors["material_user"].id,
        })
        cls.vendor = cls.env["res.partner"].create({"name": "交接供应商", "supplier_rank": 1})
        cls.unit = cls.env.ref("uom.product_uom_unit")

    def as_role(self, model, role="material_user"):
        records = self.env[model].with_user(self.actors[role])
        self.assertFalse(records.env.su)
        return records

    def test_native_sources(self):
        for xmlid in ("purchase.menu_procurement_partner_contact_form",
                      "purchase.menu_product_pricelist_action2_purchase"):
            menu = self.env.ref(xmlid)
            self.assertTrue(menu.active and menu.action)
            _logger.info("ITEM1460 menu=%s action=%s model=%s domain=%s context=%s",
                         xmlid, menu.action.get_external_id(), menu.action.res_model,
                         menu.action.domain, menu.action.context)
        for role in self.actors:
            for model in ("product.template", "product.product", "product.supplierinfo", "sc.material.catalog",
                          "purchase.order.line", "sc.material.acceptance", "sc.material.inbound"):
                records = self.as_role(model, role)
                rights = [op for op in ("read", "create", "write", "unlink")
                          if records.check_access_rights(op, raise_exception=False)]
                _logger.info("ITEM1460 role=%s model=%s acl=%s", role, model, rights)
                if role == "purchase_user" and model in ("product.template", "product.product"):
                    self.assertIn("read", rights)
                    self.assertNotIn("create", rights)

    def plan(self, lines):
        return self.as_role("project.material.plan").create({
            "project_id": self.project.id, "line_ids": [(0, 0, vals) for vals in lines],
        })

    def test_first_demand_form_approval(self):
        self.env["sc.approval.policy"].create({
            "name": "需求审核", "code": "item1461", "company_id": self.env.company.id,
            "target_model": "project.material.plan", "approval_required": True,
            "mode": "single", "step_ids": [(0, 0, {
                "name": "物资审核", "sequence": 1, "approval_scope_key": "material_manager",
            })],
        })
        form = Form(self.as_role("project.material.plan"), view="smart_construction_core.view_project_material_plan_form")
        form.project_id = self.project
        form.date_plan = Date.today()
        with form.line_ids.new() as row:
            row.material_name = "首次用料"
            row.spec = "DN50"
            row.quantity = 120
            row.uom_id = self.unit
        plan = form.save()
        plan.action_submit()
        self.assertEqual(plan.state, "submit")
        reviewer = plan.with_user(self.actors["material_manager"])
        self.assertTrue(reviewer.can_review)
        reviewer.validate_tier()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertEqual(plan.line_ids.material_name, "首次用料")
        self.assertFalse(plan.line_ids.product_id)
        self.assertFalse(plan.line_ids.material_catalog_id)

    def test_plan_product_boundary(self):
        plan = self.plan([{"material_name": "外购管材", "spec": "DN20", "uom_id": self.unit.id, "quantity": 120}])
        self.assertFalse(plan.line_ids.product_id)
        with self.assertRaisesRegex(UserError, "需用日期"):
            plan.action_submit()
        plan.date_plan = Date.today()
        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.line_ids.material_catalog_id)
        self.assertFalse(plan.line_ids.product_id)
        self.assertEqual(plan.material_name_summary, "外购管材")
        request = self.as_role("sc.material.purchase.request").browse(plan.action_create_purchase_request()["res_id"])
        wizard = self.as_role("material.plan.to.rfq.wizard").with_context(
            active_model=plan._name, active_ids=plan.ids,
        ).create({"partner_id": self.vendor.id})
        rfq = self.as_role("sc.material.rfq").search(wizard.action_generate_rfq()["domain"])
        rfq.ensure_one()
        for line in (request.line_ids, rfq.line_ids):
            line.invalidate_recordset()
            self.assertEqual(line.source_material_plan_line_id, plan.line_ids)
            self.assertFalse(line.material_catalog_id)
            self.assertFalse(line.product_id)
            self.assertEqual(line.demand_name, "外购管材")
            self.assertEqual(line.demand_date, plan.date_plan)
            self.assertEqual(line.material_spec, "DN20")
            self.assertEqual(line.product_uom_id, self.unit)
            self.assertEqual(line.qty, 120)
            _logger.info("ITEM1461 plan_line=%s model=%s id=%s name=%s qty=%s spec=%s date=%s product=%s",
                         plan.line_ids.id, line._name, line.id, line.demand_name, line.qty, line.material_spec,
                         line.demand_date, line.product_id.id)

    def prepare_item(self, spec):
        manager = self.actors["purchase_manager"]
        for menu_id, model in (("menu_sc_purchase_item", "product.template"),
                               ("menu_sc_purchase_supplier_price", "product.supplierinfo")):
            menu = self.env.ref("smart_construction_core." + menu_id)
            self.assertEqual(menu.action.res_model, model)
            self.assertTrue(menu.groups_id & manager.groups_id)
            self.assertFalse(menu.groups_id & self.actors["purchase_user"].groups_id)
        item = self.as_role("product.template", "purchase_manager").create({
            "name": "管材 " + spec, "uom_id": self.unit.id, "uom_po_id": self.unit.id,
            "type": "product", "company_id": self.env.company.id, "purchase_ok": True, "sale_ok": False,
        })
        quote = self.as_role("product.supplierinfo", "purchase_manager").create({
            "partner_id": self.vendor.id, "product_tmpl_id": item.id, "min_qty": 1,
            "price": 19, "delay": 7, "company_id": self.env.company.id,
        })
        self.assertFalse(item.sale_ok)
        _logger.info("ITEM1460 template=%s variant=%s supplierinfo=%s price=%s delay=%s",
                     item.id, item.product_variant_id.id, quote.id, quote.price, quote.delay)
        return item.product_variant_id

    def test_first_purchase(self):
        product = self.prepare_item("DN15")
        orders = self.as_role("purchase.order", "purchase_user")
        form = Form(orders, view="purchase.purchase_order_form")
        form.project_id = self.project
        form.partner_id = self.vendor
        with form.order_line.new() as line:
            line.product_id = product
            line.product_qty = 3
        order = form.save()
        order.invalidate_recordset()
        self.assertEqual(order.order_line.product_id, product)
        self.assertEqual(order.order_line.product_uom, self.unit)
        self.assertAlmostEqual(order.order_line.price_unit, 19)
        self.assertEqual(order.order_line.date_planned.date(), order.date_order.date() + timedelta(days=7))
        _logger.info("ITEM1460 native buyer order=%s product=%s unit=%s price=%s order_date=%s planned=%s",
                     order.id, product.id, order.order_line.product_uom.id, order.order_line.price_unit,
                     order.date_order, order.order_line.date_planned)

    def confirm_item(self, document, product):
        action = document.action_create_purchase_order()
        line = document.line_ids.browse(action["res_id"])
        self.assertEqual(action["res_model"], line._name)
        self.assertEqual(action["res_id"], line.id)
        self.assertFalse(line.product_id)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            line.with_user(self.actors["material_user"]).write({"product_id": product.id})
        original = line.source_material_plan_line_id
        with self.assertRaises(AccessError):
            original.check_access_rights("read")
        with self.assertRaisesRegex(ValidationError, "不可改写"), self.env.cr.savepoint():
            line.write({"source_material_plan_line_id": False})
        with self.assertRaisesRegex(ValidationError, "不可改写"), self.env.cr.savepoint():
            document.write({"source_material_plan_id": False})
        with self.assertRaisesRegex(ValidationError, "上游单据"), self.env.cr.savepoint():
            line.with_context(sc_demand_origin=True).create({"source_material_plan_line_id": original.id})
        if document._name == "sc.material.purchase.request":
            alternate = (document.line_ids - line).source_material_plan_line_id
            with self.assertRaisesRegex(ValidationError, "不可改写"), self.env.cr.savepoint():
                line.write({"source_material_plan_line_id": alternate.id})
        foreign = self.env["res.company"].create({"name": "异公司品项%s-%s" % (line._name, line.id)})
        foreign_product = self.env["product.product"].create({
            "name": "外公司管材", "company_id": foreign.id, "purchase_ok": True,
        })
        try:
            with self.env.cr.savepoint():
                line.write({"product_id": foreign_product.id})
        except (AccessError, ValidationError) as exc:
            _logger.info("ITEM1460 foreign product denied %s %s", type(exc).__name__, exc)
        else:
            self.fail("允许选择其他公司的采购品项")
        self.assertFalse(line.product_id)
        self.assertEqual(line.source_material_plan_line_id, original)
        _logger.info("ITEM1460 denied plan_read, forged_source and foreign_company=%s model=%s line=%s source=%s",
                     foreign.id, line._name, line.id, original.id)
        form = Form(line, view=self.env["ir.ui.view"].browse(action["views"][0][0]))
        form.product_id = product
        form.save()
        line.invalidate_recordset()
        self.assertEqual(line.product_id, product)
        source = original.with_user(self.actors["material_user"])
        source.invalidate_recordset()
        self.assertFalse(source.product_id)
        self.assertEqual(line.material_spec, source.spec_model)
        self.assertEqual(source.plan_id, document.source_material_plan_id)
        self.assertEqual(source.plan_id.project_id, document.project_id)
        self.assertEqual(source.plan_id.company_id, document.company_id)
        self.assertEqual(source.uom_id, line.product_uom_id)

    def reopen(self, model, record_id, role):
        self.env.invalidate_all()
        record = self.as_role(model, role).search([("id", "=", record_id)])
        record.ensure_one()
        _logger.info("ITEM1460 reopened role=%s model=%s id=%s state=%s", role, model, record.id, record.state)
        return record

    def test_unregistered_rfq(self):
        product = self.prepare_item("DN40")
        plan = self.plan([{"material_name": "外购管材", "spec": "DN40", "uom_id": self.unit.id, "quantity": 12}])
        plan.date_plan = Date.today()
        plan.action_submit()
        wizard = self.as_role("material.plan.to.rfq.wizard").with_context(
            active_model=plan._name, active_ids=plan.ids,
        ).create({"partner_id": self.vendor.id})
        rfq = self.as_role("sc.material.rfq", "purchase_manager").search(wizard.action_generate_rfq()["domain"])
        rfq.ensure_one()
        rfq.line_ids.write({"unit_price": 21, "selected": True, "quote_status": "quoted"})
        rfq.action_submit()
        rfq.action_select()
        self.confirm_item(rfq, product)
        order = self.reopen("purchase.order", rfq.action_create_purchase_order()["res_id"], "purchase_manager")
        self.assertEqual(order.order_line.plan_line_id, plan.line_ids)
        self.assertEqual(order.order_line.product_id, product)
        self.assertAlmostEqual(order.order_line.price_unit, 21)
        self.assertEqual(order.order_line.date_planned.date(), order.date_order.date() + timedelta(days=7))

    def test_partial_receipt(self):
        self.check_receipt(True)

    def test_first_demand_receipt(self):
        self.check_receipt(False)

    def check_receipt(self, catalog):
        specs = ("DN20", "DN25")
        if catalog:
            materials = self.as_role("sc.material.catalog").create([
                {"name": "交接材料" + spec, "spec_model": spec, "uom_id": self.unit.id}
                for spec in specs
            ])
            plan = self.plan([{"material_catalog_id": item.id, "quantity": qty}
                              for item, qty in zip(materials, (120, 30))])
        else:
            plan = self.plan([{"material_name": "首次需求", "spec": spec, "quantity": qty, "uom_id": self.unit.id}
                              for spec, qty in zip(specs, (120, 30))])
            plan.date_plan = Date.today()
            _logger.info("ITEM1460 project=%s stage=%s demand=%s required=%s",
                         self.project.id, plan.project_id.stage_id.name, plan.id, plan.date_plan)
        plan.action_submit()
        self.assertEqual(plan.state, "approved")
        action = plan.action_create_purchase_request()
        request = self.as_role("sc.material.purchase.request").browse(action["res_id"])
        self.assertEqual(request.source_material_plan_id, plan)
        self.assertEqual(len(request.line_ids), 2)
        request.supplier_id = self.vendor
        for line in request.line_ids:
            source = line.source_material_plan_line_id
            self.assertEqual(source.product_id, line.product_id)
            if catalog:
                self.assertTrue(line.product_id.purchase_ok)
            self.assertFalse(line.product_id.sale_ok)
            self.assertEqual(line.material_spec, source.spec_model)
            self.assertEqual(line.product_uom_id, source.uom_id)
            self.assertEqual(line.qty, source.quantity)
            line.write({"qty": 100 if source.quantity == 120 else 30, "estimated_unit_price": 17})
            _logger.info("ITEM1460 plan_line=%s qty=%s request_line=%s qty=%s product=%s spec=%s unit=%s",
                         source.id, source.quantity, line.id, line.qty, line.product_id.id,
                         line.material_spec, line.product_uom_id.id)
        request.action_submit()
        self.assertEqual(request.state, "approved")
        buyer = self.actors["purchase_manager"]
        if not catalog:
            for spec in specs:
                self.confirm_item(request.with_user(buyer), self.prepare_item(spec))
        action = request.with_user(buyer).action_create_purchase_order()
        order = self.reopen("purchase.order", action["res_id"], "purchase_manager")
        self.assertEqual(order.partner_id, self.vendor)
        self.assertEqual(order.plan_id, plan)
        self.assertEqual(len(order.order_line), 2)
        for line in order.order_line:
            source = line.source_material_purchase_request_line_id
            self.assertEqual(line.plan_line_id, source.source_material_plan_line_id)
            self.assertEqual(line.product_id, source.product_id)
            self.assertEqual(line.product_uom, source.product_uom_id)
            self.assertEqual(line.product_qty, source.qty)
            self.assertIn(source.material_spec, line.name)
            if not catalog:
                self.assertEqual(line.date_planned.date(), order.date_order.date() + timedelta(days=7))
                self.assertAlmostEqual(line.price_unit, 19)
            _logger.info("ITEM1460 request_line=%s order_line=%s qty=%s price=%s date=%s",
                         source.id, line.id, line.product_qty, line.price_unit, line.date_planned)
        order.button_confirm()
        self.assertIn(order.state, ("purchase", "done"))
        acceptance = self.as_role("sc.material.acceptance").create({"purchase_order_id": order.id})
        self.assertEqual(acceptance.line_ids.purchase_order_line_id, order.order_line)
        for line in acceptance.line_ids:
            source = line.purchase_order_line_id
            self.assertEqual(line.product_id, source.product_id)
            self.assertEqual(line.planned_qty, source.product_qty)
            partial = source.product_qty == 100
            line.write({"result": "partial" if partial else "rejected", "received_qty": 80 if partial else 30,
                        "accepted_qty": 60 if partial else 0, "rejected_qty": 20 if partial else 30})
            _logger.info("ITEM1460 order_line=%s acceptance_line=%s arrived=%s accepted=%s rejected=%s",
                         source.id, line.id, line.received_qty, line.accepted_qty, line.rejected_qty)
        acceptance.action_submit()
        manager = self.actors["material_manager"]
        acceptance.with_user(manager).action_accept()
        acceptance = self.reopen("sc.material.acceptance", acceptance.id, "material_user")
        self.assertEqual(acceptance.state, "accepted")
        self.assertEqual(acceptance.purchase_order_id, order)
        self.assertEqual(acceptance.line_ids.purchase_order_line_id, order.order_line)
        self.assertEqual(sum(acceptance.line_ids.mapped("accepted_qty")), 60)
        self.assertEqual(sum(acceptance.line_ids.mapped("rejected_qty")), 50)
        warehouse = self.as_role("stock.warehouse").search([("company_id", "=", self.env.company.id)], limit=1)
        self.assertTrue(warehouse)
        inbound = self.as_role("sc.material.inbound").create({
            "acceptance_id": acceptance.id, "warehouse_id": warehouse.id, "dest_location_id": warehouse.lot_stock_id.id,
        })
        inbound.action_load_acceptance_lines()
        self.assertEqual(len(inbound.line_ids), 1)
        accepted = acceptance.line_ids.filtered(lambda l: l.result == "partial")
        self.assertEqual(inbound.line_ids.acceptance_line_id, accepted)
        self.assertEqual(inbound.line_ids.product_id, accepted.product_id)
        self.assertEqual(inbound.line_ids.qty, 60)
        def inventory():
            products = order.order_line.product_id
            summary = self.as_role("sc.material.stock.summary")
            visible = summary.search_read([("project_id", "=", self.project.id)], ["material_name", "in_qty", "stock_qty"])
            quants = self.as_role("stock.quant").search_read([
                ("product_id", "in", products.ids), ("location_id", "=", warehouse.lot_stock_id.id)
            ], ["product_id", "quantity"])
            return visible, quants

        _logger.info("ITEM1460 stock before summary/quant=%s", inventory())
        inbound.action_submit()
        inbound.with_user(manager).action_receive()
        inbound = self.reopen("sc.material.inbound", inbound.id, "material_user")
        self.assertEqual(inbound.line_ids.acceptance_line_id, accepted)
        self.assertEqual(inbound.state, "received")
        self.assertEqual(inbound.line_ids.qty, 60)
        _logger.info("ITEM1460 acceptance_line=%s inbound_line=%s qty=%s state=%s",
                     accepted.id, inbound.line_ids.id, inbound.line_ids.qty, inbound.state)

        _logger.info("ITEM1460 stock after picking=%s summary/quant=%s", inbound.stock_picking_id.id, inventory())
        repeat = self.as_role("sc.material.inbound").new({"acceptance_id": acceptance.id})
        repeat.action_load_acceptance_lines()
        _logger.info("ITEM1460 repeated preview acceptance_lines=%s qty=%s", repeat.line_ids.acceptance_line_id.ids,
                     repeat.line_ids.mapped("qty"))
