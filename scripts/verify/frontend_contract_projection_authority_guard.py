#!/usr/bin/env python3
"""Verify that the Scene entry and readonly blocks consume their current carriers."""
from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PAGE_ROUTE = ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue"
CLIENT = ROOT / "frontend/apps/web/src/app/contracts/v2/client.ts"
PAGE_ENTRY = ROOT / "frontend/apps/web/src/app/contracts/v2/pageEntry.ts"
RUNTIME_SOURCES = (CLIENT, PAGE_ENTRY, PAGE_ROUTE)
REQUIRED_SCENE_TOKENS = {
    CLIENT: (
        "source_type: 'scene_contract'",
        "envelope.identity.key !== key",
        "decodeContractV2Snapshot(response.data)",
    ),
    PAGE_ENTRY: (
        "normalizeScenePageViewType(snapshot.pageInfo.viewType)",
        "resolvePageContractRenderKind(viewType)",
        "throw frontendCapabilityGap({",
        "current === consumed ? await read(revalidate) : current",
    ),
    PAGE_ROUTE: (
        "resolveScenePageKey(route.params.sceneKey)",
        "loadSceneContractV2(identity.sceneKey, identity.options)",
        "resolveScenePageView(result.snapshot, requestedViewType)",
        "providePageContractBootstrap(bootstrap, loadPageContract)",
        "if (!requestOwnsPage()) return null;",
        "pending?.key === identity.key",
    ),
}
BLOCKS = {
    ROOT / "frontend/apps/web/src/components/page/blocks/BlockChartDataset.vue": (
        "resolveChartBlockRequest(blockData.value)",
        "fetchChartDataset(resolved.request)",
    ),
    ROOT / "frontend/apps/web/src/components/page/blocks/BlockBoqImportPreview.vue": (
        "resolveBoqBlockRequest(blockData.value)",
        "fetchBoqImportPreview(resolved.request)",
    ),
}
REQUIRED_BLOCK_TOKENS = (
    "readonlyBlockData(props.dataset)",
    "createReadonlyBlockLoader",
    "onUnmounted(() => loader.dispose())",
)
RETIRED_MODULES = (
    ROOT / "frontend/apps/web/src/app/contracts/v2/pageRendererProjection.ts",
    ROOT / "frontend/apps/web/src/app/sceneRuntimeFetchContract.ts",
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
FORBIDDEN_SCENE_ROUTE_TOKENS = (
    "runtime_fetch_hints",
    "hydrateDeferredBlocks",
    "intentRequest",
    "PageRenderer",
    "pageRendererProjection",
    "sceneRuntimeFetchContract",
)
FORBIDDEN_BLOCK_TOKENS = (
    "runtime_fetch_hints",
    "sceneRuntimeFetchContract",
    "useRoute",
    "intentRequest(",
)


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def validate(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for path in RETIRED_MODULES:
        if (root / path.relative_to(ROOT)).exists():
            errors.append(f"retired Scene runtime module is present: {path.relative_to(ROOT)}")
    page_route = read(root / PAGE_ROUTE.relative_to(ROOT))
    for token in FORBIDDEN_SCENE_ROUTE_TOKENS:
        if token in page_route:
            errors.append(f"Scene page restores a parallel contract path: {token}")
    for path, tokens in BLOCKS.items():
        relative = path.relative_to(ROOT)
        source = read(root / relative)
        for token in (*REQUIRED_BLOCK_TOKENS, *tokens):
            if token not in source:
                errors.append(f"{relative} must consume its declared readonly request: {token}")
        for token in FORBIDDEN_BLOCK_TOKENS:
            if token in source:
                errors.append(f"{relative} bypasses the readonly request boundary: {token}")
    for path in RUNTIME_SOURCES:
        source = read(root / path.relative_to(ROOT))
        if not source:
            errors.append(f"missing shared runtime source: {path.relative_to(ROOT)}")
            continue
        for token in REQUIRED_SCENE_TOKENS[path]:
            if token not in source:
                errors.append(f"{path.relative_to(ROOT)} must consume the Scene contract: {token}")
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
