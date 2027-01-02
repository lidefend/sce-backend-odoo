import ast
import base64
import csv
from io import StringIO
import json
import runpy
import os
import hashlib
from contextlib import contextmanager
from copy import deepcopy
from time import perf_counter
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from psycopg2.errors import UniqueViolation

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import Form, TransactionCase, tagged
from lxml import etree

from odoo.addons.smart_core.core.contract_version_negotiation import (
    WEB_CLIENT_CONTRACT_CAPABILITIES,
)
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from ..services.scenario_product_declarations import (
    DIRECT_CONFIGURATION_MENU_XMLIDS,
    DIRECT_NAVIGATION_MENU_XMLIDS,
    DIRECT_PLATFORM_MENU_XMLIDS,
    DIRECT_WORKSPACE_MENU_XMLIDS,
)
from ..models.support.product_scenario import NAVIGATION_ENTRY_SCOPE_MARKER
from ..services.scenario_surface_projection import (
    _apply_scene_target_projection,
    project_authorized_nav_with_env,
    load_maintained_runtime_surface,
    load_runtime_surface,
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
    configuration_mechanism_is_locked,
    configuration_fact_scope,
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

    def _assert_employee_work_phone_ownership(self):
        from odoo.addons.smart_core.core.navigation_entry_target import normalize_odoo_action_result
        from odoo.addons.smart_core.core.record_write_version import TOKEN_FIELD
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.execute_button import _native_action_scene_key
        from odoo.addons.smart_core.tests.platform_company_test_support import license_multi_company
        from .business_case import BusinessTransactionCase

        with self.env.cr.savepoint() as fixture:
            companies = self.env["res.company"].create([
                {"name": "Employee telephone company A"},
                {"name": "Employee telephone company B"},
            ])
            a, b = companies
            for company, suffix in zip(companies, ("a", "b")):
                BusinessTransactionCase.register_business_company(company, tenant_key="work-phone-" + suffix)
            license_multi_company(self.env, companies)
            a.partner_id.phone = "office-a-telephone"
            b.partner_id.phone = "office-b-telephone"
            internal = self.env.ref("base.group_user")
            config = self.env.ref("smart_construction_core.group_sc_cap_business_config_admin")

            def create_user(login, groups, allowed_companies, **extra):
                return self.env["res.users"].with_context(no_reset_password=True).create({
                    "name": login, "login": login,
                    "company_id": a.id, "company_ids": [(6, 0, allowed_companies.ids)],
                    "groups_id": [(6, 0, groups.ids)], **extra,
                })

            actor = create_user("work-phone-config-admin", internal | config, companies)
            local_actor = create_user("work-phone-local-admin", internal | config, a)
            target = create_user(
                "work-phone-target", internal, companies,
                phone="legacy-account-telephone", email="work-phone@example.test",
            )
            target.partner_id.write({"phone": "contact-telephone", "mobile": "contact-mobile"})
            contact_before = target.partner_id.read(["phone", "mobile", "email"])[0]
            with self.assertRaises(UserError):
                target.with_user(local_actor).with_context(
                    allowed_company_ids=[a.id], sc_runtime_user_management=True,
                ).write({"mobile": "out-of-scope-contact-mobile"})
            self.assertEqual(target.partner_id.mobile, contact_before["mobile"])
            managed = target.with_user(actor).with_context(sc_runtime_user_management=True)
            in_a = managed.with_context(allowed_company_ids=[a.id, b.id])
            in_b = managed.with_context(allowed_company_ids=[b.id, a.id])

            with self.assertRaisesRegex(UserError, "建立员工档案"):
                in_b.action_sc_edit_employee_work_phone()
            for field in ("work_phone", "mobile_phone"):
                with self.assertRaisesRegex(ValidationError, "不支持写入"):
                    in_b.write({field: "unsupported-working-telephone"})
            with self.assertRaisesRegex(ValidationError, "不支持写入"):
                in_b.load(["login", "mobile_phone"], [[target.login, "unsupported-contact-mobile"]])
            with self.assertRaisesRegex(ValidationError, "不支持写入"):
                in_b.env.user.write({"work_phone": "unsupported-working-telephone"})

            self.assertTrue(in_b.with_context(
                default_work_phone="client-default-work-telephone",
                default_work_email="client-default@example.test",
                default_mobile_phone="client-default-work-mobile",
            ).action_sc_ensure_employee_profile())
            self.assertFalse(in_a.employee_id)
            self.assertTrue(in_a.action_sc_ensure_employee_profile())
            employee_a = in_a.employee_id
            employee_b = in_b.employee_id
            self.assertEqual((employee_a.company_id, employee_b.company_id), (a, b))
            self.assertEqual((employee_a.work_phone, employee_b.work_phone), (a.partner_id.phone, b.partner_id.phone))
            self.assertEqual(employee_b.work_contact_id.id, target.partner_id.id)
            self.assertEqual(employee_b.work_email, target.email)
            self.assertEqual(target.partner_id.read(["phone", "mobile", "email"])[0], contact_before)

            action = in_b.action_sc_edit_employee_work_phone()
            self.assertEqual((action["res_model"], action["res_id"]), ("hr.employee", employee_b.id))
            view = self.env.ref("smart_construction_core.view_sc_employee_work_phone_form")
            self.assertEqual(action["views"], [(view.id, "form")])
            normalized = normalize_odoo_action_result(
                in_b.env, action, source_model="res.users", source_record_id=in_b.id,
                scene_key=_native_action_scene_key(action),
            )
            self.assertEqual(normalized["entry_target"]["scene_key"], "entry.smart_construction_core.action_sc_employee_work_phone")
            record_entry = normalized["entry_target"]["record_entry"]
            self.assertEqual((record_entry["model"], record_entry["record_id"]), ("hr.employee", employee_b.id))
            self.assertEqual(record_entry["entry_intent"], "explicit_edit")
            self.assertEqual(normalized["entry_target"]["compatibility_refs"]["view_id"], view.id)
            self.assertEqual(in_a.action_sc_edit_employee_work_phone()["res_id"], employee_a.id)
            employee_b.sudo().active = False
            self.env.invalidate_all()
            self.assertFalse(in_b.with_context(active_test=True).employee_id)
            self.assertTrue(in_b.action_sc_ensure_employee_profile())
            self.assertEqual(in_b.action_sc_edit_employee_work_phone()["res_id"], employee_b.id)
            self.assertFalse(employee_b.sudo().active)
            employee_b.sudo().active = True
            with self.assertRaises(AccessError):
                target.with_user(target).with_context(allowed_company_ids=[a.id]).action_sc_edit_employee_work_phone()
            with self.assertRaises(AccessError):
                self.env["hr.employee"].browse(employee_b.id).with_user(local_actor).with_context(
                    allowed_company_ids=[a.id],
                ).write({"work_phone": "cross-company-telephone"})

            delivered = UiContractV2Handler(
                env=in_b.env, su_env=self.env, payload={"params": {
                    "source_type": "scene_contract", "scene_key": normalized["entry_target"]["scene_key"],
                    "view_type": "form", "record_id": employee_b.id, "render_profile": "edit",
                    "delivery_profile": "full", "client_type": "web_pc",
                    "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                }},
            ).handle()
            envelope = delivered.to_legacy_dict() if hasattr(delivered, "to_legacy_dict") else delivered
            self.assertTrue(envelope.get("ok"), envelope.get("error"))
            contract = envelope["data"]
            self.assertEqual(contract["dataContract"]["mainData"]["work_phone"], employee_b.work_phone)
            self.assertTrue(contract["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]["write"])

            api = ApiDataHandler(in_b.env)
            common = {"model": "hr.employee", "ids": [employee_b.id]}
            before, _ = api.handle(params={
                **common, "op": "read", "fields": ["work_phone", TOKEN_FIELD],
            })
            old_token = before["records"][0][TOKEN_FIELD]

            def save_phone(value):
                return api.handle(params={
                    **common, "op": "write", "if_match": old_token,
                    "return_fields": ["work_phone"], "vals": {"work_phone": value},
                })

            actor_api = ApiDataHandler(in_b.env)
            user_record = {"model": "res.users", "ids": target.ids, "context": {"sc_runtime_user_management": True}}
            account_before, _ = actor_api.handle(params={
                **user_record, "op": "read", "fields": ["mobile", TOKEN_FIELD],
            })
            saved, _ = save_phone("updated-working-telephone")
            self.assertNotEqual(saved["record_version"], old_token)
            conflict = save_phone("stale-working-telephone")
            self.assertEqual(conflict["error"]["reason_code"], "RECORD_VERSION_CONFLICT")
            wrong_target = actor_api.handle(params={
                **user_record, "op": "write", "if_match": account_before["records"][0][TOKEN_FIELD],
                "return_fields": ["mobile"], "vals": {"mobile": "wrong-account-telephone", "work_phone": "stale-working-telephone"},
            })
            self.assertFalse(wrong_target["ok"])
            self.assertIn("不支持写入", wrong_target["error"]["message"])
            reread, _ = api.handle(params={**common, "op": "read", "fields": ["work_phone"]})
            self.assertEqual(reread["records"][0]["work_phone"], "updated-working-telephone")
            a_readback, _ = ApiDataHandler(in_a.env).handle(params={
                "model": "hr.employee", "ids": [employee_a.id], "op": "read", "fields": ["work_phone"],
            })
            self.assertEqual(a_readback["records"][0]["work_phone"], a.partner_id.phone)
            self.assertEqual(target.phone, "legacy-account-telephone")
            self.assertEqual(target.partner_id.read(["phone", "mobile", "email"])[0], contact_before)
            self._assert_personnel_profile_company_switch(in_a, in_b, employee_a, employee_b)
            in_a.write({"mobile": "managed-contact-mobile", "email": "updated-work-phone@example.test"})
            self.assertEqual(target.partner_id.mobile, "managed-contact-mobile")
            self.assertEqual(target.partner_id.email, "updated-work-phone@example.test")
            self.assertEqual(target.phone, "legacy-account-telephone")
            self.assertEqual(target.partner_id.phone, "contact-telephone")
            self.assertEqual(employee_a.work_phone, a.partner_id.phone)
            self.assertEqual(employee_b.work_phone, "updated-working-telephone")
            fixture.rollback()
        return {view.id}

    def _assert_personnel_profile_company_switch(self, in_a, in_b, employee_a, employee_b):
        a, b = employee_a.company_id, employee_b.company_id
        department_a, department_b, department_a_new = self.env["hr.department"].create([
            {"name": "Personnel department A", "company_id": a.id},
            {"name": "Personnel department B", "company_id": b.id},
            {"name": "Personnel department A updated", "company_id": a.id},
        ])
        job_a, job_b, job_a_new = self.env["hr.job"].create([
            {"name": "Personnel job A", "company_id": a.id},
            {"name": "Personnel job B", "company_id": b.id},
            {"name": "Personnel job A updated", "company_id": a.id},
        ])
        a_profile = in_a.with_context(active_test=False)
        b_profile = in_b.with_context(active_test=False)

        def personnel(profile):
            return (
                profile.sc_personnel_department_id.id,
                profile.sc_personnel_job_id.id,
                profile.sc_personnel_active,
            )

        def write_personnel(profile, department, job, active):
            return profile.write({
                "sc_personnel_department_id": department.id,
                "sc_personnel_job_id": job.id,
                "sc_personnel_active": active,
            })

        write_personnel(a_profile, department_a, job_a, True)
        write_personnel(b_profile, department_b, job_b, False)
        expected_a = (department_a.id, job_a.id, True)
        expected_b = (department_b.id, job_b.id, False)
        self.assertEqual(personnel(a_profile), expected_a)
        self.assertEqual(personnel(b_profile), expected_b)
        self.assertEqual(personnel(a_profile), expected_a)

        write_personnel(a_profile, department_a_new, job_a_new, True)
        employee_a.invalidate_recordset(["department_id", "job_id", "active"])
        employee_b.invalidate_recordset(["department_id", "job_id", "active"])
        self.assertEqual(
            (employee_a.department_id.id, employee_a.job_id.id, employee_a.active),
            (department_a_new.id, job_a_new.id, True),
        )
        self.assertEqual(
            (employee_b.department_id.id, employee_b.job_id.id, employee_b.active),
            expected_b,
        )
        self.assertEqual(personnel(a_profile), (department_a_new.id, job_a_new.id, True))
        self.assertEqual(personnel(b_profile), expected_b)
        self.assertEqual(personnel(a_profile), (department_a_new.id, job_a_new.id, True))

    def _assert_employee_role_shortcut_action_identity(self):
        from odoo.addons.smart_core.delivery.scene_identity import (
            native_delegate_scene_key,
            native_scene_key_from_target,
        )

        internal_group = self.env.ref("base.group_user")
        config_group = self.env.ref(
            "smart_construction_core.group_sc_cap_business_config_admin"
        )
        expected_action = self.env.ref(
            "smart_construction_core.action_user_role_assignment"
        )
        expected_menu = self.env.ref(
            "smart_construction_core.menu_user_role_assignment"
        )
        expected_tree = self.env.ref(
            "smart_construction_core.view_sc_user_business_role_assignment_tree"
        )
        expected_form = self.env.ref(
            "smart_construction_core.view_sc_user_business_role_assignment_form"
        )
        expected_menu_xmlid = expected_menu.get_external_id()[expected_menu.id]
        expected_action_xmlid = expected_action.get_external_id()[
            expected_action.id
        ]
        with self.env.cr.savepoint() as shortcut_fixture:
            def create_user(login, groups):
                return self.env["res.users"].with_context(
                    no_reset_password=True
                ).create({
                    "name": login,
                    "login": login,
                    "company_id": self.env.company.id,
                    "company_ids": [(6, 0, [self.env.company.id])],
                    "groups_id": [(6, 0, groups.ids)],
                })

            actor = create_user(
                "employee-role-shortcut-config-admin",
                internal_group | config_group,
            )
            target = create_user(
                "employee-role-shortcut-target",
                internal_group,
            )
            from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

            accounts = self.env.ref("smart_construction_core.menu_sc_runtime_user_management")
            account_action = self.env.ref("smart_construction_core.action_sc_runtime_user_management")
            self.assertEqual(accounts.parent_id, self.env.ref("smart_construction_core.menu_sc_business_config_center"))
            self.assertEqual(accounts.action, account_action)
            self.assertEqual(accounts.groups_id, account_action.groups_id)
            self.assertTrue(accounts.sc_scenario_exempt)
            employees = self.env.ref("smart_construction_core.menu_sc_employee_management")
            self.assertEqual(employees.parent_id, self.env.ref("smart_construction_core.menu_sc_hr_admin_center"))
            office = create_user(
                "employee-role-shortcut-office",
                internal_group | self.env.ref("smart_construction_core.group_sc_cap_office_admin"),
            )
            for principal, allowed in ((actor, True), (office, False), (target, False)):
                env = self.env(user=principal.id, su=False)
                service = MenuFactService(env)
                access = service.entry_access(menu_id=accounts.id, action_id=account_action.id)
                self.assertEqual(access["visible"], allowed, access)
                self.assertEqual(access["allowed"], allowed, access)
                direct = service.entry_access(action_id=account_action.id)
                self.assertEqual(direct["allowed"], allowed, direct)
                if not allowed:
                    self.assertEqual(direct["reason_code"], "NATIVE_ACTION_GROUP_DENIED", direct)

            from odoo.addons.smart_core.security import tenant_payload_operator as lifecycle
            from odoo.addons.smart_core.tests.test_tenant_payload_operator_lifecycle import (
                TestTenantPayloadOperatorLifecycle,
            )

            identity = "smart_core.customer_import_operator"
            self.env["ir.config_parameter"].sudo().set_param(
                "sc.tenant.bound_tenant_key", "operator-lifecycle-test",
            )
            declaration = TestTenantPayloadOperatorLifecycle.declaration(
                self, identity_key=identity, login="managed-operator-visibility-fixture",
            )
            approval = TestTenantPayloadOperatorLifecycle.authorization(
                self, operator_identity_key=identity,
            )
            lifecycle.provision(self.env, declaration=declaration, authorization=approval)
            lifecycle.grant_import_scope(self.env, identity_xmlid=identity, authorization=approval)
            withdrawn = lifecycle.revoke_import_scope(self.env, identity_xmlid=identity)
            operator = self.env.ref(identity)
            self.assertFalse(withdrawn["operator"]["is_importer"])
            self.assertFalse(self.env["sc.business.role.change"].sudo().search_count([
                ("first_authorization_executor_id", "=", operator.id),
            ]))
            for action_xmlid in (
                "action_sc_runtime_user_management",
                "action_sc_employee_management",
                "action_sc_product_data_permission_v1",
            ):
                user_action = self.env.ref(f"smart_construction_core.{action_xmlid}")
                listed = self.env["res.users"].with_user(actor).with_context(active_test=False).search(
                    ast.literal_eval(user_action.domain) + [("id", "in", (actor | target | operator).ids)]
                )
                self.assertEqual(set(listed.ids), {actor.id, target.id}, action_xmlid)
            self.assertFalse(operator.with_user(actor).sc_runtime_company_maintainable)
            with self.assertRaises(ValidationError):
                operator.with_user(actor).action_sc_manage_business_roles()
            action = target.with_user(actor).action_sc_manage_business_roles()
            self.assertEqual(action["type"], "ir.actions.act_window")
            self.assertEqual(action["id"], expected_action.id)
            self.assertEqual(action["menu_id"], expected_menu.id)
            self.assertEqual(action["menu_xmlid"], expected_menu_xmlid)
            self.assertEqual(expected_menu.action.id, expected_action.id)
            self.assertEqual(
                native_scene_key_from_target(action),
                native_delegate_scene_key(
                    menu_id=expected_menu.id,
                    action_id=expected_action.id,
                    menu_xmlid=expected_menu_xmlid,
                    action_xmlid=expected_action_xmlid,
                ),
            )
            self.assertEqual(action["res_model"], "sc.user.role.assignment")
            self.assertEqual(action["view_mode"], "tree,form")
            self.assertEqual(
                action["views"],
                [(expected_tree.id, "tree"), (expected_form.id, "form")],
            )
            self.assertEqual(action["domain"], [("user_id", "=", target.id)])
            self.assertEqual(
                action["context"]["default_user_id"],
                target.id,
            )
            self.assertIs(action["context"]["active_test"], False)
            self.assertIs(action["context"]["sc_runtime_user_management"], True)
            shortcut_fixture.rollback()

    def _assert_tenant_owner_company_scope(self):
        from datetime import timedelta
        from secrets import token_hex

        from odoo import Command
        from odoo.addons.smart_core.security.group_assignment import verified_sources
        from odoo.addons.smart_core.tests.platform_company_test_support import license_multi_company

        from ..models.support.approval_reviewer_guard import _company_scoped_reviewers

        capability = token_hex(32)
        with (
            patch.dict(os.environ, {"SC_TENANT_PAYLOAD_MAINTENANCE_CAPABILITY": capability}),
            self.env.cr.savepoint() as fixture,
        ):
            companies = self.env["res.company"].create([
                {"name": name, "is_platform_bootstrap_company": False}
                for name in (
                    "Tenant owner home fixture",
                    "Tenant owner second company fixture",
                    "Tenant owner later company fixture",
                    "Tenant owner foreign company fixture",
                )
            ])
            home, second, later, foreign = companies
            tenant_key = "tenant-owner-fact-test"
            params = self.env["ir.config_parameter"].sudo()
            params.set_param("sc.tenant.bound_tenant_key", tenant_key)
            license_multi_company(self.env, home)
            subscription = self.env["sc.subscription"].search([("company_id", "=", home.id)], limit=1)
            default = self.env["sc.subscription.plan"].create({
                "name": "Tenant owner single-company fallback fixture",
                "code": "tenant-owner-scope-fallback", "multi_company_enabled": False,
            })
            params.set_param("sc.subscription.default_plan_code", default.code)

            internal_group = self.env.ref("base.group_user")
            ordinary_group = self.env.ref("smart_construction_core.group_sc_role_project_user")
            owner_group = self.env.ref("smart_construction_core.group_sc_role_tenant_owner")
            self.assertFalse(owner_group.sc_assignable_user_permission)
            user = self.env["res.users"].with_context(no_reset_password=True).create({
                "login": "tenant-owner-company-scope-fixture",
                "name": "Tenant owner company scope fixture",
                "company_id": home.id,
                "company_ids": [Command.set(home.ids)],
                "groups_id": [Command.set(internal_group.ids)],
            })
            project_source = "fixture:independent_project_member"
            user._sc_replace_group_authority_source(project_source, ordinary_group.ids)
            user.write({"company_ids": [Command.link(foreign.id)]})
            self.assertEqual(verified_sources(user.sc_group_authority_state)[project_source], set(ordinary_group.ids))
            caller = user.with_user(user).with_context(allowed_company_ids=(home | foreign).ids)
            ordinary_groups = set(user.groups_id.ids)
            self.assertEqual(set(caller._sc_authorized_company_ids()), set((home | foreign).ids))
            self.assertEqual(set(caller.env.companies.ids), set((home | foreign).ids))
            self.assertEqual(caller._sc_tenant_owner_authorized_company_ids(), [])
            self.assertEqual(_company_scoped_reviewers(user, foreign), user)

            registry = self.env["sc.tenant.company.registration"].with_context(
                sc_tenant_payload_import=True,
                sc_tenant_payload_maintenance_capability=capability,
            )

            def register(company, key=tenant_key):
                return registry.create({
                    "tenant_key": key,
                    "company_id": company.id,
                    "source_module": "customer_owner_scope_test",
                    "source_external_key": company.name,
                })

            home_registration = register(home)
            second_registration = register(second)
            register(foreign, "tenant-owner-foreign-test")
            pre_grant_epoch = user.token_version
            projected = caller._sc_company_ids_after_tenant_owner_change(
                ordinary_groups | {owner_group.id}, tenant_key=tenant_key,
            )
            self.assertEqual(projected, sorted((home | second).ids))
            source = "fixture:tenant_owner"
            user._sc_replace_group_authority_source(source, owner_group.ids)
            user._sc_update_tenant_owner_company_source(source, tenant_key)
            self.assertEqual(set(user.company_ids.ids), set((home | second).ids))
            self.assertGreater(user.token_version, pre_grant_epoch)

            def native_probe(marker, allowed_company_ids=()):
                return user.with_user(user).with_context(
                    allowed_company_ids=list(allowed_company_ids), owner_scope_test_request=marker,
                )

            caller = native_probe("fresh")
            self.assertEqual(caller._sc_authorized_company_ids(), projected)
            self.assertEqual(set(caller.env.companies.ids), set((home | second).ids))
            self.assertEqual(set(caller._sc_data_company_ids()), set((home | second).ids))
            self.assertEqual(_company_scoped_reviewers(user, home), user)
            self.assertEqual(_company_scoped_reviewers(user, second), user)
            self.assertFalse(_company_scoped_reviewers(user, foreign))
            for company in (home, second):
                profile = company.with_user(user).with_context(allowed_company_ids=company.ids)
                self.assertEqual(profile.action_sc_open_enterprise_profile()["res_id"], company.id)
            self._assert_tenant_owner_office_configuration(user, home, second, foreign)
            with self.assertRaises(AccessError):
                native_probe("foreign", foreign.ids).env.companies
            with self.assertRaises(AccessError):
                foreign.with_user(user).with_context(allowed_company_ids=foreign.ids).write({"phone": "010-00000000"})

            with self.assertRaises(AccessError):
                user.write({"sc_tenant_owner_company_authority": {"sources": []}})
            user.write({"company_ids": [Command.set((home | second).ids)]})
            self.assertEqual(user.sc_tenant_owner_company_authority["independent"], sorted((home | foreign).ids))
            user.write({"company_ids": [Command.link(second.id)]})
            self.assertEqual(user.sc_tenant_owner_company_authority["independent"], sorted((home | second | foreign).ids))
            extra_source = "fixture:second_tenant_owner"
            user._sc_replace_group_authority_source(extra_source, owner_group.ids)
            user._sc_update_tenant_owner_company_source(extra_source, tenant_key)
            user._sc_replace_group_authority_source(source, [])
            user._sc_update_tenant_owner_company_source(source, tenant_key, remove=True)
            self.assertEqual(set(user.company_ids.ids), set((home | second).ids))

            second.write({"active": False})
            self.assertEqual(native_probe("archived_second_default").env.companies.ids, home.ids)
            with self.assertRaises(AccessError):
                native_probe("archived_second", second.ids).env.company

            with self.assertRaisesRegex(UserError, "tenant owner registration rollback"), self.env.cr.savepoint():
                register(later)
                self.assertIn(later, user.company_ids)
                raise UserError("tenant owner registration rollback")
            self.assertNotIn(later, user.company_ids)
            registration_epoch = user.token_version
            register(later)
            self.assertEqual(set(native_probe("refreshed_while_second_archived").env.companies.ids), set((home | later).ids))
            self.assertFalse(_company_scoped_reviewers(user, second))
            with self.assertRaises(AccessError):
                native_probe("still_archived_second", second.ids).env.company

            second.write({"active": True})
            self.assertEqual(set(native_probe("reactivated_second_default").env.companies.ids), set((home | second | later).ids))
            self.assertEqual(native_probe("reactivated_second", second.ids).env.company, second)
            self.assertEqual(_company_scoped_reviewers(user, second), user)
            self.assertFalse(_company_scoped_reviewers(user, foreign))
            with self.assertRaises(AccessError):
                native_probe("foreign_after_reactivation", foreign.ids).env.company
            self.assertGreater(user.token_version, registration_epoch)
            print("TENANT_OWNER_NATIVE_COMPANY_REACTIVATION=PASS", flush=True)

            subscription.plan_id.write({"multi_company_enabled": False})
            self.assertEqual(native_probe("downgrade").env.companies.ids, home.ids)
            with self.assertRaises(AccessError):
                native_probe("downgraded_b", second.ids).env.company
            subscription.plan_id.write({"multi_company_enabled": True})
            self.assertEqual(set(native_probe("licensed").env.companies.ids), set((home | second | later).ids))
            today = fields.Date.context_today(self.env.user.with_context(tz="UTC"))
            subscription.end_date = today
            self.assertEqual(set(native_probe("same_day").env.companies.ids), set((home | second | later).ids))
            with patch.object(fields.Date, "context_today", return_value=today + timedelta(days=1)):
                self.assertEqual(native_probe("expired_no_context").env.companies.ids, home.ids)
                with self.assertRaises(AccessError):
                    native_probe("expired_b", second.ids).env.company
            subscription.end_date = False

            second_registration.write({"active": False})
            self.assertNotIn(second, user.company_ids)
            self.assertNotIn(second.id, native_probe("inactive_b")._sc_authorized_company_ids())
            self.assertNotIn(second.id, native_probe("inactive_b_default").env.companies.ids)
            self.assertFalse(_company_scoped_reviewers(user, second))
            home_asset = self.env["sc.office.asset"].create({
                "asset_code": "TENANT-OWNER-INACTIVE-COMPANY", "name": "Home suspension fixture",
                "company_id": home.id,
            }).with_user(user)
            home_registration.write({"active": False})
            self.assertEqual(native_probe("inactive_home")._sc_authorized_company_ids(), [])
            self.assertEqual(native_probe("inactive_home_default").env.companies.ids, [])
            self.assertEqual(native_probe("inactive_home_native_fallback").env.company.id, home.id)
            for mode in ("read", "write"):
                with self.assertRaises(AccessError):
                    home_asset.check_access_rule(mode)

            params.set_param("sc.tenant.bound_tenant_key", "tenant-owner-foreign-test")
            self.assertEqual(native_probe("mismatch")._sc_authorized_company_ids(), [])
            params.set_param("sc.tenant.bound_tenant_key", False)
            self.assertEqual(native_probe("unbound")._sc_authorized_company_ids(), [])
            params.set_param("sc.tenant.bound_tenant_key", tenant_key)
            home_registration.write({"active": True})
            second_registration.write({"active": True})

            projected_after_revoke = user._sc_company_ids_after_tenant_owner_change(
                ordinary_groups, tenant_key=tenant_key,
            )
            pre_revoke_epoch = user.token_version
            user._sc_replace_group_authority_source(extra_source, [])
            user._sc_update_tenant_owner_company_source(extra_source, tenant_key, remove=True)
            self.assertFalse(user.sc_tenant_owner_company_authority)
            self.assertIn(ordinary_group, user.groups_id)
            self.assertNotIn(owner_group, user.groups_id)
            self.assertGreater(user.token_version, pre_revoke_epoch)
            self.assertEqual(verified_sources(user.sc_group_authority_state)[project_source], set(ordinary_group.ids))
            self.assertEqual(set(user.company_ids.ids), set((home | second | foreign).ids))
            self.assertEqual(native_probe("revoked")._sc_authorized_company_ids(), projected_after_revoke)
            self.assertEqual(_company_scoped_reviewers(user, foreign), user)
            print("TENANT_OWNER_COMPANY_SCOPE=PASS", flush=True)
            fixture.rollback()

    def _assert_tenant_owner_office_configuration(self, user, home, second, foreign):
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        module = "smart_construction_core."
        inherited = self.env.ref(module + "group_sc_cap_tenant_owner_office_configuration")
        self.assertIn(inherited, user.groups_id)
        self.assertFalse(inherited.sc_assignable_user_permission)
        self.assertFalse(inherited.sc_business_capability_selectable)
        self.assertNotIn(self.env.ref(module + "group_sc_cap_config_admin"), user.groups_id)

        matrices, _ = ProductCapabilityContractFacts._matrix_rows()
        self.assertIsNotNone(matrices)
        entries = {row["menu_xmlid"]: row for row in matrices}
        subject = user.with_user(user).with_context(allowed_company_ids=(home | second).ids)
        menu_facts = MenuFactService(subject.env)
        office = self.env.ref(module + "group_sc_cap_office_admin")
        for name, model, group in (
            ("office_asset", "sc.office.asset", inherited),
            ("social_fund", "sc.hr.payroll.document", inherited),
            ("policy_document", "sc.document.admin.document", office),
        ):
            menu_xmlid = module + f"menu_sc_product_{name}_v1"
            row = entries[menu_xmlid]
            menu = self.env.ref(menu_xmlid)
            action = menu.action
            self.assertEqual(action, self.env.ref(row["action_xmlid"]))
            self.assertEqual(action.res_model, model)
            self.assertIn(group, menu.groups_id, menu_xmlid)
            self.assertIn(group, action.groups_id, row["action_xmlid"])
            for operation in ("read", "create", "write"):
                self.assertTrue(subject.env[model].check_access_rights(operation, raise_exception=False))
                self.assertTrue(menu_facts.entry_access(menu_xmlid=menu_xmlid, access_mode=operation)["allowed"])
            if name == "office_asset":
                self.assertTrue(subject.env[model].check_access_rights("unlink", raise_exception=False))

        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_menu_ids,
            published_route_authority,
        )
        from odoo.addons.smart_core.delivery.scene_shell_compiler import native_delegate_scene_key

        # An explicit menu binding must pass its own navigation boundary.
        # A native action's entitlement is checked separately.
        asset_entry = self.env.ref(module + "menu_sc_product_office_asset_v1")
        action = asset_entry.action
        ancestor = asset_entry.parent_id
        authority_before = published_route_authority(subject.env)
        self.assertIn(asset_entry.id, published_menu_ids(authority_before))

        def open_entry(actor, **overrides):
            result = UiContractV2Handler(
                env=actor.env,
                su_env=self.env,
                context={"allowed_company_ids": [home.id]},
                payload={"params": {
                    "op": "action_open", "render_profile": "readonly",
                    "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
                    "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                    "menu_id": asset_entry.id, "action_id": action.id,
                    "scene_key": native_delegate_scene_key(
                        menu_id=asset_entry.id, action_id=action.id,
                        menu_xmlid=asset_entry.get_external_id()[asset_entry.id],
                        action_xmlid=action.get_external_id()[action.id],
                    ),
                    **overrides,
                }},
            ).handle()
            return result

        actor = subject.with_context(allowed_company_ids=home.ids)
        self.assertTrue(open_entry(actor).ok)
        different_action = self.env.ref(module + "action_sc_product_social_fund_v1")
        for overrides in (
            {"action_id": different_action.id, "model": different_action.res_model},
            {"source_type": "scene_contract"},
        ):
            contract = open_entry(actor, **overrides)
            self.assertTrue(contract.ok, contract.error)
            target = contract.data["sceneEnvelope"]["nativeTarget"]
            self.assertEqual(
                (target["menuId"], target["actionId"], target["model"]),
                (asset_entry.id, action.id, action.res_model),
            )
            identity = contract.data["nativeActionContract"]["identity"]
            self.assertEqual((identity["actionId"], identity["model"]), (action.id, action.res_model))
            self.assertEqual(contract.data["pageInfo"]["model"], action.res_model)
        with self.env.cr.savepoint() as constrained:
            ancestor.write({"groups_id": [fields.Command.set([
                self.env.ref(module + "group_sc_cap_config_admin").id,
            ])]})
            native = MenuFactService(actor.env)
            self.assertTrue(native.entry_access(action_id=action.id)["allowed"])
            denial = native.entry_access(menu_id=asset_entry.id, action_id=action.id)
            self.assertFalse(denial["allowed"], denial)
            self.assertEqual(denial["reason_code"], "NATIVE_MENU_NOT_VISIBLE", denial)
            self.assertNotIn(asset_entry.id, published_menu_ids(published_route_authority(actor.env)))
            contract = open_entry(actor)
            self.assertFalse(contract.ok)
            self.assertEqual(contract.code, 403)
            constrained.rollback()
        print("PRODUCT_ENTRY_AUTHORITY_DIRECT_DENIAL=PASS", flush=True)

        scope_model = self.env["sc.hr.payroll.document"]
        for company in home | second | foreign:
            asset = self.env["sc.office.asset"].create({
                "asset_code": "TENANT-OWNER-OFFICE-AUTHORITY",
                "name": "Tenant owner asset fixture",
                "company_id": company.id,
            }).with_env(subject.env)
            contribution = scope_model.with_company(company).create({
                "name": "Tenant owner social fund fixture",
                "fact_type": "provident_fund_registration",
                "company_id": company.id,
                "requester_id": self.env.uid,
            }).with_env(subject.env)
            if company == foreign:
                for fact in (asset, contribution):
                    for operation in ("read", "write", "unlink"):
                        with self.assertRaises(AccessError):
                            fact.check_access_rule(operation)
                    old_name = fact.sudo().name
                    with self.assertRaises(AccessError), self.env.cr.savepoint():
                        fact.write({"name": "Must not be written outside the tenant"})
                    self.assertEqual(fact.sudo().name, old_name)
                continue
            for fact in (asset, contribution):
                fact.check_access_rule("read")
                self.assertTrue(fact.write({"name": "Tenant owner company readback"}))
            with self.assertRaises(AccessError):
                contribution.check_access_rule("unlink")
            company_actor = subject.with_context(allowed_company_ids=company.ids)
            created = company_actor.env["sc.office.asset"].create({
                "asset_code": "TENANT-OWNER-OFFICE-CREATE",
                "name": "Available asset created from owner authority",
            })
            self.assertEqual(created.company_id, company)
            self.assertTrue(created.unlink())
            created_social_fund = company_actor.env["sc.hr.payroll.document"].create({
                "name": "Tenant owner social fund creation",
                "fact_type": "provident_fund_registration",
                "company_id": company.id,
            })
            self.assertEqual(created_social_fund.company_id, company)
            self.assertEqual(created_social_fund.fact_type, "provident_fund_registration")

        action = self.env.ref(module + "action_sc_product_social_fund_v1")
        self.assertEqual(ast.literal_eval(action.domain), [
            ("fact_type", "in", [
                "social_person_registration", "social_registration", "provident_fund_registration",
            ]),
        ])
        print("TENANT_OWNER_OFFICE_CONFIGURATION=PASS", flush=True)

    def _assert_product_default_role_materialization(self):
        from ..services.product_default_roles import (
            _native_authority_digest,
            _native_authority_facts,
            is_install_reconcilable_authority,
            load_product_default_roles,
            resolve_product_default_groups,
        )

        catalog = load_product_default_roles(self.env)
        definitions = {
            role["role_code"]: role
            for role in catalog["roles"]
            if role.get("enterprise_role") is True
        }
        materialized = self.env["sc.business.role"].sudo().search([
            ("company_id", "=", self.env.company.id),
            ("source_kind", "=", "product_default"),
            ("code", "in", sorted(definitions)),
        ])
        self.assertEqual(
            set(materialized.mapped("code")),
            set(definitions),
        )
        for role in materialized:
            definition = definitions[role.code]
            self.assertTrue(role.current_version_id)
            self.assertEqual(
                role.current_version_id.state,
                "published",
            )
            snapshot = role.current_version_id.authority_snapshot
            self.assertEqual(
                set(snapshot["capability_group_xmlids"]),
                set(definition["capability_group_xmlids"]),
            )
            self.assertEqual(
                snapshot["business_capabilities"],
                definition["business_capabilities"],
            )
            for field_name in (
                "company_scope_mode",
                "operation_strategy_scope",
                "project_amount_access",
                "project_data_scope",
                "approval_handling",
                "prohibited_responsibilities",
            ):
                self.assertEqual(
                    snapshot[field_name],
                    definition[field_name],
                    f"{role.code}:{field_name}",
                )
            roots = resolve_product_default_groups(self.env, {
                "role_code": role.code,
                "group_xmlids": definition["identity_group_xmlids"] + definition["capability_group_xmlids"],
            })
            closure, graph, acl = _native_authority_facts(self.env, roots)
            self.assertEqual(snapshot["roots"], sorted(roots.ids), role.code)
            self.assertEqual(snapshot["graph"], graph, role.code)
            digest = _native_authority_digest(self.env, roots, closure, graph, acl)
            self.assertEqual(definition["native_authority_digest"], digest, role.code)
            if snapshot["acl"] == acl:
                self.assertEqual(snapshot["native_authority_digest"], digest, role.code)
            else:
                self.assertFalse(role.assignment_ids, role.code)
                self.assertTrue(is_install_reconcilable_authority(self.env, snapshot, {
                    "roots": sorted(roots.ids), "graph": graph, "acl": acl,
                }), role.code)

        office = definitions["office_admin"]
        self.assertEqual(
            set(office["business_capabilities"]),
            {"office.manage", "project.view"},
        )
        self.assertNotIn("公司资料存档", office["description"])
        return definitions, {role.code: role for role in materialized}

    def _assert_product_default_role_plan_delivery(self, manager_env, plan_entry, progress_entry, execute_native):
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        self.assertFalse(manager_env.su)
        project = self.env["project.project"].with_context(manager_env.context).create({
            "name": "Project planning responsibility", "company_id": manager_env.company.id,
            "user_id": manager_env.uid,
        })
        project = project.with_env(manager_env)
        ledger = self.env.ref("smart_construction_core.menu_sc_project_project")
        view = ledger.action.view_ids.filtered(lambda row: row.view_mode == "form").ensure_one().view_id
        self.assertEqual(view, self.env.ref("smart_construction_core.view_project_overview_form"))
        contract = ProductCapabilityContractFacts._contract_for(
            self, manager_env, ledger.action, ledger, "form", record_id=project.id, render_profile="edit",
        )
        self.assertTrue(contract["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]["write"])
        subview, = (
            node["fieldInfo"]["subview"] for node in ProductCapabilityContractFacts._contract_layout_nodes(contract)
            if node.get("type") == "field" and node.get("name") == "work_ids"
        )
        self.assertTrue(subview["policies"]["can_create"])
        columns = set(ProductCapabilityContractFacts._subview_field_names(subview))
        self.assertTrue({"name", "code", "level_type", "parent_id"} <= columns)
        self.assertNotIn("boq_amount_total", columns)
        self.assertFalse(project.work_ids)
        with Form(project, view=view.with_env(manager_env)) as form:
            with form.work_ids.new() as package:
                package.name = "Planning work package"
                package.code = "role-planning"
                package.level_type = "work_package"
        project.invalidate_recordset()
        wbs = project.work_ids.ensure_one()
        self.assertEqual(wbs.create_uid.id, manager_env.uid)
        self.assertEqual(wbs.plan_id.project_id, project)
        self.assertEqual(wbs.project_id, project)
        self.assertEqual(wbs.level_type, "work_package")
        with Form(project, view=view.with_env(manager_env)).work_ids.edit(0) as saved:
            self.assertEqual((saved.name, saved.code), ("Planning work package", "role-planning"))
        print("PROJECT_MANAGER_ACCEPTANCE=ledger_work_package_saved_reopened", flush=True)
        start = fields.Date.today()
        finish = fields.Date.add(start, days=14)
        node_values = {
            "name": "Initial work package", "owner_id": manager_env.uid, "wbs_id": wbs.id,
            "planned_start": start, "planned_finish": finish,
        }
        plan = manager_env["sc.plan"].create({
            "name": "Site construction plan", "project_id": project.id, "owner_id": manager_env.uid,
            "planned_start": start, "planned_finish": finish,
            "line_ids": [fields.Command.create(node_values)],
        })
        line = plan.line_ids.ensure_one()
        line.write({"name": "Complete work package"})
        draft, confirmed = execute_native(plan, plan_entry, "action_confirm", "confirmed")
        for form, state in ((draft, "draft"), (confirmed, "confirmed")):
            data = form["dataContract"]["mainData"]
            self.assertEqual((data["id"], data["state"]), (plan.id, state))
            policies, = (
                node["fieldInfo"]["subview"]["policies"]
                for node in ProductCapabilityContractFacts._contract_layout_nodes(form)
                if node.get("type") == "field" and node.get("name") == "line_ids"
            )
            self.assertIs(policies["can_create"], state == "draft")
            self.assertIs(policies["can_unlink"], state == "draft")
            if state == "confirmed":
                self.assertEqual(policies["reason_code"], "PLAN_NODE_BASELINE_LOCKED")
        line.invalidate_recordset()
        self.assertEqual(plan.project_id.id, project.id)
        self.assertEqual(plan.line_ids.ids, line.ids)
        self.assertEqual(line.wbs_id.id, wbs.id)
        self.assertEqual(line.name, "Complete work package")
        for record in (plan, line):
            self.assertEqual(record.owner_id.id, manager_env.uid)
            self.assertEqual((record.planned_start, record.planned_finish), (start, finish))
        print("PROJECT_MANAGER_ACCEPTANCE=plan_saved_confirmed_reopened", flush=True)

        with self.assertRaisesRegex(UserError, "只能在未提交审批的草稿计划中新增节点"), self.env.cr.savepoint():
            manager_env["sc.plan.line"].create({**node_values, "plan_id": plan.id})
        with self.assertRaisesRegex(UserError, "计划节点基准不可直接修改"), self.env.cr.savepoint():
            line.write({"name": "Changed baseline"})
        with self.assertRaisesRegex(UserError, "计划节点基准不可直接修改"), self.env.cr.savepoint():
            line.unlink()
        self.assertEqual(plan.line_ids.ids, line.ids)
        self.assertEqual(line.name, "Complete work package")
        print("PROJECT_MANAGER_ACCEPTANCE=confirmed_node_create_write_unlink_denied", flush=True)

        menu = self.env["ir.ui.menu"].browse(progress_entry["menu_id"])
        self.assertEqual(menu.action, self.env.ref("smart_construction_core.menu_sc_project_progress").action)
        matrix = ProductCapabilityContractFacts
        create_form = matrix._contract_for(
            self, manager_env, menu.action, menu, "form", render_profile="create",
        )
        matrix._assert_contract_record_identity(
            create_form, model="project.progress.entry", record_id=0, render_profile="create",
        )

        def check_rate(form, *, readonly):
            widget, = (
                widget for node in matrix._contract_layout_nodes(form)
                for widget in node.get("widgetList", [])
                if widget.get("fieldCode") == "progress_rate"
            )
            descriptor = widget["fieldDescriptor"]
            self.assertEqual((descriptor["fieldType"], descriptor["semanticType"]), ("float", "number"))
            self.assertIn("%", descriptor["label"])
            status, = (row for row in form["statusContract"]["widgetStatus"]
                       if row["widgetId"] == widget["widgetId"])
            self.assertTrue(status["visible"])
            self.assertIs(status["readonly"], readonly)

        check_rate(create_form, readonly=False)
        progress_view = manager_env.ref("smart_construction_core.view_project_progress_entry_form")
        progress_form = Form(manager_env["project.progress.entry"], view=progress_view)
        progress_form.project_id = project
        progress_form.wbs_id = wbs
        progress_form.qty_done = 2
        progress_form.progress_rate = 35
        progress = progress_form.save()
        progress.invalidate_recordset()
        self.assertEqual(progress.progress_rate, 35.0)
        saved, submitted = execute_native(progress, progress_entry, "action_submit_progress", "submitted")
        for form, state in ((saved, "draft"), (submitted, "submitted")):
            check_rate(form, readonly=state == "submitted")
            data = form["dataContract"]["mainData"]
            self.assertEqual((data["id"], data["state"], data["progress_rate"]), (progress.id, state, 35.0))
        self.assertEqual(progress.project_id, plan.project_id)
        self.assertEqual(progress.wbs_id, line.wbs_id)
        self.assertEqual((progress.qty_done, progress.progress_rate), (2.0, 35.0))
        self.assertEqual(progress.project_id.progress_rate_latest, 35.0)
        print("PROJECT_MANAGER_ACCEPTANCE=progress_rate_35_saved_submitted_reopened", flush=True)
        print("PROJECT_MANAGER_ACCEPTANCE=construction_plan_confirmed_progress_submitted_reopened", flush=True)

        progress_fields = ["progress_entry_count", "progress_rate_latest"]
        local_projects = self.env["project.project"].with_context(manager_env.context)
        another, empty = local_projects.create([
            {"name": name, "company_id": manager_env.company.id, "user_id": manager_env.uid}
            for name in ("Project with independent progress", "Project with no progress")
        ])
        another_wbs = self.env["construction.work.breakdown"].create({
            "name": "Independent work package", "code": "progress-rollup-second",
            "project_id": another.id, "level_type": "work_package",
        })
        entries = manager_env["project.progress.entry"]
        drafts = entries.create([
            {"project_id": another.id, "wbs_id": another_wbs.id, "qty_done": 1, "progress_rate": amount}
            for amount in (12, 58)
        ])

        foreign_company = self.env["res.company"].create({"name": "Foreign progress rollup"})
        foreign = self.env["project.project"].with_company(foreign_company).create({
            "name": "Cross-company progress", "company_id": foreign_company.id,
        })
        foreign_wbs = self.env["construction.work.breakdown"].with_company(foreign_company).create({
            "name": "Foreign work package", "code": "progress-rollup-foreign",
            "project_id": foreign.id, "level_type": "work_package",
        })
        foreign_entry = self.env["project.progress.entry"].with_company(foreign_company).create({
            "project_id": foreign.id, "wbs_id": foreign_wbs.id, "qty_done": 1, "progress_rate": 99,
        })
        self.assertFalse(entries.search([("id", "=", foreign_entry.id)]))
        projects = manager_env["project.project"].search([
            ("id", "in", (project | another | empty | foreign).ids),
        ])
        self.assertEqual({row["id"]: tuple(row[field] for field in progress_fields)
                          for row in projects.read(progress_fields)}, {
            project.id: (1, progress.progress_rate),
            another.id: (2, 58),
            empty.id: (0, 0),
        })
        print("PROGRESS_ENTRY_COUNT=ordinary_projects_one_multiple_empty_cross_company", flush=True)

        # Both sites and both packages are usable by this manager. A picker
        # domain alone cannot protect the pairing on create or single-field edits.
        draft = drafts[0]
        draft.write({"qty_done": 2})
        self.assertEqual((draft.project_id.id, draft.wbs_id.id, draft.qty_done), (another.id, another_wbs.id, 2))
        self.assertEqual(draft.project_id.company_id, project.company_id)
        mismatches = []
        for op, vals in (
            ("create", {"project_id": another.id, "wbs_id": wbs.id, "qty_done": 2, "progress_rate": 35}),
            ("write_package", {"wbs_id": wbs.id}),
            ("write_project", {"project_id": project.id}),
        ):
            with self.env.cr.savepoint() as attempt:
                try:
                    with self.env.cr.savepoint():
                        if op == "create":
                            record = entries.create(vals)
                        else:
                            draft.write(vals)
                            record = draft
                except ValidationError:
                    continue
                record.invalidate_recordset()
                mismatches.append((op, record.id, record.project_id.id, record.wbs_id.id, record.wbs_id.project_id.id))
                attempt.rollback()
        self.assertFalse(mismatches, f"PM {manager_env.uid} accepted cross-project progress: {mismatches}")
        print("PROGRESS_WORK_PACKAGE=matching_project_on_create_and_edit", flush=True)

        with self.env.cr.savepoint() as fixture:
            self._assert_product_default_role_progress_api(entries, project, wbs, menu.action, progress_view.id)
            fixture.rollback()

    def _assert_product_default_role_progress_api(self, progress_model, project, wbs, action, view_id):
        from odoo.addons.smart_core.core.record_write_version import TOKEN_FIELD
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        self.assertFalse(progress_model.env.su)
        for source in (project, wbs):
            self.assertEqual(progress_model.env[source._name].search([("id", "=", source.id)]).ids, source.ids)
        api = ApiDataHandler(progress_model.env)
        values = {"project_id": project.id, "wbs_id": wbs.id, "qty_done": 2, "progress_rate": 35}
        self._assert_native_draft_creation(progress_model, values, "submitted")
        request = {"op": "create", "model": progress_model._name}
        for state, rejection in (
            ("draft", "PROGRESS_GUARD_DIRECT_STATE_WRITE"),
            ("submitted", "必须从草稿开始"),
        ):
            refused = api.handle(params={**request, "vals": {**values, "state": state}})
            self.assertIn(rejection, refused["error"]["message"])
        reply = api.handle(params={**request, "vals": values})
        self.assertIsInstance(reply, tuple, reply)
        data, _meta = reply
        progress = progress_model.search([("id", "=", data["id"])])
        self.assertEqual((progress.state, progress.qty_done, progress.progress_rate), ("draft", 2, 35))
        self.assertEqual(progress.wbs_id.id, wbs.id)

        def buttons():
            view = ProductCapabilityContractFacts._native_view(
                progress.env, action, "form", record_id=progress.id,
            )
            self.assertEqual(view.id, view_id)
            return {
                row["name"] for row in ProductCapabilityContractFacts._native_buttons(
                    view, actor=progress.env, record=progress,
                )
            }

        self.assertEqual(buttons(), {"action_submit_progress"})
        record_request = {"model": progress._name, "ids": progress.ids}
        found, _meta = api.handle(params={
            **record_request, "op": "read", "fields": ["state", TOKEN_FIELD],
        })
        self.assertEqual(found["records"][0]["state"], "draft")
        for state in ("draft", "submitted"):
            refused = api.handle(params={
                **record_request, "op": "write", "vals": {"state": state},
                "if_match": found["records"][0][TOKEN_FIELD], "return_fields": ["state"],
            })
            self.assertIn("PROGRESS_GUARD_DIRECT_STATE_WRITE", refused["error"]["message"])
        progress.action_submit_progress()
        self.assertEqual(progress.state, "submitted")
        self.assertFalse(progress._sc_can_save_form())
        self.assertEqual(buttons(), set())
        print("PROGRESS_DRAFT_CREATION=ordinary_api_default_and_transition_guards_verified", flush=True)

    def _assert_employee_role_equipment_duty_delivery(self, company, Roles, Users, execute_native):
        from odoo.addons.smart_core.core.native_relation_context import load_relation_view, relation_fields
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_menu_ids,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import ScenarioActivationSetHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        activation = ScenarioActivationSetHandler(Roles.env)
        scene = "resource.equipment"
        menu = self.env.ref("smart_construction_core.menu_sc_equipment_request")
        menu_xmlid = menu.get_external_id()[menu.id]

        def enable_entry(enabled):
            result = activation.run(payload={
                "intent": "scenario.activation.set",
                "params": {
                    "company_id": company.id, "scene_key": scene, "enablement_scope": "business.menu.v1",
                    "menu_xmlid": menu_xmlid, "enabled": enabled,
                },
            })
            self.assertTrue(result["ok"], result)

        result = activation.run(payload={
            "intent": "scenario.activation.set",
            "params": {"company_id": company.id, "scene_key": scene, "enablement_scope": "business.v1", "enabled": True},
        })
        self.assertTrue(result["ok"], result)
        enable_entry(True)
        group = self.env.ref("smart_construction_core.group_sc_cap_equipment_user")
        role = Roles.create({
            "name": "Equipment entry worker", "code": "equipment_entry_worker",
            "company_id": company.id, "initial_capability_group_ids": [fields.Command.set(group.ids)],
            "draft_company_scope_mode": "role_company", "draft_operation_strategy_scope": "direct",
        })
        principal = Users.create({
            "name": "Equipment duty operator", "login": "equipment-duty-operator",
            "company_id": company.id, "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(role.ids)],
        })
        assignment = role.assignment_ids.filtered(lambda row: row.user_id == principal).ensure_one()
        self.assertEqual(assignment.state, "active")
        self.assertEqual(assignment.version_id, role.current_version_id)
        actor = self.env(user=principal.id, context={"allowed_company_ids": company.ids}, su=False)
        self.assertFalse(actor.user.has_group("smart_construction_core.group_sc_cap_material_user"))
        plan_menu = self.env.ref("smart_construction_core.menu_sc_equipment_plan")
        primary_actions = {row["menu_id"]: row for row in published_route_authority(actor)["primary_actions"]}
        self.assertTrue({plan_menu.id, menu.id} <= primary_actions.keys(), sorted(primary_actions))
        native_menus = MenuFactService(actor)
        for delivered in (plan_menu, menu):
            self.assertTrue(native_menus.entry_access(menu_id=delivered.id)["allowed"])
        settlement = self.env.ref("smart_construction_core.menu_sc_equipment_settlement")
        self.assertTrue(native_menus.entry_access(menu_id=settlement.id)["allowed"])
        self.assertNotIn(settlement.id, published_menu_ids(published_route_authority(actor)))
        shift = self.env.ref("smart_construction_core.menu_sc_product_equipment_shift_v1")
        self.assertEqual(native_menus.entry_access(menu_id=shift.id)["reason_code"], "NATIVE_MENU_NOT_VISIBLE")

        project = self.env["project.project"].with_company(company).create({
            "name": "Equipment duty project", "company_id": company.id,
            "operation_strategy": "direct", "user_id": principal.id,
        })
        self.assertEqual(actor["project.project"].search([("id", "=", project.id)]).ids, project.ids)
        plan = actor["sc.equipment.plan"].create({
            "project_id": project.id,
            "line_ids": [fields.Command.create({"equipment_name": "挖掘机", "planned_qty": 2})],
        })
        execute_native(plan, primary_actions[plan_menu.id], "action_submit", "approved")

        new_form = ProductCapabilityContractFacts._contract_for(self, actor, menu.action, menu, "form", render_profile="edit")
        self.assertEqual(new_form["pageInfo"]["model"], menu.action.res_model)
        request_model = actor[menu.action.res_model]
        view_id, = [view_id for view_id, kind in menu.action.views if kind == "form"]
        view_id = view_id or request_model.get_view(view_type="form")["id"]
        locator, = [path for path, field in relation_fields(load_relation_view(request_model, view_id)) if field.get("name") == "plan_id"]
        api = ApiDataHandler(actor)
        candidates, _ = api.handle(params={
            "op": "list", "model": plan._name, "fields": ["id", "state"],
            "domain": [("project_id", "=", project.id), ("state", "=", "approved")],
            "relation_context": {"model": request_model._name, "view_id": view_id, "field": "plan_id",
                                 "locator": locator, "record_id": 0},
        })
        self.assertEqual([row["id"] for row in candidates["records"]], plan.ids)
        result = api.handle(params={
            "op": "create", "model": request_model._name,
            "vals": {
                "project_id": project.id, "plan_id": plan.id, "usage_location": "楼栋一",
                "line_ids": [[0, 0, {"equipment_name": "挖掘机", "requested_qty": 2}]],
            },
        })
        self.assertIsInstance(result, tuple, result)
        saved, _ = result
        request = request_model.browse(saved["id"])
        _form, reopened = execute_native(request, primary_actions[menu.id], "action_submit", "approved")
        self.assertEqual(reopened["dataContract"]["mainData"]["usage_location"], "楼栋一")
        self.assertEqual((request.project_id.id, request.plan_id.id, request.quantity_total), (project.id, plan.id, 2))

        foreign_project = self.env["project.project"].create({
            "name": "Equipment scope negative", "company_id": self.env.company.id,
            "operation_strategy": "direct", "user_id": principal.id,
        })
        self.assertNotEqual(foreign_project.company_id, company)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            request_model.create({"project_id": foreign_project.id})
        self.assertFalse(request_model.search_count([("project_id", "=", foreign_project.id)]))
        self.assertNotIn(self.env.ref("smart_construction_core.menu_project_material_plan").id, primary_actions)
        self.assertNotIn(self.env.ref("smart_construction_core.menu_sc_product_equipment_shift_v1").id, primary_actions)

        enable_entry(False)
        self.assertNotIn(menu.id, published_menu_ids(published_route_authority(actor)))
        enable_entry(True)
        self.assertIn(menu.id, published_menu_ids(published_route_authority(actor)))
        assignment.action_revoke()
        self.assertFalse({plan_menu.id, menu.id} & published_menu_ids(published_route_authority(actor)))
        with self.assertRaises(AccessError):
            request.read(["plan_id"])
        print("EQUIPMENT_DUTY_ACCEPTANCE=approved_plan_selected_application_saved_submitted_reopened_scoped_disabled_revoked", flush=True)

    def _assert_employee_role_warehouse_entry(self, actor_env, allowed):
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import scene_native_target_admitted
        from odoo.addons.smart_core.delivery.runtime_route_authority import published_route_authority
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        key = "smart_construction_core.menu_sc_warehouse_settings"
        menu = self.env.ref(key)
        action = self.env.ref("stock.action_warehouse_form")
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, "stock.warehouse")
        self.assertEqual(menu.parent_id, self.env.ref("smart_construction_core.menu_sc_warehouse_management_group"))
        self.assertEqual(menu.parent_id.groups_id, self.env.ref("stock.group_stock_manager"))
        self.assertEqual(menu.groups_id, action.groups_id)
        self.assertFalse(action.groups_id)
        self.assertFalse(actor_env.su)
        self.assertEqual(actor_env.user.has_group("stock.group_stock_manager"), allowed)
        for operation in ("create", "write"):
            self.assertEqual(actor_env[action.res_model].check_access_rights(
                operation, raise_exception=False), allowed)
        service = MenuFactService(actor_env)
        navigation = service.export_navigation_menu_facts().flat
        self.assertEqual(menu.id in {row["menu_id"] for row in navigation}, allowed)
        access = service.entry_access(menu_id=menu.id, action_id=action.id, access_mode="read")
        self.assertEqual(access["allowed"], allowed, access)
        if not allowed:
            self.assertEqual(access["reason_code"], "NATIVE_MENU_NOT_VISIBLE")
        create = service.entry_access(action_id=action.id, access_mode="create")
        self.assertEqual(create["allowed"], allowed, create)
        authority = published_route_authority(actor_env)
        self.assertEqual(scene_native_target_admitted(
            authority, actor_env.company.id, menu.id, action.id,
        ), allowed)
        rows = [row for row in authority["primary_actions"]
                if row.get("menu_xmlid") == key or row.get("action_id") == action.id]
        self.assertEqual([row["menu_xmlid"] for row in rows], [key] if allowed else [])
        if allowed:
            form = ProductCapabilityContractFacts._contract_for(
                self, actor_env, action, menu, "form", render_profile="create",
            )
            self.assertTrue(form["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]["create"])

    def _assert_employee_role_material_plan_entry(self, actor_env, menu, contract):
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        tree = self.env.ref("smart_construction_core.view_project_material_plan_user_confirmed_tree")
        form = self.env.ref("smart_construction_core.view_project_material_plan_form")
        self.assertEqual(menu.action.views, [(tree.id, "tree"), (form.id, "form")])
        arch = tree._get_combined_arch()
        self.assertEqual(arch.xpath("field/@name"), [
            "state", "name", "date_plan", "material_name_summary", "material_spec_summary",
            "material_uom_summary", "total_plan_qty", "line_note_summary", "attachment_ids",
            "project_id", "create_uid", "create_date",
        ])
        self.assertEqual(arch.get("default_order"), "date_plan desc, id desc")
        self.assertIsNone(arch.get("create"))
        self.assertEqual((arch.get("edit"), arch.get("delete")), ("false", "false"))

        plan_model = menu.action.res_model
        flags = contract["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]
        self.assertTrue(flags["read"] and flags["create"])
        self.assertFalse(flags["write"] or flags["unlink"])
        create, = (
            rule for rule in contract["actionContract"]["actionRuleList"]
            if rule["actionKey"] == "list.create"
        )
        self.assertTrue(create["allowed"] and create["authorizationAllowed"], create)
        self.assertEqual(create["target"], {"type": "record_create", "model": plan_model})
        create_form = ProductCapabilityContractFacts._contract_for(
            self, actor_env, menu.action, menu, "form", render_profile="create",
        )
        ProductCapabilityContractFacts._assert_contract_record_identity(
            create_form, model=plan_model, record_id=0, render_profile="create",
        )
        form_flags = create_form["statusContract"]["globalStatus"]["effectiveRecordCapabilities"]
        self.assertTrue(form_flags["create"])

    def _assert_product_default_role_account_conflict(self, users, role, values):
        """Fail the real create savepoint at flush, then explicitly resubmit once."""
        from psycopg2.errors import SerializationFailure
        from odoo.addons.smart_core.core.http_result_policy import result_http_status
        from odoo.addons.smart_core.core.native_operation_proxy import NativeOperationProxy
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        env = users.env
        self.assertFalse(env.su)
        self.assertTrue(env.user.has_group("smart_construction_core.group_sc_cap_business_config_admin"))
        accounts = users.with_context(active_test=False)
        login_domain = [("login", "=", values["login"])]
        self.assertFalse(accounts.search(login_domain))
        attempted = []
        sqlstates = []

        def submit():
            return ApiDataHandler(env).run(payload={
                "intent": "api.data",
                "params": {"model": "res.users", "op": "create", "vals": deepcopy(values)},
            })

        def grant_rows(user):
            assignment = env["sc.user.role.assignment"].search([
                ("user_id", "=", user.id), ("role_id", "=", role.id),
            ]).ensure_one()
            self.assertEqual(assignment.state, "active")
            batch = env["sc.business.role.change"].search([
                ("assignment_ids", "in", assignment.ids), ("operation", "=", "grant"),
            ]).ensure_one()
            event = env["sc.business.role.event"].search([
                ("assignment_id", "=", assignment.id), ("action", "=", "activate"),
            ]).ensure_one()
            return user, assignment, batch, event

        def conflict_on_flush():
            # PostgreSQL supplies both the driver exception and its SQLSTATE.
            try:
                env.cr.execute(
                    "DO $$ BEGIN RAISE SQLSTATE '40001' USING MESSAGE = 'account fixture'; END; $$",
                    log_exceptions=False,
                )
            except SerializationFailure as error:
                sqlstates.append(error.pgcode)
                raise

        original = NativeOperationProxy.create

        def create_then_conflict(proxy, model, vals, **kwargs):
            result = original(proxy, model, vals, **kwargs)
            if model._name == "res.users" and vals.get("login") == values["login"]:
                self.assertFalse(model.env.su)
                self.assertIs(model.env.cr, env.cr)
                attempted.append(grant_rows(result))
                env.cr.precommit.add(conflict_on_flush)
            return result

        with patch.object(NativeOperationProxy, "create", create_then_conflict):
            rejected = submit()
        self.assertEqual(sqlstates, ["40001"])
        self.assertEqual(len(attempted), 1)
        self.assertIs(rejected["ok"], False)
        self.assertEqual(result_http_status(rejected), 409, rejected)
        self.assertEqual(rejected["error"]["code"], "CONFLICT")
        self.assertEqual(rejected["error"]["reason_code"], "CONFLICT")
        self.assertNotIn("account fixture", rejected["error"]["message"])
        self.assertIs(rejected["error"]["retryable"], True)
        # Check the same transaction before any test teardown or explicit rollback.
        self.assertFalse(accounts.search(login_domain))
        for row in attempted[0]:
            self.assertFalse(row.exists(), row._name)

        accepted = submit()
        self.assertIsInstance(accepted, tuple, accepted)
        account = accounts.search(login_domain).ensure_one()
        self.assertEqual(accepted[0]["id"], account.id)
        grant_rows(account)
        print("DEFAULT_ROLE_ACCOUNT_CONFLICT=40001 rollback=verified resubmitted=1", flush=True)
        return users.browse(account.id)

    def _assert_default_role_issuance_and_business_delivery(self):
        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
            EditionReleaseSnapshotService,
        )
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            published_menu_ids,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import ScenarioActivationSetHandler
        from ..core_extension import smart_core_identity_profile
        from ..services.scenario_surface_projection import load_published_runtime_surface
        from .business_case import BusinessTransactionCase
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        self.env["ir.config_parameter"].sudo().set_param(
            "smart_core.platform_release_db", self.env.cr.dbname,
        )
        self._install_scope_snapshot_fixture(
            EditionReleaseSnapshotService(self.env), check_full_release=False,
        )
        surface = load_published_runtime_surface(self.env)
        self.assertTrue({"supply.procurement", "supply.inventory"} <= {
            scene["key"] for scene in surface["scenarios"] if scene["active"]
        })
        company = self.env["res.company"].create({"name": "Material duty product fact"})
        BusinessTransactionCase.register_business_company(company, tenant_key="material-duty-facts")
        company_context = {"allowed_company_ids": company.ids, "company_id": company.id}
        internal = self.env.ref("base.group_user")
        admin_group = self.env.ref("smart_construction_core.group_sc_cap_business_config_admin")
        admin = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Material configuration admin",
            "login": "material-duty-config",
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "groups_id": [fields.Command.set((internal | admin_group).ids)],
        })
        Roles = self.env["sc.business.role"].with_user(admin).with_context(**company_context)
        for scene in ("supply.procurement", "supply.inventory", "project.planning", "project.delivery_record"):
            result = ScenarioActivationSetHandler(Roles.env).run(payload={
                "intent": "scenario.activation.set",
                "params": {
                    "company_id": company.id, "scene_key": scene,
                    "enablement_scope": "business.v1", "enabled": True,
                },
            })
            self.assertTrue(result["ok"], result)
        material = self.env.ref("smart_construction_core.group_sc_cap_material_user")
        custom_role = Roles.create({
            "name": "Material entry worker",
            "code": "material_entry_worker",
            "company_id": company.id,
            "initial_capability_group_ids": [fields.Command.set(material.ids)],
        })
        Users = self.env["res.users"].with_user(admin).with_context(
            **company_context,
            sc_runtime_user_management=True,
            sc_default_initial_password="material-duty-fixture-password",
        )

        def execute_native(record, entry, method, expected_state):
            menu = self.env["ir.ui.menu"].browse(entry["menu_id"])
            matrix = ProductCapabilityContractFacts
            form = matrix._contract_for(
                self, record.env, menu.action, menu, "form", record_id=record.id, render_profile="edit",
            )
            button, = (
                button for button in matrix._contract_buttons(form)
                if button["name"] == method and button["type"] == "object"
            )
            rule = button["rule"]
            self.assertTrue(rule["allowed"] and rule["enabled"], rule)
            response = ExecuteButtonHandler(
                env=record.env, su_env=self.env, context=company_context,
                payload={
                    "meta": {"action_id": menu.action.id, "menu_id": menu.id, "scene_key": entry["scene_key"]},
                    "params": {
                        "model": record._name, "res_id": record.id,
                        "button": {
                            "type": "object", "name": method,
                            "action_id": rule["actionId"], "backend_identity": rule["backendIdentity"],
                            "source_widget_id": rule["sourceWidgetId"], "source_channel": rule["sourceChannel"],
                        },
                    },
                },
            ).handle()
            self.assertTrue(response["ok"], response.get("error"))
            record.invalidate_recordset()
            self.assertEqual(record.state, expected_state)
            reopened = matrix._contract_for(self, record.env, menu.action, menu, "form", record_id=record.id)
            self.assertEqual(reopened["dataContract"]["mainData"]["id"], record.id)
            return form, reopened

        default_codes = ("material_user", "material_manager", "pm", "finance_user")
        Roles.import_product_default_roles(company_ids=company.ids, role_codes=default_codes)
        defaults = {
            role.code: role for role in Roles.search([
                ("company_id", "=", company.id), ("code", "in", default_codes),
            ])
        }
        self.assertEqual(set(defaults), set(default_codes))
        warehouse_manager = Users.create({
            "name": "Warehouse settings manager", "login": "warehouse-settings-manager",
            "company_id": company.id, "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(defaults["material_manager"].ids)],
        })
        self._assert_employee_role_warehouse_entry(
            self.env(user=warehouse_manager.id, context=company_context, su=False), True,
        )
        self._assert_employee_role_warehouse_entry(Roles.env, False)
        menus = {
            "smart_construction_core.menu_project_material_plan": "project.material.plan",
            "smart_construction_core.menu_sc_material_acceptance": "sc.material.acceptance",
            "smart_construction_core.menu_sc_material_inbound": "sc.material.inbound",
            "smart_construction_core.menu_sc_material_outbound": "sc.material.outbound",
        }
        plan_menu_xmlid = "smart_construction_core.menu_project_material_plan"
        plan_menu = self.env.ref(plan_menu_xmlid)
        plan_model = plan_menu.action.res_model
        self.assertEqual(plan_model, "project.material.plan")
        for case_name, role in (("default", defaults["material_user"]), ("custom", custom_role)):
            principal = Users.create({
                "name": "Material duty " + case_name,
                "login": "material-duty-" + case_name,
                "company_id": company.id,
                "company_ids": [fields.Command.set(company.ids)],
                "sc_business_role_selection_ids": [fields.Command.set(role.ids)],
            })
            actor_env = self.env(user=principal.id, context=company_context, su=False)
            assignment = self.env["sc.user.role.assignment"].with_user(admin).with_context(**company_context).search([
                ("role_id", "=", role.id), ("user_id", "=", principal.id),
            ]).ensure_one()
            self.assertEqual(assignment.state, "active")
            self.assertEqual(assignment.version_id, role.current_version_id)
            self._assert_employee_role_warehouse_entry(actor_env, False)
            delivered = set(smart_core_identity_profile(actor_env)["principal_primary_menu_xmlids"])
            self.assertTrue(set(menus) <= delivered, (case_name, delivered))
            self.assertNotIn("smart_construction_core.menu_sc_material_catalog", delivered)
            self.assertNotIn("smart_construction_core.menu_sc_purchase_order", delivered)
            if case_name == "custom":
                self.assertFalse(principal.has_group("smart_construction_core.group_sc_cap_project_read"))
                intake_parent = self.env.ref("smart_construction_core.menu_sc_material_center")
                self.assertIn(self.env.ref("smart_construction_core.group_sc_cap_material_read"),
                              intake_parent.groups_id)
                authority = published_route_authority(actor_env)
                primary = {row.get("menu_xmlid"): row for row in authority["primary_actions"]}
                self.assertTrue(set(menus) <= set(primary), sorted(key for key in primary if key))
                project = self.env["project.project"].with_context(**company_context).create({
                    "name": "Material duty project", "company_id": company.id, "user_id": principal.id,
                })
                unit = self.env.ref("uom.product_uom_unit")
                self.assertFalse(self.env["sc.material.catalog"].search_count([("project_id", "=", project.id)]))
                for xmlid, model in menus.items():
                    menu = self.env.ref(xmlid)
                    contract = ProductCapabilityContractFacts._contract_for(
                        self, actor_env, menu.action, menu, "tree",
                    )
                    self.assertEqual(contract["pageInfo"]["model"], model)
                    values = {"name": "Material duty " + model, "project_id": project.id}
                    if model == plan_model:
                        self._assert_employee_role_material_plan_entry(actor_env, menu, contract)
                        demand_date = fields.Date.add(fields.Date.context_today(actor_env.user), days=7)
                        values.update(date_plan=fields.Date.to_string(demand_date), line_ids=[
                            fields.Command.create({
                                "material_name": "现场首次材料需求", "spec": "DN20",
                                "quantity": 3, "uom_id": unit.id,
                            }),
                        ])
                        result = ApiDataHandler(actor_env).handle(params={
                            "op": "create", "model": plan_model, "vals": values,
                        })
                        self.assertIsInstance(result, tuple, result)
                        record = actor_env[model].browse(result[0]["id"])
                    else:
                        record = actor_env[model].create(values)
                    self.assertEqual(record.read(["state", "project_id"])[0]["state"], "draft")
                    self.assertEqual(record.project_id.id, project.id)
                    if model == plan_model:
                        execute_native(record, primary[xmlid], "action_submit", "approved")
                        self.assertFalse(record.line_ids.material_catalog_id)
                        self.assertFalse(record.line_ids.product_id)
                        self.assertEqual((record.line_ids.material_name, record.line_ids.spec), ("现场首次材料需求", "DN20"))
                        self.assertEqual((record.total_plan_qty, record.line_ids.uom_id, record.date_plan), (3.0, unit, demand_date))
                        self.assertEqual(record.submitted_by.id, principal.id)
                        print("MATERIAL_ROLE_ACCEPTANCE=plan_saved_submitted_reopened", flush=True)
                        print("MATERIAL_PLAN_ENTRY_ACCEPTANCE=v2_create_saved_submitted_reopened_without_catalog", flush=True)
            assignment.action_revoke()
            self.assertEqual(assignment.state, "revoked")
            self.assertFalse(set(menus) & set(smart_core_identity_profile(actor_env)["principal_primary_menu_xmlids"]))
            if case_name == "custom":
                revoked_ids = {self.env.ref(xmlid).id for xmlid in menus}
                self.assertFalse(revoked_ids & published_menu_ids(published_route_authority(actor_env)))

        material_reader = self.env.ref("smart_construction_core.group_sc_cap_material_read")
        readonly_role = Roles.create({
            "name": "Material entry reader",
            "code": "material_entry_reader",
            "company_id": company.id,
            "initial_capability_group_ids": [fields.Command.set(material_reader.ids)],
        })
        reader = Users.create({
            "name": "Material entry reader",
            "login": "material-entry-reader",
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(readonly_role.ids)],
        })
        reader_env = self.env(user=reader.id, context=company_context, su=False)
        self.assertTrue(reader_env[plan_model].check_access_rights("read", raise_exception=False))
        self.assertFalse(reader_env[plan_model].check_access_rights("create", raise_exception=False))
        self.assertNotIn(plan_menu.id, published_menu_ids(published_route_authority(reader_env)))
        denied = ApiDataHandler(reader_env).handle(params={
            "op": "create", "model": plan_model, "vals": {"project_id": project.id},
        })
        self.assertEqual(denied["error"]["code"], 403, denied)
        print("MATERIAL_PLAN_ENTRY_ACCEPTANCE=read_only_role_has_no_entry_or_create", flush=True)

        self._assert_employee_role_equipment_duty_delivery(company, Roles, Users, execute_native)

        finance_role = defaults["finance_user"]
        finance = Users.create({
            "name": "Finance default role fixture",
            "login": "material-duty-default-finance",
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(finance_role.ids)],
        })
        finance_grant = finance_role.assignment_ids.filtered(lambda row: row.user_id == finance).ensure_one()
        self.assertEqual(finance_grant.state, "active")
        self.assertEqual(finance_grant.version_id, finance_role.current_version_id)
        self.assertTrue(finance.has_group("smart_construction_core.group_sc_cap_finance_user"))
        manager_role = defaults["pm"]
        manager = self._assert_product_default_role_account_conflict(Users, manager_role, {
            "name": "Project manager default role fixture",
            "login": "material-duty-default-project-manager",
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(manager_role.ids)],
        })
        assignment = manager_role.assignment_ids.filtered(lambda row: row.user_id == manager).ensure_one()
        self.assertEqual(assignment.state, "active")
        previous = manager_role.current_version_id
        self.assertEqual(assignment.version_id, previous)
        original_groups = manager.groups_id
        original_sources = deepcopy(manager.sudo().sc_group_authority_state["sources"])
        self.assertTrue(manager.has_group("smart_construction_core.group_sc_role_project_manager"))
        self.assertTrue(previous._grant_roots())
        print("DEFAULT_ROLE_ACCEPTANCE=finance_material_and_project_manager_assignment", flush=True)

        manager_env = self.env(user=manager.id, context=company_context, su=False)
        plan_menu = "smart_construction_core.menu_sc_plan"
        progress_menu = "smart_construction_core.menu_sc_construction_progress"
        primary = {row.get("menu_xmlid"): row for row in
                   published_route_authority(manager_env)["primary_actions"]}
        self.assertIn("smart_construction_core.menu_sc_project_project", primary)
        self.assertIn(plan_menu, primary)
        self.assertIn(progress_menu, primary)
        self.assertTrue(manager.has_group("smart_construction_core.group_sc_cap_cost_user"))
        self.assertTrue(manager_env["sc.plan"].check_access_rights("create", raise_exception=False))
        self.assertTrue(manager_env["project.progress.entry"].check_access_rights("create", raise_exception=False))
        self._assert_product_default_role_plan_delivery(
            manager_env, primary[plan_menu], primary[progress_menu], execute_native,
        )

        # A group without ACLs represents a changed native graph in this
        # disposable transaction. Existing personnel must keep their version.
        role_group = self.env.ref("smart_construction_core.group_sc_role_project_manager")
        witness = self.env["res.groups"].create({"name": "Product fact project manager graph witness"})
        role_group.write({"implied_ids": [fields.Command.link(witness.id)]})
        with self.assertRaisesRegex(ValidationError, "继承图.*恢复产品默认权限"), self.env.cr.savepoint():
            Users.create({
                "name": "Project manager blocked fixture",
                "login": "material-duty-project-manager-blocked",
                "company_id": company.id,
                "company_ids": [fields.Command.set(company.ids)],
                "sc_business_role_selection_ids": [fields.Command.set(manager_role.ids)],
            })
        self.assertFalse(self.env["res.users"].sudo().search_count([
            ("login", "=", "material-duty-project-manager-blocked"),
        ]))
        self.assertEqual(manager_role.current_version_id, previous)
        form, _view = Roles._get_view(
            self.env.ref("smart_construction_core.view_business_role_form").id, "form",
        )
        self.assertEqual(len(form.xpath("//button[@name='action_reset_product_default']")), 1)
        manager_role.action_reset_product_default()
        self.assertNotEqual(manager_role.current_version_id, previous)
        self.assertEqual(assignment.version_id, previous)
        self.assertEqual(assignment.state, "active")
        self.assertEqual(manager.groups_id - witness, original_groups)
        self.assertIn(role_group.id, manager_role.current_version_id._grant_roots())

        new_manager = Users.create({
            "name": "Recovered project manager fixture",
            "login": "material-duty-project-manager-blocked",
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "sc_business_role_selection_ids": [fields.Command.set(manager_role.ids)],
        })
        fresh = manager_role.assignment_ids.filtered(lambda row: row.user_id == new_manager).ensure_one()
        self.assertEqual(fresh.state, "active")
        self.assertEqual(fresh.version_id, manager_role.current_version_id)
        print("DEFAULT_ROLE_RECOVERY=new_user_assigned_current_version", flush=True)

        action = manager_role.action_update_assigned_users()
        batch = Roles.env[action["res_model"]].browse(action["res_id"]).ensure_one()
        self.assertEqual(batch.assignment_ids, assignment)
        with self.assertRaisesRegex(ValidationError, "继承图"), self.env.cr.savepoint():
            batch.action_preview()
        self.assertEqual(batch.state, "draft")
        self.assertEqual(assignment.version_id, previous)
        self.assertEqual(assignment.state, "active")
        self.assertEqual(manager.sudo().sc_group_authority_state["sources"], original_sources)
        print("DEFAULT_ROLE_RECOVERY=historical_preview_blocked_original_grant_retained", flush=True)

    def _assert_configurable_role_amount_access(self):
        from ..services.product_default_roles import PROJECT_AMOUNT_CAPABILITY_GROUPS

        with self.env.cr.savepoint() as fixture:
            role_model = self.env["sc.business.role"]
            capability = self.env.ref("smart_construction_core.group_sc_cap_settlement_user")
            role = role_model.create({
                "name": "Product fact settlement amount role",
                "code": "product_fact_settlement_amount",
                "initial_capability_group_ids": [fields.Command.set(capability.ids)],
                "draft_amount_operating": True,
            })
            version = role.current_version_id
            snapshot = version.sudo().authority_snapshot
            self.assertEqual(snapshot["project_amount_access"], ["operating"])
            self.assertEqual(snapshot["capability_group_xmlids"], [
                "smart_construction_core.group_sc_cap_settlement_user",
            ])
            roots = version._grant_roots()
            self.assertIn(self.env.ref(PROJECT_AMOUNT_CAPABILITY_GROUPS["operating"]).id, roots)
            self.assertNotIn(self.env.ref(PROJECT_AMOUNT_CAPABILITY_GROUPS["funding"]).id, roots)
            self.assertNotIn(self.env.ref(PROJECT_AMOUNT_CAPABILITY_GROUPS["cost_profit"]).id, roots)
            role.action_new_version()
            self.assertTrue(role.draft_amount_operating)
            self.assertFalse(role.draft_amount_funding)
            role.write({"draft_amount_operating": False, "draft_amount_funding": True})
            self.assertEqual(role.draft_version_id._resolve_authority()["project_amount_access"], ["funding"])
            self.assertEqual(version._grant_roots(), roots)
            company = self.env["res.company"].create({"name": "Product fact amount role company"})
            company_roles = role_model.with_company(company)
            company_roles.import_product_default_roles(company_ids=company.ids, role_codes=["cost"])
            default_cost_role = company_roles.search([
                ("company_id", "=", company.id),
                ("code", "=", "cost"),
            ])
            previous = default_cost_role.current_version_id
            default_cost_role.action_new_version()
            self.assertIn("cost_profit", default_cost_role.draft_version_id._resolve_authority()["project_amount_access"])
            self.assertEqual(default_cost_role.current_version_id, previous)
            form, _record = role_model._get_view(
                self.env.ref("smart_construction_core.view_business_role_form").id, "form",
            )
            for name in ("draft_amount_operating", "draft_amount_funding"):
                self.assertTrue(form.xpath(f"//field[@name='{name}']"))
            fixture.rollback()

    def _assert_office_admin_document_scope(self):
        from odoo.tools.safe_eval import safe_eval

        office_group = self.env.ref(
            "smart_construction_core.group_sc_cap_office_admin"
        )
        initiator_rule = self.env.ref(
            "smart_construction_core.rule_sc_business_initiator_document_admin"
        )
        policy_rule = self.env.ref(
            "smart_construction_core.rule_sc_industry_config_policy_document"
        )
        self.assertNotIn(office_group, initiator_rule.groups)
        self.assertNotIn(office_group, policy_rule.groups)
        for rule_xmlid, fact_type in (
            (
                "smart_construction_core."
                "rule_sc_office_admin_certificate_registration",
                "certificate_registration",
            ),
            (
                "smart_construction_core."
                "rule_sc_office_admin_policy_document",
                "policy_document",
            ),
        ):
            office_rule = self.env.ref(rule_xmlid)
            self.assertEqual(office_rule.groups, office_group)
            self.assertFalse(office_rule.perm_unlink)
            self.assertEqual(
                safe_eval(office_rule.domain_force),
                [("fact_type", "=", fact_type)],
            )
        access = self.env["ir.model.access"].search([
            ("model_id.model", "=", "sc.document.admin.document"),
            ("group_id", "=", office_group.id),
        ])
        self.assertEqual(len(access), 1)
        self.assertEqual(
            tuple(
                access[field_name]
                for field_name in (
                    "perm_read",
                    "perm_write",
                    "perm_create",
                    "perm_unlink",
                )
            ),
            (True, True, True, False),
        )

    def _native_lifecycle_actor(self, role_code):
        from ..services.product_default_roles import product_default_role, resolve_product_default_groups
        from .business_case import BusinessTransactionCase

        tenant_key = f"native-lifecycle-{role_code.replace('_', '-')}"
        company = self.env["res.company"].create({"name": f"Lifecycle fixture {role_code}"})
        BusinessTransactionCase.register_business_company(company, tenant_key=tenant_key)
        user = self.env["res.users"].with_context(no_reset_password=True).create({
            "login": tenant_key,
            "name": tenant_key,
            "company_id": company.id,
            "company_ids": [fields.Command.set(company.ids)],
            "groups_id": [fields.Command.set(self.env.ref("base.group_user").ids)],
        })
        source = f"fixture:native_lifecycle:{role_code}"
        role = product_default_role(role_code, self.env)
        groups = resolve_product_default_groups(self.env, role)
        user._sc_replace_group_authority_source(source, groups.ids)
        if role_code == "tenant_owner":
            self.env["ir.config_parameter"].sudo().set_param("sc.tenant.bound_tenant_key", tenant_key)
            user._sc_update_tenant_owner_company_source(source, tenant_key)
        return user.with_user(user).with_context(allowed_company_ids=company.ids).env

    def _assert_workbench_native_lifecycle(self):
        menu = self.env.ref("smart_construction_core.menu_sc_workbench_my_todo_fact")
        with self.env.cr.savepoint() as workbench_fixture:
            actor = self._native_lifecycle_actor("pm")
            model = actor["sc.workbench.item"]
            project = actor["project.project"].create({
                "name": "工作台事项验证项目",
                "company_id": actor.company.id,
                "user_id": actor.uid,
            })
            values = {
                "name": "工作台事项生命周期验证",
                "fact_type": "my_todo",
                "project_id": project.id,
            }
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

                self._assert_native_fact_lifecycle_form(item, menu, state, editable_field="name", user=actor.user)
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

            alternate = model.create({**values, "name": "工作台事项合法转换验证"})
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
        with self.env.cr.savepoint() as document_fixture:
            actor = self._native_lifecycle_actor("tenant_owner")
            model = actor["sc.document.admin.document"]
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
                self.assertEqual(item.company_id, actor.company)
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
                    self._assert_native_fact_lifecycle_form(
                        item, menu, state, editable_field=editable_field, user=actor.user,
                    )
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
        wizard_view = self.env.ref(
            "smart_construction_core.view_business_role_assignment_wizard_form"
        )
        wizard_action = self.env.ref(
            "smart_construction_core.action_business_role_assignment_wizard"
        )
        wizard_model = self.env["sc.business.role.assignment.wizard"]
        self.assertTrue(ProductCapabilityContractFacts._contract_for(
            self,
            self.env,
            wizard_action,
            None,
            "form",
            model=wizard_model._name,
            render_profile="edit",
        ))
        wizard_native = wizard_model.get_view(
            view_id=wizard_view.id,
            view_type="form",
        )
        wizard_root = etree.fromstring(wizard_native["arch"].encode())
        self.assertEqual(
            int(wizard_native.get("id") or wizard_native.get("view_id") or 0),
            wizard_view.id,
        )
        wizard_users, = wizard_root.xpath("//field[@name='user_ids']")
        self.assertIn("('id', '!=', uid)", wizard_users.get("domain"))
        observed_views.add(wizard_view.id)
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

    def _assert_payroll_native_lifecycle(self, office_role):
        from .business_case import BusinessTransactionCase
        from .test_product_capability_contract_matrix import (
            ProductCapabilityContractFacts,
        )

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
            office_snapshot = office_role.current_version_id.authority_snapshot
            self.assertEqual(
                set(office_snapshot["business_capabilities"]),
                {"office.manage", "project.view"},
            )
            self.assertFalse(
                {
                    "smart_construction_core.group_sc_cap_business_initiator",
                    "smart_construction_core.group_sc_cap_business_config_admin",
                }
                & set(office_snapshot["capability_group_xmlids"])
            )
            office_groups = self.env.ref("base.group_user")
            for xmlid in office_snapshot["capability_group_xmlids"]:
                office_groups |= self.env.ref(xmlid)
            office_actor = self.env["res.users"].with_context(
                no_reset_password=True,
            ).create({
                "name": "native-office-payroll",
                "login": "native-office-payroll",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, office_groups.ids)],
            })
            department = self.env["hr.department"].sudo().create({
                "name": "行政薪酬办理部门",
                "company_id": company.id,
            })
            office_model = model.with_user(office_actor).with_context(
                allowed_company_ids=company.ids,
            )
            matrix = ProductCapabilityContractFacts
            payroll_menu = self.env.ref(
                "smart_construction_core.menu_sc_payroll_management"
            )

            def native_buttons(record):
                view = matrix._native_view(
                    record.env,
                    payroll_menu.action,
                    "form",
                    record_id=record.id,
                )
                return {
                    row["name"]
                    for row in matrix._native_buttons(
                        view,
                        actor=record.env,
                        record=record,
                    )
                } & {
                    "action_submit",
                    "action_done",
                    "action_cancel",
                    "action_reset_draft",
                }

            ordinary_values = (
                {
                    "fact_type": "salary_registration",
                    "employee_name": "普通工资人员",
                    "period_year": 2026,
                    "period_month": 12,
                    "gross_amount": 1200,
                    "deduction_amount": 200,
                    "net_salary": 1000,
                },
                {
                    "fact_type": "subsidy",
                    "employee_name": "补助人员",
                    "department_id": department.id,
                    "item_type": "岗位补助",
                    "amount": 300,
                    "occurrence_date": "2026-12-01",
                },
                {
                    "fact_type": "bonus",
                    "employee_name": "奖金人员",
                    "department_id": department.id,
                    "item_type": "节点奖",
                    "amount": 500,
                    "occurrence_date": "2026-12-02",
                },
            )
            for values in ordinary_values:
                record = office_model.create(values)
                self.assertTrue(record._is_payroll_operator())
                self.assertFalse(record._is_payroll_manager())
                self.assertEqual(
                    native_buttons(record),
                    {"action_submit", "action_cancel"},
                )
                record.action_submit()
                self.assertEqual(record.state, "in_progress")
                with self.assertRaisesRegex(
                    UserError,
                    "只有对应审批人员",
                ):
                    record.action_done()

            project = self.env["project.project"].sudo().create({
                "name": "项目薪资行政边界",
                "company_id": company.id,
                "operation_strategy": "direct",
            })
            project_salary = office_model.new({
                "fact_type": "salary_registration",
                "project_id": project.id,
                "employee_name": "项目工资人员",
                "period_year": 2026,
                "period_month": 12,
                "gross_amount": 1600,
                "net_salary": 1400,
            })
            self.assertFalse(project_salary._is_payroll_operator())
            self.assertFalse(project_salary.sc_show_payroll_submit)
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
            native_views.update(self._assert_native_issue_acceptance_project_scope())
            fixture.rollback()
        return native_views

    def _assert_native_issue_acceptance_project_scope(self):
        from odoo.addons.smart_core.core.native_relation_context import (
            candidate_dependency_status, load_relation_view, relation_fields,
        )
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .business_case import BusinessTransactionCase
        from .safety_disclosure_project_scope import assert_safety_disclosure_project_scope

        company = self.env["res.company"].create({"name": "质量验收项目校验"})
        BusinessTransactionCase.register_business_company(company)
        groups = self.env.ref("base.group_user") | self.env.ref(
            "smart_construction_core.group_sc_role_safety_quality_manager",
        )
        operator = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "质量验收办理人", "login": "product-fact-quality-acceptance-projects",
            "company_id": company.id, "company_ids": [fields.Command.set(company.ids)],
            "groups_id": [fields.Command.set(groups.ids)], "notification_type": "inbox",
        })
        actor = self.env(user=operator.id, context={"allowed_company_ids": company.ids}, su=False)
        project_defaults = {"company_id": company.id, "user_id": operator.id}
        projects = self.env["project.project"].with_company(company).create([
            {**project_defaults, "name": "验收直营项目", "operation_strategy": "direct"},
            {**project_defaults, "name": "验收联营项目", "operation_strategy": "joint"},
        ])
        self.assertEqual(projects.company_id, company)
        self.assertEqual(projects.user_id, operator)
        self.assertIn(company.id, actor.user._sc_data_company_ids())
        self.assertEqual(set(actor["project.project"].search([("id", "in", projects.ids)]).ids), set(projects.ids))
        first, second = projects
        Issue = actor["sc.quality.issue"]
        local, foreign = Issue.create([
            {"name": "本项目质量问题", "project_id": first.id, "location": "现场"},
            {"name": "另一项目质量问题", "project_id": second.id, "location": "现场"},
        ])
        issue_domain = [("id", "in", [local.id, foreign.id])]
        self.assertEqual(set(Issue.search(issue_domain).ids), {local.id, foreign.id})

        Acceptance = actor["sc.quality.acceptance"]
        view = self.env.ref("smart_construction_core.view_sc_quality_acceptance_form")
        action = self.env.ref("smart_construction_core.action_sc_product_quality_acceptance_v1")
        action_form, = [view_id for view_id, kind in action.views if kind == "form"]
        self.assertEqual(Acceptance.get_view(view_id=action_form, view_type="form")["id"], view.id)
        (locator, node), = [
            (path, node) for path, node in relation_fields(load_relation_view(Acceptance, view.id))
            if node.get("name") == "issue_ids"
        ]
        self.assertEqual(candidate_dependency_status(Acceptance, 0, "issue_ids", "{}", node.get("domain")), (
            "requires_draft_values", {"parent_field": "project_id", "target_field": "project_id", "operator": "="},
        ))
        relation = {"model": Acceptance._name, "view_id": view.id, "field": "issue_ids", "locator": locator}
        api = ApiDataHandler(actor)
        for project, issue in ((first, local), (second, foreign)):
            data, _meta = api.handle(params={
                "op": "list", "model": Issue._name, "fields": ["id"],
                "domain": [*issue_domain, ("project_id", "=", project.id)],
                "relation_context": {**relation, "record_id": 0},
            })
            self.assertEqual([row["id"] for row in data["records"]], [issue.id])

        same_project = "关联质量问题必须属于验收项目"
        values = {"name": "项目质量验收回归", "project_id": first.id, "result": "passed", "conclusion": "初次检查合格"}
        self._assert_native_draft_creation(Acceptance, values, "confirmed")
        with self.assertRaisesRegex(ValidationError, same_project), self.env.cr.savepoint():
            Acceptance.create({**values, "issue_ids": [fields.Command.link(foreign.id)]})
        self.assertFalse(Acceptance.search_count([("name", "=", values["name"])]))
        record = Acceptance.create({**values, "issue_ids": [fields.Command.link(local.id)]})
        data, _meta = api.handle(params={
            "op": "list", "model": Issue._name, "fields": ["id"], "domain": issue_domain,
            "relation_context": {**relation, "record_id": record.id},
        })
        self.assertEqual([row["id"] for row in data["records"]], [local.id])

        for changes in ({"issue_ids": [fields.Command.link(foreign.id)]}, {"project_id": second.id}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValidationError, same_project), self.env.cr.savepoint():
                record.write(changes)
            record.invalidate_recordset()
            self.assertEqual(record.project_id.id, first.id)
            self.assertEqual(record.issue_ids.ids, [local.id])

        local.write({"project_id": second.id})
        with self.assertRaisesRegex(ValidationError, same_project), self.env.cr.savepoint():
            record.action_confirm()
        record.invalidate_recordset()
        self.assertEqual(record.state, "draft")
        record.action_cancel()
        self.assertEqual((record.state, record.project_id.id, record.issue_ids.ids), ("cancelled", first.id, [local.id]))
        record.action_reset_draft()
        self.assertEqual((record.state, record.project_id.id, record.issue_ids.ids), ("draft", first.id, [local.id]))
        with self.assertRaisesRegex(ValidationError, same_project):
            record.action_confirm()
        record.write({"project_id": second.id, "issue_ids": [fields.Command.set(foreign.ids)]})
        record.action_confirm()
        record.invalidate_recordset()
        self.assertEqual((record.state, record.project_id.id, record.issue_ids.ids), ("confirmed", second.id, foreign.ids))
        print("QUALITY_PROJECT_ACCEPTANCE=wrong_link_rejected_cancelled_reset_corrected_confirmed", flush=True)
        self._assert_native_issue_acceptance_amendment(record, view)
        safety_view_id = assert_safety_disclosure_project_scope(self, actor, first, second)
        return view.id, safety_view_id

    def _assert_native_issue_acceptance_amendment(self, record, view):
        from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler

        arch = etree.fromstring(record.get_view(view_id=view.id, view_type="form")["arch"].encode())
        for field_name in ("project_id", "issue_ids", "result", "conclusion"):
            field, = arch.xpath(f"//field[@name='{field_name}']")
            self.assertEqual(field.get("readonly"), "state != 'draft'", field_name)
        (attachment_field,) = arch.xpath("//field[@name='attachment_ids']")
        self.assertFalse(attachment_field.get("readonly"))
        original = record.conclusion
        self.env.cr.precommit.run()

        with self.assertRaisesRegex(UserError, "正式办理动作"), self.env.cr.savepoint():
            record.with_context(sc_quality_acceptance_state_transition=True).write({"state": "draft"})
        corrected = "补测发现渗水，此次更正为不合格"
        with self.assertRaisesRegex(UserError, "重置为草稿"), self.env.cr.savepoint():
            record.write({"result": "failed", "conclusion": corrected})
        record.invalidate_recordset()
        self.assertEqual((record.state, record.result, record.conclusion), ("confirmed", "passed", original))

        attachment = record.env["ir.attachment"].create({
            "name": "补充验收资料.txt", "datas": base64.b64encode(b"Supplemental material"),
            "res_model": record._name, "res_id": record.id,
        })
        record.write({"attachment_ids": [fields.Command.link(attachment.id)], "location": "补充验收部位"})
        self.assertEqual(record.attachment_ids, attachment)
        self.assertEqual((record.state, record.result), ("confirmed", "passed"))

        record.action_cancel()
        self.assertEqual(record.state, "cancelled")
        self.env.cr.precommit.run()
        record.action_reset_draft()
        self.assertEqual(record.state, "draft")
        self.env.cr.precommit.run()
        record.write({"result": "failed", "conclusion": corrected})
        self.assertEqual((record.state, record.result), ("draft", "failed"))
        self.env.cr.precommit.run()
        record.action_confirm()
        record.invalidate_recordset()
        self.assertEqual((record.state, record.result, record.conclusion), ("confirmed", "failed", corrected))
        self.env.cr.precommit.run()

        timeline, _meta = ChatterTimelineHandler(record.env, payload={"params": {
            "model": record._name, "res_id": record.id, "scope": "activity",
        }}).handle()
        changes = {(row["field"], row["old"], row["new"]) for item in timeline["items"]
                   for row in item.get("changes", [])}
        states = dict(record._fields["state"]._description_selection(record.env))
        results = dict(record._fields["result"]._description_selection(record.env))
        self.assertIn(("state", states["confirmed"], states["cancelled"]), changes)
        self.assertIn(("state", states["cancelled"], states["draft"]), changes)
        self.assertIn(("state", states["draft"], states["confirmed"]), changes)
        self.assertIn(("result", results["passed"], results["failed"]), changes)
        self.assertIn(("conclusion", original, corrected), changes)
        print("QUALITY_ACCEPTANCE_AMENDMENT=direct_edit_rejected_supplied_corrected_confirmed_audited", flush=True)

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

    def _assert_partner_native_field_delivery(self, declarations):
        from base64 import b64decode
        from odoo.tools.safe_eval import safe_eval
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        matrix = ProductCapabilityContractFacts
        labels = {
            row["field"]: row["removed_field_result"]["native_fallback"]["labels"]["zh_CN"]
            for row in declarations
        }
        partner_model = self.env["res.partner"].sudo().with_context(lang="zh_CN")
        partner_model.env.user.lang = "zh_CN"
        defaults = partner_model.with_context(default_zip="100001").default_get(["zip"])
        self.assertEqual(defaults["zip"], "100001")
        samples = {
            "phone": "fixture-phone",
            "mobile": "fixture-mobile",
            "email": "native-fallback@example.invalid",
            "street2": "二号楼",
            "city": "北京",
            "zip": "100001",
        }
        partner = partner_model.create({
            "name": "Native partner fallback fixture", "is_company": True,
            "customer_rank": 1, "supplier_rank": 1, **samples,
            "country_id": self.env.ref("base.cn").id,
            "child_ids": [
                fields.Command.create({"name": "Enabled contact"}),
                fields.Command.create({"name": "Archived contact", "active": False}),
            ],
        })
        contact = partner.with_context(active_test=False).child_ids
        self.assertEqual(contact.mapped("name"), ["Enabled contact"])
        partner.write({"child_ids": [fields.Command.update(contact.id, {"mobile": samples["mobile"]})]})
        self.assertEqual(contact.mobile, samples["mobile"])
        self.assertEqual(
            partner_model.search([("id", "=", partner.id), ("email", "ilike", samples["email"])]),
            partner,
        )
        for entry in ("customer", "supplier"):
            menu = partner.env.ref(f"smart_construction_core.menu_sc_{entry}_partner")
            contract = matrix._contract_for(
                self, partner.env, menu.action, menu, "form", record_id=partner.id, render_profile="edit",
            )
            nodes = matrix._contract_layout_nodes(contract)
            partner_fields = {
                node["name"]: node["fieldInfo"]
                for node in nodes
                if node.get("type") == "field" and node.get("name") in labels
            }
            native = matrix._native_view(partner.env, menu.action, "form", record_id=partner.id)
            native_fields = {
                node.get("name")
                for node in native._get_combined_arch().xpath("//field[not(ancestor::field)]")
            }
            self.assertTrue(set(labels) <= native_fields, entry)
            visible_labels = {
                name: label for name, label in labels.items()
                if native.configuration_visibility.get(name) is not False
            }
            self.assertEqual(set(partner_fields), set(visible_labels), entry)
            for name, expected in visible_labels.items():
                self.assertEqual(partner_fields[name]["label"], expected, (entry, name))
            state = partner_fields["state_id"]
            self.assertEqual(state["relation"], "res.country.state")
            for country in (False, self.env.ref("base.cn").id, self.env.ref("base.us").id):
                self.assertEqual(
                    safe_eval(state["domain"], {"country_id": country}),
                    [("country_id", "=?", country)],
                )
            child = partner_fields["child_ids"]
            self.assertEqual(child["relation"], "res.partner")
            self.assertTrue({"tree", "form"} <= child["subview"].keys())
            self.assertTrue({"phone", "mobile", "email"} <= set(matrix._subview_field_names(child["subview"])))
            for name in ("phone", "mobile", "email"):
                child_field = child["subview"]["fields"][name]
                self.assertEqual(child_field.get("string") or child_field.get("label"), labels[name], (entry, name))
            tree = matrix._contract_for(self, partner.env, menu.action, menu, "tree")
            matrix._assert_native_search_alignment(partner.env, menu.action, tree)

        exported_fields = ["id", *samples]
        default_labels = {"id": "ID", **{name: labels[name] for name in samples}}
        cases = (
            ({}, default_labels),
            ({"column_labels": {}}, default_labels),
            ({"column_labels": {"phone": "办公电话"}}, {**default_labels, "phone": "办公电话"}),
            ({"column_labels": {"phone": "办公电话"}, "import_compatible": True},
             {name: name for name in exported_fields}),
        )
        for options, expected in cases:
            with self.subTest(export_options=options):
                export, _ = ApiDataHandler(
                    partner.env, context={"trace_id": "native-partner-field-export"},
                    payload={"params": {
                        "op": "export_csv", "model": "res.partner", "ids": partner.ids,
                        "fields": list(samples), **options,
                    }},
                ).handle()
                self.assertEqual(export["count"], 1)
                self.assertEqual(export["fields"], exported_fields)
                self.assertEqual(export["column_labels"], expected)
                csv_rows = list(csv.reader(StringIO(b64decode(export["content_b64"]).decode("utf-8-sig"))))
                self.assertEqual(csv_rows[0], list(expected.values()))
                self.assertEqual(csv_rows[1][1:], list(samples.values()))

    def _assert_partner_page_labels(self, field_names):
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        matrix = ProductCapabilityContractFacts
        labels = {
            name: label for name, label in {
                "is_company": "企业/组织", "website": "网站",
                "street": "街道地址", "bank_ids": "账户",
            }.items() if name in field_names
        }
        if not labels:
            return
        partner = self.env["res.partner"].sudo().with_context(lang="zh_CN")
        partner.env.user.lang = "zh_CN"
        if "is_company" in labels:
            self.assertIs(partner.default_get(["is_company"])["is_company"], False)
        for entry in ("customer", "supplier"):
            menu = partner.env.ref(f"smart_construction_core.menu_sc_{entry}_partner")
            contract = matrix._contract_for(self, partner.env, menu.action, menu, "form", render_profile="create")
            nodes = matrix._contract_layout_nodes(contract)
            actual = {
                node["name"]: node["label"] for node in nodes
                if node.get("type") == "field" and node.get("name") in labels
            }
            self.assertEqual(actual, labels, entry)
            if "street" in labels:
                native = matrix._native_view(partner.env, menu.action, "form")
                nested_street = native._get_combined_arch().xpath(
                    "//field[@name='child_ids']/form//field[@name='street']"
                )
                self.assertEqual([node.get("string") for node in nested_street], ["街道地址"], entry)

    def _assert_stage_notification_views(self):
        from odoo.addons.smart_core.utils.native_field_descriptor import project_native_field_descriptor

        stage = self.env["project.project.stage"].with_context(lang="zh_CN")
        field = stage.fields_get(["mail_template_id"])["mail_template_id"]
        descriptor = project_native_field_descriptor("mail_template_id", field)
        self.assertIn("自动发送给客户", descriptor["help"])
        action = self.env.ref("project.project_project_stage_configure")
        action_views = {kind: view_id for view_id, kind in action.views}
        kanban, _ = stage._get_view(action_views["kanban"], "kanban")
        self.assertEqual(kanban.get("quick_create_view"), "project.project_project_stage_view_form_quick_create")
        verified = set()
        for view_name, view_type in (
            ("tree", "tree"), ("search", "search"),
            ("form", "form"), ("form_quick_create", "form"),
        ):
            view = self.env.ref(f"project.project_project_stage_view_{view_name}")
            if view_name == "search":
                view_id = action.search_view_id.id
            elif view_name == "form_quick_create":
                view_id = self.env.ref(kanban.get("quick_create_view")).id
            else:
                view_id = action_views[view_type]
            arch, resolved = stage._get_view(view_id, view_type)
            self.assertEqual(resolved, view, view_name)
            template, = arch.xpath("//field[@name='mail_template_id']")
            self.assertEqual(template.get("string"), "阶段通知模板", view_name)
            if view_name in ("form", "tree"):
                self.assertEqual(template.get("context"), "{'default_model': 'project.project'}", view_name)
            inherited = self.env.ref(f"smart_construction_core.view_sc_project_stage_notification_{view_name}")
            self.assertEqual(inherited.inherit_id, view)
            verified.add(inherited.id)
        return verified

    def _assert_cost_code_product_fact(self):
        menu_xmlid = "smart_construction_core.menu_sc_project_cost_code"
        action_xmlid = "smart_construction_core.action_project_cost_code"
        menu = self.env.ref(menu_xmlid)
        action = self.env.ref(action_xmlid)
        self.assertEqual(menu.with_context(lang="en_US").name, "成本科目")
        self.assertEqual(action.with_context(lang="en_US").name, "成本科目")
        self.assertEqual(menu.action, action)
        self.assertEqual(action.res_model, "project.cost.code")
        metadata = self.env["ir.model.data"].search([
            ("module", "=", "smart_construction_core"),
            ("name", "=", "menu_sc_project_cost_code"),
            ("model", "=", "ir.ui.menu"),
        ], limit=1)
        self.assertTrue(metadata)
        self.assertTrue(metadata.noupdate)

        tree = self.env.ref(
            "smart_construction_core.view_project_cost_code_tree"
        )
        effective_view, resolved_view = self.env["project.cost.code"]._get_view(
            tree.id,
            "tree",
        )
        self.assertEqual(resolved_view, tree)
        arch = effective_view
        self.assertEqual(arch.get("js_class"), "smart_hierarchy_planner")
        self.assertEqual(arch.get("default_order"), "parent_path, code, id")
        fields = {
            row.get("name"): row
            for row in arch.findall("field")
        }
        for hidden in (
            "parent_id",
            "level",
            "note",
            "create_uid",
            "create_date",
        ):
            self.assertEqual(fields[hidden].get("optional"), "hide")
        visible = [
            row.get("name")
            for row in arch.findall("field")
            if row.get("optional") != "hide"
        ]
        self.assertEqual(visible, ["code", "name", "type", "active"])
        context = ast.literal_eval(action.context)
        self.assertEqual(
            context["hierarchy_levels"][0]["field"],
            "parent_id",
        )
        self.assertEqual(
            context["hierarchy_levels"][0]["self_parent_field"],
            "parent_id",
        )
        self.assertEqual(
            context["hierarchy_create"]["label"],
            "新增成本科目",
        )

    def _assert_cost_code_menu_upgrade_refresh(self):
        from odoo.tools.convert import convert_file

        data_model = self.env["ir.model.data"]
        menu = self.env.ref("smart_construction_core.menu_sc_project_cost_code")
        target = data_model.search([
            ("module", "=", "smart_construction_core"),
            ("name", "=", "menu_sc_project_cost_code"),
            ("model", "=", "ir.ui.menu"),
        ], limit=1)
        other = data_model.search([
            ("module", "=", "smart_construction_core"),
            ("name", "=", "menu_sc_dictionary"),
            ("model", "=", "ir.ui.menu"),
        ], limit=1)
        self.assertTrue(target and other)
        other_menu = self.env.ref("smart_construction_core.menu_sc_dictionary")
        with self.env.cr.savepoint() as savepoint:
            menu_en = menu.with_context(lang="en_US")
            menu_en.write({
                "name": "预算类型",
                "parent_id": other_menu.id,
                "sequence": 777,
                "active": False,
            })
            target.write({"noupdate": True})
            other.write({"noupdate": True})
            menu_en.flush_recordset([
                "name",
                "parent_id",
                "sequence",
                "active",
            ])
            target.flush_recordset(["noupdate"])
            other.flush_recordset(["noupdate"])
            self.assertEqual(menu_en.name, "预算类型")
            self.assertIn(
                menu,
                self.env["ir.ui.menu"].with_context(
                    active_test=False,
                    lang="en_US",
                    **{"ir.ui.menu.full_list": True},
                ).search([("id", "=", menu.id)]),
            )
            historical = self.env["ir.ui.menu"].with_context(
                active_test=False,
                lang="en_US",
                **{"ir.ui.menu.full_list": True},
            ).search([
                ("id", "=", menu.id),
                ("name", "=", "预算类型"),
            ])
            self.assertEqual(historical, menu)
            for _attempt in range(2):
                convert_file(
                    self.env,
                    "smart_construction_core",
                    "views/menu_business_taxonomy.xml",
                    {},
                    mode="update",
                )
                self.env.invalidate_all()
                target.invalidate_recordset()
                other.invalidate_recordset()
                self.assertEqual(
                    menu.with_context(lang="en_US").name,
                    "成本科目",
                )
                self.assertEqual(menu.parent_id, other_menu)
                self.assertEqual(menu.sequence, 777)
                self.assertFalse(menu.active)
                self.assertTrue(target.noupdate)
                self.assertTrue(other.noupdate)
            menu_en = menu.with_context(lang="en_US")
            menu_en.write({
                "name": "企业自定义科目",
            })
            menu_en.flush_recordset(["name"])
            for _attempt in range(2):
                convert_file(
                    self.env,
                    "smart_construction_core",
                    "views/menu_business_taxonomy.xml",
                    {},
                    mode="update",
                )
                self.env.invalidate_all()
                target.invalidate_recordset()
                other.invalidate_recordset()
                self.assertEqual(
                    menu.with_context(lang="en_US").name,
                    "企业自定义科目",
                )
                self.assertEqual(menu.parent_id, other_menu)
                self.assertEqual(menu.sequence, 777)
                self.assertFalse(menu.active)
                self.assertTrue(target.noupdate)
                self.assertTrue(other.noupdate)
            savepoint.rollback()

    def _assert_business_regressions(self, selected):
        """Run only the requested companions. Release covers every companion."""
        from .contract_duties import assert_contract_duties
        from .contract_settlement_authority import assert_contract_settlement_authority
        from .test_user_feedback_business_views import assert_supplier_business_fields

        self._ensure_published_scenario_fixture()
        release = self._release_verification_mode() == "release"
        verified_views = set()
        completed = []
        enterprise_checks = None
        for name, check in (
            ("contract_duties", assert_contract_duties),
            ("settlement_authority", assert_contract_settlement_authority),
            ("supplier", assert_supplier_business_fields),
        ):
            if release or name in selected:
                with self.env.cr.savepoint() as fixture:
                    check(self)
                    fixture.rollback()
                completed.append(name)

        if release or {"roles", "payroll"} & set(selected):
            definitions, roles = self._assert_product_default_role_materialization()
            self.assertIn("office_admin", definitions)
        if release or "roles" in selected:
            self._assert_employee_role_shortcut_action_identity()
            self._assert_tenant_owner_company_scope()
            self._assert_configurable_role_amount_access()
            self._assert_office_admin_document_scope()
            with self.env.cr.savepoint() as fixture:
                self._assert_default_role_issuance_and_business_delivery()
                fixture.rollback()
            completed.append("roles")
        if release or "cost_code" in selected:
            self._assert_cost_code_product_fact()
            self._assert_cost_code_menu_upgrade_refresh()
            completed.append("cost_code")
        if release or "payroll" in selected:
            self._assert_payroll_native_lifecycle(roles["office_admin"])
            completed.append("payroll")
        for name, check in (
            ("workbench", self._assert_workbench_native_lifecycle),
            ("documents", self._assert_document_admin_native_lifecycle),
            ("unpublished_forms", self._assert_unpublished_native_fact_forms),
            ("employee", self._assert_employee_work_phone_ownership),
            ("approval", self._assert_approval_uses_actual_tier_review),
            ("payment_reject", self._assert_payment_reject_action_inputs),
            ("native_operations", self._assert_native_issue_and_fund_operations),
        ):
            if release or name in selected:
                verified_views.update(check() or ())
                completed.append(name)
        if release or "enterprise" in selected:
            enterprise_checks = self._assert_enterprise_initialization_convergence()
            completed.append("enterprise")
        if release or "payment_amount" in selected:
            printing = release or "payment_print" in selected
            self._assert_payment_amount_permission_safety(printing=printing)
            completed.append("payment_amount")
            if printing:
                completed.append("payment_print")
        if not release:
            self.assertEqual(sorted(completed), selected)
        return verified_views, enterprise_checks, sorted(completed)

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

        @contextmanager
        def scoped_work(name):
            # Only time and queries inside an explicitly selected call can be
            # attributed to the diff. Keep setup and teardown in the fixed cost.
            print(f"FACT_WORK_BEGIN={name}", flush=True)
            before = self.env.cr.sql_log_count
            started = perf_counter()
            yield
            queries = self.env.cr.sql_log_count - before
            print(f"FACT_WORK_END={name} sql={queries} seconds={perf_counter() - started:.3f}", flush=True)

        configuration_scope = configuration_fact_scope()
        release = self._release_verification_mode() == "release"
        selected = (configuration_scope or {}).get("business_regressions", [])
        verified_native_views, enterprise_settings_checks, completed = set(), None, []
        if release or selected:
            with scoped_work("business"):
                verified_native_views, enterprise_settings_checks, completed = (
                    self._assert_business_regressions(selected)
                )
        if (configuration_scope or {}).get("native_widget_impact"):
            with scoped_work("widget"):
                if not configuration_mechanism_is_locked(configuration_scope):
                    self.assert_incremental_native_widget_support(configuration_scope)
        if (configuration_scope is not None and not configuration_scope.get("widget_only")
                and not (configuration_scope.get("regression_only") and not configuration_scope.get("paths"))):
            with scoped_work("configuration"):
                if not (release or selected):
                    self._ensure_published_scenario_fixture()
                stage_views = (
                    row[0]
                    for records in configuration_scope.get("record_identities", {}).values()
                    for row in records
                )
                if any(name.startswith("view_sc_project_stage_notification_") for name in stage_views):
                    verified_native_views.update(self._assert_stage_notification_views())
                self.assert_scoped_configuration_facts(
                    configuration_scope,
                    verified_native_views=verified_native_views,
                    company_actor=lambda: self._native_lifecycle_actor("tenant_owner"),
                )
        analysis = None
        analysis_required = release or (configuration_scope or {}).get("native_analysis_required") is True
        if analysis_required:
            with scoped_work("analysis"):
                with self.env.cr.savepoint() as analysis_fixture:
                    self._assert_boolean_analysis()
                    analysis = self._assert_installed_report_aggregation()
                    analysis_fixture.rollback()
                print(
                    "NATIVE_ANALYSIS_SCOPE=" + json.dumps(analysis, sort_keys=True),
                    flush=True,
                )
        field_scope = json.loads(
            os.environ.get("SC_NATIVE_FIELD_SCOPE") or "null"
        )
        if field_scope is not None:
            with scoped_work("fields"):
                partner_fallbacks = [
                    row for module in field_scope.get("modules", []) for row in module["fields"]
                    if row["model"] == "res.partner" and "native_fallback" in row.get("removed_field_result", {})
                ]
                if partner_fallbacks:
                    with self.env.cr.savepoint() as partner_fixture:
                        if not self.env["res.lang"].search_count([("code", "=", "zh_CN")]):
                            self.env["res.lang"]._activate_lang("zh_CN")
                            self.env["ir.module.module"]._load_module_terms(["base"], ["zh_CN"])
                        self.assert_native_model_field_reconciliation(field_scope)
                        contact_fields = {
                            "phone", "mobile", "email", "street2", "city", "zip", "state_id", "country_id", "child_ids",
                        }
                        contact_declarations = [row for row in partner_fallbacks if row["field"] in contact_fields]
                        if {row["field"] for row in contact_declarations} == contact_fields:
                            self._assert_partner_native_field_delivery(contact_declarations)
                        self._assert_partner_page_labels({row["field"] for row in partner_fallbacks})
                        partner_fixture.rollback()
                elif any(
                    row["model"] == "project.project.stage" and row["field"] == "mail_template_id"
                    for module in field_scope.get("modules", []) for row in module["fields"]
                ):
                    with self.env.cr.savepoint() as stage_fixture:
                        if not self.env["res.lang"].search_count([("code", "=", "zh_CN")]):
                            self.env["res.lang"]._activate_lang("zh_CN")
                            self.env["ir.module.module"]._load_module_terms(["project"], ["zh_CN"])
                        self.assert_native_model_field_reconciliation(field_scope)
                        stage_fixture.rollback()
                else:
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
                    "release_verification": self._release_verification_mode(),
                    "business_regressions": completed,
                    "enterprise_settings_checks": enterprise_settings_checks,
                    "native_analysis_scope": analysis,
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

    @staticmethod
    def _release_verification_mode():
        mode = os.environ.get("SC_PRODUCT_FACT_RELEASE_MODE", "iteration")
        if mode not in {"iteration", "release"}:
            raise ValueError("Invalid product fact release verification mode")
        return mode

    def _install_scope_snapshot_fixture(self, release_service, *, check_full_release=True):
        """Materialize the installed composition for readback in this savepoint."""
        product = "construction.standard"
        version = "synthetic-initialization-fact-closure"
        if check_full_release and self._release_verification_mode() == "release":
            release_service.freeze_release_surface(
                product_key=product,
                version=version,
                note="Rolled-back product fact closure",
                replace_active=True,
            )
            return

        # Exercise the real snapshot reader with the installed policy. This
        # test fixture is rolled back and never represents release eligibility.
        payload = release_service.build_freeze_surface(product_key=product)
        policy = payload["policy"]
        payload["policy_sha256"] = hashlib.sha256(json.dumps(
            policy, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        pages = release_service._draft_pages_from_policy(policy)
        policy_record = self.env["sc.product.policy"].sudo().search([
            ("product_key", "=", product), ("active", "=", True),
        ], limit=1)
        snapshots = self.env["sc.edition.release.snapshot"].sudo()
        snapshots.search([("product_key", "=", product), ("is_active", "=", True)]).write({"is_active": False})
        snapshots.create({
            "product_key": product,
            "base_product_key": payload["identity"]["base_product_key"],
            "edition_key": payload["identity"]["edition_key"],
            "version": version,
            "state": "released",
            "is_active": True,
            "released_at": release_service.now(),
            "source_policy_id": policy_record.id,
            "snapshot_json": payload,
            "meta_json": {"release_draft": {
                "pages": pages,
                "fingerprint": release_service._draft_fingerprint(policy=policy, pages=pages),
            }},
        })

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

        scope_fixture = self.env.cr.savepoint()
        try:
            self.env["ir.config_parameter"].sudo().set_param(
                "smart_core.platform_release_db",
                self.env.cr.dbname,
            )
            from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
                EditionReleaseSnapshotService,
            )
            self._install_scope_snapshot_fixture(EditionReleaseSnapshotService(self.env))
            initial_scope = diagnosis_model._company_delivery_scope(
                company
            )
            self.assertTrue(
                initial_scope["enabled_keys"],
                "published defaults must activate business scope without a confirmation write",
            )
            self.assertFalse(
                initial_scope["choices"],
                "product defaults must not require an explicit company selection",
            )
            default_business_scope = diagnosis_model._company_business_scope(company)
            self.assertEqual(
                set(default_business_scope["scene_keys"]),
                set(initial_scope["enabled_keys"]),
            )
            self.assertTrue(default_business_scope["models"])
            disabled_scene = sorted(initial_scope["enabled_keys"])[0]
            maintained_draft = deepcopy(initial_scope["installed_surface"])
            for declaration in maintained_draft["scenarios"]:
                if declaration["key"] == disabled_scene:
                    declaration["active"] = False
            with patch(
                "odoo.addons.smart_construction_scene.models.enterprise_initialization_diagnosis."
                "load_maintained_runtime_surface", return_value=maintained_draft,
            ):
                draft_changed = diagnosis_model._company_delivery_scope(company)
            self.assertEqual(draft_changed["enabled_keys"], initial_scope["enabled_keys"])

            Enabler = self.env[
                "sc.scene.company.enablement"
            ].sudo()
            enablement = Enabler.create({
                "company_id": company.id,
                "scene_key": business_key(disabled_scene),
                "enabled": False,
            })
            disabled_scope = diagnosis_model._company_delivery_scope(
                company
            )
            self.assertNotIn(
                disabled_scene,
                disabled_scope["enabled_keys"],
            )
            enablement.write({"enabled": True})
            restored_scope = diagnosis_model._company_delivery_scope(
                company
            )
            self.assertTrue(
                disabled_scene in restored_scope["enabled_keys"]
            )
        finally:
            scope_fixture.rollback()
            self.env.invalidate_all()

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
            "published_keys": partial_keys,
            "installed_keys": partial_keys,
            "scoped_index": {
                row["scene_key"]: row["location"]
                for row in partial_locations
            },
            "choices": {},
            "enabled_keys": partial_keys,
        }
        with patch.object(
            type(diagnosis_model),
            "_company_delivery_scope",
            return_value=partial_scope,
        ), patch.object(
            type(diagnosis_model),
            "_action_renderability",
            side_effect=lambda action: (
                "renderable"
                if action.id == renderable_action_id
                else "runtime_dependent"
            ),
        ):
            partially_deliverable = (
                diagnosis_model._evaluate_scenario_domain(company)
            )
        renderable_fact = facts(partially_deliverable)[
            "renderable_scenes"
        ]
        self.assertEqual(
            renderable_fact["observed"],
            {
                "total": 2,
                "renderable": 1,
                "runtime_dependent": 1,
                "invalid": 0,
            },
        )
        self.assertEqual(renderable_fact["state"], "runtime_dependent")
        self.assertNotIn(
            "authorized_scenes",
            facts(partially_deliverable),
        )
        self.assertTrue(renderable_fact["requirement"].strip())
        self.assertNotIn(
            "均可直接打开",
            renderable_fact["requirement"],
        )
        enterprise_settings_checks = (
            self._assert_enterprise_settings_system_user_flow()
        )
        return {
            "blocking_policy": True,
            "default_business_scope": True,
            "default_scene_renderability": True,
            "request_reuse": True,
            **enterprise_settings_checks,
        }

    def _assert_native_user_contact_delivery(self, user, original, actor_env):
        from base64 import b64decode
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        matrix = ProductCapabilityContractFacts
        names = ["login", "name", "email"]
        user = user.with_env(actor_env).with_context(lang="zh_CN", sc_runtime_user_management=True)
        self.assertEqual([user[name] for name in names], original)
        partner = user.sudo().partner_id
        self.assertEqual([partner.name, partner.email], original[1:])
        menu = user.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        table = matrix._contract_for(self, user.env, menu.action, menu, "tree")
        matrix._assert_native_search_alignment(user.env, menu.action, table)
        expected_labels = {"login": "登录账号", "name": "姓名", "email": "邮箱"}
        search = table["searchContract"]["fields"]
        self.assertEqual({
            row["name"]: row.get("label") or row.get("string")
            for row in search if row["name"] in expected_labels
        }, expected_labels)

        common = {"model": "res.users", "fields": names, "context": {"sc_runtime_user_management": True}}
        for name, value in zip(names, original):
            found, _ = ApiDataHandler(user.env).handle(params={
                **common, "op": "list", "domain": [(name, "=", value)],
            })
            self.assertEqual([row["id"] for row in found["records"]], user.ids, name)
        export, _ = ApiDataHandler(user.env).handle(params={
            **common, "op": "export_csv", "ids": user.ids,
        })
        data = list(csv.reader(StringIO(b64decode(export["content_b64"]).decode("utf-8-sig"))))
        self.assertEqual(data, [
            ["ID", "登录", "名称", "电子邮件"],
            [str(user.id), *original],
        ])

        with self.env.cr.savepoint() as sync_fixture:
            user.write({"name": "Contact name from system user", "email": "sync-user@example.test"})
            self.assertEqual((partner.name, partner.email), ("Contact name from system user", "sync-user@example.test"))
            partner.write({"name": "System user name from contact", "email": "sync-partner@example.test"})
            self.assertEqual((user.name, user.email), ("System user name from contact", "sync-partner@example.test"))
            self.assertEqual(user.login, original[0])
            sync_fixture.rollback()

    def _assert_native_user_mobile_delivery(self, user, imported_mobile, actor_env):
        from base64 import b64decode
        from odoo.addons.smart_core.core.record_write_version import TOKEN_FIELD
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        matrix = ProductCapabilityContractFacts
        user = user.with_env(actor_env).with_context(lang="zh_CN", sc_runtime_user_management=True)
        partner = user.sudo().partner_id
        self.assertEqual((user.mobile, partner.mobile), (imported_mobile, imported_mobile))
        self.assertFalse(user.phone)
        menu = user.env.ref("smart_construction_core.menu_sc_runtime_user_management")
        table = matrix._contract_for(self, user.env, menu.action, menu, "tree")
        matrix._assert_native_search_alignment(user.env, menu.action, table)
        search_labels = {
            row["name"]: row.get("label") or row.get("string")
            for row in table["searchContract"]["fields"]
        }
        self.assertEqual(search_labels.get("mobile"), "手机号")
        self.assertNotIn("phone", search_labels)
        form = matrix._contract_for(self, user.env, menu.action, menu, "form", record_id=user.id, render_profile="edit")
        self.assertEqual(form["dataContract"]["mainData"]["mobile"], imported_mobile)

        partner.phone = "independent-contact-telephone"
        user.sudo().with_context(sc_runtime_user_management=False).phone = "historical-account-telephone"
        self.assertEqual(user.mobile, imported_mobile)
        with self.assertRaisesRegex(ValidationError, "旧账号手机号"):
            user.write({"phone": "rejected-legacy-telephone"})

        api = ApiDataHandler(user.env)
        common = {"model": "res.users", "context": {"sc_runtime_user_management": True}}
        found, _ = api.handle(params={
            **common, "op": "list", "fields": ["mobile"],
            "domain": [("id", "=", user.id), ("mobile", "=", imported_mobile)],
        })
        self.assertEqual([row["id"] for row in found["records"]], user.ids)
        before, _ = api.handle(params={
            **common, "op": "read", "ids": user.ids, "fields": ["mobile", TOKEN_FIELD],
        })
        write = {
            **common, "op": "write", "ids": user.ids,
            "if_match": before["records"][0][TOKEN_FIELD], "return_fields": ["mobile"],
            "vals": {"mobile": "updated-contact-mobile"},
        }
        reply = api.handle(params=write)
        self.assertIsInstance(reply, tuple, reply)
        saved, _ = reply
        self.assertNotEqual(saved["record_version"], write["if_match"])
        self.assertEqual(saved["record"]["mobile"], "updated-contact-mobile")
        self.assertEqual((user.mobile, partner.mobile), ("updated-contact-mobile", "updated-contact-mobile"))
        self.assertEqual((user.phone, partner.phone), ("historical-account-telephone", "independent-contact-telephone"))
        with self.env.cr.savepoint():
            partner.mobile = "newer-contact-mobile"
            partner.flush_recordset(["mobile", "write_date"])
        stale = api.handle(params={**write, "if_match": saved["record_version"]})
        self.assertEqual(stale["error"]["reason_code"], "RECORD_VERSION_CONFLICT")
        self.assertEqual((user.mobile, partner.mobile), ("newer-contact-mobile", "newer-contact-mobile"))

        for options, expected_header in (
            ({}, user.fields_get(["mobile"], attributes=["string"])["mobile"]["string"]),
            ({"column_labels": {"mobile": "手机号"}}, "手机号"),
            ({"column_labels": {"mobile": "手机号"}, "import_compatible": True}, "mobile"),
        ):
            exported, _ = api.handle(params={**common, **options, "op": "export_csv", "ids": user.ids, "fields": ["mobile"]})
            rows = list(csv.reader(StringIO(b64decode(exported["content_b64"]).decode("utf-8-sig"))))
            mobile_index = exported["fields"].index("mobile")
            self.assertEqual(rows[0][mobile_index], expected_header)
            self.assertEqual(rows[1][mobile_index], partner.mobile)
            self.assertNotIn("phone", exported["fields"])

    def _assert_saved_list_domain_roundtrip(self, env, ordinary, reviewer, admin):
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.search_favorite_set import SearchFavoriteSetHandler

        favorite_domain = [
            "|",
            "&", ["active", "=", False], ["email", "=", None],
            "&", ["active", "=", True], ["id", "=", reviewer.id],
        ]
        saved = SearchFavoriteSetHandler(env=env).handle(payload={"params": {
            "model": "res.users",
            "name": "Synthetic active and inactive user filter",
            "domain": favorite_domain,
            "context": {"active_test": False},
        }})
        self.assertTrue(saved["ok"], saved)
        favorite = env["ir.filters"].browse(saved["data"]["id"])
        self.assertEqual(json.loads(favorite.domain), favorite_domain)
        self.assertIn("false", favorite.domain)
        self.assertIn("true", favorite.domain)
        self.assertIn("null", favorite.domain)

        list_handler = ApiDataHandler(env)
        request = {
            "op": "list",
            "model": "res.users",
            "fields": ["login"],
            "domain": [("id", "in", [ordinary.id, reviewer.id, admin.id])],
            "context": json.loads(favorite.context),
        }
        raw_fields = {
            "domain_raw": lambda raw: raw,
            "filter_domain_raw": lambda raw: [raw],
        }
        historical = env["ir.filters"].create({
            "model_id": "res.users",
            "name": "Synthetic historical user filter",
            "user_id": env.uid,
            "domain": "[('active', '=', False)]",
        })
        for field, carrier in raw_fields.items():
            data, _ = list_handler.handle(params={**request, field: carrier(favorite.domain)})
            self.assertCountEqual([row["id"] for row in data["records"]], [ordinary.id, reviewer.id])
            data, _ = list_handler.handle(params={**request, field: carrier(historical.domain)})
            self.assertEqual([row["id"] for row in data["records"]], ordinary.ids)
            data, _ = list_handler.handle(params={
                **request, field: carrier("[('id', 'in', active_ids)]"),
            })
            self.assertCountEqual([row["id"] for row in data["records"]], [ordinary.id, admin.id])

            invalid_domains = (
                repr(["|", ("id", "=", ordinary.id)]),
                json.dumps([["partner_id", "any", ["|", ["id", "=", ordinary.partner_id.id]]]]),
                json.dumps([["partner_id", "any", [["id", "="]]]]),
            )
            for raw in invalid_domains:
                with self.subTest(field=field, domain=raw):
                    result = list_handler.handle(params={**request, field: carrier(raw)})
                    self.assertFalse(result["ok"], result)
                    self.assertEqual(result["error"]["code"], 400)
                    self.assertEqual(result["error"]["message"], f"{field} 无效")

    def _assert_enterprise_settings_system_user_flow(self):
        from odoo.addons.smart_core.delivery.native_config_menu_projection import (
            native_config_delivery_groups,
        )
        from odoo.addons.smart_core.core.import_idempotency_protocol import IMPORT_KEY_PREFIX
        from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import _ui_data_source_extra_params
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler
        from odoo.addons.smart_core.handlers.api_data_import import ApiDataImportHandler
        from odoo.addons.smart_core.handlers.chatter_followers import (
            ChatterFollowersListHandler,
            ChatterFollowersUpdateHandler,
        )
        from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
        from .business_case import BusinessTransactionCase
        from .test_product_capability_contract_matrix import ProductCapabilityContractFacts

        fixture = self.env.cr.savepoint()
        try:
            company = self.env["res.company"].create({"name": "Synthetic enterprise settings tenant"})
            BusinessTransactionCase.register_business_company(company, tenant_key="enterprise-settings-closure")
            self.env["sc.business.role"].import_product_default_roles(
                company_ids=company.ids, role_codes=["pm", "project_member"],
            )
            internal_group = self.env.ref("base.group_user")
            config_group = self.env.ref(
                "smart_construction_core.group_sc_cap_business_config_admin"
            )
            finance_group = self.env.ref(
                "smart_construction_core.group_sc_cap_finance_manager"
            )
            admin = self.env["res.users"].sudo().with_context(
                no_reset_password=True
            ).create({
                "name": "P0 enterprise settings admin",
                "login": "p0.enterprise.settings.admin",
                "email": "p0-enterprise-settings-admin@example.test",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, (internal_group | config_group).ids)],
            })
            reviewer = self.env["res.users"].sudo().with_context(
                no_reset_password=True
            ).create({
                "name": "P0 authorization reviewer",
                "login": "p0.authorization.reviewer",
                "email": "p0-authorization-reviewer@example.test",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, (internal_group | finance_group).ids)],
            })
            ordinary = self.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name": "R1 system user without a management position",
                "login": "r1.system.user.ordinary",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, internal_group.ids)],
            })
            actor_env = self.env(
                user=admin.id,
                su=False,
                context={
                    **self.env.context,
                    "allowed_company_ids": company.ids,
                    "company_id": company.id,
                },
            )
            template = Path(__file__).parents[1] / "static/csv/sc_user_import_template.csv"
            template_columns = next(csv.reader(template.read_text(encoding="utf-8").splitlines()))
            self.assertIn("mobile", template_columns)
            self.assertNotIn("phone", template_columns)
            description = ApiDataImportHandler(env=actor_env).handle({"params": {
                "model": "res.users",
                "phase": "describe",
            }})
            self.assertTrue(description["ok"], description.get("error"))
            native_template, = description["data"]["native_templates"]
            self.assertEqual(native_template["file_name"], template.name)
            media, encoded = native_template["template"].split(",", 1)
            self.assertEqual(media, "data:text/csv;charset=utf-8;base64")
            self.assertEqual(base64.b64decode(encoded, validate=True), template.read_bytes())

            def import_users(phase, rows, key, columns=template_columns, *, env=actor_env):
                content = StringIO()
                writer = csv.writer(content)
                writer.writerow(columns)
                writer.writerows(rows)
                return ApiDataImportHandler(env=env).handle({"params": {
                    "model": "res.users",
                    "file_name": "sc_user_import_template.csv",
                    "file": content.getvalue().encode(),
                    "columns": columns,
                    "fields": columns,
                    "phase": phase,
                    "idempotency_key": IMPORT_KEY_PREFIX + key,
                    "options": {"has_headers": True, "separator": ","},
                }})

            self.assertEqual(actor_env.user._sc_data_company_ids(), company.ids)
            actor_company = company.with_user(admin).with_context(
                allowed_company_ids=company.ids,
                company_id=company.id,
            )
            profile_action = actor_company.action_sc_open_enterprise_profile()
            self.assertEqual(profile_action["res_id"], company.id)
            self.assertEqual(profile_action["res_model"], "res.company")
            self.assertEqual(profile_action["view_mode"], "form")
            self.assertEqual(profile_action["entry_intent"], "explicit_edit")
            self.assertTrue(profile_action["views"])
            self.assertFalse(profile_action["context"]["create"])
            self.assertFalse(profile_action["context"]["delete"])
            profile_view_id, _ = profile_action["views"][0]
            profile_arch, _ = actor_company._get_view(profile_view_id, "form")
            self.assertFalse(profile_arch.xpath("//field[@name='currency_id']"))
            self.assertTrue(profile_arch.xpath("//field[@name='vat']"))
            vat_field = self.env["ir.model.fields"]._get("res.company", "vat")
            vat_field.update_field_translations("field_description", {"zh_CN": "税号ID"})
            history = self.env["mail.message"].sudo().create({
                "model": "res.company",
                "res_id": company.id,
                "message_type": "notification",
                "date": "2026-11-30 03:55:50",
                "subtype_id": self.env.ref("mail.mt_note").id,
                "tracking_value_ids": [(0, 0, {
                    "field_id": vat_field.id,
                    "old_value_char": "SYNTHETIC-OLD",
                    "new_value_char": "SYNTHETIC-NEW",
                })],
            })
            self.env["ir.module.module"]._load_module_terms(
                ["smart_construction_core"], ["zh_CN"], overwrite=True,
            )
            chinese_company = actor_company.with_context(lang="zh_CN")
            self.assertEqual(
                chinese_company.fields_get(["vat"])["vat"]["string"],
                "统一社会信用代码",
            )
            timeline, _ = ChatterTimelineHandler(
                chinese_company.env,
                context={"trace_id": "enterprise-profile-field-label"},
                payload={"params": {"model": "res.company", "res_id": company.id, "scope": "activity"}},
            ).handle()
            tracking_entry = next(item for item in timeline["items"] if item["id"] == history.id)
            self.assertEqual(tracking_entry["at"], "2026-11-30T03:55:50+00:00")
            self.assertEqual(tracking_entry["changes"], [{
                "field": "vat",
                "label": "统一社会信用代码",
                "old": "SYNTHETIC-OLD",
                "new": "SYNTHETIC-NEW",
            }])
            actor_company.write({"email": "p0-enterprise-settings@example.test"})
            self.assertEqual(
                actor_company.email,
                "p0-enterprise-settings@example.test",
            )

            with patch(
                "odoo.addons.smart_construction_core.handlers."
                "enterprise_initialization.enterprise_initialization_catalog",
                side_effect=AssertionError(
                    "enterprise settings must not start initialization diagnosis"
                ),
            ):
                delivery_groups = native_config_delivery_groups(actor_env)
            menu_xmlid = (
                "smart_construction_core."
                "menu_sc_enterprise_initialization"
            )
            settings_rows = [
                row
                for group in delivery_groups
                for row in group["menus"]
                if row["menu_xmlid"] == menu_xmlid
            ]
            scope_rows = [
                row
                for group in delivery_groups
                for row in group["menus"]
                if row["menu_xmlid"]
                == "smart_construction_core.menu_sc_product_scenario_business_config"
            ]
            legacy_scope_rows = [
                row
                for group in delivery_groups
                for row in group["menus"]
                if row["menu_xmlid"]
                == "smart_construction_scene.menu_sc_enterprise_business_scope"
            ]
            self.assertEqual(len(scope_rows), 1)
            self.assertFalse(legacy_scope_rows)
            self.assertEqual(
                scope_rows[0]["entry_target"]["route"],
                "/admin/enterprise-initialization/business-scope",
            )
            self.assertEqual(len(settings_rows), 1)
            settings_target = settings_rows[0]["entry_target"]
            self.assertEqual(settings_target["type"], "scene")
            self.assertEqual(
                settings_target["scene_key"],
                "entry.smart_construction_core."
                "menu_sc_enterprise_initialization",
            )
            self.assertEqual(
                settings_target["compatibility_refs"]["action_id"],
                self.env.ref(
                    "smart_construction_core."
                    "action_sc_enterprise_initialization"
                ).id,
            )
            self.assertEqual(
                settings_target["compatibility_refs"]["view_modes"],
                ["form"],
            )
            self.assertEqual(settings_target["record_entry"]["record_id"], company.id)
            self.assertEqual(settings_target["record_entry"]["entry_intent"], "explicit_readonly")
            menu = self.env.ref(menu_xmlid)
            settings_contract = ProductCapabilityContractFacts._contract_for(
                self, actor_env, menu.action, menu, "form",
                record_id=company.id, render_profile="readonly",
            )
            native_buttons = ProductCapabilityContractFacts._contract_buttons(settings_contract)
            settings_entries = [
                (button["type"], button["name"])
                for button in native_buttons
                if button["rule"].get("sourceChannel") == "native_form_layout_button"
            ]
            system_users = self.env.ref("smart_construction_core.action_sc_runtime_user_management")
            # Compare against Odoo's effective form for this actor, including
            # inherited entries and group filtering. Never mirror the menu here.
            effective = actor_company.get_view(view_id=menu.action.view_id.id, view_type="form")
            form = etree.fromstring(effective["arch"].encode())
            expected = []
            for node in form.xpath(".//sheet//button[not(ancestor::field) and @type and @name]"):
                kind, name = node.get("type"), node.get("name")
                if kind == "object":
                    self.assertTrue(callable(getattr(actor_company, name, None)), name)
                elif kind == "action":
                    self.assertTrue(actor_env["ir.actions.actions"].browse(int(name)).exists(), name)
                else:
                    continue
                expected.append((kind, name))
            self.assertTrue(expected)
            self.assertCountEqual(settings_entries, expected)
            layout_rule = next(row["rule"] for row in native_buttons if row["name"] == "action_sc_document_layout")
            self._assert_document_layout(actor_company, ordinary, layout_rule, menu, settings_target["scene_key"])
            event_menu = self.env.ref("smart_construction_core.menu_business_role_event")
            event_contract = ProductCapabilityContractFacts._contract_for(
                self, chinese_company.env, event_menu.action, event_menu, "tree",
            )
            event_labels = event_contract["layoutContract"]["listProfile"]["column_labels"]
            self.assertEqual(event_labels["create_date"], "创建时间")
            self.assertEqual(event_labels["company_id"], "所属公司")

            system_user_contract = ProductCapabilityContractFacts._contract_for(
                self, actor_env, system_users, None, "tree",
            )
            system_user_params = system_user_contract["dataContract"]["dataSource"]["primary"]["params"]
            self.assertFalse(system_user_params.get("context_raw"))
            self.assertIs(system_user_params["context"]["active_test"], False)
            self.assertIs(system_user_params["context"]["delete"], False)
            self.assertIs(system_user_params["context"]["sc_runtime_user_management"], True)
            self.assertIn("company_id", system_user_contract["layoutContract"]["listProfile"]["hidden_columns"])
            company_status = next(
                row for row in system_user_contract["statusContract"]["widgetStatus"]
                if row["widgetId"] == "field.company_id"
            )
            self.assertTrue(company_status["visible"])
            self.assertNotEqual(company_status["auth"], "none")
            managed_users = actor_env["res.users"].with_context(sc_runtime_user_management=True)
            self.assertFalse(managed_users.env.su)
            admin_row, reviewer_row, ordinary_row = managed_users.browse(
                [admin.id, reviewer.id, ordinary.id],
            ).read(["sc_runtime_admin_position"])
            self.assertEqual(admin_row["sc_runtime_admin_position"], "business_config_admin")
            self.assertFalse(reviewer_row["sc_runtime_admin_position"])
            self.assertFalse(ordinary_row["sc_runtime_admin_position"])
            self.assertFalse(managed_users.new({}).sc_runtime_admin_position)
            self.assertEqual(admin.sc_business_role_authorization_state, "none")

            target = managed_users.browse(ordinary.id)
            follower_params = {"model": "res.users", "res_id": ordinary.id}
            company_scope = {"company_id": company.id}

            def read_followers(context):
                self.assertFalse(actor_env.su)
                return ChatterFollowersListHandler(
                    actor_env, context=context, payload={"params": follower_params},
                ).handle()

            active_followers = read_followers(company_scope)
            self.assertIsInstance(active_followers, tuple, active_followers)
            with self.env.cr.savepoint() as inactive_fixture:
                ordinary.write({"active": False})
                # Use the actual employee action and the same non-sudo actor for both reads.
                employee_menu = self.env.ref("smart_construction_core.menu_sc_employee_management")
                employee_action = employee_menu.action
                users = actor_env[employee_action.res_model]
                domain = [("id", "=", ordinary.id)]
                self.assertFalse(users.with_context(active_test=True).search(domain))
                visible = users.with_context(**ast.literal_eval(employee_action.context)).search(
                    ast.literal_eval(employee_action.domain) + domain,
                )
                self.assertEqual(visible.ids, ordinary.ids)
                profile = ProductCapabilityContractFacts._contract_for(
                    self, actor_env, employee_action, employee_menu, "form", record_id=ordinary.id,
                )
                ProductCapabilityContractFacts._assert_contract_record_identity(
                    profile, model=users._name, record_id=ordinary.id, render_profile="readonly",
                )
                request = {"params": {"model": users._name, "res_id": ordinary.id, "scope": "activity"}}
                result = ChatterTimelineHandler(
                    actor_env, context={"company_id": company.id}, payload=request,
                ).handle()
                self.assertIsInstance(result, tuple, result)
                self.assertEqual(result[0]["counts"]["messages"], actor_env["mail.message"].search_count([
                    ("model", "=", users._name), ("res_id", "=", ordinary.id),
                ]))
                denied = ChatterTimelineHandler(
                    actor_env, context={"company_id": self.env.company.id}, payload=request,
                ).handle()
                self.assertEqual(denied["code"], 404)
                inactive_followers = read_followers(company_scope)
                self.assertIsInstance(inactive_followers, tuple, inactive_followers)
                self.assertEqual(inactive_followers[0]["items"], active_followers[0]["items"])
                self.assertFalse(inactive_followers[0]["can_follow"])
                self.assertFalse(inactive_followers[0]["can_unfollow"])
                denied_followers = read_followers({"company_id": self.env.company.id})
                self.assertEqual(denied_followers["error"]["code"], "PROJECT_SCOPE_DENIED")
                denied_update = ChatterFollowersUpdateHandler(
                    actor_env, context=company_scope, payload={"params": {**follower_params, "action": "follow"}},
                ).handle()
                self.assertEqual(denied_update["error"]["code"], "PROJECT_SCOPE_DENIED")
                print("ARCHIVED_RECORD_FOLLOWERS=active_archived_read_company_and_update_denied", flush=True)
                request_context = _ui_data_source_extra_params({
                    "context": {"default_user_id": ordinary.id},
                    "context_raw": repr({"default_user_id": ordinary.id}),
                    "native_action_context_raw": "{'active_test': not user.active, 'default_user_id': uid}",
                }, {})
                filter_env = managed_users.with_context(active_ids=[ordinary.id, admin.id]).env
                records, meta = ApiDataHandler(filter_env).handle(params={
                    **request_context,
                    "op": "list",
                    "model": "res.users",
                    "fields": ["login"],
                    "domain": [("id", "in", [ordinary.id, reviewer.id, admin.id])],
                    "domain_raw": repr([("id", "!=", admin.id)]),
                    "filter_domain_raw": [
                        repr(["|", ("id", "=", ordinary.id), ("id", "=", admin.id)]),
                        "[('id', 'in', active_ids)]",
                    ],
                    "filter_context": [
                        "{'active_test': True, 'lang': user.lang}",
                        "{}",
                        {"active_test": True},
                        "{'active_test': not user.active}",
                    ],
                })
                self.assertEqual([row["id"] for row in records["records"]], ordinary.ids)
                self.assertTrue(meta["context_raw_applied"])
                self.assertTrue(meta["domain_raw_applied"])
                self._assert_saved_list_domain_roundtrip(filter_env, ordinary, reviewer, admin)
                inactive_fixture.rollback()
            role_action = target.action_sc_manage_business_roles()
            self.assertEqual(role_action["domain"], [("user_id", "=", ordinary.id)])
            self.assertEqual(role_action["context"]["default_user_id"], ordinary.id)
            self.assertEqual(target.action_sc_manage_business_roles()["activity_scope"], role_action["activity_scope"])
            large_scope = list(range(1_000_000_000, 1_000_000_040))
            activity_scope = target._sc_role_assignment_activity_scope(company.id, large_scope)
            self.assertLessEqual(len(activity_scope), 128)
            self.assertEqual(
                activity_scope,
                target._sc_role_assignment_activity_scope(company.id, [*reversed(large_scope), large_scope[0]]),
            )
            self.assertNotEqual(
                activity_scope, managed_users.browse(reviewer.id)._sc_role_assignment_activity_scope(company.id, large_scope),
            )
            self.assertNotEqual(
                activity_scope, target._sc_role_assignment_activity_scope(large_scope[0], large_scope),
            )
            self.assertNotEqual(
                activity_scope, target._sc_role_assignment_activity_scope(company.id, large_scope[1:]),
            )
            company_button = next(
                button for button in native_buttons
                if button["name"] == "action_sc_open_enterprise_profile"
            )
            rule = company_button["rule"]
            opened = ExecuteButtonHandler(
                env=actor_env,
                su_env=self.env,
                context={"allowed_company_ids": company.ids},
                payload={
                    "meta": {
                        "action_id": menu.action.id,
                        "menu_id": menu.id,
                        "scene_key": settings_target["scene_key"],
                    },
                    "params": {
                        "model": company._name,
                        "res_id": company.id,
                        "button": {
                            "type": company_button["type"],
                            "name": company_button["name"],
                            "action_id": rule["actionId"],
                            "backend_identity": rule["backendIdentity"],
                            "source_widget_id": rule["sourceWidgetId"],
                            "source_channel": rule["sourceChannel"],
                        },
                    },
                },
            ).handle()
            self.assertTrue(opened["ok"], opened.get("error"))
            effect = opened["data"]["effect"]
            self.assertEqual(effect["type"], "navigate")
            target = effect["target"]["entry_target"]
            self.assertEqual(target["record_entry"]["record_id"], company.id)
            self.assertEqual(target["record_entry"]["entry_intent"], "explicit_edit")
            self.assertEqual(target["compatibility_refs"]["action_id"], profile_action["id"])

            Role = self.env["sc.business.role"].sudo()
            project_manager_role = Role.search([
                ("company_id", "=", company.id),
                ("code", "=", "pm"),
            ], limit=1)
            project_member_role = Role.search([
                ("company_id", "=", company.id),
                ("code", "=", "project_member"),
            ], limit=1)
            for role in (
                project_manager_role,
                project_member_role,
            ):
                self.assertTrue(role)
                self.assertEqual(role.state, "enabled")
                self.assertTrue(role.current_version_id)
                self.assertEqual(
                    role.current_version_id.state,
                    "published",
                )

            employee_count = self.env["hr.employee"].sudo().search_count(
                [("company_id", "=", company.id)]
            )
            Users = self.env["res.users"].with_user(admin).with_context(
                allowed_company_ids=company.ids,
                company_id=company.id,
                sc_runtime_user_management=True,
                sc_default_initial_password="p0-synthetic-secret",
            )
            created_project_manager = Users.create({
                "name": "P0 project manager",
                "login": "p0.project.manager",
                "email": "p0-project-manager@example.test",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "sc_business_role_selection_ids": [
                    (6, 0, project_manager_role.ids),
                ],
            })
            project_manager_user = self.env[
                "res.users"
            ].sudo().browse(created_project_manager.id)
            assignment = self.env[
                "sc.user.role.assignment"
            ].sudo().search([
                ("user_id", "=", project_manager_user.id),
                ("role_id", "=", project_manager_role.id),
            ], limit=1)
            self.assertTrue(assignment)
            self.assertEqual(assignment.state, "active")
            self.assertIn(
                project_manager_role,
                project_manager_user.sc_business_role_ids,
            )
            self.assertEqual(
                project_manager_user.sc_business_role_authorization_state,
                "active",
            )
            self.assertFalse(project_manager_user.employee_id)

            Change = self.env["sc.business.role.change"].sudo()
            changes_before = Change.search_count([
                ("assignment_ids", "in", assignment.ids),
                ("role_id", "=", project_manager_role.id),
                ("operation", "=", "grant"),
            ])
            self.env["res.users"].with_user(admin).browse(
                project_manager_user.id
            ).with_context(
                allowed_company_ids=company.ids,
                company_id=company.id,
                sc_runtime_user_management=True,
            ).write({
                "sc_business_role_codes": project_manager_role.code,
            })
            self.assertEqual(
                Change.search_count([
                    ("assignment_ids", "in", assignment.ids),
                    ("role_id", "=", project_manager_role.id),
                    ("operation", "=", "grant"),
                ]),
                changes_before,
                "an already active role must not create another grant batch",
            )

            duplicate_count = self.env[
                "res.users"
            ].sudo().search_count([
                ("login", "=", project_manager_user.login),
            ])
            self.assertEqual(duplicate_count, 1)
            with TestCase.assertRaises(self, (UserError, UniqueViolation)):
                with self.env.cr.savepoint():
                    duplicate = Users.create({
                        "name": "P0 duplicate project manager",
                        "login": project_manager_user.login,
                        "company_id": company.id,
                        "company_ids": [(6, 0, company.ids)],
                    })
                    duplicate.flush_recordset()
            self.assertEqual(
                self.env["res.users"].sudo().search_count([
                    ("login", "=", project_manager_user.login),
                ]),
                1,
            )

            with self.assertRaises(ValidationError):
                Users.create({
                    "name": "P0 invalid role user",
                    "login": "p0.invalid.role.user",
                    "company_id": company.id,
                    "company_ids": [(6, 0, company.ids)],
                    "sc_business_role_codes": "p0.role.does.not.exist",
                })
            self.assertFalse(self.env["res.users"].sudo().with_context(
                active_test=False
            ).search([
                ("login", "=", "p0.invalid.role.user"),
            ]))

            rows = [
                ["p0.import.no.role", "P0 imported user without role", "p0-no-role@example.test",
                 "imported-contact-mobile", "True", "", "", ""],
                ["p0.import.multiple.roles", "P0 imported user with multiple roles",
                 "p0-multiple-roles@example.test", "", "True", "", "",
                 f"{project_manager_role.code},{project_member_role.code}"],
            ]
            mail = self.env["mail.mail"].sudo()
            import_email_domain = ["|", ("email_to", "ilike", rows[0][2]), ("email_to", "ilike", rows[1][2])]
            validation = import_users("validate", rows, "r1-new-users")
            self.assertTrue(validation.get("ok"), str(validation))
            self.assertTrue(validation["data"]["valid"], str(validation["data"]["messages"]))
            self.assertTrue(validation["data"]["dry_run"])
            self.assertNotIn("账号已保存", str(validation["data"]["messages"]))
            self.assertFalse(mail.search_count(import_email_domain))
            self.assertFalse(Users.search([("login", "in", [row[0] for row in rows])]))
            execution = import_users("execute", rows, "r1-new-users")
            self.assertTrue(execution.get("ok"), str(execution))
            import_result = execution["data"]
            self.assertTrue(import_result["valid"], str(import_result["messages"]))
            self.assertFalse(import_result["dry_run"])
            self.assertEqual(mail.search_count(import_email_domain + [("state", "=", "outgoing")]), 2)
            replay = import_users("execute", rows, "r1-new-users")
            self.assertTrue(replay["data"]["idempotent_replay"])
            self.assertEqual(mail.search_count(import_email_domain), 2)
            imported = self.env["res.users"].sudo().browse(
                import_result["ids"]
            ).exists()
            self.assertEqual(len(imported), 2)
            no_role_user = imported.filtered(
                lambda user: user.login == "p0.import.no.role"
            )
            multi_role_user = imported.filtered(
                lambda user: (
                    user.login == "p0.import.multiple.roles"
                )
            )
            self.assertTrue(no_role_user)
            self.assertTrue(multi_role_user)
            self._assert_native_user_mobile_delivery(no_role_user, rows[0][3], actor_env)
            old_template = ["phone" if column == "mobile" else column for column in template_columns]
            old_email = "legacy-mobile-import@example.test"
            for phase in ("validate", "execute"):
                rejected = import_users(
                    phase,
                    [["legacy.mobile.import", "Old template", old_email, "legacy-contact-mobile", "True", "", "", ""]],
                    f"legacy-mobile-{phase}", old_template,
                )
                self.assertFalse(rejected["ok"], rejected)
                self.assertEqual(rejected["code"], 400)
                self.assertIn("下载新版系统用户导入模板", rejected["error"]["message"])
                self.assertFalse(Users.search_count([("login", "=", "legacy.mobile.import")]))
                self.assertFalse(mail.search_count([("email_to", "ilike", old_email)]))
            self.assertEqual(
                no_role_user.sc_business_role_authorization_state,
                "none",
            )
            self.assertEqual(
                multi_role_user.sc_business_role_authorization_state,
                "active",
            )
            self.assertEqual(
                set(multi_role_user.sc_business_role_ids.ids),
                {
                    project_manager_role.id,
                    project_member_role.id,
                },
            )
            for user in imported:
                self.assertTrue(user.partner_id.signup_token)
                self.assertTrue(user.partner_id.signup_expiration)
            self.assertEqual(len(set(imported.partner_id.mapped("signup_token"))), 2)

            scope = json.loads(os.environ.get("SC_NATIVE_FIELD_SCOPE") or "null") or {}
            if any(
                row["model"] == "res.users" and row["field"] in {"login", "name", "email"}
                and "native_fallback" in row.get("removed_field_result", {})
                for module in scope.get("modules", []) for row in module["fields"]
            ):
                self._assert_native_user_contact_delivery(no_role_user, rows[0][:3], actor_env)

            import_messages = " ".join(
                str(message.get("message") or "")
                for message in import_result.get("messages") or []
                if message.get("type") == "info"
            )
            for user in imported:
                self.assertIn(user.login, import_messages)

            with self.subTest("managed import accepts only the role-code mapping"):
                effects = {
                    name: self.env[name].sudo().with_context(active_test=False)
                    for name in (
                        "res.users",
                        "sc.user.role.assignment",
                        "sc.business.role.change",
                        "tier.review",
                        "mail.mail",
                    )
                }

                def authorization_facts():
                    user = no_role_user
                    user.invalidate_recordset()
                    return {
                        "groups": user.groups_id.ids,
                        "sources": deepcopy(user.sc_group_authority_state),
                        "roles": user.sc_business_role_ids.ids,
                        "records": {name: model.search_count([]) for name, model in effects.items()},
                    }

                before = authorization_facts()
                form = self.env.ref("smart_construction_core.view_sc_runtime_user_form")
                form_arch, _ = Users._get_view(form.id, "form")
                self.assertEqual(len(form_arch.xpath("//field[@name='login']")), 1)
                self.assertFalse(form_arch.xpath("//field[@name='sc_runtime_source_login']"))
                legacy_group_fields = Users.fields_get([
                    "sc_user_role_group_ids", "sc_user_permission_group_ids",
                ])
                self.assertEqual(set(legacy_group_fields), {"sc_user_role_group_ids"})
                self.assertTrue(legacy_group_fields["sc_user_role_group_ids"]["readonly"])
                for field_name in ("sc_user_role_group_ids", "sc_user_permission_group_ids"):
                    with self.subTest(field=field_name):
                        with self.assertRaisesRegex(ValidationError, "企业角色授权"):
                            no_role_user.with_env(Users.env).write({field_name: [(4, internal_group.id)]})
                        self.assertEqual(authorization_facts(), before)
                with self.assertRaisesRegex(ValidationError, "sc_business_role_codes"):
                    Users.load(["login", "sc_user_role_group_ids"], [["r2.native.mapping", ""]])
                self.assertEqual(authorization_facts(), before)
                for field_path in (
                    "sc_business_role_selection_ids/.id",
                    "sc_business_role_ids/id",
                    "sc_user_role_group_ids:id",
                    "sc_user_permission_group_ids.id",
                    "groups_id",
                    f"in_group_{internal_group.id}",
                    f"sel_groups_{internal_group.id}_{config_group.id}",
                ):
                    with self.subTest(field=field_path):
                        for phase in ("validate", "execute"):
                            reply = import_users(
                                phase,
                                [["r2.import.denied", "R2 mapping check", "r2-mapping@example.test", ""]],
                                f"r2-{phase}-{field_path}",
                                ["login", "name", "email", field_path],
                            )
                            self.assertFalse(reply["ok"], str(reply))
                            self.assertEqual(reply["code"], 400, str(reply))
                            self.assertIn("sc_business_role_codes", reply["error"]["message"])

                        reply = import_users(
                            "execute",
                            [[no_role_user.id, ""]],
                            f"r2-update-{field_path}",
                            [".id", field_path],
                        )
                        self.assertFalse(reply["ok"], str(reply))
                        self.assertEqual(reply["code"], 400, str(reply))
                        self.assertIn("sc_business_role_codes", reply["error"]["message"])
                        self.assertEqual(authorization_facts(), before)

            Roles = self.env["sc.business.role"].sudo()
            custom = Roles.create({
                "name": "R1 custom import role",
                "code": "r1_custom_import_role",
                "company_id": company.id,
            })
            self.env["sc.business.role.version"].sudo().create({
                "role_id": custom.id,
                "capability_group_line_ids": [(0, 0, {
                    "group_xmlid": "smart_construction_core.group_sc_cap_project_read",
                })],
            }).action_publish()
            Roles.import_product_default_roles(company_ids=company.ids, role_codes=["experience"])
            other_company = self.env["res.company"].create({"name": "R1 secondary import tenant"})
            BusinessTransactionCase.register_business_company(other_company, tenant_key="r1-secondary")
            Roles.import_product_default_roles(company_ids=other_company.ids, role_codes=["pm"])
            plan = self.env["sc.subscription.plan"].sudo().create({
                "name": "R1 multi-company import fixture",
                "code": "r1-company-import",
                "multi_company_enabled": True,
            })
            self.env["sc.subscription"].sudo().create({
                "company_id": company.id,
                "plan_id": plan.id,
                "state": "active",
            })
            outside_user = self.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name": "R1 system user outside the initial company scope",
                "login": "r1.system.user.outside",
                "company_id": other_company.id,
                "company_ids": [(6, 0, other_company.ids)],
                "groups_id": [(6, 0, internal_group.ids)],
            })
            maintainable_domain = [
                ("id", "=", outside_user.id), ("sc_runtime_company_maintainable", "=", True),
            ]
            self.assertFalse(managed_users.search(maintainable_domain))
            admin.sudo().write({"company_ids": [(4, other_company.id)]})
            self.assertIn(other_company.id, admin._sc_authorized_company_ids())
            multi_company_env = actor_env(context={
                **actor_env.context,
                "allowed_company_ids": company.ids + other_company.ids,
            })
            cross_company_users = multi_company_env["res.users"].with_context(
                allowed_company_ids=other_company.ids + company.ids,
                company_id=other_company.id,
                sc_runtime_user_management=True,
            )
            cross_company_admin, = cross_company_users.browse(admin.id).read(["sc_runtime_admin_position"])
            self.assertEqual(cross_company_admin["sc_runtime_admin_position"], "business_config_admin")
            self.assertEqual(cross_company_users.search(maintainable_domain).ids, outside_user.ids)
            outside_row, = cross_company_users.browse(outside_user.id).read(["sc_runtime_admin_position"])
            self.assertFalse(outside_row["sc_runtime_admin_position"])
            for index, role_code in enumerate((custom.code, "experience")):
                login = f"r1.import.rejected.{index}"
                rejected = import_users("execute", [
                    [login, "R1 rejected user", f"{login}@example.test", "", "True", "", "", role_code],
                ], f"r1-rejected-role-{index}")
                self.assertFalse(rejected.get("data", {}).get("valid"), str(rejected))
                self.assertFalse(Users.search([("login", "=", login)]))
            rejected = import_users("execute", [
                ["r1.import.other.company", "R1 other company user", "r1-other-company@example.test",
                 "", "True", "", "", project_manager_role.code, other_company.id],
            ], "r1-rejected-company", template_columns + ["company_id/.id"], env=multi_company_env)
            self.assertFalse(rejected.get("data", {}).get("valid"), str(rejected))
            self.assertFalse(Users.search([("login", "=", "r1.import.other.company")]))

            batch_users = Users.create([
                {
                    "name": "P0 batch role user %s" % index,
                    "login": "p0.batch.role.user.%s" % index,
                    "company_id": company.id,
                    "company_ids": [(6, 0, company.ids)],
                    "sc_business_role_codes": project_member_role.code,
                }
                for index in range(51)
            ])
            batch_assignments = self.env[
                "sc.user.role.assignment"
            ].sudo().search([
                ("user_id", "in", batch_users.ids),
                ("role_id", "=", project_member_role.id),
            ])
            self.assertEqual(len(batch_assignments), 51)
            self.assertEqual(
                set(batch_assignments.mapped("state")),
                {"active"},
            )
            batch_changes = Change.search([
                ("assignment_ids", "in", batch_assignments.ids),
                ("role_id", "=", project_member_role.id),
                ("operation", "=", "grant"),
            ])
            self.assertEqual(
                sorted(len(change.assignment_ids) for change in batch_changes),
                [1, 50],
            )
            self.assertEqual(
                set(batch_changes.assignment_ids.ids),
                set(batch_assignments.ids),
            )

            project_manager_env = self.env(
                user=project_manager_user.id,
                context={
                    **self.env.context,
                    "allowed_company_ids": company.ids,
                    "company_id": company.id,
                },
            )
            project = project_manager_env["project.project"].create({
                "name": "P0 project manager initiation",
                "company_id": company.id,
                "user_id": project_manager_user.id,
            })
            project.action_sc_submit()
            project.invalidate_recordset()
            self.assertEqual(project.sc_approval_state, "approved")

            managed_user = no_role_user.with_env(Users.env)
            managed_user.write({"sc_project_member_assignment_ids": [(0, 0, {
                "project_id": project.id,
                "source": "manual",
            })]})
            membership = actor_env["sc.project.member.assignment"].search([
                ("user_id", "=", no_role_user.id),
                ("project_id", "=", project.id),
            ])
            self.assertEqual(len(membership), 1)
            self.assertIn(no_role_user.partner_id, project.message_partner_ids)
            managed_user.write({
                "sc_project_member_assignment_ids": [(1, membership.id, {"active": False})],
            })
            self.assertFalse(membership.active)
            self.assertNotIn(no_role_user.partner_id, project.message_partner_ids)

            role_assignment = actor_env["sc.user.role.assignment"].search([
                ("user_id", "=", multi_role_user.id),
                ("role_id", "=", project_member_role.id),
            ])
            independent_group = self.env["res.groups"].sudo().create({
                "name": "Synthetic independent role-revocation witness",
            })
            secured_user = multi_role_user.sudo()
            secured_user.write({"groups_id": [(4, independent_group.id)]})
            original_sources = deepcopy(secured_user.sc_group_authority_state["sources"])
            revoked_source = role_assignment._source()
            self.assertIn(revoked_source, original_sources)
            self.assertIn(independent_group.id, original_sources["native"])
            original_epoch = secured_user.token_version

            role_assignment.action_revoke()
            secured_user.invalidate_recordset()
            self.assertEqual(role_assignment.state, "revoked")
            self.assertEqual(secured_user.sc_business_role_ids, project_manager_role)
            self.assertEqual(
                secured_user.sc_business_role_authorization_state,
                "mixed",
            )
            self.assertIn(
                "%s：已撤销" % project_member_role.name,
                secured_user.sc_business_role_authorization_summary,
            )
            self.assertIn(
                "%s：已生效" % project_manager_role.name,
                secured_user.sc_business_role_authorization_summary,
            )
            self.assertEqual(secured_user.sc_group_authority_state["sources"], {
                name: roots for name, roots in original_sources.items() if name != revoked_source
            })
            self.assertIn(independent_group, secured_user.groups_id)
            self.assertGreater(secured_user.token_version, original_epoch)

            self.assertEqual(
                self.env["hr.employee"].sudo().search_count([
                    ("company_id", "=", company.id),
                ]),
                employee_count,
                "system-user creation and project initiation must not create employees",
            )

            Policy = self.env["sc.approval.policy"].sudo()
            self.assertFalse(
                Policy.is_approval_required(
                    "sc.business.role.change",
                    company=company,
                )
            )
            Policy.create({
                "name": "P0 role authorization approval",
                "code": "p0_role_authorization_approval",
                "target_model": "sc.business.role.change",
                "company_id": company.id,
                "approval_required": True,
                "mode": "single",
                "step_ids": [(0, 0, {
                    "name": "P0 authorization reviewer",
                    "sequence": 1,
                    "approval_scope_key": "finance_manager",
                })],
            })
            pending_user_record = Users.create({
                "name": "P0 pending project manager",
                "login": "p0.pending.project.manager",
                "company_id": company.id,
                "company_ids": [(6, 0, company.ids)],
                "sc_business_role_codes": project_manager_role.code,
            })
            pending_user = self.env["res.users"].sudo().browse(
                pending_user_record.id
            )
            pending_assignment = self.env[
                "sc.user.role.assignment"
            ].sudo().search([
                ("user_id", "=", pending_user.id),
                ("role_id", "=", project_manager_role.id),
            ], limit=1)
            self.assertTrue(pending_assignment)
            self.assertEqual(pending_assignment.state, "draft")
            pending_change = Change.search([
                ("assignment_ids", "in", pending_assignment.ids),
                ("role_id", "=", project_manager_role.id),
                ("operation", "=", "grant"),
            ], order="id desc", limit=1)
            self.assertTrue(pending_change)
            self.assertTrue(pending_change.review_ids)
            pending_assignment.invalidate_recordset()
            pending_user.invalidate_recordset()
            self.assertEqual(
                pending_assignment.role_configuration_state,
                "未生效；授权审批中",
            )
            self.assertEqual(
                pending_user.sc_business_role_authorization_state,
                "pending",
            )
            self.assertIn(
                "%s：未生效；授权审批中" % project_manager_role.name,
                pending_user.sc_business_role_authorization_summary,
            )
            preview = Change.with_env(actor_env).create({
                "name": "New preview must not replace in-flight approval",
                "role_id": project_manager_role.id,
                "operation": "grant",
                "assignment_ids": [(6, 0, pending_assignment.ids)],
            })
            preview.action_preview()
            self.assertFalse(preview.approval_progress_text)
            pending_user.invalidate_recordset()
            pending_assignment.invalidate_recordset(["role_configuration_state"])
            self.assertEqual(pending_assignment.role_configuration_state, "未生效；授权审批中")
            self.assertIn("授权审批中", pending_user.sc_business_role_authorization_summary)

            Assignments = actor_env["sc.user.role.assignment"]
            mixed_role = project_member_role.with_env(actor_env)
            first_grant = Assignments.create({
                "role_id": mixed_role.id,
                "user_id": ordinary.id,
            })
            mixed = (first_grant | role_assignment).action_activate()
            batch = Change.browse(mixed["res_id"])
            self.assertTrue(batch.review_ids)
            self.assertEqual(batch.approval_progress_text, "审批中")
            self.assertEqual(first_grant.role_configuration_state, "未生效；授权审批中")
            self.assertEqual(role_assignment.role_configuration_state, "已撤销；重新授权审批中")

            from .test_product_capability_contract_matrix import ProductCapabilityContractFacts
            self_assignment = Assignments.sudo().create({
                "role_id": mixed_role.id,
                "user_id": admin.id,
            })
            for xmlid in ("view_user_role_assignment_form", "view_sc_user_business_role_assignment_form"):
                view = self.env.ref("smart_construction_core." + xmlid)
                native = view._get_combined_arch()
                self.assertIn("本人历史记录可查看", " ".join(native.itertext()))
                for record, visible in ((self_assignment, False), (first_grant, True)):
                    native_record = record.with_env(actor_env).with_context(uid=admin.id)
                    names = {
                        row["name"]
                        for row in ProductCapabilityContractFacts._native_buttons(
                            view, actor=actor_env, record=native_record,
                        )
                    }
                    self.assertEqual("action_activate" in names, visible, (xmlid, record.id))
            with self.env.cr.savepoint() as cross_company:
                pending_user.write({
                    "company_id": other_company.id,
                    "company_ids": [(4, other_company.id)],
                })
                self.assertEqual(pending_user.company_id, other_company)
                pending_assignment.invalidate_recordset(["role_configuration_state"])
                self.assertEqual(
                    pending_assignment.role_configuration_state,
                    "未生效；授权审批中",
                )
                cross_company.rollback()
            pending_change.with_user(reviewer).with_context(
                allowed_company_ids=company.ids,
                company_id=company.id,
            ).reject_tier()
            pending_change.invalidate_recordset()
            pending_assignment.invalidate_recordset()
            pending_user.invalidate_recordset()
            self.assertTrue(pending_user.exists())
            self.assertEqual(pending_assignment.state, "draft")
            self.assertEqual(
                pending_assignment.role_configuration_state,
                "未生效；授权已驳回",
            )
            self.assertNotIn(
                project_manager_role,
                pending_user.sc_business_role_ids,
            )
            self.assertEqual(
                pending_user.sc_business_role_authorization_state,
                "rejected",
            )
            self.assertIn(
                "%s：未生效；授权已驳回" % project_manager_role.name,
                pending_user.sc_business_role_authorization_summary,
            )

            cases = (
                ("manager_first", (project_manager_role, project_member_role), True),
                ("member_first", (project_member_role, project_manager_role), True),
                ("mixed", (project_manager_role, project_member_role), False),
            )
            candidates = Users.create([
                {
                    "name": f"R1 approvals {key}",
                    "login": f"r1.approvals.{key}",
                    "sc_business_role_codes": f"{project_manager_role.code},{project_member_role.code}",
                }
                for key, _, _ in cases
            ])
            candidates = self.env["res.users"].sudo().browse(candidates.ids)
            Assignment = self.env["sc.user.role.assignment"].sudo()
            assignments = Assignment.search([
                ("user_id", "in", candidates.ids),
                ("role_id", "in", (project_manager_role | project_member_role).ids),
            ])
            grants_domain = [("assignment_ids", "in", assignments.ids), ("operation", "=", "grant")]
            grants = Change.search(grants_domain)
            self.assertEqual(len(grants), 2)
            self.assertTrue(all(grant.review_ids for grant in grants))
            original_reviews = grants.review_ids
            retry = import_users("execute", [
                [candidates[0].id, project_manager_role.code],
                [candidates[2].id, project_member_role.code],
            ], "r1-pending-role-retry", [".id", "sc_business_role_codes"])
            self.assertTrue(retry.get("ok"), str(retry))
            self.assertTrue(retry["data"]["valid"], str(retry["data"]["messages"]))
            self.assertEqual(Change.search(grants_domain).review_ids, original_reviews)

            # Use separate submissions for distinct approval orders.
            for key, ordered_roles, approve_second in cases:
                candidate = Users.create({
                    "name": f"R1 approval order {key}",
                    "login": f"r1.approval.order.{key}",
                    "sc_business_role_codes": f"{project_manager_role.code},{project_member_role.code}",
                })
                candidate = self.env["res.users"].sudo().browse(candidate.id)
                ordered_grants = [
                    Change.search([
                        ("assignment_ids", "in", Assignment.search([
                            ("user_id", "=", candidate.id),
                            ("role_id", "=", role.id),
                        ]).ids),
                        ("operation", "=", "grant"),
                    ], limit=1)
                    for role in ordered_roles
                ]
                first, second = [
                    grant.with_user(reviewer).with_context(allowed_company_ids=company.ids)
                    for grant in ordered_grants
                ]
                first.validate_tier()
                if approve_second:
                    second.validate_tier()
                else:
                    second.reject_tier()
                candidate.invalidate_recordset()
                self.assertEqual(first.state, "done")
                if approve_second:
                    self.assertEqual(second.state, "done", second.result_text)
                    self.assertEqual(candidate.sc_business_role_authorization_state, "active")
                else:
                    self.assertEqual(second.validation_status, "rejected")
                    self.assertEqual(candidate.sc_business_role_ids, ordered_roles[0])
                    self.assertEqual(candidate.sc_business_role_authorization_state, "mixed")

            self.assertEqual(
                self.env["hr.employee"].sudo().search_count([
                    ("company_id", "=", company.id),
                ]),
                employee_count,
            )
        finally:
            fixture.rollback()
            self.env.invalidate_all()

        return {
            "enterprise_settings_entries": True,
            "enterprise_profile_maintenance": True,
            "system_user_role_creation": True,
            "system_user_role_import": True,
            "system_user_role_batch_limit": True,
            "system_user_role_approval": True,
            "no_employee_auto_create": True,
            "project_initiation_after_role_assignment": True,
        }

    def _assert_document_layout(self, admin_company, ordinary, rule, menu, scene):
        from io import BytesIO
        from PIL import Image
        from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler

        self.assertEqual(rule.get("required_params"), ["document_layout"], rule)
        self.assertTrue(rule["allowed"] and rule["enabled"])
        def execute(operation, **values):
            response = ExecuteButtonHandler(
                env=admin_company.env, su_env=self.env,
                context={"allowed_company_ids": admin_company.ids},
                payload={
                    "meta": {"action_id": menu.action.id, "menu_id": menu.id, "scene_key": scene},
                    "params": {
                        "model": "res.company", "res_id": admin_company.id,
                        "button": {
                            "type": "object", "name": "action_sc_document_layout",
                            "action_id": rule["actionId"], "backend_identity": rule["backendIdentity"],
                            "source_widget_id": rule["sourceWidgetId"], "source_channel": rule["sourceChannel"],
                        },
                        "action_params": {"document_layout": {"operation": operation, "values": values}},
                    },
                },
            ).handle()
            self.assertTrue(response["ok"], response.get("error"))
            return response["data"]["result"]["raw_action"]["params"]

        with self.env.cr.savepoint() as fixture:
            original = admin_company.sudo()
            before = original.read(["logo", "report_header", "report_footer", "company_details", "font",
                                    "primary_color", "layout_background", "external_report_layout_id", "paperformat_id"])
            with self.assertRaises(AccessError):
                admin_company.with_user(ordinary).action_sc_document_layout({"operation": "save"})
            with self.assertRaises(AccessError):
                self.env.company.with_env(admin_company.env).action_sc_document_layout({"operation": "save"})
            for change in ({"company_id": self.env.company.id}, {"external_report_layout_id": 1},
                           {"primary_color": "not a color"}, {"report_layout_id": -1}, {"logo": "invalid"}):
                with self.assertRaises(ValidationError):
                    admin_company.action_sc_document_layout({"operation": "save", "values": change})
            opened = execute("open")
            fields = {row["name"]: row for row in opened["fields"]}
            self.assertEqual(len(fields["report_layout_id"]["choices"]), 4)
            self.assertEqual(fields["primary_color"]["widget"], "color")
            buffer = BytesIO()
            Image.new("RGB", (80, 36), (25, 94, 172)).save(buffer, "PNG")
            image = base64.b64encode(buffer.getvalue()).decode()
            draft = dict(primary_color="#154586", secondary_color="#3870B1", font="Roboto",
                         logo=image, report_header="测试企业标语", report_footer="正式页脚",
                         company_details="测试企业资料", layout_background="Custom", layout_background_image=image)
            preview = execute("preview", **draft)
            self.assertIn("data:font/ttf;base64,", preview["preview"])
            self.assertIn(".container", preview["preview"])
            self.assertNotIn("<link", preview["preview"])
            geometric = execute("preview", layout_background="Geometric")
            self.assertIn("data:image/jpeg;base64,", geometric["preview"])
            self.assertNotIn("/base/static/img/bg_background_template.jpg", geometric["preview"])
            self.assertIn("测试企业标语", preview["preview"])
            self.assertIn("正式页脚", preview["preview"])
            self.assertIn("测试企业资料", preview["preview"])
            self.assertIn("#154586", preview["preview"].upper())
            self.assertIn("Roboto", preview["preview"])
            self.assertIn("data:image", preview["preview"])
            self.assertEqual(original.read(list(set(before[0]) - {"id"})), before)
            self.assertEqual(execute("open")["values"], opened["values"])
            with self.assertRaises(ValidationError):
                admin_company.action_sc_document_layout({"operation": "sample", "values": draft})
            for key, label in fields["report_layout_id"]["choices"]:
                with self.subTest(layout=label):
                    self.assertTrue(execute("save", report_layout_id=key, **draft)["saved"])
                    after = execute("open")
                    self.assertEqual(after["values"]["report_layout_id"], key)
                    self.assertIn(original.external_report_layout_id.key.split(".")[-1].replace("external_layout", "o_report_layout"), after["preview"])
                    for field in ("font", "primary_color", "secondary_color", "report_footer", "layout_background"):
                        self.assertEqual(after["values"][field], draft[field])
                    self.assertTrue(after["values"]["logo"] and after["values"]["layout_background_image"])
            # A company may have its own QWeb view without a report.layout row.
            custom = self.env["ir.ui.view"].create({
                "name": "测试企业自有布局", "type": "qweb", "key": "smart_construction_core.test_company_layout",
                "arch": '<t t-name="smart_construction_core.test_company_layout"><t t-call="web.external_layout_boxed"><t t-out="0"/></t></t>',
            })
            self.env["ir.model.data"].create({
                "module": "smart_construction_core", "name": "test_company_layout",
                "model": custom._name, "res_id": custom.id,
            })
            original.write({"external_report_layout_id": custom.id, "report_footer": "<p><strong>自有页脚</strong></p>",
                            "company_details": "<p><em>企业资料</em></p>"})
            untouched = ["external_report_layout_id", "company_details", "report_footer", "report_header",
                         "logo", "layout_background_image", "layout_background", "primary_color", "secondary_color"]
            snapshot = original.read(untouched)
            self.assertIn("o_report_layout_boxed", execute("preview", font="Lato")["preview"])
            self.assertTrue(execute("save", font="Lato")["saved"])
            self.assertEqual(original.font, "Lato")
            self.assertEqual(original.read(untouched), snapshot)
            paper = self.env["report.paperformat"].create({"name": "企业单项纸张验证", "format": "A5"})
            self.assertTrue(execute("save", paperformat_id=paper.id)["saved"])
            self.assertEqual(original.paperformat_id, paper)
            self.assertEqual(original.read(untouched), snapshot)
            self.assertIn("o_report_layout_boxed", execute("open")["preview"])
            print("DOCUMENT_SINGLE_FIELD_ALIGNMENT custom_layout=preserved rich_text=preserved images=preserved")
            print("DOCUMENT_LAYOUT_ALIGNMENT layouts=4 preview=isolated current_company=verified")
            fixture.rollback()

    def _assert_payment_print_contract(self, payment, actor, company):
        from io import BytesIO
        from PyPDF2 import PdfFileReader
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            iter_published_entries, published_route_authority,
        )
        from odoo.addons.smart_core.handlers.file_download import FileDownloadHandler

        self._ensure_published_scenario_fixture()
        env = company.with_user(actor).with_context(allowed_company_ids=company.ids).env
        report = self.env.ref("smart_construction_core.action_report_payment_request")
        menu = self.env.ref("smart_construction_core.menu_sc_user_payment_apply")
        entries = [row for row in iter_published_entries(published_route_authority(env))
                   if row.get("menu_id") == menu.id]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        params = {
            "model": payment._name, "res_id": payment.id, "view_type": "form",
            "report_action_id": report.id, "scene_key": entry["scene_key"],
            "menu_id": menu.id, "action_id": entry["action_id"],
        }

        def download():
            payload = {"intent": "file.download", "params": params}
            return FileDownloadHandler(env, payload=payload).run(payload=payload)

        def contract():
            response = UiContractV2Handler(env).handle({"params": {
                "source_type": "scene_contract", "scene_key": entry["scene_key"],
                "view_type": "form", "record_id": payment.id, "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            }}).to_legacy_dict()
            self.assertTrue(response["ok"], response.get("error"))
            page = response["data"]
            rules = page["actionContract"]["actionRuleList"]
            self.assertTrue(any(rule["intent"] == "window.print" for rule in rules))
            return page, [
                rule["intent"] for rule in rules if rule.get("target", {}).get("report_action_id") == report.id
            ]

        self.assertEqual(contract()[1], [])
        denied = download()
        self.assertEqual(denied.get("code"), 403)
        self.assertNotIn("data", denied)
        actor.write({"groups_id": [(4, self.env.ref(
            "smart_construction_core.group_sc_cap_project_funding_read"
        ).id)]})
        receipt = env[payment._name].with_context(default_type="receive").get_views(
            [(False, "form")], options={"toolbar": True},
        )
        self.assertNotIn(report.id, [item["id"] for item in
                         receipt["views"]["form"]["toolbar"].get("print", [])])
        self.env["payment.request.line"].sudo().with_company(company).create([{
            "request_id": payment.id, "sequence": 11 + i, "legacy_line_id": f"PRINT-{i}",
            "legacy_parent_id": "INIT-DATA-05C-PARENT", "contract_id": payment.contract_id.id,
            "source_document_no": f"结算-{i:03d}", "amount": 10.25, "current_pay_amount": 10.25,
        } for i in range(64)])
        page_contract, actions = contract()
        data = page_contract["dataContract"]["mainData"]
        self.assertEqual(actions, ["file.download"])
        self.assertEqual(data["amount"], 756.0)
        self.assertEqual(data["detail_amount_total"], data["amount"])
        template = self.env.ref("smart_construction_core.report_payment_request")
        template.active = False
        without_template, unavailable_actions = contract()
        self.assertEqual(unavailable_actions, [])
        with patch.object(type(report), "_render_qweb_pdf") as blocked_render:
            self.assertEqual(download().get("code"), 403)
            blocked_render.assert_not_called()
        template.active = True
        self.assertEqual(contract()[1], ["file.download"])
        reports = env["ir.actions.report"]
        html, _ = reports._render_qweb_html(report.id, payment.ids)
        document = etree.HTML(html.decode())
        self.assertIn(data["amount_uppercase"], "".join(document.itertext()))
        self.assertEqual(
            ["".join(cell.itertext()).strip() for cell in document.xpath("//td[starts-with(., '结算-')]")],
            [f"结算-{i:03d}" for i in range(64)],
        )
        self.assertEqual(len(document.xpath("//*[contains(@class, 'money')][contains(., '756')]")), 2)

        # Odoo substitutes HTML in test mode. Force the real renderer only at this test boundary.
        render = type(reports)._render_qweb_pdf

        def render_pdf(model, *args, **kwargs):
            self.assertFalse(model.env.su)
            return render(model.with_context(force_report_rendering=True), *args, **kwargs)

        with patch.object(type(reports), "_render_qweb_pdf", render_pdf):
            result = download()
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["data"]["mimetype"], "application/pdf")
        pdf = PdfFileReader(BytesIO(base64.b64decode(result["data"]["datas"])))
        self.assertGreater(pdf.getNumPages(), 1)
        print("PAYMENT_PRINT_ALIGNMENT pages=%s lines=%s denied=%s" % (
            pdf.getNumPages(), len(payment._active_payment_detail_lines()), denied["code"],
        ))
        for page in pdf.pages:
            fonts = page["/Resources"]["/Font"]
            self.assertTrue(any("CJK" in str(font.getObject()["/BaseFont"]) for font in fonts.values()))

        self.assertFalse(report.paperformat_id)
        self.assertAlmostEqual(float(pdf.pages[0].mediaBox.getWidth()), 595, delta=3)
        with self.env.cr.savepoint() as paper_fixture:
            manager = self.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name": "打印样式管理员", "login": "print.layout.admin",
                "company_id": company.id, "company_ids": [(6, 0, company.ids)],
                "groups_id": [(6, 0, [self.env.ref(key).id for key in (
                    "base.group_user", "smart_core.group_smart_core_non_customer_data_user",
                    "smart_construction_core.group_sc_cap_business_config_admin",
                )])],
            })
            administrator = company.with_user(manager).with_context(allowed_company_ids=company.ids)
            def layout(operation, **values):
                return administrator.action_sc_document_layout({"operation": operation, "values": values})["params"]

            def verify_footer(present):
                from pdfminer.high_level import extract_text
                with patch.object(type(reports), "_render_qweb_pdf", render_pdf):
                    streams = [layout("sample")["pdf"], download()["data"]["datas"]]
                for stream in streams:
                    text = "".join(extract_text(BytesIO(base64.b64decode(stream))).split())
                    self.assertEqual(contact in text, present)
                    self.assertIn(address, text)
                return streams

            contact, address = "76420583", "Office7308"
            stored = administrator.sudo()
            stored.write({"phone": contact, "street": address, "company_details": False,
                          "report_footer": False, "external_report_layout_id": False})
            defaults = layout("open")["values"]
            self.assertIn(contact, defaults["report_footer"])
            self.assertIn(address, defaults["company_details"])
            first = {"report_layout_id": self.env.ref("web.report_layout_boxed").id}
            self.assertIn(contact, layout("preview", **first)["preview"])
            self.assertIs(stored.report_footer, False)
            self.assertIs(stored.company_details, False)
            self.assertTrue(layout("save", **first)["saved"])
            stored.invalidate_recordset()
            self.assertIn(contact, stored.report_footer)
            self.assertIn(address, stored.company_details)
            reopened = layout("open")
            for field in ("report_footer", "company_details"):
                self.assertEqual(reopened["values"][field], defaults[field])
            default_pdfs = verify_footer(True)
            self.assertTrue(layout("save", report_footer="")["saved"])
            stored.invalidate_recordset()
            self.assertEqual(stored.report_footer, "")
            reopened = layout("open")
            self.assertEqual(reopened["values"]["report_footer"], "")
            self.assertNotIn(contact, reopened["preview"])
            cleared_pdfs = verify_footer(False)
            print("DOCUMENT_DEFAULT_ALIGNMENT layout_only=initialized cleared=preserved sample=verified payment=verified")
            paper = self.env["report.paperformat"].create({
                "name": "测试横向纸张", "format": "A4", "orientation": "Landscape",
                "margin_top": 40, "margin_bottom": 25, "header_spacing": 25,
            })
            administrator.action_sc_document_layout({"operation": "save", "values": {
                "paperformat_id": paper.id, "report_footer": "企业打印验证",
                "report_header": "正式页眉", "company_details": "企业配置验证",
                "report_layout_id": self.env.ref("web.report_layout_boxed").id,
            }})
            with patch.object(type(reports), "_render_qweb_pdf", render_pdf):
                sample = administrator.action_sc_document_layout({"operation": "sample"})["params"]["pdf"]
                printed = download()["data"]["datas"]
            for stream in (printed, sample):
                landscape = PdfFileReader(BytesIO(base64.b64decode(stream)))
                self.assertAlmostEqual(float(landscape.pages[0].mediaBox.getWidth()), 842, delta=3)
            self.assertIn("企业打印验证", reports._render_qweb_html(report.id, payment.ids)[0].decode())
            print("DOCUMENT_PAPER_ALIGNMENT sample=landscape payment=landscape actor=other")
            paper_fixture.rollback()

        # Optional Chromium replay from this exact disposable test transaction.
        # No HTTP listener, credentials or persistent business records are involved.
        replay = Path("/tmp/payment-print-replay")
        if (os.environ.get("SC_ENVIRONMENT") == "test" and os.environ.get("SC_TEST_DB_NAME") == self.env.cr.dbname
                and replay.is_dir() and not replay.is_symlink()):
            with (replay / "defaults.json").open("x", encoding="utf-8") as output:
                json.dump([default_pdfs, cleared_pdfs], output)
            with (replay / "landscape.json").open("x", encoding="utf-8") as output:
                json.dump([sample, printed], output)
            with (replay / "payment.json").open("x", encoding="utf-8") as output:
                json.dump([page_contract, params, result["data"], without_template], output,
                          default=str, ensure_ascii=False)

    def _assert_payment_amount_permission_safety(self, *, printing):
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
            request_date = payment.date_request or fields.Date.context_today(payment)
            baseline = self.env["project.funding.baseline"].sudo().with_company(
                company
            ).create({
                "project_id": project.id,
                "total_amount": 1000.0,
                "period_start": request_date.replace(month=1, day=1),
                "period_end": request_date.replace(month=12, day=31),
                "line_ids": [(0, 0, {
                    "name": "INIT-DATA-05C 资金计划",
                    "planned_amount": 1000.0,
                })],
            })
            baseline.action_activate()
            restricted_payment = payment.with_user(payment_actor).with_company(company).with_context(
                allowed_company_ids=company.ids
            )
            with self.assertRaises(AccessError):
                restricted_payment.read(["amount"])

            if printing:
                try:
                    with self.env.cr.savepoint() as print_fixture:
                        self._assert_payment_print_contract(payment, payment_actor, company)
                        print_fixture.rollback()
                finally:
                    # SQL rollback alone does not evict the temporary actor's cached group membership.
                    self.env.registry.clear_cache()
                with self.assertRaises(AccessError):
                    restricted_payment.read(["amount"])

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

    def test_installed_catalog_delivers_and_toggles_every_direct_business_menu(self):
        from odoo.addons.smart_construction_scene.handlers.scenario_activation import (
            ScenarioActivationSetHandler,
            _catalog,
        )
        from odoo.addons.smart_construction_scene.services.business_scene_enablement import (
            BUSINESS_SCOPE,
            company_delivery_selection,
            scenario_composition_selection,
        )

        from odoo.addons.smart_core.delivery.edition_release_snapshot_service import (
            EditionReleaseSnapshotService,
        )

        self.env["ir.config_parameter"].sudo().set_param(
            "smart_core.platform_release_db",
            self.env.cr.dbname,
        )
        EditionReleaseSnapshotService(self.env).freeze_release_surface(
            product_key="construction.standard",
            version="enterprise-scenario-activation-installed",
            replace_active=True,
        )
        surface = load_runtime_surface(self.env)
        index = runtime_menu_scope(self.env, surface)[0]
        business_scenes = {
            row["key"]
            for row in surface.get("scenarios") or []
            if (row.get("enablement_scope") or BUSINESS_SCOPE) == BUSINESS_SCOPE
        }
        expected = {
            (menu, placement["scenario_key"])
            for menu, location in index.items()
            for placement in location.get("scenario_locations") or []
            if placement.get("scenario_key") in business_scenes
        }
        catalog = _catalog(self.env, company_id=self.env.company.id)
        actual_rows = {
            (menu["menu_xmlid"], row["scene_key"]): menu
            for row in catalog["business_scenarios"]
            for placement in row["placements"]
            for menu in placement["menus"]
        }
        self.assertEqual(len(expected), 128)
        self.assertIn(("smart_construction_core.menu_sc_purchase_order", "supply.procurement"), expected)
        self.assertEqual(set(actual_rows), expected)
        direct_pairs = sorted(
            pair for pair in expected
            if pair[0] in DIRECT_NAVIGATION_MENU_XMLIDS
        )
        self.assertEqual(len(direct_pairs), 8)

        handler = ScenarioActivationSetHandler(self.env)
        for menu_xmlid, scene_key in direct_pairs:
            self.assertEqual(
                actual_rows[(menu_xmlid, scene_key)]["label"],
                self.env.ref(menu_xmlid).name,
            )
            for enabled in (False, True):
                result = handler.run(payload={
                    "intent": "scenario.activation.set",
                    "params": {
                        "company_id": self.env.company.id,
                        "scene_key": scene_key,
                        "enablement_scope": "business.menu.v1",
                        "menu_xmlid": menu_xmlid,
                        "enabled": enabled,
                    },
                })
                self.assertTrue(result["ok"], (menu_xmlid, result))
                self.assertEqual(
                    result["data"]["catalog_readback"]["configured_enabled"],
                    enabled,
                )

        enabled, _choices, scoped_index = company_delivery_selection(
            self.env,
            self.env.company.id,
            surface,
            index,
        )
        composition = scenario_composition_selection(scoped_index, enabled)
        for menu_xmlid, _scene_key in direct_pairs:
            selected = composition["selected_by_menu"][str(index[menu_xmlid]["menu_id"])]
            self.assertNotIn("direct_exempt", selected, menu_xmlid)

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
        self.assertEqual(entry.scenario_id.code, "config.enterprise_initialization")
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
            "smart_construction_core.menu_sc_employee_management",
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
                "smart_construction_core.menu_sc_employee_management"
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
        self.assertEqual(entry.scenario_id.code, "config.enterprise_initialization")
        self.assertTrue(menu.sc_scenario_exempt)

    def _assert_boolean_analysis(self):
        from base64 import b64decode
        from io import BytesIO
        from xml.etree import ElementTree
        from zipfile import ZipFile

        from odoo.addons.smart_core.core.native_analysis_export import export_pivot_window
        from odoo.addons.smart_core.core.native_analysis_query import run_native_analysis

        partners = self.env["res.partner"].with_context(active_test=False)
        samples = partners.create([{"name": "Boolean analysis setting", "active": value} for value in (True, False)])
        field = {"name": "active", "label": "Active", "fieldType": "boolean"}
        for operator, total in (("bool_and", False), ("bool_or", True)):
            profile = {"dimensions": [field], "measures": [{**field, "aggregate": operator}]}
            params = {"view_type": "pivot", "dimensions": ["active"], "measures": ["active"]}
            aggregate = run_native_analysis(partners, [("id", "in", samples.ids)], profile, params)
            self.assertEqual({group["values"][0] for group in aggregate["groups"]}, {True, False})
            for group in aggregate["groups"]:
                [value] = group["values"]
                self.assertIsInstance(value, bool)
                self.assertIs(group["measures"]["active"], value)
            self.assertIs(aggregate["totals"]["measures"]["active"], total)
            empty = run_native_analysis(partners, [("id", "=", 0)], profile, {**params, "dimensions": []})
            self.assertIsNone(empty["totals"]["measures"]["active"])

        rows = [{"key": str(index), "values": [value]} for index, value in enumerate((True, False, None))]
        result = {
            "dimensions": [{"name": "done", "label": "Completed", "fieldType": "boolean"}],
            "measures": [{"name": "all_done", "label": "All complete", "fieldType": "boolean"}],
            "pivotAxisEntries": {"row": rows, "column": [{"key": "all", "values": []}]},
            "groups": [
                {"axisKeys": {"row": row["key"], "column": "all"}, "measures": {"all_done": row["values"][0]}}
                for row in rows
            ],
            "pivotMargins": {"row": [], "column": [{"key": "all", "measures": {"all_done": False}}]},
            "totals": {"recordCount": len(rows), "measures": {"all_done": False}},
        }
        namespaces = {"sheet": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        for search, labels in (
            ({}, ("是", "否", "—")),
            ({"ui_labels": {"boolean_true": "Yes"}, "custom": {"ui_labels": {"boolean_false": "No"}}},
             ("Yes", "No", "—")),
        ):
            file = export_pivot_window(result, {"row": ["done"], "column": []}, "Analysis", search=search)
            with ZipFile(BytesIO(b64decode(file["content_b64"]))) as archive:
                strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
                sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            cells = {cell.attrib["r"]: cell for cell in sheet.findall(".//sheet:c", namespaces)}
            for row, label in enumerate(labels, start=6):
                index = int(cells[f"A{row}"].findtext("sheet:v", namespaces=namespaces))
                self.assertEqual(strings[index].findtext("sheet:t", namespaces=namespaces), label)
            for address, value in (("B6", "1"), ("B7", "0"), ("B9", "0")):
                self.assertEqual(cells[address].attrib["t"], "b")
                self.assertEqual(cells[address].findtext("sheet:v", namespaces=namespaces), value)
            self.assertNotIn("B8", cells)

    def _assert_installed_report_aggregation(self):
        from base64 import b64decode
        from io import BytesIO
        from zipfile import ZipFile

        from odoo.addons.smart_core.core.native_analysis_query import run_native_analysis
        from odoo.addons.smart_core.core.native_analysis_search_panel import resolve_analysis_search_panel
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            evaluate_published_action_data_scope,
            iter_published_entries,
            published_route_authority,
        )
        from odoo.addons.smart_core.handlers.api_data_aggregate import (
            ApiDataAggregateHandler, _search_analysis_layout, _search_scope,
        )

        self._ensure_published_scenario_fixture()
        analysis_search_view = self.env["ir.ui.view"].create({
            "name": "Native report search combination test", "model": "sc.labor.subcontract.report",
            "inherit_id": self.env.ref("smart_construction_core.view_sc_labor_subcontract_report_search").id,
            "arch_db": """<xpath expr="//search" position="inside"><separator/>
                <filter name="after_mid_feb" string="二月中旬起" domain="[('fact_date','&gt;=','2026-02-15')]"/>
                <separator/><filter name="fact_period" string="发生期间" date="fact_date" default_period="last_month"/>
                <searchpanel view_types="pivot, graph">
                    <field name="fact_type" string="业务分类" enable_counters="1"/>
                    <field name="project_id" string="项目筛选" select="multi" enable_counters="1"/>
                    <field name="partner_id" string="单位层级" hierarchize="1" enable_counters="1"/>
                    <field name="company_id" string="公司扩展" select="multi" expand="1"/>
                </searchpanel>
            </xpath>""",
        })
        registration = self.env["sc.tenant.company.registration"]
        company = registration._create_non_customer_space(
            tenant_key="native-analysis-facts", purpose="test", company_name="Native analysis fact test",
        ).company_id
        foreign = self.env.company
        groups = self.env.ref("base.group_user") | self.env.ref("smart_core.group_smart_core_non_customer_data_user")
        groups |= self.env.ref("smart_construction_core.group_sc_role_project_manager")
        groups |= self.env.ref("smart_construction_core.group_sc_cap_labor_read")
        actor = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Native analysis fact tester", "login": "native-analysis-fact-tester",
            "company_id": company.id, "company_ids": [(6, 0, (company | foreign).ids)],
            "groups_id": [(6, 0, groups.ids)],
        })
        env = company.with_user(actor).with_context(allowed_company_ids=[company.id, foreign.id]).env
        timezone_env = env.user.with_context(tz="Asia/Shanghai").env
        for local_day, expected_month in (
            (fields.Date.to_date("2026-04-01"), "2026-04"),
            (fields.Date.to_date("2027-01-01"), "2027-01"),
        ):
            def context_today(record):
                self.assertEqual(record.env.context.get("tz"), "Asia/Shanghai")
                return local_day

            with patch.object(fields.Date, "context_today", side_effect=context_today):
                _, date_domain, _ = evaluate_published_action_data_scope(
                    timezone_env,
                    {
                        "model": "sc.tax.filing",
                        "domain": "[('period_start', '=', context_today().strftime('%Y-%m'))]",
                    },
                )
            self.assertEqual(
                date_domain,
                [("period_start", "=", expected_month)],
            )
        projects = [
            self.env["project.project"].with_company(owner).create({
                "name": f"Analysis fact {code}", "code": code, "company_id": owner.id, "user_id": actor.id,
            })
            for owner, code in ((company, "ANALYSIS-A"), (company, "ANALYSIS-B"), (foreign, "ANALYSIS-C"))
        ]
        for project, count, date, amount in (
            (projects[0], 21, "2026-02-11", 11),
            (projects[0], 1, "2026-03-11", 31),
            (projects[1], 1, "2026-03-11", 9),
            (projects[2], 1, "2026-02-11", 800),
        ):
            self.env["sc.labor.usage"].with_company(project.company_id).create([{
                "name": f"Analysis fact {project.code} {date} {index}",
                "project_id": project.id, "usage_date": date, "labor_team": "Analysis test",
                "work_content": "Analysis test", "worker_qty": 1, "work_hours": 1, "price_unit": amount,
            } for index in range(count)])
        for owner, amount in ((company, 52), (foreign, 9765)):
            self.env["sc.tax.filing"].with_company(owner).create({
                "name": f"Analysis tax fact {owner.id}", "company_id": owner.id,
                "period_start": "2026-02-01", "period_end": "2026-02-28", "other_tax_adjustment": amount,
            })
        self.env.flush_all()

        handler = ApiDataAggregateHandler(env)

        def query(params, error=None):
            result = handler.run(payload={"params": params})
            if error:
                self.assertEqual(result.get("error", {}).get("reason_code"), error, result)
                return
            self.assertIsInstance(result, tuple, result)
            return result[0]

        authority = published_route_authority(env)
        checks = {}
        pinned_search_queries = {}

        def analysis_contract(scene, view_type):
            delivery = UiContractV2Handler(env).handle({"params": {
                "source_type": "scene_contract", "scene_key": scene, "view_type": view_type,
                "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            }}).to_legacy_dict()
            self.assertTrue(delivery["ok"], delivery)
            return delivery["data"]

        for menu_key, dimension, measure, count, amount, rows, graph_measure in (
            ("labor_subcontract_report", "fact_date", "labor_amount", 23, 271,
             ["project_id", "fact_type", "partner_id"], "subcontract_settled_amount"),
            ("tax_report", "period_end", "declared_payable_amount", 1, 52,
             ["company_id", "state"], "output_tax_amount"),
        ):
            menu = self.env.ref(f"smart_construction_core.menu_sc_product_{menu_key}_v1")
            matches = [entry for entry in iter_published_entries(authority) if entry.get("menu_id") == menu.id]
            self.assertEqual(len(matches), 1, matches)
            scene = matches[0]["scene_key"]
            for view_type in ("pivot", "graph"):
                view = analysis_contract(scene, view_type)
                declared = view["layoutContract"][f"{view_type}Profile"]
                self.assertTrue(any(
                    item["viewType"] == "form"
                    for item in view["nativeActionContract"]["viewSet"]["orderedViews"]
                ))
                controls = view["actionContract"]["surfacePolicies"]
                self.assertIn("filters_primary_max", controls)
                self.assertGreaterEqual(controls["filters_max"], controls["filters_primary_max"])
                self.assertIn("actions_primary_max", controls)
                self.assertGreaterEqual(controls["actions_max"], controls["actions_primary_max"])
                self.assertIn(dimension, {item["name"] for item in declared["dimensions"] if item.get("interval") == "month"})
                defaults = declared["defaults"]
                self.assertIs(defaults["disableLinking"], False)
                if view_type == "pivot":
                    self.assertEqual(defaults["rowGroupBy"], rows)
                    self.assertEqual(defaults["columnGroupBy"], [f"{dimension}:month"])
                    self.assertIn(measure, defaults["measures"])
                else:
                    self.assertEqual(defaults["measure"], graph_measure)
                    self.assertTrue(defaults["stacked"])
                    self.assertEqual(defaults["groupBy"][0], f"{dimension}:month")
                params = {
                    "scene_key": scene, "view_type": view_type, "query_revision": declared["queryRevision"],
                    "dimensions": [dimension], "measures": [measure], "limit": 1,
                    "company_id": company.id, "context": {"current_company_id": company.id},
                }
                if view_type == "pivot":
                    axes = {"row": rows[:1], "column": [dimension]}
                    pivot_request = {**params, "pivot_axes": axes, "dimensions": axes["row"] + axes["column"]}
                    pivot = query(pivot_request)
                    cell = pivot["groups"][0]
                    margins = {
                        axis: {item["key"]: item["measures"][measure] for item in items}
                        for axis, items in pivot["pivotMargins"].items()
                    }
                    if menu_key == "labor_subcontract_report":
                        self.assertEqual(margins["row"][cell["axisKeys"]["row"]], 262)
                        self.assertEqual(margins["column"][cell["axisKeys"]["column"]], 231)
                        self.assertEqual(pivot["nextOffset"], 1)
                        self.assertEqual(query({**pivot_request, "drilldown": cell["key"]})["recordCount"], 21)
                        custom_layout = {"row": ["project_id", "partner_id"], "column": [dimension]}
                        custom_request = {
                            **pivot_request, "pivot_layout": custom_layout,
                            "pivot_window": {"row": 0, "column": 0}, "measures": [measure, "__count"],
                        }
                        custom = query(custom_request)
                        self.assertEqual(custom["pivotOptions"]["axes"], custom_layout)
                        self.assertIn("partner_id", {item["name"] for item in custom["pivotOptions"]["dimensions"]})
                        self.assertIn("__count", {item["name"] for item in custom["pivotOptions"]["measures"]})
                        self.assertEqual(custom["totals"], {"recordCount": 23, "measures": {measure: 271, "__count": 23}})
                        project_cell = next(item for item in custom["groups"] if item["values"][0][0] == projects[0].id)
                        custom_key = custom["pivotLinks"]["row"][project_cell["axisKeys"]["row"]]
                        custom_branch_request = {**custom_request, "pivot_branch": {
                            "axis": "row", "path": [{"key": custom_key, "offset": 0}], "offset": 0,
                        }}
                        custom_branch = query(custom_branch_request)
                        self.assertEqual(custom_branch["pivotBranch"]["axes"], custom_layout)
                        self.assertEqual(custom_branch["totals"]["measures"], {measure: 262, "__count": 22})
                        custom_cell = custom_branch["groups"][0]
                        self.assertEqual(
                            query({**custom_branch_request, "drilldown": custom_cell["key"]})["recordCount"],
                            custom_cell["recordCount"],
                        )
                        for request, expected_name in ((custom_request, "pivot.xlsx"),
                                                       (custom_branch_request, "pivot-branch.xlsx")):
                            workbook = query({**request, "pivot_export": "xlsx"})
                            self.assertEqual(workbook["file_name"], expected_name)
                            self.assertEqual(
                                workbook["mime_type"],
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            )
                            with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                                self.assertIn("xl/worksheets/sheet1.xml", archive.namelist())
                                sheet = archive.read("xl/worksheets/sheet1.xml")
                                self.assertNotIn(b"<f>", sheet)
                                self.assertIn(b"<v>271</v>" if expected_name == "pivot.xlsx" else b"<v>262</v>", sheet)
                        query({**custom_request, "pivot_export": "csv"}, "ANALYSIS_EXPORT_UNAVAILABLE")
                        query({**custom_request, "pivot_export": "xlsx", "drilldown": "stale"},
                              "ANALYSIS_EXPORT_UNAVAILABLE")
                        enum_axes = {"row": ["fact_type"], "column": []}
                        enum_request = {**custom_request, "dimensions": ["fact_type"],
                                        "pivot_axes": enum_axes, "pivot_layout": enum_axes}
                        enum_result = query(enum_request)
                        [enum_field] = enum_result["dimensions"]
                        enum_labels = dict(enum_field["selection"])
                        [enum_group] = enum_result["groups"]
                        [enum_value] = enum_group["values"]
                        workbook = query({**enum_request, "pivot_export": "xlsx"})
                        with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                            strings = archive.read("xl/sharedStrings.xml").decode()
                            self.assertIn(enum_labels[enum_value], strings)
                            self.assertNotIn(f">{enum_value}<", strings)
                        query({**custom_branch_request, "pivot_layout": {"row": rows, "column": [dimension]}},
                              "ANALYSIS_BRANCH_CHANGED")
                        query({**custom_request, "pivot_layout": {"row": [rows[0], "id"], "column": [dimension]}},
                              "ANALYSIS_FIELD_DENIED")
                        query({**custom_request, "pivot_layout": {"row": [rows[0], dimension], "column": [dimension]}},
                              "ANALYSIS_AXES_INVALID")
                        query({**custom_request, "measures": []}, "ANALYSIS_SELECTION_INVALID")
                        query({**custom_request, "measures": ["id"]}, "ANALYSIS_FIELD_DENIED")
                        row_key = pivot["pivotLinks"]["row"][cell["axisKeys"]["row"]]
                        branch_request = {**pivot_request, "pivot_branch": {
                            "axis": "row", "path": [{"key": row_key, "offset": 0}], "offset": 0,
                        }}
                        branch = query(branch_request)
                        self.assertEqual(branch["totals"], {"recordCount": 22, "measures": {measure: 262}})
                        self.assertEqual(branch["groups"][0]["measures"][measure], 231)
                        self.assertEqual(branch["pivotBranch"]["axes"], {
                            "row": ["project_id", "fact_type"], "column": [dimension],
                        })
                        self.assertEqual(query({**branch_request, "drilldown": branch["groups"][0]["key"]})["recordCount"], 21)
                        query({**pivot_request, "drilldown": branch["groups"][0]["key"]}, "ANALYSIS_DRILLDOWN_CHANGED")
                        query({**branch_request, "project_id": projects[1].id}, "ANALYSIS_BRANCH_CHANGED")
                        child_key = branch["pivotLinks"]["row"][branch["groups"][0]["axisKeys"]["row"]]
                        deeper = query({**branch_request, "pivot_branch": {
                            **branch_request["pivot_branch"], "path": [
                                {"key": row_key, "offset": 0}, {"key": child_key, "offset": 0},
                            ],
                        }})
                        self.assertEqual(deeper["totals"], branch["totals"])
                        self.assertEqual(deeper["pivotBranch"]["axes"]["row"], rows)
                        self.assertEqual(deeper["pivotLinks"], {})
                        native = env[menu.action.res_model].with_context(allowed_company_ids=[company.id])
                        average_profile = {**declared, "measures": [
                            {**next(item for item in declared["measures"] if item["name"] == measure), "aggregate": "avg"},
                        ]}
                        average = run_native_analysis(native, [("company_id", "=", company.id)],
                                                      average_profile, pivot_request)
                        self.assertAlmostEqual(average["pivotMargins"]["row"][0]["measures"][measure], 262 / 22)
                        self.assertAlmostEqual(average["totals"]["measures"][measure], 271 / 23)
                    else:
                        self.assertEqual(margins["row"][cell["axisKeys"]["row"]], 52)
                        self.assertEqual(margins["column"][cell["axisKeys"]["column"]], 52)
                    self.assertEqual(pivot["totals"]["measures"][measure], amount)
                    transposed = query({**pivot_request, "limit": 10,
                        "pivot_axes": {"row": axes["column"], "column": axes["row"]},
                        "dimensions": [dimension, rows[0]],
                    })
                    self.assertEqual(transposed["totals"], pivot["totals"])
                    if menu_key == "labor_subcontract_report":
                        column_request = {**pivot_request, "limit": 10,
                                          "pivot_axes": {"row": [dimension], "column": [rows[0]]},
                                          "dimensions": [dimension, rows[0]]}
                        project_cells = [item for item in transposed["groups"] if item["values"][1][0] == projects[0].id]
                        column_key = transposed["pivotLinks"]["column"][project_cells[0]["axisKeys"]["column"]]
                        column_branch = query({**column_request, "pivot_branch": {
                            "axis": "column", "path": [{"key": column_key, "offset": 0}], "offset": 0,
                        }})
                        self.assertEqual(column_branch["totals"]["measures"][measure], 262)
                        self.assertEqual({item["measures"][measure] for item in column_branch["groups"]}, {231, 31})
                        self.assertEqual(column_branch["pivotBranch"]["axes"]["column"], ["project_id", "fact_type"])
                    self.assertEqual({item["measures"][measure] for item in transposed["pivotMargins"]["row"]},
                                     {231, 40} if menu_key == "labor_subcontract_report" else {52})
                    collapsed = query({**pivot_request, "pivot_axes": {"row": [], "column": [dimension]},
                                       "dimensions": [dimension]})
                    self.assertEqual(collapsed["totals"], pivot["totals"])
                    query({**pivot_request, "pivot_axes": {"row": rows[1:2], "column": [dimension]},
                           "dimensions": [rows[1], dimension]}, "ANALYSIS_AXES_INVALID")
                result = query(params)
                self.assertEqual(result["dimensions"][0]["intervalOptions"], ["year", "quarter", "month", "week", "day"])
                annual_request = {**params, "intervals": {dimension: "year"}}
                annual = query(annual_request)
                self.assertEqual(annual["dimensions"][0]["interval"], "year")
                self.assertEqual(annual["groups"][0]["measures"][measure], amount)
                self.assertEqual(annual["totals"], result["totals"])
                self.assertIsNone(annual["nextOffset"])
                self.assertEqual(query({**annual_request, "drilldown": annual["groups"][0]["key"]})["recordCount"], count)
                query({**params, "intervals": {dimension: "hour"}}, "ANALYSIS_INTERVAL_UNSUPPORTED")
                query({**params, "intervals": {measure: "day"}}, "ANALYSIS_INTERVAL_UNSUPPORTED")
                self.assertEqual(result["totals"], {"recordCount": count, "measures": {measure: amount}})
                self.assertEqual(result["measures"][0]["currencyId"], company.currency_id.id)
                count_result = query({**params, "dimensions": [], "measures": ["__count"]})
                self.assertEqual(count_result["groups"], [])
                self.assertEqual(count_result["totals"], {"recordCount": count, "measures": {"__count": count}})
                self.assertEqual(query({**params, "dimensions": []})["totals"], result["totals"])
                grouped_count = query({**params, "measures": ["__count"]})
                self.assertEqual(grouped_count["groups"][0]["measures"]["__count"],
                                 result["groups"][0]["recordCount"])
                for dimensions in (params["dimensions"], []):
                    native_count = run_native_analysis(
                        env[menu.action.res_model], [("company_id", "=", company.id)],
                        {**declared, "measures": []}, {**params, "dimensions": dimensions, "measures": []},
                    )
                    self.assertEqual(native_count["measures"][0]["name"], "__count")
                    self.assertEqual(native_count["totals"]["measures"]["__count"], count)
                self.assertEqual(result["groups"][0]["ranges"][f"{dimension}:month"]["from"], "2026-02-01")
                if menu_key == "labor_subcontract_report":
                    self.assertEqual(result["nextOffset"], 1)
                    selected = query({**params, "search_group": "group_project", "limit": 10})
                    self.assertEqual(selected["search"]["selectedGroups"], ["group_project"])
                    expected_dimensions = ["project_id", dimension] if view_type == "pivot" else ["project_id"]
                    self.assertEqual([item["name"] for item in selected["dimensions"]], expected_dimensions)
                    self.assertEqual(selected["totals"], result["totals"])
                    cell = selected["groups"][0]
                    drill_selected = query({**params, "search_group": "group_project", "limit": 10,
                                            "drilldown": cell["key"]})
                    self.assertEqual(drill_selected["recordCount"], cell["recordCount"])
                    query({**params, "search_group": "", "limit": 10, "drilldown": cell["key"]},
                          "ANALYSIS_DRILLDOWN_CHANGED")
                    query({**params, "search_group": "id"}, "ANALYSIS_SEARCH_GROUP_UNAVAILABLE")
                    native = env[menu.action.res_model].with_context(allowed_company_ids=[company.id])
                    scope, search_fields, groups, default_groups, labels, _active, _date_controls = _search_scope(
                        native, [("company_id", "=", company.id)], view["searchContract"],
                        {"search_default_group_project": 1, "search_default_labor": 1}, params,
                    )
                    self.assertEqual(default_groups, ["group_project"])
                    self.assertTrue(labels)
                    default_profile, execution = _search_analysis_layout(declared, params, groups, default_groups)
                    report = run_native_analysis(native, scope, default_profile, execution, search_fields=search_fields)
                    self.assertEqual(report["totals"], selected["totals"])
                    self.assertEqual([item["name"] for item in report["dimensions"]], expected_dimensions)
                    narrowed, _, _, _, field_labels, _active, _date_controls = _search_scope(
                        native, [("company_id", "=", company.id)], view["searchContract"],
                        {"search_default_project_id": projects[0].id}, params,
                    )
                    self.assertTrue(field_labels)
                    self.assertEqual(native.search_count(narrowed), 22)
                    drill_params = {**params, "drilldown": result["groups"][0]["key"]}
                    pages = [query({**drill_params, "drilldown_page": {"offset": offset, "limit": 10}})
                             for offset in (0, 10, 20)]
                    self.assertEqual([page["recordCount"] for page in pages], [21] * 3)
                    self.assertEqual([len(page["recordIds"]) for page in pages], [10, 10, 1])
                    self.assertEqual([page["previousOffset"] for page in pages], [None, 0, 10])
                    self.assertEqual([page["nextOffset"] for page in pages], [10, 20, None])
                    self.assertTrue(all(page["groupKey"] == drill_params["drilldown"] for page in pages))
                    detail_ids = [record_id for page in pages for record_id in page["recordIds"]]
                    self.assertEqual(detail_ids, sorted(set(detail_ids)))
                    self.assertEqual(set(native.browse(detail_ids).mapped("company_id").ids), {company.id})
                    self.assertEqual(query(drill_params)["recordIds"], detail_ids)
                    query({**drill_params, "drilldown_page": {"offset": 0, "limit": 101}},
                          "ANALYSIS_DRILLDOWN_PAGE_INVALID")
                    query({**params, "drilldown_page": {"offset": 0, "limit": 10}}, "ANALYSIS_DRILLDOWN_PAGE_INVALID")
                    query({**drill_params, "project_id": projects[0].id,
                           "drilldown_page": {"offset": 10, "limit": 10}}, "ANALYSIS_DRILLDOWN_CHANGED")
                    march = query({**params, "offset": 1})
                    self.assertEqual(march["groups"][0]["measures"][measure], 40)
                    self.assertEqual(march["totals"], result["totals"])
                    project_total = query({**params, "project_id": projects[0].id})
                    self.assertEqual(project_total["totals"]["measures"][measure], 262)
                    march_filter = query({**params, "filters": [
                        {"field": dimension, "operator": ">=", "value": "2026-03-01"},
                    ]})
                    self.assertEqual(march_filter["totals"], {"recordCount": 2, "measures": {measure: 40}})
                    query({**params, "company_id": foreign.id}, "ANALYSIS_SCOPE_DENIED")
                    foreign_scope = handler.run(payload={"params": {**params, "project_id": projects[2].id}})
                    if isinstance(foreign_scope, tuple):
                        self.assertEqual(foreign_scope[0]["totals"]["recordCount"], 0)
                    else:
                        self.assertEqual(foreign_scope["error"]["reason_code"], "ANALYSIS_SCOPE_DENIED")
                    query({**params, "query_revision": "stale"}, "ANALYSIS_CONTRACT_CHANGED")
                    query({**params, "measures": ["id"]}, "ANALYSIS_FIELD_DENIED")
                    query({**params, "model": menu.action.res_model}, "ANALYSIS_REQUEST_INVALID")
                    self.assertEqual(query({**params, "search_filter": "labor"})["totals"], result["totals"])
                    search_rows = {item["key"]: item for item in view["searchContract"]["filters"]}
                    self.assertTrue(search_rows["labor"].get("combination_group"), search_rows["labor"])
                    self.assertEqual(search_rows["labor"]["combination_group"], search_rows["subcontract"]["combination_group"])
                    self.assertNotEqual(search_rows["labor"]["combination_group"], search_rows["after_mid_feb"]["combination_group"])
                    same_group = query({**params, "search_filters": ["labor", "subcontract"]})
                    self.assertEqual(same_group["totals"], result["totals"])
                    keys = ["labor", "subcontract", "after_mid_feb"]
                    combined_request = {**params, "search_filters": keys}
                    if view_type == "pivot":
                        combined_request.update(pivot_axes={"row": [], "column": [dimension]},
                                                pivot_window={"row": 0, "column": 0})
                    combined = query(combined_request)
                    self.assertEqual(combined["search"]["activeFilters"], keys)
                    self.assertEqual(combined["totals"], {"recordCount": 2, "measures": {measure: 40}})
                    self.assertEqual(query({**combined_request, "drilldown": combined["groups"][0]["key"]})["recordCount"], 2)
                    pinned_search_queries[view_type] = (
                        combined_request, combined["groups"][0]["key"],
                        view["searchContract"]["nativeIdentity"]["viewId"],
                    )

                    query({**combined_request, "search_filters": ["labor"], "drilldown": combined["groups"][0]["key"]},
                          "ANALYSIS_DRILLDOWN_CHANGED")
                    default_scope, _, _, _, labels, active, _date_controls = _search_scope(
                        native, [("company_id", "=", company.id)], view["searchContract"],
                        {f"search_default_{key}": 1 for key in keys}, params,
                    )
                    self.assertEqual(active, keys)
                    self.assertEqual(len(labels), 3)
                    self.assertEqual(native.search_count(default_scope), 2)
                    cleared, _, _, _, _, active, _date_controls = _search_scope(
                        native, [("company_id", "=", company.id)], view["searchContract"],
                        {f"search_default_{key}": 1 for key in keys}, {**params, "search_filters": []},
                    )
                    self.assertEqual(active, [])
                    self.assertEqual(native.search_count(cleared), 23)
                    cleared_field_default, _, _, _, _, active, _date_controls = _search_scope(
                        native, [("company_id", "=", company.id)], view["searchContract"],
                        {"search_default_project_id": projects[0].id}, {**params, "search_filters": []},
                    )
                    self.assertEqual(active, [])
                    self.assertEqual(native.search_count(cleared_field_default), 23)
                    if view_type == "pivot":
                        workbook = query({**combined_request, "pivot_export": "xlsx"})
                        with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                            sheet = archive.read("xl/worksheets/sheet1.xml")
                            self.assertIn(b"<v>40</v>", sheet)
                            self.assertNotIn(b"<v>271</v>", sheet)
                    self.assertEqual(search_rows["fact_period"]["date"], dimension)
                    self.assertEqual(search_rows["fact_period"]["attributes"]["default_period"], "last_month")
                    date_request = {**combined_request, "search_filters": ["labor", "fact_period"]}
                    override = {**date_request, "search_periods": {"fact_period": ["this_month"]}}
                    with patch.object(fields.Date, "context_today", return_value=fields.Date.to_date("2026-03-20")):
                        default_period = query(date_request)
                        date_control = default_period["search"]["dateFilters"][0]
                        self.assertEqual(date_control["key"], "fact_period")
                        self.assertEqual(date_control["activePeriods"], ["last_month"])
                        self.assertIn("this_month", {item["key"] for item in date_control["options"]})
                        self.assertEqual(default_period["totals"], {"recordCount": 21, "measures": {measure: 231}})
                        this_month = query(override)
                        self.assertEqual(this_month["search"]["dateFilters"][0]["activePeriods"], ["this_month"])
                        self.assertEqual(this_month["totals"], {"recordCount": 2, "measures": {measure: 40}})
                        date_cell = this_month["groups"][0]["key"]
                        self.assertEqual(query({**override, "drilldown": date_cell})["recordCount"], 2)
                        query({**date_request, "drilldown": date_cell}, "ANALYSIS_DRILLDOWN_CHANGED")
                        action_default = _search_scope(
                            native, [("company_id", "=", company.id)], view["searchContract"],
                            {"search_default_fact_period": True}, params,
                        )
                        self.assertEqual(action_default[-1][0]["activePeriods"], ["last_month"])
                        self.assertEqual(native.search_count(action_default[0]), 21)
                        if view_type == "pivot":
                            workbook = query({**override, "pivot_export": "xlsx"})
                            with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                                sheet = archive.read("xl/worksheets/sheet1.xml")
                                self.assertIn(b"<v>40</v>", sheet)
                                self.assertNotIn(b"<v>231</v>", sheet)
                    for invalid in ({"labor": ["this_month"]}, {"fact_period": []}, {"fact_period": ["next_month"]},
                                    {"fact_period": ["this_month", "this_month"]}):
                        query({**date_request, "search_periods": invalid}, "ANALYSIS_DATE_FILTER_UNAVAILABLE")
                    query({**override, "search_filters": ["labor"]}, "ANALYSIS_DATE_FILTER_UNAVAILABLE")
                    query({**params, "search_filters": ["labor", "labor"]}, "ANALYSIS_FILTER_UNAVAILABLE")
                    query({**params, "search_filters": ["labor", "id"]}, "ANALYSIS_FILTER_UNAVAILABLE")
                    query({**params, "search_filter": "labor", "search_filters": []}, "ANALYSIS_FILTER_UNAVAILABLE")
                    published_panel = view["searchContract"]["search_panel"]
                    selectors = {section["field"]: section for section in published_panel["sections"]}
                    self.assertEqual(selectors["project_id"]["view_types"], ["pivot", "graph"])
                    self.assertEqual(selectors["project_id"]["attributes"]["enable_counters"], "1")
                    project_key = selectors["project_id"]["native_locator"]
                    category_key = selectors["fact_type"]["native_locator"]
                    unsupported_key = selectors["company_id"]["native_locator"]
                    options = {row["id"]: row for row in result["search"]["panel"]}
                    self.assertEqual({row["id"]: row["count"] for row in options[project_key]["values"]},
                                     {projects[0].id: 22, projects[1].id: 1})
                    self.assertEqual(options[category_key]["values"][0]["id"], "labor_usage")
                    self.assertEqual(options[unsupported_key]["reason_code"], "ANALYSIS_SEARCH_PANEL_UNSUPPORTED")
                    panel_request = {**params, "search_panel": {
                        project_key: [projects[1].id], category_key: ["labor_usage"],
                    }}
                    if view_type == "pivot":
                        panel_request.update(pivot_axes={"row": [], "column": [dimension]},
                                             pivot_window={"row": 0, "column": 0})
                    panel_result = query(panel_request)
                    self.assertEqual(panel_result["totals"], {"recordCount": 1, "measures": {measure: 9}})
                    selected_panel = {row["id"]: row for row in panel_result["search"]["panel"]}
                    self.assertEqual(selected_panel[project_key]["activeValues"], [projects[1].id])
                    self.assertEqual({row["id"]: row["count"] for row in selected_panel[category_key]["values"]},
                                     {"labor_usage": 1})
                    self.assertEqual({row["id"]: row["count"] for row in selected_panel[project_key]["values"]},
                                     {projects[0].id: 22, projects[1].id: 1})
                    panel_cell = panel_result["groups"][0]["key"]
                    self.assertEqual(query({**panel_request, "drilldown": panel_cell})["recordCount"], 1)
                    query({**panel_request, "search_panel": {}, "drilldown": panel_cell}, "ANALYSIS_DRILLDOWN_CHANGED")
                    if view_type == "pivot":
                        workbook = query({**panel_request, "pivot_export": "xlsx"})
                        with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                            self.assertIn(b"<v>9</v>", archive.read("xl/worksheets/sheet1.xml"))
                    both_projects = query({**params, "search_panel": {project_key: [project.id for project in projects[:2]]}})
                    self.assertEqual(both_projects["totals"], result["totals"])
                    for denied in ({project_key: [projects[2].id]}, {"id": [projects[0].id]},
                                   {category_key: ["missing"]}, {unsupported_key: [1]}, {project_key: [True]}):
                        query({**params, "search_panel": denied}, "ANALYSIS_SEARCH_PANEL_UNAVAILABLE")
                    authority_domain = [("company_id", "=", company.id)]
                    default_domain, defaults = resolve_analysis_search_panel(
                        native, published_panel, authority_domain, authority_domain,
                        {"searchpanel_default_project_id": [projects[1].id]}, params, controls=True,
                    )
                    self.assertEqual(native.search_count(default_domain), 1)
                    self.assertEqual(next(item for item in defaults if item["id"] == project_key)["activeValues"],
                                     [projects[1].id])
                    clear_domain, _ = resolve_analysis_search_panel(
                        native, published_panel, authority_domain, authority_domain,
                        {"searchpanel_default_project_id": [projects[1].id]},
                        {**params, "search_panel": {}}, controls=False,
                    )
                    self.assertEqual(native.search_count(clear_domain), 23)
                    excluded = query({**params, "search_filter": "subcontract"})
                    self.assertEqual(excluded["totals"]["recordCount"], 0)
                    query({**params, "search_filter": "missing-native-filter"}, "ANALYSIS_FILTER_UNAVAILABLE")
                checks[f"{menu_key}.{view_type}"] = {"amount": amount, "records": count}
        # Keep the Action, Search View, filter name and dimensions unchanged while editing its native domain.
        original_search_arch = analysis_search_view.arch_db
        analysis_search_view.write({"arch_db": original_search_arch.replace("2026-02-15", "2026-02-01")})
        for view_type, (previous, drill_key, search_view_id) in pinned_search_queries.items():
            changed = analysis_contract(previous["scene_key"], view_type)
            changed_search = changed["searchContract"]
            matching_filter = next(row for row in changed_search["filters"] if row["key"] == "after_mid_feb")
            self.assertIn("2026-02-01", matching_filter["domain_raw"])
            self.assertEqual(changed_search["nativeIdentity"]["viewId"], search_view_id)
            current_revision = changed["layoutContract"][f"{view_type}Profile"]["queryRevision"]
            self.assertNotEqual(previous["query_revision"], current_revision)
            query(previous, "ANALYSIS_CONTRACT_CHANGED")
            query({**previous, "drilldown": drill_key}, "ANALYSIS_CONTRACT_CHANGED")
            if view_type == "pivot":
                query({**previous, "pivot_export": "xlsx"}, "ANALYSIS_CONTRACT_CHANGED")
            updated = {**previous, "query_revision": current_revision}
            self.assertEqual(query(updated)["totals"], {"recordCount": 23, "measures": {"labor_amount": 271}})
            query({**updated, "drilldown": drill_key}, "ANALYSIS_DRILLDOWN_CHANGED")
        analysis_search_view.write({"arch_db": original_search_arch})
        checks["search_revision"] = {"views": sorted(pinned_search_queries), "old_amount": 40, "new_amount": 271}
        # Exercise child pagination with native date buckets from the installed report.
        paging_project = self.env["project.project"].with_company(company).create({
            "name": "Analysis branch paging", "code": "ANALYSIS-PAGING", "company_id": company.id, "user_id": actor.id,
        })
        self.env["sc.labor.usage"].with_company(company).create([{
            "name": f"Analysis branch day {day}", "project_id": paging_project.id, "usage_date": f"2026-04-{day:02d}",
            "labor_team": "Analysis branch paging", "work_content": "Analysis branch paging",
            "worker_qty": 1, "work_hours": 1, "price_unit": 2,
        } for day in range(1, 27)])
        self.env.flush_all()
        native = env["sc.labor.subcontract.report"].with_context(allowed_company_ids=[company.id])
        profile = {
            "dimensions": [
                {"name": "project_id", "label": "Project", "fieldType": "many2one"},
                {"name": "fact_date", "label": "Date", "fieldType": "date"},
            ],
            "measures": [{"name": "labor_amount", "label": "Amount", "fieldType": "monetary"}],
            "defaults": {"rowGroupBy": ["project_id", "fact_date:day"], "columnGroupBy": [], "disableLinking": False},
        }
        paging_params = {
            "view_type": "pivot", "dimensions": ["project_id"], "measures": ["labor_amount"],
            "pivot_axes": {"row": ["project_id"], "column": []},
        }
        scope = [("company_id", "=", company.id), ("project_id", "=", paging_project.id)]
        root = run_native_analysis(native, scope, profile, paging_params)
        key = next(iter(root["pivotLinks"]["row"].values()))
        path = [{"key": key, "offset": 0}]
        first = run_native_analysis(native, scope, profile, {
            **paging_params, "pivot_branch": {"axis": "row", "path": path, "offset": 0},
        })
        last = run_native_analysis(native, scope, profile, {
            **paging_params, "pivot_branch": {"axis": "row", "path": path, "offset": first["nextOffset"]},
        })
        self.assertEqual([len(first["groups"]), len(last["groups"])], [25, 1])
        self.assertIsNone(last["nextOffset"])
        self.assertEqual(root["totals"], first["totals"])
        self.assertEqual(root["totals"], last["totals"])
        self.assertEqual(root["totals"], {"recordCount": 26, "measures": {"labor_amount": 52}})
        axis_profile = {**profile, "defaults": {**profile["defaults"],
                                                "rowGroupBy": ["project_id"], "columnGroupBy": ["fact_date:day"]}}
        axis_params = {**paging_params, "dimensions": ["project_id", "fact_date"],
                       "pivot_axes": {"row": ["project_id"], "column": ["fact_date"]},
                       "intervals": {"fact_date": "day"}, "pivot_window": {"row": 0, "column": 0}}
        first_columns = run_native_analysis(native, scope, axis_profile, axis_params)
        next_column = first_columns["pivotWindow"]["column"]["nextOffset"]
        self.assertEqual(next_column, 24)
        self.assertEqual(first_columns["pivotWindow"]["row"]["offset"], 0)
        last_columns = run_native_analysis(native, scope, axis_profile, {
            **axis_params, "pivot_window": {"row": 0, "column": next_column},
        })
        self.assertEqual(last_columns["pivotWindow"]["column"]["previousOffset"], 0)
        self.assertEqual(first_columns["pivotAxisEntries"]["row"], last_columns["pivotAxisEntries"]["row"])
        self.assertEqual([len(first_columns["groups"]), len(last_columns["groups"])], [24, 2])
        self.assertEqual(first_columns["totals"], last_columns["totals"])
        self.assertEqual(first_columns["totals"], root["totals"])
        hierarchy_project = self.env["project.project"].with_company(company).create({
            "name": "Analysis hierarchy scope", "code": "ANALYSIS-HIERARCHY", "company_id": company.id,
            "user_id": actor.id,
        })
        partner_fixture = self.env["res.partner"]
        hierarchy_root = partner_fixture.create({"name": "Analysis hierarchy root", "is_company": True})
        middle, hidden, other_project, other_company = partner_fixture.create([
            {"name": label, "parent_id": hierarchy_root.id}
            for label in ("Analysis hierarchy middle", "Analysis hierarchy denied", "Analysis other project",
                          "Analysis other company")
        ])
        leaf, detached, outside = partner_fixture.create([
            {"name": "Analysis hierarchy leaf", "parent_id": middle.id},
            {"name": "Analysis readable below denied", "parent_id": hidden.id},
            {"name": "Analysis unrelated contractor"},
        ])
        for scope_project, partner, amount in (
            (hierarchy_project, middle, 19), (hierarchy_project, leaf, 11), (hierarchy_project, outside, 60),
            (hierarchy_project, hidden, 800), (hierarchy_project, detached, 300),
            (projects[1], other_project, 600), (projects[2], other_company, 700),
        ):
            self.env["sc.labor.usage"].with_company(scope_project.company_id).create({
                "name": partner.name, "project_id": scope_project.id, "contractor_id": partner.id,
                "usage_date": "2026-05-11", "labor_team": "Analysis hierarchy", "work_content": "Scope comparison",
                "worker_qty": 1, "work_hours": 1, "price_unit": amount,
            })
        hierarchy_rule = self.env["ir.rule"].create({
            "name": "Native analysis hierarchy unreadable intermediate fixture",
            "model_id": self.env.ref("base.model_res_partner").id,
            "domain_force": repr([("id", "!=", hidden.id)]),
        })
        self.env.flush_all()
        self.assertEqual(native.env["res.partner"].search([("id", "in", (hidden | detached).ids)]), detached.with_env(native.env))
        for view_type, (previous, _, _) in pinned_search_queries.items():
            current = analysis_contract(previous["scene_key"], view_type)
            hierarchy_section = next(row for row in current["searchContract"]["search_panel"]["sections"]
                                     if row["field"] == "partner_id")
            hierarchy_key = hierarchy_section["native_locator"]
            request = {**previous, "search_filters": [], "project_id": hierarchy_project.id,
                       "query_revision": current["layoutContract"][f"{view_type}Profile"]["queryRevision"]}
            initial = query(request)
            self.assertEqual(initial["totals"], {"recordCount": 5, "measures": {"labor_amount": 1190}})
            panel = next(row for row in initial["search"]["panel"] if row["id"] == hierarchy_key)
            self.assertTrue(panel["hierarchical"])
            self.assertEqual(
                {item["id"]: (item["parentId"], item["count"]) for item in panel["values"]},
                {hierarchy_root.id: (None, 2), middle.id: (hierarchy_root.id, 2), leaf.id: (middle.id, 1),
                 outside.id: (None, 1)},
            )
            by_root = {**request, "search_panel": {hierarchy_key: [hierarchy_root.id]}}
            result = query(by_root)
            self.assertEqual(result["totals"], {"recordCount": 2, "measures": {"labor_amount": 30}})
            drill_key = result["groups"][0]["key"]
            drill_receipt = query({**by_root, "drilldown": drill_key})
            self.assertEqual(drill_receipt["recordCount"], 2)
            allowed_details = native.browse(drill_receipt["recordIds"])
            self.assertTrue(allowed_details)
            self.assertTrue({detail.partner_id.id for detail in allowed_details} <= {middle.id, leaf.id})
            by_leaf = {**request, "search_panel": {hierarchy_key: [leaf.id]}}
            self.assertEqual(query(by_leaf)["totals"], {"recordCount": 1, "measures": {"labor_amount": 11}})
            query({**by_leaf, "drilldown": drill_key}, "ANALYSIS_DRILLDOWN_CHANGED")
            for denied in (hidden, detached, other_project, other_company):
                query({**request, "search_panel": {hierarchy_key: denied.ids}}, "ANALYSIS_SEARCH_PANEL_UNAVAILABLE")
            if view_type == "pivot":
                workbook = query({**by_root, "pivot_export": "xlsx"})
                with ZipFile(BytesIO(b64decode(workbook["content_b64"]))) as archive:
                    sheet = archive.read("xl/worksheets/sheet1.xml")
                    self.assertIn(b"<v>30</v>", sheet)
                    self.assertNotIn(b"<v>800</v>", sheet)
        hierarchy_rule.unlink()
        checks["search_panel_hierarchy"] = {"views": sorted(pinned_search_queries), "amount": 30, "records": 2}
        return checks
