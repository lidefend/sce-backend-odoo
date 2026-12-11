export function resolveBatchSeedSortedIds(ids: number[]): number[] {
  return [...ids].sort((a, b) => a - b);
}

export function resolveBatchIdempotencyPayload(options: {
  model: string;
  action: string;
  ids: number[];
  extra?: Record<string, unknown>;
}): Record<string, unknown> {
  return {
    model: options.model,
    action: options.action,
    ids: resolveBatchSeedSortedIds(options.ids),
    extra: options.extra || {},
  };
}

export function resolveBatchIdempotencyKey(options: {
  payload: Record<string, unknown>;
}): string {
  return `batch:${JSON.stringify(options.payload)}`;
}
