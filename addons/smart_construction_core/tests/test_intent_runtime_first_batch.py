"""Opt-in P4 evidence for the shared Intent runtime on an installed synthetic database."""

from ast import literal_eval
from contextlib import ExitStack
from copy import deepcopy
import json
import logging
from unittest.mock import patch

from odoo import Command
from odoo.tests.common import tagged

from odoo.addons.smart_core.core.extension_loader import (
    handlers_for_env,
    resolve_extension_modules,
)
from odoo.addons.smart_core.core.http_result_policy import normalize_result_shape
from odoo.addons.smart_core.core.intent_operation_policy import policy_for_handler
from odoo.addons.smart_core.core.intent_surface_builder import IntentSurfaceBuilder
from odoo.addons.smart_core.handlers.api_onchange import ApiOnchangeHandler
from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
from odoo.addons.smart_core.security.intent_authorization import handler_group_decision

from .business_case import BusinessTransactionCase

_logger = logging.getLogger(__name__)


def typed(value):
    """Keep Python types when serializing the arguments and result of native ORM."""
    if isinstance(value, dict):
        return {"dict": [[typed(key), typed(item)] for key, item in sorted(value.items(), key=lambda pair: repr(pair[0]))]}
    if isinstance(value, (list, tuple)):
        return {type(value).__name__: [typed(item) for item in value]}
    if isinstance(value, (str, int, float, bool)) or value is None:
        return {type(value).__name__: value}
    return {type(value).__name__: str(value)}


@tagged("-standard", "-at_install", "post_install", "intent_runtime_first_batch")
class TestIntentRuntimeFirstBatch(BusinessTransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.finance = cls._actor("finance", "smart_construction_core.group_sc_role_finance_user", "account.group_account_user")
        cls.manager = cls._actor("project_manager", "smart_construction_core.group_sc_role_project_manager")
        cls.finance_manager = cls._actor("finance_manager", "smart_construction_core.group_sc_role_finance_manager")
        cls.project = cls.env["project.project"].create({"name": "IR synthetic project", "company_id": cls.env.company.id})
        cls.project.message_subscribe(partner_ids=cls.finance.partner_id.ids)
        cls.partner = cls.env["res.partner"].create({"name": "IR synthetic supplier", "supplier_rank": 1})
        cls.contract = cls.env["construction.contract"].create({
            "subject": "IR synthetic contract", "type": "in",
            "project_id": cls.project.id, "partner_id": cls.partner.id,
        })
        cls.payment = cls.env["payment.request"].create({
            "type": "pay", "contract_id": cls.contract.id, "amount": 100,
        })
        cls.cancelled = cls.payment.copy()
        cls.cancelled.with_user(cls.finance_manager).action_cancel()
        cls.journal = cls.env["account.journal"].create({
            "name": "IR synthetic journal", "code": "IR01", "type": "general",
            "company_id": cls.env.company.id,
        })
        cls.account = cls.env["account.account"].create({
            "name": "IR synthetic child amount", "code": "IR0191",
            "account_type": "asset_current", "company_id": cls.env.company.id,
        })

        cls.journal_view = cls.env["ir.ui.view"].create({
            "name": "IR synthetic account move form",
            "model": "account.move",
            "type": "form",
            "arch": """
                <form>
                    <field name="move_type"/>
                    <field name="suitable_journal_ids" invisible="1"/>
                    <field name="journal_id"/>
                    <field name="company_id"/>
                    <field name="currency_id"/>
                    <field name="line_ids">
                        <tree editable="bottom">
                            <field name="company_id" column_invisible="True"/>
                            <field name="account_id"/>
                            <field name="currency_id"/>
                            <field name="debit"/>
                            <field name="credit"/>
                            <field name="balance"/>
                            <field name="amount_currency"/>
                        </tree>
                    </field>
                </form>
            """,
        })

    @classmethod
    def _actor(cls, suffix, *groups):
        return cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": f"IR synthetic {suffix}", "login": f"ir-runtime-{suffix}",
            "company_id": cls.env.company.id, "company_ids": [Command.set(cls.env.company.ids)],
            "groups_id": [Command.set([cls.env.ref(xmlid).id for xmlid in (
                "base.group_user", "smart_core.group_smart_core_data_operator", *groups,
            )])],
        })

    def _business_snapshot(self):
        self.env.flush_all()
        self.env.cr.execute("""
            SELECT
                (SELECT jsonb_agg(to_jsonb(p) ORDER BY p.id) FROM payment_request p WHERE company_id = %s),
                (SELECT jsonb_agg(to_jsonb(m) ORDER BY m.id) FROM account_move m WHERE company_id = %s),
                (SELECT jsonb_agg(to_jsonb(l) ORDER BY l.id) FROM account_move_line l WHERE company_id = %s)
        """, self.env.company.ids * 3)
        return self.env.cr.fetchone()

    def _observe(self, params, format_request):
        actor = self.env["payment.request"].with_user(self.finance).env
        payload = deepcopy(params) | format_request
        model_names = [params["model"]]
        if "child_onchange" in params or "child_initialization" in params:
            model_names.append("account.move.line")
        observations = {"native": [], "defaults": [], "authorizations": 0}

        def traced(model_class, name, label):
            original = getattr(model_class, name)

            def record(records, *args, **kwargs):
                entry = {"model": records._name, "ids": records.ids, "args": typed(args), "kwargs": typed(kwargs)}
                observations[label].append(entry)
                result = original(records, *args, **kwargs)
                entry["result"] = typed(result)
                return result
            return record

        state_before = self._business_snapshot()
        with ExitStack() as stack:
            for name in model_names:
                model_class = type(actor[name])
                for method, label in (("onchange", "native"), ("default_get", "defaults")):
                    stack.enter_context(patch.object(model_class, method, traced(model_class, method, label)))
            read_authority = ApiOnchangeHandler._read_onchange_authorization

            def read(handler, *args, **kwargs):
                observations["authorizations"] += 1
                return read_authority(handler, *args, **kwargs)

            stack.enter_context(patch.object(ApiOnchangeHandler, "_read_onchange_authorization", read))
            reply = normalize_result_shape(
                UiContractV2Handler(actor).execute_intent("api.onchange", payload={"params": payload})
            )
        self.assertEqual(state_before, self._business_snapshot(), "native onchange persisted a business change")
        observations.update(
            requested_patch=ApiOnchangeHandler._wants_v2_patch(payload),
            returned_patch="unified_page_patch_v2" in reply,
            widget_status=reply.get("unified_page_patch_v2", {}).get("statusPatch", {}).get("widgetStatus", []),
            ok=reply.get("ok"),
            error=reply.get("error"),
            business_result=typed(reply.get("data")),
            persisted_business_changes=0,
        )
        return observations

    def test_installed_onchange_response_format_differential(self):
        view = self.env.ref("smart_construction_core.view_payment_request_form")
        root = {"model": "payment.request", "view_id": view.id}
        edit = {**root, "res_id": self.payment.id}
        context_default = {"default_project_id": self.project.id, "default_type": "pay"}
        amount = {"values": {"amount": 103.25}, "changed_fields": ["amount"]}
        child_values = {
            "account_id": self.account.id, "currency_id": self.env.company.currency_id.id,
            "debit": 21.5, "credit": 0.0, "balance": 0.0, "amount_currency": 0.0,
        }
        child = {
            "model": "account.move", "view_id": self.journal_view.id,
            "values": {"move_type": "entry", "journal_id": self.journal.id,
                       "company_id": self.env.company.id, "currency_id": self.env.company.currency_id.id},
            "changed_fields": [],
            "child_onchange": {"field": "line_ids", "fields": list(child_values),
                               "values": child_values,
                               "changed_fields": ["debit"], "record_id": 0},
        }
        samples = {
            "create": {**root, **amount},
            "edit": {**edit, **amount},
            "dynamic_readonly": {**root, **amount, "res_id": self.cancelled.id},
            "dynamic_hidden": {**root, "values": {"receipt_type": "IR synthetic receipt"}, "changed_fields": ["receipt_type"]},
            "defaults": {**root, **amount, "context": context_default},
            "child_line": child,
            "state_bar_create": {**root, "values": {"state": "approved"}, "changed_fields": ["state"]},
            "state_bar_edit": {**edit, "values": {"state": "approved"}, "changed_fields": ["state"]},
        }
        result = {}
        for case, params in samples.items():
            result[case] = {
                "ordinary": self._observe(params, {"include_v2_patch": False}),
                "patch_flag": self._observe(params, {"include_v2_patch": True}),
                "version_2": self._observe(params, {"contract_version": "2.7.0"}),
            }
            self.assertEqual(
                [row["requested_patch"] for row in result[case].values()], [False, True, True],
            )
        _logger.info("IR06_DIFFERENTIAL=%s", json.dumps(result, ensure_ascii=False, sort_keys=True))
        comparable = ("native", "defaults", "authorizations", "ok", "error", "business_result")
        for case, formats in result.items():
            with self.subTest(case=case):
                ordinary = formats["ordinary"]
                self.assertTrue(ordinary["ok"], ordinary["error"])
                for name in ("patch_flag", "version_2"):
                    actual = formats[name]
                    for dimension in comparable:
                        self.assertEqual(actual[dimension], ordinary[dimension], (name, dimension))
                    self.assertTrue(actual["returned_patch"], name)
                self.assertFalse(ordinary["returned_patch"])
                self.assertEqual(formats["patch_flag"]["widget_status"], formats["version_2"]["widget_status"])
                if case in {"dynamic_readonly", "dynamic_hidden", "state_bar_create", "state_bar_edit"}:
                    self.assertFalse(ordinary["native"], "ineligible input reached native onchange")
                else:
                    self.assertEqual(len(ordinary["native"]), 1, "expected a real native onchange")

    def test_installed_create_scene_uses_native_first_onchange(self):
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from .test_scenario_direct_entry_initialization import TestScenarioDirectInitialization

        TestScenarioDirectInitialization._ensure_published_scenario_fixture(self)
        menu = self.env.ref("smart_construction_core.menu_sc_user_payment_apply")
        scene_key = "entry.smart_construction_core.menu_sc_user_payment_apply"
        model = self.env["payment.request"].with_user(self.finance)
        env = model.env
        native_calls = []
        original = type(model).onchange

        def traced_onchange(records, values, field_names, fields_spec):
            native_calls.append((deepcopy(values), list(field_names), records.env.uid))
            return original(records, values, field_names, fields_spec)

        request = {
            "source_type": "scene_contract", "scene_key": scene_key,
            "view_type": "form", "render_profile": "create",
            "client_type": "web_pc", "delivery_profile": "full",
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
            "create_initialization": True,
        }
        before = self._business_snapshot()
        with patch.dict("os.environ", {"SC_CREATE_INITIALIZATION_SCENE": scene_key}), patch.object(
            type(model), "onchange", traced_onchange,
        ):
            for options, expected_contract in (
                ({}, False),
                ({"context": {"default_contract_id": str(self.contract.id), "default_state": "approved",
                              "default_type": "receive"}}, self.contract.id),
                ({"context_raw": json.dumps({"default_contract_id": self.contract.id})}, self.contract.id),
            ):
                with self.subTest(options=options):
                    result = UiContractV2Handler(env, su_env=self.env).handle({**request, **options})
                    self.assertTrue(result.ok, result.error)
                    self.assertNotEqual(result.code, 304)
                    self.assertEqual(result.data["sceneEnvelope"]["nativeTarget"]["menuId"], menu.id)
                    initial = result.data["createInitialization"]
                    self.assertEqual(initial["status"], "complete")
                    self.assertEqual(initial["values"]["state"], "draft")
                    self.assertEqual(initial["values"]["type"], "pay")
                    self.assertEqual(initial["values"]["amount"], 0.0)
                    if expected_contract:
                        self.assertEqual(initial["values"]["contract_id"][0], expected_contract)
                        self.assertEqual(initial["values"]["project_id"][0], self.project.id)
                    else:
                        self.assertIs(initial["values"]["contract_id"], False)
        self.assertEqual(native_calls, [({}, [], self.finance.id)] * 3)
        self.assertEqual(before, self._business_snapshot())

    def test_installed_create_source_form_demand_parity(self):
        from collections import Counter
        from odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler import PageAssembler
        from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from odoo.addons.smart_core.core.native_view_parsed_cache import RequestScopedCarrier
        from time import perf_counter
        from .test_scenario_direct_entry_initialization import TestScenarioDirectInitialization

        TestScenarioDirectInitialization._ensure_published_scenario_fixture(self)
        scene_key = "entry.smart_construction_core.menu_sc_user_payment_apply"
        model = self.env["payment.request"].with_user(self.finance)
        dispatch = UiContractV2Handler._dispatch_native_surface_source
        calls = {}
        hits = []
        default_calls = []
        take = RequestScopedCarrier.take_create_defaults
        get_defaults = type(model).default_get
        inject_relations = PageAssembler._inject_relation_entry_contract
        build_dialog = PageAssembler._build_relation_search_dialog_contract
        get_view_contract = type(self.env["app.view.config"]).get_contract_api
        relation_views = {}

        def compared_view_contract(config, *args, **kwargs):
            if not kwargs.get("relation_dialog"):
                return get_view_contract(config, *args, **kwargs)
            queries = self.env.cr.sql_log_count
            started = perf_counter()
            projected = get_view_contract(config, *args, **kwargs)
            projected_ms = (perf_counter() - started) * 1000
            projected_sql = self.env.cr.sql_log_count - queries
            queries = self.env.cr.sql_log_count
            started = perf_counter()
            complete = get_view_contract(config, *args, **{**kwargs, "relation_dialog": False})
            complete_ms = (perf_counter() - started) * 1000
            self.assertEqual(typed(projected), typed({key: complete[key] for key in projected}))
            relation_views[config.model] = {
                "projected_ms": projected_ms, "complete_ms": complete_ms,
                "projected_sql": projected_sql, "complete_sql": self.env.cr.sql_log_count - queries,
            }
            return projected

        def traced_defaults(records, names):
            default_calls.append(len(names))
            return get_defaults(records, names)

        def read_defaults(carrier, records, names):
            defaults = take(carrier, records, names)
            if defaults is not None:
                hits.append(frozenset(names))
            return defaults

        def get_contract(scoped, *, compare_dialogs=False):
            relation_calls = Counter()
            dialog_calls = Counter()

            def traced_relations(assembler, data, model_name, **kwargs):
                if model_name == model._name:
                    relation_calls["calls"] += 1
                return inject_relations(assembler, data, model_name, **kwargs)

            def traced_dialog(assembler, relation, model_name=""):
                if model_name != model._name:
                    return build_dialog(assembler, relation, model_name=model_name)
                queries = self.env.cr.sql_log_count
                started = perf_counter()
                try:
                    return build_dialog(assembler, relation, model_name=model_name)
                finally:
                    dialog_calls["calls"] += 1
                    dialog_calls["ms"] += (perf_counter() - started) * 1000
                    dialog_calls["sql"] += self.env.cr.sql_log_count - queries

            def traced(env, su_env, params, **kwargs):
                queries = self.env.cr.sql_log_count
                started = perf_counter()
                data, meta = dispatch(env, su_env, params, **{**kwargs, "requested_form_only": scoped})
                calls[scoped] = {
                    "views": list(data["views"]),
                    "sql": self.env.cr.sql_log_count - queries,
                    "elapsed_ms": round((perf_counter() - started) * 1000, 2),
                }
                return data, meta

            request = {
                "source_type": "scene_contract", "scene_key": scene_key,
                "view_type": "form", "render_profile": "create",
                "client_type": "web_pc", "delivery_profile": "full",
                "accepted_contract_versions": ["2.7.x"],
                "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
                "context": {"default_contract_id": self.contract.id},
                "create_initialization": True,
            }
            default_calls.clear()
            with (
                patch.object(UiContractV2Handler, "_dispatch_native_surface_source", staticmethod(traced)),
                patch.object(RequestScopedCarrier, "take_create_defaults", read_defaults if scoped else lambda *args: None),
                patch.object(type(model), "default_get", traced_defaults),
                patch.object(PageAssembler, "_inject_relation_entry_contract", traced_relations),
                patch.object(PageAssembler, "_build_relation_search_dialog_contract", traced_dialog),
                patch.object(
                    type(self.env["app.view.config"]), "get_contract_api",
                    compared_view_contract if compare_dialogs else get_view_contract,
                ),
            ):
                result = UiContractV2Handler(model.env, su_env=self.env).handle(request)
            self.assertTrue(result.ok, result.error)
            calls[scoped]["defaults_fields_per_call"] = default_calls.copy()
            calls[scoped]["relation_passes"] = relation_calls["calls"]
            calls[scoped]["relation_dialogs"] = dict(dialog_calls)
            return result.data

        business_before = self._business_snapshot()
        with patch.dict("os.environ", {"SC_CREATE_INITIALIZATION_SCENE": scene_key}):
            baseline = get_contract(False)
            scoped = get_contract(True)
            original_scoped_stats = calls[True]
            compared = get_contract(True, compare_dialogs=True)
            calls[True] = original_scoped_stats
        self.assertEqual(len(relation_views), 15)
        _logger.info("NR13_RELATION_DIALOG_PARITY=%s", json.dumps(relation_views, sort_keys=True))

        def catalog(contract):
            return [
                {key: row.get(key) for key in ("viewType", "surfaceRole", "viewId", "viewXmlId", "selectable", "rendererStatus")}
                for row in contract["nativeActionContract"]["viewSet"]["orderedViews"]
            ]

        facets = ("pageInfo", "sceneEnvelope", "createInitialization", "layoutContract",
                  "statusContract", "actionContract", "dataContract")
        mismatches = [key for key in facets if typed(baseline.get(key)) != typed(scoped.get(key))]
        _logger.info("NR09_FORM_DEMAND=%s", json.dumps({
            "baseline_source": calls[False], "scoped_source": calls[True],
            "baseline_catalog": catalog(baseline), "scoped_catalog": catalog(scoped),
            "changed_facets": mismatches,
        }, sort_keys=True))
        self.assertEqual(set(calls[False]["views"]) - set(calls[True]["views"]), {"tree"})
        self.assertEqual(calls[True]["views"], [kind for kind in calls[False]["views"] if kind != "tree"])
        self.assertEqual(calls[False]["relation_passes"], 2)
        self.assertEqual(calls[True]["relation_passes"], 1)
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0], hits[1])
        field_count = len(hits[0])
        self.assertEqual(
            calls[False]["defaults_fields_per_call"].count(field_count),
            calls[True]["defaults_fields_per_call"].count(field_count) + 1,
        )
        self.assertEqual(mismatches, [])
        self.assertEqual(
            [key for key in facets if typed(scoped.get(key)) != typed(compared.get(key))],
            [],
        )
        self.assertEqual(catalog(baseline), catalog(scoped))
        self.assertEqual(self._business_snapshot(), business_before)

    def test_installed_native_first_payment_chain(self):
        """Exercise the native path and the existing adapters on the same effective form."""
        from odoo.exceptions import AccessError
        from odoo.addons.smart_core.core.native_onchange_spec import (
            NativeOnchangeSpecError, build_native_onchange_spec, normalize_native_onchange_values,
        )

        action = self.env.ref("smart_construction_core.action_payment_request_user_payment_apply")
        self.assertEqual(action.res_model, "payment.request")
        action_form = next(view_id for view_id, kind in action.views if kind == "form")
        model = self.env["payment.request"].with_user(self.finance)
        scope = dict(model.env.context, default_type="pay", default_project_id=self.project.id)
        model = model.with_context(scope)
        spec, _, view_id = build_native_onchange_spec(
            model, view_id=action_form or None, include_view_id=True,
        )
        self.assertTrue(view_id)
        before = self._business_snapshot()
        fields = ("state", "type", "amount", "currency_id", "project_id",
                  "partner_id", "contract_id", "settlement_id", "outflow_line_ids")
        self.assertTrue(set(fields[:8]) <= spec.keys())

        tracked_defaults = []
        original = type(model).default_get

        def traced_default_get(records, names):
            tracked_defaults.append(tuple(names))
            return original(records, names)

        with patch.object(type(model), "default_get", traced_default_get):
            raw = model.onchange({}, [], deepcopy(spec))
        values = raw["value"]
        adapted = normalize_native_onchange_values(model, values)
        self.assertTrue(tracked_defaults and tracked_defaults[0])
        self.assertEqual(set(tracked_defaults[0]), set(spec))
        self.assertEqual(adapted["state"], "draft")
        self.assertEqual(adapted["type"], "pay")
        self.assertEqual(adapted["project_id"][0], self.project.id)
        self.assertIs(type(adapted["amount"]), float)
        self.assertEqual(adapted["amount"], 0.0)
        self.assertIs(adapted["contract_id"], False)

        legacy = UiContractV2Handler(model.env).execute_intent("api.onchange", payload={"params": {
            "model": model._name, "view_id": view_id, "values": {}, "changed_fields": [],
            "context": scope, "include_v2_patch": True,
        }})
        legacy = normalize_result_shape(legacy)
        self.assertTrue(legacy["ok"], legacy)
        self.assertEqual(legacy["data"]["patch"], {})

        # The shared adapter only accepts relation objects with the requested label.
        # Capture the ID-only shape independently of the full-form spec.
        thin_spec = deepcopy(spec)
        thin_spec["currency_id"] = {}
        thin = model.onchange({}, [], thin_spec)["value"]
        thin_currency = thin["currency_id"]
        thin_adapted = True
        try:
            normalize_native_onchange_values(model, thin)
        except NativeOnchangeSpecError:
            thin_adapted = False
        self.assertTrue(thin_currency)
        thin_id = thin_currency.get("id") if isinstance(thin_currency, dict) else thin_currency
        self.assertEqual(thin_id, adapted["currency_id"][0])
        hidden_spec = deepcopy(spec)
        hidden_spec["currency_id"] = {"fields": {}}
        hidden_values = model.onchange({}, [], hidden_spec)["value"]
        hidden_adapted = normalize_native_onchange_values(model, hidden_values)
        self.assertEqual(hidden_values["currency_id"], {"id": thin_id})
        self.assertEqual(hidden_adapted["currency_id"], thin_id)

        from_contract = model.with_context(default_contract_id=self.contract.id)
        forbidden_field = "contract_change_amount"
        self.assertNotIn(forbidden_field, spec)
        with self.assertRaises(AccessError):
            from_contract.default_get([forbidden_field])
        linked_raw = from_contract.onchange({}, [], deepcopy(spec))
        linked = normalize_native_onchange_values(from_contract, linked_raw["value"])
        self.assertEqual(linked["contract_id"][0], self.contract.id)
        self.assertEqual(linked["project_id"][0], self.project.id)
        self.assertEqual(linked["state"], "draft")
        business_domains = model.new({
            "type": linked["type"], "project_id": self.project.id, "contract_id": self.contract.id,
        })._onchange_type_set_contract_domain()["domain"]
        self.assertIn(("type", "=", "in"), business_domains["contract_id"])
        self.assertIn(("state", "=", "approve"), business_domains["settlement_id"])
        self.assertIn(("contract_id", "=", self.contract.id), business_domains["settlement_id"])

        # In this isolated adapter only the business-owned field is constrained.
        # Native defaults supply the new record's state. The persisted origin
        # supplies the edited record's state. Unrelated readonly facts can flow.
        unguarded = model.onchange({"state": "approved"}, [], deepcopy(spec))["value"]
        protected_seed = {"state": "approved"}
        protected_seed.pop("state")
        protected_create = model.onchange(protected_seed, [], deepcopy(spec))["value"]
        self.assertEqual(typed(protected_create), typed(values))

        existing = []
        for fixture in (self.payment, self.cancelled):
            payment = model.browse(fixture.id)
            payment.check_access_rule("read")
            origin_state = payment.state
            followup = {"amount": 125.0, "state": "approved"}
            followup["state"] = origin_state
            native_followup = payment.onchange(deepcopy(followup), ["amount"], deepcopy(spec))
            control = payment.onchange({"amount": 125.0}, ["amount"], deepcopy(spec))
            self.assertEqual(typed(native_followup), typed(control))
            existing.append(origin_state)
        self.assertEqual(self._business_snapshot(), before)

        def selected(row):
            return {name: row[name] for name in fields if name in row}

        _logger.info("NR08_NATIVE_FIRST=%s", json.dumps({
            "action": "smart_construction_core.action_payment_request_user_payment_apply",
            "view_id": view_id,
            "same_user_company_context": True,
            "field_spec_count": len(spec),
            "field_types": {name: model._fields[name].type for name in fields if name in spec},
            "native_default_get_calls": len(tracked_defaults),
            "raw_native": selected(values),
            "adapted": selected(adapted),
            "legacy_empty_patch_fields": sorted(legacy["data"]["patch"]),
            "thin_currency": thin_currency,
            "thin_adapter_accepts": thin_adapted,
            "id_only_native_currency": hidden_values["currency_id"],
            "id_only_adapted_currency": hidden_adapted["currency_id"],
            "contract_route_adapted": selected(linked),
            "contract_route_raw": selected(linked_raw["value"]),
            "contract_route_native_output_keys": sorted(linked_raw),
            "unrequested_restricted_field_absent": forbidden_field not in linked_raw["value"],
            "requested_restricted_field_rejected": True,
            "industry_domain_fields": {
                name: [clause[0] for clause in business_domains[name]]
                for name in ("contract_id", "settlement_id")
            },
            "unprotected_new_state": unguarded.get("state"),
            "protected_new_state": protected_create.get("state"),
            "protected_existing_states": existing,
            "followup_patch_equivalent": True,
            "native_output_keys": sorted(raw),
            "native_result_field_count": len(values),
            "native_warning_count": int(bool(raw.get("warning"))),
            "native_line_patch_count": len(raw.get("line_patches") or []),
            "persisted_business_changes": 0,
        }, ensure_ascii=False, sort_keys=True))

    def test_installed_payment_detail_native_cascade(self):
        from odoo.addons.smart_core.core.native_onchange_spec import (
            build_native_onchange_spec, normalize_native_onchange_values,
        )

        actor = self._actor(
            "payment_cascade", "smart_construction_core.group_sc_role_finance_user",
            "smart_construction_core.group_sc_cap_project_funding_read",
        )
        self.project.message_subscribe(partner_ids=actor.partner_id.ids)
        detail_rows = self.env["payment.request.line"].create([
            {"request_id": self.payment.id, "sequence": sequence, "legacy_line_id": key,
             "legacy_parent_id": "IR cascade payment", "source_document_no": key,
             "contract_id": self.contract.id, "amount": 100, "current_pay_amount": total}
            for sequence, key, total in ((10, "IR-L1", 20), (20, "IR-L2", 30))
        ])
        model = self.env["payment.request"].with_user(actor)
        payment = model.browse(self.payment.id)
        action = self.env.ref("smart_construction_core.action_payment_request_user_payment_apply")
        form_id = next(view_id for view_id, kind in action.views if kind == "form")
        spec, _, view_id = build_native_onchange_spec(
            model, view_id=form_id or None, include_view_id=True,
        )
        field = "outflow_line_ids"
        self.assertIn("current_pay_amount", spec[field]["fields"])
        before = self._business_snapshot()

        def detail_snapshot():
            self.env.flush_all()
            return detail_rows.read(["sequence", "current_pay_amount", "contract_id"])

        rows_before = detail_snapshot()
        persisted = payment.web_read({field: spec[field], "amount": {}})[0]
        self.assertEqual([row["id"] for row in persisted[field]], detail_rows.ids)
        self.assertEqual(persisted["amount"], 50)

        init_model = model.with_context(
            default_project_id=self.project.id, default_type="pay",
            default_outflow_line_ids=[
                Command.create({"sequence": sequence, "source_document_no": key,
                                "contract_id": self.contract.id, "amount": 100, "current_pay_amount": total})
                for sequence, key, total in ((10, "IR draft A", 20), (20, "IR draft B", 30))
            ],
        )
        init_native = init_model.onchange({}, [], deepcopy(spec))
        init_values = normalize_native_onchange_values(init_model, init_native["value"])
        self.assertEqual(init_values["amount"], 50)
        self.assertEqual([row[2]["current_pay_amount"] for row in init_values[field] if row[0] == 0], [20, 30])

        edit_commands = [Command.update(detail_rows[0].id, {"current_pay_amount": 35})]
        native_edit = payment.onchange({field: deepcopy(edit_commands)}, [field], deepcopy(spec))
        self.assertEqual(native_edit["value"]["amount"], 65)
        remove_commands = [Command.delete(row.id) for row in detail_rows]
        native_remove = payment.onchange({field: deepcopy(remove_commands)}, [field], deepcopy(spec))
        self.assertTrue(native_remove.get("warning"), native_remove)

        def roundtrip(commands):
            response = UiContractV2Handler(model.env).execute_intent("api.onchange", payload={"params": {
                "model": model._name, "view_id": view_id, "res_id": payment.id,
                "values": {field: commands}, "changed_fields": [field], "include_v2_patch": True,
            }})
            return normalize_result_shape(response)

        edit = roundtrip(edit_commands)
        remove = roundtrip(remove_commands)
        new_values = {"type": "pay", "project_id": self.project.id, "contract_id": self.contract.id,
                      "amount": 30, "currency_id": model.env.company.currency_id.id,
                      field: [Command.set([])], "amount_uses_details": True, "detail_amount_total": 30}
        raw_clear = model.onchange(deepcopy(new_values), [field], deepcopy(spec))["value"]
        cleared = normalize_result_shape(UiContractV2Handler(model.env).execute_intent(
            "api.onchange", payload={"params": {
                "model": model._name, "view_id": view_id, "values": new_values | {"state": "approved"},
                "context": {"active_action_id": action.id, "default_type": "pay"},
                "changed_fields": [field], "include_v2_patch": True,
            }},
        ))
        self.assertTrue(cleared["ok"], cleared.get("error"))
        self.assertEqual(cleared["data"]["applied_fields"], [field])
        patch = cleared["data"]["patch"]
        self.assertIs(patch["amount_uses_details"], False)
        self.assertEqual(patch["detail_amount_total"], 0.0)
        for name in ("amount_uses_details", "detail_amount_total"):
            self.assertEqual(patch[name], raw_clear[name])
        self.assertNotIn("amount", patch)
        self.assertNotEqual(patch.get("state"), "approved")
        self.assertEqual(self._business_snapshot(), before)
        self.assertEqual(detail_snapshot(), rows_before)
        _logger.info("NR08_PAYMENT_CASCADE=%s", json.dumps({
            "view_id": view_id,
            "detail_fields": {
                name: model.env["payment.request.line"]._fields[name].type
                for name in spec[field]["fields"]
            },
            "initial_rows": persisted[field],
            "initial_amount": persisted["amount"],
            "draft_init_raw_commands": init_native["value"][field],
            "draft_init_commands": init_values[field],
            "draft_init_amount": init_values["amount"],
            "edit_commands": edit_commands,
            "native_edit": native_edit,
            "edit_v2": edit,
            "remove_commands": remove_commands,
            "native_remove": native_remove,
            "remove_v2": remove,
            "persisted_business_changes": 0,
        }, ensure_ascii=False, sort_keys=True))
        self.assertTrue(edit["ok"], edit.get("error"))
        self.assertTrue(remove["ok"], remove.get("error"))
        self.assertEqual(edit["data"]["patch"]["amount"], native_edit["value"]["amount"])
        self.assertEqual(remove["data"]["warnings"][0]["message"], native_remove["warning"]["message"])
        self.assertEqual(remove["data"]["warnings"][0]["type"], native_remove["warning"]["type"])

        # The next request reloads the Action's original defaults. It must
        # evaluate modifiers against the admitted empty native rows instead.
        action_context = literal_eval(action.context or "{}")
        action_context["default_outflow_line_ids"] = init_model.env.context["default_outflow_line_ids"]
        action.context = repr(action_context)
        context = {
            **action_context, "active_action_id": action.id,
            "active_menu_id": self.env.ref("smart_construction_core.menu_sc_user_payment_apply").id,
            "allowed_company_ids": [self.contract.company_id.id],
            "default_project_id": self.project.id, "default_contract_id": self.contract.id,
        }
        draft_model = model.with_context(**context)
        handler = ApiOnchangeHandler(draft_model.env, context=context)
        params = {
            "model": model._name, "view_id": view_id, "context": context,
            "changed_fields": ["amount"], "include_v2_patch": True,
        }
        form, _, _ = handler._read_onchange_authorization(draft_model, params, view_id)
        self.assertIs(form["dataContract"]["mainData"]["amount_uses_details"], True)
        followup_values = {**new_values, **patch, "amount": 31}

        def edit_amount(values):
            return normalize_result_shape(handler.run(payload={"params": {**params, "values": values}}))

        accepted = edit_amount(followup_values)
        self.assertTrue(accepted["ok"], accepted.get("error"))
        self.assertEqual(accepted["data"]["applied_fields"], ["amount"])
        self.assertIn("amount_uppercase", accepted["data"]["patch"])

        forged = edit_amount({**followup_values, field: init_model.env.context["default_outflow_line_ids"]})
        self.assertTrue(forged["ok"], forged.get("error"))
        self.assertEqual(forged["data"]["applied_fields"], [])

        from odoo.addons.smart_core.handlers.api_data import ApiDataHandler

        saved = normalize_result_shape(ApiDataHandler(model.env).run(
            payload={"params": {
                "op": "create", "model": model._name, "vals": {
                    "type": "pay", "project_id": self.project.id, "contract_id": self.contract.id,
                    "partner_id": self.partner.id, "currency_id": self.contract.currency_id.id,
                    "amount": 31, field: [Command.set([])],
                },
            }},
        ))
        self.assertTrue(saved["ok"], saved.get("error"))
        saved_record = model.browse(saved["data"]["id"])
        self.assertEqual(saved_record.amount, 31)
        self.assertFalse(saved_record[field])

    def test_installed_relation_business_domain_matches_native_onchange(self):
        from odoo.addons.smart_core.core.native_relation_context import (
            NativeRelationContextError, NativeRelationDraftContextRequired,
            resolve_relation_business_domain,
        )
        from odoo.addons.smart_core.core.project_context import record_in_business_scope

        parent = self.env["payment.request"].with_user(self.finance)
        for direction in ("pay", "receive"):
            draft = {"type": direction, "project_id": self.project.id, "contract_id": False}
            native = parent.new(draft)._onchange_type_set_contract_domain()["domain"]
            for name in ("contract_id", "settlement_id"):
                subset = {key: draft[key] for key in parent._relation_query_dependencies(name)}
                actual = resolve_relation_business_domain(
                    parent, name, subset, subset.keys(), {}, parent.env.context, record_in_business_scope,
                )
                self.assertEqual(actual, native[name], (direction, name))
        with self.assertRaises(NativeRelationDraftContextRequired):
            resolve_relation_business_domain(
                parent, "contract_id", {"type": "receive"}, set(), {}, parent.env.context, record_in_business_scope,
            )
        with self.assertRaises(NativeRelationContextError):
            resolve_relation_business_domain(
                parent, "settlement_id", {"contract_id": True}, {"contract_id"}, {},
                parent.env.context, record_in_business_scope,
            )

    def test_installed_intent_registry_and_actor_catalog(self):
        actor = self.env["payment.request"].with_user(self.finance).env
        registry = handlers_for_env(actor)
        installed = {
            name: {"canonical": handler.INTENT_TYPE, "handler": f"{handler.__module__}.{handler.__name__}",
                   "policies": handler.EXECUTION_POLICIES, "family": handler.EXECUTION_FAMILY}
            for name, handler in registry.items()
        }
        actors = {"finance": self.finance, "finance_manager": self.finance_manager, "project_manager": self.manager}
        catalogs = {}
        for role, user in actors.items():
            scope = self.env["payment.request"].with_user(user).env
            catalogs[role] = {
                "visible": IntentSurfaceBuilder().collect_catalog(scope, user),
                "not_visible": {
                    name: {"enabled": getattr(handler, "IS_ENABLED", True),
                           **handler_group_decision(scope, user, handler)}
                    for name, handler in registry.items()
                    if name == handler.INTENT_TYPE
                    and (not getattr(handler, "IS_ENABLED", True)
                         or not handler_group_decision(scope, user, handler)["allowed"])
                },
                "company_ids": scope.companies.ids,
            }
        probes = {
            "api.data": [{"op": op} for op in ("read", "list", "default_get", "create", "write", "relation_quick_create")],
            "file.download": [{"id": 1}, {"name": "reference"}, {}],
            "ui.business_config.change_set.open": [{"resume_only": True}, {"resume_only": True, "fresh": True}],
            "ui.menu_config.versions": [{}, {"allow_bootstrap": True}],
            "api.onchange": [{"include_v2_patch": True}, {"include_v2_patch": False}],
        }
        strategies = {intent: [
            {"input": params, "selected_policy": policy_for_handler(registry[intent], params)}
            for params in variants
        ] for intent, variants in probes.items() if intent in registry}
        self.assertTrue(installed and all(row["visible"] for row in catalogs.values()))
        self.assertIn("api.onchange", strategies)
        _logger.info("IR01_REGISTRY=%s", json.dumps({
            "database": actor.cr.dbname, "extensions": resolve_extension_modules(actor),
            "configured_extensions": self.env["ir.config_parameter"].sudo().get_param("sc.core.extension_modules", ""),
            "installed_modules": self.env["ir.module.module"].sudo().search([("state", "=", "installed")]).mapped("name"),
            "registry": installed, "actors": catalogs, "policies": strategies,
        }, ensure_ascii=False, sort_keys=True))
