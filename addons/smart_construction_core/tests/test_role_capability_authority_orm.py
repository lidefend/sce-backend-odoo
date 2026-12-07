# -*- coding: utf-8 -*-
from pathlib import Path

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "role_capability_authority")
class TestRoleCapabilityAuthority(TransactionCase):
    def _xmlid(self, group):
        return group.get_external_id().get(group.id) or ""

    def _closure(self, group):
        seen = self.env["res.groups"]
        pending = group
        while pending:
            current = pending[0]
            pending = pending[1:]
            if current in seen:
                continue
            seen |= current
            pending |= current.implied_ids - seen
        return seen

    def _role_groups(self):
        rows = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "res.groups"),
            ("name", "=like", "group_sc_role_%"),
        ])
        groups = self.env["res.groups"]
        for row in rows:
            groups |= self.env["res.groups"].browse(row.res_id).exists()
        groups |= self.env.ref("smart_construction_core.group_sc_business_full")
        return groups

    def test_role_groups_only_compose_role_or_capability_groups(self):
        for group in self._role_groups():
            direct = {self._xmlid(item) for item in group.implied_ids}
            for xmlid in direct:
                self.assertTrue(
                    ".group_sc_cap_" in xmlid
                    or ".group_sc_role_" in xmlid
                    or xmlid.endswith(".group_sc_internal_user")
                    or xmlid.endswith(".group_sc_business_full"),
                    (self._xmlid(group), xmlid),
                )

    def test_capability_groups_never_imply_role_groups(self):
        rows = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "res.groups"),
            ("name", "=like", "group_sc_cap_%"),
        ])
        self.assertTrue(rows, "capability groups must be installed")
        for row in rows:
            group = self.env["res.groups"].browse(row.res_id).exists()
            self.assertTrue(group, row.name)
            self.assertFalse(
                {
                    xmlid
                    for xmlid in (self._xmlid(item) for item in group.implied_ids)
                    if ".group_sc_role_" in xmlid
                    or xmlid.endswith(".group_sc_business_full")
                },
                self._xmlid(group),
            )

    def test_retired_entry_visibility_groups_do_not_exist(self):
        rows = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "res.groups"),
            "|",
            ("name", "=like", "group_sc_entry_p%"),
            ("name", "=like", "group_sc_cap_entry_scope_%"),
        ])
        self.assertFalse(rows)
        for group in self._role_groups():
            self.assertFalse({
                xmlid
                for xmlid in (self._xmlid(item) for item in self._closure(group))
                if ".group_sc_entry_p" in xmlid
                or ".group_sc_cap_entry_scope_" in xmlid
            }, self._xmlid(group))

    def test_product_menus_consume_native_action_permission_groups(self):
        rows = self.env["ir.model.data"].sudo().search([
            ("module", "=", "smart_construction_core"),
            ("model", "=", "ir.ui.menu"),
        ])
        checked = 0
        for row in rows:
            menu = self.env["ir.ui.menu"].sudo().browse(row.res_id).exists()
            if not menu or not menu.action:
                continue
            self.assertTrue(hasattr(menu.action, "groups_id"), row.complete_name)
            self.assertEqual(
                set(menu.groups_id.ids),
                set(menu.action.sudo().groups_id.ids),
                row.complete_name,
            )
            checked += 1
        self.assertGreater(checked, 0)

    def test_retired_menu_rebinding_authority_is_absent(self):
        module_root = Path(__file__).resolve().parents[1]
        self.assertFalse(
            (module_root / "data/menu_entry_group_rebinding.json").exists()
        )
        self.assertFalse(
            (module_root / "security/sc_entry_groups.xml").exists()
        )

    def test_acceptance_fixture_has_no_retired_entry_authority(self):
        fixture = (
            Path(__file__).resolve().parents[2]
            / "smart_construction_acceptance_fixture/tools"
            / "frontend_productization_fixture.py"
        )
        source = fixture.read_text(encoding="utf-8")
        self.assertNotIn("group_sc_cap_entry_scope", source)
        self.assertNotIn("group_sc_entry_p", source)
        self.assertNotIn("menu_entry_group_rebinding", source)
