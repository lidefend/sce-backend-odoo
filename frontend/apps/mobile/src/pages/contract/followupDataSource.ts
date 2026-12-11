import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;
type BindingKeys = [dataKey: string, fieldCode: string, widgetId: string];

function intentOf(source: Dict): string {
  const intent = source.intent || source.query || source.provider;
  return typeof intent === 'string' ? intent.trim() : '';
}

function offsetOf(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : undefined;
}

function byBinding(entries: unknown, keys: BindingKeys): Dict {
  const values = asDict(entries);
  return asDict(values[keys[0]] || values[keys[1]] || values[keys[2]]);
}

export function resolveOptionDataSource(sources: unknown, keys: BindingKeys) {
  const source = byBinding(sources, keys);
  const intent = intentOf(source);
  const params = asDict(source.params);
  if (!intent || typeof params.model !== 'string' || !params.model.trim()) return null;
  if (intent === 'api.data' && (
    params.op !== 'list'
    || !Array.isArray(params.fields) || !params.fields.length
    || !params.fields.every((field) => typeof field === 'string' && field.trim())
  )) return null;
  return { intent, params };
}

export function resolveRelationPage(data: Dict, keys: BindingKeys) {
  const source = byBinding(data.dataSource, keys);
  const page = byBinding(data.pagination, keys);
  const params = asDict(source.params);
  const intent = intentOf(source);
  if (intent === 'api.data' && !resolveOptionDataSource(data.dataSource, keys)) return null;
  const limit = offsetOf(params.limit ?? page.pageSize ?? page.limit);
  const offset = offsetOf(page.next_offset ?? page.nextOffset);
  const total = offsetOf(page.total);
  if (!intent || !limit || offset === undefined || offset === 0 || (total !== undefined && offset >= total)) return null;
  return { intent, params: { ...params, limit, offset } };
}

export function readRelationPage(data: Dict, key: string, previous: Dict, offset: number, rowCount: number): Dict {
  const pages = asDict(data.pagination);
  const page = asDict(pages[key] ?? data.pagination);
  const next = offsetOf(page.next_offset ?? page.nextOffset ?? data.next_offset ?? data.nextOffset);
  const total = offsetOf(page.total ?? data.total ?? previous.total);
  return {
    ...previous,
    ...page,
    next_offset: rowCount && next !== undefined && next > offset ? next : null,
    nextOffset: null,
    total,
  };
}
