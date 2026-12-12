export const RECORD_ENTRY_INTENTS = ['open', 'handling', 'explicit_readonly', 'explicit_edit'] as const;
export type RecordOpenIntent = typeof RECORD_ENTRY_INTENTS[number];

export const WRITE_IMPLYING_RECORD_ENTRY_INTENTS = ['open', 'handling', 'explicit_edit'] as const;

export function entryIntentImpliesWrite(intent: RecordOpenIntent): boolean {
  return (WRITE_IMPLYING_RECORD_ENTRY_INTENTS as readonly string[]).includes(intent);
}

export function normalizeRecordOpenIntent(raw: unknown): RecordOpenIntent | null {
  const value = typeof raw === 'string' ? raw.trim().toLowerCase() : '';
  return (RECORD_ENTRY_INTENTS as readonly string[]).includes(value) ? value as RecordOpenIntent : null;
}

export function recordEntryRenderProfile(intent: RecordOpenIntent, writeAuthority: boolean | null): 'edit' | 'readonly' {
  return entryIntentImpliesWrite(intent) && writeAuthority === true ? 'edit' : 'readonly';
}

export function materializeRowTargetValue(value: unknown, row: Record<string, unknown>): unknown {
  if (typeof value === 'string') {
    return value.replace(/\$\{([A-Za-z_][A-Za-z0-9_]*)\}/g, (_match, key) => (
      Object.prototype.hasOwnProperty.call(row, key) ? String(row[key] ?? '') : ''
    ));
  }
  if (Array.isArray(value)) return value.map(item => materializeRowTargetValue(item, row));
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, materializeRowTargetValue(item, row)]));
  }
  return value;
}
