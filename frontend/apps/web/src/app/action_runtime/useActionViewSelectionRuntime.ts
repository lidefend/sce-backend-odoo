import type { Ref } from 'vue';
import {
  resolveClearSelectionState,
  resolveIfMatchMapState,
  resolveToggleSelectionAllState,
  resolveToggleSelectionState,
} from '../runtime/actionViewSelectionStateRuntime';
import { resolveBatchIdempotencyKey, resolveBatchIdempotencyPayload } from '../runtime/actionViewBatchRequestSeedRuntime';

type UseActionViewSelectionRuntimeOptions = {
  selectedIds: Ref<number[]>;
  records: Ref<Record<string, unknown>[]>;
  resolveTargetModel: () => string;
};

export function useActionViewSelectionRuntime(options: UseActionViewSelectionRuntimeOptions) {
  function clearSelection() {
    options.selectedIds.value = resolveClearSelectionState();
  }

  function handleToggleSelection(id: number, selected: boolean) {
    options.selectedIds.value = resolveToggleSelectionState({
      selectedIds: options.selectedIds.value,
      id,
      selected,
    });
  }

  function handleToggleSelectionAll(ids: number[], selected: boolean) {
    options.selectedIds.value = resolveToggleSelectionAllState({
      selectedIds: options.selectedIds.value,
      ids,
      selected,
    });
  }

  function buildIfMatchMap(ids: number[]) {
    return resolveIfMatchMapState({
      ids,
      records: options.records.value,
    });
  }

  function buildIdempotencyKey(action: string, ids: number[], extra: Record<string, unknown> = {}) {
    const payload = resolveBatchIdempotencyPayload({
      model: options.resolveTargetModel(),
      action,
      ids,
      extra,
    });
    return resolveBatchIdempotencyKey({ payload });
  }

  return {
    clearSelection,
    handleToggleSelection,
    handleToggleSelectionAll,
    buildIfMatchMap,
    buildIdempotencyKey,
  };
}
