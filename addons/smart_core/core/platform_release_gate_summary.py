# -*- coding: utf-8 -*-
from __future__ import annotations

from typing import Any


PLATFORM_RELEASE_GATE_SUMMARY_SOURCE = "system_init.nav_meta.platform_release_gate"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _to_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


def build_platform_release_gate_summary(gate: dict[str, Any] | None) -> dict[str, Any]:
    """Return the exact release-gate values consumed by runtime user preview."""
    raw = gate if isinstance(gate, dict) else {}
    return {
        "source": _text(raw.get("source")),
        "applied": bool(raw.get("applied")),
        "reason": _text(raw.get("reason")),
        "product_key": _text(raw.get("product_key")),
        "snapshot_id": _to_int(raw.get("snapshot_id")),
        "version": _text(raw.get("version")),
        "page_count": _to_int(raw.get("page_count")),
        "total_page_count": _to_int(raw.get("total_page_count")),
        "fingerprint": _text(raw.get("fingerprint")),
    }


def build_platform_release_gate_reference(summary: dict[str, Any] | None) -> dict[str, Any]:
    """Reference the single startup release summary without copying gate diagnostics."""
    row = summary if isinstance(summary, dict) else {}
    return {
        "source": PLATFORM_RELEASE_GATE_SUMMARY_SOURCE,
        "product_key": _text(row.get("product_key")),
        "snapshot_id": _to_int(row.get("snapshot_id")),
        "version": _text(row.get("version")),
    }
