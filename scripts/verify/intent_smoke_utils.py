#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations


def require_ok(status: int, payload: dict, label: str) -> None:
    if status >= 400 or not payload.get("ok"):
        raise RuntimeError(f"{label} failed: status={status} payload={payload}")


def invoke_intent(intent_url: str, intent: str, params=None, *, headers=None):
    """Exercise the public command transport using its declared intent identity."""
    from python_http_smoke_utils import http_post_json
    return http_post_json(intent_url, {"intent": intent, "params": params or {}}, headers=headers)
