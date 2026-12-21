import { dictOrEmpty } from './recordUtils';
import type { FieldDescriptor } from '@sc/schema';
import type { NativeStatusbarVm, StatusbarState } from './types';

export type NativeFormStatusbarInput = {
  recordId: number;
  formView: unknown;
  fields: Record<string, FieldDescriptor>;
  formData: Record<string, unknown>;
  mainData: Record<string, unknown>;
  fieldReadonly: (field: string) => boolean;
  readonly: boolean;
  fallback: NativeStatusbarVm;
};

export function selectNativeStatusbarOccurrence<T extends { field: string }>(
  occurrences: readonly T[],
  preferredField = '',
): T | undefined {
  const field = String(preferredField || '').trim();
  if (field) return occurrences.find((item) => String(item.field || '').trim() === field);
  return occurrences[0];
}

export function normalizeNativeFormStatusbar(input: NativeFormStatusbarInput): NativeStatusbarVm {
  const formView = dictOrEmpty(input.formView);
  const raw = dictOrEmpty(formView.statusbar);
  const field = String(raw.field || '').trim();
  const descriptor = field ? input.fields[field] : undefined;
  const rawStates = Array.isArray(raw.states) ? raw.states as Array<Record<string, unknown>> : [];
  const selectionStates = Array.isArray(descriptor?.selection)
    ? descriptor.selection.map((item) => {
      const pair = item as unknown[];
      return { value: String(pair[0] ?? ''), label: String(pair[1] ?? pair[0] ?? '') };
    })
    : [];
  const states: StatusbarState[] = (rawStates.length
    ? rawStates.map((item) => ({ value: item.value as string | number, label: String(item.label || item.value || '') }))
    : selectionStates)
    .filter((item) => String(item.value ?? '').trim() && String(item.label || '').trim());
  if (!input.recordId) {
    return { visible: false, field, current: '', states, reachedValues: [], readonly: true };
  }
  const rawFormStatus = input.formData[field];
  const formStatusValue = rawFormStatus === false || rawFormStatus == null ? '' : String(rawFormStatus).trim();
  const current = String(
    formStatusValue
      || (Object.prototype.hasOwnProperty.call(input.mainData, field) ? input.mainData[field] : '')
      || '',
  ).trim();
  const currentIndex = states.findIndex((item) => String(item.value) === current);
  if (!field || !states.length) return input.fallback;
  return {
    visible: true,
    field,
    current,
    states,
    reachedValues: currentIndex >= 0 ? states.slice(0, currentIndex).map((item) => String(item.value)) : [],
    readonly: Boolean(input.fieldReadonly(field) || input.readonly),
  };
}

export function resolveStatusbarSelectionValue(descriptor: FieldDescriptor | undefined, value: unknown) {
  const raw = String(value || '').trim();
  const selection = Array.isArray(descriptor?.selection) ? descriptor.selection : [];
  if (!selection.length) return raw || false;
  const byCode = selection.find((item) => String((item as unknown[])[0] ?? '') === raw);
  const byLabel = selection.find((item) => String((item as unknown[])[1] ?? '') === raw);
  const matched = byCode || byLabel;
  return matched ? String((matched as unknown[])[0] ?? raw) || false : raw || false;
}
