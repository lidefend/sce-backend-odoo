import type { Ref } from 'vue';
import type { SceneListProfile } from '../resolvers/sceneRegistry';
import { resolveCollectionStatusPresentation } from '../presentation/collectionStatusPresentation';
import { resolveContractV2MetricFields } from '../contracts/v2/store';
import type { ContractV2NormalizedStore } from '../contracts/v2/types';

type ListColumnMetricOption = {
  name: string;
  selection?: Array<{ value: string; label: string }>;
};

export function useActionViewCollectionMetricRuntime(options: {
  actionContract: Ref<ContractV2NormalizedStore | null>;
  listProfile: Ref<SceneListProfile | null>;
  listColumnOptions: Ref<ListColumnMetricOption[]>;
}) {
  function metricFields() {
    return resolveContractV2MetricFields(options.actionContract.value);
  }

  function resolveCollectionStateCell(row: Record<string, unknown>) {
    const statusField = String(options.listProfile.value?.status_field || '').trim();
    if (!statusField) return { text: '', tone: 'neutral' };
    const column = options.listColumnOptions.value.find((item) => item.name === statusField);
    const status = resolveCollectionStatusPresentation({
      value: row[statusField],
      selection: column?.selection,
    });
    return {
      text: status.label,
      tone: status.tone,
    };
  }

  function resolveCollectionAmount(row: Record<string, unknown>) {
    for (const field of metricFields()) {
      const candidate = row[field];
      const amount = Number(candidate);
      if (Number.isFinite(amount) && amount > 0) return amount;
    }
    return 0;
  }

  function isCompletedState(_stateText: string, tone: string) {
    return tone === 'success';
  }

  return {
    metricFields,
    resolveCollectionStateCell,
    resolveCollectionAmount,
    isCompletedState,
  };
}
