type RecordValue = Record<string, unknown>;

function record(value: unknown): RecordValue {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as RecordValue : {};
}

export function nativeRelationColorTree(value: unknown) {
  const descriptor = record(value);
  if (record(descriptor.relationEntry).can_read !== true) return null;
  const { colorField, colorLocator, nameLabel, colorLabel, colorFirst } = record(record(descriptor.subview).readonlyColorTree);
  if (typeof colorField !== 'string' || !colorField.trim()
    || typeof colorLocator !== 'string' || !colorLocator.trim()
    || typeof nameLabel !== 'string' || !nameLabel.trim()
    || typeof colorLabel !== 'string' || !colorLabel.trim()
    || typeof colorFirst !== 'boolean') return null;
  return { colorField, nameLabel, colorLabel, colorFirst };
}
