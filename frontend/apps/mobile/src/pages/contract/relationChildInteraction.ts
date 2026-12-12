import { asDict } from './primaryRecordSource';
import { nativeRelationContextReference } from './nativeRelationContext';
import { isRelationValueField, projectedRelationValues } from './relationRowPatch';

type Dict = Record<string, unknown>;
type Transport = (payload: Dict) => Promise<Dict>;
export type RelationChildProjection = {
  field: string; model: string; fields: string[]; fieldContext: unknown; contextSource?: unknown; nativeOccurrence?: Dict;
};
export type RelationChildParent = { model: string; res_id?: number; view_id?: number; values: Dict };

export function relationChildFieldNames(subview: unknown, inverse: string) {
  const view = asDict(subview);
  const tree = asDict(view.tree);
  const descriptors = asDict(view.fields);
  const fields = new Set<string>();
  function add(value: unknown, occurrence?: Dict) {
    if (typeof value !== 'string' || !isRelationValueField(value) || value === inverse) return;
    fields.add(value);
    const definition = asDict(descriptors[value]);
    const currency = occurrence?.currencyField || occurrence?.currency_field || definition.currencyField || definition.currency_field;
    if (typeof currency === 'string' && isRelationValueField(currency) && currency !== inverse) fields.add(currency);
  }
  for (const group of [tree.columns, tree.columns_schema, tree.column_occurrences]) {
    if (!Array.isArray(group)) continue;
    for (const item of group) add(typeof item === 'string' ? item : asDict(item).name, asDict(item));
  }
  function visit(nodes: unknown) {
    if (!Array.isArray(nodes)) return;
    for (const item of nodes) {
      const node = asDict(item);
      if (node.type === 'field') add(node.name || asDict(node.fieldInfo).name, asDict(node.fieldInfo));
      else visit(node.children);
    }
  }
  visit(asDict(view.form).layout);
  return [...fields];
}

function isDict(value: unknown): value is Dict {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}

function requestScope(scope: Dict, projection: RelationChildProjection) {
  let fieldContext = projection.fieldContext;
  if (typeof fieldContext === 'string') {
    try { fieldContext = JSON.parse(fieldContext); }
    catch { throw new Error('明细字段上下文尚未解析。'); }
  }
  if (fieldContext !== undefined && fieldContext !== null && !isDict(fieldContext)) {
    throw new Error('明细字段上下文尚未解析。');
  }
  return { ...scope, context: { ...asDict(scope.context), ...asDict(fieldContext) } };
}

function childRequestBinding(projection: RelationChildProjection, parent: RelationChildParent, scope: Dict) {
  const { field, fields, contextSource, nativeOccurrence: occurrence } = projection;
  if (!projection.model || !field || !fields.length) throw new Error('当前明细缺少联动字段声明。');
  const declaredOccurrence = occurrence?.authoritative === true;
  if (contextSource === undefined && !declaredOccurrence) {
    return { params: { ...requestScope(scope, projection), ...parent }, child: { field, fields } };
  }
  const source = contextSource === undefined && declaredOccurrence
    ? { model: occurrence.model, field: occurrence.name, view_id: occurrence.viewId,
        locator: occurrence.nativeLocator, record_id: parent.res_id ?? 0 }
    : contextSource;
  const reference = nativeRelationContextReference(source, field,
    { model: parent.model, id: parent.res_id ?? 0, viewId: parent.view_id });
  if (!reference || (declaredOccurrence && (occurrence.kind !== 'field' || occurrence.viewType !== 'form'
    || occurrence.name !== field || occurrence.model !== reference.model || occurrence.viewId !== reference.view_id
    || occurrence.nativeLocator !== reference.locator))) throw new Error('明细字段上下文与当前表单不一致。');
  return { params: { ...scope, ...parent, view_id: reference.view_id }, child: { field, fields, locator: reference.locator } };
}

function wireSnapshot<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function decodeReceipt(response: Dict, fields: readonly string[]) {
  const data = asDict(response.data);
  const { patch, modifiers_patch: modifiers, warnings, line_patches: lines } = data;
  if (!isDict(patch) || !isDict(modifiers) || !Array.isArray(warnings) || !Array.isArray(lines) || lines.length
    || Object.keys(patch).some(name => !fields.includes(name))
    || Object.entries(modifiers).some(([name, value]) => !fields.includes(name) || !isDict(value))) {
    throw new Error('明细联动回执与字段声明不一致。');
  }
  const messages = warnings.flatMap(warning => {
    const row = asDict(warning);
    const label = row.message || row.title;
    return typeof label === 'string' && label.trim() ? [label.trim()] : [];
  });
  return { patch, modifiers, warnings: [...new Set(messages)] };
}

export type RelationChildReceipt = ReturnType<typeof decodeReceipt>;

export async function initializeRelationChild(
  send: Transport, projection: RelationChildProjection, parent: RelationChildParent, scope: Dict, isCurrent: () => boolean,
) {
  if (!isCurrent()) return null;
  const { params, child } = wireSnapshot(childRequestBinding(projection, parent, scope));
  const response = await send({ intent: 'api.onchange', params: {
    ...params, changed_fields: [], child_initialization: { ...child, values: {} },
  } });
  return isCurrent() ? decodeReceipt(response, child.fields) : null;
}

export async function changeRelationChild(
  send: Transport, projection: RelationChildProjection, parent: RelationChildParent, scope: Dict,
  row: { id: number; values: Dict; changed: string[] }, isCurrent: () => boolean,
) {
  if (!isCurrent()) return null;
  const { params, child } = wireSnapshot(childRequestBinding(projection, parent, scope));
  const values = wireSnapshot(projectedRelationValues(row.values, child.fields));
  const changed = [...new Set(row.changed)];
  if (!Number.isSafeInteger(row.id) || row.id < 0 || (row.id > 0 && !parent.res_id) || !changed.length
    || changed.some(name => !Object.prototype.hasOwnProperty.call(values, name) || values[name] === undefined)) {
    throw new Error('缺少有效的明细身份或修改字段。');
  }
  const response = await send({ intent: 'api.onchange', params: {
    ...params, changed_fields: [],
    child_onchange: { ...child, values, changed_fields: changed, record_id: row.id },
  } });
  return isCurrent() ? decodeReceipt(response, child.fields) : null;
}

export function childModifierAllows(modifiers: Dict, field: string, rule: 'readonly' | 'invisible') {
  const value = asDict(modifiers[field])[rule];
  return value === undefined || value === false || (asDict(value).kind === 'static' && asDict(value).value === false);
}

export function mergeChildModifiers(previous: Dict, patch: Dict) {
  return { ...previous, ...Object.fromEntries(Object.entries(patch).map(([field, value]) =>
    [field, { ...asDict(previous[field]), ...asDict(value) }])) };
}
