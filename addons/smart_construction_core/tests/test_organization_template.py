from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest.mock import patch

from lxml import etree
from psycopg2 import IntegrityError
from psycopg2.errors import SerializationFailure

from odoo import Command, SUPERUSER_ID, api, sql_db
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, new_test_user, tagged

from ..wizard.organization_template import _template_rows
from .test_product_capability_contract_matrix import ProductCapabilityContractFacts


@tagged("post_install", "-at_install", "sc_gate", "org_template")
class TestOrganizationTemplate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Organization template test"})
        cls.other = cls.env["res.company"].create({"name": "Other organization test"})
        cls.admin = new_test_user(
            cls.env, login="org_template_config", company_id=cls.company.id,
            company_ids=[Command.set((cls.company | cls.other).ids)],
            groups="base.group_user,smart_construction_core.group_sc_cap_business_config_admin",
        )
        cls.regular = new_test_user(
            cls.env, login="org_template_reader", company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)],
            groups="base.group_user,smart_construction_core.group_sc_cap_data_read",
        )

    def _wizard(self, **values):
        model = self.env["sc.organization.template.wizard"].with_user(self.admin).with_company(self.company)
        self.assertFalse(model.env.su)
        return model.create(values)

    def _records(self, model, company=None):
        return self.env[model].with_context(active_test=False).search([
            ("company_id", "=", (company or self.company).id),
        ])

    def test_full_adoption_and_user_changes_survive_replay(self):
        departments, jobs, mapping = _template_rows()
        self.assertEqual(len(departments), 11)
        self.assertEqual(len(jobs), 32)
        self.assertFalse(set(departments.values()) & set(self._records("hr.department").mapped("name")))
        self.assertFalse(self._records("hr.job"))
        authority_models = ("res.users", "hr.employee", "sc.user.role.assignment", "sc.approval.policy", "sc.approval.step")
        authority_population = {model: self.env[model].search_count([]) for model in authority_models}
        wizard = self._wizard()
        wizard.action_preview()
        self.assertEqual((wizard.create_count, wizard.reuse_count, wizard.conflict_count, wizard.skip_count), (43, 0, 0, 0))
        result = wizard.action_apply()
        self.assertEqual(result["res_id"], wizard.id)
        self.assertEqual(wizard.state, "done")
        after = self._records("hr.job")
        self.assertEqual(len(after), 32)
        for record in after:
            code = record.sc_job_code
            self.assertEqual(record.department_id.name, departments[mapping[code]], code)
            self.assertEqual(record.sc_responsibility, jobs[code]["sc_responsibility"], code)
            self.assertEqual(record.sc_qualification, jobs[code]["sc_qualification"], code)
            self.assertFalse(record.department_id.parent_id)
            self.assertFalse(record.department_id.manager_id)
        self.assertEqual({model: self.env[model].search_count([]) for model in authority_models}, authority_population)
        self.assertEqual(wizard.action_apply(), result)

        job = after.filtered(lambda row: row.sc_job_code == "GOV-001")
        department = job.department_id
        department.with_user(self.admin).write({"name": "企业决策组"})
        job.with_user(self.admin).write({"name": "执行总经理", "active": False})
        replay = self._wizard()
        replay.line_ids.filtered(lambda row: row.code == "GOV-001").allow_inactive = True
        replay.action_preview()
        self.assertEqual((replay.create_count, replay.reuse_count), (0, 43))
        replay.action_apply()
        self.assertEqual(self._records("hr.job"), after)
        self.assertEqual(department.name, "企业决策组")
        self.assertEqual(job.name, "执行总经理")
        self.assertFalse(job.active)

    def test_partial_departments_do_not_create_jobs_or_unselected_departments(self):
        wizard = self._wizard(departments_only=True)
        wizard.line_ids.filtered(lambda row: row.code != "D08").selected = False
        wizard.action_preview()
        self.assertEqual((wizard.create_count, wizard.skip_count), (1, 42))
        wizard.action_apply()
        self.assertFalse(self._records("hr.job"))
        self.assertEqual(self._records("sc.organization.template.department").department_id.name, "采购部")

    def test_matches_and_conflicts_preserve_existing_company_facts(self):
        department_model = self.env["hr.department"]
        first = department_model.create({"name": "总经办", "company_id": self.company.id})
        second = department_model.create({"name": "总经办", "company_id": self.company.id})
        foreign = department_model.create({"name": "总经办", "company_id": self.other.id})
        existing = self.env["hr.job"].create({
            "name": "负责人", "sc_job_code": "GOV-001", "company_id": self.company.id,
            "department_id": first.id, "active": False,
        })
        self.env["hr.job"].create({"name": "副总经理", "sc_job_code": "OWN-01", "company_id": self.company.id})
        wizard = self._wizard()
        wizard.action_preview()
        self.assertEqual(wizard.preview["D01"]["status"], "conflict")
        self.assertEqual(wizard.preview["GOV-001"]["status"], "conflict")
        self.assertEqual(wizard.preview["GOV-002"]["status"], "conflict")
        line = wizard.line_ids.filtered(lambda row: row.code == "D01")
        line.department_id = foreign
        with self.assertRaises(AccessError):
            wizard.action_preview()
        second.active = False
        line.department_id = second
        wizard.action_preview()
        self.assertEqual(wizard.preview["D01"]["status"], "conflict")
        line.allow_inactive = True
        wizard.line_ids.filtered(lambda row: row.code == "GOV-001").allow_inactive = True
        wizard.line_ids.filtered(lambda row: row.code == "GOV-002").selected = False
        wizard.action_preview()
        self.assertFalse(wizard.conflict_count)
        wizard.action_apply()
        self.assertEqual(self._records("sc.organization.template.department").filtered(
            lambda row: row.template_code == "D01",
        ).department_id, second)
        self.assertFalse(second.active)
        self.assertEqual(existing.department_id, first)
        self.assertFalse(existing.active)
        self.assertEqual(set(self._records("hr.department", self.other).filtered(lambda row: row.name == "总经办").ids), {foreign.id})

    def test_preview_stales_and_company_or_user_switch_is_denied(self):
        wizard = self._wizard()
        wizard.action_preview()
        with self.assertRaises(AccessError):
            wizard.with_company(self.other).action_apply()
        with self.assertRaises(AccessError):
            wizard.with_user(self.regular).action_preview()
        with self.assertRaises(AccessError):
            self.env[wizard._name].with_user(self.regular).create({})
        self.env["hr.department"].create({"name": "总经办", "company_id": self.company.id})
        with self.assertRaisesRegex(UserError, "重新预览"):
            wizard.action_apply()
        self.assertFalse(self._records("hr.job"))
        wizard.action_preview()
        self.assertEqual(wizard.preview["D01"]["status"], "reuse")
        wizard.action_apply()

    def test_template_drift_requires_reopening_and_refreshes_rows(self):
        original = _template_rows()
        swapped = deepcopy(original)
        mapping = swapped[2]
        mapping["SUP-003"], mapping["SUP-001"] = mapping["SUP-001"], mapping["SUP-003"]
        changed_duties = deepcopy(original)
        changed_duties[1]["SUP-003"]["sc_responsibility"] = "新的采购岗位职责"
        wizard = self._wizard()
        wizard.action_preview()
        stale_lines = wizard.default_get(["line_ids"])["line_ids"]
        initial_departments = self._records("hr.department")
        for label, template in (("department mapping", swapped), ("job duties", changed_duties)):
            with self.subTest(label), patch(
                "odoo.addons.smart_construction_core.wizard.organization_template._template_rows",
                return_value=template,
            ):
                with self.assertRaisesRegex(UserError, "重新打开"):
                    wizard.action_apply()
                with self.assertRaisesRegex(UserError, "重新打开"):
                    wizard.action_preview()
                with self.assertRaisesRegex(UserError, "重新打开"):
                    self._wizard(line_ids=stale_lines).action_preview()
                self.assertEqual(self._records("hr.department"), initial_departments)
                self.assertFalse(self._records("hr.job"))
                fresh = self._wizard()
                fresh.action_preview()
                row = fresh.line_ids.filtered(lambda line: line.code == "SUP-003")
                self.assertEqual(row.department_label, template[0][template[2]["SUP-003"]])
                self.assertEqual(row.responsibility, template[1]["SUP-003"]["sc_responsibility"])

    def test_failed_job_creation_rolls_back_departments_and_template_matches(self):
        wizard = self._wizard()
        wizard.action_preview()
        before = self._records("hr.department").ids
        with patch.object(type(self.env["hr.job"]), "create", side_effect=UserError("rollback")):
            with self.assertRaisesRegex(UserError, "rollback"):
                wizard.action_apply()
        self.assertEqual(self._records("hr.department").ids, before)
        self.assertFalse(self._records("sc.organization.template.department"))
        self.assertFalse(self._records("hr.job"))
        self.assertEqual(wizard.state, "preview")

    def test_two_previews_and_database_conflict_guard(self):
        first, second = self._wizard(), self._wizard()
        first.action_preview()
        second.action_preview()
        first.action_apply()
        with self.assertRaisesRegex(UserError, "重新预览"):
            second.action_apply()
        links = self._records("sc.organization.template.department")
        link = links[0]
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            links.with_user(self.admin).with_company(self.company).create({
                "company_id": self.company.id, "template_code": link.template_code,
                "department_id": link.department_id.id,
            })
        self.assertEqual(len(self._records("sc.organization.template.department")), 11)
        self.assertEqual(len(self._records("hr.job")), 32)

    def test_native_actions_and_wizard_contract_source(self):
        action = self.env.ref("smart_construction_core.action_sc_organization_template_wizard")
        self.assertEqual(action.target, "new")
        self.assertEqual(action.res_model, "sc.organization.template.wizard")
        for xmlid, model in (
            ("view_sc_organization_department_tree", "hr.department"),
            ("view_sc_product_job_tree_v1", "hr.job"),
        ):
            view = self.env.ref(f"smart_construction_core.{xmlid}")
            arch = self.env[model].with_user(self.admin).get_view(view.id, "tree")["arch"]
            [launcher] = etree.fromstring(arch).xpath(f"./header/button[@name='{action.id}']")
            self.assertEqual(launcher.get("display"), "always")
            regular_model = self.env[model].with_user(self.regular)
            if model == "hr.job":
                with self.assertRaises(AccessError):
                    regular_model.get_view(view.id, "tree")
            else:
                denied = regular_model.get_view(view.id, "tree")["arch"]
                self.assertFalse(etree.fromstring(denied).xpath(f"./header/button[@name='{action.id}']"))
        arch = self.env[action.res_model].with_user(self.admin).get_view(action.view_id.id, "form")["arch"]
        form = etree.fromstring(arch)
        self.assertEqual(set(form.xpath("./footer/button/@name")), {"action_preview", "action_apply"})
        self.assertEqual(
            form.xpath("./field[@name='line_ids']/tree/field[@name='department_id']/@domain"),
            ["[('company_id', '=', parent.company_id)]"],
        )
        self.assertEqual(
            set(form.xpath("./field[@name='line_ids']/tree/field[@force_save='1']/@name")),
            {"kind", "code", "label", "department_label", "responsibility", "qualification"},
        )

    def test_contract_projects_both_native_launchers(self):
        actor = self._wizard().env
        wizard_action = self.env.ref("smart_construction_core.action_sc_organization_template_wizard")
        for xmlid in ("menu_sc_organization_department", "menu_sc_product_job_management_v1"):
            menu = self.env.ref(f"smart_construction_core.{xmlid}")
            contract = ProductCapabilityContractFacts._contract_for(self, actor, menu.action, menu, "tree")
            buttons = ProductCapabilityContractFacts._contract_buttons(contract)
            self.assertIn(("action", str(wizard_action.id)), {(row["type"], row["name"]) for row in buttons})
        wizard = ProductCapabilityContractFacts._contract_for(
            self, actor, wizard_action, None, "form", render_profile="create",
        )
        self.assertEqual(wizard["runtimeContract"]["interactionMode"], "wizard")
        footer_actions = {
            row["button"]["name"]: row["presentation"]["tier"]
            for row in wizard["actionContract"]["actionRuleList"]
            if row.get("button") and row.get("presentation", {}).get("region") == "footer"
        }
        self.assertEqual(footer_actions["action_preview"], "primary")
        self.assertEqual(footer_actions["action_apply"], "secondary")
        self.assertEqual([name for name, tier in footer_actions.items() if tier == "primary"], ["action_preview"])
        defaults = actor[wizard_action.res_model].default_get(["company_id", "line_ids"])
        self.assertEqual(defaults["company_id"], self.company.id)
        self.assertEqual(len(defaults["line_ids"]), 43)
        self.assertTrue(all(values["selected"] for _op, _id, values in defaults["line_ids"]))



@tagged("post_install", "-at_install", "sc_gate", "org_template")
class TestOrganizationTemplateConcurrency(TransactionCase):
    def test_independent_transactions_cannot_both_adopt(self):
        database_name = self.env.cr.dbname
        if not database_name.startswith("sc_test_"):
            self.skipTest("Committed concurrency fixtures require a disposable local.test database.")
        database = sql_db.db_connect(database_name)
        with database.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '10s'")
            setup = api.Environment(cursor, SUPERUSER_ID, {"no_reset_password": True})
            company = setup["res.company"].create({"name": "Concurrent organization adoption test"})
            user = new_test_user(
                setup, login="org_template_concurrent", company_id=company.id,
                company_ids=[Command.set(company.ids)],
                groups="base.group_user,smart_construction_core.group_sc_cap_business_config_admin",
            )
            company_id, user_id = company.id, user.id
            model = setup["sc.organization.template.wizard"].with_user(user).with_company(company)
            wizards = model.create([{}, {}])
            for wizard in wizards:
                wizard.action_preview()
            wizard_ids = wizards.ids
            cursor.commit()

        barrier = Barrier(2)

        def confirm(wizard_id):
            with database.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '15s'")
                actor = api.Environment(cursor, user_id, {"allowed_company_ids": [company_id]})
                wizard = actor["sc.organization.template.wizard"].browse(wizard_id)
                if wizard.state != "preview":
                    raise AssertionError("Expected both initial previews before adopting.")
                barrier.wait(timeout=15)
                try:
                    wizard.action_apply()
                    cursor.commit()
                    return "adopted"
                except (IntegrityError, SerializationFailure, UserError):
                    cursor.rollback()
                    return "rejected"

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = [workers.submit(confirm, wizard_id) for wizard_id in wizard_ids]
            self.assertCountEqual([result.result(timeout=45) for result in results], ["adopted", "rejected"])

        with database.cursor() as cursor:
            actor = api.Environment(cursor, user_id, {"allowed_company_ids": [company_id]})
            company_domain = [("company_id", "=", company_id)]
            links = actor["sc.organization.template.department"].search(company_domain)
            self.assertEqual(len(links), 11)
            self.assertEqual(len(links.department_id), 11)
            self.assertEqual(actor["hr.job"].search_count(company_domain), 32)
            states = actor["sc.organization.template.wizard"].browse(wizard_ids).mapped("state")
            self.assertCountEqual(states, ["done", "preview"])
