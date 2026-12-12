import { asDict } from './primaryRecordSource';
import { relationRowIds, type MembershipOperation } from './relationPersistence';
import { isRelationValueField, relationRowIdentity, relationRowsAt } from './relationRowPatch';

type Dict = Record<string, unknown>;
type Mode = 'default' | 'onchange';
type Identity = number | string;
type Command =
  | { op: 0 | 1; target: Identity; values: Dict }
  | { op: 2 | 3; target: Identity }
  | { op: 4; target: number }
  | { op: 6; ids: number[] };

function invalid(): never {
  throw new Error('明细命令的身份、值或行基线无效，已保留当前草稿。');
}

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function isKey(value: unknown): value is string {
  return typeof value === 'string' && Boolean(value.trim()) && value === value.trim();
}

function parseCommands(value: unknown, mode: Mode, fields: ReadonlySet<string>): Command[] {
  const snapshot = relationRowIds(value);
  if (snapshot) return mode === 'default' && !snapshot.length ? [] : [{ op: 6, ids: snapshot }];
  if (!Array.isArray(value)) return invalid();
  return value.map((item, index) => {
    if (!Array.isArray(item)) return invalid();
    const [op, target, payload] = item;
    const omittedPayload = item.length === 2 || (item.length === 3 && payload === 0);
    if (op === 6 && target === 0 && item.length === 3 && (mode !== 'default' || index === 0)) {
      const ids = relationRowIds(payload);
      return ids && Array.isArray(payload) ? { op, ids } : invalid();
    }
    if (mode === 'onchange' && op === 5 && target === 0 && omittedPayload) return { op: 6, ids: [] };
    if (op === 4 && isId(target) && (omittedPayload || (mode === 'onchange' && item.length === 3))) {
      // Optional LINK values are display hints. Authority comes from a read of the target.
      if (!omittedPayload && (!payload || typeof payload !== 'object' || Array.isArray(payload)
        || (asDict(payload).id !== undefined && asDict(payload).id !== target))) return invalid();
      return { op, target };
    }
    const existing = isId(target) || isKey(target);
    if (mode === 'onchange' && (op === 2 || op === 3) && existing && omittedPayload) return { op, target };
    if (item.length !== 3 || !((op === 0 && (target === 0 || (mode === 'onchange' && isKey(target))))
      || (op === 1 && mode === 'onchange' && existing))) return invalid();
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)
      || Object.keys(payload).some(name => !isRelationValueField(name) || !fields.has(name))) return invalid();
    return { op, target, values: payload };
  });
}

function indexNativeRows(raw: unknown, expected: ReadonlySet<number>, allowVirtual: boolean) {
  const index = new Map<Identity, Dict>();
  for (const row of relationRowsAt(raw)) {
    const { id, key } = relationRowIdentity(row);
    if ((id && !expected.has(id)) || (!id && (!allowVirtual || !key)) || index.has(id || key)) return invalid();
    index.set(id || key, row);
  }
  return index;
}

export function stageNativeRelation(input: {
  mode: Mode; value: unknown; parentIds: readonly number[]; draft: unknown; original: unknown;
  membership?: ReadonlyMap<number, MembershipOperation>; fields: readonly string[];
  hydrated?: readonly Dict[]; virtualPrefix: string;
}) {
  const commands = parseCommands(input.value, input.mode, new Set(input.fields));
  const parent = new Set(input.parentIds);
  const membership = new Map(input.membership);
  const active = new Set(parent);
  const eligible = new Set(parent);
  for (const [id, op] of membership) {
    if (op === 4) {
      active.add(id);
      eligible.add(id);
    } else active.delete(id);
  }
  const original = indexNativeRows(input.original, eligible, false);
  const rows = indexNativeRows(input.draft, active, true);
  const hydrated = new Map((input.hydrated ?? []).map(row => [relationRowIdentity(row).id, row]));
  const stashed = new Map<Identity, Dict>();
  const required = new Set<number>();
  const retired = new Set<Identity>();

  function load(id: number): Dict {
    const known = original.get(id) ?? hydrated.get(id);
    if (!known) required.add(id);
    else original.set(id, known);
    return known ?? { id };
  }

  function link(id: number) {
    if (retired.has(id) || membership.get(id) === 2) return invalid();
    if (active.has(id)) return;
    active.add(id);
    if (parent.has(id)) membership.delete(id);
    else membership.set(id, 4);
    const row = stashed.get(id) ?? original.get(id);
    if (row || !parent.has(id)) rows.set(id, row ?? load(id));
  }

  function remove(target: Identity, op: 2 | 3) {
    if (typeof target === 'string') {
      if (!rows.delete(target)) return invalid();
      retired.add(target);
      return;
    }
    if (!active.delete(target)) return invalid();
    const row = rows.get(target);
    if (row) stashed.set(target, row);
    rows.delete(target);
    if (parent.has(target)) membership.set(target, op);
    else {
      membership.delete(target);
      original.delete(target);
    }
    if (op === 2) retired.add(target);
  }

  commands.forEach((command, index) => {
    if (command.op === 6) {
      const selected = new Set(command.ids);
      for (const id of active) if (!selected.has(id)) remove(id, 3);
      for (const key of rows.keys()) if (typeof key === 'string') rows.delete(key);
      command.ids.forEach(link);
      const ordered = command.ids.flatMap(id => rows.has(id) ? [[id, rows.get(id)!] as const] : []);
      rows.clear();
      for (const [id, row] of ordered) rows.set(id, row);
      return;
    }
    if (command.op === 4) return link(command.target);
    if (command.op === 2 || command.op === 3) return remove(command.target, command.op);
    if (command.op === 0) {
      const key = command.target === 0 ? `${input.virtualPrefix}-${index}` : command.target;
      if (!isKey(key) || retired.has(key) || (command.target === 0 && rows.has(key))) return invalid();
      rows.set(key, { row_key: key, ...rows.get(key), ...command.values });
      return;
    }
    if (!('values' in command)) return invalid();
    const id = command.target;
    if (retired.has(id)) return invalid();
    const row = rows.get(id) ?? (typeof id === 'number' && active.has(id) ? load(id) : undefined);
    if (!row) return invalid();
    rows.set(id, { ...row, ...command.values });
  });

  return {
    rows: [...rows.values()], original: [...original.values()], membership,
    readIds: [...required].filter(id => rows.has(id)),
  };
}
