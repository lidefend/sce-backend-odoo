#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "addons/smart_core/tools"))
from handler_policy_source import handler_policy_rows
MAKEFILE = ROOT / "Makefile"
TEST_DIRS = [
    ROOT / "addons" / "smart_core" / "tests",
    ROOT / "addons" / "smart_construction_core" / "tests",
    ROOT / "scripts" / "verify",
]
REPORT_MD = ROOT / "docs" / "ops" / "audit" / "intent_permission_matrix.md"
ARTIFACT_JSON = ROOT / "artifacts" / "backend" / "intent_permission_matrix.json"
@dataclass
class IntentRow:
    intent: str
    source: str
    is_write: bool
    required_groups: list[str]
    acl_mode: str
    smoke: bool = False
    has_test: bool = False


def _collect_rows() -> list[IntentRow]:
    # Source declarations describe possible effects, not installed runtime authority.
    return [IntentRow(intent=row["intent_type"], source=row["source"],
                      is_write=row["is_write"], required_groups=row["required_groups"],
                      acl_mode=row["acl_mode"])
            for row in handler_policy_rows(ROOT)]


def _collect_make_text() -> str:
    return MAKEFILE.read_text(encoding="utf-8") if MAKEFILE.is_file() else ""


def _collect_test_text() -> str:
    blobs = []
    for test_dir in TEST_DIRS:
        if not test_dir.is_dir():
            continue
        for path in test_dir.rglob("*.py"):
            try:
                blobs.append(path.read_text(encoding="utf-8"))
            except Exception:
                continue
    return "\n".join(blobs)


def _render(rows: list[IntentRow]) -> str:
    write_rows = [r for r in rows if r.is_write]
    lines = [
        "# Intent Permission Matrix",
        "",
        "- source audit: possible declared effects; not installed runtime authority",
        "- smoke/test columns indicate source references only, not passing evidence",
        f"- intent_count: {len(rows)}",
        f"- write_intent_count: {len(write_rows)}",
        "",
        "| intent | is_write | required_groups | ACL_MODE | smoke | test | source |",
        "|---|---:|---|---|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            "| {intent} | {is_write} | {groups} | {acl} | {smoke} | {test} | {src} |".format(
                intent=row.intent,
                is_write="Y" if row.is_write else "N",
                groups=", ".join(row.required_groups) if row.required_groups else "-",
                acl=row.acl_mode or "-",
                smoke="Y" if row.smoke else "N",
                test="Y" if row.has_test else "N",
                src=row.source,
            )
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    rows = _collect_rows()
    make_text = _collect_make_text()
    test_text = _collect_test_text()
    for row in rows:
        token = row.intent.replace(".", "_")
        row.smoke = row.intent in make_text or token in make_text
        row.has_test = row.intent in test_text

    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text(_render(rows), encoding="utf-8")
    ARTIFACT_JSON.parent.mkdir(parents=True, exist_ok=True)
    ARTIFACT_JSON.write_text(
        json.dumps(
            {
                "summary": {
                    "intent_count": len(rows),
                    "write_intent_count": len([r for r in rows if r.is_write]),
                },
                "rows": [
                    {
                        "intent": r.intent,
                        "source": r.source,
                        "is_write": bool(r.is_write),
                        "required_groups": list(r.required_groups or []),
                        "acl_mode": str(r.acl_mode or ""),
                        "smoke": bool(r.smoke),
                        "has_test": bool(r.has_test),
                    }
                    for r in rows
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(str(REPORT_MD))
    print(str(ARTIFACT_JSON))
    print("[intent_permission_matrix_report] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
