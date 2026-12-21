import json
import runpy
import os
import hashlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.contract_version_negotiation import (
    WEB_CLIENT_CONTRACT_CAPABILITIES,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from ..services.scenario_product_declarations import (
    DIRECT_CONFIGURATION_MENU_XMLIDS,
    DIRECT_PLATFORM_MENU_XMLIDS,
    DIRECT_WORKSPACE_MENU_XMLIDS,
)
from ..models.support.product_scenario import NAVIGATION_ENTRY_SCOPE_MARKER
from ..services.scenario_surface_projection import (
    _apply_scene_target_projection,
    project_authorized_nav_with_env,
    load_maintained_runtime_surface,
    runtime_menu_scope,
)
from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
    business_key,
    business_states,
    filter_business_authority,
    location_business_enabled,
)
from odoo.addons.smart_core.tests.native_model_field_reconciliation import (
    NativeModelFieldReconciliationMixin,
)
from .configuration_fact_reconciliation import (
    ConfigurationFactReconciliationMixin,
)


@tagged('post_install', '-at_install', 'sc_gate', 'scenario_direct_initialization')
class TestScenarioDirectInitialization(
    ConfigurationFactReconciliationMixin,
    NativeModelFieldReconciliationMixin,
    TransactionCase,
):
    """Run in local.test against installed declarations and isolated test records."""

    def _assert_installed_native_button_authority(self):
        from odoo.addons.smart_core.core.native_action_permission import (
            AUTHORITY_ATTRIBUTES, BUSINESS_ACTIONS, READONLY_NAVIGATION, READ_SCOPED,
            button_access_mode, declared_model, model_action_authority,
        )

        checked = set()
        for model_name, registered in self.env.registry.models.items():
            declarations = [
                attributes for extension in registered.__mro__
                if (attributes := vars(extension)).keys() & AUTHORITY_ATTRIBUTES
                and declared_model(attributes.get("_name"), attributes.get("_inherit")) == model_name
            ]
            if not declarations:
                continue
            model = self.env[model_name]
            authority = model_action_authority(model)
            expected = {}
            expected_business = {}
            for attributes in declarations:
                checked.update(attributes.keys() & AUTHORITY_ATTRIBUTES)
                for access_attribute in (READONLY_NAVIGATION, READ_SCOPED):
                    for method in attributes.get(access_attribute, ()):
                        expected[method] = "read"
                for method, mode, key, label, parameter in attributes.get(BUSINESS_ACTIONS, ()):
                    expected[method] = mode
                    expected_business[method] = (method, mode, key, label, parameter)
            self.assertEqual(authority.business_actions, expected_business, model_name)
            self.assertEqual({method: mode for method, (mode, _) in authority.access.items()}, expected, model_name)
            for method, mode in expected.items():
                self.assertTrue(callable(getattr(model, method, None)), f"{model_name}.{method}")
                self.assertEqual(button_access_mode(model, method), mode, f"{model_name}.{method}")
        self.assertTrue({READONLY_NAVIGATION, BUSINESS_ACTIONS} <= checked,
                        "installation must include explicit readonly access and parameterized business operations")

    def _assert_native_fact_lifecycle_form(self, item, menu, state, *, editable_field, expected_actions=None, user=None):
        from odoo.addons.smart_core.core.native_action_permission import (
            action_rule_allows_execution,
            action_status_allows_execution,
            resolve_action_status,
        )
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        matrix = ProductCapabilityContractFacts
        item = item.with_user(user or self.env.ref("base.user_root"))
        actor = item.env
        expected_actions = expected_actions or {
            "draft": {"action_submit", "action_done", "action_cancel"},
            "in_progress": {"action_done", "action_cancel", "action_reset_draft"},
            "cancel": {"action_reset_draft"},
            "done": set(),
        }
        lifecycle_buttons = set().union(*expected_actions.values())
        form = matrix._contract_for(
            self, actor, menu.action, menu, "form", record_id=item.id, render_profile="edit",
        )
        self.assertNotIn("workflowContract", form)
        self.assertEqual(form["dataContract"]["mainData"]["state"], state)
        status = form["statusContract"]
        global_status = status["globalStatus"]
        editable = state in {"draft", "in_progress"}
        self.assertNotIn("approvalPhase", global_status)
        self.assertEqual(global_status["effectiveRecordCapabilities"]["write"], editable)
        self.assertEqual(global_status["effectiveRenderProfile"], "edit" if editable else "readonly")
        self.assertEqual(bool(matrix._assert_platform_persistence_alignment(
            actor[item._name], form, render_profile="edit",
        )), editable)
        native_view = matrix._native_view(actor, menu.action, "form", record_id=item.id)
        visible_buttons = {
            row["name"] for row in matrix._native_buttons(native_view, actor=actor, record=item)
        }
        self.assertEqual(visible_buttons & lifecycle_buttons, expected_actions[state])
        statusbar, = native_view._get_combined_arch().xpath("//field[@name='state'][@widget='statusbar']")
        self.assertEqual(statusbar.get("statusbar_visible"), "draft,in_progress,done,cancel")
        statuses = status["buttonStatus"]
        rules = form["actionContract"]["actionRuleList"]
        actionable = set()
        for button in matrix._contract_buttons(form):
            if button["name"] not in lifecycle_buttons:
                continue
            rule = button["rule"]
            button_status = resolve_action_status(rule, statuses, action_rules=rules)
            if button_status and action_status_allows_execution(button_status) and action_rule_allows_execution(rule):
                actionable.add(button["name"])
        self.assertEqual(actionable, expected_actions[state])
        widget_key = f"field.{editable_field}"
        field_states = [
            row["readonly"] for row in status["widgetStatus"]
            if row["widgetId"] == widget_key or row["widgetId"].startswith(f"{widget_key}.occ.")
        ]
        self.assertTrue(field_states, f"{editable_field} must have a form field status")
        self.assertEqual(set(field_states), {not editable})

    def _assert_workbench_native_lifecycle(self):
        menu = self.env.ref("smart_construction_core.menu_sc_workbench_my_todo_fact")
        model = self.env["sc.workbench.item"]
        with self.env.cr.savepoint() as workbench_fixture:
            values = {"name": "工作台事项生命周期验证", "fact_type": "my_todo"}
            with self.assertRaisesRegex(UserError, "必须从草稿开始"):
                model.with_context(default_state="done").create(values.copy())
            item = model.create(values)
            for transition, state, denied in (
                (None, "draft", item.action_reset_draft),
                (item.action_submit, "in_progress", item.action_submit),
                (item.action_cancel, "cancel", item.action_done),
                (item.action_reset_draft, "draft", None),
                (item.action_done, "done", None),
            ):
                if transition:
                    transition()
                item.invalidate_recordset(["state"])
                self.assertEqual(item.state, state)
                if denied:
                    with self.assertRaisesRegex(UserError, "当前状态不允许此操作"), self.env.cr.savepoint():
                        denied()
                    item.invalidate_recordset(["state"])
                    self.assertEqual(item.state, state)

                self._assert_native_fact_lifecycle_form(item, menu, state, editable_field="name")
                if state == "cancel":
                    with self.assertRaisesRegex(UserError, "须重置为草稿"), self.env.cr.savepoint():
                        item.write({"name": "不能修改"})
                    item.invalidate_recordset(["name"])
                    self.assertEqual(item.name, "工作台事项生命周期验证")

            for operation in (
                item.action_submit, item.action_done, item.action_cancel, item.action_reset_draft,
                lambda: item.write({"state": "draft"}),
                lambda: item.write({"name": "不能修改"}),
            ):
                with self.assertRaisesRegex(AccessError, "已完成的工作台事项不能修改"), self.env.cr.savepoint():
                    operation()
                item.invalidate_recordset(["state", "name"])
                self.assertEqual(item.state, "done")
                self.assertEqual(item.name, "工作台事项生命周期验证")

            alternate = model.create({"name": "工作台事项合法转换验证", "fact_type": "my_todo"})
            for transition, state in (
                (alternate.action_cancel, "cancel"), (alternate.action_reset_draft, "draft"),
                (alternate.action_submit, "in_progress"), (alternate.action_reset_draft, "draft"),
                (alternate.action_submit, "in_progress"), (alternate.action_done, "done"),
            ):
                transition()
                alternate.invalidate_recordset(["state"])
                self.assertEqual(alternate.state, state)
            workbench_fixture.rollback()
        self.assertFalse((item | alternate).exists())

    def _assert_document_admin_native_lifecycle(self):
        model = self.env["sc.document.admin.document"]
        with self.env.cr.savepoint() as document_fixture:
            records = model.browse()
            for menu_xmlid, editable_field, facts in (
                ("menu_sc_certificate_registration", "certificate_no", {
                    "fact_type": "certificate_registration", "certificate_name": "证照验证",
                    "certificate_no": "FACT-CERT", "holder_name": "资料验证企业",
                    "issue_date": "2026-01-01", "valid_until": "2027-01-01",
                }),
                ("menu_sc_product_policy_document_v1", "policy_version", {
                    "fact_type": "policy_document", "document_title": "制度验证",
                    "policy_version": "V1", "policy_effective_date": "2026-01-01",
                    "policy_expiry_date": "2027-01-01",
                }),
            ):
                menu = self.env.ref(f"smart_construction_core.{menu_xmlid}")
                with self.assertRaisesRegex(UserError, "必须从草稿开始"):
                    model.create({"name": "不能直接完成的资料证照", **facts, "state": "done"})
                item = model.create({"name": "资料证照原生办理验证", **facts})
                self.assertEqual(item.company_id, self.env.company)
                records |= item
                for operation, state in (
                    (None, "draft"), (item.action_submit, "in_progress"),
                    (item.action_cancel, "cancel"), (item.action_reset_draft, "draft"),
                    (item.action_done, "done"),
                ):
                    if operation:
                        operation()
                    item.invalidate_recordset(["state"])
                    self.assertEqual(item.state, state)
                    self._assert_native_fact_lifecycle_form(item, menu, state, editable_field=editable_field)
                    if state == "cancel":
                        with self.assertRaisesRegex(UserError, "不能修改内容"), self.env.cr.savepoint():
                            item.write({"state": "draft", editable_field: "不能同时修改"})
                        self.assertEqual(item.state, "cancel")
                        with self.assertRaisesRegex(UserError, "当前状态不允许此操作"), self.env.cr.savepoint():
                            item.action_done()

                with self.assertRaisesRegex(UserError, "当前状态不允许此操作"), self.env.cr.savepoint():
                    item.action_reset_draft()
                with self.assertRaisesRegex(UserError, "不能修改内容"), self.env.cr.savepoint():
                    item.write({editable_field: "不能修改"})
                self.assertEqual(item[editable_field], facts[editable_field])
                item.action_archive()
                self.assertFalse(item.active)
                item.action_unarchive()
                self.assertTrue(item.active)
                self.assertEqual(item.state, "done")

            records |= self._assert_document_admin_state_requirements(model)
            document_fixture.rollback()
        self.assertFalse(records.exists())

    def _assert_document_admin_state_requirements(self, model):
        certificate = {
            "fact_type": "certificate_registration",
            "certificate_name": "证照校验",
            "certificate_no": "FACT-CERT-VALID",
            "holder_name": "资料验证企业",
            "issue_date": "2026-01-01",
            "valid_until": "2027-01-01",
        }
        policy = {
            "fact_type": "policy_document",
            "document_title": "制度校验",
            "policy_effective_date": "2026-01-01",
            "policy_expiry_date": "2027-01-01",
        }
        records = model.browse()
        for good_values, invalid_values, error in (
            (policy, {"policy_expiry_date": "2025-01-01"}, "制度生效日期"),
            (certificate, {"valid_until": "2025-01-01"}, "发证日期"),
            (certificate, {"certificate_no": False}, "证照编号"),
        ):
            with self.subTest(requirement=error):
                corrected_values = {field: good_values[field] for field in invalid_values}
                checked_fields = ["state", "description", *invalid_values]
                item = model.create({"name": "资料证照状态校验", **good_values, **invalid_values})
                records |= item
                original = item.read(checked_fields)
                for state, action in (("in_progress", item.action_submit), ("done", item.action_done)):
                    with self.subTest(target=state):
                        # Keep the assertion outside any test savepoint to verify model rollback.
                        with self.assertRaisesRegex(ValidationError, error):
                            action()
                        with self.assertRaisesRegex(ValidationError, error):
                            item.write({"state": state})
                        item.invalidate_recordset(checked_fields)
                        self.assertEqual(item.read(checked_fields), original)

                item.write({**corrected_values, "state": "in_progress"})
                self.assertEqual(item.state, "in_progress")
                valid_progress = item.read(checked_fields)
                with self.assertRaisesRegex(ValidationError, error):
                    item.write({**invalid_values, "state": "done", "description": "不得保留"})
                item.invalidate_recordset(checked_fields)
                self.assertEqual(item.read(checked_fields), valid_progress)
                item.write({"state": "done"})
                self.assertEqual(item.state, "done")

                draft = model.create({"name": "资料证照组合写入校验", **good_values})
                records |= draft
                valid_draft = draft.read(checked_fields)
                with self.assertRaisesRegex(ValidationError, error):
                    draft.write({**invalid_values, "state": "in_progress", "description": "不得保留"})
                draft.invalidate_recordset(checked_fields)
                self.assertEqual(draft.read(checked_fields), valid_draft)
                draft.write(invalid_values)
                draft.write({**corrected_values, "state": "done"})
                self.assertEqual(draft.state, "done")
        return records

    def _assert_unpublished_native_fact_forms(self):
        from lxml import etree
        from odoo.tools.safe_eval import safe_eval
        from types import SimpleNamespace
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        expected = {
            "draft": {"action_submit", "action_done", "action_cancel"},
            "in_progress": {"action_done", "action_cancel", "action_reset_draft"},
            "cancel": {"action_reset_draft"},
            "done": set(),
        }
        observed_views = set()
        with self.env.cr.savepoint() as fixture:
            department = self.env["hr.department"].create({"name": "行政办理验证"})
            for model_name, view_xmlid, facts, field in (
                ("sc.dashboard.cockpit.fact", "view_sc_dashboard_cockpit_fact_form",
                 {"fact_type": "fund_cockpit", "metric_value": 25}, "metric_value"),
                ("sc.office.admin.document", "view_sc_office_admin_document_form", {
                    "fact_type": "leave_request", "department_id": department.id,
                    "leave_type": "annual", "start_datetime": "2026-01-01 08:00:00",
                    "end_datetime": "2026-01-02 08:00:00",
                }, "start_datetime"),
                ("sc.office.admin.document", "view_sc_office_admin_document_form", {
                    "fact_type": "seal_use", "department_id": department.id,
                    "seal_type": "company", "use_purpose": "归档验证", "use_date": "2026-01-01",
                }, "use_purpose"),
            ):
                model = self.env[model_name]
                item = model.create({"name": "原生办理验证", **facts})
                view_id = self.env.ref(f"smart_construction_core.{view_xmlid}").id
                native = model.get_view(view_id=view_id, view_type="form")
                root = etree.fromstring(native["arch"].encode())
                view = SimpleNamespace(_get_combined_arch=lambda: root)
                effective_id = int(native.get("id") or native.get("view_id") or 0)
                self.assertEqual(effective_id, view_id)
                observed_views.add(effective_id)
                statusbar, = root.xpath("//field[@name='state'][@widget='statusbar']")
                self.assertEqual(statusbar.get("statusbar_visible"), "draft,in_progress,done,cancel")
                field_node, = root.xpath(f"//field[@name='{field}']")
                for transition, state in (
                    (None, "draft"), (item.action_submit, "in_progress"),
                    (item.action_cancel, "cancel"), (item.action_reset_draft, "draft"),
                    (item.action_done, "done"),
                ):
                    if transition:
                        transition()
                    item.invalidate_recordset(["state"])
                    self.assertEqual(item.state, state)
                    self.assertEqual(
                        {button["name"] for button in ProductCapabilityContractFacts._native_buttons(view, record=item)},
                        expected[state],
                    )
                    self.assertEqual(item._sc_can_save_form(), state in ("draft", "in_progress"))
                    self.assertEqual(safe_eval(field_node.get("readonly"), {"state": state}), not item._sc_can_save_form())
                    if state == "cancel":
                        with self.assertRaisesRegex(UserError, "不能修改内容"), self.env.cr.savepoint():
                            item.write({"name": "不能修改"})
                with self.assertRaisesRegex(UserError, "当前状态不允许此操作"), self.env.cr.savepoint():
                    item.action_reset_draft()
                item.action_archive()
                item.action_unarchive()
                self.assertTrue(item.active)
                self.assertEqual(item.state, "done")
                if item.fact_type == "seal_use":
                    self.assertEqual(item.use_date, item.seal_use_date)
                    self.assertEqual(item.use_purpose, item.seal_text)

            invalid = self.env["sc.office.admin.document"].create({
                "name": "请假日期反例", "fact_type": "leave_request", "department_id": department.id,
                "leave_type": "annual", "start_datetime": "2026-01-02 08:00:00",
                "end_datetime": "2026-01-01 08:00:00",
            })
            with self.assertRaisesRegex(ValidationError, "请假开始时间"):
                invalid.write({"state": "done"})
            self.assertEqual(invalid.state, "draft")
            seal = self.env["sc.office.admin.document"].create({
                "name": "用印日期反例", "fact_type": "seal_use", "department_id": department.id,
                "seal_type": "company", "seal_text": "用印字段同步", "seal_use_date": "2026-01-02",
            })
            with self.assertRaisesRegex(ValidationError, "印章归还日期"):
                seal.write({"seal_return_date": "2026-01-01", "state": "done"})
            self.assertFalse(seal.return_date)
            self.assertEqual(seal.state, "draft")
            seal.write({"return_date": "2026-01-02", "state": "done"})
            self.assertEqual(seal.return_date, seal.seal_return_date)
            self.assertEqual(seal.state, "done")
            fixture.rollback()
        return observed_views

    def _assert_payroll_native_lifecycle(self):
        from .business_case import BusinessTransactionCase

        model = self.env["sc.hr.payroll.document"]
        menu = self.env.ref("smart_construction_core.menu_sc_product_social_fund_v1")
        expected = {
            "draft": {"action_submit", "action_cancel"},
            "in_progress": {"action_done", "action_cancel"},
            "cancel": {"action_reset_draft"},
            "done": set(),
        }
        with self.env.cr.savepoint() as fixture:
            company = self.env["res.company"].create({"name": "薪酬原生办理测试企业"})
            BusinessTransactionCase.register_business_company(company, tenant_key="native-payroll-workflow")
            def company_user(login, *capabilities):
                return self.env["res.users"].with_context(no_reset_password=True).create({
                    "name": login,
                    "login": login,
                    "company_id": company.id,
                    "company_ids": [(6, 0, company.ids)],
                    "groups_id": [(6, 0, [
                        self.env.ref("base.group_user").id,
                        *(self.env.ref(f"smart_construction_core.{key}").id for key in capabilities),
                    ])],
                })

            actor = company_user("native-payroll-contributions", "group_sc_cap_config_admin")
            contributions = model.with_user(actor).with_context(allowed_company_ids=company.ids)
            values = {
                "name": "公积金原生办理验证", "fact_type": "provident_fund_registration",
                "provident_fund_base": 2000, "company_amount": 100, "individual_amount": 100,
            }
            with self.assertRaisesRegex(UserError, "必须从草稿开始"):
                contributions.create({**values, "state": "done"})
            item = contributions.create(values)
            with self.assertRaisesRegex(UserError, "只有办理中"):
                item.action_done()
            with self.assertRaisesRegex(UserError, "正式办理动作"):
                item.write({"state": "in_progress"})
            for transition, state in (
                (None, "draft"), (item.action_submit, "in_progress"),
                (item.action_cancel, "cancel"), (item.action_reset_draft, "draft"),
                (item.action_submit, "in_progress"), (item.action_done, "done"),
            ):
                if transition:
                    transition()
                item.invalidate_recordset(["state"])
                self.assertEqual(item.state, state)
                if state == "in_progress":
                    with self.assertRaisesRegex(UserError, "只有已取消"):
                        item.action_reset_draft()
                self._assert_native_fact_lifecycle_form(
                    item, menu, state, editable_field="name", expected_actions=expected, user=actor,
                )
                if state in ("cancel", "done"):
                    with self.assertRaisesRegex(UserError, "不能修改内容"):
                        item.write({"company_amount": 999})
                    self.assertEqual(item.company_amount, 100)
                    item.write({"active": False})
                    self.assertFalse(item.active)
                    item.write({"active": True})
                    self.assertTrue(item.active)
            self._assert_project_salary_payment(company, company_user)
            fixture.rollback()
        self.assertFalse(item.exists())

    def _assert_project_salary_payment(self, company, company_user):
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        manager = company_user("native-payroll-manager", "group_sc_cap_project_manager")
        member = company_user("native-payroll-member", "group_sc_cap_project_user", "group_sc_cap_business_initiator")
        project = self.env["project.project"].with_context(allowed_company_ids=company.ids).create({
            "name": "薪资核算与发放", "company_id": company.id, "user_id": manager.id,
            "operation_strategy": "direct",
        })
        doc = self.env["sc.hr.payroll.document"].with_user(member).with_context(
            allowed_company_ids=company.ids,
        ).create({
            "fact_type": "salary_registration", "project_id": project.id, "employee_name": "示例人员",
            "period_year": 2026, "period_month": 12, "gross_amount": 1200,
            "deduction_amount": 200, "net_salary": 1000,
        })
        menu = self.env.ref("smart_construction_core.menu_sc_product_project_payroll_v1")
        matrix = ProductCapabilityContractFacts

        def native_buttons(record):
            view = matrix._native_view(record.env, menu.action, "form", record_id=record.id)
            return {
                row["name"] for row in matrix._native_buttons(view, actor=record.env, record=record)
            } & {"action_submit", "action_done", "action_cancel", "action_reset_draft"}

        self.assertEqual(native_buttons(doc), {"action_submit", "action_cancel"})
        doc.action_submit()
        self.assertEqual(native_buttons(doc), set())
        with self.assertRaises(UserError):
            doc.action_cancel()
        managed = doc.with_user(manager)
        self.assertEqual(native_buttons(managed), {"action_done", "action_cancel"})
        managed.action_done()
        self.assertFalse(managed._sc_can_save_form())
        self.assertEqual(native_buttons(managed), set())

        payment = managed.env["sc.hr.salary.payment"].create({
            "payroll_document_id": managed.id, "payment_amount": 600,
        })
        payment.action_submit()
        payment.action_confirm()
        self.assertEqual(managed.state, "done")
        self.assertEqual((managed.paid_amount, managed.unpaid_amount, managed.payment_state), (600, 400, "partial"))

    def _assert_native_draft_creation(self, model, values, target):
        with self.assertRaisesRegex(UserError, "必须从草稿开始"), self.env.cr.savepoint():
            model.create([values, {**values, "state": target}])
        with self.assertRaisesRegex(UserError, "必须从草稿开始"), self.env.cr.savepoint():
            model.with_context(default_state=target).create(values.copy())

    def _assert_native_issue_and_fund_operations(self):
        from lxml import etree
        from types import SimpleNamespace
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        native_views = set()

        def buttons(record, xmlid, *, check_statusbar_readonly=True):
            view = self.env.ref(f"smart_construction_core.{xmlid}")
            effective = record.get_view(view_id=view.id, view_type="form")
            root = etree.fromstring(effective["arch"].encode())
            self.assertEqual(int(effective.get("id") or effective.get("view_id") or 0), view.id)
            native_views.add(view.id)
            native = SimpleNamespace(_get_combined_arch=lambda: root)
            statusbar, = root.xpath("//field[@name='state'][@widget='statusbar']")
            if check_statusbar_readonly:
                self.assertEqual(statusbar.get("readonly"), "1")
            return {
                row["name"] for row in ProductCapabilityContractFacts._native_buttons(native, record=record)
            }

        for model_name, xmlid, draft_methods, terminal, terminal_methods in (
            ("sc.plan.version", "view_sc_plan_version_form", {"action_submit"}, "approved", set()),
            ("sc.attendance.checkin", "view_sc_attendance_checkin_form",
             {"action_submit", "action_cancel"}, "confirmed", set()),
        ):
            model = self.env[model_name]
            draft = model.new({"state": "draft"})
            finished = model.new({"state": terminal})
            self.assertTrue(draft._sc_can_save_form())
            self.assertFalse(finished._sc_can_save_form())
            for record, expected in ((draft, draft_methods), (finished, terminal_methods)):
                self.assertEqual(buttons(record, xmlid, check_statusbar_readonly=False), expected)

        for model_name, view, terminal in (
            ("construction.contract", "view_construction_contract_form", "closed"),
            ("sc.financing.loan", "view_sc_financing_loan_form", "done"),
            ("sc.self.funding.registration", "view_sc_self_funding_registration_form", "done"),
            ("sc.settlement.adjustment", "view_sc_settlement_adjustment_form", "confirmed"),
            ("sc.treasury.reconciliation", "view_sc_treasury_reconciliation_form", "reconciled"),
        ):
            model = self.env[model_name]
            self.assertIn("action_confirm", buttons(model.new({"state": "draft"}), view))
            self.assertNotIn("action_confirm", buttons(model.new({"state": terminal}), view))

        event = self.env["sc.contract.event"]
        for state, expected in (
            ("draft", {"action_submit", "action_cancel"}),
            ("rejected", {"action_submit", "action_cancel"}),
            ("approved", {"action_done"}),
            ("done", set()),
        ):
            record = event.new({"state": state})
            self.assertEqual(buttons(record, "view_sc_contract_event_form"), expected)
            self.assertEqual(record._sc_can_save_form(), state in ("draft", "rejected"))

        task = self.env["project.task"]
        extension = self.env.ref("smart_construction_core.view_task_form_sc_state")
        effective = task.get_view(view_id=extension.inherit_id.id, view_type="form")
        root = etree.fromstring(effective["arch"].encode())
        statusbar, = root.xpath("//header/field[@name='sc_state'][@widget='statusbar']")
        self.assertEqual(statusbar.get("readonly"), "1")
        native_statusbars = root.xpath("//header/field[starts-with(@widget, 'statusbar')]")
        self.assertEqual(native_statusbars[0].get("name"), "sc_state")
        lifecycle = {"action_prepare_task", "action_start_task", "action_mark_done"}
        for node in root.xpath("//button"):
            if node.get("name") not in lifecycle:
                node.getparent().remove(node)
        native = SimpleNamespace(_get_combined_arch=lambda: root)
        for state, names in (
            ("draft", {"action_prepare_task"}), ("ready", {"action_start_task"}),
            ("in_progress", {"action_mark_done"}), ("done", set()), ("cancelled", set()),
        ):
            record = task.new({"sc_state": state})
            self.assertEqual({row["name"] for row in ProductCapabilityContractFacts._native_buttons(native, record=record)}, names)
            self.assertEqual(record._sc_can_save_form(), state == "draft")
        native_views.add(extension.id)

        legacy = self.env["sc.workflow.instance"]
        self.assertFalse(legacy._legacy_runtime_enabled())
        for state in ("draft", "running"):
            instance = legacy.new({"state": state})
            self.assertEqual(buttons(instance, "view_sc_workflow_instance_form"), {"action_cancel"})

        with self.env.cr.savepoint() as fixture:
            project = self.env["project.project"].create({
                "name": "现场整改与资金验证", "company_id": self.env.company.id, "operation_strategy": "direct",
            })
            for kind in ("quality", "safety"):
                model = self.env[f"sc.{kind}.issue"]
                values = {"name": "发现问题", "project_id": project.id, "location": "现场"}
                self._assert_native_draft_creation(model, values, "closed")
                issue = model.create(values)
                view = f"view_sc_{kind}_issue_form"
                self.assertEqual(buttons(issue, view), {"action_submit", "action_cancel"})
                with self.assertRaisesRegex(UserError, "正式办理动作"):
                    issue.write({"state": "closed"})
                issue.action_submit()
                self.assertEqual(buttons(issue, view), {"action_cancel"})
                self.env[f"sc.{kind}.rectification"].create({"issue_id": issue.id, "result": "整改已登记"})
                self.assertEqual(issue.state, "rectifying")
                self.assertEqual(buttons(issue, view), {"action_cancel", "action_request_recheck"})
                issue.action_request_recheck()
                self.assertEqual(buttons(issue, view), {"action_cancel"})
                self.assertFalse(issue._sc_can_save_form())
                self.env[f"sc.{kind}.recheck"].create({"issue_id": issue.id, "result": "failed"})
                self.assertEqual(issue.state, "rectifying")
                issue.action_request_recheck()
                self.env[f"sc.{kind}.recheck"].create({"issue_id": issue.id, "result": "passed"})
                self.assertEqual(issue.state, "closed")
                self.assertTrue(issue.closed_date)
                self.assertEqual(buttons(issue, view), set())
                with self.assertRaisesRegex(UserError, "不能修改业务内容"):
                    issue.write({"location": "不能修改的现场"})
                self.assertEqual(issue.location, "现场")

            account = self.env["sc.fund.account"].create({"name": "资金账户验证"})
            model = self.env["sc.fund.account.operation"]
            values = {
                "operation_type": "balance_adjustment", "fund_account_id": account.id,
                "before_balance": 0, "after_balance": 250, "operation_reason": "余额对账",
            }
            self._assert_native_draft_creation(model, values, "done")
            operation = model.create(values)
            view = "view_sc_fund_account_operation_form"
            self.assertEqual(buttons(operation, view), {"action_confirm", "action_cancel"})
            operation.action_cancel()
            self.assertEqual(buttons(operation, view), {"action_reset_draft"})
            with self.assertRaisesRegex(UserError, "不能修改业务数据"):
                operation.write({"after_balance": 300})
            operation.action_reset_draft()
            with self.assertRaisesRegex(UserError, "正式办理动作"):
                operation.write({"state": "done"})
            operation.action_confirm()
            self.assertEqual(buttons(operation, view), {"action_done", "action_cancel"})
            with self.assertRaisesRegex(UserError, "不能修改业务数据"):
                operation.write({"operation_date": "2026-12-31"})
            operation.action_done()
            self.assertEqual(operation.state, "done")
            self.assertFalse(operation._sc_can_save_form())
            self.assertEqual(account.current_account_balance, 250)
            self.assertEqual(account.balance_source_operation_id, operation)
            self.assertEqual(buttons(operation, view), set())
            for changes in (
                {"after_balance": 300}, {"fund_account_id": False},
                {"operation_type": "fund_daily_report"}, {"amount": 400}, {"before_balance": 99},
            ):
                with self.subTest(changes=changes), self.assertRaisesRegex(UserError, "不能修改业务数据"):
                    operation.write(changes)
            operation.invalidate_recordset()
            account.invalidate_recordset()
            self.assertEqual(operation.after_balance, 250)
            self.assertEqual(operation.fund_account_id, account)
            self.assertEqual(account.current_account_balance, 250)
            self.assertEqual(account.balance_source_operation_id, operation)

            daily = model.create({
                "operation_type": "fund_daily_report", "operation_reason": "资金日报对账",
                "project_id": project.id, "fund_account_id": account.id,
                "daily_income": 35, "daily_expense": 14,
                "account_balance": 271, "bank_balance": 270,
            })
            daily.action_confirm()
            daily.action_done()
            ledger = self.env["sc.treasury.ledger"]
            ledger_domain = [("source_model", "=", daily._name), ("source_res_id", "=", daily.id)]
            entries = ledger.search(ledger_domain)
            self.assertEqual(sorted((row.direction, row.amount) for row in entries), [("in", 35), ("out", 14)])
            with self.assertRaisesRegex(UserError, "不能修改业务数据"):
                daily.write({"daily_income": 90, "account_balance": 300})
            daily.invalidate_recordset()
            account.invalidate_recordset()
            entries.invalidate_recordset()
            self.assertEqual(ledger.search(ledger_domain), entries)
            self.assertEqual(sorted((row.direction, row.amount) for row in entries), [("in", 35), ("out", 14)])
            self.assertEqual((daily.daily_income, daily.account_balance), (35, 271))
            self.assertEqual(account.current_account_balance, 271)
            self.assertEqual(account.balance_source_operation_id, daily)
            self._assert_native_catalog_and_safety_forms(project, buttons)
            fixture.rollback()
        return native_views

    def _assert_native_catalog_and_safety_forms(self, project, buttons):
        for family in ("equipment", "labor", "subcontract"):
            key = f"sc.{family}.price"
            model = self.env[key]
            name_field = {
                "equipment": "equipment_name", "labor": "work_content", "subcontract": "work_scope",
            }[family]
            values = {name_field: "示例价格", "project_id": project.id, "unit_price": 20}
            self._assert_native_draft_creation(model, values, "active")
            price = model.create(values)
            view = f"view_sc_{family}_price_form"
            self.assertEqual(buttons(price, view), {"action_activate"})
            with self.assertRaisesRegex(UserError, "正式办理动作"):
                price.write({"state": "active"})
            price.action_activate()
            self.assertEqual(buttons(price, view), {"action_deactivate"})
            price.action_deactivate()
            self.assertEqual(buttons(price, view), {"action_reset_draft"})
            with self.assertRaisesRegex(UserError, "不能修改业务内容"):
                price.write({"unit_price": 99})
            self.assertEqual(price.unit_price, 20)
            price.action_reset_draft()
            self.assertEqual(price.state, "draft")

        hazard_model = self.env["sc.hazard.source"]
        values = {"name": "危险源示例", "project_id": project.id, "location": "现场"}
        self._assert_native_draft_creation(hazard_model, values, "closed")
        hazard = hazard_model.create(values)
        view = "view_sc_hazard_source_form"
        self.assertEqual(buttons(hazard, view), {"action_report"})
        with self.assertRaisesRegex(UserError, "正式办理动作"):
            hazard.write({"state": "closed"})
        hazard.action_report()
        self.assertEqual(buttons(hazard, view), {"action_control"})
        hazard.action_control()
        self.assertEqual(buttons(hazard, view), {"action_close"})
        hazard.action_close()
        self.assertEqual(buttons(hazard, view), set())
        with self.assertRaisesRegex(UserError, "不能修改业务内容"):
            hazard.write({"location": "不能修改的现场"})

        patrol_model = self.env["sc.safety.patrol.task"]
        values = {"name": "安全巡检示例", "project_id": project.id, "planned_date": "2026-12-21"}
        self._assert_native_draft_creation(patrol_model, values, "done")
        patrol = patrol_model.create(values)
        with self.assertRaisesRegex(UserError, "正式办理动作"):
            patrol.write({"state": "done"})
        view = "view_sc_safety_patrol_task_form"
        self.assertEqual(buttons(patrol, view), {"action_plan", "action_cancel"})
        patrol.action_cancel()
        self.assertEqual(buttons(patrol, view), {"action_reset_draft"})
        patrol.action_reset_draft()
        patrol.action_plan()
        self.assertEqual(buttons(patrol, view), {"action_done", "action_cancel"})
        patrol.action_done()
        self.assertEqual(buttons(patrol, view), set())
        with self.assertRaisesRegex(UserError, "不能修改业务内容"):
            patrol.write({"pass_rate": 99})

        wbs = self.env["construction.work.breakdown"].create({
            "name": "进度计量验证结构", "code": "native-progress", "project_id": project.id,
            "level_type": "work_package",
        })
        progress_model = self.env["project.progress.entry"]
        values = {"project_id": project.id, "wbs_id": wbs.id, "qty_done": 2, "progress_rate": 10}
        self._assert_native_draft_creation(progress_model, values, "submitted")
        progress = progress_model.create(values)
        self.assertEqual(buttons(progress, "view_project_progress_entry_form"), {"action_submit_progress"})
        with self.assertRaisesRegex(UserError, "PROGRESS_GUARD_DIRECT_STATE_WRITE"):
            progress.write({"state": "submitted"})
        progress.action_submit_progress()
        self.assertEqual(progress.state, "submitted")
        self.assertFalse(progress._sc_can_save_form())
        self.assertEqual(buttons(progress, "view_project_progress_entry_form"), set())

    def _assert_approval_uses_actual_tier_review(self):
        from .business_case import BusinessTransactionCase
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        with self.env.cr.savepoint() as fixture:
            company = self.env["res.company"].create({"name": "企业审批原生办理验证"})
            BusinessTransactionCase.register_business_company(company, tenant_key="native-approval-workflow")
            project_group = self.env.ref("smart_construction_core.group_sc_cap_project_manager")
            safety_group = self.env.ref("smart_construction_core.group_sc_cap_safety_manager")
            internal_group = self.env.ref("base.group_user")

            def actor(login, groups):
                return self.env["res.users"].with_context(no_reset_password=True).create({
                    "name": login, "login": login, "company_id": company.id,
                    "company_ids": [(6, 0, company.ids)], "groups_id": [(6, 0, groups.ids)],
                })

            author = actor("native-approval-author", internal_group | safety_group)
            reviewer = actor("native-approval-reviewer", internal_group | safety_group | project_group)
            project = self.env["project.project"].with_context(allowed_company_ids=company.ids).create({
                "name": "审批方案验证", "user_id": reviewer.id, "company_id": company.id,
                "operation_strategy": "direct",
            })
            self.env["sc.approval.policy"].with_company(company).create({
                "name": "安全方案项目审批", "code": "test-native-safety-review", "target_model": "sc.safety.plan",
                "approval_required": True, "mode": "single", "company_id": company.id,
                "step_ids": [(0, 0, {
                    "name": "项目经理审批", "approval_scope_key": "project_manager",
                    "approve_group_id": project_group.id,
                })],
            })
            model = self.env["sc.safety.plan"].with_user(author).with_context(allowed_company_ids=company.ids)
            plan = model.create({"name": "安全方案", "project_id": project.id, "description": "验证审批实际办理"})
            self.assertTrue(plan.sc_approval_form_editable)
            plan.action_submit()
            self.assertEqual(plan.state, "submitted")
            self.assertTrue(plan.review_ids)
            self.assertFalse(plan.sc_approval_form_editable)
            self.assertFalse(plan.can_review)
            assigned = plan.with_user(reviewer)
            self.assertTrue(assigned.can_review)
            matrix = ProductCapabilityContractFacts
            menu = self.env.ref("smart_construction_core.menu_sc_safety_plan_v2")
            for record, expected in ((plan, False), (assigned, True)):
                native = matrix._native_view(record.env, menu.action, "form", record_id=record.id)
                visible = {row["name"] for row in matrix._native_buttons(native, actor=record.env, record=record)}
                self.assertEqual(visible & {"validate_tier", "reject_tier"},
                                 {"validate_tier", "reject_tier"} if expected else set())
            assigned.validate_tier()
            self.assertEqual(assigned.validation_status, "validated")
            self.assertEqual(assigned.state, "approved")
            self.assertFalse(assigned.sc_approval_form_editable)
            fixture.rollback()

    def _assert_payment_reject_action_inputs(self):
        from .test_approval_contract_closure import TestApprovalContractClosure

        with self.env.cr.savepoint() as fixture:
            company = self.env["res.company"].create({"name": "付款审批输入验证"})
            TestApprovalContractClosure.register_business_company(company, tenant_key="payment-reject-input")
            case = TestApprovalContractClosure(
                "test_payment_reject_consumes_the_declared_reason_before_and_at_execution",
            )
            case.env = self.env["payment.request"].with_company(company).with_context(
                allowed_company_ids=company.ids,
            ).env
            case._prepare_approval_fixture(case)
            case.test_payment_reject_consumes_the_declared_reason_before_and_at_execution()
            fixture.rollback()

    def test_installed_database_facts_match_contract(self):
        """Core closure: installed facts -> generated product contracts."""
        from ..services.scenario_surface_projection import (
            load_published_runtime_surface,
        )
        from ..services.role_catalog_contract import load_role_catalog_contract
        from ..services.role_surface_contract import load_role_surface_contract
        from ..services.locked_menu_policy_contract import (
            load_locked_menu_policy_contract,
        )
        from ..services.handling_capability_catalog import (
            handling_capability_catalog,
        )

        self._assert_workbench_native_lifecycle()
        self._assert_document_admin_native_lifecycle()
        verified_native_views = self._assert_unpublished_native_fact_forms()
        self._assert_payroll_native_lifecycle()
        self._assert_approval_uses_actual_tier_review()
        self._assert_payment_reject_action_inputs()
        verified_native_views.update(self._assert_native_issue_and_fund_operations())

        configuration_scope = json.loads(
            os.environ.get("SC_CONFIGURATION_FACT_SCOPE") or "null"
        )
        if configuration_scope is not None:
            self.assert_scoped_configuration_facts(configuration_scope, verified_native_views=verified_native_views)
        field_scope = json.loads(
            os.environ.get("SC_NATIVE_FIELD_SCOPE") or "null"
        )
        if field_scope is not None:
            self.assert_native_model_field_reconciliation(field_scope)
        scope_sha256 = hashlib.sha256(
            json.dumps(
                {
                    "configuration_fact_scope": configuration_scope,
                    "native_field_scope": field_scope,
                },
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        module = self.env["ir.module.module"].sudo().search(
            [("name", "=", "smart_construction_core")],
            limit=2,
        )
        self.assertEqual(len(module), 1)
        self.assertEqual(module.state, "installed")
        self._assert_installed_native_button_authority()

        Scenario = self.env["sc.product.scenario"].sudo().with_context(
            active_test=False
        )
        records = Scenario.search([])
        self.assertTrue(records, "installation produced no scenario facts")
        surface = load_maintained_runtime_surface(self.env)
        projected = {
            row["key"]: row for row in surface["scenarios"]
        }
        self.assertEqual(
            set(projected),
            {record.code for record in records if record.entry_ids},
        )
        for record in records.filtered(lambda rec: rec.entry_ids):
            row = projected[record.code]
            self.assertEqual(
                (
                    row["name"],
                    row["active"],
                    row["sequence"],
                    row.get("owner_center", ""),
                    row.get("enablement_scope", ""),
                ),
                (
                    record.name,
                    record.active,
                    record.sequence,
                    record.owner_center or "",
                    record.enablement_scope or "",
                ),
            )
            self.assertEqual(
                sorted(
                    (
                        entry["menu_id"],
                        entry["intent"],
                        entry["sequence"],
                    )
                    for entry in row["bindings"]
                ),
                sorted(
                    (entry.menu_id.id, entry.intent, entry.sequence)
                    for entry in record.entry_ids
                ),
                record.code,
            )

        menus = self.env["ir.ui.menu"].sudo().with_context(
            **{"ir.ui.menu.full_list": True}
        ).search([("sc_direct_platform_kind", "!=", False)])
        self.assertTrue(
            menus, "installation produced no direct-entry facts"
        )
        self.assertEqual(
            sorted(
                (menu.id, menu.sc_direct_platform_kind) for menu in menus
            ),
            sorted(
                (row["menu_id"], row["kind"])
                for row in surface["direct_platform_pages"]
            ),
        )

        record = self.env["sc.product.policy"].sudo().search(
            [("product_key", "=", "construction.standard")]
        )
        self.assertEqual(len(record), 1)
        policy = record.to_runtime_dict()
        generated = load_locked_menu_policy_contract()["products"][
            "construction.standard"
        ]
        generated_rows = {
            menu["menu_xmlid"]: {
                "scene_key": menu.get("scene_key"),
                "action_xmlid": menu.get("action_xmlid"),
                "res_model": menu.get("res_model"),
                "release_state": menu.get("release_state"),
            }
            for group in generated.get("menu_groups") or []
            for menu in group.get("menus") or []
        }
        product_menus = [
            menu
            for group in policy["menu_groups"]
            for menu in group.get("menus") or []
        ]
        actual_rows = {
            menu["menu_xmlid"]: {
                "scene_key": menu.get("scene_key"),
                "action_xmlid": menu.get("action_xmlid"),
                "res_model": menu.get("res_model"),
                "release_state": menu.get("release_state"),
            }
            for menu in product_menus
        }
        self.assertEqual(actual_rows, generated_rows)
        self.assertEqual(
            len({
                str(menu.get("scene_key") or "").strip()
                for menu in product_menus
            }),
            len(product_menus),
        )
        self.assertTrue(
            all(
                str(menu.get("scene_key") or "").strip()
                for menu in product_menus
            )
        )

        generated_policy = load_locked_menu_policy_contract()["payload"]
        self.assertEqual(record.role_catalog, generated_policy["role_catalog"])
        self.assertEqual(policy["role_catalog"], record.role_catalog)
        self.assertEqual(policy["role_surface"], record.role_surface)
        admission = self.env[
            "sc.product.scenario"
        ].validate_handling_admission()
        self.assertEqual(admission["status"], "ok")
        self.assertEqual(
            admission["product_entry_count"], len(product_menus)
        )
        handling_rows = handling_capability_catalog(self.env)
        self.assertTrue(handling_rows)
        self.assertTrue(
            all(row["industry_capabilities"] for row in handling_rows)
        )
        self.assertTrue(
            all(row["entry_scene_keys"] for row in handling_rows)
        )

        snapshot = self.env["sc.edition.release.snapshot"].sudo().search([
            ("product_key", "=", "construction.standard"),
            ("state", "=", "released"),
            ("is_active", "=", True),
            ("active", "=", True),
        ], limit=1)
        if snapshot:
            published = load_published_runtime_surface(self.env)
            self.assertEqual(
                published["scenarios"],
                snapshot.snapshot_json["policy"][
                    "business_scene_composition"
                ]["scenarios"],
            )

        catalog = policy["role_catalog"]
        roles = sorted(
            catalog["default_roles"],
            key=lambda row: (
                row.get("precedence") or 0,
                row["role_code"],
            ),
        )
        actual_catalog = load_role_catalog_contract(self.env)
        self.assertEqual(actual_catalog["status"], "ok")
        self.assertEqual(
            actual_catalog["role_groups_explicit"],
            {
                row["role_code"]: tuple(row["group_xmlids"])
                for row in roles
            },
        )
        self.assertEqual(
            actual_catalog["role_precedence"],
            tuple(
                row["role_code"]
                for row in roles
                if row["role_code"]
                not in catalog.get("capability_role_codes", [])
            ),
        )
        expected_landings = {
            key: row["landing_scene_candidates"]
            for key, row in policy["role_surface"]["roles"].items()
        }
        self.assertEqual(
            load_role_surface_contract(self.env)["roles"],
            expected_landings,
        )
        enterprise_initialization_checks = (
            self._assert_enterprise_initialization_convergence()
        )
        self._assert_payment_amount_permission_safety()

        print(
            "CONFIG_FACT_ALIGNMENT="
            + json.dumps(
                {
                    "database": self.env.cr.dbname,
                    "installed_module": module.name,
                    "scenarios": len(projected),
                    "scenario_entries": sum(
                        len(row["bindings"])
                        for row in projected.values()
                    ),
                    "direct_menus": len(menus),
                    "roles": len(roles),
                    "centers": len(record.menu_groups),
                    "published_snapshot_checked": bool(snapshot),
                    "enterprise_initialization_checks": (
                        enterprise_initialization_checks
                    ),
                    "result": "matched",
                    "scope_sha256": scope_sha256,
                    "obligations": [
                        "database_installation",
                        "installed_facts_to_generated_contract",
                    ],
                },
                sort_keys=True,
            )
        )

    def _assert_enterprise_initialization_convergence(self):
        from ..services.enterprise_initialization_diagnosis import (
            enterprise_initialization_catalog,
            evaluate_enterprise_initialization_domain,
        )

        company = self.env.company
        diagnosis_model = self.env[
            "sc.enterprise.initialization.diagnosis"
        ]
        from odoo.addons.smart_construction_scene.models import (
            enterprise_initialization_diagnosis as scene_diagnosis_module,
        )
        from odoo.addons.smart_core.core import (
            native_handling_entry_catalog,
        )

        with patch.object(
            native_handling_entry_catalog,
            "project_native_handling_catalog",
            wraps=native_handling_entry_catalog.project_native_handling_catalog,
        ) as project_native, patch.object(
            scene_diagnosis_module,
            "load_maintained_runtime_surface",
            wraps=scene_diagnosis_module.load_maintained_runtime_surface,
        ) as delivery_scope_read:
            catalog = enterprise_initialization_catalog(
                self.env,
                company,
            )
        self.assertEqual(project_native.call_count, 1)
        self.assertEqual(delivery_scope_read.call_count, 1)
        self.assertIsNone(
            scene_diagnosis_module._initialization_request_cache(),
        )
        self.assertEqual(
            catalog["contract_version"],
            "enterprise_initialization.v1",
        )
        self.assertEqual(
            [row["domain_id"] for row in catalog["domains"][:2]],
            ["D-01", "D-12"],
            "business scope must be the second onboarding domain",
        )
        self.assertEqual(
            catalog["blocking_issue_count"],
            sum(len([
                issue
                for issue in row["issues"]
                if issue["blocking"]
            ]) for row in catalog["domains"]),
        )
        self.assertEqual(
            catalog["start_ready"],
            catalog["blocking_issue_count"] == 0,
        )
        self.assertTrue(catalog["presentation"]["title"].strip())
        self.assertTrue(
            catalog["presentation"]["start"]["label"],
        )
        for domain in catalog["domains"]:
            facts = {
                fact["fact_id"]: fact
                for fact in domain["facts"]
            }
            self.assertTrue(domain["summary"])
            self.assertTrue(
                domain["primary_action"] is None
                or isinstance(domain["primary_action"], dict),
            )
            for issue in domain["issues"]:
                self.assertEqual(
                    issue["blocking"],
                    facts[issue["fact_id"]]["required_for_start"],
                    "initialization blocking must come from the diagnosed fact",
                )
                self.assertEqual(
                    issue["blocking_reason"],
                    facts[issue["fact_id"]]["blocking_reason"],
                )
            for fact in facts.values():
                if fact["required_for_start"]:
                    self.assertTrue(
                        fact["blocking_reason"].strip(),
                        fact["fact_id"],
                    )
                else:
                    self.assertFalse(fact["blocking_reason"])
        catalog_facts = {
            fact["fact_id"]: fact
            for domain in catalog["domains"]
            for fact in domain["facts"]
        }
        for optional_fact in (
            "jobs",
            "payment_terms",
            "material_catalog",
            "existing_projects",
            "project_member_scopes",
        ):
            if optional_fact in catalog_facts:
                self.assertFalse(
                    catalog_facts[optional_fact]["required_for_start"],
                    optional_fact,
                )
        business_scope = next(
            domain
            for domain in catalog["domains"]
            if domain["domain_id"] == "D-12"
        )
        if "sc.scene.company.enablement" in self.env:
            scope_targets = [
                action["target"]["entry_target"]
                for issue in business_scope["issues"]
                for action in issue["actions"]
                if action.get("target", {}).get("entry_target")
                and action["target"]["entry_target"].get("type")
                == "admin_surface"
            ]
            for entry_target in scope_targets:
                self.assertTrue(
                    entry_target["route"].startswith("/"),
                )
        self.assertEqual(
            self.env.ref("base.main_company").currency_id,
            self.env.ref("base.CNY"),
        )
        for xmlid in (
            "project.project_project_stage_0",
            "project.project_project_stage_1",
            "project.project_project_stage_2",
            "project.project_project_stage_3",
        ):
            stage = self.env.ref(xmlid, raise_if_not_found=False)
            if stage:
                self.assertFalse(
                    stage.active,
                    "%s must be archived on a clean standard installation" % xmlid,
                )
        for xmlid in (
            "smart_construction_core.project_stage_planning",
            "smart_construction_core.project_stage_running",
            "smart_construction_core.project_stage_paused",
            "smart_construction_core.project_stage_closed",
            "smart_construction_core.project_stage_closing",
            "smart_construction_core.project_stage_warranty",
            "smart_construction_core.project_stage_archived",
        ):
            self.assertTrue(self.env.ref(xmlid).active)

        def facts(result):
            return {
                row["fact_id"]: row
                for row in result["facts"]
            }

        with patch.object(
            type(diagnosis_model),
            "_company_business_scope",
            return_value={"scene_keys": (), "models": ()},
        ):
            cost_disabled = evaluate_enterprise_initialization_domain(
                self.env,
                "D-08",
                company,
                allowed=True,
            )
        self.assertEqual(cost_disabled["status"], "not_applicable")
        self.assertEqual(cost_disabled["actions"], [])

        personnel_fixture = self.env.cr.savepoint()
        try:
            employee_company = self.env["res.company"].sudo().create({
                "name": "INIT-DATA-05 人员归属公司",
                "currency_id": company.currency_id.id,
                "country_id": (
                    company.country_id.id
                    or self.env.ref("base.cn").id
                ),
            })
            employee_user = self.env["res.users"].sudo().with_context(
                no_reset_password=True
            ).create({
                "name": "INIT-DATA-05 内部用户",
                "login": "init.data.05c.internal.user",
                "company_id": employee_company.id,
                "company_ids": [(6, 0, employee_company.ids)],
                "groups_id": [(6, 0, [
                    self.env.ref("base.group_user").id,
                ])],
            })
            employee = self.env["hr.employee"].sudo().create({
                "name": employee_user.name,
                "company_id": employee_company.id,
                "user_id": employee_user.id,
            })
            employee.write({
                "department_id": False,
                "job_id": False,
            })
            personnel_before = evaluate_enterprise_initialization_domain(
                self.env,
                "D-04",
                employee_company,
                allowed=True,
            )
            before_count = facts(personnel_before)[
                "employee_org_position"
            ]["observed"]
            department = self.env["hr.department"].sudo().create({
                "name": "企业初始化结论核对部门",
                "company_id": employee_company.id,
            })
            job = self.env["hr.job"].sudo().create({
                "name": "企业初始化结论核对岗位",
                "company_id": employee_company.id,
                "department_id": department.id,
            })
            employee.write({
                "department_id": department.id,
                "job_id": job.id,
            })
            personnel_after = evaluate_enterprise_initialization_domain(
                self.env,
                "D-04",
                employee_company,
                allowed=True,
            )
            self.assertEqual(
                facts(personnel_after)["employee_org_position"][
                    "observed"
                ],
                before_count + 1,
            )
            blank_company = self.env["res.company"].sudo().create({
                "name": "INIT-DATA-05 无关联员工公司",
                "currency_id": company.currency_id.id,
                "country_id": (
                    company.country_id.id
                    or self.env.ref("base.cn").id
                ),
            })
            blank_personnel = evaluate_enterprise_initialization_domain(
                self.env,
                "D-04",
                blank_company,
                allowed=True,
            )
            self.assertEqual(
                facts(blank_personnel)["employee_org_position"]["state"],
                "not_applicable",
            )
        finally:
            personnel_fixture.rollback()
            self.env.invalidate_all()

        project_fixture = self.env.cr.savepoint()
        try:
            Project = self.env["project.project"].sudo()
            Stage = self.env["project.project.stage"].sudo()
            Requirement = self.env[
                "sc.project.stage.requirement.item"
            ].sudo()
            MemberAssignment = self.env[
                "sc.project.member.assignment"
            ].sudo()
            project_scope = {
                "scene_keys": ("project.initiation",),
                "models": ("project.project",),
            }
            with patch.object(
                type(diagnosis_model),
                "_company_business_scope",
                return_value={"scene_keys": (), "models": ()},
            ), patch.object(
                type(Project),
                "search",
                side_effect=AssertionError(
                    "D-11 must not query projects when disabled"
                ),
            ), patch.object(
                type(Stage),
                "search",
                side_effect=AssertionError(
                    "D-11 must not query stages when disabled"
                ),
            ), patch.object(
                type(MemberAssignment),
                "search",
                side_effect=AssertionError(
                    "D-11 must not query member scopes when disabled"
                ),
            ):
                project_disabled = (
                    evaluate_enterprise_initialization_domain(
                        self.env,
                        "D-11",
                        company,
                        allowed=True,
                    )
                )
            self.assertEqual(
                project_disabled["status"],
                "not_applicable",
            )

            Project.with_context(active_test=False).search([
                ("company_id", "=", company.id),
            ]).write({"active": False})
            Requirement.with_context(active_test=False).search([]).write({
                "active": False,
            })
            Stage.with_context(active_test=False).search([]).write({
                "active": True,
            })
            if not Stage.search([]):
                Stage.create({"name": "企业初始化核对阶段"})
            manager_group = self.env.ref(
                "smart_construction_core.group_sc_cap_project_manager"
            ).sudo()
            actor = self.env["res.users"].sudo().with_context(
                no_reset_password=True
            ).create({
                "name": "INIT-DATA-05 项目经理资格用户",
                "login": "init.data.05c.project.manager",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, (
                    self.env.ref("base.group_user")
                    | manager_group
                ).ids)],
            })

            with patch.object(
                type(diagnosis_model),
                "_company_business_scope",
                return_value=project_scope,
            ):
                empty_project = (
                    evaluate_enterprise_initialization_domain(
                        self.env,
                        "D-11",
                        company,
                        allowed=True,
                    )
                )
                self.assertEqual(
                    facts(empty_project)[
                        "project_member_scopes"
                    ]["state"],
                    "not_applicable",
                )
                project = Project.create({
                    "name": "企业初始化成员范围核对项目",
                    "company_id": company.id,
                    "user_id": actor.id,
                })
                missing_scope = (
                    evaluate_enterprise_initialization_domain(
                        self.env,
                        "D-11",
                        company,
                        allowed=True,
                    )
                )
                self.assertEqual(
                    facts(missing_scope)[
                        "project_member_scopes"
                    ]["state"],
                    "missing",
                )
                self.assertEqual(
                    missing_scope["status"],
                    "not_configured",
                )
                MemberAssignment.create({
                    "project_id": project.id,
                    "user_id": actor.id,
                })
                satisfied_scope = (
                    evaluate_enterprise_initialization_domain(
                        self.env,
                        "D-11",
                        company,
                        allowed=True,
                    )
                )
                self.assertEqual(
                    facts(satisfied_scope)[
                        "project_member_scopes"
                    ]["state"],
                    "satisfied",
                )
                self.assertEqual(
                    satisfied_scope["status"],
                    "ready",
                )
        finally:
            project_fixture.rollback()
            self.env.invalidate_all()

        self.assertIn(
            "sc.scene.company.enablement",
            self.env,
            "the sole product fact closure must execute with Scene installed",
        )

        from odoo.addons.smart_construction_scene.handlers.scenario_activation import (
            ScenarioActivationCatalogGetHandler,
            ScenarioCenterActivationSetHandler,
        )
        center_fixture = self.env.cr.savepoint()
        try:
            self.env["ir.config_parameter"].sudo().set_param(
                "smart_core.platform_release_db",
                self.env.cr.dbname,
            )
            from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
                EditionReleaseSnapshotService,
            )
            EditionReleaseSnapshotService(
                self.env
            ).freeze_release_surface(
                product_key="construction.standard",
                version="synthetic-initialization-fact-closure",
                note="Rolled-back product fact closure",
                replace_active=True,
            )
            initial_center_catalog = (
                ScenarioActivationCatalogGetHandler(
                    self.env
                ).handle(params={
                    "company_id": company.id,
                })
            )["data"]
            self.assertFalse(
                initial_center_catalog[
                    "center_activation"
                ]["selection_confirmed"],
            )
            default_center_keys = [
                center["key"]
                for center in initial_center_catalog[
                    "business_centers"
                ]
                if center["configured_enabled"]
            ]
            self.assertTrue(default_center_keys)
            confirmation = ScenarioCenterActivationSetHandler(
                self.env
            ).handle(params={
                "company_id": company.id,
                "center_keys": default_center_keys,
            })
            self.assertTrue(confirmation["ok"], confirmation)
            confirmed_catalog = (
                ScenarioActivationCatalogGetHandler(
                    self.env
                ).handle(params={
                    "company_id": company.id,
                })
            )["data"]
            self.assertTrue(
                confirmed_catalog[
                    "center_activation"
                ]["selection_confirmed"],
            )
            self.assertTrue(
                confirmation["data"]["readback"][
                    "write_committed"
                ],
            )
        finally:
            center_fixture.rollback()
            self.env.invalidate_all()

        from unittest.mock import MagicMock
        base_delivery_scope = diagnosis_model._company_delivery_scope(
            company
        )
        selected_key = ""
        selected_menu_id = 0
        selected_action_id = 0
        for location in base_delivery_scope["scoped_index"].values():
            placements = diagnosis_model._locations(location)
            menu_id = int(location.get("menu_id") or 0)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            action = menu.action if menu else False
            action_id = int(getattr(action, "id", 0) or 0)
            if not placements or not menu_id or not action_id:
                continue
            selected_key = str(
                placements[0].get("scenario_key") or ""
            )
            selected_menu_id = menu_id
            selected_action_id = action_id
            if selected_key:
                break
        self.assertTrue(
            selected_key and selected_menu_id and selected_action_id
        )
        assigned_user = self.env["res.users"].sudo().with_context(
            no_reset_password=True
        ).create({
            "name": "INIT-DATA personnel authorization",
            "login": "init.data.personnel.authorization",
            "company_id": company.id,
            "company_ids": [(6, 0, company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
            ])],
        })
        self.env["hr.employee"].sudo().create({
            "name": "INIT-DATA covered employee",
            "company_id": company.id,
            "user_id": assigned_user.id,
        })
        role_only_user = self.env["res.users"].sudo().with_context(
            no_reset_password=True
        ).create({
            "name": "INIT-DATA role without employee",
            "login": "init.data.role.without.employee",
            "company_id": company.id,
            "company_ids": [(6, 0, company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
            ])],
        })
        assignment_result = MagicMock()
        assignment_result.mapped.return_value = assigned_user
        restricted_scope = {
            **base_delivery_scope,
            "enabled_keys": {selected_key},
            "selection_confirmed": True,
        }
        no_action_menu = self.env["ir.ui.menu"].sudo().create({
            "name": "INIT-DATA actionless business entry",
            "parent_id": self.env.ref(
                "smart_construction_core.menu_sc_root"
            ).id,
            "sequence": 9999,
        })
        scope_with_alternative = {
            **restricted_scope,
            "scoped_index": {
                **restricted_scope["scoped_index"],
                "actionless:%s" % no_action_menu.id: {
                    "menu_id": no_action_menu.id,
                    "scenario_locations": [{
                        "scenario_key": selected_key,
                        "company_center_enabled": True,
                        "company_menu_enabled": True,
                    }],
                },
            },
        }
        valid_authority = {
            "primary_actions": [{
                "menu_id": selected_menu_id,
                "action_id": selected_action_id,
            }],
        }
        wrong_action_authority = {
            "primary_actions": [{
                "menu_id": no_action_menu.id,
                "action_id": 999999,
            }],
        }
        container_only_authority = {
            "menu_containers": [{
                "menu_id": no_action_menu.id,
            }],
        }
        scene_diagnosis_module = (
            "odoo.addons.smart_construction_scene.models."
            "enterprise_initialization_diagnosis"
        )

        viewer_results = []
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=valid_authority,
        ):
            for viewer in (self.env.user, assigned_user):
                result = diagnosis_model.with_user(
                    viewer
                )._evaluate_scenario_domain(company)
                viewer_results.append({
                    row["fact_id"]: row
                    for row in result["facts"]
                })
        assignment_result.mapped.return_value = role_only_user
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=valid_authority,
        ):
            split_identity = diagnosis_model._evaluate_scenario_domain(
                company
            )
            split_facts = {
                row["fact_id"]: row
                for row in split_identity["facts"]
            }
        self.assertEqual(
            split_facts["authorized_scenes"]["state"],
            "missing",
            "employee, account and role facts must all identify the same person",
        )
        assignment_result.mapped.return_value = assigned_user
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=wrong_action_authority,
        ):
            wrong_action = diagnosis_model._evaluate_scenario_domain(
                company
            )
            wrong_action_facts = {
                row["fact_id"]: row
                for row in wrong_action["facts"]
            }
        self.assertEqual(
            wrong_action_facts["authorized_scenes"]["state"],
            "missing",
            "menu visibility cannot substitute for the published menu/action pair",
        )
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=container_only_authority,
        ):
            container_only = diagnosis_model._evaluate_scenario_domain(
                company
            )
            container_facts = {
                row["fact_id"]: row
                for row in container_only["facts"]
            }
        self.assertEqual(
            container_facts["authorized_scenes"]["state"],
            "missing",
            "an actionless menu container cannot authorize business execution",
        )
        renderable_action = self.env.ref(
            "smart_construction_core.action_sc_my_work"
        )
        if renderable_action.id == selected_action_id:
            renderable_action = self.env.ref(
                "smart_construction_core.action_sc_enterprise_company"
            )
        self.assertNotEqual(
            renderable_action.id,
            selected_action_id,
        )
        renderable_menu = self.env["ir.ui.menu"].sudo().create({
            "name": "INIT-DATA unauthorized renderable entry",
            "parent_id": self.env.ref(
                "smart_construction_core.menu_sc_root"
            ).id,
            "sequence": 10000,
            "action": "ir.actions.act_window,%s" % renderable_action.id,
        })
        scope_with_renderable_alternative = {
            **scope_with_alternative,
            "scoped_index": {
                **scope_with_alternative["scoped_index"],
                "renderable:%s" % renderable_menu.id: {
                    "menu_id": renderable_menu.id,
                    "scenario_locations": [{
                        "scenario_key": selected_key,
                        "company_center_enabled": True,
                        "company_menu_enabled": True,
                    }],
                },
            },
        }

        def split_renderability(action):
            if action.id == selected_action_id:
                return "invalid"
            if action.id == renderable_action.id:
                return "renderable"
            return "runtime_dependent"

        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_renderable_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch.object(
            type(diagnosis_model),
            "_action_renderability",
            side_effect=split_renderability,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=valid_authority,
        ):
            split_renderability_result = (
                diagnosis_model._evaluate_scenario_domain(company)
            )
            split_renderability_facts = {
                row["fact_id"]: row
                for row in split_renderability_result["facts"]
            }
        self.assertEqual(
            split_renderability_facts["renderable_scenes"]["state"],
            "invalid",
            "an unauthorized renderable entry cannot repair an authorized invalid entry",
        )
        both_entry_authority = {
            "primary_actions": [
                *valid_authority["primary_actions"],
                {
                    "menu_id": renderable_menu.id,
                    "action_id": renderable_action.id,
                },
            ],
        }
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=scope_with_renderable_alternative,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch.object(
            type(diagnosis_model),
            "_action_renderability",
            side_effect=split_renderability,
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value=both_entry_authority,
        ):
            both_entries = diagnosis_model._evaluate_scenario_domain(
                company
            )
            both_entry_facts = {
                row["fact_id"]: row
                for row in both_entries["facts"]
            }
        self.assertEqual(
            both_entry_facts["renderable_scenes"]["state"],
            "satisfied",
            "an authorized renderable entry may satisfy the same scene",
        )
        self.assertEqual(
            viewer_results[0]["authorized_scenes"]["state"],
            "satisfied",
        )
        self.assertEqual(
            viewer_results[0]["authorized_scenes"]["state"],
            viewer_results[1]["authorized_scenes"]["state"],
        )
        self.assertEqual(
            viewer_results[0]["authorized_scenes"]["observed"],
            viewer_results[1]["authorized_scenes"]["observed"],
        )
        self.assertEqual(
            viewer_results[0]["renderable_scenes"]["state"],
            viewer_results[1]["renderable_scenes"]["state"],
        )

        default_view_action = self.env.ref(
            "smart_construction_core.action_sc_my_work"
        )
        self.assertTrue(
            any(not row[0] for row in default_view_action.views),
            "D-12 regression requires an effective action view without an explicit view ID",
        )
        self.assertEqual(
            diagnosis_model._action_renderability(default_view_action),
            "renderable",
        )

        installed_surface = load_maintained_runtime_surface(self.env)
        installed_index, _by_id, _by_action = runtime_menu_scope(
            self.env,
            installed_surface,
        )
        partial_locations = []
        partial_actions = set()
        partial_scene_keys = set()
        for location in installed_index.values():
            placements = diagnosis_model._locations(location)
            if not placements:
                continue
            menu_id = int(location.get("menu_id") or 0)
            menu = self.env["ir.ui.menu"].sudo().browse(
                menu_id
            ).exists()
            action = menu.action if menu else False
            scene_key = placements[0].get("scenario_key")
            if not (
                scene_key
                and action
                and action.id not in partial_actions
                and scene_key not in partial_scene_keys
            ):
                continue
            partial_actions.add(action.id)
            partial_scene_keys.add(scene_key)
            partial_locations.append({
                "scene_key": scene_key,
                "menu_id": menu_id,
                "action_id": action.id,
                "location": {
                    "menu_id": menu_id,
                    "scenario_locations": [{
                        "scenario_key": scene_key,
                        "company_center_enabled": True,
                        "company_menu_enabled": True,
                    }],
                },
            })
            if len(partial_locations) == 2:
                break
        self.assertEqual(len(partial_locations), 2)
        partial_keys = {
            row["scene_key"]
            for row in partial_locations
        }
        renderable_action_id = partial_locations[0]["action_id"]
        partial_scope = {
            "installed_surface": {},
            "published_surface": {},
            "published_keys": partial_keys,
            "installed_keys": partial_keys,
            "index": {},
            "scoped_index": {
                row["scene_key"]: row["location"]
                for row in partial_locations
            },
            "company_enabled": {},
            "choices": {},
            "enabled_keys": partial_keys,
            "selection_confirmed": True,
        }
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=partial_scope,
        ), patch.object(
            type(self.env["sc.user.role.assignment"]),
            "search",
            return_value=assignment_result,
        ), patch.object(
            type(diagnosis_model),
            "_action_renderability",
            side_effect=lambda action: (
                "renderable"
                if action.id == renderable_action_id
                else "runtime_dependent"
            ),
        ), patch(
            f"{scene_diagnosis_module}.published_route_authority",
            return_value={
                "primary_actions": [{
                    "menu_id": row["menu_id"],
                    "action_id": row["action_id"],
                } for row in partial_locations],
            },
        ):
            assignment_result.mapped.return_value = assigned_user
            partially_deliverable = (
                diagnosis_model._evaluate_scenario_domain(company)
            )
        renderable_fact = facts(partially_deliverable)[
            "renderable_scenes"
        ]
        self.assertEqual(
            renderable_fact["observed"],
            {
                "renderable": 1,
                "runtime_dependent": 1,
                "invalid": 0,
                "authorized": 2,
            },
        )
        self.assertTrue(renderable_fact["requirement"].strip())
        self.assertNotIn(
            "均可交付",
            renderable_fact["requirement"],
        )
        return {
            "actionless_entry_rejected": True,
            "authorized_renderability_pairing": True,
            "blocking_policy": True,
            "business_scope_default_save": True,
            "employee_account_role_route_chain": True,
            "published_menu_action_pair": True,
            "request_reuse": True,
            "viewer_independence": True,
        }

    def _assert_payment_amount_permission_safety(self):
        fixture = self.env.cr.savepoint()
        try:
            company = self.env[
                "sc.tenant.company.registration"
            ].sudo()._create_non_customer_space(
                tenant_key="init-data-05c-payment-permission",
                purpose="test",
                company_name="INIT-DATA-05C 付款权限边界",
            ).company_id
            base_group = self.env.ref("base.group_user")
            project_group = self.env.ref("project.group_project_user")
            non_customer_group = self.env.ref(
                "smart_core.group_smart_core_non_customer_data_user"
            )
            finance_group = self.env.ref(
                "smart_construction_core.group_sc_cap_finance_user"
            )
            payment_actor = self.env["res.users"].sudo().with_context(
                no_reset_password=True
            ).create({
                "name": "INIT-DATA-05C payment actor",
                "login": "init.data.05c.payment.actor",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, (
                    base_group
                    | project_group
                    | non_customer_group
                    | finance_group
                ).ids)],
            })
            policy = self.env.ref(
                "smart_construction_core."
                "approval_policy_payment_request"
            ).sudo()
            policy.write({"company_id": company.id})
            self.assertFalse(policy.approval_required)
            self.assertFalse(
                self.env["sc.approval.policy"].sudo().is_approval_required(
                    "payment.request",
                    company=company,
                )
            )
            project = self.env["project.project"].sudo().with_company(
                company
            ).create({
                "name": "INIT-DATA-05C 付款权限项目",
                "company_id": company.id,
                "funding_enabled": True,
                "user_id": payment_actor.id,
            })
            partner = self.env["res.partner"].sudo().create({
                "name": "INIT-DATA-05C 付款相对方",
            })
            contract = self.env["construction.contract"].sudo().with_company(
                company
            ).create({
                "subject": "INIT-DATA-05C 付款依据",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner.id,
            })
            Payment = self.env["payment.request"].sudo()
            payment = Payment.with_company(company).create({
                "name": "INIT-DATA-05C-PAYMENT-VALID",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 100.0,
                "state": "draft",
            })
            self.env["payment.request.line"].sudo().with_company(
                company
            ).create({
                "request_id": payment.id,
                "legacy_line_id": "INIT-DATA-05C-LINE",
                "legacy_parent_id": "INIT-DATA-05C-PARENT",
                "contract_id": contract.id,
                "amount": payment.amount,
                "current_pay_amount": payment.amount,
            })
            baseline = self.env["project.funding.baseline"].sudo().with_company(
                company
            ).create({
                "project_id": project.id,
                "total_amount": 1000.0,
                "period_start": "2026-01-01",
                "period_end": "2026-12-31",
                "line_ids": [(0, 0, {
                    "name": "INIT-DATA-05C 资金计划",
                    "planned_amount": 1000.0,
                })],
            })
            baseline.action_activate()
            with self.assertRaises(AccessError):
                payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                ).read(["amount"])

            zero_payment = Payment.with_company(company).create({
                "name": "INIT-DATA-05C-PAYMENT-ZERO",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 0.0,
                "state": "draft",
            })
            with self.assertRaises(UserError) as blocked:
                zero_payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                ).action_submit()
            self.assertNotIsInstance(blocked.exception, AccessError)
            self.assertIn("申请金额必须大于 0。", str(blocked.exception))
            self.assertEqual(zero_payment.state, "draft")

            over_cap_payment = Payment.with_company(company).create({
                "name": "INIT-DATA-05C-PAYMENT-OVER-CAP",
                "type": "pay",
                "project_id": project.id,
                "partner_id": partner.id,
                "contract_id": contract.id,
                "amount": 1200.0,
                "state": "draft",
            })
            funding_advisory = next(
                row
                for row in over_cap_payment.with_user(
                    payment_actor
                ).with_company(company).with_context(
                    allowed_company_ids=company.ids
                )._collect_payment_advisories("submit")
                if row["reason_code"]
                == "P0_PAYMENT_FUNDING_CAP_EXCEEDED"
            )
            message = (
                "本次申请将超过项目资金基准上限，"
                "请核对申请金额或项目资金安排。"
            )
            self.assertIn(message, funding_advisory["message"])
            self.assertEqual(funding_advisory["reasons"], [message])
            feedback = json.dumps(
                funding_advisory,
                ensure_ascii=False,
            )
            for amount in ("1,200", "1200", "1,000", "1000"):
                self.assertNotIn(amount, feedback)

            payment.with_user(
                payment_actor
            ).with_company(company).with_context(
                allowed_company_ids=company.ids
            ).action_submit()
            payment.invalidate_recordset()
            self.assertEqual(payment.state, "approved")
            self.assertEqual(payment.validation_status, "no")
            self.assertFalse(payment.review_ids)
        finally:
            fixture.rollback()
            self.env.invalidate_all()

    def _ensure_published_scenario_fixture(self):
        from hashlib import sha256
        from json import dumps

        from odoo.addons.smart_core.delivery.product_scene_composition import compose_product_policy

        snapshots = self.env["sc.edition.release.snapshot"].sudo()
        if snapshots.search_count([
            ("product_key", "=", "construction.standard"), ("state", "=", "released"), ("is_active", "=", True),
        ]):
            return
        product = self.env["sc.product.policy"].sudo().search([("product_key", "=", "construction.standard")], limit=1)
        policy = compose_product_policy(self.env, product.to_runtime_dict())
        serialized = dumps(policy, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
        self.env["ir.config_parameter"].sudo().set_param("smart_core.platform_release_db", self.env.cr.dbname)
        snapshots.create({
            "product_key": product.product_key, "base_product_key": "construction",
            "edition_key": "standard", "version": "scenario-fact-closure-test",
            "state": "released", "is_active": True, "source_policy_id": product.id,
            "snapshot_json": {"policy_snapshot_schema": "maintained_product_policy.v1",
                              "policy": policy, "policy_sha256": sha256(serialized.encode()).hexdigest()},
        })

    def test_project_intake_native_authority_avoids_parent_page(self):
        import logging
        from odoo.addons.smart_core.core.native_onchange_spec import build_native_onchange_spec
        from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler

        self._ensure_published_scenario_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_initiation")
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Project intake control",
            "login": "project-intake-control-local-test",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("smart_construction_core.group_sc_role_project_manager").id])],
        })
        env = menu.with_user(actor).with_context(allowed_company_ids=actor.company_ids.ids).env
        model = env["project.project"]
        handler = UiContractV2Handler(env, su_env=self.env)
        result = handler.handle({"source_type": "scene_contract",
            "scene_key": "entry.smart_construction_core.menu_sc_project_initiation",
            "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        })
        self.assertTrue(result.ok, result.error)
        contract = result.data
        view_id = contract["dataContract"]["dataMeta"]["sourceContext"]["formViewId"]
        form_context = contract["dataContract"]["dataMeta"]["sourceContext"].get("context", {})
        scope = {**form_context, "active_action_id": menu.action.id, "active_menu_id": menu.id}
        spec = build_native_onchange_spec(model.with_context(**scope), view_id)
        defaults = model.with_context(**scope).default_get(list(spec))
        onchange_rules = contract["actionContract"]["actionRuleList"]
        onchange_fields = {
            str(rule.get("sourceWidgetId") or rule.get("source_widget_id") or "").removeprefix("field.")
            for rule in onchange_rules
            if str(rule.get("dispatchMode") or rule.get("dispatch_mode") or "").startswith("server")
        }
        values = {key: value for key, value in defaults.items() if key in spec}
        changed = sorted(set(values) & onchange_fields)
        logging.getLogger(__name__).info(
            "NR09_PROJECT_CONTROL fields=%s defaults=%s rules=%s selected=%s",
            sorted(spec), sorted(values), sorted(onchange_fields), changed,
        )

        import json
        from collections import Counter
        from contextlib import ExitStack
        from time import perf_counter_ns
        from odoo.addons.smart_core.core import (
            draft_feedback, unified_page_contract_v2_assembler, unified_page_contract_v2_modifier_dependencies,
            unified_page_contract_v2_status,
        )
        from odoo.addons.smart_core.handlers import api_onchange, ui_contract_v2_authority, ui_contract_v2_projection
        from odoo.addons.smart_core.delivery import runtime_route_authority
        from odoo.addons.smart_core.security import intent_permission
        from odoo.addons.smart_core.handlers import ui_contract_v2
        from odoo.addons.smart_core.utils import extension_hooks

        stages = (
            (api_onchange, "build_native_onchange_spec"),
            (ApiOnchangeHandler, "_read_onchange_authorization"),
            (ui_contract_v2_authority, "resolve_form_operation_entry"),
            (ui_contract_v2_authority, "resolve_native_create_onchange_facts"),
            (ui_contract_v2, "authoritative_form_role_key"),
            (extension_hooks, "call_extension_hook_first"),
            (ui_contract_v2_authority, "form_has_input_policy"),
            (ui_contract_v2_authority, "resolve_form_write_fields"),
            (ui_contract_v2_projection, "resolve_form_draft_facts"),
            (ui_contract_v2_projection, "evaluate_form_draft_status"),
            (runtime_route_authority, "published_route_authority"),
            (intent_permission, "check_intent_target_permission"),
            (type(env["ui.business.config.contract"]), "_effective_view_orchestration_contracts"),
            (type(model), "get_view"),
            (type(model), "default_get"),
            (draft_feedback, "_native_layout"),
            (unified_page_contract_v2_assembler, "_normalize_native_layout_nodes"),
            (unified_page_contract_v2_assembler, "_append_standard_form_save_action"),
            (unified_page_contract_v2_assembler, "reconcile_form_persistence_action"),
            (unified_page_contract_v2_status, "build_status_contract_v2"),
            (unified_page_contract_v2_modifier_dependencies, "hydrate_final_modifier_dependencies"),
            (unified_page_contract_v2_assembler, "hydrate_final_layout_modifier_status"),
        )

        def stage_wrapper(owner, name, counts, timings):
            original = getattr(owner, name)
            depth = 0

            def measured(*args, **kwargs):
                nonlocal depth
                started = perf_counter_ns()
                depth += 1
                try:
                    return original(*args, **kwargs)
                finally:
                    depth -= 1
                    counts[name] += 1
                    if depth == 0:
                        timings[name] += (perf_counter_ns() - started) / 1e6

            return measured

        operation = {
            "model": model._name, "view_id": view_id, "context": scope,
            "values": values, "changed_fields": changed, "include_v2_patch": True,
        }
        for drafts in (values, {**values, "name": "Synthetic intake", "location": "Probe"}):
            for wants_patch in (False, True):
                request = {"params": {**operation, "values": drafts, "include_v2_patch": wants_patch}}
                start = perf_counter_ns()
                with patch.object(ui_contract_v2_authority, "resolve_native_create_onchange_facts", return_value=None):
                    legacy = ApiOnchangeHandler(env).handle(request)
                legacy_ms = (perf_counter_ns() - start) / 1e6
                self.assertTrue(legacy["ok"], legacy.get("error"))
                start = perf_counter_ns()
                counts, timings = Counter(), Counter()
                with ExitStack() as trace:
                    for owner, name in stages:
                        trace.enter_context(patch.object(owner, name, stage_wrapper(owner, name, counts, timings)))
                    full_authority = trace.enter_context(patch.object(
                        UiContractV2Handler, "project_onchange_authorization", side_effect=AssertionError(
                            "native Scene onchange unexpectedly rebuilt the full parent form",
                        ),
                    ))
                    scoped = ApiOnchangeHandler(env).handle(request)
                scoped_ms = (perf_counter_ns() - start) / 1e6
                logging.getLogger(__name__).info(
                    "NR13_PROJECT_ONCHANGE_STAGES=%s",
                    json.dumps({"calls": dict(counts), "inclusive_ms": dict(timings), "patch": wants_patch}, sort_keys=True),
                )
                self.assertEqual(counts["_native_layout"], 1)
                self.assertEqual(counts["authoritative_form_role_key"], 0)
                self.assertEqual(counts["get_view"], 2)
                logging.getLogger(__name__).info("NR09_PROJECT_ONCHANGE_SWITCH patch=%s full=%s legacy_ms=%s scoped_ms=%s",
                                                wants_patch, full_authority.call_count, legacy_ms, scoped_ms)
                full_authority.assert_not_called()
                self.assertTrue(scoped["ok"], scoped.get("error"))
                self.assertEqual(type(scoped["data"]["patch"]), type(legacy["data"]["patch"]))
                self.assertEqual(json.dumps(scoped["data"], sort_keys=True), json.dumps(legacy["data"], sort_keys=True))
                self.assertEqual(scoped.get("unified_page_patch_v2"), legacy.get("unified_page_patch_v2"))

        from odoo.exceptions import AccessError

        action = menu.action.sudo()
        original_context = action.context
        request = {"view_id": view_id, "context": scope, "action_id": action.id,
                   "menu_id": menu.id, "scene_key": "entry.smart_construction_core.menu_sc_project_initiation"}
        action.context = original_context.rstrip().removesuffix("}") + ", 'no_create': True}"
        try:
            with patch.object(ui_contract_v2_authority, "resolve_form_write_fields", wraps=ui_contract_v2_authority.resolve_form_write_fields) as save:
                denied = ui_contract_v2_authority.resolve_native_create_onchange_facts(model, request)
                save.assert_called_once()
                self.assertFalse(save.call_args.args[2]["actionContract"]["actionRuleList"])
            self.assertIsNone(denied, "disabled native Save must fall back to authoritative admission")
        finally:
            action.context = original_context

        with patch(
            "odoo.addons.smart_core.delivery.runtime_route_authority.published_route_authority",
            return_value={"principal_scope": {"company_id": env.company.id}},
        ), self.assertRaisesRegex(AccessError, "ONCHANGE_FORM_AUTHORITY_UNAVAILABLE"):
            ui_contract_v2_authority.resolve_native_create_onchange_facts(model, request)



    def test_existing_identity_declarations_sync_from_xml_facts(self):
        from ..services.product_default_roles import load_product_default_roles
        from ..services.product_menu_source import load_raw_source

        source = load_raw_source()
        contract = source["product_policy_profiles"]
        Policy = self.env["sc.product.policy"].sudo().with_context(active_test=False)
        records = Policy.search([
            ("product_key", "in", ("construction.standard", "construction.preview")),
        ])
        self.assertEqual(len(records), 2)
        stale_catalog = deepcopy(contract["role_catalog"])
        for role in stale_catalog["default_roles"]:
            role["business_capabilities"] = []
        records.write({"role_catalog": stale_catalog})
        records.flush_recordset(["role_catalog"])
        with self.assertRaisesRegex(
            ValueError,
            "PRODUCT_DEFAULT_ROLE_CAPABILITY_CLOSURE_MISMATCH",
        ):
            load_product_default_roles(self.env)

        self.assertTrue(Policy.sync_construction_menu_product_policies())
        records.invalidate_recordset(["role_catalog", "role_surface"])

        for record in records:
            self.assertEqual(record.role_catalog, contract["role_catalog"])
        loaded = load_product_default_roles(self.env)
        self.assertEqual(
            sorted(role["role_code"] for role in loaded["roles"]),
            sorted(role["role_code"] for role in contract["role_catalog"]["default_roles"]),
        )

    def test_declared_admin_surface_owns_the_entry_route(self):
        leaf = {
            "menu_id": 431,
            "action_id": 808,
            "route": "/admin/business-config",
            "entry_target": {
                "type": "admin_surface",
                "surface": "business_config",
                "route": "/admin/business-config",
            },
        }
        _apply_scene_target_projection(
            leaf,
            {(431, 808): "entry.smart_construction_core.menu_sc_business_config_workbench"},
        )
        self.assertEqual(leaf["route"], "/admin/business-config")
        self.assertEqual(leaf["entry_target"]["type"], "admin_surface")
        self.assertEqual(leaf["entry_target"]["surface"], "business_config")

    def test_fresh_install_declares_configuration_entries(self):
        # A fresh Odoo admin has no industry configuration roles. Native menu
        # search applies menu groups even in sudo mode; declare the principal
        # prerequisite without changing any menu, exemption or publication fact.
        menus = self.env['ir.ui.menu'].browse([
            self.env.ref(xmlid).id for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS
        ])
        self.env.user.write({'groups_id': [(4, group.id) for group in menus.mapped('groups_id')]})
        index, by_id, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        from ..services.scenario_product_declarations import _load_surface
        expected_scenarios = {
            binding['menu_key']: row['key']
            for row in _load_surface()['scenarios']
            for binding in row.get('bindings', [])
            if binding['menu_key'] in DIRECT_CONFIGURATION_MENU_XMLIDS
        }
        self.assertTrue(expected_scenarios)
        self.assertEqual(set(DIRECT_CONFIGURATION_MENU_XMLIDS), set(expected_scenarios))
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            with self.subTest(xmlid=xmlid):
                menu = self.env.ref(xmlid)
                self.assertTrue(menu.sc_scenario_exempt)
                self.assertIn(menu.id, by_id, (xmlid, menu.active, menu.get_external_id()))
                self.assertEqual(index[by_id[menu.id]]['location'], 'scenario')
                self.assertTrue(index[by_id[menu.id]]['direct_platform_exempt'])
                entry = self.env['sc.product.scenario.entry'].sudo().search([
                    ('menu_id', '=', menu.id),
                ], limit=1)
                self.assertTrue(entry)
                self.assertEqual(entry.scenario_id.code, expected_scenarios[xmlid])

    def test_upgrade_preserves_direct_declarations_and_revoked_generic_entries(self):
        Scenario = self.env['sc.product.scenario']
        Entry = self.env['sc.product.scenario.entry']
        params = self.env['ir.config_parameter'].sudo()
        module = self.env['ir.module.module'].search([('name', '=', 'smart_construction_core')])
        module.state = 'to upgrade'
        custom = Scenario.create({'code': 'test.custom.direct', 'name': 'Custom'})
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            menu = self.env.ref(xmlid)
            Entry.create({'scenario_id': custom.id, 'menu_id': menu.id}).unlink()
            self.assertTrue(menu.sc_scenario_exempt)
        unknown = self.env['ir.ui.menu'].create({'name': 'Unknown leaf'})
        params.set_param('smart_construction_core.scenario_entry_scope.v1', False)
        Scenario.initialize_direct_entry_exemptions()
        for xmlid in DIRECT_CONFIGURATION_MENU_XMLIDS:
            self.assertTrue(self.env.ref(xmlid).sc_scenario_exempt)
        self.assertFalse(unknown.sc_scenario_exempt)
        Scenario.initialize_direct_entry_exemptions()
        self.assertTrue(self.env.ref(DIRECT_CONFIGURATION_MENU_XMLIDS[0]).sc_scenario_exempt)

    def test_fresh_install_declares_shell_and_platform_direct_entries(self):
        index, by_id, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        Entry = self.env["sc.product.scenario.entry"].sudo()
        for xmlid in DIRECT_WORKSPACE_MENU_XMLIDS + DIRECT_PLATFORM_MENU_XMLIDS:
            with self.subTest(xmlid=xmlid):
                menu = self.env.ref(xmlid)
                if xmlid != "smart_construction_core.menu_sc_workspace_home":
                    self.assertTrue(menu.action)
                self.assertTrue(menu.sc_scenario_exempt)
                location = index[by_id[menu.id]]
                self.assertTrue(location.get("direct_platform_exempt"))
                self.assertTrue(location_business_enabled(location, {}))
                bound = bool(Entry.search_count([("menu_id", "=", menu.id)]))
                self.assertEqual(
                    location["location"],
                    "scenario" if bound else "exempt",
                )

    def test_navigation_exemption_is_one_time_and_direct_binding_survives(self):
        Scenario = self.env["sc.product.scenario"]
        Param = self.env["ir.config_parameter"].sudo()
        menu = self.env.ref(DIRECT_WORKSPACE_MENU_XMLIDS[0])
        Param.set_param(NAVIGATION_ENTRY_SCOPE_MARKER, False)
        Scenario.initialize_navigation_entry_exemptions()
        self.assertTrue(menu.sc_scenario_exempt)
        menu.sc_scenario_exempt = False
        Scenario.initialize_navigation_entry_exemptions()
        self.assertFalse(menu.sc_scenario_exempt)
        self.assertTrue(Param.get_param(NAVIGATION_ENTRY_SCOPE_MARKER))

    def test_direct_platform_exemption_survives_disabled_scenario_filter(self):
        Scenario = self.env["sc.product.scenario"]
        Param = self.env["ir.config_parameter"].sudo()
        menu = self.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        entry = self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ], limit=1)
        self.assertTrue(entry)
        self.assertTrue(menu.sc_scenario_exempt)
        Scenario.initialize_navigation_entry_exemptions()
        self.assertTrue(menu.sc_scenario_exempt)
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        location = index[menu_ids[menu.id]]
        self.assertEqual(location["location"], "scenario")
        self.assertEqual(entry.scenario_id.code, "admin.organization")
        authority = {
            "primary_actions": [{
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": menu.get_external_id()[menu.id],
            }],
        }
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled=business_states({business_key(entry.scenario_id.code): False}),
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={menu.action.id: [menu.get_external_id()[menu.id]]},
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["primary_actions"], authority["primary_actions"])
        self.assertTrue(
            filtered["scenario_composition"]["selected_by_menu"][str(menu.id)][
                "direct_exempt"
            ]
        )

    def test_unbound_configuration_entry_survives_disabled_center_projection(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_enterprise_initialization"
        )
        menu_xmlid = menu.get_external_id()[menu.id]
        self.assertTrue(menu.sc_scenario_exempt)
        self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ]).unlink()
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        location = index[menu_ids[menu.id]]
        self.assertEqual(location["location"], "exempt")
        self.assertTrue(location["direct_platform_exempt"])
        self.assertEqual(location["direct_platform_kind"], "configuration")

        authority = {
            "admin_actions": [{
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": menu_xmlid,
                "label": menu.name,
                "route": f"/a/{menu.action.id}?menu_id={menu.id}",
                "delivery_bucket": "delivery_business_config",
                "entry_target": {
                    "type": "compatibility",
                    "delivery_scope": "configuration",
                },
            }],
        }
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled={},
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={menu.action.id: [menu_xmlid]},
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["admin_actions"], authority["admin_actions"])
        composition = filtered["scenario_composition"]
        self.assertFalse(
            composition["center_enablement"][
                "construction.center.product_configuration"
            ]
        )
        selected = composition["selected_by_menu"][str(menu.id)]
        self.assertEqual(selected["location"], "exempt")
        self.assertTrue(selected["direct_exempt"])
        self.assertEqual(selected["direct_platform_kind"], "configuration")

        nav = [{
            "key": f"menu:{menu.id}",
            "label": menu.name,
            "menu_id": menu.id,
            "action_id": menu.action.id,
            "menu_xmlid": menu_xmlid,
            "route": f"/a/{menu.action.id}?menu_id={menu.id}",
            "children": [],
            "delivery_bucket": "delivery_business_config",
            "entry_target": {
                "type": "compatibility",
                "delivery_scope": "configuration",
            },
            "policy_center_key": "construction.center.product_configuration",
            "policy_center_label": "产品配置",
            "policy_center_sequence": 110,
        }]
        projected = project_authorized_nav_with_env(
            self.env,
            nav,
            filtered,
        )

        def menu_ids_in_tree(nodes):
            found = set()
            for node in nodes or []:
                if not isinstance(node, dict):
                    continue
                canonical = (
                    node.get("canonical_navigation")
                    if isinstance(node.get("canonical_navigation"), dict)
                    else {}
                )
                found.add(int(node.get("menu_id") or canonical.get("menu_id") or 0))
                found.update(menu_ids_in_tree(node.get("children") or []))
            return found

        self.assertIn(menu.id, menu_ids_in_tree(projected["nav"]))

    def test_disabled_business_direct_pages_do_not_materialize_centers(self):
        Entry = self.env["sc.product.scenario.entry"].sudo()
        menu_xmlids = (
            "smart_construction_core.menu_sc_my_work",
            "smart_construction_core.menu_sc_runtime_user_management",
            "smart_construction_core.menu_sc_business_config_workbench",
        )
        menus = {
            xmlid: self.env.ref(xmlid)
            for xmlid in menu_xmlids
        }
        enabled = {
            entry.scenario_id.code: False
            for entry in Entry.search([("menu_id", "in", [menu.id for menu in menus.values()])])
        }
        authority = {"primary_actions": [
            {
                "menu_id": menu.id,
                "action_id": menu.action.id,
                "menu_xmlid": xmlid,
            }
            for xmlid, menu in menus.items()
        ]}
        index, menu_ids, _ = runtime_menu_scope(
            self.env,
            load_maintained_runtime_surface(self.env),
        )
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled=enabled,
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={
                menu.action.id: [xmlid]
                for xmlid, menu in menus.items()
            },
            company_id=self.env.company.id,
        )
        self.assertEqual(filtered["primary_actions"], authority["primary_actions"])

        workspace_home = self.env.ref(
            "smart_construction_core.menu_sc_workspace_home"
        )
        role_home_nav = [{
            "label": "业务场景",
            "children": [{
                "label": "工作台",
                "policy_center_key": "workspace.home.workbench",
                "policy_center_label": "工作台",
                "policy_center_sequence": 10,
                "children": [{
                    "label": "角色首页",
                    "menu_id": workspace_home.id,
                    "action_id": 0,
                    "menu_xmlid": "smart_construction_core.menu_sc_workspace_home",
                    "scene_key": "workspace.home",
                    "route": "/s/workspace.home",
                    "entry_target": {
                        "type": "scene",
                        "scene_key": "workspace.home",
                        "compatibility_refs": {"menu_id": workspace_home.id},
                    },
                    "policy_center_key": "workspace.home.workbench",
                    "policy_center_label": "工作台",
                    "policy_center_sequence": 10,
                }],
            }],
        }]
        projected = project_authorized_nav_with_env(
            self.env,
            role_home_nav,
            filtered,
        )
        center_keys = {
            center["key"]
            for center in projected["tree"]["centers"]
        }
        self.assertNotIn("workspace.home.workbench", center_keys)
        self.assertNotIn("construction.center.administration", center_keys)
        self.assertIn("construction.center.product_configuration", center_keys)
        self.assertEqual([node["label"] for node in projected["nav"]], ["业务场景", "产品配置"])

        workbench_entry = Entry.search([
            ("menu_id", "=", menus[
                "smart_construction_core.menu_sc_my_work"
            ].id),
        ], limit=1)
        admin_entry = Entry.search([
            ("menu_id", "=", menus[
                "smart_construction_core.menu_sc_runtime_user_management"
            ].id),
        ], limit=1)
        filtered = filter_business_authority(
            authority,
            surface_index=index,
            enabled={
                **enabled,
                workbench_entry.scenario_id.code: True,
                admin_entry.scenario_id.code: True,
            },
            entries=[],
            menu_xmlids_by_id=menu_ids,
            menu_xmlids_by_action={
                menu.action.id: [xmlid]
                for xmlid, menu in menus.items()
            },
            company_id=self.env.company.id,
        )
        projected = project_authorized_nav_with_env(
            self.env,
            [],
            filtered,
        )
        center_keys = {
            center["key"]
            for center in projected["tree"]["centers"]
        }
        self.assertIn("workspace.home.workbench", center_keys)
        self.assertIn("construction.center.administration", center_keys)
        self.assertEqual([node["label"] for node in projected["nav"]], ["业务场景", "产品配置"])
        self.assertIn("construction.center.product_configuration", center_keys)
        self.assertNotIn("产品配置", [node["label"] for node in projected["nav"][0]["children"]])

    def test_bound_business_page_still_cannot_claim_direct_exemption(self):
        menu = self.env.ref("smart_construction_core.menu_sc_user_payment_apply")
        self.assertTrue(self.env["sc.product.scenario.entry"].sudo().search_count([
            ("menu_id", "=", menu.id),
        ]))
        menu.sc_scenario_exempt = False
        with self.assertRaises(ValidationError):
            menu.sc_scenario_exempt = True

    def test_direct_exemption_does_not_expand_native_menu_visibility(self):
        config_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        menu = self.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        self.assertTrue(menu.sc_scenario_exempt)
        self.assertIn(config_group, menu.groups_id)
        principal = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Direct exemption ACL principal",
            "login": "direct.exemption.acl.principal",
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        self.assertNotIn(
            menu.id,
            self.env["ir.ui.menu"].with_user(principal)._visible_menu_ids(),
        )

    def test_completed_install_does_not_restore_revoked_declaration(self):
        menu = self.env.ref(DIRECT_CONFIGURATION_MENU_XMLIDS[0])
        menu.sc_scenario_exempt = False
        self.env['sc.product.scenario'].initialize_direct_entry_exemptions()
        self.assertFalse(menu.sc_scenario_exempt)
        unknown = self.env['ir.ui.menu'].create({'name': 'Unknown action', 'action': '%s,%s' % (menu.action._name, menu.action.id)})
        self.assertFalse(unknown.sc_scenario_exempt)

    def test_scope_indexes_group_gated_menus_for_unprivileged_principal(self):
        """The scene-fact index must not inherit native menu visibility."""
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import runtime_menu_scope

        config_group = self.env.ref(
            'smart_construction_core.group_sc_cap_business_config_admin'
        )
        principal = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Scope index principal',
            'login': 'scope.index.principal',
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        menu = self.env['ir.ui.menu'].create({
            'name': 'Group-gated config leaf',
            'parent_id': self.env.ref('smart_construction_core.menu_sc_root').id,
            'sc_scenario_exempt': True,
            'groups_id': [(4, config_group.id)],
        })
        # Native visible search still hides it from the unprivileged principal.
        principal_env = self.env(user=principal.id)
        self.assertFalse(principal_env['ir.ui.menu'].sudo().search([('id', '=', menu.id)]))
        # The fact index must still resolve the menu and its explicit exemption.
        index, by_id, _ = runtime_menu_scope(principal_env)
        self.assertIn(menu.id, by_id)
        self.assertEqual(index[by_id[menu.id]]['location'], 'exempt')

    def test_maintained_surface_falls_back_to_native_center_when_policy_is_incomplete(self):
        scenario = self.env["sc.product.scenario"].sudo().create({
            "code": "test.native.center.fallback",
            "name": "Native center fallback",
        })
        menu = self.env.ref("smart_construction_core.menu_sc_construction_contract")
        self.env["sc.product.scenario.entry"].sudo().create({
            "scenario_id": scenario.id,
            "menu_id": menu.id,
            "intent": "view",
        })
        surface = load_maintained_runtime_surface(self.env)
        row = next(
            row
            for row in surface["scenarios"]
            if row["key"] == scenario.code
        )
        self.assertEqual(len(row["bindings"]), 1)
        self.assertEqual(
            row["bindings"][0]["center_key"],
            "construction.center.contract",
        )
        self.assertTrue(row["bindings"][0]["center_name"])

    def test_xmlid_batches_match_native_choice_and_keep_group_authority_live(self):
        from unittest.mock import patch
        from odoo.addons.smart_core.delivery.menu_service import MenuService
        from ..services import scenario_surface_projection as projection

        groups = self.env['res.groups'].create([
            {'name': 'Batch metadata with aliases'}, {'name': 'Batch metadata without XMLID'},
        ])
        metadata = self.env['ir.model.data']
        for name in ['first_group_alias', 'second_group_alias']:
            metadata.create({'module': 'test_r7_metadata', 'name': name,
                             'model': 'res.groups', 'res_id': groups[0].id})
        expected = {group.id: group.get_external_id().get(group.id, '') for group in groups}
        principal = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Metadata batch principal', 'login': 'test.r7.metadata.principal',
            'groups_id': [(6, 0, [self.env.ref('base.group_user').id])],
        })
        service = MenuService(self.env(user=principal.id))
        original = type(groups).get_external_id
        calls = []
        def observe(records):
            calls.append(records.ids)
            return original(records)
        with patch.object(type(groups), 'get_external_id', observe):
            self.assertFalse(service._groups_authorize_current_user(groups))
            principal.write({'groups_id': [(4, groups[0].id)]})
            self.assertTrue(service._groups_authorize_current_user(groups))
            principal.write({'groups_id': [(3, groups[0].id)]})
            self.assertFalse(service._groups_authorize_current_user(groups))
        self.assertEqual(calls, [groups.ids])
        self.assertEqual(service._group_xmlid_cache, expected)

        menu = self.env['ir.ui.menu'].create({
            'name': 'Archived metadata binding', 'active': False,
            'groups_id': [(4, groups[0].id)],
        })
        for name in ['first_menu_alias', 'second_menu_alias']:
            metadata.create({'module': 'test_r7_metadata', 'name': name,
                             'model': 'ir.ui.menu', 'res_id': menu.id})
        scenario = self.env['sc.product.scenario'].create({
            'code': 'test.r7.metadata', 'name': 'Archived metadata scenario', 'active': False,
        })
        self.env['sc.product.scenario.entry'].create({'scenario_id': scenario.id, 'menu_id': menu.id})
        actor_env = self.env(user=principal.id)
        with patch.object(projection, '_menu_external_ids', return_value={}):
            before = projection.load_maintained_runtime_surface(actor_env)
            before_scope = projection.runtime_menu_scope(actor_env, before)
        after = projection.load_maintained_runtime_surface(actor_env)
        self.assertEqual(after, before)
        self.assertEqual(projection.runtime_menu_scope(actor_env, after), before_scope)
        archived = next(row for row in after['scenarios'] if row['key'] == scenario.code)
        self.assertFalse(archived['active'])
        self.assertEqual(archived['bindings'][0]['menu_key'], menu.get_external_id()[menu.id])

    def _migration(self, version_dir):
        path = Path(__file__).resolve().parents[1] / (
            "migrations/%s/pre-migrate.py" % version_dir
        )
        return runpy.run_path(str(path))["migrate"]

    @staticmethod
    def _cursor(table_exists, xmlid_row=None):
        class Cursor:
            def __init__(self):
                self.queries = []
                self.row = None

            def execute(self, query, params=None):
                normalized = " ".join(str(query).split())
                self.queries.append((normalized, params))
                if normalized.startswith("SELECT to_regclass"):
                    self.row = (
                        ("public.sc_product_scenario_entry",)
                        if table_exists else (None,)
                    )
                elif normalized.startswith("SELECT res_id"):
                    self.row = xmlid_row
                else:
                    self.row = None

            def fetchone(self):
                return self.row

        return Cursor()

    def test_old_version_without_scenario_table_is_a_compatible_noop(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in ("17.0.0.172", "17.0.0.173"):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))
                    self.assertIn("to_regclass", cursor.queries[0][0])

    def test_modern_version_without_scenario_table_must_fail(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in (
                "17.0.0.174",
                "17.0.0.179",
                "17.0.0.180",
                "17.0.0.182",
            ):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    with self.assertRaisesRegex(
                        RuntimeError, "SCENARIO_ENTRY_TABLE_MISSING_INVALID_STATE"
                    ):
                        self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))

    def test_unknown_version_without_scenario_table_must_fail(self):
        for version_dir in ("17.0.0.180", "17.0.0.181"):
            for installed_version in ("", None, "garbage", "17.0"):
                with self.subTest(version_dir=version_dir, version=installed_version):
                    cursor = self._cursor(False)
                    with self.assertRaisesRegex(
                        RuntimeError, "SCENARIO_ENTRY_TABLE_MISSING_UNKNOWN_VERSION"
                    ):
                        self._migration(version_dir)(cursor, installed_version)
                    self.assertEqual(1, len(cursor.queries))

    def test_existing_table_runs_original_migration_operations(self):
        cursor = self._cursor(True)
        self._migration("17.0.0.180")(cursor, "17.0.0.174")
        self.assertEqual(2, len(cursor.queries))
        self.assertIn("ALTER TABLE sc_product_scenario_entry", cursor.queries[-1][0])
        self.assertIn(
            "DROP CONSTRAINT IF EXISTS sc_product_scenario_entry_menu_uniq",
            cursor.queries[-1][0],
        )

        cursor = self._cursor(True, xmlid_row=(321,))
        self._migration("17.0.0.181")(cursor, "17.0.0.174")
        self.assertEqual(3, len(cursor.queries))
        self.assertIn("SELECT res_id", cursor.queries[1][0])
        self.assertIn("DELETE FROM sc_product_scenario_entry", cursor.queries[2][0])
        self.assertEqual((321,), cursor.queries[2][1])

    def test_existing_table_without_runtime_user_xmlid_keeps_entries(self):
        cursor = self._cursor(True, xmlid_row=None)
        self._migration("17.0.0.181")(cursor, "17.0.0.174")
        self.assertEqual(2, len(cursor.queries))
        self.assertFalse(any("DELETE FROM" in query for query, _params in cursor.queries))

    def test_runtime_user_management_keeps_scenario_identity_and_direct_access(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_runtime_user_management",
            raise_if_not_found=False,
        )
        self.assertTrue(menu)
        entry = self.env["sc.product.scenario.entry"].sudo().search([
            ("menu_id", "=", menu.id),
        ], limit=1)
        self.assertTrue(entry)
        self.assertEqual(entry.scenario_id.code, "admin.organization")
        self.assertTrue(menu.sc_scenario_exempt)
