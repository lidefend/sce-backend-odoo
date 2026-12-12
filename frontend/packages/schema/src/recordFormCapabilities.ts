export function hasRecordFormOperation(capabilities: unknown, operation: 'create' | 'write') {
  return Boolean(capabilities && typeof capabilities === 'object' && !Array.isArray(capabilities)
    && (capabilities as Record<string, unknown>)[operation] === true);
}
