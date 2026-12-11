function dictionary(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function readAttachmentMemberLabels(field: string, membership: unknown, displayValues: unknown) {
  if (!Array.isArray(membership)) return [];
  const byField = dictionary(displayValues);
  const rows = Object.prototype.hasOwnProperty.call(byField, field) ? byField[field] : undefined;
  if (!Array.isArray(rows)) return [];
  const labels = new Map<number, string>();
  for (const item of rows) {
    const { id, label } = dictionary(item);
    if (typeof id === 'number' && Number.isSafeInteger(id) && id > 0
      && typeof label === 'string' && label.trim() && !labels.has(id)) labels.set(id, label.trim());
  }
  return [...new Set(membership)].flatMap((id) => {
    const label = typeof id === 'number' ? labels.get(id) : undefined;
    return typeof id === 'number' && label ? [{ id, label }] : [];
  });
}
