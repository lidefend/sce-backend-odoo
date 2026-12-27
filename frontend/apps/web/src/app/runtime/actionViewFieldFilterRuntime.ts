import type { ApiDataListFilterDomain } from '@sc/schema';
import { contractGapError } from '../contract/contractGap';

export type ActionViewFieldFilter = {
  identity: string;
  field: string;
  label: string;
  type: string;
  relation: string;
  operator: string;
  value: unknown;
  domain?: unknown[];
  queryMode: 'domain' | 'filter_domain';
};

export type ActionViewFieldFilterPayload = {
  field: string;
  occurrenceKey?: string;
  label: string;
  type: string;
  relation?: string;
  operator: string;
  value: unknown;
  domain?: unknown[];
  queryMode?: string;
};

function text(value: unknown): string {
  return String(value ?? '').trim();
}

function validValue(value: unknown): boolean {
  return value === false || value === 0 || value === '' || Boolean(value);
}

export function buildActionViewFieldFilter(payload: ActionViewFieldFilterPayload): ActionViewFieldFilter {
  const field = text(payload.field);
  const operator = text(payload.operator);
  const type = text(payload.type);
  const label = text(payload.label);
  const queryMode = text(payload.queryMode);
  const value = payload.value;
  if (!field || !label || !operator || !type || !queryMode || !validValue(value)) {
    throw contractGapError(
      {
        kind: 'contract_defect',
        missing: 'searchContract.fields[].field/label/operator/type/query_mode/value',
        requiredDeclarationLayer: 'P0:smart_core:app_search_config native field projection',
      },
      '字段查询声明不完整，前端不允许猜测查询语义',
    );
  }
  if (queryMode !== 'domain' && (queryMode !== 'filter_domain' || !text(payload.occurrenceKey))) {
    throw contractGapError(
      {
        kind: 'contract_defect',
        missing: 'searchContract.fields[].query_mode',
        requiredDeclarationLayer: 'P0:smart_core:api_data native field query execution',
      },
      '原生字段查询缺少可执行的模式或声明标识',
    );
  }
  const identity = text(payload.occurrenceKey) || `custom:${field}`;
  return {
    identity,
    field,
    label,
    type,
    relation: text(payload.relation),
    operator,
    value,
    domain: queryMode === 'domain' ? [[field, operator, value]] : [],
    queryMode,
  };
}

export function resolveBoundActionViewFieldFilter(
  filter: ActionViewFieldFilter | null, search: Record<string, unknown>,
): ApiDataListFilterDomain | null {
  if (filter?.queryMode !== 'filter_domain') return null;
  const rows = Array.isArray(search.fields) ? search.fields as Record<string, unknown>[] : [];
  const identity = search.nativeIdentity as { actionId?: unknown; viewId?: unknown } | undefined;
  const { actionId, viewId } = identity || {};
  const row = rows.find(candidate => candidate?.occurrence_key === filter.identity
    && candidate?.field === filter.field && candidate?.operator === filter.operator
    && candidate?.query_mode === 'filter_domain');
  const value = filter.value;
  if (typeof actionId === 'number' && Number.isSafeInteger(actionId) && actionId > 0
    && typeof viewId === 'number' && Number.isSafeInteger(viewId) && viewId > 0
    && row?.filter_domain_requires_input === true && !text(row?.context_raw)
    && (typeof value === 'string' || typeof value === 'boolean'
      || (typeof value === 'number' && Number.isFinite(value)))) {
    return { action_id: actionId, view_id: viewId, field: filter.field, occurrence_key: filter.identity, value };
  }
  throw contractGapError(
    {
      kind: 'contract_defect',
      missing: 'searchContract.nativeIdentity and fields[].occurrence_key',
      requiredDeclarationLayer: 'P0:smart_core:app_search_config native field projection',
    },
    '当前列表无法执行此原生字段筛选，请清除该筛选后重试',
  );
}

export function serializeActionViewFieldFilter(filter: ActionViewFieldFilter | null): string {
  if (!filter) return '';
  return JSON.stringify({
    identity: filter.identity,
    field: filter.field,
    label: filter.label,
    type: filter.type,
    relation: filter.relation,
    operator: filter.operator,
    value: filter.value,
    queryMode: filter.queryMode,
  });
}

export function parseActionViewFieldFilter(raw: unknown): ActionViewFieldFilter | null {
  const source = text(Array.isArray(raw) ? raw[0] : raw);
  if (!source) return null;
  let parsed: Record<string, unknown>;
  try {
    const candidate = JSON.parse(source);
    if (!candidate || typeof candidate !== 'object' || Array.isArray(candidate)) return null;
    parsed = candidate as Record<string, unknown>;
  } catch {
    return null;
  }
  try {
    return buildActionViewFieldFilter({
      field: text(parsed.field),
      occurrenceKey: text(parsed.identity),
      label: text(parsed.label),
      type: text(parsed.type),
      relation: text(parsed.relation),
      operator: text(parsed.operator),
      value: parsed.value,
      queryMode: text(parsed.queryMode),
    });
  } catch {
    return null;
  }
}

export function sameActionViewFieldFilter(
  left: ActionViewFieldFilter | null,
  right: ActionViewFieldFilter | null,
): boolean {
  return serializeActionViewFieldFilter(left) === serializeActionViewFieldFilter(right);
}
