# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path

from odoo.tests.common import TransactionCase, tagged

from ..services.industry_product_configuration_capability import (
    build_catalog,
    load_manifest,
    resolve_audiences,
)


ROOT = Path(__file__).resolve().parents[3]
MANIFEST = ROOT / "config/industry_product_configuration_capability_v1.json"


@tagged("post_install", "-at_install", "product_configuration_capability_boundary")
class TestProductConfigurationCapabilityBoundary(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manifest = load_manifest(MANIFEST)
        cls.Users = cls.env["res.users"].with_context(no_reset_password=True)
        cls.internal_group = cls.env.ref("base.group_user")

    def _user(self, login: str, *group_xmlids: str):
        groups = self.internal_group
        for xmlid in group_xmlids:
            groups |= self.env.ref(xmlid)
        return self.Users.create({
            "login": login,
            "name": login,
            "email": f"{login}@example.test",
            "company_id": self.env.company.id,
            "company_ids": [(6, 0, self.env.company.ids)],
            "groups_id": [(6, 0, groups.ids)],
        })

    def _keys(self, user):
        audiences = resolve_audiences(user)
        catalog = build_catalog(self.manifest, audiences)
        return audiences, {row["key"] for row in catalog["capabilities"]}

    def test_platform_group_on_tenant_gets_no_platform_projection(self):
        user = self._user("cap_boundary_platform_group", "smart_core.group_smart_core_admin")
        audiences, keys = self._keys(user)
        self.assertEqual(audiences, [])
        self.assertFalse(any(key.startswith(("platform.", "support.")) for key in keys))
        self.assertFalse(keys & {"workspace.today_actions", "config.system_parameters"})

    def test_industry_super_admin_gets_industry_capabilities_only(self):
        user = self._user(
            "cap_boundary_industry_super",
            "smart_construction_core.group_sc_super_admin",
        )
        audiences, keys = self._keys(user)
        self.assertEqual(audiences, ["business_config_admin"])
        self.assertIn("workspace.today_actions", keys)
        self.assertIn("config.system_parameters", keys)
        self.assertFalse(any(key.startswith(("platform.", "support.")) for key in keys))

    def test_business_config_admin_keeps_industry_projection(self):
        user = self._user(
            "cap_boundary_business_config",
            "smart_construction_core.group_sc_cap_business_config_admin",
        )
        audiences, keys = self._keys(user)
        self.assertEqual(audiences, ["business_config_admin"])
        self.assertIn("config.change_set", keys)
        self.assertIn("workspace.capability_map", keys)
        self.assertFalse(any(key.startswith(("platform.", "support.")) for key in keys))
