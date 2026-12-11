import { ref, type Ref } from 'vue';

export type GroupSummaryItem = {
  key: string;
  label: string;
  count: number;
  domain: unknown[];
  value?: unknown;
};

export type GroupedRow = {
  key: string;
  label: string;
  count: number;
  sampleRows: Array<Record<string, unknown>>;
  aggregates?: Record<string, Record<string, unknown>>;
  sampleCount?: number;
  isSampled?: boolean;
  domain?: unknown[];
  pageOffset: number;
  pageLimit: number;
  pageCurrent?: number;
  pageTotal?: number;
  pageRangeStart?: number;
  pageRangeEnd?: number;
  pageWindow?: { start?: number; end?: number };
  pageHasPrev?: boolean;
  pageHasNext?: boolean;
  loading?: boolean;
};

export type ActionViewGroupRuntimeState = {
  groupSummaryItems: Ref<GroupSummaryItem[]>;
  groupedRows: Ref<GroupedRow[]>;
  groupSampleLimit: Ref<number>;
  groupSort: Ref<'asc' | 'desc'>;
  collapsedGroupKeys: Ref<string[]>;
  groupPageOffsets: Ref<Record<string, number>>;
  activeGroupSummaryKey: Ref<string>;
  activeGroupSummaryDomain: Ref<unknown[]>;
  groupWindowOffset: Ref<number>;
  groupWindowCount: Ref<number>;
  groupWindowTotal: Ref<number | null>;
  groupWindowStart: Ref<number | null>;
  groupWindowEnd: Ref<number | null>;
  groupWindowId: Ref<string>;
  groupQueryFingerprint: Ref<string>;
  groupWindowDigest: Ref<string>;
  groupWindowIdentityKey: Ref<string>;
  groupWindowPrevOffset: Ref<number | null>;
  groupWindowNextOffset: Ref<number | null>;
  showMoreGroupBy: Ref<boolean>;
};

export function createActionViewGroupRuntimeState(): ActionViewGroupRuntimeState {
  return {
    groupSummaryItems: ref<GroupSummaryItem[]>([]),
    groupedRows: ref<GroupedRow[]>([]),
    groupSampleLimit: ref(3),
    groupSort: ref<'asc' | 'desc'>('desc'),
    collapsedGroupKeys: ref<string[]>([]),
    groupPageOffsets: ref<Record<string, number>>({}),
    activeGroupSummaryKey: ref(''),
    activeGroupSummaryDomain: ref<unknown[]>([]),
    groupWindowOffset: ref(0),
    groupWindowCount: ref(0),
    groupWindowTotal: ref<number | null>(null),
    groupWindowStart: ref<number | null>(null),
    groupWindowEnd: ref<number | null>(null),
    groupWindowId: ref(''),
    groupQueryFingerprint: ref(''),
    groupWindowDigest: ref(''),
    groupWindowIdentityKey: ref(''),
    groupWindowPrevOffset: ref<number | null>(null),
    groupWindowNextOffset: ref<number | null>(null),
    showMoreGroupBy: ref(false),
  };
}
