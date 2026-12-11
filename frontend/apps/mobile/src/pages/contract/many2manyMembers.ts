import { evaluateRelationDomainExpression } from '../../../../../packages/schema/src/nativeRelationDomain';
import { asDict } from './primaryRecordSource';
import { relationRowIds } from './relationPersistence';

type Dict = Record<string, unknown>;
export type MemberOption = { id: number; label: string };
export type MemberCandidateField = {
  fieldCode: string;
  relationModel: string;
  relationEntry: Dict;
  relationContext: unknown;
  descriptorDomain: unknown;
  domainExpression: unknown;
  runtimeDomain: unknown;
};
type MembershipCommand = [3 | 4, number] | [6, 0, number[]];

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function applyMemberValue(value: unknown, current: readonly number[]): number[] {
  const snapshot = relationRowIds(value);
  if (snapshot) return snapshot;
  const invalid = () => new Error('成员联动回执包含无效身份或记录变更，已保留草稿。');
  if (!Array.isArray(value)) throw invalid();
  let members = new Set(current);
  for (const command of value) {
    if (!Array.isArray(command)) throw invalid();
    const [op, id, payload] = command;
    const noPayload = command.length === 2 || (command.length === 3 && payload === 0);
    if (op === 6 && id === 0 && command.length === 3 && Array.isArray(payload)) {
      const ids = relationRowIds(payload);
      if (!ids) throw invalid();
      members = new Set(ids);
    } else if (op === 5 && id === 0 && noPayload) {
      members.clear();
    } else if (op === 4 && isId(id) && (noPayload
      || (command.length === 3 && payload && typeof payload === 'object' && !Array.isArray(payload)
        && (asDict(payload).id === undefined || asDict(payload).id === id)))) {
      members.add(id);
    } else if (op === 3 && isId(id) && noPayload) {
      members.delete(id);
    } else throw invalid();
  }
  return [...members];
}

export function toggleMemberSelection(selected: ReadonlySet<number>, options: readonly MemberOption[], id: number) {
  const next = new Set(selected);
  if (next.has(id)) next.delete(id);
  else if (options.some(option => option.id === id)) next.add(id);
  return next;
}

export function memberWriteCommands(original: unknown, draft: unknown, creating: boolean): MembershipCommand[] {
  const previous = relationRowIds(original);
  const selected = relationRowIds(draft);
  if (!previous || !selected) throw new Error('成员字段缺少完整的记录身份，请重新加载。');
  const before = new Set(previous);
  const after = new Set(selected);
  const removed = previous.filter(id => !after.has(id));
  const added = selected.filter(id => !before.has(id));
  if (!removed.length && !added.length) return [];
  if (creating) return [[6, 0, selected]];
  return [...removed.map((id): MembershipCommand => [3, id]), ...added.map((id): MembershipCommand => [4, id])];
}

export function hasMemberCandidateAuthority(field: MemberCandidateField) {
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
  throw new Error('成员筛选缺少可执行的条件声明。');
}

export function memberCandidateParams(
  field: MemberCandidateField, scope: Dict, resolveDependency: (field: string) => unknown,
  keyword: string, offset: number,
) {
  if (!hasMemberCandidateAuthority(field)) throw new Error('当前字段缺少有效的成员候选契约。');
  const entry = field.relationEntry;
  const limit = keyword ? entry.options_search_limit : entry.options_limit;
  if (!isId(limit) || !Number.isSafeInteger(offset) || offset < 0) throw new Error('成员候选缺少有效的分页声明。');
  const base = field.domainExpression === undefined ? effectiveDomain(field.descriptorDomain)
    : evaluateRelationDomainExpression(field.domainExpression, field.descriptorDomain, resolveDependency);
  let context = field.relationContext;
  if (typeof context === 'string') {
    try { context = JSON.parse(context); } catch { throw new Error('成员候选缺少结构化字段上下文。'); }
  }
  if (context != null && (Array.isArray(context) || typeof context !== 'object')) {
    throw new Error('成员候选缺少结构化字段上下文。');
  }
  const candidateContext = asDict(context);
  const parentContext = asDict(scope.context);
  for (const key of ['allowed_company_ids', 'force_company', 'uid', 'company_id', 'current_company_id',
    'project_id', 'current_project_id', 'record_context_id', 'current_record_context_id', 'operation_strategy',
    'active_test', 'active_ids', 'active_id', 'active_model']) {
    if (key in candidateContext && JSON.stringify(candidateContext[key]) !== JSON.stringify(parentContext[key] ?? scope[key])) {
      throw new Error('成员候选字段上下文与当前记录范围不一致。');
    }
  }
  const defaultType = asDict(entry.default_vals).type;
  const domain = [...entry.domain as unknown[], ...base, ...effectiveDomain(field.runtimeDomain)];
  if (typeof defaultType === 'string' && defaultType.trim()) domain.push(['type', '=', defaultType]);
  return {
    ...scope, context: { ...parentContext, ...candidateContext },
    op: 'list', model: field.relationModel, fields: [...new Set(['id', 'display_name', entry.display_field])],
    domain,
    order: entry.order, limit, offset, ...(keyword ? { search_term: keyword } : {}),
  };
}

export function memberOption(raw: unknown, displayField: string): MemberOption | null {
  const row = asDict(raw);
  const label = [row[displayField], row.display_name].find(value => typeof value === 'string' && value.trim());
  return isId(row.id) && typeof label === 'string' ? { id: row.id, label: label.trim() } : null;
}

export function readMemberCandidatePage(raw: unknown, displayField: string, offset: number, limit: number) {
  const { records, next_offset: next } = asDict(raw);
  if (!Array.isArray(records) || records.length > limit || next !== offset + records.length) {
    throw new Error('成员候选回执缺少有效的记录列表或游标。');
  }
  const options = records.map(row => memberOption(row, displayField));
  if (options.some(option => !option) || new Set(options.map(option => option?.id)).size !== options.length) {
    throw new Error('成员候选回执缺少有效的身份或显示名称。');
  }
  return { options: options.filter(option => option !== null), next: options.length === limit ? offset + options.length : null };
}
