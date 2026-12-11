import { asDict } from './primaryRecordSource';
import { relationRowIds } from './relationPersistence';
import type { RelationOption } from './relationCandidates';

type MembershipCommand = [3 | 4, number] | [6, 0, number[]];

function isId(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

export function applyMemberValue(value: unknown, current: readonly number[]): number[] {
  const snapshot = relationRowIds(value);
  if (snapshot) return snapshot;
  const invalid = () => new Error('成员联动回执包含无效身份或记录变更，已保留草稿。');
  if (!Array.isArray(value)) throw invalid();
  let members = new Set(current);
  for (const command of value) {
    if (!Array.isArray(command)) throw invalid();
    const [op, id, payload] = command;
    const noPayload = command.length === 2 || (command.length === 3 && payload === 0);
    if (op === 6 && id === 0 && command.length === 3 && Array.isArray(payload)) {
      const ids = relationRowIds(payload);
      if (!ids) throw invalid();
      members = new Set(ids);
    } else if (op === 5 && id === 0 && noPayload) {
      members.clear();
    } else if (op === 4 && isId(id) && (noPayload
      || (command.length === 3 && payload && typeof payload === 'object' && !Array.isArray(payload)
        && (asDict(payload).id === undefined || asDict(payload).id === id)))) {
      members.add(id);
    } else if (op === 3 && isId(id) && noPayload) {
      members.delete(id);
    } else throw invalid();
  }
  return [...members];
}

export function toggleMemberSelection(selected: ReadonlySet<number>, options: readonly RelationOption[], id: number) {
  const next = new Set(selected);
  if (next.has(id)) next.delete(id);
  else if (options.some(option => option.id === id)) next.add(id);
  return next;
}

export function memberWriteCommands(original: unknown, draft: unknown, creating: boolean): MembershipCommand[] {
  const previous = relationRowIds(original);
  const selected = relationRowIds(draft);
  if (!previous || !selected) throw new Error('成员字段缺少完整的记录身份，请重新加载。');
  const before = new Set(previous);
  const after = new Set(selected);
  const removed = previous.filter(id => !after.has(id));
  const added = selected.filter(id => !before.has(id));
  if (!removed.length && !added.length) return [];
  if (creating) return [[6, 0, selected]];
  return [...removed.map((id): MembershipCommand => [3, id]), ...added.map((id): MembershipCommand => [4, id])];
}
