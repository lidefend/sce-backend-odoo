# -*- coding: utf-8 -*-
from __future__ import annotations

from odoo.addons.smart_construction_scene.services.workflow_rollout_handoff import (
    build_direct_runtime_handoff,
)


def build(scene_key: str = "finance.payment_requests", runtime: dict | None = None, context: dict | None = None) -> dict:
    _ = context or {}
    runtime_payload = runtime or {}
    primary_action = {
        "label": "进入付款申请",
        "semantic": "payment_request_personal_entry",
    }
    fallback_strategy = {
        "type": "native_product_entry_projection",
        "reason": "the product entry resolves the current native menu and action",
    }
    return {
        "scene_key": scene_key,
        "guidance": {
            "title": "付款申请列表",
            "message": "从个人付款申请列表进入 payment-entry 主入口，保持 personal-entry 语义，同时保留通用原生列表作为历史入口。",
        },
        "primary_action": primary_action,
        "next_action": {
            "label": "处理付款申请列表",
            "semantic": "payment_request_list_queue",
        },
        "fallback_strategy": fallback_strategy,
        "delivery_handoff": build_direct_runtime_handoff(
            family="payment_entry",
            user_entry="scene:finance.payment_requests",
            final_scene="finance.payment_requests",
            primary_action=primary_action,
            required_provider="construction.payment_entry_workbench_provider.v1",
            fallback_policy=fallback_strategy,
            rollout_wave="wave_2_held",
        ),
        "runtime": {
            "role_code": runtime_payload.get("role_code"),
            "company_id": runtime_payload.get("company_id"),
        },
    }
