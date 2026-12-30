# -*- coding: utf-8 -*-
from contextlib import nullcontext
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class _BaseIntentHandler:
    def __init__(self, env=None, su_env=None, request=None, params=None, context=None, payload=None):
        self.env = env
        self.su_env = su_env or env
        self.request = request
        self.payload = payload or ({"params": params or {}} if params is not None else {})
        self.params = self.payload.get("params", self.payload) if isinstance(self.payload, dict) else {}
        self.context = context or {}

    def execute_intent(self, intent, *, payload=None, context=None):
        # Body-isolation fixtures. Registry/native admission and rollback are
        # exercised by the router and installed ORM suites.
        module_name, class_name = {
            "ui.contract.v2": ("ui_contract_v2", "UiContractV2Handler"),
            "route.authority.validate": ("route_authority_validate", "RouteAuthorityValidateHandler"),
        }[intent]
        cls = getattr(sys.modules["odoo.addons.smart_core.handlers." + module_name], class_name)
        return cls(env=self.env, payload=payload, context=context).handle()

    @property
    def metadata_env(self):
        return self.su_env


class _Action:
    _name = "ir.actions.server"
    id = 7

    def __init__(self, model, result=None):
        self.model_id = types.SimpleNamespace(model=model)
        self.run_calls = 0
        self.result = result if result is not None else {}

    def exists(self):
        return self

    def sudo(self):
        raise AssertionError("server action must not be escalated with sudo")

    def check_access_rights(self, mode):
        return True

    def check_access_rule(self, mode):
        return True

    def with_context(self, context):
        return self

    def run(self):
        self.run_calls += 1
        return self.result


class _ActionModel:
    def __init__(self, action):
        self.action = action

    def sudo(self):
        raise AssertionError("server action model must not be escalated with sudo")

    def browse(self, action_id):
        return self.action


class _WindowAction:
    res_model = "x.share.wizard"
    _name = "ir.actions.act_window"
    id = 338

    def __init__(self):
        self.read_calls = 0
        self.execution_context = {}

    def exists(self):
        return self

    def check_access_rights(self, mode):
        if mode != "read":
            raise AssertionError("window actions must use current-user read authority")

    def check_access_rule(self, mode):
        if mode != "read":
            raise AssertionError("window actions must use current-user read authority")

    def with_context(self, context):
        self.execution_context = dict(context)
        return self

    def read(self):
        self.read_calls += 1
        return [{
            "id": self.id,
            "type": "ir.actions.act_window",
            "name": "Share",
            "res_model": "x.share.wizard",
            "view_mode": "form",
            "target": "new",
        }]


class _WindowActionModel:
    def __init__(self, action):
        self.action = action

    def sudo(self):
        raise AssertionError("window action must not be escalated with sudo")

    def browse(self, action_id):
        return self.action if action_id == self.action.id else None


class _Env(dict):
    user = types.SimpleNamespace(groups_id=set())


def _authorized_contract(
    *,
    disabled=False,
    duplicate=False,
    method="action_confirm",
    button_type="object",
    source_channel="",
    execution_scope="",
):
    is_server = button_type in {"server", "server_action"}
    is_window = button_type == "action"
    backend_identity = (
        "server_action:7"
        if is_server
        else "window_action:338"
        if is_window
        else f"button:{button_type}:{method}"
    )
    rule = {
        "actionId": "action.confirm",
        "actionKey": "confirm",
        "backendIdentity": backend_identity,
        "sourceWidgetId": "page.header",
        **({"sourceChannel": source_channel} if source_channel else {}),
        **({"executionScope": execution_scope} if execution_scope else {}),
        "button": {
            "name": method,
            "type": button_type,
            **({"server_action_id": 7} if is_server else {}),
        },
        **({
            "target": {
                "action_id": 338,
                "xml_id": "project.share_action",
                "context_raw": "{'dialog_size': 'medium'}",
            },
        } if is_window else {}),
        "allowed": True,
        "enabled": not disabled,
        "disabled": disabled,
        "entitlementEvaluated": True,
    }
    rules = [rule, dict(rule)] if duplicate else [rule]
    return {
        "actionContract": {"actionRuleList": rules},
        "statusContract": {"buttonStatus": [{
            "btnId": "btn.confirm",
            "backendIdentity": rule["backendIdentity"],
            "visible": True,
            "disabled": disabled,
            **({"reasonCode": "ACTION_BLOCKED"} if disabled else {}),
        }]},
    }


def _authority_button(
    method="action_confirm",
    button_type="object",
    source_channel="",
    execution_scope="",
):
    is_server = button_type in {"server", "server_action"}
    backend_identity = (
        "server_action:7"
        if is_server
        else "window_action:338"
        if button_type == "action"
        else f"button:{button_type}:{method}"
    )
    return {
        "name": method,
        "type": button_type,
        "action_id": "action.confirm",
        "backend_identity": backend_identity,
        "source_widget_id": "page.header",
        **({"source_channel": source_channel} if source_channel else {}),
        **({"execution_scope": execution_scope} if execution_scope else {}),
        **({"server_action_id": 7} if is_server else {}),
    }


def _authority_handler(module, contract):
    handler = module.ExecuteButtonHandler(
        env=_Env({}),
        payload={"params": {}, "meta": {"action_id": 41, "menu_id": 51}},
        context={},
    )
    handler._load_current_action_contract = lambda **_kwargs: contract
    return handler


def _install_action_only_route_authority(*, allowed=True, action_id=41, menu_id=0, model="x.model"):
    captured = {}

    class _RouteAuthorityValidateHandler:
        INTENT_TYPE = "route.authority.validate"
        def __init__(self, *_args, payload=None, **_kwargs):
            captured["payload"] = payload

        def handle(self):
            return {
                "ok": allowed,
                "data": {
                    "allowed": allowed,
                    "action_id": action_id,
                    "menu_id": menu_id,
                    "model": model,
                },
            }

    route_mod = types.ModuleType("odoo.addons.smart_core.handlers.route_authority_validate")
    route_mod.RouteAuthorityValidateHandler = _RouteAuthorityValidateHandler
    sys.modules[route_mod.__name__] = route_mod
    return captured


class _Recordset:
    id = 3

    def __init__(self):
        self.method_calls = 0

    def exists(self):
        return self

    def __iter__(self):
        return iter([types.SimpleNamespace(id=3)])

    def check_access_rule(self, mode):
        return True

    def with_context(self, context):
        return self

    def shared_action(self):
        self.method_calls += 1
        return None


class _ButtonModel:
    def __init__(self, recordset=None):
        self.recordset = recordset or _Recordset()
        self.access_modes = []

    def check_access_rights(self, mode):
        self.access_modes.append(mode)
        return True

    def browse(self, ids):
        return self.recordset


def _load_handler():
    root = Path(__file__).resolve().parents[1]
    odoo_mod = types.ModuleType("odoo")
    odoo_mod.fields = types.SimpleNamespace(Date=types.SimpleNamespace(context_today=lambda user: "2026-05-07"))
    exc_mod = types.ModuleType("odoo.exceptions")
    exc_mod.AccessError = type("AccessError", (Exception,), {})
    exc_mod.MissingError = type("MissingError", (Exception,), {})
    exc_mod.UserError = type("UserError", (Exception,), {})
    odoo_mod.exceptions = exc_mod

    addons_mod = types.ModuleType("odoo.addons")
    smart_core_mod = types.ModuleType("odoo.addons.smart_core")
    handlers_mod = types.ModuleType("odoo.addons.smart_core.handlers")
    core_mod = types.ModuleType("odoo.addons.smart_core.core")
    utils_mod = types.ModuleType("odoo.addons.smart_core.utils")
    tools_mod = types.ModuleType("odoo.tools")
    safe_eval_mod = types.ModuleType("odoo.tools.safe_eval")
    safe_eval_mod.safe_eval = lambda expression, _globals: (
        {"dialog_size": "medium"}
        if expression == "{'dialog_size': 'medium'}"
        else {}
    )
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]
    base_mod = types.ModuleType("odoo.addons.smart_core.core.base_handler")
    base_mod.BaseIntentHandler = _BaseIntentHandler
    project_mod = types.ModuleType("odoo.addons.smart_core.core.project_context")
    project_mod.record_scope_denied_response = lambda meta, message="": {"ok": False, "meta": meta, "message": message}
    project_mod.project_scope_denied_response = lambda meta: {"ok": False, "meta": meta}
    project_mod.record_in_business_scope = lambda model, record_id, params=None, context=None: (True, {"applied": False})
    project_mod.record_in_project_scope = lambda model, record_id, project_id: (True, {"applied": False})
    project_mod.selected_record_context_id_from_context = lambda params, context: None
    project_mod.selected_project_id_from_context = lambda params, context: None

    sys.modules.update(
        {
            "odoo": odoo_mod,
            "odoo.exceptions": exc_mod,
            "odoo.tools": tools_mod,
            "odoo.tools.safe_eval": safe_eval_mod,
            "odoo.addons": addons_mod,
            "odoo.addons.smart_core": smart_core_mod,
            "odoo.addons.smart_core.handlers": handlers_mod,
            "odoo.addons.smart_core.core": core_mod,
            "odoo.addons.smart_core.utils": utils_mod,
            "odoo.addons.smart_core.core.base_handler": base_mod,
            "odoo.addons.smart_core.core.project_context": project_mod,
        }
    )

    reason_name = "odoo.addons.smart_core.utils.reason_codes"
    sys.modules.pop(reason_name, None)
    reason_spec = importlib.util.spec_from_file_location(reason_name, root / "utils" / "reason_codes.py")
    reason_module = importlib.util.module_from_spec(reason_spec)
    sys.modules[reason_name] = reason_module
    reason_spec.loader.exec_module(reason_module)

    module_name = "odoo.addons.smart_core.handlers.execute_button"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "execute_button.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class TestExecuteButtonServerActionBoundaries(unittest.TestCase):
    def test_contract_replay_declares_the_full_web_client_capability_set(self):
        module = _load_handler()
        captured = {}

        class _UiContractV2Handler:
            INTENT_TYPE = "ui.contract.v2"
            def __init__(self, *_args, payload=None, **_kwargs):
                captured["payload"] = payload

            def handle(self):
                return {"ok": True, "data": {}}

        ui_module = types.ModuleType("odoo.addons.smart_core.handlers.ui_contract_v2")
        ui_module.UiContractV2Handler = _UiContractV2Handler
        sys.modules[ui_module.__name__] = ui_module
        try:
            handler = module.ExecuteButtonHandler(env=_Env({}), context={})
            handler._load_current_action_contract(
                model="x.model",
                record_id=3,
                action_id=41,
                menu_id=0,
            )
        finally:
            sys.modules.pop(ui_module.__name__, None)

        self.assertEqual(
            captured["payload"]["params"]["client_contract_capabilities"],
            list(module.WEB_CLIENT_CONTRACT_CAPABILITIES),
        )

    def test_contract_replay_preserves_declared_scene_identity(self):
        module = _load_handler()
        captured = {}

        class _UiContractV2Handler:
            INTENT_TYPE = "ui.contract.v2"
            def __init__(self, *_args, payload=None, **_kwargs):
                captured["payload"] = payload

            def handle(self):
                return {"ok": True, "data": {
                    "pageInfo": {"model": "x.model", "viewType": "form"},
                    "sceneEnvelope": {
                        "identity": {"key": "entry.x.model.assignment"},
                        "nativeTarget": {"model": "x.model", "actionId": 41, "menuId": 51},
                    },
                }}

        ui_module = types.ModuleType("odoo.addons.smart_core.handlers.ui_contract_v2")
        ui_module.UiContractV2Handler = _UiContractV2Handler
        sys.modules[ui_module.__name__] = ui_module
        try:
            handler = module.ExecuteButtonHandler(env=_Env({}), context={})
            handler._load_current_action_contract(
                model="x.model",
                record_id=3,
                action_id=41,
                menu_id=51,
                scene_key="entry.x.model.assignment",
            )
        finally:
            sys.modules.pop(ui_module.__name__, None)

        self.assertEqual(
            captured["payload"]["params"]["scene_key"],
            "entry.x.model.assignment",
        )

    def test_authority_reload_receives_request_scene_identity(self):
        module = _load_handler()
        captured = {}
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            payload={
                "params": {},
                "meta": {
                    "action_id": 41,
                    "menu_id": 51,
                    "scene_key": "entry.x.model.assignment",
                },
            },
            context={},
        )

        def load_contract(**kwargs):
            captured.update(kwargs)
            return _authorized_contract()

        handler._load_current_action_contract = load_contract
        handler._authorize_contract_action(
            _authority_button(),
            model="x.model",
            record_id=3,
            method_name="action_confirm",
            button_type="object",
        )

        self.assertEqual(
            captured["scene_key"],
            "entry.x.model.assignment",
        )

    def test_server_action_model_must_match_active_model(self):
        module = _load_handler()
        action = _Action("other.model")
        env = _Env({"ir.actions.server": _ActionModel(action)})
        handler = module.ExecuteButtonHandler(env=env, context={})

        result = handler._run_server_action({"server_action_id": 7}, model="x.model", res_ids=[1])

        self.assertIsNone(result)
        self.assertEqual(action.run_calls, 0)

    def test_matching_server_action_can_run(self):
        module = _load_handler()
        action = _Action("x.model")
        env = _Env({"ir.actions.server": _ActionModel(action)})
        handler = module.ExecuteButtonHandler(env=env, context={})

        result = handler._run_server_action({"server_action_id": 7}, model="x.model", res_ids=[1])

        self.assertTrue(result["ok"], result)
        self.assertEqual(action.run_calls, 1)

    def test_handle_server_action_name_collision_runs_only_server_action(self):
        class ReadonlyButtonModel(_ButtonModel):
            _name = "x.model"
            _sc_readonly_navigation_button_methods = ("shared_action",)

            def shared_action(self):
                return self.recordset.shared_action()

        module = _load_handler()
        for button_type in ("server", "server_action"):
            with self.subTest(button_type=button_type):
                action = _Action("x.model")
                recordset = _Recordset()
                button_model = ReadonlyButtonModel(recordset)
                env = _Env({
                    "x.model": button_model,
                    "ir.actions.server": _ActionModel(action),
                })
                handler = module.ExecuteButtonHandler(
                    env=env,
                    payload={
                        "params": {
                            "model": "x.model",
                            "record_id": 3,
                            "button": _authority_button(method="shared_action", button_type=button_type),
                        },
                        "meta": {"action_id": 41, "menu_id": 51},
                    },
                    context={"trace_id": "trace"},
                )
                handler._load_current_action_contract = lambda **_kwargs: _authorized_contract(
                    method="shared_action",
                    button_type=button_type,
                )

                self.assertEqual(handler._button_access_mode(button_model, "shared_action"), "read")
                result = handler.handle()

                self.assertTrue(result["ok"])
                self.assertEqual(recordset.method_calls, 0)
                self.assertEqual(action.run_calls, 1)
                self.assertEqual(button_model.access_modes, ["write"])

    def test_handle_server_action_dry_run_executes_neither_collision_target(self):
        module = _load_handler()
        action = _Action("x.model")
        recordset = _Recordset()
        env = _Env({
            "x.model": _ButtonModel(recordset),
            "ir.actions.server": _ActionModel(action),
        })
        handler = module.ExecuteButtonHandler(
            env=env,
            payload={
                "params": {
                    "model": "x.model",
                    "record_id": 3,
                    "dry_run": True,
                    "button": _authority_button(method="shared_action", button_type="server"),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **_kwargs: _authorized_contract(
            method="shared_action",
            button_type="server",
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(recordset.method_calls, 0)
        self.assertEqual(action.run_calls, 0)
        self.assertEqual(result["data"]["result"]["reason_code"], "DRY_RUN")

    def test_context_scoped_server_action_runs_without_a_source_record(self):
        module = _load_handler()
        action = _Action("x.model")
        recordset = _Recordset()
        button_model = _ButtonModel(recordset)
        env = _Env({
            "x.model": button_model,
            "ir.actions.server": _ActionModel(action),
        })
        handler = module.ExecuteButtonHandler(
            env=env,
            payload={
                "params": {
                    "model": "x.model",
                    "button": _authority_button(
                        method="shared_action",
                        button_type="server",
                        execution_scope="context",
                    ),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **kwargs: (
            _authorized_contract(
                method="shared_action",
                button_type="server",
                execution_scope="context",
            )
            if kwargs.get("record_id") == 0
            else self.fail("recordless server action must load a recordless contract")
        )

        result = handler.handle()

        self.assertTrue(result["ok"], result)
        self.assertEqual(action.run_calls, 1)
        self.assertEqual(recordset.method_calls, 0)
        self.assertEqual(button_model.access_modes, ["write"])

    def test_handle_object_action_name_collision_runs_only_model_method(self):
        module = _load_handler()
        action = _Action("x.model")
        recordset = _Recordset()
        env = _Env({
            "x.model": _ButtonModel(recordset),
            "ir.actions.server": _ActionModel(action),
        })
        handler = module.ExecuteButtonHandler(
            env=env,
            payload={
                "params": {
                    "model": "x.model",
                    "record_id": 3,
                    "button": _authority_button(method="shared_action", button_type="object"),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **_kwargs: _authorized_contract(
            method="shared_action",
            button_type="object",
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(recordset.method_calls, 1)
        self.assertEqual(action.run_calls, 0)

    def test_contract_action_authority_requires_exact_identity_and_status(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract())

        handler._authorize_contract_action(
            _authority_button(),
            model="x.model",
            record_id=3,
            method_name="action_confirm",
            button_type="object",
        )

    def test_contract_action_authority_rejects_unresolved_or_denied_button_status(self):
        module = _load_handler()
        status = {"btnId": "btn.confirm", "visible": True, "disabled": False}
        for label, rows, error in (
            ("missing", [], "ACTION_STATUS_AUTHORITY_AMBIGUOUS"),
            ("duplicate", [status, status], "ACTION_STATUS_AUTHORITY_AMBIGUOUS"),
            ("conflict", [{**status, "backendIdentity": "button:object:other"}], "ACTION_STATUS_AUTHORITY_AMBIGUOUS"),
            ("hidden by button identity", [{**status, "visible": False}], "ACTION_STATUS_NOT_AUTHORIZED"),
        ):
            with self.subTest(label=label):
                contract = _authorized_contract()
                contract["statusContract"]["buttonStatus"] = rows
                handler = _authority_handler(module, contract)
                with self.assertRaisesRegex(module.AccessError, error):
                    handler._authorize_contract_action(
                        _authority_button(), model="x.model", record_id=3,
                        method_name="action_confirm", button_type="object",
                    )

    def test_action_only_scene_identity_reaches_fresh_contract_authority(self):
        module = _load_handler()
        contract_calls = []
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            payload={
                "params": {},
                "meta": {
                    "action_id": 41,
                    "scene_key": "entry.test.action_41",
                },
            },
            context={},
        )

        def load_contract(**kwargs):
            contract_calls.append(kwargs)
            return _authorized_contract()

        handler._load_current_action_contract = load_contract
        handler._authorize_contract_action(
            _authority_button(),
            model="x.model",
            record_id=3,
            method_name="action_confirm",
            button_type="object",
        )

        self.assertEqual(contract_calls[0]["action_id"], 41)
        self.assertEqual(contract_calls[0]["menu_id"], 0)
        self.assertEqual(contract_calls[0]["scene_key"], "entry.test.action_41")

    def test_scene_execution_rereads_the_menu_entry_without_a_client_menu_id(self):
        module = _load_handler()
        scene_key = "entry.test.menu_payment"
        handler = module.ExecuteButtonHandler(
            env=_Env({}), context={"company_id": 10},
            payload={"meta": {"action_id": 41, "scene_key": scene_key}},
        )
        target = {"model": "x.model", "actionId": 41, "menuId": 51}
        identity = {"key": scene_key}
        page = {"model": "x.model", "viewType": "form"}
        calls = []

        def execute_intent(intent, *, payload, context):
            calls.append((intent, payload["params"], context))
            return {"ok": True, "data": {
                **_authorized_contract(),
                "pageInfo": dict(page),
                "sceneEnvelope": {"identity": dict(identity), "nativeTarget": dict(target)},
            }}

        handler.execute_intent = execute_intent
        module_name = "odoo.addons.smart_core.handlers.ui_contract_v2"
        ui_module = types.ModuleType(module_name)
        ui_module.UiContractV2Handler = types.SimpleNamespace(INTENT_TYPE="ui.contract.v2")

        def authorize():
            with patch.dict(sys.modules, {module_name: ui_module}):
                return handler._authorize_contract_action(
                    _authority_button(), model="x.model", record_id=3,
                    method_name="action_confirm", button_type="object",
                )

        authorize()
        [(intent, params, context)] = calls
        self.assertEqual(intent, "ui.contract.v2")
        self.assertEqual(params["source_type"], "scene_contract")
        self.assertEqual(params["scene_key"], scene_key)
        self.assertEqual(params["record_id"], 3)
        self.assertEqual(params["view_type"], "form")
        self.assertEqual(context, {"company_id": 10})
        self.assertFalse({"action_id", "menu_id", "model"} & params.keys())

        for shape, key, wrong in (
            (identity, "key", "entry.test.action_other"),
            (target, "actionId", 42),
            (target, "model", "x.other"),
            (page, "model", "x.other"),
            (page, "viewType", "tree"),
        ):
            with self.subTest(key=key, wrong=wrong):
                value = shape[key]
                shape[key] = wrong
                with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_SCENE_TARGET_MISMATCH"):
                    authorize()
                shape[key] = value

        handler.payload["meta"]["menu_id"] = 52
        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_SCENE_TARGET_MISMATCH"):
            authorize()

    def test_action_only_execution_requires_its_own_scene_identity(self):
        module = _load_handler()
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            payload={"params": {}, "meta": {"action_id": 41}},
            context={},
        )
        handler._load_current_action_contract = lambda **_kwargs: self.fail(
            "fresh contract must not load after route authority denial"
        )

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_AUTHORITY_MISSING"):
            handler._authorize_contract_action(
                _authority_button(),
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="object",
            )

    def test_action_only_route_does_not_authorize_collection_execution(self):
        module = _load_handler()
        _install_action_only_route_authority(action_id=41, menu_id=0, model="x.model")
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            payload={"params": {}, "meta": {"action_id": 41}},
            context={},
        )
        handler._load_current_action_contract = lambda **_kwargs: self.fail(
            "collection menu authority must be checked before route validation"
        )

        with self.assertRaisesRegex(module.AccessError, "ACTION_COLLECTION_ENTRY_REQUIRED"):
            handler._authorize_contract_action(
                _authority_button(),
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="object",
                source_view_type="tree",
                collection_execution=True,
            )

    def test_exact_action_only_scene_authorizes_a_single_tree_row(self):
        module = _load_handler()
        channel = "native_tree_row_action"
        scene_key = "entry.test.action_confirm"
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            payload={"params": {}, "meta": {"action_id": 41, "scene_key": scene_key}},
            context={},
        )
        contract = _authorized_contract(source_channel=channel, execution_scope="record")
        calls = []
        def project(**params):
            calls.append(params)
            return contract
        handler._load_current_action_contract = project
        rule = handler._authorize_contract_action(
            _authority_button(source_channel=channel), model="x.model",
            record_id=3, method_name="action_confirm", button_type="object",
            source_view_type="tree",
        )
        self.assertEqual(rule["sourceChannel"], channel)
        self.assertEqual(calls, [{
            "model": "x.model", "record_id": 3, "action_id": 41, "menu_id": 0,
            "view_type": "tree", "scene_key": scene_key,
        }])

    def test_contract_action_authority_rejects_missing_identity(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract())
        button = _authority_button()
        button.pop("backend_identity")

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_AUTHORITY_MISSING"):
            handler._authorize_contract_action(
                button,
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="object",
            )

    def test_contract_action_authority_rejects_forged_method(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract())

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_BUTTON_MISMATCH"):
            handler._authorize_contract_action(
                _authority_button(),
                model="x.model",
                record_id=3,
                method_name="unlink",
                button_type="object",
            )

    def test_contract_action_authority_rejects_ambiguous_identity(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract(duplicate=True))

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_AUTHORITY_AMBIGUOUS"):
            handler._authorize_contract_action(
                _authority_button(),
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="object",
            )

    def test_contract_action_authority_rejects_disabled_action_with_reason(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract(disabled=True))

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_NOT_AUTHORIZED"):
            handler._authorize_contract_action(
                _authority_button(),
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="object",
            )

    def test_contract_action_authority_rejects_forged_server_action_id(self):
        module = _load_handler()
        handler = _authority_handler(module, _authorized_contract(button_type="server"))
        button = _authority_button(button_type="server")
        button["server_action_id"] = 8

        with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_SERVER_ACTION_MISMATCH"):
            handler._authorize_contract_action(
                button,
                model="x.model",
                record_id=3,
                method_name="action_confirm",
                button_type="server",
            )

    def test_contract_authority_rejects_explicit_verdict_over_conflicting_summary(self):
        module = _load_handler()
        for denied_field in ("authorizationAllowed", "businessAvailable"):
            with self.subTest(denied_field=denied_field):
                contract = _authorized_contract()
                contract["actionContract"]["actionRuleList"][0][denied_field] = False
                handler = _authority_handler(module, contract)
                with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_NOT_AUTHORIZED"):
                    handler._authorize_contract_action(
                        _authority_button(), model="x.model", record_id=3,
                        method_name="action_confirm", button_type="object",
                    )

    def test_contract_window_action_authority_rejects_missing_or_mismatched_target(self):
        module = _load_handler()
        for target in ({}, {"action_id": 339}):
            with self.subTest(target=target):
                contract = _authorized_contract(method="338", button_type="action")
                contract["actionContract"]["actionRuleList"][0]["target"] = target
                handler = _authority_handler(module, contract)
                with self.assertRaisesRegex(module.AccessError, "ACTION_CONTRACT_WINDOW_ACTION_MISMATCH"):
                    handler._authorize_contract_action(
                        _authority_button(method="338", button_type="action"),
                        model="x.model", record_id=3, method_name="338", button_type="action",
                    )

    def test_handle_contract_window_action_loads_wizard_without_model_method_or_sudo(self):
        module = _load_handler()
        window_action = _WindowAction()
        recordset = _Recordset()
        button_model = _ButtonModel(recordset)
        env = _Env({
            "x.model": button_model,
            "ir.actions.act_window": _WindowActionModel(window_action),
        })
        handler = module.ExecuteButtonHandler(
            env=env,
            payload={
                "params": {
                    "model": "x.model",
                    "record_id": 3,
                    "button": _authority_button(method="338", button_type="action"),
                },
                "meta": {
                    "action_id": 41,
                    "menu_id": 51,
                    "scene_key": "config.enterprise_initialization",
                },
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **_kwargs: _authorized_contract(
            method="338",
            button_type="action",
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(recordset.method_calls, 0)
        self.assertEqual(button_model.access_modes, ["read"])
        self.assertEqual(window_action.read_calls, 1)
        self.assertEqual(window_action.execution_context["active_model"], "x.model")
        self.assertEqual(window_action.execution_context["active_id"], 3)
        self.assertEqual(window_action.execution_context["active_ids"], [3])
        self.assertEqual(window_action.execution_context["dialog_size"], "medium")
        raw_action = result["data"]["result"]["raw_action"]
        self.assertEqual(raw_action["entry_target"]["route"], "/f/x.share.wizard/new")
        self.assertEqual(
            raw_action["entry_target"]["scene_key"],
            "entry.runtime.menu_0_action_338",
        )
        self.assertEqual(result["data"]["effect"]["target"]["kind"], "entry_target")

    def test_object_action_returning_same_record_stays_a_record_refresh(self):
        module = _load_handler()
        recordset = _Recordset()
        recordset.action_reload = lambda: {
            "type": "ir.actions.act_window",
            "res_model": "x.model",
            "res_id": 3,
            "view_mode": "form",
            "target": "current",
        }
        button_model = _ButtonModel(recordset)
        handler = module.ExecuteButtonHandler(
            env=_Env({"x.model": button_model}),
            payload={
                "params": {
                    "model": "x.model",
                    "res_id": 3,
                    "button": _authority_button(
                        method="action_reload",
                        source_channel="native_tree_toolbar_action",
                        execution_scope="record",
                    ),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **_kwargs: _authorized_contract(
            method="action_reload",
            source_channel="native_tree_toolbar_action",
            execution_scope="record",
        )

        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(recordset.method_calls, 0)
        self.assertEqual(result["data"]["result"]["type"], "refresh")
        self.assertNotIn("raw_action", result["data"]["result"])
        self.assertNotIn("entry_target", result["data"]["result"])
        self.assertEqual(result["data"]["effect"]["type"], "reload_record")

        recordset.action_reload = lambda: {
            "id": 42,
            "type": "ir.actions.act_window",
            "res_model": "x.model",
            "res_id": 3,
            "view_mode": "form",
            "target": "current",
            "entry_intent": "explicit_edit",
        }
        result = handler.handle()
        self.assertTrue(result["ok"])
        effect = result["data"]["effect"]
        self.assertEqual(effect["type"], "navigate")
        target = effect["target"]["entry_target"]
        self.assertEqual(target["record_entry"]["record_id"], 3)
        self.assertEqual(target["record_entry"]["entry_intent"], "explicit_edit")
        self.assertEqual(target["compatibility_refs"]["action_id"], 42)

        recordset.action_reload = lambda: {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"message": "Done", "next": {
                "type": "ir.actions.act_window", "res_model": "x.line", "target": "new",
            }},
        }
        with patch.object(handler, "_maybe_create_followup") as followup:
            denied = handler.handle()
            followup.assert_not_called()
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["code"], 422)
        self.assertEqual(denied["data"]["effect"]["type"], "toast")
        self.assertNotIn("Done", str(denied))

    def test_auxiliary_record_window_requires_a_real_delegate(self):
        module = _load_handler()
        action = {"type": "ir.actions.act_window", "res_model": "x.line", "res_id": 2,
                  "target": "new", "view_mode": "form", "views": [(1452, "form")]}
        server = _Action(model="x.parent", result=action)
        window = _WindowAction()
        window.res_model = "x.line"
        env = _Env({"ir.actions.server": _ActionModel(server),
                    "ir.actions.act_window": _WindowActionModel(window)})
        env.ref = lambda key, **kw: window if key == "sample.action_line" else None
        window.get_external_id = lambda: {338: "sample.action_line"}
        env["ir.actions.act_window"].sudo = lambda: env["ir.actions.act_window"]
        handler = module.ExecuteButtonHandler(env=env, context={})

        def run():
            return handler._run_server_action({"server_action_id": 7}, model="x.parent", res_ids=[2])

        self.assertEqual(module._native_action_scene_key(action), "")
        self.assertEqual(module._native_action_scene_key(dict(action, menu_id=0, id=0)), "")
        missing = run()
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["data"]["result"]["status"], "failure")
        self.assertNotIn("entry.runtime.menu_0_action_0", str(missing))
        action.update(id=338, xml_id="sample.action_line")
        result = run()
        self.assertTrue(result["ok"])
        target = result["data"]["effect"]["target"]["entry_target"]
        self.assertEqual(target["scene_key"], "entry.sample.action_line")
        self.assertEqual(target["compatibility_refs"]["view_id"], 1452)
        self.assertEqual(target["record_entry"]["model"], "x.line")
        self.assertEqual(target["record_entry"]["record_id"], 2)
        self.assertEqual(target["record_entry"]["action_id"], 338)
        self.assertEqual(result["data"]["result"]["res_model"], "x.parent")

    def test_final_auxiliary_window_and_transaction_outcome(self):
        module = _load_handler()
        from odoo.addons.smart_core.core.http_result_policy import execution_result_succeeded

        server = _Action("x.parent")
        window = _WindowAction()
        env = _Env({"ir.actions.server": _ActionModel(server),
                    "ir.actions.act_window": _WindowActionModel(window)})
        env.ref = lambda key, **kw: window if key == "sample.share" else None
        window.get_external_id = lambda: {338: "sample.share"}
        env["ir.actions.act_window"].sudo = lambda: env["ir.actions.act_window"]
        handler = module.ExecuteButtonHandler(env=env, context={})

        def run(action, notice):
            server.result = ({"type": "ir.actions.client", "tag": "display_notification",
                              "params": {"message": "Continue", "next": action}}
                             if notice else action)
            return handler._run_server_action({"server_action_id": 7}, model="x.parent", res_ids=[2])

        base = {"type": "ir.actions.act_window", "target": "new",
                "res_model": "x.share.wizard", "view_mode": "form"}
        valid = dict(base, id=338, xml_id="sample.share")
        explicit = {"type": "scene", "scene_key": "entry.sample.share",
                    "compatibility_refs": {"action_id": 338}}
        for notice in (False, True):
            for bad in (base, dict(base, menu_id=50), dict(base, entry_target=explicit),
                        dict(valid, res_model="x.other"), dict(valid, id=913), dict(base, id=913),
                        dict(base, xml_id="missing.action"), dict(valid, action_id=913),
                        dict(valid, res_model="x.other", entry_target=explicit)):
                with self.subTest(notice=notice, action=bad):
                    result = run(bad, notice)
                    self.assertFalse(execution_result_succeeded(result))
                    self.assertFalse(result["ok"])
                    self.assertEqual(result["code"], 422)
                    self.assertEqual(result["error"]["code"], "NATIVE_WINDOW_TARGET_MISSING")
                    self.assertFalse(result["data"]["result"]["success"])
                    self.assertNotIn("raw_action", result["data"]["result"])
                    self.assertEqual(result["data"]["effect"]["type"], "toast")
            with self.subTest(notice=notice, valid=True):
                result = run(valid, notice)
                self.assertTrue(execution_result_succeeded(result))
                payload = result["data"]["result"]
                self.assertEqual(payload["entry_target"]["scene_key"], "entry.sample.share")
                if notice:
                    self.assertEqual(payload["raw_action"]["params"]["next"]["entry_target"],
                                     payload["entry_target"])
        nested = run(dict(valid, entry_target={"type": "scene", "scene_key": "entry.wrong",
                                                "route": "/s/entry.wrong"}), True)
        self.assertTrue(nested["ok"])
        self.assertNotIn("entry.wrong", str(nested))
        window.groups_id = {12}
        self.assertFalse(execution_result_succeeded(run(valid, True)))
        env.user = types.SimpleNamespace(groups_id={12})
        self.assertTrue(execution_result_succeeded(run(valid, True)))
        reload = {"type": "ir.actions.client", "tag": "reload"}
        result = run(reload, True)
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["result"]["raw_action"]["params"]["next"], reload)
        self.assertEqual(result["data"]["effect"]["type"], "reload_record")

    def test_auxiliary_action_identity_survives_the_final_scene_envelope(self):
        module = _load_handler()
        from odoo.addons.smart_core.handlers.ui_contract_v2_authority import resolve_scene_delivery_envelope

        window = _WindowAction()
        window.get_external_id = lambda: {338: "sample.share"}
        windows = _WindowActionModel(window)
        windows.sudo = lambda: windows  # metadata lookup in the real envelope
        server = _Action("x.parent")
        env = _Env({"ir.actions.act_window": windows, "ir.actions.server": _ActionModel(server)})
        handler = module.ExecuteButtonHandler(env=env, context={})
        for menu in ({}, {"menu_id": 809, "menuXmlId": "sample.foreign", "menu_xmlid": "sample.foreign"}):
            for notice in (False, True):
                with self.subTest(menu=menu, notice=notice):
                    raw = dict(window.read()[0], res_id=71, **menu)
                    server.result = ({"type": "ir.actions.client", "tag": "display_notification",
                                      "params": {"message": "Continue", "next": raw}}
                                     if notice else raw)
                    result = handler._run_server_action({"server_action_id": 7}, model="x.parent", res_ids=[2])
                    self.assertTrue(result["ok"])
                    action = result["data"]["result"]["raw_action"]
                    final = action["params"]["next"] if notice else action
                    target = final["entry_target"]
                    refs = target["compatibility_refs"]
                    envelope, error = resolve_scene_delivery_envelope(
                        env, [], {"scene_key": target["scene_key"]}, lambda code, message: (code, message),
                        action_id=refs["action_id"], menu_id=refs.get("menu_id", 0),
                        model=refs["model"], view_type="form",
                    )
                    self.assertIsNone(error)
                    self.assertEqual(envelope["admission"]["reasonCode"], "NATIVE_DELEGATE_VALID")
                    self.assertEqual(target["scene_key"], "entry.sample.share")
                    self.assertEqual(result["data"]["effect"]["target"]["entry_target"], target)
                    for carrier in (final, refs, target["record_entry"]):
                        self.assertFalse(set(carrier) & {"menu_id", "menuId", "menu_xmlid", "menuXmlId"})

    def test_server_action_navigation_result_has_entry_target(self):
        module = _load_handler()
        action = _Action(
            "x.model",
            result={
                "type": "ir.actions.act_window",
                "id": 44,
                "menu_id": 389,
                "res_model": "x.model",
                "view_mode": "tree,form",
            },
        )
        env = _Env({"ir.actions.server": _ActionModel(action)})
        handler = module.ExecuteButtonHandler(env=env, context={})

        result = handler._run_server_action({"server_action_id": 7}, model="x.model", res_ids=[1])

        self.assertTrue(result["ok"])
        raw_action = result["data"]["result"]["raw_action"]
        self.assertEqual(raw_action["entry_target"]["type"], "compatibility")
        self.assertEqual(raw_action["entry_target"]["route"], "/a/44")
        self.assertEqual(raw_action["entry_target"]["compatibility_refs"]["menu_id"], 389)
        self.assertEqual(result["data"]["result"]["entry_target"], raw_action["entry_target"])
        self.assertEqual(result["data"]["effect"]["target"]["kind"], "entry_target")

    def test_invalid_record_id_returns_bad_request(self):
        module = _load_handler()
        handler = module.ExecuteButtonHandler(
            env=_Env({}),
            params={"model": "x.model", "record_id": ["bad"], "button": {"name": "action_confirm"}},
            context={"trace_id": "trace"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 400)
        self.assertEqual(result["error"]["message"], "record_id 无效")
        self.assertEqual(result["meta"]["trace_id"], "trace")

    def test_multiple_record_ids_are_denied_before_contract_authority_is_reused(self):
        module = _load_handler()
        handler = module.ExecuteButtonHandler(
            env=_Env({"x.model": _ButtonModel()}),
            payload={
                "params": {
                    "model": "x.model",
                    "record_id": [3, 4],
                    "button": _authority_button(),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        handler._load_current_action_contract = lambda **_kwargs: self.fail(
            "multi-record requests must be rejected before one record is used as authority"
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["message"], "ACTION_CONTRACT_SINGLE_RECORD_REQUIRED")

    def test_collection_requires_fresh_authority_for_every_record(self):
        for denial in (None, 'undeclared', 'second_record', 'missing_record'):
            with self.subTest(denial=denial):
                module = _load_handler()
                records = _Recordset()
                records.ids = [3] if denial == 'missing_record' else [3, 4]
                env = _Env({'x.model': _ButtonModel(records)})
                env.cr = types.SimpleNamespace(savepoint=nullcontext)
                button = dict(_authority_button(method='shared_action'), execution_scope='recordset')
                handler = module.ExecuteButtonHandler(env=env, payload={
                    'params': {'model': 'x.model', 'res_id': [3, 4], 'button': button},
                    'meta': {'action_id': 41, 'menu_id': 51},
                }, context={})
                seen = []

                def contract(**kwargs):
                    seen.append(kwargs['record_id'])
                    self.assertEqual(kwargs['view_type'], 'tree')
                    value = _authorized_contract(method='shared_action',
                        disabled=denial == 'second_record' and kwargs['record_id'] == 4)
                    if denial != 'undeclared':
                        value['actionContract']['actionRuleList'][0]['executionScope'] = 'recordset'
                    return value

                handler._load_current_action_contract = contract
                result = handler.handle()
                self.assertEqual(result['ok'], denial is None)
                self.assertEqual(records.method_calls, 1 if denial is None else 0)
                self.assertEqual(seen, [3] if denial == 'undeclared' else [3, 4])

    def test_native_tree_toolbar_record_action_uses_tree_authority(self):
        module = _load_handler()
        records = _Recordset()
        env = _Env({"x.model": _ButtonModel(records)})
        handler = module.ExecuteButtonHandler(
            env=env,
            payload={
                "params": {
                    "model": "x.model",
                    "res_id": 3,
                    "button": _authority_button(
                        method="shared_action",
                        source_channel="native_tree_toolbar_action",
                        execution_scope="record",
                    ),
                },
                "meta": {"action_id": 41, "menu_id": 51},
            },
            context={"trace_id": "trace"},
        )
        seen = []

        def contract(**kwargs):
            seen.append(kwargs["view_type"])
            return _authorized_contract(
                method="shared_action",
                source_channel="native_tree_toolbar_action",
                execution_scope="record",
            )

        handler._load_current_action_contract = contract
        result = handler.handle()

        self.assertTrue(result["ok"])
        self.assertEqual(seen, ["tree"])
        self.assertEqual(records.method_calls, 1)

    def test_legacy_server_action_request_without_contract_authority_is_denied(self):
        module = _load_handler()
        handler = module.ExecuteButtonHandler(
            env=_Env({"x.model": _ButtonModel()}),
            params={
                "model": "x.model",
                "record_id": 3,
                "button": {"name": "missing_method", "server_action_id": "bad"},
            },
            context={"trace_id": "trace"},
        )

        result = handler.handle()

        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], 403)
        self.assertEqual(result["error"]["message"], "ACTION_CONTRACT_AUTHORITY_MISSING")


class RelationActionOriginTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'core/relation_action_authority.py'
        spec = importlib.util.spec_from_file_location('relation_action_authority_test_target', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.validate = module.validate_relation_action_origin
        self.calls = []
        calls = self.calls
        class Parent:
            _name = 'x.parent'
            _fields = {'lines': types.SimpleNamespace(type='one2many', comodel_name='x.child')}
            ids = [3]
            def browse(self, record_id):
                calls.append(('browse', record_id))
                return self
            def exists(self): return self
            def check_access_rights(self, mode): calls.append(('acl', mode))
            def check_access_rule(self, mode): calls.append(('rule', mode))
            def check_field_access_rights(self, mode, names): calls.append(('fields', mode, names))
            def __getitem__(self, name): return types.SimpleNamespace(ids=self.ids)
        self.parent = Parent()
        self.origin = dict(model='x.parent', record_id=2, field='lines', occurrence_key='lines-1',
            source={'kind': 'menu', 'action_id': 41, 'menu_id': 51}, context={},
            target={'model': 'x.child', 'action_id': 42, 'menu_id': 52})
        from copy import deepcopy
        self.proof = deepcopy(self.origin)
        self.entry = dict(model='x.child', can_read=True, can_open=True)
        self.contract = {'statusContract': {'globalStatus': {'effectiveRecordCapabilities': {'read': True}}},
                         'layoutContract': {'containerTree': [{'type': 'field', 'name': 'lines', 'fieldInfo': {'relation_origin': self.proof}}]}}

    def run_origin(self, origin=None, entry_error=''):
        return self.validate({'x.parent': self.parent}, self.origin if origin is None else origin,
                             model='x.child', record_id=3, load_contract=lambda **kw: self.contract,
                             validate_entry=lambda source, parent: not entry_error)

    def test_current_parent_and_field_access_checked(self):
        self.run_origin()
        self.assertEqual(self.calls, [('browse', 2), ('acl', 'read'), ('rule', 'read'), ('fields', 'read', ['lines'])])

    def test_incomplete_or_mismatched_origin_is_denied(self):
        for patch in ({'record_id': 0}, {'record_id': True}, {'source': {'kind': 'menu', 'action_id': 41, 'menu_id': 0}}, {'field': 'other'}):
            with self.subTest(patch=patch), self.assertRaises(ValueError): self.run_origin({**self.origin, **patch})
        with self.assertRaisesRegex(ValueError, 'ENTRY_DENIED'): self.run_origin(entry_error='DENIED')
        self.parent._fields = {'lines': types.SimpleNamespace(type='char', comodel_name='x.child')}
        with self.assertRaisesRegex(ValueError, 'FIELD_MISMATCH'): self.run_origin()

    def test_removed_link_is_not_an_execution_authority(self):
        self.parent.ids = [99]
        with self.assertRaisesRegex(ValueError, 'RECORD_MISMATCH'): self.run_origin()

    def test_revoked_acl_or_open_contract_is_denied(self):
        field_info = self.contract['layoutContract']['containerTree'][0]['fieldInfo']
        field_info.pop('relation_origin')
        with self.assertRaisesRegex(ValueError, 'OPEN_NOT_AUTHORIZED'): self.run_origin()
        field_info['relation_origin'] = self.proof
        self.parent.check_access_rule = lambda _mode: (_ for _ in ()).throw(PermissionError('revoked'))
        with self.assertRaises(PermissionError): self.run_origin()

    def test_hidden_or_nested_occurrence_does_not_grant_access(self):
        node = self.contract['layoutContract']['containerTree'][0]
        node['modifiers'] = {'invisible': True}
        with self.assertRaisesRegex(ValueError, 'OPEN_NOT_AUTHORIZED'): self.run_origin()
        node.pop('modifiers')
        self.contract['layoutContract'] = {'containerTree': [{'type': 'field', 'name': 'other', 'children': [node]}]}
        with self.assertRaisesRegex(ValueError, 'OPEN_NOT_AUTHORIZED'): self.run_origin()


    def test_handler_uses_delivered_entry_and_retains_child_action_verdict(self):
        from unittest.mock import patch
        module = _load_handler()
        child_contract = _authorized_contract()
        handler = _authority_handler(module, child_contract)
        handler.env = {'x.parent': self.parent}
        handler.payload['meta'] = {'relation_origin': self.origin}
        handler._load_current_action_contract = lambda **kw: self.contract if kw['model'] == 'x.parent' else child_contract
        result = {'ok': True, 'data': {'allowed': True, 'action_id': 41, 'menu_id': 51, 'model': 'x.parent'}}
        route_module = types.ModuleType('odoo.addons.smart_core.handlers.route_authority_validate')
        def validate_entry(handler, source, parent):
            return result['ok'] and result['data'] == {
                'allowed': True, 'action_id': source['action_id'], 'menu_id': source['menu_id'],
                'model': parent._name,
            }
        route_module.RouteAuthorityValidateHandler = types.SimpleNamespace(_validate_relation_parent_entry=validate_entry)
        def authorize():
            return handler._authorize_contract_action(_authority_button(), model='x.child', record_id=3,
                                                      method_name='action_confirm', button_type='object')
        with patch.dict(sys.modules, {route_module.__name__: route_module}):
            authorize()
            for key, value in (('allowed', False), ('menu_id', 99), ('model', 'x.other'), ('action_id', 99)):
                original = result['data'][key]
                result['data'][key] = value
                with self.subTest(key=key), self.assertRaisesRegex(module.AccessError, 'ENTRY_DENIED'): authorize()
                result['data'][key] = original
            child_contract['actionContract']['actionRuleList'][0]['entitlementEvaluated'] = False
            with self.assertRaises(module.AccessError): authorize()


class WorkItemActionOriginTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / 'core/work_item_action_authority.py'
        spec = importlib.util.spec_from_file_location('work_item_authority_test_target', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.validate = module.validate_work_item_action_origin
        self.request_mode = module.work_item_request_access_mode

    def test_optional_reason_requires_explicit_declaration(self):
        parse = _load_handler()._read_action_params
        prompt = {"requires_reason": False, "reason_input": {"label": "Opinion"}}
        rule = {"presentation": prompt}
        supplied = {"action_params": {"reason": "Checked totals"}}
        self.assertEqual(parse({}, rule), ({}, ""))
        self.assertEqual(parse(supplied, rule), (supplied["action_params"], ""))
        for partial in ({}, {"requires_reason": False}, {"reason_input": prompt["reason_input"]}):
            self.assertTrue(parse(supplied, {"presentation": partial})[1])
        self.assertTrue(parse({"action_params": {"reason": []}}, rule)[1])
        self.assertTrue(parse({"action_params": {"another": "x"}}, rule)[1])
        for required in ({"required_params": ["reason"]}, {"requires_reason": True}):
            self.assertTrue(parse({}, {**rule, **required})[1])
            self.assertTrue(parse({"action_params": {"reason": " "}}, {**rule, **required})[1])

    def test_request_mode_revalidates_target_and_preserves_other_intents(self):
        payload = {'params': {'model': 'x.record', 'res_id': 7, 'button': {'type': 'object', 'name': 'validate_tier'}},
                   'meta': {'work_item_origin': {'source': 'tier.review', 'id': 3}}}
        calls = []
        def authorize(origin, **target):
            calls.append((origin, target))
            return {'allowed': True, 'record_access_mode': 'read'}
        self.assertEqual(self.request_mode('execute_button', payload, authorize=authorize), 'read')
        self.assertEqual(calls[0][1], {'model': 'x.record', 'record_id': 7, 'method_name': 'validate_tier'})
        self.assertIsNone(self.request_mode('api.data', payload, authorize=authorize))
        self.assertIsNone(self.request_mode('execute_button', {'params': payload['params']}, authorize=authorize))
        self.assertEqual(len(calls), 1)

    def test_request_mode_rejects_ambiguous_target_before_provider(self):
        good = {'model': 'x.record', 'res_id': 7, 'button': {'type': 'object', 'name': 'validate_tier'}}
        for patch in ({'res_ids': [7, 8]}, {'ids': [8]}, {'id': 8}, {'res_id': True},
                      {'model': ''}, {'button': {'type': 'server', 'name': 'validate_tier'}},
                      {'button': {'type': 'object', 'name': ''}}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.request_mode('execute_button', {'params': {**good, **patch},
                    'meta': {'work_item_origin': {'source': 'tier.review', 'id': 3}}},
                    authorize=lambda *a, **kw: self.fail('ambiguous target must not reach provider'))

    def test_predispatch_uses_fresh_read_grant_without_changing_default_write_acl(self):
        import ast
        from unittest.mock import Mock
        path = Path(__file__).resolve().parents[1] / 'security/intent_permission.py'
        nodes = [n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name in {'check_intent_permission', 'check_intent_target_permission'}]
        class Model(Mock):
            _name = "x.record"
            _sc_read_scoped_button_methods = ("action_enable_for_company",)
            _sc_readonly_navigation_button_methods = ("action_open_project_partner_rows",)

        model = Model()
        acl_path = path.parents[1] / "core/native_action_permission.py"
        acl_spec = importlib.util.spec_from_file_location("native_button_acl_test", acl_path)
        acl = importlib.util.module_from_spec(acl_spec)
        acl_spec.loader.exec_module(acl)
        params_path = path.parents[1] / "core/request_params.py"
        params_spec = importlib.util.spec_from_file_location("button_request_params_test", params_path)
        request_params = importlib.util.module_from_spec(params_spec)
        params_spec.loader.exec_module(request_params)
        env = types.SimpleNamespace(context={})
        user = types.SimpleNamespace(id=37)
        hook = Mock(return_value={'allowed': True, 'record_access_mode': 'read'})
        namespace = {'AccessError': PermissionError, 'MissingError': LookupError,
            'get_user_from_token': lambda: user, '_sync_authenticated_identity': lambda *a: env,
            '_permission_env_for_params': lambda *a: (env, user, None),
            '_param_value': lambda p, key: p.get(key, p.get('params', {}).get(key)),
            'nested_params': lambda p: p.get('params', p), 'access_mode_for_intent': lambda *a, **kw: 'write', 'work_item_request_access_mode': self.request_mode,
            'call_extension_hook_first': hook, '_resolve_model': lambda *a: model,
            '_is_ui_only_config_intent': lambda *a: False, '_model_acl_policy': lambda *a, **kw: {},
            '_record_ids': lambda *a: [], '_capability_key': lambda *a: '', '_find_capability': lambda *a: None,
            'button_access_mode': acl.button_access_mode,
            'BUSINESS_CONFIG_COMPILE_CONTEXT': request_params.BUSINESS_CONFIG_COMPILE_CONTEXT,
            'BUSINESS_CONFIG_COMPILE_AUTHORITY': request_params.BUSINESS_CONFIG_COMPILE_AUTHORITY,
            'authorize_intent': Mock()}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), 'exec'), namespace)
        payload = {'intent': 'execute_button', 'params': {'model': 'x.record', 'res_id': 7,
            'button': {'type': 'object', 'name': 'validate_tier'}}, 'meta': {'work_item_origin': {'source': 'tier.review', 'id': 3}}}
        ctx = types.SimpleNamespace(params=payload, user=user, principal=None)
        self.assertTrue(namespace['check_intent_permission'](ctx))
        model.check_access_rights.assert_called_once_with('read')
        model.reset_mock()
        hook.return_value = False
        with self.assertRaises(PermissionError): namespace['check_intent_permission'](ctx)
        model.check_access_rights.assert_not_called()
        payload.pop('meta')
        self.assertTrue(namespace['check_intent_permission'](ctx))
        model.check_access_rights.assert_called_once_with('write')
        for method in ('action_open_project_partner_rows', 'action_enable_for_company'):
            with self.subTest(method=method):
                model.reset_mock()
                payload['params']['button']['name'] = method
                self.assertTrue(namespace['check_intent_permission'](ctx))
                model.check_access_rights.assert_called_once_with('read')
        model.reset_mock()
        payload['params']['button']['type'] = 'server'
        self.assertTrue(namespace['check_intent_permission'](ctx))
        model.check_access_rights.assert_called_once_with('write')

    def run_origin(self, origin, authorize):
        return self.validate(origin, model='x.record', record_id=7, method_name='validate_tier', authorize=authorize)

    def test_valid_origin_rechecks_exact_target_each_time(self):
        calls = []
        def authorize(origin, **target):
            calls.append((origin, target))
            return len(calls) == 1
        self.run_origin({'source': 'review', 'id': 3}, authorize)
        with self.assertRaisesRegex(ValueError, 'NOT_AUTHORIZED'):
            self.run_origin({'source': 'review', 'id': 3}, authorize)
        self.assertEqual(calls[0][1], {'model': 'x.record', 'record_id': 7, 'method_name': 'validate_tier'})

    def test_malformed_origin_never_reaches_provider(self):
        for origin in (None, {}, {'source': 'review', 'id': True}, {'source': 'review', 'id': '3'},
                       {'source': '', 'id': 3}, {'source': 'review', 'id': -1}, {'source': 'review', 'id': 3, 'allowed': True}):
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, 'ORIGIN_INVALID'):
                self.run_origin(origin, lambda *a, **kw: self.fail('must not call provider'))

    def test_only_explicit_provider_authority_is_accepted(self):
        for response in (None, False, 1, 'true', {'allowed': True}):
            with self.subTest(response=response), self.assertRaisesRegex(ValueError, 'NOT_AUTHORIZED'):
                self.run_origin({'source': 'review', 'id': 3}, lambda *a, **kw: response)

    def test_missing_target_cannot_be_authorized_by_provider(self):
        for model, record_id in (('', 7), ('x.record', 0), ('x.record', True)):
            with self.assertRaisesRegex(ValueError, 'TARGET_INVALID'):
                self.validate({'source': 'review', 'id': 3}, model=model, record_id=record_id,
                              method_name=None, authorize=lambda *a, **kw: True)

    def test_contract_cannot_forge_validated_access_level(self):
        module = _load_handler()
        model = _ButtonModel()
        handler = module.ExecuteButtonHandler(env=_Env({'x.model': model}), payload={
            'params': {'model': 'x.model', 'record_id': 3, 'button': _authority_button(method='shared_action')},
            'meta': {'action_id': 41, 'menu_id': 51, 'record_access_mode': 'read'},
        })
        contract = _authorized_contract(method='shared_action')
        contract['actionContract']['actionRuleList'][0]['_validated_work_item_access_mode'] = 'read'
        contract['actionContract']['actionRuleList'][0]['_validated_work_item_origin'] = ('tier.review', 101)
        handler.context['_validated_work_item_origin'] = ('tier.review', 103)
        from unittest.mock import Mock
        with_context = Mock(return_value=model.recordset)
        model.recordset.with_context = with_context
        handler._load_current_action_contract = lambda **kw: contract
        result = handler.handle()
        self.assertTrue(result['ok'], result)
        self.assertEqual(model.access_modes, ['write'])
        self.assertIsNone(with_context.call_args.args[0].get('_validated_work_item_origin'))

    def test_record_access_level_must_come_from_exact_backend_grant(self):
        for mode in ('read', 'write'):
            self.assertEqual(self.run_origin({'source': 'review', 'id': 3},
                lambda *a, **kw: {'allowed': True, 'record_access_mode': mode}), mode)
        self.assertEqual(self.run_origin({'source': 'review', 'id': 3}, lambda *a, **kw: True), 'write')
        for grant in ({'allowed': True, 'record_access_mode': 'sudo'},
                      {'allowed': 1, 'record_access_mode': 'read'},
                      {'allowed': True, 'record_access_mode': 'read', 'skip_acl': True}):
            with self.assertRaisesRegex(ValueError, 'NOT_AUTHORIZED'):
                self.run_origin({'source': 'review', 'id': 3}, lambda *a, **kw: grant)


class ReviewWorkItemOriginTest(unittest.TestCase):
    def setUp(self):
        import ast
        path = Path(__file__).resolve().parents[2] / 'smart_construction_core/services/review_work_item_service.py'
        module = ast.parse(path.read_text())
        declarations = [
            node for node in module.body
            if (
                isinstance(node, ast.FunctionDef) and node.name in {'authorize_review_origin', '_review_grant'}
            ) or (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id in {'_REVIEW_DECISION_METHODS', '_DEFAULT_REVIEW_DECISION_METHODS'}
                    for target in node.targets
                )
            )
        ]
        self.scope_allowed = True
        namespace = {'record_in_business_scope': lambda *a: (self.scope_allowed, {})}
        exec(compile(ast.Module(body=declarations, type_ignores=[]), str(path), 'exec'), namespace)
        self.authorize = namespace['authorize_review_origin']
        self.review = types.SimpleNamespace(id=3, model='x.record', res_id=7, status='pending', reviewer_ids=types.SimpleNamespace(ids=[34]))
        self.review.exists = lambda: self.review
        self.review.sequence = 1
        self.review._sc_current_eligible_reviewers = lambda: self.review.reviewer_ids
        company = object()
        self.access = []
        self.record = types.SimpleNamespace(_fields={'company_id': True, 'review_ids': True}, company_id=company,
            review_ids=types.SimpleNamespace(ids=[3]), can_review=True, validation_status='pending',
            _get_sequences_to_approve=lambda user: [1],
            check_access_rights=lambda mode: self.access.append(('acl', mode)),
            check_access_rule=lambda mode: self.access.append(('rule', mode)))
        self.record.exists = lambda: self.record
        review, record = self.review, self.record
        class Env:
            uid = 34
            context = {}
            def __contains__(self, name): return name == 'x.record'
            def __getitem__(self, name):
                target = review if name == 'tier.review' else record
                model = types.SimpleNamespace(browse=lambda _id: target)
                model.sudo = lambda: model
                return model
        self.env = Env()
        self.env.company = company
        self.env.user = types.SimpleNamespace(id=34)

    def check_origin(self, **kwargs):
        return self.authorize(self.env, {'source': 'tier.review', 'id': 3}, model='x.record', record_id=7, **kwargs)

    def test_assigned_review_requires_record_acl_rules_and_current_scope(self):
        self.assertIs(self.check_origin(method_name='validate_tier'), True)
        self.assertEqual(self.access, [('acl', 'read'), ('rule', 'read')])
        self.scope_allowed = False
        self.assertIs(self.check_origin(method_name='validate_tier'), False)

    def test_wrong_actor_or_expired_review_is_denied(self):
        self.env.uid = 35
        self.assertIs(self.check_origin(), False)
        self.env.uid = 34
        self.review.status = 'approved'
        self.assertIs(self.check_origin(), False)

    def test_wrong_target_or_company_is_denied(self):
        self.review.res_id = 8
        self.assertIs(self.check_origin(), False)
        self.review.res_id = 7
        self.record.company_id = object()
        self.assertIs(self.check_origin(), False)

    def test_review_origin_cannot_authorize_other_business_actions(self):
        self.assertIs(self.check_origin(method_name='action_done'), False)
        self.assertIs(self.check_origin(method_name='reject_tier'), True)

    def test_current_review_membership_and_can_review_are_required(self):
        self.record.can_review = False
        self.assertIs(self.check_origin(), False)
        self.record.can_review = True
        self.record.review_ids.ids = [4]
        self.assertIs(self.check_origin(), False)


if __name__ == "__main__":
    unittest.main()
