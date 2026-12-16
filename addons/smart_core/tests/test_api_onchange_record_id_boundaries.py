# -*- coding: utf-8 -*-
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class _BaseIntentHandler:
    def __init__(self, env=None, params=None, payload=None, context=None):
        self.env = env
        self.params = params or {}
        self.payload = payload or {}
        self.context = context or {}


class _Model:
    _fields = {}

    def with_context(self, context):
        return self

    def check_access_rights(self, mode):
        return True

    def check_field_access_rights(self, mode, names):
        return names

    def get_view(self, view_id=None, view_type="form"):
        return {"arch": "<form>" + "".join('<field name="%s"/>' % name for name in self._fields) + "</form>"}


class _Field:
    def __init__(self, field_type="", comodel_name="", **attrs):
        self.type = field_type
        self.comodel_name = comodel_name
        for name, value in attrs.items():
            setattr(self, name, value)


class _OnchangeModel(_Model):
    _fields = {"line_ids": _Field("one2many", "x.line")}
    _onchange_methods = {"line_ids": True}

    def onchange(self, values, changed_fields, field_onchange):
        return {
            "line_patches": [
                {
                    "field": "line_ids",
                    "row_id": 0,
                    "row_key": "draft-a",
                    "row_state": "create",
                    "patch": {"name": "A"},
                }
            ]
        }


class _LineModel(_Model):
    _fields = {"name": _Field("char")}


def _manual_menu_onchange(record):
    return {"value": {"original_label": "基础设置", "preview_summary": "保存后刷新页面生效"}}


class _ManualOnchangeModel(_Model):
    _fields = {"menu_id": _Field("many2one", "ir.ui.menu"), "original_label": _Field("char"), "preview_summary": _Field("char")}
    _onchange_methods = {"menu_id": [_manual_menu_onchange]}

    def onchange(self, values, changed_fields, field_onchange):
        return {"value": {"original_label": "基础设置", "preview_summary": "保存后刷新页面生效"}}

    def new(self, values):
        return types.SimpleNamespace(**(values or {}))


class _Env(dict):
    pass


class _FakeOdooFieldType:
    @staticmethod
    def to_string(value):
        return str(value)


def _install_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    exc_mod = _install_module(
        "odoo.exceptions",
        AccessError=type("AccessError", (Exception,), {}),
        MissingError=type("MissingError", (Exception,), {}),
        UserError=type("UserError", (Exception,), {}),
    )
    fields_mod = types.SimpleNamespace(Date=_FakeOdooFieldType, Datetime=_FakeOdooFieldType)
    _install_module("odoo", exceptions=exc_mod, fields=fields_mod)

    addons_mod = _install_module("odoo.addons")
    smart_core_mod = _install_module("odoo.addons.smart_core")
    handlers_mod = _install_module("odoo.addons.smart_core.handlers")
    core_mod = _install_module("odoo.addons.smart_core.core")
    utils_mod = _install_module("odoo.addons.smart_core.utils")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]

    _install_module("odoo.addons.smart_core.core.base_handler", BaseIntentHandler=_BaseIntentHandler)
    _install_module(
        "odoo.addons.smart_core.core.project_context",
        record_scope_denied_response=lambda meta, message="": {"ok": False, "meta": meta, "message": message},
        project_scope_denied_response=lambda meta: {"ok": False, "meta": meta},
        record_in_business_scope=lambda model, record_id, params=None, context=None: (True, {"applied": False}),
        record_in_project_scope=lambda model, record_id, project_id: (True, {"applied": False}),
        selected_record_context_id_from_context=lambda params, context: None,
        selected_project_id_from_context=lambda params, context: None,
    )
    _install_module(
        "odoo.addons.smart_core.core.unified_page_contract_v2_assembler",
        assemble_unified_page_patch_v2=lambda data, action_id, request_id: {"meta": {"contractVersion": "2.0"}},
    )
    _install_module(
        "odoo.addons.smart_core.core.unified_page_contract_lite_preview",
        with_lite_preview_if_requested=lambda response, params, key: response,
    )
    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "utils" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.api_onchange"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "api_onchange.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestApiOnchangeRecordIdBoundaries(unittest.TestCase):
    def test_create_initialization_requires_exact_server_pilot_scene(self):
        from odoo.addons.smart_core.handlers import create_initialization as initialization

        with patch.dict(initialization.os.environ, {}, clear=True):
            self.assertFalse(initialization.create_initialization_scene_allowed("entry.example"))
            self.assertFalse(initialization.create_initialization_scene_allowed(""))
        with patch.dict(initialization.os.environ, {"SC_CREATE_INITIALIZATION_SCENE": "entry.example"}):
            self.assertTrue(initialization.create_initialization_scene_allowed("entry.example"))
            self.assertFalse(initialization.create_initialization_scene_allowed("entry.example.child"))

    def test_create_initialization_reads_defaults_via_existing_intent(self):
        _load_handler()
        from odoo.addons.smart_core.handlers import create_initialization as initialization

        AccessError = initialization.AccessError

        form = {"pageInfo": {"model": "example.model"}}
        actor = types.SimpleNamespace(context={"allowed_company_ids": [2]})
        parent = types.SimpleNamespace(execute_intent=Mock(return_value=(
            {"record": {"count": 0}}, {"fields": ["count"]},
        )))
        params = {
            "model": "example.model", "op": "default_get", "fields": ["count"],
            "context": {"default_count": 0},
        }

        def derive(_actor, _form, _source, _scene_params, *, read_defaults):
            with self.assertRaises(AccessError):
                read_defaults({**params, "model": "different.model"})
            with self.assertRaises(AccessError):
                read_defaults({**params, "op": "read"})
            result = read_defaults(params)
            return {"values": result["record"], "onchange_params": {}}

        with patch.object(initialization, "complete_create_initialization", return_value={"status": "complete"}) as finish:
            self.assertEqual(initialization.initialize_created_form(parent, actor, form, {}, {}, derive),
                             {"status": "complete"})
        parent.execute_intent.assert_called_once_with("api.data", payload={"params": params}, context=actor.context)
        finish.assert_called_once_with(parent, actor, form, {}, {"count": 0}, {})

    def test_create_initialization_rejects_empty_or_denied_defaults(self):
        from odoo.addons.smart_core.handlers import create_initialization as initialization

        form = {"pageInfo": {"model": "example.model"}}
        actor = types.SimpleNamespace(context={"allowed_company_ids": [2]})
        params = {"model": "example.model", "op": "default_get", "fields": ["count"]}

        def derive(_actor, _form, _source, _scene_params, *, read_defaults):
            return read_defaults(params)

        for result in ({"ok": True, "code": 304, "data": None}, {"ok": False, "code": 403}):
            with self.subTest(result=result), self.assertRaises(initialization.AccessError):
                parent = types.SimpleNamespace(execute_intent=Mock(return_value=result))
                initialization.initialize_created_form(parent, actor, form, {}, {}, derive)

    def test_create_initialization_captures_normalized_onchange_context(self):
        from contextlib import nullcontext

        from odoo.addons.smart_core.handlers.create_initialization import complete_create_initialization

        scope = {
            "scene_key": "entry.example", "action_id": 22, "menu_id": 15,
            "model": "example.model", "view_id": 31,
        }
        form = {
            "pageInfo": {"viewType": "form", "model": "example.model"},
            "dataContract": {"dataMeta": {"sourceContext": {"formViewId": 31}}},
            "sceneEnvelope": {
                "admission": {"mode": "scene"}, "identity": {"key": "entry.example"},
                "nativeTarget": {"actionId": 22, "menuId": 15},
            },
        }
        raw_context = {"active_action_id": 22, "active_menu_id": 15, "default_amount": 0}
        cursor = types.SimpleNamespace(savepoint=nullcontext)

        class Record:
            _name = "example.model"

            def __init__(self, env):
                self.env = env

            def __bool__(self):
                return False

            def with_context(self, context):
                return Record(Actor(dict(context)))

        class Actor:
            cr = cursor
            uid = 11
            su = False
            company = types.SimpleNamespace(id=2)
            companies = types.SimpleNamespace(ids=[2])

            def __init__(self, context):
                self.context = context

            def __getitem__(self, model):
                return Record(self)

        class Contract:
            def __init__(self, env):
                self.env = env

            def _capture_onchange_authorization(self, page, source):
                self._onchange_authorization_result = (page, source, {"amount"})

        test = self

        class Onchange:
            INTENT_TYPE = "api.onchange"
            _collect_params = test.module.ApiOnchangeHandler._collect_params
            _request_context = test.module.ApiOnchangeHandler._request_context

            def __init__(self, env, request):
                self.env = env
                self.context = dict(env.context)
                self.params = {}

            def run(self, payload):
                self.params = payload["params"]
                context = self._request_context(self._collect_params(payload))
                test.assertEqual(context["lang"], "zh_CN")
                test.assertEqual(context["default_amount"], 0)
                granted = self._create_initialization_authority.take(
                    self.env["example.model"].with_context(context), {**scope, "context": context},
                )
                test.assertIs(granted[0], form)
                return {"ok": True, "unified_page_patch_v2": {"statusPatch": {"widgetStatus": []}}}

        permission = types.SimpleNamespace(check_intent_target_permission=Mock())
        credentials = types.SimpleNamespace(assert_principal_scope=Mock())
        replacements = {
            "odoo.addons.smart_core.security.intent_permission": permission,
            "odoo.addons.smart_core.security.credential_service": credentials,
            "odoo.addons.smart_core.handlers.ui_contract_v2": types.SimpleNamespace(UiContractV2Handler=Contract),
        }
        actor = Actor({"allowed_company_ids": [2], "lang": "zh_CN"})
        onchange_params = {
            "model": "example.model", "view_id": 31, "context": raw_context,
            "values": {"amount": 0}, "changed_fields": ["amount"],
        }
        with patch.dict(sys.modules, replacements), patch.object(self.module, "ApiOnchangeHandler", Onchange):
            outcome = complete_create_initialization(
                types.SimpleNamespace(request=None), actor, form, {}, {"amount": 0}, onchange_params,
            )
        self.assertEqual(outcome["status"], "complete")
        self.assertEqual(outcome["changedFields"], ["amount"])

    def test_create_initialization_authority_is_exact_and_single_use(self):
        _load_handler()
        from odoo.addons.smart_core.handlers.create_initialization import AccessError, _CreateFormAuthority

        context = {"allowed_company_ids": [2, 3, 4], "lang": "zh_CN", "default_project_id": 72}
        actor = types.SimpleNamespace(
            cr=object(), uid=11, su=False, context=context,
            company=types.SimpleNamespace(id=2), companies=types.SimpleNamespace(ids=[2, 3, 4]),
        )
        form = {
            "pageInfo": {"model": "example.model"},
            "dataContract": {"dataMeta": {"sourceContext": {"formViewId": 31}}},
            "sceneEnvelope": {"identity": {"key": "entry.example"}, "nativeTarget": {"actionId": 22, "menuId": 15}},
        }
        identity = {
            "scene_key": "entry.example", "action_id": 22, "menu_id": 15,
            "model": "example.model", "view_id": 31, "context": context,
        }

        class Unsaved:
            _name = "example.model"
            env = actor

            def __bool__(self):
                return False

        result = (form, {}, {"amount"})
        scope = _CreateFormAuthority(actor, form, result, context)
        for key, value in identity.items():
            with self.subTest(key=key), self.assertRaises(AccessError):
                scope.take(Unsaved(), {**identity, key: str(value) + "-different"})
        other_company = types.SimpleNamespace(**{**vars(actor), "company": types.SimpleNamespace(id=3)})
        record = Unsaved()
        record.env = other_company
        with self.assertRaises(AccessError):
            scope.take(record, identity)
        changed_scopes = (
            {"companies": types.SimpleNamespace(ids=[2, 4, 3])},
            {"context": {**context, "default_project_id": 73}},
            {"context": {**context, "lang": "en_US"}},
        )
        for change in changed_scopes:
            with self.subTest(change=change), self.assertRaises(AccessError):
                record.env = types.SimpleNamespace(**{**vars(actor), **change})
                scope.take(record, identity)
        self.assertIs(scope.take(Unsaved(), identity), result)
        with self.assertRaises(AccessError):
            scope.take(Unsaved(), identity)

    def setUp(self):
        self.module = _load_handler()

    def test_invalid_record_id_returns_bad_request(self):
        handler = self.module.ApiOnchangeHandler(env=_Env({"x.model": _Model()}), params={"model": "x.model", "id": "bad"})

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "id invalid")

    def test_missing_record_id_still_allows_new_record_onchange(self):
        handler = self.module.ApiOnchangeHandler(env=_Env({"x.model": _Model()}), params={"model": "x.model"})

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["applied_fields"], [])

    def test_string_false_include_v2_patch_does_not_generate_v2_patch(self):
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": _Model()}),
            params={"model": "x.model", "include_v2_patch": "false"},
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertNotIn("unified_page_patch_v2", result)

    def test_authorized_onchange_preserves_native_relation_origins_and_defaults(self):
        from unittest.mock import call

        projection = types.ModuleType("odoo.addons.smart_core.handlers.ui_contract_v2_projection")
        projection.project_onchange_widget_status = lambda *args: ({}, {"name"})

        for persisted in (False, True):
            with self.subTest(persisted=persisted):
                model = _Model()
                model._fields = {"name": _Field("char"), "line_ids": _Field("one2many", "x.line")}
                model.get_view = lambda **kwargs: {"arch": """
                    <form><field name="name"/>
                        <field name="line_ids" readonly="name != 'Unlocked'">
                            <tree><field name="name"/></tree>
                        </field>
                    </form>
                """}
                model.browse = lambda *args: model
                model.exists = lambda: model
                model.check_access_rule = lambda *args: None
                model.env = _Env({"x.line": _LineModel()})
                model.default_get = Mock(return_value={"line_ids": [[6, 0, [37]]]})

                def onchange(values, names, spec):
                    self.assertEqual(names, ["name"])
                    self.assertEqual(values, {"name": "updated"} if persisted else {
                        "name": "updated", "line_ids": [[6, 0, [37]]],
                    })
                    return {}

                model.onchange = onchange
                handler = self.module.ApiOnchangeHandler(env=_Env({"x.model": model}), params={
                    "model": "x.model", "view_id": 17, "res_id": 42 if persisted else 0,
                    "values": {"name": "updated", "line_ids": [[6, 0, [91]]]},
                    "changed_fields": ["name"], "include_v2_patch": True,
                })
                with patch.dict(sys.modules, {projection.__name__: projection}), patch.object(
                    handler, "_read_onchange_authorization", return_value=(
                        {"dataContract": {"mainData": {"line_ids": [37]}}}, {}, {"name"},
                    ),
                ), patch.object(self.module, "record_in_business_scope", return_value=(True, {})):
                    result = handler.handle()
                self.assertTrue(result["ok"], result)
                self.assertEqual(model.default_get.mock_calls, [] if persisted else [call(["line_ids"])])

    def test_invalid_native_line_identity_rejects_the_whole_response(self):
        model = _OnchangeModel()
        model.env = _Env({"x.line": _LineModel()})
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": model, **model.env}),
            params={"model": "x.model", "changed_fields": ["line_ids"], "values": {"line_ids": []},
                    "include_v2_patch": True},
        )
        row = {"field": "line_ids", "row_id": 0, "row_key": "draft-a", "row_state": "create",
               "patch": {"name": "A"}}
        invalid_patches = [
            {"row_id": "bad"}, {"row_id": True}, {"row_id": 9007199254740992},
            {"row_key": ""}, {"row_key": " "}, {"row_key": 42}, {"row_id": 9},
            {"row_state": None}, {"row_state": "delete"}, {"field": "other_ids"},
        ]
        invalid_batches = [[{**row, **changes}] for changes in invalid_patches]
        invalid_batches.append([row, {**row, "patch": {"name": "B"}}])
        for rows in invalid_batches:
            with self.subTest(rows=rows), \
                    patch.object(model, "onchange", return_value={"value": {"line_ids": []}, "line_patches": rows}), \
                    patch.object(self.module, "assemble_unified_page_patch_v2") as assemble:
                result = handler.handle()
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["error"]["reason_code"], "ONCHANGE_RESPONSE_INVALID")
                self.assertNotIn("data", result)
                assemble.assert_not_called()

    def test_native_virtual_keys_survive_replay_and_v2_projection_input(self):
        model = _OnchangeModel()
        line = _LineModel()
        model._fields = {
            "line_ids": _Field("one2many", "x.line"),
            "other_ids": _Field("one2many", "x.line"),
        }
        model.env = _Env({"x.line": line})
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": model, "x.line": line}),
            params={"model": "x.model", "changed_fields": ["line_ids"], "values": {"line_ids": []},
                    "include_v2_patch": True},
        )
        row = {"field": "line_ids", "row_id": 0, "row_key": "draft-a", "row_state": "create",
               "patch": {"name": "A"}}
        rows = [row, {**row, "row_key": "draft-b"}, {**row, "field": "other_ids"}]
        with patch.object(model, "onchange", return_value={"line_patches": rows}), \
                patch.object(self.module, "assemble_unified_page_patch_v2",
                             return_value={"meta": {"contractVersion": "2.0"}}) as assemble:
            first = handler.handle()
            second = handler.handle()
        self.assertTrue(first["ok"], first)
        self.assertEqual(first, second)
        normalized = first["data"]["line_patches"]
        self.assertEqual([(item["field"], item["row_key"]) for item in normalized],
                         [("line_ids", "draft-a"), ("line_ids", "draft-b"), ("other_ids", "draft-a")])
        self.assertEqual(normalized, assemble.call_args.args[0]["line_patches"])
        self.assertTrue(all(item["command_hint"] == [0] for item in normalized))

    def test_line_patch_relation_values_normalize_to_public_wire(self):
        model = _OnchangeModel()
        child = _LineModel()
        child._fields = {"partner_id": _Field("many2one", "res.partner")}
        model._fields = {"line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": model, "x.line": child}),
            params={"model": "x.model", "changed_fields": ["line_ids"], "values": {"line_ids": []}},
        )

        with patch.object(model, "onchange", return_value={
            "line_patches": [
                {"field": "line_ids", "row_id": 9, "patch": {"partner_id": {"id": 9, "display_name": "Native partner"}}},
            ],
        }):
            result = handler.handle()

        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["line_patches"][0]["patch"], {"partner_id": [9, "Native partner"]})

    def test_line_patch_invalid_relation_value_rejected(self):
        model = _OnchangeModel()
        child = _LineModel()
        child._fields = {"partner_id": _Field("many2one", "res.partner")}
        model._fields = {"line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": model, "x.line": child}),
            params={"model": "x.model", "changed_fields": ["line_ids"], "values": {"line_ids": []}},
        )

        with patch.object(model, "onchange", return_value={
            "line_patches": [
                {"field": "line_ids", "row_id": 9, "patch": {"partner_id": {"id": True}}},
            ],
        }):
            result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["reason_code"], "ONCHANGE_RESPONSE_INVALID")

    def test_native_result_preserved_without_manual_reexecution(self):
        env = _Env({"x.manual": _ManualOnchangeModel()})
        handler = self.module.ApiOnchangeHandler(
            env=env,
            params={"model": "x.manual", "values": {"menu_id": 1}, "changed_fields": ["menu_id"]},
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["patch"]["original_label"], "基础设置")
        self.assertEqual(result["data"]["patch"]["preview_summary"], "保存后刷新页面生效")

    def test_native_failures_never_enter_manual_supplement(self):
        for failure, code, reason in (
            (self.module.AccessError("private access detail"), 403, "ONCHANGE_ACCESS_DENIED"),
            (self.module.UserError("Invalid business value"), 400, "ONCHANGE_VALIDATION_FAILED"),
            (RuntimeError("private internal detail"), 500, "ONCHANGE_EXECUTION_FAILED"),
        ):
            with self.subTest(reason=reason):
                model = _ManualOnchangeModel()
                handler = self.module.ApiOnchangeHandler(env=_Env({"x.manual": model}), params={
                    "model": "x.manual", "values": {"menu_id": 1}, "changed_fields": ["menu_id"],
                    "include_v2_patch": True,
                })
                with patch.object(model, "onchange", side_effect=failure), patch.object(model, "new") as manual:
                    result = handler.handle()
                manual.assert_not_called()
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], code)
                self.assertEqual(result["error"]["reason_code"], reason)
                self.assertNotIn("private", result["error"]["message"])
                self.assertNotIn("data", result)
                self.assertNotIn("unified_page_patch_v2", result)
                if code == 400:
                    self.assertEqual(result["error"]["message"], "Invalid business value")

    def test_invalid_native_response_is_not_empty_success(self):
        for raw in (None, [], "invalid", {"value": []}, {"domain": "bad"},
                    {"modifiers_patch": []}, {"line_patches": {}}, {"line_patches": [1]},
                    {"warning": "bad"}, {"warning": [1]}):
            model = _ManualOnchangeModel()
            handler = self.module.ApiOnchangeHandler(env=_Env({"x.manual": model}), params={
                "model": "x.manual", "values": {"menu_id": 1}, "changed_fields": ["menu_id"],
            })
            with patch.object(model, "onchange", return_value=raw), patch.object(model, "new") as manual:
                result = handler.handle()
            manual.assert_not_called()
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["reason_code"], "ONCHANGE_RESPONSE_INVALID")

    def test_view_spec_keeps_hidden_fields_and_separates_child_scope(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})
        child._fields = {"name": _Field("char"), "hidden": _Field("char")}
        arch = '<form><field name="menu_id"/><field name="original_label" invisible="1"/><field name="line_ids"><tree><field name="name"/></tree></field><field name="line_ids"><form><field name="hidden" invisible="1"/></form></field></form>'
        with patch.object(model, "get_view", return_value={"arch": arch}) as get_view:
            spec = self.module.build_native_onchange_spec(model, view_id=17)
        get_view.assert_called_once_with(view_id=17, view_type="form")
        self.assertEqual(spec, {"menu_id": {"fields": {"display_name": {}}}, "original_label": {},
                                "line_ids": {"fields": {"name": {}, "hidden": {}}}})
        with patch.object(model, "get_view", return_value={"arch": arch}), patch.object(child, "check_field_access_rights", side_effect=self.module.AccessError("denied")):
            with self.assertRaises(self.module.AccessError):
                self.module.build_native_onchange_spec(model)

    def test_implicit_relation_subview_resolves_comodel_default_form(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        child._fields = {"name": _Field("char"), "partner_id": _Field("many2one", "res.partner")}
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})

        with patch.object(child, "get_view", wraps=child.get_view) as get_view:
            spec = self.module.build_native_onchange_spec(model)

        get_view.assert_called_once_with(view_type="form")
        self.assertEqual(
            spec,
            {
                "menu_id": {"fields": {"display_name": {}}},
                "original_label": {},
                "preview_summary": {},
                "line_ids": {
                    "fields": {
                        "name": {},
                        "partner_id": {"fields": {"display_name": {}}},
                    },
                },
            },
        )

    def test_explicit_subview_skips_implicit_resolution(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        child._fields = {"name": _Field("char"), "hidden": _Field("char")}
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})
        arch = '<form><field name="menu_id"/><field name="line_ids"><tree><field name="name"/></tree></field></form>'

        with patch.object(model, "get_view", return_value={"arch": arch}), patch.object(
            child, "get_view", side_effect=AssertionError("implicit subview must not resolve")
        ) as implicit:
            spec = self.module.build_native_onchange_spec(model)

        implicit.assert_not_called()
        self.assertEqual(spec["line_ids"], {"fields": {"name": {}}})

    def test_implicit_self_referential_subview_does_not_recurse(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        child._fields = {"name": _Field("char"), "child_ids": _Field("one2many", "x.line")}
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})

        with patch.object(child, "get_view", wraps=child.get_view) as get_view:
            spec = self.module.build_native_onchange_spec(model)

        self.assertEqual(get_view.call_count, 1)
        self.assertEqual(spec["line_ids"], {"fields": {"name": {}, "child_ids": {}}})

    def test_implicit_subview_unknown_field_raises(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        child._fields = {"name": _Field("char")}
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})

        with patch.object(child, "get_view", return_value={"arch": '<form><field name="ghost"/></form>'}):
            with self.assertRaises(self.module.NativeOnchangeSpecError):
                self.module.build_native_onchange_spec(model)

    def test_implicit_subview_read_denied_raises(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        child._fields = {"name": _Field("char")}
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        model.env = _Env({"x.line": child})

        with patch.object(child, "check_access_rights", side_effect=self.module.AccessError("denied")):
            with self.assertRaises(self.module.AccessError):
                self.module.build_native_onchange_spec(model)

    def test_changed_field_requires_view_declaration_and_value(self):
        model = _ManualOnchangeModel()
        for values, arch in (({}, '<form><field name="menu_id"/></form>'),
                             ({"menu_id": 1}, '<form><field name="original_label"/></form>')):
            handler = self.module.ApiOnchangeHandler(env=_Env({"x.manual": model}), params={
                "model": "x.manual", "values": values, "changed_fields": ["menu_id"],
            })
            with patch.object(model, "get_view", return_value={"arch": arch}), patch.object(model, "onchange") as native:
                result = handler.handle()
            native.assert_not_called()
            self.assertEqual(result["error"]["reason_code"], "ONCHANGE_SPEC_INVALID")

    def _child_initialization_case(self):
        parent = _OnchangeModel()
        parent._name = 'x.model'
        child = _LineModel()
        child._fields = {**child._fields, 'parent_id': _Field('many2one', 'x.model')}
        parent._fields = {'line_ids': _Field('one2many', 'x.line')}
        parent._fields['line_ids'].inverse_name = 'parent_id'
        parent.env = _Env({'x.line': child})
        params = {'model': 'x.model', 'values': {}, 'changed_fields': [],
                  'child_initialization': {'field': 'line_ids', 'fields': ['name'], 'values': {'name': ''}}}
        return parent, child, params

    def test_child_initialization_uses_server_inverse_and_empty_changed_fields(self):
        parent, child, params = self._child_initialization_case()
        with patch.object(child, 'onchange', create=True, return_value={'value': {'name': 'Native'}}) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
        self.assertTrue(result['ok'], result)
        native.assert_called_once_with({'name': '', 'parent_id': {}}, [], {'name': {}})
        self.assertEqual(result['data']['patch'], {'name': 'Native'})

    def test_child_initialization_resolves_selected_native_context_and_defaults(self):
        parent, child, params = self._child_initialization_case()
        parent.env.context = {"allowed_company_ids": [1]}
        parent.env.uid = 5
        parent._fields["contract_id"] = _Field("many2one", "construction.contract")
        params["values"] = {"contract_id": [34, "Contract"]}
        params["child_initialization"].update(locator="/form[1]/field[2]", values={})
        arch = """<form><field name="contract_id"/>
            <field name="line_ids" context="{'default_contract_id': contract_id}"/>
            <field name="line_ids" context="{'default_contract_id': context.get('active_id')}"/></form>"""
        with patch.object(parent, "get_view", return_value={"arch": arch}), \
                patch.object(child, "with_context", return_value=child) as with_context, \
                patch.object(child, "default_get", create=True, return_value={"name": "Native default"}) as defaults, \
                patch.object(child, "onchange", create=True, return_value={"value": {"name": "Native default"}}) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({"x.model": parent}), params=params).handle()
        self.assertTrue(result["ok"], result)
        with_context.assert_called_once_with(default_contract_id=34)
        defaults.assert_called_once_with(["name"])
        self.assertEqual(native.call_args.args[0]["name"], "Native default")

    def test_new_parent_requires_explicit_draft_dependencies(self):
        from xml.etree import ElementTree
        from odoo.addons.smart_core.core import native_relation_context

        parent, child, params = self._child_initialization_case()
        parent.env.context = {}
        parent.env.uid = 5
        parent._fields["contract_id"] = _Field("many2one", "construction.contract")
        arch = """<form><field name="contract_id"/>
            <field name="line_ids" context="{'default_contract_id': contract_id}"/></form>"""
        reference = {"model": "x.model", "record_id": 0, "view_id": 7,
                     "field": "line_ids", "locator": "/form[1]/field[2]"}
        env = _Env({"x.model": parent})
        with patch.object(native_relation_context, "load_relation_view", return_value=ElementTree.fromstring(arch)):
            with self.assertRaises(native_relation_context.NativeRelationDraftContextRequired):
                native_relation_context.resolve_candidate_query(env, reference, "x.line", {}, {}, None, [])

        with patch.object(parent, "get_view", return_value={"arch": arch}), \
                patch.object(child, "onchange", create=True) as native:
            result = self.module.ApiOnchangeHandler(env=env, params=params).handle()
            self.assertEqual(result["error"]["reason_code"], "ONCHANGE_SPEC_INVALID")
            native.assert_not_called()

        resolved = native_relation_context.record_context(
            parent, 0, "{'default_contract_id': contract_id}", {"contract_id": False},
        )
        self.assertEqual(resolved, {"default_contract_id": False})

    def test_child_initialization_refuses_ambiguous_context_and_scope_override(self):
        parent, child, params = self._child_initialization_case()
        parent.env.context = {"allowed_company_ids": [1]}
        parent.env.uid = 5
        for arch in (
            """<form><field name="line_ids" context="{'default_name': 'First'}"/>
                    <field name="line_ids" context="{'default_name': 'Second'}"/></form>""",
            """<form><field name="line_ids" context="{'allowed_company_ids': [2]}"/></form>""",
        ):
            with self.subTest(arch=arch), patch.object(parent, "get_view", return_value={"arch": arch}), \
                    patch.object(child, "onchange", create=True) as native:
                result = self.module.ApiOnchangeHandler(env=_Env({"x.model": parent}), params=params).handle()
                native.assert_not_called()
                self.assertEqual(result["error"]["reason_code"], "ONCHANGE_SPEC_INVALID")

    def test_child_initialization_accepts_monetary_currency_wire_field(self):
        parent = _OnchangeModel()
        parent._name = 'x.model'
        child = _LineModel()
        child._fields = {
            'parent_id': _Field('many2one', 'x.model'),
            'currency_id': _Field('many2one', 'res.currency'),
            'price_contract': _Field('monetary', currency_field='currency_id'),
        }
        parent._fields = {'line_ids': _Field('one2many', 'x.line')}
        parent._fields['line_ids'].inverse_name = 'parent_id'
        parent.env = _Env({'x.line': child})
        params = {
            'model': 'x.model',
            'values': {},
            'changed_fields': [],
            'child_initialization': {
                'field': 'line_ids',
                'fields': ['price_contract', 'currency_id'],
                'values': {'price_contract': 0.0},
            },
        }
        with patch.object(child, 'onchange', create=True, return_value={'value': {}}) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
        self.assertTrue(result['ok'], result)
        native.assert_called_once_with(
            {'price_contract': 0.0, 'parent_id': {}},
            [],
            {
                'currency_id': {'fields': {'display_name': {}}},
                'price_contract': {},
            },
        )

    def test_child_initialization_resolves_delegated_parent_inverse(self):
        parent = _OnchangeModel()
        parent._name = 'x.expense'
        parent._inherits = {'x.model': 'contract_id'}
        base = _OnchangeModel()
        base._name = 'x.model'
        base._fields = {'subject': _Field('char')}
        child = _LineModel()
        child._fields = {
            'contract_id': _Field('many2one', 'x.model'),
            'currency_id': _Field('many2one', 'res.currency'),
            'price_contract': _Field('monetary', currency_field='currency_id'),
        }
        parent._fields = {
            'line_ids': _Field('one2many', 'x.line'),
            'subject': _Field('char'),
        }
        parent.env = _Env({'x.line': child, 'x.model': base})
        params = {
            'model': 'x.expense',
            'values': {'line_ids': [], 'subject': 'Demo'},
            'changed_fields': [],
            'child_initialization': {
                'field': 'line_ids',
                'fields': ['price_contract', 'currency_id'],
                'values': {'price_contract': 0.0},
            },
        }
        with patch.object(child, 'onchange', create=True, return_value={'value': {}}) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.expense': parent}), params=params).handle()
        self.assertTrue(result['ok'], result)
        native.assert_called_once_with(
            {'price_contract': 0.0, 'contract_id': {'subject': 'Demo'}},
            [],
            {
                'currency_id': {'fields': {'display_name': {}}},
                'price_contract': {},
            },
        )

    def test_child_onchange_resolves_related_one2many_parent_relation(self):
        parent = _OnchangeModel()
        parent._name = 'x.model'
        parent._fields = {
            'draft_version_id': _Field('many2one', 'x.version'),
            'draft_line_ids': _Field(
                'one2many',
                'x.line',
                related='draft_version_id.line_ids',
            ),
        }
        version = _Model()
        version._name = 'x.version'
        version._fields = {
            'line_ids': _Field(
                'one2many',
                'x.line',
                inverse_name='version_id',
            ),
        }
        child = _LineModel()
        child._name = 'x.line'
        child._fields = {
            'name': _Field('char'),
            'version_id': _Field('many2one', 'x.version'),
        }
        parent.env = _Env({'x.line': child, 'x.version': version})
        parent_spec = {
            'draft_version_id': {'fields': {'display_name': {}}},
            'draft_line_ids': {'fields': {'name': {}}},
        }
        block = {
            'field': 'draft_line_ids',
            'fields': ['name'],
            'values': {'name': 'Native'},
            'changed_fields': ['name'],
            'record_id': 0,
        }
        with patch.object(
            child,
            'onchange',
            create=True,
            return_value={'value': {'name': 'Native'}},
        ) as native:
            result = self.module.onchange_native_child(
                parent,
                {
                    'id': 7,
                    'draft_version_id': 9,
                    'draft_line_ids': [],
                },
                parent_spec,
                block,
                parent_id=7,
            )
        native.assert_called_once_with(
            {'name': 'Native', 'version_id': 9},
            ['name'],
            {'name': {}},
        )
        self.assertEqual(result[1], {'value': {'name': 'Native'}})

    def test_child_onchange_related_one2many_requires_authorized_owner_link(self):
        parent = _OnchangeModel()
        parent._name = 'x.model'
        parent._fields = {
            'draft_version_id': _Field('many2one', 'x.version'),
            'draft_line_ids': _Field(
                'one2many',
                'x.line',
                related='draft_version_id.line_ids',
            ),
        }
        version = _Model()
        version._name = 'x.version'
        version._fields = {
            'line_ids': _Field(
                'one2many',
                'x.line',
                inverse_name='version_id',
            ),
        }
        child = _LineModel()
        child._name = 'x.line'
        child._fields = {
            'name': _Field('char'),
            'version_id': _Field('many2one', 'x.version'),
        }
        parent.env = _Env({'x.line': child, 'x.version': version})
        with self.assertRaises(self.module.NativeOnchangeSpecError):
            self.module.onchange_native_child(
                parent,
                {
                    'id': 7,
                    'draft_version_id': 9,
                    'draft_line_ids': [],
                },
                {'draft_line_ids': {'fields': {'name': {}}}},
                {
                    'field': 'draft_line_ids',
                    'fields': ['name'],
                    'values': {'name': 'Native'},
                    'changed_fields': ['name'],
                    'record_id': 0,
                },
                parent_id=7,
            )

    def test_child_initialization_rejects_invalid_scope(self):
        for block in [
            {'field': 'missing', 'fields': ['name'], 'values': {}},
            {'field': 'line_ids', 'fields': ['unknown'], 'values': {}},
            {'field': 'line_ids', 'fields': ['parent_id'], 'values': {}},
            {'field': 'line_ids', 'fields': ['name'], 'values': {'parent_id': 9}},
            {'field': 'line_ids', 'fields': ['name', 'name'], 'values': {}},
        ]:
            parent, child, params = self._child_initialization_case()
            params['child_initialization'] = block
            with patch.object(child, 'onchange', create=True) as native:
                result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
            native.assert_not_called()
            self.assertEqual(result['error']['reason_code'], 'ONCHANGE_SPEC_INVALID', result)

    def test_child_initialization_rejects_parent_identity_and_nonempty_changed_input(self):
        for override in [{'values': {'id': 9}}, {'changed_fields': ['unknown']}, {'changed_fields': None}]:
            parent, child, params = self._child_initialization_case()
            parent._fields['id'] = _Field('integer')
            params.update(override)
            with patch.object(child, 'onchange', create=True) as native:
                result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
            native.assert_not_called()
            self.assertEqual(result['error']['reason_code'], 'ONCHANGE_SPEC_INVALID', result)

    def test_child_initialization_denied_inverse_field_stops_native_call(self):
        parent, child, params = self._child_initialization_case()
        def check(mode, names):
            if 'parent_id' in names:
                raise self.module.AccessError('inverse denied')
            return names
        with patch.object(child, 'check_field_access_rights', side_effect=check), patch.object(child, 'onchange', create=True) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
        native.assert_not_called()
        self.assertEqual(result['error']['reason_code'], 'ONCHANGE_ACCESS_DENIED')

    def test_child_initialization_checks_create_permission(self):
        parent, child, params = self._child_initialization_case()
        def check(mode):
            if mode == 'create':
                raise self.module.AccessError('denied')
        with patch.object(child, 'check_access_rights', side_effect=check), patch.object(child, 'onchange', create=True) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
        native.assert_not_called()
        self.assertEqual(result['error']['reason_code'], 'ONCHANGE_ACCESS_DENIED')

    def test_child_field_onchange_uses_declared_changed_field(self):
        parent, child, params = self._child_initialization_case()
        block = params.pop('child_initialization')
        params['child_onchange'] = {**block, 'changed_fields': ['name'], 'record_id': 0}
        with patch.object(child, 'onchange', create=True, return_value={'value': {'name': 'Changed'}}) as native:
            result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
        self.assertTrue(result['ok'], result)
        native.assert_called_once_with({'name': '', 'parent_id': {}}, ['name'], {'name': {}})

    def test_child_field_onchange_rejects_invalid_change_and_identity(self):
        for change in [{'changed_fields': []}, {'changed_fields': [{}]}, {'changed_fields': ['unknown']}, {'changed_fields': ['name', 'name']},
                       {'record_id': -1}, {'record_id': True}, {'record_id': 7}, {'values': {}},
                       {'values': {'name': '', 'parent_id': 4}}]:
            parent, child, params = self._child_initialization_case()
            block = params.pop('child_initialization')
            params['child_onchange'] = {**block, 'changed_fields': ['name'], 'record_id': 0, **change}
            with patch.object(child, 'onchange', create=True) as native:
                result = self.module.ApiOnchangeHandler(env=_Env({'x.model': parent}), params=params).handle()
            native.assert_not_called()
            self.assertEqual(result['error']['reason_code'], 'ONCHANGE_SPEC_INVALID', result)

    def test_native_called_once_with_full_view_spec(self):
        model = _ManualOnchangeModel()
        handler = self.module.ApiOnchangeHandler(env=_Env({"x.manual": model}), params={
            "model": "x.manual", "values": {"menu_id": 1}, "changed_fields": ["menu_id"],
        })
        with patch.object(model, "onchange", return_value={"value": {}}) as native, patch.object(model, "new") as manual:
            result = handler.handle()
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["patch"], {})
        manual.assert_not_called()
        native.assert_called_once_with({"menu_id": 1}, ["menu_id"], {
            "menu_id": {"fields": {"display_name": {}}}, "original_label": {}, "preview_summary": {},
        })

    def test_native_relation_objects_adapt_without_losing_virtual_identity(self):
        model = _ManualOnchangeModel()
        child = _LineModel()
        model._fields = {**model._fields, "line_ids": _Field("one2many", "x.line")}
        child._fields = {"partner_id": _Field("many2one", "res.partner")}
        model.env = _Env({"x.line": child})
        raw = {"menu_id": {"id": 7, "display_name": "Native menu"},
               "line_ids": [[1, "virtual_a", {"partner_id": {"id": 9, "display_name": "Native partner"}}]]}
        result = self.module.normalize_native_onchange_values(model, raw)
        self.assertEqual(result, {"menu_id": [7, "Native menu"],
                                 "line_ids": [[1, "virtual_a", {"partner_id": [9, "Native partner"]}]]})
        self.assertIsInstance(raw["menu_id"], dict)
        handler = self.module.ApiOnchangeHandler(env=_Env({"x.manual": model}), params={
            "model": "x.manual", "values": {"menu_id": 1}, "changed_fields": ["menu_id"],
        })
        with patch.object(model, "onchange", return_value={"value": raw}):
            response = handler.handle()
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["data"]["patch"], result)
        with patch.object(model, "onchange", return_value={"value": {"menu_id": {"id": True}}}):
            response = handler.handle()
        self.assertEqual(response["error"]["reason_code"], "ONCHANGE_RESPONSE_INVALID")

    def feedback_params(self, **overrides):
        params = {
            "model": "x.model",
            "values": {},
            "changed_fields": [],
            "feedback_evaluation": {
                "version": "1.0.0",
                "operation": "describe",
                "request_id": "r6_3_handler",
                "view_id": 1,
                "container_id": "feedback",
            },
        }
        params.update(overrides)
        return params

    def test_feedback_requires_draft_capability_before_transport(self):
        handler = self.module.ApiOnchangeHandler(
            env=_Env({"x.model": _Model()}),
            params=self.feedback_params(),
        )
        result = handler.handle()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 409)
        self.assertEqual(result["error"]["reason_code"], "COMPONENT_CAPABILITY_REQUIRED")
        self.assertEqual(
            result["error"]["details"]["feedback_evaluation"]["diagnostic"]["path"],
            "feedback_evaluation.capability",
        )

    def test_feedback_rejects_mixed_patch_inputs(self):
        for overrides in (
            {"values": {"note": "unsafe"}},
            {"changed_fields": ["note"]},
            {"include_v2_patch": True},
            {"client_contract_capabilities": ["form.feedback.message.v1", "form.feedback.draft.v1"], "contract_version": "2.2.0"},
        ):
            with self.subTest(overrides=overrides):
                handler = self.module.ApiOnchangeHandler(
                    env=_Env({"x.model": _Model()}),
                    params=self.feedback_params(**overrides),
                )
                result = handler.handle()
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], 400)
                self.assertEqual(result["error"]["reason_code"], "FEEDBACK_CONFIG_INVALID")

    def test_feedback_success_is_the_only_payload_and_contains_no_patch(self):
        params = self.feedback_params(client_contract_capabilities=[
            "form.feedback.message.v1",
            "form.feedback.draft.v1",
        ])
        handler = self.module.ApiOnchangeHandler(env=_Env({"x.model": _Model()}), params=params)
        payload = {
            "version": "1.0.0",
            "request_id": "r6_3_handler",
            "status": "described",
            "binding": {"etag": "a" * 64},
        }
        with patch.object(self.module, "evaluate_feedback", return_value=payload) as evaluate:
            result = handler.handle()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["data"]["feedback_evaluation"], payload)
        self.assertEqual(result["data"]["patch"], {})
        self.assertEqual(result["data"]["modifiers_patch"], {})
        self.assertEqual(result["data"]["line_patches"], [])
        self.assertNotIn("unified_page_patch_v2", result)
        self.assertNotIn("lite_preview", result)
        evaluate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
