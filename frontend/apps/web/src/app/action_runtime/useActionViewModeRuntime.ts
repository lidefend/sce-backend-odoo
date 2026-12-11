import type { ContractV2NormalizedStore } from '../contracts/v2';

type UseActionViewModeRuntimeOptions = {
  pageText: (key: string, fallback: string) => string;
  viewMode: { value: string };
  availableViewModes: { value: string[] };
  normalizeActionViewMode: (mode: string) => string;
  resolveActionViewModeLabel: (input: {
    mode: string;
    pageText: (key: string, fallback: string) => string;
    contract?: ContractV2NormalizedStore | null;
  }) => string;
  contract: { value: ContractV2NormalizedStore | null };
  navigateToView: (mode: string) => void;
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
    if (!normalized || normalized === options.viewMode.value || !options.availableViewModes.value.includes(normalized)) return;
    options.navigateToView(normalized);
  }

  return {
    viewModeLabel,
    switchViewMode,
  };
}
