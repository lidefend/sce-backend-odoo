import { computed, type Ref } from 'vue';

type Dict = Record<string, unknown>;

type UseActionViewAdvancedDisplayRuntimeOptions = {
  viewMode: Ref<string>;
  pageText: (key: string, fallback?: string) => string;
  resolveActionViewAdvancedTitle: (input: Dict) => string;
  resolveActionViewAdvancedHint: (input: Dict) => string;
};

export function useActionViewAdvancedDisplayRuntime(options: UseActionViewAdvancedDisplayRuntimeOptions) {
  const advancedViewTitle = computed(() => {
    return options.resolveActionViewAdvancedTitle({
      viewMode: options.viewMode.value,
      pageText: options.pageText,
    });
  });

  const advancedViewHint = computed(() => {
    return options.resolveActionViewAdvancedHint({
      viewMode: options.viewMode.value,
      pageText: options.pageText,
    });
  });

  return {
    advancedViewTitle,
    advancedViewHint,
  };
}

