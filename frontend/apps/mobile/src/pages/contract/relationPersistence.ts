import { asDict } from './primaryRecordSource';
import { isRelationValueField, relationRowIdentity, relationRowsAt } from './relationRowPatch';
import { childModifierAllows } from './relationChildInteraction';
import { isNumericFieldType, matchesNumericBaseline, normalizeNumericValue } from './numericField';
import { isPlainScalarType, matchesPlainScalarBaseline, normalizePlainScalarValue } from './plainScalarField';
import { isAttachmentField } from './attachmentField';
import { isReadonlyStructuredType } from './structuredField';

type Dict = Record<string, unknown>;
type Command = [0, number | string, Dict] | [1, number, Dict] | [2 | 3 | 4, number];
export type RelationWriteCommands = Record<string, Command[]>;
export type MembershipOperation = 2 | 3 | 4;
export type RelationMembershipEdits = ReadonlyMap<string, ReadonlyMap<number, MembershipOperation>>;
export type RelationWriteColumn = { name: string; type: string; label: string; digits?: unknown; size?: unknown; trim?: unknown; forceSave?: boolean; editLocked?: boolean };
export type RelationWriteBinding = {
  fieldCode: string; dataKey: string; fieldType: string;
  canWrite: boolean;
  editPolicy: { create: boolean; edit: boolean; remove: boolean };
  writeColumns: RelationWriteColumn[];
};

export function equalRecordValue(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false;
  const first = a as Dict;
  const second = b as Dict;
  return Object.keys(first).length === Object.keys(second).length
    && Object.keys(first).every(key => Object.prototype.hasOwnProperty.call(second, key) && equalRecordValue(first[key], second[key]));
}

const writableTypes = new Set(['char', 'text', 'integer', 'float', 'monetary', 'boolean', 'many2one', 'date', 'datetime', 'selection']);
const textEditorTypes = new Set(['char', 'text', 'integer', 'float', 'monetary']);
const modifierKeys = ['readonly', 'invisible', 'column_invisible'] as const;

function staticallyClear(value: unknown) {
  return value === undefined || value === false || value === 0 || value === '0' || value === 'false' || value === 'False'
    || (asDict(value).kind === 'static' && asDict(value).value === false);
}

export function relationWriteColumns(subview: unknown): RelationWriteColumn[] {
  const view = asDict(subview);
  const tree = asDict(view.tree);
  const fields = asDict(view.fields);
  // The published business column list controls ordering and participation.
  // The occurrence declaration can further narrow static write authority.
  if (!Array.isArray(tree.columns)) return [];
  const occurrences = [tree.columns_schema, tree.column_occurrences]
    .flatMap(rows => Array.isArray(rows) ? rows.map(asDict) : []);
  return tree.columns.flatMap((item) => {
    const column = asDict(item);
    const name = typeof item === 'string' ? item : column.name;
    if (typeof name !== 'string' || !isRelationValueField(name)) return [];
    const field = asDict(fields[name]);
    const nativeType = field.fieldType || field.ttype || field.type;
    const type = column.ttype || nativeType;
    if (typeof type !== 'string' || !writableTypes.has(type) || isAttachmentField(nativeType, field.relation)
      || (typeof nativeType === 'string' && isReadonlyStructuredType(nativeType))) return [];
    const declarations = [field, column, ...occurrences.filter(row => row.name === name)];
    const forceSave = declarations.some(row => [true, 1, '1', 'true', 'True'].includes(
      (asDict(row.attributes).force_save ?? row.force_save) as boolean | number | string));
    const editable = (column.surface_role === undefined || column.surface_role === 'business_edit')
      && !declarations.some(row => row.optional === 'hide' || modifierKeys.some(key =>
        !staticallyClear(row[key]) || !staticallyClear(asDict(row.modifiers)[key]) || !staticallyClear(asDict(row.attributes)[key])));
    if (!editable && !forceSave) return [];
    const label = column.label || field.string;
    const digits = column.digits ?? field.digits;
    const size = column.size ?? field.size;
    const trim = column.trim ?? field.trim;
    return [{ name, type, label: typeof label === 'string' && label ? label : name,
      ...(digits !== undefined ? { digits } : {}),
      ...(size !== undefined ? { size } : {}),
      ...(trim !== undefined ? { trim } : {}),
      ...(forceSave ? { forceSave: true } : {}), ...(!editable ? { editLocked: true } : {}) }];
  }).filter((column, index, all) => all.filter(item => item.name === column.name).length === 1);
}

export function relationTextEditColumns(columns: readonly RelationWriteColumn[], declared: readonly string[]) {
  return columns.filter(column => !column.editLocked && textEditorTypes.has(column.type) && (!declared.length || declared.includes(column.name)));
}

export function relationRowIds(value: unknown): number[] | null {
  if (value === false) return [];
  if (!Array.isArray(value) || !value.every(id => typeof id === 'number' && Number.isSafeInteger(id) && id > 0)
    || new Set(value).size !== value.length) return null;
  return value;
}

export function relationMembershipPage(membership: unknown, rows: unknown, pageSize: number) {
  const ids = relationRowIds(membership);
  if (!ids || !Number.isSafeInteger(pageSize) || pageSize <= 0) return [];
  const loaded = new Set(relationRowsAt(rows).map(row => relationRowIdentity(row).id));
  return ids.filter(id => !loaded.has(id)).slice(0, pageSize);
}

export function normalizeLineValue(value: unknown, column: RelationWriteColumn): unknown {
  const { type, label } = column;
  if (type === 'many2one') {
    if (value === false || value === null || value === '') return false;
    const id = Array.isArray(value) && value.length === 2 && typeof value[1] === 'string' ? value[0] : value;
    if (typeof id === 'number' && Number.isSafeInteger(id) && id > 0) return id;
  } else if (isNumericFieldType(type)) {
    return normalizeNumericValue(value, { ...column, type });
  } else if (isPlainScalarType(type)) {
    return normalizePlainScalarValue(value, { ...column, type });
  } else if (typeof value === 'string' || value === false || value === null) return value;
  throw new Error(`明细字段「${label}」的值与类型声明不符。`);
}

function indexRows(input: unknown, owned: ReadonlySet<number>, original: boolean) {
  const rows = new Map<number | string, Dict>();
  for (const row of relationRowsAt(input)) {
    const { id, key } = relationRowIdentity(row);
    if ((!id && (original || !key)) || (id && !owned.has(id)) || rows.has(id || key)) {
      throw new Error('明细行身份与当前记录不一致，请重新加载后核对草稿。');
    }
    rows.set(id || key, row);
  }
  return rows;
}

export function buildRelationWriteCommands(params: {
  original: Dict; draft: Dict; parent: Dict; creating: boolean; bindings: readonly RelationWriteBinding[];
  membership: RelationMembershipEdits; mode?: 'onchange';
}): RelationWriteCommands {
  const result: RelationWriteCommands = {};
  const keys = new Set([...Object.keys(params.original), ...Object.keys(params.draft), ...params.membership.keys()]);
  for (const key of keys) {
    const membership = params.membership.get(key);
    if (!membership?.size && equalRecordValue(params.original[key] ?? [], params.draft[key] ?? [])) continue;
    const matches = params.bindings.filter(item => item.dataKey === key);
    const binding = matches[0];
    if (matches.length !== 1 || !binding || !isRelationValueField(binding.fieldCode) || binding.fieldType !== 'one2many'
      || params.bindings.filter(item => item.fieldCode === binding.fieldCode).length !== 1) {
      throw new Error('当前明细缺少唯一的一对多写入声明。');
    }
    if (!binding.canWrite) throw new Error('当前契约未授权写入该明细集合。');
    const ids = relationRowIds(params.parent[binding.fieldCode]);
    if (!ids && (!params.creating || params.parent[binding.fieldCode] !== undefined)) {
      throw new Error('父记录缺少明细成员基线，请重新加载后保存。');
    }
    const owned = new Set(params.creating ? [] : ids ?? []);
    const allowed = new Set(owned);
    for (const [id, change] of membership ?? []) {
      if (change === 4) {
        if (owned.has(id)) throw new Error('明细链接重复。');
        allowed.add(id);
      } else if (!owned.has(id) || !binding.editPolicy.remove) {
        throw new Error('当前明细缺少明确移除操作或移除授权。');
      }
    }
    const original = indexRows(params.original[key], allowed, true);
    const draft = indexRows(params.draft[key], allowed, false);
    const commands: Command[] = [];
    for (const [id, change] of membership ?? []) {
      if (change === 4 && (!original.has(id) || !draft.has(id))) throw new Error('新增关联缺少可核对的行基线。');
      if (change !== 4 && draft.has(id)) throw new Error('已移除的明细仍出现在当前草稿。');
      commands.push([change, id]);
    }
    for (const [identity, row] of draft) {
      const old = original.get(identity);
      if (typeof identity === 'number' && (!old || relationRowIdentity(old).key !== relationRowIdentity(row).key)) {
        throw new Error('明细行已替换，请重新加载后核对草稿。');
      }
      const values = Object.fromEntries(binding.writeColumns.flatMap((column) => {
        if (!column.forceSave && !childModifierAllows(asDict(row.__child_modifiers), column.name, 'readonly')) return [];
        const value = row[column.name];
        if (value === undefined || equalRecordValue(value, old?.[column.name])) return [];
        if (old && !Object.prototype.hasOwnProperty.call(old, column.name)) {
          throw new Error(`明细字段「${column.label}」缺少读取基线。`);
        }
        const type = column.type;
        const numeric = isNumericFieldType(type);
        // Only the editor can turn a raw blank into a confirmed clear.
        if (numeric && typeof value === 'string' && !value.trim()) {
          throw new Error(`明细字段「${column.label}」的清空值缺少类型声明。`);
        }
        const wire = normalizeLineValue(value, column);
        if (wire === undefined) return [];
        if (old) {
          const unchanged = numeric && (typeof wire === 'number' || wire === false)
            ? matchesNumericBaseline(wire, old[column.name], { ...column, type })
            : isPlainScalarType(type) && (typeof wire === 'string' || typeof wire === 'boolean')
              ? matchesPlainScalarBaseline(wire, old[column.name], type)
              : equalRecordValue(wire, normalizeLineValue(old[column.name], column));
          if (unchanged) return [];
        }
        return [[column.name, wire]];
      }));
      if (typeof identity === 'number') {
        if (!Object.keys(values).length) continue;
        if (!binding.editPolicy.edit) throw new Error('当前契约未授权编辑该明细。');
        commands.push([1, identity, values]);
      } else {
        if (!binding.editPolicy.create) throw new Error('当前契约未授权新增明细。');
        commands.push([0, params.mode === 'onchange' ? identity : 0, values]);
      }
    }
    for (const identity of original.keys()) {
      if (draft.has(identity)) continue;
      if (typeof identity !== 'number' || !membership?.has(identity) || membership.get(identity) === 4 || !binding.editPolicy.remove) {
        throw new Error('当前明细缺少明确移除操作或移除授权。');
      }
    }
    if (commands.length) result[binding.fieldCode] = commands;
  }
  return result;
}

export function relationWriteReadbackIds(
  previousMembership: unknown, nextMembership: unknown, previousRows: unknown, commands: readonly Command[],
): number[] {
  const previous = relationRowIds(previousMembership);
  const next = relationRowIds(nextMembership);
  if (!previous || !next) throw new Error('保存回执缺少明细成员投影。');
  const oldIds = new Set(previous);
  const nextIds = new Set(next);
  const loadedIds = new Set(relationRowsAt(previousRows).map(row => relationRowIdentity(row).id));
  const linked = new Set(commands.filter(command => command[0] === 4).map(command => command[1]));
  const created = next.filter(id => !oldIds.has(id) && !linked.has(id));
  if (created.length < commands.filter(command => command[0] === 0).length
    || commands.some(([op, id]) => ((op === 1 || op === 4) && !nextIds.has(id)) || ((op === 2 || op === 3) && nextIds.has(id)))) {
    throw new Error('保存回执的明细成员与已提交操作不一致。');
  }
  return next.filter(id => loadedIds.has(id) || !oldIds.has(id));
}
