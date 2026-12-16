"""Run only in the disposable frontend acceptance shell."""

import json
from unittest.mock import patch

from odoo import api
from odoo.addons.smart_core.core import unified_page_contract_v2_assembler as assembler
from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
from odoo.addons.smart_core.delivery.runtime_route_authority import (
    published_native_scene_rows,
    published_route_authority,
)
from odoo.addons.smart_core.handlers import ui_contract_v2 as handler


RESULT = "PAYMENT_CREATE_STRUCTURE_JSON="
MENU = "smart_construction_core.menu_sc_user_payment_apply"


def main(shell):
    if shell.cr.dbname != "sc_frontend_acceptance":
        raise ValueError("not the disposable frontend acceptance database")
    payment = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    menu = shell.ref(MENU)
    action = menu.action
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    actor = api.Environment(shell.cr, finance.id, {"allowed_company_ids": [payment.company_id.id], "lang": "zh_CN"})
    scene_key = "entry." + MENU
    admitted = published_native_scene_rows(published_route_authority(actor), scene_key).get((menu.id, action.id))
    if actor.su or not admitted or admitted.get("model") != payment._name:
        raise ValueError("published payment fixture unavailable")

    params = {
        "source_type": "scene_contract", "scene_key": scene_key, "view_type": "form",
        "render_profile": "create", "delivery_profile": "full", "client_type": "web_pc",
        "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    assembly = handler.assemble_unified_page_contract_v2
    reads = []

    def observe(source, **kwargs):
        plan = kwargs.get("native_layout_structure")
        with patch.object(assembler, "_native_container_identity", wraps=assembler._native_container_identity) as compile_identity:
            result = assembly(source, **kwargs)
        previous, current = (plan["previous"], plan["current"]) if plan else ({}, {})
        reads.append({
            "previous_nodes": len(previous), "produced_nodes": len(current),
            "matched_nodes": sum(previous.get(path) == node for path, node in current.items()),
            "compiled_nodes": compile_identity.call_count,
        })
        return result

    handler.CONTRACT_PROJECTION_HOT_CACHE.clear()
    samples = []
    baseline_etag = ""
    with patch.object(handler, "assemble_unified_page_contract_v2", observe):
        for _ in range(3):
            request = handler.UiContractV2Handler(actor)
            with patch.object(request, "_headers", return_value={"If-None-Match": baseline_etag}):
                result = request.handle({"params": params})
            if not result.ok:
                return {"result": "FAIL", "observation": "PAYMENT_REQUEST_REJECTED", "status": result.code}
            etag = (result.data or {}).get("meta", {}).get("etag") or result.meta.get("etag")
            if not baseline_etag:
                baseline_etag = etag
            samples.append({
                "status": result.code or 200, "same_etag": bool(etag and etag == baseline_etag),
                "assembly": reads.pop(0) if reads else None,
            })
    cold = samples[0]["assembly"] or {}
    warm = [row["assembly"] or {} for row in samples[1:]]
    success = (
        [row["status"] for row in samples] == [200, 304, 304]
        and all(row["same_etag"] for row in samples)
        and cold.get("previous_nodes") == 0 and cold.get("compiled_nodes", 0) > 0
        and all(row.get("previous_nodes") == row.get("produced_nodes") == row.get("matched_nodes") == cold.get("produced_nodes")
                and row.get("compiled_nodes") == 0 for row in warm)
    )
    return {"result": "PASS" if success else "FAIL", "samples": samples,
            "scene": scene_key, "action_id": action.id, "menu_id": menu.id, "company_id": actor.company.id}


if "env" in globals():
    try:
        report = main(env)
    except Exception as error:
        report = {"result": "ERROR", "error_type": type(error).__name__}
    finally:
        env.cr.rollback()
    print(RESULT + json.dumps(report, sort_keys=True))
