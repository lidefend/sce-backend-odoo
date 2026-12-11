#!/usr/bin/env python3
"""Fail closed on session-expiry explanation and safe-return regressions."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    path = ROOT / relative
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def validate() -> list[str]:
    failures: list[str] = []
    helper = read("frontend/apps/web/src/app/sessionExpiredRecovery.ts")
    client = read("frontend/apps/web/src/api/client.ts")
    login = read("frontend/apps/web/src/views/LoginView.vue")
    producer = ast.parse(read("addons/smart_core/core/page_contracts_builder.py"))
    session_notices = [
        value.value
        for node in ast.walk(producer)
        if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant) and key.value == "session_expired_notice"
        and isinstance(value, ast.Constant) and isinstance(value.value, str)
    ]

    for marker in (
        "normalizeSafeLoginReturnPath",
        "SESSION_EXPIRED_RETURN_PATH_KEY",
        "sessionStorage",
        "sessionExpiredRedirectScheduled",
        "stripEntryBasePath",
        "entryScopedPath('/login?reason=session_expired'",
    ):
        if marker not in helper:
            failures.append(f"session recovery helper missing: {marker}")
    if "location.assign('/login" in helper:
        failures.append("expired-session redirect must be entry-scoped, not root-absolute")
    if "redirect=${encodeURIComponent" in client or "/login?reason=session_expired&redirect=" in client:
        failures.append("401 handling must not expose the retained route in the login URL")
    if "redirectForExpiredSession();" not in client:
        failures.append("401 handling must use the shared single-redirect recovery helper")
    for marker in (
        "data-session-expired-notice",
        "route.query.reason === 'session_expired'",
        "readSessionExpiredReturnPath()",
        "clearSessionExpiredReturnPath()",
        "const recoveringExpiredSession = sessionExpired.value",
        "if (recoveringExpiredSession) clearSessionExpiredReturnPath()",
        "normalizeSafeLoginReturnPath",
    ):
        if marker not in login:
            failures.append(f"LoginView missing session recovery marker: {marker}")
    if "pageText('error_invalid_credentials'" not in login:
        failures.append("credential failure must consume its own contract text")
    if "requireDeclaredText(pageContract.contract.value?.texts?.session_expired_notice" not in login:
        failures.append("expired-session notice must consume the required contract text")
    if len(session_notices) != 1:
        failures.append("the login contract must declare one expired-session notice")
    for marker in ("登录状态已过期", "显示原因", "安全返回入口"):
        if len(session_notices) != 1 or marker not in session_notices[0]:
            failures.append(f"expired-session contract notice missing route-outcome wording: {marker}")
    if any("将进入安全首页" in notice for notice in [*session_notices, login]):
        failures.append("expired-session notice must not promise a homepage when the route guard may deny access")
    return failures


if __name__ == "__main__":
    errors = validate()
    if errors:
        print("[frontend_system_state_recovery_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        raise SystemExit(1)
    print("[frontend_system_state_recovery_guard] PASS url_leak=0 distinct_notice=1 single_redirect=1 entry_scoped=1")
