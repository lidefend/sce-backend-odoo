# -*- coding: utf-8 -*-
from types import SimpleNamespace
from unittest.mock import patch

from odoo.tests import TransactionCase, tagged

from odoo.addons.smart_core.delivery.release_runtime_user_probe_service import (
    ReleaseRuntimeUserPreviewService,
)


@tagged("post_install", "-at_install", "release_runtime_user_preview")
class TestReleaseRuntimeUserPreview(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.target_user = cls.env["res.users"].create(
            {
                "name": "Runtime Preview Target",
                "login": "runtime_preview_target",
                "password": "runtime-preview-test",
                "company_id": cls.company.id,
                "company_ids": [(6, 0, [cls.company.id])],
                "groups_id": [(6, 0, [cls.env.ref("base.group_user").id])],
            }
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "smart_core.release_operator.catalog_source_db",
            cls.env.cr.dbname,
        )

    def _navigation_payload(self, *, product_key="smart_core.test"):
        return {
            "navigation": {
                "nav": [
                    {
                        "label": "业务场景",
                        "children": [
                            {
                                "label": "项目中心",
                                "children": [
                                    {
                                        "label": "项目台账",
                                        "menu_id": 31,
                                        "action_id": 41,
                                        "scene_key": "project.ledger",
                                    },
                                    {
                                        "label": "角色首页",
                                        "menu_id": 32,
                                        "scene_key": "workspace.home",
                                    },
                                ],
                            }
                        ],
                    }
                ]
            },
            "edition_runtime": {
                "effective": {
                    "product_key": product_key,
                    "base_product_key": "smart_core",
                    "edition_key": "test",
                }
            },
            "role_surface": {
                "role_code": "project_member",
                "primary_role_code": "project_member",
                "role_codes": ["project_member"],
                "role_label": "项目成员",
                "role_labels": ["项目成员"],
                "is_platform_admin": False,
                "is_tenant_config_admin": False,
                "is_business_config_admin": False,
            },
            "nav_meta": {
                "nav_source": "navigation",
                "platform_release_gate": {"product_key": product_key, "page_count": 2},
                "system_init_nav_boundary": {
                    "authority": "navigation",
                    "semantic_post_processing": False,
                },
            },
        }

    def _handler(self, payload):
        seen = {}

        class FakeSystemInitHandler:
            def __init__(self, env):
                self.env = env
                seen["uid"] = env.uid
                seen["context"] = dict(env.context)

            def handle(self, incoming):
                seen["payload"] = incoming
                return SimpleNamespace(ok=True, data=payload)

        return FakeSystemInitHandler, seen

    def test_preview_uses_target_user_system_init_and_returns_complete_tree(self):
        handler, seen = self._handler(self._navigation_payload())
        service = ReleaseRuntimeUserPreviewService(self.env)
        with patch("odoo.addons.smart_core.handlers.system_init.SystemInitHandler", handler):
            result = service.preview(
                product_key="smart_core.test",
                login=self.target_user.login,
                company_id=self.company.id,
            )

        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["user"]["id"], self.target_user.id)
        self.assertEqual(result["user"]["company_id"], self.company.id)
        self.assertEqual(result["summary"], {
            "root_count": 1,
            "node_count": 4,
            "leaf_count": 2,
            "action_leaf_count": 1,
            "scene_leaf_count": 2,
        })
        self.assertEqual([row["label"] for row in result["leaves"]], ["项目台账", "角色首页"])
        self.assertEqual(result["tree"][0]["label"], "业务场景")
        self.assertEqual(result["release"], {
            "source": "",
            "applied": False,
            "reason": "",
            "product_key": "smart_core.test",
            "snapshot_id": 0,
            "version": "",
            "page_count": 2,
            "total_page_count": 0,
            "fingerprint": "",
        })
        self.assertEqual(seen["uid"], self.target_user.id)
        self.assertEqual(seen["context"]["allowed_company_ids"], [self.company.id])
        self.assertEqual(
            seen["payload"]["params"]["product_key"],
            "smart_core.test",
        )

    def test_preview_rejects_company_outside_target_user_scope(self):
        other_company = self.env["res.company"].create(
            {"name": "Runtime Preview Other Company"}
        )
        result = ReleaseRuntimeUserPreviewService(self.env).preview(
            product_key="smart_core.test",
            login=self.target_user.login,
            company_id=other_company.id,
        )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_COMPANY_FORBIDDEN")

    def test_preview_rejects_mismatched_user_identity(self):
        result = ReleaseRuntimeUserPreviewService(self.env).preview(
            product_key="smart_core.test",
            login="another-login",
            user_id=self.target_user.id,
            company_id=self.company.id,
        )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_IDENTITY_MISMATCH")

    def test_preview_rejects_product_scope_drift(self):
        handler, _seen = self._handler(self._navigation_payload(product_key="other.product"))
        with patch("odoo.addons.smart_core.handlers.system_init.SystemInitHandler", handler):
            result = ReleaseRuntimeUserPreviewService(self.env).preview(
                product_key="smart_core.test",
                login=self.target_user.login,
                company_id=self.company.id,
            )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_PRODUCT_SCOPE_MISMATCH")

    def test_preview_rejects_missing_effective_product_scope(self):
        payload = self._navigation_payload()
        payload["edition_runtime"]["effective"].pop("product_key")
        handler, _seen = self._handler(payload)
        with patch("odoo.addons.smart_core.handlers.system_init.SystemInitHandler", handler):
            result = ReleaseRuntimeUserPreviewService(self.env).preview(
                product_key="smart_core.test",
                login=self.target_user.login,
                company_id=self.company.id,
            )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_PRODUCT_SCOPE_MISMATCH")

    def test_preview_fails_closed_without_final_navigation(self):
        payload = self._navigation_payload()
        payload["navigation"]["nav"] = []
        handler, _seen = self._handler(payload)
        with patch("odoo.addons.smart_core.handlers.system_init.SystemInitHandler", handler):
            result = ReleaseRuntimeUserPreviewService(self.env).preview(
                product_key="smart_core.test",
                login=self.target_user.login,
                company_id=self.company.id,
            )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_NAVIGATION_EMPTY")

    def test_preview_rejects_inactive_target_user(self):
        self.target_user.write({"active": False})
        result = ReleaseRuntimeUserPreviewService(self.env).preview(
            product_key="smart_core.test",
            login=self.target_user.login,
            company_id=self.company.id,
        )

        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["reason_code"], "RUNTIME_USER_INACTIVE")
