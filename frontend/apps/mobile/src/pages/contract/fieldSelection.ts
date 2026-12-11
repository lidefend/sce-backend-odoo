import { asDict } from './primaryRecordSource';

type SelectionKey = string | number | boolean;
export type SelectionOption = { value: SelectionKey; label: string };
export type NativeSelectionPolicy = { label: string; required: boolean; options: readonly SelectionOption[] | null };

export function nativeSelectionOptions(raw: unknown): SelectionOption[] | null {
  if (!Array.isArray(raw) || !raw.length) return null;
  const options: SelectionOption[] = [];
  const keys = new Set<string>();
  for (const pair of raw) {
    if (!Array.isArray(pair) || pair.length !== 2) return null;
    const [value, label] = pair;
    if (typeof value !== 'string' || !value.trim() || typeof label !== 'string' || !label.trim() || keys.has(value)) return null;
    keys.add(value);
    options.push({ value, label });
  }
  return options;
}

export function dictionarySelectionOptions(raw: unknown): SelectionOption[] {
  if (!Array.isArray(raw)) return [];
  const options = new Map<SelectionKey, SelectionOption>();
  for (const item of raw) {
    const row = asDict(item);
    const value = row.value ?? row.key ?? row.id;
    if (typeof value !== 'string' && typeof value !== 'boolean' && !(typeof value === 'number' && Number.isFinite(value))) continue;
    const label = String(row.label || row.display_name || row.name || value).trim();
    if (label && !options.has(value)) options.set(value, { value, label });
  }
  return [...options.values()];
}

export function isEmptyNativeSelection(value: unknown) {
  return value === undefined || value === null || value === '' || value === false;
}

export function selectionOptionLabel(options: readonly SelectionOption[], value: unknown) {
  return options.find(option => option.value === value)?.label;
}

export function sameSelectionOptions(opened: readonly SelectionOption[], current: readonly SelectionOption[]) {
  return opened.length === current.length && opened.every(({ value, label }, index) =>
    value === current[index].value && label === current[index].label);
}

export function nativeSelectionOnchangeValue(
  policy: NativeSelectionPolicy, value: unknown, original: unknown,
): string | false | undefined {
  if (value === undefined) return undefined;
  if (isEmptyNativeSelection(value)) return false;
  if (typeof value === 'string' && policy.options?.some(option => option.value === value)) return value;
  if (value === original) return undefined;
  throw new Error(`${policy.label}的值缺少有效选项声明，请重新选择。`);
}

export function writeNativeSelection(
  policy: NativeSelectionPolicy | undefined, value: unknown, original: unknown, operation: 'create' | 'write',
): string | false | undefined {
  if (operation === 'write' && value === original) return undefined;
  if (isEmptyNativeSelection(value)) {
    if (policy?.required) throw new Error(`请选择${policy.label}。`);
    if (isEmptyNativeSelection(original)) return undefined;
    if (value !== undefined && policy?.options?.length) return false;
  } else if (typeof value === 'string' && policy?.options?.some(option => option.value === value)) {
    return value;
  }
  throw new Error(`${policy?.label || '选择字段'}的值缺少有效选项声明，请重新选择。`);
}
