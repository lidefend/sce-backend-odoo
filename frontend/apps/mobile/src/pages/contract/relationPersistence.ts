import { asDict } from './primaryRecordSource';
import { isRelationValueField, relationRowIdentity, relationRowsAt } from './relationRowPatch';

type Dict = Record<string, unknown>;
type Command = [0, 0, Dict] | [1, number, Dict] | [2, number];
export type RelationWriteCommands = Record<string, Command[]>;
export type RelationWriteColumn = { name: string; type: string; label: string };
export type RelationWriteBinding = {
  fieldCode: string; dataKey: string; fieldType: string;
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
  const occurrences = Array.isArray(tree.columns_schema) ? tree.columns_schema.map(asDict) : [];
  return tree.columns.flatMap((item) => {
    const column = asDict(item);
    const name = typeof item === 'string' ? item : column.name;
    if (typeof name !== 'string' || !isRelationValueField(name)) return [];
    const field = asDict(fields[name]);
    const type = column.ttype || field.ttype || field.type;
    if (typeof type !== 'string' || !writableTypes.has(type)
      || (column.surface_role !== undefined && column.surface_role !== 'business_edit')) return [];
    const declarations = [field, column, ...occurrences.filter(row => row.name === name)];
    if (declarations.some(row => row.optional === 'hide'
      || modifierKeys.some(key => !staticallyClear(row[key]) || !staticallyClear(asDict(row.modifiers)[key])))) return [];
    const label = column.label || field.string;
    return [{ name, type, label: typeof label === 'string' && label ? label : name }];
  }).filter((column, index, all) => all.filter(item => item.name === column.name).length === 1);
}

export function relationTextEditColumns(columns: readonly RelationWriteColumn[], declared: readonly string[]) {
  return columns.filter(column => textEditorTypes.has(column.type) && (!declared.length || declared.includes(column.name)));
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

function normalizeLineValue(value: unknown, column: RelationWriteColumn): unknown {
  const { type, label } = column;
  if (type === 'many2one') {
    if (value === false || value === null || value === '') return false;
    const id = Array.isArray(value) && value.length === 2 && typeof value[1] === 'string' ? value[0] : value;
    if (typeof id === 'number' && Number.isSafeInteger(id) && id > 0) return id;
  } else if (type === 'integer' || type === 'float' || type === 'monetary') {
    const number = typeof value === 'string' && value.trim() ? Number(value) : value;
    if (typeof number === 'number' && Number.isFinite(number) && (type !== 'integer' || Number.isSafeInteger(number))) return number;
  } else if (type === 'boolean') {
    if (typeof value === 'boolean') return value;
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
  removals: ReadonlyMap<string, ReadonlySet<number>>;
}): RelationWriteCommands {
  const result: RelationWriteCommands = {};
  const keys = new Set([...Object.keys(params.original), ...Object.keys(params.draft)]);
  for (const key of keys) {
    if (equalRecordValue(params.original[key] ?? [], params.draft[key] ?? [])) continue;
    const matches = params.bindings.filter(item => item.dataKey === key);
    const binding = matches[0];
    if (matches.length !== 1 || !binding || !isRelationValueField(binding.fieldCode) || binding.fieldType !== 'one2many'
      || params.bindings.filter(item => item.fieldCode === binding.fieldCode).length !== 1) {
      throw new Error('当前明细缺少唯一的一对多写入声明。');
    }
    const ids = relationRowIds(params.parent[binding.fieldCode]);
    if (!ids && (!params.creating || params.parent[binding.fieldCode] !== undefined)) {
      throw new Error('父记录缺少明细成员基线，请重新加载后保存。');
    }
    const owned = new Set(params.creating ? [] : ids ?? []);
    const original = indexRows(params.original[key], owned, true);
    const draft = indexRows(params.draft[key], owned, false);
    const commands: Command[] = [];
    for (const [identity, row] of draft) {
      const old = original.get(identity);
      if (typeof identity === 'number' && (!old || relationRowIdentity(old).key !== relationRowIdentity(row).key)) {
        throw new Error('明细行已替换，请重新加载后核对草稿。');
      }
      const values = Object.fromEntries(binding.writeColumns.flatMap((column) => {
        const value = row[column.name];
        if (value === undefined || equalRecordValue(value, old?.[column.name])) return [];
        if (old && !Object.prototype.hasOwnProperty.call(old, column.name)) {
          throw new Error(`明细字段「${column.label}」缺少读取基线。`);
        }
        const wire = normalizeLineValue(value, column);
        if (old && equalRecordValue(wire, normalizeLineValue(old[column.name], column))) return [];
        return [[column.name, wire]];
      }));
      if (typeof identity === 'number') {
        if (!Object.keys(values).length) continue;
        if (!binding.editPolicy.edit) throw new Error('当前契约未授权编辑该明细。');
        commands.push([1, identity, values]);
      } else {
        if (!binding.editPolicy.create || !Object.keys(values).length) throw new Error('当前明细缺少新增授权或可保存字段。');
        commands.push([0, 0, values]);
      }
    }
    for (const identity of original.keys()) {
      if (draft.has(identity)) continue;
      if (typeof identity !== 'number' || !params.removals.get(key)?.has(identity) || !binding.editPolicy.remove) {
        throw new Error('当前明细缺少明确移除操作或移除授权。');
      }
      // Native one2many view can_unlink comes from the tree delete capability.
      commands.push([2, identity]);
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
  const created = next.filter(id => !oldIds.has(id));
  if (created.length < commands.filter(command => command[0] === 0).length
    || commands.some(([op, id]) => (op === 1 && !nextIds.has(id)) || (op === 2 && nextIds.has(id)))) {
    throw new Error('保存回执的明细成员与已提交操作不一致。');
  }
  return next.filter(id => loadedIds.has(id) || !oldIds.has(id));
}
