import type { ContractV2NormalizedStore } from '../contracts/v2';

type UseActionViewModeRuntimeOptions = {
  pageText: (key: string, fallback: string) => string;
  preferredViewMode: { value: string };
  viewMode: { value: string };
  availableViewModes: { value: string[] };
  normalizeActionViewMode: (mode: string) => string;
  resolveActionViewModeLabel: (input: {
    mode: string;
    pageText: (key: string, fallback: string) => string;
    contract?: ContractV2NormalizedStore | null;
  }) => string;
  contract: { value: ContractV2NormalizedStore | null };
  persistMode?: (mode: string) => void;
  load: () => Promise<void>;
};

export function useActionViewModeRuntime(options: UseActionViewModeRuntimeOptions) {
  function viewModeLabel(mode: string) {
    return options.resolveActionViewModeLabel({
      mode,
      pageText: options.pageText,
      contract: options.contract.value,
    });
  }

  function switchViewMode(mode: string) {
    const normalized = options.normalizeActionViewMode(mode);
    if (!normalized || normalized === options.viewMode.value) return;
    const hasNativeActionViewSet = Boolean(options.contract.value?.snapshot.nativeActionContract);
    if (hasNativeActionViewSet && !options.availableViewModes.value.includes(normalized)) return;
    if (!hasNativeActionViewSet
      && options.availableViewModes.value.length
      && !options.availableViewModes.value.includes(normalized)) return;
    if (options.persistMode) {
      options.persistMode(normalized);
      return;
    }
    options.preferredViewMode.value = normalized;
    void options.load();
  }

  return {
    viewModeLabel,
    switchViewMode,
  };
}
