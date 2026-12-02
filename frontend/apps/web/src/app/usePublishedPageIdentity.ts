import { computed, watch, type ComputedRef } from 'vue';
import { resolveProductPageIdentity, type PageIdentityInput } from './pageIdentity';
import { publishPageIdentity } from './pageIdentityRuntime';

interface PublishedPageIdentityOptions {
  routeKey: () => string;
  active?: () => boolean;
  onTitle?: (title: string) => void;
  immediate?: boolean;
}

export function usePublishedPageIdentity(
  input: ComputedRef<PageIdentityInput>,
  options: PublishedPageIdentityOptions,
) {
  const identity = computed(() => resolveProductPageIdentity(input.value));
  watch([identity, () => options.active?.() ?? true], ([value, active]) => {
    if (!active) return;
    publishPageIdentity(options.routeKey(), input.value);
    options.onTitle?.(value.title);
  }, { immediate: options.immediate });
  return identity;
}
