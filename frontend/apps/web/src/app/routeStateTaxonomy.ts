export type RouteStateCategory =
  | 'page_identity'
  | 'user_query'
  | 'user_presentation'
  | 'browsing_position'
  | 'internal_window_validation'
  | 'navigation_context';

export type RouteStateCarryPolicy = 'none' | 'same_page' | 'same_model' | 'cross_model';

export type RouteStateDefinition = {
  category: RouteStateCategory;
  activitySnapshot: boolean;
  carry: RouteStateCarryPolicy;
  preserveOnPage?: boolean;
  clearOnContextChange?: boolean;
  businessEntry?: boolean;
};

/**
 * Single ownership table for browser URL state.
 *
 * A key is projected into a route only when a consumer explicitly selects the
 * relevant policy below. Unknown keys are never discovered from the current URL.
 * Authorization facts and temporary interaction state are intentionally absent.
 */
const ROUTE_STATE_DEFINITIONS = {
  menu_id: { category: 'page_identity', activitySnapshot: false, carry: 'same_model' },
  action_id: { category: 'page_identity', activitySnapshot: false, carry: 'same_model' },
  scene_key: { category: 'page_identity', activitySnapshot: false, carry: 'same_model' },
  hud: { category: 'navigation_context', activitySnapshot: false, carry: 'cross_model' },
  surface: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  domain_raw: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  context_raw: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  activity_scope: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  activity_title: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  preset: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  preset_filter: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  search: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  q: { category: 'user_query', activitySnapshot: true, carry: 'none' },
  order: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  sort: { category: 'user_query', activitySnapshot: true, carry: 'none' },
  active_filter: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  field_filter: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  saved_filter: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  saved_filter_cleared: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  group_by: { category: 'user_presentation', activitySnapshot: true, carry: 'same_model' },
  analysis_filters: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  analysis_filters_cleared: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  analysis_periods: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  analysis_panel: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  analysis_group: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  analysis_group_cleared: { category: 'user_query', activitySnapshot: true, carry: 'same_model' },
  group_value: {
    category: 'user_presentation',
    activitySnapshot: true,
    carry: 'same_page',
    preserveOnPage: true,
  },
  group_sample_limit: { category: 'user_presentation', activitySnapshot: true, carry: 'same_model' },
  group_sort: { category: 'user_presentation', activitySnapshot: true, carry: 'same_model' },
  group_collapsed: {
    category: 'user_presentation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_page: {
    category: 'browsing_position',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_offset: {
    category: 'browsing_position',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_fp: {
    category: 'internal_window_validation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_wid: {
    category: 'internal_window_validation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_wdg: {
    category: 'internal_window_validation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  group_wik: {
    category: 'internal_window_validation',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  view_mode: { category: 'user_presentation', activitySnapshot: false, carry: 'same_model' },
  list_offset: {
    category: 'browsing_position',
    activitySnapshot: true,
    carry: 'same_page',
    clearOnContextChange: true,
    preserveOnPage: true,
  },
  list_limit: { category: 'user_presentation', activitySnapshot: true, carry: 'same_model' },
  ctx_source: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  entry_context: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  group_by_cleared: { category: 'user_presentation', activitySnapshot: true, carry: 'same_model' },
  product_domain: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  entry_intent: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  disposition_policy: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  integration_target: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  entry_target_policy: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  business_entry_contract_version: {
    category: 'navigation_context',
    activitySnapshot: false,
    carry: 'same_model',
    businessEntry: true,
  },
  return_url: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },
  return_product_key: { category: 'navigation_context', activitySnapshot: false, carry: 'same_model' },

  // Page identity may be preserved by a same-page patch but is never inferred
  // from the current URL when navigating to another scene.
  record_id: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  render_profile: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  view_id: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  viewId: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  res_id: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  preview_token: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  preview_role_key: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  work_item_id: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
  work_item_source: { category: 'page_identity', activitySnapshot: false, carry: 'none', preserveOnPage: true },
} as const satisfies Record<string, RouteStateDefinition>;

export type RouteStateKey = keyof typeof ROUTE_STATE_DEFINITIONS;

export const ROUTE_AUTHORIZATION_FACT_KEYS = [
  'company_id',
  'allowed_company_ids',
  'permission',
  'permissions',
  'effective_permissions',
] as const;

export const ROUTE_TRANSIENT_INTERACTION_KEYS = [
  'focus',
  'focus_step',
  'open_panel',
  'panel_open',
  'open_list_search',
  'open_analysis',
  'open_form_config',
  'open_pages',
  'list_search_tab',
  'analysis_tab',
  'relation_dialog_nonce',
  'workbench_scroll',
] as const;

const EXCLUDED_ROUTE_QUERY_KEYS = new Set<string>([
  ...ROUTE_AUTHORIZATION_FACT_KEYS,
  ...ROUTE_TRANSIENT_INTERACTION_KEYS,
]);

function keysWhere(
  predicate: (definition: RouteStateDefinition) => boolean,
): RouteStateKey[] {
  return (Object.entries(ROUTE_STATE_DEFINITIONS) as Array<[RouteStateKey, RouteStateDefinition]>)
    .filter(([, definition]) => predicate(definition))
    .map(([key]) => key);
}

export const ROUTE_ACTIVITY_QUERY_KEYS = keysWhere((definition) => definition.activitySnapshot);
export const ROUTE_CONTRACT_NAV_QUERY_KEYS = keysWhere(
  (definition) => definition.carry === 'same_model' || definition.carry === 'cross_model',
);
export const ROUTE_CROSS_MODEL_QUERY_KEYS = keysWhere((definition) => definition.carry === 'cross_model');
export const ROUTE_SAME_PAGE_QUERY_KEYS = keysWhere(
  (definition) => definition.carry === 'same_page' || Boolean(definition.preserveOnPage),
);
export const ROUTE_PAGE_IDENTITY_QUERY_KEYS = keysWhere((definition) => Boolean(definition.preserveOnPage));
export const ROUTE_CONTEXT_RESET_KEYS = keysWhere((definition) => Boolean(definition.clearOnContextChange));
export const ROUTE_BUSINESS_ENTRY_QUERY_KEYS = keysWhere((definition) => Boolean(definition.businessEntry));

export function routeStateDefinition(key: string): RouteStateDefinition | undefined {
  return ROUTE_STATE_DEFINITIONS[key as RouteStateKey] as RouteStateDefinition | undefined;
}

export function isExcludedRouteQueryKey(key: string): boolean {
  return EXCLUDED_ROUTE_QUERY_KEYS.has(String(key || '').trim());
}

export function stripExcludedRouteQuery<T extends Record<string, unknown>>(query: T): T {
  const next: Record<string, unknown> = { ...query };
  Object.keys(next).forEach((key) => {
    if (isExcludedRouteQueryKey(key)) delete next[key];
  });
  return next as T;
}
