#!/usr/bin/env python3
"""Guard web contract API migration to Unified Page Contract v2."""

from __future__ import annotations

import sys
from pathlib import Path

from js_contract_consumer_markers import has_contract_page_info_view_type_access


ROOT = Path(__file__).resolve().parents[2]
WEB_CONTRACT_API = ROOT / "frontend/apps/web/src/api/contract.ts"
WEB_CONTRACT_CLIENT = ROOT / "frontend/apps/web/src/app/contracts/v2/client.ts"
WEB_CONTRACT_V2 = ROOT / "frontend/apps/web/src/app/contracts/unifiedPageContractV2.ts"
WEB_ACTION_SHAPE = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewContractShapeRuntime.ts"
WEB_FILTER_COMPUTED = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewFilterComputedRuntime.ts"
WEB_FIELD_FILTER = ROOT / "frontend/apps/web/src/app/runtime/actionViewFieldFilterRuntime.ts"
WEB_ACTION_TOOLBAR = ROOT / "frontend/apps/web/src/components/action/ActionSurfaceToolbar.vue"
WEB_ACTION_PRESENTATION = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewActionPresentationRuntime.ts"
WEB_ACTION_RUNTIME = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewActionRuntime.ts"
WEB_ACTION_NAV = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewNavigationRuntime.ts"
WEB_ACTION_PREFLIGHT = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewLoadPreflightRuntime.ts"
WEB_ACTION_LOAD_REQUEST = ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewLoadRequestRuntime.ts"
WEB_ACTION_META = ROOT / "frontend/apps/web/src/app/runtime/actionViewMetaRuntime.ts"
WEB_ACTION_CONTRACT_RUNTIME = ROOT / "frontend/apps/web/src/app/contractActionRuntime.ts"
WEB_V2_CONTRACT_STORE = ROOT / "frontend/apps/web/src/app/contracts/v2/store.ts"
WEB_SURFACE_CONTRACT = ROOT / "frontend/apps/web/src/app/contracts/actionViewSurfaceContract.ts"
WEB_ACTION_VIEW = ROOT / "frontend/apps/web/src/views/ActionView.vue"
WEB_NATIVE_LAYOUT = ROOT / "frontend/apps/web/src/pages/contractForm/nativeLayoutUtils.ts"
RETIRED_COMPAT_PROJECTION = ROOT / "frontend/apps/web/src/app/runtime/unifiedPageContractV2CompatProjection.ts"
RETIRED_CONTRACT_POLICIES = ROOT / "frontend/apps/web/src/app/contractPolicies.ts"


ROW_PLACEMENT_WIDGET_ID = "page.row"


def strip_js_comments(source: str) -> str:
    """Remove JavaScript comments without touching string or template literals.

    Placement words legitimately appear in explanatory comments; a raw substring
    search would treat prose as evidence and prove nothing about the code.
    """
    out: list[str] = []
    index = 0
    length = len(source)
    quote = ""
    while index < length:
        char = source[index]
        if quote:
            out.append(char)
            if char == "\\" and index + 1 < length:
                out.append(source[index + 1])
                index += 2
                continue
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
            out.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < length and source[index + 1] == "/":
            while index < length and source[index] != "\n":
                index += 1
            continue
        if char == "/" and index + 1 < length and source[index + 1] == "*":
            index += 2
            while index + 1 < length and not (source[index] == "*" and source[index + 1] == "/"):
                index += 1
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def check_row_activation_identity(nav_source: str, errors: list[str]) -> None:
    """Row activation identity must come from the declared row placement.

    The navigation runtime may only treat an action rule as row-level when the
    contract declares it on the row widget (``sourceWidgetId == 'page.row'``).

    ``targetScope`` must never be used for this decision: the backend
    ``normalize_target_scope`` collapses native placement (header / toolbar /
    smart / row) into the closed V2 target-scope vocabulary, so header actions
    also carry ``targetScope: 'page'`` and an over-broad match silently hands row
    activation to a header action.  The legacy ``row_click`` trigger is rewritten
    to ``click`` by ``normalize_trigger_type`` before the contract is decoded, so
    asserting that literal string proves nothing about row identity.
    """
    code = strip_js_comments(nav_source)
    if "resolveContractV2ActionRules" not in code:
        errors.append("web row navigation runtime must derive default row open behavior from v2 list contracts")
    if "sourceWidgetId" not in code or ROW_PLACEMENT_WIDGET_ID not in code:
        errors.append(
            "web row navigation runtime must resolve row activation from the declared row placement "
            f"(sourceWidgetId '{ROW_PLACEMENT_WIDGET_ID}')"
        )
    if "targetScope" in code:
        errors.append(
            "web row navigation runtime must not infer row activation from targetScope; "
            "normalize_target_scope collapses header and row placement into 'page'"
        )
    if "row_click" in code:
        errors.append(
            "web row navigation runtime must not test the retired 'row_click' trigger; "
            "normalize_trigger_type rewrites it to 'click' before decoding"
        )


def main() -> int:
    source = WEB_CONTRACT_API.read_text(encoding="utf-8") if WEB_CONTRACT_API.exists() else ""
    client_source = WEB_CONTRACT_CLIENT.read_text(encoding="utf-8") if WEB_CONTRACT_CLIENT.exists() else ""
    errors: list[str] = []
    if not source:
        errors.append("frontend web contract API is missing")
    if RETIRED_COMPAT_PROJECTION.exists():
        errors.append("retired Unified Page Contract V2 compatibility projection must not exist")
    if RETIRED_CONTRACT_POLICIES.exists():
        errors.append("retired ActionContract policy evaluator must not exist")
    for retired in ("adaptUnifiedPageContractV2Raw", "loadActionContractRaw", "loadModelContractRaw"):
        if retired in source:
            errors.append(f"web contract API still exposes retired projection token: {retired}")
    v2_source = WEB_CONTRACT_V2.read_text(encoding="utf-8") if WEB_CONTRACT_V2.exists() else ""
    shape_source = WEB_ACTION_SHAPE.read_text(encoding="utf-8") if WEB_ACTION_SHAPE.exists() else ""
    filter_source = WEB_FILTER_COMPUTED.read_text(encoding="utf-8") if WEB_FILTER_COMPUTED.exists() else ""
    field_filter_source = WEB_FIELD_FILTER.read_text(encoding="utf-8") if WEB_FIELD_FILTER.exists() else ""
    action_toolbar_source = WEB_ACTION_TOOLBAR.read_text(encoding="utf-8") if WEB_ACTION_TOOLBAR.exists() else ""
    action_presentation_source = WEB_ACTION_PRESENTATION.read_text(encoding="utf-8") if WEB_ACTION_PRESENTATION.exists() else ""
    action_runtime_source = WEB_ACTION_RUNTIME.read_text(encoding="utf-8") if WEB_ACTION_RUNTIME.exists() else ""
    nav_source = WEB_ACTION_NAV.read_text(encoding="utf-8") if WEB_ACTION_NAV.exists() else ""
    preflight_source = WEB_ACTION_PREFLIGHT.read_text(encoding="utf-8") if WEB_ACTION_PREFLIGHT.exists() else ""
    load_request_source = WEB_ACTION_LOAD_REQUEST.read_text(encoding="utf-8") if WEB_ACTION_LOAD_REQUEST.exists() else ""
    meta_source = WEB_ACTION_META.read_text(encoding="utf-8") if WEB_ACTION_META.exists() else ""
    contract_runtime_source = WEB_ACTION_CONTRACT_RUNTIME.read_text(encoding="utf-8") if WEB_ACTION_CONTRACT_RUNTIME.exists() else ""
    v2_store_source = WEB_V2_CONTRACT_STORE.read_text(encoding="utf-8") if WEB_V2_CONTRACT_STORE.exists() else ""
    surface_source = WEB_SURFACE_CONTRACT.read_text(encoding="utf-8") if WEB_SURFACE_CONTRACT.exists() else ""
    action_view_source = WEB_ACTION_VIEW.read_text(encoding="utf-8") if WEB_ACTION_VIEW.exists() else ""
    native_layout_source = WEB_NATIVE_LAYOUT.read_text(encoding="utf-8") if WEB_NATIVE_LAYOUT.exists() else ""
    field_schema_source = (ROOT / "frontend/apps/web/src/pages/contractForm/useRecordFormFieldSchemas.ts").read_text(encoding="utf-8")
    form_layout_source = (ROOT / "frontend/apps/web/src/pages/contractForm/useRecordFormLayout.ts").read_text(encoding="utf-8")
    form_page_source = (ROOT / "frontend/apps/web/src/pages/ContractFormPage.vue").read_text(encoding="utf-8")
    if "intent: 'ui.contract.v2'" not in client_source and 'intent: "ui.contract.v2"' not in client_source:
        errors.append("strict web contract client must request ui.contract.v2")
    if "intent: 'ui.contract'," in source or 'intent: "ui.contract",' in source:
        errors.append("web contract API must not request legacy ui.contract directly")
    if "row.fieldDescriptor || row.field_descriptor" not in v2_source:
        errors.append("web v2 widget synthesis must read semantic identity from fieldDescriptor")
    for secondary_authority in (
        "componentConfig.relationEntry",
        "componentConfig.relation_entry",
        "componentConfig.widgetOptions",
        "componentConfig.widget_options",
        "componentConfig.subview",
        "componentConfig.subView",
    ):
        if secondary_authority in v2_source:
            errors.append(
                "web v2 widget synthesis must not use componentConfig as a semantic fallback: "
                f"{secondary_authority}"
            )
    for token in (
        "loadActionContractV2",
        "loadModelContractV2",
        "loadActionUnifiedPageContractV2",
        "loadModelUnifiedPageContractV2",
    ):
        if token not in source:
            errors.append(f"web contract API missing governed v2 token: {token}")
    if "__unified_page_contract_v2" in source:
        errors.append("web contract API must not extract the retired embedded V2 envelope")
    for token in (
        "UnifiedPageContractV2",
        "resolveUnifiedPageContractV2",
        "collectUnifiedPageContractV2FieldWidgets",
        "collectUnifiedPageContractV2FieldStatus",
        "collectUnifiedPageContractV2WidgetStatus",
        "collectUnifiedPageContractV2ButtonStatus",
        "collectUnifiedPageContractV2SelectorStatus",
        "resolveUnifiedPageContractV2SelectorStatus",
        "resolveUnifiedPageContractV2GlobalStatus",
        "collectUnifiedPageContractV2ContainerStatus",
        "collectUnifiedPageContractV2FieldContainerStatus",
        "layoutContract",
        "dataContract",
        "resolveUnifiedPageContractV2PrimaryDataSource",
    ):
        if token not in v2_source:
            errors.append(f"web v2 contract runtime missing token: {token}")
    if "resolveContractV2FieldWidgets" not in shape_source:
        errors.append("web action view shape runtime must consume canonical field widgets")
    check_row_activation_identity(nav_source, errors)
    if "resolveContractV2PrimaryDataSource" not in preflight_source:
        errors.append("web load preflight runtime must consume v2 primary dataSource")
    if "resolveContractV2PrimaryDataSource" not in load_request_source or "domain_raw" not in load_request_source or "context_raw" not in load_request_source:
        errors.append("web load request runtime must merge v2 primary dataSource domain/context into api.data payload")
    if "snapshot.pageInfo.viewType" not in contract_runtime_source:
        errors.append("web view mode runtime must resolve view type from canonical pageInfo")
    if "resolveContractV2PageAccessVerdict" not in contract_runtime_source:
        errors.append("web contract action runtime must consume the single v2 page access verdict for page access/read guards")
    if (
        "resolveContractV2GlobalStatus" not in v2_store_source
        or "UNIFIED_PAGE_CONTRACT_V2_PAGE_FORBIDDEN" not in v2_store_source
        or "pageAuth === 'none'" not in v2_store_source
    ):
        errors.append("web v2 store must own the canonical globalStatus page access/read guard")
    if "collectContractV2FieldStatusByCode" not in shape_source:
        errors.append("web list shape runtime must honor v2 widget status for default column visibility")
    if "resolveContractV2SelectorStatus" not in filter_source or "isSelectorEnabled" not in filter_source:
        errors.append("web filter runtime must honor v2 selectorStatus for search/filter/group controls")
    if "found?.label || field" in filter_source:
        errors.append("web filter runtime must not expose an undeclared technical group field as a label")
    for forbidden in (
        "row?.label || row?.key",
        "raw.label || raw.string || field",
        "raw.label || field",
        "raw.key || raw.name || raw.xmlid",
        "saved_${idx + 1}",
    ):
        if forbidden in filter_source:
            errors.append(
                "web filter runtime must not derive display or saved-filter identity from undeclared text: "
                f"{forbidden}"
            )
    if (
        "resolveDeclaredSavedFilterIdentity" not in filter_source
        or "resolveDeclaredSavedFilterIdentity" not in preflight_source
    ):
        errors.append("web filter and load preflight runtimes must share the declared saved-filter id consumer")
    for forbidden in ("raw.key || raw.name || raw.xmlid", "saved_${idx + 1}"):
        if forbidden in preflight_source:
            errors.append(
                "web load preflight must not derive saved-filter route identity from display text: "
                f"{forbidden}"
            )
    for forbidden in (
        "contractSavedFilterChips.length ? contractSavedFilterChips : options.contractSavedFilterChips",
        "contractGroupByChips.length ? contractGroupByChips : options.contractGroupByChips",
    ):
        if forbidden in preflight_source:
            errors.append(
                "web load preflight must use the current contract chip set without stale-option fallback: "
                f"{forbidden}"
            )
    if "row.key || row.name" in filter_source or "raw.key || raw.name" in preflight_source:
        errors.append("web grouping must not infer field semantics from declaration key or name")
    for forbidden in ("raw.type || 'char'", "operators[0]?.value || '='"):
        if forbidden in filter_source:
            errors.append(
                "web custom filter fields must not synthesize type or operator declarations: "
                f"{forbidden}"
            )
    for forbidden in ("label: text(payload.label) || field", "text(payload.queryMode || 'domain')"):
        if forbidden in field_filter_source:
            errors.append(
                "web field-filter execution must not synthesize a label or query mode: "
                f"{forbidden}"
            )
    if "queryMode: filter.queryMode" not in field_filter_source:
        errors.append("web serialized field filters must retain the declared query mode")
    for forbidden in (
        "queryMode: field.queryMode || 'domain'",
        "found?.label || key",
        "operators?.[0]?.value || '='",
        "return [{ value: '=', label: '等于', needs_value: true }]",
    ):
        if forbidden in action_toolbar_source:
            errors.append(
                "web action toolbar must not synthesize query mode or custom group labels: "
                f"{forbidden}"
            )
    if "search.sort_options" in shape_source or "sort_options" in shape_source:
        errors.append("web list shape runtime must not consume the retired search sort_options carrier")
    if "snapshot.pageInfo.model" not in shape_source:
        errors.append("web model resolver must read canonical pageInfo.model")
    if not has_contract_page_info_view_type_access(surface_source) or "resolveContractV2ListProfile" not in surface_source:
        errors.append("web action surface contract must consume canonical pageInfo/listProfile")
    if "collectContractV2FieldStatusByCode" not in form_layout_source:
        errors.append("web contract form layout must consume canonical widget status")
    if "resolveContractV2PageAccessVerdict" not in form_page_source:
        errors.append("web contract form page must consume the single v2 page access verdict for form rights")
    if "pageAuth === 'none'" in form_page_source:
        errors.append("web contract form page must not re-derive the page access predicate")
    if (
        "runtimeOccurrenceState:(node:NativeFormLayoutNode)" not in field_schema_source
        or "const state=context.runtimeOccurrenceState(node)" not in field_schema_source
        or "widgetStatusById.get(widgetId)" not in form_layout_source
        or "V2_OCCURRENCE_STATUS_MISSING" not in form_layout_source
    ):
        errors.append("web contract form page must consume exact occurrence status and fail closed when it is missing")
    if "collectContractV2ButtonStatusById" not in form_page_source:
        errors.append("web contract form page must consume canonical buttonStatus")
    if "collectContractV2ButtonStatusById" not in action_view_source or "applyActionViewV2ButtonStatus" not in action_view_source:
        errors.append("web action view toolbar actions must merge v2 buttonStatus into contract actions")
    if "normalizeV2ActionRows" not in action_presentation_source or "resolveContractV2ActionRules" not in action_presentation_source:
        errors.append("web action presentation runtime must consume canonical actionRuleList")
    if "action.refreshPolicy ?? projectionRefreshPolicyForMode(action.refreshMode)" not in action_presentation_source:
        errors.append("web action presentation runtime must preserve the declared V2 refresh policy and mode")
    if "applyActionRefreshPolicy(ownsOperation, action.refreshPolicy, invocation)" not in action_runtime_source:
        errors.append("web action runtime must apply action refreshPolicy after successful button execution")

    strict_action_sources = {
        "contractActionRuntime": contract_runtime_source,
        "actionShape": shape_source,
        "actionPresentation": action_presentation_source,
        "actionNavigation": nav_source,
        "actionPreflight": preflight_source,
        "actionLoadRequest": load_request_source,
    }
    for label, strict_source in strict_action_sources.items():
        for forbidden in (
            "ActionContract",
            "resolveUnifiedPageContractV2",
            ".head",
            ".views",
            ".buttons",
            ".toolbar",
            "action_groups",
            "access_policy",
            "typedContract.fields",
        ):
            if forbidden in strict_source:
                errors.append(f"{label} still contains retired Action fallback token: {forbidden}")

    for forbidden in (
        "input.contract",
        "contractRecord.buttons",
        "contractRecord.toolbar",
        "contractRecord.views",
    ):
        if forbidden in native_layout_source:
            errors.append(f"native form layout still contains retired contract fallback token: {forbidden}")

    if errors:
        print("web unified page contract v2 guard failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("web unified page contract v2 guard passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
