# -*- coding: utf-8 -*-
import ast

from lxml import etree
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "sc_gate", "data_permission_surface")
class TestDataPermissionSurface(TransactionCase):
    def test_historical_governance_acl_is_preserved_beside_standard_acl(self):
        historical_group = self.env.ref(
            "smart_construction_core.group_sc_cap_config_admin"
        )
        business_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        acl_pairs = (
            (
                "access_sc_product_system_settings_config_admin",
                "access_sc_product_system_settings_business_config_admin",
                (True, True, True, True),
            ),
            (
                "access_sc_product_system_parameter_change_config_admin",
                "access_sc_product_system_parameter_change_business_config_admin",
                (True, False, False, False),
            ),
            (
                "access_ir_sequence_sc_config_admin",
                "access_ir_sequence_sc_business_config_admin",
                (True, True, False, False),
            ),
        )
        for historical_xmlid, standard_xmlid, permissions in acl_pairs:
            with self.subTest(acl=historical_xmlid):
                historical = self.env.ref(
                    "smart_construction_core.%s" % historical_xmlid
                )
                standard = self.env.ref(
                    "smart_construction_core.%s" % standard_xmlid
                )
                self.assertEqual(historical.group_id, historical_group)
                self.assertEqual(standard.group_id, business_group)
                for access_record in (historical, standard):
                    self.assertEqual(
                        (
                            access_record.perm_read,
                            access_record.perm_write,
                            access_record.perm_create,
                            access_record.perm_unlink,
                        ),
                        permissions,
                    )

    def test_entry_reuses_capability_model_without_contract_overlap(self):
        action = self.env.ref("smart_construction_core.action_sc_product_data_permission_v1")
        self.assertEqual(action.res_model, "res.users")
        self.assertIn("sc_runtime_company_maintainable", action.domain)
        context = ast.literal_eval(action.context)
        self.assertTrue(context["sc_runtime_user_management"])
        self.assertFalse(context["create"])
        views = {row.view_mode: row.view_id for row in action.view_ids}
        self.assertEqual(views["form"], self.env.ref("smart_construction_core.view_sc_data_permission_user_form"))
        contract = self.env.ref("smart_construction_core.business_config_contract_data_permission_form_v1")
        self.assertEqual(contract.action_id, action)
        authority = contract.contract_json["view_orchestration"]["context"]
        self.assertEqual(authority["role_authority"], "sc.business.role")
        self.assertEqual(authority["project_scope_authority"], "sc.project.member.assignment")

    def test_entry_authority_preserves_existing_business_admin_maintenance(self):
        personnel_action = self.env.ref("smart_construction_core.action_sc_runtime_user_management")
        permission_action = self.env.ref("smart_construction_core.action_sc_product_data_permission_v1")
        permission_menu = self.env.ref("smart_construction_core.menu_sc_product_data_permission_v1")
        business_admin = self.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
        industry_admin = self.env.ref("smart_construction_core.group_sc_cap_config_admin")
        standard_records = [permission_action, permission_menu]
        for xmlid in (
            "smart_construction_core.action_sc_product_system_parameter_v1",
            "smart_construction_core.menu_sc_product_system_parameter_v1",
            "smart_construction_core.action_sc_product_numbering_rule_v1",
            "smart_construction_core.menu_sc_product_numbering_rule_v1",
        ):
            standard_records.append(self.env.ref(xmlid))

        self.assertIn(business_admin, personnel_action.groups_id)
        self.assertNotIn(industry_admin, business_admin.trans_implied_ids)
        self.assertIn(business_admin, industry_admin.trans_implied_ids)
        for record in standard_records:
            with self.subTest(record=record.display_name):
                self.assertIn(business_admin, record.groups_id)
                self.assertNotIn(industry_admin, record.groups_id)
        self.assertEqual(personnel_action.res_model, permission_action.res_model)
        self.assertEqual(personnel_action.domain, permission_action.domain)

    def test_runtime_menu_visibility_delivers_product_config_to_business_admin(self):
        """Product-configuration entries require the current standard
        business-config capability. The historical industry group remains
        compatible through its existing implication, without being named by
        each new menu or action.
        """
        company = self.env.ref("base.main_company")
        business_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        industry_group = self.env.ref(
            "smart_construction_core.group_sc_cap_config_admin"
        )
        project_group = self.env.ref(
            "smart_construction_core.group_sc_cap_project_read"
        )

        def create_user(login, group):
            return self.env["res.users"].with_context(no_reset_password=True).create(
                {
                    "name": login,
                    "login": login,
                    "email": "%s@example.test" % login,
                    "company_id": company.id,
                    "company_ids": [(6, 0, [company.id])],
                    "groups_id": [(6, 0, [group.id])],
                }
            )

        business_admin = create_user("batch2a_business_admin", business_group)
        industry_admin = create_user("batch2a_industry_admin", industry_group)
        project_member = create_user("batch2a_project_member", project_group)
        personnel_menu = self.env.ref(
            "smart_construction_core.menu_sc_runtime_user_management"
        )
        config_menus = [
            self.env.ref("smart_construction_core.menu_sc_product_data_permission_v1"),
            self.env.ref("smart_construction_core.menu_sc_product_system_parameter_v1"),
            self.env.ref("smart_construction_core.menu_sc_product_numbering_rule_v1"),
        ]

        def visible(user):
            return self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()

        business_visible = visible(business_admin)
        industry_visible = visible(industry_admin)
        member_visible = visible(project_member)

        self.assertIn(personnel_menu.id, business_visible)
        for menu in config_menus:
            with self.subTest(menu=menu.name):
                self.assertIn(menu.id, business_visible)
                self.assertIn(menu.id, industry_visible)
                self.assertNotIn(menu.id, member_visible)

    def test_personnel_form_excludes_authorization_and_allowed_company_scope(self):
        action = self.env.ref("smart_construction_core.action_sc_runtime_user_management")
        view = self.env.ref("smart_construction_core.view_sc_runtime_user_form")
        arch = etree.fromstring(view.arch_db.encode())
        tree_arch = etree.fromstring(
            self.env.ref("smart_construction_core.view_sc_runtime_user_tree").arch_db.encode()
        )
        search_arch = etree.fromstring(
            self.env.ref("smart_construction_core.view_sc_runtime_user_search").arch_db.encode()
        )

        self.assertEqual(action.name, "系统用户")
        self.assertTrue(arch.xpath("//form[@string='系统用户']"))
        self.assertTrue(arch.xpath("//group[@name='sc_account_identity']//field[@name='name']"))
        self.assertTrue(arch.xpath("//group[@name='sc_account_management']//field[@name='password']"))
        self.assertTrue(arch.xpath("//group[@name='sc_account_management']//field[@name='active']"))
        account_company = arch.xpath("//group[@name='sc_account_company']")[0]
        self.assertEqual(account_company.get("string"), "账号归属公司")
        self.assertTrue(account_company.xpath("./field[@name='company_id']"))
        self.assertFalse(arch.xpath("//page[@name='sc_compatible_authorization_maintenance']"))
        for field_name in (
            "company_ids",
            "sc_user_role_group_ids",
            "sc_project_member_assignment_ids",
        ):
            with self.subTest(field=field_name):
                self.assertFalse(arch.xpath("//field[@name='%s']" % field_name))
                self.assertFalse(tree_arch.xpath("//field[@name='%s']" % field_name))
                self.assertFalse(search_arch.xpath("//field[@name='%s']" % field_name))
        for field_name in (
            "employee_id",
            "sc_personnel_department_id",
            "sc_personnel_job_id",
            "sc_personnel_active",
            "sc_profile_document_ids",
        ):
            with self.subTest(field=field_name):
                self.assertFalse(arch.xpath("//field[@name='%s']" % field_name))
        self.assertTrue(tree_arch.xpath("//field[@name='company_id']"))
        self.assertTrue(search_arch.xpath("//field[@name='company_id']"))

    def test_data_permission_form_keeps_identity_readonly_and_authority_editable(self):
        view = self.env.ref("smart_construction_core.view_sc_data_permission_user_form")
        arch = etree.fromstring(view.arch_db.encode())

        self.assertEqual(
            [node.get("name") for node in arch.xpath("//sheet//group[@name]")],
            [
                "sc_permission_identity",
                "sc_permission_company_scope",
                "sc_permission_business_roles",
                "sc_permission_project_scope",
            ],
        )
        for field_name in ("name", "login", "active"):
            node = arch.xpath(
                "//group[@name='sc_permission_identity']/field[@name='%s']" % field_name
            )[0]
            self.assertEqual(node.get("readonly"), "1")
        for field_name in ("company_id", "company_ids"):
            node = arch.xpath(
                "//group[@name='sc_permission_company_scope']/field[@name='%s']" % field_name
            )[0]
            self.assertNotEqual(node.get("readonly"), "1")
        self.assertTrue(
            arch.xpath("//group[@name='sc_permission_business_roles']/field[@name='sc_business_role_ids']")
        )
        self.assertTrue(
            arch.xpath("//group[@name='sc_permission_business_roles']/button[@name='action_sc_manage_business_roles']")
        )
        self.assertFalse(arch.xpath("//field[@name='sc_user_permission_group_ids']"))
        self.assertFalse(arch.xpath("//field[@name='sc_user_role_group_ids']"))
        self.assertTrue(
            arch.xpath("//group[@name='sc_permission_project_scope']/field[@name='sc_project_member_assignment_ids']")
        )
        assignment_field = arch.xpath(
            "//group[@name='sc_permission_project_scope']/field[@name='sc_project_member_assignment_ids']"
        )[0]
        project_field = assignment_field.xpath("./tree/field[@name='project_id']")[0]
        self.assertEqual(assignment_field.get("readonly"), "not id")
        self.assertEqual(project_field.get("readonly"), "id")
