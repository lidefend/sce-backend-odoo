import type { ContractV2NormalizedStore } from '../../app/contracts/v2';
import {
  readNativeRelationQuickCreate, readRelationQuickCreateReceipt, type RelationQuickCreateDeclaration,
} from '../../../../../packages/schema/src/nativeRelationQuickCreate';
import { quickCreateRecordRelation } from '../../api/data';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import type { RelationOption } from './types';
import { resolveNativeRelationField } from './nativeRelationField';

export function resolveRelationQuickCreate(store: ContractV2NormalizedStore | null, input: {
  model: string; recordId: number | null; field: string; widgetId: string; target: string;
}): RelationQuickCreateDeclaration | null {
  if (!store || !input.widgetId || store.snapshot.pageInfo.model !== input.model || store.snapshot.pageInfo.viewType !== 'form') return null;
  const node = resolveNativeRelationField(store, input.field, input.widgetId);
  if (!node) return null;
  const status = store.widgetStatusById.get(input.widgetId);
  if (status?.auth !== 'edit' || status.visible === false || status.disabled === true) return null;
  return readNativeRelationQuickCreate(node.fieldInfo?.relationQuickCreate, {
    ...input, recordId: input.recordId ?? 0, identity: node.nativeIdentity,
    dependency: node.fieldInfo?.relationDraftPolicy,
  });
}

export type ExecuteRelationQuickCreate = (
  field: string, widgetId: string | undefined, keyword: string, ownsOperation?: () => boolean,
) => Promise<RelationOption | null>;

export function createRelationQuickCreateRuntime(options: {
  bind: (field: string, widgetId: string) => RelationQuickCreateDeclaration | null;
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
      const { id, label } = readRelationQuickCreateReceipt(result);
      return { id, label };
    } catch (error) {
      if (current()) throw error;
      return null;
    } finally {
      if (active.get(field) === capture) active.delete(field);
    }
  };
}
