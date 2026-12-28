export * from './actionSemantics';
export { nativeRelationContextReference, type NativeRelationContextReference } from './nativeRelationContext';
import type { NativeRelationContextReference } from './nativeRelationContext';
export * from './systemInitContract.generated';
export interface IntentEnvelope<T> {
  ok?: boolean;
  data?: T;
  meta?: Record<string, unknown>;
  status?: string;
  code?: number;
}

export interface IntentRequest<T = Record<string, unknown>> {
  intent: string;
  params?: T;
  context?: Record<string, unknown>;
  meta?: Record<string, unknown>;
}

export interface IntentResponse<T> {
  ok?: boolean;
  data?: T;
  meta?: Record<string, unknown>;
  status?: string;
  code?: number;
}

export interface LoginResponse {
  token?: string;
  token_type?: string;
  expires_at?: number;
  session?: {
    token?: string;
    token_type?: string;
    expires_at?: number;
    db?: string;
    entry_kind?: string;
  };
  user: {
    id: number;
    name: string;
    login: string;
    lang?: string;
    tz?: string;
    company_id?: number | null;
    company_name?: string;
    company?: {
      id?: number | null;
      name?: string;
      display_name?: string;
    } | null;
    allowed_company_ids?: number[];
  };
  entitlement?: {
    role_code?: string;
    is_internal_user?: boolean;
    can_switch_company?: boolean;
  };
  bootstrap?: {
    next_intent?: string;
    mode?: string;
    allowed_exception_intents?: string[];
  };
  contract?: {
    contract_version?: string;
    schema_version?: string;
    response_mode?: string;
    mode?: string;
    compat_requested?: boolean;
    compat_enabled?: boolean;
    compat_deprecated?: boolean;
    compat_sunset_phase?: string;
    deprecation_notice?: string;
  };
  debug?: {
    groups?: string[];
    intents?: Array<{ name: string; description?: string }>;
  };
  login_route?: {
    contract_version?: string;
    mode?: string;
    target_db?: string;
    entry_kind?: string;
    product_key?: string;
    source?: string;
    db_authority?: string;
  };
}

export interface NavNode {
  key: string;
  label?: string;  // 改为可选，因为 Odoo 返回的是 name
  name?: string;   // Odoo 返回的 name 字段
  title?: string;  // Odoo 返回的 title 字段
  menu_id?: number;
  id?: number;     // Odoo 返回的 id 字段
  sequence?: number;
  parent_id?: number;
  xml_id?: string;
  xmlid?: string;
  module?: string;
  web_icon?: boolean | string;
  groups?: number[];
  action?: any;
  icon?: string | null;
  scene_key?: string;
  sceneKey?: string;
  meta?: NavMeta;
  children?: NavNode[];
  canonical_navigation?: {
    schema_version: '1.0';
    key: string;
    menu_id: number | null;
    action_id: number | null;
    parent_chain: Array<{ key: string; menu_id: number | null; label: string }>;
    label: string;
    icon: string | null;
    route: string | null;
    authority: CanonicalNavigationAuthority;
    state: CanonicalNavigationNodeState;
    disabled_reason: string | null;
    order: number;
  };
}

export interface NavMeta {
  [key: string]: unknown;
  name?: string;
  scene_key?: string;
  menu_id?: number;
  menu_xmlid?: string;
  sequence?: number;
  action_id?: number;
  action_type?: string;
  action_xmlid?: string;
  model?: string;
  view_modes?: string[];
  views?: Array<[number, string]>;
  domain?: unknown[] | string;
  context?: Record<string, unknown> | string;
  groups_xmlids?: string[];
}

export type CanonicalNavigationNodeState = 'enabled' | 'disabled' | 'container';

export interface CanonicalNavigationParent {
  key: string;
  menuId: number | null;
  label: string;
}

export interface CanonicalNavigationAuthority {
  state: 'allowed' | 'container';
  source: string;
  key: string;
}

export interface CanonicalNavigationNode {
  key: string;
  menuId: number | null;
  actionId: number | null;
  parentChain: CanonicalNavigationParent[];
  label: string;
  icon: string | null;
  route: string | null;
  authority: CanonicalNavigationAuthority;
  state: CanonicalNavigationNodeState;
  disabledReason: string | null;
  order: number;
  source: NavNode;
  children: CanonicalNavigationNode[];
}

export interface CanonicalNavigationModel {
  schemaVersion: '1.0';
  source: 'system.init.navigation';
  principal: {
    userId: number;
    companyId: number;
    roleCode: string;
  };
  nodes: CanonicalNavigationNode[];
}

export interface SystemInitVersion {
  contract_version: string;
  schema_version: string;
  scene_version: string;
}

export interface SystemInitStartupInspect {
  scene_governance: Record<string, unknown>;
  nav_meta?: Record<string, unknown>;
  delivery_policy?: Record<string, unknown>;
  scene_nav_meta?: Record<string, unknown>;
  asset_binding?: Record<string, unknown>;
  scene_diagnostics?: Record<string, unknown>;
}

export interface AppInitResponse {
  /** Runtime product identity projected by system.init; no frontend build fallback. */
  product_version: string;
  source_revision: string;
  capabilities: Array<{
    key: string;
    label?: string;
    state?: string;
    capability_state?: string;
    capability_state_reason?: string;
    reason?: string;
    reason_code?: string;
    delivery_level?: 'exclusive' | 'shared' | 'placeholder';
    target_scene_key?: string;
    entry_kind?: 'exclusive' | 'alias';
    group_key?: string;
    group_label?: string;
    [key: string]: unknown;
  }>;
  capability_groups: Array<{
    key: string;
    label?: string;
    icon?: string;
    sequence?: number;
    capability_count: number;
    state_counts: Record<string, number>;
    capability_state_counts: Record<string, number>;
    capabilities: Array<{
      key: string;
      group_sequence: number;
    }>;
    [key: string]: unknown;
  }>;
  ext_facts?: {
    product?: {
      license?: {
        level?: string;
        tiers?: string[];
        customer_visible?: boolean;
        upgrade_hint?: string;
        reason_codes?: string[];
      };
      bundle?: {
        name?: string;
        profile?: Record<string, unknown>;
        scenes?: Array<Record<string, unknown>>;
        capabilities?: Array<Record<string, unknown>>;
        recommended_roles?: string[];
        default_dashboard?: string;
      };
    };
    [key: string]: unknown;
  };
  role_surface: {
    role_code?: string;
    role_label?: string;
    landing_scene_key?: string;
    landing_menu_id?: number | null;
    landing_menu_xmlid?: string;
    landing_path?: string;
    scene_candidates?: string[];
    menu_xmlids?: string[];
  };
  role_surface_map: Record<string, {
    role_code?: string;
    role_label?: string;
    scene_candidates?: string[];
    menu_xmlids?: string[];
  }>;
  role_surface_provider_meta: Record<string, unknown>;
  record_context: RecordContextContract;
  user: {
    id: number;
    name: string;
    groups_xmlids?: string[];
    is_platform_admin?: boolean;
    is_tenant_config_admin?: boolean;
    platform_duty?: {
      audience?: 'platform-admin' | 'tenant' | 'none' | string;
      duty_keys?: string[];
      capabilities?: string[];
      duties?: Array<{
        key?: string;
        label?: string;
        capabilities?: string[];
        state?: string;
        route?: string;
        intent?: string;
        scene_key?: string;
      }>;
      default_landing?: {
        scene_key?: string;
        route?: string;
        source?: string;
      } | null;
      contract_version?: string;
      source?: string;
      trusted_instance_verified?: boolean;
      namespace_id?: string | null;
    };
    lang?: string;
    tz?: string;
    company_id?: number | null;
    company_name?: string;
    company?: {
      id?: number | null;
      name?: string;
      display_name?: string;
    } | null;
  };
  navigation: {
    contract_version: '2.0.0';
    schema_version: '2.0.0';
    source: string;
    nav: NavNode[];
    route_authority: Record<string, unknown>;
    scenario_surface?: SystemInitScenarioSurface;
    contextual_routes?: Array<Record<string, unknown>>;
    integrity: {
      visible_action_count: number;
      authorized_action_count: number;
      missing_authority_count: 0;
    };
    meta?: Record<string, unknown>;
    product_policy?: Record<string, unknown>;
  };
  default_route: {
    menu_id?: number;
    scene_key?: string | null;
    route?: string;
    reason?: string;
    [key: string]: unknown;
  };
  nav_meta: Record<string, unknown>;
  workspace_home?: Record<string, unknown>;
  workspace_home_ref: {
    intent?: string;
    scene_key?: string;
    loaded: boolean;
    [key: string]: unknown;
  };
  intents: string[];
  feature_flags: Record<string, unknown>;
  scenes: Array<Record<string, unknown>>;
  scene_ready_contract: Record<string, unknown>;
  page_contracts: {
    pages?: Record<string, Record<string, unknown>>;
    error_states?: unknown;
    [key: string]: unknown;
  };
  scene_channel: string;
  scene_contract_ref: string | null;
  scene_action_surface_strategy: Record<string, unknown>;
  dictionary_data_meta?: Record<string, unknown>;
  edition_runtime: Record<string, unknown>;
  version: SystemInitVersion;
  init_meta: Record<string, unknown>;
  contract_mode: 'user' | 'hud';
  hud?: Record<string, unknown>;
  scene_diagnostics?: Record<string, unknown>;
  scene_channel_selector?: string;
  scene_channel_source_ref?: string;
  startup_inspect?: SystemInitStartupInspect;
  role_entries?: Array<Record<string, unknown>>;
  home_blocks?: Array<Record<string, unknown>>;
  semantic_runtime?: Record<string, unknown>;
  released_scene_semantic_surface?: Record<string, unknown>;
  scene_validation_recovery_strategy?: Record<string, unknown>;
}

export interface SystemInitScenarioSurface {
  ok: boolean;
  tree: {
    centers: Array<Record<string, unknown>>;
  };
  diagnostics?: Record<string, unknown>;
  nav?: Array<Record<string, unknown>>;
}

export interface RecordContextOption {
  id: number;
  name?: string;
  display_name?: string;
  code?: string;
  company_id?: number;
  company_name?: string;
  stage?: string;
  owner_id?: number;
  owner_name?: string;
  operation_strategy?: string;
  operation_strategy_label?: string;
  active?: boolean;
  request_context?: Record<string, unknown>;
}

export interface BusinessScopeCompanyOption {
  company_id: number;
  company_name?: string;
  active?: boolean;
}

export interface BusinessScopeOperationOption {
  operation_strategy: string;
  operation_strategy_label?: string;
  active?: boolean;
  disabled?: boolean;
  disabled_reason?: string;
}

export interface RecordContextContract {
  contract_version?: string;
  enabled?: boolean;
  source?: string;
  model?: string;
  legacy_project_context?: boolean;
  company_id?: number | null;
  company_name?: string;
  company_options?: BusinessScopeCompanyOption[];
  operation_strategy?: string;
  operation_strategy_label?: string;
  operation_options?: BusinessScopeOperationOption[];
  selected?: RecordContextOption | null;
  options?: RecordContextOption[];
  total?: number;
  query?: string;
  reason_code?: string;
  message?: string;
  request_context?: Record<string, unknown>;
  clear_request_context?: Record<string, unknown>;
  selector?: {
    intent?: string;
    search_param?: string;
    selected_id_param?: string;
    limit?: number;
    label?: string;
    all_label?: string;
    placeholder?: string;
    icon?: string;
  };
  persistence?: {
    scope?: string;
    server_preference?: boolean;
  };
}

/** @deprecated Backend compatibility type; production frontend uses RecordContextContract. */
export type ProjectContextContract = RecordContextContract;
/** @deprecated Backend compatibility type; production frontend uses RecordContextOption. */
export type ProjectContextOption = RecordContextOption;

export interface ApiDataListAggregateEntry {
  aggregate?: 'sum' | 'none' | string;
  data_type?: string;
  value_field?: string;
  aggregation_field?: string;
  page_sum?: number | null;
  sum?: number | null;
  currency_field?: string;
  currency_id?: number;
  precision?: number;
  digits?: [number, number];
  reason_code?: string;
}

export interface ApiDataListResult {
  relation_facets?: Array<{
    id: string;
    status: 'available' | 'unavailable';
    reason_code?: string;
    values?: Array<{ id: string | number; label: string; count?: number }>;
  }>;
  records: Array<Record<string, unknown> & {
    __display_values?: Record<string, Array<{ id: number; label: string }>>;
  }>;
  next_offset?: number;
  total?: number;
  aggregates?: Record<string, ApiDataListAggregateEntry>;
  group_summary?: Array<{
    group_key?: string;
    field?: string;
    value?: unknown;
    label?: string;
    count?: number;
    domain?: unknown[];
  }>;
  group_paging?: {
    group_by_field?: string | null;
    group_limit?: number;
    group_offset?: number;
    group_count?: number;
    group_total?: number;
    has_more?: boolean;
    next_group_offset?: number;
    prev_group_offset?: number;
    window_start?: number;
    window_end?: number;
    window_id?: string;
    query_fingerprint?: string;
    window_digest?: string;
    window_key?: string;
    window_identity?: {
      model?: string;
      group_by_field?: string | null;
      window_id?: string;
      query_fingerprint?: string;
      window_digest?: string;
      version?: string;
      algo?: string;
      key?: string;
      window_empty?: boolean;
      window_start?: number;
      window_end?: number;
      window_span?: number;
      prev_group_offset?: number;
      next_group_offset?: number;
      has_more?: boolean;
      group_offset?: number;
      group_limit?: number;
      group_count?: number;
      group_total?: number;
      page_size?: number;
      has_group_page_offsets?: boolean;
    };
    page_size?: number;
    has_group_page_offsets?: boolean;
  };
  grouped_rows?: Array<{
    group_key?: string;
    field?: string;
    value?: unknown;
    label?: string;
    count?: number;
    domain?: unknown[];
    sample_rows?: Array<Record<string, unknown>>;
    page_requested_size?: number;
    page_applied_size?: number;
    page_requested_offset?: number;
    page_applied_offset?: number;
    page_max_offset?: number;
    page_clamped?: boolean;
    page_offset?: number;
    page_limit?: number;
    page_size?: number;
    page_current?: number;
    page_total?: number;
    page_range_start?: number;
    page_range_end?: number;
    page_window?: {
      start?: number;
      end?: number;
    };
    page_has_prev?: boolean;
    page_has_next?: boolean;
    aggregates?: Record<string, ApiDataListAggregateEntry>;
  }>;
}

export interface UserViewPreferenceContract {
  projection?: 'stored';
  policy_source?: 'current_page_contract';
  scope_key?: string;
  preference?: {
    visible_columns?: string[];
    hidden_columns?: string[];
    column_order?: string[];
    column_widths?: Record<string, number>;
    kit?: string;
    [key: string]: unknown;
  };
}

export type ApiDataListContextLayer = Record<string, unknown> | string;

export type ApiDataListFilterDomain = string | {
  action_id: number;
  view_id: number;
  field: string;
  occurrence_key: string;
  value: string | number | boolean;
};

export interface ApiDataListRequest {
  op: 'list';
  model: string;
  fields?: string[] | '*';
  domain?: unknown[] | string;
  domain_raw?: string;
  filter_domain_raw?: ApiDataListFilterDomain[];
  need_total?: boolean;
  need_aggregates?: boolean;
  field_semantics?: Array<Record<string, unknown>>;
  group_by?: string | string[];
  group_offset?: number;
  need_group_total?: boolean;
  group_sample_limit?: number;
  group_limit?: number;
  group_page_size?: number;
  group_page_offsets?: Record<string, number>;
  search_term?: string;
  search_mode?: 'native_name';
  limit?: number;
  offset?: number;
  order?: string;
  context?: Record<string, unknown>;
  context_raw?: string;
  filter_context?: ApiDataListContextLayer[];
  relation_context?: NativeRelationContextReference;
  relation_search?: {
    source: NativeRelationContextReference & { entry: Record<string, unknown> | null };
    view_token: string;
    filters?: Array<{ id: string; periods?: string[] }>;
    group_by?: string;
    facets?: string[];
    facet_values?: Record<string, Array<string | number>>;
  };
}

export interface ApiDataReadResult {
  records: Array<Record<string, unknown>>;
}

export interface ApiDataReadRequest {
  op: 'read';
  model: string;
  ids: number[];
  fields?: string[] | '*';
  context?: Record<string, unknown>;
}

export interface ApiDataCreateRequest {
  op: 'create';
  model: string;
  vals: Record<string, unknown>;
  context?: Record<string, unknown>;
}

export interface ApiDataWriteRequest {
  op: 'write';
  model: string;
  ids: number[];
  vals: Record<string, unknown>;
  context?: Record<string, unknown>;
}

export interface RelationActionOrigin {
  model: string;
  record_id: number;
  field: string;
  action_id: number;
  menu_id: number;
}

export interface ExecuteButtonRequest {
  model: string;
  res_id: number | number[];
  button: {
    name: string;
    type?: string;
    action_id?: string;
    backend_identity?: string;
    source_widget_id?: string;
    source_channel?: string;
    execution_scope?: string;
    server_action_id?: number;
    xml_id?: string;
  };
  action_params?: Record<string, unknown>;
  context?: Record<string, unknown>;
  meta?: Record<string, unknown> & { relation_origin?: RelationActionOrigin; work_item_origin?: { source: string; id: number } };
}

export interface ExecuteButtonResult {
  type: 'refresh' | 'action' | 'noop' | 'dry_run';
  status?: 'success' | 'failure' | string;
  success?: boolean;
  reason_code?: string;
  res_model?: string;
  res_id?: number;
  action_id?: number;
  entry_target?: Record<string, unknown>;
  raw_action?: Record<string, unknown>;
  message?: string;
}

export interface PageBlockActionFeedback {
  schemaVersion: '1.0.0';
  actionId: string;
  status: 'success' | 'denied' | 'failed';
  reasonCode: string;
  message: string;
  traceId: string;
}

export interface PageBlockActionRuntimePatch {
  actionFeedback?: PageBlockActionFeedback[];
}

export interface ButtonEffectTarget {
  kind: 'record' | 'action' | 'url' | 'entry_target';
  model?: string;
  id?: number;
  action_id?: number;
  url?: string;
  entry_target?: Record<string, unknown>;
}

export interface ButtonEffect {
  type: 'reload_record' | 'reload_action' | 'navigate' | 'toast';
  target?: ButtonEffectTarget;
  message?: string;
}

export interface NativeActionNotification {
  title: string;
  message: string;
  type: 'info' | 'success' | 'warning' | 'danger';
  sticky: boolean;
}

export interface ExecuteButtonResponse {
  result: ExecuteButtonResult;
  effect?: ButtonEffect;
  runtimePatch?: PageBlockActionRuntimePatch;
}

export interface FileUploadRequest {
  model: string;
  res_id: number;
  name: string;
  mimetype: string;
  data: string;
  context?: Record<string, unknown>;
  if_match?: string;
  return_fields?: string[];
}

export interface FileUploadResponse {
  id: number;
  name: string;
  model: string;
  res_id: number;
  parent_record?: Record<string, unknown>;
}

export interface FileDownloadRequest {
  id?: number;
  url?: string;
  model?: string;
  res_model?: string;
  res_id?: number;
  res_ids?: number[];
  record_id?: number;
  name?: string;
  report_action_id?: number;
  scene_key?: string;
  action_id?: number;
  menu_id?: number;
  view_type?: string;
}

export interface FileDownloadResponse {
  id: number;
  name: string;
  mimetype: string;
  datas: string;
  type?: string;
  url?: string;
  legacy_url?: string;
  res_model: string;
  res_id: number;
  res_ids?: number[];
  report_action_id?: number;
  report_type?: string;
}

export interface LoadViewRequest {
  model: string;
  view_type: string;
  view_id?: number;
}

export interface ActionContract {
  contract_surface?: 'user' | 'native' | 'hud';
  render_mode?: 'governed' | 'native' | string;
  source_mode?: string;
  governed_from_native?: boolean;
  surface_mapping?: Record<string, unknown>;
  visible_fields?: string[];
  render_profile?: 'create' | 'edit' | 'readonly';
  hide_filters_on_create?: boolean;
  field_groups?: Array<{
    name?: string;
    label?: string;
    priority?: number;
    collapsible?: boolean;
    collapsed_by_default?: boolean;
    fields?: string[];
  }>;
  field_policies?: Record<
    string,
    {
      visible_profiles?: string[];
      required_profiles?: string[];
      readonly_profiles?: string[];
      source_required?: boolean;
      source_readonly?: boolean;
      group?: string;
    }
  >;
  action_policies?: Record<
    string,
    {
      visible_profiles?: string[];
      enabled_when?: {
        profiles?: string[];
        required_fields?: string[];
        required_capabilities?: string[];
        required_groups?: string[];
        required_roles?: string[];
        conditions?: Array<{
          source?: string;
          field?: string;
          op?: string;
          value?: unknown;
        }>;
        condition_expr?: {
          op?: string;
          source?: string;
          field?: string;
          value?: unknown;
          items?: Array<Record<string, unknown>>;
          item?: Record<string, unknown>;
        };
        lifecycle?: {
          field?: string;
          disallow_states?: string[];
        };
      };
      disabled_reason?: string;
      semantic?: string;
    }
  >;
  validation_rules?: Array<Record<string, unknown>>;
  meta?: Record<string, unknown>;
  head?: {
    title?: string;
    model?: string;
    view_type?: string;
    action_id?: number;
    domain?: unknown[] | string;
    domain_raw?: string;
    context?: Record<string, unknown> | null;
    context_raw?: string;
    permissions?: {
      read?: boolean;
      write?: boolean;
      create?: boolean;
      unlink?: boolean;
    };
    res_id?: number | string;
  };
  model?: string;
  view_type?: string;
  fields?: Record<string, FieldDescriptor>;
  views?: Record<
    string,
    {
      model?: string;
      view_type?: string;
      layout?: Array<{ type?: string; name?: string }>;
      fields?: string[];
      order?: string;
      chatter?: unknown;
    }
  >;
  toolbar?: {
    header?: Array<Record<string, unknown>>;
    sidebar?: Array<Record<string, unknown>>;
    footer?: Array<Record<string, unknown>>;
  };
  buttons?: Array<Record<string, unknown>>;
  action_groups?: Array<{
    key?: string;
    label?: string;
    actions?: Array<Record<string, unknown>>;
    overflow_actions?: Array<Record<string, unknown>>;
    overflow_count?: number;
  }>;
  permissions?: {
    rules?: Record<string, { mode?: string; clauses?: Array<Record<string, unknown>> }>;
    perms_by_group?: Record<string, { read?: boolean; write?: boolean; create?: boolean; unlink?: boolean }>;
    effective?: {
      rights?: {
        read?: boolean;
        write?: boolean;
        create?: boolean;
        unlink?: boolean;
      };
    };
    field_groups?: Record<string, { groups_xmlids?: string[] }>;
    order_default?: string;
    domain_default?: unknown[];
  };
  search?: {
    filters?: Array<{
      key?: string;
      label?: string;
      domain?: unknown[];
      domain_raw?: string | null;
      context_raw?: string | null;
    }>;
    defaults?: {
      limit?: number;
      order?: string;
    };
    group_by?: Array<{
      field?: string;
      label?: string;
      type?: string;
      default?: boolean;
    }>;
    saved_filters?: Array<Record<string, unknown>>;
    custom?: {
      enabled?: boolean;
      filters?: {
        enabled?: boolean;
        label?: string;
        fields?: Array<{
          field?: string;
          label?: string;
          type?: string;
          operators?: Array<{ value?: string; label?: string; needs_value?: boolean }>;
          choices?: Array<{ value?: string; label?: string }>;
        }>;
      };
      group_by?: {
        enabled?: boolean;
        label?: string;
        fields?: Array<{ field?: string; label?: string; type?: string }>;
      };
      favorites?: {
        save_enabled?: boolean;
        label?: string;
        intent?: string;
      };
    };
  };
  workflow?: {
    states?: Array<Record<string, unknown>>;
    activities?: Array<Record<string, unknown>>;
    transitions?: Array<{
      trigger?: { label?: string; name?: string; kind?: string };
      notes?: string;
    }>;
  };
  reports?: Array<Record<string, unknown>>;
  validator?: Record<string, unknown>;
  warnings?: Array<string | Record<string, unknown>>;
  degraded?: boolean;
  access_policy?: {
    mode?: 'allow' | 'degrade' | 'block' | string;
    reason_code?: string;
    message?: string;
    policy_source?: string;
    blocked_fields?: Array<{
      field?: string;
      model?: string;
      reason_code?: string;
    }>;
    degraded_fields?: Array<{
      field?: string;
      model?: string;
      reason_code?: string;
    }>;
  };
  missing_models?: string[];
  ui_contract_raw?: {
    fields?: Record<string, FieldDescriptor>;
  };
  ui_contract?: {
    columns?: string[];
    columnsSchema?: Array<{
      name: string;
      string?: string;
      optional?: 'show' | 'hide' | string;
      invisible?: unknown;
      column_invisible?: unknown;
    }>;
  };
}

export interface ViewContract {
  model: string;
  view_type: string;
  view_id?: number;
  fields: Record<string, FieldDescriptor>;
  layout: FormLayout;
}

export interface ViewButton {
  name?: string;
  string?: string;
  type?: string;
  class?: string;
  context?: Record<string, unknown>;
  invisible?: unknown;
  icon?: string;
  groups?: string[];
  hotkey?: string;
  visible?: boolean;
  level?: string;
  field?: string;
}

export interface FieldDescriptor {
  nativeContextStages?: Array<{ scope: 'parent' | 'row'; expression: Record<string, unknown> } | { values: Record<string, unknown> }>;
  context?: Record<string, unknown>;
  name?: string;
  string?: string;
  type?: string;
  ttype?: string;
  fieldType?: string;
  widgetType?: string;
  componentKey?: string;
  semanticType?: string;
  required?: boolean;
  readonly?: boolean;
  invisible?: boolean;
  selection?: Array<[string, string]>;
  selectionDynamic?: boolean;
  relation?: string;
  relation_field?: string;
  relationField?: string;
  referenceModelField?: string;
  attachmentRole?: string;
  relationActiveActions?: {
    create?: boolean | object;
    write?: boolean | object;
  };
  editable?: boolean;
  filename?: string;
  digits?: [number, number];
  unit?: {
    kind: 'percent' | 'duration' | 'count' | 'quantity';
    code: string;
    label: string;
  };
  temporal?: {
    kind: 'date' | 'datetime';
    timezoneAuthority: 'user' | 'record' | 'not_applicable';
  };
  currency_field?: string;
  currencyField?: string;
  help?: string;
}

export interface FormLayout {
  titleField?: string | null;
  headerButtons?: ViewButton[];
  statButtons?: ViewButton[];
  ribbon?: unknown;
  groups?: Array<FormGroup>;
  notebooks?: Array<FormNotebook>;
  chatter?: Record<string, unknown>;
}

export interface FormGroup {
  fields: Array<FormField>;
  sub_groups?: Array<FormGroup>;
}

export interface FormNotebook {
  pages: Array<FormPage>;
}

export interface FormPage {
  title?: string | null;
  groups?: Array<FormGroup>;
}

export interface FormField {
  name?: string;
  string?: string;
  widget?: string;
  invisible?: unknown;
  required?: unknown;
  readonly?: unknown;
}
