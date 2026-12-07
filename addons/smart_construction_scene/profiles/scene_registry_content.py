# -*- coding: utf-8 -*-
"""Project explicitly declared product scene entries into the scene registry.

This module is a read-only adapter. It owns no scene, menu, action, model or
route facts. Ordinary native pages are intentionally absent and are compiled by
smart_core into request-time native-delegate scenes.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from typing import Any, Dict, List


COMPOSITION_SCENE_IDENTITIES = (
    {"code": "portal.lifecycle", "name": "生命周期驾驶舱"},
    {"code": "portal.capability_matrix", "name": "能力矩阵"},
    {"code": "portal.dashboard", "name": "角色首页"},
    {"code": "portal.shortcuts", "name": "快捷入口"},
    {"code": "portal.notifications", "name": "消息中心"},
    {"code": "projects.dashboard", "name": "项目驾驶舱"},
    {"code": "projects.dashboard_focus", "name": "项目驾驶舱聚焦"},
    {"code": "contracts.workspace", "name": "合同管理工作台"},
    {"code": "cost.analysis", "name": "成本控制工作台"},
    {"code": "finance.workspace", "name": "资金管理工作台"},
    {"code": "risk.center", "name": "风险提醒工作台"},
)


def _with_derived_routes(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        scene_key = str(entry.get("code") or "").strip()
        if not scene_key:
            continue
        target = entry.get("target") if isinstance(entry.get("target"), dict) else {}
        target["route"] = f"/s/{scene_key}"
        entry["target"] = target
    return entries


def list_scene_entries() -> List[Dict[str, Any]]:
    """Return declarations of product entries explicitly marked as scenes."""
    module_name = (
        "odoo.addons.smart_construction_scene.services."
        "product_scene_entry_projection"
    )
    projection = sys.modules.get(module_name)
    if projection is None:
        source_path = Path(__file__).resolve().parents[1] / "services" / "product_scene_entry_projection.py"
        spec = importlib.util.spec_from_file_location(module_name, source_path)
        if spec is None or spec.loader is None:
            raise ImportError("SCENE_PRODUCT_ENTRY_PROJECTION_UNAVAILABLE")
        projection = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = projection
        spec.loader.exec_module(projection)

    product_entries = [
        {
            "code": row["scene_key"],
            "name": row["name"],
        }
        for row in projection.scene_entry_declarations()
    ]
    declared_codes = {row["code"] for row in product_entries}
    product_entries.extend(
        dict(row)
        for row in COMPOSITION_SCENE_IDENTITIES
        if row["code"] not in declared_codes
    )
    return _with_derived_routes(product_entries)
