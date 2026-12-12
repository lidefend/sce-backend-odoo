import { asDict } from './primaryRecordSource';

type Row = Record<string, unknown>;

export interface RelationRowProjection {
  fieldCode: string;
  dataKey: string;
  patchFields: readonly string[];
}

export interface RelationRowIdentity {
  id: number;
  key: string;
}

export function createRelationRequestOwner() {
  let generation = 0;
  return {
    invalidate: () => { generation += 1; },
    begin(ownsEditor: () => boolean) {
      const ticket = ++generation;
      return () => ticket === generation && ownsEditor();
    },
  };
}

export function readUnifiedPagePatch(response: Row): Row | null {
  const data = asDict(response.data);
  const patch = asDict(response.unified_page_patch_v2 || data.unified_page_patch_v2 || data.unifiedPagePatchV2);
  return Object.keys(patch).length ? patch : null;
}

export function resolveOnchangePagePatch(response: Row) {
  const formalPatch = readUnifiedPagePatch(response);
  if (formalPatch) return { patch: formalPatch, domainsOnly: true };
  const data = asDict(response.data);
  return {
    patch: {
      dataPatch: {
        mainData: data.patch,
        relationRows: data.line_patches === undefined ? {} : { line_patches: data.line_patches },
      },
    },
    domainsOnly: false,
  };
}

function keyText(value: unknown) {
  return typeof value === 'string' ? value.trim() : '';
}

export function relationRowIdentity(row: Row): RelationRowIdentity {
  const id = typeof row.id === 'string' && /^\d+$/.test(row.id) ? Number(row.id) : row.id;
  return {
    id: typeof id === 'number' && Number.isSafeInteger(id) && id > 0 ? id : 0,
    key: keyText(row.row_key || row.key || row.virtual_id || row.__row_key),
  };
}

export function relationRowsAt(value: unknown): Row[] {
  return Array.isArray(value) ? value.map(asDict).filter(row => Object.keys(row).length > 0) : [];
}

export function uniqueRelationRow(rows: readonly Row[], identity: RelationRowIdentity) {
  if (!identity.id && !identity.key) return undefined;
  const matches = rows.filter(row => {
    const candidate = relationRowIdentity(row);
    return (!identity.id || candidate.id === identity.id) && (!identity.key || candidate.key === identity.key);
  });
  return matches.length === 1 ? matches[0] : undefined;
}

export function isRelationValueField(name: string) {
  return Boolean(name && !name.startsWith('__')
    && !['id', 'row_key', 'key', 'virtual_id', 'prototype', 'constructor'].includes(name));
}

export function projectedRelationValues(value: unknown, fields: readonly string[]) {
  const source = asDict(value);
  return Object.fromEntries(fields.filter(name => isRelationValueField(name)
    && Object.prototype.hasOwnProperty.call(source, name)).map(name => [name, source[name]]));
}

type RelationRowReceipt = {
  field: string;
  row_id: number;
  row_key: string;
  row_state: 'keep' | 'update' | 'create' | 'remove';
  patch: unknown;
};

export function readRelationRowReceipts(input: unknown): RelationRowReceipt[] {
  if (input === undefined) return [];
  if (!Array.isArray(input)) throw new Error('明细联动回执缺少有效的行身份。');
  const seen = new Map<string, Set<number | string>>();
  return input.map(item => {
    const { field, row_id, row_key, row_state, patch } = asDict(item);
    if (typeof field !== 'string' || !field || field !== field.trim()
      || typeof row_id !== 'number' || !Number.isSafeInteger(row_id) || row_id < 0
      || typeof row_key !== 'string' || row_key !== row_key.trim() || Boolean(row_id) === Boolean(row_key)
      || (row_state !== 'keep' && row_state !== 'update' && row_state !== 'create' && row_state !== 'remove')
      || (row_id > 0 && row_state === 'create')) {
      throw new Error('明细联动回执缺少有效的行身份。');
    }
    const identities = seen.get(field) ?? new Set<number | string>();
    const id = row_id || row_key;
    if (identities.has(id)) throw new Error('明细联动回执重复使用同一行身份。');
    identities.add(id);
    seen.set(field, identities);
    return { field, row_id, row_key, row_state, patch };
  });
}

export function applyRelationRowReceipts(
  current: Row, receipts: readonly RelationRowReceipt[], projections: readonly RelationRowProjection[],
  onRemove?: (dataKey: string, row: Row) => void,
): Row {
  let result = current;
  for (const receipt of receipts) {
    const { field, row_state: state } = receipt;
    const candidates = projections.filter(projection => projection.fieldCode === field && projection.dataKey);
    const keys = new Set(candidates.map(projection => projection.dataKey));
    if (keys.size !== 1) continue;
    const dataKey = candidates[0]!.dataKey;
    const identity = { id: receipt.row_id, key: receipt.row_key };
    const rows = relationRowsAt(result[dataKey]);
    const target = uniqueRelationRow(identity.id ? rows : rows.filter(row => !relationRowIdentity(row).id), identity);
    const values = projectedRelationValues(receipt.patch, [...new Set(candidates.flatMap(projection => projection.patchFields))]);
    if (state === 'create') {
      if (rows.some(row => relationRowIdentity(row).key === identity.key)) continue;
      result = { ...result, [dataKey]: [...rows, { row_key: identity.key, ...values }] };
      continue;
    }
    if (!target) continue;
    if (state === 'remove') {
      result = { ...result, [dataKey]: rows.filter(row => row !== target) };
      onRemove?.(dataKey, target);
    }
    else if (Object.keys(values).length) {
      result = { ...result, [dataKey]: rows.map(row => row === target ? { ...row, ...values } : row) };
    }
  }
  return result;
}

export function resolveRelationEditPolicy(subview: unknown, editableFields: readonly string[]) {
  const policies = asDict(asDict(subview).policies);
  return {
    create: policies.can_create === true && editableFields.length > 0,
    edit: policies.inline_edit === true && editableFields.length > 0,
    remove: policies.can_unlink === true,
  };
}
