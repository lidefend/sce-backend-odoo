#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import json
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "frontend/apps/web/src"


def require(path: str, *markers: str) -> str:
    source = (ROOT / path).read_text(encoding="utf-8")
    missing = [marker for marker in markers if marker not in source]
    if missing:
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL {path}: missing {missing}")
    return source


def contract_form_route_errors(source: str) -> list[str]:
    """Keep the route bound to the controlled form loader, including its result."""
    required = (
        '<component :is="page" v-else />',
        "import { createContractFormRouteLoader } from './contractFormRouteLoader';",
        "const page = shallowRef<Component | null>(null);",
        "const pageLoader = createContractFormRouteLoader(() => import('./ContractFormPage.vue'));",
        "const result = await pageLoader.load();",
        "if ('module' in result) {\n    page.value = result.module.default;",
    )
    errors = [f"missing controlled route binding: {marker}" for marker in required if marker not in source]
    assignments = re.findall(r"\bpage\.value\s*=\s*([^;]+);", source)
    if assignments != ["result.module.default"]:
        errors.append("page must only receive the controlled loader result")
    if re.search(r"import\s+\w+\s+from\s+['\"]\./ContractFormPage\.vue", source):
        errors.append("form page must remain lazily loaded")
    return errors


def forbid(path: str, *markers: str) -> None:
    source = (ROOT / path).read_text(encoding="utf-8")
    found = [marker for marker in markers if marker in source]
    if found:
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL {path}: forbidden {found}")


require(
    "frontend/apps/web/src/app/contextEpoch.ts",
    "beginContextTransition",
    "isCurrentContextEpoch",
    "invalidateContextRequests",
    "currentContextSignal",
    "AbortController",
)
require(
    "frontend/apps/web/src/stores/session.ts",
    "beginContextTransition",
    "isCurrentContextEpoch",
    "invalidateContextRequests",
)
require(
    "frontend/apps/web/src/views/MyWorkView.vue",
    "currentContextEpoch",
    "isCurrentContextEpoch",
    "if (!session.token)",
)
require(
    "frontend/apps/web/src/app/productErrorState.ts",
    "requireErrorStateContract",
    "contractGapError",
    "declaration: unknown",
    "row.statuses.includes",

)
require(
    "frontend/apps/web/src/components/StatusPanel.vue",
    "resolveProductErrorState",
    "aria-live",
    "aria-busy",
    "正在重试",
)
require(
    "frontend/apps/web/src/components/business/IntentConfirmationDialog.vue",
    "<ScDialog",
    '@close="settle(false)"',
    'data-professional-workflow-component="confirm-dialog"',
    "const focusTarget = trigger",
    "return focusTarget",
    "const focusTarget = complete(confirmed)",
    "await nextTick()",
    "focusTarget?.focus()",
)
require(
    "frontend/apps/web/src/components/design-system/ScDialog.vue",
    "useModalLifecycle",
    '@keydown="onKeydown"',
    "role=\"dialog\"",
)
require(
    "frontend/apps/web/src/layouts/AppShell.vue",
    "skip-link",
    'id="main-content"',
    'aria-label="主导航"',
)
app_shell = require(
    "frontend/apps/web/src/layouts/AppShell.vue",
    "<ProductMobileNavigationDrawer",
    ':visible="sidebarVisible"',
    'surface-id="primary-sidebar"',
    'aria-controls="primary-sidebar"',
    ':aria-expanded="sidebarVisible"',
    '@close="closeMobileSidebar"',
    "mobileViewport.value ? mobileSidebarOpen.value : true",
    "event.key !== 'Escape'",
    "sidebarToggleButton.value?.focus()",
)
require(
    "frontend/apps/web/src/components/product-shell/ProductMobileNavigationDrawer.vue",
    '<ScDrawer',
    'v-if="mobile"',
    ':open="visible"',
    'appearance="navigation"',
    'placement="left"',
    'v-else-if="visible"',
    ':id="surfaceId"',
    "@close=\"emit('close')\"",
)
toggle_match = re.search(
    r"<ScButton\b(?=[^>]*\baria-controls=\"primary-sidebar\")"
    r"(?=[^>]*:aria-expanded=\"sidebarVisible\")[^>]*>",
    app_shell,
    re.DOTALL,
)
if not toggle_match:
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL AppShell sidebar toggle must control "
        "primary-sidebar with the unified sidebarVisible state"
    )
# Desktop visibility and desktop width are two different official concepts: the
# sidebar is always present (`t-layout__sider`) and only collapses to the compact
# rail. Binding the drawer to the compact width would re-hide the aside.
if re.search(r"const sidebarVisible = computed\(\(\) =>[^;]*sidebarCompact", app_shell):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL AppShell sidebar visibility must not be "
        "conflated with the desktop compact-width state"
    )
client = require("frontend/apps/web/src/api/client.ts", "redirectForExpiredSession")
require("frontend/apps/web/src/api/client.ts", "currentContextSignal()")
if "redirect=${encodeURIComponent" in client:
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL 401 may restore a sensitive route")
require(
    "frontend/apps/web/src/app/sessionExpiredRecovery.ts",
    "normalizeSafeLoginReturnPath",
    "sessionExpiredRedirectScheduled",
    "entryScopedPath('/login?reason=session_expired'",
)
require(
    "frontend/apps/web/src/views/LoginView.vue",
    "data-session-expired-notice",
    "readSessionExpiredReturnPath()",
    "clearSessionExpiredReturnPath()",
)
forbid("frontend/apps/web/src/stores/session.ts", "token_prefix", "token.slice(")
require("frontend/apps/web/package.json", '"@axe-core/playwright": "4.10.2"')
require(
    "scripts/verify/frontend_delivery_hardening_browser.mjs",
    "DELIVERY_HARDENING_PERF_ONLY",
    "DELIVERY_HARDENING_SKIP_PERF",
    "company_switch_warmup_runs",
    "governed company-switch warm-up count",
    "isolated performance evidence SHA mismatch",
    "warmed retained detail page reloaded its primary contract",
    "fs.writeFileSync(path.join(OUT, 'performance.json')",
    'data-action-method="action_submit"',
    "primaryResolution",
    "ACTION_DIAGNOSTIC",
    "NORMALIZED_ACTION_DIAGNOSTIC",
    "action label differs from declaration",
    "declaredErrorSurface",
    "evaluatePerformanceAttempt(",
    "DELIVERY_HARDENING_PERF_ATTEMPT",
    "DELIVERY_HARDENING_MEASUREMENT_SESSION_ID",
    "operationPhases(",
    "operation_start_to_first_request_ms",
    "first_request_to_last_response_ms",
    "last_response_to_ready_ms",
    "company_switch_directions",
    "PERFORMANCE_RESULT.INCONCLUSIVE",
)
require(
    "scripts/verify/frontend_delivery_hardening_browser.mjs",
    "function pageRoute(target, query = {})",
    "return `/p/${encodeURIComponent(sceneKey)}${serialized ? `?${serialized}` : ''}`;",
    "params.source_type === 'scene_contract'",
    "String(params.scene_key || '').trim() === String(target.scene_key || '').trim()",
)
forbid(
    "scripts/verify/frontend_delivery_hardening_browser.mjs",
    "return `/r/${target.model}/${target.record_id}",
    "return `/s/${encodeURIComponent(target.scene_key)}",
    "page.waitForURL((url) => /\\/payment\\.request\\/new$/.test(url.pathname)",
)
require(
    "frontend/apps/web/src/pages/contractForm/ContractFormProductHeader.vue",
    "data-backend-identity",
    "data-action-enabled",
    "data-visible-profiles",
)
require(
    "frontend/apps/web/src/pages/contractForm/CanonicalActionBar.vue",
    "data-canonical-action-bar",
    "data-action-method",
    "data-backend-identity",
    "data-action-enabled",
    "data-visible-profiles",
)
performance_policy = json.loads(
    (ROOT / "config/frontend/release_performance_budgets_v1.json").read_text(encoding="utf-8")
)
company_switch_warmup_runs = performance_policy.get("company_switch_warmup_runs")
minimum_sample_count = performance_policy.get("minimum_sample_count")
maximum_attempts = performance_policy.get("maximum_attempts")
measurement_uncertainty = performance_policy.get("measurement_uncertainty") or {}
if (
    not isinstance(company_switch_warmup_runs, int)
    or not isinstance(minimum_sample_count, int)
    or company_switch_warmup_runs < minimum_sample_count
):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL governed company-switch warm-up "
        "count must cover at least the measured sample count"
    )
if maximum_attempts != 2:
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL performance maximum_attempts "
        "must be exactly one retry"
    )
if (
    measurement_uncertainty.get("method") != "deterministic-bootstrap-median/v1"
    or measurement_uncertainty.get("confidence_level") != 0.95
    or not isinstance(measurement_uncertainty.get("iterations"), int)
    or measurement_uncertainty.get("iterations") < 200
):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL performance uncertainty policy "
        "must be predeclared, deterministic and bounded"
    )
baseline_path = ROOT / str(performance_policy.get("relative_baseline_path") or "")
if not baseline_path.is_file():
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL governed performance baseline is missing")
performance_baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
policy_scenarios = set((performance_policy.get("scenarios") or {}).keys())
absolute_only_scenarios = set(performance_policy.get("absolute_only_scenarios") or [])
if absolute_only_scenarios != {"project_intake_cold", "project_intake_warm"} or not absolute_only_scenarios <= policy_scenarios:
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL project intake cold and warm must have absolute release budgets")
required_baseline_scenarios = policy_scenarios - absolute_only_scenarios
actual_baseline_scenarios = set((performance_baseline.get("scenarios") or {}).keys())
missing = sorted(required_baseline_scenarios - actual_baseline_scenarios)
unexpected = sorted(actual_baseline_scenarios - policy_scenarios)
if missing or unexpected:
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL governed performance baseline scenario mismatch "
        f"missing={missing} unexpected={unexpected}"
    )
if int(performance_baseline.get("runs_per_scenario") or 0) < minimum_sample_count:
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL governed performance baseline sample count is too small")
if int(performance_baseline.get("company_switch_warmup_runs") or 0) != company_switch_warmup_runs:
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL governed company-switch baseline warm-up count mismatch")
for scenario, metrics in (performance_baseline.get("scenarios") or {}).items():
    samples = metrics.get("samples_ms") or []
    if len(samples) < minimum_sample_count or not all(isinstance(value, (int, float)) and value >= 0 for value in samples):
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL invalid baseline samples scenario={scenario}")
    if not all(isinstance(metrics.get(name), (int, float)) for name in ("median_ms", "p95_ms", "max_ms")):
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL incomplete baseline metrics scenario={scenario}")
    ordered = sorted(samples)
    expected = {
        "median_ms": ordered[len(ordered) // 2],
        "p95_ms": ordered[max(0, ((len(ordered) * 95 + 99) // 100) - 1)],
        "max_ms": max(ordered),
    }
    if any(metrics.get(name) != value for name, value in expected.items()):
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL baseline metric mismatch scenario={scenario}")
for field in ("git_sha", "captured_at", "database", "environment", "source"):
    if not performance_baseline.get(field):
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL governed performance baseline missing {field}")
if not re.fullmatch(r"[0-9a-f]{40}", str(performance_baseline.get("git_sha") or "")):
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL governed performance baseline git_sha must be full length")
if not re.fullmatch(r"[0-9a-f]{40}", str(performance_baseline.get("mainline_base_sha") or "")):
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL governed performance baseline mainline_base_sha must be full length")
require(
    "make/runtime_ops.mk",
    "DELIVERY_HARDENING_PERF_ONLY=1",
    "DELIVERY_HARDENING_SKIP_PERF=1",
    "verify.frontend.delivery_hardening.release.performance_gate:",
    "DELIVERY_HARDENING_PERF_ATTEMPT",
    "SC_REUSE_RELEASE_PERFORMANCE",
    "attempt-execution.json",
)
require(
    "scripts/verify/frontend_performance_decision.mjs",
    "performanceExecution(",
    "stampPerformanceExecution(",
    "PERFORMANCE_ATTEMPT_EXECUTION_FAILED",
    "validatePerformanceControl(",
    "qualifyPerformanceWithControl(",
    "CONTROL_PERFORMANCE_EVIDENCE_INVALID",
    "SAME_ENVIRONMENT_COMMIT_IDENTITY_NOT_PROVEN",
)
require(
    "scripts/verify/frontend_performance_gate.sh",
    "stamp-execution",
    "attempt-execution.json",
    "--control-sha",
    "control SHA is required with control evidence",
)
require(
    "frontend/apps/web/src/app/contracts/v2/client.ts",
    "intent: 'ui.contract.v2'",
    "decodeContractV2Snapshot(response.data)",
    "createContractV2Store(snapshot)",
    "CREATE_CONTRACT_CACHE_TTL_MS",
    "currentContextEpoch()",
    "resolveModelContractRenderProfile",
    "renderProfile === 'create'",
    "restoreCachedResult",
    "if (recordId) params.record_id = recordId;",
)
forbid(
    "frontend/apps/web/src/api/contract.ts",
    "CREATE_CONTRACT_CACHE_TTL_MS",
    "adaptUnifiedPageContractV2Raw",
    "requestProjectedFormContractRaw",
    "loadModelContractRaw",
)
require(
    "frontend/apps/web/src/api/modelContractProfile.ts",
    "viewType === 'form'",
    "? 'create'",
)
route_path = "frontend/apps/web/src/pages/ContractFormRoute.vue"
route_errors = contract_form_route_errors((ROOT / route_path).read_text(encoding="utf-8"))
if route_errors:
    raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL {route_path}: {route_errors}")
require(
    "frontend/apps/web/src/App.vue",
    "import { resolveActivityCacheKey } from './app/activityPageCacheIdentity';",
    "session.user?.id",
    "retainedActivityActorId",
    "if (userId > 0) retainedActivityActorId.value = userId;",
    "return resolveActivityCacheKey({",
    "}, session.activityPageCacheEpochs, retainedActivityActorId.value);",
)
require(
    "frontend/apps/web/src/app/activityPageCacheIdentity.ts",
    "export function resolveActivityCacheKey(",
    "activity:user:${positiveInteger(actorUserId)}:${routeKey}:${epoch}",
)
require(
    "frontend/apps/web/src/layouts/AppShell.vue",
    "async function leaveScopeSensitiveRoute()",
    "await router.replace('/my-work')",
    "const previousRoute = await leaveScopeSensitiveRoute();",
)
require(
    "frontend/apps/web/src/pages/contractForm/useRecordPageLifecycle.ts",
    "if (!isComponentActive.value || reloadToken !== activeReloadToken) return;",
    "shouldHydrateCreateDefaults(currentRecordId, renderProfile.value)",
    "if (renderProfile.value !== 'readonly') pending.push(hydrateSelectedRelationOptions());",
    "else pending.push(hydrateSelectedRelationOptions({ readonlyColorOnly: true }));",
    "await Promise.allSettled(pending);",
)
forbid(
    "frontend/apps/web/src/pages/contractForm/useRecordPageLifecycle.ts",
    "await loadRelationOptions();",
)
require(
    "frontend/apps/web/src/pages/contractForm/useRecordRelationshipFields.ts",
    "const entry = relationEntry(descriptor);",
    "if (entry?.canRead !== true) return null;",
    "if (relationEntry(effectiveFieldDescriptor(name))?.canRead !== true) return null;",
    "selectedLabelProjection(name)?.identity === projection.identity",
)
require(
    "frontend/apps/web/src/views/ActionView.vue",
    "function handleRecordContextChanged(): void {",
    "if (!isComponentActive.value) return;",
)
require(
    "scripts/verify/frontend_delivery_hardening_browser.mjs",
    "['PASS', 'FAIL', 'INCONCLUSIVE', 'CAPTURED'].includes(performanceReport.result)",
)
workflow = require(
    ".github/workflows/frontend_release_gate.yml",
    "runs-on: ubuntu-24.04",
    "PERFORMANCE_CONTROL_SHA:",
    "PERFORMANCE_CONTROL_REPORT:",
    "PERFORMANCE_SESSION_ID:",
    "- name: Measure same-environment performance control",
    "- name: Validate same-environment performance control",
    "validate-control",
    'control_checkout_helper="${RUNNER_TEMP}/sce-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}-performance-control-checkout.sh"',
    'cp scripts/ci/frontend_performance_control_checkout.sh "${control_checkout_helper}"',
    'bash "${control_checkout_helper}" prepare "${CHECKOUT_SHA}" "${control_sha}"',
    'bash "${control_checkout_helper}" restore "${CHECKOUT_SHA}"',
    "DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON",
    "DELIVERY_HARDENING_CONTROL_SHA",
    "SC_FRONTEND_RELEASE_CONTROL_SHA",
    "artifacts/frontend-delivery-hardening/control/performance.json",
    "- name: Run bounded frontend performance gate",
    "- name: Run the single authoritative frontend release command",
    "PERFORMANCE_COMMAND_OUTCOME",
    "SC_REUSE_RELEASE_PERFORMANCE: '1'",
    "artifacts/frontend-delivery-hardening/attempts/**/performance.json",
    "artifacts/frontend-delivery-hardening/attempts/**/attempt-execution.json",
    "steps.performance.outcome != 'skipped'",
)
forbid(
    ".github/workflows/frontend_release_gate.yml",
    "self-hosted",
    '"huawei"',
    "fromJSON('[\"self-hosted\"",
    'git -c advice.detachedHead=false switch --detach "${control_sha}"',
    'bash scripts/ci/frontend_performance_control_checkout.sh prepare',
    'bash scripts/ci/frontend_performance_control_checkout.sh restore',
)
require(
    "scripts/ci/frontend_performance_control_checkout.sh",
    "prepare_base_with_candidate_harness()",
    "restore_candidate()",
    "load_candidate_harness()",
    "verify_candidate_harness()",
    "frontend_performance_harness.paths",
    "path is outside the frontend performance harness",
    "installed performance harness differs from candidate",
)
if workflow.index("- name: Measure same-environment performance control") > workflow.index(
    "- name: Run bounded frontend performance gate"
):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL the base performance control "
        "must run before the candidate performance gate"
    )
if workflow.index("- name: Validate same-environment performance control") > workflow.index(
    "- name: Run bounded frontend performance gate"
):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL the base performance control "
        "must be validated before the candidate performance gate"
    )
if workflow.index("- name: Run bounded frontend performance gate") > workflow.index(
    "- name: Run the single authoritative frontend release command"
):
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL the performance-only gate "
        "must run before the remaining authoritative release command"
    )
forbid(
    "frontend/apps/web/src/pages/ContractFormRoute.vue",
    ':key="routeIdentity"',
    "useRoute()",
)
require(
    "frontend/apps/web/src/pages/ContractPageRoute.vue",
    "const ownSceneKey = resolveScenePageKey(route.params.sceneKey);",
    "route.name !== 'page' || resolveScenePageKey(route.params.sceneKey) !== ownSceneKey",
    "const loadedIdentity = ref('');",
    "if (identityKey !== loadedIdentity.value || !bootstrap.value) reload();",
    "if (!revalidate && reusable && loadedIdentity.value === identity.key && bootstrap.value)",
)
forbid(
    "frontend/apps/web/src/pages/ContractPageRoute.vue",
    "() => route.fullPath,\n  () => { void loadPageContract(); }",
)

delivery_hardening_browser = require(
    "scripts/verify/frontend_delivery_hardening_browser.mjs",
    "performanceReport.scenarios.company_switch = stats(switchSamples);",
    "const projectIntake = await measureProjectIntake(browser, PROJECT_MANAGER_LOGIN, PERF_RUNS);",
    "[verify.frontend.delivery_hardening.performance_baseline] CAPTURED",
    "noEagerCandidateSurfaces.has(surface.name)",
    "surface eagerly enumerated construction.contract relation candidates",
)
if delivery_hardening_browser.index("performanceReport.scenarios.company_switch = stats(switchSamples);") > delivery_hardening_browser.index("[verify.frontend.delivery_hardening.performance_baseline] CAPTURED"):
    raise SystemExit("[frontend_delivery_hardening_guard] FAIL baseline capture must include company-switch samples")

MODEL_SPECIFIC_SELECTOR_RE = re.compile(r"\.(?:project|contract|settlement|payment)[-_][\w-]+\s*\{")

_base_source_cache: dict[str, str] = {}


def _base_frontend_source(path: str) -> str:
    """The base revision of a frontend path, or an empty string when absent."""
    if path not in _base_source_cache:
        result = subprocess.run(
            ["git", "show", f"origin/main:{path}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        _base_source_cache[path] = result.stdout if result.returncode == 0 else ""
    return _base_source_cache[path]


diff = subprocess.run(
    ["git", "diff", "--unified=0", "origin/main", "--", "frontend/apps/web/src"],
    cwd=ROOT,
    check=True,
    capture_output=True,
    text=True,
).stdout
added_parts: list[str] = []
# A re-organized rule prints a shared selector list as one removed and one
# added line, so a selector that already exists on the base revision can be
# reported as "added" without any new styling being introduced. The hardening
# rule is about selectors that are new to the product, so novelty is decided
# against the base revision rather than against the diff shape.
new_model_selectors: list[str] = []
current_path: str | None = None
for line in diff.splitlines():
    if line.startswith("+++ b/"):
        current_path = line[6:]
        continue
    if line.startswith("+") and not line.startswith("+++"):
        # Token v1 source files are the colour/radius authority; their literal
        # values are legitimate, not business hard-coding.
        if current_path and current_path.startswith("frontend/apps/web/src/styles/tokens/"):
            continue
        added_parts.append(line[1:])
        if not current_path:
            continue
        matches = list(MODEL_SPECIFIC_SELECTOR_RE.finditer(line[1:]))
        if not matches:
            continue
        base_source = _base_frontend_source(current_path)
        for match in matches:
            selector = match.group(0).rstrip().rstrip("{").rstrip()
            if not re.search(re.escape(selector) + r"(?![\w-])", base_source):
                new_model_selectors.append(f"{current_path}: {selector}")
added = "\n".join(added_parts)
added_code = re.sub(r"/\*.*?\*/", "", added, flags=re.S)
added_code = re.sub(r"<!--.*?-->", "", added_code, flags=re.S)
added_code = re.sub(r"(?<!:)//[^\n]*", "", added_code)
added_code = re.sub(r"\b(?:PR|Issue|issue)\s+#[0-9a-fA-F]{3,8}\b", "", added_code)
for label, pattern in {
    "hard-coded color": r"#[0-9a-fA-F]{3,8}\b|rgba?\(",
    "page inline style": r"\sstyle=\"",
}.items():
    if re.search(pattern, added_code):
        raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL new {label}")
if new_model_selectors:
    raise SystemExit(
        "[frontend_delivery_hardening_guard] FAIL new model-specific CSS "
        + ", ".join(sorted(set(new_model_selectors)))
    )

writers = []
for path in SRC.rglob("*"):
    if path.suffix not in {".ts", ".vue"}:
        continue
    source = path.read_text(encoding="utf-8")
    if "document.title" in source.replace("previewWindow.document.title", ""):
        writers.append(path.relative_to(SRC).as_posix())
if writers != ["App.vue"]:
    raise SystemExit(f"[frontend_delivery_hardening_guard] FAIL document.title writers={writers}")

print("[frontend_delivery_hardening_guard] PASS error_state_authority=P0 title_writers=1 async_epoch=enabled axe=4.10.2")
