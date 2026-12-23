# -*- coding: utf-8 -*-
"""Presentation guidance for the native enterprise settings entries."""
from __future__ import annotations


def build(scene_key: str = "enterprise.setup", runtime: dict | None = None, context: dict | None = None) -> dict:
    runtime = runtime or {}
    return {
        "scene_key": scene_key,
        "guidance": {
            "title": "企业设置",
            "message": "查看和维护企业信息，管理系统用户和业务角色。",
        },
        "runtime": {"role_code": runtime.get("role_code"), "company_id": runtime.get("company_id")},
    }
