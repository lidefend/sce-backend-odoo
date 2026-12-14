# -*- coding: utf-8 -*-
from lxml import etree

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import tagged
from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "sc_gate", "project_salary_product")
class TestProjectSalaryProduct(BusinessTransactionCase):
    def _user(self, login, *group_xmlids):
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": "%s@invalid.local" % login,
                "groups_id": [
                    (
                        6,
                        0,
                        [
                            self.env.ref("base.group_user").id,
                            *[
                                self.env.ref(group_xmlid).id
                                for group_xmlid in group_xmlids
                            ],
                        ],
                    )
                ],
            }
        )

    def test_calculation_and_payment_are_distinct_and_payment_is_conserved(self):
        project_user = self._user(
            "project_salary_user",
            "smart_construction_core.group_sc_cap_project_user",
        )
        project_manager = self._user(
            "project_salary_manager",
            "smart_construction_core.group_sc_cap_project_manager",
        )
        project = self.env["project.project"].create(
            {
                "name": "项目薪资测试项目",
                "company_id": self.env.company.id,
                "user_id": project_manager.id,
                "operation_strategy": "direct",
            }
        )
        with self.assertRaises(AccessError):
            self.env["sc.hr.payroll.document"].with_context(
                default_fact_type="salary_registration"
            ).with_user(project_user).create({
                "project_id": project.id,
                "employee_name": "无权项目成员",
            })
        with self.assertRaises(UserError):
            self.env["sc.hr.payroll.document"].with_context(
                default_fact_type="salary_registration"
            ).with_user(project_manager).create(
                {
                    "project_id": project.id,
                    "employee_name": "绕过状态测试人员",
                    "state": "done",
                }
            )
        payroll = self.env["sc.hr.payroll.document"].with_context(
            default_fact_type="salary_registration"
        ).with_user(project_manager).create(
            {
                "project_id": project.id,
                "employee_name": "测试项目人员",
                "period_year": 2026,
                "period_month": 8,
                "gross_amount": 1200,
                "deduction_amount": 200,
                "net_salary": 1000,
            }
        )
        self.assertIn("建议补充所属部门", payroll.processing_advisory)
        self.assertIn("建议上传薪资核算依据", payroll.processing_advisory)
        payroll.action_submit()
        payroll.with_user(project_manager).action_done()
        self.assertEqual(payroll.state, "done")

        with self.assertRaises(UserError):
            payroll.with_user(project_manager).write({"state": "cancel"})
        with self.assertRaises(UserError):
            payroll.with_user(project_manager).write({"net_salary": 900})

        with self.assertRaises(UserError):
            payroll.with_user(project_manager).write({"paid_amount": 100})
        with self.assertRaises(AccessError):
            self.env["sc.hr.salary.payment"].with_user(project_user).create(
                {
                    "payroll_document_id": payroll.id,
                    "payment_amount": 1,
                }
            )
        with self.assertRaises(UserError):
            self.env["sc.hr.salary.payment"].with_user(project_manager).create(
                {
                    "payroll_document_id": payroll.id,
                    "payment_amount": 1,
                    "state": "confirmed",
                }
            )

        payment = self.env["sc.hr.salary.payment"].with_user(project_manager).create(
            {
                "payroll_document_id": payroll.id,
                "payment_amount": 600,
            }
        )
        self.assertIn("建议补充支付凭证号", payment.processing_advisory)
        payment.action_submit()
        with self.assertRaises(UserError):
            payment.write({"payment_amount": 500})
        with self.assertRaises(UserError):
            payment.write({"state": "confirmed"})
        payment.action_confirm()
        self.assertEqual(payment.state, "confirmed")
        self.assertEqual(payroll.paid_amount, 600)
        self.assertEqual(payroll.unpaid_amount, 400)
        self.assertEqual(payroll.payment_state, "partial")

        excessive = self.env["sc.hr.salary.payment"].with_user(project_manager).create(
            {
                "payroll_document_id": payroll.id,
                "payment_amount": 500,
            }
        )
        excessive.action_submit()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            excessive.action_confirm()
        self.assertEqual(payroll.paid_amount, 600)

        payment.action_cancel()
        self.assertEqual(payroll.paid_amount, 0)
        self.assertEqual(payroll.payment_state, "unpaid")

        calculation_action = self.env.ref(
            "smart_construction_core.action_sc_product_project_payroll_v1"
        )
        payment_action = self.env.ref(
            "smart_construction_core.action_sc_product_project_salary_payment_v1"
        )
        self.assertEqual(calculation_action.res_model, "sc.hr.payroll.document")
        self.assertEqual(payment_action.res_model, "sc.hr.salary.payment")
        self.assertNotEqual(calculation_action.res_model, payment_action.res_model)
        self.assertEqual(
            payment_action.groups_id,
            self.env.ref("smart_construction_core.group_sc_cap_project_manager"),
        )
        calculation_contract = self.env.ref(
            "smart_construction_core.business_config_contract_project_payroll_productized_form_v1"
        )
        payment_contract = self.env.ref(
            "smart_construction_core.business_config_contract_project_salary_payment_productized_form_v1"
        )
        self.assertEqual(calculation_contract.model, calculation_action.res_model)
        self.assertEqual(calculation_contract.action_id, calculation_action)
        self.assertEqual(payment_contract.model, payment_action.res_model)
        self.assertEqual(payment_contract.action_id, payment_action)
        calculation_form = calculation_contract.contract_json["view_orchestration"]["views"]["form"]
        payment_form = payment_contract.contract_json["view_orchestration"]["views"]["form"]
        # U-C4 G07: both entries now consume the shared native form instead of
        # projecting a field body of their own, so the released configuration no
        # longer carries a ``fields`` list.  The facts it used to declare must
        # still be carried, only now by the native arch the entry resolves, so
        # the assertion moves from "the contract lists the fact" to "the native
        # body presents the fact" instead of being dropped.
        for label, form in (("calculation", calculation_form), ("payment", payment_form)):
            self.assertEqual(form["composition_mode"], "native_semantic_surface", label)
            self.assertNotIn("sections", form, label)
            self.assertNotIn("fields", form, label)
            self.assertNotIn("columns", form, label)
        # The fact has to be carried by a real field node of the native arch.  A
        # substring scan of the arch text would also be satisfied by a modifier,
        # a filter domain or a comment that merely mentions the name, so the
        # check parses the arch and asserts on the declared field nodes.
        def arch_field_names(view_xmlid):
            arch = etree.fromstring(self.env.ref(view_xmlid).arch_db.encode())
            return [node.get("name") for node in arch.xpath(".//field")]

        calculation_fields = arch_field_names(
            "smart_construction_core.view_sc_hr_payroll_document_form"
        )
        payment_fields = arch_field_names(
            "smart_construction_core.view_sc_hr_salary_payment_form"
        )
        for fact in ("project_id", "payment_ids"):
            self.assertIn(fact, calculation_fields, fact)
        for fact in ("payroll_document_id", "payment_amount"):
            self.assertIn(fact, payment_fields, fact)
