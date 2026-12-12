import { computed, shallowRef } from 'vue';
import { ApiError } from '../../api/client';
import { queryBatchResult } from '../../api/data';
import {
  batchUnavailableReason,
  readBatchFailureExport,
  readBatchFailurePage,
  type BatchFailurePage,
  type BatchReceipt,
  type BatchResultPolicy,
} from '../runtime/actionViewBatchResultProtocol';
import { downloadBase64 } from '../runtime/actionViewSelectionExportRuntime';

type BatchBinding = {
  receipt: BatchReceipt;
  request: { model: string; ids: readonly number[]; context: Record<string, unknown> };
  policy: BatchResultPolicy;
  ownsOperation: () => boolean;
};

type ResultPanel = {
  busy: boolean;
  offset: number;
  cursor?: string;
  previous: Array<{ offset: number; cursor?: string; lastVisibleIndex: number }>;
  lastVisibleIndex: number;
  page: BatchFailurePage | null;
  error: string;
  unavailable: boolean;
};

export function useActionViewBatchResultRuntime(options: {
  query?: typeof queryBatchResult;
  download?: typeof downloadBase64;
} = {}) {
  const binding = shallowRef<BatchBinding | null>(null);
  const panel = shallowRef<ResultPanel | null>(null);
  const available = computed(() => binding.value?.ownsOperation() === true && Boolean(binding.value.receipt.failed));
  const state = computed(() => available.value ? panel.value : null);
  const query = options.query ?? queryBatchResult;
  const download = options.download ?? downloadBase64;

  function reset() {
    binding.value = null;
    panel.value = null;
  }

  function retain(current: BatchBinding | null) {
    reset();
    if (current?.ownsOperation() && current.receipt.failed) binding.value = current;
  }

  function close() {
    panel.value = null;
  }

  function ownedRequest(source: BatchBinding, request: ResultPanel) {
    return binding.value === source && panel.value === request && source.ownsOperation();
  }

  function failureState(request: ResultPanel, error: unknown, fallback: string): ResultPanel {
    const unavailable = error instanceof ApiError && (error.reasonCode === batchUnavailableReason || error.status === 404);
    return {
      ...request, busy: false, unavailable, page: unavailable ? null : request.page,
      error: unavailable ? '批量结果已过期或当前范围无法读取。' : fallback,
    };
  }

  async function readPage(nextPanel: ResultPanel) {
    const source = binding.value;
    if (!source?.ownsOperation()) return;
    const request = { ...nextPanel, page: null, busy: true, error: '' };
    panel.value = request;
    const { receipt, policy, request: original } = source;
    try {
      const result = await query({ op: 'read', model: original.model, batchId: receipt.batchId, context: original.context,
        cursor: request.cursor, limit: policy.limit });
      if (!ownedRequest(source, request)) return;
      const page = readBatchFailurePage(result, receipt, original.ids, request.offset, policy.limit, request.lastVisibleIndex);
      if (!page || (page.next !== null && (page.next === request.cursor
        || request.previous.some(entry => entry.cursor === page.next)))) throw new Error('批量结果回执与当前批次不一致。');
      panel.value = { ...request, page, busy: false };
    } catch (err) {
      if (ownedRequest(source, request)) panel.value = failureState(request, err, '无法读取失败明细，请重试。');
    }
  }

  function open() {
    if (!available.value || state.value) return;
    return readPage({ busy: false, offset: 0, previous: [], lastVisibleIndex: -1, page: null, error: '', unavailable: false });
  }

  function nextPage() {
    const current = state.value;
    const page = current?.page;
    if (!current || current.busy || !page?.next) return;
    const { offset, cursor, lastVisibleIndex } = current;
    return readPage({ ...current, offset: offset + page.rows.length, cursor: page.next,
      lastVisibleIndex: page.lastVisibleIndex, previous: [...current.previous, { offset, cursor, lastVisibleIndex }] });
  }

  function previousPage() {
    const current = state.value;
    const previous = current?.previous.at(-1);
    if (!current || current.busy || !previous) return;
    return readPage({ ...current, ...previous, previous: current.previous.slice(0, -1) });
  }

  function retry() {
    const current = state.value;
    if (current && !current.busy && !current.unavailable && !current.page) return readPage(current);
  }

  async function exportCsv() {
    const source = binding.value;
    const current = state.value;
    if (!source || !current?.page || current.busy) return;
    const request = { ...current, busy: true, error: '' };
    panel.value = request;
    try {
      const result = await query({ op: 'export_csv', model: source.request.model, batchId: source.receipt.batchId, context: source.request.context });
      if (!ownedRequest(source, request)) return;
      const file = readBatchFailureExport(result, source.receipt);
      if (!file) throw new Error('批量导出回执与当前批次不一致。');
      download(file.filename, 'text/csv', file.content);
      panel.value = { ...request, busy: false };
    } catch (err) {
      if (ownedRequest(source, request)) panel.value = failureState(request, err, '导出失败，请重试。');
    }
  }

  return { available, state, retain, reset, open, close, nextPage, previousPage, retry, exportCsv };
}
