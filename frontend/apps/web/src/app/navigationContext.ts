import type { LocationQueryRaw, LocationQueryValueRaw } from 'vue-router';

export const CONTRACT_NAV_QUERY_KEYS = [
  'menu_id',
  'action_id',
  'scene_key',
  'hud',
  'surface',
  'domain_raw',
  'context_raw',
  'activity_scope',
  'activity_title',
  'preset',
  'preset_filter',
  'search',
  'order',
  'active_filter',
  'field_filter',
  'saved_filter',
  'saved_filter_cleared',
  'group_by',
  'analysis_filters',
  'analysis_filters_cleared',
  'analysis_periods',
  'analysis_panel',
  'analysis_group',
  'analysis_group_cleared',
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
  'view_mode',
  'list_offset',
  'list_limit',
  'ctx_source',
  'entry_context',
  'group_by_cleared',
  'product_domain',
  'entry_intent',
  'disposition_policy',
  'integration_target',
  'entry_target_policy',
  'business_entry_contract_version',
  'return_url',
  'return_product_key',
] as const;

export const BUSINESS_ENTRY_NAV_QUERY_KEYS = [
  'product_domain',
  'entry_intent',
  'disposition_policy',
  'integration_target',
  'entry_target_policy',
  'business_entry_contract_version',
] as const;

const CROSS_MODEL_SHELL_QUERY_KEYS = ['hud'] as const;

function navRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

export function entryTargetModel(entryTarget: unknown): string {
  const target = navRecord(entryTarget);
  const recordEntry = navRecord(target.record_entry);
  const refs = navRecord(target.compatibility_refs);
  return String(recordEntry.model || refs.model || '').trim();
}

export function entryTargetMenuId(entryTarget: unknown): number {
  const target = navRecord(entryTarget);
  const recordEntry = navRecord(target.record_entry);
  const refs = navRecord(target.compatibility_refs);
  const parsed = Number(recordEntry.menu_id || refs.menu_id || 0);
  return Number.isFinite(parsed) && parsed > 0 ? Math.trunc(parsed) : 0;
}

export function contractActionCarryQuery(
  currentQuery: Record<string, unknown>,
  options: { currentModel?: unknown; targetModel?: unknown } = {},
) {
  const currentModel = String(options.currentModel || '').trim();
  const targetModel = String(options.targetModel || '').trim();
  if (!currentModel || !targetModel || currentModel === targetModel) {
    return pickContractNavQuery(currentQuery);
  }
  const shellQuery: Record<string, unknown> = {};
  CROSS_MODEL_SHELL_QUERY_KEYS.forEach((key) => {
    if (currentQuery[key] !== undefined) shellQuery[key] = currentQuery[key];
  });
  return pickContractNavQuery(shellQuery);
}

export function pickContractNavQuery(
  source: Record<string, unknown>,
  extra?: Record<string, unknown>,
) {
  const out: LocationQueryRaw = {};
  const normalize = (value: unknown): LocationQueryValueRaw | LocationQueryValueRaw[] | undefined => {
    if (value === undefined || value === null || value === '') return undefined;
    if (Array.isArray(value)) {
      return value
        .map((item) => (item === undefined || item === null ? '' : String(item)))
        .filter((item) => item !== '');
    }
    if (typeof value === 'boolean') {
      return value ? '1' : '0';
    }
    if (typeof value === 'string' || typeof value === 'number') {
      return value;
    }
    return JSON.stringify(value);
  };
  CONTRACT_NAV_QUERY_KEYS.forEach((key) => {
    const normalized = normalize(source[key]);
    if (normalized !== undefined) {
      out[key] = normalized;
    }
  });
  Object.entries(extra || {}).forEach(([key, value]) => {
    const normalized = normalize(value);
    if (normalized === undefined) {
      delete out[key];
      return;
    }
    out[key] = normalized;
  });
  return out;
}

export function contextReturnHref(source: Record<string, unknown>): string {
  const raw = source.return_url;
  const path = String(Array.isArray(raw) ? raw[0] || '' : raw || '').trim();
  if (!path.startsWith('/') || path.startsWith('//')) return '';
  const rawProduct = source.return_product_key;
  const productKey = String(
    Array.isArray(rawProduct) ? rawProduct[0] || '' : rawProduct || '',
  ).trim();
  if (!productKey) return path;
  const hashIndex = path.indexOf('#');
  const hash = hashIndex >= 0 ? path.slice(hashIndex) : '';
  const withoutHash = hashIndex >= 0 ? path.slice(0, hashIndex) : path;
  const queryIndex = withoutHash.indexOf('?');
  const pathname = queryIndex >= 0 ? withoutHash.slice(0, queryIndex) : withoutHash;
  const query = new URLSearchParams(queryIndex >= 0 ? withoutHash.slice(queryIndex + 1) : '');
  query.set('product_key', productKey);
  const search = query.toString();
  return `${pathname}${search ? `?${search}` : ''}${hash}`;
}

function asText(value: unknown): string {
  return String(value ?? '').trim();
}

function normalizeNavValue(value: unknown): unknown {
  if (value === undefined || value === null || value === '') return undefined;
  if (Array.isArray(value)) {
    const items = value
      .map((item) => String(item ?? '').trim())
      .filter((item) => item !== '');
    return items.length ? items : undefined;
  }
  if (typeof value === 'boolean') {
    return value ? '1' : '0';
  }
  const text = String(value).trim();
  return text || undefined;
}

export function buildBusinessEntryNavQuery(source: Record<string, unknown> | null | undefined) {
  const raw = source || {};
  const out: Record<string, unknown> = {};
  BUSINESS_ENTRY_NAV_QUERY_KEYS.forEach((key) => {
    const value = normalizeNavValue(raw[key]);
    if (value !== undefined) out[key] = value;
  });
  return out;
}

export function buildBusinessEntryRequestContext(source: Record<string, unknown>) {
  const raw = source || {};
  const out: Record<string, unknown> = {};
  [
    'product_domain',
    'entry_intent',
    'disposition_policy',
    'entry_target_policy',
    'business_entry_contract_version',
  ].forEach((key) => {
    const value = asText(raw[key]);
    if (value) out[key] = value;
  });
  return out;
}
