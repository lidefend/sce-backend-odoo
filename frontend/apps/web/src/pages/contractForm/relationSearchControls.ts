import type { ApiDataListRequest, ApiDataListResult } from '@sc/schema';
import { contractGapError } from '../../app/contract/contractGap';
import { relationSearchRowsFromRecords } from './relationDescriptor';
import type { RelationSearchColumn, RelationSearchRow } from './types';

type Choice = { id: string; label: string };
type Availability = { available: boolean; reasonCode: string };
type Filter = Choice & Availability & { periods: Choice[]; defaultPeriods: string[] };
type Facet = Choice & Availability & { select: 'one' | 'multi' };
export type FacetValue = string | number;
export type RelationSearchControls = {
  request?: Pick<NonNullable<ApiDataListRequest['relation_search']>, 'source' | 'view_token'>;
  reasonCode: string;
  filters: Filter[];
  groups: Choice[];
  facets: Facet[];
};
export type RelationSearchSelection = {
  filters: Record<string, string[]>;
  group: string;
  facets: Record<string, FacetValue[]>;
  groupOffset: number;
  rowOffsets: Record<string, number>;
};
export type RelationSearchGroup = {
  key: string;
  label: string;
  rows: RelationSearchRow[];
  prev?: number;
  next?: number;
  pageNotice?: string;
};
export type RelationSearchResult = {
  rows: RelationSearchRow[];
  facets: NonNullable<ApiDataListResult['relation_facets']>;
  groups: RelationSearchGroup[];
  previousWindow?: number;
  nextWindow?: number;
};

export function emptyRelationSearchSelection(): RelationSearchSelection {
  return { filters: {}, group: '', facets: {}, groupOffset: 0, rowOffsets: {} };
}

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function gap(message: string): never {
  throw contractGapError({
    kind: 'contract_defect',
    missing: 'fieldInfo.relation_entry.search_dialog.execution',
    requiredDeclarationLayer: 'P0:smart_core:native_relation_search',
  }, message);
}

function choices<T>(raw: unknown, entry: (row: Record<string, unknown>, choice: Choice) => T): T[] {
  if (!Array.isArray(raw)) return gap('关系搜索控件缺少已声明的选项列表。');
  const seen = new Set<string>();
  return raw.map((value: unknown) => {
    const row = object(value);
    const { id, label } = row;
    if (typeof id !== 'string' || !id || seen.has(id) || typeof label !== 'string' || !label) {
      return gap('关系搜索控件的选项身份或名称无效。');
    }
    seen.add(id);
    return entry(row, { id, label });
  });
}

function availability(row: Record<string, unknown>): Availability {
  if (typeof row.available !== 'boolean') return gap('关系搜索控件缺少可用状态。');
  return { available: row.available, reasonCode: typeof row.reason_code === 'string' ? row.reason_code : '' };
}

export function readRelationSearchControls(
  fieldInfo: unknown, nativeContext: ApiDataListRequest['relation_context'] | null,
): RelationSearchControls | undefined {
  const info = object(fieldInfo);
  const dialog = object(object(info.relation_entry ?? info.relationEntry).search_dialog);
  if (!Object.hasOwn(dialog, 'execution')) return undefined;
  const raw = object(dialog.execution);
  const status = availability(raw);
  if (!status.available) return { reasonCode: status.reasonCode, filters: [], groups: [], facets: [] };
  const source = object(raw.source);
  const { entry, ...nativeSource } = source;
  if (!nativeContext || Object.keys(nativeSource).length !== Object.keys(nativeContext).length
    || !Object.entries(nativeContext).every(([key, value]) => nativeSource[key] === value)
    || raw.intent !== 'api.data' || raw.operation !== 'list' || raw.parameter !== 'relation_search'
    || raw.scope !== 'effective_relation_candidates' || raw.facets_result !== 'relation_facets'
    || raw.filter_combination !== 'or_within_group_and_across_groups'
    || typeof raw.view_token !== 'string' || !raw.view_token) {
    return gap('关系搜索执行声明与当前字段位置不一致。');
  }
  if (entry !== null && (typeof entry !== 'object' || Array.isArray(entry))) return gap('关系搜索缺少有效的入口身份。');
  const route = entry as Record<string, unknown> | null;
  return {
    request: { source: { ...nativeContext, entry: route }, view_token: raw.view_token },
    reasonCode: '',
    filters: choices(raw.filters, (row, choice) => {
      const periods = row.periods === undefined ? [] : choices(row.periods, (_row, period) => period);
      const defaults = row.default_periods;
      if (periods.length && (!Array.isArray(defaults) || !defaults.length
        || defaults.some(id => !periods.some(period => period.id === id)))) {
        return gap('关系搜索日期筛选缺少合法的默认周期。');
      }
      return { ...choice, ...availability(row), periods, defaultPeriods: Array.isArray(defaults) ? defaults : [] };
    }),
    groups: choices(raw.group_by, (_row, choice) => choice),
    facets: choices(raw.facets, (row, choice) => {
      if (row.select !== 'one' && row.select !== 'multi') return gap('关系搜索分面缺少选择方式。');
      return { ...choice, ...availability(row), select: row.select };
    }),
  };
}

export function buildRelationSearchRequest(controls: RelationSearchControls, selection: RelationSearchSelection) {
  if (!controls.request) return undefined;
  const group = controls.groups.find(row => row.id === selection.group);
  return {
    ...controls.request,
    filters: controls.filters.filter(row => row.available && Object.hasOwn(selection.filters, row.id)).map(row => {
      const periods = row.periods.filter(period => selection.filters[row.id]?.includes(period.id)).map(period => period.id);
      return { id: row.id, ...(periods.length ? { periods } : {}) };
    }),
    ...(group ? { group_by: group.id } : {}),
    facets: controls.facets.filter(row => row.available).map(row => row.id),
    facet_values: Object.fromEntries(controls.facets.filter(row => row.available && selection.facets[row.id]?.length)
      .map(row => [row.id, selection.facets[row.id]])),
  };
}

export function readRelationSearchResult(
  reply: ApiDataListResult, columns: RelationSearchColumn[], grouped: boolean, controls?: RelationSearchControls,
): RelationSearchResult {
  if (!Array.isArray(reply?.records)) throw new Error('关系搜索回执缺少记录列表');
  if (grouped && (!Array.isArray(reply.grouped_rows) || !reply.group_paging)) throw new Error('关系搜索回执缺少分组结果');
  if (controls?.request && !Array.isArray(reply.relation_facets)) throw new Error('关系搜索回执缺少分面结果');
  const groups = (grouped ? reply.grouped_rows || [] : []).flatMap(row => {
    if (!row.group_key || typeof row.label !== 'string' || !Array.isArray(row.sample_rows)) return [];
    const offset = row.page_offset;
    const size = row.page_size;
    const pageable = typeof offset === 'number' && Number.isSafeInteger(offset) && offset >= 0
      && typeof size === 'number' && Number.isSafeInteger(size) && size > 0;
    return [{
      key: row.group_key, label: row.label, rows: relationSearchRowsFromRecords(row.sample_rows, columns),
      ...(pageable && row.page_has_prev ? { prev: Math.max(0, offset - size) } : {}),
      ...(pageable && row.page_has_next && !row.page_clamped ? { next: offset + size } : {}),
      ...(row.page_clamped ? { pageNotice: '服务端调整了该分组页码。如需核对结果，请重新搜索。' } : {}),
    }];
  });
  return {
    rows: grouped ? [] : relationSearchRowsFromRecords(reply.records, columns),
    groups,
    facets: (reply.relation_facets || []).filter(row => controls?.facets.some(facet => facet.available && facet.id === row.id)),
    previousWindow: grouped && typeof reply.group_paging?.prev_group_offset === 'number' ? reply.group_paging.prev_group_offset : undefined,
    nextWindow: grouped && reply.group_paging?.has_more ? reply.group_paging.next_group_offset : undefined,
  };
}
