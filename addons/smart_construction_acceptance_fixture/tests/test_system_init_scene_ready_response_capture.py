from __future__ import annotations

import base64
import json
import logging
import zlib

from odoo import api
from odoo.addons.smart_core.core.contract_version_negotiation import (
    with_internal_client_contract,
)
from odoo.addons.smart_core.handlers.system_init import SystemInitHandler
from odoo.tests import TransactionCase, tagged

from .test_business_scene_lifecycle import ensure_acceptance_fixture_for_local_test


_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install", "system_init_scene_ready_response_capture")
class TestSystemInitSceneReadyResponseCapture(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ensure_acceptance_fixture_for_local_test(cls.env)

    def test_capture_declared_principals(self):
        rows = []
        for role_key, user_xmlid in (
            ("administrator", "base.user_admin"),
            ("project_manager", "smart_construction_acceptance_fixture.fe_user_pm"),
            (
                "restricted_project_user",
                "smart_construction_acceptance_fixture.fe_user_project_a_member",
            ),
        ):
            user = self.env.ref(user_xmlid)
            self.assertTrue(user.active and not user.share)
            company = user.company_id
            self.assertTrue(company)
            actor = api.Environment(
                self.env.cr,
                user.id,
                {
                    "lang": user.lang or "zh_CN",
                    "tz": user.tz or "",
                    "allowed_company_ids": [company.id],
                    "company_id": company.id,
                },
            )
            response = SystemInitHandler(env=actor).handle(
                payload={
                    "params": with_internal_client_contract(
                        {
                            "scene": "web",
                            "contract_mode": "user",
                            "with_preload": False,
                            "scene_ready_mode": "registry",
                            "with": ["workspace_home"],
                        }
                    )
                }
            )
            self.assertTrue(response.get("ok"))
            data = response.get("data")
            self.assertIsInstance(data, dict)
            ready = data.get("scene_ready_contract")
            self.assertIsInstance(ready, dict)
            scenes = ready.get("scenes")
            self.assertIsInstance(scenes, list)
            scene_keys = []
            for scene in scenes:
                key = str(
                    (scene.get("scene") or {}).get("key")
                    or (scene.get("page") or {}).get("scene_key")
                    or ""
                ).strip()
                self.assertTrue(key)
                scene_keys.append(key)
            self.assertEqual(len(scene_keys), len(set(scene_keys)))
            self.assertEqual((ready.get("meta") or {}).get("scene_count"), len(scene_keys))
            active_scene_key = str(ready.get("active_scene_key") or "").strip()
            self.assertTrue(not active_scene_key or active_scene_key in scene_keys)
            rows.append(
                {
                    "role_key": role_key,
                    "user_xmlid": user_xmlid,
                    "user_id": user.id,
                    "company_id": company.id,
                    "data": data,
                }
            )

        marker = base64.urlsafe_b64encode(
            zlib.compress(
                json.dumps(
                    {
                        "schema": "system-init-scene-ready-runtime-replay/v1",
                        "database": self.env.cr.dbname,
                        "roles": rows,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                ).encode("utf-8"),
                level=9,
            )
        ).decode("ascii")
        _logger.info("SYSTEM_INIT_SCENE_READY_REPLAY=%s", marker)
