# -*- coding: utf-8 -*-
"""Every server-side publication decision consumes the one published authority.

``handlers/system_init.py`` fixes the product baseline: one navigation contract
owns both the rendered tree and its route authority.  ``sc.product.policy``
exposes that same published authority (``build_runtime_route_authority``) to
server-side consumers, and ``.agent/decisions/contract-first.yaml`` forbids
re-deriving release authorization from action declarations or native menu
existence.

Two consumers historically re-derived the authority on their own: the
``route.authority.validate`` gate and the context dispatch workspace carrier
pin.  A second derivation can answer a different question than the client asked
(the dispatch offered a menu the client then denied).  These checks execute the
real consumer bodies with the published authority injected, so going back to a
local derivation fails instead of silently drifting.
"""
import ast
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
HANDLER_PATH = ROOT / "handlers" / "route_authority_validate.py"
WORKSPACE_AUTHORITY_PATH = (
    REPO
    / "addons"
    / "smart_construction_core"
    / "models"
    / "support"
    / "context_workspace_entry_authority.py"
)


def _extract_method(path: Path, owner: str | None, name: str) -> ast.FunctionDef:
    body = ast.parse(path.read_text(encoding="utf-8")).body
    if owner is None:
        return next(
            node
            for node in body
            if isinstance(node, ast.FunctionDef) and node.name == name
        )
    cls = next(
        node
        for node in body
        if isinstance(node, ast.ClassDef) and node.name == owner
    )
    return next(
        node
        for node in cls.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )


def _compile(node: ast.FunctionDef, scope: dict):
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, "<consumer>", "exec"), scope)  # noqa: S102 - governed test harness
    return scope[node.name]


def _positive_int(value) -> int:
    try:
        parsed = int(value or 0)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


class _Result:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _Deny(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class RouteAuthoritySingleConsumerTest(unittest.TestCase):
    """Executes the consumer bodies against an injected published authority."""

    def setUp(self):
        self.published = {
            "primary_actions": [
                {
                    "action_id": 777,
                    "menu_id": 547,
                    "model": "sc.financing.loan",
                    "action_xmlid": "smart_construction_core.action_loan",
                    "route_kind": "PRIMARY_NAV",
                    "context_requirements": {},
                }
            ],
            "role_home_actions": [],
            "contextual_actions": [],
            "admin_actions": [],
            "menu_containers": [],
            "denied_actions": [],
        }
        self.calls = []

    # ------------------------------------------------------------------ #
    # route.authority.validate -- the client's runtime publication gate
    # ------------------------------------------------------------------ #
    def _handler(self):
        def build_runtime_route_authority(env):
            self.calls.append(env)
            return self.published

        scope = {
            "_positive_int": _positive_int,
            "IntentExecutionResult": _Result,
            "build_runtime_route_authority": build_runtime_route_authority,
            "params": None,
            "self": None,
        }
        scope["_select_route_entry"] = _compile(
            _extract_method(HANDLER_PATH, None, "_select_route_entry"), scope
        )
        handle = _compile(_extract_method(HANDLER_PATH, "RouteAuthorityValidateHandler", "handle"), scope)
        env = SimpleNamespace(companies=SimpleNamespace(ids=[21]), user=SimpleNamespace(id=210))
        owner = SimpleNamespace(
            env=env,
            params={},
            INTENT_TYPE="route.authority.validate",
            VERSION="1.0.0",
            SOURCE_KIND="route_authority_runtime_validation",
            _params=lambda payload: dict(payload or {}),
            _deny=lambda reason: _Result(ok=False, reason=reason),
        )

        def call(params):
            return handle(owner, params, None)

        return call

    def test_multi_scene_references_share_one_direct_execution_meaning(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("effective_authority_test", ROOT / "delivery" / "runtime_route_authority.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        base = {"menu_id": 0, "action_id": 777, "model": "sc.financing.loan",
                "route_kind": "CONTEXTUAL_ROUTE", "allowed_operation": "read"}
        for selected in (("A", "B"), ("B",), ()):
            with self.subTest(selected=selected):
                raw = {"contextual_actions": [{**base, "scene_key": scene, "item_key": "open"} for scene in selected]}
                self.published = module.coalesce_effective_route_authority(raw)
                result = self._handler()({"action_id": 777})
                self.assertEqual(bool(result.ok), bool(selected))
                if selected:
                    references = self.published["contextual_actions"][0]["scene_references"]
                    self.assertEqual({row["scene_key"] for row in references}, set(selected))
                self.assertEqual(len(raw["contextual_actions"]), len(selected))
        for difference in ({"context_requirements": {"required_query": ["project_id"]}},
                           {"allowed_operation": "write"}, {"domain": "[('active','=',True)]"},
                           {"context": "{'default_kind':'other'}"}):
            with self.subTest(difference=difference):
                self.published = module.coalesce_effective_route_authority({
                    "contextual_actions": [dict(base), {**base, **difference}]})
                self.assertFalse(self._handler()({"action_id": 777}).ok)

    def test_coalescing_retains_contextual_action_only_admission_across_buckets(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("effective_authority_test", ROOT / "delivery" / "runtime_route_authority.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        base = {"action_id": 777, "model": "sc.financing.loan", "allowed_operation": "read"}
        self.published = module.coalesce_effective_route_authority({
            "primary_actions": [{**base, "menu_id": 1, "route_kind": "PRIMARY_NAV"},
                                {**base, "menu_id": 2, "route_kind": "PRIMARY_NAV"}],
            "contextual_actions": [{**base, "menu_id": 1, "route_kind": "CONTEXTUAL_ROUTE"}],
        })
        result = self._handler()({"action_id": 777})
        self.assertTrue(result.ok)
        self.assertEqual(result.data["menu_id"], 1)
        self.assertTrue(self._handler()({"action_id": 777, "menu_id": 1}).ok)
        self.assertTrue(self._handler()({"action_id": 777, "menu_id": 2}).ok)
        rows = self.published["primary_actions"] + self.published["contextual_actions"]
        # Existing browser resolver requires this marker for action-only links.
        self.assertEqual(len([row for row in rows if row["route_kind"] == "CONTEXTUAL_ROUTE"]), 1)

    def test_the_validate_gate_reads_the_published_authority(self):
        call = self._handler()
        result = call({"action_id": 777})
        self.assertEqual(len(self.calls), 1, "the gate must consume the published authority")
        self.assertTrue(result.ok)
        self.assertEqual(result.data["menu_id"], 547)
        self.assertEqual(result.data["model"], "sc.financing.loan")

    def test_the_validate_gate_denies_an_unreleased_entry_from_the_authority(self):
        call = self._handler()
        self.published["primary_actions"] = []
        self.published["denied_actions"] = [
            {"action_id": 777, "menu_id": 547, "reason_code": "PRODUCT_ENTRY_NOT_RELEASED"}
        ]
        result = call({"action_id": 777})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "PRODUCT_ENTRY_NOT_RELEASED")

    def test_the_validate_gate_denies_an_action_the_authority_omits(self):
        call = self._handler()
        result = call({"action_id": 424242})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "ROUTE_ACTION_NOT_AUTHORIZED")

    def test_the_validate_gate_resolves_an_action_through_its_action_scoped_entry(self):
        # The product navigation legitimately points a menu at an action that
        # also has an action-scoped route (no carrier menu).  The SPA resolves
        # that tuple through the action-scoped entry, so the gate must agree
        # instead of demanding a globally unique action.
        call = self._handler()
        self.published["primary_actions"].append({
            "action_id": 777,
            "menu_id": 0,
            "model": "sc.financing.loan",
            "action_xmlid": "smart_construction_core.action_loan",
            "route_kind": "ADMIN_ROUTE",
            "context_requirements": {},
        })
        result = call({"action_id": 777})
        self.assertTrue(result.ok)
        self.assertEqual(result.data["menu_id"], 0)
        self.assertEqual(result.data["route_kind"], "ADMIN_ROUTE")

    def test_the_validate_gate_keeps_a_carrier_only_action_resolvable(self):
        result = self._handler()({"action_id": 777})
        self.assertTrue(result.ok)
        self.assertEqual(result.data["menu_id"], 547)

    def test_the_validate_gate_fails_closed_on_unresolvable_carrier_ambiguity(self):
        call = self._handler()
        self.published["primary_actions"].append({
            "action_id": 777,
            "menu_id": 984,
            "model": "sc.financing.loan",
            "action_xmlid": "smart_construction_core.action_loan",
            "route_kind": "PRIMARY_NAV",
            "context_requirements": {},
        })
        result = call({"action_id": 777})
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "ROUTE_ACTION_NOT_AUTHORIZED")

    def test_the_validate_gate_still_enforces_scoped_context_requirements(self):
        call = self._handler()
        self.published["admin_actions"].append({
            "action_id": 777,
            "menu_id": 0,
            "model": "sc.financing.loan",
            "action_xmlid": "smart_construction_core.action_loan",
            "route_kind": "CONTEXTUAL_ROUTE",
            "context_requirements": {"required_query": ["project_id"]},
        })
        denied = call({"action_id": 777})
        self.assertFalse(denied.ok)
        self.assertEqual(denied.reason, "ROUTE_CONTEXT_REQUIRED")
        allowed = call({"action_id": 777, "project_id": 31})
        self.assertTrue(allowed.ok)

    # ------------------------------------------------------------------ #
    # the dispatch carrier pin -- the workspace hands back one route
    # ------------------------------------------------------------------ #
    def _route_authority(self):
        module = types.ModuleType("odoo.addons.smart_core.delivery.runtime_route_authority")

        def build_runtime_route_authority(env):
            self.calls.append(env)
            return self.published

        module.build_runtime_route_authority = build_runtime_route_authority
        saved = sys.modules.get(module.__name__)
        sys.modules[module.__name__] = module
        self.addCleanup(
            lambda: sys.modules.__setitem__(module.__name__, saved)
            if saved is not None
            else sys.modules.pop(module.__name__, None)
        )
        scope = {
            "_ROUTE_AUTHORITY_BUCKETS": (
                "primary_actions",
                "role_home_actions",
                "contextual_actions",
                "admin_actions",
                "menu_containers",
            ),
            "self": None,
        }
        return _compile(
            _extract_method(
                WORKSPACE_AUTHORITY_PATH,
                "ScContextWorkspaceEntryAuthority",
                "_sc_route_authority",
            ),
            scope,
        )

    def test_the_dispatch_pin_reads_the_published_authority(self):
        route_authority = self._route_authority()
        owner = SimpleNamespace(env=SimpleNamespace(cr=SimpleNamespace(dbname="sc_test")))
        entries = route_authority(owner)
        self.assertEqual(len(self.calls), 1, "the pin must consume the published authority")
        self.assertEqual([row["menu_id"] for row in entries], [547])

    def test_the_dispatch_pin_offers_nothing_when_the_authority_is_denied(self):
        route_authority = self._route_authority()
        self.published["primary_actions"] = []
        self.published["denied_actions"] = [
            {"action_id": 777, "menu_id": 547, "reason_code": "PRODUCT_ENTRY_NOT_RELEASED"}
        ]
        owner = SimpleNamespace(env=SimpleNamespace(cr=SimpleNamespace(dbname="sc_test")))
        self.assertEqual(route_authority(owner), [])

    def test_the_dispatch_pin_offers_nothing_when_the_authority_is_unavailable(self):
        route_authority = self._route_authority()
        self.published = None
        owner = SimpleNamespace(env=SimpleNamespace(cr=SimpleNamespace(dbname="sc_test")))
        self.assertEqual(route_authority(owner), [])

    def test_the_dispatch_pin_does_not_derive_its_own_projection(self):
        source = WORKSPACE_AUTHORITY_PATH.read_text(encoding="utf-8")
        body = source.split("def _sc_route_authority", 1)[1].split("\n    def ", 1)[0]
        self.assertIn("build_runtime_route_authority", body)
        self.assertNotIn("DeliveryEngine", body)
        self.assertNotIn("IdentityResolver", body)

    def test_the_validate_gate_does_not_derive_its_own_projection(self):
        source = HANDLER_PATH.read_text(encoding="utf-8")
        body = source.split("    def handle(", 1)[1]
        self.assertIn("build_runtime_route_authority", body)
        for removed in (
            "_load_platform_release_gate",
            "filter_route_authority_by_publication",
            "ProductPolicyService",
        ):
            self.assertNotIn(removed, body)

    # ------------------------------------------------------------------ #
    # the shared authority keeps native execution independent from product pages
    # ------------------------------------------------------------------ #
    def test_scene_index_uses_only_published_pairs_and_preserves_ambiguity(self):
        spec = importlib.util.spec_from_file_location("scene_index_test", ROOT / "delivery/runtime_route_authority.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        row = {"scene_key": "entry.menu", "menu_id": 1, "action_id": 2, "model": "x.form"}
        index = module.index_published_scene_targets({
            "primary_actions": [row, {**row, "scene_key": "entry.hidden", "allowed": False}],
            "contextual_actions": [dict(row), {**row, "action_id": 3},
                                   {**row, "scene_key": "entry.closed", "allowed_operation": "none"}],
            "denied_actions": [{**row, "scene_key": "entry.denied"}],
        })
        self.assertEqual(set(index), {"entry.menu"})
        self.assertEqual([(target["menu_id"], target["action_id"]) for target in index["entry.menu"]],
                         [(1, 2), (1, 3)])
        policy = SimpleNamespace(_published_route_snapshot=lambda: ({}, index))
        self.assertEqual(module.published_scene_targets({"sc.product.policy": policy}, "entry.menu"), index["entry.menu"])
        self.assertEqual(module.published_scene_targets({"sc.product.policy": policy}, "entry.hidden"), ())

    def test_the_shared_authority_keeps_native_execution_unfiltered(self):
        """Installed/SEC-qualified actions do not require a product page row."""
        source = (ROOT / "delivery" / "runtime_route_authority.py").read_text(encoding="utf-8")
        builder = source.split("def _build_runtime_route_authority", 1)[1]
        self.assertIn("EffectiveDeliveryService(env).resolve", builder)
        self.assertIn("request_context=request_context", builder)
        self.assertNotIn("handlers.system_init", builder)
        shared = (ROOT / "delivery" / "effective_delivery_service.py").read_text(encoding="utf-8")
        engine = (ROOT / "delivery" / "delivery_engine.py").read_text(encoding="utf-8")
        self.assertIn("enforce_release=True", engine)
        self.assertIn("enforce_access=True", engine)
        self.assertNotIn("filter_route_authority_by_publication", shared)
        self.assertNotIn("_filter_nav_by_release_gate", shared)
        self.assertIn("_native_execution_surface", shared)
        self.assertIn("platform_release_gate", shared)
        self.assertNotIn("load_capabilities", shared)
        published = source.split("def published_route_authority", 1)[1].split(
            "def build_runtime_route_authority", 1
        )[0]
        self.assertIn("EFFECTIVE_ROUTE_AUTHORITY_FACT", published)
        self.assertIn("request_context.fact", published)
        self.assertIn("request_context=request_context", published)

    def test_route_qualification_uses_one_fact_scope_per_resolution(self):
        from unittest.mock import patch

        calls = []
        class FactScope:
            def __init__(self, env):
                self.env = env
                self.values = {}

            def resolve(self, key, loader):
                if key not in self.values:
                    self.values[key] = loader()
                return self.values[key]

        class Delivery:
            def __init__(self, env):
                self.env = env

            def resolve(self, _params, *, request_context):
                calls.append(request_context)
                load = lambda: object()
                self_outer.assertIs(request_context.env, self.env)
                self_outer.assertIs(request_context.resolve("declarations", load),
                                    request_context.resolve("declarations", load))
                return SimpleNamespace(route_authority={})

        self_outer = self
        route_module = "odoo.addons.smart_core.delivery.runtime_route_authority"
        spec = importlib.util.spec_from_file_location(route_module, ROOT / "delivery/runtime_route_authority.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        env = SimpleNamespace(context={})
        provided = FactScope(env)
        with patch.dict(sys.modules, {
            "odoo.addons.smart_core.delivery.effective_delivery_service": SimpleNamespace(EffectiveDeliveryService=Delivery),
            "odoo.addons.smart_core.core.system_init_request_context": SimpleNamespace(SystemInitRequestContext=FactScope),
        }):
            module._build_runtime_route_authority(env)
            module._build_runtime_route_authority(env)
            module._build_runtime_route_authority(env, request_context=provided)
        self.assertIsNot(calls[0], calls[1])
        self.assertIs(calls[2], provided)

    def test_plain_dict_request_context_keeps_the_legacy_authority_path(self):
        module_path = ROOT / "delivery" / "runtime_route_authority.py"
        spec = importlib.util.spec_from_file_location(
            "runtime_route_authority_legacy_context_under_test",
            module_path,
        )
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        expected = {"primary_actions": [{"menu_id": 1, "action_id": 2}]}
        policy = SimpleNamespace(published_route_authority=lambda: expected)
        env = {"sc.product.policy": policy}

        self.assertIs(
            module.published_route_authority(
                env,
                request_context={"legacy_context_payload": True},
            ),
            expected,
        )


if __name__ == "__main__":
    unittest.main()
