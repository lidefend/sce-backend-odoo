import type { ContractV2NormalizedStore } from '../../app/contracts/v2';
import { readRelationDraftPolicy } from '../../../../../packages/schema/src/nativeRelationDraft';
import { quickCreateRecordRelation, type RelationQuickCreateSource } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import type { RelationOption } from './types';
import { resolveNativeRelationField } from './nativeRelationField';

type Declaration = { model: string; source: RelationQuickCreateSource };

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function id(value: unknown): value is number {
  return Number.isSafeInteger(value) && Number(value) > 0;
}

export function resolveRelationQuickCreate(store: ContractV2NormalizedStore | null, input: {
  model: string; recordId: number | null; field: string; widgetId: string; target: string;
}): Declaration | null {
  if (!store || !input.widgetId || store.snapshot.pageInfo.model !== input.model || store.snapshot.pageInfo.viewType !== 'form') return null;
  const node = resolveNativeRelationField(store, input.field, input.widgetId);
  if (!node) return null;
  try {
    const dependency = readRelationDraftPolicy(node.fieldInfo?.relationDraftPolicy, 'quick_create');
    if (dependency && dependency.status !== (input.recordId ? 'saved_parent' : 'independent')) return null;
  } catch {
    return null;
  }
  const identity = node.nativeIdentity;
  const status = store.widgetStatusById.get(input.widgetId);
  if (!identity?.authoritative || !identity.occurrenceKey || status?.auth !== 'edit' || status.visible === false || status.disabled === true) return null;
  const rule = object(node.fieldInfo?.relationQuickCreate);
  const source = object(rule.source);
  if (rule.intent !== 'api.data' || rule.operation !== 'relation_quick_create' || !input.target || rule.model !== input.target
    || rule.scope !== 'authorized_form_field_and_business_scope'
    || rule.conflict !== 'RELATION_QUICK_CREATE_CONFLICT' || rule.retry !== 'RELATION_QUICK_CREATE_RETRY'
    || JSON.stringify(rule.result) !== '["id","label","outcome"]'
    || typeof rule.match_field !== 'string' || !rule.match_field.trim()
    || !((rule.match === 'exact_then_single_contains' && rule.normalization === 'trim_keyword_case_insensitive_literal')
      || (rule.match === 'exact_value' && rule.normalization === 'contract_tax_percentage'))
    || source.model !== input.model || source.field !== input.field || source.record_id !== (input.recordId ?? 0)
    || source.occurrence_key !== identity.occurrenceKey || !id(source.action_id)
    || !(source.menu_id === 0 || id(source.menu_id))) return null;
  const { kind, action_id, menu_id, scene_key } = source;
  const hasScene = typeof scene_key === 'string' && Boolean(scene_key.trim());
  if (!(kind === 'scene' && hasScene && Object.keys(source).length === 8)
    && !((kind === 'action' && menu_id === 0 || kind === 'menu' && id(menu_id)) && scene_key === undefined && Object.keys(source).length === 7)) return null;
  return { model: input.target, source: { model: input.model, record_id: input.recordId ?? 0, field: input.field,
    occurrence_key: identity.occurrenceKey, kind: kind as RelationQuickCreateSource['kind'], action_id, menu_id,
    ...(hasScene ? { scene_key } : {}) } };
}

export type ExecuteRelationQuickCreate = (
  field: string, widgetId: string | undefined, keyword: string, ownsOperation?: () => boolean,
) => Promise<RelationOption | null>;

export function createRelationQuickCreateRuntime(options: {
  bind: (field: string, widgetId: string) => Declaration | null;
  readScope: () => Record<string, unknown>;
  capture: (key: string) => () => boolean;
  request?: typeof quickCreateRecordRelation;
}): ExecuteRelationQuickCreate {
  const active = new Map<string, () => boolean>();
  return async (field, widgetId, text, ownsOperation = () => true) => {
    const keyword = text.trim();
    if (!keyword || !ownsOperation()) return null;
    const declaration = widgetId && options.bind(field, widgetId);
    if (!widgetId || !declaration) throw new Error('当前字段位置未授权快速创建，请从已发布的关联入口选择或新建。');
    if (active.get(field)?.()) throw new Error('该字段正在处理快速创建，请等待结果。');
    const capture = options.capture(`relation-quick-create:${field}`);
    const context = canonicalIntentRequestValue(options.readScope()) as Record<string, unknown>;
    const fingerprint = JSON.stringify({ declaration, context });
    const current = () => capture() && ownsOperation()
      && fingerprint === JSON.stringify({ declaration: options.bind(field, widgetId), context: canonicalIntentRequestValue(options.readScope()) });
    if (!current()) return null;
    active.set(field, capture);
    try {
      const result = await (options.request ?? quickCreateRecordRelation)({ ...declaration, keyword, context });
      if (!current()) return null;
      if (!id(result?.id) || typeof result.label !== 'string' || !result.label.trim()
        || (result.outcome !== 'matched' && result.outcome !== 'created')) {
        throw new Error('无法核对快速创建回执，请重新查询候选。');
      }
      return { id: result.id, label: result.label };
    } catch (error) {
      if (current()) throw error;
      return null;
    } finally {
      if (active.get(field) === capture) active.delete(field);
    }
  };
}
