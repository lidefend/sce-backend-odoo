const RUNTIME_QUERY_KEYS = [
  'search',
  'q',
  'order',
  'sort',
  'active_filter',
  'field_filter',
  'preset_filter',
  'analysis_filters_cleared',
  'saved_filter',
  'saved_filter_cleared',
  'list_offset',
  'list_limit',
  'group_by',
  'group_by_cleared',
  'group_value',
  'group_sample_limit',
  'group_sort',
  'group_collapsed',
  'group_page',
  'group_offset',
  'group_fp',
  'group_wid',
  'group_wdg',
  'group_wik',
] as const;

type ActivityRuntimeQuery = Record<string, string | string[]>;

function scalarText(value: unknown): string {
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  if (typeof value === 'boolean') return String(value);
  return '';
}

export function normalizeActivityRuntimeRouteQuery(value: unknown): ActivityRuntimeQuery | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined;
  const source = value as Record<string, unknown>;
  const next: ActivityRuntimeQuery = {};
  for (const key of RUNTIME_QUERY_KEYS) {
    const value = source[key];
    if (Array.isArray(value)) {
      const values = value.map(scalarText).filter(Boolean);
      if (values.length) next[key] = values;
      continue;
    }
    const text = scalarText(value);
    if (text) next[key] = text;
  }
  if (next.active_filter && !['all', 'active', 'archived'].includes(String(next.active_filter))) {
    delete next.active_filter;
  }
  if (next.group_sort && !['asc', 'desc'].includes(String(next.group_sort).toLowerCase())) {
    delete next.group_sort;
  }
  return Object.keys(next).length ? next : undefined;
}

export function readActivityListOffset(value: unknown): number {
  const parsed = Number(Array.isArray(value) ? value[0] : value);
  return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : 0;
}

export function mergeActivityRuntimeRouteQuery(baseRoute: string, rawQuery: unknown): string {
  const route = baseRoute.trim();
  const runtimeQuery = normalizeActivityRuntimeRouteQuery(rawQuery);
  if (!route || !runtimeQuery) return route;
  const hashIndex = route.indexOf('#');
  const pathAndQuery = hashIndex >= 0 ? route.slice(0, hashIndex) : route;
  const hash = hashIndex >= 0 ? route.slice(hashIndex) : '';
  const queryIndex = pathAndQuery.indexOf('?');
  const path = queryIndex >= 0 ? pathAndQuery.slice(0, queryIndex) : pathAndQuery;
  const params = new URLSearchParams(queryIndex >= 0 ? pathAndQuery.slice(queryIndex + 1) : '');
  for (const [key, value] of Object.entries(runtimeQuery)) {
    params.delete(key);
    for (const item of Array.isArray(value) ? value : [value]) params.append(key, item);
  }
  const query = params.toString();
  return `${path}${query ? `?${query}` : ''}${hash}`;
}
