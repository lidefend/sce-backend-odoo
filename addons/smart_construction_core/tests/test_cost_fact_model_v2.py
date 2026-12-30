# -*- coding: utf-8 -*-
import json
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import tagged
from .business_case import BusinessTransactionCase
from .material_stock_fixtures import protected_material_storage, receive_project_material
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install", "sc_gate", "cost_fact_v2")
class TestCostFactModelV2(BusinessTransactionCase):
    def setUp(self):
        super().setUp()
        self.project = self.env["project.project"].create(
            {"name": "成本事实 V2 项目", "company_id": self.env.company.id}
        )
        self.other_project = self.env["project.project"].create(
            {"name": "其他成本项目", "company_id": self.env.company.id}
        )
        self.wbs = self.env["construction.work.breakdown"].create(
            {"name": "主体结构", "code": "CFV2-WBS", "project_id": self.project.id}
        )
        self.other_wbs = self.env["construction.work.breakdown"].create(
            {"name": "其他结构", "code": "CFV2-OTHER", "project_id": self.other_project.id}
        )
        self.cost_code = self.env["project.cost.code"].create(
            {"name": "成本事实测试科目", "code": "CFV2", "type": "other"}
        )
        self.Ledger = self.env["project.cost.ledger"]

    def _foreign_currency(self):
        currency = self.env["res.currency"].search(
            [("id", "!=", self.project.company_id.currency_id.id)],
            order="id",
            limit=1,
        )
        self.assertTrue(currency, "test database must provide a non-company currency")
        if not currency.active:
            currency.active = True
        return currency

    def _generated_values(self, source_model="account.move.line", source_id=101, source_line_id=201):
        return {
            "project_id": self.project.id,
            "wbs_id": self.wbs.id,
            "cost_code_id": self.cost_code.id,
            "date": "2026-09-02",
            "source_amount": 125.0,
            "source_currency_id": self.project.company_id.currency_id.id,
            "source_model": source_model,
            "source_id": source_id,
            "source_line_id": source_line_id,
            "note": "受控生成成本事实",
        }

    def test_stage_policy_and_idempotent_service(self):
        mappings = (
            ("purchase.order.line", "commitment", "memorandum"),
            ("stock.move", "receipt_accrual", "memorandum"),
            ("sc.material.outbound", "consumption", "operational_actual"),
            ("sc.equipment.usage", "consumption", "operational_actual"),
            ("sc.material.settlement", "settlement", "memorandum"),
            ("sc.settlement.order", "settlement", "memorandum"),
            ("account.move.line", "accounting_actual", "financial_actual"),
        )
        values = [
            self._generated_values(model, 1000 + index, 2000 + index)
            for index, (model, _stage, _treatment) in enumerate(mappings)
        ]
        rows = self.Ledger._upsert_generated_cost_rows(values)
        self.assertEqual(len(rows), len(mappings))
        for model, stage, treatment in mappings:
            row = rows.filtered(lambda item: item.source_model == model)
            self.assertEqual(row.recognition_stage, stage)
            self.assertEqual(row.reporting_treatment, treatment)
            self.assertEqual(row.currency_id, self.project.company_id.currency_id)
            self.assertEqual(row.source_amount, 125.0)
            self.assertEqual(row.amount, 125.0)

        replay = self.Ledger._upsert_generated_cost_rows(values)
        self.assertEqual(set(replay.ids), set(rows.ids))
        self.assertEqual(
            self.Ledger.search_count([("source_id", "in", [value["source_id"] for value in values])]),
            len(mappings),
        )

    def test_approved_expense_settlement_creates_memorandum_cost_fact(self):
        partner = self.env["res.partner"].create({"name": "结算成本同步供应商"})
        category = self.env.ref(
            "smart_construction_core.dict_expense_contract_category_material"
        )
        tax = self.env["account.tax"].search(
            [("type_tax_use", "in", ("purchase", "none"))], limit=1
        )
        contract = self.env["construction.contract"].create(
            {
                "subject": "结算成本同步材料合同",
                "type": "in",
                "project_id": self.project.id,
                "company_id": self.project.company_id.id,
                "partner_id": partner.id,
                "expense_contract_category_id": category.id,
                "tax_id": tax.id if tax else False,
            }
        )
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "company_id": self.project.company_id.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_type": "out",
                "settlement_category_id": category.id,
                "title": "结算成本同步验收",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "钢材进度结算",
                            "contract_id": contract.id,
                            "qty": 2.0,
                            "price_unit": 50.0,
                        },
                    )
                ],
            }
        )
        settlement._write_lifecycle("approve")
        rows = self.Ledger.search(
            [
                ("source_model", "=", "sc.settlement.order"),
                ("source_id", "=", settlement.id),
            ]
        )
        self.assertEqual(len(rows), 1)
        row = rows
        self.assertEqual(row.amount, 100.0)
        self.assertEqual(row.cost_code_id.code, "MAT")
        self.assertEqual(row.recognition_stage, "settlement")
        self.assertEqual(row.reporting_treatment, "memorandum")
        self.assertEqual(row.cost_flow_label, "合同结算成本")
        self.assertEqual(row.source_line_id, settlement.line_ids.id)
        self.assertEqual(
            row.period_id.display_name,
            "%s · %s" % (self.project.display_name, row.period),
        )

        self.assertTrue(settlement.action_sync_cost_ledger())
        self.assertEqual(len(rows), 1)

        settlement._write_lifecycle("cancel")
        row.invalidate_recordset()
        self.assertEqual(row.recognition_state, "withdrawn")
        with self.assertRaisesRegex(UserError, "已批准或已完成"):
            settlement.action_sync_cost_ledger()

    def test_income_settlement_does_not_create_cost_fact(self):
        partner = self.env["res.partner"].create({"name": "收入结算客户"})
        tax = self.env["account.tax"].search(
            [("type_tax_use", "in", ("sale", "none"))], limit=1
        )
        contract = self.env["construction.contract"].create(
            {
                "subject": "收入结算合同",
                "type": "out",
                "project_id": self.project.id,
                "company_id": self.project.company_id.id,
                "partner_id": partner.id,
                "tax_id": tax.id if tax else False,
            }
        )
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "company_id": self.project.company_id.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "settlement_type": "in",
                "title": "收入结算不进入成本",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "业主计量",
                            "contract_id": contract.id,
                            "qty": 1.0,
                            "price_unit": 200.0,
                        },
                    )
                ],
            }
        )
        settlement._write_lifecycle("approve")
        self.assertFalse(
            self.Ledger.search(
                [
                    ("source_model", "=", "sc.settlement.order"),
                    ("source_id", "=", settlement.id),
                ]
            )
        )

    def test_generated_identity_and_payload_are_guarded(self):
        values = self._generated_values()
        with self.assertRaises(AccessError):
            self.Ledger.create(values)
        with self.assertRaises(ValidationError):
            self.Ledger.create(
                {
                    "project_id": self.project.id,
                    "cost_code_id": self.cost_code.id,
                    "source_model": "account.move.line",
                }
            )

        row = self.Ledger._upsert_generated_cost_rows([values])
        with self.assertRaises(AccessError):
            row.write({"amount": 999})
        with self.assertRaises(AccessError):
            row.unlink()
        with self.assertRaises(AccessError):
            row.with_context(sc_cost_generated_service=True).write({"amount": 999})
        with self.assertRaises(AccessError):
            self.Ledger.with_context(sc_cost_generated_service=True).create(values)
        with self.assertRaises(AccessError):
            self.Ledger.with_user(self.env.ref("base.user_admin")).with_context(
                install_mode=True
            ).create(values)

        manual = self.Ledger.create(
            {
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
                "date": "2026-09-02",
                "amount": 10,
            }
        )
        with self.assertRaises(AccessError):
            manual.write(
                {
                    "source_model": "account.move.line",
                    "source_id": 101,
                    "source_line_id": 201,
                }
            )
        with self.assertRaises(AccessError):
            manual.write({"normalization_state": "legacy_unresolved_currency"})
        with self.assertRaises(AccessError):
            self.Ledger.create({
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
                "date": "2026-09-02",
                "amount": 10,
                "normalization_state": "legacy_unresolved_currency",
            })

    def test_project_period_wbs_and_currency_containment(self):
        with self.assertRaises(ValidationError):
            self.Ledger.create(
                {
                    "project_id": self.project.id,
                    "wbs_id": self.other_wbs.id,
                    "cost_code_id": self.cost_code.id,
                    "date": "2026-09-02",
                    "amount": 10,
                }
            )

        other_company = self.env["res.company"].create(
            {"name": "成本事实其他公司", "currency_id": self.env.company.currency_id.id}
        )
        other_company_project = self.env["project.project"].with_context(
            allowed_company_ids=[self.env.company.id, other_company.id]
        ).create({"name": "其他公司项目", "company_id": other_company.id})
        partner = self.env["res.partner"].create({"name": "跨公司供应商"})
        with self.assertRaises(UserError):
            self.env["purchase.order"].with_context(
                allowed_company_ids=[self.env.company.id, other_company.id]
            ).create(
                {
                    "partner_id": partner.id,
                    "company_id": self.env.company.id,
                    "project_id": other_company_project.id,
                }
            )
        period = self.env["project.cost.period"].create(
            {"project_id": self.project.id, "period": "2026-08"}
        )
        with self.assertRaises(ValidationError):
            self.Ledger.create(
                {
                    "project_id": self.project.id,
                    "period_id": period.id,
                    "cost_code_id": self.cost_code.id,
                    "date": "2026-09-02",
                    "amount": 10,
                }
            )
        other_period = self.env["project.cost.period"].create(
            {"project_id": self.other_project.id, "period": "2026-09"}
        )
        with self.assertRaises(ValidationError):
            self.Ledger.create(
                {
                    "project_id": self.project.id,
                    "period_id": other_period.id,
                    "cost_code_id": self.cost_code.id,
                    "date": "2026-09-02",
                    "amount": 10,
                }
            )

    def test_withdraw_preserves_source_identity_and_repost_reactivates(self):
        values = self._generated_values()
        row = self.Ledger._upsert_generated_cost_rows([values])
        self.Ledger._withdraw_generated_cost_rows(values["source_model"], [values["source_id"]])
        self.assertEqual(row.recognition_state, "withdrawn")
        replay = self.Ledger._upsert_generated_cost_rows([values])
        self.assertEqual(replay, row)
        self.assertEqual(replay.recognition_state, "active")

    def test_manual_adjustment_remains_explicit_actual(self):
        row = self.Ledger.create(
            {
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
                "date": "2026-09-02",
                "amount": 88,
            }
        )
        self.assertFalse(row.is_generated)
        self.assertEqual(row.recognition_stage, "manual_adjustment")
        self.assertEqual(row.reporting_treatment, "manual_actual")

    def test_cost_operator_can_edit_manual_but_never_generated_fact(self):
        user = self.env["res.users"].create(
            {
                "name": "成本事实经办",
                "login": "cost-fact-operator-v2",
                "company_id": self.env.company.id,
                "company_ids": [(6, 0, [self.env.company.id])],
                "groups_id": [(6, 0, [
                    self.env.ref("base.group_user").id,
                    self.env.ref("smart_construction_core.group_sc_cap_cost_user").id,
                ])],
            }
        )
        self.project.user_id = user
        operator_ledger = self.Ledger.with_user(user)
        manual = operator_ledger.create(
            {
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
                "date": "2026-09-02",
                "amount": 20,
            }
        )
        manual.write({"amount": 25})
        self.assertEqual(manual.amount, 25)
        with self.assertRaises(AccessError):
            manual.with_context(sc_cost_generated_service=True).write(
                {
                    "source_model": "account.move.line",
                    "source_id": 301,
                    "source_line_id": 401,
                }
            )
        generated = self.Ledger._upsert_generated_cost_rows(
            [self._generated_values(source_id=302, source_line_id=402)]
        )
        with self.assertRaises(AccessError):
            generated.with_user(user).with_context(sc_cost_generated_service=True).write(
                {"amount": 1}
            )
        with self.assertRaises(AccessError):
            generated.with_user(user).with_context(sc_cost_generated_service=True).unlink()

    def test_cost_role_matrix_and_source_navigation_acl(self):
        base_group = self.env.ref("base.group_user")
        reader = self.env["res.users"].create({
            "name": "成本事实只读",
            "login": "cost-fact-reader-v2",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, [self.env.company.id])],
            "groups_id": [(6, 0, [
                base_group.id,
                self.env.ref("smart_construction_core.group_sc_cap_cost_read").id,
            ])],
        })
        manager = self.env["res.users"].create({
            "name": "成本事实经理",
            "login": "cost-fact-manager-v2",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, [self.env.company.id])],
            "groups_id": [(6, 0, [
                base_group.id,
                self.env.ref("smart_construction_core.group_sc_cap_cost_manager").id,
                self.env.ref("purchase.group_purchase_user").id,
            ])],
        })
        self.project.user_id = manager
        self.project.message_subscribe(partner_ids=[reader.partner_id.id])
        manual = self.Ledger.create({
            "project_id": self.project.id,
            "cost_code_id": self.cost_code.id,
            "date": "2026-09-02",
            "amount": 10,
        })
        self.assertEqual(manual.with_user(reader).amount, 10)
        self.assertEqual(self.Ledger.with_user(reader).search([("id", "=", manual.id)]), manual)
        menu = self.env.ref("smart_construction_core.menu_sc_project_cost_ledger")
        data_center = self.env.ref("smart_construction_core.menu_sc_data_center")
        action = self.env.ref("smart_construction_core.action_project_cost_ledger")
        self.assertIn(
            self.env.ref("smart_construction_core.group_sc_cap_cost_read"),
            menu.groups_id,
        )
        self.assertEqual(menu.parent_id, data_center)
        visible_menu_ids = self.env["ir.ui.menu"].with_user(reader)._visible_menu_ids()
        current_menu = menu
        while current_menu:
            self.assertTrue(current_menu.active)
            self.assertIn(current_menu.id, visible_menu_ids)
            current_menu = current_menu.parent_id
        loaded_menus = self.env["ir.ui.menu"].with_user(reader).load_menus(False)
        self.assertTrue(
            menu.id in loaded_menus or str(menu.id) in loaded_menus,
            "the cost ledger must survive the real native web menu loader",
        )
        self.assertIn(
            self.env.ref("smart_construction_core.group_sc_cap_cost_read"),
            action.groups_id,
        )
        self.assertIn("tree", action.view_mode.split(","))
        self.assertIn("form", action.view_mode.split(","))
        self.assertTrue(self.Ledger.with_user(reader).get_view(view_type="tree")["arch"])
        self.assertTrue(self.Ledger.with_user(reader).get_view(view_type="form")["arch"])
        with self.assertRaises(AccessError):
            self.Ledger.with_user(reader).create({
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
                "date": "2026-09-02",
                "amount": 1,
            })
        manager_manual = self.Ledger.with_user(manager).create({
            "project_id": self.project.id,
            "cost_code_id": self.cost_code.id,
            "date": "2026-09-02",
            "amount": 20,
        })
        manager_manual.write({"amount": 21})
        manager_manual.unlink()

        partner = self.env["res.partner"].create({"name": "导航权限供应商"})
        product = self.env["product.product"].create({
            "name": "导航权限材料", "type": "consu", "purchase_line_warn": "no-message"
        })
        order = self.env["purchase.order"].create({
            "partner_id": partner.id,
            "project_id": self.project.id,
            "order_line": [(0, 0, {
                "name": "导航权限采购行",
                "product_id": product.id,
                "product_qty": 1,
                "product_uom": self.env.ref("uom.product_uom_unit").id,
                "price_unit": 10,
                "project_id": self.project.id,
                "cost_code_id": self.cost_code.id,
            })],
        })
        fact = order._create_cost_ledger_entries()
        with self.assertRaises(AccessError):
            fact.with_user(reader).action_open_source()
        self.assertEqual(
            fact.with_user(manager).action_open_source()["res_id"], order.order_line.id
        )

    def test_conflicting_automatic_sources_fail_closed(self):
        company = self.env.company
        previous = {
            field_name: company[field_name]
            for field_name in (
                "sc_cost_from_account_move",
                "sc_cost_from_purchase",
                "sc_cost_from_stock",
            )
        }
        try:
            with self.assertRaises(ValidationError):
                company.write(
                    {"sc_cost_from_account_move": True, "sc_cost_from_purchase": True}
                )
        finally:
            company.write(previous)

    def test_purchase_writer_creates_commitment_once(self):
        partner = self.env["res.partner"].create({"name": "成本采购供应商"})
        product = self.env["product.product"].create(
            {
                "name": "成本采购材料",
                "type": "consu",
                "purchase_line_warn": "no-message",
            }
        )
        order = self.env["purchase.order"].create(
            {
                "partner_id": partner.id,
                "project_id": self.project.id,
                "company_id": self.env.company.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "name": "成本采购材料",
                            "product_id": product.id,
                            "product_qty": 2,
                            "product_uom": product.uom_po_id.id,
                            "price_unit": 50,
                            "project_id": self.project.id,
                            "wbs_id": self.wbs.id,
                            "cost_code_id": self.cost_code.id,
                        },
                    )
                ],
            }
        )
        order._create_cost_ledger_entries()
        order._create_cost_ledger_entries()
        row = self.Ledger.search(
            [("source_model", "=", "purchase.order.line"), ("source_line_id", "=", order.order_line.id)]
        )
        self.assertEqual(len(row), 1)
        self.assertEqual(row.recognition_stage, "commitment")
        self.assertEqual(row.reporting_treatment, "memorandum")
        self.assertEqual(row.source_amount, 100)
        source_action = row.action_open_source()
        self.assertEqual(source_action["res_model"], "purchase.order.line")
        self.assertEqual(source_action["res_id"], order.order_line.id)
        order.button_cancel()
        self.assertEqual(row.recognition_state, "withdrawn")

    def test_purchase_writer_uses_each_order_company_authority(self):
        company_a = self.env.company
        company_b = self.env["res.company"].create(
            {"name": "成本来源业务公司", "currency_id": company_a.currency_id.id}
        )
        company_a.write({
            "sc_cost_from_account_move": True,
            "sc_cost_from_purchase": False,
            "sc_cost_from_stock": False,
        })
        company_b.write({
            "sc_cost_from_account_move": False,
            "sc_cost_from_purchase": True,
            "sc_cost_from_stock": False,
        })
        env = self.env(context={
            **self.env.context,
            "allowed_company_ids": [company_a.id, company_b.id],
        })
        project_b = env["project.project"].create(
            {"name": "成本来源公司 B 项目", "company_id": company_b.id}
        )
        partner = env["res.partner"].create({"name": "多公司成本供应商"})
        product = env["product.product"].create(
            {"name": "多公司成本材料", "type": "consu", "purchase_line_warn": "no-message"}
        )

        def make_order(project, company, suffix):
            return env["purchase.order"].create({
                "partner_id": partner.id,
                "project_id": project.id,
                "company_id": company.id,
                "order_line": [(0, 0, {
                    "name": "多公司成本材料 " + suffix,
                    "product_id": product.id,
                    "product_qty": 1,
                    "product_uom": product.uom_po_id.id,
                    "price_unit": 10,
                    "project_id": project.id,
                    "cost_code_id": self.cost_code.id,
                })],
            })

        order_a = make_order(self.project, company_a, "A")
        order_b = make_order(project_b, company_b, "B")
        rows = (order_a | order_b)._create_enabled_cost_ledger_entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.source_line_id, order_b.order_line.id)

    def test_native_project_material_warehouse_issue_return_and_cost(self):
        company = self.env.company
        central = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        site = self.env["stock.warehouse"].create({"name": "共享现场仓", "code": "S1496", "company_id": company.id})
        locations = {warehouse.id: protected_material_storage(self.env, warehouse) for warehouse in (central, site)}
        category = self.env["product.category"].create({
            "name": "原生标准成本验收", "property_cost_method": "standard",
            "property_valuation": "manual_periodic",
        })
        product = self.env["product.product"].create({
            "categ_id": category.id, "name": "无材料档案的原生仓储品项", "type": "product", "company_id": company.id,
            "standard_price": 15,
        })
        self.assertFalse(self.env["sc.material.catalog"].search_count([("product_id", "=", product.id)]))
        role = self.env.ref("smart_construction_core.group_sc_role_material_manager")
        manager = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "出库验收物资主管", "login": "material-stock-1496-manager",
            "company_id": company.id, "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, role.ids)],
        })
        manager.partner_id.email = "material-stock-1496-manager@example.invalid"
        outbound = self.env["sc.material.outbound"].with_user(manager)

        def document(kind, warehouse, qty, *, destination=None, origin=None, item=product, project=None):
            line = {"product_id": item.id, "product_uom_id": item.uom_id.id, "qty": qty}
            if origin:
                line["origin_issue_line_id"] = origin.line_ids.id
            return outbound.create({
                "outbound_type": kind, "project_id": (project or self.project).id,
                "warehouse_id": warehouse.id, "source_location_id": locations[warehouse.id].id,
                "dest_warehouse_id": destination.id if destination else False,
                "dest_location_id": locations[destination.id].id if destination else False,
                "line_ids": [(0, 0, line)],
            })

        def choices(project, warehouse):
            form = outbound.new({
                "outbound_type": "issue", "project_id": project.id, "warehouse_id": warehouse.id,
                "source_location_id": locations[warehouse.id].id,
            })
            return form.project_material_product_ids.ids

        incomplete = outbound.new({"outbound_type": "issue", "project_id": False, "warehouse_id": False})
        with self.assertRaisesRegex(ValidationError, "请先选择"):
            incomplete._sc_project_material_source([product.id], require_scope=True)

        inbound = receive_project_material(
            self.env, self.project, central, product, 60, warehouse_user=manager, location=locations[central.id],
        )
        receipt = inbound.stock_picking_id
        self.assertEqual((inbound.state, receipt.state), ("received", "done"))
        self.assertTrue(receipt.move_ids.purchase_line_id)
        self.assertEqual(company.currency_id.compare_amounts(
            sum(receipt.sudo().move_ids.stock_valuation_layer_ids.mapped("value")), 900,
        ), 0)
        self.assertIn(product.id, choices(self.project, central))
        self.assertNotIn(product.id, choices(self.other_project, central))
        with self.assertRaisesRegex(ValidationError, "本项目合格材料"), self.env.cr.savepoint():
            document("issue", central, 1, project=self.other_project)

        def ordinary_receipt(item, *, lot=None, location=None):
            location = location or central.lot_stock_id
            supplier_location = self.env.ref("stock.stock_location_suppliers")
            picking = self.env["stock.picking"].create({
                "company_id": company.id, "picking_type_id": central.in_type_id.id,
                "location_id": supplier_location.id, "location_dest_id": location.id,
                "move_ids": [(0, 0, {
                    "name": item.name, "product_id": item.id, "product_uom": item.uom_id.id,
                    "product_uom_qty": 1, "company_id": company.id,
                    "location_id": supplier_location.id, "location_dest_id": location.id,
                })],
            })
            picking.action_confirm()
            picking.move_ids.quantity = 1
            if lot:
                picking.move_ids.move_line_ids.lot_id = lot
            picking.move_ids.picked = True
            picking.button_validate()
            self.assertEqual(picking.state, "done")

        retail = self.env["product.product"].create({
            "name": "普通自有销售品", "type": "product", "company_id": company.id,
            "categ_id": category.id, "standard_price": 15, "sale_ok": True,
        })
        ordinary_receipt(retail)
        self.assertNotIn(retail.id, choices(self.project, central))
        with self.assertRaisesRegex(ValidationError, "本项目合格材料"), self.env.cr.savepoint():
            document("issue", central, 1, item=retail)
        with self.assertRaisesRegex(ValidationError, "缺少同项目实物来源"), self.env.cr.savepoint():
            ordinary_receipt(product, location=locations[central.id])

        def stocks():
            return tuple(self.env["stock.quant"]._get_available_quantity(product, locations[warehouse.id], strict=True)
                         for warehouse in (central, site))

        def project_costs():
            return self.Ledger.search([
                ("source_model", "=", "sc.material.outbound"), ("project_id", "=", self.project.id),
            ])

        self.assertEqual(stocks(), (60, 0))
        self.assertFalse(project_costs())
        transfer = document("transfer", central, 40, destination=site)
        transfer.action_submit()
        self.assertEqual(stocks(), (60, 0))
        transfer.action_issue()
        self.assertEqual(stocks(), (20, 40))
        self.assertIn(product.id, choices(self.project, site))
        self.assertTrue(transfer.stock_picking_id.move_ids.sc_project_material_verified)
        self.assertFalse(transfer.transfer_inbound_id)
        self.assertFalse(project_costs())
        original = document("issue", site, 30)
        original.action_submit()
        original.action_issue()
        self.assertEqual(stocks(), (20, 10))
        self.assertEqual(original.stock_picking_id.location_dest_id.sc_consumption_project_id, self.project)
        self.assertEqual(company.currency_id.compare_amounts(original.line_ids.amount, 450), 0)
        central_issue = document("issue", central, 5)
        central_issue.action_submit()
        central_issue.action_issue()
        self.assertEqual(stocks(), (15, 10))
        initial_picking = central_issue.stock_picking_id
        central_issue.action_issue()
        self.assertEqual(central_issue.stock_picking_id, initial_picking)
        self.assertEqual(stocks(), (15, 10))
        product.standard_price = 30
        returned = document("return", site, 5, origin=original)
        returned.action_submit()
        returned.action_issue()
        self.assertEqual(stocks(), (15, 15))
        self.assertEqual(returned.stock_picking_id.move_ids.origin_returned_move_id, original.stock_picking_id.move_ids)
        self.assertEqual(original.line_ids.returned_qty, 5)
        costs = project_costs()
        self.assertEqual(len(costs), 3)
        self.assertEqual(sum(costs.mapped("qty")), 30)
        self.assertEqual(company.currency_id.compare_amounts(sum(costs.mapped("source_amount")), 450), 0)
        self.assertEqual(company.currency_id.compare_amounts(returned.line_ids.amount, 75), 0)
        # Odoo standard-cost receipts use the effective standard price. The
        # project cost reversal above still uses the original issue cost.
        self.assertEqual(company.currency_id.compare_amounts(
            sum(returned.stock_picking_id.move_ids.stock_valuation_layer_ids.mapped("value")), 150,
        ), 0)
        self.assertEqual(set(costs.mapped("recognition_stage")), {"consumption"})

        surplus = document("transfer", site, 4, destination=central)
        surplus.action_submit()
        surplus.action_issue()
        self.assertEqual(stocks(), (19, 11))
        self.assertEqual(project_costs(), costs)
        self.assertFalse(surplus.transfer_inbound_id)

        def physical_stock():
            quants = self.env["stock.quant"].search([
                ("product_id", "=", product.id),
                ("location_id", "in", (locations[central.id] | locations[site.id]
                                       | original.stock_picking_id.location_dest_id).ids),
            ], order="id")
            return [(quant.id, quant.quantity, quant.reserved_quantity) for quant in quants]

        quant_before = physical_stock()

        def assert_issue_rolled_back(outbound_record):
            self.assertEqual(outbound_record.state, "approved")
            self.assertFalse(outbound_record.stock_picking_id)
            self.assertEqual(physical_stock(), quant_before)
            self.assertEqual(stocks(), (19, 11))
            self.assertEqual(project_costs(), costs)
            self.assertFalse(self.env["stock.picking"].search_count([
                ("company_id", "=", company.id), ("origin", "=", outbound_record.name),
            ]))
            self.assertFalse(self.env["stock.valuation.layer"].search_count([
                ("stock_move_id.sc_material_outbound_line_id.outbound_id", "=", outbound_record.id),
            ]))

        shortage = document("issue", site, 12)
        shortage.action_submit()
        with self.assertRaisesRegex(ValidationError, "可用库存不足"):
            shortage.action_issue()
        assert_issue_rolled_back(shortage)

        failed = document("issue", site, 1)
        failed.action_submit()
        with patch.object(type(self.env["stock.picking"]), "button_validate", return_value=True):
            with self.assertRaisesRegex(ValidationError, "未全部完成"):
                failed.action_issue()
        assert_issue_rolled_back(failed)

        def reject_cost_after_native_completion():
            picking = failed.stock_picking_id
            self.assertEqual(picking.state, "done")
            self.assertTrue(picking.sudo().move_ids.stock_valuation_layer_ids)
            self.assertEqual(stocks(), (19, 10))
            raise ValidationError("期间已关闭")

        with patch.object(type(outbound), "_sync_cost_ledger_after_issue", side_effect=reject_cost_after_native_completion):
            with self.assertRaisesRegex(ValidationError, "期间已关闭"):
                failed.action_issue()
        assert_issue_rolled_back(failed)

        native_moves = (transfer | original | central_issue | returned | surplus).stock_picking_id.move_ids
        self.assertFalse(self.Ledger.search_count([
            ("source_model", "=", "stock.move"), ("source_id", "in", native_moves.ids),
        ]))

        wrong_company = self.env["res.company"].create({"name": "异公司领用反例"})
        foreign_warehouse = self.env["stock.warehouse"].search([("company_id", "=", wrong_company.id)], limit=1)
        self.assertTrue(foreign_warehouse)
        foreign = self.env["sc.material.outbound"].create({
            "outbound_type": "transfer", "project_id": self.project.id, "warehouse_id": central.id,
            "source_location_id": locations[central.id].id, "dest_warehouse_id": foreign_warehouse.id,
            "line_ids": [(0, 0, {"product_id": product.id, "product_uom_id": product.uom_id.id, "qty": 1})],
        }).with_user(manager)
        foreign.action_submit()
        with self.assertRaises(AccessError):
            foreign.action_issue()
        self.assertEqual(foreign.state, "approved")
        self.assertFalse(foreign.stock_picking_id)
        self.assertEqual(stocks(), (19, 11))
        self.assertEqual(project_costs(), costs)

        tracked = self.env["product.product"].create({
            "name": "同商品不同来源批次", "type": "product", "company_id": company.id,
            "categ_id": category.id, "standard_price": 15, "tracking": "lot",
        })
        lot_model = self.env["stock.lot"]
        retail_lot, project_lot = lot_model.create([
            {"name": "自有商品批次", "product_id": tracked.id, "company_id": company.id},
            {"name": "工程验收批次", "product_id": tracked.id, "company_id": company.id},
        ])
        ordinary_receipt(tracked, lot=retail_lot)
        receive_project_material(
            self.env, self.project, central, tracked, 2, lot=project_lot, warehouse_user=manager,
            location=locations[central.id],
        )
        self.assertIn(tracked.id, choices(self.project, central))
        tracked_issue = document("issue", central, 1, item=tracked)
        tracked_issue.action_submit()
        tracked_issue.action_issue()
        self.assertEqual(tracked_issue.stock_picking_id.move_ids.move_line_ids.lot_id, project_lot)
        self.assertEqual(self.env["stock.quant"]._get_available_quantity(
            tracked, central.lot_stock_id, lot_id=retail_lot, strict=True,
        ), 1)


    def test_protected_material_inventory_count_uses_native_facts(self):
        company = self.env.company
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        location = protected_material_storage(self.env, warehouse)
        role = self.env.ref("smart_construction_core.group_sc_role_material_manager")
        manager = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "盘点验收物资主管", "login": "material-stock-count-1496-manager",
            "email": "material-stock-count@example.invalid",
            "company_id": company.id, "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, role.ids)],
        })
        storage_window = warehouse.with_user(manager).action_sc_material_locations()
        self.assertEqual(storage_window["id"], self.env.ref("stock.action_location_form").id)
        self.assertEqual(storage_window["res_model"], "stock.location")
        inventory_window = location.with_user(manager).action_sc_material_storage_inventory()
        self.assertEqual(inventory_window["id"], self.env.ref(
            "smart_construction_core.action_sc_material_storage_inventory",
        ).id)
        self.assertEqual(inventory_window["res_model"], "stock.quant")
        native_list = self.env.ref("stock.view_stock_quant_tree_simple")
        count_form = self.env.ref("smart_construction_core.view_sc_material_storage_count_form")
        self.assertEqual(inventory_window["views"], [(native_list.id, "tree"), (count_form.id, "form")])
        self.assertEqual(inventory_window["context"]["default_location_id"], location.id)
        self.assertTrue(inventory_window["context"]["inventory_mode"])
        self.assertTrue(inventory_window["context"]["sc_material_storage_count"])
        quant_arch = self.env["stock.quant"].with_user(manager).get_view(
            view_id=count_form.id, view_type="form",
        )["arch"]
        for declaration in (
            "sc_material_inventory_origin_id", "inventory_quantity_set", "action_set_inventory_quantity_zero",
            "action_clear_inventory_quantity", "default_inventory_adjustment_name",
        ):
            self.assertIn(declaration, quant_arch)
        self.assertNotIn("inventory_quantity_auto_apply", quant_arch)
        self.assertEqual(self.env.ref("stock.action_stock_inventory_adjustement_name").res_model,
                         "stock.inventory.adjustment.name")
        category = self.env["product.category"].create({
            "name": "工程盘点原生标准估值", "property_cost_method": "standard",
            "property_valuation": "manual_periodic",
        })
        product, unidentified = self.env["product.product"].create([
            {"name": name, "type": "product", "standard_price": 12, "categ_id": category.id,
             "company_id": company.id}
            for name in ("已验收盘点材料", "盘点中发现的无来源实物")
        ])
        inbound = receive_project_material(
            self.env, self.project, warehouse, product, 8, location=location, warehouse_user=manager,
        )
        origin = inbound.stock_picking_id.move_ids.move_line_ids
        quant_model = self.env["stock.quant"].with_user(manager).with_context(**inventory_window["context"])
        self.assertFalse(quant_model.env.su)
        quant = quant_model.search([("product_id", "=", product.id), ("location_id", "=", location.id)])
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService
        action_record = self.env["ir.actions.act_window"].browse(inventory_window["id"])
        count_contract = EditionReleaseSnapshotService._project_release_action_view(
            quant_model.env, action_record, "form", record_id=quant.id, render_profile="edit",
        )
        self.assertTrue(count_contract, "inventory count form has no native action V2 contract")
        count_wire = json.dumps(count_contract, default=str)
        self.assertIn('"inventory_quantity"', count_wire)
        self.assertIn('"action_set_inventory_quantity_zero"', count_wire)
        self.assertIn('"action_clear_inventory_quantity"', count_wire)

        def apply_reason(target, reason):
            wizard = quant_model.env["stock.inventory.adjustment.name"].create({
                "quant_ids": [(6, 0, target.ids)], "inventory_adjustment_name": reason,
            })
            wizard.action_apply()

        def apply_count(target, quantity, reason, basis=False):
            target.write({"inventory_quantity": quantity, "sc_material_inventory_origin_id": basis and basis.id})
            apply_reason(target, reason)
            self.assertEqual(target.quantity, quantity)
            self.assertFalse(target.sc_material_inventory_origin_id)

        apply_reason(quant, "未登记的盘点不应生效")
        self.assertEqual(quant.quantity, 8)
        self.assertFalse(quant.inventory_quantity_set)
        quant.write({"inventory_quantity": 7, "sc_material_inventory_origin_id": origin.id})
        self.assertEqual(quant.quantity, 8)
        self.assertTrue(quant.inventory_quantity_set)
        quant.action_clear_inventory_quantity()
        self.assertEqual(quant.quantity, 8)
        self.assertFalse(quant.inventory_quantity_set)
        self.assertFalse(quant.sc_material_inventory_origin_id)
        self.assertFalse(quant.user_id)
        with self.assertRaisesRegex(ValidationError, "已选的项目材料保护储位"), self.env.cr.savepoint():
            quant_model.with_context(_sc_material_count_scope=("client", warehouse.lot_stock_id.id, company.id)).create({
                "product_id": unidentified.id, "location_id": warehouse.lot_stock_id.id,
            })

        with self.assertRaisesRegex(ValidationError, "经过验证"), self.env.cr.savepoint():
            quant.with_context(inventory_mode=False).write({"quantity": 700})
        with self.assertRaisesRegex(ValidationError, "差异原因"), self.env.cr.savepoint():
            quant.write({"inventory_quantity": 7})
            quant.action_apply_inventory()

        apply_count(quant, 7, "雨淋损坏，仓管实查一件")
        apply_count(quant, 9, "现场复盘，多找到两件与原料相同实物", origin)
        moves = self.env["stock.move"].search([
            ("product_id", "=", product.id), ("is_inventory", "=", True), ("state", "=", "done"),
        ], order="id")
        self.assertEqual(moves.mapped("quantity"), [1, 2])
        self.assertEqual(moves.mapped("create_uid"), manager)
        self.assertEqual(moves[-1].sc_material_inventory_origin_id, origin)
        self.assertEqual(moves.stock_valuation_layer_ids.mapped("value"), [-12, 24])
        self.assertFalse(self.Ledger.search_count([
            ("source_model", "=", "sc.material.outbound"), ("project_id", "=", self.project.id),
        ]))

        with self.assertRaisesRegex(ValidationError, "盘点保存不会直接更改库存"), self.env.cr.savepoint():
            quant_model.create({"product_id": unidentified.id, "inventory_quantity_auto_apply": 2})
        unknown_quant = quant_model.create({"product_id": unidentified.id, "inventory_quantity": 2})
        self.assertEqual(unknown_quant.location_id, location)
        self.assertEqual(unknown_quant.quantity, 0)
        self.assertTrue(unknown_quant.inventory_quantity_set)
        apply_reason(unknown_quant, "盘点发现两件，暂未能确认工程来源")
        self.assertEqual(unknown_quant.quantity, 2)
        self.assertFalse(unknown_quant.inventory_quantity_set)
        unknown_quant.action_set_inventory_quantity_zero()
        self.assertTrue(unknown_quant.inventory_quantity_set)
        self.assertEqual(unknown_quant.inventory_quantity, 0)
        self.assertEqual(unknown_quant.quantity, 2)
        source = self.env["sc.material.outbound"].with_user(manager).new({
            "outbound_type": "issue", "project_id": self.project.id, "warehouse_id": warehouse.id,
            "source_location_id": location.id,
        })
        self.assertIn(product.id, source.project_material_product_ids.ids)
        self.assertNotIn(unidentified.id, source.project_material_product_ids.ids)
        self.assertEqual(sum(source._sc_project_material_source([product.id]).values()), 9)
        apply_reason(unknown_quant, "复盘确认该无来源品项实物为零")
        self.assertEqual(unknown_quant.quantity, 0)
        self.assertFalse(unknown_quant.inventory_quantity_set)

        issued = self.env["sc.material.outbound"].with_user(manager).create({
            "outbound_type": "issue", "project_id": self.project.id, "warehouse_id": warehouse.id,
            "source_location_id": location.id,
            "line_ids": [(0, 0, {"product_id": product.id, "product_uom_id": product.uom_id.id, "qty": 1})],
        })
        issued.action_submit()
        issued.action_issue()
        self.assertEqual((quant.quantity, issued.line_ids.amount), (8, 12))

    def test_project_material_return_creates_negative_operational_fact(self):
        product = self.env["product.product"].create(
            {
                "name": "成本事实退库材料",
                "type": "product",
                "standard_price": 15,
                "purchase_line_warn": "no-message",
            }
        )
        warehouse = self.env["stock.warehouse"].search(
            [("company_id", "=", self.env.company.id)], limit=1
        )
        location = protected_material_storage(self.env, warehouse)
        receive_project_material(self.env, self.project, warehouse, product, 5, location=location)
        issue = self.env["sc.material.outbound"].create(
            {
                "name": "CFV2-ISSUE",
                "outbound_type": "issue",
                "project_id": self.project.id,
                "warehouse_id": warehouse.id,
                "source_location_id": location.id,
                "currency_id": self.env.company.currency_id.id,
                "line_ids": [(0, 0, {
                    "product_id": product.id,
                    "product_uom_id": product.uom_id.id,
                    "qty": 5,
                })],
            }
        )
        issue.action_submit()
        issue.action_issue()
        self.assertEqual(issue.line_ids.amount, 75)
        product.standard_price = 90
        outbound = self.env["sc.material.outbound"].create(
            {
                "name": "CFV2-RETURN",
                "outbound_type": "return",
                "project_id": self.project.id,
                "warehouse_id": warehouse.id,
                "source_location_id": location.id,
                "currency_id": self.env.company.currency_id.id,
                "line_ids": [(0, 0, {
                    "product_id": product.id,
                    "product_uom_id": product.uom_id.id,
                    "qty": 3,
                    "origin_issue_line_id": issue.line_ids.id,
                })],
            }
        )
        native_return_line = self.env["sc.material.outbound.line"].new({
            "outbound_id": outbound.id,
            "origin_issue_line_id": issue.line_ids.id,
        })
        native_return_line._onchange_origin_issue_line_id()
        self.assertEqual(native_return_line.product_id, product)
        self.assertFalse(native_return_line.material_catalog_id)
        native_arch = self.env.ref(
            "smart_construction_core.view_sc_material_outbound_form"
        ).arch_db
        self.assertIn(
            'name="product_id" string="库存品项"',
            native_arch,
        )
        outbound.action_submit()
        outbound.action_issue()
        rows = self.Ledger.search([
            ("source_model", "=", "sc.material.outbound"),
            ("source_id", "=", outbound.id),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows.qty, -3)
        self.assertEqual(rows.source_amount, -45)
        self.assertEqual(outbound.stock_picking_id.move_ids.origin_returned_move_id, issue.stock_picking_id.move_ids)
        self.assertEqual(outbound.line_ids.amount, 45)
        self.assertEqual(rows.reporting_treatment, "operational_actual")
        self.assertEqual(issue.line_ids.returned_qty, 3)
        with self.assertRaises(UserError):
            issue.line_ids.write({"qty": 6})
        with self.assertRaises(UserError):
            outbound.line_ids.write({"origin_issue_line_id": False})
        with self.assertRaises(UserError):
            issue.write({"outbound_date": "2026-09-03"})
        with self.assertRaises(UserError):
            outbound.write({"state": "draft"})

        excessive = self.env["sc.material.outbound"].create(
            {
                "name": "CFV2-RETURN-EXCESS",
                "outbound_type": "return",
                "project_id": self.project.id,
                "warehouse_id": warehouse.id,
                "source_location_id": location.id,
                "currency_id": self.env.company.currency_id.id,
                "line_ids": [
                    (0, 0, {
                        "product_id": product.id,
                        "product_uom_id": product.uom_id.id,
                        "qty": 1.5,
                            "origin_issue_line_id": issue.line_ids.id,
                    }),
                    (0, 0, {
                        "product_id": product.id,
                        "product_uom_id": product.uom_id.id,
                        "qty": 1.5,
                            "origin_issue_line_id": issue.line_ids.id,
                    }),
                ],
            }
        )
        with self.assertRaises(ValidationError):
            excessive.action_submit()

    def test_confirmed_custom_cost_sources_are_immutable(self):
        product = self.env["product.product"].create(
            {"name": "终态事实材料", "type": "consu", "purchase_line_warn": "no-message"}
        )
        supplier = self.env["res.partner"].create({"name": "终态事实供应商"})
        settlement = self.env["sc.material.settlement"].create({
            "name": "CFV2-SETTLEMENT-LOCK",
            "project_id": self.project.id,
            "supplier_id": supplier.id,
            "currency_id": self.env.company.currency_id.id,
            "line_ids": [(0, 0, {
                "product_id": product.id,
                "product_uom_id": product.uom_id.id,
                "qty": 2,
                "unit_price": 30,
            })],
        })
        with self.assertRaises(UserError):
            settlement.write({"state": "confirmed"})
        settlement.action_submit()
        settlement.action_confirm()
        with self.assertRaises(UserError):
            settlement.write({"settlement_date": "2026-09-03"})
        with self.assertRaises(UserError):
            settlement.line_ids.write({"unit_price": 31})
        with self.assertRaises(UserError):
            settlement.write({"state": "draft"})

        usage_values = {
            "name": "CFV2-USAGE-LOCK",
            "project_id": self.project.id,
            "usage_date": "2026-09-02",
            "equipment_name": "塔吊",
            "usage_location": "一号楼",
            "operator_name": "测试操作员",
            "usage_qty": 1,
            "usage_hours": 2,
            "currency_id": self.env.company.currency_id.id,
            "price_unit": 50,
        }
        with self.assertRaises(UserError):
            self.env["sc.equipment.usage"].create({**usage_values, "state": "confirmed"})
        usage = self.env["sc.equipment.usage"].create(usage_values)
        usage.action_submit()
        usage.action_confirm()
        with self.assertRaises(UserError):
            usage.write({"usage_hours": 3})
        with self.assertRaises(UserError):
            usage.write({"state": "draft"})
        with self.assertRaises(UserError):
            usage.unlink()

    def test_generated_batch_has_bounded_query_growth(self):
        def values(count, offset):
            return [
                self._generated_values(
                    source_id=offset + index,
                    source_line_id=offset + 1000 + index,
                )
                for index in range(count)
            ]

        self.Ledger._upsert_generated_cost_rows(values(1, 10000))
        start = self.env.cr.sql_log_count
        self.Ledger._upsert_generated_cost_rows(values(10, 20000))
        ten_count = self.env.cr.sql_log_count - start
        start = self.env.cr.sql_log_count
        self.Ledger._upsert_generated_cost_rows(values(100, 30000))
        hundred_count = self.env.cr.sql_log_count - start
        self.assertLessEqual(hundred_count, ten_count + 8)

        ten = values(10, 40000)
        hundred = values(100, 50000)
        self.Ledger._upsert_generated_cost_rows(ten)
        self.Ledger._upsert_generated_cost_rows(hundred)
        corrected_ten = [{**item, "source_amount": 250.0} for item in ten]
        corrected_hundred = [{**item, "source_amount": 250.0} for item in hundred]
        start = self.env.cr.sql_log_count
        self.Ledger._upsert_generated_cost_rows(corrected_ten)
        ten_update_count = self.env.cr.sql_log_count - start
        start = self.env.cr.sql_log_count
        self.Ledger._upsert_generated_cost_rows(corrected_hundred)
        hundred_update_count = self.env.cr.sql_log_count - start
        self.assertLessEqual(hundred_update_count, ten_update_count + 12)

        start = self.env.cr.sql_log_count
        self.Ledger._withdraw_generated_cost_rows(
            "account.move.line", [item["source_id"] for item in ten]
        )
        ten_withdraw_count = self.env.cr.sql_log_count - start
        start = self.env.cr.sql_log_count
        self.Ledger._withdraw_generated_cost_rows(
            "account.move.line", [item["source_id"] for item in hundred]
        )
        hundred_withdraw_count = self.env.cr.sql_log_count - start
        self.assertLessEqual(hundred_withdraw_count, ten_withdraw_count + 8)
        start = self.env.cr.sql_log_count
        self.Ledger._upsert_generated_cost_rows(corrected_hundred)
        reactivate_count = self.env.cr.sql_log_count - start
        self.assertLessEqual(reactivate_count, hundred_update_count + 8)

    def test_account_writer_uses_signed_company_balance_and_draft_withdraws(self):
        expense = self.env["account.account"].create(
            {"name": "成本事实费用", "code": "CFV2EXP", "account_type": "expense"}
        )
        payable = self.env["account.account"].create(
            {"name": "成本事实应付", "code": "CFV2PAY", "account_type": "liability_current"}
        )
        journal = self.env["account.journal"].create(
            {"name": "成本事实日记账", "code": "CFV2J", "type": "general", "company_id": self.env.company.id}
        )
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": "2026-09-02",
                "project_id": self.project.id,
                "journal_id": journal.id,
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "成本确认",
                            "account_id": expense.id,
                            "debit": 300,
                            "credit": 0,
                            "wbs_id": self.wbs.id,
                            "cost_code_id": self.cost_code.id,
                        },
                    ),
                    (0, 0, {"name": "应付", "account_id": payable.id, "debit": 0, "credit": 300}),
                ],
            }
        )
        company = self.env.company
        previous = {
            field_name: company[field_name]
            for field_name in (
                "sc_cost_from_account_move",
                "sc_cost_from_purchase",
                "sc_cost_from_stock",
            )
        }
        try:
            company.write(
                {
                    "sc_cost_from_account_move": True,
                    "sc_cost_from_purchase": False,
                    "sc_cost_from_stock": False,
                }
            )
            move.action_post()
            row = self.Ledger.search(
                [("source_model", "=", "account.move.line"), ("source_id", "=", move.id)]
            )
            self.assertEqual(len(row), 1)
            self.assertEqual(row.amount, 300)
            self.assertEqual(row.recognition_stage, "accounting_actual")
            self.assertEqual(row.reporting_treatment, "financial_actual")
            move.button_draft()
            self.assertEqual(row.recognition_state, "withdrawn")

            foreign_currency = self._foreign_currency()
            source_amount = 40.0
            company_amount = 123.45
            foreign_move = self.env["account.move"].create(
                {
                    "move_type": "entry",
                    "date": "2026-09-02",
                    "project_id": self.project.id,
                    "journal_id": journal.id,
                    "line_ids": [
                        (0, 0, {
                            "name": "外币成本确认",
                            "account_id": expense.id,
                            "debit": company_amount,
                            "currency_id": foreign_currency.id,
                            "amount_currency": source_amount,
                            "wbs_id": self.wbs.id,
                            "cost_code_id": self.cost_code.id,
                        }),
                        (0, 0, {
                            "name": "外币应付",
                            "account_id": payable.id,
                            "credit": company_amount,
                            "currency_id": foreign_currency.id,
                            "amount_currency": -source_amount,
                        }),
                    ],
                }
            )
            foreign_move.action_post()
            foreign_row = self.Ledger.search([
                ("source_model", "=", "account.move.line"),
                ("source_id", "=", foreign_move.id),
            ])
            self.assertEqual(foreign_row.source_currency_id, foreign_currency)
            self.assertEqual(foreign_row.source_amount, source_amount)
            self.assertAlmostEqual(foreign_row.amount, company_amount, places=2)

            action = self.env.ref("smart_construction_core.action_project_cost_ledger")
            self.assertNotIn(("recognition_state", "=", "active"), safe_eval(action.domain or "[]"))
            self.assertEqual(safe_eval(action.context)["search_default_filter_active"], 1)
        finally:
            company.write(previous)
