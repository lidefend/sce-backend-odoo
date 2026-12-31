# -*- coding: utf-8 -*-
"""Static contract audit for the enterprise settings entries."""
import ast
import csv
import json
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET


CORE_DIR = Path(__file__).resolve().parents[1]


def _root(relative_path):
    return ET.parse(str(CORE_DIR / relative_path)).getroot()


def _record(root, record_id):
    match = root.find(".//record[@id='%s']" % record_id)
    if match is None:
        raise AssertionError("missing native record: %s" % record_id)
    return match


def _field(record, field_name):
    return record.find("field[@name='%s']" % field_name)


def _field_text(record, field_name):
    field = _field(record, field_name)
    if field is None:
        return ""
    return str(field.text or field.get("eval") or "").strip()


def _arch(record):
    arch = _field(record, "arch")
    if arch is None or not len(arch):
        raise AssertionError("native view has no arch")
    return arch[0]


def _access_rows():
    with (CORE_DIR / "security/ir.model.access.csv").open(newline="", encoding="utf-8") as handle:
        return {row["id"]: row for row in csv.DictReader(handle)}


class TestEnterpriseSetupNativeContracts(unittest.TestCase):
    def test_product_identity_declaration_has_one_xml_source(self):
        formal = json.loads(
            (CORE_DIR / "data/formal_business_product_menu_policy_v1.json").read_text(
                encoding="utf-8"
            )
        )
        root = _root("data/product_policy_menu_sync.xml")
        sync_value = root.find(
            ".//function[@name='sync_construction_menu_product_policies']/value"
        )
        self.assertIsNotNone(sync_value)
        source = ast.literal_eval(sync_value.get("eval"))
        self.assertEqual(
            source["product_policy_profiles"]["role_catalog"],
            formal["role_catalog"],
        )
        self.assertIsNone(
            root.find(".//function[@name='initialize_identity_declarations']")
        )

    def test_formal_business_roles_have_explicit_assignment_declarations(self):
        role_definitions = _root("security/sc_role_groups.xml")
        roles = role_definitions.findall(".//record")
        tenant_owner = _record(role_definitions, "group_sc_role_tenant_owner")
        declarations = _root("security/runtime_user_permission_groups.xml")
        self.assertGreater(len(roles), 0)
        for role in roles:
            with self.subTest(role=role.get("id")):
                declaration = _record(declarations, role.get("id"))
                # The platform grants this role through the governed role batch.
                expected = "0" if role is tenant_owner else "1"
                self.assertEqual(_field_text(declaration, "sc_assignable_user_permission"), expected)

    def test_initialization_declares_required_native_entries(self):
        root = _root("views/support/enterprise_initialization_views.xml")
        view = _record(root, "view_sc_enterprise_initialization_form")
        group = _arch(view).find(".//group[@name='enterprise_bootstrap']")
        self.assertIsNotNone(group)
        actual = {}
        for button in _arch(view).findall(".//button"):
            remediation = button.get("data-sc-remediation")
            if not remediation:
                continue
            self.assertTrue(button.get("string", "").strip())
            self.assertNotIn(remediation, actual)
            actual[remediation] = button.get("name")
        # These recovery links are consumed independently of the settings menu.
        self.assertEqual(actual.get("enterprise.info"), "action_sc_open_enterprise_profile")
        self.assertEqual(actual.get("user.management"), "%(action_sc_runtime_user_management)d")
        user_button = next(
            button for button in _arch(view).findall(".//button")
            if button.get("data-sc-remediation") == "user.management"
        )
        self.assertIn("首次角色选择", user_button.get("help", ""))
        self.assertIn("后续授权调整进入企业角色分配", user_button.get("help", ""))
        action = _record(root, "action_sc_enterprise_initialization")
        self.assertEqual(_field_text(action, "res_model"), "res.company")
        self.assertEqual(_field_text(action, "view_mode"), "form")
        self.assertIn("'create': False", _field_text(action, "context"))
        self.assertIn("'edit': False", _field_text(action, "context"))
        self.assertNotIn("sc_web_surface", _field_text(action, "context"))
        self.assertNotIn("sc_delivery_scope", _field_text(action, "context"))
        self.assertIn("group_sc_cap_business_config_admin", _field_text(action, "groups_id"))

    def test_enterprise_settings_label_agrees_with_loaded_scenario_seed(self):
        views = _root("views/support/enterprise_initialization_views.xml")
        action = _record(views, "action_sc_enterprise_initialization")
        menu = views.find(".//menuitem[@id='menu_sc_enterprise_initialization']")
        seed = _root("data/product_scenario_seed.xml")
        payload = seed.find(".//function[@name='import_scenario_product_surface']/value")
        [scenario] = [
            row for row in ast.literal_eval(payload.get("eval"))["scenarios"]
            if row["key"] == "config.enterprise_initialization"
        ]
        title = _field_text(action, "name")
        self.assertEqual(title, "企业设置")
        self.assertEqual(menu.get("name"), title)
        self.assertEqual(scenario["name"], title)
        surface = json.loads(
            (CORE_DIR / "data/scenario_product_surface.json").read_text(encoding="utf-8")
        )
        [configuration] = [row for row in surface["scenarios"] if row["key"] == scenario["key"]]
        self.assertEqual(configuration["name"], scenario["name"])

    def test_existing_scenarios_split_account_and_access_responsibility(self):
        source = _root("data/product_policy_menu_sync.xml").find(
            ".//function[@name='sync_construction_menu_product_policies']/value"
        )
        definitions = {
            row["key"]: row
            for row in ast.literal_eval(source.get("eval"))["scenario_definitions"]
        }
        initialization = definitions["config.enterprise_initialization"]
        access = definitions["config.enterprise_access"]
        self.assertEqual(
            [row["menu_xmlid"] for row in initialization["pages"]],
            [
                "smart_construction_core.menu_sc_enterprise_initialization",
                "smart_construction_core.menu_sc_runtime_user_management",
            ],
        )
        self.assertEqual(
            initialization["result_objects"],
            ["res.company", "res.users"],
        )
        self.assertNotIn(
            "sc.user.role.assignment",
            initialization["result_objects"],
        )
        self.assertIn(
            "config.enterprise_initialization",
            access["dependencies"],
        )
        self.assertNotIn(
            "smart_construction_core.menu_sc_runtime_user_management",
            [row["menu_xmlid"] for row in access["pages"]],
        )
        self.assertIn(
            "sc.user.role.assignment",
            access["result_objects"],
        )
        self.assertIn(
            "sc.project.member.assignment",
            access["result_objects"],
        )
        self.assertIn(
            "初始企业角色",
            initialization["pages"][1]["purpose"],
        )
        self.assertIn(
            "企业角色分配",
            initialization["pages"][1]["purpose"],
        )

    def test_initialization_excludes_business_people_and_role_assignment_entries(self):
        initialization = _root('views/support/enterprise_initialization_views.xml')
        view = _arch(_record(
            initialization,
            'view_sc_enterprise_initialization_form',
        ))
        names = {
            str(button.get('name') or '')
            for button in view.findall('.//button')
        }
        for excluded in (
            'action_sc_employee_management',
            'action_business_role',
            'action_user_role_assignment',
            'action_sc_product_data_permission_v1',
        ):
            self.assertFalse(
                any(excluded in name for name in names),
                excluded,
            )
        roles = _root('views/support/business_role_views.xml')
        for name in (
            'action_business_role',
            'action_user_role_assignment',
            'action_business_role_change',
            'action_business_role_event',
        ):
            self.assertEqual(_record(roles, name).get('model'), 'ir.actions.act_window')
        for menu in roles.findall('menuitem'):
            self.assertEqual(menu.get('parent'), 'menu_sc_business_config_center')
            self.assertEqual(menu.get('groups'), 'smart_construction_core.group_sc_cap_business_config_admin')

    def test_role_event_columns_are_named_by_the_native_list_view(self):
        views = _root("views/support/business_role_views.xml")
        action = _record(views, "action_business_role_event")
        tree = _arch(_record(views, _field(action, "view_id").get("ref")))
        for name, label in (("create_date", "创建时间"), ("company_id", "所属公司")):
            with self.subTest(field=name):
                self.assertEqual(tree.find(f"./field[@name='{name}']").get("string"), label)

    def test_role_change_assignment_domains_keep_native_role_and_state_constraints(self):
        import runpy

        compile_context = runpy.run_path(str(
            CORE_DIR.parent / 'smart_core/core/native_relation_domain.py'
        ))['compile_native_context']
        roles = _root('views/support/business_role_views.xml')
        view = _arch(_record(roles, 'view_business_role_change_form'))
        grant, active = view.findall("./sheet/field[@name='assignment_ids']")
        for node, visibility, operator in (
            (grant, "operation != 'grant' or ", '!='),
            (active, "operation == 'grant' or ", '='),
        ):
            self.assertEqual(
                node.get('invisible'),
                visibility + "(publication_version_id != False and state == 'draft' and publication_scope != 'selected')",
            )
            self.assertEqual(node.get('groups'), 'smart_construction_core.group_sc_cap_business_config_admin')
            self.assertEqual(node.get('readonly'), "state != 'draft'")
            self.assertEqual(ast.literal_eval(node.get('options')), {
                'no_create': True, 'relation_entry': {'display_field': 'display_name'},
            })
            domain = node.get('domain')
            self.assertEqual(domain, f"[('role_id', '=', role_id), ('state', '{operator}', 'active')]")
            self.assertEqual(compile_context("{'domain': " + domain + "}", {})['dependencies'], ['role_id'])

    def test_every_active_native_configuration_page_is_collected(self):
        import runpy
        import ast
        module = runpy.run_path(str(CORE_DIR / 'services/product_menu_source.py'))
        facts = module['native_facts']()
        source = ast.literal_eval(
            _root('data/product_policy_menu_sync.xml').find('.//value').get('eval')
        )
        _contract, declaration = module['project'](
            module['resolve_native_source'](source, facts)
        )
        declared = {
            menu['menu_xmlid']
            for product in declaration['products']
            if product.get('product_key') == 'construction.standard'
            for group in product.get('menu_groups') or []
            if group.get('center_key') == 'construction.center.product_configuration'
            for menu in group.get('menus') or []
        }
        root = 'smart_construction_core.menu_sc_business_config_center'
        actual = set()
        for xmlid, fact in facts.items():
            if xmlid == root or fact.get('type') != 'ir.ui.menu' or not fact.get('action'):
                continue
            chain = []
            current = xmlid
            while current in facts and current not in chain:
                chain.append(current)
                current = facts[current].get('parent_id')
            if root in chain and all(facts[key].get('active') != 'False' for key in chain):
                actual.add(xmlid)
        self.assertEqual(actual, declared)
        self.assertTrue(actual, "native configuration coverage must be nonempty")

    def test_initialization_native_button_references(self):
        import runpy
        facts = runpy.run_path(str(CORE_DIR / 'services/product_menu_source.py'))['native_facts']()
        root = _root('views/support/enterprise_initialization_views.xml')
        view = _arch(_record(root, 'view_sc_enterprise_initialization_form'))
        menu = root.find(".//menuitem[@id='menu_sc_enterprise_initialization']")
        self.assertEqual(menu.get('groups'), 'smart_construction_core.group_sc_cap_business_config_admin')
        buttons = view.findall('.//button')
        self.assertTrue(buttons)
        seen = set()
        for button in buttons:
            kind, name = button.get('type'), button.get('name', '').strip()
            self.assertIn(kind, {'action', 'object'})
            self.assertTrue(name)
            self.assertNotIn((kind, name), seen)
            seen.add((kind, name))
            if kind == 'object':
                self.assertTrue(name.isidentifier() and not name.startswith('_'), name)
                continue
            self.assertTrue(name.startswith('%(') and name.endswith(')d'))
            reference = name[2:-2]
            xmlid = (
                reference
                if '.' in reference
                else 'smart_construction_core.' + reference
            )
            module_name = xmlid.split('.', 1)[0]
            if module_name == 'smart_construction_core':
                self.assertIn(xmlid, facts)
                self.assertEqual(facts[xmlid]['type'], 'ir.actions.act_window')
            self.assertNotEqual(xmlid, 'smart_construction_core.action_sc_enterprise_initialization')

    def test_core_initialization_does_not_own_scenario_enablement(self):
        """The scene extension must compose enablement from native config facts."""
        root = _root("views/support/enterprise_initialization_views.xml")
        view = _arch(_record(root, "view_sc_enterprise_initialization_form"))
        self.assertIsNone(view.find(".//group[@name='enterprise_scenario_configuration']"))
        self.assertNotIn(
            "smart_construction_core.action_sc_product_scenario",
            {
                str(button.get("name") or "")
                for button in view.findall(".//button")
            },
        )

    def test_enterprise_and_organization_entries_preserve_scope_and_editability(self):
        initialization = _root("views/support/enterprise_initialization_views.xml")
        company_action = _record(initialization, "action_sc_enterprise_company")
        self.assertEqual(_field_text(company_action, "view_mode"), "form")
        self.assertIn("allowed_company_ids[0]", _field_text(company_action, "domain"))
        self.assertIn("'create': False", _field_text(company_action, "context"))
        self.assertIn("'delete': False", _field_text(company_action, "context"))
        company_form = _arch(_record(initialization, "view_sc_enterprise_company_form"))
        self.assertEqual(company_form.get("create"), "0")
        self.assertEqual(company_form.get("delete"), "0")
        self.assertIsNone(company_form.find(".//field[@name='currency_id']"))
        for field_name in ("name", "phone", "email", "website", "country_id", "city"):
            self.assertIsNotNone(company_form.find(".//field[@name='%s']" % field_name))

        organization = _root("views/support/organization_department_views.xml")
        organization_action = _record(organization, "action_sc_organization_department")
        self.assertEqual(_field_text(organization_action, "res_model"), "hr.department")
        self.assertEqual(_field_text(organization_action, "view_mode"), "tree,form")
        self.assertIn("Administration", _field_text(organization_action, "domain"))
        self.assertIn(
            "group_sc_cap_business_config_admin",
            _field_text(organization_action, "groups_id"),
        )
        organization_form = _arch(_record(organization, "view_sc_organization_department_form"))
        for field_name in ("name", "parent_id", "sc_manager_public_id", "company_id", "active"):
            self.assertIsNotNone(organization_form.find(".//field[@name='%s']" % field_name))
        self.assertEqual(
            organization_form.find(".//field[@name='child_ids']").get("readonly"),
            "1",
        )
        access = _access_rows()["access_hr_department_business_config"]
        self.assertEqual(
            (access["perm_read"], access["perm_write"], access["perm_create"], access["perm_unlink"]),
            ("1", "1", "1", "1"),
        )

    def test_job_entry_preserves_headcount_and_company_authority(self):
        root = _root("views/menu_product_contract_completion_v1.xml")
        action = _record(root, "action_sc_product_job_management_v1")
        self.assertEqual(_field_text(action, "res_model"), "hr.job")
        self.assertEqual(_field_text(action, "view_mode"), "tree,form")
        self.assertIn("'delete': False", _field_text(action, "context"))
        self.assertIn(
            "group_sc_cap_business_config_admin",
            _field_text(action, "groups_id"),
        )
        form = _arch(_record(root, "view_sc_product_job_form_v1"))
        self.assertEqual(form.get("delete"), "0")
        for field_name in (
            "sc_job_code", "name", "department_id", "company_id", "active",
            "expected_employees", "no_of_employee", "sc_responsibility", "sc_qualification",
        ):
            self.assertIsNotNone(form.find(".//field[@name='%s']" % field_name))
        self.assertEqual(
            form.find(".//field[@name='no_of_employee']").get("readonly"),
            "1",
        )
        rules = _root("security/sc_record_rules.xml")
        rule = _record(rules, "rule_hr_job_sc_business_config_company")
        self.assertIn("company_id", _field_text(rule, "domain_force"))

    def test_people_and_account_entry_preserve_company_scope_and_safe_fields(self):
        root = _root("views/support/runtime_user_management_views.xml")
        action = _record(root, "action_sc_runtime_user_management")
        self.assertEqual(_field_text(action, "res_model"), "res.users")
        self.assertIn("sc_runtime_company_maintainable", _field_text(action, "domain"))
        self.assertIn(
            "sc_runtime_user_management",
            _field_text(action, "context"),
        )
        self.assertIn(
            "group_sc_cap_business_config_admin",
            _field_text(action, "groups_id"),
        )
        tree = _arch(_record(root, "view_sc_runtime_user_tree"))
        self.assertEqual(
            (tree.get("create"), tree.get("edit"), tree.get("delete")),
            ("1", "1", "0"),
        )
        form = _arch(_record(root, "view_sc_runtime_user_form"))
        for field_name in (
            "name", "mobile", "email", "login", "active",
            "password", "company_id",
        ):
            self.assertIsNotNone(form.find(".//field[@name='%s']" % field_name))
        for view_id in ("view_sc_runtime_user_tree", "view_sc_runtime_user_form", "view_sc_runtime_user_search"):
            arch = _arch(_record(root, view_id))
            self.assertIsNone(arch.find(".//field[@name='phone']"))
            self.assertEqual(arch.find(".//field[@name='mobile']").get("string"), "手机号")
        for field_name in (
            "employee_id",
            "sc_personnel_department_id",
            "sc_personnel_job_id",
            "sc_personnel_active",
            "sc_profile_document_ids",
        ):
            self.assertIsNone(form.find(".//field[@name='%s']" % field_name))
        employee_action = _record(root, "action_sc_employee_management")
        self.assertEqual(_field_text(employee_action, "res_model"), "res.users")
        self.assertIn(
            "sc_runtime_user_management",
            _field_text(employee_action, "context"),
        )
        employee_tree = _arch(_record(root, "view_sc_employee_tree"))
        employee_form = _arch(_record(root, "view_sc_employee_form"))
        self.assertEqual(
            (employee_tree.get("create"), employee_tree.get("delete")),
            ("0", "0"),
        )
        self.assertEqual(
            (employee_form.get("create"), employee_form.get("delete")),
            ("0", "0"),
        )
        for field_name in (
            "employee_id",
            "sc_personnel_department_id",
            "sc_personnel_job_id",
            "sc_personnel_active",
            "sc_profile_document_ids",
        ):
            self.assertIsNotNone(
                employee_form.find(".//field[@name='%s']" % field_name)
            )
        self.assertIsNone(employee_form.find(".//field[@name='phone']"))
        self.assertIsNone(employee_form.find(".//field[@name='work_phone']"))
        self.assertEqual(
            employee_form.find(".//button[@name='action_sc_edit_employee_work_phone']").get("invisible"),
            "not employee_id",
        )
        work_phone_form = _record(root, "view_sc_employee_work_phone_form")
        self.assertEqual(_field_text(work_phone_form, "model"), "hr.employee")
        self.assertIsNotNone(_arch(work_phone_form).find(".//field[@name='work_phone']"))
        for forbidden in (
            "company_ids",
            "sc_user_role_group_ids",
            "sc_user_permission_group_ids",
            "sc_project_member_assignment_ids",
        ):
            self.assertIsNone(form.find(".//field[@name='%s']" % forbidden))
        access = _access_rows()["access_res_users_business_config_user"]
        self.assertEqual(
            (access["perm_read"], access["perm_write"], access["perm_create"], access["perm_unlink"]),
            ("1", "1", "1", "0"),
        )

    def test_business_permission_entry_preserves_role_and_project_boundaries(self):
        root = _root("views/menu_product_contract_completion_v1.xml")
        action = _record(root, "action_sc_product_data_permission_v1")
        self.assertEqual(_field_text(action, "res_model"), "res.users")
        self.assertIn("sc_runtime_company_maintainable", _field_text(action, "domain"))
        self.assertIn("'create': False", _field_text(action, "context"))
        self.assertIn("'delete': False", _field_text(action, "context"))
        groups = _field_text(action, "groups_id")
        self.assertIn("group_sc_cap_business_config_admin", groups)
        self.assertNotIn("group_sc_cap_config_admin", groups)

        runtime = _root("views/support/runtime_user_management_views.xml")
        form = _arch(_record(runtime, "view_sc_data_permission_user_form"))
        self.assertEqual(form.get("create"), "0")
        self.assertEqual(form.get("delete"), "0")
        for field_name in ("name", "login", "active"):
            field = form.find(
                ".//group[@name='sc_permission_identity']/field[@name='%s']" % field_name
            )
            self.assertEqual(field.get("readonly"), "1")
        for field_name in ("company_id", "company_ids"):
            field = form.find(
                ".//group[@name='sc_permission_company_scope']/field[@name='%s']" % field_name
            )
            self.assertIsNotNone(field)
            self.assertNotEqual(field.get("readonly"), "1")
        role_field = form.find(
            ".//group[@name='sc_permission_business_roles']/field[@name='sc_business_role_ids']"
        )
        self.assertEqual(role_field.get("readonly"), "1")
        role_action = form.find(
            ".//group[@name='sc_permission_business_roles']/button[@name='action_sc_manage_business_roles']"
        )
        self.assertEqual(role_action.get("type"), "object")
        assignment_field = form.find(
            ".//group[@name='sc_permission_project_scope']/field[@name='sc_project_member_assignment_ids']"
        )
        self.assertEqual(assignment_field.get("readonly"), "not id")
        self.assertEqual(
            assignment_field.find("./tree/field[@name='project_id']").get("readonly"),
            "id",
        )


if __name__ == "__main__":
    unittest.main()
