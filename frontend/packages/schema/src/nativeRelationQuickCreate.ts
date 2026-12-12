import { readRelationDraftPolicy } from './nativeRelationDraft';

export type RelationQuickCreateSource = {
  model: string;
  record_id: number;
  field: string;
  occurrence_key: string;
  kind: 'menu' | 'action' | 'scene';
  action_id: number;
  menu_id: number;
  scene_key?: string;
};

export type RelationQuickCreateDeclaration = { model: string; source: RelationQuickCreateSource };

function object(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

function id(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function readNativeRelationQuickCreate(raw: unknown, input: {
  model: string; recordId: number; field: string; target: string;
  identity: { authoritative?: unknown; occurrenceKey?: unknown } | null | undefined;
  dependency: unknown;
}): RelationQuickCreateDeclaration | null {
  try {
    const dependency = readRelationDraftPolicy(input.dependency, 'quick_create');
    if (dependency && dependency.status !== (input.recordId ? 'saved_parent' : 'independent')) return null;
  } catch {
    return null;
  }
  if (input.identity?.authoritative !== true || typeof input.identity.occurrenceKey !== 'string' || !input.identity.occurrenceKey) return null;
  const rule = object(raw);
  const source = object(rule.source);
  if (rule.intent !== 'api.data' || rule.operation !== 'relation_quick_create' || !input.target || rule.model !== input.target
    || rule.scope !== 'authorized_form_field_and_business_scope'
    || rule.conflict !== 'RELATION_QUICK_CREATE_CONFLICT' || rule.retry !== 'RELATION_QUICK_CREATE_RETRY'
    || JSON.stringify(rule.result) !== '["id","label","outcome"]'
    || typeof rule.match_field !== 'string' || !rule.match_field.trim()
    || !((rule.match === 'exact_then_single_contains' && rule.normalization === 'trim_keyword_case_insensitive_literal')
      || (rule.match === 'exact_value' && rule.normalization === 'contract_tax_percentage'))
    || source.model !== input.model || source.field !== input.field || source.record_id !== input.recordId
    || source.occurrence_key !== input.identity.occurrenceKey || !id(source.action_id)
    || !(source.menu_id === 0 || id(source.menu_id))) return null;
  const { kind, action_id, menu_id, scene_key } = source;
  const hasScene = typeof scene_key === 'string' && Boolean(scene_key.trim());
  if (!(kind === 'scene' && hasScene && Object.keys(source).length === 8)
    && !((kind === 'action' && menu_id === 0 || kind === 'menu' && id(menu_id)) && scene_key === undefined && Object.keys(source).length === 7)) return null;
  return { model: input.target, source: { model: input.model, record_id: input.recordId, field: input.field,
    occurrence_key: input.identity.occurrenceKey, kind: kind as RelationQuickCreateSource['kind'], action_id, menu_id,
    ...(hasScene ? { scene_key } : {}) } };
}

export function readRelationQuickCreateReceipt(raw: unknown) {
  const result = object(raw);
  if (!id(result.id) || typeof result.label !== 'string' || !result.label.trim()
    || (result.outcome !== 'matched' && result.outcome !== 'created')) {
    throw new Error('无法核对快速创建回执，请重新查询候选。');
  }
  return { id: result.id, label: result.label, outcome: result.outcome };
}
