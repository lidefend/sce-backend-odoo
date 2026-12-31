#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import importlib.util
import json
import re
import sys
import argparse
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
VIEWS_DIR = ROOT / "frontend/apps/web/src/views"
APP_SHELL = ROOT / "frontend/apps/web/src/layouts/AppShell.vue"
MENU_TREE = ROOT / "frontend/apps/web/src/components/MenuTree.vue"
ROUTER = ROOT / "frontend/apps/web/src/router/index.ts"
FRONTEND_SRC = ROOT / "frontend/apps/web/src"
CONTRACT_FORM_ROUTE = ROOT / "frontend/apps/web/src/pages/ContractFormRoute.vue"
CONTRACT_PAGE_ROUTE = ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue"

REPORT_JSON = ROOT / "artifacts/backend/frontend_page_contract_boundary_report.json"
REPORT_MD = ROOT / "docs/audit/frontend_page_contract_boundary_report.md"
WORKSPACE_HOME_BUILDER = ROOT / "addons/smart_core/core/workspace_home_contract_builder.py"
PAGE_CONTRACTS_BUILDER = ROOT / "addons/smart_core/core/page_contracts_builder.py"
CONFIGURATION_FACT_FILES = (
    ROOT / "addons/smart_construction_core/views/support/enterprise_initialization_views.xml",
    ROOT / "addons/smart_construction_scene/views/enterprise_scenario_activation_views.xml",
)
PRODUCT_SCENARIO_VIEWS = ROOT / "addons/smart_construction_core/views/support/product_scenario_views.xml"
PRODUCT_MENU_COMPLETION = ROOT / "addons/smart_construction_core/views/menu_product_contract_completion_v1.xml"
PRODUCT_SCENARIO_MENU_MIGRATION = ROOT / "addons/smart_construction_core/migrations/17.0.0.199/pre-migrate.py"
FORMAL_PRODUCT_MENU_POLICY = ROOT / "scripts/verify/baselines/formal_business_product_menu_policy_v1.json"
NAVIGATION_ENTRY_TARGET = ROOT / "addons/smart_core/core/navigation_entry_target.py"
SCENARIO_BUSINESS_MENU_XMLID = (
    "smart_construction_core.menu_sc_product_scenario_business_config"
)

_navigation_entry_target_spec = importlib.util.spec_from_file_location(
    "sce_page_contract_navigation_entry_target",
    NAVIGATION_ENTRY_TARGET,
)
_navigation_entry_target = importlib.util.module_from_spec(
    _navigation_entry_target_spec
)
_navigation_entry_target_spec.loader.exec_module(_navigation_entry_target)
build_web_surface_entry_target = (
    _navigation_entry_target.build_web_surface_entry_target
)

PRODUCT_ROUTE_NAME = re.compile(r"\bname\s*:\s*['\"](?:action|model-form|record|scene)['\"]")
LEGACY_PRODUCT_PATH = re.compile(r"['\"`]/(?:a|f|r)/")
SCENE_HOME_PATH = re.compile(r"['\"`]/s/")
SCENE_HOME_ALLOWED_FILES = {
    "router/index.ts",
    "stores/session.ts",
    "app/resolvers/sceneRegistry.ts",
    "app/action_runtime/useActionViewActionMetaRuntime.ts",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _check_required(text: str, tokens: list[str], scope: str, errors: list[str]) -> None:
    for token in tokens:
        if token not in text:
            errors.append(f"{scope}: missing token: {token}")


def _check_forbidden(text: str, tokens: list[str], scope: str, errors: list[str]) -> None:
    for token in tokens:
        if token in text:
            errors.append(f"{scope}: forbidden token present: {token}")


def _field_text(record: ET.Element, field_name: str) -> str:
    field = next(
        (
            item
            for item in record.findall("field")
            if item.get("name") == field_name
        ),
        None,
    )
    return str((field.text if field is not None else "") or "").strip()


def _check_scene_page_recovery(text: str, scope: str, errors: list[str]) -> None:
    _check_required(
        text,
        [
            "loadSceneContractV2(identity.sceneKey, identity.options)",
            "buildStatusError(error,",
            "if (!bootstrap.value) routeError.value = facts;",
        ],
        scope,
        errors,
    )
    panel = re.search(r"<StatusPanel\b[^>]*>", text)
    _check_required(
        panel.group() if panel else "",
        [
            'v-else-if="routeError"',
            'variant="error"',
            ':error-code="routeError.code"',
            ':reason-code="routeError.reasonCode"',
            ':retryable="routeError.retryable"',
            ':on-retry="reload"',
        ],
        scope,
        errors,
    )


def _check_single_product_page_ingress(errors: list[str]) -> None:
    for path in sorted(FRONTEND_SRC.rglob("*")):
        if not path.is_file() or path.suffix not in {".ts", ".vue"}:
            continue
        relative = path.relative_to(FRONTEND_SRC).as_posix()
        if (
            relative.startswith("components/platform-duty/")
            or relative == "app/businessScenarioNavigation.ts"
            or relative.endswith(".test.ts")
        ):
            continue
        text = _read(path)
        if PRODUCT_ROUTE_NAME.search(text):
            errors.append(
                f"{path.relative_to(ROOT).as_posix()}: product pages must target route name 'page', "
                "not action/model-form/record/scene"
            )
        if LEGACY_PRODUCT_PATH.search(text):
            errors.append(
                f"{path.relative_to(ROOT).as_posix()}: legacy /a, /f or /r product route is forbidden"
            )
        if relative not in SCENE_HOME_ALLOWED_FILES and SCENE_HOME_PATH.search(text):
            errors.append(
                f"{path.relative_to(ROOT).as_posix()}: /s is reserved for role-home shell routes; "
                "business pages must use /p/:sceneKey"
            )


def _check_configuration_fact_boundaries(errors: list[str]) -> None:
    """Configuration facts execute native facts; scene composition is not a target."""
    parsed: dict[Path, ET.Element] = {}
    for path in CONFIGURATION_FACT_FILES:
        scope = path.relative_to(ROOT).as_posix()
        text = _read(path)
        if not text:
            errors.append(f"{scope}: unreadable")
            continue
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            errors.append(f"{scope}: invalid XML: {exc}")
            continue
        parsed[path] = root
        for token in ("sc_web_route", "/s/"):
            if token in text:
                errors.append(f"{scope}: configuration facts may not reference scene route token {token}")
        for record in root.iter("record"):
            if record.get("model") == "ir.actions.act_url":
                errors.append(
                    f"{scope}: configuration facts may not declare URL actions ({record.get('id')})"
                )

    initialization = _read(CONFIGURATION_FACT_FILES[0])
    if "%(action_sc_product_scenario)d" in initialization:
        errors.append(
            "enterprise initialization: business-scenario configuration must not target the global definition action"
        )

    activation = parsed.get(CONFIGURATION_FACT_FILES[1])
    if activation is not None:
        action = next(
            (
                record
                for record in activation.iter("record")
                if record.get("id") == "action_sc_enterprise_scenario_activation"
            ),
            None,
        )
        if action is None or action.get("model") != "ir.actions.act_window":
            errors.append(
                "enterprise scenario activation must be declared as an ir.actions.act_window fact"
            )
        if not any(
            record.get("id") == "view_sc_enterprise_initialization_form_scenario_enablement"
            and any(
                field.get("name") == "inherit_id"
                and field.get("ref") == "smart_construction_core.view_sc_enterprise_initialization_form"
                for field in record.findall("field")
            )
            and any(
                field.get("name") == "active" and field.get("eval") == "False"
                for field in record.findall("field")
            )
            for record in activation.iter("record")
        ):
            errors.append(
                "the retired scenario activation view must stay inactive on existing installations"
            )


def _check_product_scenario_menu_target(errors: list[str]) -> None:
    """The published menu opens company activation, not product definitions."""
    scenario_views = _read(PRODUCT_SCENARIO_VIEWS)
    menu_completion = _read(PRODUCT_MENU_COMPLETION)
    menu_migration = _read(PRODUCT_SCENARIO_MENU_MIGRATION)
    if not scenario_views or not menu_completion or not menu_migration:
        errors.append("product scenario menu configuration is unreadable")
        return
    for token in (
        "menu_sc_product_scenario_business_config",
        "SET noupdate = false",
    ):
        if token not in menu_migration:
            errors.append(
                f"the one-time protected-menu migration is missing `{token}`"
            )
    if (
        "reconcile_business_scope_menu_target" in scenario_views
        or "reconcile_business_scope_menu_target" in menu_completion
    ):
        errors.append(
            "do not add a parallel runtime action-reconciliation mechanism"
        )
    try:
        scenario_root = ET.fromstring(scenario_views)
        completion_root = ET.fromstring(menu_completion)
        activation_root = ET.fromstring(_read(CONFIGURATION_FACT_FILES[1]))
    except ET.ParseError as exc:
        errors.append(f"product scenario menu XML is invalid: {exc}")
        return

    company_action = next(
        (
            record
            for record in scenario_root.iter("record")
            if record.get("id") == "action_sc_product_scenario_business_scope"
        ),
        None,
    )
    definition_action = next(
        (
            record
            for record in scenario_root.iter("record")
            if record.get("id") == "action_sc_product_scenario"
        ),
        None,
    )
    if company_action is None or company_action.get("model") != "ir.actions.act_window":
        errors.append("the company business-scope action declaration is missing")
        native_scope_target = None
    else:
        try:
            projected_target = build_web_surface_entry_target(
                _field_text(company_action, "context")
            )
        except ValueError as exc:
            errors.append(
                "the company business-scope action context cannot be projected: "
                f"{exc}"
            )
            native_scope_target = None
        else:
            native_scope_target = (
                projected_target
                if projected_target.get("type") == "admin_surface"
                and projected_target.get("surface")
                and projected_target.get("route")
                else None
            )
        if native_scope_target is None:
            errors.append(
                "the Business Scenarios menu action must declare a resolvable "
                "sc_web_surface from the shared navigation projection"
            )
    if definition_action is None:
        errors.append("the independent product scenario-definition action is missing")
    else:
        model = next(
            (
                field.text or ""
                for field in definition_action.findall("field")
                if field.get("name") == "res_model"
            ),
            "",
        )
        view_mode = next(
            (
                field.text or ""
                for field in definition_action.findall("field")
                if field.get("name") == "view_mode"
            ),
            "",
        )
        if model != "sc.product.scenario" or view_mode != "tree,form":
            errors.append(
                "product scenario-definition maintenance must remain an independent model action"
            )

    menu_declarations = []
    for scope, root in (
        (PRODUCT_SCENARIO_VIEWS.relative_to(ROOT).as_posix(), scenario_root),
        (PRODUCT_MENU_COMPLETION.relative_to(ROOT).as_posix(), completion_root),
    ):
        for node in root.iter():
            xmlid = node.get("id")
            if xmlid != "menu_sc_product_scenario_business_config":
                continue
            if node.tag == "menuitem" or (
                node.tag == "record" and node.get("model") == "ir.ui.menu"
            ):
                menu_declarations.append((scope, node))
    if len(menu_declarations) != 1:
        errors.append(
            "the published Business Scenarios menu must have one native "
            "declaration, got "
            + ", ".join(scope for scope, _node in menu_declarations)
        )
    elif menu_declarations[0][0] != PRODUCT_MENU_COMPLETION.relative_to(ROOT).as_posix():
        errors.append(
            "the published Business Scenarios menu must be declared by the "
            "complete product-menu surface"
        )
    else:
        action = str(menu_declarations[0][1].get("action") or "")
        if not action.endswith("action_sc_product_scenario_business_scope"):
            errors.append(
                "published Business Scenarios menu still targets "
                f"{action or '<empty>'}"
            )

    compatibility_menu = next(
        (
            node
            for node in activation_root.iter("menuitem")
            if node.get("id") == "menu_sc_enterprise_business_scope"
        ),
        None,
    )
    if compatibility_menu is None:
        errors.append(
            "the historical scene-owned business-center menu identity is missing"
        )
    elif compatibility_menu.get("active") != "False":
        errors.append(
            "the historical scene-owned business-center menu must remain hidden "
            "so the published product menu is the only user-facing entry"
        )

    enterprise_scope_chain = (
        (
            ROUTER,
            "path: '/admin/enterprise-initialization/business-scope'",
        ),
        (
            ROUTER,
            "import('../views/EnterpriseInitializationView.vue')",
        ),
        (
            FRONTEND_SRC / "views/EnterpriseInitializationView.vue",
            "<ScenarioActivationPanel",
        ),
        (
            FRONTEND_SRC / "components/scene/ScenarioActivationPanel.vue",
            "useScenarioActivation",
        ),
        (
            FRONTEND_SRC / "composables/useScenarioActivation.ts",
            "intent: 'scenario.activation.set'",
        ),
    )
    for path, token in enterprise_scope_chain:
        if token not in _read(path):
            errors.append(
                "enterprise business-scope route must reach the scene "
                f"activation view; missing {token!r} in {path.relative_to(ROOT)}"
            )

    policy_text = _read(FORMAL_PRODUCT_MENU_POLICY)
    try:
        policy = json.loads(policy_text)
    except (TypeError, ValueError) as exc:
        errors.append(f"formal product menu policy is unreadable: {exc}")
        return
    published_rows = [
        menu
        for product in policy.get("products") or []
        if isinstance(product, dict)
        for group in product.get("menu_groups") or []
        if isinstance(group, dict)
        for menu in group.get("menus") or []
        if isinstance(menu, dict)
        and menu.get("menu_xmlid") == SCENARIO_BUSINESS_MENU_XMLID
    ]
    if not published_rows:
        errors.append(
            "formal product menu policy does not publish the Business Scenarios menu"
        )
        return
    if native_scope_target is None:
        return
    for row in published_rows:
        target = row.get("entry_target")
        if target != native_scope_target:
            errors.append(
                "formal product menu policy must preserve the native Business "
                "Scenarios action projection without maintaining a second value: "
                f"expected {native_scope_target!r}, got {target!r}"
            )


def _check_contract_driven_scenario_browser_navigation(errors: list[str]) -> None:
    """Browser navigation must consume published menu and route identities."""
    for root in (
        ROOT / "scripts/dev",
        ROOT / "scripts/verify",
        ROOT / "frontend/apps/web/scripts",
    ):
        for path in sorted(root.rglob("*.mjs")):
            if not any(
                marker in path.name
                for marker in ("browser", "probe", "journey")
            ):
                continue
            script = _read(path)
            if SCENARIO_BUSINESS_MENU_XMLID not in script:
                continue
            scope = path.relative_to(ROOT).as_posix()
            for token in (
                "targetByMenuXmlid(",
                "releasedEntryMatchesUrl(",
                "data-navigation-menu-id=",
                "data-navigation-action-id=",
                "data-navigation-key=",
                ".navigation-node__label",
            ):
                if token not in script:
                    errors.append(
                        f"{scope}: Business Scenarios browser navigation must "
                        f"consume `{token}` from the published contract"
                    )
            for pattern, description in (
                (
                    re.compile(r"getByText\(\s*['\"]业务场景['\"]"),
                    "visible label lookup",
                ),
                (
                    re.compile(r"data-navigation-label\s*=\s*['\"]业务场景['\"]"),
                    "label-derived navigation selector",
                ),
            ):
                if pattern.search(script):
                    errors.append(
                        f"{scope}: Business Scenarios browser navigation uses "
                        f"{description}; use published menu_id, action_id, key "
                        "and route identities"
                    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true", help="Validate without regenerating reports")
    args = parser.parse_args()
    errors: list[str] = []
    scanned: list[str] = []
    _check_configuration_fact_boundaries(errors)
    _check_product_scenario_menu_target(errors)
    _check_contract_driven_scenario_browser_navigation(errors)
    _check_single_product_page_ingress(errors)

    view_files = sorted(VIEWS_DIR.glob("*.vue"))
    expected_views = {
        "AccountActivationView.vue",
        "ActionView.vue",
        "ActionViewShell.vue",
        "ApiKeyManagementView.vue",
        "ApprovalView.vue",
        "AccessDeniedView.vue",
        "BusinessConfigSurfaceView.vue",
        "EnterpriseInitializationView.vue",
        "HomeView.vue",
        "LoginView.vue",
        "MenuConfigView.vue",
        "MenuView.vue",
        "MyCapabilitiesView.vue",
        "MyWorkView.vue",
        "NotFoundView.vue",
        "PlaceholderView.vue",
        "PasswordRecoveryView.vue",
        "PlatformCapabilityExplorerView.vue",
        "PlatformDutyView.vue",
        "ReleaseOperatorView.vue",
        "RouteErrorView.vue",
        "SceneHealthView.vue",
        "ScenePackagesView.vue",
        "UsageAnalyticsView.vue",
        "WorkbenchView.vue",
    }
    actual_views = {path.name for path in view_files}
    missing_views = sorted(expected_views - actual_views)
    extra_views = sorted(actual_views - expected_views)
    if missing_views:
        errors.append(f"views missing from boundary matrix: {', '.join(missing_views)}")
    if extra_views:
        errors.append(f"new views not yet covered by boundary matrix: {', '.join(extra_views)}")

    router_text = _read(ROUTER)
    if not router_text:
        errors.append("router missing: frontend/apps/web/src/router/index.ts")
    else:
        _check_required(
            router_text,
            [
                "component: () => import('../views/HomeView.vue')",
                "component: () => import('../views/ActionViewShell.vue')",
                "component: () => import('../pages/ContractPageRoute.vue')",
                "path: '/p/:sceneKey', name: 'page'",
            ],
            "router/index.ts",
            errors,
        )
        _check_forbidden(
            router_text,
            [
                "component: ModelFormPage",
                "component: ModelListPage",
                "path: '/a/:actionId'",
                "path: '/f/:model/:id'",
                "path: '/r/:model/:id'",
                "path: '/s/:sceneKey'",
            ],
            "router/index.ts",
            errors,
        )
        _check_required(
            _read(CONTRACT_PAGE_ROUTE),
            [
                "loadSceneContractV2",
                "providePageContractBootstrap",
                "resolveScenePageView",
                "<ActionView ",
                "<ContractFormPage",
            ],
            "pages/ContractPageRoute.vue",
            errors,
        )
        _check_forbidden(
            _read(CONTRACT_PAGE_ROUTE),
            [
                "name: 'action'",
                "name: 'model-form'",
                "name: 'record'",
                "/a/",
                "/f/",
                "/r/",
            ],
            "pages/ContractPageRoute.vue",
            errors,
        )

    global_forbidden_tokens = [
        "config/scenesCore",
        "config/scenes'",
        'config/scenes"',
        "path: '/projects'",
        "path: '/projects/:id'",
        "demoSummarySeed",
        "mode = ref<'live' | 'demo'>",
        "fetchCoreMetrics(",
    ]

    page_contract_exempt_views = {
        "AccessDeniedView.vue",
        "ApiKeyManagementView.vue",
        "HomeView.vue",
        "NotFoundView.vue",
        "ActionViewShell.vue",
        "MyWorkView.vue",
        "MyCapabilitiesView.vue",
        "PlatformDutyView.vue",
        "RouteErrorView.vue",
        # Standalone business-scope route backed by the scenario activation contract.
        "EnterpriseInitializationView.vue",
    }

    # A view may keep its extracted parts in a companion module directory of the
    # same name. The page contract must still be consumed inside that boundary,
    # so the directory counts as part of the view's scope instead of widening the
    # check to unrelated modules.
    view_module_scopes = {
        "BusinessConfigSurfaceView.vue": "businessConfigSurface",
    }

    for view in view_files:
        text = _read(view)
        rel = view.relative_to(ROOT).as_posix()
        scanned.append(rel)
        if not text:
            errors.append(f"{rel}: unreadable")
            continue
        companion_scope = view_module_scopes.get(view.name)
        companion_text = ""
        if companion_scope:
            companion_dir = VIEWS_DIR / companion_scope
            if not companion_dir.is_dir():
                errors.append(f"{rel}: missing companion module directory: {companion_scope}")
            else:
                companion_text = "".join(
                    _read(path)
                    for path in sorted([*companion_dir.glob("*.vue"), *companion_dir.glob("*.ts")])
                )
        if (
            "usePageContract(" not in text
            and "usePageContract(" not in companion_text
            and view.name not in page_contract_exempt_views
        ):
            errors.append(f"{rel}: missing token: usePageContract(")
        _check_forbidden(text, global_forbidden_tokens, rel, errors)
        if view.name != "ActionView.vue":
            _check_forbidden(text, ["listRecords("], rel, errors)

    per_view_required = {
        "EnterpriseInitializationView.vue": [
            "import ScenarioActivationPanel from '../components/scene/ScenarioActivationPanel.vue';",
            "<ScenarioActivationPanel />",
        ],
        "MyCapabilitiesView.vue": [
            "import { useMyCapabilities } from '../composables/myCapabilities/useMyCapabilities';",
            "= useMyCapabilities();",
        ],
        "PlatformDutyView.vue": [
            "import PlatformDutyPanel from '../components/platform-duty/PlatformDutyPanel.vue';",
            "<PlatformDutyPanel />",
            'data-semantic-component="PlatformDutyView"',
        ],
        "PlatformCapabilityExplorerView.vue": [
            "const pageContract = usePageContract('platform_capability_explorer');",
            "pageText('title', '')",
            "pageSectionEnabled('header', true)",
            "pageSectionEnabled('metrics', true)",
            "pageSectionEnabled('filters', true)",
            "pageSectionEnabled('catalog', true)",
            "pageSectionEnabled('detail', true)",
        ],
        "ApiKeyManagementView.vue": [
            "data-evidence-sensitive=\"api_key\"",
            "data-secret-display=\"once\"",
            "createAuthCredential(",
            "rotateAuthCredential(",
            "revokeAuthCredential(",
            "clearOneTimeSecret();",
            "resetSensitiveInputs();",
        ],
        "LoginView.vue": [
            "await session.loadAppInit();",
            "session.resolveLandingPath('/')",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('card', true)",
            "pageSectionEnabled('form', true)",
        ],
        "AccountActivationView.vue": [
            "const pageContract = usePageContract('account_activation');",
            "= usePublishedPageHeaderActions({",
            "pageSectionEnabled('card', true)",
            "pageSectionEnabled('code_form', true)",
            "pageSectionEnabled('password_form', true)",
            "pageSectionEnabled('success', true)",
            "executeHeaderAction(action.key)",
        ],
        "PasswordRecoveryView.vue": [
            "const pageContract = usePageContract('password_recovery');",
            "= usePublishedPageHeaderActions({",
            "pageSectionEnabled('card', true)",
            "pageSectionEnabled('message', true)",
            "pageSectionEnabled('support', true)",
            "executeHeaderAction(action.key)",
        ],
        "HomeView.vue": [
            "import WorkspaceHome from '../components/role-home/WorkspaceHome.vue';",
            "<WorkspaceHome />",
        ],
        "MenuView.vue": [
            "resolveMenuAction(",
            "evaluateCapabilityPolicy(",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('status_loading', true)",
            "pageSectionEnabled('status_error', true)",
        ],
        "PlaceholderView.vue": [
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('card', true)",
        ],
        "ActionView.vue": [
            "pageSectionEnabled(",
            "const pageSectionStyle = pageContract.sectionStyle;",
            "const pageSectionTagIs = pageContract.sectionTagIs;",
            "pageSectionEnabled('quick_filters', true)",
            "pageSectionEnabled('quick_actions', false)",
            "useActionViewLoadFacadeRuntime({",
            "useActionViewSectionRuntime({",
            "useActionViewSurfaceIntentRuntime({",
        ],
        "ApprovalView.vue": [
            "fetchApprovals", "MyWorkApprovalWorkspace", "current.target.work_item_origin",
            "workspace.presentation.title", "current.steps", "afterDecision",
        ],
        "MyWorkView.vue": [
            "fetchMyWorkSummary",
            "MyWorkApprovalWorkspace",
            "StatusPanel",
            "result.product_workspace",
        ],
        "WorkbenchView.vue": [
            "diagnostic-only surface",
            "pageText('message_act_unsupported_type'",
            "pageText('message_capability_missing'",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('header', true)",
            "pageSectionEnabled('status_panel', true)",
            "pageSectionEnabled('tiles', true)",
            "pageSectionEnabled('hud_details', true)",
        ],
        "SceneHealthView.vue": [
            "fetchSceneHealth",
            "governanceSetChannel",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionOpenDefault(",
            "pageSectionTagIs(",
            "pageSectionEnabled('header', true)",
            "pageSectionEnabled('governance', true)",
            "pageSectionOpenDefault('details_resolve_errors', true)",
        ],
        "ScenePackagesView.vue": [
            "scenePackageImport",
            "scenePackageExport",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('installed_packages', true)",
            "pageSectionEnabled('import_package', true)",
            "pageSectionEnabled('export_package', true)",
        ],
        "UsageAnalyticsView.vue": [
            "fetchUsageReport",
            "exportUsageCsv",
            "pageSectionEnabled(",
            "pageSectionStyle(",
            "pageSectionTagIs(",
            "pageSectionEnabled('header', true)",
            "pageSectionEnabled('tables_top', true)",
            "pageSectionEnabled('tables_role_user', true)",
        ],
    }
    if not re.search(
        r"path:\s*'/admin/enterprise-initialization',\s*redirect:\s*\{\s*"
        r"name:\s*'page',\s*params:\s*\{\s*sceneKey:\s*"
        r"'entry\.smart_construction_core\.menu_sc_enterprise_initialization'\s*\}",
        _read(ROUTER),
    ):
        errors.append(
            "Enterprise settings must use the native scene through the product page route"
        )
    per_view_forbidden = {
        "EnterpriseInitializationView.vue": [
            "EnterpriseReadinessPanel",
            "EnterpriseInitializationPanel",
            "enterprise.initialization.catalog.get",
        ],
        "HomeView.vue": [
            "return '审核付款申请';",
            "return '查看合同异常';",
            "return '处理风险事项';",
            "return '确认变更事项';",
            "return '处理任务';",
            "return '查看详情';",
            "return '→ 0%';",
            "`T-${idx + 1}`",
            "includesAny(text, ['付款', '支付', 'approval', '审批'])",
            "includesAny(text, ['合同', 'contract'])",
            "includesAny(text, ['风险', 'risk'])",
            "includesAny(text, ['变更', 'change'])",
            "includesAny(text, ['逾期', '任务', 'todo'])",
            "includesAny(mergeText, ['payment', '付款', '支付', 'approval', '审批'])",
            "includesAny(mergeText, ['contract', '合同'])",
            "includesAny(mergeText, ['risk', '风险', '预警'])",
            "includesAny(mergeText, ['change', '变更'])",
            "includesAny(mergeText, ['task', '任务', 'todo', '待办'])",
        ],
        "ActionView.vue": [
            "if (key.includes('risk') || key.includes('风险')) return 'risk';",
            "if (key.includes('contract') || key.includes('合同')) return 'contract';",
            "if (key.includes('cost') || key.includes('成本')) return 'cost';",
            "if (key.includes('project') || key.includes('项目')) return 'project';",
            "const basic = all.filter((item) => /创建|保存|submit|create|save/i.test(item.label));",
            "const workflow = all.filter((item) => /阶段|审批|workflow|transition/i.test(item.label));",
            "const drilldown = all.filter((item) => /查看|列表|看板|open|view/i.test(item.label));",
            "pick(['title', 'name', '风险', '事项'])",
            "pick(['amount_total', 'contract_amount', '金额', '合同额'])",
            "pick(['cost', '执行率', 'rate'])",
            "pick(['title', 'name', '项目'])",
        ],
    }
    for name, tokens in per_view_required.items():
        target = VIEWS_DIR / name
        text = _read(target)
        if not text:
            errors.append(f"missing file: {target.relative_to(ROOT).as_posix()}")
            continue
        _check_required(text, tokens, target.relative_to(ROOT).as_posix(), errors)
    for name, tokens in per_view_forbidden.items():
        target = VIEWS_DIR / name
        text = _read(target)
        if not text:
            errors.append(f"missing file: {target.relative_to(ROOT).as_posix()}")
            continue
        _check_forbidden(text, tokens, target.relative_to(ROOT).as_posix(), errors)

    app_shell_text = _read(APP_SHELL)
    menu_tree_text = _read(MENU_TREE)
    if not app_shell_text:
        errors.append("missing file: frontend/apps/web/src/layouts/AppShell.vue")
    else:
        _check_forbidden(
            app_shell_text,
            [
                "fixture",
            ],
            "layouts/AppShell.vue",
            errors,
        )
    if not menu_tree_text:
        errors.append("missing file: frontend/apps/web/src/components/MenuTree.vue")
    else:
        _check_forbidden(menu_tree_text, ["fixture"], "components/MenuTree.vue", errors)

    workspace_home_builder_text = _read(WORKSPACE_HOME_BUILDER)
    if not workspace_home_builder_text:
        errors.append("missing file: addons/smart_core/core/workspace_home_contract_builder.py")
    else:
        _check_required(
            workspace_home_builder_text,
            [
                '"key": "hero", "enabled": True, "tag": "header"',
                '"key": "ops", "enabled": True, "tag": "details", "open": False',
                '"key": "advice", "enabled": True, "tag": "details", "open": False',
                '"key": "scene_groups", "enabled": True, "tag": "section"',
            ],
            "workspace_home_contract_builder.py",
            errors,
        )

    page_contracts_builder_text = _read(PAGE_CONTRACTS_BUILDER)
    if not page_contracts_builder_text:
        errors.append("missing file: addons/smart_core/core/page_contracts_builder.py")
    else:
        _check_required(
            page_contracts_builder_text,
            [
                '"action": {',
                '"sections": [',
                '"key": "quick_filters"',
                '"key": "quick_actions"',
                '"key": "status_loading"',
                '"key": "status_error"',
                '"key": "status_panel"',
                '"key": "tables_top"',
                '"key": "tables_role_user"',
                '"key": "status_info"',
                '"key": "installed_packages"',
                '"key": "details_resolve_errors"',
                '"tag": "details", "open": True',
                '"record": {',
                '"key": "details_fallback"',
                '"key": "chatter"',
            ],
            "page_contracts_builder.py",
            errors,
        )

    scene_page = ROOT / "frontend/apps/web/src/pages/ContractPageRoute.vue"
    _check_scene_page_recovery(
        _read(scene_page),
        scene_page.relative_to(ROOT).as_posix(),
        errors,
    )

    report = {
        "ok": len(errors) == 0,
        "summary": {
            "checked_views": len(scanned),
            "checked_layouts": 2,
            "checked_configuration_fact_files": len(CONFIGURATION_FACT_FILES),
            "single_product_page_ingress": len(errors) == 0,
            "error_count": len(errors),
            "boundary": "all-pages-contract-driven",
        },
        "scanned": scanned,
        "errors": errors,
    }
    if not args.check_only:
        REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
        REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Frontend Page Contract Boundary Report",
        "",
        f"- ok: `{report['ok']}`",
        f"- checked_views: `{report['summary']['checked_views']}`",
        f"- checked_layouts: `{report['summary']['checked_layouts']}`",
        f"- boundary: `{report['summary']['boundary']}`",
        f"- error_count: `{report['summary']['error_count']}`",
        "",
        "## Scanned Views",
    ]
    for item in scanned:
        lines.append(f"- `{item}`")
    lines.extend(["", "## Configuration Fact Files"])
    for path in CONFIGURATION_FACT_FILES:
        lines.append(f"- `{path.relative_to(ROOT).as_posix()}`")
    if errors:
        lines.extend(["", "## Errors"])
        lines.extend([f"- {err}" for err in errors])
    if not args.check_only:
        REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
        REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if not args.check_only:
        print(str(REPORT_MD))
        print(str(REPORT_JSON))
    if errors:
        print("[frontend_page_contract_boundary_guard] FAIL")
        for err in errors:
            print(err)
        return 1
    print("[frontend_page_contract_boundary_guard] PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
