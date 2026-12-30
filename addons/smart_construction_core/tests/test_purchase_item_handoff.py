"""#1460: observe native purchase sources and follow real material line identities."""
import logging
from datetime import timedelta
from unittest.mock import patch

from lxml import etree
from psycopg2.errors import SerializationFailure

from odoo import SUPERUSER_ID, api
from odoo.fields import Date
from odoo.modules.registry import Registry
from odoo.tools.safe_eval import safe_eval

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import Form, TransactionCase, tagged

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
                "email": "receipt-warehouse@example.invalid" if cap == "material_manager" else False,
                "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, groups.ids)],
            })
        config = cls.actors.pop("business_config_admin")
        cls.config_admin = config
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

    def _prepare_multiwarehouse_company(self):
        """Only the initial infrastructure transition belongs to the settings seat."""
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        warehouses = self.as_role("stock.warehouse", "material_manager")
        company = warehouses.env.company
        first = warehouses.search([("company_id", "=", company.id)])
        first.ensure_one()
        self.assertFalse(warehouses.env.user.has_group("base.group_system"))
        self.assertFalse(warehouses.env["res.config.settings"].check_access_rights(
            "create", raise_exception=False,
        ))
        self.assertFalse(warehouses.env.user.has_group("stock.group_stock_multi_warehouses"))
        installer = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Warehouse infrastructure 1501", "login": "warehouse_infrastructure_1501",
            "company_id": company.id, "company_ids": [(6, 0, company.ids)],
            "groups_id": [(6, 0, self.env.ref("smart_construction_core.group_sc_super_admin").ids)],
        })
        setup = warehouses.with_user(installer)
        self.assertFalse(setup.env.su)
        self.assertTrue(setup.env.user.has_group("base.group_system"))
        self.assertTrue(setup.env.user.has_group("stock.group_stock_manager"))
        self.assertTrue(setup.env["res.config.settings"].check_access_rights("create"))
        menu = setup.env.ref("smart_construction_core.menu_sc_warehouse_settings")
        access = MenuFactService(setup.env).entry_access(
            menu_id=menu.id, action_id=menu.action.id, access_mode="create",
        )
        _logger.info("WAREHOUSE1501 native settings seat menu access=%s", access)
        form = Form(setup, view="stock.view_warehouse")
        form.name = "补货来源 1501"
        form.code = "R1501"
        second = form.save()
        self.assertEqual(second.company_id, company)
        for group in ("stock.group_stock_multi_locations", "stock.group_stock_multi_warehouses"):
            self.assertIn(self.env.ref(group), self.env.ref("base.group_user").implied_ids)
            self.assertTrue(warehouses.env.user.has_group(group))
        self.assertFalse(warehouses.env.user.has_group("base.group_system"))
        self.assertFalse(warehouses.env["res.config.settings"].check_access_rights(
            "create", raise_exception=False,
        ))
        _logger.info("WAREHOUSE1501 native multiwarehouse enabled by uid=%s ordinary uid=%s",
                     installer.id, warehouses.env.uid)
        return warehouses, first | warehouses.browse(second.id)

    def test_native_warehouse_settings(self):
        from ..services.locked_menu_policy_contract import LockedMenuPolicyContractError

        row = dict(menu_xmlid="smart_construction_core.menu_sc_warehouse_settings",
                   action_xmlid="stock.action_warehouse_form", res_model="stock.warehouse")
        normalize = self.env["sc.product.policy"]._normalize_locked_menu_row
        for wrong in ({"res_model": "stock.location"}, {"action_xmlid": "stock.action_location_form"}):
            with self.assertRaisesRegex(LockedMenuPolicyContractError, "action (model|identity) mismatch"):
                normalize("construction.standard", {**row, **wrong})

        warehouses, _sources = self._prepare_multiwarehouse_company()
        form = Form(warehouses, view="stock.view_warehouse")
        form.name = "共享现场仓 1501"
        form.code = "W1501"
        warehouse = form.save()
        warehouse.invalidate_recordset()
        self.assertEqual(warehouse.company_id, warehouses.env.company)
        self.assertEqual(warehouse.lot_stock_id.usage, "internal")
        self.assertEqual(warehouse.lot_stock_id.company_id, warehouse.company_id)
        self.assertEqual(warehouse.lot_stock_id.location_id, warehouse.view_location_id)
        self.assertEqual(warehouse.in_type_id.default_location_dest_id, warehouse.lot_stock_id)
        for actor in (self.config_admin, self.actors["material_user"]):
            reader = warehouse.with_user(actor)
            self.assertEqual(reader.read(["name"])[0]["name"], warehouse.name)
            with self.assertRaises(AccessError):
                reader.check_access_rights("create")
            with self.assertRaises(AccessError):
                reader.check_access_rights("write")
        other = self.env["res.company"].create({"name": "Other warehouse company 1501"})
        foreign = self.env["stock.warehouse"].search([("company_id", "=", other.id)], limit=1)
        self.assertTrue(foreign)
        with self.assertRaises(AccessError):
            foreign.with_user(self.actors["material_manager"]).read(["name"])

    def test_warehouse_resupply_selection(self):
        warehouses, sources = self._prepare_multiwarehouse_company()
        company = warehouses.env.company
        form = Form(warehouses, view="stock.view_warehouse")
        form.name = "现场仓 1501"
        form.code = "T1501"
        warehouse = form.save()

        from odoo.addons.smart_core.core.native_relation_context import relation_fields
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts
        from .test_scenario_direct_entry_initialization import TestScenarioDirectInitialization

        self.assertTrue(warehouses.env.user.has_group("stock.group_stock_multi_warehouses"))
        TestScenarioDirectInitialization._ensure_published_scenario_fixture(self)
        menu = warehouses.env.ref("smart_construction_core.menu_sc_warehouse_settings")
        action = warehouses.env.ref("stock.action_warehouse_form")
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, warehouses._name)
        # Read the web action as the operator, without directly browsing ir.ui.view metadata.
        window = warehouses.env["ir.actions.actions"]._for_xml_id("stock.action_warehouse_form")
        self.assertEqual(window["id"], menu.action.id)
        self.assertEqual(window["res_model"], warehouses._name)
        form_id, = [view_id for view_id, kind in window["views"] if kind == "form"]
        view = warehouses.get_view(view_id=form_id or None, view_type="form")
        self.assertEqual(view["id"], self.env.ref("stock.view_warehouse").id)
        (locator, field), = [
            (path, node) for path, node in relation_fields(etree.fromstring(view["arch"].encode()))
            if node.get("name") == "resupply_wh_ids"
        ]
        self.assertEqual(field.get("widget"), "many2many_checkboxes")
        self.assertFalse(self.env.ref(
            "smart_construction_core.view_warehouse_resupply_tags", raise_if_not_found=False,
        ))
        domain = safe_eval(field.get("domain"), {"id": warehouse.id, "company_id": company.id})
        self.assertIn(("company_id", "=", company.id), domain)
        self.assertIn(("id", "!=", warehouse.id), domain)
        other = self.env["res.company"].create({"name": "Other resupply company 1501"})
        foreign = self.env["stock.warehouse"].search([("company_id", "=", other.id)], limit=1)
        self.assertTrue(foreign)
        candidates = warehouses.search(domain)
        context = safe_eval(field.get("context") or "{}", {"id": warehouse.id, "company_id": company.id})
        names = warehouses.with_context(**context).name_search("", args=domain)
        page = ProductCapabilityContractFacts._contract_for(
            self, warehouses.env, action, menu, "form", record_id=warehouse.id, render_profile="edit",
        )
        occurrence, = [
            row for row in ProductCapabilityContractFacts._contract_layout_nodes(page)
            if row.get("type") == "field" and row.get("nativeLocator") == locator
        ]
        self.assertEqual(occurrence["semanticType"], "relation_collection")
        info = occurrence["fieldInfo"]
        entry = info["relation_entry"]
        self.assertTrue(entry["can_read"])
        self.assertFalse(entry["can_create"])
        self.assertFalse(entry["inline_create"]["enabled"])
        self.assertNotIn("relationQuickCreate", info)
        self.assertEqual(info["relationContext"], {
            "model": action.res_model, "record_id": warehouse.id, "view_id": view["id"],
            "field": field.get("name"), "locator": locator,
        })
        result, _ = ApiDataHandler(warehouses.env).handle(params={
            "op": "list", "model": action.res_model, "fields": ["id", "display_name"],
            "limit": entry["options_limit"], "order": "id desc", "relation_context": info["relationContext"],
        })
        self.assertEqual([(row["id"], row["display_name"]) for row in result["records"]], names)
        self.assertNotIn(foreign.id, dict(names))
        self.assertNotIn(warehouse.id, dict(names))
        self.assertEqual(set(sources.ids), set(dict(names)))
        self.assertTrue(all(row.company_id == company for row in candidates))
        self.assertNotIn(warehouse, candidates)
        self.assertTrue(sources <= candidates)

        with Form(warehouse, view="stock.view_warehouse") as edit:
            for source in sources:
                edit.resupply_wh_ids.add(source)
        warehouse.invalidate_recordset()
        self.assertEqual(set(warehouse.resupply_wh_ids.ids), set(sources.ids))
        self.assertEqual(set(warehouse.resupply_route_ids.supplier_wh_id.ids), set(sources.ids))
        with Form(warehouse, view="stock.view_warehouse") as reopened:
            reopened.resupply_wh_ids.remove(id=sources[0].id)
        warehouse.invalidate_recordset()
        self.assertEqual(warehouse.resupply_wh_ids, sources[1:])
        self.assertEqual(warehouse.resupply_route_ids.supplier_wh_id, sources[1:])
        _logger.info("WAREHOUSE1501 ordinary uid=%s form=%s target=%s sources=%s foreign=%s remaining=%s",
                     warehouses.env.uid, view["id"], warehouse.id, sources.ids, foreign.id, sources[1:].ids)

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

    def demand_date(self):
        return Date.context_today(self.as_role("project.material.plan")) + timedelta(days=7)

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
        form.date_plan = self.demand_date()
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
        plan.date_plan = self.demand_date()
        plan.action_submit()
        plan.invalidate_recordset()
        self.assertEqual(plan.state, "approved")
        self.assertFalse(plan.line_ids.material_catalog_id)
        self.assertFalse(plan.line_ids.product_id)
        self.assertEqual(plan.material_name_summary, "外购管材")
        request, rfq = self._purchase_sources(plan)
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

    def _purchase_sources(self, plan):
        request = self.as_role("sc.material.purchase.request").browse(plan.action_create_purchase_request()["res_id"])
        wizard = self.as_role("material.plan.to.rfq.wizard").with_context(
            active_model=plan._name, active_ids=plan.ids,
        ).create({"partner_id": self.vendor.id})
        rfq = self.as_role("sc.material.rfq").search(wizard.action_generate_rfq()["domain"])
        rfq.ensure_one()
        return request, rfq

    def prepare_item(self, spec):
        manager = self.actors["purchase_manager"]
        for menu_id, model in (("menu_sc_purchase_item", "product.template"),
                               ("menu_sc_purchase_supplier_price", "product.supplierinfo")):
            menu = self.env.ref("smart_construction_core." + menu_id)
            self.assertEqual(menu.action.res_model, model)
            self.assertTrue(menu.groups_id & manager.groups_id)
            self.assertFalse(menu.groups_id & self.actors["purchase_user"].groups_id)

        def entry_form(suffix):
            action = self.env.ref("smart_construction_core.menu_sc_" + suffix).action
            records = self.as_role(action.res_model, "purchase_manager")
            context = safe_eval(action.context, {"context": dict(records.env.context)})
            form_id, = [view_id for view_id, mode in action.views if mode == "form"]
            view = records.env["ir.ui.view"].browse(form_id) if form_id else None
            return Form(records.with_context(**context), view=view)

        item_form = entry_form("purchase_item")
        item_form.name = "管材 " + spec
        item_form.detailed_type = "product"
        item_form.uom_id = self.unit
        item_form.uom_po_id = self.unit
        item = item_form.save()
        self.assertTrue(item.purchase_ok)
        self.assertEqual(item.company_id, self.env.company)
        self.assertEqual(item.type, "product")
        quote_form = entry_form("purchase_supplier_price")
        quote_form.partner_id = self.vendor
        quote_form.product_tmpl_id = item
        quote_form.min_qty = 1
        quote_form.price = 19
        quote_form.delay = 7
        quote = quote_form.save()
        self.assertEqual(quote.product_tmpl_id, item)
        self.assertEqual(quote.company_id, item.company_id)
        self.assertEqual((quote.price, quote.delay), (19, 7))
        self.assertFalse(item.sale_ok)
        _logger.info("ITEM1460 template=%s variant=%s supplierinfo=%s price=%s delay=%s",
                     item.id, item.product_variant_id.id, quote.id, quote.price, quote.delay)
        return item.product_variant_id

    def test_purchase_company_context(self):
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from odoo.addons.smart_core.delivery.runtime_route_authority import evaluate_published_action_data_scope
        from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
        from .test_scenario_direct_entry_initialization import TestScenarioDirectInitialization

        TestScenarioDirectInitialization._ensure_published_scenario_fixture(self)
        manager = self.actors["purchase_manager"]
        home = self.env.company
        other = self.env["res.company"].create({"name": "采购品项第二公司"})
        self.register_business_company(other)
        plan = self.env["sc.subscription.plan"].create({
            "name": "采购品项多公司", "code": "purchase_item_companies", "multi_company_enabled": True,
        })
        self.env["sc.subscription"].create({"company_id": home.id, "plan_id": plan.id, "state": "active"})
        (manager | self.config_admin).write({"company_ids": [(4, other.id)]})
        roles = self.env["sc.business.role"].with_company(other)
        roles.import_product_default_roles(company_ids=other.ids, role_codes=["purchase_manager"])
        role = roles.with_user(self.config_admin).search([("company_id", "=", other.id), ("code", "=", "purchase_manager")])
        assignment = self.env["sc.user.role.assignment"].with_company(other).with_user(self.config_admin).create({
            "role_id": role.id, "user_id": manager.id,
        })
        assignment.action_activate()
        self.assertEqual(assignment.state, "active")
        self.assertEqual(set(manager._sc_authorized_company_ids()), {home.id, other.id})
        menu = self.env.ref("smart_construction_core.menu_sc_purchase_item")
        action = menu.action
        scene = "entry.smart_construction_core.menu_sc_purchase_item"
        form_view, = [view for view, mode in action.views if mode == "form"]
        for empty in ({}, {"allowed_company_ids": []}):
            self.assertIs(safe_eval(action.context, {"context": empty})["default_company_id"], False)

        for current, secondary in ((home, other), (other, home)):
            items = self.as_role("product.template", "purchase_manager").with_context(
                allowed_company_ids=[current.id, secondary.id],
            )
            self.assertEqual(items.env.company, current)
            _, _, defaults = evaluate_published_action_data_scope(
                items.env, {"context": action.context, "domain": action.domain, "model": action.res_model},
            )
            self.assertEqual(defaults["default_company_id"], current.id)
            form = Form(items.with_context(**defaults), view=items.env["ir.ui.view"].browse(form_view))
            self.assertEqual(form.company_id, current)
            with patch.dict("os.environ", {"SC_CREATE_INITIALIZATION_SCENE": scene}):
                result = UiContractV2Handler(items.env, su_env=self.env).handle({
                    "source_type": "scene_contract", "scene_key": scene,
                    "view_type": "form", "render_profile": "create", "create_initialization": True,
                    "client_type": "web_pc", "delivery_profile": "full",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                })
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.data["sceneEnvelope"]["nativeTarget"]["menuId"], menu.id)
            initial = result.data["createInitialization"]
            self.assertEqual(initial["status"], "complete")
            self.assertEqual(initial["values"]["company_id"][0], current.id)
            _logger.info("ITEM1460 company=%s native_form_and_create_initialization=matched", current.id)

        # Both companies are allowed. Keep the current one different from
        # the persisted source, so a record rule cannot mask a wrong domain.
        demand = self.plan([{"material_name": "外购管材", "spec": "DN20", "uom_id": self.unit.id, "quantity": 12}])
        demand.date_plan = self.demand_date()
        demand.action_submit()
        source, shared, current_only = self.env["product.product"].create([
            {"name": label, "company_id": company_id, "purchase_ok": True}
            for label, company_id in (("来源公司品项", home.id), ("共享品项", False), ("当前公司品项", other.id))
        ])
        for document in self._purchase_sources(demand):
            with self.subTest(model=document._name):
                parent = document.with_user(manager).with_context(allowed_company_ids=[other.id, home.id])
                self.assertFalse(parent.env.su)
                self.assertEqual(parent.env.company, other)
                self.assertEqual(parent.company_id, home)
                line = parent.line_ids.ensure_one()
                view = self.env.ref("smart_construction_core.view_" + line._name.replace(".", "_") + "_item")
                domain = self._check_purchase_item_candidates(line, parent, view, source)
                products = line.env["product.product"]
                pool = [("id", "in", [source.id, shared.id, current_only.id])]
                self.assertEqual(products.search_count(pool), 3)
                self.assertEqual(set(products.search(pool + domain).ids), {source.id, shared.id})

        foreign = self.env.ref("base.main_company")
        self.assertNotIn(foreign.id, manager._sc_authorized_company_ids())
        with self.assertRaises(AccessError):
            evaluate_published_action_data_scope(
                items.with_context(allowed_company_ids=foreign.ids).env, {"context": action.context},
            )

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

    def _check_purchase_item_candidates(self, line, document, view, product):
        from odoo.addons.smart_core.core.native_relation_context import resolve_candidate_query
        from odoo.addons.smart_core.core.native_relation_domain import compile_relation_domain

        self.assertEqual(line.source_company_id, document.company_id)
        arch = etree.fromstring(line.get_view(view_id=view.id, view_type="form")["arch"])
        node, = arch.xpath("//field[@name='product_id']")
        raw = node.get("domain")
        self.assertEqual(compile_relation_domain(raw)["dependencies"], ["source_company_id"])
        native = safe_eval(raw, {"source_company_id": document.company_id.id})
        domain = resolve_candidate_query(line, node, "product_id", {}, None, [])
        self.assertEqual(domain, [list(term) for term in native])
        self.assertIn(["company_id", "in", [False, document.company_id.id]], domain)
        self.assertTrue(line.env["product.product"].search_count(domain + [("id", "=", product.id)]))
        return domain

    def confirm_item(self, document, product):
        with self.assertRaisesRegex(ValidationError, "没有生成采购订单的权限"), self.env.cr.savepoint():
            document.with_user(self.actors["purchase_user"]).action_create_purchase_order()
        action = document.action_create_purchase_order()
        line = document.line_ids.browse(action["res_id"])
        self.assertIn(line, document.line_ids)
        key = line._name.replace(".", "_") + "_item"
        native = self.env.ref("smart_construction_core.action_" + key)
        view = self.env.ref("smart_construction_core.view_" + key)
        self.assertEqual(action["id"], native.id)
        self.assertEqual(action["xml_id"], "smart_construction_core.action_" + key)
        self.assertEqual(action["views"], [(view.id, "form")])
        self.assertEqual(action["target"], "new")
        self.assertEqual(action["entry_intent"], "handling")
        self.assertEqual(view.model, line._name)
        self.assertEqual(native.groups_id, self.env.ref("smart_construction_core.group_sc_cap_purchase_manager")
                         | self.env.ref("smart_construction_core.group_sc_cap_material_manager"))
        self.assertEqual(action["res_model"], line._name)
        self.assertEqual(action["res_id"], line.id)
        self._check_purchase_item_candidates(line, document, view, product)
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
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            document.with_context(allowed_company_ids=[foreign.id]).action_create_purchase_order()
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
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from odoo.addons.smart_core.core.http_result_policy import normalize_result_shape
        from odoo.addons.smart_core.core.native_action_search_view import native_search_items
        from odoo.addons.smart_core.core.relation_action_authority import _relation_fields
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import native_relation_scene_key
        from .test_scenario_direct_entry_initialization import TestScenarioDirectInitialization

        TestScenarioDirectInitialization._ensure_published_scenario_fixture(self)
        product = self.prepare_item("DN40")
        plan = self.plan([{"material_name": "外购管材", "spec": "DN40", "uom_id": self.unit.id, "quantity": 12}])
        plan.date_plan = self.demand_date()
        plan.action_submit()
        wizard = self.as_role("material.plan.to.rfq.wizard").with_context(
            active_model=plan._name, active_ids=plan.ids,
        ).create({"partner_id": self.vendor.id})
        rfq = self.as_role("sc.material.rfq", "purchase_manager").search(wizard.action_generate_rfq()["domain"])
        rfq.ensure_one()
        rfq.line_ids.write({"unit_price": 21, "selected": True, "quote_status": "quoted"})
        rfq.action_submit()
        rfq.action_select()
        action = rfq.action_create_purchase_order()
        view_id, _view_type = action["views"][0]
        api = ApiDataHandler(rfq.env)
        params = {
            "model": action["res_model"], "action_id": action["id"], "menu_id": 0,
            "scene_key": native_relation_scene_key(rfq.env, action["id"], 0),
            "record_id": action["res_id"], "view_id": view_id,
            "op": "action_open", "render_profile": "readonly", "delivery_profile": "full",
            "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        form = api.execute_intent("ui.contract.v2", payload={"params": params})
        self.assertTrue(form.ok, form.error)

        # The button's authorized auxiliary action can be opened without a
        # menu. Supplying an inaccessible alias does not carry that authority.
        native = MenuFactService(rfq.env)
        self.assertTrue(native.entry_access(action_id=action["id"])["allowed"])
        original_lines = rfq.line_ids.read(["product_id", "unit_price", "selected", "quote_status"])
        action_record = self.env["ir.actions.act_window"].browse(action["id"])
        company_configuration = self.env.ref("smart_construction_core.menu_sc_business_config_center")
        with self.env.cr.savepoint() as fixture:
            alias = self.env["ir.ui.menu"].create({
                "name": "RFQ auxiliary menu binding test",
                "parent_id": company_configuration.id,
                "action": f"ir.actions.act_window,{action_record.id}",
                "groups_id": [(6, 0, action_record.groups_id.ids)],
            })
            blocked = native.entry_access(menu_id=alias.id, action_id=action["id"])
            self.assertEqual(blocked["reason_code"], "NATIVE_MENU_NOT_VISIBLE", blocked)
            self.assertFalse(blocked["allowed"], blocked)
            for scene_key in (params["scene_key"], native_relation_scene_key(rfq.env, action["id"], alias.id)):
                with self.subTest(scene_key=scene_key):
                    refused = api.execute_intent("ui.contract.v2", payload={"params": {
                        **params, "menu_id": alias.id, "scene_key": scene_key,
                    }})
                    self.assertFalse(refused.ok, refused.data)
                    self.assertIn(refused.code, (403, 409), refused.error)
            replay = api.execute_intent("ui.contract.v2", payload={"params": params})
            self.assertTrue(replay.ok, replay.error)
            self.assertEqual(replay.data["sceneEnvelope"]["nativeTarget"]["menuId"], 0)
            self.assertEqual(replay.data["sceneEnvelope"]["nativeTarget"]["actionId"], action["id"])
            rfq.line_ids.invalidate_recordset()
            self.assertEqual(rfq.line_ids.read(["product_id", "unit_price", "selected", "quote_status"]), original_lines)
            fixture.rollback()
        _logger.info("RFQ_AUXILIARY_AND_FORGED_MENU_AUTHORITY=PASS")
        scene = form.data["sceneEnvelope"]
        self.assertEqual(scene["identity"]["sourceAuthority"], "scene_shell_final_contract_projection")
        self.assertEqual(scene["nativeTarget"]["actionId"], action["id"])
        self.assertEqual(scene["nativeTarget"]["menuId"], 0)
        self.assertEqual(scene["nativeTarget"]["viewType"], "")
        self.assertEqual(form.data["pageInfo"]["viewType"], "form")
        slot, = [node for node in _relation_fields(form.data) if node.get("name") == "product_id"]
        info = slot["fieldInfo"]
        relation = info.get("relation_entry") or info["relationEntry"]
        search = relation["search_dialog"]["execution"]
        self.assertTrue(search["available"], search)
        self.assertEqual(search["source"]["entry"], {"kind": "action", "action_id": action["id"], "menu_id": 0})
        self.assertEqual(search["source"]["view_id"], view_id)
        product_search = product.with_env(rfq.env).get_view(view_id=search["view_id"], view_type="search")
        native_filters = {
            node.get("name"): occurrence
            for node, occurrence, _ in native_search_items(etree.fromstring(product_search["arch"]), lambda _node: False)
            if node.tag == "filter"
        }
        available = {row["id"] for row in search["filters"] if row.get("available")}
        for name, expected_ids in (("filter_to_purchase", product.ids), ("services", [])):
            with self.subTest(native_filter=name):
                filter_id = native_filters[name]
                self.assertIn(filter_id, available)
                lookup = api.execute_intent("api.data", payload={"params": {
                    "model": "product.product", "op": "list", "fields": ["id", "name"],
                    "search_term": product.name,
                    "relation_search": {
                        "source": search["source"], "view_token": search["view_token"],
                        "filters": [{"id": filter_id}],
                    },
                }})
                response = normalize_result_shape(lookup)
                self.assertTrue(response["ok"], response.get("error"))
                actual_ids = [row["id"] for row in response["data"]["records"]]
                self.assertEqual(actual_ids, expected_ids)
                _logger.info("ITEM1460 auxiliary_rfq_native_filter name=%s result_count=%s", name, len(actual_ids))
        _logger.info("ITEM1460 auxiliary_rfq_form_advanced_search action=%s form=%s source=%s",
                     action["id"], view_id, action["res_id"])
        self.confirm_item(rfq, product)
        order = self.reopen("purchase.order", rfq.action_create_purchase_order()["res_id"], "purchase_manager")
        self.assertEqual(order.order_line.plan_line_id, plan.line_ids)
        self.assertEqual(order.order_line.product_id, product)
        self.assertAlmostEqual(order.order_line.price_unit, 21)
        self.assertEqual(order.order_line.date_planned.date(), order.date_order.date() + timedelta(days=7))

    def test_partial_receipt(self):
        self.complete_warehouse_receipt(self.prepare_receipt(catalog=True))

    def test_first_demand_receipt(self):
        self.complete_warehouse_receipt(self.prepare_receipt(catalog=False))

    def prepare_receipt(self, catalog):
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
            plan.date_plan = self.demand_date()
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
        with self.assertRaisesRegex(ValidationError, "实际到场"), self.env.cr.savepoint():
            acceptance.action_submit()
        self.assertEqual(acceptance.state, "draft")
        for line in acceptance.line_ids:
            source = line.purchase_order_line_id
            self.assertEqual(line.product_id, source.product_id)
            self.assertEqual(line.planned_qty, source.product_qty)
            self.assertEqual((line.received_qty, line.accepted_qty, line.result), (0, 0, False))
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
        return acceptance

    def prepare_inbound(self, acceptance, route, **values):
        inbound = self.as_role("sc.material.inbound").create({
            "acceptance_id": acceptance.id, "receipt_route": route, **values,
        })
        inbound.action_load_acceptance_lines()
        inbound.action_submit()
        return inbound.with_user(self.actors["material_manager"])

    def validate_native_receipt(self, picking):
        action = picking.button_validate()
        if isinstance(action, dict) and action.get("res_model") == "stock.backorder.confirmation":
            wizard = picking.env[action["res_model"]].with_context(action["context"]).create({})
            wizard.process()
        self.assertEqual(picking.state, "done")

    def complete_warehouse_receipt(self, acceptance):
        inbound = self.prepare_inbound(acceptance, "warehouse")
        self.assertEqual(len(inbound.line_ids), 1)
        accepted = acceptance.line_ids.filtered(lambda line: line.result == "partial")
        self.assertEqual(inbound.line_ids.acceptance_line_id, accepted)
        self.assertEqual(inbound.line_ids.product_id, accepted.product_id)
        self.assertEqual(inbound.line_ids.qty, 60)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            inbound.action_receive()
        action = inbound.action_open_purchase_receipt()
        picking = inbound.stock_picking_id
        self.assertEqual(action["res_model"], "stock.picking")
        self.assertEqual(action["res_id"], picking.id)
        self.assertEqual(action["xml_id"], "smart_construction_core.action_sc_material_warehouse_receipt")
        self.assertEqual(action["views"], [(
            self.env.ref("smart_construction_core.view_sc_material_warehouse_receipt_form").id, "form",
        )])
        self.assertFalse(picking.env.su)
        view = picking.get_view(view_id=action["views"][0][0], view_type="form")
        arch = etree.fromstring(view["arch"])
        for relation in ("move_ids", "move_line_ids"):
            tree, = arch.xpath(f".//field[@name='{relation}']/tree")
            self.assertTrue(tree.xpath("./field[@name='product_id']"))
            for dependency in ("company_id", "product_uom_category_id"):
                node, = tree.xpath(f"./field[@name='{dependency}']")
                self.assertIn(node.get("column_invisible"), ("1", "True"))
        self.assertEqual(picking.action_sc_return_to_material_inbound()["res_id"], inbound.id)
        with self.assertRaisesRegex(ValidationError, "没有"), self.env.cr.savepoint():
            picking.with_user(self.actors["material_user"]).action_sc_validate_material_receipt()
        # Closing the warehouse action leaves the inbound approved and reopens
        # the same picking without rewriting or receiving the accepted units.
        self.assertEqual(inbound.state, "approved")
        self.assertEqual(inbound.action_open_purchase_receipt()["res_id"], picking.id)
        rejected = acceptance.line_ids - accepted
        rejected_move = picking.move_ids.filtered(lambda move: move.purchase_line_id == rejected.purchase_order_line_id)
        self.assertEqual(rejected_move.quantity, 0)
        accepted_move = picking.move_ids - rejected_move
        # Even an otherwise matching native receipt cannot substitute another
        # product on its linked purchase line.
        mismatched = picking.new({
            "partner_id": picking.partner_id.id, "company_id": picking.company_id.id,
            "picking_type_id": picking.picking_type_id.id, "location_id": picking.location_id.id,
            "location_dest_id": picking.location_dest_id.id,
            "move_ids": [(0, 0, {
                "product_id": rejected.product_id.id, "product_uom": accepted_move.product_uom.id,
                "purchase_line_id": accepted.purchase_order_line_id.id,
                "project_id": inbound.project_id.id, "location_dest_id": picking.location_dest_id.id,
            })],
        })
        self.assertFalse(inbound._native_receipt_moves(mismatched))
        mismatched.move_ids.product_id = accepted.product_id
        self.assertEqual(inbound._native_receipt_moves(mismatched), mismatched.move_ids)
        with self.assertRaisesRegex(ValidationError, "累计实收"), self.env.cr.savepoint():
            self.prepare_inbound(acceptance, "project").action_receive()
        line = picking.env["stock.move.line"].new({"picking_id": picking.id, "move_id": accepted_move.id})
        line._onchange_sc_material_receipt_move()
        self.assertEqual(line.product_id, accepted.product_id)
        partial = picking.with_context(skip_backorder=True).action_sc_validate_material_receipt()
        self.assertEqual(partial["xml_id"], "smart_construction_core.action_sc_material_backorder")
        wizard = picking.env["stock.backorder.confirmation"].browse(partial["res_id"])
        self.assertEqual(wizard.pick_ids, picking)
        self.assertEqual(wizard.action_sc_return_to_material_warehouse_receipt()["res_id"], picking.id)
        returned = wizard.with_context(button_validate_picking_ids=[]).action_sc_finish_material_backorder()
        self.assertEqual(returned["xml_id"], "smart_construction_core.action_sc_material_inbound_handling")
        self.assertEqual(returned["res_id"], inbound.id)
        self.assertEqual(picking.state, "done")
        # The native receipt is done while the industry inbound is still approved.
        with self.assertRaisesRegex(ValidationError, "累计实收"), self.env.cr.savepoint():
            self.prepare_inbound(acceptance, "project").action_receive()
        inbound.action_receive()
        inbound = self.reopen("sc.material.inbound", inbound.id, "material_user")
        self.assertEqual(inbound.state, "received")
        self.assertEqual(inbound.line_ids.qty, 60)
        self.assertEqual(inbound.stock_picking_id, picking)
        self.assertEqual(inbound.dest_location_id, picking.location_dest_id)
        return inbound

    def prepare_partial_acceptance(self, order, purchase_line, qty):
        form = Form(
            self.as_role("sc.material.acceptance"),
            view="smart_construction_core.view_sc_material_acceptance_form",
        )
        form.purchase_order_id = order
        self.assertEqual(len(form.line_ids), 2)
        for index in reversed(range(len(form.line_ids))):
            with form.line_ids.edit(index) as arrival:
                arrived = arrival.purchase_order_line_id == purchase_line
                if arrived:
                    self.assertEqual(arrival.planned_qty, purchase_line.product_qty)
                    self.assertEqual((arrival.received_qty, arrival.accepted_qty), (0, 0))
                    self.assertFalse(arrival.result)
                    arrival.result = "accepted"
                    arrival.received_qty = qty
                    arrival.accepted_qty = qty
            if not arrived:
                form.line_ids.remove(index)
        delivery = form.save()
        self.assertEqual(delivery.line_ids.purchase_order_line_id, purchase_line)
        self.assertEqual(delivery.line_ids.product_id, purchase_line.product_id)
        return delivery

    def test_mixed_receipt_authority(self):
        acceptance = self.prepare_receipt(catalog=False)
        order = acceptance.purchase_order_id
        accepted = acceptance.line_ids.filtered(lambda line: line.result == "partial")
        inbound = self.complete_warehouse_receipt(acceptance)
        picking = inbound.stock_picking_id

        def physical_stock():
            quants = self.as_role("stock.quant").search([
                ("product_id", "in", order.order_line.product_id.ids),
                ("location_id", "=", picking.location_dest_id.id),
            ])
            return {
                item.id: sum(quants.filtered(lambda quant: quant.product_id == item).mapped("quantity"))
                for item in order.order_line.product_id
            }

        def eligible_stock():
            buckets, _ = picking.env["stock.quant"]._sc_project_material_buckets(
                accepted.project_id, picking.location_dest_id, order.order_line.product_id.ids,
            )
            return {bucket[0]: quantity for bucket, quantity in buckets.items()}

        expected_stock = dict.fromkeys(order.order_line.product_id.ids, 0)
        expected_stock[accepted.product_id.id] = 60
        self.assertEqual(physical_stock(), expected_stock)
        self.assertEqual(eligible_stock(), {accepted.product_id.id: 60})
        self.assertEqual(accepted.purchase_order_line_id.qty_received, 60)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.prepare_inbound(acceptance, "warehouse").action_receive()
        self.assertEqual(physical_stock(), expected_stock)

        # A separate all-rejected delivery may be recorded, but has no receivable quantity.
        with self.env.cr.savepoint() as fixture:
            denied = self.prepare_partial_acceptance(order, accepted.purchase_order_line_id, 20)
            denied.line_ids.write({"accepted_qty": 0, "rejected_qty": 20, "result": "rejected"})
            denied.action_submit()
            denied.with_user(self.actors["material_manager"]).action_accept()
            denied_inbound = self.as_role("sc.material.inbound").create({
                "acceptance_id": denied.id, "receipt_route": "project",
            })
            denied_inbound.action_load_acceptance_lines()
            self.assertFalse(denied_inbound.line_ids)
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                denied_inbound.action_submit()
            self.assertEqual(physical_stock(), expected_stock)
            fixture.rollback()

        delivery = self.prepare_partial_acceptance(order, accepted.purchase_order_line_id, 20)
        self.assertEqual((accepted.received_qty, accepted.accepted_qty, accepted.rejected_qty), (80, 60, 20))
        self.assertEqual((delivery.line_ids.received_qty, delivery.line_ids.accepted_qty), (20, 20))
        rejected = acceptance.line_ids - accepted
        with self.assertRaisesRegex(ValidationError, "明细品项必须与来源"), self.env.cr.savepoint():
            self.as_role("sc.material.acceptance").create({
                "purchase_order_id": order.id,
                "line_ids": [(0, 0, {
                    "purchase_order_line_id": accepted.purchase_order_line_id.id,
                    "product_id": rejected.product_id.id,
                })],
            })
        delivery.action_submit()
        delivery.with_user(self.actors["material_manager"]).action_accept()
        inbound_model = self.as_role("sc.material.inbound")
        defaults = inbound_model.default_get(["receipt_route", "warehouse_id", "dest_location_id"])
        self.assertEqual(defaults["receipt_route"], "warehouse")
        self.assertFalse(defaults.get("warehouse_id"))
        self.assertFalse(defaults.get("dest_location_id"))
        inbound_form = Form(
            inbound_model,
            view="smart_construction_core.view_sc_material_inbound_form",
        )
        inbound_form.receipt_route = "project"
        inbound_form.acceptance_id = delivery
        project_receipt = inbound_form.save()
        project_receipt.invalidate_recordset()
        self.assertEqual(project_receipt.receipt_route, "project")
        self.assertFalse(project_receipt.warehouse_id)
        self.assertFalse(project_receipt.dest_location_id)
        self.assertEqual(project_receipt.line_ids.product_id, accepted.product_id)
        self.assertEqual(project_receipt.line_ids.acceptance_line_id, delivery.line_ids)
        project_receipt.action_submit()
        project_receipt = project_receipt.with_user(self.actors["material_manager"])
        with self.assertRaisesRegex(ValidationError, "没有"), self.env.cr.savepoint():
            project_receipt.with_user(self.actors["material_user"]).action_receive()
        project_receipt.action_receive()
        self.assertEqual(project_receipt.state, "received")
        self.assertEqual(project_receipt.line_ids.qty, 20)
        self.assertFalse(project_receipt.warehouse_id)
        self.assertFalse(project_receipt.dest_location_id)
        self.assertFalse(project_receipt.stock_picking_id)
        self.assertEqual(eligible_stock(), {accepted.product_id.id: 60})
        self.assertEqual(physical_stock(), expected_stock)
        self.assertEqual(accepted.purchase_order_line_id.qty_received, 60)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.prepare_inbound(delivery, "project").action_receive()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            project_receipt.line_ids.qty = 21
        self.assertEqual(project_receipt.line_ids.qty, 20)

        # The outstanding native purchase quantity cannot be received again
        # when part of it is already confirmed as a direct project delivery.
        remaining = self.as_role("stock.picking", "material_manager").browse(
            (order.picking_ids - picking).filtered(lambda item: item.state in ("assigned", "confirmed")).id
        )
        self.assertTrue(remaining)
        with self.assertRaisesRegex(ValidationError, "仅可办理"), self.env.cr.savepoint():
            remaining.action_sc_validate_material_receipt()
        remaining.move_ids.filtered(lambda move: move.purchase_line_id == accepted.purchase_order_line_id).write({"quantity": 40})
        rejected_move = remaining.move_ids.filtered(lambda move: move.purchase_line_id != accepted.purchase_order_line_id)
        rejected_move.quantity = 0
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.validate_native_receipt(remaining)
        self.assertEqual(accepted.purchase_order_line_id.qty_received, 60)
        self.assertEqual(physical_stock(), expected_stock)

        # Validate another legitimate partial receipt with the same documented
        # warehouse role, now with no personal address. Only the native
        # stock-move internal note may use the configured technical sender.
        warehouse_user = self.actors["material_manager"]
        warehouse_user.email = False
        configured_sender = "stock-note@example.invalid"
        self.env["ir.config_parameter"].set_param("mail.default.from", configured_sender)
        self.assertFalse(remaining.env.user.partner_id.email)
        previous_messages = remaining.message_ids
        queue = self.env["mail.mail"]
        related_mail = [("model", "=", "stock.picking"), ("res_id", "=", remaining.id)]
        outbox_size = queue.search_count(related_mail)
        remaining.move_ids.filtered(lambda move: move.purchase_line_id == accepted.purchase_order_line_id).write({
            "quantity": 20,
        })
        self.validate_native_receipt(remaining)
        from_native_note = (remaining.message_ids - previous_messages).filtered(
            lambda message: message.subtype_id == self.env.ref("mail.mt_note")
            and message.author_id == warehouse_user.partner_id
        )
        self.assertTrue(from_native_note)
        self.assertEqual(set(from_native_note.mapped("email_from")), {configured_sender})
        self.assertFalse(warehouse_user.email)
        self.assertEqual(queue.search_count(related_mail), outbox_size)
        self.assertTrue(remaining.backorder_ids)
        self.assertFalse(eligible_stock(), "done is not the same as accepted into project warehouse stock")
        expected_stock[accepted.product_id.id] = 80
        self.assertEqual(physical_stock(), expected_stock)
        self.assertEqual(accepted.purchase_order_line_id.qty_received, 80)

        # A separately completed, uniquely matching native receipt is attached
        # to the industry acceptance without applying its movement a second time.
        final_delivery = self.prepare_partial_acceptance(order, accepted.purchase_order_line_id, 20)
        final_delivery.action_submit()
        final_delivery.with_user(warehouse_user).action_accept()
        final_inbound = self.prepare_inbound(final_delivery, "warehouse")
        final_inbound.action_receive()
        self.assertEqual(final_inbound.stock_picking_id, remaining)
        self.assertEqual(eligible_stock(), {accepted.product_id.id: 80})
        self.assertEqual(physical_stock(), expected_stock)


@tagged("post_install", "-at_install")
class TestPurchaseReceiptConcurrency(TransactionCase):
    def test_material_receipt_competing_confirmations(self):
        registry = Registry(self.env.cr.dbname)
        with registry.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '5s'")
            env = api.Environment(cursor, SUPERUSER_ID, {})
            company = env["res.company"].create({"name": "Material receipt #1462 transaction fixture"})
            BusinessTransactionCase.register_business_company(company)
            env = env(context=dict(env.context, allowed_company_ids=company.ids))
            manager = env["res.users"].with_context(no_reset_password=True).create({
                "name": "Receipt transaction fixture",
                "login": "receipt_1462_transaction_fixture_" + str(company.id),
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, (env.ref("base.group_user") | env.ref(
                    "smart_construction_core.group_sc_cap_material_manager"
                )).ids)],
            })
            project = env["project.project"].create({
                "name": "Receipt transaction project", "company_id": company.id, "user_id": manager.id,
            })
            vendor = env["res.partner"].create({"name": "Receipt transaction supplier", "supplier_rank": 1})
            product = env["product.product"].create({
                "name": "DN20 receipt transaction fixture", "type": "product", "company_id": company.id,
            })
            order = env["purchase.order"].create({
                "partner_id": vendor.id, "project_id": project.id, "company_id": company.id,
                "order_line": [(0, 0, {
                    "product_id": product.id, "product_qty": 100, "product_uom": product.uom_po_id.id,
                    "price_unit": 17, "date_planned": Date.today(),
                })],
            })
            acceptance = env["sc.material.acceptance"].with_user(manager).create({"purchase_order_id": order.id})
            acceptance.line_ids.write({"received_qty": 60, "accepted_qty": 60, "result": "accepted"})
            acceptance.action_submit()
            acceptance.action_accept()
            inbound_model = env["sc.material.inbound"].with_user(manager)
            inbound_ids = []
            for route in ("warehouse", "project"):
                inbound = inbound_model.create({"acceptance_id": acceptance.id, "receipt_route": route})
                inbound.action_load_acceptance_lines()
                inbound.action_submit()
                inbound_ids.append(inbound.id)
            with self.assertRaisesRegex(ValidationError, "采购订单须已确认"), cursor.savepoint():
                inbound.action_receive()
            order.button_confirm()
            company_id, manager_id = company.id, manager.id
            cursor.commit()

        context = {"allowed_company_ids": [company_id]}
        with registry.cursor() as stale_cursor:
            stale_env = api.Environment(stale_cursor, manager_id, context)
            stale = stale_env["sc.material.inbound"].browse(inbound_ids[1])
            self.assertEqual(stale.state, "approved")  # Start transaction snapshot before the winner.
            with registry.cursor() as winner_cursor:
                winner_env = api.Environment(winner_cursor, manager_id, context)
                winner = winner_env["sc.material.inbound"].browse(inbound_ids[0])
                action = winner.action_open_purchase_receipt()
                self.assertEqual(action["res_id"], winner.stock_picking_id.id)
                winner_cursor.commit()
            with self.assertRaises(SerializationFailure):
                stale.action_receive()
            stale_cursor.rollback()

        with registry.cursor() as retry_cursor:
            retry_env = api.Environment(retry_cursor, manager_id, context)
            winner, retry = retry_env["sc.material.inbound"].browse(inbound_ids)
            with self.assertRaisesRegex(ValidationError, "累计实收"), retry_cursor.savepoint():
                retry.action_receive()
            self.assertEqual((winner.state, retry.state), ("approved", "approved"))
            self.assertEqual(winner.line_ids.qty, 60)
            self.assertIn(winner.stock_picking_id.state, ("assigned", "confirmed", "partially_available"))
            self.assertFalse(retry.stock_picking_id)
            winner.stock_picking_id.action_cancel()
            winner.action_cancel()
            retry.action_receive()
            self.assertEqual((winner.state, retry.state), ("cancel", "received"))
            self.assertFalse(winner.stock_picking_id)
            self.assertFalse(retry.stock_picking_id)
            self.assertEqual(retry.line_ids.qty, 60)
