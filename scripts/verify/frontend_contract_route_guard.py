#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
ROUTER = ROOT / "frontend/apps/web/src/router/index.ts"
PAGE_ENTRY = ROOT / "frontend/apps/web/src/app/contracts/v2/pageEntry.ts"
APP_SHELL = ROOT / "frontend/apps/web/src/layouts/AppShell.vue"


def fail(msg: str) -> int:
    print("[frontend_contract_route_guard] FAIL")
    print(msg)
    return 1


def main() -> int:
    for path in (ROUTER, PAGE_ENTRY, APP_SHELL):
        if not path.is_file():
            return fail(f"required route source missing: {path.relative_to(ROOT)}")

    router_text = ROUTER.read_text(encoding="utf-8", errors="ignore")
    page_entry_text = PAGE_ENTRY.read_text(encoding="utf-8", errors="ignore")
    app_shell_text = APP_SHELL.read_text(encoding="utf-8", errors="ignore")

    required_tokens = [
        "path: '/p/:sceneKey'",
        "name: 'page'",
        "import('../pages/ContractPageRoute.vue')",
    ]
    missing = [token for token in required_tokens if token not in router_text]
    if missing:
        return fail("missing required Scene page router tokens: " + ", ".join(missing))

    forbidden_tokens = [
        "path: '/a/:actionId'",
        "name: 'action'",
        "path: '/f/:model/:id'",
        "name: 'model-form'",
        "path: '/r/:model/:id'",
        "name: 'record'",
        "path: '/s/:sceneKey'",
        "name: 'scene'",
        "ContractFormRoute.vue",
        "SceneView.vue",
        "ModelListPage.vue",
    ]
    found_forbidden = [token for token in forbidden_tokens if token in router_text]
    if found_forbidden:
        return fail("forbidden legacy product route found: " + ", ".join(found_forbidden))

    scene_preauthorization_tokens = [
        "isAuthorizedSceneNavigation",
        "SCENE_CONTRACT_ENTRY_DENIED",
    ]
    for relative, text in (
        (ROUTER.relative_to(ROOT), router_text),
        (APP_SHELL.relative_to(ROOT), app_shell_text),
    ):
        found = [token for token in scene_preauthorization_tokens if token in text]
        if found:
            return fail(
                f"{relative} still preauthorizes page Scenes outside Contract V2: "
                + ", ".join(found)
            )
    if "route.name === 'page'" not in app_shell_text:
        return fail(
            "AppShell must allow the ContractPageRoute ingress without navigation authority"
        )

    identity_keys = ["'action_id'", "'menu_id'", "'view_id'"]
    missing_identity_guards = [token for token in identity_keys if token not in page_entry_text]
    if missing_identity_guards:
        return fail(
            "Scene page ingress does not sanitize native identities: "
            + ", ".join(missing_identity_guards)
        )
    if "sanitizePageContractQuery" not in page_entry_text:
        return fail("Scene page ingress has no centralized query sanitizer")

    print("[frontend_contract_route_guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
