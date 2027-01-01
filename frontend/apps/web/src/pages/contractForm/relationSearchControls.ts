import type { ApiDataListRequest, ApiDataListResult } from '@sc/schema';
import {
  readNativeRelationSearchControls, readNativeRelationSearchResult,
  type RelationSearchControls, type RelationSearchResult as NativeRelationSearchResult,
} from '../../../../../packages/schema/src/nativeRelationSearch';
import { contractGapError } from '../../app/contract/contractGap';
import { relationSearchRowsFromRecords } from './relationDescriptor';
import type { RelationSearchColumn, RelationSearchRow } from './types';

export {
  buildRelationSearchRequest, clearRelationSearchFacet, emptyRelationSearchSelection, toggleRelationSearchFacet,
  toggleRelationSearchFilter, toggleRelationSearchPeriod, updateRelationSearchSelection,
  type FacetValue, type RelationSearchControls, type RelationSearchSelection,
} from '../../../../../packages/schema/src/nativeRelationSearch';
export type RelationSearchResult = NativeRelationSearchResult<RelationSearchRow> & {
  page?: { offset: number; total?: number; previous?: number; next?: number };
};

export function readRelationSearchControls(
  fieldInfo: unknown, nativeContext: ApiDataListRequest['relation_context'] | null,
) {
  const info = fieldInfo as { relation_entry?: unknown; relationEntry?: unknown } | null | undefined;
  try {
    return readNativeRelationSearchControls(info?.relation_entry ?? info?.relationEntry, nativeContext);
  } catch (error) {
    throw contractGapError({
      kind: 'contract_defect',
      missing: 'fieldInfo.relation_entry.search_dialog.execution',
      requiredDeclarationLayer: 'P0:smart_core:native_relation_search',
    }, error instanceof Error ? error.message : '关系搜索执行声明无效。');
  }
}

export function readRelationSearchResult(
  reply: ApiDataListResult, columns: RelationSearchColumn[], grouped: boolean, controls?: RelationSearchControls, paging?: { offset: number; limit: number },
): RelationSearchResult {
  const result = readNativeRelationSearchResult(reply, records => relationSearchRowsFromRecords(records, columns), grouped, controls);
  if (grouped || !paging) return result;
  const { offset, limit } = paging;
  const total = typeof reply.total === 'number' && Number.isSafeInteger(reply.total) && reply.total >= 0 ? reply.total : undefined;
  const cursor = reply.next_offset;
  const count = reply.records.length;
  const hasNext = count > 0 && cursor === offset + count && (total === undefined ? count === limit : cursor < total);
  return { ...result, page: {
    offset, total, previous: offset > 0 ? Math.max(0, offset - limit) : undefined,
    next: hasNext ? cursor : undefined,
  } };
}
