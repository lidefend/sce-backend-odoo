# -*- coding: utf-8 -*-
from copy import deepcopy

from lxml import etree
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval

from odoo.addons.smart_construction_core import core_extension
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.core.node_component_capabilities import NODE_CAPABILITIES
from odoo.addons.smart_core.delivery.scene_shell_compiler import (
    native_delegate_scene_key,
)
from odoo.addons.smart_core.core.form_structure_authority import resolve_form_structure_governance
from odoo.addons.smart_core.utils import contract_governance
from odoo.addons.smart_core.utils.contract_governance import apply_native_authority_domain_overrides


from odoo.addons.smart_core.core.contract_content_extensions import (
    apply_contract_content, requested_content_slots,
)


def _compile_industry_content(env, contract, context):
    context = dict(context or {})
    source = context.pop("source_contract", {})
    context["requested_slots"] = requested_content_slots(contract)
    result = apply_contract_content(contract, core_extension.smart_core_contract_content(env, source, context))
    return result if result != contract else None


from odoo.addons.smart_core.core.contract_source_extensions import apply_source_content


def _compile_source_content(env, source, context):
    declaration = core_extension.smart_core_source_content(env, source, context)
    return apply_source_content(env, source, declaration) if declaration is not None else source


@tagged("core_extension_v2_finalize")
class TestCoreExtensionV2Finalize(TransactionCase):
    @staticmethod
    def _native_delegate_scene_key(action, menu=None):
        action_xmlid = action.get_external_id().get(action.id, "")
        menu_xmlid = menu.get_external_id().get(menu.id, "") if menu else ""
        return native_delegate_scene_key(
            action_id=action.id,
            menu_id=menu.id if menu else 0,
            action_xmlid=action_xmlid,
            menu_xmlid=menu_xmlid,
        )

    @staticmethod
    def _effective_view_constraints(node):
        constraints = {}
        for attribute in ("groups", "invisible", "readonly", "required"):
            values = [
                current.get(attribute)
                for current in [node, *node.iterancestors()]
                if current.get(attribute) not in (None, "")
            ]
            constraints[attribute] = tuple(values)
        return constraints

    def _ensure_project_fixture(self):
        project = self.env["project.project"].search([], limit=1)
        if project:
            return project
        return self.env["project.project"].create({
            "name": "Contract authority fixture project",
        })

    def test_project_maintenance_form_uses_authoritative_business_sections(self):
        # Exercise the default project.form selection used by native consumers
        # that do not pin an action-specific form, rather
        # than inspecting only this module's intermediate inheritance node.
        arch = self.env["project.project"].get_view(view_type="form")["arch"]
        if isinstance(arch, (str, bytes)):
            arch = etree.fromstring(arch)

        sheet = arch.xpath("//form/sheet")[0]
        direct_groups = sheet.xpath("./group[@data-sc-anchor]")
        self.assertEqual(
            [group.get("string") for group in direct_groups[:4]],
            ["基本信息", "计划与责任", "责任矩阵", "关联业务"],
        )
        self.assertEqual(
            direct_groups[0].xpath(".//field/@name"),
            [
                "project_code", "partner_id", "project_type_id", "project_category_id",
                "operation_strategy", "location", "owner_contact", "contract_no", "phase_key",
            ],
        )
        self.assertEqual(
            direct_groups[1].xpath(".//field/@name"),
            [
                "initiation_date", "date_start", "start_date", "end_date", "user_id",
                "manager_id", "cost_manager_id", "doc_manager_id",
            ],
        )
        self.assertEqual(direct_groups[2].xpath("./field/@name"), ["responsibility_ids"])
        self.assertEqual(direct_groups[2].get("col"), "1")
        self.assertEqual(direct_groups[2].xpath("./field/@nolabel"), ["1"])
        related_business = direct_groups[3]
        self.assertEqual(related_business.get("data-sc-anchor"), "project-related-business")
        self.assertEqual(
            related_business.get("col"),
            "1",
            "the project view, rather than a frontend widget heuristic, owns the related-business width",
        )
        self.assertEqual(len(related_business.xpath("./notebook")), 1)
        collaboration_group = related_business.xpath(
            "./notebook/page[@name='sc_system']/group"
        )
        self.assertEqual(len(collaboration_group), 1)
        self.assertEqual(collaboration_group[0].get("col"), "1")

        profile_arch = self.env.ref(
            "smart_construction_core.view_project_form_sc_core"
        ).arch_db
        profile_layout_arch = self.env.ref(
            "smart_construction_core.view_project_form_sc_profile_layout"
        ).arch_db
        tender_arch = self.env.ref(
            "smart_construction_core.view_project_form_inherit_tender"
        ).arch_db
        profile_tree = etree.fromstring(profile_arch.encode())
        profile_layout_tree = etree.fromstring(profile_layout_arch.encode())
        tender_tree = etree.fromstring(tender_arch.encode())
        notebook_move = ".//xpath[@expr='//sheet/notebook' and @position='move']"
        self.assertIn("sc_project_related_business", profile_arch)
        self.assertFalse(profile_tree.xpath(notebook_move))
        self.assertIn("sc_project_related_business", profile_layout_arch)
        self.assertEqual(len(profile_layout_tree.xpath(notebook_move)), 1)
        self.assertFalse(tender_tree.xpath(notebook_move))

        expected_identity_columns = {
            "wbs_ids": ["name", "code"],
            "boq_line_ids": ["name", "code"],
            "work_ids": ["name", "code"],
            "contract_ids": ["subject", "name"],
            "document_ids": ["name", "wbs_id"],
            "tender_bid_ids": ["tender_name", "tender_round"],
        }
        for field_name, expected_columns in expected_identity_columns.items():
            field = related_business.xpath(
                f".//field[@name='{field_name}' and not(ancestor::field)]"
            )[0]
            self.assertEqual(
                field.xpath("./tree/field/@name")[:2],
                expected_columns,
                f"{field_name} must expose record identity before auxiliary columns",
            )

        projection = self.env["app.view.config"].with_context(
            contract_projection_readonly=True,
        )._generate_from_fields_view_get("project.project", "form")
        projected_subviews = (projection.arch_parsed or {}).get("subviews") or {}
        for field_name, expected_columns in expected_identity_columns.items():
            projected_tree = (projected_subviews.get(field_name) or {}).get("tree") or {}
            projected_columns = projected_tree.get("columns") or []
            projected_names = [
                column.get("name") if isinstance(column, dict) else column
                for column in projected_columns
            ]
            self.assertEqual(
                projected_names[:2],
                expected_columns,
                f"{field_name} parser projection must preserve the native tree identity order",
            )
            projected_occurrences = projected_tree.get("column_occurrences") or []
            occurrence_names = [
                occurrence.get("name") if isinstance(occurrence, dict) else occurrence
                for occurrence in projected_occurrences
            ]
            if occurrence_names:
                self.assertEqual(
                    occurrence_names[:2],
                    expected_columns,
                    f"{field_name} occurrence order must match the native tree",
                )

        page_names = related_business.xpath("./notebook/page/@name")
        self.assertLess(page_names.index("sc_cockpit"), page_names.index("sc_construction"))
        operation_page = related_business.xpath("./notebook/page[@name='sc_construction']")[0]
        self.assertEqual(operation_page.get("string"), "经营概况")
        self.assertEqual(
            operation_page.xpath("./group/@string"),
            ["录入来源", "成本与进度"],
        )

        auxiliary_fields = related_business.xpath("./notebook/page[@name='sc_system']/group/field/@name")
        self.assertEqual(auxiliary_fields[:2], ["label_tasks", "tag_ids"])
        self.assertEqual(len(arch.xpath("//field[@name='responsibility_ids' and not(ancestor::field)]")), 1)
        self.assertEqual(len(arch.xpath("//field[@name='partner_id' and not(ancestor::field)]")), 1)
        self.assertEqual(len(arch.xpath("//form/header//field[@name='lifecycle_state']")), 1)
        self.assertEqual(len(arch.xpath("//sheet//field[@name='lifecycle_state']")), 0)

        callout = " ".join(arch.xpath("//sheet/div[contains(@class, 'alert')]/text()"))
        self.assertNotIn("自动保存", callout)
        # The draft callout (保存修改/提交立项 alert) was retired in the
        # fe-contract-runtime view refactor; the submit action is now the
        # authoritative header button instead of an alert copy.
        header_actions = arch.xpath("//form/header/button/@string")
        self.assertIn("提交立项", header_actions)

    def test_project_maintenance_form_preserves_moved_field_constraints(self):
        base_view = self.env.ref("project.edit_project")
        base_arch = etree.fromstring(base_view.arch_db.encode())
        merged_arch = self.env.ref(
            "smart_construction_core.view_project_form_sc_core"
        )._get_combined_arch()
        if isinstance(merged_arch, (str, bytes)):
            merged_arch = etree.fromstring(merged_arch)

        for field_name in ("partner_id", "user_id", "date_start", "label_tasks", "tag_ids"):
            base_nodes = base_arch.xpath(
                f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            )
            merged_nodes = merged_arch.xpath(
                f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            )
            self.assertEqual(len(base_nodes), 1, f"base field identity is ambiguous: {field_name}")
            self.assertEqual(len(merged_nodes), 1, f"moved field identity is ambiguous: {field_name}")
            self.assertEqual(
                self._effective_view_constraints(merged_nodes[0]),
                self._effective_view_constraints(base_nodes[0]),
                f"moved field constraints changed: {field_name}",
            )

        restricted_fields = (
            "project_code", "project_type_id", "project_category_id", "operation_strategy",
            "location", "owner_contact", "contract_no", "phase_key", "initiation_date",
            "start_date", "end_date", "manager_id", "cost_manager_id", "doc_manager_id",
            "responsibility_ids",
        )
        for field_name in restricted_fields:
            node = merged_arch.xpath(
                f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            )[0]
            effective_groups = ",".join(self._effective_view_constraints(node)["groups"])
            self.assertIn(
                "smart_construction_core.group_sc_cap_project_read",
                effective_groups,
                f"project-read visibility constraint was lost: {field_name}",
            )

        company = self.env.ref("base.main_company")
        internal_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "project-form-without-capability",
            "login": "project-form-without-capability",
            "email": "project-form-without-capability@example.com",
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        project_reader = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "project-form-with-capability",
            "login": "project-form-with-capability",
            "email": "project-form-with-capability@example.com",
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [
                self.env.ref("smart_construction_core.group_sc_cap_project_read").id,
            ])],
        })
        view_id = self.env.ref("smart_construction_core.view_project_form_sc_core").id
        without_capability = etree.fromstring(
            self.env["project.project"].with_user(internal_user).get_view(
                view_id=view_id, view_type="form"
            )["arch"].encode()
        )
        with_capability = etree.fromstring(
            self.env["project.project"].with_user(project_reader).get_view(
                view_id=view_id, view_type="form"
            )["arch"].encode()
        )
        for field_name in restricted_fields:
            selector = f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            self.assertFalse(without_capability.xpath(selector), field_name)
            self.assertTrue(with_capability.xpath(selector), field_name)
        for field_name in ("partner_id", "user_id", "date_start"):
            selector = f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            self.assertTrue(without_capability.xpath(selector), field_name)
            self.assertTrue(with_capability.xpath(selector), field_name)

    def test_project_ledger_entry_owns_the_complete_record_composition(self):
        # 项目台账 is the single project record entry: the duplicate
        # 项目信息编辑 entry is retired and its complete master-data composition
        # was carried into the ledger's pinned record form. No second entry may
        # re-appear on the same model.
        self.assertFalse(
            self.env.ref(
                "smart_construction_core.menu_sc_product_project_edit_v1",
                raise_if_not_found=False,
            ),
            "the duplicate 项目信息编辑 menu must stay retired",
        )
        self.assertFalse(
            self.env.ref(
                "smart_construction_core.action_sc_product_project_edit_v1",
                raise_if_not_found=False,
            ),
            "the duplicate 项目信息编辑 action must stay retired",
        )
        action = self.env.ref("smart_construction_core.action_sc_project_list")
        dedicated = self.env.ref("smart_construction_core.view_project_overview_form")
        form_bindings = action.view_ids.filtered(lambda row: row.view_mode == "form")
        self.assertEqual(form_bindings.mapped("view_id"), dedicated)

        arch = dedicated._get_combined_arch()
        if isinstance(arch, (str, bytes)):
            arch = etree.fromstring(arch)

        # Capability is declared by the entry and consumed through
        # entryCapabilities; the action-scoped view stays presentation-only and
        # must not carry capability attributes of its own.
        self.assertIsNone(arch.get("create"))
        self.assertIsNone(arch.get("delete"))
        declared = safe_eval(action.context or "{}", {"context": {}})
        self.assertIs(declared.get("create"), False)
        self.assertIs(declared.get("delete"), False)
        self.assertEqual(
            arch.xpath("//form/header"),
            [],
            "the ledger form owns lifecycle handling inside the sheet, not a second header",
        )
        self.assertEqual(
            len(arch.xpath("//button[@name='action_sc_submit']")),
            1,
            "the record form must expose exactly one 提交立项 action",
        )
        lifecycle = arch.xpath("//field[@name='lifecycle_state']")
        self.assertEqual(len(lifecycle), 1)
        self.assertEqual(lifecycle[0].get("readonly"), "1")

        direct_groups = arch.xpath("//form/sheet/group[@data-sc-anchor]")
        self.assertEqual(
            [group.get("string") for group in direct_groups],
            [
                "办理前检查", "项目身份", "业务主体与项目属性", "联系信息与合同关联",
                "项目安排日期", "计划开竣工日期", "责任信息", "责任矩阵",
                "工程结构与工作包", "项目说明", "协作资料", "系统追溯",
            ],
        )
        groups = {
            group.get("data-sc-anchor"): group
            for group in direct_groups
        }
        self.assertEqual(
            groups["project-identity"].xpath(".//field/@name"),
            [
                "name", "phase_key",
            ],
        )
        self.assertEqual(
            groups["project-entity"].xpath(".//field/@name"),
            [
                "partner_id", "project_type_id", "project_category_id",
                "operation_strategy", "company_id",
            ],
        )
        self.assertEqual(
            groups["project-contact"].xpath(".//field/@name"),
            ["location", "owner_contact", "contract_no"],
        )
        self.assertEqual(
            groups["project-arrangement"].xpath(".//field/@name"),
            ["initiation_date", "date_start", "date"],
        )
        self.assertEqual(
            groups["project-schedule"].xpath(".//field/@name"),
            ["start_date", "end_date"],
        )
        self.assertEqual(
            groups["project-responsible"].xpath(".//field/@name"),
            ["manager_id", "cost_manager_id", "doc_manager_id"],
        )
        date_range = groups["project-arrangement"].xpath("./field[@name='date_start']")
        self.assertEqual(len(date_range), 1)
        self.assertEqual(date_range[0].get("string"), "项目周期")
        self.assertEqual(date_range[0].get("widget"), "daterange")
        self.assertIn("end_date_field", date_range[0].get("options") or "")
        responsibility = groups["project-responsibility-matrix"].xpath(
            "./field[@name='responsibility_ids']"
        )
        self.assertEqual(len(responsibility), 1)
        self.assertEqual(responsibility[0].get("nolabel"), "1")
        self.assertEqual(responsibility[0].xpath("./tree/@editable"), ["bottom"])
        self.assertEqual(
            responsibility[0].xpath("./tree/field/@name"),
            ["role_key", "user_id", "note"],
        )
        self.assertEqual(
            {
                anchor for anchor in (
                    "project-description", "project-collaboration", "project-system-trace",
                )
                if groups[anchor].get("data-sc-navigation-role") == "subordinate"
            },
            {"project-description", "project-collaboration", "project-system-trace"},
        )
        self.assertEqual(groups["project-system-trace"].get("data-sc-collapsible"), "1")
        self.assertEqual(
            groups["project-system-trace"].get("data-sc-collapsed-by-default"),
            "1",
        )

        work, = groups["project-work-packages"].xpath("./field[@name='work_ids']")
        self.assertEqual(work.xpath("./tree/@editable"), ["bottom"])
        self.assertEqual(work.xpath("./tree/field/@name"), ["name", "code", "level_type", "parent_id"])
        excluded_cross_business_fields = {
            "task_ids", "tender_bid_ids", "wbs_ids", "boq_line_ids",
            "contract_ids", "document_ids", "budget_active_id", "progress_entry_count",
        }
        top_level_fields = set(
            arch.xpath("//form//field[not(ancestor::field)]/@name")
        )
        self.assertFalse(excluded_cross_business_fields & top_level_fields)
        self.assertEqual(
            arch.xpath("//field[@name='analytic_account_id']/@readonly"),
            ["1"],
            "the system accounting relation is visible but not newly editable",
        )

        default_arch = self.env["project.project"].get_view(view_type="form")["arch"]
        if isinstance(default_arch, (str, bytes)):
            default_arch = etree.fromstring(default_arch)
        self.assertTrue(default_arch.xpath("//field[@name='tender_bid_ids']"))
        self.assertTrue(default_arch.xpath("//field[@name='wbs_ids']"))
        self.assertTrue(default_arch.xpath("//field[@name='contract_ids']"))
        self.assertTrue(default_arch.xpath("//field[@name='document_ids']"))

    def test_project_dashboard_keeps_aggregates_with_permission_based_editing(self):
        action = self.env.ref("smart_construction_core.action_project_dashboard")
        dashboard_kanban = self.env.ref(
            "smart_construction_core.view_project_project_kanban_dashboard"
        )
        dashboard_form = self.env.ref(
            "smart_construction_core.view_project_dashboard_readonly_form"
        )
        bindings = action.view_ids.sorted("sequence")

        self.assertEqual(
            [(row.view_mode, row.view_id.id or False) for row in bindings],
            [
                ("kanban", dashboard_kanban.id),
                ("tree", False),
                ("form", dashboard_form.id),
            ],
        )

        arch = dashboard_form._get_combined_arch()
        if isinstance(arch, (str, bytes)):
            arch = etree.fromstring(arch)
        # The view stays capability-neutral and record editing follows permissions.
        for attribute in ("create", "edit", "delete", "duplicate"):
            self.assertNotIn(arch.get(attribute), ("0", "false", "False"), attribute)
        denial = safe_eval(action.context or "{}", {"context": {}})
        self.assertIs(denial.get("create"), False)
        self.assertNotIn("edit", denial)
        self.assertIs(denial.get("delete"), False)
        self.assertIs(denial.get("no_duplicate"), True)
        for field_name in ("tender_bid_ids", "contract_ids", "document_ids"):
            fields = arch.xpath(
                "//field[@name=$name and not(ancestor::field)]",
                name=field_name,
            )
            self.assertTrue(fields, field_name)

        project = self._ensure_project_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_kanban")
        handler = UiContractV2Handler(
            self.env,
            su_env=self.env["ir.model"].sudo().env,
        )
        params = {
            "scene_key": self._native_delegate_scene_key(action, menu),
            "model": "project.project",
            "view_type": "form",
            "record_id": project.id,
            "action_id": action.id,
            "menu_id": menu.id,
            "render_profile": "edit",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": [
                *WEB_CLIENT_CONTRACT_CAPABILITIES,
                *NODE_CAPABILITIES.values(),
            ],
        }
        source, _meta = handler._dispatch_native_surface_source(
            self.env,
            self.env["ir.model"].sudo().env,
            {**params, "subject": "action"},
        )
        self.assertEqual(source["view_id"], dashboard_form.id, source.get("view_ids_by_type"))
        result = handler.handle(params)
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok", True), envelope)
        contract = envelope["data"]
        global_status = contract["statusContract"]["globalStatus"]
        self.assertEqual(global_status["effectiveRenderProfile"], "edit", global_status)
        self.assertEqual(global_status["pageAuth"], "edit", global_status)
        entry_capabilities = global_status["entryCapabilities"]
        for operation in ("create", "unlink", "duplicate"):
            self.assertIs(entry_capabilities[operation], False, (operation, entry_capabilities))
            self.assertIs(global_status["effectiveRecordCapabilities"][operation], False,
                          (operation, global_status["effectiveRecordCapabilities"]))
        self.assertIs(entry_capabilities["write"], True, entry_capabilities)
        self.assertIs(global_status["effectiveRecordCapabilities"]["write"], True, global_status)

        projected_subviews = set()

        def collect_projected_subviews(value):
            if isinstance(value, list):
                for item in value:
                    collect_projected_subviews(item)
                return
            if not isinstance(value, dict):
                return
            field_name = value.get("fieldCode")
            for source_key in ("fieldInfo", "fieldDescriptor", "componentConfig"):
                field_info = value.get(source_key) or {}
                if field_name and (field_info.get("subview") or {}).get("tree"):
                    projected_subviews.add(field_name)
            for item in value.values():
                collect_projected_subviews(item)

        collect_projected_subviews(contract["layoutContract"]["containerTree"])
        self.assertTrue(
            {"tender_bid_ids", "contract_ids", "document_ids"}
            <= projected_subviews,
            projected_subviews,
        )
        self.assertIn(
            "form.save",
            {
                row.get("actionId")
                for row in contract["actionContract"]["actionRuleList"]
                if row.get("visible", True)
            },
        )

    def test_project_ledger_entry_capability_follows_permission_contract(self):
        # 项目台账 is the single project record entry. Creation stays owned by
        # 新项目立项 and deletion stays outside the record surface, but record
        # maintenance is no longer hard-denied on the entry: editing follows the
        # permission contract, group-gated fields and ACL instead of a dedicated
        # read-only page.
        action = self.env.ref("smart_construction_core.action_sc_project_list")
        declared = safe_eval(action.context or "{}", {"context": {}})
        self.assertIs(declared.get("create"), False)
        self.assertIs(declared.get("delete"), False)
        self.assertIs(declared.get("no_duplicate"), True)
        self.assertIsNot(
            declared.get("edit"),
            False,
            "record maintenance must not be hard-denied by the entry contract",
        )

        form_binding = action.view_ids.filtered(lambda row: row.view_mode == "form")
        self.assertEqual(len(form_binding), 1, action.view_ids)
        # The ledger form binding stays on the overview composition it has always
        # served: the entry, not the form, owns the capability, and a persisted
        # low-code orchestration on the daily runtime targets that composition.
        self.assertEqual(
            form_binding.view_id,
            self.env.ref("smart_construction_core.view_project_overview_form"),
        )
        arch = form_binding.view_id._get_combined_arch()
        if isinstance(arch, (str, bytes)):
            arch = etree.fromstring(arch)
        for attribute in ("create", "edit", "delete", "duplicate"):
            self.assertNotIn(arch.get(attribute), ("0", "false", "False"), attribute)

        project = self._ensure_project_fixture()
        menu = self.env.ref("smart_construction_core.menu_sc_project_project")
        handler = UiContractV2Handler(
            self.env,
            su_env=self.env["ir.model"].sudo().env,
        )
        params = {
            "scene_key": self._native_delegate_scene_key(action, menu),
            "model": "project.project",
            "view_type": "form",
            "record_id": project.id,
            "action_id": action.id,
            "menu_id": menu.id,
            "render_profile": "edit",
            "client_type": "web_pc",
            "accepted_contract_versions": ["2.7.x"],
        }
        result = handler.handle(params)
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
        self.assertTrue(envelope.get("ok", True), envelope)
        global_status = envelope["data"]["statusContract"]["globalStatus"]
        entry_capabilities = global_status["entryCapabilities"]
        effective = global_status["effectiveRecordCapabilities"]
        for operation in ("create", "unlink", "duplicate"):
            self.assertIs(entry_capabilities[operation], False, (operation, entry_capabilities))
            self.assertIs(effective[operation], False, (operation, effective))
        self.assertIs(entry_capabilities["write"], True, entry_capabilities)
        self.assertIs(effective["write"], True, effective)

        # The read-only boundary is now carried by ACL, not by the entry:
        # 项目台账 stays read-only for the read-only capability group.
        acl = self.env["ir.model.access"].search([
            ("model_id.model", "=", "project.project"),
            ("group_id", "=", self.env.ref(
                "smart_construction_core.group_sc_cap_project_read"
            ).id),
        ])
        self.assertTrue(acl, "project.project read-only ACL must exist")
        self.assertFalse(
            any(row.perm_write for row in acl),
            "the read-only capability group must not gain write access",
        )

    def test_project_ledger_form_preserves_field_and_child_acl_boundaries(self):
        # The master-data fields carried into 项目台账 keep the exact
        # domain/context/options/widget and effective constraints of the model's
        # authoritative form; carry-over must not re-open a field boundary.
        ledger = self.env.ref("smart_construction_core.view_project_overview_form")
        ledger_arch = ledger._get_combined_arch()
        if isinstance(ledger_arch, (str, bytes)):
            ledger_arch = etree.fromstring(ledger_arch)
        default_arch = self.env["project.project"].get_view(view_type="form")["arch"]
        if isinstance(default_arch, (str, bytes)):
            default_arch = etree.fromstring(default_arch)

        constraint_mismatches = []
        carried_scopes = {
            "partner_id": "project-entity",
            "date_start": "project-arrangement",
            "date": "project-arrangement",
            "tag_ids": "project-collaboration",
            "description": "project-description",
        }
        for field_name, scope in carried_scopes.items():
            source_nodes = default_arch.xpath(
                f"//sheet//field[@name='{field_name}' and not(ancestor::field)]"
            )
            target_nodes = ledger_arch.xpath(
                f"//sheet//group[@data-sc-anchor='{scope}']//field[@name='{field_name}']"
            )
            self.assertEqual(len(source_nodes), 1, f"source field identity is ambiguous: {field_name}")
            self.assertEqual(len(target_nodes), 1, f"carried field identity is ambiguous: {field_name}")
            target_constraints = self._effective_view_constraints(target_nodes[0])
            source_constraints = self._effective_view_constraints(source_nodes[0])
            if target_constraints != source_constraints:
                constraint_mismatches.append(
                    f"{field_name}.constraints: {target_constraints!r} != {source_constraints!r}"
                )
            for attribute in ("domain", "context", "options", "widget"):
                source_value = source_nodes[0].get(attribute)
                target_value = target_nodes[0].get(attribute)
                if source_value not in (None, "") and target_value != source_value:
                    constraint_mismatches.append(
                        f"{field_name}.{attribute}: {target_value!r} != {source_value!r}"
                    )
        self.assertFalse(
            constraint_mismatches,
            "carried master-data composition changed source field behavior:\n"
            + "\n".join(constraint_mismatches),
        )

        fields_meta = self.env["project.project"].fields_get(
            [
                "name", "project_code", "partner_id", "project_type_id",
                "project_category_id", "operation_strategy", "date_start", "date",
                "responsibility_ids", "analytic_account_id",
            ],
            attributes=["required", "readonly", "domain", "type", "relation"],
        )
        self.assertTrue(fields_meta["name"]["required"])
        self.assertTrue(fields_meta["project_code"]["readonly"])
        self.assertTrue(fields_meta["operation_strategy"]["required"])
        self.assertEqual(fields_meta["project_type_id"]["relation"], "sc.dictionary")
        self.assertEqual(fields_meta["responsibility_ids"]["relation"], "project.responsibility")

        project_type = ledger_arch.xpath(
            "//group[@data-sc-anchor='project-entity']//field[@name='project_type_id']"
        )[0]
        self.assertIn("project_type", str(fields_meta["project_type_id"].get("domain")))
        self.assertIsNotNone(project_type)
        self.assertTrue(
            ledger_arch.xpath(
                "//group[@data-sc-anchor='project-entity']//field[@name='project_category_id' and @invisible='1']"
            )
        )
        self.assertTrue(
            ledger_arch.xpath(
                "//group[@data-sc-anchor='project-entity']//field[@name='operation_strategy']"
            )
        )

        company = self.env.ref("base.main_company")
        project_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "project-information-user",
            "login": "project-information-user",
            "email": "project-information-user@example.com",
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [
                self.env.ref("smart_construction_core.group_sc_cap_project_user").id,
            ])],
        })
        project_manager = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "project-information-manager",
            "login": "project-information-manager",
            "email": "project-information-manager@example.com",
            "company_id": company.id,
            "company_ids": [(6, 0, [company.id])],
            "groups_id": [(6, 0, [
                self.env.ref("smart_construction_core.group_sc_cap_project_manager").id,
            ])],
        })
        user_arch = etree.fromstring(
            self.env["project.project"].with_user(project_user).get_view(
                view_id=ledger.id, view_type="form"
            )["arch"].encode()
        )
        manager_arch = etree.fromstring(
            self.env["project.project"].with_user(project_manager).get_view(
                view_id=ledger.id, view_type="form"
            )["arch"].encode()
        )
        self.assertTrue(user_arch.xpath("//field[@name='responsibility_ids']"))
        self.assertTrue(manager_arch.xpath("//field[@name='responsibility_ids']"))
        self.assertFalse(
            self.env["project.responsibility"].with_user(project_user).check_access_rights(
                "write", raise_exception=False
            )
        )
        self.assertTrue(
            self.env["project.responsibility"].with_user(project_manager).check_access_rights(
                "write", raise_exception=False
            )
        )

        self.assertFalse(user_arch.xpath("//field[@name='work_ids']"))
        self.assertEqual(len(manager_arch.xpath("//field[@name='work_ids']/tree[@editable='bottom']")), 1)
        work = self.env["construction.work.breakdown"].with_user(project_user)
        self.assertFalse(work.env.su)
        self.assertTrue(work.check_access_rights("read", raise_exception=False))
        for operation in ("create", "write", "unlink"):
            self.assertFalse(work.check_access_rights(operation, raise_exception=False))
        project = self.env["project.project"].create({"name": "Work package permissions", "user_id": project_user.id})
        manager_work = self.env["construction.work.breakdown"].with_user(project_manager)
        package = manager_work.create({"name": "Site preparation", "project_id": project.id})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            work.create({"name": "Unauthorized package", "project_id": project.id, "plan_id": package.plan_id.id})
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            package.with_user(project_user).write({"name": "Unauthorized edit"})
        other = self.env["project.project"].create({"name": "Separate site", "user_id": project_manager.id})
        foreign = manager_work.create({"name": "Other site", "project_id": other.id})
        parent_field, = manager_arch.xpath("//field[@name='work_ids']/tree/field[@name='parent_id']")
        domain = safe_eval(parent_field.get("domain"), {"parent": project.with_user(project_manager)})
        self.assertNotIn(foreign, manager_work.search(domain))
        with self.assertRaisesRegex(ValidationError, "同一项目"), self.env.cr.savepoint():
            package.write({"parent_id": foreign.id})
        version = self.env["construction.wbs.plan"].with_user(project_manager).create({
            "name": "Alternative", "project_id": project.id, "version_code": "V2.0",
        })
        alternate = manager_work.create({"name": "Alternative phase", "project_id": project.id, "plan_id": version.id})
        with self.assertRaisesRegex(ValidationError, "同一 WBS 版本"), self.env.cr.savepoint():
            package.write({"parent_id": alternate.id})
        self.assertFalse(package.parent_id)

    def test_progress_work_package_requires_matching_project(self):
        company = self.env.company
        manager = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Progress package manager", "login": "progress-package-manager",
            "company_id": company.id, "company_ids": [(6, 0, company.ids)],
            "groups_id": [(6, 0, [
                self.env.ref("base.group_user").id,
                self.env.ref("smart_construction_core.group_sc_role_project_manager").id,
            ])],
            "notification_type": "inbox",
        })
        entries = self.env["project.progress.entry"].with_user(manager).with_context(
            allowed_company_ids=company.ids,
        )
        self.assertFalse(entries.env.su)
        first, second = self.env["project.project"].create([
            {"name": name, "user_id": manager.id, "company_id": company.id}
            for name in ("Progress site A", "Progress site B")
        ]).with_env(entries.env)
        a, b = entries.env["construction.work.breakdown"].create([
            {"name": site.name, "project_id": site.id, "level_type": "work_package"}
            for site in (first, second)
        ])
        vals = {"qty_done": 2, "progress_rate": 35}
        left, right = entries.create([
            dict(vals, project_id=first.id, wbs_id=a.id),
            dict(vals, project_id=second.id, wbs_id=b.id),
        ])
        for row, site in ((left, first), (right, second)):
            row.write({"qty_done": 3})
            self.assertEqual((row.project_id, row.wbs_id.project_id, row.qty_done), (site, site, 3))
        print(f"PROGRESS_PM_PAIR=uid:{manager.id} projects:{first.id},{second.id} packages:{a.id},{b.id}", flush=True)
        for operation, change in (
            ("create", dict(vals, project_id=first.id, wbs_id=b.id)),
            ("write_package", {"wbs_id": b.id}),
            ("write_project", {"project_id": second.id}),
        ):
            with self.subTest(operation=operation), self.env.cr.savepoint() as attempt:
                with self.assertRaises(ValidationError):
                    if operation == "create":
                        entries.create(change)
                    else:
                        left.write(change)
                attempt.rollback()
        left.invalidate_recordset()
        self.assertEqual((left.project_id, left.wbs_id), (first, a))

    def test_project_cross_business_entries_remain_role_reachable(self):
        expected_entries = (
            (
                "smart_construction_core.menu_sc_project_wbs",
                "smart_construction_core.action_exec_structure_wbs",
                "construction.work.breakdown",
            ),
            (
                "smart_construction_core.menu_sc_project_tender",
                "smart_construction_core.action_tender_bid",
                "tender.bid",
            ),
            (
                "smart_construction_core.menu_sc_project_documents",
                "smart_construction_core.action_sc_project_document",
                "sc.project.document",
            ),
        )
        for menu_xmlid, action_xmlid, model_name in expected_entries:
            menu = self.env.ref(menu_xmlid)
            action = self.env.ref(action_xmlid)
            self.assertTrue(menu.active, menu_xmlid)
            self.assertEqual(menu.action, action, menu_xmlid)
            self.assertEqual(action.res_model, model_name, action_xmlid)
            self.assertTrue(menu.groups_id, f"{menu_xmlid} must have an explicit role boundary")

    def _base_project_contract(self):
        return {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "form",
                        "containerId": "root",
                        "children": [
                            {
                                "type": "group",
                                "containerId": "base",
                                "children": [
                                    {"type": "field", "name": "user_id", "widgetId": "field.user_id"},
                                    {"type": "field", "name": "partner_id", "widgetId": "field.partner_id"},
                                    {"type": "field", "name": "manager_id", "widgetId": "field.manager_id"},
                                ],
                            }
                        ],
                    }
                ],
            },
            "statusContract": {
                "globalStatus": {"pageAuth": "edit"},
                "widgetStatus": [
                    {"widgetId": "field.user_id", "visible": True},
                    {"widgetId": "field.partner_id", "visible": True},
                ],
            },
            "runtimeContract": {},
        }

    def _field_nodes(self, value, *, include_widget_list=True):
        nodes = []
        if isinstance(value, list):
            for item in value:
                nodes.extend(self._field_nodes(item, include_widget_list=include_widget_list))
            return nodes
        if not isinstance(value, dict):
            return nodes
        if value.get("type") == "field" or str(value.get("widgetId") or "").startswith("field."):
            nodes.append(value)
        keys = ["children", "tabs", "pages", "nodes", "items"]
        if include_widget_list:
            keys.append("widgetList")
        for key in keys:
            nodes.extend(self._field_nodes(value.get(key), include_widget_list=include_widget_list))
        return nodes

    def test_finalize_handles_non_dict_context_without_mutation(self):
        contract = self._base_project_contract()

        projected = _compile_industry_content(None, contract, None)

        self.assertIsNone(projected)
        self.assertIn("field.user_id", {row["widgetId"] for row in contract["statusContract"]["widgetStatus"]})

    def test_project_form_finalize_does_not_redefine_page_structure(self):
        contract = self._base_project_contract()
        source = {"model": "project.project", "view_type": "form", "render_profile": "edit"}

        projected = _compile_industry_content(
            self.env,
            contract,
            {"source_contract": source, "view_type": "form"},
        )

        # P0 injects the canonical workflow contract after native projection.
        # The P1 hook may normalize the V2.7 wire, but it must not rebuild or
        # redefine the project page graph.
        effective = projected or contract
        self.assertEqual(effective["layoutContract"]["containerTree"], contract["layoutContract"]["containerTree"])
        self.assertEqual(effective["statusContract"], contract["statusContract"])
        self.assertNotIn("componentRegistry", effective["layoutContract"])
        self.assertEqual(contract["layoutContract"], self._base_project_contract()["layoutContract"])
        self.assertEqual(contract["statusContract"], self._base_project_contract()["statusContract"])
        self.assertEqual(
            {row["widgetId"] for row in contract["statusContract"]["widgetStatus"]},
            {"field.user_id", "field.partner_id"},
        )
        native_data = {
            "model": "project.project",
            "view_type": "form",
            "fields": {
                "user_id": {"type": "many2one", "string": "Project Manager"},
                "partner_id": {"type": "many2one", "string": "Customer"},
            },
            "views": {"form": {"layout": [{"type": "field", "name": "user_id"}]}},
        }
        apply_native_authority_domain_overrides(native_data, "user")
        self.assertEqual(native_data["fields"]["user_id"]["string"], "Project Manager")
        self.assertNotEqual(native_data["fields"]["partner_id"]["string"], "业主单位")
        self.assertFalse(any(
            _field.get("name") == "responsibility_ids"
            for _field in native_data["views"]["form"]["layout"]
        ))

    def test_project_create_profile_does_not_add_collaborators(self):
        contract = self._base_project_contract()
        projected = _compile_industry_content(
            self.env,
            contract,
            {"source_contract": {"model": "project.project", "view_type": "form", "render_profile": "create"}},
        )

        result = projected or contract
        self.assertEqual(result["layoutContract"], contract["layoutContract"])
        self.assertEqual(result["statusContract"], contract["statusContract"])
        field_names = {
            row.get("name") or str(row.get("widgetId") or "").replace("field.", "")
            for row in self._field_nodes(result["layoutContract"]["containerTree"], include_widget_list=False)
        }
        self.assertNotIn("responsibility_ids", field_names)
        self.assertNotIn("collaborator_ids", field_names)

    def test_explicit_project_form_view_keeps_native_field_membership(self):
        contract = self._base_project_contract()

        projected = _compile_industry_content(
            self.env,
            contract,
            {
                "source_contract": {
                    "model": "project.project",
                    "view_type": "form",
                    "render_profile": "readonly",
                },
                "view_type": "form",
                "meta": {"params": {"viewId": 1700}},
            },
        )

        result = projected or contract
        self.assertEqual(result["layoutContract"], contract["layoutContract"])
        self.assertEqual(result["statusContract"], contract["statusContract"])
        field_names = {
            row.get("name") or str(row.get("widgetId") or "").replace("field.", "")
            for row in self._field_nodes(result["layoutContract"]["containerTree"], include_widget_list=False)
        }
        self.assertEqual(field_names, {"user_id", "partner_id", "manager_id"})

    def test_non_project_contract_is_unchanged_without_workflow_record(self):
        contract = self._base_project_contract()

        projected = _compile_industry_content(
            self.env,
            contract,
            {"source_contract": {"model": "res.partner", "view_type": "tree"}, "view_type": "tree"},
        )

        self.assertIsNone(projected)

    def test_partner_field_hiding_is_a_published_page_declaration(self):
        def final_partner_visible_fields():
            action = self.env.ref("base.action_partner_form", raise_if_not_found=False)
            view = self.env.ref("base.view_partner_form")
            result = UiContractV2Handler(
                self.env,
                su_env=self.env["ir.model"].sudo().env,
            ).handle({
                "scene_key": self._native_delegate_scene_key(action),
                "op": "model",
                "model": "res.partner",
                "action_id": action.id if action else 0,
                "view_id": view.id,
                "view_type": "form",
                "render_profile": "edit",
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": [
                    *WEB_CLIENT_CONTRACT_CAPABILITIES,
                    *NODE_CAPABILITIES.values(),
                ],
            })
            result = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result
            self.assertTrue(result.get("ok", True), result.get("error"))
            nodes = self._field_nodes(
                ((result.get("data") or {}).get("layoutContract") or {}).get("containerTree") or []
            )
            return {
                row.get("fieldCode") or row.get("name") or str(row.get("widgetId") or "").replace("field.", "")
                for row in nodes
                if (row.get("componentConfig") or {}).get("surfaceRole") != "hidden"
            }

        baseline_visible = final_partner_visible_fields()
        self.assertNotIn("country_id", baseline_visible)
        self.assertNotIn("user_id", baseline_visible)
        self.assertIn("category_id", baseline_visible)

        configs = self.env["ui.business.config.contract"].sudo()._effective_view_orchestration_contracts(
            "res.partner",
            view_type="form",
            action_id=None,
            view_id=None,
            role_key="",
        )
        governance = resolve_form_structure_governance({}, configs, view_type="form")
        self.assertIn("country_id", governance["hidden_field_names"])
        self.assertIn("user_id", governance["hidden_field_names"])

        native_data = {
            "model": "res.partner",
            "view_type": "form",
            "fields": {"country_id": {"type": "many2one", "string": "Country"}},
            "views": {"form": {"layout": [{"type": "field", "name": "country_id"}]}},
        }
        apply_native_authority_domain_overrides(native_data, "user")
        self.assertNotEqual(native_data["fields"]["country_id"].get("surface_role"), "hidden")
        self.assertNotEqual(
            native_data["views"]["form"]["layout"][0].get("componentConfig", {}).get("surfaceRole"),
            "hidden",
        )

        partner_action = self.env.ref("base.action_partner_form", raise_if_not_found=False)
        partner_view = self.env.ref("base.view_partner_form")
        variant = self.env["ui.business.config.contract"].sudo().create({
            "name": "partner_native_form_variant_test",
            "model": "res.partner",
            "view_type": "form",
            "action_id": partner_action.id if partner_action else False,
            "view_id": partner_view.id,
            "priority": 900,
            "company_id": False,
            "active": True,
            "status": "published",
            "version_no": 1,
            "contract_json": {
                "view_orchestration": {
                    "context": {
                        "source": "smart_construction_core.product_release",
                        "source_status": "product_release",
                    },
                    "views": {
                        "form": {
                            "composition_mode": "native_semantic_surface",
                            "fields": [
                                {"name": "category_id", "visible": False},
                            ],
                        },
                    },
                },
            },
        })
        variant_configs = self.env["ui.business.config.contract"].sudo()._effective_view_orchestration_contracts(
            "res.partner",
            view_type="form",
            action_id=partner_action.id if partner_action else None,
            view_id=partner_view.id,
            role_key="",
        )
        variant_governance = resolve_form_structure_governance({}, variant_configs, view_type="form")
        self.assertIn("category_id", variant_governance["hidden_field_names"])
        variant_visible = final_partner_visible_fields()
        self.assertNotIn("category_id", variant_visible)
        variant.unlink()
        restored_visible = final_partner_visible_fields()
        self.assertIn("category_id", restored_visible)

        projected = _compile_industry_content(
            self.env,
            self._base_project_contract(),
            {"source_contract": {"model": "res.partner", "view_type": "form"}},
        )
        effective = projected or self._base_project_contract()
        self.assertNotIn("componentRegistry", effective["layoutContract"])
        self.assertEqual(
            {
                row.get("name")
                for row in self._field_nodes(
                    effective["layoutContract"]["containerTree"],
                    include_widget_list=False,
                )
            },
            {"user_id", "partner_id", "manager_id"},
        )

    def test_payment_settlement_lines_use_explicit_professional_component_contract(self):
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "group",
                    "children": [{
                        "type": "field",
                        "name": "outflow_line_ids",
                        "widgetId": "field.outflow_line_ids",
                        "semanticType": "detail_collection",
                        "componentConfig": {"fieldType": "one2many"},
                    }],
                    "widgetList": [{
                        "widgetId": "field.outflow_line_ids",
                        "fieldCode": "outflow_line_ids",
                        "semanticType": "detail_collection",
                        "componentConfig": {"fieldType": "one2many"},
                    }],
                }],
            },
            "statusContract": {"globalStatus": {}, "widgetStatus": []},
            "runtimeContract": {},
        }

        projected = _compile_industry_content(
            self.env,
            contract,
            {"source_contract": {"model": "payment.request", "view_type": "form"}},
        )

        nodes = [
            row for row in self._field_nodes(projected["layoutContract"]["containerTree"])
            if row.get("name") == "outflow_line_ids" or row.get("fieldCode") == "outflow_line_ids"
        ]
        self.assertTrue(nodes)
        self.assertTrue(all(
            row["semanticType"] == "payment_settlement_detail_collection"
            for row in nodes
        ))
        self.assertNotIn("componentRegistry", projected["layoutContract"])
        self.assertTrue(all("componentKey" not in row for row in nodes))
        self.assertEqual(
            nodes[0]["componentConfig"]["actionMethods"],
            {
                "search": "action_search_settlement_sources",
                "preview": "action_preview_settlement_source",
                "introduce": "action_introduce_settlement_lines",
            },
        )
        self.assertEqual(
            nodes[0]["componentConfig"]["amountBinding"],
            {
                "mode": "sum_when_nonempty",
                "sourceField": "current_pay_amount",
                "targetField": "amount",
                "activeField": "active",
                "stateField": "amount_uses_details",
                "rounding": "currency",
                "emptyBehavior": "preserve_last_total",
            },
        )
        self.assertEqual(
            nodes[0]["componentConfig"]["optionalDetails"]["entryLabel"],
            "按明细填写",
        )
        self.assertIn(
            "可直接填写申请金额",
            nodes[0]["componentConfig"]["optionalDetails"]["directAmountMessage"],
        )
        self.assertIn(
            "最后一次明细合计会保留",
            nodes[0]["componentConfig"]["optionalDetails"]["lastRowRemovalMessage"],
        )
        dialog = nodes[0]["componentConfig"]["introduceDialog"]
        self.assertEqual(dialog["purpose"], "payment-settlement-introduce")
        self.assertEqual(dialog["title"], "从结算单引入明细")
        self.assertEqual(dialog["cancelLabel"], "取消")
        self.assertEqual(dialog["confirmLabel"], "确认引入")
        self.assertEqual(dialog["recordRequiredMessage"], "请先保存付款申请后再引入明细")
        self.assertEqual(
            dialog["columnLabels"],
            {
                "name": "名称",
                "contract": "合同",
                "settlementAmount": "结算金额",
                "applied": "已申请",
                "remaining": "可申请",
                "state": "状态",
            },
        )
        self.assertEqual(
            dialog["payloadFields"],
            {
                "record": "payment_request_id",
                "source": "settlement_id",
                "sourceLines": "settlement_line_ids",
                "applyMode": "apply_mode",
                "ratio": "ratio",
                "totalAmount": "total_amount",
                "searchKeyword": "keyword",
            },
        )
        self.assertEqual(
            sorted(dialog),
            sorted((
                "purpose", "title", "description", "searchPlaceholder", "searchActionLabel",
                "searchLoadingLabel", "searchEmptyLabel", "resultContractLabel", "resultAmountLabel",
                "resultLineCountLabel", "resultLineCountSuffix", "switchSourceLabel", "selectAllLabel",
                "summarySelectedPrefix", "summaryLineCountSuffix", "summarySettlementAmountLabel",
                "summaryApplicableAmountLabel", "columnLabels", "stateAppliedLabel", "stateApplicableLabel",
                "allAppliedLabel", "historyTitle", "historyCountSuffix", "historyExpandLabel",
                "historyCollapseLabel", "ratioModeLabel", "amountModeLabel", "ratioPlaceholder",
                "totalPlaceholder", "ratioHint", "amountHint", "applyTotalLabel", "cancelLabel",
                "confirmLabel", "recordRequiredMessage", "payloadFields",
            )),
        )
    def test_payment_and_project_forms_share_existing_v2_minimum_authority_chain(self):
        contracts = {
            "project.project": {
                "layoutContract": {
                    "containerTree": [{
                        "type": "group",
                        "containerId": "project.task",
                        "children": [{
                            "type": "field",
                            "name": "manager_id",
                            "fieldCode": "manager_id",
                            "widgetId": "field.manager_id",
                            "semanticType": "relation",
                            "componentConfig": {
                                "fieldType": "many2one",
                                "relationModel": "res.users",
                            },
                        }],
                    }],
                },
                "statusContract": {
                    "globalStatus": {"pageAuth": "edit"},
                    "widgetStatus": [{
                        "widgetId": "field.manager_id",
                        "visible": True,
                        "readonly": False,
                        "required": True,
                        "disabled": False,
                        "auth": "edit",
                    }],
                },
                "actionContract": {
                    "actionRuleList": [{
                        "actionId": "form.save",
                        "sourceWidgetId": "form.project.project",
                        "backendIdentity": "project.project.create",
                    }],
                },
                "runtimeContract": {},
            },
            "payment.request": {
                "layoutContract": {
                    "containerTree": [{
                        "type": "group",
                        "containerId": "payment.relations",
                        "children": [{
                            "type": "field",
                            "name": "outflow_line_ids",
                            "fieldCode": "outflow_line_ids",
                            "widgetId": "field.outflow_line_ids",
                            "semanticType": "detail_collection",
                            "componentConfig": {"fieldType": "one2many"},
                        }],
                    }],
                },
                "statusContract": {
                    "globalStatus": {"pageAuth": "edit"},
                    "widgetStatus": [{
                        "widgetId": "field.outflow_line_ids",
                        "visible": True,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "edit",
                    }],
                },
                "actionContract": {
                    "actionRuleList": [{
                        "actionId": "form.save",
                        "sourceWidgetId": "form.payment.request",
                        "backendIdentity": "payment.request.write",
                    }],
                },
                "runtimeContract": {},
            },
        }

        projected_by_model = {}
        for model_name, contract in contracts.items():
            projected = _compile_industry_content(
                self.env,
                contract,
                {"source_contract": {"model": model_name, "view_type": "form"}},
            ) or contract
            projected_by_model[model_name] = projected
            widgets = self._field_nodes(projected["layoutContract"]["containerTree"])
            self.assertTrue(widgets, model_name)
            status_by_id = {
                row["widgetId"]: row
                for row in projected["statusContract"]["widgetStatus"]
            }

            for widget in widgets:
                widget_id = widget.get("widgetId")
                semantic_type = widget.get("semanticType")
                if "fieldDescriptor" in widget:
                    semantic_type = widget["fieldDescriptor"].get("semanticType")
                self.assertTrue(widget.get("fieldCode") or widget.get("name"), model_name)
                self.assertTrue(widget_id, model_name)
                self.assertTrue(semantic_type, model_name)
                self.assertIn(widget_id, status_by_id, model_name)
                self.assertNotIn("componentKey", widget, model_name)
            self.assertNotIn("componentRegistry", projected["layoutContract"], model_name)

            action = projected["actionContract"]["actionRuleList"][0]
            self.assertEqual(action["actionId"], "form.save")
            self.assertTrue(action["sourceWidgetId"], model_name)
            self.assertTrue(action["backendIdentity"], model_name)

        payment_widget = self._field_nodes(
            projected_by_model["payment.request"]["layoutContract"]["containerTree"]
        )[0]
        self.assertEqual(
            payment_widget["componentConfig"]["actionMethods"]["introduce"],
            "action_introduce_settlement_lines",
        )

    def test_general_contract_normalizer_preserves_native_v2_form_identity(self):
        widget_id = "field.contract_name.occ.native"
        contract = {
            "pageInfo": {"model": "sc.general.contract", "viewType": "form"},
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "group",
                        "containerType": "group",
                        "containerId": "native.group.contract",
                        "children": [
                            {
                                "type": "field",
                                "containerType": "field",
                                "containerId": widget_id,
                                "widgetId": widget_id,
                                "fieldCode": "contract_name",
                                "nativeLocator": "form/group[1]/field[name=contract_name]",
                                "occurrenceIndex": 1,
                                "sourcePosition": 2,
                                "children": [],
                                "widgetList": [],
                            }
                        ],
                        "widgetList": [],
                    }
                ]
            },
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": widget_id,
                        "visible": True,
                        "readonly": False,
                        "required": True,
                        "disabled": False,
                        "auth": "edit",
                    }
                ]
            },
        }
        original = deepcopy(contract)

        projected = _compile_industry_content(
            self.env,
            contract,
            {"source_contract": {"model": "sc.general.contract", "view_type": "form"}},
        )

        self.assertIsNone(projected)
        self.assertEqual(contract, original)

    def test_standard_product_models_do_not_register_migration_aliases(self):
        for model_name in ("payment.request", "tender.doc.purchase", "construction.contract"):
            aliases = [name for name in self.env[model_name]._fields if name.startswith("p1_visible_")]
            self.assertFalse(aliases, model_name)

    def test_all_published_list_sum_fields_have_numeric_formal_semantics(self):
        numeric_types = {"integer", "float", "monetary"}
        for view in self.env["ir.ui.view"].sudo().search([("type", "in", ["tree", "list"]), ("active", "=", True)]):
            model_name = str(view.model or "")
            if not model_name or model_name not in self.env:
                continue
            try:
                root = etree.fromstring((view.arch_db or "<tree/>").encode())
            except etree.XMLSyntaxError:
                continue
            model = self.env[model_name]
            for node in root.xpath(".//field[@sum]"):
                field_name = str(node.get("name") or "").strip()
                field = model._fields.get(field_name)
                source_type = str(getattr(field, "type", "") or "")
                self.assertIn(source_type, numeric_types, f"{model_name}.{field_name}")

    def test_projected_data_finalize_does_not_override_business_list_config_columns(self):
        data = {
            "model": "project.material.plan",
            "view_type": "tree",
            "action_id": self.env.ref("smart_construction_core.action_project_material_plan").id,
            "list_profile": {
                "columns": [
                    "state",
                    "name",
                    "project_id",
                    "date_plan",
                ],
                "fact_columns": [
                    "state",
                    "name",
                    "project_id",
                    "date_plan",
                ],
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            },
        }

        projected = _compile_source_content(self.env, data, {"view_type": "tree"})

        self.assertIsInstance(projected, dict)
        self.assertEqual([row["name"] for row in projected["views"]["tree"]["columns_schema"]],
                         data["list_profile"]["columns"])
        self.assertEqual(projected["views"]["tree"]["columns"], data["list_profile"]["columns"])
        self.assertFalse(projected["list_profile"]["preference_policy"]["allow_order"])
        self.assertFalse(projected["list_profile"]["preference_policy"]["allow_width"])
        self.assertEqual(projected["list_profile"]["preference_policy"]["locked_columns"], data["list_profile"]["columns"])

    def test_formal_list_keeps_explicit_native_view_identity(self):
        action = self.env.ref("smart_construction_core.action_payment_request_user_payment_apply")
        view = self.env["ir.ui.view"].create({
            "name": "test.payment.explicit.list", "model": "payment.request", "type": "tree",
            "arch_db": '<tree><field name="name" string="Explicit list label"/></tree>',
        })
        projected = _compile_source_content(self.env, {
            "model": "payment.request", "view_type": "tree", "action_id": action.id,
            "view_id": view.id, "fields": {}, "views": {},
        }, {"view_type": "tree"})
        self.assertEqual(projected["views"]["tree"]["columns"], ["name"])
        self.assertEqual(projected["views"]["tree"]["columns_schema"][0]["label"], "Explicit list label")
        native_tree = self.env["app.view.config"].with_context(
            contract_action_id=action.id, contract_view_id=view.id, contract_projection_readonly=True,
        )._generate_from_fields_view_get("payment.request", "tree").get_contract_api(
            filter_runtime=True, check_model_acl=True,
        )
        self.assertEqual(native_tree["meta"]["projection_identity"]["source_view_id"], view.id)
        projected = _compile_source_content(self.env, {
            "model": "payment.request", "view_type": "tree", "action_id": action.id,
            "fields": {}, "views": {"tree": native_tree},
        }, {"view_type": "tree"})
        self.assertEqual(projected["views"]["tree"]["columns"], ["name"])
        self.assertEqual(projected["views"]["tree"]["columns_schema"][0]["label"], "Explicit list label")

    def test_payment_request_formal_list_projects_page_and_total_amount_semantics(self):
        action = self.env.ref(
            "smart_construction_core.action_payment_request_user_payment_apply"
        )
        projected = _compile_source_content(
            self.env,
            {
                "model": "payment.request",
                "view_type": "tree",
                "action_id": action.id,
                "fields": {},
                "views": {},
            },
            {"view_type": "tree"},
        )

        self.assertIsInstance(projected, dict)
        schema = {
            row["name"]: row
            for row in projected["views"]["tree"]["columns_schema"]
        }
        amount = schema["request_amount_display"]
        self.assertEqual(amount["display_field"], "request_amount_display")
        self.assertEqual(amount["value_field"], "amount")
        self.assertEqual(amount["aggregation_field"], "amount")
        self.assertEqual(amount["data_type"], "monetary")
        self.assertEqual(amount["currency_field"], "currency_id")
        self.assertEqual(amount["aggregate"], "sum")
        self.assertEqual(amount["sum"], "申请付款金额合计")
        self.assertEqual(amount["sort_field"], "amount")
        self.assertEqual(amount["filter_field"], "amount")
        self.assertEqual(amount["export_field"], "amount")

    def test_project_list_profile_keeps_native_optional_manager_column_hidden(self):
        data = {
            "model": "project.project",
            "view_type": "tree",
            "fields": {
                "name": {"type": "char", "string": "项目名称"},
                "project_code": {"type": "char", "string": "项目编号"},
                "user_id": {"type": "many2one", "string": "项目负责人"},
                "manager_id": {"type": "many2one", "string": "项目经理"},
            },
            "views": {
                "tree": {
                    "columns": ["name", "project_code", "user_id", "manager_id"],
                    "columns_schema": [
                        {"name": "name", "label": "项目名称", "optional": "show"},
                        {"name": "project_code", "label": "项目编号", "optional": "show"},
                        {"name": "user_id", "label": "项目负责人", "optional": "show"},
                        {"name": "manager_id", "label": "项目经理", "optional": "hide"},
                    ],
                }
            },
        }

        contract_governance.apply_project_form_domain_override(data, "user")

        profile = data["list_profile"]
        self.assertIn("user_id", profile["columns"])
        self.assertIn("manager_id", profile["columns"])
        self.assertEqual(profile["column_labels"]["user_id"], "项目负责人")
        self.assertEqual(profile["column_labels"]["manager_id"], "项目经理")
        manager_schema = next(row for row in data["views"]["tree"]["columns_schema"] if row["name"] == "manager_id")
        self.assertEqual(manager_schema["optional"], "hide")

    def test_project_governance_does_not_change_explicit_native_form_membership(self):
        data = {
            "model": "project.project",
            "view_type": "form",
            "fields": {
                "user_id": {"type": "many2one", "string": "项目负责人"},
            },
            "views": {"form": {
                "meta": {"projection_identity": {"source_view_id": 1700}},
                "layout": [{"type": "field", "name": "user_id"}],
            }},
        }

        contract_governance.apply_project_form_domain_override(data, "user")

        self.assertEqual(data["views"]["form"]["layout"], [{"type": "field", "name": "user_id"}])
        self.assertNotIn("responsibility_ids", data["fields"])
        self.assertNotIn("collaborator_ids", data["fields"])

    def test_partner_trace_columns_have_business_labels(self):
        labels = core_extension.smart_core_legacy_visible_business_column_labels(self.env)

        self.assertEqual(labels["project.project"]["name"], "项目名称")
        partner_labels = labels["res.partner"]
        self.assertEqual(partner_labels["sc_business_role_label"], "业务角色")
        self.assertEqual(partner_labels["sc_source_project_name"], "来源项目")
        self.assertEqual(partner_labels["sc_source_partner_code"], "来源客商编码")

    def test_partner_trace_columns_are_opt_in_by_default(self):
        policy = core_extension.smart_core_business_list_default_visibility(self.env)["res.partner"]

        self.assertNotIn("visible", policy)
        self.assertIn("sc_source_project_name", policy["hidden"])
        self.assertIn("sc_business_role_label", policy["hidden"])

    # --- 项目台账唯一入口：退役页功能承载 lock -------------------------------
    #
    # 项目信息编辑 入口已退役，但它的功能不是"消失"，而是被项目台账记录表单
    # 完整承载。以下两条锁把"声明"和"实际行为"绑在一起：一条证明承载是全集
    # （不是靠人工挑选字段），另一条证明台账按钮暴露的权限面与模型方法真正
    # 校验的权限面一致，避免"界面能点、后端报错"的声明漂移。

    def _combined_arch(self, xmlid):
        arch = self.env.ref(xmlid)._get_combined_arch()
        if isinstance(arch, (str, bytes)):
            arch = etree.fromstring(arch)
        return arch

    def test_retired_project_edit_composition_is_fully_carried_into_the_ledger(self):
        ledger = self._combined_arch("smart_construction_core.view_project_overview_form")
        retired = self._combined_arch(
            "smart_construction_core.view_sc_product_project_information_edit_form_v1"
        )

        ledger_fields = set(ledger.xpath("//field/@name"))
        retired_fields = set(retired.xpath("//field/@name"))
        self.assertEqual(
            sorted(retired_fields - ledger_fields),
            [],
            "项目台账 must carry every 项目信息编辑 field",
        )

        ledger_buttons = {
            (button.get("name"), button.get("type")) for button in ledger.xpath("//button")
        }
        retired_buttons = {
            (button.get("name"), button.get("type")) for button in retired.xpath("//button")
        }
        self.assertEqual(
            sorted(retired_buttons - ledger_buttons),
            [],
            "项目台账 must carry every 项目信息编辑 action",
        )

        ledger_x2many = set(ledger.xpath("//field[@name='responsibility_ids']/tree/@editable"))
        self.assertEqual(ledger_x2many, {"bottom"}, "责任矩阵 must stay editable on the ledger")

        # 承载的是"维护能力"，不是"创建能力"：创建仍归 新项目立项；
        # 复制被拒绝与本模块其它 project 入口（project_actions /
        # project_native_action_overrides / 台账本身在 main 的口径）一致，
        # 避免绕过立项校验复制出无来源项目。edit 不再硬禁，改由 ACL 与
        # 字段分组驱动。
        action = self.env.ref("smart_construction_core.action_sc_project_list")
        declared = safe_eval(action.context or "{}", {"context": {}})
        self.assertIs(declared.get("create"), False)
        self.assertIs(declared.get("delete"), False)
        self.assertIs(declared.get("no_duplicate"), True)
        self.assertNotIn("edit", declared)

    def test_project_ledger_submit_button_binds_the_model_group_authority(self):
        import inspect
        import re

        ledger = self._combined_arch("smart_construction_core.view_project_overview_form")
        buttons = ledger.xpath("//button[@name='action_sc_submit']")
        self.assertEqual(len(buttons), 1, "the ledger must expose exactly one 提交立项 button")
        declared = {
            item.strip()
            for item in (buttons[0].get("groups") or "").split(",")
            if item.strip()
        }
        self.assertTrue(declared, "提交立项 must declare its group authority")

        model_type = type(self.env["project.project"])
        self.assertIn("self._has_initiation_submit_access()", inspect.getsource(model_type.action_sc_submit))
        method = model_type._has_initiation_submit_access
        enforced = set(
            re.findall(r'has_group\(\s*"([^"]+)"\s*\)', inspect.getsource(method))
        )
        self.assertTrue(enforced, "action_sc_submit must declare the groups it enforces")
        self.assertEqual(
            declared,
            enforced,
            "the 提交立项 button must advertise exactly the groups the model enforces",
        )
