import { asDict } from './primaryRecordSource';

export function nativeRelationContextReference(
  source: unknown, field: string, parent?: { model: unknown; id: number; viewId?: number },
) {
  const reference = asDict(source);
  const { model, record_id, view_id, field: declaredField, locator } = reference;
  if (Object.keys(reference).length !== 5 || !parent || typeof model !== 'string' || !model || model !== parent.model
    || record_id !== parent.id || !Number.isSafeInteger(parent.id) || parent.id < 0
    || typeof view_id !== 'number' || !Number.isSafeInteger(view_id) || view_id <= 0
    || (parent.viewId !== undefined && view_id !== parent.viewId) || declaredField !== field
    || typeof locator !== 'string' || !locator.trim()) return null;
  return { model, record_id: parent.id, view_id, field, locator };
}
