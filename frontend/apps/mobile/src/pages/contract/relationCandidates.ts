import { evaluateRelationDomainExpression, relationDomainExpression } from '../../../../../packages/schema/src/nativeRelationDomain';
import { bindRelationDraftCandidate, readRelationDraftPolicy } from '../../../../../packages/schema/src/nativeRelationDraft';
import type { ApiDataListRequest, ApiDataListResult } from '../../../../../packages/schema/src/index';
import {
  buildRelationSearchRequest, readNativeRelationSearchControls, readNativeRelationSearchResult,
  type RelationSearchControls, type RelationSearchSelection,
} from '../../../../../packages/schema/src/nativeRelationSearch';
import {
  readNativeRelationQuickCreate, readRelationQuickCreateReceipt, type RelationQuickCreateDeclaration,
} from '../../../../../packages/schema/src/nativeRelationQuickCreate';
import { asDict } from './primaryRecordSource';
import { nativeRelationContextReference } from './nativeRelationContext';

type Dict = Record<string, unknown>;
export type RelationOption = { id: number; label: string };
export type RelationCandidateField = {
  fieldCode: string;
  relationModel: string;
  relationEntry: Dict;
  relationContext: unknown;
  relationContextSource?: unknown;
  relationDraftPolicy?: unknown;
  descriptorDomain: unknown;
  domainExpression: unknown;
  runtimeDomain: unknown;
};

type Parent = { model: unknown; id: number; viewId?: number; locator?: string };

export function indexRelationPickerOccurrences<T extends RelationCandidateField & {
  widgetId: string;
  nativeOccurrence: Dict;
}>(fields: readonly T[], parent: Parent) {
  const widgetCounts = new Map<string, number>();
  const fieldCounts = new Map<string, number>();
  const locatorCounts = new Map<string, number>();
  const locatorKey = ({ fieldCode, nativeOccurrence }: T) => JSON.stringify([fieldCode, nativeOccurrence.nativeLocator]);
  for (const field of fields) {
    widgetCounts.set(field.widgetId, (widgetCounts.get(field.widgetId) ?? 0) + 1);
    fieldCounts.set(field.fieldCode, (fieldCounts.get(field.fieldCode) ?? 0) + 1);
    const key = locatorKey(field);
    locatorCounts.set(key, (locatorCounts.get(key) ?? 0) + 1);
  }
  return new Map(fields.filter(field => {
    if (!field.widgetId || widgetCounts.get(field.widgetId) !== 1) return false;
    if (fieldCounts.get(field.fieldCode) === 1) return true;
    const locator = field.nativeOccurrence.nativeLocator;
    return typeof locator === 'string' && Boolean(locator) && locatorCounts.get(locatorKey(field)) === 1
      && Boolean(nativeRelationContextReference(field.relationContextSource, field.fieldCode, { ...parent, locator }));
  }).map(field => [field.widgetId, field]));
}

export function relationPickerOccurrence(container: Dict, widgetId: string, field: string) {
  const ownsField = (node: Dict) => node.type === 'field' && node.widgetId === widgetId && node.name === field;
  if (ownsField(container)) return container;
  return (Array.isArray(container.children) ? container.children : []).map(asDict).find(ownsField);
}

export function bindRelationPickerQuickCreate(
  field: RelationCandidateField & { nativeOccurrence: Dict; relationQuickCreate: unknown; relationSearchEntry: unknown; widgetAuth: string },
  parent: { model: unknown; id: number },
  hasChanged: (name: string) => boolean,
) {
  if (field.widgetAuth !== 'edit' || typeof parent.model !== 'string'
    || !asDict(field.relationDraftPolicy).quick_create) return null;
  const declaration = readNativeRelationQuickCreate(field.relationQuickCreate, {
    model: parent.model, recordId: parent.id, field: field.fieldCode, target: field.relationModel,
    identity: field.nativeOccurrence, dependency: field.relationDraftPolicy,
  });
  if (!declaration) return null;
  const defaults = Object.values(asDict(asDict(field.relationSearchEntry).default_from_fields));
  try {
    const domain = field.domainExpression === undefined ? [] : relationDomainExpression(field.domainExpression, field.descriptorDomain).dependencies;
    if ([...defaults, ...domain].some(name => typeof name !== 'string' || hasChanged(name))) return null;
    return declaration;
  } catch {
    return null;
  }
}

export async function executeRelationPickerQuickCreate(
  declaration: RelationQuickCreateDeclaration, scope: Dict, keyword: string, owns: () => boolean,
  request: (params: Dict) => Promise<unknown>,
) {
  if (!keyword.trim() || !owns()) return null;
  const receipt = await request({ ...scope, ...declaration, op: 'relation_quick_create', keyword: keyword.trim() });
  return owns() ? readRelationQuickCreateReceipt(receipt) : null;
}

export function relationPickerSearchControls(entry: unknown, field: RelationCandidateField, parent: Parent) {
  const reference = nativeRelationContextReference(field.relationContextSource, field.fieldCode, parent);
  return readNativeRelationSearchControls(entry, parent.locator ? reference : null);
}

export function relationPickerSearchParams(
  field: RelationCandidateField, scope: Dict, controls: RelationSearchControls | undefined,
  selection: RelationSearchSelection, keyword: string, offset: number,
) {
  const request = controls && buildRelationSearchRequest(controls, selection);
  if (!request) return undefined;
  const limit = keyword ? field.relationEntry.options_search_limit : field.relationEntry.options_limit;
  if (!hasRelationCandidateAuthority(field) || !isId(limit) || !Number.isSafeInteger(offset) || offset < 0) {
    throw new Error('关系搜索缺少有效的候选字段或分页声明。');
  }
  return {
    ...scope, op: 'list', model: field.relationModel,
    fields: [...new Set(['id', 'display_name', String(field.relationEntry.display_field)])],
    relation_search: request, limit, offset,
    ...(keyword ? { search_term: keyword } : {}),
    ...(request.group_by ? { group_offset: selection.groupOffset, group_page_offsets: selection.rowOffsets } : {}),
  } satisfies ApiDataListRequest;
}

export function readRelationPickerSearchPage(
  raw: unknown, displayField: string, offset: number, limit: number, grouped: boolean, controls: RelationSearchControls,
) {
  const result = readNativeRelationSearchResult(asDict(raw) as unknown as ApiDataListResult,
    rows => candidateOptions(rows, displayField), grouped, controls);
  const next = grouped ? null : readCandidateCursor(asDict(raw).next_offset, result.rows.length, offset, limit);
  return { result, next };
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function readMany2oneIdentity(value: unknown): number | false | null {
  if (value === false || value === null || value === '') return false;
  if (isId(value)) return value;
  if (Array.isArray(value) && value.length === 2 && isId(value[0]) && typeof value[1] === 'string') return value[0];
  return null;
}

export function canApplyRelationSelection(editor: {
  loading: boolean; creating?: boolean; stale: boolean; multiple: boolean;
  field: { required: boolean }; selected: ReadonlySet<number>;
}) {
  return !editor.loading && !editor.creating && !editor.stale
    && (editor.multiple || !editor.field.required || editor.selected.size > 0);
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
  keyword: string, offset: number, parent?: Parent,
) {
  if (!hasRelationCandidateAuthority(field)) throw new Error('当前字段缺少有效的关系候选契约。');
  const entry = field.relationEntry;
  const limit = keyword ? entry.options_search_limit : entry.options_limit;
  if (!isId(limit) || !Number.isSafeInteger(offset) || offset < 0) throw new Error('关系候选缺少有效的分页声明。');
  const draft = readRelationDraftPolicy(field.relationDraftPolicy, 'candidate_query');
  const resolveValue = (fieldName: string) => {
    const current = resolveDependency(fieldName);
    return current === undefined || current === null || current === '' || current === false
      ? draft?.defaults?.[fieldName] ?? current
      : current;
  };
  const base = field.domainExpression === undefined ? effectiveDomain(field.descriptorDomain)
    : evaluateRelationDomainExpression(field.domainExpression, field.descriptorDomain, resolveValue);
  const reference = nativeRelationContextReference(field.relationContextSource, field.fieldCode, parent);
  if (field.relationContextSource !== undefined && !reference) throw new Error('关系候选上下文与当前表单字段不一致。');
  const fieldContext = reference ? { relation_context: reference } : candidateContext(field, scope);
  const defaultType = asDict(entry.default_vals).type;
  const domain = [...entry.domain as unknown[], ...base, ...effectiveDomain(field.runtimeDomain)];
  if (typeof defaultType === 'string' && defaultType.trim()) domain.push(['type', '=', defaultType]);
  const candidateDomain = bindRelationDraftCandidate(draft, domain,
    draft?.status === 'requires_draft_values' ? resolveValue(draft.parentField) : undefined) ?? domain;
  return {
    ...scope, ...fieldContext,
    op: 'list', model: field.relationModel, fields: [...new Set(['id', 'display_name', entry.display_field])],
    domain: candidateDomain,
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
  if (!Array.isArray(records)) {
    throw new Error('关系候选回执缺少有效的记录列表或游标。');
  }
  const cursor = readCandidateCursor(next, records.length, offset, limit);
  const options = candidateOptions(records, displayField);
  return { options, next: cursor };
}

function readCandidateCursor(next: unknown, count: number, offset: number, limit: number) {
  if (count > limit || next !== offset + count) throw new Error('关系候选回执缺少有效的记录列表或游标。');
  return count === limit ? offset + count : null;
}

function candidateOptions(records: unknown[], displayField: string) {
  const options = records.map(row => readRelationOption(row, displayField));
  if (options.some(option => !option) || new Set(options.map(option => option?.id)).size !== options.length) {
    throw new Error('关系候选回执缺少有效的身份或显示名称。');
  }
  return options.filter(option => option !== null);
}
