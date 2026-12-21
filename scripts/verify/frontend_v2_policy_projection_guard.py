#!/usr/bin/env python3
"""Guard frontend consumers prefer formal V2 policy projections."""

from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BACKEND_SCHEMA = ROOT / "docs/architecture/unified_page_contract_v2/unified_page_contract_v2.schema.json"
ENUM_REGISTRY = ROOT / "docs/architecture/unified_page_contract_v2/enum_registry.json"
CONTRACT_HELPERS = ROOT / "frontend/apps/web/src/app/contracts/unifiedPageContractV2.ts"
STRICT_SCHEMA = ROOT / "frontend/apps/web/src/app/contracts/v2/schema.ts"
STRICT_TYPES = ROOT / "frontend/apps/web/src/app/contracts/v2/types.ts"
STRICT_STORE = ROOT / "frontend/apps/web/src/app/contracts/v2/store.ts"
STRICT_SNAPSHOT_SELECTORS = STRICT_STORE.with_name("snapshotSelectors.ts")
ACTION_SEMANTICS_INVALID_MARKER = "actionSemanticsInvalid"
ACTION_SEMANTICS_INVALID_CONSUMERS = (
    ROOT / "frontend/apps/web/src/pages/contractForm/canonicalFormActionExecutor.ts",
    ROOT / "frontend/apps/web/src/pages/contractForm/contractFormHeaderCanonicalActions.ts",
)
CONSUMER_FILES = [
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewPageDisplayStateRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewActionPresentationRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewActionGroupingRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewCollectionMetricRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewDisplayComputedRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewSurfaceIntentRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewFilterComputedRuntime.ts",
    ROOT / "frontend/apps/web/src/app/action_runtime/useActionViewContractShapeRuntime.ts",
    ROOT / "frontend/apps/web/src/views/ActionView.vue",
    ROOT / "frontend/apps/web/src/pages/ContractFormPage.vue",
    ROOT / "frontend/apps/web/scripts/low_code_global_stability_acceptance.mjs",
]

REQUIRED_HELPERS = (
    "resolveUnifiedPageContractV2DeletePolicy",
    "resolveUnifiedPageContractV2SurfacePolicies",
    "resolveUnifiedPageContractV2ListProfile",
    "resolveUnifiedPageContractV2BusinessOperationProfile",
    "resolveUnifiedPageContractV2FieldGroups",
    "resolveUnifiedPageContractV2FormStructureContract",
    "resolveUnifiedPageContractV2VisibleFields",
)

# A declaration key may be consumed through either declared resolver: the raw
# contract helper, or the frozen normalized-store accessor that reads the same
# decoded carrier.  Two shapes, one declaration -- neither is a local fallback,
# so naming the declaration anywhere in a consumer still obliges that consumer to
# call one of them.  Direct field reads stay forbidden below.
DECLARATION_RESOLVERS: dict[str, tuple[str, ...]] = {
    "surface_policies": (
        "resolveUnifiedPageContractV2SurfacePolicies",
        "resolveContractV2SurfacePolicies",
    ),
    "list_profile": (
        "resolveUnifiedPageContractV2ListProfile",
        "resolveContractV2ListProfile",
    ),
    "delete_policy": (
        "resolveUnifiedPageContractV2DeletePolicy",
        "resolveContractV2DeletePolicy",
    ),
    "business_operation_profile": (
        "resolveUnifiedPageContractV2BusinessOperationProfile",
    ),
    "field_groups": (
        "resolveUnifiedPageContractV2FieldGroups",
        "resolveContractV2FieldGroups",
    ),
    "form_structure_contract": (
        "resolveUnifiedPageContractV2FormStructureContract",
        "resolveContractV2FormStructureContract",
    ),
    "visible_fields": (
        "resolveUnifiedPageContractV2VisibleFields",
        "resolveContractV2VisibleFieldCodes",
    ),
}

FORBIDDEN_DIRECT_READS = (
    ".delete_policy",
    ".surface_policies",
    ".list_profile",
    ".business_operation_profile",
    ".field_groups",
    ".form_structure_contract",
    ".visible_fields",
)

ALLOWED_DIRECT_READS = {
    "frontend/apps/web/src/pages/ContractFormPage.vue": {
        ".field_groups": {"applyParams.field_groups = changedGroups;"},
    },
}

FORBIDDEN_STRICT_SCHEMA_COMPAT_ALIASES = (
    "['delete_policy']",
    "['surface_policies']",
    "['list_profile']",
    "['business_operation_profile']",
    "row.visible_fields",
    "row.field_groups",
    "row.source_authority",
    "root.form_structure_contract",
    "root.data",
    "root.rawBody",
    "['page_info']",
    "['layout_contract']",
    "['status_contract']",
    # The strict decoder must consume the decoded structure contract, never re-read
    # the raw layout position under its own name (or the retired layout policy).
    "raw.containerTree",
    "raw.container_tree",
    "['action_contract']",
    "['data_contract']",
    "['runtime_contract']",
    "__unified_page_contract_v2",
    "legacyContractProjection",
    "legacy_contract_projection",
)

FORBIDDEN_STRICT_TYPE_COMPAT_ALIASES = (
    "delete_policy",
    "surface_policies",
    "list_profile",
    "business_operation_profile",
    "visible_fields",
    "field_groups",
    "legacyContractProjection",
    "legacy_contract_projection",
)

REQUIRED_STRICT_ENUM_TYPE_TOKENS = (
    "export type ContractV2ViewType = 'form' | 'list' | 'table' | 'kanban' | 'tree' | 'pivot' | 'graph' | 'calendar' | 'gantt' | 'hierarchy' | 'activity' | 'dashboard' | 'combine'",
    "export type ContractV2LayoutType = 'form' | 'table' | 'kanban' | 'tree' | 'pivot' | 'graph' | 'calendar' | 'gantt' | 'hierarchy' | 'activity' | 'dashboard' | 'combine'",
    "export type ContractV2AdaptMode = 'pc' | 'mobile'",
    "export type ContractV2TriggerType = 'change' | 'click' | 'select' | 'refresh' | 'add' | 'delete' | 'confirm' | 'submit' | 'blur' | 'focus'",
    "export type ContractV2DispatchMode = 'local' | 'server' | 'serverDebounced' | 'serverBlocking'",
    "export type ContractV2TargetScope = 'widget' | 'container' | 'page' | 'dataSource' | 'runtime'",
    "export type ContractV2RefreshMode = 'none' | 'partial' | 'full'",
    "export type ContractV2Auth = 'none' | 'read' | 'edit' | 'admin'",
    "export type ContractV2PatchStrategy = 'incremental' | 'full'",
    "export type ContractV2CachePolicy = 'none' | 'etag' | 'snapshot'",
    "export type ContractV2RenderStrategy = 'sync' | 'scheduled' | 'virtualized'",
    "export type ContractV2PatchOperation = 'replace' | 'merge' | 'append' | 'remove' | 'reorder' | 'invalidate'",
    "export type ContractV2PageRenderMode = 'governed'",
    "export interface ContractV2Meta",
    "viewType: ContractV2ViewType",
    "layoutType: ContractV2LayoutType",
    "renderMode: ContractV2PageRenderMode",
    "adaptMode: ContractV2AdaptMode",
    "triggerType: ContractV2TriggerType",
    "dispatchMode: ContractV2DispatchMode",
    "targetScope: ContractV2TargetScope",
    "refreshMode: ContractV2RefreshMode",
    "auth?: ContractV2Auth",
    "pageId: string",
    "layoutHints: ContractV2Dictionary",
    "submitPolicy?: ContractV2Dictionary",
    "tracePolicy?: ContractV2Dictionary",
    "dependencyGraph: Record<string, string[]>",
    "runtimeContract: ContractV2RuntimeContract",
    "patchStrategy: ContractV2PatchStrategy",
    "cachePolicy: ContractV2CachePolicy",
    "renderStrategy?: ContractV2RenderStrategy",
    "patchOperations?: ContractV2PatchOperation[]",
    "meta: ContractV2Meta",
)

REQUIRED_STRICT_ENUM_DECODER_TOKENS = (
    "function decodeViewType(",
    "function decodeLayoutType(",
    "function decodeAdaptMode(",
    "function decodeTriggerType(",
    "function decodeDispatchMode(",
    "function decodeTargetScope(",
    "function decodeRefreshMode(",
    "function decodeAuth(",
    "function decodePatchStrategy(",
    "function decodeCachePolicy(",
    "function decodeRenderStrategy(",
    "function decodePatchOperation(",
    "function decodePageRenderMode(",
    "function decodeRuntimeContract(",
    "function decodeMeta(",
    "viewType: decodeViewType(",
    "layoutType: decodeLayoutType(",
    "renderMode: decodePageRenderMode(",
    "const contractVersion = requiredString(source, 'contractVersion', 'pageInfo', issues)",
    "pageId: requiredString(source, 'pageId', 'pageInfo', issues)",
    "sceneKey: requiredString(source, 'sceneKey', 'pageInfo', issues)",
    "pageName: requiredString(source, 'pageName', 'pageInfo', issues)",
    "viewType: decodeViewType(requiredString(source, 'viewType', 'pageInfo', issues)",
    "layoutType: decodeLayoutType(requiredString(source, 'layoutType', 'pageInfo', issues)",
    "clientType: decodeClientType(requiredString(source, 'clientType', 'pageInfo', issues)",
    "adaptMode: decodeAdaptMode(",
    "triggerType: decodeTriggerType(",
    "dispatchMode: decodeDispatchMode(",
    "targetScope: decodeTargetScope(",
    "refreshMode: decodeRefreshMode(",
    "const auth = decodeAuth(",
    "pageId: requiredString(source, 'pageId', 'layoutContract', issues)",
    "layoutHints: requiredRecord(source, 'layoutHints', 'layoutContract', issues)",
    "dependencyGraph,",
    "submitPolicy }",
    "tracePolicy }",
    "patchStrategy: decodePatchStrategy(",
    "cachePolicy: decodeCachePolicy(",
    "const runtimeContract = decodeRuntimeContract(",
    "const meta = decodeMeta(",
)

FORBIDDEN_STRICT_STORE_META_EXTENSION_TOKENS = (
    "meta.requiredCapabilities",
    "requiredCapabilities",
)

# `actionContract.deletePolicy` is a free-form object in the published schema, so
# its key vocabulary is owned by the two delete-policy producers rather than by
# the frontend.  These tokens are read from that governed payload; they are not
# accepted as compatibility aliases, and the producer check below binds every
# one of them to a real declaration so the whitelist cannot drift into an
# invented alias.
ALLOWED_STRICT_STORE_DELETE_POLICY_TOKENS = {
    "allowed_states",
    "denied_reason_code",
    "policy_kind",
    "reason_code",
    "state_field",
    "state_limited_business_document",
}

# The delete-policy producers own the payload vocabulary the strict store reads.
DELETE_POLICY_PRODUCERS = (
    ROOT / "addons/smart_core/utils/delete_policy.py",
    ROOT / "addons/smart_construction_core/core_extension_policy_maps.py",
)

# The capability authorization vocabulary is owned by the platform governance
# producer, not by the frontend.  `coming_soon` is the only state that is not
# already used elsewhere in this file; the other three (`allow`, `deny`,
# `pending`) stay covered by the tokens above.  The producer check below keeps
# the entry bound to a real declaration.
ALLOWED_STRICT_SURFACE_AUTHORIZATION_TOKENS = {
    "coming_soon",
}

SURFACE_AUTHORIZATION_STATE_PRODUCERS = (
    ROOT / "addons/smart_core/utils/contract_governance_capabilities.py",
)

# Backend-authored identity and modifier-declaration vocabulary. The strict store
# may name these in prose only, and each entry stays bound to the producer that
# declares it, so a comment cannot silently outlive its backend origin.
ALLOWED_STRICT_STORE_BACKEND_IDENTITY_TOKENS = {
    "native_button",
    "native_locator",
}

BACKEND_IDENTITY_PRODUCERS = (
    ROOT / "addons/smart_core/core/unified_page_contract_v2_assembler.py",
)

ALLOWED_STRICT_STORE_MODIFIER_DECLARATION_TOKENS = {
    "value_field",
}

MODIFIER_DECLARATION_PRODUCERS = (
    ROOT / "addons/smart_core/utils/native_modifier.py",
)

ALLOWED_STRICT_STORE_RELATION_DOMAIN_TOKENS = {"domain_expression"}
RELATION_DOMAIN_PRODUCERS = (
    ROOT / "addons/smart_core/core/unified_page_contract_v2_assembler.py",
)

ALLOWED_STRICT_STORE_SNAKE_CASE_TOKENS = {
    # Published Contract V2 vocabulary read by the strict store.
    "contract_defect",
    "metric_fields",
    "when_profiles",
    # Backend owner labels carried in ContractGapError provenance.
    "contract_governance_list_surface",
    "smart_core",
    # ContractV2ValueSource.kind; not a payload field read.
    "main_data",
    # The single page-access verdict the store derives from the contract's status
    # declaration; the page reads that verdict instead of judging for itself.
    "UNIFIED_PAGE_CONTRACT_V2_PAGE_FORBIDDEN",
    # Formal relation carrier key. V2.7 Store projections use canonical camelCase
    # relationEntry/widgetOptions; snake_case variants are not accepted here.
    "relation_field",
    # Declared delete-policy vocabulary, bound to its producers below.
    *ALLOWED_STRICT_STORE_DELETE_POLICY_TOKENS,
    # Published capability authorization state, bound to its producer below.
    *ALLOWED_STRICT_SURFACE_AUTHORIZATION_TOKENS,
    # Backend-authored identity and modifier declaration vocabulary, bound to
    # their producers below.
    *ALLOWED_STRICT_STORE_BACKEND_IDENTITY_TOKENS,
    *ALLOWED_STRICT_STORE_MODIFIER_DECLARATION_TOKENS,
    *ALLOWED_STRICT_STORE_RELATION_DOMAIN_TOKENS,
}

# Delivered form-structure fact vocabulary.  ``structureSource`` says where the
# body structure comes from; ``structureAuthority`` says which carrier is the
# final structural authority.  Both replaced the retired single ``layoutPolicy``
# string that described implementation history instead of the fact.  Each value
# stays bound below to the backend schema enum, so the decoder cannot keep
# accepting a spelling the schema stopped publishing.
FORM_STRUCTURE_STRUCTURE_SOURCE_VALUES = (
    "native_view",
    "business_orchestration",
    "entry_semantic_surface",
)
FORM_STRUCTURE_STRUCTURE_AUTHORITY_VALUES = ("container_tree", "native_form_slots", "task_sections")
BUTTON_VISIBILITY_EXPLANATION_VALUES = ("business_state",)


def _form_structure_schema_values(schema_payload: dict, field: str) -> list[str]:
    contract = ((schema_payload.get("$defs") or {}).get("formStructureContract") or {})
    return list(((contract.get("properties") or {}).get(field) or {}).get("enum") or [])


ALLOWED_STRICT_SCHEMA_SNAKE_CASE_TOKENS = {
    # Formal dataMeta.recordIdentity.source enum, not a legacy carrier key.
    "native_model_rec_name",
    # V2.7 validates semantics against the generated independent specification.
    # These names identify that specification; they do not select a renderer.
    "NODE_SEMANTICS",
    "SEMANTIC_FIELD_TYPES",
    "semantic_registry",
    # Opaque business JSON may contain this key without declaring frontend
    # implementation identity. The decoder recognizes it only to stop the
    # structural scan at the business-value boundary.
    "value_json",
    # Relation defaults are business values, not structural semantic declarations.
    "default_vals",
    # Formal configuration provenance: schema separates draft id=0 from published ids.
    "source_kind",
    "change_set_preview",
    # Canonical role registry symbols; not payload aliases.
    "CONTRACT_V2_FORM_STRUCTURE_ROLES",
    "FORM_STRUCTURE_ROLE_SET",
    # Formal enum values.
    "act_window",
    "business_form",
    # Structure fact vocabulary (declared sets above), bound to the backend schema.
    *FORM_STRUCTURE_STRUCTURE_SOURCE_VALUES,
    *FORM_STRUCTURE_STRUCTURE_AUTHORITY_VALUES,
    *BUTTON_VISIBILITY_EXPLANATION_VALUES,
    "FORM_STRUCTURE_SOURCES",
    "FORM_STRUCTURE_AUTHORITIES",
    # Published capability authorization state, bound to its producer below.
    *ALLOWED_STRICT_SURFACE_AUTHORIZATION_TOKENS,
    "harmony_h5",
    "native_activity_view_projection",
    "native_calendar_view_projection",
    "native_graph_view_projection",
    "native_pivot_view_projection",
    "web_pc",
    "wx_mini",
    # Formal container/page zone enum values (bound to enum_registry.containerZone
    # through STRICT_TYPE/DECODER_ENUM_REGISTRY_MAP below).
    "detail_zone",
    "collaboration_zone",
    "attachment_zone",
    # Explicit dataMeta forbidden-key rejection.
    "business_operation_profile",
    "field_groups",
    "legacy_contract",
    "visible_fields",
    # Formal native collection/record-entry carriers. The frontend validates
    # these backend promises but never reconstructs them.
    "primary_field",
    "record_entry",
    "record_id",
    "entry_intent",
    "model_write_authority",
    "action_id",
    "menu_id",
    "entry_target",
    "scene_key",
    "open_form",
    # V2.7 may name only the fail-closed semantic; the literal component
    # identity below is inspected solely by the protocol-boundary rejection.
    "component_key",
    "unsupported_native_widget",
    "native_explicit",
    "model_metadata_derived",
    "compatibility_default",
    # Canonical searchContract currently freezes the backend search dialect.
    "default_order",
    "default_sort",
    "group_by",
    "saved_filters",
    "search_panel",
    "ui_labels",
    # Native form container extension compatibility.
    "column_invisible",
    "currency_field",
    "field_type",
    # Formal native occurrence carrier keys inside componentConfig.
    "native_locator",
    "occurrence_index",
    "source_position",
    # Declared action input keys emitted by _bind_declared_action_input_contract.
    "required_params",
    "requires_reason",
    # Governed activity projection source-authority keys.
    "no_business_fact_authority",
    "projection_only",
    "runtime_carrier",
    # Formal form-structure source-authority carrier keys and values.
    "form_structure_contract",
    "governance_source",
    "governed_form_structure",
    "unified_page_contract_v2",
    "version_no",
    "view_type",
    "CONTRACT_V2_WIDGET_TYPES",
    "many2many_tags",
    "mobile_compact",
    "mobile_primary",
    # Formal runtime collaboration carrier keys and source authority.
    "accepted_types",
    "activity_type_xmlid",
    "allows_notification_recipients",
    "default_scope",
    "execute_intent",
    "extension_hook",
    "include_audit",
    "initial_cursor",
    "interval_ms",
    "list_intent",
    "max_bytes",
    "page_size",
    "pause_when_hidden",
    "signal_kind",
    "timeline_refresh",
    "ui_contract_v2_collaboration_projection",
    "update_intent",
    "user_search_intent",
    # Native Action Contract formal vocables and decoded enum values.
    "NATIVE_ACTION_PROJECTION_STATUSES",
    "NATIVE_ACTION_READINESS_STATUSES",
    "NATIVE_ACTION_RENDERER_STATUSES",
    "NATIVE_ACTION_VIEW_TYPES",
    "action_search_view",
    "action_view_set",
    "existing_action_access_projection",
    "model_default_search_view",
    "native_action_contract_projection",
    "not_applicable",
    "record_detail",
    "search_identity",
}

FORBIDDEN_STRICT_ALIAS_HELPERS = (
    "function requiredAliasedString(",
    "function optionalAliasedString(",
    "function aliasedRecord(",
    "function aliasedArray(",
)

FORBIDDEN_STRICT_PAGE_INFO_ALIASES = (
    "['contract_version']",
    "['page_id']",
    "['scene_key']",
    "['page_name', 'title']",
    "['view_type']",
    "['layout_type']",
    "['client_type']",
)

FORBIDDEN_STRICT_LAYOUT_CONTRACT_ALIASES = (
    "['container_tree', 'containerList', 'container_list']",
    "source.container_tree",
    "['layout_type']",
    "['adapt_mode']",
    "['component_registry']",
)

FORBIDDEN_STRICT_ACTION_CONTRACT_ALIASES = (
    "['action_rule_list', 'actions']",
    "source.action_rule_list",
    "['dependency_graph']",
)

FORBIDDEN_STRICT_ACTION_RULE_ALIASES = (
    "['action_id', 'id', 'key']",
    "['trigger_type']",
    "['source_widget_id']",
    "raw.target_ids",
    "['dispatch_mode']",
    "['target_scope']",
    "['refresh_mode']",
    "['action_key', 'key']",
)

FORBIDDEN_STRICT_DATA_CONTRACT_ALIASES = (
    "source.tree_data",
    "source.gantt_data",
    "['main_data']",
    "source.table_rows",
    "source.relation_rows",
    "['dict_data']",
    "source.data_source",
    "source.data_meta",
)

FORBIDDEN_STRICT_DATA_META_ALIASES = (
    "row.fieldNames",
    "row.field_names",
    "Array.isArray(value)",
    "Array.isArray(row.items)",
    "visible_fields",
    "field_groups",
    "business_operation_profile",
    "'legacy' + 'ContractProjection'",
    "'legacy_contract' + '_projection'",
)

FORBIDDEN_STRICT_WIDGET_ALIASES = (
    "raw.fieldInfo",
    "raw.field_info",
    "raw.component_config",
    "fieldInfo.componentConfig",
    "fieldInfo.component_config",
    "fieldInfo.relationEntry",
    "fieldInfo.relation_entry",
    "componentConfig.relationEntry",
    "componentConfig.relation_entry",
    "fieldInfo.widgetOptions",
    "fieldInfo.widget_options",
    "fieldInfo.options",
    "componentConfig.widgetOptions",
    "componentConfig.widget_options",
    "['field_code', 'name', 'field']",
    "['widget_id', 'id']",
    "['widget_type', 'widget', 'type']",
    "['component_key']",
    "fieldInfo.componentKey",
    "fieldInfo.component_key",
    "['string', 'title']",
    "fieldInfo.label",
    "fieldInfo.string",
    "['field_type', 'ttype']",
    "fieldInfo.type",
    "fieldInfo.ttype",
    "fieldInfo.relation",
)

FORBIDDEN_STRICT_CONTAINER_FORMAL_FIELD_ALIASES = (
    "['container_id', 'id', 'name']",
    "['container_type', 'type']",
    "raw.widget_list",
    "raw.widgets",
    "raw.string) || asString(raw.label)",
)

FORBIDDEN_STRICT_STATUS_CONTRACT_ALIASES = (
    "['global_status']",
    "['widget_status']",
    "['button_status']",
    "['container_status']",
    "['selector_status']",
    "source.page_visible",
    "['page_auth']",
    "reason_code",
    "raw.widget_id",
    "raw.btn_id",
    "raw.container_id",
)

ALLOWED_STRICT_SCHEMA_EXTENSION_FIELDS = {
    # Action presentation metadata is projected by the backend and consumed
    # separately from the formal execution rule fields. Keep this set exact so
    # any new schema-external action field still fails closed.
    # `actionSemanticsInvalid` is the one Web-side field allowed here: it records
    # that the decoder *refused* a declaration the backend published, so the gap
    # stays visible instead of the terminal silently dropping it.  It is only
    # legitimate while the Web consumes it and the backend never publishes it,
    # which the checks below enforce.
    "ContractV2ActionRule": {"actionSemanticsInvalid"},
    # Container is compared against the explicit union of the formal container
    # and nativeLayoutNode schema branches below; no ad-hoc extension remains.
    "ContractV2Container": set(),
    # Widget fields must be declared by the widget schema itself.
    "ContractV2Widget": set(),
    # Action presentation keeps UI/navigation metadata outside the formal rule
    # execution contract.
}

STRICT_TYPE_ENUM_REGISTRY_MAP = {
    "ContractV2ClientType": ("clientType", "stable"),
    "ContractV2ViewType": ("viewType",),
    "ContractV2LayoutType": ("layoutType",),
    "ContractV2AdaptMode": ("adaptMode",),
    "ContractV2TriggerType": ("triggerType",),
    "ContractV2DispatchMode": ("dispatchMode",),
    "ContractV2TargetScope": ("targetScope",),
    "ContractV2RefreshMode": ("refreshMode",),
    "ContractV2Auth": ("authLevel",),
    "ContractV2PatchStrategy": ("patchStrategy",),
    "ContractV2CachePolicy": ("cachePolicy",),
    "ContractV2RenderStrategy": ("renderStrategy",),
    "ContractV2PatchOperation": ("patchOperation",),
    "ContractV2PageRenderMode": ("renderMode",),
    "ContractV2ContainerZone": ("containerZone",),
    "ContractV2ActionSelection": ("actionSelection",),
}

STRICT_DECODER_ENUM_REGISTRY_MAP = {
    "decodeClientType": ("clientType", "stable"),
    "decodeViewType": ("viewType",),
    "decodeLayoutType": ("layoutType",),
    "decodeAdaptMode": ("adaptMode",),
    "decodeTriggerType": ("triggerType",),
    "decodeDispatchMode": ("dispatchMode",),
    "decodeTargetScope": ("targetScope",),
    "decodeRefreshMode": ("refreshMode",),
    "decodeAuth": ("authLevel",),
    "decodePageRenderMode": ("renderMode",),
    "decodePatchStrategy": ("patchStrategy",),
    "decodeCachePolicy": ("cachePolicy",),
    "decodeRenderStrategy": ("renderStrategy",),
    "decodePatchOperation": ("patchOperation",),
    "decodeContainerZone": ("containerZone",),
    "decodeActionSelection": ("actionSelection",),
}


def _relative(path: Path) -> str:
    return str(path.relative_to(ROOT))


def _has_helper_call(source: str, helper: str) -> bool:
    return bool(re.search(rf"\b{re.escape(helper)}\s*\(", source))


def _strict_snapshot_fields(source: str) -> set[str]:
    match = re.search(r"export\s+interface\s+ContractV2Snapshot\s*\{(?P<body>.*?)\n\}", source, re.DOTALL)
    if not match:
        return set()
    fields: set[str] = set()
    for line in match.group("body").splitlines():
        field = re.match(r"\s*([A-Za-z_$][\w$]*)\??:", line)
        if field:
            fields.add(field.group(1))
    return fields


def _interface_fields(source: str, interface_name: str) -> set[str]:
    match = re.search(rf"export\s+interface\s+{re.escape(interface_name)}(?:\s+extends\s+[^\{{]+)?\s*\{{", source)
    if not match:
        return set()
    start = match.end()
    depth = 1
    index = start
    while index < len(source) and depth:
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
        index += 1
    if depth:
        return set()
    body = source[start:index - 1]
    fields: set[str] = set()
    brace_depth = 0
    for line in body.splitlines():
        field = re.match(r"\s*([A-Za-z_$][\w$]*)\??:", line)
        if field and brace_depth == 0:
            fields.add(field.group(1))
        brace_depth += line.count("{") - line.count("}")
    return fields


def _strict_required_object_reads(source: str) -> set[str]:
    # Match executable calls in the current terminal decoder, not retired alias
    # helpers, prose, string literals, or unrelated helper functions.
    body = _function_body(source, "decodeContractV2Snapshot")
    tokens = re.compile(
        r"//[^\n]*|/\*.*?\*/|"
        r"(?P<call>(?<![\w.])requiredRecord\s*\(\s*root\s*,\s*"
        r"(?P<quote>['\"])(?P<key>\w+)(?P=quote)\s*,\s*['\"]\$['\"]"
        r"\s*,\s*issues\s*\))|"
        r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`",
        re.DOTALL,
    )
    return {match.group("key") for match in tokens.finditer(body) if match.group("call")}


def _function_body(source: str, function_name: str) -> str:
    match = re.search(rf"function\s+{re.escape(function_name)}\s*\([^)]*\)\s*:[^{{]+\{{(?P<body>.*?)\n\}}", source, re.DOTALL)
    return match.group("body") if match else ""


def _snake_case_tokens(source: str) -> set[str]:
    return set(re.findall(r"\b[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]*\b", source))


def _strict_decoder_snake_case_tokens(source: str) -> tuple[set[str], set[str]]:
    # The nested initialization embeds the existing v1 onchange response.
    # Its wire keys may only be read by the dedicated envelope decoder.
    initialization_body = _function_body(source, "decodeCreateInitialization")
    if not initialization_body:
        return _snake_case_tokens(source), set()
    return (_snake_case_tokens(source.replace(initialization_body, "", 1)),
            _snake_case_tokens(initialization_body))


def _registry_path(value: dict[str, object], path: tuple[str, ...]) -> object:
    node: object = value
    for item in path:
        if not isinstance(node, dict):
            return None
        node = node.get(item)
    return node


def _strict_type_enum_literals(source: str, type_name: str) -> list[str] | None:
    match = re.search(rf"export\s+type\s+{re.escape(type_name)}\s*=\s*(?P<body>[^;]+);", source)
    if not match:
        return None
    return re.findall(r"'([^']+)'", match.group("body"))


def _decoder_enum_literals(source: str, function_name: str) -> list[str] | None:
    body = _function_body(source, function_name)
    if not body:
        return None
    return re.findall(r"\bvalue\s*===\s*'([^']+)'", body)


def main() -> int:
    violations: list[str] = []
    helper_source = CONTRACT_HELPERS.read_text(encoding="utf-8")
    for helper in REQUIRED_HELPERS:
        if f"export function {helper}(" not in helper_source:
            violations.append(f"{_relative(CONTRACT_HELPERS)}: missing exported helper {helper}")
    strict_schema_source = STRICT_SCHEMA.read_text(encoding="utf-8")
    strict_schema_snake_tokens, initialization_tokens = _strict_decoder_snake_case_tokens(strict_schema_source)
    expected_initialization_tokens = {
        "applied_fields", "line_patches", "modifiers_patch", "schema_version", "unified_page_patch_v2",
    }
    if initialization_tokens != expected_initialization_tokens:
        violations.append(
            f"{_relative(STRICT_SCHEMA)}: initialization must consume only its nested onchange wire keys; "
            f"extra={sorted(initialization_tokens - expected_initialization_tokens)} "
            f"missing={sorted(expected_initialization_tokens - initialization_tokens)}"
        )
    if strict_schema_snake_tokens != ALLOWED_STRICT_SCHEMA_SNAKE_CASE_TOKENS:
        violations.append(
            f"{_relative(STRICT_SCHEMA)}: strict V2 decoder snake_case tokens must match whitelist; "
            f"extra={sorted(strict_schema_snake_tokens - ALLOWED_STRICT_SCHEMA_SNAKE_CASE_TOKENS)} "
            f"missing={sorted(ALLOWED_STRICT_SCHEMA_SNAKE_CASE_TOKENS - strict_schema_snake_tokens)}"
        )
    for token in FORBIDDEN_STRICT_SCHEMA_COMPAT_ALIASES:
        if token in strict_schema_source:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 decoder must not accept compatibility alias {token}"
            )
    strict_type_source = STRICT_TYPES.read_text(encoding="utf-8")
    enum_registry = json.loads(ENUM_REGISTRY.read_text(encoding="utf-8"))
    for function_name, registry_key_path in sorted(STRICT_DECODER_ENUM_REGISTRY_MAP.items()):
        decoder_literals = _decoder_enum_literals(strict_schema_source, function_name)
        registry_literals = _registry_path(enum_registry, registry_key_path)
        if decoder_literals is None:
            violations.append(f"{_relative(STRICT_SCHEMA)}: missing strict V2 enum decoder {function_name}")
            continue
        if decoder_literals != registry_literals:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: {function_name} literals must match enum_registry.{'.'.join(registry_key_path)}; "
                f"decoder={decoder_literals} registry={registry_literals}"
            )
    for type_name, registry_key_path in sorted(STRICT_TYPE_ENUM_REGISTRY_MAP.items()):
        type_literals = _strict_type_enum_literals(strict_type_source, type_name)
        registry_literals = _registry_path(enum_registry, registry_key_path)
        if type_literals is None:
            violations.append(f"{_relative(STRICT_TYPES)}: missing strict V2 enum type {type_name}")
            continue
        if type_literals != registry_literals:
            violations.append(
                f"{_relative(STRICT_TYPES)}: {type_name} literals must match enum_registry.{'.'.join(registry_key_path)}; "
                f"type={type_literals} registry={registry_literals}"
            )
    for token in FORBIDDEN_STRICT_TYPE_COMPAT_ALIASES:
        if token in strict_type_source:
            violations.append(
                f"{_relative(STRICT_TYPES)}: strict V2 types must not declare compatibility alias {token}"
            )
    for token in REQUIRED_STRICT_ENUM_TYPE_TOKENS:
        if token not in strict_type_source:
            violations.append(f"{_relative(STRICT_TYPES)}: strict V2 type enum token missing: {token}")
    for token in REQUIRED_STRICT_ENUM_DECODER_TOKENS:
        if token not in strict_schema_source:
            violations.append(f"{_relative(STRICT_SCHEMA)}: strict V2 enum decoder token missing: {token}")
    for token in FORBIDDEN_STRICT_ALIAS_HELPERS:
        if token in strict_schema_source:
            violations.append(f"{_relative(STRICT_SCHEMA)}: strict V2 decoder must not define alias helper {token}")
    page_info_decoder = _function_body(strict_schema_source, "decodePageInfo")
    for token in FORBIDDEN_STRICT_PAGE_INFO_ALIASES:
        if token in page_info_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 pageInfo decoder must not accept compatibility alias {token}"
            )
    layout_contract_decoder = _function_body(strict_schema_source, "decodeLayoutContract")
    for token in FORBIDDEN_STRICT_LAYOUT_CONTRACT_ALIASES:
        if token in layout_contract_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 layoutContract decoder must not accept compatibility alias {token}"
            )
    action_contract_decoder = _function_body(strict_schema_source, "decodeActionContract")
    for token in FORBIDDEN_STRICT_ACTION_CONTRACT_ALIASES:
        if token in action_contract_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 actionContract decoder must not accept compatibility alias {token}"
            )
    action_rule_decoder = _function_body(strict_schema_source, "decodeActionRule")
    for token in FORBIDDEN_STRICT_ACTION_RULE_ALIASES:
        if token in action_rule_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 actionRule decoder must not accept compatibility alias {token}"
            )
    data_contract_decoder = _function_body(strict_schema_source, "decodeDataContract")
    for token in FORBIDDEN_STRICT_DATA_CONTRACT_ALIASES:
        if token in data_contract_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 dataContract decoder must not accept compatibility alias {token}"
            )
    data_meta_decoder_source = "\n".join(
        _function_body(strict_schema_source, name)
        for name in ("decodeVisibleFields", "decodeFieldGroups")
    )
    for token in FORBIDDEN_STRICT_DATA_META_ALIASES[:4]:
        if token in data_meta_decoder_source:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 dataMeta decoder must not accept compatibility alias {token}"
            )
    data_meta_decoder = _function_body(strict_schema_source, "decodeDataMeta")
    for token in FORBIDDEN_STRICT_DATA_META_ALIASES[4:]:
        if token not in data_meta_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 dataMeta decoder must reject forbidden key {token}"
            )
    widget_decoder = _function_body(strict_schema_source, "decodeWidget")
    for token in FORBIDDEN_STRICT_WIDGET_ALIASES:
        if token in widget_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 widget decoder must not accept compatibility alias {token}"
            )
    container_decoder = _function_body(strict_schema_source, "decodeContainer")
    for token in FORBIDDEN_STRICT_CONTAINER_FORMAL_FIELD_ALIASES:
        if token in container_decoder:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 container formal fields must not accept compatibility alias {token}"
            )
    status_decoder_source = "\n".join(
        _function_body(strict_schema_source, name)
        for name in (
            "decodeGlobalStatus",
            "decodeWidgetStatus",
            "decodeButtonStatus",
            "decodeContainerStatus",
            "decodeSelectorStatus",
            "decodeStatusContract",
        )
    )
    for token in FORBIDDEN_STRICT_STATUS_CONTRACT_ALIASES:
        if token in status_decoder_source:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: strict V2 status decoder must not accept compatibility alias {token}"
            )
    strict_store_source = "\n".join(
        file.read_text(encoding="utf-8") for file in (STRICT_STORE, STRICT_SNAPSHOT_SELECTORS)
    )
    for token in FORBIDDEN_STRICT_STORE_META_EXTENSION_TOKENS:
        if token in strict_store_source:
            violations.append(
                f"{_relative(STRICT_STORE)}: strict V2 store must not read schema-external meta extension {token}"
            )
    delete_policy_producer_source = "\n".join(
        path.read_text(encoding="utf-8") for path in DELETE_POLICY_PRODUCERS
    )
    for token in sorted(ALLOWED_STRICT_STORE_DELETE_POLICY_TOKENS):
        if token not in delete_policy_producer_source:
            violations.append(
                f"{_relative(STRICT_STORE)}: delete policy token {token} is not declared by the backend "
                "delete policy producers, so the strict store must not read it"
            )
    surface_state_producer_source = "\n".join(
        path.read_text(encoding="utf-8") for path in SURFACE_AUTHORIZATION_STATE_PRODUCERS
    )
    for token in sorted(ALLOWED_STRICT_SURFACE_AUTHORIZATION_TOKENS):
        if token not in surface_state_producer_source:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: capability authorization state {token} is not declared by the "
                "backend capability governance producer, so the strict decoder must not accept it"
            )
    backend_identity_producer_source = "\n".join(
        path.read_text(encoding="utf-8") for path in BACKEND_IDENTITY_PRODUCERS
    )
    for token in sorted(ALLOWED_STRICT_STORE_BACKEND_IDENTITY_TOKENS):
        if token not in backend_identity_producer_source:
            violations.append(
                f"{_relative(STRICT_STORE)}: backend identity token {token} is not declared by the backend "
                "identity producers, so the strict store must not name it"
            )
    modifier_declaration_producer_source = "\n".join(
        path.read_text(encoding="utf-8") for path in MODIFIER_DECLARATION_PRODUCERS
    )
    for token in sorted(ALLOWED_STRICT_STORE_MODIFIER_DECLARATION_TOKENS):
        if token not in modifier_declaration_producer_source:
            violations.append(
                f"{_relative(STRICT_STORE)}: modifier declaration token {token} is not declared by the backend "
                "modifier declaration producers, so the strict store must not name it"
            )
    relation_domain_producer_source = "\n".join(
        path.read_text(encoding="utf-8") for path in RELATION_DOMAIN_PRODUCERS
    )
    for token in sorted(ALLOWED_STRICT_STORE_RELATION_DOMAIN_TOKENS):
        if token not in relation_domain_producer_source:
            violations.append(
                f"{_relative(STRICT_STORE)}: relation domain token {token} is not declared by the backend "
                "relation domain producers, so the strict store must not name it"
            )
    strict_store_snake_tokens = _snake_case_tokens(strict_store_source)
    if strict_store_snake_tokens != ALLOWED_STRICT_STORE_SNAKE_CASE_TOKENS:
        violations.append(
            f"{_relative(STRICT_STORE)}: strict V2 store snake_case compatibility tokens must match whitelist; "
            f"extra={sorted(strict_store_snake_tokens - ALLOWED_STRICT_STORE_SNAKE_CASE_TOKENS)} "
            f"missing={sorted(ALLOWED_STRICT_STORE_SNAKE_CASE_TOKENS - strict_store_snake_tokens)}"
        )
    schema_payload = json.loads(BACKEND_SCHEMA.read_text(encoding="utf-8"))
    for field, expected in (
        ("structureSource", FORM_STRUCTURE_STRUCTURE_SOURCE_VALUES),
        ("structureAuthority", FORM_STRUCTURE_STRUCTURE_AUTHORITY_VALUES),
    ):
        declared = _form_structure_schema_values(schema_payload, field)
        if declared != list(expected):
            violations.append(
                f"{_relative(BACKEND_SCHEMA)}: formStructureContract.{field} enum must be "
                f"{list(expected)}; declared={declared}"
            )
        for token in expected:
            if token not in strict_schema_source and token not in strict_type_source:
                violations.append(
                    f"{_relative(STRICT_SCHEMA)}: structure fact value {token} is declared by the "
                    "backend schema but accepted by no strict decoder or strict type literal"
                )
    button_status_schema = (
        ((schema_payload.get("$defs") or {}).get("buttonStatus") or {})
        .get("properties") or {}
    )
    declared_visibility_explanations = (
        (button_status_schema.get("visibilityExplanation") or {}).get("enum") or []
    )
    if declared_visibility_explanations != list(BUTTON_VISIBILITY_EXPLANATION_VALUES):
        violations.append(
            f"{_relative(BACKEND_SCHEMA)}: buttonStatus.visibilityExplanation enum must be "
            f"{list(BUTTON_VISIBILITY_EXPLANATION_VALUES)}; "
            f"declared={declared_visibility_explanations}"
        )
    for token in BUTTON_VISIBILITY_EXPLANATION_VALUES:
        if token not in strict_schema_source or token not in strict_type_source:
            violations.append(
                f"{_relative(STRICT_SCHEMA)}: button visibility explanation {token} is declared by "
                "the backend schema but accepted by no strict decoder and strict type literal"
            )
    schema_top_level = set((schema_payload.get("properties") or {}).keys())
    schema_required = set(schema_payload.get("required") or [])
    strict_snapshot_fields = _strict_snapshot_fields(strict_type_source)
    if not strict_snapshot_fields:
        violations.append(f"{_relative(STRICT_TYPES)}: missing ContractV2Snapshot interface")
    elif strict_snapshot_fields != schema_top_level:
        violations.append(
            f"{_relative(STRICT_TYPES)}: ContractV2Snapshot fields must match schema top-level properties; "
            f"extra={sorted(strict_snapshot_fields - schema_top_level)} missing={sorted(schema_top_level - strict_snapshot_fields)}"
        )
    strict_required_reads = _strict_required_object_reads(strict_schema_source)
    if strict_required_reads != schema_required:
        violations.append(
            f"{_relative(STRICT_SCHEMA)}: strict V2 decoder required object reads must match schema.required; "
            f"extra={sorted(strict_required_reads - schema_required)} missing={sorted(schema_required - strict_required_reads)}"
        )
    status_type_map = {
        "widgetStatus": "ContractV2WidgetStatus",
        "buttonStatus": "ContractV2ButtonStatus",
        "containerStatus": "ContractV2ContainerStatus",
        "selectorStatus": "ContractV2SelectorStatus",
    }
    schema_defs = schema_payload.get("$defs") or {}
    for schema_name, interface_name in status_type_map.items():
        schema_fields = set(((schema_defs.get(schema_name) or {}).get("properties") or {}).keys())
        type_fields = _interface_fields(strict_type_source, interface_name)
        if not type_fields:
            violations.append(f"{_relative(STRICT_TYPES)}: missing {interface_name} interface")
            continue
        if type_fields != schema_fields:
            violations.append(
                f"{_relative(STRICT_TYPES)}: {interface_name} fields must match schema $defs.{schema_name}; "
                f"extra={sorted(type_fields - schema_fields)} missing={sorted(schema_fields - type_fields)}"
            )
    schema_interface_map = {
        "pageInfo": "ContractV2PageInfo",
        "layoutContract": "ContractV2LayoutContract",
        "actionContract": "ContractV2ActionContract",
        "actionRule": "ContractV2ActionRule",
        "runtimeContract": "ContractV2RuntimeContract",
        "container": "ContractV2Container",
        "widget": "ContractV2Widget",
        "dataContract": "ContractV2DataContract",
        "dataMeta": "ContractV2DataMeta",
        "meta": "ContractV2Meta",
        "visibleFields": "ContractV2VisibleFields",
        "fieldGroups": "ContractV2FieldGroups",
    }
    for schema_name, interface_name in schema_interface_map.items():
        schema_def = schema_defs.get(schema_name)
        if schema_name in schema_top_level:
            schema_def = schema_payload.get("properties", {}).get(schema_name)
            if isinstance(schema_def, dict) and "$ref" in schema_def:
                schema_def = schema_defs.get(str(schema_def["$ref"]).rsplit("/", 1)[-1])
        schema_fields = set(((schema_def or {}).get("properties") or {}).keys())
        # The normalized Container type represents both the formal container
        # and nativeLayoutNode branches used by layoutContract.containerTree.
        # Compare against that explicit schema union instead of treating the
        # native branch as an undocumented extension.
        if schema_name == "container":
            native_def = schema_defs.get("nativeLayoutNode") or {}
            schema_fields |= set((native_def.get("properties") or {}).keys())
            # Decoder output uses camelCase for this native attribute while
            # the wire schema intentionally retains Odoo's source spelling.
            schema_fields.discard("column_invisible")
            schema_fields.add("columnInvisible")
        type_fields = _interface_fields(strict_type_source, interface_name)
        if not schema_fields:
            violations.append(f"{_relative(BACKEND_SCHEMA)}: missing schema properties for {schema_name}")
            continue
        if not type_fields:
            violations.append(f"{_relative(STRICT_TYPES)}: missing {interface_name} interface")
            continue
        missing = schema_fields - type_fields
        if missing:
            violations.append(
                f"{_relative(STRICT_TYPES)}: {interface_name} must cover schema {schema_name} fields; "
                f"missing={sorted(missing)}"
            )
        allowed_extra = ALLOWED_STRICT_SCHEMA_EXTENSION_FIELDS.get(interface_name, set())
        extra = type_fields - schema_fields
        unexpected_extra = extra - allowed_extra
        if unexpected_extra:
            violations.append(
                f"{_relative(STRICT_TYPES)}: {interface_name} declares schema-external fields outside the strict V2 whitelist; "
                f"extra={sorted(unexpected_extra)}"
            )
        if interface_name in ALLOWED_STRICT_SCHEMA_EXTENSION_FIELDS and extra != allowed_extra:
            violations.append(
                f"{_relative(STRICT_TYPES)}: {interface_name} schema-extension whitelist drift; "
                f"extra={sorted(extra)} expected={sorted(allowed_extra)}"
            )

    if ACTION_SEMANTICS_INVALID_MARKER in ALLOWED_STRICT_SCHEMA_EXTENSION_FIELDS.get("ContractV2ActionRule", set()):
        # A tolerated marker is not a visible gap: it only stays whitelisted
        # while the Web actually reads it, and it must never become a field the
        # backend publishes (the terminal would then own a meaning it does not).
        unconsumed = [
            _relative(path)
            for path in ACTION_SEMANTICS_INVALID_CONSUMERS
            if not (path.exists() and ACTION_SEMANTICS_INVALID_MARKER in path.read_text(encoding="utf-8"))
        ]
        if unconsumed:
            violations.append(
                f"{ACTION_SEMANTICS_INVALID_MARKER} is whitelisted but unread in {unconsumed}; "
                f"an unread refusal marker is dead weight, not a visible declaration gap"
            )
        if ACTION_SEMANTICS_INVALID_MARKER in json.dumps(schema_payload):
            violations.append(
                f"{_relative(BACKEND_SCHEMA)} must not publish {ACTION_SEMANTICS_INVALID_MARKER}; "
                f"refusing a declaration is a terminal decision"
            )

    for path in CONSUMER_FILES:
        source = path.read_text(encoding="utf-8")
        rel = _relative(path)
        if "legacyContractProjection" in source or "legacy_contract_projection" in source:
            violations.append(f"{rel}: stable V2 consumers must not read legacyContractProjection")
        if rel != _relative(CONTRACT_HELPERS):
            for key, resolvers in DECLARATION_RESOLVERS.items():
                if key not in source:
                    continue
                if any(_has_helper_call(source, helper) for helper in resolvers):
                    continue
                violations.append(f"{rel}: {key} consumers must use one of {', '.join(resolvers)}")

        allowed = ALLOWED_DIRECT_READS.get(rel, {})
        for index, line in enumerate(source.splitlines(), start=1):
            stripped = line.strip()
            for token in FORBIDDEN_DIRECT_READS:
                if token not in stripped:
                    continue
                if stripped in allowed.get(token, set()):
                    continue
                violations.append(f"{rel}:{index}: direct read of legacy root field {token}")

    if violations:
        print("[frontend_v2_policy_projection_guard] FAIL")
        for item in violations:
            print(item)
        return 1

    print("[frontend_v2_policy_projection_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
