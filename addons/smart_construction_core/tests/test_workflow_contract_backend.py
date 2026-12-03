# -*- coding: utf-8 -*-
from lxml import etree

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.smart_construction_core import core_extension
from odoo.addons.smart_construction_core.tests.business_case import BusinessTransactionCase
from odoo.addons.smart_construction_core.models.support.workflow_contract_service import (
    _simple_approval_profiles,
)
from odoo.addons.smart_core.core.workflow_contract_injection import (
    inject_workflow_contract,
)

# The delivered `退回草稿` rule: `reopen` maps to `action_reset_draft`, and each of
# these models accepts that method only on a cancelled record.  The map carries the
# native form that renders the same action, so the contract declaration and the arch
# header can be compared instead of drifting apart.
RESET_TO_DRAFT_ENTRIES = {
    "sc.equipment.settlement": "view_sc_equipment_settlement_form",
    "sc.equipment.usage": "view_sc_equipment_usage_form",
    "sc.labor.settlement": "view_sc_labor_settlement_form",
    "sc.labor.usage": "view_sc_labor_usage_form",
    "sc.material.settlement": "view_sc_material_settlement_form",
    "sc.subcontract.register": "view_sc_subcontract_register_form",
    "sc.subcontract.settlement": "view_sc_subcontract_settlement_form",
}


from odoo.addons.smart_core.core.contract_content_extensions import (
    apply_contract_content, requested_content_slots,
)


def _compile_industry_content(env, contract, context):
    context = dict(context or {})
    source = context.pop("source_contract", {})
    context["requested_slots"] = requested_content_slots(contract)
    result = apply_contract_content(contract, core_extension.smart_core_contract_content(env, source, context))
    return result if result != contract else None


@tagged("post_install", "-at_install", "workflow_contract_backend")
class TestWorkflowContractBackend(BusinessTransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.user = self.env.user
        self.project = self.env["project.project"].create({
            "name": "Workflow Contract Project",
            "company_id": self.company.id,
            "user_id": self.user.id,
            "manager_id": self.user.id,
        })
        self.partner = self.env["res.partner"].create({
            "name": "Workflow Contract Partner",
            "company_id": self.company.id,
        })
        self.tax_group = self.env["account.tax.group"].create({
            "name": "Workflow Contract Tax Group",
            "company_id": self.company.id,
        })
        self.tax = self.env["account.tax"].create(
            {
                "name": "Workflow Contract VAT 9%",
                "amount": 9.0,
                "amount_type": "percent",
                "type_tax_use": "purchase",
                "price_include": False,
                "country_id": self.env.ref("base.cn").id,
                "tax_group_id": self.tax_group.id,
                "company_id": self.company.id,
            }
        )
        self.contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Contract",
                "type": "in",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "tax_id": self.tax.id,
                "company_id": self.company.id,
            }
        )
        self.service = self.env["sc.workflow.contract.service"]

    def _set_record_state(self, record, state, **values):
        payload = {"state": state, **values}
        assignments = ", ".join(f"{name} = %s" for name in payload)
        self.env.cr.execute(
            f'UPDATE "{record._table}" SET {assignments} WHERE id = %s',
            [*payload.values(), record.id],
        )
        record.invalidate_recordset(list(payload))
        return record

    def test_reset_to_draft_is_declared_where_the_model_accepts_it(self):
        """`声明了必然拒绝的动作` is a control that can only fail.

        `reopen` maps to `action_reset_draft`, and every model in the map refuses
        that method outside `已取消`, so a profile that declared it in
        `已提交`/`已登记` shipped a dead button while `已取消` - the only state the
        model accepts - declared no way back at all.  The Vue form reads the
        contract and the native form renders the arch header, so both surfaces are
        compared to the model's own precondition here; the entries that can build a
        record also run the declared action in the entry test file
        (`test_the_reset_to_draft_action_is_declared_where_it_runs`).
        """
        service = self.env["sc.workflow.contract.service"]
        self.assertEqual(
            set(RESET_TO_DRAFT_ENTRIES) - set(service.PROFILE_BY_MODEL), set(),
            "every listed model must be contract-governed",
        )
        for model_name, view_xmlid in sorted(RESET_TO_DRAFT_ENTRIES.items()):
            profile = service.PROFILE_BY_MODEL[model_name]
            declared = {
                state for state, actions in profile["state_actions"].items()
                if "reopen" in actions
            }
            with self.subTest(model=model_name, surface="contract"):
                self.assertEqual(
                    declared, {"cancel"},
                    "%s may declare 退回草稿 only where the model accepts it" % model_name,
                )
                self.assertEqual(
                    profile["method_by_action"].get("reopen"), "action_reset_draft",
                    "%s must keep the delivered method identity" % model_name,
                )
            with self.subTest(model=model_name, surface="arch"):
                view = self.env.ref("smart_construction_core.%s" % view_xmlid)
                buttons = etree.fromstring(view.arch.encode("utf-8")).xpath(
                    ".//button[@name='action_reset_draft']"
                )
                self.assertEqual(len(buttons), 1, view_xmlid)
                self.assertEqual(buttons[0].get("invisible"), "state != 'cancel'", view_xmlid)

    def test_the_subcontract_register_reopens_only_from_closed(self):
        """`已关闭` -> `已登记` is a declared transition with its own identity.

        `reopen` in this platform means 重置为草稿 (`cancel` -> `draft`) and its
        label is 退回草稿, so the register's closed transition needs a different
        target state, a different method and a different label: declaring it under
        `reopen` would have shipped one wrong label in one of the two states, and
        declaring it in a state the model refuses would have shipped a button that
        can only fail - the defect the sibling test pins.  The Vue form reads this
        contract through `describe_record()`, so the declaration, the arch header
        and the model's own precondition are compared here.
        """
        service = self.env["sc.workflow.contract.service"]
        profile = service.PROFILE_BY_MODEL["sc.subcontract.register"]
        with self.subTest(surface="contract declaration"):
            self.assertIn("reactivate", service.ACTIONS)
            self.assertEqual(
                {
                    state for state, actions in profile["state_actions"].items()
                    if "reactivate" in actions
                },
                {"closed"},
                "重新打开 belongs to 已关闭 only",
            )
            self.assertEqual(profile["method_by_action"].get("reactivate"), "action_reopen")
            self.assertEqual(profile["label_by_action"].get("reactivate"), "重新打开")
            # The delivered 退回草稿 identity is untouched.
            self.assertEqual(profile["method_by_action"].get("reopen"), "action_reset_draft")
            self.assertEqual(profile["label_by_action"].get("reopen"), "退回草稿")

        view = self.env.ref("smart_construction_core.view_sc_subcontract_register_form")
        buttons = etree.fromstring(view.arch.encode("utf-8")).xpath(
            ".//button[@name='action_reopen']"
        )
        with self.subTest(surface="arch"):
            self.assertEqual(len(buttons), 1, "the 重新打开 button is declared once")
            self.assertEqual(buttons[0].get("invisible"), "state != 'closed'")
            self.assertIn("group_sc_cap_project_manager", buttons[0].get("groups") or "")

        register = self.env["sc.subcontract.register"].create(
            {
                "project_id": self.project.id,
                "subcontractor_id": self.partner.id,
                "subcontract_scope": "关闭重开范围",
                "line_ids": [(0, 0, {"work_scope": "关闭重开工作范围"})],
            }
        )
        with self.subTest(surface="runtime"):
            def keys():
                register.invalidate_recordset()
                return {
                    row["key"]: row
                    for row in service.describe_record(register)["availableActions"]
                }

            self.assertNotIn(
                "reactivate", keys(), "草稿 must not advertise 重新打开"
            )
            register.action_register()
            self.assertEqual(register.state, "active")
            self.assertNotIn(
                "reactivate", keys(), "已登记 must not advertise 重新打开"
            )
            register.action_close()
            self.assertEqual(register.state, "closed")
            closed_keys = keys()
            self.assertIn("reactivate", closed_keys, "已关闭 must declare the way back")
            self.assertNotIn(
                "reopen", closed_keys,
                "已关闭 may not advertise 退回草稿: the model refuses it outside 已取消",
            )
            self.assertTrue(closed_keys["reactivate"]["enabled"])
            self.assertEqual(closed_keys["reactivate"]["method"], "action_reopen")
            # Declared, and actually runnable on the same record.
            register.action_reopen()
            self.assertEqual(register.state, "active")

    def test_expense_claim_draft_contract_is_editable_and_submittable(self):
        claim = self.env["sc.expense.claim"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 100.0,
                "summary": "workflow-contract-smoke",
            }
        )

        contract = self.service.describe_record(claim)

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertEqual(contract["approvalPhase"], "none")
        self.assertEqual(contract["editability"], "editable")
        self.assertIn("submit", {row["key"] for row in contract["availableActions"]})

    def test_general_contract_legacy_confirmed_phase_is_declared(self):
        """`legacy_confirmed` is a real `sc.general.contract` state.

        The profile omitted the key, so `describe_record` answered with the raw
        token through its fallback.  That fallback happens to return the same
        string here - which is exactly why the omission survived: the statusbar
        and the editability verdict were right by accident, and the next value
        added to the Selection would not be.  The declaration is asserted
        directly so the fallback cannot stand in for it again.
        """
        profile = self.service.profile_by_model()["sc.general.contract"]
        self.assertEqual(profile["state_phase"].get("legacy_confirmed"), "legacy_confirmed")

        contract_record = self.env["sc.general.contract"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_name": "Workflow Contract Legacy Confirmed",
                "contract_type": "材料采购",
                "amount_total": 100.0,
                "state": "legacy_confirmed",
            }
        )
        contract = self.service.describe_record(contract_record)

        self.assertEqual(contract["rawState"], "legacy_confirmed")
        self.assertEqual(contract["businessPhase"], "legacy_confirmed")
        self.assertEqual(contract["editability"], "locked")
        self.assertEqual(contract["availableActions"], [])
        self.assertIn(
            "legacy_confirmed",
            {row["value"] for row in contract["statusbar"]["states"]},
        )
        self.assertIn(
            "历史已确认",
            {row["label"] for row in contract["statusbar"]["states"]},
        )

    def test_general_contract_signed_declares_no_transition(self):
        """A signed 一般合同（公司）must not advertise a transition it refuses.

        The profile published `cancel` on `signed`, but `action_cancel` accepts
        only `draft` / `confirmed` and
        `test_p0_state_closure.test_general_contract_blocks_invalid_anchor_or_terminal_cancel`
        locks that refusal, so the declared button's only outcome was a
        UserError. The terminal record is materialised the same way its
        `legacy_confirmed` sibling is, so the declaration is compared with the
        model's own precondition on one record and the check does not depend on
        whether the deployment carries an approval policy for the model; the P0
        test already owns proving the declared ladder reaches `signed`.
        """
        contract_record = self.env["sc.general.contract"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_name": "Workflow Contract Signed",
                "contract_type": "材料采购",
                "amount_total": 100.0,
                "state": "signed",
            }
        )
        self.assertEqual(contract_record.state, "signed")

        contract = self.service.describe_record(contract_record)

        self.assertEqual(contract["rawState"], "signed")
        self.assertEqual(contract["businessPhase"], "effective")
        self.assertEqual(
            contract["availableActions"], [],
            "signed must declare no transition: action_cancel refuses it",
        )
        # Declared-absent and actually-refused describe the same product truth.
        with self.assertRaises(UserError):
            contract_record.action_cancel()

    def test_the_shared_approval_family_declares_only_reachable_states(self):
        """The shared approval template must not carry states its members lack.

        The template shipped `submit`/`rejected` next to `submitted`.  No member's
        Selection can produce either token and none of them inherits
        `tier.validation`, so `describe_record`'s phase lookup never read those
        keys: pure copy residue that the dead-entry registry had to carry for ten
        models, which is how a registration set stops being informative.

        It also declared `reopen` in 已提交, where `action_reset_draft` refuses on
        eight of the ten members - a button whose only outcome is a UserError -
        while 已取消, the state the model accepts, published no way back at all.
        The member list is read from the helper itself so this check cannot be
        narrowed by editing a hand-written map.
        """
        template = _simple_approval_profiles(("probe.model",))["probe.model"]
        self.assertTrue(template, "the helper must return its profile for a probed model")

        profiles = self.service.profile_by_model()
        family = sorted(
            model for model, profile in profiles.items()
            if profile.get("state_actions") == template["state_actions"]
            and profile.get("state_phase") == template["state_phase"]
        )
        self.assertEqual(
            family,
            [
                "sc.equipment.plan",
                "sc.equipment.request",
                "sc.labor.plan",
                "sc.labor.request",
                "sc.material.purchase.request",
                "sc.material.rental.plan",
                "sc.safety.disclosure",
                "sc.safety.plan",
                "sc.subcontract.plan",
                "sc.subcontract.request",
            ],
        )

        self.assertEqual(
            sorted(template["state_phase"]), ["approved", "cancel", "draft", "submitted"],
            "the template must map exactly the states its members can hold",
        )
        for model_name in family:
            profile = profiles[model_name]
            with self.subTest(model=model_name):
                self.assertEqual(
                    sorted(profile["state_phase"]), ["approved", "cancel", "draft", "submitted"],
                )
                declared = {
                    state for state, actions in profile["state_actions"].items()
                    if "reopen" in actions
                }
                self.assertEqual(
                    declared, {"cancel"},
                    "%s may offer 退回草稿 only from 已取消, the state it accepts" % model_name,
                )
                self.assertEqual(profile["method_by_action"].get("reopen"), "action_reset_draft")
                selection = dict(
                    self.env[model_name].fields_get(["state"])["state"]["selection"]
                )
                self.assertEqual(
                    sorted(selection), ["approved", "cancel", "draft", "submitted"],
                    "%s declares phases for states its Selection does not hold" % model_name,
                )

        # The native header carried the same defect: eight of the ten forms
        # rendered 退回草稿 in 已提交, where `action_reset_draft` refuses, and hid
        # it in 已取消, the state it accepts.  The forms are read from the model,
        # so a new form cannot reintroduce the dead control unnoticed.  A form
        # without the button is left alone: the contract may be ahead of the
        # native header, it may never offer a control the model rejects.
        for model_name in family:
            forms = self.env["ir.ui.view"].search(
                [("model", "=", model_name), ("type", "=", "form")]
            )
            self.assertTrue(forms, "%s must have a form view" % model_name)
            gates = set()
            for view in forms:
                buttons = etree.fromstring(view.arch.encode("utf-8")).xpath(
                    ".//button[@name='action_reset_draft']"
                )
                gates |= {button.get("invisible") for button in buttons}
            with self.subTest(model=model_name, surface="arch"):
                self.assertLessEqual(
                    gates, {"state != 'cancel'"},
                    "%s renders 退回草稿 outside 已取消: %s" % (model_name, sorted(gates)),
                )

    def test_profile_methods_resolve_to_existing_model_methods(self):
        profiles = self.service.PROFILE_BY_MODEL
        self.assertTrue(profiles)
        for model_name, profile in profiles.items():
            self.assertIn(model_name, self.env.registry)
            model = self.env[model_name]
            for action_key in set(profile.get("method_by_action", {})):
                method_name = profile.get("method_by_action", {}).get(action_key)
                if not method_name:
                    continue
                self.assertTrue(
                    hasattr(model, method_name),
                    "%s workflow action %s points to missing method %s" % (model_name, action_key, method_name),
                )

    def test_every_workflow_profile_declares_draft_persistence(self):
        profiles = self.service.profile_by_model()
        self.assertTrue(profiles)
        for model_name, profile in profiles.items():
            if profile["surface_kind"] != "business_document":
                continue
            with self.subTest(model=model_name):
                self.assertEqual(
                    profile.get("form_governance", {}).get("primary_action_purpose"),
                    "save_draft",
                )

    def test_every_workflow_profile_exposes_one_submit_action_from_draft(self):
        profiles = self.service.profile_by_model()
        for model_name, profile in profiles.items():
            if profile["surface_kind"] != "business_document":
                continue
            draft_states = {
                raw_state
                for raw_state, phase in profile.get("state_phase", {}).items()
                if phase == "draft"
            }
            with self.subTest(model=model_name):
                self.assertIn("submit", profile.get("method_by_action", {}))
                self.assertTrue(any(
                    "submit" in (profile.get("state_actions", {}).get(raw_state) or [])
                    for raw_state in draft_states
                ))
                self.assertNotIn("direct_handling", profile)

    def test_non_document_workflow_objects_are_explicitly_classified(self):
        profiles = self.service.profile_by_model()
        classified = {
            model_name: profile["surface_kind"]
            for model_name, profile in profiles.items()
            if profile["surface_kind"] != "business_document"
        }
        self.assertEqual(
            classified,
            {
                "sc.dashboard.cockpit.fact": "projection",
                "sc.workbench.item": "projection",
                "sc.workflow.instance": "governance",
                "sc.edition.release.snapshot": "product_configuration",
                "project.risk.action": "operational_task",
                "sc.hazard.source": "master_data",
                "sc.safety.patrol.task": "operational_task",
            },
        )
        for model_name in classified:
            with self.subTest(model=model_name):
                self.assertIsNone(
                    profiles[model_name].get("form_governance", {}).get("primary_action_purpose")
                )

    def test_every_workflow_profile_has_one_explicit_surface_kind(self):
        profiles = self.service.profile_by_model()
        self.assertEqual(
            len(self.service.SURFACE_KIND_BY_MODEL),
            len(self.service.PROFILE_BY_MODEL),
        )
        self.assertEqual(
            set(self.service.SURFACE_KIND_BY_MODEL),
            set(self.service.PROFILE_BY_MODEL),
        )
        for model_name, profile in profiles.items():
            with self.subTest(model=model_name):
                self.assertIn(profile.get("surface_kind"), self.service.SURFACE_KINDS)
        self.assertEqual(
            sum(
                profile["surface_kind"] == "business_document"
                for profile in profiles.values()
            ),
            62,
        )

    def test_profile_surface_kind_requires_an_explicit_declaration(self):
        from odoo.addons.smart_core.utils import contract_governance
        from odoo.addons.smart_core.utils import contract_governance_registry

        registered = contract_governance.register_workflow_contract_profile(
            "res.partner",
            {
                "state_field": "state",
                "state_phase": {"draft": "draft"},
                "state_actions": {"draft": ["cancel"]},
                "method_by_action": {"cancel": "write"},
            },
            source="unit.test",
        )
        self.assertTrue(registered)
        try:
            with self.assertRaisesRegex(
                ValueError,
                "WORKFLOW_PROFILE_SURFACE_KIND_UNDECLARED:res.partner",
            ):
                self.service.profile_by_model()
        finally:
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_REGISTRY.pop("res.partner", None)
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_SOURCES.pop("res.partner", None)

    def test_business_document_without_submit_is_not_published(self):
        from odoo.addons.smart_core.utils import contract_governance
        from odoo.addons.smart_core.utils import contract_governance_registry

        registered = contract_governance.register_workflow_contract_profile(
            "res.partner",
            {
                "surface_kind": "business_document",
                "state_field": "state",
                "state_phase": {"draft": "draft"},
                "state_actions": {"draft": ["cancel"]},
                "method_by_action": {"cancel": "write"},
            },
            source="unit.test",
        )
        self.assertTrue(registered)
        try:
            with self.assertRaisesRegex(
                ValueError,
                "WORKFLOW_PROFILE_BUSINESS_DOCUMENT_SUBMIT_UNDECLARED:res.partner",
            ):
                self.service.profile_by_model()
        finally:
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_REGISTRY.pop("res.partner", None)
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_SOURCES.pop("res.partner", None)

    def test_workflow_profile_rejects_an_unknown_surface_kind(self):
        from odoo.addons.smart_core.utils import contract_governance
        from odoo.addons.smart_core.utils import contract_governance_registry

        registered = contract_governance.register_workflow_contract_profile(
            "res.partner",
            {
                "surface_kind": "unknown_surface",
                "state_field": "state",
                "state_phase": {"draft": "draft"},
                "state_actions": {"draft": ["cancel"]},
                "method_by_action": {"cancel": "write"},
            },
            source="unit.test",
        )
        self.assertTrue(registered)
        try:
            with self.assertRaisesRegex(
                ValueError,
                "WORKFLOW_PROFILE_SURFACE_KIND_INVALID:res.partner:unknown_surface",
            ):
                self.service.profile_by_model()
        finally:
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_REGISTRY.pop("res.partner", None)
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_SOURCES.pop("res.partner", None)

    def test_native_odoo_operational_models_keep_their_native_boundary(self):
        profiles = self.service.profile_by_model()
        for model_name in ("account.move", "purchase.order", "stock.picking"):
            with self.subTest(model=model_name):
                self.assertNotIn(model_name, profiles)

    def test_industry_layer_owns_no_profile_for_a_foreign_model(self):
        """A user/product module publishes its own workflow projection.

        `sc.partner.import.review` is owned by a customer module, so the
        industry layer must not declare its states, actions or methods.  The
        owning module registers the profile through the P0 registry and this
        service merges it; a model that is absent from the current registry
        keeps its actions undeclared instead of being back-filled here.
        """
        service = self.env["sc.workflow.contract.service"]
        industry_models = set(service.PROFILE_BY_MODEL)
        external = service._external_profile_by_model()
        self.assertTrue(
            industry_models.isdisjoint(set(external)),
            "the industry layer must not declare a profile for a foreign model",
        )
        effective = service.profile_by_model()
        self.assertTrue(industry_models.issubset(set(effective)))
        for model_name in sorted(external):
            with self.subTest(model=model_name):
                if model_name in self.env.registry:
                    self.assertIn(model_name, effective)
                else:
                    self.assertNotIn(model_name, effective)
                    self.assertFalse(service.is_model_supported(model_name))

    def test_an_external_profile_whose_methods_do_not_resolve_stays_undeclared(self):
        """Registration alone must not publish an action the model cannot run."""
        from odoo.addons.smart_core.utils import contract_governance
        from odoo.addons.smart_core.utils import contract_governance_registry

        registered = contract_governance.register_workflow_contract_profile(
            "res.partner",
            {
                "surface_kind": "business_document",
                "state_field": "state",
                "state_phase": {"draft": "draft"},
                "state_actions": {"draft": ["submit"]},
                "method_by_action": {"submit": "action_that_does_not_exist"},
            },
            source="unit.test",
        )
        self.assertTrue(registered)
        try:
            service = self.env["sc.workflow.contract.service"]
            self.assertNotIn("res.partner", service.profile_by_model())
            self.assertFalse(service.is_model_supported("res.partner"))
        finally:
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_REGISTRY.pop("res.partner", None)
            contract_governance_registry._WORKFLOW_CONTRACT_PROFILE_SOURCES.pop("res.partner", None)

    def test_supported_model_contract_schema_is_frontend_stable(self):
        expense_contract_wrapper = self.env["construction.contract.expense"].search(
            [("contract_id", "=", self.contract.id)],
            limit=1,
        )
        if not expense_contract_wrapper:
            expense_contract_wrapper = self.env["construction.contract.expense"].create({"contract_id": self.contract.id})
        income_contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Income Contract",
                "type": "out",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "tax_id": self.tax.id,
            }
        )
        income_contract_wrapper = self.env["construction.contract.income"].search(
            [("contract_id", "=", income_contract.id)],
            limit=1,
        )
        if not income_contract_wrapper:
            income_contract_wrapper = self.env["construction.contract.income"].create({"contract_id": income_contract.id})
        receipt_contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Receipt Schema Contract",
                "type": "out",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "tax_id": self.tax.id,
                "company_id": self.company.id,
            }
        )
        records = [
            self.project,
            self.env["payment.request"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "amount": 10.0,
                }
            ),
            self.env["sc.settlement.order"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                }
            ),
            self.env["sc.expense.claim"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "amount": 10.0,
                    "summary": "workflow-contract-schema",
                }
            ),
            self.contract,
            expense_contract_wrapper,
            income_contract_wrapper,
            self.env["sc.payment.execution"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "contract_id": self.contract.id,
                    "paid_amount": 10.0,
                    "payment_account_no": "payer-schema",
                    "receipt_account_no": "payee-schema",
                }
            ),
            self.env["sc.receipt.income"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "contract_id": receipt_contract.id,
                    "amount": 10.0,
                    "receiving_account_no": "receiver-schema",
                }
            ),
            self.env["sc.invoice.registration"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "contract_id": self.contract.id,
                    "amount_total": 10.0,
                }
            ),
            self.env["sc.self.funding.registration"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "amount": 10.0,
                    "payment_account_name": "Company Account",
                    "partner_account_name": "Contractor Account",
                }
            ),
            self.env["sc.financing.loan"].create(
                {
                    "project_id": self.project.id,
                    "amount": 10.0,
                }
            ),
            self.env["sc.treasury.reconciliation"].create(
                {
                    "project_id": self.project.id,
                    "system_difference": 0.0,
                }
            ),
            self.env["sc.general.contract"].create(
                {
                    "project_id": self.project.id,
                    "partner_id": self.partner.id,
                    "contract_name": "Workflow General Contract",
                    "amount_total": 10.0,
                }
            ),
            self.env["sc.settlement.adjustment"].create(
                {
                    "project_id": self.project.id,
                    "contract_id": self.contract.id,
                    "partner_id": self.partner.id,
                    "item_name": "workflow adjustment",
                    "amount": 10.0,
                }
            ),
        ]

        self.assertTrue(
            {record._name for record in records}.issubset(set(self.service.PROFILE_BY_MODEL)),
        )
        for record in records:
            contract = self.service.describe_record(record)
            self._assert_workflow_contract_schema(contract, record)

    def test_deduction_bill_missing_lines_disables_submit(self):
        category = self.env["sc.business.category"].search([("code", "=", "finance.deduction.bill")], limit=1)
        self.assertTrue(category, "扣款单业务分类应已初始化。")
        claim = self.env["sc.expense.claim"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "business_category_id": category.id,
                "expense_type": "扣款单",
                "amount": 100.0,
                "summary": "workflow-deduction-gate",
            }
        )

        contract = self.service.describe_record(claim)
        submit = self._action(contract, "submit")

        self.assertIn("DEDUCTION_BILL_MISSING_LINES", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        self.assertEqual(submit["reason_code"], "DEDUCTION_BILL_MISSING_LINES")

    def test_settlement_submit_contract_separates_business_and_approval_phase(self):
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
            }
        )
        settlement._write_lifecycle("submit")

        contract = self.service.describe_record(settlement)

        self.assertEqual(contract["rawState"], "submit")
        self.assertEqual(contract["businessPhase"], "under_review")
        self.assertIn(contract["approvalPhase"], {"waiting", "pending", "approved", "none"})
        self.assertEqual(contract["editability"], "readonly")

    def test_settlement_missing_lines_disables_submit(self):
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
            }
        )

        contract = self.service.describe_record(settlement)
        submit = self._action(contract, "submit")

        self.assertIn("SETTLEMENT_MISSING_LINES", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        self.assertEqual(submit["reason_code"], "SETTLEMENT_MISSING_LINES")

    def test_settlement_invalid_line_gate_matches_backend_submit_guard(self):
        settlement = self.env["sc.settlement.order"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "line_ids": [
                    (0, 0, {"name": "valid-line", "contract_id": self.contract.id, "qty": 1.0, "price_unit": 100.0}),
                    (0, 0, {"name": "invalid-line", "contract_id": self.contract.id, "qty": 0.0, "price_unit": 1.0}),
                ],
            }
        )

        contract = self.service.describe_record(settlement)
        submit = self._action(contract, "submit")

        self.assertIn("SETTLEMENT_INVALID_LINE_QTY", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            settlement.action_submit()

    def test_payment_missing_basis_disables_submit(self):
        payment = self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        )

        contract = self.service.describe_record(payment)
        submit = self._action(contract, "submit")

        self.assertIn("PAYMENT_MISSING_BASIS", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        self.assertEqual(submit["reason_code"], "PAYMENT_MISSING_BASIS")

    def test_create_catalog_is_not_a_record_execution_grant(self):
        for model_name in ("payment.request", "project.project"):
            with self.subTest(model=model_name):
                catalog = self.service.describe_model_actions(model_name)
                self.assertEqual(catalog["availabilityScope"], "declaration_only")
                self.assertNotIn("record_id", catalog)
                self.assertNotIn("availableActions", catalog)
                self.assertTrue(catalog["actions"])
                self.assertTrue(all(row["key"] for row in catalog["actions"]))
                for action in catalog["actions"]:
                    if action["kind"] == "save":
                        self.assertIsNone(action["method"])
                    else:
                        self.assertTrue(action["method"])

    def test_payment_done_contract_is_locked(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "done")

        contract = self.service.describe_record(payment)

        self.assertEqual(contract["businessPhase"], "done")
        self.assertEqual(contract["editability"], "locked")
        self.assertEqual(contract["availableActions"], [])

    def test_payment_rejected_contract_is_editable_for_correction(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "rejected", reject_reason="请修正付款依据")

        contract = self.service.describe_record(payment)

        self.assertEqual(contract["businessPhase"], "rejected")
        self.assertEqual(contract["editability"], "editable")
        self.assertIn("submit", {row["key"] for row in contract["availableActions"]})

    def test_workflow_editability_never_elevates_readonly_page_authority(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "rejected", reject_reason="只读调用者仍不可编辑")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "read"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertEqual(projected["workflowContract"]["editability"], "editable")
        self.assertEqual(projected["statusContract"]["globalStatus"]["pageAuth"], "read")

    def test_workflow_readonly_narrows_effective_form_surface(self):
        payment = self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        )
        self._set_record_state(payment, "approved")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        projected = self._project_with_platform_workflow(
            self.env,
            {
                "statusContract": {
                    "globalStatus": {
                        "pageAuth": "edit",
                        "effectiveRecordCapabilities": {"read": True, "write": True},
                        "effectiveRenderProfile": "edit",
                    }
                },
                "runtimeContract": {},
            },
            source_contract,
        )
        global_status = projected["statusContract"]["globalStatus"]
        self.assertEqual(projected["workflowContract"]["editability"], "readonly")
        self.assertEqual(global_status["pageAuth"], "read")
        self.assertFalse(global_status["effectiveRecordCapabilities"]["write"])
        self.assertEqual(global_status["effectiveRenderProfile"], "readonly")

    def test_workflow_rejected_editability_preserves_existing_edit_authority(self):
        payment = self._set_record_state(self.env["payment.request"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 10.0,
            }
        ), "rejected", reject_reason="允许有能力经办人修正")
        source_contract = {
            "model": "payment.request",
            "view_type": "form",
            "record_id": payment.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "edit"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertEqual(projected["workflowContract"]["editability"], "editable")
        self.assertEqual(projected["statusContract"]["globalStatus"]["pageAuth"], "edit")

    def test_construction_contract_approval_in_progress_disables_duplicate_submit(self):
        self.env.cr.execute(
            "UPDATE construction_contract SET validation_status=%s WHERE id=%s",
            ("waiting", self.contract.id),
        )
        self.contract.invalidate_recordset()

        contract = self.service.describe_record(self.contract)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn(contract["approvalPhase"], {"waiting", "pending"})
        self.assertIn("CONTRACT_APPROVAL_IN_PROGRESS", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])

    def test_construction_contract_missing_lines_disables_complete_and_backend_blocks_close(self):
        self.env.cr.execute(
            "UPDATE construction_contract SET state=%s, validation_status=%s WHERE id=%s",
            ("confirmed", "validated", self.contract.id),
        )
        self.contract.invalidate_recordset()

        contract = self.service.describe_record(self.contract)
        complete = self._action(contract, "complete")

        self.assertEqual(contract["rawState"], "confirmed")
        self.assertEqual(contract["businessPhase"], "approved")
        self.assertIn("CONTRACT_MISSING_LINES_FOR_CLOSE", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(complete["enabled"])
        with self.assertRaises(UserError):
            self.contract.action_close()

    def test_construction_contract_cancel_does_not_depend_on_user_email(self):
        user = self.env["res.users"].create(
            {
                "name": "Workflow Contract User Without Email",
                "login": "workflow_contract_no_email",
                "company_id": self.company.id,
                "company_ids": [(6, 0, [self.company.id])],
                "groups_id": [
                    (6, 0, [
                        self.env.ref("base.group_user").id,
                        self.env.ref("smart_construction_core.group_sc_cap_business_initiator").id,
                        self.env.ref("smart_construction_core.group_sc_cap_contract_user").id,
                        self.env.ref("smart_construction_core.group_sc_cap_finance_read").id,
                    ])
                ],
            }
        )
        self.assertFalse(user.email)
        self.project.write({"user_id": user.id})

        self.contract.with_user(user).action_cancel()

        self.assertEqual(self.contract.state, "cancel")

    def test_payment_execution_missing_request_disables_submit_and_backend_blocks_confirm(self):
        execution = self.env["sc.payment.execution"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "paid_amount": 100.0,
                "payment_account_no": "payer-001",
                "receipt_account_no": "payee-001",
            }
        )

        contract = self.service.describe_record(execution)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("PAYMENT_EXECUTION_MISSING_REQUEST", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            execution.action_confirm()

    def test_paid_payment_execution_keeps_field_scoped_reversal_editability(self):
        execution = self._set_record_state(self.env["sc.payment.execution"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "paid_amount": 100.0,
                "payment_account_no": "payer-001",
                "receipt_account_no": "payee-001",
            }
        ), "paid")

        contract = self.service.describe_record(execution)

        self.assertEqual(contract["businessPhase"], "done")
        self.assertEqual(contract["editability"], "editable")
        self.assertIn("reverse_payment", {row["key"] for row in contract["availableActions"]})

    def test_receipt_income_missing_request_disables_submit_and_backend_blocks_confirm(self):
        receipt_contract = self.env["construction.contract"].create(
            {
                "subject": "Workflow Receipt Contract",
                "type": "out",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "company_id": self.company.id,
            }
        )
        receipt = self.env["sc.receipt.income"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": receipt_contract.id,
                "amount": 100.0,
                "receiving_account_no": "receive-001",
            }
        )

        contract = self.service.describe_record(receipt)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("RECEIPT_INCOME_MISSING_REQUEST", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            receipt.action_confirm()

    def test_invoice_registration_missing_invoice_no_disables_submit_and_backend_blocks_confirm(self):
        invoice = self.env["sc.invoice.registration"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "amount_total": 100.0,
            }
        )

        contract = self.service.describe_record(invoice)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("INVOICE_REGISTRATION_MISSING_INVOICE_NO", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            invoice.action_confirm()

    def test_self_funding_missing_attachment_disables_submit_and_backend_blocks_confirm(self):
        funding = self.env["sc.self.funding.registration"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 100.0,
                "payment_account_name": "Company Account",
                "partner_account_name": "Contractor Account",
            }
        )

        contract = self.service.describe_record(funding)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("SELF_FUNDING_ATTACHMENT_REQUIRED", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            funding.action_confirm()

    def test_financing_loan_missing_partner_disables_submit_and_backend_blocks_confirm(self):
        loan = self.env["sc.financing.loan"].create(
            {
                "project_id": self.project.id,
                "amount": 100.0,
            }
        )

        contract = self.service.describe_record(loan)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("FINANCING_LOAN_MISSING_PARTNER", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            loan.action_confirm()

    def test_treasury_reconciliation_missing_ledger_disables_submit_and_backend_blocks_confirm(self):
        reconciliation = self.env["sc.treasury.reconciliation"].create(
            {
                "project_id": self.project.id,
                "system_difference": 0.0,
            }
        )

        contract = self.service.describe_record(reconciliation)
        submit = self._action(contract, "submit")

        self.assertEqual(contract["rawState"], "draft")
        self.assertEqual(contract["businessPhase"], "draft")
        self.assertIn("TREASURY_RECONCILIATION_MISSING_LEDGER", {row["reasonCode"] for row in contract["evidenceGate"]})
        self.assertFalse(submit["enabled"])
        with self.assertRaises(UserError):
            reconciliation.action_confirm()

    def test_platform_contract_injects_workflow_for_existing_form(self):
        claim = self.env["sc.expense.claim"].create(
            {
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "amount": 50.0,
                "summary": "workflow-hook-smoke",
            }
        )
        source_contract = {
            "model": "sc.expense.claim",
            "view_type": "form",
            "record_id": claim.id,
        }
        base_contract = {
            "statusContract": {"globalStatus": {"pageAuth": "read"}},
            "runtimeContract": {},
        }

        projected = self._project_with_platform_workflow(
            self.env,
            base_contract,
            source_contract,
        )

        self.assertIsInstance(projected, dict)
        self.assertEqual(projected["workflowContract"]["model"], "sc.expense.claim")
        self.assertEqual(projected["workflowContract"]["businessPhase"], "draft")
        self.assertEqual(projected["workflowContract"]["rawState"], "draft")
        self.assertNotIn("workflowContract", projected["runtimeContract"])
        self.assertEqual(projected["statusContract"]["globalStatus"]["workflowPhase"], "draft")

    def _action(self, contract, key):
        for row in contract["availableActions"]:
            if row["key"] == key:
                return row
        self.fail("missing workflow action: %s" % key)

    def _project_with_platform_workflow(self, env, base_contract, source_contract):
        projected = _compile_industry_content(
            env,
            base_contract,
            {"source_contract": source_contract, "view_type": "form"},
        )
        projected = dict(projected or base_contract)
        inject_workflow_contract(
            env,
            projected,
            source_contract,
            model=source_contract["model"],
            view_type="form",
        )
        return projected

    def _assert_workflow_contract_schema(self, contract, record):
        self.assertEqual(contract["source"]["kind"], "sc_backend_workflow_contract")
        self.assertEqual(contract["model"], record._name)
        self.assertEqual(contract["record_id"], record.id)
        self.assertEqual(contract["availabilityScope"], "record")
        self.assertEqual(contract["stateField"], self.service.PROFILE_BY_MODEL[record._name]["state_field"])
        self.assertIsInstance(contract["rawState"], str)
        self.assertTrue(contract["businessPhase"])
        self.assertTrue(contract["approvalPhase"])
        self.assertIn(contract["editability"], {"editable", "readonly", "locked"})
        self.assertIsInstance(contract["statusbar"], dict)
        self.assertEqual(contract["statusbar"]["field"], contract["stateField"])
        self.assertTrue(contract["statusbar"]["current"])
        self.assertTrue(contract["statusbar"]["readonly"])
        self.assertTrue(contract["statusbar"]["states"])
        self.assertIn(contract["statusbar"]["current"], {row["value"] for row in contract["statusbar"]["states"]})
        self.assertIsInstance(contract["evidenceGate"], list)
        self.assertIsInstance(contract["availableActions"], list)
        for gate in contract["evidenceGate"]:
            self.assertTrue(gate["reasonCode"])
            self.assertTrue(gate["message"])
            self.assertIsInstance(gate["actionKeys"], list)
            self.assertIn(gate["severity"], {"block", "warn", "info"})
        for action in contract["availableActions"]:
            self.assertTrue(action["key"])
            self.assertTrue(action["label"])
            self.assertIn(action["intent"], {"data.write", "server.object"})
            self.assertIn(action["kind"], {"save", "transition", "approval"})
            self.assertIn(action["enabled"], {True, False})
            self.assertEqual(action["target"]["model"], record._name)
            self.assertEqual(action["target"]["id"], record.id)
            self.assertEqual(action["target"]["method"], action["method"])
            if action["enabled"]:
                self.assertEqual(action["reason_code"], "OK")
                self.assertEqual(action["blocked_message"], "")
            else:
                self.assertTrue(action["reason_code"])
                self.assertTrue(action["blocked_message"])


@tagged("post_install", "-at_install", "be_close_01_workflow_contract")
class TestBEClose01WorkflowContract(TransactionCase):
    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.user = self.env.user
        self.project = self.env["project.project"].create(
            {
                "name": "BE-CLOSE-01 Workflow Project",
                "company_id": self.company.id,
                "user_id": self.user.id,
                "manager_id": self.user.id,
            }
        )
        self.partner = self.env["res.partner"].create(
            {
                "name": "BE-CLOSE-01 Workflow Partner",
                "company_id": self.company.id,
            }
        )
        self.contract = self.env["construction.contract"].create(
            {
                "subject": "BE-CLOSE-01 Workflow Contract",
                "type": "in",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "company_id": self.company.id,
            }
        )
        self.service = self.env["sc.workflow.contract.service"]

    def _action(self, contract, key):
        for row in contract["availableActions"]:
            if row["key"] == key:
                return row
        self.fail("missing workflow action: %s" % key)

    def test_create_catalog_is_not_a_record_execution_grant(self):
        for model_name in ("payment.request", "project.project"):
            with self.subTest(model=model_name):
                catalog = self.service.describe_model_actions(model_name)
                self.assertEqual(catalog["availabilityScope"], "declaration_only")
                self.assertNotIn("record_id", catalog)
                self.assertNotIn("availableActions", catalog)
                self.assertTrue(catalog["actions"])
                self.assertTrue(all(row["key"] for row in catalog["actions"]))
                for action in catalog["actions"]:
                    if action["kind"] == "save":
                        self.assertIsNone(action["method"])
                    else:
                        self.assertTrue(action["method"])

    def test_payment_approved_done_names_payment_execution_gate(self):
        payment = self.env["payment.request"].create(
            {
                "name": "BE-CLOSE-01-PAYMENT-001",
                "type": "pay",
                "project_id": self.project.id,
                "partner_id": self.partner.id,
                "contract_id": self.contract.id,
                "company_id": self.company.id,
                "currency_id": self.company.currency_id.id,
                "amount": 10.0,
            }
        )
        self.env["payment.request.line"].create(
            {
                "request_id": payment.id,
                "legacy_line_id": "BE-CLOSE-01-PAYMENT-LINE",
                "legacy_parent_id": "BE-CLOSE-01-PAYMENT-PARENT",
                "contract_id": self.contract.id,
                "amount": payment.amount,
                "current_pay_amount": payment.amount,
            }
        )
        self.env.cr.execute(
            "UPDATE payment_request SET state='approved', validation_status='validated' WHERE id=%s",
            (payment.id,),
        )
        payment.invalidate_recordset(["state", "validation_status", "contract_id"])

        contract = self.service.describe_record(payment)
        done = self._action(contract, "done")

        self.assertEqual(contract["availabilityScope"], "record")
        self.assertEqual(contract["rawState"], "approved")
        self.assertIn(
            "PAYMENT_EXECUTION_REQUIRED",
            {row["reasonCode"] for row in contract["evidenceGate"]},
        )
        self.assertFalse(done["enabled"])
        self.assertEqual(done["reason_code"], "PAYMENT_EXECUTION_REQUIRED")
        self.assertIn("专业付款登记", done["blocked_message"])
        with self.assertRaises(UserError):
            payment.action_done()

    def test_project_lifecycle_contract_tracks_action_and_status_readback(self):
        self.project.action_sc_submit()
        self.project.action_sc_start()

        self.assertEqual(self.project.lifecycle_state, "in_progress")
        contract = self.service.describe_record(self.project)
        by_key = {row["key"]: row for row in contract["availableActions"]}

        self.assertEqual(contract["availabilityScope"], "record")
        self.assertEqual(contract["rawState"], "in_progress")
        self.assertEqual(contract["businessPhase"], "effective")
        self.assertEqual(contract["statusbar"]["field"], "lifecycle_state")
        self.assertEqual(contract["statusbar"]["current"], "in_progress")
        self.assertEqual(
            set(by_key),
            {"pause", "complete", "advance_closing", "close"},
        )
        for action_key, method in {
            "pause": "action_sc_pause",
            "complete": "action_sc_mark_done",
            "advance_closing": "action_sc_begin_closing",
            "close": "action_sc_close",
        }.items():
            self.assertEqual(by_key[action_key]["method"], method)
            self.assertEqual(by_key[action_key]["target"]["method"], method)
            self.assertEqual(by_key[action_key]["reason_code"], "OK")

        self.project.action_sc_pause()
        paused = self.service.describe_record(self.project)
        paused_by_key = {row["key"]: row for row in paused["availableActions"]}
        self.assertEqual(paused["rawState"], "paused")
        self.assertEqual(paused["statusbar"]["current"], "paused")
        self.assertEqual(set(paused_by_key), {"resume", "close"})

    def test_project_terminal_contract_uses_the_model_blocker(self):
        self.project.action_sc_submit()
        self.project.action_sc_start()
        self.project.action_sc_mark_done()
        settlement = self.env["sc.settlement.order"].create({
            "name": "IB02 formal terminal settlement",
            "project_id": self.project.id,
            "partner_id": self.partner.id,
            "settlement_type": "out",
        })
        self.assertEqual(settlement.state, "draft")
        self.assertIn(
            "P0_PROJECT_TERMINAL_BLOCKED",
            {row["reasonCode"] for row in self.project._workflow_lifecycle_blockers("closed")},
        )

        contract = self.service.describe_record(self.project)
        close = self._action(contract, "close")

        self.assertFalse(close["enabled"])
        self.assertEqual(close["reason_code"], "P0_PROJECT_TERMINAL_BLOCKED")
        self.assertIn("未完成结算单", close["blocked_message"])
        self.assertIn(
            "P0_PROJECT_TERMINAL_BLOCKED",
            {row["reasonCode"] for row in contract["evidenceGate"]},
        )
        with self.assertRaises(UserError):
            self.project.action_sc_close()

    def test_draft_activate_domain_denial_is_explicit(self):
        contract = self.service.describe_record(self.project)
        by_key = {row["key"]: row for row in contract["availableActions"]}

        self.assertFalse(by_key["activate"]["enabled"])
        self.assertEqual(by_key["activate"]["reason_code"], "PROJECT_NOT_APPROVED_FOR_START")

    def test_record_action_must_match_catalog_identity(self):
        contract = self.service.describe_record(self.project)
        by_key = {row["key"]: row for row in contract["availableActions"]}
        by_key["activate"]["method"] = "action_sc_pause"

        with self.assertRaisesRegex(
            ValueError,
            "WORKFLOW_RECORD_ACTION_DECLARATION_MISMATCH",
        ):
            self.service._assert_workflow_contract_consistency(contract)

    def test_statusbar_must_use_record_state_fact(self):
        contract = self.service.describe_record(self.project)
        contract["statusbar"]["current"] = "approved"

        with self.assertRaisesRegex(
            ValueError,
            "WORKFLOW_STATUS_FIELD_INCONSISTENT",
        ):
            self.service._assert_workflow_contract_consistency(contract)

    def test_record_contract_omits_unauthorized_actions(self):
        base_group = self.env.ref("base.group_user")
        payment_read_group = self.env.ref(
            "smart_construction_core.group_sc_cap_finance_read"
        )
        reader = self.env["res.users"].create({
            "name": "BE-CLOSE-01 Payment Reader",
            "login": "be_close_01_payment_reader",
            "company_id": self.company.id,
            "company_ids": [(6, 0, [self.company.id])],
            "groups_id": [(6, 0, [base_group.id, payment_read_group.id])],
        })
        payment = self.env["payment.request"].create({
            "name": "BE-CLOSE-01-READER",
            "type": "pay",
            "project_id": self.project.id,
            "partner_id": self.partner.id,
            "contract_id": self.contract.id,
            "company_id": self.company.id,
            "currency_id": self.company.currency_id.id,
            "amount": 10.0,
        })

        contract = self.service.with_user(reader).describe_record(payment)
        by_key = {row["key"]: row for row in contract["availableActions"]}

        self.assertNotIn("submit", by_key)
        self.assertNotIn("done", by_key)
        self.assertNotIn("cancel", by_key)
