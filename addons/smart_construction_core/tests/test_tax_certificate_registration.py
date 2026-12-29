# -*- coding: utf-8 -*-
from lxml import etree

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval

from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from .business_case import BusinessTransactionCase


@tagged("post_install", "-at_install", "r11f2_tax_certificate")
class TestTaxCertificateRegistration(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_a = cls.env.company
        cls.company_b = cls.env["res.company"].create({"name": "R11F2 Company B"})
        cls.register_business_company(cls.company_b)

        def create_user(login, groups, companies=None):
            companies = companies or cls.company_a
            company_ids = companies.ids if hasattr(companies, "ids") else [companies.id]
            return cls.env["res.users"].with_context(no_reset_password=True).create(
                {
                    "name": login,
                    "login": login,
                    "email": f"{login}@example.com",
                    "company_id": company_ids[0],
                    "company_ids": [(6, 0, company_ids)],
                    "groups_id": [(6, 0, [cls.env.ref(xmlid).id for xmlid in groups])],
                }
            )

        cls.project_member = create_user(
            "r11f2.project.member",
            ["smart_construction_core.group_sc_cap_project_workspace_read"],
        )
        cls.finance_read = create_user(
            "r11f2.finance.read",
            ["smart_construction_core.group_sc_cap_finance_read"],
        )
        cls.finance_user = create_user(
            "r11f2.finance.user",
            [
                "smart_construction_core.group_sc_cap_project_read",
                "smart_construction_core.group_sc_cap_finance_user",
            ],
        )
        cls.finance_manager = create_user(
            "r11f2.finance.manager",
            [
                "smart_construction_core.group_sc_cap_project_read",
                "smart_construction_core.group_sc_cap_finance_manager",
            ],
        )
        cls.regular_user = create_user("r11f2.regular", ["base.group_user"])

        cls.project_member_a = cls.env["project.project"].create(
            {"name": "R11F2 Member Project", "company_id": cls.company_a.id, "user_id": cls.finance_user.id}
        )
        cls.project_member_a.message_subscribe(partner_ids=[cls.project_member.partner_id.id])
        cls.project_other_a = cls.env["project.project"].create(
            {"name": "R11F2 Other Project", "company_id": cls.company_a.id}
        )
        cls.project_b = cls.env["project.project"].create(
            {"name": "R11F2 Company B Project", "company_id": cls.company_b.id}
        )

        cls.record_member_a = cls._create_registration(cls.project_member_a, "R11F2-A-001")
        cls.record_other_a = cls._create_registration(cls.project_other_a, "R11F2-A-002")
        cls.record_b = cls._create_registration(cls.project_b, "R11F2-B-001")

    @classmethod
    def _create_registration(cls, project, report_no):
        return cls.env["sc.tax.certificate.registration"].create(
            {
                "company_id": project.company_id.id,
                "project_id": project.id,
                "taxpayer_name": project.company_id.name,
                "taxpayer_identifier": f"TAX-{report_no}",
                "tax_report_management_no": report_no,
                "cross_region_business_address": "跨区域经营地址",
                "validity_start_date": "2026-01-01",
                "validity_end_date": "2026-12-31",
            }
        )

    def test_formal_action_menu_and_model_identity(self):
        action = self.env.ref("smart_construction_core.action_sc_tax_certificate_registration_user")
        menu = self.env.ref("smart_construction_core.menu_sc_tax_certificate_registration_user")
        self.assertEqual(action.res_model, "sc.tax.certificate.registration")
        self.assertEqual(menu.action, action)
        self.assertEqual(menu.parent_id, self.env.ref("smart_construction_core.menu_sc_tax_center"))
        self.assertNotIn("sc.legacy.payment.residual.fact", self.env.registry.models)

    def test_formal_views_show_saved_source_entry_metadata_to_finance(self):
        source = {
            "source_created_by": "Synthetic source recorder",
            "source_created_at": "2026-12-01 08:30:00",
        }
        self.record_member_a.write(source)
        model = self.env["sc.tax.certificate.registration"].with_user(self.finance_read)
        self.assertFalse(model.env.su)
        action = self.env.ref("smart_construction_core.menu_sc_tax_certificate_registration_user").action.read()[0]
        self.assertEqual(action["res_model"], model._name)
        native_views = {view_type: view_id for view_id, view_type in action["views"]}
        for view_type in ("tree", "form"):
            with self.subTest(view_type=view_type):
                view = model.get_view(view_id=native_views[view_type] or None, view_type=view_type)
                expected = self.env.ref(f"smart_construction_core.view_sc_tax_certificate_registration_{view_type}")
                self.assertEqual(view["id"], expected.id)
                arch = etree.fromstring(view["arch"].encode())
                for name in source:
                    nodes = arch.findall(f".//field[@name='{name}']")
                    self.assertEqual(len(nodes), 1)
                    self.assertEqual(nodes[0].get("readonly"), "1")
                    self.assertFalse(nodes[0].get("invisible"))

        page, _versions = PageAssembler(model.env, self.env).assemble_page_contract(
            {"model": model._name, "view_types": ["tree"], "action_id": action["id"],
             "context": safe_eval(action["context"])},
            action=action,
        )
        columns = {column["name"]: column["label"] for column in page["views"]["tree"]["columns_schema"]}
        self.assertEqual(columns["source_created_by"], "来源录入人")
        self.assertEqual(columns["source_created_at"], "来源录入时间")
        values = model.browse(self.record_member_a.id).read(list(source))[0]
        self.assertEqual(values["source_created_by"], source["source_created_by"])
        self.assertEqual(str(values["source_created_at"]), source["source_created_at"])
        self.assertEqual(model.browse(self.record_other_a.id).read(list(source))[0], {
            "id": self.record_other_a.id, "source_created_by": False, "source_created_at": False,
        })

    def test_acl_is_role_explicit_and_not_public(self):
        model = self.env["sc.tax.certificate.registration"]
        self.assertFalse(model.with_user(self.project_member).check_access_rights("read", raise_exception=False))
        self.assertFalse(model.with_user(self.project_member).check_access_rights("write", raise_exception=False))
        self.assertTrue(model.with_user(self.finance_user).check_access_rights("create", raise_exception=False))
        self.assertFalse(model.with_user(self.finance_read).check_access_rights("write", raise_exception=False))
        with self.assertRaises(AccessError):
            model.with_user(self.regular_user).check_access_rights("read")

    def test_finance_and_multicompany_record_rules(self):
        with self.assertRaises(AccessError):
            self.env["sc.tax.certificate.registration"].with_user(
                self.project_member
            ).search([])

        finance_ids = set(
            self.env["sc.tax.certificate.registration"].with_user(self.finance_user).search([]).ids
        )
        self.assertIn(self.record_member_a.id, finance_ids)
        self.assertIn(self.record_other_a.id, finance_ids)
        self.assertNotIn(self.record_b.id, finance_ids)

    def test_minimal_state_flow_and_direct_state_write_denial(self):
        record = self.record_member_a.with_user(self.finance_user)
        record.action_register()
        self.assertEqual(record.state, "registered")
        with self.assertRaises(ValidationError):
            record.write({"state": "completed"})
        record.with_user(self.finance_manager).action_complete()
        self.assertEqual(record.state, "completed")

    def test_failed_transition_rolls_back_transaction_savepoint(self):
        record = self.record_other_a
        with self.assertRaises(AccessError):
            with self.env.cr.savepoint():
                record.with_user(self.finance_user).action_register()
                record.with_user(self.finance_user).action_complete()
        self.env.invalidate_all()
        self.assertEqual(record.state, "draft")

    def test_invalid_validity_range_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.env["sc.tax.certificate.registration"].create(
                {
                    "company_id": self.company_a.id,
                    "project_id": self.project_member_a.id,
                    "taxpayer_name": "R11F2 Taxpayer",
                    "taxpayer_identifier": "R11F2-TAX-INVALID",
                    "tax_report_management_no": "R11F2-INVALID-DATE",
                    "cross_region_business_address": "跨区域经营地址",
                    "validity_start_date": "2026-12-31",
                    "validity_end_date": "2026-01-01",
                }
            )
