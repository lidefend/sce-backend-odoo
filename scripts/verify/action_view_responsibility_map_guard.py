#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import line_budgets  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/engineering_convergence/action_view_responsibility_map.md"
VIEW = ROOT / "frontend/apps/web/src/views/ActionView.vue"
ROUTE_RUNTIME = ROOT / "frontend/apps/web/src/app/runtime/actionViewRouteRuntime.ts"
ACTIVITY_QUERY_RUNTIME = ROOT / "frontend/apps/web/src/app/activityRuntimeQuery.ts"
CONTRACT_ACTION_RUNTIME = ROOT / "frontend/apps/web/src/app/runtime/actionViewContractActionRuntime.ts"
NAVIGATION_CONTEXT = ROOT / "frontend/apps/web/src/app/navigationContext.ts"
SELECTION_ACTION_RUNTIME = (
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewSelectionActionRuntime.ts"
)
FAVORITE_RUNTIME = ROOT / "frontend/apps/web/src/app/runtime/useActionViewFavoriteRuntime.ts"
MENU_REDIRECT_RUNTIME = ROOT / "frontend/apps/web/src/app/runtime/useActionViewMenuRedirectRuntime.ts"
CI = ROOT / "make/ci.mk"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _line_count(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def main() -> int:
    errors: list[str] = []
    doc = _read(DOC)
    view = _read(VIEW)
    route_runtime = _read(ROUTE_RUNTIME)
    activity_query_runtime = _read(ACTIVITY_QUERY_RUNTIME)
    contract_action_runtime = _read(CONTRACT_ACTION_RUNTIME)
    navigation_context = _read(NAVIGATION_CONTEXT)
    selection_action_runtime = _read(SELECTION_ACTION_RUNTIME)
    favorite_runtime = _read(FAVORITE_RUNTIME)
    menu_redirect_runtime = _read(MENU_REDIRECT_RUNTIME)
    ci = _read(CI)

    if not doc:
        errors.append(f"missing responsibility map: {DOC.relative_to(ROOT)}")
    if not view:
        errors.append(f"missing view: {VIEW.relative_to(ROOT)}")
    if not route_runtime:
        errors.append(f"missing route runtime: {ROUTE_RUNTIME.relative_to(ROOT)}")
    if not contract_action_runtime:
        errors.append(f"missing contract action runtime: {CONTRACT_ACTION_RUNTIME.relative_to(ROOT)}")
    if not navigation_context:
        errors.append(f"missing navigation context: {NAVIGATION_CONTEXT.relative_to(ROOT)}")
    if not favorite_runtime:
        errors.append(f"missing favorite runtime: {FAVORITE_RUNTIME.relative_to(ROOT)}")
    if not menu_redirect_runtime:
        errors.append(f"missing menu redirect runtime: {MENU_REDIRECT_RUNTIME.relative_to(ROOT)}")

    for token in [
        "Action View Responsibility Map",
        "Current size: 3,692 lines",
        "Phase: Stage 6 business category create nav query split",
        "## Purpose",
        "## Route Entry",
        "## Responsibility Bands",
        "## Current Side-Effect Boundaries",
        "## Do Not Move Yet",
        "## Stage 1 Target",
        "## Stage 2 Target",
        "## Stage 3 Target",
        "## Stage 4 Target",
        "## Stage 5 Target",
        "## Stage 6 Target",
        "## Verification Gaps",
        "## Invariants",
        "`ActionView.vue` is locked at `<=3770` lines",
        "`ActionView.vue` is locked at `<=3692` lines",
        "`usePageContract('action')`",
        "`useActionPageModel`",
        "`useActionViewActionRuntime`",
        "`activityRuntimeQuery.ts` owns the pure",
        "`normalizeActivityRuntimeRouteQuery` helper",
        "`mergeActivityRuntimeRouteQuery` helper",
        "`buildActionActivityRouteKey` helper",
        "`applyActionViewV2ButtonStatus` helpers",
        "`buildBusinessCategoryCreateNavQuery` helper",
        "runBatchPolicyAction",
        "loadListColumnPreference",
        "redirectMenuOnlyRouteIfNeeded",
        "RECORD_CONTEXT_CHANGED_EVENT",
        "router.push",
        "router.replace",
        "window.open",
        "window.location.assign",
        "must not infer backend permission truth",
    ]:
        if token not in doc:
            errors.append(f"responsibility map missing token: {token}")

    if view:
        if "writeActionViewRecord" in view or "on-toggle-record-favorite" in view:
            errors.append("ActionView.vue must not dispatch a favorite write without list version authority")
        line_budgets.advise_size(
            "frontend/apps/web/src/views/ActionView.vue",
            _line_count(view),
            label="ActionView.vue",
        )
        for token in [
            "<script setup lang=\"ts\">",
            "const route = useRoute();",
            "const router = useRouter();",
            "const pageContract = usePageContract('action');",
            "session.updateActivityPageRuntimeQuery(activityKey, route.query)",
            "buildActionActivityRouteKey,",
            "applyActionViewV2ButtonStatus,",
            "useActionPageModel({",
            "useActionViewActionRuntime({",
            "useActionViewSelectionActionRuntime({",
            "const { handleDeleteFavorite, handleSaveFavorite } = useActionViewFavoriteRuntime({",
            "const listColumnPreferenceRuntime = createScopedPreferenceRuntime({",
            "readStoredListPreference(",
            "enqueuePreferenceWrite(",
            "const { redirectMenuOnlyRouteIfNeeded } = useActionViewMenuRedirectRuntime({",
            "window.addEventListener(RECORD_CONTEXT_CHANGED_EVENT",
            "window.removeEventListener(RECORD_CONTEXT_CHANGED_EVENT",
            "router.push",
            "router.replace",
            "window.open",
            "window.location.assign",
            "watch(",
        ]:
            if token not in view:
                errors.append(f"ActionView.vue missing boundary token: {token}")
        contract_decl = view.find("const actionContract = ref<ActionViewRuntimeContract | null>(null);")
        scene_contract_read = view.find("contractKey: actionContract.value?.snapshot.sceneEnvelope?.identity?.key,")
        if contract_decl < 0 or scene_contract_read < 0:
            errors.append(
                "ActionView.vue must declare actionContract before sceneKey reads its contract identity"
            )
        elif contract_decl > scene_contract_read:
            errors.append(
                "ActionView.vue actionContract declaration must precede sceneKey contract identity consumption"
            )
        if "function normalizeActivityRuntimeRouteQuery(" in view:
            errors.append("ActionView.vue must not locally implement normalizeActivityRuntimeRouteQuery")
        for token in [
            "function runBatchPolicyAction(",
            "function loadListColumnPreference(",
            "function stableActionContractId(",
            "function resolveActionViewV2ButtonStatus(",
            "function applyActionViewV2ButtonStatus(",
            "defaults.default_business_category_id",
        ]:
            if token in view:
                errors.append(f"ActionView.vue must not locally implement {token}")

    if "export function buildActionActivityRouteKey(" not in route_runtime:
        errors.append("actionViewRouteRuntime.ts must expose the action activity route key")
    for token in [
        "export function normalizeActivityRuntimeRouteQuery(",
        "export function mergeActivityRuntimeRouteQuery(",
        "'active_filter'",
        "'group_sort'",
        "delete next.active_filter",
        "delete next.group_sort",
    ]:
        if token not in activity_query_runtime:
            errors.append(f"activityRuntimeQuery.ts missing token: {token}")
    for token in ["router.push", "router.replace", "window.open", "window.location.assign", "updateActivityPageRuntimeQuery", "intentRequest"]:
        if token in route_runtime or token in activity_query_runtime:
            errors.append(f"route query helpers must remain pure; found: {token}")

    if contract_action_runtime:
        for token in [
            "export function stableActionContractId(",
            "export function resolveActionViewV2ButtonStatus(",
            "export function applyActionViewV2ButtonStatus",
            "ContractV2ButtonStatus",
            "resolveNativeButtonStatus",
            "matches.length === 1",
        ]:
            if token not in contract_action_runtime:
                errors.append(f"actionViewContractActionRuntime.ts missing token: {token}")
        for token in [
            "router.push",
            "router.replace",
            "window.open",
            "window.location.assign",
            "intentRequest",
        ]:
            if token in contract_action_runtime:
                errors.append(f"actionViewContractActionRuntime.ts must remain pure; found: {token}")

    if selection_action_runtime:
        # The batch-policy write left the view; this module is the owner now, so
        # the boundary is asserted where the responsibility actually lives.
        for token in [
            "async function runBatchPolicyAction(",
            "runBatchPolicyAction,",
        ]:
            if token not in selection_action_runtime:
                errors.append(f"useActionViewSelectionActionRuntime.ts missing token: {token}")
    else:
        errors.append("missing batch policy runtime module: useActionViewSelectionActionRuntime.ts")

    if favorite_runtime:
        for token in [
            "export function useActionViewFavoriteRuntime(",
            "async function handleDeleteFavorite(",
            "async function handleSaveFavorite(",
            "SAVED_SEARCH_DELETE_OUTCOME_MISMATCH",
            "settleSavedSearchDeletion(",
            "settleSavedSearchSubmission(",
            "favoriteSaveEnabled",
        ]:
            if token not in favorite_runtime:
                errors.append(f"useActionViewFavoriteRuntime.ts missing token: {token}")
        for token in ["router.push", "router.replace", "window.open", "window.location.assign"]:
            if token in favorite_runtime:
                errors.append(f"useActionViewFavoriteRuntime.ts must not own route navigation; found: {token}")

    if menu_redirect_runtime:
        for token in [
            "export function useActionViewMenuRedirectRuntime(",
            "async function redirectMenuOnlyRouteIfNeeded(",
            "resolveMenuAction(options.session.menuTree",
            "buildEntryTargetRouteTarget(",
            "buildCanonicalSceneRouteTarget(",
        ]:
            if token not in menu_redirect_runtime:
                errors.append(f"useActionViewMenuRedirectRuntime.ts missing token: {token}")

    if navigation_context:
        for token in [
            "export function buildBusinessCategoryCreateNavQuery(",
            "current_business_category_code",
            "default_business_category_code",
            "ctx_source: 'business_category_create_picker'",
            "default_business_category_id",
        ]:
            if token in navigation_context:
                errors.append(f"navigationContext.ts must not carry retired token: {token}")
        for token in [
            "router.push",
            "router.replace",
            "window.open",
            "window.location.assign",
            "intentRequest",
        ]:
            if token in navigation_context:
                errors.append(f"navigationContext.ts must remain pure; found: {token}")

    ci_token = "python3 scripts/verify/action_view_responsibility_map_guard.py"
    if ci_token not in ci:
        errors.append("ci.local.quick must run action_view_responsibility_map_guard.py")
    smoke_token = "node scripts/verify/action_view_route_runtime_smoke.js"
    if smoke_token not in ci:
        errors.append("ci.local.quick must run action_view_route_runtime_smoke.js")
    action_smoke_token = "node scripts/verify/action_view_contract_action_runtime_smoke.js"
    if action_smoke_token not in ci:
        errors.append("ci.local.quick must run action_view_contract_action_runtime_smoke.js")
    navigation_smoke_token = "node scripts/verify/navigation_context_smoke.js"
    if navigation_smoke_token not in ci:
        errors.append("ci.local.quick must run navigation_context_smoke.js")

    if errors:
        print("[action_view_responsibility_map_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[action_view_responsibility_map_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
