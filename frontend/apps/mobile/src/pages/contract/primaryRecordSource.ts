type Dict = Record<string, unknown>;
type Operation = 'list' | 'read' | 'default_get';

interface InlineRecordSet {
  key: string;
  rows: Dict[];
}

interface RecordPagination {
  offsetParam: string;
  nextOffsetField: string;
  totalField: string;
}

interface RemoteRecordPlan {
  kind: 'remote';
  intent: 'api.data';
  op: Operation;
  key: string;
  params: Dict;
  pagination?: RecordPagination;
}

type RecordPlan =
  | RemoteRecordPlan
  | { kind: 'inline'; key: string; rows: Dict[]; total: number | null }
  | { kind: 'gap'; message: string };

export function asDict(value: unknown): Dict {
  return isDict(value) ? value : {};
}

function isDict(value: unknown): value is Dict {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : '';
}

function isOffset(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

function findInlineRecordSet(data: Dict): InlineRecordSet | undefined {
  let empty: InlineRecordSet | undefined;
  for (const section of ['tableRows', 'treeData'] as const) {
    for (const [key, value] of Object.entries(asDict(data[section]))) {
      if (!Array.isArray(value) || !value.every(isDict)) continue;
      const set = { key, rows: value };
      if (set.rows.length) return set;
      empty ??= set;
    }
  }
  return empty;
}

function sourceIntent(source: Dict): string {
  return text(source.intent || source.query || source.provider);
}

export function resolvePrimaryRecordPlan(contract: Dict): RecordPlan {
  const { model, viewType } = asDict(contract.pageInfo);
  const data = asDict(contract.dataContract);
  const sources = asDict(data.dataSource);
  const inline = findInlineRecordSet(data);
  const hasPrimary = Object.prototype.hasOwnProperty.call(sources, 'primary');
  const selected = hasPrimary ? 'primary' : inline?.key;
  const selectedSource = asDict(sources[selected ?? '']);
  const collection = ['list', 'tree', 'kanban', 'table'].includes(text(viewType));
  // A keyed provider can describe the origin of rows already embedded in the contract.
  if (!selected || (!hasPrimary && sourceIntent(selectedSource) !== 'api.data')) {
    const main = asDict(data.mainData);
    if (inline || Object.keys(main).length || (!collection && viewType !== 'form')) {
      const rows = inline?.rows ?? (Object.keys(main).length ? [main] : []);
      const pagination = asDict(asDict(data.pagination)[inline?.key ?? '']);
      return { kind: 'inline', key: inline?.key ?? '', rows, total: isOffset(pagination.total) ? pagination.total : null };
    }
    return { kind: 'gap', message: '页面契约缺少主数据来源' };
  }

  const source = selectedSource;
  const params = asDict(source.params);
  const { op, fields, ids, limit } = params;
  const validOperation = collection ? op === 'list' : viewType === 'form' && (op === 'read' || op === 'default_get');
  if (sourceIntent(source) !== 'api.data' || !text(model) || params.model !== model || !validOperation
    || !Array.isArray(fields) || !fields.length || !fields.every((field) => Boolean(text(field)))
    || (op === 'read' && (!Array.isArray(ids) || !ids.length || !ids.every((id) => isOffset(id) && id > 0)))
    || (op === 'list' && (!isOffset(limit) || limit === 0 || (params.offset !== undefined && !isOffset(params.offset))))) {
    return { kind: 'gap', message: '页面契约的主数据来源无效' };
  }

  const page = asDict(source.pagination);
  const pagination = op === 'list' && page.mode === 'offset' && page.offsetParam === 'offset'
    && text(page.nextOffsetField) && text(page.totalField)
    ? { offsetParam: 'offset', nextOffsetField: text(page.nextOffsetField), totalField: text(page.totalField) }
    : undefined;
  return {
    kind: 'remote',
    intent: 'api.data',
    op: op as Operation,
    key: text(source.dataKey || source.data_key) || inline?.key || selected,
    params,
    pagination,
  };
}

export function readPrimaryRecordResult(plan: RemoteRecordPlan, payload: unknown, mainData: unknown, offset: number) {
  const data = asDict(payload);
  if (plan.op === 'default_get') {
    if (!isDict(data.record)) throw new Error('主数据响应缺少表单默认值');
    return { rows: [{ ...data.record, ...asDict(mainData) }], total: null, nextOffset: null };
  }
  if (!Array.isArray(data.records) || !data.records.every(isDict)) throw new Error('主数据响应缺少记录');
  const { pagination } = plan;
  const total = data[pagination?.totalField ?? 'total'];
  const next = pagination ? data[pagination.nextOffsetField] : undefined;
  const hasMore = isOffset(total) ? isOffset(next) && next < total : data.records.length === plan.params.limit;
  const nextOffset = hasMore && data.records.length && isOffset(next) && next > offset ? next : null;
  return { rows: data.records, total: isOffset(total) ? total : null, nextOffset };
}
