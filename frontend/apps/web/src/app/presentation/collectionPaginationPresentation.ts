export type CollectionPaginationMode = 'count' | 'grouped' | 'paged';

export function resolveCollectionPaginationMode(input: {
  groupedWindow: boolean;
  paged: boolean;
}): CollectionPaginationMode {
  if (input.groupedWindow) return 'grouped';
  if (input.paged) return 'paged';
  return 'count';
}

function wholeNumber(value: unknown, fallback: number): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.trunc(parsed) : fallback;
}

export function resolveCollectionPageOffset(input: {
  requestedOffset: unknown;
  total: unknown;
  limit: unknown;
}): number {
  const total = Math.max(0, wholeNumber(input.total, 0));
  const limit = Math.max(1, wholeNumber(input.limit, 1));
  const maximum = total > 0 ? Math.floor((total - 1) / limit) * limit : 0;
  return Math.min(Math.max(wholeNumber(input.requestedOffset, 0), 0), maximum);
}
