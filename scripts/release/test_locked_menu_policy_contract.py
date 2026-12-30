#!/usr/bin/env python3
from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import json
import importlib.util
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[2]
NAVIGATION_TARGET_PATH = ROOT / "addons/smart_core/core/navigation_entry_target.py"
NAVIGATION_TARGET_SPEC = importlib.util.spec_from_file_location(
    "navigation_entry_target_contract_test", NAVIGATION_TARGET_PATH
)
assert NAVIGATION_TARGET_SPEC and NAVIGATION_TARGET_SPEC.loader
NAVIGATION_TARGET = importlib.util.module_from_spec(NAVIGATION_TARGET_SPEC)
NAVIGATION_TARGET_SPEC.loader.exec_module(NAVIGATION_TARGET)
MODULE_PATH = ROOT / "addons/smart_construction_core/services/locked_menu_policy_contract.py"
SPEC = importlib.util.spec_from_file_location("locked_menu_policy_contract", MODULE_PATH)
assert SPEC and SPEC.loader
CONTRACT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CONTRACT)


ROLE_SURFACE_MODULE_PATH = ROOT / "addons/smart_construction_core/services/role_surface_contract.py"
_ROLE_SURFACE_MODULE_CACHE: dict = {}


def _load_role_surface_contract_module():
    """Load the runtime overlay module without a live Odoo registry."""
    cached = _ROLE_SURFACE_MODULE_CACHE.get("module")
    if cached is not None:
        return cached
    for name in (
        "odoo",
        "odoo.addons",
        "odoo.addons.smart_core",
        "odoo.addons.smart_core.delivery",
        "odoo.addons.smart_construction_core",
        "odoo.addons.smart_construction_core.services",
    ):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules[
        "odoo.addons.smart_construction_core.services.locked_menu_policy_contract"
    ] = CONTRACT
    identity_name = "odoo.addons.smart_core.delivery.scene_identity"
    identity_spec = importlib.util.spec_from_file_location(
        identity_name, ROOT / "addons/smart_core/delivery/scene_identity.py"
    )
    identity = importlib.util.module_from_spec(identity_spec)
    identity_spec.loader.exec_module(identity)
    sys.modules[identity_name] = identity
    spec = importlib.util.spec_from_file_location("role_surface_contract", ROLE_SURFACE_MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.__package__ = 'odoo.addons.smart_construction_core.services'
    sys.modules['odoo.addons.smart_construction_core.services.role_catalog_contract'] = _load_role_catalog_contract_module()
    _ROLE_SURFACE_MODULE_CACHE["module"] = module
    return module


def _code_map_landing(path: Path) -> dict:
    source = path.read_text(encoding="utf-8")
    start = source.index("ROLE_SURFACE_OVERRIDES")
    start = source.index("{", start)
    depth = 0
    end = start
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index
                break
    value = ast.literal_eval(source[start : end + 1])
    return {
        str(role): list((meta or {}).get("landing_scene_candidates") or [])
        for role, meta in value.items()
        if isinstance(meta, dict)
    }


POLICY_MAPS_PATH = ROOT / "addons/smart_construction_core/core_extension_policy_maps.py"
IDENTITY_MODULE_PATH = ROOT / "addons/smart_core/identity/identity_resolver.py"
ROLE_CATALOG_MODULE_PATH = ROOT / "addons/smart_construction_core/services/role_catalog_contract.py"
_IDENTITY_MODULE_CACHE: dict = {}
_ROLE_CATALOG_MODULE_CACHE: dict = {}


def _load_policy_maps_module():
    spec = importlib.util.spec_from_file_location("sc_core_extension_policy_maps", POLICY_MAPS_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_role_catalog_contract_module():
    """Load the contract role-catalog provider without a live Odoo registry."""
    cached = _ROLE_CATALOG_MODULE_CACHE.get("module")
    if cached is not None:
        return cached
    for name in (
        "odoo",
        "odoo.addons",
        "odoo.addons.smart_construction_core",
        "odoo.addons.smart_construction_core.services",
    ):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules[
        "odoo.addons.smart_construction_core.services.locked_menu_policy_contract"
    ] = CONTRACT
    spec = importlib.util.spec_from_file_location("role_catalog_contract", ROLE_CATALOG_MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # This explicit artifact fixture supplies the database transport boundary;
    # production providers no longer load the shipped file themselves.
    module.load_database_role_contract = lambda env=None, **kwargs: CONTRACT.load_locked_menu_policy_contract()
    _ROLE_CATALOG_MODULE_CACHE["module"] = module
    return module


def _load_identity_resolver_module():
    """Load the P0 identity resolver without a live Odoo registry."""
    cached = _IDENTITY_MODULE_CACHE.get("module")
    if cached is not None:
        return cached
    for name in (
        "odoo",
        "odoo.addons",
        "odoo.addons.smart_core",
        "odoo.addons.smart_core.core",
        "odoo.addons.smart_core.utils",
    ):
        sys.modules.setdefault(name, types.ModuleType(name))
    entry_target = types.ModuleType("odoo.addons.smart_core.core.navigation_entry_target")
    entry_target.build_scene_entry_target = lambda *args, **kwargs: None
    sys.modules["odoo.addons.smart_core.core.navigation_entry_target"] = entry_target
    hooks = types.ModuleType("odoo.addons.smart_core.utils.extension_hooks")
    hooks.call_extension_hook_first = lambda *args, **kwargs: None
    sys.modules["odoo.addons.smart_core.utils.extension_hooks"] = hooks
    spec = importlib.util.spec_from_file_location("sc_identity_resolver_under_test", IDENTITY_MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    _IDENTITY_MODULE_CACHE["module"] = module
    return module


class LockedMenuPolicyContractTests(unittest.TestCase):
    def setUp(self):
        self.baseline = ROOT / "scripts/verify/baselines/formal_business_product_menu_policy_v1.json"
        self.checksum = ROOT / "scripts/verify/baselines/formal_business_product_menu_policy_v1.json.sha256"
        self.archive_views = (
            ROOT
            / "addons/smart_construction_core/views/core/fund_legacy_readonly_archive_views.xml"
        )
        self.module_manifest = ROOT / "addons/smart_construction_core/__manifest__.py"
        self.restore_script = ROOT / "scripts/ops/formal_product_menu_policy_restore.py"
        self.runtime_audit = ROOT / "scripts/verify/construction_product_menu_release_audit.py"
        self.contract_runtime_audit = ROOT / "scripts/verify/contract_product_menu_release_audit.py"

    def test_action_only_targets_use_stable_external_ids(self):
        self.assertEqual(
            CONTRACT.FORMAL_ACTION_ONLY_MENU_TARGETS[
                "smart_construction_core.menu_sc_material_rental_in_acceptance"
            ],
            "smart_construction_core.action_sc_material_rental_in_acceptance",
        )
        for menu_xmlid, action_xmlid in CONTRACT.FORMAL_ACTION_ONLY_MENU_TARGETS.items():
            self.assertTrue(menu_xmlid.startswith("smart_construction_core.menu_"))
            self.assertTrue(action_xmlid.startswith("smart_construction_core.action_"))

    def test_formal_restore_delegates_to_product_owner_without_menu_overrides(self):
        source = self.restore_script.read_text(encoding="utf-8")
        tree = ast.parse(source)
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        delegated = [node for node in ast.walk(main) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "synchronize_locked_formal_menu_policy"]
        self.assertEqual(len(delegated), 1)
        self.assertIn("Policy.sync_construction_menu_product_policies()", source)
        self.assertNotIn("FORMAL_MASTER_DATA_MENU_CONFIG", source)
        self.assertNotIn("def _hydrate_menu_row", source)
        self.assertNotIn("def _resolve_runtime_target", source)
        self.assertNotIn('menu_record.sudo().write({"active": True})', source)

    def test_runtime_release_audit_consumes_action_only_contract(self):
        source = self.runtime_audit.read_text(encoding="utf-8")
        self.assertIn("FORMAL_ACTION_ONLY_MENU_TARGETS", source)
        self.assertIn("FinalMenuNavigationService", source)
        self.assertIn('convergence.get("source") != "delivery_engine"', source)
        self.assertIn('"menu_id": int(menu.id) if menu else 0', source)

    def test_contract_runtime_audit_consumes_locked_product_contract(self):
        source = self.contract_runtime_audit.read_text(encoding="utf-8")
        self.assertIn("load_locked_menu_policy_contract", source)
        self.assertIn("def _locked_contract_menu_keys", source)
        self.assertNotIn("REQUIRED_RELEASED_SETTLEMENT_MENU_XMLIDS", source)

    def test_synchronization_missing_native_action_fails_without_fabrication(self):
        self.assertEqual(CONTRACT.FORMAL_INITIALIZATION_ACTION_SPECS, {})
        source = (ROOT / "addons/smart_construction_core/models/support/product_policy_sync.py").read_text()
        tree = ast.parse(source)
        klass = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        method = next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == "synchronize_locked_formal_menu_policy")
        normalize = next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == "_normalize_locked_menu_row")
        values_method = next(node for node in klass.body if isinstance(node, ast.FunctionDef) and node.name == "_policy_values_from_product")
        method.decorator_list = []
        normalize.decorator_list = []
        values_method.decorator_list = []
        namespace = {"_text": lambda value: str(value or "").strip(),
                     "load_locked_menu_policy_contract": lambda **kw: {"products": {"test": {"menu_groups": [{"menus": [{"menu_xmlid": "test.menu", "action_xmlid": "test.action"}]}]}}},
                     "canonical_group_label": lambda value: value,
                     "declared_scene_entry_key": lambda row: "",
                     "FORMAL_ACTION_ONLY_MENU_TARGETS": {},
                     "FORMAL_BUSINESS_DECISION_REQUIRED_TARGETS": {},
                     "LockedMenuPolicyContractError": CONTRACT.LockedMenuPolicyContractError}
        exec(compile(ast.Module(body=[values_method, normalize, method], type_ignores=[]), "sync_under_test", "exec"), namespace)
        reads = []
        class MissingNativeEnvironment:
            def ref(self, key, **kwargs):
                reads.append(key)
                return False
            def __getitem__(self, model):
                raise AssertionError("must not fabricate native records: " + model)
        policy = types.SimpleNamespace(env=MissingNativeEnvironment(), search=lambda *args, **kwargs: False)
        policy.sudo = lambda: policy
        policy.with_context = lambda **kwargs: policy
        policy._normalize_locked_menu_row = types.MethodType(
            namespace["_normalize_locked_menu_row"], policy
        )
        policy._policy_values_from_product = types.MethodType(
            namespace["_policy_values_from_product"], policy
        )
        policy._capabilities_from_user_confirmed_menu_groups = lambda groups: []
        with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "unresolved action"):
            namespace[method.name](policy, "test", installation_contract={
                "products": {"test": {"menu_groups": [{"menus": [{
                    "menu_xmlid": "test.menu", "action_xmlid": "test.action",
                }]}]}},
            })
        self.assertEqual(reads, ["test.menu", "test.action"])

    def test_fund_archives_are_installed_xml_contracts_not_dynamic_fallbacks(self):
        xml = self.archive_views.read_text(encoding="utf-8")
        for action_xmlid in (
            "action_sc_fuel_card_registration_formal",
            "action_sc_fuel_card_recharge_formal",
        ):
            self.assertIn(f'id="{action_xmlid}"', xml)
            self.assertNotIn(
                f"smart_construction_core.{action_xmlid}",
                CONTRACT.FORMAL_INITIALIZATION_ACTION_SPECS,
            )
        self.assertIn("online_old_legacy_direct:direct_acceptance", xml)
        self.assertIn("direct_acceptance:油卡登记", xml)
        self.assertIn("direct_acceptance:充值登记", xml)
        self.assertIn('create="false" edit="false" delete="false" duplicate="false"', xml)

    def test_fund_archive_menu_loads_after_organization_parent_definition(self):
        manifest = ast.literal_eval(self.module_manifest.read_text(encoding="utf-8"))
        data_files = manifest["data"]
        self.assertLess(
            data_files.index("views/core/office_admin_document_views.xml"),
            data_files.index("views/core/fund_legacy_readonly_archive_views.xml"),
        )

    def test_tax_certificate_target_is_resolved_as_installed_menu(self):
        menu_xmlid = "smart_construction_core.menu_sc_tax_certificate_registration_user"
        action_xmlid = "smart_construction_core.action_sc_tax_certificate_registration_user"
        self.assertNotIn(menu_xmlid, CONTRACT.FORMAL_ACTION_ONLY_MENU_TARGETS)
        self.assertNotIn(menu_xmlid, CONTRACT.FORMAL_BUSINESS_DECISION_REQUIRED_TARGETS)
        self.assertNotIn(action_xmlid, CONTRACT.FORMAL_INITIALIZATION_ACTION_SPECS)
        self.assertNotEqual(action_xmlid, "smart_construction_core.action_sc_invoice_registration")

    def test_role_surface_contract_declares_platform_safe_landing_for_every_role(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        for product_key in CONTRACT.REQUIRED_PRODUCT_KEYS:
            surface = CONTRACT.product_role_surface(contract, product_key)
            self.assertEqual(surface.get("platform_safe_landing_scene"), "workspace.home")
            declared = CONTRACT.role_landing_candidates(contract, product_key)
            self.assertTrue(declared, f"{product_key} must declare role landing candidates")
            for role_code, candidates in declared.items():
                self.assertIn(
                    "workspace.home",
                    candidates,
                    f"{product_key}.{role_code} must be able to reach the platform-safe landing scene",
                )
                self.assertEqual(
                    candidates[0],
                    "workspace.home",
                    f"{product_key}.{role_code} first hop must avoid completed initialization",
                )
            resolver = _load_identity_resolver_module().IdentityResolver()
            for role in ("business_config_admin", "business_full"):
                candidates = declared[role]
                self.assertEqual(
                    resolver._pick_landing_scene(
                        candidates,
                        {"enterprise.setup", "workspace.home"},
                    ),
                    "workspace.home",
                )
                self.assertEqual(
                    resolver._pick_landing_scene(
                        candidates,
                        {"enterprise.setup"},
                    ),
                    "enterprise.setup",
                )
            # The released role landing must never send a role to a scene the
            # published surface does not grant, which is what caused the
            # login -> access-denied first hop.
            self.assertNotEqual(
                declared.get("business_config_admin", [None])[0],
                "projects.list",
            )

    def test_role_surface_declaration_must_include_platform_safe_landing(self):
        payload = json.loads(self.baseline.read_text(encoding="utf-8"))
        for product in payload["products"]:
            product["role_surface"]["roles"]["pm"]["landing_scene_candidates"] = ["projects.list"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline, checksum = self._write_contract(root, payload)
            with self.assertRaises(CONTRACT.LockedMenuPolicyContractError) as ctx:
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)
            self.assertEqual(ctx.exception.code, "LOCKED_MENU_ROLE_SURFACE_INVALID")

    def test_role_surface_declaration_must_be_non_empty_object(self):
        payload = json.loads(self.baseline.read_text(encoding="utf-8"))
        for product in payload["products"]:
            product["role_surface"]["roles"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline, checksum = self._write_contract(root, payload)
            with self.assertRaises(CONTRACT.LockedMenuPolicyContractError) as ctx:
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)
            self.assertEqual(ctx.exception.code, "LOCKED_MENU_ROLE_SURFACE_INVALID")

    def test_contract_role_landing_overlay_uses_contract_as_authority(self):
        module = _load_role_surface_contract_module()
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        sentinel = {
            "business_config_admin": {"label": "业务配置管理员"},
            "unknown_role_kept": {"landing_scene_candidates": ["custom.scene"]},
        }
        overrides, receipt = module.apply_contract_role_landing(sentinel)
        declared = {}
        for product_key in CONTRACT.REQUIRED_PRODUCT_KEYS:
            for role, candidates in CONTRACT.role_landing_candidates(contract, product_key).items():
                declared.setdefault(role, candidates)
        self.assertEqual(receipt["contract_status"], "ok", receipt)
        self.assertEqual(receipt["contract_sha256"], contract["sha256"])
        self.assertTrue(receipt["overlaid_roles"])
        for role, candidates in declared.items():
            self.assertEqual(overrides[role]["landing_scene_candidates"], candidates, role)
            self.assertEqual(candidates[0], "workspace.home", role)
        # A role the contract does not declare keeps its own declaration.
        self.assertEqual(overrides["unknown_role_kept"]["landing_scene_candidates"], ["custom.scene"])

    def test_role_landing_overlay_falls_back_safely_when_contract_unreadable(self):
        module = _load_role_surface_contract_module()
        provider = _load_role_catalog_contract_module()
        original = provider.load_database_role_contract
        provider.load_database_role_contract = lambda *a, **k: (_ for _ in ()).throw(
            CONTRACT.LockedMenuPolicyContractError("LOCKED_MENU_BASELINE_MISSING", "test")
        )
        try:
            sentinel = {"pm": {"landing_scene_candidates": ["workspace.home", "portal.dashboard"]}}
            overrides, receipt = module.apply_contract_role_landing(sentinel)
        finally:
            provider.load_database_role_contract = original
            self.assertEqual(receipt["contract_status"], "unavailable")
        self.assertEqual(overrides["pm"]["landing_scene_candidates"], ["workspace.home", "portal.dashboard"])

    def test_material_entry_projection_requires_effective_same_role_duty(self):
        module = _load_role_surface_contract_module()
        material_xmlid = "smart_construction_core.group_sc_cap_material_user"
        read_xmlid = "smart_construction_core.group_sc_cap_material_read"
        prefix = "smart_construction_core."
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from scripts.audit.build_role_authority_matrix import load_acl, load_menu_and_action_facts

        source = Path(__file__).resolve().parents[2] / (
            "addons/smart_construction_core/data/scenario_product_surface.json"
        )
        surface = json.loads(source.read_text(encoding="utf-8"))
        scenarios = [
            {**scene, "active": True}
            for scene in surface["scenarios"]
            if scene["key"] in ("supply.procurement", "supply.inventory")
        ]
        handles = [xmlid for scene in scenarios for xmlid in scene["intents"]["handle"]]
        self.assertEqual(len(handles), len(set(handles)))
        files = [self.module_manifest.parent / path
                 for path in ast.literal_eval(self.module_manifest.read_text())["data"] if path.endswith(".xml")]
        native_menus, actions = load_menu_and_action_facts(files)
        # Group patches can reference an action without repeating its model.
        models = {}
        for path in files:
            for record in ElementTree.parse(path).findall(".//record[@model='ir.actions.act_window']"):
                target = record.findtext("field[@name='res_model']")
                if target:
                    identity = record.attrib["id"]
                    xmlid = identity if "." in identity else prefix + identity
                    models.setdefault(xmlid, set()).add(target.strip())

        groups = {material_xmlid: 1, read_xmlid: 2}
        menus = {}
        for xmlid in handles:
            action_id = native_menus[xmlid]["action"]
            model, = models[action_id]
            self.assertTrue(model, action_id)
            group_ids = [groups.setdefault(group, len(groups) + 1) for group in sorted(actions[action_id]["groups"])]
            action = types.SimpleNamespace(
                _name="ir.actions.act_window", res_model=model, groups_id=types.SimpleNamespace(ids=group_ids),
            )
            menus[xmlid] = types.SimpleNamespace(
                _name="ir.ui.menu", sudo=lambda action=action: types.SimpleNamespace(action=action),
            )
        acl = {
            (index, row["model"], groups[material_xmlid]): tuple(row[key] for key in ("read", "write", "create", "unlink"))
            for index, row in enumerate(load_acl(), 1) if row["group_xmlid"] == material_xmlid
        }
        writable = {model for (_, model, _), rights in acl.items() if all(rights[:3])}
        manager_only = {prefix + "menu_sc_purchase_item", prefix + "menu_sc_purchase_supplier_price"}
        for xmlid in manager_only:
            self.assertIn(xmlid, handles)
            self.assertEqual(actions[native_menus[xmlid]["action"]]["groups"], {prefix + "group_sc_cap_purchase_manager"})
            self.assertNotIn(menus[xmlid].sudo().action.res_model, writable)
        grants = []
        user = types.SimpleNamespace(
            _sc_business_role_grants=lambda: grants,
            _sc_role_scope_native_acls=lambda model: acl,
            _sc_resolved_group_ids=lambda names: {groups[name] for name in names},
            groups_id=types.SimpleNamespace(ids=[1, 2]),
            has_group=lambda name: name in groups and groups[name] in user.groups_id.ids,
        )
        env = types.SimpleNamespace(
            user=user, company=types.SimpleNamespace(id=7),
            ref=lambda xmlid, raise_if_not_found=True: menus[xmlid],
        )
        projection = types.SimpleNamespace(load_published_runtime_surface=lambda env: {"scenarios": scenarios})
        roles = "odoo.addons.smart_construction_core.services.scenario_surface_projection"
        material = {
            "capability_group_xmlids": [material_xmlid],
            "acl": [(*identity, *right) for identity, right in acl.items()],
        }
        assigned = ([7], ("direct",), material)
        eligible = [xmlid for xmlid in handles if menus[xmlid].sudo().action.res_model in writable
                    and menus[xmlid].sudo().action.res_model != "sc.material.catalog"]
        plan = prefix + "menu_project_material_plan"
        self.assertTrue({
            plan, prefix + "menu_sc_material_purchase_request", prefix + "menu_sc_material_rfq",
            prefix + "menu_sc_material_acceptance", prefix + "menu_sc_material_inbound",
        } <= set(eligible))
        self.assertNotIn(prefix + "menu_sc_purchase_order", eligible)
        plan_key = module.native_delegate_scene_key(menu_xmlid=plan)
        explicit_plan = {
            **material,
            "handling_capability_keys": ["supply.procurement"],
            "handling_capability_facts": {"supply.procurement": {"entry_scene_keys": [plan_key]}},
        }
        with patch.dict(sys.modules, {roles: projection}):
            for label, source_grants, expected in (
                ("direct material duty", [assigned], eligible),
                ("only frozen plan entry", [([7], ("direct",), explicit_plan)], [plan]),
                ("other company", [([8], ("direct",), material)], []),
                ("no effective strategies", [([7], (), material)], []),
                ("different role supplies ACL", [
                    ([7], ("direct",), {**material, "acl": []}),
                    ([7], ("direct",), {**material, "capability_group_xmlids": [read_xmlid]}),
                ], []),
                ("revoked material duty", [], []),
            ):
                with self.subTest(label=label):
                    grants[:] = source_grants
                    self.assertEqual(module.principal_duty_menu_xmlids(env), (expected, []))
            grants[:] = [assigned]
            self.assertTrue(manager_only.isdisjoint(module.principal_duty_menu_xmlids(env)[0]))
            user.groups_id.ids = [2]
            self.assertEqual(module.principal_duty_menu_xmlids(env), ([], []))
            user.groups_id.ids = [1, 2]

            plan_acl = next(identity for identity in acl if identity[1] == "project.material.plan")
            acl[plan_acl] = (True, False, False, False)
            self.assertEqual(module.principal_duty_menu_xmlids(env)[0], [entry for entry in eligible if entry != plan])
            inventory = next(scene for scene in scenarios if scene["key"] == "supply.inventory")
            inventory["active"] = False
            self.assertEqual(
                module.principal_duty_menu_xmlids(env)[0],
                [entry for entry in eligible if entry not in inventory["intents"]["handle"] and entry != plan],
            )

    def test_equipment_entry_requires_explicit_effective_duty(self):
        module = _load_role_surface_contract_module()
        prefix = "smart_construction_core."
        equipment = prefix + "group_sc_cap_equipment_user"
        reader = prefix + "group_sc_cap_equipment_read"
        manager = prefix + "group_sc_cap_equipment_manager"
        groups = {equipment: 1, reader: 2, manager: 3}
        entry = prefix + "menu_sc_equipment_request"
        supporting_entry = prefix + "menu_sc_equipment_plan"
        excluded_entries = {
            prefix + "menu_sc_equipment_settlement": "sc.equipment.settlement",
            prefix + "menu_sc_product_equipment_shift_v1": "sc.equipment.usage",
        }
        scene = {
            "key": "resource.equipment", "active": True,
            "intents": {"handle": [entry, supporting_entry, *excluded_entries]},
        }
        action = types.SimpleNamespace(
            _name="ir.actions.act_window", res_model="sc.equipment.request",
            groups_id=types.SimpleNamespace(ids=[1, 2, 3]),
        )
        supporting_action = types.SimpleNamespace(
            _name="ir.actions.act_window", res_model="sc.equipment.plan",
            groups_id=types.SimpleNamespace(ids=[1, 2, 3]),
        )
        actions = {entry: action, supporting_entry: supporting_action}
        acl = {(15, "sc.equipment.request", 1): (True, True, True, False)}
        for acl_id, (menu_xmlid, model) in enumerate(excluded_entries.items(), 20):
            actions[menu_xmlid] = types.SimpleNamespace(
                _name="ir.actions.act_window", res_model=model, groups_id=types.SimpleNamespace(ids=[1]),
            )
            acl[(acl_id, model, 1)] = (True, True, True, False)
        facts = {
            "capability_group_xmlids": [equipment],
            "acl": [(*identity, *rights) for identity, rights in acl.items()],
        }
        grants = []
        user = types.SimpleNamespace(
            _sc_business_role_grants=lambda: grants,
            _sc_role_scope_native_acls=lambda model: acl,
            _sc_resolved_group_ids=lambda names: {groups[name] for name in names},
            groups_id=types.SimpleNamespace(ids=[1, 2, 3]),
            has_group=lambda name: name in groups and groups[name] in user.groups_id.ids,
        )
        env = types.SimpleNamespace(
            user=user, company=types.SimpleNamespace(id=7),
            ref=lambda xmlid, raise_if_not_found=True: types.SimpleNamespace(
                _name="ir.ui.menu", sudo=lambda: types.SimpleNamespace(action=actions[xmlid]),
            ),
        )
        projection = types.SimpleNamespace(load_published_runtime_surface=lambda env: {"scenarios": [scene]})
        with patch.dict(sys.modules, {"odoo.addons.smart_construction_core.services.scenario_surface_projection": projection}):
            for label, effective_grants, expected in (
                ("same role, own company and current ACL", [([7], ("direct",), facts)], [entry]),
                ("other company", [([8], ("direct",), facts)], []),
                ("equipment ACL inherited by another explicit duty", [
                    ([7], ("direct",), {**facts, "capability_group_xmlids": [manager]}),
                ], []),
                ("explicit duty and ACL split between roles", [
                    ([7], ("direct",), {**facts, "acl": []}),
                    ([7], ("direct",), {**facts, "capability_group_xmlids": [reader]}),
                ], []),
                ("same role scoped to a different handling entry", [
                    ([7], ("direct",), {
                        **facts, "handling_capability_keys": ["equipment.plan.manage"],
                        "handling_capability_facts": {"equipment.plan.manage": {
                            "entry_scene_keys": [module.native_delegate_scene_key(menu_xmlid=supporting_entry)],
                        }},
                    }),
                ], []),
                ("no effective duty", [], []),
            ):
                with self.subTest(label=label):
                    grants[:] = effective_grants
                    self.assertEqual(module.principal_duty_menu_xmlids(env), (expected, []))
            grants[:] = [([7], ("direct",), facts)]
            scene["active"] = False
            self.assertEqual(module.principal_duty_menu_xmlids(env), ([], []))
            scene["active"] = True
            action.groups_id.ids = [42]
            self.assertEqual(module.principal_duty_menu_xmlids(env), ([], []))
            action.groups_id.ids = [1]
            acl.clear()
            self.assertEqual(module.principal_duty_menu_xmlids(env), ([], []))

    def test_role_entry_projection_respects_frozen_handling_sources(self):
        module = _load_role_surface_contract_module()
        prefix = "smart_construction_core."
        role_groups = {
            prefix + "group_sc_cap_site_variation_read": 1,
            prefix + "group_sc_cap_subcontract_variation_read": 2,
            prefix + "group_sc_cap_settlement_user": 3,
        }
        entries = [
            (prefix + "menu_sc_product_site_variation_v1", "project.delivery_record",
             "sc.site.variation", {"default_variation_scope": "general"}, [1]),
            (prefix + "menu_sc_product_subcontract_variation_v1", "resource.subcontract",
             "sc.site.variation", {"default_variation_scope": "subcontract"}, [2]),
            (prefix + "menu_sc_p1_income_settlement", "contract.settlement",
             "sc.settlement.order", {"default_settlement_type": "in"}, [3]),
            (prefix + "menu_sc_p1_expense_settlement", "contract.settlement",
             "sc.settlement.order", {"default_settlement_type": "out"}, [3]),
        ]
        menus = {}
        scenes = {}
        for menu_id, scene, model, context, groups in entries:
            action = types.SimpleNamespace(
                _name="ir.actions.act_window", res_model=model, context=repr(context),
                groups_id=types.SimpleNamespace(ids=groups),
            )
            menus[menu_id] = types.SimpleNamespace(
                _name="ir.ui.menu", sudo=lambda action=action: types.SimpleNamespace(action=action),
            )
            scenes.setdefault(scene, {"key": scene, "active": True, "intents": {"handle": []}})
            scenes[scene]["intents"]["handle"].append(menu_id)
        acl = {(10, "sc.site.variation", 1): (True,), (20, "sc.site.variation", 2): (True,)}
        acl_rows = [(*identity, True) for identity in acl]
        grants = []
        user = types.SimpleNamespace(
            _sc_business_role_grants=lambda: grants,
            _sc_role_scope_native_acls=lambda model: acl,
            _sc_resolved_group_ids=lambda names: {role_groups[name] for name in names},
            groups_id=types.SimpleNamespace(ids=[1, 2, 3]),
            has_group=lambda name: name in role_groups,
        )
        env = types.SimpleNamespace(
            user=user, company=types.SimpleNamespace(id=7),
            ref=lambda xmlid, raise_if_not_found=True: menus.get(xmlid),
        )
        projection = types.SimpleNamespace(
            load_published_runtime_surface=lambda env: {"scenarios": list(scenes.values())},
        )
        roles = "odoo.addons.smart_construction_core.services.scenario_surface_projection"
        all_roots = {
            "capability_group_xmlids": list(role_groups),
            "acl": acl_rows,
            "graph": [(1, []), (2, []), (3, [])],
        }

        def scene_role(key, *menu_ids):
            return {
                **all_roots,
                "handling_capability_keys": [key],
                "handling_capability_facts": {
                    key: {"entry_scene_keys": [module.native_delegate_scene_key(menu_xmlid=menu_id) for menu_id in menu_ids]},
                },
            }

        general, subcontract, income, expense = menus
        direct_general = {**all_roots, "capability_group_xmlids": [next(iter(role_groups))]}
        quality = scene_role("project.quality", prefix + "menu_sc_quality_issue")
        cases = [
            ("ancestor groups alone", [([7], ("direct",), quality)], []),
            ("mixed direct selection", [([7], ("direct",), quality), ([7], ("direct",), direct_general)], [general]),
            ("wrong-company independent duty", [([7], ("direct",), quality), ([8], ("direct",), direct_general)], []),
            ("exact variation entry", [([7], ("direct",), scene_role("resource.subcontract", subcontract))], [subcontract]),
            ("exact settlement entries", [([7], ("direct",), scene_role("contract.settlement", income, expense))], [income, expense]),
            ("frozen product default", [([7], ("direct",), {
                **direct_general, "source_kind": "product_default", "handling_capability_keys": ["project.quality"],
            })], [general]),
        ]
        with patch.dict(sys.modules, {roles: projection}):
            for label, source, expected in cases:
                with self.subTest(label=label):
                    grants[:] = source
                    allowed, denied = module.principal_duty_menu_xmlids(env)
                    self.assertEqual(allowed, expected)
                    scene_grant = any(module._handling_entry_scene_keys(facts) is not None for _, _, facts in source)
                    self.assertEqual(set(denied), set(menus) - set(expected) if scene_grant else set())
        self.assertEqual(module.variation_handling_scope_domain(env, quality), [("variation_scope", "in", [])])
        self.assertEqual(module.variation_handling_scope_domain(env, scene_role("project.delivery_record", general)),
                         [("variation_scope", "in", ["general"])])
        both_scenes = scene_role("project.delivery_record", general)
        both_scenes["handling_capability_keys"].append("resource.subcontract")
        both_scenes["handling_capability_facts"].update(
            scene_role("resource.subcontract", subcontract)["handling_capability_facts"]
        )
        self.assertEqual(module.variation_handling_scope_domain(env, both_scenes),
                         [("variation_scope", "in", ["general", "subcontract"])])
        menu_ref = module.native_delegate_reference_from_scene_key(module.native_delegate_scene_key(menu_xmlid=general))
        self.assertEqual(menu_ref["xmlid"], general)
        self.assertNotIn("action_xmlid", menu_ref)
        action_xmlid = prefix + "action_sc_product_site_variation_v1"
        menus[action_xmlid] = menus[general].sudo().action
        self.assertEqual(
            module.variation_handling_scope_domain(env, scene_role("project.delivery_record", action_xmlid)),
            [("variation_scope", "in", [])],
        )
        self.assertEqual(module.variation_handling_scope_domain(env, direct_general), [])

    def test_code_role_surface_maps_mirror_the_released_contract(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        declared = {}
        for product_key in CONTRACT.REQUIRED_PRODUCT_KEYS:
            for role, candidates in CONTRACT.role_landing_candidates(contract, product_key).items():
                declared.setdefault(role, candidates)
                self.assertEqual(declared[role], candidates, role)
        for relative in (
            "addons/smart_construction_core/core_extension_policy_maps.py",
            "addons/smart_construction_scene/core_extension.py",
        ):
            code_map = _code_map_landing(ROOT / relative)
            if not code_map:
                continue
            projected, receipt = _load_role_surface_contract_module().apply_contract_role_landing(
                {role: {"landing_scene_candidates": candidates} for role, candidates in code_map.items()})
            self.assertEqual(receipt["contract_status"], "ok")
            for role in code_map:
                self.assertIn(role, declared, f"{relative}: {role} is not declared by the contract")
                self.assertEqual(
                    projected[role]["landing_scene_candidates"],
                    declared[role],
                    f"{relative}: {role} landing must mirror the released contract",
                )

    def test_role_catalog_matches_declared_code_role_maps(self):
        """The contract role catalog and the P1 code declarations cannot drift."""
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        resolution = CONTRACT.role_catalog_resolution(contract)
        policy = _load_policy_maps_module()

        projected, receipt = _load_role_catalog_contract_module().apply_contract_role_catalog({
            "role_groups_explicit": policy.ROLE_GROUPS_EXPLICIT,
            "role_groups_capability_fallback": policy.ROLE_GROUPS_CAPABILITY_FALLBACK,
            "role_precedence": policy.ROLE_PRECEDENCE,
        })
        self.assertEqual(receipt["contract_status"], "ok")
        for role, groups in resolution["bindings"].items():
            with self.subTest(role=role):
                self.assertEqual(
                    sorted(projected["role_groups_explicit"].get(role) or ()),
                    sorted(groups),
                    f"{role} group binding must be declared by the contract",
                )
        declared_order = [role for role in resolution["precedence"] if role in projected["role_precedence"]]
        self.assertEqual(
            declared_order,
            [role for role in projected["role_precedence"] if role in set(resolution["bindings"])],
            "role precedence must follow the contract catalog order, not a code literal",
        )
        for role, groups in resolution["capability_groups"].items():
            with self.subTest(role=f"capability:{role}"):
                self.assertEqual(
                    sorted(projected["role_groups_capability_fallback"].get(role) or ()),
                    sorted(groups),
                    f"{role} capability fallback must be declared by the contract",
                )
        self.assertTrue(
            resolution["metadata"]["business_full"]["identity_role"],
            "business_full is a declared role; capability groups are a separate concept",
        )
        for role in resolution["synthetic_role_codes"]:
            self.assertNotIn(role, resolution["bindings"], f"{role} is synthetic and cannot be a delivered role")

    def test_business_config_admin_is_composable_without_full_role_group(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        resolution = CONTRACT.role_catalog_resolution(contract)
        resolver = self._contract_resolver(resolution)
        groups = (
            set(resolution["bindings"]["business_config_admin"])
            | set(resolution["bindings"]["finance"])
        )

        role_codes, evidence = resolver.resolve_role_codes_with_evidence(groups)

        self.assertEqual(role_codes, ["business_config_admin", "finance"])
        self.assertEqual(evidence["surface_roles"], ["business_config_admin", "finance"])

    def test_role_groups_only_compose_capability_authorization(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from scripts.verify.role_capability_group_authority_guard import group_graph, manifest_group_xml_paths
        graph = group_graph(manifest_group_xml_paths())

        def closure(group):
            seen = set()
            stack = [group]
            while stack:
                current = stack.pop()
                if current in seen:
                    continue
                seen.add(current)
                stack.extend(graph.get(current, []))
            return seen

        full_role = "smart_construction_core.group_sc_business_full"
        config_role = "smart_construction_core.group_sc_role_business_admin"
        full_capability = "smart_construction_core.group_sc_cap_business_full"
        config_capability = "smart_construction_core.group_sc_cap_business_config_admin"
        self.assertNotIn(full_role, closure(config_role))
        self.assertIn(config_capability, closure(config_role))
        self.assertIn(full_capability, closure(full_role))
        self.assertNotIn(full_capability, closure(config_capability))
        self.assertNotIn(full_role, closure(config_capability))

        permission_sources = (
            ROOT / "addons/smart_construction_core/security/ir.model.access.csv",
            ROOT / "addons/smart_construction_core/security/sc_record_rules.xml",
        )
        permission_sources += tuple(
            (ROOT / "addons/smart_construction_core/views").rglob("*.xml")
        )
        for path in permission_sources:
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("group_sc_role_", source, str(path))

        approval_source = (
            ROOT / "addons/smart_construction_core/models/support/approval_policy.py"
        ).read_text(encoding="utf-8")
        approval_map = approval_source.split("APPROVAL_SCOPE_GROUP_XMLIDS = {", 1)[1].split("}", 1)[0]
        self.assertNotIn("group_sc_role_", approval_map)
        self.assertIn("group_sc_cap_", approval_map)

    def test_declared_roles_are_pairwise_distinguishable(self):
        """Different roles must be genuinely different principals.

        Menus differ per role because the permission data differs: each role
        binds its own real group xmlids, so two roles that shared a binding
        would be indistinguishable at the menu/ACL layer and the per-role
        surface would silently collapse.  The role set stays a contract value;
        what is locked here is that every declared role is independently
        reachable and no two roles alias each other.
        """
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        resolution = CONTRACT.role_catalog_resolution(contract)
        bindings = {role: tuple(groups) for role, groups in resolution["bindings"].items()}
        self.assertGreater(len(bindings), 1, "a product role set must declare more than one role")
        seen: dict[tuple, str] = {}
        for role, groups in bindings.items():
            with self.subTest(role=role):
                self.assertTrue(groups, f"{role} must bind at least one real group")
                self.assertNotIn(groups, seen, f"{role} aliases {seen.get(groups)}")
            seen[groups] = role
        # Menus differ per role because the permission data differs.  The
        # landing hop is deliberately shared (the platform-safe workspace
        # home), so role differentiation must be asserted on the declared
        # delivered menu surface, not on the landing candidate list.
        policy = _load_policy_maps_module()
        delivered: dict[str, frozenset] = {}
        for role in resolution["bindings"]:
            meta = policy.ROLE_SURFACE_OVERRIDES.get(role) or {}
            delivered[role] = frozenset(
                str(xmlid)
                for field in ("primary_menu_xmlids", "role_home_menu_xmlids", "menu_xmlids")
                for xmlid in meta.get(field) or []
            )
        self.assertGreater(
            len(set(delivered.values())),
            1,
            "declared roles must not all publish the same delivered menu surface",
        )
        restricted = policy.ROLE_SURFACE_OVERRIDES.get("restricted") or {}
        self.assertTrue(restricted.get("deny_all_navigation"), "the synthetic role must deny navigation")
        self.assertFalse(delivered.get("restricted"), "the synthetic role must deliver no menu")

    def test_role_catalog_drives_resolution_and_fails_closed(self):
        """Behaviour, not strings: declared roles resolve; unknown groups fail closed.

        The default role set is contract data, so a role added to the catalog
        (bound to real res.groups) resolves without a code change, while a
        principal whose real groups match no declared role always lands on the
        declared synthetic role.  A declaration never widens group visibility.
        """
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        resolution = CONTRACT.role_catalog_resolution(contract)
        resolver = _load_identity_resolver_module().IdentityResolver()
        resolver._role_groups_explicit = {role: set(groups) for role, groups in resolution["bindings"].items()}
        resolver._role_precedence = tuple(resolution["precedence"])
        resolver._role_groups_capability_fallback = {
            role: set(groups) for role, groups in resolution["capability_groups"].items()
        }
        resolver._capability_role_codes = tuple(resolution["capability_role_codes"])
        resolver._capability_fallback_order = tuple(resolution["capability_fallback_order"])
        resolver._synthetic_role_codes = tuple(resolution["synthetic_role_codes"])
        resolver._role_meta = {role: dict(meta) for role, meta in resolution["metadata"].items()}

        for role, groups in resolution["bindings"].items():
            with self.subTest(role=role):
                self.assertEqual(resolver.resolve_role_codes_with_evidence({groups[0]})[0], [role])
                self.assertEqual(resolver.resolve_role_code(set(groups)), role)

        for role in resolution["capability_fallback_order"]:
            groups = sorted(resolution["capability_groups"].get(role) or ())
            self.assertTrue(groups, f"{role} declares no capability fallback group")
            with self.subTest(role=f"fallback:{role}"):
                self.assertEqual(resolver.resolve_role_code({groups[-1]}), role)

        terminal_codes, terminal_evidence = resolver.resolve_role_codes_with_evidence({"base.group_system"})
        self.assertEqual(terminal_codes, list(resolution["synthetic_role_codes"]))
        self.assertEqual(terminal_evidence["source"], "no_authoritative_role")

        declared_roles = set(resolution["bindings"]) | set(resolution["synthetic_role_codes"])
        known_roles = (
            set(resolver._role_precedence)
            | set(resolver._role_groups_explicit)
            | set(resolver._capability_role_codes)
        )
        self.assertLessEqual(
            known_roles,
            declared_roles,
            "the resolver must not know a role that the contract catalog does not declare",
        )

    @staticmethod
    def _contract_resolver(resolution):
        """IdentityResolver wired directly from a contract role-catalog projection."""
        resolver = _load_identity_resolver_module().IdentityResolver()
        resolver._role_groups_explicit = {
            role: set(groups) for role, groups in resolution["bindings"].items()
        }
        resolver._role_precedence = tuple(resolution["precedence"])
        resolver._role_groups_capability_fallback = {
            role: set(groups) for role, groups in resolution["capability_groups"].items()
        }
        resolver._capability_role_codes = tuple(resolution["capability_role_codes"])
        resolver._capability_fallback_order = tuple(resolution["capability_fallback_order"])
        resolver._synthetic_role_codes = tuple(resolution["synthetic_role_codes"])
        resolver._role_meta = {role: dict(meta) for role, meta in resolution["metadata"].items()}
        return resolver

    @classmethod
    def _provider_resolver(cls, resolution):
        """IdentityResolver wired through the real provider projection hook.

        This is the path the runtime actually takes: the P1 code-declared role
        maps are overlaid with the versioned contract catalog by
        ``role_catalog_contract.apply_contract_role_catalog`` and the result is
        handed to the P0 resolver.  Asserting only on
        ``role_catalog_resolution`` would miss a re-introduction of the
        conflation inside that overlay or inside the resolver.
        """
        policy = _load_policy_maps_module()
        provider = _load_role_catalog_contract_module()
        base = {
            "role_precedence": policy.ROLE_PRECEDENCE,
            "role_groups_explicit": {
                role: tuple(groups or ()) for role, groups in policy.ROLE_GROUPS_EXPLICIT.items()
            },
            "role_groups_capability_fallback": {
                role: tuple(groups or ())
                for role, groups in policy.ROLE_GROUPS_CAPABILITY_FALLBACK.items()
            },
            "role_meta": {},
            "capability_role_codes": (),
            "capability_fallback_order": (),
            "synthetic_role_codes": (),
        }
        projected, _receipt = provider.apply_contract_role_catalog(base)
        resolver = _load_identity_resolver_module().IdentityResolver()
        resolver._role_groups_explicit = {
            role: set(groups) for role, groups in projected["role_groups_explicit"].items()
        }
        resolver._role_precedence = tuple(projected["role_precedence"])
        resolver._role_groups_capability_fallback = {
            role: set(groups) for role, groups in projected["role_groups_capability_fallback"].items()
        }
        resolver._capability_role_codes = tuple(projected["capability_role_codes"])
        resolver._capability_fallback_order = tuple(projected["capability_fallback_order"])
        resolver._synthetic_role_codes = tuple(projected["synthetic_role_codes"])
        resolver._role_meta = {role: dict(meta) for role, meta in resolution["metadata"].items()}
        return resolver

    def test_capability_groups_are_fallbacks_not_identity_roles(self):
        """Role groups identify principals; capability groups authorize them."""
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        resolution = CONTRACT.role_catalog_resolution(contract)
        self.assertEqual(resolution["capability_role_codes"], ())
        for role, groups in resolution["bindings"].items():
            if role in {"business_full", "system_admin"}:
                continue
            with self.subTest(role=role):
                self.assertTrue(
                    all("group_sc_role_" in group for group in groups),
                    f"{role} identity must be declared by role groups: {groups}",
                )
        for role, groups in resolution["capability_groups"].items():
            with self.subTest(role=f"fallback:{role}"):
                self.assertTrue(
                    groups and all("group_sc_cap_" in group for group in groups),
                    f"{role} fallback must be declared by capability groups: {groups}",
                )
        resolver = self._provider_resolver(resolution)
        for role in resolution["capability_fallback_order"]:
            groups = sorted(resolution["capability_groups"].get(role) or ())
            self.assertIn(
                role,
                resolution["bindings"],
                f"{role} fallback must also declare an identity role",
            )
            self.assertEqual(
                resolver.resolve_role_code(set(groups)),
                role,
                f"{role} capability fallback must resolve without a role group",
            )

    def _write_contract(self, root: Path, payload) -> tuple[Path, Path]:
        baseline = root / CONTRACT.BASELINE_FILE
        checksum = root / CONTRACT.BASELINE_CHECKSUM_FILE
        raw = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        baseline.write_bytes(raw)
        checksum.write_text(f"{hashlib.sha256(raw).hexdigest()}  {CONTRACT.BASELINE_FILE}\n", encoding="utf-8")
        return baseline, checksum

    @staticmethod
    def _declared_menu_count(contract):
        """Menu count is a versioned contract value, never a frozen literal.

        The product surface is expected to iterate; the invariant the gate
        protects is that the declared, projected and accepted counts stay
        identical, not that the number is 89 forever.
        """
        return contract["payload"]["policy_strategy"]["effective_menu_count_per_product"]

    def test_versioned_locked_baseline_loads_and_contains_expected_contract(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        self.assertEqual(
            contract["sha256"],
            hashlib.sha256(CONTRACT.default_contract_paths()[0].read_bytes()).hexdigest(),
        )
        declared = self._declared_menu_count(contract)
        for product_key in CONTRACT.REQUIRED_PRODUCT_KEYS:
            rows = CONTRACT.baseline_rows(contract, product_key)
            self.assertEqual(len(rows), declared)
            self.assertIn(
                (
                    "产品配置",
                    "表单配置",
                    "smart_construction_core.menu_sc_business_config_workbench",
                ),
                rows,
            )
            self.assertIn(
                (
                    "行政中心",
                    "员工档案",
                    "smart_construction_core.menu_sc_employee_management",
                ),
                rows,
            )
            self.assertIn(
                (
                    "产品配置",
                    "系统用户",
                    "smart_construction_core.menu_sc_runtime_user_management",
                ),
                rows,
            )
            self.assertIn(
                (
                    "项目中心",
                    "新项目立项",
                    "smart_construction_core.menu_sc_project_initiation",
                ),
                rows,
            )
            self.assertIn(
                (
                    "成本中心",
                    "成本计划编制",
                    "smart_construction_core.menu_sc_p1_cost_plan",
                ),
                rows,
            )
            self.assertIn(
                (
                    "合同中心",
                    "日常合同",
                    "smart_construction_core.menu_sc_p1_daily_contract",
                ),
                rows,
            )
            self.assertNotIn("smart_construction_core.menu_sc_historical_payment_fact", {row[2] for row in rows})

    def test_missing_baseline_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "LOCKED_MENU_BASELINE_MISSING"):
                CONTRACT.load_locked_menu_policy_contract(root / "missing.json", root / "missing.sha256")

    def test_invalid_json_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            baseline, checksum = self._write_contract(Path(temp), b"{not-json")
            with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "LOCKED_MENU_BASELINE_INVALID"):
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)

    def test_checksum_mismatch_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root / CONTRACT.BASELINE_FILE
            checksum = root / CONTRACT.BASELINE_CHECKSUM_FILE
            baseline.write_text("{}", encoding="utf-8")
            checksum.write_text("0" * 64, encoding="utf-8")
            with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "sha256 mismatch"):
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)

    def test_product_key_mismatch_fails_closed(self):
        payload = json.loads(self.baseline.read_text(encoding="utf-8"))
        payload["products"] = [row for row in payload["products"] if row["product_key"] != "construction.preview"]
        with tempfile.TemporaryDirectory() as temp:
            baseline, checksum = self._write_contract(Path(temp), payload)
            with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "LOCKED_MENU_BASELINE_PRODUCT_MISMATCH"):
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)

    def test_duplicate_stable_identity_fails_normalization(self):
        payload = json.loads(self.baseline.read_text(encoding="utf-8"))
        product = payload["products"][0]
        product["menu_groups"][0]["menus"].append(copy.deepcopy(product["menu_groups"][0]["menus"][0]))
        with tempfile.TemporaryDirectory() as temp:
            baseline, checksum = self._write_contract(Path(temp), payload)
            with self.assertRaisesRegex(
                CONTRACT.LockedMenuPolicyContractError,
                "LOCKED_MENU_BASELINE_NORMALIZATION_MISMATCH",
            ):
                CONTRACT.load_locked_menu_policy_contract(baseline, checksum)

    def test_policy_comparison_uses_stable_identity_not_database_ids(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        groups = copy.deepcopy(contract["products"]["construction.standard"]["menu_groups"])
        for index, menu in enumerate((menu for group in groups for menu in group["menus"]), start=10000):
            menu["menu_id"] = index
            menu["action_id"] = index + 10000
        result = CONTRACT.assert_policy_matches_locked_contract(contract, "construction.standard", groups)
        self.assertEqual(result["menu_count"], self._declared_menu_count(contract))
        self.assertTrue(result["exact_match"])

    def test_full_baseline_rejects_every_out_of_band_addition(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        groups = copy.deepcopy(contract["products"]["construction.standard"]["menu_groups"])
        groups[0]["menus"].append(
            {
                "label": "未授权入口",
                "menu_xmlid": "smart_construction_core.menu_sc_unauthorized",
                "enabled": True,
                "release_state": "released",
            }
        )
        with self.assertRaisesRegex(
            CONTRACT.LockedMenuPolicyContractError, "LOCKED_MENU_POLICY_SYNCHRONIZATION_MISMATCH"
        ):
            CONTRACT.assert_policy_matches_locked_contract(contract, "construction.standard", groups)

    def test_snapshot_must_exactly_preserve_the_full_locked_baseline(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        rows = CONTRACT.baseline_rows(contract, "construction.standard")
        pages = [
            {"label": label, "menu_xmlid": menu_xmlid, "enabled": True, "release_state": "released"}
            for _group, label, menu_xmlid in rows
        ]
        self.assertEqual(
            CONTRACT.assert_snapshot_matches_locked_contract(contract, "construction.standard", pages)["menu_count"],
            self._declared_menu_count(contract),
        )
        pages.pop()
        with self.assertRaisesRegex(CONTRACT.LockedMenuPolicyContractError, "LOCKED_MENU_SNAPSHOT_MISMATCH"):
            CONTRACT.assert_snapshot_matches_locked_contract(contract, "construction.standard", pages)

    def test_standard_and_preview_contracts_are_independent_objects(self):
        contract = CONTRACT.load_locked_menu_policy_contract(self.baseline, self.checksum)
        standard = contract["products"]["construction.standard"]
        preview = contract["products"]["construction.preview"]
        self.assertIsNot(standard, preview)
        declared = self._declared_menu_count(contract)
        self.assertEqual(len(CONTRACT.baseline_rows(contract, "construction.standard")), declared)
        self.assertEqual(len(CONTRACT.baseline_rows(contract, "construction.preview")), declared)
        self.assertNotEqual(standard["product_key"], preview["product_key"])


# 过渡台账：契约尚未声明 scene 身份、而由代码常量承载的入口身份。
# 只允许随契约收敛而删除；新增即失败（新增一条 = 又出现一个声明点）。
TRANSITIONAL_UNDECLARED_SCENE_MENU_KEYS = ()

# 过渡台账：契约当前声明的入口身份数量。只允许单调递增。
TRANSITIONAL_DECLARED_SCENE_ENTRY_COUNT = 1


class SceneEntryIdentityContractTests(unittest.TestCase):
    """Lock navigation_dual_track_contract_v1.md 2.7 / 2.8.

    入口身份必须由契约声明；代码常量只能镜像契约，不能自成事实源。
    断言声明消费与契约内部一致性，不以文本出现作为正确性证明。
    """

    def setUp(self):
        self.baseline = ROOT / "scripts/verify/baselines/formal_business_product_menu_policy_v1.json"
        self.payload = json.loads(self.baseline.read_text(encoding="utf-8"))

    def _menus(self):
        for product in self.payload["products"]:
            for group in product.get("menu_groups") or []:
                for menu in group.get("menus") or []:
                    yield product["product_key"], menu

    def _declared_scene_entries(self):
        return [
            (product_key, menu)
            for product_key, menu in self._menus()
            if menu.get("entry_target_policy") == "scene_entry"
        ]

    def test_scene_declaration_fields_are_mutually_consistent(self):
        """契约内 scene 身份声明必须三处一致，不能只声明一半。"""
        for _product_key, menu in self._menus():
            with self.subTest(menu=menu.get("menu_xmlid")):
                declared = menu.get("entry_target_policy") == "scene_entry"
                self.assertEqual(declared, menu.get("disposition_policy") == "scene_entry")
                if declared:
                    self.assertTrue(str(menu.get("target_scene_key") or "").strip())

    def test_declared_scene_route_consumes_the_declared_identity(self):
        """路由必须是契约声明的 scene 身份的投影，而不是另算一套。"""
        declared = self._declared_scene_entries()
        self.assertGreaterEqual(
            len({str(_menu["target_scene_key"]).strip() for _pk, _menu in declared}),
            TRANSITIONAL_DECLARED_SCENE_ENTRY_COUNT,
            "contract scene declaration must be a monotone ratchet; "
            "when a declaration lands, raise TRANSITIONAL_DECLARED_SCENE_ENTRY_COUNT",
        )
        seen = set()
        for _product_key, menu in declared:
            scene_key = str(menu["target_scene_key"]).strip()
            seen.add(scene_key)
            with self.subTest(menu=menu.get("menu_xmlid")):
                self.assertNotIn(
                    "route",
                    menu,
                    "route must be derived from the declared scene identity",
                )
                self.assertEqual(NAVIGATION_TARGET.scene_route(scene_key), f"/s/{scene_key}")
                self.assertEqual(str(menu.get("scene_key") or "").strip(), scene_key)
        if declared:
            self.assertTrue(seen)

    def test_declared_scene_entries_keep_the_native_authorization_base(self):
        """R-A3: scene 不新开授权通道，授权仍由原生 model ACL + record rule 收口。"""
        for _product_key, menu in self._declared_scene_entries():
            with self.subTest(menu=menu.get("menu_xmlid")):
                self.assertEqual(menu.get("locked_data_policy"), "odoo_model_acl_and_record_rules")
                scene_key = str(menu.get("target_scene_key") or "").strip()
                self.assertNotEqual(scene_key, "")
                self.assertEqual(
                    NAVIGATION_TARGET.derive_entry_route(scene_key=scene_key),
                    f"/s/{scene_key}",
                    "a declared scene entry must route through the scene channel",
                )

    def test_runtime_normalization_consumes_the_declared_scene_identity(self):
        """运行态策略同步必须按契约接受无动作的场景入口，普通菜单不得放行。"""
        declared = {
            str(menu.get("menu_xmlid") or "").strip(): str(menu.get("target_scene_key") or "").strip()
            for _product_key, menu in self._declared_scene_entries()
        }
        self.assertTrue(declared, "the contract must declare at least one scene entry")
        for _product_key, menu in self._menus():
            menu_xmlid = str(menu.get("menu_xmlid") or "").strip()
            with self.subTest(menu=menu_xmlid):
                self.assertEqual(CONTRACT.declared_scene_entry_key(menu), declared.get(menu_xmlid, ""))
        # A row is only a scene entry through its contract declaration. A menu
        # that merely lacks an action, or declares the policy without a scene
        # key, must never take the action-less branch.
        self.assertEqual(CONTRACT.declared_scene_entry_key({"menu_xmlid": "x.y"}), "")
        self.assertEqual(CONTRACT.declared_scene_entry_key({"action_xmlid": "x.y"}), "")
        self.assertEqual(CONTRACT.declared_scene_entry_key({"entry_target_policy": "scene_entry"}), "")
        self.assertEqual(CONTRACT.declared_scene_entry_key({"disposition_policy": "scene_entry"}), "")

    def test_code_scene_map_mirrors_the_released_contract(self):
        """代码常量只能镜像契约；不得承载契约未声明的入口身份。"""
        declared = {
            menu.get("menu_xmlid"): str(menu.get("target_scene_key") or "").strip()
            for _product_key, menu in self._menus()
        }
        policy = _load_policy_maps_module()
        code_map = dict(policy.NAV_MENU_SCENE_MAP)
        undeclared = []
        for menu_xmlid, scene_key in code_map.items():
            contract_scene = declared.get(menu_xmlid)
            if contract_scene:
                self.assertEqual(
                    scene_key,
                    contract_scene,
                    f"{menu_xmlid} scene identity drifted from the released contract",
                )
                continue
            undeclared.append(menu_xmlid)
        self.assertEqual(
            sorted(undeclared),
            sorted(TRANSITIONAL_UNDECLARED_SCENE_MENU_KEYS),
            "code scene constants may only shrink as the contract converges; "
            "retire an entry by declaring it in the contract, never by adding a new code constant",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
