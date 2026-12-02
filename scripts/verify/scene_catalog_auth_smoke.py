#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

from python_http_smoke_utils import get_base_url
from intent_smoke_utils import invoke_intent


def main() -> None:
    base_url = get_base_url()
    scenes_url = f"{base_url}/api/v1/intent"

    status, payload = invoke_intent(scenes_url, "scene.catalog", headers={})
    if status not in (401, 403):
        raise RuntimeError(f"scene.catalog without auth should be 401/403, got {status}")
    if payload.get("ok") is not False:
        raise RuntimeError("scene.catalog without auth should return error envelope")
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    code = str(error.get("code") or "").strip().upper()
    if code not in {"AUTH_REQUIRED", "PERMISSION_DENIED"}:
        raise RuntimeError(f"scene.catalog without auth unexpected error code: {code}")

    print("[scene_catalog_auth_smoke] PASS")


if __name__ == "__main__":
    main()
