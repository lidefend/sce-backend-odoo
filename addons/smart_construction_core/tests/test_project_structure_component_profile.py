# -*- coding: utf-8 -*-
from lxml import etree

from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools.safe_eval import safe_eval

from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from .business_case import native_contract_scene_key


EXPECTED_LEVELS = [
    {
        "field": "project_id",
        "label_field": "name",
    },
    {
        "field": "parent_id",
        "code_field": "code",
        "label_field": "name",
        "parent_field": "project_id",
        "self_parent_field": "parent_id",
        "domain_operator": "child_of",
        "order": "project_id, parent_path, sequence, id",
    },
]

@tagged("project_structure_component_profile", "post_install", "-at_install")
class TestProjectStructureComponentProfile(TransactionCase):
    def test_execution_structure_native_view_declares_hierarchy_browser(self):
        view = self.env.ref("smart_construction_core.view_exec_structure_wbs_tree")
        root = etree.fromstring(view.arch_db.encode("utf-8"))

        self.assertEqual(root.tag, "tree")
        self.assertEqual(root.get("js_class"), "smart_hierarchy_browser")

    def test_execution_structure_action_declares_authoritative_hierarchy_profile(self):
        action = self.env.ref("smart_construction_core.action_exec_structure_wbs")
        context = safe_eval(action.context or "{}", {"context": {}})

        self.assertEqual(
            context["hierarchy_scope"],
            {"field": "project_id", "context_field": "default_project_id"},
        )
        self.assertEqual(context["hierarchy_levels"], EXPECTED_LEVELS)
        self.assertNotIn("hierarchy_create", context)
        self.assertNotIn("hierarchy_commands", context)

    def test_formal_menu_targets_canonical_window_action(self):
        menu = self.env.ref("smart_construction_core.menu_sc_project_wbs")

        self.assertEqual(
            menu.action,
            self.env.ref("smart_construction_core.action_exec_structure_wbs"),
        )
        self.assertEqual(
            menu.parent_id,
            self.env.ref("smart_construction_core.menu_sc_construction_management_center"),
        )
        self.assertTrue(menu.active)

    def test_generated_tree_contract_is_owned_only_by_wbs_planner(self):
        contract = self.env.ref(
            "smart_construction_core."
            "business_config_contract_construction_work_breakdown_tree_structure_generated"
        )

        self.assertEqual(contract.action_id, self.env.ref("smart_construction_core.action_work_breakdown"))
        self.assertEqual(contract.view_id, self.env.ref("smart_construction_core.view_work_breakdown_tree"))

    def test_project_entry_preserves_same_profile_and_exact_project_scope(self):
        project = self.env["project.project"].create({"name": "Phase 9 project structure profile"})

        action = project._exec_structure_action()

        window = self.env.ref("smart_construction_core.action_exec_structure_wbs")
        self.assertEqual(action["id"], window.id)
        node_action = self.env["construction.work.breakdown"].with_context(
            default_project_id=project.id,
        )._exec_structure_action()
        self.assertEqual(node_action["id"], window.id)
        self.assertEqual(node_action["views"], action["views"])
        self.assertEqual(node_action["context"]["hierarchy_levels"], EXPECTED_LEVELS)
        self.assertEqual(action["views"][0][0], self.env.ref("smart_construction_core.view_exec_structure_wbs_tree").id)
        self.assertEqual(action["domain"], [("project_id", "=", project.id)])
        self.assertEqual(action["context"]["default_project_id"], project.id)
        self.assertEqual(
            action["context"]["hierarchy_scope"],
            {"field": "project_id", "context_field": "default_project_id"},
        )
        self.assertEqual(action["context"]["hierarchy_levels"], EXPECTED_LEVELS)

    def test_project_entry_exposes_only_the_effective_plan(self):
        Project = self.env["project.project"]
        Plan = self.env["construction.wbs.plan"]
        Work = self.env["construction.work.breakdown"]

        project = Project.create({"name": "执行计划切片"})
        published = Plan.create({
            "name": "项目执行计划",
            "version_code": "V1.0",
            "project_id": project.id,
        })
        published_node = Work.create({
            "project_id": project.id,
            "plan_id": published.id,
            "name": "同名工作包",
            "code": "WBS-1",
            "level_type": "work_package",
        })
        published.action_validate_plan()
        published.action_publish_plan()
        published.action_start_adjustment()
        revision = Plan.search([("source_plan_id", "=", published.id)], limit=1)
        revision_node = revision.node_ids
        self.assertEqual(revision_node.name, published_node.name)

        action = project.action_open_wbs()
        self.assertEqual(
            action["domain"],
            [("project_id", "=", project.id), ("plan_id", "=", published.id)],
        )
        self.assertEqual(Work.search(action["domain"]), published_node)
        self.assertFalse(Work.search(action["domain"]) & revision_node)

        editable_project = Project.create({"name": "仅编制计划"})
        Plan.create({
            "name": "首次执行计划",
            "version_code": "V1.0",
            "project_id": editable_project.id,
        })
        latest_plan = Plan.create({
            "name": "首次执行计划",
            "version_code": "V1.1",
            "project_id": editable_project.id,
            "state": "adjusting",
        })
        latest_node = Work.create({
            "project_id": editable_project.id,
            "plan_id": latest_plan.id,
            "name": "继续编制的工作包",
            "code": "WBS-1",
            "level_type": "work_package",
        })

        editable_action = editable_project.action_open_wbs()
        self.assertEqual(
            editable_action["domain"],
            [("project_id", "=", editable_project.id), ("plan_id", "=", latest_plan.id)],
        )
        self.assertEqual(Work.search(editable_action["domain"]), latest_node)

    def test_tender_button_lists_only_its_project_structure(self):
        from odoo.exceptions import UserError
        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        first, other = self.env["project.project"].create([{"name": "Tender A"}, {"name": "Tender B"}])
        nodes = self.env["construction.work.breakdown"].create([
            {"name": project.name, "project_id": project.id} for project in (first, other)
        ])
        bid = self.env["tender.bid"].create({"project_id": first.id, "tender_name": "Scope proof"})
        window = self.env.ref("smart_construction_core.action_project_wbs")
        parent = self.env.ref("smart_construction_core.menu_sc_project_tender").action
        form_id = {kind: vid for vid, kind in parent.views}["form"]
        form = bid.get_view(view_id=form_id, view_type="form", action_id=parent.id)
        button, = etree.fromstring(form["arch"].encode()).xpath("//button[.//span[text()='工程结构']]")
        self.assertEqual(button.get("type"), "object")
        self.assertEqual(button.get("invisible"), "not project_id")
        action = getattr(bid.with_context(default_project_id=other.id), button.get("name"))()
        self.assertEqual(action["id"], window.id)
        self.assertEqual(action["context"]["default_project_id"], first.id)
        data, _ = ApiDataHandler(self.env).handle(params={
            "model": action["res_model"], "op": "list", "fields": ["id"],
            "domain": action["domain"], "context": action["context"],
        })
        self.assertEqual([row["id"] for row in data["records"]], nodes[:1].ids)
        unsaved = self.env["tender.bid"].new({"project_id": False})
        with self.assertRaises(UserError):
            getattr(unsaved, button.get("name"))()

    def test_effective_action_projection_selects_ready_hierarchy_browser(self):
        project = self.env["project.project"].create({"name": "Phase 9 effective project structure"})
        action = self.env.ref("smart_construction_core.action_exec_structure_wbs").read()[0]
        action["context"] = {
            **safe_eval(action.get("context") or "{}", {"context": {}}),
            "default_project_id": project.id,
        }

        page, _versions = PageAssembler(
            self.env,
            self.env["ir.model"].sudo().env,
        ).assemble_page_contract(
            {
                "model": "construction.work.breakdown",
                "view_types": ["tree", "form"],
                "action_id": action["id"],
                "context": {"default_project_id": project.id},
            },
            action=action,
        )

        presentation = page["views"]["tree"]["collection_presentation"]
        self.assertEqual(presentation.get("semantic"), "hierarchy_browser", presentation)
        self.assertTrue(presentation.get("enabled"), presentation)
        config = presentation["config"]
        self.assertEqual(config["tree"]["levels"][0]["model"], "project.project")
        self.assertEqual(config["tree"]["levels"][1]["model"], "construction.work.breakdown")
        self.assertEqual(config["list"]["domain"], [("project_id", "=", project.id)])
        self.assertEqual(config["create"], {"enabled": False, "label": ""})
        self.assertEqual(config["commands"], [])

    def test_project_manager_receives_execution_structure_contract(self):
        user = self.env["res.users"].create(
            {
                "name": "Phase 9 project structure contract user",
                "login": "phase9_project_structure_contract_user",
                "groups_id": [
                    (6, 0, [
                        self.env.ref("base.group_user").id,
                        self.env.ref(
                            "smart_construction_core.group_sc_role_project_manager"
                        ).id,
                    ])
                ],
            }
        )
        action = self.env.ref("smart_construction_core.action_exec_structure_wbs")
        menu = self.env.ref("smart_construction_core.menu_sc_project_wbs")
        user_env = self.env(user=user)

        result = UiContractV2Handler(
            user_env,
            su_env=user_env["ir.model"].sudo().env,
        ).handle(
            {
                "model": "construction.work.breakdown",
                "view_type": "tree",
                "action_id": action.id,
                "menu_id": menu.id,
                "scene_key": native_contract_scene_key(action, menu),
                "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
            }
        )
        envelope = result.to_legacy_dict() if hasattr(result, "to_legacy_dict") else result

        self.assertTrue(envelope.get("ok", True), envelope)
        presentation = envelope["data"]["layoutContract"]["listProfile"][
            "collection_presentation"
        ]
        self.assertEqual(presentation["semantic"], "hierarchy_browser")

    def test_missing_project_still_returns_selection_notification_without_profile_guessing(self):
        action = self.env["project.project"]._exec_structure_action()

        self.assertEqual(action["type"], "ir.actions.client")
        self.assertEqual(action["tag"], "display_notification")
        self.assertNotIn("hierarchy_levels", action["params"]["next"]["context"])
