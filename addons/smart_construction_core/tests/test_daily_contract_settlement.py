# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.core.native_relation_context import resolve_candidate_query
from odoo.addons.smart_core.core.project_context import record_in_business_scope
from odoo.addons.smart_core.core.native_onchange_spec import (
    build_native_onchange_spec,
    normalize_native_onchange_values,
)
from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "sc_gate", "daily_contract_settlement")
class TestDailyContractSettlement(BusinessTransactionCase):
    def _user(self, login, group_xmlid):
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": "%s@invalid.local" % login,
                "groups_id": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref(group_xmlid).id])],
            }
        )

    def setUp(self):
        super().setUp()
        self.contract_user = self._user(
            "daily_settlement_contract_user",
            "smart_construction_core.group_sc_cap_contract_user",
        )
        self.project = self.env["project.project"].create(
            {
                "name": "日常合同结算测试项目",
                "user_id": self.contract_user.id,
                "company_id": self.env.company.id,
                "operation_strategy": "direct",
            }
        )
        self.partner = self.env["res.partner"].create({"name": "日常合同往来单位"})

    def _contract(self, direction="expense", name="日常采购合同"):
        return self.env["sc.general.contract"].create(
            {
                "contract_name": name,
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_direction": direction,
                "amount_total": 1000,
                "currency_id": self.env.company.currency_id.id,
                "state": "confirmed",
            }
        )

    def _settlement(self, contract):
        settlement = self.env["sc.settlement.order"].with_context(
            default_contract_source_kind="general_contract"
        ).with_user(self.contract_user).create(
            {"general_contract_id": contract.id, "title": "日常合同首期结算"}
        )
        self.env["sc.settlement.order.line"].with_user(self.contract_user).create(
            {"settlement_id": settlement.id, "name": "首期结算", "qty": 1, "price_unit": 300}
        )
        return settlement

    def test_general_contract_is_explicit_exclusive_settlement_source(self):
        contract = self._contract()
        settlement = self._settlement(contract)
        self.assertEqual(settlement.contract_source_kind, "general_contract")
        self.assertEqual(settlement.general_contract_id, contract)
        self.assertFalse(settlement.contract_id)
        self.assertEqual(settlement.settlement_type, "out")
        self.assertEqual(settlement.project_id, self.project)
        self.assertEqual(settlement.partner_id, self.partner)
        self.assertEqual(settlement.source_contract_model, "sc.general.contract")
        self.assertEqual(settlement.source_contract_res_id, contract.id)
        self.assertEqual(settlement.line_ids.general_contract_id, contract)
        self.assertFalse(settlement.line_ids.contract_id)
        settlement._check_line_contracts_or_raise()

        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            settlement.write({"settlement_type": "in"})

        action = self.env.ref("smart_construction_core.action_sc_product_general_contract_settlement_v1")
        self.assertEqual(action.res_model, "sc.settlement.order")
        self.assertIn("general_contract", action.domain)
        income_action = self.env.ref("smart_construction_core.action_sc_settlement_order_income")
        expense_action = self.env.ref("smart_construction_core.action_sc_settlement_order_expense")
        self.assertIn("contract_source_kind", income_action.domain)
        self.assertIn("contract_source_kind", expense_action.domain)
        contract_surface = self.env.ref(
            "smart_construction_core.business_config_contract_daily_contract_settlement_form_v1"
        )
        self.assertEqual(contract_surface.action_id, action)
        self.assertEqual(
            contract_surface.contract_json["view_orchestration"]["context"]["contract_source_authority"],
            "sc.general.contract",
        )

    def test_form_contract_candidate_domain_matches_settlement_validation(self):
        contracts = self.env["construction.contract"].create([
            {"subject": "Same-name settlement contract", "type": kind,
             "project_id": self.project.id, "partner_id": self.partner.id}
            for kind in ("out", "in")
        ])
        for suffix, expected, rejected in (
            ("income", contracts[0], contracts[1]),
            ("expense", contracts[1], contracts[0]),
        ):
            with self.subTest(direction=suffix):
                action = self.env.ref("smart_construction_core.action_sc_settlement_order_" + suffix)
                view_id = next(view_id for view_id, kind in action.views if kind == "form")
                model = self.env[action.res_model].with_context(**safe_eval(action.context or "{}"))
                root = model._get_view(view_id=view_id or None, view_type="form")[0]
                node, = root.xpath("//field[@name='contract_id'][@domain][not(ancestor::field)]")
                draft_domain = resolve_candidate_query(
                    model, node, "contract_id", {}, record_in_business_scope,
                    [("project_id", "=", self.project.id)],
                )
                self.assertEqual(
                    contracts.search(draft_domain + [("id", "in", contracts.ids)]),
                    expected,
                )
                values = {
                    "project_id": self.project.id, "partner_id": self.partner.id,
                    "settlement_type": model.default_get(["settlement_type"])["settlement_type"],
                    "contract_id": expected.id,
                }
                record = model.create(values)
                self.assertEqual(
                    resolve_candidate_query(record, node, "contract_id", {}, record_in_business_scope, []),
                    draft_domain,
                )
                with self.assertRaisesRegex(ValidationError, "合同类型与收支类型不一致"), self.env.cr.savepoint():
                    record.write({"contract_id": rejected.id})

    def _post_contract_amount_facts(self, contract):
        anchor = {
            "contract_id": contract.id,
            "project_id": contract.project_id.id,
            "partner_id": contract.partner_id.id,
            "currency_id": contract.currency_id.id,
        }
        is_income = contract.type == "out"
        kind = "income" if is_income else "expense"
        wrapper = self.env[f"construction.contract.{kind}"].search([("contract_id", "=", contract.id)]).ensure_one()
        ledger = self.env[f"sc.{kind}.contract.ledger"].browse(wrapper.id * 2)
        cash_field = "received_amount" if is_income else "paid_amount"

        def check_ledger(invoice, cash):
            self.env.flush_all()
            ledger.invalidate_recordset()
            self.assertEqual((ledger.invoice_amount, ledger[cash_field]), (invoice, cash))

        check_ledger(0, 0)
        invoice = self.env["sc.invoice.registration"].create({
            **anchor, "name": contract.subject + " invoice",
            "invoice_no": "SCOPED-" + str(contract.id),
            "direction": "output" if is_income else "input", "amount_total": 300,
        })
        check_ledger(0, 0)
        invoice.action_confirm()
        check_ledger(0, 0)
        invoice.action_register()
        check_ledger(300, 0)
        request = self.env["payment.request"].create({
            **anchor, "name": contract.subject + " cash",
            "type": "receive" if is_income else "pay", "amount": 100,
            "payment_account_name": "Synthetic contract counterparty",
            "payment_bank_name": "Synthetic bank",
            "payment_account_no": "SYNTHETIC-SCOPED-CASH",
        })
        request.action_submit()
        self.assertEqual(request.state, "approved")
        if is_income:
            cash = self.env["sc.receipt.income"].create({
                **anchor, "payment_request_id": request.id, "amount": 100,
            })
            cash.receiving_account_no = "SYNTHETIC-SCOPED-RECEIPT"
            cash.action_confirm()
            check_ledger(300, 0)
            cash.action_received()
        else:
            cash = self.env["sc.payment.execution"].create({
                "payment_request_id": request.id, "paid_amount": 100,
                "payment_account_name": "Synthetic contract counterparty",
                "payment_bank_name": "Synthetic bank",
                "payment_account_no": "SYNTHETIC-SCOPED-CASH",
                "payment_method": "bank_transfer",
            })
            cash.action_confirm()
            check_ledger(300, 0)
            cash.action_paid()
        check_ledger(300, 100)
        self.assertFalse(ledger.legacy_invoice_review_pending)
        self.assertFalse(ledger.legacy_cash_review_pending)
        # Separate negative control: mismatched display amounts must stay out of live totals.
        contract.write({"visible_invoice_amount": 80, "visible_received_amount": 40})
        check_ledger(300, 100)
        self.assertTrue(ledger.legacy_invoice_review_pending)
        self.assertTrue(ledger.legacy_cash_review_pending)
        contract.invalidate_recordset()

    def test_settlement_role_handles_authorized_projects_without_project_membership(self):
        company = self.env.company
        admin = self._user("scope_settlement_config", "smart_construction_core.group_sc_cap_business_config_admin")
        user = self._user("scope_settlement_operator", "base.group_user")
        limited = self._user("scope_settlement_without_amount", "base.group_user")
        native = self._user("scope_settlement_native", "smart_construction_core.group_sc_cap_settlement_user")
        scope = {"allowed_company_ids": company.ids}
        admin_env = self.env(user=admin, context=scope)
        group = self.env.ref("smart_construction_core.group_sc_cap_settlement_user")
        daily_user = self.env.ref("smart_construction_core.group_sc_cap_general_contract_user")
        role = admin_env["sc.business.role"].create({
            "name": "Scoped settlement operator",
            "company_id": company.id,
            "initial_capability_group_ids": [Command.set((group | daily_user).ids)],
            "draft_operation_strategy_scope": "direct",
            "draft_amount_operating": True,
            "initial_user_ids": [Command.set(user.ids)],
        })
        assignment = role.assignment_ids
        self.assertEqual(assignment.state, "active")
        daily_read = self.env.ref("smart_construction_core.group_sc_cap_general_contract_read")
        limited_role = admin_env["sc.business.role"].create({
            "name": "Scoped settlement operator without amounts",
            "company_id": company.id,
            "initial_capability_group_ids": [Command.set((group | daily_read).ids)],
            "draft_operation_strategy_scope": "direct",
            "initial_user_ids": [Command.set(limited.ids)],
        })
        self.assertEqual(limited_role.assignment_ids.state, "active")
        limited_env = self.env(user=limited, context=scope)
        self.assertNotIn(user.partner_id, self.project.message_partner_ids)
        self.assertNotEqual(user, self.project.user_id)
        actor = self.env(user=user, context=scope)
        order_model = actor["sc.settlement.order"]
        self.assertFalse(actor["construction.contract"].check_access_rights("create", False))
        daily_model = actor["sc.general.contract"]
        daily_values = {
            "contract_name": "Direct contract with independent invoice facts",
            "project_id": self.project.id,
            "partner_id": self.partner.id,
            "contract_direction": "expense",
            "amount_total": 1000,
        }
        self.assertFalse(user.has_group("smart_construction_core.group_sc_cap_project_funding_read"))
        direct_daily = daily_model.create({**daily_values, "invoice_amount": 250})
        direct_daily.write({"invoice_amount": 300})
        read_only_daily = direct_daily.with_env(limited_env)
        self.assertEqual(read_only_daily.read(["invoice_amount"])[0]["invoice_amount"], 300.0)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            read_only_daily.write({"invoice_amount": 400})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            direct_daily.write({"paid_amount": 100})
        self.assertEqual(direct_daily.invoice_amount, 300.0)
        direct_ledgers = {}
        historical_cash_fields = [
            "historical_confirmed_paid_amount", "historical_amount_pending_confirmation",
            "new_system_flow_paid_amount", "cumulative_paid_amount",
        ]
        for contract_type, direction, action_suffix in (("out", "in", "income"), ("in", "out", "expense")):
            contract = self.env["construction.contract"].create({
                "subject": "Settlement scope " + direction,
                "type": contract_type,
                "project_id": self.project.id,
                "partner_id": self.partner.id,
            })
            self.assertIn(contract.id, actor["construction.contract"].search([("id", "=", contract.id)]).ids)
            self.env["construction.contract.line"].create({
                "contract_id": contract.id, "qty_contract": 2, "price_contract": 25,
            })
            requested = ["subject", "amount_untaxed", "visible_unreceived_amount"]
            limited_contract = limited_env["construction.contract"].search([("id", "=", contract.id)]).ensure_one()
            self.assertNotIn("visible_contract_amount", contract._fields)
            self.assertNotIn("expense_execution_amount_display", contract._fields)
            self.assertEqual(set(limited_contract.fields_get(requested)), {"subject"})
            with self.assertRaises(AccessError):
                limited_contract.read(["amount_untaxed"])
            self.assertEqual(contract.with_env(actor).read(["amount_untaxed"])[0]["amount_untaxed"], 50.0)
            contract_wrapper = self.env[f"construction.contract.{action_suffix}"].search(
                [("contract_id", "=", contract.id)],
            ).ensure_one()
            for record in (contract, contract_wrapper):
                self.assertFalse(record.with_env(actor).fields_get([
                    "cash_executed_amount", "cash_balance", "cash_execution_rate", *historical_cash_fields,
                ]))
            if action_suffix == "expense":
                direct_expense_records = (contract, contract_wrapper)
            ledger_model = f"sc.{action_suffix}.contract.ledger"
            ledger = limited_env[ledger_model].search([("id", "=", contract_wrapper.id * 2)]).ensure_one()
            direct_ledgers[action_suffix] = (ledger.id, contract.amount_final)
            self.assertIn("invoice_amount", ledger.with_env(actor).fields_get(["invoice_amount"]))
            self.assertNotIn("amount_total", ledger.fields_get(["amount_total"]))
            with self.assertRaises(AccessError):
                ledger.read(["amount_total"])
            self.assertEqual(ledger.with_env(actor).read(["amount_total"])[0]["amount_total"], contract.amount_final)
            values = {
                "contract_id": contract.id, "settlement_type": direction,
                "project_id": self.project.id, "company_id": company.id,
                "partner_id": self.partner.id, "settlement_unit_id": self.partner.id,
                "line_ids": [Command.create({
                    "name": "Priced line", "contract_id": contract.id, "qty": 2.0, "price_unit": 25.0,
                })],
            }
            action = self.env.ref("smart_construction_core.action_sc_settlement_order_" + action_suffix)
            view_id = next(view_id for view_id, kind in action.views if kind == "form")
            form = order_model.with_context(**safe_eval(action.context or "{}"))
            fields_spec = build_native_onchange_spec(form, view_id=view_id or None)
            draft = dict(values, partner_id=False, settlement_unit_id=False)
            patch = normalize_native_onchange_values(
                form, form.onchange(draft, ["contract_id"], fields_spec)["value"],
            )
            self.assertEqual(patch["partner_id"][0], self.partner.id)
            self.assertEqual(patch["settlement_unit_id"][0], self.partner.id)
            followup = normalize_native_onchange_values(
                form, form.onchange(values, ["contract_id", "partner_id", "line_ids"], fields_spec)["value"],
            )
            self.assertEqual(followup.get("partner_id", [self.partner.id])[0], self.partner.id)

            with self.assertRaises(AccessError), self.env.cr.savepoint():
                order_model.with_user(native).create(values)
            order = order_model.create(values)
            self.assertEqual(order.read(["amount_total"])[0]["amount_total"], 50.0)
            order.action_submit()
            self.assertIn(order.state, ("submit", "approve"))

        outside = self.env["project.project"].create({
            "name": "Out of role scope", "company_id": company.id, "operation_strategy": "joint",
        })
        admin_env["sc.project.member.assignment"].create({"project_id": outside.id, "user_id": user.id})
        self.assertIn(user.partner_id, outside.message_partner_ids)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            order_model.create({
                "name": "Outside scope", "project_id": outside.id, "company_id": company.id,
                "settlement_type": "in", "settlement_unit_id": self.partner.id,
            })
        contract_read = self.env.ref("smart_construction_core.group_sc_cap_contract_read")
        joint_role = admin_env["sc.business.role"].create({
            "name": "Joint contract viewer with funding amounts",
            "company_id": company.id,
            "initial_capability_group_ids": [Command.set((contract_read | daily_user).ids)],
            "draft_operation_strategy_scope": "joint",
            "draft_amount_funding": True,
            "initial_user_ids": [Command.set(user.ids)],
        })
        self.assertEqual(joint_role.assignment_ids.state, "active")
        ledger_cases = []
        project_cases = []
        cash_composites = ["cash_balance", "cash_execution_rate"]
        for contract_type, ledger_kind in (("out", "income"), ("in", "expense")):
            with self.subTest(ledger=ledger_kind):
                contract_model = self.env["construction.contract"]
                tax = contract_model._get_default_tax(contract_type)
                joint_contract = contract_model.create({
                    "subject": "Joint contract with nonzero amount facts",
                    "type": contract_type,
                    "project_id": outside.id,
                    "partner_id": self.partner.id,
                    "tax_id": tax.id,
                })
                untaxed = joint_contract.currency_id.round(1000 / (1 + tax.amount / 100))
                self.env["construction.contract.line"].create({
                    "contract_id": joint_contract.id, "qty_contract": 1, "price_contract": untaxed,
                })
                self._post_contract_amount_facts(joint_contract)
                self.assertEqual(joint_contract.amount_final, 1000.0)
                if contract_type == "out":
                    self.assertEqual(joint_contract.invoice_unreceived_amount, 200.0)
                daily_contract = self._contract(direction=ledger_kind)
                daily_cash_field = "received_amount" if ledger_kind == "income" else "paid_amount"
                daily_contract.write({"project_id": outside.id, daily_cash_field: 100})
                daily_contract.with_env(actor).write({"invoice_amount": 300})
                self.env.flush_all()
                source_fields = ["subject", "amount_untaxed"]
                self.assertEqual(
                    joint_contract.with_env(actor).read(source_fields)[0]["subject"],
                    joint_contract.subject,
                )
                self.assertIsNone(joint_contract.with_env(actor).read(source_fields)[0]["amount_untaxed"])
                daily_amounts = daily_contract.with_env(actor).read([
                    "amount_total", "invoice_amount", "uninvoiced_amount",
                ])[0]
                self.assertIsNone(daily_amounts["amount_total"])
                self.assertEqual(daily_amounts["invoice_amount"], 300.0)
                self.assertIsNone(daily_amounts["uninvoiced_amount"])

                wrapper = self.env[f"construction.contract.{ledger_kind}"].search([
                    ("contract_id", "=", joint_contract.id),
                ]).ensure_one()
                project_cases.extend((joint_contract, wrapper))
                for record in (joint_contract, wrapper):
                    row = record.with_env(actor).read([
                        "invoice_amount", "uninvoiced_amount", "cash_executed_amount", *cash_composites,
                    ])[0]
                    self.assertEqual((row["invoice_amount"], row["cash_executed_amount"]), (300.0, 100.0))
                    self.assertIsNone(row["uninvoiced_amount"])
                    self.assertTrue(all(row[name] is None for name in cash_composites), row)
                    if ledger_kind == "expense":
                        paid = record.with_env(actor).read(historical_cash_fields)[0]
                        self.assertEqual((paid["new_system_flow_paid_amount"], paid["cumulative_paid_amount"]), (100.0, 100.0))
                ledger_model = f"sc.{ledger_kind}.contract.ledger"
                direct_id, direct_total = direct_ledgers[ledger_kind]
                joint_ids = [wrapper.id * 2, daily_contract.id * 2 + 1]
                ledger = actor[ledger_model].search([("id", "in", [direct_id, *joint_ids])])
                self.assertCountEqual(ledger.ids, [direct_id, *joint_ids])
                cash_field, balance_field = (
                    ("received_amount", "unreceived_amount")
                    if ledger_kind == "income" else ("paid_amount", "unpaid_amount")
                )
                ledger_cases.append((ledger_model, direct_id, joint_ids, cash_field, balance_field))
                amounts = {
                    row["id"]: row
                    for row in ledger.read([
                        "amount_total", "settlement_amount", "invoice_amount", cash_field, balance_field,
                    ])
                }
                self.assertEqual(amounts[direct_id]["amount_total"], direct_total)
                self.assertEqual(amounts[direct_id]["invoice_amount"], 0.0)
                self.assertIsNone(amounts[direct_id][cash_field])
                for joint_id in joint_ids:
                    self.assertIsNone(amounts[joint_id]["amount_total"])
                    self.assertIsNone(amounts[joint_id]["settlement_amount"])
                    self.assertEqual(amounts[joint_id]["invoice_amount"], 300.0)
                    self.assertEqual(amounts[joint_id][cash_field], 100.0)
                for row in amounts.values():
                    self.assertIsNone(row[balance_field])

        for record in direct_expense_records:
            scoped_amounts = record.with_env(actor).read(historical_cash_fields)[0]
            self.assertTrue(all(scoped_amounts[name] is None for name in historical_cash_fields), scoped_amounts)

        assignment.action_revoke()
        self.assertEqual(assignment.state, "revoked")
        self.assertFalse(actor["sc.settlement.order"].check_access_rights("create", False))

        for ledger_model, direct_id, joint_ids, cash_field, _balance_field in ledger_cases:
            with self.subTest(ledger=ledger_model, authorization="joint funding only"):
                ledger = actor[ledger_model].search([("id", "in", [direct_id, *joint_ids])])
                self.assertCountEqual(ledger.ids, joint_ids)
                self.assertNotIn("amount_total", ledger.fields_get(["amount_total"]))
                for row in ledger.read(["invoice_amount", cash_field]):
                    self.assertEqual(row["invoice_amount"], 300.0)
                    self.assertEqual(row[cash_field], 100.0)

        for record in project_cases:
            row = record.with_env(actor).read(["cash_executed_amount", *cash_composites])[0]
            self.assertEqual(row["cash_executed_amount"], 100.0)
            self.assertTrue(all(row[name] is None for name in cash_composites), row)

        joint_role.assignment_ids.action_revoke()
        full_role = admin_env["sc.business.role"].create({
            "name": "Joint contract viewer with both amount permissions",
            "company_id": company.id,
            "initial_capability_group_ids": [Command.set(contract_read.ids)],
            "draft_operation_strategy_scope": "joint",
            "draft_amount_operating": True,
            "draft_amount_funding": True,
            "initial_user_ids": [Command.set(user.ids)],
        })
        self.assertEqual(full_role.assignment_ids.state, "active")
        for ledger_model, direct_id, joint_ids, cash_field, balance_field in ledger_cases:
            with self.subTest(ledger=ledger_model, authorization="joint full amounts"):
                ledger = actor[ledger_model].search([("id", "in", [direct_id, *joint_ids])])
                self.assertCountEqual(ledger.ids, joint_ids)
                amounts = {
                    row["id"]: row
                    for row in ledger.read(["amount_total", "invoice_amount", cash_field, balance_field])
                }
                for row_id in joint_ids:
                    principal = 1000.0
                    self.assertAlmostEqual(amounts[row_id]["amount_total"], principal)
                    self.assertEqual(amounts[row_id]["invoice_amount"], 300.0)
                    self.assertEqual(amounts[row_id][cash_field], 100.0)
                    self.assertAlmostEqual(amounts[row_id][balance_field], principal - 100)

        for record in project_cases:
            row = record.with_env(actor).read(["uninvoiced_amount", *cash_composites])[0]
            self.assertEqual(
                (row["uninvoiced_amount"], row["cash_balance"], row["cash_execution_rate"]),
                (700.0, 900.0, 10.0),
                record._name,
            )
        expense = next(record for record in project_cases if record._name == "construction.contract.expense")
        self.assertNotIn("expense_execution_uninvoiced_amount", expense._fields)
        self.assertEqual(expense.with_env(actor).read(["uninvoiced_amount"])[0]["uninvoiced_amount"], 700.0)

    def test_project_ledgers_read_live_settlement_and_effective_change(self):
        for kind, contract_type, settlement_type in (("income", "out", "in"), ("expense", "in", "out")):
            with self.subTest(ledger=kind):
                contract_model = self.env["construction.contract"]
                tax = contract_model._get_default_tax(contract_type)
                contract = contract_model.create({
                    "subject": f"{kind} execution facts", "type": contract_type, "project_id": self.project.id,
                    "partner_id": self.partner.id, "tax_id": tax.id,
                })
                untaxed = contract.currency_id.round(1000 / (1 + tax.amount / 100))
                self.env["construction.contract.line"].create({
                    "contract_id": contract.id, "qty_contract": 1, "price_contract": untaxed,
                })
                wrapper = self.env[f"construction.contract.{kind}"].search([("contract_id", "=", contract.id)]).ensure_one()
                ledger = self.env[f"sc.{kind}.contract.ledger"].browse(wrapper.id * 2)
                position = self.env["sc.contract.execution.position"].search([("contract_id", "=", contract.id)]).ensure_one()
                cash_field, balance_field = (
                    ("received_amount", "unreceived_amount") if kind == "income" else ("paid_amount", "unpaid_amount")
                )
                settlement = self.env["sc.settlement.order"].create({
                    "contract_id": contract.id, "settlement_type": settlement_type, "project_id": self.project.id,
                    "partner_id": self.partner.id, "line_ids": [Command.create({
                        "name": "Effective service", "contract_id": contract.id, "qty": 1, "price_unit": 250,
                    })],
                })
                self.env.flush_all()
                self.assertEqual(ledger.settlement_amount, 0)
                settlement.action_submit()
                adjustment = self.env["sc.settlement.adjustment"].create({
                    "contract_id": contract.id, "project_id": self.project.id, "partner_id": self.partner.id,
                    "item_name": "Adjustment", "adjustment_type": "deduction", "amount": 20,
                    "currency_id": contract.currency_id.id,
                })
                self.env.flush_all()
                ledger.invalidate_recordset()
                self.assertEqual(ledger.settlement_amount, 250)
                adjustment.action_confirm()
                self.env.flush_all()
                ledger.invalidate_recordset()
                self.assertEqual(ledger.settlement_amount, 230)
                self._post_contract_amount_facts(contract)
                self.assertEqual(ledger[balance_field], 900)
                change = self.env["sc.contract.change"].create({
                    "contract_id": contract.id, "subject": "Effective price change", "change_type": "price",
                    "amount_delta": 200,
                })
                change.action_submit()
                self.assertEqual(change.state, "effective")
                self.env.flush_all()
                self.env.invalidate_all()
                fields = ["amount_total", "settlement_amount", "invoice_amount", cash_field, balance_field]
                expected = (1200.0, 230.0, 300.0, 100.0, 1100.0)
                detail = ledger.read(fields)[0]
                listing = ledger.search_read([("id", "=", ledger.id)], fields)[0]
                grouped = ledger.read_group([("id", "=", ledger.id)], [f"{name}:sum" for name in fields], [])[0]
                for row in (detail, listing, grouped):
                    self.assertEqual(tuple(row[name] for name in fields), expected)
                self.assertEqual(
                    (position.contract_amount, position.settled_amount, position.invoiced_amount,
                     position.cash_executed_amount, position.cash_balance), expected,
                )
                self.assertEqual(
                    (wrapper.amount_final, wrapper.settlement_amount, wrapper.invoice_amount,
                     wrapper[cash_field], wrapper[balance_field]), expected,
                )
                self.assertAlmostEqual(wrapper.cash_execution_rate, 100 / 1200 * 100)

    def test_source_contract_number_search_keeps_each_settlement_action_scope(self):
        daily = self._settlement(self._contract(name="同名来源合同"))
        another_daily = self._settlement(self._contract(name="同名来源合同"))
        self.assertEqual(daily.source_contract_name, another_daily.source_contract_name)
        self.assertNotEqual(daily.source_contract_no, another_daily.source_contract_no)

        settlements = self.env["sc.settlement.order"].with_user(self.contract_user)
        for contract_type, settlement_type, action_id in (
            ("out", "in", "action_sc_settlement_order_income"),
            ("in", "out", "action_sc_settlement_order_expense"),
        ):
            contract = self.env["construction.contract"].create({
                "name": another_daily.source_contract_no,
                "subject": daily.source_contract_name,
                "type": contract_type,
                "project_id": self.project.id,
                "partner_id": self.partner.id,
            })
            order = settlements.create({
                "contract_id": contract.id,
                "settlement_type": settlement_type,
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "title": daily.title,
            })
            action = self.env.ref(f"smart_construction_core.{action_id}")
            domain = safe_eval(action.domain)
            self.assertEqual(settlements.search(domain + [("source_contract_no", "ilike", order.source_contract_no)]), order)
            self.assertFalse(settlements.search(domain + [("source_contract_no", "ilike", daily.source_contract_no)]))

        action = self.env.ref("smart_construction_core.action_sc_product_general_contract_settlement_v1").read()[0]
        context = safe_eval(action["context"])
        page, _versions = PageAssembler(settlements.env, settlements.env["ir.model"].sudo().env).assemble_page_contract(
            {"model": settlements._name, "view_types": ["tree"], "action_id": action["id"], "context": context},
            action=action,
        )
        self.assertIn("source_contract_no", [column["name"] for column in page["views"]["tree"]["columns_schema"]])
        number = next(field for field in page["search"]["fields"] if field["name"] == "source_contract_no")
        self.assertEqual(number["operator"], "ilike")
        self.assertEqual([group["field"] for group in page["search"]["group_by"] if group.get("default")], ["project_id"])
        domain = page["domain"]
        self.assertEqual(domain, safe_eval(action["domain"]))
        self.assertEqual(settlements.search(domain + [("source_contract_no", "ilike", another_daily.source_contract_no)]), another_daily)

    def test_unknown_direction_is_not_submittable_and_downstream_identity_is_retained(self):
        neutral = self._contract(direction="neutral", name="方向待确认合同")
        neutral_settlement = self._settlement(neutral)
        with self.assertRaises(UserError):
            neutral_settlement._check_line_contracts_or_raise()

        settlement = self._settlement(self._contract())
        payment = self.env["payment.request"].create(
            {
                "type": "pay",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "settlement_id": settlement.id,
                "amount": 100,
            }
        )
        self.assertEqual(payment.settlement_contract_source_model, "sc.general.contract")
        self.assertEqual(payment.settlement_contract_source_res_id, settlement.general_contract_id.id)

        invoice = self.env["sc.invoice.registration"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "settlement_id": settlement.id,
                "direction": "input",
                "invoice_no": "DAILY-SETTLEMENT-001",
                "amount_total": 100,
            }
        )
        self.assertEqual(invoice.settlement_contract_source_model, "sc.general.contract")
        self.assertEqual(invoice.settlement_contract_source_res_id, settlement.general_contract_id.id)
