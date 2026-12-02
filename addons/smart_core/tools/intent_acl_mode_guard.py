#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCE_KIND = "intent_acl_mode_static_guard"
SOURCE_AUTHORITIES = ("smart_core.handlers", "python_ast")
NO_BUSINESS_FACT_AUTHORITY = True


def source_authority_contract() -> dict:
    return {
        "kind": SOURCE_KIND,
        "authorities": list(SOURCE_AUTHORITIES),
        "projection_only": True,
        "rebuildable": True,
        "no_business_fact_authority": NO_BUSINESS_FACT_AUTHORITY,
        "static_guard_only": True,
    }


if __package__:
    from .handler_policy_source import handler_policy_rows
else:
    from handler_policy_source import handler_policy_rows


def main() -> int:
    rows = handler_policy_rows(ROOT)
    writes = [row for row in rows if row["is_write"]]
    violations = [row for row in writes if row["acl_mode"] not in {"record_rule", "explicit_check"}]
    print("[intent_acl_mode_guard] source_handlers=%s possible_mutation_handlers=%s violations=%s" % (len(rows), len(writes), len(violations)))
    for row in violations:
        print("- %s (%s::%s)" % (row["intent_type"], row["source"], row["class_name"]))
    print("[intent_acl_mode_guard] " + ("FAIL" if violations else "PASS"))
    return 2 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
