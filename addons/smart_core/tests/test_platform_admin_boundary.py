# -*- coding: utf-8 -*-
import importlib.util
import csv
import types
import unittest
from unittest.mock import patch
from pathlib import Path
import xml.etree.ElementTree as ET


def _load_module():
    root = Path(__file__).resolve().parents[1]
    module_name = "platform_admin_boundary_under_test"
    spec = importlib.util.spec_from_file_location(module_name, root / "security" / "platform_admin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_construction_policy():
    addons_dir = Path(__file__).resolve().parents[2]
    module_name = "construction_policy_map_under_test"
    spec = importlib.util.spec_from_file_location(
        module_name,
        addons_dir / "smart_construction_core" / "core_extension_policy_maps.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _FakeConfig:
    def __init__(self, params=None):
        self._params = dict(params or {})

    def sudo(self):
        return self

    def get_param(self, key, default=None):
        return self._params.get(key, default)


class _FakeEnv(dict):
    def __init__(self, dbname, params=None):
        self.cr = types.SimpleNamespace(dbname=dbname)
        super().__init__({"ir.config_parameter": _FakeConfig(params)})


class _FakeUser:
    def __init__(self, groups, env=None):
        self.id = 19
        self._groups = set(groups)
        self.env = env if env is not None else _FakeEnv("sc_platform_control")

    def has_group(self, xmlid):
        return xmlid in self._groups


class TestPlatformAdminBoundary(unittest.TestCase):
    def test_platform_system_and_operations_require_independent_assignments(self):
        module = self.module
        duty = module.AdminDuty
        user = _FakeUser({module.PLATFORM_ADMIN_GROUP, module.SYSTEM_ADMIN_GROUP})
        namespace = types.SimpleNamespace(
            namespace_id="ns_platform", database_name="sc_platform_control", audience="platform-admin"
        )
        for expected in (
            (),
            (duty.PLATFORM_SYSTEM,),
            (duty.PLATFORM_OPERATIONS,),
            (duty.PLATFORM_SYSTEM, duty.PLATFORM_OPERATIONS),
        ):
            with self.subTest(expected=expected):
                assignments = module.PlatformAdminAssignments(
                    namespace.namespace_id, user.id, frozenset(expected)
                )
                self.assertEqual(
                    module.resolve_admin_duties(user, namespace, platform_assignments=assignments),
                    frozenset(expected),
                )
        self.assertEqual(module.resolve_admin_duties(user, namespace), frozenset())

    def test_platform_assignments_are_bound_to_principal_and_authoritative_instance(self):
        module = self.module
        user = _FakeUser({module.PLATFORM_ADMIN_GROUP})
        duty = frozenset({module.AdminDuty.PLATFORM_SYSTEM})
        namespace = types.SimpleNamespace(
            namespace_id="ns_platform", database_name="sc_platform_control", audience="platform-admin"
        )
        for principal in (("ns_other", user.id), (namespace.namespace_id, user.id + 1)):
            assignments = module.PlatformAdminAssignments(*principal, duty)
            with self.subTest(principal=principal):
                self.assertFalse(
                    module.resolve_admin_duties(user, namespace, platform_assignments=assignments)
                )

        assignments = module.PlatformAdminAssignments(namespace.namespace_id, user.id, duty)
        for dbname, audience in (
            ("sc_other", "platform-admin"),
            ("sc_platform_control", "tenant"),
            ("sc_platform_control", "unknown"),
        ):
            foreign_namespace = types.SimpleNamespace(
                namespace_id=namespace.namespace_id, database_name=dbname, audience=audience
            )
            with self.subTest(dbname=dbname, audience=audience):
                self.assertFalse(
                    module.resolve_admin_duties(
                        user, foreign_namespace, platform_assignments=assignments
                    )
                )
        foreign_namespace.database_name = "sc_other"
        foreign_namespace.audience = "platform-admin"
        tenant_user = _FakeUser({module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_other"))
        self.assertFalse(
            module.resolve_admin_duties(
                tenant_user, foreign_namespace, platform_assignments=assignments
            )
        )

    def test_tenant_configuration_duty_stays_in_the_users_tenant(self):
        module = self.module
        user = _FakeUser({module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_demo"))
        namespace = types.SimpleNamespace(
            namespace_id="ns_demo", database_name="sc_demo", audience="tenant"
        )
        self.assertEqual(
            module.resolve_admin_duties(user, namespace),
            {module.AdminDuty.TENANT_CONFIGURATION},
        )
        ordinary_user = _FakeUser((), env=user.env)
        self.assertFalse(module.resolve_admin_duties(ordinary_user, namespace))
        namespace.database_name = "sc_other"
        self.assertFalse(module.resolve_admin_duties(user, namespace))

    def test_recovery_is_bound_to_an_independently_approved_operation(self):
        module = self.module
        namespace = types.SimpleNamespace(
            namespace_id="ns_demo", database_name="sc_demo", audience="tenant"
        )
        user = _FakeUser({module.SYSTEM_ADMIN_GROUP}, env=_FakeEnv("sc_demo"))
        self.assertTrue(module.user_is_odoo_system_admin(user))
        self.assertFalse(module.resolve_admin_duties(user, namespace, operation="inspect"))
        approval = module.ApprovedTechnicalRecovery(namespace.namespace_id, user.id, "inspect")
        self.assertEqual(
            module.resolve_admin_duties(user, namespace, recovery=approval, operation="inspect"),
            {module.AdminDuty.TECHNICAL_RECOVERY},
        )
        tenant_admin = _FakeUser({module.PLATFORM_ADMIN_GROUP}, env=user.env)
        self.assertEqual(
            module.resolve_admin_duties(
                tenant_admin, namespace, recovery=approval, operation="inspect"
            ),
            {module.AdminDuty.TENANT_CONFIGURATION, module.AdminDuty.TECHNICAL_RECOVERY},
        )
        self.assertFalse(module.has_customer_business_data_scope(user))
        for wrong_approval in (
            module.ApprovedTechnicalRecovery("ns_other", user.id, "inspect"),
            module.ApprovedTechnicalRecovery(namespace.namespace_id, user.id + 1, "inspect"),
            module.ApprovedTechnicalRecovery(namespace.namespace_id, user.id, "recover"),
        ):
            with self.subTest(approval=wrong_approval):
                self.assertFalse(
                    module.resolve_admin_duties(
                        user, namespace, recovery=wrong_approval, operation="inspect"
                    )
                )
        self.assertFalse(module.resolve_admin_duties(user, namespace, recovery=approval))

    def test_internal_identity_resolution_uses_the_users_environment(self):
        module = _load_module()
        env = _FakeEnv("sc_platform_control")
        user = _FakeUser([module.PLATFORM_ADMIN_GROUP], env=env)
        with patch.object(module, "_current_identity_audience", return_value="platform-admin") as resolve:
            self.assertTrue(module.platform_control_scope(user)["is_platform_control_admin"])
            resolve.assert_called_once_with(env)
        with patch.object(module, "_current_identity_audience", return_value="tenant"):
            self.assertFalse(module.platform_control_scope(user)["is_platform_control_admin"])
        with patch.object(module, "_current_identity_audience") as resolve:
            self.assertFalse(module.platform_control_scope(user, identity_audience="tenant")["is_platform_control_admin"])
            resolve.assert_not_called()

    def setUp(self):
        self.module = _load_module()

    def test_platform_admin_default_excludes_system_admin_group(self):
        user = _FakeUser({self.module.SYSTEM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control"))

        self.assertFalse(self.module.user_is_platform_admin(user, identity_audience="platform-admin"))
        self.assertTrue(
            self.module.user_is_platform_admin(
                user, include_system=True, identity_audience="platform-admin"
            )
        )
        self.assertFalse(self.module.can_discover_platform_capabilities(user))
        self.assertFalse(self.module.can_manage_system_configuration(user))
        self.assertTrue(self.module.user_is_break_glass_technical_admin(user))
        self.assertFalse(self.module.has_customer_business_data_scope(user))

    def test_smart_core_admin_discovers_capabilities_without_business_data_scope(self):
        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control"))

        self.assertTrue(self.module.user_is_platform_admin(user, identity_audience="platform-admin"))
        self.assertTrue(self.module.can_discover_platform_capabilities(user))
        self.assertTrue(self.module.can_manage_system_configuration(user))
        self.assertFalse(self.module.has_customer_business_data_scope(user))

    def test_platform_admin_module_has_no_industry_group_reference(self):
        source = (Path(__file__).resolve().parents[1] / "security" / "platform_admin.py").read_text(encoding="utf-8")
        self.assertNotIn("smart_construction_core", source)

    def test_security_admin_identity_is_independent(self):
        user = _FakeUser({self.module.SECURITY_ADMIN_GROUP})

        self.assertTrue(self.module.user_is_security_admin(user))
        self.assertFalse(self.module.user_is_platform_admin(user))
        self.assertFalse(self.module.user_is_break_glass_technical_admin(user))
        self.assertFalse(self.module.can_discover_platform_capabilities(user))

    def test_platform_admin_group_xmlids_are_strict_by_default(self):
        self.assertEqual(self.module.platform_admin_group_xmlids(), [self.module.PLATFORM_ADMIN_GROUP])

    def test_tenant_config_admin_excludes_platform_control_instance(self):
        """The two responsibilities are mutually exclusive (PLATFORM-ADMIN-DUTY)."""

        demo_admin = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_demo"))
        platform_admin = _FakeUser(
            {self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control")
        )

        self.assertTrue(self.module.user_is_tenant_config_admin(demo_admin))
        self.assertFalse(self.module.user_is_tenant_config_admin(platform_admin))
        self.assertFalse(self.module.user_is_platform_control_admin(demo_admin))
        self.assertTrue(
            self.module.user_is_platform_control_admin(
                platform_admin, identity_audience="platform-admin"
            )
        )

    def test_legacy_name_is_an_explicit_platform_control_alias(self):
        demo_admin = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_demo"))
        platform_admin = _FakeUser(
            {self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control")
        )

        # The historical name must never degrade back to "group means platform admin".
        self.assertFalse(self.module.user_is_platform_admin(demo_admin))
        self.assertTrue(
            self.module.user_is_platform_admin(
                platform_admin, identity_audience="platform-admin"
            )
        )
        self.assertEqual(
            self.module.user_is_platform_admin(
                platform_admin, identity_audience="platform-admin"
            ),
            self.module.user_is_platform_control_admin(
                platform_admin, identity_audience="platform-admin"
            ),
        )

    def test_platform_admin_requires_declared_platform_control_database(self):
        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_demo"))

        self.assertFalse(self.module.user_is_platform_admin(user, identity_audience="platform-admin"))
        scope = self.module.platform_admin_scope(user, identity_audience="platform-admin")
        self.assertTrue(scope["group_ok"])
        self.assertFalse(scope["instance_ok"])
        self.assertEqual(scope["database"], "sc_demo")
        self.assertFalse(scope["is_platform_control_admin"])

    def test_platform_admin_without_database_identity_fails_closed(self):
        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv(""))

        self.assertFalse(self.module.user_is_platform_admin(user))
        self.assertFalse(self.module.is_declared_platform_control_database(""))

    def test_platform_admin_scope_on_declared_instance_reports_all_components(self):
        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control"))

        scope = self.module.platform_admin_scope(user, identity_audience="platform-admin")

        self.assertTrue(scope["group_ok"])
        self.assertTrue(scope["instance_ok"])
        self.assertTrue(scope["audience_ok"])
        self.assertEqual(scope["declared_platform_control_db"], "sc_platform_control")
        self.assertTrue(scope["is_platform_control_admin"])

    def test_platform_control_database_declaration_can_be_overridden(self):
        env = _FakeEnv("sc_platform_control_canary", {"sc.platform.control_db": "sc_platform_control_canary"})
        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=env)

        self.assertEqual(
            self.module.declared_platform_control_dbname(env), "sc_platform_control_canary"
        )
        self.assertTrue(
            self.module.user_is_platform_admin(user, identity_audience="platform-admin")
        )

    def test_identity_audience_hook_requires_the_declared_audience(self):
        """Batch C bound the seam: only the declared audience is accepted."""

        user = _FakeUser({self.module.PLATFORM_ADMIN_GROUP}, env=_FakeEnv("sc_platform_control"))

        self.assertEqual(self.module.PLATFORM_ADMIN_IDENTITY_AUDIENCE, "platform-admin")
        self.assertFalse(self.module.user_is_platform_admin(user, identity_audience="platform"))
        self.assertFalse(
            self.module.platform_admin_scope(user, identity_audience="platform")["audience_ok"]
        )
        # An unresolvable audience fails closed instead of assuming one.
        self.assertFalse(self.module.user_is_platform_admin(user))
        self.assertTrue(
            self.module.user_is_platform_admin(user, identity_audience="platform-admin")
        )

    def test_customer_business_models_do_not_grant_admin_identity_groups_acl(self):
        addons_dir = Path(__file__).resolve().parents[2]
        acl_path = addons_dir / "smart_construction_core" / "security" / "ir.model.access.csv"
        customer_models = {
            "model_project_project",
            "model_sc_general_contract",
            "model_payment_request",
        }
        admin_identity_groups = {
            self.module.PLATFORM_ADMIN_GROUP,
            self.module.SYSTEM_ADMIN_GROUP,
        }

        with acl_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))

        forbidden = [
            row
            for row in rows
            if row.get("model_id:id") in customer_models
            and row.get("group_id:id") in admin_identity_groups
        ]
        self.assertEqual(forbidden, [])

    def test_daily_product_admin_policy_excludes_break_glass_group(self):
        policy = _load_construction_policy()
        groups = policy.ROLE_GROUPS_EXPLICIT["system_admin"]
        surface = policy.ROLE_SURFACE_OVERRIDES["system_admin"]

        self.assertIn(self.module.PLATFORM_ADMIN_GROUP, groups)
        self.assertNotIn(self.module.SYSTEM_ADMIN_GROUP, groups)
        self.assertTrue(surface["discover_installed_capabilities"])
        self.assertTrue(surface["system_configuration_visible"])
        self.assertFalse(surface.get("deny_all_navigation", False))

    def test_construction_group_graph_removes_legacy_system_bridge(self):
        addons_dir = Path(__file__).resolve().parents[2]
        path = (
            addons_dir
            / "smart_construction_core"
            / "security"
            / "sc_capability_groups.xml"
        )
        root = ET.parse(path).getroot()
        system_record = next(
            record
            for record in root.iter("record")
            if record.attrib.get("id") == "base.group_system"
        )
        system_eval = next(
            field.attrib.get("eval", "")
            for field in system_record
            if field.attrib.get("name") == "implied_ids"
        )
        task_record = next(
            record
            for record in root.iter("record")
            if record.attrib.get("id") == "group_sc_task_entry_access"
        )
        task_eval = next(
            field.attrib.get("eval", "")
            for field in task_record
            if field.attrib.get("name") == "implied_ids"
        )

        self.assertIn(
            "(3, ref('smart_construction_core.group_sc_task_entry_access'))",
            system_eval,
        )
        self.assertIn(
            "(3, ref('smart_construction_core.group_sc_cap_settlement_read'))",
            system_eval,
        )
        self.assertNotIn("base.group_system", task_eval)
        self.assertNotIn("project.group_project_manager", task_eval)


if __name__ == "__main__":
    unittest.main()
