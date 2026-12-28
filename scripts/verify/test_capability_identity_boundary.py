from __future__ import annotations

import ast
import importlib.util
import sys
import types
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[2]


def _load_product_menu_source():
    path = ROOT / "addons/smart_construction_core/services/product_menu_source.py"
    spec = importlib.util.spec_from_file_location("be_u03_product_menu_source", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _tokens(relative_path: str, *expected: str) -> None:
    text = (ROOT / relative_path).read_text(encoding="utf-8")
    for token in expected:
        if token not in text:
            raise AssertionError(f"{relative_path}: missing token: {token}")


class CapabilityIdentityBoundaryTest(unittest.TestCase):
    def _published_role_catalog(self):
        source = _load_product_menu_source()
        _, publication = source.project(source.load_source())
        return publication["role_catalog"]

    def _assert_complete_fallback_bindings(self, catalog):
        roles = catalog["default_roles"]
        role_codes = [row["role_code"] for row in roles]
        self.assertEqual(len(role_codes), len(set(role_codes)), "duplicate role identity")
        bound = {
            row["role_code"]: row["capability_group_xmlids"]
            for row in roles if "capability_group_xmlids" in row
        }
        order = catalog["capability_fallback_order"]
        self.assertEqual(len(order), len(set(order)), "duplicate fallback order")
        self.assertEqual(set(order), set(bound), "fallback order and capability bindings differ")

        module = ROOT / "addons/smart_construction_core"
        manifest = ast.literal_eval((module / "__manifest__.py").read_text(encoding="utf-8"))
        native_groups = {
            "smart_construction_core." + node.get("id")
            for name in manifest["data"] if name.startswith("security/") and name.endswith(".xml")
            for node in ElementTree.parse(module / name).iterfind(".//record[@model='res.groups']")
            if node.get("id") and node.find("./field[@name='name']") is not None
        }
        group_owners = {}
        for role, groups in bound.items():
            self.assertTrue(groups, (role, "empty capability bindings"))
            self.assertEqual(len(groups), len(set(groups)), (role, "duplicate group binding"))
            self.assertFalse(set(groups) - native_groups, (role, "undeclared native group", groups))
            for group in groups:
                # Each declared fallback group has one identity. Effective group
                # inheritance can still legitimately match multiple identities.
                self.assertNotIn(group, group_owners, (
                    "shared fallback group", group, group_owners.get(group), role,
                ))
                group_owners[group] = role

    def _assert_purchase_operator_binding(self, catalog):
        role = next(row for row in catalog["default_roles"] if row["role_code"] == "purchase_user")
        self.assertEqual(
            role["capability_group_xmlids"],
            ["smart_construction_core.group_sc_cap_purchase_user"],
            "purchase operator capability binding",
        )
        self.assertNotIn("purchase_user", catalog["capability_role_codes"])

    def test_purchase_operator_capability_participates_in_published_role_resolution(self):
        self._assert_purchase_operator_binding(self._published_role_catalog())

    def test_existing_group_cannot_be_assigned_to_the_wrong_identity(self):
        catalog = self._published_role_catalog()
        for group, shared in (
            ("smart_construction_core.group_sc_cap_finance_user", True),
            ("smart_construction_core.group_sc_cap_contract_read", False),
        ):
            with self.subTest(group=group):
                broken = deepcopy(catalog)
                purchase = next(row for row in broken["default_roles"] if row["role_code"] == "purchase_user")
                purchase["capability_group_xmlids"].append(group)
                if shared:
                    with self.assertRaisesRegex(AssertionError, "shared fallback group"):
                        self._assert_complete_fallback_bindings(broken)
                else:
                    self._assert_complete_fallback_bindings(broken)
                with self.assertRaisesRegex(AssertionError, "purchase operator capability binding"):
                    self._assert_purchase_operator_binding(broken)

    def test_published_role_catalog_has_complete_fallback_bindings(self):
        self._assert_complete_fallback_bindings(self._published_role_catalog())

    def test_fallback_guard_rejects_missing_duplicate_or_stale_declarations(self):
        catalog = self._published_role_catalog()
        current = catalog["capability_fallback_order"][0]
        for defect, message in (
            ("omitted", "fallback order and capability bindings differ"),
            ("duplicate_order", "duplicate fallback order"),
            ("unknown_role", "fallback order and capability bindings differ"),
            ("duplicate_identity", "duplicate role identity"),
            ("unknown_group", "undeclared native group"),
        ):
            with self.subTest(defect=defect):
                broken = deepcopy(catalog)
                row = next(row for row in broken["default_roles"] if row["role_code"] == current)
                if defect == "omitted":
                    broken["capability_fallback_order"].remove(current)
                elif defect == "duplicate_order":
                    broken["capability_fallback_order"].append(current)
                elif defect == "unknown_role":
                    broken["capability_fallback_order"].append("missing_role")
                elif defect == "duplicate_identity":
                    broken["default_roles"].append(deepcopy(row))
                else:
                    row["capability_group_xmlids"] = ["smart_construction_core.group_missing"]
                with self.assertRaisesRegex(AssertionError, message):
                    self._assert_complete_fallback_bindings(broken)

    def test_real_resolver_keeps_explicit_identity_and_declared_capability_priority(self):
        catalog = self._published_role_catalog()
        _ensure_capability_service_packages()
        root = sys.modules["odoo.addons.smart_core"].__path__[0]
        for package in ("identity", "utils"):
            module_name = f"odoo.addons.smart_core.{package}"
            module = sys.modules.get(module_name) or types.ModuleType(module_name)
            module.__path__ = [str(Path(root) / package)]
            sys.modules[module_name] = module
        role_contract = _load_real_module(
            "pub_role_contract", "addons/smart_construction_core/services/locked_menu_policy_contract.py",
        )
        resolver_module = _load_real_module(
            "pub_identity_resolver", "addons/smart_core/identity/identity_resolver.py",
        )
        resolution = role_contract.role_catalog_resolution({"payload": {"role_catalog": catalog}})
        profile = {
            "role_precedence": resolution["precedence"],
            "role_groups_explicit": resolution["bindings"],
            "role_groups_capability_fallback": resolution["capability_groups"],
            "capability_fallback_order": resolution["capability_fallback_order"],
            "capability_role_codes": resolution["capability_role_codes"],
            "synthetic_role_codes": resolution["synthetic_role_codes"],
            "role_meta": resolution["metadata"],
        }
        with patch.object(resolver_module.IdentityResolver, "_load_extension_identity_profile", return_value=profile):
            resolver = resolver_module.IdentityResolver()
        for role, groups in resolution["capability_groups"].items():
            for group in groups:
                with self.subTest(role=role, group=group):
                    roles, evidence = resolver.resolve_role_codes_with_evidence({group})
                    self.assertIn(role, roles)
                    self.assertEqual(evidence["source"], "capability_fallback")
                    self.assertEqual(evidence["matched_groups_by_role"][role], [group])

        fallback_groups = {
            group for groups in resolution["capability_groups"].values() for group in groups
        }
        roles, evidence = resolver.resolve_role_codes_with_evidence(fallback_groups)
        self.assertEqual(evidence["surface_roles"], catalog["capability_fallback_order"])
        self.assertEqual(roles[0], catalog["capability_fallback_order"][0])

        purchase = "smart_construction_core.group_sc_cap_purchase_user"
        project = "smart_construction_core.group_sc_cap_project_read"
        self.assertEqual(resolver.resolve_role_codes_with_evidence({purchase})[0], ["purchase_user"])
        self.assertEqual(
            resolver.resolve_role_codes_with_evidence({purchase, project})[0],
            ["project_member", "purchase_user"],
        )
        explicit = "smart_construction_core.group_sc_role_purchase_user"
        roles, evidence = resolver.resolve_role_codes_with_evidence({explicit, project, purchase})
        self.assertEqual(roles, ["purchase_user"])
        self.assertEqual(evidence["source"], "explicit")
        read_only = "smart_construction_core.group_sc_cap_purchase_read"
        self.assertEqual(resolver.resolve_role_codes_with_evidence({read_only})[0], [resolver.terminal_role_code])

        granted = "fixture.active_assignment_menu"
        blocked = "fixture.denied_menu"
        with patch.object(resolver_module.IdentityResolver, "_load_extension_identity_profile", return_value={
            **profile,
            "role_surface_map": {"cost": {"denied_menu_xmlids": [blocked]}},
            "principal_primary_menu_xmlids": [granted, blocked, granted],
        }):
            qualified = resolver_module.IdentityResolver()
        cost_groups = set(resolution["bindings"]["cost"])
        surface = qualified.build_role_surface(cost_groups, [], set())
        self.assertEqual(surface["role_codes"], resolver.resolve_role_codes_with_evidence(cost_groups)[0])
        self.assertEqual(surface["primary_menu_xmlids"], [granted])
        self.assertEqual(surface["denied_menu_xmlids"], [blocked])

    def test_unclassified_and_legacy_alias_rows_fail_closed(self):
        rows = _load_capability_rows()
        alias = rows.normalize_capability_row({"key": "construction.menu.example"})
        catalog_alias = rows.normalize_capability_row({"key": "catalog.menu.example"})
        unknown = rows.normalize_capability_row({"key": "legacy.unknown.key"})
        self.assertEqual(alias["identity_kind"], "entry_compatibility_alias")
        self.assertFalse(alias["business_capability"])
        self.assertEqual(catalog_alias["identity_kind"], "entry_compatibility_alias")
        self.assertFalse(catalog_alias["business_capability"])
        self.assertEqual(unknown["identity_kind"], "unclassified_capability")
        self.assertFalse(unknown["business_capability"])

    def test_delivery_projection_does_not_promote_runtime_presence_to_capability(self):
        service_module = _load_capability_service()
        service = service_module.CapabilityService()
        entries = service.build_entries(
            policy={"capabilities": [
                {"capability_key": "construction.menu.example"},
                {"capability_key": "legacy.unknown.key"},
            ]},
            capabilities=[
                {"key": "construction.menu.example"},
                {"key": "legacy.unknown.key"},
            ],
        )
        by_key = {row["key"]: row for row in entries}
        self.assertEqual(
            by_key["construction.menu.example"]["capability_identity"]["identity_kind"],
            "entry_compatibility_alias",
        )
        self.assertFalse(
            by_key["construction.menu.example"]["capability_identity"]["business_capability"]
        )
        self.assertEqual(
            by_key["legacy.unknown.key"]["capability_identity"]["identity_kind"],
            "unclassified_capability",
        )
        self.assertFalse(
            by_key["legacy.unknown.key"]["capability_identity"]["business_capability"]
        )

    def test_menu_row_remains_entry_alias_identity(self):
        source = _load_product_menu_source()
        center = source.center_for_primary_key("contract")
        row = source._menu_row(
            center,
            "日常合同",
            "smart_construction_core.menu_sc_p1_daily_contract",
            "smart_construction_core.action_sc_general_contract",
            "sc.general.contract",
            ("合同", "日常合同"),
            maturity="released",
        )
        self.assertEqual(row["identity_kind"], "entry_compatibility_alias")
        self.assertFalse(row["business_capability"])
        self.assertEqual(row["qualification_authority"], "published_product_release")
        self.assertEqual(row["provider_authority"], "native_menu_action_entry")
        self.assertEqual(row["center_key"], "construction.center.contract")
        self.assertEqual(row["group_key"], "construction.center.contract")

    def test_scene_entry_remains_entry_alias_identity(self):
        source = _load_product_menu_source()
        center = source.center_for_primary_key("project")
        row = source._scene_entry_row(
            center,
            "项目驾驶舱",
            "smart_construction_core.menu_project_dashboard",
            "project.execution",
            ("项目", "驾驶舱"),
            maturity="released",
        )
        self.assertEqual(row["identity_kind"], "entry_compatibility_alias")
        self.assertFalse(row["business_capability"])
        self.assertEqual(row["provider_authority"], "scene_entry_target")
        self.assertEqual(row["center_key"], "construction.center.project")

    def test_menu_capability_projection_preserves_alias_contract(self):
        source = _load_product_menu_source()
        center = source.center_for_primary_key("contract")
        row = source._menu_row(
            center,
            "日常合同",
            "smart_construction_core.menu_sc_p1_daily_contract",
            "smart_construction_core.action_sc_general_contract",
            "sc.general.contract",
            ("合同", "日常合同"),
            maturity="released",
        )
        capability = source._capability_from_menu(row)
        self.assertEqual(
            capability["capability_key"],
            "construction.menu.smart_construction_core_menu_sc_p1_daily_contract",
        )
        self.assertEqual(capability["identity_kind"], "entry_compatibility_alias")
        self.assertFalse(capability["business_capability"])
        self.assertNotIn("default_payload", capability)

    def test_admission_updates_only_the_selected_entry(self):
        admission = _load_real_module(
            "smart_construction_core.services.product_capability_admission",
            "addons/smart_construction_core/services/product_capability_admission.py",
        )
        existing = [
            {
                "menu_xmlid": "workspace.home",
                "capability_key": "workspace.home",
                "provider_authority": "scene_entry_target",
                "capability_maturity": "RELEASED_FOUNDATION",
                "entry_intent_label": "首页",
                "product_domain_label": "工作台",
                "group_key": "workspace.home.workbench",
                "release_state": "released",
            },
            {
                "menu_xmlid": "other.menu",
                "capability_key": "construction.menu.other_menu",
                "identity_kind": "entry_compatibility_alias",
                "provider_authority": "scene_entry_target",
                "capability_maturity": "RELEASED_FOUNDATION",
                "group_key": "construction.center.project",
                "release_state": "released",
            },
            {
                "menu_xmlid": "other.menu",
                "capability_key": "finance.payment_request.list",
                "identity_kind": "business_capability",
                "provider_authority": "business_capability_registry",
                "group_key": "construction.center.finance",
                "release_state": "released",
            },
        ]
        merged = admission.merge_admission_capability(
            existing,
            {
                "menu_xmlid": "other.menu",
                "capability_key": "construction.menu.other_menu",
                "identity_kind": "entry_compatibility_alias",
                "provider_authority": "native_menu_action_entry",
                "group_key": "construction.center.contract",
                "group_label": "合同中心",
                "group_sequence": 30,
                "enabled": True,
                "release_state": "preview",
                "access_level": "public",
            },
            menu_xmlid="other.menu",
        )
        self.assertEqual(merged[0], existing[0])
        self.assertEqual(
            merged[1]["provider_authority"],
            "scene_entry_target",
        )
        self.assertEqual(
            merged[1]["capability_maturity"],
            "RELEASED_FOUNDATION",
        )
        self.assertEqual(merged[1]["group_key"], "construction.center.contract")
        self.assertEqual(merged[1]["release_state"], "preview")
        self.assertEqual(
            merged[2]["capability_key"],
            "finance.payment_request.list",
        )
        self.assertEqual(
            merged[2]["provider_authority"],
            "business_capability_registry",
        )

    def test_repeated_admission_preserves_maintained_menu_fields(self):
        admission = _load_real_module(
            "smart_construction_core.services.product_capability_admission",
            "addons/smart_construction_core/services/product_capability_admission.py",
        )
        merged = admission.merge_admitted_menu_entry(
            {
                "menu_xmlid": "payment.menu.request",
                "menu_id": 10,
                "action_id": 20,
                "label": "Maintained payment label",
                "sequence": 0,
                "access_level": "role_restricted",
                "entry_intent": "finance",
                "allowed_role_codes": ["finance_manager"],
                "release_state": "released",
            },
            {
                "menu_xmlid": "payment.menu.request",
                "menu_id": 10,
                "action_id": 20,
                "action_xmlid": "payment.action_request",
                "res_model": "payment.request",
                "model": "payment.request",
                "label": "Native label",
                "sequence": 1,
                "access_level": "public",
                "source_kind": "native_menu",
                "entry_target_policy": "native_action",
                "enabled": True,
                "release_state": "preview",
            },
        )
        self.assertEqual(merged["label"], "Maintained payment label")
        self.assertEqual(merged["sequence"], 0)
        self.assertEqual(merged["access_level"], "role_restricted")
        self.assertEqual(merged["entry_intent"], "finance")
        self.assertEqual(merged["allowed_role_codes"], ["finance_manager"])
        self.assertEqual(merged["release_state"], "preview")

    def test_business_registry_and_delivery_projection_declare_identity(self):
        _tokens(
            "addons/smart_construction_core/services/capability_registry.py",
            '"identity_kind": "business_capability"',
            '"business_capability": True',
            '"definition_authority": "smart_construction_core.services.capability_registry"',
            '"qualification_authority": "product_catalog_and_effective_release"',
            "ENTRY_ALIAS_NOT_BUSINESS_CAPABILITY",
        )
        _tokens(
            "addons/smart_core/delivery/capability_service.py",
            '"capability_identity"',
            '"identity_kind": identity_kind',
            '"business_capability": business_capability',
        )
        _tokens(
            "addons/smart_core/delivery/product_policy_catalog_sync_service.py",
            '"identity_kind": "entry_compatibility_alias"',
            '"business_capability": False',
        )
        _tokens(
            "addons/smart_construction_core/models/support/product_policy_sync.py",
            '"identity_kind": "entry_compatibility_alias"',
            '"business_capability": False',
        )

def _load_capability_rows():
    return _load_real_module(
        "smart_construction_core_capability_rows_test",
        "addons/smart_construction_core/core_extension_capability_rows.py",
    )


def _load_capability_service():
    _ensure_capability_service_packages()
    _load_real_module(
        "odoo.addons.smart_core.core.source_authority",
        "addons/smart_core/core/source_authority.py",
    )
    _load_real_module(
        "odoo.addons.smart_core.core.delivery_capability_entry_defaults",
        "addons/smart_core/core/delivery_capability_entry_defaults.py",
    )
    return _load_real_module(
        "odoo.addons.smart_core.delivery.capability_service",
        "addons/smart_core/delivery/capability_service.py",
    )


def _load_real_module(name: str, relative_path: str):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _ensure_capability_service_packages():
    for name, path in (
        ("odoo", ROOT / "addons/smart_core"),
        ("odoo.addons", ROOT / "addons"),
        ("odoo.addons.smart_core", ROOT / "addons/smart_core"),
        ("odoo.addons.smart_core.core", ROOT / "addons/smart_core/core"),
        ("odoo.addons.smart_core.delivery", ROOT / "addons/smart_core/delivery"),
    ):
        module = sys.modules.get(name) or types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module


if __name__ == "__main__":
    unittest.main()
