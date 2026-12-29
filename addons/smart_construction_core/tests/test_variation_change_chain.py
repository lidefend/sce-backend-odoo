# -*- coding: utf-8 -*-
import json

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler

from .contract_duties import _decide_from_work_item


@tagged("post_install", "-at_install", "sc_gate", "variation_change_chain")
class TestVariationChangeChain(TransactionCase):
    def _user(self, login, *group_xmlids):
        return self.env["res.users"].with_context(no_reset_password=True).create(
            {
                "name": login,
                "login": login,
                "email": f"{login}@invalid.local",
                "groups_id": [
                    (
                        6,
                        0,
                        [self.env.ref("base.group_user").id]
                        + [self.env.ref(xmlid).id for xmlid in group_xmlids],
                    )
                ],
            }
        )

    def test_site_variation_preserves_enterprise_project_scope(self):
        company = self.env.company
        context = {"allowed_company_ids": company.ids}
        prefix = "smart_construction_core.group_sc_cap_"
        admin = self._user("variation_scope_admin", prefix + "business_config_admin")
        operator = self._user("variation_scope_operator", "base.group_allow_export")
        native = self._user("variation_scope_native", prefix + "site_variation_user")
        group = self.env.ref(prefix + "site_variation_user")
        configuration = self.env(user=admin, context=context)
        role = configuration["sc.business.role"].create({
            "name": "Direct site variation",
            "company_id": company.id,
            "initial_capability_group_ids": [Command.set(group.ids)],
            "initial_user_ids": [Command.set(operator.ids)],
            "draft_operation_strategy_scope": "direct",
        })
        self.assertEqual(role.assignment_ids.ensure_one().state, "active")
        direct, joint = self.env["project.project"].create([
            {"name": "Direct variation project", "company_id": company.id, "operation_strategy": "direct"},
            {"name": "Joint variation project", "company_id": company.id, "operation_strategy": "joint"},
        ])
        model = self.env["sc.site.variation"].with_user(operator).with_context(context)
        allowed = model.create({"project_id": direct.id, "subject": "Allowed site variation"})
        outside = self.env["sc.site.variation"].create({
            "project_id": joint.id, "subject": "Outside enterprise role scope",
        })
        domain = [("id", "in", [allowed.id, outside.id])]
        self.assertEqual(model.search(domain).ids, allowed.ids)
        self.assertEqual(allowed.read(["subject"])[0]["subject"], "Allowed site variation")
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            model.browse(outside.id).read(["subject"])
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            model.create({"project_id": joint.id, "subject": "Out-of-scope site variation"})
        with self.assertRaises(AccessError):
            allowed.write({"project_id": joint.id})
        self.assertEqual(allowed.project_id, direct)
        self.assertIn(outside.id, model.with_user(native).search(domain).ids)
        other_roles = configuration["sc.business.role"].create([
            {
                "name": "Joint site read with amount",
                "company_id": company.id,
                "initial_capability_group_ids": [Command.set(self.env.ref(prefix + "site_variation_read").ids)],
                "draft_amount_operating": True,
                "initial_user_ids": [Command.set(operator.ids)],
                "draft_operation_strategy_scope": "joint",
            },
            {
                "name": "Direct subcontract read",
                "company_id": company.id,
                "initial_capability_group_ids": [Command.set(self.env.ref(prefix + "subcontract_variation_read").ids)],
                "initial_user_ids": [Command.set(operator.ids)],
                "draft_operation_strategy_scope": "direct",
            },
        ])
        self.assertEqual(other_roles.assignment_ids.mapped("state"), ["active", "active"])
        subcontract = self.env["sc.site.variation"].create({
            "project_id": direct.id, "subject": "Direct subcontract", "variation_scope": "subcontract",
        })
        outside.write({"estimated_amount_delta": 480})
        allowed.sudo().write({"estimated_amount_delta": 240})
        allowed.action_submit()
        outside._sc_mark_change_effective()
        amount_fields = ["estimated_amount_delta", "sc_change_current_snapshot"]
        rows = {row["id"]: row for row in model.browse([allowed.id, outside.id]).read(amount_fields)}
        self.assertIsNone(rows[allowed.id]["estimated_amount_delta"])
        self.assertIsNone(rows[allowed.id]["sc_change_current_snapshot"])
        self.assertEqual(rows[outside.id]["estimated_amount_delta"], 480)
        self.assertEqual(json.loads(rows[outside.id]["sc_change_current_snapshot"])["estimated_amount_delta"], 480)
        with self.assertRaises(AccessError):
            allowed.export_data(["sc_change_current_snapshot"])
        fields_model = self.env["ir.model.fields"]
        handler = ChatterTimelineHandler(model.env, context={}, payload={})
        for record, expected_fields in (
            (allowed, {"subject"}),
            (model.browse(outside.id), {"subject", "estimated_amount_delta"}),
        ):
            message = self.env["mail.message"].create({
                "model": record._name,
                "res_id": record.id,
                "message_type": "notification",
                "subtype_id": self.env.ref("mail.mt_note").id,
                "tracking_value_ids": [
                    Command.create({
                        "field_id": fields_model._get(record._name, "subject").id, "new_value_char": "Changed",
                    }),
                    Command.create({
                        "field_id": fields_model._get(record._name, "estimated_amount_delta").id,
                        "new_value_float": 480, "currency_id": company.currency_id.id,
                    }),
                ],
            })
            changes = handler._load_tracking_changes(record._name, message.ids, record=record)
            self.assertEqual({change["field"] for change in changes[message.id]}, expected_fields)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            model.browse(subcontract.id).write({"subject": "Do not combine read and write grants"})
        other_roles[1].assignment_ids.action_revoke()
        self.assertFalse(model.search([("id", "=", subcontract.id)]))
        self.assertEqual(allowed.state, "confirmed")

    def test_site_fact_contract_change_and_settlement_adjustment_are_distinct(self):
        project_operator = self._user(
            "variation_project_operator",
            "smart_construction_core.group_sc_cap_site_variation_user",
            "smart_construction_core.group_sc_cap_project_operation_read",
        )
        subcontract_operator = self._user(
            "variation_subcontract_operator",
            "smart_construction_core.group_sc_cap_subcontract_variation_user",
            "smart_construction_core.group_sc_cap_project_operation_read",
        )
        contract_operator = self._user(
            "variation_contract_operator",
            "smart_construction_core.group_sc_cap_site_variation_read",
            "smart_construction_core.group_sc_cap_project_read",
            "smart_construction_core.group_sc_cap_project_workspace_read",
            "smart_construction_core.group_sc_cap_project_operation_read",
            "smart_construction_core.group_sc_cap_contract_change_user",
        )
        settlement_operator = self._user(
            "variation_settlement_operator",
            "smart_construction_core.group_sc_cap_project_operation_read",
            "smart_construction_core.group_sc_cap_contract_read",
            "smart_construction_core.group_sc_cap_settlement_user",
        )

        project = self.env["project.project"].create({"name": "签证变更链路测试项目"})
        partner = self.env["res.partner"].create({"name": "签证变更链路相对方"})
        contract = self.env["construction.contract"].create(
            {
                "subject": "签证变更链路合同",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner.id,
                "amount_final": 1000,
            }
        )
        subcontract = self.env["construction.contract"].create(
            {
                "subject": "签证变更链路专业分包合同",
                "type": "in",
                "project_id": project.id,
                "partner_id": partner.id,
                "expense_contract_category_id": self.env.ref(
                    "smart_construction_core.dict_expense_contract_category_subcontract"
                ).id,
                "amount_final": 500,
            }
        )

        site_variation = self.env["sc.site.variation"].with_user(project_operator).create(
            {
                "project_id": project.id,
                "contract_id": contract.id,
                "subject": "新增现场排水措施",
                "estimated_amount_delta": 120,
                "estimated_duration_days": 2,
            }
        )
        submit_notice = site_variation.with_user(project_operator).action_submit()
        self.assertEqual(submit_notice.get("tag"), "display_notification")
        self.assertFalse(site_variation.review_ids)
        with self.assertRaises(AccessError):
            site_variation.with_user(project_operator).action_create_contract_change()
        self.assertEqual(site_variation.state, "confirmed")
        self.assertEqual(site_variation.sc_change_revision, 1)
        self.assertEqual(
            json.loads(site_variation.sc_change_current_snapshot)["subject"],
            "新增现场排水措施",
        )

        contract_action = site_variation.with_user(
            contract_operator
        ).action_create_contract_change()
        contract_change = self.env["sc.contract.change"].browse(contract_action["res_id"])
        self.assertEqual(contract_change.source_site_variation_id, site_variation)
        self.assertEqual(contract_change.contract_id, contract)
        self.assertEqual(contract_change.amount_delta, 120)
        self.assertFalse(contract_change.settlement_adjustment_ids)

        contract_change.with_user(contract_operator).action_submit()
        self.assertFalse(contract_change.review_ids)
        with self.assertRaises(AccessError):
            contract_change.with_user(contract_operator).action_create_settlement_adjustment()
        self.assertEqual(contract_change.state, "effective")
        self.assertEqual(contract.amount_change, 120)
        self.assertEqual(contract.amount_final, (contract.amount_total or 0) + 120)

        settlement_action = contract_change.with_user(
            settlement_operator
        ).action_create_settlement_adjustment()
        adjustment = self.env["sc.settlement.adjustment"].browse(
            settlement_action["res_id"]
        )
        self.assertEqual(adjustment.contract_change_id, contract_change)
        self.assertEqual(adjustment.source_site_variation_id, site_variation)
        self.assertEqual(adjustment.adjustment_type, "addition")
        self.assertEqual(adjustment.amount, 120)

        self.assertEqual(
            self.env.ref("smart_construction_core.action_sc_product_site_variation_v1").res_model,
            "sc.site.variation",
        )
        self.assertEqual(
            self.env.ref("smart_construction_core.action_sc_contract_change").res_model,
            "sc.contract.change",
        )

        subcontract_variation = self.env["sc.site.variation"].with_context(
            default_variation_scope="subcontract"
        ).with_user(subcontract_operator).create(
            {
                "project_id": project.id,
                "contract_id": subcontract.id,
                "subject": "分包范围新增排水沟",
                "estimated_amount_delta": 80,
            }
        )
        self.assertEqual(subcontract_variation.variation_scope, "subcontract")
        subcontract_action = self.env.ref(
            "smart_construction_core.action_sc_product_subcontract_variation_v1"
        )
        subcontract_menu = self.env.ref(
            "smart_construction_core.menu_sc_product_subcontract_variation_v1"
        )
        self.assertEqual(subcontract_action.res_model, "sc.site.variation")
        self.assertEqual(subcontract_action.domain, "[('variation_scope', '=', 'subcontract')]")
        self.assertEqual(subcontract_menu.action, subcontract_action)

        unanchored_subcontract_variation = self.env["sc.site.variation"].with_context(
            default_variation_scope="subcontract"
        ).with_user(subcontract_operator).create(
            {
                "project_id": project.id,
                "subject": "待补充分包合同的现场签证",
            }
        )
        self.assertIn(
            "建议关联分包合同",
            unanchored_subcontract_variation.processing_advisory,
        )
        unanchored_subcontract_variation.with_user(subcontract_operator).action_submit()
        self.assertFalse(unanchored_subcontract_variation.review_ids)
        self.assertEqual(unanchored_subcontract_variation.state, "confirmed")

        wrong_contract = {
            "project_id": project.id,
            "contract_id": contract.id,
            "variation_scope": "subcontract",
            "subject": "错误归入分包费用的普通合同签证",
        }
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            self.env["sc.site.variation"].with_user(subcontract_operator).create(wrong_contract)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.env["sc.site.variation"].create(wrong_contract)

    def test_signature_duty_category_and_snapshot_boundaries(self):
        prefix = "smart_construction_core.group_sc_cap_"
        actor = self._user(
            "signature_two_duties", prefix + "site_variation_user", prefix + "subcontract_variation_read",
            "base.group_allow_export",
        )
        reader = self._user("signature_only_read", prefix + "site_variation_read")
        manager = self._user("signature_manager", prefix + "site_variation_manager")
        joint_operator = self._user(
            "signature_both_operators", prefix + "site_variation_user", prefix + "subcontract_variation_user",
        )
        contract_actor = self._user("signature_only_contract", prefix + "contract_user")
        project = self.env["project.project"].create({
            "name": "Signature category project", "company_id": self.env.company.id,
            "operation_strategy": "direct",
        })
        model = self.env["sc.site.variation"]
        records = model.create([
            {"project_id": project.id, "subject": "Site with price", "estimated_amount_delta": 375},
            {"project_id": project.id, "subject": "Subcontract", "variation_scope": "subcontract"},
        ])
        site, subcontract = records
        self.assertEqual(set(model.with_user(actor).search([("id", "in", records.ids)]).ids), set(records.ids))
        self.assertEqual(model.with_user(reader).search([("id", "in", records.ids)]), site)
        self.assertFalse(model.with_user(contract_actor).check_access_rights("read", raise_exception=False))
        menu_ids = {
            "general": self.env.ref("smart_construction_core.menu_sc_product_site_variation_v1"),
            "subcontract": self.env.ref("smart_construction_core.menu_sc_product_subcontract_variation_v1"),
        }
        for category, menu in menu_ids.items():
            self.assertEqual(menu.action.domain, f"[('variation_scope', '=', '{category}')]")
            self.assertEqual(menu.groups_id, menu.action.groups_id)
        for user, expected in ((actor, set(menu_ids)), (reader, {"general"}), (contract_actor, set())):
            visible = self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()
            self.assertEqual({key for key, menu in menu_ids.items() if menu.id in visible}, expected)
        for category, record in (("general", site), ("subcontract", subcontract)):
            menu = menu_ids[category]
            scene = "entry." + menu.get_external_id()[menu.id]
            response = UiContractV2Handler(record.with_user(actor).env, su_env=self.env).handle({
                "op": "model", "model": record._name, "record_id": record.id,
                "menu_id": menu.id, "action_id": menu.action.id, "view_type": "form", "scene_key": scene,
                "delivery_profile": "full", "client_type": "web_pc",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            })
            self.assertTrue(response.ok, response.to_legacy_dict())
            self.assertEqual(response.data["dataContract"]["mainData"]["id"], record.id)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            subcontract.with_user(actor).write({"subject": "Read only"})
        with self.assertRaises(AccessError):
            site.with_user(actor).write({"variation_scope": "subcontract"})
        self.assertEqual(site.variation_scope, "general")
        subcontract.with_user(joint_operator).write({"subject": "Subcontract handled"})
        site.with_user(joint_operator).write({"subject": "Site handled"})
        disposable = model.with_user(manager).create({"project_id": project.id, "subject": "Draft to remove"})
        disposable.unlink()
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            model.with_user(actor).with_context(default_variation_scope="subcontract").create({
                "project_id": project.id, "subject": "Wrong category",
            })
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            site.with_user(actor).write({"state": "confirmed"})

        site.with_user(actor).action_submit()
        self.assertEqual(site.state, "confirmed")
        self.assertEqual(site.sc_change_effective_by, actor)
        self.assertEqual(json.loads(site.sc_change_current_snapshot)["estimated_amount_delta"], 375)
        for field in ("estimated_amount_delta", "sc_change_previous_snapshot", "sc_change_current_snapshot"):
            with self.assertRaises(AccessError):
                site.with_user(actor).read([field])
        with self.assertRaises(AccessError):
            site.with_user(actor).export_data(["sc_change_current_snapshot"])
        with self.assertRaises(UserError), self.env.cr.savepoint():
            site.with_user(manager).unlink()

    def test_general_subcontract_duties_do_not_grant_signature_access(self):
        prefix = "smart_construction_core.group_sc_cap_"
        model = self.env["sc.site.variation"]
        project = self.env["project.project"].create({
            "name": "Subcontract duty separation", "company_id": self.env.company.id,
            "operation_strategy": "direct",
        })
        draft = model.create({
            "project_id": project.id, "subject": "Subcontract signature draft",
            "variation_scope": "subcontract",
        })
        for capability in ("subcontract_user", "subcontract_manager"):
            user = self._user("general_" + capability, prefix + capability)
            self.assertFalse(model.with_user(user).env.su)
            for operation in ("read", "create", "write", "unlink"):
                with self.subTest(capability=capability, operation=operation):
                    self.assertFalse(model.with_user(user).check_access_rights(operation, raise_exception=False))
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                draft.with_user(user).unlink()
            self.assertTrue(draft.exists())

        default_full = self._user("signature_full_default", "smart_construction_core.group_sc_business_full")
        self.assertTrue(default_full.has_group(prefix + "subcontract_variation_manager"))
        draft.with_user(default_full).unlink()
        self.assertFalse(draft.exists())

    def test_signature_assigned_read_only_reviewer(self):
        prefix = "smart_construction_core.group_sc_cap_"
        operator = self._user(
            "signature_approval_submitter", prefix + "site_variation_user", prefix + "subcontract_variation_user",
        )
        reader = self._user(
            "signature_approval_reader", prefix + "site_variation_read", prefix + "subcontract_variation_read",
            prefix + "finance_manager",
        )
        manager = self._user(
            "signature_unassigned_manager", prefix + "site_variation_manager", prefix + "subcontract_variation_manager",
        )
        project = self.env["project.project"].create({
            "name": "Signature approval project", "company_id": self.env.company.id,
            "operation_strategy": "direct",
        })
        policies = self.env["sc.approval.policy"]
        policies.search([
            ("target_model", "=", "sc.site.variation"), ("company_id", "=", self.env.company.id),
        ]).action_archive()
        policies.create({
            "name": "Independent signature approval", "code": "variation_independent_review",
            "target_model": "sc.site.variation", "company_id": self.env.company.id,
            "approval_required": True, "mode": "single",
            "step_ids": [Command.create({"name": "Reviewer", "sequence": 1, "approval_scope_key": "finance_manager"})],
        })
        model = self.env["sc.site.variation"]
        self.assertFalse(model.with_user(reader).check_access_rights("write", raise_exception=False))
        for category, decision, final_state in (
            ("general", "validate_tier", "confirmed"),
            ("subcontract", "reject_tier", "rejected"),
        ):
            document = model.with_user(operator).create({
                "project_id": project.id, "subject": final_state, "variation_scope": category,
            })
            document.action_submit()
            self.assertEqual(document.state, "submitted")
            self.assertFalse(document.can_review)
            with self.assertRaises(AccessError), self.env.cr.savepoint():
                getattr(document.with_user(manager), decision)()
            self.assertTrue(document.with_user(reader).can_review)
            _decide_from_work_item(self, document.with_user(reader).env, document, decision)
            self.assertEqual(document.state, final_state)
            if final_state == "confirmed":
                self.assertEqual(document.sc_change_effective_by, reader)
