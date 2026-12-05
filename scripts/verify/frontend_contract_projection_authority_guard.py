#!/usr/bin/env python3
"""Keep shared frontend composite-page tests and runtime free of product facts."""
from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROJECTION = ROOT / "frontend/apps/web/src/app/contracts/v2/pageRendererProjection.ts"
COMPOSITE_VIEW = ROOT / "frontend/apps/web/src/views/SceneContractBlockGridView.vue"
RUNTIME_SOURCES = (
    ROOT / "frontend/apps/web/src/app/contracts/v2/client.ts",
    PROJECTION,
    COMPOSITE_VIEW,
)
SHARED_RUNTIME_TESTS = (
    ROOT / "frontend/apps/web/scripts/readonly_block_component_test.mjs",
    ROOT / "frontend/apps/web/scripts/contract_v2_runtime_policy_test.ts",
    ROOT / "frontend/apps/web/scripts/scene_entry_contract_test.ts",
)
PRODUCT_FACT_TOKENS = (
    "project.management",
    "project.project",
    "payment.request",
    "construction.contract",
    "smart_construction_core.",
)
PRODUCT_CONTEXT_TOKENS = (
    "project_id",
    "projectId",
)
REQUIRED_PROJECTION_TOKENS = (
    "widget.componentConfig?.blockType",
    "widget.componentConfig?.dataSource",
    "container.zone",
    "container.styleToken",
    "snapshot.pageInfo.viewType",
    "snapshot.pageInfo.layoutType",
    "rule.sourceWidgetId",
    "rule.actionKey",
    "global_actions",
)
LITERAL_PAGE_SEMANTICS = (
    re.compile(r"\bpage_type\s*:\s*['\"][^'\"]+['\"]"),
    re.compile(r"\blayout_mode\s*:\s*['\"][^'\"]+['\"]"),
    re.compile(r"\bzone_type\s*:\s*['\"][^'\"]+['\"]"),
    re.compile(r"\bdisplay_mode\s*:\s*['\"][^'\"]+['\"]"),
    re.compile(r"\bpriority\s*:"),
)
FRONTEND_SEMANTIC_FALLBACK = re.compile(r"\?\?|\|\|")
REMOVED_COMPOSITE_PATHS = (
    "runtime_fetch_hints",
    "hydrateDeferredBlocks",
    "intentRequest",
    "Synthesize a v2 page orchestration",
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def validate(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    projection = read(root / PROJECTION.relative_to(ROOT))
    composite = read(root / COMPOSITE_VIEW.relative_to(ROOT))
    if not projection:
        errors.append(f"missing projection: {PROJECTION.relative_to(ROOT)}")
    for token in REQUIRED_PROJECTION_TOKENS:
        if token not in projection:
            errors.append(f"projection must consume backend declaration: {token}")
    for pattern in LITERAL_PAGE_SEMANTICS:
        if pattern.search(projection):
            errors.append(f"projection hardcodes page semantics: {pattern.pattern}")
    if FRONTEND_SEMANTIC_FALLBACK.search(projection):
        errors.append("projection supplies frontend fallback semantics instead of failing closed")
    if not composite:
        errors.append(f"missing composite consumer: {COMPOSITE_VIEW.relative_to(ROOT)}")
    for token in REMOVED_COMPOSITE_PATHS:
        if token in composite:
            errors.append(f"composite consumer restores forbidden frontend production: {token}")
    for path in RUNTIME_SOURCES:
        source = read(root / path.relative_to(ROOT))
        if not source:
            errors.append(f"missing shared runtime source: {path.relative_to(ROOT)}")
            continue
        for token in PRODUCT_FACT_TOKENS:
            if token in source:
                errors.append(f"{path.relative_to(ROOT)} hardcodes product fact literal: {token}")
        for token in PRODUCT_CONTEXT_TOKENS:
            if token in source:
                errors.append(f"{path.relative_to(ROOT)} hardcodes product context key: {token}")
    for path in SHARED_RUNTIME_TESTS:
        text = read(root / path.relative_to(ROOT))
        if not text:
            errors.append(f"missing shared runtime test: {path.relative_to(ROOT)}")
            continue
        for token in PRODUCT_FACT_TOKENS:
            if token in text:
                errors.append(f"{path.relative_to(ROOT)} hardcodes product fixture fact: {token}")
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("[frontend_contract_projection_authority_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[frontend_contract_projection_authority_guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
