#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / "frontend/apps/web/src/router/index.ts"
SCENE_VIEW = ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue"
WORKSPACE_CTX = ROOT / "frontend/apps/web/src/app/workspaceContext.ts"


def _must(text: str, token: str, label: str, errors: list[str]) -> None:
    if token not in text:
        errors.append(f"{label}: missing `{token}`")


def main() -> int:
    errors: list[str] = []
    router_text = ROUTER.read_text(encoding="utf-8", errors="ignore")
    scene_text = SCENE_VIEW.read_text(encoding="utf-8", errors="ignore")
    ctx_text = WORKSPACE_CTX.read_text(encoding="utf-8", errors="ignore")

    _must(router_text, "path: '/p/:sceneKey', name: 'page'", "router", errors)
    _must(router_text, "component: () => import('../pages/ContractPageRoute.vue')", "router", errors)
    _must(scene_text, "loadSceneContractV2(", "ContractPageRoute", errors)
    if "/pm/dashboard" in router_text or "/pm/dashboard" in scene_text:
        errors.append("project.management must use the generic Scene page ingress, not a private dashboard route")

    _must(ctx_text, "entry_context", "workspaceContext", errors)

    if errors:
        print("[frontend_project_management_scene_bridge_guard] FAIL")
        for line in errors:
            print(line)
        return 1

    print("[frontend_project_management_scene_bridge_guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
