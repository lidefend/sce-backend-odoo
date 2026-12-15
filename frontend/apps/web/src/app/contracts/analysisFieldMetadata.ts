function nonBlank(value: unknown): value is string {
  return typeof value === 'string' && value.trim().length > 0;
}

function selectionKey(value: unknown): value is string | number {
  return nonBlank(value) || (typeof value === 'number' && Number.isSafeInteger(value));
}

export type AnalysisField = {
  name: string;
  label: string;
  fieldType: string;
  operator?: string;
  selection?: [string | number, string][];
};

export function validMetadata(field: Record<string, unknown>): field is AnalysisField {
  if (!nonBlank(field.name) || !nonBlank(field.label) || !nonBlank(field.fieldType)) return false;
  if (field.fieldType !== 'selection') return true;
  if (!Array.isArray(field.selection) || !field.selection.length) return false;
  const keys = new Set<string | number>();
  return field.selection.every((pair) => {
    if (!Array.isArray(pair) || pair.length !== 2 || !selectionKey(pair[0]) || !nonBlank(pair[1]) || keys.has(pair[0])) {
      return false;
    }
    keys.add(pair[0]);
    return true;
  });
}

type AnalysisGroupBy = { field: string; interval?: string };

export function parseAnalysisGroupBy(
  value: unknown,
  dimensions: readonly Record<string, unknown>[],
): AnalysisGroupBy | null {
  if (typeof value !== 'string') return null;
  const match = /^([A-Za-z_][A-Za-z0-9_]*)(?::(year|quarter|month|week|day))?$/.exec(value);
  if (!match || match[0] !== value) return null;
  const [, field, interval] = match;
  const dimension = dimensions.find((item) => item.name === field);
  if (!dimension || (interval && dimension.fieldType !== 'date' && dimension.fieldType !== 'datetime')) return null;
  return interval ? { field, interval } : { field };
}
