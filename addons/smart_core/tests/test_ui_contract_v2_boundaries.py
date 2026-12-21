# -*- coding: utf-8 -*-
import ast
import datetime
import hashlib
import importlib.util
import json
import subprocess
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch


class _BaseIntentHandler:
    def __init__(self, env=None, su_env=None, request=None, params=None, context=None, payload=None):
        self.env = env
        self.su_env = su_env
        self.request = request
        self.params = params or {}
        self.context = context or {}
        self.payload = payload or {}


class _ForbiddenPreferenceModel:
    """Any access proves V2 re-applied a stored personal list preference."""

    def __getattr__(self, name):
        raise AssertionError(f"ui.contract.v2 must not read stored user preferences: {name}")


def _install_module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


class _ElementWrapper:
    def __init__(self, element):
        self._element = element
        self.tag = element.tag
        self.attrib = element.attrib

    def get(self, key, default=None):
        return self._element.get(key, default)

    def xpath(self, expr):
        if not expr.startswith(".//"):
            return []
        tag = expr[3:]
        attr = None
        if "[@" in tag and tag.endswith("]"):
            tag, attr = tag[:-1].split("[@", 1)
        rows = []
        for item in self._element.iter(tag):
            if attr and item.get(attr) is None:
                continue
            rows.append(_ElementWrapper(item))
        return rows


def _install_lxml_shim():
    if "lxml" in sys.modules:
        return
    try:
        import lxml  # noqa: F401
        return
    except Exception:
        pass

    etree = types.SimpleNamespace()
    etree._Element = _ElementWrapper
    etree.fromstring = lambda raw: _ElementWrapper(ET.fromstring(raw.decode("utf-8") if isinstance(raw, bytes) else raw))
    etree.tostring = lambda node, encoding="unicode": ET.tostring(node._element, encoding=encoding)
    lxml_mod = types.ModuleType("lxml")
    lxml_mod.etree = etree
    sys.modules["lxml"] = lxml_mod
    sys.modules["lxml.etree"] = etree


def _load_handler():
    _install_lxml_shim()
    # This suite verifies the dependency module's AST fallback when the Odoo
    # safe_eval package is unavailable.  Another standalone test may have
    # installed a process-global shim that returns {} for every expression;
    # discard only that shim so the result does not depend on discovery order.
    stale_safe_eval = sys.modules.get("odoo.tools.safe_eval")
    if stale_safe_eval is not None and getattr(stale_safe_eval, "__spec__", None) is None:
        sys.modules.pop("odoo.tools.safe_eval", None)
    root = Path(__file__).resolve().parents[1]
    shared_assembler_name = (
        "odoo.addons.smart_core.core.unified_page_contract_v2_assembler"
    )
    shared_assembler = sys.modules.get(shared_assembler_name)
    _install_module("odoo")
    _install_module("odoo.addons")
    smart_core_mod = _install_module("odoo.addons.smart_core")
    handlers_mod = _install_module("odoo.addons.smart_core.handlers")
    core_mod = _install_module("odoo.addons.smart_core.core")
    utils_mod = _install_module("odoo.addons.smart_core.utils")
    app_config_mod = _install_module("odoo.addons.smart_core.app_config_engine")
    services_mod = _install_module("odoo.addons.smart_core.app_config_engine.services")
    assemblers_mod = _install_module("odoo.addons.smart_core.app_config_engine.services.assemblers")
    dispatchers_mod = _install_module("odoo.addons.smart_core.app_config_engine.services.dispatchers")
    smart_core_mod.__path__ = [str(root)]
    handlers_mod.__path__ = [str(root / "handlers")]
    core_mod.__path__ = [str(root / "core")]
    utils_mod.__path__ = [str(root / "utils")]
    app_config_mod.__path__ = [str(root / "app_config_engine")]
    services_mod.__path__ = [str(root / "app_config_engine" / "services")]
    assemblers_mod.__path__ = [str(root / "app_config_engine" / "services" / "assemblers")]
    dispatchers_mod.__path__ = [str(root / "app_config_engine" / "services" / "dispatchers")]

    _install_module("odoo.addons.smart_core.core.base_handler", BaseIntentHandler=_BaseIntentHandler)
    _install_module(
        "odoo.addons.smart_core.core.intent_router",
        execute_nested_intent=lambda *args, **kwargs: {
            "ok": False,
            "error": {"code": 501, "message": "nested intent not configured in standalone boundary test"},
        },
    )
    _install_module(
        "odoo.addons.smart_core.utils.extension_hooks",
        call_extension_hook_first=lambda *args, **kwargs: None,
        call_extension_hook_first_compatible=lambda *args, **kwargs: None,
    )
    _install_module(
        "odoo.addons.smart_core.core.scene_provider",
        load_scenes_from_db_or_fallback=lambda *args, **kwargs: {
            "scenes": [{"key": "workspace.home", "title": "Home"}]
        },
    )
    captured = {}

    def _assemble_unified_page_contract_v2(source, *args, **kwargs):
        captured["assembler_source"] = dict(source or {})
        captured["scene_envelope"] = deepcopy(kwargs.get("scene_envelope"))
        return {"pageInfo": {}, "meta": {}}

    def _project_runtime_business_actions(contract, *, work_item=False):
        captured["runtime_business_actions_projected"] = True
        return contract

    def _hydrate_final_action_modifier_status(contract, *, record_id=None):
        captured["final_action_modifier_status_hydrated"] = True
        return contract

    def _hydrate_final_layout_modifier_status(contract):
        captured["final_layout_modifier_status_hydrated"] = True
        return contract

    # The projection module imports the container column declarer from the real
    # assembler, so the stub borrows that function object from the real source
    # instead of re-implementing (and drifting from) the declaration rule.
    real_assembler_name = "odoo.addons.smart_core.core._real_unified_page_contract_v2_assembler"
    real_assembler_spec = importlib.util.spec_from_file_location(
        real_assembler_name, root / "core/unified_page_contract_v2_assembler.py"
    )
    real_assembler = importlib.util.module_from_spec(real_assembler_spec)
    sys.modules[real_assembler_name] = real_assembler
    real_assembler_spec.loader.exec_module(real_assembler)

    _install_module(
        shared_assembler_name,
        CONTRACT_VERSION="2.0",
        _native_view_identity_for=real_assembler._native_view_identity_for,
        assemble_unified_page_contract_v2=_assemble_unified_page_contract_v2,
        hydrate_final_action_modifier_status=_hydrate_final_action_modifier_status,
        hydrate_final_layout_modifier_status=_hydrate_final_layout_modifier_status,
        project_runtime_business_actions=_project_runtime_business_actions,
        project_workflow_action_semantics=lambda contract: contract,
        rebind_native_occurrence_identities=real_assembler.rebind_native_occurrence_identities,
        requested_view_type_matches=real_assembler.requested_view_type_matches,
        requested_view_renderer_supported=real_assembler.requested_view_renderer_supported,
        align_collection_import_with_effective_create=real_assembler.align_collection_import_with_effective_create,
        declare_container_columns=real_assembler.declare_container_columns,
        declared_container_columns=real_assembler.declared_container_columns,
    )

    def _trim_unified_page_contract_v2(contract, **kwargs):
        captured["trim_kwargs"] = kwargs
        return {"contract": contract, "trim_kwargs": kwargs}

    _install_module(
        "odoo.addons.smart_core.core.unified_page_contract_v2_client",
        MOBILE_CLIENT_TYPES={"wx_mini", "harmony_h5"},
        resolve_client_type=lambda headers, params: "wx_mini",
        resolve_delivery_profile=lambda client_type, params=None: "mobile_compact",
        trim_unified_page_contract_v2=_trim_unified_page_contract_v2,
    )

    for module_name, rel_path in (
        ("odoo.addons.smart_core.core.intent_execution_result", "core/intent_execution_result.py"),
        ("odoo.addons.smart_core.core.request_params", "core/request_params.py"),
    ):
        sys.modules.pop(module_name, None)
        spec = importlib.util.spec_from_file_location(module_name, root / rel_path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

    class _UiContractHandler(_BaseIntentHandler):
        def handle(self, payload=None, ctx=None):
            captured.setdefault("ui_payloads", []).append(dict(payload or {}))
            return {
                "ok": True,
                "data": {
                    "model": "res.partner",
                    "view_type": "form",
                    "data": {"record": {"id": 42, "name": "ACME"}},
                },
                "meta": {},
            }

    _install_module("odoo.addons.smart_core.handlers.ui_contract", UiContractHandler=_UiContractHandler)

    class _ActionDispatcher:
        def __init__(self, env, su_env, *, requested_form_only=False):
            self.env = env
            self.su_env = su_env

        def dispatch(self, payload):
            captured.setdefault("native_form_payloads", []).append(dict(payload or {}))
            requested_view_type = str(
                payload.get("view_type") or "form"
            ).strip().lower()
            result = {
                "model": payload.get("model") or "res.partner",
                "view_type": requested_view_type,
                "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
                "views": {
                    requested_view_type: (
                        {"layout": [{
                            "type": "field", "name": "name",
                            "native_locator": "form/field[name=name]",
                            "occurrence_index": 1, "source_position": 0,
                        }]}
                        if requested_view_type == "form"
                        else {
                            "columns": ["name"],
                            "columns_schema": [{
                                "name": "name", "label": "Name",
                                "type": "char", "widget": "char",
                            }],
                            "header_buttons": [],
                            "row_actions": [],
                        }
                    ),
                },
                "data": {"record": {"id": 42, "name": "ACME"}},
            }
            if payload.get("action_id") == 949:
                result["view_ids_by_type"] = {"form": 1503}
            return result, {"view": "native-form-test"}

    _install_module(
        "odoo.addons.smart_core.app_config_engine.services.dispatchers.action_dispatcher",
        ActionDispatcher=_ActionDispatcher,
    )

    class _PageAssembler:
        def __init__(self, env, su_env):
            self.env = env
            self.su_env = su_env

        def apply_runtime_record_overlay(self, ui_data, **kwargs):
            captured.setdefault("record_overlays", []).append(dict(kwargs))
            return ui_data

        def ensure_native_view_identity(self, contract, **_kwargs):
            views = contract.get("views") if isinstance(contract, dict) else {}
            view = (views.get("tree") if isinstance(views, dict) else None) or {}
            return view.get("viewIdentity") or view.get("view_identity") or {}

    _install_module(
        "odoo.addons.smart_core.app_config_engine.services.assemblers.page_assembler",
        PageAssembler=_PageAssembler,
    )

    class _PreviewAccessDenied(Exception):
        pass

    # Same reason: the handler resolves the projection locale through the real
    # helper, so the stub borrows the real function object.
    preview_odoo = sys.modules.setdefault("odoo", types.ModuleType("odoo"))
    if not hasattr(preview_odoo, "api"):
        preview_odoo.api = types.SimpleNamespace()
    real_preview_name = "odoo.addons.smart_core.handlers._real_ui_contract_preview"
    real_preview_spec = importlib.util.spec_from_file_location(
        real_preview_name, root / "handlers/ui_contract_preview.py"
    )
    real_preview = importlib.util.module_from_spec(real_preview_spec)
    sys.modules[real_preview_name] = real_preview
    real_preview_spec.loader.exec_module(real_preview)

    _install_module(
        "odoo.addons.smart_core.handlers.ui_contract_preview",
        PreviewAccessDenied=_PreviewAccessDenied,
        build_projection_environments=lambda env, su_env, params, projection_context: (env, su_env),
        authenticated_projection_locale=real_preview.authenticated_projection_locale,
    )

    module_name = "odoo.addons.smart_core.handlers.ui_contract_v2"
    sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location(module_name, root / "handlers" / "ui_contract_v2.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    module._captured = captured
    original_params = module.UiContractV2Handler._params

    def params_with_current_protocol(handler, payload):
        params = dict(original_params(handler, payload))
        params.setdefault('client_type', 'web_pc')
        params.setdefault('accepted_contract_versions', ['2.7.x'])
        return params

    module.UiContractV2Handler._params = params_with_current_protocol
    # The handler imports its stubs eagerly. Restore the shared module before
    # returning to the test process so later test files that lazily import the
    # canonical assembler cannot receive this fixture-only projection stub.
    sys.modules[shared_assembler_name] = shared_assembler or real_assembler
    return module


def _load_frozen_projection(revision="cb6e276115cf3f8a3e7605362e869bf211a7a021"):
    repository = Path(__file__).resolve().parents[3]
    relative_path = "addons/smart_core/handlers/ui_contract_v2_projection.py"
    source = subprocess.check_output(
        ["git", "show", "%s:%s" % (revision, relative_path)],
        cwd=repository,
        text=True,
    )
    expected_sha256 = "97df397d74ed5e4950e7446b3907e789475cad790f5ef5a635836da1a4b75e03"
    actual_sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if actual_sha256 != expected_sha256:
        raise AssertionError(
            "frozen cb6e276 projection source drifted: %s" % actual_sha256
        )
    module_name = "odoo.addons.smart_core.handlers.ui_contract_v2_projection_frozen_cb6e276"
    module = types.ModuleType(module_name)
    module.__file__ = "%s:%s" % (revision, relative_path)
    module.__package__ = "odoo.addons.smart_core.handlers"
    sys.modules[module_name] = module
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module



def resolve_structure_fixture(source, configs):
    """Model the already resolved orchestration boundary for handler tests."""
    path = Path(__file__).resolve().parents[1] / "core/form_structure_authority.py"
    spec = importlib.util.spec_from_file_location("form_structure_fixture", path)
    resolver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(resolver)
    governance = source.setdefault("governance", {}).setdefault("view_orchestration", {})
    governance["form_structure_projection"] = resolver.resolve_form_structure_governance(
        source, configs, view_type="form",
    )


class FormStructureSurfaceBoundariesTest(unittest.TestCase):
    """Declared form surfaces: the platform mechanism never invents product policy.

    Negative-first: a region only exists when the product layer declares it.  A
    non-list/withheld declaration publishes nothing (there is no platform
    fallback), a model capability alone is not a declaration, and a malformed or
    duplicate declaration is dropped rather than promoted into a visible region.
    """

    def setUp(self):
        self.module = _load_handler()

    def test_timeline_scopes_only_include_backed_attachment_capability(self):
        handler = self.module.UiContractV2Handler
        self.assertEqual(
            handler._collaboration_timeline_scopes(attachment_enabled=False),
            ["activity", "todo", "audit"],
        )
        self.assertEqual(
            handler._collaboration_timeline_scopes(attachment_enabled=True),
            ["activity", "todo", "attachments", "audit"],
        )

    def test_capability_alone_declares_no_region(self):
        handler = self.module.UiContractV2Handler(env={}, su_env={})
        self.assertEqual(
            handler._form_structure_surfaces(
                model="x.document",
                capabilities={"collaboration": True, "remarks": True, "attachments": False},
            ),
            [],
            "a model capability is not a product declaration: the platform invents no "
            "region, so the retired capability fallback must never come back",
        )
        self.assertEqual(
            handler._form_structure_surfaces(
                model="x.document",
                capabilities={"collaboration": False, "remarks": False, "attachments": False},
            ),
            [],
            "a model without chatter or attachments publishes no surface",
        )

    def test_product_declaration_is_composed_and_normalized(self):
        from unittest.mock import patch
        handler = self.module.UiContractV2Handler(env={}, su_env={})
        declaration = [{
            "surface": "activity",
            "title": "协作记录",
            "role": "activity",
            "contentKind": "collaboration-panel",
            "sourceIdentity": "collaboration-panel",
            "audit": {
                "title": "历史审计",
                "contentKind": "audit-timeline",
                "sourceIdentity": "professional-audit-timeline",
                "authorization": {
                    "capability": "governance.runtime.audit",
                    "state": "DENY",
                    "reason_code": "ROLE_SCOPE_MISMATCH",
                    "required_roles": ["executive"],
                },
            },
        }]
        with patch.object(self.module, "call_extension_hook_first", return_value=declaration):
            declared = handler._form_structure_surfaces(
                model="x.document",
                capabilities={"collaboration": True},
            )
        self.assertEqual(len(declared), 1)
        self.assertNotIn("capabilities", declared[0])
        audit = declared[0]["audit"]
        self.assertEqual(audit["authorization"]["state"], "deny")
        self.assertEqual(audit["authorization"]["reasonCode"], "ROLE_SCOPE_MISMATCH")
        self.assertEqual(audit["authorization"]["requiredRoles"], ["executive"])
        self.assertFalse(
            any(key.isupper() for key in audit["authorization"]),
            "the declaration is normalized to the published camelCase shape",
        )

    def test_malformed_or_duplicate_declarations_are_dropped(self):
        project = self.module.project_form_structure_surfaces
        self.assertEqual(
            project("not-a-list"),
            [],
            "a non-list declaration is not a declaration; the platform invents no region",
        )
        rows = project([
            {"surface": "activity", "title": "协作记录", "role": "activity",
             "contentKind": "collaboration-panel", "sourceIdentity": "collaboration-panel"},
            {"surface": "activity", "title": "duplicate", "role": "activity",
             "contentKind": "collaboration-panel", "sourceIdentity": "collaboration-panel"},
            {"surface": "broken", "title": "", "role": "activity",
             "contentKind": "collaboration-panel", "sourceIdentity": "collaboration-panel"},
            {"surface": "weird", "title": "Weird", "role": "activity",
             "contentKind": "not-a-region", "sourceIdentity": "weird"},
        ])
        self.assertEqual(
            [row["title"] for row in rows], ["协作记录"],
            "the declared list is consumed element-wise: dropping one bad declaration "
            "must not silently drop its valid siblings",
        )
        # Two valid rows prove the whole declared list is iterated.  The
        # 2026-10-10 regression shipped `for row in declared` over an undefined
        # name; no local target covered this loop, so every form contract failed
        # at runtime (`presentation`/surfaces empty) until this case existed.
        pair = project([
            {"surface": "activity", "title": "协作记录", "role": "activity",
             "contentKind": "collaboration-panel", "sourceIdentity": "collaboration-panel"},
            {"surface": "audit", "title": "历史审计", "role": "audit",
             "contentKind": "audit-timeline", "sourceIdentity": "professional-audit-timeline"},
        ])
        self.assertEqual([row["surface"] for row in pair], ["activity", "audit"])

    def test_unknown_authorization_state_is_denied_not_allowed(self):
        normalize = self.module._normalize_surface_authorization
        self.assertEqual(
            normalize({"capability": "governance.runtime.audit", "state": "ALLOW"})["state"],
            "allow",
        )
        for raw in (
            {"capability": "governance.runtime.audit", "state": "maybe"},
            {"capability": "", "state": "allow"},
            "not-a-dict",
            {"state": "allow"},
        ):
            authorization = normalize(raw)
            self.assertTrue(
                authorization is None or authorization["state"] == "deny",
                "an unknown authorization must never become an allow",
            )

    def test_declared_surface_states_are_published_vocabulary(self):
        self.assertEqual(
            self.module.FORM_STRUCTURE_SURFACE_AUTHORIZATION_STATES,
            ("allow", "deny", "pending", "coming_soon"),
            "the published authorization vocabulary must match the capability registry",
        )
        self.assertEqual(
            self.module.FORM_STRUCTURE_SURFACE_POLICY_HOOK,
            "smart_core_form_structure_surface_policy",
        )


class TestNodeValidationSnapshotConsumption(unittest.TestCase):
    def test_actual_validation_segment_preserves_order_isolation_and_rejections(self):
        path = Path(__file__).resolve().parents[1] / "handlers/ui_contract_v2.py"
        tree = ast.parse(path.read_text())
        handle = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                      and any(isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name)
                              and t.id == "node_validation_contract" for t in stmt.targets) for stmt in n.body))
        start = next(i for i, n in enumerate(handle.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "node_validation_contract" for t in n.targets))
        end = next(i for i in range(start, len(handle.body)) if isinstance(handle.body[i], ast.If)
                   and "CONTRACT_PROJECTION_HOT_CACHE.put_generated" in ast.unparse(handle.body[i]))
        segment = [n for n in handle.body[start:end] if not isinstance(n, (ast.Import, ast.ImportFrom))]
        boundary = ast.parse("def validate_contract(contract_v2):\n    pass").body[0]
        boundary.body = [*segment, ast.parse("return node_validation_contract").body[0]]
        program = compile(ast.fix_missing_locations(ast.Module(body=[boundary], type_ignores=[])), str(path), "exec")
        project = _load_handler().project_native_workflow_actions
        for record, create, key, token, copies, onchange in [
            (7, False, "key", "token", 0, False), (0, True, "key", "token", 0, False),
            (0, False, None, "token", 0, False), (0, False, "key", None, 0, False),
            (0, False, "key", "token", 1, False),
            (7, False, "key", "token", 0, True), (0, True, "key", "token", 0, True),
        ]:
            for rejected in (None, "nodes", "capabilities", "references", "delivery"):
                with self.subTest(record=record, create=create, key=key, token=token, rejected=rejected, onchange=onchange):
                    events = []
                    snapshots = []
                    source = {"nested": {"value": "before"}}
                    source_contract = {"model": "x.form"}
                    def copy(value):
                        events.append("copy")
                        snapshot = deepcopy(value)
                        snapshots.append(snapshot)
                        return snapshot
                    def validate(label, value):
                        events.append(label)
                        value["nested"]["value"] = label
                        if rejected == label:
                            raise ValueError(label)
                    def trim(value, **kwargs):
                        events.append("trim")
                        return value
                    def capture_onchange(value, original):
                        self.assertIs(original, source_contract)
                        self.assertEqual(value["nested"]["value"], "delivery")
                        events.append("onchange")

                    ns = dict(runtime_record_id=record, is_create_request=create, cache_key=key, source_token=token,
                              contract_v2=source, source_contract=source_contract, deepcopy=copy,
                              initialize_create=False,
                              onchange_authorization=onchange, IntentExecutionResult=types.SimpleNamespace,
                              self=types.SimpleNamespace(env=object(), _capture_onchange_authorization=capture_onchange),
                              node_validation_native_tree={}, draft_feedback_proof=None, params={},
                              client_type="web", delivery_profile="full", limit_params={}, model="x.form", view_type="form",
                              project_native_workflow_actions=project,
                              time=types.SimpleNamespace(monotonic=lambda: 0), trim_unified_page_contract_v2=trim,
                              validate_final_nodes=lambda env, value, tree, **kw: validate("nodes", value),
                              validate_component_capabilities=lambda value, params: validate("capabilities", value),
                              validate_delivered_references=lambda value: validate("references", value),
                              validate_contract_v2_delivery_requirements=lambda value: validate("delivery", value))
                    exec(program, ns)
                    if rejected:
                        with self.assertRaisesRegex(ValueError, rejected):
                            ns["validate_contract"](source)
                    else:
                        result = ns["validate_contract"](source)
                        if onchange:
                            self.assertTrue(result.ok)
                            self.assertIs(result.data, source)
                        else:
                            self.assertEqual(result, {"nested": {"value": "before"}} if copies else None)
                    order = ["nodes", "capabilities", "trim", "references", "delivery"]
                    expected = order[:order.index(rejected)+1] if rejected else order + (["onchange"] if onchange else [])
                    self.assertEqual(events, (["copy"] if copies else []) + expected)
                    self.assertEqual(snapshots, [{"nested": {"value": "before"}}] if copies else [])


class TestRuntimeContractRevalidationBoundary(unittest.TestCase):
    """Runtime ETag equality is valid only after runtime facts have been sealed."""

    def test_assembled_cache_skips_runtime_relation_search_controls(self):
        path = Path(__file__).resolve().parents[1] / "handlers/ui_contract_v2.py"
        tree = ast.parse(path.read_text())
        gate = next(node.test for node in ast.walk(tree) if isinstance(node, ast.If)
                    and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                            and call.func.attr == "put_generated" for call in ast.walk(node)))
        expression = compile(ast.Expression(gate), str(path), "eval")
        for record_id, relation_search, expected in [(0, False, True), (0, True, False), (7, False, False)]:
            with self.subTest(record_id=record_id, relation_search=relation_search):
                result = eval(expression, {"runtime_record_id": record_id, "cache_key": "key",
                                           "source_token": "source", "relation_search_projected": relation_search})
                self.assertEqual(bool(result), expected)

    def test_only_direct_record_free_create_can_use_the_early_hot_cache_etag_shortcut(self):
        path = Path(__file__).resolve().parents[1] / "handlers/ui_contract_v2.py"
        tree = ast.parse(path.read_text())
        handle_contract = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "_handle_contract"
        )
        early_runtime_etag_reads = [
            node
            for node in ast.walk(handle_contract)
            if isinstance(node, ast.Assign)
            and "get_assembled_runtime_etag" in ast.unparse(node)
        ]
        self.assertEqual(len(early_runtime_etag_reads), 1)
        shortcut = early_runtime_etag_reads[0].value
        self.assertIsInstance(shortcut, ast.IfExp)
        guard = compile(ast.Expression(shortcut.test), str(path), "eval")
        baseline = {
            "is_create_request": True, "scene_native_request": False,
            "runtime_record_id": 0, "onchange_authorization": False,
            "cache_key": "key", "source_token": "source", "client_contract_etag": "etag",
        }
        self.assertTrue(eval(guard, dict(baseline)))
        for override in (
            {"scene_native_request": True},
            {"is_create_request": False},
            {"runtime_record_id": 7},
            {"onchange_authorization": True},
        ):
            with self.subTest(override=override):
                self.assertFalse(eval(guard, {**baseline, **override}))

        handle = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "handle"
        )
        handle_text = ast.unparse(handle)
        self.assertIn("_handle_contract", handle_text)
        self.assertIn("delivered_etag", handle_text)
        self.assertIn("_client_contract_etag", handle_text)


class TestUiContractV2Boundaries(unittest.TestCase):
    def test_workflow_references_only_certain_delivered_native_actions(self):
        first = {"actionId": "a1", "actionKey": "open", "backendIdentity": "native:1",
                 "nativeIdentity": {"authoritative": True}, "button": {"type": "object", "name": "action_open"},
                 "allowed": True, "enabled": True, "disabled": False, "entitlementEvaluated": True,
                 "authorizationAllowed": True}
        second = {**first, "actionId": "a2", "backendIdentity": "native:2"}
        window = {**first, "actionId": "a3", "actionKey": "window", "backendIdentity": "native:3",
                  "button": {"type": "action", "name": "45"}, "target": {"action_id": 45}}
        shown = {"btnId": "btn.a1", "visible": True, "disabled": False}
        window_status = {"backendIdentity": "native:3", "visible": True, "disabled": False}
        ref = {"actionId": "a1", "backendIdentity": "native:1"}
        window_ref = {"actionId": "a3", "backendIdentity": "native:3"}
        hidden = {"btnId": "btn.a2", "visible": False, "disabled": False}
        service_name = "smart_core.workflow.contract"
        validator = Mock()
        service = types.SimpleNamespace(_assert_workflow_contract_consistency=validator)
        for label, rules, statuses, refs in (
            ("separate occurrences", [first, second, window], [shown, hidden, window_status], [ref, window_ref]),
            ("missing status", [first], [], []),
            ("hidden status matched by btnId", [second], [hidden], []),
            ("disabled status", [first], [{**shown, "disabled": True}], []),
            ("incomplete entitlement", [{**first, "entitlementEvaluated": False}], [shown], []),
            ("legacy optional verdict", [{key: value for key, value in first.items()
                                          if key != "authorizationAllowed"}], [shown], [ref]),
            ("missing window target", [{**window, "target": {}}], [window_status], []),
            ("mismatched window target", [{**window, "target": {"action_id": 46}}], [window_status], []),
            ("denied authorization", [{**first, "authorizationAllowed": False}], [shown], []),
            ("unavailable business action", [{**first, "businessAvailable": False}], [shown], []),
            ("duplicate status", [first], [shown, shown], []),
            ("conflicting status", [first], [{**shown, "backendIdentity": "foreign"}], []),
            ("shared status alias", [first, second], [{**shown, "btnId": "btn.open"}], []),
            ("duplicate action identity", [first, first], [shown], []),
        ):
            with self.subTest(label=label):
                validator.reset_mock()
                contract = {
                    "actionContract": {"actionRuleList": rules},
                    "statusContract": {"buttonStatus": statuses},
                }
                original = deepcopy(contract)
                self.module.project_native_workflow_actions(
                    {service_name: service}, contract, model="example.document", record_id=17, view_type="form"
                )
                if refs:
                    workflow = contract.pop("workflowContract")
                    self.assertEqual(workflow, {
                        "model": "example.document", "record_id": 17,
                        "availabilityScope": "native_occurrences", "nativeActionRefs": refs,
                    })
                    validator.assert_called_once_with(workflow, delivered=contract)
                else:
                    validator.assert_not_called()
                self.assertEqual(contract, original)

        managed = {"method": "action_open"}
        contract = {"workflowContract": {"actions": [managed], "availableActions": []},
                    "actionContract": {"actionRuleList": [first, window]},
                    "statusContract": {"buttonStatus": [shown, window_status]}}
        self.module.project_native_workflow_actions(
            {service_name: service}, contract, model="example.document", record_id=17, view_type="form"
        )
        self.assertEqual(contract["workflowContract"]["actions"], [managed])
        self.assertEqual(contract["workflowContract"]["availableActions"], [])
        self.assertEqual(contract["workflowContract"]["nativeActionRefs"], [window_ref])

    def test_final_workflow_consistency_rechecks_occurrence_references(self):
        permission = sys.modules["odoo.addons.smart_core.core.workflow_contract_injection"]
        path = Path(__file__).resolve().parents[1] / "models/workflow_contract.py"
        method = next(
            node for node in ast.walk(ast.parse(path.read_text()))
            if isinstance(node, ast.FunctionDef) and node.name == "_assert_workflow_contract_consistency"
        )
        method.decorator_list = []
        namespace = {"native_workflow_action_refs": permission.native_workflow_action_refs}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), "exec"), namespace)
        validate = namespace[method.name]
        contract = {
            "actionContract": {"actionRuleList": [{
                "actionId": "a1", "backendIdentity": "native:1",
                "nativeIdentity": {"authoritative": True}, "button": {"type": "action", "name": "45"},
                "allowed": True, "enabled": True, "disabled": False, "entitlementEvaluated": True,
                "authorizationAllowed": True, "target": {"action_id": 45},
            }]},
            "statusContract": {"buttonStatus": [{
                "btnId": "btn.a1", "visible": True, "disabled": False,
            }]},
        }
        service = types.SimpleNamespace(
            _assert_workflow_contract_consistency=lambda workflow, **kw: validate(None, workflow, **kw)
        )
        self.module.project_native_workflow_actions(
            {"smart_core.workflow.contract": service}, contract, model="example.document", record_id=17, view_type="form"
        )
        workflow = contract["workflowContract"]
        self.assertNotIn("statusbar", workflow)
        self.assertNotIn("businessPhase", workflow)
        with self.assertRaisesRegex(ValueError, "WORKFLOW_NATIVE_OCCURRENCE_SCOPE_INVALID"):
            validate(None, {**workflow, "statusbar": {}}, delivered=contract)
        with self.assertRaisesRegex(ValueError, "WORKFLOW_NATIVE_ACTION_REFERENCE_INVALID"):
            validate(None, {**workflow, "nativeActionRefs": [{"actionId": "foreign", "backendIdentity": "native:1"}]},
                     delivered=contract)
        contract["statusContract"]["buttonStatus"][0]["visible"] = False
        with self.assertRaisesRegex(ValueError, "WORKFLOW_NATIVE_ACTION_REFERENCE_INVALID"):
            validate(None, workflow, delivered=contract)

    def test_workflow_distinguishes_profile_failure_from_unsupported_model(self):
        service_name = "smart_core.workflow.contract"
        model = "example.document"

        class Env(dict):
            registry = {service_name, model}

        service = Mock()
        record = Mock()
        record.browse.return_value.exists.return_value = object()
        env = Env({service_name: service, model: record})
        for result, supported, failed in (({}, False, False), ({}, True, True), (None, False, True)):
            with self.subTest(result=result, supported=supported):
                service.describe_record.return_value = result
                service.is_model_supported.return_value = supported
                contract = {}
                if failed:
                    with self.assertRaises(self.module.FormConfigurationError) as raised:
                        self.module.inject_workflow_contract(env, contract, {"record_id": 17}, model=model, view_type="form")
                    self.assertEqual(raised.exception.code, "WORKFLOW_PROFILE_PROJECTION_FAILED")
                else:
                    self.module.inject_workflow_contract(env, contract, {"record_id": 17}, model=model, view_type="form")
                self.assertNotIn("workflowContract", contract)

        service.describe_record.side_effect = ValueError("invalid profile")
        with self.assertRaises(self.module.FormConfigurationError) as raised:
            self.module.inject_workflow_contract(env, {}, {"record_id": 17}, model=model, view_type="form")
        self.assertEqual(raised.exception.code, "WORKFLOW_PROFILE_PROJECTION_FAILED")
        self.assertIsInstance(raised.exception.__cause__, ValueError)

    def setUp(self):
        self.module = _load_handler()

    def test_form_view_projection_is_reused_only_in_its_exact_request_scope(self):
        handler = self.module.UiContractV2Handler(env=object())
        handler._request_carrier = object()
        with patch.object(self.module, "project_native_view", side_effect=lambda *args, **kwargs: object()) as project:
            first = handler._project_native_form_view("x.document", action_id=11, view_id=12)
            self.assertIs(handler._project_native_form_view("x.document", action_id=11, view_id=12), first)
            project.assert_called_once_with(handler.env, "x.document", action_id=11, view_id=12,
                                            view_type="form", carrier=handler._request_carrier)
            second = handler._project_native_form_view("x.document", action_id=11, view_id=13)
            handler.env = object()
            third = handler._project_native_form_view("x.document", action_id=11, view_id=13)
            handler._request_carrier = object()
            fourth = handler._project_native_form_view("x.document", action_id=11, view_id=13)
            self.assertEqual(len({first, second, third, fourth}), 4)
            self.assertEqual(project.call_count, 4)

    def test_surface_capabilities_fetch_only_their_declared_model_fields(self):
        Model = Mock()
        Model.sudo.return_value = Model
        Model.fields_get.return_value = {"activity_ids": {}, "attachment_ids": {}}
        handler = self.module.UiContractV2Handler(env={"x.document": Model})
        self.assertEqual(handler._model_surface_capabilities("x.document"), {
            "collaboration": True, "remarks": False, "attachments": True,
        })
        Model.fields_get.assert_called_once_with(["message_ids", "activity_ids", "attachment_ids"])

    def test_actor_field_snapshot_is_copied_once_and_bound_to_exact_environment(self):
        cursor = types.SimpleNamespace(closed=False)
        env = types.SimpleNamespace(cr=cursor, uid=17, su=False, context={"allowed_company_ids": [7]})
        other_env = types.SimpleNamespace(**vars(env))
        carrier = self.module.RequestScopedCarrier(env)
        fields = {"state": {"selection": [("draft", "草稿")]}}
        carrier.remember_actor_fields(env, "x.document", fields)
        fields["state"]["selection"].append(("new", "新增"))

        self.assertIsNone(carrier.take_actor_fields(other_env, "x.document"))
        self.assertIsNone(carrier.take_actor_fields(env, "x.other"))
        self.assertEqual(carrier.take_actor_fields(env, "x.document"), {
            "state": {"selection": [("draft", "草稿")]},
        })
        self.assertIsNone(carrier.take_actor_fields(env, "x.document"))

        sudo_env = types.SimpleNamespace(**{**vars(env), "su": True})
        sudo_carrier = self.module.RequestScopedCarrier(sudo_env)
        sudo_carrier.remember_actor_fields(sudo_env, "x.document", fields)
        self.assertIsNone(sudo_carrier.take_actor_fields(sudo_env, "x.document"))

    def test_internal_onchange_does_not_apply_the_client_delivery_etag(self):
        handler = self.module.UiContractV2Handler(env=object())
        handler._onchange_authorization_request = (object(), 9)
        authorization = types.SimpleNamespace(ok=True, code=200, data={"meta": {"etag": "same"}})
        with patch.object(handler, "_handle_contract", return_value=authorization), patch.object(
            handler, "_client_contract_etag", return_value="same",
        ) as client_etag:
            self.assertIs(handler.handle(), authorization)
            client_etag.assert_not_called()

    def test_relation_action_projections_share_one_current_authority_read(self):
        entries = [{"menu_id": 3, "action_id": 7}]
        parent = object()
        contract = {
            "pageInfo": {"viewType": "form"},
            "statusContract": {"globalStatus": {"effectiveRecordCapabilities": {"read": True}}},
        }
        core = "odoo.addons.smart_core.core"
        origins = Mock()
        quick = Mock()
        search = Mock(return_value=True)

        def shim(name, **values):
            module = types.ModuleType(name)
            module.__dict__.update(values)
            return module

        with patch.dict(sys.modules, {
            "odoo.exceptions": shim("odoo.exceptions", AccessError=type("AccessError", (Exception,), {})),
            f"{core}.relation_action_authority": shim("relation_action_authority", project_relation_origins=origins),
            f"{core}.relation_quick_create": shim("relation_quick_create", project_quick_create=quick),
            f"{core}.native_relation_search": shim("native_relation_search", project_relation_search=search),
        }), patch.object(self.module, "published_route_authority", return_value={"entries": entries}) as authority, patch.object(
            self.module._runtime_route_authority, "iter_published_entries",
            side_effect=lambda row: iter(row["entries"]), create=True,
        ):
            handler = self.module.UiContractV2Handler(env=object())
            self.assertTrue(handler._project_form_relation_actions(
                contract, model="x.document", action_id=7, menu_id=3,
                record_id=8, record=parent, is_create=False,
            ))
            authority.assert_called_once_with(handler.env)
            for projection in (origins, quick, search):
                self.assertEqual(projection.call_args.kwargs["published_entries"], tuple(entries))
                self.assertIs(
                    projection.call_args.kwargs["published_entries"],
                    origins.call_args.kwargs["published_entries"],
                )
            new_handler = self.module.UiContractV2Handler(env=object())
            new_handler._project_form_relation_actions(
                contract, model="x.document", action_id=7, menu_id=3,
                record_id=8, record=parent, is_create=False,
            )
            self.assertEqual(authority.call_count, 2)
            self.assertIs(authority.call_args.args[0], new_handler.env)

    def test_runtime_delivery_rejects_an_incomplete_contract_before_sealing(self):
        contract = {
            "pageInfo": {"viewType": "kanban"},
            "layoutContract": {"listProfile": {"columns": ["name"]}},
            "actionContract": {"actionRuleList": [], "dependencyGraph": {}},
        }
        owner = types.SimpleNamespace(
            env=object(),
            SOURCE_KIND="test",
            VERSION="2.7.0",
            source_authority_contract=lambda: {},
        )
        with patch.object(
            self.module._authority,
            "seal_unified_page_contract",
            side_effect=AssertionError("incomplete contract reached sealing"),
        ):
            with self.assertRaises(self.module.FormConfigurationError) as raised:
                self.module._authority.seal_runtime_contract(
                    owner,
                    contract,
                    {},
                    "scene_contract",
                    "test.request",
                    "",
                    "web_pc",
                )
        self.assertEqual(
            raised.exception.code,
            "CONTRACT_V2_KANBAN_PRIMARY_FIELD_MISSING",
        )

    def test_handler_fixture_restores_the_shared_assembler_module(self):
        assembler = sys.modules[
            "odoo.addons.smart_core.core.unified_page_contract_v2_assembler"
        ]
        self.assertEqual(
            assembler.NOTE_FIELD_TOKENS,
            ("note", "remark", "description", "memo", "comment", "说明", "备注"),
        )

    def test_create_defaults_fingerprint_tracks_only_live_default_changes(self):
        class Model:
            _fields = {"write_date": object()}

            def __init__(self):
                self.defaults = {"name": "Default A", "amount": 10}
                self.context = {}

            def with_context(self, **context):
                self.context = dict(context)
                return self

            def fields_get(self, *, attributes):
                if attributes != ["type", "relation"]:
                    raise AssertionError(attributes)
                return {"name": {"type": "char"}, "amount": {"type": "float"}}

            def default_get(self, names):
                return {name: self.defaults[name] for name in names}

        model = Model()
        env = {"x.document": model}
        first = self.module._create_defaults_fingerprint(
            env,
            "x.document",
            {"context": {"active_test": False}},
            {"model": "x.document"},
        )
        same = self.module._create_defaults_fingerprint(
            env,
            "x.document",
            {"context": {"active_test": False}},
            {"model": "x.document"},
        )
        model.defaults["amount"] = 11
        changed = self.module._create_defaults_fingerprint(
            env,
            "x.document",
            {"context": {"active_test": False}},
            {"model": "x.document"},
        )
        self.assertEqual(first, same)
        self.assertNotEqual(first, changed)
        self.assertEqual(model.context["active_test"], False)

    def test_matching_if_none_match_returns_304_without_delivery_payload(self):
        handler = self.module.UiContractV2Handler(
            env={},
            su_env={},
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers={"If-None-Match": '"upc-v2-stable"'}),
            ),
        )
        delivered = self.module.IntentExecutionResult(
            ok=True,
            data={"meta": {"etag": "upc-v2-stable"}},
            meta={"intent": "ui.contract.v2"},
        )
        with patch.object(handler, "_handle_contract", return_value=delivered), patch(
            "odoo.addons.smart_core.core.node_component_capabilities."
            "validate_component_capabilities"
        ) as validate:
            result = handler.handle({})
        self.assertEqual(result.code, 304)
        self.assertIsNone(result.data)
        self.assertEqual(result.meta["etag"], "upc-v2-stable")
        validate.assert_not_called()

    def test_non_matching_if_none_match_keeps_full_delivery(self):
        handler = self.module.UiContractV2Handler(
            env={},
            su_env={},
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers={"If-None-Match": '"upc-v2-old"'}),
            ),
        )
        delivered = self.module.IntentExecutionResult(
            ok=True,
            data={"meta": {"etag": "upc-v2-current"}},
            meta={"intent": "ui.contract.v2"},
        )
        with patch.object(handler, "_handle_contract", return_value=delivered):
            result = handler.handle({})
        self.assertIs(result, delivered)
        self.assertEqual(result.data["meta"]["etag"], "upc-v2-current")

    def test_bodyless_304_bypasses_delivery_validation(self):
        handler = self.module.UiContractV2Handler(
            env={},
            su_env={},
            request=types.SimpleNamespace(
                httprequest=types.SimpleNamespace(headers={"If-None-Match": '"upc-v2-stable"'}),
            ),
        )
        revalidated = self.module.IntentExecutionResult(
            ok=True,
            data=None,
            code=304,
            meta={"intent": "ui.contract.v2", "etag": "upc-v2-sha256-stable"},
        )
        with (
            patch.object(handler, "_handle_contract", return_value=revalidated),
            patch(
                "odoo.addons.smart_core.core.node_component_capabilities."
                "validate_component_capabilities"
            ) as validate,
        ):
            result = handler.handle({})
        self.assertIs(result, revalidated)
        validate.assert_not_called()

    def test_initial_record_snapshot_prefers_seed_and_explicit_native_form_fields(self):
        class Field:
            def __init__(self, field_type):
                self.type = field_type

        fields = {
            "id": Field("integer"),
            "name": Field("char"),
            "state": Field("selection"),
            "manager_id": Field("many2one"),
            "note": Field("text"),
            "lines": Field("one2many"),
            "unrelated": Field("char"),
        }
        source = {
            "model": "x.document",
            "nativeFormProjection": {
                "model": "x.document",
                "fieldDescriptors": {
                    "name": {"type": "char"},
                    "manager_id": {"type": "many2one"},
                    "note": {"type": "text"},
                    "unrelated": {"type": "char"},
                },
                "fieldRequirements": {"x.document": ["name", "manager_id", "note"]},
                "layout": [
                    {"type": "field", "name": "name"},
                    {"type": "field", "name": "manager_id"},
                    {"type": "field", "name": "note"},
                ],
            },
            "views": {"form": {"fields": [{"name": "unrelated"}]}},
        }
        selected = self.module.collect_initial_record_snapshot_fields(source, fields)
        self.assertEqual(selected, ["id", "name", "state", "manager_id", "note"])
        self.assertNotIn("lines", selected)
        self.assertNotIn("unrelated", selected)

    def test_initial_snapshot_uses_sparse_view_requirements_not_full_descriptors(self):
        class Field:
            def __init__(self, field_type):
                self.type = field_type

        fields = {f"unrelated_{index}": Field("char") for index in range(93)}
        fields.update({
            "id": Field("integer"),
            "name": Field("char"),
            "state": Field("selection"),
            "z_form_value": Field("char"),
        })
        source = {
            "model": "x.document",
            "nativeFormProjection": {
                "model": "x.document",
                "fieldDescriptors": {name: {"type": meta.type} for name, meta in fields.items()},
                "fieldRequirements": {"x.document": ["name", "z_form_value"]},
                "layout": [
                    {"type": "field", "name": "name"},
                    {
                        "type": "group",
                        "children": [{"type": "field", "name": "z_form_value"}],
                    },
                ],
            },
        }
        selected = self.module.collect_initial_record_snapshot_fields(source, fields)
        self.assertIn("z_form_value", selected)
        self.assertEqual(set(selected), {"id", "name", "state", "z_form_value"})
        self.assertLess(len(selected), 10)

    def test_create_form_snapshot_publishes_virtual_record_defaults(self):
        class Field:
            def __init__(self, field_type):
                self.type = field_type

        fields = {
            "id": Field("integer"),
            "name": Field("char"),
            "state": Field("selection"),
            "company_id": Field("many2one"),
            "company_currency_id": Field("many2one"),
            "currency_id": Field("many2one"),
            "journal_id": Field("many2one"),
            "team_id": Field("many2one"),
            "parent_id": Field("many2one"),
            "date": Field("date"),
            "posted_at": Field("datetime"),
            "line_ids": Field("one2many"),
        }

        class Relation:
            def __init__(self, record_id):
                self.id = record_id

            def __bool__(self):
                return bool(self.id)

            def exists(self):
                return self

        class Draft:
            _fields = fields
            existing_relation = Relation(object())
            existing_relation._origin = Relation(17)
            values = {
                "name": "BROWSER/0001",
                "state": "draft",
                "company_id": Relation(1),
                "company_currency_id": Relation(6),
                "currency_id": Relation(6),
                "journal_id": Relation(3),
                "team_id": existing_relation,
                "parent_id": Relation(object()),
                "date": datetime.date(2026, 12, 19),
                "posted_at": datetime.datetime(2026, 12, 19, 9, 30, 0),
                "line_ids": [],
            }

            def __getitem__(self, name):
                return self.values[name]

        class Model:
            _fields = fields

            def __init__(self):
                self.context = {}
                self.seed = None

            def with_context(self, **context):
                self.context = dict(context)
                return self

            def new(self, seed):
                self.seed = dict(seed)
                return Draft()

            def check_field_access_rights(self, operation, names):
                self.assertion = (operation, tuple(names))

        model = Model()
        handler = self.module.UiContractV2Handler(env={"x.move": model})
        source = {
            "render_profile": "create",
            "nativeFormProjection": {
                "model": "x.move",
                "layout": [
                    {"type": "field", "name": "name"},
                    {"type": "field", "name": "date"},
                    {"type": "field", "name": "posted_at"},
                    {"type": "field", "name": "team_id"},
                    {"type": "field", "name": "parent_id"},
                ],
                "fieldRequirements": {"x.move": ["name"]},
            },
        }
        values = {
            "name": "BROWSER/0001",
            "line_ids": [],
            "currency_id": [6, "CNY"],
        }
        hydrated, record = handler._hydrate_record_snapshot(
            model="x.move",
            record_id=0,
            source_contract=source,
            current_record=values,
            view_type="form",
        )
        self.assertIsNone(record)
        self.assertEqual(hydrated["name"], "BROWSER/0001")
        self.assertEqual(hydrated["line_ids"], [])
        self.assertEqual(hydrated["currency_id"], [6, "CNY"])
        self.assertEqual(hydrated["company_id"], 1)
        self.assertEqual(hydrated["company_currency_id"], 6)
        self.assertEqual(hydrated["journal_id"], 3)
        self.assertEqual(hydrated["team_id"], 17)
        self.assertNotIn("parent_id", hydrated)
        self.assertEqual(hydrated["state"], "draft")
        self.assertEqual(hydrated["date"], "2026-12-19")
        self.assertEqual(hydrated["posted_at"], "2026-12-19 09:30:00")
        self.assertNotIn("line_ids", model.seed)
        self.assertEqual(model.seed["name"], "BROWSER/0001")

    def test_native_form_source_preserves_sparse_view_field_requirements(self):
        class Dispatcher:
            def __init__(self, env, su_env, *, requested_form_only=False):
                pass
            def dispatch(self, payload):
                del payload
                return {
                    "model": "x.document",
                    "view_id": 731,
                    "view_ids_by_type": {"form": 731},
                    "view_field_requirements": {
                        "form": {"x.document": ["name", "z_form_value"]},
                    },
                    "fields": {
                        "name": {"type": "char"},
                        "unrelated": {"type": "char"},
                        "z_form_value": {"type": "char"},
                        "z_interaction": {"type": "char", "sc_ui_usage": "interaction"},
                    },
                    "views": {"form": {"layout": [
                        {"type": "field", "name": "name", "attributes": {"on_change": "1"}},
                        {"type": "field", "name": "z_form_value", "children": [
                            {"type": "field", "name": "unrelated", "attributes": {"on_change": "1"}},
                        ]},
                    ]}},
                }, {}

        with patch.object(self.module, "ActionDispatcher", Dispatcher):
            data, _meta = self.module.UiContractV2Handler._dispatch_native_surface_source(
                {},
                {},
                {"op": "model", "model": "x.document"},
            )
        self.assertEqual(
            data["nativeFormProjection"]["fieldRequirements"],
            {"x.document": ["name", "z_form_value"]},
        )
        self.assertEqual(
            data["field_requirements"],
            {"x.document": ["name", "z_form_value"]},
        )
        self.assertEqual(data["onchange_fields"], ["name"])
        self.assertEqual(
            data["record_snapshot_dependency_fields"],
            ["z_interaction"],
        )
        fields = {
            "id": types.SimpleNamespace(type="integer"),
            "name": types.SimpleNamespace(type="char"),
            "z_form_value": types.SimpleNamespace(type="char"),
            "z_interaction": types.SimpleNamespace(type="char"),
        }
        self.assertIn(
            "z_interaction",
            self.module.collect_initial_record_snapshot_fields(data, fields),
        )

    def test_interaction_field_cannot_override_native_usage_through_list_schema(self):
        assembler = sys.modules["odoo.addons.smart_core.core._real_unified_page_contract_v2_assembler"]
        source = {"meta_fields": [{"name": "new_guidance_name", "sc_ui_usage": "interaction", "type": "char"}]}
        for overlay in ({"sc_ui_usage": "fact"}, {"invisible": True}, {"visible": False}):
            ui = {"views": {"tree": {"columns": ["new_guidance_name"], "columnsSchema": [{"name": "new_guidance_name", **overlay}]}}}
            with self.subTest(overlay=overlay), self.assertRaisesRegex(ValueError, "INTERACTION_FIELD_BODY_FORBIDDEN"):
                assembler._field_rows(source, ui, view_type="tree")

    def test_native_field_projection_rejects_interaction_body_but_retains_hidden_dependency(self):
        assembler = sys.modules["odoo.addons.smart_core.core._real_unified_page_contract_v2_assembler"]
        field = {"name": "new_guidance_name", "sc_ui_usage": "interaction", "type": "char"}
        with self.assertRaisesRegex(ValueError, "INTERACTION_FIELD_BODY_FORBIDDEN"):
            assembler._field_widget(field, layout_type="form")
        widget = assembler._field_widget({**field, "invisible": True}, layout_type="form")
        self.assertTrue(widget["componentConfig"]["invisible"])
        with self.assertRaisesRegex(ValueError, "INTERACTION_FIELD_BODY_FORBIDDEN"):
            assembler._normalize_native_layout_nodes(
                [{"type": "field", "name": "new_guidance_name", "fieldInfo": {"sc_ui_usage": "fact"}}],
                {"new_guidance_name": field},
                layout_type="form",
                container_status=[],
                widget_status=[],
            )

    def test_runtime_assembly_retains_source_digest_without_a_provisional_contract_seal(self):
        assembler = sys.modules["odoo.addons.smart_core.core._real_unified_page_contract_v2_assembler"]
        from odoo.addons.smart_core.core.contract_lifecycle import seal_unified_page_contract

        source = {
            "model": "res.partner",
            "view_type": "form",
            "fields": {"name": {"name": "name", "type": "char", "string": "Name"}},
            "views": {"form": {"layout": [{"type": "group", "children": [{"type": "field", "name": "name"}]}]}},
        }
        options = {"source_type": "ui.contract", "request_id": "request.test", "trace_id": "trace.test"}
        standard = assembler.assemble_unified_page_contract_v2(deepcopy(source), **options)
        digests = {}
        single_seal = assembler.assemble_unified_page_contract_v2(deepcopy(source), runtime_source_digest=digests, **options)
        self.assertEqual(digests, {"sourceSha256": standard["meta"]["lifecycle"]["generation"]["sourceSha256"]})
        self.assertNotIn("lifecycle", single_seal["meta"])
        for contract in (standard, single_seal):
            contract["dataContract"]["mainData"] = {"name": "Changed during runtime"}
            seal_unified_page_contract(
                contract, source_payload=source, stage="runtime_delivery", reuse_digests=digests, **options,
            )
        self.assertEqual(single_seal, standard)

    def test_native_layout_copies_node_payloads_without_borrowing_child_carriers(self):
        assembler = sys.modules["odoo.addons.smart_core.core._real_unified_page_contract_v2_assembler"]
        source = [{
            "type": "sheet",
            "attrs": {"class": "original-sheet"},
            "items": [{
                "kind": "group",
                "attrs": {"class": "original-group"},
                "children": [{"type": "field", "name": "name"}],
            }],
        }]
        nodes = assembler._normalize_native_layout_nodes(
            source, {"name": {"name": "name", "type": "char"}},
            layout_type="form", container_status=[], widget_status=[],
        )
        root = nodes[0]
        group = root["children"][0]
        self.assertEqual(group["widgetList"][0]["fieldCode"], "name")
        self.assertNotIn("items", root)
        root["attributes"]["class"] = "changed"
        group["attributes"]["class"] = "changed"
        group["children"][0]["name"] = "changed"
        self.assertEqual(source[0]["attrs"]["class"], "original-sheet")
        self.assertEqual(source[0]["items"][0]["attrs"]["class"], "original-group")
        self.assertEqual(source[0]["items"][0]["children"][0]["name"], "name")

    def test_change_set_target_role_is_distinct_from_owner(self):
        from odoo.addons.smart_core.core.form_structure_authority import assert_role_form_permissions_only
        path = Path(__file__).resolve().parents[1] / "handlers/business_config_change_set.py"
        tree = ast.parse(path.read_text())
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in {"_stage_target_scope", "_text"}]
        ns = {"Any": object, "SimpleNamespace": types.SimpleNamespace,
              "assert_role_form_permissions_only": assert_role_form_permissions_only}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), ns)
        resolve = ns["_stage_target_scope"]
        owner = {"role_key": "config_admin", "target_key": "test.form"}
        structure = {"view_orchestration": {"views": {"form": {"columns": 2}}}}
        self.assertEqual(resolve(owner, "form", structure)["role_key"], "")
        self.assertEqual(owner["role_key"], "config_admin")
        self.assertEqual(resolve(owner, "list", {})["role_key"], "config_admin")
        with self.assertRaisesRegex(ValueError, "CONFIG_ROLE_STRUCTURE_FORBIDDEN"):
            resolve({**owner, "target_role_key": "finance"}, "form", structure)
        permissions = {"view_orchestration": {"views": {"form": {
            "fields": [{"name": "name", "readonly": True}]}}}}
        self.assertEqual(resolve({**owner, "target_role_key": "finance"}, "form", permissions)["role_key"], "finance")
        self.assertEqual(resolve({**owner, "target_role_key": ""}, "list", {})["role_key"], "")

    def test_form_record_preflight_preserves_access_and_missing_boundaries(self):
        from unittest.mock import Mock
        for present, denied in [(False, None), (True, None), (False, "model"), (True, "rule")]:
            with self.subTest(present=present, denied=denied):
                record = Mock()
                model = Mock()
                model.browse.return_value.exists.return_value = record if present else False
                failure = PermissionError("denied")
                if denied == "model":
                    model.check_access_rights.side_effect = failure
                if denied == "rule":
                    record.check_access_rule.side_effect = failure
                handler = self.module.UiContractV2Handler({"x.document": model})
                params = {"record_id": 73, "view_type": "form"}
                if denied:
                    with self.assertRaises(PermissionError) as caught:
                        handler._validate_form_record("x.document", params)
                    self.assertIs(caught.exception, failure)
                    if denied == "model":
                        model.browse.assert_not_called()
                else:
                    result = handler._validate_form_record("x.document", params)
                    if present:
                        self.assertIsNone(result)
                        record.check_access_rule.assert_called_once_with("read")
                    else:
                        self.assertEqual(result.code, 404)
                        self.assertEqual(result.error["reason_code"], "RECORD_NOT_FOUND")
                model.check_access_rights.assert_called_once_with("read")
        for params in [{"record_id": "new"}, {}, {"record_id": 73, "view_type": "tree"}]:
            model = Mock()
            self.assertIsNone(self.module.UiContractV2Handler({"x.document": model})._validate_form_record("x.document", params))
            self.assertFalse(model.mock_calls)

    def test_configuration_error_is_structured_on_native_source_path(self):
        from unittest.mock import patch
        error = self.module.FormConfigurationError(
            "CONFIG_TARGET_STALE", "/form/group/field[18]",
            configuration="configured-form", field="private-field", patch={"secret": "value"},
        )
        handler = self.module.UiContractV2Handler(env={}, su_env={})
        with patch.object(
            handler, "_dispatch_native_surface_source", side_effect=error
        ):
            result = handler.handle({"params": {"model": "res.partner", "view_type": "form"}})
        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertEqual(result.error["reason_code"], "CONFIG_TARGET_STALE")
        self.assertEqual(result.error["configuration"], "configured-form")
        self.assertEqual(result.error["target"], "/form/group/field[18]")
        self.assertNotIn("private-field", json.dumps(result.to_legacy_dict()))
        self.assertNotIn("assembler_source", self.module._captured)
        self.assertEqual(result.data, {})

    def test_native_capability_gap_is_not_reported_as_bad_configuration(self):
        from unittest.mock import patch
        error = self.module.NativeCapabilityGap("NATIVE_SUBVIEW_CONTEXT_GAP", "x.child", secret="private")
        handler = self.module.UiContractV2Handler(env={}, su_env={})
        with patch.object(handler, "_dispatch_native_surface_source", side_effect=error):
            result = handler.handle({"params": {"model": "res.partner", "view_type": "form"}})
        self.assertEqual(result.code, 501)
        self.assertEqual(result.error["owner"], "P0")
        self.assertEqual(result.error["error_kind"], "native_capability_gap")
        self.assertNotIn("private", json.dumps(result.to_legacy_dict()))

    def test_native_projection_plain_value_error_keeps_original_response(self):
        from unittest.mock import patch
        handler = self.module.UiContractV2Handler(env={}, su_env={})
        with patch.object(handler, "_uses_native_form_source", return_value=True), patch.object(
            handler, "_dispatch_native_surface_source", side_effect=ValueError("invalid native view")
        ):
            result = handler.handle({"params": {"model": "res.partner", "view_type": "form"}})
        self.assertEqual(result.code, 400)
        self.assertEqual(result.error["message"], "invalid native view")
        self.assertNotIn("reason_code", result.error)

    def test_native_form_source_bypasses_legacy_ui_contract_handler(self):
        handler = self.module.UiContractV2Handler(env=object(), su_env=object())
        data, meta = handler._dispatch_native_surface_source(
            handler.env,
            handler.su_env,
            {"op": "model", "model": "res.partner", "view_type": "form"},
        )
        self.assertEqual(self.module._captured.get("ui_payloads"), None)
        self.assertEqual(len(self.module._captured.get("native_form_payloads") or []), 1)
        self.assertEqual(data["nativeFormProjection"]["schemaVersion"], "2.0")
        self.assertEqual(data["nativeFormProjection"]["sourceAuthority"]["kind"], "native_form_projection")
        self.assertEqual(meta["source_type"], "native_form_projection")

    def test_native_surface_source_uses_the_action_head_view_order(self):
        """The native action's first view wins when no view_type is requested."""
        handler = self.module.UiContractV2Handler(env=object(), su_env=object())
        source = {
            "model": "ir.module.module",
            "head": {"view_type": "kanban,tree,form"},
            "fields": {"name": {"type": "char", "string": "Name"}},
            "views": {
                "kanban": {"layout": []},
                "tree": {"layout": []},
                "form": {"layout": []},
            },
            "view_ids_by_type": {"kanban": 31, "tree": 32, "form": 33},
        }

        class Dispatcher:
            def __init__(self, *_args, **_kwargs):
                pass

            def dispatch(self, _params):
                return deepcopy(source), {}

        with patch.object(self.module, "ActionDispatcher", Dispatcher):
            data, meta = handler._dispatch_native_surface_source(
                handler.env,
                handler.su_env,
                {"op": "action_open", "action_id": 38},
            )
        self.assertEqual(data["view_type"], "kanban")
        self.assertEqual(meta["source_type"], "native_surface_projection")

    def test_native_form_source_preserves_resolved_form_view_identity(self):
        handler = self.module.UiContractV2Handler(env=object(), su_env=object())
        data, _meta = handler._dispatch_native_surface_source(
            handler.env,
            handler.su_env,
            {"op": "action", "action_id": 949, "view_type": "form"},
        )
        self.assertEqual(data["view_id"], 1503)
        self.assertEqual(data["view_ids_by_type"], {"form": 1503})
        handler._refresh_native_form_projection(data)
        self.assertEqual(data["nativeFormProjection"]["page"]["formViewId"], 1503)
    def test_native_footer_button_preserves_its_region_in_action_contract(self):
        """Footer is a contract fact, not a frontend inference.

        A wizard's primary operation is declared under the native form footer.
        The action rule must carry that region so the generic consumer can
        distinguish it from cancel/overflow buttons and perform the declared
        save-before-execute sequence.
        """
        assembler = sys.modules[
            "odoo.addons.smart_core.core.unified_page_contract_v2_assembler"
        ]
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "footer",
                    "children": [{
                        "type": "button",
                        "name": "action_create_tenant",
                        "buttonType": "object",
                        "action": {
                            "name": "action_create_tenant",
                            "label": "登记租户",
                            "kind": "object",
                            "level": "body",
                            "selection": "none",
                            "payload": {"method": "action_create_tenant", "type": "object"},
                            "native_identity": {
                                "authoritative": True,
                                "nativeLocator": "/form[1]/footer[1]/button[1]",
                                "occurrenceIndex": 1,
                            },
                            "allowed": True,
                            "enabled": True,
                            "disabled": False,
                        },
                    }],
                }],
            },
            "actionContract": {"actionRuleList": [], "dependencyGraph": {}},
            "statusContract": {"buttonStatus": []},
        }
        ui = {
            "view_type": "form",
            "views": {
                "form": {
                    "meta": {
                        "projection_identity": {"source_view_id": 271},
                    },
                },
            },
        }
        assembler._append_ui_contract_actions(
            contract,
            ui,
            source_widget_id="page.root",
        )
        action = contract["actionContract"]["actionRuleList"][0]
        self.assertEqual(action["actionKey"], "action_create_tenant")
        self.assertEqual(action["presentation"]["region"], "footer")
        self.assertEqual(action["sourceChannel"], "native_form_layout_button")

    def test_create_default_many2one_context_is_projected_with_display_name(self):
        """Default context ids are not a complete Contract V2 relation value."""
        assembler = sys.modules[
            "odoo.addons.smart_core.core.unified_page_contract_v2_assembler"
        ]

        class Record:
            display_name = "验收租户"

            def exists(self):
                return self

        class Model:
            def browse(self, record_id):
                self.record_id = record_id
                return Record()

        projected = assembler._project_default_relation_values(
            {"namespace_id": 3, "admin_login": "admin"},
            fields_by_name={
                "namespace_id": {"type": "many2one", "relation": "sc.platform.namespace"},
                "admin_login": {"type": "char"},
            },
            model="sc.platform.database.create.wizard",
            fact_env={
                "sc.platform.namespace": Model(),
            },
        )
        self.assertEqual(projected["namespace_id"], [3, "验收租户"])
        self.assertEqual(projected["admin_login"], "admin")

    def test_kanban_surface_publishes_preference_and_filter_policies(self):
        """A native kanban still carries the mandatory V2 surface policies."""
        assembler = sys.modules[
            "odoo.addons.smart_core.core.unified_page_contract_v2_assembler"
        ]
        contract = {
            "pageInfo": {
                "viewType": "kanban",
                "model": "ir.module.module",
            },
            "layoutContract": {
                "listProfile": {
                    "columns": ["icon_flag", "shortdesc", "summary"],
                    "primary_field": "icon_flag",
                },
            },
            "actionContract": {
                "surfacePolicies": {},
            },
            "statusContract": {
                "globalStatus": {
                    "effectiveRecordCapabilities": {"create": False},
                },
            },
        }
        assembler._ensure_native_surface_policies(contract, {
            "views": {"kanban": {"capabilities": {}}},
            "fields": {},
        })
        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["preference_policy"]["scope"], "ui_only")
        self.assertEqual(
            profile["preference_policy"]["must_request_columns"],
            ["icon_flag", "shortdesc", "summary"],
        )
        policies = contract["actionContract"]["surfacePolicies"]
        self.assertEqual(policies["filters_max"], 8)
        self.assertEqual(policies["filters_primary_max"], 4)
        self.assertEqual(policies["actions_primary_max"], 3)
    def _create_modifier_fixture(self, *, lines=None, deny=None, broken=None):
        class Field:
            def __init__(self, kind):
                self.type = kind

            def convert_to_read(self, value, record, use_display_name=True):
                self_test.assertFalse(use_display_name)
                return value.ids if self.type == "one2many" else value

        self_test = self

        class Model:
            _fields = {"has_lines": Field("boolean"), "lines": Field("one2many"),
                       "partner_id": Field("many2one"), "state": Field("selection"),
                       "display_only": Field("char")}

            def __init__(self):
                self.calls = []

            def with_context(self, **context):
                self.context = context
                return self

            def check_access_rights(self, operation):
                self.calls.append(operation)
                if deny == operation:
                    raise PermissionError(operation)

            def check_field_access_rights(self, operation, names):
                return [name for name in self._fields if not (deny == "field" and name == "has_lines" or deny == "relation_field" and name == "lines")]

            def default_get(self, names):
                self.calls.append("default_get")
                if broken == "defaults":
                    raise RuntimeError("defaults unavailable")
                return {"state": "draft", "lines": self.context.get("default_lines", []), "partner_id": 7}

            def new(self, values):
                self.calls.append("new")
                self.values = values
                return self

            def __getitem__(self, name):
                if name == "lines" and broken != "compute":
                    owner = self
                    class Relation:
                        @property
                        def _origin(self):
                            return self
                        @property
                        def ids(self):
                            return getattr(owner, "relation_ids", [])
                        def check_access_rights(self, operation):
                            if deny == "relation_read":
                                raise PermissionError(operation)
                        def check_access_rule(self, operation):
                            if deny == "relation_rule":
                                raise PermissionError(operation)
                    return Relation()
                if name != "has_lines" or broken == "compute":
                    raise RuntimeError("compute unavailable")
                return bool(self.values["lines"])

        contract = {
            "statusContract": {"globalStatus": {"effectiveRenderProfile": "create", "effectiveRecordCapabilities": {"create": True}}},
            "layoutContract": {"containerTree": [{"type": "field", "name": "amount", "modifiers": {
                "readonly": {"kind": "field_truthy", "field": "has_lines"}}}]},
            "dataContract": {"mainData": {"state": "draft", "partner_id": [7, "Partner"]},
                             "dataMeta": {"sourceContext": {"context": {"allowed_company_ids": [3], "active_id": 9, "default_lines": lines or []}}}},
        }
        return Model(), contract

    def test_create_modifier_id_dependency_has_no_persisted_identity(self):
        model, contract = self._create_modifier_fixture()
        model._fields = {**model._fields, "id": type(model._fields["has_lines"])("integer")}
        contract["layoutContract"]["containerTree"][0]["modifiers"] = {
            "readonly": {"kind": "field_truthy", "field": "id"}}
        self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
            model="x.document", record_id=None, view_type="form")
        self.assertIs(contract["dataContract"]["mainData"]["id"], False)

    def test_create_modifier_dependencies_use_native_draft_and_source_context(self):
        for lines in ([], [(0, 0, {"quantity": 2})]):
            with self.subTest(lines=bool(lines)):
                model, contract = self._create_modifier_fixture(lines=lines)
                self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
                self.assertIs(contract["dataContract"]["mainData"]["has_lines"], bool(lines))
                self.assertEqual(model.calls, ["create", "read", "default_get", "new"])
                self.assertEqual(model.context["allowed_company_ids"], [3])
                self.assertEqual(model.context["active_id"], 9)
                self.assertEqual(model.values["partner_id"], 7)
                self.assertEqual(model.values["lines"], lines)
                self.assertNotIn("display_only", contract["dataContract"]["mainData"])

    def test_context_comparison_field_operand_hydrates_with_existing_access_checks(self):
        for deny in (None, "read", "field"):
            with self.subTest(deny=deny):
                model, contract = self._create_modifier_fixture(lines=[(0, 0, {"quantity": 2})], deny=deny)
                contract['layoutContract']['containerTree'][0]['modifiers']['readonly'] = {
                    'kind': 'value_compare', 'semantics': 'python', 'operator': '!=',
                    'left': {'kind': 'field_value', 'field': 'has_lines'},
                    'right': {'kind': 'context_get', 'key': 'has_lines_limit', 'default': False},
                }
                self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
                    model="x.document", record_id=None, view_type="form")
                if deny is None:
                    self.assertIs(contract['dataContract']['mainData']['has_lines'], True)
                    self.assertEqual(model.calls, ['create', 'read', 'default_get', 'new'])
                else:
                    self.assertNotIn('has_lines', contract['dataContract']['mainData'])
                self.assertNotIn('has_lines_limit', contract['dataContract']['mainData'])

    def test_final_field_context_is_resolved_without_exposing_python_source(self):
        raw = "{'default_user_id': id, 'default_company_id': company_id}"
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "group",
                    "children": [{
                        "type": "field",
                        "name": "sc_profile_document_ids",
                        "attributes": {"context": raw},
                        "fieldInfo": {"type": "one2many", "context": raw},
                    }],
                    "widgetList": [{
                        "fieldCode": "sc_profile_document_ids",
                        "fieldDescriptor": {"name": "sc_profile_document_ids", "type": "one2many", "context": raw},
                    }],
                }],
            },
            "dataContract": {
                "mainData": {"company_id": [1, "Synthetic company"]},
                "dataMeta": {"nativeModifierFieldTypes": {"company_id": "many2one"}},
            },
        }

        self.module.hydrate_final_field_contexts(contract, record_id=42)

        expected = {"default_user_id": 42, "default_company_id": 1}
        group = contract["layoutContract"]["containerTree"][0]
        node = group["children"][0]
        self.assertEqual(node["fieldInfo"]["context"], expected)
        self.assertEqual(node["fieldInfo"]["contextRaw"], raw)
        self.assertEqual(group["widgetList"][0]["fieldDescriptor"]["context"], expected)
        # contextRaw is producer evidence on fieldInfo/nativeBehavior. The strict
        # V2 fieldDescriptor schema admits the resolved context only.
        self.assertNotIn("contextRaw", group["widgetList"][0]["fieldDescriptor"])
        self.assertEqual(node["attributes"]["context"], raw)

    def test_final_relation_context_keeps_duplicate_occurrences_distinct(self):
        def field(index, expression):
            return {"type": "field", "name": "partner_id", "widgetId": f"field.{index}",
                    "fieldInfo": {"type": "many2one", "context": expression},
                    "nativeIdentity": {"authoritative": True, "model": "project.project", "viewType": "form",
                                       "viewId": 19, "nativeLocator": f"/form[1]/field[{index}]"}}
        nodes = [
            field(1, "{'res_partner_search_mode': 'customer'}"),
            field(2, "{'default_contract_id': context.get('active_id')}"),
        ]
        widgets = [{"widgetId": f"field.{i}", "fieldCode": "partner_id",
                    "fieldDescriptor": {"context": "unresolved"}} for i in (1, 2)]
        contract = {"pageInfo": {"model": "project.project"},
                    "layoutContract": {"containerTree": [{"type": "group", "children": nodes, "widgetList": widgets}]}}
        self.module.hydrate_final_field_contexts(contract, record_id=42)
        first, second = [widget["fieldDescriptor"] for widget in widgets]
        self.assertEqual(first["context"], {"res_partner_search_mode": "customer"})
        self.assertEqual(second["context"], {"default_contract_id": 42})
        self.assertEqual(nodes[0]["fieldInfo"]["relationContext"]["locator"], "/form[1]/field[1]")
        self.assertEqual(nodes[1]["fieldInfo"]["relationContext"]["locator"], "/form[1]/field[2]")

    def test_final_field_context_leaves_unresolved_declaration_fail_closed(self):
        raw = "{'default_project_id': missing_project_id}"
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "field",
                    "name": "lines",
                    "fieldInfo": {"type": "one2many", "context": raw},
                    "widgetList": [{"fieldDescriptor": {"context": raw}}],
                }],
            },
            "dataContract": {"mainData": {}, "dataMeta": {}},
        }

        self.module.hydrate_final_field_contexts(contract, record_id=None)

        node = contract["layoutContract"]["containerTree"][0]
        self.assertEqual(node["fieldInfo"]["context"], raw)
        self.assertNotIn("contextRaw", node["fieldInfo"])
        self.assertEqual(node["widgetList"][0]["fieldDescriptor"]["context"], raw)

    def test_final_field_context_resolves_known_empty_model_field_on_new_record(self):
        raw = "{'default_contract_id': contract_id}"
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "field",
                    "name": "line_ids",
                    "fieldInfo": {"type": "one2many", "context": raw},
                    "widgetList": [{"fieldDescriptor": {"context": raw}}],
                }],
            },
            "dataContract": {"mainData": {}, "dataMeta": {"sourceContext": {"context": {"contract_id": 999}}}},
        }

        self.module.hydrate_final_field_contexts(
            contract,
            record_id=None,
            model_fields={"contract_id": object()},
        )

        node = contract["layoutContract"]["containerTree"][0]
        self.assertEqual(node["fieldInfo"]["context"], {"default_contract_id": False})
        self.assertEqual(node["fieldInfo"]["contextRaw"], raw)
        self.assertEqual(
            node["widgetList"][0]["fieldDescriptor"]["context"],
            {"default_contract_id": False},
        )

    def test_child_parent_dependencies_hydrate_without_child_field_aliasing(self):
        for carrier in ("subview", "subviews"):
            for deny in (None, "read", "field"):
                with self.subTest(carrier=carrier, deny=deny):
                    model, contract = self._create_modifier_fixture(lines=[(0, 0, {"quantity": 2})], deny=deny)
                    child = {"tree": {"fields": [{"name": "note", "modifiers": {
                        "readonly": {"kind": "field_truthy", "field": "parent.has_lines"},
                        "required": {"kind": "field_truthy", "field": "display_only"},
                        "invisible": {"kind": "field_compare", "field": "state", "operator": "==", "value_field": "parent.state"},
                    }}]}}
                    contract["layoutContract"]["containerTree"] = [{carrier: child if carrier == "subview" else {"lines": child}}]
                    self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
                        model="x.document", record_id=None, view_type="form")
                    if deny is None:
                        self.assertIs(contract["dataContract"]["mainData"]["has_lines"], True)
                    else:
                        self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
                    self.assertNotIn("display_only", contract["dataContract"]["mainData"])

    def test_create_relation_snapshot_uses_native_origin_and_access_checks(self):
        for deny in (None, "create", "read", "relation_field", "relation_read", "relation_rule"):
            with self.subTest(deny=deny):
                commands = [(0, 0, {"quantity": 2}), (4, 42)]
                model, contract = self._create_modifier_fixture(lines=commands, deny=deny)
                model.relation_ids = [42]
                contract["layoutContract"]["containerTree"][0]["modifiers"]["readonly"] = {"kind": "field_truthy", "field": "lines"}
                contract["dataContract"]["mainData"]["lines"] = commands
                contract["dataContract"]["dataMeta"]["nativeModifierRelationSnapshots"] = {"lines": {"persistedIds": [999]}}
                self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
                    model="x.document", record_id=None, view_type="form")
                snapshots = contract["dataContract"]["dataMeta"].get("nativeModifierRelationSnapshots", {})
                if deny is None:
                    self.assertEqual(snapshots["lines"], {"sourceValue": [[0, 0, {"quantity": 2}], [4, 42]], "persistedIds": [42]})
                else:
                    self.assertNotIn("lines", snapshots)
                self.assertEqual(contract["dataContract"]["mainData"]["lines"], commands)

    def test_missing_create_relation_dependency_uses_native_value_and_preserves_denials(self):
        for supplied in (False, True):
            for deny in (None, "create", "read", "relation_field", "relation_read", "relation_rule"):
                with self.subTest(supplied=supplied, deny=deny):
                    commands = [(4, 42)]
                    model, contract = self._create_modifier_fixture(lines=commands, deny=deny)
                    model.relation_ids = [42] if supplied else []
                    if not supplied:
                        native_defaults = model.default_get
                        def without_relation(names):
                            values = native_defaults(names)
                            values.pop("lines", None)
                            return values
                        model.default_get = without_relation
                    contract["layoutContract"]["containerTree"][0]["modifiers"]["readonly"] = {"kind": "field_truthy", "field": "lines"}
                    self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
                        model="x.document", record_id=None, view_type="form")
                    data = contract["dataContract"]
                    if deny is None:
                        expected = [[4, 42]] if supplied else []
                        self.assertEqual(data["mainData"]["lines"], expected)
                        self.assertEqual(data["dataMeta"]["nativeModifierRelationSnapshots"]["lines"],
                                         {"sourceValue": expected, "persistedIds": model.relation_ids})
                    else:
                        self.assertNotIn("lines", data["mainData"])
                        self.assertNotIn("lines", data["dataMeta"].get("nativeModifierRelationSnapshots", {}))

    def test_modifier_type_metadata_comes_from_model_not_snapshot_spoof(self):
        model, contract = self._create_modifier_fixture()
        contract["dataContract"]["mainData"]["$native.fieldTypes"] = {"partner_id": "char"}
        contract["dataContract"]["dataMeta"]["nativeModifierFieldTypes"] = {"partner_id": "char"}
        self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
            model="x.document", record_id=None, view_type="form")
        types = contract["dataContract"]["dataMeta"]["nativeModifierFieldTypes"]
        self.assertEqual(types["partner_id"], "many2one")
        self.assertEqual(types["has_lines"], "boolean")
        self.assertNotIn("$native.fieldTypes", types)
        self.assertNotIn("display_only", types)

    def test_child_local_and_nested_parent_dependencies_do_not_read_root(self):
        for field in ("has_lines", "parent.parent.has_lines"):
            model, contract = self._create_modifier_fixture()
            contract["layoutContract"]["containerTree"] = [{"subview": {"tree": {
                "modifiers": {"readonly": {"kind": "field_truthy", "field": field}},
                "subviews": {"nested": {"modifiers": {"readonly": {"kind": "field_value", "field": "parent.has_lines"}}}},
            }}}]
            self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract,
                model="x.document", record_id=None, view_type="form")
            self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
            self.assertEqual(model.calls, [])

    def test_create_modifier_dependencies_accept_new_request_identity(self):
        model, contract = self._create_modifier_fixture()
        self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id="new", view_type="form")
        self.assertIs(contract["dataContract"]["mainData"]["has_lines"], False)
        self.assertIn("new", model.calls)

    def test_create_modifier_dependencies_accept_json_equivalent_native_commands(self):
        native = [(6, 0, [32])]
        model, contract = self._create_modifier_fixture(lines=native)
        contract["dataContract"]["mainData"]["lines"] = [[6, 0, [32]]]
        self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
        self.assertIs(contract["dataContract"]["mainData"]["has_lines"], True)
        self.assertEqual(model.values["lines"], native)
        model, contract = self._create_modifier_fixture(lines=native)
        contract["dataContract"]["mainData"]["lines"] = [[6, 0, [33]]]
        self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
        self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
        self.assertNotIn("new", model.calls)

    def test_create_modifier_dependencies_fail_closed_on_permission_or_compute(self):
        for deny, broken in [("create", None), ("read", None), ("field", None), (None, "defaults"), (None, "compute")]:
            with self.subTest(deny=deny, broken=broken):
                model, contract = self._create_modifier_fixture(deny=deny, broken=broken)
                self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
                self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
                if deny:
                    self.assertNotIn("new", model.calls)

    def test_create_modifier_dependencies_preserve_existing_false_and_zero(self):
        for value in (False, 0, ""):
            model, contract = self._create_modifier_fixture(lines=[(0, 0, {"quantity": 2})])
            contract["dataContract"]["mainData"]["has_lines"] = value
            self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
            self.assertIs(contract["dataContract"]["mainData"]["has_lines"], value)
            self.assertEqual(model.calls, [])

    def test_create_modifier_dependencies_reject_noncreate_or_denied_entry(self):
        for profile, allowed, record_id in [("readonly", True, None), ("edit", True, None), ("create", False, None), ("create", True, "invalid")]:
            model, contract = self._create_modifier_fixture()
            contract["statusContract"]["globalStatus"].update(effectiveRenderProfile=profile, effectiveRecordCapabilities={"create": allowed})
            self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=record_id, view_type="form")
            self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
            self.assertEqual(model.calls, [])

    def test_create_modifier_dependencies_reject_invalid_or_divergent_relation_seed(self):
        for name, value in [("partner_id", {"display_name": "unresolved"}), ("partner_id", ["bad", "Partner"]), ("lines", [{"id": 4}])]:
            model, contract = self._create_modifier_fixture()
            contract["dataContract"]["mainData"][name] = value
            self.module.hydrate_final_modifier_dependencies({"x.document": model}, contract, model="x.document", record_id=None, view_type="form")
            self.assertNotIn("has_lines", contract["dataContract"]["mainData"])
            self.assertNotIn("new", model.calls)

    def test_final_modifier_dependency_beyond_snapshot_budget_is_hydrated(self):
        class _Field:
            type = "selection"

        class _Record:
            def __init__(self):
                self.read_fields = []

            def exists(self):
                return self

            def read(self, fields):
                self.read_fields.append(list(fields))
                return [{"type": "pay"}]

        class _Model:
            def __init__(self):
                self._fields = {"type": _Field()}
                self.record = _Record()

            def browse(self, record_id):
                self.record_id = record_id
                return self.record

        model = _Model()
        handler = self.module.UiContractV2Handler(env={"x.document": model})
        contract = {
            "actionContract": {
                "actionRuleList": [{
                    "backendIdentity": "button:object:action_execute",
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "type",
                            "operator": "!=",
                            "value": "pay",
                        },
                    },
                }],
            },
            "dataContract": {
                "mainData": {f"field_{index}": index for index in range(80)},
            },
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(contract["dataContract"]["mainData"]["type"], "pay")
        self.assertEqual(model.record_id, 42)
        self.assertEqual(model.record.read_fields, [["type"]])

    def test_final_modifier_dependencies_reuse_recordset_and_prefer_one_bulk_read(self):
        class Record:
            _name = "x.document"
            id = 42
            def __init__(self):
                self.calls = []
            def __len__(self):
                return 1
            def exists(self):
                return self
            def read(self, fields):
                self.calls.append(list(fields))
                return [{"left": "a", "right": 3}]

        record = Record()
        class Model:
            _fields = {
                "left": type("Field", (), {"type": "char"})(),
                "right": type("Field", (), {"type": "integer"})(),
            }
            def browse(self, _record_id):
                raise AssertionError("the request recordset must be reused")

        contract = {
            "actionContract": {
                "actionRuleList": [{
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "left",
                            "operator": "!=",
                            "value_field": "right",
                        },
                    },
                }],
            },
            "dataContract": {"mainData": {}},
        }
        self.module.hydrate_final_modifier_dependencies(
            {"x.document": Model()},
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
            record=record,
        )
        self.assertEqual(record.calls, [["left", "right"]])
        self.assertEqual(contract["dataContract"]["mainData"], {"left": "a", "right": 3})

    def test_final_modifier_dependencies_do_not_reuse_a_different_request_scope(self):
        class Record:
            _name = "x.document"
            id = 42
            env = types.SimpleNamespace(
                cr=object(),
                uid=7,
                su=False,
                context={"allowed_company_ids": [2]},
            )
            def __init__(self):
                self.calls = []
            def __len__(self):
                return 1
            def exists(self):
                return self
            def read(self, fields):
                self.calls.append(list(fields))
                return [{"left": "wrong", "right": 0}]

        stale_record = Record()
        current_record = Record()
        current_record.env = types.SimpleNamespace(
            cr=stale_record.env.cr,
            uid=7,
            su=False,
            context={"allowed_company_ids": [1]},
        )
        class Model:
            _fields = {
                "left": type("Field", (), {"type": "char"})(),
                "right": type("Field", (), {"type": "integer"})(),
            }
            env = current_record.env
            def browse(self, _record_id):
                return current_record

        contract = {
            "actionContract": {
                "actionRuleList": [{
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "left",
                            "operator": "!=",
                            "value_field": "right",
                        },
                    },
                }],
            },
            "dataContract": {"mainData": {}},
        }
        self.module.hydrate_final_modifier_dependencies(
            {"x.document": Model()},
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
            record=stale_record,
        )
        self.assertEqual(stale_record.calls, [])
        self.assertEqual(current_record.calls, [["left", "right"]])
        self.assertEqual(
            contract["dataContract"]["mainData"],
            {"left": "wrong", "right": 0},
        )

    def test_final_modifier_bulk_read_failure_keeps_readable_siblings(self):
        class Record:
            _name = "x.document"
            id = 42
            def __init__(self):
                self.calls = []
            def __len__(self):
                return 1
            def read(self, fields):
                self.calls.append(list(fields))
                if fields == ["left", "right"] or fields == ["right"]:
                    raise PermissionError("restricted")
                return [{"left": "a"}]

        record = Record()
        class Model:
            _fields = {
                "left": type("Field", (), {"type": "char"})(),
                "right": type("Field", (), {"type": "char"})(),
            }
            def browse(self, _record_id):
                return record

        contract = {
            "actionContract": {
                "actionRuleList": [{
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "left",
                            "operator": "!=",
                            "value_field": "right",
                        },
                    },
                }],
            },
            "dataContract": {"mainData": {}},
        }
        self.module.hydrate_final_modifier_dependencies(
            {"x.document": Model()},
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
            record=record,
        )
        self.assertEqual(record.calls, [["left", "right"], ["left"], ["right"]])
        self.assertEqual(contract["dataContract"]["mainData"], {"left": "a"})

    def test_persisted_relation_modifier_dependencies_use_only_authorized_native_ids(self):
        for kind in ("one2many", "many2many"):
            for value in ([], [7, 9], False, None, [True], [0], [-1], [9007199254740992], [[6, 0, []]]):
                for denied in (False, True):
                    with self.subTest(kind=kind, value=value, denied=denied):
                        calls = []
                        class Model:
                            _fields = {"links": type("Field", (), {"type": kind})()}
                            def browse(self, identity):
                                calls.append(("browse", identity))
                                return self
                            def exists(self):
                                return self
                            def read(self, fields):
                                calls.append(("read", fields))
                                if denied:
                                    raise PermissionError("ACL or record rule denied")
                                return [{"links": value}]
                        contract = {"dataContract": {"mainData": {}}, "actionContract": {
                            "actionRuleList": [{"modifiers": {"invisible": {
                                "kind": "field_truthy", "field": "links"}}}]}}
                        self.module.hydrate_final_modifier_dependencies({"x.document": Model()}, contract,
                            model="x.document", record_id=42, view_type="form")
                        valid = value == [] or value == [7, 9]
                        self.assertEqual(contract["dataContract"]["mainData"],
                            {"links": value} if valid and not denied else {})
                        self.assertEqual(calls, [("browse", 42), ("read", ["links"])])
                        self.assertNotIn("nativeModifierRelationSnapshots", contract["dataContract"]["dataMeta"])

    def test_persisted_visible_relation_without_modifier_dependency_is_not_read(self):
        class Model:
            _fields = {"links": type("Field", (), {"type": "one2many"})()}
            def browse(self, identity):
                raise AssertionError("layout alone must not expand relation reads")
        contract = {"dataContract": {"mainData": {}},
            "layoutContract": {"containerTree": [{"widgetId": "field.links", "name": "links"}]},
            "statusContract": {"widgetStatus": [{"widgetId": "field.links", "visible": True}]}}
        self.module.hydrate_final_modifier_dependencies({"x.document": Model()}, contract,
            model="x.document", record_id=42, view_type="form")
        self.assertEqual(contract["dataContract"]["mainData"], {})

    def test_persisted_existing_relation_dependency_is_not_overwritten(self):
        class Model:
            _fields = {"links": type("Field", (), {"type": "many2many"})()}
            def browse(self, identity):
                raise AssertionError("existing snapshot must not be overwritten")
        contract = {"dataContract": {"mainData": {"links": [9]}}, "actionContract": {
            "actionRuleList": [{"modifiers": {"invisible": {"kind": "field_truthy", "field": "links"}}}]}}
        self.module.hydrate_final_modifier_dependencies({"x.document": Model()}, contract,
            model="x.document", record_id=42, view_type="form")
        self.assertEqual(contract["dataContract"]["mainData"], {"links": [9]})

    def test_persisted_child_parent_operand_hydrates_and_preserves_read_denial(self):
        for denied in (False, True):
            calls = []
            class Model:
                _fields = {"amount": type("Field", (), {"type": "float"})()}
                def browse(self, identity):
                    self_identity = identity
                    calls.append(("browse", self_identity))
                    return self
                def exists(self):
                    return self
                def read(self, fields):
                    calls.append(("read", fields))
                    if denied:
                        raise PermissionError("record rule denied")
                    return [{"amount": 23}]
            contract = {"dataContract": {"mainData": {}}, "layoutContract": {"containerTree": [{
                "subview": {"tree": {"modifiers": {"readonly": {
                    "kind": "value_compare", "semantics": "python", "operator": ">",
                    "left": {"kind": "field_value", "field": "parent.amount"},
                    "right": {"kind": "context_get", "key": "limit", "default": 0},
                }}}}
            }]}}
            self.module.hydrate_final_modifier_dependencies({"x.document": Model()}, contract,
                model="x.document", record_id=42, view_type="form")
            self.assertEqual(calls, [("browse", 42), ("read", ["amount"])])
            self.assertEqual(contract["dataContract"]["mainData"], {} if denied else {"amount": 23})

    def test_final_modifier_hydration_performs_no_read_without_missing_dependency(self):
        class _Model:
            _fields = {"type": type("Field", (), {"type": "selection"})()}

            def browse(self, _record_id):
                raise AssertionError("record read must not occur")

        handler = self.module.UiContractV2Handler(env={"x.document": _Model()})
        contract = {
            "actionContract": {"actionRuleList": []},
            "dataContract": {"mainData": {"name": "Document"}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(contract["dataContract"]["mainData"], {"name": "Document"})

    def test_final_modifier_hydration_runs_after_runtime_action_projection(self):
        observed = {}
        original_hydrate = self.module.hydrate_final_modifier_dependencies

        def _capture_hydration(_env, contract, **_kwargs):
            observed["projected"] = self.module._captured.get("runtime_business_actions_projected")
            observed["contract"] = contract

        self.module.hydrate_final_modifier_dependencies = _capture_hydration
        try:
            result = self.module.UiContractV2Handler(env={}).handle(
                payload={"params": {"model": "res.partner", "view_type": "form"}},
            )
        finally:
            self.module.hydrate_final_modifier_dependencies = original_hydrate

        self.assertTrue(result.ok)
        self.assertTrue(observed["projected"])
        self.assertIs(observed["contract"], result.data["contract"])
        self.assertTrue(self.module._captured.get("final_layout_modifier_status_hydrated"))
        self.assertTrue(self.module._captured.get("final_action_modifier_status_hydrated"))

    def test_final_modifier_hydration_keeps_missing_value_fail_closed_on_read_denial(self):
        class _Record:
            def exists(self):
                return self

            def read(self, _fields):
                raise PermissionError("denied")

        class _Model:
            _fields = {"restricted_state": type("Field", (), {"type": "selection"})()}

            def browse(self, _record_id):
                return _Record()

        handler = self.module.UiContractV2Handler(env={"x.document": _Model()})
        contract = {
            "actionContract": {"actionRuleList": [{
                "modifiers": {
                    "invisible": {
                        "kind": "field_compare",
                        "field": "restricted_state",
                        "operator": "!=",
                        "value": "ready",
                    },
                },
            }]},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
        )

        self.assertNotIn("restricted_state", contract["dataContract"]["mainData"])

    def test_final_modifier_hydration_isolates_one_denied_dependency_field(self):
        class _Record:
            def exists(self):
                return self

            def read(self, fields):
                if fields == ["restricted_state"]:
                    raise PermissionError("denied")
                if fields == ["lifecycle_state"]:
                    return [{"lifecycle_state": "in_progress"}]
                raise AssertionError("unexpected fields: %r" % (fields,))

        class _Model:
            _fields = {
                "restricted_state": type("Field", (), {"type": "selection"})(),
                "lifecycle_state": type("Field", (), {"type": "selection"})(),
            }

            def browse(self, _record_id):
                return _Record()

        handler = self.module.UiContractV2Handler(env={"x.document": _Model()})
        contract = {
            "actionContract": {"actionRuleList": [
                {
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "restricted_state",
                            "operator": "!=",
                            "value": "ready",
                        },
                    },
                },
                {
                    "modifiers": {
                        "invisible": {
                            "kind": "field_compare",
                            "field": "lifecycle_state",
                            "operator": "!=",
                            "value": "draft",
                        },
                    },
                },
            ]},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="x.document",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(contract["dataContract"]["mainData"]["lifecycle_state"], "in_progress")
        self.assertNotIn("restricted_state", contract["dataContract"]["mainData"])

    def test_real_project_form_contract_uses_the_same_visible_hydration_closure(self):
        root = Path(__file__).resolve().parents[3]
        fixture_path = root / "docs/architecture/unified_page_contract_v2/examples/form_project.json"
        contract = json.loads(fixture_path.read_text(encoding="utf-8"))
        self.assertEqual(contract["pageInfo"]["model"], "project.project")
        contract["dataContract"]["mainData"] = {}

        class _Field:
            def __init__(self, field_type):
                self.type = field_type

        class _Record:
            def __init__(self):
                self.read_fields = []

            def exists(self):
                return self

            def read(self, fields):
                self.read_fields.append(list(fields))
                return [{"name": "Bridge Project", "stage_id": (7, "Started")}]

        class _Model:
            def __init__(self):
                self._fields = {"name": _Field("char"), "stage_id": _Field("many2one")}
                self.record = _Record()

            def browse(self, record_id):
                self.record_id = record_id
                return self.record

        model = _Model()
        handler = self.module.UiContractV2Handler(env={"project.project": model})

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="project.project",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(
            contract["dataContract"]["mainData"],
            {"name": "Bridge Project", "stage_id": (7, "Started")},
        )
        self.assertEqual(
            sorted(field for call in model.record.read_fields for field in call),
            ["name", "stage_id"],
        )

    def test_hidden_and_subordinate_fields_do_not_expand_visible_hydration(self):
        class _Model:
            _fields = {
                "hidden_fact": type("Field", (), {"type": "char"})(),
                "audit_fact": type("Field", (), {"type": "char"})(),
            }

            def browse(self, _record_id):
                raise AssertionError("hidden or subordinate fields must not be read")

        handler = self.module.UiContractV2Handler(env={"project.project": _Model()})
        contract = {
            "layoutContract": {"containerTree": [
                {"type": "field", "name": "hidden_fact", "widgetId": "field.hidden_fact"},
                {"type": "group", "formStructureRole": {"role": "audit"}, "children": [
                    {"type": "field", "name": "audit_fact", "widgetId": "field.audit_fact"},
                ]},
            ]},
            "formStructureContract": {"fieldRoles": {
                "hidden_fact": {"role": "summary"},
            }},
            "statusContract": {"widgetStatus": [
                {"widgetId": "field.hidden_fact", "visible": False},
                {"widgetId": "field.audit_fact", "visible": True},
            ]},
            "actionContract": {"actionRuleList": []},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="project.project",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(contract["dataContract"]["mainData"], {})

    def test_visible_layout_hydration_is_bounded_and_keeps_semantic_priority(self):
        ordinary = ["context_%02d" % index for index in range(50)]
        names = ordinary + ["late_summary"]

        class _Field:
            type = "char"

        class _Record:
            def __init__(self):
                self.read_fields = []

            def exists(self):
                return self

            def read(self, fields):
                self.read_fields.append(list(fields))
                return [{name: name for name in fields}]

        record = _Record()

        class _Model:
            _fields = {name: _Field() for name in names}

            def browse(self, _record_id):
                return record

        handler = self.module.UiContractV2Handler(env={"project.project": _Model()})
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "group",
                "children": [
                    {"type": "field", "name": name, "widgetId": "field.%s" % name}
                    for name in names
                ],
            }]},
            "formStructureContract": {"fieldRoles": {"late_summary": {"role": "summary"}}},
            "statusContract": {"widgetStatus": [
                {"widgetId": "field.%s" % name, "visible": True}
                for name in names
            ]},
            "actionContract": {"actionRuleList": []},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="project.project",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(len(record.read_fields), 1)
        self.assertEqual(len(record.read_fields[0]), 40)
        self.assertEqual(record.read_fields[0][0], "late_summary")
        self.assertIn("late_summary", contract["dataContract"]["mainData"])

    def test_hidden_fact_field_hydrates_but_unreferenced_hidden_field_does_not(self):
        read_calls = []

        class _Field:
            def __init__(self, field_type):
                self.type = field_type

        class _Record:
            def exists(self):
                return self

            def read(self, fields):
                read_calls.append(list(fields))
                if fields == ["fact_count"]:
                    return [{"fact_count": 4}]
                raise AssertionError("unexpected fields: %r" % (fields,))

        record = _Record()

        class _Model:
            _fields = {
                "fact_count": _Field("integer"),
                "hidden_note": _Field("char"),
            }

            def browse(self, _record_id):
                return record

        handler = self.module.UiContractV2Handler(env={"project.project": _Model()})
        contract = {
            "layoutContract": {"containerTree": [
                {"fieldInfo": {"name": "fact_count", "sc_ui_usage": "fact"}},
                {"fieldInfo": {"name": "hidden_note", "sc_ui_usage": "display"}},
            ]},
            "formStructureContract": {"fieldRoles": {}},
            "statusContract": {"widgetStatus": []},
            "actionContract": {"actionRuleList": []},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="project.project",
            record_id=42,
            view_type="form",
        )

        self.assertEqual(read_calls, [["fact_count"]])
        self.assertEqual(contract["dataContract"]["mainData"]["fact_count"], 4)
        self.assertNotIn("hidden_note", contract["dataContract"]["mainData"])

    def test_visible_layout_hydration_fails_closed_on_read_denial(self):
        class _Record:
            def exists(self):
                return self

            def read(self, _fields):
                raise PermissionError("denied")

        class _Model:
            _fields = {"restricted_summary": type("Field", (), {"type": "char"})()}

            def browse(self, _record_id):
                return _Record()

        handler = self.module.UiContractV2Handler(env={"project.project": _Model()})
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "field",
                "name": "restricted_summary",
                "widgetId": "field.restricted_summary",
            }]},
            "formStructureContract": {"fieldRoles": {
                "restricted_summary": {"role": "summary"},
            }},
            "statusContract": {"widgetStatus": [{
                "widgetId": "field.restricted_summary",
                "visible": True,
            }]},
            "actionContract": {"actionRuleList": []},
            "dataContract": {"mainData": {}},
        }

        self.module.hydrate_final_modifier_dependencies(
            handler.env,
            contract,
            model="project.project",
            record_id=42,
            view_type="form",
        )

        self.assertNotIn("restricted_summary", contract["dataContract"]["mainData"])

    def test_group_entitlement_is_resolved_and_requirement_is_not_leaked(self):
        user = types.SimpleNamespace(has_group=lambda xmlid: xmlid == "base.group_system")
        handler = self.module.UiContractV2Handler(env=types.SimpleNamespace(user=user))
        source = {
            "action_policies": {
                "approve": {
                    "enabled_when": {
                        "required_groups": ["base.group_system"],
                        "profiles": ["edit"],
                    }
                }
            }
        }

        handler._project_action_group_entitlements(source)

        policy = source["action_policies"]["approve"]
        self.assertTrue(policy["enabled"])
        self.assertTrue(policy["entitlement_evaluated"])
        self.assertNotIn("required_groups", policy["enabled_when"])

    def test_group_entitlement_fails_closed(self):
        user = types.SimpleNamespace(has_group=lambda _xmlid: False)
        handler = self.module.UiContractV2Handler(env=types.SimpleNamespace(user=user))
        source = {
            "action_policies": {
                "approve": {"enabled_when": {"required_groups": ["base.group_system"]}}
            }
        }

        handler._project_action_group_entitlements(source)

        policy = source["action_policies"]["approve"]
        self.assertFalse(policy["enabled"])
        self.assertEqual(policy["reason_code"], "ACTION_GROUP_ACCESS_DENIED")
        self.assertNotIn("required_groups", policy["enabled_when"])

    def test_native_button_payload_groups_enter_authoritative_policy(self):
        root = Path(__file__).resolve().parents[1]
        module_name = "test.contract_governance_form_actions"
        spec = importlib.util.spec_from_file_location(
            module_name,
            root / "utils" / "contract_governance_form_actions.py",
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        policies = module.build_form_action_policies(
            {
                "fields": {},
                "buttons": [{
                    "key": "payment_submit",
                    "label": "提交",
                    "semantic": "primary_action",
                    "payload": {
                        "method": "action_submit",
                        "type": "object",
                        "groups_xmlids": [
                            "smart_construction_core.group_sc_cap_business_initiator",
                            "smart_construction_core.group_sc_cap_finance_user",
                        ],
                    },
                }],
            },
            required_fields=[],
            scene_profile="",
        )

        required = policies["payment_submit"]["enabled_when"]["required_groups"]
        self.assertEqual(
            required,
            [
                "smart_construction_core.group_sc_cap_business_initiator",
                "smart_construction_core.group_sc_cap_finance_user",
            ],
        )
        self.assertEqual(
            policies["payment_submit"]["visible_profiles"],
            ["create", "edit", "readonly"],
        )
        self.assertEqual(
            policies["payment_submit"]["enabled_when"]["profiles"],
            ["create", "edit", "readonly"],
        )

    def test_scene_action_binding_accepts_authoritative_target(self):
        self.module.load_scenes_from_db_or_fallback = lambda *args, **kwargs: {
            "scenes": [{"key": "contract.income", "target": {"action_id": 786}}]
        }
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding(
            {"scene_key": "contract.income", "action_id": 786}
        )

        self.assertIsNone(result)

    def test_scene_action_binding_rejects_unregistered_scene_hint(self):
        self.module.load_scenes_from_db_or_fallback = lambda *args, **kwargs: {
            "scenes": [{"key": "workspace.home", "target": {"action_id": 1}}]
        }
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding(
            {"scene_key": "projects.list", "action_id": 519}
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])

    def test_scene_action_binding_rejects_actionless_native_page_scene(self):
        self.module.load_scenes_from_db_or_fallback = lambda *args, **kwargs: {
            "scenes": [{"key": "projects.list", "target": {"route": "/s/projects.list"}}]
        }
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding(
            {"scene_key": "projects.list", "action_id": 519}
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("lacks native action target", result.error["message"])

    def test_scene_action_binding_rejects_missing_action_for_authoritative_target(self):
        self.module.load_scenes_from_db_or_fallback = lambda *args, **kwargs: {
            "scenes": [{"key": "contract.income", "target": {"action_id": 786}}]
        }
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding({"scene_key": "contract.income"})

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])

    def test_scene_action_binding_rejects_parallel_action(self):
        self.module.load_scenes_from_db_or_fallback = lambda *args, **kwargs: {
            "scenes": [{"key": "contract.income", "target": {"action_id": 786}}]
        }
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding(
            {"scene_key": "contract.income", "action_id": 999}
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])

    def test_scene_action_binding_fails_before_registry_load_without_scene_key(self):
        loads = []

        def _must_not_load(*args, **kwargs):
            loads.append(1)
            raise AssertionError("scene registry must not load for a scene-less request")

        self.module.load_scenes_from_db_or_fallback = _must_not_load
        handler = self.module.UiContractV2Handler(env=object())

        result = handler._validate_scene_action_binding({"action_id": 878, "menu_id": 559})

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 409)
        self.assertIn("SCENE_ADMISSION_REQUIRED", result.error["message"])
        self.assertEqual(loads, [])

    def test_scene_action_binding_fails_before_registry_load_for_blank_scene_key(self):
        loads = []

        def _must_not_load(*args, **kwargs):
            loads.append(1)
            raise AssertionError("scene registry must not load for a blank scene key")

        self.module.load_scenes_from_db_or_fallback = _must_not_load
        handler = self.module.UiContractV2Handler(env=object())

        for params in (
            {"scene_key": "   ", "action_id": 878},
            {"sceneKey": "", "action_id": 878},
        ):
            result = handler._validate_scene_action_binding(params)
            self.assertFalse(result.ok)
            self.assertEqual(result.code, 409)
            self.assertIn("SCENE_ADMISSION_REQUIRED", result.error["message"])
        self.assertEqual(loads, [])

    def test_scene_action_binding_still_loads_and_rejects_for_scene_key(self):
        loads = []

        def _load(*args, **kwargs):
            loads.append(1)
            return {"scenes": [{"key": "contract.income", "target": {"action_id": 786}}]}

        self.module.load_scenes_from_db_or_fallback = _load
        handler = self.module.UiContractV2Handler(env=object())

        accepted = handler._validate_scene_action_binding(
            {"scene_key": "contract.income", "action_id": 786}
        )
        self.assertIsNone(accepted)

        rejected = handler._validate_scene_action_binding(
            {"scene_key": "contract.income", "action_id": 999}
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(rejected.code, 409)
        self.assertIn("SCENE_ADMISSION_INVALID", rejected.error["message"])

        camel = handler._validate_scene_action_binding(
            {"sceneKey": "contract.income", "actionId": 999}
        )
        self.assertFalse(camel.ok)
        self.assertEqual(camel.code, 409)

        self.assertEqual(len(loads), 3)

    def test_scene_binding_uses_effective_declaration_without_tile_projection(self):
        from unittest.mock import patch
        declaration_env = object()
        handler = self.module.UiContractV2Handler(
            env=object(),
            su_env=declaration_env,
        )
        declarations = [{"code": "contract.income", "target": {"action_id": 786}}]
        with patch.object(self.module, "call_extension_hook_first_compatible", return_value={"declarations": declarations}) as hook, \
             patch.object(self.module, "load_scenes_from_db_or_fallback", side_effect=AssertionError("unused tile projection")):
            self.assertIsNone(handler._validate_scene_action_binding(
                {"scene_key": "contract.income", "action_id": 786}))
            for params in ({"scene_key": "contract.income"},
                           {"sceneKey": "contract.income", "actionId": 999}):
                result = handler._validate_scene_action_binding(params)
                self.assertFalse(result.ok)
                self.assertEqual(result.code, 409)
                self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])
            hook.assert_called_with(
                declaration_env,
                "smart_core_delivery_scene_declarations",
                declaration_env,
                optional_kwargs={"scene_key": "contract.income"},
            )
        self.assertEqual(declarations, [{"code": "contract.income", "target": {"action_id": 786}}])

    def test_scene_binding_empty_declaration_fails_closed(self):
        from unittest.mock import patch
        handler = self.module.UiContractV2Handler(env=object())
        with patch.object(self.module, "call_extension_hook_first_compatible", return_value=[]), \
             patch.object(
                 self.module,
                 "load_scenes_from_db_or_fallback",
                 return_value={"scenes": []},
             ) as fallback:
            result = handler._validate_scene_action_binding(
                {"scene_key": "contract.income", "action_id": 786})
            self.assertFalse(result.ok)
            self.assertEqual(result.code, 409)
            self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])
            fallback.assert_called_once()

    def test_scene_binding_legacy_provider_retains_rejection(self):
        from unittest.mock import patch
        handler = self.module.UiContractV2Handler(env=object())
        for declaration in (None, {}):
            with self.subTest(declaration=declaration), \
                 patch.object(self.module, "call_extension_hook_first_compatible", return_value=declaration), \
                 patch.object(self.module, "load_scenes_from_db_or_fallback", return_value={
                     "scenes": [{"code": "contract.income", "target": {"action_id": 786}}]
                 }) as legacy:
                result = handler._validate_scene_action_binding(
                    {"scene_key": "contract.income", "action_id": 999})
                self.assertFalse(result.ok)
                self.assertEqual(result.code, 409)
                self.assertIn("SCENE_ADMISSION_INVALID", result.error["message"])
                legacy.assert_called_once()

    def test_empty_scoped_scene_registry_does_not_reintroduce_fallback_declarations(self):
        handler = self.module.UiContractV2Handler(env=object())
        with patch.object(self.module, "call_extension_hook_first_compatible", return_value={"declarations": []}), patch.object(
            self.module, "load_scenes_from_db_or_fallback", side_effect=AssertionError("scoped registry is authoritative"),
        ):
            self.assertEqual(handler._scene_declarations("entry.example"), [])

    def test_scene_envelope_distinguishes_atomic_composite_and_technical_exemption(self):
        atomic = self.module._authority.resolve_scene_delivery_envelope(
            types.SimpleNamespace(company=types.SimpleNamespace(id=10), context={}),
            [{
                "code": "entry.smart_construction_core.menu_sc_project_initiation",
                "target": {"action_id": 796, "menu_id": 379, "model": "project.project"},
            }],
            {"scene_key": "entry.smart_construction_core.menu_sc_project_initiation"},
            lambda code, message: types.SimpleNamespace(ok=False, code=code, message=message),
            action_id=796,
            menu_id=379,
            model="project.project",
            view_type="form",
        )[0]
        composite = self.module._authority.resolve_scene_delivery_envelope(
            types.SimpleNamespace(company=types.SimpleNamespace(id=10), context={}),
            [{
                "code": "project.management",
                "scene_type": "workspace",
                "target": {"action_id": 797, "menu_id": 380, "model": "project.project"},
                "page": {"zones": [{"name": "main"}]},
                "providers": [{"key": "project.dashboard"}],
            }],
            {"scene_key": "project.management"},
            lambda code, message: types.SimpleNamespace(ok=False, code=code, message=message),
            action_id=797,
            menu_id=380,
            model="project.project",
            view_type="form",
        )[0]
        exempt = self.module._authority.resolve_scene_delivery_envelope(
            types.SimpleNamespace(company=types.SimpleNamespace(id=10), context={}),
            [],
            {},
            lambda code, message: types.SimpleNamespace(ok=False, code=code, message=message),
            model="project.project",
            view_type="tree",
        )[0]

        self.assertEqual(atomic["identity"]["organization"], "atomic")
        self.assertEqual(composite["identity"]["organization"], "composite")
        self.assertEqual(
            composite["composition"]["providerRefs"],
            ["project.dashboard"],
        )
        self.assertEqual(exempt["admission"]["mode"], "exempt")
        self.assertEqual(
            exempt["admission"]["reasonCode"],
            "TECHNICAL_MODEL_PROJECTION_EXEMPT",
        )

    def test_rejects_invalid_max_widgets(self):
        handler = self.module.UiContractV2Handler(env=object())

        result = handler.handle(payload={"params": {"model": "res.partner", "max_widgets": "bad"}})

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 400)
        self.assertEqual(result.error["message"], "max_widgets 无效")

    def test_route_context_projects_create_defaults_without_overriding_security_context(self):
        merged = self.module._merge_route_default_context(
            {"allowed_company_ids": [1], "company_id": 1},
            "{'default_settlement_fact_id': 27312, 'allowed_company_ids': [2]}",
        )

        self.assertEqual(merged["default_settlement_fact_id"], 27312)
        self.assertEqual(merged["allowed_company_ids"], [1])
        self.assertEqual(merged["company_id"], 1)

    def test_route_context_projects_operation_denials_but_never_grants(self):
        merged = self.module._merge_route_default_context(
            {},
            "{'create': False, 'no_edit': True, 'duplicate': True, 'default_phase_key': 'initiation'}",
        )
        self.assertIs(merged["create"], False)
        self.assertIs(merged["no_edit"], True)
        self.assertNotIn("duplicate", merged)
        self.assertEqual(merged["default_phase_key"], "initiation")

    def test_route_context_normalizes_denial_literals_and_preserves_existing_denials(self):
        # A string 'on' must normalize to the boolean the assembler recognizes
        # instead of overwriting the entry's boolean denial with a weaker value.
        merged = self.module._merge_route_default_context(
            {"no_create": True}, "{'no_create': 'on'}"
        )
        self.assertIs(merged["no_create"], True)

        # Valid JSON with lowercase false must not be dropped.
        merged = self.module._merge_route_default_context({}, '{"create": false}')
        self.assertIs(merged["create"], False)

        # A truthy route value must never loosen an existing denial.
        merged = self.module._merge_route_default_context(
            {"create": False}, "{'create': true}"
        )
        self.assertIs(merged["create"], False)

    def test_route_context_rejects_non_object_literals_without_raising(self):
        # A non-object route literal carries no operation facts. It must be
        # rejected by returning the trusted context unchanged, never by
        # calling .items() on a list, number or other non-dict value.
        for raw in ("[]", "'[]'", "1", "'1'", '"x"', "null"):
            with self.subTest(raw=raw):
                merged = self.module._merge_route_default_context(
                    {"no_create": True}, raw
                )
                self.assertIs(merged["no_create"], True)
                self.assertNotIn("create", merged)

    def test_rejects_zero_max_actions(self):
        handler = self.module.UiContractV2Handler(env=object())

        result = handler.handle(payload={"params": {"model": "res.partner", "maxActions": 0}})

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 400)
        self.assertEqual(result.error["message"], "max_actions 无效")

    def test_passes_parsed_trim_limits(self):
        handler = self.module.UiContractV2Handler(env=object())

        result = handler.handle(
            payload={
                "params": {
                    "model": "res.partner",
                    "maxWidgets": "8",
                    "max_actions": "3",
                    "maxContainers": "2",
                }
            }
        )

        self.assertTrue(result.ok)
        trim_kwargs = self.module._captured["trim_kwargs"]
        self.assertEqual(trim_kwargs["max_widgets"], 8)
        self.assertEqual(trim_kwargs["max_actions"], 3)
        self.assertEqual(trim_kwargs["max_containers"], 2)
        self.assertTrue(self.module._captured["runtime_business_actions_projected"])

    def test_request_adapter_merges_nested_params_over_top_level_payload(self):
        handler = self.module.UiContractV2Handler(
            env=object(),
            params={"model": "fallback.model"},
        )

        params = handler._params({
            "model": "outer.model",
            "params": {
                "model": "inner.model",
                "viewType": "list",
            },
        })
        ui_params = handler._ui_contract_params(params)

        self.assertEqual(params["model"], "inner.model")
        self.assertEqual(ui_params["view_type"], "tree")
        self.assertEqual(ui_params["viewType"], "tree")
        self.assertEqual(ui_params["op"], "model")

    def test_projection_applies_field_policies_to_widget_status(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": "field.name",
                        "visible": True,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "edit",
                    }
                ]
            }
        }
        source = {
            "render_profile": "readonly",
            "field_policies": {
                "name": {"readonly_profiles": ["readonly"]},
                "amount": {"visible": False},
            },
        }

        handler._apply_field_policies_to_v2_status(contract, source)

        rows = {
            row["widgetId"]: row
            for row in contract["statusContract"]["widgetStatus"]
        }
        self.assertTrue(rows["field.name"]["readonly"])
        self.assertEqual(rows["field.name"]["auth"], "read")
        self.assertFalse(rows["field.amount"]["visible"])
        self.assertEqual(rows["field.amount"]["auth"], "none")

    def test_projection_does_not_invent_form_profile_for_undeclared_list_contract(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {"layoutType": "list"},
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": "field.payment_basis_type",
                        "visible": True,
                        "readonly": True,
                        "required": False,
                        "disabled": False,
                        "auth": "read",
                    }
                ]
            },
        }
        source = {"field_policies": {"payment_basis_type": {"visible_profiles": ["create"]}}}

        handler._apply_field_policies_to_v2_status(contract, source)

        row = contract["statusContract"]["widgetStatus"][0]
        self.assertTrue(row["visible"])
        self.assertEqual(row["auth"], "read")

    def test_projection_keeps_absolute_policy_for_undeclared_list_contract(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {"layoutType": "list"},
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": "field.internal_note",
                        "visible": True,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "edit",
                    }
                ]
            },
        }
        source = {"field_policies": {"internal_note": {"visible": False}}}

        handler._apply_field_policies_to_v2_status(contract, source)

        row = contract["statusContract"]["widgetStatus"][0]
        self.assertFalse(row["visible"])
        self.assertEqual(row["auth"], "none")

    def test_projection_keeps_implicit_edit_profile_for_native_form_without_declaration(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {
                "layoutType": "form",
                "containerTree": [
                    {
                        "type": "field",
                        "containerType": "field",
                        "fieldCode": "amount",
                        "widgetId": "field.amount",
                        "containerId": "field.amount",
                    }
                ],
            },
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": "field.amount",
                        "visible": True,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "edit",
                    }
                ]
            },
        }
        source = {"field_policies": {"amount": {"readonly_profiles": ["edit"]}}}

        handler._apply_field_policies_to_v2_status(contract, source)

        row = contract["statusContract"]["widgetStatus"][0]
        self.assertTrue(row["readonly"])
        self.assertEqual(row["auth"], "read")
        self.assertEqual(
            set(row), {"widgetId", "visible", "readonly", "required", "disabled", "auth"}
        )

    def test_projection_applies_field_policy_to_native_form_occurrences_without_legacy_status(self):
        handler = self.module.UiContractV2Handler(env=object())
        first = "field.amount.occ.first"
        second = "field.amount.occ.second"
        contract = {
            "layoutContract": {
                "layoutType": "form",
                "containerTree": [{
                    "type": "group",
                    "containerType": "group",
                    "containerId": "group.amount",
                    "children": [
                        {"type": "field", "containerType": "field", "fieldCode": "amount", "widgetId": first, "containerId": first},
                        {"type": "field", "containerType": "field", "fieldCode": "amount", "widgetId": second, "containerId": second},
                    ],
                }],
            },
            "statusContract": {
                "widgetStatus": [
                    {"widgetId": "field.amount", "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                    {"widgetId": first, "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                    {"widgetId": second, "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                ]
            },
        }

        handler._apply_field_policies_to_v2_status(
            contract,
            {"render_profile": "readonly", "field_policies": {"amount": {"readonly_profiles": ["readonly"]}}},
        )

        rows = {row["widgetId"]: row for row in contract["statusContract"]["widgetStatus"]}
        self.assertEqual(set(rows), {first, second})
        self.assertTrue(rows[first]["readonly"])
        self.assertTrue(rows[second]["readonly"])
        self.assertEqual(rows[first]["auth"], "read")
        self.assertEqual(rows[second]["auth"], "read")

    def test_projection_tighten_only_preserves_native_restrictions_and_reapplies_policy(self):
        contract = {
            "statusContract": {
                "widgetStatus": [
                    {"widgetId": "field.state", "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                    {"widgetId": "field.native_readonly", "visible": True, "readonly": True, "required": False, "disabled": False, "auth": "read"},
                    {"widgetId": "field.native_visible", "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                    {"widgetId": "field.native_hidden", "visible": False, "readonly": False, "required": False, "disabled": False, "auth": "none"},
                ],
            },
        }
        source = {
            "render_profile": "create",
            "field_policies": {
                "state": {"readonly_profiles": ["create", "edit", "readonly"]},
                "native_readonly": {"readonly_profiles": ["readonly"]},
                "native_visible": {"visible_profiles": ["readonly"]},
                "native_hidden": {"visible_profiles": ["create"]},
            },
        }

        self.module._projection.apply_field_policies_to_v2_status(
            contract, source, tighten_only=True
        )

        rows = {row["widgetId"]: row for row in contract["statusContract"]["widgetStatus"]}
        self.assertTrue(rows["field.state"]["readonly"])
        self.assertEqual(rows["field.state"]["auth"], "read")
        self.assertTrue(rows["field.native_readonly"]["readonly"])
        self.assertEqual(rows["field.native_readonly"]["auth"], "read")
        self.assertFalse(rows["field.native_visible"]["visible"])
        self.assertEqual(rows["field.native_visible"]["auth"], "none")
        self.assertFalse(rows["field.native_hidden"]["visible"])
        self.assertEqual(rows["field.native_hidden"]["auth"], "none")

    def test_native_form_policy_never_hides_a_required_occurrence(self):
        """A render-profile policy may tighten semantics, not structure.

        A native form declares its own field visibility.  When the delivered
        native status says an occurrence is required for this profile, a form
        policy must not deliver it hidden, because that pair is unsatisfiable
        and would reintroduce a second structure owner.
        """
        required_occ = "field.source_kind.occ.required"
        optional_occ = "field.source_kind.occ.optional"
        natively_hidden_occ = "field.source_kind.occ.hidden"
        contract = {
            "layoutContract": {
                "layoutType": "form",
                "containerTree": [
                    {
                        "type": "group",
                        "containerType": "group",
                        "containerId": "group.identity",
                        "children": [
                            {"type": "field", "containerType": "field", "fieldCode": "source_kind", "widgetId": required_occ, "containerId": required_occ},
                            {"type": "field", "containerType": "field", "fieldCode": "source_kind", "widgetId": optional_occ, "containerId": optional_occ},
                            {"type": "field", "containerType": "field", "fieldCode": "source_kind", "widgetId": natively_hidden_occ, "containerId": natively_hidden_occ},
                        ],
                    }
                ],
            },
            "statusContract": {
                "widgetStatus": [
                    {"widgetId": required_occ, "visible": True, "readonly": False, "required": True, "disabled": False, "auth": "edit"},
                    {"widgetId": optional_occ, "visible": True, "readonly": False, "required": False, "disabled": False, "auth": "edit"},
                    {"widgetId": natively_hidden_occ, "visible": False, "readonly": True, "required": False, "disabled": False, "auth": "none", "reasonCode": "NATIVE_MODIFIER_INVISIBLE"},
                ]
            },
        }
        source = {
            "render_profile": "create",
            "field_policies": {
                "source_kind": {
                    "visible_profiles": ["edit", "readonly"],
                    "readonly_profiles": ["create", "edit", "readonly"],
                }
            },
        }

        self.module._projection.apply_field_policies_to_v2_status(contract, source)

        rows = {row["widgetId"]: row for row in contract["statusContract"]["widgetStatus"]}
        # Required + natively visible: the policy keeps it rendered (readonly),
        # it must not be delivered as an invisible/unusable occurrence.
        self.assertTrue(rows[required_occ]["visible"])
        self.assertEqual(rows[required_occ]["auth"], "read")
        # Not required: the declared form policy still hides it.
        self.assertFalse(rows[optional_occ]["visible"])
        self.assertEqual(rows[optional_occ]["auth"], "none")
        # A native structural hide is never resurrected by this guard.
        self.assertFalse(rows[natively_hidden_occ]["visible"])
        self.assertEqual(rows[natively_hidden_occ]["auth"], "none")
        self.assertEqual(rows[natively_hidden_occ]["reasonCode"], "NATIVE_MODIFIER_INVISIBLE")

    def test_projection_marks_native_visible_layout_fields_editable(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "group",
                        "children": [
                            {"type": "field", "name": "name"},
                            {"type": "field", "name": "hidden", "attributes": {"invisible": "1"}},
                        ],
                    }
                ]
            },
            "statusContract": {
                "widgetStatus": [
                    {
                        "widgetId": "field.name",
                        "visible": False,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "none",
                    },
                    {
                        "widgetId": "field.hidden",
                        "visible": False,
                        "readonly": False,
                        "required": False,
                        "disabled": False,
                        "auth": "none",
                    },
                ]
            },
        }

        handler._ensure_native_layout_widget_status_visible(contract)

        rows = {
            row["widgetId"]: row
            for row in contract["statusContract"]["widgetStatus"]
        }
        self.assertTrue(rows["field.name"]["visible"])
        self.assertEqual(rows["field.name"]["auth"], "edit")
        self.assertFalse(rows["field.hidden"]["visible"])

    def test_projection_adds_status_for_late_native_form_occurrence(self):
        handler = self.module.UiContractV2Handler(env=object())
        occurrence_widget_id = "field.company_contractor_responsibility_state.occ.test"
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "group",
                        "children": [
                            {
                                "type": "field",
                                "name": "company_contractor_responsibility_state",
                                "widgetId": occurrence_widget_id,
                            }
                        ],
                    }
                ]
            },
            "statusContract": {"widgetStatus": []},
        }

        handler._normalize_final_layout_contract(contract)
        handler._ensure_native_layout_widget_status_visible(contract)

        rows = [
            row
            for row in contract["statusContract"]["widgetStatus"]
            if row.get("widgetId") == occurrence_widget_id
        ]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["auth"], "edit")
        self.assertTrue(rows[0]["visible"])

    def test_projection_adds_status_for_late_hidden_native_form_occurrence(self):
        handler = self.module.UiContractV2Handler(env=object())
        occurrence_widget_id = "field.company_contractor_responsibility_summary_id.occ.test"
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "group",
                        "children": [
                            {
                                "type": "field",
                                "name": "company_contractor_responsibility_summary_id",
                                "widgetId": occurrence_widget_id,
                                "attributes": {"invisible": "1"},
                            }
                        ],
                    }
                ]
            },
            "statusContract": {"widgetStatus": []},
        }

        handler._normalize_final_layout_contract(contract)
        handler._ensure_native_layout_widget_status_visible(contract)

        rows = [
            row
            for row in contract["statusContract"]["widgetStatus"]
            if row.get("widgetId") == occurrence_widget_id
        ]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["auth"], "none")
        self.assertFalse(rows[0]["visible"])

    def test_layout_governance_applies_group_columns_and_visibility(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "business_operation_profile": {
                "form_structure_governance": {
                    "form_columns": 3,
                    "group_columns": {"基础信息": 2},
                    "group_visibility": {"隐藏区": False},
                }
            }
        }
        node = {"type": "group", "string": "基础信息"}

        handler._apply_form_layout_governance_to_group(
            node,
            "基础信息",
            source_contract=source_contract,
        )

        self.assertEqual(handler._form_layout_governance_columns(source_contract), 3)
        self.assertEqual(handler._form_layout_governance_columns(source_contract, "基础信息"), 2)
        self.assertFalse(
            handler._form_layout_group_visible_from_governance(
                handler._form_layout_governance(source_contract),
                "隐藏区",
            )
        )
        self.assertEqual(node["cols"], 2)
        self.assertEqual(node["columns"], 2)
        self.assertEqual(node["attributes"]["col"], "2")

    def test_form_orchestration_reorders_legacy_visible_widget_list(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "fields": [
                                {"name": "legacy_visible_02", "sequence": 10},
                                {"name": "legacy_visible_01", "sequence": 20},
                            ]
                        }
                    }
                }
            }

        class _ContractModel:
            def _effective_view_orchestration_contracts(self, *args, **kwargs):
                return [_Config()]

        class _Env:
            def __contains__(self, key):
                return key == "ui.business.config.contract"

            def __getitem__(self, key):
                if key == "ui.business.config.contract":
                    return _ContractModel()
                raise KeyError(key)

        handler = self.module.UiContractV2Handler(env=_Env())
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "header",
                        "widgetList": [],
                        "children": [],
                    }
                ]
            }
        }
        source = {
            "model": "project.material.plan",
            "action_id": 525,
            "list_profile": {
                "columns": ["legacy_visible_01", "legacy_visible_02", "legacy_visible_03"],
                "column_labels": {
                    "legacy_visible_01": "单据状态",
                    "legacy_visible_02": "单据编号",
                    "legacy_visible_03": "单据日期",
                },
            },
            "fields": {
                "legacy_visible_01": {"type": "char"},
                "legacy_visible_02": {"type": "char"},
                "legacy_visible_03": {"type": "char"},
            },
        }

        handler._apply_legacy_visible_list_layout(contract, source)

        widgets = contract["layoutContract"]["containerTree"][0]["widgetList"]
        self.assertEqual(
            [widget["fieldCode"] for widget in widgets],
            ["legacy_visible_02", "legacy_visible_01", "legacy_visible_03"],
        )

    def test_scene_contract_distinguishes_no_admission_from_a_malformed_declaration(self):
        handler = self.module.UiContractV2Handler(env=object())
        params = {"scene_key": "entry.smart_construction_core.menu_sc_project_project"}
        with patch.object(handler, "_scene_declaration", side_effect=[{}, {"code": params["scene_key"]}]):
            denied = handler._handle_scene_contract(params, client_type="web_pc", delivery_profile="full")
            malformed = handler._handle_scene_contract(params, client_type="web_pc", delivery_profile="full")

        self.assertEqual(denied.code, 403)
        self.assertEqual(denied.error["reason_code"], "SCENE_NATIVE_TARGET_NOT_AUTHORIZED")
        self.assertEqual(malformed.code, 409)
        self.assertIn("SCENE_NATIVE_TARGET_INVALID", malformed.error["message"])

    def test_scene_contract_rejects_invalid_trim_limit(self):
        handler = self.module.UiContractV2Handler(env=object())

        result = handler.handle(
            payload={
                "params": {
                    "source_type": "scene_contract",
                    "scene_key": "workspace.home",
                    "max_containers": "bad",
                }
            }
        )

        self.assertFalse(result.ok)
        self.assertEqual(result.code, 400)
        self.assertEqual(result.error["message"], "max_containers 无效")

    def test_form_record_contract_requests_record_data(self):
        handler = self.module.UiContractV2Handler(env={})

        result = handler.handle(
            payload={
                "params": {
                    "model": "res.partner",
                    "view_type": "form",
                    "record_id": 42,
                    "render_profile": "edit",
                }
            }
        )

        self.assertTrue(result.ok)
        self.assertNotIn("ui_payloads", self.module._captured)
        payloads = self.module._captured["native_form_payloads"]
        self.assertTrue(payloads)
        model_payloads = [row for row in payloads if row.get("op") == "model" or row.get("subject") == "model"]
        self.assertTrue(model_payloads)
        self.assertTrue(model_payloads[-1]["with_data"])

    def test_list_contract_does_not_request_record_data(self):
        handler = self.module.UiContractV2Handler(env=object())

        result = handler.handle(
            payload={
                "params": {
                    "model": "res.partner",
                    "view_type": "tree",
                    "record_id": 42,
                }
            }
        )

        self.assertTrue(result.ok)
        payloads = self.module._captured["native_form_payloads"]
        self.assertTrue(payloads)
        model_payloads = [row for row in payloads if row.get("op") == "model" or row.get("subject") == "model"]
        self.assertTrue(model_payloads)
        self.assertFalse(model_payloads[-1].get("with_data"))

    def test_nested_source_record_is_promoted_to_v2_main_source(self):
        handler = self.module.UiContractV2Handler(env={})

        result = handler.handle(
            payload={
                "params": {
                    "model": "res.partner",
                    "view_type": "form",
                    "record_id": 42,
                }
            }
        )

        self.assertTrue(result.ok)
        self.assertEqual(
            self.module._captured["assembler_source"]["record"],
            {"id": 42, "name": "ACME"},
        )

    def test_action_open_injects_action_window_domain_context_and_title(self):
        class _Action:
            id = 949
            name = "工程进度款收入登记"
            res_model = "sc.receipt.income"
            domain = "[('source_kind', '=', 'receipt_income'), ('receipt_type', '=', '工程进度收款')]"
            context = "{'default_source_kind': 'receipt_income', 'default_receipt_type': '工程进度收款'}"

            def exists(self):
                return True

        class _ActionModel:
            def sudo(self):
                return self

            def browse(self, action_id):
                self.action_id = action_id
                return _Action()

        class _Env:
            def __getitem__(self, model):
                if model != "ir.actions.act_window":
                    raise KeyError(model)
                return _ActionModel()

        handler = self.module.UiContractV2Handler(env=_Env())

        result = handler.handle(payload={"params": {
            "op": "action_open",
            "action_id": 949,
            "scene_key": "entry.runtime.menu_0_action_949",
        }})

        self.assertTrue(result.ok)
        source = self.module._captured["assembler_source"]
        self.assertEqual(source["action_id"], 949)
        self.assertEqual(source["model"], "sc.receipt.income")
        self.assertEqual(source["title"], "工程进度款收入登记")
        self.assertEqual(source["head"]["title"], "工程进度款收入登记")
        self.assertEqual(
            source["domain"],
            [("source_kind", "=", "receipt_income"), ("receipt_type", "=", "工程进度收款")],
        )
        self.assertEqual(source["context"]["default_receipt_type"], "工程进度收款")
        self.assertEqual(source["domain_raw"], _Action.domain)
        self.assertEqual(
            self.module._captured["scene_envelope"]["identity"]["key"],
            "entry.runtime.menu_0_action_949",
        )
        self.assertEqual(
            source["scene_envelope"],
            self.module._captured["scene_envelope"],
        )

    def test_business_list_profile_keeps_contract_ledger_fields_visible(self):
        handler = self.module.UiContractV2Handler(env=object())
        columns = [{"name": f"field_{index}"} for index in range(24)]
        columns.extend([
            {"name": "operation_strategy"},
            {"name": "entry_user_text"},
            {"name": "entry_time"},
            {"name": "contract_duration_text"},
            {"name": "contract_payment_method_text"},
            {"name": "attachment_text"},
            {"name": "visible_contract_amount"},
        ])
        source_contract = {
            "views": {"tree": {"columns": columns}},
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=["visible_contract_amount"],
            note_field="",
            status_field="",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        profile_columns = source_contract["list_profile"]["columns"]
        self.assertEqual(len(profile_columns), 31)
        self.assertIn("operation_strategy", profile_columns)
        self.assertIn("entry_user_text", profile_columns)
        self.assertIn("entry_time", profile_columns)
        self.assertIn("contract_duration_text", profile_columns)
        self.assertIn("contract_payment_method_text", profile_columns)
        self.assertIn("attachment_text", profile_columns)
        self.assertIn("visible_contract_amount", profile_columns)
        self.assertEqual(
            source_contract["list_profile"]["preference_policy"]["must_request_columns"],
            profile_columns,
        )
        self.assertEqual(
            source_contract["list_profile"]["selection_policy"],
            {
                "enabled": True,
                "mode": "multiple",
                "scope": "current_page",
                "requires_batch_action": False,
                "action_source": "batch_policy.available_actions",
            },
        )
        self.assertEqual(
            source_contract["list_profile"]["primary_field"],
            source_contract["list_profile"]["row_primary"],
        )

    def test_business_list_profile_publishes_declared_primary_field(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "views": {
                "tree": {
                    "columns": [
                        {"name": "project_code"},
                        {"name": "name"},
                        {"name": "lifecycle_state"},
                    ],
                },
            },
            "list_profile": {
                "row_primary": "name",
                "row_secondary": "project_code",
                "status_field": "lifecycle_state",
            },
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="lifecycle_state",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        profile = source_contract["list_profile"]
        self.assertEqual(profile["primary_field"], "name")
        self.assertEqual(profile["row_primary"], "name")
        self.assertEqual(profile["status_field"], "lifecycle_state")

    def test_business_list_profile_preserves_business_config_column_order(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "state", "sequence": 10},
                                {"name": "name", "sequence": 10},
                                {"name": "project_id", "sequence": 10},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                self.request = (model_name, view_type, action_id)
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        config_model = _ConfigModel()
        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": config_model,
        }))
        source_contract = {
            "action_id": 949,
            "model": "sc.demo",
            "views": {"tree": {"columns": [{"name": "id"}, {"name": "name"}]}},
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=["fallback_field"],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        self.assertEqual(config_model.request, ("sc.demo", "tree", 949))
        self.assertEqual(
            source_contract["list_profile"]["columns"][:3],
            ["state", "name", "project_id"],
        )
        self.assertEqual(
            source_contract["views"]["tree"]["columns"][:3],
            ["state", "name", "project_id"],
        )

    def test_business_list_profile_keeps_configured_columns_with_duplicate_schema_labels(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "entry_user_text", "sequence": 10},
                                {"name": "source_created_by", "sequence": 20},
                                {"name": "entry_time", "sequence": 30},
                                {"name": "source_created_at", "sequence": 40},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        labels = {
            "entry_user_text": "录入人",
            "source_created_by": "来源录入人",
            "entry_time": "录入时间",
            "source_created_at": "来源录入时间",
        }
        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": _ConfigModel(),
        }))
        source_contract = {
            "action_id": 949,
            "model": "sc.demo",
            "views": {
                "tree": {
                    "columns": [
                        "entry_user_text",
                        "source_created_by",
                        "entry_time",
                        "source_created_at",
                    ],
                    "columns_schema": [
                        {"name": "entry_user_text", "label": "录入人"},
                        {"name": "source_created_by", "label": "录入人"},
                        {"name": "entry_time", "label": "录入时间"},
                        {"name": "source_created_at", "label": "录入时间"},
                    ],
                }
            },
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: labels.get(name, name),
            type_for=lambda name: "char",
        )

        self.assertEqual(
            source_contract["list_profile"]["columns"],
            ["entry_user_text", "source_created_by", "entry_time", "source_created_at"],
        )

    def test_business_list_profile_prefers_direct_product_configuration(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "document_no", "sequence": 10},
                                {"name": "project_id", "sequence": 20},
                                {"name": "source_created_by", "sequence": 30},
                                {"name": "source_created_at", "sequence": 40},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": _ConfigModel(),
            "sc.user.view.preference": _ForbiddenPreferenceModel(),
        }))
        source_contract = {
            "action_id": 856,
            "model": "sc.demo",
            "views": {
                "tree": {
                    "columns": ["document_no", "project_id", "source_created_by", "source_created_at"],
                }
            },
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        self.assertEqual(
            source_contract["list_profile"]["columns"],
            ["document_no", "project_id", "source_created_by", "source_created_at"],
        )
        self.assertEqual(
            source_contract["list_profile"]["column_policy"]["reason"],
            "business_list_config_contract_authoritative",
        )

    def test_business_list_profile_does_not_append_native_tail_to_direct_config(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "contract_name", "sequence": 10},
                                {"name": "contract_no", "sequence": 20},
                                {"name": "amount_total", "sequence": 30},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": _ConfigModel(),
        }))
        source_contract = {
            "action_id": 669,
            "model": "sc.general.contract",
            "views": {
                "tree": {
                    "columns": [
                        "contract_name",
                        "contract_no",
                        "amount_total",
                        "state",
                        "project_id",
                    ],
                }
            },
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        self.assertEqual(
            source_contract["list_profile"]["columns"],
            ["contract_name", "contract_no", "amount_total"],
        )

    def test_business_list_profile_does_not_extend_direct_config_with_existing_profile(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "legacy_visible_status", "sequence": 10},
                                {"name": "legacy_visible_project", "sequence": 20},
                                {"name": "source_created_by", "sequence": 30},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": _ConfigModel(),
        }))
        source_contract = {
            "action_id": 525,
            "model": "sc.material.plan",
            "views": {"tree": {"columns": []}},
            "list_profile": {
                "columns": ["name", "project_id", "state"],
                "column_labels": {"name": "名称", "project_id": "项目", "state": "状态"},
            },
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=["name", "project_id", "state"],
            amount_fields=[],
            note_field="remark",
            status_field="state",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        self.assertEqual(
            source_contract["list_profile"]["columns"],
            ["legacy_visible_status", "legacy_visible_project", "source_created_by"],
        )
        self.assertEqual(
            source_contract["list_profile"]["column_policy"]["reason"],
            "business_list_config_contract_authoritative",
        )

    def test_business_list_config_preserves_native_optional_hide_defaults(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "name", "label": "单位名称", "sequence": 10},
                                {"name": "sc_source_project_name", "sequence": 20},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        handler = self.module.UiContractV2Handler(env=_Env({
            "ui.business.config.contract": _ConfigModel(),
        }))
        source_contract = {
            "action_id": 786,
            "model": "res.partner",
            "views": {
                "tree": {
                    "columns": ["name", "sc_source_project_name"],
                    "columns_schema": [
                        {"name": "name", "string": "单位名称", "type": "char"},
                        {
                            "name": "sc_source_project_name",
                            "string": "sc_source_project_name",
                            "type": "char",
                            "optional": "hide",
                        },
                    ],
                }
            },
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: name,
            type_for=lambda name: "char",
        )

        profile = source_contract["list_profile"]
        self.assertEqual(profile["columns"], ["name", "sc_source_project_name"])
        self.assertEqual(profile["hidden_columns"], ["sc_source_project_name"])
        schema = {
            row["name"]: row
            for row in source_contract["views"]["tree"]["columns_schema"]
        }
        self.assertEqual(schema["sc_source_project_name"]["optional"], "hide")

    def test_native_tree_labels_override_generic_field_metadata_without_business_config(self):
        handler = self.module.UiContractV2Handler(env={})
        source_contract = {
            "model": "res.partner",
            "fields": {
                "company_type": {"string": "Company Type", "type": "selection"},
                "mobile": {"string": "Mobile", "type": "char"},
            },
            "views": {
                "tree": {
                    "columns": ["company_type", "mobile"],
                    "columns_schema": [
                        {"name": "company_type", "string": "客户类型", "type": "selection"},
                        {"name": "mobile", "string": "手机", "type": "char", "optional": "hide"},
                    ],
                }
            },
            "list_profile": {},
        }

        handler._merge_business_list_profile(
            source_contract,
            common_fields=[],
            amount_fields=[],
            note_field="",
            status_field="",
            label_for=lambda name: source_contract["fields"][name]["string"],
            type_for=lambda name: source_contract["fields"][name]["type"],
        )

        profile = source_contract["list_profile"]
        self.assertEqual(profile["column_labels"]["company_type"], "客户类型")
        self.assertEqual(profile["column_labels"]["mobile"], "手机")
        self.assertIn("mobile", profile["hidden_columns"])

    def test_business_list_visibility_policy_overrides_stale_published_defaults(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "name", "sequence": 10},
                                {"name": "sc_business_role_label", "sequence": 20},
                                {"name": "sc_source_project_name", "sequence": 30},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        original_hook = self.module.call_extension_hook_first

        def hook(_env, name, *_args, **_kwargs):
            if name == "smart_core_business_list_default_visibility":
                return {
                    "res.partner": {
                        "visible": ["name", "sc_contact_name"],
                        "hidden": ["sc_business_role_label", "sc_source_project_name"],
                        "roles": {"name": "description", "sc_contact_name": "text"},
                    }
                }
            return None

        self.module.call_extension_hook_first = hook
        try:
            handler = self.module.UiContractV2Handler(env=_Env({
                "ui.business.config.contract": _ConfigModel(),
            }))
            source_contract = {
                "action_id": 786,
                "model": "res.partner",
                "fields": {
                    "name": {},
                    "sc_contact_name": {},
                    "sc_business_role_label": {},
                    "sc_source_project_name": {},
                },
                "views": {"tree": {"columns": ["name", "sc_contact_name"]}},
                "list_profile": {},
            }

            handler._merge_business_list_profile(
                source_contract,
                common_fields=[],
                amount_fields=[],
                note_field="",
                status_field="",
                label_for=lambda name: name,
                type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        profile = source_contract["list_profile"]
        self.assertEqual(profile["columns"][:2], ["name", "sc_contact_name"])
        self.assertIn("sc_business_role_label", profile["hidden_columns"])
        self.assertIn("sc_source_project_name", profile["hidden_columns"])
        schema = {row["name"]: row for row in source_contract["views"]["tree"]["columns_schema"]}
        self.assertEqual(schema["sc_source_project_name"]["optional"], "hide")
        self.assertEqual(schema["name"]["cell_role"], "description")
        self.assertEqual(schema["sc_contact_name"]["cell_role"], "text")

    def test_canonical_visibility_keeps_action_specific_hidden_over_product_default(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "name", "sequence": 10},
                                {"name": "next_action", "sequence": 20, "visible": False},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"visible": ["name", "next_action"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env=_Env({
                "ui.business.config.contract": _ConfigModel(),
            }))
            source_contract = {
                "action_id": 17,
                "model": "x.document",
                "fields": {"name": {}, "next_action": {}},
                "views": {
                    "tree": {
                        "columns": ["name", "next_action"],
                        "columns_schema": [
                            {"name": "name", "type": "char"},
                            {"name": "next_action", "type": "char", "optional": "hide"},
                        ],
                    }
                },
                "list_profile": {"hidden_columns": ["next_action"]},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        profile = source_contract["list_profile"]
        schema = {row["name"]: row for row in source_contract["views"]["tree"]["columns_schema"]}
        self.assertIn("next_action", profile["hidden_columns"])
        self.assertEqual(schema["next_action"]["optional"], "hide")

    def test_canonical_visibility_uses_one_result_for_profile_and_schema(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {
                "visible": ["name", "next_action"],
                "hidden": ["recorded_at"],
            },
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            source_contract = {
                "model": "x.document",
                "fields": {"name": {}, "next_action": {}, "recorded_at": {}},
                "views": {
                    "tree": {
                        "columns": ["name", "next_action", "recorded_at"],
                        "columns_schema": [
                            {"name": "name", "type": "char"},
                            {"name": "next_action", "type": "char", "optional": "hide"},
                            {"name": "recorded_at", "type": "datetime"},
                        ],
                    }
                },
                "list_profile": {"hidden_columns": ["next_action"]},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        profile = source_contract["list_profile"]
        schema = {row["name"]: row for row in source_contract["views"]["tree"]["columns_schema"]}
        self.assertNotIn("next_action", profile["hidden_columns"])
        self.assertEqual(schema["next_action"]["optional"], "show")
        self.assertIn("recorded_at", profile["hidden_columns"])
        self.assertEqual(schema["recorded_at"]["optional"], "hide")
        self.assertIn("next_action", source_contract["_canonical_list_visible_status_fields"])
        self.assertNotIn("recorded_at", source_contract["_canonical_list_visible_status_fields"])

    def test_canonical_list_visibility_also_updates_final_widget_status(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [
                        {
                            "widgetId": "field.next_action",
                            "widgetType": "table",
                            "fieldCode": "next_action",
                            "componentKey": "sc.table.data",
                        },
                        {
                            "widgetId": "field.recorded_at",
                            "widgetType": "table",
                            "fieldCode": "recorded_at",
                            "componentKey": "sc.table.data",
                        },
                    ],
                }],
            },
            "statusContract": {
                "widgetStatus": [
                    {"widgetId": "field.next_action", "visible": False, "readonly": True, "auth": "none"},
                    {"widgetId": "field.recorded_at", "visible": True, "readonly": True, "auth": "read"},
                ],
            },
        }
        source_contract = {
            "_canonical_list_visible_status_fields": ["next_action"],
            "list_profile": {
                "columns": ["next_action", "recorded_at"],
                "hidden_columns": ["recorded_at"],
            },
        }

        handler._project_v2_source_policies(contract, source_contract)

        status = {
            row["widgetId"]: row
            for row in contract["statusContract"]["widgetStatus"]
        }
        self.assertTrue(status["field.next_action"]["visible"])
        self.assertEqual(status["field.next_action"]["auth"], "read")
        self.assertFalse(status["field.recorded_at"]["visible"])
        self.assertEqual(status["field.recorded_at"]["auth"], "none")

    def test_canonical_list_visibility_does_not_widen_explicit_field_policy(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.restricted_fact",
                        "widgetType": "table",
                        "fieldCode": "restricted_fact",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {
                "widgetStatus": [{
                    "widgetId": "field.restricted_fact",
                    "visible": False,
                    "readonly": True,
                    "auth": "none",
                }],
            },
        }
        source_contract = {
            "_canonical_list_visible_status_fields": [],
            "list_profile": {
                "columns": ["restricted_fact"],
                "hidden_columns": [],
            },
            "field_policies": {
                "restricted_fact": {"visible": False},
            },
        }

        handler._project_v2_source_policies(contract, source_contract)

        status = contract["statusContract"]["widgetStatus"][0]
        self.assertFalse(status["visible"])
        self.assertEqual(status["auth"], "none")

    def test_canonical_list_visibility_does_not_widen_native_modifier(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.conditional_fact",
                        "widgetType": "table",
                        "fieldCode": "conditional_fact",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {
                "widgetStatus": [{
                    "widgetId": "field.conditional_fact",
                    "visible": False,
                    "readonly": True,
                    "auth": "none",
                }],
            },
        }
        source_contract = {
            "_canonical_list_visible_status_fields": [],
            "views": {
                "tree": {
                    "columns_schema": [{
                        "name": "conditional_fact",
                        "optional": "show",
                        "column_invisible": "state != 'ready'",
                    }],
                },
            },
            "list_profile": {
                "columns": ["conditional_fact"],
                "hidden_columns": [],
            },
        }

        handler._project_v2_source_policies(contract, source_contract)

        status = contract["statusContract"]["widgetStatus"][0]
        self.assertFalse(status["visible"])
        self.assertEqual(status["auth"], "none")

    def test_canonical_recovery_marker_excludes_top_level_modifier_patch(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"visible": ["name", "conditional_fact"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            source_contract = {
                "model": "x.document",
                "fields": {"name": {}, "conditional_fact": {}},
                "views": {"tree": {"columns": ["name", "conditional_fact"]}},
                "modifiers_patch": {"conditional_fact": {"invisible": True}},
                "list_profile": {},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        recovery = source_contract["_canonical_list_visible_status_fields"]
        self.assertIn("name", recovery)
        self.assertNotIn("conditional_fact", recovery)

    def test_canonical_recovery_marker_excludes_top_level_modifiers_and_preserves_denial(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"visible": ["name", "conditional_fact"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            source_contract = {
                "model": "x.document",
                "fields": {"name": {}, "conditional_fact": {}},
                "views": {"tree": {"columns": ["name", "conditional_fact"]}},
                "modifiers": {"conditional_fact": {"invisible": True}},
                "list_profile": {},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        recovery = source_contract["_canonical_list_visible_status_fields"]
        self.assertIn("name", recovery)
        self.assertNotIn("conditional_fact", recovery)

        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.conditional_fact",
                        "widgetType": "table",
                        "fieldCode": "conditional_fact",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {"widgetStatus": [{
                "widgetId": "field.conditional_fact",
                "visible": False,
                "readonly": True,
                "auth": "none",
            }]},
        }
        handler._project_v2_source_policies(contract, source_contract)

        status = contract["statusContract"]["widgetStatus"][0]
        self.assertFalse(status["visible"])
        self.assertEqual(status["auth"], "none")

    def test_canonical_recovery_marker_excludes_meta_field_modifier(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"visible": ["name", "conditional_fact"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            source_contract = {
                "model": "x.document",
                "fields": {"name": {}, "conditional_fact": {}},
                "meta_fields": [
                    {"name": "name"},
                    {"name": "conditional_fact", "invisible": True},
                ],
                "views": {"tree": {"columns": ["name", "conditional_fact"]}},
                "list_profile": {},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        recovery = source_contract["_canonical_list_visible_status_fields"]
        self.assertIn("name", recovery)
        self.assertNotIn("conditional_fact", recovery)

    def test_list_canonical_visibility_recovers_form_profile_only_status(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"visible": ["readonly_fact"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            source_contract = {
                "model": "x.document",
                "fields": {"readonly_fact": {}},
                "field_policies": {
                    "readonly_fact": {"visible_profiles": ["readonly"]},
                },
                "views": {"tree": {"columns": ["readonly_fact"]}},
                "list_profile": {},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        self.assertIn(
            "readonly_fact",
            source_contract["_canonical_list_visible_status_fields"],
        )
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.readonly_fact",
                        "widgetType": "table",
                        "fieldCode": "readonly_fact",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {"widgetStatus": [{
                "widgetId": "field.readonly_fact",
                "visible": False,
                "readonly": True,
                "auth": "none",
            }]},
        }
        handler._project_v2_source_policies(contract, source_contract)
        status = contract["statusContract"]["widgetStatus"][0]
        self.assertTrue(status["visible"])
        self.assertEqual(status["auth"], "read")

    def test_canonical_list_visibility_does_not_create_missing_status(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.next_action",
                        "widgetType": "table",
                        "fieldCode": "next_action",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {"widgetStatus": []},
        }
        source_contract = {
            "_canonical_list_visible_status_fields": ["next_action"],
            "list_profile": {"columns": ["next_action"], "hidden_columns": []},
        }

        handler._project_v2_source_policies(contract, source_contract)

        self.assertEqual(contract["statusContract"]["widgetStatus"], [])

    def test_canonical_list_visibility_ignores_non_list_contract(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "form"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.form",
                    "widgetList": [{
                        "widgetId": "field.next_action",
                        "widgetType": "table",
                        "fieldCode": "next_action",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {"widgetStatus": [{
                "widgetId": "field.next_action",
                "visible": False,
                "readonly": True,
                "auth": "none",
            }]},
        }
        source_contract = {
            "_canonical_list_visible_status_fields": ["next_action"],
            "list_profile": {"columns": ["next_action"], "hidden_columns": []},
        }

        handler._project_v2_source_policies(contract, source_contract)

        self.assertFalse(contract["statusContract"]["widgetStatus"][0]["visible"])

    def test_authoritative_second_projection_preserves_recovery_provenance(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "pageInfo": {"viewType": "list"},
            "layoutContract": {
                "containerTree": [{
                    "containerId": "main.table",
                    "widgetList": [{
                        "widgetId": "field.next_action",
                        "widgetType": "table",
                        "fieldCode": "next_action",
                        "componentKey": "sc.table.data",
                    }],
                }],
            },
            "statusContract": {"widgetStatus": [{
                "widgetId": "field.next_action",
                "visible": False,
                "readonly": True,
                "auth": "none",
            }]},
        }
        profile = {"columns": ["next_action"], "hidden_columns": []}
        full_source = {
            "_canonical_list_visible_status_fields": ["next_action"],
            "list_profile": profile,
        }

        handler._project_v2_source_policies(contract, full_source)
        handler._project_v2_source_policies(contract, {
            "list_profile": profile,
            "_canonical_list_visible_status_fields": ["next_action"],
        })

        status = contract["statusContract"]["widgetStatus"]
        self.assertEqual(len(status), 1)
        self.assertTrue(status[0]["visible"])
        self.assertEqual(status[0]["auth"], "read")

    def test_action_specific_visible_overrides_product_default_hidden(self):
        class _Config:
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "tree": {
                            "columns": [
                                {"name": "name", "sequence": 10},
                                {"name": "next_action", "sequence": 20, "visible": True},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model_name, view_type, action_id=0):
                return [_Config()]

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *_args, **_kwargs: {
            "x.document": {"hidden": ["next_action"]},
        }
        try:
            handler = self.module.UiContractV2Handler(env=_Env({
                "ui.business.config.contract": _ConfigModel(),
            }))
            source_contract = {
                "action_id": 17,
                "model": "x.document",
                "fields": {"name": {}, "next_action": {}},
                "views": {
                    "tree": {
                        "columns": ["name", "next_action"],
                        "columns_schema": [
                            {"name": "name", "type": "char"},
                            {"name": "next_action", "type": "char", "optional": "hide"},
                        ],
                    }
                },
                "list_profile": {"hidden_columns": ["next_action"]},
            }
            handler._merge_business_list_profile(
                source_contract,
                common_fields=[], amount_fields=[], note_field="", status_field="",
                label_for=lambda name: name, type_for=lambda name: "char",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

        profile = source_contract["list_profile"]
        schema = {row["name"]: row for row in source_contract["views"]["tree"]["columns_schema"]}
        self.assertNotIn("next_action", profile["hidden_columns"])
        self.assertEqual(schema["next_action"]["optional"], "show")

    def test_business_column_label_replaces_raw_technical_name(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *args, **kwargs: {
            "res.partner": {"sc_source_project_name": "来源项目"},
        }
        try:
            handler = self.module.UiContractV2Handler(env={})
            self.assertEqual(
                handler._legacy_visible_business_label(
                    "res.partner",
                    "sc_source_project_name",
                    "sc_source_project_name",
                ),
                "来源项目",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

    def test_business_column_label_replaces_generic_model_label(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *args, **kwargs: {
            "project.project": {"name": "项目名称"},
        }
        try:
            field = type("Field", (), {"string": "名称"})()
            model = type("Model", (), {"_fields": {"name": field}})()
            handler = self.module.UiContractV2Handler(env={"project.project": model})
            self.assertEqual(
                handler._legacy_visible_business_label("project.project", "name", "名称"),
                "项目名称",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

    def test_business_column_label_replaces_translated_generic_model_label(self):
        original_hook = self.module.call_extension_hook_first
        self.module.call_extension_hook_first = lambda *args, **kwargs: {
            "project.project": {"name": "项目名称"},
        }
        try:
            field = type("Field", (), {"string": "Name"})()
            model = type("Model", (), {
                "_fields": {"name": field},
                "fields_get": lambda _self, _names: {"name": {"string": "名称"}},
            })()
            handler = self.module.UiContractV2Handler(env={"project.project": model})
            self.assertEqual(
                handler._legacy_visible_business_label("project.project", "name", "名称"),
                "项目名称",
            )
        finally:
            self.module.call_extension_hook_first = original_hook

    def test_business_list_config_projection_enforces_exact_final_columns(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "list_profile": {
                "columns": ["name", "source_created_by"],
                "fact_columns": ["name", "source_created_by"],
                "column_labels": {"name": "名称", "source_created_by": "来源录入人"},
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            }
        }
        contract = {
            "layoutContract": {
                "listProfile": {
                    "columns": ["name", "source_created_by", "governance_extra"],
                    "fact_columns": ["name", "source_created_by", "governance_extra"],
                }
            }
        }

        handler._enforce_business_list_config_projection(contract, source_contract)

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["columns"], ["name", "source_created_by"])
        self.assertEqual(profile["preference_policy"]["locked_columns"], [])
        self.assertTrue(profile["preference_policy"]["allow_visibility"])
        self.assertTrue(profile["preference_policy"]["allow_order"])
        self.assertEqual(profile["preference_policy"]["must_request_columns"], ["name", "source_created_by"])
        self.assertEqual(profile["sourceAuthority"]["source_key"], "list_profile.business_config_contract_authoritative")

    def test_business_list_config_preserves_explicit_preference_constraints(self):
        handler = self.module.UiContractV2Handler(
            env={"sc.user.view.preference": _ForbiddenPreferenceModel()}
        )
        source = {"list_profile": {
            "columns": ["name", "amount"], "fact_columns": ["name", "amount"],
            "column_policy": {"reason": "business_list_config_contract_authoritative"},
            "preference_policy": {"allow_visibility": False, "allow_order": False,
                                  "allow_width": False, "locked_columns": ["name", "amount"]},
        }}
        contract = {"layoutContract": {"listProfile": {}}}
        handler._enforce_business_list_config_projection(contract, source)
        policy = contract["layoutContract"]["listProfile"]["preference_policy"]
        self.assertFalse(policy["allow_visibility"])
        self.assertFalse(policy["allow_order"])
        self.assertFalse(policy["allow_width"])
        self.assertEqual(policy["locked_columns"], ["name", "amount"])
        self.assertEqual(policy["must_request_columns"], ["name", "amount"])

    def test_business_list_config_projection_never_reorders_with_stored_preference(self):
        handler = self.module.UiContractV2Handler(
            env={"sc.user.view.preference": _ForbiddenPreferenceModel()}
        )
        source_contract = {
            "action_id": 856,
            "model": "sc.demo",
            "list_profile": {
                "columns": ["name", "source_created_by"],
                "fact_columns": ["name", "source_created_by"],
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            },
        }
        contract = {"layoutContract": {"listProfile": {"columns": ["name", "source_created_by"]}}}

        handler._enforce_business_list_config_projection(contract, source_contract)

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["columns"], ["name", "source_created_by"])
        self.assertTrue(profile["preference_policy"]["allow_order"])
        self.assertEqual(profile["preference_policy"]["must_request_columns"], ["name", "source_created_by"])

    def test_business_list_config_projection_preserves_native_collection_presentation(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "list_profile": {
                "columns": ["code", "name"],
                "fact_columns": ["code", "name"],
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            }
        }
        presentation = {
            "semantic": "hierarchy_browser",
            "source": "native_view_derived",
            "config": {"hierarchy": [{"field": "specialty_id"}]},
        }
        contract = {
            "layoutContract": {
                "listProfile": {
                    "columns": ["code", "name", "governance_extra"],
                    "collection_presentation": presentation,
                }
            }
        }

        handler._enforce_business_list_config_projection(contract, source_contract)

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(profile["columns"], ["code", "name"])
        self.assertEqual(profile["collection_presentation"], presentation)

    def test_business_list_config_projection_repairs_columns_from_fact_columns(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "list_profile": {
                "columns": ["legacy_visible_01", "legacy_visible_02"],
                "fact_columns": [
                    "legacy_visible_01",
                    "legacy_visible_02",
                    "source_created_by",
                    "source_created_at",
                ],
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            }
        }
        contract = {"layoutContract": {"listProfile": {"columns": ["legacy_visible_01", "legacy_visible_02"]}}}

        handler._enforce_business_list_config_projection(contract, source_contract)

        profile = contract["layoutContract"]["listProfile"]
        self.assertEqual(
            profile["columns"],
            ["legacy_visible_01", "legacy_visible_02", "source_created_by", "source_created_at"],
        )
        self.assertEqual(profile["preference_policy"]["locked_columns"], [])
        self.assertEqual(profile["preference_policy"]["must_request_columns"], profile["columns"])

    def test_material_plan_business_config_projection_labels_legacy_visible_columns(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "model": "project.material.plan",
            "list_profile": {
                "columns": ["legacy_visible_01", "legacy_visible_05", "source_created_by"],
                "column_labels": {
                    "legacy_visible_01": "历史验收可见字段01",
                    "legacy_visible_05": "历史验收可见字段05",
                    "source_created_by": "来源录入人",
                },
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            },
        }
        contract = {"layoutContract": {"listProfile": {}}}

        handler._enforce_business_list_config_projection(contract, source_contract)

        labels = contract["layoutContract"]["listProfile"]["column_labels"]
        self.assertEqual(labels["legacy_visible_01"], "单据状态")
        self.assertEqual(labels["legacy_visible_05"], "采购材料名称")
        self.assertEqual(labels["source_created_by"], "来源录入人")

    def test_material_plan_legacy_visible_widget_layout_uses_business_labels(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "table",
                        "widgetList": [],
                        "children": [],
                    }
                ]
            }
        }
        source = {
            "model": "project.material.plan",
            "list_profile": {
                "columns": ["legacy_visible_01", "legacy_visible_05"],
                "column_labels": {
                    "legacy_visible_01": "历史验收可见字段01",
                    "legacy_visible_05": "历史验收可见字段05",
                },
            },
            "fields": {
                "legacy_visible_01": {"type": "char", "string": "历史验收可见字段01"},
                "legacy_visible_05": {"type": "char", "string": "历史验收可见字段05"},
            },
        }

        handler._apply_legacy_visible_list_layout(contract, source)

        widgets = contract["layoutContract"]["containerTree"][0]["widgetList"]
        self.assertEqual([item["label"] for item in widgets], ["单据状态", "采购材料名称"])

    def test_material_inbound_business_config_projection_labels_legacy_visible_columns(self):
        handler = self.module.UiContractV2Handler(env=object())
        source_contract = {
            "model": "sc.material.inbound",
            "list_profile": {
                "columns": ["legacy_visible_01", "legacy_visible_02", "legacy_visible_05", "source_created_by"],
                "column_labels": {
                    "legacy_visible_01": "历史验收可见字段01",
                    "legacy_visible_02": "历史验收可见字段02",
                    "legacy_visible_05": "历史验收可见字段05",
                    "source_created_by": "来源录入人",
                },
                "column_policy": {
                    "mode": "strict",
                    "reason": "business_list_config_contract_authoritative",
                },
            },
        }
        contract = {"layoutContract": {"listProfile": {}}}

        handler._enforce_business_list_config_projection(contract, source_contract)

        labels = contract["layoutContract"]["listProfile"]["column_labels"]
        self.assertEqual(labels["legacy_visible_01"], "单据状态")
        self.assertEqual(labels["legacy_visible_02"], "入库单号")
        self.assertEqual(labels["legacy_visible_05"], "材料名称")
        self.assertEqual(labels["source_created_by"], "来源录入人")

    def test_material_inbound_legacy_visible_widget_layout_uses_business_labels(self):
        handler = self.module.UiContractV2Handler(env={})
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "table",
                        "widgetList": [],
                        "children": [],
                    }
                ]
            }
        }
        source = {
            "model": "sc.material.inbound",
            "list_profile": {
                "columns": ["legacy_visible_02", "legacy_visible_05"],
                "column_labels": {
                    "legacy_visible_02": "历史验收可见字段02",
                    "legacy_visible_05": "历史验收可见字段05",
                },
            },
            "fields": {
                "legacy_visible_02": {"type": "char", "string": "历史验收可见字段02"},
                "legacy_visible_05": {"type": "char", "string": "历史验收可见字段05"},
            },
        }

        handler._apply_legacy_visible_list_layout(contract, source)

        widgets = contract["layoutContract"]["containerTree"][0]["widgetList"]
        self.assertEqual([item["label"] for item in widgets], ["入库单号", "材料名称"])

    def test_ui_contract_params_normalizes_list_view_to_tree_source(self):
        handler = self.module.UiContractV2Handler(env=object())

        params = handler._ui_contract_params({
            "op": "model",
            "model": "sc.material.inbound",
            "view_type": "list",
            "viewType": "list",
        })

        self.assertEqual(params["view_type"], "tree")
        self.assertEqual(params["viewType"], "tree")

    def test_final_occurrence_rebind_follows_all_action_projections(self):
        source = (
            Path(__file__).resolve().parents[1] / "handlers" / "ui_contract_v2.py"
        ).read_text(encoding="utf-8")
        guidance = source.index(
            "project_native_action_guidance(contract_v2, read_action_fact)"
        )
        rebind = source.index(
            "rebind_native_occurrence_identities(",
            guidance,
        )
        validation = source.index("validate_final_nodes(", rebind)
        self.assertLess(guidance, rebind)
        self.assertLess(rebind, validation)
        self.assertIn(
            "view_identity=native_view_identity",
            source[rebind:validation],
        )

    def test_form_structure_contract_uses_generic_slots_not_contract_template(self):
        handler = self.module.UiContractV2Handler(env=object())
        field_types = {
            "name": "char",
            "subject": "char",
            "project_id": "many2one",
            "partner_id": "many2one",
            "date_contract": "date",
            "engineering_address": "char",
            "visible_contract_amount": "monetary",
            "received_amount": "monetary",
            "document_status": "selection",
            "approval_info": "char",
            "entry_user_text": "char",
            "entry_time": "datetime",
            "line_ids": "one2many",
        }

        def unique(items):
            out = []
            seen = set()
            for item in items:
                value = str(item or "").strip()
                if value and value in field_types and value not in seen:
                    seen.add(value)
                    out.append(value)
            return out

        structure = handler._build_form_structure_contract(
                        field_label=lambda name: name,
            model="construction.contract.income",
            profile={
                "common_fields": list(field_types.keys())[:-1],
                "amount_fields": ["visible_contract_amount", "received_amount"],
                "date_fields": ["date_contract", "entry_time"],
                "status_field": "document_status",
                "note_field": "",
                "attachment_field": "",
                "detail_fields": ["line_ids"],
                "source_section_titles": ["Source Section"],
            },
            field_type=lambda name: field_types.get(name, "char"),
            unique=unique,
        )

        self.assertEqual(structure["slots"], [])
        self.assertEqual(structure["fieldRoles"], {})
        self.assertEqual(structure["fieldOwnership"], {})
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(structure["presentationMode"], "workspace")
        self.assertEqual(structure["source"], "ui.contract.v2.form_structure_contract")
        self.assertNotIn("businessSectionAliases", structure)

    def test_form_structure_contract_uses_native_mode_without_entry_authority(self):
        handler = self.module.UiContractV2Handler(env=object())

        structure = handler._build_form_structure_contract(
            model="project.project",
            profile={
                "common_fields": ["name"],
                "amount_fields": [],
                "date_fields": [],
                "status_field": "",
                "note_field": "",
                "attachment_field": "",
                "detail_fields": [],
            },
            field_type=lambda name: "char",
            unique=lambda items: list(dict.fromkeys(str(item or "").strip() for item in items if str(item or "").strip())),
            field_label=lambda name: name,
            governance={"form_structure_authority": "native_authority"},
            navigation_title="项目台账",
        )

        self.assertEqual(structure["mode"], "native_structured_form")
        self.assertEqual(structure["presentationMode"], "workspace")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(structure["navigation"]["title"], "项目台账")

        default_structure = handler._build_form_structure_contract(
            model="project.project",
            profile={
                "common_fields": ["name"],
                "amount_fields": [],
                "date_fields": [],
                "status_field": "",
                "note_field": "",
                "attachment_field": "",
                "detail_fields": [],
            },
            field_type=lambda name: "char",
            unique=lambda items: list(dict.fromkeys(str(item or "").strip() for item in items if str(item or "").strip())),
            field_label=lambda name: name,
            governance=None,
        )
        self.assertEqual(default_structure["mode"], "minimal_fallback")
        self.assertEqual(default_structure["presentationMode"], "workspace")
        self.assertEqual(default_structure["structureSource"], "native_view")
        self.assertEqual(default_structure["structureAuthority"], "container_tree")
        self.assertEqual(default_structure["slots"], [])
        self.assertEqual(default_structure["fieldRoles"], {})
        self.assertEqual(default_structure["fieldOwnership"], {})

    def test_native_authority_can_publish_task_presentation_without_configured_sections(self):
        handler = self.module.UiContractV2Handler(env=object())
        fields = {"name": "char", "state": "selection"}

        structure = handler._build_form_structure_contract(
            model="demo.payment",
            profile={
                "common_fields": list(fields),
                "detail_fields": [],
                "amount_fields": [],
                "date_fields": [],
                "status_field": "state",
            },
            field_type=lambda name: fields[name],
            field_label=lambda name: name,
            unique=lambda items: list(dict.fromkeys(item for item in items if item in fields)),
            governance={
                "form_structure_authority": "native_authority",
                "form_presentation_mode": "task",
            },
        )

        self.assertEqual(structure["presentationMode"], "task")
        self.assertEqual(structure["mode"], "native_structured_form")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(
            structure["sourceAuthority"]["governance_source"]["formStructureAuthority"],
            "native_authority",
        )
        self.assertEqual(
            structure["sourceAuthority"]["governance_source"]["formPresentationMode"],
            "task",
        )

    def test_form_contract_scope_drives_task_and_workspace_presentation_modes(self):
        class _Field:
            def __init__(self, field_type, label):
                self.type = field_type
                self.string = label

        class _ProjectModel:
            _fields = {
                "name": _Field("char", "项目名称"),
                "amount": _Field("monetary", "金额"),
                "state": _Field("selection", "状态"),
                "line_ids": _Field("one2many", "明细"),
            }

            def fields_get(self, names):
                return {
                    name: {"type": field.type, "string": field.string}
                    for name, field in self._fields.items()
                    if name in names
                }

        class _EntryConfig:
            id = 90
            name = "entry_form_structure_v1"
            priority = 90
            view_type = "form"
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "composition_mode": "entry_semantic_surface",
                            "sections": [{"key": "overview", "title": "项目概览", "fields": ["name"]}],
                        },
                    },
                },
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, model, *, view_type, action_id, view_id=None, **_kwargs):
                self.request = {
                    "model": model,
                    "view_type": view_type,
                    "action_id": action_id,
                    "view_id": view_id,
                    "role_key": _kwargs.get("role_key"),
                }
                if (
                    model == "project.project"
                    and view_type == "form"
                    and action_id == 722
                    and view_id == 1503
                    and _kwargs.get("role_key") == "entry_operator"
                ):
                    return [_EntryConfig()]
                return []

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        env = _Env({
            "project.project": _ProjectModel(),
            "ui.business.config.contract": _ConfigModel(),
        })
        handler = self.module.UiContractV2Handler(env=env)

        authoritative_role_key = "entry_operator"

        def project_contract(action_id, view_id):
            source = {
                "model": "project.project",
                "view_type": "form",
                "action_id": action_id,
                "view_ids_by_type": {"form": view_id},
                # Transport/source data cannot select a role-bound contract.
                "role_key": "untrusted_source_role",
                "fields": {
                    name: {"type": field.type, "string": field.string}
                    for name, field in _ProjectModel._fields.items()
                },
                "governance": {"view_orchestration": {"applied": True}},
            }
            source["views"] = {"form": {"layout": [{"type": "field", "name": "name"}]}}
            selected = env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                "project.project", view_type="form", action_id=action_id, view_id=view_id,
                role_key=authoritative_role_key,
            )
            source["governance"]["view_orchestration"]["applied"] = bool(selected)
            resolve_structure_fixture(source, selected)
            source.setdefault("source_trace", {}).setdefault("view_orchestration", {}).update({
                "authenticated_role_key": authoritative_role_key, "role_authority": "identity_resolver",
            })
            handler._inject_business_operation_contract(source, model="project.project", view_type="form")
            return source

        original_role_resolver = self.module.authoritative_form_role_key
        self.module.authoritative_form_role_key = lambda _env: authoritative_role_key
        try:
            task_source = project_contract(722, 1503)
            native_source = project_contract(859, 1504)
            authoritative_role_key = "workspace_manager"
            role_mismatch_source = project_contract(722, 1503)
        finally:
            self.module.authoritative_form_role_key = original_role_resolver
        self.assertEqual(task_source["form_structure_contract"]["mode"], "business_task_form")
        self.assertEqual(native_source["form_structure_contract"]["mode"], "native_structured_form")
        self.assertEqual(task_source["form_structure_contract"]["presentationMode"], "task")
        self.assertEqual(native_source["form_structure_contract"]["presentationMode"], "workspace")
        self.assertEqual(role_mismatch_source["form_structure_contract"]["presentationMode"], "workspace")
        self.assertEqual(
            task_source["form_structure_contract"]["sourceAuthority"]["governance_source"]["formPresentationMode"],
            "task",
        )
        self.assertEqual(
            native_source["form_structure_contract"]["sourceAuthority"]["governance_source"]["formPresentationMode"],
            "workspace",
        )
        self.assertEqual(
            role_mismatch_source["form_structure_contract"]["sourceAuthority"]["governance_source"]["formPresentationMode"],
            "workspace",
        )
        self.assertEqual(
            task_source["form_structure_contract"]["structureSource"], "entry_semantic_surface"
        )
        self.assertEqual(task_source["form_structure_contract"]["structureAuthority"], "task_sections")
        self.assertEqual(native_source["form_structure_contract"]["structureSource"], "native_view")
        self.assertEqual(native_source["form_structure_contract"]["structureAuthority"], "container_tree")
        self.assertEqual(env["ui.business.config.contract"].request["role_key"], "workspace_manager")
        self.assertNotEqual(env["ui.business.config.contract"].request["role_key"], "untrusted_source_role")
        self.assertEqual(
            task_source["source_trace"]["view_orchestration"]["authenticated_role_key"],
            "entry_operator",
        )
        self.assertEqual(
            task_source["source_trace"]["view_orchestration"]["role_authority"],
            "identity_resolver",
        )

    def test_resolved_native_form_layout_emits_workspace_presentation_mode_without_overlay(self):
        class _Field:
            type = "char"
            string = "项目名称"

        class _ProjectModel:
            _fields = {"name": _Field()}

            def fields_get(self, names):
                return {
                    name: {"type": field.type, "string": field.string}
                    for name, field in self._fields.items()
                    if name in names
                }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, *_args, **_kwargs):
                return []

        class _Env(dict):
            def __contains__(self, key):
                return dict.__contains__(self, key)

        handler = self.module.UiContractV2Handler(env=_Env({
            "project.project": _ProjectModel(),
            "ui.business.config.contract": _ConfigModel(),
        }))
        source = {
            "model": "project.project",
            "view_type": "form",
            "action_id": 859,
            "view_ids_by_type": {"form": 1504},
            "fields": {"name": {"type": "char", "string": "项目名称"}},
            "views": {"form": {"layout": [{"type": "field", "name": "name"}]}},
        }

        handler._inject_business_operation_contract(source, model="project.project", view_type="form")

        structure = source["form_structure_contract"]
        self.assertEqual(structure["structureVersion"], "1.1")
        self.assertEqual(structure["presentationMode"], "workspace")
        self.assertEqual(structure["mode"], "native_structured_form")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(
            structure["sourceAuthority"]["governance_source"]["source"],
            "native_form_layout",
        )

    def test_form_contract_role_selection_uses_authenticated_role_surface(self):
        class _Resolver:
            def __init__(self, env):
                self.env = env

            def user_group_xmlids(self, user):
                self.user = user
                return {"smart_construction_core.group_entry_operator"}

            def resolve_role_code(self, groups):
                self.groups = groups
                return "entry_operator"

        class _Env:
            user = object()

        original_resolver = self.module.IdentityResolver
        self.module.IdentityResolver = _Resolver
        try:
            self.assertEqual(
                self.module.authoritative_form_role_key(_Env()),
                "entry_operator",
            )
        finally:
            self.module.IdentityResolver = original_resolver

    def test_form_structure_projection_uses_current_user_field_authority(self):
        class _Field:
            def __init__(self, field_type, string, groups=""):
                self.type = field_type
                self.string = string
                self.groups = groups

        class _Model:
            _fields = {
                "name": _Field("char", "名称"),
                "restricted_count": _Field("integer", "受限计数", "project.group_project_milestone"),
            }

            def fields_get(self, names):
                return {
                    name: {"type": self._fields[name].type, "string": self._fields[name].string}
                    for name in names
                    if name == "name"
                }

        class _Env(dict):
            def __contains__(self, model):
                return model == "project.project"

            def __getitem__(self, model):
                if model != "project.project":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        handler._form_structure_governance = lambda *_args, **_kwargs: {
            "form_structure_authority": "entry_semantic_surface",
            "field_names": ["name", "restricted_count"],
            "field_groups": {"总览": ["name", "restricted_count"]},
            "section_titles": ["总览"],
        }
        source = {
            "model": "project.project",
            "view_type": "form",
            "fields": {"name": {"type": "char", "string": "名称"}},
            "governance": {"view_orchestration": {"applied": True}},
        }

        handler._inject_business_operation_contract(source, model="project.project", view_type="form")

        self.assertNotIn("restricted_count", source["fields"])
        self.assertNotIn("restricted_count", source["business_operation_profile"]["form_structure_common_fields"])
        refs = [
            field
            for slot in source["form_structure_contract"]["slots"]
            for group in slot.get("groups", [])
            for field in group.get("fieldRefs", [])
        ]
        self.assertNotIn("restricted_count", refs)

    def test_form_structure_projection_accepts_authorized_field_descriptor(self):
        class _Field:
            type = "integer"
            string = "里程碑计数"
            groups = "project.group_project_milestone"

        class _Model:
            _fields = {"name": _Field(), "milestone_count_reached": _Field()}

            def fields_get(self, names):
                return {
                    name: {"type": self._fields[name].type, "string": self._fields[name].string}
                    for name in names
                }

        class _Env(dict):
            def __contains__(self, model):
                return model == "project.project"

            def __getitem__(self, model):
                if model != "project.project":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        handler._form_structure_governance = lambda *_args, **_kwargs: {
            "form_structure_authority": "entry_semantic_surface",
            "field_names": ["name", "milestone_count_reached"],
            "field_groups": {"进度": ["name", "milestone_count_reached"]},
            "section_titles": ["进度"],
        }
        source = {
            "model": "project.project",
            "view_type": "form",
            "fields": {"name": {"type": "char", "string": "名称"}},
            "governance": {"view_orchestration": {"applied": True}},
        }

        handler._inject_business_operation_contract(source, model="project.project", view_type="form")

        descriptor = source["fields"]["milestone_count_reached"]
        self.assertEqual(descriptor["type"], "integer")
        self.assertEqual(descriptor["string"], "里程碑计数")
        self.assertIn("milestone_count_reached", source["business_operation_profile"]["form_structure_common_fields"])

    def test_form_structure_projection_does_not_use_registry_metadata_for_unknown_fields(self):
        class _Field:
            type = "char"
            string = "名称"

        class _Model:
            _fields = {"name": _Field()}

            def fields_get(self, names):
                return {"name": {"type": "char", "string": "名称"}} if "name" in names else {}

        class _Env(dict):
            def __contains__(self, model):
                return model == "demo.business"

            def __getitem__(self, model):
                if model != "demo.business":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        handler._form_structure_governance = lambda *_args, **_kwargs: {
            "form_structure_authority": "entry_semantic_surface",
            "field_names": ["name", "missing_field"],
            "field_groups": {"总览": ["name", "missing_field"]},
            "section_titles": ["总览"],
        }
        source = {
            "model": "demo.business",
            "view_type": "form",
            "title": "示例业务办理页",
            "fields": {"name": {"type": "char", "string": "名称"}},
            "governance": {"view_orchestration": {"applied": True}},
        }

        handler._inject_business_operation_contract(source, model="demo.business", view_type="form")

        refs = [
            field
            for slot in source["form_structure_contract"]["slots"]
            for group in slot.get("groups", [])
            for field in group.get("fieldRefs", [])
        ]
        self.assertEqual(refs, ["name"])
        self.assertEqual(source["form_structure_contract"]["navigation"]["title"], "示例业务办理页")

    def test_form_structure_contract_omits_undeclared_governance_form_columns(self):
        handler = self.module.UiContractV2Handler(env=object())

        def build(form_columns):
            return handler._build_form_structure_contract(
                       field_label=lambda name: name,
                model="demo.business",
                profile={
                    "common_fields": ["name"],
                    "amount_fields": [],
                    "date_fields": [],
                    "status_field": "",
                    "note_field": "",
                    "attachment_field": "",
                    "detail_fields": [],
                },
                field_type=lambda _name: "char",
                unique=lambda items: list(dict.fromkeys(items)),
                governance={
                    "source": "business_view_orchestration",
                    "form_columns": form_columns,
                },
            )

        undeclared_source = build(0)["sourceAuthority"]["governance_source"]
        self.assertNotIn("formColumns", undeclared_source)

        declared_source = build(2)["sourceAuthority"]["governance_source"]
        self.assertEqual(declared_source["formColumns"], 2)

    def test_platform_contract_has_no_model_specific_business_section_registry(self):
        self.assertFalse(hasattr(self.module, "BUSINESS_FORM_SECTION_ALIASES_BY_MODEL"))
        self.assertFalse(hasattr(self.module, "BUSINESS_FORM_STRUCTURE_P1_VISIBLE_FIELD_MODELS"))

    def test_form_structure_contract_does_not_guess_history_check_fields(self):
        handler = self.module.UiContractV2Handler(env=object())
        field_types = {
            "project_id": "many2one",
            "amount": "monetary",
            "legacy_document_no": "char",
            "legacy_project_name": "char",
            "legacy_status": "char",
        }

        def unique(items):
            out = []
            seen = set()
            for item in items:
                value = str(item or "").strip()
                if value and value in field_types and value not in seen:
                    seen.add(value)
                    out.append(value)
            return out

        structure = handler._build_form_structure_contract(
                        field_label=lambda name: name,
            model="payment.request",
            profile={
                "common_fields": list(field_types.keys()),
                "amount_fields": ["amount"],
                "date_fields": [],
                "status_field": "legacy_status",
                "note_field": "",
                "attachment_field": "",
                "detail_fields": [],
                "field_labels": {
                    "legacy_document_no": "历史单据编号",
                    "legacy_project_name": "历史项目名称",
                    "legacy_status": "历史状态",
                },
            },
            field_type=lambda name: field_types.get(name, "char"),
            unique=unique,
        )

        self.assertEqual(structure["slots"], [])
        self.assertEqual(structure["fieldRoles"], {})
        self.assertEqual(structure["fieldOwnership"], {})
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["mode"], "minimal_fallback")

    def test_form_structure_contract_does_not_promote_legacy_fields_by_name(self):
        handler = self.module.UiContractV2Handler(env=object())
        field_types = {
            "name": "char",
            "legacy_owner_unit": "char",
            "legacy_source_created_at": "char",
            "legacy_attachment_ref": "char",
        }

        def unique(items):
            out = []
            seen = set()
            for item in items:
                value = str(item or "").strip()
                if value and value in field_types and value not in seen:
                    seen.add(value)
                    out.append(value)
            return out

        structure = handler._build_form_structure_contract(
                        field_label=lambda name: name,
            model="project.project",
            profile={
                "common_fields": list(field_types.keys()),
                "amount_fields": [],
                "date_fields": [],
                "status_field": "",
                "note_field": "",
                "attachment_field": "",
                "detail_fields": [],
                "field_labels": {
                    "name": "项目名称",
                    "legacy_owner_unit": "业主单位",
                    "legacy_source_created_at": "历史录入时间",
                    "legacy_attachment_ref": "历史附件引用",
                },
            },
            field_type=lambda name: field_types.get(name, "char"),
            unique=unique,
        )

        self.assertEqual(structure["fieldRoles"], {})
        self.assertEqual(structure["fieldOwnership"], {})
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(structure["structureSource"], "native_view")

    def test_form_structure_governance_hidden_rows_override_duplicate_migration_fields(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "owner_id": _Field("many2one", "业主单位", "res.partner"),
                "legacy_owner_unit": _Field("char", "业主单位名称"),
                "owner_contact": _Field("char", "业主联系人"),
                "legacy_owner_contact": _Field("char", "业主联系人姓名"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _Env:
            def __contains__(self, model):
                return model == "project.project"

            def __getitem__(self, model):
                if model != "project.project":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "owner_id": {"name": "owner_id", "type": "many2one", "string": "业主单位"},
                "legacy_owner_unit": {"name": "legacy_owner_unit", "type": "char", "string": "业主单位名称"},
                "owner_contact": {"name": "owner_contact", "type": "char", "string": "业主联系人"},
                "legacy_owner_contact": {"name": "legacy_owner_contact", "type": "char", "string": "业主联系人姓名"},
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "group",
                            "children": [
                                {"type": "field", "name": "owner_id"},
                                {"type": "field", "name": "legacy_owner_unit"},
                                {"type": "field", "name": "owner_contact"},
                                {"type": "field", "name": "legacy_owner_contact"},
                            ],
                        }
                    ]
                }
            },
            "governance": {
                "view_orchestration": {
                    "applied": True,
                    "business_config_contracts": [{"id": 7, "name": "project-form", "version_no": 1}],
                    "fields": [
                        {"name": "owner_id", "sequence": 10},
                        {"name": "legacy_owner_unit", "sequence": 20},
                        {"name": "owner_contact", "sequence": 30},
                        {"name": "legacy_owner_contact", "sequence": 40},
                        {"name": "legacy_owner_unit", "sequence": 900, "visible": False},
                        {"name": "legacy_owner_contact", "sequence": 910, "visible": False},
                    ],
                }
            },
        }

        from types import SimpleNamespace
        rows = source_contract["governance"]["view_orchestration"]["fields"]
        resolve_structure_fixture(source_contract, [SimpleNamespace(
            id=7, name="project-form", contract_json={"view_orchestration": {"views": {"form": {"fields": rows}}}},
        )])
        handler._inject_business_operation_contract(
            source_contract,
            model="project.project",
            view_type="form",
        )

        roles = source_contract["form_structure_contract"]["fieldRoles"]
        self.assertEqual(roles, {})
        self.assertEqual(
            source_contract["form_structure_contract"]["structureAuthority"],
            "container_tree",
        )
        visible_fields = source_contract["business_operation_profile"]["form_structure_common_fields"]
        self.assertEqual(visible_fields, ["owner_id", "owner_contact"])

    def test_form_structure_contract_does_not_fallback_to_wide_profile_fields(self):
        handler = self.module.UiContractV2Handler(env=object())
        field_types = {
            "subject": "char",
            "project_id": "many2one",
            "company_id": "many2one",
            "line_ids": "one2many",
            "review_ids": "one2many",
        }

        def unique(items):
            out = []
            seen = set()
            for item in items:
                value = str(item or "").strip()
                if value and value in field_types and value not in seen:
                    seen.add(value)
                    out.append(value)
            return out

        structure = handler._build_form_structure_contract(
                        field_label=lambda name: name,
            model="demo.business",
            profile={
                "common_fields": ["subject", "project_id", "company_id"],
                "detail_fields": ["line_ids", "review_ids"],
                "form_structure_common_fields": ["subject", "project_id"],
                "form_structure_detail_fields": ["line_ids"],
                "amount_fields": [],
                "date_fields": [],
                "status_field": "",
                "note_field": "",
                "attachment_field": "",
            },
            field_type=lambda name: field_types.get(name, "char"),
            unique=unique,
        )

        self.assertEqual(structure["slots"], [])
        self.assertEqual(structure["fieldRoles"], {})
        self.assertEqual(structure["fieldOwnership"], {})
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["mode"], "minimal_fallback")

    def test_business_operation_projection_uses_source_form_fields_for_generic_object(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "expense_title": _Field("char", "事项"),
                "employee_id": _Field("many2one", "经办人", "hr.employee"),
                "business_purpose": _Field("char", "事由"),
                "total_amount": _Field("monetary", "金额"),
                "state": _Field("selection", "状态"),
                "line_ids": _Field("one2many", "明细"),
                "access_token": _Field("char", "访问令牌"),
                "alias_id": _Field("many2one", "别名", "mail.alias"),
                "dashboard_graph_data": _Field("char", "看板图表"),
                "is_favorite": _Field("boolean", "收藏"),
                "source_origin": _Field("char", "来源"),
                "document_no": _Field("char", "隐藏单据号"),
                "hidden_internal_note": _Field("char", "隐藏内部说明"),
                "validation_status": _Field("char", "校验状态"),
                "legacy_amount_source": _Field("char", "金额来源"),
                "legacy_counterparty_text": _Field("char", "历史往来单位"),
                "name_short": _Field("char", "简称"),
                "my_activity_date_deadline": _Field("date", "活动截止"),
                "review_ids": _Field("one2many", "审批记录"),
                "create_uid": _Field("many2one", "创建人", "res.users"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _Env:
            def __contains__(self, model):
                return model == "sc.expense.claim"

            def __getitem__(self, model):
                if model != "sc.expense.claim":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "expense_title": {"name": "expense_title", "type": "char", "string": "事项"},
                "employee_id": {"name": "employee_id", "type": "many2one", "string": "经办人"},
                "business_purpose": {"name": "business_purpose", "type": "char", "string": "事由"},
                "total_amount": {"name": "total_amount", "type": "monetary", "string": "金额"},
                "state": {"name": "state", "type": "selection", "string": "状态"},
                "line_ids": {"name": "line_ids", "type": "one2many", "string": "明细"},
                "access_token": {"name": "access_token", "type": "char", "string": "访问令牌"},
                "alias_id": {"name": "alias_id", "type": "many2one", "string": "别名"},
                "dashboard_graph_data": {"name": "dashboard_graph_data", "type": "char", "string": "看板图表"},
                "is_favorite": {"name": "is_favorite", "type": "boolean", "string": "收藏"},
                "source_origin": {"name": "source_origin", "type": "char", "string": "来源"},
                "document_no": {"name": "document_no", "type": "char", "string": "隐藏单据号"},
                "hidden_internal_note": {"name": "hidden_internal_note", "type": "char", "string": "隐藏内部说明"},
                "validation_status": {"name": "validation_status", "type": "char", "string": "校验状态"},
                "legacy_amount_source": {"name": "legacy_amount_source", "type": "char", "string": "金额来源"},
                "legacy_counterparty_text": {"name": "legacy_counterparty_text", "type": "char", "string": "历史往来单位"},
                "name_short": {"name": "name_short", "type": "char", "string": "简称"},
                "my_activity_date_deadline": {
                    "name": "my_activity_date_deadline",
                    "type": "date",
                    "string": "活动截止",
                },
                "review_ids": {"name": "review_ids", "type": "one2many", "string": "审批记录"},
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "children": [
                                {
                                    "type": "group",
                                    "children": [
                                        {"type": "field", "name": "expense_title"},
                                        {"type": "field", "name": "employee_id"},
                                        {"type": "field", "name": "business_purpose"},
                                        {"type": "field", "name": "total_amount"},
                                        {"type": "field", "name": "state"},
                                        {"type": "field", "name": "line_ids"},
                                        {"type": "field", "name": "access_token"},
                                        {"type": "field", "name": "alias_id"},
                                        {"type": "field", "name": "dashboard_graph_data"},
                                        {"type": "field", "name": "is_favorite"},
                                        {"type": "field", "name": "source_origin"},
                                        {"type": "field", "name": "validation_status"},
                                        {"type": "field", "name": "legacy_amount_source"},
                                        {"type": "field", "name": "legacy_counterparty_text"},
                                        {"type": "field", "name": "name_short"},
                                        {"type": "field", "name": "my_activity_date_deadline"},
                                        {"type": "field", "name": "review_ids"},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            },
            "visible_fields": ["expense_title", "document_no", "hidden_internal_note"],
            "governance": {
                "view_orchestration": {
                    "applied": True,
                    "owner_layer": "business_view_orchestration",
                    "business_config_contracts": [{"id": 1, "name": "expense-form", "version_no": 1}],
                }
            },
            "source_trace": {
                "view_orchestration": {
                    "owner_layer": "business_view_orchestration",
                    "business_config_contracts": [{"id": 1, "name": "expense-form", "version_no": 1}],
                    "legacy_field_policy_overlay": False,
                }
            },
        }

        handler._inject_business_operation_contract(
            source_contract,
            model="sc.expense.claim",
            view_type="form",
        )

        profile = source_contract["business_operation_profile"]
        self.assertIn("expense_title", profile["common_fields"])
        self.assertIn("business_purpose", profile["common_fields"])
        self.assertIn("total_amount", profile["amount_fields"])
        self.assertIn("line_ids", profile["detail_fields"])
        self.assertNotIn("create_uid", profile["common_fields"])
        roles = source_contract["form_structure_contract"]["fieldRoles"]
        self.assertEqual(roles, {})
        self.assertEqual(source_contract["form_structure_contract"]["slots"], [])
        self.assertNotIn("access_token", roles)
        self.assertNotIn("alias_id", roles)
        self.assertNotIn("dashboard_graph_data", roles)
        self.assertNotIn("is_favorite", roles)
        self.assertNotIn("source_origin", roles)
        self.assertNotIn("document_no", roles)
        self.assertNotIn("hidden_internal_note", roles)
        self.assertNotIn("validation_status", roles)
        self.assertNotIn("legacy_amount_source", roles)
        self.assertNotIn("legacy_counterparty_text", roles)
        self.assertNotIn("name_short", roles)
        self.assertNotIn("my_activity_date_deadline", roles)
        self.assertNotIn("review_ids", roles)
        self.assertEqual(source_contract["visible_fields"], ["expense_title", "document_no", "hidden_internal_note"])
        self.assertIn("form_structure_governance", profile)
        self.assertTrue(
            source_contract["form_structure_contract"]["sourceAuthority"]["governed_form_structure"]
        )

    def test_resolved_native_form_layout_requires_workspace_contract_without_overlay(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "name": _Field("char", "名称"),
                "business_purpose": _Field("char", "事由"),
                "amount": _Field("monetary", "金额"),
                "line_ids": _Field("one2many", "明细"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _Env:
            def __contains__(self, model):
                return model == "demo.business"

            def __getitem__(self, model):
                if model != "demo.business":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "business_purpose": {"name": "business_purpose", "type": "char", "string": "事由"},
                "amount": {"name": "amount", "type": "monetary", "string": "金额"},
                "line_ids": {"name": "line_ids", "type": "one2many", "string": "明细"},
            },
            "views": {
                "form": {
                    "layout": [
                        {
                            "type": "sheet",
                            "children": [
                                {"type": "field", "name": "name"},
                                {"type": "field", "name": "business_purpose"},
                                {"type": "field", "name": "amount"},
                                {"type": "field", "name": "line_ids"},
                            ],
                        }
                    ]
                }
            },
            "visible_fields": ["name"],
        }

        handler._inject_business_operation_contract(
            source_contract,
            model="demo.business",
            view_type="form",
        )

        structure = source_contract["form_structure_contract"]
        self.assertEqual(structure["structureVersion"], "1.1")
        self.assertEqual(structure["presentationMode"], "workspace")
        self.assertEqual(structure["mode"], "native_structured_form")
        self.assertEqual(structure["structureSource"], "native_view")
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertNotIn("list_profile", source_contract)
        self.assertEqual(source_contract["visible_fields"], ["name"])

    def test_form_structure_governance_ignores_hidden_config_fields(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "name": _Field("char", "名称"),
                "amount": _Field("monetary", "金额"),
                "line_ids": _Field("one2many", "明细"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _GeneratedConfig:
            id = 7
            name = "demo_form_generated"
            priority = 70
            view_type = "form"
            version_no = 1
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "fields": [
                                {"name": "name", "sequence": 10},
                                {"name": "amount", "sequence": 20},
                                {"name": "line_ids", "sequence": 30},
                            ]
                        }
                    }
                }
            }

        class _OverrideConfig:
            id = 8
            name = "demo_form_override"
            priority = 90
            view_type = "form"
            version_no = 1
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "fields": [
                                {"name": "name", "sequence": 10, "visible": False},
                                {"name": "line_ids", "sequence": 30, "visible": False},
                            ]
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, *args, **kwargs):
                return [_GeneratedConfig(), _OverrideConfig()]

        class _Env:
            def __contains__(self, model):
                return model in {"demo.business", "ui.business.config.contract"}

            def __getitem__(self, model):
                if model == "demo.business":
                    return _Model()
                if model == "ui.business.config.contract":
                    return _ConfigModel()
                raise KeyError(model)

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "amount": {"name": "amount", "type": "monetary", "string": "金额"},
                "line_ids": {"name": "line_ids", "type": "one2many", "string": "明细"},
            },
            "views": {"form": {"layout": []}},
            "governance": {"view_orchestration": {"applied": True}},
        }

        resolve_structure_fixture(source_contract, _ConfigModel()._effective_view_orchestration_contracts())
        handler._inject_business_operation_contract(
            source_contract,
            model="demo.business",
            view_type="form",
        )

        structure = source_contract["form_structure_contract"]
        self.assertEqual(structure["fieldRoles"], {})
        self.assertEqual(structure["structureAuthority"], "container_tree")
        self.assertEqual(
            source_contract["business_operation_profile"]["form_structure_common_fields"],
            ["amount"],
        )

    def test_form_structure_governance_hides_configured_groups(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "name": _Field("char", "名称"),
                "amount": _Field("monetary", "金额"),
                "tax_note": _Field("char", "税务说明"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _Config:
            id = 9
            name = "demo_form_sections"
            priority = 80
            view_type = "form"
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "columns": 3,
                            "fields": [
                                {"name": "name", "sequence": 10},
                                {"name": "amount", "sequence": 20},
                                {"name": "tax_note", "sequence": 30},
                            ],
                            "sections": [
                                {
                                    "title": "基础信息",
                                    "visible": True,
                                    "columns": 2,
                                    "fields": ["name", "amount"],
                                },
                                {
                                    "title": "税务信息",
                                    "visible": False,
                                    "columns": 1,
                                    "fields": ["tax_note"],
                                },
                            ],
                        }
                    }
                }
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, *args, **kwargs):
                return [_Config()]

        class _Env:
            def __contains__(self, model):
                return model in {"demo.business", "ui.business.config.contract"}

            def __getitem__(self, model):
                if model == "demo.business":
                    return _Model()
                if model == "ui.business.config.contract":
                    return _ConfigModel()
                raise KeyError(model)

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "amount": {"name": "amount", "type": "monetary", "string": "金额"},
                "tax_note": {"name": "tax_note", "type": "char", "string": "税务说明"},
            },
            "views": {"form": {"layout": []}},
            "governance": {"view_orchestration": {"applied": True}},
        }

        resolve_structure_fixture(source_contract, _ConfigModel()._effective_view_orchestration_contracts())
        handler._inject_business_operation_contract(
            source_contract,
            model="demo.business",
            view_type="form",
        )

        governance = source_contract["business_operation_profile"]["form_structure_governance"]
        self.assertEqual(governance["form_columns"], 3)
        self.assertEqual(governance["group_columns"], {"基础信息": 2, "税务信息": 1})
        self.assertEqual(governance["group_visibility"], {"基础信息": True, "税务信息": False})
        self.assertEqual(governance["hidden_field_names"], ["tax_note"])
        structure = source_contract["form_structure_contract"]
        self.assertEqual(structure["columns"], 3)
        groups = structure["slots"][0]["groups"]
        self.assertEqual([group["title"] for group in groups], ["基础信息"])
        self.assertEqual(groups[0]["columns"], 2)
        self.assertIn("name", structure["fieldRoles"])
        self.assertIn("amount", structure["fieldRoles"])
        self.assertNotIn("tax_note", structure["fieldRoles"])

    def test_final_v2_layout_preserves_hidden_native_fields_for_status_projection(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "pageInfo": {"viewType": "form"},
            "layoutContract": {"containerTree": [{
                "type": "group",
                "children": [
                    {"type": "field", "name": "subject"},
                    {"type": "field", "name": "amount"},
                ],
                "widgetList": [
                    {"widgetId": "field.subject", "fieldCode": "subject"},
                    {"widgetId": "field.amount", "fieldCode": "amount"},
                ],
            }]},
            "formStructureContract": {
                "fieldRoles": {
                    "subject": {"role": "business_fact"},
                    "amount": {"role": "business_fact"},
                },
            },
        }
        source_contract = {
            "business_operation_profile": {
                "form_structure_governance": {
                    "hidden_field_names": ["subject"],
                    "field_groups": {},
                },
            },
        }

        handler._apply_business_config_form_groups_to_v2(contract, source_contract=source_contract)

        fields = contract["layoutContract"]["containerTree"][0]["children"]
        self.assertEqual([row["name"] for row in fields], ["subject", "amount"])
        widgets = contract["layoutContract"]["containerTree"][0]["widgetList"]
        self.assertEqual([row["fieldCode"] for row in widgets], ["subject", "amount"])
        self.assertIn("subject", contract["formStructureContract"]["fieldRoles"])

    def test_sparse_semantic_anchors_preserve_unlisted_native_fields_and_modifiers(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "group", "containerType": "group", "containerId": "group.identity", "string": "Identity",
                "children": [{
                    "type": "field", "containerType": "field", "containerId": "field.validation_status",
                    "name": "validation_status",
                    "componentConfig": {"fieldType": "selection", "selection": [["no", "Without validation"], ["validated", "Validated"]]},
                    "formStructureRole": {"role": "audit", "slot": "identity", "group": "identity"},
                    "children": [], "widgetList": [],
                }, {
                    "type": "field", "containerType": "field", "containerId": "field.native_extra",
                    "name": "native_extra", "modifiers": {"invisible": [["state", "=", "done"]]},
                    "children": [], "widgetList": [],
                }], "widgetList": [],
            }]},
            "statusContract": {"containerStatus": []},
            "formStructureContract": {"fieldRoles": {"validation_status": {
                "role": "audit", "slot": "identity", "group": "identity",
            }}},
        }
        governance = {
            "field_groups": {},
            "field_semantic_roles": {"validation_status": "summary"},
        }

        self.module._projection.apply_business_config_form_groups(contract, governance, source_contract={})

        field = contract["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(field["formStructureRole"]["role"], "summary")
        self.assertEqual(field["formStructureRole"]["slot"], "identity")
        self.assertEqual(field["formStructureRole"]["group"], "identity")
        self.assertEqual(field["componentConfig"]["selection"], [["no", "Without validation"], ["validated", "Validated"]])
        self.assertEqual(contract["formStructureContract"]["fieldRoles"]["validation_status"]["role"], "summary")
        native_extra = contract["layoutContract"]["containerTree"][0]["children"][1]
        self.assertNotIn("formStructureRole", native_extra)
        self.assertEqual(native_extra["modifiers"], {"invisible": [["state", "=", "done"]]})

    def test_sparse_semantic_role_without_structure_authority_is_not_projected(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "group", "name": "native", "children": [{
                    "type": "field", "name": "unowned_fact",
                }],
            }]},
            "formStructureContract": {"fieldRoles": {}},
        }

        self.module._projection.apply_business_config_form_groups(
            contract,
            {"field_semantic_roles": {"unowned_fact": "context"}},
            source_contract={},
        )

        field = contract["layoutContract"]["containerTree"][0]["children"][0]
        self.assertNotIn("formStructureRole", field)
        self.assertEqual(contract["formStructureContract"]["fieldRoles"], {})

    def test_page_without_product_intent_keeps_native_tree_byte_equivalent(self):
        contract = {
            "layoutContract": {"containerTree": [{
                "type": "group", "name": "native", "children": [{
                    "type": "field", "name": "new_native_fact",
                    "modifiers": {"readonly": [["state", "!=", "draft"]]},
                }],
            }]},
            "formStructureContract": {"fieldRoles": {}},
        }
        before = deepcopy(contract)

        self.module._projection.apply_business_config_form_groups(contract, {}, source_contract={})

        self.assertEqual(contract, before)

    def test_sparse_semantic_roles_annotate_native_tree_without_structural_delta(self):
        def strip_allowed_role_delta(value):
            if isinstance(value, list):
                return [strip_allowed_role_delta(item) for item in value]
            if not isinstance(value, dict):
                return value
            cleaned = {key: strip_allowed_role_delta(item) for key, item in value.items()}
            structure_role = cleaned.get("formStructureRole")
            if isinstance(structure_role, dict):
                structure_role.pop("role", None)
                if not structure_role:
                    cleaned.pop("formStructureRole", None)
            if isinstance(cleaned.get("fieldRoles"), dict):
                for field_role in cleaned["fieldRoles"].values():
                    if isinstance(field_role, dict):
                        field_role.pop("role", None)
            return cleaned

        base_contract = {
            "pageInfo": {"viewType": "form", "model": "x.document"},
            "layoutContract": {"containerTree": [{
                "type": "header", "containerType": "header", "containerId": "header.main",
                "span": 24, "children": [], "widgetList": [],
            }, {
                "type": "group", "containerType": "group", "containerId": "group.main", "title": "native", "string": "native",
                "span": 24, "children": [{
                    "type": "field", "containerType": "field", "containerId": "field.name",
                    "span": 12, "name": "name", "children": [], "widgetList": [],
                    "formStructureRole": {"slot": "identity", "group": "main"},
                    "componentConfig": {"fieldType": "char", "widget": "text"},
                    "modifiers": {"readonly": [["state", "!=", "draft"]]},
                }, {
                    "type": "field", "containerType": "field", "containerId": "field.native_extra",
                    "span": 12, "name": "native_extra", "children": [], "widgetList": [],
                    "componentConfig": {"fieldType": "char"},
                    "modifiers": {"invisible": [["state", "=", "cancel"]]},
                }], "widgetList": [{
                    "widgetId": "widget.name", "fieldCode": "name", "widgetType": "field",
                    "componentConfig": {"fieldType": "char"},
                }],
            }, {
                "type": "notebook", "containerType": "notebook", "containerId": "notebook.relations",
                "span": 24, "children": [{
                    "type": "page", "containerType": "page", "containerId": "page.lines",
                    "span": 24, "children": [{
                        "type": "field", "containerType": "field", "containerId": "field.line_ids",
                        "span": 24, "name": "line_ids", "children": [], "widgetList": [],
                        "componentConfig": {"fieldType": "one2many"},
                    }], "widgetList": [],
                }], "widgetList": [],
            }, {
                "type": "attachment", "containerType": "attachment", "containerId": "attachment.main",
                "span": 24, "children": [], "widgetList": [],
            }, {
                "type": "chatter", "containerType": "chatter", "containerId": "chatter.main",
                "span": 24, "children": [], "widgetList": [],
            }]},
            "formStructureContract": {"fieldRoles": {
                "name": {"role": "summary", "slot": "identity", "group": "main"},
                "native_extra": {"role": "context", "slot": "body", "group": "main"},
                "line_ids": {"role": "relation", "slot": "subordinate", "group": "relations"},
            }},
            "statusContract": {
                "containerStatus": [
                    {"containerId": "header.main", "visible": True, "disabled": False},
                    {"containerId": "group.main", "visible": True, "disabled": False},
                    {"containerId": "notebook.relations", "visible": True, "disabled": False},
                ],
                "widgetStatus": [{
                    "widgetId": "widget.name", "visible": True, "readonly": False,
                    "required": True, "disabled": False,
                }],
                "buttonStatus": [{
                    "actionKey": "document.submit", "visible": True, "disabled": False,
                    "reasonCode": "OK",
                }],
            },
            "actionContract": {
                "actionRuleList": [{
                    "actionKey": "document.submit", "backendIdentity": "button:object:action_submit",
                    "allowed": True, "enabled": True, "disabled": False,
                    "presentation": {"tier": "primary"},
                    "sourceTrace": [{"sourceChannel": "native", "sourceActionKey": "action_submit"}],
                }],
                "dependencyGraph": {"document.submit": ["field.name"]},
            },
            "dataContract": {
                "mainData": {"id": 7, "name": "DOC-007", "native_extra": "kept"},
                "dataMeta": {"source": "orm", "revision": "baseline"},
            },
        }
        cases = (
            ("create", "draft", False, True),
            ("readonly", "draft", True, False),
            ("readonly", "approved", True, True),
            ("readonly", "blocked", True, False),
        )
        for mode, state, readonly, enabled in cases:
            with self.subTest(mode=mode, state=state):
                baseline = deepcopy(base_contract)
                baseline["pageInfo"].update({"renderProfile": mode, "state": state})
                baseline["statusContract"]["widgetStatus"][0]["readonly"] = readonly
                baseline["statusContract"]["buttonStatus"][0].update({
                    "disabled": not enabled,
                    "reasonCode": "OK" if enabled else "ACTION_NOT_ALLOWED",
                })
                baseline["actionContract"]["actionRuleList"][0].update({
                    "allowed": enabled,
                    "enabled": enabled,
                    "disabled": not enabled,
                })
                candidate_governance = {
                    "field_groups": {"main": ["name", "native_extra"]},
                    "configured_sections": [{
                        "identity": "key:main", "key": "main", "title": "main",
                        "fields": ["name", "native_extra"],
                    }],
                }
                source_contract = {"fields": {
                    "name": {"type": "char"}, "native_extra": {"type": "char"},
                    "line_ids": {"type": "one2many"},
                }}
                candidate = deepcopy(baseline)
                governance = {**candidate_governance, "field_semantic_roles": {
                    "name": "summary", "native_extra": "context", "line_ids": "relation",
                }, "section_semantic_roles": {"main": "audit"}}
                self.module._projection.apply_business_config_form_groups(
                    candidate, governance, source_contract=source_contract,
                )

                self.assertEqual(strip_allowed_role_delta(candidate), strip_allowed_role_delta(baseline))
                projected_group = candidate["layoutContract"]["containerTree"][1]
                self.assertEqual(projected_group["containerId"], "group.main")
                self.assertNotIn("formStructureRole", projected_group)
                self.assertEqual(
                    projected_group["children"][0]["formStructureRole"],
                    {"slot": "identity", "group": "main", "role": "summary"},
                )
                first = deepcopy(candidate)
                self.module._projection.apply_business_config_form_groups(
                    candidate, governance, source_contract=source_contract,
                )
                self.assertEqual(candidate, first)

    def test_semantic_entry_surface_preserves_complete_native_structure(self):
        handler = self.module.UiContractV2Handler(env=object())
        handler._form_structure_governance = lambda *_args, **_kwargs: {
            "form_structure_authority": "entry_semantic_surface",
            "field_groups": {
                "对象与状态": ["name", "line_ids"],
                "本次办理": ["amount"],
            },
            "hidden_field_names": [],
        }
        contract = {
            "pageInfo": {"viewType": "form", "model": "demo.business"},
            "layoutContract": {"containerTree": [
                {"type": "header", "children": [
                    {"type": "field", "name": "state", "widgetId": "field.state"},
                    {"type": "button", "name": "action_submit"},
                ]},
                {"type": "sheet", "string": "分类模板", "children": [
                    {"type": "group", "string": "分类模板章节", "children": [
                        {"type": "field", "name": "name", "widgetId": "field.name"},
                        {"type": "field", "name": "amount", "widgetId": "field.amount"},
                    ]},
                    {"type": "notebook", "children": [
                        {"type": "page", "string": "明细", "children": [
                            {
                                "type": "field",
                                "name": "line_ids",
                                "widgetId": "field.line_ids",
                                "componentConfig": {"fieldType": "one2many", "mode": "tree"},
                                "subview": {"type": "tree", "fields": ["product_id", "quantity"]},
                                "modifier": {"readonly": True},
                            },
                        ]},
                    ]},
                ]},
                {"type": "attachment", "name": "native_attachments"},
                {"type": "chatter", "name": "native_chatter"},
            ]},
            "formStructureContract": {"fieldRoles": {
                "name": {"role": "business_fact"},
                "amount": {"role": "business_fact"},
                "line_ids": {"role": "relation"},
            }},
        }
        source_contract = {
            "model": "demo.business",
            "view_type": "form",
            "fields": {
                "name": {"name": "name", "type": "char"},
                "amount": {"name": "amount", "type": "monetary"},
                "line_ids": {"name": "line_ids", "type": "one2many"},
                "state": {"name": "state", "type": "selection"},
            },
            "governance": {"view_orchestration": {
                "applied": True,
                "form_structure_authority": "entry_semantic_surface",
            }},
            "business_operation_profile": {"form_structure_governance": {
                "form_structure_authority": "entry_semantic_surface",
                "field_groups": {"分类模板章节": ["name", "amount"]},
                "hidden_field_names": [],
            }},
        }

        native_tree = deepcopy(contract["layoutContract"]["containerTree"])
        handler._apply_business_config_form_groups_to_v2(contract, source_contract=source_contract)

        tree = contract["layoutContract"]["containerTree"]
        self.assertEqual(tree, native_tree)
        self.assertEqual([node["type"] for node in tree], ["header", "sheet", "attachment", "chatter"])
        self.assertIn("分类模板章节", str(tree))
        self.assertEqual(str(tree).count("'name': 'line_ids'"), 1)
        relation = tree[1]["children"][1]["children"][0]["children"][0]
        self.assertEqual(relation["subview"], {"type": "tree", "fields": ["product_id", "quantity"]})
        self.assertEqual(relation["modifier"], {"readonly": True})
        self.assertEqual(tree[0]["children"][0]["name"], "state")

        first = deepcopy(tree)
        handler._apply_business_config_form_groups_to_v2(contract, source_contract=source_contract)
        self.assertEqual(contract["layoutContract"]["containerTree"], first)

    def test_semantic_entry_surface_does_not_reparent_native_fields(self):
        handler = self.module.UiContractV2Handler(env=object())
        handler._form_structure_governance = lambda *_args, **_kwargs: {
            "form_structure_authority": "entry_semantic_surface",
            "field_groups": {
                "收款账户": ["receipt_account_name", "receipt_account_no"],
                "付款账户": ["payment_account_name", "payment_account_no"],
            },
            "hidden_field_names": [],
        }
        contract = {
            "pageInfo": {"viewType": "form", "model": "demo.payment"},
            "layoutContract": {"containerTree": [{
                "type": "sheet",
                "string": "旧业务分类表单",
                "children": [
                    {"type": "group", "string": "收款账户", "children": [
                        {"type": "field", "name": "receipt_account_name", "widgetId": "field.receipt_account_name"},
                        {"type": "field", "name": "receipt_account_no", "widgetId": "field.receipt_account_no"},
                    ]},
                    {"type": "group", "string": "付款账户", "children": [
                        {"type": "field", "name": "payment_account_name", "widgetId": "field.payment_account_name"},
                        {"type": "field", "name": "payment_account_no", "widgetId": "field.payment_account_no"},
                    ]},
                ],
            }]},
        }
        source_contract = {
            "model": "demo.payment",
            "view_type": "form",
            "fields": {
                "receipt_account_name": {"name": "receipt_account_name", "type": "char"},
                "receipt_account_no": {"name": "receipt_account_no", "type": "char"},
                "payment_account_name": {"name": "payment_account_name", "type": "char"},
                "payment_account_no": {"name": "payment_account_no", "type": "char"},
            },
            "governance": {"view_orchestration": {
                "applied": True,
                "form_structure_authority": "entry_semantic_surface",
            }},
        }

        handler._apply_business_config_form_groups_to_v2(contract, source_contract=source_contract)

        tree = contract["layoutContract"]["containerTree"]
        self.assertEqual([node.get("string") for node in tree], ["旧业务分类表单"])
        self.assertEqual(
            [[child.get("name") for child in group.get("children", [])]
             for group in tree[0]["children"]],
            [
                ["receipt_account_name", "receipt_account_no"],
                ["payment_account_name", "payment_account_no"],
            ],
        )
        self.assertIn("旧业务分类表单", str(tree))

        first = deepcopy(tree)
        handler._apply_business_config_form_groups_to_v2(contract, source_contract=source_contract)
        self.assertEqual(contract["layoutContract"]["containerTree"], first)

    def test_final_layout_declares_columns_and_one_span_per_occurrence(self):
        for columns in (None, 1, 2, 3, 4, 6, 8, 12, 24):
            group = {"type": "group", "name": "g", "children": [
                {"type": "field", "name": "name", "widgetId": "w", "children": [], "widgetList": []}],
                "widgetList": [{"widgetId": "w", "span": 6}]}
            if columns is not None:
                group["attributes"] = {"col": str(columns)}
            contract = {"layoutContract": {"containerTree": [group]}}
            self.module._projection.normalize_final_layout_contract(contract)
            actual = contract["layoutContract"]["containerTree"][0]
            with self.subTest(columns=columns):
                self.assertEqual(actual["columns"], columns or 2)
                self.assertEqual(actual["children"][0]["span"], 24 // (columns or 2))
                self.assertEqual(actual["widgetList"][0]["span"], actual["children"][0]["span"])
                self.assertEqual(actual["widgetList"][0]["ownerContainerId"], actual["children"][0]["containerId"])

    def test_authorized_columns_patch_updates_native_aliases_before_projection(self):
        from odoo.addons.smart_core.core.form_configuration_compiler import compile_form_configuration
        group = {"type": "group", "name": "g", "native_locator": "/form/group", "occurrence_index": 1,
                 "attributes": {"col": "2"}, "cols": 2, "children": [{"type": "field", "name": "name", "native_locator": "/form/group/field", "occurrence_index": 1}]}
        config = types.SimpleNamespace(id=1, name="view_orchestration:sample", role_key="", priority=100, version_no=1,
            contract_json={"view_orchestration": {"context": {"source": "smart_core.lowcode.business_config"}, "views": {"form": {"node_patches": [
                {"target": "/form/group", "expected": {"type": "group", "name": "g", "occurrence_index": 1}, "set": {"columns": 4}}]}}}})
        tree, _ = compile_form_configuration([group], [config])
        contract = {"layoutContract": {"containerTree": tree}}
        self.module._projection.normalize_final_layout_contract(contract)
        actual = contract["layoutContract"]["containerTree"][0]
        self.assertEqual(actual["columns"], 4)
        self.assertEqual(actual["children"][0]["span"], 6)
        self.assertEqual(group["attributes"]["col"], "2")

    def test_final_layout_rejects_invalid_explicit_columns_and_span(self):
        from copy import deepcopy
        base = {"layoutContract": {"containerTree": [{"type": "group", "name": "g", "children": [{"type": "field", "name": "name"}]}]}}
        for columns in (True, 0, -1, 1.5, 5, 7, 25, "oops"):
            broken = deepcopy(base); broken["layoutContract"]["containerTree"][0]["columns"] = columns
            with self.subTest(columns=columns), self.assertRaises(ValueError):
                self.module._projection.normalize_final_layout_contract(broken)
        broken = deepcopy(base); broken["layoutContract"]["containerTree"][0].update(columns=2, attributes={"col": "3"})
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.module._projection.normalize_final_layout_contract(broken)
        for span in (False, 0, "12", 25):
            broken = deepcopy(base); broken["layoutContract"]["containerTree"][0]["children"][0]["span"] = span
            with self.subTest(span=span), self.assertRaises(ValueError):
                self.module._projection.normalize_final_layout_contract(broken)

    def test_final_layout_normalization_restores_root_container_invariants(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {
                "containerTree": [
                    {
                        "type": "header",
                        "name": "status",
                        "children": [],
                        "widgetList": [],
                    },
                    {
                        "type": "group",
                        "name": "business_details",
                        "string": "业务明细",
                        "label": "业务明细",
                        "children": [
                            {
                                "type": "field",
                                "name": "name",
                                "string": "名称",
                                "widgetId": "field.name",
                            },
                        ],
                        "widgetList": [],
                    },
                ],
            },
            "statusContract": {"containerStatus": []},
        }

        handler._normalize_final_layout_contract(contract)

        header, group = contract["layoutContract"]["containerTree"]
        self.assertEqual(header["containerId"], "status")
        self.assertEqual(header["containerType"], "header")
        self.assertEqual(header["title"], "")
        self.assertEqual(header["span"], 24)
        self.assertEqual(group["containerId"], "business_details")
        self.assertEqual(group["containerType"], "group")
        self.assertEqual(group["title"], "业务明细")
        field = group["children"][0]
        self.assertEqual(field["containerId"], "name")
        self.assertEqual(field["containerType"], "field")
        self.assertEqual(field["title"], "名称")
        # P0 native source omission resolves to two equal columns before child projection.
        self.assertEqual(group["columns"], 2)
        self.assertEqual(field["span"], 12)
        self.assertEqual(
            {row["containerId"] for row in contract["statusContract"]["containerStatus"]},
            {"status", "business_details", "name"},
        )

        first = deepcopy(contract)
        handler._normalize_final_layout_contract(contract)
        self.assertEqual(contract, first)

    def test_final_layout_normalization_canonicalizes_native_occurrence_aliases(self):
        handler = self.module.UiContractV2Handler(env=object())
        contract = {
            "layoutContract": {
                "containerTree": [{
                    "type": "group",
                    "name": "details",
                    "children": [{
                        "type": "field",
                        "name": "name",
                        "widgetId": "field.name.occ.test",
                        "native_locator": "/form[1]/group[1]/field[1]",
                        "occurrence_index": 1,
                        "source_position": 4,
                    }],
                    "widgetList": [],
                }],
            },
            "statusContract": {"containerStatus": []},
        }

        handler._normalize_final_layout_contract(contract)

        field = contract["layoutContract"]["containerTree"][0]["children"][0]
        self.assertEqual(field["nativeLocator"], "/form[1]/group[1]/field[1]")
        self.assertEqual(field["occurrenceIndex"], 1)
        self.assertEqual(field["sourcePosition"], 4)
        self.assertNotIn("native_locator", field)
        self.assertNotIn("occurrence_index", field)
        self.assertNotIn("source_position", field)

        conflict = deepcopy(contract)
        conflict_field = conflict["layoutContract"]["containerTree"][0]["children"][0]
        conflict_field["occurrence_index"] = 2
        with self.assertRaisesRegex(ValueError, "conflicting occurrence_index/occurrenceIndex"):
            handler._normalize_final_layout_contract(conflict)

    def test_resolved_semantic_contract_is_consumed_without_config_lookup(self):
        class _Config:
            id = 91
            name = "Published semantic form"
            priority = 700
            view_type = "form"
            contract_json = {
                "view_orchestration": {
                    "views": {
                        "form": {
                            "composition_mode": "entry_semantic_surface",
                            "columns": 2,
                            "semantic_anchors": [
                                {"role": "summary", "fields": ["name"]},
                            ],
                            "sections": [{
                                "key": "approval_audit", "title": "产品主章节",
                                "semantic_role": "audit", "fields": ["name"],
                            }],
                            "fields": [{"name": "name"}],
                        },
                    },
                },
            }

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, *args, **kwargs):
                return [_Config()]

        class _Env:
            def __getitem__(self, model):
                if model == "ui.business.config.contract":
                    raise AssertionError("handler must not read configuration")
                raise KeyError(model)

        handler = self.module.UiContractV2Handler(env=_Env())
        source = {
            "fields": {"name": {"name": "name", "type": "char", "string": "名称"}},
            "views": {"form": {"layout": []}},
        }

        resolve_structure_fixture(source, [_Config()])
        governance = handler._form_structure_governance(
            source,
            model="demo.business",
            view_type="form",
        )

        self.assertEqual(governance["form_structure_authority"], "entry_semantic_surface")
        self.assertEqual(governance["section_titles"], ["产品主章节"])
        self.assertEqual(governance["field_semantic_roles"], {"name": "summary"})
        self.assertEqual(governance["section_semantic_roles"], {"approval_audit": "audit"})
        self.assertEqual(governance["configured_sections"], [{
            "identity": "key:approval_audit", "key": "approval_audit",
            "title": "产品主章节", "fields": ["name"],
        }])

        without_key = deepcopy(_Config.contract_json)
        without_key["view_orchestration"]["views"]["form"]["sections"][0].pop("key")
        _Config.contract_json = without_key
        resolve_structure_fixture(source, [_Config()])
        governance_without_key = handler._form_structure_governance(
            source,
            model="demo.business",
            view_type="form",
        )
        self.assertEqual(governance_without_key["section_semantic_roles"], {})
        self.assertEqual(governance_without_key["configured_sections"][0]["key"], "")
    def test_real_payment_contract_only_annotates_existing_native_fields(self):
        repository = Path(__file__).resolve().parents[3]
        product_xml = repository / "addons/smart_construction_core/data/payment_request_form_productization_contract.xml"
        xml_root = ET.parse(product_xml).getroot()
        record = next(
            row for row in xml_root.iter("record")
            if row.get("id") == "business_config_contract_payment_request_pay_productized_form_v1"
        )
        raw_contract = next(
            field.get("eval") for field in record.findall("field")
            if field.get("name") == "contract_json"
        )
        product_contract = ast.literal_eval(raw_contract)
        form_spec = product_contract["view_orchestration"]["views"]["form"]

        class _Config:
            id = 775
            name = "payment_request_pay_productized_form_v1"
            priority = 700
            view_type = "form"
            contract_json = product_contract

        class _ConfigModel:
            def _effective_view_orchestration_contracts(self, *args, **kwargs):
                return [_Config()]

        class _Env:
            def __getitem__(self, model):
                if model == "ui.business.config.contract":
                    return _ConfigModel()
                raise KeyError(model)

        fields = []
        for anchor in form_spec["semantic_anchors"]:
            for name in anchor["fields"]:
                if name not in fields:
                    fields.append(name)
        field_nodes = [{
            "type": "field", "containerType": "field", "containerId": "field.%s" % name,
            "name": name, "title": name, "span": 12, "children": [], "widgetList": [],
            "modifiers": {"readonly": [["state", "!=", "draft"]]},
        } for name in fields]
        base_contract = {
            "pageInfo": {"viewType": "form", "model": "payment.request"},
            "layoutContract": {"containerTree": [{
                "type": "group", "containerType": "group", "containerId": "native.main",
                "title": "Native", "span": 24, "children": field_nodes, "widgetList": [],
            }, {
                "type": "notebook", "containerType": "notebook", "containerId": "native.relations",
                "title": "Relations", "span": 24, "children": [], "widgetList": [],
            }, {
                "type": "attachment", "containerType": "attachment", "containerId": "native.attachment",
                "title": "Attachments", "span": 24, "children": [], "widgetList": [],
            }, {
                "type": "chatter", "containerType": "chatter", "containerId": "native.chatter",
                "title": "Activity", "span": 24, "children": [], "widgetList": [],
            }]},
            "formStructureContract": {"fieldRoles": {
                name: {"slot": "body", "group": "native"} for name in fields
            }},
            "statusContract": {"containerStatus": [], "widgetStatus": [], "buttonStatus": [{
                "actionKey": "payment.execute", "visible": True, "disabled": False,
            }]},
            "actionContract": {"actionRuleList": [{
                "actionKey": "payment.execute", "backendIdentity": "button:object:action_execute",
                "allowed": True, "enabled": True, "disabled": False,
                "sourceTrace": [{"sourceChannel": "native", "sourceActionKey": "action_execute"}],
            }], "dependencyGraph": {"payment.execute": ["state"]}},
            "dataContract": {"mainData": {"id": 30, "state": "approved"}},
        }
        source_contract = {
            "model": "payment.request", "view_type": "form",
            "fields": {
                name: {"name": name, "type": "many2many" if name == "attachment_ids" else "char"}
                for name in fields
            },
        }
        handler = self.module.UiContractV2Handler(env=_Env())
        resolve_structure_fixture(source_contract, [_Config()])
        governance = handler._form_structure_governance(
            source_contract, model="payment.request", view_type="form",
        )
        self.assertEqual(governance["form_structure_authority"], "native_authority")
        self.assertEqual(governance["form_presentation_mode"], "task")
        self.assertEqual(governance["configured_sections"], [])
        semantic_roles = governance.get("field_semantic_roles") or {}
        for node in field_nodes:
            name = node["name"]
            role = semantic_roles.get(name)
            if not role:
                continue
            authority = {"role": role, "slot": "body", "group": "native"}
            node["formStructureRole"] = deepcopy(authority)
            base_contract["formStructureContract"]["fieldRoles"][name] = deepcopy(authority)
        baseline = deepcopy(base_contract)
        candidate = deepcopy(base_contract)
        self.module._projection.apply_business_config_form_groups(
            candidate, governance, source_contract=source_contract,
        )
        def strip_semantic_roles(value):
            if isinstance(value, list):
                return [strip_semantic_roles(item) for item in value]
            if not isinstance(value, dict):
                return value
            cleaned = {key: strip_semantic_roles(item) for key, item in value.items()}
            role = cleaned.get("formStructureRole")
            if isinstance(role, dict):
                role.pop("role", None)
                if not role:
                    cleaned.pop("formStructureRole", None)
            field_roles = cleaned.get("fieldRoles")
            if isinstance(field_roles, dict):
                for field_role in field_roles.values():
                    if isinstance(field_role, dict):
                        field_role.pop("role", None)
            return cleaned

        self.assertEqual(
            [node.get("containerId") for node in candidate["layoutContract"]["containerTree"]],
            ["native.main", "native.relations", "native.attachment", "native.chatter"],
        )
        self.assertNotIn("business_config_group_", str(candidate))
        container_types = [
            node.get("containerType") for node in candidate["layoutContract"]["containerTree"]
        ]
        self.assertIn("notebook", container_types)
        self.assertIn("attachment", container_types)
        self.assertIn("chatter", container_types)

        def find_field(nodes, name):
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if node.get("name") == name and node.get("containerType") == "field":
                    return node
                for key in ("children", "pages", "tabs", "nodes", "items"):
                    child = find_field(node.get(key) or [], name)
                    if child is not None:
                        return child
            return None

        for name in ("validation_status", "reject_reason"):
            field = find_field(candidate["layoutContract"]["containerTree"], name)
            self.assertIsNotNone(field)
            self.assertEqual(field["formStructureRole"]["role"], "audit")

        self.assertEqual(strip_semantic_roles(candidate), strip_semantic_roles(baseline))
        first = deepcopy(candidate)
        self.module._projection.apply_business_config_form_groups(
            candidate, governance, source_contract=source_contract,
        )
        self.assertEqual(candidate, first)

    def test_tree_projection_does_not_import_form_structure_fields_into_list_profile(self):
        class _Field:
            def __init__(self, field_type, string="", relation=""):
                self.type = field_type
                self.string = string
                self.comodel_name = relation

        class _Model:
            _fields = {
                "name": _Field("char", "名称"),
                "project_id": _Field("many2one", "项目", "project.project"),
                "visible_contract_amount": _Field("monetary", "合同金额"),
                "engineering_address": _Field("char", "工程地址"),
                "contract_payment_method_text": _Field("char", "合同约定付款方式"),
                "entry_time": _Field("datetime", "录入时间"),
                "state": _Field("selection", "状态"),
            }

            def fields_get(self, names):
                return {
                    name: {
                        "type": field.type,
                        "string": field.string,
                        "relation": field.comodel_name,
                    }
                    for name, field in self._fields.items()
                    if name in names
                }

        class _Env:
            def __contains__(self, model):
                return model == "construction.contract.income"

            def __getitem__(self, model):
                if model != "construction.contract.income":
                    raise KeyError(model)
                return _Model()

        handler = self.module.UiContractV2Handler(env=_Env())
        source_contract = {
            "fields": {
                "name": {"name": "name", "type": "char", "string": "名称"},
                "project_id": {"name": "project_id", "type": "many2one", "string": "项目"},
                "visible_contract_amount": {"name": "visible_contract_amount", "type": "monetary", "string": "合同金额"},
                "engineering_address": {"name": "engineering_address", "type": "char", "string": "工程地址"},
                "contract_payment_method_text": {
                    "name": "contract_payment_method_text",
                    "type": "char",
                    "string": "合同约定付款方式",
                },
                "entry_time": {"name": "entry_time", "type": "datetime", "string": "录入时间"},
                "state": {"name": "state", "type": "selection", "string": "状态"},
            },
            "views": {
                "tree": {
                    "columns_schema": [
                        {"name": "name", "string": "名称", "type": "char"},
                        {"name": "project_id", "string": "项目", "type": "many2one"},
                        {"name": "visible_contract_amount", "string": "合同金额", "type": "monetary"},
                    ]
                }
            },
        }

        handler._inject_business_operation_contract(
            source_contract,
            model="construction.contract.income",
            view_type="tree",
        )

        columns = source_contract["list_profile"]["columns"]
        self.assertEqual(columns, ["name", "project_id", "visible_contract_amount", "state"])
        self.assertNotIn("engineering_address", columns)
        self.assertNotIn("contract_payment_method_text", columns)
        self.assertNotIn("entry_time", columns)
        self.assertNotIn("form_structure_contract", source_contract)


class ProjectionEnvironmentAuthorityTest(unittest.TestCase):
    def setUp(self):
        from unittest.mock import MagicMock
        self.handler_module = _load_handler()
        self.business = MagicMock(uid=32, su=False, context={"company_id": 8})
        self.business.user.id = 32
        self.business.user.lang = "zh_CN"
        self.business.user.tz = "Asia/Shanghai"
        self.business.user.has_group.return_value = False
        self.metadata = MagicMock(uid=32, su=True)
        self.constructed = []
        def environment(cr, uid, context, su=False):
            result = types.SimpleNamespace(cr=cr, uid=uid, context=context, su=su)
            self.constructed.append(result)
            return result
        self.api = types.SimpleNamespace(Environment=MagicMock(side_effect=environment))
        sys.modules["odoo"].api = self.api
        path = Path(__file__).resolve().parents[1] / "handlers/ui_contract_preview.py"
        spec = importlib.util.spec_from_file_location("odoo.addons.smart_core.handlers._tested_ui_contract_preview", path)
        self.preview = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.preview)

    def test_actual_projection_preserves_separate_metadata_privilege_and_readonly_context(self):
        for uid, elevated in ((32, True), (1, True), (37, False), (32, False)):
            with self.subTest(metadata_uid=uid, metadata_su=elevated):
                self.metadata.uid, self.metadata.su = uid, elevated
                context = {"company_id": 8, "contract_projection_readonly": True}
                actor, metadata = self.preview.build_projection_environments(self.business, self.metadata, {}, context)
                self.assertEqual((actor.uid, actor.su), (32, False))
                self.assertEqual((metadata.uid, metadata.su), (uid, elevated))
                self.assertEqual(actor.context, context)
                self.assertEqual(metadata.context, context)

    def test_projection_locale_falls_back_to_authenticated_user_language(self):
        self.assertEqual(
            self.preview.authenticated_projection_locale(self.business, {}),
            {"lang": "zh_CN", "tz": "Asia/Shanghai"},
        )

    def test_projection_locale_prefers_the_request_locale_when_stated(self):
        for params in (
            {"lang": "en_US", "tz": "UTC"},
            {"context": {"lang": "en_US", "tz": "UTC"}},
        ):
            with self.subTest(params=params):
                self.assertEqual(
                    self.preview.authenticated_projection_locale(self.business, params),
                    {"lang": "en_US", "tz": "UTC"},
                )

    def test_projection_locale_resolves_lang_and_tz_independently(self):
        self.assertEqual(
            self.preview.authenticated_projection_locale(self.business, {"lang": "en_US"}),
            {"lang": "en_US", "tz": "Asia/Shanghai"},
        )
        self.assertEqual(
            self.preview.authenticated_projection_locale(self.business, {"tz": "UTC"}),
            {"lang": "zh_CN", "tz": "UTC"},
        )

    def test_projection_locale_never_fabricates_a_missing_locale(self):
        self.business.user.lang = ""
        self.business.user.tz = None
        for params in (
            {},
            {"lang": "   ", "tz": ""},
            {"context": "zh_CN"},
            {"context": {"lang": "", "tz": None}},
        ):
            with self.subTest(params=params):
                self.assertEqual(
                    self.preview.authenticated_projection_locale(self.business, params),
                    {},
                )
        self.assertEqual(
            self.preview.authenticated_projection_locale(object(), {"context": {"lang": "zh_CN"}}),
            {"lang": "zh_CN"},
        )

    def test_projection_locale_ignores_a_non_mapping_context(self):
        self.business.user.lang = ""
        self.business.user.tz = ""
        self.assertEqual(
            self.preview.authenticated_projection_locale(self.business, {"context": ["zh_CN"]}),
            {},
        )

    def test_main_projection_path_publishes_the_authenticated_locale(self):
        from unittest.mock import patch

        captured = {}

        class _Stop(Exception):
            pass

        def capture(env, su_env, params, context):
            captured["context"] = dict(context)
            raise _Stop

        handler = self.handler_module.UiContractV2Handler(env=self.business, su_env=self.metadata)
        with patch.object(handler, "_uses_native_form_source", return_value=False), patch.object(
            self.handler_module, "build_projection_environments", side_effect=capture
        ):
            with self.assertRaises(_Stop):
                handler.handle({"params": {"op": "model", "model": "res.partner", "view_type": "form"}})
        self.assertTrue(captured["context"]["contract_projection_readonly"])
        self.assertEqual(captured["context"]["lang"], "zh_CN")
        self.assertEqual(captured["context"]["tz"], "Asia/Shanghai")

    def test_unprivileged_preview_is_rejected_before_environment_construction(self):
        with self.assertRaises(self.preview.PreviewAccessDenied):
            self.preview.build_projection_environments(self.business, self.metadata, {"preview_token": "token"}, {})
        self.api.Environment.assert_not_called()

    def test_verified_preview_environment_failure_never_falls_back(self):
        from unittest.mock import MagicMock
        self.business.user.has_group.return_value = True
        self.business.company.id = 8
        self.business.cr.dbname = "test"
        changeset = self.business.__getitem__.return_value.sudo.return_value.search.return_value
        changeset.preview_expires_at = 20
        changeset.role_key = "config_admin"
        resolver = MagicMock()
        resolver.return_value.resolve_role_code.return_value = "config_admin"
        module_name = "odoo.addons.smart_core.identity.identity_resolver"
        prior = sys.modules.get(module_name)
        _install_module(module_name, IdentityResolver=resolver)
        sys.modules["odoo"].fields = types.SimpleNamespace(Datetime=types.SimpleNamespace(now=lambda: 10))
        self.api.Environment.side_effect = RuntimeError("environment rejected")
        try:
            with self.assertRaisesRegex(self.preview.PreviewAccessDenied, "无法建立"):
                self.preview.build_projection_environments(self.business, self.metadata,
                    {"preview_token": "token", "preview_role_key": "config_admin"}, {})
        finally:
            if prior is None: sys.modules.pop(module_name, None)
            else: sys.modules[module_name] = prior


if __name__ == "__main__":
    unittest.main()
