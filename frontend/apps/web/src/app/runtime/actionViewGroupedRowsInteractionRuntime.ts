import { normalizeGroupedPageLimit } from './actionViewGroupedRowsRuntime';
import type { GroupedRow } from './actionViewGroupRuntimeState';

export function resolveGroupedRowsPageChangeTarget(options: {
  rows: GroupedRow[];
  groupKey: string;
  requestedOffset: unknown;
  requestedLimit: unknown;
  sampleLimitFallback: number;
  normalizeOffset: (offset: number, limit: number, total: number) => number;
}): {
  found: GroupedRow | null;
  pageLimit: number;
  nextOffset: number;
  shouldSkip: boolean;
} {
  const found = options.rows.find((item) => item.key === options.groupKey) || null;
  if (!found) {
    return { found: null, pageLimit: 0, nextOffset: 0, shouldSkip: true };
  }
  const pageLimit = normalizeGroupedPageLimit(options.requestedLimit || found.pageLimit, options.sampleLimitFallback);
  const nextOffset = options.normalizeOffset(Number(options.requestedOffset || 0), pageLimit, Number(found.count || 0));
  const shouldSkip = nextOffset === found.pageOffset && found.sampleRows.length > 0;
  return { found, pageLimit, nextOffset, shouldSkip };
}

export function resolveGroupedRowsPagePayloadRows(resultDataRaw: unknown): Array<Record<string, unknown>> {
  const data = resultDataRaw && typeof resultDataRaw === 'object'
    ? (resultDataRaw as Record<string, unknown>)
    : {};
  return Array.isArray(data.records) ? (data.records as Array<Record<string, unknown>>) : [];
}
