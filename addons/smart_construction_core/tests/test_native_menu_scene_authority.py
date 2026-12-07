from pathlib import Path
import json

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "role_capability_authority")
class TestNativeMenuSceneAuthority(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project_group = cls.env.ref(
            "smart_construction_core.group_sc_cap_project_read"
        )
        cls.finance_group = cls.env.ref(
            "smart_construction_core.group_sc_cap_finance_read"
        )
        cls.project_user = cls._user(
            "native_menu_project_read", cls.project_group
        )
        cls.finance_user = cls._user(
            "native_menu_finance_read", cls.finance_group
        )
        cls.env["sc.product.policy"].apply_menu_action_group_parity()
        cls.env["sc.product.policy"].apply_scene_menu_action_group_parity()

    @classmethod
    def _user(cls, login, group):
        return cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": login,
            "login": login,
            "email": f"{login}@example.com",
            "groups_id": [(6, 0, [
                cls.env.ref("base.group_user").id,
                group.id,
            ])],
        })

    def _fact_rows(self, user):
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        return MenuFactService(
            user.with_user(user).env
        ).export_authorized_menu_facts().flat

    def _entry_access(self, user, menu_xmlid, action_xmlid):
        from odoo.addons.smart_core.delivery.menu_fact_service import MenuFactService

        return MenuFactService(user.with_user(user).env).entry_access(
            menu_xmlid=menu_xmlid,
            action_xmlid=action_xmlid,
        )

    @staticmethod
    def _matrix_menu_ids(matrix):
        ids = set()

        def visit(section):
            for item in section.get("items") or []:
                if item.get("menu_id"):
                    ids.add(int(item["menu_id"]))
            for child in section.get("sections") or []:
                visit(child)

        for section in matrix.get("sections") or []:
            visit(section)
        return ids

    def test_actionless_scene_groups_come_from_target_action(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_project_management_scene"
        )
        action = self.env.ref(
            "smart_construction_core.action_project_dashboard"
        )
        menu.write({"groups_id": [(6, 0, self.finance_group.ids)]})
        self.env["sc.product.policy"].apply_scene_menu_action_group_parity()
        self.assertEqual(set(menu.groups_id.ids), set(action.sudo().groups_id.ids))

    def test_scene_target_does_not_replace_native_action_menu(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_project_dashboard"
        )
        action = menu.action
        self.assertTrue(action)
        menu.write({"groups_id": [(6, 0, self.finance_group.ids)]})
        before_groups = set(menu.groups_id.ids)
        self.env["sc.product.policy"].apply_scene_menu_action_group_parity()
        self.assertEqual(menu.action, action)
        self.assertEqual(set(menu.groups_id.ids), before_groups)

    def test_shared_actionless_container_keeps_native_visibility(self):
        menu = self.env.ref(
            "smart_construction_core.menu_sc_finance_center"
        )
        self.assertFalse(menu.action)
        before_groups = set(menu.groups_id.ids)
        result = self.env[
            "sc.product.policy"
        ].apply_scene_menu_action_group_parity()
        self.assertGreaterEqual(result["skipped"], 1)
        self.assertEqual(set(menu.groups_id.ids), before_groups)

    def test_quality_and_safety_capabilities_own_native_entries_and_acl(self):
        quality_read = self.env.ref(
            "smart_construction_core.group_sc_cap_quality_read"
        )
        quality_user = self.env.ref(
            "smart_construction_core.group_sc_cap_quality_user"
        )
        safety_read = self.env.ref(
            "smart_construction_core.group_sc_cap_safety_read"
        )
        project_groups = {
            self.env.ref("smart_construction_core.group_sc_cap_project_read").id,
            self.env.ref("smart_construction_core.group_sc_cap_project_user").id,
            self.env.ref("smart_construction_core.group_sc_cap_project_manager").id,
        }

        quality_read_user = self._user("cap_quality_read", quality_read)
        quality_user_user = self._user("cap_quality_user", quality_user)
        safety_read_user = self._user("cap_safety_read", safety_read)

        quality_access = self._entry_access(
            quality_read_user,
            "smart_construction_core.menu_sc_quality_issue",
            "smart_construction_core.action_sc_quality_issue",
        )
        safety_access = self._entry_access(
            safety_read_user,
            "smart_construction_core.menu_sc_safety_issue",
            "smart_construction_core.action_sc_safety_issue",
        )
        self.assertTrue(quality_access["allowed"], quality_access)
        self.assertTrue(safety_access["allowed"], safety_access)

        quality_issue = self.env["sc.quality.issue"].with_user(quality_read_user)
        quality_rectification = self.env["sc.quality.rectification"].with_user(
            quality_user_user
        )
        safety_issue = self.env["sc.safety.issue"].with_user(safety_read_user)
        self.assertTrue(quality_issue.check_access_rights("read", raise_exception=False))
        self.assertFalse(quality_issue.check_access_rights("create", raise_exception=False))
        self.assertTrue(
            quality_rectification.check_access_rights("create", raise_exception=False)
        )
        self.assertTrue(safety_issue.check_access_rights("read", raise_exception=False))
        self.assertFalse(safety_issue.check_access_rights("create", raise_exception=False))

        for action_xmlid in (
            "smart_construction_core.action_sc_quality_issue",
            "smart_construction_core.action_sc_quality_rectification",
            "smart_construction_core.action_sc_quality_recheck",
            "smart_construction_core.action_sc_safety_issue",
            "smart_construction_core.action_sc_safety_rectification",
            "smart_construction_core.action_sc_safety_recheck",
        ):
            action = self.env.ref(action_xmlid)
            self.assertFalse(
                set(action.sudo().groups_id.ids) & project_groups,
                action_xmlid,
            )

    def test_settlement_read_capability_can_enter_and_read_only(self):
        settlement_read = self.env.ref(
            "smart_construction_core.group_sc_cap_settlement_read"
        )
        settlement_user = self.env.ref(
            "smart_construction_core.group_sc_cap_settlement_user"
        )
        reader = self._user("cap_settlement_read", settlement_read)
        operator = self._user("cap_settlement_user", settlement_user)
        for menu_xmlid, action_xmlid in (
            (
                "smart_construction_core.menu_sc_settlement_order",
                "smart_construction_core.action_sc_settlement_order",
            ),
            (
                "smart_construction_core.menu_sc_p1_income_settlement",
                "smart_construction_core.action_sc_settlement_order_income",
            ),
            (
                "smart_construction_core.menu_sc_p1_expense_settlement",
                "smart_construction_core.action_sc_settlement_order_expense",
            ),
        ):
            access = self._entry_access(reader, menu_xmlid, action_xmlid)
            self.assertTrue(access["allowed"], (menu_xmlid, access))

        reader_model = self.env["sc.settlement.order"].with_user(reader)
        operator_model = self.env["sc.settlement.order"].with_user(operator)
        self.assertTrue(reader_model.check_access_rights("read", raise_exception=False))
        self.assertFalse(reader_model.check_access_rights("create", raise_exception=False))
        self.assertTrue(
            operator_model.check_access_rights("create", raise_exception=False)
        )
        self.assertFalse(
            operator_model.check_access_rights("unlink", raise_exception=False)
        )

    def test_scene_target_access_uses_native_action_groups(self):
        project_access = self._entry_access(
            self.project_user,
            "smart_construction_core.menu_sc_project_management_scene",
            "smart_construction_core.action_project_dashboard",
        )
        finance_access = self._entry_access(
            self.finance_user,
            "smart_construction_core.menu_sc_project_management_scene",
            "smart_construction_core.action_project_dashboard",
        )
        self.assertTrue(project_access["allowed"], project_access)
        self.assertEqual(project_access["entry_kind"], "scene")
        self.assertFalse(finance_access["allowed"], finance_access)

    def test_native_menu_matrix_and_portal_agree(self):
        from ..services.capability_matrix_service import CapabilityMatrixService
        from ..services.portal_dashboard_service import PortalDashboardService

        project_rows = self._fact_rows(self.project_user)
        project_menu_ids = {row["menu_id"] for row in project_rows}
        matrix_ids = self._matrix_menu_ids(
            CapabilityMatrixService(
                self.project_user.with_user(self.project_user).env
            ).build_matrix()
        )
        portal_rows = PortalDashboardService(
            self.project_user.with_user(self.project_user).env
        ).build_dashboard()["entries"]
        portal_keys = {row["key"] for row in portal_rows}

        dashboard_menu = self.env.ref(
            "smart_construction_core.menu_sc_project_management_scene"
        )
        project_menu = self.env.ref(
            "smart_construction_core.menu_sc_project_project"
        )
        self.assertIn(dashboard_menu.id, matrix_ids)
        self.assertIn(project_menu.id, project_menu_ids)
        self.assertIn(project_menu.id, matrix_ids)
        self.assertIn("project_work", portal_keys)

        finance_rows = self._fact_rows(self.finance_user)
        finance_matrix_ids = self._matrix_menu_ids(
            CapabilityMatrixService(
                self.finance_user.with_user(self.finance_user).env
            ).build_matrix()
        )
        finance_portal = PortalDashboardService(
            self.finance_user.with_user(self.finance_user).env
        ).build_dashboard()["entries"]
        self.assertNotIn(dashboard_menu.id, {row["menu_id"] for row in finance_rows})
        self.assertNotIn(dashboard_menu.id, finance_matrix_ids)
        self.assertNotIn("project_work", {row["key"] for row in finance_portal})

    def test_missing_scene_target_action_fails_closed(self):
        access = self._entry_access(
            self.project_user,
            "smart_construction_core.menu_sc_project_management_scene",
            "smart_construction_core.missing_scene_target_action",
        )
        self.assertFalse(access["allowed"])
        self.assertEqual(access["reason_code"], "NATIVE_ACTION_MISSING")

    def test_no_parallel_menu_permission_algorithm_remains(self):
        module = Path(__file__).resolve().parents[1]
        scene_model = (
            module / "models/support/scene_orchestration.py"
        ).read_text(encoding="utf-8")
        matrix_service = (
            module / "services/capability_matrix_service.py"
        ).read_text(encoding="utf-8")
        portal_service = (
            module / "services/portal_dashboard_service.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("target_group_ids", scene_model)
        self.assertNotIn("_menu_visible", matrix_service)
        self.assertNotIn("_menu_visible", portal_service)

    def test_all_product_pages_belong_to_declared_business_surfaces(self):
        from ..services import business_capability_catalog

        policy = json.loads((
            Path(__file__).resolve().parents[1]
            / "data/formal_business_product_menu_policy_v1.json"
        ).read_text(encoding="utf-8"))
        surfaces = {
            row["key"]: row
            for row in business_capability_catalog.business_surfaces()
        }
        self.assertEqual(len(surfaces), 11)
        for product in policy.get("products") or []:
            for group in product.get("menu_groups") or []:
                label = str(
                    group.get("group_label")
                    or group.get("label")
                    or ""
                ).strip()
                self.assertTrue(
                    business_capability_catalog.surface_key_for_label(label),
                    f"unmapped product page group: {label}",
                )
        for row in business_capability_catalog.capability_rows():
            self.assertIn(row["surface_key"], surfaces, row["key"])
