import { evaluateRelationDomainExpression } from '../../../../../packages/schema/src/nativeRelationDomain';
import { asDict } from './primaryRecordSource';

type Dict = Record<string, unknown>;
export type RelationOption = { id: number; label: string };
export type RelationCandidateField = {
  fieldCode: string;
  relationModel: string;
  relationEntry: Dict;
  relationContext: unknown;
  relationContextSource?: unknown;
  descriptorDomain: unknown;
  domainExpression: unknown;
  runtimeDomain: unknown;
};

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function readMany2oneIdentity(value: unknown): number | false | null {
  if (value === false || value === null || value === '') return false;
  if (isId(value)) return value;
  if (Array.isArray(value) && value.length === 2 && isId(value[0]) && typeof value[1] === 'string') return value[0];
  return null;
}

export function commitMany2oneSelection(
  previous: unknown, selected: ReadonlySet<number>, labels: ReadonlyMap<number, string>, required: boolean,
): { changed: false } | { changed: true; value: [number, string] | false } | null {
  if (selected.size > 1 || (required && !selected.size)) return null;
  const currentId = readMany2oneIdentity(previous);
  if (currentId === null) return null;
  const id = selected.values().next().value;
  if ((id ?? false) === currentId) return { changed: false };
  if (id === undefined) return { changed: true, value: false };
  const label = labels.get(id)?.trim();
  return isId(id) && label ? { changed: true, value: [id, label] } : null;
}

export function hasRelationCandidateAuthority(field: RelationCandidateField) {
  const { relationEntry: entry, relationModel: model } = field;
  return Boolean(model) && entry.can_read === true && entry.relation_model === model
    && (entry.model === undefined || entry.model === model) && entry.field === field.fieldCode
    && asDict(entry.switch_context).enabled !== true && isId(entry.options_limit)
    && Array.isArray(entry.domain) && typeof entry.order === 'string'
    && typeof entry.display_field === 'string' && /^[A-Za-z_][A-Za-z0-9_]*$/.test(entry.display_field);
}

function effectiveDomain(raw: unknown): unknown[] {
  if (raw === undefined || raw === null || raw === false || raw === '' || raw === '[]') return [];
  if (Array.isArray(raw)) return raw;
  throw new Error('关系筛选缺少可执行的条件声明。');
}

function candidateContextReference(source: unknown, field: string, parent?: { model: unknown; id: number; viewId?: number }) {
  const reference = asDict(source);
  const { model, record_id, view_id, field: declaredField, locator } = reference;
  if (Object.keys(reference).length !== 5 || !parent || typeof model !== 'string' || !model || model !== parent.model || record_id !== parent.id
    || !Number.isSafeInteger(record_id) || parent.id < 0 || !isId(view_id)
    || (parent.viewId !== undefined && view_id !== parent.viewId) || declaredField !== field
    || typeof locator !== 'string' || !locator.trim()) {
    throw new Error('关系候选上下文与当前表单字段不一致。');
  }
  return { model, record_id, view_id, field, locator };
}

function candidateContext(field: RelationCandidateField, scope: Dict) {
  let context = field.relationContext;
  if (typeof context === 'string') {
    try { context = JSON.parse(context); } catch { throw new Error('关系候选缺少结构化字段上下文。'); }
  }
  if (context != null && (Array.isArray(context) || typeof context !== 'object')) {
    throw new Error('关系候选缺少结构化字段上下文。');
  }
  const candidateContext = asDict(context);
  const parentContext = asDict(scope.context);
  for (const key of ['allowed_company_ids', 'force_company', 'uid', 'company_id', 'current_company_id',
    'project_id', 'current_project_id', 'record_context_id', 'current_record_context_id', 'operation_strategy',
    'active_test', 'active_ids', 'active_id', 'active_model']) {
    if (key in candidateContext && JSON.stringify(candidateContext[key]) !== JSON.stringify(parentContext[key] ?? scope[key])) {
      throw new Error('关系候选字段上下文与当前记录范围不一致。');
    }
  }
  return { context: { ...parentContext, ...candidateContext } };
}

export function relationCandidateParams(
  field: RelationCandidateField, scope: Dict, resolveDependency: (field: string) => unknown,
  keyword: string, offset: number, parent?: { model: unknown; id: number; viewId?: number },
) {
  if (!hasRelationCandidateAuthority(field)) throw new Error('当前字段缺少有效的关系候选契约。');
  const entry = field.relationEntry;
  const limit = keyword ? entry.options_search_limit : entry.options_limit;
  if (!isId(limit) || !Number.isSafeInteger(offset) || offset < 0) throw new Error('关系候选缺少有效的分页声明。');
  const base = field.domainExpression === undefined ? effectiveDomain(field.descriptorDomain)
    : evaluateRelationDomainExpression(field.domainExpression, field.descriptorDomain, resolveDependency);
  const fieldContext = field.relationContextSource === undefined
    ? candidateContext(field, scope)
    : { relation_context: candidateContextReference(field.relationContextSource, field.fieldCode, parent) };
  const defaultType = asDict(entry.default_vals).type;
  const domain = [...entry.domain as unknown[], ...base, ...effectiveDomain(field.runtimeDomain)];
  if (typeof defaultType === 'string' && defaultType.trim()) domain.push(['type', '=', defaultType]);
  return {
    ...scope, ...fieldContext,
    op: 'list', model: field.relationModel, fields: [...new Set(['id', 'display_name', entry.display_field])],
    domain,
    order: entry.order, limit, offset, ...(keyword ? { search_term: keyword } : {}),
  };
}

export function relationCandidateLabelParams(params: ReturnType<typeof relationCandidateParams>, scope: Dict, ids: number[]) {
  if ('relation_context' in params) {
    return { ...params, domain: [...params.domain, ['id', 'in', ids]], offset: 0 };
  }
  return { ...scope, context: params.context, op: 'read', model: params.model, fields: params.fields, ids };
}

export function readRelationOption(raw: unknown, displayField: string): RelationOption | null {
  const row = asDict(raw);
  const label = [row[displayField], row.display_name].find(value => typeof value === 'string' && value.trim());
  return isId(row.id) && typeof label === 'string' ? { id: row.id, label: label.trim() } : null;
}

export function readRelationCandidatePage(raw: unknown, displayField: string, offset: number, limit: number) {
  const { records, next_offset: next } = asDict(raw);
  if (!Array.isArray(records) || records.length > limit || next !== offset + records.length) {
    throw new Error('关系候选回执缺少有效的记录列表或游标。');
  }
  const options = records.map(row => readRelationOption(row, displayField));
  if (options.some(option => !option) || new Set(options.map(option => option?.id)).size !== options.length) {
    throw new Error('关系候选回执缺少有效的身份或显示名称。');
  }
  return { options: options.filter(option => option !== null), next: options.length === limit ? offset + options.length : null };
}
