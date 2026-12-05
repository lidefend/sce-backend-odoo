# -*- coding: utf-8 -*-
"""Compile declared composite-scene entry content into one page contract source."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from .intent_router import execute_nested_intent


SOURCE_KIND = "scene_entry_contract_compiler"
SOURCE_AUTHORITIES = (
    "effective_scene_declaration",
    "scene_entry_provider",
    "declared_runtime_block_fetch",
)


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _text(value: Any) -> str:
    return str(value or "").strip()


def _result_data(result: Any) -> tuple[bool, dict[str, Any], str]:
    if hasattr(result, "to_legacy_dict"):
        result = result.to_legacy_dict()
    body = _dict(result)
    ok = bool(body.get("ok", True))
    data = _dict(body.get("data"))
    error = _dict(body.get("error"))
    return ok, data, _text(error.get("message") or error.get("code"))


def hydrate_scene_entry_runtime_blocks(
    parent,
    entry: dict[str, Any],
    *,
    scene_key: str,
    params: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Resolve only fetch requests explicitly declared by the scene entry."""
    hints = _dict(_dict(entry.get("runtime_fetch_hints")).get("blocks"))
    request_context = {
        **_dict(context),
        "scene_key": scene_key,
    }
    resolved: dict[str, dict[str, Any]] = {}
    for stub in _list(entry.get("blocks")):
        block = _dict(stub)
        key = _text(block.get("key"))
        hint = _dict(hints.get(key))
        intent = _text(hint.get("intent"))
        if not key or not intent:
            continue
        block_params = deepcopy(_dict(hint.get("params")))
        block_context = {
            **request_context,
            **_dict(hint.get("context")),
        }
        result = execute_nested_intent(
            parent,
            intent,
            payload={
                "params": block_params,
                "context": block_context,
                "meta": {"scene_key": scene_key, "block_key": key},
            },
            context=block_context,
        )
        ok, data, error = _result_data(result)
        payload = _dict(data.get("block")) if ok else {}
        if payload:
            resolved[key] = payload
            continue
        resolved[key] = {
            "block_key": key,
            "block_type": "runtime_block_error",
            "title": _text(block.get("title")) or key,
            "state": "error",
            "error": {
                "code": "SCENE_ENTRY_BLOCK_FETCH_FAILED",
                "message": error or "block fetch failed",
            },
            "data": {},
        }
    return resolved


def compile_scene_entry_page_orchestration(
    entry: dict[str, Any],
    *,
    scene_key: str,
    runtime_blocks: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return the declared page source consumed by Contract V2 assembly."""
    payload = _dict(entry)
    existing = _dict(payload.get("page_orchestration"))
    if existing:
        return deepcopy(existing)

    title = _text(payload.get("title") or payload.get("scene_label") or scene_key)
    blocks: list[dict[str, Any]] = []
    data_sources: dict[str, Any] = deepcopy(_dict(payload.get("datasets")))

    for index, row in enumerate(_list(payload.get("summary_rows"))):
        metric = _dict(row)
        key = _text(metric.get("key")) or f"summary_{index + 1}"
        data_sources[key] = [{
            "key": key,
            "label": _text(metric.get("label") or key),
            "value": metric.get("value", ""),
            "hint": _text(metric.get("copy")),
            "tone": "neutral",
        }]
        blocks.append({
            "key": key,
            "block_type": "metric_card",
            "title": _text(metric.get("label") or key),
            "subtitle": _text(metric.get("copy")),
            "value": metric.get("value", ""),
            "tone": "neutral",
            "data_source": key,
            "actions": [],
        })

    runtime = runtime_blocks if isinstance(runtime_blocks, dict) else {}
    for stub in _list(payload.get("blocks")):
        declared = _dict(stub)
        key = _text(declared.get("key"))
        if not key:
            continue
        runtime_block = _dict(runtime.get(key))
        merged = {
            **declared,
            **runtime_block,
        }
        data = deepcopy(_dict(runtime_block.get("data")))
        data_sources[key] = data
        block_type = _text(merged.get("block_type") or merged.get("type"))
        if not block_type:
            block_type = "runtime_block"
        blocks.append({
            "key": key,
            "block_type": block_type,
            "title": _text(merged.get("title") or key),
            "subtitle": _text(merged.get("subtitle")),
            "tone": _text(merged.get("tone")) or "neutral",
            "data_source": key,
            "payload": deepcopy(merged),
            "actions": deepcopy(_list(merged.get("actions"))),
        })

    return {
        "contract_version": "2.0.0",
        "schema_version": "2.0.0",
        "scene_key": scene_key,
        "page": {
            "key": scene_key,
            "title": title,
            "subtitle": _text(payload.get("state_fallback_text")),
            "page_type": "dashboard",
            "layout_mode": "block_grid",
        },
        "zones": [{
            "key": "primary",
            "title": "",
            "zone_type": "primary",
            "display_mode": "stack",
            "priority": 100,
            "blocks": blocks,
        }],
        "data_sources": data_sources,
        "meta": {
            "source_kind": SOURCE_KIND,
            "source_authorities": list(SOURCE_AUTHORITIES),
            "projection_only": True,
            "no_frontend_contract_synthesis": True,
            "scene_entry_intent": _text(payload.get("intent")),
        },
    }
