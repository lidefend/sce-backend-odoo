# -*- coding: utf-8 -*-
"""Read-only proof that the release preview equals target user system.init."""

from __future__ import annotations

import json
from pathlib import Path

from odoo import api
from odoo.addons.smart_core.core.contract_version_negotiation import (
    with_internal_client_contract,
)
from odoo.addons.smart_core.delivery.effective_delivery_inputs import (
    _resolve_startup_delivery_identity,
)
from odoo.addons.smart_core.delivery.release_runtime_user_probe_service import (
    ReleaseRuntimeUserPreviewService,
)
from odoo.addons.smart_core.handlers.system_init import SystemInitHandler


REPORT = Path("/tmp/release_runtime_user_preview_probe.json")


def _data(result):
    if hasattr(result, "data"):
        return result.data if isinstance(result.data, dict) else {}
    if isinstance(result, dict):
        value = result.get("data")
        return value if isinstance(value, dict) else {}
    return {}


def main():
    env = globals()["env"]
    target_user = env["res.users"].sudo().search(
        [("login", "=", "wutao"), ("active", "=", True)],
        limit=1,
    )
    target_user = target_user or env.user
    company = target_user.company_id or env.company
    identity = _resolve_startup_delivery_identity(
        env,
        {
            **dict(env.context or {}),
            "allowed_company_ids": [int(company.id)],
        },
    )
    product_key = str(identity.get("product_key") or "").strip()
    assert product_key, "startup delivery identity did not declare a product key"

    preview = ReleaseRuntimeUserPreviewService(env).preview(
        product_key=product_key,
        login=str(target_user.login),
        company_id=int(company.id),
    )
    assert preview.get("status") == "pass", preview

    context = dict(env.context or {})
    context.update(
        {
            "lang": str(target_user.lang or "zh_CN"),
            "tz": str(target_user.tz or ""),
            "allowed_company_ids": [int(company.id)],
            "company_id": int(company.id),
            "product_key": product_key,
        }
    )
    user_env = api.Environment(env.cr, int(target_user.id), context)
    direct = SystemInitHandler(env=user_env).handle(
        {
            "params": with_internal_client_contract(
                {
                    "scene": "web",
                    "contract_mode": "user",
                    "with_preload": False,
                    "product_key": product_key,
                }
            )
        }
    )
    direct_data = _data(direct)
    direct_navigation = (
        direct_data.get("navigation")
        if isinstance(direct_data.get("navigation"), dict)
        else {}
    )
    direct_nav = (
        direct_navigation.get("nav")
        if isinstance(direct_navigation.get("nav"), list)
        else []
    )
    assert direct_nav, "direct target-user system.init returned empty navigation"
    assert preview.get("tree") == direct_nav, "preview navigation differs from system.init"
    assert preview["summary"]["leaf_count"] == len(preview.get("leaves") or [])
    assert preview["summary"]["leaf_count"] > 0

    report = {
        "status": "pass",
        "database": str(env.cr.dbname),
        "product_key": product_key,
        "login": str(target_user.login),
        "user_id": int(target_user.id),
        "company_id": int(company.id),
        "company_name": str(company.name or ""),
        "summary": preview["summary"],
        "release": preview.get("release") or {},
        "source_authority": preview.get("source_authority") or {},
        "exact_tree_matches_system_init": True,
    }
    REPORT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    print("RELEASE_RUNTIME_USER_PREVIEW_PROBE=" + json.dumps(report, ensure_ascii=False, sort_keys=True))


main()
