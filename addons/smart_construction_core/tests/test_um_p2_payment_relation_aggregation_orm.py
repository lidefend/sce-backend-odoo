# -*- coding: utf-8 -*-
import json

from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.handlers.api_data import ApiDataHandler


@tagged("post_install", "-at_install", "admin_vis_p3_project_record_rule_orm")
class TestUmP2PaymentRelationAggregationOrm(TransactionCase):
    """Real-ORM coverage for payment basis aggregation and actual payees."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Synthetic " + cls.__name__})
        from odoo.addons.smart_construction_core.tests.business_case import BusinessTransactionCase
        for company in cls.company:
            BusinessTransactionCase.register_business_company(company)
        cls.env = cls.env["res.company"].with_company(cls.company).env
        base_user = cls.env.ref("base.group_user")
        initiator = cls.env.ref(
            "smart_construction_core.group_sc_cap_business_initiator"
        )
        material_read = cls.env.ref(
            "smart_construction_core.group_sc_cap_material_read"
        )
        cls.caller = cls.env["res.users"].with_context(
            no_reset_password=True
        ).create(
            {
                "name": "UM-P2 S02 payment caller",
                "login": "um_p2_s02_payment_caller",
                "email": "um_p2_s02@example.invalid",
                "company_id": cls.company.id,
                "company_ids": [(6, 0, [cls.company.id])],
                "groups_id": [
                    (6, 0, [base_user.id, initiator.id, material_read.id, cls.env.ref("smart_construction_core.group_sc_cap_finance_user").id])
                ],
            }
        )
        cls.context = {
            **cls.env.context,
            "allowed_company_ids": [cls.company.id],
            "mail_create_nosubscribe": True,
            "mail_notify_noemail": True,
            "mail_auto_subscribe_no_notify": True,
            "tracking_disable": True,
        }
        cls.project = cls.env["project.project"].with_context(
            cls.context
        ).create(
            {
                "name": "UM-P2 S02 project",
                "company_id": cls.company.id,
                "privacy_visibility": "followers",
                "user_id": cls.caller.id,
            }
        )
        cls.partners = [
            cls.env["res.partner"].create({"name": f"UM-P2 S02 partner {index}"})
            for index in (1, 2, 3)
        ]
        tax = cls.env["account.tax"].search(
            [("type_tax_use", "in", ("purchase", "none"))],
            limit=1,
        )
        if not tax:
            tax = cls.env["account.tax"].create(
                {
                    "name": "UM-P2 S02 contract tax",
                    "amount": 0.0,
                    "amount_type": "percent",
                    "type_tax_use": "purchase",
                }
            )

        def contract(label, partner):
            return cls.env["construction.contract"].with_context(
                cls.context
            ).create(
                {
                    "subject": f"UM-P2 S02 {label} contract",
                    "type": "in",
                    "project_id": cls.project.id,
                    "partner_id": partner.id,
                    "tax_id": tax.id,
                }
            )

        cls.contract_a = contract("A", cls.partners[0])
        cls.contract_b = contract("B", cls.partners[1])

        def settlement(label, contract_record, partner):
            record = cls.env["sc.settlement.order"].with_context(
                cls.context
            ).create(
                {
                    "project_id": cls.project.id,
                    "company_id": cls.company.id,
                    "contract_id": contract_record.id,
                    "partner_id": partner.id,
                    "settlement_type": "out",
                    "title": f"UM-P2 S02 {label} settlement",
                    "line_ids": [(0, 0, {"name": label, "qty": 1.0, "price_unit": 100.0})],
                }
            )

            record.action_submit()
            assert record.state == "approve", record.state
            return record

        cls.settlement_a1 = settlement(
            "A1", cls.contract_a, cls.partners[0]
        )
        cls.settlement_a2 = settlement(
            "A2", cls.contract_a, cls.partners[0]
        )
        cls.settlement_b = settlement(
            "B", cls.contract_b, cls.partners[1]
        )
        cls.material_settlement = cls.env[
            "sc.material.settlement"
        ].with_context(cls.context).create(
            {
                "name": "UM-P2 S02 material settlement",
                "project_id": cls.project.id,
                "supplier_id": cls.partners[0].id,
                "line_ids": [(0, 0, {"product_id": cls.env["product.product"].create({"name": "Synthetic settlement material"}).id, "qty": 1.0, "unit_price": 100.0})],
            }
        )
        cls.material_settlement.action_submit()
        cls.material_settlement.action_confirm()
        cls.caller_env = cls.env(
            user=cls.caller,
            context=cls.context,
        )

    def _request(self, label, **values):
        request_values = {
            "name": f"UM-P2 S02 {label} request",
            "type": "pay",
            "project_id": self.project.id,
            "partner_id": self.partners[0].id,
            "amount": 100.0,
            "payment_account_name": "Synthetic payee",
            "payment_bank_name": "Synthetic bank",
            "payment_account_no": "TEST-UM-P2-PAYEE",
        }
        request_values.update(values)
        return self.env["payment.request"].with_context(self.context).create(
            request_values
        )

    def _line(self, request, label, settlement, contract=None):
        return self.env["payment.request.line"].with_context(
            self.context
        ).create(
            {
                "request_id": request.id,
                "legacy_line_id": f"UM-P2-S02-{label}",
                "legacy_parent_id": f"UM-P2-S02-{request.id}",
                "settlement_id": settlement.id,
                "contract_id": contract.id if contract else False,
                "amount": 100.0,
                "current_pay_amount": 100.0,
            }
        )

    def _execution(self, request, **values):
        if request.state == "draft":
            request.action_submit()
        self.assertEqual(request.state, "approved")
        execution_values = {
            "payment_request_id": request.id,
            "planned_amount": request.amount,
            "paid_amount": request.amount,
        }
        execution_values.update(values)
        return self.caller_env["sc.payment.execution"].create(
            execution_values
        )

    def test_single_standard_settlement_derives_unique_contract(self):
        request = self._request(
            "standard",
            settlement_id=self.settlement_a1.id,
        )
        execution = self._execution(request)
        self.assertEqual(execution.contract_id, self.contract_a)

    def test_material_settlement_without_contract_stays_unaggregated(self):
        request = self._request(
            "material",
            material_settlement_id=self.material_settlement.id,
        )
        execution = self._execution(request)
        self.assertFalse(execution.contract_id)

    def test_multiple_details_with_same_contract_derive_one_contract(self):
        request = self._request("same-contract-details")
        self._line(request, "same-a1", self.settlement_a1)
        self._line(request, "same-a2", self.settlement_a2)
        execution = self._execution(request)
        self.assertEqual(execution.contract_id, self.contract_a)

    def test_formal_payment_list_finds_and_opens_its_basis(self):
        request = self._request("basis-lookup", contract_id=self.contract_a.id, settlement_id=self.settlement_a1.id)
        self._line(request, "basis-lookup", self.settlement_a1)
        action = self.env.ref("smart_construction_core.menu_sc_user_payment_apply").action.read()[0]
        env = self.caller_env
        self.assertFalse(env.su)
        page, _versions = PageAssembler(env, env["ir.model"].sudo().env).assemble_page_contract(
            {"model": action["res_model"], "view_types": ["tree"], "action_id": action["id"], "context": safe_eval(action["context"])},
            action=action,
        )
        fields = ["name", "contract_id", "settlement_id", "line_settlement_summary"]
        labels = {row["name"]: row["label"] for row in page["views"]["tree"]["columns_schema"] if row["name"] in fields}
        self.assertEqual(set(labels), set(fields))
        self.assertEqual(page["domain"], [("type", "=", "pay")])
        self.assertEqual([row["field"] for row in page["search"]["group_by"] if row.get("default")], ["project_id"])

        api = ApiDataHandler(env)
        lookups = []
        for term in (self.contract_a.name, self.settlement_a1.name):
            result, _meta = api.handle(params={
                "op": "list", "model": action["res_model"], "fields": fields,
                "domain": page["domain"], "search_term": term,
            })
            self.assertEqual([row["id"] for row in result["records"]], request.ids)
            lookups.append({"term": term, "records": result["records"]})
        detail, _meta = api.handle(params={
            "op": "read", "model": action["res_model"], "ids": request.ids, "fields": fields,
        })
        record = detail["records"][0]
        self.assertEqual(record["contract_id"][0], self.contract_a.id)
        self.assertEqual(record["settlement_id"][0], self.settlement_a1.id)
        self.assertEqual(record["line_settlement_summary"], self.settlement_a1.name)
        print("PAYMENT_BASIS_BROWSER_FIXTURE=" + json.dumps({
            "model": action["res_model"], "labels": labels, "lookups": lookups, "recordId": request.id,
            "fields": env[action["res_model"]].fields_get(fields, attributes=["type", "relation"]),
        }, ensure_ascii=False))

    def test_formal_native_filter_finds_the_fourth_detail_settlement(self):
        request = self._request("pay02", amount=400)
        settlements = self.settlement_a1 | self.settlement_a2
        for index in (3, 4):
            record = self.env["sc.settlement.order"].with_context(self.context).create({
                "name": f"PAY02-SET-{index}",
                "project_id": self.project.id,
                "company_id": self.company.id,
                "contract_id": self.contract_a.id,
                "partner_id": self.partners[0].id,
                "settlement_type": "out",
                "title": f"PAY02 settlement {index}",
                "line_ids": [(0, 0, {"name": "PAY02", "qty": 1.0, "price_unit": 100.0})],
            })
            record.action_submit()
            settlements |= record
        for index, settlement in enumerate(settlements, 1):
            self._line(request, f"pay02-{index}", settlement)
        names = request.outflow_line_ids.mapped("settlement_id").mapped("name")
        self.assertEqual(len(names), 4)
        self.assertNotIn(names[3], request.line_settlement_summary)

        env = self.caller_env
        self.assertFalse(env.su)
        action = self.env.ref("smart_construction_core.menu_sc_user_payment_apply").action.read()[0]
        page, _versions = PageAssembler(env, env["ir.model"].sudo().env).assemble_page_contract(
            {"model": action["res_model"], "view_types": ["tree"], "action_id": action["id"], "context": safe_eval(action["context"])},
            action=action,
        )
        native = next(field for field in page["search"]["fields"] if field["name"] == "line_settlement_summary")
        self.assertEqual(native["query_mode"], "filter_domain")
        self.assertTrue(native["filter_domain_requires_input"])
        self.assertEqual(page["domain"], [("type", "=", "pay")])
        api = ApiDataHandler(env)

        self.assertEqual(native["operators"], [{"value": "ilike", "label": "包含", "needs_value": True}])
        search_identity = page["search"]["nativeIdentity"]
        reference = {
            "action_id": search_identity["actionId"], "view_id": search_identity["viewId"],
            "field": native["field"], "occurrence_key": native["occurrence_key"],
        }

        def call(number, scope=None, **overrides):
            return api.handle(params={
                "op": "list", "model": "payment.request", "fields": ["name"],
                "domain": page["domain"] if scope is None else scope,
                "filter_domain_raw": [{**reference, "value": number, **overrides}],
            })

        def query(number, scope=None):
            data, _meta = call(number, scope)
            return [row["id"] for row in data["records"]]

        self.assertEqual(query(names[0]), request.ids)
        self.assertEqual(query(names[3]), request.ids)
        self.assertEqual(query("NO MATCH '"), [])
        self.assertEqual(query(names[3], [*page["domain"], ("type", "=", "receive")]), [])

        for override in (
            {"action_id": self.env.ref("smart_construction_core.action_sc_settlement_order_income").id},
            {"view_id": reference["view_id"] + 1000000},
            {"field": "name"},
            {"occurrence_key": "line_settlement_summary@/search[1]/field[200]"},
        ):
            error = call(names[3], **override)
            self.assertEqual(error["error"]["code"], 422)
        self.assertEqual(call(names[3], expression="[]")["error"]["code"], 400)

        # A number the actor cannot read must not become discoverable via a match.
        self.env["ir.rule"].create({
            "name": "PAY-02 hidden settlement",
            "model_id": self.env["ir.model"]._get_id("sc.settlement.order"),
            "domain_force": str([("id", "!=", settlements[-1].id)]),
        })
        self.assertFalse(env["sc.settlement.order"].search([("id", "=", settlements[-1].id)]))
        self.assertEqual(query(names[3]), [])
        self.assertEqual(query(names[0]), request.ids)

        # Removing just the expression leaves the same field, view and occurrence.
        view = self.env["ir.ui.view"].browse(reference["view_id"])
        arch = etree.fromstring(view.arch_db.encode())
        del arch.xpath(".//field[@name='line_settlement_summary']")[0].attrib["filter_domain"]
        view.write({"arch_db": etree.tostring(arch, encoding="unicode")})
        self.assertEqual(call(names[0])["error"]["code"], 422)

    def test_multiple_contract_details_preserve_lines_and_empty_execution_contract(self):
        request = self._request("multi-contract-details")
        line_a = self._line(request, "multi-a", self.settlement_a1)
        line_b = self._line(request, "multi-b", self.settlement_b)
        execution = self._execution(request)
        self.assertFalse(execution.contract_id)
        self.assertEqual(
            set(request.outflow_line_ids.mapped("contract_id").ids),
            set(),
        )
        self.assertEqual(
            set(request.outflow_line_ids.mapped("settlement_id").ids),
            {line_a.settlement_id.id, line_b.settlement_id.id},
        )

    def test_explicit_execution_contract_conflict_is_rejected(self):
        request = self._request(
            "contract-conflict",
            settlement_id=self.settlement_a1.id,
        )
        with self.assertRaises(ValidationError):
            self._execution(request, contract_id=self.contract_b.id)

    def test_explicit_contract_is_a_basis_without_inventing_a_settlement(self):
        request = self._request("contract-basis", contract_id=self.contract_a.id)
        self.assertFalse(request.settlement_id)
        self.assertFalse(request.outflow_line_ids)
        self.assertEqual(self._execution(request).contract_id, self.contract_a)

    def test_header_detail_conflict_is_rejected(self):
        request = self._request("header-detail-conflict")
        self._line(request, "header-detail-a", self.settlement_a1)
        with self.assertRaises(ValidationError):
            request.write({"settlement_id": self.settlement_b.id})

    def test_same_and_different_actual_payees_are_both_valid(self):
        request = self._request(
            "payee",
            settlement_id=self.settlement_a1.id,
        )
        same = self._execution(request, partner_id=self.partners[0].id)
        with self.assertRaisesRegex(ValidationError, "已存在办理中的付款登记"), self.env.cr.savepoint():
            self._execution(request, partner_id=self.partners[2].id)
        other_request = self._request("different-payee", settlement_id=self.settlement_a1.id)
        different = self._execution(other_request, partner_id=self.partners[2].id)
        self.assertEqual(same.payment_request_partner_relation, "same_partner")
        self.assertEqual(
            different.payment_request_partner_relation,
            "actual_payee_differs",
        )
        self.assertEqual(request.partner_id, self.partners[0])
        self.assertEqual(request.contract_id, self.contract_a)

    def test_write_cannot_rebind_established_payment_anchors(self):
        request = self._request(
            "write",
            settlement_id=self.settlement_a1.id,
        )
        execution = self._execution(request)
        before = execution.read(["partner_id", "contract_id", "payment_request_id"])
        for values in ({"partner_id": self.partners[2].id}, {"contract_id": self.contract_b.id}):
            with self.assertRaisesRegex(UserError, "不允许改绑"), self.env.cr.savepoint():
                execution.write(values)
        self.assertEqual(execution.read(["partner_id", "contract_id", "payment_request_id"]), before)
