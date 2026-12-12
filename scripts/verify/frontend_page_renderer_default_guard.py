#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]

REQUIRED = {
    "frontend/apps/web/src/views/HomeView.vue": [
        "<WorkspaceHome />",
        "components/role-home/WorkspaceHome.vue",
    ],
    "frontend/apps/web/src/views/WorkbenchView.vue": [
        "<PageRenderer",
        'v-if="useUnifiedWorkbenchRenderer"',
        "const useUnifiedWorkbenchRenderer = computed(() => {",
        "return isCanonical && zones.length > 0;",
        "<section v-else",
    ],
    "frontend/apps/web/src/router/index.ts": [
        "path: '/p/:sceneKey', name: 'page', component: () => import('../pages/ContractPageRoute.vue')",
    ],
    "frontend/apps/web/src/pages/ContractPageRoute.vue": [
        "loadSceneContractV2(identity.sceneKey, identity.options)",
        "resolveScenePageView(result.snapshot, requestedViewType)",
        "<ActionView v-else-if=\"bootstrap?.renderKind === 'collection'\"",
        "<ContractFormPage v-else-if=\"bootstrap?.renderKind === 'form'\"",
    ],
    "frontend/apps/web/src/views/MyWorkView.vue": [
        'data-my-work-renderer="product-workspace"',
        "<MyWorkApprovalWorkspace",
        ':workspace="workspace"',
        "fetchMyWorkSummary",
        "result.product_workspace || null",
    ],
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _fail(errors: list[str]) -> int:
    print("[frontend_page_renderer_default_guard] FAIL")
    for err in errors:
        print(f"- {err}")
    return 1


def main() -> int:
    errors: list[str] = []
    for rel, tokens in REQUIRED.items():
        text = _read(ROOT / rel)
        if not text:
            errors.append(f"missing file: {rel}")
            continue
        for token in tokens:
            if token not in text:
                errors.append(f"{rel} missing token: {token}")
    workbench = _read(ROOT / "frontend/apps/web/src/views/WorkbenchView.vue")
    if "legacy_workbench" in workbench:
        errors.append("Workbench renderer must follow its page contract without a query override")
    if errors:
        return _fail(errors)
    print("[frontend_page_renderer_default_guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
